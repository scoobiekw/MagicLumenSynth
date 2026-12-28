"""How fast are the depth of field gathers on this machine? (scoobiekw/MagicLumenSynth#799)

THROWAWAY with its prototype modules (tools/dof_prototype/), which #803 replaces. Times them in the
host's own pipeline: a GL_TIME_ELAPSED query round the prototype instance's passes, as
tools/frame_profile.py's gpu-inst does, frames back to back, in a throwaway settings folder with no
Output. The settings are changed with /now, so nothing recompiles between cases.

    python tools/dof_profile.py                    # every case, twice, about 20 s; prints tables
    python tools/dof_profile.py --wait-quiet       # first waits for the computer to be quiet
    python tools/dof_profile.py --json dof.json    # keeps the results
    python tools/dof_profile.py --report dof.json  # the tables again
    python tools/dof_profile.py --pictures folder  # side-by-side pictures of the bokeh, no timing

The cases: gaffer's one pass at 16, 32 and 64 taps, at full and half size; hyacinth's tile max,
dilate and 96-sample gather over ÷2 / ÷4 prefilters; and gaffer's gather reaching by the tiles at
half (16 and 32 taps, also with a ÷8 prefilter, and 64 and 128 with it) and full size (64), at 1080p and 4K, with Blur size at the middle (4 %) and
the top (8 %) over a Pattern's ramp of depth; then everything at the focus; then after Pattern,
Color and Blur; then at Half size at 4K.

A number counts only when the computer is quiet (no MagicLumenSynth.exe open, the CI runner
ROGER idle, no tests running, the graphics card near idle): the script says
what it found before and after, and calls the run provisional otherwise.
"""
import argparse
import contextlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time

import numpy as np
from PIL import Image
from PIL import ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "reference"))

import iris as iris_reference  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import graph as graph_module  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

PROTOTYPE = os.path.join(ROOT, "tools", "dof_prototype")
REPO = "scoobiekw/MagicLumenSynth"
SIZES = {"1080p": (1920, 1080), "4K": (3840, 2160)}
BLURS = {"mid": 0.04, "top": 0.08}
FOCUS = 0.5
GRAY = "#bcbcbc"                        # a Solid's: 0.5029 linear, the focus of the in-focus cases
GRAY_NEARNESS = ((0xbc / 255 + 0.055) / 1.055) ** 2.4
WARM, MEASURED, IN_FLIGHT = 8, 24, 4    # frames a case; queries read this many frames late

# name: (method, taps, prefilter levels)
VARIANTS = {
    "gaffer full 16": ("gaffer_full", 16, 1), "gaffer full 32": ("gaffer_full", 32, 1),
    "gaffer full 64": ("gaffer_full", 64, 1), "gaffer half 16": ("gaffer_half", 16, 1),
    "gaffer half 32": ("gaffer_half", 32, 1), "gaffer half 64": ("gaffer_half", 64, 1),
    "hyacinth 96": ("hyacinth", 96, 2), "tiles half 16": ("tiles_half", 16, 2),
    "tiles half 32": ("tiles_half", 32, 2), "tiles full 64": ("tiles_full", 64, 1),
    "tiles half 16 pre8": ("tiles_half", 16, 3), "tiles half 32 pre8": ("tiles_half", 32, 3),  # ÷8 too
    "tiles half 64 pre8": ("tiles_half", 64, 3), "tiles half 128 pre8": ("tiles_half", 128, 3),
}
PRE8 = ["tiles half 16 pre8", "tiles half 32 pre8", "tiles half 64 pre8", "tiles half 128 pre8"]  # the steps'
IN_FOCUS = ["gaffer full 32", "gaffer half 32", "hyacinth 96", "tiles half 32", "tiles full 64", *PRE8]
STACKED = ["gaffer half 32", "tiles half 32", "tiles full 64", *PRE8]
HALF_SIZE = ["gaffer full 32", "tiles half 32", "tiles full 64", *PRE8]


