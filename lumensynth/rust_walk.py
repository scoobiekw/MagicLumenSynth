"""TRIAL, off by default (docs/research/rust-walk-trial.md): a frame's bookkeeping in Rust (engine/), and the
OpenGL calls still here.

LUMENSYNTH_WALK, read as the app starts (kept_params.LEVEL, which has the prototype's steps 1 to 4):
  5  parameters: every glide, rate, LFO and Follower is moved on in Rust, and graph.py's own walk asks for
     the values
  6  and what to draw: Rust says what rests, cuts, holds and is on air, in what order, which picture each
     input reads and which uniforms are to be set; this makes the calls
LUMENSYNTH_WALK_CHECK=<file>: every frame at step 6 also asks graph.py's own questions afresh, and writes each
answer that differs to <file>.

Without the built module (tools/build_engine.py) the app runs graph.py's walk, and says so once in the log.

Who holds the parameters. What is set (targets, Ranges, modulators) is always Python's: RustValues' dicts and sets
say when they are written, by whom it may be (kept_params._Told), and the engine reads that instance again before
its next frame. What moves (glides, rate positions, masses, bends, an LFO's place) is the engine's while a graph
runs, and is written back into the Python objects when anything asks for them. Nothing else is kept between frames
but what was last drawn: every question is asked again each frame, so no answer can go stale.

What graph.py draws still: a pass with a history, at half size, of a failed module, of a Matrix or that a feedback
wire comes into (_by_python). Those ask the engine their questions, but set their own uniforms."""
import contextlib
import json
import logging
import os

import moderngl

from . import bus_router
from . import graph as graph_module
from . import kept_params
from . import matrix
from . import modulators
from . import on_air
from . import routers
from . import viewers
from .clock import ClockReading
from .graph import _KIND_INDEX
from .graph import Graph
from .graph import _still
from .graph import half_refusal
from .graph import srgb_to_linear
from .kept_params import _Told
from .kept_params import _ToldSet
from .manifest import BYPASS
from .manifest import HALF_SIZE
from .manifest import KINDS
from .manifest import MIX
from .manifest import OUTPUT_SERVICES
from .modulators import RANGES
from .params import Values
from .services import FullScreenService
from .services import SendService
from .services import Service

try:
    from . import lumen_engine
except ImportError as e:
    lumen_engine, WHY = None, e

log = logging.getLogger(__name__)
CHECK = os.environ.get("LUMENSYNTH_WALK_CHECK")
OTHER_VALUES, OTHER_SHAPE = -1, -2          # Engine.look: an instance plays other Values; the graph is another
_KIND = {"float": 0, "choice": 1, "toggle": 2, "trigger": 3}        # (a colour and a text: 4)
_FOLLOWS = {None: 0, "stage_white": 1, "canvas_width": 2, "canvas_height": 3}
_warned = set()


class Unsupported(Exception):
    """Something of this patch the engine doesn't know: graph.py runs it."""


def available():
    """Whether the engine is there to run (LUMENSYNTH_WALK 5 and 6), saying once where it isn't."""
    if lumen_engine is None:
        _warn(f"LUMENSYNTH_WALK={kept_params.LEVEL}, but the Rust engine isn't built (tools/build_engine.py): {WHY}")
    return lumen_engine is not None


def _warn(text):
    if text not in _warned:
        _warned.add(text)
        log.warning("%s; running graph.py's walk", text)


# ------------------------------------------------------------ a manifest, as the engine takes it
def _places(m):
    """{parameter id: its place in m.parameters}"""
    found = m.__dict__.get("_engine_places")
    if found is None:
        found = {p.id: i for i, p in enumerate(m.parameters)}
        object.__setattr__(m, "_engine_places", found)
    return found


def _ports(m):
    """{input port or field-driven parameter: its place}: the inputs first, as its pass samples them."""
    return {pid: n for n, pid in enumerate([*(p.id for p in m.inputs), *(p.id for p in m.parameters if p.field)])}


def _number(p, value):
    """A value a manifest gives for parameter p as a number, a choice's its place; None where p never has it."""
    if p.type == "choice":
        return float(p.choices.index(value)) if value in p.choices else None
    if isinstance(value, (bool, int, float)):
        return float(value)
    raise Unsupported(f"{p.id} compared with {value!r}")


