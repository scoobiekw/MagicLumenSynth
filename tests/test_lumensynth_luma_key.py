"""The Luma key Effect, through the headless Host: it makes black, white or both of its picture
transparent (its Black and White toggles), by Threshold and Softness, for a source laid over others (the performance
instrument's A1, A2, B1 and B2). Its input is a Solid of a known grey, whose brightness, as the
Key reads it (Rec.709 luminance of the sRGB-encoded colour), is its hex value over 255. Expected
values are worked from the manifest's tips: black is keyed out wholly at or under threshold and
kept wholly from threshold + softness, linearly between; white the same down from white."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402

W, H = 8, 6


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def linear(byte):
    c = byte / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def keyed(ctx, grey, opacity=1.0, port=None, **params):
    """The key's output (one pixel: the picture is flat) of a Solid of grey `grey` (0..255)."""
    patch = {"format": 5,
             "instances": [{"id": "solid1", "module": "solid", "params": {"color": "#%02x%02x%02x" % ((grey,) * 3),
                                                                          "opacity": opacity}},
                           {"id": "fx", "module": "luma_key", "params": params}],
             "wires": [{"from": ["solid1", "picture"], "to": ["fx", "picture"]}]}
    with Host((W, H), ctx=ctx) as host:
        host.load_patch(patch)
        host.run_frame()
        out = host.read_output("fx", port)
    np.testing.assert_allclose(out, np.broadcast_to(out[0, 0], out.shape), atol=1e-6)
    return out[0, 0].astype(np.float64)


def test_a_new_luma_key_keys_black_out_and_keeps_the_rest(ctx):
    np.testing.assert_allclose(keyed(ctx, 0), [0, 0, 0, 0], atol=1e-4)
    g = linear(128)
    np.testing.assert_allclose(keyed(ctx, 128), [g, g, g, 1], atol=1e-3)
    np.testing.assert_allclose(keyed(ctx, 255), [1, 1, 1, 1], atol=1e-3)


@pytest.mark.parametrize("grey", [0, 20, 25])
def test_black_at_or_under_threshold_is_keyed_out_wholly(ctx, grey):
    """Threshold 0.1 is 25.5 / 255: 0, 20 and 25 are under it."""
    assert keyed(ctx, grey, threshold=0.1, softness=0.1)[3] == pytest.approx(0, abs=1e-4)


def test_between_threshold_and_threshold_plus_softness_black_is_partly_kept(ctx):
    """38 / 255 = 0.149: (0.149 - 0.1) / 0.1 = 0.49 kept, the picture premultiplied by it."""
    kept = (38 / 255 - 0.1) / 0.1
    g = linear(38)
    np.testing.assert_allclose(keyed(ctx, 38, threshold=0.1, softness=0.1),
                               [g * kept, g * kept, g * kept, kept], atol=2e-3)


def test_from_threshold_plus_softness_black_is_kept_wholly(ctx):
    assert keyed(ctx, 52, threshold=0.1, softness=0.1)[3] == pytest.approx(1, abs=1e-4)


def test_with_softness_0_black_keys_exactly_what_is_at_or_under_threshold(ctx):
    assert keyed(ctx, 25, threshold=0.1, softness=0)[3] == pytest.approx(0, abs=1e-4)
    assert keyed(ctx, 26, threshold=0.1, softness=0)[3] == pytest.approx(1, abs=1e-4)
    assert keyed(ctx, 0, threshold=0, softness=0)[3] == pytest.approx(0, abs=1e-4)
    assert keyed(ctx, 1, threshold=0, softness=0)[3] == pytest.approx(1, abs=1e-4)


