"""Drop shadow (scoobiekw/MagicLumenSynth#572), through the headless Host: a shadow cast from the
picture's alpha, in a colour at an opacity, fallen a distance towards an angle, grown by Spread and
softened by Blur, with the picture over it, or alone. The shape is the Swatch test module split:
its left half opaque (a 2x2 white marker in its top-left corner), its right half transparent, so
a shadow falling right shows in the right half, past the edge at x = W / 2. Angles turn clockwise,
+y down (CODING_STANDARDS.md); lengths are frame heights. At Mix 0 it isn't drawn (#541)."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 256, 192                         # tall enough that Blur 9 px is in its range (0.05 x H)
EDGE = W // 2                           # the shape's right edge: x < EDGE is opaque
GREY = 0.5                              # the shape's colour, sRGB
ROW = H // 2                            # a row clear of the top and bottom edges and the marker


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, **params):
    h = Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    h.load_patch({"format": 3,
                  "instances": [{"id": "shape", "module": "swatch",
                                 "params": {"r": GREY, "g": GREY, "b": GREY, "split": True}},
                                {"id": "fx", "module": "drop_shadow",
                                 "params": {"color": "#ff0000", "opacity": 1.0, "blur": 0.0, "spread": 0.0,
                                            "distance": 0.0, "angle": 0.0, **params}},
                                {"id": "out1", "module": "video_out"}],
                  "wires": [{"from": ["shape", "picture"], "to": ["fx", "picture"]},
                            {"from": ["fx", "picture"], "to": ["out1", "picture"]}]})
    return h


def frame(host, **params):
    """fx's output with `params` sent to it by OSC (glides done), top row first."""
    for k, v in params.items():
        assert host.apply_control_message(f"/lumensynth/fx/{k}", [v])
    host.set_time(host.time + 10)
    host.run_frame()
    return host.read_output("fx").astype(np.float64)


def px(n):
    """n px as frame heights."""
    return n / H


def test_with_no_distance_and_no_softness_the_picture_hides_its_shadow(ctx):
    with make_host(ctx) as h:
        h.run_frame()
        src = h.read_output("shape").astype(np.float64)
        np.testing.assert_allclose(frame(h), src, atol=1e-3)


def test_the_shadow_falls_its_distance_towards_its_angle_under_the_picture(ctx):
    """Distance 8 px, angle 0: a red band 8 px wide right of the edge, at the opacity; the picture
    itself is untouched (drawn over its shadow)."""
    with make_host(ctx) as h:
        h.run_frame()
        src = h.read_output("shape").astype(np.float64)
        out = frame(h, distance=px(8), opacity=0.5)
        np.testing.assert_allclose(out[:, :EDGE], src[:, :EDGE], atol=1e-3)
        band = out[4:-4, EDGE:EDGE + 8]
        np.testing.assert_allclose(band, np.broadcast_to([0.5, 0, 0, 0.5], band.shape), atol=2e-3)
        np.testing.assert_allclose(out[:, EDGE + 9:], 0.0, atol=1e-3)


def test_a_distance_between_pixels_moves_it_between_pixels(ctx):
    """8.5 px, with and without a blur: the edge pixel half covered, so a turning angle glides."""
    with make_host(ctx, shadow_only=True) as h:
        a = frame(h, distance=px(8.5))[ROW, :, 3]
        assert a[EDGE + 7] > 0.999 and abs(a[EDGE + 8] - 0.5) < 0.01 and a[EDGE + 9] < 1e-3
        a = frame(h, blur=px(6))[ROW, :, 3]
        assert abs(a[EDGE + 8] - 0.5) < 0.01                          # half way, at the edge


def test_angles_turn_clockwise_so_90_falls_down(ctx):
    """Shadow only, so the shadow shows under the picture too: at 90° it is the shape moved 6 px
    down, so the top 6 rows (whose shadow would come from above the frame) are clear; at -90°, the
    bottom 6; at 180°, the shadow moves left and leaves the edge's last 6 columns clear."""
    with make_host(ctx, shadow_only=True) as h:
        a = frame(h, distance=px(6), angle=90.0)[..., 3]
        assert a[:6, 10:EDGE - 2].max() < 1e-3 and a[6:, 10:EDGE - 2].min() > 0.999
        a = frame(h, angle=-90.0)[..., 3]
        assert a[-6:, 10:EDGE - 2].max() < 1e-3 and a[:-6, 10:EDGE - 2].min() > 0.999
        a = frame(h, angle=180.0)[..., 3]
        assert a[ROW, EDGE - 6:EDGE].max() < 1e-3 and a[ROW, :EDGE - 6].min() > 0.999


