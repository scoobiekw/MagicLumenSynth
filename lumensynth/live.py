"""The live run: frames paced at 60 fps, the clock following the wall clock (#55). The app
(app.py) and the headless run (python -m lumensynth --headless) both run frames through it."""
import collections
import contextlib
import ctypes
import sys
import threading
import time

import numpy as np

from . import frame_timing
from .frame_log import SHOWING
from .frame_log import VALUES

FPS = 60
YIELD = 0.001           # seconds a late frame waits for control messages before it takes Host.lock
METER_FRAMES = 30       # frames the FrameMeter averages over (half a second at 60 fps)
RATES = (60, 50, 30, 25)    # the frame rates offered (Resolume's), fastest first
AUTO = "auto"               # the frame rate setting that picks one of RATES (auto_rate)
HEADROOM = 0.9              # default share of a frame the work may take before it counts as tight
HEADROOMS = (0.7, 0.75, 0.8, 0.85, 0.9, 0.95)   # the headrooms the Settings menu offers
AUTO_HOLD = 2.0             # seconds Automatic keeps a rate before it may change it again
AUTO_RETRY, AUTO_RETRY_MOST = 60.0, 960.0   # seconds before a rate that was too fast is tried again: twice as long each time
AUTO_SURE = 5.0             # seconds a rate is too fast before Automatic lowers it while a Full Screen shows
AUTO_HITCH = 5.0            # ... and the first time, when it had held for AUTO_RETRY: it may have been one long frame
CPU_FRAMES = 120            # frames FrameCost averages over (2 s at 60 fps: thread_time's 15.6 ms steps even out)
GPU_LAG = 4                 # frames FrameCost waits before it reads a frame's GPU time


def fps_level(target, actual, render_ms, headroom=HEADROOM):
    """How the status line colours the FPS: "red" when a frame's work takes longer than a frame
    (1/target) and the fps is below target, "amber" when it takes over `headroom` of a frame,
    "ok" otherwise (and while nothing is measured yet)."""
    if not target or actual is None or render_ms is None:
        return "ok"
    frame_ms = 1000.0 / target
    if render_ms > frame_ms and actual < target:
        return "red"
    return "amber" if render_ms > headroom * frame_ms else "ok"


def auto_rate(render_ms, headroom=HEADROOM, rates=RATES):
    """Automatic's choice: the fastest of `rates` whose frame the work fits in within
    `headroom`, or the slowest when none does."""
    fits = [r for r in rates if render_ms <= headroom * 1000.0 / r]
    return max(fits) if fits else min(rates)


def fps_readout(status, auto=False):
    """A FrameMeter status as a controller shows it (/lumensynth/fps): "60 / 60 fps  6 ms",
    in whole numbers so it changes only now and then; "auto" after the target when Automatic
    chose it; "" until something is measured."""
    if status["actual"] is None:
        return ""
    target = f"{status['target']}{' auto' if auto else ''}"
    return f"{status['actual']:.0f} / {target} fps  {status['render_ms']:.0f} ms"


class AutoRate:
    """Automatic, over time: starts at the fastest rate and moves to auto_rate's choice for the
    measured render time, keeping each rate at least `hold` seconds (and until a full meter
    window was measured at it). rate(now, render_ms) -> the rate to run at.

    The render time is the frame thread's, and a busy graphics card shows in it only while the card
    is behind: at 60 fps the thread waits for it, at 30 fps it doesn't, and 60 looks as if it fits
    again. So a rate that was too fast isn't tried again for AUTO_RETRY seconds, twice as long each
    time one fails at once, and the next faster one only when it has held for AUTO_RETRY; until forget():
    another patch or canvas. (On a laptop whose card needed about
    20 ms a frame, Automatic went up to 60 and back down every 2 seconds, and a third of the frames
    were late.) The card's own time (FrameCost) doesn't decide it: a card with little to do slows
    its clock down, so at 30 fps the same passes can read three times as long.

    While the picture is `showing` on a Full Screen it only goes down, and only for a rate that has been
    too fast for AUTO_SURE seconds on end: a try at a faster one costs frames the audience sees."""

    def __init__(self, rates=RATES, hold=AUTO_HOLD):
        self.rates, self.hold = rates, hold
        self.reset()

    def reset(self):
        """Start again from the fastest rate."""
        self.current, self._since = max(self.rates), None
        self._slow = None                           # while showing: since when the rate has been too fast
        self.forget()

    def forget(self):
        """What was too fast no longer counts: the patch or the canvas is another."""
        self._failed, self._again = None, 0.0       # the slowest rate that was too fast, and when to try it again
        self._wait = AUTO_RETRY                     # seconds to wait after the next that is

    def rate(self, now, render_ms, headroom=HEADROOM, showing=False):
        if self._since is None:
            self._since = now
        if render_ms is not None and now - self._since >= self.hold:
            rates = self.rates
            if self._failed is not None:
                rates = [r for r in rates if r < self._failed or r == self._failed and now >= self._again]
            chosen = auto_rate(render_ms, headroom, rates)
            if showing:
                self._slow = None if chosen >= self.current else now if self._slow is None else self._slow
                if self._slow is None or now - self._slow < AUTO_SURE:
                    return self.current
            self._slow = None
            if chosen < self.current:
                if now - self._since >= AUTO_RETRY:     # it held until now: a clip that opened, or a heavier look
                    self._wait = AUTO_HITCH
                self._failed, self._again = self.current, now + self._wait
                self._wait = min(max(2 * self._wait, AUTO_RETRY), AUTO_RETRY_MOST)
            elif chosen == self._failed:            # tried again: the next faster one after it, if it holds
                self._failed, self._again = min((r for r in self.rates if r > chosen), default=None), now + AUTO_RETRY
            if chosen != self.current:
                self.current, self._since = chosen, now
        return self.current


