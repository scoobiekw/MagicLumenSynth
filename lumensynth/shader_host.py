"""The shader host's runtime (#172): an ISF or Shadertoy shader run as a module, unchanged.

shader_sources.py reads a shader (ISF's `.fs`, Shadertoy's JSON export or pasted tabs) into a
`Shader`, already wrapped into the host's GLSL 330, and builds the module's manifest from it. The
module's own pass (RESULT) is one the host writes: the work is done by its host service, "shader"
(ShaderService), before that pass, each frame the instance runs:
  1. each picture input's wire (linear light, premultiplied) becomes what such a shader expects
     to read: sRGB-encoded values with straight alpha, in a texture it can filter (CONVERT). An
     audio input (scoobiekw/MagicLumenSynth#384: ISF's `audioFFT` and `audio`, a Shadertoy
     channel Shadertoy gave music or a microphone, or any Shadertoy channel wired straight from
     an Audio In) reads the sound in its own layout instead (AUDIO_LAYOUTS), as data, its value
     in red: from an Audio In, the texture it uploaded this frame (audio_host.native); from any
     other picture, that picture's red resampled to the layout's size (AUDIO_CONVERT: column x
     of the layout from the picture's column at the same place across; row y likewise);
  2. the shader's passes run in order (ISF's PASSES; Shadertoy's Buffer A..D then Image), each
     into its buffer at its size (ISF's WIDTH/HEIGHT expressions), with the built-in variables
     (TIME, RENDERSIZE...; iTime, iResolution, iMouse...) and the inputs set as uniforms. A buffer
     is a pair of textures swapped after each pass that writes it, so a pass reading its own
     buffer reads what it held before (last frame's: ISF's PERSISTENT, Shadertoy's feedback) and
     a later pass reads this frame's. Buffers persist between frames;
  3. the last pass's buffer goes to the module's pass as `shader_result`, which decodes it back
     to linear light, premultiplied (opaque for Shadertoy, whose Image alpha is never shown).
Time: the shader's TIME (iTime) is how far the module's rate parameter (TIME / iTime: a speed,
1 by default, so it runs on the master clock, and can be set per beat, modulated or stopped) has
moved since the instance's first frame: it starts at 0, as in any ISF or Shadertoy host (Life
seeds itself while TIME < 0.5), and a live edit carries it on; TIMEDELTA (iTimeDelta) is how far it moved since the last run, FRAMEINDEX (iFrame) the
runs so far, DATE (iDate) the wall clock.
Half size (graph.py; scoobiekw/MagicLumenSynth#876): all of this is at the size the module's pass
draws at (Graph.pass_size), which the shader sees as the canvas's: at half size the picture inputs
are the wires made smaller (Graph.pass_input), the passes and buffers half the canvas's (an ISF
size expression's $WIDTH and $HEIGHT too; a size given as a number stays) and iMouse in those px.
A buffer whose size changes is made again, empty: switching Half size clears those, and the frame
count and time go on.
A Shadertoy shader that scales the canvas by its height alone (`fragCoord / iResolution.y`: made for
a square, repeating texture) would squeeze a picture into the left of the canvas and smear its edge
over the rest. As a pass is compiled it is tried on a small picture, and one that does that has its
picture's width fitted to the canvas's (fits, FIT); its code stays as it was written.
A shader that doesn't compile raises once (the graph shows the error on the module, which then
passes its main input through) and does nothing after.
"""
import ast
import datetime
import logging
import math
import operator
import re
from dataclasses import dataclass
from dataclasses import field

import moderngl
import numpy as np
from PIL import Image

from .audio_host import AudioInService
from .prelude import PRELUDE

log = logging.getLogger(__name__)

RESULT = """uniform sampler2D shader_result;
uniform int shader_opaque;
layout(location = 0) out vec4 picture;
void main()
{
    vec4 c = clamp(texture(shader_result, gl_FragCoord.xy / resolution), 0.0, 1.0);
    if (shader_opaque == 1) c.a = 1.0;
    vec3 linear = mix(c.rgb / 12.92, pow((c.rgb + 0.055) / 1.055, vec3(2.4)), step(0.04045, c.rgb));
    picture = vec4(linear * c.a, c.a);
}
"""

