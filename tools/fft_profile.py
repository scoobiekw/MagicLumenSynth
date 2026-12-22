"""How fast a GPU FFT runs for Diffraction, in the host's pipeline (#764; docs/research/render-performance.md).

A throwaway prototype, not the module: the Diffraction module's ticket builds the real one. It
draws, on the host's own GL context (moderngl, the frame thread):

  load        the aperture: the picture's luminance, amplitude sqrt(Y), in a centred square,
              to an N x N texture (stacked runs only; alone, the aperture is uploaded once)
  fft         a 2D FFT: radix-2 Stockham, one fragment pass per stage, rows then columns,
              2 log2(N) passes ping-ponging two N x N RGBA textures (RG and BA: two complex
              fields a texel); each pass halves, so F is the transform over N^2
  intensity   |F|^2 of each field, into a linearly filtered, repeating N x N texture
  lookups     white light: K wavelength-scaled lookups of |F|^2 at each output pixel, each
              coloured by its wavelength (spectral.py's colour matching, a Planck white at
              5200 K), then Range compression (a log over `decades` decades of luminance)

Modes:

    python tools/fft_profile.py --alone                  # each stage's GPU time, every N, format, K and size
    python tools/fft_profile.py --stacked                # in the host's frames, with Pattern, Geometry, Color
    python tools/fft_profile.py --precision              # Airy rings and sinc fringes, 16-bit against 32-bit
    python tools/fft_profile.py --alone --n 512 --k 16 --size 1920x1080 --formats f2

--stacked runs tools/frame_profile.py's paced and gpu passes on tools/profile_patches/diffraction_stack.json
(Pattern -> Geometry -> Color -> Video Out) with the prototype drawn after the graph each frame,
reading what goes into the Video Out; and once without it, as the baseline.

Time only while nothing else loads the computer: on the maintainer's PC, check the CI runner is
idle first (CLAUDE.md)."""
import argparse
import contextlib
import json
import math
import os
import statistics
import sys
import time
from types import SimpleNamespace

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import moderngl  # noqa: E402
from PIL import Image  # noqa: E402

import frame_profile  # noqa: E402
from lumensynth import graph as graph_module  # noqa: E402
from lumensynth import spectral  # noqa: E402

STACK = os.path.join(ROOT, "tools", "profile_patches", "diffraction_stack.json")
SIZES = ((1920, 1080), (3840, 2160))
NS = (512, 1024)
KS = (8, 16, 32)
FORMATS = ("f2", "f4", "f4/f2")     # the FFT's textures / |F|^2's; one name: both
MAX_K = 32
TEMPERATURE = 5200.0
LAMBDA_REF = 550.0