# ---------------------------------------------------------------- patches and hosts
def patch(size, chain):
    """"alone": a Pattern into the prototype, a Pattern's ramp its depth. "focus": a Solid at the
    focus its depth. "stacked": Color and Blur between the Pattern and the prototype."""
    content = {"id": "content", "module": "pattern", "seed": 1, "params": {"flow": 0.5}}
    ramp = {"id": "ramp", "module": "pattern", "seed": 2,        # lines 0.5 long sides apart, across
            "params": {"spacing": 0.5, "angle": 90, "offset_y": -0.28125}}     # phase 0 top .. 1.1 bottom
    if chain == "focus":
        ramp = {"id": "ramp", "module": "solid", "params": {"color": GRAY}}
    instances, last = [content, ramp], "content"
    wires = []
    if chain == "stacked":
        instances += [{"id": "color", "module": "color", "seed": 3, "params": {"hue_shift": 30}},
                      {"id": "blur", "module": "blur", "seed": 4, "params": {"amount": 0.3}}]
        wires += [{"from": ["content", "picture"], "to": ["color", "picture"]},
                  {"from": ["color", "picture"], "to": ["blur", "picture"]}]
        last = "blur"
    instances.append({"id": "dof", "module": "dof_proto"})
    wires += [{"from": [last, "picture"], "to": ["dof", "picture"]},
              {"from": ["ramp", "picture" if chain == "focus" else "phase"], "to": ["dof", "depth"]}]
    return {"format": 1, "name": "DOF prototype", "canvas": list(size), "instances": instances, "wires": wires}


def set_params(host, instance, **params):
    for name, value in params.items():
        assert host.apply_control_message(f"/lumensynth/{instance}/{name}/now", [value]), (instance, name, value)


def new_host(size, folder):
    return Host(size, shader_dirs=[], folder=folder, module_dirs=(MODULES_DIR, PROTOTYPE))


def check(host):
    errors = host.status()["errors"]
    assert not errors, errors


# ---------------------------------------------------------------- timing
class InstanceTimer:
    """A GL_TIME_ELAPSED query round each run of one instance's passes (frame_profile's gpu-inst),
    a ring of them so the frames stay back to back and the GPU at its working clock."""

    def __init__(self, ctx, instance_id):
        self.queries = [ctx.query(time=True) for _ in range(IN_FLIGHT)]
        self.times, self.n, self.id = [], 0, instance_id

    def __enter__(self):
        self.inner = graph_module.Graph._run
        timer = self

        def run(graph, inst, time_):
            if inst.id != timer.id:
                return timer.inner(graph, inst, time_)
            q = timer.queries[timer.n % IN_FLIGHT]
            if timer.n >= IN_FLIGHT:
                timer.times.append(q.elapsed / 1e6)
            timer.n += 1
            with q:
                timer.inner(graph, inst, time_)
        graph_module.Graph._run = run
        return self

    def __exit__(self, *exc):
        graph_module.Graph._run = self.inner
        for i in range(max(0, self.n - IN_FLIGHT), self.n):
            self.times.append(self.queries[i % IN_FLIGHT].elapsed / 1e6)


