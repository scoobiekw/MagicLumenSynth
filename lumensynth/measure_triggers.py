"""Triggers from Measurements (docs/modulation-sources.md, "Triggers from Measurements"; #120): a
Measurement crossing a level fires a Trigger, such as a Take, a Look or an Auto.

A mapping fires on the way up past `level`, and re-arms only once the Measurement falls back below
`level - gap`, so a value jittering around the level fires once. It starts disarmed: a Measurement
already above its level when the mapping is made or the patch loads fires only after it has
dropped below `level - gap` and risen past `level` again, so loading a patch never fires anything.
Nor does a Measurement that has been offered but not yet measured arm it (Snapshot.measured).

It also arms only on a settled Measurement (#190): after the mapping starts (the patch loads, the
mapping is made) or its Measurement restarts (Snapshot.restarts: a source in a Tracker's picture
opens or reopens, so its first frames, black while a camera starts and dark while its exposure
settles, are new), the Measurement must hold within `gap` of one value for STEADY seconds before
the mapping can arm. One that never holds still (an audio level) is taken as settled SETTLE_LIMIT
seconds after the start anyway. A restart disarms the mapping, so a camera that opens on a bright
room fires nothing, even if the black before its first frame had armed it.

The mappings are the patch's (Host: "measure_triggers"), several per Measurement if wanted:
    [{"measure": "Tracker 1/area", "target": "/lumensynth/router1/take", "args": [],
      "level": 0.4, "gap": 0.05}]
"""
from dataclasses import dataclass, field

GAP = 0.05          # a new mapping's gap
LEVEL = 0.5         # a new mapping's level
STEADY = 1.0        # seconds a Measurement holds within its gap before a mapping can arm
SETTLE_LIMIT = 5.0  # seconds after a start by which it is taken as settled, steady or not


@dataclass
class Crossing:
    """One mapping's level, gap and whether it is armed (see the module docstring)."""
    level: float
    gap: float = GAP
    armed: bool = False
    settled: bool = False
    restarts: int | None = None                     # its Measurement's, as last seen (None: not stepped yet)
    _started: float = field(default=0.0, repr=False)  # when it last started
    _steady: float = field(default=0.0, repr=False)   # the value it holds near...
    _since: float = field(default=0.0, repr=False)    # ...since this time
    _last: float = field(default=0.0, repr=False)     # when it was last stepped

    def step(self, value, now, restarts=0):
        """The Measurement's value at `now` (seconds) and its restarts count (Snapshot.restarts);
        True if that is a crossing (fire the Trigger)."""
        if restarts != self.restarts or now < self._last:      # a start, or the clock went back
            self.restarts, self.armed, self.settled = restarts, False, False
            self._started = self._since = now
            self._steady = value
        self._last = now
        if not self.settled:
            if abs(value - self._steady) > self.gap:
                self._steady, self._since = value, now
            if now - self._since < STEADY and now - self._started < SETTLE_LIMIT:
                return False
            self.settled = True
        if value < self.level - self.gap:
            self.armed = True
        elif self.armed and value > self.level:
            self.armed = False
            return True
        return False
