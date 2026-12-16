"""Blend shader seam: the GPU shader the browser preview and the live (Spout/Syphon)
output draw with (blend.fragment_shader, patterns from shaders/MoireField.glsl) must
match the frames the app renders to MOV / PNG (moire_studio.render_frame).

Needs an OpenGL 3.3 context (moderngl): it skips without one, except on CI, where REQUIRE_GL makes that a failure."""
import math
import os
import sys
import tempfile

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "reference"))     # Magic Moire Studio, the reference (conftest.py adds it too)
os.environ.setdefault("MOIRE_CONFIG_DIR", tempfile.mkdtemp())   # importing the app reads settings

pytest.importorskip("moderngl")
import blend  # noqa: E402
import moire_studio  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from live_output import layer_angle  # noqa: E402

KINDS = list(moire_studio.PATTERNS)


@pytest.fixture(scope="module")
def gpu():
    ctx = standalone_context(330)
    prog = ctx.program(vertex_shader=blend.VERTEX_GL, fragment_shader=blend.fragment_shader(webgl=False))
    yield ctx, prog, ctx.vertex_array(prog, [])
    ctx.release()


def gpu_frame(gpu, state, t, live=False):
    """What the live output draws for this state at time t, as uint8 (top row first).
    live: t is the running clock (a curl part way through a change shows); else as renders."""
    ctx, prog, vao = gpu
    w, h = state["width"], state["height"]
    A, B = state["layers"]
    fbo = ctx.simple_framebuffer((w, h), components=4)
    fbo.use()
    fbo.clear()
    for sfx, L in (("A", A), ("B", B)):
        prog["off" + sfx].value = (float(L["x"]), float(L["y"]))
        prog["ang" + sfx].value = math.radians(layer_angle(L, t))
    prog["hasB"].value = 1 if B.get("on", True) else 0
    prog["R"].value = (float(w), float(h))
    for k, v in blend.uniforms(state, state["layers"], KINDS, t=t if live else None).items():
        prog[k].value = v
    vao.render(vertices=3)
    out = np.frombuffer(fbo.read(components=4), np.uint8).reshape(h, w, 4)[::-1]
    fbo.release()
    return out


def app_frame(state, t):
    layers = moire_studio.active_layers(state["layers"])
    canv = [moire_studio.layer_canvas(L, state["width"], state["height"]) for L in layers]
    return moire_studio.render_frame(layers, canv, state["width"], state["height"], t, state["mode"],
                                     state["background"])


def state(mode="difference", background="black", **b):
    A = {"kind": "spiral", "period": 22, "duty": 0.45, "count": 3, "spin": 7, "angle": 10, "x": 20, "y": -12,
         "color": "#ffffff", "on": True}
    B = {"kind": "circles", "period": 18, "duty": 0.5, "count": 1, "spin": -5, "angle": 0, "x": -30, "y": 8,
         "color": "#ff8800", "on": True, **b}
    return {"width": 240, "height": 160, "mode": mode, "background": background, "layers": [A, B]}


@pytest.mark.parametrize("mode", blend.MODES)
@pytest.mark.parametrize("background, alpha_a, alpha_b", [
    ("black", "", ""), ("white", "", ""), ("transparent", "", ""),
    ("#3366ff80", "", ""), ("black", "c0", "60"), ("transparent", "", "80"),   # RGBA colours
])
def test_live_output_matches_the_renders(gpu, mode, background, alpha_a, alpha_b):
    st = state(mode, background)
    st["layers"][0]["color"] += alpha_a
    st["layers"][1]["color"] += alpha_b
    got = gpu_frame(gpu, st, 1.5).astype(np.float32)
    want = app_frame(st, 1.5).astype(np.float32)
    if want.shape[2] == 3:
        got = got[..., :3]
    else:                                           # transparent: compare premultiplied colour and alpha
        got[..., :3] *= got[..., 3:] / 255
        want[..., :3] *= want[..., 3:] / 255
    diff = np.abs(got - want) / 255
    assert diff.mean() < 0.02
    assert (diff.max(axis=2) > 0.5).mean() < 0.01      # only the odd anti-aliased edge pixel may disagree


@pytest.mark.parametrize("kind", KINDS)
def test_every_pattern_matches_with_b_hidden(gpu, kind):
    st = state("alpha", "black", on=False)
    st["layers"][0].update(kind=kind, count=12)
    got = gpu_frame(gpu, st, 0.0)[..., :3].astype(np.float32)
    want = app_frame(st, 0.0).astype(np.float32)
    diff = np.abs(got - want) / 255
    # Renders turn a pre-drawn image (bicubic), the GPU draws each line exactly: at an angle,
    # fine grids differ a little along every edge (checkerboard ~0.027), never by a whole pixel.
    assert diff.mean() < 0.03
    assert (diff.max(axis=2) > 0.5).mean() < 0.01


def test_phase_turns_the_layer(gpu):
    # a layer's phase (turns folded in when its spin changed) adds to its angle in both renderers
    st = state("alpha", "black", on=False)
    st["layers"][0]["phase"] = 25.0
    turned = state("alpha", "black", on=False)
    turned["layers"][0]["angle"] += 25.0
    assert np.abs(app_frame(st, 0.7).astype(int) - app_frame(turned, 0.7)).max() == 0
    assert np.abs(gpu_frame(gpu, st, 0.7).astype(int) - gpu_frame(gpu, turned, 0.7)).max() == 0


@pytest.mark.parametrize("kind", KINDS)
def test_every_pattern_zooms_the_same_on_the_gpu(gpu, kind):
    st = state("alpha", "black", on=False)
    st["layers"][0].update(kind=kind, count=12, zoom=1.7)
    got = gpu_frame(gpu, st, 0.0)[..., :3].astype(np.float32)
    want = app_frame(st, 0.0).astype(np.float32)
    diff = np.abs(got - want) / 255
    assert diff.mean() < 0.03
    assert (diff.max(axis=2) > 0.5).mean() < 0.01


@pytest.mark.parametrize("kind", ["spiral", "log_spiral"])
def test_spiral_half_way_through_a_reversal_is_straight_radial_lines(gpu, kind):
    # the live output draws the curl on the running clock: 2.5 s into a 5 s reversal the
    # arms are straight, so 12 arms are the 12 radial lines the renders draw
    st = state("alpha", "black", on=False)
    st["layers"][0].update(kind=kind, count=12, curl="spin", spin=-7, bend=-1.0, bend_t=10.0, bend_to=1.0)
    radial = state("alpha", "black", on=False)            # turned where the easing spiral is
    radial["layers"][0].update(kind="radial", count=12, spin=0, angle=layer_angle(st["layers"][0], 12.5))
    got = gpu_frame(gpu, st, 12.5, live=True)[..., :3].astype(np.float32)
    want = app_frame(radial, 12.5).astype(np.float32)
    diff = np.abs(got - want) / 255
    assert diff.mean() < 0.03
    assert (diff.max(axis=2) > 0.5).mean() < 0.01
