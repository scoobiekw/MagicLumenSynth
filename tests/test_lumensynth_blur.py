"""The Blur module (scoobiekw/MagicLumenSynth#589), through the headless Host: an Effect that
softens its picture by a Gaussian, run at half size (its passes draw into targets of "scale" 2),
and at Amount 0 at rest (manifest "rests"): no pass at all. It stands in for Resolume's Kaleido FX
Fast Blur after the performance instrument's Kaleidoscopes.

Expected values come from what a blur is: it keeps the picture's light (a normalised kernel), a
flat picture stays flat, a sharp edge spreads symmetrically about where it was, more for more
Amount, and by the same share of the frame at any canvas size."""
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
from lumensynth.manifest import load_manifest  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def render(ctx, size=(96, 64), source="markers", source_params=None, **params):
    """(the source's output, the Blur's), top row first, `params` set in the patch."""
    with Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch({"format": 3,
                      "instances": [{"id": "src", "module": source, "params": source_params or {}},
                                    {"id": "fx", "module": "blur", "params": params}],
                      "wires": [{"from": ["src", "picture"], "to": ["fx", "picture"]}]})
        h.set_time(1.0)
        h.run_frame()
        assert not h.graph.errors
        return h.read_output("src").astype(np.float64), h.read_output("fx").astype(np.float64)


def edge(ctx, size, amount):
    """A white half (left) beside black, blurred: the row through the middle."""
    _, out = render(ctx, size, "swatch", {"r": 1.0, "g": 1.0, "b": 1.0, "split": True}, amount=amount)
    return out[size[1] // 2, :, 0]


def test_its_passes_run_at_half_size_and_amount_0_rests_it():
    m = load_manifest(os.path.join(MODULES_DIR, "blur"))
    assert [p.scale for p in m.prepasses] == [2, 4, 2, 2, 4, 4]
    assert m.mix and m.rests == "amount"


@pytest.mark.parametrize("amount", [0.7, 1.0])
def test_it_keeps_the_pictures_light(ctx, amount):
    src, out = render(ctx, (192, 128), amount=amount)
    assert out[..., :3].mean() == pytest.approx(src[..., :3].mean(), rel=0.01)
    assert np.abs(out - src).max() > 0.1                                # blurred: its edges moved


def test_a_flat_picture_stays_flat(ctx):
    _, out = render(ctx, source="swatch", source_params={"r": 0.3, "g": 0.6, "b": 0.9}, amount=1.0)
    assert np.allclose(out[..., :3], out[0, 0, :3], atol=2e-3)


def test_a_sharp_edge_spreads_symmetrically_and_more_for_more_amount(ctx):
    w = 512
    widths = []
    for amount in (0.4, 0.7, 1.0):
        row = edge(ctx, (w, 256), amount)
        mid = w // 2
        assert row[mid - 1] + row[mid] == pytest.approx(1.0, abs=0.02)    # half way across the edge
        assert row[mid - 6] + row[mid + 5] == pytest.approx(1.0, abs=0.02)  # mirrored about it
        widths.append(int(((row > 0.02) & (row < 0.98)).sum()))           # the soft band's width
    assert widths[0] < widths[1] < widths[2]


def test_it_blurs_by_the_same_share_of_the_frame_at_any_size(ctx):
    small, large = edge(ctx, (256, 128), 1.0), edge(ctx, (512, 256), 1.0)
    band = [((r > 0.05) & (r < 0.95)).sum() / len(r) for r in (small, large)]
    assert band[0] == pytest.approx(band[1], abs=0.02)


def test_a_little_amount_keeps_the_picture_sharp_until_the_blur_shows(ctx):
    """Halving and growing back would soften even the least blur: under SHARP_UNDER px of sigma
    the picture itself shows through, all of it at the least."""
    src, out = render(ctx, amount=0.02)
    assert np.allclose(out, src, atol=1e-3)


def test_at_mix_0_it_passes_through_and_unplugged_it_is_transparent(ctx):
    src, out = render(ctx, amount=1.0, mix=0.0)
    assert np.array_equal(out, src)
    with Host((16, 12), ctx=ctx) as h:
        h.load_patch({"format": 3, "instances": [{"id": "fx", "module": "blur", "params": {"amount": 1.0}}], "wires": []})
        h.set_time(1.0)
        h.run_frame()
        assert not h.read_output("fx").any()


@pytest.mark.parametrize("height, amounts", [(1080, (0.52, 0.54)), (256, (0.5, 0.51))])
def test_going_from_half_to_quarter_size_doesnt_jump(ctx, height, amounts):
    """Once the blur is wide (Amount over 0.5, sigma over 4 px) it blurs at quarter size, on a
    16th of the pixels: the same blur, so crossing over moves the edge no more than the step of
    Amount does. At 1080 px that is between 0.52 and 0.54; a small canvas stays at half size."""
    below, above = (edge(ctx, (256, height), a) for a in amounts)
    assert np.abs(above - below).max() < 0.05