def _module(m, played=None):
    """m's lumen_engine.Module, made once a manifest. `played`: its values' own where that is another: a staged edit's
    (Host._carry_values), whose growing rows may hold more or fewer than those of the graph that plays on."""
    if played is not None and played is not m and played.parameters != m.parameters:
        return lumen_engine.Module(_describe(m, played))
    found = m.__dict__.get("_engine_module")
    if found is None:
        found = lumen_engine.Module(_describe(m))
        object.__setattr__(m, "_engine_module", found)
    return found


def _describe(m, played=None):
    played = played or m
    at, ports = _places(played), _ports(m)
    if len(at) != len(played.parameters) or len(ports) != len(m.inputs) + sum(p.field for p in m.parameters):
        raise Unsupported(f"{m.id} has two of one id")
    if any(p.grows for p in (*m.inputs, *m.outputs)):
        raise Unsupported(f"{m.id} isn't grown")
    weighed_by = {pid: at[p.id] for p in played.parameters for pid in p.weighs}
    by = played.parameters

    def param(pid):
        return by[at[pid]]

    def condition(c):
        return (at[c[0]], [param(c[0]).choices.index(v) for v in c[1]]) if isinstance(c, tuple) else (at[c], None)

    def row(p):
        low, high = p.range or (0.0, 0.0)
        return {
            "id": p.id, "kind": _KIND.get(p.type, 4), "text": p.type == "text", "low": low, "high": high,
            "log": p.curve == "log", "whole": p.whole, "around": p.around, "rate": p.rate, "per_bar": p.per_bar,
            "field": p.field, "choices": list(p.choices), "follows": _FOLLOWS[p.follows], "weighs": [at[w] for w in p.weighs],
            "weighed_by": weighed_by.get(p.id),
            "bend": (at[p.bend[0]], [condition(c) for c in p.bend[1]], at[p.bend[2]]) if p.bend else None}

    def cut(port, pid, allowed):
        pid = f"{pid}{port.number}" if port.row is not None and pid not in at else pid
        if pid not in at:
            return None, None, []
        return at[pid], ports.get(pid), [n for n in (_number(param(pid), v) for v in allowed) if n is not None]

    def port(p):
        unread = (at[p.unread[0]], ports.get(p.unread[0]), float(p.unread[1]), float(p.unread[2])) if p.unread else None
        return {"input": True, "row": p.row is not None, "unread": unread, "cuts": [cut(p, *c) for c in m.cuts or ()]}

    router = next((k for s, k in (("router", 1), ("matrix", 2)) if s in m.services), 0)

    def output(p):
        pair = p.pair if isinstance(p.pair, tuple) else None
        return {
            "kind": _KIND_INDEX[p.kind], "picture": p.kind == "picture", "pair": p.pair is True,
            "pair_on": (at[pair[0]], [param(pair[0]).choices.index(c) for c in pair[1]]) if pair else None,
            "shows": at.get(p.id) if router else None, "kept": router == 1 and p.id in bus_router.KEPT_PREVIEWED}
    numbers = [0, *(p.number or 0 for p in m.inputs)]
    rests = m.rests_parameter if m.mix else None
    neutral = [(at[pid], ports.get(pid), _number(param(pid), v)) for pid, v in m.neutral]
    if any(v is None for *_, v in neutral):
        raise Unsupported(f"{m.id} has a neutral value its parameter never has")
    follow = None
    if viewers.VIEWER in m.services:
        choices = param("follows").choices
        follow = (at["follows"], choices.index(viewers.SELECTED), choices.index("output"), at[viewers.OUTPUT])
    return {
        "params": [row(p) for p in played.parameters],
        "ports": [*(port(p) for p in m.inputs),
                  *({"input": False, "row": False, "unread": None, "cuts": []} for p in m.parameters if p.field)],
        "outputs": [output(p) for p in m.outputs], "missing": m.missing is not None,
        "bypass": at[BYPASS.id] if m.bypass else None, "mix": at[MIX.id] if m.mix else None,
        "rests": (at[rests.id], rests.range[0]) if rests else None, "neutral": neutral,
        "neutral_rates": [at[p.id] for p in m.neutral_rates],
        "half": at[HALF_SIZE.id] if m.half_size and half_refusal(m) is None else None,
        "cuts": m.cuts is not None, "main_input": ports[m.main_input] if m.main_input else None, "router": router,
        "numbered": [ports.get(routers.input_port(n)) if n else None for n in range(max(numbers) + 1)] if router else [],
        "keep": at.get(bus_router.KEEP) if router else None, "follow": follow}


