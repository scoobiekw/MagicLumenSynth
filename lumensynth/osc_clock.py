"""The master clock's OSC network sources (#57): Hybrid Labs Pulse and Resolume's tempo
controller, both listened for on the host's OSC port. Every OSC message reaches them through
Host.apply_control_message, which offers it to the clock sources (MasterClock.handle).

Ported from LiquidTurntable (C:\\Software\\LiquidTurntable, scoobiekw/LiquidTurntable): the
handlers in src/osc.cpp (onBpm, onTempoController, onBeat, onMeasure and the dispatch table)
and src/ledcore/beat.h, where Pulse's messages were checked on the wire at 120 BPM. The
master clock's rules (clock.py) decide who leads; these only turn messages into beats and tempo.

Pulse (Hybrid Constructs' Pulse, the spec's "Hybrid Labs Pulse"): Preferences > OSC, "OSC Output
Mapping", https://hybridconstructs.com/support/pulse/preferences. Its default addresses:
    /beat      every beat: an int, the beat's index in a 4/4 bar (0 is the downbeat)
    /measure   the position in the bar, in beats (a float, about 30 a second, wrapping to 0 on
               each downbeat)
    /bpm       the current tempo (a float, sent when it changes)
    /confidence  how sure Pulse is (taken and not used)
The argument shapes are LiquidTurntable's capture (beat.h); the manual doesn't state them. Its
output port defaults to 3335: set it to the host's OSC port. As in LiquidTurntable, /beat's index
is not used (it assumes 4/4; the host's beats per bar says where a beat falls), and /measure
sets the phase between beats without counting them.

Resolume Arena / Avenue: https://resolume.com/support/en/osc (OSC output, Preferences > OSC;
Shortcuts > Edit OSC picks what is sent) and its address list
https://resolume.com/download/Manual/OSC/OSC%20list.txt:
    /composition/tempocontroller/tempo   the tempo, a float 0-1 over 20-500 BPM
Resolume's docs don't give the tempo's range. The linear 20-500 BPM (LiquidTurntable's
mapTempoController(), src/ledcore/unit/tempo.cpp) was measured on Resolume Arena 7.29: it
answered 0.16227 while showing 97.89 BPM, and 20 + 0.16227 * 480 = 97.89. Resolume sends no
beats, so it is a tempo-only source: the master counts beats at its tempo.

Resolume sends the tempo only when it changes (Arena 7.29 sent nothing in 10 s idle), so a
steady tempo would look like silence. So the host asks (the status check,
scoobiekw/LiquidTurntable#44): while "resolume" is in the clock's priority list, ResolumePoll
sends `/composition/tempocontroller/tempo "?"` to Resolume's OSC input (127.0.0.1:7000 by
default, Resolume's own default) every 0.5 s. Resolume answers at once, but to its OSC output
target (Preferences > OSC), not to the socket that asked, so ResolumePoll also listens on
Resolume's output port (3335 by default, as on the rig measured, often a broadcast that Pulse
and other tools share: the socket is bound with SO_REUSEADDR). A tempo from Resolume pointed
at the host's own OSC port counts too. Each answer keeps it alive, so it counts as gone after
3 unanswered queries (1.5 s), not the 60 s of a tempo-only sender.
"""
import math
import socket
import threading
import time

from .clock import BeatSource, valid_bpm
from .osc import build_message, parse_packet

PULSE_BEAT = "/beat"
PULSE_MEASURE = "/measure"
PULSE_BPM = "/bpm"
PULSE_CONFIDENCE = "/confidence"
RESOLUME_TEMPO = "/composition/tempocontroller/tempo"
RESOLUME_BPM_RANGE = (20.0, 500.0)      # what the tempo controller's 0-1 maps onto
RESOLUME_INPUT = ("127.0.0.1", 7000)    # Resolume's OSC input, as it comes (Preferences > OSC)
RESOLUME_OUTPUT_PORT = 3335             # where its answers are listened for (its output target)
QUERY_INTERVAL = 0.5                    # seconds between status checks
TIMEOUT_QUERIES = 3                     # unanswered status checks before Resolume counts as gone
QUERY = build_message(RESOLUME_TEMPO, "?")


