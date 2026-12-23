"""The Watercolour effect (scoobiekw/MagicLumenSynth#875) through the headless Host: a wash that
flattens its picture (Quick, or Painted: the anisotropic Kuwahara filter it shares with Edges'
Paint, shaders/LumenPaint.glsl), then watercolour's effects, each a change of pigment density d
(Bousseau, Kaplan, Thollot and Sillion 2006).

Expected values come from the ticket's rules: a colour C as displayed (sRGB-encoded) at density d is
C (1 - (1 - C)(d - 1)), so d = 1 leaves it and d = 2 squares it; Rim raises d by the wash's
gradient, |left - right| + |up - down|; Wobble moves the wash by no more than it says, in frame
heights; Paper 1 lays the picture on white, 0 keeps its alpha; and with every effect at 0 the
output is the wash, which leaves a flat colour as it was.

A stand-in NDI source (as test_lumensynth_edges_effect.py's) sends 8-bit pictures stretched over
the canvas. They skip without an OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.graph import may_hold  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.prelude import SHADERS_DIRS  # noqa: E402
from test_lumensynth_sources import Receivers  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64                           # landscape, and not 16:9, so a mistake with the aspect shows
WASHES = ("quick", "painted")
# every effect at 0: what is left is the wash (Brush stays: it is the wash's size)
PLAIN = {"rim": 0.0, "granulation": 0.0, "pooling": 0.0, "wobble": 0.0, "grain": 0.0, "dry_brush": 0.0, "paper": 0.0}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def encode(c):
    """Linear light as sRGB's encoded values: a colour as displayed."""
    c = np.clip(np.asarray(c, dtype=np.float64), 0.0, None)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def render(ctx, picture=None, size=(W, H), t=1.0, swatch=None, seed=5, **params):
    """Watercolour's output (linear, premultiplied, top row first) over an 8-bit `picture`
    (sRGB, straight alpha, stretched over the canvas) or a flat `swatch` ({r, g, b, a}, sRGB)."""
    receivers = Receivers()
    source = ({"id": "src", "module": "swatch", "params": swatch} if swatch is not None
              else {"id": "src", "module": "ndi_in", "params": {"fit": "stretch"}})
    with Host(size, ctx=ctx, receivers=receivers, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as host:
        host.load_patch({"format": 4,
                         "instances": [source, {"id": "fx", "module": "watercolour", "seed": seed, "params": params},
                                       {"id": "out1", "module": "video_out"}],
                         "wires": [{"from": ["src", "picture"], "to": ["fx", "picture"]},
                                   {"from": ["fx", "picture"], "to": ["out1", "picture"]}]})
        if picture is not None:
            receivers.opened[-1].pictures.append(picture)
        host.set_time(t)
        host.run_frame()
        assert host.graph.instances["fx"].error is None, host.graph.instances["fx"].error
        assert not host.graph.errors
        return host.read_output("fx").astype(np.float64)


def halves(left, right, size=(W, H)):
    """Two opaque greys (8-bit), meeting half way across."""
    f = np.zeros((size[1], size[0], 4), np.uint8)
    f[:, :size[0] // 2] = (left, left, left, 255)
    f[:, size[0] // 2:] = (right, right, right, 255)
    return f


def square(size, side):
    """An opaque white square `side` px wide in the middle of opaque black; its (x0, x1, y0, y1)."""
    w, h = size
    f = np.zeros((h, w, 4), np.uint8)
    f[..., 3] = 255
    x0, y0 = (w - side) // 2, (h - side) // 2
    f[y0:y0 + side, x0:x0 + side, :3] = 255
    return f, (x0, x0 + side, y0, y0 + side)


def speckled(size, seed):
    """halves() with every pixel's grey moved at random by up to 40 levels: texture over an edge."""
    rng = np.random.default_rng(seed)
    f = halves(70, 190, size)
    f[..., :3] = np.clip(f[..., :3].astype(int) + rng.integers(-40, 41, (size[1], size[0], 1)), 0, 255)
    return f


# -- the module ---------------------------------------------------------------------------------

def test_it_is_an_effect_under_process_with_two_washes_at_half_size():
    m = load_manifest(MODULES_DIR / "watercolour")
    assert m.mix and [p.id for p in m.inputs] == ["picture"] and [p.id for p in m.outputs] == ["picture"]
    assert node_graph.category(m) == "Process"
    wash = m.parameter("wash")
    assert (wash.choices, wash.default) == (WASHES, "quick")
    assert {p.scale for p in m.prepasses} == {2}                    # every pass before its own
    assert [p.target for p in m.prepasses] == ["small", "wash", "structure", "across", "tensor", "wash"]
    assert m.parameter("drift").rate and m.parameter("drift").unit == "loops/min"
    for pid in ("brush", "wobble"):
        assert "frame heights" in m.parameter(pid).tip


def test_the_shader_credits_the_paper():
    for name in ("Watercolour.glsl", "watercolour.frag"):
        text = (MODULES_DIR / "watercolour" / name).read_text(encoding="utf-8")
        assert "Bousseau, Kaplan, Thollot and Sillion" in text and "NPAR 2006" in text, name


def test_the_painted_wash_and_edges_paint_are_one_copy():
    """Both include shaders/LumenPaint.glsl; neither module's folder has a filter of its own."""
    shared = (SHADERS_DIRS[0] / "LumenPaint.glsl").read_text(encoding="utf-8")
    assert "vec4 paint_filter(" in shared
    for module, target in (("edges", "paint"), ("watercolour", "wash")):
        m = load_manifest(MODULES_DIR / module)
        assert any(p.target == target and shared in p.fragment for p in m.prepasses), module
        for path in (MODULES_DIR / module).iterdir():
            if path.suffix in (".frag", ".glsl"):
                assert "vec4 paint_filter(" not in path.read_text(encoding="utf-8"), path.name


# -- the washes -----------------------------------------------------------------------------------

@pytest.mark.parametrize("wash", WASHES)
@pytest.mark.parametrize("size", [(W, H), (64, 96), (97, 61)])       # landscape, portrait, odd
@pytest.mark.parametrize("swatch", [{"r": 0.9, "g": 0.3, "b": 0.5, "a": 1.0}, {"r": 0.2, "g": 0.6, "b": 0.1, "a": 0.5},
                                    {"r": 1.0, "g": 1.0, "b": 1.0, "a": 1.0}, {"r": 0.0, "g": 0.0, "b": 0.0, "a": 1.0}])
def test_a_flat_colour_with_every_effect_at_0_comes_out_unchanged(ctx, wash, size, swatch):
    out = render(ctx, size=size, swatch=swatch, wash=wash, **PLAIN)
    rgb = np.array([swatch["r"], swatch["g"], swatch["b"]])
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    np.testing.assert_allclose(out, np.broadcast_to([*(linear * swatch["a"]), swatch["a"]], out.shape), atol=2e-3)


@pytest.mark.parametrize("wash", WASHES)
def test_each_wash_flattens_texture_and_keeps_the_edge(ctx, wash):
    size = (192, 128)
    textured = speckled(size, seed=3)
    raw = render(ctx, textured, size=size, wash=wash, brush=0.004, **PLAIN)[..., 0]      # a brush too small to wash
    out = render(ctx, textured, size=size, wash=wash, brush=0.05, **PLAIN)[..., 0]
    for area in (np.s_[20:108, 20:76], np.s_[20:108, 116:172]):                           # well inside each half
        assert out[area].std() < raw[area].std() / 2
    row = out[40:88].mean(axis=0)
    assert row[80:92].mean() < 0.12 and row[100:112].mean() > 0.4                         # dark stays left, light right
    assert np.argmax(np.diff(row)) in range(92, 100)                                      # and they meet where they did


def test_painteds_passes_run_only_while_painted_is_chosen(ctx):
    receivers = Receivers()
    with Host((W, H), ctx=ctx, receivers=receivers, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as host:
        host.load_patch({"format": 4, "instances": [{"id": "src", "module": "swatch", "params": {"r": 0.5}},
                                                    {"id": "fx", "module": "watercolour", "params": {"drift": 1.0}},
                                                    {"id": "out1", "module": "video_out"}],
                         "wires": [{"from": ["src", "picture"], "to": ["fx", "picture"]},
                                   {"from": ["fx", "picture"], "to": ["out1", "picture"]}]})
        inst = host.graph.instances["fx"]

        def passes_run():
            before = host.graph.pre_runs.get("fx", 0)
            host.set_time(host.time + 0.1)                  # Drift moves, so it draws every frame
            host.run_frame()
            assert inst.error is None, inst.error
            return host.graph.pre_runs.get("fx", 0) - before

        passes_run()
        assert passes_run() == 2 and set(inst.targets) == {"small", "wash"}                  # no memory for Painted's
        assert host.apply_control_message("/lumensynth/fx/wash", ["painted"])
        assert passes_run() == 5 and set(inst.targets) == {"small", "wash", "structure", "across", "tensor"}
        assert host.apply_control_message("/lumensynth/fx/wash", ["quick"])
        assert passes_run() == 2


# -- the effects --------------------------------------------------------------------------------

@pytest.mark.parametrize("wash", WASHES)
def test_rim_darkens_only_near_a_step_and_squares_the_colour_at_density_2(ctx, wash):
    # greys 0.8 and 0.4 as displayed meet between columns 47 and 48: the wash's gradient across
    # them is 0.4, so Rim 2.5 raises the density there by 1, to 2. The rim's reads are 2 px either
    # side (one texel of the half-size wash, which is itself soft over a texel or two), so 6 px or
    # more from the step nothing changes.
    step = halves(204, 102)
    settings = {**PLAIN, "wash": wash, "brush": 0.004}
    washed = render(ctx, step, **settings)
    rimmed = render(ctx, step, **{**settings, "rim": 2.5})
    np.testing.assert_allclose(rimmed[..., 3], 1.0, atol=1e-3)
    for far in (np.s_[:, :42], np.s_[:, 54:]):
        np.testing.assert_allclose(rimmed[far], washed[far], atol=1e-3)
    for column in (47, 48):
        np.testing.assert_allclose(encode(rimmed[:, column, :3]), encode(washed[:, column, :3]) ** 2, atol=0.01)
        assert (rimmed[:, column, :3] < washed[:, column, :3] - 0.05).all()


@pytest.mark.parametrize("size", [(384, 256), (200, 300)])
@pytest.mark.parametrize("wobble", [0.01, 0.02])
def test_wobble_moves_an_edge_by_no_more_than_it_says(ctx, size, wobble):
    picture, (x0, x1, y0, y1) = square(size, 100)
    settings = {**PLAIN, "brush": 0.004}
    still = render(ctx, picture, size=size, **settings)[..., 0]
    moved = render(ctx, picture, size=size, **{**settings, "wobble": wobble})[..., 0]
    reach = wobble * size[1] + 2.5                          # frame heights to px, and the half-size wash's own soft edge
    y, x = np.mgrid[:size[1], :size[0]] + 0.5
    inside = (x > x0 + reach) & (x < x1 - reach) & (y > y0 + reach) & (y < y1 - reach)
    outside = (x < x0 - reach) | (x > x1 + reach) | (y < y0 - reach) | (y > y1 + reach)
    np.testing.assert_allclose(moved[inside], 1.0, atol=1e-3)
    np.testing.assert_allclose(moved[outside], 0.0, atol=1e-3)
    assert np.abs(moved - still).max() > 0.3                # and it does move


def test_wobble_0_leaves_the_edge_where_it_was(ctx):
    picture, (x0, x1, y0, y1) = square((W, H), 32)
    out = render(ctx, picture, **{**PLAIN, "brush": 0.004})[..., 0]
    assert np.ptp(out[y0 + 4:y1 - 4], axis=0).max() < 1e-3          # every row through the square the same
    assert out[H // 2, x0 - 4] < 0.01 and out[H // 2, x0 + 3] > 0.99      # the half-size wash's own soft edge between


def test_paper_at_1_over_a_transparent_picture_is_paper_white(ctx):
    out = render(ctx, swatch={"r": 0.3, "g": 0.6, "b": 0.9, "a": 0.0}, dry_brush=0.5, paper=1.0)
    np.testing.assert_allclose(out, 1.0, atol=1e-3)


def test_paper_at_0_keeps_the_pictures_alpha(ctx):
    out = render(ctx, swatch={"r": 0.3, "g": 0.6, "b": 0.9, "a": 0.5}, paper=0.0)        # the other effects as they come
    np.testing.assert_allclose(out[..., 3], 0.5, atol=1e-3)
    half = render(ctx, swatch={"r": 0.3, "g": 0.6, "b": 0.9, "a": 0.5}, **{**PLAIN, "paper": 1.0})
    np.testing.assert_allclose(half[..., 3], 1.0, atol=1e-3)                              # laid on paper: opaque
    colour = np.array([0.3, 0.6, 0.9])
    linear = np.where(colour <= 0.04045, colour / 12.92, ((colour + 0.055) / 1.055) ** 2.4)
    np.testing.assert_allclose(half[..., :3], np.broadcast_to(0.5 * linear + 0.5, half[..., :3].shape), atol=2e-3)


def test_dry_brush_leaves_the_paper_bare_in_places(ctx):
    size = (192, 128)
    colour = {"r": 0.2, "g": 0.3, "b": 0.8, "a": 1.0}
    bare = {}
    for amount in (0.0, 0.5, 1.0):
        on_paper = render(ctx, size=size, swatch=colour, **{**PLAIN, "dry_brush": amount, "paper": 1.0})
        bare[amount] = float((on_paper[..., 0] > 0.9).mean())           # white where the brush skipped
        through = render(ctx, size=size, swatch=colour, **{**PLAIN, "dry_brush": amount})
        np.testing.assert_allclose((through[..., 3] < 0.1).mean(), bare[amount], atol=0.03)    # Paper 0: holes
    assert bare[0.0] == 0.0 and 0.02 < bare[0.5] < bare[1.0] and 0.3 < bare[1.0] < 0.7


@pytest.mark.parametrize("layer", ["granulation", "pooling", "grain"])
def test_each_pigment_layer_thickens_and_thins_the_colour_about_what_it_was(ctx, layer):
    size = (192, 128)
    colour = {"r": 0.5, "g": 0.5, "b": 0.5, "a": 1.0}
    plain = encode(render(ctx, size=size, swatch=colour, **PLAIN)[..., 0])
    out = encode(render(ctx, size=size, swatch=colour, **{**PLAIN, layer: 1.5})[..., 0])
    np.testing.assert_allclose(plain, 0.5, atol=2e-3)
    # density 1 +- 0.75 at most: grey 0.5 as displayed goes no further than 0.5 (1 +- 0.5 x 0.75)
    assert out.min() >= 0.5 * (1 - 0.5 * 0.75) - 2e-3 and out.max() <= 0.5 * (1 + 0.5 * 0.75) + 2e-3
    assert out.min() < 0.45 and out.max() > 0.55 and abs(out.mean() - 0.5) < 0.03
    np.testing.assert_allclose(render(ctx, size=size, swatch={**colour, "r": 1.0, "g": 1.0, "b": 1.0},
                                      **{**PLAIN, layer: 1.5}), 1.0, atol=2e-3)      # white has no pigment


def test_pooling_drifts_and_loops_once_every_one_over_drift_minutes(ctx):
    colour = {"r": 0.5, "g": 0.4, "b": 0.7, "a": 1.0}
    moving = {**PLAIN, "pooling": 2.0, "drift": 2.0}                    # a loop every 30 s

    def at(t, **more):
        return render(ctx, swatch=colour, t=t, **{**moving, **more})

    start = at(0.0)
    assert np.abs(at(15.0) - start).max() > 0.02
    np.testing.assert_allclose(at(30.0), start, atol=2e-3)
    np.testing.assert_allclose(at(15.0, drift=0.0), at(0.0, drift=0.0), atol=1e-6)       # at 0 it stands still


def test_the_paper_is_the_instances_own_and_stays_put(ctx):
    colour = {"r": 0.5, "g": 0.4, "b": 0.7, "a": 1.0}
    settings = {**PLAIN, "grain": 2.0}
    one = render(ctx, swatch=colour, seed=1, **settings)
    np.testing.assert_allclose(render(ctx, swatch=colour, seed=1, t=9.0, **settings), one, atol=1e-6)
    assert np.abs(render(ctx, swatch=colour, seed=2, **settings) - one).max() > 0.05


# -- sizes ----------------------------------------------------------------------------------------

def test_half_size_draws_the_same_picture_more_softly(ctx):
    size = (384, 256)
    picture, _ = square(size, 120)
    settings = {"granulation": 0.0, "grain": 0.0}           # the fine layers are finer than half size holds
    full = render(ctx, picture, size=size, **settings)
    half = render(ctx, picture, size=size, half_size=True, **settings)
    assert np.abs(full - half).mean() < 0.02


def test_the_effects_are_sized_by_the_frames_height(ctx):
    # the same picture on a canvas twice the size: shrunk back, it is the same watercolour
    settings = {"granulation": 0.0, "grain": 0.0}
    small = render(ctx, square((192, 128), 60)[0], size=(192, 128), **settings)
    large = render(ctx, square((384, 256), 120)[0], size=(384, 256), **settings)
    shrunk = large.reshape(128, 2, 192, 2, 4).mean(axis=(1, 3))
    assert np.abs(shrunk - small).mean() < 0.02


# -- as a module --------------------------------------------------------------------------------

def test_unplugged_it_is_transparent_black(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as host:
        host.load_patch({"format": 4, "instances": [{"id": "fx", "module": "watercolour", "params": {"wash": "painted"}}]})
        host.run_frame()
        assert host.graph.instances["fx"].error is None
        assert np.allclose(host.read_output("fx"), 0.0)


def test_it_holds_while_nothing_moves_and_draws_while_the_pooling_drifts(ctx):
    assert may_hold(load_manifest(MODULES_DIR / "watercolour"))
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as host:
        host.load_patch({"format": 4, "instances": [{"id": "src", "module": "swatch", "params": {"r": 0.5}},
                                                    {"id": "fx", "module": "watercolour", "params": {"drift": 0.0}},
                                                    {"id": "out1", "module": "video_out"}],
                         "wires": [{"from": ["src", "picture"], "to": ["fx", "picture"]},
                                   {"from": ["fx", "picture"], "to": ["out1", "picture"]}]})
        for n in range(1, 4):
            host.set_time(n / 10)
            host.run_frame()
        assert "fx" in host.graph.held
        assert host.apply_control_message("/lumensynth/fx/drift/now", [1.0])
        for n in range(4, 7):
            host.set_time(n / 10)
            host.run_frame()
        assert "fx" not in host.graph.held


def test_its_parameters_survive_a_save_and_osc(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as host:
        host.load_patch({"format": 4, "instances": [{"id": "fx", "module": "watercolour"}]})
        assert host.apply_control_message("/lumensynth/fx/wash", ["painted"])
        assert host.apply_control_message("/lumensynth/fx/rim/now", [3.0])
        assert host.apply_control_message("/lumensynth/fx/brush/norm/now", [1.0])
        saved = host.patch()
        host.load_patch(saved)
        v = host.graph.instances["fx"].values.now()
        assert (v["wash"], v["rim"]) == ("painted", 3.0) and v["brush"] == pytest.approx(0.06)
