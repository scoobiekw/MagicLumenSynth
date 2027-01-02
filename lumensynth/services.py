"""Host services: CPU work a module's manifest asks for ("services": ["light"]), since modules
have no Python of their own. The graph runner makes one of each per instance, giving it the
graph, and before the instance's pass calls `uniforms(params, unit)` and sets what it returns;
after the pass it calls `after(instance, params, on_air)` (on_air is False in the warm-up);
after the warm-up, `reset()`.
`unit` is the first texture unit after the instance's samplers (inputs and field-driven
parameters), for a service that binds a texture. params are the instance's current values,
gliding ones included, with parameters that follow the host (the Stage white) filled in.

light   The instance's Light: its spectral table (spectral.py), from the `light`, `wavelength`,
        `wavelength_2`, `bandwidth` and `temperature` parameters, rebuilt only when one the
        Light uses changes (so at most once a frame, also while one glides). Sets:
          sampler2D light_table  the table, (TABLE_SIZE x 2) RGBA32F, linear, clamp-to-edge;
                                 row 0 Re E, row 1 Im E, as (r, g, b, luminance). Read texel
                                 centres: x = (u (TABLE_SIZE - 1) + 0.5) / TABLE_SIZE, y = 0.25
                                 or 0.75, u = delta / light_extent
          vec3 light_color       the Light's own white: linear Rec.709, luminance 1
          float light_lambda     the carrier wavelength in nm: what one fringe of path is
          float light_extent     the path difference (nm) the table spans
          int light_repeats      1: the table repeats every light_extent; 0: past it, E = 0

video   An Output's send (sends.py): after the pass, the instance's main output (a Picture:
        linear, premultiplied; but when its input is wired straight from a Mapping or a Combine,
        that module's own full-size output, highlights rolled off once if either asks, and the
        frame its size, #427) encoded as the receiver gets it, sRGB RGBA8 with straight alpha
        (until Video in and out measurement, #37, confirms Resolume's convention), is sent under
        the instance's `sender` parameter over the host's video system: Spout on Windows,
        Syphon on macOS (Sends.system, from the platform the host runs on; a patch never says
        which). Every Output's frame is faded towards opaque black by the host's Blackout
        (Graph.blackout, blackout.py) as it is encoded; its previews are not. Sets nothing.

mapping A Mapping's output (mapping.py; #64): before the pass, draws the instance's surfaces, in
        order, into a linear, premultiplied texture at its own size (`width` x `height`, which
        follow the canvas until set; `blackout` draws none): each samples its input picture<n>
        (linear filtering) over its input region and lands on its corner pin through a
        homography (regions.py), so no cell creases, composited premultiplied-over. After the
        pass, that texture is encoded as Video Out's frames are (with `highlights`) at its own
        size and sent under `sender` (empty: nothing), and shown in its projector window when
        its mapping's `screen` asks for one (projectors.py). With `test_card` on, the test card
        (testcard.py) is drawn on the surfaces in place of their pictures, under the masks (#71). While a
        camera-mapping scan runs on it (Graph.scan_patterns, the Host's start_scan, #342), its
        pattern (scan.py) is drawn instead of everything, masks, black level and edit overlay
        included, so the projector shows exactly the pattern. With `edit` on, every surface's outline
        and corner handles are drawn over the top (blackout or not), the one the editor pane has
        selected (Graph.map_selected, the Host's map_select) in another colour, last (#68), and
        a crosshair on each point it has selected (Graph.map_marks), or its keystone corner, and a
        pointer at the pane's mouse while it is over the Output view (Graph.map_pointer, the Host's
        map_pointer, #962). Sets:
          sampler2D mapping_output  the output, width x height, linear filtering
          vec2 mapping_size         width, height in px
combine A Combine's output (combine.py; #197): before the pass, draws each wired Mapping's
        full-resolution output (mapping's mapping_output, as that Mapping drew it this frame:
        the wire orders it first) into its tile of a linear, premultiplied texture at the
        Combine's own size (`width` x `height`), with that Mapping's highlights; another wire's
        picture is fitted into its tile; a tile with nothing wired, or `blackout`, is black.
        `identify` draws each tile's number and what feeds it over the top. After the pass,
        that texture is encoded and sent under `sender` (empty: nothing) and shown in its
        projector window when its `combine` field's `screen` asks for one (projectors.py). Sets:
          sampler2D combine_output  the output, width x height, linear filtering
          vec2 combine_size         width, height in px
ndi_out NDI Out's send: as video, but as the NDI source named by its `sender` (sends.py,
        NdiSender), on any platform. Sets nothing.
omt_out OMT Out's send: as ndi_out, over Open Media Transport (sends.py, OmtSender; #610).
        Sets nothing.

router  A Bus router's buses (bus_router.py, routers.py): binds the wires into the inputs its `program` and
        `preview` select, from unit on. Sets, for each bus <b> in program, preview:
          sampler2D bus_<b>      the selected input's wire (1x1 black when it is empty)
          int bus_<b>_plug       1 when the selected input is wired
          int bus_<b>_kind       the wire's KIND_*

matrix  A Matrix router's crosspoints (matrix.py, routers.py): for each output port's run of its per-port
        pass (graph.py), binds the wire into the input that port's output<n> selects, at unit.
        Sets, per port:
          sampler2D source       the selected input's wire (1x1 black when there is none)
          int source_plug        1 when an input is selected and wired
          int source_kind        the wire's KIND_*

compositor
        A Compositor's layers (compositor.py): binds its wired layers in z order, bottom first,
        from unit on. Sets:
          sampler2D layer_1 .. layer_16   the k-th wired layer up (layer_1 the bottom)
          int layer_count                 how many are wired (bound)
          int layer_kind[16]              each one's wire's KIND_*
          float layer_opacity[16]         its opacity<n>
          int layer_mode[16]              its mode<n>, an index into the manifest's choices

shader  An ISF or Shadertoy shader's module (shader_host.py, shader_sources.py): before the pass,
        runs the shader's own passes and binds what they made. Sets:
          sampler2D shader_result  the last pass's buffer (sRGB values, straight alpha)
          int shader_opaque        1 for Shadertoy (its alpha is never shown)

ffgl    An FFGL plugin's module (ffgl_host.py, ffgl_sources.py): before the pass, runs the plugin
        in its own GL context and binds what it drew. Sets shader_result (8-bit sRGB, straight
        alpha) and shader_opaque (0), as shader does.

milkdrop  A MilkDrop preset's module (milkdrop_host.py, milkdrop_sources.py): before the pass,
        draws the preset's frame (per-frame and per-pixel equations, warp, waves, shapes,
        composite) and binds it. Sets shader_result (8-bit sRGB) and shader_opaque (1).

viewer  A Viewer (viewers.py): a module with no pass. Sets nothing.

texture_in, ndi, omt, camera
        A source module's receive (receives.py): before the pass, the latest frame from the
        source its `source` (Camera In: `device`) parameter names, over the host's video system
        (Texture In: Spout on Windows, Syphon on macOS), NDI, OMT or a camera, with NDI In's and
        OMT In's `bandwidth` and Camera In's `size` and `fps`. Idle, it keeps its receiver open, so
        cutting to it is instant. NDI In also moves a source that takes PTZ (ndi_ptz.py; #338),
        running or idle. Sets (shaders/LumenSource.glsl reads them):
          sampler2D source_frame   the frame: sRGB 8-bit, straight alpha (1x1 black before one)
          vec2 source_size         its width, height in px
          int source_live          1 once a frame has come
          int source_top_first     1 when its first row is the picture's top

dmx_in  A DMX In's universes (#122; dmx.py): the host's DMX source (Graph.dmx, the app's
        dmx.DmxIn) as one R8 texture, 512 wide and a row per watched universe of either protocol,
        written only on frames where a channel changed (DmxInService.uploads counts them).
        Sets:
          sampler2D dmx_rows     the texture (1x1 black with nothing watched); texelFetch
                                 (channel - 1, row)
          int dmx_row[32]        the row of the instance's `protocol` and `universe`, and of each
                                 universe after it (a pixel map may run on into them); -1: not
                                 watched

media   A Media's file (media_host.py, media.py; #218): before the pass, the frame at its play
        head, bound as a source module's is (source_frame, source_size, source_live,
        source_top_first), and its Measurements; it plays on while idle.

tracker A Tracker's measuring (tracking.py; docs/modulation-sources.md, section 1). After the
        pass, its Picture input is drawn small (at most tracking.WORK_WIDTH px wide: every n-th
        pixel, over black, sRGB-encoded) into an RGBA8 texture and read into a pixel buffer
        without waiting; the next frame maps it and hands it to the instance's Tracker, whose
        thread measures it (so its Measurements are a frame behind, and run_frame never stalls
        on the GPU or the analysis) with the instance's key (brightness, colour or motion),
        threshold, auto, invert, hue, tolerance, most, dish and lost, and the small frame
        before it (for the motion key and optical flow). The Tracker publishes them to the
        host's Measurements as "<instance name>/x", "y" (bipolar), "area", "luminance",
        "spread", "blobs" (unipolar), "flow_x", "flow_y" and "swirl" (bipolar), offered under the instance's name (and offered again
        under a new one when it is renamed), and published only once it has measured a frame.
        It measures whatever its Picture shows, a source that has had no frame yet included
        (1x1 black), so one that never sends (an NDI In with no sender) doesn't stop it
        measuring the rest of its picture (#190). When a source its Picture comes from opens or
        reopens (Graph.openings), it restarts its Measurements (Measurements.restart), so a Trigger
        from them (measure_triggers.py) disarms and waits for them to settle: a camera starting
        in a bright room, or dark while its exposure settles, fires nothing (#186). A clean_plate
        pressed before a camera's first frame keeps the black it shows (press it again once the
        room is there); one that waited for every source would never keep a picture with a
        silent source in it. A Tracker is
        watched (on_air.py): its chain runs even when nothing on air shows it.
        Its clean_plate Trigger keeps the frame as the background: the GPU copies the input
        (sRGB-encoded) into a plate texture at once, and the small frame read back that frame
        becomes the analysis's plate (tracking.plate) when it is mapped; clear_plate forgets
        both. The plate lives as long as the service and isn't kept in the patch. pick(x, y)
        is the hue (tracking.hue_at) of the last small frame at a point (-1..+1, +y down), for
        the host's /lumensynth/<tracker>/pick. Sets:
          vec2 track_centre        the centroid last measured, -1..+1, +y down
          float track_area, track_luminance, track_spread
          float track_threshold    the brightness threshold in use: Otsu's, last measured,
                                   with auto, else the threshold parameter
          sampler2D track_plate    the clean plate (1x1 black without one)
          int track_plated         1 with a clean plate
          sampler2D track_previous the frame before, sRGB-encoded, copied after each pass while
                                   the key is motion (1x1 black otherwise)
          int track_has_previous   1 when track_previous holds the frame before

feedback
        A Feedback's timing (scoobiekw/MagicLumenSynth#258): what its loop needs to know of the frames before, which a
        shader can't keep. Run again in the same frame (graph.read), it sets what it set the
        first time. Sets:
          float feedback_dt        seconds since its last frame (0 on its first, and at most
                                   FeedbackService.MOST_DT, so a frame after a long idle or a
                                   stall doesn't fade or move the trails at once)
          int feedback_reset       1 on the frame its `reset` Trigger fired
          int feedback_frozen      1 while frozen: its `freeze` Trigger turns that on and off
          int feedback_capture     1 when the input enters the loop this frame: every frame,
                                   or with `on_beat` only on its first frame and the first
                                   after each beat (or bar, `beat_unit`) of the master clock
          float feedback_gain      Auto gain's gain per second on the loop (#294; 1 unless
                                   `auto_gain` is on in Trails): steer's, from the loop's mean
                                   luminance as the GPU reduced it (mips) and read back without
                                   waiting after a frame, so a frame late
          float feedback_beats     beats of the master clock since its last frame: what Invert
                                   counts a Trails' repeat by (scoobiekw/MagicLumenSynth#873). 0 on
                                   its first frame, while frozen and while the clock stands still
                                   or goes back; at most 1, and cut by as much as feedback_dt was
          int feedback_beat        1 on a frame that takes the master clock on into another
                                   whole beat (never its first or a frozen one): when Trails
                                   turn negative, which a frame's fraction of a repeat can't, so
                                   they turn on the same beats at any frame rate

frame_step
        The seconds a module's frame steps on (scoobiekw/MagicLumenSynth#259: an Edges' Steady
        smooths its lines over time with it, so they ease in as fast at any frame rate). Run again
        in the same frame (graph.read), it sets what it set the first time. Sets:
          float frame_dt           seconds since its last frame (0 on its first, and at most
                                   FrameStepService.MOST_DT, as feedback_dt)

delay
        A Delay's timing (scoobiekw/MagicLumenSynth#257): how many frames a unit of its delay is,
        and its Freeze, during which it holds its history (Service.holds_history: the host writes
        nothing into it). Run again in the same frame (graph.read), it sets what it set the first
        time. Sets:
          float delay_frames_per_unit  frames in a unit of `unit`: 1 for frames, the frame rate
                                   for seconds, the frame rate x 60 / BPM for beats (the master
                                   clock's tempo now, so a change of tempo changes the time).
                                   The frame rate is the median of its last DelayService.STEPS
                                   frames' steps (FPS until it has run a frame), so one long
                                   frame doesn't move what it shows
          int delay_frozen         1 while frozen: its `freeze` Trigger turns that on and off

strobe  A Strobe's light (scoobiekw/MagicLumenSynth#754): whether it is lit, from its `on`, `speed`
        and `pulse_width` and the master clock's beat, in double precision (the `beat` uniform is a
        32-bit float: after some hours too coarse for eight flashes a beat). Sets:
          int strobe_lit           1 lit (or off), 0 dark

kaleidoscope
        A Kaleidoscope's per-frame constants (kaleidoscope.py; scoobiekw/MagicLumenSynth#586): what
        is the same for every pixel (the centre in px, the cos and sin of both turns over their
        zooms, the wedges, the cell, the seam) worked out once a frame, and its input read
        through a linear sampler with its edge mode's wrap, bound to the input's unit for the
        pass and unbound after it. Sets kaleido_centre, kaleido_pattern, kaleido_look,
        kaleido_source_stretch, kaleido_source_centre, kaleido_shape, kaleido_wedges, kaleido_blend, kaleido_cell,
        kaleido_seam, kaleido_reflect, kaleido_spike, kaleido_ratio, kaleido_polar and
        kaleido_polar_scale (kaleidoscope.frag says what each is).

audio_in
        An Audio In's device (audio_host.py; scoobiekw/MagicLumenSynth#384): captures it (run or
        idle), offers its Measurements under the instance's name, and uploads its Spectrum and
        Wave rows for the pass. Sets audio_spectrum, audio_wave (R32F rows) and audio_bands.

countdown
        A Countdown's text (countdown.py; scoobiekw/MagicLumenSynth#571): counts down to its
        target, drawing what it shows (Pillow, in an installed font: fonts.py) into an R8 texture
        only when that changes, and publishes "<name>/remaining", "pulse" and "ended" as
        Measurements, run or idle. Plays its Test entrance while it isn't on air. Sets text_frame,
        the text's layout and pulse and the message's entrance (its docstring).

text_plus
        TextPlus's block of marked-up text (text_plus.py): drawn (Pillow, in an installed font:
        fonts.py) into an RGBA texture only when what it shows changes. Sets text_frame and the
        block's layout (its docstring).

ptz     A PTZ's camera (ptz.py, visca.py; #274): moves a PTZ camera over VISCA over IP from its
        parameters and takes its readback into them, on the client's thread. A module with no
        pass: graph.py calls its idle() every frame. Sets nothing.
"""
import itertools
import logging
import math

