"""Complex map (scoobiekw/MagicLumenSynth#878), through the headless Host: an Effect that reads its
picture through a function of the complex plane. The spec, every map being an output pixel's place
taken to the place in the picture it shows:

Amount 0 leaves the picture as it was, and every map keeps angles at any Amount (away from its
poles), so a small circle stays a circle.
Power n: about the Center, a place a distance r out at an angle a shows the picture R (r/R)^n out at
n a, R the distance from the Center to the farthest corner; between whole numbers it is a
crossfade of the two, so there is never a seam. Power 2 shows the picture twice round the Center.
Inversion (1/z): at full, a place shows the picture R^2 / r out at minus its angle, R half the
frame's shorter side; on the way it is the Riemann sphere turning over, which keeps circles.
Tunnel (log): the picture and its mirror go round the Center Copies times and repeat along the
way out, flowing by Flow, loops a bar, so at whole loops it comes round on the bar.
Mobius: what is at the Center is pulled to the To point, the rest following, the circle through the
frame's corners staying where it is.
It holds while Flow is 0.

On a canvas that isn't square, read top row first. Most tests read Warp (tests/lumensynth_modules/
warp), a coordinates wire that reads as a picture whose red and green are each pixel's own place,
so the output says where every pixel was read from."""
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
W, H = 96, 64                           # the frame, px: landscape, so a length in widths would show
MAPS = ("power", "inversion", "tunnel", "mobius")
PLACES = ("warp", "coordinates", {})    # the picture that says where each pixel was read from
CARD = ("testcard", "picture", {})
SPECKLE = ("speckle", "picture", {})     # white noise, a value a pixel: whatever a map shrinks, it aliases


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, picture=PLACES, size=(W, H), **params):
    """`picture` through Complex map (`fx`) into a Video Out."""
    patch = {"format": 3,
             "instances": [{"id": "src", "module": picture[0], "params": picture[2]},
                           {"id": "fx", "module": "complex_map", "params": params},
                           {"id": "out1", "module": "video_out"}],
             "wires": [{"from": ["src", picture[1]], "to": ["fx", "picture"]},
                       {"from": ["fx", "picture"], "to": ["out1", "picture"]}]}
    host = Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    host.load_patch(patch)
    return host


def drawn(host, iid="fx", t=0.0):
    host.set_time(t)
    host.run_frame()
    assert host.graph.instances["fx"].error is None
    return host.read_output(iid).astype(np.float64)


def read_from(out, size=(W, H)):
    """The (x, y) px, from the frame's top left, each pixel of `out` was read from Warp's picture:
    its red and green are a pixel's place from the centre over the long side, plus a half."""
    w, h = size
    place = (out[..., :2] / out[..., 3:4] - 0.5) * max(size)
    return place + (w / 2, h / 2)


def places(size=(W, H)):
    """Each pixel's own middle, (x, y) px from the top left."""
    cols, rows = np.meshgrid(np.arange(size[0]) + 0.5, np.arange(size[1]) + 0.5)
    return np.stack([cols, rows], axis=-1)


def read(ctx, size=(W, H), **params):
    with make_host(ctx, size=size, **params) as host:
        return read_from(drawn(host), size)


def inside(where, size=(W, H), by=1.0):
    """Where `where` (px) is well inside the frame, so the edge mode didn't fold or clamp it."""
    return (where >= by).all(-1) & (where[..., 0] <= size[0] - by) & (where[..., 1] <= size[1] - by)


def radius_from_middle(size):
    return np.linalg.norm(places(size) - (size[0] / 2, size[1] / 2), axis=-1)


# ---------------------------------------------------------------- Amount

@pytest.mark.parametrize("which", MAPS)
def test_amount_0_returns_the_picture_unchanged(ctx, which):
    with make_host(ctx, picture=CARD, map=which, amount=0.0, flow=1.0, to_x=0.8) as host:
        np.testing.assert_array_equal(drawn(host, t=0.7), drawn(host, "src", t=0.7))


@pytest.mark.parametrize("which", MAPS)
def test_amount_eases_in_from_the_plain_picture(ctx, which):
    plain = read(ctx, map=which, amount=0.0, to_x=0.8)
    little = read(ctx, map=which, amount=0.002, to_x=0.8)
    full = read(ctx, map=which, amount=1.0, to_x=0.8)
    far = np.hypot(*np.moveaxis(places() - (W / 2, H / 2), -1, 0)) > 8   # clear of the inversion's pole
    assert np.quantile(np.abs(little - plain)[far], 0.95) < 1.5
    assert np.abs(full - plain).mean() > 3


# ---------------------------------------------------------------- angles

