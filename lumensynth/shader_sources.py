"""Shaders as modules (#172): ISF and Shadertoy shaders read unchanged, their manifests built from
what they declare. shader_host.py runs them.

Where shaders are found (shader_dirs): the settings folder's Shaders folder (our own: a shader
added from a file or pasted lands there), then the standard ISF folders (%ProgramData%\\ISF on
Windows; /Library/Graphics/ISF and ~/Library/Graphics/ISF on macOS), subfolders included. What
they can be:
  <name>.fs        an ISF shader (its JSON header in the first comment), with <name>.vs beside
                   it if it has a vertex shader; IMPORTED images are found beside it
  <name>.json      a Shadertoy shader: its JSON export (every pass, and which channel reads
                   which buffer), or the tabs pasted from its page, as the host keeps them:
                   {"shadertoy_tabs": {"Image": code, "Buffer A": code, ..., "Common": code},
                    "name": ...}
A file that is neither is passed over (and logged); one that is but can't be read is too.

A shader's module:
  id         isf_<name> or shadertoy_<name> (lowercase, other characters as _)
  version    1.0.<crc32 of its text>: a patch pins the text it was made with, and carries that
             text (embedded / from_embedded), so it opens on another machine, or after the file
             changed, as it was
  name       its file name (Shadertoy: the shader's own name)
  about      what the shader says about itself, shown on the module: ISF's DESCRIPTION, CREDIT,
             CATEGORIES and any LICENSE; Shadertoy's name, author, description and tags; and
             what the host can't give it yet (audio, keyboard, cubemaps...). The host never
             enforces a licence: using a shader within it is the operator's business.
ISF INPUTS become ports and parameters (id = NAME, name = LABEL): image -> a Picture input
(the first is the main input; one image makes an Effect, with Mix), float -> float, bool ->
toggle, long -> choice, color -> colour (#rrggbb) plus <NAME>.alpha, event -> Trigger (true
for the frame it lands), point2D -> <NAME>.x and <NAME>.y, audio/audioFFT -> a Picture input
named as needing an audio module (it reads black until one exists). TIME is the TIME rate
parameter: a speed, 1 by default.
Shadertoy: each iChannel a pass reads from outside the shader (not a buffer) is a Picture input
iChannel<n> (iChannel0 the main input: an Effect, with Mix); iTime is the iTime rate parameter;
iMouse is iMouse.x, iMouse.y (0..1 of the canvas, from the bottom left) and iMouse.pressed.
Pasted tabs don't say what each channel reads, so each pass's channel is a choice parameter,
<pass>.iChannel<n> (image.iChannel0, buffer_a.iChannel1, ...): input (the module's iChannel<n>
port), Buffer A..D, or none; each defaults to the buffer of its letter (iChannel0: Buffer A)
where there is one, else input. A JSON export's channels are as it says.
"""
import json
import logging
import os
import re
import sys
import zlib
from pathlib import Path

from .manifest import DEFAULT_GLIDE, MIX, Manifest, ManifestError, Parameter, Port
from .shader_host import CHOICE_INPUT, CHOICE_NONE, RESULT, Channel, Input, Pass, Shader

log = logging.getLogger("lumensynth.shaders")

SHADERS_FOLDER = "Shaders"          # in the settings folder
OUTPUT = Port("picture", "picture", "Picture")
TIME_RANGE = (-4.0, 4.0)
TIME_TIP = ("The shader's time runs at this speed on the master clock: 1 is real time, 0 stops it, "
            "2 runs it twice as fast; set it per beat to keep it in step with the bar")
BUFFERS = ("Buffer A", "Buffer B", "Buffer C", "Buffer D")
TABS = ("Image", *BUFFERS, "Common")
RUN_ORDER = ("Common", *BUFFERS, "Image")      # Shadertoy's: the buffers, then Image
# A Shadertoy export's buffer output ids, by buffer (older exports give numbers)
BUFFER_IDS = {"4dXGR8": "Buffer A", "XsXGR8": "Buffer B", "4sXGR8": "Buffer C", "XdfGR8": "Buffer D",
              "257": "Buffer A", "258": "Buffer B", "259": "Buffer C", "260": "Buffer D"}
