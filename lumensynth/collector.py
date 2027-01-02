"""Short pauses for Python's garbage collector (docs/research/performance-review.md, choice D).

A full collection looks at every object Python tracks, and stops every thread while it does: with the page
open, one every few seconds, 13 to 17 ms each on the maintainer's PC, more than half a frame at 30 fps.
Nearly all of what it looks at is the app and the running patch, which are in use. gc.freeze() sets
those aside, so the collections Python starts from then on look only at what has been made since.

What is set aside is never collected, so a patch that is replaced would stay in memory for good: each
time the running graph is another (a patch loaded, a live edit landed: ADR 0017), everything is taken
back, collected, and set aside again (tidy). That is a full collection of its own, so it waits for a
moment that doesn't cost a frame (step):
  behind a frame so late that it doesn't show: a patch load's, most often
  in a gap between two frames that is long enough for it, SETTLE after the last change
  or, where no gap is (60 fps, a slower computer), once no Output is on air
Until then nothing piles up: what was set aside holds one replaced patch at most, or TOPS more (below), and the
graphs edits build after it aren't set aside, so Python's own collections free them as ever.

The app goes on making things it keeps (the page's and the controllers' readings, caches). Once one of
Python's own full collections takes LONG, what it left is set aside as well, which costs nothing right
after it (_top_up): TOPS times at most between two tidies. So too while a change waits for a gap that
never comes, on a computer where a tidy takes longer than a frame: each of those collections would
look at all that was made since the patch opened (44 to 74 ms each on a show laptop, one or two a minute).

    collector = Collector(on_air)       on_air(): whether an Output shows or sends
    collector.step(graph, left)         after each frame, on the frame thread: run_live
    collector.close()                   the frames have ended: nothing stays set aside

Collections notes every collection as it happens, for the frame log and the tools that time frames.
"""
import gc
import logging
import threading
import time
from collections import deque

SETTLE = 2.0            # seconds after a change before a gap is looked for: a run of edits is tidied once,
                        # and what a patch opens in its first moments is set aside with it
LOOK = 0.5              # seconds between looks at whether an Output is on air, while no gap is long enough
HIDDEN = 5              # a frame this many times as late as a tidy takes hides it
MARGIN, SPARE = 1.3, 0.002      # a gap is long enough at this many times what the last one took, and this much (s) more
GUESS = 0.020           # seconds a tidy takes, before the first
LONG = 0.003            # seconds: a full collection that took this has enough new things to look at to set aside
TOPS = 3                # so what comes to be unused among them, before the next tidy frees it, stays little

log = logging.getLogger(__name__)


class Collector:
    def __init__(self, on_air=lambda: True, now=time.monotonic):
        self.on_air, self.now = on_air, now
        self.took = GUESS               # seconds the last tidy took
        self.tidied = 0                 # how many there have been
        self._graph = None              # the graph running as of the last step
        self._at = None                 # when to look for a gap from, or None: nothing has changed since the last tidy
        self._look = 0.0                # when to ask on_air again
        self._long = Collections(keep=8, least=LONG)    # Python's own, from the first tidy on
        self._tops = 0                  # how often _top_up has set things aside since the last tidy
        self.failed = False             # something here failed: it does nothing more, and Python collects as ever

    def step(self, graph, left):
        """A frame has run `graph`, and the next is due in `left` seconds (less than 0: it is late). What
        fails here ends no frame: it is logged, once, and the collector stops."""
        if self.failed:
            return
        try:
            self._step(graph, left)
        except Exception:
            self.failed = True
            log.exception("the collector stopped; the frames go on with Python's own collections")
            self.close()

    def _step(self, graph, left):
        changed = graph is not self._graph
        if self._at is None and not changed:
            if self._long.rows:
                self._top_up()
            return
        now = self.now()
        if self._long.rows:
            if not changed and now >= self._at:
                self._top_up()              # the change has settled, and no gap has been long enough yet
            else:
                self._long.rows.clear()
        if changed:
            self._graph, self._at, self._look = graph, now + SETTLE, 0.0
            if -left >= HIDDEN * self.took:
                self.tidy()
        elif now >= self._at:
            if not gc.isenabled():      # a layout is being read (touchosc_wire.tree), and its many objects would
                return                  # make this one long, and every gap after it seem too short
            if left < MARGIN * self.took + SPARE:
                if now < self._look:
                    return
                self._look = now + LOOK
                if self.on_air():
                    return
            self.tidy()
            self._at = None

    def _top_up(self):
        full = any(generation == 2 for _, _, generation in list(self._long.rows))
        self._long.rows.clear()
        if full and self._tops < TOPS:
            gc.freeze()
            self._tops += 1
            log.debug("%d objects set aside", gc.get_freeze_count())

    def tidy(self):
        """Free what nothing uses, and set the rest aside."""
        began = time.perf_counter()
        gc.unfreeze()
        found = gc.collect()
        gc.freeze()
        self.took = time.perf_counter() - began
        self.tidied += 1
        self._tops = 0
        self._long.start()
        self._long.rows.clear()                 # (this one's own)
        log.debug("collected %d objects, %d set aside, in %.1f ms", found, gc.get_freeze_count(), 1000 * self.took)

    def close(self):
        self._graph = self._at = None
        self._long.stop()
        gc.unfreeze()


class Collections:
    """Every garbage collection, on any thread, between start() and stop(): `rows` of (when it began, seconds,
    generation), the newest `keep` of those that took `least` seconds or more."""

    def __init__(self, keep=None, least=0.0):
        self.rows, self.least = deque(maxlen=keep), least
        self._at = {}

    def start(self):
        if self not in gc.callbacks:
            gc.callbacks.append(self)

    def stop(self):
        if self in gc.callbacks:
            gc.callbacks.remove(self)

    def __call__(self, phase, info):
        if phase == "start":
            self._at[threading.get_ident()] = time.perf_counter()
            return
        at = self._at.pop(threading.get_ident(), None)
        if at is not None and (took := time.perf_counter() - at) >= self.least:
            self.rows.append((at, took, info["generation"]))
