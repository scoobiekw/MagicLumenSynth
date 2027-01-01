"""MIDI clock for the master clock (#58): rtpMIDI (network) and USB MIDI (local) sources.

Ported from LiquidTurntable's rtpMIDI (src/rtpmidi.h, rtpmidi.cpp, tests/test_rtpmidi.cpp).

MidiClock   the 24-PPQN clock tracker both sources share. Fed MIDI bytes with the time each
            arrived; gives the tempo, averaged over up to four beats so network jitter averages
            out, and the song position. As MIDI clock specifies: Start (0xFA) puts the song at
            its downbeat and plays from the next pulse; Stop (0xFC) stops it where it is (pulses
            still give the tempo); Continue (0xFB) plays on from there; Song Position (0xF2, in
            sixteenths) moves it.
MidiClockSource   a master clock source (clock.py's adapter interface) over a tracker. Alive
            while pulses keep coming (2 beats of silence ends it), with the tracker's tempo; its
            beats are the pulses it has played, so the master's count stays continuous through
            a Start or Song Position; while the song is stopped it gives only the tempo, and the
            master counts on at it.
RtpMidiSession   rtpMIDI's session protocol (RFC 6295 with Apple's sessions), read directly, so
            a computer on the network reaches the host with no rtpMIDI driver: it accepts an
            invitation (IN, answered OK, on the control port and then the data port after it),
            answers clock sync (CK), reads MIDI from RTP packets on the data port into its source,
            and ends on BY. Pure: packets in, replies out. RtpMidiServer gives it its sockets.
            Unlike LiquidTurntable it doesn't announce itself over mDNS (_apple-midi._udp) yet:
            the computer adds the host by its address and port.
rtpmidi_source(), usb_midi_source()   the two sources: rtpMIDI ranks as network, USB MIDI as
            local in the default priority order.
UsbMidiInput   USB MIDI (any port the OS lists) through python-rtmidi, an optional dependency:
            without it there are no ports and the host runs on.

Both inputs carry a controller too: channel messages (CCs, notes) go from the source to its
listeners, (port, status, d1, d2, when it arrived) with the source's id as the port; UsbMidiInput
and RtpMidiServer add their Host's MIDI map (midimap.py) to them, which keeps them for the next
frame. Its feedback (#73) goes back the
same way: UsbMidiInput opens the same device's output port, and RtpMidiServer sends RTP-MIDI
packets to the session's data port.

A reader on its own thread (the MIDI library's, rtpMIDI's sockets) stamps each message with
`now()`, the host's clock in seconds (the one the shell passes to Host.set_time), as it arrives,
and feeds its source, which has a lock of its own: never Host.lock, so a message neither waits
for a frame nor makes one wait, and the tempo is measured from when the pulses arrived.
"""
import contextlib
import ctypes
import logging
import math
import random
import select
import socket
import struct
import sys
import threading
from collections import deque

from .clock import ClockSource
from .clock import fresh
from .clock import valid_bpm

log = logging.getLogger("lumensynth.midi")
RTPMIDI, USB_MIDI = "rtpmidi", "usb_midi"
RTPMIDI_PORT = 5004         # rtpMIDI's control port as it comes (the data port is the next one)

PPQN = 24                   # MIDI clock pulses a beat
WINDOW = 4 * PPQN           # pulses the tempo is measured over, at most (four beats)
GAP = 1.0                   # seconds without a pulse (stopped, a new sender) before the tempo starts afresh

CLOCK, START, CONTINUE, STOP, SONG_POSITION, SYSEX, SYSEX_END = 0xF8, 0xFA, 0xFB, 0xFC, 0xF2, 0xF0, 0xF7


def data_bytes(status):
    """The data bytes a MIDI status takes (-1: SysEx, which runs to its end byte)."""
    if status >= 0xF8:
        return 0                                    # real-time
    if status == SYSEX:
        return -1
    if status == SONG_POSITION:
        return 2
    if status in (0xF1, 0xF3):
        return 1
    if status >= 0xF4:
        return 0
    return 1 if status & 0xF0 in (0xC0, 0xD0) else 2


