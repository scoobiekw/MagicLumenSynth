"""A VISCA-over-IP camera for the tests (scoobiekw/MagicLumenSynth#274): a UDP server on
127.0.0.1 speaking enough Sony VISCA over IP, behaving as the Tongveo measured on #274 does:

- every command is acknowledged (`90 41 FF`) and completed (`90 51 FF`) at once, before the head
  has moved (the early completion), so stillness has to come from readback;
- an absolute pan/tilt move ignores its speed bytes and runs at ABSOLUTE_RATE; a drive (`06 01`)
  runs at the speed its bytes ask (DRIVE_RATES, counts/s, interpolated);
- the head works in STEP-count steps, and stops at its end stops (absolute moves past one are
  clamped and acknowledged, with no error);
- an inquiry is answered with where the head is now, also mid-move;
- anything it doesn't know gets a syntax error (`90 60 02 FF`);
- it replies on a `tick` (50 ms), and every reply carries the latest sequence number it has
  received, not its own message's (so pipelined inquiries' answers all carry the last one's).

It keeps every message it got (`commands`, `inquiries`: (time, payload)) for the tests to read.
`answering = False` makes it drop everything (a camera that stops answering).
"""
import socket
import struct
import threading
import time

PAN_RANGE, TILT_RANGE, ZOOM_RANGE = (0, 25100), (0, 12480), (0, 1437)
ABSOLUTE_RATE = 2000.0          # counts/s of an absolute pan/tilt move, whatever its speed
ZOOM_RATE = 350.0               # zoom units/s, absolute or at its top variable speed
DRIVE_RATES = ((1, 110.0), (8, 1550.0), (24, 2850.0))   # (speed byte, counts/s) of a drive
STEP = 2


def _nib(v, n=4):
    v &= (1 << (4 * n)) - 1
    return bytes((v >> (4 * (n - 1 - i))) & 0x0F for i in range(n))


def _val(b):
    v = 0
    for x in b:
        v = (v << 4) | (x & 0x0F)
    return v


def drive_rate(speed):
    pts = DRIVE_RATES
    if speed <= pts[0][0]:
        return pts[0][1]
    for (s0, r0), (s1, r1) in zip(pts, pts[1:]):
        if speed <= s1:
            return r0 + (r1 - r0) * (speed - s0) / (s1 - s0)
    return pts[-1][1]


class Axis:
    """One axis of the head: a position moving towards a target, or at a velocity."""

    def __init__(self, lo, hi, at, step=STEP):
        self.lo, self.hi, self.step = lo, hi, step
        self.pos = float(at)
        self.target = None          # an absolute move's
        self.rate = 0.0             # its counts/s
        self.velocity = 0.0         # a drive's (signed counts/s)

    def advance(self, dt):
        if self.target is not None:
            d = self.target - self.pos
            move = self.rate * dt
            if abs(d) <= move:
                self.pos, self.target = self.target, None
            else:
                self.pos += move if d > 0 else -move
        elif self.velocity:
            self.pos += self.velocity * dt
        if not self.lo <= self.pos <= self.hi:
            self.pos = min(max(self.pos, self.lo), self.hi)
            self.velocity, self.target = 0.0, None

    def go(self, target, rate):
        self.target = min(max(float(target), self.lo), self.hi)
        self.rate, self.velocity = rate, 0.0

    def drive(self, velocity):
        self.target, self.velocity = None, float(velocity)

    @property
    def reading(self):
        """Where it reads: whole steps."""
        return int(round(self.pos / self.step)) * self.step

    @property
    def moving(self):
        return self.target is not None or bool(self.velocity)


