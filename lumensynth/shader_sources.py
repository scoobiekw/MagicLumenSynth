"""Shaders as modules (#172): ISF and Shadertoy shaders read unchanged, their manifests built from
what they declare. shader_host.py runs them.

Where shaders are found (shader_dirs): the Shaders folder's ISF and Shadertoy (shader_folders.root)
(shader_folders.py, docs/adr/0005; a shader added from a file or pasted lands there), subfolders
included: each is a submenu of the add menu's Shaders > ISF or Shadertoy. The standard ISF
folders (%ProgramData%\\ISF on Windows; /Library/Graphics/ISF and ~/Library/Graphics/ISF on
macOS: standard_dirs) are offered by File > Scan and Import, not read where they are. What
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
             what the host can't give it yet (keyboard, cubemaps...). The host never
             enforces a licence: using a shader within it is the operator's business.
ISF INPUTS become ports and parameters as declared_inputs.py maps any host's declared inputs
(id = NAME, name = LABEL; one image makes an Effect, with Mix); an audio or audioFFT input is a
Picture input that takes an Audio In's Wave or Spectrum (shader_host.py reads it in ISF's
layout). TIME is the TIME rate parameter: a speed, 1 by default.
Shadertoy: each iChannel a pass reads from outside the shader (not a buffer) is a Picture input
iChannel<n> (iChannel0 the main input: an Effect, with Mix), music or a microphone included (wire
an Audio In: Shadertoy's 512 x 2 audio layout, shader_host.py); iTime is the iTime rate parameter;
iMouse is iMouse.x, iMouse.y (0..1 of the canvas, from the bottom left) and iMouse.pressed.
Pasted tabs don't say what each channel reads, so each pass's channel is a choice parameter,
<pass>.iChannel<n> (image.iChannel0, buffer_a.iChannel1, ...): input (the module's iChannel<n>
port), Buffer A..D, or none; each defaults to the buffer of its letter (iChannel0: Buffer A)
where there is one, else input. A JSON export's channels are as it says.
Marked for performance by default (Manifest "perform", performance_marks.py): every parameter an
ISF INPUT makes, as an ISF's author declares them to be played; the time speed (TIME, iTime);
and Shadertoy's iMouse x and y (iMouse.pressed, the channel choices and Mix stay off).
"""
import json
import logging
import os
import re
import sys
import zlib
from dataclasses import replace
from pathlib import Path

from . import milkdrop_sources
from . import shader_folders
from .declared_inputs import DeclaredInput
from .declared_inputs import to_graph
from .manifest import DEFAULT_GLIDE
from .manifest import MIX
from .manifest import Manifest
from .manifest import ManifestError
from .manifest import Parameter
from .manifest import Port
from .shader_host import CHOICE_INPUT
from .shader_host import CHOICE_NONE
from .shader_host import RESULT
from .shader_host import Channel
from .shader_host import Pass
from .shader_host import Shader

log = logging.getLogger("lumensynth.shaders")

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
NOT_YET = {"keyboard": "the keyboard", "cubemap": "a cubemap", "volume": "a volume texture"}
AUDIO = ("music", "musicstream", "mic")         # a channel's types an Audio In feeds (its "(audio)" port)


def standard_dirs():
    """The standard ISF folders for this platform (those that exist or not)."""
    if sys.platform == "win32":
        return [Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "ISF"]
    if sys.platform == "darwin":
        return [Path("/Library/Graphics/ISF"), Path.home() / "Library" / "Graphics" / "ISF"]
    return []


def shader_dirs(folder):
    """Where the host finds shaders: the Shaders folder's ISF, Shadertoy and MilkDrop
    (shader_folders.folders, milkdrop_sources.py; none without a settings folder)."""
    if not folder:
        return []
    where = shader_folders.folders(folder)
    return [where["ISF"], where["Shadertoy"], where["MilkDrop"]]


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
SHADERTOY_HEAD = "#version 330 core\n" + SHADERTOY_UNIFORMS + "layout(location = 0) out vec4 lumen_shadertoy_out;\n"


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


