"""Time a live edit's frames (scoobiekw/MagicLumenSynth#719, #735, #892): a Group Swap, against
re-routing chains already in the patch through two Matrices, or a Swap and the ordinary edits in a
patch of your own.

    python tools/swap_bench.py                          # 1920x1080, 20 switches each
    python tools/swap_bench.py --size 3840 2160 --switches 40
    python tools/swap_bench.py --cold                   # also: the first Swap to each chain, after launch
    python tools/swap_bench.py --patch patches/performance_instrument.json --group fx_loop
    python tools/swap_bench.py --patch my.json --group side_a --controller      # and with a controller connected

Without --patch: the Swap patch is send -> [FX Group: a two-module chain] -> Video Out, with four
chains saved in a throwaway Group library; the Matrix patch has the four chains between a send
Matrix and a return Matrix. --cold first runs Host.precompile (as the app does at launch) unless
--no-precompile, then times the first Swap to each chain.

With --patch: the patch file is read, never written, and what in it would reach a camera, a sender,
a PTZ head, a display or a speaker is left out (quiet). --group saves that Group in the throwaway
library as it is and swaps it for itself, so every Swap is as heavy as the first and compiles
nothing. Then the ordinary edits, each a live edit of its own as the node graph sends them: a Color
added, wired to what feeds the patch's Output, moved (which compiles nothing) and removed. A patch
with an FFGL plugin needs its folder (--plugins): the stand-in for one that is missing has no
parameters, and with a Control on one of them every edit is refused.

Each edit is sent from another thread, as OSC and the page send one, so it lands in a later frame
(Host.run_frame); every frame is timed with ctx.finish(), so the GPU's work is in it. It prints, for
each: the call's time on the sending thread (it holds the Host's lock, so a frame due then waits for
it), steady frames (median, p95), and the frames after it, each on its own (median, max): where the
work falls, and whether any of them goes over a 60 fps frame (16.7 ms). "in all" is the call and
those frames together, less as many steady ones: what the edit costs. With --patch, also how often
the Host's steps ran and how long they took (inclusive: one holds others).

--controller serves the patch's layout, as the app does, to a TouchOSC client of the bench's own,
and paces the frames at 60 a second: the layout is made again on another thread, up to half a second
after an edit, from copies taken under the Host's lock. It adds the worst frame until the client has the layout.

Runs headless on a GL context of its own, from the repo root or anywhere: it imports this checkout's
lumensynth. Numbers vary with what else the GPU is doing (a test suite, a CI runner on the PC), and
with the Quality: the app's own default, Medium, unless --quality says otherwise."""
import argparse
import contextlib
import copy
import json
import logging
import os
import socket
import statistics
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import moderngl  # noqa: E402

from lumensynth import Host  # noqa: E402
from lumensynth import combine  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import graph_history  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth import groups  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth import touchosc_serve  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.edit_room import Memory  # noqa: E402
from lumensynth.gl_pool import texture_bytes  # noqa: E402
from lumensynth.graph import Graph  # noqa: E402
from lumensynth.layout_builder import Builder  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.quality import DEFAULT  # noqa: E402
from lumensynth.quality import LEVELS  # noqa: E402
from lumensynth.receives import Unavailable  # noqa: E402
from lumensynth.served_layout import ServedLayout  # noqa: E402

CHAINS = [["feedback", "twirl"], ["kaleidoscope", "rgb_shift"], ["edges", "blur"], ["color", "geometry"]]
AFTER = 3                   # frames timed after each switch
STEADY = 20                 # frames timed before each
FRAME_MS = 1000 / 60
LAYOUT_WAIT = 20.0          # seconds a controller may take to have an edit's layout
SAVED = "Bench"             # the --group's name in the throwaway library
ADDED = "bench_color"       # the module the ordinary edits add


# ---------------------------------------------------------------- the patches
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


def quiet(patch):
    """A copy of `patch` that moves, shows and plays nothing outside the bench: no PTZ head's
    address, no display or projector window, no Media's sound (what it sends and receives goes to
    stand-ins: open_host). Its Outputs stay on, so what they show runs."""
    patch = copy.deepcopy(patch)
    for inst in patch.get("instances", []):
        module, given = inst.get("module"), inst.setdefault("params", {})
        if module == "ptz":
            given["address"] = "none"       # ("" isn't an address it takes: it would find its camera by itself)
        elif module == "media":
            given["volume"] = 0
        elif module == "fullscreen_out":
            given["display"] = "none"
        for field in (mapping.FIELD, combine.FIELD):
            if isinstance(inst.get(field), dict):
                inst[field].pop("screen", None)
    return patch


