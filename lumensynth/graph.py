"""The graph runner: a patch's instances on the GPU.

Every wire is one RGBA float texture at the canvas size (32-bit; a picture's 16-bit where the
Quality says: quality.py), tagged with the kind its output port
declares; an output feeding several inputs is one texture. Each instance is one full-screen
pass that writes its outputs at once (MRT). Instances run in wire order; where wires form a
feedback loop, the wire that closes it carries the previous frame (transparent black on the
first), so each frame is acyclic. Only what is on air runs every frame, and what is only
previewed every preview_every-th (on_air.py): the other instances are idle; read() runs one whose
frame isn't this one's (and what feeds it) once.

An instance has pictures of its own only while it runs, and KEEP_IDLE frames after
(docs/adr/0018): one that is idle from the start, or longer, is bare. Its wires carry one black
picture all bare instances share, which nothing shows, and it is given its own, from the pool, before
the frame's passes when it runs again: that frame is drawn whole, so a cut to it shows it at once.
What a feedback wire comes into or leaves is never bare, nor is what a Router can put on one (never_bare): a
loop's memory is a picture.

A feedback wire's picture is a copy made before the frame's passes, of what the output it leaves
shows (behind bypasses and Routers' cuts as they are now). The copy is made only on a frame where
the instance the wire comes into runs and its pass shows the wire (scoobiekw/MagicLumenSynth#886:
a Matrix whose outputs that are read show other inputs doesn't); the first frame that reads it
again reads the frame before, as any other does, since the wire it is copied from still holds it.
Read after the frame (read(), a thumbnail) where nothing running read it, it is copied then, and
is this frame's.

Any output plugs into any input: the input sees the wire's kind and reads it by kind, through
the standard readings below where it doesn't special-case one.

Outputs nothing reads aren't rendered: an output is read when a wire takes it, when it is an
instance's main output (the previews show those), when a history keeps it (manifest "history"'s
"port") or once it has been read with read(). Each
instance is compiled for the outputs that are read; the others become plain variables, so the
compiler drops the work that only feeds them.

A module whose pass fails to compile or run passes its main input (its first) through to its
main output, its other outputs transparent black, and its error is in `errors`.

A bypassed instance (the host's Bypass parameter, manifest.BYPASS, on) has no pass at all: what
reads its main output reads the wire into its main input instead, as it is and with its kind
(nothing, where that is unwired or the module has no inputs: a bypassed source), and its other
outputs read as nothing. It costs the GPU nothing; its histories and services' memories hold
still, as an idle instance's do, and what feeds only its other inputs goes idle (on_air.py).

An Effect at rest (scoobiekw/MagicLumenSynth#541) is passed through the same way: a mixed module
whose Mix is 0 this frame (or whose "rests" parameter is at its low end: a Blur's Amount at 0,
scoobiekw/MagicLumenSynth#589) shows its input unchanged, so it has no pass while its main input is
wired from an output that draws a picture (itself, or behind bypasses: _draws_picture), none of its
other outputs is read (by a wire or Graph.read), and no feedback wire comes into it, nor leaves it
for a bypassed instance (so what reads through it never reads its own frame being drawn); never in
the warm-up, which draws it once. One a feedback wire leaves rests as any other
(scoobiekw/MagicLumenSynth#885): the wire carries what it passed on, a frame late as ever, so its
copy is of what the Effect passed on when it last ran, and on the frame it goes to rest, of what
it drew (_loop_shown). Its services idle as a bypassed instance's do. An Effect with a memory (histories: a
Feedback's trails, a Delay's frames) that was at Mix 0 on any frame, run or not (advance), starts
it empty when it next draws: its histories are cleared (Ring.clear) and its services reset, so
nothing of the picture from before comes back. An Effect whose manifest gives its neutral values
("rests" as an object: a Color, a Geometry; scoobiekw/MagicLumenSynth#887) is at rest the same way,
at any Mix, on a frame where every one of them is at its value as its pass would see it (a rate
standing at 0, no field wired to one) and it draws at full size: its pass, which returns its
input's texel as it is then, would draw its input bit for bit.

A module that cuts (manifest "cuts": a Mixer landed on one side, a Compositor showing one layer
alone; scoobiekw/MagicLumenSynth#884) is read the same way on a frame its picture is one of its
inputs exactly (Manifest.cut_to): it has no pass, and what reads it reads the wire into that
input, while that is wired from an output that draws a picture (_draws_picture), no feedback wire
comes into or leaves it and it draws at full size; never in the warm-up.

A Router's output (routers.py: a Bus router's bus, a Matrix's output) is a hard cut to the input it
selects, so it is read the same way where that input carries a picture: what reads the output
reads the wire into the selected input, and a Router all of whose outputs are read so has no
pass that frame (a Matrix draws only its other outputs). Its own pass draws an output only
where the input carries another kind (which the Router turns into its picture) or closes a
feedback loop (which reads the frame before); a Matrix's, only while something that runs this
frame reads that output (on_air.py's walk: a picker that selects it, a shown Viewer, an Output;
scoobiekw/MagicLumenSynth#886). One nothing reads keeps what it last drew, and is drawn on the
frame something reads it (by a Matrix that holds, too: once, _keeps_ports), or when it is read
after the frame (read(), a thumbnail).

What a module's fragment shader sees (the host puts this in front of its GLSL):
  #version 330 core; KIND_PICTURE, KIND_PHASE, KIND_COORDINATES, KIND_POLARIZATION
  uniform vec2 resolution     canvas width, height in px
  uniform float time          seconds on the host's clock
  uniform int seed            the instance's seed, 0 .. 2^31 - 1 (re-rolled for a variation)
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
                              (colour, linear Rec.709); text parameters are the host's only
  per field-driven <id>:      float drive_<id>(float v) = v + depth x the scalar reading of the
                              wire into <id> at this pixel (v when unwired). The host declares
                              its field_<id> sampler and plug_/kind_/depth_<id> uniforms.
  vec4 lumen_picture(vec4 v, int kind), float lumen_scalar(vec4 v, int kind):
                              a wire's standard readings, as a picture and as one number,
                              weighted by a field's coverage (see PRELUDE)
  float lumen_cos_cycles(float t): cos(2 pi t), accurate where a driver's cos isn't
  per history <id>:           vec4 history_<id>(float age), vec4 history_<id>(float age, vec2 at)
                              and int history_<id>_count: its past frames (manifest "history";
                              history.py says how they read, are kept and fill)
  per host service:           what the service sets (services.py)
The module declares its own uniforms and its outputs, each as
`layout(location = i) out vec4 <name>;` with i its index in the manifest's outputs.

A mixed module (manifest "mix", an Effect) doesn't see its Mix parameter: the host renames its
main() and runs it from its own, which then blends the main output over the main input's picture
(lumen_picture) by mix, on the premultiplied linear light the wires carry: input x (1 - mix) +
result x mix. Unplugged, the input is transparent black.

A module whose output grows (a Matrix router's) has a per-port pass: it declares one output,
`layout(location = 0)`, and runs once for each of its output ports that is read, each into that
port's wire. On each run it also sees
  uniform int port_index      the port's number (1 for <row>1)
  per per-port parameter <id>: port_<id>, that port's copy of it (as any parameter's type)
and each host service's port_uniforms for that port.

A module with several passes (manifest "passes") runs those before its own first, in order, each
into its target: two textures (16- or 32-bit float, linear filtering, edges clamped, the canvas's
size or, with a "scale", that much smaller, rounded up) made the
first time a pass draws it and kept (a target not drawn yet reads as 1x1 transparent black), so a pass that reads its own target reads it as the run before left it
(ping-pong). Each sees what the module's own pass sees (above), plus
  uniform int pass_index, pass_count    which run this is (0 ..) of how many this frame
and every pass, the module's own included, reads the targets as
  uniform sampler2D pass_<target>       what was last drawn into it (transparent black at first)
A pass with when_wired runs only while that output of the module (or one of those) is drawn (it is read, as above),
and one with when only while its parameters say (manifest.PrePass.runs); skipped, its target holds what it last drew. Targets are a frame's scratch, not a memory: the
passes run again whenever the module does (also a second time in a frame, for read()), and aren't
counted against the history budget. Graph.pre_runs counts their runs.

An instance that may hold (may_hold: no history, no pass reading its own target, a shader that
reads no clock (time, beat, bpm, beats_per_bar), only services that say they are still
(Service.still), no feedback wire coming into it: one that a feedback wire leaves may, the wire
then carrying the picture it kept) keeps last frame's picture and runs no pass, nor the Python
that sets its pass up, on a frame where its parameters (Graph.values, field depths, seed) and
what each of its inputs shows (the output behind bypasses and cuts, and that output's last draw;
a Router's only for the inputs it shows) are as they were when it last drew: its pass would draw
the same picture again. A receiver (Camera In, NDI In, OMT In, Texture In, Media) is still: it
receives before that is decided, and says whether a new frame came (Service.hold_key), so on a
frame with none it holds too. Anything that moves on its own (a Feedback, a Delay, MilkDrop, an
imported shader, a Modulator's parameter, an audio-reactive one) draws every frame, and so then
does everything downstream of it. The warm-up holds nothing, nor an edit's graph's first frame.
Graph.held is the instances that held on the last frame.

An instance at half size (the host's Half size, manifest.HALF_SIZE, on; scoobiekw/MagicLumenSynth#705)
draws at half the canvas's width and height, rounded up: its pass sees `resolution` and
gl_FragCoord at that size, reads each input made smaller first (a picture as the mean of each
2 x 2, other kinds texel by texel), and draws into textures of that size (Half), which are then
scaled up into its wires (a picture bilinear, other kinds nearest) for whatever reads them; an
output only its own history keeps isn't scaled up. Its pass targets and histories are at that
size too, and its histories keep what it drew before scaling up. So everything downstream (the
next module, Viewers, thumbnails, Outputs) reads canvas-size wires as ever. A service that draws
textures of its own (an imported shader's passes and buffers, shader_host.py, and a MilkDrop
preset's frames, milkdrop_host.py; #876) asks what its instance's pass draws at and reads
(pass_size, pass_input), so it works at half size too. A module that can't (half_refusal: a
Router or per-port pass, an FFGL plugin, a service that works at the canvas's size) draws at full
size, saying why in `errors`. Switching it starts its targets and histories again.

A module's histories are rings of textures on its instance (Instance.histories, history.Ring),
made on its first frame that isn't the warm-up and counted against history_budget (bytes, the
host's: File > Settings). A module they would take the total over gets none: it passes its main
input through with the reason in `errors` (Instance.refused) and tries again each frame. A live
edit carries them over (take_over); a new graph (a patch load, a resize) starts them empty.
"""
import functools
import logging
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from dataclasses import field

import moderngl
import numpy as np

from . import history
from . import matrix
from . import on_air
from . import routers
from .clock import ClockReading
from .frame_log import no_mark
from .gl_pool import Pool
from .gl_pool import texture_bytes
from .manifest import BYPASS
from .manifest import HALF_SIZE
from .manifest import HISTORY_PRECISION
from .manifest import KINDS
from .manifest import MIX
from .manifest import OUTPUT_SERVICES
from .measurements import Measurements
from .params import Values
from .prelude import PRELUDE
from .programs import Programs
from .receives import Receives
from .sends import Sends
from .services import SERVICES
from .services import VERTEX
from .services import SendService
from .services import Service
from .services import SourceService
from .transport import ShowReading

STAGE_WHITE = 5200.0            # K: the Stage white until the host or patch sets one

DRIVE = """uniform sampler2D field_{p};
uniform int plug_{p};
uniform int kind_{p};
uniform float depth_{p};
float drive_{p}(float v) {{
    if (plug_{p} == 0) return v;
    return v + depth_{p} * lumen_scalar(texelFetch(field_{p}, ivec2(gl_FragCoord.xy), 0), kind_{p});
}}
"""


_PLAIN = (int, float, bool, tuple)     # uniform values that compare cheaply and exactly (Graph._set)
_UNSET = object()
_KIND_INDEX = {kind: n for n, kind in enumerate(KINDS)}

_OUTPUT = re.compile(r"layout\s*\(\s*location\s*=\s*(\d+)\s*\)\s*out\s+vec4\s+(\w+)\s*;")