import moderngl
import numpy as np

from . import combine as combine_module
from . import compositor
from . import kaleidoscope
from . import mapping as mapping_module
from . import mesh as meshes
from . import ndi_ptz
from . import regions
from . import routers
from . import scan as scan_module
from . import screens
from . import spectral
from . import testcard
from . import tracking
from .audio_host import AudioInService
from .countdown import CountdownService
from .ffgl_host import FfglService
from .key_host import KeyService
from .measurements import BIPOLAR
from .measurements import UNIPOLAR
from .media_host import MediaService
from .milkdrop_host import MilkService
from .prelude import PRELUDE
from .ptz import PtzService
from .readback import VERTEX
from .readback import Readback
from .shader_host import ShaderService
from .text_plus import TextPlusService

log = logging.getLogger(__name__)

LIGHT_PARAMETERS = {"laser": ("wavelength",), "two_lines": ("wavelength", "wavelength_2"),
                    "band": ("wavelength", "bandwidth"), "white": ("temperature",)}


KEEP_OPEN = "keep_open"     # a source module's toggle: its receiver stays open while it is idle
OPENINGS = itertools.count(1)   # numbers each time a source opens, in order (SourceService.opened)


class Service:
    watched = False         # True: the instance runs every frame, on air or not (on_air.py)
    still = False           # True: what it gives the pass follows from the instance's parameters, the
                            # canvas's size, the wires into it and its hold_key alone; it keeps
                            # nothing else from frame to frame and reads no clock (but one its hold_key
                            # tells the outcome of: a Strobe's), so its instance may
                            # keep last frame's picture while none of those changed (graph.may_hold)
    _inst = None            # its instance, once asked for (_owner)

    def _owner(self):
        """The instance it is a service of: the same one for as long as its graph runs."""
        if self._inst is None:
            self._inst = next(i for i in self.graph.instances.values() if self in i.services)
        return self._inst

    def hold_key(self, inst):
        """For a still service: what it gives inst's pass that the instance's parameters and wires
        don't say, compared frame to frame (Graph._hold_key): a change draws the pass again.
        Called once a frame the instance runs, before its pass or instead of it (a receiver
        receives here: SourceService, media_host.MediaService)."""
        return None

    def uniforms(self, params, unit):
        return {}

    def port_uniforms(self, inst, params, unit, index):
        """For a per-port pass (graph.py), before its run for output port number `index`."""
        return {}

    def after(self, inst, params, on_air):
        pass

    def holds_history(self, params):
        """True on a frame the module's histories keep what they hold: the host writes nothing
        into them, so they neither move on nor fill (a Delay's Freeze)."""
        return False

    def reset(self):
        """Forget what the warm-up ran (graph.warm_up), as the wires are cleared: a service that
        keeps frames (a shader's buffers) starts the first live frame afresh."""

    def take_over(self, old):
        """Carry on from `old`, this instance's service in the graph a live edit replaces
        (graph.take_over), which is released after."""

    def idle(self, inst):
        """Called instead of the pass on a frame the instance is idle (on_air.py). A live input's
        service (a later build) keeps receiving here, so cutting to it is instant; only its
        upload to the GPU waits until it runs again."""

    def full_frame(self, inst):
        """(texture, roll_off): the instance's picture at its own size, linear and premultiplied,
        that its main output's wire fits into the canvas (a Mapping's or a Combine's), and whether
        its highlights roll off; an Output wired straight from that output encodes this instead
        of the wire (SendService). None: it has none, and the wire is its picture."""
        return None

    def release(self):
        pass


def full_frame_into(graph, inst, port):
    """(source instance, texture, roll_off): the full-size frame (Service.full_frame) of what is
    wired into inst's input `port`, as the wire shows it this frame (graph.through: behind a
    bypass or a Router's cut too), when that is a main output that has one; else None (nothing
    wired, a feedback wire, or a module between them: also one that only passes its input on
    while its values stand so, _by_a_switch)."""
    wired = inst.wires.get(port)
    if wired is None or (inst.id, port) in graph.feedback:
        return None
    source = graph.through(wired)
    if source is None or not _by_a_switch(graph, wired, source):
        return None
    src = graph.instances[source[0]]
    if source[1] != src.manifest.outputs[0].id:
        return None
    frame = _full_frame(src)
    return None if frame is None else (src, *frame)


def _by_a_switch(graph, wired, source):
    """Whether the output `wired` shows `source` (graph.through) by switches alone: Bypass, Mix 0,
    a Router's cut. Not where an instance between them passes its input on only while its values
    stand so (Graph.by_values: a Color with every value neutral, a Mixer landed on one side): its
    picture is the canvas-sized wire, and a full-size frame sent through it would change the
    Output's size each time a value left neutral or a crossfade left its end."""
    seen = set()
    while wired is not None and wired != source and wired not in seen:
        seen.add(wired)
        between = graph.instances[wired[0]]
        if graph.by_values(between):
            return False
        port = between.manifest.main_input if graph.passes_through(between) else graph.selected(between).get(wired[1])
        wired = between.wires.get(port)
    return wired == source


def _full_frame(inst):
    """The first of inst's services' full_frame (a service from elsewhere, not a Service, has
    none), or None; none while its pass fails or it holds its input back, since its main output
    is then its main input passed through (graph.py)."""
    if inst.error is not None or inst.refused is not None:
        return None
    for service in inst.services:
        get = getattr(service, "full_frame", None)
        frame = get(inst) if get is not None else None
        if frame is not None:
            return frame
    return None


def _can_be_larger(inst):
    """Whether inst is of a module that can have a full-size frame (a Mapping, a Combine)."""
    return any(getattr(type(s), "full_frame", Service.full_frame) is not Service.full_frame for s in inst.services)


class LargerFrame:
    """Why an Output's frame, of the canvas's `size`, isn't a larger one from upstream of it: `note`, or None
    (nothing upstream has one of another size). It is of the nearest instance with a full-size frame
    (Service.full_frame), by the wires as they show this frame (graph.through: past bypasses and Routers' cuts;
    no feedback wire).

    Worked out once, then kept for as long as it holds(): every wire it followed still shows the output it
    showed, and every Mapping and Combine it came to still has the frame and the name it had. So a switch, a
    Router's choice, a crossfade that lands or leaves its end, and a Mapping's size each have it worked out
    again, and a frame on which none of them changed costs a look at what the frame has already worked out."""

    def __init__(self, graph, inst, size):
        self.graph, self.size = graph, tuple(size)
        self.followed = []      # (instance, its input, the output wired into it, the output that showed)
        self.sized = []         # (instance, its name, the size of its full-size frame or None), of those that can have one
        found = self._look(inst) if any(_can_be_larger(i) for i in graph.instances.values()) else None
        self.note = None
        if found is not None and found[2] != self.size:
            src, name, (w, h) = found
            self.note = (f"the canvas size, not {name}'s {w} × {h}: wire this Output straight from "
                         f"{name} to send its full size")

    @staticmethod
    def _size(inst):
        frame = _full_frame(inst)
        return None if frame is None else tuple(frame[0].size)

    def _look(self, inst):
        graph, seen, todo = self.graph, {inst.id}, [inst]
        while todo:
            nxt = []
            for i in todo:
                for port, wired in i.wires.items():
                    if (i.id, port) in graph.feedback:
                        continue
                    source = graph.through(wired)
                    self.followed.append((i, port, wired, source))
                    src_id = source[0] if source else None
                    if src_id is None or src_id in seen or src_id not in graph.instances:
                        continue
                    seen.add(src_id)
                    src = graph.instances[src_id]
                    if _can_be_larger(src):
                        self.sized.append((src, src.name, self._size(src)))
                        if self.sized[-1][2] is not None:
                            return self.sized[-1]
                    nxt.append(src)
            todo = nxt
        return None

    def holds(self, size):
        """Whether `note` is still right, for a frame of `size`."""
        through = self.graph.through
        return (tuple(size) == self.size
                and all(i.wires.get(port) == wired and through(wired) == source for i, port, wired, source in self.followed)
                and all(src.name == name and self._size(src) == was for src, name, was in self.sized))


class LightService(Service):
    still = True

    def __init__(self, graph):
        self.ctx = graph.ctx
        self.texture = None
        self.builds = 0             # how many times the table has been built (tests, benches)
        self._key = None
        self._uniforms = {}

    def uniforms(self, params, unit):
        light = params["light"]
        key = (light, *(float(params[p]) for p in LIGHT_PARAMETERS[light]))
        if key != self._key:
            t = spectral.table(light, **dict(zip(LIGHT_PARAMETERS[light], key[1:])))
            if self.texture is None:
                self.texture = self.ctx.texture((spectral.TABLE_SIZE, 2), 4, dtype="f4")
                self.texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
                self.texture.repeat_x = self.texture.repeat_y = False        # clamp to edge
            self.texture.write(t.texels.tobytes())
            self._uniforms = {"light_color": t.color, "light_lambda": t.carrier_nm,
                              "light_extent": t.extent_nm, "light_repeats": int(t.repeats)}
            self._key = key
            self.builds += 1
        self.texture.use(unit)
        return {**self._uniforms, "light_table": unit}

    def release(self):
        if self.texture is not None:
            self.texture.release()
            self.texture = None


ENCODE = """#version 330 core
uniform sampler2D picture;
uniform int highlights;     // 1: roll off above the knee, as Video Out's shader (a Mapping's send)
uniform float level;        // the host's Blackout (blackout.py): 1 the picture, 0 opaque black
out vec4 sent;
const float KNEE = 0.5;
void main() {
    vec4 v = texelFetch(picture, ivec2(gl_FragCoord.xy), 0);
    float a = clamp(v.a, 0.0, 1.0);
    vec3 c = a > 0.0 ? max(v.rgb / a, 0.0) : vec3(0.0);
    if (highlights == 1) {
        vec3 e = max(c - KNEE, 0.0);
        c = mix(c, KNEE + (1.0 - KNEE) * e / (e + 1.0 - KNEE), step(KNEE, c));
    }
    c = min(c, 1.0);
    c = mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
    // the Blackout fades the encoded picture (as a video fader does) towards opaque black:
    // premultiplied, picture * level + black * (1 - level), then straight again
    float out_a = a * level + (1.0 - level);
    sent = vec4(out_a > 0.0 ? c * a * level / out_a : vec3(0.0), out_a);
}
"""


