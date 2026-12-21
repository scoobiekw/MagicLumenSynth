"""Camera-mapping scans in the tests timed by camera frames, not wall-clock seconds (#740, #748,
#749). The scan times its settle, latency watch, holds and a set's flash by its FrameTap's clock;
on a loaded runner few frames come in a wall-clock second, so a watch of 0.3 s could be filled
by one frame, still black, and a hold could end before the pattern reached the camera."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lumensynth import scanner  # noqa: E402


class FrameTimed(scanner.FrameTap):
    """A tap whose clock is the camera frames it has been handed, at 30 a second: the scan's
    settle, latency and holds counted in frames the host ran, however slowly they come."""
    FPS = 30

    def __init__(self):
        self.frames = 0
        super().__init__(clock=lambda: self.frames / self.FPS)

    def put(self, image, swizzle="RGBA"):
        self.frames += 1                # the frame thread's alone
        super().put(image, swizzle)

    def next_after(self, t, timeout=None, cancel=None):
        """As FrameTap's, but a wait spans frames, which a loaded runner may take seconds to draw:
        the scan's FRAME_WAIT (2 s of wall clock) would fail a 9-frame latency watch at 0.25 s a
        frame. 30 s here only catches a scan that hangs."""
        return super().next_after(t, 30.0 if timeout is None else timeout, cancel)


def frame_timed(monkeypatch):
    """Time scans and scan sets by FrameTimed, quickly: a settle of 3 frames, a latency of up to
    9 and a set's flash of 6."""
    monkeypatch.setattr(scanner, "FrameTap", FrameTimed)
    monkeypatch.setattr(scanner, "SETTLE", 3 / FrameTimed.FPS)
    monkeypatch.setattr(scanner, "LATENCY_MOST", 9 / FrameTimed.FPS)
    monkeypatch.setattr(scanner, "FLASH", 6 / FrameTimed.FPS)
