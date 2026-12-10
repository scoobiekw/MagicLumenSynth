"""The optical-tracking spike (lumensynth/tracking.py): synthetic frames with a known blob, no
camera and no OpenCV."""
import time

import numpy as np
import pytest

from lumensynth import tracking


def frame(w=1280, h=720, blob=None, radius=60, background=20, value=230):
    """A BGR frame, dark, with a bright disc at pixel `blob` (x, y)."""
    f = np.full((h, w, 3), background, np.uint8)
    if blob is not None:
        yy, xx = np.mgrid[0:h, 0:w]
        f[(xx - blob[0]) ** 2 + (yy - blob[1]) ** 2 <= radius ** 2] = value
    return f


def test_centroid_of_a_disc():
    m = tracking.measure(frame(blob=(800, 270)))
    # 800 px of 1280 is 5/8 across: +0.25; 270 of 720 is 3/8 down: -0.25 (inside the dish, a
    # circle as tall as the frame)
    assert m.cx == pytest.approx(0.25, abs=0.01)
    assert m.cy == pytest.approx(-0.25, abs=0.01)


def test_area_is_the_share_of_the_dish():
    # the dish fills the frame's height: a circle of radius 360 px; the disc is 60 px
    m = tracking.measure(frame(blob=(640, 360)))
    assert m.area == pytest.approx((60 / 360) ** 2, rel=0.1)


def test_nothing_over_the_threshold():
    m = tracking.measure(frame())
    assert (m.cx, m.cy, m.area) == (0.0, 0.0, 0.0)
    assert m.luminance == pytest.approx(20 / 255, abs=1e-3)


def test_inverted_tracks_dark_on_light():
    f = frame(blob=(480, 360), background=230, value=10)        # ferrofluid on a light table
    m = tracking.measure(f, tracking.Settings(invert=True))
    assert m.cx == pytest.approx(-0.25, abs=0.01) and m.cy == pytest.approx(0.0, abs=0.01)


def test_the_dish_leaves_out_the_rim():
    # a bright reflection in the corner, outside a dish of radius 0.8
    f = frame(blob=(640, 360))
    f[:40, :40] = 255
    m = tracking.measure(f, tracking.Settings(dish=(0.0, 0.0, 0.8)))
    assert m.cx == pytest.approx(0.0, abs=0.01) and m.cy == pytest.approx(0.0, abs=0.01)


def test_spread_grows_with_the_blob():
    small = tracking.measure(frame(blob=(640, 360), radius=30)).spread
    big = tracking.measure(frame(blob=(640, 360), radius=120)).spread
    # a disc's RMS radius is its radius / sqrt 2; over the dish's 360 px
    assert big == pytest.approx(120 / np.sqrt(2) / 360, rel=0.1)
    assert big > 3 * small


def test_a_1080p_frame_measures_well_inside_a_frame():
    f = frame(1920, 1080, blob=(500, 500))
    tracking.measure(f)
    start = time.perf_counter()
    for _ in range(20):
        tracking.measure(f)
    per_frame = (time.perf_counter() - start) / 20
    assert per_frame < 1 / 60          # on its own thread; generous for CI's slow runners