class Clocks:
    """nvidia-smi's graphics clock and load, sampled ten times a second on a thread."""

    def __init__(self):
        self.samples, self.process = [], None
        exe = shutil.which("nvidia-smi")
        if exe:
            self.process = subprocess.Popen([exe, "--query-gpu=clocks.gr,utilization.gpu,temperature.gpu",
                                             "--format=csv,noheader,nounits", "-lms", "100"],
                                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            with contextlib.suppress(ValueError):
                mhz, util, temp = (float(v) for v in line.split(","))
                self.samples.append((time.monotonic(), mhz, util, temp))

    def between(self, start, end):
        found = [s for s in self.samples if start <= s[0] <= end + 0.1] or self.samples[-1:]
        return round(statistics.median(s[1] for s in found)) if found else None

    def close(self):
        if self.process:
            self.process.terminate()


def measure(host, clocks, t):
    """Median and highest GPU ms of the prototype over MEASURED frames, and the GPU's clock."""
    for _ in range(WARM):
        host.set_time(t)
        host.run_frame()
        t += 1 / 60
    start = time.monotonic()
    with InstanceTimer(host.ctx, "dof") as timer:
        for _ in range(MEASURED + IN_FLIGHT):
            host.set_time(t)
            host.run_frame()
            t += 1 / 60
    host.ctx.finish()
    end = time.monotonic()
    times = sorted(timer.times)
    return {"ms": statistics.median(times), "high": times[-3], "mhz": clocks.between(start, end)}, t


def cases(size):
    """(chain, label, variant, blur, half size) in the order they're measured."""
    out = [("alone", blur, name, BLURS[blur], False) for blur in BLURS for name in VARIANTS]
    out += [("focus", "top", name, BLURS["top"], False) for name in IN_FOCUS]
    out += [("stacked", "top", name, BLURS["top"], False) for name in STACKED]
    if size == "4K":
        out += [("alone", "top", name, BLURS["top"], True) for name in HALF_SIZE]
    return out


def run(repeat, rows, clocks):
    folder = tempfile.mkdtemp(prefix="lumensynth-dof-")
    hosts = {}
    try:
        for size, wh in SIZES.items():
            hosts[size] = new_host(wh, folder)
        for turn in range(repeat):
            for size, host in hosts.items():
                chain_loaded, t = None, 1.0
                for chain, blur_name, name, blur, half in sorted(cases(size), key=lambda c: c[0]):
                    if chain != chain_loaded:
                        host.load_patch(patch(SIZES[size], chain))
                        host.watch(["dof"])
                        chain_loaded = chain
                    method, taps, levels = VARIANTS[name]
                    set_params(host, "dof", method=method, taps=taps, levels=levels, blur=blur,
                               focus=GRAY_NEARNESS if chain == "focus" else FOCUS, half_size=half)
                    result, t = measure(host, clocks, t)
                    check(host)
                    rows.append({"turn": turn, "size": size, "chain": chain, "blur": blur_name, "variant": name,
                                 "half_size": half, **result})
    finally:
        for host in hosts.values():
            host.release()
        shutil.rmtree(folder, ignore_errors=True)


# ---------------------------------------------------------------- the computer
PS_LOAD = ("$p = Get-CimInstance Win32_Process -Filter \"Name='python.exe' or Name='msedge.exe' or "
           "Name='MagicLumenSynth.exe'\"; "
           "'exe=' + @($p | Where-Object { $_.Name -eq 'MagicLumenSynth.exe' }).Count; "
           "'tests=' + @($p | Where-Object { $_.CommandLine -match 'pytest' }).Count; "
           "'headless=' + @($p | Where-Object { $_.Name -eq 'msedge.exe' -and $_.CommandLine -match '--headless' "
           "-and $_.CommandLine -notmatch '--type=' }).Count; "
           "'cpu=' + (Get-CimInstance Win32_Processor).LoadPercentage")


def output(*command, timeout=30):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def computer():
    """What else is running: {exe, tests, headless, cpu %, gpu %, roger}; None where it can't be read."""
    state = dict.fromkeys(("exe", "tests", "headless", "cpu", "gpu", "roger"))
    if sys.platform == "win32":
        for line in output("powershell", "-NoProfile", "-Command", PS_LOAD).split():
            key, _, value = line.partition("=")
            if value.isdigit():
                state[key] = int(value)
    loads = []
    for _ in range(4):
        found = output("nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits").split()
        loads += [int(v) for v in found[:1] if v.isdigit()]
        time.sleep(0.4)
    state["gpu"] = round(statistics.median(loads)) if loads else None
    with contextlib.suppress(ValueError, KeyError, StopIteration):
        runners = json.loads(output("gh", "api", f"repos/{REPO}/actions/runners"))["runners"]
        state["roger"] = "busy" if next(r for r in runners if r["name"].startswith("ROGER"))["busy"] else "idle"
    state["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    return state


def loud(state):
    """Why a measurement taken now wouldn't count, or []."""
    why = []
    if state["exe"]:
        why.append("MagicLumenSynth.exe is open")
    if state["roger"] != "idle":
        why.append(f"ROGER is {state['roger'] or 'unknown'}")
    if state["tests"]:
        why.append(f"{state['tests']} pytest processes")
    # A headless browser is described but doesn't count by itself: one left over from hours ago does
    # nothing, and one that is drawing shows in the GPU's load.
    if state["gpu"] is None or state["gpu"] > 12:
        why.append(f"GPU {state['gpu']} % busy")
    return why


def describe(state):
    return (f"{state['at']}: app open {state['exe']}, pytest {state['tests']}, headless {state['headless']}, "
            f"CPU {state['cpu']} %, GPU {state['gpu']} %, ROGER {state['roger']}")


# ---------------------------------------------------------------- the report
def report(result):
    rows = result["rows"]
    lines = [f"{result['renderer']}; {result['started']}; GPU ms of the depth of field's own passes, median of "
             f"{MEASURED} frames, each case run {result['repeat']} times (the values: the lower run / the higher).", "",
             f"Before: {describe(result['before'])}", f"After: {describe(result['after'])}",
             "Quiet: these numbers count." if not result["provisional"]
             else "PROVISIONAL: " + "; ".join(result["provisional"])]

    def cell(size, chain, blur, variant, half):
        found = [r for r in rows if (r["size"], r["chain"], r["blur"], r["variant"], r["half_size"])
                 == (size, chain, blur, variant, half)]
        if not found:
            return "-"
        ms = sorted(r["ms"] for r in found)
        return " / ".join(f"{v:.2f}" for v in ms) if len(ms) > 1 else f"{ms[0]:.2f}"

    def table(title, columns, variants):
        out = ["", title, "", "| Gather | " + " | ".join(c[0] for c in columns) + " |",
               "|---|" + "---|" * len(columns)]
        for v in variants:
            out.append(f"| {v} | " + " | ".join(cell(*c[1], v, c[2]) for c in columns) + " |")
        return out

    lines += table("The prototype after a Pattern, a Pattern's ramp its depth:",
                   [(f"{s}, blur {BLURS[b] * 100:g} %", (s, "alone", b), False) for s in SIZES for b in BLURS], VARIANTS)
    lines += table("Everything at the focus (Blur size 8 %):",
                   [(s, (s, "focus", "top"), False) for s in SIZES], IN_FOCUS)
    lines += table("After Pattern, Color and Blur (Blur size 8 %):",
                   [(s, (s, "stacked", "top"), False) for s in SIZES], STACKED)
    lines += table("At Half size at 4K (Blur size 8 %):", [("4K, Half size", ("4K", "alone", "top"), True)], HALF_SIZE)
    mhz = [r["mhz"] for r in rows if r["mhz"]]
    if mhz:
        lines += ["", f"GPU clock during the cases: {min(mhz)} to {max(mhz)} MHz, median {round(statistics.median(mhz))}."]
    spread = [(max(a) - min(a)) / min(a) for a in _repeats(rows).values() if len(a) > 1 and min(a) > 0.05]
    if spread:
        lines.append(f"Between the runs of a case: median {100 * statistics.median(spread):.0f} %, "
                     f"worst {100 * max(spread):.0f} %.")
    return "\n".join(lines)


def _repeats(rows):
    out = {}
    for r in rows:
        out.setdefault((r["size"], r["chain"], r["blur"], r["variant"], r["half_size"]), []).append(r["ms"])
    return out


# ---------------------------------------------------------------- pictures
def srgb(linear):
    lin = np.clip(linear, 0.0, 1.0)
    return np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * lin ** (1 / 2.4) - 0.055)


def ideal_points(picture, depth, blur, blades, highlights, threshold):
    """What a perfect gather gives for the points chart, black behind: every lit pixel scattered as
    its own disc (reference/iris.py), its light spread over the disc's area, highlights restored.
    Linear, top row first. (No occlusion: nothing on this chart covers anything.)"""
    h, w = picture.shape[:2]
    shape = iris_reference.Iris(blades)
    out = np.zeros((h, w, 3))
    for row, col in zip(*np.nonzero(picture[..., :3].max(axis=-1) > 0)):
        light = picture[row, col, :3].astype(float)
        s = min(max((light.max() - threshold) / max(1 - threshold, 1e-3), 0.0), 1.0)
        light = light * (1 + highlights * s * s)
        coc = blur * h * (depth[row, col] - FOCUS)
        radius = abs(coc)
        reach = int(np.ceil(radius * shape.scale)) + 1
        r0, r1, c0, c1 = max(row - reach, 0), min(row + reach + 1, h), max(col - reach, 0), min(col + reach + 1, w)
        x = (np.arange(c0, c1) - col)[None, :] / radius
        y = (row - np.arange(r0, r1))[:, None] / radius                 # up
        cover = np.clip(0.5 - shape.sd(*iris_reference.flip(*np.broadcast_arrays(x, y), coc)) * radius, 0, 1)
        out[r0:r1, c0:c1] += light * (cover / cover.sum())[..., None]
    return out


def sheet(tiles, columns, path):
    h, w = tiles[0][1].shape[:2]
    rows = (len(tiles) + columns - 1) // columns
    img = Image.new("RGB", (columns * (w + 4), rows * (h + 22)), (90, 90, 90))
    draw = ImageDraw.Draw(img)
    for i, (name, a) in enumerate(tiles):
        x, y = (i % columns) * (w + 4), (i // columns) * (h + 22)
        draw.rectangle([x, y, x + w, y + 20], fill="black")
        draw.text((x + 6, y + 5), name, fill="white")
        img.paste(Image.fromarray((a * 255 + 0.5).astype(np.uint8)), (x, y + 20))
    img.save(path, lossless=True, method=6)      # WebP: a third of a PNG, and not a pixel changed
    return path


LOOKS = ["gaffer full 16", "gaffer full 32", "gaffer full 64", "gaffer half 32", "hyacinth 96",
         "tiles full 64", "tiles half 16", "tiles half 16 pre8", "tiles half 32", "tiles half 32 pre8", "tiles half 64 pre8",
         "tiles half 128 pre8"]
SHEETS = [  # file, chart, blur, blades, highlights, crop (w, h), ideal
    ("points-round", "points", 0.08, 0, 32.0, (960, 520), True),
    ("points-5-blades", "points", 0.08, 5, 32.0, (960, 520), True),
    ("points-6-blades-mid", "points", 0.04, 6, 32.0, (960, 520), True),
    ("occlusion", "occlusion", 0.08, 0, 0.0, (640, 400), False),
    ("ramp", "ramp", 0.08, 0, 0.0, (640, 540), False),
]


def pictures(folder):
    """One sheet a chart, the settings side by side, at 1080p, the middle of the frame."""
    os.makedirs(folder, exist_ok=True)
    work = tempfile.mkdtemp(prefix="lumensynth-dof-")
    size = SIZES["1080p"]
    paths = []
    try:
        with new_host(size, work) as host:
            host.load_patch({"format": 1, "name": "DOF pictures", "canvas": list(size),
                             "instances": [{"id": "chart", "module": "dof_chart"}, {"id": "dof", "module": "dof_proto"}],
                             "wires": [{"from": ["chart", p], "to": ["dof", p]} for p in ("picture", "depth")]})
            host.watch(["chart", "dof"])
            t = 1.0

            def frame():
                nonlocal t
                for _ in range(3):
                    host.set_time(t)
                    host.run_frame()
                    t += 1 / 60
                check(host)

            def crop(a, wh):
                h, w = a.shape[:2]
                return a[(h - wh[1]) // 2:(h + wh[1]) // 2, (w - wh[0]) // 2:(w + wh[0]) // 2]

            for name, chart, blur, blades, highlights, wh, ideal in SHEETS:
                set_params(host, "chart", chart=chart)
                set_params(host, "dof", blur=blur, blades=blades, highlights=highlights, threshold=0.6, focus=FOCUS)
                frame()
                picture = host.read_output("chart", "picture")
                depth = host.read_output("chart", "depth")[..., 0]
                tiles = [("in (no blur)", srgb(crop(picture[..., :3], wh)))]
                if ideal:
                    tiles.append(("ideal (every point scattered, NumPy)",
                                  srgb(crop(ideal_points(picture, depth, blur, blades, highlights, 0.6), wh))))
                for look in LOOKS:
                    method, taps, levels = VARIANTS[look]
                    set_params(host, "dof", method=method, taps=taps, levels=levels)
                    frame()
                    tiles.append((look, srgb(crop(host.read_output("dof")[..., :3], wh))))
                paths.append(sheet(tiles, 2, os.path.join(folder, f"{name}.webp")))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return paths


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repeat", type=int, default=2, help="times each case is measured (default 2)")
    ap.add_argument("--wait-quiet", action="store_true", help="wait (up to --wait minutes) until a number would count")
    ap.add_argument("--wait", type=float, default=60.0, help="minutes --wait-quiet waits (default 60)")
    ap.add_argument("--json", help="write every result to this file")
    ap.add_argument("--report", help="print the tables of a --json file, and run nothing")
    ap.add_argument("--pictures", help="save the side-by-side pictures to this folder, and time nothing")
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
    before = computer()
    stop = time.monotonic() + 60 * args.wait
    while args.wait_quiet and loud(before):
        print(f"waiting: {describe(before)}", flush=True)
        if time.monotonic() > stop:
            print(f"never quiet in {args.wait:g} minutes: {'; '.join(loud(before))}", flush=True)
            return 2
        time.sleep(60)
        before = computer()
    print(f"before: {describe(before)}", flush=True)
    clocks = Clocks()
    rows = []
    started = time.monotonic()
    try:
        run(args.repeat, rows, clocks)
    finally:
        clocks.close()
    took = time.monotonic() - started
    after = computer()
    with new_host((64, 64), None) as host:
        renderer = host.renderer
    provisional = sorted(set(loud(before) + loud(after)))
    result = {"renderer": renderer, "started": before["at"], "seconds": round(took), "repeat": args.repeat,
              "before": before, "after": after, "provisional": provisional, "rows": rows}
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1)
    print(report(result))
    print(f"\nMeasured in {took:.0f} s.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
