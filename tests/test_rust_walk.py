"""TRIAL (docs/research/rust-walk-trial.md): the Rust engine's numbers are params.Values' own, to the last bit, and
Python may write to an instance at any moment. Skipped where the engine isn't built (tools/build_engine.py)."""
import glob
import json
import os
import random
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]

from lumensynth import graph
from lumensynth import kept_params
from lumensynth import modulators
from lumensynth import params
from lumensynth.clock import ClockReading
from lumensynth.graph import Instance
from lumensynth.manifest import load_manifest
from lumensynth.measurements import Measurements

lumen_engine = pytest.importorskip("lumensynth.lumen_engine")
import walk_compare  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import rust_walk  # noqa: E402
from lumensynth.screens import Handover  # noqa: E402

MODULES = os.path.join(os.path.dirname(params.__file__), "modules")
MANIFESTS = [load_manifest(f).grown(["input1", "input2"], ["output1", "output2"])
             for f in sorted(glob.glob(os.path.join(MODULES, "*"))) if os.path.isfile(os.path.join(f, "manifest.json"))]


class Pair:
    """One module's parameters twice: as params.py has them, and in an engine."""

    def __init__(self, manifest, monkeypatch, **state):
        monkeypatch.setattr(kept_params, "LEVEL", 0)
        self.plain = params.Values(manifest, **state)
        monkeypatch.setattr(kept_params, "LEVEL", 5)
        self.rust = params.Values(manifest, **state)
        assert type(self.plain) is params.Values and type(self.rust) is rust_walk.RustValues
        self.both, self.inst = (self.plain, self.rust), Instance("it", manifest, self.rust)
        self.build()

    def build(self):
        m, ports = self.rust.manifest, rust_walk._ports(self.rust.manifest)
        self.engine = lumen_engine.Engine([{
            "inst": self.inst, "module": rust_walk._module(m), "manifest": m, "played": m, "wired": self.inst.wires, "wires": [], "closing": [],
            "looped": False, "fed_back": [], "sends": None, "always_sends": False, "watched": False, "may_hold": False,
            "samplers": list(range(len(ports))), "drawn": 0}], (96.0, 54.0), modulators._LENGTHS)
        self.rust.play_in(self.engine, 0)

    def do(self, fn):
        said = [fn(v) for v in self.both]
        assert said[0] == said[1] or said[0] is not said[0]

    def advance(self, dt, beats, clock, measures):
        self.plain.advance(dt, beats, clock, measures)
        said, names = self.engine.followed()
        assert said == 0
        seen = {n: (measures.value(n), *modulators.RANGES[measures.polarity(n)]) for n in names if n in measures}
        self.engine.advance(dt, beats, clock, measures, seen, [])

    def same(self):
        for asked in (self.rust.now, lambda: (self.engine.fill(5200.0), self.engine.values(0))[1]):
            plain, rust = self.plain.now(), asked()
            plain.update({p.id: {"stage_white": 5200.0, "canvas_width": 96.0, "canvas_height": 54.0}[p.follows]
                          for p in self.plain.manifest.follows_parameters if asked != self.rust.now and p.id not in self.plain.overrides})
            assert list(rust) == list(plain)
            assert {k: (type(v), v) for k, v in rust.items()} == {k: (type(v), v) for k, v in plain.items()}
        for p in self.plain.manifest.parameters:
            assert self.rust.current(p) == self.plain.current(p)
            assert self.rust.modulated(p) == self.plain.modulated(p)

    def same_state(self):
        """What moves, as Python finds it: which has the engine read it all again."""
        for name in ("positions", "glides", "masses", "bends", "mods"):
            plain, rust = getattr(self.plain, name), getattr(self.rust, name)
            assert {k: vars(v) if hasattr(v, "__dict__") else v for k, v in rust.items()} \
                == {k: vars(v) if hasattr(v, "__dict__") else v for k, v in plain.items()}


