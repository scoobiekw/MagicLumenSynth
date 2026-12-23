"""How fast is the Lens gather on this machine? (scoobiekw/MagicLumenSynth#11)

Times a throwaway Lens gather (tools/profile_patches/lens_gather.fs, an ISF shader a patch carries)
in the host's own pipeline with tools/frame_profile.py's gpu and gpu-inst passes, case by case:

    baseline    the same chain with an ISF shader that reads its input once in the Lens's place:
                what any ISF effect costs here (the host converts its input to 16-bit sRGB and its
                output back). The Lens's own cost is the frame's median GPU time less this one's.
    alone       Pattern -> Lens, Rays 16, 32 and 64, at 1080p and 4K
    stacked     Pattern -> Color -> Blur -> Lens, the same
    wide        stacked, Rays 32, with every smear four times as wide (how much the texture cache cares)
    fast        stacked, every blur term at 0: Distortion and lateral colour only (3 reads)
    nospin      stacked, Rays 16, 32 and 64, with every pixel reading the same spiral (Spin 0): rings
                rather than noise, but neighbouring pixels read neighbouring texels
    spectral    stacked, Rays 32, with each ray's colour worked out in every pixel (Per-pixel colour)
                rather than read as the CPU would build it once per ray: what not tabling it costs
    turn        stacked, Rays 32 and 64: where the spiral's random turn changes. pixel (each pixel
                its own, as above), tile8 and tile16 (one per 8x8 or 16x16 tile), tile8-blue (the
                same with interleaved gradient noise across tiles), frame (one turn for the whole
                frame, moved on each frame)
    soak        the stacked Lens, Rays 32 at 4K, for --soak minutes, a minute a run, with the GPU's
                clock, temperature and power read every 5 s (nvidia-smi): does it hold its clocks?
    texrate     a bare moderngl test: 32 bilinear reads a pixel at 4K from an RGBA8, RGBA16F and
                RGBA32F texture: does 16-bit float filter at full rate?

Half size (#705) isn't timed here: when this was measured the host refused it for a shader module
(it draws at it since #876). A Lens at Half size at 4K draws at 1920x1080, so the 1080p rows are
its cost, plus scaling its output up.
Why not gpu-inst's time for the Lens: a GL_TIME_ELAPSED query around one instance counts the time
the GPU waits for the CPU between its calls too, which for a shader module is more than its draw.

Frames are drawn back to back (--fps 1000), so the GPU stays at its working clock: paced at 60
fps a light case lets it idle down, and its time per frame then grows. Each row records the GPU's
mean clock during the case (nvidia-smi, every second), so a row run at a low clock shows.

Before each case it asks GitHub whether the CI runner on this PC (ROGER) is busy and whether any
Windows job is queued (it could start here), and again after; each row says if CI ran during it.
With --wait-idle it waits for ROGER to be idle with no Windows job queued before it starts.

    python tools/lens_gather_profile.py --wait-idle --json lens.json
    python tools/lens_gather_profile.py --only alone,fast --seconds 10      # a quick look
    python tools/lens_gather_profile.py --report lens.json                  # the tables again
    python tools/lens_gather_profile.py --pictures folder                   # how each turn looks

It never touches the performer's settings or running copy: frame_profile runs each case in a
throwaway settings folder, with Outputs of its own.
"""
import argparse
import contextlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

import moderngl
import numpy as np
from PIL import Image
from PIL import ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import Host  # noqa: E402
from lumensynth import shader_sources  # noqa: E402

