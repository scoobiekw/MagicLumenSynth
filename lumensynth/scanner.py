"""Camera-assisted mapping's capture loop (#342, stage 1 of #309): a Scan shows scan.py's
patterns on one Mapping's output and keeps the camera frame that shows each, then decodes them
into a Correspondence map. It runs on a thread of its own (Scan.start), so the frame thread keeps
drawing; the host (Host.start_scan) gives it three things:

- `show(pattern)`: put a pattern on the Mapping's output, full screen in place of its surfaces,
  masks and blend (services.MappingService.scan_pattern), or None to give the picture back;
- a FrameTap on the camera's receiver: every new camera frame, with the time it arrived;
- a CameraLock, or none: the camera's focus, exposure and white balance held for the scan and
  put back afterwards (PtzLock: through a PTZ module's own parameters, so through its VISCA
  client, #274).

The loop, all timed by the tap's clock:
1. lock the camera;
2. **latency**: black, then white, LATENCY_TRIES times; the latency is how long after white
   was asked for the camera's mean brightness came within 90 % of where it settled (the largest
   of the tries). The hold, how long each pattern is shown before a frame is kept, is the latency
   plus HOLD_FRAMES camera frames;
3. each pattern (scan.sequence()): shown, and the first frame that arrived a hold after it was
   asked for is kept;
4. **stale frames**: a pattern and its inverse differ wherever the projector lights, so in each
   band down the picture (a frame half updated is stale in some bands only) at least PAIR of the
   lit pixels must read clearly (|pattern − inverse| at least CLEAR of white − black). A pair
   that doesn't is shown and captured again, with the hold a frame longer. For a fine bit
   (past scan.COARSE_BITS), a new pair the same as the last (within SAME) means the stripes are
   just too fine for the camera there, and it is kept (decode's confidence mask and lookup()'s
   fit deal with them); a coarse bit must always read clearly (a frozen camera doesn't).
   Otherwise the pair is checked again, up to
   RETRIES times, and then the scan fails, saying so;
5. whatever happens (done, failed, cancelled), the Mapping gets its picture back and the camera
   its settings.

A scan's result is kept in the settings folder's `scans` folder, one file per Mapping
(save()/load()), so a solve can be redone without scanning again.
"""
import json
import logging
import os
import threading
import time
from collections import deque
from dataclasses import dataclass
from dataclasses import replace

import numpy as np

from . import scan

log = logging.getLogger(__name__)

SETTLE = 0.5            # s: black is shown this long before the latency's white
LATENCY_TRIES = 3
LATENCY_MOST = 1.5      # s: the longest latency there may be (the white is watched this long)
MIN_JUMP = 0.03         # mean brightness, 0..1: white over black below this, the camera doesn't see the projector
HOLD_FRAMES = 2         # camera frames each pattern is held past the latency
BANDS = 8               # the stale check's bands down the picture
CLEAR = 0.25            # ... a pixel reads clearly where |pattern − inverse| is this share of white − black
PAIR = 0.6              # ... the least share of a band's lit pixels that must
SAME = 0.05             # ... two captures of a pair differing by less than this share of white − black are the same
RETRIES = 3             # a stale pair is captured again this many times at most
FRAME_WAIT = 2.0        # s: no camera frame for this long and the scan fails
MIN_LIT = 0.002         # the least share of the camera picture the projector must light
SCANS = "scans"         # the settings folder's folder of scans
LOCKED = {"focus_mode": "manual", "exposure": "manual", "white_balance": "manual"}   # PtzLock


RUNNING = ("ready", "flash", "latency", "scanning", "decoding")   # a Scan's (or ScanSet's) states before it ends
FLASH = 1.0                     # ScanSet's first pass: how long each projector shows white (s)
MARGIN = 8                      # camera px: projectors whose white flashes come this close aren't scanned together (#366)


class Cancelled(Exception):
    """The scan was cancelled."""


def luma(image, swizzle="RGBA"):
    """A camera frame (height, width, channels) uint8 as float32 luma 0..1, its channels in
    `swizzle`'s order (a receiver's: "BGR1" for OpenCV's)."""
    a = np.asarray(image)
    if a.ndim == 2:
        return a.astype(np.float32) / 255.0
    weights = {"R": 0.2126, "G": 0.7152, "B": 0.0722}
    w = np.array([weights.get(c, 0.0) for c in swizzle[:a.shape[2]]], np.float32)
    return (a[..., :len(w)].astype(np.float32) @ w) / 255.0


