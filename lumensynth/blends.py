"""LumenSynth's own separable blend modes (#811): multiply, screen, subtract, divide, overlay, lighten
and darken. The Mixer and the Compositor share one list of modes (SHARED), and these come at its
end, after Magic Moire Studio's six (blend.MODES, which MoireField.glsl's blendLayers() takes), the
mask modes (masks.py) and the 50 modes (Resolume's 50 blends), which keep their numbers. shaders/LumenBlend.glsl draws them;
this is its reference.

Each is the W3C compositing model's, as blendLayers() does add and difference: the blend function
B(A, B) of the straight colours, A the backdrop and B on top, mixed in where the two overlap, then
composited source-over, so where B is transparent A shows as it is, and the alpha is B's over A's.

  multiply   A x B: light through two screens
  screen     A + B - A x B: two projectors on one wall
  subtract   A - B, clamped at 0: B takes light away from A
  divide     A / B, clamped at 1; where B is 0, white where A has any light, else black
  overlay    multiply where A is dark (<= 0.5), screen where it is light, each doubled
  lighten    the larger of A and B, per channel
  darken     the smaller

Pictures here are as the wires carry them: linear light, premultiplied, (..., 4) arrays 0..1."""
import numpy as np

MODES = ["multiply", "screen", "subtract", "divide", "overlay", "lighten", "darken"]
FIFTY = ["add_50", "difference_50", "difference_inverted_50"]
# The Mixer's and the Compositor's modes, in order (their manifests' "mode" choices): blend.MODES
# (the app never imports reference/), masks.MODES, FIFTY, MODES, then masks.REVEAL.
SHARED = (["alpha", "add", "difference", "difference_inverted", "xor", "intersect"]
          + ["mask", "mask_inverted", "luma_mask", "luma_mask_inverted"] + FIFTY + MODES + ["reveal"])
FIRST = SHARED.index(MODES[0])         # 13: the first blend's index


def blend(a, b, mode):
    """The blend function of straight colours `a` (beneath) and `b` (on top) in `mode`, each clamped to
    0..1 first (as blendLayers() clamps Add): light past 1 would turn screen and overlay dark."""
    a = np.clip(np.asarray(a, dtype=np.float64), 0.0, 1.0)
    b = np.clip(np.asarray(b, dtype=np.float64), 0.0, 1.0)
    if mode == "multiply":
        return a * b
    if mode == "screen":
        return a + b - a * b
    if mode == "subtract":
        return np.maximum(a - b, 0.0)
    if mode == "divide":
        with np.errstate(divide="ignore", invalid="ignore"):
            return np.where(b > 0.0, np.minimum(a / np.where(b > 0.0, b, 1.0), 1.0), np.where(a > 0.0, 1.0, 0.0))
    if mode == "overlay":
        return np.where(a <= 0.5, 2.0 * a * b, 1.0 - 2.0 * (1.0 - a) * (1.0 - b))
    if mode == "lighten":
        return np.maximum(a, b)
    if mode == "darken":
        return np.minimum(a, b)
    raise ValueError(f"{mode!r} is not a blend mode: {MODES}")


def composite_np(below, top, mode):
    """`top` blended onto `below` in `mode` (one of MODES), both premultiplied (..., 4)."""
    below, top = np.asarray(below, dtype=np.float64), np.asarray(top, dtype=np.float64)
    aa, ab = below[..., 3:], top[..., 3:]
    ca = np.divide(below[..., :3], aa, out=np.zeros_like(below[..., :3]), where=aa > 0)
    cb = np.divide(top[..., :3], ab, out=np.zeros_like(top[..., :3]), where=ab > 0)
    cr = (1.0 - aa) * cb + aa * blend(ca, cb, mode)
    return np.concatenate([ab * cr + (1.0 - ab) * aa * ca, ab + aa * (1.0 - ab)], axis=-1)