NOT_YET = {"keyboard": "the keyboard", "music": "music", "musicstream": "music", "mic": "a microphone",
           "cubemap": "a cubemap", "volume": "a volume texture"}


def standard_dirs():
    """The standard ISF folders for this platform (those that exist or not)."""
    if sys.platform == "win32":
        return [Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "ISF"]
    if sys.platform == "darwin":
        return [Path("/Library/Graphics/ISF"), Path.home() / "Library" / "Graphics" / "ISF"]
    return []


def shader_dirs(folder):
    """Where the host finds shaders: the settings folder's Shaders (when there is one), then the
    standard ISF folders."""
    return ([Path(folder) / SHADERS_FOLDER] if folder else []) + standard_dirs()


def _slug(name):
    s = re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")
    return s or "shader"


def _version(*texts):
    return f"1.0.{zlib.crc32(''.join(t or '' for t in texts).encode('utf-8'))}"


# ------------------------------------------------------------------------------------- GLSL
_VERSION_LINE = re.compile(r"^[ \t]*#[ \t]*version\b.*$", re.MULTILINE)

ISF_HELPERS = """vec4 lumen_texture2D(sampler2D s, vec2 c) { return texture(s, c); }
vec4 lumen_texture2DRect(sampler2D s, vec2 c) { return texture(s, c / vec2(textureSize(s, 0))); }
#define IMG_SIZE(i) vec2(textureSize(i, 0))
#define IMG_NORM_PIXEL(i, c) lumen_texture2D(i, c)
#define IMG_PIXEL(i, c) lumen_texture2D(i, (c) / IMG_SIZE(i))
#define IMG_THIS_NORM_PIXEL(i) lumen_texture2D(i, isf_FragNormCoord)
#define IMG_THIS_PIXEL(i) lumen_texture2D(i, isf_FragNormCoord)
#define vv_FragNormCoord isf_FragNormCoord
"""
ISF_BIAS = "vec4 lumen_texture2D(sampler2D s, vec2 c, float bias) { return texture(s, c, bias); }\n"
ISF_VERTEX_INIT = """void isf_vertShaderInit()
{
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
    isf_FragNormCoord = p;
}
#define vv_vertShaderInit isf_vertShaderInit
"""
ISF_VERTEX_MAIN = "void main()\n{\n    isf_vertShaderInit();\n}\n"
ISF_BUILTINS = """uniform float TIME;
uniform float TIMEDELTA;
uniform int FRAMEINDEX;
uniform vec4 DATE;
uniform vec2 RENDERSIZE;
uniform int PASSINDEX;
"""
ISF_UNIFORM_TYPES = {"float": "float", "bool": "bool", "long": "int", "color": "vec4", "point2D": "vec2",
                     "event": "bool", "image": "sampler2D", "audio": "sampler2D", "audioFFT": "sampler2D"}

SHADERTOY_UNIFORMS = """uniform vec3 iResolution;
uniform float iTime;
uniform float iTimeDelta;
uniform float iFrameRate;
uniform int iFrame;
uniform float iChannelTime[4];
uniform vec3 iChannelResolution[4];
uniform vec4 iMouse;
uniform vec4 iDate;
uniform float iSampleRate;
uniform sampler2D iChannel0;
uniform sampler2D iChannel1;
uniform sampler2D iChannel2;
uniform sampler2D iChannel3;
#define HW_PERFORMANCE 1
"""
SHADERTOY_MAIN = """
void main()
{
    vec4 lumen_color = vec4(0.0);
    mainImage(lumen_color, gl_FragCoord.xy);
    lumen_shadertoy_out = lumen_color;
}
"""


def _isf_glsl(code, stage):
    """ISF's (desktop GLSL 1.x) code as GLSL 330: gl_FragColor, texture2D, varying and attribute
    as 330 has them. Its text is otherwise the shader's own."""
    code = _VERSION_LINE.sub("", code)
    code = re.sub(r"\bgl_FragData\s*\[\s*0\s*\]", "isf_FragColor", code)
    code = re.sub(r"\bgl_FragColor\b", "isf_FragColor", code)
    code = re.sub(r"\btexture2DRect\b", "lumen_texture2DRect", code)
    code = re.sub(r"\btexture2DLod\b", "textureLod", code)
    code = re.sub(r"\btexture2D\b", "lumen_texture2D", code)
    code = re.sub(r"\bvarying\b", "in" if stage == "fragment" else "out", code)
    if stage == "vertex":
        code = re.sub(r"\battribute\b", "in", code)
    return code


