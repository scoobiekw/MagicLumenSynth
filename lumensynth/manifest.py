"""Module manifests and the registry that finds them.

A module is a folder holding `manifest.json` and its GLSL. There is no per-module Python:
the host reads the manifest and runs the passes. A manifest says:

  id, version       "pattern", "0.1.0" (a patch pins the version it was made with)
  name              shown to the performer
  tip               a sentence or two on when to use the module, above its name and id in the
                    add menu's tooltip (the Outputs': all of the canvas, or part of it)
  inputs, outputs   ports: [{"id", "kind", "name"}]; the first output is the main output.
                    A phase output may carry a pair (phases in R and G, as crossed gratings):
                    "pair": true, or {"parameter": "<choice id>", "in": [choices]} when that
                    depends on a choice. Modules reading the wire see it as pair_<input>.
                    An input with "grows": true is a row of picture inputs, <id>1, <id>2, ...,
                    that always keeps one spare: an instance has them up to the highest one
                    wired, plus one (just <id>1 when none is). Wiring the spare adds another;
                    unwiring the last removes the spares above the new last (grown()).
                    "most": n caps a growing row at n ports: no spare past the nth (the
                    Compositor's 16 layers, the samplers a fragment shader is sure of).
                    An output can grow the same way (<id>1, <id>2, ..., one spare; an output
                    is wired when a wire leaves it); a growing output is its module's only
                    output, and its pass is a per-port pass: it declares one output,
                    layout(location = 0), and runs once for each port, seeing int port_index
                    (1 for <id>1) and each per-port parameter as port_<id> (graph.py).
                    An input with "unread": {"parameter": "<float id>", "at": n} isn't in the
                    module's picture while that float is exactly n, or with "at": [low, high] while it is
                    from low to high (the Mixer's B over the first twentieth of the crossfade,
                    a Compositor's layer at opacity 0; on a growing row the float is one of its
                    per-port parameters): what feeds only that input then needn't run
                    (on_air.py), and the input holds the last frame it was given.
                    A first input with "main": false isn't the module's main input, the one a
                    Bypass or a failed pass sends on: it is something the module uses rather than
                    works on (the Picture that fills a Countdown's letters). The module then has
                    no main input, is listed as if it had no picture input, and takes no wire
                    dropped on it (node_graph.py).
  parameters        [{"id", "type", "unit", "range", "curve", "default", "group", ...}]
                    type: float, choice (with "choices", or "choices_from" naming a list the
                    host keeps, CHOICE_LISTS: a Viewport Out's "feeds"), toggle, trigger, color ("#rrggbb",
                    sRGB) or text (a name for the host, such as an Output's sender; not in the
                    shader). A trigger is a Trigger: a one-shot action rather than a value (no
                    default; the shader sees how many times it has fired, and a patch doesn't
                    keep it). "quantize" says when it lands on the master clock: "immediate"
                    (the next frame; the default), "next_beat", "next_bar", or the id of a
                    choice parameter whose choices are those, which picks one per instance; its
                    choice "global" follows the master clock's own Quantize (#903).
                    "fade": {"parameter": "<float id>", "beats": "<choice id>"} makes a trigger
                    an Auto: as it lands, the host fades that float to the other end of its range
                    (the end it is further from) over as many beats of the master clock as the
                    choice says (its choices are numbers of beats). Setting the float stops it.
                    An Auto with a quantize waits for its point as a Take does: shown armed
                    (Host.pending, /pending), called off by a second press or by setting the
                    float (the Mixer's quantize choice, #167).
                    curve: linear or log, how a 0..1 control maps onto the range.
                    "around": true on a float whose two ends are the same place (a hue's 0 and 360
                    degrees): a value past either end comes in at the other, not held there, and so
                    does its modulator.
                    "down": true on a float that moves things down the picture as it rises (a Y
                    under the shared contract): a controller's XY pad turns it over, so dragging
                    up moves them up.
                    "glide": seconds a float takes to reach a new value (the suggested time; a
                    patch can override it per instance); DEFAULT_GLIDE when absent.
                    "rate": true marks a rate parameter (a speed, in unit per second); the host
                    accumulates it, and the shader's uniform of that name is the position.
                    "rate": "per_bar" is a rate in unit per bar of the master clock (Geometry's
                    spin, in turns per bar): it moves on with the beats, so it stays in phase
                    with the bar, and a change of speed never jumps its position.
                    "absorbs": {"rate": "<rate id>", "per_turn": n} on a float makes its value
                    absolute (Geometry's rotate, against the canvas): setting it folds the
                    rate's accumulated position, in turns, into where the float is now (n of
                    its units a turn, the nearest way round) and starts the rate again from 0,
                    so nothing jumps and the value set is where it goes.
                    "weighs": ["<float id>", ...] on a float makes it a weight, in seconds
                    (Geometry's weight): those floats of the module (not rates, not whole) move
                    as a critically damped mass following their glide, so a change starts
                    slowly, eases in and keeps its momentum; from rest a step is 90% of the way
                    there after the weight's seconds. A log float moves in log units. Weight 0
                    is no mass: they move as they glide (params.py).
                    "bend": {"rate": "<rate id>", "while": [...], "seconds": "<float id>"} on a
                    float whose range holds -1..1 makes it follow that rate's direction while each
                    condition of "while" holds (a toggle's id, or {"parameter": "<choice id>",
                    "in": [choices]}): its value is then -1 while the rate runs forward and 1
                    while it runs back (kept while it stands), and when that flips it eases
                    across from wherever it is on an S-curve (smoothstep), a whole swing (-1 to
                    1) taking the seconds float's seconds as the flip comes. The rate eases with
                    it: it turns at speed - |speed| x (value - where the value is going), so it
                    slows, stands as the value passes 0 and comes back the other way. Otherwise
                    the float is as set. Magic Moire Studio's follow spin (blend.py: bend_at,
                    spin_lag; Pattern's curl, scoobiekw/MagicLumenSynth#139). The page shows
                    the value as set; the shader sees the bend (params.py).
                    "field": true marks a field-driven float: it also takes a wire (to the
                    parameter's id) and a depth, and the shader reads it per pixel through
                    drive_<id>(<id>) (graph.py).
                    "follows": "stage_white" marks a float that takes the host's Stage white
                    (Kelvin) until the instance sets its own value; `default` is then only the
                    value shown where there is no host. "canvas_width" and "canvas_height"
                    take the canvas's size in px the same way (a Mapping's output size).
                    "whole": true marks a float that only takes whole numbers (an index, such
                    as the Router's program input): values round, and it doesn't glide.
                    "quantize" on a parameter other than a trigger makes its changes wait for
                    that point on the master clock, as a trigger does (the Router's cuts).
                    "swaps": [a, b] on a trigger swaps the values of parameters a and b (of
                    one type) as it lands (the Router's Take).
                    "takes": "<float id>" on a trigger: an argument it is fired with sets that
                    float first (/lumensynth/ptz1/recall 3 sets preset to 3, then recalls it);
                    fired without one, it uses the float as it is.
                    "per_port": "<growing port id>" declares a parameter once for a growing
                    row, of outputs or of inputs: it repeats for each port, as <id>1, <id>2, ...
                    (one per port, numbered as they are), and each is an ordinary parameter (OSC,
                    MIDI learn, modulators, Presets, patches). The declaration itself isn't one.
                    On an output row a per-port pass sees it as port_<id>; on an input row (the
                    Compositor's layers) the module's service reads them (services.py).
                    "per_item": "<list>" declares a parameter once for each item of a list the
                    instance holds (ITEM_LISTS: a Mapping's "surfaces", mapping.py), as
                    <item id>_<id> (surface1_opacity), each an ordinary parameter as above. They
                    come and go with their items (grown()); an item's id is stable, so renaming
                    it changes nothing. Not in the shader: the host's service reads them.
                    "tip": a sentence the page shows on the parameter's label (optional).
                    "multiline": true on a text parameter: it holds several lines, the page gives
                    it a text box, and every line ending that comes in is kept as \\n (newlines).
                    "perform": true marks the parameter for performance by default: the few an
                    instance offers to play live (the TouchOSC export's faders under a Matrix
                    output, scoobiekw/MagicLumenSynth#548). An instance can change it
                    (performance_marks.py, GLOSSARY.md "Performance mark").
                    "shown_by": "<toggle id>": the page shows the parameter only while that
                    toggle of the module is on (the Matrix's Take, shown by use take); or
                    {"parameter": "<choice id>", "in": [choices]}: only while that choice is
                    one of these (the Feedback's Auto gain, in Trails). Parameter.shown_by is
                    the toggle's id, or (choice id, (choices, ...)).
                    "renamed_choices": {"<old choice>": "<its choice now>"} on a choice: a
                    choice that was renamed in place (same index) still answers to its old name,
                    in patches, Presets, Looks and OSC (the Viewer's last_preview became
                    selected, MagicLumenSynth#405). Parameter.renamed_choices is ((old, now), ...).
                    "retired_choices": ["<choice>", ...] on a choice: choices kept working for
                    the patches, Presets and Looks that have them (same index, saved, set by OSC
                    and modulators), but no longer offered: the page lists one only while it is
                    selected, and the TouchOSC export leaves them out (Geometry's kaleidoscope,
                    which the Kaleidoscope module took over, scoobiekw/MagicLumenSynth#586). Not
                    the default.
  mix               true on an Effect (its main input and main output both pictures): the host
                    adds the Mix parameter (MIX, "mix", 0..1, default 1) and blends the pass's
                    main output over its main input by it, in linear light (graph.py). 0 passes
                    the input through (all dry), 1 is the module's full result (all wet). The
                    module's GLSL doesn't see it.
  rests             "<float parameter id>" on a mixed module: it is also at rest (no pass, its
                    input passed through, as at Mix 0: graph.py) while that parameter is at the
                    low end of its range (a Blur's Amount at 0). Or {"<parameter id>": <value>,
                    ...}, its neutral values (Color's and Geometry's,
                    scoobiekw/MagicLumenSynth#887): it is at rest while every one of them is at its
                    value, at any Mix. Name each parameter that changes the picture: a float
                    (a number; a rate is 0, and rests only while it stands at 0), a toggle (true
                    or false) or a choice (one of its choices). Only where the pass then draws
                    its input bit for bit, which it must make sure of itself (an early return
                    with the input's texel as it is: a colour space there and back, or a
                    resample, isn't exact); not for a module with a memory (a history, or a pass
                    that reads its own target). At Half size, or with a field wired to one of
                    them, it draws.
  cuts              true, or [{"parameter": "<id>", "at": n | "in": [values]}, ...], on a module
                    with one output, a picture, and no memory (scoobiekw/MagicLumenSynth#884):
                    while its inputs' "unread" leave one wired input in its picture, and each
                    condition holds (a parameter at a number, or a choice or toggle among some
                    values; a per-port parameter is that input's own), its picture is that input
                    bit for bit, so the host cuts to it as a Router does (graph.py): no pass,
                    and what reads the module reads that input's wire. The Mixer landed on one
                    side; a Compositor showing one layer alone at opacity 1, in a mode that
                    leaves a layer on nothing as it is. An unwired input of a growing row is
                    passed over; any other unwired input counts as in the picture, where it is
                    transparent black. The pass must draw exactly that input then (an early
                    return, as for "rests").
  renamed           {"<old parameter id>": "<its id now>"}: a parameter that was renamed still
                    answers to its old id, in patches, Presets, modulators, OSC and MIDI maps
                    (Color's amount became mix).
  search            ["<word>", ...], other words the node graph's add menu finds the module by,
                    besides its name (Geometry's "crop"). Matches by name come first.
  passes            [{"fragment": "x.frag", "include": ["MoireField.glsl"]}]: the last is the
                    module's own pass, drawing its outputs. Any before it (scoobiekw/MagicLumenSynth#291)
                    each draw into a named picture of the canvas's size, "target" (an id, not
                    index or count), which later passes, the module's own included, read as
                    sampler2D pass_<target>; each declares one output, layout(location = 0).
                    One may also say "format" (TARGET_FORMATS: "rgba16f" as it comes, or "rgba32f"
                    for positions and the like; one format a target), "scale" (its target is the
                    canvas's size divided by this whole number 1 .. MAX_SCALE, rounded up, so a
                    blur can run on fewer pixels; one scale a target: the pass's gl_FragCoord is
                    in its target's pixels, and `resolution` stays the canvas's), "repeat" (runs a frame: a
                    whole number 1 .. MAX_REPEAT, or a float parameter's id with "max_repeat"; a
                    parameter may make it 0), "when_wired" (an output of the module, or a list
                    of them: it runs only while one of them is drawn) and "when" (it runs only while one of these
                    holds: {"parameter": "<choice or toggle id>", "in": [values]} or
                    {"parameter": "<float id>", "above": n}; one, or a list). A pass reads only targets drawn before it or
                    its own, which it reads as the run before left it (ping-pong; checked in its
                    fragment, not in the includes passes share); a repeated pass
                    sees int pass_index (0 ..) and pass_count, so no parameter of such a module may
                    be named pass_<anything>. A per-port pass runs alone (graph.py).
                    The last may say "vertex": {"file": "x.vert", "include": [...]}, its vertex stage in
                    place of the host's: what is the same for the whole frame, worked out once a corner
                    and handed on as `flat out`. It sees what the fragment sees (its uniforms and
                    samplers, 16 of its own), writes gl_Position over the canvas from gl_VertexID (0 .. 2,
                    readback.VERTEX), and includes nothing that takes derivatives (MoireField.glsl).
                    A module with no outputs has no pass ("passes": []): it sends nothing on,
                    and the host reads its input itself (the Viewer: viewers.py).
  services          host services the module needs, by name (services.py), e.g. ["light"].
  history           past frames the module's shader reads by age (history.py has the rest):
                    [{"id", "of": "<input port id>" | "output", "frames": n | "<float id>",
                    "max_frames": n}]. "of" names an input (not a growing row) or "output", the
                    main output as last drawn (or with "port": "<output id>", that output, drawn
                    every frame though nothing reads it: a loop of the module's own); "frames" is a count or the float parameter that sets
                    it, up to "max_frames" (needed with a parameter; history.MAX_FRAMES at most).
                    The host adds HISTORY_PRECISION, how its frames are stored; a module with no
                    outputs or a per-port pass keeps none, and no parameter of the module may take
                    history_precision or a name the shader sees (history_<id>, history_<id>_count).

How the shader sees all this is the graph runner's business (graph.py).
"""
import json
import logging
import re
from dataclasses import dataclass
from dataclasses import field
from dataclasses import replace
from functools import cached_property
from pathlib import Path