class FakeCamera:
    def __init__(self, pan=12550, tilt=6240, zoom=0, focus=0, tick=0.05,
                 pan_range=PAN_RANGE, tilt_range=TILT_RANGE, zoom_range=ZOOM_RANGE):
        self.pan = Axis(*pan_range, pan)
        self.tilt = Axis(*tilt_range, tilt)
        self.zoom = Axis(*zoom_range, zoom, step=1)
        self.focus = focus
        self.tick = tick                # seconds between its batches of replies (the camera's reply tick)
        self._replies = []              # (address, payload type, payload) waiting for the tick
        self._latest = 0                # the latest sequence number received
        self.answering = True
        self.commands, self.inquiries, self.controls = [], [], []
        self.lock = threading.Lock()
        self._t = time.monotonic()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.05)
        self.port = self.sock.getsockname()[1]
        self.address = f"127.0.0.1:{self.port}"
        self._closed = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self._closed = True
        self._thread.join(timeout=2)
        self.sock.close()

    # ---------------------------------------------------------------- what the tests read
    def advance(self):
        with self.lock:
            now = time.monotonic()
            dt, self._t = now - self._t, now
            for a in (self.pan, self.tilt, self.zoom):
                a.advance(dt)

    def position(self):
        """(pan, tilt, zoom) as the camera reads them now."""
        self.advance()
        return self.pan.reading, self.tilt.reading, self.zoom.reading

    def moving(self):
        self.advance()
        return any(a.moving for a in (self.pan, self.tilt, self.zoom))

    def commands_since(self, t=0.0):
        with self.lock:
            return [p for at, p in self.commands if at >= t]

    # ---------------------------------------------------------------- the server
    def _run(self):
        next_tick = time.monotonic() + self.tick
        while not self._closed:
            self.sock.settimeout(max(min(next_tick - time.monotonic(), 0.05), 0.001))
            try:
                data, addr = self.sock.recvfrom(2048)
            except (socket.timeout, OSError):
                data = None
            if data is not None:
                self._handle(data, addr)
            if time.monotonic() >= next_tick:
                next_tick = time.monotonic() + self.tick
                for addr, ptype, payload in self._replies:
                    self.sock.sendto(struct.pack(">HHI", ptype, len(payload), self._latest) + payload, addr)
                self._replies = []

    def _handle(self, data, addr):
        if not self.answering or len(data) < 8:
            return
        ptype, _, seq = struct.unpack(">HHI", data[:8])
        self._latest = seq
        msg = data[8:]
        self.advance()
        if ptype == 0x0200:
            self.controls.append((time.monotonic(), msg))
            self._replies.append((addr, 0x0201, b"\x01"))
        elif ptype == 0x0110:
            with self.lock:
                self.inquiries.append((time.monotonic(), msg))
            self._replies.append((addr, 0x0111, self._inquiry(msg)))
        elif ptype == 0x0100:
            with self.lock:
                self.commands.append((time.monotonic(), msg))
            if self._command(msg):
                self._replies.append((addr, 0x0111, b"\x90\x41\xFF"))
                self._replies.append((addr, 0x0111, b"\x90\x51\xFF"))  # at once: the early completion
            else:
                self._replies.append((addr, 0x0111, b"\x90\x60\x02\xFF"))

    def _inquiry(self, m):
        if m == b"\x81\x09\x06\x12\xFF":
            return b"\x90\x50" + _nib(self.pan.reading) + _nib(self.tilt.reading) + b"\xFF"
        if m == b"\x81\x09\x04\x47\xFF":
            return b"\x90\x50" + _nib(self.zoom.reading) + b"\xFF"
        if m == b"\x81\x09\x04\x48\xFF":
            return b"\x90\x50" + _nib(self.focus) + b"\xFF"
        return b"\x90\x60\x02\xFF"

    def _command(self, m):
        """Act on a command; False if it isn't one this camera knows."""
        with self.lock:
            if len(m) == 9 and m[:4] == b"\x81\x01\x06\x01" and m[8] == 0xFF:      # drive
                vp, vt, xd, yd = m[4], m[5], m[6], m[7]
                self.pan.drive({1: -1, 2: 1}.get(xd, 0) * drive_rate(vp))
                self.tilt.drive({1: 1, 2: -1}.get(yd, 0) * drive_rate(vt))
                return xd in (1, 2, 3) and yd in (1, 2, 3)
            if len(m) == 15 and m[:4] == b"\x81\x01\x06\x02" and m[14] == 0xFF:    # absolute
                pan, tilt = _val(m[6:10]), _val(m[10:14])
                self.pan.go(self._stepped(pan), ABSOLUTE_RATE)      # its speed bytes are ignored
                self.tilt.go(self._stepped(tilt), ABSOLUTE_RATE)
                return True
            if len(m) == 6 and m[:4] == b"\x81\x01\x04\x07" and m[5] == 0xFF:      # zoom drive
                p = m[4]
                if p == 0:
                    self.zoom.drive(0)
                elif p & 0xF0 in (0x20, 0x30):
                    rate = ZOOM_RATE * ((p & 0x0F) + 1) / 8
                    self.zoom.drive(rate if p & 0xF0 == 0x20 else -rate)
                else:
                    return False
                return True
            if len(m) == 9 and m[:4] == b"\x81\x01\x04\x47" and m[8] == 0xFF:      # zoom absolute
                self.zoom.go(_val(m[4:8]), ZOOM_RATE)
                return True
            return False

    @staticmethod
    def _stepped(v):
        """Its 2-count steps: an odd target lands on the step below."""
        return (v // STEP) * STEP
