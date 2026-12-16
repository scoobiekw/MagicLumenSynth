"""LumenSynth's own blend modes (#530): a picture on top masks the picture beneath it, by its alpha
or its brightness, each with an invert. The Mixer and the Compositor offer them after Magic Moire
Studio's six (blend.MODES, which MoireField.glsl's blendLayers() takes), which stay as they are;
Magic Moire Studio has no mask modes. shaders/LumenMask.glsl draws them; this is its reference.

Pictures here are as the wires carry them: linear light, premultiplied, (..., 4) arrays 0..1."""
import numpy as np

MODES = ["mask", "mask_inverted", "luma_mask", "luma_mask_inverted"]
FIRST = 6                               # len(blend.MODES): the first mask mode's index
LUMA = np.array([0.2126, 0.7152, 0.0722])  # Rec.709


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
