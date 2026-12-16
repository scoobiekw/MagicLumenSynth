"""Moire Synth shader seam: resolume/MoireSynth.frag (after shaders/MoireField.glsl), compiled and
drawn on the GPU. Each carrier on its own must match the app's renderer; the mixes must
follow their definitions and the physics of moire.

Needs an OpenGL 4.1 context (moderngl): it skips without one, except on CI, where REQUIRE_GL makes that a failure."""
import math
import os
import sys
import tempfile

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "reference"))     # Magic Moire Studio, the reference (conftest.py adds it too)
os.environ.setdefault("MOIRE_CONFIG_DIR", tempfile.mkdtemp())   # importing the app reads settings

pytest.importorskip("moderngl")
import moire_studio  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from test_resolume_shader import VERTEX  # noqa: E402
from test_resolume_shader import plugin_shader  # noqa: E402

# What the FFGL quickstart prepends for MoireSynth.cpp's parameters (look_color is RGB, so vec3).
# The shader draws from the values the plugin sends each frame instead (see draw()).
FLOATS = ["a_pattern", "a_spacing", "a_weight", "a_count", "a_spin", "a_angle", "a_drift", "a_x", "a_y",
          "b_pattern", "b_spacing", "b_weight", "b_count", "b_spin", "b_angle", "b_drift", "b_x", "b_y",
          "mix_mode", "mix_depth", "motion_slew", "motion_sync", "motion_morph", "motion_smooth",
          "look_style", "look_soft", "look_palette", "look_cycles", "look_drift", "look_bg",
          "a_zoom", "a_curl", "b_zoom", "b_curl"]
HEADER = ("#version 410 core\nout vec4 fragColor;\nuniform vec2 resolution;\nuniform vec3 look_color;\n"
          + "".join(f"uniform float {n};\n" for n in FLOATS))
KINDS = list(moire_studio.PATTERNS)
MODES = ["over", "multiply", "difference", "moire", "phase", "warp", "a", "b"]
STYLES = ["solid", "outline", "glow", "neon"]
BACKGROUNDS = ["transparent", "black", "white"]


@pytest.fixture(scope="module")
def gpu():
    ctx = standalone_context(410)
    prog = ctx.program(vertex_shader=VERTEX, fragment_shader=HEADER + plugin_shader("MoireSynth.frag"))
    yield ctx, prog, ctx.vertex_array(prog, [])
    ctx.release()


def carrier(kind="lines", spacing=24.0, weight=0.5, count=12, x=0.0, y=0.0, turn=0.0, flow=0.0, zoom=1.0,
            bend=1.0):
    return {"pattern": float(KINDS.index(kind)), "count": float(count), "size": spacing, "line": weight,
            "pos": (x, y), "turn": turn, "flow": flow, "zoom": zoom, "bend": bend}


def draw(gpu, width, height, a=None, b=None, mode="a", depth=0.0, style="solid", soft=0.0,
         palette=0, cycles=0, color=(1.0, 1.0, 1.0), color_flow=0.0, bg="transparent", morph=None, t=0.0):
    """RGBA (float, 0..1) the plugin draws, top row first, with what the plugin sends each frame.

    Nothing is morphing unless `morph` gives what one choice is morphing *to* ("a", "b": a
    carrier; "mode", "style", "bg": a name; "palette": (palette, cycles)), `t` of the way."""
    ctx, prog, vao = gpu
    a, b = a or carrier(), b or carrier()
    now = {"mode": MODES.index(mode), "style": STYLES.index(style), "bg": BACKGROUNDS.index(bg),
           "palette": (palette, cycles), "a": a, "b": b}
    to = dict(now)
    if morph:
        key, target = morph
        to[key] = {"mode": MODES.index, "style": STYLES.index, "bg": BACKGROUNDS.index}.get(key, lambda v: v)(target)
    values = {"resolution": (float(width), float(height)), "depth": depth, "soft": soft, "tint": color,
              "color_flow": color_flow,
              "pal0": float(now["palette"][0]), "cyc0": float(now["palette"][1]),
              "pal1": float(to["palette"][0]), "cyc1": float(to["palette"][1])}
    for key in ("mode", "style", "bg"):
        values.update({f"{key}0": float(now[key]), f"{key}1": float(to[key]), f"{key}_t": 0.0})
    values["pal_t"] = 0.0
    for side in ("a", "b"):
        c, c1 = now[side], to[side]
        values.update({f"{side}_pat0": c["pattern"], f"{side}_n0": c["count"], f"{side}_pat1": c1["pattern"],
                       f"{side}_n1": c1["count"], f"{side}_t": 0.0, f"{side}_size": c["size"],
                       f"{side}_line": c["line"], f"{side}_pos": c["pos"], f"{side}_turn": c["turn"],
                       f"{side}_flow": c["flow"], f"{side}_scale": c["zoom"], f"{side}_bend": c["bend"]})
    if morph:
        values[{"palette": "pal_t"}.get(morph[0], f"{morph[0]}_t")] = t
    for name, v in values.items():
        if name in prog:
            prog[name].value = v
    fbo = ctx.simple_framebuffer((width, height), components=4, dtype="f4")
    fbo.use()
    fbo.clear()
    vao.render(vertices=3)
    rgba = np.frombuffer(fbo.read(components=4, dtype="f4"), np.float32).reshape(height, width, 4)
    fbo.release()
    return rgba[::-1]