# ---------------------------------------------------------------- the host
class NoSender:
    """An Output's sender that sends nowhere."""

    def send(self, texture):
        pass

    def release(self):
        pass


def no_receiver(system, name, options, receives):
    raise Unavailable("the bench receives nothing")


def open_host(size, ctx, folder, quality=DEFAULT, plugins=None):
    """A Host in the throwaway `folder` that opens no sender, receiver or window. plugins: a folder
    of FFGL plugins to find."""
    with open(os.path.join(folder, "quality.json"), "w", encoding="utf-8") as f:
        json.dump({"level": quality}, f)
    host = Host(size, ctx=ctx, module_dirs=[MODULES_DIR], folder=folder, senders=lambda system, name: NoSender(),
                receivers=no_receiver, sources=lambda system, receives: [],
                plugin_dirs=[plugins] if plugins else None)
    host.sends.screens.platform = "none"        # no Full Screen windows, and no thread looking for displays
    return host


class Controller:
    """The app's served layout (App._start_inputs) and a TouchOSC client that has it: what --controller
    keeps connected."""

    def __init__(self, host, folder, name):
        app = App(folder, host.size, advertise=False)
        app.host, app.patch_name = host, name
        self.began = self.done = 0          # the server's looks at whether the layout changed
        builder = Builder(host)
        self.layout = builder.layout = ServedLayout(app.served_touchosc_layout, app.served_touchosc_signature,
                                                    arrange=builder.arrange, generated=lambda sig: sig and sig[:-1])
        look = self.layout.refresh

        def refresh(force=False):
            self.began += 1
            n = self.began
            try:
                return look(force)
            finally:
                self.done = n
        self.layout.refresh = refresh
        self.server = touchosc_serve.TouchOscServer(self.layout)
        if not self.server.start(0, bind="127.0.0.1"):
            raise SystemExit(self.server.error)
        self.got = 0                        # the layouts and updates the client has had
        self.closed = threading.Event()
        self.thread = threading.Thread(target=self._ask, daemon=True)
        self.thread.start()

    def _ask(self):
        """TouchOSC's side: it asks, and reads what is new until there is nothing more."""
        conn = touchosc_serve.Connection(socket.create_connection(("127.0.0.1", self.server.port), timeout=LAYOUT_WAIT),
                                         b"DEALER", as_server=False)
        with contextlib.suppress(OSError):          # closed under it, as the bench ends
            conn.handshake()
            while not self.closed.wait(0.1):
                conn.send(touchosc_serve.APP, touchosc_serve.PROTOCOL)
                while (body := conn.read_message()[2][:1]) != touchosc_serve.NOTHING:
                    self.got += body in (touchosc_serve.WHOLE, touchosc_serve.UPDATE)
        conn.close()

    def seen(self):
        """Call it now for a function saying whether the client has the layout as the patch is now."""
        look, version, got = self.began + 1, self.layout.version, self.got
        return lambda: self.done >= look and (self.layout.version == version or self.got > got)

    def close(self):
        self.closed.set()
        self.server.stop()
        self.thread.join(timeout=5)


# ---------------------------------------------------------------- timing
STEPS = [("edits.apply", edits, "apply"), ("Host.patch", Host, "patch"), ("Host._patch_after", Host, "_patch_after"),
         ("Host._instances", Host, "_instances"),
         ("Host._check_controls", Host, "_check_controls"), ("groups.check", groups, "check"),
         ("groups.prune", groups, "prune"), ("Graph.warm_up", Graph, "warm_up"), ("Graph.take_over", Graph, "take_over"),
         ("Graph.release", Graph, "release"), ("History.record", graph_history.History, "record"),
         ("Host._stage_pending", Host, "_stage_pending"), ("Host._apply_pending_edits", Host, "_apply_pending_edits")]