VERTEX = """#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

LOAD = """#version 330 core
uniform sampler2D picture;
uniform vec2 canvas;
uniform float n;
out vec4 o;
void main() {
    vec2 sq = gl_FragCoord.xy / n - 0.5;                     // the centred square of the canvas's short side
    vec2 uv = 0.5 + sq * vec2(canvas.y / canvas.x, 1.0);
    vec4 c = texture(picture, uv);
    float y = max(dot(c.rgb, vec3(0.2126, 0.7152, 0.0722)), 0.0);
    o = vec4(sqrt(y), 0.0, c.a, 0.0);
}
"""

# One radix-2 Stockham stage (Bainville's form) of the transform along `axis`: output j reads
# x[i] and x[i + N/2], i = b p + k, with b = j / 2p and k = j mod p, and writes
# (x[i] +- w x[i + N/2]) / 2, w = exp(-pi i k / p); the result after log2 N stages is in
# natural order, with no bit reversal.
FFT = """#version 330 core
uniform sampler2D src;
uniform int p;
uniform int half_n;
uniform int axis;
out vec4 o;
vec2 cmul(vec2 a, vec2 b) { return vec2(a.x * b.x - a.y * b.y, a.x * b.y + a.y * b.x); }
void main() {
    ivec2 xy = ivec2(gl_FragCoord.xy);
    int j = axis == 0 ? xy.x : xy.y;
    int b = j / (2 * p);
    int r = j - b * 2 * p;
    bool upper = r >= p;
    int k = upper ? r - p : r;
    int i = b * p + k;
    ivec2 a0 = axis == 0 ? ivec2(i, xy.y) : ivec2(xy.x, i);
    ivec2 a1 = axis == 0 ? ivec2(i + half_n, xy.y) : ivec2(xy.x, i + half_n);
    vec4 u0 = texelFetch(src, a0, 0);
    vec4 u1 = texelFetch(src, a1, 0);
    float angle = -3.14159265358979 * float(k) / float(p);
    vec2 w = vec2(cos(angle), sin(angle));
    vec4 t = vec4(cmul(w, u1.xy), cmul(w, u1.zw));
    o = 0.5 * (upper ? u0 - t : u0 + t);
}
"""

# |F|^2 over its DC term (the peak, for an aperture of amplitudes >= 0), times NORM: the peak at
# 2^15 keeps a 16-bit texture's normal range (down to 6e-5) 8.7 decades below it.
INTENSITY = """#version 330 core
uniform sampler2D src;
uniform float norm;
out vec4 o;
void main() {
    vec4 f = texelFetch(src, ivec2(gl_FragCoord.xy), 0);
    vec4 dc = texelFetch(src, ivec2(0), 0);
    vec2 peak = max(vec2(dot(dc.xy, dc.xy), dot(dc.zw, dc.zw)), 1e-30);
    o = vec4(norm * vec2(dot(f.xy, f.xy), dot(f.zw, f.zw)) / peak, 0.0, 1.0);
}
"""
NORM = 32768.0

LOOKUP = """#version 330 core
uniform sampler2D intensity;
uniform int k;
uniform float scale[%(max_k)d];          // frequency per short side, at each wavelength
uniform vec3 colour[%(max_k)d];
uniform vec2 canvas;
uniform float n;
uniform float gain;
uniform float decades;
out vec4 o;
void main() {
    vec2 f = (gl_FragCoord.xy - 0.5 * canvas) / canvas.y;
    vec3 s = vec3(0.0);
    for (int i = 0; i < k; i++)
        s += texture(intensity, f * scale[i] + 0.5 / n).r * colour[i];
    s *= gain;
    float y = max(dot(s, vec3(0.2126, 0.7152, 0.0722)), 1e-30);
    float c = clamp(1.0 + log(y) / (log(10.0) * decades), 0.0, 1.0);   // Range compression
    o = vec4(s * (c / y), 1.0);
}
""" % {"max_k": MAX_K}


def white_lines(k, temperature=TEMPERATURE):
    """K wavelengths spread over 380-780 nm: (wavelengths, (K, 3) linear Rec.709 colours of a
    Planck white, luminance summing to 1)."""
    lam = 380.0 + (np.arange(k) + 0.5) * (400.0 / k)
    xyz = spectral.cmf(lam) * spectral.planck(lam, temperature)[:, None]
    xyz /= xyz[:, 1].sum()
    return lam, xyz @ spectral.XYZ_TO_709.T


class Diffraction:
    """The prototype's textures and programs for one N, texture format and K, drawing into an
    output at `size`. fmt: "f2" (RGBA16F) or "f4" (RGBA32F) for all its N x N textures, or
    "f4/f2": the FFT's in the first, |F|^2 in the second."""

    def __init__(self, ctx, n, fmt, k, size, decades=6.0, field_of_view=0.25):
        if n & (n - 1):
            raise ValueError("N must be a power of 2")
        self.ctx, self.n, self.k, self.size = ctx, n, k, tuple(size)
        self.fmt, self.int_fmt = (fmt.split("/") + [fmt])[:2]
        self.stages = int(math.log2(n))
        self._made = []
        self.aperture = self._tex((n, n), self.fmt)
        self.ping = [self._tex((n, n), self.fmt) for _ in range(2)]
        self.ping_fbo = [self._keep(ctx.framebuffer([t])) for t in self.ping]
        self.aperture_fbo = self._keep(ctx.framebuffer([self.aperture]))
        self.intensity = self._tex((n, n), self.int_fmt)
        self.intensity.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.intensity.repeat_x = self.intensity.repeat_y = True
        self.intensity_fbo = self._keep(ctx.framebuffer([self.intensity]))
        self.out = self._tex(self.size, "f2")
        self.out_fbo = self._keep(ctx.framebuffer([self.out]))
        self.load_p, self.load_v = self._program(LOAD)
        self.fft_p, self.fft_v = self._program(FFT)
        self.int_p, self.int_v = self._program(INTENSITY)
        self.look_p, self.look_v = self._program(LOOKUP)
        self.fft_p["half_n"] = n // 2
        self.int_p["norm"] = NORM
        lam, colours = white_lines(k)
        scale = np.zeros(MAX_K, "f4")
        scale[:k] = field_of_view * LAMBDA_REF / lam            # a longer wavelength spreads wider
        col = np.zeros((MAX_K, 3), "f4")
        col[:k] = colours
        self.look_p["scale"].write(scale.tobytes())
        self.look_p["colour"].write(col.tobytes())
        self.look_p["k"] = k
        self.look_p["canvas"] = self.size
        self.look_p["n"] = float(n)
        self.look_p["decades"] = float(decades)
        self.look_p["gain"] = 1.0 / NORM
        self.load_p["canvas"] = self.size
        self.load_p["n"] = float(n)

    def _keep(self, obj):
        self._made.append(obj)
        return obj

    def _tex(self, size, fmt):
        return self._keep(self.ctx.texture(size, 4, dtype=fmt))

    def _program(self, fragment):
        prog = self._keep(self.ctx.program(vertex_shader=VERTEX, fragment_shader=fragment))
        return prog, self._keep(self.ctx.vertex_array(prog, []))

    def _draw(self, vao, fbo, *textures):
        fbo.use()
        for unit, tex in enumerate(textures):
            tex.use(unit)
        vao.render(moderngl.TRIANGLES, vertices=3)

    def upload(self, field_a, field_b=None):
        """Put real apertures (N x N amplitudes, row 0 first) into the aperture texture."""
        data = np.zeros((self.n, self.n, 4), np.float32)
        data[..., 0] = field_a
        if field_b is not None:
            data[..., 2] = field_b
        self.aperture.write(data.astype(np.float16 if self.fmt == "f2" else np.float32).tobytes())

    def load(self, picture):
        if "picture" in self.load_p:
            self.load_p["picture"] = 0
        self._draw(self.load_v, self.aperture_fbo, picture)

    def fft(self):
        """The 2D transform of the aperture; the texture holding it."""
        src, dst = self.aperture, 0
        for axis in (0, 1):
            self.fft_p["axis"] = axis
            for s in range(self.stages):
                self.fft_p["p"] = 1 << s
                self._draw(self.fft_v, self.ping_fbo[dst], src)
                src, dst = self.ping[dst], 1 - dst
        self.transformed = src
        return src

    def power(self):
        self._draw(self.int_v, self.intensity_fbo, self.transformed)

    def lookups(self):
        self._draw(self.look_v, self.out_fbo, self.intensity)

    def frame(self, picture=None, queries=None):
        """One frame's draws; with queries (a dict of stage -> time query), each stage timed."""
        q = queries or {}
        stages = ((("load", lambda: self.load(picture)),) if picture is not None else ()) + (
            ("fft", self.fft), ("intensity", self.power), ("lookups", self.lookups))
        for name, draw in stages:
            with q[name] if name in q else contextlib.nullcontext():
                draw()

    def read_intensity(self):
        """|F|^2 of field A over its peak, as float32 (N, N), row 0 first."""
        raw = self.intensity.read()
        dt = np.float16 if self.int_fmt == "f2" else np.float32
        return np.frombuffer(raw, dt).reshape(self.n, self.n, 4)[..., 0].astype(np.float32) / NORM

    def read_out(self):
        return np.frombuffer(self.out.read(), np.float16).reshape(self.size[1], self.size[0], 4).astype(np.float32)

    def release(self):
        for obj in reversed(self._made):
            obj.release()
        self._made.clear()


