"""The present log: how evenly a Full Screen's display shows the frames, in logs/present.log.

The frame thread starts a frame every 1 / fps seconds, and a Full Screen's window draws at each
refresh of its display. Nothing ties the two clocks together, so the window holds each frame for its
share of refreshes (screens.py: Hold). Where it can't, a frame that is ready just after a refresh is
up for one refresh fewer and the frame before it for one more: at 30 fps on a 60 Hz display, once and
three times where every frame should be up twice. That is a hitch on the display with no frame late,
so the frame meter and the count of late frames (live.py) can't see it. A frame that really was late
shows here too, as the one before it staying up.

    Shown(owner)                    one Full Screen's count, kept by Screens while its window comes and goes
    shown.swap(frame, waits, on)    after each swap: the number of the sender's frame it drew (None:
                                    no picture), whether the swap waited for the refresh, the display's name
    shown.counts()                  since it began: {"frames", "uneven", "up": {refreshes: frames},
                                    "never", "swaps", "late", "stopped"}
    shown.close()                   writes what the last line hasn't
    setup(settings_folder)          the lines go to logs/present.log, which rotates as the app's log does

Every EVERY seconds a Full Screen that showed frames writes one line:

    projector on Dell (HDMI): 300 frames in 10.0 s, usually up 2 refreshes; 24 uneven (8.0%):
    12 up 1, 12 up 3; 0 never shown; 600 swaps 16.7 ms apart, 3 late (receiving 2, swap 1) from 4.1 to 4.3 s,
    the longest 41.0 ms

    uneven        frames up for another number of refreshes than most were
    never shown   frames the sender numbered that no refresh showed (the window's thread missed
                  them, or the frame rate is above the display's)
    late          swaps more than LONG times the usual gap after the one before: the window's own
                  thread missed a refresh. In brackets, what most of each one's time went on: the
                  swap itself (the display or the graphics card kept it waiting), or what the thread
                  did since the last: "messages" are what Windows had to tell the window, "the graphics
                  card" is making its GL context current; "elsewhere" is another window, or the thread
                  not getting to run. Then when in the line's seconds the first and the last ended
    stopped       (only when it happened) seconds in gaps over PAUSE: the window was closed, or its
                  thread stood still

A frame counts from the first refresh that showed it, so the one up when the count starts or the
picture comes back is left out. A second Full Screen's swap doesn't wait for its own display
(screens.py: one window waits, the rest don't): its line says so, and its "refreshes" are the
first window's.
"""
import itertools
import logging
import os
import statistics
import threading
import time
from collections import Counter

from . import logfile

log = logging.getLogger(__name__)

NAME = "present.log"
MAX_BYTES, BACKUPS = 2 * 1024 * 1024, 2
FORMAT = "%(asctime)s %(process)d %(message)s"
EVERY = 10.0        # s between a Full Screen's lines
MOST = 40           # a frame up this many refreshes or more is counted with those up this many (a picture
                    # that stood still; 30 fps on a 300 Hz display is 10)
LONG = 1.5          # a swap this many usual gaps after the last one missed a refresh
PAUSE = 1.0         # s: a longer gap isn't a swap's, the window was away


def setup(settings_folder):
    """Send the lines to logs/present.log in the settings folder, and no further (a line every
    EVERY seconds would bury the app's own log). Its path, or None when it can't be written: the
    lines go to the app's log then. Replaces the file an earlier setup() opened."""
    for h in [h for h in log.handlers if getattr(h, "_lumensynth", False)]:
        log.removeHandler(h)
        h.close()
    log.propagate = True
    path = os.path.join(logfile.folder(settings_folder), NAME)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        handler = logfile.SharedRotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8")
    except OSError as e:
        logging.getLogger("lumensynth").warning("no present log (%s): %s", path, e)
        return None
    handler.setFormatter(logging.Formatter(FORMAT))
    handler._lumensynth = True
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False
    return path


def usual(up):
    """The number of refreshes most frames were up for (the fewer, of two as common), or None."""
    return min(up, key=lambda n: (-up[n], n)) if up else None


def reasons(gaps, spent):
    """{what: how many} of the late ones of `gaps`, by what took them (`spent`: for each gap the seconds
    by what, "swap" among them, or None where it isn't known)."""
    middle, out = statistics.median(gaps), Counter()
    for gap, parts in zip(gaps, spent):
        if gap <= LONG * middle or not parts:
            continue
        own = {k: v for k, v in parts.items() if k != "swap"}
        own["elsewhere"] = gap - sum(parts.values())
        out[max(own, key=own.get) if sum(own.values()) > middle / 2 else "swap"] += 1
    return out


