"""The PTZ module's Learn (scoobiekw/MagicLumenSynth#274): it finds a camera's raw ranges for its
profile (ptz.py), either way:

- the automatic sweep (Sweep): the camera drives to each end of each axis in turn (pan left,
  right; tilt down, up; zoom wide, tele) at a moderate speed, and an end is where the read-back
  position stops changing (STILL seconds without a change). It then goes back where it started.
  Stop, Learn's cancel, or a camera that stops answering halt it at once, and it goes back too;
- jog and mark (MARKS): the performer moves the camera to an end by any means and marks it.

An axis whose ends read the wrong way round unsigned (left above right) counts as signed
(learned). Nothing here talks to the camera: a Sweep says each frame what to send, and the
service sends it.
"""
from . import visca

LEGS = (("pan", -1), ("pan", 1), ("tilt", -1), ("tilt", 1), ("zoom", -1), ("zoom", 1))
END_NAMES = {("pan", -1): "left", ("pan", 1): "right", ("tilt", -1): "down", ("tilt", 1): "up",
             ("zoom", -1): "wide", ("zoom", 1): "tele"}
MARKS = {name: (axis, 0 if way < 0 else 1) for (axis, way), name in END_NAMES.items()}  # -> (axis, end)
PAN_TILT_SPEED = 8      # the sweep's fastest drive speed byte (the Tongveo: ~2760 counts/s pan, ~960 tilt), and
ZOOM_SPEED = 3          # zoom's (of 0..7): max_speed may slow it (the service picks speeds)
STILL = 0.8             # seconds without a change in readback: at the end stop
SETTLE = 0.6            # seconds a leg runs before stillness counts (the drive takes a moment to start)
LEG_TIMEOUT = 120.0     # seconds: a leg that never stops is given up
LOST = 1.0              # seconds without fresh readback: the camera stopped answering. Mid-sweep the
                        # camera is driving, so a second's silence means stop before it runs on; it
                        # counts from the sweep's start at the earliest, since Learn may start on a
                        # readback up to visca.ANSWERING (2 s) old (#426)
BACK_WITHIN = 4         # raw counts: back where it started (a head moving in 2-count steps)
BACK_TIMEOUT = 30.0     # seconds it may take to get back


class Sweep:
    """The automatic sweep. step(readback, read_at, now) each frame returns the commands to send
    now, in order; `done` is set once readback shows it back where it started, with `ends`
    ({axis: [raw low end, raw high end]}, unsigned as read) complete, or `error` saying why it
    stopped."""

    def __init__(self, start, now, speeds=None):
        self.start = dict(start)        # raw pan, tilt, zoom where it began
        self.started_at = now
        self.speeds = dict(speeds or {"pan": PAN_TILT_SPEED, "tilt": PAN_TILT_SPEED, "zoom": ZOOM_SPEED})
        self.leg = -1
        self.ends = {"pan": [None, None], "tilt": [None, None], "zoom": [None, None]}
        self.error = None
        self.done = False
        self.returning = False
        self.back_at = None
        self._next(now)

    def _next(self, now):
        self.leg += 1
        self.leg_at = now
        self.sent = False
        self.last = None                # the axis's reading as it last changed, and when
        self.changed_at = now

    def status(self):
        if self.done:
            return f"Learn stopped: {self.error}" if self.error else "Learned: save it to settings to keep it"
        if self.returning:
            return "Learn: going back to where it started" + (f" ({self.error})" if self.error else "")
        axis, way = LEGS[self.leg]
        return f"Learn: finding the {END_NAMES[(axis, way)]} end ({self.leg + 1} of {len(LEGS)})"

    def _drive(self):
        axis, way = LEGS[self.leg]
        if axis == "zoom":
            return visca.zoom_drive(way, self.speeds["zoom"])
        if axis == "pan":
            pan, tilt = (visca.LEFT if way < 0 else visca.RIGHT), visca.HOLD
        else:
            pan, tilt = visca.HOLD, (visca.DOWN if way < 0 else visca.UP)
        return visca.pan_tilt_drive(pan, tilt, self.speeds["pan"], self.speeds["tilt"])

    def _back(self, why=None):
        """Halt, then go back to where it started."""
        self.error = self.error or why
        self.returning = True
        return [visca.pan_tilt_stop(), visca.zoom_stop()]

    def cancel(self, why="cancelled"):
        """Halt now (the commands to send ahead of everything); it goes back on the next step."""
        if self.done or self.returning:
            return []
        return self._back(why)

    def abandon(self, why):
        """Halt and end here, not going back: the camera was sent somewhere (Home, a preset)."""
        if self.done:
            return []
        self.error, self.done = why, True
        return [visca.pan_tilt_stop(), visca.zoom_stop()]

    def step(self, readback, read_at, now):
        if self.done:
            return []
        if self.returning:
            if self.back_at is None:
                self.back_at = now
                return [visca.pan_tilt_absolute(self.start["pan"], self.start["tilt"]),
                        visca.zoom_absolute(self.start["zoom"])]
            fresh = read_at is not None and now - read_at <= LOST and read_at > self.back_at
            back = fresh and all(a in readback and abs(readback[a] - self.start[a]) <= BACK_WITHIN for a in self.start)
            if back or not fresh and now - self.back_at > LOST or now - self.back_at > BACK_TIMEOUT:
                if not back:        # it can't be seen to be back: say so
                    self.error = (self.error + "; " if self.error else "") + "it may not be back where it started"
                self.done = True
            return []
        heard = self.started_at if read_at is None else max(read_at, self.started_at)
        if now - heard > LOST:              # LOST counts from the start at the earliest (#426)
            return self._back("the camera stopped answering")
        axis, way = LEGS[self.leg]
        reading = readback.get(axis)
        if reading is None:
            return self._back(f"the camera doesn't read {axis} back")
        if not self.sent:
            self.sent = True
            return [self._drive()]
        if reading != self.last:
            self.last, self.changed_at = reading, now
        if now - self.leg_at > LEG_TIMEOUT:
            return self._back(f"{axis} never reached an end")
        if now - self.leg_at < SETTLE or now - self.changed_at < STILL:
            return []
        self.ends[axis][0 if way < 0 else 1] = reading
        stop = visca.zoom_stop() if axis == "zoom" else visca.pan_tilt_stop()
        if self.leg + 1 == len(LEGS):
            return [stop, *self._back()]
        self._next(now)
        self.sent = True
        return [stop, self._drive()]


def learned(ends, signed):
    """Raw ends as a profile keeps them: ({axis: (low end, high end)}, the signed axes). `ends`
    are unsigned, as read; an axis whose low end reads above its high end is signed (a Sony's pan
    reads 0xF725 at the left), and one that doesn't isn't."""
    ranges, signed = {}, set(signed)
    for axis, (lo, hi) in ends.items():
        if lo is None or hi is None:
            continue
        if lo > hi:
            signed.add(axis)
        else:
            signed.discard(axis)
        ranges[axis] = (visca.signed16(lo), visca.signed16(hi)) if axis in signed else (lo, hi)
    return ranges, frozenset(signed)