# ---------------------------------------------------------------- apertures
def circle(n, radius):
    y, x = np.mgrid[:n, :n] - n / 2 + 0.5
    return (x * x + y * y <= radius * radius).astype(np.float32)


def slit(n, width, height):
    y, x = np.mgrid[:n, :n] - n / 2 + 0.5
    return ((abs(x) <= width / 2) & (abs(y) <= height / 2)).astype(np.float32)


def truth(aperture):
    """|F|^2 over its peak, in float64."""
    f = np.fft.fft2(aperture.astype(np.float64))
    i = (f * np.conj(f)).real
    return i / i[0, 0]


# ---------------------------------------------------------------- timing, alone
def summary(values):
    v = sorted(values)
    if not v:
        return None
    return {"median": round(statistics.median(v), 4), "p95": round(v[min(len(v) - 1, int(0.95 * len(v)))], 4),
            "max": round(v[-1], 4)}


def time_alone(ctx, n, fmt, k, size, seconds, fps, warm_up=1.0):
    """Each stage's GPU ms, frames paced at `fps`: {stage: summary}."""
    d = Diffraction(ctx, n, fmt, k, size)
    try:
        rng = np.random.default_rng(1)
        d.upload(circle(n, n / 16), rng.random((n, n), np.float32))
        queries = {s: ctx.query(time=True) for s in ("fft", "intensity", "lookups")}
        times = {s: [] for s in queries}
        period = 1.0 / fps
        start = time.perf_counter()
        next_at = start
        while True:
            now = time.perf_counter()
            if now - start > warm_up + seconds:
                break
            d.frame(queries=queries)
            if now - start > warm_up:
                for s, q in queries.items():
                    times[s].append(q.elapsed / 1e6)
            else:
                for q in queries.values():
                    q.elapsed  # noqa: B018  (wait for it, as a measured frame does)
            next_at += period
            delay = next_at - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_at = time.perf_counter()
        total = [sum(v) for v in zip(*times.values())]
        out = {s: summary(v) for s, v in times.items()}
        out["total"] = summary(total)
        out["frames"] = len(total)
        return out
    finally:
        d.release()


