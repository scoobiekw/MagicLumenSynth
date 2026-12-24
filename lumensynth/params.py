"""The parameter engine: one instance's parameter values, as the performer sets them and as the
shader sees them.

Values are held in the manifest's real units. A float glides: a new value is reached in a
straight line over its glide time (the manifest's suggestion, or the patch's override for the
instance), starting from wherever it is when the change arrives, so nothing jumps. Choices,
toggles and triggers step. A rate parameter is a speed: the host integrates it, gliding speed
and all, into an accumulated position, which is what the shader sees. A rate that runs per beat
(listed in the patch's "per_beat") is a speed per beat of the master clock; one its manifest
makes per bar ("rate": "per_bar") is a speed per bar of it. A float that "absorbs" a rate
(Geometry's rotate absorbs spin) is absolute: setting it folds the rate's position into it and
starts the rate again from 0, so its value is where it goes whatever the rate has done (and a
rate that is stopping stops at once).

A float that a weight "weighs" (Geometry's position, rotate and scale) has mass: it follows its
gliding value as a critically damped second-order system (Mass), so a change starts slowly,
eases in and keeps its momentum into the next one. The weight is seconds: from rest a step is
90% of the way there after it. Weight 0 is no mass: the value is the glide's, as without one.
Momentum can carry it a little past its range when it is sent back the other way (it isn't
clamped), and it takes its glide's value at the end of each frame, so only once the glide is
done is where it goes independent of the frame rate.

A float that bends with a rate (manifest "bend": Pattern's curl with spin, on follow spin,
scoobiekw/MagicLumenSynth#139) is, while its conditions hold, -1 while the rate runs forward and 1
while it runs back (kept while it stands): what the shader sees then, whatever it is set to. When
the rate's direction flips, it eases across from wherever it is on an S-curve (Bend), a whole swing
taking its seconds float's seconds, and the rate eases with it: the rate's position falls behind
by the bend's shortfall, so it turns the old way at first, stands as the bend passes 0 and comes
round the new way (Magic Moire Studio's blend.bend_at and spin_lag, step by step). A step back in
time, or a condition that stops holding, settles it where it is going. A condition that starts or
stops holding (follow spin turned on, the pattern changed) changes what the shader sees at once,
where the Studio eases a change of its curl's mode.

A float has a Range: Min..Max, its manifest's range unless the patch narrows it for the instance
(set_range; scoobiekw/MagicLumenSynth#284). The Range is a hard limit in that patch: a control
value can arrive in real units, clamped to the Range, or as 0..1 through the parameter's curve
over the Range (/norm: a MIDI CC, TouchOSC), so a log parameter stays log
inside it. A patch can give a float a Travel too (set_travel; scoobiekw/MagicLumenSynth#908): the span
inside its Range that /norm covers, and so every live control. It isn't a limit: a value in real units
(typed, the page's slider, a Preset), a modulator or an Auto still has the whole Range, and one that
stands outside the Travel stays there until a live control moves it, its feedback at the nearest end. (A field-driven float's wire still varies it per pixel around its value, by its depth,
which can reach past the Range.) Text (a name, such as an Output's sender) is 1 .. 255
characters, spaces trimmed. A whole float (an index) rounds to the nearest whole number, modulated or not. Field-driven depths are in the parameter's units per
unit of the wire's scalar reading, clamped to +/- the range's width.

A float, choice or toggle can carry a modulator (modulators.py: an LFO or a Follower): what the
shader sees is then curve(min + (max - min) x clamp01(norm(base) + depth x swing)), the base being
the gliding value (a choice's index and a toggle's 0/1 go through 0..1 the same way), the swing
the LFO's wave or the Follower's shaped Measurement, and Min..Max the modulator's window (0 and
1 by default, which is clamp(curve(norm(base) + depth x swing))). A float's norm and curve are
over its Range, so its Depth and Window are shares of the Range and modulation never leaves it. On a rate parameter the
modulated value is the speed, and its position keeps accumulating, so it never jumps. advance() hands every Follower the frame's
Measurements (a measurements.Snapshot), as it hands the LFOs the master clock's reading.
"""
import math
import re

