"""The graph runner: a patch's instances on the GPU.

Every wire is one RGBA32F texture at the canvas size, tagged with the kind its output port
declares; an output feeding several inputs is one texture. Each instance is one full-screen
pass that writes all its outputs at once (MRT, in the manifest's output order). Instances run
in wire order (a patch is acyclic for now).

What a module's fragment shader sees (the host puts this in front of its GLSL):
  #version 330 core; KIND_PICTURE, KIND_PHASE, KIND_COORDINATES, KIND_POLARIZATION
  uniform vec2 resolution     canvas width, height in px
  uniform float time          seconds on the host's clock
  per input port <p>:         uniform sampler2D in_<p>; uniform int plug_<p> (1 when wired),
                              kind_<p> (the wire's KIND_*), pair_<p> (1 when the wire is a phase
                              pair). Read a wired input with texelFetch at
                              gl_FragCoord; check plug_<p> first (unplugged, in_<p> is 1x1 black).
  per parameter <id>:         float (rate parameters: the accumulated position), int (choice
                              index, toggle 0/1) or vec3 (colour, linear Rec.709)
The module declares its own uniforms and its outputs (layout(location = i) out vec4).
"""
from dataclasses import dataclass, field

import moderngl
import numpy as np

from .manifest import KINDS, ManifestError

VERTEX = """#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

PRELUDE = "#version 330 core\n" + "".join(
    f"const int KIND_{k.upper()} = {i};\n" for i, k in enumerate(KINDS)) + """uniform vec2 resolution;
uniform float time;

// The kinds' standard readings, for ports that don't special-case a kind. v is the wire's
// texel; a field's alpha is its coverage, and both readings are weighted by it.
vec4 as_picture(vec4 v, int kind)
{
    if (kind == KIND_PHASE)              // the fringes: amplitude x (1 + cos 2 pi phase) / 2
        return vec4(vec3(v.b * (0.5 + 0.5 * cos(6.28318530718 * v.r)) * v.a), v.a);
    if (kind == KIND_COORDINATES)        // x, y (-0.5..0.5) as red, green (0..1)
        return vec4((v.rg + 0.5) * v.a, 0.0, v.a);
    if (kind == KIND_POLARIZATION)       // between crossed polarizers: sin^2(pi retardance)
        return vec4(vec3(pow(sin(3.14159265359 * v.r), 2.0) * v.a), v.a);
    return v;                            // a picture is itself
}

