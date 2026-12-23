"""LumenSynth's own blend modes (#530): a picture on top masks the picture beneath it, by its alpha
or its brightness, each with an invert. The Mixer and the Compositor offer them after Magic Moire
Studio's six (blend.MODES, which MoireField.glsl's blendLayers() takes), which stay as they are;
Magic Moire Studio has no mask modes. shaders/LumenMask.glsl draws them; this is its reference.

Pictures here are as the wires carry them: linear light, premultiplied, (..., 4) arrays 0..1."""
import numpy as np

MODES = ["mask", "mask_inverted", "luma_mask", "luma_mask_inverted"]
FIRST = 6                               # len(blend.MODES): the first mask mode's index
LUMA = np.array([0.2126, 0.7152, 0.0722])  # Rec.709
REVEAL = "reveal"                       # the last of blends.SHARED: the top arrives brightest first
REVEAL_SOFT, REVEAL_FINE, REVEAL_COARSE, REVEAL_POWER = 0.15, 24, 8, 16.0        # shaders/LumenReveal.glsl


def keep(top, mode):
    """How much of what is beneath the top keeps, 0..1 per pixel."""
    top = np.asarray(top, dtype=np.float64)
    k = top[..., 3] if mode in ("mask", "mask_inverted") else np.clip(top[..., :3] @ LUMA, 0.0, 1.0)
    return 1.0 - k if mode.endswith("_inverted") else k


def mask_np(below, top, mode, strength=1.0):
    """`below` masked by `top` in `mode` (one of MODES); strength 0 leaves it as it is, 1 masks it
    fully. The top's colour isn't drawn."""
    if mode not in MODES:
        raise ValueError(f"{mode!r} is not a mask mode: {MODES}")
    below = np.asarray(below, dtype=np.float64)
    return below * (1.0 - strength * (1.0 - keep(top, mode)))[..., None]


def reveal_share(top, x, grid=REVEAL_FINE):
    """How much of `top` shows at each pixel with the crossfade at x: its brightest parts first,
    spread over the whole fader by the picture's own dark end, bright end and mean. A flat picture
    dissolves. `grid`: the pixels measured, across and down (the Compositor's: REVEAL_COARSE)."""
    k = np.clip(np.asarray(top, dtype=np.float64)[..., :3] @ LUMA, 0.0, 1.0) ** (1 / 2.2)
    if x <= 0.0 or x >= 1.0:
        return np.full_like(k, x)
    rows, cols = (((np.arange(grid) + 0.5) / grid * n).astype(int) for n in k.shape)
    seen = k[::-1][np.ix_(rows, cols)]                  # the shader counts rows from the bottom
    dark = 1.0 - ((1.0 - seen) ** REVEAL_POWER).mean() ** (1 / REVEAL_POWER)
    bright = (seen ** REVEAL_POWER).mean() ** (1 / REVEAL_POWER)
    span = max(bright - dark, 1e-3)
    mean = np.clip((seen.mean() - dark) / span, 0.1, 0.9)
    place = np.clip((k - dark) / span, 0.0, 1.0) ** (np.log(0.5) / np.log(mean))
    share = np.clip((place - 1.0 + x * (1.0 + REVEAL_SOFT)) / REVEAL_SOFT, 0.0, 1.0)
    contrast = np.clip((bright - dark) / 0.1, 0.0, 1.0)
    contrast = contrast * contrast * (3.0 - 2.0 * contrast)
    return x + (share - x) * contrast


def reveal_np(below, top, x, grid=REVEAL_FINE):
    """`top` arriving over `below` with the crossfade at x: 0 is `below` alone, 1 `top` alone."""
    share = reveal_share(top, x, grid)[..., None]
    return np.asarray(below, dtype=np.float64) * (1.0 - share) + np.asarray(top, dtype=np.float64) * share