class Steps:
    """How often each of STEPS ran and how long it took, on the frame thread and on the thread that
    sends an edit; other threads' (the controller's) don't count."""

    def __init__(self):
        self.main, self.sender = threading.get_ident(), None
        self.spent = {}                 # (name, "call" or "frames") -> [seconds, times]
        self._undo = []

    def __enter__(self):
        for name, owner, attr in STEPS:
            self._wrap(name, owner, attr)
        return self

    def _wrap(self, name, owner, attr):
        fn = vars(owner)[attr]

        def timed(*args, **kwargs):
            s = time.perf_counter()
            try:
                return fn(*args, **kwargs)
            finally:
                me = threading.get_ident()
                if me in (self.main, self.sender):
                    spent = self.spent.setdefault((name, "frames" if me == self.main else "call"), [0.0, 0])
                    spent[0] += time.perf_counter() - s
                    spent[1] += 1
        setattr(owner, attr, timed)
        self._undo.append((owner, attr, fn))

    def __exit__(self, *exc):
        for owner, attr, fn in self._undo:
            setattr(owner, attr, fn)

    def take(self):
        """What was spent since the last take."""
        spent, self.spent = self.spent, {}
        return spent


class Bench:
    def __init__(self, host, ctx, controller=None):
        self.host, self.ctx, self.controller = host, ctx, controller
        self.start = self.due = time.perf_counter()
        self.t = 0.0
        self.steps = None               # Steps, while they are counted

    def frame(self):
        """One frame, and its time in ms. With a controller, paced at 60 a second as the app's are
        (live.run_live), so the threads that make its layout run between frames as they do there; the
        wait for the Host's lock is in the time."""
        if self.controller is not None:
            while (left := self.due - time.perf_counter()) > 0:
                time.sleep(left)
            self.due = max(self.due + 1 / 60, time.perf_counter())
        self.t = self.t + 1 / 60 if self.controller is None else time.perf_counter() - self.start
        s = time.perf_counter()
        self.host.frame_due = True
        with self.host.lock:
            self.host.frame_due = False
            self.host.set_time(self.t)
            self.host.run_frame()
            self.ctx.finish()
        return (time.perf_counter() - s) * 1000

    def switch(self, fn):
        """fn() on another thread, then the frames after it: (call ms, [frame ms] * AFTER, the worst
        of the frames until the controller has the layout: None without one, or when it never did)."""
        took, failed = [], []

        def go():
            if self.steps is not None:
                self.steps.sender = threading.get_ident()
            s = time.perf_counter()
            try:
                fn()
            except Exception as e:
                failed.append(e)
            took.append((time.perf_counter() - s) * 1000)
        t = threading.Thread(target=go)
        t.start()
        t.join()
        if failed:
            raise failed[0]
        frames = [self.frame() for _ in range(AFTER)]
        if self.controller is None:
            return took[0], frames, None
        has, until = self.controller.seen(), time.perf_counter() + LAYOUT_WAIT
        later = [self.frame()]
        while not has() and time.perf_counter() < until:
            later.append(self.frame())
        return took[0], frames, max(later) if has() else None


class Timed:
    """What one kind of edit took, each time it was made."""

    def __init__(self):
        self.calls, self.steady, self.after, self.layout, self.steps = [], [], [], [], {}

    def add(self, call, frames, layout, spent):
        self.calls.append(call)
        self.after.append(frames)
        self.layout.append(layout)
        for key, (seconds, times) in spent.items():
            was = self.steps.setdefault(key, [0.0, 0])
            was[0] += seconds
            was[1] += times

    def in_all(self):
        """Each edit's call and frames after, less as many steady frames."""
        usual = statistics.median(self.steady) * AFTER
        return [call + sum(frames) - usual for call, frames in zip(self.calls, self.after)]


