"""LumenSynth's own mask modes (#530) on the Mixer and the Compositor, through the headless Host: a
picture with alpha (or brightness) keeps, or with the invert cuts out, the picture beneath it.

The mask is a PNG with alpha, opened by a Media module: alpha rising left to right, its colour a
bright band over dark, so alpha and luma masks differ. What it masks is the test card (red and
green ramps, blue checks, a white disc). The reference is masks.mask_np on the two pictures as
their wires carry them (read_output), and the PNG's own alpha checks the mask arrives as drawn.
Magic Moire Studio's six modes are its blend.py's and are tested against it elsewhere
(test_lumensynth_mixer.py, test_lumensynth_compositor.py); these modes are LumenSynth's alone."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")
from PIL import Image  # noqa: E402

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import masks  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.media_host import MediaService  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 32, 16
TOL = 2e-3


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def logo(tmp_path_factory):
    """The mask: a W x H PNG, alpha 0 at the left to 255 at the right; white in the middle rows,
    dark blue above and below. Returns its path and its alpha, 0..1, top row first."""
    alpha = np.tile(np.round(np.linspace(0, 255, W)).astype(np.uint8), (H, 1))
    rgba = np.zeros((H, W, 4), np.uint8)
    rgba[..., 2] = 60
    rgba[H // 4: 3 * H // 4, :, :3] = 255
    rgba[..., 3] = alpha
    path = tmp_path_factory.mktemp("logo") / "logo.png"
    Image.fromarray(rgba, "RGBA").save(path)
    return str(path), alpha / 255.0


@pytest.fixture
def host(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        yield h


def card_and_logo(path):
    return [{"id": "card", "module": "testcard"},
            {"id": "logo", "module": "media", "params": {"file": path, "fit": "stretch"}}]


def opened(host):
    """Wait for the Media to open its still (its own thread), then run a frame."""
    s = next(s for s in host.graph.instances["logo"].services if isinstance(s, MediaService))
    assert s.media.ready.wait(5)
    host.watch(["card", "logo"])
    deadline = time.monotonic() + 5
    host.run_frame()
    while host.read_output("logo")[..., 3].max() == 0:     # its first frame reaches the texture
        assert time.monotonic() < deadline, "the PNG never showed"
        time.sleep(0.005)
        host.run_frame()


def pictures(host, out):
    return host.read_output("card"), host.read_output("logo"), host.read_output(out)


# ---------------------------------------------------------------- the reference itself

def test_mask_keeps_by_alpha_and_luma_mask_by_brightness_each_with_an_invert():
    below = np.array([0.4, 0.2, 0.1, 1.0])
    top = np.array([0.5, 0.5, 0.5, 0.5])          # premultiplied: straight white at 50 %
    np.testing.assert_allclose(masks.mask_np(below, top, "mask"), below * 0.5)
    np.testing.assert_allclose(masks.mask_np(below, top, "mask_inverted"), below * 0.5)
    np.testing.assert_allclose(masks.mask_np(below, top, "luma_mask"), below * 0.5)
    dark = np.array([0.0, 0.0, 0.0, 1.0])         # opaque black: alpha keeps all, luma none
    np.testing.assert_allclose(masks.mask_np(below, dark, "mask"), below)
    np.testing.assert_allclose(masks.mask_np(below, dark, "mask_inverted"), 0 * below)
    np.testing.assert_allclose(masks.mask_np(below, dark, "luma_mask"), 0 * below)
    np.testing.assert_allclose(masks.mask_np(below, dark, "luma_mask_inverted"), below)
    np.testing.assert_allclose(masks.mask_np(below, dark, "luma_mask", strength=0.25), below * 0.75)
    with pytest.raises(ValueError):
        masks.mask_np(below, top, "alpha")


# ---------------------------------------------------------------- the Mixer

def mixer(path, mode, crossfade):
    return {"format": 3, "instances": [*card_and_logo(path),
                                       {"id": "mix", "module": "mixer", "params": {"mode": mode, "crossfade": crossfade}}],
            "wires": [{"from": ["card", "picture"], "to": ["mix", "a"]},
                      {"from": ["logo", "picture"], "to": ["mix", "b"]}]}


@pytest.mark.parametrize("mode", masks.MODES)
def test_the_mixer_in_the_middle_is_the_card_masked_by_the_png(host, logo, mode):
    path, alpha = logo
    host.load_patch(mixer(path, mode, 0.5))
    opened(host)
    card, png, got = pictures(host, "mix")
    np.testing.assert_allclose(png[..., 3], alpha, atol=1 / 255)       # the PNG's alpha, as drawn
    np.testing.assert_allclose(got, masks.mask_np(card, png, mode), atol=TOL)
    if mode == "mask":                      # clear at the left: nothing; opaque at the right: the card
        np.testing.assert_allclose(got[:, 0], 0, atol=TOL)
        np.testing.assert_allclose(got[:, -1], card[:, -1], atol=TOL)


@pytest.mark.parametrize("mode", masks.MODES)
@pytest.mark.parametrize("crossfade", [0.0, 0.25, 0.75, 1.0])
def test_the_mixers_crossfade_runs_from_the_card_through_the_mask_to_the_png(host, logo, mode, crossfade):
    """The first half is the mask's strength (A as it is at 0, fully masked in the middle); the
    second half fades from the masked card to B alone, as intersect does (B unread at 0, A at 1)."""
    path, _ = logo
    host.load_patch(mixer(path, mode, 0.5))
    opened(host)
    card, png, _ = pictures(host, "mix")
    host.apply_control_message("/lumensynth/mix/crossfade/now",
                               [crossfade if crossfade in (0, 1) else 0.05 + 0.9 * crossfade])   # between its landing zones
    host.run_frame()
    got = host.read_output("mix")
    masked = masks.mask_np(card, png, mode)
    want = (masks.mask_np(card, png, mode, strength=2 * crossfade) if crossfade <= 0.5
            else masked + (png - masked) * (2 * crossfade - 1))
    np.testing.assert_allclose(got, want, atol=TOL)


# ---------------------------------------------------------------- the Compositor

def compositor(path, mode, opacity=1.0, above=None):
    """The card on layer1, the PNG on layer2 in `mode` at `opacity`; `above` a flat grey's params
    for a layer3 in alpha mode."""
    inst = [*card_and_logo(path), {"id": "comp", "module": "compositor",
                                   "params": {"mode2": mode, "opacity2": opacity}}]
    wires = [{"from": ["card", "picture"], "to": ["comp", "layer1"]},
             {"from": ["logo", "picture"], "to": ["comp", "layer2"]}]
    if above:
        inst.append({"id": "grey", "module": "flat", "params": above})
        wires.append({"from": ["grey", "picture"], "to": ["comp", "layer3"]})
    return {"format": 3, "instances": inst, "wires": wires}


@pytest.mark.parametrize("opacity", [1.0, 0.5])
@pytest.mark.parametrize("mode", masks.MODES)
def test_a_compositor_layer_masks_the_layers_beneath_it_at_its_opacity(host, logo, mode, opacity):
    path, alpha = logo
    host.load_patch(compositor(path, mode, opacity))
    opened(host)
    card, png, got = pictures(host, "comp")
    np.testing.assert_allclose(png[..., 3], alpha, atol=1 / 255)
    np.testing.assert_allclose(got, masks.mask_np(card, png, mode, strength=opacity), atol=TOL)


def test_a_layer_above_a_mask_blends_onto_the_masked_picture_as_ever(host, logo):
    path, _ = logo
    host.load_patch(compositor(path, "luma_mask", above={"level": 0.5, "coverage": 0.25}))
    opened(host)
    host.watch(["card", "logo", "grey"])
    host.run_frame()
    card, png, got = pictures(host, "comp")
    grey = host.read_output("grey")
    masked = masks.mask_np(card, png, "luma_mask")
    np.testing.assert_allclose(got, grey + (1 - grey[..., 3:]) * masked, atol=TOL)     # alpha: source-over
