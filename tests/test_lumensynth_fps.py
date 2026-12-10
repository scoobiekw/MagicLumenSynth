"""The FPS on the status line (live.py): FrameMeter's rolling average and fps_level's colours."""
import os
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lumensynth import live, settings  # noqa: E402
from lumensynth.live import AutoRate, FrameMeter, auto_rate, fps_level  # noqa: E402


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
    assert auto.rate(4.0, 5.0) == 60
    auto.reset()
    assert auto.current == 60


def test_frame_meter_starts_again_at_a_new_target():
    meter = FrameMeter(60, frames=3)
    for n in range(3):
        meter.add(n / 60, n / 60 + 0.005)
    assert meter.render_ms() == pytest.approx(5.0)
    meter.retarget(30)
    assert meter.status()["target"] == 30 and meter.status()["actual"] is None
    assert meter.render_ms() is None                    # not a full window yet


def test_the_frame_rate_setting_is_checked_kept_and_read_back(tmp_path):
    assert settings.read_frame_rate(tmp_path) == {"rate": 60, "headroom": 0.9}
    assert settings.write_frame_rate(tmp_path, {"rate": "auto", "headroom": "0.85"}) == {"rate": "auto", "headroom": 0.85}
    assert settings.read_frame_rate(tmp_path) == {"rate": "auto", "headroom": 0.85}
    assert settings.check_frame_rate({"rate": "25"}) == {"rate": 25, "headroom": 0.9}
    for bad in ({"rate": 48}, {"rate": "fast"}, {"headroom": 1.5}, {"headroom": 0.2}, {"headroom": True},
                {"rate": 60, "speed": 1}, ["auto"]):
        with pytest.raises(ValueError):
            settings.check_frame_rate(bad)
    (tmp_path / settings.FRAME_RATE).write_text("{not json", encoding="utf-8")
    assert settings.read_frame_rate(tmp_path) == {"rate": 60, "headroom": 0.9}      # damaged: the default


def test_run_live_follows_a_changing_rate(monkeypatch):
    """run_live asks for the rate before each frame: frames 0.01 s apart at 100 fps, then 0.02 s
    apart at 50 fps."""

    class Host:
        lock = threading.Lock()
        time = 0.0

        def set_time(self, t):
            pass

        def run_frame(self):
            pass

    monkeypatch.setattr(live, "report", lambda host: None)
    starts = []
    rates = iter([100, 100, 100, 50, 50, 50, 50])
    t0 = time.perf_counter()
    live.run_live(Host(), seconds=0.09, fps=lambda: next(rates, 50),
                  each_frame=lambda n: starts.append(time.perf_counter() - t0))
    gaps = [b - a for a, b in zip(starts, starts[1:])]
    assert gaps[0] == pytest.approx(0.01, abs=0.007)
    assert gaps[-1] == pytest.approx(0.02, abs=0.007)
