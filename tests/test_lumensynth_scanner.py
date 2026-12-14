"""Camera-assisted mapping's capture loop (#342): a Scan against a simulated camera on virtual
time, which watches the projector through a homography with a set latency, a set frame rate and
frames that come stale or half updated; its camera lock; its files."""
import threading

import cv2
import numpy as np
import pytest

from lumensynth import scan
from lumensynth import scanner

PROJECTOR = (640, 400)
CAMERA = (800, 600)
H = cv2.getPerspectiveTransform(                     # projector px -> camera px
    np.float32([[0, 0], [640, 0], [640, 400], [0, 400]]),
    np.float32([[90, 70], [720, 40], [750, 560], [60, 520]]))


class Camera:
    """A FrameTap on virtual time: frames every `frame_time` s; each shows the pattern that was
    on the projector `latency` s before it (none: dark), warped by H, over room light, with noise.
    `stale`: frame numbers still showing the pattern before; `torn`: frame numbers whose bottom
    half still shows it; `frozen`: the frame number from which every frame is that one."""

    def __init__(self, latency=0.12, frame_time=1 / 30, stale=(), torn=(), sees=True, on_show=None, frozen=None):
        self.frozen = frozen                            # a frame number from which the picture never changes
        self.latency, self.frame_time = latency, frame_time
        self.stale, self.torn, self.sees, self.on_show = set(stale), set(torn), sees, on_show
        self.now = 0.0
        self.shown = [(-1.0, None)]
        self.rng = np.random.default_rng(5)
        self._cache = {}
        self._frames = {}
        self.shows = 0

    def clock(self):
        return self.now

    def show(self, pattern):
        self.shown.append((self.now, pattern))
        self.shows += 1
        if self.on_show is not None:
            self.on_show(self)

    def _seen(self, pattern):
        if pattern not in self._cache:
            light = np.zeros(PROJECTOR[::-1], np.float32) if pattern is None else scan.draw(pattern, PROJECTOR) / 255.0
            warped = cv2.warpPerspective(light.astype(np.float32), H, CAMERA, flags=cv2.INTER_LINEAR)
            self._cache[pattern] = 0.08 + (0.7 if self.sees else 0.0) * warped
        return self._cache[pattern]

    def _frame(self, k):
        if self.frozen is not None and k > self.frozen:
            return self._frame(self.frozen)[0], k * self.frame_time
        if k not in self._frames:
            t = k * self.frame_time
            on = [p for when, p in self.shown if when <= t - self.latency]
            now, before = self._seen(on[-1]), self._seen(on[-2] if len(on) > 1 else None)
            if k in self.stale:
                seen = before                       # stuck on the pattern before
            elif k in self.torn:
                seen = now.copy()
                seen[CAMERA[1] // 2:] = before[CAMERA[1] // 2:]
            else:
                seen = now
            noisy = np.clip(seen + self.rng.normal(0, 0.01, seen.shape), 0, 1).astype(np.float32)
            self._frames[k] = (noisy, t)
        return self._frames[k]

    def next_after(self, t, timeout=scanner.FRAME_WAIT, cancel=None):
        if cancel is not None and cancel.is_set():
            raise scanner.Cancelled()
        k = int(np.floor(max(t, self.now) / self.frame_time + 1e-6)) + 1     # frame k is at k * frame_time
        self.now = k * self.frame_time
        return self._frame(k)


class Lock(scanner.CameraLock):
    def __init__(self):
        self.calls = []

    def lock(self):
        self.calls.append("lock")

    def restore(self):
        self.calls.append("restore")


def _scan(camera, lock=None):
    s = scanner.Scan(camera.show, camera, PROJECTOR, lock)
    return s, s.run()


def test_a_scan_measures_the_latency_and_decodes_the_projector():
    camera, lock = Camera(latency=0.12), Lock()
    s, result = _scan(camera, lock)
    assert s.state == "done" and lock.calls == ["lock", "restore"]
    assert 0.12 <= result.latency <= 0.12 + camera.frame_time + 1e-9
    assert result.hold == pytest.approx(result.latency + scanner.HOLD_FRAMES * camera.frame_time)
    assert camera.shown[-1][1] is None                  # the Mapping got its picture back
    corr = result.corr
    assert corr.camera_size == CAMERA and corr.size == PROJECTOR
    xs, ys = np.meshgrid(np.linspace(150, 650, 12), np.linspace(120, 480, 9))
    points = np.stack([xs.ravel(), ys.ravel()], -1)
    truth = cv2.perspectiveTransform(points[None].astype(np.float64), np.linalg.inv(H))[0]     # pixel centres, both
    error = np.linalg.norm(scan.lookup(corr, points) - truth, axis=-1)
    assert np.median(error) < 0.5, np.median(error)
    assert s.status()["coverage"] > 0.5


def test_stale_and_torn_frames_are_captured_again():
    every = range(200, 100000, 9)                       # a frame in nine, once the latency is measured
    camera = Camera(stale=every[::2], torn=every[1::2])
    s, result = _scan(camera)
    assert s.state == "done" and result.retries >= 1
    assert np.mean(result.corr.valid) > 0.5


def test_a_camera_that_freezes_fails_the_scan_and_restores_everything():
    camera, lock = Camera(frozen=250), Lock()           # early in the patterns, after the latency
    with pytest.raises(scan.ScanError, match="stale"):
        _scan(camera, lock)
    assert lock.calls == ["lock", "restore"] and camera.shown[-1][1] is None


def test_a_camera_that_doesnt_see_the_projector_says_so():
    camera, lock = Camera(sees=False), Lock()
    s = scanner.Scan(camera.show, camera, PROJECTOR, lock)
    with pytest.raises(scan.ScanError, match="doesn't see the projector"):
        s.run()
    assert s.state == "failed" and "doesn't see" in s.status()["error"]
    assert lock.calls == ["lock", "restore"] and camera.shown[-1][1] is None


def test_a_scan_can_be_cancelled():
    stop = threading.Event()
    camera, lock = Camera(on_show=lambda c: c.shows == 20 and stop.set()), Lock()
    s = scanner.Scan(camera.show, camera, PROJECTOR, lock)
    s.cancel_event = stop
    with pytest.raises(scanner.Cancelled):
        s.run()
    assert s.state == "cancelled" and lock.calls == ["lock", "restore"] and camera.shown[-1][1] is None


def test_a_scan_on_its_thread_reports_when_done():
    camera = Camera()
    done = threading.Event()
    s = scanner.Scan(camera.show, camera, PROJECTOR)
    s.on_done = lambda _: done.set()
    s.start()
    assert done.wait(60) and s.status()["state"] == "done"


def test_the_ptz_lock_holds_focus_exposure_and_white_balance_and_puts_them_back():
    values = {"focus_mode": "auto", "exposure": "shutter_priority", "white_balance": "auto", "gain": 0.3}
    sets = []
    lock = scanner.PtzLock(values.get, lambda k, v: (sets.append((k, v)), values.__setitem__(k, v)))
    lock.lock()
    assert {k: values[k] for k in scanner.LOCKED} == scanner.LOCKED
    lock.restore()
    assert values == {"focus_mode": "auto", "exposure": "shutter_priority", "white_balance": "auto", "gain": 0.3}
    assert ("gain", 0.3) not in sets                    # only the modes are touched
    lock.restore()                                      # twice: nothing more
    assert len(sets) == 6


def test_the_frame_tap_gives_the_first_frame_after_a_time():
    now = [0.0]
    tap = scanner.FrameTap(clock=lambda: now[0])
    for k in range(3):
        now[0] = k * 0.1
        img = np.full((2, 2, 3), 10 * k, np.uint8)
        img[..., 2] = 255                               # red, in OpenCV's BGR
        tap.put(img, "BGR1")
    frame, when = tap.next_after(0.05)
    assert when == pytest.approx(0.1)
    assert frame[0, 0] == pytest.approx((0.2126 * 255 + 0.7152 * 10 + 0.0722 * 10) / 255, abs=1e-5)
    with pytest.raises(scan.ScanError, match="no frame"):
        tap.next_after(1.0, timeout=0.05)
    stop = threading.Event()
    stop.set()
    with pytest.raises(scanner.Cancelled):
        tap.next_after(1.0, cancel=stop)


def test_a_scan_is_kept_and_read_back(tmp_path):
    camera = Camera()
    _, result = _scan(camera)
    path = scanner.path_for(str(tmp_path), "Left: wall")
    assert path.endswith("Left_ wall.npz")
    scanner.save(path, result, {"camera": "HDMI"})
    back, info = scanner.load(path)
    assert info == {"camera": "HDMI"}
    assert (back.corr.xy == result.corr.xy).all() and (back.corr.valid == result.corr.valid).all()
    assert back.corr.size == PROJECTOR and back.latency == pytest.approx(result.latency)
    assert np.abs(back.white - result.white).max() <= 0.5 / 255 + 1e-6
