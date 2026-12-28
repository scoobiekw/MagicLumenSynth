"""An idle instance has no pictures of its own (docs/adr/0018; Graph.bare): what each Output shows
is what it showed when every instance kept them (graph.KEEP_ALL), a cut to a hidden chain included.

The tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe)."""
import json
import os
import sys
import tempfile
import threading
from contextlib import contextmanager

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
moderngl = pytest.importorskip("moderngl")

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

W, H = 96, 64
IDLE = 14           # frames after which what went idle has given its pictures back, as `quick` sets it


class Sender:
    def send(self, texture):
        pass

    def release(self):
        pass


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(graph, "KEEP_ALL", False)
    monkeypatch.setattr(graph, "KEEP_IDLE", 8)
    monkeypatch.setattr(graph, "IDLE_LOOK", 2)


def no_devices(system, name, options, receives):
    raise LookupError(f"no {system} source in the tests")


@contextmanager
def playing(ctx, patch, size=(W, H)):
    with tempfile.TemporaryDirectory() as folder:
        with Host(size, ctx=ctx, module_dirs=[MODULES_DIR], folder=folder, senders=lambda system, name: Sender(),
                  receivers=no_devices, sources=lambda system, receives: []) as h:
            h.sends.screens.platform = "none"           # no window, no camera, no NDI source
            h.load_patch(patch)
            h.set_time(0.0)
            yield h


def frame(h, n=1):
    for _ in range(n):
        h.run_frame()
        h.set_time(h.time + 1 / 60)


def say(h, where, value):
    assert h.apply_control_message("/lumensynth/" + where, [value])


def shown(h):
    """The pictures the Outputs last drew, by Output."""
    return {i.id: np.frombuffer(i.send.texture.read(), np.uint8) for i in h.graph.instances.values()
            if i.send is not None and i.send.texture is not None}


def box(iid, module, **params):
    return {"id": iid, "module": module, "params": params}


def wired(*pairs):
    return [{"from": a.split("/"), "to": b.split("/")} for a, b in pairs]


def patch():
    """a -> bus input 1; b -> twist -> late (a Delay) -> bus input 2; bus -> mix a, c -> fold (at
    half size) -> mix b; mix -> out. Input 1 is on air, and mix is fully on a."""
    return {"format": 5, "instances": [
        box("a", "pattern", spacing=0.05), box("b", "pattern", spacing=0.07, angle=40.0, spin=30.0),
        box("c", "pattern", spacing=0.03, angle=80.0), box("twist", "twirl"), box("late", "delay"),
        box("fold", "rgb_shift", half_size=True),
        box("bus", "router", program=1, preview=1, quantize="immediate", keep_preview=False),
        box("mix", "mixer", crossfade=0.0, quantize="immediate"), box("out", "video_out")],
        "wires": wired(("a/picture", "bus/input1"), ("b/picture", "twist/picture"), ("twist/picture", "late/picture"),
                       ("late/picture", "bus/input2"), ("bus/program", "mix/a"), ("c/picture", "fold/picture"),
                       ("fold/picture", "mix/b"), ("mix/picture", "out/picture"))}


CHAIN = {"b", "twist", "late"}
SIDE = {"c", "fold"}


def out_of_the_pool(h):
    """The textures the running graph has from the pool, and those it says it has."""
    g = h.graph
    smaller = sum(len(i.half.inputs) for i in g.instances.values() if i.half is not None)   # (not in shapes())
    return len(h.pool._ours) - len(h.pool), len(g.shapes()) + len(g.previous) + smaller


# ---------------------------------------------------------------------------- who has pictures
def test_only_what_runs_has_pictures_of_its_own(ctx):
    with playing(ctx, patch()) as h:
        frame(h)
        assert h.graph.bare == CHAIN | SIDE
        assert h.graph.given == 0                       # what runs had its own as the patch loaded
        black = {w.texture.glo for iid in h.graph.bare for w in h.graph.instances[iid].outputs.values()}
        assert len(black) == 1                          # one for all of them
        used, said = out_of_the_pool(h)
        assert used == said