class SendService(Service):
    """Encodes an Output's picture into an RGBA8 texture (the frame it sends) and sends it over
    `system`: None, the host's video system (Spout or Syphon). Its picture is its pass's output,
    at the canvas size, except when its input is wired straight from a module with a full-size
    frame of its own (a Mapping's or a Combine's: full_frame_into): then that frame, at its own
    size (#427). frame: {"size": [w, h], "from": that module's id or None, "note": why the frame
    is only the canvas size when a module upstream has one of another size, or None}, as of the last
    frame (Host.status's outputs).
    With nothing coming into its picture (nothing wired in, or a wire that shows nothing: from a
    bypassed source, a Router cut to no input; graph.through), a Video Out sends its clear frame
    once and then nothing, its sender kept open (Spout and Syphon receivers keep the last frame),
    until a picture comes in (#510). An NDI Out or OMT Out goes on sending it: its stream sends
    nothing while nobody receives it, and a receiver that connects later must be sent a frame
    (PackedSender)."""
    system = None
    canvas_sized = True         # the frame it encodes is of the canvas's size (Graph.canvas_bytes)

    def __init__(self, graph):
        self.graph = graph
        ctx = graph.ctx
        self.texture = self.fbo = None
        self.frame = None
        self._cleared = None        # what its clear frame went out for (_clear_frame), while nothing comes in
        self._larger = None         # the LargerFrame its note comes from, once asked for
        self.resize(graph.size)
        # the graph's kept programs' (programs.py): _draw_encoded sets every uniform before each draw
        self.program = graph.program(vertex_shader=VERTEX, fragment_shader=ENCODE)
        self.vao = ctx.vertex_array(self.program, [])

    def resize(self, size):
        """Send frames of `size` (width, height) px from now on: the canvas's, or an Output's own
        (a Mapping's). The texture is made again only when the size changes."""
        size = (int(size[0]), int(size[1]))
        if self.texture is not None and self.texture.size == size:
            return
        pool = self.graph.pool          # (gl_pool.py: the graph an edit replaced gave its back)
        if self.texture is not None:
            pool.release_framebuffer(self.fbo)
            pool.give_back(self.texture)
        self.texture = pool.texture(size, "f1")
        self.fbo = pool.framebuffer([self.texture])

    def _encode(self, inst, params):
        """Encode the Output's picture into self.texture, resized to it, and say what it is in
        self.frame. A full-size frame has had neither its source's highlights nor the Output's
        own applied: they roll off once, if either rolls off (the wire would have had both)."""
        direct = full_frame_into(self.graph, inst, inst.manifest.inputs[0].id)
        if direct is not None:
            src, picture, roll_off = direct
            highlights = roll_off or params.get("highlights") == "roll_off"
            note = None
        else:
            src, picture, highlights = None, inst.outputs[inst.manifest.outputs[0].id].texture, False
            note = self._canvas_note(inst, picture.size)
        self.resize(picture.size)
        self._draw_encoded(picture, highlights)
        self.frame = {"size": list(self.texture.size), "from": src.id if src else None, "note": note}

    def _draw_encoded(self, picture, highlights):
        """Encode `picture` into self.texture (already its size), at the host's Blackout level
        (Graph.blackout)."""
        picture.use(0)
        self.program["picture"].value = 0
        self.program["highlights"].value = int(highlights)
        self.program["level"].value = float(self.graph.blackout)
        self.fbo.use()
        self.vao.render(moderngl.TRIANGLES, vertices=3)

    def _canvas_note(self, inst, size):
        """Why a canvas-sized frame isn't a larger one upstream's, or None."""
        if self._larger is None or not self._larger.holds(size):
            self._larger = LargerFrame(self.graph, inst, size)
        return self._larger.note

    def system_over(self, inst, params):
        """The system it sends over with these values, or None for none."""
        return self.graph.sends.system if self.system is None else self.system

    def after(self, inst, params, on_air):
        sends = self.graph.sends
        system = self.system_over(inst, params)
        name = params["sender"]
        empty = on_air and system not in ("ndi", "omt") and self._nothing_in(inst)
        if empty and self._cleared == self._clear_frame(sends, system, name):
            sends.open(system, name, inst.id, waiting="a picture")     # its receivers have the clear frame
            return
        self._encode(inst, params)
        if on_air:
            sends.send(system, name, self.texture, inst.id)
        else:
            sends.open(system, name, inst.id)
        sent = empty and sends.status.get(inst.id, {}).get("sending")
        self._cleared = self._clear_frame(sends, system, name) if sent else None

    def _clear_frame(self, sends, system, name):
        """What the clear frame is sent for: the sender, the size, and the Blackout level, which
        makes clear black (its receivers keep the frame: the sender, held here, is the one they
        have it from)."""
        return sends.senders.get((system, name)), tuple(self.graph.size), float(self.graph.blackout)

    def _nothing_in(self, inst):
        """Whether nothing comes into inst's picture this frame: no wire, or one that shows
        nothing (graph.through; a feedback wire shows last frame's)."""
        port = inst.manifest.inputs[0].id
        wired = inst.wires.get(port)
        return wired is None or ((inst.id, port) not in self.graph.feedback and self.graph.through(wired) is None)

    def sends(self, params):
        """Whether it sends with these values: an Output that doesn't isn't on air (on_air.py)."""
        return True

    def idle(self, inst):
        self._cleared = None        # its sender may close meanwhile: send the clear frame again

    def projector_screen(self, inst):
        """The screen this Output's projector window is on (projectors.py's stored form), or
        None for none: an Output that has one (a Mapping's mapping.screen; later a Combine's)
        says where it keeps it."""
        return None

    def show_projector(self, inst, on_air):
        """Hand the frame just encoded (self.texture, at the Output's own size) to its projector
        window, drawn after every send. Any Output can: it needs only projector_screen."""
        if on_air:
            self.graph.sends.projectors.show(inst.id, self.projector_screen(inst), self.texture)

    def release(self):
        self.vao.release()
        self.graph.pool.release_framebuffer(self.fbo)
        self.graph.pool.give_back(self.texture)
        self.graph.give_back(self.program)


class NdiSendService(SendService):
    """NDI Out: sends over NDI, whatever the platform."""
    system = "ndi"


class OmtSendService(SendService):
    """OMT Out: sends over Open Media Transport, whatever the platform."""
    system = "omt"


class FullScreenService(SendService):
    """A Full Screen output (screens.py): encodes its picture as Video Out does, shares it over
    Spout under a name of its own, with the frame before it (screens.Handover), and asks for its
    window on its display while On and on air."""

    def __init__(self, graph):
        super().__init__(graph)
        self._number = None         # the number of the frame in self.texture, once it has been shared

    def sends(self, params):
        return bool(params["on"])

    def idle(self, inst):
        super().idle(inst)
        self.graph.sends.status.pop(inst.id, None)      # it sends nothing now, whatever its last frame said

    def after(self, inst, params, on_air):
        sends = self.graph.sends
        handover, name = sends.screens.handover, screens.sender_name(inst.id)
        before, showing = screens.BEFORE.format(sender=name), params["on"] and on_air
        if showing and handover.spare and self._number is not None:
            self._share(inst, before, self._number)     # self.texture is still the last frame
        self._encode(inst, params)
        self._number = handover.number(inst.id) if showing else None
        if showing:
            self._share(inst, name, self._number)
            sends.screens.show(inst.id, params["display"], params["scaling"], name)
        elif params["on"]:                      # the warm-up: its senders stay, or open at their first send
            if handover.spare:
                sends.open("spout", before, inst.id)
            sends.open("spout", name, inst.id)
        else:                                   # a full preview of it draws it still
            sends.status.pop(inst.id, None)

    def _share(self, inst, name, number):
        """Send self.texture, frame `number`, as `name`, and tell its window so."""
        sends = self.graph.sends
        handover = sends.screens.handover
        handover.writing(inst.id, name)
        sends.send("spout", name, self.texture, inst.id)
        handover.wrote(inst.id, name, number if sends.status[inst.id]["sending"] else None)


SURFACE_VERTEX = """#version 330 core
uniform vec4 box;       // the surface's bounding box on the output: x0, y0, x1, y1, GL's 0..1 (y up)
uniform vec2 out_size;
uniform int meshed;     // 1: a mesh's triangles (mesh.triangles), from its vertices
in vec4 in_position;    // a mesh vertex: its clip position, homogeneous (the pin's perspective)
in vec2 in_grid;        // ... and the picture's grid position there
out vec2 mesh_grid;
void main() {
    mesh_grid = in_grid;
    if (meshed == 1) { gl_Position = in_position; return; }
    vec2 c = vec2(gl_VertexID & 1, gl_VertexID >> 1);
    vec2 at = mix(box.xy - 1.0 / out_size, box.zw + 1.0 / out_size, c);     // and the pixels its edges light in part
    gl_Position = vec4(clamp(at, 0.0, 1.0) * 2.0 - 1.0, 0.0, 1.0);
}
"""

SURFACE = """uniform sampler2D source;
uniform int source_kind;
uniform vec2 out_size;
uniform mat3 to_unit;       // an output point (frame-relative, +y down) -> the corner pin's unit square
uniform mat3 to_input;      // the unit square -> the input region (frame-relative, +y down)
uniform ivec2 flip;
uniform int turn;           // quarter turns clockwise
uniform float opacity;      // the surface's (premultiplied: it scales all four)
uniform float check;        // the blend check's flat colour, linear light; < 0: the picture (#304)
uniform int meshed;         // 1: drawn as its mesh, which gives the picture's position
uniform int exact;          // 1: a 1:1 surface (#972): the picture's pixels are copied, not sampled
uniform ivec2 from_px;      // ... from this far right of and above the output's (GL, y up)
uniform int straight;       // 1: Fit to a surface is off (#973): past the picture's edge is black
in vec2 mesh_grid;
uniform vec4 under;         // px further each edge of the pin runs, left, right, top, bottom: 1 where a surface
                            // drawn over this one shares it, 0 elsewhere (MappingService._draw)
uniform vec4 soft;          // its soft edges, left, right, top, bottom: shares of the input region
uniform vec2 blend_curve;   // the Mapping's blend power p and centre luminance L
uniform vec3 blend_gamma;   // its gamma times each channel's, r, g, b
uniform sampler2D blend_map;    // the Mapping's blend map (#365): a weight per output px, top row first
uniform int blend_mapped;       // 1: it has one
layout(location = 0) out vec4 picture;
layout(location = 1) out vec4 zone;     // r 1 in a soft edge: no black level there (MappingService)

// The soft-edge ramp at distance d from an edge, for a soft width w (#64's blend curve, before
// its gamma): t = d / w, f(t) = L·(2t)^p below the middle, 1 − (1 − L)·(2 − 2t)^p above it.
float ramp(float d, float w) {
    if (w <= 0.0 || d >= w) return 1.0;
    float t = clamp(d / w, 0.0, 1.0);
    return t < 0.5 ? blend_curve.y * pow(2.0 * t, blend_curve.x)
                   : 1.0 - (1.0 - blend_curve.y) * pow(2.0 - 2.0 * t, blend_curve.x);
}

// The share of a pixel that lies between two opposite edges, its centre `inside` px within each: a
// ramp a pixel wide. A hundredth of a pixel at either end is taken as whole, so that rounding never
// dims an edge that lies on whole pixels.
float covered(vec2 inside) {
    vec2 c = clamp((inside + 0.49) / 0.98, 0.0, 1.0);
    return max(c.x + c.y - 1.0, 0.0);
}

void main() {
    vec2 uv, across, down;      // how far inside its left and right, its top and bottom edge, px
    if (meshed == 1) {
        uv = mesh_grid;
        across = vec2(uv.x, 1.0 - uv.x) / max(length(vec2(dFdx(uv.x), dFdy(uv.x))), 1e-9);
        down = vec2(uv.y, 1.0 - uv.y) / max(length(vec2(dFdx(uv.y), dFdy(uv.y))), 1e-9);
    } else {
        vec2 p = vec2(gl_FragCoord.x / out_size.x, 1.0 - gl_FragCoord.y / out_size.y);
        vec3 q = to_unit * vec3(p, 1.0);
        if (q.z <= 0.0) discard;
        uv = q.xy / q.z;
        // q.x is 0 on the left edge and q.z - q.x on the right, and each grows evenly away from it
        vec2 gx = vec2(to_unit[0].x, to_unit[1].x) / out_size, gy = vec2(to_unit[0].y, to_unit[1].y) / out_size,
             gz = vec2(to_unit[0].z, to_unit[1].z) / out_size;
        across = vec2(q.x / length(gx), (q.z - q.x) / length(gz - gx));
        down = vec2(q.y / length(gy), (q.z - q.y) / length(gz - gy));
    }
    // further one way or the other, not both: past a corner there may be nothing to run on beneath
    float share = max(covered(across + under.xy) * covered(down), covered(across) * covered(down + under.zw));
    if (share <= 0.0) discard;
    uv = clamp(uv, 0.0, 1.0);       // outside its edge, its last pixels: nothing from past its viewport
    uv = mix(uv, 1.0 - uv, vec2(flip));
    for (int i = 0; i < turn; i++) uv = vec2(uv.y, 1.0 - uv.x);     // what the turned picture shows here
    vec3 r = to_input * vec3(uv, 1.0);
    vec2 at = r.xy / r.z;
    // past the picture's edge: drawn straight it is black (#973); fitted, a copy takes its last
    // pixels, as the sampler does
    ivec2 copied = ivec2(gl_FragCoord.xy) + from_px;
    if (straight == 1 && (exact == 1 ? any(lessThan(copied, ivec2(0))) || any(greaterThanEqual(copied, textureSize(source, 0)))
                                     : any(lessThan(at, vec2(0.0))) || any(greaterThan(at, vec2(1.0))))) discard;
    picture = (check < 0.0 ? lumen_picture(exact == 1
                   ? texelFetch(source, clamp(copied, ivec2(0), textureSize(source, 0) - 1), 0)
                   : texture(source, vec2(at.x, 1.0 - at.y)), source_kind)
                           : vec4(vec3(check), 1.0)) * opacity * share;
    // soft edges, in the input region's own 0..1 space (uv): they follow the content through
    // the pin. They dim the light, not the coverage: alpha stays, so the edge goes dark, as a
    // projector's must, rather than showing what is beneath. The Mapping's blend map (a camera
    // calibration's, #365) is a weight per output px, 0..1 across an overlap: shaped by the same
    // curve as a soft edge's ramp, and like one, no black level where it dims.
    float f = ramp(uv.x, soft.x) * ramp(1.0 - uv.x, soft.y) * ramp(uv.y, soft.z) * ramp(1.0 - uv.y, soft.w);
    float weight = 1.0;
    if (blend_mapped == 1) {
        weight = texture(blend_map, vec2(gl_FragCoord.x / out_size.x, 1.0 - gl_FragCoord.y / out_size.y)).r;
        f *= ramp(weight, 1.0);
    }
    if (exact == 0 || f < 1.0) picture.rgb *= pow(vec3(f), 1.0 / blend_gamma);   // a copy stays one
    bool soft_here = uv.x < soft.x || 1.0 - uv.x < soft.y || uv.y < soft.z || 1.0 - uv.y < soft.w || weight < 0.999;
    // premultiplied over, as the picture: what covers a soft edge decides whether one shows there
    zone = vec4(soft_here ? 1.0 : 0.0, 0.0, 0.0, picture.a);
}
"""