from . import history as history_module
from .clock import QUANTIZE
from .history import History
from .prelude import KINDS
from .prelude import SHADERS_DIRS
from .sends import FEEDS
from .services import SERVICES

log = logging.getLogger("lumensynth.manifest")

PARAM_TYPES = ("float", "choice", "toggle", "trigger", "color", "text")
HOST_UNIFORMS = ("resolution", "time", "seed", "beat", "bpm", "beats_per_bar")   # graph.py sets these
# GLSL keywords and words reserved for the future: a parameter id is its uniform's name,
# so one of these fails to compile there (as `active` and `smooth` did), on some drivers if not all
# (NVIDIA takes `active`; Mesa doesn't): refused at load instead. Not `input` and `output`, which are
# reserved too but every driver CI runs on takes (Matrix's `output`). Ids are lowercase, so the
# types with capitals (isampler2D, image2D, ...) can never be one.
GLSL_RESERVED = frozenset("""
attribute const uniform varying buffer shared coherent volatile restrict readonly writeonly
atomic_uint layout centroid flat smooth noperspective patch sample break continue do for while
switch case default if else subroutine in out inout float double int void bool true false
invariant precise discard return mat2 mat3 mat4 dmat2 dmat3 dmat4 mat2x2 mat2x3 mat2x4 mat3x2
mat3x3 mat3x4 mat4x2 mat4x3 mat4x4 vec2 vec3 vec4 ivec2 ivec3 ivec4 bvec2 bvec3 bvec4 dvec2
dvec3 dvec4 uint uvec2 uvec3 uvec4 lowp mediump highp precision struct sampler1D sampler2D
sampler3D samplerCube dmat2x2 dmat2x3 dmat2x4 dmat3x2 dmat3x3 dmat3x4 dmat4x2 dmat4x3 dmat4x4
common partition active asm class union enum typedef template this
resource goto inline noinline public static extern external interface long short half fixed
unsigned superp hvec2 hvec3 hvec4 fvec2 fvec3 fvec4 sampler3DRect filter sizeof
cast namespace using
""".split())
GLOBAL_QUANTIZE = "global"      # a Quantize choice's step that follows the global one (MasterClock.quantize, #903)
QUANTIZE_LABELS = {"immediate": "on the next frame", "next_beat": "at the next beat", "next_bar": "at the next bar",
                   GLOBAL_QUANTIZE: "when the global Quantize says"}
CHOICE_LISTS = {"feeds": FEEDS}     # what "choices_from" can name
MAX_TEXT = 255                  # characters in a text parameter (a Spout sender name is < 256 bytes)
MAX_MULTILINE = 2000            # and in a multiline one, a block of text on screen
DEFAULT_GLIDE = 0.05         # seconds
ITEM_LISTS = ("surfaces",)  # the lists an instance holds that a parameter repeats over ("per_item")
CURVES = ("linear", "log")
FOLLOWS = ("stage_white", "canvas_width", "canvas_height")     # host-wide values a parameter can follow
_ID = re.compile(r"^[a-z][a-z0-9_]*$")
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_READS = re.compile(r"\bpass_([a-z][a-z0-9_]*)\b")
TARGET_FORMATS = ("rgba16f", "rgba32f")     # a pass's target: 16-bit float as it comes, or 32-bit
MAX_REPEAT = 64                             # the most runs of a repeated pass
MAX_SCALE = 8                               # the most a pass's target is scaled down by
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")

# Modules that were replaced: old id -> (the id and version that replaced it). Old patches name
# them and always will, so they stay accepted; they aren't modules, so never offered for a new
# instance. Spout Out and Syphon Out 0.1.0 were Video Out 0.1.0 tied to one platform.
# One only respelled (0.4 spells ids the American way) has no version here: the pinned one, as it was.
RENAMED = {"spout_out": ("video_out", "0.1.0"), "syphon_out": ("video_out", "0.1.0"),
           "colour_map": ("color_map", None), "watercolour": ("watercolor", None)}

MODULES_DIR = Path(__file__).resolve().parent / "modules"
# Includes are found in the module's own folder, then in SHADERS_DIRS (prelude.py).


class ManifestError(ValueError):
    """A manifest, or a patch's reference to a module, that the host can't use."""


class NewerModule(ManifestError):
    """A patch's reference to a version of a module newer than this MagicLumenSynth has: the patch
    doesn't open (an instance of a module that is missing does, bypassed: missing.py)."""


def version_key(version):
    return tuple(int(p) for p in version.split("."))