float as_scalar(vec4 v, int kind)
{
    if (kind == KIND_PHASE) return v.r * v.a;                    // the phase in cycles
    if (kind == KIND_COORDINATES) return length(v.rg) * v.a;     // distance from the centre
    if (kind == KIND_POLARIZATION) return v.r * v.a;             // retardance in waves
    return dot(v.rgb, vec3(0.2126, 0.7152, 0.0722));             // luminance (Rec.709)
}
"""


def srgb_to_linear(hex_color):
    """'#rrggbb' (sRGB) -> linear r, g, b."""
    c = np.array([int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)])
    return tuple(float(v) for v in np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4))


@dataclass
class Wire:
    texture: moderngl.Texture
    kind: str


@dataclass
class Instance:
    id: str
    manifest: object
    params: dict                                    # real units
    links: dict = field(default_factory=dict)       # input port -> (instance id, output port)
    positions: dict = field(default_factory=dict)   # rate parameter -> accumulated position
    outputs: dict = field(default_factory=dict)     # output port -> Wire
    program: moderngl.Program = None
    vao: moderngl.VertexArray = None
    fbo: moderngl.Framebuffer = None


def _ordered(instances):
    """The order to run `instances` (a dict, in patch order) in, and the wires that close
    feedback loops, as {(instance id, input port)}: each instance comes after everything wired
    into it, except over those wires, which carry the previous frame. Where wires form a loop,
    the wires into the first instance in the patch that is on the loop close it."""
    done, order, feedback = set(), [], set()

    def waits_on(inst):
        return {src for port, (src, _) in inst.links.items() if src not in done and (inst.id, port) not in feedback}

    pending = list(instances.values())
    while pending:
        ready = [i for i in pending if not waits_on(i)]
        if not ready:
            for inst in pending:
                downstream, todo = set(), [inst.id]     # what inst's outputs reach this frame
                while todo:
                    here = todo.pop()
                    for other in pending:
                        if other.id not in downstream and here in waits_on(other):
                            downstream.add(other.id)
                            todo.append(other.id)
                closing = {port for port, (src, _) in inst.links.items() if src in downstream}
                if closing:
                    feedback |= {(inst.id, port) for port in closing}
                    break
            continue
        for inst in ready:
            order.append(inst)
            done.add(inst.id)
        pending = [i for i in pending if i.id not in done]
    return order, feedback


class Graph:
    """A loaded patch, ready to run frames on `ctx` at `size`."""

    def __init__(self, ctx, size, instances):
        self.ctx, self.size = ctx, tuple(size)
        self.empty = ctx.texture((1, 1), 4, dtype="f4")       # what an unplugged input reads
        self.instances = {i.id: i for i in instances}
        self.order, self.feedback = _ordered(self.instances)
        self.previous = {}      # (instance id, output port) read over a feedback wire -> last frame's copy
        try:
            for inst in self.order:
                self._build(inst)
            for iid, port in self.feedback:
                link = self.instances[iid].links[port]
                if link not in self.previous:
                    tex = self._texture()
                    self.previous[link] = (tex, self.ctx.framebuffer(color_attachments=[tex]))
        except Exception:
            self.release()
            raise

    def _build(self, inst):
        m = inst.manifest
        try:
            inst.program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + m.fragment)
        except moderngl.Error as e:
            raise ManifestError(f"module {m.id} {m.version} didn't compile: {e}") from e
        inst.vao = self.ctx.vertex_array(inst.program, [])
        for port in m.outputs:
            inst.outputs[port.id] = Wire(self._texture(), port.kind)
        inst.fbo = self.ctx.framebuffer(color_attachments=[w.texture for w in inst.outputs.values()])
        for unit, port in enumerate(m.inputs):
            self._set(inst, "in_" + port.id, unit)
        for p in m.parameters:
            if p.rate:
                inst.positions[p.id] = 0.0

    def _texture(self):
        tex = self.ctx.texture(self.size, 4, dtype="f4")
        tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        return tex

    @staticmethod
    def _set(inst, name, value):
        if name in inst.program:
            inst.program[name].value = value

    def advance(self, dt):
        """Move every rate parameter on by dt seconds at its current speed."""
        for inst in self.instances.values():
            for pid in inst.positions:
                inst.positions[pid] += inst.params[pid] * dt

    def run(self, time):
        for (iid, port), (_, fbo) in self.previous.items():     # keep last frame for the loops
            src = self.ctx.framebuffer(color_attachments=[self.instances[iid].outputs[port].texture])
            self.ctx.copy_framebuffer(fbo, src)
            src.release()
        for inst in self.order:
            self._run(inst, time)

    def _run(self, inst, time):
        m = inst.manifest
        for unit, port in enumerate(m.inputs):
            link = inst.links.get(port.id)
            wire = self.instances[link[0]].outputs[link[1]] if link else None
            if wire and (inst.id, port.id) in self.feedback:
                self.previous[link][0].use(unit)
            else:
                (wire.texture if wire else self.empty).use(unit)
            self._set(inst, "plug_" + port.id, int(wire is not None))
            self._set(inst, "kind_" + port.id, KINDS.index(wire.kind) if wire else 0)
            self._set(inst, "pair_" + port.id, int(bool(wire and self._pair(link))))
        self._set(inst, "resolution", (float(self.size[0]), float(self.size[1])))
        self._set(inst, "time", float(time))
        for p in m.parameters:
            v = inst.params[p.id]
            if p.rate:
                v = inst.positions[p.id]
            elif p.type == "choice":
                v = p.choices.index(v)
            elif p.type == "toggle":
                v = int(bool(v))
            elif p.type == "color":
                v = srgb_to_linear(v)
            self._set(inst, p.id, v)
        inst.fbo.use()
        inst.fbo.clear()
        inst.vao.render(moderngl.TRIANGLES, vertices=3)

    def _pair(self, link):
        src = self.instances[link[0]]
        return next(p for p in src.manifest.outputs if p.id == link[1]).carries_pair(src.params)

    def read(self, instance_id, port=None):
        """An instance's output (its main output by default): float32 RGBA, top row first."""
        inst = self.instances.get(instance_id)
        if inst is None:
            raise KeyError(f"no instance {instance_id!r} in the patch")
        port = port or inst.manifest.outputs[0].id
        if port not in inst.outputs:
            raise KeyError(f"{instance_id} has no output {port!r}")
        w, h = self.size
        data = np.frombuffer(inst.outputs[port].texture.read(), np.float32).reshape(h, w, 4)
        return data[::-1].copy()

    def release(self):
        for inst in self.instances.values():
            for obj in (inst.fbo, *(w.texture for w in inst.outputs.values()), inst.vao, inst.program):
                if obj is not None:
                    obj.release()
        for tex, fbo in self.previous.values():
            fbo.release()
            tex.release()
        self.empty.release()