def _isf_input(raw, n):
    """One ISF INPUT as a DeclaredInput (declared_inputs.py maps it onto the graph)."""
    if not isinstance(raw, dict):
        raise ManifestError(f"input {n + 1} isn't an object")
    name = raw.get("NAME")
    values, labels = raw.get("VALUES"), raw.get("LABELS")
    return DeclaredInput(name, raw.get("TYPE"), str(raw.get("LABEL") or name or ""), raw.get("DEFAULT"),
                         raw.get("MIN"), raw.get("MAX"), tuple(values) if isinstance(values, list) else (),
                         tuple(labels) if isinstance(labels, list) else (), f"ISF input {name}")


def _time_parameter(pid):
    return Parameter(pid, "float", 1.0, unit="x", range=TIME_RANGE, rate=True, group="Time",
                     glide=DEFAULT_GLIDE, name=f"{pid} speed", tip=TIME_TIP, perform=True)


def load_isf(text, name, vertex=None, folder=None):
    """The module for an ISF shader's text (and its vertex shader's), named `name`, its IMPORTED
    images found in `folder`. Raises ManifestError for one the host can't read."""
    header = isf_header(text)
    if header is None:
        raise ManifestError(f"{name}: not an ISF shader (no JSON header)")
    try:
        declared = [_isf_input(raw, n) for n, raw in enumerate(header.get("INPUTS", []) or [])]
        ports, params, inputs = to_graph(declared, taken=("TIME",))
    except ManifestError as e:
        raise ManifestError(f"{name}: {e}") from None
    params = [replace(p, perform=True) for p in params]     # every INPUT is there to be played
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
    layouts = {"audioFFT": "spectrum", "audio": "wave"}         # shader_host.AUDIO_LAYOUTS
    channels = tuple(Channel(i.name, ("input", i.name), audio=layouts.get(i.kind)) for i in inputs
                     if i.kind in ("image", "audio", "audioFFT"))
    channels += tuple(Channel(t, ("buffer", t)) for t in dict.fromkeys(named))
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
    source = {"dialect": "isf", "name": name, "text": text, **({"vertex": vertex} if vertex else {})}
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
            elif ctype in AUDIO:
                port_ids.setdefault(n, f"{uniform} (audio)")     # Shadertoy gave it music or a microphone: an Audio In
                channels.append(Channel(uniform, ("input", uniform), filter=filt, wrap=wrap, audio="shadertoy"))
            elif ctype is None:
                channels.append(Channel(uniform, ("none",)))
            else:
                what = NOT_YET.get(ctype, ctype)
                needs.append(f"{tab}'s {uniform} reads {what}: not yet (it reads black)")
                channels.append(Channel(uniform, ("none",)))
        plan.append((tab, code, tuple(channels)))
    ports = tuple(Port(f"iChannel{n}", "picture", port_ids[n] or f"iChannel{n}") for n in sorted(port_ids))
    for tab, code, channels in plan:
        fragment = _shadertoy_fragment(common, code)
        passes.append(Pass(FULL_VERTEX, fragment, tab if tab in BUFFERS else "lumen_image", channels, True))
    if needs:
        about = [*about, ("needs", "; ".join(needs))]
    params = [_time_parameter("iTime"),
              Parameter("iMouse.x", "float", 0.0, range=(0.0, 1.0), group="Mouse", glide=0.0, name="iMouse x",
                        tip="Where the mouse is across the canvas, 0..1 from the left (iMouse.x)", perform=True),
              Parameter("iMouse.y", "float", 0.0, range=(0.0, 1.0), group="Mouse", glide=0.0, name="iMouse y",
                        tip="Where the mouse is up the canvas, 0..1 from the bottom (iMouse.y)", perform=True),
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


def _shadertoy_fragment(common, code):
    """A Shadertoy pass's fragment shader: the host's head (SHADERTOY_HEAD), Common, the tab's
    code and the host's main. A #version line in Common or the code is blanked, not removed, so
    their lines keep their numbers (_source_line)."""
    return SHADERTOY_HEAD + _VERSION_LINE.sub("", common) + "\n" + _VERSION_LINE.sub("", code) + SHADERTOY_MAIN


def pasted(tabs, name):
    """Pasted Shadertoy tabs ({"Image": code, "Buffer A": code, ..., "Common": code}) as the
    JSON text the host keeps them in."""
    return json.dumps({"name": name, "shadertoy_tabs": {k: v for k, v in tabs.items() if v}}, indent=1)


def is_pasted(m):
    """Whether module `m` was made from pasted Shadertoy tabs (pasted_tabs reads them)."""
    source = m.shader.source if m.shader is not None else None
    return bool(source) and source.get("dialect") == "shadertoy" and '"shadertoy_tabs"' in (source.get("text") or "")


def pasted_tabs(m):
    """(name, {tab: code}) of a module made from pasted Shadertoy tabs (pasted), as they were
    pasted, for File > Paste Shadertoy shader to open again (Edit code); None for any other module."""
    source = m.shader.source if m.shader is not None else None
    if not source or source.get("dialect") != "shadertoy":
        return None
    try:
        data = json.loads(source.get("text") or "")
    except ValueError:
        return None
    if not (isinstance(data, dict) and isinstance(data.get("shadertoy_tabs"), dict)):
        return None
    return str(data.get("name") or m.name), {str(k): str(v) for k, v in data["shadertoy_tabs"].items()}


# A line of a GL compiler's log that names a line: NVIDIA's "0(19) : error C1503: ...", Mesa's
# "0:19(5): error: ...", AMD's and Intel's "ERROR: 0:19: ..."
_LOG_LINE = re.compile(r"^\s*(?:ERROR:\s*|WARNING:\s*)?\d+\s*[:(]\s*(\d+)\s*\)?\s*(?:\(\d+\))?\s*:\s*(.*\S)\s*$")
_PASS_TAB = {"lumen_image": "Image"}         # a pass's target -> the tab it runs


def _source_line(tabs, tab, n):
    """(tab, line) of pasted `tabs` that line n of `tab`'s fragment shader (_shadertoy_fragment,
    numbered from 1 as GL compilers do) is, or None for one of the host's own lines."""
    head, common = SHADERTOY_HEAD.count("\n"), tabs.get("Common", "").count("\n") + 1
    if head < n <= head + common:
        return ("Common", n - head) if tabs.get("Common") else None
    k = n - head - common
    if 0 < k <= tabs.get(tab, "").count("\n") + 1:
        return (tab, k)
    return None


def pasted_errors(tabs, failed):
    """What a GL compiler said of pasted Shadertoy `tabs` ({tab: code}, as pasted), each error at
    the pasted tab's own line: [{"tab", "line" (from 1; None where the log names no line of the
    tab's), "text"}]. failed: [(pass target, the compiler's log)] (shader_host.compile_errors)."""
    out = []
    for target, log_text in failed:
        tab = _PASS_TAB.get(target, target)
        lines = [line for line in str(log_text).splitlines() if line.strip()]
        found = [(_LOG_LINE.match(line), line) for line in lines]
        if not any(m for m, _ in found):            # nothing in it names a line: all of it, as it is
            out.append({"tab": tab, "line": None, "text": "\n".join(lines)})
            continue
        for m, line in found:
            if m is None:                           # an error that names no line (a linker's) too
                if re.search(r"\berror\b", line, re.IGNORECASE):
                    out.append({"tab": tab, "line": None, "text": line.strip()})
                continue
            where = _source_line(tabs, tab, int(m.group(1)))
            out.append({"tab": where[0] if where else tab, "line": where[1] if where else None,
                        "text": m.group(2) if where else line.strip()})
    unique = []
    for e in out:                                    # a Common error shows once, not once per pass
        if e not in unique:
            unique.append(e)
    return unique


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


def find(dirs, passed=None):
    """Every shader module in `dirs` (shader_dirs), the first of each id and version found, each
    with its submenus under its folder (shader_folders.place); a file that isn't one is logged
    and passed over, and put in `passed` (a list, if given) as {"file", "why"}: the Shader
    manager's Broken list (#475). MilkDrop presets (.milk, .milk2) are read by milkdrop_sources.find."""
    found = []
    for d in dirs:
        d = Path(d)
        if not d.is_dir():
            continue
        for path in sorted(p for p in d.rglob("*") if p.suffix.lower() in (".fs", ".json") and p.is_file()):
            try:
                found.append(replace(load_file(path), folder=shader_folders.place(path, d), file=str(path)))
            except (ManifestError, OSError, ValueError) as e:
                log.info("passed over %s: %s", path, e)
                if passed is not None:
                    passed.append({"file": str(path), "why": str(e) or type(e).__name__})
        if d.name.lower() not in ("isf", "shadertoy"):            # not another kind's folder
            found += milkdrop_sources.find([d], passed)
    return found


def embedded(manifest):
    """What a patch carries of a shader module: its text, as it was read (from_embedded)."""
    return dict(manifest.shader.source)


def imported_paths(text):
    """The PATHs of an ISF shader's IMPORTED images (relative to its file), or () for one with none."""
    raw = (isf_header(text) or {}).get("IMPORTED", {}) or {}
    if isinstance(raw, list):
        raw = {d.get("NAME"): d for d in raw if isinstance(d, dict)}
    return tuple(d["PATH"] for d in raw.values() if isinstance(d, dict) and isinstance(d.get("PATH"), str))


def _image_folder(text, dirs):
    """The folder under `dirs` (shader_dirs) that holds every IMPORTED image of an ISF shader, or
    None (its images then read black)."""
    paths = imported_paths(text)
    if not paths:
        return None
    for d in dirs:
        d = Path(d)
        if not d.is_dir():
            continue
        for folder in (d, *(p for p in d.rglob("*") if p.is_dir())):
            if all((folder / p).is_file() for p in paths):
                return folder
    return None


def from_embedded(raw, dirs=()):
    """The module a patch carries (embedded). A patch carries a shader's text, not where it was
    found: its IMPORTED images are looked for in `dirs` (shader_dirs) where it opens. Raises
    ManifestError for one it can't read."""
    if not isinstance(raw, dict) or not isinstance(raw.get("text"), str):
        raise ManifestError("a patch's shader needs its text")
    if raw.get("dialect") == "isf":
        return load_isf(raw["text"], str(raw.get("name") or "shader"), raw.get("vertex"),
                        _image_folder(raw["text"], dirs))
    if raw.get("dialect") == "shadertoy":
        return load_shadertoy(raw["text"], str(raw.get("name") or "shadertoy"))
    if raw.get("dialect") == "milkdrop":
        return milkdrop_sources.from_embedded(raw, [d for d in dirs if Path(d).name == "MilkDrop"] or dirs)
    raise ManifestError(f"a patch's shader is ISF, Shadertoy or MilkDrop, not {raw.get('dialect')!r}")


def add(folder, filename, text, extra=None, replace=False):
    """Keep a shader in the Shaders folder's ISF, Shadertoy or MilkDrop
    (`filename`: <name>.fs, <name>.json, or a preset's <name>.milk or .milk2:
    milkdrop_sources.keep), after checking it loads; returns (its module, [names of images it
    reads that it couldn't keep]: a preset's, which then read black). `extra` ({file name: bytes}): an ISF shader's vertex
    shader (.vs) and IMPORTED images, picked with it; such a shader is kept in a folder of its own,
    so its images sit beside it. A different shader already kept under its name isn't replaced,
    unless `replace` (Edit code of a pasted one): then the file of its module id is written,
    wherever under the kind's folder it is, so one file holds that id.
    Raises ManifestError or OSError."""
    extra = extra or {}
    stem, suffix = Path(filename).stem, Path(filename).suffix.lower()
    if suffix in milkdrop_sources.EXTENSIONS:
        return milkdrop_sources.keep(folder, filename, text, extra)
    if suffix not in (".fs", ".json"):
        raise ManifestError("a shader is an ISF .fs file, a Shadertoy .json or a MilkDrop .milk preset")
    safe = re.sub(r'[<>:"/\\|?*]+', "_", stem).strip(" .") or "shader"
    target = shader_folders.folders(folder)["ISF" if suffix == ".fs" else "Shadertoy"]
    files = {}                                  # path under target -> bytes
    if suffix == ".fs":
        by_name = {Path(k).name: v for k, v in extra.items()}
        vs = next((v for k, v in by_name.items() if Path(k).suffix.lower() == ".vs"), None)
        vertex = vs.decode("utf-8", errors="replace") if vs is not None else None
        paths = imported_paths(text)
        if vertex is not None or paths:
            target = target / safe
        for p in paths:
            rel = Path(p)
            if rel.is_absolute() or ".." in rel.parts:
                raise ManifestError(f"{stem}: its IMPORTED image {p!r} isn't beside it")
            if rel.name not in by_name:
                raise ManifestError(f"{stem}: pick its IMPORTED image {rel.name} with it")
            files[rel] = by_name[rel.name]
        if vertex is not None:
            files[Path(safe + ".vs")] = vs
        m = load_isf(text, safe, vertex, target)
    else:
        m = load_shadertoy(text, safe)
    path = target / (safe + suffix)
    if replace:
        path = next((p for p in sorted(target.rglob("*" + suffix)) if _file_module_id(p) == m.id), path)
    if not replace and path.exists() and path.read_text(encoding="utf-8", errors="replace") != text:
        raise ManifestError(f"there is a different shader called {safe} already: give this one another name")
    target.mkdir(parents=True, exist_ok=True)
    for rel, data in files.items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_bytes(data)
    path.write_text(text, encoding="utf-8")
    return m, []


def _file_module_id(path):
    """The module id of a shader file, or None for one that can't be read."""
    try:
        return load_file(path).id
    except (ManifestError, OSError):
        return None


def from_path(path):
    """A shader file anywhere, with the files it links to beside it, for add: (file name, text,
    {file name: bytes}). An ISF .fs brings its .vs (same name) and IMPORTED
    images, a MilkDrop preset the images its shaders read (milkdrop_sources.linked), a Shadertoy
    .json nothing. Raises ManifestError (not a shader file, or an ISF image isn't there) or OSError."""
    path = Path(str(path).strip().strip('"'))
    suffix = path.suffix.lower()
    if suffix not in (".fs", ".json", *milkdrop_sources.EXTENSIONS):
        raise ManifestError("a shader is an ISF .fs file, a Shadertoy .json or a MilkDrop .milk preset")
    if not path.is_file():
        raise ManifestError(f"there is no file {path}")
    if suffix in milkdrop_sources.EXTENSIONS:
        return path.name, path.read_text(encoding="utf-8", errors="replace"), milkdrop_sources.linked(path)
    text = path.read_text(encoding="utf-8")
    extra = {}
    if suffix == ".fs":
        vs = next((p for p in path.parent.iterdir() if p.is_file() and p.suffix.lower() == ".vs"
                   and p.stem.lower() == path.stem.lower()), None)
        if vs is not None:
            extra[vs.name] = vs.read_bytes()
        for p in imported_paths(text):
            image = path.parent / p
            if not image.is_file():
                raise ManifestError(f"{path.stem}: its IMPORTED image {p} isn't beside it")
            extra[image.name] = image.read_bytes()
    return path.name, text, extra
