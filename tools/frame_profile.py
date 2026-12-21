"""Where a frame's time goes: profile MagicLumenSynth's frames in a copy of its own (docs/research/render-performance.md).

It never touches the performer's settings or their running copy: it runs in a throwaway settings
folder, on free ports, and its Outputs send under names of their own ("profile <id>"), with no
Full Screen or projector window.

    python tools/frame_profile.py                                     # the starter rig, 1080p60, every pass
    python tools/frame_profile.py --patch patches/kaleidoscope.json --size 3840x2160
    python tools/frame_profile.py --viewers 640x360 --passes paced,stages
    python tools/frame_profile.py --viewers 640x360 --viewers-early   # the same, collected before the frame's draws
    python tools/frame_profile.py --viewers 640x360 --viewers-uncapped   # every Viewer every frame: the worst case
    python tools/frame_profile.py --ndi --size 3840x2160              # with an NDI Out
    python tools/frame_profile.py --omt --size 1920x1080              # with an OMT Out, and an OMT In receiving it
    python tools/frame_profile.py --patch patches/mapping_two_projector_blend.json --projector-windows
    python tools/frame_profile.py --app --seconds 20                  # the whole app: open the URL it prints
    python tools/frame_profile.py --scan --size 1920x1080             # GPU and CPU time of every bundled patch
    python tools/frame_profile.py --json out.json

Each pass runs the same frames again with one kind of measurement, so no measurement's cost lands
in another's numbers:
  paced     run_live as the app runs it: the work per frame (set_time, run_frame, each_frame), the
            frame thread's CPU time in it (QueryThreadCycleTime: Windows), late frames
  stages    the same with the frame's stages timed (inclusive, time.perf_counter around each)
  gl        the same with every moderngl call timed and counted: the time in the GL driver
  gpu       a GL_TIME_ELAPSED query around each frame's passes: the GPU's time for the frame
  gpu-inst  one query per instance: the GPU's time for each module's passes
            (both read the query at the end of its frame, which waits for the GPU: their work
            times are the frame with that wait in it, as the finish pass's are)
  finish    the work per frame with glFinish after it: CPU and GPU together, nothing left queued
  cprofile  cProfile over the frames, its own time summed by where it was spent

Time only while nothing else loads the computer: on the maintainer's PC, check the CI runner is
idle first (CLAUDE.md)."""
import argparse
import contextlib
import copy
import cProfile
import ctypes
import json
import os
import platform
import pstats
import shutil
import socket
import statistics
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import moderngl  # noqa: E402

from lumensynth import graph as graph_module  # noqa: E402
from lumensynth import on_air  # noqa: E402
from lumensynth import params as params_module  # noqa: E402
from lumensynth import services as services_module  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from lumensynth.key_host import KeyService  # noqa: E402
from lumensynth.live import FPS  # noqa: E402
from lumensynth.live import run_live  # noqa: E402
from lumensynth.preview import Previews  # noqa: E402
from lumensynth.projectors import Projectors  # noqa: E402
from lumensynth.projectors import _GlWindow  # noqa: E402
from lumensynth.readback import Readback  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402
from lumensynth.rig import starter  # noqa: E402
from lumensynth.sends import PackedSender  # noqa: E402
from lumensynth.sends import Sends  # noqa: E402
from lumensynth.sends import SpoutSender  # noqa: E402
from lumensynth.settings import DEFAULT_FRAME_RATE  # noqa: E402
from lumensynth.viewer_feed import GpuReadback  # noqa: E402
from lumensynth.viewer_feed import ViewerFeed  # noqa: E402
from lumensynth.viewers import is_viewer  # noqa: E402

PASSES = ("paced", "stages", "gl", "gpu", "gpu-inst", "finish", "cprofile")
WARM_UP = 1.0           # seconds of frames run and dropped before each pass measures


# ---------------------------------------------------------------- the frame thread's CPU time
class ThreadCpu:
    """The calling thread's CPU time in seconds, from Windows' cycle counter (time.thread_time
    there moves in 15.6 ms steps); elsewhere time.thread_time."""

    def __init__(self):
        self.per_second = None
        if sys.platform == "win32":
            k = ctypes.windll.kernel32
            k.GetCurrentThread.restype = ctypes.c_void_p
            k.QueryThreadCycleTime.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint64)]
            self._k, self._cycles = k, ctypes.c_uint64()
            t = self._tick()                            # spin: this thread's cycles per second of its own
            a = self._read()                            # CPU time, from one step of its coarse clock to
            end = t                                     # another, so time it was kept off the CPU isn't counted
            while end - t < 0.25:
                end = self._tick()
            self.per_second = (self._read() - a) / (end - t)

    @staticmethod
    def _tick():
        """Spin until time.thread_time steps; the new value."""
        t = time.thread_time()
        while True:
            now = time.thread_time()
            if now != t:
                return now

    def _read(self):
        self._k.QueryThreadCycleTime(self._k.GetCurrentThread(), ctypes.byref(self._cycles))
        return self._cycles.value

    def now(self):
        return self._read() / self.per_second if self.per_second else time.thread_time()


