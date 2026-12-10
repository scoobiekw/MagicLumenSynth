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


# ---------------------------------------------------------------- step C (#118)
RED, BLUE, GREEN, WHITE = (0, 0, 220), (220, 40, 0), (30, 200, 30), (245, 245, 245)     # BGR


def discs(*placed, w=1280, h=720, radius=60, background=WHITE):
    """A BGR frame (a backlit dish: white by default) with a disc of each (colour, (x, y))."""
    f = np.full((h, w, 3), background, np.uint8)
    yy, xx = np.mgrid[0:h, 0:w]
    for colour, (x, y) in placed:
        f[(xx - x) ** 2 + (yy - y) ** 2 <= radius ** 2] = colour
    return f


def test_a_colour_key_separates_two_coloured_discs():
    f = discs((RED, (480, 360)), (BLUE, (800, 360)))
    red = tracking.measure(f, tracking.Settings(key="colour", hue=0.0, tolerance=0.08))
    blue = tracking.measure(f, tracking.Settings(key="colour", hue=tracking.hue_of(BLUE), tolerance=0.08))
    assert red.cx == pytest.approx(-0.25, abs=0.01) and blue.cx == pytest.approx(0.25, abs=0.01)
    assert red.area == pytest.approx(blue.area, rel=0.05) and red.area == pytest.approx((60 / 360) ** 2, rel=0.1)


def test_the_colour_key_goes_round_the_hue_circle_and_ignores_white_and_grey():
    f = discs((RED, (480, 360)))
    f[:, 1000:] = (128, 128, 128)                   # a grey band: no hue at all
    m = tracking.measure(f, tracking.Settings(key="colour", hue=0.97, tolerance=0.05))
    assert m.cx == pytest.approx(-0.25, abs=0.01)
    assert tracking.measure(discs(), tracking.Settings(key="colour", hue=0.0, tolerance=0.5)).area == 0


def test_hue_of_a_colour():
    assert tracking.hue_of(RED) == pytest.approx(0.0, abs=0.01)
    assert tracking.hue_of(GREEN) == pytest.approx(1 / 3, abs=0.01)
    assert tracking.hue_of(BLUE) == pytest.approx((4 - 40 / 220) / 6, abs=0.01)
    assert tracking.hue_of(WHITE) is None           # too little colour to have a hue


def test_hue_at_a_point_of_the_frame():
    f = discs((RED, (480, 360)), (GREEN, (800, 360)))
    assert tracking.hue_at(f, 0.25, 0.0) == pytest.approx(1 / 3, abs=0.01)     # -1..+1, +y down
    assert tracking.hue_at(f, -0.25, 0.0) == pytest.approx(0.0, abs=0.01)
    assert tracking.hue_at(f, 0.9, -0.9) is None                                # the white backlight


def test_otsu_picks_a_threshold_between_two_levels():
    values = np.concatenate([np.full(900, 0.2), np.full(100, 0.8)])
    assert 0.3 < tracking.otsu(values) < 0.7


def test_auto_finds_the_disc_whatever_the_threshold_says():
    f = frame(blob=(800, 270), background=50, value=200)
    m = tracking.measure(f, tracking.Settings(threshold=0.95, auto=True))
    assert m.cx == pytest.approx(0.25, abs=0.01) and m.cy == pytest.approx(-0.25, abs=0.01)
    assert 50 / 255 < m.threshold < 200 / 255           # the threshold it used, for the overlay
    assert tracking.measure(f, tracking.Settings(threshold=0.95)).area == 0
    assert tracking.measure(f, tracking.Settings(threshold=0.3)).threshold == 0.3


def test_a_clean_plate_measures_only_what_changed():
    plate = frame(blob=(400, 360), value=200)           # a glare that was there all along
    now = plate.copy()
    yy, xx = np.mgrid[0:720, 0:1280]
    now[(xx - 880) ** 2 + (yy - 360) ** 2 <= 60 ** 2] = 200
    assert tracking.measure(now, tracking.Settings(threshold=0.3)).cx == pytest.approx(0.0, abs=0.02)
    m = tracking.measure(now, tracking.Settings(threshold=0.3, plate=tracking.plate(plate)))
    assert m.cx == pytest.approx(0.375, abs=0.01) and m.area == pytest.approx((60 / 360) ** 2, rel=0.1)


def test_a_clean_plate_with_invert_measures_what_got_darker():
    plate = frame(background=150)
    now = frame(blob=(400, 360), background=150, value=20)
    now[:, 1200:] = 255                                 # brighter than the plate: not active
    m = tracking.measure(now, tracking.Settings(threshold=0.2, invert=True, plate=tracking.plate(plate)))
    assert m.cx == pytest.approx(-0.375, abs=0.01)


def test_the_colour_key_ignores_the_plate():
    f = discs((RED, (480, 360)))
    m = tracking.measure(f, tracking.Settings(key="colour", hue=0.0, plate=tracking.plate(f)))
    assert m.cx == pytest.approx(-0.25, abs=0.01)       # a dye that stays still is still there


def test_blobs_counts_the_discs_over_most():
    pytest.importorskip("cv2")
    f = frame(blob=(320, 360))
    yy, xx = np.mgrid[0:720, 0:1280]
    f[(xx - 960) ** 2 + (yy - 360) ** 2 <= 60 ** 2] = 230
    f[100, 640] = 255                                   # a speck (under the smallest blob)
    assert tracking.measure(f, tracking.Settings(most=8)).blobs == pytest.approx(2 / 8)
    assert tracking.measure(f, tracking.Settings(most=1)).blobs == 1.0
    assert tracking.measure(frame(), tracking.Settings()).blobs == 0.0


def test_blobs_read_zero_without_opencv(monkeypatch):
    monkeypatch.setattr(tracking, "cv2", None)
    assert tracking.measure(frame(blob=(320, 360))).blobs == 0.0
