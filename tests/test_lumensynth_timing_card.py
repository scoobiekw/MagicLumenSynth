"""The Timing card source module, through the headless Host: when a frame was drawn, shown as a
place, to line the projected picture up with the tempo source and read the Lag compensation off it
(scoobiekw/MagicLumenSynth#943). A ruler across the picture with 0 in the middle, a needle that
crosses 0 as each beat falls, ticks every 50 ms (long every 100) worked out from the tempo, and a
box for each beat of the bar.

The clock is the lag tests' Exact source, so the source's beats fall at known times. Places are
read off rows of the picture that hold only some of the marks (ROWS)."""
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
from lumensynth import node_graph  # noqa: E402
from test_lumensynth_lag import LAG  # noqa: E402
from test_lumensynth_lag import TEMPOS  # noqa: E402
from test_lumensynth_lag import Exact  # noqa: E402
from test_lumensynth_lag import play  # noqa: E402
from test_lumensynth_lag import say  # noqa: E402

W, H = 1000, 200
LEFT, WIDE = 0.05, 0.9          # the ruler, as shares of the picture's width
ROWS = {"boxes": 0.16,          # shares of the height, from the top
        "needle": 0.36,         # nothing but the needle
        "long": 0.60,           # and the ticks every 100 ms, 0 among them
        "short": 0.70,          # and every 50 ms
        "ruler": 0.75,          # the ruler's own line
        "zero": 0.85}           # nothing but the triangle under 0
CARD = {"format": 4, "instances": [{"id": "card", "module": "timing_card"}], "wires": []}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def seen(ctx, bpm=120, beat=16.0, amount=0, delay=0, bar=4):
    """What is on the wall as the source's `beat` falls, with the Lag compensation at `amount` ms
    and a picture seen `delay` ms late: the card as it was drawn `delay` ms before."""
    source = Exact("fake", bpm, bars=True)
    with Host((W, H), ctx=ctx) as host:
        host.load_patch(CARD)
        host.add_clock_source(source)
        assert say(host, LAG, amount)
        assert say(host, "/lumensynth/beats_per_bar", bar)
        play(host, source.time_of(beat) - delay / 1000)
        assert host.clock.bpm == pytest.approx(bpm)
        host.run_frame()
        return host.read_output("card")


def marks(picture, row):
    """The lit stretches of a row (ROWS), left to right: [(first px, px past the last)]."""
    lit = picture[int(ROWS[row] * H), :, 0] > 0.5
    edges = np.flatnonzero(np.diff(np.concatenate(([0], lit.astype(int), [0]))))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2])]


def ms_at(x, bpm):
    """What the ruler reads `x` px across the picture: 0 in the middle, a beat from end to end."""
    return (x / W - 0.5) / WIDE * 60000 / bpm


def px_ms(bpm):
    """A pixel of the ruler, in ms."""
    return 60000 / bpm / (WIDE * W)


def needle(picture, bpm):
    """What the needle reads, in ms."""
    (mark,) = marks(picture, "needle")
    return ms_at(sum(mark) / 2, bpm)


@pytest.mark.parametrize("bpm", TEMPOS)
def test_the_needle_crosses_0_as_the_beat_falls_and_sweeps_the_ruler_once_a_beat(ctx, bpm):
    beat_ms = 60000 / bpm
    for beat, at in ((16.0, 0.0), (16.25, 0.25), (15.75, -0.25), (16.49, 0.49), (16.51, -0.49), (17.0, 0.0)):
        assert needle(seen(ctx, bpm, beat), bpm) == pytest.approx(at * beat_ms, abs=px_ms(bpm)), beat


@pytest.mark.parametrize("bpm, amount, delay", [(120, 0, 120), (90, 100, 100), (174, 150, 80), (120, -50, 0), (90, 250, 130)])
def test_as_the_beat_falls_the_needle_shows_the_amount_set_minus_the_pictures_delay(ctx, bpm, amount, delay):
    """-120 on the wall: the picture is 120 ms later than the amount makes up for, so add 120."""
    assert needle(seen(ctx, bpm, amount=amount, delay=delay), bpm) == pytest.approx(amount - delay, abs=px_ms(bpm))


@pytest.mark.parametrize("bpm", TEMPOS)
def test_the_ruler_has_a_tick_every_50_ms_long_every_100_worked_out_from_the_tempo(ctx, bpm):
    picture = seen(ctx, bpm, 16.17)                             # the needle between two ticks
    most = math.floor(30000 / bpm / 50)                         # half a beat each way
    every = [50 * k for k in range(-most, most + 1)]
    for row, ticks in (("short", every), ("long", [t for t in every if t % 100 == 0])):
        read = [ms_at(sum(m) / 2, bpm) for m in marks(picture, row)]
        read.pop(int(np.argmin([abs(ms - 0.17 * 60000 / bpm) for ms in read])))     # the needle
        assert read == pytest.approx(ticks, abs=px_ms(bpm)), row
    (ruler,) = marks(picture, "ruler")
    assert ruler == pytest.approx((LEFT * W, (LEFT + WIDE) * W), abs=3)
    (triangle,) = marks(picture, "zero")
    assert ms_at(sum(triangle) / 2, bpm) == pytest.approx(0, abs=px_ms(bpm))


def test_the_needle_is_the_boldest_mark_and_alone_stands_above_the_ticks(ctx):
    picture = seen(ctx, 120, 16.17)                             # 85 ms: between the ticks at 50 and 100
    assert len(marks(picture, "needle")) == 1
    widths = {round(ms_at((a + b) / 2, 120)): b - a for a, b in marks(picture, "long")}
    assert widths[85] > widths[0] > widths[100] == widths[-100] >= 3        # the needle, 0, the ticks
    (triangle,) = marks(picture, "zero")
    assert triangle[1] - triangle[0] > widths[85]               # 0 is marked where the needle never goes


@pytest.mark.parametrize("bar", [3, 4, 7])
def test_one_box_per_beat_of_the_bar_the_one_the_needle_measures_from_lit(ctx, bar):
    slot = WIDE * W / bar
    row = int(ROWS["boxes"] * H)
    # as the beat falls, a little before and after it, 0.4 beats late, and past half way
    for beat, delay, lit in ((16.0, 0, 16), (15.8, 0, 16), (16.3, 0, 16), (16.0, 200, 16), (16.6, 0, 17), (17.0, 0, 17),
                             (18.0, 0, 18), (19.0, 0, 19)):
        picture = seen(ctx, 120, beat, delay=delay, bar=bar)
        centres = [picture[row, int(LEFT * W + (i + 0.5) * slot), 0] for i in range(bar)]
        assert centres == [1.0 if i == lit % bar else 0.0 for i in range(bar)], (beat, delay)
        for i in range(bar):                                    # every box has its frame, dark between
            assert picture[row, int(LEFT * W + (i + 0.1) * slot) + 1, 0] == 1.0, i
            assert picture[row, int(LEFT * W + i * slot) + 1, 0] == 0.0, i


def test_it_is_black_and_white_and_opaque(ctx):
    picture = seen(ctx)
    assert set(np.unique(picture[..., :3])) == {0.0, 1.0}
    np.testing.assert_array_equal(picture[..., 3], 1.0)


def test_the_add_menu_lists_it_under_sources(ctx):
    with Host((8, 6), ctx=ctx) as host:
        host.load_patch(CARD)
        shown = node_graph.describe(host)
    sources = next(g for g in shown["menu"] if g["label"] == "Sources")
    assert [i["label"] for i in sources["items"] if i.get("module") == "timing_card"] == ["Timing card"]
