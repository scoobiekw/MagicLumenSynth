"""Modulators: moving sources the host attaches to parameters, at most one per parameter. This
build has the LFO; audio comes later.

An LFO swings between -1 and +1 in one of SHAPES. Its rate is synced (one of DIVISIONS, a length
from 1/16 of a beat to 16 bars, dotted and triplet too) or free (Hz). Synced, its phase is the
master clock's beat count over the division's length, so it stays in step through a change of
clock source; free, it accumulates time x Hz, so a change of rate never jumps. `phase` (0..1
cycles) offsets it.

The applied value is clamp(curve(norm(base) + depth x lfo)), depth -1 .. +1 (params.Values does
it): the performer's value sets the centre and the LFO swings around it along the parameter's
curve. Glide acts on the base only. A modulator's settings, as control messages and in a patch:
    shape   one of SHAPES ("off" takes the modulator away)
    sync    1: synced to the beat, 0: free
    rate    synced: a division's name (or its index in DIVISIONS); free: Hz, FREE_HZ
    phase   0..1 cycles
    depth   -1 .. +1
rate, phase and depth also take 0..1 through /norm (MIDI controllers): rate across DIVISIONS or
FREE_HZ (log), depth from -1 to +1.
"""
import math
import zlib

from .clock import ClockReading
from .messages import number

SHAPES = ("sine", "triangle", "saw_up", "saw_down", "square", "random_step", "smooth_random")
SETTINGS = ("shape", "sync", "rate", "phase", "depth")
NORM_SETTINGS = ("rate", "phase", "depth")     # those that take 0..1 through /norm
OFF = "off"
FREE_HZ = (0.01, 20.0)
DEFAULT_DIVISION = "1"                          # a beat
DEFAULT_HZ = 1.0


def _divisions():
    """(name, beats, bars) from the shortest to the longest; a bar is beats_per_bar beats."""
    plain = [(n, b, False) for n, b in (("1/16", 1 / 16), ("1/8", 1 / 8), ("1/4", 1 / 4), ("1/2", 1 / 2),
                                         ("1", 1), ("2", 2))]
    plain += [(f"{n} bar{'s' if n > 1 else ''}", n, True) for n in (1, 2, 4, 8, 16)]
    out = []
    for name, length, bars in plain:
        out += [(name, length, bars), (name + " dotted", length * 1.5, bars),
                (name + " triplet", length * 2 / 3, bars)]
    return sorted(out, key=lambda d: d[1] * (4 if d[2] else 1))


DIVISIONS = tuple(name for name, _, _ in _divisions())
_LENGTHS = {name: (length, bars) for name, length, bars in _divisions()}


def division_beats(name, beats_per_bar):
    length, bars = _LENGTHS[name]
    return length * (beats_per_bar if bars else 1)


def _truthy(arg):
    if isinstance(arg, bool):
        return arg
    if isinstance(arg, str):
        return arg.lower() in ("1", "true", "on", "yes")
    v = number(arg)
    return None if v is None else v >= 0.5


def _random(seed, n):
    """A repeatable random number in -1 .. +1 for cycle n."""
    x = (seed * 0x9E3779B1 + n * 0x85EBCA77) & 0xFFFFFFFF
    x = ((x ^ (x >> 16)) * 0x7FEB352D) & 0xFFFFFFFF
    x = ((x ^ (x >> 15)) * 0x846CA68B) & 0xFFFFFFFF
    x ^= x >> 16
    return x / 0x7FFFFFFF - 1.0


