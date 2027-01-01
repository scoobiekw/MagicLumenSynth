"""What moving a fader costs, frame by frame: sweep the patch's faders while the frames run, and
compare the frames of each sweep with the frames standing still at both ends and in the middle
(docs/research/performance-review.md).

It runs as tools/frame_profile.py does: a Host of its own in a throwaway settings folder, its
Outputs renamed, no Full Screen window; the patch file is read, never written.

    python tools/fader_sweep.py                                        # the Performance instrument, its Crossfader
    python tools/fader_sweep.py --patch my.json --moves "Crossfader,Master,Logo" --fps 30
    python tools/fader_sweep.py --moves "Crossfader+Master+Logo"       # one move, three faders at once
    python tools/fader_sweep.py --moves "comp/opacity1:1:0"            # any float, from its first value to its second
    python tools/fader_sweep.py --media clip1=a.mov,clip2=b.mov --set side_a_src1/program=1,side_b_src1/program=2
    python tools/fader_sweep.py --viewers 640x360 --gpu --json out.json
    python tools/fader_sweep.py --lines 30                             # and which functions and lines the time is in
    python tools/fader_sweep.py --stages                               # and which steps the slow frames spend it in
    python tools/fader_sweep.py --fps 1000                             # unpaced: the card at full clock

A move names a fader by its name on the patch's Perform page, or by instance/parameter. Each move is
played in four parts, `--part` seconds each and `--rounds` times over, by turns so that drift in the
PC's load falls on all of them alike:
  low      still at the low end
  sweep    up and down between the ends, a full turn every `--period` seconds, `--rate` messages a
           second a fader, from another thread (--path "batch": Host.apply_control_messages at the
           next frame, as OSC's; "hand": Host.apply_control_message from that thread, as the page's)
  middle   still at the middle
  high     still at the high end
The first `--settle` seconds of each part aren't counted in low, middle and high (a part before it is
still gliding in), and are counted on their own as "land" (the jump into it: a cut).

Printed for each part: the frame's work (median, p95, p99, worst), the frame thread's CPU time in it,
late frames (the next began more than half a frame after it was due), and how many instances ran. With --gpu, the GPU's
time, as live.FrameCost reads it (a query a pass, four frames later, so nothing waits). After them, the
worst frames, each with what happened in it: instances that began to run, textures made, programs
compiled, garbage collections (on any thread).

Time only while nothing else loads the computer, and run it twice: results vary by 10 to 20 percent."""
import argparse
import bisect
import contextlib
import gc
import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import moderngl  # noqa: E402

import frame_profile as fp  # noqa: E402
from lumensynth import on_air  # noqa: E402
from lumensynth import screens  # noqa: E402
from lumensynth.graph import Graph  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from lumensynth.live import FrameCost  # noqa: E402
from lumensynth.live import run_live  # noqa: E402
from lumensynth.media_host import MediaService  # noqa: E402
from lumensynth.pixel_upload import PixelUpload  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402
from lumensynth.sends import Sends  # noqa: E402
from lumensynth.sends import SpoutSender  # noqa: E402
from lumensynth.services import SendService  # noqa: E402
from lumensynth.viewer_feed import GpuReadback  # noqa: E402

SMALL = "small"
INSTRUMENT = os.path.join(fp.ROOT, "patches", "performance_instrument.json")
PARTS = ("low", "sweep", "middle", "high")


# ---------------------------------------------------------------- moves
def faders(patch, spec):
    """[(instance id, parameter id, low, high)] of a move's text: names on the Perform page or
    instance/parameter, joined by +, each with :low:high where its ends aren't 0 and 1."""
    names = {(row.get("name") or "/".join(row["param"])).lower(): tuple(row["param"])      # no name: its parameter's
             for row in patch.get("perform", []) if "param" in row}
    found = []
    for part in spec.split("+"):
        name, *ends = part.strip().split(":")
        low, high = (float(e) for e in ends) if len(ends) == 2 else (0.0, 1.0)
        at = names.get(name.lower()) or (tuple(name.split("/")) if name.count("/") == 1 else None)
        if at is None:
            raise ValueError(f"no fader called {name!r} on the Perform page (it has {', '.join(sorted(names)) or 'none'})")
        found.append((*at, low, high))
    return found