# ------------------------------------------------------------ one instance's parameters
def _state(name, kind):
    """A property holding a `kind` (_Told or _ToldSet): put in another and it is made one, and told."""
    hidden = "_" + name

    def put(self, value):
        setattr(self, hidden, kind(self, value))
        self.touched()
    return property(lambda self: getattr(self, hidden), put)


def _moving(name):
    """A property holding what an advance moves: where it is by now, and read again by the engine after, since who
    asks for it may move it."""
    hidden = "_" + name

    def get(self):
        self.touched()
        return getattr(self, hidden)

    def put(self, value):
        self.touched()
        setattr(self, hidden, value)
    return property(get, put)


class RustValues(Values):
    """params.Values, whose numbers an engine moves on while a graph runs it (module docstring)."""
    _engine = None              # the lumen_engine.Engine it is in, and its place there
    _slot = None

    targets = _state("targets", _Told)
    depths = _state("depths", _Told)
    ranges = _state("ranges", _Told)
    overrides = _state("overrides", _ToldSet)
    per_beat = _state("per_beat", _ToldSet)
    glides, positions, masses, bends = (_moving(name) for name in ("glides", "positions", "masses", "bends"))

    def touched(self):
        """Something of it is or was written."""
        if self._engine is not None:
            self._engine.touch(self._slot)

    def play_in(self, engine, slot):
        """`engine` moves it on from now on, as its `slot`; None: itself."""
        if self._engine is not None:
            self._engine.let_go(self._slot)
        self._engine, self._slot = engine, slot
        if engine is not None:
            engine.attach(slot, self)

    @property
    def mods(self):
        if self._mods and self._engine is not None:     # (the page reads them often, and changes one only to put it back)
            self._engine.pull(self._slot)
        return self._mods

    @mods.setter
    def mods(self, value):
        self._mods = _Told(self, value)
        self.touched()

    @property
    def clock(self):
        read = self._engine.reading(self._slot) if self._engine is not None else None
        return read[0] if read is not None and read[0] is not None else self._clock

    @clock.setter
    def clock(self, clock):
        self.touched()
        self._clock = clock

    @property
    def measures(self):
        read = self._engine.reading(self._slot) if self._engine is not None else None
        return read[1] if read is not None and read[1] is not None else self._measures

    @measures.setter
    def measures(self, measures):
        self.touched()
        self._measures = measures

    def rename_source(self, old, new):
        super().rename_source(old, new)
        self.touched()

    def adopt(self, manifest):
        super().adopt(manifest)
        self.touched()

    def current(self, p):
        if self._engine is not None:
            found = self._engine.current(self._slot, _places(self.manifest)[p.id])
            if found is not None:
                return found
        return super().current(p)

    def modulated(self, p, base=None):
        if base is None and self._engine is not None:
            found = self._engine.modulated(self._slot, _places(self.manifest)[p.id])
            if found is not None:
                return found
        return super().modulated(p, base)

    def now(self):
        found = self._engine.now(self._slot) if self._engine is not None else None
        return super().now() if found is None else found


# ------------------------------------------------------------ the graph
class _Plan:
    """What a frame draws, as the engine said it: until its edition is another (Engine.look)."""
    __slots__ = ("edition", "sent", "aired", "live", "shown", "kept", "no_pass", "rounds")


class _Round:
    """A frame's passes: what runs, with what its outputs are read by, in order."""
    __slots__ = ("ids", "read", "steps", "idles")


class _Step:
    """An instance that runs, and what its turn calls."""
    __slots__ = ("inst", "slot", "idles", "keys", "said", "uniforms", "after", "binds", "set_for", "targets", "by_python", "by_port")


def _overriding(services, name):
    """Those of `services` with a `name` of their own, bound."""
    plain = getattr(Service, name)
    return [getattr(s, name) for s in services if getattr(type(s), name) is not plain or name in vars(s)]


