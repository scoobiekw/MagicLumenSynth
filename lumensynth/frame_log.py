"""The frame log: why each late frame was late, in logs/late-frames.log (the guide's "Which frames
were late, and why" says how to read it).

A frame is late when it takes longer than a frame (1 / the frame rate) from when it could have
started to when its pictures are drawn and sent, or so long with its projector windows' swaps that
the next starts more than half a frame late. For each: how long it took, the frame thread's CPU
time in it, the cause, its slowest steps, and what was different about it (what woke, what was made, a
garbage collection, a source or clip that opened, what the app's log said meanwhile).

    frames = FrameLog(path, host)       then frames.start(about) on the frame thread
    run_live(..., frame_log=frames)     calls ask(), begin(), mark() and end() round each frame
    frames.close()                      writes the summary: how many, when, the top causes

It is always on, so a frame that is on time costs as little as can be: the frame thread notes when each
step began (mark: a name and a time, about 100 a frame in a big patch) and compares one sum with the budget.
Only then does a late frame's list go to a thread of its own, which works out the rest and writes it. That
thread also learns what each step usually takes, from one frame in SAMPLE that was on time: the cause is the step
that took most over its usual, so a module that is always heavy isn't blamed for a camera's stall.

At most LINES late frames a minute are written one by one; the rest of a bad minute is one line with their
number, their causes and the worst of them. With the file's own limit (MAX_BYTES, BACKUPS older files)
that is days of nothing but late frames before the oldest are lost.

A step is one of the host's or the app's, named in words (they have a space), or an instance id: everything
that instance did, a source's receive and an Output's send included.
"""
import logging
import os
import queue
import re
import threading
import time
from collections import Counter
from collections import deque
from typing import NamedTuple

from .collector import Collections
from .frame_timing import ThreadCpu
from .logfile import SharedRotatingFileHandler

NAME = "late-frames.log"
MAX_BYTES, BACKUPS = 4 * 1024 * 1024, 4
LINES = 10              # late frames written one by one in a minute
SAMPLE = 31             # of the frames on time, one in this many teaches what the steps usually take (a prime,
                        # so what only every few frames do, as the previews, is learned too)
LEARN = 0.2             # how much of each such frame goes into the usual
LATE_SHOW = 1.5         # a frame whose projector windows kept it this many frames long is late too
SHOWN = 0.001           # seconds: a step shorter than this isn't worth listing
STEPS = 3               # the slowest steps listed
NOTED = 3               # lines of the app's log listed
BACKLOG = 300           # frames waiting to be written (a disk that hangs): past it they are only counted

STARTING = "waiting to start"           # due, but the frame thread didn't run: another thread had the interpreter
LOCKED = "waiting for the host's lock"  # another thread held Host.lock
BEFORE = "collecting the Viewers' pictures"
VALUES = "moving the values on"
COLLECTION = "garbage collection"
SHOWING = "showing it on the projectors"
OWNER = re.compile(r"owner=(\d+)")

log = logging.getLogger(__name__)


class FrameState(NamedTuple):
    """What a frame may have changed (Host.frame_state), to compare with the frame before's."""
    ran: set                # the instance ids not idle
    made: int               # textures and framebuffers made so far
    compiled: int           # programs compiled so far
    opening: tuple          # the sources opening, (system, name, options) each
    open: tuple             # and those open
    instances: dict         # id -> instance: for their names, and another dict when the graph is another


NO_FRAME = FrameState(set(), 0, 0, (), (), {})       # before a patch


class _Frame(NamedTuple):
    """A frame as the frame thread hands it over."""
    number: int
    at: float               # time.time() as it ended
    marks: list             # [(step, when it began)], from when the frame could have started
    end: float
    budget: float           # seconds
    cpu: float | None       # seconds
    before: FrameState
    after: FrameState
    collections: tuple
    notes: tuple
    holder: str | None      # the thread that held Host.lock
    late: bool              # False: on time, for the usual


class Notes(logging.Handler):
    """The last lines the app logged: (when, text). Opening a source or a clip is one of them."""

    def __init__(self, keep=32):
        super().__init__(logging.INFO)
        self.rows = deque(maxlen=keep)
        self.addFilter(lambda record: record.name.startswith("lumensynth") and record.name != __name__)

    def emit(self, record):
        self.rows.append((time.perf_counter(), record.getMessage().split("\n")[0]))


