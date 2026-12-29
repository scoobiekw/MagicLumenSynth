"""The Canvas wizard (scoobiekw/MagicLumenSynth#591), File > Canvas wizard… and Edit > Canvas
size > Canvas wizard…: for a projection surface of any shape, fed by blended projectors or a
wall controller's input, the canvas to draw. It weighs two sizes: the largest canvas of the
surface's shape the patch holds at the frame rate on this computer, and the surface's own size
in the feed's pixels (`native`). The smaller is the one to set; when that is the frame rate's,
the outputs scale it up to the feed. Pure arithmetic: the App measures, this decides.

A frame is two jobs that run side by side: the frame thread's CPU work (Python, the modules'
per-frame code, MilkDrop's equations) and the GPU's passes. A frame keeps the rate when each
fits in the budget, `headroom` of a frame (live.HEADROOM, File > Settings). The canvas changes
only the GPU's share. Measured on the performance instrument patch
(docs/research/canvas-wizard-measurements.md), the GPU's time is a part per
frame that doesn't depend on the canvas (each pass's own cost) and a part in proportion to the pixels:

  gpu_ms(size) = fixed + per_px × pixels(size)

measured at two canvases or more (the App keeps what it measured at each canvas the patch ran
at), `gpu_model` draws that line through the two farthest apart. Measured at one, it can't tell
the two parts apart and takes it all as per pixel (fixed = 0): that reads high for a larger
canvas, the side that keeps frames, and the wizard says to set the canvas and measure again.
The CPU's share is the same at any size; when it alone is over the budget no canvas keeps the
rate, and `limit` says "cpu" with the fastest rate it does keep.

Sizes are whole multiples of STEP px a side, the shape kept to the nearest step, so a size
reads as a projector's do (3840 × 1280 for 3:1).

Scaling: a Mapping samples the canvas region its surfaces show and draws it at its own output
size (the projector's), so it scales by output px over canvas px; a Video Out, NDI Out or Full
Screen sends the canvas as it is, and whatever takes it (a wall controller, a processor) scales
it to its input. A factor over 1 is an upscale: the "cheat", a smaller render drawn larger,
which keeps the frame rate at the cost of sharpness.

The feed: projectors `across` × `down`, each W × H, blended with `overlap` px between
neighbours, light a wall of (across·W − (across−1)·overlap) × (down·H − (down−1)·overlap)
px; a wall controller's input is W × H. The surface, in its own shape, fills as much of that as
it can (`native`): more canvas than that is drawn for pixels no projector shows.
"""
import math

STEP = 8                        # px: every size this offers is a multiple of it a side
SMALLEST = 64                   # px: the shortest side it looks at
LADDER_HEIGHTS = (540, 640, 720, 800, 960, 1080, 1280, 1440, 1600, 1920, 2160, 2560)    # the rows it lists
MAX_SIDE = 8192                 # px: the longest side it offers, where none is given (the App: Host.max_canvas)
SAME = 0.02                     # a scale within 2 % of 1 is "1:1"


def frame_budget_ms(fps, headroom):
    """The ms a frame's work may take at `fps` within `headroom` (a share of the frame)."""
    return 1000.0 * headroom / fps


def pixels(size):
    return size[0] * size[1]


def shaped(height, aspect):
    """(width, height) for `height` px tall in the shape `aspect` (width / height), each side a
    multiple of STEP (at least one STEP)."""
    h = max(STEP, int(round(height / STEP)) * STEP)
    return max(STEP, int(round(h * aspect / STEP)) * STEP), h


def gpu_model(points):
    """(fixed ms, ms per pixel) from `points`, [((w, h), gpu ms)] measured at one canvas or
    more: through the two farthest apart in pixels; from one (or a line that would fall as the
    pixels grow, or start below 0), all of it per pixel, from the largest canvas measured."""
    points = sorted(((pixels(size), ms) for size, ms in points), key=lambda p: p[0])
    (p0, m0), (p1, m1) = points[0], points[-1]
    proportional = 0.0, m1 / p1
    if p1 == p0 or m1 <= m0:
        return proportional
    per_px = (m1 - m0) / (p1 - p0)
    fixed = m0 - per_px * p0
    return proportional if fixed < 0 else (fixed, per_px)


def predict_gpu_ms(model, size):
    """The GPU's time per frame at `size`, by `model` (gpu_model's)."""
    fixed, per_px = model
    return fixed + per_px * pixels(size)


