"""Modulators: moving sources the host attaches to parameters, at most one per parameter: an
LFO, or a Follower, which follows a Measurement (measurements.py: a Tracker's x, an audio band).

An LFO swings between -1 and +1 in one of SHAPES. Its rate is synced (one of DIVISIONS, a length
from 1/16 of a beat to 16 bars, dotted and triplet too) or free (Hz). Synced, its phase is the
master clock's beat count over the division's length, so it stays in step through a change of
clock source; free, it accumulates time x Hz, so a change of rate never jumps. `phase` (0..1
cycles) offsets it.

The applied value is curve(min + (max - min) x clamp01(norm(base) + depth x lfo)), depth -1 .. +1
(params.Values does it): the performer's value sets the centre and the LFO swings around it along
the parameter's curve, and Min..Max (0..1 along the curve) is the window that whole line is
rescaled onto. With the defaults, 0 and 1, that is clamp(curve(norm(base) + depth x lfo)). With
Min 0.2 and Max 0.6 the modulated value stays within 0.2..0.6 of the range: the base's own range
maps onto it (base at the bottom of its range sits at Min), and depth still scales the swing,
in proportion, inside it. Min above Max turns it upside down. Glide acts on the base only. A
modulator's settings, as control messages and in a patch:
    shape   one of SHAPES ("off" takes the modulator away)
    sync    1: synced to the beat, 0: free
    rate    synced: a division's name (or its index in DIVISIONS); free: Hz, FREE_HZ
    phase   0..1 cycles
    depth   -1 .. +1
    min     0..1 along the parameter's curve, default 0 (a patch keeps it only when it isn't)
    max     0..1, default 1 (likewise)
rate, phase and depth also take 0..1 through /norm (MIDI controllers): rate across DIVISIONS or
FREE_HZ (log), depth from -1 to +1; min and max are 0..1 either way.

A Follower (docs/modulation-sources.md, section 0) has these settings instead of shape, sync,
rate and phase:
    source  a Measurement's name ("Tracker 1/x"); "lfo" makes the modulator an LFO again
    gain    multiplies the Measurement, 0 .. 4 (no automatic gain)
    attack  seconds to rise: a one-pole filter's time constant on the way up, 0 .. 10
    release seconds to fall: the same on the way down
    depth   -1 .. +1, as the LFO's
    min     as the LFO's
    max     as the LFO's
Its shaped value is the Measurement times gain, clamped to the Measurement's polarity (0..1 or
-1..+1), through the filter: each Follower shapes its own copy. A Measurement nobody offers reads
0, and the Follower keeps its source for when the input returns. Setting source on an LFO, or
shape on a Follower, swaps one for the other, keeping depth, min and max. gain, attack and release take 0..1
through /norm: gain linearly, attack and release on a log curve over FOLLOW_SECONDS.
"""
import math
import zlib

from .clock import ClockReading
from .measurements import EMPTY
from .measurements import RANGES
from .messages import number

SHAPES = ("sine", "triangle", "saw_up", "saw_down", "square", "random_step", "smooth_random")
WINDOW = ("min", "max")                         # both's: the window the modulated value stays in
LFO_SETTINGS = ("shape", "sync", "rate", "phase", "depth", *WINDOW)
FOLLOWER_SETTINGS = ("source", "gain", "attack", "release", "depth", *WINDOW)
SETTINGS = ("shape", "sync", "rate", "phase", "depth", "source", "gain", "attack", "release", *WINDOW)   # either's
NORM_SETTINGS = ("rate", "phase", "depth", "gain", "attack", "release", *WINDOW)   # those that take 0..1 through /norm
WINDOW_DEFAULT = {"min": 0.0, "max": 1.0}
LFO = "lfo"                                     # a Follower's source that makes it an LFO
GAIN = (0.0, 4.0)
FOLLOW_SECONDS = (0.001, 10.0)                  # attack and release through /norm (log)
FOLLOW_RANGE = (0.0, FOLLOW_SECONDS[1])         # attack and release in seconds; 0 is instant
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


class _Windowed:
    """What LFOs and Followers share: depth, and the Min..Max window (WINDOW) their modulated
    value is rescaled onto."""
    min, max = WINDOW_DEFAULT["min"], WINDOW_DEFAULT["max"]

    def _window_settings(self):
        """min and max as a patch keeps them: only those that aren't the default, so a patch
        saved without them is saved the same."""
        return {k: getattr(self, k) for k in WINDOW if getattr(self, k) != WINDOW_DEFAULT[k]}

    def shown(self):
        """Its settings as the page and OSC feedback show them: min and max always."""
        return {**self.settings(), "min": self.min, "max": self.max}

    def _set_window(self, setting, v):
        setattr(self, setting, min(max(v, 0.0), 1.0))

    def window(self, v):
        """A parameter's 0..1 place along its curve, base and swing added, clamped to 0..1 and
        rescaled onto Min..Max."""
        return self.min + (self.max - self.min) * min(max(v, 0.0), 1.0)