class FrameTap:
    """Every new frame of one receiver, with the time it arrived (`clock`'s), kept a short while
    (KEEP frames): put() from the frame thread, next_after() from the scan's."""
    KEEP = 8

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._frames = deque(maxlen=self.KEEP)
        self._new = threading.Condition()

    def put(self, image, swizzle="RGBA"):
        with self._new:
            self._frames.append((self.clock(), image, swizzle))
            self._new.notify_all()

    def next_after(self, t, timeout=FRAME_WAIT, cancel=None):
        """(luma, arrival time) of the first frame that arrived after time `t`, waiting for it.
        Raises scan.ScanError after `timeout` s with none, Cancelled once `cancel` is set."""
        deadline = time.monotonic() + timeout
        with self._new:
            while True:
                for when, image, swizzle in self._frames:
                    if when > t:
                        return luma(image, swizzle), when
                if cancel is not None and cancel.is_set():
                    raise Cancelled()
                left = deadline - time.monotonic()
                if left <= 0:
                    raise scan.ScanError(f"no frame from the camera for {timeout:g} s")
                self._new.wait(min(left, 0.1))


class CameraLock:
    """Holds a camera's settings for a scan: lock() before, restore() after (always)."""

    def lock(self):
        pass

    def restore(self):
        pass


class PtzLock(CameraLock):
    """Focus, exposure and white balance held through a PTZ module's parameters (LOCKED: each
    mode manual, which keeps what the camera's automatics last chose) and put back as they were.
    `get(param)` reads a parameter, `set(param, value)` sets it."""

    def __init__(self, get, set):
        self.get, self.set = get, set
        self.saved = None

    def lock(self):
        self.saved = {k: self.get(k) for k in LOCKED}
        for k, v in LOCKED.items():
            self.set(k, v)

    def restore(self):
        if self.saved is not None:
            for k, v in self.saved.items():
                self.set(k, v)
            self.saved = None


@dataclass
class Result:
    """A finished scan: its correspondence map, what the camera saw of white and black (luma),
    the latency and hold it measured (s), and how many frames it captured again."""
    corr: scan.Correspondence
    white: np.ndarray
    black: np.ndarray
    latency: float
    hold: float
    retries: int


def _bands(lit):
    """The rows of each band down the picture with lit pixels enough to judge."""
    return [rows for rows in np.array_split(np.arange(lit.shape[0]), BANDS)
            if lit[rows].sum() >= max(16, 0.01 * lit[rows].size)]


def _clear(plain, inverse, lit, contrast):
    """Whether a pattern and its inverse read clearly in every band (see the module docstring)."""
    for rows in _bands(lit):
        band = lit[rows]
        if (np.abs(plain[rows] - inverse[rows]) >= CLEAR * contrast[rows])[band].mean() < PAIR:
            return False
    return True


def _same(a, b, lit, contrast):
    """Whether two captures of one pattern are the same, in every band."""
    for rows in _bands(lit):
        band = lit[rows]
        if np.abs(a[rows] - b[rows])[band].mean() >= SAME * contrast[rows][band].mean():
            return False
    return True


