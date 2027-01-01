"""Long work on other threads, kept out of the frames' way (background.py): a job gives way to a frame, for so long
at most, never with the host's lock held, and says what it ran for the frame log; run_live tells it when frames
are over, and has the interpreter change hands sooner while it waits for the next."""
import json
import math
import os
import sys
import threading
import time
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import background  # noqa: E402
from lumensynth import live  # noqa: E402
from lumensynth import patch as patch_file  # noqa: E402
from lumensynth.background import Background  # noqa: E402

LONG = 10.0                     # seconds no test waits for unless it fails


def elsewhere(fn):
    """fn on a thread of its own, as a job's is: (the thread, an event set once it is done)."""
    done = threading.Event()

    def run():
        fn()
        done.set()
    t = threading.Thread(target=run, name="worker", daemon=True)
    t.start()
    return t, done


def a_frame_runs(work):
    work.frame_over(time.perf_counter())        # the next one's time has come


def no_frame_soon(work):
    work.frame_over(time.perf_counter() + LONG)


def test_a_job_waits_for_the_frame_that_runs_and_goes_on_once_it_is_over():
    work, steps = Background(), []
    a_frame_runs(work)

    def page():
        with work.job("the page", most=LONG):
            steps.append("began")
    _, done = elsewhere(page)
    assert not done.wait(0.1) and steps == []
    no_frame_soon(work)
    assert done.wait(LONG) and steps == ["began"]


def test_it_gives_way_between_its_steps_as_the_next_frame_comes_near():
    work, between, go = Background(), threading.Event(), threading.Event()
    no_frame_soon(work)

    def page():
        with work.job("the page", most=LONG):
            between.set()
            go.wait(LONG)
            background.give_way()
    _, done = elsewhere(page)
    assert between.wait(LONG)
    a_frame_runs(work)
    go.set()
    assert not done.wait(0.1)
    no_frame_soon(work)
    assert done.wait(LONG)


def test_a_job_out_of_patience_runs_on_beside_the_frames():
    """A patch whose frames take all their time: the page mustn't stand still for good."""
    work = Background()
    a_frame_runs(work)

    def page():
        with work.job("the page", most=0.05):
            for _ in range(100):
                background.give_way()           # 0.05 s in all, not each time
    began = time.perf_counter()
    _, done = elsewhere(page)
    assert done.wait(LONG) and time.perf_counter() - began < 2


def test_with_no_frames_running_or_the_hosts_lock_held_nothing_waits():
    lock = threading.RLock()
    work = Background(lock)

    def page():
        with work.job("the page", most=LONG):
            background.give_way()
    _, done = elsewhere(page)                   # no frame has run yet
    assert done.wait(LONG / 2)
    a_frame_runs(work)

    def holding():
        with lock, work.job("the page", most=LONG):     # the frame would wait for the lock, and it for the frame
            background.give_way()
    _, done = elsewhere(holding)
    assert done.wait(LONG / 2)


def test_a_job_in_a_job_is_part_of_it_and_the_frame_threads_own_work_is_none():
    work, seen = Background(), []
    a_frame_runs(work)
    with work.job("the page"):                  # on the thread the frames run on
        seen.append(background.current())
    assert seen == [None] and work.spells() == []
    no_frame_soon(work)

    def page():
        with work.job("the page"):
            outer = background.current()
            with work.job("its list"):
                seen.append(background.current() is outer)
                time.sleep(0.002)
        seen.append(background.current())
    _, done = elsewhere(page)
    assert done.wait(LONG) and seen[1:] == [True, None]
    assert [s.name for s in work.spells()] == ["the page"]


def test_what_a_job_ran_is_told_with_its_thread_and_the_cpu_time_it_had():
    work, began, go = Background(), threading.Event(), threading.Event()
    no_frame_soon(work)

    def page():
        with work.job("the page"):
            began.set()
            go.wait(LONG)
    t0 = time.perf_counter()
    _, done = elsewhere(page)
    assert began.wait(LONG)
    (now,) = work.spells()
    assert (now.name, now.thread, now.ended, now.cpu) == ("the page", "worker", math.inf, None) and now.began >= t0
    time.sleep(0.002)                           # (one shorter than SHORT isn't kept)
    go.set()
    assert done.wait(LONG)
    (then,) = work.spells()
    assert now.began == then.began < then.ended <= time.perf_counter() and then.cpu >= 0


