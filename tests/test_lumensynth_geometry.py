"""The Geometry module through the headless Host (MagicLumenSynth, #90): an Effect that moves a
picture. Per output pixel it maps back into the source: position -> rotate (plus spin) -> scale
around the pivot, then the mirror fold, then tiling, then the edge mode for what falls outside.
Spin is a rate in turns per bar of the master clock. At its defaults it passes the picture
through.

The input is the swatch test module, split: the left half an opaque colour, the right half
transparent black, with a 2x2 white marker in the top-left corner. The frame is 8x8 px and is
read top row first, so the marker starts at rows 0-1, columns 0-1. As the shared contract
(CODING_STANDARDS.md) says, positive angles turn clockwise and positive positions move right and
down; the pivot is measured from the top-left."""
import contextlib
import json
import math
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
from lumensynth import node_graph  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from test_lumensynth_add_search import run_js  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
N = 8                                   # the frame, px
COLOUR = (0.2, 0.6, 0.4)                # the swatch, sRGB


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def patch(**geometry):
    return {"format": 3,
            "instances": [{"id": "swatch1", "module": "swatch",
                           "params": {"r": COLOUR[0], "g": COLOUR[1], "b": COLOUR[2], "split": True}},
                          {"id": "geometry1", "module": "geometry", "params": geometry}],
            "wires": [{"from": ["swatch1", "picture"], "to": ["geometry1", "picture"]}]}


