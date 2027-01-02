"""PROTOTYPE, never merged: what a frame costs on each of the kept walk's steps, by turns in one process
(lumensynth/kept_walk.py; docs/research/performance-review.md's addendum).

    python tools/walk_times.py                                  the bundled Performance instrument
    python tools/walk_times.py --patch my.json --set sources/output1=6 --json out.json
    python tools/walk_times.py --levels 0,4 --scenes fade --rounds 6

One Host a level, all with the same patch on one GL context, paced at --fps. Each round plays every scene
on every level, a stretch of --part seconds each, in another order each round, so that drift in the PC's
load and the card's clocks falls on all of them alike. Scenes:
  rest    nothing moves
  fade    the --fader up and down once a second, 100 messages a second, as a controller sends them
  mods    a sine LFO on --mods floats of the instances that run
  flip    the worst case: an instance's Bypass switched before every frame, so nothing kept holds
A frame's numbers: wall ms of its work under Host.lock, the frame thread's CPU ms in it, the same without Spout's
sends and the clips' uploads (alike on every walk, and as uneven as the card's clocks), and of that the CPU ms of
Host.set_time (the parameters) and of Graph.run (the walk, with its draws). Each round gives a median
and a p95; what is printed is their range over the rounds, and the median of each round's difference from
level 0 in the same round.

--compiled <folder>: the modules compiled there (tools/compile_graph.py's, as the exe has them, and the
prototype's own two beside them) run in place of the .py files. tools/walk_turns.py runs this once a walk,
turn about, each in a process of its own: several Hosts of a big patch in one overfill the card."""
import argparse
import copy
import gc
import glob
import json
import os
import statistics
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def use_compiled(folder):
    """Every compiled module in `folder`'s lumensynth from now on (tests/compiled_build.py's finder)."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests"))
    from compiled_build import CompiledFinder  # noqa: PLC0415
    found = [f for f in glob.glob(os.path.join(os.path.abspath(folder), "lumensynth", "*.pyd")) if "lumen_engine" not in f]
    if not found:
        raise RuntimeError(f"nothing compiled in {folder}")
    sys.meta_path.insert(0, CompiledFinder({f"lumensynth.{os.path.basename(f).split('.')[0]}": f for f in found}))


if "--compiled" in sys.argv:            # (before anything imports lumensynth)
    use_compiled(sys.argv[sys.argv.index("--compiled") + 1])

import fader_sweep as fs  # noqa: E402
import frame_profile as fp  # noqa: E402
from lumensynth import compiled  # noqa: E402
from lumensynth import kept_params  # noqa: E402
from lumensynth.graph import Graph  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from lumensynth.live import run_live  # noqa: E402
from lumensynth.pixel_upload import PixelUpload  # noqa: E402
from lumensynth.sends import SpoutSender  # noqa: E402

SCENES = ("rest", "fade", "mods", "flip")
SAID = {"wall": "wall time", "cpu": "the frame thread's CPU", "walk": "the frame thread's CPU without Spout's sends and the clips' uploads"}
STEPS = {0: "as it is", 1: "1 parameters", 2: "2 rest, cut, hold", 3: "3 the order", 4: "3b wiring", 5: "Rust parameters", 6: "all in Rust"}


class Apart:
    """CPU seconds in Host.set_time and Graph.run, of the frame being run, and in what every walk does alike and
    the card's state makes uneven: Spout's sends and the clips' uploads."""

    def __init__(self, cpu):
        self.cpu, self.set_time, self.run, self.outside = cpu, 0.0, 0.0, 0.0
        for owner, name in ((SpoutSender, "send"), (PixelUpload, "write")):
            self.leave_out(owner, name)
        for owner, name, into in ((Host, "set_time", "set_time"), (Graph, "run", "run")):
            self.wrap(owner, name, into)

    def leave_out(self, owner, name):
        plain, cpu = getattr(owner, name), self.cpu

        def timed(*args, **kwargs):
            at = cpu.now()
            try:
                return plain(*args, **kwargs)
            finally:
                self.outside += cpu.now() - at
        setattr(owner, name, timed)

    def wrap(self, owner, name, into):
        plain, cpu = getattr(owner, name), self.cpu

        def timed(*args, **kwargs):
            at = cpu.now()
            try:
                return plain(*args, **kwargs)
            finally:
                setattr(self, into, cpu.now() - at)
        setattr(owner, name, timed)
        if owner is Graph:                      # the kept walk's own, too
            from lumensynth.kept_walk import KeptGraph  # noqa: PLC0415
            own = KeptGraph.run

            def timed_own(*args, **kwargs):     # (it calls Graph.run below level 3: counted once)
                at = cpu.now()
                try:
                    return own(*args, **kwargs)
                finally:
                    setattr(self, into, cpu.now() - at)
            KeptGraph.run = timed_own
            from lumensynth.rust_walk import RustGraph  # noqa: PLC0415
            rust = RustGraph.run

            def timed_rust(*args, **kwargs):    # (and so does this, at level 5)
                at = cpu.now()
                try:
                    return rust(*args, **kwargs)
                finally:
                    setattr(self, into, cpu.now() - at)
            RustGraph.run = timed_rust