# ---------------------------------------------------------------- timing by wrapping
class Timers:
    """Inclusive time and calls per name, per frame: wrap() puts a timer around a function."""

    def __init__(self):
        self.seconds, self.calls, self.frames = {}, {}, []
        self.thread = None                      # set: only this thread's calls count (the app has other threads)
        self._undo = []

    def wrap(self, owner, attr, name=None):
        fn = owner.__dict__[attr] if isinstance(owner, type) else getattr(owner, attr)
        name = name or attr
        static = isinstance(fn, staticmethod)
        inner = fn.__func__ if static else fn
        seconds, calls, clock = self.seconds, self.calls, time.perf_counter

        def timed(*args, **kwargs):
            t = clock()
            try:
                return inner(*args, **kwargs)
            finally:
                if self.thread in (None, threading.get_ident()):
                    seconds[name] = seconds.get(name, 0.0) + clock() - t
                    calls[name] = calls.get(name, 0) + 1
        setattr(owner, attr, staticmethod(timed) if static else timed)
        self._undo.append((owner, attr, fn))

    def wrap_setter(self, cls, attr, name):
        prop = cls.__dict__[attr]
        seconds, calls, clock, fset = self.seconds, self.calls, time.perf_counter, prop.fset

        def timed(obj, value):
            t = clock()
            try:
                fset(obj, value)
            finally:
                if self.thread in (None, threading.get_ident()):
                    seconds[name] = seconds.get(name, 0.0) + clock() - t
                    calls[name] = calls.get(name, 0) + 1
        setattr(cls, attr, property(prop.fget, timed))
        self._undo.append((cls, attr, prop))

    def end_frame(self):
        self.frames.append((dict(self.seconds), dict(self.calls)))
        self.seconds.clear()
        self.calls.clear()

    def undo(self):
        for owner, attr, fn in reversed(self._undo):
            setattr(owner, attr, fn)
        self._undo = []

    def table(self):
        """{name: {"ms": mean per frame, "calls": mean per frame}}, biggest first."""
        n = max(1, len(self.frames))
        names = {k for s, _ in self.frames for k in s}
        out = {k: {"ms": round(1000 * sum(s.get(k, 0.0) for s, _ in self.frames) / n, 4),
                   "calls": round(sum(c.get(k, 0) for _, c in self.frames) / n, 1)} for k in names}
        return dict(sorted(out.items(), key=lambda kv: -kv[1]["ms"]))


def wrap_stages(t, app=None):
    t.wrap(Host, "set_time")
    t.wrap(Host, "run_frame")
    t.wrap(Host, "_land_triggers")
    t.wrap(graph_module.Graph, "advance", "graph.advance (glides, rates, modulators)")
    t.wrap(graph_module.Graph, "run", "graph.run")
    t.wrap(graph_module.Graph, "_run_these", "graph._run_these (every pass)")
    t.wrap(graph_module.Graph, "_pass", "graph._pass (per instance)")
    t.wrap(graph_module.Graph, "_set", "graph._set (uniforms)")
    t.wrap(graph_module.Graph, "values", "graph.values")
    t.wrap(graph_module.Graph, "through", "graph.through")
    t.wrap(graph_module.Graph, "_keep_history")
    t.wrap(graph_module.Graph, "_write_history")
    t.wrap(params_module.Values, "now", "Values.now")
    for fn in ("seen", "live", "previewed"):
        t.wrap(on_air, fn, "on_air." + fn)
    for cls in {c for c in vars(services_module).values() if isinstance(c, type)
                and issubclass(c, services_module.Service)}:
        for method in ("after", "uniforms", "idle"):
            if method in cls.__dict__:
                t.wrap(cls, method, f"service.{method}")
    t.wrap(KeyService, "after", "service.after")
    t.wrap(KeyService, "uniforms", "service.uniforms")
    t.wrap(Readback, "take", "Readback.take (Tracker, Key: the small frame read last frame)")
    t.wrap(Readback, "read", "Readback.read (Tracker, Key: draw small, start the copy)")
    t.wrap(Sends, "end_frame", "sends.end_frame")
    t.wrap(Projectors, "end_frame", "projectors.end_frame (draw and swap the projector windows)")
    t.wrap(_GlWindow, "swap", "projector window swap")
    t.wrap(SpoutSender, "send", "SpoutSender.send")
    t.wrap(PackedSender, "send", "PackedSender.send (NDI Out, OMT Out: pack, read back, pass on)")
    t.wrap(CpuReceiver, "texture", "CpuReceiver.texture (OMT In, NDI In, cameras: take and upload the newest frame)")
    if app is not None:
        t.wrap(App, "_run_jobs", "app._run_jobs")
        t.wrap(App, "_viewers", "app._viewers (watch + Viewer feed)")
        t.wrap(App, "_preview_sizes", "app._preview_sizes (thumbnails)")
        t.wrap(ViewerFeed, "collect", "viewer_feed.collect (before the frame's draws)")
        t.wrap(ViewerFeed, "request", "viewer_feed.request")
        t.wrap(GpuReadback, "ready", "GpuReadback.ready (map the pixel buffers)")
        t.wrap(GpuReadback, "request", "GpuReadback.request (downscale, start the copy)")
        t.wrap(Previews, "collect", "Previews.collect (thumbnails)")
        t.wrap(Previews, "request", "Previews.request (thumbnails: downscale, start the copy)")
        for part, cls_name in (("feedback", "OscFeedback"), ("oscquery", "OscQueryServer")):
            obj = getattr(app, part, None)
            if obj is not None:
                t.wrap(type(obj), "tick", f"{cls_name}.tick")