BLACK_LEVEL = """uniform sampler2D zone;      // 1 where a surface's soft edge is (SURFACE's second output)
uniform float level;
out vec4 picture;
void main() {
    float outside = 1.0 - texelFetch(zone, ivec2(gl_FragCoord.xy), 0).r;
    picture = vec4(vec3(level * outside), outside);     // added; outside the soft edges: opaque
}
"""

MASK = """uniform sampler2D edges;     // RG32F, one texel per point of the mask's outline (frame-relative, +y down)
uniform int count;
uniform vec2 out_size;
uniform float feather_px;       // the ramp's full width across the edge
uniform int invert;
out vec4 coverage;
void main() {
    vec2 p = vec2(gl_FragCoord.x, out_size.y - gl_FragCoord.y);     // px, +y down
    bool inside = false;
    float d = 1e20;
    vec2 a = texelFetch(edges, ivec2(count - 1, 0), 0).xy * out_size;
    for (int i = 0; i < count; i++) {
        vec2 b = texelFetch(edges, ivec2(i, 0), 0).xy * out_size;
        vec2 ab = b - a, ap = p - a;
        d = min(d, length(ap - ab * clamp(dot(ap, ab) / max(dot(ab, ab), 1e-12), 0.0, 1.0)));
        if ((a.y > p.y) != (b.y > p.y) && p.x < a.x + (p.y - a.y) * ab.x / ab.y) inside = !inside;
        a = b;
    }
    float hidden = clamp(0.5 + (inside ? d : -d) / feather_px, 0.0, 1.0);     // 0.5 on the edge
    coverage = vec4(invert == 1 ? hidden : 1.0 - hidden);
}
"""

APPLY_MASK = """uniform sampler2D coverage;
out vec4 picture;
void main() {
    picture = vec4(texelFetch(coverage, ivec2(gl_FragCoord.xy), 0).r);
}
"""

# Edit mode's overlay (#68): one surface's outline and corner handles, drawn over the whole output
# (premultiplied over), a line LINE px each side of each edge and a handle HANDLE px each side of
# each corner (times the output's shorter side / 1080, at least 1), with a dark rim; the selected
# surface is tinted inside too. Corners are output px, +y down.
OVERLAY = """#version 330 core
uniform vec2 out_size;
uniform vec2 corners[4];
uniform vec3 colour;
uniform float line;
uniform float handle;
uniform float tint;
out vec4 picture;
float segment(vec2 p, vec2 a, vec2 b) {
    vec2 ab = b - a;
    float t = clamp(dot(p - a, ab) / max(dot(ab, ab), 1e-6), 0.0, 1.0);
    return length(p - a - t * ab);
}
void main() {
    vec2 p = vec2(gl_FragCoord.x, out_size.y - gl_FragCoord.y);
    float near = 1e9;
    bool inside = false;
    for (int i = 0; i < 4; i++) {
        vec2 a = corners[i], b = corners[(i + 1) % 4];
        vec2 d = abs(p - a);
        float m = max(d.x, d.y);
        if (m <= handle) {
            picture = m > handle - max(1.0, handle / 8.0) ? vec4(0.0, 0.0, 0.0, 1.0) : vec4(colour, 1.0);
            return;
        }
        near = min(near, segment(p, a, b));
        if ((a.y > p.y) != (b.y > p.y) && p.x < a.x + (p.y - a.y) * (b.x - a.x) / (b.y - a.y))
            inside = !inside;           // even-odd: any quad, bow-ties included
    }
    if (near <= line) picture = vec4(colour, 1.0);
    else if (inside && tint > 0.0) picture = vec4(colour * tint, tint);
    else discard;
}
"""
# Edit mode's crosshair (#317) on each point the editor has selected, so the projectionist
# sees on the wall which point a nudge moves: arms LINE px each side, a dark rim RIM px beyond
# them, a ring about the point, and a gap at it so the handle shows. One point's arms cross the
# whole output (line it up with the wall); several points' reach CROSS_REACH handles.
CROSSHAIR = """#version 330 core
uniform vec2 out_size;
uniform vec2 at;
uniform vec3 colour;
uniform float line;
uniform float rim;
uniform float gap;
uniform float reach;
uniform float ring;
out vec4 picture;
void main() {
    vec2 d = abs(vec2(gl_FragCoord.x, out_size.y - gl_FragCoord.y) - at);
    float r = abs(length(d) - ring);
    float w = line + rim;
    bool h = d.y <= w && d.x >= gap && d.x <= reach;
    bool v = d.x <= w && d.y >= gap && d.y <= reach;
    if (!(h || v || r <= w)) discard;
    bool core = (h && d.y <= line) || (v && d.x <= line) || r <= line;
    picture = core ? vec4(colour, 1.0) : vec4(0.0, 0.0, 0.0, 1.0);
}
"""
# Edit mode's pointer (#962) at the Mapping pane's mouse: a ring RADIUS px round AT with a dot at
# its middle, white with black either side so it reads on any picture. Round and without arms, so it
# isn't taken for a crosshair. Drawn on a square just round it, not the whole output.
POINTER_VERTEX = """#version 330 core
uniform vec2 out_size;
uniform vec2 at;
uniform float radius;
void main() {
    float u = max(radius / 8.0, 1.0);
    vec2 corner = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.0 - 1.0;
    vec2 p = (at + corner * (radius + 2.0 * u + 1.0)) / out_size * 2.0 - 1.0;    // +y down
    gl_Position = vec4(p.x, -p.y, 0.0, 1.0);
}
"""
POINTER = """#version 330 core
uniform vec2 out_size;
uniform vec2 at;
uniform float radius;
out vec4 picture;
void main() {
    float d = length(vec2(gl_FragCoord.x, out_size.y - gl_FragCoord.y) - at);
    float u = max(radius / 8.0, 1.0);
    float r = abs(d - radius);
    if (r <= u || d <= 2.0 * u) picture = vec4(1.0);
    else if (r <= 2.0 * u || d <= 3.0 * u) picture = vec4(0.0, 0.0, 0.0, 1.0);
    else discard;
}
"""
POINTER_SHARE = 0.03    # its ring's radius, as a share of the output's shorter side: as large on the wall at any size
CROSS_GAP, CROSS_RING, CROSS_REACH = 1.6, 2.2, 5.0      # in handles (HANDLE_PX)
EDGE_PX, HANDLE_PX = 1.0, 10.0          # at a 1080 px output
OUTLINE = (1.0, 1.0, 1.0)               # linear
SELECTED = (1.0, 0.35, 0.0)             # amber, sRGB about (255, 160, 0)
SELECTED_TINT = 0.05
# a surface's uniforms for all of its picture and no soft edge: the test card's
WHOLE = (("to_input", (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)), ("soft", (0.0, 0.0, 0.0, 0.0)))
CARD_MAX = 4096                         # px: a larger output's test card is drawn at this and scaled up
CARD = """#version 330 core
uniform sampler2D card;
uniform vec2 out_size;
out vec4 picture;
void main() { picture = texture(card, gl_FragCoord.xy / out_size); }
"""


def _gl_matrix(h):
    """A numpy 3x3 (row-major) as a GLSL mat3 uniform's value (column-major)."""
    return tuple(float(v) for v in h.T.flatten())


# The blend check's flat colours (#304), linear light: white, mid grey (18 %), black; off: < 0,
# the picture
BLEND_CHECK = {"off": -1.0, "white": 1.0, "gray": 0.18, "black": 0.0}


