"""Optical tracking (a spike for docs/modulation-sources.md; nothing in the app uses it yet).

What a Tracker measures in one camera frame, in NumPy only, so it runs and is tested without
OpenCV: the frame is shrunk to at most WORK_WIDTH px wide, turned to luminance (0..1), limited
to the dish (a circle, in the frame's normalised coordinates), and thresholded; the pixels over
the threshold (under it, inverted: dark ferrofluid on a light table) are the active ones. Their
image moments give:

    cx, cy      the active pixels' centroid, -1 .. +1 across the frame's width and height (+x
                right, +y down, as Magic Moire Studio's shared contract), 0 with none active
    area        the active share of the dish, 0..1
    luminance   the mean luminance inside the dish, 0..1
    spread      the active pixels' RMS distance from their centroid, over the dish's radius, 0..1

Contour counts need OpenCV (cv2.findContours); the proposal puts them behind it.
"""
from dataclasses import dataclass

import numpy as np

WORK_WIDTH = 320            # px: frames are shrunk to this before measuring (by whole steps)


@dataclass(frozen=True)
class Settings:
    threshold: float = 0.5          # luminance 0..1
    invert: bool = False            # True: the active pixels are the dark ones
    dish: tuple = (0.0, 0.0, 1.0)   # centre x, y (-1..+1) and radius (in half the frame's height)


@dataclass(frozen=True)
class Measurement:
    cx: float = 0.0
    cy: float = 0.0
    area: float = 0.0
    luminance: float = 0.0
    spread: float = 0.0


def luminance(frame):
    """An 8-bit BGR (OpenCV's order) or grey frame -> Rec.709 luminance 0..1 (on the encoded
    values: the tracker thresholds what the camera sees, not light)."""
    f = frame.astype(np.float32) / 255.0
    if f.ndim == 2:
        return f
    return f[..., 2] * 0.2126 + f[..., 1] * 0.7152 + f[..., 0] * 0.0722


def shrink(frame, width=WORK_WIDTH):
    """Every n-th pixel, n the smallest whole step that brings the width to `width` or under."""
    step = max(1, -(-frame.shape[1] // width))
    return frame[::step, ::step]


def measure(frame, settings=Settings()):
    """The Measurement of one frame (an (h, w) or (h, w, 3) uint8 array)."""
    y = luminance(shrink(frame))
    h, w = y.shape
    # pixel centres in -1..+1 across each axis; the dish's radius is in half the height
    xs = (np.arange(w, dtype=np.float32) + 0.5) / w * 2 - 1
    ys = (np.arange(h, dtype=np.float32) + 0.5) / h * 2 - 1
    dx, dy, r = settings.dish
    aspect = w / h
    in_dish = ((xs[None, :] - dx) * aspect) ** 2 + (ys[:, None] - dy) ** 2 <= r * r
    dish_px = int(in_dish.sum())
    if dish_px == 0:
        return Measurement()
    active = (y < settings.threshold) if settings.invert else (y > settings.threshold)
    active &= in_dish
    m00 = int(active.sum())
    lum = float(y[in_dish].mean())
    if m00 == 0:
        return Measurement(luminance=lum)
    rows, cols = np.nonzero(active)
    px, py = xs[cols], ys[rows]
    cx, cy = float(px.mean()), float(py.mean())
    spread = float(np.sqrt((((px - cx) * aspect) ** 2 + (py - cy) ** 2).mean())) / r
    return Measurement(cx=cx, cy=cy, area=m00 / dish_px, luminance=lum, spread=min(spread, 1.0))
