"""The freeze report (#429): when the frame thread hasn't finished a frame for STALL seconds, every
thread's Python stack, with the threads' names, goes to the log (logfile.py, so the windowed exe's
logs/lumensynth.log has it too), once per stall; when frames come back, a line saying how long
they stopped. Help > Show the log folder finds it.

    watchdog = Watchdog("frames")   then watchdog.start()
    watchdog.beat()                 after each frame, from the frame thread: one attribute store
    watchdog.stop()

A thread of its own looks every POLL seconds, so a frame costs nothing more than beat(). It
counts only the time it was awake to see, so a computer that slept (a laptop's lid shut) doesn't
look like a stall. A hang that holds the GIL (inside a C call that doesn't release it) stops this
thread too, and leaves no report: --self-test's faulthandler covers that case (__main__.py).
Any 5 s without a frame is reported, a slow patch load's shader compiles too: the stacks say which."""
import logging
import sys
import threading
import time
import traceback

STALL = 5.0         # seconds without a frame before the stacks are logged
POLL = 0.5          # seconds between the watchdog's looks

log = logging.getLogger(__name__)


class Watchdog:
    def __init__(self, what, stall=STALL, poll=POLL, clock=time.monotonic):
        self.what = what                # what stalls, for the log's lines ("frames")
        self.clock = clock
        self.stall, self.poll = stall, poll
        self._beat = None               # clock() at the last beat, None before the first
        self._stop = threading.Event()  # a new one each start(): a thread stop() gave up on stays stopped
        self._thread = None

    def beat(self):
        """A frame finished. Cheap: it runs every frame."""
        self._beat = self.clock()

    def start(self):
        self._beat = self.clock()       # what runs before the first frame counts too
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, args=(self._stop,), name=f"{self.what}-watchdog",
                                        daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(self.poll * 4)
        self._thread = None

    def _watch(self, stop):
        seen = self._beat               # the last beat this thread has seen
        stalled = 0.0                   # seconds awake since then
        reported = False                # this stall's stacks are in the log
        looked = self.clock()
        while not stop.wait(self.poll):
            now = self.clock()
            awake, looked = min(now - looked, 2 * self.poll), now     # a longer gap: the computer slept
            beat = self._beat
            if beat != seen:
                if reported:
                    log.warning("%s resumed after %.1f s", self.what, beat - seen)
                seen, stalled, reported = beat, 0.0, False
                continue
            stalled += awake
            if stalled >= self.stall and not reported:
                reported = True
                log.warning("%s stalled: no frame for %.1f s; every thread's stack:\n%s",
                            self.what, now - seen, stacks(skip=threading.get_ident(), first=self.what))


def stacks(skip=None, first=None):
    """Every thread's Python stack but `skip`'s (a thread id), each under its name and id, the
    thread named `first` first, then by name."""
    names = {t.ident: t.name for t in threading.enumerate()}
    parts = []
    order = lambda kv: (names.get(kv[0]) != first, names.get(kv[0], ""))    # noqa: E731
    for ident, frame in sorted(sys._current_frames().items(), key=order):
        if ident == skip:
            continue
        parts.append(f'Thread "{names.get(ident, "?")}" ({ident}):\n'
                     + "".join(traceback.format_stack(frame)))
    return "\n".join(parts)