from .clock import ClockReading
from .manifest import MAX_TEXT
from .measurements import EMPTY
from .messages import number
from .modulators import LFO
from .modulators import OFF
from .modulators import START
from .modulators import Follower
from .modulators import Lfo
from .modulators import lfo_seed
from .modulators import modulator

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
SCALES = {"halve": 0.5, "double": 2.0}    # a rate's ÷2 and ×2 buttons: /lumensynth/<instance>/<rate>/halve, /double (#279)


def from_norm(p, v, span=None):
    """0..1 -> real units through the parameter's curve (clamped), over `span` (lo, hi): its
    Range (Values.range), the manifest's range by default."""
    v = min(max(float(v), 0.0), 1.0)
    lo, hi = span or p.range
    if p.curve == "log":
        return lo * (hi / lo) ** v
    return lo + v * (hi - lo)


def to_norm(p, value, span=None):
    """Real units -> 0..1 through the parameter's curve over `span` (as from_norm); a choice's
    place in its choices."""
    if p.type == "choice":
        return p.choices.index(value) / max(len(p.choices) - 1, 1)
    lo, hi = span or p.range
    if p.curve == "log":
        return math.log(value / lo) / math.log(hi / lo)
    return (value - lo) / (hi - lo)


def colour_of(args):
    """A control message's `args` as a colour, "#rrggbb": that text, or red, green and blue, 0 to 1;
    None when they are neither."""
    if args and isinstance(args[0], str) and _HEX.match(args[0]):
        return args[0].lower()
    rgb = [number(a) for a in args[:3]]
    if len(rgb) == 3 and None not in rgb:
        return "#" + "".join(f"{round(min(max(c, 0.0), 1.0) * 255):02x}" for c in rgb)
    return None


def _truthy(arg, current):
    """As Magic Moire Studio's OSC: no argument toggles; "1/true/on/yes"; numbers >= 0.5."""
    if arg is None:
        return not current
    if isinstance(arg, str):
        return arg.lower() in ("1", "true", "on", "yes")
    return float(arg) >= 0.5


class Glide:
    """A float on its way from `start` to `target`, `elapsed` seconds into `duration`."""

    def __init__(self, value):
        self.start = self.target = float(value)
        self.elapsed = self.duration = 0.0

    @property
    def value(self):
        if self.elapsed >= self.duration:
            return self.target
        return self.start + (self.target - self.start) * self.elapsed / self.duration

    def set(self, target, duration):
        self.start, self.target = self.value, float(target)
        self.elapsed, self.duration = 0.0, float(duration)

    def _area(self, e):
        """The integral of the value over elapsed time 0..e (e may be negative: before the
        change, the value was `start`)."""
        if e <= 0 or self.duration <= 0:
            return (self.start if e <= 0 else self.target) * e
        d = min(e, self.duration)
        return self.start * d + (self.target - self.start) * d * d / (2 * self.duration) + self.target * (e - d)

    def advance(self, dt):
        """Move on dt seconds; returns the integral of the value over them (for rates)."""
        e0 = self.elapsed
        area = self._area(e0 + dt) - self._area(e0)
        self.elapsed = max(e0 + dt, 0.0)
        return area