def _same_text(versions, version):
    """A shader module's version whose PATCH (the crc32 of its text) and MAJOR are `version`'s and
    whose MINOR is later, the latest such: the same text with controls the host added since
    (milkdrop_sources.version), whose defaults change nothing. None where there is none."""
    major, minor, patch = version_key(version)
    later = [v for v, m in versions.items() if m.shader is not None and _VERSION.match(v)
             and version_key(v)[0] == major and version_key(v)[2] == patch and version_key(v)[1] > minor]
    return max(later, key=version_key) if later else None


@dataclass(frozen=True)
class Port:
    id: str
    kind: str
    name: str
    pair: object = False        # False, True or (choice parameter id, frozenset of choices)
    grows: bool = False         # a row of ports <id>1, <id>2, ... keeping one spare (manifests only)
    most: int = None            # a growing row's most ports (manifest "most"), None: no cap
    row: str = None             # a grown port's row (the growing port's id), its number after it
    unread: tuple = None        # inputs: (float parameter id, low, high): not in the picture while that is low .. high
    main: bool = True           # False: a first input that isn't the module's main input (manifest "main")

    def carries_pair(self, params):
        """Whether this output's wire carries a phase pair, for an instance's parameters."""
        if isinstance(self.pair, tuple):
            return params[self.pair[0]] in self.pair[1]
        return self.pair

    @property
    def number(self):
        """A grown port's number in its row ("input3": 3), or None for a port that didn't grow."""
        return int(self.id[len(self.row):]) if self.row else None


@dataclass(frozen=True)
class PrePass:
    """A pass before a module's own (manifest "passes", all but the last): it draws into `target`."""
    target: str
    fragment: str               # its GLSL, includes resolved
    repeat: object = 1          # runs a frame: a whole number, or the id of the float parameter that sets it
    max_repeat: int = 1         # the most runs
    when_wired: tuple = ()      # outputs of the module: it runs only while one of them is drawn (none: always)
    format: str = "rgba16f"     # its target's (TARGET_FORMATS)
    when: tuple = ()            # ((parameter id, "in", frozenset) | (parameter id, "above", n), ...): it runs
                                # only while one of them holds (none: always)
    scale: int = 1              # its target is the canvas's size over this, rounded up

    def runs(self, values):
        """How many times it runs this frame, for an instance's parameter values (0 .. max_repeat)."""
        if self.when and not any(values[pid] in v if test == "in" else values[pid] > v
                                 for pid, test, v in self.when):
            return 0
        if isinstance(self.repeat, int):
            return self.repeat
        return min(max(int(round(values[self.repeat])), 0), self.max_repeat)


@dataclass(frozen=True)
class Parameter:
    id: str
    type: str
    default: object
    unit: str = ""
    range: tuple = None
    curve: str = "linear"
    group: str = ""
    choices: tuple = ()
    rate: bool = False
    glide: float = 0.0          # suggested seconds (floats only)
    field: bool = False         # field-driven (floats only)
    follows: str = None         # a host-wide value (FOLLOWS) it takes unless the instance sets it
    quantize: str = None        # triggers: a QUANTIZE mode, or the choice parameter that picks one
    whole: bool = False         # floats: whole numbers only (no glide)
    swaps: tuple = ()           # triggers: the two parameters whose values it swaps as it lands
    takes: str = None           # triggers: the float an argument it is fired with sets ("takes")
    fade: tuple = None          # triggers: (float id, choice id of its length in beats) for an Auto
    per_port: str = None        # declared once for a growing row, out or in (manifests only)
    per_item: str = None        # declared once for each item of an instance's list (manifests only)
    item: tuple = None          # one item's copy of a per_item parameter: (its declaration's id, item id)
    port: tuple = None          # one port's copy of a per_port parameter: (declaration's id, n, row id)
    per_bar: bool = False       # a rate in unit per bar of the master clock ("rate": "per_bar")
    absorbs: tuple = None       # floats: (rate id, units a turn) folded in as it is set ("absorbs")
    weighs: tuple = ()          # floats: the floats it gives weight to, in seconds ("weighs")
    down: bool = False          # floats: raising it moves things down the picture ("down")
    around: bool = False        # floats: its two ends meet, so what passes one comes in at the other ("around")
    bend: tuple = None          # floats: (rate id, (conditions, as shown_by keeps one), seconds id) ("bend")
    tip: str = ""               # what the page shows on its label
    name: str = ""              # its label, where it isn't its id (a shader's INPUT's LABEL)
    shown_by: object = None     # a toggle's id, or (a choice's id, (its choices)): the page shows it only then
    hidden: bool = False        # the page doesn't show it (an FFGL plugin hid it); still saved and controlled
    renamed_choices: tuple = () # a choice's ((old choice, its choice now), ...) ("renamed_choices")
    retired_choices: tuple = () # a choice's choices kept working but no longer offered ("retired_choices")
    perform: bool = False       # marked for performance by default ("perform", performance_marks.py)
    multiline: bool = False     # text: it holds several lines, their ends kept as \n ("multiline")


MIX = Parameter("mix", "float", 1.0, range=(0.0, 1.0), group="Mix", glide=DEFAULT_GLIDE,
                tip="Wet/dry mix: 0 is all dry (the input as it came in), 1 is all wet (the full effect)")
# How a module's history keeps its frames (history.py): the host adds it to a module that keeps one.
HISTORY_PRECISION = Parameter("history_precision", "choice", history_module.FLOAT16, group="History",
                              choices=history_module.PRECISIONS,
                              tip="How its history keeps each frame: 16-bit float, or 8-bit sRGB (half the memory, "
                                  "pictures only, clamped to 0..1); half resolution takes a quarter of either")


# Bypass (graph.py): the host adds it to every module that draws, except an Output, whose off switch
# is its own. A module with a parameter of its own called bypass keeps that one, and has none of the host's.
BYPASS = Parameter("bypass", "toggle", False, group="Bypass",
                   tip="Bypass: the module does no work, and its main input goes on to its main output "
                       "untouched (a source gives nothing)")
# Half size (graph.py, scoobiekw/MagicLumenSynth#705): the host adds it, before Bypass, to every module that
# has the host's Bypass. While on, the instance draws at half the canvas's width and height (its pass
# targets and histories too, and an imported shader's own passes: #876), and its outputs are scaled
# up to the canvas for what reads them; a module that can't is refused (graph.half_refusal) and
# draws at full size. A module with a parameter of its own called half_size keeps that one.
HALF_SIZE = Parameter("half_size", "toggle", False, group="Bypass",
                      tip="Half size: draws at half the canvas's width and height, about a quarter of the "
                          "GPU's time, and is scaled up for what reads it: softer, and its sizes in px are "
                          "of the smaller picture")
OUTPUT_SERVICES = frozenset({"video", "ndi_out", "omt_out", "fullscreen", "mapping", "combine"})    # the Outputs' (services.py)