def triangle(t, period):
    """0 up to 1 and back to 0 over `period` seconds."""
    x = (t / period) % 1.0
    return 2 * x if x < 0.5 else 2 - 2 * x


class Plan:
    """The parts of a run on the clock: part(t) -> (move number, part's name, seconds into it)."""

    def __init__(self, moves, seconds, rounds):
        self.rows, at = [], 0.0
        for r in range(rounds):
            for n in range(len(moves)):
                for name in PARTS:
                    self.rows.append((at, n, name, r))
                    at += seconds
        self.seconds = at
        self._starts = [row[0] for row in self.rows]

    def part(self, t):
        k = min(len(self.rows) - 1, max(0, bisect.bisect_right(self._starts, t) - 1))
        at, n, name, _ = self.rows[k]
        return n, name, t - at, k


class Sampler(threading.Thread):
    """Where the frame thread is while it works on a frame, looked at from a thread of its own about
    a thousand times a second (sys._current_frames): each look counts the line the frame thread is
    at, a call into C included (the line's own time), and every function on its stack (the
    function's time with what it calls). A share of the looks is a share of the frame's time: cProfile
    can't say this, since on Python 3.12 it counts every thread. The interpreter switches threads
    every 0.2 ms meanwhile, so a look lands close to when it was asked for. A call into C that keeps
    the interpreter (moderngl's, SpoutGL's, cyndilib's) can't be looked at while it runs: its time
    lands on the line where the interpreter is next let go, usually the line after the call. So read
    a line's time as "this line or the call just before it", and a function's time as exact."""

    def __init__(self, thread, every=0.0005):
        super().__init__(name="fader-sweep-sampler", daemon=True)
        self.thread, self.every = thread, every
        self.working = False            # the frame thread is inside a frame's work
        self.looks = []                 # (when, the line, the functions on the stack)
        self.stop = threading.Event()

    def run(self):
        interval = sys.getswitchinterval()
        sys.setswitchinterval(0.0002)
        try:
            while not self.stop.wait(self.every):
                if not self.working:
                    continue
                frame = sys._current_frames().get(self.thread)
                if frame is None or not self.working:
                    continue
                line = (frame.f_code.co_filename, frame.f_lineno, frame.f_code.co_name)
                stack = set()
                while frame is not None:
                    stack.add((frame.f_code.co_filename, frame.f_code.co_firstlineno, frame.f_code.co_name))
                    frame = frame.f_back
                self.looks.append((time.perf_counter(), line, stack))
        finally:
            sys.setswitchinterval(interval)


def where(path):
    """A source file's path as the tables show it: from the repository, or from its package."""
    path = path.replace("\\", "/")
    root = fp.ROOT.replace("\\", "/") + "/"
    if path.startswith(root):
        return path[len(root):]
    return path.split("site-packages/")[-1].split("/Lib/")[-1]


def looks_table(looks, frames, most):
    """{"lines": [[ms a frame, "file:line function"]], "functions": [...]} of the `most` biggest, from
    the looks that fell in `frames`: a share of the looks times the frames' mean work."""
    if not looks or not frames:
        return None
    ms = 1000 * sum(f["work"] for f in frames) / len(frames) / len(looks)
    lines, functions, files = {}, {}, {}
    for _, line, stack in looks:
        lines[line] = lines.get(line, 0) + 1
        files[where(line[0])] = files.get(where(line[0]), 0) + 1
        for fn in stack:
            functions[fn] = functions.get(fn, 0) + 1

    def top(counts):
        rows = sorted(counts.items(), key=lambda kv: -kv[1])[:most]
        return [[round(n * ms, 3), f"{where(path)}:{line} {name}"] for (path, line, name), n in rows]
    by_file = sorted(((round(n * ms, 3), name) for name, n in files.items()), reverse=True)[:most]
    return {"looks": len(looks), "files": by_file, "lines": top(lines), "functions": top(functions)}


