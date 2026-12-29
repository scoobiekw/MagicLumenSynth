"""The Shape mask Effect, through the headless Host: a second picture (Fill) shows inside a shape, a
logo or a still with transparent parts: in its light parts, its dark parts or all of it, never outside
it. The shape is a file of flat patches of known colour and alpha, one pixel wide each, so expected
values are worked by hand from the manifest's tips: a part is light by its own sRGB brightness against
Threshold and Softness, whatever its alpha; Shading is that part's own linear brightness."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from PIL import Image  # noqa: E402

from lumensynth import Host  # noqa: E402

FILL = "#2080e0"
# the shape's pixels, left to right: outside, dark, gray, white, a soft edge of the white, orange
SHAPE = [(255, 255, 255, 0), (32, 32, 32, 255), (158, 158, 158, 255), (228, 228, 228, 255), (228, 228, 228, 128),
         (224, 128, 32, 255)]
OUTSIDE, DARK, GRAY, WHITE, EDGE, ORANGE = range(6)
W, H = len(SHAPE), 2


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def linear(byte):
    c = np.asarray(byte, dtype=float) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


F = linear([0x20, 0x80, 0xe0])


def bright(n):
    """The linear brightness (Rec.709) of the shape's pixel n."""
    return float(linear(SHAPE[n][:3]) @ [0.2126, 0.7152, 0.0722])


def own(n):
    """The shape's pixel n as its wire carries it: linear, premultiplied."""
    a = SHAPE[n][3] / 255
    return [*(linear(SHAPE[n][:3]) * a), a]


def masked(ctx, tmp_path, wired=("shape", "fill"), opacity=1.0, extra=(), read="mask", **params):
    """One row of the Shape mask's picture, (W, 4)."""
    path = tmp_path / "shape.png"
    Image.fromarray(np.tile(np.array(SHAPE, dtype=np.uint8), (H, 1, 1)), "RGBA").save(path)
    wires = [{"from": ["shape", "picture"], "to": ["mask", "picture"]}, {"from": ["fill", "picture"], "to": ["mask", "fill"]}]
    patch = {"format": 5,
             "instances": [{"id": "shape", "module": "media", "params": {"file": str(path)}},
                           {"id": "fill", "module": "solid", "params": {"color": FILL, "opacity": opacity}},
                           {"id": "mask", "module": "shape_mask", "params": params}, *(i for i, _ in extra)],
             "wires": [w for w in wires if w["from"][0] in wired] + [w for _, ws in extra for w in ws]}
    with Host((W, H), ctx=ctx) as host:
        host.load_patch(patch)
        end = time.monotonic() + 20
        while True:
            host.run_frame()
            if host.read_output("shape")[..., 3].max() > 0:
                break
            assert time.monotonic() < end, "the shape's file never came"
            time.sleep(0.01)
        host.run_frame()
        out = host.read_output(read).astype(np.float64)
    np.testing.assert_allclose(out[0], out[1], atol=1e-6)
    return out[0]


def test_a_new_one_fills_the_light_parts_shaded_and_keeps_the_dark_and_the_outside(ctx, tmp_path):
    out = masked(ctx, tmp_path)
    np.testing.assert_allclose(out[OUTSIDE], [0, 0, 0, 0], atol=1e-4)
    np.testing.assert_allclose(out[DARK], own(DARK), atol=2e-3)
    np.testing.assert_allclose(out[GRAY], [*(F * bright(GRAY)), 1], atol=3e-3)
    np.testing.assert_allclose(out[WHITE], [*(F * bright(WHITE)), 1], atol=3e-3)


def test_shading_0_fills_gray_and_white_alike_and_between_it_is_partly_there(ctx, tmp_path):
    flat, half = masked(ctx, tmp_path, shading=0), masked(ctx, tmp_path, shading=0.5)
    for n in (GRAY, WHITE):
        np.testing.assert_allclose(flat[n], [*F, 1], atol=3e-3)
        np.testing.assert_allclose(half[n], [*(F * (1 + bright(n)) / 2), 1], atol=3e-3)


def test_shading_dims_the_fill_and_never_tints_it(ctx, tmp_path):
    np.testing.assert_allclose(masked(ctx, tmp_path)[ORANGE], [*(F * bright(ORANGE)), 1], atol=3e-3)


def test_a_soft_edge_is_the_fill_at_the_edges_alpha_with_no_rim(ctx, tmp_path):
    a = 128 / 255
    for rest in ("keep", "clear"):
        np.testing.assert_allclose(masked(ctx, tmp_path, shading=0, rest=rest)[EDGE], [*(F * a), a], atol=3e-3)


