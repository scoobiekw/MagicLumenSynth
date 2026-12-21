"""The window's previews: downscaled pictures of instances' main outputs, read back from the one
native pipeline (the graph is never re-run in the page).

Previews.request(sizes) draws each instance's main output at a preview size on the GPU and
starts reading it back into a pixel buffer, with a fence after (gl_sync.py); collect() (a frame or
more later, before that frame's draws: mapping a buffer after them makes the frame thread wait for
the GPU to finish them, #505) returns them as uint8 sRGB RGB arrays, top row first, those the GPU
is done with: one not done waits for the next collect, unless overdue (gl_sync.overdue).
Pixel buffers once read are kept for the next readback of their size (give_back), so a readback
doesn't make a new one each time. Each preview pixel is the
mean of up to 8 x 8 canvas pixels, so fine lines average to grey rather than alias into false
moire. Wires show as their kind's standard reading as a picture (graph.PRELUDE's
lumen_picture), composited over black. Must run on the thread that runs the host's frames.
"""
import numpy as np

from . import gl_sync
from .graph import PRELUDE
from .manifest import KINDS
from .services import VERTEX

DOWNSCALE = PRELUDE + """uniform sampler2D source;
uniform int source_kind;
uniform vec2 scale;                 // canvas px per preview px
out vec4 color;
void main() {
    vec2 base = (gl_FragCoord.xy - 0.5) * scale;
    ivec2 n = ivec2(clamp(ceil(scale), vec2(1.0), vec2(8.0)));
    ivec2 limit = textureSize(source, 0) - 1;
    vec4 sum = vec4(0.0);
    for (int j = 0; j < n.y; j++)
        for (int i = 0; i < n.x; i++) {
            ivec2 p = clamp(ivec2(base + (vec2(i, j) + 0.5) * scale / vec2(n)), ivec2(0), limit);
            sum += lumen_picture(texelFetch(source, p, 0), source_kind);
        }
    vec3 c = clamp(sum.rgb / float(n.x * n.y), 0.0, 1.0);       // premultiplied: over black
    c = mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
    color = vec4(c, 1.0);
}
"""


def fit(size, box):
    """`size` scaled down to fit in `box` (width, height; None: full size), at least 1 x 1."""
    w, h = size
    s = min(1.0, box[0] / w, box[1] / h) if box else 1.0
    return max(1, round(w * s)), max(1, round(h * s))


SPARE = 4           # pixel buffers kept, once read, for the next readbacks of their size
SPARE_SIZES = 8     # sizes kept so (a Viewer pane being resized asks for a new size each frame)


class Previews:
    def __init__(self, ctx, fences=None):
        self.ctx = ctx
        self.fences = gl_sync.fences() if fences is None else fences
        self.program = ctx.program(vertex_shader=VERTEX, fragment_shader=DOWNSCALE)
        self.vao = ctx.vertex_array(self.program, [])
        self.targets = {}           # size -> (texture, framebuffer)
        self.pending = []           # [(key, size, buffer, frame, fence)] being read back
        self.spare = {}             # bytes -> [pixel buffers already read], the size used last last

    def _target(self, size):
        if size not in self.targets:
            tex = self.ctx.texture(size, 4, dtype="f1")
            self.targets[size] = (tex, self.ctx.framebuffer(color_attachments=[tex]))
        return self.targets[size]

    def request(self, graph, sizes, frame):
        """Start reading back previews of the last frame (number `frame`): sizes is {key:
        (instance id, box)} or {key: (instance id, box, output port)} (else its main output), box
        as fit() takes it. Instances not in the graph, or without that output, are skipped."""
        for key, (iid, box, *port) in sizes.items():
            inst = graph.instances.get(iid)
            outputs = inst.manifest.outputs if inst else ()
            port = port[0] if port else (outputs[0].id if outputs else None)
            wire = graph.shown(iid, port) if inst and port else None    # behind a bypass: what it passes on
            if wire is None:
                continue
            size = fit(graph.size, box)
            _, fbo = self._target(size)
            wire.texture.use(0)
            self.program["source"].value = 0
            self.program["source_kind"].value = KINDS.index(wire.kind)
            self.program["scale"].value = (graph.size[0] / size[0], graph.size[1] / size[1])
            fbo.use()
            self.vao.render(vertices=3)
            buf = self._buffer(size[0] * size[1] * 3)
            fbo.read_into(buf, components=3, alignment=1)          # into a pixel buffer: no wait
            self.pending.append((key, size, buf, frame, self.fences.fence()))

    def _buffer(self, nbytes):
        spare = self.spare.pop(nbytes, None)
        if not spare:
            return self.ctx.buffer(reserve=nbytes)
        self.spare[nbytes] = spare                  # used last: kept longest
        return spare.pop()

    def give_back(self, buf):
        """A pixel buffer request() made (also one a GpuReadback took over), read: kept for the
        next readback of its size, or released."""
        spare = self.spare.pop(buf.size, [])
        self.spare[buf.size] = spare
        if len(spare) < SPARE:
            spare.append(buf)
        else:
            buf.release()
        while len(self.spare) > SPARE_SIZES:        # the size used longest ago
            for old in self.spare.pop(next(iter(self.spare))):
                old.release()

    def done(self, sync, asked, frame):
        """Whether a readback asked for on frame `asked`, with fence `sync`, is mapped at `frame`:
        the GPU is done with it, or it is overdue (its fence is forgotten). frame None: always."""
        if frame is not None and not gl_sync.overdue(asked, frame):
            return self.fences.done(sync)
        self.fences.delete(sync)
        return True

    def collect(self, frame=None):
        """{key: (uint8 (h, w, 3) sRGB, frame)} for what request() started that is done at
        `frame` (None: all of it, waiting for the GPU if need be). Call it before the frame's
        draws (see above)."""
        out, keep = {}, []
        for key, (w, h), buf, asked, sync in self.pending:
            if not self.done(sync, asked, frame):
                keep.append((key, (w, h), buf, asked, sync))
                continue
            out[key] = (np.frombuffer(buf.read(), np.uint8).reshape(h, w, 3)[::-1].copy(), asked)
            self.give_back(buf)
        self.pending = keep
        return out

    def release(self):
        for _, _, buf, _, sync in self.pending:
            self.fences.delete(sync)
            buf.release()
        self.pending = []
        for spare in self.spare.values():
            for buf in spare:
                buf.release()
        self.spare = {}
        for tex, fbo in self.targets.values():
            fbo.release()
            tex.release()
        self.targets = {}
        self.vao.release()
        self.program.release()