class Scan:
    """One scan of a Mapping of `size` (its output's width, height): see the module docstring.
    run() does it here; start() on a thread, with status() to watch and cancel() to stop it."""

    def __init__(self, show, tap, size, lock=None):
        self.show, self.tap, self.size = show, tap, tuple(size)
        self.lock = lock or CameraLock()
        self.cancel_event = threading.Event()
        self.state = "ready"            # ready, latency, scanning, decoding, done, failed, cancelled
        self.progress = 0.0             # 0..1 through the patterns
        self.error = None
        self.result = None
        self.latency = self.hold = None
        self.frame_time = 1 / 30
        self.retries = 0
        self._thread = None
        self.on_done = None             # called with the Scan when it ends, on its thread
        self.info = {}                  # what it scans, with what (the Host's)

    def start(self):
        self._thread = threading.Thread(target=self._run_safely, name="scan", daemon=True)
        self._thread.start()
        return self

    def cancel(self):
        self.cancel_event.set()

    def join(self, timeout=None):
        if self._thread is not None:
            self._thread.join(timeout)

    def _run_safely(self):
        try:
            self.run()
        except Exception:
            pass                        # run() kept it in state and error
        finally:
            if self.on_done is not None:
                self.on_done(self)

    def run(self):
        try:
            self.lock.lock()
            try:
                self.result = self._scan()
            finally:
                self.show(None)
                self.lock.restore()
            self.state = "done"
            return self.result
        except Cancelled:
            self.state, self.error = "cancelled", "cancelled"
            raise
        except Exception as e:
            self.state, self.error = "failed", str(e) or type(e).__name__
            raise

    def _now(self):
        return self.tap.clock()

    def _next(self, t):
        return self.tap.next_after(t, cancel=self.cancel_event)

    def _measure_latency(self):
        tries = []
        for _ in range(LATENCY_TRIES):
            self.show(scan.Pattern(scan.BLACK))
            frame, _ = self._next(self._now() + SETTLE)
            base = float(frame.mean())
            self.show(scan.Pattern(scan.WHITE))
            t0 = self._now()
            seen = []
            while not seen or seen[-1][1] - t0 < LATENCY_MOST:
                frame, when = self._next(seen[-1][1] if seen else t0)
                seen.append((float(frame.mean()), when))
            top = seen[-1][0]
            if top - base < MIN_JUMP:
                raise scan.ScanError("the camera doesn't see the projector: its picture hardly changes "
                                     "between black and white")
            tries.append(next(w for m, w in seen if m >= base + 0.9 * (top - base)) - t0)
            gaps = np.diff([w for _, w in seen])
            if len(gaps):
                self.frame_time = float(np.median(gaps))
        self.latency = max(tries)
        self.hold = self.latency + HOLD_FRAMES * self.frame_time

    def _capture(self, pattern):
        self.show(pattern)
        frame, _ = self._next(self._now() + self.hold)
        return frame

    def _scan(self):
        self.state = "latency"
        self._measure_latency()
        self.state = "scanning"
        patterns = scan.sequence(self.size)
        frames = {}
        white = frames[patterns[0]] = self._capture(patterns[0])
        black = frames[patterns[1]] = self._capture(patterns[1])
        contrast = white - black
        lit = contrast >= scan.MIN_RANGE
        if lit.mean() < MIN_LIT:
            raise scan.ScanError("the camera doesn't see the projector: nothing gets brighter under white")
        self._check(lit)
        self.progress = 2 / len(patterns)
        for i in range(2, len(patterns), 2):
            plain, inverse = patterns[i], patterns[i + 1]
            pair = self._capture(plain), self._capture(inverse)
            for attempt in range(RETRIES + 1):
                if _clear(*pair, lit, contrast):
                    break
                if attempt == RETRIES:
                    raise scan.ScanError(f"pattern {plain} kept coming stale from the camera ({RETRIES} tries "
                                         "again); is the camera watching the projector, and the room steady?")
                self.retries += 1
                self.hold += self.frame_time
                again = self._capture(plain), self._capture(inverse)
                if (plain.bit >= scan.COARSE_BITS and _same(again[0], pair[0], lit, contrast)
                        and _same(again[1], pair[1], lit, contrast)):
                    pair = again                # as it was: too fine for the camera there, not stale
                    break
                pair = again
            frames[plain], frames[inverse] = pair
            self.progress = (i + 2) / len(patterns)
        self.state = "decoding"
        return self._decode(frames, white, black)

    def _check(self, lit):
        """Raises scan.ScanError if what the white lit (camera px) can't be scanned so."""

    def _decode(self, frames, white, black):
        corr = scan.decode(frames, self.size)
        return Result(corr, white, black, self.latency, self.hold, self.retries)

    def status(self):
        out = {"state": self.state, "progress": round(self.progress, 3), "error": self.error,
               "latency": self.latency, "hold": self.hold, "retries": self.retries}
        if self.result is not None:
            out["coverage"] = round(self.result.corr.coverage(), 4)
            out["camera_size"] = list(self.result.corr.camera_size)
        return out


