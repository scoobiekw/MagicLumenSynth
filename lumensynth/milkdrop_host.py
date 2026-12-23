"""The MilkDrop renderer (docs/adr/0006): a preset (milkdrop_sources.py) drawn as MilkDrop 2 draws
one, by the host service "milkdrop" (MilkService) before the module's pass, each frame:

  1. the audio: bass, mid and treb from the audio input's low, mid and high bands (audio.py),
     each relative to its own long-term average as MilkDrop computes it (1 is normal, and 1
     with no audio input); _att the same, damped. The waves read the input's waveform. The
     input is the Audio In its `audio_in` parameter names, else the patch's first Audio In,
     else the Audio settings' device (audio/*), as before Audio In (listens_to, Following);
  2. the per-frame equations (once, on the first frame, the per-frame init), from the base
     values (the module's parameters), with time, fps, frame, the audio and q1..q32;
  3. the warp: the last frame drawn through a mesh (MESH) whose every point runs the per-pixel
     equations (on the GPU) and moves by MilkDrop's zoom, stretch, warp, rotation and
     translation; the warp shader, or MilkDrop's fixed warp (times decay);
  4. over it: motion vectors, custom shapes, custom waves, the default wave, the darkened
     centre, the borders, and the picture wired to Picture in (source_mix);
  5. the blurs (GetBlur1..3), where the shaders read them;
  6. the composite: the composite shader, or MilkDrop's fixed one (echo, gamma, brighten,
     darken, solarize, invert), into the module's result (shader_host.RESULT decodes it).

Coordinates are MilkDrop's (Direct3D's): a texture's v and the per-pixel y run down from the top,
a wave's and a shape's y up from the bottom. The frames the preset keeps are stored top row
first, so its shaders read them with their own coordinates; only the result is turned over.
Its frames are 8 bits a channel, as MilkDrop's: a decay below 1 settles on a floor, as it does.
Time is as a shader's (shader_host.py): the `speed` rate parameter's position since the first frame.
Half size is as a shader's too (scoobiekw/MagicLumenSynth#876): the frames, the result and the blurs
are at the size the module's pass draws at (Graph.pass_size), which the preset sees as its
texsize and pixelsx, pixelsy, so its 1 px lines and dots are of that smaller frame; Picture in is
the wire made smaller. Switching it makes the frames again, black: the feedback starts again, and
the code's variables, the frame count and time go on.
A preset whose code can't run raises once (the graph shows the error) and does nothing after; a
warp or composite shader that doesn't compile is replaced by MilkDrop's fixed one (logged).
"""
import functools
import logging
import math
import random
from pathlib import Path

import moderngl
import numpy as np
from PIL import Image

from . import milkdrop_eel
from . import milkdrop_hlsl
from .audio_host import AudioInService
from .audio_host import prefix as audio_prefix
from .milkdrop_controls import gained
from .milkdrop_controls import respeed
from .milkdrop_controls import speeds
from .milkdrop_controls import wave_override
from .milkdrop_textures import find_image
from .prelude import PRELUDE

log = logging.getLogger("lumensynth.shaders")

MESH = (48, 36)                     # the warp mesh's cells across and down (MilkDrop's default)
WAVE_POINTS = 576                   # samples a frame's waveform holds (MilkDrop's)
SPECTRUM_POINTS = 512
AUDIO_WAVE = "audio/wave"           # the audio input's waveform (measurements.Snapshot.samples)
AUDIO_BANDS = ("audio/low", "audio/mid", "audio/high")
SHAPE_INSTANCES = 1024
MOTION = ("zoom", "zoomexp", "rot", "warp", "cx", "cy", "dx", "dy", "sx", "sy")
READ_ONLY = ("time", "fps", "frame", "progress", "bass", "mid", "treb", "bass_att", "mid_att", "treb_att", "vol",
             "vol_att", "meshx", "meshy", "pixelsx", "pixelsy", "aspectx", "aspecty")
QS = tuple(f"q{n}" for n in range(1, 33))
TS = tuple(f"t{n}" for n in range(1, 9))
ROTATIONS = tuple(f"rot_{k}{n}" for k in ("s", "d", "f", "vf", "uf", "rand") for n in range(1, 5))
POINT_FEEDS = ("sample", "value1", "value2")    # what a custom wave's per-point code is given, each point
WAVE_OUT = ("x", "y", "r", "g", "b", "a")       # and what it gives back
VECTOR_POINTS = 64                  # a wave of this many points or more runs its per-point code as arrays (fewer: point by point is quicker)
MESH_UNIFORMS = tuple((f"u_{k}", k) for k in (*MOTION, *READ_ONLY, *QS))
ROAM = ((0.3, 1.3, 5.0, 20.0), (0.005, 0.008, 0.013, 0.022))

# ---------------------------------------------------------------------------- the shaders
STORED_VERTEX = """#version 330 core
in vec2 in_pos;
in vec4 in_color;
in vec2 in_uv;
uniform vec2 lumen_offset;
uniform float lumen_point;
out vec4 lumen_color;
out vec2 lumen_uv;
void main()
{
    gl_Position = vec4(in_pos.x + lumen_offset.x, -(in_pos.y + lumen_offset.y), 0.0, 1.0);
    gl_PointSize = lumen_point;
    lumen_color = in_color;
    lumen_uv = in_uv;
}
"""
DRAW_FRAGMENT = """#version 330 core
in vec4 lumen_color;
in vec2 lumen_uv;
uniform sampler2D lumen_texture;
uniform int lumen_textured;
layout(location = 0) out vec4 lumen_out;
void main()
{
    lumen_out = lumen_textured == 1 ? texture(lumen_texture, lumen_uv) * lumen_color : lumen_color;
}
"""
FULL_VERTEX = """#version 330 core
out vec2 lumen_uv;
uniform int lumen_flip;
void main()
{
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2) * 2.0 - 1.0;
    gl_Position = vec4(p, 0.0, 1.0);
    lumen_uv = vec2(p.x * 0.5 + 0.5, lumen_flip == 1 ? 0.5 - p.y * 0.5 : p.y * 0.5 + 0.5);
}
"""
BLUR_FRAGMENT = """#version 330 core
in vec2 lumen_uv;
uniform sampler2D lumen_texture;
uniform vec2 lumen_step;
layout(location = 0) out vec4 lumen_out;
void main()
{
    vec4 c = texture(lumen_texture, lumen_uv) * 0.2270270270;
    c += (texture(lumen_texture, lumen_uv + lumen_step * 1.3846153846) +
          texture(lumen_texture, lumen_uv - lumen_step * 1.3846153846)) * 0.3162162162;
    c += (texture(lumen_texture, lumen_uv + lumen_step * 3.2307692308) +
          texture(lumen_texture, lumen_uv - lumen_step * 3.2307692308)) * 0.0702702703;
    lumen_out = c;
}
"""
# the wire into Picture in as sRGB with straight alpha (as shader_host's CONVERT), top row first
CONVERT = PRELUDE + """uniform sampler2D wire;
uniform int wire_kind;
out vec4 converted;
void main()
{
    ivec2 at = ivec2(gl_FragCoord.x, textureSize(wire, 0).y - 1 - int(gl_FragCoord.y));
    vec4 v = lumen_picture(texelFetch(wire, at, 0), wire_kind);
    float a = clamp(v.a, 0.0, 1.0);
    converted = vec4(lumen_encode_srgb(a > 0.0 ? v.rgb / a : vec3(0.0)), a);
}
"""
CONVERT_VERTEX = """#version 330 core
void main()
{
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

HEADER = """#version 330 core
uniform vec4 texsize;
uniform vec4 aspect;
uniform float time;
uniform float fps;
uniform float frame;
uniform float progress;
uniform float bass;
uniform float mid;
uniform float treb;
uniform float vol;
uniform float bass_att;
uniform float mid_att;
uniform float treb_att;
uniform float vol_att;
uniform float decay;
uniform vec4 rand_frame;
uniform vec4 rand_preset;
uniform vec4 roam_cos;
uniform vec4 roam_sin;
uniform vec4 slow_roam_cos;
uniform vec4 slow_roam_sin;
uniform vec4 _qa;
uniform vec4 _qb;
uniform vec4 _qc;
uniform vec4 _qd;
uniform vec4 _qe;
uniform vec4 _qf;
uniform vec4 _qg;
uniform vec4 _qh;
""" + "".join(f"#define q{n + 1} _q{'abcdefgh'[n // 4]}.{'xyzw'[n % 4]}\n" for n in range(32)) + "".join(
    f"uniform mat4x3 {r};\n" for r in ROTATIONS) + milkdrop_hlsl.MACROS + """#define lum(x) (dot(x, vec3(0.32, 0.49, 0.29)))