def crooked(where, keep):
    """How far from a rotation and a scale the map's slope is, at the pixels of `keep` whose
    neighbours are all in it too: 0 where angles are kept (a mirrored copy included)."""
    keep = keep[1:-1, 1:-1] & keep[1:-1, 2:] & keep[1:-1, :-2] & keep[2:, 1:-1] & keep[:-2, 1:-1]
    across = (where[1:-1, 2:] - where[1:-1, :-2]) / 2
    down = (where[2:, 1:-1] - where[:-2, 1:-1]) / 2
    a, b = np.linalg.norm(across, axis=-1), np.linalg.norm(down, axis=-1)
    size = np.maximum(a * b, 1e-9)
    lean = np.abs((across * down).sum(-1)) / size          # 0: the two stay square to each other
    stretch = np.abs(a - b) / np.maximum(np.maximum(a, b), 1e-9)     # 0: stretched the same
    return np.maximum(lean, stretch)[keep]


def smooth_part(where, size, pole=None, clear=12):
    """The pixels of `where` not folded at the frame's edge, clear of `pole` (px) by `clear`, and
    not across a fold: where the map's second difference is small."""
    keep = inside(where, size, 3.0)
    if pole is not None:
        keep &= np.linalg.norm(places(size) - pole, axis=-1) > clear
    bend = np.zeros(keep.shape, dtype=bool)
    for axis in (0, 1):
        second = np.zeros_like(where)
        core = [slice(None)] * 2
        core[axis] = slice(1, -1)
        second[tuple(core)] = np.diff(where, 2, axis=axis)
        bend |= np.linalg.norm(second, axis=-1) > 0.6
    return keep & ~bend


# (480 x 320: the middle is (240, 160). The inversion's pole comes in from below: halfway, it is R,
# half the shorter side, below the middle.)
@pytest.mark.parametrize("which, amount, params, pole", [
    ("power", 1.0, {"power": 2.0}, None), ("power", 0.5, {"power": 3.0}, None), ("inversion", 1.0, {}, (240, 160)),
    ("inversion", 0.5, {}, (240, 320)), ("tunnel", 1.0, {"copies": 2}, (240, 160)),
    ("mobius", 1.0, {"to_x": 0.7, "to_y": 0.35}, None), ("mobius", 0.5, {"to_x": 0.7, "to_y": 0.35}, None)])
def test_every_map_keeps_angles_away_from_its_poles(ctx, which, amount, params, pole):
    size = (480, 320)
    # Clamp, so no pole eases to the mean; near one, the smaller copies are read, coarse at the edge
    where = read(ctx, size=size, map=which, amount=amount, edge="clamp", **params)
    keep = smooth_part(where, size, pole, clear=100)
    keep &= inside(where, size, 8.0)
    assert keep.mean() > 0.2
    assert np.quantile(crooked(where, keep), 0.98) < 0.05


# ---------------------------------------------------------------- Power

def farthest(center, size=(W, H)):
    return max(np.hypot(center[0] - x, center[1] - y) for x in (0, size[0]) for y in (0, size[1]))


@pytest.mark.parametrize("n", [2, 3])
def test_power_n_reads_r_to_the_n_at_n_times_the_angle(ctx, n):
    center = (W / 2, H / 2)
    where = read(ctx, map="power", power=float(n), amount=1.0)
    d = places() - center
    r, a = np.hypot(d[..., 0], d[..., 1]), np.arctan2(d[..., 1], d[..., 0])      # y down: clockwise
    far = farthest(center)
    out = far * (r / far) ** n
    want = np.stack([center[0] + out * np.cos(n * a), center[1] + out * np.sin(n * a)], axis=-1)
    keep = inside(want, by=2.5)          # a pixel's several reads stay off the frame's edge
    assert keep.mean() > 0.4
    np.testing.assert_allclose(where[keep], want[keep], atol=0.05)


def test_power_2_shows_the_picture_twice_round_the_center_with_no_seam(ctx):
    with make_host(ctx, picture=CARD, map="power", power=2.0, amount=1.0) as host:
        out = drawn(host)
    np.testing.assert_allclose(out, out[::-1, ::-1], atol=2e-3)         # half a turn on, the same


def test_power_4_on_a_square_canvas_comes_round_each_quarter_turn(ctx):
    with make_host(ctx, picture=CARD, size=(64, 64), map="power", power=4.0, amount=1.0) as host:
        out = drawn(host)
    np.testing.assert_allclose(out, np.rot90(out), atol=2e-3)


