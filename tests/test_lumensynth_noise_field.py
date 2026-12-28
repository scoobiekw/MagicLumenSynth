"""Noise field (scoobiekw/MagicLumenSynth#879), through the headless Host: a generator of Thin film's
flow noise as a grey picture, a phase, coordinates and a push. The spec: the picture is opaque grey,
0 to 1; the phase is the same height in cycles, four of them from black to white; the coordinates
are each pixel's place in Pattern's units (from the frame's centre, +x right and +y down, the long
side 1) moved by the noise, Amount frame heights at the most or about that, so at Amount 0 they are
the plain frame; the push is that move turned round, in frame heights, so Displace's Map as the
push at Amount 1 reads a picture where the coordinates point. Scale is in frame heights, Detail
adds finer octaves and Warp feeds the noise into itself, each smoothly; Drift is loops a bar and
comes back to itself at whole loops; Swirl stirs it, as Thin film's; a field into Amount bends only
where it is bright; two instances' seeds give different noise; and it holds while Drift is 0.

On a canvas that isn't square, read top row first."""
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
LONG = max(W, H)
COLS, ROWS = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))
CYCLES = 4.0                            # the phase's cycles from black to white
# the plain frame as Pattern's coordinates: px from the centre over the long side, y down
PLAIN = np.stack([(COLS + 0.5 - W / 2) / LONG, (ROWS + 0.5 - H / 2) / LONG], axis=-1)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, size=(W, H), wires=(), extra=(), field=None, seed=7, **params):
    """A Noise field (`n`) into a Video Out; `extra` instances and `wires` go with it, and `field` is
    (module, output port, params) wired into Amount at depth 1."""
    patch = {"format": 3,
             "instances": [{"id": "n", "module": "noise_field", "seed": seed, "params": params, "depth": {"amount": 1.0}},
                           *extra,
                           {"id": "out1", "module": "video_out"}],
             "wires": [{"from": ["n", "picture"], "to": ["out1", "picture"]}, *wires]}
    if field:
        module, port, field_params = field
        patch["instances"].insert(0, {"id": "field", "module": module, "params": field_params})
        patch["wires"].append({"from": ["field", port], "to": ["n", "amount"]})
    host = Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    host.load_patch(patch)
    return host


def drawn(host, port="picture", iid="n", t=0.0):
    host.set_time(t)
    host.run_frame()
    assert host.graph.instances["n"].error is None
    return host.read_output(iid, port).astype(np.float64)


def picture(ctx, t=0.0, size=(W, H), **params):
    with make_host(ctx, size=size, **params) as host:
        out = drawn(host, t=t)
    np.testing.assert_allclose(out[..., 3], 1.0, atol=1e-6)
    np.testing.assert_array_equal(out[..., 0], out[..., 1])
    np.testing.assert_array_equal(out[..., 0], out[..., 2])
    return out[..., 0]


def encoded(linear):
    """The grey a screen shows for linear light (sRGB's encoding)."""
    return np.where(linear <= 0.0031308, linear * 12.92, 1.055 * np.clip(linear, 0, None) ** (1 / 2.4) - 0.055)


def steps(values):
    """The mean difference between neighbouring pixels, across and down."""
    return 0.5 * (np.abs(np.diff(values, axis=1)).mean() + np.abs(np.diff(values, axis=0)).mean())


# ---------------------------------------------------------------- the picture and the phase

def test_the_picture_is_grey_from_dark_to_light_and_mostly_neither(ctx):
    for warp in (0.0, 1.0, 2.0):
        got = picture(ctx, size=(320, 180), warp=warp, scale=0.2)
        assert got.min() >= 0.0 and got.max() <= 1.0
        assert got.min() < 0.2 and got.max() > 0.8
        assert np.mean((got == 0.0) | (got == 1.0)) < 0.03


def test_the_phase_is_the_height_in_cycles_four_from_black_to_white(ctx):
    with make_host(ctx, scale=0.2) as host:
        grey = encoded(drawn(host)[..., 0])                        # the grey as a screen shows it
        phase = drawn(host, "phase")
    between = (grey > 1e-4) & (grey < 1.0 - 1e-4)
    assert between.mean() > 0.9
    np.testing.assert_allclose(phase[..., 0][between], CYCLES * grey[between], atol=1e-3)
    np.testing.assert_allclose(phase[..., 2:], 1.0, atol=1e-6)      # full amplitude, full coverage


# ---------------------------------------------------------------- the coordinates

