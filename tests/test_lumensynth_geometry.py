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
import math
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