class MidiClock:
    """The clock tracker: feed() it MIDI bytes; read bpm and position(now)."""

    def __init__(self, forward=None):
        """forward(status, d1, d2, now): where channel messages (CCs, notes) go; None drops them."""
        self.forward = forward
        self.bpm = None             # the tempo, once a beat's worth of pulses has come; else None
        self.last_pulse = None      # when the last pulse came
        self.playing = False        # between Start or Continue and Stop
        self.pulse = 0              # the song position, in pulses: where the next pulse falls
        self.played = 0             # pulses played since the tracker began: never goes back
        self._times = deque(maxlen=WINDOW + 1)
        self._heard = False         # a pulse has come since the song last started or moved
        self._status, self._data = 0, []     # the message being read (running status)

    def feed(self, data, now):
        """MIDI bytes (one message or a stream of them, split anywhere) that arrived at `now`
        (seconds)."""
        for b in data:
            if b >= 0xF8:                           # real-time: anywhere, even inside a message
                self.message(b, 0, 0, now)
                continue
            if b & 0x80:
                self._status, self._data = b, []
                if data_bytes(b) == 0:
                    self.message(b, 0, 0, now)
                if b < 0xF0 or b == SYSEX:          # running status: only channel messages keep it
                    continue
                self._status = 0 if b == SYSEX_END or data_bytes(b) == 0 else b
                continue
            if not self._status or self._status == SYSEX:
                continue                            # SysEx data, or data with no status
            self._data.append(b)
            if len(self._data) == data_bytes(self._status):
                self.message(self._status, *self._data, *(0, 0)[len(self._data):], now=now)
                self._data = []
                if self._status >= 0xF0:
                    self._status = 0

    def message(self, status, d1=0, d2=0, now=0.0):
        """One MIDI message (rtpMIDI's packets arrive as messages): channel messages are
        forwarded, others than the clock's are ignored."""
        if status < 0xF0:
            if self.forward is not None:
                self.forward(status, d1, d2, now)
        elif status == CLOCK:
            self._pulse(now)
        elif status == START:
            self.pulse, self.playing, self._heard = 0, True, False
        elif status == CONTINUE:
            self.playing, self._heard = True, False
        elif status == STOP:
            self.playing = False
        elif status == SONG_POSITION:
            self.pulse, self._heard = (d1 | d2 << 7) * PPQN // 4, False

    def forget(self):
        """A session ended: the tempo starts again from the next pulses."""
        self._times.clear()
        self.bpm = None

    def _pulse(self, now):
        if self.last_pulse is not None and now - self.last_pulse > GAP:
            self._times.clear()
        self.last_pulse = now
        self._times.append(now)
        span = (len(self._times) - 1) // PPQN * PPQN     # whole beats, so each beat's 24 pulses count evenly
        self.bpm = None
        if span:
            dt = now - self._times[-1 - span]
            bpm = 60.0 * span / PPQN / dt if dt > 0 else math.inf
            self.bpm = bpm if valid_bpm(bpm) else None
        if self.playing:
            self.pulse += 1
            self.played += 1
            self._heard = True

    def _since_pulse(self, now):
        """Beats since the last pulse, at the tempo, up to the next pulse's (never past it)."""
        if self.bpm is None:
            return 0.0
        return min(max(now - self.last_pulse, 0.0) * self.bpm / 60.0, 1.0 / PPQN)

    def position(self, now):
        """Where the song is, in beats (0 at Start's first pulse), between pulses at the tempo;
        None while it isn't playing or hasn't had a pulse since it started or moved."""
        if not (self.playing and self._heard):
            return None
        return (self.pulse - 1) / PPQN + self._since_pulse(now)

    def played_beats(self, now):
        """Beats played since the tracker began, like position() but never going back (Start
        and Song Position don't move it), so the master's beat count stays continuous."""
        if not (self.playing and self._heard):
            return None
        return (self.played - 1) / PPQN + self._since_pulse(now)


def parse_rtp(packet):
    """An RTP-MIDI packet's MIDI commands, as (status, d1, d2): the RTP header (version 2), the
    command section's header (B J Z P and a 4-bit length, or 12-bit with B), then the commands,
    each but the first after a delta time (the first too with Z), running status allowed.
    Real-time bytes come as they are; SysEx is skipped; the recovery journal is ignored.
    None if the packet isn't one."""
    p, n = packet, len(packet)
    if n < 13 or p[0] & 0xC0 != 0x80:
        return None
    i = 12 + 4 * (p[0] & 0x0F)                  # CSRC entries, if any
    if i >= n:
        return None
    h = p[i]
    i += 1
    length = h & 0x0F
    if h & 0x80:
        if i >= n:
            return None
        length = length << 8 | p[i]
        i += 1
    end = i + length
    if end > n:
        return None
    commands, running, first = [], 0, True
    while i < end:
        if not first or h & 0x20:               # a delta time: up to 4 bytes, the last without its top bit
            k = 0
            while i < end and p[i] & 0x80 and k < 3:
                i, k = i + 1, k + 1
            i += 1
            if i >= end:
                break
        first = False
        s = p[i]
        if s & 0x80:
            i += 1
            if s >= 0xF8:                       # real-time: running status is kept
                commands.append((s, 0, 0))
                continue
            if s == SYSEX:                      # to its end (F7), a segment's end (F0) or a cancel (F4)
                while i < end and p[i] not in (SYSEX_END, SYSEX, 0xF4):
                    i += 1
                i += 1
                running = 0
                continue
            running = s if s < 0xF0 else 0
        elif not running:
            return None                         # data with no status before it
        else:
            s = running
        d = data_bytes(s)
        if d < 0 or i + d > end:
            return None
        commands.append((s, p[i] if d > 0 else 0, p[i + 1] if d > 1 else 0))
        i += d
    return commands