def wrap_gl(t):
    m = moderngl
    for cls, attrs in ((m.VertexArray, ("render",)), (m.Framebuffer, ("use", "clear", "read_into", "read")),
                       (m.Texture, ("use", "read_into", "read", "write")), (m.TextureArray, ("use",)),
                       (m.Buffer, ("read", "write", "release")), (m.Sampler, ("use",)),
                       (m.Context, ("copy_framebuffer", "buffer", "texture", "framebuffer", "program", "finish")),
                       (m.Program, ("__getitem__",))):
        for attr in attrs:
            if attr in cls.__dict__:
                t.wrap(cls, attr, f"gl {cls.__name__}.{attr}")
    t.wrap_setter(m.Uniform, "value", "gl Uniform.value =")
    t.wrap(SpoutSender, "send", "gl SpoutSender.send")


# ---------------------------------------------------------------- patches
DEVICES = {"camera_in", "audio_in", "ndi_in", "omt_in", "media"}      # modules --scan leaves alone: they open devices or files

NO_SCREEN = {"name": "profile (no such screen)", "x": -32000, "y": -32000, "width": 1231, "height": 777, "window": True}


def load(path, size, projector_windows=False):
    """The patch at `path` ("starter": the starter rig) made safe to run beside the performer's
    copy: senders renamed, no Full Screen display, and (unless it is a mapping patch, whose
    canvas is its projectors') the canvas `size`. projector_windows: each Mapping asks for its
    projector window on a screen that isn't there, so it opens as an ordinary window."""
    if path == "starter":
        patch = starter()
    else:
        with open(path, encoding="utf-8") as f:
            patch = json.load(f)
    patch = copy.deepcopy(patch)
    mapped = any(i.get("module") in ("mapping", "combine") for i in patch.get("instances", []))
    if size and not mapped:
        patch["canvas"] = list(size)
    for inst in patch.get("instances", []):
        module, p = inst.get("module"), inst.setdefault("params", {})
        if module in ("video_out", "ndi_out", "omt_out", "mapping", "combine"):
            p["sender"] = f"profile {inst['id']}"
        if module == "fullscreen_out":          # off: its sender's name comes from its id, and can't be changed
            p["display"], p["on"] = "none", False
        if module in ("mapping", "combine") and isinstance(inst.get(module), dict):
            inst[module].pop("screen", None)    # never the performer's projector
            if projector_windows:
                inst[module]["screen"] = dict(NO_SCREEN)
    return patch


def add_ndi_out(patch):
    """The patch with an NDI Out beside its first Video Out, on the same wire."""
    out = next((i for i in patch["instances"] if i.get("module") == "video_out"), None)
    wire = next((w for w in patch.get("wires", []) if out and w["to"][0] == out["id"]), None)
    if wire is None:
        raise ValueError("--ndi needs a patch with a wired Video Out")
    patch["instances"].append({"id": "profile_ndi", "module": "ndi_out", "name": "NDI Out",
                               "params": {"sender": "profile ndi"}})
    patch["wires"].append({"from": list(wire["from"]), "to": ["profile_ndi", "picture"]})
    return patch


def add_omt(patch):
    """The patch with an OMT Out beside its first Video Out, on the same wire, and an OMT In
    receiving it into a Video Out of its own (so it runs on air): OMT both ways, on this computer."""
    out = next((i for i in patch["instances"] if i.get("module") == "video_out"), None)
    wire = next((w for w in patch.get("wires", []) if out and w["to"][0] == out["id"]), None)
    if wire is None:
        raise ValueError("--omt needs a patch with a wired Video Out")
    patch["instances"] += [
        {"id": "profile_omt", "module": "omt_out", "name": "OMT Out", "params": {"sender": "profile omt"}},
        {"id": "profile_omt_in", "module": "omt_in", "name": "OMT In",
         "params": {"source": "(profile omt)", "fit": "stretch"}},
        {"id": "profile_omt_in_out", "module": "video_out", "name": "OMT In's Video Out",
         "params": {"sender": "profile omt in"}}]
    patch["wires"] += [{"from": list(wire["from"]), "to": ["profile_omt", "picture"]},
                       {"from": ["profile_omt_in", "picture"], "to": ["profile_omt_in_out", "picture"]}]
    return patch


# ---------------------------------------------------------------- one pass
def summary(values, scale=1000.0):
    if not values:
        return None
    v = sorted(x * scale for x in values)
    pick = lambda q: v[min(len(v) - 1, int(q * len(v)))]     # noqa: E731
    return {"mean": round(statistics.fmean(v), 3), "median": round(pick(0.5), 3), "p95": round(pick(0.95), 3),
            "p99": round(pick(0.99), 3), "max": round(v[-1], 3), "frames": len(v)}


class Meter:
    """run_live's meter: every frame's start and work, and the frame thread's CPU time in it."""

    def __init__(self, cpu):
        self.cpu, self.frames, self._cpu_at = cpu, [], None

    def begin(self):
        self._cpu_at = self.cpu.now()

    def add(self, start, end):
        self.frames.append((start, end - start, self.cpu.now() - self._cpu_at if self._cpu_at is not None else 0.0))

    def retarget(self, target):
        pass

    def status(self):
        return {"target": None, "actual": None, "render_ms": None, "headroom": 0.9, "level": "ok"}

    def render_ms(self):
        return None


