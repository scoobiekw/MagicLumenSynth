"""The freeze report (lumensynth/stall.py, #429): when the frame thread stops finishing frames, every
thread's stack goes to the log file once, then a line when frames resume. A stand-in Host whose
frame blocks plays the stalled frame thread, run by the live loop as the app runs it."""
import logging
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import live  # noqa: E402
from lumensynth import logfile  # noqa: E402
from lumensynth import stall  # noqa: E402

STALL, POLL = 0.4, 0.05


@pytest.fixture
def log_path(tmp_path):
    """The log file, set up as the app does, and the root logger put back after."""
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    hooks = sys.excepthook, threading.excepthook
    yield logfile.setup(tmp_path)
    for h in root.handlers:
        if h not in handlers:
            h.close()
    root.handlers[:] = handlers
    root.setLevel(level)
    sys.excepthook, threading.excepthook = hooks


def read(path):
    for h in logging.getLogger().handlers:
        h.flush()
    with open(path, encoding="utf-8") as f:
        return f.read()


class BlockingService:
    """Stands in for a module's service that hangs: from frame `at` on, run_frame waits until
    released."""

    def __init__(self, at):
        self.at, self.frames = at, 0
        self.blocked, self.release = threading.Event(), threading.Event()

    def wait_for_the_projector_window(self):
        self.blocked.set()
        self.release.wait(10)


class FakeHost:
    def __init__(self, service=None):
        self.lock = threading.RLock()
        self.time = 0.0
        self.service = service
        self.frames = 0

    def set_time(self, t):
        self.time = t

    def run_frame(self):
        self.frames += 1
        if self.service is not None and self.frames == self.service.at:
            self.service.wait_for_the_projector_window()

    def status(self):
        return {"errors": {}, "outputs": {}}


def run_frames(host, watchdog, stop):
    """The app's frame thread, as App._frames runs it: named "frames", beating after each frame."""
    def frames():
        watchdog.start()
        try:
            live.run_live(host, fps=60, stop=stop, each_frame=lambda n: watchdog.beat())
        finally:
            watchdog.stop()
    t = threading.Thread(target=frames, name="frames", daemon=True)
    t.start()
    return t


def wait_for(predicate, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def test_a_stalled_frame_thread_logs_every_threads_stack_once_then_when_it_resumed(log_path):
    service = BlockingService(at=10)
    host, stop = FakeHost(service), threading.Event()
    t = run_frames(host, stall.Watchdog("frames", stall=STALL, poll=POLL), stop)
    try:
        assert service.blocked.wait(5)
        assert wait_for(lambda: "frames stalled" in read(log_path))
        time.sleep(STALL * 3)                   # still stalled: no second report
        service.release.set()
        assert wait_for(lambda: "frames resumed after" in read(log_path))
    finally:
        service.release.set()
        stop.set()
        t.join(5)
    text = read(log_path)
    assert text.count("frames stalled: no frame for") == 1     # (the stacks quote this test too)
    report = text[text.index("frames stalled"):text.index("frames resumed")]
    assert 'Thread "frames"' in report and "wait_for_the_projector_window" in report
    assert report.index('Thread "frames"') < report.index('Thread "MainThread"')    # the stalled one first
    assert 'Thread "MainThread"' in report      # every thread, not only the stalled one
    assert 'Thread "frames-watchdog"' not in report     # but not the watchdog's own
    resumed = float(text.split("frames resumed after ")[1].split(" s")[0])
    assert resumed >= STALL * 3


def test_a_normal_run_logs_nothing(log_path):
    host, stop = FakeHost(), threading.Event()
    t = run_frames(host, stall.Watchdog("frames", stall=STALL, poll=POLL), stop)
    time.sleep(STALL * 3)
    stop.set()
    t.join(5)
    assert host.frames > 10
    assert "stalled" not in read(log_path) and "resumed" not in read(log_path)


def test_time_the_watchdog_was_not_awake_for_does_not_count(log_path, monkeypatch):
    """A laptop that slept: the clock jumps, but the watchdog saw no stall."""
    clock = [1000.0]
    watchdog = stall.Watchdog("frames", stall=STALL, poll=POLL, clock=lambda: clock[0])
    looks = threading.Semaphore(0)
    real_wait = watchdog._stop.wait

    def wait(timeout):
        looks.release()
        return real_wait(0.01)
    monkeypatch.setattr(watchdog._stop, "wait", wait)
    watchdog.start()
    looks.acquire()
    clock[0] += 3600                            # an hour asleep, in one look
    for _ in range(3):
        looks.acquire()
    watchdog.stop()
    assert "stalled" not in read(log_path)


def test_stacks_names_each_thread():
    started, done = threading.Event(), threading.Event()

    def parked_in_here():
        started.set()
        done.wait(5)
    t = threading.Thread(target=parked_in_here, name="projector-2")
    t.start()
    started.wait(5)
    try:
        text = stall.stacks()
    finally:
        done.set()
        t.join()
    assert 'Thread "projector-2"' in text and "parked_in_here" in text
