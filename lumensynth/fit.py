"""Render fit (scoobiekw/MagicLumenSynth#591): the largest canvas of a given shape the patch can
hold at the frame rate, on this computer, and how much each Output scales it to what the
projectors or a wall controller take. Pure arithmetic: the App measures, this decides.

A frame is two jobs that run side by side: the frame thread's CPU work (Python, the modules'
per-frame code, MilkDrop's equations) and the GPU's passes. A frame keeps the rate when each
fits in the budget, `headroom` of a frame (live.HEADROOM, File > Settings). The canvas changes
only the GPU's share, so:

  gpu_ms(size) = gpu_ms_now × pixels(size) / pixels(now)

Measured on the performance instrument patch, the GPU's time grows more slowly than the pixels
(part of it is per pass, not per pixel: docs/render-fit.md), so this reads high for a larger
canvas and low for a smaller one: safe in the direction that drops frames. The CPU's share is
the same at any size; when it alone is over the budget no canvas keeps the rate, and `limit`
says "cpu" with the fastest rate it does keep.

Sizes are whole multiples of STEP px a side, the shape kept to the nearest step, so a size
reads as a projector's do (3840 × 1280 for 3:1).

Scaling: a Mapping samples the canvas region its surfaces show and draws it at its own output
size (the projector's), so it scales by output px over canvas px; a Video Out, NDI Out or Full
Screen sends the canvas as it is, and whatever takes it (a wall controller, a processor) scales
it to its input, which `input_size` names. A factor over 1 is an upscale: the "cheat", a smaller
render drawn larger, which keeps the frame rate at the cost of sharpness.
"""
import math

STEP = 8                        # px: every size this offers is a multiple of it a side
SMALLEST = 64                   # px: the shortest side it looks at
LADDER_HEIGHTS = (540, 640, 720, 800, 960, 1080, 1280, 1440, 1600, 1920, 2160, 2560)    # the rows it lists
MAX_SIDE = 8192                 # px: the longest side it offers (the App passes host.MAX_CANVAS)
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


def predict_gpu_ms(gpu_ms, measured_at, size):
    """The GPU's time per frame at `size`, from `gpu_ms` measured at `measured_at`: in proportion
    to the pixels (the module docstring says why that errs safe)."""
    return gpu_ms * pixels(size) / pixels(measured_at)


def largest(gpu_ms, measured_at, aspect, budget_ms, max_side=MAX_SIDE):
    """The largest size in the shape `aspect` whose predicted GPU time fits `budget_ms`, at most
    `max_side` px a side; None if not even SMALLEST px tall does."""
    if gpu_ms <= 0:
        most = float(max_side) ** 2
    else:
        most = budget_ms / gpu_ms * pixels(measured_at)        # the pixels the budget pays for
    h = math.sqrt(most / aspect)
    h = min(h, max_side, max_side / aspect)
    h = int(h // STEP) * STEP
    while h >= SMALLEST:
        size = shaped(h, aspect)
        if size[0] <= max_side and predict_gpu_ms(gpu_ms, measured_at, size) <= budget_ms:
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


def plan(gpu_ms, cpu_ms, canvas, fps, headroom, rates, aspect=None, max_side=MAX_SIDE):
    """What the Render fit dialog shows, from a measurement on this computer: `gpu_ms` and
    `cpu_ms` per frame (either None: not measured yet) at `canvas` (w, h), the frame rate `fps`
    and `headroom`; `rates` the rates offered (live.RATES); `aspect` the shape asked for
    (width / height; None: the canvas's); `max_side` the longest side a canvas may have.

    {"budget_ms", "aspect", "aspect_label", "measured": bool, "gpu_ms", "cpu_ms",
     "limit": "gpu" | "cpu" | None (nothing measured), "largest": [w, h] or None,
     "cpu_rate": the fastest rate the CPU's share keeps (None: none of them),
     "gpu_rate_now": the fastest the GPU keeps at this canvas,
     "rows": [{"size", "gpu_ms", "fits", "current"}] the ladder in that shape, smallest first,
     with the canvas's own row and `largest`'s among them}"""
    aspect = canvas[0] / canvas[1] if aspect is None else aspect
    budget = frame_budget_ms(fps, headroom)
    out = {"budget_ms": budget, "aspect": aspect, "aspect_label": ratio_label(aspect), "fps": fps,
           "headroom": headroom, "measured": gpu_ms is not None and cpu_ms is not None,
           "gpu_ms": gpu_ms, "cpu_ms": cpu_ms, "limit": None, "largest": None, "cpu_rate": None,
           "gpu_rate_now": None, "rows": []}
    if not out["measured"]:
        return out
    out["cpu_rate"] = fastest_rate(cpu_ms, headroom, rates)
    out["gpu_rate_now"] = fastest_rate(gpu_ms, headroom, rates)
    best = largest(gpu_ms, canvas, aspect, budget, max_side)
    out["limit"] = "cpu" if cpu_ms > budget else "gpu"
    out["largest"] = list(best) if best is not None and cpu_ms <= budget else None
    sizes = {shaped(h, aspect) for h in LADDER_HEIGHTS}
    sizes = {s for s in sizes if s[0] <= max_side and s[1] <= max_side}
    if abs(canvas[0] / canvas[1] - aspect) < 1e-3:
        sizes.add(tuple(canvas))
    if best is not None:
        sizes.add(best)
    for s in sorted(sizes, key=pixels):
        ms = predict_gpu_ms(gpu_ms, canvas, s)
        out["rows"].append({"size": list(s), "gpu_ms": ms, "fits": ms <= budget and cpu_ms <= budget,
                            "current": tuple(s) == tuple(canvas)})
    return out


def region_px(region, canvas):
    """A frame-relative region [x0, y0, x1, y1] of the canvas as (width, height) in canvas px."""
    x0, y0, x1, y1 = region
    return (x1 - x0) * canvas[0], (y1 - y0) * canvas[1]


def mapping_region(mapping):
    """The bounding box [x0, y0, x1, y1] (frame-relative) of what a Mapping's surfaces show of
    their input pictures (their `from` corners), or None for no surfaces."""
    points = [p for s in mapping.get("surfaces", []) for p in s.get("from", [])]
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
