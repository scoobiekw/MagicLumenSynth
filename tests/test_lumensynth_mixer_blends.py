"""The separable blend modes (#811): multiply, screen, subtract, divide, overlay, lighten and darken,
LumenSynth's own, at the end of the list of modes the Mixer and the Compositor share (blends.SHARED:
Magic Moire Studio's six, the mask modes, the 50 modes, then these; lumensynth/blends.py,
shaders/LumenBlend.glsl).

Each blend is the W3C compositing model's, as blendLayers() does add and difference: the blend
function B(A, B) of the straight colours mixed in where the sides overlap, composited source-over.
Expected values are worked by hand from each mode's formula (A the backdrop, B on top):

  multiply   A x B                  screen    A + B - A x B
  subtract   max(0, A - B)          divide    min(1, A / B); where B is 0, 1 if A > 0 else 0
  overlay    2AB where A <= 0.5, else 1 - 2(1 - A)(1 - B)
  lighten    max(A, B)              darken    min(A, B)"""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import blend  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import blends  # noqa: E402
from lumensynth import masks  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
CURVES = ["full_middle", "linear", "s_curve", "equal_power", "ease_center"]
# Opaque greys (A, B) and each mode's result, by hand: one pair darker below, one lighter.
DARK_BELOW = (0.3, 0.6, {"multiply": 0.18, "screen": 0.72, "subtract": 0.0, "divide": 0.5,
                         "overlay": 0.36, "lighten": 0.6, "darken": 0.3})
LIGHT_BELOW = (0.6, 0.4, {"multiply": 0.24, "screen": 0.76, "subtract": 0.2, "divide": 1.0,
                          "overlay": 0.52, "lighten": 0.6, "darken": 0.4})


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        yield h


def patch(mode, crossfade=0.5, a=(0.6, 1.0), b=(0.4, 1.0), wired=("a", "b"), **mixer):
    """Flat greys into the Mixer: a and b are (level, coverage)."""
    m = {"id": "mixer", "module": "mixer", "params": {"mode": mode, "crossfade": crossfade, **mixer}}
    return {"format": 1,
            "instances": [{"id": "flat_a", "module": "flat", "params": {"level": a[0], "coverage": a[1]}},
                          {"id": "flat_b", "module": "flat", "params": {"level": b[0], "coverage": b[1]}}, m],
            "wires": [{"from": [f"flat_{side}", "picture"], "to": ["mixer", side]} for side in wired]}


def mixed(host):
    """The Mixer's picture at one pixel: straight grey and alpha."""
    host.run_frame()
    r, g, b, a = host.read_output("mixer")[0, 0].tolist()
    assert np.isfinite([r, g, b, a]).all()
    return (r / a if a > 0 else 0.0), a


# --- the reference, blends.py ---------------------------------------------------------------------

@pytest.mark.parametrize("pair", [DARK_BELOW, LIGHT_BELOW], ids=["dark_below", "light_below"])
def test_each_blend_function_gives_its_formulas_value(pair):
    a, b, want = pair
    for mode in blends.MODES:
        assert blends.blend(np.array([a]), np.array([b]), mode)[0] == pytest.approx(want[mode]), mode


def test_multiply_of_half_and_half_is_a_quarter():
    assert blends.blend(np.array([0.5]), np.array([0.5]), "multiply")[0] == pytest.approx(0.25)


def test_divide_by_zero_is_white_where_a_has_light_and_black_where_it_has_none():
    got = blends.blend(np.array([0.5, 0.0, 1e-6]), np.array([0.0, 0.0, 0.0]), "divide")
    assert np.isfinite(got).all()
    assert got.tolist() == [1.0, 0.0, 1.0]


def test_subtract_clamps_at_0_and_divide_at_1():
    assert blends.blend(np.array([0.2]), np.array([0.7]), "subtract")[0] == 0.0
    assert blends.blend(np.array([0.9]), np.array([0.3]), "divide")[0] == 1.0


def test_composite_keeps_a_where_b_is_transparent_and_b_where_a_is():
    a, b = np.array([0.36, 0.36, 0.36, 0.6]), np.array([0.2, 0.2, 0.2, 0.5])   # premultiplied
    clear = np.zeros(4)
    for mode in blends.MODES:
        np.testing.assert_allclose(blends.composite_np(a, clear, mode), a, err_msg=mode)
        np.testing.assert_allclose(blends.composite_np(clear, b, mode), b, err_msg=mode)