def test_between_two_powers_it_crossfades_with_no_seam(ctx):
    frames = {}
    for n in (2.0, 2.5, 3.0):
        with make_host(ctx, picture=CARD, map="power", power=n, amount=1.0) as host:
            frames[n] = drawn(host)
    once = radius_from_middle((W, H)) < 30      # where all three take one read a pixel
    np.testing.assert_allclose(frames[2.5][once], 0.5 * (frames[2.0] + frames[3.0])[once], atol=2e-3)


# ---------------------------------------------------------------- Inversion

def test_inversion_reads_r_squared_over_the_distance_at_minus_the_angle(ctx):
    center = (W / 2, H / 2)
    radius = min(W, H) / 2
    where = read(ctx, map="inversion", amount=1.0)
    d = places() - center
    r2 = (d ** 2).sum(-1)
    want = np.stack([center[0] + radius ** 2 * d[..., 0] / r2, center[1] - radius ** 2 * d[..., 1] / r2], axis=-1)
    keep = inside(want, by=2.5) & (np.sqrt(r2) > 8)
    assert keep.mean() > 0.5
    np.testing.assert_allclose(where[keep], want[keep], atol=0.05)


# ---------------------------------------------------------------- Tunnel

def test_the_tunnel_goes_round_copies_times_and_repeats_going_out(ctx):
    with make_host(ctx, picture=CARD, size=(64, 64), map="tunnel", amount=1.0, copies=4) as host:
        out = drawn(host)
    np.testing.assert_allclose(out, np.rot90(out), atol=2e-3)          # four copies: a quarter turn on


def test_the_tunnels_flow_loops_on_the_bar(ctx):
    # 120 beats a minute in 4: a bar is 2 s
    with make_host(ctx, picture=CARD, map="tunnel", amount=1.0, flow=1.0) as host:
        start = drawn(host, t=0.0)
        half = drawn(host, t=0.5)
        again = drawn(host, t=2.0)
    np.testing.assert_allclose(again, start, atol=0.02)
    assert np.abs(half - start).mean() > 0.02


def test_the_tunnels_positive_flow_comes_outward(ctx):
    size = (128, 128)
    with make_host(ctx, size=size, map="tunnel", amount=1.0, copies=1, flow=1.0) as host:
        now = read_from(drawn(host, t=0.0), size)[..., 1]
        later = read_from(drawn(host, t=0.02), size)[..., 1]
    # down from the Center, where the picture stands upright: a moment later each place shows what
    # was nearer the Center, so the row it shows moves against the way the rows run going out
    column = slice(64 + 20, 124)
    outward = now[65 + 20:125, 64] - now[63 + 20:123, 64]
    moved = later[column, 64] - now[column, 64]
    steady = np.abs(outward) > 0.3                          # not at one of the picture's mirrored folds
    assert steady.mean() > 0.8
    assert (np.sign(moved[steady]) == -np.sign(outward[steady])).mean() > 0.95


# ---------------------------------------------------------------- Mobius

def apart(u, v, middle, radius):
    """How far apart two places are inside the circle round `middle`: |a - b| / |1 - conj(a) b|, which
    a map keeps for every pair just when it takes that circle and its inside to itself."""
    a, b = ((p[..., 0] - middle[0] + 1j * (p[..., 1] - middle[1])) / radius for p in (u, v))
    return np.abs(a - b) / np.abs(1 - np.conj(a) * b)


def test_mobius_pulls_the_center_to_the_point_and_keeps_the_corner_circle(ctx):
    size = (300, 200)
    center, to = (0.4, 0.5), (0.7, 0.3)
    params = {"map": "mobius", "amount": 1.0, "center_x": center[0], "center_y": center[1],
              "to_x": to[0], "to_y": to[1], "edge": "black"}
    with make_host(ctx, size=size, **params) as host:
        out = drawn(host)
    seen = out[..., 3] > 0.999                              # read wholly from inside the frame
    where = read_from(np.where(seen[..., None], out, 1.0), size)
    at = (int(to[1] * size[1]), int(to[0] * size[0]))       # the To point's pixel shows the Center
    np.testing.assert_allclose(where[at], (center[0] * size[0], center[1] * size[1]), atol=1.0)
    assert seen.mean() > 0.5
    middle, radius = (size[0] / 2, size[1] / 2), np.hypot(size[0] / 2, size[1] / 2)
    pick = np.random.default_rng(0).integers(seen.sum(), size=(2, 500))
    here, there = places(size)[seen], where[seen]
    np.testing.assert_allclose(apart(there[pick[0]], there[pick[1]], middle, radius),
                               apart(here[pick[0]], here[pick[1]], middle, radius), atol=0.002)


def test_mobius_with_the_point_on_the_center_changes_nothing(ctx):
    where = read(ctx, map="mobius", amount=1.0, center_x=0.3, center_y=0.6, to_x=0.3, to_y=0.6)
    np.testing.assert_allclose(where, places(), atol=0.02)