class RtpMidiSession:
    """One host's end of rtpMIDI sessions, feeding `source` (a MidiClockSource). `name` is what
    the host answers invitations as. Call receive() for each packet; send back what it returns."""

    def __init__(self, source, name="Magic LumenSynth", ssrc=None):
        self.source, self.name = source, name
        self.ssrc = random.getrandbits(32) if ssrc is None else ssrc
        self.peer = None            # the session's name, while one is open
        self.seq = random.getrandbits(16)       # the next packet's RTP sequence number

    def packet(self, messages, now):
        """An RTP-MIDI packet carrying channel messages [(status, d1, d2)] to the session (sent
        from the data port), at `now` (the host's seconds): the first command without a delta
        time, the rest each after a zero one."""
        body = b"\0".join(bytes(m) for m in messages)
        n = len(body)
        section = bytes([0x80 | n >> 8, n & 0xFF]) if n > 15 else bytes([n])
        header = struct.pack(">BBHII", 0x80, 0x61, self.seq, int(now * 10000) & 0xFFFFFFFF, self.ssrc)
        self.seq = (self.seq + 1) & 0xFFFF
        return header + section + body

    def receive(self, port, packet, now):
        """A packet on the control (0) or data (1) port at `now` (the host's seconds): the
        reply to send back to its sender, or None."""
        if len(packet) >= 4 and packet[:2] == b"\xff\xff":
            return self._exchange(port, packet, now)
        if port == 1:
            for status, d1, d2 in parse_rtp(packet) or ():
                self.source.message(status, d1, d2, now)
        return None

    def _exchange(self, port, packet, now):
        cmd = packet[2:4]
        if cmd == b"CK":            # clock sync, the first of three: answered with our time added (100 us)
            if len(packet) < 36 or packet[8] != 0:
                return None
            theirs = struct.unpack(">Q", packet[12:20])[0]
            return b"\xff\xffCK" + struct.pack(">IB3xQQQ", self.ssrc, 1, theirs, int(now * 10000), 0)
        if len(packet) < 16:
            return None
        token = struct.unpack(">I", packet[8:12])[0]
        if cmd == b"IN":            # an invitation, on each port in turn: accepted
            if port == 0:
                self.peer = packet[16:].split(b"\0")[0].decode("utf-8", "replace") or "rtpMIDI"
                log.info("rtpMIDI: session %r", self.peer)
            return (b"\xff\xffOK" + struct.pack(">III", 2, token, self.ssrc)
                    + self.name.encode("utf-8") + b"\0")
        if cmd == b"BY":
            if self.peer is not None:
                log.info("rtpMIDI: session %r ended", self.peer)
            self.peer = None
            self.source.forget()
        return None


class MidiClockSource(ClockSource):
    """Fed on its reader's thread, read by the master clock on the frame thread: under a lock of its
    own, held only while the tracker counts. The listeners are called outside it (they may take
    Host.lock, which the frame thread holds as it reads the tempo)."""

    def __init__(self, id, reach):
        self.id, self.reach = id, reach
        self._heard = []            # the channel messages of the bytes being read
        self.tracker = MidiClock(forward=lambda *message: self._heard.append(message))
        self.listeners = []         # called with (port: this source's id, status, d1, d2, when) per channel message
        self._lock = threading.Lock()

    def receive(self, data, now):
        """MIDI bytes that arrived at `now`."""
        self._take(self.tracker.feed, data, now)

    def message(self, status, d1=0, d2=0, now=0.0):
        self._take(self.tracker.message, status, d1, d2, now)

    def forget(self):
        """Its sender is gone: the tempo starts again from the next pulses."""
        with self._lock:
            self.tracker.forget()

    def _take(self, read, *args):
        with self._lock:
            read(*args)
            heard, self._heard = self._heard, []
        for status, d1, d2, now in heard:
            for fn in list(self.listeners):
                fn(self.id, status, d1, d2, now)

    def alive(self, now):
        with self._lock:
            t = self.tracker
            return t.last_pulse is not None and fresh(now - t.last_pulse, t.bpm)

    def bpm(self, now):
        with self._lock:
            return self.tracker.bpm

    def beat(self, now):
        with self._lock:
            return self.tracker.played_beats(now)


