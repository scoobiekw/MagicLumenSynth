"""PROTOTYPE, never merged (docs/research/performance-review.md, the addendum on a walk that keeps its
answers): params.Values that advances only what is moving and builds its values only when one changed.

Every number it gives is params.Values' own: what moves, moves by the same arithmetic, and what is
set is set by the same methods. What it adds:
  edition     a number that is another whenever anything that could change an answer may have changed
              (a value set, a modulator put on, a glide or a rate moved on). Numbers are never used
              twice, by any Values, so one look at it says "the same Values as then, unchanged".
  kept()      now()'s dict, the same object until a value in it is another.
  asleep      nothing in it moves: a graph needn't advance it (rest_in). The seconds it slept are added
              when it wakes, and the clock and Measurements it reads meanwhile are the graph's (Ticks).
What tells it that something was set is the state itself (_Told, _ToldSet: a dict and a set that say when
they are written), not the callers: fades.py, presets.py, host.py and ffgl_host.py write to it directly."""
import itertools
import os

from . import params
from .measurements import EMPTY
from .params import Values
from .params import _motion

LEVEL = int(os.environ.get("LUMENSYNTH_WALK") or 0)       # which walk (kept_walk.py), as each graph and Values is made
EDITIONS = itertools.count(1)


def values_class():
    """The params.Values that LEVEL asks for: 5 and 6 are the Rust engine's (rust_walk.py)."""
    if LEVEL < 5:
        return KeptValues
    from . import rust_walk  # noqa: PLC0415
    return rust_walk.RustValues if rust_walk.available() else Values


class Ticks:
    """A graph's time, for the Values asleep in it: the seconds it has run, its clock and Measurements."""
    __slots__ = ("seconds", "clock", "measures")

    def __init__(self):
        self.seconds, self.clock, self.measures = 0.0, params.ClockReading(), EMPTY


def _telling(base, names):
    """A subclass of `base` whose methods `names` tell its owner (a KeptValues) once they have written."""
    def method(name):
        plain = getattr(base, name)

        def told(self, *args, **kwargs):
            try:
                return plain(self, *args, **kwargs)
            finally:
                self.owner.touched()
        return told

    def init(self, owner, *args):
        self.owner = owner
        base.__init__(self, *args)
    return type(f"_Told_{base.__name__}", (base,), {"__init__": init, **{name: method(name) for name in names}})


_Told = _telling(dict, ("__setitem__", "__delitem__", "pop", "popitem", "clear", "update", "setdefault", "__ior__"))
_ToldSet = _telling(set, ("add", "discard", "remove", "pop", "clear", "update", "difference_update", "intersection_update",
                          "symmetric_difference_update", "__ior__", "__iand__", "__isub__", "__ixor__"))


def _state(name, kind):
    """A property holding a `kind` (_Told or _ToldSet): put in another and it is made one, and told."""
    hidden = "_" + name

    def put(self, value):
        setattr(self, hidden, kind(self, value))
        self.touched()
    return property(lambda self: getattr(self, hidden), put)