# -------------------------------------------------------------------------------------- ISF
def isf_header(text):
    """The JSON header of an ISF shader's text (its first /* */ comment), or None if it has none."""
    start = text.find("/*")
    if start < 0 or text[:start].strip():
        return None
    end = text.find("*/", start + 2)
    if end < 0:
        return None
    body = text[start + 2:end].strip()
    try:
        header = json.loads(body)
    except ValueError:
        try:
            header = json.loads(re.sub(r",\s*([}\]])", r"\1", body))    # trailing commas
        except ValueError:
            return None
    return header if isinstance(header, dict) else None


def _number(v, default):
    if isinstance(v, bool):
        return float(v)
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, list) and v and isinstance(v[0], (int, float)):
        return float(v[0])
    return float(default)


def _range(lo, hi, default):
    lo = _number(lo, min(0.0, default))
    hi = _number(hi, max(1.0, default))
    if not lo < hi:
        lo, hi = min(lo, default, 0.0), max(hi, default, lo + 1.0)
    return lo, hi


def _hex(rgba):
    rgb = [min(max(_number(c, 0.0), 0.0), 1.0) for c in (list(rgba) + [0, 0, 0])[:3]]
    return "#" + "".join(f"{round(c * 255):02x}" for c in rgb)


def _isf_input(raw, n):
    """(ports, parameters, Input) for one ISF INPUT; raises ManifestError for one it can't take."""
    name, kind = raw.get("NAME"), raw.get("TYPE")
    if not isinstance(name, str) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
        raise ManifestError(f"input {n + 1} has no usable NAME ({name!r})")
    label = str(raw.get("LABEL") or name)
    tip = f"ISF input {name}"
    group = "Inputs"
    if kind in ("image", "audio", "audioFFT"):
        port_name = label if kind == "image" else f"{label} (needs an audio module: not yet)"
        return [Port(name, "picture", port_name)], [], Input(name, kind)
    if kind == "float":
        d = _number(raw.get("DEFAULT"), 0.0)
        lo, hi = _range(raw.get("MIN"), raw.get("MAX"), d)
        p = Parameter(name, "float", min(max(d, lo), hi), range=(lo, hi), group=group, glide=DEFAULT_GLIDE,
                      name=label, tip=tip)
        return [], [p], Input(name, kind, (name,))
    if kind == "bool":
        return [], [Parameter(name, "toggle", bool(raw.get("DEFAULT", False)), group=group, name=label,
                              tip=tip)], Input(name, kind, (name,))
    if kind == "event":
        return [], [Parameter(name, "trigger", 0, group=group, quantize="immediate", name=label,
                              tip=tip)], Input(name, kind, (name,))
    if kind == "long":
        values = raw.get("VALUES")
        if not isinstance(values, list) or not values:
            lo, hi = int(_number(raw.get("MIN"), 0)), int(_number(raw.get("MAX"), 1))
            values = list(range(lo, max(hi, lo) + 1))
        values = [int(_number(v, 0)) for v in values]
        labels = raw.get("LABELS") if isinstance(raw.get("LABELS"), list) else values
        choices = []
        for lab, v in zip(list(labels) + values[len(labels):], values):
            c = str(lab)
            while c in choices:
                c += f" ({v})"
            choices.append(c)
        d = int(_number(raw.get("DEFAULT"), values[0]))
        default = choices[values.index(d)] if d in values else choices[0]
        return [], [Parameter(name, "choice", default, group=group, choices=tuple(choices), name=label,
                              tip=tip)], Input(name, kind, (name,), tuple(values))
    if kind == "color":
        d = raw.get("DEFAULT") if isinstance(raw.get("DEFAULT"), list) else [0, 0, 0, 1]
        alpha = min(max(_number(d[3] if len(d) > 3 else 1.0, 1.0), 0.0), 1.0)
        params = [Parameter(name, "color", _hex(d), group=group, name=label, tip=tip),
                  Parameter(name + ".alpha", "float", alpha, range=(0.0, 1.0), group=group,
                            glide=DEFAULT_GLIDE, name=label + " alpha", tip=tip + "'s alpha")]
        return [], params, Input(name, kind, (name, name + ".alpha"))
    if kind == "point2D":
        d = raw.get("DEFAULT") if isinstance(raw.get("DEFAULT"), list) else [0, 0]
        lo = raw.get("MIN") if isinstance(raw.get("MIN"), list) else [None, None]
        hi = raw.get("MAX") if isinstance(raw.get("MAX"), list) else [None, None]
        params = []
        for i, axis in enumerate("xy"):
            dv = _number(d[i] if len(d) > i else 0.0, 0.0)
            a, b = _range(lo[i] if len(lo) > i else None, hi[i] if len(hi) > i else None, dv)
            if len(hi) <= i or hi[i] is None:      # no MAX: pixels, as ISF hosts give the canvas
                b = max(b, 1920.0 if axis == "x" else 1080.0, dv)
            params.append(Parameter(f"{name}.{axis}", "float", min(max(dv, a), b), range=(a, b), group=group,
                                    glide=DEFAULT_GLIDE, name=f"{label} {axis}", tip=tip))
        return [], params, Input(name, kind, (name + ".x", name + ".y"))
    raise ManifestError(f"input {name} has a TYPE the host doesn't know ({kind!r})")


