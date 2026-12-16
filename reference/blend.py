"""Colour blending shared by every renderer.

The same maths runs in three places so they always agree:
  * the browser preview (WebGL 2)       - fragment_shader(webgl=True)
  * the live Spout/Syphon output (GL)   - fragment_shader(webgl=False)
  * MOV / PNG renders (NumPy)           - blend_np()

The patterns themselves are drawn twice, and the two must agree:
  * NumPy, moire_studio.render_pattern(): MOV / PNG renders.
  * GLSL, shaders/MoireField.glsl: drawn procedurally on the GPU by the browser
    preview and the live output (this shader includes it), and by both Resolume
    plugins. One file, so the app and the plugins stay in sync. Its blendLayers() is
    this blending too, used here and by the Moire Pattern effect.
A pattern change goes in both. tests/test_resolume_shader.py compares them, and
tests/test_blend_shader.py checks this shader against blend_np(). Moire Synth's mixes,
styles, palettes and rates are its own, not the app's.

MagicLumenSynth (scoobiekw/MagicLumenSynth) uses this repo as a git submodule: its Pattern
module includes MoireField.glsl unchanged and its Mixer uses blendLayers(), and its tests
check them against moire_studio.py and blend_np(). It takes a change here when it moves the
submodule to a newer commit, so keep MoireField.glsl's functions and uniforms stable, or say
in the change what MagicLumenSynth has to follow.

Layer A is the backdrop and layer B is drawn on top. For the colour modes we use
the W3C compositing model: the blend function B(Cb, Cs) is mixed in where the
layers overlap, then the result is composited source-over.

Colours are RGBA ('#rrggbb', or '#rrggbbaa' below full alpha). A layer colour's alpha
scales its coverage before blending, so a line at 50% is drawn as a line half as opaque
would be, in every mode. The background is a colour the blended layers are laid over,
source-over: alpha 0 is a transparent output, 1 an opaque one (the old names
transparent / white / black are #00000000 / #ffffff / #000000).
"""
import math
import os
import re

import numpy as np

MODES = ["alpha", "add", "difference", "difference_inverted", "xor", "intersect"]
MODE_LABELS = {
    "alpha": "Alpha (normal)",
    "add": "Add",
    "difference": "Difference",
    "difference_inverted": "Difference inverted",
    "xor": "Mask: XOR (holes where both)",
    "intersect": "Mask: intersect (only where both)",
}
MODE_ALIASES = {"union": "alpha", "normal": "alpha", "over": "alpha", "plus": "add",
                "diff": "difference", "difference_inv": "difference_inverted", "inverted": "difference_inverted"}
# The background's old names, in their old order (OSC index 0-2, feedback), and their colours.
BACKGROUNDS = {"transparent": "#00000000", "white": "#ffffff", "black": "#000000"}

# Spiral curl (#11): which way the spiral arms bend going out from the centre, as a bend
# from -1 to 1 the spiral patterns multiply their radius term by. +1 bends them clockwise
# going out, which trails them behind a counterclockwise turn; 0 is straight (radial).
#   cw / ccw: the pattern's own winding, curled as if turning that way, whatever the spin.
#   spin: the arms trail behind the turn as LiquidTurntable's spiral's do: the edge lags
#   TRAIL_TURNS behind the centre (never more than the pattern's own winding; curl_at),
#   and the way it lags follows the spin. On a reversal they ease through
#   straight to the other side over CURL_SECONDS on an S-curve (bend_at: how far round,
#   -1..1, LiquidTurntable's follow), and the spin eases with them: the spiral slows,
#   stops as the arms straighten, and comes back the other way (spin_lag). The trail is
#   small, so the outer arms never whirl round to catch up.
CURLS = ["spin", "cw", "ccw"]
CURLED = ("spiral", "log_spiral")     # the patterns the curl bends (moire_studio.PATTERNS keys)
CURL_LABELS = {"spin": "Follow spin", "cw": "Clockwise", "ccw": "Counterclockwise"}
CURL_SECONDS = 5.0      # a whole reversal, -1 to 1
TRAIL_TURNS = 0.5       # following the spin, the frame's edge lags this far behind the centre


def curl_target(L, last=1.0):
    """Which way a layer's arms settle, -1 or 1. last: the way they were, kept when a following
    spiral stops."""
    curl, spin = L.get("curl", "spin"), float(L.get("spin", 0))
    if curl == "cw" or (curl == "spin" and spin > 0):
        return -1.0
    if curl == "ccw" or (curl == "spin" and spin < 0):
        return 1.0
    return last


def _ease(x):
    """smoothstep: 0 to 1 as x goes 0 to 1, starting and finishing slowly."""
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def bend_at(L, t=None):
    """How far round a layer's arms are at time t on the running clock, -1..1 (curl_target's
    sense). Mid-change a layer carries bend (where the change began), bend_t (when) and bend_to
    (where it is going); StateStore sets them. t None: where it settles (renders, which repeat
    a loop, don't show a passing change)."""
    to = float(L.get("bend_to", curl_target(L)))
    if t is None or "bend" not in L:
        return to
    b = float(L["bend"])
    if b == to:
        return to
    end = abs(to - b) * CURL_SECONDS / 2
    return b + (to - b) * _ease((t - float(L.get("bend_t", 0))) / end)