def test_a_chain_that_comes_on_gets_pictures_and_gives_them_back_once_idle(ctx):
    with playing(ctx, patch()) as h:
        frame(h)
        say(h, "bus/program", 2)
        frame(h)
        assert h.graph.bare == SIDE                     # (a isn't idle for long enough yet)
        assert h.graph.given == 4                       # (a Delay has two: what it shows and what it records)
        frame(h, IDLE)
        assert h.graph.bare == {"a"} | SIDE
        say(h, "bus/program", 1)
        frame(h, IDLE)
        assert h.graph.bare == CHAIN | SIDE
        used, said = out_of_the_pool(h)
        assert used == said


def test_a_cut_back_soon_finds_the_pictures_there(ctx):
    with playing(ctx, patch()) as h:
        frame(h)
        say(h, "bus/program", 2)
        frame(h, 3)
        given = h.graph.given
        say(h, "bus/program", 1)
        frame(h, 3)
        say(h, "bus/program", 2)
        frame(h, 3)
        assert h.graph.given == given


def test_a_cut_compiles_nothing_and_takes_spares_the_last_chain_gave_back(ctx):
    with playing(ctx, patch()) as h:
        frame(h)
        for program in (2, 1, 2, 1):
            say(h, "bus/program", program)
            frame(h, IDLE)
        made, compiles = h.pool.made, h.graph.compiles
        say(h, "bus/program", 2)
        frame(h)
        assert (h.pool.made, h.graph.compiles) == (made, compiles)


def test_what_the_window_shows_has_its_pictures(ctx):
    with playing(ctx, patch()) as h:
        h.watch(["late"])
        frame(h, IDLE)
        assert h.graph.bare == SIDE
        h.apply_edits([{"op": "add_instance", "instance": {"id": "new", "module": "color"}}])
        assert h.graph.bare == SIDE | {"new"}           # and as an edit lands
        h.watch([])
        frame(h, IDLE)
        assert h.graph.bare == CHAIN | SIDE | {"new"}


def test_a_thumbnail_of_a_bare_instance_is_its_picture_and_leaves_it_bare_again(ctx):
    with playing(ctx, patch()) as h:
        frame(h, 2)
        assert h.graph.shown("late", "picture") is None     # nothing to show yet, rather than black
        h.refresh(["late"])
        wire = h.graph.shown("late", "picture")
        assert np.frombuffer(wire.texture.read(), np.float32 if wire.texture.dtype == "f4" else np.float16).any()
        frame(h, 2)
        assert h.graph.bare == CHAIN | SIDE
        assert h.graph.read("twist").any()              # read() too


def test_a_bare_instance_can_be_renamed(ctx):
    with playing(ctx, patch()) as h:
        frame(h)
        h.graph.rename("twist", "turned")
        assert h.graph.bare == {"b", "turned", "late"} | SIDE
        say(h, "bus/program", 2)
        frame(h)
        assert shown(h)["out"].any()


def test_every_instance_keeps_its_pictures_if_asked_to(ctx, monkeypatch):
    monkeypatch.setattr(graph, "KEEP_ALL", True)
    with playing(ctx, patch()) as h:
        frame(h, IDLE)
        assert not h.graph.bare and not h.graph._black
        used, said = out_of_the_pool(h)
        assert used == said


def test_a_cut_with_no_room_on_the_card_shows_black_until_there_is(ctx, monkeypatch):
    with playing(ctx, patch()) as h:
        frame(h)
        real = h.pool.framebuffer

        def full(textures):
            raise moderngl.Error("the framebuffer is not complete")
        monkeypatch.setattr(h.pool, "framebuffer", full)
        say(h, "bus/program", 2)
        frame(h, 2)                                     # the frames go on
        assert CHAIN <= h.graph.bare and not shown(h)["out"].reshape(-1, 4)[:, :3].any()
        monkeypatch.setattr(h.pool, "framebuffer", real)
        frame(h)
        assert h.graph.bare == SIDE and shown(h)["out"].reshape(-1, 4)[:, :3].any()
        used, said = out_of_the_pool(h)
        assert used == said


def test_the_warm_up_holds_one_hidden_instances_targets_at_a_time(ctx, monkeypatch):
    """So what an edit takes at most is what edit_room counts, however many modules are hidden."""
    def most(hidden):
        doc = {"format": 5, "instances": [box("a", "pattern"), box("out", "video_out")] + [
            box(f"soft{n}", "blur", amount=0.5) for n in range(hidden)],
            "wires": wired(("a/picture", "out/picture"), *((("a/picture", f"soft{n}/picture")) for n in range(hidden)))}
        with playing(ctx, doc) as h:
            return h.pool.made
    assert most(12) == most(2)


