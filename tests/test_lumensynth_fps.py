"""The FPS on the status line (live.py): FrameMeter's rolling average and fps_level's colours."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lumensynth import live  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.live import AutoRate  # noqa: E402
from lumensynth.live import FrameMeter  # noqa: E402
from lumensynth.live import auto_rate  # noqa: E402
from lumensynth.live import fps_level  # noqa: E402
from test_lumensynth_outputs import FakeHost  # noqa: E402
from test_lumensynth_outputs import FakeTime  # noqa: E402


@pytest.mark.parametrize("actual, render_ms, level", [
    (60.0, 5.0, "ok"),
    (60.0, 15.0, "ok"),             # 90% of a 16.7 ms frame is 15 ms
    (60.0, 15.5, "amber"),
    (59.9, 16.5, "amber"),          # close, still inside a frame
    (60.0, 17.0, "amber"),          # longer than a frame but keeping up (an average over a spike)
    (55.0, 18.0, "red"),
    (None, None, "ok"),             # nothing measured yet
])
def test_fps_level_at_60(actual, render_ms, level):
    assert fps_level(60, actual, render_ms) == level


def test_fps_level_follows_the_target():
    assert fps_level(30, 29.0, 31.0) == "amber"
    assert fps_level(30, 25.0, 35.0) == "red"


def test_frame_meter_averages_its_last_frames():
    meter = FrameMeter(60, frames=4)
    assert meter.status() == {"target": 60, "actual": None, "render_ms": None, "headroom": 0.9, "level": "ok"}
    for n in range(10):                         # 50 fps, 18 ms of work: the last 4 frames count
        meter.add(n * 0.02, n * 0.02 + (0.018 if n >= 6 else 0.001))
    status = meter.status()
    assert status["actual"] == pytest.approx(50.0)
    assert status["render_ms"] == pytest.approx(18.0)
    assert status["level"] == "red"


def test_fps_level_takes_its_amber_from_the_headroom():
    assert fps_level(60, 60.0, 13.0, headroom=0.75) == "amber"      # 75% of 16.7 ms is 12.5 ms
    assert fps_level(60, 60.0, 13.0, headroom=0.9) == "ok"


@pytest.mark.parametrize("render_ms, headroom, rate", [
    (5.0, 0.9, 60),
    (15.5, 0.9, 50),            # over 90% of 16.7 ms, under 90% of 20 ms
    (19.0, 0.9, 30),
    (31.0, 0.9, 25),            # over 90% of 33.3 ms
    (50.0, 0.9, 25),            # nothing fits: the slowest
    (15.5, 0.95, 60),
])
def test_auto_rate_is_the_fastest_that_fits_in_the_headroom(render_ms, headroom, rate):
    assert auto_rate(render_ms, headroom) == rate


def test_automatic_holds_a_rate_before_it_changes_it():
    auto = AutoRate(hold=2.0)
    assert auto.rate(0.0, None) == 60                   # nothing measured: the fastest
    assert auto.rate(1.0, 19.0) == 60                   # too soon to change
    assert auto.rate(2.0, 19.0) == 30
    assert auto.rate(3.0, 5.0) == 30                    # held
    assert auto.rate(4.0, 5.0) == 50                    # 60 was too fast just now
    assert auto.rate(61.0, 5.0) == 50
    assert auto.rate(2.0 + live.AUTO_RETRY, 5.0) == 60
    auto.reset()
    assert auto.current == 60


def automatic(card_ms, seconds, auto=None, start=0.0):
    """[(second, rate)] as Automatic moves with a card that needs `card_ms` a frame: the frame thread's own work is
    10 ms, and it waits for the card only while the card is behind, as the app's does."""
    auto, now, moves, measured = auto or AutoRate(), start, [], 0
    while now < start + seconds:
        rate = auto.rate(now, max(10.0, card_ms if card_ms > 1000 / auto.current else 0.0)
                         if measured >= live.METER_FRAMES else None)
        measured += 1
        if not moves or rate != moves[-1][1]:
            moves, measured = [*moves, (round(now), rate)], 0
        now += max(1 / rate, card_ms / 1000)
    return moves


def test_automatic_does_not_go_back_and_forth_when_the_graphics_card_is_what_is_slow():
    """A rate the card can't hold looks as if it fits as soon as the app has left it (#1002: every 2 seconds)."""
    assert automatic(12.0, 600) == [(0, 60)]
    assert automatic(19.0, 60) == [(0, 60), (2, 30), (4, 50)]           # 50 is the fastest this card holds
    moves = automatic(26.0, 600)
    assert moves[:4] == [(0, 60), (2, 30), (4, 50), (6, 30)]
    assert moves[4:] == [(126, 50), (128, 30), (368, 50), (370, 30)]    # one short try, each after twice the wait


