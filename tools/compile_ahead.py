"""TRIAL (docs/research/rust-walk-trial.md): what does the app still compile once a patch is loaded, and what would
compiling everything ahead cost?

    python tools/compile_ahead.py --patch <file>

Without a window, senders or receivers, on a small canvas (a program's source doesn't depend on the size):
  load      the patch loaded: its programs, and how long they took
  play      its parameters set at random for --frames frames: programs compiled then, which should be none
  add       each module there is added to a small running patch, as a live edit: what compiles, and the edit's ms
  place     each of the patch's Groups placed in that small patch from a library, with Host.precompile run first, as the
            app does at launch: what compiles all the same
  ahead     every module there is compiled and drawn with once (each added by itself to a graph that is never shown):
            how long, how many programs, how much of the card's memory; then `add` and `place` again

The driver keeps what it compiled on disk, for the next run. --as-new: only `load`, as it is the first time ever on a PC
or with a new driver: every source is given a line of its own, the same one each time it is asked for."""
import argparse
import copy
import json
import os
import random
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import moderngl  # noqa: E402

from lumensynth import edits  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth import groups  # noqa: E402
from swap_bench import Memory  # noqa: E402
from swap_bench import open_host  # noqa: E402
from swap_bench import quiet  # noqa: E402

FRAME = 1000 / 60
SMALL = {"instances": [{"module": "pattern", "id": "p"}, {"module": "video_out", "id": "out"}],
         "wires": [{"from": ["p", "picture"], "to": ["out", "picture"]}]}


class Compiles:
    """Every program moderngl compiles, in ms."""

    def __init__(self, as_new):
        self.ms, self.who, lines, seed, plain = [], [], {}, time.time_ns() % 1_000_000_007, moderngl.Context.program

        def program(ctx, **source):
            if as_new and source.get("fragment_shader"):
                n = seed + lines.setdefault(source["fragment_shader"], len(lines))
                source["fragment_shader"] += f"\nfloat never_seen_{n}(float x) {{ return x * {n}.5; }}\n"
            at = time.perf_counter()
            try:
                return plain(ctx, **source)
            finally:
                self.ms.append(1000 * (time.perf_counter() - at))
                up = sys._getframe(1)
                while up.f_back is not None and os.path.basename(up.f_code.co_filename) in ("programs.py", "graph.py"):
                    up = up.f_back
                self.who.append(f"{os.path.basename(up.f_code.co_filename)}:{up.f_lineno} {up.f_code.co_name}")
        moderngl.Context.program = program

    def take(self):
        ms, self.ms, self.last, self.who = self.ms, [], self.who, []
        return ms


def said(ms):
    return f"{len(ms)} programs in {sum(ms):.0f} ms, the worst {max(ms):.1f}" if ms else "nothing compiled"


def many(title, found):
    """`found`: [(name, edit's ms, [each program's ms])]"""
    with_any = [f for f in found if f[2]]
    each = sorted(ms for f in found for ms in f[2])
    over = [f for f in found if sum(f[2]) > FRAME]
    print(f"{title}: {len(with_any)} of {len(found)} compile something, {said(each)}"
          + (f", the middle one {each[len(each) // 2]:.1f}" if each else "")
          + f"; {len(over)} compile for longer than a 60 fps frame; the edit itself, middle {sorted(f[1] for f in found)[len(found) // 2]:.0f} ms")
    for name, ms, compiled in sorted(with_any, key=lambda f: -sum(f[2]))[:6]:
        print(f"    {name}: {said(compiled)}; the edit {ms:.0f} ms")


def timed_edit(host, ctx, compiles, made):
    compiles.take()
    at = time.perf_counter()
    host.apply_edits(made)
    host.run_frame()
    ctx.finish()
    return 1000 * (time.perf_counter() - at), compiles.take()


def add_each(host, ctx, compiles, names, refused):
    found = []
    for name in names:
        try:
            found.append((name, *timed_edit(host, ctx, compiles, [{"op": "add_instance", "instance": {"module": name, "id": "added"}}])))
            host.apply_edits([{"op": "remove_instance", "id": "added"}])
        except Exception as e:
            refused[name] = f"{type(e).__name__}: {e}".splitlines()[0][:100]
    return found


def place_each(host, ctx, compiles, small):
    found = []
    for name in host.group_library.names():
        made, _ = group_library.place_edits(host.patch(), host.group_library.read(name), name=name)
        found.append((name, *timed_edit(host, ctx, compiles, made)))
        host.load_patch(copy.deepcopy(small))
    return found