class PassScan(Scan):
    """Several projectors the camera sees apart, scanned at once (#366): each shows the same
    patterns (`show` puts one on all of them), and each camera pixel's decode goes to the
    projector whose region holds it (`parts`: {key: (its patterns' size, its region: camera px,
    bool)}; the regions don't overlap: see passes()). The sizes must number their columns and
    rows with the same bits, so the patterns are the same ones; each decodes with its own size.
    Its results are in `results` {key: Result}, as one Scan of each would give them."""

    def __init__(self, show, tap, parts, lock=None):
        sizes = {(scan.bits(w), scan.bits(h)) for (w, h), _ in parts.values()}
        if len(sizes) != 1:
            raise ValueError("projectors scanned together need patterns of the same bits")
        super().__init__(show, tap, next(iter(parts.values()))[0], lock)
        self.parts = parts
        self.results = {}

    def _check(self, lit):
        mine = np.zeros_like(lit)
        for _, region in self.parts.values():
            mine |= region
        stray = int((lit & ~mine).sum())
        if stray > max(16, 0.002 * lit.sum()):          # a flash frame missed some of a projector's light
            raise scan.ScanError(f"{stray} camera px lit by none of the projectors' flashes")

    def _decode(self, frames, white, black):
        for key, (size, region) in self.parts.items():
            c = scan.decode(frames, size)
            valid = c.valid & region
            xy = np.where(valid[..., None], c.xy, -1).astype(c.xy.dtype)
            self.results[key] = Result(scan.Correspondence(xy, valid, c.contrast, c.size),
                                       np.where(region, white, black), black, self.latency, self.hold, self.retries)
        return None


def passes(lit, kinds=None, outputs=None, margin=MARGIN):
    """The passes of a ScanSet that scans projectors the camera sees apart at once (#366):
    `lit` {key: what its white flash lit, camera px (bool)}. Two projectors share a pass only if
    their flashes come no closer than `margin` px, their `kinds` ({key: hashable}: the patterns'
    bits) are the same and their `outputs` ({key: what it shows on}) aren't (one output shows one
    pattern at a time). Each part of projectors that clash only in a chain (a row, however long)
    takes two passes, odd then even, the projectors ordered left to right; others are coloured
    greedily in that order. [[key]], the passes in order, each in `lit`'s order."""
    keys = list(lit)
    kinds, outputs = kinds or {}, outputs or {}
    near = {k: scan.near(lit[k], margin) for k in keys}
    clash = {k: set() for k in keys}
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            if (kinds.get(a) != kinds.get(b) or (outputs.get(a) is not None and outputs.get(a) == outputs.get(b))
                    or (near[a] & lit[b]).any()):
                clash[a].add(b)
                clash[b].add(a)

    def centre(k):
        ys, xs = np.nonzero(lit[k])
        return (float(xs.mean()), float(ys.mean())) if len(xs) else (0.0, 0.0)
    order = sorted(keys, key=centre)
    colour = {}
    for start in order:
        if start in colour:
            continue
        part, queue, two = [start], [start], {start: 0}
        while queue:                            # its connected part, two-coloured if it can be
            k = queue.pop(0)
            for n in sorted(clash[k], key=order.index):
                if n not in two:
                    two[n] = 1 - two[k]
                    part.append(n)
                    queue.append(n)
        if all(two[a] != two[b] for a in part for b in clash[a]):
            colour.update(two)
            continue
        for k in sorted(part, key=order.index):
            used = {colour[n] for n in clash[k] if n in colour}
            colour[k] = next(c for c in range(len(part)) if c not in used)
    out = [[k for k in keys if colour[k] == c] for c in range(max(colour.values(), default=-1) + 1)]
    return [p for p in out if p]


@dataclass
class Target:
    """One projector of a ScanSet (#363): a Mapping, or the part of one a surface covers (a
    splitter's tile). `show(pattern)` puts a pattern on it (None: black; the set's other
    projectors are left as they are), `size` is its patterns' (width, height), `save(result)`
    keeps its result, `kept` says a result is kept already (resume skips it), `output` what it
    shows on (its Mapping: two tiles of one aren't scanned together, #366)."""
    key: str
    name: str
    size: tuple
    show: object
    save: object
    kept: bool = False
    output: object = None


