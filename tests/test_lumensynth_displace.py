"""Displace (scoobiekw/MagicLumenSynth#872), through the headless Host: an Effect that pushes its
picture about by a field. The spec: the push at a pixel is how far the picture moves there, in
frame heights, +x right and +y down, so an output pixel shows what its source had one push back.
Amount 0 leaves the picture as it was. With Map as the push a coordinates wire's x and y, weighted
by its coverage and scaled by Amount, are the push. On slopes (the picture's own, or Map's) the
push is Amount x the sine of the tilt of a surface whose height is the reading as one number, a
slope of 64 readings a frame height being 45 degrees, down the slope, as a drop of glass moves
what is under it (a phase wire's slope taken across its seam the short way); Turn turns it
clockwise. Split
scales the push by 1 - Split for red and 1 + Split for blue. Relief lights that surface from the
top left. Edge says what a push brings in from outside. It holds.

Most tests push Warp (tests/lumensynth_modules/warp), a coordinates wire that reads as a picture
whose red and green are each pixel's own place, so the output says where every pixel was read
from. All on a canvas that isn't square, read top row first."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.graph import may_hold  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64                           # the frame, px: landscape, so a push measured in widths would show
COLS, ROWS = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
PLACES = ("warp", "coordinates", {})    # the picture that says where each pixel was read from
RAMP = ("incline", "picture", {"rise_x": 0.75})         # a grey that rises 0.75 a px to the right: 48 a frame height


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, picture=PLACES, map_=None, field=None, **params):
    """`picture` through Displace (`fx`) into a Video Out, each of `picture`, `map_` (into Map) and
    `field` (into Amount, at depth 1) a (module, output port, params)."""
    patch = {"format": 3,
             "instances": [{"id": "src", "module": picture[0], "params": picture[2]},
                           {"id": "fx", "module": "displace", "params": params, "depth": {"amount": 1.0}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [{"from": ["src", picture[1]], "to": ["fx", "picture"]},
                       {"from": ["fx", "picture"], "to": ["out1", "picture"]}]}
    for iid, port, wired in (("map", "map", map_), ("field", "amount", field)):
        if wired:
            patch["instances"].insert(0, {"id": iid, "module": wired[0], "params": wired[2]})
            patch["wires"].append({"from": [iid, wired[1]], "to": ["fx", port]})
    host = Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    host.load_patch(patch)
    return host


def drawn(host, iid="fx"):
    host.run_frame()
    assert host.graph.instances["fx"].error is None
    return host.read_output(iid).astype(np.float64)


def read_from(out, scale=1.0):
    """The (column, row) of Warp's picture that each pixel of `out` shows, Warp at `scale`: its red
    and green are a pixel's place from the centre over the long side, x `scale`, plus a half, times
    its alpha."""
    alpha = out[..., 3:4]
    place = (out[..., :2] / alpha - 0.5) / scale * max(W, H)
    return place[..., 0] + W / 2 - 0.5, place[..., 1] + H / 2 - 0.5


def moved(ctx, by, inside=np.s_[:, :], **setup):
    """Asserts that Displace, set up as make_host's arguments say, moved Warp's picture `by` (px
    right, px down) everywhere `inside`."""
    with make_host(ctx, **setup) as host:
        cols, rows = read_from(drawn(host))
    np.testing.assert_allclose(cols[inside], (COLS - by[0])[inside], atol=0.02)
    np.testing.assert_allclose(rows[inside], (ROWS - by[1])[inside], atol=0.02)


# ---------------------------------------------------------------- Amount

@pytest.mark.parametrize("push", ["own_slopes", "map_slopes", "map_push"])
def test_amount_0_returns_the_picture_unchanged(ctx, push):
    with make_host(ctx, picture=("testcard", "picture", {}), map_=RAMP, amount=0.0, push=push, split=0.5,
                   edge="black") as host:
        np.testing.assert_array_equal(drawn(host), drawn(host, "src"))


def test_a_field_into_amount_pushes_only_where_it_is_bright(ctx):
    # the field is 0 up to the middle column and 1 right of it; the map would move the picture
    # an eighth of the frame's height, 8 px, to the right
    with make_host(ctx, map_=("drift", "coordinates", {"x": 0.125}), field=("phase_source", "phase", {"seam": 1.0}),
                   amount=0.0, push="map_push") as host:
        cols, rows = read_from(drawn(host))
    np.testing.assert_allclose(cols[:, :W // 2 + 1], COLS[:, :W // 2 + 1], atol=0.02)
    np.testing.assert_allclose(cols[:, W // 2 + 1:], COLS[:, W // 2 + 1:] - 8, atol=0.02)
    np.testing.assert_allclose(rows, ROWS, atol=0.02)


# ---------------------------------------------------------------- Map as the push

def test_a_coordinates_map_with_the_same_x_everywhere_moves_the_picture_that_far_across(ctx):
    # a quarter of the frame's height is 16 px, across as well as down: a quarter of its width would be 24
    moved(ctx, (16, 0), np.s_[:, 16:], map_=("drift", "coordinates", {"x": 0.25}), amount=1.0, push="map_push")
    moved(ctx, (-16, 0), np.s_[:, :-16], map_=("drift", "coordinates", {"x": -0.25}), amount=1.0, push="map_push")
    moved(ctx, (0, 16), np.s_[16:, :], map_=("drift", "coordinates", {"y": 0.25}), amount=1.0, push="map_push")


def test_amount_scales_the_maps_push_and_its_coverage_weighs_it(ctx):
    moved(ctx, (4, 0), np.s_[:, 4:], map_=("drift", "coordinates", {"x": 0.25}), amount=0.25, push="map_push")
    moved(ctx, (8, 0), np.s_[:, 8:], map_=("drift", "coordinates", {"x": 0.25, "coverage": 0.5}), amount=1.0,
          push="map_push")


def test_turn_turns_the_maps_push_clockwise(ctx):
    # a push to the right, turned a quarter clockwise, is a push down
    moved(ctx, (0, 16), np.s_[16:, :], map_=("drift", "coordinates", {"x": 0.25}), amount=1.0, push="map_push",
          turn=90.0)


def test_a_pictures_red_and_green_are_a_push_too(ctx):
    # full red is x = 1: at Amount 0.25, 16 px to the right; half transparent, premultiplied, half that
    moved(ctx, (16, 0), np.s_[:, 16:], map_=("swatch", "picture", {"r": 1.0}), amount=0.25, push="map_push")
    moved(ctx, (8, 0), np.s_[:, 8:], map_=("swatch", "picture", {"r": 1.0, "a": 0.5}), amount=0.25, push="map_push")
    moved(ctx, (0, 16), np.s_[16:, :], map_=("swatch", "picture", {"g": 1.0}), amount=0.25, push="map_push")


PHASE = ("phase_source", "phase", {"freq_x": 0.1875})   # a phase that rises 3/16 of a cycle a px: 12 a frame height


def test_a_wire_with_no_x_and_y_pushes_by_its_slopes_as_the_push_too(ctx):
    for wire in (PHASE, ("retarder", "polarization", {"waves": 3.0, "axis": 0.25})):
        with make_host(ctx, map_=wire, amount=1.0, push="map_slopes") as host:
            slopes = drawn(host)
        with make_host(ctx, map_=wire, amount=1.0, push="map_push") as host:
            np.testing.assert_array_equal(drawn(host), slopes)


# ---------------------------------------------------------------- slopes

INSIDE = np.s_[12:-12, 12:-12]          # clear of the frame's edges, where a push reads from outside


def test_maps_slopes_pushes_along_the_ramp_and_turn_90_across_it(ctx):
    """A worked example. The ramp rises 48 readings a frame height to the right: a tilt whose
    tangent is 48/64 = 3/4, so its sine is 3/5, and at Amount 0.25 the push is 0.15 of the frame's
    height, 9.6 px: down the slope, to the left. Turned 90 degrees clockwise it is 9.6 px up,
    along the ramp's contours; at 180, 9.6 px to the right, up the slope."""
    moved(ctx, (-9.6, 0), INSIDE, map_=RAMP, amount=0.25, push="map_slopes")
    moved(ctx, (0, -9.6), INSIDE, map_=RAMP, amount=0.25, push="map_slopes", turn=90.0)
    moved(ctx, (9.6, 0), INSIDE, map_=RAMP, amount=0.25, push="map_slopes", turn=180.0)
    moved(ctx, (0, 9.6), INSIDE, map_=RAMP, amount=0.25, push="map_slopes", turn=-90.0)