@functools.lru_cache(maxsize=1024)
def _variant(fragment, n_outputs, rendered):
    """`fragment` writing only the outputs at the indices `rendered` (renumbered in order); the
    others become plain variables, so the compiler drops the work that only feeds them."""
    found = []

    def declare(match):
        loc, name = int(match.group(1)), match.group(2)
        found.append(loc)
        return f"layout(location = {rendered.index(loc)}) out vec4 {name};" if loc in rendered else f"vec4 {name};"

    fragment = _OUTPUT.sub(declare, fragment)
    if sorted(found) != list(range(n_outputs)):
        raise moderngl.Error(f"the shader must declare its {n_outputs} outputs, in the manifest's order, "
                             "as layout(location = i) out vec4 <name>;")
    return fragment


PASS_RUN = "uniform int pass_index;\nuniform int pass_count;\n"   # a pass before a module's own: its run, of how many

_MAIN = re.compile(r"\bvoid\s+main\s*\(\s*(?:void\s*)?\)")

MIXED = """
uniform sampler2D lumen_dry;
uniform int lumen_dry_plug;
uniform int lumen_dry_kind;
uniform float lumen_mix;
void main()
{{
    lumen_effect();
    vec4 dry = lumen_dry_plug == 1
        ? lumen_picture(texelFetch(lumen_dry, ivec2(gl_FragCoord.xy), 0), lumen_dry_kind) : vec4(0.0);
    if ({out} != dry)       // where the effect left the input as it came, it stays so bit for bit, at any
        {out} = mix(dry, {out}, lumen_mix);     // mix: a value mixed with itself needn't come back (a rounding
                                                // off as a x (1 - mix) + a x mix; infinity as a + mix x (a - a))
}}
"""


@functools.lru_cache(maxsize=1024)
def _mixed(fragment):
    """`fragment` (a mixed module's) with its main output blended over its main input by the Mix
    parameter: its main() becomes lumen_effect(), run from the host's (MIXED)."""
    out = next((m.group(2) for m in _OUTPUT.finditer(fragment) if int(m.group(1)) == 0), None)
    if out is None or len(_MAIN.findall(fragment)) != 1:
        raise moderngl.Error("a mixed module's shader declares its main output at location 0 and one main()")
    return _MAIN.sub("void lumen_effect()", fragment) + MIXED.format(out=out)


def pass_sources(m, rendered):
    """The fragment shaders (whole texts) of the pass of a module `m` (a Manifest, as grown) that
    renders its outputs at the indices `rendered`, and of each pass before it (manifest "passes"):
    (its own, [each pass's]). What Graph._build compiles, and Host.precompile ahead of it. Raises
    moderngl.Error for a shader that doesn't declare its outputs as it must."""
    drives = "".join(DRIVE.format(p=p.id) for p in m.parameters if p.field)
    drives += history.declarations(m.history)
    drives += "".join(f"uniform sampler2D pass_{t};\n" for t in m.targets)
    fragment = (_variant(m.fragment, 1, (0,)) if m.per_port_pass
                else _variant(_mixed(m.fragment) if m.mix else m.fragment, len(m.outputs), tuple(rendered)))
    passes = []
    for n, p in enumerate(m.prepasses, 1):
        try:
            passes.append(PRELUDE + drives + PASS_RUN + _variant(p.fragment, 1, (0,)))
        except moderngl.Error as e:
            raise moderngl.Error(f"pass {n} ({p.target}): {e}") from e
    return PRELUDE + drives + fragment, passes


def vertex_source(m):
    """The vertex shader of a module `m`'s own pass (whole text): its manifest's, else the host's."""
    return PRELUDE + m.vertex if m.vertex else VERTEX


def _uniform(p, v):
    """A parameter's value as the shader sees it (not for text parameters)."""
    if p.type == "choice":
        return p.choices.index(v)
    if p.type == "toggle":
        return int(bool(v))
    if p.type == "color":
        return srgb_to_linear(v)
    return v


@functools.lru_cache(maxsize=256)
def srgb_to_linear(hex_color):
    """'#rrggbb' (sRGB) -> linear r, g, b. Remembered: a colour parameter asks every frame (#707)."""
    c = (int(hex_color[i:i + 2], 16) / 255.0 for i in (1, 3, 5))
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c)


@dataclass
class Wire:
    texture: moderngl.Texture
    kind: str


@dataclass
class Instance:
    id: str
    manifest: object
    values: Values                                  # its parameters (params.py)
    wires: dict = field(default_factory=dict)       # the wires in: input port or field-driven
                                                    # parameter -> (instance id, output port)
    name: str = ""                                  # the display name
    seed: int = 0                                   # 0 .. 2**31 - 1
    extra: dict = field(default_factory=dict)       # the patch's fields the host doesn't read
    wire_extra: dict = field(default_factory=dict)  # port in wires -> its wire's unread fields
    outputs: dict = field(default_factory=dict)     # output port -> Wire
    services: list = field(default_factory=list)    # host services (services.py)
    program: moderngl.Program = None
    vao: moderngl.VertexArray = None
    fbo: moderngl.Framebuffer = None
    port_fbos: dict = field(default_factory=dict)   # a per-port pass's: output port -> its framebuffer
    error: str = None                               # why its pass failed (it passes its main input through)
    kept: dict = field(default_factory=dict)        # an FFGL plugin's saved values its module has no
                                                    # parameter for, saved back as they were (host._kept)
    histories: dict = field(default_factory=dict)   # history id -> its frames (history.Ring)
    refused: str = None                             # why it holds no history: over the budget
    rested: bool = False                            # it was an Effect at rest (Graph.resting) when it last ran
    prepasses: list = field(default_factory=list)   # (program, vao) of each pass before its own (manifest "passes")
    targets: dict = field(default_factory=dict)     # target -> Target: what those passes draw into
    samplers: dict = field(default_factory=dict)    # its pass's sampler uniforms in texture-unit order -> the port
                                                    # each reads (Graph._samplers), as of its last build
    sent: tuple = None                              # (its values, its field depths) as its pass last had them
    uniforms: list = None                           # of its pass and each pass before it: (program, {name:
                                                    # uniform}, {name: the value it last set}) (Graph._claim)
    drew: tuple = None                              # what its pass last drew from (Graph._hold_key), or None
    sampler_names: tuple = ()                       # (port, plug_, kind_, pair_ uniform names) per sampler (_build)
    half: object = None                             # at half size (HALF_SIZE): its Half, else None
    target_size: tuple = None                       # the size its pass targets were made for (its pass's)

    def __post_init__(self):
        self.play(self.values)

    def play(self, values):
        """Play `values` (params.Values) from now on: its own, or as a live edit those of the instance
        it carries on for. A Matrix's outputs then take only what they offer (matrix.offers)."""
        self.values = values
        values.refuses = (lambda pid, v: matrix.is_output(pid) and not matrix.offers(self, pid, v)) \
            if matrix.is_matrix(self) else None

    @property
    def send(self):
        """Its send (an Output's SendService), or None if it isn't an Output."""
        return next((s for s in self.services if isinstance(s, SendService)), None)

    @property
    def label(self):
        """The module as an error names it: "Interference (interference 0.2.0)"."""
        m = self.manifest
        return f"{m.name} ({m.id} {m.version})"


@dataclass
class Target:
    """What a module's passes before its own draw into (manifest "passes"' "target"): two textures
    at the canvas's size (over the target's scale), so a pass reading its own target reads it as
    it was (ping-pong)."""
    textures: list
    fbos: list
    current: int = 0            # the one holding what was last drawn

    @property
    def texture(self):
        return self.textures[self.current]

    def release(self, pool):
        for fbo in self.fbos:
            pool.release_framebuffer(fbo)
        for tex in self.textures:
            pool.give_back(tex)


@dataclass
class Half:
    """An instance drawing at half size (HALF_SIZE): its textures at that size, from the pool."""
    size: tuple                 # (width, height): half the canvas's, rounded up
    ports: tuple                # the output ports its pass draws (as its framebuffer's attachments)
    outputs: dict               # output port -> the texture its pass draws it into
    fbo: object                 # its pass's framebuffer over those
    up: dict                    # output port -> a framebuffer over its wire, to scale it up into
    inputs: dict = field(default_factory=dict)     # sampler unit -> (texture, framebuffer): an input made smaller
    by_port: dict = field(default_factory=dict)    # input port -> that texture this frame (an input history's)

    @property
    def resolution(self):
        """Its pass's `resolution` uniform."""
        return float(self.size[0]), float(self.size[1])

    def release(self, pool):
        for fbo in (self.fbo, *self.up.values(), *(f for _, f in self.inputs.values())):
            pool.release_framebuffer(fbo)
        for tex in (*self.outputs.values(), *(t for t, _ in self.inputs.values())):
            pool.give_back(tex)


# The services a module may have and still draw at half size: what they set doesn't depend on the
# canvas's size, nor do they read or draw textures at it; or (shader and milkdrop, #876) the textures
# they draw and read are at the size their instance's pass draws at (Graph.pass_size, Graph.pass_input).
HALF_SIZE_SERVICES = frozenset({"feedback", "frame_step", "delay", "light", "strobe", "shader", "milkdrop"})

# Scales a texture to the framebuffer's size (`to`, px): a picture bilinear (to half size, the mean
# of each 2 x 2), another kind nearest, so a phase is never averaged across its wrap.
RESIZE = """#version 330 core
uniform sampler2D source;
uniform int smoothed;
uniform vec2 to;
out vec4 resized;
vec4 at(ivec2 i)
{
    return texelFetch(source, clamp(i, ivec2(0), textureSize(source, 0) - 1), 0);
}
void main()
{
    vec2 p = gl_FragCoord.xy * vec2(textureSize(source, 0)) / to;     // in the source's px
    if (smoothed == 0) {
        resized = at(ivec2(floor(p)));
        return;
    }
    vec2 t = p - 0.5, f = fract(t);
    ivec2 i = ivec2(floor(t));
    resized = mix(mix(at(i), at(i + ivec2(1, 0)), f.x), mix(at(i + ivec2(0, 1)), at(i + 1), f.x), f.y);
}
"""