class FrameMeter:
    """A rolling average of the frames run_live runs: when each started and how long its work
    took (the frame and each_frame, under Host.lock). Read from any thread."""

    def __init__(self, target, frames=METER_FRAMES, headroom=HEADROOM):
        self.target, self.headroom = target, headroom
        self._frames = collections.deque(maxlen=frames)     # (start, seconds of work)
        self._lock = threading.Lock()

    def add(self, start, end):
        with self._lock:
            self._frames.append((start, end - start))

    def retarget(self, target):
        """Run at another rate from now: the frames timed at the old one are dropped."""
        with self._lock:
            if target != self.target:
                self.target = target
                self._frames.clear()

    def render_ms(self):
        """The mean work per frame in ms once the window is full, else None."""
        with self._lock:
            frames = list(self._frames)
        if len(frames) < self._frames.maxlen:
            return None
        return 1000.0 * sum(work for _, work in frames) / len(frames)

    def status(self):
        """{"target", "actual" (fps), "render_ms", "headroom", "level" (fps_level)}; actual and
        render_ms are None until two frames have run."""
        with self._lock:
            frames, target = list(self._frames), self.target
        actual = render_ms = None
        if len(frames) >= 2 and frames[-1][0] > frames[0][0]:
            actual = (len(frames) - 1) / (frames[-1][0] - frames[0][0])
            render_ms = 1000.0 * sum(work for _, work in frames) / len(frames)
        return {"target": target, "actual": actual, "render_ms": render_ms, "headroom": self.headroom,
                "level": fps_level(target, actual, render_ms, self.headroom)}


