"""The graph runner: a patch's instances on the GPU.

Every wire is one RGBA32F texture at the canvas size, tagged with the kind its output port
declares; an output feeding several inputs is one texture. Each instance is one full-screen
pass that writes all its outputs at once (MRT, in the manifest's output order). Instances run
in wire order (a patch is acyclic for now).

What a module's fragment shader sees (the host puts this in front of its GLSL):
  #version 330 core; KIND_PICTURE, KIND_PHASE, KIND_COORDINATES, KIND_POLARIZATION
  uniform vec2 resolution     canvas width, height in px
  uniform float time          seconds on the host's clock
  uniform float beat          the master clock's beat count, continuous (42.5: half way from
                              beat 42 to 43); it never jumps, also across a change of source
  uniform float bpm           the master clock's tempo (gliding to a new source's)
  uniform int beats_per_bar   the bar's length in beats (the bar is beat / beats_per_bar)
  per input port <p>:         uniform sampler2D in_<p>; uniform int plug_<p> (1 when wired),
                              kind_<p> (the wire's KIND_*), pair_<p> (1 when the wire is a phase
                              pair). Read a wired input with texelFetch at
                              gl_FragCoord; check plug_<p> first (unplugged, in_<p> is 1x1 black).
  per parameter <id>:         float (rate parameters: the accumulated position; floats glide),
                              int (choice index, toggle 0/1, trigger: times fired) or vec3
                              (colour, linear Rec.709)
  per field-driven <id>:      float drive_<id>(float v) = v + depth x the scalar reading of the
                              wire into <id> at this pixel (v when unwired). The host declares
                              its field_<id> sampler and plug_/kind_/depth_<id> uniforms.
  float lumen_scalar(vec4 v, int kind)   a wire's value read as one number: Picture its
                              luminance (Rec.709), Phase its first phase in cycles, Coordinates
                              the distance from the canvas centre, Polarization its retardance.
  per host service:           what the service sets (services.py)
The module declares its own uniforms and its outputs (layout(location = i) out vec4).
"""
from dataclasses import dataclass, field

import moderngl
import numpy as np

from .manifest import KINDS, ManifestError
from .params import Values
from .services import SERVICES

VERTEX = """#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

PRELUDE = "#version 330 core\n" + "".join(
    f"const int KIND_{k.upper()} = {i};\n" for i, k in enumerate(KINDS)) + """uniform vec2 resolution;
uniform float time;
uniform float beat;
uniform float bpm;
uniform int beats_per_bar;
float lumen_scalar(vec4 v, int kind) {
    if (kind == KIND_PICTURE) return dot(v.rgb, vec3(0.2126, 0.7152, 0.0722));
    if (kind == KIND_COORDINATES) return length(v.rg);
    return v.r;
}
"""

DRIVE = """uniform sampler2D field_{p};
uniform int plug_{p};
uniform int kind_{p};
uniform float depth_{p};
float drive_{p}(float v) {{
    if (plug_{p} == 0) return v;
    return v + depth_{p} * lumen_scalar(texelFetch(field_{p}, ivec2(gl_FragCoord.xy), 0), kind_{p});
}}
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
    values: Values                                  # its parameters (params.py)
    links: dict = field(default_factory=dict)       # input port or field-driven parameter ->
                                                    # (instance id, output port)
    outputs: dict = field(default_factory=dict)     # output port -> Wire
    services: list = field(default_factory=list)    # host services (services.py)
    program: moderngl.Program = None
    vao: moderngl.VertexArray = None
    fbo: moderngl.Framebuffer = None


def _ordered(instances):
    """Instances so that each comes after everything wired into it."""
    done, order = set(), []
    pending = list(instances.values())
    while pending:
        ready = [i for i in pending if all(src in done for src, _ in i.links.values())]
        if not ready:
            raise ManifestError("the patch's wires form a loop (feedback loops aren't supported yet)")
        for inst in ready:
            order.append(inst)
            done.add(inst.id)
        pending = [i for i in pending if i.id not in done]
    return order