class MappingService(SendService):
    """A Mapping's output (mapping.py): before its pass, draws its surfaces at its own size into
    a linear, premultiplied texture, lifted by its black level outside the soft edges, then
    multiplied by its masks' coverage (drawn only when they change), so a mask stays black; the
    edit overlay goes over it all. Its pass fits that into the canvas; after it, encodes that
    as Video Out's frames are and sends it under `sender`, over what its Send over says (empty,
    nothing or switched off: not sent)."""
    canvas_sized = False        # its own size (width, height)

    def __init__(self, graph):
        super().__init__(graph)
        ctx = graph.ctx
        self.output = self.output_fbo = self.zone = self.picture_fbo = None
        self.surface_program = graph.program(vertex_shader=SURFACE_VERTEX, fragment_shader=PRELUDE + SURFACE)
        self.black_program = graph.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + BLACK_LEVEL)
        self.black_vao = ctx.vertex_array(self.black_program, [])
        self.surface_vao = ctx.vertex_array(self.surface_program, [])
        self.sampler = ctx.sampler(filter=(moderngl.LINEAR, moderngl.LINEAR), repeat_x=False, repeat_y=False)
        self.blank = ctx.texture((1, 1), 4)     # bound for a blend check on a surface with no wire
        self._raw, self._surfaces = None, None  # (the mapping as last drawn, its size), its surfaces' geometry
        self._checked = (None, None)            # (field, normalized) as last checked: see _mapping (#707)
        self._as_drawn = (None, None)           # (normalized, what is drawn of it): see _shown
        self._meshes = []                       # the mesh vertex buffers and arrays it made
        self.mask_program = graph.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + MASK)
        self.apply_program = graph.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + APPLY_MASK)
        self.mask_vao = ctx.vertex_array(self.mask_program, [])
        self.apply_vao = ctx.vertex_array(self.apply_program, [])
        self.coverage = self.coverage_fbo = None
        self._mask_key = None                   # the enabled masks and size the coverage was drawn for
        self.coverage_draws = 0                 # how many times the coverage has been drawn (tests)
        self.overlay_program = graph.program(vertex_shader=VERTEX, fragment_shader=OVERLAY)
        self.overlay_vao = ctx.vertex_array(self.overlay_program, [])
        self.cross_program = graph.program(vertex_shader=VERTEX, fragment_shader=CROSSHAIR)
        self.cross_vao = ctx.vertex_array(self.cross_program, [])
        self.pointer_program = graph.program(vertex_shader=POINTER_VERTEX, fragment_shader=POINTER)
        self.pointer_vao = ctx.vertex_array(self.pointer_program, [])
        self.card = self.card_frame = self._card_key = None     # the test card and the edge round it, as last drawn
        self.pattern = self._pattern_key = None     # a scan's pattern, as last drawn (#342)
        self.blend = self._blend_key = None     # the blend map's texture, and the field it is of (#365)
        self.card_program = graph.program(vertex_shader=VERTEX, fragment_shader=CARD)
        self.card_vao = ctx.vertex_array(self.card_program, [])

    @staticmethod
    def output_size(params):
        """The Mapping's output, (width, height) px."""
        return max(1, int(round(params["width"]))), max(1, int(round(params["height"])))

    def _mapping(self, raw):
        """mapping.normalize of the instance's mapping field `raw`, checked again only when the
        Host gives the field a new value (an edit, a load, an undo: it never changes one in
        place), not every frame (#707). The result is shared: read it, never change it."""
        field, normalized = self._checked
        if raw is not field or normalized is None:
            normalized = mapping_module.normalize(raw)
            self._checked = (raw, normalized)
        return normalized

    def _shown(self, raw):
        """What of the mapping field `raw` is drawn (mapping.drawn: all of it, or with Fit to a
        surface off its first surface, straight). Shared, as _mapping's is."""
        normalized = self._mapping(raw)
        checked, shown = self._as_drawn
        if checked is not normalized:
            shown = mapping_module.drawn(normalized)
            self._as_drawn = (normalized, shown)
        return shown

    def _geometry(self, raw, size):
        """[(surface, mesh vertex array or None, its uniforms that don't change from frame to
        frame as ((name, value), ...), the ids of the later surfaces that share its left, right,
        top and bottom edge)] for the surfaces of the instance's mapping field `raw` that can be
        drawn on an output of `size` px. Made again only when the Host gives the field a new value
        (an edit) or the size changes, so a dense mesh costs nothing on a frame it doesn't change."""
        if self._surfaces is not None and raw is self._raw[0] and size == self._raw[1]:
            return self._surfaces
        for obj in self._meshes:
            obj.release()
        self._meshes = []
        out, outlines = [], []
        for s in self._shown(raw)["surfaces"]:
            pin, region = regions.homography(regions.UNIT, s["to"]), regions.homography(regions.UNIT, s["from"])
            if pin is None or region is None:
                continue                        # a degenerate quad: nothing to draw
            to_unit = np.linalg.inv(pin)
            cx, cy = np.mean(s["to"], axis=0)
            if (to_unit @ (cx, cy, 1.0))[2] < 0:
                to_unit = -to_unit              # w > 0 inside the pin (the shader discards w <= 0)
            xs, ys = [p[0] for p in s["to"]], [p[1] for p in s["to"]]
            box = tuple(min(max(v, 0.0), 1.0) for v in (min(xs), 1.0 - max(ys), max(xs), 1.0 - min(ys)))
            vao, grid = None, meshes.UNIT_GRID
            if s.get("mesh"):                   # its triangles, through the pin (mesh.py)
                grid, us, vs = meshes.fine(s["mesh"])
                buffer = self.graph.ctx.buffer(meshes.triangles(pin, *meshes.skirted(pin, grid, us, vs, size)).tobytes())
                vao = self.graph.ctx.vertex_array(self.surface_program, [(buffer, "4f 2f", "in_position", "in_grid")])
                self._meshes += [vao, buffer]
            if vao is not None or (box[0] < box[2] and box[1] < box[3]):
                fixed = (("box", box), ("to_unit", _gl_matrix(to_unit)), ("to_input", _gl_matrix(region)),
                         ("flip", tuple(int(f) for f in s["flip"])), ("turn", s["turn"]),
                         ("meshed", int(vao is not None)), ("soft", tuple(float(v) for v in s["soft"])))
                out.append((s, vao, tuple((n, v) for n, v in fixed if self.surface_program.get(n, None) is not None)))
                outlines.append(meshes.sides(pin, grid, size))
        out = [(*drawn, [[out[later][0]["id"] for later in over] for over in shared])
               for drawn, shared in zip(out, meshes.seams(outlines))]
        self._raw, self._surfaces = (raw, size), out
        return out

    def _draw(self, inst, mapping, size, params, card=None):
        """Each visible surface in order, times its soft edges through the blend curve (the
        blend_* parameters) and its opacity (its per-surface parameters, <surface id>_visible
        and _opacity), premultiplied over those beneath; each marks its soft edges in self.zone.
        With a blend check (#304), each draws its flat colour (BLEND_CHECK) in place of its
        picture, wired or not. With `card`, a texture (the test card), each shows all of that instead,
        at full strength: no opacity, soft edge, blend map or blend check.
        An edge is smooth: a pixel it crosses is lit by the share of it the surface covers. Where a
        surface drawn over this one shares the edge, only that one's is, and this one runs on a pixel
        beneath it: two halves over each other would leave a dark line between them."""
        ctx, prog = self.graph.ctx, self.surface_program
        surfaces = self._geometry(inst.extra.get(mapping_module.FIELD), size)
        prog["out_size"].value = (float(size[0]), float(size[1]))
        g = float(params["blend_gamma"])
        for name, value in (("blend_curve", (float(params["blend_power"]), float(params["blend_luminance"]))),
                            ("blend_gamma", tuple(g * float(params[f"blend_gamma_{c}"]) for c in "rgb"))):
            if prog.get(name, None) is not None:
                prog[name].value = value
        check = BLEND_CHECK["off" if card is not None or not mapping[mapping_module.FIT]
                            else params.get("blend_check", "off")]
        if prog.get("straight", None) is not None:
            prog["straight"].value = int(not mapping[mapping_module.FIT])
        blend = None if card is not None else self._blend_map(mapping.get(mapping_module.BLEND_MAP))
        if blend is not None:
            blend.use(1)
        for name, value in (("blend_map", 1), ("blend_mapped", int(blend is not None))):
            if prog.get(name, None) is not None:
                prog[name].value = value
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA      # premultiplied over
        shown = {}                              # what each surface that is drawn shows, and its opacity
        for s, *_ in surfaces:
            opacity = params.get(f"{s['id']}_opacity", 1.0) if params.get(f"{s['id']}_visible", True) else 0.0
            wire = self.graph.wire_texture(inst, f"picture{s['input']}") if card is None else (card, 0)
            if opacity > 0.0 and (wire is not None or check >= 0):
                shown[s["id"]] = wire, opacity if card is None else 1.0
        try:
            for s, mesh_vao, fixed, shared in surfaces:
                if s["id"] not in shown:
                    continue
                wire, opacity = shown[s["id"]]
                texture, kind = wire if wire is not None else (self.blank, 0)     # a check samples nothing
                texture.use(0)
                self.sampler.use(0)
                at = s.get(mapping_module.PIXELS)       # 1:1 (#972): its pixel [x, y], copied
                exact = at is not None and card is None and check < 0 and texture.size == self.graph.size
                for name, value in (("source", 0), ("source_kind", kind), ("check", check),
                                    ("exact", int(exact)),
                                    ("from_px", (at[0], texture.size[1] - at[1] - size[1]) if exact else (0, 0)),
                                    ("opacity", float(min(opacity, 1.0))),
                                    ("under", tuple(float(any(o in shown for o in over)) for over in shared))):
                    if prog.get(name, None) is not None:
                        prog[name].value = value
                for name, value in fixed if card is None else (*fixed, *WHOLE):
                    prog[name].value = value
                if mesh_vao is not None:
                    mesh_vao.render(moderngl.TRIANGLES)
                else:
                    self.surface_vao.render(moderngl.TRIANGLE_STRIP, vertices=4)
        finally:
            self.sampler.clear(0)
            ctx.blend_func = moderngl.DEFAULT_BLENDING
            ctx.disable(moderngl.BLEND)

    def _blend_map(self, field):
        """The texture of the Mapping's blend map field (rows top first, sampled smoothly), made
        again only when the field changes; None for none, or one that can't be read (logged)."""
        key = field.get("png") if isinstance(field, dict) else None
        if key != self._blend_key:
            if self.blend is not None:
                self.blend.release()
            self.blend, self._blend_key = None, key
            if key is not None:
                try:
                    w = np.ascontiguousarray(mapping_module.blend_map_weights(field), dtype="f4")
                except mapping_module.MappingError as e:
                    log.warning("%s's blend map is left out: %s", self._owner().id, e)
                else:
                    self.blend = self.graph.ctx.texture((w.shape[1], w.shape[0]), 1, w.tobytes(), dtype="f4")
                    self.blend.filter = (moderngl.LINEAR, moderngl.LINEAR)
                    self.blend.repeat_x = self.blend.repeat_y = False
        return self.blend

    def _black_level(self, level):
        """Lift the output by `level` (linear light) outside the surfaces' soft edges (self.zone),
        making it opaque there: the overlap's two projectors' black is brighter than one's."""
        ctx = self.graph.ctx
        self.zone.use(0)
        self.black_program["zone"].value = 0
        self.black_program["level"].value = float(level)
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE, moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
        try:
            self.picture_fbo.use()
            self.black_vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            ctx.blend_func = moderngl.DEFAULT_BLENDING
            ctx.disable(moderngl.BLEND)

    def _masks(self, masks, size):
        """Multiply the output by its enabled masks' coverage (mapping.py, #71; a mask's share of
        each pixel, not a field's Coverage): drawn into self.coverage only when the masks or the
        size change."""
        masks = [m for m in masks if m["enabled"]]
        if not masks:
            return
        ctx = self.graph.ctx
        key = (size, masks)     # the cached masks (_mapping): == is quick on the same dicts
        if key != self._mask_key or self.coverage is None or self.coverage.size != size:
            if self.coverage is None or self.coverage.size != size:
                for obj in (self.coverage_fbo, self.coverage):
                    if obj is not None:
                        obj.release()
                self.coverage = ctx.texture(size, 1, dtype="f2")
                self.coverage_fbo = ctx.framebuffer(color_attachments=[self.coverage])
            self.coverage_fbo.use()
            self.coverage_fbo.clear(1.0, 1.0, 1.0, 1.0)
            prog = self.mask_program
            prog["out_size"].value = (float(size[0]), float(size[1]))
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.ZERO, moderngl.SRC_COLOR             # masks multiply
            try:
                for m in masks:
                    outline = mapping_module.outline(m)
                    edges = ctx.texture((len(outline), 1), 2, np.array(outline, "f4").tobytes(), dtype="f4")
                    try:
                        edges.use(0)
                        prog["edges"].value = 0
                        prog["count"].value = len(outline)
                        prog["feather_px"].value = max(m["feather"] * size[0], 1.0)    # 1 px: a clean edge
                        prog["invert"].value = int(m["invert"])
                        self.mask_vao.render(moderngl.TRIANGLES, vertices=3)
                    finally:
                        edges.release()
            finally:
                ctx.blend_func = moderngl.DEFAULT_BLENDING
                ctx.disable(moderngl.BLEND)
            self._mask_key = key
            self.coverage_draws += 1
        self.picture_fbo.use()
        self.coverage.use(0)
        self.apply_program["coverage"].value = 0
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ZERO, moderngl.SRC_COLOR
        try:
            self.apply_vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            ctx.blend_func = moderngl.DEFAULT_BLENDING
            ctx.disable(moderngl.BLEND)

    def _test_card(self, inst, mapping, size, params):
        """Draw the test card for this name and size into the output (made again only when
        either changes): on every surface that shows, over the output's own edge, so it follows a
        corner as it is dragged; over the whole output where there is no surface."""
        key = (inst.name, size)
        if key != self._card_key:
            for obj in (self.card, self.card_frame):
                if obj is not None:
                    obj.release()
            k = min(1.0, CARD_MAX / max(size))          # drawn at most CARD_MAX px, scaled up past it
            drawn = (max(1, round(size[0] * k)), max(1, round(size[1] * k)))
            self.card, self.card_frame = (self._card_texture(drawn, rgba) for rgba in (
                testcard.draw(inst.name, drawn, label_size=size), testcard.frame(drawn)))
            self._card_key = key
        surfaces = bool(self._geometry(inst.extra.get(mapping_module.FIELD), size))
        (self.card_frame if surfaces else self.card).use(0)
        self.card_program["card"].value = 0
        self.card_program["out_size"].value = (float(size[0]), float(size[1]))
        self.card_vao.render(moderngl.TRIANGLES, vertices=3)
        if surfaces:
            self._draw(inst, mapping, size, params, card=self.card)

    def _card_texture(self, size, rgba):
        pixels = np.ascontiguousarray(testcard.linear(rgba)[::-1])      # GL: bottom row first
        texture = self.graph.ctx.texture(size, 4, pixels.tobytes(), dtype="f2")
        texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
        return texture

    def _scan_pattern(self, pattern, size):
        """Draw a camera-mapping scan's pattern into the output, pixel for pixel: a scan.Pattern
        over all of it, or (Pattern, (x, y, width, height), (W, H) it was meant for) in that
        rectangle with the rest black (one tile, #343)."""
        key = (pattern, size)
        if key != self._pattern_key:
            if self.pattern is not None:
                self.pattern.release()
            if isinstance(pattern, tuple):
                p, (x, y, w, h), _ = pattern
                grey = np.zeros((size[1], size[0]), np.uint8)
                part = scan_module.draw(p, (w, h))
                grey[y:y + h, x:x + w] = part[:max(0, size[1] - y), :max(0, size[0] - x)]
            else:
                grey = scan_module.draw(pattern, size)
            grey = np.ascontiguousarray(grey[::-1])                                # GL: bottom row first
            self.pattern = self.graph.ctx.texture(size, 1, grey.tobytes(), dtype="f1")     # 0 or 1, one byte a pixel
            self.pattern.swizzle = "RRR1"
            self.pattern.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self._pattern_key = key
        self.pattern.use(0)
        self.card_program["card"].value = 0
        self.card_program["out_size"].value = (float(size[0]), float(size[1]))
        self.card_vao.render(moderngl.TRIANGLES, vertices=3)

    def _edit_overlay(self, inst, size):
        """Every surface's outline and handles at its corner pin, the selected one last, then a
        crosshair on each point the editor has selected (Graph.map_marks), then the pointer at the
        pane's mouse (Graph.map_pointer)."""
        ctx, prog = self.graph.ctx, self.overlay_program
        mapping = self._mapping(inst.extra.get(mapping_module.FIELD))
        surfaces = mapping["surfaces"]
        picked = self.graph.map_selected.get(inst.id)
        scale = max(1.0, min(size) / 1080.0)
        prog["out_size"].value = (float(size[0]), float(size[1]))
        prog["line"].value = EDGE_PX * scale
        prog["handle"].value = HANDLE_PX * scale
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA      # premultiplied over
        try:
            for s in sorted(surfaces, key=lambda s: s["id"] == picked):
                prog["corners"].value = [(x * size[0], y * size[1]) for x, y in s["to"]]
                chosen = s["id"] == picked
                prog["colour"].value = SELECTED if chosen else OUTLINE
                prog["tint"].value = SELECTED_TINT if chosen else 0.0
                self.overlay_vao.render(moderngl.TRIANGLES, vertices=3)
            self._crosshairs(inst, mapping, size, scale)
            self._pointer(inst, size)
        finally:
            ctx.blend_func = moderngl.DEFAULT_BLENDING
            ctx.disable(moderngl.BLEND)

    def _pointer(self, inst, size):
        place = self.graph.map_pointer.at(inst.id) if self.graph.map_pointer is not None else None
        if place is None:
            return
        prog = self.pointer_program
        prog["out_size"].value = (float(size[0]), float(size[1]))
        prog["at"].value = (place[0] * size[0], place[1] * size[1])
        prog["radius"].value = POINTER_SHARE * min(size)
        self.pointer_vao.render(moderngl.TRIANGLE_STRIP, vertices=4)

    def _crosshairs(self, inst, mapping, size, scale):
        marks = self.graph.map_marks.get(inst.id) or {}
        frame = mapping_module.frame(mapping)
        places = mapping_module.marked(mapping, marks.get("points", []), marks.get("keystone"), frame)
        if not places:
            return
        prog, handle = self.cross_program, HANDLE_PX * scale
        prog["out_size"].value = (float(size[0]), float(size[1]))
        prog["colour"].value = SELECTED
        prog["line"].value = EDGE_PX * scale
        prog["rim"].value = max(1.0, EDGE_PX * scale)
        prog["gap"].value = CROSS_GAP * handle
        prog["ring"].value = CROSS_RING * handle
        prog["reach"].value = float(max(size)) * 2 if len(places) == 1 else CROSS_REACH * handle
        for x, y in places:
            prog["at"].value = (x * size[0], y * size[1])
            self.cross_vao.render(moderngl.TRIANGLES, vertices=3)

    def _dtype(self, inst):
        """The output's texture: 32-bit where a 1:1 surface copies a 32-bit picture, so that it
        arrives to the last digit (#972), else 16-bit."""
        for s in self._shown(inst.extra.get(mapping_module.FIELD))["surfaces"]:
            if mapping_module.PIXELS in s:
                wire = self.graph.wire_texture(inst, f"picture{s['input']}")
                if wire is not None and wire[0].dtype == "f4":
                    return "f4"
        return "f2"

    def uniforms(self, params, unit):
        size, inst = self.output_size(params), self._owner()
        dtype = self._dtype(inst)
        if self.output is None or (self.output.size, self.output.dtype) != (size, dtype):
            for obj in (self.picture_fbo, self.output_fbo, self.output, self.zone):
                if obj is not None:
                    obj.release()
            self.output = self.graph.ctx.texture(size, 4, dtype=dtype)
            self.output.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.output.repeat_x = self.output.repeat_y = False
            self.zone = self.graph.ctx.texture(size, 4)     # the soft edges' places, for black level
            self.output_fbo = self.graph.ctx.framebuffer(color_attachments=[self.output, self.zone])
            self.picture_fbo = self.graph.ctx.framebuffer(color_attachments=[self.output])     # without the zone
        self.output_fbo.use()
        self.output_fbo.clear()
        pattern = self.graph.scan_patterns.get(inst.id)
        if pattern is not None:                 # a scan: its pattern and nothing else
            self.picture_fbo.use()
            self._scan_pattern(pattern, size)
        elif not params["blackout"]:            # else black, under the edit overlay
            mapping = self._shown(inst.extra.get(mapping_module.FIELD))
            if params["test_card"]:
                self.picture_fbo.use()
                self._test_card(inst, mapping, size, params)     # instead of the picture
            else:
                self._draw(inst, mapping, size, params)
            if params["black_level"] > 0 and not params["test_card"] and mapping[mapping_module.FIT]:
                self._black_level(params["black_level"])    # before the masks: they stay black
            self.picture_fbo.use()              # the output alone: self.zone stays as drawn
            self._masks(mapping["masks"], size)     # over either: the card shows what the masks leave
        # no corners to edit with Fit to a surface off, so no outlines
        if params["edit"] and pattern is None and self._shown(inst.extra.get(mapping_module.FIELD))[mapping_module.FIT]:
            self.picture_fbo.use()
            self._edit_overlay(inst, size)
        self.output.use(unit)
        return {"mapping_output": unit, "mapping_size": (float(size[0]), float(size[1]))}

    def after(self, inst, params, on_air):
        self.resize(self.output.size)
        self._draw_encoded(self.output, params["highlights"] == "roll_off")
        name, sends = params["sender"].strip(), self.graph.sends
        system = self.system_over(inst, params)
        if system is None or not name:          # no feed, or no name to send it under
            sends.status.pop(inst.id, None)
        elif on_air:
            sends.send(system, name, self.texture, inst.id)
        else:
            sends.open(system, name, inst.id)
        self.show_projector(inst, on_air)

    def feed(self, inst, params):
        """The system its Send over and sender name ask for, switched on or off; None for none."""
        return self.graph.sends.feed(params["send_over"]) if params["sender"].strip() else None

    def system_over(self, inst, params):
        """What its Send over says (sends.FEEDS), beside its projector window; None for nothing,
        and while it is switched off (map_on)."""
        return None if mapping_module.switched_off(inst.extra) else self.graph.sends.feed(params["send_over"])

    def projector_screen(self, inst):
        return (inst.extra.get(mapping_module.FIELD) or {}).get("screen")

    def full_frame(self, inst):
        if self.output is None:                 # it hasn't drawn yet
            return None
        return self.output, self.graph.values(inst).get("highlights") == "roll_off"

    def release(self):
        for obj in (*self._meshes, self.surface_vao, self.black_vao, self.sampler, self.blank,
                    self.overlay_vao, self.cross_vao, self.pointer_vao, self.card_vao, self.card, self.card_frame, self.pattern, self.blend,
                    self.picture_fbo, self.output_fbo, self.output, self.zone, self.mask_vao,
                    self.apply_vao, self.coverage_fbo, self.coverage):
            if obj is not None:
                obj.release()
        self.graph.give_back(self.surface_program, self.black_program, self.overlay_program, self.cross_program,
                             self.pointer_program, self.card_program, self.mask_program, self.apply_program)
        super().release()