def test_white_keys_the_bright_out_and_keeps_black(ctx):
    """White at threshold 0.1, softness 0.1: keyed out wholly from 0.9, kept wholly to 0.8."""
    assert keyed(ctx, 255, black=False, white=True, threshold=0.1, softness=0.1)[3] == pytest.approx(0, abs=1e-4)
    assert keyed(ctx, 235, black=False, white=True, threshold=0.1, softness=0.1)[3] == pytest.approx(0, abs=1e-4)
    kept = (0.9 - 217 / 255) / 0.1
    assert keyed(ctx, 217, black=False, white=True, threshold=0.1, softness=0.1)[3] == pytest.approx(kept, abs=2e-3)
    assert keyed(ctx, 200, black=False, white=True, threshold=0.1, softness=0.1)[3] == pytest.approx(1, abs=1e-4)
    np.testing.assert_allclose(keyed(ctx, 0, black=False, white=True), [0, 0, 0, 1], atol=1e-4)


def test_with_neither_toggle_on_nothing_is_keyed(ctx):
    np.testing.assert_allclose(keyed(ctx, 0, black=False, threshold=0.5), [0, 0, 0, 1], atol=1e-4)
    np.testing.assert_allclose(keyed(ctx, 255, black=False, threshold=0.5), [1, 1, 1, 1], atol=1e-3)


def test_both_keys_black_and_white_out_and_keeps_the_middle(ctx):
    for grey in (0, 255):
        assert keyed(ctx, grey, white=True, threshold=0.1, softness=0.1)[3] == pytest.approx(0, abs=1e-4)
    assert keyed(ctx, 128, white=True, threshold=0.1, softness=0.1)[3] == pytest.approx(1, abs=1e-4)


def test_its_matte_is_what_it_keeps_times_the_inputs_own_alpha(ctx):
    np.testing.assert_allclose(keyed(ctx, 0, port="matte"), [0, 0, 0, 1], atol=1e-4)
    np.testing.assert_allclose(keyed(ctx, 128, opacity=0.5, port="matte"), [0.5, 0.5, 0.5, 1], atol=2e-3)
    kept = (38 / 255 - 0.1) / 0.1
    np.testing.assert_allclose(keyed(ctx, 38, port="matte", threshold=0.1, softness=0.1),
                               [kept, kept, kept, 1], atol=2e-3)


def test_a_translucent_picture_has_black_keyed_as_it_looks_over_black_and_keeps_its_alpha(ctx):
    """As the Key reads it: half-opaque white over black is a mid grey (0.5 linear, 0.735 encoded),
    so keying black out leaves it, its own alpha kept."""
    np.testing.assert_allclose(keyed(ctx, 255, opacity=0.5, threshold=0.2, softness=0), [0.5, 0.5, 0.5, 0.5], atol=2e-3)


def test_bypassed_it_passes_its_picture_through(ctx):
    np.testing.assert_allclose(keyed(ctx, 0, bypass=True), [0, 0, 0, 1], atol=1e-4)


@pytest.mark.parametrize("opacity", [0.02, 0.25, 0.5, 0.9])
def test_white_that_part_covers_its_pixel_is_keyed_out_as_white(ctx, opacity):
    """The edge of a white picture that was cropped, turned or scaled: over black it would read as
    grey, and be kept as a line (#984)."""
    np.testing.assert_allclose(keyed(ctx, 255, opacity, black=False, white=True), [0, 0, 0, 0], atol=1e-4)


@pytest.mark.parametrize("grey, opacity", [(0, 0.5), (60, 0.25), (128, 0.5)])
def test_keying_white_keeps_the_part_covered_edge_of_what_is_not_white(ctx, grey, opacity):
    g = linear(grey) * opacity
    np.testing.assert_allclose(keyed(ctx, grey, opacity, black=False, white=True), [g, g, g, opacity], atol=1e-3)


def test_black_is_still_read_over_black(ctx):
    """White at 0.2 % cover is dark over black: 0.026 encoded, under the threshold."""
    assert keyed(ctx, 255, 0.002, threshold=0.1, softness=0.1)[3] == pytest.approx(0, abs=1e-5)
    assert keyed(ctx, 255, 0.5, threshold=0.1, softness=0.1)[3] == pytest.approx(0.5, abs=1e-3)