class Hand(threading.Thread):
    """The hand on the faders: sends each part's values from a thread of its own."""

    def __init__(self, host, moves, plan, rate, period, path):
        super().__init__(name="fader-sweep-hand", daemon=True)
        self.host, self.moves, self.plan = host, moves, plan
        self.rate, self.period, self.path = rate, period, path
        self.start_at, self.stop, self.sent, self.refused = None, threading.Event(), 0, 0
        self.call_seconds = []

    def put(self, n, x):
        messages = [(f"/lumensynth/{i}/{p}", [lo + (hi - lo) * x]) for i, p, lo, hi in self.moves[n]]
        t = time.perf_counter()
        if self.path == "batch":
            oks = self.host.at_next_frame(lambda: self.host.apply_control_messages(messages))
        else:
            oks = [self.host.apply_control_message(a, v) for a, v in messages]
        self.call_seconds.append(time.perf_counter() - t)
        self.sent += len(messages)
        self.refused += oks.count(False)

    def run(self):
        last, due = None, time.perf_counter()
        while not self.stop.is_set():
            if self.start_at is None:
                time.sleep(0.002)
                due = time.perf_counter()
                continue
            n, name, into, k = self.plan.part(time.perf_counter() - self.start_at)
            if name == "sweep":
                self.put(n, triangle(into, self.period))
            elif last != k:
                self.put(n, {"low": 0.0, "middle": 0.5, "high": 1.0}[name])
            last = k
            due += 1.0 / self.rate
            time.sleep(max(0.0, due - time.perf_counter()))


# ---------------------------------------------------------------- what happened in a frame
def wrap_steps(t):
    """Timers on the steps a slow frame may spend its time in: those that can wait, and the walk's."""
    t.wrap(Host, "set_time", "set_time (glides, modulators)")
    t.wrap(Host, "run_frame")
    t.wrap(Graph, "run", "graph.run")
    t.wrap(Graph, "_run_these", "graph._run_these (every instance)")
    t.wrap(Graph, "_take_pictures", "graph._take_pictures (gone idle)")
    t.wrap(on_air, "live_outputs", "on_air.live_outputs")
    t.wrap(on_air, "sent", "on_air.sent")
    t.wrap(Sends, "end_frame", "Sends.end_frame")
    t.wrap(Graph, "_pass", "graph._pass (a module's whole pass)")
    t.wrap(Graph, "_copy_loops", "graph._copy_loops (feedback)")
    t.wrap(Graph, "_give_pictures", "graph._give_pictures (waking)")
    t.wrap(Graph, "_hold_key", "graph._hold_key (and a source's upload)")
    t.wrap(MediaService, "hold_key", "Media (tick, upload)")
    t.wrap(CpuReceiver, "texture", "NDI or camera (take, upload)")
    t.wrap(PixelUpload, "write", "PixelUpload.write")
    t.wrap(SendService, "after", "an Output's encode and send")
    t.wrap(SpoutSender, "send", "SpoutSender.send")
    t.wrap(moderngl.VertexArray, "render", "gl render")
    t.wrap(moderngl.Buffer, "write", "gl Buffer.write")
    t.wrap(moderngl.Texture, "write", "gl Texture.write")
    t.wrap(moderngl.Framebuffer, "clear", "gl clear")
    t.wrap(moderngl.Framebuffer, "use", "gl Framebuffer.use")
    t.wrap(GpuReadback, "ready", "Viewers: collect")
    t.wrap(GpuReadback, "request", "Viewers: request")


class Collections:
    """Every garbage collection: (start, seconds, generation)."""

    def __init__(self):
        self.rows, self._at = [], {}

    def __call__(self, phase, info):
        if phase == "start":
            self._at[threading.get_ident()] = time.perf_counter()
        else:
            at = self._at.pop(threading.get_ident(), None)
            if at is not None:
                self.rows.append((at, time.perf_counter() - at, info["generation"]))