# A Combine's tile (#197): one wired picture drawn into its rectangle of the output (the scissor
# keeps it there). A Mapping's output is linear and premultiplied, with its own highlights
# applied here; another wire is read as its kind says. At the tile's size it is read texel for
# texel; another size is filtered.
TILE = """uniform sampler2D source;
uniform int source_kind;    // -1: a Mapping's output (linear, premultiplied)
uniform vec4 rect;          // where it lands: x, y (GL, from the bottom left), width, height, px
uniform int exact;          // 1: the picture is the rect's size
uniform int highlights;     // 1: roll off above the knee (the Mapping's own `highlights`)
out vec4 picture;
const float KNEE = 0.5;
void main() {
    vec2 at = gl_FragCoord.xy - rect.xy;
    if (any(lessThan(at, vec2(0.0))) || any(greaterThanEqual(at, rect.zw))) discard;    // the tile's black around it
    vec4 v = exact == 1 ? texelFetch(source, ivec2(at), 0) : texture(source, at / rect.zw);
    if (source_kind >= 0) v = lumen_picture(v, source_kind);
    float a = clamp(v.a, 0.0, 1.0);
    vec3 c = a > 0.0 ? max(v.rgb / a, 0.0) : vec3(0.0);
    if (highlights == 1) {
        vec3 e = max(c - KNEE, 0.0);
        c = mix(c, KNEE + (1.0 - KNEE) * e / (e + 1.0 - KNEE), step(KNEE, c));
    }
    picture = vec4(min(c, 1.0) * a, a);
}
"""
IDENTIFY_MAX = 4096                     # px: a larger Combine's Identify overlay is drawn at this and scaled up


class CombineService(SendService):
    """A Combine output (combine.py, #197): before its pass, draws each wired Mapping's
    full-resolution output (MappingService.output) into its tile of a linear, premultiplied
    texture at the Combine's own size, over opaque black (what a splitter shows where nothing is), and with `identify` on, each tile's number and what is
    wired into it over the top. Its pass fits that into the canvas; after it, it is encoded as
    Video Out's frames are, sent under `sender` (empty: nothing) and shown in its projector
    window. status: {"tiles": [{"n", "rect", "input", "from", "name", "size", "placed"}],
    "warning"}, as of the last frame (Host.combine)."""
    canvas_sized = False        # its own size (width, height)

    def __init__(self, graph):
        super().__init__(graph)
        ctx = graph.ctx
        self.output = self.output_fbo = None
        self.tile_program = graph.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + TILE)
        self.tile_vao = ctx.vertex_array(self.tile_program, [])
        self.label_program = graph.program(vertex_shader=VERTEX, fragment_shader=CARD)
        self.label_vao = ctx.vertex_array(self.label_program, [])
        self.labels = self._labels_key = None
        self._fit = None                        # the fit_mappings Trigger's count, as last seen
        self._field_error = None                # why its `combine` field can't be read, or None
        self.status = {"tiles": [], "warning": None}

    @staticmethod
    def output_size(params):
        """The Combine's output, (width, height) px."""
        return max(1, int(round(params["width"]))), max(1, int(round(params["height"])))

    def _sources(self, inst, params):
        """[(tile number, rect, input port, (source id, its port) or None)] for every tile."""
        try:
            field = combine_module.normalize(inst.extra.get(combine_module.FIELD))
            self._field_error = None
        except combine_module.CombineError as e:      # a hand-edited patch: say so, show no custom tiles
            field, self._field_error = {}, f"Its custom tiles can't be used: {e}."
        rects = combine_module.tiles(params, field)
        return [(n, rect, f"picture{n}", inst.wires.get(f"picture{n}")) for n, rect in enumerate(rects, 1)]

    def _mapping_of(self, source):
        """The MappingService of a wire's source when it is a Mapping's main output, else None."""
        src = self.graph.instances.get(source[0])
        if src is None or not mapping_module.is_mapping(src) or source[1] != src.manifest.outputs[0].id:
            return None
        return next((s for s in src.services if isinstance(s, MappingService)), None)

    def _draw_tile(self, size, rect, texture, kind, highlights):
        """One picture into its tile (rect: [x, y, w, h] px from the top left), fitted keeping its
        shape (combine.placed). Returns where it landed, px from the top left (integers where it
        is the tile's size)."""
        x, y, w, h = combine_module.placed(texture.size, rect)
        exact = tuple(texture.size) == (rect[2], rect[3])
        if exact:
            x, y, w, h = rect
        gl_y = size[1] - (y + h)
        prog = self.tile_program
        texture.use(0)
        values = {"source": 0, "source_kind": kind, "rect": (float(x), float(gl_y), float(w), float(h)),
                  "exact": int(exact), "highlights": int(highlights)}
        for name, value in values.items():
            if prog.get(name, None) is not None:
                prog[name].value = value
        ctx = self.graph.ctx
        self.output_fbo.scissor = (rect[0], size[1] - (rect[1] + rect[3]), rect[2], rect[3])
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA      # premultiplied over the black
        try:
            self.tile_vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            self.output_fbo.scissor = None
            ctx.blend_func = moderngl.DEFAULT_BLENDING
            ctx.disable(moderngl.BLEND)
        return [x, y, w, h]

    def _identify(self, size, tiles):
        """Each tile's number, and what is wired into it, large in its middle over a dark plate,
        with the tile's edges outlined: drawn on the CPU once per size and layout."""
        key = (size, repr(tiles))
        if key != self._labels_key:
            if self.labels is not None:
                self.labels.release()
            k = min(1.0, IDENTIFY_MAX / max(size))
            drawn = (max(1, round(size[0] * k)), max(1, round(size[1] * k)))
            pixels = testcard.tiles(drawn, [([v * k for v in t["rect"]], t["n"], t["name"]) for t in tiles])[::-1]
            self.labels = self.graph.ctx.texture(drawn, 4, np.ascontiguousarray(pixels).tobytes(), dtype="f2")
            self.labels.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self._labels_key = key
        ctx = self.graph.ctx
        self.labels.use(0)
        self.label_program["card"].value = 0
        self.label_program["out_size"].value = (float(size[0]), float(size[1]))
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA      # premultiplied over
        try:
            self.label_vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            ctx.blend_func = moderngl.DEFAULT_BLENDING
            ctx.disable(moderngl.BLEND)

    def _fit_mappings(self, params, sources):
        """The fit_mappings Trigger: each wired Mapping's width and height become its tile's (as a
        control message sets them), from the next frame."""
        count = params["fit_mappings"]
        fired = self._fit is not None and count != self._fit
        self._fit = count
        if not fired:
            return
        for _, rect, _, source in sources:
            if source is not None and self._mapping_of(source) is not None:
                values = self.graph.instances[source[0]].values
                values.set("width", [rect[2]])
                values.set("height", [rect[3]])

    def uniforms(self, params, unit):
        size = self.output_size(params)
        if self.output is None or self.output.size != size:
            for obj in (self.output_fbo, self.output):
                if obj is not None:
                    obj.release()
            self.output = self.graph.ctx.texture(size, 4, dtype="f2")
            self.output.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.output.repeat_x = self.output.repeat_y = False
            self.output_fbo = self.graph.ctx.framebuffer(color_attachments=[self.output])
        self.output_fbo.use()
        self.output_fbo.clear(0.0, 0.0, 0.0, 1.0)     # opaque black: a splitter shows no alpha
        inst = self._owner()
        sources = self._sources(inst, params)
        self._fit_mappings(params, sources)
        tiles, misfits = [], []
        for n, rect, port, source in sources:
            tile = {"n": n, "rect": list(rect), "input": port, "from": source[0] if source else None,
                    "name": None, "size": None, "placed": None}
            tiles.append(tile)
            if source is None:
                continue
            src = self.graph.instances.get(source[0])
            tile["name"] = src.name if src is not None else source[0]
            service = self._mapping_of(source)
            if service is not None:
                if service.output is None:      # it hasn't drawn yet
                    continue
                texture, kind = service.output, -1
                highlights = self.graph.values(src).get("highlights") == "roll_off"
            else:
                wire = self.graph.wire_texture(inst, port)
                if wire is None:
                    continue
                (texture, kind), highlights = wire, False
            tile["size"] = list(texture.size)
            if service is not None and tuple(texture.size) != (rect[2], rect[3]):
                misfits.append(f"{tile['name']} is {texture.size[0]} × {texture.size[1]}, tile {n} "
                               f"{rect[2]} × {rect[3]}")
            if not params["blackout"]:
                tile["placed"] = self._draw_tile(size, rect, texture, kind, highlights)
        wired = {f"picture{n}" for n, *_ in sources}
        unshown = sorted((p for p in inst.wires if p.startswith("picture") and p not in wired),
                         key=lambda p: int(p[len("picture"):] or 0))
        warnings = [self._field_error] if self._field_error else []
        if unshown:
            warnings.append(f"No tile for {', '.join(unshown)}: the layout has {len(sources)} tiles.")
        if misfits:
            warnings.append("Not the size of its tile, so fitted into it: " + "; ".join(misfits)
                            + ". Fit Viewport Outs sets them to their tiles.")
        warning = " ".join(warnings) or None
        if params["identify"] and not params["blackout"]:     # a blackout is black, setup aids too
            self._identify(size, tiles)
        self.status = {"tiles": tiles, "warning": warning}
        self.output.use(unit)
        return {"combine_output": unit, "combine_size": (float(size[0]), float(size[1]))}

    def after(self, inst, params, on_air):
        self.resize(self.output.size)
        self._draw_encoded(self.output, False)  # each Mapping's own highlights are done
        name, sends = params["sender"].strip(), self.graph.sends
        if not name:                            # no sender name: nothing is sent
            sends.status.pop(inst.id, None)
        elif on_air:
            sends.send(sends.system, name, self.texture, inst.id)
        else:
            sends.open(sends.system, name, inst.id)
        self.show_projector(inst, on_air)

    def projector_screen(self, inst):
        field = inst.extra.get(combine_module.FIELD)
        return field.get("screen") if isinstance(field, dict) else None

    def full_frame(self, inst):
        return None if self.output is None else (self.output, False)     # its Mappings' highlights are done

    def release(self):
        for obj in (self.tile_vao, self.label_vao, self.labels, self.output_fbo, self.output):
            if obj is not None:
                obj.release()
        self.graph.give_back(self.tile_program, self.label_program)
        super().release()


def _bind(graph, inst, port, unit):
    """Bind the wire into a Router's input `port` (None: nothing selected) at texture `unit`, or
    1x1 black where there is none. (plug, kind): 1 when it is wired, and the wire's KIND_*."""
    wire = graph.wire_texture(inst, port) if port else None
    texture, kind = wire if wire else (graph.empty, 0)
    texture.use(unit)
    return int(wire is not None), kind