def something(pair, rng):
    """One write that a control message, a Preset, an Auto or the page could make."""
    m = pair.plain.manifest
    p, x, what = rng.choice(m.parameters), rng.choice((0.0, 1.0, 0.5, rng.random())), rng.randrange(12)
    if what < 4:
        arg = {"float": x, "choice": x, "toggle": x, "trigger": 1}.get(p.type, "#%06x" % rng.randrange(1 << 24))
        norm, now = p.type in ("float", "choice"), rng.random() < 0.2
        pair.do(lambda v: v.set(p.id, [arg], norm, now))
    elif what < 7:
        shape = rng.choice((*modulators.SHAPES, "off"))
        pair.do(lambda v: v.set_mod(p.id, "shape", [shape]))
        for setting, arg in (("depth", rng.uniform(-1, 1)), ("rate", rng.choice(modulators.DIVISIONS)), ("sync", rng.randrange(2)),
                             ("phase", rng.random()), ("restart", rng.choice(modulators.RESTARTS)), ("start", 1), ("min", 0.2)):
            if rng.random() < 0.6 and shape != "off":
                pair.do(lambda v, s=setting, a=arg: v.set_mod(p.id, s, [a]))
    elif what == 7:
        pair.do(lambda v: v.set_mod(p.id, "source", ["test/level"]))
        pair.do(lambda v: v.set_mod(p.id, "release", [0.3]))
        pair.do(lambda v: v.set_mod(p.id, "depth", [0.7]))
    elif what == 8 and p.type == "float":
        lo, hi = p.range
        pair.do(lambda v: v.set_range(p.id, [] if x == 1.0 else [lo + (hi - lo) * 0.2, lo + (hi - lo) * 0.7]))
    elif what == 9 and p.type == "float":           # an Auto (fades.py), past Values.set
        for v in pair.both:
            v.targets[p.id] = p.range[1]
            v.glides[p.id].set(p.range[1], 0.0)
    elif what == 10:                                # a Preset (presets.py), whole attributes
        rates = {q.id for q in m.parameters if q.rate and x > 0.4}
        for v in pair.both:
            v.per_beat = set(rates)
            v.overrides -= {p.id}
    elif what == 11:
        seconds = [] if x == 1.0 else [rng.choice((0.0, 0.5))]
        pair.do(lambda v: v.set_glide(p.id, seconds))
        if p.field:
            pair.do(lambda v: v.set_depth(p.id, [x]))


@pytest.mark.parametrize("manifest", MANIFESTS, ids=lambda m: m.id)
def test_moves_as_params_does(manifest, monkeypatch):
    if not manifest.parameters:
        pytest.skip("no parameters")
    rng, measured = random.Random(manifest.id), Measurements()
    measured.offer("test/level", "Test", "unipolar")
    pair, beat, bar = Pair(manifest, monkeypatch, seed=7), 0.0, 4
    for n in range(300):
        if rng.random() < 0.3:
            something(pair, rng)
        dt = rng.choice((1 / 30, 1 / 60, 0.1, 1 / 30)) if rng.random() < 0.95 else rng.choice((0.0, 2.0, -0.2))
        bpm = rng.choice((120.0, 97.3))
        beats = max(dt, 0.0) * bpm / 60
        beat, bar = beat + beats, rng.choice((4, 4, 4, 3)) if n % 50 == 0 else bar
        measured.publish({"test/level": rng.random()})
        pair.advance(dt, beats, ClockReading(beat, bpm, bar, n % 3 == 0), measured.take())
        pair.same()
        if rng.random() < 0.05:
            pair.same_state()
        if rng.random() < 0.02:
            pair.build()                            # another graph plays them on (a live edit)


# ------------------------------------------------------------ what draws
@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Screens:
    """Displays with nothing on them: no window opens (Host.sends.screens)."""

    def __init__(self):
        self.handover = Handover()

    def __getattr__(self, name):
        return lambda *args, **kwargs: {}