class _EveryViewerShown(ViewerFeed):
    """The app's Viewer feed with every Viewer shown at `box` and no page: it decides which
    readbacks are due each frame exactly as the app does (ViewerFeed.request)."""

    def __init__(self, fps, box, ids, cap=None, now=time.monotonic):
        super().__init__(fps, now=now, cap=cap)
        self._shown = {vid: box for vid in ids}

    def shown(self):
        return dict(self._shown)


class _CountingReader:
    """A GpuReadback that counts the Viewer readbacks asked of it (reads)."""

    def __init__(self, inner):
        self.inner, self.reads = inner, 0

    def request(self, graph, sizes, n):
        self.reads += len(sizes)
        self.inner.request(graph, sizes, n)

    def ready(self, n):
        return self.inner.ready(n)

    def release(self):
        self.inner.release()


class Viewers:
    """What the frame thread does for the page's Viewer panes, without a page: every Viewer
    watched, and each read back at `box` (downscale, copy into a pixel buffer, map it a frame
    later: viewer_feed.GpuReadback), the bytes dropped. Each is read at the rate the app reads
    it: its own refresh cap, the Output rate `fps` and File > Settings' Viewers fps `cap`,
    the lowest winning (ViewerFeed.rate). `uncapped`: every Viewer every frame instead, for
    worst-case figures. `reads` counts the readbacks asked for since the last clear()."""

    def __init__(self, host, box, early=False, fps=FPS, cap=None, uncapped=False,
                 reader=None, now=time.monotonic):
        self.host, self.box, self.early, self.uncapped = host, box, early, uncapped
        self.reader = _CountingReader(reader if reader is not None else GpuReadback(host.ctx))
        self.ids = [i.id for i in host.graph.instances.values() if is_viewer(i)]
        self.feed = None if uncapped else _EveryViewerShown(fps, box, self.ids, cap=cap, now=now)
        host.watch(self.ids)
        self.seconds, self.bytes, self._collected, self.last = [], 0, 0.0, 0

    @property
    def reads(self):
        return self.reader.reads

    def clear(self):
        """Start counting again: the readback times and the reads."""
        self.seconds.clear()
        self.reader.reads = 0

    def collect(self, n):
        """Map the pixel buffers asked for on earlier frames (the wait, if the GPU isn't done)."""
        t = time.perf_counter()
        for _, _, data, _ in self.reader.ready(n):
            self.bytes += len(data)
        self._collected = time.perf_counter() - t

    def drain(self):
        """Collect what the run's last frames asked for: the next run counts its frames from 1 again."""
        self.reader.ready(float("inf"))
        self.last = 0

    def frame(self, n):
        """After frame n, as the app's each_frame does it: collect, then ask for the next ones.
        `early` (an experiment): the collect was done before the frame's passes were drawn."""
        self.last = n
        if not self.early:
            self.collect(n)
        t = time.perf_counter() - self._collected
        if self.feed is not None:
            self.feed.request(self.reader, self.host.graph, self.host.viewers(), n)
        else:
            sizes = {vid: (info["shows"][0], self.box, info["shows"][1])
                     for vid, info in self.host.viewers().items() if info["shows"]}
            if sizes:
                self.reader.request(self.host.graph, sizes, n)
        self.seconds.append(time.perf_counter() - t)

    def release(self):
        self.reader.release()


def viewers_mode(args):
    """How --viewers read the Viewers, for the output; None without --viewers."""
    if not args.viewers:
        return None
    if args.viewers_uncapped:
        return "uncapped: every Viewer every frame (--viewers-uncapped)"
    return f"capped: each at its refresh cap, the {args.fps:g} fps Output rate and the Viewers fps {args.viewers_fps:g}, the lowest"