class RouterService(Service):
    """Binds a Bus router's selected inputs (routers.py) for its pass."""
    still = True

    def __init__(self, graph):
        self.graph = graph

    def uniforms(self, params, unit):
        inst = self._owner()
        out = {}
        for i, (bus, port) in enumerate(routers.selected(inst, params).items()):
            plug, kind = _bind(self.graph, inst, port, unit + i)
            out.update({f"bus_{bus}": unit + i, f"bus_{bus}_plug": plug, f"bus_{bus}_kind": kind})
        return out


class MatrixService(Service):
    """Binds the input each of a Matrix's output ports shows (routers.py), port by port."""
    still = True

    def __init__(self, graph):
        self.graph = graph

    def port_uniforms(self, inst, params, unit, index):
        port = routers.selected(inst, params)[inst.manifest.outputs[index - 1].id]
        plug, kind = _bind(self.graph, inst, port, unit)
        return {"source": unit, "source_plug": plug, "source_kind": kind}


LAYER_SAMPLERS = tuple(f"layer_{n + 1}" for n in range(compositor.MOST))


class CompositorService(Service):
    """Binds a Compositor's wired layers (compositor.py) in z order for its pass."""
    still = True

    def __init__(self, graph):
        self.graph = graph
        self._from = None           # (manifest, order field) _order and _layers were worked out from
        self._order = ()            # its layer ports, bottom first
        self._layers = ()           # the same, each (port, its opacity's id, its mode's id, {blend mode: number})

    def _arranged(self, inst):
        """Its z order, worked out again only when its layers or the patch's order have changed."""
        raw = inst.extra.get(compositor.ORDER)
        now = (inst.manifest, tuple(raw) if isinstance(raw, (list, tuple)) else None)
        if self._from is None or self._from[0] is not now[0] or self._from[1] != now[1]:
            layers = []
            for port in compositor.order(inst):
                number = port[len(compositor.LAYER):]
                mode = inst.manifest.parameter(compositor.MODE + number)
                layers.append((port, compositor.OPACITY + number, mode.id, {c: n for n, c in enumerate(mode.choices)}))
            self._from, self._order, self._layers = now, tuple(port for port, *_ in layers), layers
        return self._order

    def hold_key(self, inst):
        return self._arranged(inst)                 # the patch's, not a parameter

    def uniforms(self, params, unit):
        inst = self._owner()
        self._arranged(inst)
        kinds, opacities, modes = [0] * compositor.MOST, [0.0] * compositor.MOST, [0] * compositor.MOST
        out, n = {}, 0
        for port, opacity, mode, numbers in self._layers:
            wire = self.graph.wire_texture(inst, port)
            if wire is None or n == compositor.MOST:        # an unwired layer is passed over
                continue
            texture, kinds[n] = wire
            texture.use(unit + n)
            opacities[n] = float(params[opacity])
            modes[n] = numbers[params[mode]]
            out[LAYER_SAMPLERS[n]] = unit + n
            n += 1
        out.update(layer_count=n, layer_kind=kinds, layer_opacity=opacities, layer_mode=modes)
        return out


class ViewerService(Service):
    """Marks a Viewer (viewers.py): it has no pass; what it shows is read by what runs
    (on_air.py) and by the Viewer feed (viewer_feed.py), not by a shader."""

    def __init__(self, graph):
        pass


class SourceService(Service):
    """Receives a source module's picture (receives.py) and binds it for its pass. Idle, it keeps
    its receiver open (Receives.keep), so a cut to it is instant, unless its Keep Open is off:
    then it lets the receiver go (Receives.rest) and opens it again once it runs on air or as a
    preview; an inspection (a thumbnail, Graph.inspect) opens none.

    It is still (Service.still): it receives in hold_key, before the graph decides whether its
    pass runs, and the key changes only when a new frame came (Receiver.frames), from another
    receiver, or it starts or stops receiving; so on a frame with nothing new (a camera slower
    than the show, a paused NDI source, one not there) its instance, and what reads it, keep last
    frame's picture. The pass on that frame binds what was received there (_frame)."""
    still = True
    system = None
    options = ()            # the parameters that open a different receiver
    name = "source"         # the parameter that names the source

    def __init__(self, graph):
        self.graph = graph
        self.opened = 0         # when a frame last came after none, as an OPENINGS number (Graph.openings)
        self._live = False      # a frame came as of its last run (source_live)
        self._receiver = None   # the receiver it ran with last: another is a new opening
        self._seen = None       # (receiver, its frames count) as last received
        self._pictures = 0      # counts the new pictures received: hold_key's
        self._got = None        # (Graph.frame, texture, uniforms but source_frame) received by hold_key

    def _receive(self, params):
        receives = self.graph.receives
        system = receives.texture_system if self.system is None else self.system
        return system, params[self.name], {o: params[o] for o in self.options}

    def _frame(self, params):
        """Receive this frame's picture: (texture or None, the uniforms but source_frame)."""
        system, name, options = self._receive(params)
        opens = params[KEEP_OPEN] or self.graph.on_air
        receives = self.graph.receives
        texture = receives.receive(self.graph.ctx, system, name, self._owner().id, options, opens)
        live, receiver = texture is not None, receives.opened(system, name, options)
        if live and (not self._live or receiver is not self._receiver):
            self.opened = next(OPENINGS)
        self._live, self._receiver = live, receiver
        frames = getattr(receiver, "frames", None)
        if receiver is not None and (frames is None or self._seen is None or receiver is not self._seen[0]
                                     or frames != self._seen[1]):
            self._pictures += 1                 # a new picture (or a receiver that can't say: as new)
        self._seen = (receiver, frames)
        receiver_top_first = receives.top_first(system, name, options)
        return texture, {"source_size": tuple(float(v) for v in (texture.size if texture else (1, 1))),
                         "source_live": int(live), "source_top_first": int(receiver_top_first)}

    def hold_key(self, inst):
        texture, uniforms = self._frame(self.graph.values(inst))
        self._got = (self.graph.frame, texture, uniforms)
        return self._pictures, uniforms["source_live"], uniforms["source_size"], uniforms["source_top_first"]

    def uniforms(self, params, unit):
        got, self._got = self._got, None
        texture, uniforms = got[1:] if got is not None and got[0] == self.graph.frame else self._frame(params)
        (texture or self.graph.empty).use(unit)
        return {"source_frame": unit, **uniforms}

    def idle(self, inst):
        params = self.graph.values(inst)
        system, name, options = self._receive(params)
        if params[KEEP_OPEN] or inst.id in self.graph.ran:     # previewed, between the frames it runs on
            self.graph.receives.keep(system, name, inst.id, options)
        else:
            self.graph.receives.rest(system, name, inst.id, options)


class TextureInService(SourceService):
    pass


class NdiService(SourceService):
    """NDI In: receives its source, and moves it where the source takes PTZ (ndi_ptz.py), each
    frame on air, running, holding or idle (never in a warm-up: that copy is thrown away)."""
    system = "ndi"
    options = ("bandwidth",)

    def __init__(self, graph):
        super().__init__(graph)
        self.ptz = ndi_ptz.NdiPtz()
        self._handed = False

    def _ptz(self, inst, params):
        if self.graph.on_air:
            system, name, options = self._receive(params)
            self.ptz.tick(inst, params, self.graph.receives.opened(system, name, options), self.graph.frame_time)

    def _frame(self, params):
        found = super()._frame(params)          # once a frame it runs or holds (SourceService.hold_key)
        self._ptz(self._owner(), params)
        return found

    def idle(self, inst):
        super().idle(inst)
        self._ptz(inst, self.graph.values(inst))

    def take_over(self, old):
        self.ptz, old._handed = old.ptz, True

    def release(self):
        if not self._handed:
            self.ptz.close()


class OmtService(SourceService):
    """OMT In: receives its OMT source (receives.py, OmtReceiver)."""
    system = "omt"
    options = ("bandwidth",)


class CameraService(SourceService):
    system = "camera"
    options = ("size", "fps", "decoder", "format")
    name = "device"


class TrackerService(Service):
    """A Tracker's readback, its analysis thread and its Measurements (see the docstring)."""
    watched = True
    MEASURES = (("x", BIPOLAR), ("y", BIPOLAR), ("area", UNIPOLAR), ("luminance", UNIPOLAR),
                ("spread", UNIPOLAR), ("blobs", UNIPOLAR), ("flow_x", BIPOLAR),
                ("flow_y", BIPOLAR), ("swirl", BIPOLAR))
    PLATE_TRIGGERS = ("clean_plate", "clear_plate")

    def __init__(self, graph):
        self.graph = graph
        ctx = graph.ctx
        self.readback = Readback(graph)   # its picture, small (readback.py)
        self.plate_texture = ctx.texture(graph.size, 4, dtype="f1")
        self.plate_fbo = ctx.framebuffer(color_attachments=[self.plate_texture])
        self.plated = False                     # the GPU's plate is kept
        self.previous_texture = ctx.texture(graph.size, 4, dtype="f1")
        self.previous_fbo = ctx.framebuffer(color_attachments=[self.previous_texture])
        self.has_previous = False               # the GPU keeps the frame before (the motion key)
        self._previous_y = None                 # the analysis's frame before (tracking.plate)
        self._previous_at = None                # the graph frame it was read on
        self.plate = None                       # the analysis's (tracking.plate), or None
        self._plate_read = None                 # the read (Readback.read's number) that becomes the analysis's plate
        self._plate_wanted = False              # a clean plate whose read hasn't started (both buffers waiting)
        self._fired = None                      # the plate Triggers' counts, as last seen
        self.last_frame = None                  # the last small frame mapped (BGR), for pick
        self.name = None                        # the instance name its Measurements are under
        self._openings = {}                     # its picture's sources' openings, as last seen
        self.tracker = tracking.Tracker(self._publish)

    def _publish(self, m):                      # the Tracker's thread
        name = self.name
        if name is not None:
            values = (m.cx, m.cy, m.area, m.luminance, m.spread, m.blobs, m.flow_x, m.flow_y, m.swirl)
            self.graph.measurements.publish({f"{name}/{k}": v for (k, _), v in zip(self.MEASURES, values)})

    def _offer(self, name):
        """Offer its Measurements under `name` (new names first, so a Follower never finds them
        missing; the host has usually renamed them already), then withdraw any under the old one."""
        store = self.graph.measurements
        for k, polarity in self.MEASURES:
            store.offer(f"{name}/{k}", k, polarity, group=name, owner=self)
        if self.name is not None and self.name != name:
            store.withdraw(self, [f"{self.name}/{k}" for k, _ in self.MEASURES])
        self.name = name
        if self.tracker.measured():             # nothing measured yet: nothing to publish
            self._publish(self.tracker.result())

    def uniforms(self, params, unit):
        m = self.tracker.result()
        (self.plate_texture if self.plated else self.graph.empty).use(unit)
        (self.previous_texture if self.has_previous else self.graph.empty).use(unit + 1)
        return {"track_centre": (m.cx, m.cy), "track_area": m.area, "track_luminance": m.luminance,
                "track_spread": m.spread,
                "track_threshold": m.threshold if params["auto"] else float(params["threshold"]),
                "track_plate": unit, "track_plated": int(self.plated),
                "track_previous": unit + 1, "track_has_previous": int(self.has_previous)}

    def pick(self, x, y):
        """The hue (0..1) of the last small frame at (x, y), -1..+1 with +y down, or None (no
        frame yet, or no colour there: tracking.hue_at)."""
        frame = self.last_frame
        return None if frame is None else tracking.hue_at(frame, x, y)

    def _settings(self, params, previous=None, frames=1):
        return tracking.Settings(
            key=params["key"], threshold=float(params["threshold"]), auto=bool(params["auto"]),
            invert=bool(params["invert"]), hue=float(params["hue"]), tolerance=float(params["tolerance"]),
            most=float(params["most"]), plate=self.plate, previous=previous, frames=frames, lost=params["lost"],
            dish=(float(params["dish_x"]), float(params["dish_y"]), float(params["dish_radius"])))

    def after(self, inst, params, on_air):
        if inst.name != self.name:
            self._offer(inst.name)
        counts = tuple(params[t] for t in self.PLATE_TRIGGERS)
        clean, clear = (self._fired is not None and a != b for a, b in zip(counts, self._fired or counts))
        self._fired = counts
        if clear:
            self.plated, self.plate, self._plate_read, self._plate_wanted = False, None, None, False
        if not on_air:                          # the warm-up, or an inspection: nothing to measure
            return
        frame = self.readback.take()            # mapped before the frame's draws, once the GPU was done
        if frame is not None:
            if self._plate_read is not None and self.readback.taken >= self._plate_read:
                self.plate, self._plate_read = tracking.plate(frame), None
            self.last_frame, before = frame, self._previous_y
            frames = 1 if self._previous_at is None else max(1, self.readback.taken_frame - self._previous_at)
            self._previous_y, self._previous_at = tracking.plate(frame), self.readback.taken_frame
            self.tracker.hand(frame, self._settings(params, before, frames))
        wire = self.graph.wire_texture(inst, "picture")
        openings = self.graph.openings(inst, "picture")
        if any(n > self._openings.get(iid, n) for iid, n in openings.items()):   # one opened: #186, #190
            self.graph.measurements.restart([f"{self.name}/{k}" for k, _ in self.MEASURES])
        self._openings.update(openings)
        if wire is None:
            return
        texture, kind = wire
        if clean:
            self.readback.draw(texture, kind, self.plate_fbo, 1)
            self.plated = True
        read = self.readback.read(texture, kind)    # None: both buffers still waiting for the GPU
        motion = params["key"] == "motion"
        if motion:                              # the frame before, for the next frame's pass
            self.readback.draw(texture, kind, self.previous_fbo, 1)
        self.has_previous = motion
        self._plate_wanted |= clean
        if self._plate_wanted and read is not None:
            self._plate_read, self._plate_wanted = read, False

    def release(self):
        self.tracker.stop()
        self.graph.measurements.withdraw(self)
        self.readback.release()
        for obj in (self.plate_fbo, self.plate_texture, self.previous_fbo, self.previous_texture):
            obj.release()