def largest(model, aspect, budget_ms, max_side=MAX_SIDE):
    """The largest size in the shape `aspect` whose predicted GPU time (gpu_model's `model`) fits
    `budget_ms`, at most `max_side` px a side; None if not even SMALLEST px tall does."""
    fixed, per_px = model
    if budget_ms <= fixed:
        return None
    most = float(max_side) ** 2 if per_px <= 0 else (budget_ms - fixed) / per_px     # the pixels it pays for
    h = math.sqrt(most / aspect)
    h = min(h, max_side, max_side / aspect)
    h = int(h // STEP) * STEP
    while h >= SMALLEST:
        size = shaped(h, aspect)
        if size[0] <= max_side and predict_gpu_ms(model, size) <= budget_ms:
            return size
        h -= STEP
    return None


def aspect_of(text_or_size):
    """A shape as width / height, from "3:1", "16:9", "3840x1280", a number, or (w, h). Raises
    ValueError."""
    v = text_or_size
    if isinstance(v, (list, tuple)) and len(v) == 2:
        w, h = v
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        w, h = v, 1
    elif isinstance(v, str):
        for sep in (":", "x", "X", "×", "/"):
            if sep in v:
                a, _, b = v.partition(sep)
                try:
                    w, h = float(a.strip()), float(b.strip())
                except ValueError:
                    raise ValueError(f"a shape is W:H, such as 3:1 or 16:9, not {v!r}") from None
                break
        else:
            try:
                w, h = float(v.strip()), 1.0
            except ValueError:
                raise ValueError(f"a shape is W:H, such as 3:1 or 16:9, not {v!r}") from None
    else:
        raise ValueError(f"a shape is W:H, such as 3:1 or 16:9, not {v!r}")
    if not (w > 0 and h > 0 and math.isfinite(w / h)) or not 1 / 16 <= w / h <= 16:
        raise ValueError(f"a shape is 1:16 to 16:1, not {v!r}")
    return w / h


def ratio_label(aspect):
    """3.0 -> "3:1", 16/9 -> "16:9", else "2.37:1"."""
    for den in range(1, 17):
        num = aspect * den
        if abs(num - round(num)) < 1e-3 and round(num) <= 64:
            return f"{round(num)}:{den}"
    return f"{aspect:.2f}:1"


def scale_label(factor):
    """How a scale factor reads: "1:1", "up ×1.50", "down ×0.75"."""
    if abs(factor - 1) <= SAME:
        return "1:1"
    return f"{'up' if factor > 1 else 'down'} ×{factor:.2f}"


def fastest_rate(ms, headroom, rates):
    """The fastest of `rates` whose budget `ms` fits, or None."""
    fits = [r for r in rates if ms <= frame_budget_ms(r, headroom)]
    return max(fits) if fits else None


def plan(gpu_ms, cpu_ms, canvas, fps, headroom, rates, aspect=None, max_side=MAX_SIDE, earlier=()):
    """What the Canvas wizard shows, from a measurement on this computer: `gpu_ms` and
    `cpu_ms` per frame (either None: not measured yet) at `canvas` (w, h), the frame rate `fps`
    and `headroom`; `rates` the rates offered (live.RATES); `aspect` the shape asked for
    (width / height; None: the canvas's); `max_side` the longest side a canvas may have;
    `earlier` the GPU's time at other canvases the patch ran at, [((w, h), ms)].

    {"budget_ms", "aspect", "aspect_label", "measured": bool, "gpu_ms", "cpu_ms",
     "measured_at": [[w, h], ...] the canvases the prediction is drawn from, "fixed_ms" and
     "per_mpx_ms" (gpu_model's, per million pixels),
     "limit": "gpu" | "cpu" | None (nothing measured), "largest": [w, h] or None,
     "cpu_rate": the fastest rate the CPU's share keeps (None: none of them),
     "gpu_rate_now": the fastest the GPU keeps at this canvas,
     "rows": [{"size", "gpu_ms", "fits", "current", "guess"}] the ladder in that shape, smallest
     first ("guess": smaller than every canvas measured, where the part per frame, unknown from
     one canvas, isn't counted, so it may read low),
     with the canvas's own row and `largest`'s among them}"""
    aspect = canvas[0] / canvas[1] if aspect is None else aspect
    budget = frame_budget_ms(fps, headroom)
    out = {"budget_ms": budget, "aspect": aspect, "aspect_label": ratio_label(aspect), "fps": fps,
           "headroom": headroom, "measured": gpu_ms is not None and cpu_ms is not None,
           "gpu_ms": gpu_ms, "cpu_ms": cpu_ms, "limit": None, "largest": None, "cpu_rate": None,
           "gpu_rate_now": None, "rows": [], "measured_at": [], "fixed_ms": None, "per_mpx_ms": None}
    if not out["measured"]:
        return out
    points = {tuple(size): ms for size, ms in earlier}
    points[tuple(canvas)] = gpu_ms
    model = gpu_model(list(points.items()))
    smallest = min(pixels(p) for p in points)
    out.update(measured_at=[list(p) for p in points], fixed_ms=model[0], per_mpx_ms=model[1] * 1e6)
    out["cpu_rate"] = fastest_rate(cpu_ms, headroom, rates)
    out["gpu_rate_now"] = fastest_rate(gpu_ms, headroom, rates)
    best = largest(model, aspect, budget, max_side)
    out["limit"] = "cpu" if cpu_ms > budget else "gpu"
    out["largest"] = list(best) if best is not None and cpu_ms <= budget else None
    sizes = {shaped(h, aspect) for h in LADDER_HEIGHTS}
    sizes = {s for s in sizes if s[0] <= max_side and s[1] <= max_side}
    if abs(canvas[0] / canvas[1] - aspect) < 1e-3:
        sizes.add(tuple(canvas))
    if best is not None:
        sizes.add(best)
    for s in sorted(sizes, key=pixels):
        ms = gpu_ms if tuple(s) == tuple(canvas) else predict_gpu_ms(model, s)
        out["rows"].append({"size": list(s), "gpu_ms": ms, "fits": ms <= budget and cpu_ms <= budget,
                            "current": tuple(s) == tuple(canvas), "guess": pixels(s) < smallest})
    return out


def region_px(region, canvas):
    """A frame-relative region [x0, y0, x1, y1] of the canvas as (width, height) in canvas px."""
    x0, y0, x1, y1 = region
    return (x1 - x0) * canvas[0], (y1 - y0) * canvas[1]


def mapping_region(mapping):
    """The bounding box [x0, y0, x1, y1] (frame-relative) of what a Mapping's surfaces show of
    one input picture (their `from` corners): the input the first surface reads, since a box
    round regions of different pictures means nothing. None for no surfaces."""
    surfaces = mapping.get("surfaces", [])
    first = surfaces[0].get("input", 1) if surfaces else None
    points = [p for s in surfaces if s.get("input", 1) == first for p in s.get("from", [])]
    if not points:
        return None
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return [max(0.0, min(xs)), max(0.0, min(ys)), min(1.0, max(xs)), min(1.0, max(ys))]


def mapping_scale(output_size, region, canvas):
    """How much a Mapping of `output_size` scales the canvas `region` it shows: (across, down),
    output px per canvas px. A region with no area scales by 0."""
    w, h = region_px(region, canvas)
    return (output_size[0] / w if w > 0 else 0.0), (output_size[1] / h if h > 0 else 0.0)


def input_fit(canvas, input_size):
    """A canvas sent whole to something that takes `input_size` (a wall controller's or a
    processor's input) and fits it in, keeping its shape: {"scale" (one factor), "placed":
    [w, h] px it fills, "bars": "top and bottom" | "sides" | None}."""
    s = min(input_size[0] / canvas[0], input_size[1] / canvas[1])
    placed = [round(canvas[0] * s), round(canvas[1] * s)]
    bars = None
    if placed[0] < input_size[0] - 1:
        bars = "sides"
    elif placed[1] < input_size[1] - 1:
        bars = "top and bottom"
    return {"scale": s, "placed": placed, "bars": bars}


def projector_wall(across, down, size, overlap=0):
    """The px blended projectors light: `across` × `down` of them, each `size` (w, h), each
    sharing `overlap` px with its neighbour (across and down alike). Raises ValueError."""
    for v, what in ((across, "across"), (down, "down")):
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 16:
            raise ValueError(f"projectors {what} are a whole number 1-16, not {v!r}")
    w, h = size
    if isinstance(overlap, bool) or not isinstance(overlap, (int, float)) or overlap < 0:
        raise ValueError(f"an overlap is px, 0 or more, not {overlap!r}")
    if (across > 1 and overlap >= w / 2) or (down > 1 and overlap >= h / 2):
        raise ValueError(f"an overlap of {overlap:g} px is half a {w} × {h} projector or more")
    return (round(across * w - (across - 1) * overlap * (across > 1)),
            round(down * h - (down - 1) * overlap * (down > 1)))


def native(aspect, feed, max_side=MAX_SIDE):
    """The surface's own size in the feed's px: its shape `aspect`, as large as fits in `feed`
    (w, h) and in a canvas (`max_side` a side), whole px, at least 1 a side."""
    w = min(feed[0], feed[1] * aspect, max_side, max_side * aspect)
    return [max(1, int(round(w))), max(1, int(round(w / aspect)))]


def recommend(plan, native_size):
    """The canvas to set and why: {"size", "why": "native" (the feed's own px: the frame rate
    allows it), "frame_rate" (the largest the frame rate allows, scaled up to the feed),
    "cpu" (no canvas keeps the rate: the native size, with the rate it keeps), "gpu" (not even
    the smallest does) or None (nothing measured), "scale": native px over the size's, across,
    "check": whether it is smaller than every canvas measured, so set it and measure again}."""
    best = plan.get("largest")
    if not plan.get("measured"):
        return {"size": None, "why": None, "scale": None, "check": False}
    if plan.get("limit") == "cpu":
        size, why = (list(native_size) if native_size else None), "cpu"
    elif native_size is not None and (plan["fixed_ms"] + plan["per_mpx_ms"] * pixels(native_size) / 1e6
                                      <= plan["budget_ms"]):
        size, why = list(native_size), "native"
    elif best is None:
        size, why = None, "gpu"
    else:
        size, why = best, "frame_rate"
    scale = native_size[0] / size[0] if native_size and size else None
    smallest = min((pixels(p) for p in plan.get("measured_at") or []), default=0)
    return {"size": size, "why": why, "scale": scale, "check": bool(size) and why != "cpu" and pixels(size) < smallest}