class RustGraph(Graph):
    def __init__(self, *args, **kwargs):
        self.level = kept_params.LEVEL
        self.engine = None
        self.live = False           # the engine answers this graph's questions: within a frame (values_held)
        self._filled = False        # it gives the values alone (step 5)
        self._whole = True          # what the plan says holds: nothing failed since the frame began
        self._slots = {}            # instance id -> its slot
        self._of = None             # the instances it was built of
        self._insts = []            # slot -> instance, and the manifest its values have
        self._played = []
        self._outs = {}             # (instance id, output port) -> its number
        self._sources = []          # and the other way
        self._steps = {}            # instance id -> its _Step
        self._plan = None
        self._read = None           # how many outputs are in read_out and watched, as the engine has them
        self._remember = []         # the slots whose memory empties at Mix 0
        self.mismatches = []
        super().__init__(*args, **kwargs)

    # ------------------------------------------------------------ the engine
    def _ready(self):
        """The engine, built as the graph is first played live; None while it warms up, or where graph.py runs it."""
        if self.engine is not None and self._of is not self.instances:      # (one renamed)
            self._let_go()
        if self.engine is None and self.level and not self._warming:
            try:
                self._build_engine()
            except (Unsupported, ValueError, KeyError, TypeError) as e:
                self._give_up(e)
        return self.engine

    def _give_up(self, why):
        _warn(f"the Rust engine can't play this patch: {type(why).__name__}: {why}")
        self.level = 0
        self._let_go()

    def _let_go(self):
        engine, self.engine, self._plan, self._steps = self.engine, None, None, {}
        for inst in self.instances.values():
            if engine is not None and inst.values._engine is engine:
                inst.values.play_in(None, None)
        return engine

    def _build_engine(self):
        self._of, insts = self.instances, list(self.instances.values())
        self._insts = insts
        slots = self._slots = {inst.id: n for n, inst in enumerate(insts)}
        self._sources = [(inst.id, p.id) for inst in insts for p in inst.manifest.outputs]
        outs = self._outs = {source: n for n, source in enumerate(self._sources)}
        if len(outs) != len(self._sources):
            raise Unsupported("an instance has two outputs of one id")
        places = []
        for inst in insts:
            m, ports, send = inst.manifest, _ports(inst.manifest), inst.send
            if send is not None and type(send).sends not in (SendService.sends, FullScreenService.sends):
                raise Unsupported(f"{type(send).__name__} says itself when it sends")
            places.append({
                "inst": inst, "module": _module(m, inst.values.manifest), "manifest": m, "played": inst.values.manifest, "wired": inst.wires,
                "wires": [(ports[port], outs[tuple(source)]) for port, source in inst.wires.items()],
                "closing": [ports[port] for iid, port in self.feedback if iid == inst.id], "looped": inst.id in self.looped,
                "fed_back": [slots[i] for i in self.fed_back.get(inst.id, ())],
                "sends": _places(inst.values.manifest)["on"] if send is not None and type(send).sends is FullScreenService.sends else None,
                "always_sends": send is not None, "watched": any(s.watched for s in inst.services),
                "may_hold": inst.id in self.holding, "samplers": [ports[p] for p in self._samplers(m).values()],
                "drawn": self.drawn.get(inst.id, 0)})
        size = float(self.size[0]), float(self.size[1])
        self.engine = lumen_engine.Engine(places, size, modulators._LENGTHS)
        self._read, self._steps, self._plan = None, {}, None
        self._remember = [n for n, inst in enumerate(insts) if inst.manifest.mix and inst.manifest.history]
        self._played = [inst.values.manifest for inst in insts]
        for inst in insts:
            inst.drew = None                    # (what it drew from, the engine has yet to hear)
        self._attach()

    def _attach(self):
        """The engine moves on what each instance plays now, with the parameters it has now."""
        for slot, inst in enumerate(self._insts):
            was, played = self._played[slot], inst.values.manifest
            if played is not was:               # (a staged edit's: _module)
                other = None if played.parameters == was.parameters else _module(inst.manifest, played)
                self.engine.takes_on(slot, played, other)
                self._played[slot] = played
                if other is not None:
                    self._steps.pop(inst.id, None)
            if inst.values._engine is not self.engine or inst.values._slot != slot or self.engine.plays(slot) is not inst.values:
                inst.values.play_in(self.engine, slot)

    def _ask(self, question):
        """question(engine), which reads the instances first: what it gives, None where graph.py is to run."""
        try:
            for _ in range(4):                  # (others' Values, then another shape, then the answer)
                engine = self._ready()
                if engine is None:
                    return None
                found = question(engine)
                said = found[0] if isinstance(found, tuple) else found
                if said >= 0:
                    return found
                if said == OTHER_VALUES:
                    self._attach()
                else:
                    self._let_go()
            raise Unsupported("its instances change as they are read")
        except (Unsupported, ValueError, KeyError, TypeError) as e:
            self._give_up(e)
            return None

    def advance(self, dt, beats=0.0, clock=None, measures=None):
        found = self._ask(lambda engine: engine.followed())
        if found is None:
            return super().advance(dt, beats, clock, measures)
        measured = None
        if found[1]:
            seen = measures if measures is not None else next(iter(self.instances.values())).values.measures
            measured = {name: (float(seen.value(name)), *map(float, RANGES[seen.polarity(name)]))
                        for name in set(found[1]) if name in seen}
        for slot in self.engine.advance(dt, beats, clock, measures, measured, self._remember) or ():
            self._insts[slot].rested = True
        return None

    def _look(self):
        """Before a frame's first question: every instance read and its values worked out (step 5), and every
        question answerable (step 6). Whether the engine has it."""
        if self.level < 6:
            return self._ask(lambda engine: engine.fill(self.stage_white)) is not None

        def look(engine):
            slots = self._slots
            self._tell_read()
            chosen = self._outs.get(tuple(self.chosen)) if self.chosen else None
            return engine.look(slots, [slots[i] for i in self.watching if i in slots], chosen, self.stage_white,
                               self.frame_time, self.clock)
        edition = self._ask(look)
        if edition is None:
            return False
        if self._plan is None or self._plan.edition != edition:
            self._plan = self._make_plan(edition)
        return True

    def _tell_read(self):
        """The engine knows which outputs are read (Graph.read adds to them)."""
        now = len(self.read_out), len(self.watched)
        if now != self._read:
            outs = self._outs
            self.engine.read([outs[o] for o in self.read_out if o in outs], [outs[o] for o in self.watched if o in outs])
            self._read = now

    def _forget(self):
        super()._forget()
        if self.live:                           # within a frame: an instance failed, or an output is read from now on
            self._whole = False
            self._tell_read()
            self.engine.ask_again()
            self._frame_values = {}

    def release(self):
        self._let_go()
        super().release()

    def rename(self, old, new):
        self._let_go()
        super().rename(old, new)

    def take_over(self, old):
        self._let_go()
        super().take_over(old)

    def adopt(self, instances):
        self._let_go()
        return super().adopt(instances)

    # ------------------------------------------------------------ graph.py's questions
    @contextlib.contextmanager
    def values_held(self):
        if self._frame_values is not None or self._warming or not self.level or not self._look():
            with super().values_held():
                yield
            return
        self._frame_values, self.frame_reads, self._resting, self._memo = {}, {}, {}, ({}, {}, {}, {})
        self.live, self._filled, self._whole = self.level >= 6, True, True
        try:
            if CHECK and self.live:
                self._check()
            yield
        finally:
            self.live = self._filled = False
            self._frame_values = self.frame_reads = self._resting = self._memo = None

    def values(self, inst):
        if not self._filled:
            return super().values(inst)
        found = self._frame_values.get(inst.id)
        if found is None:
            found = self._frame_values[inst.id] = self.engine.values(self._slots[inst.id])
        return found

    def bypassed(self, inst):
        return self.engine.bypassed(self._slots[inst.id]) if self.live else super().bypassed(inst)

    def halved(self, inst):
        return self.engine.halved(self._slots[inst.id]) if self.live else super().halved(inst)

    def resting(self, inst):
        return self.engine.resting(self._slots[inst.id]) if self.live else super().resting(inst)

    def _neutral(self, inst):
        return self.engine.neutral(self._slots[inst.id]) if self.live else super()._neutral(inst)

    def selected(self, inst):
        if not self.live:
            return super().selected(inst)
        ports = [p.id for p in inst.manifest.inputs]
        shown = self.engine.selected(self._slots[inst.id])
        return {p.id: None if n is None else ports[n] for p, n in zip(inst.manifest.outputs, shown)}

    def cuts_to(self, inst):
        if not self.live:
            return super().cuts_to(inst)
        n = self.engine.cuts_to(self._slots[inst.id])
        return None if n is None else inst.manifest.inputs[n].id

    def through(self, source):
        if not self.live:
            return super().through(source)
        if source is None:
            return None
        found = self.engine.through(self._outs[tuple(source)])
        return None if found is None else self._sources[found]

    def _cut(self, inst, port):
        if not self.live:
            return super()._cut(inst, port)
        found = self.engine.cut(self._outs[inst.id, port])
        return found if found is None or found is False else self._sources[found]

    def _describe(self, source, seen=()):
        if not self.live or seen:
            return super()._describe(source, seen)
        kind, pair = self.engine.describe(self._outs[tuple(source)])
        return KINDS[kind], pair

    def _hold_key(self, inst):
        """graph.py's, but that the key is a mark: the one it drew with while the engine says it holds, else another."""
        if not self.live:
            return super()._hold_key(inst)
        if inst.id not in self.holding:
            return None, None
        step = self._step(inst)
        holds = self._holds(step)
        sources = [None if n is None else self._sources[n] for n in self.engine.inputs(step.slot)]
        return inst.drew if holds and inst.drew is not None else object(), sources

    def _holds(self, step):
        """Whether the pass of a step's instance, which may hold, would draw what it drew last."""
        if not step.keys:
            return self.engine.holds(step.slot, True)
        said = [key(step.inst) for key in step.keys]
        same, step.said = said == step.said, said
        return self.engine.holds(step.slot, same)

    # ------------------------------------------------------------ a frame
    def _make_plan(self, edition):
        plan, source, slots = _Plan(), self._sources, len(self._insts)
        live, shown, sent, plan.no_pass = self.engine.planned()
        ids = [inst.id for inst in self._insts]

        def key(n):
            return (ids[n], None) if n < slots else source[n - slots]

        def port(slot, n):
            m = self._insts[slot].manifest
            return m.inputs[n].id if n < len(m.inputs) else [*_ports(m)][n]
        plan.edition, plan.rounds = edition, {}
        plan.live, plan.shown = {key(n) for n in live}, {key(n) for n in shown}
        plan.sent = {((ids[slot], None) if out is None else source[out]): {port(slot, n): source[w] for n, w in feeds}
                     for (slot, out), feeds in sent}
        plan.aired = {iid for iid, _ in plan.sent}
        plan.kept = {iid for iid, _ in plan.shown}
        return plan

    def _round(self, plan, previews):
        found = plan.rounds.get(previews)
        if found is None:
            found = plan.rounds[previews] = _Round()
            found.read = plan.shown if previews else plan.live
            found.ids = {iid for iid, _ in found.read}
            steps = [self._step(inst) for inst in self.order if inst.id in found.ids]
            found.steps = [(s, plan.no_pass[s.slot]) for s in steps]
            idles = [(inst, _overriding(inst.services, "idle")) for inst in self.order if inst.id not in found.ids]
            found.idles = [row for row in idles if row[1]]
        return found

    def _step(self, inst):
        step = self._steps.get(inst.id)
        if step is None:
            step = self._steps[inst.id] = _Step()
            step.inst, step.slot, m = inst, self._slots[inst.id], inst.manifest
            step.idles, step.said = _overriding(inst.services, "idle"), None
            step.keys = _overriding(inst.services, "hold_key") if inst.id in self.holding else []
            step.uniforms, step.after = _overriding(inst.services, "uniforms"), _overriding(inst.services, "after")
            step.binds, step.set_for, step.targets = (), None, len(m.targets)
            step.by_port = m.per_port_pass
            step.by_python = bool(m.history) or m.per_port_pass or inst.id in self.closing or not m.outputs
        return step

    def run(self, time, clock=ClockReading(), everything=False):
        if everything or self.level < 6:
            return super().run(time, clock, everything)
        self.clock = clock
        self.frame_time = time
        self.frame += 1
        for readback in list(self.readbacks):
            readback.collect()
        with self.values_held():
            if not self.live:                   # graph.py runs this patch from now on
                self.frame -= 1
                return super().run(time, clock)
            plan = self._plan
            self.sent, self.aired = plan.sent, plan.aired
            self.recut = (self.aired - {iid for iid, _ in on_air.sent(self, self.retaken)}) if self.retaken else set()
            round_ = self._round(plan, self.frame % max(1, int(self.preview_every)) == 0)
            self.held = set()
            self.ran = plan.kept
            self._fresh = set()
            self._replay(round_, time)
            mark = self.mark
            for inst, idles in round_.idles:
                mark(inst.id)
                for idle in idles:
                    idle(inst)
        self.mark("ending the frame's sends and receives")
        self.ran, self._fresh, self.lit = plan.kept, set(round_.ids), plan.kept
        self.time = time
        if not graph_module.KEEP_ALL:
            self._ran_at.update(dict.fromkeys(plan.kept, self.frame))
            if self.frame % graph_module.IDLE_LOOK == 0:
                self._take_pictures()
        if self.on_air:
            self.sends.end_frame(set(self.instances))
            self.receives.end_frame(set(self.instances))
        return None

    def _replay(self, round_, time):
        """graph.Graph._run_these for a whole frame, each instance's part in it known."""
        self._reading, ids = round_.read, round_.ids
        try:
            if self.previous:
                self._copy_loops(ids, round_.read)
            bare = ()
            if self.bare and not self.bare.isdisjoint(ids):
                self._give_pictures(ids)
                bare = self.bare
            timer, mark, holding = self.timer, self.mark, self.holding
            for step, idle in round_.steps:
                inst = step.inst
                if inst.id in bare:
                    continue
                mark(inst.id)
                if not self._whole or step.by_port:     # one failed on the way, or a Matrix: as graph.py does
                    self._run(inst, time)
                elif idle:
                    for call in step.idles:
                        call(inst)
                elif inst.id in holding and self._holds(step) and inst.drew is not None:
                    self.held.add(inst.id)
                    self.holds[inst.id] = self.holds.get(inst.id, 0) + 1
                    if timer is not None:
                        timer.pass_held(inst.id)
                elif timer is None or OUTPUT_SERVICES & set(inst.manifest.services):
                    self._run_passes(inst, time, step)
                else:
                    timer.pass_begin(inst.id)
                    try:
                        self._run_passes(inst, time, step)
                    finally:
                        timer.pass_end()
            for source in self.previous:
                if source[0] in ids:
                    inst = self.instances[source[0]]
                    if self._rests(inst) or (source in self._passed and self.bypassed(inst)):
                        self._passed[source] = self.through(source)
                    else:
                        self._passed.pop(source, None)
        finally:
            self._reading = None

    def _run_these(self, ids, time, read=None):
        with self.values_held():                # an inspection's too (Graph.inspect): the engine hears what draws
            super()._run_these(ids, time, read)

    def _run(self, inst, time):
        with self.values_held():
            super()._run(inst, time)

    def _run_passes(self, inst, time, key=None, sources=None):
        """`key`: what marks the picture it draws as its last (any object but None), or None."""
        if not self.live:
            return super()._run_passes(inst, time, key, sources)
        step = self._step(inst)
        if step.by_python or inst.rested or inst.half is not None or inst.error is not None or inst.refused is not None \
                or inst.target_size != self.size or self.engine.halved(step.slot):
            super()._run_passes(inst, time, key, sources)
        else:
            inst.drew = None
            try:
                self._draw(step, time)
            except Exception as e:
                inst.error = f"{inst.label} didn't run: {e}"
                self._forget()
                self._build(inst)
                self._pass(inst, time)
            inst.drew = key
        return None

    def _pass(self, inst, time, sources=None):
        super()._pass(inst, time, sources)
        if self.live:
            self.engine.drew(self._slots[inst.id], self._draws, False)

    def _draw(self, step, time):
        """graph.Graph._pass, the engine saying what to set."""
        inst, slot, engine = step.inst, step.slot, self.engine
        self._claim(inst)
        if step.set_for is not inst.uniforms:
            self._register(step)
        found = engine.draw(slot)
        if found is None:                       # graph.py set its uniforms last
            self._register(step)
            found = engine.draw(slot)
        rewired, sets, colours = found
        if rewired:
            step.binds = [None if n is None else (self.instances[self._sources[n][0]], self._sources[n][1])
                          for n in engine.inputs(slot)]
        for uniform, value in sets:
            uniform.value = value
        for colour, name, at in colours or ():
            value = srgb_to_linear(colour)
            for uniform, last in at:
                uniform.value = last[name] = value
        unit = 0
        for bind in step.binds:
            (self.empty if bind is None else bind[0].outputs[bind[1]].texture).use(unit)
            unit += 1
        targets = unit
        if step.targets:
            self._bind_targets(inst, targets)
            unit += step.targets
        values = self.values(inst) if step.uniforms or step.after or inst.prepasses else None
        for uniforms in step.uniforms:
            for name, v in uniforms(values, unit).items():
                self._set(inst, name, v)
        if inst.prepasses:
            self._prepasses(inst, values, targets)
        if inst.fbo is not None:
            inst.fbo.use()
            inst.fbo.clear()
            inst.vao.render(moderngl.TRIANGLES, vertices=3)
        for after in step.after:
            after(inst, values, self.on_air)
        self.runs[inst.id] = self.runs.get(inst.id, 0) + 1
        self._draws += 1
        self.drawn[inst.id] = self._draws
        engine.drew(slot, self._draws, True)

    def _register(self, step):
        """The engine sets inst's uniforms from now on, every one at its next pass."""
        inst = step.inst
        m = inst.manifest
        names = ["lumen_mix" if m.mix and p.id == MIX.id else p.id for p in inst.values.manifest.parameters]
        self.engine.set_pass(step.slot, inst.uniforms, [port for port, *_ in inst.sampler_names], names, bool(m.mix and m.inputs))
        step.set_for, inst.sent = inst.uniforms, None           # (graph.py's next pass of it sets them all, too)
        self._set(inst, "resolution", (float(self.size[0]), float(self.size[1])))

    # ------------------------------------------------------------ the check
    def _check(self):
        """Ask graph.py's own questions of params.py's own Values afresh, and say where the engine's answer is
        another. The Values asked are others over the same dicts, so that asking doesn't have the engine read again
        what it should have noticed by itself."""
        plan, mine = self._plan, self._answers()
        mine.update(sent=plan.sent, live=plan.live, shown=plan.shown,
                    no_pass={i.id: plan.no_pass[self._slots[i.id]] for i in self.order if i.id in plan.kept and not i.manifest.per_port_pass})
        was = self._frame_values, self.frame_reads, self._resting, self._memo
        own = {inst.id: inst.values for inst in self._insts}
        self.live = self._filled = False
        self._frame_values, self.frame_reads, self._resting, self._memo = {}, {}, {}, ({}, {}, {}, {})
        try:
            for inst in self._insts:
                inst.values = _plain(inst.values)
            theirs = self._answers()
            theirs["sent"], theirs["live"] = on_air.sent(self), on_air.live_outputs(self)
            theirs["shown"] = theirs["live"] | on_air.previewed_outputs(self, self.watching)
            theirs["no_pass"] = {i.id: not i.manifest.outputs or self.bypassed(i) or self.resting(i) or self._cuts(i)
                                 or self.cuts_to(i) is not None for i in self.order if i.id in plan.kept and not i.manifest.per_port_pass}
        finally:
            for inst in self._insts:
                inst.values = own[inst.id]
            self.live = self._filled = True
            self._frame_values, self.frame_reads, self._resting, self._memo = was
        for what, fresh in theirs.items():
            if mine[what] != fresh:
                self._say(what, mine[what], fresh)

    def _answers(self):
        found = {}
        for inst in self._insts:
            m, values = inst.manifest, self.values(inst)
            found[f"values {inst.id}"] = {k: (type(v), v) for k, v in values.items()}
            found[f"bypassed {inst.id}"] = self.bypassed(inst)
            found[f"halved {inst.id}"] = bool(self.halved(inst))
            if m.mix:
                found[f"resting {inst.id}"] = self.resting(inst)
                found[f"neutral {inst.id}"] = self._neutral(inst)
                found[f"still {inst.id}"] = _still(inst)
            if m.cuts is not None:
                found[f"cuts {inst.id}"] = self.cuts_to(inst)
            if routers.of(inst) is not None:
                found[f"selected {inst.id}"] = self.selected(inst)
                found[f"cut {inst.id}"] = {p.id: self._cut(inst, p.id) for p in m.outputs}
            for p in m.outputs:
                found[f"through {inst.id} {p.id}"] = self.through((inst.id, p.id))
                found[f"describe {inst.id} {p.id}"] = self._describe((inst.id, p.id))
        return found

    def _say(self, what, kept, fresh):
        if isinstance(kept, dict) and isinstance(fresh, dict):
            other = {k for k in kept.keys() | fresh.keys() if kept.get(k, ...) != fresh.get(k, ...)}
            kept, fresh = ({k: v for k, v in d.items() if k in other} for d in (kept, fresh))
        row = {"frame": self.frame, "what": what, "rust": repr(kept)[:300], "fresh": repr(fresh)[:300],
               "test": os.environ.get("PYTEST_CURRENT_TEST")}
        self.mismatches.append(row)
        if CHECK != "1":
            with open(f"{CHECK}.{os.getpid()}", "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")


def _plain(values):
    """A params.Values over a RustValues' own state, where the engine has it now."""
    values._engine.pull(values._slot)
    found = object.__new__(Values)
    for name, value in vars(values).items():
        if name not in ("_engine", "_slot"):
            setattr(found, name.removeprefix("_"), value)
    return found


assert matrix.FILTER == "filter"        # (the engine reads it of Instance.extra by this name)