def run_pass(name, host, args, cpu, viewers):
    """One pass over `args.seconds` of frames at `args.fps`; its results as a dict."""
    out = {}
    timers = Timers()
    queries, per_inst, gpu_frames = {}, {}, []
    frame_query = host.ctx.query(time=True) if name == "gpu" else None
    undo = []
    profile = cProfile.Profile() if name == "cprofile" else None
    meter = Meter(cpu)

    if name == "stages":
        wrap_stages(timers)
    elif name == "gl":
        wrap_gl(timers)
    if name == "gpu":
        inner = graph_module.Graph.run

        def run(self, *a, **k):
            with frame_query:
                return inner(self, *a, **k)
        graph_module.Graph.run = run
        undo.append((graph_module.Graph, "run", inner))
    if name == "gpu-inst":
        inner_run = graph_module.Graph._run

        def _run(self, inst, time_):
            q = queries.get(inst.id)
            if q is None:
                q = queries[inst.id] = self.ctx.query(time=True)
            with q:
                inner_run(self, inst, time_)
            per_inst.setdefault(inst.id, [0, 0, inst.manifest.id])
            per_inst[inst.id][1] += 1
        graph_module.Graph._run = _run
        undo.append((graph_module.Graph, "_run", inner_run))

    inner_set_time = Host.set_time

    def set_time(self, seconds):
        meter.begin()
        if viewers is not None and viewers.early:
            viewers.collect(viewers.last + 1)       # before this frame's passes are drawn
        return inner_set_time(self, seconds)
    Host.set_time = set_time
    undo.append((Host, "set_time", inner_set_time))

    def each_frame(n):
        if viewers is not None:
            viewers.frame(n)
        if name == "finish":
            host.ctx.finish()
        if name == "gpu":
            gpu_frames.append(frame_query.elapsed / 1e9)
        if name == "gpu-inst":
            for iid, q in queries.items():
                if per_inst[iid][1]:
                    per_inst[iid][0] += q.elapsed
                    per_inst[iid][1] = 0
            per_inst["frames"] = per_inst.get("frames", 0) + 1
        timers.end_frame()

    try:
        run_live(host, WARM_UP, fps=args.fps, each_frame=each_frame, meter=Meter(cpu))    # dropped
        if viewers is not None:
            viewers.drain()
        timers.frames.clear()
        gpu_frames.clear()
        for v in per_inst.values():
            if isinstance(v, list):
                v[0] = 0
        per_inst.pop("frames", None)
        if viewers is not None:
            viewers.clear()
        if profile is not None:
            profile.enable()
        holds = sum(getattr(host.graph, "holds", {}).values())
        frames, late = run_live(host, args.seconds, fps=args.fps, each_frame=each_frame, meter=meter)
        out["held_per_frame"] = round((sum(getattr(host.graph, "holds", {}).values()) - holds) / max(1, frames), 2)
        if viewers is not None:
            viewers.drain()
        if profile is not None:
            profile.disable()
    finally:
        for owner, attr, fn in reversed(undo):
            setattr(owner, attr, fn)
        timers.undo()
    work = [w for _, w, _ in meter.frames]
    out["frames"], out["late"] = frames, late
    out["work_ms"] = summary(work)
    out["cpu_ms"] = summary([c for _, _, c in meter.frames])
    starts = [s for s, _, _ in meter.frames]
    out["interval_ms"] = summary([b - a for a, b in zip(starts, starts[1:])])
    if viewers is not None:
        out["viewers_ms"] = summary(viewers.seconds)
        out["viewer_reads_per_s"] = round(viewers.reads / args.seconds, 1)
    if name in ("stages", "gl"):
        out["timers"] = timers.table()
        if name == "gl":
            out["gl_ms"] = round(sum(v["ms"] for v in out["timers"].values()), 4)
            out["gl_calls"] = round(sum(v["calls"] for v in out["timers"].values()), 1)
    if name == "gpu":
        out["gpu_ms"] = summary(gpu_frames)
    if name == "gpu-inst":
        n = max(1, per_inst.pop("frames", 1))
        rows = {iid: {"module": v[2], "ms": round(v[0] / 1e6 / n, 4)} for iid, v in per_inst.items()}
        out["gpu_by_instance_ms"] = dict(sorted(rows.items(), key=lambda kv: -kv[1]["ms"]))
    if profile is not None:
        out["cprofile"] = by_place(profile, len(meter.frames))
    return out


def place(filename, function):
    f = filename.replace("\\", "/")
    if f.endswith("/lumensynth/sends.py") and function == "send":
        return "Spout or NDI send (the library's call is counted in its caller)"
    if "perf_counter" in function:
        return "time.perf_counter (run_live's wait for the frame's start, mostly)"
    if "/lumensynth/" in f:
        return "lumensynth/" + f.rsplit("/", 1)[1]
    if "/moderngl/" in f or "mgl." in function:
        return "moderngl (GL calls)"
    if "SpoutGL" in f or "SpoutGL" in function or "spoutgl" in function:
        return "SpoutGL"
    if "/numpy/" in f or "numpy" in function:
        return "numpy"
    if "frame_profile" in f:
        return "(the profiler)"
    if "time.sleep" in function:
        return "(sleep between frames)"
    return "python built-ins and stdlib"


def by_place(profile, frames):
    """cProfile's own time (tottime) per frame, ms, by where it was spent, and the top functions."""
    stats = pstats.Stats(profile).stats
    places, top = {}, []
    for (filename, line, function), (_, calls, tottime, _, _) in stats.items():
        where = place(filename, function)
        places[where] = places.get(where, 0.0) + tottime
        top.append((tottime, calls, f"{os.path.basename(filename)}:{line} {function}"))
    frames = max(1, frames)
    return {"ms_by_place": {k: round(1000 * v / frames, 4) for k, v in sorted(places.items(), key=lambda kv: -kv[1])},
            "top": [{"ms": round(1000 * t / frames, 4), "calls": round(c / frames, 1), "function": f}
                    for t, c, f in sorted(top, reverse=True)[:30] if "sleep" not in f]}


# ---------------------------------------------------------------- the host alone
def machine(host):
    return {"renderer": host.renderer, "gl": host.ctx.info.get("GL_VERSION"), "python": sys.version.split()[0],
            "moderngl": moderngl.__version__, "cpu": platform.processor(), "os": platform.platform(),
            "quality": host.quality}