@dataclass(frozen=True)
class Manifest:
    id: str
    version: str
    name: str
    inputs: tuple
    outputs: tuple
    parameters: tuple
    fragment: str               # the pass's GLSL, includes resolved (no #version: the host adds it)
    services: tuple = ()
    mix: bool = False           # an Effect the host blends over its main input by MIX (graph.py)
    renamed: tuple = ()         # ((old parameter id, its id now), ...)
    shader: object = field(default=None, compare=False)     # a shader module's (shader_host.Shader)
    about: tuple = ()           # ((what, text), ...): what a shader or plugin says of itself
    plugin: object = field(default=None, compare=False)     # an FFGL plugin's (ffgl_sources.Plugin or Missing)
    folder: tuple = field(default=(), compare=False)        # a shader's or plugin's submenus (shader_folders.place)
    file: str = field(default=None, compare=False)          # the file a shader's or plugin's module was read from
    tip: str = ""               # when to use it: the add menu's tooltip
    history: tuple = ()         # (history.History, ...): the past frames its shader reads
    prepasses: tuple = ()       # (PrePass, ...): the passes before its own, in order
    vertex: str = ""            # its own pass's vertex stage, includes resolved (none: the host's)
    rests: str = None           # a mixed module's float parameter: at rest also while it is at its range's low end
    neutral: tuple = ()         # ((parameter id, its neutral value), ...): at rest also while each is at its value
    cuts: tuple = None          # ((parameter or per-port declaration's id, (values, ...)), ...): what must hold
                                # for it to cut to the one input its picture is ("cuts"); None: it never cuts
    missing: str = None         # a stand-in's: what is missing, its error (missing.py, #430)
    search: tuple = ()          # other words the add menu's search finds it by ("search")

    def __post_init__(self):
        own = any(p is not BYPASS and p.id.lower() == BYPASS.id for p in self.parameters)
        if self.outputs and not own and not OUTPUT_SERVICES & set(self.services) and self.missing is None \
                and (not self.parameters or self.parameters[-1] is not BYPASS):
            half = () if any(p is not HALF_SIZE and p.id.lower() == HALF_SIZE.id for p in self.parameters) \
                else (HALF_SIZE,)
            object.__setattr__(self, "parameters", (*(p for p in self.parameters if p is not BYPASS and p is not HALF_SIZE),
                                                    *half, BYPASS))     # Bypass last, Half size before it

    @cached_property
    def unread(self):
        """((input port id, float parameter id, low, high), ...): the inputs not in the picture while
        their float is low .. high (a port's "unread")."""
        return tuple((p.id, *p.unread) for p in self.inputs if p.unread and not p.grows)

    @cached_property
    def bypass(self):
        """Whether it has the host's Bypass (BYPASS)."""
        return any(p is BYPASS for p in self.parameters)

    @cached_property
    def half_size(self):
        """Whether it has the host's Half size (HALF_SIZE)."""
        return any(p is HALF_SIZE for p in self.parameters)

    @cached_property
    def main_input(self):
        """The id of its main input, which a Bypass, an Effect at rest or a failed pass sends on:
        its first, unless that says "main": false; None where it has none."""
        return self.inputs[0].id if self.inputs and self.inputs[0].main else None

    @cached_property
    def input_ids(self):
        """The ids of its inputs, as a frozenset (asked every frame of every Router)."""
        return frozenset(p.id for p in self.inputs)

    @cached_property
    def follows_parameters(self):
        """Its parameters that follow a host-wide value (Parameter.follows)."""
        return tuple(p for p in self.parameters if p.follows)

    @cached_property
    def rests_parameter(self):
        """The Parameter its "rests" names, or None."""
        return next((p for p in self.parameters if p.id == self.rests), None) if self.rests else None

    @property
    def targets(self):
        """{target: format} of the passes before its own, in the order they're first drawn."""
        return {p.target: p.format for p in self.prepasses}

    def at_rest(self, values):
        """Whether its "rests" parameter (if it has one) is at its range's low end in `values` (a
        parameter's value by id, or a Values' current(Parameter))."""
        p = self.rests_parameter
        if p is None:
            return False
        return values(p) <= p.range[0]

    @cached_property
    def neutral_rates(self):
        """The rate parameters among its neutral values: at rest only while each stands (speed 0)."""
        return tuple(p for p in self.parameters if p.rate and any(pid == p.id for pid, _ in self.neutral))

    def cut_to(self, values, wires):
        """The input port its picture is, exactly, for an instance's parameter `values` (by id) and
        `wires` in (manifest "cuts"): the one wired input its inputs' "unread" leave in the
        picture, while each of its conditions holds; None where it blends, or never cuts."""
        if self.cuts is None:
            return None
        left = None
        for port in self.inputs:
            unread = port.unread
            if unread is not None and unread[0] not in wires and unread[1] <= values[unread[0]] <= unread[2]:
                continue                    # not in the picture
            if port.id not in wires:
                if port.row is not None:
                    continue                # a growing row's unwired port is passed over
                return None                 # in the picture, as transparent black
            if left is not None:
                return None                 # two in the picture
            left = port
        if left is None:
            return None
        by_id = self._lookup[0]
        for pid, allowed in self.cuts:
            p = by_id.get(f"{pid}{left.number}" if left.row is not None and pid not in by_id else pid)
            if p is None or p.id in wires or values[p.id] not in allowed:
                return None
        return left.id

    @property
    def hosted(self):
        """Whether it runs outside code (a shader's or an FFGL plugin's), not a module folder's."""
        return self.shader is not None or self.plugin is not None

    def parameter(self, pid):
        """The parameter `pid`, also by an old id it was renamed from, and ignoring case (control
        addresses are matched lowercase, and a shader's ids keep its NAMEs' capitals); None if
        there is none."""
        if not isinstance(pid, str):
            return None
        by_id, renamed = self._lookup
        pid = renamed.get(pid, pid)
        return by_id.get(pid) or next((p for p in self.parameters if p.id.lower() == pid.lower()), None)

    @cached_property
    def _lookup(self):
        """({parameter id: the parameter}, {old id: its id now}): parameter() is asked several
        hundred times a frame."""
        by_id = {}
        for p in self.parameters:
            by_id.setdefault(p.id, p)
        return by_id, dict(self.renamed)

    def current_ids(self, d):
        """The dict `d`, keyed by parameter id, with old ids (renamed) as their ids now; where
        both are there the id now wins. Not a dict: {}."""
        if not isinstance(d, dict):
            return {}
        renamed = dict(self.renamed)
        out = {renamed[k]: v for k, v in d.items() if k in renamed}
        out.update((k, v) for k, v in d.items() if k not in renamed)
        return out

    def grown(self, wired, wired_outputs=(), items=None):
        """This module as an instance with the input ports in `wired` and the output ports in
        `wired_outputs` (ids) wired has it, holding `items` ({list: [item ids]}, ITEM_LISTS):
        each growing row becomes <id>1 .. <id>n, n the highest wired plus one (a spare, up to the
        row's "most"), each per-port parameter one parameter per port of its row, and each
        per-item parameter one per item of its list, item by item. A module with neither is
        itself."""
        if not any(p.grows for p in self.inputs + self.outputs) and not any(p.per_item for p in self.parameters):
            return self
        inputs, outputs = _grow_row(self.inputs, wired), _grow_row(self.outputs, wired_outputs)
        params, per_item = [], [p for p in self.parameters if p.per_item is not None]
        for p in self.parameters:
            if p.per_item is not None:
                continue                        # after the ports, item by item (below)
            if p.per_port is None:
                params.append(p)
                continue
            n = sum(1 for o in inputs + outputs if o.row == p.per_port)
            params += [replace(p, id=f"{p.id}{i}", per_port=None, port=(p.id, i, p.per_port),
                               name=f"{p.name} {i}" if p.name else "") for i in range(1, n + 1)]
        taken = {p.id for p in params}
        for lst in dict.fromkeys(p.per_item for p in per_item):
            for item in (items or {}).get(lst, ()):
                params += [replace(p, id=f"{item}_{p.id}", per_item=None, item=(p.id, item), name="") for p in per_item
                           if p.per_item == lst and f"{item}_{p.id}" not in taken]
        return replace(self, inputs=inputs, outputs=outputs, parameters=tuple(params))

    @property
    def per_port_pass(self):
        """Whether its pass runs once per output port (a growing output row)."""
        return any(p.grows or p.row is not None for p in self.outputs)

    @property
    def triggers(self):
        """The module's Triggers (its "trigger" parameters), in manifest order."""
        return tuple(p for p in self.parameters if p.type == "trigger")


def _grow_row(ports, wired):
    """`ports` with each growing row as <id>1 .. <id>n, n the highest of `wired` plus one."""
    out = []
    for p in ports:
        if not p.grows:
            out.append(p)
            continue
        row = re.compile(rf"^{re.escape(p.id)}([1-9][0-9]*)$")
        n = max((int(m.group(1)) for m in map(row.match, wired) if m), default=0) + 1
        n = n if p.most is None else min(n, p.most)
        out += [Port(f"{p.id}{i}", p.kind, f"{p.name} {i}", row=p.id,
                     unread=p.unread and (f"{p.unread[0]}{i}", *p.unread[1:])) for i in range(1, n + 1)]
    return tuple(out)


def _ports(raw, where):
    ports = []
    for p in raw:
        if not _ID.match(str(p.get("id", ""))):
            raise ManifestError(f"{where}: bad port id {p.get('id')!r}")
        if p.get("kind") not in KINDS:
            raise ManifestError(f"{where}: port {p['id']} has unknown kind {p.get('kind')!r}")
        pair = p.get("pair", False)
        if isinstance(pair, dict):
            pair = (pair.get("parameter"), frozenset(pair.get("in", ())))
        elif not isinstance(pair, bool):
            raise ManifestError(f"{where}: port {p['id']}'s pair must be true/false or {{parameter, in}}")
        if pair and p["kind"] != "phase":
            raise ManifestError(f"{where}: port {p['id']} carries a pair but isn't a phase")
        grows = p.get("grows", False)
        if grows not in (True, False) or (grows and p["kind"] != "picture"):
            raise ManifestError(f"{where}: only a picture port grows ({p['id']})")
        most = p.get("most")
        if most is not None and (not grows or isinstance(most, bool) or not isinstance(most, int) or most < 1):
            raise ManifestError(f"{where}: most caps a growing port, at a whole number 1 or more ({p['id']})")
        unread = p.get("unread")
        if unread is not None:
            at = unread.get("at") if isinstance(unread, dict) else None
            ends = at if isinstance(at, list) and len(at) == 2 else [at, at]
            if (any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in ends) or ends[0] > ends[1]
                    or not isinstance(unread.get("parameter"), str)):
                raise ManifestError(f"{where}: port {p['id']}'s unread is {{parameter: a float's id, at: a number "
                                    "or [lowest, highest]}")
            unread = (unread["parameter"], float(ends[0]), float(ends[1]))
        main = p.get("main", True)
        if main not in (True, False):
            raise ManifestError(f"{where}: port {p['id']}'s main is true or false, not {main!r}")
        ports.append(Port(p["id"], p["kind"], p.get("name", p["id"]), pair, grows, most, unread=unread, main=main))
    return tuple(ports)


def _check_unread(inputs, outputs, params, where):
    """An input's "unread" names a float of the module: for a growing row, one of its per-port ones."""
    if any(p.unread for p in outputs):
        raise ManifestError(f"{where}: only an input has unread")
    for port in inputs:
        if port.unread and not any(p.id == port.unread[0] and p.type == "float"
                                   and p.per_port == (port.id if port.grows else None) for p in params):
            raise ManifestError(f"{where}: port {port.id}'s unread names no float parameter"
                                + (" of its row" if port.grows else ""))


def _check_pairs(outputs, params, where):
    for port in outputs:
        if isinstance(port.pair, tuple):
            choice = next((p for p in params if p.id == port.pair[0] and p.type == "choice"), None)
            if choice is None or not port.pair[1] <= set(choice.choices):
                raise ManifestError(f"{where}: port {port.id}'s pair names an unknown choice parameter or choice")


