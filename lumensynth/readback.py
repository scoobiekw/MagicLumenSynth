"""Small frames read back from the GPU without waiting: what a Tracker measures and a Key picks
its colour and Otsu's level from (services.py: TrackerService; key_host.py: KeyService).

A Readback draws a wire every n-th pixel (n the whole step that brings the canvas to at most
tracking.WORK_WIDTH px wide: tracking.shrink's), over black, sRGB-encoded, into a small RGBA8
texture, and reads it into one of two pixel buffers without waiting (read). The next frame maps
that buffer (take), by when the GPU is long done, so neither the frame thread nor the GPU stalls:
what take gives is a frame behind. draw also copies a wire whole (step 1) into a texture of the
canvas's size, encoded the same way: a clean plate, or the frame before."""
import moderngl
import numpy as np

from . import tracking
from .prelude import PRELUDE

VERTEX = """#version 330 core
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

SHRINK = """uniform sampler2D picture;
uniform int plug;
uniform int kind;
uniform ivec2 step_px;
out vec4 small;
void main() {
    vec4 v = plug == 1 ? lumen_picture(texelFetch(picture, ivec2(gl_FragCoord.xy) * step_px, 0), kind) : vec4(0.0);
    small = vec4(lumen_encode_srgb(v.rgb), 1.0);
}
"""


class Readback:
    def __init__(self, graph):
        ctx, (w, h) = graph.ctx, graph.size
        self.graph = graph
        self.step = max(1, -(-w // tracking.WORK_WIDTH))     # tracking.shrink's whole steps
        self.small_size = (max(1, w // self.step), max(1, h // self.step))
        self.texture = ctx.texture(self.small_size, 4, dtype="f1")
        self.fbo = ctx.framebuffer(color_attachments=[self.texture])
        self.program = graph.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + SHRINK)   # (programs.py)
        self.vao = ctx.vertex_array(self.program, [])
        reserve = self.small_size[0] * self.small_size[1] * 4
        self.buffers = [ctx.buffer(reserve=reserve) for _ in range(2)]
        self._next, self.pending = 0, None      # the buffer read into last frame, mapped this one

    def draw(self, texture, kind, fbo, step, unit=0):
        """The wire (texture, its KIND_*) drawn into fbo, every `step`-th pixel, sRGB-encoded
        over black, reading it at texture `unit`."""
        texture.use(unit)
        self.program["picture"].value = unit
        self.program["plug"].value = 1
        self.program["kind"].value = kind
        self.program["step_px"].value = (step, step)
        fbo.use()
        self.vao.render(moderngl.TRIANGLES, vertices=3)

    def read(self, texture, kind, unit=0):
        """Draw the wire small and start reading it back; the buffer it goes into (take maps it)."""
        self.draw(texture, kind, self.fbo, self.step, unit)
        buffer = self.buffers[self._next]
        self.fbo.read_into(buffer, components=4, dtype="f1")   # into a pixel buffer: no wait
        self.pending, self._next = buffer, 1 - self._next
        return buffer

    def take(self):
        """The small frame read last frame, (h, w, 3) uint8 BGR top row first, or None."""
        if self.pending is None:
            return None
        w, h = self.small_size
        frame = np.frombuffer(self.pending.read(), np.uint8).reshape(h, w, 4)[::-1, :, 2::-1]
        self.pending = None
        return frame

    def release(self):
        for obj in (self.vao, self.fbo, self.texture, *self.buffers):
            obj.release()
        self.graph.give_back(self.program)