HALVE = """#version 330 core
uniform sampler2D source;
out vec4 halved;
void main() {       // each texel the mean of a 2x2 block of the source
    ivec2 q = ivec2(gl_FragCoord.xy) * 2;
    halved = 0.25 * (texelFetch(source, q, 0) + texelFetch(source, q + ivec2(1, 0), 0)
                     + texelFetch(source, q + ivec2(0, 1), 0) + texelFetch(source, q + ivec2(1, 1), 0));
}
"""


class FeedbackService(Service):
    MOST_DT = 0.25          # seconds: the longest step a frame takes the loop
    MOST_GAIN = math.log(2)     # Auto gain's ln(gain per second) stays within +-this: x0.5 .. x2
    FLOOR = 1e-4            # the least mean (and target) it steers by, so black isn't ln 0
    SMALL = 32              # px: the mip level it reads back is at most this on its long side

    def __init__(self, graph):
        self.graph = graph
        self.small = self.small_fbo = self.buffer = self.copy = None   # made when Auto gain first measures
        self.reset()

    def reset(self):
        self.time = None        # when its last frame ran
        self.resets = self.freezes = None   # the Triggers' counts then
        self.slot = None        # the beat (or bar) it was in
        self.frozen = False
        self.beat = None        # the master clock's beat then (feedback_beat, feedback_beats)
        self.frame, self.set = None, {}
        self.gain, self.integral = 1.0, 0.0     # Auto gain's (steer)
        self.pending, self.measured = False, None   # a read under way; the frame it measured

    def take_over(self, old):
        self.time, self.resets, self.freezes = old.time, old.resets, old.freezes
        self.slot, self.frozen, self.frame, self.set = old.slot, old.frozen, old.frame, old.set
        self.beat = old.beat
        self.gain, self.integral = old.gain, old.integral

    def steer(self, mean, target, response, dt):
        """Auto gain: move the gain on `dt` seconds toward bringing the loop's `mean` luminance to
        `target`, `response` seconds fast. The loop's ln(mean) grows by ln(gain) a second (plus
        what decay and the transform add), so ln(gain) is a PI controller's output on
        e = ln(target / mean): 2e / response + the integral of e / response^2, critically damped
        with time constant `response`. It integrates only while that doesn't push it further
        past +-MOST_GAIN, so an empty loop (as low as can be) doesn't hold the gain at its limit
        once something enters it."""
        e = math.log(max(target, self.FLOOR)) - math.log(max(mean, self.FLOOR))
        tau = max(response, 1e-3)
        integral = self.integral + e * dt / (tau * tau)
        u = 2.0 * e / tau + integral
        if abs(u) <= self.MOST_GAIN or (u > 0) != (e > 0):
            self.integral = max(-self.MOST_GAIN, min(integral, self.MOST_GAIN))
        else:
            u = 2.0 * e / tau + self.integral
        self.gain = math.exp(max(-self.MOST_GAIN, min(u, self.MOST_GAIN)))

    def _take(self):
        """The mean luminance of the loop last read back (None: none under way)."""
        if not self.pending:
            return None
        self.pending = False
        rgba = np.frombuffer(self.buffer.read(), np.float16).reshape(-1, 4).astype(np.float64)
        return float(np.mean(rgba[:, :3] @ (0.2126, 0.7152, 0.0722)))

    @staticmethod
    def _steering(params):
        return params["repeat"] == "trails" and bool(params["auto_gain"])

    def after(self, inst, params, on_air):
        """Start reading the loop back, reduced, for the next frame's steer (once a frame)."""
        g = self.graph
        if not self._steering(params) or self.frozen or self.measured == g.frame or "loop" not in inst.outputs:
            return
        source = g.drawn_texture(inst, "loop")  # as drawn: at half size (graph.Half), before it is scaled up
        w, h = max(source.width // 2, 1), max(source.height // 2, 1)
        if self.small is not None and tuple(self.small.size) != (w, h):
            self.release()                      # Half size switched: measured at the new size
        if self.small is None:                  # half the loop's size, then its mips
            ctx = g.ctx
            self.level = next(k for k in range(32) if max(w >> k, h >> k) <= self.SMALL)
            self.small = ctx.texture((w, h), 4, dtype="f2")
            self.small_fbo = ctx.framebuffer(color_attachments=[self.small])
            small = (max(w >> self.level, 1), max(h >> self.level, 1))
            self.buffer = ctx.buffer(reserve=small[0] * small[1] * 4 * 2)
            program = g.program(vertex_shader=VERTEX, fragment_shader=HALVE)
            self.copy = (program, ctx.vertex_array(program, []))
        program, vao = self.copy                # drawn, not copied: a copy clamps to 0 .. 1
        source.use(0)
        program["source"].value = 0
        self.small_fbo.use()
        vao.render(moderngl.TRIANGLES, vertices=3)
        self.small.build_mipmaps(0, self.level)
        self.small.read_into(self.buffer, level=self.level)
        self.pending, self.measured = True, g.frame

    def release(self):
        """Free what Auto gain measures with (made again when it next measures)."""
        for obj in (self.small_fbo, self.small, self.buffer, *(self.copy or ())[1:]):
            if obj is not None:
                obj.release()
        self.graph.give_back(*(self.copy or ())[:1])
        self.small = self.small_fbo = self.buffer = self.copy = None
        self.pending = False

    def uniforms(self, params, unit):
        g = self.graph
        if g.frame == self.frame:
            return self.set
        per = g.clock.beats_per_bar if params["beat_unit"] == "bar" else 1
        slot = int(np.floor(g.clock.beat / max(per, 1)))
        resets, freezes = int(params["reset"]), int(params["freeze"])
        first = self.time is None
        if not first and (freezes - self.freezes) % 2:
            self.frozen = not self.frozen
        dt = 0.0 if first else min(max(g.frame_time - self.time, 0.0), self.MOST_DT)
        reset = not first and resets != self.resets
        mean = self._take()
        if not self._steering(params) and self.small is not None:
            self.release()                      # off, or in Copies: its textures go
        if reset or not self._steering(params):
            self.gain, self.integral = 1.0, 0.0
        elif mean is not None and not self.frozen:
            self.steer(mean, float(params["target"]), float(params["response"]), dt)
        beat, beats, turns = float(g.clock.beat), 0.0, False
        if not first and not self.frozen:
            gap = g.frame_time - self.time      # a long frame moves the loop on MOST_DT, and Invert as much of its beats
            beats = min(max(beat - self.beat, 0.0), 1.0) * (dt / gap if gap > dt else 1.0)
            turns = math.floor(beat) > math.floor(self.beat)
        self.set = {"feedback_dt": float(dt), "feedback_reset": int(reset), "feedback_gain": float(self.gain),
                    "feedback_frozen": int(self.frozen), "feedback_beats": float(beats), "feedback_beat": int(turns),
                    "feedback_capture": int(first or not params["on_beat"] or slot != self.slot)}
        self.beat = beat
        self.time, self.resets, self.freezes, self.slot, self.frame = g.frame_time, resets, freezes, slot, g.frame
        return self.set


class FrameStepService(Service):
    MOST_DT = FeedbackService.MOST_DT

    def __init__(self, graph):
        self.graph = graph
        self.reset()

    def reset(self):
        self.time = None        # when its last frame ran
        self.frame, self.set = None, {}

    def take_over(self, old):
        self.time, self.frame, self.set = old.time, old.frame, old.set

    def uniforms(self, params, unit):
        g = self.graph
        if g.frame != self.frame:
            dt = 0.0 if self.time is None else min(max(g.frame_time - self.time, 0.0), self.MOST_DT)
            self.set = {"frame_dt": float(dt)}
            self.time, self.frame = g.frame_time, g.frame
        return self.set


class DelayService(Service):
    STEPS = 31              # frames the frame rate is measured over
    FPS = 60.0              # the frame rate it takes before it has measured one (live.FPS)

    def __init__(self, graph):
        self.graph = graph
        self.reset()

    def reset(self):
        self.time = None        # when its last frame ran
        self.steps = []         # the seconds its last frames stepped, the latest last
        self.freezes = None     # the Trigger's count then
        self.frozen = False
        self.frame, self.set = None, {}

    def take_over(self, old):
        self.time, self.steps, self.freezes = old.time, list(old.steps), old.freezes
        self.frozen, self.frame, self.set = old.frozen, old.frame, old.set

    def _step(self, params):
        """Move on to the graph's frame, once a frame."""
        g = self.graph
        if g.frame == self.frame:
            return
        freezes = int(params["freeze"])
        if self.time is not None:
            if (freezes - self.freezes) % 2:
                self.frozen = not self.frozen
            dt = min(g.frame_time - self.time, FeedbackService.MOST_DT)
            if dt > 0:
                self.steps = (self.steps + [dt])[-self.STEPS:]
        fps = 1.0 / float(np.median(self.steps)) if self.steps else self.FPS
        unit = params["unit"]
        per = 1.0 if unit == "frames" else fps if unit == "seconds" else fps * 60.0 / max(g.clock.bpm, 1e-3)
        self.set = {"delay_frames_per_unit": float(per), "delay_frozen": int(self.frozen)}
        self.time, self.freezes, self.frame = g.frame_time, freezes, g.frame

    def uniforms(self, params, unit):
        self._step(params)
        return self.set

    def holds_history(self, params):
        self._step(params)
        return self.frozen


class StrobeService(Service):
    still = True                # it reads the clock, but gives the pass only lit or dark: its hold_key

    def __init__(self, graph):
        self.graph = graph

    def lit(self, params):
        """Whether it is in the first `pulse_width` of its `speed` beats, counted from beat 0; always when off."""
        width = params["pulse_width"]
        if not params["on"] or width >= 1:      # (a hair below beat 0, % 1.0 rounds up to 1.0)
            return True
        return (self.graph.clock.beat / params["speed"]) % 1.0 < width

    def hold_key(self, inst):
        return self.lit(self.graph.values(inst))

    def uniforms(self, params, unit):
        return {"strobe_lit": int(self.lit(params))}


class KaleidoscopeService(Service):
    """Before the pass: the constants, and the edge mode's sampler (linear) bound to the input's
    unit, over the wire's own (nearest) filtering; after it, unbound again, so nothing else that
    reads that unit reads through it."""
    still = True

    def __init__(self, graph):
        self.graph = graph
        self.samplers = {}          # wrap -> its sampler, made when first used
        self.bound = None

    def _sampler(self, wrap):
        if wrap not in self.samplers:
            linear = (moderngl.LINEAR, moderngl.LINEAR)
            if wrap == "border":            # outside the picture: transparent black
                self.samplers[wrap] = self.graph.ctx.sampler(filter=linear, border_color=(0.0, 0.0, 0.0, 0.0))
            else:
                r = wrap == "repeat"
                self.samplers[wrap] = self.graph.ctx.sampler(filter=linear, repeat_x=r, repeat_y=r)
        return self.samplers[wrap]

    def uniforms(self, params, unit):
        self.bound = self._sampler(kaleidoscope.WRAPS[params["edge"]])
        self.bound.use(kaleidoscope.PICTURE_UNIT)
        return kaleidoscope.constants(params, self.graph.size)

    def after(self, inst, params, on_air):
        if self.bound is not None:
            self.bound.clear(kaleidoscope.PICTURE_UNIT)
            self.bound = None

    def release(self):
        for s in self.samplers.values():
            s.release()
        self.samplers = {}


class DmxInService(Service):
    """A DMX In's universes (#122): the host's DMX source (Graph.dmx: dmx.DmxIn) as one R8
    texture, 512 wide and a row per watched universe, uploaded only when its channels changed."""
    SPAN = 32               # universes a pixel map may run across, from its own (dmx_in.frag's SPAN)

    def __init__(self, graph):
        self.graph = graph
        self.texture = None
        self.version = None     # the DMX source's version uploaded
        self.uploads = 0        # textures written (tests: only when something changed)

    def uniforms(self, params, unit):
        source = self.graph.dmx()
        keys, rows, version = source.take() if source is not None else ([], None, None)
        if keys and (version != self.version or self.texture is None or self.texture.size != (512, len(keys))):
            if self.texture is None or self.texture.size != (512, len(keys)):
                if self.texture is not None:
                    self.texture.release()
                self.texture = self.graph.ctx.texture((512, len(keys)), 1, dtype="f1")
                self.texture.filter = (moderngl.NEAREST, moderngl.NEAREST)
            self.texture.write(np.ascontiguousarray(rows, np.uint8).tobytes())
            self.version = version
            self.uploads += 1
        at = {key: n for n, key in enumerate(keys)}
        protocol, universe = params["protocol"], int(params["universe"])
        rows_used = [at.get((protocol, universe + k), -1) for k in range(self.SPAN)]
        (self.texture if keys else self.graph.empty).use(unit)
        return {"dmx_rows": unit, "dmx_row": rows_used}

    def release(self):
        if self.texture is not None:
            self.texture.release()
            self.texture = None


SERVICES = {"light": LightService, "video": SendService, "ndi_out": NdiSendService, "omt_out": OmtSendService, "fullscreen": FullScreenService,
            "mapping": MappingService, "combine": CombineService, "router": RouterService, "matrix": MatrixService,
            "compositor": CompositorService,
            "viewer": ViewerService, "texture_in": TextureInService, "ndi": NdiService, "omt": OmtService, "camera": CameraService,
            "tracker": TrackerService, "dmx_in": DmxInService, "shader": ShaderService, "ffgl": FfglService,
            "milkdrop": MilkService, "media": MediaService, "key": KeyService,
            "feedback": FeedbackService, "frame_step": FrameStepService, "delay": DelayService, "strobe": StrobeService, "kaleidoscope": KaleidoscopeService,
            "ptz": PtzService, "audio_in": AudioInService, "countdown": CountdownService, "text_plus": TextPlusService}
