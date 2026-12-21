"""Optical tracking: what a Tracker (docs/modulation-sources.md, section 1) measures, and the
thread it measures on. The Tracker module's service (services.py) reads its picture back from the
GPU and hands frames to a Tracker here.

What a Tracker measures in one camera frame, in NumPy (blob counts use OpenCV, and read 0
without it): the frame is shrunk to at most WORK_WIDTH px wide, limited to the dish (a circle,
in the frame's normalised coordinates), and keyed. The key says which pixels are active:

    brightness  luminance (0..1) over the threshold (under it, inverted: dark ferrofluid on a
                light table). `auto` uses Otsu's threshold (otsu) on the dish's luminance
                instead. With a clean plate (the luminance of a frame kept as the background:
                plate()), it is the luminance's difference from the plate that is over the
                threshold: brighter than the plate, or with invert darker.
    colour      the hue within `tolerance` of `hue` (0..1 round the HSV circle, on the encoded
                values), for pixels with at least MIN_CHROMA of colour, so the white backlight,
                greys and black never match. The colour key doesn't use the clean plate: hue
                already ignores how bright the light is, and a dye that stays still is still
                there.
    motion      luminance that changed from the frame before (Settings.previous) by more than
                the threshold (`auto`: Otsu's; inverted, what stayed still). The frame thread
                hands each frame with the one before it, so motion is always between consecutive
                frames, whether or not the analysis skipped some. It ignores the clean plate.

The active pixels' image moments give:

    cx, cy      the active pixels' centroid, -1 .. +1 across the frame's width and height (+x
                right, +y down, as Magic Moire Studio's shared contract), 0 with none active
    area        the active share of the dish, 0..1
    luminance   the mean luminance inside the dish, 0..1
    spread      the active pixels' RMS distance from their centroid, over the dish's radius, 0..1
    blobs       separate blobs (8-connected, of at least MIN_BLOB_PX), over `most`, 0..1
    flow_x, flow_y   the dish's mean optical flow from the frame before (OpenCV's Farneback, at
                FLOW_WIDTH px), whatever the key: FLOW_FULL of the frame's width a frame reads 1
                (+x right, +y down); 0 without OpenCV or a frame before
    swirl       the flow's mean curl over the dish, as a turn rate: SWIRL_FULL radians a frame
                reads 1, clockwise on screen positive; 0 likewise
    threshold   the brightness threshold it used (Otsu's, with auto), so the overlay and the mask
                key with the same one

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
from dataclasses import dataclass
from dataclasses import field
from dataclasses import replace

import numpy as np

try:
    import cv2
except ImportError:         # blob counts read 0
    cv2 = None

WORK_WIDTH = 320            # px: frames are shrunk to this before measuring (by whole steps)
LOST_HALF_LIFE = 0.25       # s: with lost "centre" and nothing active, x and y halve this often
MIN_CHROMA = 0.15           # the colour (max - min of the encoded R, G, B, 0..1) a pixel needs to have a hue
MIN_BLOB_PX = 4             # px at WORK_WIDTH: a smaller blob is a speck, not counted
FLOW_WIDTH = 160            # px: optical flow runs on frames shrunk to this
FLOW_FULL = 0.02            # of the frame's width a frame: flow_x, flow_y read 1
SWIRL_FULL = 0.02           # radians a frame (about 0.2 turns a second at 60 fps): swirl reads 1
PICK_REACH = 2              # px at WORK_WIDTH: hue_at averages the hues this far round the point


@dataclass(frozen=True)
class Settings:
    key: str = "brightness"         # "brightness", "colour" or "motion"
    threshold: float = 0.5          # luminance 0..1 (with a plate, its difference from the plate)
    auto: bool = False              # True: Otsu's threshold instead of `threshold`
    invert: bool = False            # True: the active pixels are the dark ones
    hue: float = 0.0                # the colour key's hue, 0..1 round the HSV circle (0 red)
    tolerance: float = 0.08         # how far round the circle from `hue` still matches
    most: float = 8.0               # the blob count that reads 1
    plate: np.ndarray = field(default=None, compare=False)     # the clean plate (plate()), or None
    previous: np.ndarray = field(default=None, compare=False)  # the frame before, as plate() makes it
    frames: int = 1                 # frames from `previous` to this one (more after a readback skipped: flow is per frame)
    dish: tuple = (0.0, 0.0, 1.0)   # centre x, y (-1..+1) and radius (in half the frame's height)
    lost: str = "hold"              # with nothing active, x and y "hold" or go to the "centre"


@dataclass(frozen=True)
class Measurement:
    cx: float = 0.0
    cy: float = 0.0
    area: float = 0.0
    luminance: float = 0.0
    spread: float = 0.0
    blobs: float = 0.0
    flow_x: float = 0.0
    flow_y: float = 0.0
    swirl: float = 0.0
    threshold: float = 0.5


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


def plate(frame):
    """A clean plate (Settings.plate) from a frame: its luminance, shrunk as measure shrinks."""
    return luminance(shrink(frame))


def hue_chroma(frame):
    """An 8-bit BGR frame -> its hue (0..1 round the HSV circle, 0 red, 1/3 green, 2/3 blue; 0
    where it has no colour) and chroma (max - min of R, G, B, 0..1), on the encoded values."""
    f = frame.astype(np.float32) * (1 / 255)
    k = f.argmax(axis=-1)[..., None]                    # the largest: 0 B, 1 G, 2 R
    mx = np.take_along_axis(f, k, -1)[..., 0]
    c = mx - f.min(axis=-1)
    # R largest: (G - B) / c, G: 2 + (B - R) / c, B: 4 + (R - G) / c; in BGR order, channel
    # (k + 2) % 3 minus channel (k + 1) % 3, plus 4 - 2k
    up = np.take_along_axis(f, (k + 2) % 3, -1)[..., 0] - np.take_along_axis(f, (k + 1) % 3, -1)[..., 0]
    h = (4.0 - 2.0 * k[..., 0] + up / np.maximum(c, 1e-6)) * (1 / 6)
    return np.where(c > 0, h % 1.0, 0.0), c


def colour_key(frame, hue, tolerance):
    """The pixels of a BGR frame whose hue is within `tolerance` of `hue`, round the circle,
    and which have at least MIN_CHROMA of colour."""
    h, c = hue_chroma(frame)
    d = np.abs(h - hue % 1.0)
    return (np.minimum(d, 1.0 - d) <= tolerance) & (c >= MIN_CHROMA)


def _circular_mean(hues):
    a = hues * 2 * np.pi
    return float(np.arctan2(np.sin(a).mean(), np.cos(a).mean()) / (2 * np.pi) % 1.0)


def hue_of(bgr):
    """The hue (0..1) of one 8-bit BGR colour, or None if it has too little colour to have one."""
    h, c = hue_chroma(np.array([[bgr]], np.uint8))
    return float(h[0, 0]) if c[0, 0] >= MIN_CHROMA else None


def _near(frame, x, y):
    """The pixels of a BGR frame within PICK_REACH px of (x, y), -1..+1 across its width and
    height (+y down), shrunk as measure shrinks: what a click on a Viewer picks from."""
    small = shrink(frame)
    h, w = small.shape[:2]
    col = min(w - 1, max(0, int((x + 1) / 2 * w)))
    row = min(h - 1, max(0, int((y + 1) / 2 * h)))
    return small[max(0, row - PICK_REACH):row + PICK_REACH + 1, max(0, col - PICK_REACH):col + PICK_REACH + 1]


def hue_at(frame, x, y):
    """The hue (0..1) of a BGR frame at (x, y), -1..+1 across its width and height (+y down):
    the mean, round the circle, of the coloured pixels within PICK_REACH px of it (_near), or
    None if none of them has MIN_CHROMA of colour (the backlight)."""
    hues, c = hue_chroma(_near(frame, x, y))
    coloured = hues[c >= MIN_CHROMA]
    return _circular_mean(coloured) if coloured.size else None


def colour_at(frame, x, y):
    """The colour of a BGR frame at (x, y), as hue_at finds the point: the median, channel by
    channel, of the pixels within PICK_REACH px of it (_near), so a click near the screen's edge
    isn't pulled toward what is in front of it; "#rrggbb" (the encoded values): a Key's key colour."""
    b, g, r = np.median(_near(frame, x, y).reshape(-1, 3), axis=0)
    return "#" + "".join(f"{min(255, max(0, round(float(v)))):02x}" for v in (r, g, b))


def otsu(values, fallback=0.5, bins=256):
    """Otsu's threshold (0..1) for values in 0..1: the level that best splits them in two (the
    most variance between the two classes; the middle of the levels that tie). `fallback` when
    they don't split (none, or all one level)."""
    hist = np.histogram(np.clip(values, 0.0, 1.0), bins=bins, range=(0.0, 1.0))[0].astype(np.float64)
    total = hist.sum()
    if total == 0:
        return fallback
    p = hist / total
    omega = np.cumsum(p)
    mu = np.cumsum(p * np.arange(bins))
    with np.errstate(divide="ignore", invalid="ignore"):
        between = (mu[-1] * omega - mu) ** 2 / (omega * (1.0 - omega))
    between[~((omega > 0) & (omega < 1))] = np.nan
    if np.isnan(between).all():
        return fallback
    best = np.flatnonzero(np.isclose(between, np.nanmax(between), rtol=1e-9))
    return float((best.mean() + 1) / bins)