def profile_host(args, patch_path, passes, quiet=False):
    with tempfile.TemporaryDirectory(prefix="lumensynth-profile-") as folder:
        os.environ["LUMENSYNTH_CONFIG_DIR"] = folder
        if args.quality:
            with open(os.path.join(folder, "quality.json"), "w", encoding="utf-8") as f:
                json.dump({"level": args.quality}, f)
        with Host(args.size, folder=folder) as host:
            if args.quality:
                host.quality = args.quality
            patch = load(patch_path, args.size, args.projector_windows)
            host.sends.projectors.enabled = args.projector_windows
            if args.ndi:
                patch = add_ndi_out(patch)
            if args.omt:
                patch = add_omt(patch)
            host.load_patch(patch)
            cpu = ThreadCpu()
            viewers = (Viewers(host, args.viewers, args.viewers_early, fps=args.fps, cap=args.viewers_fps,
                               uncapped=args.viewers_uncapped) if args.viewers else None)
            result = {"patch": os.path.basename(patch_path), "canvas": list(host.graph.size), "fps": args.fps,
                      "seconds": args.seconds, "viewers": list(args.viewers) if args.viewers else None,
                      "viewers_mode": viewers_mode(args),
                      "instances": len(host.graph.instances), "machine": machine(host), "passes": {}}
            try:
                for name in passes:
                    result["passes"][name] = run_pass(name, host, args, cpu, viewers)
                    if not quiet:
                        show_pass(name, result["passes"][name])
                result["ran"] = sorted(host.graph.ran)
                result["errors"] = host.status()["errors"]
                result["outputs"] = host.status()["outputs"]
            finally:
                if viewers is not None:
                    viewers.release()
            return result


def show_pass(name, r):
    w, c = r["work_ms"], r["cpu_ms"]
    print(f"\n== {name}: {r['frames']} frames, {r['late']} late")
    print(f"   work per frame  median {w['median']:.3f}  mean {w['mean']:.3f}  p95 {w['p95']:.3f}  "
          f"p99 {w['p99']:.3f}  max {w['max']:.3f} ms")
    print(f"   frame thread's CPU time in it  mean {c['mean']:.3f} ms (the rest it waited: {w['mean'] - c['mean']:.3f} ms)")
    if "held_per_frame" in r:
        print(f"   instances holding last frame's picture (no pass)  {r['held_per_frame']:g} a frame")
    if r.get("interval_ms"):
        i = r["interval_ms"]
        print(f"   frame interval  median {i['median']:.3f}  p99 {i['p99']:.3f}  max {i['max']:.3f} ms")
    if r.get("viewers_ms"):
        print(f"   of which the Viewers' readback  mean {r['viewers_ms']['mean']:.3f}  p99 {r['viewers_ms']['p99']:.3f} ms"
              + (f", {r['viewer_reads_per_s']:g} readbacks a second" if "viewer_reads_per_s" in r else ""))
    if "gpu_ms" in r:
        g = r["gpu_ms"]
        print(f"   GPU time per frame  median {g['median']:.3f}  mean {g['mean']:.3f}  p99 {g['p99']:.3f}  max {g['max']:.3f} ms")
    if "gl_ms" in r:
        print(f"   in GL calls: {r['gl_ms']:.3f} ms over {r['gl_calls']:.0f} calls a frame")
    for k, v in list(r.get("timers", {}).items())[:24]:
        print(f"   {v['ms']:8.4f} ms  {v['calls']:8.1f} calls  {k}")
    for k, v in list(r.get("gpu_by_instance_ms", {}).items())[:16]:
        print(f"   {v['ms']:8.4f} ms  {k} ({v['module']})")
    if "cprofile" in r:
        for k, v in r["cprofile"]["ms_by_place"].items():
            print(f"   {v:8.4f} ms  {k}")
        for row in r["cprofile"]["top"][:14]:
            print(f"      {row['ms']:8.4f} ms  {row['calls']:8.1f} calls  {row['function']}")


def scan(args):
    """Every bundled patch: the work, CPU and GPU time of a frame."""
    folder = os.path.join(ROOT, "patches")
    rows = []
    for name in ["starter"] + sorted(f for f in os.listdir(folder) if f.endswith(".json")):
        path = name if name == "starter" else os.path.join(folder, name)
        devices = sorted({i.get("module") for i in load(path, None).get("instances", [])} & DEVICES)
        if devices:                             # it would open a camera or an audio device the performer may be using
            print(f"{name}: skipped (opens a device: {', '.join(devices)})")
            continue
        try:
            r = profile_host(args, path, ("paced", "gpu", "finish"), quiet=True)
        except Exception as e:
            print(f"{name}: {e}")
            continue
        p = r["passes"]
        rows.append({"patch": r["patch"], "canvas": r["canvas"], "instances": r["instances"], "ran": len(r["ran"]),
                     "work_ms": p["paced"]["work_ms"], "cpu_ms": p["paced"]["cpu_ms"]["mean"],
                     "gpu_ms": p["gpu"]["gpu_ms"], "finish_ms": p["finish"]["work_ms"], "late": p["paced"]["late"]})
        x = rows[-1]
        print(f"{x['patch']:44s} {x['canvas'][0]}x{x['canvas'][1]:<5d} ran {x['ran']:2d}/{x['instances']:2d}  "
              f"work {x['work_ms']['median']:6.3f} (p99 {x['work_ms']['p99']:6.3f})  cpu {x['cpu_ms']:6.3f}  "
              f"gpu {x['gpu_ms']['median']:6.3f} (p99 {x['gpu_ms']['p99']:6.3f})  with finish {x['finish_ms']['median']:6.3f} ms",
              flush=True)
    return rows