def _number(args):
    """The first argument as a finite float (OSC int or float), else None."""
    v = args[0] if args else None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


class PulseSource(BeatSource):
    """Pulse's OSC beat and tempo. Pulse's /measure wraps a little before or after the /beat it
    goes with arrives, so each beat and each position goes to the beat nearest where this
    source's clock already is (as a tap does, beat.h's localTap): its count never steps back."""

    def __init__(self):
        super().__init__("pulse", "network")

    def handle(self, address, args, now):
        name = address.lower().rstrip("/")
        if name == PULSE_BEAT:
            self.on_beat(now, self._nearest(now))
            return True
        if name == PULSE_MEASURE:
            v = _number(args)
            if v is None:
                return False
            self.on_position(now, v)
            return True
        if name == PULSE_BPM:
            v = _number(args)
            return v is not None and self.on_bpm(now, v)
        return name == PULSE_CONFIDENCE

    def _position(self, now):
        """Where this source's clock is now, while its beats are fresh; else None."""
        bpm, clock = self.bpm(now), self.clock
        if clock.last_beat is None or not clock.fresh(now, bpm):
            return None
        return clock.position(now, bpm)

    def _nearest(self, now):
        """The count of a beat falling now: the whole beat nearest the clock's position, else
        (the first beat, or after silence) the next count."""
        position = self._position(now)
        return None if position is None else math.floor(position + 0.5)

    def on_position(self, now, position):
        """A bar position: its fraction is the phase. Put the clock at the position with that
        phase nearest where it is, so a /measure that wraps before its /beat doesn't step back."""
        here, bpm = self._position(now), self.bpm(now)
        if here is None or not valid_bpm(bpm):
            return
        frac = position - math.floor(position)
        there = here + ((frac - here) + 0.5) % 1.0 - 0.5
        self.clock.count = math.floor(there)
        self.clock.anchor = now - (there - self.clock.count) * 60.0 / bpm


def _is_port(port):
    return not isinstance(port, bool) and isinstance(port, (int, float)) and port == int(port) \
        and 1 <= port <= 65535


class ResolumeSource(BeatSource):
    """Resolume's tempo controller tempo: 0-1 onto 20-500 BPM (tempo.cpp's mapTempoController);
    anything outside 0-1 is not a tempo. A tempo-only source (BeatSource's rules), alive for
    TIMEOUT_QUERIES status checks after its last tempo. `address` and `port` are Resolume's OSC
    input, where the status checks go; `listen_port` is Resolume's OSC output port, where its
    answers come back."""

    def __init__(self, interval=QUERY_INTERVAL):
        super().__init__("resolume", "network")
        self.address, self.port = RESOLUME_INPUT
        self.listen_port = RESOLUME_OUTPUT_PORT
        self.interval = float(interval)
        self.tempo_timeout = TIMEOUT_QUERIES * self.interval

    def set_address(self, address):
        """Resolume's host name or IP; True if it is one (a non-empty string)."""
        if not isinstance(address, str) or not address.strip():
            return False
        self.address = address.strip()
        return True

    def set_port(self, port):
        """Resolume's OSC input port, 1-65535; True if it is one."""
        if not _is_port(port):
            return False
        self.port = int(port)
        return True

    def set_listen_port(self, port):
        """The port Resolume's answers come to (its OSC output), 1-65535; True if it is one."""
        if not _is_port(port):
            return False
        self.listen_port = int(port)
        return True

    def handle(self, address, args, now):
        if address.lower().rstrip("/") != RESOLUME_TEMPO:
            return False
        v = _number(args)
        if v is None or not 0.0 <= v <= 1.0:
            return False
        low, high = RESOLUME_BPM_RANGE
        return self.on_bpm(now, low + v * (high - low))


class UdpSender:
    """Sends OSC packets over UDP from a socket of its own, opened on the first send."""

    def __init__(self):
        self.sock = None

    def send(self, data, target):
        if self.sock is None:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.sendto(data, target)

    def close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None