def test_composite_alpha_is_b_over_a_and_the_blend_only_where_they_overlap():
    # multiply, A 0.6 grey at 50 %, B 0.4 at 50 %: alpha 0.5 + 0.5 x 0.5 = 0.75; colour
    # 0.5 x (0.5 x 0.4 + 0.5 x 0.24) + 0.5 x 0.5 x 0.6 = 0.31 premultiplied
    got = blends.composite_np(np.array([0.3, 0.3, 0.3, 0.5]), np.array([0.2, 0.2, 0.2, 0.5]), "multiply")
    np.testing.assert_allclose(got, [0.31, 0.31, 0.31, 0.75])


def test_light_past_1_counts_as_1_so_screen_never_darkens():
    assert blends.blend(np.array([3.0]), np.array([3.0]), "screen")[0] == 1.0


def test_an_unknown_mode_is_refused():
    with pytest.raises(ValueError):
        blends.blend(np.array([0.5]), np.array([0.5]), "burn")


# --- the Mixer ------------------------------------------------------------------------------------

def test_the_mixer_and_the_compositor_share_one_list_of_modes_with_the_blends_at_its_end(host):
    assert blends.SHARED == blend.MODES + masks.MODES + blends.FIFTY + blends.MODES + [masks.REVEAL]
    host.load_patch(patch("alpha"))
    assert list(host.resolve("/lumensynth/mixer/mode")[1].choices) == blends.SHARED
    host.load_patch({"format": 1, "instances": [{"id": "comp", "module": "compositor"}], "wires": []})
    assert list(host.resolve("/lumensynth/comp/mode1")[1].choices) == blends.SHARED
    assert blends.FIRST == len(blend.MODES) + len(masks.MODES) + len(blends.FIFTY)


@pytest.mark.parametrize("pair", [DARK_BELOW, LIGHT_BELOW], ids=["dark_below", "light_below"])
@pytest.mark.parametrize("mode", blends.MODES)
def test_the_middle_of_the_crossfade_is_the_full_blend_of_two_opaque_greys(host, mode, pair):
    a, b, want = pair
    host.load_patch(patch(mode, 0.5, a=(a, 1.0), b=(b, 1.0)))
    grey, alpha = mixed(host)
    assert alpha == pytest.approx(1.0, abs=1e-5)
    assert grey == pytest.approx(want[mode], abs=1e-4)


@pytest.mark.parametrize("mode", blends.MODES)
def test_crossfade_0_is_a_alone_and_1_is_b_alone(host, mode):
    for fade, want in ((0.0, (0.6, 0.75)), (1.0, (0.4, 0.5))):
        host.load_patch(patch(mode, fade, a=(0.6, 0.75), b=(0.4, 0.5)))
        assert mixed(host) == pytest.approx(want, abs=1e-4), fade


@pytest.mark.parametrize("curve", CURVES)
@pytest.mark.parametrize("mode", ["multiply", "divide"])
def test_every_curve_reaches_the_full_blend_in_the_middle(host, mode, curve):
    """As Add and the Differences: Linear and Equal power run the blends as Full middle."""
    host.load_patch(patch(mode, 0.5, curve=curve))
    assert mixed(host)[0] == pytest.approx(LIGHT_BELOW[2][mode], abs=1e-4)


def test_part_way_the_blend_is_b_at_its_level_over_a(host):
    # multiply at 0.75 on Full middle: A's level 0.5, B's 1. A 0.6 at 50 %, B 0.4 opaque: alpha 1,
    # colour 0.5 x 0.24 + 0.5 x 0.4 = 0.32 (B over A, blended where A is)
    # (the crossfade 0.725, by the Mixer's landing zones: 0.05 of it at each end)
    host.load_patch(patch("multiply", 0.725))
    assert mixed(host) == pytest.approx((0.32, 1.0), abs=1e-4)


def test_alpha_is_b_over_a_and_the_blend_only_where_they_overlap(host):
    # multiply, A 0.6 at 50 %, B 0.4 at 50 %, both full in the middle: alpha 0.75, colour 0.31 / 0.75
    host.load_patch(patch("multiply", 0.5, a=(0.6, 0.5), b=(0.4, 0.5)))
    assert mixed(host) == pytest.approx((0.31 / 0.75, 0.75), abs=1e-4)


@pytest.mark.parametrize("mode", blends.MODES)
def test_an_unplugged_side_is_transparent_so_the_other_shows_as_it_is(host, mode):
    for wired, want in ((("a",), (0.6, 0.75)), (("b",), (0.4, 0.5))):
        host.load_patch(patch(mode, 0.5, a=(0.6, 0.75), b=(0.4, 0.5), wired=wired))
        assert mixed(host) == pytest.approx(want, abs=1e-4), wired