def test_the_whole_shape_fills_flat_whatever_its_colors(ctx, tmp_path):
    """A black shape too: Shading, at 1 here, is the light parts' alone."""
    out = masked(ctx, tmp_path, fills="whole_shape", shading=1)
    np.testing.assert_allclose(out[OUTSIDE], [0, 0, 0, 0], atol=1e-4)
    for n in (DARK, GRAY, WHITE, ORANGE):
        np.testing.assert_allclose(out[n], [*F, 1], atol=3e-3)


def test_the_dark_parts_fill_flat_and_the_light_stay(ctx, tmp_path):
    out = masked(ctx, tmp_path, fills="dark_parts")
    np.testing.assert_allclose(out[DARK], [*F, 1], atol=3e-3)
    for n in (OUTSIDE, GRAY, WHITE, EDGE, ORANGE):
        np.testing.assert_allclose(out[n], own(n), atol=3e-3)


def test_rest_clear_leaves_the_filled_parts_alone(ctx, tmp_path):
    light, dark = masked(ctx, tmp_path, rest="clear", shading=0), masked(ctx, tmp_path, rest="clear", fills="dark_parts")
    np.testing.assert_allclose(light[DARK], [0, 0, 0, 0], atol=1e-4)
    np.testing.assert_allclose(light[WHITE], [*F, 1], atol=3e-3)
    np.testing.assert_allclose(dark[DARK], [*F, 1], atol=3e-3)
    np.testing.assert_allclose(dark[WHITE], [0, 0, 0, 0], atol=1e-4)


def test_threshold_and_softness_say_what_is_light(ctx, tmp_path):
    """The dark's brightness is 32 / 255 = 0.125: at threshold 0.1 and softness 0.1 a quarter is filled."""
    part = (32 / 255 - 0.1) / 0.1
    out = masked(ctx, tmp_path, threshold=0.1, softness=0.1, shading=0, rest="clear")
    np.testing.assert_allclose(out[DARK], [*(F * part), part], atol=3e-3)
    for at, filled in ((0.12, 1), (0.13, 0)):
        out = masked(ctx, tmp_path, threshold=at, softness=0, shading=0, rest="clear")
        np.testing.assert_allclose(out[DARK], np.array([*F, 1]) * filled, atol=3e-3)


def test_a_see_through_fill_shows_the_shape_beneath_or_nothing(ctx, tmp_path):
    keep = masked(ctx, tmp_path, opacity=0.25, shading=0)
    clear = masked(ctx, tmp_path, opacity=0.25, shading=0, rest="clear")
    np.testing.assert_allclose(keep[WHITE], [*(F * 0.25 + linear(228) * 0.75), 1], atol=3e-3)
    np.testing.assert_allclose(clear[WHITE], [*(F * 0.25), 0.25], atol=3e-3)


def test_with_no_fill_wired_the_shape_shows_as_it_is_and_with_no_shape_nothing(ctx, tmp_path):
    out = masked(ctx, tmp_path, wired=("shape",))
    for n in range(W):
        np.testing.assert_allclose(out[n], own(n), atol=2e-3)
    np.testing.assert_allclose(masked(ctx, tmp_path, wired=("fill",)), 0, atol=1e-6)


def test_mix_0_is_the_shape(ctx, tmp_path):
    out = masked(ctx, tmp_path, mix=0.0)
    for n in range(W):
        np.testing.assert_allclose(out[n], own(n), atol=2e-3)


def test_on_gray_it_is_the_luma_key_and_two_compositors_it_replaces(ctx, tmp_path):
    """The patch it was made from: the fill masked by a Luma key of the shape, then multiplied onto the shape."""
    boxes = [({"id": "key", "module": "luma_key", "params": {"threshold": 0.2, "softness": 0.1}},
              [{"from": ["shape", "picture"], "to": ["key", "picture"]}]),
             ({"id": "lit", "module": "compositor", "params": {"mode2": "mask"}},
              [{"from": ["fill", "picture"], "to": ["lit", "layer1"]}, {"from": ["key", "picture"], "to": ["lit", "layer2"]}]),
             ({"id": "logo", "module": "compositor", "params": {"mode2": "multiply"}},
              [{"from": ["shape", "picture"], "to": ["logo", "layer1"]}, {"from": ["lit", "picture"], "to": ["logo", "layer2"]}])]
    was, now = masked(ctx, tmp_path, extra=boxes, read="logo"), masked(ctx, tmp_path, extra=boxes)
    for n in (OUTSIDE, DARK, GRAY, WHITE):
        np.testing.assert_allclose(now[n], was[n], atol=3e-3)