def _time_parameter(pid):
    return Parameter(pid, "float", 1.0, unit="x", range=TIME_RANGE, rate=True, group="Time",
                     glide=DEFAULT_GLIDE, name=f"{pid} speed", tip=TIME_TIP)


def load_isf(text, name, vertex=None, folder=None):
    """The module for an ISF shader's text (and its vertex shader's), named `name`, its IMPORTED
    images found in `folder`. Raises ManifestError for one the host can't read."""
    header = isf_header(text)
    if header is None:
        raise ManifestError(f"{name}: not an ISF shader (no JSON header)")
    ports, params, inputs = [], [], []
    for n, raw in enumerate(header.get("INPUTS", []) or []):
        if not isinstance(raw, dict):
            raise ManifestError(f"{name}: input {n + 1} isn't an object")
        p, q, i = _isf_input(raw, n)
        ports += p
        params += q
        inputs.append(i)
    ids = [p.id for p in ports] + [p.id for p in params]
    if len(set(ids)) != len(ids):
        raise ManifestError(f"{name}: two INPUTS have one NAME")
    params.append(_time_parameter("TIME"))
    images = [i.name for i in inputs if i.kind in ("image", "audio", "audioFFT")]
    imported = []
    raw_imported = header.get("IMPORTED", {}) or {}
    if isinstance(raw_imported, list):          # ISF 1: a list of {NAME, PATH}
        raw_imported = {d.get("NAME"): d for d in raw_imported if isinstance(d, dict)}
    for key, d in raw_imported.items():
        if isinstance(d, dict) and isinstance(d.get("PATH"), str):
            iname = d.get("NAME", key)
            imported.append((iname, str(Path(folder or ".") / d["PATH"])))
    raw_passes = header.get("PASSES") or [{}]
    targets = []
    for n, p in enumerate(raw_passes):
        t = p.get("TARGET") if isinstance(p, dict) else None
        targets.append(t if isinstance(t, str) and t else f"lumen_pass{n}")
    named = [t for t, p in zip(targets, raw_passes) if isinstance(p, dict) and p.get("TARGET")]
    decls = ISF_BUILTINS + "".join(f"uniform {ISF_UNIFORM_TYPES[i.kind]} {i.name};\n" for i in inputs)
    decls += "".join(f"uniform sampler2D {t};\n" for t in dict.fromkeys(named))
    decls += "".join(f"uniform sampler2D {n};\n" for n, _ in imported)
    fragment = ("#version 330 core\n" + decls + "in vec2 isf_FragNormCoord;\nlayout(location = 0) out vec4 isf_FragColor;\n"
                + ISF_HELPERS + ISF_BIAS + _isf_glsl(text, "fragment"))
    vs = ("#version 330 core\n" + decls + "out vec2 isf_FragNormCoord;\n" + ISF_HELPERS + ISF_VERTEX_INIT
          + (_isf_glsl(vertex, "vertex") if vertex else ISF_VERTEX_MAIN))
    channels = tuple(Channel(i, ("input", i)) for i in images) + tuple(Channel(t, ("buffer", t)) for t in dict.fromkeys(named))
    channels += tuple(Channel(n, ("image", n)) for n, _ in imported)
    passes = []
    for t, p in zip(targets, raw_passes):
        p = p if isinstance(p, dict) else {}
        passes.append(Pass(vs, fragment, t, (), bool(p.get("FLOAT", False)) or not p.get("TARGET"),
                           _size(p.get("WIDTH")), _size(p.get("HEIGHT"))))
    about = []
    for key, label in (("DESCRIPTION", "description"), ("CREDIT", "credit"), ("LICENSE", "license")):
        if header.get(key):
            about.append((label, str(header[key])))
    if isinstance(header.get("CATEGORIES"), list) and header["CATEGORIES"]:
        about.append(("categories", ", ".join(str(c) for c in header["CATEGORIES"])))
    needs = [f"{i.name} is {i.kind}: it needs an audio module (not yet), and reads black" for i in inputs
             if i.kind in ("audio", "audioFFT")]
    if needs:
        about.append(("needs", "; ".join(needs)))
    source = {"dialect": "isf", "name": name, "text": text, **({"vertex": vertex} if vertex else {}),
              **({"folder": str(folder)} if folder else {})}
    shader = Shader("isf", tuple(passes), tuple(inputs), channels, tuple(imported), "TIME", source=source)
    mix = len(images) == 1 and images[0] == ports[0].id and not any(p.id.lower() == MIX.id for p in params)
    if mix:
        params.append(MIX)
    return Manifest(f"isf_{_slug(name)}", _version(text, vertex), name, tuple(ports), (OUTPUT,), tuple(params),
                    RESULT, ("shader",), mix, shader=shader, about=tuple(about))


