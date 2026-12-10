"""Optical tracking: what a Tracker (docs/modulation-sources.md, section 1) measures, and the
thread it measures on. The Tracker module's service (services.py) reads its picture back from the
GPU and hands frames to a Tracker here.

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

A Tracker measures on a thread of its own: the frame thread hands it the newest frame (hand), and
it measures the newest it has when it is free, so a slow analysis skips frames and never queues
them; nobody waits for it. Each Measurement goes to `publish`, and result() is the latest. With
nothing active, `lost` says what x and y do: "hold" where they were, or "centre" drift back to 0
(halving every LOST_HALF_LIFE seconds). stop() only asks the thread to stop: it never waits for
an analysis to finish, and a Measurement finished after it is not published.
"""
import math
import threading
import time
from dataclasses import dataclass, replace

import numpy as np

WORK_WIDTH = 320            # px: frames are shrunk to this before measuring (by whole steps)
LOST_HALF_LIFE = 0.25       # s: with lost "centre" and nothing active, x and y halve this often


@dataclass(frozen=True)
class Settings:
    threshold: float = 0.5          # luminance 0..1
    invert: bool = False            # True: the active pixels are the dark ones
    dish: tuple = (0.0, 0.0, 1.0)   # centre x, y (-1..+1) and radius (in half the frame's height)
    lost: str = "hold"              # with nothing active, x and y "hold" or go to the "centre"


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


class Tracker:
    """Measures the frames it is handed on a thread of its own (see the module docstring)."""

    def __init__(self, publish=lambda m: None):
        self._publish = publish
        self._cond = threading.Condition()
        self._frame = self._settings = None
        self._latest = Measurement()
        self._stopping = False
        self._thread = threading.Thread(target=self._run, name="tracker", daemon=True)
        self._thread.start()

    def hand(self, frame, settings=Settings()):
        """The newest frame (an (h, w, 3) BGR or (h, w) uint8 array) and the settings to measure
        it with; one handed earlier and not yet measured is dropped."""
        with self._cond:
            self._frame, self._settings = frame, settings
            self._cond.notify()

    def result(self):
        """The latest Measurement."""
        with self._cond:
            return self._latest

    def stop(self):
        with self._cond:
            self._stopping = True
            self._cond.notify()

    def _run(self):
        before = time.monotonic()
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._frame is not None or self._stopping)
                if self._stopping:
                    return
                frame, settings, self._frame = self._frame, self._settings, None
                last = self._latest
            m = measure(frame, settings)
            now = time.monotonic()
            if m.area == 0:
                keep = 1.0 if settings.lost == "hold" else math.exp2(-(now - before) / LOST_HALF_LIFE)
                m = replace(m, cx=last.cx * keep, cy=last.cy * keep)
            before = now
            with self._cond:
                if self._stopping:
                    return
                self._latest = m
            self._publish(m)
