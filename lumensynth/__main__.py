"""python -m lumensynth: run the current patch live at 60 fps (no window yet), sending its
Outputs over Spout or Syphon, until Ctrl+C.

    python -m lumensynth [--patch patch.json] [--size 1920x1080] [--seconds S]
    python -m lumensynth --out frame.png [--patch patch.json] [--size WxH] [--time T]

The current patch is the one the host had last (in its settings folder), else the starter
patch; --patch opens another, which becomes the current one. --seconds stops after S seconds.
With --out it renders one frame instead and saves the first instance's main output as an sRGB
PNG (straight alpha); without --patch that frame is one Pattern (lines).
"""
import argparse
import ctypes
import json
import sys
import time

import numpy as np
from PIL import Image

from . import settings
from .host import PATCH_FORMAT, Host
from .manifest import ManifestError

FPS = 60
DEFAULT_PATCH = {"format": PATCH_FORMAT, "wires": [],
                 "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.1}}]}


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


def run_live(host, seconds=None, fps=FPS):
    """Run frames paced at `fps`, the clock following the wall clock, for `seconds` (None:
    until Ctrl+C). A frame that starts more than half a frame late counts as late, and the
    frames after it keep their pace from there rather than rushing to catch up. Returns
    (frames run, frames late)."""
    period, frames, late = 1.0 / fps, 0, 0
    fine_timer = sys.platform == "win32"
    if fine_timer:
        ctypes.windll.winmm.timeBeginPeriod(1)          # 1 ms sleeps, not 15.6 ms
    try:
        start = paced = time.perf_counter()
        start_clock = host.time
        while seconds is None or (now := time.perf_counter()) - start < seconds - period / 2:
            due = paced + frames * period
            while (now := time.perf_counter()) < due:
                if due - now > 0.002:
                    time.sleep(due - now - 0.0015)
            if now - due > period / 2:
                late += 1
                paced += now - due
            host.set_time(start_clock + now - start)
            host.run_frame()
            if frames == 0:
                report(host)
            frames += 1
    except KeyboardInterrupt:
        pass
    finally:
        if fine_timer:
            ctypes.windll.winmm.timeEndPeriod(1)
    return frames, late


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m lumensynth", description=__doc__.splitlines()[0])
    ap.add_argument("--patch", help="open this patch (JSON) instead of the current one")
    ap.add_argument("--size", default="1920x1080", help="canvas WIDTHxHEIGHT in px")
    ap.add_argument("--seconds", type=float, help="stop after this many seconds (default: Ctrl+C)")
    ap.add_argument("--out", help="render one frame and save the first instance's main output here (PNG)")
    ap.add_argument("--time", type=float, default=0.0, help="with --out: seconds on the clock")
    args = ap.parse_args(argv)
    try:
        size = tuple(int(v) for v in args.size.lower().split("x"))
        if len(size) != 2 or min(size) < 1:
            raise ValueError
    except ValueError:
        ap.error(f"--size must be WIDTHxHEIGHT, not {args.size!r}")
    with Host(size) as host:
        print(host.renderer)
        if host.gpu_warning:
            print(host.gpu_warning, file=sys.stderr)
        if args.out:
            return render_one(host, args)
        session = settings.Session(host, settings.config_dir())
        session.start()
        if session.error:
            print(session.error, file=sys.stderr)
        try:
            if args.patch:
                host.open_patch(args.patch)
        except (OSError, ValueError) as e:              # ManifestError is a ValueError
            print(f"can't open the patch: {e}", file=sys.stderr)
            session.close()
            return 1
        print("running live; Ctrl+C stops")
        frames, late = run_live(host, args.seconds)
        session.close()
        print(f"ran {frames} frames, {late} late")
    return 0


def render_one(host, args):
    if args.patch:
        with open(args.patch, encoding="utf-8") as f:
            patch = json.load(f)
    else:
        patch = DEFAULT_PATCH
    try:
        host.load_patch(patch)
    except ManifestError as e:
        print(f"can't load the patch: {e}", file=sys.stderr)
        return 1
    host.set_time(args.time)
    host.run_frame()
    report(host)
    if patch.get("instances"):
        Image.fromarray(to_srgb8(host.read_output(patch["instances"][0]["id"])), "RGBA").save(args.out)
        print("saved", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