def rtpmidi_source():
    return MidiClockSource(RTPMIDI, "network")


def usb_midi_source():
    return MidiClockSource(USB_MIDI, "local")


class ProcessPriority:
    """This process's priority class (Windows' GetPriorityClass and SetPriorityClass); elsewhere
    get() is None and set() does nothing."""

    def __init__(self):
        self._k = ctypes.windll.kernel32 if sys.platform == "win32" else None
        if self._k is not None:
            self._k.GetCurrentProcess.restype = ctypes.c_void_p
            self._k.GetPriorityClass.argtypes = [ctypes.c_void_p]
            self._k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]

    def get(self):
        if self._k is None:
            return None
        return self._k.GetPriorityClass(self._k.GetCurrentProcess()) or None     # 0: it failed

    def set(self, value):
        if self._k is not None and value:
            self._k.SetPriorityClass(self._k.GetCurrentProcess(), value)


@contextlib.contextmanager
def kept(priority):
    """Puts the process priority back as it was once the block is done (#718): on Windows 11 with
    Windows MIDI Services, winmm's MIDI driver (wdmaud2.drv) raises the whole process that opens a
    port to High, and the app's frames, GL and web view then outran every normal program (the
    keyboard lagged across the system)."""
    before = priority.get()
    try:
        yield
    finally:
        if before is not None and priority.get() != before:
            log.info("USB MIDI: the MIDI driver raised the process priority; put it back")
            priority.set(before)


def _rtmidi_in():
    import rtmidi
    return rtmidi.MidiIn()


def _rtmidi_out():
    import rtmidi
    return rtmidi.MidiOut()


def device_name(port):
    """A MIDI port's device: its name without the number the OS adds (Windows numbers each
    port, so a device's input and output differ only by it)."""
    return port.rstrip("0123456789").rstrip()


class UsbMidiInput:
    """Reads one MIDI input port into `source` (a MidiClockSource on `host`'s master clock),
    and sends MIDI feedback (midimap.py) to the same device's output port, if it has one.
    `now`: the host's clock in seconds. `midi_in`, `midi_out`: make the port reader and writer
    (python-rtmidi's MidiIn and MidiOut by default; tests pass fakes). `priority`: the process
    priority each open leaves as it found (ProcessPriority by default; see kept)."""

    def __init__(self, host, source, now, midi_in=_rtmidi_in, midi_out=_rtmidi_out, priority=None):
        self.host, self.source, self.now = host, source, now
        self.priority = ProcessPriority() if priority is None else priority   # kept as it was (#718)
        source.listeners.append(host.midi_map.arrived)
        self._make = midi_in
        self._make_out = midi_out
        self._in = self._out = None
        self.port = None
        self.out_port = None        # the output port feedback goes to, while open
        self.error = ""

    def _reader(self):
        if self._in is None:
            try:
                self._in = self._make()
            except ImportError:
                self.error = "USB MIDI needs python-rtmidi (pip install python-rtmidi)"
                return None
            except Exception as e:      # the OS's MIDI service failed to start
                self.error = f"MIDI isn't available: {e}"
                return None
        return self._in

    def ports(self):
        """The MIDI input ports the OS lists; none without python-rtmidi."""
        reader = self._reader()
        return reader.get_ports() if reader is not None else []

    def open(self, name):
        """Read the port called `name`; True if it opened."""
        self.close()
        reader = self._reader()
        if reader is None:
            return False
        names = reader.get_ports()
        if name not in names:
            self.error = f"there is no MIDI port {name!r}"
            return False
        try:
            with kept(self.priority):
                reader.open_port(names.index(name))
        except Exception as e:          # Windows lets one app at a time open a port
            self.error = f"can't open MIDI port {name!r} (another app may have it): {e}"
            return False
        reader.ignore_types(sysex=True, timing=False, active_sense=True)    # timing: MIDI clock
        reader.set_callback(self._message)
        self.port, self.error = name, ""
        log.info("USB MIDI: reading %s", name)
        self._open_out(name)
        return True

    def _open_out(self, name):
        """Open the output port of the device `name` reads from, and give it to the MIDI map's
        feedback; without one, feedback has nowhere to go and the input works on."""
        try:
            if self._out is None:
                self._out = self._make_out()
            names = self._out.get_ports()
            found = [i for i, n in enumerate(names) if device_name(n) == device_name(name)]
            if not found:
                return
            with kept(self.priority):
                self._out.open_port(found[0])
        except Exception as e:          # no python-rtmidi output, the port is taken, ...
            log.warning("USB MIDI: no feedback to %s: %s", name, e)
            return
        self.out_port = names[found[0]]
        log.info("USB MIDI: feedback to %s", self.out_port)
        self.host.midi_map.connect(self.source.id, self._send)

    def _send(self, status, d1, d2):
        self._out.send_message([status, d1, d2])

    def close(self):
        if self.port is not None:
            self._in.cancel_callback()
            self._in.close_port()
            self.port = None
        if self.out_port is not None:
            self.host.midi_map.disconnect(self.source.id)
            self._out.close_port()
            self.out_port = None

    def status(self):
        return {"port": self.port, "feedback": self.out_port, "error": self.error}

    def _message(self, event, data=None):
        now = self.now()
        message, _delta = event
        self.source.receive(bytes(message), now)