def test_a_phase_wires_seam_is_no_cliff(ctx):
    """A worked example. The phase rises 12 cycles a frame height to the right: a tangent of 12/64,
    a sine of 0.1843, so at Amount 1 the picture moves 0.1843 x 64 = 11.79 px to the left. A seam
    of 3 whole cycles at the middle column, as an unwrapped phase has, changes nothing: the fringes
    it stands for run on across it."""
    moved(ctx, (-11.794, 0), INSIDE, map_=PHASE, amount=1.0, push="map_slopes")
    seamed = ("phase_source", "phase", {"freq_x": 0.1875, "seam": 3.0})
    moved(ctx, (-11.794, 0), INSIDE, map_=seamed, amount=1.0, push="map_slopes")


def test_own_slopes_pushes_the_picture_down_its_own_slope(ctx):
    """A worked example. Warp at scale 9.6 reads, as one number, as a cone: 0 at the frame's centre
    and rising 0.1 a px, 6.4 a frame height, every way out. That tilt's tangent is 6.4/64 = 0.1,
    its sine 0.0995, so at Amount 1 the picture moves 0.0995 x 64 = 6.37 px down the slope:
    inwards, and every pixel shows what was 6.37 px further from the centre, up the slope."""
    with make_host(ctx, picture=("warp", "coordinates", {"scale": 9.6}), amount=1.0, push="own_slopes") as host:
        cols, rows = read_from(drawn(host), scale=9.6)
    out = np.stack([COLS - (W / 2 - 0.5), ROWS - (H / 2 - 0.5)], axis=-1)
    far = np.linalg.norm(out, axis=-1, keepdims=True)
    want = np.stack([COLS, ROWS], axis=-1) + 6.368 * out / far
    clear = (far[..., 0] > 20)                      # the cone's tip is no even slope
    clear[:8, :] = clear[-8:, :] = clear[:, :8] = clear[:, -8:] = False     # and near the frame's edge the push reads from outside
    np.testing.assert_allclose(np.stack([cols, rows], axis=-1)[clear], want[clear], atol=0.05)


