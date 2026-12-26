"""Psychedelic, through the headless Host: an Effect that melts its picture in liquid waves, parts
its colors and turns its hues. The spec: with Melt, Rainbow and Vivid at 0 the picture is as it
came. Melt pushes each pixel's reading about, never further than Melt, in frame heights; a flat
picture can't be changed by it; each seed has waves of its own. Flow moves the waves, which loop once a cycle. Split scales the
push by 1 - Split for red and 1 + Split for blue, as Displace's. A field into Melt melts only
where it is bright. The hue turns by Bands x brightness + Cycle turns, brightness the square root
of the linear luminance; the turn and Vivid leave grey grey and keep a color's sum of red, green
and blue and its alpha; Vivid at 1 takes a color three times as far from its grey. Unplugged it
is transparent black. It holds while its rates stand still.

The melt's tests read Warp (tests/lumensynth_modules/warp), a coordinates wire that reads as a
picture whose red and green are each pixel's own place, so the output says where every pixel was
read from. All on a canvas that isn't square, read top row first."""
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
STILL = {"flow": 0.0, "cycle": 0.0}
NO_COLOR = {"rainbow": 0.0, "vivid": 0.0, **STILL}
NO_MELT = {"melt": 0.0, **STILL}
INSIDE = np.s_[18:-18, 18:-18]          # further from the edge than any push here: nothing read mirrored


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def swatch(r, g, b, a=1.0):
    return ("swatch", "picture", {"r": r, "g": g, "b": b, "a": a})


