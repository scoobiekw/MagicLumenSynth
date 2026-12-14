"""The Delay's Spectrum mode (scoobiekw/MagicLumenSynth#296) through the headless Host: Taps
copies spread evenly from now back to Delay, each tinted a hue evenly round OKLCH, the tints
weighted to sum to white, so a still picture comes out as it went in and a moving one splits
into a rainbow trail. Hue turn spins the tints; Regeneration and Freeze work as in All.

The rig and pictures are test_lumensynth_delay_effect.py's (48 x 32 px, 60 fps). They skip
without an OpenGL 3.3 context."""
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
from test_lumensynth_delay_effect import BLACK  # noqa: E402
from test_lumensynth_delay_effect import WHITE  # noqa: E402
from test_lumensynth_delay_effect import H  # noqa: E402
from test_lumensynth_delay_effect import Rig  # noqa: E402
from test_lumensynth_delay_effect import W  # noqa: E402
from test_lumensynth_delay_effect import decode  # noqa: E402
from test_lumensynth_delay_effect import flat  # noqa: E402
from test_lumensynth_feedback_effect import oklch  # noqa: E402

SPECTRUM = {"mode": "spectrum", "unit": "frames"}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def bar(x, background=BLACK):
    """A white bar one px wide at column x, top to bottom."""
    f = flat(background)
    if 0 <= x < W:
        f[:, x] = (*WHITE, 255)
    return f


def test_its_controls_are_shown_only_in_spectrum_and_the_rgb_delays_only_in_rgb():
    m = load_manifest(MODULES_DIR / "delay")
    assert m.parameter("mode").choices == ("all", "rgb", "spectrum")
    taps, turn = m.parameter("taps"), m.parameter("hue_turn")
    assert (tuple(taps.range), taps.default, taps.whole) == ((3, 16), 7, True)
    assert (tuple(turn.range), turn.default, turn.unit) == ((-180, 180), 0, "°")
    assert {taps.shown_by, turn.shown_by} == {("mode", ("spectrum",))}
    assert {m.parameter(f"delay_{c}").shown_by for c in ("red", "green", "blue")} == {("mode", ("rgb",))}


@pytest.mark.parametrize("taps, turn", [(3, 0), (7, 0), (7, 77), (16, -150)])
def test_a_still_picture_comes_out_as_it_went_in(ctx, taps, turn):
    colour = (200, 90, 40)
    with Rig(ctx, **SPECTRUM, delay=20, taps=taps, hue_turn=turn) as r:
        for _ in range(30):
            r.frame(flat(colour))
        p = r.picture()
        assert p[..., :3] == pytest.approx(np.broadcast_to(decode(np.array(colour) / 255), p[..., :3].shape),
                                           abs=1 / 255)
        assert p[..., 3] == pytest.approx(1, abs=1 / 255)


def trail(ctx, taps=4, turn=0, delay=12, frames=30, **more):
    """Run a white bar one px right a frame; the picture's middle row, and where the bar is now."""
    with Rig(ctx, **SPECTRUM, delay=delay, taps=taps, hue_turn=turn, **more) as r:
        for k in range(frames):
            r.frame(bar(k))
        return r.picture()[H // 2], frames - 1


def hues(row, at, step, taps):
    """The OKLCH (lightness, chroma, hue) of each copy, from the bar now back."""
    return [oklch(row[at - j * step, :3]) for j in range(taps)]


def test_a_moving_bar_leaves_taps_copies_evenly_back_each_its_own_hue(ctx):
    row, at = trail(ctx, taps=4, delay=12)
    lit = [x for x in range(W) if row[x, :3].max() > 0.02]
    assert lit == [at - 12, at - 8, at - 4, at]                         # now, and 4, 8 and 12 frames ago
    copies = hues(row, at, 4, 4)
    chroma = [c for _, c, _ in copies]
    assert max(chroma) == pytest.approx(min(chroma), rel=0.25)          # as vivid as each other
    steps = [(copies[j + 1][2] - copies[j][2]) % 360 for j in range(3)]
    assert steps == pytest.approx([90] * 3, abs=12) or steps == pytest.approx([270] * 3, abs=12)   # evenly round
    together = sum(row[x, :3] for x in lit)
    assert together == pytest.approx([1, 1, 1], abs=2 / 255)           # all of them: white


def test_hue_turn_spins_the_tints(ctx):
    plain, at = trail(ctx, taps=4)
    turned, _ = trail(ctx, taps=4, turn=90)
    a, b = hues(plain, at, 4, 4), hues(turned, at, 4, 4)
    assert (b[0][2] - a[0][2]) % 360 == pytest.approx(90, abs=12)
    assert not np.allclose(plain[at, :3], turned[at, :3], atol=0.02)


def test_a_wire_into_delay_sets_the_trail_per_pixel(ctx):
    # the swatch is white in the canvas's left half (luminance 1) and transparent in its right (0)
    swatch = {"id": "field1", "module": "swatch", "params": {"r": 1, "g": 1, "b": 1, "split": True}}
    with Rig(ctx, extra=[swatch], wires=[{"from": ["field1", "picture"], "to": ["dl1", "delay"]}],
             depth={"delay": 8}, **SPECTRUM, delay=0, taps=3) as r:
        for k in range(20):
            f = bar(k)
            f[:, W // 2 + k] = (*WHITE, 255)                            # a second bar, in the right half
            r.frame(f)
        row = r.picture()[H // 2]
        lit = [x for x in range(W) if row[x, :3].max() > 0.02]
        assert lit == [19 - 8, 19 - 4, 19, W // 2 + 19]                 # delay 8 on the left, 0 on the right
        assert row[W // 2 + 19, :3] == pytest.approx([1, 1, 1], abs=2 / 255)


def test_freeze_holds_and_scrubs_and_regeneration_repeats(ctx):
    with Rig(ctx, **SPECTRUM, delay=10, taps=5) as r:
        for _ in range(20):
            r.frame(flat((200, 90, 40)))
        r.set(freeze=1)
        for _ in range(10):
            r.frame(flat((30, 160, 220)))                              # not recorded
        assert r.picture()[H // 2, W // 2, :3] == pytest.approx(decode(np.array((200, 90, 40)) / 255), abs=1 / 255)
    plain, _ = trail(ctx, taps=3, delay=4, frames=30)
    echoed, _ = trail(ctx, taps=3, delay=4, frames=30, regeneration=0.9)
    lit = lambda row: sum(row[x, :3].max() > 0.02 for x in range(W))   # noqa: E731
    assert lit(echoed) > lit(plain) + 2                                 # the echoes come round again


def test_its_parameters_survive_osc_a_save_and_presets(ctx, tmp_path):
    set_ = {"mode": "spectrum", "taps": 11.0, "hue_turn": -45.0}
    with Rig(ctx, folder=tmp_path) as r:
        def now():
            v = r.host.graph.instances["dl1"].values.now()
            return {k: v[k] for k in set_}
        r.set(**set_)
        r.frame(dt=10)
        assert now() == set_
        saved = r.host.patch()
        r.host.save_preset("dl1", "mine")
        r.set(mode="all", taps=7, hue_turn=0)
        r.host.recall_preset("dl1", "mine")
        r.frame(dt=10)
        assert now() == set_
        r.host.load_patch(saved)
        assert now() == set_
