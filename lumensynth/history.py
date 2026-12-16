"""Module history (scoobiekw/MagicLumenSynth#272): past frames of one of a module's inputs or of its
own main output, kept on the GPU for its shader to read by age.

A manifest asks for them (manifest.py):

  "history": [{"id": "past", "of": "<input port id>" | "output", "frames": n | "<float id>",
               "max_frames": n, "port": "<output port id>"}]

`of` is an input port (not a growing row) or "output", the module's main output as it was drawn,
or with `port` that output of the module (rendered every frame, though nothing else reads it), so
a module can keep a loop of its own apart from what it shows (the Feedback: scoobiekw/MagicLumenSynth#258).
`frames` is a fixed count, or a float parameter of the module that sets it (rounded, 1 at least);
`max_frames` caps it (needed with a parameter; with a count it defaults to the count). The host
adds manifest.HISTORY_PRECISION to a module that keeps history: how each frame is stored, per instance.

Each history is a ring of frames: one texture array, a layer a frame, written by a small pass that
draws into a layer (gl_Layer). It holds one frame more than its length: an input history writes
this frame's input into it before the module's pass (so the shader also reads age 0, the input
now), an output history writes the pass's main output into it after; either way the pass never
reads the layer being written, so running it again in the same frame (an output read for the
first time: graph.read) reads what it read the first time. A ring starts empty and fills from the
first frame it sees (an input history reads the input now until it holds more); a new instance, a
patch switch or a canvas resize (a patch load), and a change of length or precision start it
again. A live edit keeps it (Graph.take_over).

A module's service can hold its histories for a frame (services.Service.holds_history: a Delay's
Freeze): nothing is written, so they neither move on nor fill, and age 1 stays the last frame
written (an input history's age 0, not written, reads as 1).

The shader sees, for each history <id> (graph.py puts this in front of its GLSL):
  vec4 history_<id>(float age)            this pixel, `age` frames ago: 1 is the last frame, 2 the
                                          one before (an input history's 0 is the input now). A
                                          fractional age blends the frames either side (in linear
                                          light); an age past what is held reads the oldest frame
                                          held, one under the least the least (1, or an input's 0).
                                          An output history reads transparent black while it
                                          holds nothing.
  vec4 history_<id>(float age, vec2 at)   the same at `at`, in canvas px as gl_FragCoord (the
                                          edges clamp; half resolution is read bilinear)
  int history_<id>_count                  past frames held so far (0 .. the length)
What a history holds is the wire as it was (an input's raw texel, whatever its kind); 8-bit sRGB
clamps to 0..1 and encodes the colour, which suits pictures only.

Memory is counted against the host's budget (File > Settings, settings.read_history: 2 GB as it
comes). A module whose histories would take the total over it gets none: it passes its main input
through, as a failed module does, with refusal()'s message, and tries again each frame (a lower
length or precision, or a larger budget, lets it run).
"""
from dataclasses import dataclass

FLOAT16, SRGB8, FLOAT16_HALF, SRGB8_HALF = "float16", "srgb8", "float16_half", "srgb8_half"
PRECISIONS = (FLOAT16, SRGB8, FLOAT16_HALF, SRGB8_HALF)
LABELS = {FLOAT16: "16-bit float", SRGB8: "8-bit sRGB", FLOAT16_HALF: "16-bit float, half resolution",
          SRGB8_HALF: "8-bit sRGB, half resolution"}       # the page's (app: choice_labels)
MAX_FRAMES = 2047               # a history's most frames: with the one written, GL 4's least GL_MAX_ARRAY_TEXTURE_LAYERS
GB = 1024 ** 3
LINEAR, TRIANGLES = 0x2601, 0x0004     # GL's (moderngl.LINEAR, moderngl.TRIANGLES): no moderngl import here
DEFAULT_BUDGET = 2 * GB         # bytes (settings.DEFAULT_HISTORY)


@dataclass(frozen=True)
class History:
    id: str
    of: str                     # an input port's id, or "output"
    frames: object              # a whole number, or the id of the float parameter that sets it
    max_frames: int
    port: str = None            # of "output": the output port kept, None for the main output

    def length(self, values):
        """How many frames it keeps, for an instance's parameter values."""
        if isinstance(self.frames, int):
            return self.frames
        return min(max(int(round(values[self.frames])), 1), self.max_frames)