def report(label, r, controller=False):
    def ms(xs):
        return f"median {statistics.median(xs):7.2f}, max {max(xs):7.2f}"
    print(f"{label}")
    print(f"  call            {ms(r.calls)} ms")
    if r.steady:
        print(f"  steady frames   median {statistics.median(r.steady):7.2f}, p95 {sorted(r.steady)[int(len(r.steady) * .95)]:7.2f} ms")
    for k in range(AFTER):
        print(f"  frame {k + 1} after   {ms([f[k] for f in r.after])} ms")
    if r.steady:
        print(f"  in all          {ms(r.in_all())} ms")
    if controller:
        had = [x for x in r.layout if x is not None]
        if had:
            print(f"  worst until the controller has it   {ms(had)} ms")
        if len(had) < len(r.layout):
            print(f"  the controller never got {len(r.layout) - len(had)} of {len(r.layout)} layouts")
    over = sum(max(f) > FRAME_MS for f in r.after)
    print(f"  switches with a frame over {FRAME_MS:.1f} ms: {over} of {len(r.after)}")
    if r.steps:
        print("  each edit's steps, ms (times)      in the call        in the frames")
        for name, _, _ in STEPS:
            found = [r.steps.get((name, where)) for where in ("call", "frames")]
            if any(found):
                n = len(r.calls)
                cells = [f"{s[0] * 1000 / n:8.2f} ({s[1] / n:.0f})" if s else "" for s in found]
                print(f"    {name:<28}{cells[0]:>17}  {cells[1]:>17}")


def run(bench, kinds, switches, warm=0, watch=None):
    """Time each of `kinds`, [(its title, fn(k))], in turn, `switches` times over, after `warm` rounds
    that aren't counted; then print each one's report. watch(host, title): after each edit (tests)."""
    for _ in range(60):
        bench.frame()
    found = {title: Timed() for title, _ in kinds}
    for k in range(-warm, switches):
        for title, fn in kinds:
            steady = [bench.frame() for _ in range(STEADY)] if k >= 0 else []
            if bench.steps is not None:
                bench.steps.take()
            call, frames, layout = bench.switch(lambda k=k, fn=fn: fn(k))
            if k >= 0:
                found[title].steady += steady
                found[title].add(call, frames, layout, bench.steps.take() if bench.steps is not None else {})
                if watch is not None:
                    watch(bench.host, title)
    for title, r in found.items():
        report(title, r, bench.controller is not None)
    errors = bench.host.status()["errors"]
    if errors:
        print("errors:", errors)


# ---------------------------------------------------------------- the edits of a patch
def _source(host):
    """The [instance, output] that feeds the patch's first Output that is wired."""
    g = host.graph
    found = next((wired for i in g.instances.values() if i.send is not None for wired in i.wires.values()), None)
    if found is None:
        raise SystemExit("the patch has no Output with a wire into it, which the ordinary edits need")
    return list(found)


# The ordinary edits: (title, fn(source) -> the live edits), a cycle that leaves the patch as it was
EDITS = [("Add a module", lambda source: [{"op": "add_instance", "instance": {"module": "color", "id": ADDED}}]),
         ("Wire it", lambda source: [{"op": "add_wire", "from": source, "to": [ADDED, "picture"]}]),
         ("Move its box", lambda source: [{"op": "place", "id": ADDED, "position": [40.0, 40.0]}]),
         ("Remove it", lambda source: [{"op": "remove_instance", "id": ADDED}])]


def gigabytes(n):
    return f"{n / (1 << 30):.2f} GB"


def bench_patch(args, ctx, watch=None):
    with open(args.patch, encoding="utf-8") as f:
        patch = quiet(json.load(f))
    known = [g["id"] for g in groups.of(patch)]
    if args.group is not None and groups.find(patch, args.group) is None:
        raise SystemExit(f"no Group {args.group!r} in {args.patch}; it has {', '.join(known) or 'none'}")
    patch["canvas"] = list(args.size)
    ctx = ctx or moderngl.create_standalone_context(require=330)
    name = os.path.splitext(os.path.basename(args.patch))[0]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder, \
            open_host(args.size, ctx, folder, args.quality, args.plugins) as host:
        host.load_patch(patch)
        gid = groups.find(patch, args.group)["id"] if args.group is not None else None
        if gid is not None:
            host.group_library.save(SAVED, group_library.from_patch(host.patch(), gid, SAVED))
        if not args.no_precompile:
            host.precompile()
        controller = Controller(host, folder, name) if args.controller else None
        try:
            bench = Bench(host, ctx, controller)
            for _ in range(10):
                bench.frame()
            pictures = sum(texture_bytes(*shape) for shape in host.graph.shapes())
            print(f"{ctx.info['GL_RENDERER']}, {args.size[0]}x{args.size[1]}, Quality {args.quality}, {name}: "
                  f"{len(host.graph.instances)} instances, {len(host.graph.ran)} running, {gigabytes(pictures)} of pictures"
                  f"{', a controller connected' if controller else ''}")
            with Steps() as bench.steps:
                if gid is not None:
                    run(bench, [(f"Swap of {gid}", lambda k: host.swap_group(gid, SAVED))], args.switches, warm=2, watch=watch)
                source = _source(host)
                run(bench, [(title, lambda k, made=made: host.apply_edits(made(source))) for title, made in EDITS],
                    args.switches, warm=1, watch=watch)
            memory = Memory(ctx)
            memory.look()
            if memory.free is not None:
                print(f"spare pictures kept for the next edit: {gigabytes(host.pool.spare_bytes)}; "
                      f"free on the graphics card: {gigabytes(memory.free)}")
        finally:
            if controller is not None:
                controller.close()