def curl_reach(L, ref):
    """What bend_at's +-1 is as the pattern's radius term (the bend the patterns take). 1 (the
    pattern's own winding) unless the arms follow the spin: then TRAIL_TURNS, as a share of
    the winding the pattern has out to the frame's edge (ref: the frame's long side, in the units
    of the layer's period)."""
    kind = L.get("kind")
    if L.get("curl", "spin") != "spin" or kind not in CURLED:
        return 1.0
    P, n, edge = float(L["period"]), max(1, round(float(L.get("count", 1)))), ref / 2.0
    winding = (edge / P if kind == "spiral" else math.log(edge + 1) * ref / (8 * P)) / n
    return min(1.0, TRAIL_TURNS / winding) if winding > 0 else 1.0


def curl_at(L, ref, t=None):
    """The bend a layer's pattern is drawn with at time t (None: settled), -1..1."""
    return bend_at(L, t) * curl_reach(L, ref)


def spin_lag(L, t=None):
    """Degrees a following spiral is behind angle + phase + spin * t at time t while its
    spin eases through a reversal; 0 once settled (and for renders, t None).

    It turns at spin - |spin| * (bend - bend_to), bend easing on bend_at's S-curve: the old
    way at first, still when the arms are straight, the new way once they've come round.
    The lag is that turn's shortfall, from t to the end of the change."""
    if (t is None or "bend" not in L or L.get("curl", "spin") != "spin" or L.get("kind") not in CURLED):
        return 0.0
    d = float(L["bend"]) - bend_at(L)
    if d == 0:
        return 0.0
    end = abs(d) * CURL_SECONDS / 2
    s = min(1.0, max(0.0, (t - float(L.get("bend_t", 0))) / end))
    # bend - bend_to = d * (1 - smoothstep(s)); its integral from s to 1, in seconds
    left = 0.5 - (s - s ** 3 + s ** 4 / 2)
    return abs(float(L.get("spin", 0))) * d * end * left


def layer_turn(L, t):
    """A layer's turn in degrees at time t on the running clock, as the players draw it
    (phase: what StateStore folded in so changes never jump)."""
    return float(L.get("angle", 0)) + float(L.get("phase", 0)) + float(L["spin"]) * t + spin_lag(L, t)


_HEX = re.compile(r"^#?([0-9a-fA-F]{6})([0-9a-fA-F]{2})?$")


def parse_color(v, default="#000000"):
    """'#rrggbb' / '#rrggbbaa' (with or without the #) -> normalised '#rrggbb', or '#rrggbbaa'
    when alpha is below ff (or default)."""
    m = _HEX.match(str(v).strip()) if v is not None else None
    if not m:
        return default
    alpha = (m.group(2) or "ff").lower()
    return "#" + m.group(1).lower() + ("" if alpha == "ff" else alpha)


def rgba_color(values):
    """r, g, b (, a) numbers -> a colour: 0..1, or 0..255 if any of r, g, b is above 1."""
    v = [float(x) for x in values]
    if len(v) not in (3, 4):
        return None
    if any(x > 1 for x in v[:3]):
        v = [x / 255 for x in v[:3]] + v[3:]
    return parse_color("".join(f"{round(max(0.0, min(1.0, x)) * 255):02x}" for x in v), None)


def hex_rgba(h, default="#000000"):
    """A colour as r, g, b, a in 0..1."""
    h = parse_color(h, default)
    return tuple(int((h + "ff")[i:i + 2], 16) / 255.0 for i in (1, 3, 5, 7))


def background_color(v):
    """A background: one of its old names, or a colour. Normalised, or None."""
    return BACKGROUNDS.get(str(v).strip().lower()) or parse_color(v, None)


def opaque(background):
    """True when the background hides everything behind it (renders need no alpha channel)."""
    return hex_rgba(background_color(background) or "#00000000")[3] >= 1.0


def mode_name(v):
    v = MODE_ALIASES.get(str(v).lower(), str(v).lower())
    return v if v in MODES else None


# ------------------------------------------------------------------- GLSL ---
FIELD_GLSL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shaders", "MoireField.glsl")