def _reserved(pid, numbered=False):
    """Whether `pid` can't be a uniform's name: a GLSL reserved word, gl_ or __ (reserved too), or,
    for a per_port declaration (its uniforms are <id>1, <id>2, ...), a word once numbered (vec)."""
    if pid in GLSL_RESERVED or pid.startswith("gl_") or "__" in pid:
        return True
    return numbered and any(w.startswith(pid) and w[len(pid):].isdigit() for w in GLSL_RESERVED)


def newlines(text):
    """`text` with each line ending, Windows' (\\r\\n) or an old Mac's (\\r), as \\n: how a multiline
    text parameter keeps it."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _parameter(raw, where):
    pid, ptype = raw.get("id", ""), raw.get("type")
    if not _ID.match(str(pid)):
        raise ManifestError(f"{where}: bad parameter id {pid!r}")
    if pid in HOST_UNIFORMS:
        raise ManifestError(f"{where}: parameter id {pid!r} is a uniform the host sets (graph.py)")
    if _reserved(pid, raw.get("per_port") is not None):
        raise ManifestError(f"{where}: parameter id {pid!r} is a GLSL reserved word (its uniform's name)")
    if ptype not in PARAM_TYPES:
        raise ManifestError(f"{where}: parameter {pid} has unknown type {ptype!r}")
    default = raw.get("default")
    glide, field = raw.get("glide", DEFAULT_GLIDE), bool(raw.get("field", False))
    if (field or "glide" in raw) and ptype != "float":
        raise ManifestError(f"{where}: only float parameters glide or are field-driven ({pid} is a {ptype})")
    if not isinstance(glide, (int, float)) or glide < 0:
        raise ManifestError(f"{where}: parameter {pid}'s glide must be seconds, 0 or more")
    around = raw.get("around", False)
    if not isinstance(around, bool) or around and (ptype != "float" or raw.get("curve", "linear") != "linear" or raw.get("rate")):
        raise ManifestError(f"{where}: only a linear float, not a rate, goes around ({pid})")
    follows = raw.get("follows")
    if follows is not None and (follows not in FOLLOWS or ptype != "float"):
        raise ManifestError(f"{where}: parameter {pid} can't follow {follows!r} (floats follow one of {FOLLOWS})")
    multiline = raw.get("multiline", False)
    if not isinstance(multiline, bool) or "multiline" in raw and ptype != "text":
        raise ManifestError(f"{where}: only a text parameter is multiline, true or false ({pid})")
    rng, curve, choices = raw.get("range"), raw.get("curve", "linear"), tuple(raw.get("choices", ()))
    if "choices_from" in raw:           # a list the host keeps, so a module never repeats it
        if ptype != "choice" or "choices" in raw or raw["choices_from"] not in CHOICE_LISTS:
            raise ManifestError(f"{where}: choices_from names one of {sorted(CHOICE_LISTS)}, for a choice "
                                f"parameter without choices of its own ({pid})")
        choices = CHOICE_LISTS[raw["choices_from"]]
    if ptype == "float":
        if not (isinstance(rng, list) and len(rng) == 2 and rng[0] < rng[1]):
            raise ManifestError(f"{where}: float parameter {pid} needs a range [low, high]")
        if curve not in CURVES:
            raise ManifestError(f"{where}: parameter {pid} has unknown curve {curve!r}")
        if curve == "log" and rng[0] <= 0:
            raise ManifestError(f"{where}: log parameter {pid} needs a range above 0")
        if not isinstance(default, (int, float)) or not rng[0] <= default <= rng[1]:
            raise ManifestError(f"{where}: parameter {pid}'s default {default!r} is outside its range")
        rng, default = (float(rng[0]), float(rng[1])), float(default)
    elif ptype == "choice":
        if not choices or default not in choices:
            raise ManifestError(f"{where}: choice parameter {pid} needs choices including its default")
    elif ptype == "toggle":
        if not isinstance(default, bool):
            raise ManifestError(f"{where}: toggle parameter {pid} needs a true/false default")
    elif ptype == "trigger":
        default = 0
    elif ptype == "text":
        if multiline and isinstance(default, str):
            default = newlines(default)
        most = MAX_MULTILINE if multiline else MAX_TEXT
        if not isinstance(default, str) or not 0 < len(default.strip()) <= most:
            raise ManifestError(f"{where}: text parameter {pid} needs a default of 1 .. {most} characters")
    elif not (isinstance(default, str) and _COLOR.match(default)):
        raise ManifestError(f"{where}: color parameter {pid} needs a '#rrggbb' default")
    renamed_choices = raw.get("renamed_choices", {})        # old names: none a choice it has, in any case
    if "renamed_choices" in raw and (ptype != "choice" or not isinstance(renamed_choices, dict) or any(
            not isinstance(old, str) or old.lower() in {c.lower() for c in choices} or new not in choices
            for old, new in renamed_choices.items())):
        raise ManifestError(f"{where}: renamed_choices maps old names to choices {pid} has, not {renamed_choices!r}")
    retired_choices = raw.get("retired_choices", [])        # some of its choices, never the default
    if "retired_choices" in raw and (ptype != "choice" or not isinstance(retired_choices, list) or any(
            c not in choices or c == default for c in retired_choices)):
        raise ManifestError(f"{where}: retired_choices lists choices of {pid} other than its default, not {retired_choices!r}")
    quantize = raw.get("quantize")
    if quantize is not None and ptype == "text":
        raise ManifestError(f"{where}: a text parameter isn't quantized ({pid})")
    if ptype == "trigger" and quantize is None:
        quantize = QUANTIZE[0]
    whole = raw.get("whole", False)
    if whole not in (True, False) or (whole and ptype != "float"):
        raise ManifestError(f"{where}: only a float is whole ({pid})")
    if whole:
        glide = 0.0
        if default != round(default):
            raise ManifestError(f"{where}: whole parameter {pid}'s default must be a whole number")
    swaps = tuple(raw.get("swaps", ()))
    takes = raw.get("takes")
    if takes is not None and ptype != "trigger":
        raise ManifestError(f"{where}: only a trigger takes an argument ({pid})")
    if swaps and (ptype != "trigger" or len(swaps) != 2):
        raise ManifestError(f"{where}: only a trigger swaps, and it swaps two parameters ({pid})")
    fade = raw.get("fade")
    if fade is not None:
        if ptype != "trigger" or not isinstance(fade, dict):
            raise ManifestError(f"{where}: only a trigger fades, with {{parameter, beats}} ({pid})")
        fade = (fade.get("parameter"), fade.get("beats"))
    rate = raw.get("rate", False)
    if rate not in (True, False, "per_bar") or (rate and ptype != "float"):
        raise ManifestError(f"{where}: a rate is a float, with rate true or \"per_bar\" ({pid})")
    down = raw.get("down", False)
    if not isinstance(down, bool) or (down and ptype != "float"):
        raise ManifestError(f"{where}: only a float counts down the picture, with down true ({pid})")
    absorbs = raw.get("absorbs")
    if absorbs is not None:
        if ptype != "float" or rate or not isinstance(absorbs, dict) or not isinstance(absorbs.get("rate"), str)                 or not isinstance(absorbs.get("per_turn"), (int, float)) or absorbs["per_turn"] <= 0:
            raise ManifestError(f"{where}: only a float that isn't a rate absorbs a rate, with "
                                f"{{rate, per_turn}} ({pid})")
        absorbs = (absorbs["rate"], float(absorbs["per_turn"]))
    weighs = raw.get("weighs", [])
    if not isinstance(weighs, list) or not all(isinstance(w, str) for w in weighs) \
            or (weighs and (ptype != "float" or rate or whole or rng[0] < 0)):
        raise ManifestError(f"{where}: only a float of seconds (not a rate) weighs, a list of parameter ids ({pid})")
    bend = raw.get("bend")
    if bend is not None:
        if ptype != "float" or rate or whole or rng[0] > -1 or rng[1] < 1 or not isinstance(bend, dict) \
                or set(bend) != {"rate", "while", "seconds"} or not isinstance(bend["rate"], str) \
                or not isinstance(bend["seconds"], str) or not isinstance(bend["while"], list):
            raise ManifestError(f"{where}: only a float with -1..1 in its range (not a rate or whole) bends, with "
                                f"{{rate, while: [conditions], seconds}} ({pid})")
        bend = (bend["rate"], tuple(_shown_by(c) for c in bend["while"]), bend["seconds"])
    per_port = raw.get("per_port")
    if per_port is not None and (not isinstance(per_port, str) or ptype in ("trigger", "text") or field):
        raise ManifestError(f"{where}: per_port names a growing row, on a value parameter ({pid})")
    per_item = raw.get("per_item")
    if per_item is not None and (per_item not in ITEM_LISTS or ptype in ("trigger", "text") or field or rate
                                 or follows or per_port is not None):
        raise ManifestError(f"{where}: per_item names a list an instance holds ({', '.join(ITEM_LISTS)}), "
                            f"on a plain value parameter ({pid})")
    perform = raw.get("perform", False)
    if not isinstance(perform, bool):
        raise ManifestError(f"{where}: a parameter's perform is true or false, not {perform!r} ({pid})")
    return Parameter(pid, ptype, default, raw.get("unit", ""), tuple(rng) if rng else None, curve,
                     raw.get("group", ""), choices, bool(rate),
                     float(glide) if ptype == "float" else 0.0, field, follows, quantize,
                     whole=whole, swaps=swaps, takes=takes, fade=fade, per_port=per_port, per_item=per_item, per_bar=rate == "per_bar",
                     absorbs=absorbs, weighs=tuple(weighs), down=down, around=around, bend=bend, tip=str(raw.get("tip", "")), name=str(raw.get("name", "")),
                     shown_by=_shown_by(raw.get("shown_by")),
                     renamed_choices=tuple(sorted(renamed_choices.items())),
                     retired_choices=tuple(retired_choices), perform=perform, multiline=multiline)


def _beats(choice):
    """A choice's choices as numbers of beats (all above 0), or None if they aren't."""
    try:
        beats = [float(c) for c in choice.choices]
    except ValueError:
        return None
    return beats if all(b > 0 for b in beats) else None


def _check_fades(params, where):
    """A trigger's fade names a float parameter and a choice of numbers of beats."""
    for p in params:
        if p.fade is None:
            continue
        target = next((c for c in params if c.id == p.fade[0] and c.type == "float"), None)
        length = next((c for c in params if c.id == p.fade[1] and c.type == "choice"), None)
        if target is None or length is None or _beats(length) is None:
            raise ManifestError(f"{where}: trigger {p.id}'s fade needs a float parameter and a choice "
                                f"parameter of numbers of beats, not {p.fade!r}")


