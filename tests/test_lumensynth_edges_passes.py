"""The Edges effect's multi-pass methods (scoobiekw/MagicLumenSynth#292) through the headless Host:
Flow DoG (lines steered along the picture's edge flow), Canny (one-pixel lines with hysteresis) and
Paint (an anisotropic Kuwahara filter before the edges are found, shown with Behind: Painted), with
Steady on each, and their passes run only when they are used.

The rig and pictures are test_lumensynth_edges_effect.py's. They skip without an OpenGL 3.3 context."""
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
from test_lumensynth_edges_effect import BLACK  # noqa: E402
from test_lumensynth_edges_effect import SQUARE  # noqa: E402
from test_lumensynth_edges_effect import H  # noqa: E402
from test_lumensynth_edges_effect import Rig  # noqa: E402
from test_lumensynth_edges_effect import W  # noqa: E402
from test_lumensynth_edges_effect import runs  # noqa: E402
from test_lumensynth_feedback_effect import flat  # noqa: E402
from test_lumensynth_feedback_effect import square  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def noisy(picture, amount, seed):
    rng = np.random.default_rng(seed)
    out = picture.copy()
    out[..., :3] = np.clip(out[..., :3].astype(int) + rng.integers(-amount, amount + 1, (H, W, 1)), 0, 255)
    return out


def pre_runs(r):
    return r.host.graph.pre_runs.get("edges1", 0)


# -- the module ---------------------------------------------------------------------------------

def test_it_offers_flow_dog_canny_and_paint():
    m = load_manifest(MODULES_DIR / "edges")
    assert m.parameter("operator").choices == ("sobel", "dog", "flow_dog", "canny")
    assert m.parameter("behind").choices == ("transparent", "black", "input", "painted")
    paint = m.parameter("paint")
    assert (paint.range, paint.default, paint.unit) == ((0, 16), 0, "px")
    for pid in ("operator", "paint"):
        assert "ms" in m.parameter(pid).tip                    # what they cost


