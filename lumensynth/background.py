"""Long work on the threads beside the frames': kept out of the frames' way, and named for the frame log.

Python runs one thread at a time. While another thread works in Python for milliseconds on end (the
page's state, the controllers' layout, a listing of every value), the frame thread waits for the
interpreter whenever it wakes up for a frame, or comes back from a call that let the interpreter go:
up to the switch interval each time (5 ms, unless live.run_live has set it shorter). Work that holds no lock did that
unseen: nothing of it is in anyone's wait for Host.lock.

So such work is a job, and steps aside for the frames:

    with background.job(host, "building the page's state"):
        for ...:
            give_way()          between two of its steps: while a frame runs, or is about to start,
                                the thread sleeps until the frame is over

    host.background.frame_over(next_at)     run_live, after each frame: the jobs go on, until the next is near

A job gives way for `most` seconds in all, then runs on as any thread does: on a patch whose frames take
all their time the page would stand still otherwise. Give way with no lock held that the frame
thread takes: with Host.lock held give_way() does nothing (Host.breathe lets that go first).

What a job ran, its waits for frames left out, is in `rows` and `running`: a late frame's line in the
frame log names the jobs that ran in it (frame_log.py).
"""
import contextlib
import math
import threading
import time
from collections import deque
from typing import NamedTuple

from . import frame_timing

AHEAD = 0.003           # seconds before a frame starts that jobs stop (run_live wakes up 1.5 ms before it)
MOST = 0.2              # seconds a job gives way for in all, unless it says otherwise
KEPT = 256              # spells of work remembered (a listing that gives way has one for each frame it takes)
SHORT = 0.0001          # seconds: a shorter spell holds no one up, and isn't

_mine = threading.local()       # this thread's job


class Spell(NamedTuple):
    """A job at work, between two waits for a frame."""
    began: float            # Background.clock()'s
    ended: float            # inf: still at it
    name: str               # the job's
    thread: str             # its thread's name
    cpu: float | None       # the CPU time it had (frame_timing.thread_count's unit), which leaves out a wait for
                            # a lock or a disk; None while it lasts


class Job:
    """A thread's long work, while it lasts (Background.job)."""

    def __init__(self, work, name, most):
        self.work, self.name, self.left = work, name, most
        self.thread = threading.current_thread().name
        self.since = work.clock()           # when this spell of work began; None while it gives way
        self._count = frame_timing.thread_count()

    def due(self):
        """Whether a frame runs or is about to, and the job has patience left."""
        return self.left > 0 and self.work.near()

    def give_way(self):
        """Wait for the frame that runs or is about to, until it is over."""
        if self.due() and not self.work.holds_lock():
            self.pause()
            began = self.work.clock()
            try:
                self.work.wait(self.left)
            finally:
                self._count = frame_timing.thread_count()
                self.since = self.work.clock()
                self.left -= self.since - began

    def pause(self):
        """Its spell of work is over, and remembered."""
        since, self.since, now = self.since, None, self.work.clock()
        if since is not None and now - since >= SHORT:
            self.work.rows.append(Spell(since, now, self.name, self.thread, frame_timing.thread_count() - self._count))


class Background:
    """A Host's jobs, and when its next frame starts."""

    def __init__(self, lock=None, clock=time.perf_counter):
        """lock: the Host's (an RLock), which a thread mustn't hold while it waits for a frame."""
        self.lock, self.clock = lock, clock
        self.next_at = math.inf             # when the next frame starts, or the one running did; inf: none run
        self.running = {}                   # thread id -> its Job
        self.rows = deque(maxlen=KEPT)      # the Spells of work that ended
        self._frames = None                 # the frame thread's id: what it runs itself never waits
        self._over = threading.Condition()

    # ------------------------------------------------------------ the frame thread
    def frame_over(self, next_at=math.inf):
        """A frame is over, and the next starts at `next_at` (clock()'s; inf: no more come)."""
        with self._over:
            self._frames = threading.get_ident() if next_at < math.inf else None
            self.next_at = next_at
            self._over.notify_all()

    # ------------------------------------------------------------ the other threads
    def near(self):
        """Whether a frame runs, or starts within AHEAD."""
        return self.clock() >= self.next_at - AHEAD

    def holds_lock(self):
        """Whether the calling thread holds the Host's lock."""
        return self.lock is not None and self.lock._recursion_count() > 0

    def wait(self, most):
        """Until the frame is over, `most` seconds at most."""
        with self._over:
            if self.near():                 # (not over since it was asked)
                self._over.wait(most)

    @contextlib.contextmanager
    def job(self, name, most=MOST):
        """The block is long work on this thread, `name` (what it does, in words). A job in a job is part
        of the outer one, and on the frame thread it is a step of its frame: no job."""
        me = threading.get_ident()
        if me == self._frames or getattr(_mine, "job", None) is not None:
            yield
            return
        job = _mine.job = self.running[me] = Job(self, name, most)
        try:
            job.give_way()
            yield
        finally:
            _mine.job = None
            self.running.pop(me, None)
            job.pause()

    def spells(self):
        """Every Spell of work lately. Any thread."""
        rows = list(self.rows)
        for job in list(self.running.values()):
            since = job.since
            if since is not None:
                rows.append(Spell(since, math.inf, job.name, job.thread, None))
        return rows


def job(host, name, most=MOST):
    """host.background.job(name, most), or nothing for a stand-in Host (a test's) without one."""
    work = getattr(host, "background", None)
    return contextlib.nullcontext() if work is None else work.job(name, most)


def current():
    """This thread's Job, or None."""
    return getattr(_mine, "job", None)


def give_way():
    """Between two steps of long work: in a job, wait for the frame that runs or is about to."""
    found = getattr(_mine, "job", None)
    if found is not None:
        found.give_way()