def _size(v):
    if v is None or v == "":
        return None
    return str(v)


# -------------------------------------------------------------------------------- Shadertoy
def _channels_read(code):
    return sorted({int(n) for n in re.findall(r"\biChannel([0-3])\b", code)})


def shadertoy_tabs(data):
    """A Shadertoy shader's JSON (its export, or pasted tabs as the host keeps them) as
    (name, about, passes): passes [(tab name, code, {channel: (ctype, buffer or None, filter,
    wrap)} or None for pasted)], Common as ("Common", code, None). Raises ManifestError."""
    if isinstance(data, dict) and isinstance(data.get("shadertoy_tabs"), dict):
        tabs = {k: v for k, v in data["shadertoy_tabs"].items() if isinstance(v, str) and v.strip()}
        unknown = [k for k in tabs if k not in TABS]
        if unknown:
            raise ManifestError(f"pasted tab {unknown[0]!r} isn't one of {', '.join(TABS)}")
        if "Image" not in tabs:
            raise ManifestError("pasted Shadertoy code needs its Image tab")
        return (str(data.get("name") or "pasted"), [], [(k, tabs[k], None) for k in RUN_ORDER if k in tabs])
    if isinstance(data, list) and data:
        data = data[0]
    if isinstance(data, dict) and isinstance(data.get("Shader"), dict):
        data = data["Shader"]
    if not isinstance(data, dict) or not isinstance(data.get("renderpass"), list):
        raise ManifestError("not a Shadertoy export (no renderpass)")
    info = data.get("info") if isinstance(data.get("info"), dict) else {}
    outputs = dict(BUFFER_IDS)
    for rp in data["renderpass"]:
        if rp.get("type") == "buffer":
            for o in rp.get("outputs") or []:
                outputs[str(o.get("id"))] = rp.get("name")
    passes = []
    for rp in data["renderpass"]:
        kind, code = rp.get("type"), rp.get("code", "")
        tab = {"image": "Image", "common": "Common"}.get(kind, rp.get("name") if kind == "buffer" else None)
        if tab not in TABS:
            continue                            # sound and cubemap passes: not yet (about says so)
        channels = {}
        for i in rp.get("inputs") or []:
            n = int(i.get("channel", 0))
            sampler = i.get("sampler") if isinstance(i.get("sampler"), dict) else {}
            ctype = i.get("ctype") or i.get("type")
            buf = outputs.get(str(i.get("id"))) if ctype == "buffer" else None
            channels[n] = (ctype, buf, sampler.get("filter", "linear"), sampler.get("wrap", "clamp"))
        passes.append((tab, code, channels if kind != "common" else None))
    about = [(k, str(info[f])) for k, f in (("description", "description"), ("credit", "username")) if info.get(f)]
    if info.get("username"):
        about[-1] = ("credit", f"{info['username']} on Shadertoy" + (f" (shadertoy.com/view/{info['id']})"
                                                                     if info.get("id") else ""))
    if isinstance(info.get("tags"), list) and info["tags"]:
        about.append(("categories", ", ".join(str(t) for t in info["tags"])))
    skipped = sorted({rp.get("type") for rp in data["renderpass"] if rp.get("type") in ("sound", "cubemap")})
    if skipped:
        about.append(("needs", f"its {' and '.join(skipped)} pass: not yet (left out)"))
    order = {t: n for n, t in enumerate(RUN_ORDER)}
    passes.sort(key=lambda p: order[p[0]])
    return (str(info.get("name") or "shadertoy"), about, passes)