def make_host(ctx, picture=PLACES, field=None, seed=1, **params):
    """`picture` through Psychedelic (`fx`, with the seed `seed`) into a Video Out, each of
    `picture` and `field` (into Melt, at depth 0.125) a (module, output port, params); `picture`
    None leaves it unplugged."""
    patch = {"format": 3,
             "instances": [{"id": "fx", "module": "psychedelic", "seed": seed, "params": params,
                            "depth": {"melt": 0.125}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [{"from": ["fx", "picture"], "to": ["out1", "picture"]}]}
    for iid, port, wired in (("src", "picture", picture), ("field", "melt", field)):
        if wired:
            patch["instances"].insert(0, {"id": iid, "module": wired[0], "params": wired[2]})
            patch["wires"].append({"from": [iid, wired[1]], "to": ["fx", port]})
    host = Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    host.load_patch(patch)
    return host


def drawn(host, iid="fx", t=0.0):
    host.set_time(t)
    host.run_frame()
    assert host.graph.instances["fx"].error is None
    return host.read_output(iid).astype(np.float64)


def read_from(out):
    """The (column, row) of Warp's picture that `out` shows at each pixel: its red and green are a
    pixel's place from the centre over the long side, plus a half, times its alpha."""
    place = (out[..., :2] / out[..., 3:4] - 0.5) * max(W, H)
    return place[..., 0] + W / 2 - 0.5, place[..., 1] + H / 2 - 0.5


# ---------------------------------------------------------------- nothing to do

def test_with_melt_rainbow_and_vivid_at_0_the_picture_is_as_it_came(ctx):
    with make_host(ctx, picture=("testcard", "picture", {}), melt=0.0, rainbow=0.0, vivid=0.0, split=1.0, bands=6.0,
                   flow=1.0, cycle=1.0) as host:
        np.testing.assert_array_equal(drawn(host, t=0.3), drawn(host, "src", t=0.3))


def test_unplugged_it_is_transparent_black(ctx):
    with make_host(ctx, picture=None) as host:
        assert not drawn(host).any()


# ---------------------------------------------------------------- Melt

def test_melt_pushes_the_picture_about_and_never_further_than_melt(ctx):
    # Melt 0.125 of 64 rows: no pixel shows the picture from more than 8 px away, across or down
    with make_host(ctx, melt=0.125, split=0.0, **NO_COLOR) as host:
        cols, rows = read_from(drawn(host))
    far = np.hypot(cols - COLS, rows - ROWS)[INSIDE]
    assert far.max() <= 8.02
    assert far.max() > 4 and np.ptp(cols - COLS) > 4 and np.ptp(rows - ROWS) > 4    # both ways, and not all alike


def test_melt_cannot_change_a_flat_picture_and_keeps_its_alpha(ctx):
    with make_host(ctx, picture=swatch(1.0, 0.5, 0.25, 0.5), melt=0.25, split=1.0, flow=1.0, cycle=0.0, rainbow=0.0,
                   vivid=0.0) as host:
        np.testing.assert_allclose(drawn(host, t=0.3), drawn(host, "src", t=0.3), atol=1e-4)


def test_flow_moves_the_waves_and_they_loop_once_a_cycle(ctx):
    # 1 cycle/s: half a second on the waves are elsewhere, a whole second on where they began
    with make_host(ctx, melt=0.125, split=0.0, flow=1.0, cycle=0.0, rainbow=0.0, vivid=0.0) as host:
        start = drawn(host, t=0.0)
        half = drawn(host, t=0.5)
        whole = drawn(host, t=1.0)
    assert np.abs(half - start).max() > 0.02
    np.testing.assert_allclose(whole, start, atol=1e-3)


def test_each_seed_has_waves_of_its_own(ctx):
    # seeds a float can't tell apart (it holds 24 of their 31 bits) still melt differently
    melts = []
    for seed in (2_000_000_000, 2_000_000_001, 2_000_000_000):
        with make_host(ctx, seed=seed, melt=0.125, split=0.0, **NO_COLOR) as host:
            melts.append(drawn(host))
    assert np.abs(melts[1] - melts[0]).max() > 0.02
    np.testing.assert_array_equal(melts[2], melts[0])


def test_split_scales_the_push_for_red_and_leaves_greens(ctx):
    # red's column says where red was read from, green's row where green was: at Split 0.5 red is
    # pushed half as far, at 1 it stays where it is, and green goes as far as it did
    with make_host(ctx, melt=0.125, split=0.0, **NO_COLOR) as host:
        cols, rows = read_from(drawn(host))
    for split in (0.5, 1.0):
        with make_host(ctx, melt=0.125, split=split, **NO_COLOR) as host:
            red_cols, green_rows = read_from(drawn(host))
        np.testing.assert_allclose((red_cols - COLS)[INSIDE], ((1 - split) * (cols - COLS))[INSIDE], atol=0.02)
        np.testing.assert_allclose(green_rows[INSIDE], rows[INSIDE], atol=0.02)


def test_a_field_into_melt_melts_only_where_it_is_bright(ctx):
    # the field is 0 up to the middle column and 1 right of it, at depth 0.125: 8 px
    with make_host(ctx, field=("phase_source", "phase", {"seam": 1.0}), melt=0.0, split=0.0, **NO_COLOR) as host:
        cols, rows = read_from(drawn(host))
    far = np.hypot(cols - COLS, rows - ROWS)
    np.testing.assert_allclose(far[:, :W // 2], 0.0, atol=0.02)
    assert 4 < far[18:-18, W // 2 + 1:-18].max() <= 8.02


# ---------------------------------------------------------------- Color

def test_grey_stays_grey(ctx):
    with make_host(ctx, picture=swatch(0.5, 0.5, 0.5), melt=0.0, rainbow=1.0, bands=3.0, cycle=1.0, vivid=1.0,
                   flow=0.0) as host:
        np.testing.assert_allclose(drawn(host, t=0.3), drawn(host, "src", t=0.3), atol=1e-3)


def test_cycle_turns_the_hues_and_keeps_the_colors_sum_and_its_alpha(ctx):
    # 1 turn/s: a third of a second on, red, green and blue have changed places; a second on they are back
    with make_host(ctx, picture=swatch(1.0, 0.5, 0.25, 0.5), rainbow=1.0, bands=0.0, cycle=1.0, vivid=0.0,
                   melt=0.0, flow=0.0) as host:
        start = drawn(host, t=0.0)
        third = drawn(host, t=1.0 / 3.0)
        whole = drawn(host, t=1.0)
    np.testing.assert_allclose(third[..., :3].sum(-1), start[..., :3].sum(-1), atol=1e-3)
    np.testing.assert_allclose(third[..., 3], start[..., 3], atol=1e-3)
    np.testing.assert_allclose(sorted(third[0, 0, :3]), sorted(start[0, 0, :3]), atol=2e-3)
    assert np.abs(third[..., :3] - start[..., :3]).max() > 0.1
    np.testing.assert_allclose(whole, start, atol=2e-3)


def test_bands_turns_the_hue_by_the_pictures_brightness(ctx):
    # pure red's linear luminance is 0.2126, so its brightness is sqrt(0.2126): Bands of a third
    # of a turn over that turn it a third of the way, to green or to blue; black doesn't turn
    bands = 1.0 / 3.0 / np.sqrt(0.2126)
    with make_host(ctx, picture=swatch(1.0, 0.0, 0.0), rainbow=1.0, bands=bands, vivid=0.0, **NO_MELT) as host:
        got = drawn(host)[0, 0]
    np.testing.assert_allclose(sorted(got[:3]), [0.0, 0.0, 1.0], atol=2e-3)
    assert got[0] < 0.01
    with make_host(ctx, picture=swatch(0.0, 0.0, 0.0), rainbow=1.0, bands=bands, vivid=1.0, **NO_MELT) as host:
        np.testing.assert_allclose(drawn(host)[..., :3], 0.0, atol=1e-4)


def test_rainbow_crossfades_to_the_turned_color(ctx):
    # a pale color, so no turn of it takes a channel below 0
    setup = dict(picture=swatch(0.8, 0.7, 0.6), bands=0.0, cycle=1.0, vivid=0.0, melt=0.0, flow=0.0)
    with make_host(ctx, rainbow=1.0, **setup) as host:
        own = drawn(host, "src", t=0.25)
        turned = drawn(host, t=0.25)
    assert np.abs(turned - own).max() > 0.05
    with make_host(ctx, rainbow=0.5, **setup) as host:
        np.testing.assert_allclose(drawn(host, t=0.25), 0.5 * (own + turned), atol=1e-3)


def test_vivid_at_1_takes_a_color_three_times_as_far_from_its_grey(ctx):
    # the grey of a color is the mean of its red, green and blue, in linear light as the wire carries it
    with make_host(ctx, picture=swatch(0.8, 0.7, 0.6), rainbow=0.0, vivid=1.0, **NO_MELT) as host:
        got = drawn(host)[0, 0]
        own = drawn(host, "src")[0, 0]
    grey = own[:3].mean()
    assert np.ptp(own[:3]) > 0.1
    np.testing.assert_allclose(got[:3], grey + 3.0 * (own[:3] - grey), atol=1e-3)
    assert got[3] == 1.0


# ---------------------------------------------------------------- holding

def test_it_holds_while_its_rates_stand_still_and_draws_while_one_runs(ctx):
    with make_host(ctx, melt=0.1, **STILL) as host:
        assert may_hold(host.graph.instances["fx"].manifest)
        drawn(host, t=0.1)
        drawn(host, t=0.2)
        assert "fx" in host.graph.held                  # nothing changed: it keeps its picture
        assert host.apply_control_message("/lumensynth/fx/flow/now", [1.0])
        drawn(host, t=0.3)
        drawn(host, t=0.4)
        assert "fx" not in host.graph.held
