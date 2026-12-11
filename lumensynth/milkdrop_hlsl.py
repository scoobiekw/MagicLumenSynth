"""A MilkDrop 2 preset's warp and composite shaders (HLSL, Direct3D 9 pixel shaders) as GLSL 330
(docs/adr/0006). The translation rewrites the text; it doesn't parse it:

- HLSL's types, intrinsics and texture reads become GLSL's, mostly through macros (lerp, frac,
  saturate, tex2D, mul...), so the shader's own text changes little;
- names that GLSL keeps for itself (texture, input, sample...) are renamed in the shader's code;
- a declaration or assignment of a float or vector from another size (HLSL's implicit
  conversion: `float3 c = tex2D(...)`, `ret = 0.5`) goes through a function that converts it;
- `shader_body { ... }` is the function the host's main() calls; `ret` (float3) is its result.
Samplers (sampler_<name>, with MilkDrop's fw_/fc_/pw_/pc_ prefixes for filtering and wrapping)
and texsize_<name> are declared by the host, from what the code reads (samplers()).

What it can't do: HLSL that GLSL refuses beyond those rewrites (a float as a condition, a scalar
swizzle, casts between matrix sizes) doesn't compile; the host then uses MilkDrop's fixed warp
or composite (milkdrop_host.py).
"""
import re

# GLSL's words that HLSL code may use as names: renamed (lumen_u_<name>) before anything else
_GLSL_ONLY = ("input output sample filter texture textureLod texelFetch smooth flat mix fract inversesqrt mod "
              "active common partition patch subroutine attribute varying buffer shared noperspective centroid "
              "layout precision lowp mediump highp invariant superp union enum namespace using class template "
              "typedef goto sizeof cast external interface long short double fixed unsigned inline noinline "
              "volatile public resource image packed dFdx dFdy fwidth trunc round roundEven isnan isinf "
              "lessThan greaterThan equal notEqual not uvec2 uvec3 uvec4 ivec2 ivec3 ivec4 bvec2 bvec3 bvec4 "
              "vec2 vec3 vec4 mat2 mat3 mat4 lumen_body").split()
_RENAME = re.compile(r"\b(" + "|".join(_GLSL_ONLY) + r")\b")

MACROS = """#define lerp(a, b, t) mix(a, b, t)
#define frac fract
#define saturate(x) clamp(x, 0.0, 1.0)
#define rsqrt inversesqrt
#define atan2(y, x) atan(y, x)
#define fmod(a, b) ((a) - (b) * trunc((a) / (b)))
#define ddx dFdx
#define ddy(x) (-dFdy(x))
#define log10(x) (log(x) * 0.4342944819)
#define tex2D(s, c) texture(s, c)
#define tex3D(s, c) texture(s, c)
#define tex2Dlod(s, c) textureLod(s, (c).xy, (c).w)
#define tex2Dbias(s, c) texture(s, (c).xy, (c).w)
#define mul(a, b) ((b) * (a))
#define sincos(x, s, c) ((s) = sin(x), (c) = cos(x))
#define M_PI 3.14159265359
#define M_PI_2 6.28318530718
#define M_INV_PI_2 0.159154943091895
"""
CONVERT = """float lumen_float(float x) { return x; }
float lumen_float(vec2 x) { return x.x; }
float lumen_float(vec3 x) { return x.x; }
float lumen_float(vec4 x) { return x.x; }
vec2 lumen_vec2(float x) { return vec2(x); }
vec2 lumen_vec2(vec2 x) { return x; }
vec2 lumen_vec2(vec3 x) { return x.xy; }
vec2 lumen_vec2(vec4 x) { return x.xy; }
vec3 lumen_vec3(float x) { return vec3(x); }
vec3 lumen_vec3(vec3 x) { return x; }
vec3 lumen_vec3(vec4 x) { return x.xyz; }
vec4 lumen_vec4(float x) { return vec4(x); }
vec4 lumen_vec4(vec4 x) { return x; }
"""

# MilkDrop's texture names the host makes (others are images found beside the preset)
NOISE = ("noise_lq", "noise_lq_lite", "noise_mq", "noise_hq")
NOISE_VOLUME = ("noisevol_lq", "noisevol_hq")
BUILT_IN = ("main", "blur1", "blur2", "blur3", "source", *NOISE, *NOISE_VOLUME)
_SAMPLER = re.compile(r"\bsampler_(?:(fw|fc|pw|pc)_)?([A-Za-z0-9_]+)\b")
_TEXSIZE = re.compile(r"\btexsize_([A-Za-z0-9_]+)\b")


class HlslError(ValueError):
    """A shader with no shader_body."""


def _body(text):
    """`text` with `shader_body` as a function, or HlslError."""
    m = re.search(r"\bshader_body\b", text)
    if m is None:
        raise HlslError("no shader_body")
    return text[:m.start()] + "void lumen_body()" + text[m.end():]