def load_shadertoy(text, name=None):
    """The module for a Shadertoy shader's JSON text (see shadertoy_tabs); `name` (its file name)
    when the JSON has none. Raises ManifestError."""
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ManifestError(f"{name}: not JSON ({e})") from e
    title, about, tabs = shadertoy_tabs(data)
    if name and title in ("pasted", "shadertoy"):
        title = name
    pasted = isinstance(data, dict) and "shadertoy_tabs" in data
    common = next((code for t, code, _ in tabs if t == "Common"), "")
    runs = [(t, code, ch) for t, code, ch in tabs if t != "Common"]
    buffers = [t for t, _, _ in runs if t in BUFFERS]
    params, port_ids, needs, passes = [], {}, [], []
    plan = []                                   # (tab, code, [Channel]) before the ports are known
    for tab, code, chans in runs:
        channels = []
        for n in _channels_read(common + "\n" + code):
            uniform = f"iChannel{n}"
            if pasted:
                choices = (CHOICE_INPUT, *buffers, CHOICE_NONE)
                default = BUFFERS[n] if n < len(BUFFERS) and BUFFERS[n] in buffers else CHOICE_INPUT
                pid = f"{_slug(tab)}.{uniform}"
                params.append(Parameter(pid, "choice", default, group="Channels", choices=choices,
                                        name=f"{tab} {uniform}",
                                        tip=f"What {tab}'s {uniform} reads: the module's {uniform} input, a buffer, or nothing"))
                port_ids.setdefault(n, None)
                channels.append(Channel(uniform, ("choice", pid), port=uniform))
                continue
            ctype, buf, filt, wrap = (chans or {}).get(n, (None, None, "linear", "clamp"))
            filt = "nearest" if filt == "nearest" else "linear"
            wrap = "repeat" if wrap == "repeat" else "clamp"
            if ctype == "buffer" and buf in buffers:
                channels.append(Channel(uniform, ("buffer", buf), filter=filt, wrap=wrap))
            elif ctype in ("texture", "video", "webcam"):
                port_ids.setdefault(n, f"{uniform} (Shadertoy gave it a {ctype}: wire a picture in)")
                channels.append(Channel(uniform, ("input", uniform), filter=filt, wrap=wrap))
            elif ctype is None:
                channels.append(Channel(uniform, ("none",)))
            else:
                what = NOT_YET.get(ctype, ctype)
                needs.append(f"{tab}'s {uniform} reads {what}: not yet (it reads black)")
                channels.append(Channel(uniform, ("none",)))
        plan.append((tab, code, tuple(channels)))
    ports = tuple(Port(f"iChannel{n}", "picture", port_ids[n] or f"iChannel{n}") for n in sorted(port_ids))
    fragment_head = ("#version 330 core\n" + SHADERTOY_UNIFORMS + "layout(location = 0) out vec4 lumen_shadertoy_out;\n"
                     + _VERSION_LINE.sub("", common) + "\n")
    for tab, code, channels in plan:
        fragment = fragment_head + _VERSION_LINE.sub("", code) + SHADERTOY_MAIN
        passes.append(Pass(FULL_VERTEX, fragment, tab if tab in BUFFERS else "lumen_image", channels, True))
    if needs:
        about = [*about, ("needs", "; ".join(needs))]
    params = [_time_parameter("iTime"),
              Parameter("iMouse.x", "float", 0.0, range=(0.0, 1.0), group="Mouse", glide=0.0, name="iMouse x",
                        tip="Where the mouse is across the canvas, 0..1 from the left (iMouse.x)"),
              Parameter("iMouse.y", "float", 0.0, range=(0.0, 1.0), group="Mouse", glide=0.0, name="iMouse y",
                        tip="Where the mouse is up the canvas, 0..1 from the bottom (iMouse.y)"),
              Parameter("iMouse.pressed", "toggle", False, group="Mouse", name="iMouse pressed",
                        tip="Whether the mouse button is down (iMouse.z, iMouse.w positive)"), *params]
    source = {"dialect": "shadertoy", "name": title, "text": text}
    shader = Shader("shadertoy", tuple(passes), (), (), (), "iTime", ("iMouse.x", "iMouse.y", "iMouse.pressed"),
                    source=source)
    mix = bool(ports) and ports[0].id == "iChannel0"
    if mix:
        params.append(MIX)
    return Manifest(f"shadertoy_{_slug(title)}", _version(text), title, ports, (OUTPUT,), tuple(params), RESULT,
                    ("shader",), mix, shader=shader, about=tuple(about))