# ---------------------------------------------------------------- where it shrinks the picture

BIG = (480, 320)


@pytest.mark.parametrize("which", ["inversion", "tunnel"])
def test_a_pole_shows_the_pictures_mean_rather_than_speckle(ctx, which):
    with make_host(ctx, picture=SPECKLE, size=BIG, map=which, amount=1.0) as host:
        out = drawn(host)
    middle = out[..., 0][radius_from_middle(BIG) < 12]
    assert middle.std() < 0.01
    assert abs(middle.mean() - 0.5) < 0.2


@pytest.mark.parametrize("which, ring", [("tunnel", (80, 120)), ("inversion", (82, 100))])
def test_where_it_shrinks_the_picture_it_takes_several_reads(ctx, which, ring):
    # there a pixel spans 2.5 to 4 of the picture's; one bilinear read of speckle stays about 0.19 rough
    with make_host(ctx, picture=SPECKLE, size=BIG, map=which, amount=1.0) as host:
        out = drawn(host)
    r = radius_from_middle(BIG)
    assert out[..., 0][(r > ring[0]) & (r < ring[1])].std() < 0.14


def test_past_a_black_edge_a_pole_shows_nothing(ctx):
    with make_host(ctx, picture=SPECKLE, size=BIG, map="inversion", amount=1.0, edge="black") as host:
        out = drawn(host)
    assert not out[radius_from_middle(BIG) < 12].any()


def test_power_3_and_under_draws_no_smaller_copies(ctx):
    for params, drawn_copies in (({"power": 3.0}, False), ({"power": 3.5}, True), ({"map": "tunnel"}, True)):
        with make_host(ctx, picture=CARD, **params) as host:
            drawn(host)
            assert bool(host.graph.instances["fx"].targets) is drawn_copies


# ---------------------------------------------------------------- the frame

@pytest.mark.parametrize("which", MAPS)
def test_no_pixel_is_broken_at_the_center_or_the_edges(ctx, which):
    for size in ((96, 64), (64, 96)):
        for center in ((0.5, 0.5), (0.0, 0.0), (0.5 - 0.5 / size[0], 0.5 - 0.5 / size[1])):    # on a pixel's middle
            for edge in ("clamp", "mirror", "repeat", "black"):
                with make_host(ctx, picture=("swatch", "picture", {"r": 1.0, "g": 1.0, "b": 1.0}), size=size,
                               map=which, amount=1.0, center_x=center[0], center_y=center[1], edge=edge,
                               to_x=0.9, to_y=0.1) as host:
                    out = drawn(host)
                assert np.isfinite(out).all()
                if edge != "black" or which == "tunnel":            # a white picture stays white everywhere
                    np.testing.assert_allclose(out, 1.0, atol=1e-4)


def test_the_edge_says_what_shows_past_the_frame(ctx):
    # Power 3 about a corner reads far outside the frame in places
    params = {"map": "power", "power": 3.0, "amount": 1.0, "center_x": 0.0, "center_y": 0.0}
    seen = {}
    for edge in ("clamp", "black"):
        with make_host(ctx, picture=("swatch", "picture", {"r": 1.0}), edge=edge, **params) as host:
            seen[edge] = drawn(host)
    assert (seen["clamp"][..., 3] == 1.0).all()
    assert (seen["black"][..., 3] == 0.0).mean() > 0.05


def test_at_half_size_it_reads_the_same_places(ctx):
    params = {"map": "power", "power": 2.0, "amount": 1.0}
    full = read(ctx, size=(192, 128), **params)
    half = read(ctx, size=(192, 128), half_size=True, **params)
    keep = inside(full, (192, 128), 4.0)
    assert np.abs(half - full)[keep].mean() < 1.5


def test_nothing_wired_in_gives_nothing(ctx):
    patch = {"format": 3, "instances": [{"id": "fx", "module": "complex_map"}, {"id": "out1", "module": "video_out"}],
             "wires": [{"from": ["fx", "picture"], "to": ["out1", "picture"]}]}
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch)
        assert not drawn(host).any()


def test_it_may_hold_and_holds_while_flow_is_0(ctx):
    with make_host(ctx, picture=CARD, map="tunnel") as host:
        assert may_hold(host.graph.instances["fx"].manifest)
        drawn(host, t=0.1)
        drawn(host, t=0.2)
        assert "fx" in host.graph.held
        assert host.apply_control_message("/lumensynth/fx/flow/now", [1.0])
        drawn(host, t=0.3)
        assert "fx" not in host.graph.held
