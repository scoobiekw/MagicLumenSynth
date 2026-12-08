"""PROTOTYPE (#25): measure the chain. One command, so it can be rerun on the target laptop:

    python -m host.bench [--out prototypes/host-chain/results-<machine>.json] [--quick]

For each case (canvas size x wire format x graph):
  serial     per frame: submit (Python + driver, no GPU wait) | ctx.finish() | wall = both.
             The queue is empty at the start of every frame, so "submit" is the pure CPU
             cost of the frame loop and "wait" is what the GPU still had to do after it.
  pipelined  N frames back to back with no finish: the sustained frame time when CPU and GPU
             overlap (what an unthrottled loop gets).
  gpu        GL_TIME_ELAPSED query around each module (a separate run, finish each frame).
  spout      the sendTexture call alone: CPU time, GPU query, and wall to finish.
nvidia-smi is sampled during the pipelined run.
"""
import argparse
import ctypes
import json
import platform
import statistics
import subprocess
import time
from pathlib import Path

import moderngl

from .graph import Graph
from .modules import INTERFERENCE, PATTERN, SPOUT_OUT, build_chain


def smi():
    q = "name,clocks.gr,clocks.sm,clocks.mem,power.draw,power.limit,pstate,temperature.gpu,utilization.gpu"
    try:
        out = subprocess.run(["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        return dict(zip(q.split(","), [v.strip() for v in out.split(",")]))
    except Exception as e:      # noqa: BLE001 - best effort
        return {"error": str(e)}


def power_source():
    ps = ("$b = Get-CimInstance Win32_Battery; if ($b) { \"battery status $($b.BatteryStatus) "
          "(2 = on AC), $($b.EstimatedChargeRemaining)%\" } else { 'no battery (desktop, mains)' }")
    try:
        return subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                              text=True, timeout=20).stdout.strip()
    except Exception as e:      # noqa: BLE001
        return str(e)


def stats(ms):
    s = sorted(ms)
    pick = lambda p: s[min(len(s) - 1, int(p * len(s)))]   # noqa: E731
    return {"median": round(statistics.median(s), 3), "mean": round(statistics.fmean(s), 3),
            "p95": round(pick(0.95), 3), "p99": round(pick(0.99), 3), "max": round(s[-1], 3)}


# ------------------------------------------------------------------ graphs ---
def g_chain(graph, send=True):
    build_chain(graph, send=send)


def g_chain_nosend(graph):
    build_chain(graph, send=False)


def g_pattern(graph):
    graph.add(PATTERN, "pattern1", pattern="circles", spacing=0.012, spin=4.0)


def g_interference(graph):
    graph.add(INTERFERENCE, "interference1", fringe_spacing=6.0)       # nothing plugged: tilt fringes


def g_spout_only(graph):
    graph.add(SPOUT_OUT, "spout_out1")                                   # sends black: Spout cost alone


def g_stack(n):
    """n modules: Pattern x2, then Interference after Interference (beam A = previous phase)."""
    def build(graph):
        pa = graph.add(PATTERN, "pattern1", pattern="circles", spacing=0.012, spin=4.0)
        pb = graph.add(PATTERN, "pattern2", pattern="lines", spacing=0.011, angle=3.0, flow=0.2)
        prev = pa
        for i in range(n - 2):
            it = graph.add(INTERFERENCE, f"interference{i + 1}", fringe_spacing=6.0)
            graph.connect(prev, "phase", it, "beam_a")
            graph.connect(pb, "phase", it, "beam_b")
            prev = it
    build.__name__ = f"stack{n}"
    return build


# ---------------------------------------------------------------- measure ---
def measure(ctx, size, dtype, build, frames):
    graph = Graph(ctx, size, dtype)
    build(graph)
    t = 0.0
    for _ in range(60):
        t += 1 / 60
        graph.run(t)
    ctx.finish()

    submit, wait, wall, cpu = [], [], [], []
    for _ in range(frames):
        t += 1 / 60
        c0 = time.thread_time()
        t0 = time.perf_counter()
        graph.run(t)
        t1 = time.perf_counter()
        c1 = time.thread_time()
        ctx.finish()
        t2 = time.perf_counter()
        submit.append((t1 - t0) * 1e3)
        cpu.append((c1 - c0) * 1e3)
        wait.append((t2 - t1) * 1e3)
        wall.append((t2 - t0) * 1e3)

    n_pipe = frames * 2
    t0 = time.perf_counter()
    gpu_state = None
    for i in range(n_pipe):
        t += 1 / 60
        graph.run(t)
        if i == n_pipe // 2:
            ctx.finish()
            p0 = time.perf_counter()
            gpu_state = smi()                       # taken mid-run, under load
            t0 += time.perf_counter() - p0          # don't count the sampling
    ctx.finish()
    pipe_ms = (time.perf_counter() - t0) * 1e3 / n_pipe

    queries = {inst.name: ctx.query(time=True) for inst in graph.instances}
    per = {name: [] for name in queries}
    for _ in range(frames):
        t += 1 / 60
        graph.run(t, queries)
        ctx.finish()
        for name, q in queries.items():
            per[name].append(q.elapsed / 1e6)
    gpu = {name: stats(v)["median"] for name, v in per.items()}

    spout = None
    so = next((i for i in graph.instances if i.module.id == "spout_out" and i.params["send"]), None)
    if so:
        sender = so.state["sender"]
        tex = so.outputs["out"].texture
        q = ctx.query(time=True)
        s_cpu, s_wall, s_gpu = [], [], []
        for _ in range(frames):
            ctx.finish()
            t0 = time.perf_counter()
            with q:
                sender.sendTexture(tex.glo, 0x0DE1, size[0], size[1], True, 0)
            t1 = time.perf_counter()
            ctx.finish()
            t2 = time.perf_counter()
            s_cpu.append((t1 - t0) * 1e3)
            s_wall.append((t2 - t0) * 1e3)
            s_gpu.append(q.elapsed / 1e6)
        spout = {"cpu": stats(s_cpu), "wall": stats(s_wall), "gpu_median": stats(s_gpu)["median"]}

    result = {
        "size": f"{size[0]}x{size[1]}", "wire": {"f4": "RGBA32F", "f2": "RGBA16F"}[dtype],
        "graph": build.__name__, "modules": len(graph.instances),
        "serial_submit_ms": stats(submit), "serial_cpu_thread_ms": stats(cpu),
        "serial_wait_ms": stats(wait), "serial_wall_ms": stats(wall),
        "pipelined_ms_per_frame": round(pipe_ms, 3), "pipelined_fps": round(1e3 / pipe_ms, 1),
        "gpu_ms_per_module": gpu, "gpu_ms_sum": round(sum(gpu.values()), 3),
        "spout_send": spout, "nvidia_smi_under_load": gpu_state,
    }
    graph.release()
    return result


def paced(ctx, size, dtype, seconds=10.0, fps=60.0):
    """The chain run as a live loop would: one frame every 1/fps s (sleep, then spin), Spout on.
    Reports the intervals between frame starts and how many frames came late (> 1.5 periods)."""
    ctypes.windll.winmm.timeBeginPeriod(1)
    graph = Graph(ctx, size, dtype)
    build_chain(graph)
    period = 1.0 / fps
    start = time.perf_counter()
    nxt = start
    starts, busy = [], []
    while (now := time.perf_counter()) - start < seconds:
        if nxt - now > 0.002:
            time.sleep(nxt - now - 0.0015)
        while time.perf_counter() < nxt:
            pass
        t0 = time.perf_counter()
        starts.append(t0)
        graph.run(t0 - start)
        ctx.finish()                      # a live loop waits for its frame before the next
        busy.append((time.perf_counter() - t0) * 1e3)
        nxt += period
        if time.perf_counter() > nxt:     # fell behind: skip, don't burst
            nxt = time.perf_counter()
    ctypes.windll.winmm.timeEndPeriod(1)
    graph.release()
    iv = [(b - a) * 1e3 for a, b in zip(starts, starts[1:])]
    return {"size": f"{size[0]}x{size[1]}", "wire": {"f4": "RGBA32F", "f2": "RGBA16F"}[dtype],
            "target_fps": fps, "frames": len(starts), "achieved_fps": round(len(starts) / seconds, 2),
            "interval_ms": stats(iv), "frame_busy_ms": stats(busy),
            "late_frames": sum(1 for v in iv if v > 1.5 * period * 1e3)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=None)
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    frames = 100 if args.quick else 400

    ctx = moderngl.create_standalone_context(require=330)
    info = {
        "machine": platform.node(), "cpu": platform.processor(), "python": platform.python_version(),
        "moderngl": moderngl.__version__, "gl_renderer": ctx.info["GL_RENDERER"],
        "gl_version": ctx.info["GL_VERSION"], "power": power_source(), "nvidia_smi_idle": smi(),
    }
    print(json.dumps(info, indent=1))
    hd, uhd = (1920, 1080), (3840, 2160)
    cases = [
        (hd, "f4", g_chain), (hd, "f2", g_chain), (hd, "f4", g_chain_nosend),
        (uhd, "f4", g_chain), (uhd, "f2", g_chain), (uhd, "f4", g_chain_nosend),
        (uhd, "f4", g_pattern), (uhd, "f4", g_interference), (uhd, "f2", g_interference),
        (hd, "f4", g_spout_only), (uhd, "f4", g_spout_only),
        (hd, "f4", g_stack(8)), (hd, "f4", g_stack(16)), (hd, "f4", g_stack(32)),
        (uhd, "f4", g_stack(8)),
    ]
    results = []
    for size, dtype, build in cases:
        r = measure(ctx, size, dtype, build, frames)
        results.append(r)
        print(f"{r['size']:>9} {r['wire']} {r['graph']:<16} wall {r['serial_wall_ms']['median']:7.3f} ms "
              f"(p99 {r['serial_wall_ms']['p99']:7.3f}) submit {r['serial_submit_ms']['median']:6.3f} "
              f"pipelined {r['pipelined_ms_per_frame']:7.3f} ms ({r['pipelined_fps']:7.1f} fps) "
              f"gpu sum {r['gpu_ms_sum']:7.3f}  {r['gpu_ms_per_module']}"
              + (f"  spout cpu {r['spout_send']['cpu']['median']:.3f} gpu {r['spout_send']['gpu_median']:.3f}"
                 if r["spout_send"] else ""), flush=True)
    live = []
    for size in (hd, uhd):
        p = paced(ctx, size, "f4", 3.0 if args.quick else 20.0)
        live.append(p)
        print(f"paced 60 fps {p['size']}: {p['achieved_fps']} fps, interval {p['interval_ms']}, "
              f"busy {p['frame_busy_ms']}, late {p['late_frames']}/{p['frames']}", flush=True)
    out = Path(args.out or f"prototypes/host-chain/results-{platform.node()}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"info": info, "results": results, "paced": live}, indent=1))
    print("wrote", out)


if __name__ == "__main__":
    main()