#define GetMain(c) (texture(sampler_main, c).xyz)
#define GetPixel(c) (texture(sampler_main, c).xyz)
#define GetBlur1(c) (texture(sampler_blur1, c).xyz)
#define GetBlur2(c) (texture(sampler_blur2, c).xyz)
#define GetBlur3(c) (texture(sampler_blur3, c).xyz)
"""
GLOBALS = """vec2 uv;
vec2 uv_orig;
float rad;
float ang;
vec3 ret;
vec3 hue_shader;
"""
WARP_DEFAULT = """void lumen_body()
{
    ret = texture(sampler_main, uv).xyz * decay;
}
"""
COMP_DEFAULT = """uniform vec4 lumen_echo;        // alpha, zoom, orientation, gamma
uniform vec4 lumen_filters;     // brighten, darken, solarize, invert
uniform float lumen_fshader;
void lumen_body()
{
    vec3 c = texture(sampler_main, uv).xyz;
    if (lumen_echo.x > 0.0) {
        vec2 e = (uv - 0.5) / max(lumen_echo.y, 0.001) + 0.5;
        int o = int(lumen_echo.z) % 4;
        if (o == 1 || o == 3) e.x = 1.0 - e.x;
        if (o == 2 || o == 3) e.y = 1.0 - e.y;
        c = mix(c, texture(sampler_main, e).xyz, clamp(lumen_echo.x, 0.0, 1.0));
    }
    c = clamp(c * max(lumen_echo.w, 0.0), 0.0, 1.0);
    c = mix(c, c * hue_shader, clamp(lumen_fshader, 0.0, 1.0));
    if (lumen_filters.x > 0.0) c = 1.0 - (1.0 - c) * (1.0 - c);
    if (lumen_filters.y > 0.0) c = c * c;
    if (lumen_filters.z > 0.0) c = clamp(c * (1.0 - c) * 4.0, 0.0, 1.0);
    if (lumen_filters.w > 0.0) c = 1.0 - c;
    ret = c;
}
"""
WARP_MAIN = """in vec2 lumen_uv;
in vec2 lumen_uv_orig;
in float lumen_rad;
in float lumen_ang;
layout(location = 0) out vec4 lumen_out;
void main()
{
    uv = lumen_uv;
    uv_orig = lumen_uv_orig;
    rad = lumen_rad;
    ang = lumen_ang;
    hue_shader = vec3(1.0);
    ret = vec3(0.0);
    lumen_body();
    lumen_out = vec4(clamp(ret, 0.0, 1.0), 1.0);
}
"""
COMP_MAIN = """in vec2 lumen_uv;
uniform vec3 lumen_hue[4];
layout(location = 0) out vec4 lumen_out;
void main()
{
    uv = lumen_uv;
    uv_orig = lumen_uv;
    vec2 p = (uv - 0.5) * 2.0 * aspect.xy;
    rad = length(p);
    ang = atan(-p.y, p.x);
    hue_shader = mix(mix(lumen_hue[0], lumen_hue[1], uv.x), mix(lumen_hue[2], lumen_hue[3], uv.x), uv.y);
    ret = vec3(0.0);
    lumen_body();
    lumen_out = vec4(clamp(ret, 0.0, 1.0), 1.0);
}
"""
MESH_VERTEX = """#version 330 core
in vec2 in_pos;
uniform vec2 lumen_aspect;
uniform float lumen_seed;
uniform vec4 lumen_warp;        // warp time, 1/warp scale, (unused) x2
uniform vec4 lumen_warp_f;
uniform vec3 lumen_respeed_a;   // speeds - 1 (0: as the preset has it) of zoom, rotation and warp
uniform vec3 lumen_respeed_b;   // and of horizontal and vertical motion and stretch (respeed)
out vec2 lumen_uv;
out vec2 lumen_uv_orig;
out float lumen_rad;
out float lumen_ang;
""" + milkdrop_eel.GLSL_HELPERS + """
void main()
{
    vec2 p = in_pos;
    float fx = p.x * lumen_aspect.x, fy = p.y * lumen_aspect.y;
    float md_x = p.x * 0.5 * lumen_aspect.x + 0.5;
    float md_y = -p.y * 0.5 * lumen_aspect.y + 0.5;
    float md_rad = sqrt(fx * fx + fy * fy);
    float md_ang = atan(fy, fx);
    lumen_rad = md_rad;
    lumen_ang = md_ang;
%(locals)s
%(code)s
%(respeed)s
    float zoom2 = lumen_pow(md_zoom, lumen_pow(md_zoomexp, md_rad * 2.0 - 1.0));
    float inv = zoom2 != 0.0 ? 1.0 / zoom2 : 0.0;
    float u = p.x * lumen_aspect.x * 0.5 * inv + 0.5;
    float v = -p.y * lumen_aspect.y * 0.5 * inv + 0.5;
    u = lumen_div(u - md_cx, md_sx) + md_cx;
    v = lumen_div(v - md_cy, md_sy) + md_cy;
    if (md_warp != 0.0) {
        float t = lumen_warp.x, s = lumen_warp.y;
        vec4 f = lumen_warp_f;
        u += md_warp * 0.0035 * sin(t * 0.333 + s * (p.x * f.x - p.y * f.w));
        v += md_warp * 0.0035 * cos(t * 0.375 - s * (p.x * f.z + p.y * f.y));
        u += md_warp * 0.0035 * cos(t * 0.753 - s * (p.x * f.y - p.y * f.z));
        v += md_warp * 0.0035 * sin(t * 0.825 + s * (p.x * f.x + p.y * f.w));
    }
    float u2 = u - md_cx, v2 = v - md_cy;
    float c = cos(md_rot), sn = sin(md_rot);
    u = u2 * c - v2 * sn + md_cx;
    v = u2 * sn + v2 * c + md_cy;
    u -= md_dx;
    v -= md_dy;
    u = (u - 0.5) / lumen_aspect.x + 0.5;
    v = (v - 0.5) / lumen_aspect.y + 0.5;
    lumen_uv = vec2(u, v);
    lumen_uv_orig = vec2(p.x * 0.5 + 0.5, -p.y * 0.5 + 0.5);
    gl_Position = vec4(p.x, -p.y, 0.0, 1.0);
}
"""


# what the per-pixel code changed of the motion, at the speeds' pace too (respeed): a power of
# its change for zoom and stretch (both above 0, as respeed's), a multiple for the rest. The code starts from the per-frame
# values, already at those speeds (u_<name>).
RESPEED_PIXEL = """    if (lumen_respeed_a.x != 0.0 && u_zoom > 0.0 && md_zoom > 0.0) md_zoom = u_zoom * pow(md_zoom / u_zoom, 1.0 + lumen_respeed_a.x);
    if (lumen_respeed_a.y != 0.0) md_rot = u_rot + (md_rot - u_rot) * (1.0 + lumen_respeed_a.y);
    if (lumen_respeed_a.z != 0.0) md_warp = u_warp + (md_warp - u_warp) * (1.0 + lumen_respeed_a.z);
    if (lumen_respeed_b.x != 0.0) md_dx = u_dx + (md_dx - u_dx) * (1.0 + lumen_respeed_b.x);
    if (lumen_respeed_b.y != 0.0) md_dy = u_dy + (md_dy - u_dy) * (1.0 + lumen_respeed_b.y);
    if (lumen_respeed_b.z != 0.0 && u_sx > 0.0 && md_sx > 0.0) md_sx = u_sx * pow(md_sx / u_sx, 1.0 + lumen_respeed_b.z);
    if (lumen_respeed_b.z != 0.0 && u_sy > 0.0 && md_sy > 0.0) md_sy = u_sy * pow(md_sy / u_sy, 1.0 + lumen_respeed_b.z);