CONVERT = PRELUDE + """uniform sampler2D wire;
uniform int wire_kind;
uniform int wire_plug;
out vec4 converted;
void main()
{
    vec4 v = wire_plug == 1 ? lumen_picture(texelFetch(wire, ivec2(gl_FragCoord.xy), 0), wire_kind) : vec4(0.0);
    float a = clamp(v.a, 0.0, 1.0);
    vec3 c = a > 0.0 ? v.rgb / a : vec3(0.0);
    converted = vec4(lumen_encode_srgb(c), a);
}
"""

AUDIO_CONVERT = """#version 330 core
uniform sampler2D wire;
uniform int wire_plug;
uniform vec2 target_size;
out vec4 converted;
void main()
{
    ivec2 size = textureSize(wire, 0);
    vec2 at = gl_FragCoord.xy / target_size;
    float v = wire_plug == 1 ? texelFetch(wire, min(ivec2(at * vec2(size)), size - 1), 0).r : 0.0;
    converted = vec4(v, 0.0, 0.0, 1.0);
}
"""
# An audio input's layout: (width, height) of what its shader reads.
#   spectrum   ISF audioFFT: the spectrum's bins across (audio.SPECTRUM_BINS), one row
#   wave       ISF audio: the latest samples across (audio.WAVE_SAMPLES), 0.5 silence, a row a
#              channel (one: the left)
#   shadertoy  a Shadertoy audio channel: 512 x 2, row 0 the spectrum, row 1 the wave
AUDIO_LAYOUTS = {"spectrum": (512, 1), "wave": (512, 1), "shadertoy": (512, 2)}