def test_shadow_only_is_the_shadow_in_its_colour_without_the_picture(ctx):
    with make_host(ctx, shadow_only=True) as h:
        out = frame(h, distance=px(8), opacity=0.25)
        body = out[4:-4, 10:EDGE + 8]
        np.testing.assert_allclose(body, np.broadcast_to([0.25, 0, 0, 0.25], body.shape), atol=2e-3)
        np.testing.assert_allclose(out[:, EDGE + 9:], 0.0, atol=1e-3)


def gaussian_edge(blur_px, n):
    """The reference: a hard edge between pixel n-1 and n (alpha 1 left of it) blurred by a
    Gaussian of sigma blur / 3 taken out to blur px, normalised over its taps, as alpha by pixel."""
    sigma = blur_px / 3
    reach = int(np.ceil(blur_px))
    k = np.arange(-reach, reach + 1)
    w = np.exp(-0.5 * (k / sigma) ** 2)
    w /= w.sum()
    step = (np.arange(-3 * reach, W + 3 * reach) < n).astype(np.float64)
    return np.convolve(step, w, mode="same")[3 * reach:3 * reach + W]


def test_blur_softens_the_shadow_edge_as_a_gaussian(ctx):
    """Blur 9 px (sigma 3): the shadow's edge, 8 px past the picture's, is the blurred step, half
    way at the edge, and reaches no further than the blur."""
    with make_host(ctx, shadow_only=True) as h:
        a = frame(h, distance=px(8), blur=px(9))[ROW, :, 3]
        want = gaussian_edge(9, EDGE + 8)
        np.testing.assert_allclose(a[EDGE - 4:], want[EDGE - 4:], atol=4e-3)
        assert abs(a[EDGE + 7] + a[EDGE + 8] - 1.0) < 0.01           # half way across the edge
        assert a[EDGE + 8 + 10:].max() < 1e-3


def test_spread_grows_the_shape_before_the_blur(ctx):
    """Spread 6 px with no blur: the shadow's edge moves out by about 6 px and stays hard; with a
    blur too, the grown edge is softened around its new place."""
    with make_host(ctx, shadow_only=True) as h:
        a = frame(h, spread=px(6))[ROW, :, 3]
        assert a[:EDGE + 5].min() > 0.98 and a[EDGE + 7:].max() < 0.02
        assert 0.02 < a[EDGE + 5:EDGE + 7].sum() < 1.98                # one antialiased px or two
        a = frame(h, blur=px(9))[ROW, :, 3]
        assert abs(a[EDGE + 5] + a[EDGE + 6] - 1.0) < 0.1            # half way at the grown edge
        assert a[EDGE + 6 + 10:].max() < 1e-3


def test_spread_grows_a_corner_round(ctx):
    """The shape's corner at the frame's middle top (x = EDGE, y = 0 is cut by the frame, so a
    vertical shift down makes a corner at (EDGE, 8)): spread 6 px reaches 6 px out along each edge
    but only about 6 px along the diagonal too (as a disc would), not 6 sqrt 2 (a square's)."""
    with make_host(ctx, shadow_only=True) as h:
        a = frame(h, distance=px(14), angle=90.0, spread=px(6))[..., 3]
        corner_y, corner_x = 14, EDGE                              # the moved shape's top-right corner
        assert a[corner_y - 5, 10] > 0.98 and a[corner_y - 7, 10] < 0.02        # up, along its top edge
        d = 6 / np.sqrt(2)
        assert a[int(corner_y - d - 1.5), int(corner_x + d + 1.5)] < 0.02     # beyond the disc
        assert a[int(corner_y - d + 1.5), int(corner_x + d - 1.5)] > 0.5      # inside it


def test_at_mix_0_it_isnt_drawn_and_passes_its_input_on(ctx):
    """#541: an Effect at Mix 0 does no work; what reads it reads its input."""
    with make_host(ctx, mix=0.0, distance=px(8), blur=px(4), spread=px(2)) as h:
        for t in (0.1, 0.2):
            h.set_time(t)
            h.run_frame()
        before = h.status()["runs"].get("fx", 0)
        h.set_time(0.3)
        h.run_frame()
        assert h.status()["runs"].get("fx", 0) == before
        np.testing.assert_array_equal(h.read_output("out1"), h.read_output("shape"))
        h.apply_control_message("/lumensynth/fx/mix", [1.0])
        h.set_time(10.0)
        h.run_frame()
        assert h.status()["runs"].get("fx", 0) > before
        assert np.abs(h.read_output("out1") - h.read_output("shape")).max() > 0.1
