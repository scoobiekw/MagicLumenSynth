"""python -m lumensynth: render one frame of a patch offscreen and exit (for now).

    python -m lumensynth [--patch patch.json] [--size 1920x1080] [--time 0] [--out frame.png]

Without --patch it draws one Pattern (lines). It prints the GL renderer, then saves the first
instance's main output as an sRGB PNG (straight alpha) when --out is given.
"""
import argparse
import json
import sys

import numpy as np
from PIL import Image

from .host import PATCH_FORMAT, Host
from .manifest import ManifestError

DEFAULT_PATCH = {"format": PATCH_FORMAT, "wires": [],
                 "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.1}}]}


def to_srgb8(picture):
    """A linear, premultiplied picture -> sRGB RGBA8 with straight alpha, clipped at 1.0."""
    a = np.clip(picture[..., 3:], 0.0, 1.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        rgb = np.clip(np.where(a > 0, picture[..., :3] / np.maximum(a, 1e-8), 0.0), 0.0, 1.0)
    rgb = np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - 0.055)
    return (np.concatenate([rgb, a], axis=-1) * 255 + 0.5).astype(np.uint8)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m lumensynth", description=__doc__.splitlines()[0])
    ap.add_argument("--patch", help="a patch file (JSON); default: one Pattern")
    ap.add_argument("--size", default="1920x1080", help="canvas WIDTHxHEIGHT in px")
    ap.add_argument("--time", type=float, default=0.0, help="seconds on the clock")
    ap.add_argument("--out", help="save the first instance's main output here (PNG)")
    args = ap.parse_args(argv)
    try:
        size = tuple(int(v) for v in args.size.lower().split("x"))
        if len(size) != 2 or min(size) < 1:
            raise ValueError
    except ValueError:
        ap.error(f"--size must be WIDTHxHEIGHT, not {args.size!r}")
    if args.patch:
        with open(args.patch, encoding="utf-8") as f:
            patch = json.load(f)
    else:
        patch = DEFAULT_PATCH
    with Host(size) as host:
        print(host.renderer)
        if host.gpu_warning:
            print(host.gpu_warning, file=sys.stderr)
        try:
            host.load_patch(patch)
        except ManifestError as e:
            print(f"can't load the patch: {e}", file=sys.stderr)
            return 1
        for iid, error in host.status()["errors"].items():
            print(f"{iid}: {error}", file=sys.stderr)
        host.set_time(args.time)
        host.run_frame()
        if args.out and patch.get("instances"):
            Image.fromarray(to_srgb8(host.read_output(patch["instances"][0]["id"])), "RGBA").save(args.out)
            print("saved", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