class ReadCost(FrameCost):
    """live.FrameCost, keeping each frame's GPU time, {frame: seconds}, and each instance's passes'
    in it, {frame: {instance id: seconds}} (an instance that held its picture counts as what its
    pass cost when it last drew, as the Canvas wizard counts it)."""

    def __init__(self, ctx):
        super().__init__(ctx, frames=1)
        self.by_frame, self.passes, self._n = {}, {}, 0

    def begin(self):
        self._gpu.clear()
        read = self._pending[0] if len(self._pending) >= self.lag else ()
        super().begin()
        if self._gpu:
            self.by_frame[self._n - self.lag] = self._gpu[-1]
            self.passes[self._n - self.lag] = {key: self._last[key] for key, _ in read if key in self._last}
        self._n += 1


def clock_log(stop, rows):
    """The graphics card's clocks (graphics, memory) ten times a second, with nvidia-smi where there is one."""
    with contextlib.suppress(OSError):
        p = subprocess.Popen(["nvidia-smi", "--query-gpu=clocks.sm,clocks.mem,utilization.gpu,power.draw",
                              "--format=csv,noheader,nounits", "-lms", "100"], stdout=subprocess.PIPE, text=True)
        threading.Thread(target=lambda: (stop.wait(), p.terminate()), daemon=True).start()
        for line in p.stdout:
            with contextlib.suppress(ValueError):
                rows.append((time.perf_counter(), *(float(x) for x in line.split(","))))


def small_full_screen(size=(480, 270)):
    """Full Screen windows of `size` px in the corner of the first display, whatever display they
    name: the Full Screen's own path (a window of its own, fed over Spout, drawn at the display's
    refresh) without covering a display."""
    window, place = screens._Glfw.window, screens._Window.place

    def small(display):
        return display._replace(width=size[0], height=size[1])
    screens.find = lambda displays, wanted: displays[0] if displays else None
    screens._Glfw.window = lambda self, display, *args: window(self, small(display), *args)
    screens._Window.place = lambda self, display: place(self, small(display))


def prepare(args):
    """The patch as it is swept: made safe (frame_profile.load), its Full Screen a Video Out (which
    draws as it does, over Spout), and --media and --set put in."""
    patch = fp.load(args.patch, args.size)
    for inst in patch["instances"]:
        if inst["module"] == "fullscreen_out" and args.full_screen:
            inst["params"].update(on=True, display=args.full_screen)
        elif inst["module"] == "fullscreen_out":
            inst["module"] = "video_out"
            inst.pop("version", None)
            inst["params"] = {"sender": f"profile {inst['id']}"}
    by_id = {i["id"]: i for i in patch["instances"]}
    for iid, path in args.media:
        by_id[iid]["params"]["file"] = os.path.abspath(path)
    for at, value in args.set:
        iid, pid = at.split("/")
        if iid not in by_id:
            raise ValueError(f"--set {at}: no such instance")
        by_id[iid]["params"][pid] = value
    return patch


def sweep(args):
    with tempfile.TemporaryDirectory(prefix="lumensynth-sweep-") as folder:
        os.environ["LUMENSYNTH_CONFIG_DIR"] = folder
        with open(os.path.join(folder, "quality.json"), "w", encoding="utf-8") as f:
            json.dump({"level": args.quality}, f)
        with Host(args.size, folder=folder) as host:
            host.sends.projectors.enabled = False
            if args.full_screen == SMALL:
                small_full_screen()
            host.quality = args.quality
            patch = prepare(args)
            moves = [faders(patch, spec) for spec in args.moves]
            host.load_patch(patch)
            return measure(args, host, moves)