def wave(shape, cycles, seed=0):
    """The LFO's value, -1 .. +1, `cycles` cycles in (sine, triangle and square start rising
    from the middle; the saws ramp over each cycle)."""
    n = math.floor(cycles)
    f = cycles - n
    if shape == "sine":
        return math.sin(2 * math.pi * f)
    if shape == "triangle":
        return 4 * f if f < 0.25 else 2 - 4 * f if f < 0.75 else 4 * f - 4
    if shape == "saw_up":
        return 2 * f - 1
    if shape == "saw_down":
        return 1 - 2 * f
    if shape == "square":
        return 1.0 if f < 0.5 else -1.0
    if shape == "random_step":
        return _random(seed, n)
    a, b = _random(seed, n), _random(seed, n + 1)                  # smooth_random
    return a + (b - a) * (1 - math.cos(math.pi * f)) / 2


class Lfo:
    """One parameter's LFO. `seed` makes its random shapes repeatable."""

    def __init__(self, settings=None, seed=0):
        self.shape, self.sync, self.phase, self.depth = "sine", True, 0.0, 0.0
        self.division, self.hz = DEFAULT_DIVISION, DEFAULT_HZ
        self.seed = seed
        self.cycles = 0.0               # free running: time x Hz, accumulated
        for k in SETTINGS:                  # sync before rate: it says what rate is
            if k in (settings or {}):
                self.set(k, [settings[k]])

    def settings(self):
        return {"shape": self.shape, "sync": self.sync, "rate": self.division if self.sync else self.hz,
                "phase": self.phase, "depth": self.depth}

    def set(self, setting, args, norm=False):
        """Apply a control value to a setting; True if it was one. ("off" for shape is the
        caller's: it takes the modulator away.)"""
        arg = args[0] if args else None
        if setting == "shape":
            if isinstance(arg, str):
                shape = next((s for s in SHAPES if s == arg.lower()), None)
            else:
                v = number(arg)
                shape = SHAPES[int(v)] if v is not None and 0 <= int(v) < len(SHAPES) else None
            if shape is None:
                return False
            self.shape = shape
            return True
        if setting == "sync":
            v = _truthy(arg) if arg is not None else not self.sync
            if v is None:
                return False
            self.sync = v
            return True
        if setting == "rate":
            return self._set_rate(arg, norm)
        v = number(arg)
        if v is None or setting not in ("phase", "depth"):
            return False
        if setting == "phase":
            self.phase = v % 1.0
        else:
            self.depth = min(max(2 * v - 1 if norm else v, -1.0), 1.0)
        return True

    def _set_rate(self, arg, norm):
        if self.sync:
            if isinstance(arg, str):
                name = next((d for d in DIVISIONS if d == arg.strip().lower()), None)
            else:
                v = number(arg)
                i = None if v is None else round(min(max(v, 0.0), 1.0) * (len(DIVISIONS) - 1)) if norm else int(v)
                name = DIVISIONS[i] if i is not None and 0 <= i < len(DIVISIONS) else None
            if name is None:
                return False
            self.division = name
            return True
        v = number(arg)
        if v is None:
            return False
        lo, hi = FREE_HZ
        self.hz = lo * (hi / lo) ** min(max(v, 0.0), 1.0) if norm else min(max(v, lo), hi)
        return True

    def norm(self, setting):
        """A setting of NORM_SETTINGS as 0..1, as its /norm sets it (the way back for MIDI
        feedback)."""
        if setting == "depth":
            return (self.depth + 1) / 2
        if setting == "phase":
            return self.phase
        if self.sync:
            return DIVISIONS.index(self.division) / (len(DIVISIONS) - 1)
        lo, hi = FREE_HZ
        return math.log(self.hz / lo) / math.log(hi / lo)

    def advance(self, dt):
        self.cycles += dt * self.hz

    def value(self, clock=ClockReading()):
        """-1 .. +1 now, the master clock reading `clock`."""
        if self.sync:
            cycles = clock.beat / division_beats(self.division, clock.beats_per_bar)
        else:
            cycles = self.cycles
        return wave(self.shape, cycles + self.phase, self.seed)


def lfo_seed(instance_seed, pid):
    """A parameter's LFO seed: its instance's, mixed with the parameter's id."""
    return (instance_seed ^ zlib.crc32(pid.encode())) & 0x7FFFFFFF
