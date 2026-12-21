"""The Key module's service (#219; services.py lists it as "key"): its matte, drawn before its
pass, and the small frame it picks its key colour and Otsu's level from.

Before the pass, the matte is drawn into a one-channel texture of the canvas's size, in the key
definitions the Key shares with the Tracker (shaders/LumenKey.glsl), on the picture over black,
sRGB-encoded, as the Tracker keys it:

    chroma      ramp(distance): the colour's distance from the key colour in the Y'CbCr chroma
                plane, keyed out up to tolerance and kept from tolerance + softness, linearly
                between (over(distance, tolerance + softness / 2, softness)); the key colour is screen's green (#00b140) or blue
                (#0047bb), or key_colour when screen is picked
    luma        band(Y, low, high, low_soft, high_soft, keep outside); with auto, Otsu's level of
                the last small frame's luminance (tracking.otsu, as the Tracker's auto) in place
                of low: the Tracker's brightness key at the same settings keys the same pixels
    difference  ramp(distance), as chroma's: the colour's distance from the clean plate's,
                in encoded R, G, B over sqrt 3 (0..1); with no clean plate, everything is kept

then clip_black and clip_white (the matte stretched so that clip_black goes to 0 and clip_white
to 1), then grow (a positive grow takes the most of the matte over a square reaching that far
each way, a negative one the least, so a hard edge moves out or in by it), then blur (the matte
averaged over a square reaching that far each way), each in two passes, across and down. grow and
blur are in half the canvas's height, rounded to whole px. The pass (key.frag) inverts it and
draws the outputs.

After the pass, its Picture is read back small (readback.py) without waiting: a later frame
maps it before its draws, once the GPU is done with it, and keeps it for pick and, with auto,
Otsu's level. With auto that is every frame; for pick alone, every PICK_EVERY-th (mapping it costs
the frame thread a third of a millisecond). pick(x, y) is the colour
(tracking.colour_at) of the last small frame at a point (-1..+1, +y down), for the host's
/lumensynth/<key>/pick, which a click on a Viewer showing the Key sends. clean_plate copies the
Picture (sRGB-encoded) into a plate texture at once; clear_plate forgets it. The plate lives as
long as the service and isn't kept in the patch.

Sets:
  sampler2D key_matte   the matte, before invert
  vec3 key_rgb          the key colour in use, sRGB-encoded
  int key_despills      1 for a chroma key (the pass takes the spill out)
"""
import math

import moderngl

from . import tracking
from .prelude import PRELUDE
from .prelude import shared_shader
from .readback import VERTEX
from .readback import Readback

SCREENS = {"green": "#00b140", "blue": "#0047bb"}       # screen's presets (chroma key green and blue)
KEYS = ("chroma", "luma", "difference")
LUMEN_KEY = "LumenKey.glsl"

MATTE = """uniform sampler2D picture;
uniform int plug;
uniform int kind;
uniform sampler2D plate;
uniform int plated;
uniform int key;                    // 0 chroma, 1 luma, 2 difference
uniform vec3 key_rgb;
uniform float tolerance;
uniform float softness;
uniform float low;
uniform float high;
uniform float low_soft;
uniform float high_soft;
uniform int outside;
uniform float clip_black;
uniform float clip_white;
out float matte;

void main()
{
    ivec2 here = ivec2(gl_FragCoord.xy);
    vec4 v = plug == 1 ? lumen_picture(texelFetch(picture, here, 0), kind) : vec4(0.0);
    vec3 c = lumen_encode_srgb(v.rgb);
    float m;
    float from = tolerance + 0.5 * softness;    // keyed out up to tolerance, kept past tolerance + softness
    if (key == 0)
        m = lumen_key_over(lumen_key_chroma_distance(c, key_rgb), from, softness);
    else if (key == 1)
        m = lumen_key_band(lumen_key_luminance(c), low, high, low_soft, high_soft, outside == 1);
    else
        m = plated == 1 ? lumen_key_over(length(c - texelFetch(plate, here, 0).rgb) / sqrt(3.0), from, softness) : 1.0;
    if (clip_white > clip_black) m = clamp((m - clip_black) / (clip_white - clip_black), 0.0, 1.0);
    else m = m > clip_black ? 1.0 : 0.0;
    matte = m;
}
"""

SPREAD = """uniform sampler2D source;
uniform ivec2 direction;            // (1, 0) across, (0, 1) down
uniform int reach;                  // px each way
uniform int op;                     // 0 the most (grow), 1 the least (choke), 2 the mean (blur)
out float matte;

void main()
{
    ivec2 here = ivec2(gl_FragCoord.xy), last = ivec2(resolution) - 1;
    float most = 0.0, least = 1.0, sum = 0.0;
    for (int i = -reach; i <= reach; i++) {
        float m = texelFetch(source, clamp(here + direction * i, ivec2(0), last), 0).r;
        most = max(most, m);
        least = min(least, m);
        sum += m;
    }
    matte = op == 0 ? most : op == 1 ? least : sum / float(2 * reach + 1);
}
"""


def _encoded(hex_colour):
    return tuple(int(hex_colour[i:i + 2], 16) / 255.0 for i in (1, 3, 5))


def key_colour(params):
    """The key colour in use, "#rrggbb": screen's preset, or key_colour when it is picked."""
    return SCREENS.get(params["screen"], params["key_colour"])


def reach(value, height):
    """A length in half the canvas's height as whole px."""
    return int(math.floor(abs(value) * height * 0.5 + 0.5))


PICK_EVERY = 6      # frames between the small frames read back for pick alone (auto reads every frame)


def _set(program, **values):
    for name, value in values.items():
        if program.get(name, None) is not None:     # one the GLSL compiler dropped is passed over (`in` walks them all)
            program[name].value = value