# ---------------------------------------------------------------- the whole app
def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TimedLock:
    """Host.lock, timing how long the frame thread waits to take it."""

    def __init__(self, lock):
        self._lock, self.frames_thread, self.waits, self._depth = lock, None, [], 0

    def __enter__(self):
        if threading.get_ident() == self.frames_thread:
            t = time.perf_counter()
            self._lock.acquire()
            if not self._depth:                 # the lock is re-entrant: only taking it from outside can wait
                self.waits.append(time.perf_counter() - t)
            self._depth += 1
        else:
            self._lock.acquire()
        return self

    def __exit__(self, *exc):
        if threading.get_ident() == self.frames_thread:
            self._depth -= 1
        self._lock.release()

    def acquire(self, *a, **k):
        return self._lock.acquire(*a, **k)

    def release(self):
        self._lock.release()


def profile_app(args, patch_path):
    """The whole app (its page served, OSC, OSCQuery, MIDI, the Viewer feed) for `seconds`, with
    the frame's stages timed. Open the URL it prints (the pages' Viewers are what it measures);
    it starts measuring `--wait` seconds after it starts."""
    folder = tempfile.mkdtemp(prefix="lumensynth-profile-app-")
    os.environ["LUMENSYNTH_CONFIG_DIR"] = folder
    patch_file = os.path.join(folder, "profile-patch.json")
    with open(patch_file, "w", encoding="utf-8") as f:
        json.dump(load(patch_path, args.size), f)
    if args.quality:
        with open(os.path.join(folder, "quality.json"), "w", encoding="utf-8") as f:
            json.dump({"level": args.quality}, f)
    cpu_box, lock_box = {}, {}
    meter_frames = []
    timers = Timers()
    inner_set_time, inner_init = Host.set_time, Host.__init__

    def init(self, *a, **k):
        inner_init(self, *a, **k)
        self.lock = lock_box["lock"] = TimedLock(self.lock)
        self.lock.frames_thread = timers.thread = threading.get_ident()
        cpu_box["cpu"] = ThreadCpu()

    def set_time(self, seconds):
        cpu_box["at"] = cpu_box["cpu"].now()
        return inner_set_time(self, seconds)
    Host.__init__, Host.set_time = init, set_time
    app = App(folder, args.size, port=args.port or free_port(), osc_port=free_port(socket.SOCK_DGRAM),
              feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
              oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, patch=patch_file, fps=args.fps,
              advertise=False, window=False, projector_windows=False)
    inner_add = app.meter.add

    def add(start, end):
        meter_frames.append((start, end - start, cpu_box["cpu"].now() - cpu_box["at"]))
        timers.end_frame()
        inner_add(start, end)
    app.meter.add = add
    state_calls, inner_state = [], App.state

    def state(self):                            # the page's poll, on an HTTP thread
        t = time.perf_counter()
        try:
            return inner_state(self)
        finally:
            state_calls.append((t, time.perf_counter() - t))
    App.state = state
    app.start()
    result = {"patch": os.path.basename(patch_path), "fps": args.fps, "app": True, "url": app.url}
    try:
        host = app.host
        result["canvas"], result["machine"] = list(host.graph.size), machine(host)
        print(f"open {app.url} now; measuring in {args.wait:.0f} s", flush=True)
        time.sleep(args.wait)
        if "stages" in args.passes:
            with host.lock:
                wrap_stages(timers, app)
        if "gl" in args.passes:
            with host.lock:
                wrap_gl(timers)
        with host.lock:
            meter_frames.clear()
            timers.frames.clear()
            lock_box["lock"].waits.clear()
            state_calls.clear()
            before = app.viewer_feed.status()
        profile = None
        if "cprofile" in args.passes:
            profile = cProfile.Profile()
            done = threading.Event()
            app.on_frame_thread(lambda: (profile.enable(), done.set()))
        time.sleep(args.seconds)
        if profile is not None:
            app.on_frame_thread(profile.disable)
        with host.lock:
            frames = list(meter_frames)
            waits = list(lock_box["lock"].waits)
            after = app.viewer_feed.status()
            result["shown"] = {k: list(v) for k, v in app.viewer_feed.shown().items()}
            result["ran"] = sorted(host.graph.ran)
            timers.undo()
        starts = [s for s, _, _ in frames]
        result.update({
            "frames": len(frames), "work_ms": summary([w for _, w, _ in frames]),
            "cpu_ms": summary([c for _, _, c in frames]),
            "interval_ms": summary([b - a for a, b in zip(starts, starts[1:])]),
            "late": sum(1 for a, b in zip(starts, starts[1:]) if b - a > 1.5 / args.fps),
            "lock_wait_ms": summary(waits), "timers": timers.table(),
            "state_ms": summary([d for _, d in state_calls]), "state_per_second": round(len(state_calls) / args.seconds, 1),
            "viewer_feed": {k: {x: after[k][x] - before.get(k, {}).get(x, 0) for x in after[k]} for k in after},
            "status": app.meter.status()})
        if profile is not None:
            result["cprofile"] = by_place(profile, len(frames))
    finally:
        Host.__init__, Host.set_time, App.state = inner_init, inner_set_time, inner_state
        app.stop()
        app.join()
        os.environ.pop("LUMENSYNTH_CONFIG_DIR", None)
        shutil.rmtree(folder, ignore_errors=True)
    w, c = result["work_ms"], result["cpu_ms"]
    print(f"\n== the app: {result['frames']} frames, {result['late']} late, Viewers shown: {result['shown']}")
    print(f"   work per frame  median {w['median']:.3f}  mean {w['mean']:.3f}  p95 {w['p95']:.3f}  p99 {w['p99']:.3f}  max {w['max']:.3f} ms")
    print(f"   frame thread's CPU time in it  mean {c['mean']:.3f} ms (the rest it waited: {w['mean'] - c['mean']:.3f} ms)")
    i, lw = result["interval_ms"], result["lock_wait_ms"]
    print(f"   frame interval  median {i['median']:.3f}  p99 {i['p99']:.3f}  max {i['max']:.3f} ms")
    print(f"   waiting for Host.lock  mean {lw['mean']:.3f}  p99 {lw['p99']:.3f}  max {lw['max']:.3f} ms")
    if result["state_ms"]:
        st = result["state_ms"]
        print(f"   the page's /api/state, on its HTTP thread: {result['state_per_second']} a second, "
              f"mean {st['mean']:.3f}  p99 {st['p99']:.3f}  max {st['max']:.3f} ms each")
    print(f"   Viewer feed: {result['viewer_feed']}")
    for k, v in list(result["timers"].items())[:30]:
        print(f"   {v['ms']:8.4f} ms  {v['calls']:8.1f} calls  {k}")
    if "cprofile" in result:
        for k, v in result["cprofile"]["ms_by_place"].items():
            print(f"   {v:8.4f} ms  {k}")
        for row in result["cprofile"]["top"][:20]:
            print(f"      {row['ms']:8.4f} ms  {row['calls']:8.1f} calls  {row['function']}")
    return result


