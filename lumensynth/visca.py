"""VISCA over IP (scoobiekw/MagicLumenSynth#274): the bytes, and a client that talks to one camera
on a thread of its own, so a camera that stops answering never stalls a frame.

Sony's VISCA over IP is UDP, port 52381 by default: each datagram is an 8-byte header (payload
type, payload length, sequence number; big-endian) and a VISCA message. A command (type 0x0100)
is answered by an acknowledgement (`90 4y FF`) and later a completion (`90 5y FF`), an inquiry
(0x0110) by `90 50 ... FF`, either by an error (`90 6y ee FF`; ee 02 is a syntax error: the camera
doesn't know it). Every reply (0x0111) carries a sequence number, but not always its message's: the
Tongveo answers pipelined inquiries each with the latest one sent. So replies are matched to what
was sent in order, as cameras answer: an acknowledgement to the oldest command awaiting one, an
inquiry's answer to the inquiry awaiting one of its length (only one of each length is asked at a
time; any before it are lost), an error to the oldest message of either. A control message (0x0200, payload 01) resets the
sequence; its reply is 0x0201.

What the cameras really do (docs/ptz-calibration.md; the Tongveo measured on #274): the
completion can come with the acknowledgement, before the head has moved, so the client never
waits for it, and whether a camera is still comes from readback; an absolute move may ignore its
speed; replies come on a ~50 ms tick; inquiries can be pipelined (sent together, answered within
~80 ms), which is how readback reaches 5 Hz.

The Client keeps one slot per kind of command (pan/tilt, zoom, ...): setting a slot replaces what
was waiting there (coalesced: always the newest value), and the slots are sent in the order they
were first set, at most `rate` commands a second, each only once the previous command's
acknowledgement (or error) has come or ACK_TIMEOUT has passed. Stop (`urgent`) empties the
movement slots and goes out at once. Every POLL seconds it sends the readback inquiries together
and keeps what comes back (raw 16-bit values: the camera's profile, ptz.py, decodes them).
"""
import logging
import socket
import struct
import threading
import time

log = logging.getLogger("lumensynth.visca")

PORT = 52381
COMMAND, INQUIRY, REPLY, CONTROL, CONTROL_REPLY = 0x0100, 0x0110, 0x0111, 0x0200, 0x0201
RATE = 20.0             # commands a second, at most, per camera (the module's command_rate)
CROSSED = 200, 4        # raw units a zoom's or focus's answer jumps before it may be the other's, and how many in a row are its own
POLL = 0.2              # seconds between readbacks: 5 a second
ACK_TIMEOUT = 0.3       # seconds: a command whose acknowledgement hasn't come by then is let go
TURN_GAP = 0.05         # seconds from the stop to the zoom drive the other way (_step)
ANSWERING = 2.0         # seconds: a camera that has replied within this is answering: longer than
                        # ptz_learn.LOST, so a slow reply or a busy PC doesn't flicker the status;
                        # the sweep counts LOST from its start, so it never gives up at once (#426)
SYNTAX_ERROR = 0x02
RETRY = 2.0             # seconds between tries to reach a camera that couldn't be found

# Pan/tilt drive directions (81 01 06 01 VV WW XX YY FF)
LEFT, RIGHT, UP, DOWN, HOLD = 0x01, 0x02, 0x01, 0x02, 0x03
PAN_SPEED_MOST, TILT_SPEED_MOST, ZOOM_SPEED_MOST = 0x18, 0x17, 0x07


def nibbles(value, n=4):
    """`value` as n nibbles (0p 0q 0r 0s), two's complement in 4n bits: VISCA's positions."""
    value = int(value) & ((1 << (4 * n)) - 1)
    return bytes((value >> (4 * (n - 1 - i))) & 0x0F for i in range(n))


def from_nibbles(data):
    """Nibbles (0p 0q 0r 0s ...) -> the unsigned value they spell."""
    v = 0
    for b in data:
        v = (v << 4) | (b & 0x0F)
    return v


def signed16(v):
    return v - 0x10000 if v & 0x8000 else v


# ---------------------------------------------------------------- commands (address 1: 0x81)
def pan_tilt_drive(pan_dir, tilt_dir, pan_speed=1, tilt_speed=1):
    """Drive: pan LEFT/RIGHT/HOLD and tilt UP/DOWN/HOLD at speeds 1..PAN_SPEED_MOST and
    1..TILT_SPEED_MOST (speed mode)."""
    return bytes([0x81, 0x01, 0x06, 0x01, _clamp(pan_speed, 1, PAN_SPEED_MOST),
                  _clamp(tilt_speed, 1, TILT_SPEED_MOST), pan_dir, tilt_dir, 0xFF])