class Everything:
    """Holds the programs compiled ahead (programs.py's holder)."""


def ahead(host, names):
    holder = Everything()
    empty = {"format": host.patch()["format"], "instances": [], "wires": []}
    for name in names:
        try:
            patch = edits.apply(empty, [{"op": "add_instance", "instance": {"module": name, "id": "ahead"}}], host._main_ports, host._base_name)
            graph = host._new_graph(host.size, host._instances(patch))
        except Exception:
            continue                # (said already, by add_each)
        try:
            graph.warm_up(0.0)
            for kept in host.programs._by_name.values():
                if any(h is graph for h in kept.holders) and not any(h is holder for h in kept.holders):
                    kept.holders.append(holder)
        finally:
            graph.release()
    return holder


def play(host, frames):
    """Faders, toggles and choices at random, each part of the patch on and off as they fall."""
    rng, settable = random.Random(1), []
    for iid, inst in host.graph.instances.items():
        for p in inst.manifest.parameters:
            if p.type in ("float", "toggle", "choice") and p.id not in ("width", "height", "volume", "display"):
                settable.append((iid, p))
    for _ in range(frames):
        for iid, p in rng.sample(settable, 12):
            at = f"/lumensynth/{iid}/{p.id}"
            if p.type == "float":
                host.apply_control_message(f"{at}/norm", [rng.choice((0.0, 1.0, rng.random()))])
            else:
                host.apply_control_message(at, [rng.choice(p.choices) if p.type == "choice" else rng.randrange(2)])
        host.run_frame()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--patch", required=True)
    ap.add_argument("--size", type=lambda t: tuple(int(x) for x in t.split("x")), default=(320, 180))
    ap.add_argument("--frames", type=int, default=200)
    ap.add_argument("--as-new", action="store_true")
    args = ap.parse_args()
    with open(args.patch, encoding="utf-8") as f:
        patch = quiet(json.load(f))
    patch["canvas"] = list(args.size)
    compiles, ctx, refused = Compiles(args.as_new), moderngl.create_standalone_context(require=330), {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.makedirs(os.path.join(folder, "a"))
        os.makedirs(os.path.join(folder, "b"))
        with open_host(args.size, ctx, os.path.join(folder, "a")) as host:
            at = time.perf_counter()
            host.load_patch(patch)
            ctx.finish()
            print(f"load: {1000 * (time.perf_counter() - at):.0f} ms, {said(compiles.take())}")
            if args.as_new:
                return
            play(host, args.frames)
            print(f"play, {args.frames} frames: {said(compiles.take())} {compiles.last}")
            whole = host.patch()
            used = {i["module"] for i in whole["instances"]}
            docs = [(g["name"], group_library.from_patch(whole, g["id"], g["name"])) for g in groups.of(whole)]
        with open_host(args.size, ctx, os.path.join(folder, "b")) as host:
            host.shown_outputs = lambda: []         # (the stand-in senders count as on air, which locks editing)
            host.load_patch({"format": whole["format"], **copy.deepcopy(SMALL), "shaders": copy.deepcopy(whole.get("shaders", {}))})
            small = host.patch()
            for name, doc in docs:
                host.group_library.save(name, doc, replace=True)
            names = sorted(set(host.registry._modules) | used)
            memory = Memory(ctx)
            memory.look()
            free = memory.free
            many(f"add, {len(names)} modules", add_each(host, ctx, compiles, names, refused))
            compiles.take()
            at = time.perf_counter()
            host.precompile()
            ctx.finish()
            print(f"Host.precompile, as at launch, {len(docs)} Groups: {1000 * (time.perf_counter() - at):.0f} ms, {said(compiles.take())}")
            many("place, after it", place_each(host, ctx, compiles, small))
            compiles.take()
            at = time.perf_counter()
            holder = ahead(host, names)
            ctx.finish()
            memory.look()
            print(f"ahead, everything: {1000 * (time.perf_counter() - at):.0f} ms, {said(compiles.take())}; {len(host.programs)} programs kept; "
                  f"the card's memory: {'not said' if free is None else f'{(free - memory.free) / (1 << 20):.0f} MB less free'}")
            many("add, after it", add_each(host, ctx, compiles, names, refused))
            many("place, after it", place_each(host, ctx, compiles, small))
            host.programs.drop(holder)
    for name, why in refused.items():
        print(f"not added: {name}: {why}")


if __name__ == "__main__":
    main()