FULL_VERTEX = """#version 330 core
void main()
{
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""


def pasted(tabs, name):
    """Pasted Shadertoy tabs ({"Image": code, "Buffer A": code, ..., "Common": code}) as the
    JSON text the host keeps them in."""
    return json.dumps({"name": name, "shadertoy_tabs": {k: v for k, v in tabs.items() if v}}, indent=1)


# ------------------------------------------------------------------------- files and patches
def load_file(path):
    """The module for a shader file (.fs, or .json from Shadertoy). Raises ManifestError or OSError."""
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".fs":
        vs = path.with_suffix(".vs")
        vertex = vs.read_text(encoding="utf-8", errors="replace") if vs.is_file() else None
        return load_isf(text, path.stem, vertex, path.parent)
    return load_shadertoy(text, path.stem)


def find(dirs):
    """Every shader module in `dirs` (shader_dirs), the first of each id and version found; a file
    that isn't one is logged and passed over."""
    found = []
    for d in dirs:
        d = Path(d)
        if not d.is_dir():
            continue
        for path in sorted(p for p in d.rglob("*") if p.suffix.lower() in (".fs", ".json") and p.is_file()):
            try:
                found.append(load_file(path))
            except (ManifestError, OSError, ValueError) as e:
                log.info("passed over %s: %s", path, e)
    return found


def embedded(manifest):
    """What a patch carries of a shader module: its text, as it was read (from_embedded)."""
    return dict(manifest.shader.source)


def from_embedded(raw):
    """The module a patch carries (embedded). Raises ManifestError for one it can't read."""
    if not isinstance(raw, dict) or not isinstance(raw.get("text"), str):
        raise ManifestError("a patch's shader needs its text")
    if raw.get("dialect") == "isf":
        return load_isf(raw["text"], str(raw.get("name") or "shader"), raw.get("vertex"), raw.get("folder"))
    if raw.get("dialect") == "shadertoy":
        return load_shadertoy(raw["text"], str(raw.get("name") or "shadertoy"))
    raise ManifestError(f"a patch's shader is ISF or Shadertoy, not {raw.get('dialect')!r}")


def add(folder, filename, text):
    """Keep a shader in the settings folder's Shaders (`filename`: <name>.fs or <name>.json), after
    checking it loads; returns its module. Raises ManifestError or OSError."""
    stem, suffix = Path(filename).stem, Path(filename).suffix.lower()
    if suffix not in (".fs", ".json"):
        raise ManifestError("a shader is an ISF .fs file or a Shadertoy .json")
    m = load_isf(text, stem) if suffix == ".fs" else load_shadertoy(text, stem)
    target = Path(folder) / SHADERS_FOLDER
    target.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r'[<>:"/\\|?*]+', "_", stem).strip() or "shader"
    (target / (safe + suffix)).write_text(text, encoding="utf-8")
    return m