"""


def aspect(size):
    """MilkDrop's aspect correction for a canvas (w, h): (aspect x, aspect y), the long side 1."""
    w, h = size
    return (w / h if h > w else 1.0, h / w if w > h else 1.0)


def mesh_vertex(preset):
    """The warp mesh's vertex shader for a preset: its per-pixel code compiled in (milkdrop_eel)."""
    code = preset.per_pixel
    names = set(milkdrop_eel.names(code)) | set(MOTION)
    local = []
    for n in sorted(names - {"x", "y", "rad", "ang"}):
        if n in MOTION or n in READ_ONLY or n in QS:
            local.append(f"    float md_{n} = u_{n};")
        else:
            local.append(f"    float md_{n} = 0.0;")
    uniforms = "".join(f"uniform float u_{n};\n" for n in sorted(names - {"x", "y", "rad", "ang"})
                       if n in MOTION or n in READ_ONLY or n in QS)
    body = milkdrop_eel.glsl(code, "md_") if code is not None else ""
    return MESH_VERTEX.replace("out vec2 lumen_uv;\n", uniforms + "out vec2 lumen_uv;\n", 1) % {
        "locals": "\n".join(local), "code": body, "respeed": RESPEED_PIXEL if code is not None else ""}


def fragment(code, main):
    """A warp or composite fragment shader: the host's declarations, the samplers and texsizes
    `code` reads (milkdrop_hlsl.samplers), `code` itself, and `main`."""
    decl = []
    for uniform, (name, _, _) in milkdrop_hlsl.samplers(code).items():
        kind = "sampler3D" if name in milkdrop_hlsl.NOISE_VOLUME else "sampler2D"
        decl.append(f"uniform {kind} {uniform};\n")
    decl += [f"uniform vec4 texsize_{n};\n" for n in milkdrop_hlsl.texsizes(code)]
    return HEADER + "".join(decl) + milkdrop_hlsl.CONVERT + GLOBALS + code + "\n" + main