def test_a_job_that_fails_is_over():
    work = Background()

    def page():
        try:
            with work.job("the page"):
                raise ValueError("no")
        except ValueError:
            pass
    _, done = elsewhere(page)
    assert done.wait(LONG) and work.running == {}


def test_a_stand_in_host_without_jobs_runs_the_work_as_it_is():
    ran = []
    with background.job(SimpleNamespace(), "the page"):
        background.give_way()
        ran.append(background.current())
    assert ran == [None]


def test_breathing_lets_go_of_the_hosts_lock_before_the_frame_asks_for_it():
    lock = threading.RLock()
    host = SimpleNamespace(lock=lock, frame_due=False)
    work, held, go = Background(lock), threading.Event(), threading.Event()
    no_frame_soon(work)

    def listing():
        with work.job("listing", most=LONG), lock:
            held.set()
            go.wait(LONG)
            Host.breathe(host)
            assert lock._is_owned()             # and has it back after
    _, done = elsewhere(listing)
    assert held.wait(LONG)
    a_frame_runs(work)                          # it hasn't asked: frame_due is False
    go.set()
    assert lock.acquire(timeout=LONG / 2), "the frame can't have the lock"
    lock.release()
    assert not done.wait(0.05)                  # not until the frame is over
    no_frame_soon(work)
    assert done.wait(LONG)


# ---------------------------------------------------------------- run_live
class Frames:
    """A Host of nothing but what run_live asks of one."""
    frame_due, time = False, 0.0

    def __init__(self):
        self.lock = threading.RLock()
        self.background = Background(self.lock)
        self.running, self.showing, self.over = [], [], []
        told = self.background.frame_over

        def frame_over(next_at=math.inf):
            self.over.append(next_at - time.perf_counter())
            told(next_at)
        self.background.frame_over = frame_over

    def set_time(self, t):
        pass

    def run_frame(self):
        self.running.append(sys.getswitchinterval())

    def present(self):
        self.showing.append(sys.getswitchinterval())

    def status(self):
        return {"errors": {}, "outputs": {}}


def test_the_interpreter_changes_hands_sooner_only_while_the_frames_wait():
    """A short switch interval all the time cuts up the frame's own Python as well."""
    was, host = sys.getswitchinterval(), Frames()
    frames, _ = live.run_live(host, seconds=0.1, fps=60)
    assert frames >= 2
    assert host.running == [pytest.approx(was)] * frames
    assert host.showing == [pytest.approx(live.SWITCH_WAITING)] * frames
    assert sys.getswitchinterval() == pytest.approx(was)


def test_the_jobs_are_told_when_the_next_frame_starts_and_that_no_more_come():
    host = Frames()
    frames, _ = live.run_live(host, seconds=0.1, fps=60)
    assert len(host.over) == frames + 1 and host.over[-1] == math.inf
    assert all(left <= 1 / 60 for left in host.over[:-1])
    assert not host.background.near()           # a job after the last frame waits for none


def test_frames_that_fail_leave_the_interval_and_the_jobs_as_they_were():
    was, host = sys.getswitchinterval(), Frames()

    def fails():
        raise RuntimeError("lost the GL context")
    host.run_frame = fails
    with pytest.raises(RuntimeError):
        live.run_live(host, seconds=0.1, fps=60)
    assert sys.getswitchinterval() == pytest.approx(was) and host.over == [math.inf]


# ---------------------------------------------------------------- a job's file
def test_a_patch_written_in_pieces_is_the_same_file(tmp_path, monkeypatch):
    monkeypatch.setattr(patch_file, "PIECES", 7)
    patch = {"format": 3, "name": "Überblendung", "canvas": [1920, 1080], "wires": [], "layout": {},
             "instances": [{"id": f"dial{n}", "params": {"level": n / 7, "on": n % 2 == 0, "file": None}} for n in range(40)]}
    path = tmp_path / "patch.json"
    patch_file.write(str(path), patch)
    assert path.read_text(encoding="utf-8").strip() == json.dumps(patch, indent=2)
    assert patch_file.read(str(path)) == patch