def _smoothstep(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _unease(s):
    """The integral of 1 - smoothstep from 0 to s (0..1): how much of a bend's swing is still
    to come, summed over its progress."""
    return s - s ** 3 + s ** 4 / 2


class Bend:
    """A float that bends with a rate (manifest "bend"): at `to` (-1 or 1), or easing there from
    `start` on a smoothstep, `elapsed` seconds into `length`."""

    def __init__(self, to):
        self.start = self.to = float(to)
        self.elapsed = self.length = 0.0

    @property
    def value(self):
        if self.elapsed >= self.length:
            return self.to
        return self.start + (self.to - self.start) * _smoothstep(self.elapsed / self.length)

    def turn(self, to, seconds):
        """Ease to `to` from where it is now, a whole swing (-1 to 1) taking `seconds`."""
        self.start, self.to = self.value, float(to)
        self.elapsed, self.length = 0.0, abs(self.to - self.start) * seconds / 2

    def settle(self, to):
        self.start = self.to = float(to)
        self.elapsed = self.length = 0.0

    def advance(self, dt):
        """Move on dt seconds; returns the integral over them of (value - to) in seconds: times
        the rate's |speed|, how far the rate falls behind (blend.spin_lag)."""
        if self.elapsed >= self.length:
            return 0.0
        s0 = self.elapsed / self.length
        self.elapsed += dt
        s1 = min(1.0, self.elapsed / self.length)
        return (self.start - self.to) * self.length * (_unease(s1) - _unease(s0))


WEIGHT_RATE = 4.0     # the mass's natural frequency is this over the weight: 1 - 5/e^4, 90% there
GLIDE_MAX = 60.0      # seconds: the longest glide time a control message sets (set_glide)


def _numeric(text):
    """A number written as text ("2", "0.5"), as a float, or None."""
    try:
        return float(text.strip())
    except ValueError:
        return None


def _motion(p, v):
    """Real units -> the units a weighed float moves in: log units on a log curve."""
    return math.log(v) if p.curve == "log" else v


def _real(p, m):
    return math.exp(m) if p.curve == "log" else m


class Mass:
    """A weighed float: a critically damped follower of its glide, x'' = w^2 (u - x) - 2w x',
    with w = WEIGHT_RATE / weight, in the float's motion units (_motion)."""

    def __init__(self, value):
        self.position = float(value)
        self.velocity = 0.0

    def advance(self, target, dt, weight):
        """Move on dt seconds towards `target` (held over them), by the exact solution: x - u is
        (a + b t) e^(-w t), so a frame rate doesn't change where it goes. Weight 0: at target."""
        if weight <= 0:
            self.position, self.velocity = float(target), 0.0
            return
        if dt <= 0:
            return
        w = WEIGHT_RATE / weight
        a = self.position - target
        b = self.velocity + w * a
        fall = math.exp(-w * dt)
        self.position = target + (a + b * dt) * fall
        self.velocity = (self.velocity - w * b * dt) * fall


class Values:
    """One instance's parameters: targets (what was set), glides and rate positions.
    `overrides` are the parameters the patch or a control message has set: one that follows a
    host-wide value (manifest "follows") takes the host's until it is set."""

    def __init__(self, manifest, params=None, glide=None, depth=None, per_beat=None, mods=None, seed=0,
                 ranges=None, travel=None):
        """per_beat: the rate parameters that are a speed per beat (others are ignored).
        mods: {parameter id: modulator settings} (modulators.py; others are ignored).
        seed: the instance's, which makes its random LFOs repeatable.
        ranges: {float id: [min, max]}, the Ranges the patch narrows (others, and ones that
        aren't one, are ignored).
        travel: {float id: [from, to]}, the Travels the patch sets (as ranges)."""
        self.manifest = manifest
        params, glide, depth, mods, ranges = (manifest.current_ids(d) for d in (params, glide, depth, mods, ranges))
        self.ranges = {}                # float id -> its Range (lo, hi), where the patch narrows it
        for k, v in (ranges or {}).items():
            p = manifest.parameter(k)
            span = self._span(p, v if isinstance(v, (list, tuple)) else [v])
            if span is not None and span != tuple(p.range):
                self.ranges[p.id] = span
        self.travels = {}               # float id -> its Travel as set (from, to), where the patch has one
        self.put_travels(travel)
        rates = {p.id for p in manifest.parameters if p.rate}
        self.per_beat = {k for k in (per_beat or ()) if isinstance(k, str) and k in rates}
        self.glide_override = {k: float(v) for k, v in (glide or {}).items() if self._float(k)}
        self.targets = {}
        self.glides = {}
        self.masses = {}                # weighed float id -> its Mass
        self.weighed_by = {}            # weighed float id -> its weight parameter
        self.positions = {}
        self.depths = {}
        self.overrides = {k for k in (params or {}) if manifest.parameter(k) is not None}
        for p in manifest.parameters:
            v = (params or {}).get(p.id, p.default)
            v = self.coerce(p, [v]) if p.type != "trigger" else 0
            self.targets[p.id] = p.default if v is None else v
            if p.type == "float":
                self.glides[p.id] = Glide(self.targets[p.id])
            if p.rate:
                self.positions[p.id] = 0.0
            if p.field:
                d = self._depth(p, (depth or {}).get(p.id, 0.0))
                self.depths[p.id] = 0.0 if d is None else d
        for p in manifest.parameters:
            for pid in p.weighs:
                self.weighed_by[pid] = p
                self.masses[pid] = Mass(_motion(manifest.parameter(pid), self.targets[pid]))
        self.seed = seed
        self.clock = ClockReading()     # the master clock as of the last advance
        self.measures = EMPTY           # the Measurements as of the last advance
        self.mods = {}                  # parameter id -> its modulator (an Lfo or a Follower)
        self.set_mods(mods or {})
        self.bends = {p.id: Bend(self._bend_to(p, 1.0)) for p in manifest.parameters if p.bend}

    def adopt(self, manifest):
        """Carry on with `manifest`, the same module with its growing rows grown or shrunk (a
        live edit): parameters it adds take their defaults, those it drops go, and the rest keep
        where they are (glides, rate positions, modulators)."""
        if manifest is self.manifest:
            return
        fresh = Values(manifest, seed=self.seed)
        ids = {p.id for p in manifest.parameters}
        for store in ("targets", "glides", "masses", "positions", "depths", "bends"):
            mine, theirs = getattr(self, store), getattr(fresh, store)
            setattr(self, store, {k: mine.get(k, v) for k, v in theirs.items()})
        self.mods = {k: v for k, v in self.mods.items() if k in ids}
        self.ranges = {k: v for k, v in self.ranges.items() if k in fresh.glides}
        self.travels = {k: v for k, v in self.travels.items() if k in fresh.glides}
        self.overrides &= ids
        self.weighed_by = fresh.weighed_by
        self.manifest = manifest

    def set_mods(self, mods):
        """Replace every modulator with `mods`, {parameter id: settings} as a patch keeps them
        (parameters that can't take one are skipped)."""
        mods = self.manifest.current_ids(mods)
        self.mods = {pid: modulator(settings, lfo_seed(self.seed, pid)) for pid, settings in mods.items()
                     if self.modulatable(self.manifest.parameter(pid)) and isinstance(settings, dict)}

    def put_mod(self, pid, settings):
        """Give parameter pid the modulator `settings` (as set_mods), None: none; the others run on."""
        if settings is None:
            self.mods.pop(pid, None)
        elif self.modulatable(self.manifest.parameter(pid)):
            self.mods[pid] = modulator(settings, lfo_seed(self.seed, pid))

    def _float(self, pid):
        p = self.manifest.parameter(pid)
        return p is not None and p.type == "float"

    def glide_time(self, p):
        return self.glide_override.get(p.id, p.glide)

    def range(self, p):
        """p's Range, (lo, hi) in real units: the patch's, else its manifest's."""
        return self.ranges.get(p.id, p.range)

    @staticmethod
    def _span(p, args):
        """args [min, max] as a Range for float p, (lo, hi), or None if they aren't one: inside
        the manifest's range (clamped to it), whole for a whole parameter (rounded), Min below Max."""
        if p is None or p.type != "float" or len(args) != 2:
            return None
        lo, hi = number(args[0]), number(args[1])
        if lo is None or hi is None:
            return None
        lo, hi = (min(max(v, p.range[0]), p.range[1]) for v in (lo, hi))
        if p.whole:
            lo, hi = float(round(lo)), float(round(hi))
        return (lo, hi) if lo < hi else None

    def set_range(self, pid, args):
        """Set float pid's Range to args [min, max] (see _span), or back to its manifest's range
        with no args. Its value, if outside the new Range, glides to the nearest end. True if it
        was one."""
        p = self.manifest.parameter(pid)
        if p is None or p.type != "float":
            return False
        if not args:
            self.ranges.pop(p.id, None)
            return True
        span = self._span(p, args)
        if span is None:
            return False
        if span == tuple(p.range):
            self.ranges.pop(p.id, None)
        else:
            self.ranges[p.id] = span
        v = self.targets[p.id]
        if not span[0] <= v <= span[1]:
            v = min(max(v, span[0]), span[1])
            self.targets[p.id] = v
            self.glides[p.id].set(v, self.glide_time(p))
        return True

    def fit(self, p, value, span):
        """Float p's (value, Range) nearest to `value` and `span` ([min, max], or None: p's whole
        range) from another parameter, in the same units: the span cut to p's whole range, or p's
        own Range where none of it is inside, and the value clamped to that. The Range is None
        where it is p's whole range."""
        own = self._span(p, span) or self.range(p) if span else p.range
        lo, hi = own
        value = min(max(value, lo), hi)
        return float(round(value)) if p.whole else value, None if tuple(own) == tuple(p.range) else list(own)

    def range_settings(self):
        """{float id: [min, max]}, the Ranges the patch narrows, as a patch keeps them."""
        return {pid: list(span) for pid, span in self.ranges.items()}

    def travel(self, p):
        """The span /norm covers for float p, (from, to) in real units: its Travel, as much of it as
        is inside its Range; its whole Range where the patch sets none, or none of it is inside."""
        lo, hi = own = self.range(p)
        mine = self.travels.get(p.id)
        if mine is None:
            return own
        start, end = max(mine[0], lo), min(mine[1], hi)
        return (start, end) if start < end else own

    def travel_norm(self, p, value):
        """Float p's `value` as its live controls show it: 0..1 over its Travel, the nearest end for
        a value outside one."""
        span = self.travel(p)
        norm = to_norm(p, value, span)
        return min(max(norm, 0.0), 1.0) if span != self.range(p) else norm

    def set_travel(self, pid, args):
        """Set float pid's Travel to args [from, to], cut to its Range (whole for a whole
        parameter), or back to its whole Range with no args. Its value stays. True if it was one."""
        p = self.manifest.parameter(pid)
        if p is None or p.type != "float":
            return False
        span = self._within(p, args, self.range(p)) if args else self.range(p)
        if span is None:
            return False
        if span == tuple(self.range(p)):
            self.travels.pop(p.id, None)
        else:
            self.travels[p.id] = span
        return True

    def _within(self, p, args, own):
        """args [from, to] as a span of float p cut to the Range `own`, or None if none of it is inside."""
        span = self._span(p, args)
        if span is None:
            return None
        lo, hi = max(span[0], own[0]), min(span[1], own[1])
        return (lo, hi) if lo < hi else None

    def fit_travel(self, p, travel, span):
        """The Travel nearest to `travel` ([from, to], or None) from another parameter, in the same
        units, for float p with Range `span` ([min, max], or None: its whole range): None where it
        is that whole Range, or none of it is inside."""
        own = tuple(span or p.range)
        mine = self._within(p, travel, own) if travel else None
        return list(mine) if mine is not None and mine != own else None

    def travel_settings(self):
        """{float id: [from, to]}, the Travels the patch sets, as a patch keeps them."""
        return {pid: list(span) for pid, span in self.travels.items()}

    def put_travels(self, travels):
        """Replace every Travel with `travels`, {float id: [from, to]} as a patch keeps them (what
        isn't one is ignored)."""
        self.travels = {}
        for k, v in self.manifest.current_ids(travels).items():
            p = self.manifest.parameter(k)
            span = self._span(p, v if isinstance(v, (list, tuple)) else [v])
            if span is not None and span != tuple(p.range):
                self.travels[p.id] = span

    @staticmethod
    def _depth(p, arg):
        v = number(arg)
        if v is None:
            return None
        width = p.range[1] - p.range[0]
        return min(max(v, -width), width)

    def coerce(self, p, args, norm=False):
        """A control message's arguments as a value for p in real units, or None if they
        aren't one. Floats clamp to their Range (/norm: through the curve over their Travel)."""
        arg = args[0] if args else None
        if p.type == "float":
            v = number(_numeric(arg) if isinstance(arg, str) else arg)  # "2": a Router's input as
            if v is None:                                               # OSCQuery offers it (a choice)
                return None
            lo, hi = self.range(p)
            v = from_norm(p, v, self.travel(p)) if norm else min(max(v, lo), hi)
            return float(round(v)) if p.whole else v
        if p.type == "choice":
            if isinstance(arg, str):                                    # or an old name: its choice now
                a = arg.lower()
                return next((c for c in p.choices if c.lower() == a), None) \
                    or next((now for old, now in p.renamed_choices if old.lower() == a), None)
            v = number(arg)
            if v is None:
                return None
            i = round(v * (len(p.choices) - 1)) if norm else int(v)
            return p.choices[i] if 0 <= i < len(p.choices) else None
        if p.type == "toggle":
            return _truthy(arg, self.targets.get(p.id, p.default))
        if p.type == "color":
            return colour_of(args)
        if p.type == "text":
            if isinstance(arg, str) and 0 < len(arg.strip()) <= MAX_TEXT:
                return arg.strip()
            return None
        return None

    def set(self, pid, args, norm=False, now=False):
        """Apply a control value; True if it was one. Triggers fire on any message. `now`: a float
        is there at once, with no glide, and a weighed float without its mass's ease (/now, for a
        timeline's automation, which sends its own curve: #328)."""
        p = self.manifest.parameter(pid)
        if p is None:
            return False
        pid = p.id                          # an old id (manifest "renamed") as its id now
        if p.type == "trigger":
            self.targets[pid] += 1
            return True
        if norm and p.type not in ("float", "choice"):
            return False
        v = self.coerce(p, args, norm)
        if v is None:
            return False
        self.targets[pid] = v
        self.overrides.add(pid)
        if p.absorbs:
            self._absorb(pid, *p.absorbs)
        if pid in self.glides:
            self.glides[pid].set(v, 0.0 if now else self.glide_time(p))
        if now and pid in self.masses:
            self.masses[pid].position, self.masses[pid].velocity = _motion(p, self.glides[pid].value), 0.0
        return True

    def set_glide(self, pid, args):
        """Set float pid's glide time in this patch to args[0] seconds (0 .. GLIDE_MAX, clamped),
        or back to its manifest's with no args (/glide: #328). True if it was one."""
        p = self.manifest.parameter(pid)
        if p is None or p.type != "float":
            return False
        if not args:
            self.glide_override.pop(p.id, None)
            return True
        v = number(args[0]) if not isinstance(args[0], str) else _numeric(args[0])
        if v is None or not math.isfinite(v) or v < 0:
            return False
        self.glide_override[p.id] = min(v, GLIDE_MAX)
        return True

    def scale(self, pid, factor):
        """Multiply float pid's value as set by `factor` (a rate's ×2 or ÷2 button), clamped to its
        Range (the patch's Min..Max, else its manifest's), as setting it would; True if it is a float."""
        p = self.manifest.parameter(pid)
        if p is None or p.type != "float":
            return False
        return self.set(p.id, [self.targets[p.id] * factor])

    def _absorb(self, pid, rate, per_turn):
        """Fold a rate's accumulated turns into float pid (the nearest way round) and start the
        rate again from 0: pid's value is then absolute (Geometry's rotate against the canvas)
        and what the shader sees, pid plus the rate, doesn't jump. A rate that is stopping (set
        to 0) stops now, so pid is where the shape stays."""
        turns = self.positions.get(rate, 0.0)
        self.positions[rate] = 0.0
        if self.targets.get(rate) == 0:
            self.glides[rate] = Glide(0.0)
        g = self.glides[pid]
        fold = (turns - round(turns)) * per_turn
        mass = self.masses.get(pid)
        if mass is not None:                # moves by the fold too, keeping its speed
            p = self.manifest.parameter(pid)
            mass.position = _motion(p, _real(p, mass.position) + fold)
        g.start = g.value + fold
        g.target, g.elapsed, g.duration = g.start, 0.0, 0.0

    def _bend_to(self, p, last):
        """Where float p, which bends with a rate, is going: -1 while the rate runs forward, 1
        while it runs back, `last` while it stands."""
        speed = self.modulated(self.manifest.parameter(p.bend[0]))
        return -1.0 if speed > 0 else 1.0 if speed < 0 else last

    def bending(self, p):
        """Whether float p bends with its rate now: each of its conditions holds."""
        for c in p.bend[1]:
            if isinstance(c, tuple):
                if self.modulated(self.manifest.parameter(c[0])) not in c[1]:
                    return False
            elif not self.modulated(self.manifest.parameter(c)):
                return False
        return True

    def set_depth(self, pid, args):
        p = self.manifest.parameter(pid)
        if p is None or not p.field:
            return False
        pid = p.id
        v = self._depth(p, args[0] if args else None)
        if v is None:
            return False
        self.depths[pid] = v
        return True

    @staticmethod
    def modulatable(p):
        return p is not None and p.type in ("float", "choice", "toggle")

    def set_mod(self, pid, setting, args, norm=False):
        """Apply a control value to a parameter's modulator setting (modulators.py), attaching
        one if it has none (an LFO, or a Follower for source, gain, attack and release); shape
        "off" takes it away. Setting source on an LFO makes it a Follower, and source "lfo" or
        shape on a Follower makes it an LFO, keeping depth, min and max. True if it was one."""
        p = self.manifest.parameter(pid)
        if not self.modulatable(p):
            return False
        pid = p.id
        arg = args[0] if args else None
        if setting == "shape" and isinstance(arg, str) and arg.lower() == OFF:
            self.mods.pop(pid, None)
            return True
        was = self.mods.get(pid)
        if setting == START and not isinstance(was, Lfo):
            return False                    # a start starts an LFO's once: it attaches nothing
        to_lfo = setting == "shape" or (setting == "source" and isinstance(arg, str) and arg.strip().lower() == LFO)
        if to_lfo:
            mod = was if isinstance(was, Lfo) else Lfo(seed=lfo_seed(self.seed, pid))
            if setting == "source":
                setting = None              # nothing more to set
        elif setting in ("source", "gain", "attack", "release"):
            mod = was if isinstance(was, Follower) else Follower()
        else:
            mod = was or Lfo(seed=lfo_seed(self.seed, pid))
        if was is not None and mod is not was:
            mod.depth, mod.min, mod.max = was.depth, was.min, was.max
        if setting is not None and not mod.set(setting, args, norm):
            return False
        self.mods[pid] = mod
        return True

    def rename_source(self, old, new):
        """An input named `old` is now `new` (a Tracker renamed): Followers of its Measurements,
        "<old>/<what>", follow "<new>/<what>"."""
        for mod in self.mods.values():
            if isinstance(mod, Follower) and mod.source.startswith(old + "/"):
                mod.source = new + mod.source[len(old):]

    def mod_settings(self):
        """{parameter id: its modulator's settings}, as a patch keeps them."""
        return {pid: mod.settings() for pid, mod in self.mods.items()}

    def base(self, p):
        """Where p's value is now before its modulator: weighed, gliding, or as set."""
        weight = self.weighed_by.get(p.id)
        if weight is not None and self.modulated(weight) > 0:
            return _real(p, self.masses[p.id].position)
        return self.glides[p.id].value if p.id in self.glides else self.targets[p.id]

    def moving(self):
        """Whether a weighed float is still on its way (its mass not yet at rest on its glide),
        to a ten-thousandth of its range in the units it moves in."""
        for pid, weight in self.weighed_by.items():
            if self.modulated(weight) <= 0:
                continue
            p, mass = self.manifest.parameter(pid), self.masses[pid]
            near = 1e-4 * (_motion(p, p.range[1]) - _motion(p, p.range[0]))
            if abs(mass.position - _motion(p, self.glides[pid].value)) > near or abs(mass.velocity) > near:
                return True
        return False

    def bent(self, p):
        """Float p's bend if it bends with its rate now (what the shader sees, inside its Range),
        else None."""
        bend = self.bends.get(p.id)
        if bend is None or not self.bending(p):
            return None
        lo, hi = self.range(p)
        return min(max(bend.value, lo), hi)

    def modulated(self, p, base=None):
        """p's value with its modulator applied to `base` (default: where its value is now,
        gliding; a rate's speed, not its position); without a modulator, the base."""
        if base is None:
            base = self.base(p)
        mod = self.mods.get(p.id)
        if mod is None:
            return base
        swing = mod.depth * mod.value(self.clock)
        if p.type == "float":
            span = self.range(p)
            value = from_norm(p, mod.window(to_norm(p, base, span) + swing), span)
            return float(round(value)) if p.whole else value     # an index stays whole
        if p.type == "choice":
            n = len(p.choices) - 1
            return p.choices[round(mod.window(to_norm(p, base) + swing) * n)]
        return mod.window((1.0 if base else 0.0) + swing) >= 0.5        # toggle

    def advance(self, dt, beats=0.0, clock=None, measures=None):
        """Move glides, rate positions and modulators on by dt seconds, over which the master
        clock moved on `beats` beats to `clock` (a ClockReading), with the frame's Measurements
        `measures` (a measurements.Snapshot; None keeps the last). A rate that runs per beat is a
        speed per beat: its position moves on by its mean value over the step times the beats.
        A modulated rate moves on by the mean of its modulated speed at the step's two ends. A
        rate per bar moves on as one per beat does, over the bar's length in beats."""
        p_of = self.manifest.parameter
        start = {pid: self.modulated(p_of(pid)) for pid in self.mods if pid in self.positions}
        bending = []                        # (bend, its rate's id, its speed as the step starts)
        for pid, bend in self.bends.items():
            p = p_of(pid)
            to = self._bend_to(p, bend.to)
            if dt < 0 or not self.bending(p):
                bend.settle(to)
                continue
            if to != bend.to:
                bend.turn(to, max(self.modulated(p_of(p.bend[2])), 0.0))
            bending.append((bend, p.bend[0], self.modulated(p_of(p.bend[0]))))
        if clock is not None:
            self.clock = clock
        if measures is not None:
            self.measures = measures
        for mod in self.mods.values():
            mod.advance(dt, self.measures, self.clock)
        positions = self.positions
        for pid, g in self.glides.items():
            if g.elapsed >= g.duration and pid not in positions and dt >= 0:
                continue                    # at rest, and no rate: nothing moves (most floats, most frames)
            value = g.value
            area = g.advance(dt)
            if pid in start:
                value = start[pid]
                area = (value + self.modulated(p_of(pid))) / 2 * dt
            per_bar = p_of(pid).per_bar
            if pid in self.per_beat or per_bar:
                area = area / dt * beats if dt > 0 else value * beats
                if per_bar:
                    area /= self.clock.beats_per_bar
            if pid in self.positions:
                self.positions[pid] += area
        for bend, rate, speed in bending:
            behind = bend.advance(dt)
            if behind and dt > 0:
                per = 1.0                   # the rate's units per second, per unit of its speed
                if rate in self.per_beat or p_of(rate).per_bar:
                    per = beats / dt / (self.clock.beats_per_bar if p_of(rate).per_bar else 1)
                self.positions[rate] -= abs(speed) * per * behind
        for weight in self.manifest.parameters:
            if weight.weighs:
                seconds = max(self.modulated(weight), 0.0)
                for pid in weight.weighs:
                    p = p_of(pid)
                    self.masses[pid].advance(_motion(p, self.glides[pid].value), dt, seconds)

    def now(self):
        """Every parameter's current value, by id (see current)."""
        mods, weighed, glides, targets, positions = self.mods, self.weighed_by, self.glides, self.targets, self.positions
        out = {}
        for p in self.manifest.parameters:      # every instance's, every frame: the common cases first
            pid = p.id
            if p.rate:
                out[pid] = positions[pid]
            elif pid in mods or pid in weighed:
                out[pid] = self.modulated(p)
            else:                               # as base() gives it, with no modulator or weight
                g = glides.get(pid)
                out[pid] = targets[pid] if g is None else g.value
        for pid in self.bends:
            bent = self.bent(self.manifest.parameter(pid))
            if bent is not None:
                out[pid] = bent
        return out

    def current(self, p):
        """p's value now, as the shader sees it (rates: the position), in real units."""
        if p.rate:
            return self.positions[p.id]
        bent = self.bent(p) if p.id in self.bends else None
        return self.modulated(p) if bent is None else bent
