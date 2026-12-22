"""Half size (graph.py, manifest.HALF_SIZE, scoobiekw/MagicLumenSynth#705), through the headless
Host: an instance whose Half size is on draws at half the canvas's width and height (rounded up),
its pass targets and histories too, while its wires, and so whatever reads them downstream, stay
at the canvas's size; it is kept in the patch (a patch without it opens at full size) and not in
a Preset; a module that can't draw at half size draws at full size, saying why. The GL tests skip
without an OpenGL 3.3 context."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import graph as graph_module  # noqa: E402
from lumensynth import presets  # noqa: E402
from lumensynth.manifest import BYPASS  # noqa: E402
from lumensynth.manifest import HALF_SIZE  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 15, 9                # odd, so half size rounds up: 8 x 5
HALF = (8, 5)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Sender:
    def send(self, texture):
        pass

    def release(self):
        pass


def make_host(ctx):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=lambda system, name: Sender())


def frame(host, t):
    host.set_time(t)
    host.run_frame()


def wire(a, b):
    return {"from": a.split("."), "to": b.split(".")}


def patch(half=None, module="feedback", params=None):
    """A swatch through `module` (Half size `half`: None leaves it out of the patch) into Video Out."""
    own = dict(params or {})
    if half is not None:
        own["half_size"] = half
    return {"format": 2,
            "instances": [{"id": "src", "module": "swatch", "params": {"r": 1.0, "g": 0.5, "b": 0.25}},
                          {"id": "fx", "module": module, "params": own},
                          {"id": "out1", "module": "video_out"}],
            "wires": [wire("src.picture", "fx.picture"), wire("fx.picture", "out1.picture")]}


def instance(host, iid):
    return host.graph.instances[iid]


# ------------------------------------------------------------------ the parameter
def test_every_module_with_bypass_has_half_size_off_just_before_it():
    registry = Registry([MODULES_DIR])
    for mid in registry.ids():
        m = registry.get(mid)
        assert m.half_size == m.bypass, mid
        if m.half_size:
            assert m.parameters[-2:] == (HALF_SIZE, BYPASS), mid
    assert HALF_SIZE.default is False
    color = registry.get("color")
    assert color.grown(["picture"]).parameters.count(HALF_SIZE) == 1       # not added twice
    assert not registry.get("video_out").half_size                          # an Output has neither


# ------------------------------------------------------------------ kept in the patch
def test_half_size_round_trips_in_the_patch(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=True))
        frame(host, 0.1)
        saved = json.loads(json.dumps(host.patch()))
        assert next(i for i in saved["instances"] if i["id"] == "fx")["params"]["half_size"] is True
        host.load_patch(saved)
        frame(host, 0.2)
        assert instance(host, "fx").half is not None and instance(host, "fx").half.size == HALF
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        saved = json.loads(json.dumps(host.patch()))
        assert next(i for i in saved["instances"] if i["id"] == "fx")["params"]["half_size"] is False


def test_a_patch_without_half_size_opens_at_full_size_and_draws_as_before(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=None))
        for n in range(3):
            frame(host, 0.1 * (n + 1))
        fx = instance(host, "fx")
        assert fx.half is None and fx.target_size == (W, H)
        assert all(r.size == (W, H) for r in fx.histories.values())
        before = host.read_output("out1")
        host.load_patch(patch(half=False))
        for n in range(3):
            frame(host, 0.1 * (n + 1))
        assert np.array_equal(host.read_output("out1"), before)


def test_a_preset_neither_keeps_nor_changes_half_size(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=True))
        frame(host, 0.1)
        fx = instance(host, "fx")
        default = presets.default(fx.manifest)
        assert "half_size" not in default["params"] and "decay" in default["params"]
        presets.apply(fx.values, {**default, "params": {**default["params"], "half_size": False}})
        assert fx.values.targets["half_size"] is True


# ------------------------------------------------------------------ what it draws at
def test_feedback_at_half_size_keeps_its_loop_at_half_size_and_its_wires_at_the_canvas(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=True))
        for n in range(3):
            frame(host, 0.1 * (n + 1))
        fx = instance(host, "fx")
        assert fx.half.size == HALF
        assert {tuple(t.size) for t in fx.half.outputs.values()} == {HALF}
        assert [tuple(r.size) for r in fx.histories.values()] == [HALF]                 # its loop
        assert {tuple(w.texture.size) for w in fx.outputs.values()} == {(W, H)}         # its wires
        assert host.read_output("fx").shape == (H, W, 4)
        assert host.read_output("out1").shape == (H, W, 4)


def halved(size):
    return tuple(-(-n // 2) for n in size)


def test_edges_pass_targets_are_at_half_size(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=True, module="edges", params={"operator": "canny", "paint": 2.0}))
        for n in range(2):
            frame(host, 0.1 * (n + 1))
        fx = instance(host, "edges" if "edges" in host.graph.instances else "fx")
        glow = {name: t for name, t in fx.targets.items() if name.startswith("glow_")}
        assert glow and fx.targets.keys() - glow.keys()
        assert {tuple(t.texture.size) for n, t in fx.targets.items() if n not in glow} == {HALF}
        assert {tuple(t.texture.size) for t in glow.values()} == {halved(HALF)}         # Glow draws at half of the canvas it has
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frame(host, 0.3)
        assert {tuple(t.texture.size) for n, t in fx.targets.items() if n not in glow} == {(W, H)}   # made again at full size
        assert {tuple(fx.targets[n].texture.size) for n in glow} == {halved((W, H))}
        assert fx.half is None


@pytest.mark.parametrize("module, params", [("color", {"invert": True}), ("feedback", {"zoom": 0.9})])
def test_a_flat_picture_comes_out_downstream_at_the_canvas_size_as_at_full_size(ctx, module, params):
    with make_host(ctx) as host:
        host.load_patch(patch(half=False, module=module, params=params))
        for n in range(4):
            frame(host, 0.1 * (n + 1))
        full = host.read_output("out1")
        host.load_patch(patch(half=True, module=module, params=params))
        for n in range(4):
            frame(host, 0.1 * (n + 1))
        assert instance(host, "fx").half is not None
        half = host.read_output("out1")
        assert half.shape == (H, W, 4)
        assert np.allclose(half, full, atol=2e-3)


def test_markers_keep_their_places_at_half_size(ctx):
    with make_host(ctx) as host:
        doc = {"format": 2,
               "instances": [{"id": "src", "module": "markers"},
                             {"id": "fx", "module": "color", "params": {"half_size": True}},
                             {"id": "out1", "module": "video_out"}],
               "wires": [wire("src.picture", "fx.picture"), wire("fx.picture", "out1.picture")]}
        host.load_patch(doc)
        frame(host, 0.1)
        out = host.read_output("out1")              # top row first
        assert out.shape == (H, W, 4)
        assert out[0, 0, 0] > 0.5 and out[0, 0, 1] < 0.5            # red at the top-left
        assert out[0, -1, 1] > 0.5 and out[0, -1, 0] < 0.5          # green at the top-right
        assert out[-1, -1, 2] > 0.5 and out[-1, -1, 0] < 0.5        # blue at the bottom-right


# ------------------------------------------------------------------ refused
def test_a_module_that_cant_draw_at_half_size_refuses_saying_why_and_draws_at_full_size(ctx):
    registry = Registry([MODULES_DIR])
    router = registry.get("router")
    assert router.half_size and "Router" in graph_module.half_refusal(router)
    assert graph_module.half_refusal(registry.get("feedback")) is None
    assert graph_module.half_refusal(registry.get("edges")) is None
    with make_host(ctx) as host:
        doc = patch(half=False, module="kaleidoscope")
        host.load_patch(doc)
        frame(host, 0.1)
        full = host.read_output("out1")
        host.apply_control_message("/lumensynth/fx/half_size", [1])
        frame(host, 0.2)
        why = host.graph.errors.get("fx")
        assert why is not None and "can't draw at half size" in why and "kaleidoscope" in why
        assert instance(host, "fx").half is None
        assert np.array_equal(host.read_output("out1"), full)
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frame(host, 0.3)
        assert "fx" not in host.graph.errors