def test_divide_by_black_is_white_where_a_has_light_and_never_nan(host):
    host.load_patch(patch("divide", 0.5, a=(0.5, 1.0), b=(0.0, 1.0)))
    assert mixed(host) == pytest.approx((1.0, 1.0), abs=1e-4)
    host.load_patch(patch("divide", 0.5, a=(0.0, 1.0), b=(0.0, 1.0)))
    assert mixed(host) == pytest.approx((0.0, 1.0), abs=1e-4)


# --- the Mixer's 50 modes ---------------------------------------------------------------------------

@pytest.mark.parametrize("fifty, mode", list(zip(blends.FIFTY, ["add", "difference", "difference_inverted"])))
@pytest.mark.parametrize("curve", ["full_middle", "s_curve", "ease_center"])
def test_a_50_mode_is_its_plain_mode_where_the_curve_already_peaks_in_the_middle(host, fifty, mode, curve):
    for fade in (0.0, 0.25, 0.5, 0.75, 1.0):
        pictures = []
        for m in (fifty, mode):
            host.load_patch(patch(m, fade, a=(0.6, 0.75), b=(0.4, 0.5), curve=curve))
            host.run_frame()
            pictures.append(host.read_output("mixer"))
        np.testing.assert_array_equal(pictures[0], pictures[1], err_msg=str(fade))


def test_add_50_on_linear_is_half_of_each_in_the_middle(host):
    # Linear's levels at 0.5: 0.5 and 0.5. A 0.6 and B 0.4, opaque, at 50 % each: alpha 0.75;
    # colour 0.5 x (0.5 x 0.4 + 0.5 x min(1, 1.0)) + 0.5 x 0.5 x 0.6 = 0.5 premultiplied
    host.load_patch(patch("add_50", 0.5, curve="linear"))
    assert mixed(host) == pytest.approx((0.5 / 0.75, 0.75), abs=1e-4)
    host.load_patch(patch("add", 0.5, curve="linear"))
    assert mixed(host) == pytest.approx((1.0, 1.0), abs=1e-4)          # plain Add: the full blend


# --- the Compositor -------------------------------------------------------------------------------

def stack(mode, opacity, below=(0.6, 1.0), top=(0.4, 1.0)):
    """Two flat greys in a Compositor: `top` (level, coverage) on layer 2 in `mode` at `opacity`."""
    return {"format": 1,
            "instances": [{"id": "flat_a", "module": "flat", "params": {"level": below[0], "coverage": below[1]}},
                          {"id": "flat_b", "module": "flat", "params": {"level": top[0], "coverage": top[1]}},
                          {"id": "comp", "module": "compositor", "params": {"mode2": mode, "opacity2": opacity}}],
            "wires": [{"from": ["flat_a", "picture"], "to": ["comp", "layer1"]},
                      {"from": ["flat_b", "picture"], "to": ["comp", "layer2"]}]}


def composited(host):
    host.run_frame()
    r, g, b, a = host.read_output("comp")[0, 0].tolist()
    assert np.isfinite([r, g, b, a]).all()
    return (r / a if a > 0 else 0.0), a


@pytest.mark.parametrize("pair", [DARK_BELOW, LIGHT_BELOW], ids=["dark_below", "light_below"])
@pytest.mark.parametrize("mode", blends.MODES)
def test_a_compositor_layer_at_opacity_1_is_the_full_blend_with_what_is_beneath(host, mode, pair):
    a, b, want = pair
    host.load_patch(stack(mode, 1.0, below=(a, 1.0), top=(b, 1.0)))
    assert composited(host) == pytest.approx((want[mode], 1.0), abs=1e-4)


@pytest.mark.parametrize("mode", blends.MODES)
def test_a_compositor_layer_at_opacity_0_leaves_what_is_beneath(host, mode):
    host.load_patch(stack(mode, 0.0, below=(0.6, 0.75)))
    assert composited(host) == pytest.approx((0.6, 0.75), abs=1e-4)


def test_a_compositor_layers_opacity_scales_its_coverage(host):
    # multiply at opacity 0.5 over opaque 0.6: 0.5 x 0.24 + 0.5 x 0.6 = 0.42, alpha 1
    host.load_patch(stack("multiply", 0.5))
    assert composited(host) == pytest.approx((0.42, 1.0), abs=1e-4)


@pytest.mark.parametrize("mode, want", [("screen", 1.0), ("overlay", 1.0), ("multiply", 1.0)])
def test_the_mixer_blends_light_past_1_as_1(host, mode, want):
    host.load_patch(patch(mode, 0.5, a=(3.0, 1.0), b=(3.0, 1.0)))
    assert mixed(host) == pytest.approx((want, 1.0), abs=1e-4)