class KeyService:
    """A Key's matte, its readback and its clean plate (see the module docstring)."""
    watched = False

    def __init__(self, graph):
        self.graph = graph
        ctx = graph.ctx
        self.readback = Readback(graph)
        self.mattes = [ctx.texture(graph.size, 1, dtype="f2") for _ in range(2)]
        for t in self.mattes:
            t.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.matte_fbos = [ctx.framebuffer(color_attachments=[t]) for t in self.mattes]
        self.plate_texture = ctx.texture(graph.size, 4, dtype="f1")
        self.plate_fbo = ctx.framebuffer(color_attachments=[self.plate_texture])
        self.plated = False
        lumen_key = shared_shader(LUMEN_KEY)
        self.matte_program = graph.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + lumen_key + MATTE)
        self.spread_program = graph.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + SPREAD)
        self.matte_vao = ctx.vertex_array(self.matte_program, [])
        self.spread_vao = ctx.vertex_array(self.spread_program, [])
        self._fired = None                  # the plate Triggers' counts, as last seen
        self.last_frame = None              # the last small frame mapped (BGR), for pick and auto
        self.level = None                   # Otsu's level of last_frame, with auto
        self._since = 0                     # frames since a small frame was last read back

    def _owner(self):
        return next(i for i in self.graph.instances.values() if self in i.services)

    def _plate_triggers(self, params):
        counts = (params["clean_plate"], params["clear_plate"])
        clean, clear = (self._fired is not None and a != b for a, b in zip(counts, self._fired or counts))
        self._fired = counts
        return clean, clear

    def _spread(self, src, op, reach_px, unit):
        """Two passes of `op` over the matte in mattes[src], across then down; back in mattes[src]."""
        size = self.graph.size
        for direction in ((1, 0), (0, 1)):
            self.mattes[src].use(unit)
            _set(self.spread_program, source=unit, direction=direction, reach=reach_px, op=op,
                 resolution=(float(size[0]), float(size[1])))
            self.matte_fbos[1 - src].use()
            self.spread_vao.render(moderngl.TRIANGLES, vertices=3)
            src = 1 - src
        return src

    def uniforms(self, params, unit):
        inst = self._owner()
        wire = self.graph.wire_texture(inst, "picture")
        clean, clear = self._plate_triggers(params)
        if clear:
            self.plated = False
        if clean and wire is not None:
            self.readback.draw(wire[0], wire[1], self.plate_fbo, 1, unit)
            self.plated = True
        texture, kind = wire if wire is not None else (self.graph.empty, 0)
        key = KEYS.index(params["key"])
        low = float(params["low"])
        if params["auto"] and self.level is not None:
            low = self.level
        rgb = _encoded(key_colour(params))
        texture.use(unit)
        (self.plate_texture if self.plated else self.graph.empty).use(unit + 1)
        _set(self.matte_program, picture=unit, plug=int(wire is not None), kind=kind, plate=unit + 1,
             plated=int(self.plated), key=key, key_rgb=rgb, tolerance=float(params["tolerance"]),
             softness=float(params["softness"]), low=low, high=float(params["high"]),
             low_soft=float(params["low_soft"]), high_soft=float(params["high_soft"]),
             outside=int(params["keep"] == "outside"), clip_black=float(params["clip_black"]),
             clip_white=float(params["clip_white"]))
        self.matte_fbos[0].use()
        self.matte_vao.render(moderngl.TRIANGLES, vertices=3)
        at = 0
        height = self.graph.size[1]
        grow = float(params["grow"])
        if reach(grow, height):
            at = self._spread(at, 0 if grow > 0 else 1, reach(grow, height), unit)
        if reach(params["blur"], height):
            at = self._spread(at, 2, reach(params["blur"], height), unit)
        self.mattes[at].use(unit)
        return {"key_matte": unit, "key_rgb": rgb, "key_despills": int(key == 0)}

    def pick(self, x, y):
        """The colour ("#rrggbb") of the last small frame at (x, y), -1..+1 with +y down, or None
        before one has been read back."""
        frame = self.last_frame
        return None if frame is None else tracking.colour_at(frame, x, y)

    def after(self, inst, params, on_air):
        if not on_air:                      # the warm-up, or an inspection
            return
        frame = self.readback.take()        # mapped before the frame's draws, once the GPU was done
        if frame is not None:
            self.last_frame = frame
            self.level = tracking.otsu(tracking.luminance(frame).ravel(), float(params["low"])) if params["auto"] else None
        wire = self.graph.wire_texture(inst, "picture")
        if wire is None:                    # nothing to pick from or level
            self.last_frame = self.level = None
            return
        self._since += 1
        if params["auto"] or self.last_frame is None or self._since >= PICK_EVERY:
            if self.readback.read(*wire) is not None:   # None: both buffers still waiting for the GPU
                self._since = 0

    def reset(self):
        pass

    def take_over(self, old):
        """A live edit keeps the clean plate (as long as the canvas is the same size), the last small
        frame and Otsu's level."""
        if old.plated and old.plate_texture.size == self.plate_texture.size:
            self.graph.ctx.copy_framebuffer(self.plate_fbo, old.plate_fbo)
            self.plated = True
        self._fired = old._fired
        self.last_frame, self.level = old.last_frame, old.level     # auto keeps its level meanwhile

    def idle(self, inst):
        pass

    def port_uniforms(self, inst, params, unit, index):
        return {}

    def release(self):
        self.readback.release()
        for obj in (self.matte_vao, self.spread_vao, *self.matte_fbos, *self.mattes, self.plate_fbo, self.plate_texture):
            obj.release()
        self.graph.give_back(self.matte_program, self.spread_program)