def _check_absorbs(params, where):
    """What a float absorbs is a rate parameter of the module."""
    for p in params:
        if p.absorbs and not any(c.id == p.absorbs[0] and c.rate for c in params):
            raise ManifestError(f"{where}: parameter {p.id} absorbs a rate parameter, not {p.absorbs[0]!r}")


def _check_weighs(params, where):
    """What a weight weighs are floats of the module that aren't rates, whole or weights, each weighed once."""
    seen = set()
    for p in params:
        for w in p.weighs:
            c = next((c for c in params if c.id == w), None)
            if c is None or c.type != "float" or c.rate or c.whole or c.weighs or c is p or w in seen:
                raise ManifestError(f"{where}: parameter {p.id} weighs floats that aren't rates or whole, "
                                    f"once each, not {w!r}")
            seen.add(w)


def _check_bends(params, where):
    """A float bends with a rate parameter of the module, while toggles (or choices in some of
    their choices) of it say so, over the seconds a float of it gives."""
    def condition(c):
        if isinstance(c, tuple):
            return any(q.id == c[0] and q.type == "choice" and c[1] and all(v in q.choices for v in c[1])
                       for q in params)
        return any(q.id == c and q.type == "toggle" for q in params)

    for p in params:
        if p.bend is None:
            continue
        rate, conditions, seconds = p.bend
        if not any(q.id == rate and q.rate for q in params) or not all(condition(c) for c in conditions) \
                or not any(q.id == seconds and q.type == "float" and not q.rate for q in params):
            raise ManifestError(f"{where}: parameter {p.id}'s bend names a rate parameter, toggles or "
                                f'{{"parameter": <a choice>, "in": [some of its choices]}} it bends while, '
                                f"and a float of seconds, not {p.bend!r}")


def _shown_by(raw):
    """A manifest "shown_by" as Parameter.shown_by keeps it (checked by _check_shown_by)."""
    if isinstance(raw, dict) and set(raw) == {"parameter", "in"} and isinstance(raw["in"], list):
        return (raw["parameter"], tuple(raw["in"]))
    return raw


def _check_shown_by(params, where):
    """What shows a parameter (manifest "shown_by") is another parameter of the module: a toggle,
    or a choice with some of its choices."""
    for p in params:
        s = p.shown_by
        if s is None:
            continue
        if isinstance(s, tuple):
            ok = len(s[1]) > 0 and any(c.id == s[0] and c.type == "choice" and c is not p
                                       and all(v in c.choices for v in s[1]) for c in params)
        else:
            ok = any(c.id == s and c.type == "toggle" and c is not p for c in params)
        if not ok:
            raise ManifestError(f"{where}: parameter {p.id}'s shown_by must name a toggle parameter, or be "
                                f'{{"parameter": <a choice>, "in": [some of its choices]}}, not {s!r}')


def _check_quantize(params, where):
    """A parameter's quantize is a mode, or a choice parameter whose choices are modes; what a
    trigger swaps is two parameters of one type."""
    for p in params:
        if p.swaps:
            a, b = (next((q for q in params if q.id == s), None) for s in p.swaps)
            if a is None or b is None or a.type != b.type or a.type == "trigger" or a is b:
                raise ManifestError(f"{where}: trigger {p.id} swaps two parameters of one type, not {p.swaps!r}")
        if p.takes is not None and not any(q.id == p.takes and q.type == "float" for q in params):
            raise ManifestError(f"{where}: trigger {p.id} takes a float parameter of its module, not {p.takes!r}")
        if p.quantize is None or p.quantize in QUANTIZE:
            continue
        choice = next((c for c in params if c.id == p.quantize and c.type == "choice"), None)
        if choice is None or not set(choice.choices) <= {*QUANTIZE, GLOBAL_QUANTIZE}:
            raise ManifestError(f"{where}: parameter {p.id}'s quantize must be one of {QUANTIZE} or a choice "
                                f"parameter of them, not {p.quantize!r}")


def _check_growing(inputs, outputs, params, where):
    """A growing output is its module's only output; a per-port parameter names a growing row
    (of outputs or inputs)."""
    if any(p.grows for p in outputs) and len(outputs) != 1:
        raise ManifestError(f"{where}: a growing output is its module's only output")
    rows = {p.id for p in inputs + outputs if p.grows}
    for p in params:
        if p.per_port is not None and p.per_port not in rows:
            raise ManifestError(f"{where}: parameter {p.id}'s per_port must name a growing output or input, "
                                f"not {p.per_port!r}")


def _check_mix(raw, inputs, outputs, params, where):
    """Whether the module is mixed (manifest "mix"): an Effect, a picture main input and a picture
    main output, not a per-port pass, with no parameter of its own called mix."""
    mix = raw.get("mix", False)
    if mix not in (True, False):
        raise ManifestError(f"{where}: mix is true or false")
    if mix and not (inputs and outputs and inputs[0].kind == "picture" and not inputs[0].grows and inputs[0].main
                    and outputs[0].kind == "picture" and not outputs[0].grows):
        raise ManifestError(f"{where}: only an Effect (a picture main input and main output) is mixed")
    if mix and any(p.id == MIX.id for p in params):
        raise ManifestError(f"{where}: a mixed module's {MIX.id} parameter is the host's")
    return mix


def _rests(raw, mix, params, where):
    """A mixed module's "rests": the float parameter whose range's low end rests it, or None (also
    for its other form, an object: _neutral)."""
    rests = raw.get("rests")
    if rests is None or isinstance(rests, dict):
        return None
    p = next((p for p in params if p.id == rests), None)
    if not mix or p is None or p.type != "float" or p.rate or p.per_port is not None or p.per_item is not None:
        raise ManifestError(f"{where}: rests names a float parameter of a mixed module, not {rests!r}")
    return rests


def _remembers(histories, prepasses):
    """Whether a module has a memory: a history, or a pass that reads its own target (which holds
    what the frame before left in it)."""
    return bool(histories) or any(p.target in _reads(p.fragment) for p in prepasses)


def _neutral(raw, mix, params, histories, prepasses, where):
    """A mixed module's neutral values ("rests" as an object), ((parameter id, value), ...): each
    names a float (a number in its range; a rate: 0), a toggle (true or false) or a choice (one of
    its choices) of the module, not a per-port or per-item one."""
    found = raw.get("rests")
    if not isinstance(found, dict):
        return ()
    if not mix or not found:
        raise ManifestError(f"{where}: rests gives the neutral values of a mixed module's parameters")
    if _remembers(histories, prepasses):
        raise ManifestError(f"{where}: rests gives neutral values only for a module with no memory "
                            "(no history, no pass that reads its own target)")
    out = []
    for pid, value in found.items():
        p = next((p for p in params if p.id == pid), None)
        if p is None or p is MIX or p.per_port is not None or p.per_item is not None:
            raise ManifestError(f"{where}: rests names a parameter of the module, not {pid!r}")
        if p.type == "float":
            good = (isinstance(value, (int, float)) and not isinstance(value, bool)
                    and (value == 0 if p.rate else p.range[0] <= value <= p.range[1]))
            value = float(value) if good else value
        elif p.type == "toggle":
            good = isinstance(value, bool)
        else:
            good = p.type == "choice" and value in p.choices
        if not good:
            raise ManifestError(f"{where}: rests gives {pid} a neutral value it can take (a float in its range, "
                                f"a rate 0, a toggle true or false, a choice one of its choices), not {value!r}")
        out.append((pid, value))
    return tuple(out)


def _cuts(raw, inputs, outputs, params, histories, prepasses, where):
    """A module's "cuts", ((parameter id, (values, ...)), ...), or None where it has none: true, or
    a list of {"parameter", "at": n} (a float) and {"parameter", "in": [values]} (a choice or a
    toggle), on a module with one output, a picture, picture inputs and no memory."""
    found = raw.get("cuts")
    if found is None or found is False:
        return None
    found = [] if found is True else found
    if not isinstance(found, list) or not all(isinstance(c, dict) for c in found):
        raise ManifestError(f"{where}: cuts is true or a list of {{parameter, at}} and {{parameter, in}}")
    if (len(outputs) != 1 or outputs[0].kind != "picture" or outputs[0].grows or not inputs
            or any(p.kind != "picture" for p in inputs) or _remembers(histories, prepasses)):
        raise ManifestError(f"{where}: only a module with picture inputs, one output (a picture) and no memory cuts")
    out = []
    for c in found:
        p = next((p for p in params if p.id == c.get("parameter")), None)
        if p is None or p.rate or p.per_item is not None:
            raise ManifestError(f"{where}: cuts names a parameter of the module, not {c.get('parameter')!r}")
        if p.type == "float" and isinstance(c.get("at"), (int, float)) and not isinstance(c.get("at"), bool):
            allowed = (float(c["at"]),)
        elif p.type == "choice" and isinstance(c.get("in"), list) and c["in"] and set(c["in"]) <= set(p.choices):
            allowed = tuple(c["in"])
        elif p.type == "toggle" and isinstance(c.get("in"), list) and c["in"] \
                and all(isinstance(v, bool) for v in c["in"]):
            allowed = tuple(c["in"])
        else:
            raise ManifestError(f"{where}: cuts takes {p.id} at a number (a float) or in a list of its values "
                                "(a choice or a toggle)")
        out.append((p.id, allowed))
    return tuple(out)