@pytest.fixture
def checked(ctx, monkeypatch, tmp_path):
    """A Host on the Rust walk, which asks graph.py's questions too on every frame."""
    monkeypatch.setattr(kept_params, "LEVEL", 6)
    monkeypatch.setattr(rust_walk, "CHECK", "1")
    with Host((32, 18), ctx=ctx, senders=walk_compare.no_senders, folder=str(tmp_path)) as host:
        host.sends.screens = Screens()
        yield host
        assert type(host.graph) is rust_walk.RustGraph and host.graph.level == 6
        assert host.graph.mismatches == []


def frame(host, n=iter(range(1, 10 ** 6))):
    host.set_time(next(n) / 30)
    host.run_frame()
    return set(host.graph.ran)


def solids(*rest, wires=()):
    return {"format": 1, "instances": [{"id": f"solid{n}", "module": "solid"} for n in (1, 2, 3)] + list(rest), "wires": list(wires)}


def wire(source, to, port="picture"):
    return {"from": [source, "picture"], "to": [to, port]}


def test_what_a_full_screen_switched_off_showed_stops(checked):
    checked.load_patch(solids({"id": "out1", "module": "fullscreen_out", "params": {"display": "Projector"}},
                              {"id": "out2", "module": "video_out"}, wires=[wire("solid1", "out1"), wire("solid2", "out2")]))
    assert frame(checked) == {"solid1", "out1", "solid2", "out2"}
    for on, ran in ((0, {"solid2", "out2"}), (1, {"solid1", "out1", "solid2", "out2"})):
        checked.apply_control_message("/lumensynth/out1/on", [on])
        assert frame(checked) == ran


def test_what_a_watched_viewer_follows_runs(checked):
    checked.load_patch(solids({"id": "viewer1", "module": "viewer"}, {"id": "out1", "module": "video_out"},
                              {"id": "off1", "module": "fullscreen_out", "params": {"display": "Projector", "on": False}},
                              wires=[wire("solid1", "viewer1"), wire("solid2", "off1"), wire("solid3", "out1")]))
    checked.watch(["viewer1"])
    assert frame(checked) == {"viewer1", "solid1", "out1", "solid3"}
    for address, arg, ran in (("output", "off1", {"solid1"}), ("follows", "output", {"solid2"}), ("output", "out1", set()),
                              ("output", "gone", {"solid1"}), ("follows", "selected", set()), ("follows", "its_wire", {"solid1"})):
        checked.apply_control_message(f"/lumensynth/viewer1/{address}", [arg])
        assert frame(checked) - {"viewer1", "out1", "solid3"} == ran, (address, arg)
    checked.choose_preview("solid2")
    checked.apply_control_message("/lumensynth/viewer1/follows", ["selected"])
    assert frame(checked) - {"viewer1", "out1", "solid3"} == {"solid2"}


PHASE = {"id": "pattern1", "module": "pattern"}         # (a failed module's output is of its input's kind: not a picture)
PHASE_WIRE = {"from": ["pattern1", "phase"], "to": ["color1", "picture"]}


def test_a_module_that_fails_passes_its_input_on_at_once(checked, monkeypatch):
    checked.load_patch(solids(PHASE, {"id": "color1", "module": "color"}, {"id": "color2", "module": "color"}, {"id": "out1", "module": "video_out"},
                              wires=[PHASE_WIRE, wire("color1", "color2"), wire("color2", "out1")]))
    frame(checked)
    draw = rust_walk.RustGraph._draw

    def fails(graph, step, time):
        if step.inst.id == "color1":
            raise RuntimeError("no")
        draw(graph, step, time)
    monkeypatch.setattr(rust_walk.RustGraph, "_draw", fails)
    checked.apply_control_message("/lumensynth/color1/gain_r", [0.5])
    for _ in range(3):
        frame(checked)
    assert "didn't run" in checked.graph.errors["color1"]
    assert (checked.read_output("color1") == checked.read_output("pattern1", "phase")).all()