# ------------------------------------------------------------------------------ textures
def _noise(rng, shape, zoom):
    """MilkDrop's noise textures: RGBA8 white noise, smoothed `zoom` times (interpolated)."""
    small = [max(1, s // zoom) for s in shape]
    data = rng.integers(0, 256, size=(*small, 4), dtype=np.uint8).astype(np.float32)
    for axis, n in enumerate(shape):
        if small[axis] == n:
            continue
        pos = np.arange(n) / zoom
        i0 = np.floor(pos).astype(int) % small[axis]
        i1 = (i0 + 1) % small[axis]
        f = (pos - np.floor(pos)).reshape([-1 if a == axis else 1 for a in range(len(shape))] + [1])
        f = f * f * (3 - 2 * f)
        data = np.take(data, i0, axis=axis) * (1 - f) + np.take(data, i1, axis=axis) * f
    return np.clip(data + 0.5, 0, 255).astype(np.uint8)


NOISE_SPECS = {"noise_lq": ((256, 256), 1), "noise_lq_lite": ((32, 32), 1), "noise_mq": ((256, 256), 4),
               "noise_hq": ((256, 256), 8), "noisevol_lq": ((32, 32, 32), 1), "noisevol_hq": ((32, 32, 32), 4)}


# ------------------------------------------------------------------------------- the audio
class Following:
    """A Measurements snapshot as a preset reads it: the audio input's names (audio/low, ...,
    audio/wave) read an Audio In's (<prefix>/low, ...) when it follows one (prefix not "audio")."""

    def __init__(self, measures, prefix="audio"):
        self._measures, self._prefix = measures, prefix

    def _name(self, name):
        if self._prefix != "audio" and name.startswith("audio/"):
            return self._prefix + name[len("audio"):]
        return name

    def value(self, name):
        return self._measures.value(self._name(name))

    def samples(self, name):
        return self._measures.samples(self._name(name)) if hasattr(self._measures, "samples") else None

    def __contains__(self, name):
        return self._name(name) in self._measures


class Audio:
    """bass, mid and treb (and _att) from the audio input's bands, as MilkDrop computes them:
    each relative to its long-term average, so 1 is normal; 1 with no audio."""

    def __init__(self):
        self.avg = [0.0, 0.0, 0.0]
        self.long = [0.0, 0.0, 0.0]
        self.frames = 0

    def update(self, measures, dt, response=1.0):
        """{bass, mid, treb, bass_att, mid_att, treb_att, vol, vol_att} for this frame."""
        imm = []
        for name in AUDIO_BANDS:
            v = measures.value(name) if name in measures else None
            imm.append(None if v is None else 10.0 ** (3.0 * (min(max(v, 0.0), 1.0) - 1.0)))
        fps = 1.0 / dt if dt > 0 else 30.0
        out = {}
        for n, key in enumerate(("bass", "mid", "treb")):
            if imm[n] is None:
                out[key] = out[key + "_att"] = 1.0
                continue
            x = imm[n]
            rate = (0.2 if x > self.avg[n] else 0.5) ** (30.0 / fps)
            self.avg[n] = self.avg[n] * rate + x * (1 - rate)
            rate2 = (0.9 if self.frames < 50 else 0.992) ** (30.0 / fps)
            self.long[n] = self.long[n] * rate2 + x * (1 - rate2)
            if abs(self.long[n]) < 0.001:
                rel, att = 1.0, 1.0
            else:
                rel, att = x / self.long[n], self.avg[n] / self.long[n]
            out[key] = 1.0 + (rel - 1.0) * response
            out[key + "_att"] = 1.0 + (att - 1.0) * response
        self.frames += 1
        out["vol"] = (out["bass"] + out["mid"] + out["treb"]) / 3
        out["vol_att"] = (out["bass_att"] + out["mid_att"] + out["treb_att"]) / 3
        return out


@functools.lru_cache(maxsize=64)
def _smoothing(s):
    """y[i] = x[i] (1 - s) + y[i - 1] s, as a convolution's kernel; None for s 0."""
    if s <= 0:
        return None
    return (1 - s) * s ** np.arange(int(math.log(1e-4) / math.log(s)) + 1)


def wave_data(measures, scale=1.0, smoothing=0.0):
    """The waveform as two channels (left, right: the right is the left read 24 samples later, as
    the audio input's waveform is its left channel alone), WAVE_POINTS + 64 samples each, scaled and
    smoothed; zeros with no audio."""
    samples = measures.samples(AUDIO_WAVE) if hasattr(measures, "samples") else None
    n = WAVE_POINTS + 64
    if samples is None or len(samples) < n + 24:
        left = right = np.zeros(n, np.float32)
    else:
        samples = np.asarray(samples, np.float32)
        left, right = samples[-n:], samples[-n - 24:-24]
    out = []
    kernel = _smoothing(min(max(smoothing, 0.0), 0.99))
    for ch in (left, right):
        ch = ch * scale
        if kernel is not None:
            ch = np.convolve(np.concatenate([np.full(len(kernel) - 1, ch[0]), ch]), kernel, "valid")
        out.append(ch.astype(np.float32))
    return out


def spectrum_data(measures):
    """The waveform's spectrum: SPECTRUM_POINTS magnitudes, about 0..1; zeros with no audio."""
    samples = measures.samples(AUDIO_WAVE) if hasattr(measures, "samples") else None
    if samples is None or len(samples) < 2 * SPECTRUM_POINTS:
        return np.zeros(SPECTRUM_POINTS, np.float32)
    window = np.asarray(samples[-2 * SPECTRUM_POINTS:], np.float32) * np.hanning(2 * SPECTRUM_POINTS)
    return (np.abs(np.fft.rfft(window))[:SPECTRUM_POINTS] / (SPECTRUM_POINTS / 4)).astype(np.float32)


# ------------------------------------------------------------------------------ the waves
def default_wave(values, left, right, size):
    """MilkDrop's default wave (wave_mode 0..7) as ([points (x, y) in -1..1, y up], alpha,
    whether it is dots). Modes follow MilkDrop 2's descriptions."""
    ax, ay = aspect(size)
    mode = int(values["wave_mode"]) % 8
    t = values["time"]
    m = values["wave_mystery"]
    px, py = values["wave_x"] * 2 - 1, values["wave_y"] * 2 - 1
    alpha = values["wave_a"]
    n = 256
    i = np.arange(n)
    L, R = left, right
    if mode == 0:
        r = 0.5 + 0.4 * R[i] + m
        a = i / n * 2 * math.pi + t * 0.2
        pts = np.stack([r * np.cos(a) * ay + px, r * np.sin(a) * ax + py], 1)
        pts = np.concatenate([pts, pts[:1]])
    elif mode == 1:
        r = 0.53 + 0.43 * R[i] + m
        a = L[i + 32] * math.pi * 0.5 + t * 2.3
        pts = np.stack([r * np.cos(a) * ay + px, r * np.sin(a) * ax + py], 1)
    elif mode in (2, 3):
        pts = np.stack([R[i] * ay + px, L[i + 32] * ax + py], 1)
        if mode == 3:
            alpha *= values["treb"] * values["treb"]
    elif mode == 4:
        x = -1 + 2 * i / (n - 1)
        pts = np.stack([x, L[i] * 0.47 + py], 1)
    elif mode == 5:
        c, s = math.cos(t * 0.3), math.sin(t * 0.3)
        x0 = R[i] * L[i + 32] + L[i] * R[i + 32]
        y0 = R[i] * R[i] - L[i + 32] * L[i + 32]
        pts = np.stack([(x0 * c - y0 * s) * ay + px, (x0 * s + y0 * c) * ax + py], 1)
    else:
        a = m * math.pi * 0.5
        d = np.array([math.cos(a), math.sin(a)])
        perp = np.array([-d[1], d[0]])
        along = (-1 + 2 * i / (n - 1))[:, None] * 1.5
        base = np.array([px, py]) + along * d
        if mode == 6:
            pts = base + perp * (L[i] * 0.25)[:, None]
        else:
            off = 0.25 + values["wave_y"] * 0.25
            pts = np.concatenate([base + perp * (off + L[i] * 0.2)[:, None], [[np.nan, np.nan]],
                                  base - perp * (off - R[i] * 0.2)[:, None]])
    if values["wave_modbyvolume"]:
        lo, hi = values["wave_modstart"], values["wave_modend"]
        alpha *= min(max((values["vol"] - lo) / (hi - lo), 0.0), 1.0) if hi != lo else 1.0
    return pts.astype(np.float32), min(max(alpha, 0.0), 1.0), bool(values["wave_usedots"])


def wave_colour(values, prefix="wave_"):
    rgb = [min(max(values[prefix + c], 0.0), 1.0) for c in "rgb"]
    if values.get("wave_brighten") and prefix == "wave_":
        top = max(rgb)
        if top > 0:
            rgb = [c / top for c in rgb]
    return rgb


class MilkService:
    """Draws an instance's preset (manifest.shader: milkdrop_sources.MilkShader) before its pass;
    see the module docstring."""
    watched = False

    def __init__(self, graph):
        self.graph, self.ctx = graph, graph.ctx
        self.instance = None
        self.failed = None
        self.ready = False
        self.programs = {}
        self.textures = {}              # name -> texture (noise, images)
        self.samplers = {}
        self.size = None                # what the frames, result and blurs are made for: its pass's size
        self.frames = []                # the two frames, [front, back]: (texture, fbo)
        self.result = self.result_fbo = None
        self.blurs = []                 # [(texture, fbo, temp texture, temp fbo)] x3
        self.converted = self.converted_fbo = None
        self.fallbacks = []             # what fell back to MilkDrop's fixed shaders, and why
        self.members = {}               # program -> {uniform name: its Uniform} (`name in program` walks them all)
        self.sampler_lists = {}         # shader code -> its samplers (milkdrop_hlsl.samplers)
        self.waves = {}                 # this frame's wave_data, by (scale, smoothing)
        self.reset()
        self.first_unit, self.bound = 0, 0

    def listens_to(self, params):
        """What its Measurements' names start with (Following): its `audio_in` parameter's Audio In
        by name (or id), else the patch's first Audio In; "audio" (the Audio settings') when the
        patch has none (scoobiekw/MagicLumenSynth#384)."""
        want = str(params.get("audio_in", "") or "").strip()
        ins = [i for i in self.graph.instances.values() if any(isinstance(s, AudioInService) for s in i.services)]
        chosen = next((i for i in ins if want and want in (i.name, i.id)), None) or (ins[0] if ins else None)
        return audio_prefix(chosen.name) if chosen is not None else "audio"

    def reset(self):
        """After the warm-up: as if it hadn't run (frame 0, no time, init code to run)."""
        for tex, fbo in self.frames:
            fbo.clear(0.0, 0.0, 0.0, 1.0)
        self.frame = 0
        self.origin = self.last_time = None
        self.frame_vars = None          # the per-frame code's variables, kept between frames
        self.q_init = {}
        self.wave_vars, self.wave_t = {}, {}
        self.shape_vars, self.shape_t = {}, {}
        self.megabuf, self.gmegabuf = {}, {}
        self.audio = Audio()

    # -------------------------------------------------------------------------- set-up
    def _find_instance(self):
        if self.instance is None:
            self.instance = next(i for i in self.graph.instances.values() if self in i.services)
        return self.instance

    def _setup(self, inst):
        ctx, shader = self.ctx, inst.manifest.shader
        preset = shader.preset
        self.rng = random.Random(inst.seed)
        self.rand_preset = tuple(self.rng.random() for _ in range(4))
        extra = (*MOTION, *READ_ONLY, *QS)
        self.run_init = milkdrop_eel.python(preset.init, QS)
        self.run_frame = milkdrop_eel.python(preset.per_frame, extra)
        # a wave's per-point code and a shape's per-instance code run over a whole wave (all its
        # instances) at once where they can (milkdrop_eel.vector), else point by point
        self.run_waves = [(w, milkdrop_eel.python(w.init, TS), milkdrop_eel.python(w.per_frame, ("r", "g", "b", "a", "samples")),
                           milkdrop_eel.python_loop(w.per_point, WAVE_OUT),
                           milkdrop_eel.vector(w.per_point, POINT_FEEDS, WAVE_OUT)) for w in preset.waves]
        self.run_shapes = [(s, milkdrop_eel.python(s.init, TS), milkdrop_eel.python(s.per_frame, tuple(s.values)),
                            milkdrop_eel.vector(s.per_frame, ("instance",), tuple(s.values),
                                                resets={*s.values, *READ_ONLY, *QS, *TS, "num_inst"}))
                           for s in preset.shapes]
        self.black = ctx.texture((1, 1), 4, dtype="f1", data=bytes(4))
        self.black3d = ctx.texture3d((1, 1, 1), 4, dtype="f1", data=bytes(4))
        p = self.programs
        p["draw"] = self.graph.program(vertex_shader=STORED_VERTEX, fragment_shader=DRAW_FRAGMENT)
        p["blur"] = self.graph.program(vertex_shader=FULL_VERTEX, fragment_shader=BLUR_FRAGMENT)
        p["convert"] = self.graph.program(vertex_shader=CONVERT_VERTEX, fragment_shader=CONVERT)
        self.draw_vbo = ctx.buffer(reserve=8 * 4 * 4096, dynamic=True)
        self.draw_vao = ctx.vertex_array(p["draw"], [(self.draw_vbo, "2f 4f 2f", "in_pos", "in_color", "in_uv")])
        self.empty_vaos = {k: ctx.vertex_array(p[k], []) for k in ("blur", "convert")}
        self.warp_code = self._program("warp", preset.warp, WARP_DEFAULT, WARP_MAIN, mesh_vertex(preset))
        self.comp_code = self._program("comp", preset.comp, COMP_DEFAULT, COMP_MAIN, FULL_VERTEX)
        mx, my = MESH
        xs, ys = np.meshgrid(np.linspace(-1, 1, mx + 1), np.linspace(1, -1, my + 1))
        grid = np.stack([xs.ravel(), ys.ravel()], 1).astype("f4")
        idx = []
        for j in range(my):
            for i in range(mx):
                a = j * (mx + 1) + i
                idx += [a, a + 1, a + mx + 1, a + 1, a + mx + 2, a + mx + 1]
        self.mesh_vbo = ctx.buffer(grid.tobytes())
        self.mesh_ibo = ctx.buffer(np.array(idx, "i4").tobytes())
        self.mesh_vao = ctx.vertex_array(p["warp"], [(self.mesh_vbo, "2f", "in_pos")], self.mesh_ibo)
        self.comp_vao = ctx.vertex_array(p["comp"], [])
        self.uses_blur = any("GetBlur" in c or "sampler_blur" in c for c in (self.warp_code, self.comp_code))
        self.ready = True

    def _targets(self, size):
        """The frames (black), the result and the blurs at `size`, in place of any it had (and of
        Picture in's converted copy, which _source makes again)."""
        ctx = self.ctx
        had = [obj for tex, fbo in self.frames for obj in (fbo, tex)] + [obj for b in self.blurs for obj in b]
        for obj in (*had, self.result_fbo, self.result, self.converted_fbo, self.converted):
            if obj is not None:
                obj.release()
        self.frames, self.blurs, self.converted, self.converted_fbo = [], [], None, None
        for _ in range(2):
            tex = ctx.texture(size, 4, dtype="f1")
            fbo = ctx.framebuffer(color_attachments=[tex])
            fbo.clear(0.0, 0.0, 0.0, 1.0)
            self.frames.append((tex, fbo))
        self.result = ctx.texture(size, 4, dtype="f1")
        self.result_fbo = ctx.framebuffer(color_attachments=[self.result])
        w, h = size
        for k in (2, 4, 8):
            bs = (max(1, w // k), max(1, h // k))
            t1, t2 = ctx.texture(bs, 4, dtype="f1"), ctx.texture(bs, 4, dtype="f1")
            self.blurs.append((t1, ctx.framebuffer(color_attachments=[t1]), t2, ctx.framebuffer(color_attachments=[t2])))
        self.size = tuple(size)

    def _program(self, key, hlsl, default, main, vertex):
        """Compile the warp or composite: the preset's shader translated, else MilkDrop's fixed one.
        Returns the code it compiled."""
        if hlsl:
            try:
                code = milkdrop_hlsl.translate(hlsl)
                self.programs[key] = self.graph.program(vertex_shader=vertex, fragment_shader=fragment(code, main))
                return code
            except (milkdrop_hlsl.HlslError, moderngl.Error) as e:
                why = str(e).strip().splitlines()
                self.fallbacks.append((key, why[0] if why else "it didn't compile"))
                log.warning("%s: its %s shader didn't translate, MilkDrop's fixed one runs instead: %s",
                            self.instance.manifest.name if self.instance else "a preset", key, e)
        try:
            self.programs[key] = self.graph.program(vertex_shader=vertex, fragment_shader=fragment(default, main))
        except moderngl.Error as e:
            raise moderngl.Error(f"the {'per-pixel code' if key == 'warp' else key} didn't compile: {e}") from None
        return default

    def _sampler(self, filter_, wrap):
        key = (filter_, wrap)
        if key not in self.samplers:
            f = moderngl.NEAREST if filter_ == "nearest" else moderngl.LINEAR
            r = wrap == "repeat"
            self.samplers[key] = self.ctx.sampler(filter=(f, f), repeat_x=r, repeat_y=r, repeat_z=r)
        return self.samplers[key]

    def _texture(self, name):
        """A texture a shader reads by name (noise, an image found beside the preset); black if none."""
        if name in self.textures:
            return self.textures[name]
        tex = None
        if name in NOISE_SPECS:
            shape, zoom = NOISE_SPECS[name]
            data = _noise(np.random.default_rng(len(name) * 7919 + zoom), shape, zoom)
            if len(shape) == 3:
                tex = self.ctx.texture3d(shape, 4, data.tobytes(), dtype="f1")
            else:
                tex = self.ctx.texture(shape, 4, data.tobytes(), dtype="f1")
        else:
            shader = self.instance.manifest.shader
            dirs = []
            if shader.folder:                   # its folder, then each above it, up to the MilkDrop folder
                here = Path(shader.folder)
                roots = {Path(d).resolve() for d in shader.dirs}
                while True:
                    dirs.append(here)
                    if here.resolve() in roots or here.parent == here:
                        break
                    here = here.parent
            dirs += [d for d in shader.dirs if d]
            path = find_image(name, dirs)
            if path is not None:
                try:
                    with Image.open(path) as im:
                        im = im.convert("RGBA")
                        tex = self.ctx.texture(im.size, 4, im.tobytes())
                except Exception as e:                      # an image that can't be read reads black
                    log.info("%s: can't read %s: %s", self.instance.manifest.name, path, e)
            if tex is None:
                tex = self.black
        self.textures[name] = tex
        return tex

    # -------------------------------------------------------------------------- each frame
    def uniforms(self, params, unit):
        if self.failed is not None:
            return {}
        inst = self._find_instance()
        try:
            if not self.ready:
                self._setup(inst)
            self._frame(inst, params, unit + 1)
        except Exception as e:
            self.failed = str(e)
            self.first_unit = unit
            self.after(inst, params, False)
            raise
        self.result.use(unit)
        self._sampler("linear", "clamp").use(unit)
        self.first_unit, self.bound = unit, max(self.bound, unit + 1)
        return {"shader_result": unit, "shader_opaque": 1}

    def _frame(self, inst, params, unit):
        preset = inst.manifest.shader.preset
        size = self.graph.pass_size(inst)           # half the canvas's at half size: what the preset sees as its frame
        if size != self.size:
            self._targets(size)
        position = float(params.get("speed", 0.0))
        if self.origin is None:
            self.origin = position
        now = position - self.origin
        dt = 0.0 if self.last_time is None else now - self.last_time
        self.last_time = now
        measures = Following(inst.values.measures, self.listens_to(params))
        self.waves = {}                 # this frame's wave_data, by (scale, smoothing)
        sound = gained(self.audio.update(measures, abs(dt) if dt else 1 / 30, float(params.get("audio", 1.0))), params)
        ax, ay = aspect(size)
        ro = {"time": now, "fps": min(max(1.0 / abs(dt), 1.0), 240.0) if dt else 30.0, "frame": float(self.frame),
              "progress": (now / 60.0) % 1.0, "meshx": float(MESH[0]), "meshy": float(MESH[1]),
              "pixelsx": float(size[0]), "pixelsy": float(size[1]), "aspectx": 1 / ax, "aspecty": 1 / ay, **sound}
        # the per-frame code
        base = dict(preset.values)
        for k in base:
            if k in params:
                base[k] = float(params[k])
        if self.frame_vars is None:
            self.frame_vars = {**base, **ro}
            self.run_init(self.frame_vars, self.megabuf, self.gmegabuf, self.rng)
            self.q_init = {q: self.frame_vars.get(q, 0.0) for q in QS}
            for w, init, *_ in self.run_waves:
                v = {**w.values, **ro, **self.q_init}
                init(v, self.megabuf, self.gmegabuf, self.rng)
                self.wave_vars[w.index], self.wave_t[w.index] = v, {t: v.get(t, 0.0) for t in TS}
            for s, init, *_ in self.run_shapes:
                v = {**s.values, **ro, **self.q_init, "instance": 0.0}
                init(v, self.megabuf, self.gmegabuf, self.rng)
                self.shape_vars[s.index], self.shape_t[s.index] = v, {t: v.get(t, 0.0) for t in TS}
        fv = self.frame_vars
        fv.update(base)
        fv.update(ro)
        fv.update(self.q_init)
        self.run_frame(fv, self.megabuf, self.gmegabuf, self.rng)
        wave_override(respeed(fv, params), params)
        for k in fv:
            v = fv[k]
            if not math.isfinite(v):
                fv[k] = 0.0
        qs = {q: fv.get(q, 0.0) for q in QS}

        ctx = self.ctx
        (prev, _), (new, new_fbo) = self.frames
        wrap = "repeat" if fv.get("wrap", 1.0) else "clamp"
        self.bound = max(self.bound, unit)
        # the warp
        prog = self.programs["warp"]
        warp_time = now * fv.get("warpanimspeed", 1.0)
        scale = fv.get("warpscale", 1.0)
        f = (11.68 + 4.0 * math.cos(warp_time * 1.413 + 10), 8.77 + 3.0 * math.cos(warp_time * 1.113 + 7),
             10.54 + 3.0 * math.cos(warp_time * 1.233 + 3), 11.49 + 4.0 * math.cos(warp_time * 0.933 + 5))
        fast, faster = speeds(params)
        values = {"lumen_aspect": (ax, ay), "lumen_seed": self.rng.random(), "lumen_warp_f": f,
                  "lumen_warp": (warp_time, 1.0 / scale if scale else 0.0, 0.0, 0.0),
                  "lumen_respeed_a": tuple(s - 1.0 for s in fast), "lumen_respeed_b": tuple(s - 1.0 for s in faster)}
        members = self._members(prog)
        for uniform, k in MESH_UNIFORMS:
            if uniform in members:
                values[uniform] = fv.get(k, 0.0)
        self._shader_values(prog, values, fv, qs, now, size, ax, ay)
        self._bind(prog, self.warp_code, prev, wrap, unit)
        new_fbo.use()
        self.mesh_vao.render(moderngl.TRIANGLES)
        # what is drawn over it
        ctx.enable(moderngl.BLEND)
        ctx.enable(moderngl.PROGRAM_POINT_SIZE)
        try:
            self._motion_vectors(fv, size)
            self._shapes(fv, qs, ro, prev, unit)
            self._custom_waves(fv, qs, ro, measures)
            self._default_wave(fv, measures, size)
            self._centre_and_borders(fv, size)
            self._source(inst, params, unit)
        finally:
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            ctx.disable(moderngl.BLEND)
            ctx.disable(moderngl.PROGRAM_POINT_SIZE)
        if self.uses_blur:
            self._blur(new, unit)
        # the composite
        prog = self.programs["comp"]
        hue = []
        for corner in range(4):
            c = [0.6 + 0.3 * math.sin(now * 1.287 + 13 * corner + 5 * k) for k in range(3)]
            top = max(c)
            hue.append(tuple(x / top for x in c))
        values = {"lumen_flip": 1, "lumen_hue": hue,
                  "lumen_echo": (fv.get("echo_alpha", 0.0), fv.get("echo_zoom", 1.0), fv.get("echo_orient", 0.0),
                                 fv.get("gamma", 1.0)),
                  "lumen_filters": tuple(fv.get(k, 0.0) for k in ("brighten", "darken", "solarize", "invert")),
                  "lumen_fshader": fv.get("fshader", 0.0)}
        self._shader_values(prog, values, fv, qs, now, size, ax, ay)
        self._bind(prog, self.comp_code, new, wrap, unit)
        self.result_fbo.use()
        self.comp_vao.render(moderngl.TRIANGLES, vertices=3)
        self.frames.reverse()
        self.frame += 1

    def _members(self, prog):
        """{name: Uniform} of `prog`'s uniforms, read once (`name in prog` walks every one)."""
        members = self.members.get(prog)
        if members is None:
            members = self.members[prog] = {name: prog[name] for name in prog}
        return members

    def _shader_values(self, prog, values, fv, qs, now, size, ax, ay):
        """Set `values` and the shared uniforms (HEADER) `prog` has. Every one it has is set each
        frame: a program is shared with any other instance compiling the same code (graph.program)."""
        members = self._members(prog)
        w, h = size
        rand_frame = tuple(self.rng.random() for _ in range(4))     # drawn whether read or not: rand() follows
        shared = {"texsize": lambda: (float(w), float(h), 1.0 / w, 1.0 / h), "aspect": lambda: (ax, ay, 1 / ax, 1 / ay),
                  "rand_frame": lambda: rand_frame, "rand_preset": lambda: self.rand_preset,
                  "roam_cos": lambda: tuple(math.cos(now * k) for k in ROAM[0]),
                  "roam_sin": lambda: tuple(math.sin(now * k) for k in ROAM[0]),
                  "slow_roam_cos": lambda: tuple(math.cos(now * k) for k in ROAM[1]),
                  "slow_roam_sin": lambda: tuple(math.sin(now * k) for k in ROAM[1]),
                  "decay": lambda: fv.get("decay", 0.98)}
        for name, v in values.items():
            if name in members:
                members[name].value = v
        for name, make in shared.items():
            if name in members:
                members[name].value = make()
        for k in READ_ONLY:
            if k in members:
                members[k].value = fv.get(k, 0.0)
        for n in range(8):
            name = f"_q{'abcdefgh'[n]}"
            if name in members:
                members[name].value = tuple(qs[f"q{4 * n + k + 1}"] for k in range(4))
        for n, r in enumerate(ROTATIONS):
            if r in members:
                a = now * (0.1 + 0.05 * (n % 4)) + n
                c, s = math.cos(a), math.sin(a)
                members[r].value = (c, -s, 0.0, s, c, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0)

    def _bind(self, prog, code, main, wrap, unit):
        """Bind the textures `code`'s samplers read (main: `main`) from `unit` on."""
        u = unit
        members = self._members(prog)
        samplers = self.sampler_lists.get(code)
        if samplers is None:
            samplers = self.sampler_lists[code] = list(milkdrop_hlsl.samplers(code).items())
        blurs = {f"blur{n + 1}": b[0] for n, b in enumerate(self.blurs)}
        for uniform, (name, filt, w) in samplers:
            if uniform not in members:
                continue
            if name == "main":
                tex = main
            elif name in blurs:
                tex = blurs[name]
            elif name == "source":
                tex = self.converted or self.black
            else:
                tex = self._texture(name)
            if name in milkdrop_hlsl.NOISE_VOLUME and tex is self.black:
                tex = self.black3d
            tex.use(u)
            self._sampler(filt, w or wrap).use(u)
            members[uniform].value = u
            if f"texsize_{name}" in members:
                members[f"texsize_{name}"].value = (float(tex.size[0]), float(tex.size[1]), 1 / tex.size[0], 1 / tex.size[1])
            u += 1
        self.bound = max(self.bound, u)

    # ------------------------------------------------------------------------- drawing
    def _draw(self, data, mode, additive=False, thick=False, point=1.0, texture=None):
        """Draw vertices (x, y in -1..1 y up, r, g, b, a, u, v) into the new frame."""
        data = np.ascontiguousarray(data, "f4")
        if not len(data):
            return
        if data.nbytes > self.draw_vbo.size:
            self.draw_vbo.orphan(data.nbytes)
        self.draw_vbo.write(data)
        self.ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE) if additive else (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
        prog = self.programs["draw"]
        prog["lumen_point"].value = point
        prog["lumen_textured"].value = int(texture is not None)
        if texture is not None:
            texture.use(self.bound)
            self._sampler("linear", "repeat").use(self.bound)
            prog["lumen_texture"].value = self.bound
            self.bound += 1
        w, h = self.size
        offsets = [(0.0, 0.0)]
        if thick:
            offsets += [(2.0 / w, 0.0), (0.0, 2.0 / h), (2.0 / w, 2.0 / h)]
        self.frames[1][1].use()
        for off in offsets:
            prog["lumen_offset"].value = off
            self.draw_vao.render(mode, vertices=len(data))

    def _strip(self, pts, colours):
        """A line strip as line segments' vertices; NaN points break it into strips."""
        pts = np.asarray(pts, "f4")
        out = np.zeros((len(pts) - 1, 2, 8), "f4")
        out[:, 0, :2], out[:, 1, :2] = pts[:-1], pts[1:]
        cols = np.asarray(colours, "f4")
        if cols.ndim == 1:
            out[:, :, 2:6] = cols
        else:
            out[:, 0, 2:6], out[:, 1, 2:6] = cols[:-1], cols[1:]
        ok = ~np.isnan(pts).any(axis=1)
        keep = ok[:-1] & ok[1:]
        return (out if keep.all() else out[keep]).reshape(-1, 8)

    def _wave_data(self, measures, scale, smoothing):
        """wave_data, worked out once a frame for each scale and smoothing (its callers don't change it)."""
        key = (scale, smoothing)
        if key not in self.waves:
            self.waves[key] = wave_data(measures, scale, smoothing)
        return self.waves[key]

    def _default_wave(self, fv, measures, size):
        left, right = self._wave_data(measures, fv.get("wave_scale", 1.0), fv.get("wave_smoothing", 0.0))
        pts, alpha, dots = default_wave(fv, left, right, size)
        if alpha <= 0.001:
            return
        colour = (*wave_colour(fv), alpha)
        thick = bool(fv.get("wave_thick", 0.0))
        if dots:
            ok = pts[~np.isnan(pts).any(axis=1)]
            data = np.concatenate([ok, np.tile(np.array([*colour, 0, 0], "f4"), (len(ok), 1))], 1)
            self._draw(data, moderngl.POINTS, bool(fv.get("wave_additive")), thick, 2.0 if thick else 1.0)
        else:
            self._draw(self._strip(pts, colour), moderngl.LINES, bool(fv.get("wave_additive")), thick)

    def _custom_waves(self, fv, qs, ro, measures):
        spectrum = None
        for w, _, per_frame, per_point, vector in self.run_waves:
            v = self.wave_vars[w.index]
            v.update(w.values)
            v.update(ro)
            v.update(qs)
            v.update(self.wave_t[w.index])
            per_frame(v, self.megabuf, self.gmegabuf, self.rng)
            n = int(min(max(v.get("samples", 512.0), 0), 512))
            if n < 2:
                continue
            scale, smooth = w.values["scaling"], w.values["smoothing"]
            if w.values["spectrum"]:
                if spectrum is None:
                    spectrum = spectrum_data(measures)
                ch1 = ch2 = spectrum * scale
            else:
                ch1, ch2 = self._wave_data(measures, scale, smooth)
            sep = int(min(max(w.values["sep"], 0), len(ch1) - 2))
            idx = np.linspace(0, len(ch1) - 1 - sep, n).astype(int)
            columns = (np.arange(n) / (n - 1), ch1[idx].astype(np.float64),
                       ch2[np.minimum(idx + sep, len(ch2) - 1)].astype(np.float64))
            if vector is not None and n >= VECTOR_POINTS:
                got = vector(v, columns, n).astype("f4")
            else:
                points = list(zip(*(c.tolist() for c in columns)))
                got = np.array(per_point(v, points, self.megabuf, self.gmegabuf, self.rng), "f4")
            got = np.nan_to_num(got)
            pts = np.stack([got[:, 0] * 2 - 1, got[:, 1] * 2 - 1], 1)
            colours = np.clip(got[:, 2:6], 0, 1)
            thick = bool(w.values["thick"])
            if w.values["usedots"]:
                data = np.concatenate([pts, colours, np.zeros((len(pts), 2), "f4")], 1)
                self._draw(data, moderngl.POINTS, bool(w.values["additive"]), thick, 2.0 if thick else 1.0)
            else:
                self._draw(self._strip(pts, colours), moderngl.LINES, bool(w.values["additive"]), thick)

    def _shapes(self, fv, qs, ro, prev, unit):
        ax, ay = aspect(self.size)
        for s, _, per_frame, vector in self.run_shapes:
            v = self.shape_vars[s.index]
            count = int(min(max(s.values["num_inst"], 1), SHAPE_INSTANCES))
            keys = tuple(s.values)
            if vector is not None:                              # every instance at once
                v.update(s.values)
                v.update(ro)
                v.update(qs)
                v.update(self.shape_t[s.index])
                v["num_inst"] = float(count)
                got = vector(v, (np.arange(count, dtype=np.float64),), count)
            else:                                               # one by one
                got = np.empty((count, len(keys)))
                for n in range(count):
                    v.update(s.values)
                    v.update(ro)
                    v.update(qs)
                    v.update(self.shape_t[s.index])
                    v["instance"] = float(n)
                    v["num_inst"] = float(count)
                    per_frame(v, self.megabuf, self.gmegabuf, self.rng)
                    got[n] = [v.get(k, 0.0) for k in keys]
            with np.errstate(all="ignore"):
                self._shape_instances(dict(zip(keys, np.where(np.isfinite(got), got, 0.0).T)), count, ax, ay, prev)

    def _shape_instances(self, g, count, ax, ay, prev):
        """Draw a shape's instances: g {name: array of each instance's value}, finite."""
        sides = np.clip(g["sides"], 3, 100).astype(int)
        first = np.cumsum(sides) - sides                        # each instance's first edge
        inst = np.repeat(np.arange(count), sides)               # each edge's instance
        j = np.arange(len(inst)) - first[inst]                  # and its number in it
        n, cx, cy = sides[inst], (g["x"] * 2 - 1)[inst], (g["y"] * 2 - 1)[inst]
        rad, ang, tex_ang = g["rad"][inst], g["ang"][inst], g["tex_ang"][inst]
        zoom = np.where(g["tex_zoom"] != 0, g["tex_zoom"], 1.0)[inst]
        ends = []
        for k in (j, j + 1):                                    # each edge's two ends
            a = k / n * 2 * math.pi + ang + math.pi * 0.25
            ends.append((cx + rad * np.cos(a) * ay, cy + rad * np.sin(a) * ax,
                         0.5 + 0.5 * np.cos(a + tex_ang) / zoom * ay, 0.5 - 0.5 * np.sin(a + tex_ang) / zoom))
        (x0, y0, u0, v0), (x1, y1, u1, v1) = ends
        edges = len(inst)
        tris = np.empty((edges, 3, 8))
        tris[:, 0, 0], tris[:, 0, 1], tris[:, 0, 6:8] = cx, cy, 0.5
        tris[:, 0, 2:6] = np.stack([g[k] for k in ("r", "g", "b", "a")], 1)[inst]
        outer = np.stack([g[k] for k in ("r2", "g2", "b2", "a2")], 1)[inst]
        tris[:, 1, 0], tris[:, 1, 1], tris[:, 1, 2:6], tris[:, 1, 6], tris[:, 1, 7] = x0, y0, outer, u0, v0
        tris[:, 2, 0], tris[:, 2, 1], tris[:, 2, 2:6], tris[:, 2, 6], tris[:, 2, 7] = x1, y1, outer, u1, v1
        lines = np.zeros((edges, 2, 8))
        lines[:, 0, 0], lines[:, 0, 1], lines[:, 1, 0], lines[:, 1, 1] = x0, y0, x1, y1
        lines[:, :, 2:6] = np.stack([g[k] for k in ("border_r", "border_g", "border_b", "border_a")], 1)[inst][:, None]
        textured, additive, thick = g["textured"] != 0, g["additive"] != 0, g["thick"] != 0
        # instances grouped by how they are drawn, the groups in the order first met, as MilkDrop draws them
        filled = (g["a"] > 0) | (g["a2"] > 0)
        for t, add in dict.fromkeys(zip(textured[filled].tolist(), additive[filled].tolist())):
            mine = (filled & (textured == t) & (additive == add))[inst]
            data = np.clip(tris[mine].reshape(-1, 8).astype("f4"), -1e6, 1e6)
            data[:, 2:6] = np.clip(data[:, 2:6], 0, 1)
            self._draw(data, moderngl.TRIANGLES, add, texture=prev if t else None)
        bordered = g["border_a"] > 0
        for add, th in dict.fromkeys(zip(additive[bordered].tolist(), thick[bordered].tolist())):
            mine = (bordered & (additive == add) & (thick == th))[inst]
            data = lines[mine].reshape(-1, 8).astype("f4")
            data[:, 2:6] = np.clip(data[:, 2:6], 0, 1)
            self._draw(data, moderngl.LINES, add, th)

    def _motion_vectors(self, fv, size):
        a = fv.get("mv_a", 0.0)
        if a <= 0.001:
            return
        nx, ny = int(min(max(fv.get("mv_x", 0), 0), 64)), int(min(max(fv.get("mv_y", 0), 0), 48))
        if not nx or not ny:
            return
        ax, ay = aspect(size)
        zoom, rot = fv.get("zoom", 1.0) or 1.0, fv.get("rot", 0.0)
        cx, cy, dx, dy = fv.get("cx", 0.5), fv.get("cy", 0.5), fv.get("dx", 0.0), fv.get("dy", 0.0)
        colour = [min(max(fv.get(k, 0.0), 0.0), 1.0) for k in ("mv_r", "mv_g", "mv_b")] + [min(a, 1.0)]
        u = ((np.arange(nx) + 0.25) / nx + fv.get("mv_dx", 0.0))[None, :].repeat(ny, 0).ravel()
        v = ((np.arange(ny) + 0.25) / ny + fv.get("mv_dy", 0.0))[:, None].repeat(nx, 1).ravel()
        keep = (0 <= u) & (u <= 1) & (0 <= v) & (v <= 1)
        u, v = u[keep], v[keep]
        su, sv = (u - 0.5) * ax / zoom + 0.5, (v - 0.5) * ay / zoom + 0.5
        su, sv = su - cx, sv - cy
        c, s = math.cos(rot), math.sin(rot)
        su, sv = su * c - sv * s + cx - dx, su * s + sv * c + cy - dy
        su, sv = (su - 0.5) / ax + 0.5, (sv - 0.5) / ay + 0.5
        length = fv.get("mv_l", 0.9)
        eu, ev = u + (su - u) * length, v + (sv - v) * length
        eu = np.where((np.abs(eu - u) < 0.5 / size[0]) & (np.abs(ev - v) < 0.5 / size[1]), eu + 1.0 / size[0], eu)  # still: a dot
        lines = np.zeros((len(u), 2, 8))
        lines[:, 0, 0], lines[:, 0, 1], lines[:, 1, 0], lines[:, 1, 1] = u * 2 - 1, 1 - v * 2, eu * 2 - 1, 1 - ev * 2
        lines[:, :, 2:6] = colour
        self._draw(lines.reshape(-1, 8).astype("f4"), moderngl.LINES)

    def _centre_and_borders(self, fv, size):
        ax, ay = aspect(size)
        if fv.get("darken_center", 0.0):
            r = 0.05
            dark, clear = [0, 0, 0, 3 / 32], [0, 0, 0, 0]
            corners = [(r * ay, 0), (0, r * ax), (-r * ay, 0), (0, -r * ax)]
            tris = []
            for k in range(4):
                a, b = corners[k], corners[(k + 1) % 4]
                tris += [[0, 0, *dark, 0, 0], [*a, *clear, 0, 0], [*b, *clear, 0, 0]]
            self._draw(np.array(tris, "f4"), moderngl.TRIANGLES)
        inset = 0.0
        for prefix in ("ob_", "ib_"):
            t = min(max(fv.get(prefix + "size", 0.0), 0.0), 0.5)
            col = [min(max(fv.get(prefix + k, 0.0), 0.0), 1.0) for k in "rgba"]
            if t > 0 and col[3] > 0:
                o, i = 1 - inset * 2, 1 - (inset + t) * 2
                quads = [(-o, -o, o, -i), (-o, i, o, o), (-o, -i, -i, i), (i, -i, o, i)]
                tris = []
                for x0, y0, x1, y1 in quads:
                    p = [(x0, y0), (x1, y0), (x1, y1), (x0, y0), (x1, y1), (x0, y1)]
                    tris += [[x, y, *col, 0, 0] for x, y in p]
                self._draw(np.array(tris, "f4"), moderngl.TRIANGLES)
            inset += t

    def _source(self, inst, params, unit):
        """The picture wired to Picture in: converted (sRGB, straight, top row first), and drawn
        into the frame by source_mix."""
        wire = self.graph.pass_input(inst, "source")       # at the frames' size: CONVERT reads it texel for texel
        if wire is None:
            if self.converted is not None:
                self.converted_fbo.release()
                self.converted.release()
                self.converted = self.converted_fbo = None
            return
        if self.converted is None:
            self.converted = self.ctx.texture(self.size, 4, dtype="f1")
            self.converted_fbo = self.ctx.framebuffer(color_attachments=[self.converted])
        prog = self.programs["convert"]
        wire[0].use(unit)
        self._sampler("nearest", "clamp").use(unit)
        prog["wire"].value = unit
        prog["wire_kind"].value = wire[1]
        self.ctx.disable(moderngl.BLEND)
        self.converted_fbo.use()
        self.empty_vaos["convert"].render(moderngl.TRIANGLES, vertices=3)
        self.ctx.enable(moderngl.BLEND)
        mix = float(params.get("source_mix", 0.0))
        if mix > 0:
            quad = [(-1, -1, 0, 1), (1, -1, 1, 1), (1, 1, 1, 0), (-1, -1, 0, 1), (1, 1, 1, 0), (-1, 1, 0, 0)]
            data = np.array([[x, y, 1, 1, 1, mix, u, v] for x, y, u, v in quad], "f4")
            self._draw(data, moderngl.TRIANGLES, texture=self.converted)

    def _blur(self, source, unit):
        prog, vao = self.programs["blur"], self.empty_vaos["blur"]
        prog["lumen_flip"].value = 0
        src = source
        for tex, fbo, tmp, tmp_fbo in self.blurs:
            for step, (dst_fbo, read) in enumerate(((tmp_fbo, src), (fbo, tmp))):
                read.use(unit)
                self._sampler("linear", "clamp").use(unit)
                prog["lumen_texture"].value = unit
                w, h = read.size
                prog["lumen_step"].value = (1.0 / w, 0.0) if step == 0 else (0.0, 1.0 / h)
                dst_fbo.use()
                vao.render(moderngl.TRIANGLES, vertices=3)
            src = tex

    # -------------------------------------------------------------------------- the rest
    def port_uniforms(self, inst, params, unit, index):
        return {}

    def after(self, inst, params, on_air):
        """Unbind its sampler objects: they'd override the filtering of what the next pass binds."""
        if self.samplers:
            any_sampler = next(iter(self.samplers.values()))
            for u in range(self.first_unit, self.bound):
                any_sampler.clear(u)
        self.bound = 0

    def idle(self, inst):
        pass

    def take_over(self, old):
        """A live edit: keep `old`'s frames (the feedback), its code's variables, time and audio."""
        if old.failed is None and old.ready and old.size is not None and self.graph.size == old.graph.size:
            self._find_instance()
            if not self.ready:
                self._setup(self.instance)
            if self.size != old.size:           # (it hasn't drawn yet: its frames are made on its first frame)
                self._targets(old.size)
            self.frames, old.frames = old.frames, self.frames
            for k in ("frame", "origin", "last_time", "frame_vars", "q_init", "wave_vars", "wave_t", "shape_vars",
                      "shape_t", "megabuf", "gmegabuf", "audio"):
                setattr(self, k, getattr(old, k))
            if self.frame_vars is not None and self.instance.manifest.version != old.instance.manifest.version:
                self.frame_vars = None                              # another preset's code: init again

    def release(self):
        self.graph.give_back(*self.programs.values())
        objs = [*self.samplers.values(), *self.textures.values()]
        for tex, fbo in self.frames:
            objs += [fbo, tex]
        for b in self.blurs:
            objs += list(b)
        for name in ("result_fbo", "result", "black", "black3d", "draw_vao", "draw_vbo", "mesh_vao", "mesh_vbo", "mesh_ibo",
                     "comp_vao", "converted_fbo", "converted"):
            if getattr(self, name, None) is not None:
                objs.append(getattr(self, name))
        objs += list(getattr(self, "empty_vaos", {}).values())
        seen = set()
        for obj in objs:
            if id(obj) not in seen:
                seen.add(id(obj))
                obj.release()
        self.programs, self.samplers, self.textures, self.frames, self.blurs = {}, {}, {}, [], []
        self.members, self.sampler_lists = {}, {}
        self.ready = False
