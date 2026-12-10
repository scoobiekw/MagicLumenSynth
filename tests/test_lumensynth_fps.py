"""The FPS on the status line (live.py): FrameMeter's rolling average and fps_level's colours."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from lumensynth.live import FrameMeter, fps_level  # noqa: E402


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
    assert meter.status() == {"target": 60, "actual": None, "render_ms": None, "level": "ok"}
    for n in range(10):                         # 50 fps, 18 ms of work: the last 4 frames count
        meter.add(n * 0.02, n * 0.02 + (0.018 if n >= 6 else 0.001))
    status = meter.status()
    assert status["actual"] == pytest.approx(50.0)
    assert status["render_ms"] == pytest.approx(18.0)
    assert status["level"] == "red"