class Hand(threading.Thread):
    """The hand on the fader, from a thread of its own."""

    def __init__(self, host, faders, stop):
        super().__init__(daemon=True)
        self.host, self.faders, self.stop = host, faders, stop

    def run(self):
        t0 = due = time.perf_counter()
        while not self.stop.is_set():
            x = fs.triangle(time.perf_counter() - t0, 1.0)
            messages = [(f"/lumensynth/{i}/{p}", [lo + (hi - lo) * x]) for i, p, lo, hi in self.faders]
            self.host.at_next_frame(lambda m=messages: self.host.apply_control_messages(m))
            due += 0.01
            time.sleep(max(0.0, due - time.perf_counter()))


def lfos(host, most):
    """[address] of up to `most` floats of the instances that ran last, spread over them, for an LFO each: none
    that decides what draws (a Router's, a Mixer's, an Opacity), so that every walk draws the same."""
    rows, g = [], host.graph
    each = [[p for p in g.instances[i].manifest.parameters if p.type == "float" and p.range and not p.weighs
             and p.id != "mix" and not p.id.startswith("opacity")]
            if g.instances[i].manifest.id not in ("router", "matrix", "mixer", "compositor", "media", "viewer") else []
            for i in sorted(g.ran)]
    for n in range(max(map(len, each), default=0)):
        for iid, floats in zip(sorted(g.ran), each):
            if n < len(floats) and floats[n].id not in g.instances[iid].values.mods:
                rows.append(f"/lumensynth/{iid}/{floats[n].id}/mod/")
    return rows[:most]


def play(host, cpu, apart, scene, args, faders, addresses, flipped):
    """One stretch of `scene`: [(wall, cpu, cpu without sends and uploads, set_time's, run's without them, how many
    instances drew)], its first --settle seconds left out."""
    rows, stop = [], threading.Event()

    class Meter(fp.Meter):
        def add(self, start, end):
            cpu_ = self.cpu.now() - self._cpu_at
            rows.append((start, end - start, cpu_, cpu_ - apart.outside, apart.set_time, apart.run - apart.outside,
                         len(host.graph.ran - host.graph.held)))
            apart.outside = 0.0
    meter = Meter(cpu)
    say = host.apply_control_message
    for iid, pid, lo, hi in faders:
        say(f"/lumensynth/{iid}/{pid}", [lo + (hi - lo) * args.at])
    if scene == "mods":
        for n, at in enumerate(addresses):
            say(at + "shape", ["sine"])
            say(at + "depth", [0.1])
            say(at + "rate", [("1/4", "1/2", "1", "1 bar")[n % 4]])
    hand = Hand(host, faders, stop) if scene == "fade" else None
    if hand is not None:
        hand.start()
    n = [0]

    def before(_):
        meter.begin()
        if scene == "flip":
            n[0] ^= 1
            host.apply_control_message(f"/lumensynth/{flipped}/bypass", [n[0]])
    try:
        run_live(host, args.settle + args.part, fps=args.fps, before_frame=before, meter=meter)
    finally:
        stop.set()
        if hand is not None:
            hand.join()
        if scene == "mods":
            for at in addresses:
                say(at + "shape", ["off"])
        if scene == "flip":
            say(f"/lumensynth/{flipped}/bypass", [0])
    t0 = rows[0][0] + args.settle
    return [r[1:] for r in rows if r[0] >= t0]


