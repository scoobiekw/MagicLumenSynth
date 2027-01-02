"""PROTOTYPE, never merged: tools/walk_times.py turn about, one walk to a process, and what the kept walk
saves beside how far runs of one kind differ (docs/research/performance-review.md's addendum).

    python tools/walk_turns.py <out folder> --kinds old,kept --rounds 4 -- --patch my.json
    python tools/walk_turns.py <out folder> --kinds old,kept,old-c,kept-c --compiled build/both -- ...
    python tools/walk_turns.py <out folder> --report            read the results again

A kind: `old`, `kept` (all four steps), `step1` to `step4`, `rustp` (parameters alone in the Rust engine) or `rust`
(all its steps: lumensynth/rust_walk.py), with -c for the compiled modules. Each round runs each kind once,
in another order each round. A round takes the PC's quiet lock and gives it back, and is run again if a CI job started
on this PC in it; before and after each process it looks at C:'s free space and Explorer's window handles, and stops
if one is over its limit. With --in-turn whoever started it has the lock already (dist/pc_turn.py --alone): it takes
none, and a CI job ends the run, the round it started in thrown away.

--late runs tools/walk_late.py in place of walk_times.py: late frames and how evenly they come."""
import argparse
import collections
import ctypes
import glob
import json
import os
import shutil
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = r"C:\Software\MagicLumenSynth\dist\pc-quiet.lock"
NAME = "rust-walk-trial"
MOST_HANDLES, LEAST_GB = 4000, 10
LEVELS = {"old": 0, "kept": 4, "rustp": 5, "rust": 6, **{f"step{n}": n for n in (1, 2, 3, 4)}}


def processes(name):
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    return [int(row.split('","')[1]) for row in out.splitlines() if row.startswith('"')]


def explorer_handles():
    user, kernel, most = ctypes.windll.user32, ctypes.windll.kernel32, 0
    kernel.OpenProcess.restype = ctypes.c_void_p
    user.GetGuiResources.argtypes, kernel.CloseHandle.argtypes = [ctypes.c_void_p, ctypes.c_uint], [ctypes.c_void_p]
    for pid in processes("explorer.exe"):
        h = kernel.OpenProcess(0x1000, False, pid)
        if h:
            most = max(most, user.GetGuiResources(h, 1))
            kernel.CloseHandle(h)
    return most


def look():
    """(Explorer's window handles, C:'s free GB); ends the run where a limit is passed."""
    handles, free = explorer_handles(), shutil.disk_usage("C:\\").free / 2**30
    if handles > MOST_HANDLES or free < LEAST_GB:
        raise SystemExit(f"STOPPED: Explorer has {handles} window handles, C: {free:.1f} GB free")
    return handles, free


def take():
    while True:
        while processes("Runner.Worker.exe"):
            time.sleep(10)
        try:
            os.mkdir(LOCK)
        except FileExistsError:
            time.sleep(0.5)
            continue
        with open(os.path.join(LOCK, "owner.txt"), "w", encoding="utf-8") as f:
            f.write(f"{NAME} {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        for _ in range(10):             # (CI's next job in the queue starts seconds after the last one ended)
            time.sleep(1)
            if processes("Runner.Worker.exe"):
                break
        else:
            return
        give_back()


def give_back():
    try:
        with open(os.path.join(LOCK, "owner.txt"), encoding="utf-8") as f:
            mine = f.read().startswith(NAME)
    except OSError:
        return
    if mine:
        shutil.rmtree(LOCK)


def run(args, kind, r, rest):
    name, _, form = kind.partition("-")
    out = os.path.join(args.out, f"{kind}.{r}")
    tool = ["walk_late.py", "--level"] if args.late else ["walk_times.py", "--levels"]
    cmd = [sys.executable, "-u", os.path.join(HERE, tool[0]), tool[1], str(LEVELS[name]), "--json", out + ".json", *rest]
    if form == "c":
        cmd += ["--compiled", args.compiled]
    with open(out + ".txt", "w", encoding="utf-8") as f:
        return subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, timeout=180).returncode


def at(values, q):
    v = sorted(values)
    return 1000 * v[min(len(v) - 1, int(q * len(v)))]