class FrameLog:
    def __init__(self, path, host, cpu=None, clock=time.perf_counter, wall=time.time):
        self.path, self.host = path, host
        self.clock, self.wall = clock, wall
        self._cpu = cpu                     # a ThreadCpu, made as it starts (on the frame thread)
        self.frames = 0                     # run so far
        self.uncounted = 0                  # late, with BACKLOG others waiting
        self._marks = []
        self._before = NO_FRAME             # the frame before's FrameState
        self._began = None                  # the CPU's count as the frame began
        self._holder = None
        self._collections, self._notes = Collections(keep=64, least=0.0002), Notes()
        self._queue = queue.SimpleQueue()   # _Frames, and None to end
        self._thread = None
        # the writer's own, from here on
        self._file = None
        self._usual = {}                    # step -> seconds
        self._minute, self._written = None, 0       # the minute being written, and its lines so far
        self._more = []                     # its late frames after those: [(seconds, its line)], the worst alone
        self._more_count, self._more_causes = 0, Counter()
        self._late, self._minutes, self._causes = 0, Counter(), Counter()
        self._longest = (0.0, 0.0)          # (seconds, when)
        self._started = 0.0

    # ------------------------------------------------------------ the frame thread
    def start(self, about=""):
        """Begin, on the frame thread; `about` heads the run in the file."""
        if self._cpu is None:
            self._cpu = ThreadCpu(spin=0.05)
        self._started = self.wall()
        self._before = self.host.frame_state()
        self._collections.start()
        logging.getLogger().addHandler(self._notes)
        self.host.mark = self.mark
        self._thread = threading.Thread(target=self._write, args=(about,), name="frame-log", daemon=True)
        self._thread.start()

    def ask(self, ready, lock):
        """The frame could have started at `ready`, and asks for the host's lock now."""
        self._marks = [(STARTING, ready), (LOCKED, self.clock())]
        self._holder = None
        held = repr(lock)                   # an RLock's says which thread has it: the only place that does
        if held.startswith("<locked") and (owner := OWNER.search(held)) is not None:
            self._holder = next((t.name for t in threading.enumerate() if t.ident == int(owner[1])), None)

    def begin(self):
        """The frame has the lock, and its work begins."""
        self._marks.append((BEFORE, self.clock()))
        self._began = self._cpu.count()

    def mark(self, step):
        """What runs from now on is `step`, until the next mark."""
        self._marks.append((step, self.clock()))

    def end(self, budget):
        """The frame is over, its projector windows swapped (SHOWING the last mark)."""
        end, marks = self.clock(), self._marks
        self.frames += 1
        state, before = self.host.frame_state(), self._before
        self._before = state
        late = marks[-1][1] - marks[0][1] > budget or end - marks[0][1] > LATE_SHOW * budget
        if late and self._queue.qsize() >= BACKLOG:
            self.uncounted += 1
        elif late or self.frames % SAMPLE == 0:
            cpu = self._cpu.seconds(self._cpu.count() - self._began) if late else None
            self._queue.put(_Frame(self.frames, self.wall(), marks, end, budget, cpu, before, state,
                                   tuple(self._collections.rows), tuple(self._notes.rows), self._holder, late))

    def close(self, timeout=5.0):
        """The frames have ended: write the summary."""
        if self._thread is None:
            return
        self.host.mark = no_mark
        logging.getLogger().removeHandler(self._notes)
        self._collections.stop()
        self._before = NO_FRAME
        self._queue.put(None)
        self._thread.join(timeout)
        self._thread = None

    # ------------------------------------------------------------ the writer's thread
    def _write(self, about):
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
            handler = SharedRotatingFileHandler(self.path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
        except OSError as e:
            log.warning("no log of late frames (%s): %s", self.path, e)
            handler = logging.NullHandler()
        self._file = logging.Logger("late frames")
        self._file.addHandler(handler)
        self._line(f"== {_when(self._started)}  {about}".rstrip())
        while True:
            try:
                frame = self._queue.get(timeout=60 if self._more_count else None)
            except queue.Empty:             # the bad minute is over, and no late frame since
                self._end_minute()
                continue
            if frame is None:
                break
            try:
                self._take(frame)
            except Exception:               # a frame it can't read mustn't end the log
                log.exception("a late frame")
            del frame                       # (a graph it names may be another by the next one)
        self._end_minute()
        for line in self.summary().split("\n"):
            self._line(line)
        log.info("late frames: %s", self.summary().split("\n")[0].lstrip("= "))
        handler.close()

    def _line(self, text):
        self._file.info("%s", text)

    def _take(self, frame):
        steps, collection = _steps(frame)
        minute = _when(frame.at)[:16]
        if minute != self._minute:
            self._end_minute()
            self._minute, self._written = minute, 0
        if not frame.late:
            for step, seconds in steps.items():
                usual = self._usual.get(step, seconds)
                self._usual[step] = usual + LEARN * (seconds - usual)
            return
        cause = max(steps, key=lambda s: steps[s] - self._usual.get(s, 0.0))
        named = _name(cause, frame.after.instances)
        took = frame.end - frame.marks[0][1]
        self._late += 1
        self._minutes[minute] += 1
        self._causes[named] += 1
        self._longest = max(self._longest, (took, frame.at))
        if self._written < LINES:
            self._written += 1
            self._line(self._describe(frame, steps, collection, cause))
            return
        self._more_count += 1
        self._more_causes[named] += 1
        if not self._more or took > self._more[0]:
            self._more = [took, self._describe(frame, steps, collection, cause)]

    def _end_minute(self):
        if self._more_count:
            self._line(f"{self._minute}  and {self._more_count} more late frames this minute: "
                       f"{_counts(self._more_causes)}. The worst:")
            self._line(self._more[1])
        self._more, self._more_count, self._more_causes = [], 0, Counter()

    def _describe(self, frame, steps, collection, cause):
        """A late frame's line."""
        names, took = frame.after.instances, frame.end - frame.marks[0][1]

        def step(s):
            usual = self._usual.get(s)
            held = f", held by {frame.holder}" if s == LOCKED and frame.holder else ""
            return (f"{_name(s, names)} {_ms(steps[s])}"
                    + (f" (usually {_ms(usual)}{held})" if usual is not None else f" ({held[2:]})" if held else ""))
        slowest = [s for s in sorted(steps, key=steps.get, reverse=True) if steps[s] >= SHOWN][:STEPS]
        parts = [f"frame {frame.number}: {_ms(took)} of {_ms(frame.budget)} ms"
                 + (f", CPU {_ms(frame.cpu)}" if frame.cpu is not None else ""),
                 f"cause: {step(cause)}",
                 "slowest: " + ", ".join(map(step, slowest))]
        was, now = frame.before, frame.after
        if now.instances is not was.instances:
            parts.append(f"a new graph of {len(now.instances)} instances (a patch or a live edit)")
        if woke := [i for i in now.instances if i in now.ran and i not in was.ran]:
            parts.append("woke: " + _few([_name(i, names) for i in woke]))
        made = [f"{n} {what}{'s' if n > 1 else ''}" for n, what in ((now.made - was.made, "picture"),
                                                                    (now.compiled - was.compiled, "program")) if n > 0]
        if made:
            parts.append("made: " + ", ".join(made))
        if collection:
            full = any(g == 2 for g in collection)
            parts.append(f"collection: {'full' if full else 'a small one'}, {_ms(steps.get(COLLECTION, 0.0))}")
        for what, new in (("opening", set(now.opening) - set(was.opening)), ("opened", set(now.open) - set(was.open))):
            if new:
                parts.append(f"{what}: " + _few(sorted(f"{system} {name!r}" for system, name, _ in new)))
        said = [text for at, text in frame.notes if frame.marks[0][1] <= at <= frame.end]
        if said:
            parts.append("log: " + " / ".join(t if len(t) <= 120 else t[:117] + "..." for t in said[-NOTED:]))
        return f"{_when(frame.at)}  " + " | ".join(parts)

    def summary(self):
        """How many frames were late, when, and why: the first line the count."""
        seconds = self.wall() - self._started
        hours, minutes = divmod(round(seconds / 60), 60)
        ran = f"{hours} h {minutes:02d} min" if hours else f"{minutes} min" if minutes else f"{seconds:.0f} s"
        late = self._late + self.uncounted
        if not late:
            return f"== {_when(self.wall())}  {ran}, {self.frames:,} frames, none late"
        took, at = self._longest
        return (f"== {_when(self.wall())}  {ran}, {self.frames:,} frames, {late:,} late "
                f"({100 * late / self.frames:.3g} %), the longest {_ms(took)} ms at {_when(at)}\n"
                f"   causes: {_counts(self._causes)}\n"
                f"   when: {_counts(self._minutes)}"
                + (f"\n   {self.uncounted:,} of them came faster than they could be written" if self.uncounted else ""))


def no_mark(step):
    """Host.mark without a frame log."""


def _steps(frame):
    """({step: seconds}, the generations of the collections in it), the time of those collections, which stop
    every thread, taken out of the steps they fell in and given to one of their own."""
    steps, marks = {}, [*frame.marks, (None, frame.end)]
    found = [(a, a + s, g) for a, s, g in frame.collections if a < frame.end and a + s > marks[0][1]]
    for (step, began), (_, ended) in zip(marks, marks[1:]):
        inside = sum(max(0.0, min(b, ended) - max(a, began)) for a, b, _ in found)
        steps[step] = steps.get(step, 0.0) + ended - began - inside
        if inside:
            steps[COLLECTION] = steps.get(COLLECTION, 0.0) + inside
    return steps, [g for _, _, g in found]


def _name(step, instances):
    inst = instances.get(step)
    return step if inst is None else f"{inst.name} ({step})"


def _ms(seconds):
    return f"{1000 * seconds:.1f}"


def _when(t):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))


def _few(names, most=6):
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def _counts(counter, most=6):
    found = counter.most_common(most)
    rest = counter.total() - sum(n for _, n in found)
    return ", ".join([f"{what} {n}" for what, n in found] + ([f"others {rest}"] if rest else []))