class FrameCost:
    """What a frame costs on each side, for the Canvas wizard (canvas_wizard.py, #591): the frame
    thread's CPU time in its work and the GPU's time for its passes, each a mean over the last
    `frames` frames.

    begin() and end() go round the frame's work on the frame thread (App's before_frame and
    each_frame); pass_begin() and pass_end() round each module's passes (Graph._run, with the
    host's GL context current). Each pass is a GL_TIME_ELAPSED query, and a frame's GPU time is
    the sum of its passes': one query round the whole frame would count the time the GPU waits
    for the frame thread to send it work, which on a patch the CPU holds back is most of it. The
    queries are read `lag` frames later, when the GPU is long done with them, so reading never
    makes the frame thread wait, and go back to a pool. The CPU's time is the thread's own
    (time.thread_time: on Windows it moves in 15.6 ms steps, which the mean over many frames
    evens out). A GL error turns the GPU's side off for the run (`gpu_error` says why): the
    frames go on. status() from any thread.

    A pass timed for an instance (pass_begin's `key`) keeps its time, and a frame on which that
    instance holds its picture instead (graph.may_hold: pass_held) counts that time again: the
    wizard sizes the canvas for the patch moving, not for a still one whose passes are skipped."""

    def __init__(self, ctx, frames=CPU_FRAMES, lag=GPU_LAG):
        self.ctx, self.lag = ctx, lag
        self._pool = []                     # queries free to use
        self._frame = []                    # this frame's passes: (key, query), or (key, None) held
        self._last = {}                     # key -> seconds its pass took when last read
        self._key = None                    # the open pass's key
        self._pending = collections.deque()     # earlier frames' lists, oldest first
        self._open, self._depth = None, 0   # the pass being timed (a pass inside it isn't timed again)
        self._began = None
        self._gpu = collections.deque(maxlen=frames)    # seconds
        self._cpu = collections.deque(maxlen=frames)
        self._lock = threading.Lock()
        self.gpu_error = None

    def begin(self):
        if self._open is not None:          # the last frame raised inside a pass: close its query
            self._depth = 1
            self.pass_end()
        self._depth = 0
        self._began = time.thread_time()
        self._frame = []
        if len(self._pending) >= self.lag and self.gpu_error is None:
            done = self._pending.popleft()
            total = 0.0
            try:
                for key, q in done:
                    if q is None:                   # held: its pass's time when it last drew
                        total += self._last.get(key, 0.0)
                        continue
                    took = q.elapsed / 1e9
                    total += took
                    if key is not None:
                        self._last[key] = took
            except Exception as e:                  # moderngl.Error: a driver that won't say
                self._fail(e)
                return
            with self._lock:
                self._gpu.append(total)
            self._pool.extend(q for _, q in done if q is not None)

    def pass_begin(self, key=None):
        """Before a module's passes; `key` (its instance id) keeps its time for pass_held."""
        self._depth += 1
        if self._depth > 1 or self.ctx is None or self.gpu_error is not None:
            return
        self._key = key
        try:
            q = self._pool.pop() if self._pool else self.ctx.query(time=True)
            q.__enter__()
            self._open = q
        except Exception as e:                      # moderngl.Error, or no timer queries here
            self._fail(e)

    def pass_end(self):
        self._depth = max(0, self._depth - 1)
        q = self._open
        if self._depth or q is None:
            return
        self._open = None
        try:
            q.__exit__(None, None, None)
            self._frame.append((self._key, q))
        except Exception as e:
            self._fail(e)

    def pass_held(self, key):
        """In place of a pass: the instance `key` held its picture this frame (graph.may_hold)."""
        if self._depth == 0 and self.ctx is not None and self.gpu_error is None:
            self._frame.append((key, None))

    def end(self):
        if self._began is not None:
            spent = time.thread_time() - self._began
            with self._lock:
                self._cpu.append(spent)
            self._began = None
        if self.gpu_error is None:
            self._pending.append(self._frame)
        self._frame = []

    def _fail(self, e):
        self.gpu_error = f"the GPU's time can't be measured here: {e}"
        self._open, self._frame, self._pending, self._pool = None, [], collections.deque(), []
        with self._lock:
            self._gpu.clear()

    def reset(self):
        """Forget what was measured (a new canvas or patch): the means start again, and the
        frames still in flight are dropped, their queries kept for reuse. Frame thread."""
        while self._pending:
            self._pool.extend(q for _, q in self._pending.popleft() if q is not None)
        self._last = {}
        with self._lock:
            self._gpu.clear()
            self._cpu.clear()

    def status(self):
        """{"gpu_ms", "cpu_ms", "frames" (how many the GPU's mean is over), "gpu_error"}: each
        mean None until a quarter of the window is measured."""
        with self._lock:
            gpu, cpu = list(self._gpu), list(self._cpu)
        enough = max(1, self._gpu.maxlen // 4)
        return {"gpu_ms": 1000.0 * sum(gpu) / len(gpu) if len(gpu) >= enough else None,
                "cpu_ms": 1000.0 * sum(cpu) / len(cpu) if len(cpu) >= enough else None,
                "frames": len(gpu), "gpu_error": self.gpu_error}

    def release(self):
        """Drop the queries (moderngl frees them with the context)."""
        self._pool, self._frame, self._pending, self._open = [], [], collections.deque(), None


def to_srgb8(picture):
    """A linear, premultiplied picture -> sRGB RGBA8 with straight alpha, clipped at 1.0."""
    a = np.clip(picture[..., 3:], 0.0, 1.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        rgb = np.clip(np.where(a > 0, picture[..., :3] / np.maximum(a, 1e-8), 0.0), 0.0, 1.0)
    rgb = np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - 0.055)
    return (np.concatenate([rgb, a], axis=-1) * 255 + 0.5).astype(np.uint8)


def report(host):
    """Print what the performer should know: failed modules, Outputs and what they send as."""
    status = host.status()
    for iid, error in status["errors"].items():
        print(f"{iid}: {error}", file=sys.stderr)
    for iid, out in status["outputs"].items():
        if "sending" not in out:        # a Viewport Out with a projector window and no feed
            continue
        if out["sending"]:
            print(f"{iid}: sending over {out['system'].capitalize()} as {out['sender']!r}")
        elif out.get("waiting"):
            print(f"{iid}: waiting for {out['waiting']}, over {out['system'].capitalize()} as {out['sender']!r}")
        else:
            print(f"{iid}: not sending: {out['error']}", file=sys.stderr)


def run_live(host, seconds=None, fps=FPS, stop=None, clock=None, each_frame=None, meter=None,
             before_frame=None, frame_log=None, collector=None):
    """Run frames paced at `fps` (a number, or a function asked for it before each frame), the clock following the wall clock, for `seconds` (None:
    until Ctrl+C or `stop`, a threading.Event, is set). A frame that starts more than half a
    frame late counts as late, and the frames after it keep their pace from there rather than
    rushing to catch up. clock(): the host's time in seconds (default: from where it is now, on
    the wall clock). each_frame(n) runs right after frame n (from 1), still under Host.lock, so
    no control message lands between the two. before_frame(n) runs under the same lock before
    frame n is run: nothing of it is drawn yet, so reading back what earlier frames drew doesn't
    wait for this one (#505). meter: a FrameMeter told each frame's start and how long its work
    took (before_frame, the frame and each_frame). After that, with the lock free, the frame
    is presented (Host.present: the projector windows' swaps, which wait for a screen's refresh),
    so that wait is neither in the meter's time nor in anyone's wait for the lock (#506).
    frame_log: a started frame_log.FrameLog, told where each frame's time goes. collector: a
    collector.Collector, which may use the time left before the next frame.
    Long work on other threads gives way to each frame (host.background, told when the next one
    starts). Python's switch interval stays as it is: at 0.5 ms, all the time or only while this
    thread waited for its frame, more frames started late with the page and a controller open
    (measured 2027-01-01), and the page's own work took three times as long.
    On Windows the calling thread runs the frames as an MMCSS task (frame_timing, #703).
    Returns (frames run, frames late)."""
    rate = fps if callable(fps) else (lambda: fps)
    frames, late = 0, 0
    fine_timer = sys.platform == "win32"
    if fine_timer:
        ctypes.windll.winmm.timeBeginPeriod(1)          # 1 ms sleeps, not 15.6 ms
    raised = contextlib.ExitStack()
    background = getattr(host, "background", None)      # (a test's host has none)
    try:
        raised.enter_context(frame_timing.frame_thread())   # an MMCSS task: starts on time under load (#703)
        start = due = ended = time.perf_counter()
        period = 1.0 / rate()
        if clock is None:
            start_clock = host.time
            clock = lambda: start_clock + time.perf_counter() - start     # noqa: E731
        while seconds is None or (now := time.perf_counter()) - start < seconds - period / 2:
            if stop is not None and stop.is_set():
                break
            if frames and time.perf_counter() >= due:
                # Due already (running late): let a control message waiting for Host.lock take it
                # first. The lock isn't fair, and without a pause this thread takes it straight
                # back: on a slow renderer the page and OSC waited many frames (macOS's software GL).
                time.sleep(YIELD)
            ready = max(due, ended)         # when this frame could have started
            while (now := time.perf_counter()) < due:
                if due - now > 0.002:
                    time.sleep(due - now - 0.0015)
            if now - due > period / 2:
                late += 1
                due = now                   # keep the pace from here rather than rushing
            host.frame_due = True           # a long listing on another thread lets go of the lock (Host.breathe)
            if frame_log is not None:
                frame_log.ask(ready, host.lock)
            with host.lock:
                host.frame_due = False
                if frame_log is not None:
                    frame_log.begin()
                began = time.perf_counter()
                if before_frame is not None:
                    before_frame(frames + 1)
                if frame_log is not None:
                    frame_log.mark(VALUES)
                host.set_time(clock())
                host.run_frame()
                frames += 1
                if each_frame is not None:
                    each_frame(frames)
                if meter is not None:
                    meter.add(began, time.perf_counter())
            if frame_log is not None:
                frame_log.mark(SHOWING)
            host.present()
            period = 1.0 / rate()
            due += period
            if frame_log is not None:
                frame_log.end(period)
                ended = time.perf_counter()
            if background is not None:
                background.frame_over(due)
            if frames == 1:
                report(host)
            if collector is not None:
                collector.step(host.graph, due - time.perf_counter())
    except KeyboardInterrupt:
        pass
    finally:
        if background is not None:
            background.frame_over()
        raised.close()
        if fine_timer:
            ctypes.windll.winmm.timeEndPeriod(1)
    return frames, late