def pan_tilt_stop():
    return pan_tilt_drive(HOLD, HOLD)


def pan_tilt_absolute(pan, tilt, pan_speed=PAN_SPEED_MOST, tilt_speed=TILT_SPEED_MOST):
    """Go to raw position (pan, tilt), signed 16-bit (an unsigned camera's fit below 0x8000)."""
    return bytes([0x81, 0x01, 0x06, 0x02, _clamp(pan_speed, 1, PAN_SPEED_MOST),
                  _clamp(tilt_speed, 1, TILT_SPEED_MOST)]) + nibbles(pan) + nibbles(tilt) + b"\xFF"


def zoom_drive(direction, speed=0):
    """Zoom tele (+1), wide (-1) at speed 0..ZOOM_SPEED_MOST, or stop (0)."""
    if direction == 0:
        return bytes([0x81, 0x01, 0x04, 0x07, 0x00, 0xFF])
    return bytes([0x81, 0x01, 0x04, 0x07, (0x20 if direction > 0 else 0x30) | _clamp(speed, 0, ZOOM_SPEED_MOST), 0xFF])


def zoom_stop():
    return zoom_drive(0)


def zoom_way(payload):
    """A zoom drive's direction (+1 tele, -1 wide, 0 a stop), or None for any other command."""
    if payload[:4] != b"\x81\x01\x04\x07":
        return None
    return {0x20: 1, 0x30: -1}.get(payload[4] & 0xF0, 0)


def zoom_absolute(z):
    return bytes([0x81, 0x01, 0x04, 0x47]) + nibbles(z) + b"\xFF"


def focus_mode(mode):
    """"auto" or "manual"."""
    return bytes([0x81, 0x01, 0x04, 0x38, FOCUS_MODES[mode], 0xFF])


def focus_one_push():
    return bytes([0x81, 0x01, 0x04, 0x18, 0x01, 0xFF])


def focus_drive(direction, speed=0):
    """Focus far (+1), near (-1) at speed 0..7, or stop (0)."""
    if direction == 0:
        return bytes([0x81, 0x01, 0x04, 0x08, 0x00, 0xFF])
    return bytes([0x81, 0x01, 0x04, 0x08, (0x20 if direction > 0 else 0x30) | _clamp(speed, 0, 7), 0xFF])


def focus_absolute(f):
    return bytes([0x81, 0x01, 0x04, 0x48]) + nibbles(f) + b"\xFF"


def exposure_mode(mode):
    """One of EXPOSURE_MODES' names (AE mode)."""
    return bytes([0x81, 0x01, 0x04, 0x39, EXPOSURE_MODES[mode], 0xFF])


def _direct(code, v):
    """A setting's direct command, `81 01 04 cc 00 00 0p 0q FF` (gain, shutter, iris, R/B gain)."""
    return bytes([0x81, 0x01, 0x04, code, 0x00, 0x00]) + nibbles(v, 2) + b"\xFF"


SETTING_CODES = {"gain": 0x4C, "shutter": 0x4A, "iris": 0x4B, "red_gain": 0x43, "blue_gain": 0x44}


def setting(name, v):
    """gain, shutter, iris, red_gain or blue_gain to raw position v."""
    return _direct(SETTING_CODES[name], v)


def white_balance_mode(mode):
    """One of WHITE_BALANCE_MODES' names."""
    return bytes([0x81, 0x01, 0x04, 0x35, WHITE_BALANCE_MODES[mode], 0xFF])


def white_balance_one_push():
    """One-push white balance's trigger (in its one_push mode)."""
    return bytes([0x81, 0x01, 0x04, 0x10, 0x05, 0xFF])


def home():
    return bytes([0x81, 0x01, 0x06, 0x04, 0xFF])


def preset_recall(n):
    return bytes([0x81, 0x01, 0x04, 0x3F, 0x02, _clamp(n, 0, 0xFF), 0xFF])


def preset_store(n):
    return bytes([0x81, 0x01, 0x04, 0x3F, 0x01, _clamp(n, 0, 0xFF), 0xFF])


FOCUS_MODES = {"auto": 0x02, "manual": 0x03}
EXPOSURE_MODES = {"auto": 0x00, "manual": 0x03, "shutter_priority": 0x0A, "iris_priority": 0x0B}
WHITE_BALANCE_MODES = {"auto": 0x00, "indoor": 0x01, "outdoor": 0x02, "one_push": 0x03, "manual": 0x05}