def _renamed(raw, params, where):
    """A manifest's renamed parameters, ((old id, id now), ...): each names a parameter it has,
    from an id it doesn't."""
    renamed = raw.get("renamed", {})
    ids = {p.id for p in params}
    if not isinstance(renamed, dict) or any(not _ID.match(str(old)) or old in ids or new not in ids
                                            for old, new in renamed.items()):
        raise ManifestError(f"{where}: renamed maps old parameter ids to parameters it has, not {renamed!r}")
    return tuple(sorted(renamed.items()))


def _search(raw, where):
    """A manifest's other search words ("search"), as a tuple."""
    words = raw.get("search", [])
    if not isinstance(words, list) or not all(isinstance(w, str) and w.strip() for w in words):
        raise ManifestError(f"{where}: search is a list of words the add menu finds it by, not {words!r}")
    return tuple(words)


def _history(raw, inputs, outputs, params, where):
    """A manifest's histories ("history"), checked against its ports and parameters."""
    found = raw.get("history", [])
    if not isinstance(found, list):
        raise ManifestError(f"{where}: history is a list of {{id, of, frames, max_frames}}")
    if found and (not outputs or any(p.grows for p in outputs)):
        raise ManifestError(f"{where}: only a module with one pass to its outputs (not a growing row) keeps history")
    out, ids = [], {p.id for p in params}
    for h in found:
        hid = h.get("id") if isinstance(h, dict) else None
        if not _ID.match(str(hid)) or hid == "precision" or any(o.id == hid for o in out):
            raise ManifestError(f"{where}: bad or repeated history id {hid!r}")
        taken = {f"history_{hid}", f"history_{hid}_count"} & ids
        if taken:
            raise ManifestError(f"{where}: parameter {taken.pop()} takes a name history {hid} declares")
        of, port = h.get("of"), h.get("port")
        if of != "output" and not any(p.id == of and not p.grows for p in inputs):
            raise ManifestError(f"{where}: history {hid} is of \"output\" or an input port, not {of!r}")
        if port is not None and (of != "output" or not any(p.id == port for p in outputs)):
            raise ManifestError(f"{where}: history {hid}'s port is one of its outputs, with of \"output\", "
                                f"not {port!r}")
        frames, most = h.get("frames"), h.get("max_frames")
        if most is None and _whole(frames):
            most = frames
        if not _whole(most) or not 1 <= most <= history_module.MAX_FRAMES:
            raise ManifestError(f"{where}: history {hid}'s max_frames is a whole number, 1 .. "
                                f"{history_module.MAX_FRAMES}")
        if _whole(frames):
            if not 1 <= frames <= most:
                raise ManifestError(f"{where}: history {hid} keeps 1 .. max_frames frames, not {frames}")
        elif not any(p.id == frames and p.type == "float" and p.per_port is None and p.per_item is None
                     and "max_frames" in h for p in params):
            raise ManifestError(f"{where}: history {hid}'s frames is a whole number or a float parameter's id "
                                f"(with max_frames), not {frames!r}")
        out.append(History(hid, of, frames, most, port))
    return tuple(out)


def _pass_source(raw, folder, where):
    """A pass's GLSL (its includes, then its fragment), and its fragment alone."""
    src = [_include(name, folder) for name in raw.get("include", [])]
    try:
        src.append((folder / raw["fragment"]).read_text(encoding="utf-8"))
    except (KeyError, OSError, TypeError) as e:
        raise ManifestError(f"{where}: pass fragment: {e}") from e
    return "\n".join(src), src[-1]


def _vertex_source(raw, folder, where):
    """A pass's own vertex stage (its includes, then its file), "" for one that has none."""
    v = raw.get("vertex")
    if v is None:
        return ""
    if not isinstance(v, dict):
        raise ManifestError(f"{where}: a pass's vertex is {{\"file\", \"include\"}}, not {v!r}")
    return _pass_source({"fragment": v.get("file"), "include": v.get("include", [])}, folder, where)[0]


def _reads(src):
    """The targets a pass's GLSL reads (the pass_<target> it names)."""
    return set(_READS.findall(src)) - {"index", "count"}


def _prepasses(found, last, folder, outputs, params, where):
    """The passes before a module's own (all but the last of "passes"), checked: each draws into a
    target and its fragment (not its includes, which passes share) reads only targets drawn before
    it or by itself; the last (its fragment `last`) draws into none."""
    out, formats, scales = [], {}, {}
    taken = [p.id for p in params if p.id.startswith("pass_")] if found else []
    if taken:
        raise ManifestError(f"{where}: parameter {taken[0]} takes a name its passes see (pass_...)")
    for n, raw in enumerate(found, 1):
        target = raw.get("target")
        if not isinstance(target, str) or not _ID.match(target) or target in ("index", "count"):
            raise ManifestError(f"{where}: pass {n} draws into a target, named as an id (not index or count), "
                                f"not {target!r}")
        scale = raw.get("scale", scales.get(target, 1))
        if not _whole(scale) or not 1 <= scale <= MAX_SCALE:
            raise ManifestError(f"{where}: pass {n}'s scale is a whole number 1 .. {MAX_SCALE}, not {scale!r}")
        if scales.setdefault(target, scale) != scale:
            raise ManifestError(f"{where}: target {target} has one scale: pass {n} gives it {scale}, "
                                f"an earlier pass {scales[target]}")
        fmt = raw.get("format", formats.get(target, TARGET_FORMATS[0]))
        if fmt not in TARGET_FORMATS:
            raise ManifestError(f"{where}: pass {n}'s format is one of {', '.join(TARGET_FORMATS)}, not {fmt!r}")
        if formats.setdefault(target, fmt) != fmt:
            raise ManifestError(f"{where}: target {target} has one format: pass {n} gives it {fmt}, "
                                f"an earlier pass {formats[target]}")
        repeat, most = raw.get("repeat", 1), raw.get("max_repeat")
        if _whole(repeat):
            if not 1 <= repeat <= MAX_REPEAT:
                raise ManifestError(f"{where}: pass {n}'s repeat is 1 .. {MAX_REPEAT}, not {repeat}")
            most = repeat
        elif not any(p.id == repeat and p.type == "float" and p.per_port is None and p.per_item is None
                     for p in params):
            raise ManifestError(f"{where}: pass {n}'s repeat is a whole number or a float parameter's id, "
                                f"not {repeat!r}")
        elif not _whole(most) or not 1 <= most <= MAX_REPEAT:
            raise ManifestError(f"{where}: pass {n} repeats by a parameter, so it needs max_repeat, "
                                f"a whole number 1 .. {MAX_REPEAT}")
        wired = raw.get("when_wired", ())
        wired = (wired,) if isinstance(wired, str) else wired
        ids = {o.id for o in outputs}
        if (not isinstance(wired, (list, tuple)) or ("when_wired" in raw and not wired)
                or not all(isinstance(w, str) and w in ids for w in wired)):
            raise ManifestError(f"{where}: pass {n}'s when_wired is one of its outputs or a list of them, "
                                f"not {raw['when_wired']!r}")
        wired = tuple(wired)
        when = _when(raw.get("when", []), params, f"{where}: pass {n}'s when")
        src, own = _pass_source(raw, folder, where)
        early = _reads(own) - set(formats)
        if early:
            raise ManifestError(f"{where}: pass {n} reads pass_{sorted(early)[0]} before any pass draws it")
        out.append(PrePass(target, src, repeat, most, wired, fmt, when, scale))
    unknown = _reads(last) - set(formats)
    if unknown:
        raise ManifestError(f"{where}: the last pass reads pass_{sorted(unknown)[0]}, which no pass draws")
    return tuple(out)


def _when(found, params, where):
    """A pass's "when" (one condition, or a list of them, any of which runs it), checked against
    the parameters: {"parameter": <choice or toggle id>, "in": [values]} or {"parameter": <float
    id>, "above": n}."""
    found = [found] if isinstance(found, dict) else found
    if not isinstance(found, list):
        raise ManifestError(f"{where} is a condition or a list of them, not {found!r}")
    out = []
    for c in found:
        p = next((p for p in params if isinstance(c, dict) and p.id == c.get("parameter")), None)
        if p is None or p.per_port is not None or p.per_item is not None:
            raise ManifestError(f"{where} names one of the module's parameters, not {c!r}")
        if p.type in ("choice", "toggle") and isinstance(c.get("in"), list) and "above" not in c:
            allowed = p.choices if p.type == "choice" else (False, True)
            if not c["in"] or any(v not in allowed or isinstance(v, bool) != (p.type == "toggle") for v in c["in"]):
                raise ManifestError(f"{where}: {p.id} is in some of {list(allowed)}, not {c['in']!r}")
            out.append((p.id, "in", frozenset(c["in"])))
        elif p.type == "float" and isinstance(c.get("above"), (int, float)) and not isinstance(c["above"], bool) \
                and "in" not in c:
            out.append((p.id, "above", float(c["above"])))
        else:
            raise ManifestError(f"{where}: a choice or toggle takes \"in\" (a list of its values), a float "
                                f"\"above\" (a number), not {c!r}")
    return tuple(out)