def half_size(size):
    """Half of a canvas `size`, rounded up (as a pass target's "scale": 2)."""
    return tuple(max(1, -(-int(n) // 2)) for n in size)


def half_refusal(m):
    """Why a module `m` can't draw at half size (HALF_SIZE), or None where it can."""
    if {"router", "matrix"} & set(m.services):
        return f"{m.name} can't draw at half size: a Router cuts to its inputs' pictures, at the canvas's size"
    if m.per_port_pass:
        return f"{m.name} can't draw at half size: it draws each of its outputs in a pass of its own"
    if m.plugin is not None:
        return f"{m.name} can't draw at half size: an FFGL plugin draws at the canvas's size"
    other = [s for s in m.services if s not in HALF_SIZE_SERVICES]
    if other:
        return f"{m.name} can't draw at half size: its host service ({other[0]}) works at the canvas's size"
    return None


TARGET_DTYPES = {"rgba16f": "f2", "rgba32f": "f4"}

_CLOCK = re.compile(r"\b(?:time|beat|bpm|beats_per_bar)\b")     # the host's uniforms that move on their own
_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)


def _code(fragment):
    """GLSL `fragment` without its comments."""
    return _COMMENT.sub(" ", fragment)


@functools.lru_cache(maxsize=1024)
def _clocked(fragment):
    """Whether GLSL `fragment` names the clock's uniforms (its comments aside)."""
    return bool(_CLOCK.search(_code(fragment)))


def may_hold(manifest):
    """Whether an instance of `manifest` may keep last frame's picture while its parameters and
    inputs are unchanged (the module docstring): it draws (has outputs), is the host's own module
    folder's (not an imported shader or plugin, or a missing one's stand-in), keeps no history,
    none of its passes names the clock's uniforms or reads its own target (which holds what the
    frame before left in it), and each of its services is still (Service.still)."""
    m = manifest
    return (bool(m.outputs) and not m.hosted and m.missing is None and not m.history
            and not _clocked(m.fragment) and not _clocked(m.vertex)
            and not any(_clocked(p.fragment) or re.search(rf"\bpass_{p.target}\b", _code(p.fragment))
                        for p in m.prepasses)
            and all(getattr(SERVICES.get(name), "still", False) for name in m.services))


def target_shapes(m, size):
    """(size, dtype) of the textures the passes before a module `m`'s own draw into (two per
    target: Graph._target), on a `size` canvas."""
    targets = {}
    for p in m.prepasses:
        targets.setdefault(p.target, (tuple(max(1, -(-n // p.scale)) for n in size), TARGET_DTYPES[p.format]))
    return [shape for shape in targets.values() for _ in range(2)]


def _still(inst):
    """Whether a mixed instance shows its input unchanged this frame: its Mix at 0, or its
    manifest's "rests" parameter at its low end (a Blur's Amount at 0)."""
    return inst.values.current(MIX) <= 0 or inst.manifest.at_rest(inst.values.current)


def _passthrough(main_input, n_outputs):
    """A pass for a failed module: its main input to the main output, transparent black elsewhere."""
    src = "#version 330 core\n" + "".join(f"layout(location = {i}) out vec4 o_{i};\n" for i in range(n_outputs))
    if main_input:
        src += f"uniform sampler2D in_{main_input};\nuniform int plug_{main_input};\n"
    body = "".join(f"    o_{i} = vec4(0.0);\n" for i in range(1, n_outputs))
    first = (f"plug_{main_input} == 1 ? texelFetch(in_{main_input}, ivec2(gl_FragCoord.xy), 0) : vec4(0.0)"
             if main_input else "vec4(0.0)")
    return src + f"void main()\n{{\n    o_0 = {first};\n{body}}}\n"


def _ordered(instances):
    """The order to run `instances` (a dict, in patch order) in, and the wires that close
    feedback loops, as {(instance id, input port)}: each instance comes after everything wired
    into it, except over those wires, which carry the previous frame. Where wires form a loop,
    the wires into the first instance in the patch that is on the loop close it."""
    done, order, feedback = set(), [], set()

    def waits_on(inst):
        return {src for port, (src, _) in inst.wires.items() if src not in done and (inst.id, port) not in feedback}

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
                closing = {port for port, (src, _) in inst.wires.items() if src in downstream}
                if closing:
                    feedback |= {(inst.id, port) for port in closing}
                    break
            continue
        for inst in ready:
            order.append(inst)
            done.add(inst.id)
        pending = [i for i in pending if i.id not in done]
    return order, feedback


log = logging.getLogger(__name__)

KEEP_IDLE = 120     # frames an idle instance keeps its pictures: 2 s at 60, so a cut back soon after finds them
IDLE_LOOK = 30      # frames between looks for those idle longer
KEEP_ALL = os.environ.get("LUMENSYNTH_KEEP_PICTURES") == "1"    # every instance keeps its own, idle or not (ADR 0018)


class Graph:
    """A loaded patch, ready to run frames on `ctx` at `size`. Its Outputs send through `sends`
    (the host's senders, sends.py) and its source modules receive through `receives` (the
    host's receivers, receives.py). A DMX In reads DMX through `dmx`: called, it gives the
    host's DMX source (Host.dmx, dmx.DmxIn), or None. Its programs come from `programs` (the
    host's Programs, programs.py: an edit's graph takes the running graph's in place of compiling
    them again), or from its own; its wires' and pass targets' textures and framebuffers from
    `pool` (the host's gl_pool.Pool: the graph an edit replaced gave them back), or its own."""

    def __new__(cls, *args, **kwargs):
        # PROTOTYPE: LUMENSYNTH_WALK (kept_walk.py); imported here, since it imports this
        from . import kept_params  # noqa: PLC0415
        if cls is Graph and kept_params.LEVEL:
            from .kept_walk import graph_class  # noqa: PLC0415
            cls = graph_class()
        return object.__new__(cls)

    def __init__(self, ctx, size, instances, sends=None, receives=None, measurements=None, dmx=None,
                 picture_wires="f4", programs=None, pool=None):
        self.ctx, self.size = ctx, tuple(size)
        self._own_programs = programs is None
        self.programs = Programs(ctx) if programs is None else programs
        self._own_pool = pool is None
        self.pool = Pool(ctx) if pool is None else pool
        self.picture_wires = picture_wires      # a picture wire's texture: "f4" or "f2" (quality.py)
        self.dmx = dmx if dmx is not None else (lambda: None)
        self.measurements = Measurements() if measurements is None else measurements   # the host's
        self.sends = Sends() if sends is None else sends
        self.receives = Receives() if receives is None else receives
        self.on_air = True      # False in the warm-up: Outputs open their senders but don't send
        self.stage_white = STAGE_WHITE                        # K, the host's (Host.stage_white)
        self.blackout = 1.0     # the Outputs' level, the host's Blackout (blackout.py): 0 sends black
        self.empty = ctx.texture((1, 1), 4, dtype="f4")       # what an unplugged input reads
        self.instances = {i.id: i for i in instances}
        self.order, self.feedback = _ordered(self.instances)
        # the outputs read by a wire or read(), (instance id, output port): an Effect with any but its
        # main one read isn't at rest (resting)
        self.read_out = {source for inst in self.instances.values() for source in inst.wires.values()}
        # the instances a feedback wire comes into or leaves
        self.looped = {iid for iid, _ in self.feedback} | {self.instances[iid].wires[port][0] for iid, port in self.feedback}
        # the instances a feedback wire comes into: each reads last frame's copy (previous), which no
        # hold key tells apart and nothing may read through, so it neither holds nor rests
        self.closing = {iid for iid, _ in self.feedback}
        # an output a feedback wire leaves, (instance id, output port) -> the instances those wires come into
        self.loops = {}
        for iid, port in self.feedback:
            self.loops.setdefault(self.instances[iid].wires[port], set()).add(iid)
        # an instance a feedback wire leaves -> the instances those wires come into (resting)
        self.fed_back = {}
        for (iid, _), readers in self.loops.items():
            self.fed_back[iid] = self.fed_back.get(iid, set()) | readers
        self._resting = None    # while values are held: instance id -> resting(), worked out once
        # the instances that may keep last frame's picture (may_hold): none a feedback wire comes into
        self.holding = {iid for iid, i in self.instances.items() if iid not in self.closing and may_hold(i.manifest)}
        # the outputs something reads, (instance id, output port): wires, the previews, read()
        self.watched = {source for inst in self.instances.values() for source in inst.wires.values()}
        self.watched |= {(i.id, i.manifest.outputs[0].id) for i in self.instances.values()
                         if i.manifest.outputs}                                                 # the previews
        self.watched |= {(i.id, h.port) for i in self.instances.values() for h in i.manifest.history if h.port}
        self.previous = {}      # (instance id, output port) read over a feedback wire -> last frame's copy
        self._passed = {}       # such an output, of an Effect at rest when it last ran -> what it passed on then
        self._copied = {}       # such an output -> the frame its copy was last made on
        self._reading = None    # the outputs read in the round of passes running now (_run_these), or None: all
        self._undrawn = set()   # a Matrix's outputs, (instance id, port), its pass left out when it last ran
        self._current = {}      # a Matrix that may hold -> its outputs drawn since what it draws from last changed
        self.time = None        # the time of the last frame run
        self.frame_time = 0.0   # the time of the frame running now (services read it)
        self.ffgl = None        # the host's running FFGL plugin instances (ffgl_host.Pool)
        self.audio_settings = None  # callable: the Audio settings' device (Host.audio_settings), for Audio In
        self.clock = ClockReading()     # and the master clock's then
        self.show = ShowReading()       # and the Transport's (the show position: transport.py)
        self.compiles = 0       # shader programs compiled (warm-up and read() compile; frames don't)
        self.runs = {}          # instance id -> passes run, warm-up included
        self.pre_runs = {}      # instance id -> runs of the passes before its own (manifest "passes")
        self.port_runs = {}     # (instance id, output port) -> draws of that port by a per-port pass (a Matrix's)
        self.copies = {}        # (instance id, output port) -> times it was copied for the feedback wires it feeds
        self.watching = set()   # instance ids the window shows: they run with what feeds them (on_air.py)
        self.timer = None       # times each instance's passes (live.FrameCost: the Canvas wizard), or None
        self.mark = no_mark     # called with what runs next, an instance id or words (the frame log: Host.mark)
        self.readbacks = []     # the services' small readbacks (readback.py), collected before each frame's draws
        self.preview_every = 1  # previews (on_air.py) run every n-th frame (the Host's: its Quality)
        self.ran = set()        # the instance ids not idle on the last frame: on air or previewed
        self.held = set()       # those of them that kept last frame's picture, with no pass (may_hold)
        self.holds = {}         # instance id -> frames it held so
        self._draws = 0         # passes drawn, counted: draw numbers (drawn)
        self.drawn = {}         # instance id -> the number of its pass's last draw (what reads it holds on it)
        self.aired = set()      # those an Output sends (on_air.seen), set before a frame's passes: the tally (#396)
        self.sent = {}          # and the way there (on_air.sent): a new dict each frame, so any thread may read it
        self.retaken = set()    # the Bus routers a Take cut to the input they were on (the Host's, each frame)
        self.recut = set()      # those on air only through one of them: it cut from them, and back to them
        self.lit = set()        # those on air or previewed, the warm-up aside: the rest's tally is idle
        self._fresh = set()     # those whose outputs are this frame's: ran, or read (read()) since
        self.chosen = None      # the last Preview, (instance id, output port), for Viewers (viewers.py)
        self.map_selected = {}  # Mapping id -> the surface its editor has selected (the Host's)
        self.map_marks = {}     # Mapping id -> its editor's selected points, {"points", "keystone"} (the Host's)
        self.map_pointer = None     # the Outputs window's mouse on a wall, a mapping.Pointer (the Host's)
        self.scan_patterns = {}     # Mapping id -> the scan.Pattern a camera-mapping scan shows on it (the Host's)
        self.history_budget = history.DEFAULT_BUDGET     # bytes the histories may take (the Host's)
        self.frame = 0          # frames run (history.Ring.begin tells one from the next)
        self.heirs = set()      # in a live edit's warm-up: the id() of each service that takes an old one over after it
        self._warming = False   # in the warm-up: modules read no history (none is made yet)
        self._writer = None     # the pass that writes histories (history.Writer), made when first used
        self._frame_values = None   # instance id -> its values (Graph.values), while values_held is open
        self.frame_reads = None     # (instance id, output port) -> the wires it reads (on_air._reads), while it is open
        self.no_history = ctx.texture_array((1, 1, 1), 4, dtype="f2")      # what a module without its ring reads
        self._cutting = set()   # the Router outputs (instance id, port) _cut is working out now
        self._read_fbos = {}    # a texture's GL name -> a framebuffer to copy from it (a loop through a bypass)
        self._frame_uniforms = None     # (time, clock, ((name, value), ...)): the uniforms every pass sets alike
        self._memo = None       # while values are held: (through, _describe, bypassed, selected) worked out once
        self._resizer = None    # (program, vao) scaling a texture to a framebuffer (RESIZE), made when first used
        # the instances that always have pictures: a loop's, and what a Router can put on a feedback wire
        sources = {self.instances[iid].wires[port][0] for iid, port in self.feedback}
        self.never_bare = self.looped | on_air.reach(sources, lambda iid: (
            src for src, _ in self.instances[iid].wires.values()) if routers.of(self.instances[iid]) is not None else ())
        # those with none of their own (the module docstring): all others, until the warm-up or a frame runs them
        self.bare = set() if KEEP_ALL else {iid for iid, i in self.instances.items()
                                            if i.manifest.outputs and iid not in self.never_bare}
        self._short = False     # whether the card had no room for one's pictures (logged once)
        self.given = 0          # pictures given to instances as frames ran them (tests)
        self._black = {}        # dtype -> the picture the bare ones' wires carry
        self._scratch = {}      # (dtype, n) -> what they draw into in the warm-up (their n-th output of it)
        self._ran_at = {}       # instance id -> the frame it last ran on (_take_pictures)
        try:
            for inst in self.order:
                inst.services = [SERVICES[name](self) for name in inst.manifest.services]
                self._build(inst)
            for iid, port in self.feedback:
                source = self.instances[iid].wires[port]
                if source not in self.previous:
                    src = self.instances[source[0]].outputs[source[1]].texture
                    tex = self._texture(self.instances[source[0]].outputs[source[1]].kind)
                    self.previous[source] = (tex, self.pool.framebuffer([tex]), self.pool.framebuffer([src]))
        except Exception:
            self.release()
            raise

    def _build(self, inst):
        """(Re)compile inst's pass for the outputs something reads, and give them textures."""
        m = inst.manifest
        rendered = [i for i, port in enumerate(m.outputs) if (inst.id, port.id) in self.watched]
        self._release_pass(inst)
        if not m.outputs:                   # no pass (a Viewer): nothing to compile
            return
        if inst.error is None and inst.refused is None:
            try:
                fragment, passes = pass_sources(m, rendered)
                inst.program = self._program(fragment, vertex_source(m))
                for n, (p, text) in enumerate(zip(m.prepasses, passes), 1):
                    try:
                        prog = self._program(text)
                    except moderngl.Error as e:
                        raise moderngl.Error(f"pass {n} ({p.target}): {e}") from e
                    inst.prepasses.append((prog, self.ctx.vertex_array(prog, [])))
            except moderngl.Error as e:
                inst.error = f"{inst.label} didn't compile: {e}"
                self._release_pass(inst)
        if inst.error is not None or inst.refused is not None:
            inst.program = self._program(_passthrough(m.main_input, 1 if m.per_port_pass else len(rendered)))
        inst.vao = self.ctx.vertex_array(inst.program, [])
        self._picture(inst)
        inst.samplers = self._samplers(m)
        inst.sampler_names = tuple((port, "plug_" + port, "kind_" + port, "pair_" + port)
                                   for port in inst.samplers.values())
        self._claim(inst)
        for unit, name in enumerate(inst.samplers):
            self._set(inst, name, unit)
        for k, t in enumerate(m.targets):
            self._set(inst, "pass_" + t, len(inst.samplers) + len(m.history) + k)
        if m.mix:
            self._set(inst, "lumen_dry", 0)         # the main input's unit (in_<main input> is first)

    def _picture(self, inst):
        """The textures of inst's outputs that are read, and its framebuffers over them; a bare
        one's are the black picture, and no framebuffer."""
        ports = [p for p in inst.manifest.outputs if (inst.id, p.id) in self.watched]
        if inst.id in self.bare:
            inst.outputs = {p.id: Wire(self._shared(self._black, self._dtype(p.kind)), p.kind) for p in ports}
            return
        new = [p for p in ports if p.id not in inst.outputs]
        for port, tex in zip(new, self._textures([port.kind for port in new])):   # taken together: an MRT
            inst.outputs[port.id] = Wire(tex, port.kind)                            # pass's framebuffer is kept
        self._draw_into(inst, [inst.outputs[p.id].texture for p in ports])

    def _draw_into(self, inst, textures):
        """Have inst's pass draw its outputs that are read into `textures`, in their order."""
        if inst.manifest.per_port_pass:
            ports = [p.id for p in inst.manifest.outputs if (inst.id, p.id) in self.watched]
            inst.port_fbos = {port: self.pool.framebuffer([tex]) for port, tex in zip(ports, textures)}
        else:
            inst.fbo = self.pool.framebuffer(textures)

    def _shared(self, kept, dtype, *key):
        """The texture of `dtype` in `kept` (_black or _scratch), taken from the pool, black, if it isn't there."""
        at = (dtype, *key) if key else dtype
        if at not in kept:
            tex = kept[at] = self.pool.texture(self.size, dtype)
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self.pool.framebuffer([tex]).clear()
        return kept[at]

    def _give_pictures(self, ids):
        """Give the bare ones of `ids`, which run now, pictures of their own, black until they draw.
        Where the card has no room for them once the pool's spares are gone, an instance stays bare
        this frame, showing black, and is tried again on the next (the warm-up raises: an edit or a
        patch load is refused then)."""
        for inst in [i for i in self.order if i.id in ids and i.id in self.bare]:
            try:
                try:
                    self._own_pictures(inst)
                except moderngl.Error:
                    self.pool.release()
                    self._own_pictures(inst)
            except moderngl.Error as e:
                if self._warming:
                    raise
                if not self._short:
                    self._short = True
                    log.warning("no room on the graphics card for %s's picture, which is black until there is: %s", inst.label, e)

    def _own_pictures(self, inst):
        """Give the bare inst its pictures; one that can't have them stays bare, and this raises."""
        black = inst.outputs
        self.bare.discard(inst.id)
        inst.outputs = {}
        try:
            self._picture(inst)
            for fbo in self._framebuffers(inst):
                fbo.clear()
        except moderngl.Error:
            for wire in inst.outputs.values():
                self.pool.give_back(wire.texture)
            inst.outputs, inst.fbo, inst.port_fbos = black, None, {}
            self.bare.add(inst.id)
            raise
        if not self._warming:
            self.given += len(inst.outputs)

    def _take_pictures(self):
        """The pictures of what has been idle for over KEEP_IDLE frames go back to the pool, and of
        what only an inspection ran (a thumbnail's). What a pass keeps from frame to frame (its
        histories and pass targets) stays."""
        loops = {(self._loop_shown(source) or source)[0] for source in self.previous}
        for iid, inst in self.instances.items():
            if iid in self.bare or iid in self.never_bare or iid in loops or not inst.manifest.outputs \
                    or self.frame - self._ran_at.get(iid, -KEEP_IDLE) <= KEEP_IDLE:
                continue
            for wire in inst.outputs.values():
                self._read_fbos.pop(wire.texture.glo, None)
                self.pool.give_back(wire.texture)
            self._strip(inst)
            self.bare.add(iid)
            self._current.pop(iid, None)
            self._picture(inst)

    def _strip(self, inst):
        """inst draws into nothing now: neither its framebuffers nor its half size textures are left."""
        inst.fbo, inst.port_fbos, inst.drew = None, {}, None
        if inst.half is not None:
            inst.half.release(self.pool)
            inst.half = None

    @staticmethod
    def _samplers(m):
        """The sampler uniforms of a module in texture-unit order, with the port they read."""
        return {**{"in_" + p.id: p.id for p in m.inputs}, **{"field_" + p.id: p.id for p in m.parameters if p.field}}

    def program(self, **source):
        """A program of `source` (Context.program's arguments) from the kept programs
        (programs.py): another graph's if one has it, else compiled now (raises moderngl.Error).
        For this graph's passes and its services': a service sets every uniform its shader reads
        before each draw, and gives the program back (give_back) when it is done with it."""
        compiled = self.programs.compiled
        try:
            return self.programs.take(self, **source)
        finally:
            self.compiles += self.programs.compiled - compiled

    def give_back(self, *programs):
        """This graph is done with `programs` (from program(); a None is passed over)."""
        for program in programs:
            if program is not None:
                self.programs.give_back(self, program)

    def _program(self, fragment, vertex=VERTEX):
        """A program of a pass with `fragment` and `vertex` (their whole texts)."""
        return self.program(vertex_shader=vertex, fragment_shader=fragment)

    def _release_pass(self, inst):
        for fbo in (inst.fbo, *inst.port_fbos.values()):
            if fbo is not None:
                self.pool.release_framebuffer(fbo)
        for vao in (inst.vao, *(vao for _, vao in inst.prepasses)):
            if vao is not None:
                vao.release()
        self.give_back(inst.program, *(program for program, _ in inst.prepasses))
        inst.fbo = inst.vao = inst.program = None
        inst.port_fbos, inst.prepasses, inst.uniforms, inst.sent, inst.drew = {}, [], None, None, None

    @staticmethod
    def _framebuffers(inst):
        """The framebuffers inst's pass draws into (one, or a per-port pass's one per port)."""
        return [inst.fbo] if inst.fbo is not None else list(inst.port_fbos.values())

    def _texture(self, kind):
        """A wire's texture, for an output of `kind` (None: any kind, 32-bit)."""
        return self._textures([kind])[0]

    def _textures(self, kinds):
        """Wires' textures for outputs of `kinds`, drawn by one pass."""
        textures = self.pool.textures([(self.size, self._dtype(kind)) for kind in kinds])
        for tex in textures:
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        return textures

    def _dtype(self, kind):
        return self.picture_wires if kind == "picture" else "f4"

    def _target(self, fmt, scale=1, size=None):
        size = tuple(max(1, -(-n // scale)) for n in (size or self.size))     # rounded up
        textures = [self.pool.texture(size, TARGET_DTYPES[fmt]) for _ in range(2)]
        for tex in textures:
            tex.repeat_x = tex.repeat_y = False
        fbos = [self.pool.framebuffer([tex]) for tex in textures]
        for fbo in fbos:
            fbo.clear()                     # (a spare holds what its last user drew)
        return Target(textures, fbos)

    def _claim(self, inst):
        """Before inst's pass sets uniforms and draws: its programs' uniforms as inst left them.
        A program another graph's instance has drawn with since (an edit's graph takes the running
        graph's programs: programs.py) gets every uniform set again: what inst set, the rest as
        compiled, so nothing of the other instance's is left in it."""
        if inst.uniforms is None:       # each program's uniforms are looked up once (finding one by name
            inst.uniforms = [(program, {name: program[name] for name in program}, {})    # walks all of them)
                             for program in (inst.program, *(p for p, _ in inst.prepasses)) if program is not None]
        for program, members, last in inst.uniforms:
            if not self.programs.claim(program, last):
                self.programs.reset(program, but=last)
                for name, value in last.items():
                    members[name].value = value

    @staticmethod
    def _set(inst, name, value):
        """Set a uniform of inst's pass, and of each pass before it that has it (after _claim). A
        frame sets over a thousand, so a plain value a uniform already holds isn't sent again."""
        plain = type(value) in _PLAIN
        for _, members, last in inst.uniforms:
            uniform = members.get(name)
            if uniform is None:
                continue
            if plain:
                old = last.get(name, _UNSET)
                if type(old) is type(value) and old == value:
                    continue
            uniform.value = value
            last[name] = value

    def advance(self, dt, beats=0.0, clock=None, measures=None):
        """Move every glide, rate parameter and modulator on by dt seconds, over which the master
        clock moved on `beats` beats to `clock` (a ClockReading), with the frame's Measurements
        `measures` (a measurements.Snapshot)."""
        for inst in self.instances.values():
            inst.values.advance(dt, beats, clock, measures)
            if inst.manifest.mix and inst.manifest.history and _still(inst):
                inst.rested = True              # at Mix 0: its memory starts empty when it next draws

    def warm_up(self, time, wait=True, old=None):
        """Run every pass once off air, so the first live frame pays no compile or first-draw
        cost, then clear every wire: the first live frame reads what a fresh patch would.
        Outputs open their senders but send nothing. wait: until the GPU has done it all (a
        patch load); a live edit's graph built a frame before it lands (Host) doesn't wait.
        old: the graph a live edit's will take over (heirs)."""
        self.heirs = {id(service) for service, _ in self._carried(old)} if old is not None else set()
        if old is not None:
            self.watching = old.watching        # (what the window shows has its pictures as the edit lands)
        self.on_air, self._warming = False, True
        try:
            self.run(time, everything=True)
        finally:
            self.on_air, self._warming, self.heirs = True, False, set()
        for tex in self._scratch.values():
            self.pool.give_back(tex)
        self._scratch = {}
        for tex in self._black.values():        # (one at half size was scaled up into it)
            self.pool.framebuffer([tex]).clear()
        self.ran, self._fresh, self.held = set(), set(), set()
        for inst in self.order:
            inst.drew = None                    # its picture is cleared: it draws on the first live frame
            for fbo in self._framebuffers(inst):
                fbo.clear()
            if inst.half is not None:
                inst.half.fbo.clear()
            for t in inst.targets.values():
                for fbo in t.fbos:
                    fbo.clear()
            for service in inst.services:
                service.reset()
        for _, fbo, _ in self.previous.values():
            fbo.clear()
        self._passed, self._copied, self._undrawn = {}, {}, set()
        if wait:
            self.ctx.finish()
        self.time = None

    def shapes(self):
        """(size, dtype) of each texture this graph draws into from the pool (gl_pool.py): its
        wires', its pass targets' and its Outputs'."""
        found = [w.texture for inst in self.instances.values() if inst.id not in self.bare for w in inst.outputs.values()]
        found += self._black.values()
        found += [t for inst in self.instances.values() for target in inst.targets.values() for t in target.textures]
        found += [t for inst in self.instances.values() if inst.half is not None for t in inst.half.outputs.values()]
        found += [s.texture for inst in self.instances.values() for s in inst.services
                  if isinstance(s, SendService) and s.texture is not None]
        return [(tuple(t.size), t.dtype) for t in found]

    def canvas_bytes(self, size):
        """About what this patch's own pictures would take on a canvas of `size`, in bytes: each
        instance's wires that are read (every module's: a patch load draws them all), the copies
        its feedback wires carry, its pass targets, and the frame each Output of the canvas's size
        encodes. Not the histories (History budget holds those) nor a Mapping's or Combine's own
        frame, whose size is its own."""
        total = 0
        for inst in self.instances.values():
            at = half_size(size) if self.halved(inst) else tuple(size)
            for port in inst.manifest.outputs:
                if (inst.id, port.id) in self.watched:
                    dtype = self._dtype(port.kind)
                    total += texture_bytes(size, dtype) + (texture_bytes(at, dtype) if at != tuple(size) else 0)
            total += sum(texture_bytes(*shape) for shape in target_shapes(inst.manifest, at))
            total += sum(texture_bytes(size, "f1") for s in inst.services
                         if isinstance(s, SendService) and s.canvas_sized)
        return total + sum(texture_bytes(size, self._dtype(self.instances[iid].outputs[port].kind))
                           for iid, port in self.previous)


    def adopt(self, instances):
        """Take `instances` ({id: Instance}, built from the same patch as this graph's, as
        Host._instances builds them) as this graph's, if they are the same graph: the same ids,
        modules as grown and wires. Their values, names, seeds and the patch's fields go to this
        graph's instances, whose passes stay. Whether they were the same (False: nothing changed).
        A live edit's graph built and warmed up a frame early takes the edit as it lands so."""
        mine = self.instances
        if set(mine) != set(instances) or any(mine[iid].manifest != inst.manifest or mine[iid].wires != inst.wires
                                              for iid, inst in instances.items()):
            return False
        for iid, inst in instances.items():
            to = mine[iid]
            to.values, to.name, to.seed, to.extra, to.wire_extra, to.kept = (
                inst.values, inst.name, inst.seed, inst.extra, inst.wire_extra, inst.kept)
        return True

    def run(self, time, clock=ClockReading(), everything=False):
        """Run a frame at `time` seconds, the master clock reading `clock` (a ClockReading): what
        is on air or watched (on_air.py), or `everything` (the warm-up)."""
        self.clock = clock
        self.frame_time = time
        self.frame += 1
        for readback in list(self.readbacks):     # before anything is drawn (#704, as #505 for Viewers)
            readback.collect()
        with self.values_held():
            # what an Output sends: the page's tally (#396), and a Media's off_air as it ticks (#904)
            sent = on_air.sent(self)
            self.sent, self.aired = sent, {iid for iid, _ in sent}
            self.recut = (self.aired - {iid for iid, _ in on_air.sent(self, self.retaken)}) if self.retaken else set()
            if everything:
                active = kept = set(self.instances)
                read = None                     # every output is drawn
                lit = on_air.live(self) | on_air.previewed(self, self.watching)    # not the warm-up's all
                self._give_pictures(lit)        # they run on the first frame
                for inst in (self.instances[iid] for iid in self.bare):     # the others draw this once into
                    kinds = [w.texture.dtype for w in inst.outputs.values()]    # textures they share
                    self._draw_into(inst, [self._shared(self._scratch, dtype, n) for n, dtype in enumerate(kinds)])
            else:
                read = on_air.live_outputs(self)
                shown = read | on_air.previewed_outputs(self, self.watching)
                active, kept = {iid for iid, _ in read}, {iid for iid, _ in shown}
                lit = kept
                if self.frame % max(1, int(self.preview_every)) == 0:
                    active, read = kept, shown      # a frame the previews run on, too
            self.held = set()
            self.ran = kept                     # set before the passes and idle(): a preview between the frames it
            self._fresh = set()                 # runs on isn't idle to a source module (SourceService.idle)
            self._run_these(active, time, read)     # (_fresh: nothing has run this frame yet, _port_draws)
            for inst in self.order:
                if inst.id not in active:
                    self.mark(inst.id)
                    for service in inst.services:
                        service.idle(inst)
        self.mark("ending the frame's sends and receives")
        self.ran, self._fresh, self.lit = kept, set(active), set(lit)
        self.time = time
        if not everything and not KEEP_ALL:
            self._ran_at.update(dict.fromkeys(kept, self.frame))
            if self.frame % IDLE_LOOK == 0:
                self._take_pictures()
        if self.on_air:
            self.sends.end_frame(set(self.instances))
            self.receives.end_frame(set(self.instances))

    def _run_these(self, ids, time, read=None):
        """Run the passes of the instances `ids`, in wire order, keeping last frame for the loops
        they close that are read (an idle loop's memory stays as it was). `read`: the outputs
        something of `ids` reads (on_air.upstream_outputs' form), or None: every one. A Matrix draws
        only those of its outputs (_port_draws), and a feedback wire is copied only where the
        instance it comes into reads it at one of them (_loop_read): the copy is made here, before
        any pass, from the wire its output shows (_loop_shown), which still holds last frame's
        picture, so the first frame that reads a wire again reads the frame before it, as every
        other."""
        self._reading = read
        try:
            self._copy_loops(ids, read)
            if self.bare and not self._warming:
                self._give_pictures(ids)
            for inst in self.order:
                bare = inst.id in self.bare
                if inst.id in ids and (not bare or self._warming):      # (else there was no room for it)
                    self.mark(inst.id)
                    self._run(inst, time)
                    if bare:                    # drawn once: what that took goes to the next one's passes, so
                        self._strip(inst)       # the warm-up never holds more than one hidden instance's
                        for t in inst.targets.values():
                            t.release(self.pool)
                        inst.targets, inst.target_size = {}, None
            for source in self.previous:        # what an Effect at rest passed on, for the next copy
                if source[0] in ids:            # (_loop_shown)
                    inst = self.instances[source[0]]
                    if self._rests(inst) or (source in self._passed and self.bypassed(inst)):
                        self._passed[source] = self.through(source)
                    else:
                        self._passed.pop(source, None)
        finally:
            self._reading = None

    def _rests(self, inst):
        """Whether inst, which a feedback wire leaves, has no pass this frame and shows what is
        wired into it, where before scoobiekw/MagicLumenSynth#885 it drew: an Effect at rest
        (not one that is bypassed: that passed its input on then too)."""
        return not self.bypassed(inst) and self.resting(inst)

    def _loop_shown(self, source):
        """The output whose wire a feedback wire from the output `source` carries last frame's
        picture of: what `source` shows, behind bypasses and Routers' cuts as they are now
        (through), as ever. But an Effect at rest when it last ran (or bypassed since it was)
        showed what it passed on then, which its own wire doesn't hold; and one at rest only from
        this frame drew its own wire then. (through alone would give last frame's pictures by
        this frame's rest: a frame early going to rest, and coming back from it the Effect's own
        picture from before it rested.)"""
        inst = self.instances[source[0]]
        if self.bypassed(inst):
            return self.through(source)
        if source in self._passed:
            return self._passed[source]
        if self._rests(inst):
            return source
        return self.through(source)

    def _loop_read(self, reader, source, ids, read):
        """Whether the instance `reader`, which a feedback wire from the output `source` comes
        into, reads that wire in this round of passes (_run_these's `ids` and `read`): it runs, and
        its pass shows it. A Router's shows the inputs its outputs select (a Bus router's Preview
        too, which on_air leaves to what reads that bus), a Matrix's those of the outputs it draws
        (_port_draws); any other's, every input its parameters leave in the picture
        (on_air.wires_read). In the warm-up, and for a failed instance, every one."""
        if reader not in ids:
            return False
        inst = self.instances[reader]
        if read is None or inst.error is not None:
            return True
        if routers.of(inst) is None:
            return source in on_air.wires_read(self, inst)
        shown, row = self.selected(inst), inst.manifest.input_ids
        outs = self._port_draws(inst) if inst.port_fbos else inst.outputs
        return any(wired == source and (port not in row or any(shown.get(out) == port for out in outs))
                   for port, wired in inst.wires.items())

    def _copy_loops(self, ids, read):
        """Before a round's passes (_run_these): last frame's copy of each output a feedback wire
        that is read leaves. An output whose instance has run this frame already (an inspection
        of what reads it, after the frame) keeps the copy made before it ran; where none was, the
        wire nobody read is copied as it is now, this frame's. One that now shows a bare instance (behind
        a bypass, an Effect at rest or a Mixer's cut that nothing showed before) has no last frame of it,
        and keeps the last copy made."""
        for source, (kept, fbo, src) in self.previous.items():
            if source[0] not in ids and self._copied.get(source) == self.frame:
                continue
            if not any(self._loop_read(reader, source, ids, read) for reader in self.loops[source]):
                continue
            shown = self._loop_shown(source)
            if shown is not None and shown[0] in self.bare:
                continue
            self._copied[source] = self.frame
            self.copies[source] = self.copies.get(source, 0) + 1
            if shown == source:
                self.ctx.copy_framebuffer(fbo, src)
            elif shown is None:                 # a bypassed instance closes the loop, with nothing behind it
                fbo.clear()
            else:
                texture = self.instances[shown[0]].outputs[shown[1]].texture
                if texture.glo not in self._read_fbos:
                    self._read_fbos[texture.glo] = self.pool.framebuffer([texture])
                if kept.dtype == "f2" and texture.dtype != "f2":    # a bypass passing on another kind than its
                    self.pool.release_framebuffer(fbo)              # own picture: kept as exactly as it comes
                    self.pool.give_back(kept)
                    kept = self._texture(None)
                    fbo = self.pool.framebuffer([kept])
                    self.previous[source] = (kept, fbo, src)
                self.ctx.copy_framebuffer(fbo, self._read_fbos[texture.glo])

    def _run(self, inst, time):
        """Run one instance's passes for the frame, timed by `timer` (live.FrameCost) when set.
        An Output's aren't timed: they draw at their own size, not the canvas's, and a projector
        window still showing an Output's last frame holds up its pass until the screen's refresh,
        which is waiting, not work. One with no pass this frame isn't timed; one that holds
        (may_hold: it keeps last frame's picture) counts what its pass took when it last drew."""
        if not inst.manifest.outputs or self.bypassed(inst) or self.resting(inst) or self._cuts(inst) \
                or self.cuts_to(inst) is not None:      # no pass
            for service in inst.services:               # (a Viewer, a PTZ, a bypassed instance, an Effect at
                service.idle(inst)                      # rest, a Router that only cuts, a module that cuts
            return                                      # to an input): its services' idle(), as off air
        key, sources = self._hold_key(inst)
        timer = self.timer
        kept = self._keeps_ports(inst, key)
        if key is not None and key == inst.drew and kept:   # its pass would draw what it drew last: keep that
            self.held.add(inst.id)
            self.holds[inst.id] = self.holds.get(inst.id, 0) + 1
            if timer is not None:
                timer.pass_held(inst.id)                # counted at what its pass cost when it drew
            return
        if timer is None or OUTPUT_SERVICES & set(inst.manifest.services):
            return self._run_passes(inst, time, key, sources)
        timer.pass_begin(inst.id)
        try:
            return self._run_passes(inst, time, key, sources)
        finally:
            timer.pass_end()

    def _keeps_ports(self, inst, key):
        """For a Matrix that may hold (`key`: its _hold_key): whether every output its pass would
        draw now (_port_draws) is one it has drawn since what it draws from last changed (its key
        is inst.drew), so it may hold: an output read from now on is drawn once, and one that is
        read only on some frames (a preview's) doesn't stop the Matrix holding between them. Notes
        those outputs as drawn, for the pass that follows otherwise. True for any other instance."""
        if key is None or not inst.port_fbos or routers.of(inst) is None or inst.error is not None:
            return True
        draws = set(self._port_draws(inst))
        current = self._current.get(inst.id, set()) if key == inst.drew else set()
        self._current[inst.id] = current | draws
        return draws <= current

    def _run_passes(self, inst, time, key=None, sources=None):
        inst.drew = None                        # until its pass has drawn: a pass that raises holds nothing
        if inst.rested and not self._warming and not _still(inst):                 # back from Mix 0: its
            inst.rested = False                                                     # memory starts empty
            for ring in inst.histories.values():
                ring.clear()
            for service in inst.services:
                service.reset()
        self._settle_half(inst)
        if inst.half is not None:
            self._halve_inputs(inst, sources)
        if inst.manifest.history:
            self._keep_history(inst)
        try:
            self._pass(inst, time, sources)
        except Exception as e:          # a pass that won't run: from now on, pass the main input through
            if inst.error is not None:
                raise
            inst.error = f"{inst.label} didn't run: {e}"
            self._forget()
            self._build(inst)
            self._pass(inst, time)
        if inst.histories:
            self._write_history(inst, output=True)
        inst.drew = key

    def _hold_key(self, inst):
        """(key, sources): what inst's pass draws from this frame, as far as may differ from frame
        to frame (its parameters, field depths and seed, for each input the output it shows,
        through(), with that output's last draw, and what its services add: Service.hold_key), and
        those outputs, input by input, for its pass;
        (None, None) where it may not hold (may_hold, the warm-up)."""
        if inst.id not in self.holding or self._warming:
            return None, None
        drawn, wires, through = self.drawn, inst.wires, self.through
        ports = inst.samplers.values()
        sources = [through(wires[port]) if port in wires else None for port in ports]
        if routers.of(inst) is not None:        # a Router draws only the inputs it shows: the rest
            shown, row = set(self.selected(inst).values()), inst.manifest.input_ids     # aren't in its key
            inputs = tuple(None if source is None or (port in row and port not in shown)
                           else (source, drawn.get(source[0])) for port, source in zip(ports, sources))
        else:
            inputs = tuple(None if source is None else (source, drawn.get(source[0])) for source in sources)
        services = tuple(service.hold_key(inst) for service in inst.services) if inst.services else ()
        return (self.values(inst), dict(inst.values.depths), inst.seed, inputs, services), sources

    def _keep_history(self, inst):
        """Before inst's pass: its rings as its parameters want them, within the budget (or none,
        refused), each started on this frame, and its input histories' frames written."""
        if self._warming:
            return
        refused = inst.refused
        if inst.error is not None:              # a failed module keeps none
            self._drop_history(inst)
        else:
            values = self.values(inst)
            precision = values[HISTORY_PRECISION.id]
            size = inst.half.size if inst.half is not None else self.size
            want = {h.id: (size, h.length(values), precision) for h in inst.manifest.history}
            held = sum(r.bytes for r in inst.histories.values())
            for hid, ring in list(inst.histories.items()):
                if ring.spec != want[hid]:
                    ring.release()
                    del inst.histories[hid]
            used = self.history_used - sum(r.bytes for r in inst.histories.values())
            total = self.history_need(inst, values)
            if used + total > self.history_budget:
                self._drop_history(inst)
                inst.refused = history.refusal(inst.label, total, self.history_budget, used)
            else:
                inst.refused = None
                if len(inst.histories) < len(want):     # up to the whole budget at once: the spares make room
                    self.pool.make_room(max(0, total - held))
                try:
                    for h in inst.manifest.history:
                        if h.id not in inst.histories:
                            inst.histories[h.id] = history.Ring(self.ctx, size, want[h.id][1], precision, h.of)
                except moderngl.Error as e:     # the GPU wouldn't (out of memory, too many layers)
                    self._drop_history(inst)
                    inst.refused = f"{inst.label} couldn't keep its history: {e}"
        if inst.refused != refused and (inst.refused is None or refused is None):
            self._forget()                      # what reads its main output now reads otherwise (_describe)
            self._build(inst)                   # to its own pass, or to passing its input through
        for ring in inst.histories.values():
            ring.begin(self.frame)
        self._write_history(inst, output=False)

    def _write_history(self, inst, output):
        """Write this frame into inst's output histories (`output`) or its input histories, unless
        one of its services holds them (Service.holds_history: a Delay's Freeze)."""
        holders = [s for s in inst.services if type(s).holds_history is not Service.holds_history]
        if not inst.histories or (holders and any(s.holds_history(self.values(inst)) for s in holders)):
            return
        for h in inst.manifest.history:
            ring = inst.histories.get(h.id)
            if ring is None or (h.of == "output") != output:
                continue
            if self._writer is None:
                self._writer = history.Writer(self)
            half = self._active_half(inst)
            if output:
                source = self.drawn_texture(inst, h.port or inst.manifest.outputs[0].id)
            elif half is not None:              # at half size: the input as its pass read it, made smaller
                source = half.by_port.get(h.of)
            else:
                found = self.wire_texture(inst, h.of)
                source = found[0] if found else None
            ring.write(self._writer, source)

    def history_need(self, inst, values=None):
        """Bytes inst's histories take at its parameters now (`values`: Graph.values'), held or not."""
        values = self.values(inst) if values is None else values
        precision = values.get(HISTORY_PRECISION.id, HISTORY_PRECISION.default)
        size = half_size(self.size) if self.halved(inst) else self.size
        return sum((h.length(values) + 1) * history.frame_bytes(size, precision) for h in inst.manifest.history)

    @staticmethod
    def _drop_history(inst):
        for ring in inst.histories.values():
            ring.release()
        inst.histories = {}

    @property
    def history_used(self):
        """Bytes the histories hold, all modules'."""
        return sum(r.bytes for inst in self.instances.values() for r in inst.histories.values())

    def history_memory(self):
        """{"used", "budget": bytes, "instances": {instance id: bytes its histories hold}}."""
        held = {iid: sum(r.bytes for r in inst.histories.values()) for iid, inst in self.instances.items()
                if inst.histories}
        return {"used": sum(held.values()), "budget": self.history_budget, "instances": held}

    def _pass(self, inst, time, sources=None):
        """Run inst's passes; `sources`: what each of its inputs shows (through()), worked out
        already (_hold_key), or None."""
        m = inst.manifest
        self._claim(inst)
        set_ = self._set
        instances, feedback = self.instances, self.feedback
        half = self._active_half(inst)
        main_in = m.inputs[0].id if m.mix and m.inputs else None
        for unit, (port, plug_name, kind_name, pair_name) in enumerate(inst.sampler_names):
            wired = inst.wires.get(port)
            if sources is not None:
                source = sources[unit]
            elif wired and (inst.id, port) in feedback:     # what its copy is of (_copy_loops)
                source = self._loop_shown(wired)
            else:
                source = self.through(wired) if wired else None
            wire = instances[source[0]].outputs[source[1]] if source else None
            if wire and half is not None:       # made smaller already (_halve_inputs)
                half.by_port[port].use(unit)
            elif wire and (inst.id, port) in feedback:
                self.previous[wired][0].use(unit)
            else:
                (wire.texture if wire else self.empty).use(unit)
            kind, pair = self._describe(source) if source else ("picture", False)
            plug, kind_n = int(wire is not None), _KIND_INDEX[kind]
            set_(inst, plug_name, plug)
            set_(inst, kind_name, kind_n)
            set_(inst, pair_name, int(pair))
            if port == main_in:
                set_(inst, "lumen_dry_plug", plug)
                set_(inst, "lumen_dry_kind", kind_n)
        fu = self._frame_uniforms
        if fu is None or fu[0] != time or fu[1] is not self.clock:
            fu = self._frame_uniforms = (time, self.clock, (
                ("resolution", (float(self.size[0]), float(self.size[1]))), ("time", float(time)),
                ("beat", float(self.clock.beat)), ("bpm", float(self.clock.bpm)),
                ("beats_per_bar", int(self.clock.beats_per_bar))))
        for name, v in fu[2]:
            set_(inst, name, half.resolution if half is not None and name == "resolution" else v)
        values = self.values(inst)
        set_(inst, "seed", int(inst.seed))
        depths = inst.values.depths
        if inst.sent is None or inst.sent[0] != values or inst.sent[1] != depths:   # else its pass has them all
            for p in m.parameters:
                v = values[p.id]
                if p.field:
                    self._set(inst, "depth_" + p.id, depths[p.id])
                if p.type == "text":
                    continue
                self._set(inst, "lumen_mix" if m.mix and p.id == MIX.id else p.id, _uniform(p, v))
            inst.sent = (values, dict(depths))
        unit = len(inst.samplers)
        for k, h in enumerate(m.history):
            ring = inst.histories.get(h.id)
            if ring is not None:
                found = ring.uniforms(h.id, unit + k)
            else:
                self.no_history.use(unit + k)
                found = {name.format(id=h.id): v for name, v in history.NONE.items()}
                found[f"lumen_history_{h.id}"] = unit + k
            for name, v in found.items():
                self._set(inst, name, v)
        unit += len(m.history)
        targets = unit
        self._bind_targets(inst, targets)
        unit += len(m.targets)
        for service in inst.services:
            for name, v in service.uniforms(values, unit).items():
                self._set(inst, name, v)
        if inst.prepasses:
            self._prepasses(inst, values, targets)
        if inst.fbo is not None:
            fbo = half.fbo if half is not None else inst.fbo
            fbo.use()
            fbo.clear()
            inst.vao.render(moderngl.TRIANGLES, vertices=3)
            if half is not None:                # its wires at the canvas's size, for what reads them
                main = m.outputs[0].id
                for port in half.ports:
                    if port == main or (inst.id, port) in self.read_out:
                        self._scale_up(inst, port)
        cuts = routers.of(inst) is not None and inst.error is None and not self._warming
        draws = self._port_draws(inst) if cuts else inst.port_fbos
        for n, (port, fbo) in enumerate(inst.port_fbos.items()):
            if port not in draws:               # a Router's cut: read from its input, not drawn; or an
                continue                        # output nothing running reads
            fbo.use()
            fbo.clear()
            if inst.error is not None and n:            # a failed module: its main output only
                continue
            index = int(port[len(m.outputs[0].row):])
            self._set(inst, "port_index", index)
            for p in m.parameters:
                if p.port is not None and p.port[1] == index and p.port[2] == m.outputs[0].row:
                    self._set(inst, "port_" + p.port[0], _uniform(p, values[p.id]))
            for service in inst.services:
                for name, v in service.port_uniforms(inst, values, unit, index).items():
                    self._set(inst, name, v)
            inst.vao.render(moderngl.TRIANGLES, vertices=3)
            self.port_runs[inst.id, port] = self.port_runs.get((inst.id, port), 0) + 1
        for service in inst.services:
            service.after(inst, values, self.on_air)
        self.runs[inst.id] = self.runs.get(inst.id, 0) + 1
        self._draws += 1
        self.drawn[inst.id] = self._draws

    def _bind_targets(self, inst, unit):
        for k, t in enumerate(inst.manifest.targets):
            (inst.targets[t].texture if t in inst.targets else self.empty).use(unit + k)   # not drawn yet: 1x1 black

    def _prepasses(self, inst, values, unit):
        """Run inst's passes before its own, each into its target (manifest "passes"), skipping
        one none of whose when_wired outputs is drawn; a repeated pass reads its target as the run
        before left it. Leaves every target's latest bound for inst's own pass, from `unit` on."""
        for p, (program, vao) in zip(inst.manifest.prepasses, inst.prepasses):
            if p.when_wired and not any((inst.id, w) in self.watched for w in p.when_wired):
                continue
            runs = p.runs(values)
            if runs and p.target not in inst.targets:     # made when first drawn, so unused passes take no memory
                inst.targets[p.target] = self._target(p.format, p.scale, inst.target_size)
            target = inst.targets.get(p.target)
            index = program.get("pass_index", None)
            count = program.get("pass_count", None)     # (`in` walks every uniform name)
            if count is not None:
                count.value = runs
            for k in range(runs):
                if index is not None:
                    index.value = k
                self._bind_targets(inst, unit)
                target.fbos[1 - target.current].use()
                vao.render(moderngl.TRIANGLES, vertices=3)
                target.current = 1 - target.current
                self.pre_runs[inst.id] = self.pre_runs.get(inst.id, 0) + 1
        self._bind_targets(inst, unit)

    def halved(self, inst):
        """Whether inst draws at half size now: its Half size (HALF_SIZE) is on, it can
        (half_refusal) and its pass hasn't failed."""
        m = inst.manifest
        return m.half_size and inst.error is None and bool(inst.values.current(HALF_SIZE)) and half_refusal(m) is None

    @staticmethod
    def _active_half(inst):
        """inst's Half where its pass draws at half size this frame (not passing its input through)."""
        return inst.half if inst.half is not None and inst.error is None and inst.refused is None else None

    def _settle_half(self, inst):
        """Before inst's passes: its Half as its Half size wants it, and its pass targets for its
        pass's size (released when that changes, so they are made again)."""
        on = self.halved(inst)
        size = half_size(self.size) if on else self.size
        if inst.target_size != size:
            for t in inst.targets.values():
                t.release(self.pool)
            inst.targets, inst.target_size = {}, size
        m = inst.manifest
        ports = tuple(p.id for p in m.outputs if p.id in inst.outputs and (inst.id, p.id) in self.watched)
        if inst.half is not None and (not on or inst.half.ports != ports or inst.half.size != size):
            inst.half.release(self.pool)
            inst.half = None
        if on and inst.half is None and ports:
            textures = self.pool.textures([(size, inst.outputs[p].texture.dtype) for p in ports])
            fbo = self.pool.framebuffer(textures)
            fbo.clear()                         # (a spare holds what its last user drew)
            inst.half = Half(size, ports, dict(zip(ports, textures)), fbo,
                             {p: self.pool.framebuffer([inst.outputs[p].texture]) for p in ports})

    def _halve_inputs(self, inst, sources=None):
        """Make each wired input of inst (at half size) smaller, into its Half, as its pass reads
        it; `sources` as _pass takes them."""
        half = inst.half
        half.by_port = {}
        for unit, (port, *_) in enumerate(inst.sampler_names):
            wired = inst.wires.get(port)
            loops = (inst.id, port) in self.feedback
            if sources is not None:
                source = sources[unit]
            elif wired:
                source = self._loop_shown(wired) if loops else self.through(wired)
            else:
                source = None
            if source is None:
                continue
            if loops:
                texture = self.previous[wired][0]
            else:
                texture = self.instances[source[0]].outputs[source[1]].texture
            kept = half.inputs.get(unit)
            if kept is None or kept[0].dtype != texture.dtype:
                if kept is not None:
                    self.pool.release_framebuffer(kept[1])
                    self.pool.give_back(kept[0])
                tex = self.pool.texture(half.size, texture.dtype)
                kept = half.inputs[unit] = (tex, self.pool.framebuffer([tex]))
            self._resize(kept[1], texture, self._describe(source)[0] == "picture", half.size)
            half.by_port[port] = kept[0]

    def _scale_up(self, inst, port):
        """Scale inst's output `port`, as its pass drew it at half size, up into its wire."""
        self._resize(inst.half.up[port], inst.half.outputs[port], inst.outputs[port].kind == "picture", self.size)

    def _resize(self, fbo, texture, smoothed, size):
        """Draw `texture` into `fbo` (`size` px) scaled to fit (RESIZE)."""
        if self._resizer is None:
            program = self.program(vertex_shader=VERTEX, fragment_shader=RESIZE)
            self._resizer = (program, self.ctx.vertex_array(program, []))
        program, vao = self._resizer
        texture.use(0)
        program["source"].value = 0
        program["smoothed"].value = int(smoothed)
        program["to"].value = (float(size[0]), float(size[1]))
        fbo.use()
        vao.render(moderngl.TRIANGLES, vertices=3)

    def drawn_texture(self, inst, port):
        """The texture inst's pass drew its output `port` into this frame: at half size its Half's
        (before it is scaled up), else its wire's."""
        half = self._active_half(inst)
        return half.outputs[port] if half is not None and port in half.outputs else inst.outputs[port].texture

    def pass_size(self, inst):
        """(width, height) inst's pass draws at this frame: half the canvas's at half size (its
        Half's), else the canvas's. For a service that draws textures of its own for that pass."""
        half = self._active_half(inst)
        return half.size if half is not None else self.size

    def pass_input(self, inst, port):
        """wire_texture(inst, port) at the size inst's pass draws at (pass_size): at half size the
        wire made smaller, as its pass reads it (_halve_inputs has run by the time a service's
        uniforms() is asked)."""
        found = self.wire_texture(inst, port)
        half = self._active_half(inst)
        if found is None or half is None:
            return found
        return half.by_port[port], found[1]

    def wire_texture(self, inst, port):
        """(texture, kind) of the wire into inst's input `port` as inst's pass reads it this
        frame (over a feedback wire, last frame's copy), kind as the shader's KIND_* number, or
        None if it is unwired."""
        wired = inst.wires.get(port)
        loops = (inst.id, port) in self.feedback
        source = (self._loop_shown(wired) if loops else self.through(wired)) if wired else None
        if source is None:
            return None
        if loops:
            texture = self.previous[wired][0]
        else:
            texture = self.instances[source[0]].outputs[source[1]].texture
        return texture, KINDS.index(self._describe(source)[0])

    def bypassed(self, inst):
        """Whether inst is bypassed now (the host's Bypass, manifest.BYPASS); a stand-in for a module
        the host can't supply always is (missing.py)."""
        memo = self._memo
        if memo is not None:
            found = memo[2].get(inst.id)
            if found is None:
                found = memo[2][inst.id] = inst.manifest.missing is not None or (
                    inst.manifest.bypass and bool(inst.values.current(BYPASS)))
            return found
        return inst.manifest.missing is not None or (inst.manifest.bypass and bool(inst.values.current(BYPASS)))

    def selected(self, inst):
        """routers.selected for a Router instance at its values now, worked out once while values are held."""
        memo = self._memo
        if memo is None:
            return routers.selected(inst, self.values(inst))
        found = memo[3].get(inst.id)
        if found is None:
            found = memo[3][inst.id] = routers.selected(inst, self.values(inst))
        return found

    def _forget(self):
        """Drop what values_held worked out (an instance failed, or an output is read from now on)."""
        if self._memo is not None:
            self._memo = ({}, {}, {}, {})

    def resting(self, inst):
        """Whether inst is an Effect at rest this frame (#541; the module docstring): mixed, its Mix
        0 (or its "rests" parameter at its low end, or every neutral value in place: _neutral), its
        main input wired from a picture that is drawn (_draws_picture), no other output of it
        read, no feedback wire coming into it, and none leaving it for a bypassed instance (#885)."""
        held = self._resting
        if held is not None and inst.id in held:
            return held[inst.id]
        m = inst.manifest
        found = False
        if m.mix and not self._warming and inst.error is None and not self._loop_bound(inst) \
                and (_still(inst) or (inst.id not in self.looped and self._neutral(inst))):
            wired = inst.wires.get(m.inputs[0].id) if m.inputs else None
            found = (wired is not None and self._draws_picture(wired)
                     and not any((inst.id, p.id) in self.read_out for p in m.outputs[1:]))
        if held is not None:
            held[inst.id] = found
        return found

    def _loop_bound(self, inst):
        """Whether a feedback wire keeps inst from showing its input in place of drawing (resting):
        one comes into it (it reads last frame's copy, which nothing may read through), or one
        that leaves it comes into a bypassed instance (what reads through that one reads the wire
        inst draws, as this frame's passes find it)."""
        return inst.id in self.closing or any(self.bypassed(self.instances[i]) for i in self.fed_back.get(inst.id, ()))

    def _neutral(self, inst):
        """Whether inst's pass would draw its input bit for bit this frame (manifest "rests" as an
        object, scoobiekw/MagicLumenSynth#887): every parameter it names is at its neutral value
        as the pass would see it (Graph.values: modulated, gliding, a rate's position) with no
        field wired to it, each rate among them stands (a speed of 0 too), and it draws at full
        size (at Half size its picture is its input made smaller and scaled up again)."""
        m = inst.manifest
        if not m.neutral:
            return False
        values, wires = self.values(inst), inst.wires
        for pid, at in m.neutral:
            if values[pid] != at or pid in wires:
                return False
        return not any(inst.values.modulated(p) for p in m.neutral_rates) and not self.halved(inst)

    def cuts_to(self, inst):
        """The input port a module that cuts (manifest "cuts", scoobiekw/MagicLumenSynth#884: a
        Mixer landed on one side, a Compositor showing one layer alone) shows this frame with no
        pass of its own, or None where its pass draws: its picture is that input exactly
        (Manifest.cut_to), wired from a picture that is drawn (_draws_picture, as an Effect at
        rest's main input), no feedback wire comes into or leaves it, and it draws at full size."""
        m = inst.manifest
        if m.cuts is None or self._warming or inst.error is not None or inst.id in self.looped:
            return None
        port = m.cut_to(self.values(inst), inst.wires)
        if port is None:
            return None
        if not self._draws_picture(inst.wires[port]) or self.halved(inst):
            return None
        return port

    def _draws_picture(self, wired):
        """Whether the wire from the output `wired` (instance id, port) carries a picture that a
        pass draws, as it is or behind bypassed instances (each one's main input, over no feedback
        wire): what an Effect at rest, or a module that cuts, may pass on in place of drawing.
        Not what a bypass leaves of nothing (a bypassed source, an unwired main input), which a
        pass would draw as transparent black, nor another kind, which it would draw as its
        picture."""
        seen = set()
        while wired is not None and wired not in seen:
            seen.add(wired)
            src = self.instances[wired[0]]
            if not self.bypassed(src):
                return self._describe(wired)[0] == "picture"
            m = src.manifest
            main = m.main_input if wired[1] == m.outputs[0].id else None
            if main is None or (src.id, main) in self.feedback:
                return False
            wired = src.wires.get(main)
        return False

    def by_values(self, inst):
        """Whether inst has no pass this frame only because of where its values stand (its neutral
        values, a module that cuts landed on one input), not by a switch (Bypass, Mix 0, a Router's
        cut). Its picture is then that input as the wire carries it, at the canvas size: a
        full-size frame behind it isn't its to pass on (services.full_frame_into), or an Output's
        frame would change size as a value moved."""
        if self.bypassed(inst):
            return False
        return self.cuts_to(inst) is not None or (self.resting(inst) and not _still(inst))

    def passes_through(self, inst):
        """Whether inst's main output shows what is wired into its main input this frame, with no
        pass of its own: bypassed, or an Effect at rest."""
        return self.bypassed(inst) or self.resting(inst)

    def through(self, source):
        """The output (instance id, port) whose wire the output `source` shows this frame: itself,
        or, behind bypassed instances and Routers' cuts (_cut), what is wired into the last one's
        main or selected input (or the input a module that cuts shows: cuts_to); None where that is
        nothing (a bypassed instance's unwired main
        input or other outputs, a bypassed source, a Router's output on no input, a loop of
        nothing but those). An Effect at rest (resting) passes through as a bypassed one does."""
        memo = self._memo
        if memo is not None and not self._cutting:
            found = memo[0].get(source, _UNSET)
            if found is _UNSET:
                found = memo[0][source] = self._through(source)
            return found
        return self._through(source)

    def _through(self, source):
        seen = set()
        while source is not None and source not in seen:
            inst = self.instances[source[0]]
            seen.add(source)
            if self.passes_through(inst):
                m = inst.manifest
                source = inst.wires.get(m.main_input) if source[1] == m.outputs[0].id else None
            elif routers.of(inst) is not None and inst.error is None:
                cut = self._cut(inst, source[1])
                if cut is False:
                    return source
                source = cut
            else:
                port = self.cuts_to(inst)       # a Mixer landed on one side, a Compositor's one layer
                if port is None:
                    return source
                source = inst.wires[port]
        return None

    def _cut(self, inst, port):
        """What a Router's output `port` cuts to: the output (instance id, port) wired into the
        input it selects, None where that is nothing, or False where the Router's own pass draws
        it (the input carries another kind than a picture, or closes a feedback loop)."""
        selected = self.selected(inst).get(port)
        wired = inst.wires.get(selected) if selected else None
        if wired is None:
            return None
        if (inst.id, selected) in self.feedback or (inst.id, port) in self._cutting:
            return False                    # (asked again while it is being worked out: a loop back to it)
        self._cutting.add((inst.id, port))
        try:
            shown = self.through(wired)
        finally:
            self._cutting.discard((inst.id, port))
        return wired if shown is None or self._describe(shown)[0] == "picture" else False

    def _cuts(self, inst):
        """Whether inst is a Router none of whose outputs its own pass draws this frame (_cut;
        a Matrix's: _port_draws)."""
        if routers.of(inst) is None or inst.error is not None or self._warming:     # (the warm-up draws it once)
            return False
        if inst.port_fbos:
            return not self._port_draws(inst)
        return all(self._cut(inst, port) is not False for port in inst.outputs)

    def _port_draws(self, inst):
        """The outputs a Matrix's own pass draws in this round of passes: those that aren't cuts
        (_cut) and that something running reads (_run_these's `read`). The others that aren't cuts
        are noted (_undrawn): their wires aren't this frame's, so what reads one later in the
        frame (read, inspect) has the Matrix draw it then. Run again so, the Matrix leaves alone
        the outputs it has drawn this frame."""
        read, draws = self._reading, []
        every = read is None or (inst.id, None) in read
        for port in inst.port_fbos:
            if self._cut(inst, port) is not False:
                self._undrawn.discard((inst.id, port))
            elif every or (inst.id, port) in read:
                self._undrawn.discard((inst.id, port))
                draws.append(port)
            elif inst.id not in self._fresh:
                self._undrawn.add((inst.id, port))
        return draws

    def shown(self, instance_id, port):
        """The Wire (texture and kind) the output `port` of an instance shows this frame, behind
        a bypass too (through), or None: nothing, an output that isn't drawn, or one of a bare instance."""
        source = self.through((instance_id, port))
        if source and source[0] in self.bare:
            return None
        wire = self.instances[source[0]].outputs.get(source[1]) if source else None
        return Wire(wire.texture, self._describe(source)[0]) if wire else None

    def openings(self, inst, port):
        """{instance id: when it last opened} for each source the picture into inst's input
        `port` comes from this frame, through anything upstream (on_air's wires: a Router's
        selected inputs only). A source opens when its first frame comes, and again when one
        comes after none; "when" is a number that only grows (SourceService.opened), 0 if it
        hasn't opened yet."""
        source = inst.wires.get(port)
        if source is None:
            return {}
        found = on_air.reach([source[0]], lambda iid: on_air.reads(self, self.instances[iid]))
        return {iid: s.opened for iid in found for s in self.instances[iid].services if isinstance(s, SourceService)}

    @contextmanager
    def values_held(self):
        """While this is open, values() works an instance's values out once and gives the same
        dict again (a frame asks for each several times, the thumbnails for each once per
        instance downstream). Nothing may set a parameter meanwhile, or change what it gives."""
        outer = self._frame_values
        if outer is None:
            self._frame_values, self.frame_reads, self._resting = {}, {}, {}
            self._memo = ({}, {}, {}, {})
        try:
            yield
        finally:
            self._frame_values = outer
            if outer is None:
                self.frame_reads = self._resting = self._memo = None

    def values(self, inst):
        """The instance's parameters now (Values.now), with those that follow the host and
        that the instance hasn't set filled in from the host."""
        held = self._frame_values
        if held is not None and inst.id in held:
            return held[inst.id]
        values = inst.values.now()
        follows = inst.manifest.follows_parameters
        if follows:
            follow = {"stage_white": self.stage_white, "canvas_width": float(self.size[0]),
                      "canvas_height": float(self.size[1])}
            for p in follows:
                if p.id not in inst.values.overrides:
                    values[p.id] = follow[p.follows]
        if held is not None:
            held[inst.id] = values
        return values

    def _describe(self, source, seen=()):
        """The kind of what the output `source` (instance id, output port) carries, and whether
        it is a phase pair. A failed instance's main output (or one refused its history) carries
        what its main input does."""
        memo = self._memo
        if memo is not None and not seen:
            found = memo[1].get(source)
            if found is None:
                found = memo[1][source] = self._describe_now(source)
            return found
        return self._describe_now(source, seen)

    def _describe_now(self, source, seen=()):
        src = self.instances[source[0]]
        m = src.manifest
        through = (src.error is not None or src.refused is not None) and source[1] == m.outputs[0].id and m.main_input in src.wires
        if through and source not in seen:
            return self._describe(src.wires[m.main_input], (*seen, source))
        port = next(p for p in m.outputs if p.id == source[1])
        return port.kind, bool(port.carries_pair(self.values(src)))

    def rename(self, old, new):
        """Give instance `old` the id `new`; its wires, feedback and outputs follow."""
        def moved(key):
            return (new if key[0] == old else key[0], key[1])

        self.instances = {(new if k == old else k): v for k, v in self.instances.items()}
        for inst in self.instances.values():
            inst.wires = {port: moved(source) for port, source in inst.wires.items()}
        self.instances[new].id = new
        self.runs = {(new if k == old else k): v for k, v in self.runs.items()}
        self.holds = {(new if k == old else k): v for k, v in self.holds.items()}
        self.drawn = {(new if k == old else k): v for k, v in self.drawn.items()}
        self.holding = {new if k == old else k for k in self.holding}
        self.held = {new if k == old else k for k in self.held}
        for inst in self.instances.values():
            inst.drew = None                    # it names the old id: each draws once again
        self.ran, self._fresh = ({new if k == old else k for k in ids} for ids in (self.ran, self._fresh))
        self.watched = {moved(k) for k in self.watched}
        self.read_out = {moved(k) for k in self.read_out}
        self.looped = {new if k == old else k for k in self.looped}
        self.closing = {new if k == old else k for k in self.closing}
        self.never_bare, self.bare = ({new if k == old else k for k in ids} for ids in (self.never_bare, self.bare))
        self._ran_at = {(new if k == old else k): v for k, v in self._ran_at.items()}
        self.loops = {moved(k): {new if i == old else i for i in v} for k, v in self.loops.items()}
        self.fed_back = {(new if k == old else k): {new if i == old else i for i in v} for k, v in self.fed_back.items()}
        self.feedback = {moved(k) for k in self.feedback}
        self.previous = {moved(k): v for k, v in self.previous.items()}
        self._passed = {moved(k): v and moved(v) for k, v in self._passed.items()}
        self._current = {(new if k == old else k): v for k, v in self._current.items()}
        self._copied = {moved(k): v for k, v in self._copied.items()}
        self._undrawn = {moved(k) for k in self._undrawn}
        self.port_runs = {moved(k): v for k, v in self.port_runs.items()}
        self.copies = {moved(k): v for k, v in self.copies.items()}

    def _carried(self, old):
        """[(service, the one of `old` it takes over)]: those of each instance both graphs have."""
        found = []
        for iid, inst in self.instances.items():
            was = old.instances.get(iid)
            if was is not None and (was.manifest.id, was.manifest.version) == (inst.manifest.id, inst.manifest.version):
                found += [(service, before) for service, before in zip(inst.services, was.services) if type(service) is type(before)]
        return found

    def take_over(self, old):
        """Carry on from `old`, the graph this one (an edit of it, warmed up) replaces: the
        compile and run counts go on from its, and a feedback loop both have keeps its memory
        (the wire that closes it reads old's last frame, not black)."""
        self.compiles += old.compiles
        self.frame = old.frame
        for iid, inst in self.instances.items():           # histories carry on
            was = old.instances.get(iid)
            if was is not None and (was.manifest.id, was.manifest.version) == (inst.manifest.id, inst.manifest.version) \
                    and old.size == self.size:
                self._drop_history(inst)
                inst.histories, was.histories = was.histories, {}
                inst.rested = was.rested
        for iid, n in old.runs.items():
            if iid in self.instances:
                self.runs[iid] = self.runs.get(iid, 0) + n
        for service, before in self._carried(old):         # services that keep frames keep them
            service.take_over(before)
        for source, (_, copy, _) in self.previous.items():
            if source in old.previous:                      # the next frame may keep it (_copy_loops)
                self.ctx.copy_framebuffer(copy, old.previous[source][1])
        for source in set(self.previous):                   # (through a bypass, a rest or a Router's cut: the
            mine = self._loop_shown(source)                 # wire the loop's memory is copied from, in each)
            was = old._loop_shown(source) if source[0] in old.instances else None
            if mine is not None:
                self._give_pictures([mine[0]])
            wire = old.instances[was[0]].outputs.get(was[1]) if was is not None else None
            to = self.instances[mine[0]].outputs.get(mine[1]) if mine is not None else None
            if wire is None or to is None or old.time is None or mine[0] in self.bare:
                continue
            bare = was[0] in old.bare and source in old.previous        # all there is of it: the last copy made
            src = old.pool.framebuffer([old.previous[source][0] if bare else wire.texture])
            dst = self.pool.framebuffer([to.texture])
            self.ctx.copy_framebuffer(dst, src)
            self._draws += 1                                # a new picture in it: what reads it draws again
            self.drawn[mine[0]] = self._draws
            old.pool.release_framebuffer(src)
            self.pool.release_framebuffer(dst)
        self.time = old.time

    def inspect(self, ids):
        """Bring the instances `ids` up to this frame: those of them, and of what feeds them, that
        were idle run once now, off air (an inspection: they stay idle on the next frame)."""
        read = on_air.upstream_outputs(self, ids)
        # a Matrix that ran this frame without drawing an output they read (nothing running read it)
        late = {(iid, port) for iid, port in self._undrawn
                if iid in self._fresh and ((iid, port) in read or (iid, None) in read)}     # draws it now
        need = ({iid for iid, _ in read} - self._fresh) | {iid for iid, _ in late}
        if not need or self.time is None:
            return
        self.on_air = False
        try:
            self._run_these(need, self.time, {key for key in read if key[0] not in self._fresh} | late)
        finally:
            self.on_air = True
        self._fresh |= need

    @property
    def errors(self):
        """{instance id: why its pass failed, or why it holds no history} for the instances
        passing their main input through; and why one whose Half size is on can't draw at half
        size (half_refusal: it draws at full size)."""
        found = {i.id: i.error or i.refused for i in self.order if i.error is not None or i.refused is not None}
        for i in self.order:                    # Half size asked of a module that can't: it draws at full size
            if i.id not in found and i.manifest.half_size and bool(i.values.current(HALF_SIZE)):
                why = half_refusal(i.manifest)
                if why is not None:
                    found[i.id] = why
        return found

    def read(self, instance_id, port=None):
        """An instance's output (its main output by default): float32 RGBA, top row first."""
        inst = self.instances.get(instance_id)
        if inst is None:
            raise KeyError(f"no instance {instance_id!r} in the patch")
        if not inst.manifest.outputs:
            raise KeyError(f"{instance_id} has no outputs")
        port = port or inst.manifest.outputs[0].id
        if port not in {p.id for p in inst.manifest.outputs}:
            raise KeyError(f"{instance_id} has no output {port!r}")
        if (instance_id not in self._fresh or (instance_id, port) in self._undrawn) and self.time is not None:
            self.inspect([instance_id])
        if port != inst.manifest.outputs[0].id and (instance_id, port) not in self.read_out:
            self.read_out.add((instance_id, port))      # read: an Effect at rest draws again
            if self._resting is not None:
                self._resting.pop(instance_id, None)
            self._forget()
        if port not in inst.outputs:        # nothing read it: render it from now on, and this frame
            self.watched.add((instance_id, port))
            self._build(inst)
            if self.time is not None:
                self._run(inst, self.time)
        w, h = self.size
        source = self.through((instance_id, port))
        if source != (instance_id, port):   # bypassed, or a Router's cut: what it passes on, as the wire carries it
            return np.zeros((h, w, 4), np.float32) if source is None else self.read(*source)
        if self._active_half(inst) is not None and port in inst.half.outputs:
            self._scale_up(inst, port)          # (an output only its history kept isn't scaled up as it draws)
        texture = inst.outputs[port].texture
        data = np.frombuffer(texture.read(), np.float16 if texture.dtype == "f2" else np.float32).reshape(h, w, 4)
        return data[::-1].astype(np.float32)

    def release(self):
        try:
            for tex, *fbos in self.previous.values():
                for fbo in fbos:
                    self.pool.release_framebuffer(fbo)
                self.pool.give_back(tex)
            for fbo in self._read_fbos.values():
                self.pool.release_framebuffer(fbo)
            for inst in self.instances.values():
                self._release_pass(inst)
                self._drop_history(inst)
                if inst.half is not None:
                    inst.half.release(self.pool)
                    inst.half = None
                for t in inst.targets.values():
                    t.release(self.pool)
                for w in inst.outputs.values() if inst.id not in self.bare else ():
                    self.pool.give_back(w.texture)
                for service in inst.services:
                    service.release()
            for tex in (*self._black.values(), *self._scratch.values()):
                self.pool.give_back(tex)
            self.empty.release()
            self.no_history.release()
            if self._writer is not None:
                self._writer.release()
            if self._resizer is not None:
                self._resizer[1].release()
                self.give_back(self._resizer[0])
        finally:
            self.programs.drop(self)    # any still held: a failed build's, or a release that raised
            if self._own_programs:
                self.programs.release()
            if self._own_pool:
                self.pool.release()