# ---------------------------------------------------------------- inquiries
PAN_TILT_INQUIRY = bytes([0x81, 0x09, 0x06, 0x12, 0xFF])
ZOOM_INQUIRY = bytes([0x81, 0x09, 0x04, 0x47, 0xFF])
FOCUS_INQUIRY = bytes([0x81, 0x09, 0x04, 0x48, 0xFF])


def read_pan_tilt(reply):
    """`90 50 0w 0w 0w 0w 0z 0z 0z 0z FF` -> {"pan", "tilt"} raw, unsigned 16-bit, or None."""
    if len(reply) < 11 or reply[1] != 0x50:
        return None
    return {"pan": from_nibbles(reply[2:6]), "tilt": from_nibbles(reply[6:10])}


def read_four(name):
    """A reader of `90 50 0p 0q 0r 0s FF` -> {name: raw}."""
    def read(reply):
        if len(reply) < 7 or reply[1] != 0x50:
            return None
        return {name: from_nibbles(reply[2:6])}
    return read


def read_one(name):
    """A reader of `90 50 pp FF` (a mode) -> {name: pp}."""
    def read(reply):
        if len(reply) < 4 or reply[1] != 0x50:
            return None
        return {name: reply[2]}
    return read


def _inquiry(code):
    return bytes([0x81, 0x09, 0x04, code, 0xFF])


# name -> (inquiry, its reader, its reply's length). Settings come back as raw values: a mode's
# byte (FOCUS_MODES, ...; a camera may answer one outside them, as the Tongveo's white balance
# does, EE) or a position.
READBACK = {"pan_tilt": (PAN_TILT_INQUIRY, read_pan_tilt, 11), "zoom": (ZOOM_INQUIRY, read_four("zoom"), 7),
            "focus": (FOCUS_INQUIRY, read_four("focus"), 7),
            "focus_mode": (_inquiry(0x38), read_one("focus_mode"), 4),
            "exposure": (_inquiry(0x39), read_one("exposure"), 4),
            "white_balance": (_inquiry(0x35), read_one("white_balance"), 4),
            **{name: (_inquiry(code), read_four(name), 7) for name, code in SETTING_CODES.items()}}


def _clamp(v, lo, hi):
    return max(lo, min(int(v), hi))


def parse_address(text):
    """"host" or "host:port" -> (host, port), or None for none ("", "none", a bad port)."""
    text = str(text or "").strip()
    if not text or text.lower() == "none":
        return None
    host, sep, port = text.rpartition(":")
    if not sep:
        return text, PORT
    try:
        port = int(port)
    except ValueError:
        return None
    return (host, port) if host and 0 < port < 65536 else None


def header(ptype, payload, seq):
    return struct.pack(">HHI", ptype, len(payload), seq & 0xFFFFFFFF) + payload


