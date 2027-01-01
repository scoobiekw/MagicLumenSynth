"""A Viewport Out's surfaces have smooth edges: a slanted or curved one is a ramp about a pixel
wide, each edge pixel lit by the share of it the surface covers, where it was a staircase. An edge
on whole pixels stays exactly where it was, and two surfaces that share an edge leave no dark line.

Compared with the true share, from 16 x 16 points a pixel, on the output's linear light."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")
from lumensynth import mesh as meshes  # noqa: E402
from lumensynth import projectors  # noqa: E402
from lumensynth import regions  # noqa: E402
from lumensynth import screens  # noqa: E402
from test_lumensynth_mapping import ctx  # noqa: E402, F401
from test_lumensynth_mapping import make_host  # noqa: E402
from test_lumensynth_viewport import output_picture  # noqa: E402

SIZE = W, H = (192, 108)
FULL = [[0, 0], [1, 0], [1, 1], [0, 1]]
SLANTED = [[0.1, 0.1], [0.9, 0.17], [0.83, 0.93], [0.14, 0.81]]
STEEP = [[0.45, 0.02], [0.98, 0.5], [0.5, 0.97], [0.03, 0.42]]
NEAR = 0.1              # a ramp across the edge against the true share: this close at the worst slant
RED, GREEN = ("swatch", {"r": 1}), ("swatch", {"g": 1})
WHITE = ("swatch", {"r": 1, "g": 1, "b": 1})
MESH = {"rows": 2, "cols": 2, "smooth": True}


def patch(*surfaces, sources=(WHITE,), size=SIZE, **params):
    """Each source into its own picture input, and `surfaces` on them, fitted."""
    instances = [{"id": f"src{n}", "module": m, "params": p} for n, (m, p) in enumerate(sources, 1)]
    return {"format": 3, "canvas": list(SIZE), "instances": [*instances, {
        "id": "map1", "module": "mapping", "params": {"sender": "Map", "width": size[0], "height": size[1], **params},
        "mapping": {"fit": True, "surfaces": [{"id": f"surface{n}", "from": FULL, **s} for n, s in enumerate(surfaces, 1)]}}],
        "wires": [{"from": [f"src{n}", "picture"], "to": ["map1", f"picture{n}"]} for n in range(1, len(sources) + 1)]}


def drawn(ctx, the_patch):  # noqa: F811
    with make_host(ctx, size=SIZE) as host:
        host.load_patch(the_patch)
        host.run_frame()
        host.run_frame()
        return output_picture(host).copy()


def share(outline, size=SIZE, fine=16):
    """How much of each pixel lies inside the polygon `outline` (frame-relative)."""
    w, h = size
    x, y = np.meshgrid((np.arange(w * fine) + 0.5) / (w * fine), (np.arange(h * fine) + 0.5) / (h * fine))
    inside, a = np.zeros(x.shape, bool), outline[-1]
    for b in outline:
        if a[1] != b[1]:
            inside ^= ((a[1] > y) != (b[1] > y)) & (x < a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]))
        a = b
    return inside.reshape(h, fine, w, fine).mean((1, 3))


def corners_apart(outline, by=2):
    """The pixels at least `by` px from every corner: at one, two ramps meet."""
    x, y = np.meshgrid(np.arange(W) + 0.5, np.arange(H) + 0.5)
    return np.all([np.hypot(x - cx * W, y - cy * H) > by for cx, cy in outline], axis=0)


@pytest.mark.parametrize("to", [SLANTED, STEEP], ids=["slanted", "steep"])
def test_a_slanted_edge_is_lit_by_the_share_it_covers(ctx, to):  # noqa: F811
    got, want, away = drawn(ctx, patch({"to": to})), share(to), corners_apart(to)
    assert np.any((want > 0.2) & (want < 0.8))
    for channel in range(4):                    # its coverage too, so what is beneath shows through
        assert np.abs(got[..., channel] - want)[away].max() < NEAR
    assert np.abs(got[..., 0] - want).max() < 0.35


@pytest.mark.parametrize("window", [projectors, screens], ids=["projector window", "Full Screen"])
def test_a_screen_shows_the_smooth_edge(ctx, window):  # noqa: F811
    """What is sent carries the edge in its alpha, which the window that shows it multiplies in."""
    with make_host(ctx, size=SIZE) as host:
        host.load_patch(patch({"to": SLANTED}))
        host.run_frame()
        sent = host.sent_frame("map1")
    frame = ctx.texture(SIZE, 4, sent.tobytes())            # its top row first: so is what is read back
    screen = ctx.simple_framebuffer(SIZE)
    screen.use()
    frame.use(0)
    ctx.vertex_array(ctx.program(vertex_shader=screens.VERTEX, fragment_shader=window.FRAGMENT), []).render(vertices=3)
    shown = np.frombuffer(screen.read(components=4), np.uint8).reshape(H, W, 4) / 255.0
    lit = np.where(shown[..., 0] <= 0.04045, shown[..., 0] / 12.92, ((shown[..., 0] + 0.055) / 1.055) ** 2.4)
    assert np.abs(lit - share(SLANTED))[corners_apart(SLANTED)].max() < NEAR
    assert np.all(shown[..., 3] == 1.0)


def test_an_edge_on_whole_pixels_stays_as_it_was(ctx):  # noqa: F811
    x0, y0, x1, y1 = 24, 18, 150, 81
    got = drawn(ctx, patch({"to": [[x0 / W, y0 / H], [x1 / W, y0 / H], [x1 / W, y1 / H], [x0 / W, y1 / H]]}))
    want = np.zeros((H, W, 4))
    want[y0:y1, x0:x1] = 1.0
    assert np.array_equal(got, want)


@pytest.mark.parametrize("size", [SIZE, (1920, 1080), (3840, 2160)], ids=str)
@pytest.mark.parametrize("mesh", [None, MESH, {"rows": 7, "cols": 11, "smooth": True}], ids=["bare", "mesh", "fine mesh"])
def test_one_that_fills_the_output_is_full_to_its_last_pixel(ctx, size, mesh):  # noqa: F811
    if max(size) > ctx.info["GL_MAX_VIEWPORT_DIMS"][0]:
        pytest.skip("larger than this context draws")
    got = drawn(ctx, patch({"to": FULL, **({"mesh": mesh} if mesh else {})}, size=size))
    assert got.shape == (size[1], size[0], 4) and np.all(got == 1.0)


@pytest.mark.parametrize("to", [SLANTED, STEEP], ids=["slanted", "steep"])
def test_a_mesh_has_the_bare_pins_edges(ctx, to):  # noqa: F811
    bare, meshed = drawn(ctx, patch({"to": to})), drawn(ctx, patch({"to": to, "mesh": MESH}))
    assert np.abs(bare - meshed)[corners_apart(to)].max() < 0.06


@pytest.mark.parametrize("smooth", [True, False], ids=["smooth", "flat"])
def test_a_bent_edge_is_lit_by_the_share_it_covers(ctx, smooth):  # noqa: F811
    points = meshes.bent({"rows": 4, "cols": 4, "smooth": smooth}, [0.1, -0.1, 0.12, 0.08])
    mesh = {"rows": 4, "cols": 4, "smooth": smooth, "points": np.asarray(points).reshape(-1, 2).tolist()}
    pin = regions.homography(regions.UNIT, SLANTED)
    outline = meshes.through(pin, meshes.rim(meshes.fine(mesh)[0]))
    got, want = drawn(ctx, patch({"to": SLANTED, "mesh": mesh})), share([tuple(p) for p in outline])
    away = corners_apart(SLANTED, 3)
    assert np.any((want > 0.2) & (want < 0.8))
    assert np.abs(got[..., 0] - want)[away].max() < NEAR + 0.03


LEFT = [[0.1, 0.1], [0.45, 0.05], [0.58, 0.95], [0.1, 0.9]]
RIGHT = [[0.45, 0.05], [0.9, 0.1], [0.9, 0.9], [0.58, 0.95]]


def seam(got):
    """The rows well inside both, over the columns their shared edge crosses."""
    return got[round(H * 0.15):round(H * 0.85), round(W * 0.42):round(W * 0.62)]


@pytest.mark.parametrize("order", [(LEFT, RIGHT), (RIGHT, LEFT)], ids=["left first", "right first"])
@pytest.mark.parametrize("meshed", [(False, False), (True, False), (True, True)], ids=["bare", "one mesh", "two meshes"])
def test_a_shared_edge_leaves_no_dark_line(ctx, order, meshed):  # noqa: F811
    got = drawn(ctx, patch(*({"to": to, **({"mesh": MESH} if m else {})} for to, m in zip(order, meshed))))
    assert seam(got).min() > 0.995


def test_a_shared_edge_goes_from_one_picture_to_the_other(ctx):  # noqa: F811
    got = seam(drawn(ctx, patch({"to": LEFT, "input": 1}, {"to": RIGHT, "input": 2}, sources=(RED, GREEN))))
    assert np.allclose(got[..., 0] + got[..., 1], 1.0, atol=0.005)
    want = seam(np.dstack([share(LEFT)] * 4))[..., 0]
    assert np.abs(got[..., 0] - want).max() < NEAR


@pytest.mark.parametrize("hide", [{"surface2_visible": False}, {"surface2_opacity": 0.0}], ids=["hidden", "faded out"])
def test_beside_one_that_isnt_shown_its_own_edge_is_smooth(ctx, hide):  # noqa: F811
    got, want = drawn(ctx, patch({"to": LEFT}, {"to": RIGHT}, **hide)), share(LEFT)
    assert np.abs(got[..., 0] - want)[corners_apart(LEFT)].max() < NEAR


def tiles(x, y):
    """Four corner pins round the point (x, y) of the output, in reading order."""
    return [[[0, 0], [0.5, 0], [x, y], [0, 0.5]], [[0.5, 0], [1, 0], [1, 0.5], [x, y]],
            [[0, 0.5], [x, y], [0.5, 1], [0, 1]], [[x, y], [1, 0.5], [1, 1], [0.5, 1]]]


def test_three_round_a_corner_light_nothing_in_the_empty_quarter(ctx):  # noqa: F811
    got = drawn(ctx, patch(*({"to": to} for to in tiles(0.5, 0.5)[:3])))
    want = np.ones((H, W, 4))
    want[H // 2:, W // 2:] = 0.0
    assert np.array_equal(got, want)


def test_four_round_a_slanted_corner_leave_no_dark_spot(ctx):  # noqa: F811
    got = drawn(ctx, patch(*({"to": to} for to in tiles(0.53, 0.46))))
    assert got.min() > 0.85 and np.mean(got > 0.995) > 0.9998      # but for a pixel or two where all four meet


def test_two_stacked_on_the_same_corners_keep_a_smooth_edge(ctx):  # noqa: F811
    """Not a shared edge: both lie on the same side of it, as for a crossfade."""
    got, want = drawn(ctx, patch({"to": SLANTED}, {"to": SLANTED})), share(SLANTED)
    away = corners_apart(SLANTED)
    assert np.abs(got[..., 0] - (1 - (1 - want) ** 2))[away].max() < 2 * NEAR
    assert np.any((got[..., 0] > 0.1) & (got[..., 0] < 0.6))


def test_an_edge_shows_nothing_from_past_its_viewport(ctx):  # noqa: F811
    """The picture's left half is red, the right half black: a viewport on the red shows red alone."""
    got = drawn(ctx, patch({"to": SLANTED, "from": [[0, 0], [0.45, 0], [0.45, 1], [0, 1]]},
                           sources=(("swatch", {"r": 1, "split": True}),)))
    lit = got[..., 3] > 0.05
    ink = got[..., 0][lit] / got[..., 3][lit]
    assert lit.any() and np.all(ink > 0.99)


def test_opacity_scales_a_smooth_edge(ctx):  # noqa: F811
    whole, half = drawn(ctx, patch({"to": SLANTED})), drawn(ctx, patch({"to": SLANTED}, surface1_opacity=0.5))
    assert np.allclose(half, whole * 0.5, atol=0.002)
