"""Time a Group Swap's frames against re-routing chains already in the patch through two Matrices
(scoobiekw/MagicLumenSynth#719, #735).

    python tools/swap_bench.py                          # 1920x1080, 20 switches each
    python tools/swap_bench.py --size 3840 2160 --switches 40
    python tools/swap_bench.py --cold                   # also: the first Swap to each chain, after launch

The Swap patch is send -> [FX Group: a two-module chain] -> Video Out, with four chains saved in a
throwaway Group library; the Matrix patch has the four chains between a send Matrix and a return
Matrix. Each switch is sent from another thread, as OSC sends one, so it lands in a later frame
(Host.run_frame); every frame is timed with ctx.finish(), so the GPU's work is in it. It prints,
for each: the call's time on the sending thread, steady frames (median, p95), and the frames after a
switch, each on its own (median, max): where a Swap's work falls, and whether any of them goes over
a 60 fps frame (16.7 ms). --cold first runs Host.precompile (as the app does at launch) unless
--no-precompile, then times the first Swap to each chain.

Runs headless on a GL context of its own, from the repo root or anywhere: it imports this checkout's
lumensynth. Numbers vary with what else the GPU is doing (a test suite, a CI runner on the PC)."""
import argparse
import os
import statistics
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import moderngl  # noqa: E402

from lumensynth import Host  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

CHAINS = [["feedback", "twirl"], ["kaleidoscope", "rgb_shift"], ["edges", "blur"], ["color", "geometry"]]
AFTER = 3                   # frames timed after each switch
FRAME_MS = 1000 / 60


def wire(a, b):
    return {"from": a, "to": b}


def chain(prefix, mods):
    ids = [f"{prefix}_{m}" for m in mods]
    return ([{"id": i, "module": m} for i, m in zip(ids, mods)],
            [wire([a, "picture"], [b, "picture"]) for a, b in zip(ids, ids[1:])], ids)


def swap_patch(mods, prefix="c0", gid="fx", name="FX"):
    """send -> [Group gid: mods] -> out."""
    insts, ws, ids = chain(prefix, mods)
    patch = {"format": 5, "instances": [{"id": "send", "module": "pattern"}] + insts + [{"id": "out", "module": "video_out"}],
             "wires": ws + [wire(["send", "picture"], [ids[0], "picture"]), wire([ids[-1], "picture"], ["out", "picture"])]}
    return edits.apply(patch, [{"op": "group", "ids": ids, "id": gid, "name": name}])


def matrix_patch():
    """send -> mx_send (input 1 on every output) -> the chains -> mx_return inputs 1-4 -> output 1 -> out."""
    instances = [{"id": "send", "module": "pattern"},
                 {"id": "mx_send", "module": "matrix", "params": {"quantize": "immediate", **{f"output{n + 1}": 1 for n in range(len(CHAINS))}}},
                 {"id": "mx_return", "module": "matrix", "params": {"quantize": "immediate", "output1": 1}},
                 {"id": "out", "module": "video_out"}]
    wires = [wire(["send", "picture"], ["mx_send", "input1"]), wire(["mx_return", "output1"], ["out", "picture"])]
    for n, mods in enumerate(CHAINS):
        insts, ws, ids = chain(f"c{n}", mods)
        instances += insts
        wires += ws + [wire(["mx_send", f"output{n + 1}"], [ids[0], "picture"]),
                       wire([ids[-1], "picture"], ["mx_return", f"input{n + 1}"])]
    return {"format": 5, "instances": instances, "wires": wires}


class Bench:
    def __init__(self, host, ctx):
        self.host, self.ctx, self.t = host, ctx, 0.0

    def frame(self):
        self.t += 1 / 60
        self.host.set_time(self.t)
        s = time.perf_counter()
        self.host.run_frame()
        self.ctx.finish()
        return (time.perf_counter() - s) * 1000

    def switch(self, fn):
        """fn() on another thread, then the frames after it: (call ms, [frame ms] * AFTER)."""
        took = []

        def go():
            s = time.perf_counter()
            fn()
            took.append((time.perf_counter() - s) * 1000)
        t = threading.Thread(target=go)
        t.start()
        t.join()
        return took[0], [self.frame() for _ in range(AFTER)]


