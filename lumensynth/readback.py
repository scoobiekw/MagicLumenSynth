"""Small frames read back from the GPU without waiting: what a Tracker measures and a Key picks
its colour and Otsu's level from (services.py: TrackerService; key_host.py: KeyService).

A Readback draws a wire every n-th pixel (n the whole step that brings the canvas to at most
tracking.WORK_WIDTH px wide: tracking.shrink's), over black, sRGB-encoded, into a small RGBA8
texture, and reads it into one of two pixel buffers without waiting, with a fence after (read).
The graph maps it at the start of a later frame, before that frame draws anything (collect, from
Graph.run: mapped after the frame's passes, a buffer waits for the driver to finish them, #505),
and only once its fence says the GPU is done (gl_sync.py): one not done yet waits for the next
frame, and take gives nothing new meanwhile, so the service keeps its last frame. What take gives
is a frame behind, more while the GPU is behind, by at most gl_sync.MAX_SKIPS frames. While both
buffers wait, read draws nothing and starts no copy. draw also copies a wire whole (step 1) into a
texture of the canvas's size, encoded the same way: a clean plate, or the frame before."""
import moderngl
import numpy as np

from . import gl_sync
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
    def __init__(self, graph, fences=None):
        ctx, (w, h) = graph.ctx, graph.size
        self.graph = graph
        self.step = max(1, -(-w // tracking.WORK_WIDTH))     # tracking.shrink's whole steps
        self.small_size = (max(1, w // self.step), max(1, h // self.step))
        self.texture = ctx.texture(self.small_size, 4, dtype="f1")
        self.fbo = ctx.framebuffer(color_attachments=[self.texture])
        self.program = graph.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + SHRINK)   # (programs.py)
        self.vao = ctx.vertex_array(self.program, [])
        reserve = self.small_size[0] * self.small_size[1] * 4
        self.buffers = [ctx.buffer(reserve=reserve) for _ in range(2)]     # kept: no buffer per read
        self.fences = gl_sync.fences() if fences is None else fences
        self.flight = []            # [(read number, buffer, fence, graph frame asked on)], oldest first
        self._reads = 0
        self.frame = None           # the small frame collect mapped, until take
        self.taken = None           # the read number of the last frame mapped
        self.taken_frame = None     # and the graph frame it was read on
        graph.readbacks.append(self)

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
        """Draw the wire small and start reading it back; the read's number (take's `taken` says
        when it, or a later one, has been mapped), or None if both buffers are still waiting."""
        free = [b for b in self.buffers if not any(b is buffer for _, buffer, _, _ in self.flight)]
        if not free:
            return None
        self.draw(texture, kind, self.fbo, self.step, unit)
        self.fbo.read_into(free[0], components=4, dtype="f1")   # into a pixel buffer: no wait
        self._reads += 1
        self.flight.append((self._reads, free[0], self.fences.fence(), self.graph.frame))
        return self._reads

    def collect(self):
        """Map the newest read the GPU is done with (Graph.run calls it before the frame draws
        anything); older ones are dropped unmapped. None done: nothing, unless the oldest is
        overdue (gl_sync.overdue), which is mapped anyway."""
        if not self.flight:
            return
        done = next((i for i in range(len(self.flight) - 1, -1, -1) if self.fences.done(self.flight[i][2])), None)
        if done is None:
            if not gl_sync.overdue(self.flight[0][3], self.graph.frame):
                return
            done = 0
            self.fences.delete(self.flight[0][2])
        number, buffer, _, asked = self.flight[done]
        for _, _, sync, _ in self.flight[:done]:
            self.fences.delete(sync)        # older than one done: done too, unasked
        self.flight = self.flight[done + 1:]
        w, h = self.small_size
        self.frame = np.frombuffer(buffer.read(), np.uint8).reshape(h, w, 4)[::-1, :, 2::-1]
        self.taken, self.taken_frame = number, asked

    def take(self):
        """The small frame collect mapped since the last take, (h, w, 3) uint8 BGR top row first,
        or None."""
        frame, self.frame = self.frame, None
        return frame

    def release(self):
        for _, _, sync, _ in self.flight:
            self.fences.delete(sync)
        self.flight = []
        if self in self.graph.readbacks:
            self.graph.readbacks.remove(self)
        for obj in (self.vao, self.fbo, self.texture, *self.buffers):
            obj.release()
        self.graph.give_back(self.program)