def measure(args, host, moves):
    plan = Plan(moves, args.part, args.rounds)
    cpu = fp.ThreadCpu()
    viewers = fp.Viewers(host, args.viewers, early=True, fps=args.fps) if args.viewers else None
    hand = Hand(host, moves, plan, args.rate, args.period, args.path)
    frames, collections, clocks, stop, steps = [], Collections(), [], threading.Event(), fp.Timers()
    steps.thread = threading.get_ident()
    cost = ReadCost(host.ctx) if args.gpu else None
    sampler = Sampler(threading.get_ident()) if args.lines else None
    state = {"made": host.pool.made, "programs": host.programs.compiled, "ran": set()}

    class Meter(fp.Meter):
        def add(self, start, end):
            if sampler is not None:
                sampler.working = False
            g = host.graph
            ran = set(g.ran)
            drew = {i for i in ran if i not in g.held}
            frames.append({"start": start, "work": end - start, "cpu": self.cpu.now() - self._cpu_at,
                           "ran": len(ran), "drew": len(drew), "woke": sorted(ran - state["ran"])[:12],
                           "made": host.pool.made - state["made"], "compiled": host.programs.compiled - state["programs"]})
            if args.stages:
                steps.end_frame()
                frames[-1]["steps"] = steps.frames.pop()
            state["made"], state["programs"], state["ran"] = host.pool.made, host.programs.compiled, ran

    inner = inner_plain = Host.__dict__["set_time"]

    def set_time(self, seconds):
        meter.begin()
        if sampler is not None:
            sampler.working = True
        if cost is not None:
            cost.begin()
        if viewers is not None:
            viewers.collect(viewers.last + 1)
        return inner(self, seconds)

    def each_frame(n):
        if viewers is not None:
            viewers.frame(n)
        if cost is not None:
            cost.end()

    meter = Meter(cpu)
    gc.callbacks.append(collections)
    threading.Thread(target=clock_log, args=(stop, clocks), daemon=True).start()
    hand.start()
    if sampler is not None:
        sampler.start()
    if args.stages:
        wrap_steps(steps)
        inner_plain, inner = inner, Host.__dict__["set_time"]
    Host.set_time = set_time
    try:
        host.graph.timer = cost
        hand.put(0, 0.0)
        run_live(host, args.warm_up, fps=args.fps, each_frame=each_frame, meter=meter)
        frames.clear()
        collections.rows.clear()
        if cost is not None:
            cost.reset()
            cost.by_frame.clear()
            cost._n = 0
        if viewers is not None:
            viewers.drain()
        t0 = hand.start_at = time.perf_counter()
        run_live(host, plan.seconds, fps=args.fps, each_frame=each_frame, meter=meter)
    finally:
        hand.stop.set()
        stop.set()
        if sampler is not None:
            sampler.stop.set()
            sampler.join(1.0)
        Host.set_time = inner_plain
        steps.undo()
        gc.callbacks.remove(collections)
        if viewers is not None:
            viewers.drain()
            viewers.release()
        host.graph.timer = None
    if cost is not None:
        for n, s in cost.by_frame.items():
            if 0 <= n < len(frames):
                frames[n]["gpu"] = s
                frames[n]["passes"] = cost.passes.get(n, {})
    out = results(args, host, plan, frames, collections.rows, clocks, hand, t0, sampler.looks if sampler else [])
    # how evenly each Full Screen's display showed the frames (lumensynth/present_log.py), warm-up included
    out["shown"] = {owner: shown.counts() for owner, shown in dict(host.sends.screens.shown).items()}
    return out