def app_layer(kind, period, duty, count, width, height, x=0, y=0, angle=0.0):
    """The app's frame of one layer: x, y offsets in px, angle in degrees clockwise. Spirals
    curl counterclockwise, their own winding (the shader's default bend, 1)."""
    L = {"kind": kind, "period": period, "duty": duty, "count": count, "x": x, "y": y, "curl": "ccw"}
    img, big, ox, oy = moire_studio.layer_canvas(L, width, height)
    return moire_studio.layer_frame(img, big, ox, oy, width, height, angle)


def close(got, want, mean=0.02, edges=0.01):
    diff = np.abs(got - want)
    assert diff.mean() < mean
    assert (diff > 0.5).mean() < edges        # only the odd anti-aliased edge pixel may disagree


@pytest.mark.parametrize("kind", KINDS)
def test_a_alone_is_the_apps_pattern(gpu, kind):
    got = draw(gpu, 256, 256, a=carrier(kind), mode="a")[..., 3]
    close(got, moire_studio.render_pattern(kind, 256, 24.0, 0.5, 12, 256))


def test_b_alone_is_the_apps_pattern_with_its_own_offset_and_turn(gpu):
    w, h = 320, 200
    b = carrier("spiral", 30.0, 0.4, 3, x=48 / (w / 2), y=-30 / (h / 2), turn=math.radians(37))
    got = draw(gpu, w, h, a=carrier("circles"), b=b, mode="b")[..., 3]
    close(got, app_layer("spiral", 30.0, 0.4, 3, w, h, 48, -30, 37.0), mean=0.03)


@pytest.mark.parametrize("mode, combine", [
    ("over", lambda a, b: a + b - a * b),
    ("multiply", lambda a, b: a * b),
    ("difference", lambda a, b: np.abs(a - b)),
])
def test_layer_style_mixes_combine_the_two_patterns(gpu, mode, combine):
    w, h = 256, 256
    got = draw(gpu, w, h, a=carrier("circles", 20.0), b=carrier("circles", 20.0, x=24 / (w / 2)), mode=mode)[..., 3]
    a = app_layer("circles", 20.0, 0.5, 12, w, h)
    b = app_layer("circles", 20.0, 0.5, 12, w, h, x=24)
    close(got, combine(a, b), mean=0.03)


def test_moire_draws_only_the_beat_of_two_gratings(gpu):
    # Gratings of period 20 and 25 beat with period 20*25/(25-20) = 100.
    got = draw(gpu, 256, 256, a=carrier("lines", 20.0), b=carrier("lines", 25.0), mode="moire")[..., 3]
    close(got, moire_studio.render_pattern("lines", 256, 100.0, 0.5, 1, 256))


def test_moire_of_crossed_gratings_has_the_textbook_fringe_spacing(gpu):
    # Two period-P gratings crossed at angle t make fringes P / (2 sin(t/2)) apart, at right angles
    # to the gratings' bisector: here P = 12 and sin(t/2) = 12/128, so horizontal fringes 64 px apart.
    P, t = 12.0, 2 * math.asin(12 / 128)
    got = draw(gpu, 512, 512, a=carrier("lines", P, turn=t / 2), b=carrier("lines", P, turn=-t / 2),
               mode="moire")[..., 3]
    column = got[:, 256]
    freqs = np.abs(np.fft.rfft(column - column.mean()))
    period = 512 / np.argmax(freqs)
    assert period == pytest.approx(64, rel=0.02)
    assert np.ptp(got[256, 200:312]) < 0.2                    # constant along each fringe


def test_drift_moves_the_lines_on_by_that_many_cycles(gpu):
    # Half a cycle turns 50% lines into the gaps between them.
    got = draw(gpu, 256, 256, a=carrier("lines", 24.0, flow=0.5), mode="a")[..., 3]
    close(got, 1.0 - moire_studio.render_pattern("lines", 256, 24.0, 0.5, 1, 256))