SHADER = os.path.join(ROOT, "tools", "profile_patches", "lens_gather.fs")
SHADER_NAME = "Lens gather (prototype)"
PASSTHROUGH_NAME = "Lens baseline (one read)"
PASSTHROUGH = """/*{
  "DESCRIPTION": "Reads its input once: what an ISF effect costs in the host, without its own work (#11).",
  "CATEGORIES": ["Effect"],
  "INPUTS": [{"NAME": "inputImage", "TYPE": "image"}]
}*/
void main()
{
    gl_FragColor = texture(inputImage, isf_FragNormCoord);
}
"""
REPO = "scoobiekw/MagicLumenSynth"
RUNNER = "ROGER-lumensynth"
SIZES = {"1080p": (1920, 1080), "4K": (3840, 2160)}
SMEARS = ("focus", "spherical", "coma", "astigmatism", "field_curvature", "axial_colour")
FPS = 1000.0       # frames back to back: paced at 60 the GPU idles down (an Asus laptop's clocks
                   # then sit at 700-1100 MHz, not ~1900), and a light case reads slower than a heavy one
BUDGET_MS = 1000.0 / 60.0
FULL_MHZ = 1875.0  # the Zephyrus's GPU clock under full load: times are also given scaled to it


# ---------------------------------------------------------------- pictures
LOOKS = [  # name, the Lens's turn controls, frames blended (1: none)
    ("no turn (rings)", {"spin": 0.0}, 1),
    ("per pixel", {}, 1),
    ("per 8x8 tile", {"turn_tile": 8.0}, 1),
    ("per 16x16 tile", {"turn_tile": 16.0}, 1),
    ("per 8x8 tile, blue noise", {"turn_tile": 8.0, "turn_noise": 1.0}, 1),
    ("per frame", {"turn_tile": 100000.0, "turn_frame": 1.0}, 1),
    ("per frame, blended", {"turn_tile": 100000.0, "turn_frame": 1.0}, 8),
    ("per 8x8 tile, blue, per frame, blended", {"turn_tile": 8.0, "turn_noise": 1.0, "turn_frame": 1.0}, 8),
]


def frames_of(params, size, count, moving, folder):
    """The Lens's picture (sRGB, 0-1) for `count` frames at 60 fps, the stacked chain, Rays 32."""
    p = patch(size, "stacked", {"rays": 32, **params})
    if not moving:
        p["instances"][0]["params"]["flow"] = 0.0
    out = []
    with Host(size, shader_dirs=[], folder=folder) as host:
        host.load_patch(p)
        host.watch(["lens"])
        for f in range(count):
            host.set_time(1.0 + f / 60)
            host.run_frame()
            lin = np.clip(host.read_output("lens")[..., :3], 0.0, 1.0)
            out.append(np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * lin ** (1 / 2.4) - 0.055))
        assert not host.status()["errors"], host.status()["errors"]
    return out


def blended(frames, n):
    """What a temporal blend of the last n frames would show at each frame (exponential, 1/n)."""
    if n <= 1:
        return frames
    acc, out = frames[0], []
    for f in frames:
        acc = acc + (f - acc) / n
        out.append(acc)
    return out


