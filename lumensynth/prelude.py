"""What every module's fragment shader sees first (graph.py's docstring says what is in it): the
GLSL version, the KIND_* numbers, the host's uniforms and the wires' standard readings. Host
services that read wires (services.py: the Tracker's readback) and the previews (preview.py)
compile against it too."""
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
# Where shared shader includes are found (after a module's own folder, manifest.py): this repo's
# shaders (LumenSource.glsl, LumenKey.glsl), then Magic Moire Studio's (MoireField.glsl, shared
# with it, from the vendor/MagicMoireStudio submodule). A built app carries both in its own shaders/.
SHADERS_DIRS = (_ROOT / "shaders", _ROOT / "vendor" / "MagicMoireStudio" / "shaders")

KINDS = ("picture", "phase", "coordinates", "polarization")      # what a wire carries (manifest.py: a port's kind)

PRELUDE = "#version 330 core\n" + "".join(
    f"const int KIND_{k.upper()} = {i};\n" for i, k in enumerate(KINDS)) + """uniform vec2 resolution;
uniform float time;
uniform int seed;
uniform float beat;
uniform float bpm;
uniform int beats_per_bar;

// cos(2 pi t), t in cycles, by Taylor series after reducing to [-pi, pi] (under 1e-8): some
// drivers' cos/sin are only good to ~1e-3 (Apple's software renderer).
float lumen_cos_cycles(float t)
{
    float x = 6.28318530718 * (t - floor(t + 0.5));
    float x2 = x * x;
    float c = 1.0;
    for (int k = 10; k >= 1; k--) c = 1.0 - c * x2 / float((2 * k - 1) * (2 * k));
    return c;
}

// The kinds' standard readings, for ports that don't special-case a kind. v is the wire's
// texel; a field's alpha is its coverage, and both readings are weighted by it.
vec4 lumen_picture(vec4 v, int kind)
{
    if (kind == KIND_PHASE)              // the fringes: amplitude x (1 + cos 2 pi phase) / 2
        return vec4(vec3(v.b * (0.5 + 0.5 * lumen_cos_cycles(v.r)) * v.a), v.a);
    if (kind == KIND_COORDINATES)        // x, y (-0.5..0.5) as red, green (0..1)
        return vec4((v.rg + 0.5) * v.a, 0.0, v.a);
    if (kind == KIND_POLARIZATION)       // between crossed polarizers: sin^2(pi retardance)
        return vec4(vec3((0.5 - 0.5 * lumen_cos_cycles(v.r)) * v.a), v.a);
    return v;                            // a picture is itself
}

// Linear light (clamped to 0..1) as sRGB's encoded values: what a camera's or a sender's
// 8-bit frame holds (the Tracker keys and measures on these).
vec3 lumen_encode_srgb(vec3 c)
{
    c = clamp(c, 0.0, 1.0);
    return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}

float lumen_scalar(vec4 v, int kind)
{
    if (kind == KIND_PHASE) return v.r * v.a;                    // its first phase in cycles
    if (kind == KIND_COORDINATES) return length(v.rg) * v.a;     // distance from the centre
    if (kind == KIND_POLARIZATION) return v.r * v.a;             // retardance in waves
    return dot(v.rgb, vec3(0.2126, 0.7152, 0.0722));             // luminance (Rec.709)
}
"""


def shared_shader(name):
    """The source of a shared include from SHADERS_DIRS, for a host service that compiles against
    the definitions a module includes (key_host.py: LumenKey.glsl)."""
    for d in SHADERS_DIRS:
        if (d / name).is_file():
            return (d / name).read_text(encoding="utf-8")
    raise FileNotFoundError(f"shared shader {name!r} not found")
