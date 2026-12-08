"""PROTOTYPE (#25): Pattern, Interference (#28 spec) and Spout Out as host modules."""
import math
from pathlib import Path

import numpy as np
import SpoutGL

from . import spectral
from .graph import Module

FIELD_GLSL = (Path(__file__).resolve().parent.parent / "resolume" / "MoireField.glsl").read_text()
PATTERNS = {"lines": 0, "circles": 2, "square_grid": 8}     # the moire_studio.PATTERNS indices

COMMON = """
#version 330 core
const int PICTURE = 0, PHASE = 1, COORDINATES = 2, POLARIZATION = 3;
uniform vec2 resolution;
float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }
"""

# ---------------------------------------------------------------- Pattern ---
# A port of the Moire Pattern plugin's main(): the pattern drawn with MoireField.glsl, but
# sized relative to the canvas (spacing in units of the longer side, #26) and writing the
# phase pair and the coordinates alongside the picture.
PATTERN_FRAG = COMMON + FIELD_GLSL + """
uniform sampler2D coordinates;
uniform int plug_coordinates;
uniform int pattern;
uniform float spacing, weight, count, rotation, zoom, flow, opacity;
uniform vec2 offset;
uniform vec3 color;
layout(location = 0) out vec4 o_picture;
layout(location = 1) out vec4 o_phase;
layout(location = 2) out vec4 o_coords;
void main()
{
    float ref = max(resolution.x, resolution.y);
    vec2 cn = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5) / ref;
    if (plug_coordinates == 1) {
        vec4 c = texelFetch(coordinates, ivec2(gl_FragCoord.xy), 0);
        if (c.a > 0.0) cn = c.xy;
    }
    vec2 d = cn * ref - offset * resolution * 0.5;
    float c = cos(rotation), s = sin(rotation);
    vec2 q = vec2(c * d.x + s * d.y, -s * d.x + c * d.y);
    float P = spacing * ref;
    Field f = patternField(pattern, q / zoom, P, floor(count + 0.5), ref, 1.0);
    float lines = shade(fieldSD(f, weight, P * zoom, flow), 0, 0.0) * opacity;
    o_picture = vec4(color * lines, lines);
    vec3 ph = f.ph - flow;
    o_phase = vec4(ph.x, f.sets > 1 ? ph.y : 0.0, 1.0, 1.0);
    o_coords = vec4(cn, 0.0, 1.0);
}
"""


def _pattern_uniforms(inst, t):
    p = inst.params
    return {
        "pattern": PATTERNS[p["pattern"]], "spacing": p["spacing"], "weight": p["weight"],
        "count": p["count"], "rotation": math.radians(p["angle"] + p["spin"] * t), "zoom": p["zoom"],
        "flow": p["flow"] * t, "opacity": p["opacity"], "offset": p["offset"], "color": p["color"],
    }


PATTERN = Module(
    id="pattern",
    inputs=["coordinates"],
    outputs=[("picture", "picture"), ("phase", "phase"), ("coordinates", "coordinates")],
    params=dict(pattern="lines", spacing=0.01, weight=0.5, count=12, angle=0.0, spin=0.0, zoom=1.0,
                flow=0.0, opacity=1.0, offset=(0.0, 0.0), color=(1.0, 1.0, 1.0)),
    fragment=PATTERN_FRAG,
    uniforms=_pattern_uniforms,
    # Prototype gap: Phase's G is "unused by 1-D patterns", but the receiver can't see that
    # from the texture; the host passes it along as wire metadata.
    wire_meta=lambda inst, port: {"pair": port == "phase" and inst.params["pattern"] == "square_grid"},
)