@pytest.mark.parametrize("operator", ["flow_dog", "canny"])
def test_each_new_operator_draws_lines_on_the_squares_edges_and_nowhere_else(ctx, operator):
    with Rig(ctx, operator=operator, steady=0) as r:
        r.frame(SQUARE)
        lines = r.lines()
        row = lines[H // 2]
        assert row[29:35].max() > 0.9 and row[61:67].max() > 0.9       # its left and right edges
        assert lines[H // 2 - 4:H // 2 + 4, 40:56].max() < 0.05         # not inside it
        assert lines[:, :24].max() < 0.05 and lines[:4].max() < 0.05    # nor on the black round it
        assert lines[13:19, W // 2].max() > 0.9                         # its top edge


def test_the_passes_run_only_for_what_uses_them(ctx):
    with Rig(ctx, glow=0, operator="sobel", steady=0) as r:
        r.frame(SQUARE)
        before = pre_runs(r)
        r.frame(SQUARE)
        assert pre_runs(r) == before + 1                                # Sobel, no Paint: found.frag alone
        assert set(r.host.graph.instances["edges1"].targets) == {"found"}      # and no memory for the others
        for change in ({"operator": "flow_dog"}, {"operator": "canny"}, {"operator": "dog", "paint": 4}):
            r.set(**change)
            before = pre_runs(r)
            r.frame(SQUARE, dt=1)
            assert pre_runs(r) > before + 1, change
        r.set(paint=0)
        r.frame(SQUARE, dt=1)
        before = pre_runs(r)
        r.frame(SQUARE)
        assert pre_runs(r) == before + 1


# -- Canny --------------------------------------------------------------------------------------

@pytest.mark.parametrize("width", [1, 6])
def test_cannys_lines_are_one_pixel_wide_at_any_width(ctx, width):
    with Rig(ctx, operator="canny", width=width, steady=0, softness=0) as r:
        r.frame(SQUARE)
        assert int((r.lines()[H // 2, 16:48] > 0.5).sum()) == 1         # across the left edge
        assert int((r.lines()[16:48, W // 2] > 0.5).sum()) == 0          # inside, down the middle: none
        assert int((r.lines()[4:30, W // 2] > 0.5).sum()) == 1           # across the top edge


def joined():
    """A white block (strong edges) with a grey one (weak edges) running on from its right side."""
    f = flat(BLACK)
    f[24:44, 8:44] = (255, 255, 255, 255)
    f[24:44, 44:84] = (90, 90, 90, 255)
    return f


def alone():
    """The grey block on its own."""
    f = flat(BLACK)
    f[24:44, 44:84] = (90, 90, 90, 255)
    return f


def test_canny_keeps_a_weak_edge_only_where_it_joins_a_strong_one(ctx):
    with Rig(ctx, operator="canny", threshold=0.5, steady=0, softness=0) as r:
        r.frame(joined())
        top = r.lines()[20:28, 48:64].max(axis=0)                       # along the grey block's top edge
        assert top.min() > 0.5                                          # kept: it runs on from the white's
        r.frame(alone())
        assert r.lines().max() < 0.05                                   # on its own: too weak


# -- Flow DoG -----------------------------------------------------------------------------------

def test_flow_dogs_lines_are_more_continuous_than_dogs_on_a_noisy_picture(ctx):
    edge = square(W // 2, H // 2, 40, (150, 150, 150), (70, 70, 70))
    segments = {}
    for operator in ("dog", "flow_dog"):
        broken = []
        for seed in range(4):
            with Rig(ctx, operator=operator, threshold=0.35, steady=0, width=2) as r:
                r.frame(noisy(edge, 45, seed))
                column = r.lines()[H // 2 - 18:H // 2 + 18, W // 2 - 23:W // 2 - 17].max(axis=1)    # its left edge
                broken.append(runs(column))
        segments[operator] = sum(broken)
    assert segments["flow_dog"] <= segments["dog"] / 2                  # (about 9 against 28)


# -- Paint --------------------------------------------------------------------------------------

def textured():
    """Dark grey on the left, light grey on the right, both noisy."""
    f = flat((60, 60, 60))
    f[:, W // 2:] = (200, 200, 200, 255)
    return noisy(f, 30, 5)


def test_paint_flattens_texture_but_keeps_a_strong_edge_sharp(ctx):
    with Rig(ctx, glow=0, behind="painted", threshold=1, softness=0, steady=0, paint=4) as r:
        r.frame(textured())
        r.frame(textured())
        painted = r.picture()[..., 0]
        r.set(paint=0, behind="input")
        r.frame(textured(), dt=1)
        raw = r.picture()[..., 0]
    left, right = (slice(8, H - 8), slice(8, W // 2 - 8)), (slice(8, H - 8), slice(W // 2 + 8, W - 8))
    for area in (left, right):
        assert painted[area].std() < raw[area].std() / 2               # the texture flattened
    row = painted[H // 2]
    assert row[W // 2 - 3] < 0.15 and row[W // 2 + 2] > 0.4            # the edge still a step: within 4 px


def test_paint_0_changes_nothing_and_painted_is_then_the_input(ctx):
    with Rig(ctx, behind="input", steady=0) as r:
        r.frame(textured())
        with_input = r.picture().copy()
        r.set(behind="painted")
        r.frame()
        assert np.array_equal(r.picture(), with_input)


def test_the_edges_are_found_on_the_painted_picture(ctx):
    lit = []
    for paint in (0, 4):
        with Rig(ctx, paint=paint, steady=0, threshold=0.2) as r:
            r.frame(noisy(square(W // 2, H // 2, 32, (128, 128, 128)), 60, 1))
            lit.append(int((r.lines()[H // 2 - 8:H // 2 + 8, 40:56] > 0.5).sum()))   # inside the square
    assert lit[0] > 20 and lit[1] < lit[0] / 4


# -- Steady -------------------------------------------------------------------------------------

def shimmer(ctx, steady, **params):
    rng_seeds = range(30)
    with Rig(ctx, steady=steady, **params) as r:
        changes, last = [], None
        for seed in rng_seeds:
            r.frame(noisy(SQUARE, 60, seed))
            lines = r.lines().copy()
            if last is not None:
                changes.append(np.abs(lines - last).mean())
            last = lines
        return float(np.mean(changes[5:]))


@pytest.mark.parametrize("params", [{"operator": "flow_dog"}, {"operator": "canny"}, {"paint": 3}])
def test_steady_cuts_the_shimmer_on_every_operator(ctx, params):
    off, on = shimmer(ctx, 0, **params), shimmer(ctx, 1, **params)
    assert off > 0.002
    assert on < off / 2


# -- saving -------------------------------------------------------------------------------------

def test_the_new_parameters_survive_a_save_and_osc(ctx, tmp_path):
    with Rig(ctx, folder=tmp_path) as r:
        r.set(operator="canny", paint=5.0, behind="painted")
        r.frame(dt=10)
        saved = r.host.patch()
        r.set(operator="sobel", paint=0, behind="black")
        r.host.load_patch(saved)
        v = r.host.graph.instances["edges1"].values.now()
        assert (v["operator"], v["paint"], v["behind"]) == ("canny", 5.0, "painted")


def test_only_one_pass_compiles_the_operators():
    """They take seconds to compile the first time a patch opens: every other pass reads found.frag's lines."""
    m = load_manifest(MODULES_DIR / "edges")
    assert [p.target for p in m.prepasses if "void edge_line(" in p.fragment] == ["found"]
    assert "void edge_line(" not in m.fragment