@pytest.mark.parametrize("warp", [0.0, 2.0])
def test_at_amount_0_the_coordinates_are_the_plain_frame(ctx, warp):
    with make_host(ctx, warp=warp, amount=0.0) as host:
        out = drawn(host, "coordinates")
    np.testing.assert_allclose(out[..., :2], PLAIN, atol=1e-6)
    np.testing.assert_allclose(out[..., 3], 1.0, atol=1e-6)


@pytest.mark.parametrize("warp", [0.0, 1.0])
def test_amount_is_about_how_far_the_coordinates_move_in_frame_heights(ctx, warp):
    moves = {}
    for amount in (0.1, 0.2):
        with make_host(ctx, size=(320, 180), warp=warp, amount=amount, scale=0.2) as host:
            place = drawn(host, "coordinates")[..., :2]
        cols, rows = np.meshgrid(np.arange(320), np.arange(180))
        plain = np.stack([(cols + 0.5 - 160) / 320, (rows + 0.5 - 90) / 320], axis=-1)
        moves[amount] = (place - plain) * 320 / 180                 # in frame heights
    np.testing.assert_allclose(moves[0.2], 2 * moves[0.1], atol=1e-4)
    far = np.quantile(np.abs(moves[0.1]), 0.99)
    assert 0.05 < far < 0.15
    assert np.abs(moves[0.1]).max() < 0.2


def pattern_host(ctx, wired, **params):
    pattern = {"id": "p", "module": "pattern", "params": {"spacing": 0.08}}
    wires = [{"from": ["p", "picture"], "to": ["out2", "picture"]}]
    if wired:
        wires.append({"from": ["n", "coordinates"], "to": ["p", "coordinates"]})
    return make_host(ctx, size=(320, 180), extra=[pattern, {"id": "out2", "module": "video_out"}], wires=wires, **params)


def test_into_a_patterns_coordinates_it_bends_the_lines(ctx):
    with pattern_host(ctx, wired=False) as host:
        plain = drawn(host, iid="p")
    with pattern_host(ctx, wired=True, warp=0.0, amount=0.0) as host:
        np.testing.assert_allclose(drawn(host, iid="p"), plain, atol=2e-3)
    for warp in (0.0, 1.0):                                         # bent by the noise alone, and by it warped
        with pattern_host(ctx, wired=True, warp=warp, amount=0.1) as host:
            bent = drawn(host, iid="p")
        assert np.abs(bent - plain).mean() > 0.2


# ---------------------------------------------------------------- the push, into Displace

def test_into_displace_as_the_push_it_reads_a_picture_where_the_coordinates_point(ctx):
    # the Warp test module's red and green are each pixel's own place, so the output says where
    # each pixel was read from
    extra = [{"id": "src", "module": "warp"},
             {"id": "fx", "module": "displace", "params": {"push": "map_push", "amount": 1.0}},
             {"id": "out2", "module": "video_out"}]
    wires = [{"from": ["src", "coordinates"], "to": ["fx", "picture"]},
             {"from": ["n", "push"], "to": ["fx", "map"]},
             {"from": ["fx", "picture"], "to": ["out2", "picture"]}]
    with make_host(ctx, extra=extra, wires=wires, amount=0.1, scale=0.4) as host:
        place = drawn(host, "coordinates")[..., :2]
        out = drawn(host, iid="fx", port="picture")
        push = drawn(host, "push")
    np.testing.assert_allclose(push[..., :2], -(place - PLAIN) * LONG / H, atol=1e-6)
    np.testing.assert_allclose(push[..., 3], 1.0, atol=1e-6)
    read = (out[..., :2] / out[..., 3:4] - 0.5) * LONG + (W / 2 - 0.5, H / 2 - 0.5)
    want = np.stack([COLS, ROWS], axis=-1) + (place - PLAIN) * LONG
    inside = (want >= 0).all(-1) & (want[..., 0] <= W - 1) & (want[..., 1] <= H - 1)
    assert inside.mean() > 0.8
    np.testing.assert_allclose(read[inside], want[inside], atol=0.02)


