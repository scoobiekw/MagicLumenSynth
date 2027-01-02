"""PROTOTYPE, never merged (docs/research/performance-review.md, the addendum on a walk that keeps its
answers): graph.Graph whose frame keeps what it worked out until something changes it.

LUMENSYNTH_WALK, read as the app starts (kept_params.LEVEL, read as a graph and its Values are made):
  0  graph.py and params.py as they are
  1  parameters: only what moves is advanced (kept_params.py), and a values dict is kept while no value
     in it is another
  2  and rest, cut, hold: what graph.py works out once a frame (its memos) is kept from frame to frame
  3  and the order: which instances draw, hold or idle, what an Output sends, what is on air
  4  and each pass's wiring: which picture each input reads, and the uniforms that say so
LUMENSYNTH_WALK_CHECK=<file>: every frame also asks graph.py's own questions afresh, and writes each
answer that differs from the kept one to <file>.

How it knows. Everything the walk decides follows from a few answers of each instance alone (_facts:
bypassed, its Mix at 0, its neutral values in place, the input it cuts to, what its outputs select, the
inputs it leaves out...) and from the graph's shape. A frame starts by looking once at each instance those
decisions asked (_settle): is its Values' edition, its error, its wires, what they were? Where one isn't, its
facts are worked out again; only where they came out otherwise is anything dropped, and then everything
is, and graph.py's own code works it out again. So a fader moving through its middle changes values and no
facts, and costs the facts of one instance a frame."""
import contextlib
import json
import os

import moderngl

from . import graph as graph_module
from . import kept_params
from . import matrix
from . import on_air
from . import routers
from . import viewers
from .clock import ClockReading
from .graph import _KIND_INDEX
from .graph import _UNSET
from .graph import Graph
from .graph import _still
from .graph import _uniform
from .kept_params import Ticks
from .manifest import BYPASS
from .manifest import MIX
from .manifest import OUTPUT_SERVICES
from .params import Values
from .services import Service

CHECK = os.environ.get("LUMENSYNTH_WALK_CHECK")

_FRAME = ("time", "beat", "bpm", "beats_per_bar")       # the uniforms every pass is given alike, but resolution


def graph_class():
    """The graph.Graph that kept_params.LEVEL asks for: 5 and 6 are the Rust engine's (rust_walk.py)."""
    if kept_params.LEVEL < 5:
        return KeptGraph
    from . import rust_walk  # noqa: PLC0415
    return rust_walk.RustGraph if rust_walk.available() else Graph


class _Facts:
    """What an instance says of itself that the walk decides by. Two are equal where every decision is."""
    __slots__ = ("bypassed", "still", "neutral", "cut", "halved", "selected", "keeps", "unread", "pairs", "sends",
                 "follows", "failed", "all")


class _Asked:
    """An instance the kept answers asked, and what it was then."""
    __slots__ = ("inst", "values", "edition", "error", "refused", "manifest", "wires", "filter", "facts")


class _Round:
    """A frame's passes: what runs, with what its outputs are read by, in order."""
    __slots__ = ("ids", "read", "steps", "idles")


class _Plan:
    """A frame as it is until an answer changes."""
    __slots__ = ("sent", "aired", "live", "shown", "kept", "watching", "rounds")


class _Wiring:
    """What each input of an instance's pass reads, and which of the frame's uniforms it has."""
    __slots__ = ("keep", "uniforms", "half", "binds", "framed", "services", "after", "size")


def _overriding(services, name):
    """Those of `services` with a `name` of their own, bound."""
    plain = getattr(Service, name)
    return [getattr(s, name) for s in services if getattr(type(s), name) is not plain or name in vars(s)]