def _top_level_comma(expr):
    depth = 0
    for ch in expr:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            return True
    return False


_TYPES = {"float": "lumen_float", "vec2": "lumen_vec2", "vec3": "lumen_vec3", "vec4": "lumen_vec4"}
_DECLARATION = re.compile(r"(?:^|(?<=[;{}(]))(?P<pre>\s*)(?P<const>const\s+)?(?P<type>float|vec[234])\s+(?P<name>[A-Za-z_]\w*)"
                          r"\s*=\s*(?P<expr>[^;{}]+);")
_ASSIGNMENT = re.compile(r"(?:^|(?<=[;{}]))(?P<pre>\s*)(?P<name>[A-Za-z_]\w*)\s*=(?!=)\s*(?P<expr>[^;{}]+);")


def _conversions(code):
    """Declarations and plain assignments of floats and vectors through lumen_<type>() (CONVERT),
    as HLSL converts between sizes by itself."""
    typed = {"ret": "vec3"}

    def declare(m):
        typed[m["name"]] = m["type"]
        if m["const"] or _top_level_comma(m["expr"]) or "for" in m["pre"]:
            return m.group()
        return f"{m['pre']}{m['type']} {m['name']} = {_TYPES[m['type']]}({m['expr'].strip()});"

    code = _DECLARATION.sub(declare, code)
    for m in re.finditer(r"\b(float|vec[234])\s+([A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s*;", code):
        for name in m[2].split(","):
            typed.setdefault(name.strip(), m[1])

    def assign(m):
        t = typed.get(m["name"])
        if t is None or _top_level_comma(m["expr"]) or m["expr"].lstrip().startswith(_TYPES[t] + "("):
            return m.group()
        return f"{m['pre']}{m['name']} = {_TYPES[t]}({m['expr'].strip()});"

    return _ASSIGNMENT.sub(assign, code)


def translate(text):
    """The shader `text` (a preset's warp_ or comp_ lines joined, without their backquotes) as
    GLSL code to follow the host's declarations: its functions and `void lumen_body()`. Raises
    HlslError for one without a shader_body."""
    code = _RENAME.sub(r"lumen_u_\1", text)
    code = _body(code)
    code = re.sub(r"\bstatic\s+const\b", "const", code)
    code = re.sub(r"\bstatic\b", "", code)
    code = re.sub(r"\bfloat([1-4])x([1-4])\b", lambda m: f"mat{m[1]}" if m[1] == m[2] else f"mat{m[1]}x{m[2]}", code)
    code = re.sub(r"\b(?:float|half|double)([2-4])\b", r"vec\1", code)
    code = re.sub(r"\b(?:half|double)\b", "float", code)
    code = re.sub(r"\bint([2-4])\b", r"ivec\1", code)
    code = re.sub(r"\bbool([2-4])\b", r"bvec\1", code)
    code = re.sub(r"\bfloat1\b", "float", code)
    # what the host declares: samplers and texsize_ (the preset declares them too, as HLSL wants)
    code = re.sub(r"(?m)^\s*(?:uniform\s+)?(?:sampler|sampler2D|sampler3D|lumen_u_texture)\s+sampler_\w+\s*(?::[^;]*)?;", "", code)
    code = re.sub(r"(?m)^\s*(?:uniform\s+)?vec4\s+texsize_\w+\s*;", "", code)
    code = re.sub(r"(?<![\w.])(\d+\.\d*|\.\d+)[hH]\b", r"\1", code)     # 1.0h: a half literal
    return _conversions(code)


def samplers(code):
    """The samplers `code` reads: {uniform name: (texture name, filter, wrap)}; filter "linear" or
    "nearest", wrap "repeat", "clamp" or None (the preset's own: sampler_main's). main, blur1..3
    are always there (GetPixel, GetBlur1... read them)."""
    out = {"sampler_main": ("main", "linear", None)}
    for b in ("blur1", "blur2", "blur3"):
        out[f"sampler_{b}"] = (b, "linear", "clamp")
    for m in _SAMPLER.finditer(code):
        prefix, name = m[1], m[2]
        filt = "nearest" if prefix in ("pw", "pc") else "linear"
        wrap = {"fw": "repeat", "pw": "repeat", "fc": "clamp", "pc": "clamp"}.get(prefix)
        if wrap is None and name != "main":
            wrap = "repeat" if name in NOISE or name in NOISE_VOLUME or name not in BUILT_IN else "clamp"
        out.setdefault(m.group(), (name, filt, wrap))
    return out


def texsizes(code):
    """The texsize_<name> uniforms `code` reads: [name]."""
    return list(dict.fromkeys(m[1] for m in _TEXSIZE.finditer(code)))
