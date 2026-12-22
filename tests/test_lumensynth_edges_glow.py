"""The Edges effect's Glow (a halo round the lines, in their colour) and Vivid (the picture's own
colours raised to full brightness) through the headless Host.

The rig and pictures are test_lumensynth_edges_effect.py's. They skip without an OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from test_lumensynth_edges_effect import SQUARE  # noqa: E402
from test_lumensynth_edges_effect import H  # noqa: E402
from test_lumensynth_edges_effect import Rig  # noqa: E402
from test_lumensynth_edges_effect import W  # noqa: E402
from test_lumensynth_edges_effect import hue  # noqa: E402
from test_lumensynth_feedback_effect import square  # noqa: E402

MID = H // 2                            # a row across the square's left (x 32) and right (x 64) edges


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def drawn(ctx, picture=SQUARE, **params):
    """The picture and lines outputs: plain white lines without Glow, but for `params`."""
    with Rig(ctx, **{"steady": 0, "glow": 0, "colour_mode": "colour", **params}) as r:
        r.frame(picture)
        return r.picture().copy(), r.lines().copy()


def test_a_new_edges_glows_in_the_pictures_colours_at_full_brightness(ctx):
    with Rig(ctx, steady=0) as r:
        r.frame(square(W // 2, H // 2, 32, (20, 110, 30)))              # a dark green square on black
        lit = r.picture()[MID]
    assert lit[31:34, 1].max() > 0.95                                   # a bright line
    red, green, blue = lit[28, :3]                                      # and a green halo, 4 px out
    assert green > 0.05 and green > 3 * red and green > 3 * blue


def test_at_glow_0_its_passes_dont_run(ctx):
    with Rig(ctx, steady=0, glow=0) as r:
        r.frame(SQUARE)
        plain = r.picture().copy()
        inst = r.host.graph.instances["edges1"]
        assert set(inst.targets) == {"found"}
        assert plain[MID, 24, :3].max() == 0            # nothing 8 px out from the square's edge
        r.set(glow=2)
        r.frame(SQUARE, dt=1)
        assert set(inst.targets) == {"found", "glow_lines", "glow_x", "glow_y"}
        assert r.picture()[MID, 28, :3].min() > 0.05


def test_glow_lights_round_the_lines_and_leaves_the_lines_output_bare(ctx):
    plain, bare = drawn(ctx)
    lit, lines = drawn(ctx, glow=3, glow_radius=12)
    assert np.array_equal(lines, bare)
    assert (lit >= plain - 1e-3).all() and lit.max() <= 1.001           # it only adds light, never clips
    row = lit[MID, :, 0]
    assert row[28] > row[25] > row[22] > 0                              # fades out from the edge at x 32
    assert row[:18].max() < 0.01                                        # and is gone past its radius


def test_a_wider_radius_glows_further(ctx):
    near, far = (drawn(ctx, glow=3, glow_radius=r)[0][MID, 20, 0] for r in (4, 24))
    assert near < 0.001 < 0.02 < far


def test_a_little_glow_changes_the_picture_only_a_little(ctx):
    plain, _ = drawn(ctx)
    little, _ = drawn(ctx, glow=0.01)
    assert np.abs(little - plain).max() < 0.02                          # no jump as a fader leaves 0


def test_the_glow_takes_the_lines_colour(ctx):
    lit, _ = drawn(ctx, glow=3, color="#ff0000")
    r, g, b, _ = lit[MID, 28]
    assert r > 0.05 and g < 0.001 and b < 0.001


def test_a_transparent_glow_carries_alpha(ctx):
    lit, _ = drawn(ctx, glow=3, behind="transparent", color="#ff0000")
    assert lit[MID, 28, 3] > 0.05 and lit[MID, 2, 3] < 0.001
    assert (lit[..., :3].max(axis=2) <= lit[..., 3] + 1e-3).all()       # premultiplied


def test_vivid_brightens_a_dark_colours_lines_and_keeps_their_hue(ctx):
    dark = square(W // 2, H // 2, 32, (20, 110, 30))
    dull, vivid = (drawn(ctx, dark, colour_mode="input", vivid=v)[0][MID, 31:34, :3].max(axis=0) for v in (0, 1))
    assert dull.max() < 0.25 and vivid.max() > 0.95
    assert hue(vivid) == pytest.approx(hue(dull), abs=5)


def test_a_one_pixel_lines_wide_glow_falls_off_smoothly(ctx):
    half = np.zeros((H, W, 4), np.uint8)
    half[..., 3] = 255
    half[:, W // 2:, :3] = 255                          # one upright edge, so one line
    lit, lines = drawn(ctx, half, operator="canny", glow=5, glow_radius=40)
    at = int(lines[MID].argmax())
    falling = np.diff(lit[MID, at + 1:at + 36, 0])
    assert lit[MID, at + 1, 0] > 0.03 and (falling <= 1e-4).all()       # no combing between the taps