def size_of(text):
    w, _, h = text.lower().partition("x")
    return int(w), int(h)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawTextHelpFormatter,
                                 epilog=__doc__.split("\n\n", 1)[1])
    ap.add_argument("--patch", default="starter", help='a patch file, or "starter" (the starter rig, the default)')
    ap.add_argument("--size", type=size_of, default=(1920, 1080), help="the canvas, WxH (default 1920x1080); a mapping patch keeps its own")
    ap.add_argument("--fps", type=float, default=60.0)
    ap.add_argument("--seconds", type=float, default=10.0, help="per pass (default 10)")
    ap.add_argument("--passes", help="which passes, comma-separated: " + ", ".join(PASSES)
                    + " (default: all; with --app: stages, and only stages, gl and cprofile apply)")
    ap.add_argument("--viewers", type=size_of, help="watch every Viewer and read each back at WxH a frame, as the page's panes make the frame thread do")
    ap.add_argument("--viewers-uncapped", action="store_true",
                    help="with --viewers: read every Viewer every frame (worst case), not at each one's refresh cap")
    ap.add_argument("--viewers-fps", type=float, default=DEFAULT_FRAME_RATE["viewers"],
                    help="with --viewers: File > Settings' Viewers fps, which caps every Viewer too "
                         f"(default {DEFAULT_FRAME_RATE['viewers']}, the app's)")
    ap.add_argument("--viewers-early", action="store_true",
                    help="an experiment: map the Viewers' pixel buffers before the frame's passes are drawn, not after")
    ap.add_argument("--ndi", action="store_true", help="add an NDI Out beside the first Video Out")
    ap.add_argument("--omt", action="store_true",
                    help="add an OMT Out beside the first Video Out, and an OMT In receiving it into a Video Out")
    ap.add_argument("--projector-windows", action="store_true",
                    help="open each Mapping's projector window (as an ordinary window: never over a screen)")
    ap.add_argument("--quality", choices=("low", "medium", "high"), help="File > Settings' Quality (default: the app's, medium)")
    ap.add_argument("--scan", action="store_true", help="every bundled patch, one line each")
    ap.add_argument("--app", action="store_true", help="the whole app, with its page served: open the URL it prints")
    ap.add_argument("--wait", type=float, default=15.0, help="with --app: seconds before it measures (open the page meanwhile)")
    ap.add_argument("--port", type=int, help="with --app: the page's port (default: a free one)")
    ap.add_argument("--json", help="write the results to this file")
    args = ap.parse_args(argv)
    if args.passes is None:                     # the app runs once, with everything asked for at once: keep it light
        args.passes = "stages" if args.app else ",".join(PASSES)
    args.passes = [p for p in args.passes.split(",") if p]
    if args.app and (args.viewers or args.viewers_early or args.viewers_uncapped or args.ndi or args.omt
                     or args.projector_windows):
        ap.error("--app measures the page's own Viewers: --viewers, --viewers-early, --viewers-uncapped, --ndi, --omt and "
                 "--projector-windows are for a run without it")
    unknown = [p for p in args.passes if p not in PASSES]
    if unknown:
        ap.error(f"unknown pass {unknown[0]!r}")
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.scan:
        result = scan(args)
    elif args.app:
        result = profile_app(args, args.patch)
    else:
        try:
            result = profile_host(args, args.patch, args.passes)
        except ValueError as e:
            ap.error(str(e))
        print(f"\n{result['patch']} at {result['canvas'][0]}x{result['canvas'][1]}, {args.fps:g} fps, "
              f"{len(result['ran'])} of {result['instances']} instances running, on {result['machine']['renderer']}")
        if result.get("viewers_mode"):
            print(f"Viewers: {result['viewers_mode']}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