# ----------------------------------------------------------- Interference ---
INTERFERENCE_FRAG = COMMON + """
uniform sampler2D beam_a, beam_b, path, spectrum;
uniform int plug_beam_a, plug_beam_b, plug_path;
uniform int kind_beam_a, kind_beam_b, kind_path;
uniform int pair_beam_a, pair_beam_b;
uniform int laser;
uniform float wavelength, table_max_nm, mean_lambda;
uniform vec3 white;
uniform float coherence, balance, path_offset, tilt_angle, fringe_spacing, nm_per_cycle, path_scale, exposure;
layout(location = 0) out vec4 o_picture;
layout(location = 1) out vec4 o_phase;

struct Beam { vec3 amp; vec2 ph; float cov; bool pair; };

Beam readBeam(sampler2D t, int plugged, int kind, int pair)
{
    if (plugged == 0) return Beam(vec3(1.0), vec2(0.0), 1.0, false);
    vec4 v = texelFetch(t, ivec2(gl_FragCoord.xy), 0);
    if (kind == PHASE) return Beam(vec3(v.b), v.rg, v.a, pair == 1);
    if (kind == PICTURE) {
        vec3 straight = v.a > 0.0 ? v.rgb / v.a : vec3(0.0);
        return Beam(sqrt(max(straight, 0.0)), vec2(0.0), v.a, false);
    }
    return Beam(vec3(1.0), vec2(v.r, 0.0), v.a, false);   // standard scalar reading
}

vec3 fringe(float d)            // the light's interference colour at path difference d nm
{
    if (laser == 1) return white * cos(6.28318530718 * d / wavelength);
    float u = abs(d) / table_max_nm;              // texel centres: no blending past either end
    float n = float(textureSize(spectrum, 0).x);
    return u < 1.0 ? texture(spectrum, vec2((u * (n - 1.0) + 0.5) / n, 0.5)).rgb : vec3(0.0);
}

float sinc(float x) { return abs(x) < 1e-4 ? 1.0 : sin(x) / x; }

void main()
{
    Beam a = readBeam(beam_a, plug_beam_a, kind_beam_a, pair_beam_a);
    Beam b = readBeam(beam_b, plug_beam_b, kind_beam_b, pair_beam_b);
    float ref = max(resolution.x, resolution.y);
    vec2 cn = (vec2(gl_FragCoord.x, resolution.y - gl_FragCoord.y) - resolution * 0.5) / ref;

    float pathNm;
    if (plug_path == 0) {
        float ang = radians(tilt_angle);
        pathNm = dot(cn, vec2(cos(ang), sin(ang))) * fringe_spacing * nm_per_cycle;
    } else {
        vec4 v = texelFetch(path, ivec2(gl_FragCoord.xy), 0);
        if (kind_path == PICTURE) pathNm = luma(v.rgb) * path_scale;
        else pathNm = v.r * v.a * nm_per_cycle;
    }
    pathNm += path_offset;

    vec2 dNm = (a.ph - b.ph) * nm_per_cycle;
    dNm.x += pathNm;
    bool pair = a.pair && b.pair;

    vec3 i1 = a.amp * a.amp * a.cov * clamp(1.0 - balance, 0.0, 1.0);
    vec3 i2 = b.amp * b.amp * b.cov * clamp(1.0 + balance, 0.0, 1.0);

    // fringes per pixel -> sinc fade (pixel integration)
    float fx = length(vec2(dFdx(dNm.x), dFdy(dNm.x))) / mean_lambda;
    float vis = sinc(3.14159265 * fx);
    vec3 fr = fringe(dNm.x);
    if (pair) {
        float fy = length(vec2(dFdx(dNm.y), dFdy(dNm.y))) / mean_lambda;
        vis *= sinc(3.14159265 * fy);
        fr = fr * fringe(dNm.y) / max(white, vec3(1e-4));
    }
    float cross = coherence * vis * min(a.cov, b.cov);
    vec3 rgb = white * (i1 + i2) + 2.0 * sqrt(i1 * i2) * cross * fr;
    rgb *= 0.5 * exp2(exposure);

    // out of range: desaturate towards white, keeping luminance (and hue)
    float y = max(luma(rgb), 0.0);
    float m = min(rgb.r, min(rgb.g, rgb.b));
    if (m < 0.0) rgb = y > 0.0 ? mix(vec3(y), rgb, y / (y - m)) : vec3(0.0);

    float alpha = max(a.cov, b.cov);
    o_picture = vec4(rgb, alpha);
    float li = luma(i1 + i2);
    o_phase = vec4(dNm / nm_per_cycle, li > 0.0 ? 2.0 * sqrt(luma(i1) * luma(i2)) / li * cross : 0.0, alpha);
}
"""