class Graph:
    """A loaded patch, ready to run frames on `ctx` at `size`."""

    def __init__(self, ctx, size, instances):
        self.ctx, self.size = ctx, tuple(size)
        self.empty = ctx.texture((1, 1), 4, dtype="f4")       # what an unplugged input reads
        self.instances = {i.id: i for i in instances}
        self.order = _ordered(self.instances)
        try:
            for inst in self.order:
                self._build(inst)
        except Exception:
            self.release()
            raise

    def _build(self, inst):
        m = inst.manifest
        try:
            drives = "".join(DRIVE.format(p=p.id) for p in m.parameters if p.field)
            inst.program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + drives + m.fragment)
        except moderngl.Error as e:
            raise ManifestError(f"module {m.id} {m.version} didn't compile: {e}") from e
        inst.vao = self.ctx.vertex_array(inst.program, [])
        for port in m.outputs:
            tex = self.ctx.texture(self.size, 4, dtype="f4")
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            inst.outputs[port.id] = Wire(tex, port.kind)
        inst.fbo = self.ctx.framebuffer(color_attachments=[w.texture for w in inst.outputs.values()])
        for unit, name in enumerate(self._samplers(m)):
            self._set(inst, name, unit)
        inst.services = [SERVICES[name](self.ctx) for name in m.services]

    @staticmethod
    def _samplers(m):
        """The sampler uniforms of a module in texture-unit order, with the port they read."""
        return {**{"in_" + p.id: p.id for p in m.inputs}, **{"field_" + p.id: p.id for p in m.parameters if p.field}}

    @staticmethod
    def _set(inst, name, value):
        if name in inst.program:
            inst.program[name].value = value

    def advance(self, dt, beats=0.0):
        """Move every glide and rate parameter on by dt seconds, over which the master clock
        moved on `beats` beats."""
        for inst in self.instances.values():
            inst.values.advance(dt, beats)

    def run(self, time, beat=0.0, bpm=120.0, beats_per_bar=4):
        for inst in self.order:
            self._run(inst, time, beat, bpm, beats_per_bar)

    def _run(self, inst, time, beat, bpm, beats_per_bar):
        m = inst.manifest
        for unit, port in enumerate(self._samplers(m).values()):
            link = inst.links.get(port)
            wire = self.instances[link[0]].outputs[link[1]] if link else None
            (wire.texture if wire else self.empty).use(unit)
            self._set(inst, "plug_" + port, int(wire is not None))
            self._set(inst, "kind_" + port, KINDS.index(wire.kind) if wire else 0)
            self._set(inst, "pair_" + port, int(bool(wire and self._pair(link))))
        self._set(inst, "resolution", (float(self.size[0]), float(self.size[1])))
        self._set(inst, "time", float(time))
        self._set(inst, "beat", float(beat))
        self._set(inst, "bpm", float(bpm))
        self._set(inst, "beats_per_bar", int(beats_per_bar))
        for p in m.parameters:
            v = inst.values.current(p)
            if p.field:
                self._set(inst, "depth_" + p.id, inst.values.depths[p.id])
            if p.type == "choice":
                v = p.choices.index(v)
            elif p.type == "toggle":
                v = int(bool(v))
            elif p.type == "color":
                v = srgb_to_linear(v)
            self._set(inst, p.id, v)
        for service in inst.services:
            for name, v in service.uniforms(inst.values.now(), len(self._samplers(m))).items():
                self._set(inst, name, v)
        inst.fbo.use()
        inst.fbo.clear()
        inst.vao.render(moderngl.TRIANGLES, vertices=3)

    def _pair(self, link):
        src = self.instances[link[0]]
        return next(p for p in src.manifest.outputs if p.id == link[1]).carries_pair(src.values.now())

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
            for service in inst.services:
                service.release()
        self.empty.release()