def run_alone(args):
    ctx = moderngl.create_standalone_context(require=330)
    renderer = ctx.info.get("GL_RENDERER")
    print(f"alone, on {renderer}, {args.fps:g} fps, {args.seconds:g} s a cell; GPU ms per frame, median (p95)")
    print(f"{'N':>5} {'fmt':>4} {'K':>3} {'size':>10} | {'fft':>13} {'|F|^2':>13} {'lookups':>13} {'total':>13}")
    rows = []
    for n in args.n:
        for fmt in args.formats:
            for size in args.size:
                for k in args.k:
                    r = time_alone(ctx, n, fmt, k, size, args.seconds, args.fps)
                    rows.append({"n": n, "format": fmt, "k": k, "size": list(size), **r})
                    cell = "  ".join(f"{r[s]['median']:6.3f} ({r[s]['p95']:5.3f})" for s in ("fft", "intensity", "lookups", "total"))
                    print(f"{n:>5} {fmt:>4} {k:>3} {size[0]:>5}x{size[1]:<4} | {cell}", flush=True)
    ctx.release()
    return {"mode": "alone", "renderer": renderer, "fps": args.fps, "seconds": args.seconds, "rows": rows}


# ---------------------------------------------------------------- timing, stacked in the host's frames
def run_stacked(args):
    rows = []
    print(f"stacked: {os.path.basename(STACK)} (Pattern, Geometry, Color, Video Out), {args.fps:g} fps, "
          f"{args.seconds:g} s a pass; ms per frame, median (p99)")
    configs = []
    for size in args.size:
        configs.append((size, None, None, None))
        for n in args.n:
            for fmt in args.formats:
                for k in args.k:
                    configs.append((size, n, fmt, k))
    for size, n, fmt, k in configs:
        state = {}
        inner = graph_module.Graph.run

        def run(self, *a, _inner=inner, _state=state, _n=n, _fmt=fmt, _k=k, _size=size, **kw):
            result = _inner(self, *a, **kw)
            if _n is not None:
                d = _state.get("d")
                if d is None:
                    d = _state["d"] = Diffraction(self.ctx, _n, _fmt, _k, _size)
                src = self.wire_texture(self.instances["out"], "picture")
                d.frame(src[0] if src else None)
            return result
        graph_module.Graph.run = run
        try:
            fargs = SimpleNamespace(size=size, fps=args.fps, seconds=args.seconds, quality=None, projector_windows=False,
                                    ndi=False, omt=False, viewers=None, viewers_early=False, viewers_uncapped=False,
                                    viewers_fps=60.0)
            r = frame_profile.profile_host(fargs, STACK, ["paced", "gpu"], quiet=True)
        finally:
            graph_module.Graph.run = inner
        paced, gpu = r["passes"]["paced"], r["passes"]["gpu"]
        row = {"size": list(size), "n": n, "format": fmt, "k": k, "gpu_ms": gpu["gpu_ms"], "work_ms": paced["work_ms"],
               "cpu_ms": paced["cpu_ms"], "late": paced["late"], "frames": paced["frames"], "errors": r["errors"],
               "renderer": r["machine"]["renderer"]}
        rows.append(row)
        what = "baseline (no FFT)" if n is None else f"N {n} {fmt} K {k}"
        print(f"{size[0]}x{size[1]} {what:>18} | gpu {gpu['gpu_ms']['median']:6.3f} ({gpu['gpu_ms']['p99']:6.3f})"
              f"  work {paced['work_ms']['median']:6.3f} ({paced['work_ms']['p99']:6.3f})"
              f"  late {paced['late']}/{paced['frames']}" + (f"  errors {r['errors']}" if r["errors"] else ""), flush=True)
    return {"mode": "stacked", "fps": args.fps, "seconds": args.seconds, "rows": rows}