def test_phase_shift_moves_a_on_by_depth_inside_bs_lines(gpu):
    # B: one band 300 px wide down the middle. Inside it, depth 0.5 puts A's lines in its gaps.
    got = draw(gpu, 512, 256, a=carrier("lines", 16.0), b=carrier("lines", 600.0), mode="phase", depth=0.5)[..., 3]
    a = moire_studio.render_pattern("lines", 512, 16.0, 0.5, 1, 512)[128:384]
    close(got[:, 256 - 140:256 + 140], 1.0 - a[:, 256 - 140:256 + 140])
    close(got[:, :256 - 160], a[:, :256 - 160])


def test_warp_pushes_a_along_bs_phase(gpu):
    # B's lines are so wide its phase is ~flat (0.25 cycle) here, so A is pushed depth spacings along +x.
    got = draw(gpu, 128, 128, a=carrier("lines", 16.0), b=carrier("lines", 1e6, flow=-0.25), mode="warp",
               depth=0.5)[..., 3]
    close(got, 1.0 - moire_studio.render_pattern("lines", 128, 16.0, 0.5, 1, 128))


def test_soft_glow_reaches_between_lines_and_never_dims_them(gpu):
    a = carrier("lines", 40.0, weight=0.2)
    solid = draw(gpu, 128, 128, a=a, mode="a")[..., 3]
    glow = draw(gpu, 128, 128, a=a, mode="a", style="glow", soft=0.5)[..., 3]
    assert (glow >= solid - 1e-4).all()
    assert glow[solid == 0].min() > 0.05


def test_outline_draws_the_edges_not_the_middle_of_wide_lines(gpu):
    a = carrier("lines", 64.0, weight=0.5)           # lines 32 px wide, centred on x = 0, +-64...
    got = draw(gpu, 256, 256, a=a, mode="a", style="outline")[..., 3]
    assert got[:, 128].max() == 0                   # middle of the line at x = 0
    assert got[:, 128 + 16].min() > 0.5             # its edge, 16 px out


def test_solid_palette_is_the_colour_and_rainbow_follows_the_beat(gpu):
    rgba = draw(gpu, 64, 64, a=carrier("circles"), mode="a", color=(0.2, 0.4, 0.8))
    assert np.allclose(rgba[..., :3], (0.2, 0.4, 0.8), atol=1e-3)

    # one rainbow cycle per beat: points a whole beat apart share a colour, half a beat differs
    rgba = draw(gpu, 256, 256, a=carrier("lines", 20.0), b=carrier("lines", 25.0), mode="a", palette=1, cycles=1)
    row = rgba[128, :, :3]
    assert np.allclose(row[128], row[228], atol=0.02)
    assert np.abs(row[128] - row[178]).max() > 0.5


# Morphs: whatever changes live, the picture moves there in small steps and lands exactly.
MORPHS = {
    "pattern": dict(a=carrier("lines", 20.0), mode="a", morph=("a", carrier("circles", 20.0))),
    "count": dict(a=carrier("radial", count=12), mode="a", morph=("a", carrier("radial", count=13))),
    "pattern of B, in moire": dict(a=carrier("circles", 16.0), b=carrier("circles", 16.0, x=0.2), mode="moire",
                                   morph=("b", carrier("square_grid", 16.0))),
    "mode": dict(a=carrier("circles", 16.0), b=carrier("circles", 16.0, x=0.2), mode="difference",
                 morph=("mode", "moire")),
    "into warp": dict(a=carrier("circles", 16.0), b=carrier("spiral", 40.0, count=3), mode="over", depth=0.6,
                      morph=("mode", "warp")),
    "style": dict(a=carrier("lines", 40.0, weight=0.2), mode="a", soft=0.5, morph=("style", "glow")),
    "palette": dict(a=carrier("lines", 20.0), b=carrier("lines", 25.0), mode="over", morph=("palette", (1, 2))),
    "background": dict(a=carrier("circles"), mode="a", morph=("bg", "black")),
}


@pytest.mark.parametrize("name", MORPHS)
def test_a_morph_moves_in_small_steps(gpu, name):
    frames = [draw(gpu, 160, 160, t=t, **MORPHS[name]) for t in np.linspace(0, 1, 26)]
    whole = np.abs(frames[-1] - frames[0]).mean()
    steps = [np.abs(f1 - f0).mean() for f0, f1 in zip(frames, frames[1:])]
    assert whole > 0.05                      # a real change...
    assert max(steps) < 0.25 * whole         # ...that no single 4% step does a quarter of


def test_a_pattern_morph_starts_and_lands_exactly_on_the_apps_patterns(gpu):
    kw = dict(a=carrier("lines", 20.0), mode="a", morph=("a", carrier("circles", 20.0)))
    close(draw(gpu, 256, 256, t=0.0, **kw)[..., 3], moire_studio.render_pattern("lines", 256, 20.0, 0.5, 1, 256))
    close(draw(gpu, 256, 256, t=1.0, **kw)[..., 3], moire_studio.render_pattern("circles", 256, 20.0, 0.5, 1, 256))