def _interference_prepare(inst):
    """Host service: rebuild the 1-D spectral table when the Light changes (at most once a frame)."""
    p, st = inst.params, inst.state
    key = (p["light"], p["temperature"], p["wavelength"])
    if st.get("key") == key:
        return
    ctx = inst.graph.ctx
    if p["light"] == "white":
        rows = spectral.table(p["temperature"], 4096, 8000.0)
        white = rows[0]
    else:
        rows = np.zeros((4096, 3), np.float32)
        white = spectral.laser_white(p["wavelength"])
    rgba = np.concatenate([rows, np.ones((len(rows), 1), np.float32)], axis=1)
    if "spectrum" not in st:
        st["spectrum"] = ctx.texture((len(rows), 1), 4, dtype="f4")
        st["spectrum"].repeat_x = st["spectrum"].repeat_y = False
    st["spectrum"].write(rgba.tobytes())
    st["white"] = tuple(float(v) for v in white)
    st["key"] = key
    st["build_count"] = st.get("build_count", 0) + 1


def _interference_uniforms(inst, t):
    p, st = inst.params, inst.state
    st["spectrum"].use(3)                # units 0-2 are the inputs
    return {
        "spectrum": 3, "laser": int(p["light"] == "laser"), "wavelength": p["wavelength"],
        "table_max_nm": 8000.0, "mean_lambda": 550.0, "white": st["white"],
        "coherence": p["coherence"], "balance": p["balance"],
        "path_offset": p["path_offset"] + p["drift"] * t,      # Drift moves Path offset (host integrates)
        "tilt_angle": p["tilt_angle"], "fringe_spacing": p["fringe_spacing"],
        "nm_per_cycle": p["nm_per_cycle"], "path_scale": p["path_scale"], "exposure": p["exposure"],
    }


INTERFERENCE = Module(
    id="interference",
    inputs=["beam_a", "beam_b", "path"],
    outputs=[("picture", "picture"), ("phase", "phase")],
    params=dict(light="white", wavelength=550.0, temperature=5200.0, coherence=1.0, balance=0.0,
                path_offset=0.0, drift=0.0, tilt_angle=0.0, fringe_spacing=20.0, nm_per_cycle=550.0,
                path_scale=1000.0, exposure=0.0),
    fragment=INTERFERENCE_FRAG,
    prepare=_interference_prepare,
    uniforms=_interference_uniforms,
)

# -------------------------------------------------------------- Spout Out ---
SPOUT_FRAG = COMMON + """
uniform sampler2D picture;
uniform int plug_picture;
out vec4 o_color;
vec3 toSrgb(vec3 c) { return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
void main()
{
    vec4 v = plug_picture == 1 ? texelFetch(picture, ivec2(gl_FragCoord.xy), 0) : vec4(0.0);
    float a = clamp(v.a, 0.0, 1.0);
    vec3 straight = a > 0.0 ? clamp(v.rgb / a, 0.0, 1.0) : vec3(0.0);   // tone-map: clip
    o_color = vec4(toSrgb(straight), a);   // straight alpha, pending #37
}
"""


def _spout_after(inst):
    st = inst.state
    if not inst.params["send"]:
        return
    if "sender" not in st:
        st["sender"] = SpoutGL.SpoutSender()
        st["sender"].setSenderName(inst.params["name"])
    w, h = inst.graph.size
    st["sender"].sendTexture(inst.outputs["out"].texture.glo, 0x0DE1, w, h, True, 0)


SPOUT_OUT = Module(
    id="spout_out",
    inputs=["picture"],
    outputs=[("out", "picture")],       # not a wire: the RGBA8 frame Spout shares
    params=dict(name="LumenSynth prototype", send=True),
    fragment=SPOUT_FRAG,
    uniforms=lambda inst, t: {},
    after=_spout_after,
    output_dtype="f1",
)


def build_chain(graph, a="circles", b="lines", send=True):
    """Two Patterns -> Interference (Beam A, Beam B) -> Spout Out. Returns the instances."""
    pa = graph.add(PATTERN, "pattern1", pattern=a, spacing=0.012, angle=0.0, spin=4.0)
    pb = graph.add(PATTERN, "pattern2", pattern=b, spacing=0.011, angle=3.0, flow=0.2)
    it = graph.add(INTERFERENCE, "interference1", fringe_spacing=6.0)
    so = graph.add(SPOUT_OUT, "spout_out1", send=send)
    graph.connect(pa, "phase", it, "beam_a")
    graph.connect(pb, "phase", it, "beam_b")
    graph.connect(it, "picture", so, "picture")
    return pa, pb, it, so