@pytest.fixture
def host(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(patch())
        yield h


def frame(host, **params):
    """geometry1's output with `params` set (glides done), top row first."""
    for k, v in params.items():
        host.apply_control_message(f"/lumensynth/geometry1/{k}", [v])
    host.set_time(host.time + 10)
    host.run_frame()
    return host.read_output("geometry1")


def source(host):
    host.run_frame()
    return host.read_output("swatch1")


def white(px):
    return bool(np.allclose(px, 1.0, atol=1e-3))


def marker(out):
    """The (row, column) of the top-left pixel of each 2x2 white block."""
    w = np.all(np.isclose(out, 1.0, atol=1e-3), axis=2)
    return sorted((r, c) for r in range(N - 1) for c in range(N - 1)
                  if w[r, c] and w[r + 1, c] and w[r, c + 1] and w[r + 1, c + 1]
                  and not (r and w[r - 1, c]) and not (c and w[r, c - 1]))


def test_the_defaults_pass_the_picture_through(host):
    assert np.allclose(frame(host), source(host), atol=1e-5)


def test_flip_h_moves_the_left_edge_marker_to_the_right_edge(host):
    out = frame(host, flip_h=1)
    assert marker(out) == [(0, 6)]
    assert out[4, 1, 3] == 0 and out[4, 6, 3] == 1             # the colour is on the right now
    assert marker(frame(host, flip_h=0, flip_v=1)) == [(6, 0)]


def test_rotate_90_turns_the_marker_a_quarter_about_the_pivot(host):
    assert marker(frame(host, rotate=90)) == [(0, 6)]           # clockwise: top-left to top-right
    assert marker(frame(host, rotate=-90)) == [(6, 0)]
    # anticlockwise about the bottom-left corner instead: top-left goes off the frame to the left
    out = frame(host, rotate=-90, pivot_x=0, pivot_y=1)
    assert marker(out) == [] and out[6, 0, 3] == pytest.approx(0, abs=1e-5)     # macOS GL: ~6e-8


def test_scale_half_with_edge_black_leaves_a_black_border(host):
    out = frame(host, scale=0.5, edge="black")
    for border in (out[0], out[-1], out[:, 0], out[:, -1]):
        assert np.all(border[:, 3] == 0)
    assert out[4, 3, 3] == pytest.approx(1)                      # the picture, smaller, in the middle


def test_scale_x_and_y_stretch_separately(host):
    out = frame(host, scale_x=0.5, edge="black")
    assert np.all(out[:, 0, 3] == 0) and out[0, 2, 3] == pytest.approx(1)


def test_position_moves_the_marker(host):
    assert marker(frame(host, position_x=0.25)) == [(0, 2)]
    assert marker(frame(host, position_x=0, position_y=0.25)) == [(2, 0)]     # +y: down


def test_each_mirror_mode_makes_its_symmetry(host):
    out = frame(host, mirror="left_to_right")
    assert np.allclose(out, out[:, ::-1]) and marker(out) == [(0, 0), (0, 6)]
    out = frame(host, mirror="right_to_left")
    assert np.allclose(out, out[:, ::-1]) and np.all(out[..., 3] == 0)    # the empty half, twice
    out = frame(host, mirror="top_to_bottom")
    assert np.allclose(out, out[::-1]) and marker(out) == [(0, 0), (6, 0)]
    out = frame(host, mirror="bottom_to_top")
    assert np.allclose(out, out[::-1]) and marker(out) == []
    out = frame(host, mirror="quad")
    assert np.allclose(out, out[::-1]) and np.allclose(out, out[:, ::-1])
    assert marker(out) == [(0, 0), (0, 6), (6, 0), (6, 6)]


def test_quad_flipped_mirrors_each_quarter_the_other_way(host):
    """Quad mirror puts the source's top-left corner (the marker) in the frame's four corners and
    its middle at the centre; flipped, the corner meets at the centre and the middle is in the
    corners: Quad mirror's picture moved half a frame each way."""
    quad = frame(host, mirror="quad")
    out = frame(host, mirror="quad_flipped")
    assert np.allclose(out, out[::-1]) and np.allclose(out, out[:, ::-1])
    assert marker(out) == [(2, 2)]                              # the four 2x2s meet: one 4x4 at the centre
    assert white(out[5, 5]) and not white(out[0, 0]) and not white(out[1, 6])
    assert np.allclose(out, np.roll(quad, (N // 2, N // 2), axis=(0, 1)), atol=1e-5)


def test_quad_flipped_leaves_the_outside_to_the_edge_mode_as_quad_does(host):
    for mirror in ("quad", "quad_flipped"):
        out = frame(host, mirror=mirror, scale=0.5, edge="black")
        for border in (out[0], out[-1], out[:, 0], out[:, -1]):
            assert np.all(border[:, 3] == 0), mirror


@pytest.mark.parametrize("segments", [2, 4])
def test_kaleidoscope_n_gives_n_fold_symmetry(host, segments):
    out = frame(host, mirror="kaleidoscope", segments=segments)
    assert np.allclose(out, np.rot90(out, 4 // segments), atol=1e-4)
    assert out[..., 3].max() == pytest.approx(1)              # the wedge (from straight up, turning left) has the picture


def test_tiles_2_repeats_the_marker_four_times(host):
    out = frame(host, tiles=2)                                  # each copy half size: the marker is 1 px
    assert [(r, c) for r in range(N) for c in range(N) if white(out[r, c])] == [(0, 0), (0, 4), (4, 0), (4, 4)]


def test_each_edge_mode_fills_the_outside_as_named(host):
    assert frame(host, scale=0.5, edge="black")[0, 0, 3] == 0
    assert white(frame(host, edge="clamp")[0, 0])                  # the corner's own pixel
    mirrored = frame(host, edge="mirror")[0, 0]
    assert mirrored[3] == pytest.approx(1) and not white(mirrored)
    # moved half a frame left: black leaves the right half empty, repeat wraps the left half round
    assert frame(host, scale=1, position_x=-0.5, edge="black")[0, 4, 3] == 0
    assert marker(frame(host, edge="repeat")) == [(0, 4)]


def test_edge_zoom_never_shows_an_edge(ctx):
    """The user, 2026-12-25: panned or turned past the picture's edge, it zooms in to match rather than
    tiling. In a wide frame, as a turn needs more there."""
    with Host((32, 18), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        full = patch(edge="zoom")
        full["instances"][0]["params"]["split"] = False         # opaque all over: a hole is an edge
        host.load_patch(full)
        poses = [dict(position_x=x, position_y=y, rotate=r, scale=s) for x, y in ((0, 0), (0.3, 0), (-1, 1), (0.5, -0.2))
                 for r in (0, 30, 90, -135) for s in (0.4, 1, 3)]
        poses += [dict(position_x=0.2, position_y=0, rotate=50, scale=1, pivot_x=0, pivot_y=1),
                  dict(position_x=0, position_y=0, rotate=20, scale=1, scale_x=0.3, mirror="quad", tiles=3)]
        for pose in poses:
            assert np.allclose(frame(host, **pose)[..., 3], 1, atol=1e-3), pose
        assert np.min(frame(host, edge="black")[..., 3]) == 0, "the last pose does have edges to hide"


def test_edge_zoom_zooms_only_as_far_as_it_must(host):
    out = frame(host, edge="zoom", position_x=0.5, position_y=0.5)       # half a frame's pan: twice as large
    assert marker(out) == [(0, 0)] and white(out[2, 2]) and not white(out[5, 5]) and out[5, 5, 3] == pytest.approx(1)
    assert np.allclose(frame(host, position_x=0, position_y=0), source(host), atol=1e-5)        # and back out
    # zoomed in already, there's picture to pan over: no further zoom, so as with any other edge
    there = {"scale": 2, "position_x": 0.2, "position_y": -0.1}
    assert np.allclose(frame(host, **there), frame(host, edge="black", **there), atol=1e-5)


def test_spin_at_one_turn_per_bar_has_turned_90_degrees_after_one_beat(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch(spin=1))                          # 120 BPM, 4/4: a beat is 0.5 s
        host.set_time(0.5)
        host.run_frame()
        assert marker(host.read_output("geometry1")) == [(0, 6)]       # a quarter turn clockwise


def test_changing_spin_never_jumps_the_angle(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch(spin=1))
        host.set_time(0.5)
        host.run_frame()
        before = host.read_output("geometry1")
        host.apply_control_message("/lumensynth/geometry1/spin", [3])
        host.run_frame()                                        # same instant: same angle
        assert np.allclose(host.read_output("geometry1"), before)


def test_its_controls_take_modulators_presets_and_midi_learn(ctx, tmp_path):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=tmp_path) as host:
        host.load_patch(patch())
        assert host.apply_control_message("/lumensynth/geometry1/rotate/mod/shape", ["sine"])
        assert host.resolve("/lumensynth/geometry1/scale/norm") is not None
        host.apply_control_message("/lumensynth/geometry1/mirror", ["quad"])
        host.save_preset("geometry1", "Quad")
        host.apply_control_message("/lumensynth/geometry1/mirror", ["off"])
        host.recall_preset("geometry1", "Quad")
        assert host.patch()["instances"][1]["params"]["mirror"] == "quad"


def test_rotate_is_against_the_canvas_so_0_is_upright_after_a_spin(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch(spin=1))
        host.set_time(0.5)                                      # a quarter turn in
        host.run_frame()
        before = host.read_output("geometry1")
        host.apply_control_message("/lumensynth/geometry1/rotate", [45])
        host.run_frame()                                        # spin folds in: nothing jumps
        assert np.allclose(host.read_output("geometry1"), before)
        frame(host, spin=0)                                     # stopped (once its glide is done)
        upright = frame(host, rotate=0)
        assert marker(upright) == [(0, 0)]                      # back where it started
        assert np.allclose(upright, frame(host))                # and it stays there


def test_the_default_preset_brings_geometry_back_to_how_it_starts(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch())
        start = frame(host)
        fresh = host.patch()["instances"][1]["params"]
        frame(host, spin=1, rotate=30, scale=0.5, mirror="quad", flip_h=1)
        host.recall_preset("geometry1", "Default")
        assert host.patch()["instances"][1]["params"] == fresh
        assert np.allclose(frame(host), start)


# Weight (scoobiekw/MagicLumenSynth#201): inertia on position, rotate and scale. Its mass is
# critically damped, w = 4 / weight a second, so from rest a change is at 1 - (1 + w t) e^(-w t)
# of the way: with weight 1 s, 1 - 2/e (26.4%) after 0.25 s. The scales move in log units.
EASED = 1 - 2 / math.e


def weighed_host(ctx, **geometry):
    """A Host whose Geometry has `geometry` set and no glide on what weight weighs, at 1 s."""
    p = patch(**geometry)
    p["instances"][1]["glide"] = {k: 0 for k in ("position_x", "position_y", "rotate", "scale")}
    host = Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    host.load_patch(p)
    host.set_time(1.0)
    return host


def still(ctx, **params):
    """geometry1's output with `params` set and no weight: where a weighed move should be."""
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch(**params))
        host.run_frame()
        return host.read_output("geometry1")


def test_weight_starts_a_move_slowly_and_eases_it_in(ctx):
    with weighed_host(ctx, weight=1) as host:
        start = frame(host)
        host.apply_control_message("/lumensynth/geometry1/position_x", [0.5])
        host.run_frame()
        assert np.allclose(host.read_output("geometry1"), start)              # nothing moves at once
        host.set_time(host.time + 0.25)
        host.run_frame()
        assert np.allclose(host.read_output("geometry1"), still(ctx, position_x=0.5 * EASED), atol=1e-4)
        assert marker(frame(host)) == [(0, 4)]                                 # and arrives


def test_weight_eases_a_zoom_in_log_units(ctx):
    with weighed_host(ctx, weight=1) as host:
        host.apply_control_message("/lumensynth/geometry1/scale", [4])
        host.set_time(host.time + 0.25)
        host.run_frame()
        assert np.allclose(host.read_output("geometry1"), still(ctx, scale=4 ** EASED), atol=1e-4)


def test_an_old_patch_has_weight_0_which_is_todays_glide(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch())                                # no weight: the default glide, 0.05 s
        assert host.patch()["instances"][1]["params"]["weight"] == 0
        host.set_time(1.0)
        host.apply_control_message("/lumensynth/geometry1/position_x", [0.5])
        host.set_time(1.025)                                    # half way, in a straight line
        host.run_frame()
        assert np.allclose(host.read_output("geometry1"), still(ctx, position_x=0.25), atol=1e-4)


def test_setting_rotate_with_weight_during_a_spin_never_jumps(ctx):
    with weighed_host(ctx, spin=1, weight=1) as host:
        host.set_time(1.5)
        host.run_frame()
        before = host.read_output("geometry1")
        host.apply_control_message("/lumensynth/geometry1/rotate", [45])
        host.run_frame()                                        # spin folds into the mass too
        assert np.allclose(host.read_output("geometry1"), before, atol=1e-5)
        frame(host, spin=0)
        assert marker(frame(host, rotate=0)) == [(0, 0)]        # upright once it settles


def test_a_preset_recalled_with_weight_travels_there(ctx, tmp_path):
    p = patch(weight=1)
    p["instances"][1]["glide"] = {"position_x": 0}
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=tmp_path) as host:
        host.load_patch(p)
        frame(host, position_x=0.5)
        host.save_preset("geometry1", "Right")
        frame(host, position_x=0)
        host.recall_preset("geometry1", "Right")
        host.set_time(host.time + 0.25)
        host.run_frame()
        assert np.allclose(host.read_output("geometry1"), still(ctx, position_x=0.5 * EASED), atol=1e-4)


@pytest.mark.parametrize("edge", ["repeat", "mirror"])
def test_repeat_and_mirror_carry_on_left_of_and_above_the_frame(ctx, edge):
    """At a size that isn't a power of two: GLSL's % isn't defined below 0, and there one graphics
    card wraps by 2^32, which shifted the tiles left of and above the frame (2026-12-25)."""
    w, h = 96, 54
    at = {"position_x": 0.5, "position_y": 0.5}         # half a frame right and down
    with Host((w, h), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch({"format": 3, "instances": [{"id": "p", "module": "pattern"},
                                                    {"id": "g", "module": "geometry", "params": {**at, "edge": edge}}],
                         "wires": [{"from": ["p", "picture"], "to": ["g", "picture"]}]})
        host.set_time(0.1)
        host.run_frame()
        source, moved = host.read_output("p"), host.read_output("g")
    wide = np.concatenate([source[:, ::-1] if edge == "mirror" else source, source], 1)
    tall = np.concatenate([wide[::-1] if edge == "mirror" else wide, wide], 0)
    assert np.allclose(moved, tall[h // 2:h // 2 + h, w // 2:w // 2 + w], atol=1e-4)


# Crop (#984): a share cut from each side of the picture as it comes in. The frame here is 32x24
# (an odd height for the modulus, and x and y can't be mistaken for each other) and the source is
# the test card: red rises left to right and green bottom to top, so no two sides look alike.
W, H = 32, 24
SIDES = ("crop_left", "crop_right", "crop_top", "crop_bottom")
# left 8 px, right 4 px, top 6 rows, bottom 4 rows: what is kept is rows 6..20, columns 8..28
CUT = {"crop_left": 8 / W, "crop_right": 4 / W, "crop_top": 6 / H, "crop_bottom": 4 / H}
KEPT = (slice(6, 20), slice(8, 28))


@pytest.fixture
def card(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch({"format": 3,
                      "instances": [{"id": "src", "module": "testcard"}, {"id": "geometry1", "module": "geometry"}],
                      "wires": [{"from": ["src", "picture"], "to": ["geometry1", "picture"]}]})
        yield h


def original(host):
    host.run_frame()
    return host.read_output("src")


def pasted(piece, rows, cols):
    """A clear frame with `piece` where it came from."""
    out = np.zeros((H, W, 4), piece.dtype)
    out[rows, cols] = piece
    return out


@pytest.mark.parametrize("side, rows, cols", [("crop_left", slice(None), slice(8, None)),
                                              ("crop_right", slice(None), slice(None, 24)),
                                              ("crop_top", slice(6, None), slice(None)),
                                              ("crop_bottom", slice(None, 18), slice(None))])
def test_each_side_cuts_its_own_share_and_leaves_the_rest_where_it_was(card, side, rows, cols):
    src = original(card)
    out = frame(card, **{side: 0.25})
    assert np.array_equal(out, pasted(src[rows, cols], rows, cols))         # bit for bit where it is kept


@pytest.mark.parametrize("edge, pad", [("black", None), ("clamp", "edge"), ("repeat", "wrap"), ("mirror", "symmetric")])
def test_each_edge_mode_is_made_from_the_cropped_piece(card, edge, pad):
    piece = original(card)[KEPT]
    out = frame(card, edge=edge, **CUT)
    if pad is None:
        want = pasted(piece, *KEPT)
    else:
        want = np.pad(piece, ((6, 4), (8, 4), (0, 0)), pad)
    np.testing.assert_allclose(out, want, atol=1e-4)


def ramp_host(ctx, **geometry):
    """Geometry on a ramp whose red says which source column (rise_x 1) or row (rise_y) was read."""
    host = Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    host.load_patch({"format": 3,
                     "instances": [{"id": "src", "module": "incline", "params": {"rise_x": 1}},
                                   {"id": "geometry1", "module": "geometry", "params": geometry}],
                     "wires": [{"from": ["src", "picture"], "to": ["geometry1", "picture"]}]})
    return host


def read_at(ctx, rise, **geometry):
    """The source column ("x") or row ("y") each output pixel read, as the ramp says it."""
    with ramp_host(ctx, **geometry) as host:
        host.apply_control_message("/lumensynth/src/rise_x", [1 if rise == "x" else 0])
        host.apply_control_message("/lumensynth/src/rise_y", [1 if rise == "y" else 0])
        return frame(host)[..., 0]


def test_edge_zoom_zooms_in_until_the_cropped_piece_fills_the_frame(ctx):
    """By the smaller of the two shares kept, about the middle of the piece: here the right half,
    so twice as large, and of its height only the middle half shows."""
    at = {"crop_left": 0.5, "edge": "zoom"}
    columns, rows = read_at(ctx, "x", **at), read_at(ctx, "y", **at)
    want_x = np.clip(24 + (np.arange(W) + 0.5 - 16) * 0.5 - 0.5, 16, 31)     # half a pixel held inside the piece
    want_y = np.clip(12 + (np.arange(H) + 0.5 - 12) * 0.5 - 0.5, 0, 23)
    np.testing.assert_allclose(columns, np.tile(want_x, (H, 1)), atol=1e-4)
    np.testing.assert_allclose(rows, np.tile(want_y[:, None], (1, W)), atol=1e-4)


def test_edge_zoom_on_a_crop_never_shows_anything_outside_it(card):
    src = original(card)[KEPT]
    reds, greens = (src[..., 0].min(), src[..., 0].max()), (src[..., 1].min(), src[..., 1].max())
    for pose in (dict(), dict(position_x=0.4, position_y=-0.3), dict(rotate=37, scale=0.4),
                 dict(position_x=-1, rotate=-135, scale=3, mirror="quad", tiles=3, flip_h=1, flip_v=1)):
        out = frame(card, edge="zoom", **CUT, **{"position_x": 0, "position_y": 0, "rotate": 0, "scale": 1,
                                                 "mirror": "off", "tiles": 1, "flip_h": 0, "flip_v": 0, **pose})
        assert np.allclose(out[..., 3], 1, atol=1e-3), pose
        for channel, (lo, hi) in ((0, reds), (1, greens)):
            assert lo - 1e-3 <= out[..., channel].min() and out[..., channel].max() <= hi + 1e-3, pose


def cut_then_moved(ctx, **params):
    """A Geometry that only crops (CUT), then a second one with `params`, both Edge black."""
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch({"format": 3,
                         "instances": [{"id": "src", "module": "testcard"},
                                       {"id": "cut", "module": "geometry", "params": CUT},
                                       {"id": "geometry1", "module": "geometry", "params": params}],
                         "wires": [{"from": ["src", "picture"], "to": ["cut", "picture"]},
                                   {"from": ["cut", "picture"], "to": ["geometry1", "picture"]}]})
        host.run_frame()
        return host.read_output("geometry1")


@pytest.mark.parametrize("pose", [{"flip_h": True}, {"flip_v": True}, {"rotate": 90}, {"rotate": 37},
                                  {"scale": 0.5}, {"scale": 2}, {"position_x": 0.25, "position_y": 0.25},
                                  {"mirror": "left_to_right"}, {"mirror": "quad"}, {"tiles": 2},
                                  {"tiles": 2, "mirror": "top_to_bottom", "rotate": 20, "scale": 0.8, "flip_h": True}],
                         ids=lambda p: "-".join(p))
def test_the_crop_comes_first_so_it_travels_with_the_picture(ctx, pose):
    """One box that crops and moves makes what a box that crops and then a box that moves make."""
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch({"format": 3,
                         "instances": [{"id": "src", "module": "testcard"},
                                       {"id": "geometry1", "module": "geometry", "params": {**CUT, **pose}}],
                         "wires": [{"from": ["src", "picture"], "to": ["geometry1", "picture"]}]})
        host.run_frame()
        one = host.read_output("geometry1")
    np.testing.assert_allclose(one, cut_then_moved(ctx, **pose), atol=2e-3)


def test_left_is_the_incoming_pictures_left_before_a_flip(card):
    src = original(card)
    out = frame(card, crop_left=0.25, flip_h=1)
    np.testing.assert_allclose(out, pasted(src[:, 8:], slice(None), slice(8, None))[:, ::-1], atol=1e-4)
    out = frame(card, crop_left=0, flip_h=0, crop_top=0.25, flip_v=1)
    np.testing.assert_allclose(out, pasted(src[6:], slice(6, None), slice(None))[::-1], atol=1e-4)


@pytest.mark.parametrize("edge", ["black", "clamp", "repeat", "mirror", "zoom"])
@pytest.mark.parametrize("sides", [{"crop_left": 0.5, "crop_right": 0.5}, {"crop_left": 0.7, "crop_right": 0.3},
                                   {"crop_left": 0.8, "crop_right": 0.8}, {"crop_top": 1}, {"crop_bottom": 0.6, "crop_top": 0.4}],
                         ids=["meet", "meet-rounded", "cross", "all", "top-and-bottom"])
def test_sides_that_meet_or_cross_leave_nothing(card, edge, sides):
    out = frame(card, edge=edge, **sides)
    assert np.all(out == 0)
    assert np.all(frame(card, rotate=33, scale=0.3, position_x=0.2, mirror="quad", tiles=3) == 0)


def test_a_black_crop_edge_glides_without_stepping(card):
    """Within a column the edge takes its share of it: a quarter of a pixel cut is a quarter less of
    that column, colour and alpha alike."""
    src = original(card)
    for cut, kept in ((8, 1), (8.25, 0.75), (8.5, 0.5), (8.75, 0.25), (9, 0)):
        out = frame(card, crop_left=cut / W)
        np.testing.assert_allclose(out[:, 8], src[:, 8] * kept, atol=1e-4, err_msg=str(cut))
        assert np.all(out[:, :8] == 0)
        np.testing.assert_allclose(out[:, 10:], src[:, 10:], atol=1e-4)
    out = frame(card, crop_left=0, crop_top=6.5 / H)
    np.testing.assert_allclose(out[6], src[6] * 0.5, atol=1e-4)
    out = frame(card, crop_top=0, crop_bottom=6.5 / H)                      # row 17 is half inside
    np.testing.assert_allclose(out[17], src[17] * 0.5, atol=1e-4)
    out = frame(card, crop_bottom=0, crop_right=6.25 / W)
    np.testing.assert_allclose(out[:, 25], src[:, 25] * 0.75, atol=1e-4)


@pytest.mark.parametrize("edge", ["black", "clamp", "repeat", "mirror", "zoom"])
def test_no_edge_mode_steps_a_pixel_at_a_time_as_a_crop_glides(ctx, edge):
    """A crop edge moved three pixels in 40ths of one, from each side: no output pixel changes by more
    than such a step's worth. On the ramp a pixel is 1/32 or 1/24 of the range, so a read that
    jumped a whole pixel is 40 steps' worth; where a cut or a tile's seam is (black, repeat), a
    pixel's whole value fades in or out over its own width."""
    step = 1 / 40
    for side, rise, span in (("crop_left", "x", W), ("crop_right", "x", W), ("crop_top", "y", H), ("crop_bottom", "y", H)):
        allowed = 3 * step if edge in ("black", "repeat") else 3 * step / span
        with ramp_host(ctx, edge=edge) as host:
            host.apply_control_message("/lumensynth/src/rise_x", [1 / W if rise == "x" else 0])
            host.apply_control_message("/lumensynth/src/rise_y", [1 / H if rise == "y" else 0])
            last, worst = None, 0.0
            for k in range(121):
                now = frame(host, **{side: (4 + k * step) / span})
                if last is not None:
                    worst = max(worst, float(np.abs(now - last).max()))
                last = now
        assert 0 < worst <= allowed, (side, worst, allowed)


def test_crop_keeps_alpha_premultiplied(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        half = patch()
        half["instances"][0]["params"] = {"r": COLOUR[0], "g": COLOUR[1], "b": COLOUR[2], "a": 0.5}
        host.load_patch(half)
        src = source(host)
        out = frame(host, crop_left=2.5 / N)
        assert np.all(out[:, :2] == 0)
        np.testing.assert_allclose(out[:, 2], src[:, 2] * 0.5, atol=1e-4)       # half a column in: colour and alpha
        np.testing.assert_allclose(out[:, 3:], src[:, 3:], atol=1e-4)
        for edge in ("clamp", "repeat", "mirror", "zoom"):
            np.testing.assert_allclose(frame(host, edge=edge), src, atol=1e-4, err_msg=edge)    # flat: alpha stays 0.5


def test_no_crop_is_neutral_and_a_crop_is_not(card):
    m = Registry().get("geometry")
    assert {pid for pid, _ in m.neutral} >= set(SIDES)
    src = original(card)
    assert np.array_equal(frame(card, edge="repeat", **{s: 0 for s in SIDES}), src)
    assert not np.array_equal(frame(card, **{"crop_left": 0.01}), src)


@pytest.mark.parametrize("side", SIDES)
def test_each_side_is_a_parameter_in_the_crop_group_with_a_tip(side):
    p = Registry().get("geometry").parameter(side)
    assert (p.type, p.group, p.default, tuple(p.range), p.perform) == ("float", "Crop", 0, (0, 1), False)
    assert p.tip


def test_a_patch_saved_before_crop_opens_at_its_version_with_no_crop(card):
    """The version stays: a patch that pins it gets the new Geometry, with no crop."""
    card.load_patch({"format": 3,
                     "instances": [{"id": "src", "module": "testcard"},
                                   {"id": "geometry1", "module": "geometry", "version": "0.1.0",
                                    "params": {"rotate": 30, "edge": "mirror"}}],
                     "wires": [{"from": ["src", "picture"], "to": ["geometry1", "picture"]}]})
    saved = card.patch()["instances"][1]
    assert saved["version"] == "0.1.0" and all(saved["params"][s] == 0 for s in SIDES)


def test_the_add_menu_finds_geometry_by_crop(ctx):
    with Host((8, 6), ctx=ctx) as host:
        host.load_patch({"format": 3, "instances": [], "wires": []})
        shown = node_graph.describe(host)
    menu = [{"label": g["label"], "items": [{"label": i["label"], "search": i.get("search")} for i in g["items"] if "module" in i]}
            for g in shown["menu"] if g["label"] != "Shaders"]
    found = run_js(f"""
      menubar.popup({json.dumps(menu)}.map(g => ({{...g, items: g.items.map(i => ({{...i, fn: () => added.push(i.label)}}))}})),
                    10, 10, {{search: true}});
      type("crop");
      return shown();
    """)
    assert found == ["Geometry"], found
    # the page hands the words on from the menu to its search
    text = page_source.page_text()
    add_menu = text[text.index("const graphPane = (() => {"):]
    add_menu = add_menu[add_menu.index("  function addMenu(e, "):add_menu.index("  function height(b)")]
    assert "search: it.search" in add_menu


# Edge zoom on a crop: the crop's edges are the picture's, so a shape with empty margins is framed by
# its own. Here an off-centre piece, columns 18..28 and rows 3..11 of the 32x24 frame.
PIECE = {"crop_left": 18 / W, "crop_right": 4 / W, "crop_top": 3 / H, "crop_bottom": 13 / H, "edge": "zoom"}
ACROSS, DOWN, MIDDLE = (18, 27), (3, 10), (23, 7)      # the texels it holds, and its middle (px)
ZOOM = W / 10                                           # fills the frame: the smaller share kept is the width's


def reads(ctx, **params):
    """(column, row): the source texel each output pixel read, between texels where it fell there."""
    return read_at(ctx, "x", **params), read_at(ctx, "y", **params)


def inside_the_piece(column, row):
    return (column.min() >= ACROSS[0] - 1e-3 and column.max() <= ACROSS[1] + 1e-3
            and row.min() >= DOWN[0] - 1e-3 and row.max() <= DOWN[1] + 1e-3)


def framed(position=0.0, zoom=ZOOM):
    """The columns read where the frame shows the piece `zoom` times as large, moved `position` of
    a frame to the right: at 0 the piece's middle is in the frame's middle."""
    x = np.arange(W) + 0.5
    return np.tile(np.clip(MIDDLE[0] + (x - W / 2 - position * W) / zoom - 0.5, *ACROSS), (H, 1))


def test_edge_zoom_frames_an_off_centre_crop_by_its_own_edges(ctx):
    column, row = reads(ctx, **PIECE)
    np.testing.assert_allclose(column, framed(), atol=1e-4)
    y = np.arange(H) + 0.5
    want = np.clip(MIDDLE[1] + (y - H / 2) / ZOOM - 0.5, *DOWN)
    np.testing.assert_allclose(row, np.tile(want[:, None], (1, W)), atol=1e-4)


@pytest.mark.parametrize("position", [-1.0, -0.4, 0.3, 1.0])
def test_edge_zoom_pans_from_the_crops_middle_and_zooms_only_as_far_as_it_must(ctx, position):
    zoom = max(ZOOM, (abs(position) + 0.5) / (5 / W))       # the piece is 5 px of 32 either side of its middle
    column, row = reads(ctx, **PIECE, position_x=position)
    np.testing.assert_allclose(column, framed(position, zoom), atol=1e-4)
    assert inside_the_piece(column, row)


def test_edge_zoom_pans_to_the_ends_of_a_wide_crop(ctx):
    # three quarters of the width by a quarter of the height, its middle at column 14: the height
    # sets the zoom (4), which leaves room to each side, so a whole frame's pan reaches the edge
    wide = {"crop_left": 2 / W, "crop_right": 6 / W, "crop_top": 9 / H, "crop_bottom": 9 / H, "edge": "zoom"}
    x = np.arange(W) + 0.5
    for position, middle in ((0.0, 14.0), (1.0, 6.0), (-1.0, 22.0)):
        column, _ = reads(ctx, **wide, position_x=position)
        want = np.clip(middle + (x - W / 2) / 4 - 0.5, 2, 25)       # from column 2 to column 25, its ends
        np.testing.assert_allclose(column, np.tile(want, (H, 1)), atol=1e-4, err_msg=str(position))


def test_edge_zoom_on_a_crop_adds_no_zoom_where_the_piece_already_fills_the_frame(ctx):
    column, row = reads(ctx, **PIECE, scale=4)
    np.testing.assert_allclose(column, framed(zoom=4), atol=1e-4)
    assert inside_the_piece(column, row)


@pytest.mark.parametrize("pose", [{"position_x": 1, "position_y": 1}, {"position_x": -1, "position_y": -1},
                                  {"rotate": 45}, {"rotate": 90, "position_x": -1}, {"rotate": -135, "scale": 0.1},
                                  {"spin": 0.25, "position_y": 1}, {"scale": 0.2, "scale_x": 3, "pivot_x": 0, "pivot_y": 1},
                                  {"rotate": 30, "position_x": 0.5, "mirror": "left_to_right", "flip_h": True},
                                  {"rotate": 30, "position_y": 0.5, "mirror": "quad", "flip_v": True},
                                  {"rotate": 30, "mirror": "quad_flipped", "position_x": 1},
                                  {"rotate": 30, "mirror": "kaleidoscope", "position_x": 1},
                                  {"rotate": 30, "tiles": 3, "position_x": 1, "position_y": -1}],
                         ids=lambda p: "-".join(f"{k}={v}" for k, v in p.items()))
def test_edge_zoom_keeps_the_frame_inside_the_crop_at_any_pose(ctx, pose):
    assert inside_the_piece(*reads(ctx, **PIECE, **pose)), pose


# The reads above are held inside the piece whatever the zoom, a frame that spills over only smearing
# its edge: so here the frame's corners are found from the pixels that were not held.
@pytest.mark.parametrize("pose", [{}, {"position_x": 1, "position_y": 1}, {"position_x": -1, "position_y": -1},
                                  {"rotate": 45}, {"rotate": 90, "position_x": -1}, {"rotate": -135, "scale": 0.1},
                                  {"spin": 0.25, "position_y": 1}, {"rotate": 30, "scale": 4, "position_x": 0.5},
                                  {"scale": 0.2, "scale_x": 3, "pivot_x": 0, "pivot_y": 1},
                                  {"rotate": 60, "position_y": -0.5, "flip_h": True, "flip_v": True}],
                         ids=lambda p: "-".join(f"{k}={v}" for k, v in p.items()) or "at-rest")
def test_edge_zoom_keeps_the_frames_corners_inside_the_crops_edges(ctx, pose):
    column, row = reads(ctx, **PIECE, **pose)
    free = ((column > ACROSS[0] + 1e-3) & (column < ACROSS[1] - 1e-3)
            & (row > DOWN[0] + 1e-3) & (row < DOWN[1] - 1e-3))
    y, x = np.nonzero(free)
    at = np.stack([x + 0.5, y + 0.5, np.ones(len(x))], axis=1)
    corners = np.array([[0, 0, 1], [W, 0, 1], [0, H, 1], [W, H, 1]])
    for read, (first, last) in ((column, ACROSS), (row, DOWN)):
        fit, *_ = np.linalg.lstsq(at, read[free], rcond=None)
        np.testing.assert_allclose(at @ fit, read[free], atol=1e-3)     # one straight mapping
        found = corners @ fit + 0.5                                     # px: the piece is first..last + 1
        assert found.min() >= first - 0.01 and found.max() <= last + 1 + 0.01, (pose, found)


def test_edge_zoom_on_a_shape_in_an_empty_picture_shows_the_shape_alone(ctx, tmp_path):
    art = np.zeros((36, 64, 4), np.uint8)
    art[5:13, 40:52] = (255, 160, 0, 255)                       # small, off centre, clear all round
    crop = {"crop_left": 40 / 64, "crop_right": 12 / 64, "crop_top": 5 / 36, "crop_bottom": 23 / 36, "edge": "zoom"}
    with drawn(ctx, art, tmp_path, [("fit", "geometry", crop, {})]) as host:
        for position_x, position_y, rotate in ((0, 0, 0), (1, 1, 0), (-1, -1, 0), (0, 0, 30), (1, -1, 135)):
            for name, value in (("position_x", position_x), ("position_y", position_y), ("rotate", rotate)):
                host.apply_control_message(f"/lumensynth/fit/{name}", [value])
            host.set_time(host.time + 10)
            host.run_frame()
            out = host.read_output("fit")
            np.testing.assert_allclose(out, np.tile(out[0, 0], (36, 64, 1)), atol=1e-4)      # one flat colour
            assert out[0, 0, 3] == pytest.approx(1)


def test_edge_zoom_on_a_crop_changes_smoothly_as_the_position_moves(ctx):
    with ramp_host(ctx, **PIECE) as host:
        host.apply_control_message("/lumensynth/src/rise_x", [1])
        host.apply_control_message("/lumensynth/src/rise_y", [0])
        last, worst = None, 0.0
        for k in range(-100, 101):
            column = frame(host, position_x=k / 100)[..., 0]
            if last is not None:
                worst = max(worst, float(np.abs(column - last).max()))
            last = column
    assert 0 < worst < 0.25                                     # texels, for a hundredth of a frame's pan


# Crop with a Shape mask (the maintainer's Logo Group): a Media of a black shape on white -> Geometry
# -> Luma key (white out) -> Shape mask (dark parts, a red fill) -> Drop shadow -> Color -> Geometry.
# Red is the fill, black the shadow: any green at all is white that was left behind.
def logo():
    """The made-up art, 64x36, opaque: a black L off centre in white."""
    art = np.full((36, 64, 4), 255, np.uint8)
    art[10:24, 36:44, :3] = 0
    art[18:24, 44:54, :3] = 0
    return art


@contextlib.contextmanager
def drawn(ctx, art, folder, chain):
    """A Host playing `art` (rows, columns, RGBA bytes) from a file through `chain`: (id, module,
    parameters, {input: id of a red Solid}) in order, each fed by the one before."""
    path = folder / f"art{len(list(folder.iterdir()))}.png"
    Image.fromarray(art, "RGBA").save(path)
    instances = [{"id": "art", "module": "media", "params": {"file": str(path)}}]
    wires, last = [], "art"
    for iid, module, params, inputs in chain:
        instances.append({"id": iid, "module": module, "params": params})
        wires.append({"from": [last, "picture"], "to": [iid, "picture"]})
        for port, source in inputs.items():
            instances.append({"id": source, "module": "solid", "params": {"color": "#ff0000"}})
            wires.append({"from": [source, "picture"], "to": [iid, port]})
        last = iid
    with Host((art.shape[1], art.shape[0]), ctx=ctx) as host:
        host.load_patch({"format": 5, "instances": instances, "wires": wires})
        end = time.monotonic() + 20
        while True:
            host.run_frame()
            if host.read_output("art")[..., 3].max() > 0:
                break
            assert time.monotonic() < end, "the art's file never came"
            time.sleep(0.01)
        host.run_frame()
        yield host


def shadowed(ctx, folder, art=None, before=None, after=None, rest="keep"):
    """The chain's picture, with `before` set on the Geometry ahead of the Luma key and `after` on
    the one past the Drop shadow."""
    chain = [("trim", "geometry", before or {}, {}),
             ("key", "luma_key", {"black": False, "white": True}, {}),
             ("mask", "shape_mask", {"fills": "dark_parts", "rest": rest}, {"fill": "red"}),
             # down and to the left, so that it falls past a cut from the left or from the bottom
             ("shadow", "drop_shadow", {"distance": 0.12, "angle": 135, "blur": 0, "opacity": 1}, {}),
             ("grade", "color", {}, {}),
             ("place", "geometry", after or {}, {})]
    with drawn(ctx, logo() if art is None else art, folder, chain) as host:
        return host.read_output("place")


# through the shape, from the left and from the bottom: (crop, the art with that part taken away)
@pytest.mark.parametrize("crop, gone", [({"crop_left": 40 / 64}, (slice(None), slice(None, 40))),
                                        ({"crop_bottom": 16 / 36}, (slice(20, None), slice(None)))],
                         ids=["left", "bottom"])
def test_a_crop_before_the_luma_key_trims_the_shape_and_its_shadow_follows(ctx, tmp_path, crop, gone):
    trimmed = logo()
    trimmed[gone] = 0
    out = shadowed(ctx, tmp_path, before=crop)
    np.testing.assert_allclose(out, shadowed(ctx, tmp_path, art=trimmed), atol=1e-4)
    assert out[..., 1].max() < 1e-4                             # no white rim or line anywhere
    assert out[gone][..., 0].max() < 1e-4                       # no fill past the cut,
    assert out[gone][..., 3].max() == pytest.approx(1)          # though the trimmed shape's shadow falls there


def test_a_crop_between_pixels_before_the_luma_key_leaves_no_line_with_rest_clear(ctx, tmp_path):
    out = shadowed(ctx, tmp_path, before={"crop_left": 40.5 / 64}, rest="clear")
    assert out[..., 1].max() < 1e-4
    np.testing.assert_allclose(out[10:24, 40, 0], 0.5, atol=1e-3)           # half the column's fill
    assert out[:, :40, 0].max() < 1e-4


def test_a_crop_between_pixels_before_the_luma_key_leaves_no_line_with_rest_keep(ctx, tmp_path):
    assert shadowed(ctx, tmp_path, before={"crop_left": 40.5 / 64})[..., 1].max() < 1e-4


@pytest.mark.parametrize("before", [{"crop_left": 0.31}, {"scale": 0.77}, {"rotate": 7}], ids=["cropped", "scaled", "turned"])
def test_a_white_picture_whose_white_is_keyed_out_leaves_no_outline_of_its_frame(ctx, tmp_path, before):
    white = np.full((36, 64, 4), 255, np.uint8)
    assert shadowed(ctx, tmp_path, art=white, before=before).max() < 1e-4


@pytest.mark.parametrize("cut", [40, 40.5], ids=["whole", "between-pixels"])
def test_a_crop_after_the_drop_shadow_cuts_the_shadow_too(ctx, tmp_path, cut):
    whole = shadowed(ctx, tmp_path)
    assert whole[:, :40, 3].max() == pytest.approx(1) and whole[..., 1].max() < 1e-4
    out = shadowed(ctx, tmp_path, after={"crop_left": cut / 64})
    keeps = np.clip(np.arange(64) + 1 - cut, 0, 1)[None, :, None]
    np.testing.assert_allclose(out, whole * keeps, atol=1e-4)