class RtpMidiServer:
    """rtpMIDI's two UDP ports (the control port and the data port after it) on every
    interface, read on a thread into `session` (an RtpMidiSession feeding `source`), which answers
    the session's clock sync and invitations at once. `now`: the host's clock in seconds. A computer reaches the host by adding its
    address and port to its rtpMIDI (Windows) or Audio MIDI Setup (macOS) directory and
    connecting; no driver is needed on the host's side."""

    def __init__(self, host, source, now, name="Magic LumenSynth"):
        self.host, self.now = host, now
        source.listeners.append(host.midi_map.arrived)
        self.session = RtpMidiSession(source, name=name)
        self.peer_data = None       # the session's data port (address, port): where feedback goes
        self.socks = None
        self.thread = None
        self.port = None
        self.error = ""

    def start(self, port=RTPMIDI_PORT):
        """Listen on `port` and the one after it; False (and error says why) if either is taken."""
        self.stop()
        self.error = ""
        socks = []
        for p in (int(port), int(port) + 1):
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                s.bind(("0.0.0.0", p))      # all interfaces: the sender is on the network
            except OSError as e:
                s.close()
                for other in socks:
                    other.close()
                self.error = f"rtpMIDI can't listen on UDP {p}: {e}"
                log.warning(self.error)
                return False
            socks.append(s)
        self.socks, self.port = socks, int(port)
        self.thread = threading.Thread(target=self._loop, args=(socks,), daemon=True)
        self.thread.start()
        log.info("rtpMIDI: listening on UDP %d and %d", self.port, self.port + 1)
        return True

    def stop(self):
        if self.socks:
            socks, self.socks = self.socks, None
            if self.thread:
                self.thread.join(timeout=2)     # it sees socks change within its select's timeout
            for s in socks:
                s.close()
        if self.peer_data is not None:
            self.peer_data = None
            self.host.midi_map.disconnect(self.session.source.id)
        self.port = None

    def status(self):
        return {"running": self.socks is not None, "port": self.port, "session": self.session.peer,
                "error": self.error}

    def _loop(self, socks):
        while self.socks is socks:
            try:
                ready, _, _ = select.select(socks, [], [], 0.2)
            except (OSError, ValueError):
                break
            for s in ready:
                try:
                    data, sender = s.recvfrom(2048)
                except OSError:                 # e.g. Windows' "port unreachable" after a reply
                    continue
                reply = self.session.receive(socks.index(s), data, self.now())
                if reply:
                    try:
                        s.sendto(reply, sender)
                    except OSError:
                        pass
                self._feedback(socks, s, data, sender)

    def _feedback(self, socks, s, data, sender):
        """MIDI feedback (midimap.py) goes to the session's data port, from ours, once its
        invitation there is accepted (after the OK, so the peer has the session first), and
        stops when the session ends."""
        if self.session.peer is not None and s is socks[1] and data[:4] == b"\xff\xffIN":
            self.peer_data = sender
            self.host.midi_map.connect(self.session.source.id, self._send)
        elif self.session.peer is None and self.peer_data is not None:
            self.peer_data = None
            self.host.midi_map.disconnect(self.session.source.id)

    def _send(self, status, d1, d2):
        socks, peer = self.socks, self.peer_data
        if socks and peer:
            socks[1].sendto(self.session.packet([(status, d1, d2)], self.now()), peer)