def line(what, seconds, up, never, gaps, stopped=0.0, waits=True, spent=()):
    """One line for `seconds` of a Full Screen: `up` {refreshes: frames}, `never` frames no refresh
    showed, `gaps` the seconds between its swaps, `stopped` the seconds it was away, `spent` reasons()'."""
    frames = sum(up.values())
    text = f"{what}: {frames} frames in {seconds:.1f} s"
    if frames:
        most = usual(up)
        uneven = frames - up[most]
        text += f", usually up {most} refresh{'' if most == 1 else 'es'}; {uneven} uneven ({100.0 * uneven / frames:.1f}%)"
        if uneven:
            text += ": " + ", ".join(f"{up[n]} up {n}{'+' if n == MOST else ''}" for n in sorted(up) if n != most)
    text += f"; {never} never shown"
    if gaps:
        middle = statistics.median(gaps)
        late = [at for g, at in zip(gaps, itertools.accumulate(gaps)) if g > LONG * middle]
        why = ", ".join(f"{k} {n}" for k, n in reasons(gaps, spent).most_common())
        when = f" from {late[0]:.1f} to {late[-1]:.1f} s" if late else ""
        text += (f"; {len(gaps) + 1} swaps {1000.0 * middle:.1f} ms apart, {len(late)} late{f' ({why})' if why else ''}{when}, "
                 f"the longest {1000.0 * max(gaps):.1f} ms")
    if stopped:
        text += f"; stopped {stopped:.1f} s"
    if not waits:
        text += "; paced by another Full Screen's display"
    return text


class Shown:
    """One Full Screen's count of how many refreshes each frame was up: see the module."""

    def __init__(self, owner, every=EVERY, clock=time.perf_counter, say=None):
        self.owner, self.every, self.clock = owner, every, clock
        self.say = log.info if say is None else say
        self._on, self._waits = None, True
        self._frame, self._ups, self._whole = None, 0, False    # the frame up now, its refreshes so far, seen from its first
        self._swapped, self._since = None, None                 # when it last swapped, and when this line's count began
        self._up, self._never, self._gaps, self._stopped = Counter(), 0, [], 0.0    # this line's
        self._spent = []                                        # what each of the gaps went on (reasons)
        self._spoke = False                                     # the last line had frames
        self._stuck = False                                     # said that the picture's number isn't changing
        self._lock = threading.Lock()                           # counts() is another thread's
        self._total = {"up": Counter(), "never": 0, "swaps": 0, "late": 0, "stopped": 0.0}

    def swap(self, frame, waits=True, on=None, spent=None):
        """The window has just swapped, showing the sender's frame number `frame` (None: no picture).
        `spent`: the seconds its turn took, by what (reasons)."""
        with self._lock:
            self._swap(self.clock(), frame, waits, on, spent)

    def _swap(self, now, frame, waits, on, spent):
        self._on, self._waits = on, waits
        if self._since is None:
            self._since = now
        gap = None if self._swapped is None else now - self._swapped
        self._swapped = now
        if gap is not None and gap > PAUSE:         # away: what was up then isn't a frame's count
            self._stopped += gap
            self._frame, self._whole = None, False
        elif gap is not None:
            self._gaps.append(gap)
            self._spent.append(spent)
        if frame is not None and frame == self._frame:
            self._ups += 1
        else:
            if frame is not None and self._frame is not None:
                if self._whole:
                    self._up[min(self._ups, MOST)] += 1
                if frame > self._frame + 1:         # (a lower number: the sender began again)
                    self._never += frame - self._frame - 1
                self._whole = True
            else:
                self._whole = False
            self._frame, self._ups = frame, 1
        if now - self._since >= self.every:
            self._line(now)

    def _line(self, now):
        seconds = now - self._since
        frames = sum(self._up.values())
        total = self._total
        total["up"].update(self._up)
        total["never"] += self._never
        total["stopped"] += self._stopped
        if self._gaps:
            middle = statistics.median(self._gaps)
            total["swaps"] += len(self._gaps)
            total["late"] += sum(1 for g in self._gaps if g > LONG * middle)
        what = self.owner if self._on is None else f"{self.owner} on {self._on}"
        if frames or self._spoke:                   # with no picture: said once, then nothing until it is back
            self.say(line(what, seconds, self._up, self._never, self._gaps, self._stopped, self._waits, self._spent))
        if not frames and self._frame is not None and self._ups > len(self._gaps) and not self._stuck:
            self._stuck = True                      # the same number at every swap of this line's: said once
            self.say(f"{what}: the picture's frame number ({self._frame}) hasn't changed in {seconds:.1f} s, so "
                     "nothing can be counted: its sender has stopped, or doesn't number its frames")
        self._spoke = bool(frames)
        self._stuck = self._stuck and not frames
        self._since = now
        self._up, self._never, self._gaps, self._stopped, self._spent = Counter(), 0, [], 0.0, []

    def counts(self):
        """What it has counted since it began, this line's so far included."""
        with self._lock:
            return self._counts()

    def _counts(self):
        total = self._total
        up = total["up"] + self._up
        frames, most = sum(up.values()), usual(up)
        late = 0
        if self._gaps:
            middle = statistics.median(self._gaps)
            late = sum(1 for g in self._gaps if g > LONG * middle)
        return {"frames": frames, "uneven": frames - up[most] if frames else 0, "up": dict(sorted(up.items())),
                "never": total["never"] + self._never, "swaps": total["swaps"] + len(self._gaps),
                "late": total["late"] + late, "stopped": total["stopped"] + self._stopped}

    def close(self):
        """Write what the last line hasn't: the Full Screens are closing."""
        with self._lock:
            if self._since is not None and (self._up or self._gaps):
                self._line(self.clock())
