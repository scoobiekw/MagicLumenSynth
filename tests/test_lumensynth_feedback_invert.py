"""The Feedback's Invert and Contrast (scoobiekw/MagicLumenSynth#873) through the headless Host: the
two controls of a real video feedback loop (Crutchfield 1984, Table I), taken with the walks on
OKLCH lightness about mid-grey (L = 0.5), hue, chroma and alpha kept.

  Invert    a repeat's distance from mid-grey times 1 - 2 invert: at 1 every odd copy is the
            negative; in Trails its repeat is a beat of the master clock, and the loop turns over
            on each (the default 120 BPM puts beat b at b / 2 seconds)
  Contrast  the slope at mid-grey, contrast per repeat (per copy in Copies, per second in Trails):
            over 1, lightness's odds, l / (1 - l), to that power; under 1, the distance from
            mid-grey times it

At their defaults (0 and 1) a repeat isn't touched. The rig and pictures are
test_lumensynth_feedback_effect.py's (96 x 64 px); the swatch (tests/lumensynth_modules) is a flat
colour, with `split` in the canvas's left half only, the right transparent. They skip without an
OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.services import FeedbackService  # noqa: E402
from test_lumensynth_feedback_effect import BLACK  # noqa: E402
from test_lumensynth_feedback_effect import GREY  # noqa: E402
from test_lumensynth_feedback_effect import M1  # noqa: E402
from test_lumensynth_feedback_effect import M2  # noqa: E402
from test_lumensynth_feedback_effect import H  # noqa: E402
from test_lumensynth_feedback_effect import Rig  # noqa: E402
from test_lumensynth_feedback_effect import W  # noqa: E402
from test_lumensynth_feedback_effect import decode  # noqa: E402
from test_lumensynth_feedback_effect import flat  # noqa: E402
from test_lumensynth_feedback_effect import halves  # noqa: E402
from test_lumensynth_feedback_effect import oklch  # noqa: E402
from test_lumensynth_feedback_effect import square  # noqa: E402

LEFT, RIGHT = (H // 2, W // 4), (H // 2, 3 * W // 4)         # a pixel in each half of the canvas
GREY_L = 0.59987                        # OKLab lightness of sRGB 128: the cube root of its linear 0.21586


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def lightness(px):
    """OKLab lightness of a linear sRGB pixel."""
    return float((M2 @ np.cbrt(M1 @ np.asarray(px[:3], dtype=float)))[0])


def negative(colour):
    """Linear sRGB with its OKLab lightness L as 1 - L, hue and chroma kept."""
    lab = M2 @ np.cbrt(M1 @ np.asarray(colour, dtype=float))
    lab[0] = 1 - lab[0]
    return np.linalg.inv(M1) @ (np.linalg.inv(M2) @ lab) ** 3


def swatch(colour, alpha=1.0, split=False):
    r, g, b = colour
    return {"id": "sw1", "module": "swatch", "params": {"r": r, "g": g, "b": b, "a": alpha, "split": split}}


def curved(level, power):
    """A lightness whose odds, l / (1 - l), are raised to `power`."""
    return 1 / (1 + ((1 - level) / level) ** power)


def copies(ctx, colour, n, **params):
    """The lightness of copies 1 .. n of a flat colour: Add sums the picture and its copies in
    place, so copy k is what `copies` = k adds to `copies` = k - 1."""
    sums = []
    for k in range(1, n + 1):
        with Rig(ctx, extra=[swatch(colour)], feed=("sw1", "picture"), repeat="copies", copies=k, decay=0,
                 combine="add", **params) as r:
            r.frame()
            if not sums:
                sums.append(r.loop()[LEFT][:3].astype(float))
            sums.append(r.picture()[LEFT][:3].astype(float))
    return [lightness(b - a) for a, b in zip(sums, sums[1:])]


def trail(r, picture, seconds, fps):
    """Let `picture` into r's Trails for one frame, then black (Max: nothing more enters), and run
    `seconds` on: the lightness of the loop's centre."""
    r.frame(picture, 1 / fps)
    return on(r, seconds, fps)


