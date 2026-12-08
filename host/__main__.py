"""PROTOTYPE (#25): run the chain live and send it to Spout.

    python -m host [--size 1920x1080] [--seconds 30] [--preview out.png] [--a circles --b lines]

Two Patterns -> Interference -> Spout Out ("LumenSynth prototype"). Prints fps once a second.
"""
import argparse
import time

import moderngl
import numpy as np
from PIL import Image

from .graph import Graph
from .modules import build_chain


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="1920x1080")
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--preview", default=None, help="save the Spout frame as a PNG at the end")
    ap.add_argument("--a", default="circles")
    ap.add_argument("--b", default="lines")
    ap.add_argument("--light", default="white")
    args = ap.parse_args()
    size = tuple(int(v) for v in args.size.split("x"))

    ctx = moderngl.create_standalone_context(require=330)
    print(ctx.info["GL_RENDERER"])
    graph = Graph(ctx, size)
    *_, it, so = build_chain(graph, args.a, args.b)
    it.params["light"] = args.light
    t0 = time.perf_counter()
    last, frames = t0, 0
    while (now := time.perf_counter()) - t0 < args.seconds:
        graph.run(now - t0)
        frames += 1
        if now - last >= 1.0:
            ctx.finish()
            print(f"{frames / (now - last):.1f} fps")
            last, frames = now, 0
    ctx.finish()
    if args.preview:
        img = np.frombuffer(so.outputs["out"].texture.read(), np.uint8).reshape(size[1], size[0], 4)
        Image.fromarray(img[::-1]).save(args.preview)
        print("saved", args.preview)
    graph.release()


if __name__ == "__main__":
    main()