def at(values, q):
    v = sorted(values)
    return 1000 * v[min(len(v) - 1, int(q * len(v)))]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--patch", default=fs.INSTRUMENT)
    ap.add_argument("--size", type=fp.size_of, default=(1920, 1080))
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--quality", default="medium")
    ap.add_argument("--fader", default="Crossfader")
    ap.add_argument("--at", type=float, default=0.0, help="where the fader stands in the other scenes (0 to 1)")
    ap.add_argument("--flip", help="the instance whose Bypass flips (default: the first that runs and has one)")
    ap.add_argument("--mods", type=int, default=60)
    ap.add_argument("--levels", type=lambda t: [int(x) for x in t.split(",")], default=[0, 1, 2, 3, 4])
    ap.add_argument("--scenes", type=lambda t: t.split(","), default=list(SCENES))
    ap.add_argument("--part", type=float, default=2.0)
    ap.add_argument("--settle", type=float, default=0.5)
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--media", type=fs.pairs, default=[])
    ap.add_argument("--set", type=lambda t: fs.pairs(t, fs.value), default=[])
    ap.add_argument("--json")
    ap.add_argument("--compiled", metavar="FOLDER", help="run the modules compiled in this folder")
    args = ap.parse_args()
    args.full_screen = None
    with tempfile.TemporaryDirectory(prefix="lumensynth-walk-") as folder:
        os.environ["LUMENSYNTH_CONFIG_DIR"] = folder
        with open(os.path.join(folder, "quality.json"), "w", encoding="utf-8") as f:
            json.dump({"level": args.quality}, f)
        patch = fs.prepare(args)
        cpu, hosts, ctx = fp.ThreadCpu(), {}, None
        apart = Apart(cpu)
        try:
            for level in args.levels:
                kept_params.LEVEL = level
                own = os.path.join(folder, str(level))
                os.makedirs(own)
                host = hosts[level] = Host(args.size, folder=own, ctx=ctx)
                ctx = host.ctx
                host.sends.projectors.enabled = False
                host.quality = args.quality
                mine = copy.deepcopy(patch)
                for inst in mine["instances"]:          # (two senders of one name would be one)
                    if inst["module"] == "video_out":
                        inst["params"]["sender"] = f"walk {level} {inst['id']}"
                host.load_patch(mine)
            faders = fs.faders(patch, args.fader)
            first = hosts[args.levels[0]]
            for level, host in hosts.items():
                kept_params.LEVEL = level
                run_live(host, 2.0, fps=args.fps)
            addresses = lfos(first, args.mods)
            flipped = args.flip or next(i for i in sorted(first.graph.ran) if first.graph.instances[i].manifest.bypass)
            print(f"{os.path.basename(args.patch)}: {len(first.graph.instances)} instances, {len(first.graph.ran)} run, "
                  f"{len(addresses)} LFOs, flips {flipped}, type {type(hosts[args.levels[-1]].graph).__name__}, {compiled.form()}, kept walk "
                  f"{'compiled' if compiled.is_compiled(kept_params) else 'python'}", flush=True)
            found = {}
            gc.collect()
            gc.freeze()                 # (five Hosts' objects: no full collection walks them all mid-frame)
            for r in range(args.rounds):
                for scene in args.scenes:
                    order = args.levels[r % len(args.levels):] + args.levels[:r % len(args.levels)]
                    for level in order if r % 2 == 0 else order[::-1]:
                        kept_params.LEVEL = level
                        found.setdefault((scene, level), []).append(
                            play(hosts[level], cpu, apart, scene, args, faders, addresses, flipped))
            errors = {level: h.status()["errors"] for level, h in hosts.items() if h.status()["errors"]}
            counted = {level: dict(getattr(h.graph, "counted", {})) for level, h in hosts.items()}
        finally:
            for host in reversed(hosts.values()):       # (the first made the context)
                host.release()
    table = summarise(found, args)
    show(table, errors, counted)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"patch": os.path.basename(args.patch), "form": compiled.form(), "table": table, "errors": errors, "counted": counted,
                       "frames": {f"{s} {n}": [[[round(x, 6) for x in row] for row in part] for part in parts]
                                  for (s, n), parts in found.items()}}, f)


def summarise(found, args):
    """[{scene, level, and for each number its median's and p95's range over the rounds and what it saves}]"""
    table = []
    for scene in args.scenes:
        plain = found[scene, args.levels[0]]
        for level in args.levels:
            parts, row = found[scene, level], {"scene": scene, "level": level}
            row["drew"] = round(statistics.fmean(r[5] for part in parts for r in part), 1)
            for k, name in enumerate(("wall", "cpu", "walk", "set_time", "run")):
                for q, said in ((0.5, "median"), (0.95, "p95")):
                    mine = [at([r[k] for r in part], q) for part in parts]
                    theirs = [at([r[k] for r in part], q) for part in plain]
                    saves = [a - b for a, b in zip(theirs, mine)]
                    row[f"{name} {said}"] = [round(min(mine), 2), round(max(mine), 2)]
                    row[f"{name} {said} saved"] = [round(min(saves), 2), round(statistics.median(saves), 2), round(max(saves), 2)]
            table.append(row)
    return table


def show(table, errors, counted):
    for name in ("walk", "cpu", "wall"):
        print(f"\n{SAID[name]}, ms a frame: range of the rounds' medians, and p95s; saved against the first level: median (least to most)")
        for r in table:
            s, p = r[f"{name} median saved"], r[f"{name} p95 saved"]
            print(f"  {r['scene']:5} {STEPS.get(r['level'], r['level']):18} {'-'.join(f'{x:.2f}' for x in r[f'{name} median']):>12}"
                  f"  saved {s[1]:5.2f} ({s[0]:.2f} to {s[2]:.2f})   p95 {'-'.join(f'{x:.2f}' for x in r[f'{name} p95']):>12}"
                  f"  saved {p[1]:5.2f} ({p[0]:.2f} to {p[2]:.2f})"
                  + (f"   set_time {'-'.join(f'{x:.2f}' for x in r['set_time median'])} run {'-'.join(f'{x:.2f}' for x in r['run median'])}"
                     f" drew {r['drew']}" if name == "walk" else ""))
    print(f"\ncounted {counted}")
    if errors:
        print(f"ERRORS {errors}")


if __name__ == "__main__":
    sys.exit(main())