# ---------------------------------------------------------------------------- the same pictures
def play(ctx, patch, script, frames, keep_all, size=(W, H)):
    """What the Outputs show on each frame, and the most instances that were bare. script: {frame:
    [(address, value) or [live edits]]}, done before it."""
    graph.KEEP_ALL = keep_all                           # (`quick` puts it back)
    seen, bare = [], 0
    with playing(ctx, patch, size) as h:
        for n in range(frames):
            for step in script.get(n, ()):
                if isinstance(step, tuple):
                    say(h, *step)
                else:                                   # as the page sends them: built a frame ahead
                    t = threading.Thread(target=h.apply_edits, args=(step,))
                    t.start()
                    t.join()
            frame(h)
            seen.append(shown(h))
            bare = max(bare, len(h.graph.bare))
        used, said = out_of_the_pool(h)
        assert used == said
        assert not h.graph.errors
    return seen, bare


def differ(a, b):
    """The frames on which two plays (play) don't show the same."""
    return [n for n, (x, y) in enumerate(zip(a, b)) if x.keys() != y.keys() or any((x[k] != y[k]).any() for k in x)]


def cuts():
    """Cuts to and from everything hidden in patch(), idle long enough before each to be bare."""
    moves = [("bus/program", 2), ("mix/crossfade", 1.0), ("bus/program", 1), ("mix/crossfade", 0.0), ("bus/program", 2),
             ("mix/crossfade", 0.5), ("bus/program", 1), ("late/bypass", 1), ("bus/program", 2), ("mix/crossfade", 0.0)]
    return {(n + 1) * (IDLE + 2): [move] for n, move in enumerate(moves)}


def test_cuts_show_what_they_did_with_every_picture_kept(ctx):
    script = cuts()
    frames = max(script) + IDLE
    kept, none = play(ctx, patch(), script, frames, True)
    mine, bare = play(ctx, patch(), script, frames, False)
    assert none == 0 and bare == 5
    assert differ(kept, mine) == []
    for n in script:                                    # and the first frame of a cut isn't black
        assert mine[n]["out"].reshape(-1, 4)[:, :3].any()
    assert len({s["out"].tobytes() for s in mine}) > 20


def test_edits_while_chains_are_hidden_show_what_they_did(ctx):
    script = cuts()
    at = IDLE + 7
    script[at] = [[{"op": "add_instance", "instance": {"id": "new", "module": "color", "params": {"hue_shift": 0.3}}}]]
    script[at + 16] = [[{"op": "add_wire", "from": ["twist", "picture"], "to": ["new", "picture"]},
                        {"op": "add_wire", "from": ["new", "picture"], "to": ["late", "picture"]}]]
    script[at + 50] = [[{"op": "remove_instance", "id": "fold"}, {"op": "add_wire", "from": ["c", "picture"], "to": ["mix", "b"]}]]
    script = {n: script[n] for n in sorted(script)}
    frames = max(script) + IDLE
    kept, _ = play(ctx, patch(), script, frames, True)
    mine, bare = play(ctx, patch(), script, frames, False)
    assert bare >= 5
    assert differ(kept, mine) == []


@pytest.mark.parametrize("name", ["bus_router", "matrix_router", "effect_chain", "performance_instrument"])
def test_a_bundled_patch_shows_what_it_did(ctx, name):
    with open(os.path.join(ROOT, "patches", name + ".json"), encoding="utf-8") as f:
        doc = json.load(f)
    for inst in doc["instances"]:                       # nothing here moves a camera or opens one (playing)
        if inst["module"] == "ptz":
            inst.setdefault("params", {})["address"] = "none"
        if inst["module"] in ("camera_in", "ndi_in"):
            inst["module"], inst["params"] = "pattern", {"spin": 20.0}
            inst.pop("version", None)
    script = {20: [[{"op": "add_instance", "instance": {"id": "zz_new", "module": "color"}}]],
              30: [[{"op": "remove_instance", "id": "zz_new"}]]}
    kept, _ = play(ctx, doc, script, 40, True)
    mine, _ = play(ctx, doc, script, 40, False)
    assert kept[-1] and differ(kept, mine) == []