def test_a_bright_blob_magnifies_what_is_in_it_and_turn_180_shrinks_it(ctx):
    """The plate is a white rectangle on nothing, columns 24 to 47 and rows 16 to 47, and its own
    slopes are its edges: there the picture moves down the slope, outwards, so the rectangle
    grows, as under a drop of glass. Turned 180 degrees it moves inwards and shrinks."""
    def lit_px(**params):
        with make_host(ctx, picture=("plate", "picture", {}), **params) as host:
            return int((drawn(host)[..., 3] > 0.5).sum())
    plain = lit_px(amount=0.0)
    assert plain == 24 * 32
    assert lit_px(amount=0.1) > plain + 100
    assert lit_px(amount=0.1, turn=180.0) < plain - 100


def test_an_unplugged_map_gives_own_slopes_whatever_push_says(ctx):
    card = ("testcard", "picture", {})
    with make_host(ctx, picture=card, amount=0.5) as host:
        own, source = drawn(host), drawn(host, "src")
    assert np.abs(own - source).max() > 0.2                 # the card's disc and checks lens themselves
    for push in ("map_slopes", "map_push"):
        with make_host(ctx, picture=card, amount=0.5, push=push) as host:
            np.testing.assert_array_equal(drawn(host), own)
    # and its own slopes are what the picture itself, wired into Map, gives as Map's slopes
    with make_host(ctx, picture=card, map_=card, amount=0.5, push="map_slopes") as host:
        np.testing.assert_allclose(drawn(host), own, atol=1e-6)
    with make_host(ctx, picture=card, map_=RAMP, amount=0.5, push="own_slopes") as host:
        np.testing.assert_array_equal(drawn(host), own)     # a Map that Push doesn't ask for changes nothing


# ---------------------------------------------------------------- Split

HALF_WHITE = ("swatch", "picture", {"r": 1.0, "g": 1.0, "b": 1.0, "split": True})   # white left of the middle column


def edges(row):
    """Where red, green, blue and alpha end along a row of the half-white picture: the first
    column each is under a half."""
    return [int(np.argmax(row[:, k] < 0.5)) for k in range(4)]