FULL_SCREEN = """#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""


@dataclass(frozen=True)
class Channel:
    """What a sampler of a pass reads. source: ("input", port id), ("buffer", buffer name),
    ("image", imported image name), ("choice", parameter id) (a pasted Shadertoy channel: the
    parameter's choice says which, CHOICE_INPUT for the port `port`), or ("none",)."""
    uniform: str
    source: tuple
    port: str = None                # the input port a choice's CHOICE_INPUT reads
    filter: str = "linear"          # linear, nearest (mipmap reads as linear)
    wrap: str = "clamp"             # clamp, repeat
    audio: str = None               # an audio input's layout (AUDIO_LAYOUTS), else None


CHOICE_INPUT = "input"              # a pasted channel reading the module's input port
CHOICE_NONE = "none"


@dataclass(frozen=True)
class Pass:
    vertex: str                     # GLSL 330, whole
    fragment: str                   # GLSL 330, whole
    target: str                     # the buffer it writes
    channels: tuple = ()            # Channel, for each sampler it reads besides the shared ones
    float: bool = True              # RGBA32F, else RGBA8 (ISF's FLOAT: false)
    width: str = None               # expressions ($WIDTH, $HEIGHT, input names), None: the module's pass's
    height: str = None


@dataclass(frozen=True)
class Input:
    """An ISF INPUT as its uniform: kind is ISF's TYPE; params the parameter ids it comes from;
    values a long's VALUES (in its choices' order)."""
    name: str
    kind: str
    params: tuple = ()
    values: tuple = ()


@dataclass(frozen=True)
class Shader:
    dialect: str                    # "isf" or "shadertoy"
    passes: tuple                   # Pass, in order; the last one's buffer is the result
    inputs: tuple = ()              # Input (ISF)
    channels: tuple = ()            # Channel read by every pass (ISF's images and imported ones)
    imported: tuple = ()            # ((name, path), ...): images read from files
    time: str = "TIME"              # the rate parameter whose position is the shader's time
    mouse: tuple = ()               # Shadertoy: (x id, y id, pressed id)
    source: dict = field(default=None, compare=False)   # what it was read from, as a patch carries it


# --------------------------------------------------------------------- WIDTH/HEIGHT expressions
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {"floor": math.floor, "ceil": math.ceil, "round": round, "abs": abs, "min": min, "max": max,
          "pow": pow, "sqrt": math.sqrt, "log": math.log, "exp": math.exp}


def evaluate(expression, names):
    """An ISF size expression ("$WIDTH/16.0", "floor($blurAmount*2.0)") with `names` ({WIDTH:
    ..., <input>: ...}, without the $s). Raises ValueError for one it can't evaluate."""
    text = str(expression).replace("$", "")
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as e:
        raise ValueError(f"can't read the size expression {expression!r}") from e

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.Name) and node.id in names:
            return names[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](walk(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            return _FUNCS[node.func.id](*(walk(a) for a in node.args))
        raise ValueError(f"can't evaluate {ast.unparse(node)!r} in the size expression {expression!r}")

    try:
        return float(walk(tree))
    except (TypeError, ZeroDivisionError, OverflowError) as e:
        raise ValueError(f"can't evaluate the size expression {expression!r}: {e}") from e


def _rgba(hex_color, alpha):
    return tuple(int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)) + (float(alpha),)


class Buffer:
    """A pass's target: two textures, the front one read, the back one drawn into, swapped after."""

    def __init__(self, ctx, size, dtype):
        self.size, self.dtype = size, dtype
        self.textures = [ctx.texture(size, 4, dtype=dtype) for _ in range(2)]
        self.fbos = [ctx.framebuffer(color_attachments=[t]) for t in self.textures]
        for fbo in self.fbos:
            fbo.clear()

    @property
    def front(self):
        return self.textures[0]

    def swap(self):
        self.textures.reverse()
        self.fbos.reverse()

    def release(self):
        for obj in (*self.fbos, *self.textures):
            obj.release()


def compile_errors(ctx, shader):
    """[(pass target, the GL compiler's log)] for the passes of `shader` (a module's
    manifest.shader) that don't compile in `ctx`: [] when all do. What File > Paste Shadertoy
    shader checks before it keeps one (GL work: on the frame thread)."""
    failed = []
    for p in shader.passes:
        try:
            ctx.program(vertex_shader=p.vertex, fragment_shader=p.fragment).release()
        except moderngl.Error as e:
            failed.append((p.target, str(e)))
    return failed


FIT = """uniform vec2 lumen_fit[4];
vec4 lumen_fitted(sampler2D s, vec2 fit, vec2 p) { return texture(s, p * fit); }
vec4 lumen_fitted(sampler2D s, vec2 fit, vec2 p, float bias) { return texture(s, p * fit, bias); }
"""
_READS = re.compile(r"\btexture\s*\(\s*iChannel([0-3])\s*,")
_TRY = (160, 90)            # the canvas a pass is tried on
_EDGE = 5                   # how many of its picture's right-hand columns are changed
_SMEARED, _FITTED = 0.25, (0.01, 0.1)       # the share of the canvas they reach: where they smear, and once fitted
_tried = {}                 # a pass's fragment shader -> what fits said of it


def fitted(fragment):
    """A Shadertoy pass's fragment shader with each texture(iChannelN, ...) scaled by lumen_fit[N]."""
    head, main = fragment.split("#define HW_PERFORMANCE 1\n", 1)
    return head + "#define HW_PERFORMANCE 1\n" + FIT + _READS.sub(r"lumen_fitted(iChannel\1, lumen_fit[\1],", main)


def fits(ctx, p):
    """Whether Shadertoy pass `p` needs its picture fitted to the canvas's width: the picture's
    right-hand edge smears over the canvas as it is written, and once fitted is there but doesn't
    (so an effect that means to smear is left alone). Tried once for each shader (GL work: on the frame thread)."""
    if p.fragment not in _tried:
        _tried[p.fragment] = bool(_READS.search(p.fragment.split("#define HW_PERFORMANCE 1\n", 1)[-1])) \
            and _reach(ctx, p, p.fragment) > _SMEARED and _FITTED[0] < _reach(ctx, p, fitted(p.fragment)) < _FITTED[1]
    return _tried[p.fragment]


def _reach(ctx, p, fragment):
    """The share of a small canvas that changes with the right-hand edge of the picture pass `p`,
    run as `fragment`, reads."""
    w, h = _TRY
    plain = np.full((h, w, 4), 128, np.uint8)
    edge = plain.copy()
    edge[:, -_EDGE:] = (255, 0, 0, 255)
    made, seen = [], []
    units = range(20, 24)                       # above any the graph's passes bind
    try:
        prog = ctx.program(vertex_shader=p.vertex, fragment_shader=fragment)
        vao = ctx.vertex_array(prog, [])
        out = ctx.texture(_TRY, 4)
        fbo = ctx.framebuffer(color_attachments=[out])
        sampler = ctx.sampler(filter=(moderngl.LINEAR, moderngl.LINEAR), repeat_x=False, repeat_y=False)
        made += [prog, vao, out, fbo, sampler]
        for name, v in {"iResolution": (float(w), float(h), 1.0), "iTime": 1.0, "iTimeDelta": 1 / 60, "iFrameRate": 60.0,
                        "iFrame": 60, "iChannelResolution": [(float(w), float(h), 1.0)] * 4,
                        "lumen_fit": [(h / w, 1.0)] * 4}.items():
            if prog.get(name, None) is not None:
                set_uniform(prog, name, v)
        for data in (plain, edge):
            tex = ctx.texture(_TRY, 4, data.tobytes())
            made.append(tex)
            for n, u in enumerate(units):
                if prog.get(f"iChannel{n}", None) is not None:
                    tex.use(u)
                    sampler.use(u)
                    prog[f"iChannel{n}"].value = u
            fbo.use()
            fbo.clear()
            vao.render(moderngl.TRIANGLES, vertices=3)
            seen.append(np.frombuffer(out.read(), np.uint8).reshape(h, w, 4)[..., :3].astype(int))
        for u in units:
            sampler.clear(u)
    except moderngl.Error:                      # it doesn't compile: _compile says so
        return 0.0
    finally:
        for obj in reversed(made):
            obj.release()
    return float((np.abs(seen[0] - seen[1]).max(-1) > 8).mean())


class ShaderService:
    """Runs an instance's shader (manifest.shader) before its pass; see the module docstring."""
    watched = False

    def __init__(self, graph):
        self.graph, self.ctx = graph, graph.ctx
        self.instance = None
        self.failed = None          # why it couldn't run: it then does nothing
        self.programs = None        # one per pass, compiled on the first run
        self.vaos = []
        self.buffers = {}           # buffer name -> Buffer
        self.converted = {}         # input port -> its texture, sRGB straight
        self.audio = {}             # audio input port -> the texture its shader reads (an Audio In's, or its own)
        self.resampled = {}         # audio input port -> its own texture, resampled from another picture
        self.images = {}            # imported image name -> texture
        self.samplers = {}
        self.black = None
        self.convert = self.convert_vao = None
        self.audio_convert = self.audio_convert_vao = None
        self.sample_rate = 44100.0  # iSampleRate: an Audio In's wired into an audio input, else Shadertoy's
        self.frames = 0             # FRAMEINDEX / iFrame
        self.last_time = None
        self.origin = None          # the time parameter's position at its first frame: TIME counts from it
        self.fired = {}             # an event input's trigger count as last run
        self.times = []             # times the passes ran (tests)
        self.first_unit, self.bound = 0, 0      # the texture units it bound samplers to

    # -------------------------------------------------------------------------- set-up
    def _find_instance(self):
        if self.instance is None:
            self.instance = next(i for i in self.graph.instances.values() if self in i.services)
        return self.instance

    def _compile(self, shader):
        ctx = self.ctx
        self.programs, self.vaos = [], []
        for n, p in enumerate(shader.passes):
            fragment = p.fragment
            if shader.dialect == "shadertoy" and fits(ctx, p):
                fragment = fitted(p.fragment)
                log.info("%s reads its picture by the canvas's height alone: fitted to its width", p.target)
            try:
                prog = self.graph.program(vertex_shader=p.vertex, fragment_shader=fragment)
            except moderngl.Error as e:
                which = f"pass {n + 1} ({p.target})" if len(shader.passes) > 1 else "the shader"
                raise moderngl.Error(f"{which} didn't compile: {e}") from None
            self.programs.append(prog)
            self.vaos.append(ctx.vertex_array(prog, []))
        self.convert = self.graph.program(vertex_shader=FULL_SCREEN, fragment_shader=CONVERT)
        self.convert_vao = ctx.vertex_array(self.convert, [])
        self.audio_convert = self.graph.program(vertex_shader=FULL_SCREEN, fragment_shader=AUDIO_CONVERT)
        self.audio_convert_vao = ctx.vertex_array(self.audio_convert, [])
        self.black = ctx.texture((1, 1), 4, dtype="f1", data=bytes(4))
        for name, path in shader.imported:
            self.images[name] = self._load_image(name, path)

    def _load_image(self, name, path):
        """An IMPORTED image as an RGBA8 texture (bottom row first), or a black pixel if it can't
        be read (the shader still runs)."""
        try:
            with Image.open(path) as im:
                im = im.convert("RGBA").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                return self.ctx.texture(im.size, 4, im.tobytes())
        except Exception:                           # a missing or unreadable file reads black
            return self.ctx.texture((1, 1), 4, dtype="f1", data=bytes(4))

    def _sampler(self, filter_, wrap):
        key = (filter_, wrap)
        if key not in self.samplers:
            f = moderngl.NEAREST if filter_ == "nearest" else moderngl.LINEAR
            r = wrap == "repeat"
            self.samplers[key] = self.ctx.sampler(filter=(f, f), repeat_x=r, repeat_y=r)
        return self.samplers[key]

    # -------------------------------------------------------------------------- each frame
    def uniforms(self, params, unit):
        if self.failed is not None:
            return {}
        inst = self._find_instance()
        shader = inst.manifest.shader
        try:
            if self.programs is None:
                self._compile(shader)
            result = self._run(inst, shader, params, unit + 1)
        except Exception as e:
            self.failed = str(e)
            self.first_unit = unit
            self.after(inst, params, False)
            raise
        sampler = self._sampler("linear", "clamp")
        result.use(unit)
        sampler.use(unit)
        self.first_unit, self.bound = unit, max(self.bound, unit + 1)
        return {"shader_result": unit, "shader_opaque": int(shader.dialect == "shadertoy")}

    def _audio_layouts(self, inst, shader):
        """{input port: its audio layout} (AUDIO_LAYOUTS) for this frame: the channels that say so,
        and a Shadertoy channel reading an input wired straight from an Audio In."""
        out = {}
        for ch in (*shader.channels, *(c for p in shader.passes for c in p.channels)):
            port = ch.port if ch.source[0] == "choice" else ch.source[1] if ch.source[0] == "input" else None
            if port is None:
                continue
            if ch.audio:
                out[port] = ch.audio
            elif shader.dialect == "shadertoy" and self._audio_in(inst, port) is not None:
                out.setdefault(port, "shadertoy")
        return out

    def _audio_in(self, inst, port):
        """The Audio In service (audio_host.py) whose output is wired straight into `port`, or None."""
        source = inst.wires.get(port)
        if source is None or self.graph.bypassed(self.graph.instances[source[0]]):     # (bypassed: it gives nothing)
            return None
        return next((s for s in self.graph.instances[source[0]].services if isinstance(s, AudioInService)), None)

    def _audio_input(self, inst, port, layout, unit):
        """An audio input's texture for this frame (see the module docstring), or None unwired."""
        service = self._audio_in(inst, port)
        native = service.native(layout) if service is not None else None
        if native is not None:
            return native
        wire = self.graph.wire_texture(inst, port)
        if wire is None:
            return None
        size = AUDIO_LAYOUTS[layout]
        tex = self.resampled.get(port)
        if tex is None or tex.size != size:
            if tex is not None:
                tex.release()
            tex = self.resampled[port] = self.ctx.texture(size, 4, dtype="f4")
        fbo = self.ctx.framebuffer(color_attachments=[tex])
        wire[0].use(unit)
        self.audio_convert["wire"].value = unit
        self.audio_convert["wire_plug"].value = 1
        self.audio_convert["target_size"].value = tuple(float(v) for v in size)
        fbo.use()
        self.audio_convert_vao.render(moderngl.TRIANGLES, vertices=3)
        fbo.release()
        return tex

    def _convert_inputs(self, inst, unit, shader, size):
        """Each wired picture input, as sRGB values with straight alpha (see CONVERT) at `size`
        (the module's pass's), and each audio input in its layout."""
        layouts = self._audio_layouts(inst, shader)
        self.audio = {}
        self.sample_rate = 44100.0
        for port in inst.manifest.inputs:
            if port.id in layouts:
                service = self._audio_in(inst, port.id)
                if service is not None and service.audio is not None and service.audio.samplerate:
                    self.sample_rate = float(service.audio.samplerate)     # iSampleRate: what its bins span
                tex = self._audio_input(inst, port.id, layouts[port.id], unit)
                if tex is not None:
                    self.audio[port.id] = tex
                continue
            wire = self.graph.pass_input(inst, port.id)     # at `size`: CONVERT reads it texel for texel
            tex = self.converted.get(port.id)
            if tex is not None and (wire is None or tex.size != size):     # (Half size was switched)
                tex.release()
                del self.converted[port.id]
                tex = None
            if wire is None:
                continue
            if tex is None:
                tex = self.converted[port.id] = self.ctx.texture(size, 4, dtype="f2")
            fbo = self.ctx.framebuffer(color_attachments=[tex])
            wire[0].use(unit)
            self.convert["wire"].value = unit
            self.convert["wire_kind"].value = wire[1]
            self.convert["wire_plug"].value = 1
            fbo.use()
            self.convert_vao.render(moderngl.TRIANGLES, vertices=3)
            fbo.release()

    def _sizes(self, shader, size, inputs):
        """Each pass's (width, height): its expressions' (their WIDTH and HEIGHT are `size`'s), else `size`."""
        w, h = size
        names = {"WIDTH": w, "HEIGHT": h, **inputs}
        out = []
        for p in shader.passes:
            pw = evaluate(p.width, names) if p.width else w
            ph = evaluate(p.height, names) if p.height else h
            out.append((max(1, int(pw)), max(1, int(ph))))
        return out

    def _input_values(self, shader, params):
        """{uniform name: value} for the ISF inputs, and their values by name for size expressions."""
        out = {}
        for i in shader.inputs:
            if i.kind == "float":
                out[i.name] = float(params[i.params[0]])
            elif i.kind == "bool":
                out[i.name] = bool(params[i.params[0]])
            elif i.kind == "long":
                choice = params[i.params[0]]
                p = self.instance.manifest.parameter(i.params[0])
                out[i.name] = int(i.values[p.choices.index(choice)])
            elif i.kind == "color":
                out[i.name] = _rgba(params[i.params[0]], params[i.params[1]])
            elif i.kind == "point2D":
                out[i.name] = (float(params[i.params[0]]), float(params[i.params[1]]))
            elif i.kind == "event":
                count = self.instance.values.targets.get(i.params[0], 0)
                out[i.name] = count != self.fired.get(i.name, count if self.frames else 0)
                self.fired[i.name] = count
        return out

    def _run(self, inst, shader, params, unit):
        ctx = self.ctx
        w, h = canvas = self.graph.pass_size(inst)     # what the shader sees as the canvas: half of it at half size
        self._convert_inputs(inst, unit, shader, canvas)
        position = float(params.get(shader.time, 0.0))
        if self.origin is None:
            self.origin = position
        now = position - self.origin
        delta = 0.0 if self.last_time is None else now - self.last_time
        self.last_time = now
        inputs = self._input_values(shader, params)
        sizes = self._sizes(shader, canvas, {k: v for k, v in inputs.items() if isinstance(v, (int, float))})
        for p, size in zip(shader.passes, sizes):
            dtype = "f4" if p.float else "f1"
            have = self.buffers.get(p.target)
            if have is None or have.size != size or have.dtype != dtype:
                if have is not None:
                    have.release()
                self.buffers[p.target] = Buffer(ctx, size, dtype)
        today = datetime.datetime.now()
        seconds = today.hour * 3600 + today.minute * 60 + today.second + today.microsecond / 1e6
        mouse = None
        if shader.mouse:
            x, y = params[shader.mouse[0]] * w, params[shader.mouse[1]] * h
            down = bool(params[shader.mouse[2]])
            mouse = (x, y, x if down else -x, y if down else -y)
        for index, (p, prog, vao) in enumerate(zip(shader.passes, self.programs, self.vaos)):
            target = self.buffers[p.target]
            values = {"TIME": now, "TIMEDELTA": delta, "FRAMEINDEX": self.frames, "PASSINDEX": index,
                      "DATE": (today.year, today.month, today.day, seconds),
                      "RENDERSIZE": tuple(float(v) for v in target.size), **inputs,
                      "iTime": now, "iTimeDelta": delta, "iFrame": self.frames,
                      "iFrameRate": 1.0 / delta if delta > 0 else 60.0,
                      "iResolution": (float(target.size[0]), float(target.size[1]), 1.0),
                      "iDate": (today.year, today.month - 1, today.day, seconds), "iSampleRate": self.sample_rate,
                      "iChannelTime": [now] * 4}
            if mouse is not None:
                values["iMouse"] = mouse
            resolutions, fit = [(0.0, 0.0, 0.0)] * 4, [(1.0, 1.0)] * 4
            used = unit
            for ch in (*shader.channels, *p.channels):
                tex = self._channel_texture(inst, ch, params)
                if ch.uniform.startswith("iChannel") and ch.uniform[8:].isdigit():
                    resolutions[int(ch.uniform[8:])] = (float(tex.size[0]), float(tex.size[1]), 1.0)
                    if any(tex is t for t in self.converted.values()):          # a picture input's
                        fit[int(ch.uniform[8:])] = (target.size[1] / target.size[0], 1.0)
                if prog.get(ch.uniform, None) is not None:
                    tex.use(used)
                    self._sampler(ch.filter, ch.wrap).use(used)
                    prog[ch.uniform].value = used
                    used += 1
                    self.bound = max(self.bound, used)
            values["iChannelResolution"], values["lumen_fit"] = resolutions, fit
            for name, v in values.items():
                if prog.get(name, None) is not None:
                    set_uniform(prog, name, v)
            fbo = target.fbos[1]
            fbo.use()
            vao.render(moderngl.TRIANGLES, vertices=3)
            target.swap()
        self.frames += 1
        self.times.append(now)
        return self.buffers[shader.passes[-1].target].front

    def _channel_texture(self, inst, ch, params):
        kind = ch.source[0]
        if kind == "choice":
            choice = params[ch.source[1]]
            if choice == CHOICE_INPUT:
                kind, ch = "input", Channel(ch.uniform, ("input", ch.port))
            elif choice == CHOICE_NONE:
                kind = "none"
            else:
                kind, ch = "buffer", Channel(ch.uniform, ("buffer", choice))
        if kind == "input":
            port = ch.source[1]
            if port in self.audio:
                return self.audio[port]
            return self.converted.get(port, self.black)
        if kind == "buffer":
            buf = self.buffers.get(ch.source[1])
            return buf.front if buf is not None else self.black
        if kind == "image":
            return self.images.get(ch.source[1], self.black)
        return self.black

    def port_uniforms(self, inst, params, unit, index):
        return {}

    def after(self, inst, params, on_air):
        """Unbind its sampler objects: they'd override the filtering of whatever the next pass
        binds on those units."""
        if self.samplers:
            any_sampler = next(iter(self.samplers.values()))
            for u in range(self.first_unit, self.bound):
                any_sampler.clear(u)
        self.bound = 0

    def idle(self, inst):
        pass

    def take_over(self, old):
        """A live edit: keep the buffers (a feedback shader's memory), frame count and time of
        `old`, this instance's service in the graph being replaced (it releases ours)."""
        if old.failed is None and old.programs is not None:
            self.buffers, old.buffers = old.buffers, self.buffers
            self.frames, self.last_time, self.fired = old.frames, old.last_time, dict(old.fired)
            self.origin = old.origin

    def reset(self):
        """After the warm-up: buffers cleared, FRAMEINDEX from 0 and no TIMEDELTA, as if it
        hadn't run."""
        for buf in self.buffers.values():
            for fbo in buf.fbos:
                fbo.clear()
        self.frames, self.last_time, self.origin, self.fired, self.times = 0, None, None, {}, []

    def release(self):
        for objs in (self.vaos, self.converted.values(), self.resampled.values(),
                     self.images.values(), self.samplers.values()):
            for obj in objs:
                obj.release()
        for buf in self.buffers.values():
            buf.release()
        for obj in (self.convert_vao, self.audio_convert_vao, self.black):
            if obj is not None:
                obj.release()
        self.graph.give_back(*(self.programs or []), self.convert, self.audio_convert)
        self.convert = self.audio_convert = self.convert_vao = self.audio_convert_vao = self.black = None
        self.programs, self.vaos, self.buffers, self.converted, self.images, self.samplers = None, [], {}, {}, {}, {}
        self.resampled, self.audio = {}, {}


PER_CHANNEL = ("iChannelResolution", "iChannelTime", "lumen_fit")     # Shadertoy's arrays and FIT's, one item a channel


def set_uniform(prog, name, value):
    """prog[name] = value. A per-channel array (PER_CHANNEL) gets only the items the driver kept:
    many (Mesa's, for one) keep an array only up to the last item the shader reads, so one that
    reads iChannelResolution[0] alone has an array of one, which the four channels' values don't fit."""
    u = prog[name]
    if name in PER_CHANNEL:
        value = value[:u.array_length] if u.array_length > 1 else value[0]
    u.value = value


def read_texture(texture):
    """A texture's RGBA as float32, top row first (tests)."""
    w, h = texture.size
    dtype = {"f1": np.uint8, "f2": np.float16, "f4": np.float32}[texture.dtype]
    data = np.frombuffer(texture.read(), dtype).reshape(h, w, 4).astype(np.float32)
    return (data / 255.0 if dtype is np.uint8 else data)[::-1]