# ---------------------------------------------------------------- results
def results(args, host, plan, frames, collected, clocks, hand, t0, looks=()):
    period = 1.0 / args.fps
    for f, after in zip(frames, [*frames[1:], None]):
        f["interval"] = after["start"] - f["start"] if after is not None else None
        n, name, into, _ = plan.part(f["start"] - t0)
        f["move"], f["part"] = n, name if name == "sweep" or into >= args.settle else "land"
        f["into"] = into
        near = [c for c in clocks if abs(c[0] - f["start"]) < 0.2]
        if near:
            f["clocks"] = min(near, key=lambda c: abs(c[0] - f["start"]))[1:3]
        f["gc"] = [(round(1000 * s, 1), g) for at, s, g in collected if f["start"] - period < at < f["start"] + f["work"] and s > 0.0005]
    out = {"patch": os.path.basename(args.patch), "canvas": list(host.graph.size), "fps": args.fps, "rate": args.rate,
           "path": args.path, "viewers": args.viewers, "machine": fp.machine(host), "errors": host.status()["errors"],
           "messages": hand.sent, "refused": hand.refused, "send_ms": fp.summary(hand.call_seconds), "moves": {},
           "gc": {f"generation {g}": fp.summary([s for _, s, gen in collected if gen == g]) for g in (0, 1, 2)},
           "clock_mhz": fp.summary([c[1] for c in clocks if c[0] >= t0], 1.0),
           "memory_mhz": fp.summary([c[2] for c in clocks if c[0] >= t0], 1.0)}
    for n, spec in enumerate(args.moves):
        mine = [f for f in frames if f["move"] == n]
        parts = {}
        for name in ("low", "sweep", "middle", "high", "land"):
            some = [f for f in mine if f["part"] == name]
            if not some:
                continue
            spans = [f["interval"] for f in some if f["interval"]]
            parts[name] = {"work_ms": fp.summary([f["work"] for f in some]), "cpu_ms": fp.summary([f["cpu"] for f in some]),
                           "gpu_ms": fp.summary([f["gpu"] for f in some if "gpu" in f]),
                           "interval_ms": fp.summary(spans), "late": sum(1 for s in spans if s > 1.5 * period),
                           "over": sum(1 for f in some if f["work"] > period),
                           "drew": round(sum(f["drew"] for f in some) / len(some), 1),
                           "ran": round(sum(f["ran"] for f in some) / len(some), 1)}
            parts[name]["memory_mhz"] = memory_table(some)
            if args.stages:
                parts[name]["steps"] = steps_table(some)
        worst = sorted(mine, key=lambda f: -f["work"])[:args.worst]
        where_at = {}
        for label, names in (("at the ends", ("low", "high")), ("in the fade", ("sweep", "middle"))):
            some = [f for f in mine if f["part"] in names]
            spans = [(f["start"], f["start"] + f["work"]) for f in some]
            inside = [look for look in looks if any(a <= look[0] <= b for a, b in spans)] if looks else []
            if inside:
                where_at[label] = looks_table(inside, some, args.lines)
        card = {}
        for label, names in (("at the low end", ("low",)), ("in the fade", ("sweep", "middle")), ("at the high end", ("high",))):
            some = [f["passes"] for f in mine if f["part"] in names and f.get("passes")]
            if some:
                ids = {i for passes in some for i in passes}
                rows = sorted(((1000 * sum(p.get(i, 0.0) for p in some) / len(some), i) for i in ids), reverse=True)
                card[label] = {"passes": round(sum(len(p) for p in some) / len(some), 1), "ms": round(sum(ms for ms, _ in rows), 3),
                               "by_instance": [[round(ms, 3), i, host.graph.instances[i].manifest.id if i in host.graph.instances else ""]
                                               for ms, i in rows[:args.gpu_rows]]}
        out["moves"][spec] = {"parts": parts, "where": where_at, "card": card, "worst": [
            {"work_ms": round(1000 * f["work"], 2), "cpu_ms": round(1000 * f["cpu"], 2), "part": f["part"], "into": round(f["into"], 2),
             "drew": f["drew"], "woke": f["woke"], "textures": f["made"],
             "programs": f["compiled"], "gc_ms": f["gc"],
             "steps": over_usual(f, mine) if args.stages else []} for f in worst]}
    return out