def _whole(n):
    return isinstance(n, int) and not isinstance(n, bool)


def _include(name, folder):
    for d in (folder, *SHADERS_DIRS):
        if (d / name).is_file():
            return (d / name).read_text(encoding="utf-8")
    raise ManifestError(f"{folder.name}: include {name!r} not found")


def load_manifest(folder):
    """The module in `folder` (its manifest.json and GLSL), checked."""
    folder = Path(folder)
    where = str(folder / "manifest.json")
    try:
        raw = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ManifestError(f"{where}: {e}") from e
    if not _ID.match(str(raw.get("id", ""))):
        raise ManifestError(f"{where}: bad module id {raw.get('id')!r}")
    if not _VERSION.match(str(raw.get("version", ""))):
        raise ManifestError(f"{where}: version must be MAJOR.MINOR.PATCH, not {raw.get('version')!r}")
    outputs = _ports(raw.get("outputs", []), where)
    params = tuple(_parameter(p, where) for p in raw.get("parameters", []))
    _check_pairs(outputs, params, where)
    _check_quantize(params, where)
    _check_fades(params, where)
    _check_absorbs(params, where)
    _check_weighs(params, where)
    _check_bends(params, where)
    _check_shown_by(params, where)
    inputs = _ports(raw.get("inputs", []), where)
    _check_growing(inputs, outputs, params, where)
    _check_unread(inputs, outputs, params, where)
    mix = _check_mix(raw, inputs, outputs, params, where)
    if mix:
        params += (MIX,)
    if any(p.id == HISTORY_PRECISION.id for p in params):
        raise ManifestError(f"{where}: the {HISTORY_PRECISION.id} parameter is the host's")
    histories = _history(raw, inputs, outputs, params, where)
    if histories:
        params += (HISTORY_PRECISION,)
    renamed = _renamed(raw, params, where)
    ids = [p.get("id") for p in raw.get("inputs", []) + raw.get("parameters", [])]
    if len(set(ids)) != len(ids):
        raise ManifestError(f"{where}: input and parameter ids must be unique")
    passes = raw.get("passes", [])
    if not isinstance(passes, list) or not all(isinstance(p, dict) for p in passes):
        raise ManifestError(f"{where}: passes is a list of {{fragment, include, target, ...}}")
    if not outputs:
        if passes:
            raise ManifestError(f"{where}: a module with no outputs has no pass")
    elif not passes:
        raise ManifestError(f"{where}: a module with outputs has a pass")
    if passes and "target" in passes[-1]:
        raise ManifestError(f"{where}: the last pass is the module's own: it draws its outputs, not a target")
    src, own = _pass_source(passes[-1], folder, where) if passes else ("", "")
    vertex = _vertex_source(passes[-1], folder, where) if passes else ""
    if any("vertex" in p for p in passes[:-1]):
        raise ManifestError(f"{where}: only the last pass has a vertex stage of its own")
    prepasses = _prepasses(passes[:-1], own, folder, outputs, params, where) if passes else ()
    if prepasses and any(p.grows for p in outputs):
        raise ManifestError(f"{where}: a per-port pass (a growing output row) runs alone: no passes before it")
    services = tuple(raw.get("services", []))
    unknown = [s for s in services if s not in SERVICES]
    if unknown:
        raise ManifestError(f"{where}: unknown host service {unknown[0]!r}")
    return Manifest(raw["id"], raw["version"], raw.get("name", raw["id"]), inputs,
                    outputs, params, src, services, mix, renamed, history=histories, prepasses=prepasses, vertex=vertex, tip=str(raw.get("tip", "")),
                    rests=_rests(raw, mix, params, where),
                    neutral=_neutral(raw, mix, params, histories, prepasses, where),
                    cuts=_cuts(raw, inputs, outputs, params, histories, prepasses, where), search=_search(raw, where))


class Registry:
    """The modules the host can run: every folder with a manifest.json under the given folders
    (the host's own modules by default), by ID and version, and the shaders in `shader_dirs`
    (shader_sources.py) by `find` (shader_sources.find, given by the host: it builds on this
    module: find(dirs, passed) puts each file it can't read in `passed`, a list, as {"file",
    "why"}). A shader's newest is the one found first (its file now), not the highest version,
    which is only a hash of its text.

    What the last scan passed over, for the Shader manager's Broken list (#475):
      passed_over  [{"file", "why"}]: files that aren't a module, or can't take the id they have
      shadowed     [{"id", "file", "by"}]: files whose module id a file found before has (`by`,
                   the one offered: GLOSSARY.md, Shadowed)"""

    def __init__(self, folders=(MODULES_DIR,), shader_dirs=(), find=None):
        self._modules = {}
        self._current = {}          # a shader module's id -> the version a new instance gets
        self._folder = {}           # a shader module's id -> its submenus, from its file now (Manifest.folder)
        self._file = {}             # a shader module's id -> its file now (Manifest.file)
        self.revision = 0           # counts the changes to what it has: rescans and adds
        self.passed_over, self.shadowed = [], []    # the last scan's (above)
        for root in folders:
            for path in sorted(Path(root).glob("*/manifest.json")):
                m = load_manifest(path.parent)
                self._modules.setdefault(m.id, {})[m.version] = m
        self.shader_dirs, self._find = tuple(shader_dirs), find
        self.rescan()

    def rescan(self, fresh=False):
        """Find the shaders in shader_dirs again (one was added or changed): new ones join, and
        what a new instance of each gets is its file as it is now. Those a patch carries stay.
        fresh: what is found replaces what was had of the same id and version, as after the
        Shaders folder moved (shader_import.relocate), when the files it read are elsewhere."""
        self._current, self._folder, self._file = {}, {}, {}
        self.revision += 1
        passed, shadowed = [], []
        for m in (self._find(self.shader_dirs, passed) if self._find else ()):
            try:
                self.add(m, replace=fresh)
                self._folder.setdefault(m.id, m.folder)
                if m.file:
                    first = self._file.setdefault(m.id, m.file)
                    if first != m.file:         # the first found of its id is the one offered
                        shadowed.append({"id": m.id, "file": m.file, "by": first})
            except ManifestError as e:          # a shader or plugin can't take a module's id: passed over
                log.warning("passed over a shader or plugin: %s", e)
                if m.file:
                    passed.append({"file": m.file, "why": str(e)})
        self.passed_over, self.shadowed = passed, shadowed

    def add(self, m, replace=False):
        """Add a module (a shader's, shader_sources.py, or an FFGL plugin's, ffgl_sources.py); the
        first of an id becomes its current. replace: it takes the place of one of its id and
        version already had (rescan's fresh)."""
        if not m.hosted or any(not v.hosted for v in self._modules.get(m.id, {}).values()):
            raise ManifestError(f"a shader or plugin can't take the id of the module {m.id!r}")
        versions = self._modules.setdefault(m.id, {})
        if replace and m.id not in self._current:       # the first found of its id, as rescan goes
            versions[m.version] = m
        versions.setdefault(m.version, m)
        self.revision += 1
        if m.hosted:
            self._current.setdefault(m.id, m.version)
        return self._modules[m.id][m.version]

    def forget(self, module_id):
        """Drop every version of a shader's or plugin's module (its file was deleted: the Shader
        manager's Delete, #477), so the add menu no longer offers it. The host's own modules stay."""
        versions = self._modules.get(module_id, {})
        if not versions or not all(m.hosted for m in versions.values()):
            return
        del self._modules[module_id]
        for kept in (self._current, self._folder, self._file):
            kept.pop(module_id, None)
        self.revision += 1

    def folder(self, module_id):
        """The submenus a shader's or plugin's module is offered in: its file's now (one a patch
        carries, not on disk: none)."""
        return self._folder.get(module_id, ())

    def file(self, module_id):
        """The file a shader's or plugin's module is read from now, or None (one a patch carries,
        not on disk, or a module of the host's own)."""
        return self._file.get(module_id)

    def ids(self):
        """The ids of the modules it has, sorted (replaced ones, RENAMED, aren't modules)."""
        return sorted(self._modules)

    def get(self, module_id, version=None):
        """The module, at `version` if given (a patch's pin), else the newest. A replaced
        module's id (RENAMED), at any version, gives the module that replaced it. A shader's pin to
        an earlier MINOR of the same text gives it at the later one (_same_text)."""
        if module_id in RENAMED:
            module_id, version = RENAMED[module_id][0], RENAMED[module_id][1] or version
        versions = self._modules.get(module_id)
        if not versions:
            raise ManifestError(f"unknown module {module_id!r}")
        if version is None:
            return versions[self._current.get(module_id) or max(versions, key=version_key)]
        if version not in versions and _VERSION.match(str(version)):
            newer = _same_text(versions, version)
            if newer is not None:
                return versions[newer]
        if version not in versions and module_id in self._current:
            raise ManifestError(f"this patch needs the shader {module_id} as it was at {version}, and doesn't "
                                f"carry its text")
        if version not in versions:
            have = ", ".join(sorted(versions, key=version_key))
            if _VERSION.match(str(version)) and version_key(version) > version_key(max(versions, key=version_key)):
                raise NewerModule(f"this patch needs {module_id} {version}, newer than this MagicLumenSynth's "
                                  f"({have}). Update MagicLumenSynth to open it")
            raise ManifestError(f"module {module_id!r} has no version {version} (this host has {have})")
        return versions[version]