# ---------------------------------------------------------------- precision
def lobes(profile):
    """Indices of the side lobes (local maxima past the main lobe) of a 1D profile from DC out."""
    p = profile
    return [i for i in range(2, len(p) - 1) if p[i] > p[i - 1] and p[i] >= p[i + 1]]


def compress(i, peak, decades):
    """Range compression to 8-bit codes: a log over `decades` decades below the peak."""
    rel = np.maximum(i / peak, 1e-30)
    return np.round(255 * np.clip(1 + np.log10(rel) / decades, 0, 1)).astype(int)


def visible_lobes(profile, expected, peak, decades, near=1):
    """How many of the true side lobes `expected` show in `profile` after Range compression: the
    lobe's code stands at least 2 above the lowest code between it and each neighbouring lobe
    (or the main lobe), and the profile has its maximum within `near` samples of it."""
    codes = compress(profile, peak, decades)
    seen = 0
    edges = [0] + expected + [len(profile) - 1]
    for idx in range(1, len(edges) - 1):
        lo, m, hi = edges[idx - 1], edges[idx], edges[idx + 1]
        window = codes[max(0, m - near): m + near + 1]
        top = window.max()
        if top - codes[lo:m + 1].min() >= 2 and top - codes[m:hi + 1].min() >= 2 and top > 0:
            seen += 1
    return seen