def half(precision):
    return precision in (FLOAT16_HALF, SRGB8_HALF)


def srgb(precision):
    return precision in (SRGB8, SRGB8_HALF)


def frame_size(size, precision):
    """A stored frame's (width, height) in px: the canvas's, or half of it rounded up."""
    w, h = size
    return ((w + 1) // 2, (h + 1) // 2) if half(precision) else (int(w), int(h))


def frame_bytes(size, precision):
    """The GPU memory one stored frame of a `size` canvas takes: RGBA at 2 bytes a channel, or 1."""
    w, h = frame_size(size, precision)
    return w * h * 4 * (1 if srgb(precision) else 2)


def readable(n):
    """Bytes as the page shows them: whole MB under a GB, else GB to a tenth ("2 GB", "3.1 GB")."""
    if n < GB:
        return f"{round(n / 1024 ** 2)} MB"
    return f"{n / GB:.1f}".rstrip("0").rstrip(".") + " GB"


def refusal(label, need, budget, used):
    """Why a module (`label`, as Instance.label) gets no history: it needs `need` bytes, with
    `used` held by other modules, over `budget`."""
    others = f" ({readable(used)} of it in use by other modules)" if used else ""
    return (f"{label} needs {readable(need)} of history, over the {readable(budget)} budget{others}: "
            "lower the length or precision, or raise the budget in Settings")


def declarations(histories):
    """The GLSL a module with these histories sees in front of its own (the module docstring)."""
    return (DECODE if histories else "") + "".join(READ.format(id=h.id) for h in histories)


DECODE = """vec3 lumen_decode_srgb(vec3 c)
{
    return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c));
}
"""

READ = """uniform sampler2DArray lumen_history_{id};
uniform int history_{id}_count;
uniform int lumen_history_{id}_now;
uniform int lumen_history_{id}_layers;
uniform int lumen_history_{id}_least;
uniform int lumen_history_{id}_srgb;
vec4 lumen_history_{id}_layer(int age, vec2 uv)
{{
    int layer = lumen_history_{id}_now - age;
    if (layer < 0) layer += lumen_history_{id}_layers;
    vec4 v = texture(lumen_history_{id}, vec3(uv, float(layer)));
    if (lumen_history_{id}_srgb == 1) v.rgb = lumen_decode_srgb(v.rgb);
    return v;
}}
vec4 history_{id}(float age, vec2 at)
{{
    int least = lumen_history_{id}_least, most = history_{id}_count;
    if (least > most) return vec4(0.0);
    float a = clamp(age, float(least), float(most));
    int lo = int(floor(a));
    vec2 uv = at / resolution;
    vec4 v = lumen_history_{id}_layer(lo, uv);
    float f = a - float(lo);
    return f > 0.0 ? mix(v, lumen_history_{id}_layer(min(lo + 1, most), uv), f) : v;
}}
vec4 history_{id}(float age)
{{
    return history_{id}(age, gl_FragCoord.xy);
}}
"""

# What a module reads for a history it holds no ring for (in the warm-up, or refused): nothing.
NONE = {"history_{id}_count": 0, "lumen_history_{id}_least": 1, "lumen_history_{id}_now": 0,
        "lumen_history_{id}_layers": 1, "lumen_history_{id}_srgb": 0}

WRITE_VERTEX = """#version 330 core
void main()
{
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

WRITE_GEOMETRY = """#version 330 core
layout(triangles) in;
layout(triangle_strip, max_vertices = 3) out;
uniform int layer;
void main()
{
    for (int i = 0; i < 3; i++) {
        gl_Layer = layer;
        gl_Position = gl_in[i].gl_Position;
        EmitVertex();
    }
    EndPrimitive();
}
"""

# One frame into a ring's layer: the source as it is, or the mean of each 2 x 2 (half resolution),
# sRGB-encoded for 8 bits (alpha stays linear). Unplugged, transparent black.
WRITE_FRAGMENT = """#version 330 core
uniform sampler2D source;
uniform int plugged;
uniform int halved;
uniform int encoded;
out vec4 frame;
vec3 encode(vec3 c)
{
    c = clamp(c, 0.0, 1.0);
    return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
}
void main()
{
    ivec2 p = ivec2(gl_FragCoord.xy);
    vec4 v = vec4(0.0);
    if (plugged == 1 && halved == 1) {
        ivec2 last = textureSize(source, 0) - 1, q = p * 2;
        v = 0.25 * (texelFetch(source, min(q, last), 0) + texelFetch(source, min(q + ivec2(1, 0), last), 0)
                    + texelFetch(source, min(q + ivec2(0, 1), last), 0) + texelFetch(source, min(q + 1, last), 0));
    } else if (plugged == 1) {
        v = texelFetch(source, p, 0);
    }
    frame = encoded == 1 ? vec4(encode(v.rgb), clamp(v.a, 0.0, 1.0)) : v;
}
"""


class Writer:
    """The pass that writes a frame into a ring's layer: one per graph, compiled when first used."""

    def __init__(self, graph):
        self.graph = graph
        self.program = graph.program(vertex_shader=WRITE_VERTEX, geometry_shader=WRITE_GEOMETRY,
                                     fragment_shader=WRITE_FRAGMENT)
        self.vao = graph.ctx.vertex_array(self.program, [])

    def release(self):
        self.vao.release()
        self.graph.give_back(self.program)


class Ring:
    """One history's frames: `length` of them (and the one being written) at `precision`, for a
    `size` canvas; `of` is the history's (an input's frames include the one now)."""

    def __init__(self, ctx, size, length, precision, of):
        self.size, self.length, self.precision, self.of = tuple(size), length, precision, of
        self.layers = length + 1
        self.texture = ctx.texture_array((*frame_size(size, precision), self.layers), 4,
                                         dtype="f1" if srgb(precision) else "f2")
        self.texture.filter = (LINEAR, LINEAR)
        self.texture.repeat_x = self.texture.repeat_y = False
        self.fbo = ctx.framebuffer(color_attachments=[self.texture])
        self.now = 0                # the layer this frame is written into
        self.count = 0              # past frames held
        self.frame = None           # the graph's frame `now` is for
        self.wrote = False          # whether `now` holds that frame yet

    @property
    def spec(self):
        return self.size, self.length, self.precision

    @property
    def bytes(self):
        return self.layers * frame_bytes(self.size, self.precision)

    def begin(self, frame):
        """Start the graph's frame number `frame` (again: nothing changes): what the last frame
        wrote becomes the past."""
        if frame == self.frame:
            return
        if self.wrote:
            self.now = (self.now + 1) % self.layers
            self.count = min(self.count + 1, self.length)
        self.frame, self.wrote = frame, False

    def clear(self):
        """Start empty again (an Effect back from rest, graph.py): no past frame held; the frames
        fill from the next one written, as a new ring's do."""
        self.count, self.wrote = 0, False

    def write(self, writer, source):
        """Write the texture `source` (a wire's; None: unplugged) as this frame's."""
        p = writer.program
        p["layer"].value = self.now
        p["source"].value = 0
        p["plugged"].value = int(source is not None)
        p["halved"].value = int(half(self.precision))
        p["encoded"].value = int(srgb(self.precision))
        if source is not None:
            source.use(0)
        self.fbo.use()                          # left bound: every pass binds its own (graph.py)
        writer.vao.render(TRIANGLES, vertices=3)
        self.wrote = True

    def uniforms(self, hid, unit):
        """The shader's uniforms for reading it as history `hid`, its array on texture `unit`."""
        self.texture.use(unit)
        return {f"lumen_history_{hid}": unit, f"history_{hid}_count": self.count,
                f"lumen_history_{hid}_now": self.now, f"lumen_history_{hid}_layers": self.layers,
                f"lumen_history_{hid}_least": 1 if self.of == "output" or not self.wrote else 0,
                f"lumen_history_{hid}_srgb": int(srgb(self.precision))}

    def release(self):
        self.fbo.release()
        self.texture.release()