# ---------------------------------------------------------------------------- feedback
def loop():
    """A loop through a Bus router: mix (a: seed, b: turn) -> bus input 1 -> turn -> mix; other -> bus
    input 2. turn is the first of it in the patch, so the wire that closes it leaves the Router."""
    return {"format": 5, "instances": [
        box("turn", "twirl"), box("mix", "mixer", crossfade=0.5, quantize="immediate"),
        box("seed", "pattern", spacing=0.05), box("bus", "router", program=1, preview=1, quantize="immediate", keep_preview=False),
        box("other", "pattern", spacing=0.03, angle=50.0), box("out", "video_out")],
        "wires": wired(("seed/picture", "mix/a"), ("turn/picture", "mix/b"), ("bus/program", "turn/picture"),
                       ("mix/picture", "bus/input1"), ("other/picture", "bus/input2"), ("mix/picture", "out/picture"))}


def test_a_loop_keeps_its_memory_while_it_is_idle(ctx):
    script = {20: [("mix/crossfade", 0.0)], 20 + 2 * IDLE: [("mix/crossfade", 0.5)]}
    kept, _ = play(ctx, loop(), script, 80, True)
    mine, _ = play(ctx, loop(), script, 80, False)
    assert differ(kept, mine) == []


def test_what_a_router_can_put_on_a_loop_keeps_its_pictures(ctx):
    """A feedback wire is read a frame late: what it is cut to shows its last frame at once."""
    patch = loop()                          # far -> pick, a Router -> the loop's own Router, in other's place
    patch["instances"] += [box("far", "pattern", spacing=0.02), box("aside", "pattern"),
                           box("pick", "router", program=1, preview=1, quantize="immediate", keep_preview=False)]
    patch["wires"] = [w for w in patch["wires"] if w["to"] != ["bus", "input2"]] + wired(
        ("other/picture", "pick/input1"), ("far/picture", "pick/input2"), ("pick/program", "bus/input2"))
    with playing(ctx, patch) as h:
        assert h.graph.feedback == {("turn", "picture")}
        frame(h, IDLE)
        assert h.graph.bare == {"aside"}
    script = {20: [("bus/program", 2)], 40: [("pick/program", 2)], 60: [("bus/program", 1)], 80: [("bus/program", 2)]}
    kept, _ = play(ctx, patch, script, 90, True)
    mine, _ = play(ctx, patch, script, 90, False)
    assert differ(kept, mine) == []


@pytest.mark.parametrize("edited", [False, True])
def test_a_loop_bypassed_while_idle_shows_its_last_copy(ctx, edited):
    """What feeds the bypassed instance is bare, so there is no last frame of it: not black for a frame,
    nor after a live edit made meanwhile."""
    patch = loop()
    patch["instances"] = [i for i in patch["instances"] if i["id"] not in ("bus", "other")] + [
        box("tint", "color", hue_shift=0.2), box("show", "mixer", crossfade=0.0, quantize="immediate"), box("still", "pattern")]
    patch["wires"] = wired(("seed/picture", "mix/a"), ("turn/picture", "mix/b"), ("mix/picture", "tint/picture"),
                           ("tint/picture", "turn/picture"), ("mix/picture", "show/a"), ("still/picture", "show/b"),
                           ("show/picture", "out/picture"))
    with playing(ctx, patch) as h:
        g = h.graph
        assert g.feedback == {("turn", "picture")}
        frame(h, IDLE)
        before = g.previous[("tint", "picture")][0].read()
        say(h, "show/crossfade", 1.0)
        frame(h, IDLE)
        assert g.bare == {"mix", "seed"}
        say(h, "tint/bypass", 1)
        frame(h)
        if edited:
            h.apply_edits([{"op": "add_instance", "instance": {"id": "new", "module": "color"}}])
            assert h.graph is not g
            g = h.graph
            frame(h)
        say(h, "show/crossfade", 0.0)
        frame(h)
        after = g.previous[("tint", "picture")][0].read()
        assert np.frombuffer(before, np.uint8).any() and np.frombuffer(after, np.uint8).any()
        frame(h)
        assert g.previous[("tint", "picture")][0].read() != after
