"""PROTOTYPE (#25): a minimal LumenSynth graph runner. Throwaway; does not merge to main.

Every wire is one float texture (RGBA32F by default, RGBA16F to compare) at the graph's
single canvas size, tagged with a kind. A module is a manifest (ports, parameters) plus one
GLSL pass that writes all its outputs at once (MRT). The host draws one full-screen
triangle per module, in the order the modules were added (callers add them sorted).
"""
from dataclasses import dataclass, field

import moderngl

KINDS = {"picture": 0, "phase": 1, "coordinates": 2, "polarization": 3}

VERTEX = """
#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""


@dataclass
class Module:
    id: str
    inputs: list                    # input port ids
    outputs: list                   # (port id, kind) - first is main
    params: dict                    # id -> default
    fragment: str                   # GLSL: sampler <port>, ints plug_/kind_/pair_<port>, outputs in port order
    uniforms: callable = None       # (instance, t) -> {uniform: value}; params pass through as-is otherwise
    wire_meta: callable = None      # (instance, port) -> {"pair": bool}: what the host knows about a wire
    prepare: callable = None        # (instance) -> None, before the pass (host services, e.g. tables)
    after: callable = None          # (instance) -> None, after the pass (output modules: Spout send)
    output_dtype: str = None        # override wire dtype (Spout Out renders RGBA8)


@dataclass
class Wire:
    texture: moderngl.Texture
    kind: str
    meta: dict = field(default_factory=dict)


class Instance:
    def __init__(self, graph, module, name, params):
        self.graph, self.module, self.name = graph, module, name
        self.params = dict(module.params, **params)
        self.links = {}             # input port -> (instance, output port)
        self.state = {}             # host-side per-instance data (tables, senders)
        ctx = graph.ctx
        self.program = ctx.program(vertex_shader=VERTEX, fragment_shader=module.fragment)
        self.vao = ctx.vertex_array(self.program, [])
        dtype = module.output_dtype or graph.dtype
        self.outputs = {}
        for port, kind in module.outputs:
            tex = ctx.texture(graph.size, 4, dtype=dtype)
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self.outputs[port] = Wire(tex, kind)
        self.fbo = ctx.framebuffer(color_attachments=[w.texture for w in self.outputs.values()])
        self._u = {}
        for i, port in enumerate(module.inputs):
            self._set(port, i)

    def _set(self, name, value):
        u = self._u.get(name)
        if u is None:
            u = self.program.get(name, None)
            self._u[name] = u = False if u is None else u
        if u is not False:
            u.value = value

    def run(self, t):
        m = self.module
        if m.prepare:
            m.prepare(self)
        for i, port in enumerate(m.inputs):
            link = self.links.get(port)
            if link:
                src, out = link
                wire = src.outputs[out]
                wire.texture.use(i)
                self._set("plug_" + port, 1)
                self._set("kind_" + port, KINDS[wire.kind])
                self._set("pair_" + port, int(wire.meta.get("pair", False)))
            else:
                self.graph.dummy.use(i)
                self._set("plug_" + port, 0)
        self._set("resolution", self.graph.size)
        values = m.uniforms(self, t) if m.uniforms else self.params
        for k, v in values.items():
            self._set(k, v)
        self.fbo.use()
        self.vao.render(moderngl.TRIANGLES, vertices=3)
        if m.wire_meta:
            for port, w in self.outputs.items():
                w.meta = m.wire_meta(self, port)
        if m.after:
            m.after(self)


class Graph:
    def __init__(self, ctx, size, dtype="f4"):
        self.ctx, self.size, self.dtype = ctx, tuple(size), dtype
        self.instances = []
        self.dummy = ctx.texture((1, 1), 4, dtype="f4")

    def add(self, module, name, **params):
        inst = Instance(self, module, name, params)
        self.instances.append(inst)
        return inst

    def connect(self, src, out_port, dst, in_port):
        dst.links[in_port] = (src, out_port)

    def run(self, t, queries=None):
        """One frame. queries: optional {instance name: moderngl time query}."""
        for inst in self.instances:
            if queries is not None:
                with queries[inst.name]:
                    inst.run(t)
            else:
                inst.run(t)

    def release(self):
        for inst in self.instances:
            st = inst.state.get("sender")
            if st:
                st.releaseSender()
            inst.fbo.release()
            for w in inst.outputs.values():
                w.texture.release()
            inst.vao.release()
            inst.program.release()
        self.dummy.release()