def report(label, calls, steady, after):
    def ms(xs):
        return f"median {statistics.median(xs):6.2f}, max {max(xs):6.2f}"
    worst = [max(f) for f in after]
    over = sum(w > FRAME_MS for w in worst)
    print(f"{label}")
    print(f"  call            {ms(calls)} ms")
    if steady:
        print(f"  steady frames   median {statistics.median(steady):6.2f}, p95 {sorted(steady)[int(len(steady) * .95)]:6.2f} ms")
    for k in range(AFTER):
        print(f"  frame {k + 1} after  {ms([f[k] for f in after])} ms")
    print(f"  switches with a frame over {FRAME_MS:.1f} ms: {over} of {len(after)}")


def run(bench, fn, switches, label):
    for _ in range(60):
        bench.frame()
    calls, steady, after = [], [], []
    for k in range(switches):
        steady += [bench.frame() for _ in range(20)]
        call, frames = bench.switch(lambda k=k: fn(k))
        calls.append(call)
        after.append(frames)
    report(label, calls, steady, after)
    errors = bench.host.status()["errors"]
    if errors:
        print("  errors:", errors)


def library(host):
    for n, mods in enumerate(CHAINS):
        doc = group_library.from_patch(swap_patch(mods, f"L{n}", "g", f"Chain {n}"), "g", f"Chain {n}")
        host.group_library.save(f"Chain {n}", doc, replace=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--size", type=int, nargs=2, default=(1920, 1080), metavar=("W", "H"))
    ap.add_argument("--switches", type=int, default=20)
    ap.add_argument("--cold", action="store_true", help="also time the first Swap to each chain after launch")
    ap.add_argument("--no-precompile", action="store_true", help="with --cold: don't run Host.precompile first")
    ap.add_argument("--no-matrix", action="store_true", help="leave out the two-Matrix comparison")
    args = ap.parse_args()
    size = tuple(args.size)
    ctx = moderngl.create_standalone_context(require=330)
    print(f"{ctx.info['GL_RENDERER']}, {size[0]}x{size[1]}")
    with tempfile.TemporaryDirectory() as folder:
        if args.cold:
            with Host(size, ctx=ctx, module_dirs=[MODULES_DIR], folder=folder) as h:
                library(h)
                h.load_patch(swap_patch(CHAINS[0]))
                precompile = getattr(h, "precompile", None)
                if precompile is not None and not args.no_precompile:
                    s = time.perf_counter()
                    precompile()
                    print(f"Host.precompile: {(time.perf_counter() - s) * 1000:.0f} ms")
                bench = Bench(h, ctx)
                for _ in range(30):
                    bench.frame()
                calls, after = [], []
                for n in range(1, len(CHAINS)):
                    call, frames = bench.switch(lambda n=n: h.swap_group("fx", f"Chain {n}"))
                    calls.append(call)
                    after.append(frames)
                    for _ in range(10):
                        bench.frame()
                report("First Swap to each chain", calls, [], after)
        with Host(size, ctx=ctx, module_dirs=[MODULES_DIR], folder=folder) as h:
            library(h)
            h.load_patch(swap_patch(CHAINS[0]))
            bench = Bench(h, ctx)
            for k in range(2 * len(CHAINS)):            # every chain compiled and its textures made once
                bench.switch(lambda k=k: h.swap_group("fx", f"Chain {(k + 1) % len(CHAINS)}"))
            run(bench, lambda k: h.swap_group("fx", f"Chain {(k + 1) % len(CHAINS)}"), args.switches, "Warm Swap")
        if not args.no_matrix:
            with Host(size, ctx=ctx, module_dirs=[MODULES_DIR], folder=folder) as h:
                h.load_patch(matrix_patch())
                bench = Bench(h, ctx)
                run(bench, lambda k: h.apply_control_message("/lumensynth/mx_return/output1", [(k + 1) % len(CHAINS) + 1]),
                    args.switches, "Two Matrices")


if __name__ == "__main__":
    main()