def count_blobs(active, most):
    """Separate blobs in a boolean mask (8-connected, at least MIN_BLOB_PX), over `most` (at
    least 1), 0..1; 0 without OpenCV."""
    if cv2 is None:
        return 0.0
    _, _, stats, _ = cv2.connectedComponentsWithStats(active.astype(np.uint8), connectivity=8)
    count = int((stats[1:, cv2.CC_STAT_AREA] >= MIN_BLOB_PX).sum())
    return min(count / max(1.0, round(most)), 1.0)


def _dish_grid(w, h, dish):
    """Pixel centres (-1..+1 across each axis) of a w x h frame, and which are in the dish."""
    xs = (np.arange(w, dtype=np.float32) + 0.5) / w * 2 - 1
    ys = (np.arange(h, dtype=np.float32) + 0.5) / h * 2 - 1
    dx, dy, r = dish
    return xs, ys, ((xs[None, :] - dx) * w / h) ** 2 + (ys[:, None] - dy) ** 2 <= r * r


def flow(previous, y, dish, frames=1):
    """(flow_x, flow_y, swirl) from luminance `previous` to `y` (0..1, the same shape), `frames`
    frames apart, a frame's worth, over the dish (see the module docstring); zeros without OpenCV."""
    if cv2 is None:
        return 0.0, 0.0, 0.0
    h, w = y.shape
    size = (FLOW_WIDTH, max(1, round(h * FLOW_WIDTH / w))) if w > FLOW_WIDTH else (w, h)
    a, b = (cv2.resize((f * 255).astype(np.uint8), size, interpolation=cv2.INTER_AREA) for f in (previous, y))
    f = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    u, v = f[..., 0], f[..., 1]
    _, _, in_dish = _dish_grid(size[0], size[1], dish)
    if not in_dish.any():
        return 0.0, 0.0, 0.0
    curl = np.gradient(v, axis=1) - np.gradient(u, axis=0)      # y down: clockwise is positive
    full = FLOW_FULL * size[0] * max(1, frames)
    return tuple(float(np.clip(x, -1.0, 1.0)) for x in (
        u[in_dish].mean() / full, v[in_dish].mean() / full, curl[in_dish].mean() / 2 / SWIRL_FULL / max(1, frames)))