def test_split_parts_the_channels_and_0_keeps_them_together(ctx):
    """A worked example. The white ends at column 48, and the map moves the picture 8 px right:
    to 56. At Split 0.5 red's push is half that and blue's half as much again, so red ends at 52,
    green at 56 and blue at 60, and the alpha is the most of the three: 60."""
    push = dict(map_=("drift", "coordinates", {"x": 0.125}), amount=1.0, push="map_push")
    with make_host(ctx, picture=HALF_WHITE, split=0.0, **push) as host:
        out = drawn(host)
    assert edges(out[H // 2]) == [56, 56, 56, 56]
    with make_host(ctx, picture=HALF_WHITE, split=0.5, **push) as host:
        out = drawn(host)
    assert edges(out[H // 2]) == [52, 56, 60, 60]
    np.testing.assert_allclose(out[H // 2, 57], [0.0, 0.0, 1.0, 1.0], atol=1e-6)    # blue alone past green's end
    assert (out[..., :3] <= out[..., 3:] + 1e-6).all()      # still premultiplied


# ---------------------------------------------------------------- Edge

@pytest.mark.parametrize("edge, outside", [("clamp", np.zeros(16)),             # the edge column, stretched
                                           ("mirror", 15.0 - np.arange(16)),    # a reflection in the frame's edge
                                           ("repeat", W - 16.0 + np.arange(16)),    # the opposite side
                                           ("black", None)])
def test_each_edge_mode_fills_what_a_push_brings_in_from_outside(ctx, edge, outside):
    # the picture moved 16 px right: the 16 columns on the left show what was left of the frame
    with make_host(ctx, map_=("drift", "coordinates", {"x": 0.25}), amount=1.0, push="map_push", edge=edge) as host:
        out = drawn(host)
    np.testing.assert_allclose(read_from(out[:, 16:])[0], COLS[:, 16:] - 16, atol=0.02)
    if outside is None:
        np.testing.assert_array_equal(out[:, :16], 0.0)     # transparent black
    else:
        cols, rows = read_from(out[:, :16])
        np.testing.assert_allclose(cols, np.broadcast_to(outside, cols.shape), atol=0.02)
        np.testing.assert_allclose(rows, ROWS[:, :16], atol=0.02)


# ---------------------------------------------------------------- Relief

def lit(ctx, map_, **params):
    """How much of a flat half-transparent grey's light comes out of Displace with `map_` as its
    surface, at a pixel clear of the frame's edges; checks the alpha is kept."""
    with make_host(ctx, picture=("flat", "picture", {"level": 0.5, "coverage": 0.5}), map_=map_,
                   push="map_slopes", amount=0.0, **params) as host:
        out = drawn(host)
    np.testing.assert_allclose(out[..., 3], 0.5, atol=1e-6)
    return out[H // 2, W // 2, 0] / 0.25


def test_relief_lights_the_maps_slopes_from_the_top_left(ctx):
    """A worked example. The light comes from the top left, as far left and as far up as two thirds
    of its way out of the screen: along (-1, -1, 1.5). The ramp's surface leans with sine 3/5 and
    cosine 4/5, so where it rises to the right it faces left and catches
    (0.6 x 1 + 0.8 x 1.5) / 1.5 = 1.2 times a flat surface's light, and where it rises to the
    left (-0.6 x 1 + 0.8 x 1.5) / 1.5 = 0.4 times. A flat map, and Relief 0, change nothing."""
    assert lit(ctx, RAMP, relief=1.0) == pytest.approx(1.2, abs=0.005)
    assert lit(ctx, ("incline", "picture", {"rise_x": -0.75}), relief=1.0) == pytest.approx(0.4, abs=0.005)
    assert lit(ctx, RAMP, relief=0.5) == pytest.approx(1.1, abs=0.005)
    assert lit(ctx, RAMP, relief=0.0) == pytest.approx(1.0, abs=1e-6)
    assert lit(ctx, ("drift", "coordinates", {"x": 0.25}), relief=1.0) == pytest.approx(1.0, abs=1e-6)


def highlight(ctx, rise_x, coverage=1.0):
    """What Relief adds to a black picture at `coverage`, at a pixel clear of the frame's edges,
    over a ramp rising `rise_x` readings a px to the right: black has no light to scale, so this
    is the highlight alone."""
    with make_host(ctx, picture=("flat", "picture", {"level": 0.0, "coverage": coverage}),
                   map_=("incline", "picture", {"rise_x": rise_x}), push="map_slopes", amount=0.0,
                   relief=1.0) as host:
        return drawn(host)[H // 2, W // 2]


def test_reliefs_highlight_is_where_the_surface_faces_between_the_light_and_the_viewer(ctx):
    # half way between the light and the viewer is a lean to the left of about 16 degrees: a ramp
    # rising 0.28 a px to the right (a tangent of 0.28 x 64 / 64) faces it, one rising to the
    # left faces away, and a steep or a flat one faces past it
    glint = highlight(ctx, 0.28)
    assert glint[0] > 0.1 and glint[0] == glint[1] == glint[2] and glint[3] == 1.0       # white, on the opaque black
    for elsewhere in (-0.28, 0.0, 0.75):
        np.testing.assert_allclose(highlight(ctx, elsewhere), [0.0, 0.0, 0.0, 1.0], atol=1e-3)
    assert highlight(ctx, 0.28, coverage=0.5)[0] == pytest.approx(glint[0] / 2, rel=1e-3)   # in the picture's alpha
    np.testing.assert_array_equal(highlight(ctx, 0.28, coverage=0.0), 0.0)


# ---------------------------------------------------------------- holding, unplugged, Half size, transparency

def test_it_holds_and_answers_over_osc(ctx):
    with make_host(ctx, map_=RAMP, push="map_slopes", amount=0.25) as host:
        assert may_hold(host.graph.instances["fx"].manifest)
        for t in (0.1, 0.2):
            host.set_time(t)
            host.run_frame()
        assert "fx" in host.graph.held                      # nothing changed: it keeps its picture
        assert host.apply_control_message("/lumensynth/fx/amount/now", [0.0])
        host.set_time(0.3)
        cols, rows = read_from(drawn(host))
        assert "fx" not in host.graph.held
        np.testing.assert_allclose(cols, COLS, atol=0.02)   # and at Amount 0 nothing is pushed
        np.testing.assert_allclose(rows, ROWS, atol=0.02)


def test_unplugged_it_is_transparent_black(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch({"format": 3, "instances": [{"id": "fx", "module": "displace", "params": {"relief": 1.0}}]})
        np.testing.assert_array_equal(drawn(host), 0.0)


def test_at_half_size_the_push_is_as_far(ctx):
    """Frame heights, not px: the same 16 px right and 9.6 px left of the canvas as at full size,
    though Displace draws 48 x 32. Measured against the picture at Half size with no push, which
    the host has made smaller and larger again on the way."""
    for amount, by, inside, setup in (
            (1.0, 16, np.s_[2:-2, 18:-2], dict(map_=("drift", "coordinates", {"x": 0.25}), push="map_push")),
            (0.25, -9.6, INSIDE, dict(map_=RAMP, push="map_slopes"))):
        with make_host(ctx, amount=0.0, half_size=True, **setup) as host:
            still_cols, still_rows = read_from(drawn(host))
            assert host.graph.instances["fx"].half.size == (W // 2, H // 2)
            assert host.apply_control_message("/lumensynth/fx/amount/now", [amount])
            host.set_time(1.0)
            cols, rows = read_from(drawn(host))
        np.testing.assert_allclose(cols[inside], (still_cols - by)[inside], atol=0.02)
        np.testing.assert_allclose(rows[inside], still_rows[inside], atol=0.02)


def test_a_transparent_picture_is_pushed_with_its_alpha(ctx):
    # half transparent everywhere: pushed as far, and as transparent after
    half = ("warp", "coordinates", {"coverage": 0.5})
    with make_host(ctx, picture=half, map_=RAMP, amount=0.25, push="map_slopes", split=0.5, relief=0.0) as host:
        out = drawn(host)
    np.testing.assert_allclose(out[..., 3], 0.5, atol=1e-6)
    np.testing.assert_allclose(read_from(out)[1][INSIDE], ROWS[INSIDE], atol=0.02)
    np.testing.assert_allclose(read_from(out)[0][INSIDE], (COLS + 9.6 * 0.5)[INSIDE], atol=0.02)    # red: 1 - Split
    # transparent where there is no picture: the half-white's empty half stays empty under Relief
    with make_host(ctx, picture=HALF_WHITE, map_=RAMP, amount=0.0, push="map_slopes", relief=1.0) as host:
        out = drawn(host)
    np.testing.assert_array_equal(out[:, W // 2:], 0.0)
