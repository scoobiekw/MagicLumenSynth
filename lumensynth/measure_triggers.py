"""Triggers from Measurements (docs/modulation-sources.md, "Triggers from Measurements"; #120): a
Measurement crossing a level fires a Trigger, such as a Take, a Look or an Auto.

A mapping fires on the way up past `level`, and re-arms only once the Measurement falls back below
`level - gap`, so a value jittering around the level fires once. It starts disarmed: a Measurement
already above its level when the mapping is made or the patch loads fires only after it has
dropped below `level - gap` and risen past `level` again, so loading a patch never fires anything.
Nor does a Measurement that has been offered but not yet measured arm it (Snapshot.measured), and
a Tracker measures nothing while a source its picture comes from has had no frame yet (a camera
starting up: services.py, "tracker"; #186), so that black doesn't arm it either.

The mappings are the patch's (Host: "measure_triggers"), several per Measurement if wanted:
    [{"measure": "Tracker 1/area", "target": "/lumensynth/router1/take", "args": [],
      "level": 0.4, "gap": 0.05}]
"""
from dataclasses import dataclass

GAP = 0.05          # a new mapping's gap
LEVEL = 0.5         # a new mapping's level


@dataclass
class Crossing:
    """One mapping's level, gap and whether it is armed (see the module docstring)."""
    level: float
    gap: float = GAP
    armed: bool = False

    def step(self, value):
        """The Measurement's value this frame; True if that is a crossing (fire the Trigger)."""
        if value < self.level - self.gap:
            self.armed = True
        elif self.armed and value > self.level:
            self.armed = False
            return True
        return False
