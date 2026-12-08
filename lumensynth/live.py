"""The live run: frames paced at 60 fps, the clock following the wall clock (#55). The app
(app.py) and the headless run (python -m lumensynth --headless) both run frames through it."""
import ctypes
import sys
import time

import numpy as np

FPS = 60
YIELD = 0.001           # seconds a late frame waits for control messages before it takes Host.lock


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
        if out["sending"]:
            print(f"{iid}: sending over {out['system'].capitalize()} as {out['sender']!r}")
        else:
            print(f"{iid}: not sending: {out['error']}", file=sys.stderr)


def run_live(host, seconds=None, fps=FPS, stop=None, clock=None, each_frame=None):
    """Run frames paced at `fps`, the clock following the wall clock, for `seconds` (None:
    until Ctrl+C or `stop`, a threading.Event, is set). A frame that starts more than half a
    frame late counts as late, and the frames after it keep their pace from there rather than
    rushing to catch up. clock(): the host's time in seconds (default: from where it is now, on
    the wall clock). each_frame(n) runs right after frame n (from 1), still under Host.lock, so
    no control message lands between the two. Returns (frames run, frames late)."""
    period, frames, late = 1.0 / fps, 0, 0
    fine_timer = sys.platform == "win32"
    if fine_timer:
        ctypes.windll.winmm.timeBeginPeriod(1)          # 1 ms sleeps, not 15.6 ms
    try:
        start = paced = time.perf_counter()
        if clock is None:
            start_clock = host.time
            clock = lambda: start_clock + time.perf_counter() - start     # noqa: E731
        while seconds is None or (now := time.perf_counter()) - start < seconds - period / 2:
            if stop is not None and stop.is_set():
                break
            due = paced + frames * period
            if frames and time.perf_counter() >= due:
                # Due already (running late): let a control message waiting for Host.lock take it
                # first. The lock isn't fair, and without a pause this thread takes it straight
                # back: on a slow renderer the page and OSC waited many frames (macOS's software GL).
                time.sleep(YIELD)
            while (now := time.perf_counter()) < due:
                if due - now > 0.002:
                    time.sleep(due - now - 0.0015)
            if now - due > period / 2:
                late += 1
                paced += now - due
            with host.lock:
                host.set_time(clock())
                host.run_frame()
                frames += 1
                if each_frame is not None:
                    each_frame(frames)
            if frames == 1:
                report(host)
    except KeyboardInterrupt:
        pass
    finally:
        if fine_timer:
            ctypes.windll.winmm.timeEndPeriod(1)
    return frames, late