class Client:
    """One camera over VISCA over IP (see the module docstring). `inquiries` are READBACK's keys
    to poll; `clock` stands in for time.monotonic (the thread's waits are real)."""

    def __init__(self, address, rate=RATE, inquiries=("pan_tilt", "zoom"), clock=time.monotonic):
        self.address = address          # (host, port)
        self.rate = float(rate)
        self.inquiries = tuple(inquiries)
        self.clock = clock
        self.lock = threading.Lock()
        self.slots = {}                 # kind -> payload waiting, in the order first set
        self.readback = {}              # name -> raw value, as last read
        self.read_at = None             # clock() when readback last changed or was confirmed
        self.unsupported = set()        # command kinds the camera refused (a syntax error)
        self.unread = set()             # readback names it refused: not asked for again
        self.error = None
        self.sent = []                  # (clock(), kind) of the commands sent, the last SENT_KEPT
        self.replied = None             # clock() of the last reply
        self._seq = 0
        self._target = None             # (ip, port) once the name resolves
        self._pending = []              # [(type, kind or readback name, sent at)] awaiting a reply, in order
        self._waiting = None            # the pending entry of the (rate-limited) command awaiting its ack
        self._zoom_way = 0              # which way the zoom was last sent driving (zoom_way)
        self._last_send = -1e9
        self._next_poll = 0.0
        self._urgent = []               # commands to send now, ahead of everything (Stop)
        self._once = []                 # readbacks to ask for once (ask)
        self._crossings = {}            # zoom or focus -> how many answers in a row looked like the other's
        self._asking = []               # readbacks due, each waiting for its turn (_step)
        self._closed = False
        self._sock = None
        self._thread = threading.Thread(target=self._run, name=f"visca {address[0]}:{address[1]}", daemon=True)
        self._thread.start()

    SENT_KEPT = 200

    # ---------------------------------------------------------------- from the frame thread
    def send(self, kind, payload):
        """Send `payload` as command `kind`, replacing one of that kind still waiting."""
        with self.lock:
            self.slots[kind] = bytes(payload)

    def urgent(self, payloads, clear=()):
        """Send these commands now, ahead of the rate and of any acknowledgement, dropping the
        slots `clear` (Stop)."""
        with self.lock:
            for kind in clear:
                self.slots.pop(kind, None)
            self._urgent += [bytes(p) for p in payloads]

    def ask(self, names):
        """Ask for these readbacks once (the settings, read when the camera is found)."""
        with self.lock:
            self._once += [n for n in names if n in READBACK]

    def status(self):
        """{"answering", "error", "unsupported", "unread", "readback", "read_at"} for the module."""
        with self.lock:
            now = self.clock()
            return {"answering": self.replied is not None and now - self.replied < ANSWERING,
                    "error": self.error, "unsupported": sorted(self.unsupported),
                    "unread": sorted(self.unread),
                    "readback": dict(self.readback), "read_at": self.read_at}

    def close(self, last=()):
        """Stop the thread, sending the commands `last` first (stops, so a drive doesn't run on)."""
        with self.lock:
            self._urgent += [bytes(p) for p in last]
        self._closed = True
        self._thread.join(timeout=2)

    # ---------------------------------------------------------------- the thread
    def _run(self):
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while not self._closed and not self._connect():
            for _ in range(int(RETRY / 0.05)):  # no network yet, or a name that won't resolve
                if self._closed:
                    break
                time.sleep(0.05)
        while not self._closed:
            try:
                self._step()
                self._receive(self._timeout())
            except OSError as e:                # the network went away: say so, keep trying
                with self.lock:
                    self.error = str(e)
                time.sleep(0.1)
            except Exception as e:              # a bug: say so, and keep the camera's thread going
                log.exception("VISCA %s:%s", *self.address)
                with self.lock:
                    self.error = f"internal error: {e}"
                time.sleep(0.1)
        with self.lock:
            last, self._urgent = self._urgent, []
        if self._target is not None:
            for payload in last:
                try:
                    self._send(COMMAND, payload)
                except OSError:
                    break
        self._sock.close()

    def _connect(self):
        """Find the camera and reset the sequence; False (and why, in error) if it can't yet."""
        try:
            self._target = (socket.gethostbyname(self.address[0]), self.address[1])
            self._send(CONTROL, b"\x01")        # reset the sequence
            return True
        except OSError as e:
            with self.lock:
                self.error = f"can't reach {self.address[0]}:{self.address[1]}: {e}"
            log.warning("VISCA %s (trying again in %g s)", self.error, RETRY)
            return False

    def _send(self, ptype, payload):
        self._seq = (self._seq + 1) & 0xFFFFFFFF if ptype != CONTROL else 0
        self._sock.sendto(header(ptype, payload, self._seq), self._target)
        way = zoom_way(payload) if ptype == COMMAND else None
        if way is not None:
            self._zoom_way = way
        return self._seq

    def _step(self):
        now = self.clock()
        with self.lock:
            urgent, self._urgent = self._urgent, []
        for payload in urgent:
            self._send(COMMAND, payload)
            self._pending.append((COMMAND, "urgent", now))
            self._waiting = None
            self._note_sent(now, "urgent")
        self._pending = [e for e in self._pending          # no reply in time: let it go
                         if now - e[2] <= (ACK_TIMEOUT if e[0] == COMMAND else 2 * POLL)]
        if not any(e is self._waiting for e in self._pending):
            self._waiting = None
        if self._waiting is None and now - self._last_send >= 1.0 / self.rate:
            with self.lock:
                kind = next(iter(self.slots), None)
                payload = self.slots.pop(kind) if kind is not None else None
                turning = payload is not None and (zoom_way(payload) or 0) * self._zoom_way < 0
                if turning:                     # the Tongveo acknowledges a drive the other way and
                    self.slots = {kind: payload, **self.slots}      # ignores it, unless it is stopped first
                    payload = zoom_stop()
            if payload is not None:
                self._send(COMMAND, payload)
                self._waiting = (COMMAND, kind, now)
                self._pending.append(self._waiting)
                # on the ideal beat, not when the (coarse: ~16 ms on Windows) wait ended, so the
                # rate holds on average; never earlier than one interval ago, so no burst
                interval = 1.0 / self.rate
                self._last_send = max(self._last_send + interval, now - interval)
                if turning:
                    self._last_send = max(self._last_send, now + TURN_GAP - interval)
                self._note_sent(now, kind)
        if now >= self._next_poll:
            self._next_poll = now + POLL
            with self.lock:
                once, self._once = self._once, []
            self._asking += [n for n in (*self.inquiries, *once) if n not in self._asking]
        # Answers of one length look alike, so only one of each length is awaited at a time: with zoom and
        # focus asked together, one lost answer had each take the other's from then on.
        awaited = {READBACK[e[1]][2] for e in self._pending if e[0] == INQUIRY}
        for name in list(self._asking):
            length = READBACK[name][2]
            if name in self.unread:
                self._asking.remove(name)
            elif length not in awaited:
                awaited.add(length)
                self._asking.remove(name)
                self._send(INQUIRY, READBACK[name][0])
                self._pending.append((INQUIRY, name, now))

    def _timeout(self):
        """Seconds to wait for a reply before stepping again: until the next readback or the next
        command may go, at most 20 ms (new commands are noticed that soon)."""
        now = self.clock()
        due = self._next_poll
        with self.lock:
            pending = bool(self.slots or self._urgent)
        if pending and self._waiting is None:
            due = min(due, self._last_send + 1.0 / self.rate)
        return min(max(due - now, 0.001), 0.02)

    def _note_sent(self, now, kind):
        with self.lock:
            self.sent.append((now, kind))
            del self.sent[:-self.SENT_KEPT]

    def _receive(self, timeout):
        self._sock.settimeout(timeout)
        try:
            data, _ = self._sock.recvfrom(2048)
        except socket.timeout:
            return
        except ConnectionResetError:            # Windows: an ICMP port unreachable from a send
            with self.lock:
                self.error = "the camera refused the connection (nothing on that port?)"
            return
        if len(data) < 8:
            return
        ptype = struct.unpack(">H", data[:2])[0]
        msg = data[8:]
        now = self.clock()
        with self.lock:
            self.replied, self.error = now, None
        if ptype != REPLY or len(msg) < 3:
            return
        kind = msg[1] & 0xF0
        if kind == 0x40:                        # an acknowledgement: the oldest command's
            self._answered(next((e for e in self._pending if e[0] == COMMAND), None))
        elif kind == 0x50 and len(msg) > 3:     # an inquiry's answer: the oldest of its length
            for n, e in enumerate(self._pending):
                if e[0] == INQUIRY and READBACK[e[1]][2] == len(msg):
                    self._pending = [o for o in self._pending[:n] if o[0] != INQUIRY] + self._pending[n + 1:]
                    found = READBACK[e[1]][1](msg)
                    if found is not None and not self._crossed(e[1], found):
                        with self.lock:
                            self.readback.update(found)
                            self.read_at = now
                    break
        elif kind == 0x60:                      # an error: the oldest message's
            e = self._answered(self._pending[0] if self._pending else None)
            if e is not None and msg[2] == SYNTAX_ERROR:
                with self.lock:
                    (self.unread if e[0] == INQUIRY else self.unsupported).add(e[1])
        # a completion (90 5y FF) is ignored: it may come before the move is done, or long after

    def _crossed(self, name, found):
        """Whether an answer for the zoom is the focus's, or the other way round: they look alike,
        and the Tongveo mixes them up when two programs ask it (measured 2026-12-28), as a late one
        may be. So: one that is nearer to where the other was than to where its own was, a jump away.
        CROSSED[1] of them in a row are a real jump, to a preset, say."""
        if name not in ("zoom", "focus"):
            return False
        with self.lock:
            last, other = self.readback.get(name), self.readback.get("focus" if name == "zoom" else "zoom")
        if last is None or other is None:
            return False
        jump, off = (min((found[name] - v) % 0x10000, (v - found[name]) % 0x10000) for v in (last, other))
        far, most = CROSSED
        self._crossings[name] = self._crossings.get(name, 0) + 1 if jump > far and off < jump else 0
        return 0 < self._crossings[name] < most

    def _answered(self, entry):
        if entry is not None:
            self._pending = [e for e in self._pending if e is not entry]
            if entry is self._waiting:
                self._waiting = None
        return entry