def test_automatic_soon_comes_back_from_one_long_frame():
    auto = AutoRate()
    assert auto.rate(0.0, None) == 60 and auto.rate(600.0, 10.0) == 60
    assert auto.rate(601.0, 45.0) == 25                 # a clip took a second to open, and the mean went up
    assert auto.rate(603.0, 10.0) == 50
    assert auto.rate(601.0 + live.AUTO_HITCH, 10.0) == 60
    assert auto.rate(609.0, 19.0) == 30                 # a heavier look after all: now it waits
    assert auto.rate(611.0, 10.0) == 50 and auto.rate(660.0, 10.0) == 50


def test_automatic_comes_back_to_a_rate_once_it_fits_and_at_once_for_another_patch():
    auto = AutoRate()
    assert automatic(26.0, 30, auto)[-1][1] == 30
    assert automatic(12.0, 300, auto, start=30.0) == [(30, 30), (126, 50), (186, 60)]       # a lighter look: a step at a time
    assert automatic(26.0, 30, auto, start=330.0)[-1][1] == 30
    auto.forget()
    assert automatic(12.0, 10, auto, start=360.0)[-1][1] == 60


def test_frame_meter_starts_again_at_a_new_target():
    meter = FrameMeter(60, frames=3)
    for n in range(3):
        meter.add(n / 60, n / 60 + 0.005)
    assert meter.render_ms() == pytest.approx(5.0)
    meter.retarget(30)
    assert meter.status()["target"] == 30 and meter.status()["actual"] is None
    assert meter.render_ms() is None                    # not a full window yet


def test_the_frame_rate_setting_is_checked_kept_and_read_back(tmp_path):
    assert settings.read_frame_rate(tmp_path) == {"rate": 60, "headroom": 0.9, "viewers": 60}
    assert settings.write_frame_rate(tmp_path, {"rate": "auto", "headroom": "0.85", "viewers": "15"}) == {
        "rate": "auto", "headroom": 0.85, "viewers": 15}
    assert settings.read_frame_rate(tmp_path) == {"rate": "auto", "headroom": 0.85, "viewers": 15}
    assert settings.check_frame_rate({"rate": "25"}) == {"rate": 25, "headroom": 0.9, "viewers": 60}
    for bad in ({"rate": 48}, {"rate": "fast"}, {"headroom": 1.5}, {"headroom": 0.2}, {"headroom": True},
                {"rate": 60, "speed": 1}, ["auto"], {"viewers": 0}, {"viewers": 61}, {"viewers": 12.5},
                {"viewers": True}, {"viewers": ""}, {"viewers": "inf"}, {"viewers": "nan"}, {"viewers": 1e400}):
        with pytest.raises(ValueError):
            settings.check_frame_rate(bad)
    (tmp_path / settings.FRAME_RATE).write_text("{not json", encoding="utf-8")
    assert settings.read_frame_rate(tmp_path) == {"rate": 60, "headroom": 0.9, "viewers": 60}      # damaged: the default


def test_run_live_follows_a_changing_rate(monkeypatch):
    """run_live asks for the rate before each frame: frames 0.01 s apart at 100 fps, then 0.02 s
    apart at 50 fps (on a fake clock, as test_lumensynth_outputs' pacing tests)."""
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    host = FakeHost(clock, lambda n: 0.002)
    rates = iter([100, 100, 100])
    live.run_live(host, seconds=0.1, fps=lambda: next(rates, 50))
    gaps = np.diff(host.starts)
    assert gaps[:2] == pytest.approx([0.01, 0.01], abs=1e-3)
    assert gaps[2:] == pytest.approx([0.02] * len(gaps[2:]), abs=1e-3) and len(gaps) >= 4


def test_the_readout_a_controller_shows():
    assert live.fps_readout({"actual": None}) == ""
    status = {"target": 50, "actual": 49.6, "render_ms": 6.4}
    assert live.fps_readout(status) == "50 / 50 fps  6 ms"
    assert live.fps_readout(status, auto=True) == "50 / 50 auto fps  6 ms"


def test_full_screens_spare_frame_is_kept_in_a_file_of_its_own(tmp_path):
    assert settings.read_full_screen(tmp_path) == {"spare": True}
    settings.write_frame_rate(tmp_path, {"rate": 30})
    assert settings.write_full_screen(tmp_path, {"spare": False}) == settings.read_full_screen(tmp_path) == {"spare": False}
    assert settings.read_frame_rate(tmp_path)["rate"] == 30
    for bad in ({"spare": 1}, {"spares": True}, [], None):
        with pytest.raises(ValueError):
            settings.check_full_screen(bad)
    (tmp_path / settings.FULL_SCREEN).write_text("{")
    assert settings.read_full_screen(tmp_path) == {"spare": True}       # damaged: the default


def test_automatic_never_goes_up_while_the_picture_is_showing_and_isnt_put_off_by_one_long_frame():
    auto = AutoRate()
    for t in range(20):
        assert auto.rate(float(t), 40.0 if t in (10, 11) else 8.0, showing=True) == 60      # a clip that opened
    for t in range(20, 30):
        auto.rate(float(t), 28.0, showing=True)
    assert auto.current == 30
    for t in range(30, 3000):
        assert auto.rate(float(t), 5.0, showing=True) == 30
    assert auto.rate(3000.0, 5.0) == 60             # the Full Screen is off: it may try again