def run_precision(args):
    ctx = moderngl.create_standalone_context(require=330)
    renderer = ctx.info.get("GL_RENDERER")
    out = {"mode": "precision", "renderer": renderer, "rows": []}
    print(f"precision, on {renderer}, |F|^2 over its peak against float64, after Range compression to 8-bit codes;"
          f" side lobes on the axis as true, {', '.join(FORMATS)}")
    for n in args.n:
        apertures = {"circle (Airy)": circle(n, n / 16), "slit (sinc)": slit(n, n / 64, n / 4),
                     "random (30% open)": (np.random.default_rng(2).random((n, n)) < 0.3).astype(np.float32)}
        for name, a in apertures.items():
            exact = truth(a)
            peak = exact[0, 0]
            line = exact[0, : n // 2]                           # along +x from DC
            expected = lobes(line)
            got = {}
            for fmt in FORMATS:
                d = Diffraction(ctx, n, fmt, 8, (64, 64))
                d.upload(a)
                d.fft()
                d.power()
                got[fmt] = d.read_intensity()
                d.release()
            row = {"n": n, "aperture": name, "true_lobes": len(expected), "by_decades": {}}
            for fmt in FORMATS:
                err = np.abs(got[fmt].astype(np.float64) - exact) / peak
                row[fmt] = {"error_median": float(np.median(err)), "error_max": float(err.max()),
                            "floor_decades": round(float(-np.log10(max(np.percentile(err, 99), 1e-30))), 2)}
            for decades in args.decades:
                codes = compress(exact, peak, decades)
                row["by_decades"][decades] = {
                    "lobes": {"true": visible_lobes(line, expected, peak, decades),
                              **{fmt: visible_lobes(got[fmt][0, : n // 2].astype(np.float64), expected, peak, decades)
                                 for fmt in FORMATS}},
                    "pixels_off_pct": {fmt: round(100 * float((abs(compress(got[fmt], peak, decades) - codes) > 2).mean()), 3)
                                       for fmt in FORMATS}}
            out["rows"].append(row)
            print(f"N {n} {name}: error (median/max) " + "  ".join(
                f"{fmt} {row[fmt]['error_median']:.1e}/{row[fmt]['error_max']:.1e}" for fmt in FORMATS))
            for dec, v in row["by_decades"].items():
                lobes_seen = ", ".join(str(v["lobes"][f]) for f in ("true", *FORMATS))
                off = "  ".join(f"{fmt} {v['pixels_off_pct'][fmt]}%" for fmt in FORMATS)
                print(f"    {dec:g} decades: side lobes on the axis {lobes_seen}   pixels more than 2 codes off: {off}",
                      flush=True)
            if args.images:
                save_images(ctx, args.images, n, name, a)
    ctx.release()
    return out


def save_images(ctx, folder, n, name, aperture):
    """The white-light picture (K 16, 1920 x 1080) of this aperture in each format, as PNGs."""
    os.makedirs(folder, exist_ok=True)
    tag = name.split()[0]
    for fmt in FORMATS:
        d = Diffraction(ctx, n, fmt, 16, (1920, 1080))
        d.upload(aperture)
        d.fft()
        d.power()
        d.lookups()
        rgb = np.clip(d.read_out()[::-1, :, :3], 0, 1) ** (1 / 2.2)
        Image.fromarray((rgb * 255).astype(np.uint8)).save(os.path.join(folder, f"{tag}_{n}_{fmt.replace('/', '-')}.png"))
        d.release()


def size_of(text):
    w, h = text.lower().split("x")
    return int(w), int(h)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawTextHelpFormatter,
                                 epilog=__doc__.split("\n\n", 1)[1])
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--alone", action="store_true", help="each stage's GPU time on its own")
    mode.add_argument("--stacked", action="store_true", help="in the host's frames, after Pattern, Geometry and Color")
    mode.add_argument("--precision", action="store_true", help="Airy rings and sinc fringes, 16-bit against 32-bit")
    ap.add_argument("--n", type=int, action="append", help=f"internal size N (repeatable; default {NS})")
    ap.add_argument("--k", type=int, action="append", help=f"white-light lookups K (repeatable; default {KS})")
    ap.add_argument("--formats", help="texture formats, comma-separated: f2 (RGBA16F), f4 (RGBA32F); default both")
    ap.add_argument("--size", type=size_of, action="append", help="output WxH (repeatable; default 1080p and 4K)")
    ap.add_argument("--fps", type=float, default=60.0)
    ap.add_argument("--seconds", type=float, default=5.0, help="per cell or pass (default 5)")
    ap.add_argument("--decades", type=float, action="append", help="with --precision: Range compression's decades (default 4, 6, 8)")
    ap.add_argument("--images", help="with --precision: write the white-light pictures to this folder")
    ap.add_argument("--json", help="write the results to this file")
    args = ap.parse_args(argv)
    args.n = args.n or list(NS)
    args.k = args.k or list(KS)
    args.size = args.size or list(SIZES)
    args.formats = args.formats.split(",") if args.formats else list(FORMATS)
    args.decades = args.decades or [4.0, 6.0, 8.0]
    if any(k < 1 or k > MAX_K for k in args.k):
        ap.error(f"K must be 1 to {MAX_K}")
    with contextlib.suppress(Exception):
        sys.stdout.reconfigure(encoding="utf-8")
    result = run_alone(args) if args.alone else run_stacked(args) if args.stacked else run_precision(args)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