def measure(frame, settings=Settings()):
    """The Measurement of one frame (an (h, w) or (h, w, 3) uint8 array)."""
    small = shrink(frame)
    y = luminance(small)
    h, w = y.shape
    # pixel centres in -1..+1 across each axis; the dish's radius is in half the height
    xs, ys, in_dish = _dish_grid(w, h, settings.dish)
    r, aspect = settings.dish[2], w / h
    previous = settings.previous if settings.previous is not None and settings.previous.shape == y.shape else None
    moved = flow(previous, y, settings.dish, settings.frames) if previous is not None else (0.0, 0.0, 0.0)
    moved = dict(zip(("flow_x", "flow_y", "swirl"), moved))
    dish_px = int(in_dish.sum())
    threshold = settings.threshold
    if dish_px == 0:
        return Measurement(threshold=threshold)
    if settings.key == "motion" and previous is None:
        active = np.zeros_like(in_dish)
    elif settings.key == "colour":
        active = colour_key(small if small.ndim == 3 else np.repeat(small[..., None], 3, -1),
                            settings.hue, settings.tolerance)
    else:
        plate_y = settings.plate if settings.plate is not None and settings.plate.shape == y.shape else None
        if settings.key == "motion":
            level, plate_y = np.abs(y - previous), None
        else:
            level = y if plate_y is None else np.clip(plate_y - y if settings.invert else y - plate_y, 0.0, 1.0)
        if settings.auto:
            threshold = otsu(level[in_dish], threshold)
        active = (level < threshold) if settings.invert and plate_y is None else (level > threshold)
    active &= in_dish
    m00 = int(active.sum())
    lum = float(y[in_dish].mean())
    if m00 == 0:
        return Measurement(luminance=lum, threshold=threshold, **moved)
    rows, cols = np.nonzero(active)
    px, py = xs[cols], ys[rows]
    cx, cy = float(px.mean()), float(py.mean())
    spread = float(np.sqrt((((px - cx) * aspect) ** 2 + (py - cy) ** 2).mean())) / r
    return Measurement(cx=cx, cy=cy, area=m00 / dish_px, luminance=lum, spread=min(spread, 1.0),
                       blobs=count_blobs(active, settings.most), threshold=threshold, **moved)


class Tracker:
    """Measures the frames it is handed on a thread of its own (see the module docstring)."""

    def __init__(self, publish=lambda m: None):
        self._publish = publish
        self._cond = threading.Condition()
        self._frame = self._settings = None
        self._latest = Measurement()
        self._measured = False                  # a frame has been measured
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

    def measured(self):
        """True once it has measured a frame (before then, result() is an empty Measurement)."""
        with self._cond:
            return self._measured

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
                self._latest, self._measured = m, True
            self._publish(m)
