"""The Kaleidoscope's host service (modules/kaleidoscope, scoobiekw/MagicLumenSynth#586): what is
the same for every pixel of its pass, worked out once a frame on the CPU, and the sampler its
input is read through, so the shader does one bilinear read by the hardware, with the edge
mode's wrap, instead of four texel reads each through the edge mode in GLSL (Geometry's).

constants(params, size) is the uniforms, for an instance's values (spins as their accumulated
turns: graph.py) and the canvas's size; the shader (kaleidoscope.frag) says what each is. The
service itself (services.KaleidoscopeService) binds the sampler, WRAPS[edge]."""
import math

TAU = 2.0 * math.pi
PICTURE_UNIT = 0            # in_picture's texture unit: a module's inputs are bound first (graph.Graph._samplers)
WRAPS = {"reflect": "clamp", "repeat": "repeat", "clamp": "clamp", "black": "border"}   # edge -> its sampler's
                            # (reflect is folded in the shader, which moderngl's samplers can't: no mirrored repeat)
SHAPES = ("radial", "triangles", "square")
CELL = 0.5                  # triangles and squares: the cell's side at zoom 1, in frame heights
POLAR_TURN = 1.0            # polar: the source's px per radian of the angle, in frame heights
POLAR_OUT = 0.5             # polar: the source's px per px of the distance from the centre
SEAM = 0.25                 # the seam's width at 1: of half a wedge (radial), or of the cell's side


def constants(params, size):
    """The pass's uniforms (kaleidoscope.frag's kaleido_*) for the instance's `params`, the
    canvas `size` (w, h) px."""
    w, h = float(size[0]), float(size[1])
    turn = (float(params["rotate"]) / 360.0 + float(params["spin"])) * TAU
    zoom = float(params["zoom"])
    source_turn = (float(params["source_rotate"]) / 360.0 + float(params["source_spin"])) * TAU
    source_zoom = float(params["source_zoom"])
    n = min(max(float(params["segments"]), 2.0), 32.0)
    if params["whole"]:
        n = float(round(n))             # as the host rounds a whole float (params.py)
    first = math.floor(n)
    blend = n - first
    shape = SHAPES.index(params["shape"])
    ratio = min(max(float(params["ratio"]), 0.0), 1.0)
    cell = CELL * h
    seams = [float(params["seam"]) * SEAM * (TAU / k / 2.0 if shape == 0 else cell) for k in (first, first + 1.0)]
    return {
        "kaleido_centre": (float(params["center_x"]) * w, (1.0 - float(params["center_y"])) * h),
        "kaleido_pattern": (math.cos(turn) / zoom, math.sin(turn) / zoom),
        "kaleido_look": (math.cos(source_turn) / source_zoom, math.sin(source_turn) / source_zoom),
        "kaleido_source_stretch": (1.0 / float(params["source_zoom_x"]), 1.0 / float(params["source_zoom_y"])),
        "kaleido_source_centre": ((0.5 - float(params["source_x"])) * w, (0.5 + float(params["source_y"])) * h),
        "kaleido_shape": shape,
        "kaleido_wedges": (TAU / first, TAU / (first + 1.0)),
        "kaleido_blend": blend if shape == 0 else 0.0,
        "kaleido_cell": cell,
        "kaleido_seam": (seams[0] ** 2, seams[1] ** 2),     # each count's (radial), else the cell's twice
        "kaleido_reflect": int(params["edge"] == "reflect"),
        "kaleido_spike": (float(params["spike_x"]), float(params["spike_y"])) if shape == 0 else (0.0, 0.0),
        "kaleido_ratio": (min(1.0, 2.0 * (1.0 - ratio)), min(1.0, 2.0 * ratio)),
        "kaleido_polar": int(bool(params["polar"])),
        "kaleido_polar_scale": (POLAR_TURN * h, POLAR_OUT),
    }