def memory_table(frames):
    """{the card's memory clock, MHz: [frames that ran at it, their median ms]}: a card that has
    dropped it moves pictures many times slower."""
    at = {}
    for f in frames:
        if "clocks" in f:
            at.setdefault(int(f["clocks"][1]), []).append(1000 * f["work"])
    return {mhz: [len(ms), round(sorted(ms)[len(ms) // 2], 2)] for mhz, ms in sorted(at.items())}


def over_usual(frame, frames, most=6):
    """[[step, ms in `frame`, its median ms over `frames`]], the steps furthest over their median first."""
    rows = []
    for name, seconds in frame["steps"][0].items():
        usual = sorted(f["steps"][0].get(name, 0.0) for f in frames)[len(frames) // 2]
        rows.append([name, round(1000 * seconds, 2), round(1000 * usual, 2)])
    return sorted(rows, key=lambda r: r[2] - r[1])[:most]


def steps_table(frames):
    """{step: [ms a frame in the faster half of `frames`, in the slowest tenth, calls a frame]}"""
    by_work = sorted(frames, key=lambda f: f["work"])
    fast, slow = by_work[:max(1, len(by_work) // 2)], by_work[-max(1, len(by_work) // 10):]

    def mean(some, name, k):
        return sum(f["steps"][k].get(name, 0) for f in some) / len(some)
    names = {n for f in frames for n in f["steps"][0]}
    rows = {n: [round(1000 * mean(fast, n, 0), 3), round(1000 * mean(slow, n, 0), 3), round(mean(fast, n, 1), 1)] for n in names}
    return dict(sorted(rows.items(), key=lambda kv: -kv[1][1]))


def show(out):
    print(f"\n{out['patch']} at {out['canvas'][0]}x{out['canvas'][1]}, {out['fps']:g} fps, {out['rate']:g} messages a second a fader "
          f"({out['path']}), on {out['machine']['renderer']}")
    if out["errors"]:
        print(f"  ERRORS: {out['errors']}")
    c, s = out["clock_mhz"], out["send_ms"]
    print(f"  {out['messages']} messages ({out['refused']} refused), the sender's call {s['median']:.2f} ms, p99 {s['p99']:.2f}"
          + (f"; GPU clock median {c['median']:.0f} MHz" if c else ""))
    for name, g in out["gc"].items():
        if g:
            print(f"  garbage collection, {name}: {g['frames']} times, mean {g['mean']:.2f}, worst {g['max']:.1f} ms")
    for owner, n in out["shown"].items():
        up = ", ".join(f"{frames} up {refreshes}" for refreshes, frames in n["up"].items())
        print(f"  the display showed {owner}'s frames: {n['frames']} frames, {n['uneven']} uneven ({up}); "
              f"{n['never']} never shown; {n['swaps']} swaps, {n['late']} late")
    for spec, move in out["moves"].items():
        print(f"\n== {spec}\n   {'part':8s}{'median':>8s}{'p95':>8s}{'p99':>8s}{'worst':>8s}{'CPU':>8s}{'GPU':>8s}{'GPU p95':>8s}"
              f"{'late':>6s}{'over':>6s}{'of':>6s}{'drew':>7s}{'ran':>7s}   (ms a frame)")
        for name, p in move["parts"].items():
            w, g = p["work_ms"], p["gpu_ms"]
            print(f"   {name:8s}{w['median']:8.2f}{w['p95']:8.2f}{w['p99']:8.2f}{w['max']:8.2f}{p['cpu_ms']['median']:8.2f}"
                  f"{g['median'] if g else math.nan:8.2f}{g['p95'] if g else math.nan:8.2f}{p['late']:6d}{p['over']:6d}{w['frames']:6d}{p['drew']:7.1f}{p['ran']:7.1f}")
        for name, p in move["parts"].items():
            if "steps" in p and name != "land":
                print(f"   steps, {name}: ms in the faster half | in the slowest tenth | calls   (each includes those it calls)")
                for step, (fast, slow, calls) in p["steps"].items():
                    print(f"     {fast:8.3f} |{slow:8.3f} |{calls:7.1f}   {step}")
        for label, c in move["card"].items():
            print(f"   {label}, the card's ms a frame by instance: {c['ms']:.2f} in {c['passes']} passes")
            for ms, inst, module in c["by_instance"]:
                print(f"     {ms:8.3f}   {inst} ({module})")
        for label, table in move["where"].items():
            for kind, what in (("files", "the lines' own time, summed"), ("functions", "with what they call"),
                               ("lines", "their own time, a call into C included")):
                print(f"   {label}, ms a frame by {kind[:-1]} ({what}; {table['looks']} looks)")
                for ms, name in table[kind]:
                    print(f"     {ms:8.3f}   {name}")
        for f in move["worst"]:
            print(f"     {f['work_ms']:7.2f} ms ({f['cpu_ms']:.2f} CPU) {f['part']} at {f['into']:.2f} s, drew {f['drew']}"
                  + (f", {f['textures']} textures or framebuffers made" if f["textures"] else "")
                  + (f", {f['programs']} programs compiled" if f["programs"] else "")
                  + (f", gc {f['gc_ms']}" if f["gc_ms"] else "") + (f", woke {' '.join(f['woke'])}" if f["woke"] else ""))
            if f["steps"]:
                print("               over the usual: " + "; ".join(f"{step} {ms:.1f} ({usual:.1f})" for step, ms, usual in f["steps"]))


def pairs(text, convert=str):
    return [(k.strip(), convert(v.strip())) for k, _, v in (p.partition("=") for p in text.split(",") if p.strip())]


def value(text):
    with contextlib.suppress(ValueError):
        return float(text)
    return {"true": True, "false": False}.get(text, text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawTextHelpFormatter,
                                 epilog=__doc__.split("\n\n", 1)[1])
    ap.add_argument("--patch", default=INSTRUMENT, help="a patch file (default: the bundled Performance instrument)")
    ap.add_argument("--moves", default="Crossfader", type=lambda t: [m.strip() for m in t.split(",") if m.strip()],
                    help="comma-separated (default Crossfader)")
    ap.add_argument("--size", type=fp.size_of, default=(1920, 1080), help="the canvas, WxH (default 1920x1080)")
    ap.add_argument("--fps", type=float, default=30.0, help="default 30")
    ap.add_argument("--quality", choices=("low", "medium", "high"), default="medium")
    ap.add_argument("--part", type=float, default=3.0, help="seconds a part (default 3)")
    ap.add_argument("--rounds", type=int, default=2, help="times over (default 2)")
    ap.add_argument("--period", type=float, default=1.0, help="seconds a fader takes up and back down (default 1)")
    ap.add_argument("--settle", type=float, default=0.5, help="seconds of a still part counted apart (default 0.5)")
    ap.add_argument("--warm-up", type=float, default=3.0, help="seconds of frames dropped first (default 3)")
    ap.add_argument("--rate", type=float, default=100.0, help="messages a second a fader (default 100)")
    ap.add_argument("--path", choices=("batch", "hand"), default="batch")
    ap.add_argument("--viewers", type=fp.size_of, help="read every Viewer back at WxH, as the page's panes do")
    ap.add_argument("--media", type=pairs, default=[], help="files for Media instances: id=path,id=path")
    ap.add_argument("--set", type=lambda t: pairs(t, value), default=[], help="parameters to start from: instance/parameter=value,...")
    ap.add_argument("--gpu", action="store_true", help="the GPU's time too")
    ap.add_argument("--full-screen", metavar="DISPLAY", help=f"keep a Full Screen output as it is, its window fed over Spout and drawn at the "
                    f"display's refresh, on the display of this name (which it covers), or {SMALL!r}: in a small window in the corner of the "
                    "first display. Without it a Full Screen is swept as a Video Out")
    ap.add_argument("--stages", action="store_true", help="time the frame's steps too, in the usual frames and in the slowest tenth")
    ap.add_argument("--lines", type=int, default=0, metavar="N", help="say where the frame thread's time goes: its N biggest functions and "
                    "lines, at the ends and in the fade, from looking at it about a thousand times a second")
    ap.add_argument("--gpu-rows", type=int, default=12, help="with --gpu: how many instances to list by the card's time (default 12)")
    ap.add_argument("--worst", type=int, default=4, help="how many of a move's worst frames to explain (default 4)")
    ap.add_argument("--json", help="write the results to this file")
    args = ap.parse_args(argv)
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        out = sweep(args)
    except ValueError as e:
        ap.error(str(e))
    show(out)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