class KeptGraph(Graph):
    def __init__(self, *args, **kwargs):
        self.level = kept_params.LEVEL
        self.ticks = Ticks()
        self._known = {}            # instance id -> _Asked, as last worked out
        self._asked = []            # those of them the kept answers asked
        self._asked_ids = set()
        self._keep = None           # the kept memos: (frame_reads, _resting, _memo)
        self._keep_chosen = None    # the last Preview they are for
        self._plan = None
        self._plain = False         # graph.py's own answers are asked (check)
        self._wirings = {}          # instance id -> its _Wiring
        self._remember = None       # the instances whose memory empties at Mix 0
        self._readers = None        # those of which on_air.py reads values, services or targets itself
        self.counted = {"frames": 0, "settled": 0, "facts": 0, "dropped": 0, "asleep": 0}
        self.mismatches = []
        super().__init__(*args, **kwargs)

    # ------------------------------------------------------------ 1: parameters
    def advance(self, dt, beats=0.0, clock=None, measures=None):
        ticks = self.ticks
        ticks.seconds += dt
        if clock is not None:
            ticks.clock = clock
        if measures is not None:
            ticks.measures = measures
        if self._remember is None:
            self._remember = [[i, None] for i in self.instances.values() if i.manifest.mix and i.manifest.history]
        asleep = 0
        for inst in self.instances.values():
            values = inst.values
            if values.ticks is ticks and dt >= 0:
                asleep += 1
                continue
            if values.ticks is ticks:           # a step back in time: everything is moved by it
                ticks.seconds -= dt
                values.wake()
                ticks.seconds += dt
            values.advance(dt, beats, clock, measures)
            values.rest_in(ticks)
        for row in self._remember:
            inst, edition = row
            if inst.values.edition != edition:
                row[1] = inst.values.edition
                if _still(inst):
                    inst.rested = True
                else:
                    row[1] = None
        self.counted["asleep"] += asleep

    def values(self, inst):
        held = self._frame_values
        if held is not None:
            found = held.get(inst.id)
            if found is not None:
                return found
        found = inst.values.kept()
        follows = inst.manifest.follows_parameters
        if follows:
            follow = {"stage_white": self.stage_white, "canvas_width": float(self.size[0]),
                      "canvas_height": float(self.size[1])}
            own = inst.values.overrides
            filled = {**found, **{p.id: follow[p.follows] for p in follows if p.id not in own}}
            was = getattr(inst, "filled", None)
            found = inst.filled = was if was == filled else filled
        if held is None:
            return dict(found)          # the caller's own
        held[inst.id] = found
        return found

    # ------------------------------------------------------------ 2: rest, cut, hold
    def _facts(self, inst):
        """inst's _Facts now."""
        self.counted["facts"] += 1
        m, values, f = inst.manifest, self.values(inst), _Facts()
        f.bypassed = m.missing is not None or (m.bypass and bool(values[BYPASS.id]))
        f.still = bool(m.mix and (values[MIX.id] <= 0 or m.at_rest(lambda p: values[p.id])))
        f.halved = Graph.halved(self, inst)
        f.neutral = bool(m.mix and m.neutral) and Graph._neutral(self, inst)
        f.cut = m.cut_to(values, inst.wires) if m.cuts is not None else None
        router = routers.of(inst)
        f.selected = routers.selected(inst, values) if router is not None else None
        f.keeps = bool(values.get("keep_preview", True)) if router is not None else None
        f.unread = tuple(port for port, pid, low, high in m.unread if low <= values[pid] <= high) if m.unread else ()
        f.pairs = tuple(bool(p.carries_pair(values)) for p in m.outputs)
        send = inst.send
        f.sends = bool(send.sends(values)) if send is not None else None
        f.follows = (inst.values.targets.get("follows"), inst.values.targets.get(viewers.OUTPUT)) \
            if viewers.is_viewer(inst) else None
        f.failed = (inst.error is not None, inst.refused is not None)
        f.all = (f.bypassed, f.still, f.neutral, f.cut, f.halved, f.selected, f.keeps, f.unread, f.pairs, f.sends,
                 f.follows, f.failed)
        return f

    def _ask(self, inst):
        """inst's _Facts as of this frame's start, and the kept answers are built on them from now on."""
        iid = inst.id
        row = self._known.get(iid)
        if row is not None and iid in self._asked_ids:
            return row.facts
        if row is None:
            row = self._known[iid] = _Asked()
            self._note(row, inst)
            row.facts = self._facts(inst)
        elif not self._same(row, self.instances[iid]):
            row.facts = self._facts(inst)
            self._note(row, inst)
        self._asked.append(row)
        self._asked_ids.add(iid)
        return row.facts

    @staticmethod
    def _note(row, inst):
        row.inst, row.values, row.edition = inst, inst.values, inst.values.edition
        row.error, row.refused, row.manifest, row.wires = inst.error, inst.refused, inst.manifest, inst.wires
        row.filter = inst.extra.get(matrix.FILTER)

    @staticmethod
    def _same(row, inst):
        return (inst.values.edition == row.edition and inst.error is row.error and inst.refused is row.refused
                and inst.wires is row.wires and inst.manifest is row.manifest and inst.extra.get(matrix.FILTER) is row.filter)

    def _settle(self):
        """Before the first question of a frame: what is kept still holds, or is dropped."""
        if self._keep is None:
            return
        if self.chosen != self._keep_chosen:
            return self._drop()
        same, changed = self._same, False
        for row in self._asked:
            inst = row.inst
            if not same(row, inst):
                self.counted["settled"] += 1
                facts = self._facts(inst)
                self._note(row, inst)
                if facts.all != row.facts.all:
                    row.facts, changed = facts, True
        if changed:
            self._drop()

    def _drop(self):
        """Nothing kept holds: the next question is worked out again."""
        self.counted["dropped"] += 1
        self._keep = self._plan = None
        self._asked, self._asked_ids = [], set()

    def _forget(self):
        self._drop()
        if self._memo is not None:              # within a frame: the rest of it works things out afresh
            self._known = {}
            self.frame_reads, self._resting, self._memo = {}, {}, ({}, {}, {}, {})

    def rename(self, old, new):
        super().rename(old, new)
        self._drop()
        self._known, self._wirings, self._remember, self._readers = {}, {}, None, None

    def read(self, instance_id, port=None):
        before = len(self.read_out), len(self.watched)
        try:
            return super().read(instance_id, port)
        finally:
            if (len(self.read_out), len(self.watched)) != before:       # an output is read from now on
                self._drop()

    @contextlib.contextmanager
    def values_held(self):
        if self.level < 2 or self._warming or self._frame_values is not None:
            with super().values_held():
                yield
            return
        self._frame_values = {}
        try:
            self._settle()
            new = self._keep is None
            if new:
                self._keep, self._keep_chosen = ({}, {}, ({}, {}, {}, {})), self.chosen
            self.frame_reads, self._resting, self._memo = self._keep
            if new:                             # what on_air.py reads of an instance itself, not by asking the graph
                if self._readers is None:
                    self._readers = [i for i in self.instances.values() if viewers.is_viewer(i) or i.send is not None
                                     or i.manifest.unread or routers.of(i) is not None]
                for inst in self._readers:
                    self._ask(inst)
            yield
        finally:
            self._frame_values = self.frame_reads = self._resting = self._memo = None

    def _by_facts(self):
        """Whether the kept answers are asked now: inside a frame (or another round of held values)."""
        return self._memo is not None and self.level >= 2 and not self._warming and not self._plain

    def bypassed(self, inst):
        if not self._by_facts():
            return super().bypassed(inst)
        return self._ask(inst).bypassed

    def selected(self, inst):
        if not self._by_facts():
            return super().selected(inst)
        return self._ask(inst).selected

    def resting(self, inst):
        if not self._by_facts():
            return super().resting(inst)
        held = self._resting
        found = held.get(inst.id)
        if found is None:
            m, found = inst.manifest, False
            if m.mix:
                f = self._ask(inst)
                if inst.error is None and not self._loop_bound(inst) \
                        and (f.still or (inst.id not in self.looped and f.neutral)):
                    wired = inst.wires.get(m.inputs[0].id) if m.inputs else None
                    found = (wired is not None and self._draws_picture(wired)
                             and not any((inst.id, p.id) in self.read_out for p in m.outputs[1:]))
            held[inst.id] = found
        return found

    def cuts_to(self, inst):
        if not self._by_facts():
            return super().cuts_to(inst)
        if inst.manifest.cuts is None or inst.id in self.looped:
            return None
        f = self._ask(inst)
        if f.cut is None or f.failed[0] or f.halved or not self._draws_picture(inst.wires[f.cut]):
            return None
        return f.cut

    def _describe_now(self, source, seen=()):
        if not self._by_facts():
            return super()._describe_now(source, seen)
        src = self.instances[source[0]]
        m, f = src.manifest, self._ask(src)
        through = (f.failed[0] or f.failed[1]) and source[1] == m.outputs[0].id and m.main_input in src.wires
        if through and source not in seen:
            return self._describe(src.wires[m.main_input], (*seen, source))
        n = next(n for n, p in enumerate(m.outputs) if p.id == source[1])
        return m.outputs[n].kind, f.pairs[n]

    def _hold_key(self, inst):
        """graph.py's, its parts the same objects while they are the same, so that comparing them is cheap."""
        if inst.id not in self.holding or self._warming:
            return None, None
        if not self._by_facts():
            return super()._hold_key(inst)
        keep = self._keep or self._memo
        was = getattr(inst, "holding", None)
        if was is None or was[0] is not keep:
            wires, ports = inst.wires, inst.samplers.values()
            sources = [self.through(wires[port]) if port in wires else None for port in ports]
            if routers.of(inst) is not None:
                shown, row = set(self.selected(inst).values()), inst.manifest.input_ids
                seen = [None if s is None or (port in row and port not in shown) else s for port, s in zip(ports, sources)]
            else:
                seen = sources
            was = inst.holding = [keep, sources, seen, None, None, _overriding(inst.services, "hold_key")]
        _, sources, seen, numbers, inputs, polled = was
        drawn = self.drawn
        now = [None if s is None else drawn.get(s[0]) for s in seen]
        if now != numbers:
            was[3] = now
            inputs = was[4] = tuple([None if s is None else (s, n) for s, n in zip(seen, now)])
        services = tuple([service.hold_key(inst) for service in inst.services]) if polled else (None,) * len(inst.services)
        return (self.values(inst), inst.values.kept_depths, inst.seed, inputs, services), sources

    # ------------------------------------------------------------ 3: the order, and what draws
    def _make_plan(self):
        """A frame as the answers are now (graph.Graph.run's, and on_air's walks)."""
        plan = _Plan()
        plan.sent = on_air.sent(self)
        plan.aired = {iid for iid, _ in plan.sent}
        plan.live = on_air.live_outputs(self)
        plan.shown = plan.live | on_air.previewed_outputs(self, self.watching)
        plan.kept = {iid for iid, _ in plan.shown}
        plan.watching = set(self.watching)
        plan.rounds = {}
        return plan

    def _round(self, plan, previews):
        found = plan.rounds.get(previews)
        if found is None:
            found = plan.rounds[previews] = _Round()
            found.read = plan.shown if previews else plan.live
            found.ids = {iid for iid, _ in found.read}
            found.steps = None
            found.idles = [(idle, inst) for inst in self.order if inst.id not in found.ids
                           for idle in _overriding(inst.services, "idle")]
        return found

    def run(self, time, clock=ClockReading(), everything=False):
        if everything or self.level < 3:
            if everything:
                self._drop()
            super().run(time, clock, everything)
            if CHECK and not everything:
                self._check_values()
            return
        self.clock = clock
        self.frame_time = time
        self.frame += 1
        self.counted["frames"] += 1
        for readback in list(self.readbacks):
            readback.collect()
        with self.values_held():
            plan = self._plan
            if plan is None or plan.watching != set(self.watching):
                plan = self._plan = self._make_plan()
            if CHECK:
                self._check(plan)
            self.sent, self.aired = plan.sent, plan.aired
            self.recut = (self.aired - {iid for iid, _ in on_air.sent(self, self.retaken)}) if self.retaken else set()
            round_ = self._round(plan, self.frame % max(1, int(self.preview_every)) == 0)
            self.held = set()
            self.ran = plan.kept
            self._fresh = set()
            self._replay(round_, time)
            for idle, inst in round_.idles:
                idle(inst)
        self.ran, self._fresh, self.lit = plan.kept, set(round_.ids), plan.kept
        self.time = time
        if not graph_module.KEEP_ALL:
            self._ran_at.update(dict.fromkeys(plan.kept, self.frame))
            if self.frame % graph_module.IDLE_LOOK == 0:
                self._take_pictures()
        if self.on_air:
            self.sends.end_frame(set(self.instances))
            self.receives.end_frame(set(self.instances))

    def _replay(self, round_, time):
        """graph.Graph._run_these for a whole frame, each instance's part in it known."""
        keep = self._keep
        self._reading = round_.read
        ids = round_.ids
        try:
            if self.previous:
                self._copy_loops(ids, round_.read)
            bare = ()
            if self.bare and not self.bare.isdisjoint(ids):
                self._give_pictures(ids)
                bare = self.bare
            if round_.steps is None:
                round_.steps = [(inst, self._part(inst)) for inst in self.order if inst.id in ids]
            timer = self.timer
            for inst, idles in round_.steps:
                if inst.id in bare:
                    continue
                if self._keep is not keep:          # one failed on the way: the rest as graph.py does
                    self._run(inst, time)
                elif idles is not None:
                    for idle in idles:
                        idle(inst)
                elif inst.port_fbos:                # a Matrix: which of its outputs are drawn is asked each time
                    self._run(inst, time)
                else:
                    key, sources = self._hold_key(inst)
                    if key is not None and key == inst.drew:
                        self.held.add(inst.id)
                        self.holds[inst.id] = self.holds.get(inst.id, 0) + 1
                        if timer is not None:
                            timer.pass_held(inst.id)
                    elif timer is None or OUTPUT_SERVICES & set(inst.manifest.services):
                        self._run_passes(inst, time, key, sources)
                    else:
                        timer.pass_begin(inst.id)
                        try:
                            self._run_passes(inst, time, key, sources)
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

    def _part(self, inst):
        """What a running instance does this frame: its services' idle() where it has no pass
        (graph.Graph._run), or None: its pass, or last frame's picture."""
        if inst.port_fbos and routers.of(inst) is not None:
            return None
        if not inst.manifest.outputs or self.bypassed(inst) or self.resting(inst) or self._cuts(inst) \
                or self.cuts_to(inst) is not None:
            return _overriding(inst.services, "idle")
        return None

    # ------------------------------------------------------------ 4: each pass's wiring
    def _run_passes(self, inst, time, key=None, sources=None):
        m = inst.manifest
        if self.level < 4 or not self._by_facts() or m.history or inst.rested or inst.half is not None \
                or inst.error is not None or inst.target_size != self.size or self._ask(inst).halved:
            return super()._run_passes(inst, time, key, sources)
        inst.drew = None
        try:
            self._pass(inst, time, sources)
        except Exception as e:
            inst.error = f"{inst.label} didn't run: {e}"
            self._forget()
            self._build(inst)
            self._pass(inst, time)
        inst.drew = key

    def _wire(self, inst, sources, half):
        """inst's _Wiring, its sampler uniforms set."""
        m, w, set_ = inst.manifest, _Wiring(), self._set
        main_in = m.inputs[0].id if m.mix and m.inputs else None
        w.keep, w.uniforms, w.half, w.size = self._keep, inst.uniforms, half, self.size
        w.binds = []
        for unit, (port, plug_name, kind_name, pair_name) in enumerate(inst.sampler_names):
            wired = inst.wires.get(port)
            source = sources[unit] if sources is not None else self.through(wired) if wired else None
            kind, pair = self._describe(source) if source else ("picture", False)
            plug, kind_n = int(source is not None), _KIND_INDEX[kind]
            w.binds.append((self.instances[source[0]], source[1]) if source else None)
            set_(inst, plug_name, plug)
            set_(inst, kind_name, kind_n)
            set_(inst, pair_name, int(pair))
            if port == main_in:
                set_(inst, "lumen_dry_plug", plug)
                set_(inst, "lumen_dry_kind", kind_n)
        set_(inst, "resolution", (float(self.size[0]), float(self.size[1])))
        names = {name for _, members, _ in inst.uniforms for name in members}
        w.framed = tuple(n + 1 for n, name in enumerate(_FRAME) if name in names)   # (its place in the frame's uniforms)
        w.services = _overriding(inst.services, "uniforms")
        w.after = _overriding(inst.services, "after")
        return w

    def _pass(self, inst, time, sources=None):
        m = inst.manifest
        if self.level < 4 or not self._by_facts() or m.history or inst.half is not None or inst.error is not None \
                or inst.port_fbos or inst.id in self.closing:
            return super()._pass(inst, time, sources)
        self._claim(inst)
        set_ = self._set
        w = self._wirings.get(inst.id)
        if w is None or w.keep is not self._keep or w.uniforms is not inst.uniforms:
            w = self._wirings[inst.id] = self._wire(inst, sources, None)
        for unit, bind in enumerate(w.binds):
            (self.empty if bind is None else bind[0].outputs[bind[1]].texture).use(unit)
        if w.framed:
            fu = self._frame_uniforms
            if fu is None or fu[0] != time or fu[1] is not self.clock:
                clock = self.clock
                fu = self._frame_uniforms = (time, clock, (
                    ("resolution", (float(self.size[0]), float(self.size[1]))), ("time", float(time)),
                    ("beat", float(clock.beat)), ("bpm", float(clock.bpm)), ("beats_per_bar", int(clock.beats_per_bar))))
            for n in w.framed:
                set_(inst, *fu[2][n])
        values = self.values(inst)
        depths = inst.values.kept_depths
        set_(inst, "seed", int(inst.seed))
        sent = inst.sent
        if sent is None or (sent[0] is not values and sent[0] != values) or (sent[1] is not depths and sent[1] != depths):
            old = sent[0] if sent is not None else None
            for p in m.parameters:
                v = values[p.id]
                if p.field:
                    set_(inst, "depth_" + p.id, depths[p.id])
                before = old.get(p.id, _UNSET) if old is not None else _UNSET
                if p.type == "text" or (type(before) is type(v) and before == v):
                    continue
                set_(inst, "lumen_mix" if m.mix and p.id == MIX.id else p.id, _uniform(p, v))
            inst.sent = (values, depths)
        unit = len(inst.samplers)
        targets = unit
        self._bind_targets(inst, targets)
        unit += len(m.targets)
        for uniforms in w.services:
            for name, v in uniforms(values, unit).items():
                set_(inst, name, v)
        if inst.prepasses:
            self._prepasses(inst, values, targets)
        if inst.fbo is not None:
            inst.fbo.use()
            inst.fbo.clear()
            inst.vao.render(moderngl.TRIANGLES, vertices=3)
        for after in w.after:
            after(inst, values, self.on_air)
        self.runs[inst.id] = self.runs.get(inst.id, 0) + 1
        self._draws += 1
        self.drawn[inst.id] = self._draws

    # ------------------------------------------------------------ the check
    def _say(self, what, kept, fresh):
        row = {"frame": self.frame, "what": what, "kept": repr(kept)[:300], "fresh": repr(fresh)[:300],
               "test": os.environ.get("PYTEST_CURRENT_TEST")}
        self.mismatches.append(row)
        if CHECK and CHECK != "1":
            with open(f"{CHECK}.{os.getpid()}", "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")

    def _check_values(self):
        for inst in self.instances.values():
            kept, fresh = inst.values.kept(), Values.now(inst.values)
            if kept != fresh:
                self._say(f"values of {inst.id}", {k: v for k, v in kept.items() if fresh[k] != v},
                          {k: v for k, v in fresh.items() if kept[k] != v})
            if inst.values.kept_depths != inst.values.depths:
                self._say(f"depths of {inst.id}", inst.values.kept_depths, dict(inst.values.depths))

    def _check(self, plan):
        """Ask graph.py's own questions afresh, and say where a kept answer is another. Only what is kept is
        asked, and by the old code: a question this asked the kept walk would be one more thing it looks at."""
        self._check_values()
        rows, keep = list(self._asked), self._keep
        was = self._frame_values, self.frame_reads, self._resting, self._memo
        self._plain = True
        self._frame_values, self.frame_reads, self._resting, self._memo = {}, {}, {}, ({}, {}, {}, {})
        try:
            pairs = [("sent", plan.sent, on_air.sent(self)), ("live", plan.live, on_air.live_outputs(self))]
            pairs.append(("shown", plan.shown, pairs[1][2] | on_air.previewed_outputs(self, self.watching)))
            for (iid, port), found in list(keep[0].items()):
                pairs.append((f"reads {iid} {port}", found, on_air._held(self, self.instances[iid], port)))
            for iid, found in list(keep[1].items()):
                pairs.append((f"resting {iid}", found, self.resting(self.instances[iid])))
            for source, found in list(keep[2][0].items()):
                pairs.append((f"through {source}", found, self.through(source)))
            for source, found in list(keep[2][1].items()):
                pairs.append((f"describe {source}", found, self._describe(source)))
            for row in rows:
                inst, f = row.inst, row.facts
                pairs.append((f"bypassed {inst.id}", f.bypassed, self.bypassed(inst)))
                pairs.append((f"halved {inst.id}", f.halved, self.halved(inst)))
                if inst.manifest.mix:
                    pairs.append((f"still {inst.id}", f.still, _still(inst)))
                    pairs.append((f"neutral {inst.id}", f.neutral, self._neutral(inst)))
                if routers.of(inst) is not None:
                    pairs.append((f"selected {inst.id}", f.selected, self.selected(inst)))
                if inst.manifest.cuts is not None:
                    pairs.append((f"cut {inst.id}", f.cut, inst.manifest.cut_to(self.values(inst), inst.wires)))
            for round_ in plan.rounds.values():
                for inst, idles in round_.steps or ():
                    if not inst.port_fbos:
                        pairs.append((f"no pass {inst.id}", idles is not None, bool(
                            not inst.manifest.outputs or self.bypassed(inst) or self.resting(inst) or self._cuts(inst)
                            or self.cuts_to(inst) is not None)))
        finally:
            self._plain = False
            self._frame_values, self.frame_reads, self._resting, self._memo = was
        for what, kept, fresh in pairs:
            if kept != fresh:
                self._say(what, kept, fresh)