def test_a_field_into_amount_bends_only_where_it_is_bright(ctx):
    # the field is 0 up to the middle column and 1 right of it
    with make_host(ctx, field=("phase_source", "phase", {"seam": 1.0}), amount=0.0) as host:
        push = drawn(host, "push")[..., :2]
    np.testing.assert_allclose(push[:, :W // 2], 0.0, atol=1e-7)
    assert np.abs(push[:, W // 2 + 2:]).mean() > 0.1


# ---------------------------------------------------------------- the controls

def test_it_loops_once_a_loop_and_at_whole_loops_a_bar_comes_round_each_bar(ctx):
    # 120 beats a minute in 4: a bar is 2 s
    with make_host(ctx, drift=1.0, amount=0.1) as host:
        start = drawn(host, t=0.0)
        start_place = drawn(host, "coordinates", t=0.0)
        half = drawn(host, t=1.0)
        again = drawn(host, t=2.0)
        again_place = drawn(host, "coordinates", t=2.0)
        later = drawn(host, t=6.0)
    np.testing.assert_allclose(again, start, atol=2e-3)
    np.testing.assert_allclose(later, start, atol=2e-3)
    np.testing.assert_allclose(again_place, start_place, atol=2e-4)
    assert np.abs(half - start).mean() > 0.05
    for drift in (2.0, -1.0):
        np.testing.assert_allclose(picture(ctx, t=2.0, drift=drift), picture(ctx, t=0.0, drift=drift), atol=2e-3)
    np.testing.assert_allclose(picture(ctx, t=1.0, drift=2.0), picture(ctx, t=0.0, drift=2.0), atol=2e-3)


def test_drift_0_stands_still(ctx):
    np.testing.assert_array_equal(picture(ctx, t=0.0, drift=0.0), picture(ctx, t=13.7, drift=0.0))


def test_scale_is_in_frame_heights_so_the_canvas_size_makes_no_difference(ctx):
    # a canvas three times the size has a pixel's middle at each of the small one's
    small = picture(ctx, size=(160, 90))
    big = picture(ctx, size=(480, 270))
    np.testing.assert_allclose(big[1::3, 1::3], small, atol=2e-3)
    assert steps(picture(ctx, size=(320, 180), scale=0.8)) < 0.5 * steps(picture(ctx, size=(320, 180), scale=0.2))


def test_detail_adds_finer_octaves_and_fades_each_in(ctx):
    still = {"size": (320, 180), "warp": 0.0, "swirl": 0.0, "scale": 0.5}
    assert steps(picture(ctx, detail=5.0, **still)) > 1.3 * steps(picture(ctx, detail=1.0, **still))
    for a, b in ((1.999, 2.0), (2.0, 2.001)):
        np.testing.assert_allclose(picture(ctx, detail=a, **still), picture(ctx, detail=b, **still), atol=2e-3)


def test_warp_feeds_the_noise_into_itself_smoothly(ctx):
    pictures = [picture(ctx, warp=w, scale=0.3) for w in (0.0, 1.0, 2.0)]
    assert np.abs(pictures[1] - pictures[0]).mean() > 0.05
    assert np.abs(pictures[2] - pictures[1]).mean() > 0.05
    for a, b in ((0.0, 0.001), (0.999, 1.0), (1.0, 1.001), (1.999, 2.0)):
        np.testing.assert_allclose(picture(ctx, warp=a), picture(ctx, warp=b), atol=0.02)


def test_swirl_stirs_it_from_nothing_at_0(ctx):
    still = picture(ctx, swirl=0.0, scale=0.3)
    np.testing.assert_allclose(picture(ctx, swirl=0.001, scale=0.3), still, atol=0.02)
    assert np.abs(picture(ctx, swirl=1.0, scale=0.3) - still).mean() > 0.05


def test_there_are_no_seams_in_it(ctx):
    # where the noise is whole, a canvas four times as fine steps far less from pixel to pixel; a
    # seam, a jump from one pixel to the next, would be as steep on any canvas
    for warp in (0.0, 1.0, 2.0):
        steepest = []
        for size in ((320, 180), (1280, 720)):
            got = picture(ctx, size=size, warp=warp, scale=1.0)
            steepest.append(max(np.abs(np.diff(got, axis=1)).max(), np.abs(np.diff(got, axis=0)).max()))
        assert steepest[1] < 0.7 * steepest[0], (warp, steepest)


def test_two_seeds_give_two_noises(ctx):
    with make_host(ctx, seed=1) as host:
        one = drawn(host)
    with make_host(ctx, seed=2) as host:
        two = drawn(host)
    assert np.abs(one - two).mean() > 0.05


def test_it_may_hold_and_holds_while_drift_is_0(ctx):
    with make_host(ctx, drift=0.0) as host:
        assert may_hold(host.graph.instances["n"].manifest)
        drawn(host, t=0.1)
        drawn(host, t=0.2)
        assert "n" in host.graph.held
        assert host.apply_control_message("/lumensynth/n/drift/now", [1.0])
        drawn(host, t=0.3)
        assert "n" not in host.graph.held


def test_at_half_size_it_is_the_same_picture_softer(ctx):
    full = picture(ctx, size=(320, 180), detail=2.0)
    half = picture(ctx, size=(320, 180), detail=2.0, half_size=True)
    assert np.abs(half - full).mean() < 0.02