def report(folder, kinds):
    runs = collections.defaultdict(dict)        # (kind, scene) -> {round: {number: ms}}
    for path in glob.glob(os.path.join(folder, "*.json")):
        kind, r = os.path.basename(path)[:-5].rsplit(".", 1)
        with open(path, encoding="utf-8") as f:
            found = json.load(f)
        for scene, parts in found["frames"].items():
            rows = [row for part in parts for row in part]
            runs[kind, scene.split()[0]][int(r)] = {
                **{f"{n} {said}": at([row[k] for row in rows], q) for k, n in enumerate(("wall", "cpu", "walk", "set_time", "run"))
                   for q, said in ((0.5, "median"), (0.95, "p95"))}, "drew": statistics.fmean(row[5] for row in rows), "frames": len(rows)}
    kinds = kinds or sorted({k for k, _ in runs})
    for scene in sorted({s for _, s in runs}):
        print(f"\n{scene}: ms a frame; each run's figure in order, the middle one, and how far runs of the kind differ")
        for number in ("walk median", "walk p95", "cpu median", "cpu p95", "wall median", "wall p95", "set_time median", "run median"):
            print(f"  {number}")
            for kind in kinds:
                mine = runs.get((kind, scene), {})
                if not mine:
                    continue
                v = [mine[r][number] for r in sorted(mine)]
                line = f"    {kind:8} {' '.join(f'{x:6.2f}' for x in v)}   middle {statistics.median(v):6.2f}   spread {max(v) - min(v):5.2f}"
                name, _, form = kind.partition("-")
                base = runs.get(("old" + ("-c" if form else ""), scene), {})
                if name != "old" and base:
                    saved = [base[r][number] - mine[r][number] for r in sorted(mine.keys() & base.keys())]
                    line += f"   saves {statistics.median(saved):5.2f} ({min(saved):.2f} to {max(saved):.2f})"
                elif form and runs.get(("old", scene)):
                    base = runs["old", scene]
                    saved = [base[r][number] - mine[r][number] for r in sorted(mine.keys() & base.keys())]
                    line += f"   saves {statistics.median(saved):5.2f} ({min(saved):.2f} to {max(saved):.2f}) against plain"
                print(line + (f"   drew {statistics.fmean(m['drew'] for m in mine.values()):.1f}, {sum(m['frames'] for m in mine.values())} frames"
                              if number == "cpu median" else ""))


def report_late(folder, kinds):
    """Each run's late frames and the longest gaps between two frames, part by part."""
    for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
        kind, r = os.path.basename(path)[:-5].rsplit(".", 1)
        if kinds and kind not in kinds:
            continue
        with open(path, encoding="utf-8") as f:
            found = json.load(f)
        for spec, move in found["moves"].items():
            for part, p in move["parts"].items():
                gap, work, cpu = p["interval_ms"], p["work_ms"], p["cpu_ms"]
                print(f"  {spec:12} {part:7} {kind:8} round {r}: {p['late']:3d} late, {p['over']:3d} over, of {work['frames']:4d}; from one frame "
                      f"to the next p99 {gap['p99']:6.2f} worst {gap['max']:6.2f}; work median {work['median']:5.2f} p95 {work['p95']:5.2f} "
                      f"p99 {work['p99']:5.2f} worst {work['max']:6.2f}; CPU median {cpu['median']:5.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--kinds", type=lambda t: t.split(","), default=[])
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--first", type=int, default=0, help="the first round's number: later ones add to a folder's results")
    ap.add_argument("--compiled")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--in-turn", action="store_true")
    ap.add_argument("--late", action="store_true")
    args, rest = ap.parse_known_args()
    rest = [a for a in rest if a != "--"]
    if not args.report:
        os.makedirs(args.out, exist_ok=True)
        rounds = list(range(args.first, args.first + args.rounds))
        while rounds:
            r = rounds.pop(0)
            order = args.kinds[r % len(args.kinds):] + args.kinds[:r % len(args.kinds)]
            if not args.in_turn:
                take()
            try:
                for kind in order if r % 2 == 0 else order[::-1]:
                    handles, free = look()
                    t = time.monotonic()
                    code = run(args, kind, r, rest)
                    after = look()
                    print(f"{time.strftime('%H:%M:%S')} round {r} {kind}: exit {code}, {time.monotonic() - t:.0f} s; Explorer's window "
                          f"handles {handles} -> {after[0]}, C: {free:.1f} -> {after[1]:.1f} GB", flush=True)
                    if code:
                        raise SystemExit(f"{kind} failed: see {args.out}")
                    if processes("Runner.Worker.exe"):
                        if args.in_turn:
                            for done in glob.glob(os.path.join(args.out, f"*.{r}.json")):
                                os.remove(done)
                            raise SystemExit(f"STOPPED: a CI job started in round {r}, which is thrown away")
                        print(f"a CI job started in round {r}: it is run again", flush=True)
                        rounds.insert(0, r)
                        break
            finally:
                if not args.in_turn:
                    give_back()
            if not args.in_turn:
                time.sleep(6)               # (another session may be waiting for the lock)
    (report_late if args.late else report)(args.out, args.kinds)


if __name__ == "__main__":
    sys.exit(main())