# ---------------------------------------------------------------- the bench's own patches
def library(host):
    for n, mods in enumerate(CHAINS):
        doc = group_library.from_patch(swap_patch(mods, f"L{n}", "g", f"Chain {n}"), "g", f"Chain {n}")
        host.group_library.save(f"Chain {n}", doc, replace=True)


def bench_chains(args, ctx):
    size = args.size
    ctx = ctx or moderngl.create_standalone_context(require=330)
    print(f"{ctx.info['GL_RENDERER']}, {size[0]}x{size[1]}, Quality {args.quality}")
    with tempfile.TemporaryDirectory() as folder:
        if args.cold:
            with open_host(size, ctx, folder, args.quality) as h:
                library(h)
                h.load_patch(swap_patch(CHAINS[0]))
                if not args.no_precompile:
                    s = time.perf_counter()
                    h.precompile()
                    print(f"Host.precompile: {(time.perf_counter() - s) * 1000:.0f} ms")
                bench = Bench(h, ctx)
                for _ in range(30):
                    bench.frame()
                first = Timed()
                for n in range(1, len(CHAINS)):
                    first.add(*bench.switch(lambda n=n: h.swap_group("fx", f"Chain {n}")), {})
                    for _ in range(10):
                        bench.frame()
                report("First Swap to each chain", first)
        with open_host(size, ctx, folder, args.quality) as h:
            library(h)
            h.load_patch(swap_patch(CHAINS[0]))
            # warm: every chain compiled and its textures made once
            run(Bench(h, ctx), [("Warm Swap", lambda k: h.swap_group("fx", f"Chain {(k + 1) % len(CHAINS)}"))],
                args.switches, warm=2 * len(CHAINS))
        if not args.no_matrix:
            with open_host(size, ctx, folder, args.quality) as h:
                h.load_patch(matrix_patch())
                run(Bench(h, ctx), [("Two Matrices", lambda k: h.apply_control_message(
                    "/lumensynth/mx_return/output1", [(k + 1) % len(CHAINS) + 1]))], args.switches)


def main(argv=None, ctx=None, watch=None):
    """ctx: a GL context to use in place of one of its own; watch: run's (tests)."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--size", type=int, nargs=2, default=(1920, 1080), metavar=("W", "H"))
    ap.add_argument("--switches", type=int, default=20)
    ap.add_argument("--quality", choices=list(LEVELS), default=DEFAULT)
    ap.add_argument("--no-precompile", action="store_true", help="don't run Host.precompile first, as the app does at launch")
    ap.add_argument("--patch", metavar="FILE", help="time the edits of this patch, which is only read")
    ap.add_argument("--group", metavar="ID", help="with --patch: also time a Swap of this Group")
    ap.add_argument("--plugins", metavar="DIR", help="with --patch: a folder with the FFGL plugins it uses, which are loaded")
    ap.add_argument("--controller", action="store_true", help="with --patch: with a controller connected, served the patch's layout")
    ap.add_argument("--cold", action="store_true", help="also time the first Swap to each chain after launch")
    ap.add_argument("--no-matrix", action="store_true", help="leave out the two-Matrix comparison")
    args = ap.parse_args(argv)
    args.size = tuple(args.size)
    if args.patch is None and (args.group is not None or args.controller or args.plugins is not None):
        ap.error("--group, --plugins and --controller go with --patch")
    if args.patch is not None:
        bench_patch(args, ctx, watch)
    else:
        bench_chains(args, ctx)


if __name__ == "__main__":
    logging.getLogger("lumensynth").setLevel(logging.ERROR)     # a controller's layout warns of each control without room
    main()