class ScanSet:
    """Several projectors scanned in turn with one camera that doesn't move (#363, stage 2 of
    #309): `blank()` turns every projector of the set black, then each shows white in turn for
    FLASH s (the first pass: which ones the camera sees), then each one seen is scanned (a Scan)
    while the others stay black, and its result saved as it finishes, so a cancelled or failed set
    resumes (`resume`: skip targets whose result is kept). One projector failing doesn't stop the
    others: its error is in status()["failed"]. Started, watched and cancelled like a Scan.

    With `together` (#366), projectors whose flashes the camera sees apart are scanned at once
    (passes(): a row takes two passes, odd then even), each camera pixel's decode given to the
    projector whose flash lit it (within MARGIN / 2 px), so each result is as a scan of it alone
    would give it."""

    def __init__(self, targets, tap, lock=None, blank=None, resume=False, together=False):
        self.targets, self.tap, self.resume, self.together = list(targets), tap, resume, together
        self.lock = lock or CameraLock()
        self.blank = blank or (lambda: [t.show(None) for t in self.targets])
        self.cancel_event = threading.Event()
        self.state, self.progress, self.error = "ready", 0.0, None
        self.current = None             # the projector scanning now: its Scan
        self.target = None              # ... and its Target
        self.done, self.unseen, self.kept, self.failed = [], [], [], {}
        self.lit = {}                   # key -> what its white flash lit (camera px, bool)
        self.passes = []                # [[key]]: the projectors scanned at once, pass by pass
        self.group = []                 # the keys of the pass scanning now
        self.results = {}               # key -> Result
        self.result = None              # (a Scan's field: the set keeps them in results)
        self._thread = None
        self.on_done = None
        self.info = {}

    def start(self):
        self._thread = threading.Thread(target=self._run_safely, name="scan set", daemon=True)
        self._thread.start()
        return self

    def cancel(self):
        self.cancel_event.set()             # the projector scanning now shares it

    def join(self, timeout=None):
        if self._thread is not None:
            self._thread.join(timeout)

    def _run_safely(self):
        try:
            self.run()
        except Exception:
            pass
        finally:
            if self.on_done is not None:
                self.on_done(self)

    def _next(self, t):
        return self.tap.next_after(t, cancel=self.cancel_event)

    def run(self):
        try:
            self.lock.lock()
            try:
                self._run()
            finally:
                self.blank()
                self.lock.restore()
            self.state = "done"
        except Cancelled:
            self.state, self.error = "cancelled", "cancelled"
            raise
        except Exception as e:
            self.state, self.error = "failed", str(e) or type(e).__name__
            raise

    def _run(self):
        todo = []
        for t in self.targets:
            (self.kept if self.resume and t.kept else todo).append(t)
        self.state = "flash"
        self.blank()
        black, _ = self._next(self.tap.clock() + SETTLE)
        seen = []
        for i, t in enumerate(todo):
            t.show(scan.Pattern(scan.WHITE))
            white, _ = self._next(self.tap.clock() + FLASH)
            t.show(None)
            lit = (white - black) >= scan.MIN_RANGE
            self.lit[t.key] = lit
            (seen if lit.mean() >= MIN_LIT else self.unseen).append(t)
            self.progress = 0.1 * (i + 1) / max(1, len(todo))
        if todo:
            self._next(self.tap.clock() + SETTLE)       # the last one dark again
        self.state = "scanning"
        by = {t.key: t for t in seen}
        if self.together:
            self.passes = passes({t.key: self.lit[t.key] for t in seen},
                                 {t.key: (scan.bits(t.size[0]), scan.bits(t.size[1])) for t in seen},
                                 {t.key: t.output for t in seen})
        else:
            self.passes = [[t.key] for t in seen]
        for i, keys in enumerate(self.passes):
            if self.cancel_event.is_set():
                raise Cancelled()
            group = [by[k] for k in keys]
            if len(group) == 1:
                self._alone(group[0])
            else:
                s = PassScan(lambda p, group=group: [t.show(p) for t in group], self.tap,
                             {t.key: (t.size, scan.near(self.lit[t.key], MARGIN // 2)) for t in group})
                s.cancel_event = self.cancel_event
                self.target, self.group, self.current = group[0], keys, s
                try:
                    s.run()
                except scan.ScanError as e:             # light where the flashes showed none, or a stale pair:
                    log.info("scanning %s together failed (%s): one at a time", keys, e)
                    for t in group:                     # ... each one alone, as without `together`
                        self._alone(t)
                else:
                    for t in group:
                        r = s.results[t.key]
                        if ((r.white - r.black) >= scan.MIN_RANGE).mean() < MIN_LIT:
                            self.failed[t.key] = "the camera doesn't see the projector: nothing gets brighter under white"
                        else:
                            self._keep(t, r)
            self.progress = 0.1 + 0.9 * (i + 1) / len(self.passes)
        self.target = self.current = None
        self.group = []
        if not self.done and not self.kept:
            raise scan.ScanError("no projector scanned: " + "; ".join(
                [f"the camera doesn't see {t.name}" for t in self.unseen]
                + [f"{next(t.name for t in self.targets if t.key == k)}: {e}" for k, e in self.failed.items()]))

    def _alone(self, t):
        if self.cancel_event.is_set():
            raise Cancelled()
        s = Scan(t.show, self.tap, t.size)
        s.cancel_event = self.cancel_event          # a cancel between projectors reaches the next one
        self.target, self.group, self.current = t, [t.key], s
        try:
            result = s.run()
        except scan.ScanError as e:
            self.failed[t.key] = str(e)
        else:
            self._keep(t, result)

    def _keep(self, t, result):
        self.results[t.key] = result
        t.save(result)
        self.done.append(t.key)

    def status(self):
        now = self.current
        progress = self.progress
        if now is not None and now.state in RUNNING:
            progress += 0.9 * now.progress / max(1, len(self.passes))
        out = {"state": self.state if now is None or now.state not in RUNNING else now.state,
               "progress": round(min(progress, 1.0), 3), "error": self.error,
               "projector": self.target.key if self.target else None, "group": list(self.group),
               "passes": [list(p) for p in self.passes], "together": self.together,
               "done": list(self.done), "kept": [t.key for t in self.kept], "unseen": [t.key for t in self.unseen],
               "failed": dict(self.failed), "set": True}
        if now is not None:
            out.update(latency=now.latency, hold=now.hold, retries=now.retries)
        return out


def path_for(folder, name, surface=None):
    """The scan file for the Mapping called `name` in settings folder `folder`: of all its
    output, or of the part of it that `surface` (its id) covers."""
    def safe(text):
        return "".join(c if c.isalnum() or c in "-_ " else "_" for c in text).strip()
    base = safe(name) or "mapping"
    return os.path.join(folder, SCANS, base + (f".{safe(surface) or 'surface'}" if surface else "") + ".npz")


def shifted(result, offset, size):
    """A Result scanned in a rectangle of an output (#343: one projector's tile), as of the
    whole output: decoded columns and rows moved by `offset` (x, y), its size `size`."""
    c = result.corr
    xy = c.xy.copy()
    xy[c.valid] += np.array(offset, dtype=xy.dtype)
    return replace(result, corr=scan.Correspondence(xy, c.valid, c.contrast, tuple(size)))


def save(path, result, info=None):
    """Keep a scan's result (and `info`, a JSON-able dict: what was scanned, with what)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    c = result.corr
    tmp = path[:-len(".npz")] + ".tmp.npz"
    np.savez_compressed(tmp, xy=c.xy, valid=c.valid, contrast=c.contrast.astype(np.float16),
                        size=np.array(c.size), white=np.round(result.white * 255).astype(np.uint8),
                        black=np.round(result.black * 255).astype(np.uint8),
                        timing=np.array([result.latency, result.hold, result.retries], float),
                        info=np.array(json.dumps(info or {})))
    os.replace(tmp, path)


def load(path):
    """(Result, info) from a scan file."""
    with np.load(path) as f:
        corr = scan.Correspondence(f["xy"], f["valid"], f["contrast"].astype(np.float32),
                                   tuple(int(v) for v in f["size"]))
        latency, hold, retries = (float(v) for v in f["timing"])
        result = Result(corr, f["white"].astype(np.float32) / 255, f["black"].astype(np.float32) / 255,
                        latency, hold, int(retries))
        return result, json.loads(str(f["info"]))