def pictures(folder, size=(1920, 1080), crop=(320, 180), frames=24):
    """A still (the source not moving, after the blend settles) and an animated GIF (moving) of the
    Lens's corner for each turn in LOOKS, side by side, zoomed 2x, into `folder`."""
    os.makedirs(folder, exist_ok=True)
    work = tempfile.mkdtemp(prefix="lens-pictures-")
    w, h = crop
    tiles_still, tiles_moving = [], []
    try:
        for name, params, n in LOOKS:
            still = blended(frames_of(params, size, frames, False, work), n)[-1][:h, :w]
            moving = [f[:h, :w] for f in blended(frames_of(params, size, frames, True, work), n)]
            tiles_still.append((name, still))
            tiles_moving.append((name, moving))
    finally:
        shutil.rmtree(work, ignore_errors=True)

    def sheet(tiles):
        cols = 4
        rows = (len(tiles) + cols - 1) // cols
        img = Image.new("RGB", (cols * 2 * w, rows * (2 * h + 20)), "black")
        draw = ImageDraw.Draw(img)
        for i, (name, a) in enumerate(tiles):
            x, y = (i % cols) * 2 * w, (i // cols) * (2 * h + 20)
            tile = Image.fromarray((a * 255 + 0.5).astype(np.uint8)).resize((2 * w, 2 * h), Image.NEAREST)
            img.paste(tile, (x, y + 20))
            draw.text((x + 4, y + 4), name, fill="white")
        return img

    paths = [os.path.join(folder, "lens-turns-still.png"), os.path.join(folder, "lens-turns-moving.gif")]
    sheet(tiles_still).save(paths[0])
    gif = [sheet([(name, seq[f]) for name, seq in tiles_moving]) for f in range(frames)]
    gif[0].save(paths[1], save_all=True, append_images=gif[1:], duration=1000 // 30, loop=0)
    return paths


# ---------------------------------------------------------------- patches
def module(text, name):
    """The module id and version a patch names for this shader, and what it carries of it."""
    m = shader_sources.load_isf(text, name)
    return m.id, m.version, shader_sources.embedded(m)


def patch(size, chain, lens_params=None, baseline=False):
    """Pattern -> (Color -> Blur ->) the Lens (or the one-read baseline) -> Video Out."""
    text = PASSTHROUGH if baseline else open(SHADER, encoding="utf-8").read()
    mid, version, source = module(text, PASSTHROUGH_NAME if baseline else SHADER_NAME)
    lens = {"id": "lens", "module": mid, "seed": 9, "params": dict(lens_params or {})}
    instances = [{"id": "pattern", "module": "pattern", "seed": 1, "params": {"flow": 0.5}}]
    if chain == "stacked":
        instances += [{"id": "color", "module": "color", "seed": 2, "params": {"hue_shift": 30}},
                      {"id": "blur", "module": "blur", "seed": 3, "params": {"amount": 0.3}}]
    instances += [lens, {"id": "out", "module": "video_out", "params": {"sender": "profile lens"}}]
    names = [i["id"] for i in instances]
    wires = [{"from": [a, "picture"], "to": [b, "inputImage" if b == "lens" else "picture"]}
             for a, b in zip(names, names[1:])]
    return {"format": 1, "name": "Lens gather profile", "canvas": list(size),
            "shaders": {mid: {version: source}}, "instances": instances, "wires": wires}


def cases(only, rays_list):
    out = []
    for chain in ("alone", "stacked"):
        for size in SIZES:
            out.append(dict(kind="baseline", size=size, chain=chain, baseline=True))
    for chain in ("alone", "stacked"):
        for size in SIZES:
            for n in rays_list:
                out.append(dict(kind=chain, size=size, chain=chain, params={"rays": n}))
    for size in SIZES:
        out.append(dict(kind="wide", size=size, chain="stacked",
                        params={"rays": 32, **{k: 4 * DEFAULTS[k] for k in SMEARS}}))
    for size in SIZES:
        for n in rays_list:
            out.append(dict(kind="nospin", size=size, chain="stacked", params={"rays": n, "spin": 0.0}))
    for size in SIZES:
        for n in (32, 64):
            for name, params in TURNS.items():
                out.append(dict(kind="turn-" + name, size=size, chain="stacked", params={"rays": n, **params}))
    for size in SIZES:
        out.append(dict(kind="spectral", size=size, chain="stacked", params={"rays": 32, "per_pixel_colour": 1.0}))
    for size in SIZES:
        out.append(dict(kind="fast", size=size, chain="stacked", params={k: 0.0 for k in SMEARS}))
    return [c for c in out if not only or c["kind"] in only or c["kind"].split("-")[0] in only
            or c["kind"] == "baseline"]


TURNS = {"pixel": {}, "tile8": {"turn_tile": 8.0}, "tile16": {"turn_tile": 16.0},
         "tile8-blue": {"turn_tile": 8.0, "turn_noise": 1.0}, "frame": {"turn_tile": 100000.0, "turn_frame": 1.0}}


def defaults():
    header = shader_sources.isf_header(open(SHADER, encoding="utf-8").read())
    return {i["NAME"]: i.get("DEFAULT") for i in header["INPUTS"] if i.get("TYPE") == "float"}


DEFAULTS = defaults()


# ---------------------------------------------------------------- the machine
def gh_json(*args):
    try:
        out = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=30, check=True).stdout
        return json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def ci_state():
    """Whether ROGER is busy, and how many Windows (self-hosted) jobs wait for a runner, now."""
    runners = gh_json("api", f"repos/{REPO}/actions/runners") or {}
    roger = next((r for r in runners.get("runners", []) if r.get("name") == RUNNER), None)
    waiting = 0
    for status in ("queued", "in_progress"):
        runs = (gh_json("api", f"repos/{REPO}/actions/runs?status={status}&per_page=50") or {}).get("workflow_runs", [])
        for run in runs:
            jobs = (gh_json("api", f"repos/{REPO}/actions/runs/{run['id']}/jobs?per_page=100") or {}).get("jobs", [])
            waiting += sum(1 for j in jobs if j.get("status") in ("queued", "waiting", "pending")
                           and "self-hosted" in (j.get("labels") or []))
    labels = {lab.get("name") for lab in (roger or {}).get("labels", [])}
    return {"roger": None if roger is None else ("busy" if roger.get("busy") else roger.get("status")),
            "windows_queued": waiting, "takes_jobs": "lumensynth" in labels, "at": time.strftime("%H:%M:%S")}


def quiet(state):
    """ROGER idle, and no Windows job waiting that it could take (none can while its lumensynth
    label is off: CI then runs on TINY alone)."""
    waiting = state["windows_queued"] and state.get("takes_jobs", True)
    return state["roger"] in ("online", "offline") and not waiting


def describe(state):
    return f"{state['at']}: ROGER {state['roger']}, {state['windows_queued']} Windows jobs queued"


def ci_note(before, after):
    """'' when CI was quiet here before and after a case, else what it was doing."""
    return "; ".join(describe(s) for s in (before, after) if not quiet(s))


def wait_idle(poll=60):
    while True:
        s = ci_state()
        if s["roger"] is None:
            raise SystemExit(f"can't read {RUNNER}'s state from GitHub (is gh installed and signed in?): "
                             "check CI by hand and run without --wait-idle")
        if quiet(s):
            print(f"CI quiet here: {describe(s)}", flush=True)
            return
        print(f"waiting for CI ({describe(s)})", flush=True)
        time.sleep(poll)


def gpu_sampler(path):
    """nvidia-smi writing the GPU's clocks, temperature and power to `path` every second, or None."""
    exe = shutil.which("nvidia-smi")
    if exe is None:
        return None
    f = open(path, "w", encoding="utf-8")
    return subprocess.Popen([exe, "--query-gpu=timestamp,clocks.gr,clocks.mem,temperature.gpu,power.draw,"
                             "utilization.gpu,clocks_throttle_reasons.active", "--format=csv,noheader,nounits",
                             "-lms", "1000"], stdout=f, stderr=subprocess.DEVNULL), f


def read_samples(path):
    rows = []
    with contextlib.suppress(OSError):
        for line in open(path, encoding="utf-8"):
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 7:
                with contextlib.suppress(ValueError):
                    rows.append({"t": parts[0], "clock_mhz": float(parts[1]), "mem_mhz": float(parts[2]),
                                 "temp_c": float(parts[3]),
                                 "power_w": float(parts[4]) if parts[4] not in ("[N/A]", "N/A") else None,
                                 "util": float(parts[5]), "throttle": parts[6]})
    return rows


# ---------------------------------------------------------------- running a case
def profile(python, patch_dict, size, seconds, folder, tag, passes=("gpu", "gpu-inst")):
    """One frame_profile run of `patch_dict`: each pass is `seconds` long, so a case takes
    len(passes) x seconds, plus starting up."""
    path = os.path.join(folder, f"{tag}.json")
    out = os.path.join(folder, f"{tag}-result.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(patch_dict, f)
    cmd = [python, os.path.join(ROOT, "tools", "frame_profile.py"), "--patch", path, "--size", "x".join(map(str, size)),
           "--passes", ",".join(passes), "--seconds", str(seconds), "--fps", str(FPS), "--json", out]
    samples = os.path.join(folder, f"{tag}-gpu.csv")
    sampler = gpu_sampler(samples)
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT)
    finally:
        if sampler is not None:
            sampler[0].terminate()
            sampler[0].wait()
            sampler[1].close()
    gpu = read_samples(samples)
    busy = [g for g in gpu if g["util"] >= 50] or gpu
    if p.returncode != 0 or not os.path.exists(out):
        raise RuntimeError(f"{tag}: frame_profile failed\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}")
    with open(out, encoding="utf-8") as f:
        r = json.load(f)
    if r.get("errors"):
        raise RuntimeError(f"{tag}: the patch reported errors: {r['errors']}")
    inst = r["passes"].get("gpu-inst", {}).get("gpu_by_instance_ms", {})
    return {"frame_gpu_ms": r["passes"]["gpu"]["gpu_ms"], "lens_ms": inst.get("lens", {}).get("ms"),
            "instances_ms": {k: v["ms"] for k, v in inst.items()}, "late": r["passes"]["gpu"]["late"],
            "frames": r["passes"]["gpu"]["frames"], "machine": r["machine"], "gpu": gpu,
            "clock_mhz": round(sum(g["clock_mhz"] for g in busy) / len(busy)) if busy else None}


def run_cases(args, folder, rows):
    """Each case, its row appended to `rows` as soon as it's measured (a failure keeps the rest)."""
    for n, c in enumerate(cases(args.only, args.rays)):
        tag = f"{n:02d}-{c['kind']}-{c['chain']}-{c['size']}" + (f"-{c['params']['rays']}" if "rays" in c.get("params", {}) else "")
        before = ci_state()
        r = profile(args.python, patch(SIZES[c["size"]], c["chain"], c.get("params"), c.get("baseline", False)), SIZES[c["size"]], args.seconds, folder, tag)
        after = ci_state()
        row = {**{k: v for k, v in c.items() if k != "params"}, "rays": c.get("params", {}).get("rays"),
               **{k: v for k, v in r.items() if k not in ("machine", "gpu")}, "ci": ci_note(before, after)}
        rows.append(row)
        print(f"{tag:34s} frame GPU {row['frame_gpu_ms']['median']:7.3f} ms (median)   Lens query {row['lens_ms'] or 0:7.3f} ms"
              + f"   at {row['clock_mhz']} MHz" + (f"   CI: {row['ci']}" if row["ci"] else ""), flush=True)
        args.machine = r["machine"]


def soak(args, folder):
    """The stacked Lens, Rays 32 at 4K, a minute a run for args.soak minutes, with the GPU sampled."""
    runs, gpu = [], []
    for m in range(args.soak):
        before = ci_state()
        r = profile(args.python, patch(SIZES["4K"], "stacked", {"rays": 32}), SIZES["4K"], 60, folder, f"soak-{m:02d}",
                    passes=("gpu",))
        gpu += r["gpu"]
        runs.append({"minute": m + 1, "lens_ms": r["lens_ms"], "frame_gpu_ms": r["frame_gpu_ms"],
                     "clock_mhz": r["clock_mhz"], "ci": ci_note(before, ci_state())})
        print(f"soak minute {m + 1:2d}: frame GPU {r['frame_gpu_ms']['median']:.3f} ms (median) at {r['clock_mhz']} MHz"
              + (f"   CI: {runs[-1]['ci']}" if runs[-1]["ci"] else ""), flush=True)
    return {"runs": runs, "gpu": gpu}


# ---------------------------------------------------------------- texture rate
TEXRATE_VS = """#version 330 core
void main() { vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }
"""
TEXRATE_FS = """#version 330 core
uniform sampler2D tex;
uniform vec2 size;
uniform float spread;
out vec4 color;
void main()
{
    vec2 uv = gl_FragCoord.xy / size;
    vec4 s = vec4(0.0);
    for (int i = 0; i < 32; i++) {
        float fi = float(i) + 0.5;
        float r = sqrt(fi / 32.0) * spread;
        float th = 2.3999632 * fi;
        s += texture(tex, uv + r * vec2(cos(th), sin(th)) * vec2(size.y / size.x, 1.0));
    }
    color = s / 32.0;
}
"""


def texrate(frames=120):
    """GPU ms for 32 bilinear reads a pixel at 4K, from each texture format, two smear widths."""
    ctx = moderngl.create_standalone_context(require=330)
    w, h = SIZES["4K"]
    target = ctx.texture((w, h), 4, dtype="f2")
    fbo = ctx.framebuffer(color_attachments=[target])
    prog = ctx.program(vertex_shader=TEXRATE_VS, fragment_shader=TEXRATE_FS)
    vao = ctx.vertex_array(prog, [])
    rng = np.random.default_rng(1)
    pixels = rng.random((h, w, 4), dtype=np.float32)
    out = {}
    for dtype, data in (("f1", (pixels * 255).astype(np.uint8)), ("f2", pixels.astype(np.float16)), ("f4", pixels)):
        tex = ctx.texture((w, h), 4, data.tobytes(), dtype=dtype)
        tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        tex.repeat_x = tex.repeat_y = False
        tex.use(0)
        prog["tex"].value = 0
        prog["size"].value = (float(w), float(h))
        for spread in (0.01, 0.04):
            prog["spread"].value = spread
            q = ctx.query(time=True)
            times = []
            for n in range(frames + 10):
                fbo.use()
                with q:
                    vao.render(moderngl.TRIANGLES, vertices=3)
                ctx.finish()
                if n >= 10:
                    times.append(q.elapsed / 1e6)
            times.sort()
            out[f"{dtype} spread {spread:g}"] = round(times[len(times) // 2], 3)
        tex.release()
    ctx.release()
    return out


# ---------------------------------------------------------------- the report
def at_full_clock(row):
    """A row's median frame GPU ms scaled to FULL_MHZ (ms x its clock / FULL_MHZ): a light case lets the
    GPU sit lower even with frames back to back, and the work, in cycles, is what compares."""
    ms, mhz = row["frame_gpu_ms"]["median"], row.get("clock_mhz")
    return ms * mhz / FULL_MHZ if mhz else ms


def report(result):
    rows = result.get("cases", [])
    base = {(r["chain"], r["size"]): at_full_clock(r) for r in rows if r["kind"] == "baseline"}
    lines = [f"Machine: {result.get('machine', {}).get('renderer')} ({result.get('started')}); "
             f"two passes of {result.get('seconds')} s a case (gpu, gpu-inst), frames back to back; Quality {result.get('machine', {}).get('quality')}.", ""]
    if base:
        lines.append(f"The baseline (the chain with a one-read ISF shader in the Lens's place), frame GPU ms at {FULL_MHZ:g} MHz: "
                     + ", ".join(f"{c} {s} {v:.2f}" for (c, s), v in base.items()))
        lines.append("")
    lines += [f"| Case | Size | Rays | Frame GPU ms, median / p99 | GPU MHz | Frame ms at {FULL_MHZ:g} MHz | The Lens's own ms (less the baseline) | Lens share of 16.7 ms | CI |",
              "| --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        if r["kind"] == "baseline":
            continue
        g = r["frame_gpu_ms"]
        b = base.get((r["chain"], r["size"]))
        full = at_full_clock(r)
        own = f"{full - b:.2f}" if b is not None else "-"
        share = f"{100 * (full - b) / BUDGET_MS:.0f} %" if b is not None else "-"
        lines.append(f"| {r['kind']} | {r['size']} | {r['rays'] or '-'} | {g['median']:.2f} / {g['p99']:.2f} | "
                     f"{r.get('clock_mhz') or '-'} | {full:.2f} | {own} | {share} | {r['ci'] or 'quiet'} |")
    if result.get("soak"):
        s = result["soak"]
        lines += ["", "Soak (stacked, Rays 32, 4K), a row a minute:", "",
                  "| Minute | Frame GPU ms, median / p99 | GPU MHz | CI |", "| --- | --- | --- | --- |"]
        for r in s["runs"]:
            g = r["frame_gpu_ms"]
            lines.append(f"| {r['minute']} | {g['median']:.2f} / {g['p99']:.2f} | {r.get('clock_mhz') or '-'} | {r['ci'] or 'quiet'} |")
        gpu = s.get("gpu") or []
        if gpu:
            first, last = gpu[: max(1, len(gpu) // 10)], gpu[-max(1, len(gpu) // 10):]

            def mean(rs, k):
                v = [r[k] for r in rs if r[k] is not None]
                return sum(v) / len(v) if v else float("nan")
            lines += ["", f"GPU clock: first tenth {mean(first, 'clock_mhz'):.0f} MHz, last tenth "
                      f"{mean(last, 'clock_mhz'):.0f} MHz; temperature {mean(first, 'temp_c'):.0f} -> "
                      f"{mean(last, 'temp_c'):.0f} C; power {mean(first, 'power_w'):.0f} -> {mean(last, 'power_w'):.0f} W; "
                      f"throttle reasons seen: {sorted({r['throttle'] for r in gpu})}"]
    if result.get("texrate"):
        lines += ["", "Texture rate: 32 bilinear reads a pixel at 4K, GPU ms (median):", "",
                  "| Format | Spread 1 % | Spread 4 % |", "| --- | --- | --- |"]
        for dtype, label in (("f1", "RGBA8"), ("f2", "RGBA16F"), ("f4", "RGBA32F")):
            t = result["texrate"]
            lines.append(f"| {label} | {t.get(f'{dtype} spread 0.01', float('nan')):.2f} | "
                         f"{t.get(f'{dtype} spread 0.04', float('nan')):.2f} |")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 epilog=__doc__.split("\n\n", 1)[1], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seconds", type=float, default=20.0, help="per case (default 20)")
    ap.add_argument("--rays", default="16,32,64", help="the ray counts (default 16,32,64)")
    ap.add_argument("--only", help="which kinds, comma-separated: alone, stacked, wide, nospin, turn, spectral, fast (the baselines always run)")
    ap.add_argument("--soak", type=int, default=10, help="minutes of the soak run (default 10; 0 skips it)")
    ap.add_argument("--no-texrate", action="store_true", help="skip the texture-rate test")
    ap.add_argument("--wait-idle", action="store_true", help="wait for ROGER to be idle and no CI runs before starting")
    ap.add_argument("--python", default=sys.executable, help="the Python that runs frame_profile (default this one)")
    ap.add_argument("--json", help="write every result to this file")
    ap.add_argument("--report", help="print the tables from a --json file, and run nothing")
    ap.add_argument("--pictures", help="save how each turn of the spiral looks (a still and a GIF) to this folder, and time nothing")
    args = ap.parse_args(argv)
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.report:
        with open(args.report, encoding="utf-8") as f:
            print(report(json.load(f)))
        return 0
    if args.pictures:
        for path in pictures(args.pictures):
            print(path)
        return 0
    args.rays = [int(n) for n in args.rays.split(",") if n]
    args.only = set(args.only.split(",")) if args.only else None
    args.machine = {}
    if args.wait_idle:
        wait_idle()
    result = {"started": time.strftime("%Y-%m-%d %H:%M"), "seconds": args.seconds, "ci_at_start": ci_state()}
    folder = tempfile.mkdtemp(prefix="lens-gather-")
    try:
        result["cases"] = []
        run_cases(args, folder, result["cases"])
        if args.soak:
            result["soak"] = soak(args, folder)
        if not args.no_texrate:
            result["texrate"] = texrate()
        result["ci_at_end"] = ci_state()
    finally:
        result["machine"] = args.machine
        if args.json:
            with open(args.json, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=1)
        shutil.rmtree(folder, ignore_errors=True)
    print()
    print(report(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