def test_a_history_over_the_budget_passes_its_input_on_until_there_is_room(checked):
    checked.load_patch(solids(PHASE, {"id": "delay1", "module": "delay", "params": {"length": 10}}, {"id": "color2", "module": "color"},
                              {"id": "out1", "module": "video_out"},
                              wires=[{**PHASE_WIRE, "to": ["delay1", "picture"]}, wire("delay1", "color2"), wire("color2", "out1")]))
    enough = checked.history_budget
    for budget, refused in ((enough, False), (1, True), (enough, False)):
        checked.history_budget = budget
        checked.apply_control_message("/lumensynth/color2/gain_r", [0.5 if refused else 1.0])
        for _ in range(3):
            frame(checked)
        assert (checked.graph.instances["delay1"].refused is not None) == refused
        with checked.graph.values_held():
            assert checked.graph._describe(("delay1", "picture"))[0] == ("phase" if refused else "picture")


@pytest.mark.parametrize("name", ["effect_chain", "bus_router", "matrix_router"])
def test_a_patch_played_by_hand_draws_as_on_graph_py(ctx, name, monkeypatch):
    path = os.path.join(ROOT, "patches", f"{name}.json")
    if not os.path.isfile(path):
        pytest.skip(f"no {name}")
    with open(path, encoding="utf-8") as f:
        patch = json.load(f)
    walk_compare.small(patch)
    for module, attribute in ((walk_compare.receives, "time"), (walk_compare.receives, "OPEN_GRACE"),
                              (walk_compare.countdown.CountdownService, "clock"), (walk_compare.media, "open_media"),
                              (walk_compare.media.Player, "want"), (walk_compare.tracking.Tracker, "hand")):
        monkeypatch.setattr(module, attribute, getattr(module, attribute))      # (put back after: stand_ins replaces them)
    monkeypatch.setattr(kept_params, "LEVEL", 0)
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", "")
    walk_compare.stand_ins()
    args = type("Args", (), {"seed": 1, "level": 6, "frames": 60, "pictures": 5, "most": 1, "still": False})
    found, _ = walk_compare.play(ctx, patch, args, lambda text: None)
    assert not found, found


@pytest.mark.parametrize("outputs", [["output1"], ["output1", "output2"]])      # as it has now (an equal manifest), and more
def test_values_that_took_on_a_staged_edits_manifest_play_on_in_this_graph(checked, outputs):
    """Host._carry_values hands them to the staged graph, and this one draws until that has warmed up, or is dropped."""
    checked.load_patch(solids({"id": "matrix1", "module": "matrix"}, {"id": "out1", "module": "video_out"}, {"id": "color1", "module": "color"},
                              wires=[wire("solid1", "matrix1", "input1"), {"from": ["matrix1", "output1"], "to": ["color1", "picture"]},
                                     wire("color1", "out1")]))
    checked.apply_control_message("/lumensynth/matrix1/output1", [1])
    for _ in range(3):
        frame(checked)
    plays, engine, drawn = checked.graph, checked.graph.engine, dict(checked.graph.drawn)
    inst = plays.instances["matrix1"]
    was = inst.values.manifest
    inst.values.adopt(load_manifest(os.path.join(MODULES, "matrix")).grown(["input1"], outputs))
    assert inst.values.manifest is not was and (inst.values.manifest.parameters == was.parameters) == (len(outputs) == 1)
    for _ in range(3):
        frame(checked)
    assert checked.graph is plays and plays.engine is engine
    assert plays.drawn["solid1"] == drawn["solid1"]                 # what held holds on


@pytest.mark.parametrize("level", [5, 6])
def test_without_the_module_the_app_runs_graph_pys_walk(ctx, level, monkeypatch, caplog):
    monkeypatch.setattr(kept_params, "LEVEL", level)
    monkeypatch.setattr(rust_walk, "lumen_engine", None)
    monkeypatch.setattr(rust_walk, "WHY", "not built", raising=False)
    monkeypatch.setattr(rust_walk, "_warned", set())
    with Host((32, 18), ctx=ctx, senders=walk_compare.no_senders) as host:
        host.load_patch(solids({"id": "out1", "module": "video_out"}, wires=[wire("solid1", "out1")]))
        assert frame(host) == {"solid1", "out1"}
        assert type(host.graph) is graph.Graph and type(host.graph.instances["solid1"].values) is params.Values
    assert sum("isn't built" in r.getMessage() for r in caplog.records) == 1