class KeptValues(Values):
    edition = 0
    ticks = None                # the graph's it sleeps in, or None: awake
    _since = 0.0                # ticks.seconds as it fell asleep
    _skipped = 0.0              # seconds its resting rates' glides haven't been moved on by
    _look_again = True          # something was set: everything is asked at the next advance
    _build_whole = True         # and every value built at the next kept()
    _stirred = False            # what moves (_moving) has moved since the last kept()
    _settling = True            # a bend's inputs moved on the last advance
    _gliding = ()               # the floats whose glide runs, or whose rate isn't standing
    _rates = ()                 # the rates with a modulator
    _weighing = False           # a weighed float is on its way
    _bending = False            # a bend turns, or what it follows moves
    _moving = frozenset()       # ids of every value that may be another after an advance
    _stale = frozenset()        # and of those that stopped moving since the last kept()
    _kept = None
    kept_depths = None
    _clock = params.ClockReading()
    _measures = EMPTY

    targets = _state("targets", _Told)
    depths = _state("depths", _Told)
    ranges = _state("ranges", _Told)
    mods = _state("mods", _Told)
    overrides = _state("overrides", _ToldSet)
    per_beat = _state("per_beat", _ToldSet)

    @property
    def clock(self):
        return self._clock if self.ticks is None else self.ticks.clock

    @clock.setter
    def clock(self, clock):
        self._clock = clock

    @property
    def measures(self):
        return self._measures if self.ticks is None else self.ticks.measures

    @measures.setter
    def measures(self, measures):
        self._measures = measures

    # ------------------------------------------------------------ sleeping, and being told
    def touched(self):
        """Something of it was set: nothing kept holds."""
        self.edition = next(EDITIONS)
        self._look_again = self._build_whole = True
        self.wake()
        self._catch_up()

    def rest_in(self, ticks):
        """Sleep in the graph whose Ticks these are, if nothing moves: it isn't advanced until wake()."""
        if self.ticks is not None:
            self.wake()
        if not (self._look_again or self._moving):
            self._since, self.ticks = ticks.seconds, ticks

    def wake(self):
        ticks = self.ticks
        if ticks is not None:
            self.ticks = None
            self._clock, self._measures = ticks.clock, ticks.measures
            self._skipped += ticks.seconds - self._since

    def _catch_up(self):
        """The glides of the rates that stand, which params.Values moves on and this doesn't, where they'd be:
        only a step back in time can tell (a glide long done would be back in its middle)."""
        skipped, self._skipped = self._skipped, 0.0
        if skipped:
            glides = self.glides
            for pid in self.positions:
                if pid not in self._gliding:
                    glides[pid].elapsed += skipped

    # ------------------------------------------------------------ moving on
    def advance(self, dt, beats=0.0, clock=None, measures=None):
        if self.ticks is not None:          # advanced by someone other than the graph it sleeps in
            self.wake()
        if self._look_again or self._bending or dt < 0:
            self._catch_up()
            Values.advance(self, dt, beats, clock, measures)
            self._look()
            self._build_whole = True
            self.edition = next(EDITIONS)
            return
        if not self._moving:
            if clock is not None:
                self._clock = clock
            if measures is not None:
                self._measures = measures
            self._skipped += dt
            return
        # params.Values.advance, for what moves (no bend does: that is above)
        p_of, mods, glides, positions = self.manifest.parameter, self._mods, self.glides, self.positions
        start = {pid: self.modulated(p_of(pid)) for pid in self._rates}
        if clock is not None:
            self._clock = clock
        if measures is not None:
            self._measures = measures
        for mod in mods.values():
            mod.advance(dt, self._measures, self._clock)
        ended = False
        for pid in self._gliding:
            g = glides[pid]
            ran = g.elapsed < g.duration
            if not ran and pid not in positions:
                continue
            value = g.value
            area = g.advance(dt)
            ended = ended or ran and g.elapsed >= g.duration
            if pid not in positions:
                continue
            if pid in start:
                value = start[pid]
                area = (value + self.modulated(p_of(pid))) / 2 * dt
            per_bar = p_of(pid).per_bar
            if pid in self._per_beat or per_bar:
                area = area / dt * beats if dt > 0 else value * beats
                if per_bar:
                    area /= self._clock.beats_per_bar
            positions[pid] += area
        if self._weighing:
            for weight in self.manifest.parameters:
                if weight.weighs:
                    seconds = max(self.modulated(weight), 0.0)
                    for pid in weight.weighs:
                        self.masses[pid].advance(_motion(p_of(pid), glides[pid].value), dt, seconds)
        self._skipped += dt
        self._stirred = True
        self.edition = next(EDITIONS)
        if ended or self._weighing:
            self._look()

    def _look(self):
        """What still moves, from now on."""
        mods, glides, positions, p_of = self._mods, self.glides, self.positions, self.manifest.parameter
        before = self._gliding
        running = {pid for pid, g in glides.items() if g.elapsed < g.duration}
        gliding = [pid for pid, g in glides.items()
                   if pid in running or pid in positions and (pid in mods or g.target != 0.0)]
        if self._skipped:                   # a rate that starts or stops standing: counted from here
            skipped, self._skipped = self._skipped, 0.0
            for pid in positions:
                if pid not in before:
                    glides[pid].elapsed += skipped
        self._gliding, self._rates = tuple(gliding), tuple(pid for pid in mods if pid in positions)
        changing = running | mods.keys()
        self._weighing = False
        weighed = set()
        for pid, weight in self.weighed_by.items():
            mass = self.masses[pid]
            if weight.id in changing or pid in changing or mass.velocity != 0.0 \
                    or mass.position != _motion(p_of(pid), glides[pid].value):
                self._weighing = True
                weighed.add(pid)
        if self._weighing:
            weighed = set(self.weighed_by)
        # a bend's step starts from its inputs as they were before it: it is at rest once a whole step passed
        # in which none of them moved
        self._bending = False
        if self.bends:
            again, self._settling = self._look_again or self._settling, bool(changing)
            self._bending = again or bool(changing) or any(b.elapsed < b.length for b in self.bends.values())
        self._look_again = False
        was, self._moving = self._moving, frozenset(gliding) | mods.keys() | weighed | (self.bends.keys() if self._bending else set())
        self._stale |= was - self._moving

    # ------------------------------------------------------------ its values
    def kept(self):
        """now()'s dict: the same one as last time while no value in it is another. Not to be written to."""
        if self._build_whole:
            self._build_whole = self._stirred = False
            self._stale = frozenset()
            found = Values.now(self)
            if self.kept_depths != self._depths:
                self.kept_depths = dict(self._depths)
        elif self._stirred:
            self._stirred = False
            found, p_of = dict(self._kept), self.manifest.parameter
            for pid in self._moving:
                found[pid] = self.current(p_of(pid))
            if self._stale:
                for pid in self._stale:
                    found[pid] = self.current(p_of(pid))
                self._stale = frozenset()
        else:
            return self._kept
        if found != self._kept:
            self._kept = found
        return self._kept

    def now(self):
        return dict(self.kept())

    def adopt(self, manifest):
        super().adopt(manifest)
        self.touched()

    def rename_source(self, old, new):
        super().rename_source(old, new)
        self.touched()