class ResolumePoll:
    """The status check: asks Resolume for its tempo every `interval` while "resolume" is in the
    host's clock priority list, and listens for the answers on the source's listen_port.
    tick(now) sends a query if one is due (tests call it with their own time); start() runs the
    queries and the listener on threads of their own, the queries at `clock` time; stop() ends
    them. `sender` has send(data, (address, port)) and close() (UdpSender; tests give a fake).
    An answer goes to the host's control path (apply_control_message), as if it had come in on
    the host's OSC port; other messages on the listener (Pulse's, sharing a broadcast) are left
    to whoever else listens there."""

    def __init__(self, host, source, sender=None, clock=time.monotonic):
        self.host, self.source = host, source
        self.sender = UdpSender() if sender is None else sender
        self.clock = clock
        self.sent = 0
        self.error = ""
        self.listen_error = ""
        self.listening = None       # the port the listener is bound to, while it is
        self._due = None            # when the next query is due; None: the next tick sends one
        self._threads = []
        self._stop = threading.Event()

    def tick(self, now):
        """Send a query if "resolume" is listed and one is due at `now`; True if it sent one."""
        with self.host.lock:
            listed = self.source.id in self.host.clock.priority
            target, interval = (self.source.address, self.source.port), self.source.interval
        if not listed:
            self._due = None
            return False
        if self._due is not None and now < self._due:
            return False
        # on the beat of the interval, not drifting by how late each tick runs; a stall restarts it
        self._due = now + interval if self._due is None or now >= self._due + interval else self._due + interval
        try:
            self.sender.send(QUERY, target)
        except OSError as e:        # an address that doesn't resolve, a network that's down
            self.error = f"can't ask Resolume at {target[0]}:{target[1]} for its tempo: {e}"
            return False
        self.sent += 1
        self.error = ""
        return True

    def start(self):
        """Run the status check and the listener on threads of their own until stop(). Starting
        it again does nothing."""
        if self._threads:
            return
        self._stop.clear()
        self._threads = [threading.Thread(target=self._loop, name="resolume-status-check", daemon=True),
                         threading.Thread(target=self._listen, name="resolume-listener", daemon=True)]
        for t in self._threads:
            t.start()

    def _loop(self):
        while not self._stop.is_set():
            self.tick(self.clock())
            due = self._due
            wait = self.source.interval if due is None else due - self.clock()
            self._stop.wait(min(max(wait, 0.001), self.source.interval))

    def _bind(self, port):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)    # shared with Pulse and others
            s.bind(("0.0.0.0", port))
        except OSError:
            s.close()
            raise
        s.settimeout(0.25)
        return s

    def _listen(self):
        """Take Resolume's tempo from its output port; rebind when listen_port changes."""
        sock = None
        try:
            while not self._stop.is_set():
                port = self.source.listen_port
                if port != self.listening:
                    if sock is not None:
                        sock.close()
                        sock, self.listening = None, None
                    try:
                        sock = self._bind(port)
                        self.listening, self.listen_error = port, ""
                    except OSError as e:
                        self.listen_error = f"can't listen for Resolume on UDP {port}: {e}"
                        self._stop.wait(1.0)
                        continue
                try:
                    data, _ = sock.recvfrom(65536)
                except socket.timeout:
                    continue
                except OSError:
                    continue
                try:
                    messages = list(parse_packet(data))
                except Exception:      # a malformed packet
                    continue
                for address, args in messages:
                    if address.lower().rstrip("/") == RESOLUME_TEMPO and _number(args) is not None:
                        self.host.apply_control_message(address, args)
        finally:
            if sock is not None:
                sock.close()
            self.listening = None

    def stop(self):
        """Stop the threads (if they run) and close the sender."""
        threads, self._threads = self._threads, []
        self._stop.set()
        for t in threads:
            t.join(timeout=2)
        self.sender.close()

    def status(self):
        return {"address": self.source.address, "port": self.source.port,
                "listen_port": self.source.listen_port, "listening": self.listening,
                "running": bool(self._threads), "sent": self.sent, "error": self.error,
                "listen_error": self.listen_error}