_BODY = """
uniform int kindA;       // index into moire_studio.PATTERNS
uniform int kindB;
uniform float periodA;   // px at this frame's scale
uniform float periodB;
uniform float dutyA;
uniform float dutyB;
uniform float countA;
uniform float countB;
uniform float zoomA;     // the pattern scaled about its centre (2 = twice as big)
uniform float zoomB;
uniform float bendA;     // spiral curl, -1..1 (curl_at)
uniform float bendB;
uniform float ref;       // the frame's long side, for patterns that depend on it (zone plate...)
uniform vec2 offA;
uniform vec2 offB;
uniform float angA;
uniform float angB;
uniform vec2 R;          // frame width, height in px
uniform int mode;        // index into MODES
uniform int hasB;
uniform vec4 colA;       // straight colour; alpha scales the layer's coverage
uniform vec4 colB;
uniform vec4 bg;         // the background, laid under everything (alpha 0: transparent)
out vec4 color;

float cover(int kind, float P, float duty, float n, float zoom, float bend, vec2 off, float ang, vec2 p) {
    vec2 d = p - off;
    float c = cos(ang), s = sin(ang);
    vec2 q = vec2(c * d.x + s * d.y, -s * d.x + c * d.y);   // undo clockwise spin
    Field f = patternField(kind, q / zoom, P, floor(n + 0.5), ref, bend);
    return shade(fieldSD(f, duty, P * zoom, 0.0), 0, 0.0);  // dots measure their edges in output px
}

void main() {
    // image coordinates: origin at frame centre, y pointing down
    vec2 p = vec2(gl_FragCoord.x, R.y - gl_FragCoord.y) - R * 0.5;
    float aa = cover(kindA, periodA, dutyA, countA, zoomA, bendA, offA, angA, p) * colA.a;
    vec4 m = vec4(colA.rgb * aa, aa);
    if (hasB == 1) m = blendLayers(colA.rgb, aa, colB.rgb, cover(kindB, periodB, dutyB, countB, zoomB, bendB, offB, angB, p) * colB.a, mode);
    float a = m.a + bg.a * (1.0 - m.a);                       // over the background
    vec3 prem = m.rgb + (1.0 - m.a) * bg.a * bg.rgb;
    color = vec4(a > 0.0 ? prem / a : vec3(0.0), a);
}
"""

VERTEX_GL = """#version 330
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""


def fragment_shader(webgl):
    """The blend shader for WebGL 2 (the preview) or desktop GL 3.3 (the live output)."""
    head = "#version 300 es\nprecision highp float;\nprecision highp int;\n" if webgl else "#version 330\n"
    with open(FIELD_GLSL, encoding="utf-8") as f:
        return head + f.read() + _BODY


def uniforms(state, layers, kinds, scale=1.0, t=None):
    """Uniform values (except offsets and angles) for the given state.

    kinds: the pattern names in order (moire_studio.PATTERNS). scale: frame px per
    output px (1 for the live output; the preview is smaller). t: the running clock,
    for a spiral curl part way through a change (None: settled, as renders draw it)."""
    A = layers[0]
    B = layers[1] if len(layers) > 1 else A
    shape = {"ref": max(float(state.get("width", 1)), float(state.get("height", 1))) * scale}
    for sfx, L in (("A", A), ("B", B)):
        shape.update({"kind" + sfx: kinds.index(L["kind"]), "period" + sfx: float(L["period"]) * scale,
                      "duty" + sfx: float(L["duty"]), "count" + sfx: float(L.get("count", 1)),
                      "zoom" + sfx: float(L.get("zoom", 1)), "bend" + sfx: curl_at(L, shape["ref"] / scale, t)})
    return {
        **shape,
        "mode": MODES.index(mode_name(state.get("mode", "alpha")) or "alpha"),
        "colA": hex_rgba(A.get("color")),
        "colB": hex_rgba(B.get("color")),
        "bg": hex_rgba(background_color(state.get("background", "transparent")) or "#00000000"),
    }


# ------------------------------------------------------------------ NumPy ---
def blend_np(aa, ab, col_a, col_b, mode, background="transparent"):
    """aa, ab: coverage arrays (0..1, ab may be None). Returns uint8 RGBA, or RGB
    when the background is opaque. Mirrors the shader exactly."""
    m = mode_name(mode) or "alpha"
    *ca, alpha_a = hex_rgba(col_a)
    *cb, alpha_b = hex_rgba(col_b)
    ca, cb = np.asarray(ca, np.float32), np.asarray(cb, np.float32)
    aa = aa.astype(np.float32)[..., None] * alpha_a
    if ab is None:
        a = aa
        prem = ca * aa
    else:
        ab = ab.astype(np.float32)[..., None] * alpha_b
        if m == "xor":
            a = aa * (1 - ab) + ab * (1 - aa)
            prem = ca * aa * (1 - ab) + cb * ab * (1 - aa)
        elif m == "intersect":
            a = aa * ab
            prem = cb * a
        else:
            bl = {"alpha": cb, "add": np.minimum(ca + cb, 1.0), "difference": np.abs(ca - cb),
                  "difference_inverted": 1.0 - np.abs(ca - cb)}[m]
            cr = (1 - aa) * cb + aa * bl
            prem = ab * cr + (1 - ab) * aa * ca
            a = ab + aa * (1 - ab)
    *bg, bg_a = hex_rgba(background_color(background) or "#00000000")
    prem = prem + (1 - a) * bg_a * np.asarray(bg, np.float32)     # over the background
    a = a + bg_a * (1 - a)
    if bg_a >= 1.0:
        return (np.clip(prem, 0, 1) * 255 + 0.5).astype(np.uint8)
    with np.errstate(invalid="ignore", divide="ignore"):
        rgb = np.where(a > 0, prem / np.maximum(a, 1e-8), 0.0)
    out = np.concatenate([np.clip(rgb, 0, 1), np.clip(a, 0, 1)], axis=-1)
    return (out * 255 + 0.5).astype(np.uint8)