class Lfo(_Windowed):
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
                "phase": self.phase, "depth": self.depth, **self._window_settings()}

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
        if v is None or setting not in ("phase", "depth", *WINDOW):
            return False
        if setting in WINDOW:
            self._set_window(setting, v)
        elif setting == "phase":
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
        feedback); None for one it doesn't have (a Follower's gain)."""
        if setting == "depth":
            return (self.depth + 1) / 2
        if setting in WINDOW:
            return getattr(self, setting)
        if setting == "phase":
            return self.phase
        if setting != "rate":
            return None
        if self.sync:
            return DIVISIONS.index(self.division) / (len(DIVISIONS) - 1)
        lo, hi = FREE_HZ
        return math.log(self.hz / lo) / math.log(hi / lo)

    def advance(self, dt, measures=EMPTY):
        self.cycles += dt * self.hz

    def value(self, clock=ClockReading()):
        """-1 .. +1 now, the master clock reading `clock`."""
        if self.sync:
            cycles = clock.beat / division_beats(self.division, clock.beats_per_bar)
        else:
            cycles = self.cycles
        return wave(self.shape, cycles + self.phase, self.seed)


class Follower(_Windowed):
    """One parameter's Follower of the Measurement `source`."""

    def __init__(self, settings=None):
        self.source, self.gain, self.attack, self.release, self.depth = "", 1.0, 0.0, 0.0, 0.0
        self.level = 0.0                # the shaped value: the filter's output
        for k in FOLLOWER_SETTINGS:
            if k in (settings or {}):
                self.set(k, [settings[k]])

    def settings(self):
        return {"source": self.source, "gain": self.gain, "attack": self.attack, "release": self.release,
                "depth": self.depth, **self._window_settings()}

    def set(self, setting, args, norm=False):
        """Apply a control value to a setting; True if it was one. (source "lfo" and shape are
        the caller's: they make it an LFO.)"""
        arg = args[0] if args else None
        if setting == "source":
            if not isinstance(arg, str) or not arg.strip():
                return False
            self.source = arg.strip()
            return True
        v = number(arg)
        if v is None or setting not in ("gain", "attack", "release", "depth", *WINDOW):
            return False
        if setting in WINDOW:
            self._set_window(setting, v)
        elif setting == "depth":
            self.depth = min(max(2 * v - 1 if norm else v, -1.0), 1.0)
        elif setting == "gain":
            lo, hi = GAIN
            self.gain = lo + (hi - lo) * min(max(v, 0.0), 1.0) if norm else min(max(v, lo), hi)
        else:
            lo, hi = FOLLOW_SECONDS
            seconds = lo * (hi / lo) ** min(max(v, 0.0), 1.0) if norm else min(max(v, FOLLOW_RANGE[0]), FOLLOW_RANGE[1])
            setattr(self, setting, seconds)
        return True

    def norm(self, setting):
        """A setting as 0..1, as its /norm sets it (the way back for MIDI feedback); None for
        one it doesn't have (an LFO's rate)."""
        if setting == "depth":
            return (self.depth + 1) / 2
        if setting in WINDOW:
            return getattr(self, setting)
        if setting == "gain":
            lo, hi = GAIN
            return (self.gain - lo) / (hi - lo)
        if setting in ("attack", "release"):
            lo, hi = FOLLOW_SECONDS
            return min(max(math.log(max(getattr(self, setting), lo) / lo) / math.log(hi / lo), 0.0), 1.0)
        return None

    def target(self, measures):
        """What the filter heads for: the Measurement x gain, within its polarity's range."""
        if self.source not in measures:
            return 0.0
        lo, hi = RANGES[measures.polarity(self.source)]
        return min(max(measures.value(self.source) * self.gain, lo), hi)

    def advance(self, dt, measures=EMPTY):
        """Move the filter on dt seconds towards the Measurement in `measures` (a Snapshot)."""
        target = self.target(measures)
        tau = self.attack if target > self.level else self.release
        if tau <= 0 or dt <= 0:
            self.level = target if tau <= 0 else self.level
            return
        self.level += (target - self.level) * (1 - math.exp(-dt / tau))

    def value(self, clock=None):
        """The shaped value now."""
        return self.level


def modulator(settings, seed=0):
    """A modulator from its settings as a patch keeps them: a Follower if they have a source
    other than "lfo" (even an empty one: a Follower not yet pointed at a Measurement), else an
    LFO."""
    source = settings.get("source", LFO) if isinstance(settings, dict) else LFO
    if isinstance(source, str) and source.strip().lower() != LFO:
        return Follower(settings)
    return Lfo(settings, seed)


def lfo_seed(instance_seed, pid):
    """A parameter's LFO seed: its instance's, mixed with the parameter's id."""
    return (instance_seed ^ zlib.crc32(pid.encode())) & 0x7FFFFFFF