def on(r, seconds, fps):
    for _ in range(round(seconds * fps)):
        r.frame(flat(BLACK), 1 / fps)
    return lightness(r.loop()[H // 2, W // 2])


def tempo(r, bpm):
    """Set the master clock's tempo from here on: the beat carries on from where it is."""
    assert r.host.clock.tap.set_tempo(r.host.time, bpm)


# -- the module ---------------------------------------------------------------------------------

def test_they_are_two_of_its_colour_controls_and_off_at_their_defaults():
    m = load_manifest(MODULES_DIR / "feedback")
    invert, contrast = m.parameter("invert"), m.parameter("contrast")
    assert (invert.type, tuple(invert.range), invert.default) == ("float", (0, 1), 0)
    assert (contrast.type, tuple(contrast.range), contrast.default, contrast.curve) == ("float", (0.25, 4), 1, "log")
    assert invert.group == contrast.group == m.parameter("hue_walk").group
    assert not invert.field and not contrast.field


def test_at_the_defaults_a_copy_is_the_picture_bit_for_bit(ctx):
    with Rig(ctx, repeat="copies", copies=1, decay=0, combine="add") as r:
        picture = square(30, 20, 12, (204, 77, 51), (20, 90, 160))
        picture[40:, :, :3] = np.linspace(0, 255, W)[None, :, None]         # greys, black to white
        r.frame(picture)
        entered = r.loop()[..., :3]
        assert entered.max() > 0.9 and np.array_equal(r.picture()[..., :3], 2 * entered)    # no trip through OKLab


# -- Invert, in Copies ----------------------------------------------------------------------------

@pytest.mark.parametrize("colour", [(1, 1, 1), (0, 0, 0), (0.5, 0.5, 0.5), (0.6, 0.45, 0.35), (0.3, 0.45, 0.6)],
                         ids=["white", "black", "grey", "tan", "steel"])
def test_copy_1_is_the_negative_of_the_picture_and_copy_2_the_picture_again(ctx, colour):
    # the colour fills the left half; half a canvas on (Wrap), copy 1 lies alone on the transparent
    # right, and copy 2 comes back round under the picture (Add: twice the picture, if it is the same)
    linear = decode(colour)
    with Rig(ctx, extra=[swatch(colour, split=True)], feed=("sw1", "picture"), repeat="copies", copies=1, decay=0,
             invert=1, offset_x=0.5, edge="wrap", combine="add") as r:
        r.frame()
        first = r.picture()
        assert first[RIGHT][:3] == pytest.approx(negative(linear), abs=0.004) and first[RIGHT][3] == 1
        assert first[LEFT][:3] == pytest.approx(linear, abs=0.004)          # the transparent half's copy: nothing
        r.set(copies=2)
        r.frame(dt=10)
        assert r.picture()[LEFT][:3] == pytest.approx(2 * linear, abs=0.004)
    if any(c != colour[0] for c in colour):             # a colour keeps its hue and chroma, light for dark
        (l0, c0, h0), (l1, c1, h1) = oklch(linear), oklch(first[RIGHT][:3])
        assert (l1, c1, h1) == pytest.approx((1 - l0, c0, h0), abs=0.005, rel=0.02)


def test_the_negative_these_tests_expect_is_a_greys_worked_by_hand():
    # sRGB 128 is 0.21586 linear, lightness 0.59987; its negative 0.40013, which is 0.06406 linear
    assert negative(decode(np.array(GREY) / 255)) == pytest.approx([0.06406] * 3, abs=1e-5)


def test_the_negative_keeps_alpha_and_leaves_what_is_transparent(ctx):
    colour = (0.6, 0.45, 0.35)
    with Rig(ctx, extra=[swatch(colour, alpha=0.5, split=True)], feed=("sw1", "picture"), repeat="copies", copies=1,
             decay=0, invert=1, offset_x=0.5, edge="wrap", combine="over") as r:
        r.frame()
        copy, picture = r.picture()[RIGHT], r.picture()[LEFT]
        assert copy[3] == pytest.approx(0.5, abs=0.002)
        assert copy[:3] == pytest.approx(0.5 * negative(decode(colour)), abs=0.004)     # premultiplied
        assert picture == pytest.approx([*(0.5 * decode(colour)), 0.5], abs=0.004)


@pytest.mark.parametrize("invert", [0.25, 0.5, 0.75])
def test_invert_is_how_much_of_each_copy_is_the_negative_of_the_one_before(ctx, invert):
    grey = copies(ctx, (128 / 255,) * 3, 3, invert=invert)
    share = 1 - 2 * invert                              # of the distance from mid-grey: -0.5 is half a negative
    assert grey == pytest.approx([0.5 + (GREY_L - 0.5) * share ** k for k in (1, 2, 3)], abs=0.003)


# -- Contrast, in Copies --------------------------------------------------------------------------

@pytest.mark.parametrize("colour, level", [((128 / 255,) * 3, GREY_L), ((64 / 255,) * 3, 0.37149)], ids=["light", "dark"])
def test_contrast_moves_each_copy_further_from_mid_grey(ctx, colour, level):
    got = copies(ctx, colour, 3, contrast=2)
    assert got == pytest.approx([curved(level, 2 ** k) for k in (1, 2, 3)], abs=0.004)
    away = [abs(v - 0.5) for v in (level, *got)]
    assert all(b > a + 0.03 for a, b in zip(away, away[1:]))


@pytest.mark.parametrize("colour, level", [((128 / 255,) * 3, GREY_L), ((0, 0, 0), 0), ((1, 1, 1), 1)],
                         ids=["grey", "black", "white"])
def test_contrast_under_1_brings_each_copy_nearer_mid_grey_black_and_white_too(ctx, colour, level):
    # by the distance from mid-grey, not the odds, whose curve would leave black and white where
    # they are and lift what is next to them (a camera's noise) away from them
    got = copies(ctx, colour, 2, contrast=0.5)
    assert got == pytest.approx([0.5 + (level - 0.5) * 0.5, 0.5 + (level - 0.5) * 0.25], abs=0.003)


@pytest.mark.parametrize("off", [{"contrast": 1.01}, {"contrast": 0.99}, {"invert": 0.01}], ids=str)
def test_a_hair_off_their_defaults_they_dont_hold_a_copy_to_white(ctx, off):
    # a white a lightness walk has taken to 1.2, as Add's and Auto gain's Trails go over white: a
    # fader leaving its default mustn't cut that to 1 at once
    assert copies(ctx, (1, 1, 1), 1, lightness_walk=0.2, **off)[0] == pytest.approx(1.2, abs=0.02)


def test_contrast_brings_what_is_over_white_toward_white(ctx):
    # a white the lightness walk takes to 1.2 and 1.4: its distance over 1 divided by 2, then by 4
    assert copies(ctx, (1, 1, 1), 2, lightness_walk=0.2, contrast=2) == pytest.approx([1.1, 1.1], abs=0.02)


def test_the_most_contrast_on_the_most_copies_stays_in_range(ctx):
    with Rig(ctx, repeat="copies", copies=32, decay=0.02, contrast=4, invert=1, zoom=1.05, combine="add") as r:
        picture = flat(GREY)
        picture[:, :, :3] = np.linspace(0, 255, W)[None, :, None]
        r.frame(picture)
        shown = r.picture()[..., :3]
        assert np.isfinite(shown).all() and shown.min() >= 0 and shown.max() < 33      # 32 copies of at most white


# -- Invert in Trails: per beat of the master clock, at any frame rate -------------------------------

@pytest.mark.parametrize("fps", [30, 60])
@pytest.mark.parametrize("bpm", [120, 90])
@pytest.mark.parametrize("space", ["plane", "log_polar"])
def test_trails_turn_negative_and_back_beat_by_beat_at_any_tempo_and_frame_rate(ctx, fps, bpm, space):
    beat = 60 / bpm
    with Rig(ctx, decay=0, invert=1, space=space) as r:
        tempo(r, bpm)
        assert trail(r, flat(GREY), beat / 2, fps) == pytest.approx(GREY_L, abs=0.004)     # half a beat: as it entered
        assert on(r, beat, fps) == pytest.approx(1 - GREY_L, abs=0.004)                    # past beat 1: the negative
        shown = r.picture()[H // 2 + 9, W // 2 + 14]    # off the pivot: in Log-polar, through its spiral
        assert lightness(shown) == pytest.approx(1 - GREY_L, abs=0.004)                    # what is shown turns with the loop
        assert on(r, beat, fps) == pytest.approx(GREY_L, abs=0.004)                        # past beat 2: the picture again


def test_the_turns_follow_a_change_of_tempo(ctx):
    with Rig(ctx, decay=0, invert=1) as r:              # 120 BPM: beat 1 would come at 0.5 s
        assert trail(r, flat(GREY), 0.2, 30) == pytest.approx(GREY_L, abs=0.004)
        tempo(r, 60)                                    # at 0.233 s, beat 0.47: beat 1 now comes at 0.767 s
        assert on(r, 0.4, 30) == pytest.approx(GREY_L, abs=0.004)           # 0.633 s: not yet
        assert on(r, 0.3, 30) == pytest.approx(1 - GREY_L, abs=0.004)       # 0.933 s


@pytest.mark.parametrize("fps", [30, 60])
@pytest.mark.parametrize("bpm", [120, 90])
@pytest.mark.parametrize("invert, share", [(0.25, 0.5 ** 1.5), (0.75, -0.5 ** 1.5)], ids=["a quarter", "three quarters"])
def test_a_part_negative_takes_as_much_in_a_beat_at_any_tempo_and_frame_rate(ctx, fps, bpm, invert, share):
    # |1 - 2 invert| = 0.5 of the distance from mid-grey is left after each beat; past a half it has turned
    with Rig(ctx, decay=0, invert=invert) as r:
        tempo(r, bpm)
        assert trail(r, flat(GREY), 1.5 * 60 / bpm, fps) == pytest.approx(0.5 + (GREY_L - 0.5) * share, abs=0.004)


def test_nothing_turns_or_greys_while_the_clock_stands_still(ctx):
    with Rig(ctx, decay=0, invert=0.75) as r:
        level = trail(r, flat(GREY), 0.2, 30)           # 0.4 of a beat
        assert level == pytest.approx(0.5 + (GREY_L - 0.5) * 0.5 ** 0.4, abs=0.004)
        r.host.clock.held = True
        assert on(r, 2, 30) == pytest.approx(level, abs=1e-4)               # four beats' time: the loop as it was
        r.host.clock.held = False                       # it carries on from the beat it was held at
        assert on(r, 0.4, 30) == pytest.approx(0.5 - (GREY_L - 0.5) * 0.5 ** 1.2, abs=0.004)   # 1.2 beats in all, one turn


def test_a_frozen_loop_doesnt_turn_nor_for_the_beats_it_missed(ctx):
    with Rig(ctx, decay=0, invert=1) as r:              # 120 BPM: a beat every half second
        assert trail(r, flat(GREY), 0.2, 30) == pytest.approx(GREY_L, abs=0.004)
        r.set(freeze=1)
        assert on(r, 1.5, 30) == pytest.approx(GREY_L, abs=0.004)           # three beats held: not a turn
        r.set(freeze=1)
        assert on(r, 0.1, 30) == pytest.approx(GREY_L, abs=0.004)           # let go at beat 3.67: none made up
        assert on(r, 0.2, 30) == pytest.approx(1 - GREY_L, abs=0.004)       # beat 4 turns it
        r.set(reset=1)
        r.frame(flat(GREY), 1 / 30)                     # cleared, and the picture let in again
        assert on(r, 0.2, 30) == pytest.approx(GREY_L, abs=0.004)           # beat 4.53
        assert on(r, 0.3, 30) == pytest.approx(1 - GREY_L, abs=0.004)       # beat 5 turns what Reset let in


def test_with_on_the_beat_the_picture_enters_as_it_is_over_echoes_that_have_just_turned(ctx):
    # the entry key lets in only the grey half; Over: it lies on the loop
    with Rig(ctx, decay=0, invert=1, on_beat=True, entry_threshold=0.1, combine="over") as r:
        r.frame(halves(GREY, BLACK), 1 / 30)            # the first frame lets the left half in
        for _ in range(20):                             # to 0.7 s: beat 1 turned it, and let the right half in
            r.frame(halves(BLACK, GREY), 1 / 30)
        loop = r.loop()
        assert lightness(loop[LEFT]) == pytest.approx(1 - GREY_L, abs=0.004)    # the echo, a beat old: negative
        assert lightness(loop[RIGHT]) == pytest.approx(GREY_L, abs=0.004)       # what the beat let in: as it is
        for _ in range(15):                             # to 1.2 s: beat 2
            r.frame(halves(BLACK, GREY), 1 / 30)
        assert lightness(r.loop()[LEFT]) == pytest.approx(GREY_L, abs=0.004)    # two beats old: itself again


# -- Contrast in Trails: per second, at any frame rate ----------------------------------------------

@pytest.mark.parametrize("fps", [30, 60])
def test_contrast_curves_trails_as_much_in_a_second_at_any_frame_rate(ctx, fps):
    # the loop's half floats lose a little each frame, so more at 60 fps, as the lightness walk does:
    # 0.828 and 0.822 at 2 s here, of 0.835
    with Rig(ctx, decay=0, contrast=2) as r:
        assert trail(r, flat(GREY), 1, fps) == pytest.approx(curved(GREY_L, 2), abs=0.01)
        assert on(r, 1, fps) == pytest.approx(curved(GREY_L, 4), abs=0.02)


# -- with Auto gain -------------------------------------------------------------------------------

@pytest.mark.parametrize("fps", [30, 60])
def test_a_loop_with_invert_contrast_and_auto_gain_stays_bounded(ctx, fps):
    with Rig(ctx, auto_gain=True, invert=1, contrast=2, zoom=1.05, blur=0.005) as r:    # 120 BPM: two turns a second
        service = next(s for s in r.host.graph.instances["fb1"].services if isinstance(s, FeedbackService))
        means, gains = [], []
        for _ in range(20 * fps):
            r.frame(square(48, 32, 16), 1 / fps)
            loop = r.loop()
            assert np.isfinite(loop).all() and np.abs(loop).max() < 4
            means.append(float(np.mean(loop[..., :3] @ (0.2126, 0.7152, 0.0722))))
            gains.append(service.gain)
        means = np.array(means[2 * fps:])               # once it has turned twice
        assert 0.03 < means.min() and means.max() < 0.85                    # never black, never blown out
        late = means[-6 * fps:]                         # steered: each second about the target, 0.35 ...
        assert late.reshape(-1, fps).mean(axis=1) == pytest.approx(0.35, abs=0.15)
        assert late.max() - late.min() > 0.1            # ... and still turning, light and dark
        assert 0.5 <= min(gains) and max(gains) <= 2


# -- saving, Presets and OSC ----------------------------------------------------------------------

def test_they_survive_osc_a_save_and_presets(ctx, tmp_path):
    set_ = {"invert": 0.7, "contrast": 2.5}
    with Rig(ctx, folder=tmp_path) as r:
        def now():
            v = r.host.graph.instances["fb1"].values.now()
            return {k: v[k] for k in set_}
        r.set(**set_)
        r.frame(dt=10)
        assert now() == pytest.approx(set_)
        saved = r.host.patch()
        r.host.save_preset("fb1", "mine")
        r.set(invert=0, contrast=1)
        r.host.recall_preset("fb1", "mine")
        r.frame(dt=10)
        assert now() == pytest.approx(set_)
        r.host.load_patch(saved)
        assert now() == pytest.approx(set_)
