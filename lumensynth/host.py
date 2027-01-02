"""The headless Host: MagicLumenSynth's core and its test seam.

It owns the GL context (its own standalone one, or one it is given), the loaded patch and the
clock. The window, the OSC server and the clock sources are thin shells around it.

    with Host((1920, 1080)) as host:
        host.load_patch(patch)
        host.set_time(1.5)
        host.watch(["pattern1"])                  # run_frame runs only what is on air or watched
        host.run_frame()
        host.present()                            # the projector windows show it (after Host.lock: live.run_live)
        picture = host.read_output("pattern1")     # float32 (height, width, 4), top row first
        host.apply_control_message("/lumensynth/pattern1/spacing", [0.05])
        frame = host.sent_frame("output1")         # what an Output sends: uint8 sRGB RGBA8, at its size

Outputs (Video Out, NDI Out) send every frame run_frame() runs, through the host's senders (sends.py),
which stay open across patches that keep their names: over Spout on Windows and Syphon on
macOS, whichever platform the patch was saved on.

A patch is JSON (patch.py reads and writes the files; rig.py holds the starter rig, bundled.py the patches that ship):
    {"format": 1, "canvas": [1920, 1080], "stage_white": 5200,
     "clock": {"priority": ["pulse", "resolume", "tap"], "beats_per_bar": 4},
     "instances": [{"id": "pattern1", "module": "pattern", "version": "0.1.0", "name": "Pattern A",
                    "seed": 1, "params": {...}, "glide": {"spacing": 0.5}, "depth": {"spacing": 0.01},
                    "per_beat": ["flow"], "mods": {"spacing": {"shape": "sine", "sync": true,
                    "rate": "1 bar", "phase": 0.0, "depth": 0.25}}}],
     "wires": [{"from": ["pattern1", "picture"], "to": ["other1", "beam_a"]}]}
`version` pins the module version the patch was made with (the newest when absent); a module
that has been replaced still loads, as its replacement (manifest.RENAMED: Spout Out and Syphon
Out are Video Out), and saves as it; params are
in the manifest's real units, and missing ones take their defaults, except that a parameter
that follows the Stage white (White's temperature) follows it until the patch or a control
message sets it. `stage_white` (K) sets the host's Stage white; without it the host keeps its
own. `glide` overrides the
manifest's suggested glide times (seconds) for this instance; `depth` sets field-driven
parameters' depths; `range` narrows floats' Ranges for this instance, {"spacing": [0.01, 0.05]}
(params.Values.set_range; absent, or a float it doesn't list: the manifest's range, and nothing
is written for it); `per_beat` lists the rate parameters that are a speed per beat of the
master clock instead of per second (patches before it said "sync": {"flow": "beat"}, which
still loads; the host writes per_beat). `mods` attaches modulators (modulators.py: LFOs) to
parameters, at most one each, with their settings (format 2; older patches have none): an LFO,
or a Follower of a Measurement, {"source": "Tracker 1/x", "gain": 1, "attack": 0.02, "release":
0.3, "depth": 0.5} (format 4; older patches' mods are all LFOs). A wire
may end at a field-driven parameter instead of an input port.
`clock` is the master clock's priority order (source ids; sources it doesn't list follow,
network before local, and tap tempo is always last) and beats per bar (1-16, default 4).
`transport` is the show position's rate, loop and length (transport.py: {"rate": 1, "loop": false,
"length": 0}; absent, those defaults, and nothing is written while they hold).
`seed` (0 .. 2^31 - 1) is what the instance's shader sees as `seed`; absent, it is made from the
id. `measures_out` lists the Measurements sent out over OSC (by name; absent: none).
`measure_triggers` lists Triggers fired by a Measurement crossing a level (measure_triggers.py):
[{"measure", "target" (a Trigger's address), "args", "level", "gap"}].
`groups` (format 5) collapses instances into Groups in the node graph (groups.py): a view, so
what runs is the same; each Group's Controls also answer at /lumensynth/<group>/<control>
(and /norm, /depth, /mod/<setting>), forwarded to the inner parameter (resolve), and feedback
sends them there too. A Group naming an instance the patch hasn't loses it (groups.prune).
`canvas` (absent: the host's size) sets the canvas the patch runs at. `layout` is where
the window's panes are, in which windows (layout.py; format 3: older patches open with the
default layout; layout() and edit_layout()). `venue` is reserved for 3D mapping (#290, "Ready
for 3D"; docs/adr/0011): the patch's model of the room, in metres, which nothing reads yet. Any other
field the host keeps as it was and writes back on save (patch()), as it does
fields it doesn't know on instances and wires. A patch loaded with the clock at t runs as if it
had been running since 0 s, so the same patch and clock give the same frames.

Control messages (the OSC server passes every message it gets to apply_control_message):
    /lumensynth/<instance>/<param>         value in real units (choices: name or index;
                                           toggles: 1/0, none toggles)
    /lumensynth/<instance>/<trigger>       fire a Trigger (any argument or none; see fire); one that
                                           "takes" a float (manifest.py) sets it to its argument first
    /lumensynth/<instance>/<param>/norm    0..1 through the parameter's curve (floats, choices)
    /lumensynth/<instance>/<param>/now     the value with no glide (and no weight's ease): there on
    /lumensynth/<instance>/<param>/norm/now   the next frame, for a timeline's automation (#328);
                                           a quantized parameter still waits for its point
    /lumensynth/<instance>/<param>/glide <s>   its glide time in this patch, 0-60 s (no args: back
                                           to the module's); saved with the patch
    /lumensynth/<instance>/glide/<param> <s>   the same, as OSCQuery lists it (oscquery.py: #328)
    /lumensynth/<instance>/<param>/depth   a field-driven parameter's depth
    /lumensynth/<instance>/<param>/range <min> <max>   a float's Range in this patch (no args: back
                                           to its manifest's range); its slider and /norm cover it
    /lumensynth/<instance>/<rate>/halve    a rate parameter's ÷2 and ×2 buttons (#279): halve or
    /lumensynth/<instance>/<rate>/double   double it as set, clamped to its range (any argument or
                                           none; triggers() lists them, so MIDI learns them)
    /lumensynth/<instance>/<param>/mod/<setting>[/norm]
                                           its modulator's shape, sync, rate, scale, restart,
                                           phase, depth, min or max, or a Follower's source, gain,
                                           attack, release, depth, min or max (modulators.py),
                                           attaching one; shape "off" removes it, source "lfo"
                                           makes it an LFO; mod/start starts a once's pass
                                           (triggers() lists it while the shape is once)
    /lumensynth/<router>/program <n>       a Bus router's (bus_router.py) direct cut of input n to Program,
                                           at its quantize point
    /lumensynth/<router>/preview <n>       the input on its Preview (at once)
    /lumensynth/<router>/take              its Take (a Trigger): Program and Preview swap; with its
                                           restart_same on, the same input on both is cut to again
                                           (Graph.retaken)
    /lumensynth/<router>/take/pending      feedback only: 1 while a Take waits for its quantize point
                                           (armed), 0 once it lands; a Matrix's take too (#395)
    /lumensynth/<instance>/tally           feedback only: on_air, previewed or idle, for a
                                           controller's tally light (#396; not a Viewer's)
    /lumensynth/<instance>/<param>/label   feedback only: its label, text (#526): a Group's
                                           Control's name (also at /lumensynth/<group>/<control>/label),
                                           else a Matrix output's label; sent on a rename, a Swap,
                                           a patch load and /lumensynth/sync
    /lumensynth/<instance>/short_label <text>  its short label (short_labels.py, #581), an instance's
                                           or a Group's: the edit, a step of Undo ("" clears it,
                                           back to its name shortened); and feedback, sent on a
                                           change, a rename, a patch load and /lumensynth/sync
    /lumensynth/<router>/inputs/labels     feedback only: a Router's inputs' labels, in order
                                           (what feeds each, without the Router's Group's name)
    /lumensynth/<matrix>/<output>/loops    feedback only: the numbers of the Matrix inputs that,
                                           routed into that output, feed back (a Feedback crosspoint,
                                           counting any route, matrix.feedback's every_route), none
                                           an empty message: a layout's hold follows the wires (#660)
    /lumensynth/<router>/quantize <when>   immediate, next_beat (default) or next_bar
    /lumensynth/<group>/swap <name>        Swap (swap.py): the Group's inside becomes the library
                                           Group <name>; it keeps its id, name and the wires on its
                                           ports, so its Controls' addresses keep working (a
                                           Trigger fired with an argument; triggers() lists it)
    /lumensynth/<router>/look <n> <name>   deprecated (Looks are retired into the Group library):
                                           swap the Group feeding its input n (or a port id) for
                                           the library Group <name>, or replace the chain there
                                           with it, placed as a Group (swap.look_edits)
    /lumensynth/<router>/look/save <n> <name>   deprecated: Save chain to library, the chain on
                                           input n grouped (unless it is a Group) and saved as <name>
    /lumensynth/<mapping>/surface/<id>/corner/<1-4> <x> <y>    a Mapping's surface (mapping.py): a
    /lumensynth/<mapping>/surface/<id>/from/<1-4> <x> <y>      corner of its corner pin or input
    /lumensynth/<mapping>/surface/<id>/nudge <dx> <dy>         region (frame-relative, +y down;
                                           feedback sends the corners), or the whole pin moved
                                           by output px; one live edit each, in place
    /lumensynth/<mapping>/surface/<id>/bend <l> <r> <t> <b>    its mesh bent for a curved screen:
                                           each edge's bow, a share of the pin (#307)
    /lumensynth/<mapping>/mask/<id>/point/<n> <x> <y>   a Mapping's mask point (output space,
    /lumensynth/<mapping>/mask/<id>/enabled <0|1>       its handles move with it), or the mask
                                           on or off; feedback sends both
    /lumensynth/<mapping>/keystone/<1-4> <x> <y>   a corner of a Mapping's keystone frame: every
    /lumensynth/<mapping>/keystone/reset           surface and mask moves with it (#305; feedback
                                           sends the frame); reset puts the frame back on the
                                           output's corners, moving nothing
    /lumensynth/<mapping>/mapping/save <name>   save its calibration as a mapping file (.lsmap)
    /lumensynth/<mapping>/mapping/load <name>   load one onto it (one live edit, one undo step)
    /lumensynth/<tracker>/pick <x> <y>     set a Tracker's hue to the dye's at that point of its
                                           picture (-1..+1, +y down; a Viewer pane showing it
                                           sends this when clicked); a Key's key colour to the
                                           colour there, and its screen to picked
    /lumensynth/tap                        a tap on tap tempo (the host's own Trigger; it
                                           counts when it arrives, not at the next frame); while
                                           Ableton Link leads, the tapped tempo goes to its peers;
                                           feedback sends /lumensynth/bpm, the master tempo as
                                           text ("120.0"), for a Tap button's label
    /lumensynth/halve_tempo                tap tempo's ÷2 and ×2 (Triggers): the master tempo
    /lumensynth/double_tempo               halved or doubled, the beat carrying on; while Link
                                           leads, its peers take it (MasterClock.scale_tempo)
    /lumensynth/resync                     Pulse's Resync (a Trigger): the beat nearest now
                                           starts a bar (MasterClock.resync; kept while Link leads)
                                           Tap, ÷2, ×2 and Resync also go to Pulse's OSC input
                                           when File > Settings > Pulse says (pulse_out.py, #532);
                                           sent there, Link's peers aren't given the tempo: Pulse
                                           moves the session itself
    /lumensynth/tempo_up                   one BPM up and down (Triggers, #903), as ×2 and ÷2:
    /lumensynth/tempo_down                 while Link leads, its peers take it; Pulse has no such
                                           press, so it isn't told
    /lumensynth/beats_per_bar <n>          1-16
    /lumensynth/quantize <when>            the global Quantize (#903): immediate, next_beat (the
                                           default) or next_bar, where a module whose own Quantize
                                           is "global" lands; saved in the patch's "clock".
                                           Feedback also sends /lumensynth/quantize/label: Now, Beat, Bar
    /lumensynth/clock_source               feedback only: the source leading the master clock, by name
    /lumensynth/restart_on_bar <1|0>       modulators restart on the bar (those whose restart is
                                           "clock", the default; modulators.py), saved in the
                                           patch's "clock" as "restart_on_bar"
    /lumensynth/clock_priority <id> ...    the clock sources' priority order
    /lumensynth/link <1|0>                 Ableton Link on or off (link_clock.py), kept in the
                                           settings folder
    /lumensynth/frame_rate <60|50|30|25|auto>   the frame rate (File > Settings; live.RATES,
                                           live.AUTO), kept in the settings folder; feedback also
                                           sends /lumensynth/fps, a readout ("60 / 60 fps  6 ms")
    /lumensynth/resolume_address <host>    Resolume's OSC input, where the status check asks
    /lumensynth/resolume_port <n>          for its tempo (osc_clock.py; 127.0.0.1:7000)
    /lumensynth/resolume_listen_port <n>   Resolume's OSC output port, where its answers come
                                           (default 3335)
    /lumensynth/stage_white <K>            the Stage white, 1800-10000 K
    /lumensynth/saved_color/<1-8> <colour>   one of the patch's saved colours (saved_colours.py),
                                           "#rrggbb" or red, green and blue, 0 to 1
    /lumensynth/canvas <w> <h>             run the patch at that canvas, 1 to max_canvas px a side
                                           (canvas_size): kept in the patch
    /lumensynth/transport/play, /pause, /stop   the show position (transport.py): play, pause, or
                                           pause at 0 s (Triggers); a Media with follow on plays
                                           where it says
    /lumensynth/transport/playing <1|0>    play or pause
    /lumensynth/transport/locate <s>       jump there (also .../position <s>, as feedback sends it)
    /lumensynth/transport/rate <x>         show seconds a second, -4..4
    /lumensynth/transport/loop <1|0>, /length <s>   at its length (0: open-ended) go back to 0 s
    /lumensynth/cues/go, /back, /reset     the cue list (cues.py): start the next cue or the one before
                                           (Triggers), or have the next Go start the first
    /lumensynth/cues/start <id>            start the cue with that id, wherever it is in the list (what
                                           a cue's MIDI button learns)
    /lumensynth/cues/goto <n>              start cue n, 1 the first; feedback sends the running one at
                                           /lumensynth/cues/current and the next at /next, 0: none
    /lumensynth/fullscreen/toggle          every projector that's on, off: Full Screens and
                                           projector windows; with none on, the ones it switched
                                           off back on (Ctrl+Shift+D, as Resolume's "disable
                                           outputs")
    /lumensynth/blackout [<1|0>]           the master Blackout (blackout.py, #433): every Output
                                           fades to black over File > Settings' beats of the
                                           master clock (0: a cut), or back; no argument toggles
                                           (Ctrl+Shift+B). Never kept in the patch; feedback
                                           sends where it is going, 1 on
    /lumensynth/measure/trigger/add <name> <Trigger's address> [<args>...]
                                           fire that Trigger when the Measurement crosses a level
                                           (measure_triggers.py); .../set <index> <level> <gap>
                                           [<falls 1|0>], .../remove <index> (index: measures()'s
                                           "triggers")
    /lumensynth/measure/send <name> <1|0>  send a Measurement out over OSC, or stop; feedback
                                           then sends /lumensynth/measure/<name> <value>, at its
                                           capped rate (measure_address: spaces become _)
    /lumensynth/patch/load <path>          open a patch file (as open_patch); from a thread other
                                           than the one that made the host, at the next frame
    /lumensynth/<instance>/preset/save <name>    save the instance's values as a Preset of its
                                                 module (presets.py), replacing one of that name
    /lumensynth/<instance>/preset/recall <name>  recall a Preset of its module onto it
    /lumensynth/<instance>/<param>/reset   put the parameter back to its value in the patch as last
                                           opened or saved (the show's home; not its module's
                                           default); a Group's Control's address resets its
                                           parameter (#652)
    /lumensynth/<instance>/reset           every parameter of the instance back so; a Group's
                                           address resets its members'. Each reset is one step
                                           of Undo, glides and waits for its quantize as a hand
                                           move does, and leaves a Matrix's crosspoints and Use
                                           take as they are (route them); a 0 (a button's release)
                                           does nothing. One of a parameter called reset (Feedback's
                                           Trigger) is that parameter's. An instance added since
                                           the patch was saved has nothing to go back to: unchanged
    /lumensynth/<instance>/copy_to <other>     Copy to… (instance_values.py, #144): the other instance,
    /lumensynth/<instance>/swap_with <other>   of the same module, takes its values, field depths,
                                           per-beat rates and modulators (never wires or names), or
                                           the two swap them
    /lumensynth/<instance>/defaults        Reset to defaults: as a new one of its module starts, its
                                           Ranges and glide times its module's too (not /reset: the
                                           patch as saved). Each is one step of Undo,
                                           gliding and waiting for its quantize as a hand move does;
                                           a 0 to /defaults (a button's release) does nothing
    /lumensynth/instance/add <module> [<id>]   live edits (edits.py, apply_edits): compiled off
    /lumensynth/instance/remove <id>           air and swapped in on a frame boundary; from
    /lumensynth/instance/rename <id> <new id>  another thread, checked at once and applied at
    /lumensynth/wire/add <from> <output> <to> <input>   the next frame (rename is in place)
    /lumensynth/wire/remove <to> <input>
    /lumensynth/undo, /lumensynth/redo     the node graph's Undo and Redo (graph_history.py):
                                           Triggers, so MIDI learn takes them
The node graph pane (node_graph.py) edits through apply_edits too: an instance dropped on a wire
(insert_instance: main input to main output) and a box moved (place: the instance's "position",
kept in the patch; nothing compiles for it).
Every other message is offered to the clock sources first (Pulse's /beat and so on).
Triggers (one-shot actions, not values: triggers() lists them) land on the next frame, or wait
for the next beat or bar of the master clock as their module's manifest says (quantize); those
waiting for the same point land in the order they were fired, and trigger_listeners hear each.
A parameter whose manifest gives it a quantize (a Router's program) changes the same way, in
order with them, and a Trigger that swaps two parameters (a Router's Take) swaps them as it lands.
A Router's inputs grow with its wires (inputs(): up to the highest wired, plus one spare), so a
patch needs no more than its wires to reopen with the same inputs.
A Matrix router's (matrix.py) inputs and outputs grow the same way; each output is a quantized
parameter, /lumensynth/<matrix>/output<n> <input n> (0: nothing), and matrix() is its grid.
With its use_take on, those changes are held until its take Trigger lands, and land with it.
A Feedback crosspoint (matrix.feedback: the input would feed back into itself) is refused unless
confirmed, "confirm" after its value: /lumensynth/<matrix>/output4 26 confirm. A Salvo's load isn't asked.
    /lumensynth/<matrix>/salvo/save <name>     save a Salvo (matrix.py): what is held for Take,
                                               else every output's routing; kept in the patch
    /lumensynth/<matrix>/salvo/load <name>     held for Take with use_take on, else applied now
    /lumensynth/<matrix>/salvo/remove <name>
    /lumensynth/<matrix>/salvo/loaded <name>   feedback only: the Salvo loaded last ("" none
                                               since the patch opened), for a controller's light
    /lumensynth/<matrix>/label/<output> <text> name an output (matrix.py's labels): the label edit,
                                               a step of Undo; 1 to matrix.MAX_LABEL characters
    /lumensynth/<matrix>/filter/<output> <n> <1|0>  check (1) or uncheck (0) input n in the output's
                                               Filter (matrix.py, #640): an unchecked one isn't offered,
                                               and is refused there, though one it shows already stays
    /lumensynth/<matrix>/filter/clear          check every input for every output again
    /lumensynth/<matrix>/<output>/offered <n> ...  feedback only: the inputs the output offers, in
                                               order: all with no Filter, else its checked, wired ones
    /lumensynth/<matrix>/<output>/filtered <n> ...  feedback only: the inputs its Filter unchecks
    /lumensynth/<matrix>/filterset/save <name> keep the whole Filter as a Filter set, in the patch
    /lumensynth/<matrix>/filterset/load <name> make the Filter that set's
    /lumensynth/<matrix>/filterset/remove <name>
    /lumensynth/<matrix>/filterset/loaded <name>  feedback only: the Filter set loaded last ("" none)
A PTZ's (ptz.py) profile and Learn:
    /lumensynth/<ptz>/ptz/learn sweep|cancel   the automatic sweep (ptz_learn.py)
    /lumensynth/<ptz>/ptz/mark left|right|down|up|wide|tele    jog and mark: the camera is at that end
    /lumensynth/<ptz>/ptz/edit <field> <low> <high>  pan, tilt, zoom, focus (raw), pan_degrees, tilt_degrees
    /lumensynth/<ptz>/ptz/save [<name>]        keep its profile in settings (as <name>: it then uses it)
    /lumensynth/<ptz>/ptz/use patch|settings   a patch's copy that differs from settings': keep which
    /lumensynth/<ptz>/ptz/degrees pan|tilt <degrees>   set pan or tilt in degrees
A Compositor's (compositor.py) layers grow the same way, each with its opacity<n> and mode<n>;
its z order is kept in the patch and set in place (nothing compiles):
    /lumensynth/<compositor>/order <n> <n> ...  its layers' numbers, bottom first
New instances added by a live edit without a name get a readable one ("Matrix 2": edits.readable).
A Trigger with a fade (an Auto, such as the Mixer's) fades a float over beats as it lands; a
control message setting that float stops the fade (fades.py).
Only what is on air or watched runs (on_air.py): an instance whose picture reaches an Output, an
instance the window shows (watch) or a Router's selected Program or Preview input. The rest is
idle and does no GPU work, while its glides, rates and modulators move on; status()["ran"] says
what ran, and status()["on_air"] which of it was on air.
A Viewer (viewers.py) shows its wire, the last Preview (the last Router Preview change, or the
instance last clicked: choose_preview) or what is wired into an Output it follows (#401: its wire
again when that Output is gone); viewers() says what each shows. A Viewer in watch (a
shown one) runs what it shows; an unshown one keeps nothing running.
Measurements (measurements.py) are numbers inputs keep up to date on threads of their own, in
the host's `measurements` store: set_time takes one snapshot a frame, which every Follower sees.
measures() lists them for the page. Renaming an instance (its display name) moves the Followers
of its Measurements, "<name>/<what>", to the new name.
MIDI controllers reach the same paths through midi_map (midimap.py): a learned CC sets a
parameter's /norm, a learned note or button fires a Trigger or sets one value (a Router's
input buttons), and the host sends their LEDs and rings back their state (feedback, #73).
Addresses are matched ignoring case (Magic Moire Studio's OSC lowercases them too). Values out
of range clamp; an address or value the host doesn't know changes nothing and is logged.
"""
import collections
import contextlib
import copy
import dataclasses
import logging
import math
import os
import re
import secrets
import threading
import time
import weakref
import zlib
from pathlib import Path
from typing import NamedTuple

import moderngl
import numpy as np

from . import background as background_module
from . import blackout as blackout_module
from . import bus_router
from . import canvas_wizard as canvas_wizard_module
from . import combine as combine_module
from . import compositor as compositor_module
from . import controller_flag
from . import controller_layout
from . import cue_deck
from . import cues as cues_module
from . import edit_lock
from . import edit_room
from . import edits as edits_module
from . import ffgl
from . import ffgl_host
from . import ffgl_sources
from . import graph_history
from . import group_library as group_library_module
from . import groups as groups_module
from . import instance_values
from . import layout as layout_module
from . import looks as looks_module
from . import mapping as mapping_module
from . import matrix as matrix_module
from . import measure_triggers as measure_triggers_module
from . import missing as missing_module
from . import narrowed_ranges as narrowed_ranges_module
from . import new_output
from . import node_graph
from . import old_names
from . import outputs_undo
from . import patch as patch_file
from . import perform as perform_module
from . import performance_marks
from . import projector_list as projector_list_module
from . import quality as quality_module
from . import rig
from . import routers
from . import saved_colours as saved_colours_module
from . import scan as scan_module
from . import scanner as scanner_module
from . import settings as settings_module
from . import shader_delete
from . import shader_folders
from . import shader_host
from . import shader_import
from . import shader_sort
from . import shader_sources
from . import short_labels
from . import swap as swap_module
from . import transport as transport_module
from .bus_router import is_bus_router
from .clock import QUANTIZE
from .clock import SOURCE_NAMES as CLOCK_NAMES
from .clock import MasterClock
from .fades import Fades
from .frame_log import NO_FRAME
from .frame_log import VALUES
from .frame_log import FrameState
from .frame_log import no_mark
from .gl_pool import Pool
from .gl_pool import texture_bytes
from .graph import STAGE_WHITE
from .graph import Graph
from .graph import Instance
from .graph import pass_sources
from .graph import target_shapes
from .graph import vertex_source
from .group_library import GroupLibrary
from .history import GB
from .link_clock import LinkSource
from .link_clock import open_session
from .manifest import GLOBAL_QUANTIZE
from .manifest import MODULES_DIR
from .manifest import ManifestError
from .manifest import NewerModule
from .manifest import Registry
from .measurements import Measurements
from .media_host import MAX_STEP
from .messages import PREFIX
from .messages import ControlMonitor
from .messages import IgnoredLog
from .messages import address_key
from .messages import first_number
from .messages import whole
from .midimap import MidiMap
from .modulators import CONTROLS as MOD_SETTINGS
from .modulators import NORM_SETTINGS
from .modulators import ONCE
from .modulators import START as MOD_START
from .osc_clock import PulseSource
from .osc_clock import ResolumePoll
from .osc_clock import ResolumeSource
from .params import SCALES
from .params import Values
from .params import colour_of
from .params import to_norm
from .patch import PATCH_FORMAT
from .plain_copy import plain_copy
from .presets import Presets
from .programs import Programs
from .ptz import ProfileStore
from .ptz import PtzService
from .pulse_out import PulseOut
from .receives import Receives
from .receives import list_sources
from .receives import open_receiver
from .sends import Sends
from .sends import open_sender
from .services import VERTEX
from .services import CombineService
from .services import MappingService
from .store import read_json
from .store import write_json
from .viewers import LastPreview
from .viewers import follow_rename
from .viewers import followed
from .viewers import is_viewer
from .viewers import lost
from .viewers import shows

STAGE_WHITE_RANGE = (1800.0, 10000.0)       # K
PATCH_FIELDS = ("format", "canvas", "stage_white", "clock", "transport", "instances", "wires", "measures_out",
                "measure_triggers", "shaders", "ffgl", saved_colours_module.FIELD)    # what load_patch reads
INSTANCE_FIELDS = ("id", "module", "version", "name", "seed", "params", "glide", "depth", "range", "per_beat",
                   "mods", "sync")              # sync: per_beat's old form, read and not written back
BEAT_EPSILON = 1e-9                  # a Trigger's beat counts as reached this close to it
CUT_AGAIN = 0                        # "the input it had" of a Take that cuts to the same input again: no input is 0
SEEDS = 2 ** 31                      # a seed is 0 .. SEEDS - 1 (a GLSL int)
INSTANCE_ID = re.compile(r"^[a-z][a-z0-9_]*$")      # lowercase: OSC addresses are matched so
HOST_IDS = ("transport", cues_module.ID, saved_colours_module.ID, saved_colours_module.OLD_ID)       # ids whose addresses the host takes first (/lumensynth/transport/...)
FRAMES_STALE = 0.5                   # s: frames count as running if one started this recently (at_next_frame)


class _Precompiled:
    """Holds a library Group's programs (Host.precompile; programs.py's holder)."""

    def __init__(self, name):
        self.name = name


class _Job:
    """Work another thread hands the next frame (Host.at_next_frame)."""

    def __init__(self, fn):
        self.fn, self.done, self.taken = fn, threading.Event(), False
        self.result = self.error = None

    def run(self):
        try:
            self.result = self.fn()
        except Exception as e:      # handed back to the thread that asked
            self.error = e
        self.done.set()


class ControlReading(NamedTuple):
    """What a control address reaches, read under the lock (Host.control_readings)."""
    trigger_args: list | None   # a Trigger's arguments (Host.triggers' "args", [] for most); None: not a Trigger
    type: str | None            # its parameter's type (Host.resolve's); None: no parameter has the address
    suffix: str                 # Host.resolve's suffix ("", "norm", "mod/depth", ...)
    value: object               # the parameter's set value (real units), None without one
    norm: float | None          # where it is set as its /norm reads it (a float or choice, or a modulator
                                #   setting at "mod/<setting>"); None for others, or a modulator it hasn't


log = logging.getLogger("lumensynth.control")


def _crosspoint(inst, p):
    """Whether p is one of a Matrix instance's crosspoints (its output<n>)."""
    return p.port is not None and p.port[0] == matrix_module.CROSSPOINT and matrix_module.is_matrix(inst)


def _routes(inst, p):
    """Whether a reset leaves p alone as routing a Matrix: a crosspoint, or its use_take (#652)."""
    return _crosspoint(inst, p) or (p.id == matrix_module.USE_TAKE and matrix_module.is_matrix(inst))


def _shapes(inst, p):
    """Whether setting p changes more than values: a Matrix's use_take (its Take is on a layout only
    while it is on), or a choice of when Triggers land (the list of them says when)."""
    return ((p.id == matrix_module.USE_TAKE and matrix_module.is_matrix(inst))
            or p.type == "choice" and any(q.quantize == p.id for q in inst.manifest.parameters))


def _confirm(arg):
    """Whether a control message's argument is a crosspoint set's "confirm" (any case)."""
    return isinstance(arg, str) and arg.lower() == matrix_module.CONFIRM

NOT_A_VALUE = "not a value it takes"
MOVES = "a clock's"         # a beat or a tempo a clock source took: what each frame reads, and no patch keeps
LEFT_OUT = "the Matrix's Filter leaves it out of that output"
UNCONFIRMED = ("it feeds back into itself (one frame behind): confirm it, "
               "\"" + matrix_module.CONFIRM + "\" after the value")
NOW_SUFFIXES = ("now", "norm/now")              # a value with no glide (#328)
NORM_SUFFIXES = ("norm", "norm/now")            # a value as 0..1 through its curve
VALUE_SUFFIXES = ("",) + NOW_SUFFIXES + NORM_SUFFIXES   # those that set a parameter's value
BREATHE_MOST = 0.05                             # seconds a long listing waits at most for a frame to take the lock (Host.breathe)
FEEDBACK_KEPT = 50000                           # parameters' controls() entries kept (Host._param_feedback) at most
PARAM_ADDRESS = PREFIX + "/{instance}/{param}"  # an instance's parameter
NAME_SUFFIX = "/name"                           # /lumensynth/<instance>/name <text>: its display name
TAP = PREFIX + "/tap"                           # host-level addresses: two parts, so they never
BEATS_PER_BAR = PREFIX + "/beats_per_bar"       # clash with /lumensynth/<instance>/<param>
HALVE_TEMPO = PREFIX + "/halve_tempo"           # tap tempo's ÷2, ×2 and Pulse's Resync (#532)
DOUBLE_TEMPO = PREFIX + "/double_tempo"
RESYNC = PREFIX + "/resync"
TEMPO_UP = PREFIX + "/tempo_up"                 # one BPM up, and down (#903)
TEMPO_DOWN = PREFIX + "/tempo_down"
TEMPO_STEPS = {TEMPO_UP: 1.0, TEMPO_DOWN: -1.0}
TEMPO_TRIGGERS = {TAP: "tap", HALVE_TEMPO: "half", DOUBLE_TEMPO: "double", RESYNC: "resync"}   # pulse_out.ACTIONS
TEMPO_NAMES = {TAP: "tap", HALVE_TEMPO: "tempo ÷2", DOUBLE_TEMPO: "tempo ×2", RESYNC: "resync",
               TEMPO_UP: "tempo +1", TEMPO_DOWN: "tempo −1"}   # as Triggers list them
QUANTIZE_ADDRESS = PREFIX + "/quantize"         # the global Quantize (#903)
CLOCK_SOURCE = PREFIX + "/clock_source"         # feedback only: the master clock's leader, by name
QUANTIZE_SHORT = {"immediate": "Now", "next_beat": "Beat", "next_bar": "Bar"}    # its /label, as a controller's button shows it
QUANTIZE_BEFORE = {"router": "next_beat", "matrix": "next_beat", "mixer": "immediate"}   # the defaults before "global" (_quantize_as_saved)
RESTART_ON_BAR = PREFIX + "/restart_on_bar"     # modulators restart on the bar (#529)
CLOCK_PRIORITY = PREFIX + "/clock_priority"
ROUTER_INPUTS = PREFIX + "/{instance}/inputs"     # feedback only: how many inputs a Router offers
ROUTER_LABELS = ROUTER_INPUTS + "/labels"       # feedback only: its inputs' labels, in order (#526)
LABEL = "/label"                                # feedback only, after a parameter's address: its label (#526)
LOOPS = "/loops"                                # feedback only, after a Matrix crosspoint's: its Feedback inputs (#660)
SHORT_LABEL = PREFIX + "/{instance}" + short_labels.SUFFIX     # an instance's or Group's short label (#581)
PENDING = "/pending"                            # feedback only, after a Take's address: 1 while it waits
TALLY_ADDRESS = PREFIX + "/{instance}/tally"    # feedback only: "on_air", "previewed" or "idle" (#396)
TALLY = ("on_air", "previewed", "idle")
LINK_ADDRESS = PREFIX + "/link"                 # Ableton Link on (1) or off (0)
LINK_FILE = "link.json"                         # the settings folder's: {"enabled": bool}
FRAME_RATE_ADDRESS = PREFIX + "/frame_rate"     # 60, 50, 30, 25 or auto (settings.check_frame_rate)
FPS_ADDRESS = PREFIX + "/fps"                   # feedback only: the frame rate readout (fps_readout)
BPM_ADDRESS = PREFIX + "/bpm"                   # feedback only: the master tempo, as text ("120.0")
RESOLUME_ADDRESS = PREFIX + "/resolume_address"
RESOLUME_PORT = PREFIX + "/resolume_port"
RESOLUME_LISTEN_PORT = PREFIX + "/resolume_listen_port"
STAGE_WHITE_ADDRESS = PREFIX + "/stage_white"
CANVAS_ADDRESS = PREFIX + "/canvas"             # <width> <height>: the patch runs at that canvas
MAX_CANVAS = 8192                               # px a side a canvas may be, where no card is known (card_limit)
FULL_SCREEN_TOGGLE = PREFIX + "/fullscreen/toggle"  # every projector off; again: back on (Ctrl+Shift+D)
BLACKOUT_ADDRESS = PREFIX + "/blackout"         # [<1|0>]: every Output to black and back (Ctrl+Shift+B)
UNDO_ADDRESS = PREFIX + "/undo"                 # the node graph's Undo and Redo (graph_history.py):
REDO_ADDRESS = PREFIX + "/redo"                 # Triggers, so MIDI learn takes them
MEASURE_SEND = PREFIX + "/measure/send"         # <name> <1|0>: send a Measurement out over OSC
MEASURE_ADDRESS = PREFIX + "/measure/"          # feedback only: + the Measurement's name (measure_address)
MEASURE_TRIGGER = PREFIX + "/measure/trigger/"  # add, set, remove: Triggers from Measurements
NOT_IN_OSC = re.compile(r"[ #*,?\[\]{}]")       # characters an OSC address can't hold
PATCH_LOAD = PREFIX + "/patch/load"             # three parts, matched before instances' parameters
PRESET_ADDRESS = PREFIX + "/{instance}/preset/{action}"    # action: save or recall; matched before
PRESET_ACTIONS = ("save", "recall")                        # instances' parameters
RESET = "reset"                     # /lumensynth/<instance>[/<param>]/reset: back to the patch as saved (#652)
RESET_SUFFIX = "/" + RESET
FOLLOWS = None                      # a reset's value for a parameter that follows a host-wide one (the Stage white)
SALVO_ADDRESS = PREFIX + "/{instance}/salvo/{action}"     # a Matrix's Salvos (matrix.py)
SALVO_ACTIONS = ("save", "load", "remove")
SALVO_LOADED = PREFIX + "/{instance}/salvo/loaded"        # feedback only: the Salvo loaded last
LABEL_ADDRESS = PREFIX + "/{instance}/label/{output}"     # a Matrix output's label (matrix.py)
FILTER_ADDRESS = PREFIX + "/{instance}/filter/{output}"   # a Matrix output's Filter: <input> <1|0> (#640)
FILTER_CLEAR = "clear"                                    # .../filter/clear: every input checked again
OFFERED = "/offered"                                      # feedback only, after a crosspoint's: the inputs it offers (#941)
FILTERED = "/filtered"                                    # and those its Filter unchecks, for layouts made before /offered
FILTER_SET_ADDRESS = PREFIX + "/{instance}/filterset/{action}"   # a Matrix's Filter sets
FILTER_SET_LOADED = PREFIX + "/{instance}/filterset/loaded"     # feedback only: the one loaded last
PTZ_ADDRESS = PREFIX + "/{instance}/ptz/{action}"           # a PTZ's profile and Learn (ptz.py)
PTZ_ACTIONS = ("learn", "mark", "edit", "save", "use", "degrees")
LOOK = "look"                       # /lumensynth/<router>/look[/save] <input> <name>: the deprecated alias (swap.py)
LOOK_ADDRESS = PREFIX + "/{instance}/" + LOOK
SWAP_ADDRESS = PREFIX + "/{instance}/swap"      # /lumensynth/<group>/swap <name> (swap.py)
COPY_TO_ADDRESS = PREFIX + "/{instance}/" + instance_values.COPY_TO       # <other instance> (#144)
SWAP_WITH_ADDRESS = PREFIX + "/{instance}/" + instance_values.SWAP_WITH   # <other instance>
DEFAULTS_ADDRESS = PREFIX + "/{instance}/" + instance_values.DEFAULTS     # Reset to defaults
PICK = "pick"                       # /lumensynth/<tracker or key>/pick <x> <y>: its hue (a Key's colour) there
PICK_ADDRESS = PREFIX + "/{instance}/" + PICK
SURFACE_ADDRESS = PREFIX + "/{instance}/surface/{surface}/{which}/{n}"   # a Mapping's corner (feedback too)
MASK_ADDRESS = PREFIX + "/{instance}/mask/{mask}/point/{n}"           # a Mapping's mask point (feedback too)
MASK_ENABLED_ADDRESS = PREFIX + "/{instance}/mask/{mask}/enabled"      # and its on/off
KEYSTONE_ADDRESS = PREFIX + "/{instance}/keystone/{n}"                 # a Mapping's keystone corner (feedback too)
WHICH_ADDRESS = {"corner": "to", "from": "from"}    # the address's word -> the surface's field
MESH_ADDRESS = PREFIX + "/{instance}/surface/{surface}/mesh/{row}/{col}"   # a mesh point, on the output (feedback too)


def _measure_trigger(raw):
    """A patch's measure_triggers entry as the host keeps it, or None if it isn't one (logged)."""
    try:
        m = {"measure": str(raw["measure"]), "target": str(raw["target"]), "args": list(raw.get("args", [])),
             "level": float(raw["level"]), "gap": float(raw.get("gap", measure_triggers_module.GAP))}
        if raw.get("falls"):
            m["falls"] = True
    except (KeyError, TypeError, ValueError, AttributeError):
        log.warning("ignored a measure_triggers entry that isn't one: %r", raw)
        return None
    return m


def measure_address(name):
    """Where a Measurement goes out over OSC: "Tracker 1/x" -> /lumensynth/measure/Tracker_1/x
    (a space, and the other characters an OSC address can't hold, become _)."""
    return MEASURE_ADDRESS + NOT_IN_OSC.sub("_", name)

gpu_log = logging.getLogger("lumensynth.gpu")

# GL renderers that aren't a discrete GPU: integrated ones (Intel's, except the Arc cards, named
# by a model such as A770 or B580M, where the integrated Arc is "Arc Graphics" or "Arc 140V";
# AMD APUs, named "... Graphics" without "RX"), and software ones. Apple Silicon has one GPU,
# so it is never warned about.
_NOT_DISCRETE = re.compile(r"^(?!.*\barc\S*\s+[ab]\d{3}).*intel|llvmpipe|softpipe|swiftshader|software"
                           r"|gdi generic|basic render|^(?!.*\brx\b).*radeon.*graphics", re.IGNORECASE)


def gpu_warning(renderer):
    """Why the host shouldn't draw on `renderer` (a GL_RENDERER string), or None."""
    if not _NOT_DISCRETE.search(renderer):
        return None
    return (f"drawing on {renderer}, not the discrete GPU: frames may drop. Switch MagicLumenSynth to the "
            "discrete GPU (Windows: Settings > Display > Graphics, High performance)")


def _canvas(size):
    try:
        w, h = (int(v) for v in size)
    except (TypeError, ValueError):
        raise ManifestError(f"a patch's canvas is [width, height] in px, not {size!r}") from None
    if w < 1 or h < 1:
        raise ManifestError(f"a patch's canvas is [width, height] in px, not {size!r}")
    return w, h


def card_limit(ctx):
    """The most px a side of a texture on the card `ctx` draws with: the most a canvas may be."""
    return int(ctx.info.get("GL_MAX_TEXTURE_SIZE", MAX_CANVAS))     # (MAX_CANVAS: it doesn't say)


def _mib(n):
    """`n` bytes, as the canvas dialog says them: whole MiB from 10."""
    mib = n / (1 << 20)
    return f"{mib:.0f} MiB" if mib >= 10 else f"{mib:.1f} MiB"


def canvas_size(width, height, most=MAX_CANVAS):
    """A canvas the page, OSC or the HTTP API asked for, as (width, height): whole pixels, 1 to
    `most` a side (the running host's: Host.max_canvas), each an int, a whole float or its text
    ("5000", as a form or an OSCQuery client sends it). ValueError says why one isn't."""
    def side(arg):
        v = arg
        if isinstance(v, str):
            try:
                v = float(v.strip())
            except ValueError:
                v = None
        n = whole(v)
        if n is None:
            raise ValueError(f"a canvas is whole pixels, not {arg!r}")
        return n
    w, h = side(width), side(height)
    if not (1 <= w <= most and 1 <= h <= most):
        raise ValueError(f"a canvas is 1 to {most} px a side, not {w} × {h}")
    return w, h


def _per_beat(raw):
    """An instance's rate parameters that run per beat: "per_beat": [ids], or the older
    "sync": {id: "beat"}."""
    if "per_beat" in raw:
        return raw["per_beat"]
    return [k for k, v in (raw.get("sync") or {}).items() if v == "beat"]


def _kept(raw, m):
    """What a patch instance of an FFGL plugin's module holds for parameters the module doesn't
    have (a placeholder has none; another version of the plugin may lack some): kept as it is,
    so saving the patch keeps it ({"params": {...}, "glide": ..., "depth": ..., "range": ...,
    "mods": ..., "per_beat": [...]})."""
    out = {}
    for key in ("params", "glide", "depth", "range", "mods"):
        d = raw.get(key)
        if isinstance(d, dict):
            unknown = {k: copy.deepcopy(v) for k, v in d.items() if m.parameter(k) is None}
            if unknown:
                out[key] = unknown
    per_beat = [k for k in (_per_beat(raw) or ()) if isinstance(k, str) and m.parameter(k) is None]
    if per_beat:
        out["per_beat"] = per_beat
    return out


def _seed(seed, iid):
    """An instance's seed: the patch's, else one made from its id (so a patch without seeds
    still gives the same frames every time)."""
    if seed is None:
        return zlib.crc32(iid.encode()) % SEEDS
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < SEEDS:
        raise ManifestError(f"instance {iid}'s seed must be a whole number 0 .. {SEEDS - 1}, not {seed!r}")
    return seed


def _quantize_as_saved(patch):
    """A patch from before the global Quantize (its "clock" has none, #903) keeps landing as it did:
    a module that left its Quantize out gets the default of then (QUANTIZE_BEFORE), in place."""
    clock = patch.get("clock")
    if isinstance(clock, dict) and "quantize" in clock:
        return
    for raw in patch["instances"]:
        if isinstance(raw, dict) and raw.get("module") in QUANTIZE_BEFORE and isinstance(raw.get("params") or {}, dict):
            raw["params"] = {"quantize": QUANTIZE_BEFORE[raw["module"]], **(raw.get("params") or {})}


def _placeholder(m):
    """Whether module m stands in for one the host can't supply: an FFGL plugin that isn't
    installed (ffgl_sources.placeholder) or any other (missing.py)."""
    return isinstance(m.plugin, ffgl.Missing) or m.missing is not None


def _wired(patch):
    """({instance id: its input ports wired}, {instance id: its output ports wired}) of a patch:
    what growing rows (a Router's inputs, a Matrix's outputs) grow to (Manifest.grown). An output
    held on a Group (groups.py) counts as wired."""
    ins, outs = {}, {}
    for wire in patch.get("wires", []):
        for end, found in (("to", ins), ("from", outs)):
            port = wire.get(end) if isinstance(wire, dict) else None
            if isinstance(port, (list, tuple)) and len(port) == 2 and isinstance(port[1], str):
                found.setdefault(port[0], {})[port[1]] = None     # in the patch's order
    for iid, output in (s for g in groups_module.of(patch) for s in groups_module.held(g)):
        outs.setdefault(iid, {})[output] = None
    return ins, outs


def armable(inst, p):
    """Whether Trigger p of inst is one a page or controller shows armed while it waits for its
    quantize point (scoobiekw/MagicLumenSynth#395): a Take, a Bus router's (it swaps two parameters)
    or a Matrix router's, or an Auto (a Trigger with a fade: the Mixer's, whose Quantize can hold it
    for the beat or bar, #167)."""
    return bool(p.swaps) or (p.id == matrix_module.TAKE and matrix_module.is_matrix(inst)) or p.fade is not None


def _compared(patch):
    """A patch as Host.unsaved compares it: without what changes as the panes are looked at
    rather than arranged (layout.py: a tab group's "active" tab, a window's "bounds")."""
    if not isinstance(patch, dict) or not isinstance(patch.get("layout"), dict):
        return patch

    def strip(node):
        if isinstance(node, dict):
            return {k: strip(v) for k, v in node.items() if k not in ("active", "bounds")}
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node
    return {**patch, "layout": strip(patch["layout"])}


class Host:
    def __init__(self, size, ctx=None, module_dirs=None, senders=open_sender, resolume_sender=None,
                 platform=None, folder=None, receivers=open_receiver, sources=list_sources,
                 link_session=open_session, shader_dirs=None, plugin_dirs=None, projectors=None):
        """size: the canvas, (width, height) in px. ctx: a moderngl context to render on (else
        the host makes a standalone GL 3.3 one, and releases it when it is released).
        module_dirs: folders of modules to use instead of the host's own (tests).
        senders(system, name): opens the sender an Output sends through, Spout or Syphon by
        default (sends.py); tests give one that records what is sent.
        receivers(system, name, options, receives) and sources(system, receives): open the
        receiver a source module (Texture In, NDI In, Camera In) receives through, and list
        the sources a system can receive from (receives.py); tests give fakes.
        platform: what Outputs send over and Texture In receives over, Syphon on "darwin" and
        Spout elsewhere (default sys.platform; tests fake the other one).
        resolume_sender: what Resolume's status check sends through (osc_clock.ResolumePoll),
        UDP by default; tests give a fake. The check runs only once the shell calls
        resolume_poll.start() (and release() stops it).
        folder: the settings folder (settings.config_dir), where Presets, MIDI mappings and
        whether Link is on are kept; None keeps none (tests that don't need them).
        link_session(): opens Ableton Link's session the first time Link is switched on
        (link_clock.open_session by default; the App gives its clock; tests give a fake).
        shader_dirs: where ISF and Shadertoy shaders are found (shader_sources.py); by default the
        Shaders folder's ISF, Shadertoy and MilkDrop (shader_folders.root), following it when it
        moves (set_shaders_folder); none without a settings folder.
        plugin_dirs: where FFGL plugins are found (ffgl_sources.py); by default the Shaders
        folder's FFGL, none without a settings folder. With a settings folder, its
        Shaders folder is set up first (shader_import.prepare: the old layout moved in).
        projectors: the Mappings' projector windows (projectors.Projectors); by default none
        open (headless) until the app enables them; tests give one with a stand-in for GLFW."""
        self.size = (int(size[0]), int(size[1]))
        self._own_ctx = ctx is None
        self.ctx = moderngl.create_standalone_context(require=330) if ctx is None else ctx
        self.programs = Programs(self.ctx)      # the graphs' compiled programs, kept across edits (#509)
        self.pool = Pool(self.ctx)              # and their wires' textures and framebuffers (#735)
        self.memory = edit_room.Memory(self.ctx)    # the graphics card's free memory: whether a live edit fits
        self.max_canvas = card_limit(self.ctx)      # px a side: canvas_size's `most` here
        self._trimming = False                  # whether the pool may have spares over its limit
        self._pictures = 0                      # bytes the running graph's pictures took when it was last read
        self._edit_lock = edit_lock.EditLock()  # on air nothing rebuilds the patch until it is unlocked
        self._cue = False                       # the edit under way may go in though editing is locked (_as_cue)
        if folder is not None:
            shader_import.prepare(folder)
        self._own_shader_dirs = shader_dirs is None      # the Shaders folder's: they follow it (set_shaders_folder)
        if shader_dirs is None:
            shader_dirs = shader_sources.shader_dirs(folder) if folder is not None else ()
        if plugin_dirs is None and folder is None:
            plugin_dirs = ()
        self.plugins = ffgl_sources.Plugins(folder, plugin_dirs)    # FFGL plugins (ffgl_sources.py)
        self.ffgl = ffgl_host.Pool()            # their running instances, kept across live edits
        self.ffgl.guard = self.plugins.loading  # an instance's start is written down, like a scan's load
        self.ffgl_hints = {}                    # FFGL module id -> what a patch keeps of it (hint)
        self.unreadable = {}                    # shader module id -> why the text a patch carries can't be read
        self.unread_text = {}                   # and that text, {version: embedded}, which saving keeps
        self._standins = set()                  # ids of the stand-ins the patch opened with (missing.py)
        self.registry = Registry(module_dirs or (MODULES_DIR,), shader_dirs,
                                 lambda dirs, passed=None: shader_sources.find(dirs, passed) + self.plugins.modules())
        self.graph = None
        self.sends = Sends(senders, platform, projectors=projectors)   # the Outputs' senders (sends.py), kept across patches
        self.sends.projectors.on_closed = self._projector_closed
        self.receives = Receives(receivers, sources, platform)  # the source modules' (receives.py), too
        self.sends.screens.on_toggle = lambda: self.apply_control_message(FULL_SCREEN_TOGGLE, [])
        self.sends.screens.on_blackout = lambda: self.apply_control_message(BLACKOUT_ADDRESS, [])
        self.sends.projectors.on_toggle = lambda: self.apply_control_message(FULL_SCREEN_TOGGLE, [])
        self.sends.projectors.on_blackout = lambda: self.apply_control_message(BLACKOUT_ADDRESS, [])
        self._projectors_off = []           # what the toggle switched off, to switch on again
        self.fields = {}                    # the running patch's fields the host doesn't read
        self.time = 0.0
        self.clock = MasterClock()          # the master clock (clock.py); sources: clock.add_source
        self.resolume = ResolumeSource()
        for source in (PulseSource(), self.resolume):       # network sources on the OSC port (osc_clock.py)
            self.clock.add_source(source)
        self.link = LinkSource(link_session)                 # Ableton Link (link_clock.py), off until switched on
        self.clock.add_source(self.link)
        self.clock.update(self.time)
        self.transport = transport_module.Transport()   # the show position (transport.py, ADR 0002)
        self.cue_list = cues_module.CueList()   # which cue is running (cues.py); the cues are the patch's
        self._cues_time = None              # the time of the last frame it stepped to
        self.measurements = Measurements()  # what inputs measure (measurements.py), any thread
        self.dmx = None                     # DMX in (dmx.DmxIn, the app's; tests give fakes) for DMX In
        self.audio_settings = None          # callable: the Audio settings (the app's), an Audio In's default device
        self.measured = self.measurements.take()    # as of the last set_time
        self.measures_out = []              # the Measurements sent out over OSC, by name (controls)
        self.measure_triggers = []          # [(mapping dict, its Crossing)] (measure_triggers.py)
        self._retaken = set()               # the Bus routers whose Take landed since the last frame on the input they were on
        self.lock = threading.RLock()       # control messages arrive on the OSC thread
        self.background = background_module.Background(self.lock)   # long work on other threads, off the frames' way
        self.patches_opened = 0             # how many, ever: who keeps the running one's name sees another opened
        self._saved = None                  # the patch (patch()) as last opened or saved: unsaved() compares
        self._gl_thread = threading.get_ident()     # the thread that owns the GL context
        self._pending_patch = None          # (path, patch) a control message from another thread loaded
        self._pending_canvas = None         # (w, h) a canvas message from another thread asked for
        self._queued = []                   # waiting to land, as fired: [(beat, instance, trigger or
                                            # quantized parameter, its new value or None)]
        self._held = {}                     # a Matrix's changes held for Take (matrix.py):
                                            # {id(instance): (instance, {crosspoint: value})}
        self._salvo_loaded = {}             # a Matrix's Salvo loaded last: {id(instance): (instance, name)}
        self._filter_set_loaded = {}        # and its Filter set loaded last, the same way
        self._pending_edits = []            # (edits, label, what they were checked with, _staged_graph's, or None)
                                            # (apply_edits) from other threads, for the next frame
        self._edits_applied = 0             # live edits applied: what an edit was checked with is the patch still
        self._shorts = (None, {})           # short_labels(): (what they were worked out from, them)
        self._kept = (None, {})             # _keep(): (the patch as it was, {name: (key, result)})
        self._staged = None                 # (edits, the graph then, its Graph or None) for the first of them that
                                            # compiles: built and warmed up as a frame ended (_stage_pending)
        self._ready = None                  # that Graph while its edits apply (_swap_in takes it)
        self._in_jobs = False               # set_time is applying MIDI's messages, or run_frame at_next_frame's jobs
        self._arrived = None                # when the message being applied came (apply_control_messages)
        self.fades = Fades()                # Autos running (fading Triggers: fades.py)
        self.listeners = []                 # called with no arguments after a control change
        self._feedback_kept = {}            # (instance id, parameter id) -> (p, what it shows, its controls() entries)
        self.control_listeners = []         # called after a control change with the {(instance id, parameter id)}
                                            # a batch of messages to parameters changed, or None: anything may have
                                            # changed (feedback: a fader's stream lists its own values, #669)
        self.revision = 0                   # counts the changes the listeners were told of, and saves (page_state.py)
        self.structure = 0                  # those of them that may be more than parameters' values (None, above):
                                            # a fader's stream doesn't have the page's graph and menus built again
        self.saves = 0                      # the times what unsaved() compares with was another
        self._ignored = IgnoredLog(log)     # "ignored control message", a stream's summarised
        self.monitor = ControlMonitor()     # the OSC monitor pane's latest messages from outside (#145)
        self._jobs = []                     # [_Job] for the next frame to run first (at_next_frame)
        self._jobs_lock = threading.Lock()
        self._frame_at = None               # (time.monotonic(), thread id) of the last frame's start
        self.mark = no_mark                 # called with each step of a frame as it begins (frame_log.FrameLog)
        self.frame_due = False              # run_live waits for the lock to run a frame (breathe)
        self.trigger_listeners = []         # called with (instance id, trigger id) as a Trigger lands,
                                            # on the frame thread before the frame runs
        self.resolume_poll = ResolumePoll(self, self.resolume, resolume_sender)
        self.gpu_warning = gpu_warning(self.renderer)
        gpu_log.info("GL renderer: %s (%s)", self.renderer, self.ctx.info.get("GL_VENDOR", "unknown vendor"))
        if self.gpu_warning:
            gpu_log.warning(self.gpu_warning)
        self._stage_white = STAGE_WHITE
        self.saved_colours = list(saved_colours_module.DEFAULTS)    # the patch's (saved_colours.py)
        self.folder = folder
        # File > Settings' frame rate, {"rate", "headroom", "viewers"} (settings.read_frame_rate): the app
        # runs at it; fps_readout is what it says it runs at, for controllers (the app sets it)
        self.frame_rate = (settings_module.read_frame_rate(folder) if folder is not None
                           else dict(settings_module.DEFAULT_FRAME_RATE))
        self.fps_readout = ""
        # File > Settings' GPU memory budget for the modules' histories (settings.read_history)
        self.history_setting = (settings_module.read_history(folder) if folder is not None
                        else dict(settings_module.DEFAULT_HISTORY))
        self._history_budget = int(self.history_setting["budget_gb"] * GB)
        # File > Settings' Quality (quality.py: a level of quality.LEVELS); without a settings
        # folder, quality.EXACT
        self.quality = (settings_module.read_quality(folder)["level"] if folder is not None else quality_module.EXACT)
        # the master Blackout (blackout.py): never kept in the patch; File > Settings' fade in beats
        self.blackout_setting = (settings_module.read_blackout(folder) if folder is not None
                                 else dict(settings_module.DEFAULT_BLACKOUT))
        self.blackout = blackout_module.Blackout(self.blackout_setting["beats"])
        # tap, ÷2, ×2 and Resync to Pulse's OSC input (pulse_out.py, #532): File > Settings > Pulse
        self.pulse_out = PulseOut(settings_module.read_pulse(folder) if folder is not None else None)
        self.presets = Presets(folder)      # Presets by module, in the settings folder
        self.midi_map = MidiMap(self, folder)   # MIDI learn: controls to parameters and Triggers (midimap.py)
        self.ptz_profiles = ProfileStore(folder)    # PTZ camera profiles kept in settings (ptz.py)
        self.group_library = GroupLibrary(folder)   # saved Groups, in the settings folder (group_library.py)
        self.group_library.on_change = self._library_changed
        self._precompiled = []              # [_Precompiled]: each library Group's programs (precompile)
        self._precompile_due = False        # the library changed since: precompile with the next frame
        self._pool_filled = False           # precompile has left spares for the running patch's wires
        try:                                # the retired Looks library, copied into the Group library once
            looks_module.copy_into_groups(folder)
        except OSError as e:
            log.warning("couldn't copy the saved Looks into the Group library: %s", e)
        self.mappings = mapping_module.Mappings(folder)     # mapping files (mapping.py)
        self._map_history = {}              # Mapping id -> {"undo", "redo": [mappings], "gesture", "pushed"}
        self._outputs_order = outputs_undo.Order()  # the order of the steps made in the Outputs window (#977)
        self.outputs_stepped = None         # what its last Undo or Redo did: {"ids", "what", "passed"} (outputs_undo.plan)
        self._map_selected = {}             # Mapping id -> its editor's selected surface (map_select)
        self._overlaps = {}                 # input picture -> (what it was made from, its Overlap picture)
        self.overlap_draws = 0              # how many Overlap pictures have been made (tests)
        self._map_marks = {}                # Mapping id -> {"points", "keystone"}: its editor's selected points
        self._map_pointer = mapping_module.Pointer()    # the pane's mouse on a wall (map_pointer, #962)
        self._scan_patterns = {}            # Mapping id -> the pattern a camera-mapping scan shows on it (#342)
        self._scan = None                   # the last camera-mapping scan (scanner.Scan), running or done
        self._scan_cache = {}               # scan file -> (its mtime, scanner.Result, info): the pane reads them often
        self._graph_history = graph_history.History()   # the node graph's Undo and Redo (#247)
        self._copied_settings = None        # Copy settings' (copy_settings, #866), kept across patches
        self._copied_parameter = None       # and Copy parameter settings' (copy_parameter)
        if self._link_saved():
            self.link.set_enabled(True)
        self.watching = set()               # instance ids the window shows (watch)
        self.last_preview = LastPreview()   # what Viewers following the last Preview show (viewers.py)

    @property
    def stage_white(self):
        """The host's colour temperature for white light (K), set to match the venue's
        lighting rig: every White follows it unless its instance overrides it."""
        return self._stage_white

    @stage_white.setter
    def stage_white(self, kelvin):
        with self.lock:
            self._stage_white = min(max(float(kelvin), STAGE_WHITE_RANGE[0]), STAGE_WHITE_RANGE[1])
            if self.graph is not None:
                self.graph.stage_white = self._stage_white

    @property
    def history_budget(self):
        """Bytes the modules' histories may take between them (history.py): File > Settings'
        budget, or what a test sets. A module that would go over it holds none (Graph)."""
        return self._history_budget

    @history_budget.setter
    def history_budget(self, n):
        with self.lock:
            self._history_budget = int(n)
            if self.graph is not None:
                self.graph.history_budget = self._history_budget

    def set_history(self, doc):
        """Set the histories' GPU memory budget ({"budget_gb"}) and keep it in the settings folder.
        Returns the setting; raises ValueError for one that won't do."""
        with self.lock:
            doc = settings_module.check_history({**self.history_setting, **doc})
            self.history_setting = doc
            self.history_budget = int(doc["budget_gb"] * GB)
        if self.folder is not None:
            try:
                settings_module.write_history(self.folder, doc)
            except OSError:
                pass
        self._changed()
        return doc

    @property
    def renderer(self):
        """The GL renderer the host draws with (worth logging: Optimus laptops)."""
        return self.ctx.info["GL_RENDERER"]

    def status(self):
        """What the performer should know about the host:
        renderer     the GL renderer it draws with
        gpu_warning  why that isn't the discrete GPU, or None
        errors       {instance id: message} for modules whose pass failed (each passes its main
                     input through, transparent black if none)
        compiles     shader programs compiled for the loaded patch and the live edits since, off
                     air: only those not kept from the patch running before (programs.py, #509),
                     so an edit counts its new programs and a patch loaded again may count none
        runs         {instance id: passes run}, counting the warm-up run when the patch loaded
                     and when each live edit since did
        ran          the instance ids the last frame ran, sorted: what is on air or watched
                     (on_air.py); the others were idle
        clock        the master clock: {"leader", "bpm", "beat", "beats_per_bar", "restart_on_bar",
                     "sources": [{"id", "reach", "alive", "bpm"}] in priority order}
        link         Ableton Link: {"enabled", "peers", and "error" if it couldn't be switched on}
        blackout     the master Blackout (blackout.py): {"on" (where it is going), "level" (the
                     Outputs' now, 1 the picture, 0 black), "fading", "beats"}
        transport    the show position (transport.py): {"position" (s), "playing", "rate", "loop",
                     "length" (s; 0: open-ended)}
        sources      {instance id: {system, source, receiving, size, error}} for the source
                     modules (Texture In, NDI In, OMT In, Camera In), as of the last frame: the
                     system ("spout", "syphon", "ndi", "omt", "camera"), the source found (None before one
                     is), whether frames are coming, the frame's [width, height], and why there
                     is no picture (waiting for the source, no NDI here) or None
        outputs      {instance id: {system, sender, sending, error, waiting}} for the Outputs, as
                     of the last frame: the system it sends over ("spout" on Windows, "syphon" on
                     macOS), the sender name, whether it sent, and why
                     not (no Spout here, a name another Output has) or None, and what it waits
                     for while it sends nothing ("a receiver", "a picture") or None; a Video
                     Out's, NDI Out's or Full Screen's also has "frame": {"size" [w, h],
                     "from" (the Mapping or Combine whose full-size output it is, or None),
                     "note" (why it is only the canvas size, or None)} (SendService.frame)
        resolume     the status check that asks Resolume for its tempo: {"address", "port"
                     (its OSC input), "listen_port", "listening" (the port bound, or None),
                     "running", "sent", "error", "listen_error"}
        pulse_out    tap, ÷2, ×2 and Resync to Pulse (pulse_out.py): the setting ({"on", "host",
                     "port", "addresses"}), "sent", "error" and "looking_up" (its host name)
        history_memory  the modules' histories (history.py): {"used", "budget" (bytes),
                     "instances": {instance id: bytes it holds}, "kept_by": instance ids whose
                     module keeps history}"""
        with self.lock:
            g = self.graph
            outputs = {k: dict(v) for k, v in self.sends.status.items()}
            for k, v in self.sends.screens.statuses().items():      # a Full Screen's window
                outputs.setdefault(k, {})["screen"] = v
            for k, v in self.sends.projectors.statuses().items():   # a Mapping's projector window
                outputs.setdefault(k, {})["projector"] = v
            for inst in (g.instances.values() if g is not None else ()):  # the frame each sends (#427)
                send = inst.send
                if send is not None and send.frame is not None and inst.id in outputs:
                    outputs[inst.id]["frame"] = dict(send.frame)
            return {"renderer": self.renderer, "gpu_warning": self.gpu_warning,
                    "errors": g.errors if g is not None else {}, "compiles": g.compiles if g is not None else 0,
                    "runs": dict(g.runs) if g is not None else {}, "ran": sorted(g.ran) if g is not None else [],
                    "holds": dict(g.holds) if g is not None else {},
                    "on_air": sorted(g.aired) if g is not None else [],
                    "tally": {i: self._tally(i) for i in g.instances} if g is not None else {},
                    "clock": self.clock.status(self.time),
                    "link": self.link.status(),
                    "blackout": self.blackout.status(),
                    "transport": self.transport.status(),
                    "outputs": outputs,
                    "sources": {k: dict(v) for k, v in self.receives.status.items()},
                    "resolume": self.resolume_poll.status(),
                    "pulse_out": self.pulse_out.status(),
                    "history_memory": {**(g.history_memory() if g is not None else
                                          {"used": 0, "budget": self.history_budget, "instances": {}}),
                                       "kept_by": sorted(i.id for i in g.instances.values() if i.manifest.history)
                                       if g is not None else []}}

    def _instances(self, patch, running=None):
        """The patch's instances, wired, as {id: Instance}, with no GL work yet: nothing in them is
        the patch's own. `running` ({id: Instance}): one of those takes the values it has there, as a
        live edit's do as it lands (_carry_values), rather than new ones nothing would play. Raises
        ManifestError for an unknown module or a bad wire."""
        instances, taken = {}, set()
        wired_in, wired_out = _wired(patch)
        for raw in patch.get("instances", []):
            iid = raw.get("id")
            if not iid or str(iid).lower() in taken:
                raise ManifestError(f"every instance needs its own id, ignoring case (got {iid!r})")
            taken.add(str(iid).lower())
            m = self._grown(raw, wired_in, wired_out)
            seed = _seed(raw.get("seed"), iid)
            was = running.get(iid) if running else None
            values = was.values if was is not None and _placeholder(was.manifest) == _placeholder(m) else \
                Values(m, raw.get("params"), raw.get("glide"), raw.get("depth"), _per_beat(raw), raw.get("mods"), seed,
                       ranges=raw.get("range") if isinstance(raw.get("range"), dict) else None)
            instances[iid] = Instance(iid, m, values,
                                      name=str(raw.get("name", iid)), seed=seed,
                                      extra={k: plain_copy(v) for k, v in raw.items() if k not in INSTANCE_FIELDS},
                                      kept=_kept(raw, m) if m.plugin is not None or m.missing else {},
                                      error=m.missing)     # a stand-in: bypassed, saying what is missing
            if m.id == mapping_module.MODULE:       # always there, so a save keeps what it says of
                instances[iid].extra[mapping_module.FIELD] = mapping_module.of(raw)     # Fit to a surface
        for wire in patch.get("wires", []):
            (src, out), (dst, inp) = wire["from"], wire["to"]
            if src not in instances or out not in {p.id for p in instances[src].manifest.outputs}:
                raise ManifestError(f"wire from unknown output {src}/{out}")
            m = instances[dst].manifest if dst in instances else None
            if m is None or inp not in {p.id for p in m.inputs} | {p.id for p in m.parameters if p.field}:
                raise ManifestError(f"wire to unknown input {dst}/{inp}")
            instances[dst].wires[inp] = (src, out)
            instances[dst].wire_extra[inp] = {k: plain_copy(v) for k, v in wire.items() if k not in ("from", "to")}
        return instances

    def _grown(self, raw, wired_in, wired_out):
        """A patch instance's module as it has it (Manifest.grown): its growing rows as wired
        (wired_in, wired_out: _wired's), and its per-item parameters, one set per item it holds (a
        Mapping's surfaces). Raises ManifestError."""
        iid, m = raw.get("id"), self.module_of(raw, wired_in.get(raw.get("id"), ()), wired_out.get(raw.get("id"), ()))
        items = {}
        if m.id == mapping_module.MODULE:
            try:
                items = mapping_module.items(mapping_module.of(raw))
            except mapping_module.MappingError as e:
                raise ManifestError(f"instance {iid}'s mapping: {e}") from None
        return m.grown(wired_in.get(iid, ()), wired_out.get(iid, ()), items)

    def module_of(self, raw, inputs=(), outputs=()):
        """The module a patch instance names. An FFGL plugin's (ffgl_...) that isn't installed is a
        placeholder (one that says so if it stopped the host as it started last time); one installed
        at another version is that version, with a note. Any other the host can't supply (a shader
        whose file and text are missing, a module it doesn't have; not a newer version of one it
        has: NewerModule) is a stand-in, which the instance
        is bypassed as (missing.py, scoobiekw/MagicLumenSynth#430), with the input and output port
        ids the patch wires (`inputs`, `outputs`, in the patch's order)."""
        mid, version = raw.get("module"), raw.get("version")
        if not (isinstance(mid, str) and mid.startswith(ffgl_sources.PREFIX)):
            try:
                return self.registry.get(mid, version)
            except ManifestError as e:
                if not isinstance(mid, str) or not mid or isinstance(e, NewerModule):    # update to open it
                    raise
                why = missing_module.why(mid, version, e, self.unreadable.get(mid), mid in self.registry.ids())
                return missing_module.placeholder(mid, version, why, inputs, outputs)
        try:
            return self.registry.get(mid, version)
        except ManifestError:
            pass
        try:
            m = self.registry.get(mid)
        except ManifestError:
            return ffgl_sources.placeholder(mid, version, self.ffgl_hints.get(mid), self.plugins.crash(mid))
        if m.plugin is None or version is None:
            return m
        note = f"this patch was made with version {version} of the plugin; version {m.version} is installed"
        return dataclasses.replace(m, about=(*m.about, ("note", note)))

    def _new_graph(self, size, instances):
        """A Graph of `instances` (by id) at `size`, given what the host owns: its senders,
        receivers, Measurements, DMX and Stage white. Patch loads and live edits both build here, so a
        service's new need reaches both."""
        graph = Graph(self.ctx, size, instances.values(), self.sends, self.receives, self.measurements,
                      lambda: self.dmx, picture_wires=quality_module.LEVELS[self.quality].wires,
                      programs=self.programs, pool=self.pool)
        graph.stage_white = self._stage_white     # a patch load sets its own over it (stage_white's setter)
        graph.history_budget = self._history_budget
        graph.ffgl = self.ffgl
        graph.audio_settings = lambda: self.audio_settings() if self.audio_settings else None
        graph.map_selected = self._map_selected     # edit mode highlights it (services.MappingService)
        graph.map_marks = self._map_marks           # and marks these with crosshairs
        graph.map_pointer = self._map_pointer       # and draws the pane's mouse (#962)
        graph.scan_patterns = self._scan_patterns   # a scan's pattern, in place of the picture
        graph.ptz_profiles = self.ptz_profiles      # the PTZ modules' profiles (ptz.ProfileStore)
        graph.ptz_partner = self._ptz_partner       # NDI, a PTZ head's fallback (ptz.Handover)
        return graph

    def _ptz_partner(self, iid):
        """The NDI In in the same Group as PTZ head `iid` (the instrument's NDI PTZ), or None."""
        group = groups_module.owner(self.fields, iid)
        members = (self.graph.instances.get(m) for m in group.get("members", [])) if group else ()
        return next((m for m in members if m is not None and m.manifest.id == "ndi_in"), None)

    def load_patch(self, patch, opened=True):
        """Replace the running patch. Raises ManifestError (a ValueError) for a patch the host
        can't run: a newer format or module version, a bad wire. The patch that was running keeps
        running. An instance whose module the host can't supply (a shader whose file and text are
        missing, an unknown module) doesn't stop it: it loads bypassed, its error saying what is
        missing (missing.py, scoobiekw/MagicLumenSynth#430). opened: a patch opened, with nothing unsaved (unsaved());
        False for the running one loaded again (a new canvas size), which keeps what it had."""
        fmt = patch.get("format", PATCH_FORMAT)
        if not isinstance(fmt, int) or fmt > PATCH_FORMAT:
            raise ManifestError(f"this patch is format {fmt}, from a newer MagicLumenSynth; this one reads "
                                f"format {PATCH_FORMAT} and older. Update MagicLumenSynth to open it")
        size = _canvas(patch.get("canvas", self.size))
        if max(size) > self.max_canvas:         # a patch from a computer whose card draws a larger one
            raise ManifestError(f"this patch's canvas is {size[0]} × {size[1]}, and on this computer's graphics "
                                f"card a canvas is 1 to {self.max_canvas} px a side")
        patch = old_names.bring_up_to_date(patch, self.registry)    # what 0.3 and earlier called things
        if isinstance(patch.get("instances"), list):        # Mappings from before colours (#461)
            patch = {**patch, "instances": copy.deepcopy(patch["instances"])}
            mapping_module.with_colours(patch["instances"])
            _quantize_as_saved(patch)
        carried = self.unreadable, self.unread_text     # the running patch's, back if this one fails
        self.unreadable, self.unread_text = {}, {}      # this patch's carried shaders that can't be read (#430)
        try:
            self.add_shaders(patch.get("shaders"))
            self.add_plugin_hints(patch.get("ffgl"))
            instances = self._instances(patch)
            settings = self._patch_settings(patch, instances)   # before renew: nothing after warm-up can fail (#208)
            self.pool.make_room()       # its pictures may be of another size or type, and need the room
            self.memory.look_again()
            graph = self._new_graph(size, instances)
        except BaseException:
            self.unreadable, self.unread_text = carried
            raise
        saved = self.ffgl.checkpoint()
        self.ffgl.renew()                   # a patch loaded (again) starts its plugins afresh
        try:
            graph.advance(self.time, clock=self.clock.reading(), measures=self.measured)     # rates where they'd be had it run from 0 s: the same
                                            # patch and clock give the same frames
            graph.warm_up(self.time)        # off air: the running patch stays live until now
        except BaseException:
            try:
                graph.release()             # its own plugin instances too
                self.programs.age()         # what it compiled isn't kept for good
                self.pool.age()
            finally:
                self.ffgl.restore(saved)    # the running patch's carry on as they were (#180)
                self.unreadable, self.unread_text = carried
            raise
        with self.lock:
            if self.graph is not None:
                self.graph.release()
            self.sends.release_unused()     # what only the old patch sent: the new one's senders open from these (#701)
            self.programs.age()
            self.pool.age()
            self.graph, self.size = graph, size
            self._salvo_loaded = {}             # a patch opened: none loaded yet
            self._filter_set_loaded = {}
            self._standins = {i for i, inst in instances.items() if inst.manifest.missing}   # (#430)
            self._map_history, self._outputs_order = {}, outputs_undo.Order()
            self._map_selected.clear()
            self._map_marks.clear()
            self._map_pointer.clear()
            self._graph_history.clear()     # opening a patch empties the node graph's history
            self.stage_white = settings["stage_white"]
            self.saved_colours = settings["saved_colours"]
            priority, beats, restart, quantize = settings["clock"]
            self.clock.set_priority(priority)
            self.clock.set_beats_per_bar(beats)
            self.clock.restart = restart
            self.clock.quantize = quantize
            self.transport.load(settings["transport"])
            self.cue_list.reset()               # a patch opens with no cue running
            self._cues_time = None
            self.fields = settings["fields"]
            self.measures_out = settings["measures_out"]
            self.measure_triggers = settings["measure_triggers"]
            self._place_viewports()
            if opened:
                self._projectors_off = []   # the last patch's: another's boxes may have their ids
                self.patches_opened += 1
                self._saved = self.patch()  # nothing unsaved yet (MagicLumenSynth#400)
        self._changed()

    def _patch_settings(self, patch, instances):
        """What load_patch sets from `patch` besides its graph, read before it changes anything:
        a field it can't take raises here (ValueError, TypeError, AttributeError), while the
        running patch and its plugin instances are still as they were (scoobiekw/MagicLumenSynth#208)."""
        fields = {k: copy.deepcopy(v) for k, v in patch.items() if k not in PATCH_FIELDS}
        if groups_module.FIELD in fields:           # a Group names only instances the patch has
            kept = groups_module.prune({"instances": [{"id": i} for i in instances],
                                        "wires": copy.deepcopy(patch.get("wires", [])),
                                        groups_module.FIELD: fields.pop(groups_module.FIELD)})
            if groups_module.FIELD in kept:
                fields[groups_module.FIELD] = kept[groups_module.FIELD]
        if perform_module.FIELD in fields:          # the Perform view names only instances the patch has
            kept = perform_module.prune({"instances": [{"id": i} for i in instances],
                                         perform_module.FIELD: fields.pop(perform_module.FIELD)})
            if perform_module.FIELD in kept:
                fields[perform_module.FIELD] = kept[perform_module.FIELD]
        cued = {k: fields.pop(k) for k in (cues_module.FIELD, cues_module.OLD_FIELD) if k in fields}
        if cued:                                    # the cue list plays only Media the patch has
            kept = cues_module.prune({"instances": [{"id": i} for i in instances], **cued})
            if cues_module.FIELD in kept:
                fields[cues_module.FIELD] = kept[cues_module.FIELD]
        return {"stage_white": float(patch.get("stage_white", self.stage_white)),
                "saved_colours": saved_colours_module.read(patch.get(saved_colours_module.FIELD)),
                "clock": self.clock.read(patch.get("clock")),
                "transport": transport_module.Transport.read(patch.get("transport")),
                "fields": fields,
                "measures_out": list(dict.fromkeys(str(n) for n in patch.get("measures_out", []))),
                "measure_triggers": [(m, measure_triggers_module.Crossing(m["level"], m["gap"], "falls" in m))
                                     for m in map(_measure_trigger, patch.get("measure_triggers", [])) if m]}

    def patch(self):
        """The running patch as it stands now (parameter values as set, names, seeds, wires),
        with every field it was loaded with that the host doesn't read kept as it was. The caller's
        own: nothing in it is the Host's."""
        with self.lock:
            if self.graph is None:
                raise RuntimeError("no patch loaded")
            self._place_viewports()
            shaders, plugins = {}, {}
            for inst in self.graph.instances.values():
                m = inst.manifest
                if m.shader is not None:
                    shaders.setdefault(m.id, {})[m.version] = shader_sources.embedded(m)
                elif m.missing and m.version in self.unread_text.get(m.id, {}):    # as it came (#430)
                    shaders.setdefault(m.id, {})[m.version] = plain_copy(self.unread_text[m.id][m.version])
                if isinstance(m.plugin, ffgl_sources.Plugin):
                    plugins[m.id] = ffgl_sources.hint(m)
                elif m.plugin is not None:              # a placeholder keeps the hint it was given
                    plugins[m.id] = plain_copy(m.plugin.hint)
            return {"format": PATCH_FORMAT, **plain_copy(self.fields), "canvas": list(self.size),
                    "stage_white": self.stage_white,
                    **saved_colours_module.written(self.saved_colours),
                    "clock": self.clock.settings(),
                    **({"transport": show} if (show := self.transport.settings()) else {}),
                    "instances": [self._patch_instance(inst) for inst in self.graph.instances.values()],
                    "wires": self._patch_wires(),
                    **({"measures_out": list(self.measures_out)} if self.measures_out else {}),
                    **({"measure_triggers": [plain_copy(m) for m, _ in self.measure_triggers]}
                       if self.measure_triggers else {}),
                    **({"shaders": shaders} if shaders else {}),
                    **({"ffgl": plugins} if plugins else {})}

    @staticmethod
    def _patch_instance(inst):
        """A running instance as patch() gives it."""
        v, kept = inst.values, inst.kept
        mods = {**plain_copy(kept.get("mods", {})), **v.mod_settings()}
        ranges = {**plain_copy(kept.get("range", {})), **v.range_settings()}
        return {**plain_copy(inst.extra), "id": inst.id, "module": inst.manifest.id,
                **({"version": inst.manifest.version} if inst.manifest.version else {}),    # (a stand-in's
                "name": inst.name, "seed": inst.seed,                                       # may have none)
                "params": {**plain_copy(kept.get("params", {})),
                           **{p.id: v.targets[p.id] for p in inst.manifest.parameters
                              if p.type != "trigger" and (not p.follows or p.id in v.overrides)}},
                "glide": {**kept.get("glide", {}), **v.glide_override},
                "depth": {**kept.get("depth", {}), **v.depths}, **({"range": ranges} if ranges else {}),
                "per_beat": sorted({*kept.get("per_beat", ()), *v.per_beat}), **({"mods": mods} if mods else {})}

    def _patch_wires(self):
        """The running patch's wires as patch() gives them."""
        return [{**plain_copy(inst.wire_extra.get(port, {})), "from": [src, out], "to": [inst.id, port]}
                for inst in self.graph.instances.values() for port, (src, out) in inst.wires.items()]

    def _patch_after(self, before, edited, was):
        """What of patch() a history step keeps (graph_history.py), just after a live edit turned the
        patch `before` into `edited` (host locked; `was`: {id: its module as it ran before}). An
        instance the edit left alone is as `before` has it, so it isn't read again."""
        kept = {i["id"]: i for i in before["instances"]}
        kept = {i["id"]: i for i in edited["instances"] if kept.get(i["id"]) is i}
        names = {i["id"]: i["name"] for i in before["instances"]}
        if any(names.get(i["id"], i.get("name")) != i.get("name") for i in edited["instances"]):
            kept = {}                           # a modulator's source is called after its instance (_rename_sources)
        return {**{f: plain_copy(self.fields[f]) for f in graph_history.FIELDS if f in self.fields},
                "instances": [kept[i] if i in kept and was[i] == inst.manifest else self._patch_instance(inst)
                              for i, inst in self.graph.instances.items()],
                "wires": self._patch_wires()}

    def add_shaders(self, shaders):
        """Register the shaders a patch carries ({module id: {version: embedded}}: shader_sources),
        so it opens as it was made. One that can't be read is logged and left out (an instance
        of it then loads as a stand-in, bypassed, that says why: missing.py)."""
        if not isinstance(shaders, dict):
            return
        for mid, versions in shaders.items():
            for raw in (versions.values() if isinstance(versions, dict) else ()):
                try:
                    self.registry.add(shader_sources.from_embedded(raw, self.registry.shader_dirs))
                except ManifestError as e:
                    log.warning("a shader the patch carries can't be read: %s", e)
                    self.unreadable[mid] = str(e)       # what its instances say is missing (#430),
                    self.unread_text.setdefault(mid, {}).update(copy.deepcopy(versions))   # saved back

    def add_plugin_hints(self, hints):
        """Keep what a patch says of the FFGL plugins it uses ({module id: hint}: ffgl_sources), for
        the placeholders of those that aren't installed."""
        if isinstance(hints, dict):
            self.ffgl_hints.update({k: dict(v) for k, v in hints.items() if isinstance(k, str) and isinstance(v, dict)})

    def rescan_plugins(self):
        """Look for FFGL plugins (and shaders) again: new ones join the module list, and instances
        of a plugin that has turned up stop being placeholders (the patch is rebuilt)."""
        with self.lock:
            self.registry.rescan()
        self._replace_placeholders()
        self._changed()

    def _replace_placeholders(self):
        """Rebuild the patch if it has placeholders (an FFGL plugin's, or a stand-in for a missing
        module: missing.py), so those whose module has turned up become it."""
        if self.graph is not None and any(_placeholder(i.manifest) for i in self.graph.instances.values()):
            if self.edit_lock()["locked"]:      # the next edit that rebuilds the patch does it
                log.info("a missing module may have turned up: it comes in with the next edit, as editing is locked on air")
                return
            self.apply_edits([])

    def pick_plugin(self, path):
        """Copy an FFGL plugin file picked by hand into the plugins folder, and offer it
        (rescan_plugins). Returns its module id; raises ffgl.PluginError (why it can't be used)
        or OSError (it can't be copied)."""
        kept = self.plugins.pick(path)
        self.rescan_plugins()
        info = self.plugins.read(kept)
        return ffgl_sources.module_id(info.unique_id)

    def plugin_folder(self, path, add=True):
        """File > FFGL plugins: scan a folder of plugins too (add), or stop scanning one added
        (Plugins.add_folder, remove_folder), and rescan. Raises ffgl.PluginError (it can't be added)."""
        if add:
            self.plugins.add_folder(path)
        else:
            self.plugins.remove_folder(path)
        self.rescan_plugins()

    def import_folder(self, path, add=True):
        """File > Scan and Import: look in a folder too (add), or stop looking in one added
        (settings.add_folder, remove_folder "import"). Raises ManifestError without a settings
        folder, ValueError for a path that isn't a folder, or one in the Shaders folder or holding
        it (whose copies would be found again by the next look)."""
        if self.folder is None:
            raise ManifestError("there is no settings folder to keep the folder in")
        if not add:
            settings_module.remove_folder(self.folder, "import", path)
            return
        where = Path(os.path.abspath(str(path).strip().strip('"') or "."))
        shaders = Path(os.path.abspath(shader_folders.root(self.folder)))
        if where == shaders or shaders in where.parents or where in shaders.parents:
            raise ManifestError(f"{where} is where the shaders are kept, or holds it: pick a folder outside it")
        settings_module.add_folder(self.folder, "import", path)

    def shaders_folder(self):
        """The Shaders folder (shader_folders.root): {"path", "default", "set": whether one is set
        in File > Settings}, or None without a settings folder."""
        if self.folder is None:
            return None
        return {"path": os.path.abspath(shader_folders.root(self.folder)),
                "default": os.path.abspath(shader_folders.default_root(self.folder)),
                "set": settings_module.read_shaders_folder(self.folder) is not None}

    def set_shaders_folder(self, path, move=True):
        """File > Settings' Shaders folder (scoobiekw/MagicLumenSynth#266): keep shaders and plugins
        in `path` ("": the default), moving what the old one holds there (move) or not
        (shader_import.relocate), then look for them again there. Patches name shaders by module id,
        so they find them where they are now. Returns {"root", "moved": how many files, "left":
        [those that weren't]}. Raises ManifestError without a settings folder, ValueError for a
        folder that won't do, OSError for one that can't be made."""
        if self.folder is None:
            raise ManifestError("there is no settings folder to keep the Shaders folder in")
        self._check_files_can_move()
        out = shader_import.relocate(self.folder, path, move)
        self._files_moved(out["moved"], dirs=True)
        return {"root": out["root"], "moved": len(out["moved"]), "left": out["left"]}

    def _check_files_can_move(self):
        """Raises ManifestError while editing is locked and the patch runs shaders or plugins, which
        read their files again once those move (_files_moved rebuilds it)."""
        with self.lock:
            if self.graph is not None and any(i.manifest.hosted for i in self.graph.instances.values()):
                self.check_unlocked()

    def _files_moved(self, moved, dirs=False):
        """Shaders and plugins moved ({old path: new path}): what the FFGL cache knows of each plugin
        goes with it, the registry finds them where they are now (module ids are unchanged), and a
        patch using them reads their files (images, textures) there. dirs: the Shaders folder moved."""
        self.plugins.moved(moved)               # so a plugin isn't loaded again, and one marked bad stays bad
        with self.lock:
            if dirs and self._own_shader_dirs:
                self.registry.shader_dirs = tuple(shader_sources.shader_dirs(self.folder))
            self.registry.rescan(fresh=True)    # the files the modules were read from moved
        if moved and self.graph is not None and any(i.manifest.hosted for i in self.graph.instances.values()):
            self.apply_edits([])                # its shaders and plugins read their files (images, textures) where they are now
        else:
            self._replace_placeholders()
        self._changed()

    def move_shaders(self, ids, kind, to):
        """The Shader manager's Move to… and drag (scoobiekw/MagicLumenSynth#478): move the files of
        the modules `ids` (each of kind `kind`, shader_folders.KINDS) into the folder `to` ([names]
        below kind's folder in the Shaders folder), each with its companions (shader_sort.move),
        then rescan. Returns how many files moved. Raises shader_sort.SortError (nothing moved: one
        not on disk, outside the Shaders folder, of another kind, a loaded plugin, a clash) or
        OSError."""
        if self.folder is None:
            raise shader_sort.SortError("there is no Shaders folder to sort")
        paths = []
        with self.lock:
            for mid in ids:
                file = self.registry.file(str(mid))
                if not file:
                    raise shader_sort.SortError(f"{mid} has no file: it is carried by a patch, not on disk")
                paths.append(file)
        self._check_files_can_move()
        out = shader_sort.move(self.folder, paths, kind, list(to), loaded=ffgl.loaded)
        if out["moved"]:                        # (dropped where they are: nothing to look for again)
            self._files_moved(out["moved"])
        return len(out["moved"])

    def delete_shaders(self, ids, dry=False):
        """The Shader manager's Delete (scoobiekw/MagicLumenSynth#477): send the files of the
        modules `ids` to the recycle bin with their companions (shader_delete.delete), then rescan.
        A module no file has now is dropped from the add menu (Registry.forget), but the running
        patch's boxes of it go on running its text, as a patch that carries it would. Its marks
        in library.json stay. dry: only what would go. Returns [the paths that go]. Raises
        shader_delete.DeleteError (nothing went: one not on disk, outside the Shaders folder, a
        plugin loaded or in the running patch) or OSError."""
        if self.folder is None:
            raise shader_delete.DeleteError("there is no Shaders folder to delete from")
        items = []
        with self.lock:
            for mid in dict.fromkeys(str(i) for i in ids):
                file = self.registry.file(mid)
                if not file:
                    raise shader_delete.DeleteError(f"{mid} has no file: it is carried by a patch, not on disk")
                items.append((file, shader_folders.kind(self.registry.get(mid)), mid))
        running = self.running_modules()
        if dry:
            return [str(p) for p in shader_delete.plan(self.folder, items, ffgl.loaded, running)]
        try:
            goes = shader_delete.delete(self.folder, items, ffgl.loaded, running)
        finally:                                # (the bin refused one: those before it went)
            for file, kind, _ in items:
                if kind == "FFGL" and not os.path.exists(file):
                    self.plugins.retry(str(file))   # its cache entry goes too
            with self.lock:
                self.registry.rescan()
                for _, _, mid in items:
                    if self.registry.file(mid) is None:     # (a shadowed file of its id still offers it)
                        self.registry.forget(mid)
                if self.graph is not None:      # what the running patch runs stays, carried
                    for inst in self.graph.instances.values():
                        if inst.manifest.id in {mid for _, _, mid in items} and inst.manifest.shader is not None:
                            self.registry.add(inst.manifest)
            self._changed()
        return [str(p) for p in goes]

    def shader_folder(self, op, kind, parts, name=None):
        """The Shader manager's New folder ("new"), Rename folder ("rename", to `name`) and Remove
        folder ("remove": empty ones only) for the folder `parts` ([names]) in kind's folder of the
        Shaders folder (shader_sort); a rename rescans, as its shaders moved. Raises
        shader_sort.SortError or OSError."""
        if self.folder is None:
            raise shader_sort.SortError("there is no Shaders folder to sort")
        parts = [str(p) for p in parts]
        if op == "new":
            shader_sort.new_folder(self.folder, kind, parts)
        elif op == "rename":
            self._check_files_can_move()
            self._files_moved(shader_sort.rename_folder(self.folder, kind, parts, name, loaded=ffgl.loaded)["moved"])
        elif op == "remove":
            shader_sort.remove_folder(self.folder, kind, parts)
        else:
            raise shader_sort.SortError(f"no folder change {op!r}: new, rename or remove")

    def import_folders(self):
        """The folders added by hand for File > Scan and Import to look in: [str]."""
        return settings_module.read_folders(self.folder, "import")

    def retry_plugin(self, path):
        """Try a plugin file again that was marked bad (it stopped the host as it loaded), or
        that failed to load: a rescan loads it again."""
        self.plugins.retry(str(path))
        self.rescan_plugins()

    def reload_plugin(self, instance_id):
        """Reload: a fresh instance of the FFGL plugin an instance runs (one that was disabled
        runs again). A placeholder for a plugin that stopped the host as it started last time tries
        its file again (retry_plugin). Raises ManifestError for an unknown instance."""
        if self.graph is None or instance_id not in self.graph.instances:
            raise ManifestError(f"no instance {instance_id!r}")
        self.check_unlocked()
        plugin = self.graph.instances[instance_id].manifest.plugin
        self.ffgl.renew([instance_id])
        if isinstance(plugin, ffgl.Missing) and plugin.crash:
            self.retry_plugin(plugin.crash["path"])     # rebuilds the patch: the placeholder becomes the plugin
            return
        self.apply_edits([])

    def plugins_found(self):
        """What the last scan made of each plugin file: [{"path", "name", "module", "error", "bad"}]."""
        return [dict(e) for e in self.plugins.found]

    def import_shaders(self, ids=None):
        """File > Scan and Import: with `ids` None, what the usual other places hold to bring in
        (shader_import.scan); else copy those places' shaders and plugins in (bring_in) and offer
        them (rescan_plugins), returning {"copied": n, "imported": [the module ids read from the
        files copied in, sorted]}. Those are kept as the last import (shader_folders.set_last_import,
        #479) when there are any; if they can't be, {"warning": why} too. A file copied in whose
        module id another file has already (Shadowed) isn't one of them; a Mac plugin (a .bundle
        folder) is, by a file copied into it. Files that can't be read where they are (an
        online-only file while OneDrive isn't running) are skipped, the rest copied, and
        {"skipped": why} said too. Raises ManifestError without a settings folder, OSError if a
        file can't be written into the Shaders folder (what was copied before it is offered and
        kept as the last import all the same)."""
        if self.folder is None:
            raise ManifestError("there is no settings folder to keep shaders in")
        if ids is None:
            return shader_import.scan(self.folder)
        kept, skipped = [], []
        try:
            copied = shader_import.bring_in(self.folder, set(ids), kept, skipped)
        finally:                                # a copy failed: what came in before it is still in
            self.rescan_plugins()
            imported = self._brought_in(kept)
            warning = self._keep_last_import(imported)
        out = {"copied": copied, "imported": imported}
        if skipped:
            out["skipped"] = shader_import.skipped_message(skipped)
        if warning:
            out["warning"] = warning
        return out

    def _brought_in(self, kept):
        """The module ids read from the files at the paths `kept` (or, a .bundle, from a folder
        holding one of them), sorted."""
        keys = set()
        for p in kept:
            p = Path(os.path.abspath(p))
            keys.update(os.path.normcase(str(q)) for q in (p, *p.parents))
        with self.lock:
            return [mid for mid in self.registry.ids()
                    if (f := self.registry.file(mid)) and os.path.normcase(os.path.abspath(f)) in keys]

    def _keep_last_import(self, imported):
        """Keep the module ids `imported` as the last import, if there are any: None, or why they
        couldn't be kept."""
        if not imported:
            return None
        try:
            shader_folders.set_last_import(shader_folders.root(self.folder), imported)
        except (ValueError, OSError) as e:
            log.warning("couldn't keep the last import: %s", e)
            return f"Couldn't keep them as the last import: {e}"
        return None

    def add_shader(self, filename, text, extra=None, missing=None, replace=False):
        """Keep a shader (an ISF `.fs`, a Shadertoy `.json`: its export, or shader_sources.pasted
        tabs, or a MilkDrop `.milk` / `.milk2` preset) in the Shaders folder's <kind> (shader_folders.folders) and offer it as a module; returns its module id.
        extra: {file name: bytes}, an ISF shader's .vs and IMPORTED images, or the images a preset's
        shaders read (shader_sources.add). The names of images a preset reads that couldn't be kept
        are added to the list `missing`, if given. replace: a different shader kept under its
        name is replaced (Edit code; the boxes of it move to it: repin), not refused.
        Raises ManifestError (a ValueError) for one that can't be read, OSError if it can't be kept."""
        if self.folder is None:
            raise ManifestError("there is no settings folder to keep shaders in")
        m, lost = shader_sources.add(self.folder, filename, text, extra, replace)
        if missing is not None:
            missing.extend(lost)
        with self.lock:
            self.registry.rescan()
        self._replace_placeholders()            # an instance waiting for it becomes it (#430)
        self._changed()
        return m.id

    def shader_errors(self, m):
        """[(pass target, the GL compiler's log)] for the passes of a shader's module `m` that don't
        compile here (shader_host.compile_errors): [] when all do. Run it on the frame thread."""
        with self.lock:
            return shader_host.compile_errors(self.ctx, m.shader)

    def repin(self, module_id, label=None):
        """Move the running patch's boxes of a shader's module to its version now (its file's, as
        Edit code kept it): one step of the node graph's Undo, named `label`. Run it on the frame
        thread, which compiles it. Raises ManifestError (the patch keeps running as it was)."""
        with self.lock:
            if self.graph is None:
                return
            version = self.registry.get(module_id).version
            before = self.patch()
            edited = plain_copy(before)
            moved = [raw for raw in edited["instances"] if raw.get("module") == module_id and raw.get("version") != version]
            if not moved:
                return
            self.check_unlocked()
            for raw in moved:
                raw["version"] = version
            if not self._apply_edited(before, edited, [], label, in_place=False):
                return
            after = self.patch()
            self._graph_history.record(label or f"Edit the code of {module_id}", before, after)
        self._changed()

    def new_patch(self):
        """Start a new patch: an empty one, at the host's canvas size (the starter rig is a
        bundled patch: bundled.py)."""
        self.load_patch({"format": PATCH_FORMAT, "instances": [], "wires": []})

    def open_starter_rig(self):
        """Open the starter rig (rig.py), at the host's canvas size: what the app opens first."""
        self.load_patch(rig.starter())

    def open_patch(self, path):
        """Load a patch file (see load_patch). Raises ManifestError, ValueError or OSError."""
        self.load_patch(patch_file.read(path))

    def save_patch(self, path):
        """Write the running patch to a file (it then has nothing unsaved)."""
        with self.lock:
            patch = self.patch()
            patch_file.write(path, patch)
            self._saved = patch
            self.revision += 1              # unsaved() changed, with nothing for the listeners
            self.saves += 1

    def saved(self, patch):
        """The running patch was kept as `patch` (a patch() taken under the lock, as written to the
        Patches library): what unsaved() compares with from now on."""
        with self.lock:
            self._saved = patch
            self.revision += 1              # unsaved() changed, with nothing for the listeners
            self.saves += 1

    def unsaved(self, patch=None):
        """True while the running patch differs from what was last opened or saved: any edit (a
        parameter, a box, a wire, the panes' arrangement...) since; undoing back to it is unsaved
        no longer. Which tab a tab group shows and where pane windows are don't count (_compared).
        patch: a patch() just taken, to compare without taking another (MagicLumenSynth#400)."""
        with self.lock:
            if self.graph is None:
                return False
            return _compared(patch if patch is not None else self.patch()) != _compared(self._saved)

    def set_time(self, seconds):
        """Move the clock to `seconds`; the master clock and rate parameters advance with it. The
        MIDI messages that came since the last frame are applied first (MidiMap.arrived)."""
        seconds = float(seconds)
        with self.lock:
            if self.midi_map.waiting:
                self.mark("applying MIDI messages")
                self._apply_midi()
                self.mark(VALUES)
            beat = self.clock.beat
            self.clock.update(seconds)
            self.measured = self.measurements.take()
            snap = self.measured
            crossed = [(m["target"], list(m["args"])) for m, crossing in self.measure_triggers
                       if snap.measured(m["measure"])
                       and crossing.step(snap.value(m["measure"]), seconds, snap.restarts(m["measure"]),
                                         snap.clocked(m["measure"]))]
            self.transport.step(seconds - self.time)
            if self.graph is not None:
                self.graph.advance(seconds - self.time, self.clock.beat - beat, self.clock.reading(), self.measured)
            self.time = seconds
        for target, args in crossed:                        # a Measurement crossing its level fires
            self.apply_control_message(target, args)        # its Trigger (measure_triggers.py)

    def _apply_midi(self):
        """The MIDI messages waiting for this frame (locked). A live edit one sends is staged, as one
        from another thread is (#735)."""
        self._in_jobs = True
        try:
            self.midi_map.apply_waiting()
        finally:
            self._in_jobs = False

    def frame_state(self):
        """What the frame log compares from one frame to the next (frame_log.FrameState). Frame thread."""
        g, r = self.graph, self.receives
        return FrameState(g.ran, self.pool.made, self.programs.compiled, tuple(r.opening), tuple(r.receivers),
                          g.instances) if g is not None else NO_FRAME

    def present(self):
        """Show the frame run_frame just drew in the projector windows (their swaps, one of which
        waits for its screen's refresh). The frame thread calls it after each frame once it has
        let the lock go (live.run_live), so nothing waits for a screen behind it (#506)."""
        self.sends.present()

    def run_frame(self):
        """Run a frame at the clock's time; work handed to it (at_next_frame), then a patch a control
        message loaded from another thread, come first."""
        with self.lock:
            self._frame_at = (time.monotonic(), threading.get_ident())
            with self._jobs_lock:
                jobs, self._jobs = self._jobs, []
                for job in jobs:
                    job.taken = True
            self.mark("applying OSC messages")
            self._in_jobs = True          # a live edit they send is staged, as one from another thread's (#735)
            try:
                for job in jobs:          # OSC's batches (at_next_frame): before a patch they load
                    job.run()
            finally:
                self._in_jobs = False
            pending, self._pending_patch = self._pending_patch, None
            if pending is not None:
                self.mark("loading a patch")
                try:
                    self.load_patch(pending[1])
                except (ValueError, moderngl.Error) as e:   # ManifestError is a ValueError; moderngl: no room
                    log.warning("ignored control message %s [%r]: can't load the patch: %s",
                                PATCH_LOAD, pending[0], e)
            size, self._pending_canvas = self._pending_canvas, None
            if size is not None:
                self.mark("resizing the canvas")
                ok, why = self._resize(size)
                if not ok:
                    log.warning("ignored control message %s %r: %s", CANVAS_ADDRESS, list(size), why)
            if self.graph is None:
                raise RuntimeError("no patch loaded")
            self.mark("looking at the graphics card's memory")
            if self._staged is None:                    # (an edit half built holds memory it gives back)
                if self.memory.look():
                    shapes = self.graph.shapes()
                    self._pictures = sum(texture_bytes(*shape) for shape in shapes)
                    self.pool.keep(edit_room.spares(self._pictures, self.pool.spare_bytes, self.memory.free), shapes)
                    self._trimming = True
                self._trimming = self._trimming and self.pool.trim()    # one a frame, until none is over
            self.mark("stepping the cues")
            self._edit_lock.step(self.shown_outputs, time.monotonic())
            self._step_cues(self._land_triggers())
            self.mark("landing live edits")
            self._apply_pending_edits()
            self.mark("choosing what to draw")
            faded = self.fades.step(self.clock.beat, self.graph.instances.values())
            faded = {(i.id, pid) for i in self.graph.instances.values() for pid in faded.get(id(i.values), ())} if faded else None
            self.graph.blackout = self.blackout.step(self.clock.beat)     # the Outputs' level
            self.graph.watching = self.watching
            self.graph.preview_every = quality_module.LEVELS[self.quality].preview_every
            self.last_preview.step(self.graph)
            self.graph.chosen = self.last_preview.source(self.graph)
            self.graph.show = self.transport.reading()
            self._place_viewports()
            self.graph.retaken, self._retaken = self._retaken, set()
            self.graph.mark = self.mark
            self.graph.run(self.time, self.clock.reading())
            self.mark("building a live edit")
            self._stage_pending()
            if self._precompile_due and self._staged is None:
                self.mark("compiling the Group library")
                try:
                    self.precompile()
                except Exception:           # (a driver's error drawing them): the frames go on
                    log.exception("couldn't precompile the Group library")
        if faded:
            self._changed(faded)            # where an Auto ended is kept

    def frames_elsewhere(self):
        """Whether frames are running on another thread than this one: one started in the last
        FRAMES_STALE s, so what is handed to the next is soon run."""
        at = self._frame_at
        return at is not None and at[1] != threading.get_ident() and time.monotonic() - at[0] <= FRAMES_STALE

    def at_next_frame(self, fn, wait=FRAMES_STALE):
        """fn()'s result, run on the frame thread at the start of the next frame (under the lock,
        so what it changes lands in that frame), or on this thread if frames aren't running
        (none started in the last FRAMES_STALE s, or none takes it within `wait` s). The OSC
        server's batches come this way (#329): applied between frames from another thread, a
        stream of 500 messages a second fought the frame for the lock and made frames late.
        Raises what fn raises."""
        if not self.frames_elsewhere():
            return fn()
        job = _Job(fn)
        with self._jobs_lock:
            self._jobs.append(job)
        if not job.done.wait(wait):
            with self._jobs_lock:
                mine = not job.taken
                if mine:
                    job.taken = True
                    self._jobs.remove(job)
            if mine:                        # the frames stopped: run it here
                return fn()
            job.done.wait()
        if job.error is not None:
            raise job.error
        return job.result

    # ------------------------------------------------------------ control path
    def _instance(self, name):
        """The instance called `name` (ignoring case), or None. An id 0.4 respelled (a bundled
        patch's) is found by its old spelling too, where no instance has that one."""
        if self.graph is None:
            return None
        name = name.lower()
        found = self.graph.instances.get(name)          # (most ids are in lower case: no look through them all)
        if found is None:
            found = next((i for i in self.graph.instances.values() if i.id.lower() == name), None)
        if found is None and old_names.american(name) != name:
            now = old_names.american(name)
            found = next((i for i in self.graph.instances.values() if i.id == now and i.extra.get(old_names.WAS) == name), None)
        return found

    def _known_instance(self, name):
        """The instance called `name` (ignoring case). Raises ValueError if the patch has none."""
        inst = self._instance(name)
        if inst is None:
            raise ValueError(f"no instance {name!r} in the patch")
        return inst

    def resolve(self, address):
        """(instance, parameter, suffix) for a control address, or None if the host has no such
        parameter. suffix is "", "norm", "depth", "range", a rate's "halve" or "double", a
        modulator's "mod/<setting>[/norm]", "now", "norm/now" or "glide". A
        Group's Control's address (/lumensynth/<group>/<control>...) gives its inner parameter's."""
        parts = [p for p in address.lower().split("/") if p]
        if len(parts) not in (3, 4, 5, 6) or parts[0] != PREFIX.strip("/"):
            return None
        if len(parts) == 4 and parts[2] == "glide":             # OSCQuery's <instance>/glide/<param>
            owner = self._instance(parts[1])
            if owner is not None and owner.manifest.parameter("glide") is None:
                parts = [parts[0], parts[1], parts[3], "glide"]
        suffix = "/".join(parts[3:])
        inner = groups_module.target(self.fields, parts[1], parts[2]) if self._instance(parts[1]) is None else None
        if inner is not None:
            parts[1:3] = [inner[0].lower(), inner[1].lower()]
        inst = self._instance(parts[1])
        p = inst.manifest.parameter(parts[2]) if inst else None
        mod = len(parts) >= 5 and parts[3] == "mod" and parts[4] in MOD_SETTINGS and (
            len(parts) == 5 or (parts[5] == "norm" and parts[4] in NORM_SETTINGS))
        if p is None or not (suffix in ("", "norm", "depth") or mod or (suffix in ("range", "glide") and p.type == "float")
                             or (suffix in SCALES and p.rate) or (suffix in NOW_SUFFIXES and p.type != "trigger")):
            return None
        return inst, p, suffix

    def address_now(self, address):
        """A parameter's address, or one below it, that names it as 0.3 did (old_names.py), by its
        names now; any other as it is."""
        with self.lock:
            found, parts = self.resolve(address), address.split("/")
            if found is None or self._instance(parts[2]) is None:       # nothing there, or a Group's Control
                return address
            inst, p, _ = found
            at = 4 if parts[3] == "glide" and len(parts) > 4 and p.id != "glide" else 3
            return "/".join([*parts[:2], inst.id, *parts[3:at], p.id, *parts[at + 1:]])

    # ------------------------------------------------------------ reads and edits for other modules (#724)
    # The lock stays in here: other modules ask for what they need and get a snapshot back, or hand
    # over a step that must see the patch hold still (read, edit). What runs under the lock must be
    # quick and wait on nothing (no network, no other thread): the frame thread waits for it.
    def read(self, fn):
        """fn()'s result, run with the running patch held still: no frame, edit or control message
        lands while it runs, so what it reads of the Host (its methods and fields) fits together."""
        with self.lock:
            return fn()

    def edit(self, build, label=None, outputs=False):
        """apply_edits(build(patch), label), the edits built from the running patch (patch(), not to be
        changed) and applied in one hold of the lock, so they fit it. Returns build()'s edits."""
        with self.lock:
            patch = self.patch()
            edits = build(patch)
            self.apply_edits(edits, label=label, before=patch, outputs=outputs)
            return edits

    def control_readings(self, addresses, params=None):
        """{address: ControlReading, or None for one the host has no Trigger or parameter at}, for
        each of `addresses` (address_key's form), all read in one hold of the lock. `params`
        (control_listeners'): of those of these parameters only."""
        with self.lock:
            resolved = {a: self.resolve(a) for a in addresses}
            if params is not None:
                resolved = {a: r for a, r in resolved.items() if r is not None and (r[0].id, r[1].id) in params}
            takes = self._trigger_args([a for a, r in resolved.items()
                                        if r is None or r[1].type == "trigger" or r[2] in SCALES])
            out = {}
            for a, found in resolved.items():
                if found is None:
                    out[a] = None if a not in takes else ControlReading(takes[a], None, "", None, None)
                    continue
                inst, p, suffix = found
                out[a] = ControlReading(takes.get(a), p.type, suffix, inst.values.targets.get(p.id),
                                        self._norm_of(inst, p, suffix))
            return out

    @staticmethod
    def _norm_of(inst, p, suffix):
        """ControlReading.norm (host locked)."""
        parts = suffix.split("/")
        if suffix == "" and p.type in ("float", "choice"):
            try:
                return to_norm(p, inst.values.targets[p.id], inst.values.range(p))
            except (KeyError, ValueError, ZeroDivisionError):   # read for every target: one odd value isn't all
                return None
        if len(parts) == 2 and parts[0] == "mod" and parts[1] in NORM_SETTINGS:
            mod = inst.values.mods.get(p.id)
            return mod.norm(parts[1]) if mod is not None else None
        return None

    def coerce_value(self, address, value):
        """`value` as a value of the parameter at `address` (Values.coerce), or None if it isn't
        one, or the host has no parameter there."""
        with self.lock:
            found = self.resolve(address)
            return None if found is None else found[0].values.coerce(found[1], [value])

    def add_clock_source(self, source):
        """Add a source to the master clock (clock.py's adapter interface)."""
        with self.lock:
            self.clock.add_source(source)

    def instance_ids(self):
        """The running patch's instance ids (a frozenset; empty without a patch)."""
        with self.lock:
            return frozenset(self.graph.instances) if self.graph is not None else frozenset()

    def running_modules(self):
        """The ids of the modules the running patch has instances of (a set)."""
        with self.lock:
            return {i.manifest.id for i in self.graph.instances.values()} if self.graph is not None else set()

    def module_kind(self, module_id):
        """shader_folders.kind of a registered module, or None for one not registered."""
        with self.lock:
            try:
                return shader_folders.kind(self.registry.get(module_id))
            except ValueError:                  # ManifestError: no such module
                return None

    def registry_key(self):
        """What the registered modules and the Shaders folder are, cheaply: equal, nothing was
        rescanned, added or moved since (Registry.revision)."""
        with self.lock:
            return id(self.registry), self.registry.revision, self.folder

    def keep_patch(self, write):
        """Keep the running patch: write(patch)'s result, `patch` taken and written in one hold of
        the lock, and from then on what unsaved() compares with (the Patches library's save)."""
        with self.lock:
            patch = self.patch()
            result = write(patch)
            self.saved(patch)
            return result

    def apply_control_message(self, address, args, source=None, sender=None, hand=False):
        """Apply one control message (see the module docstring); True if it changed something
        the host knows. This is the path the page and MIDI use (OSC: apply_control_messages).
        hand: the Mapping pane's eye, refused for a locked surface (mapping.eye_refusal).
        source: where it came from from outside the page ("OSC", "MIDI", "Controller"), and sender
        who sent it, for the OSC monitor (self.monitor); None (the page's own, the host's) leaves
        it out of the monitor."""
        changes = []
        with self.lock:
            if hand and self._eye_refused(address):
                return False
            ok = self._control_message(address, args, source, sender, changes)
        self._tell(changes)
        return ok

    def _eye_refused(self, address):
        """Whether `address` is the <surface>_visible of a locked surface (host locked)."""
        found = self.resolve(address)
        if found is None:
            return False
        inst, p, _ = found
        sid, _, kind = p.id.rpartition("_")
        return (kind == "visible" and mapping_module.is_mapping(inst)
                and bool(mapping_module.eye_refusal(inst.extra, sid)))

    def apply_control_messages(self, messages, source=None, sender=None, arrived=None):
        """Apply [(address, args)] in order, under one hold of the lock, and tell the listeners
        (feedback, OSCQuery, MIDI feedback, the session) once at the end: the OSC server's path,
        so a timeline's stream of hundreds a second costs one diff per batch, not one per
        message (#329). A list of whether each changed something. source, sender: as
        apply_control_message's. arrived: when each came, in the host's seconds, for messages kept
        for the frame (MIDI's): a tap counts from then, not from when it is applied."""
        changes, oks = [], []
        with self.lock:
            try:
                for n, (address, args) in enumerate(messages):
                    self._arrived = None if arrived is None else arrived[n]
                    oks.append(self._control_message(address, args, source, sender, changes))
            finally:
                self._arrived = None
        self._tell(changes)
        return oks

    def _tell(self, changes):
        """Tell the listeners once of a batch's `changes` (_control_message's): of the parameters they
        name, or that anything may have changed when one of them may have. Nothing to tell (only a
        clock's beats, which each frame reads): the patch isn't kept again for those."""
        if None in changes:
            self._changed()
        elif params := set().union(*changes):
            self._changed(params)

    def _control_message(self, address, args, source=None, sender=None, changes=None):
        """apply_control_message's work, under the lock, without telling the listeners. What a message
        that applied changed is added to `changes`: {(instance id, parameter id)} for one to a
        parameter (its value, Range, glide or depth; a Trigger it fired; a change that waits for its
        point, whose landing tells again: _land_triggers), none for a clock's beat, or None, anything.
        The listeners hear of those alone (control_listeners), where listing every value of a big
        patch for each message of a fader's stream cost the frames several ms each (#669), and for
        each Take and each pick of a source as much again."""
        given = args
        changed = None
        done = self._host_message(address, args)
        found = self.resolve(address) if done is None else None
        if done is not None:
            ok, why = done
            if why is MOVES:
                changed, why = set(), ""
        elif found is None:
            ok, why = False, "unknown address"
        elif self._left_out(*found, args):
            ok, why = False, LEFT_OUT
        elif self._unconfirmed(*found, args):
            ok, why = False, UNCONFIRMED
        else:
            inst, p, suffix = found
            if _crosspoint(inst, p):
                args = [a for a in args if not _confirm(a)]
            changed = None if _shapes(inst, p) else {(inst.id, p.id)}
            if p.type == "trigger":
                if suffix == "" and p.takes and args:       # its argument sets that float first
                    inst.values.set(p.takes, args[:1])
                    changed = changed and changed | {(inst.id, p.takes)}
                ok = suffix == "" and self._fire(inst, p)
            elif suffix == "glide":
                ok = inst.values.set_glide(p.id, args)
            elif suffix == "range":
                ok = inst.values.set_range(p.id, args)
                if ok:
                    self._stop_fade(inst, p.id)         # an Auto running stops inside the new Range
            elif suffix in SCALES:                      # a rate's ÷2 or ×2: its arguments ignored
                ok = inst.values.scale(p.id, SCALES[suffix])
                if ok:
                    self._stop_fade(inst, p.id)
            elif suffix.startswith("mod/"):
                setting = suffix.split("/")[1]
                if setting not in NORM_SETTINGS or p.id not in inst.values.mods:    # a modulator of another kind:
                    changed = None                                                  # a once has a Trigger of its own
                ok = inst.values.set_mod(p.id, setting, args, norm=suffix.endswith("/norm"))
            elif suffix == "depth":
                ok = inst.values.set_depth(p.id, args)
            else:
                ok = self._hand_value(inst, p, args, norm=suffix in NORM_SUFFIXES, now=suffix in NOW_SUFFIXES)
            why = NOT_A_VALUE
        if not ok:
            self._ignored.warn(address, given, why)
        if source is not None:
            self.monitor.record(source, address, given, ok, why, sender)
        if ok and changes is not None:
            changes.append(changed)
        return bool(ok)

    def _hand_value(self, inst, p, args, norm=False, now=False):
        """Set parameter p's value from a control message's arguments, as a hand on it does
        (host locked): a quantized one waits for its point (a Router's cut) or, held for a
        Matrix's Take, for the Take; any other glides (not `now`) and stops an Auto on it."""
        if p.quantize and matrix_module.holds(inst, p):
            return self._hold_value(inst, p, args, norm=norm)      # waits for Take
        if p.quantize:
            return self._queue_value(inst, p, args, norm=norm)
        ok = inst.values.set(p.id, args, norm=norm, now=now)
        if ok:
            self._stop_fade(inst, p.id)         # a hand on it stops an Auto
        if ok and p.id == matrix_module.USE_TAKE:    # off: what was held goes on now
            self._release_held(set(map(id, self.graph.instances.values())))
        return ok

    # ------------------------------------------------------------ Reset (#652)
    def saved_patch(self):
        """The patch as last opened or saved (what unsaved() compares with), a copy; None with
        no patch loaded."""
        with self.lock:
            return plain_copy(self._saved) if self.graph is not None else None

    def saved_value(self, instance_id, param_id):
        """Parameter param_id of instance instance_id as it is in the patch as last opened or
        saved, in real units: the value a reset puts back. FOLLOWS (None) for one that follows a
        host-wide value there (the Stage white), its module's default for one the patch as saved
        has no value for (a row grown since). Raises KeyError for an instance or parameter that
        patch hasn't (added since) or the running one hasn't."""
        with self.lock:
            inst = self._instance(str(instance_id))
            p = inst.manifest.parameter(str(param_id)) if inst is not None else None
            if p is None:
                raise KeyError(f"no parameter {instance_id}/{param_id} in the patch")
            raw = next((i for i in (self._saved or {}).get("instances", []) if i.get("id") == inst.id), None)
            if raw is None:
                raise KeyError(f"{inst.name} isn't in the patch as saved")
            params = inst.manifest.current_ids(raw.get("params"))
            if p.id in params:
                return copy.deepcopy(params[p.id])
            return FOLLOWS if p.follows else p.default

    def _resettable(self, inst):
        """An instance's parameters a reset puts back: all but Triggers and what routes a Matrix (its
        crosspoints, and its use_take, which turned off lands what is held for Take)."""
        return [p for p in inst.manifest.parameters if p.type != "trigger" and not _routes(inst, p)]

    def _now_value(self, inst, p):
        """Where parameter p is set, as a reset compares it (host locked): the last change waiting
        for its quantize or held for Take, else its target; FOLLOWS while it follows the host."""
        waiting = [value for _, q, pid, value in self._queued if q is inst and pid == p.id]
        held = self._held.get(id(inst), (inst, {}))[1]
        if p.id in held:
            return held[p.id]
        if waiting:
            return waiting[-1]
        if p.follows and p.id not in inst.values.overrides:
            return FOLLOWS
        return inst.values.targets[p.id]

    def _put_value(self, inst, p, v):
        """Set p to v (FOLLOWS: following the host-wide value again) as a hand move (host locked)."""
        if v is FOLLOWS:
            inst.values.overrides.discard(p.id)
            return True
        return self._hand_value(inst, p, [v])

    def reset(self, target, param_id=None):
        """Put parameters back to their values in the patch as last opened or saved (saved_value),
        as /lumensynth/<target>[/<param>]/reset does: one parameter of instance `target`, or with
        no param_id every parameter of it, or of each member of Group `target`; a Group's Control's
        id as param_id is its parameter. One step of Undo ("Reset Pattern 3"), none when nothing
        changes; values glide and wait for their quantize as a hand move's, and a Matrix's
        crosspoints and Triggers are left as they are. Returns how many parameters it changed.
        Raises ValueError: no such instance, Group or parameter, a Trigger or crosspoint named, or
        an instance the patch as saved hasn't (added since)."""
        with self.lock:
            if self.graph is None:
                raise ValueError("no patch loaded")
            found = self._reset_targets(str(target), param_id)
            changes = self._reset(*found)
        if changes:
            self._changed()
        return changes

    def _reset_targets(self, target, param_id):
        """([(instance, parameter)], label) a reset of `target` (and param_id) puts back (host
        locked). Raises ValueError as reset does."""
        group = groups_module.find(self.fields, target) if self._instance(target) is None else None
        if param_id is not None:
            inner = groups_module.target(self.fields, target, str(param_id)) if group is not None else None
            iid, pid = inner if inner is not None else (target, str(param_id))
            inst = self._known_instance(iid)
            p = inst.manifest.parameter(pid)
            if p is None:
                raise ValueError(f"{inst.name} has no parameter {pid!r}")
            if p.type == "trigger":
                raise ValueError(f"{inst.name}'s {p.name or p.id} is a Trigger: it has no value to reset")
            if _routes(inst, p):
                raise ValueError(f"{inst.name}'s {p.name or p.id} routes the Matrix: a reset doesn't route it")
            return [(inst, p)], f"Reset {inst.name} {p.name or groups_module.readable(p.id)}"
        if group is not None:
            members = [self._instance(m) for m in group.get("members", [])]
            return ([(inst, p) for inst in members if inst is not None for p in self._resettable(inst)],
                    f"Reset {group.get('name') or group['id']}")
        inst = self._known_instance(target)
        return [(inst, p) for p in self._resettable(inst)], f"Reset {inst.name}"

    def _reset(self, params, label):
        """reset's work (host locked): how many of `params` it changed, recorded as one step."""
        changes, missing = [], set()
        for inst, p in params:
            try:
                saved = self.saved_value(inst.id, p.id)
            except KeyError:
                missing.add(inst.name)          # added since: nothing to go back to
                continue
            was = self._now_value(inst, p)
            if saved is not FOLLOWS and was is not FOLLOWS:
                v = inst.values.coerce(p, [saved])
                if v is None or v == inst.values.coerce(p, [was]):
                    continue
            elif saved is was:
                continue
            if self._put_value(inst, p, saved):
                changes.append((inst.id, p.id, was, saved))
        if params and len(missing) == len({inst.id for inst, _ in params}):
            raise ValueError(f"{', '.join(sorted(missing))} isn't in the patch as saved: nothing to reset it to")
        if changes:
            self._graph_history.record_values(label, changes)
        return len(changes)

    def _reset_message(self, name, args):
        """/lumensynth/<instance>/<param>/reset, /lumensynth/<instance or Group>/reset (reset),
        else None: a parameter called reset keeps its address (Feedback's Trigger)."""
        parts = name.split("/")[1:]
        if len(parts) not in (3, 4) or "/" + parts[0] != PREFIX or parts[-1] != RESET:
            return None
        if len(parts) == 3:
            inst = self._instance(parts[1])
            if inst is not None and inst.manifest.parameter(RESET) is not None:
                return None
            if inst is None and (groups_module.find(self.fields, parts[1]) is None
                                 or groups_module.target(self.fields, parts[1], RESET) is not None):
                return None
        elif self.resolve(PREFIX + "/" + "/".join(parts[1:3])) is None:
            return None
        if args and (args[0] is False or first_number(args) == 0):
            return True, ""                     # a button's release
        try:
            found = self._reset_targets(parts[1], parts[2] if len(parts) == 4 else None)
            self._reset(*found)
        except ValueError as e:
            return False, str(e)
        return True, ""

    # ------------------------------------------------------------ Copy to, Swap values with, Reset to defaults (#144)
    def copy_values(self, source, target):
        """Copy to…: instance `target` takes instance `source`'s state (instance_values.py: values,
        field depths, per-beat rates, modulators; not wires or names). One step of Undo, none when
        nothing changes; values glide and wait for their quantize as a hand move's. Returns whether
        anything changed. Raises ValueError: no such instance, the same one, or another module."""
        with self.lock:
            a, b = self._value_pair(source, target)
            changed = self._record_states(instance_values.menu_label(instance_values.COPY_TO, a.name, b.name),
                                          {b.id: self._state(a)})
        if changed:
            self._changed()
        return changed

    def swap_values(self, a, b):
        """Swap values with…: instances `a` and `b` take each other's state, as copy_values carries
        it, in one step of Undo. Returns whether anything changed. Raises ValueError as copy_values."""
        with self.lock:
            a, b = self._value_pair(a, b)
            changed = self._record_states(instance_values.menu_label(instance_values.SWAP_WITH, a.name, b.name),
                                          {a.id: self._state(b), b.id: self._state(a)})
        if changed:
            self._changed()
        return changed

    def reset_to_defaults(self, target):
        """Reset to defaults: the instance as a new one of its module starts (instance_values.default:
        every parameter its default, no depths, per-beat rates or modulators, and the module's
        whole range and glide times: no Ranges or glides of the patch's), in one step of Undo.
        Not reset (#652), which goes back to the patch as saved. Returns whether anything changed.
        Raises ValueError for no such instance."""
        with self.lock:
            inst = self._known_instance(str(target))
            fresh = instance_values.default(inst.manifest, lambda p: _routes(inst, p))
            changed = self._record_states(instance_values.menu_label(instance_values.DEFAULTS, inst.name),
                                          {inst.id: fresh})
        if changed:
            self._changed()
        return changed

    def copy_settings(self, source):
        """Copy settings (#866): keep instance `source`'s state, as copy_values carries it, as it is
        now, for paste_settings; kept until the next copy, across patches. Raises ValueError: no such
        instance."""
        with self.lock:
            inst = self._known_instance(str(source))
            self._copied_settings = {"name": inst.name, "module": inst.manifest.name,
                                     "module_id": inst.manifest.id, "state": self._state(inst)}

    def paste_settings(self, targets):
        """Paste settings: each instance of `targets` (ids) that is of the copied one's module takes
        its state, in one step of Undo, none when nothing changes; the others, a Group among them, are
        left alone. {"pasted": [ids], "skipped": [names], "message": what it did, in words}. Raises
        ValueError, changing nothing: nothing copied, no such box, or none of that module."""
        with self.lock:
            if self._copied_settings is None:
                raise ValueError("No settings to paste: use Copy settings on a box first")
            copied, fits, skipped = self._copied_settings, [], []
            for target in dict.fromkeys(str(t).lower() for t in targets):
                group = groups_module.find(self.fields, target) if self._instance(target) is None else None
                inst = self._known_instance(target) if group is None else None
                if inst is not None and inst.manifest.id == copied["module_id"]:
                    fits.append(inst)
                else:
                    skipped.append(inst.name if inst is not None else group.get("name") or group["id"])
            left = f"not {copied['module']}: {', '.join(skipped)}"
            if not fits:
                raise ValueError(f"Nothing pasted, {left}" if skipped else "Nothing pasted: select a box first")
            changed = self._record_states(instance_values.paste_label(copied["name"], [i.name for i in fits]),
                                          {i.id: copied["state"] for i in fits})
        if changed:
            self._changed()
        onto = fits[0].name if len(fits) == 1 else f"{len(fits)} boxes"
        message = (f"Pasted {copied['name']}'s settings onto {onto}" if changed
                   else f"Nothing to change: {onto} had {copied['name']}'s settings already")
        return {"pasted": [i.id for i in fits], "skipped": skipped,
                "message": message + (f". Skipped, {left}" if skipped else "")}

    def narrowed_ranges(self, name=None):
        """Every Range the running patch (called `name`) narrows, as text (narrowed_ranges.py); "" for none."""
        with self.lock:
            found = [(i.id, i.manifest, dict(i.values.ranges)) for i in self.graph.instances.values()] if self.graph else []
        return narrowed_ranges_module.text(narrowed_ranges_module.find(found), name)

    def copied(self):
        """What Copy settings keeps, for the page's menus: {"settings": {"name", "module"} or None,
        "parameter": {"name", "type"} or None}."""
        with self.lock:
            s, p = self._copied_settings, self._copied_parameter
            return {"settings": {k: s[k] for k in ("name", "module")} if s else None,
                    "parameter": {k: p[k] for k in ("name", "type")} if p else None}

    def copy_parameter(self, source, param_id):
        """Copy parameter settings (#866): keep one parameter's value, modulator and Range as they are
        now, for paste_parameter, as copy_settings does an instance's. Raises ValueError: no such
        instance or parameter, or one a copy doesn't carry (a Trigger, a text, Bypass, a crosspoint)."""
        with self.lock:
            inst, p = self._copyable(source, param_id)
            value = self._now_value(inst, p)
            self._copied_parameter = {
                "name": self._param_name(inst, p), "type": p.type, "follows": p.follows if value is FOLLOWS else None,
                "value": copy.deepcopy(self.graph.values(inst)[p.id] if value is FOLLOWS else value),
                "mod": inst.values.mod_settings().get(p.id), "range": inst.values.range_settings().get(p.id)}

    def paste_parameter(self, target, param_id):
        """Paste parameter settings: a parameter of the copied one's type, of any module, takes its
        value, modulator (or none) and Range (or none: its module's whole range), in one step of
        Undo, none when nothing changes. The value is in real units; where the two parameters' ranges
        differ, Values.fit brings both inside the target's. {"note": how the value differs from the
        copied one, "" when it doesn't}. Raises ValueError, changing nothing: nothing copied, a
        parameter copy_parameter refuses, another type, or a choice the target hasn't."""
        with self.lock:
            copied = self._copied_parameter
            if copied is None:
                raise ValueError("No parameter settings to paste: use Copy parameter settings first")
            inst, p = self._copyable(target, param_id)
            name = self._param_name(inst, p)
            if p.type != copied["type"]:
                raise ValueError(f"{copied['name']} is a {copied['type']} and {name} a {p.type}: "
                                 "a parameter's settings go only onto one of its type")
            value, span, note = copied["value"], None, ""
            if p.type == "float":
                value, span = inst.values.fit(p, value, copied["range"])
            elif inst.values.coerce(p, [value]) is None:
                raise ValueError(f"{name} has no choice {value!r}")
            if copied["follows"] and copied["follows"] == p.follows:
                value = FOLLOWS
            elif value != copied["value"]:
                note = f"{name} is set to {value:g}, the nearest it takes to {copied['value']:g}"
            changed = self._record_states(instance_values.parameter_label(copied["name"], name), {inst.id: {
                "only": p.id, "params": {p.id: value}, "mods": {p.id: copied["mod"]} if copied["mod"] else {},
                "ranges": {p.id: span} if span else {}}})
        if changed:
            self._changed()
        return {"note": note}

    def _copyable(self, target, param_id):
        """(instance, parameter) as a parameter's copy and paste name them (host locked). Raises ValueError."""
        inst = self._known_instance(str(target))
        p = inst.manifest.parameter(str(param_id))
        instance_values.check_parameter(inst, p, param_id, self._carried(inst))
        return inst, p

    @staticmethod
    def _param_name(inst, p):
        return f"{inst.name} {p.name or groups_module.readable(p.id)}"

    def _value_pair(self, a, b):
        """The two instances a copy or swap names (host locked). Raises ValueError."""
        if self.graph is None:
            raise ValueError("no patch loaded")
        a, b = self._known_instance(str(a)), self._known_instance(str(b))
        instance_values.check(a, b)
        return a, b

    def _carried(self, inst):
        return instance_values.carried(inst.manifest, lambda p: _routes(inst, p))

    def _parameter_state(self, inst, pid):
        """The part of inst's state that is parameter pid's: its value, modulator and Range (host locked)."""
        v = inst.values
        return {"only": pid, "params": {pid: copy.deepcopy(self._now_value(inst, inst.manifest.parameter(pid)))},
                "mods": {k: m for k, m in v.mod_settings().items() if k == pid},
                "ranges": {k: r for k, r in v.range_settings().items() if k == pid}}

    def _state(self, inst, controls=False):
        """Instance inst's state as instance_values.py has it (host locked): each value where it is
        set (_now_value: waiting for its quantize or held for Take included). `controls`: its
        Ranges and glide times too (what Reset to defaults clears, and so its undo step keeps)."""
        v = inst.values
        state = {"params": {p.id: copy.deepcopy(self._now_value(inst, p)) for p in self._carried(inst)},
                 "depth": dict(v.depths), "per_beat": sorted(v.per_beat), "mods": v.mod_settings()}
        if controls:
            state.update(ranges=v.range_settings(), glide=dict(v.glide_override))
        return state

    def _put_state(self, inst, state):
        """Give instance inst a state (host locked): a value as a hand move sets it, skipping one
        already there and one its module hasn't; the rest as a Preset recall does. Whether
        anything changed."""
        v, changed = inst.values, False
        only = state.get("only")
        if only is not None:                            # one parameter's: the rest as it is now
            state = {"params": state["params"], "depth": {}, "per_beat": v.per_beat,
                     "mods": {**{k: m for k, m in v.mod_settings().items() if k != only}, **state["mods"]},
                     "ranges": {**{k: r for k, r in v.range_settings().items() if k != only}, **state["ranges"]}}
        if "ranges" in state and state["ranges"] != v.range_settings():     # before the values it clamps
            for pid in list(v.ranges):
                v.set_range(pid, [])
            for pid, span in state["ranges"].items():
                v.set_range(pid, list(span))
            changed = True
        if "glide" in state and state["glide"] != v.glide_override:        # before the values that glide
            for pid in list(v.glide_override):
                v.set_glide(pid, [])
            for pid, seconds in state["glide"].items():
                v.set_glide(pid, [seconds])
            changed = True
        for p in self._carried(inst):
            if p.id not in state["params"]:
                continue
            want, was = state["params"][p.id], self._now_value(inst, p)
            if want is FOLLOWS or was is FOLLOWS:
                if want is was:
                    continue
            else:
                coerced = v.coerce(p, [want])
                if coerced is None or coerced == v.coerce(p, [was]):
                    continue
            changed = self._put_value(inst, p, want) or changed
        for pid, d in state["depth"].items():
            if v.depths.get(pid) != d:
                changed = v.set_depth(pid, [d]) or changed
        rates = {p.id for p in inst.manifest.parameters if p.rate}
        per_beat = {k for k in state["per_beat"] if k in rates}
        if per_beat != v.per_beat:
            v.per_beat, changed = per_beat, True
        mods = {pid: m for pid, m in state["mods"].items()     # those its module has (rows grown apart)
                if v.modulatable(inst.manifest.parameter(pid))}
        now = v.mod_settings()
        for pid in {**now, **mods}:                     # one that stays the same runs on
            if mods.get(pid) != now.get(pid):
                v.put_mod(pid, mods.get(pid))
                changed = True
        self._stop_fade(inst, only)                     # as a hand on its values would
        return changed

    def _record_states(self, label, wanted):
        """Give each instance id of `wanted` its state, as one step of Undo (host locked), each
        state taken before any is put (a swap). The step keeps only those it changed, so its Undo
        leaves the others as they are then. Whether anything changed (no step if not)."""
        before = {}
        for iid, state in wanted.items():
            inst = self.graph.instances[iid]
            before[iid] = (self._parameter_state(inst, state["only"]) if "only" in state
                           else self._state(inst, controls="ranges" in state))
        changed = [iid for iid, state in wanted.items() if self._put_state(self.graph.instances[iid], state)]
        if changed:
            self._graph_history.record_states(label, [(iid, before[iid], copy.deepcopy(wanted[iid]))
                                                      for iid in changed])
        return bool(changed)

    def _values_message(self, name, args):
        """/lumensynth/<instance>/copy_to <other>, /lumensynth/<instance>/swap_with <other> and
        /lumensynth/<instance>/defaults, else None: a parameter of that name keeps its address."""
        parts = name.strip("/").split("/")
        if not (len(parts) == 3 and parts[0] == PREFIX.strip("/") and parts[2] in instance_values.ACTIONS):
            return None
        inst = self._instance(parts[1])
        if inst is None or inst.manifest.parameter(parts[2]) is not None:
            return None
        action = parts[2]
        try:
            if action == instance_values.DEFAULTS:
                if args and (args[0] is False or first_number(args) == 0):
                    return True, ""                 # a button's release
                self.reset_to_defaults(inst.id)
                return True, ""
            if len(args) != 1 or not isinstance(args[0], str):
                return False, "not another instance's id"
            (self.copy_values if action == instance_values.COPY_TO else self.swap_values)(inst.id, args[0])
        except ValueError as e:
            return False, str(e)
        return True, ""

    def _left_out(self, inst, p, suffix, args):
        """Whether a control message routes an input into a Matrix's output that its Filter leaves
        out (matrix.offers): one the host refuses, confirmed or not."""
        if not _crosspoint(inst, p) or suffix not in VALUE_SUFFIXES:
            return False
        v = inst.values.coerce(p, [a for a in args if not _confirm(a)], suffix in NORM_SUFFIXES)
        return v is not None and not matrix_module.offers(inst, p.id, v)

    def _unconfirmed(self, inst, p, suffix, args):
        """Whether a control message sets a Matrix's crosspoint to a Feedback crosspoint
        (matrix.feedback) without "confirm" after its value: one the host refuses. Its Range,
        glide, depth and modulation settings route nothing, so they are never asked."""
        if not _crosspoint(inst, p) or suffix not in VALUE_SUFFIXES or any(map(_confirm, args)):
            return False
        v = inst.values.coerce(p, args, suffix in NORM_SUFFIXES)
        if not v:
            return False
        pending = {pid: value for _, q, pid, value in self._queued if q is inst}
        held = self._held.get(id(inst), (inst, {}))[1]
        return matrix_module.needs_confirming(inst, self.graph.instances, p.id, v, pending, held)

    def _host_message(self, address, args):
        """The host-level messages (patch load, the Stage white, the master clock's and the
        Resolume check's settings), then whatever a clock source takes (Pulse's /beat, ...).
        None if it isn't one, else (whether it was applied, why not)."""
        name = address_key(address)
        if name == PATCH_LOAD:
            return self._load_message(args)
        if name == CANVAS_ADDRESS:
            return self._canvas_message(args)
        preset = self._preset_message(name, args)
        if preset is not None:
            return preset
        salvo = self._salvo_message(name, args)
        if salvo is not None:
            return salvo
        labelled = self._label_message(name, args)
        if labelled is not None:
            return labelled
        filtering = self._filter_message(name, args)
        if filtering is not None:
            return filtering
        ptz = self._ptz_message(name, args)
        if ptz is not None:
            return ptz
        look = self._look_message(name, args)
        if look is not None:
            return look
        swapped = self._swap_message(name, args)
        if swapped is not None:
            return swapped
        pick = self._pick_message(name, args)
        if pick is not None:
            return pick
        mapped = self._mapping_message(name, args)
        if mapped is not None:
            return mapped
        values = self._values_message(name, args)
        if values is not None:
            return values
        reset = self._reset_message(name, args)
        if reset is not None:
            return reset
        if name in edits_module.ADDRESSES:
            return self._edit_message(name, args)
        if name in (group_library_module.PLACE_ADDRESS, group_library_module.SAVE_ADDRESS):
            return self._library_message(name, args)
        order = self._order_message(name, args)
        if order is not None:
            return order
        if name.startswith(PREFIX + "/") and name.endswith(NAME_SUFFIX) and name.count("/") == PREFIX.count("/") + 2:   # /lumensynth/<instance>/name
            if len(args) != 1 or not isinstance(args[0], str):
                return False, "not a name"
            iid = name[len(PREFIX) + 1:-len(NAME_SUFFIX)]
            try:
                self.apply_edits([{"op": edits_module.NAME, "id": iid, "name": args[0]}])
            except ValueError as e:
                return False, str(e)
            return True, ""
        if name.startswith(PREFIX + "/") and name.endswith(short_labels.SUFFIX) and name.count("/") == PREFIX.count("/") + 2:
            if len(args) != 1 or not isinstance(args[0], str):     # /lumensynth/<instance>/short_label
                return False, "not a short label"
            iid = name[len(PREFIX) + 1:-len(short_labels.SUFFIX)]
            now = self.short_labels().get(iid)
            try:
                if now is not None and short_labels.text(args[0]) == now:
                    return True, ""                 # what it is already (a controller echoing feedback): kept as it is
                self.apply_edits([{"op": short_labels.OP, "id": iid, short_labels.FIELD: args[0]}])
            except ValueError as e:
                return False, str(e)
            return True, ""
        if name == MEASURE_SEND:
            return self._measure_send(args)
        if name.startswith(MEASURE_TRIGGER):
            return self._measure_trigger(name[len(MEASURE_TRIGGER):], args)
        if name == FULL_SCREEN_TOGGLE:
            try:
                self._toggle_projectors()
            except ValueError as e:                         # a kept screen map_screen won't take
                return False, str(e)
            return True, ""
        if name == BLACKOUT_ADDRESS:
            return self._blackout_message(args)
        if name in (UNDO_ADDRESS, REDO_ADDRESS):
            try:
                self.undo() if name == UNDO_ADDRESS else self.redo()
            except ValueError as e:                         # nothing to undo, or it no longer applies
                return False, str(e)
            return True, ""
        if name.startswith(transport_module.ADDRESS):
            done = self.transport.handle(name[len(transport_module.ADDRESS):], args)
            if done is not None:
                return done
        if name.startswith(cues_module.ADDRESS):
            done = self.cue_list.handle(name[len(cues_module.ADDRESS):], args, cues_module.of(self.fields))
            if done is not None:
                return done
        if name == STAGE_WHITE_ADDRESS:
            v = first_number(args)
            if v is not None:
                self.stage_white = v
            return v is not None, NOT_A_VALUE
        slot = saved_colours_module.number_at(name)
        if slot is not None:
            colour = colour_of(args)
            if colour is not None:
                self.saved_colours[slot] = colour
            return colour is not None, NOT_A_VALUE
        if name in TEMPO_TRIGGERS:
            if args and (args[0] is False or first_number(args) == 0):
                return True, ""             # a button's release (Pulse, too, takes only a 1)
            factor = {HALVE_TEMPO: 0.5, DOUBLE_TEMPO: 2.0}.get(name)
            if factor is not None and self.clock.scaled_tempo(self.time, factor) is None:
                return False, "the tempo would be outside 20-500 BPM"
            # Sent to Pulse (#532), a press guides its detection and Pulse moves Link's session
            # itself: given to Link's peers too, Pulse's ÷2 and Link's would halve it twice
            share = not self.pulse_out.press(TEMPO_TRIGGERS[name])
            if name == TAP:
                at = self.time if self._arrived is None else self._arrived
                self.clock.tap_tempo(at, share)     # Link, leading, takes the tempo to its peers
            elif name == RESYNC:
                self.clock.resync()
            else:
                self.clock.scale_tempo(self.time, factor, share)
            return True, ""
        if name in TEMPO_STEPS:
            if args and (args[0] is False or first_number(args) == 0):
                return True, ""             # a button's release
            step = TEMPO_STEPS[name]
            if self.clock.scaled_tempo(self.time, step=step) is None:
                return False, "the tempo would be outside 20-500 BPM"
            self.clock.scale_tempo(self.time, step=step)
            return True, ""
        if name == QUANTIZE_ADDRESS:
            when = str(args[0]).lower() if args else None
            if when in QUANTIZE:
                self.clock.quantize = when
            return when in QUANTIZE, NOT_A_VALUE
        if name == BEATS_PER_BAR:
            n = whole(args[0]) if args else None
            return n is not None and self.clock.set_beats_per_bar(n), NOT_A_VALUE
        if name == RESTART_ON_BAR:
            n = whole(args[0]) if args else None
            if n in (0, 1):
                self.clock.restart = bool(n)
            return n in (0, 1), NOT_A_VALUE
        if name == LINK_ADDRESS:
            n = whole(args[0]) if args else None
            return n in (0, 1) and self.set_link(bool(n)), NOT_A_VALUE
        if name == FRAME_RATE_ADDRESS:
            if len(args) != 1:
                return False, NOT_A_VALUE
            try:
                self.set_frame_rate({"rate": args[0]})
            except ValueError as e:
                return False, str(e)
            return True, ""
        if name == CLOCK_PRIORITY:
            ok = bool(args) and all(isinstance(a, str) for a in args)
            if ok:
                self.clock.set_priority(args)
            return ok, NOT_A_VALUE
        setters = {RESOLUME_ADDRESS: self.resolume.set_address, RESOLUME_PORT: self.resolume.set_port,
                   RESOLUME_LISTEN_PORT: self.resolume.set_listen_port}
        if name in setters:
            return len(args) == 1 and setters[name](args[0]), NOT_A_VALUE
        if source := self.clock.handle(address, args, self.time):
            return True, "" if source is self.clock.tap else MOVES      # (a tap is a person's: shown at once)
        return None

    def _blackout_message(self, args):
        """/lumensynth/blackout [<1|0>]: the master Blackout on or off; no argument toggles
        (host locked). A controller's toggle sends 1.0 or 0.0, an OSCQuery client's T or F."""
        if not args:
            self.blackout.toggle(self.clock.beat)
            return True, ""
        v = int(args[0]) if isinstance(args[0], bool) else first_number(args)
        if v not in (0, 1) or len(args) != 1:
            return False, NOT_A_VALUE
        self.blackout.set(bool(v), self.clock.beat)
        return True, ""

    def set_pulse(self, doc):
        """Send tap, ÷2, ×2 and Resync to Pulse as `doc` says ({"on", "host", "port",
        "addresses"}: settings.check_pulse) and keep it in the settings folder. Returns the
        setting; raises ValueError for one that won't do. Pulse's host name is looked up on a
        thread of its own (pulse_out.py): a save while it isn't found looks again."""
        doc = settings_module.check_pulse(doc)
        if doc != self.pulse_out.setting or doc["on"] and self.pulse_out.target is None:
            out = PulseOut(doc)             # resolved before it is swapped in
            with self.lock:
                old, self.pulse_out = self.pulse_out, out
                out.sent = old.sent
            old.close()
        if self.folder is not None:
            try:
                settings_module.write_pulse(self.folder, doc)
            except OSError:
                pass
        self._changed()
        return doc

    def set_blackout(self, doc):
        """Set how many beats the Blackout fades over ({"beats"}) and keep it in the settings
        folder. Returns the setting; raises ValueError for one that won't do."""
        with self.lock:
            doc = settings_module.check_blackout({**self.blackout_setting, **doc})
            self.blackout_setting = doc
            self.blackout.beats = doc["beats"]
        if self.folder is not None:
            try:
                settings_module.write_blackout(self.folder, doc)
            except OSError:
                pass
        self._changed()
        return doc

    def _toggle_projectors(self):
        """Every projector that is on, off: the Full Screens, and the Mappings' and Combines'
        projector windows; with none on, the ones it switched off back on, each window on the screen
        it kept (host locked, #967). A window opens and closes by the map_screen edit, which compiles
        nothing, so this works while editing is locked."""
        instances = list(self.graph.instances.values()) if self.graph else []
        full = {i.id: i for i in instances if "fullscreen" in i.manifest.services}
        screens = projector_list_module.stored_screens(instances)
        on = projector_list_module.switched_on(instances, screens)
        chosen = on or [i.id for i in instances if i.id in self._projectors_off]
        edits = [{"op": mapping_module.MAP_SCREEN, "id": iid,
                  "screen": None if on else projector_list_module.as_edit(screens[iid])}
                 for iid in chosen if iid in screens]
        if edits:
            self.apply_edits(edits)     # first: if it can't apply, nothing has changed
        for iid in chosen:
            if iid in full:
                full[iid].values.set("on", [0 if on else 1])
        self._projectors_off = on

    def guard_full_screens(self):
        """The app is starting with its own window: a Full Screen restored on the display that
        window is on is switched off rather than opened (screens.Screens.guard_startup)."""
        self.sends.screens.guard_startup(
            lambda owner: self.apply_control_message(PARAM_ADDRESS.format(instance=owner, param="on"), [0]))

    def _load_message(self, args):
        """/lumensynth/patch/load <path>: open a patch file. The file is read now; the patch
        loads now on the thread that made the host (it owns the GL context), else at the next
        frame (run_frame), which is on that thread."""
        if len(args) != 1 or not isinstance(args[0], str) or not args[0].strip():
            return False, "not a patch file's path"
        try:
            patch = patch_file.read(args[0])
        except (OSError, ValueError) as e:
            return False, f"can't read the patch: {e}"
        if threading.get_ident() != self._gl_thread:
            self._pending_patch = (args[0], patch)
            self._pending_canvas = None                     # a canvas asked for before it: the file's wins
            return True, ""
        try:
            self.load_patch(patch)
        except (ValueError, moderngl.Error) as e:   # ManifestError is a ValueError; moderngl: no room on the card
            return False, f"can't load the patch: {e}"
        return True, ""

    def _canvas_message(self, args):
        """/lumensynth/canvas <width> <height>: run the patch at that canvas (canvas_size), now on
        the thread that made the host, else at the next frame (run_frame), as a patch load is."""
        if len(args) != 2:
            return False, "not a canvas: <width> <height>"
        try:
            size = canvas_size(*args, most=self.max_canvas)
            self.check_unlocked()
        except ValueError as e:                             # ManifestError is a ValueError
            return False, str(e)
        if threading.get_ident() != self._gl_thread:
            self._pending_canvas = size
            return True, ""
        return self._resize(size)

    def canvas_cost(self, size):
        """What a canvas of `size` (width, height) takes in graphics memory, for the canvas dialog:
        {"says": what one picture wire holds at the Quality in use, "warning": why the running
        patch's pictures may not fit what the card has free, or None}. It warns only."""
        with self.lock:
            level = quality_module.LEVELS[self.quality]
            says = (f"Each picture wire holds {_mib(texture_bytes(size, level.wires))} of graphics memory at this "
                    f"size (Quality {level.name}).")
            warning = None
            if self.graph is not None and size[0] * size[1] > self.size[0] * self.size[1]:
                warning = edit_room.canvas_warning(self.graph.canvas_bytes(size), self.memory.free,
                                                   exact=level.wires == "f4") or None
        return {"says": says, "warning": warning}

    def _resize(self, size):
        """The running patch, as it is now, loaded again at canvas `size` (GL thread, locked)."""
        patch = self.patch()
        patch["canvas"] = list(size)
        try:
            self.load_patch(patch, opened=False)
        except (ValueError, moderngl.Error) as e:   # ManifestError is a ValueError; moderngl: no room on the card
            return False, f"can't run the patch at {size[0]} × {size[1]}: {e}"
        return True, ""

    # ------------------------------------------------------------ Triggers
    def triggers(self):
        """Every Trigger the host and the running patch have, as the page lists them:
        [{"address", "instance" (None for the host's own), "trigger", "quantize"}]. quantize is
        "immediate", "next_beat" or "next_bar" (an instance's choice, where its module lets it
        choose). Tap tempo is the host's. A rate's ÷2 and ×2 buttons are listed as
        "<rate>/halve" and "<rate>/double", and a once modulator's start as "<param>/mod/start". A Trigger fired with arguments lists them as "args"
        (a Router's look: its input and the library Group's name; a Group's swap: the name)."""
        with self.lock:
            out = self._host_triggers()
            for inst in (self.graph.instances.values() if self.graph else ()):
                out += self._instance_triggers(inst)
            return out + self._group_triggers()

    def _host_triggers(self):
        """triggers()' own: the host's (locked)."""
        return [*({"address": a, "instance": None, "trigger": t, "quantize": "immediate"}
                  for a, t in TEMPO_NAMES.items()),
                *({"address": a, "instance": None, "trigger": t, "quantize": "immediate"}
                  for a, t in ((UNDO_ADDRESS, graph_history.UNDO), (REDO_ADDRESS, graph_history.REDO))),
                *({"address": cues_module.ADDRESS + t, "instance": None, "trigger": f"cue_{t}", "quantize": "immediate"}
                  for t in (cues_module.TRIGGERS if cues_module.of(self.fields) else ())),
                *({"address": cues_module.ADDRESS + cues_module.START, "instance": None, "trigger": "cue_start",
                   "quantize": "immediate", "args": ["cue"]} for _ in cues_module.of(self.fields)[:1])]

    def _instance_triggers(self, inst):
        """triggers()' of one instance (locked)."""
        out = [{"address": PARAM_ADDRESS.format(instance=inst.id, param=p.id),
                "instance": inst.id, "trigger": p.id, "quantize": self._quantize(inst, p)}
               for p in inst.manifest.triggers]
        for p in inst.manifest.parameters:      # a rate's ÷2 and ×2 buttons
            if p.rate:
                out += [{"address": PARAM_ADDRESS.format(instance=inst.id, param=p.id) + "/" + s,
                         "instance": inst.id, "trigger": f"{p.id}/{s}", "quantize": "immediate"}
                        for s in SCALES]
        for pid, mod in inst.values.mods.items():   # a once's start
            if getattr(mod, "shape", None) == ONCE:
                out.append({"address": PARAM_ADDRESS.format(instance=inst.id, param=pid) + "/mod/" + MOD_START,
                            "instance": inst.id, "trigger": f"{pid}/mod/{MOD_START}", "quantize": "immediate"})
        if is_bus_router(inst):                 # the Look alias: fired with its input and name
            out.append({"address": LOOK_ADDRESS.format(instance=inst.id), "instance": inst.id,
                        "trigger": LOOK, "quantize": "immediate", "args": ["input", "name"]})
        return out

    def _group_triggers(self):
        """triggers()' of the Groups: Swap, fired with the library Group's name (locked)."""
        return [{"address": SWAP_ADDRESS.format(instance=gid), "instance": gid,
                 "trigger": swap_module.SWAP, "quantize": "immediate", "args": ["name"]}
                for gid in groups_module.ids(self.fields)]

    def _trigger_args(self, addresses):
        """{address: the arguments its Trigger is fired with} for those of `addresses` (address_key's
        form) that are Triggers (locked): triggers() asked only of the instances they name. Listing
        all 119 instances' of the show patch took most of a MIDI message's 0.67 ms."""
        if not addresses:
            return {}
        listed = self._host_triggers() + self._group_triggers()
        for name in {a.split("/")[2] for a in addresses if a.count("/") > 2}:
            inst = self._instance(name)
            if inst is not None:
                listed += self._instance_triggers(inst)
        return {address_key(t["address"]): t.get("args", []) for t in listed}

    def fire(self, instance_id, trigger_id, quantize=None):
        """Fire an instance's Trigger, as /lumensynth/<instance>/<trigger> does: it lands on the
        next frame, or the first frame at or past the next beat or bar of the master clock
        (`quantize`, else the Trigger's own). Triggers waiting for the same point land in the
        order they were fired. Raises ValueError for an unknown instance, Trigger or quantize."""
        with self.lock:
            inst = self._instance(instance_id)
            p = inst.manifest.parameter(trigger_id) if inst else None
            if p is None or p.type != "trigger":
                raise ValueError(f"no Trigger {instance_id}/{trigger_id} in the patch")
            if quantize is not None and quantize not in QUANTIZE:
                raise ValueError(f"quantize is one of {QUANTIZE}, not {quantize!r}")
            self._fire(inst, p, quantize)
        self._changed()

    def _tally(self, iid):
        """TALLY's word for instance iid this frame (host locked): on air if an Output sends it,
        previewed if it runs without that (a Viewer's, a Bus router's Preview, or a Full Screen
        whose window isn't on its display: its picture is on no screen), idle otherwise."""
        g = self.graph
        if g is None:
            return TALLY[2]
        if iid in g.aired:
            screen = self.sends.screens.statuses().get(iid)
            return TALLY[1] if screen is not None and not screen["showing"] else TALLY[0]
        return TALLY[1] if iid in g.lit else TALLY[2]

    def tally(self, instance_id):
        """On air, previewed or idle (TALLY): what the page's and a controller's tally show."""
        with self.lock:
            inst = self._instance(instance_id)
            return self._tally(inst.id) if inst is not None else TALLY[2]

    def _waiting(self):
        """The Triggers fired and waiting for their point (host locked): {(id(instance), trigger id)}."""
        return {(id(inst), tid) for _, inst, tid, value in self._queued if value is None}

    def pending(self, instance_id):
        """The ids of an instance's Triggers that were fired and wait for their point (a Take
        armed for the next beat or bar), for the page to show them armed."""
        with self.lock:
            inst = self._instance(instance_id)
            return sorted(tid for key, tid in self._waiting() if inst is not None and key == id(inst))

    def _clock_source(self):
        """The source leading the master clock, by name ("Link"); "" before any does."""
        return CLOCK_NAMES.get(self.clock.leader, self.clock.leader or "")

    def _quantize(self, inst, p):
        """When p lands: a QUANTIZE, its instance's own choice, or the global one's where that is "global"."""
        when = p.quantize if p.quantize in QUANTIZE else inst.values.targets[p.quantize]
        return self.clock.quantize if when == GLOBAL_QUANTIZE else when

    def _fire(self, inst, p, quantize=None, value=None):
        """Queue Trigger p (or, with `value`, a quantized parameter's change) for its point. A
        Take (a Bus router's or a Matrix's: armable) fired again while it waits is called off
        instead, unless it asks for now ("immediate"): two swaps would cancel out anyway, and the
        page and a controller then stop showing it armed at once (scoobiekw/MagicLumenSynth#395). So
        is an Auto waiting for its beat or bar (#167); one that lands at once just fires again."""
        if (value is None and armable(inst, p) and quantize != "immediate"
                and (p.fade is None or self._quantize(inst, p) != "immediate")):
            mine = [q for q in self._queued if q[1] is inst and q[2] == p.id and q[3] is None]
            if mine:
                self._queued = [q for q in self._queued if q is not mine[-1]]
                return True
        quantize = quantize or self._quantize(inst, p)
        beat, bar = self.clock.beat, self.clock.beats_per_bar
        point = {"immediate": -math.inf, "next_beat": math.floor(beat) + 1,
                 "next_bar": (math.floor(beat / bar) + 1) * bar}[quantize]
        self._queued.append((point, inst, p.id, value))
        return True

    def _stop_fade(self, inst, pid=None):
        """A hand set the instance's parameter pid (None: all of them, as a Preset recall does): its
        Auto stops where it is, and an Auto still waiting for its beat or bar is called off, so it
        can't land later and override the hand (host locked)."""
        self.fades.stop(inst, pid)
        fading = lambda tid: getattr(inst.manifest.parameter(tid), "fade", None)    # noqa: E731
        self._queued = [q for q in self._queued if not (q[1] is inst and q[3] is None and fading(q[2])
                                                         and pid in (None, fading(q[2])[0]))]

    def _queue_value(self, inst, p, args, norm=False):
        """A change to a quantized parameter (manifest "quantize"): checked now, and set when
        the master clock reaches its point, in order with the Triggers waiting there."""
        if norm and p.type not in ("float", "choice"):
            return False
        v = inst.values.coerce(p, args, norm)
        return v is not None and self._fire(inst, p, value=v)

    def _hold_value(self, inst, p, args, norm=False):
        """A change to a Matrix's crosspoint while it uses Take: checked now, and held until its
        take Trigger lands (the last change to each crosspoint wins). A change to it still waiting
        for the quantize point from before use take was on is dropped: this one replaces it."""
        if norm and p.type not in ("float", "choice"):
            return False
        v = inst.values.coerce(p, args, norm)
        if v is None:
            return False
        self._held.setdefault(id(inst), (inst, {}))[1][p.id] = v
        self._queued = [q for q in self._queued if not (q[1] is inst and q[2] == p.id)]   # it replaces
        return True

    def _release_held(self, live):
        """Drop what instances that have gone held, and send on, as ordinary quantized changes, what
        a Matrix that has stopped using Take held."""
        for key, (inst, ports) in list(self._held.items()):
            if id(inst) not in live:
                del self._held[key]
            elif not matrix_module.holds(inst):
                del self._held[key]
                for pid, value in ports.items():
                    p = inst.manifest.parameter(pid)
                    if p is not None:
                        self._fire(inst, p, value=value)

    def _land_value(self, inst, pid, value):
        """Set a quantized parameter as its point comes, or its Take: not an input the Matrix's Filter
        has left out of that output since it was picked, unless a Safe Salvo holds it there."""
        safe = matrix_module.is_matrix(inst) and matrix_module.safely_routed(inst, self.salvo_loaded(inst), pid, value)
        return inst.values.set(pid, [value], regardless=safe)

    def _land_triggers(self):
        """Land the Triggers whose point the master clock has reached, in the order they were
        fired: each one's count, as the shader sees it, goes up, and the parameters it swaps
        (manifest "swaps": a Router's Take) swap. Quantized parameter changes land with them. Returns
        the cuts the Bus routers' Programs were given: [(router id, the input it had, its new one)],
        the one it had being CUT_AGAIN for a Take that cuts to the same input again (restart_same)."""
        beat, live = self.clock.beat, set(map(id, self.graph.instances.values()))
        self._release_held(live)
        due = [q for q in self._queued if q[0] <= beat + BEAT_EPSILON]
        self._queued = [q for q in self._queued if q[0] > beat + BEAT_EPSILON and id(q[1]) in live]
        changed, anything = set(), False    # what the listeners hear of (_control_message)
        program, cuts = bus_router.BUSES[0], []
        for _, inst, tid, value in due:
            if id(inst) not in live:        # gone with a patch that loaded since: dropped
                continue
            p = inst.manifest.parameter(tid)
            if p is None:                   # a per-port parameter whose port has gone since
                continue
            was = inst.values.targets[program] if is_bus_router(inst) else None
            if p.type != "trigger":
                if self._land_value(inst, tid, value):
                    changed.add((inst.id, tid))
                    anything = anything or _shapes(inst, p)
                if was is not None and tid == program:
                    cuts.append((inst.id, was, inst.values.targets[program]))
                continue
            inst.values.set(tid, [])
            if p.fade is not None:
                self.fades.start(inst, p, beat)
            if p.swaps:
                a, b = (inst.values.targets[s] for s in p.swaps)
                inst.values.set(p.swaps[0], [b])
                inst.values.set(p.swaps[1], [a])
                changed |= {(inst.id, tid), (inst.id, p.swaps[0]), (inst.id, p.swaps[1])}
                if a == b and inst.values.targets.get(bus_router.RESTART):     # the same input: cut to it again
                    self._retaken.add(inst.id)
                    was = None if was is None else CUT_AGAIN
                if was is not None:
                    cuts.append((inst.id, was, inst.values.targets[program]))
            if tid == matrix_module.TAKE and matrix_module.is_matrix(inst):    # a Matrix's Take
                for pid, value in self._held.pop(id(inst), (inst, {}))[1].items():
                    if inst.manifest.parameter(pid) is not None and self._land_value(inst, pid, value):
                        changed |= {(inst.id, tid), (inst.id, pid)}
            for fn in list(self.trigger_listeners):
                fn(inst.id, tid)
        if changed:
            self._changed(None if anything else changed)
        return cuts

    def _preset_message(self, name, args):
        """/lumensynth/<instance>/preset/save|recall <name>, else None."""
        parts = name.strip("/").split("/")
        if len(parts) != 4 or parts[0] != PREFIX.strip("/") or parts[2] != "preset" or parts[3] not in PRESET_ACTIONS:
            return None
        if len(args) != 1 or not isinstance(args[0], str):
            return False, "not a Preset's name"
        try:
            if parts[3] == "save":
                self.save_preset(parts[1], args[0])
            else:
                self.recall_preset(parts[1], args[0], notify=False)     # apply_control_message notifies
        except (OSError, ValueError) as e:
            return False, str(e)
        return True, ""

    def _order_message(self, name, args):
        """/lumensynth/<compositor>/order <n> <n> ...: its z order, layer numbers bottom first
        (compositor.py); else None (another instance's parameter may be called order)."""
        parts = name.strip("/").split("/")
        if len(parts) != 3 or parts[0] != PREFIX.strip("/") or parts[2] != compositor_module.ORDER:
            return None
        inst = self._instance(parts[1])
        if inst is None or not compositor_module.is_compositor(inst):
            return None
        ports = compositor_module.ports_from_numbers(args)
        if ports is None:
            return False, "not layer numbers"
        try:
            self.apply_edits([{"op": edits_module.ORDER_OP, "id": inst.id, "order": ports}])
        except ValueError as e:
            return False, str(e)
        return True, ""

    def compositor(self, instance_id):
        """A Compositor's layers as the Parameters pane lists them, top first (compositor.stack).
        Raises KeyError for an instance that isn't a Compositor."""
        with self.lock:
            inst = self._instance(instance_id)
            if inst is None or not compositor_module.is_compositor(inst):
                raise KeyError(f"no Compositor {instance_id!r} in the patch")
            return compositor_module.stack(inst, self.graph.instances)

    def _salvo_message(self, name, args):
        """/lumensynth/<matrix>/salvo/save|load|remove <name>, else None."""
        parts = name.strip("/").split("/")
        if len(parts) != 4 or parts[0] != PREFIX.strip("/") or parts[2] != "salvo" or parts[3] not in SALVO_ACTIONS:
            return None
        if len(args) != 1 or not isinstance(args[0], str):
            return False, "not a Salvo's name"
        try:
            {"save": self.save_salvo, "load": self.load_salvo, "remove": self.remove_salvo}[parts[3]](
                parts[1], args[0], notify=False)            # apply_control_message notifies
        except ValueError as e:
            return False, str(e)
        return True, ""

    def _label_message(self, name, args):
        """/lumensynth/<matrix>/label/<output> <text>: the label edit, else None (another
        instance's parameter called label keeps its /label/norm and the rest)."""
        parts = name.strip("/").split("/")
        if len(parts) != 4 or parts[0] != PREFIX.strip("/") or parts[2] != "label" or not matrix_module.is_output(parts[3]):
            return None
        with self.lock:
            inst = self._instance(parts[1])
            if inst is None or not matrix_module.is_matrix(inst):
                return None
        if len(args) != 1 or not isinstance(args[0], str):
            return False, "not a label"
        try:
            with self.lock:
                inst = self._matrix(parts[1])
                if not any(p.id == parts[3] for p in inst.manifest.outputs):
                    raise ValueError(f"{inst.name} has no output {parts[3]!r}")
                text = matrix_module.label_text(args[0])
                iid = inst.id
            self.apply_edits([{"op": edits_module.LABEL, "id": iid, "port": parts[3], "label": text}])
        except ValueError as e:
            return False, str(e)
        return True, ""

    def _filter_message(self, name, args):
        """/lumensynth/<matrix>/filter/<output> <n> <1|0>, .../filter/clear and
        /lumensynth/<matrix>/filterset/save|load|remove <name> (#640), else None."""
        parts = name.strip("/").split("/")
        if len(parts) != 4 or parts[0] != PREFIX.strip("/") or parts[2] not in ("filter", "filterset"):
            return None
        with self.lock:
            inst = self._instance(parts[1])
            if inst is None or not matrix_module.is_matrix(inst):
                return None
        try:
            if parts[2] == "filterset":
                if parts[3] not in SALVO_ACTIONS:
                    return None
                if len(args) != 1 or not isinstance(args[0], str):
                    return False, "not a Filter set's name"
                {"save": self.save_filter_set, "load": self.load_filter_set,
                 "remove": self.remove_filter_set}[parts[3]](parts[1], args[0], notify=False)
            elif parts[3] == FILTER_CLEAR:
                self.set_filter(parts[1], None, notify=False)
            elif matrix_module.is_output(parts[3]):
                ok = (len(args) == 2 and all(isinstance(a, (int, float)) and not isinstance(a, bool) for a in args)
                      and math.isfinite(args[0]))
                if not ok:
                    return False, "a Filter's message is <input number> <1 checked | 0 unchecked>"
                self.check_input(parts[1], parts[3], int(round(args[0])), bool(args[1]), notify=False)
            else:
                return None
        except ValueError as e:
            return False, str(e)
        return True, ""

    def check_input(self, instance_id, port, n, checked, notify=True):
        """Check or uncheck input number n in a Matrix's output `port` Filter (matrix.py): the output
        doesn't offer an unchecked input, and refuses it. Raises ValueError: not a Matrix,
        no such output, or no such input."""
        with self.lock:
            inst = self._matrix(instance_id)
            if not any(p.id == port for p in inst.manifest.outputs):
                raise ValueError(f"{inst.name} has no output {port!r}")
            if not any(p.number == n for p in inst.manifest.inputs):
                raise ValueError(f"{inst.name} has no input {n}")
            kept = matrix_module.filtered(inst)
            off = set(kept.get(port, ())) - {n} if checked else set(kept.get(port, ())) | {n}
            kept[port] = sorted(off)
            self._keep_filter(inst, kept)
        if notify:
            self._changed()

    def set_filter(self, instance_id, kept, notify=True):
        """Make a Matrix's whole Filter `kept` ({output port: [unchecked input numbers]}; None or {}:
        every input checked). Raises ValueError: not a Matrix."""
        with self.lock:
            self._keep_filter(self._matrix(instance_id), matrix_module._filter_of(kept or {}))
        if notify:
            self._changed()

    def _keep_filter(self, inst, kept):
        kept = {port: ns for port, ns in kept.items() if ns}
        if kept:
            inst.extra[matrix_module.FILTER] = kept
        else:
            inst.extra.pop(matrix_module.FILTER, None)

    def save_filter_set(self, instance_id, name, notify=True):
        """Keep a Matrix's Filter as its Filter set `name`, replacing one of that name. Raises
        ValueError: not a Matrix, or not a name (as a Salvo's)."""
        with self.lock:
            inst = self._matrix(instance_id)
            name = matrix_module.salvo_name(name)
            kept = matrix_module.filter_sets(inst)
            kept[name] = matrix_module.filtered(inst)
            inst.extra[matrix_module.FILTER_SETS] = kept
            self._filter_set_loaded[id(inst)] = (inst, name)        # what the Filter is now
        if notify:
            self._changed()

    def load_filter_set(self, instance_id, name, notify=True):
        """Make a Matrix's Filter its Filter set `name`'s. Raises ValueError: not a Matrix, or no
        Filter set of that name."""
        with self.lock:
            inst = self._matrix(instance_id)
            name = name.strip() if isinstance(name, str) else name
            kept = matrix_module.filter_sets(inst).get(name)
            if kept is None:
                raise ValueError(f"{inst.name} has no Filter set {name!r}")
            self._keep_filter(inst, kept)
            self._filter_set_loaded[id(inst)] = (inst, name)
        if notify:
            self._changed()

    def filter_set_loaded(self, inst):
        """The name of the Filter set a Matrix instance loaded (or saved) last, "" for none. Host locked."""
        was, name = self._filter_set_loaded.get(id(inst), (None, ""))
        return name if was is inst else ""

    def remove_filter_set(self, instance_id, name, notify=True):
        """Remove a Matrix's Filter set. Raises ValueError: not a Matrix, or no Filter set of that name."""
        with self.lock:
            inst = self._matrix(instance_id)
            kept = matrix_module.filter_sets(inst)
            name = name.strip() if isinstance(name, str) else name
            if kept.pop(name, None) is None:
                raise ValueError(f"{inst.name} has no Filter set {name!r}")
            if self._filter_set_loaded.get(id(inst), (None, None))[1] == name:
                del self._filter_set_loaded[id(inst)]
            if kept:
                inst.extra[matrix_module.FILTER_SETS] = kept
            else:
                inst.extra.pop(matrix_module.FILTER_SETS, None)
        if notify:
            self._changed()

    def _ptz_message(self, name, args):
        """/lumensynth/<ptz>/ptz/<action> ...: PtzService.action, else None."""
        parts = name.strip("/").split("/")
        if len(parts) != 4 or parts[0] != PREFIX.strip("/") or parts[2] != "ptz" or parts[3] not in PTZ_ACTIONS:
            return None
        with self.lock:
            inst = self._instance(parts[1])
            service = next((s for s in (inst.services if inst else ()) if isinstance(s, PtzService)), None)
            if service is None:
                return False, f"{parts[1]!r} isn't a PTZ"
            try:
                service.action(inst, parts[3], list(args))
            except (ValueError, OSError) as e:
                service.note = str(e)
                return False, str(e)
        return True, ""

    def _matrix(self, instance_id):
        inst = self._known_instance(instance_id)
        if not matrix_module.is_matrix(inst):
            raise ValueError(f"{instance_id!r} isn't a Matrix router")
        return inst

    def save_salvo(self, instance_id, name, notify=True):
        """Save a Matrix's Salvo (matrix.py), replacing one of that name: the crosspoint changes
        held for Take, or with none held, every output's routing as it stands. Returns {output
        port: input number}. Raises ValueError: not a Matrix, or not a Salvo's name."""
        with self.lock:
            inst = self._matrix(instance_id)
            name = matrix_module.salvo_name(name)
            held = self._held.get(id(inst), (inst, {}))[1]
            ports = held or {p.id: inst.values.targets[p.id] for p in inst.manifest.outputs}
            ports = {pid: int(round(v)) for pid, v in ports.items()}
            kept = matrix_module.salvos(inst)
            kept[name] = ports
            inst.extra[matrix_module.SALVOS] = kept
        if notify:
            self._changed()
        return ports

    def load_salvo(self, instance_id, name, notify=True):
        """Load a Matrix's Salvo: held for Take while its use_take is on, else applied at once
        (not waiting for the quantize point). A crosspoint whose output the Matrix no longer has
        is passed over, and one whose input the Filter leaves out of that output (matrix.offers),
        unless it is a Safe Salvo. Raises ValueError: not a Matrix, or no Salvo of that name."""
        with self.lock:
            inst = self._matrix(instance_id)
            ports = matrix_module.salvos(inst).get(name.strip() if isinstance(name, str) else name)
            if ports is None:
                raise ValueError(f"{inst.name} has no Salvo {name!r}")
            hold, safe = matrix_module.holds(inst), matrix_module.is_safe(name)
            for pid, n in ports.items():
                p = inst.manifest.parameter(pid)
                if p is None or p.port is None or p.port[0] != matrix_module.CROSSPOINT:
                    continue
                if not safe and not matrix_module.offers(inst, pid, n):
                    continue
                if hold:
                    self._hold_value(inst, p, [n])
                else:
                    self._queued = [q for q in self._queued if not (q[1] is inst and q[2] == pid)]
                    inst.values.set(pid, [n], regardless=safe)
            self._salvo_loaded[id(inst)] = (inst, name.strip())  # its light (controls), held or applied
        if notify:
            self._changed()

    def salvo_loaded(self, inst):
        """The name of the Salvo a Matrix instance loaded last, "" for none since it was made (a patch
        opened). Host locked."""
        was, name = self._salvo_loaded.get(id(inst), (None, ""))
        return name if was is inst else ""

    def remove_salvo(self, instance_id, name, notify=True):
        """Remove a Matrix's Salvo. Raises ValueError: not a Matrix, or no Salvo of that name."""
        with self.lock:
            inst = self._matrix(instance_id)
            kept = matrix_module.salvos(inst)
            name = name.strip() if isinstance(name, str) else name
            if kept.pop(name, None) is None:
                raise ValueError(f"{inst.name} has no Salvo {name!r}")
            if self._salvo_loaded.get(id(inst), (None, None))[1] == name:
                del self._salvo_loaded[id(inst)]       # its light goes out
            if kept:
                inst.extra[matrix_module.SALVOS] = kept
            else:
                inst.extra.pop(matrix_module.SALVOS, None)
        if notify:
            self._changed()

    def preset_names(self, instance_id):
        """The names of the Presets that recall onto an instance (its module's), sorted ignoring
        case. Raises ValueError for an unknown instance."""
        with self.lock:
            inst = self._known_instance(instance_id)
            return self.presets.names(inst.manifest.id)

    def save_preset(self, instance_id, name):
        """Save an instance's parameter values as a Preset of its module (presets.py); returns
        the name as kept. Raises ValueError (no such instance, a name that can't be a file name,
        no settings folder) or OSError."""
        with self.lock:
            inst = self._known_instance(instance_id)
            return self.presets.save(inst, name)

    def recall_preset(self, instance_id, name, notify=True):
        """Recall a Preset of an instance's module onto it; the values glide as any change does.
        Raises ValueError: no such instance, or its module has no Preset of that name (a Preset
        of another module is refused)."""
        with self.lock:
            inst = self._known_instance(instance_id)
            self.presets.recall(inst, name)
            self._stop_fade(inst)                       # as a hand on its values would
        if notify:
            self._changed()

    def export_presets(self):
        """(a presets file's text, a file name for it): every saved Preset (File > Export
        presets…, presets.py)."""
        return self.presets.export_text()

    def import_presets(self, text):
        """Add the Presets in a presets file's text (File > Import presets…, presets.py): a name
        in use comes in renamed, nothing is overwritten, and a module this copy doesn't have is
        skipped. {"imported", "skipped"}; raises ValueError (nothing written) or OSError."""
        with self.lock:
            modules = self.registry.ids()
        return self.presets.import_text(text, modules)

    # ------------------------------------------------------------ Swap, and the Look alias (swap.py)
    def _look_target(self, router_id, input_):
        """[router id, input port] for a Router and an input (n: its input n, or a port id).
        Raises ValueError."""
        inst = self._instance(str(router_id))
        if inst is None or not is_bus_router(inst):
            raise ValueError(f"no Router {router_id!r} in the patch")
        if isinstance(input_, str):
            n = int(input_) if input_.strip().isdigit() else None
        else:
            n = whole(input_)
            if n is None:
                raise ValueError(f"not an input: {input_!r}")
        if n is not None:
            if n < 1:
                raise ValueError(f"a Router's inputs count from 1, not {input_!r}")
            return [inst.id, routers.input_port(n)]
        if not isinstance(input_, str) or not input_:
            raise ValueError(f"not an input: {input_!r}")
        return [inst.id, input_.lower()]

    def _look_message(self, name, args):
        """/lumensynth/<router>/look <input> <name> and .../look/save <input> <name>, else None
        (another module's parameter called look keeps its address)."""
        parts = name.strip("/").split("/")
        if not (len(parts) in (3, 4) and parts[0] == PREFIX.strip("/") and parts[2] == LOOK
                and parts[3:] in ([], ["save"])):
            return None
        inst = self._instance(parts[1])
        if inst is None or not is_bus_router(inst):
            return None
        if len(args) != 2 or not isinstance(args[1], str):
            return False, "not an input and a library Group's name"
        try:
            if parts[3:]:
                self.save_look(inst.id, args[0], args[1])
            else:
                self.load_look(inst.id, args[0], args[1])
        except (OSError, ValueError) as e:                  # ManifestError is a ValueError
            return False, str(e)
        return True, ""

    def _swap_message(self, name, args):
        """/lumensynth/<group>/swap <name>, else None (an instance's parameter called swap, or a
        Group's Control, keeps its address)."""
        parts = name.strip("/").split("/")
        if not (len(parts) == 3 and parts[0] == PREFIX.strip("/") and parts[2] == swap_module.SWAP):
            return None
        g = groups_module.find(self.fields, parts[1])
        if g is None or self._instance(parts[1]) is not None or groups_module.control(g, parts[2]) is not None:
            return None
        if len(args) != 1 or not isinstance(args[0], str):
            return False, "not a library Group's name"
        try:
            self.swap_group(g["id"], args[0])
        except (OSError, ValueError) as e:                  # ManifestError is a ValueError
            return False, str(e)
        return True, ""

    def _pick_message(self, name, args):
        """/lumensynth/<tracker>/pick <x> <y>: set a Tracker's hue to its last frame's at (x, y),
        -1..+1 across the picture, +y down (services.py: TrackerService.pick), as clicking the dye
        in a Viewer showing it does; for a Key, its key_color to the colour there and its screen
        to picked (key_host.py: KeyService.pick); else None (another module's parameter called
        pick keeps its address)."""
        parts = name.strip("/").split("/")
        if not (len(parts) == 3 and parts[0] == PREFIX.strip("/") and parts[2] == PICK):
            return None
        inst = self._instance(parts[1])
        if inst is None or not {"tracker", "key"} & set(inst.manifest.services):
            return None
        if len(args) != 2 or not all(isinstance(a, (int, float)) and not isinstance(a, bool) for a in args):
            return False, "not a point x y"
        if "key" in inst.manifest.services:
            colour = self.service(inst.id, "key").pick(float(args[0]), float(args[1]))
            if colour is None:
                return False, "no frame yet"
            return inst.values.set("key_color", [colour]) and inst.values.set("screen", ["picked"]), NOT_A_VALUE
        hue = self.service(inst.id, "tracker").pick(float(args[0]), float(args[1]))
        if hue is None:
            return False, "no color there"
        return inst.values.set("hue", [hue]), NOT_A_VALUE

    def _mapping_message(self, name, args):
        """A Mapping's own addresses (mapping.py), else None:
        /lumensynth/<mapping>/surface/<id>/corner/<1-4> <x> <y>   a corner of its corner pin
        /lumensynth/<mapping>/surface/<id>/from/<1-4> <x> <y>     a corner of its input region
        /lumensynth/<mapping>/surface/<id>/nudge <dx> <dy>        the whole pin, in output px
        /lumensynth/<mapping>/surface/<id>/bend <l> <r> <t> <b>   its mesh bent for a curved screen (#307)
        /lumensynth/<mapping>/surface/<id>/mesh/<row>/<col> <x> <y>   a mesh point, on the output
        /lumensynth/<mapping>/mask/<id>/point/<n> <x> <y>         a mask's point (#71)
        /lumensynth/<mapping>/mask/<id>/enabled <0|1>             a mask on or off
        /lumensynth/<mapping>/keystone/<1-4> <x> <y>, .../keystone/reset   its keystone (#305)
        /lumensynth/<mapping>/mapping/save <name>, .../mapping/load <name>   mapping files"""
        parts = name.strip("/").split("/")
        if len(parts) < 4 or parts[0] != PREFIX.strip("/"):
            return None
        inst = self._instance(parts[1])
        if inst is None or not mapping_module.is_mapping(inst):
            return None
        numbers = len(args) == 2 and all(isinstance(a, (int, float)) and not isinstance(a, bool) for a in args)
        try:
            if parts[2:3] == ["mapping"] and len(parts) == 4 and parts[3] in ("save", "load"):
                if len(args) != 1 or not isinstance(args[0], str):
                    return False, "not a mapping file's name"
                (self.save_mapping if parts[3] == "save" else self.load_mapping)(inst.id, args[0], notify=False)
                return True, ""
            if parts[2] == "keystone" and len(parts) == 4:
                if parts[3] == "reset":
                    self.apply_edits([{"op": mapping_module.MAP_KEYSTONE, "id": inst.id, "reset": True, mapping_module.OSC: True}])
                    return True, ""
                if parts[3] not in ("1", "2", "3", "4"):
                    return None
                if not numbers:
                    return False, "not a point x y"
                self.apply_edits([{"op": mapping_module.MAP_KEYSTONE, "id": inst.id,
                                   "points": [[int(parts[3]), float(args[0]), float(args[1])]], mapping_module.OSC: True}])
                return True, ""
            if parts[2] == "mask":
                edit = self._mask_message(inst, parts, args, numbers)
                if not isinstance(edit, dict):
                    return edit
                self.apply_edits([{**edit, mapping_module.OSC: True}])
                return True, ""
            if parts[2] != "surface":
                return None
            if len(parts) == 6 and parts[4] in WHICH_ADDRESS and parts[5] in ("1", "2", "3", "4"):
                if not numbers:
                    return False, "not a point x y"
                edit = {"op": mapping_module.MAP_POINTS, "id": inst.id, "surface": parts[3],
                        "which": WHICH_ADDRESS[parts[4]], "points": [[int(parts[5]), float(args[0]), float(args[1])]]}
            elif len(parts) == 7 and parts[4] == "mesh" and parts[5].isdigit() and parts[6].isdigit():
                if not numbers:
                    return False, "not a point x y"
                edit = {"op": mapping_module.MAP_POINTS, "id": inst.id, "surface": parts[3], "which": mapping_module.MESH,
                        "points": [[int(parts[5]), int(parts[6]), float(args[0]), float(args[1])]]}
            elif len(parts) == 5 and parts[4] == "bend":     # its mesh, for a curved screen (#307)
                if len(args) != 4 or not all(isinstance(a, (int, float)) and not isinstance(a, bool) for a in args):
                    return False, "not a bend left right top bottom"
                edit = {"op": mapping_module.MAP_MESH, "id": inst.id, "surface": parts[3], "bend": [float(a) for a in args]}
            elif len(parts) == 5 and parts[4] == "nudge":
                if not numbers:
                    return False, "not a move dx dy (output px)"
                edit = {"op": mapping_module.MAP_TRANSFORM, "id": inst.id, "which": "to",
                        "points": [[parts[3], n] for n in (1, 2, 3, 4)], "move": [float(args[0]), float(args[1])]}
            else:
                return None
            self.apply_edits([{**edit, mapping_module.OSC: True}])
        except (OSError, ValueError) as e:              # MappingError and ManifestError are ValueErrors
            return False, str(e)
        return True, ""

    @staticmethod
    def _mask_message(inst, parts, args, numbers):
        """The edit a Mapping's mask address stands for (#71), (False, why) for one with the
        wrong arguments, or None for an address that isn't one:
        /lumensynth/<mapping>/mask/<id>/point/<n> <x> <y>, .../mask/<id>/enabled <0|1>"""
        if len(parts) == 6 and parts[4] == "point" and parts[5].isdigit():
            if not numbers:
                return False, "not a point x y"
            return {"op": mapping_module.MAP_POINTS, "id": inst.id, "mask": parts[3],
                    "points": [[int(parts[5]), float(args[0]), float(args[1])]]}
        if len(parts) == 5 and parts[4] == "enabled":
            if len(args) != 1 or isinstance(args[0], bool) or not isinstance(args[0], (int, float)):
                return False, "not 0 or 1"
            return {"op": mapping_module.MAP_MASK, "id": inst.id, "mask": parts[3], "enabled": args[0] >= 0.5}
        return None

    def map_pointer(self, instance_id, at):
        """The Mapping pane's mouse on `instance_id`'s Output view, at [x, y] as shares of the
        output (None: gone), which edit mode draws as a pointer on the wall (#962). Not an edit of
        the patch: not saved, no step of Undo, nothing rebuilt, so it works while editing is
        locked. Raises ValueError for an instance that isn't a Viewport Out or a place that isn't one."""
        with self.lock:
            if at is None:
                inst = self._instance(instance_id)          # gone with its Mapping or not: never refused
                self._map_pointer.put(inst.id if inst is not None else instance_id, None)
            else:
                self._map_pointer.put(self._mapping(instance_id).id, mapping_module.pointer_place(at))

    def _mapping(self, instance_id):
        inst = self._known_instance(instance_id)
        if not mapping_module.is_mapping(inst):
            raise ValueError(f"{instance_id!r} isn't a Viewport Out")
        return inst

    def mapping(self, instance_id):
        """A Mapping's surfaces as the page draws them: {"mapping" (mapping.py's form, normalized:
        the default where the patch has none), "size": [width, height] (its output, px),
        "input_size": [width, height] (its input pictures': the canvas, px), "colour": its
        Mapping colour (#461), "locked": whether it is locked (#465; only the Canvas view respects
        it), "no_one_to_one": {surface id: why it can't be 1:1 (mapping.not_straight, #972)}, for
        those that can't, "fit_changes": whether turning Fit to a surface on (the mapping's "fit",
        #973) draws it other than straight, "kept": whether it stores something that is only drawn
        with it on (mapping.holds), "selected": the
        surface its editor has selected (map_select), None for none}. Raises ValueError for an
        instance that isn't a Viewport Out."""
        with self.lock:
            inst = self._mapping(instance_id)
            self._place_viewports()
            size = MappingService.output_size(self.graph.values(inst))
            mapping = mapping_module.normalize(inst.extra.get(mapping_module.FIELD))
            selected = self._map_selected.get(inst.id)
            values = self.graph.values(inst)
            changes = not mapping_module.plain(mapping) or mapping_module.fitted_by_params({"params": {
                k: values[k] for k in ("black_level", "blend_check", "edit")}})
            return {"mapping": mapping, "size": list(size), "input_size": list(self.size), "fit_changes": changes,
                    "kept": mapping_module.holds(mapping),
                    "colour": inst.extra.get(mapping_module.COLOUR, mapping_module.PALETTE[0]),
                    "locked": inst.extra.get(mapping_module.LOCKED) is True,
                    "keystone_locked": inst.extra.get(mapping_module.KEYSTONE_LOCKED) is True,
                    "no_one_to_one": {s["id"]: why for s in mapping["surfaces"]
                                      if (why := mapping_module.unstraight(mapping, s))},
                    "selected": selected if selected in {s["id"] for s in mapping["surfaces"]} else None,
                    "keystone": mapping_module.frame(mapping)}

    def overlap(self, picture, leave_out=()):
        """The Overlap picture (GLOSSARY; #464) of input picture `picture` (the instance id wired
        into the Mappings' pictures; None: the surfaces taking nothing): {"picture", "size": [w, h]
        (longest side 512, at the canvas's aspect: every input picture is the canvas's size),
        "mappings": [the ids of the Mappings taking it, in patch order], "count", "which"}
        (mapping.overlap_picture: how many Mappings show each pixel, and a bit per Mapping in
        "mappings"' order), from each visible surface's input region ("from", its
        <surface>_visible parameter on) of each Mapping wired to that picture. Made again only
        when what it is made from changes: those regions, which are visible, the wires or the
        canvas's size. Stage 1 (#290) doesn't count masks, or a surface hidden under a later one
        on the same output: it counts every visible surface's whole input region. (Masks can be
        taken back through the pin into the same picture later.) leave_out: Mapping ids (any case)
        not counted, the Canvas view's hidden ones (#465). Raises ValueError for an
        instance that isn't in the patch. Its arrays are read-only: they are kept for the next caller."""
        with self.lock:
            if picture is not None and str(picture) not in self.graph.instances:
                raise ValueError(f"there's no {picture!r} in the patch")
            picture = None if picture is None else str(picture)
            left_out = {str(i).lower() for i in leave_out}
            self._place_viewports()
            ids, polygons = [], []
            for inst in self.graph.instances.values():
                if not mapping_module.is_mapping(inst) or inst.id.lower() in left_out:
                    continue
                values = self.graph.values(inst)
                shapes = []
                shown = mapping_module.drawn(mapping_module.normalize(inst.extra.get(mapping_module.FIELD)))
                for s in shown["surfaces"]:
                    wire = inst.wires.get(f"picture{s['input']}")
                    if (wire[0] if wire else None) == picture and values.get(f"{s['id']}_visible", True):
                        shapes.append([[float(x), float(y)] for x, y in s["from"]])
                if shapes:
                    ids.append(inst.id)
                    polygons.append(shapes)
            size = mapping_module.overlap_size(self.size)
            key = (size, tuple(ids), repr(polygons))
            kept = self._overlaps.get(picture)
            if kept is not None and kept[0] == key:
                return kept[1]
        count, which = mapping_module.overlap_picture(polygons, size)
        count.flags.writeable = which.flags.writeable = False      # kept: shared by every caller
        out = {"picture": picture, "size": list(size), "mappings": ids, "count": count, "which": which}
        with self.lock:
            self._overlaps = {p: kept for p, kept in self._overlaps.items() if p is None or p in self.graph.instances}
            self._overlaps[picture] = (key, out)
            self.overlap_draws += 1
        return out

    def combine(self, instance_id):
        """A Combine's tiles as it drew them on the last frame (services.CombineService.status):
        {"size": [width, height] (its output, px), "tiles": [{"n", "rect": [x, y, w, h] px,
        "input", "from" (the instance wired in, or None), "name", "size" (its picture's, px),
        "placed": [x, y, w, h] px where it landed (combine.placed), or None}], "warning"}.
        Raises ValueError for an instance that isn't a Combine."""
        with self.lock:
            inst = self._known_instance(instance_id)
            service = next((s for s in inst.services if isinstance(s, CombineService)), None)
            if service is None:
                raise ValueError(f"{instance_id!r} isn't a Combine")
            return {"size": list(service.output_size(self.graph.values(inst))),
                    "tiles": [dict(t) for t in service.status["tiles"]], "warning": service.status["warning"]}

    def output_sizes(self):
        """What each Output sends, for the Canvas wizard (canvas_wizard.py, #591), in the patch's order:
        [{"id", "name", "kind", "size": [w, h] px, "region": [x0, y0, x1, y1] or None}]. kind
        "mapping": a projector's output, drawn from `region` of its input pictures (frame-relative,
        the bounding box of its surfaces' input regions; None: no surfaces); "combine": several
        Mappings tiled for a splitter or wall controller, each drawn at its own size; "canvas":
        any other Output, which sends the canvas as it is."""
        with self.lock:
            out = []
            self._place_viewports()
            for inst in list(self.graph.instances.values()) if self.graph is not None else []:
                if inst.send is None and not mapping_module.is_mapping(inst) and not combine_module.is_combine(inst):
                    continue
                entry = {"id": inst.id, "name": inst.name, "kind": "canvas", "size": list(self.size), "region": None}
                values = self.graph.values(inst)
                if mapping_module.is_mapping(inst):
                    shown = mapping_module.drawn(mapping_module.normalize(inst.extra.get(mapping_module.FIELD)))
                    entry.update(kind="mapping", size=[max(1, round(values["width"])), max(1, round(values["height"]))],
                                 region=canvas_wizard_module.mapping_region(shown))
                elif combine_module.is_combine(inst):
                    entry.update(kind="combine", size=[max(1, round(values["width"])), max(1, round(values["height"]))])
                out.append(entry)
            return out

    def tiles_of(self, instance_id):
        """Where a Mapping's output lands in the Combines it is wired into, as of the last frame:
        [{"combine": its id, "tile": n, "rect": [x, y, w, h], "placed": [x, y, w, h]}] px of
        that Combine's output (combine.placed: Mapping px (u, v) is Combine px (px + u * pw / w,
        py + v * ph / h) for placed [px, py, pw, ph] and the Mapping's size w x h). Empty when it
        is in none."""
        with self.lock:
            out = []
            for inst in list(self.graph.instances.values()):
                service = next((s for s in inst.services if isinstance(s, CombineService)), None)
                if service is None:
                    continue
                out += [{"combine": inst.id, "tile": t["n"], "rect": list(t["rect"]),
                         "placed": list(t["placed"]) if t["placed"] else None}
                        for t in service.status["tiles"] if t["from"] == instance_id]
            return out

    def start_scan(self, mapping_id, camera_id, ptz_id=None, surface_id=None, region=None):
        """Start a camera-mapping scan (scanner.py, #342) of Mapping `mapping_id` seen by Camera
        In `camera_id`, with PTZ `ptz_id`'s focus, exposure and white balance held for it (none:
        the camera is left as it is). It runs on a thread of its own; scan_status() watches it.
        The patterns light all the Mapping's output, or only `region` ([x0, y0, x1, y1],
        frame-relative) with the rest black, or with `surface_id` and no region, the box round
        that surface's corner pin: one projector's tile of an output a splitter shares (#343;
        two projectors' stripes overlapping would break the decode). When it is done, its result
        (in the whole output's px either way) is kept in the settings folder (scanner.path_for,
        by the Mapping's name, and the surface's with one). The Camera In must be receiving (on
        air or previewed), through the CPU (Receives.add_tap). Raises ValueError where it can't
        start."""
        with self.lock:
            if self._scan is not None and self._scan.state in scanner_module.RUNNING:
                raise ValueError("a scan is already running")
            inst = self._mapping(mapping_id)
            camera, ptz = self._scan_camera(camera_id, ptz_id)
            full = MappingService.output_size(self.graph.values(inst))
            rect = self._scan_rect(inst, full, surface_id, region)
            size = rect[2:]
            tap = scanner_module.FrameTap()
            try:
                self.receives.add_tap(camera.id, tap)
            except ValueError as e:
                raise ValueError(f"can't scan through {camera.name!r}: {e}") from None
            lock = None
            if ptz is not None:
                lock = scanner_module.PtzLock(lambda k: self._parameter(ptz.id, k),
                                              lambda k, v: self.apply_control_message(f"{PREFIX}/{ptz.id}/{k}", [v]))
            mid, patterns = inst.id, self._scan_patterns
            info = {"mapping": inst.name, "camera": camera.name, "ptz": ptz.name if ptz else None,
                    "size": list(full), "surface": surface_id or None, "region": list(rect)}
            folder = self.folder
            whole = tuple(rect) == (0, 0, *full)

            def show(pattern):
                if pattern is None:
                    patterns.pop(mid, None)
                else:
                    patterns[mid] = pattern if whole else (pattern, tuple(rect), tuple(full))

            def done(s):
                with self.lock:                 # the frame thread reads the receivers
                    self.receives.remove_tap(tap)
                if s.result is not None and folder is not None:
                    result = s.result if whole else scanner_module.shifted(s.result, rect[:2], full)
                    try:
                        scanner_module.save(scanner_module.path_for(folder, info["mapping"], info["surface"]), result, info)
                    except OSError as e:
                        log.warning("couldn't keep the scan of %s: %s", info["mapping"], e)

            scan = scanner_module.Scan(show, tap, size, lock)
            scan.on_done = done
            scan.info = info
            self._scan = scan.start()
            return self.scan_status()

    def _scan_camera(self, camera_id, ptz_id):
        """(Camera In instance, PTZ instance or None) for a scan. Raises ValueError."""
        camera = self._known_instance(camera_id)
        if camera.manifest.id != "camera_in":
            raise ValueError(f"{camera.name!r} isn't a Camera In")
        ptz = None
        if ptz_id:
            ptz = self._known_instance(ptz_id)
            if ptz.manifest.id != "ptz":
                raise ValueError(f"{ptz.name!r} isn't a PTZ")
        return camera, ptz

    def _projector(self, key):
        """A projector of a scan set (#363) by its key, "<Mapping id>" (all its output) or
        "<Mapping id>/<surface id>" (the part that surface covers: a splitter's tile):
        (key, Mapping instance, surface id or None). Raises ValueError."""
        mid, _, sid = str(key).partition("/")
        inst = self._mapping(mid)
        if sid and mapping_module.find(mapping_module.normalize(inst.extra.get(mapping_module.FIELD)), sid) is None:
            raise ValueError(f"{inst.name!r} has no surface {sid!r}")
        return (f"{inst.id}/{sid}" if sid else inst.id), inst, sid or None

    def _projector_name(self, inst, sid):
        if not sid:
            return inst.name
        s = mapping_module.find(mapping_module.normalize(inst.extra.get(mapping_module.FIELD)), sid)
        return f"{inst.name}: {s.get('name') or sid}" if s else f"{inst.name}: {sid}"

    def start_scan_set(self, projectors, camera_id, ptz_id=None, resume=False, together=False):
        """Scan several projectors in turn with one camera that doesn't move (#363, stage 2 of
        #309; scanner.ScanSet): `projectors` their keys (see _projector), each shown the patterns
        while every other one of the set is black, after a first pass that flashes each white to
        find which ones the camera sees. Each result is kept as it finishes, as start_scan keeps
        one (scanner.path_for, by Mapping and surface); with `resume`, projectors with a kept
        result are skipped; with `together` (#366), projectors the camera sees apart are scanned at
        once (a row in two passes, odd then even). scan_status() watches it, cancel_scan() stops it.
        Raises ValueError."""
        with self.lock:
            if self._scan is not None and self._scan.state in scanner_module.RUNNING:
                raise ValueError("a scan is already running")
            keys = list(dict.fromkeys(projectors or []))
            if not keys:
                raise ValueError("a scan set needs one projector or more")
            found = [self._projector(k) for k in keys]
            if len({k for k, _, _ in found}) != len(found):
                raise ValueError("a projector is in the set twice")
            camera, ptz = self._scan_camera(camera_id, ptz_id)
            patterns, folder = self._scan_patterns, self.folder
            black = scan_module.Pattern(scan_module.BLACK)
            mids = list(dict.fromkeys(inst.id for _, inst, _ in found))
            targets, infos = [], {}
            for key, inst, sid in found:
                full = MappingService.output_size(self.graph.values(inst))
                rect = self._scan_rect(inst, full, sid, None)
                whole = tuple(rect) == (0, 0, *full)
                path = None if folder is None else scanner_module.path_for(folder, inst.name, sid)
                info = {"mapping": inst.name, "camera": camera.name, "ptz": ptz.name if ptz else None,
                        "size": list(full), "surface": sid, "region": list(rect), "set": keys,
                        "together": bool(together)}
                infos[key] = info

                def show(pattern, mid=inst.id, rect=tuple(rect), full=tuple(full), whole=whole):
                    p = pattern or black
                    patterns[mid] = p if whole or pattern is None else (p, rect, full)

                def save(result, path=path, info=info, rect=rect, full=full, whole=whole):
                    if path is None:
                        return
                    kept = result if whole else scanner_module.shifted(result, rect[:2], full)
                    try:
                        scanner_module.save(path, kept, info)
                    except OSError as e:
                        log.warning("couldn't keep the scan of %s: %s", info["mapping"], e)

                targets.append(scanner_module.Target(key, self._projector_name(inst, sid), tuple(rect[2:]), show, save,
                                                     kept=path is not None and os.path.exists(path), output=inst.id))
            tap = scanner_module.FrameTap()
            try:
                self.receives.add_tap(camera.id, tap)
            except ValueError as e:
                raise ValueError(f"can't scan through {camera.name!r}: {e}") from None
            lock = None
            if ptz is not None:
                lock = scanner_module.PtzLock(lambda k: self._parameter(ptz.id, k),
                                              lambda k, v: self.apply_control_message(f"{PREFIX}/{ptz.id}/{k}", [v]))

            def blank():
                for mid in mids:
                    patterns[mid] = black

            def done(s):
                with self.lock:                 # the frame thread reads the receivers
                    self.receives.remove_tap(tap)
                for mid in mids:
                    patterns.pop(mid, None)

            scan_set = scanner_module.ScanSet(targets, tap, lock, blank, resume, together)
            scan_set.on_done = done
            scan_set.info = {"projectors": keys, "camera": camera.name, "ptz": ptz.name if ptz else None,
                             "names": {t.key: t.name for t in targets}}
            self._scan = scan_set.start()
            return self.scan_status()

    def _set_scans(self, projectors, infos=None):
        """[(key, name, scanner.Result)] of the projectors' kept scans (each its own: a tile's
        own, not its Mapping's whole output's), those with none left out; their info into
        `infos` {key: info} if given."""
        out = []
        for key in dict.fromkeys(projectors or []):
            key, inst, sid = self._projector(key)
            try:
                _, result, info = self._scan_file(inst.id, sid, exact=True)
            except ValueError:
                continue
            out.append((key, self._projector_name(inst, sid), result))
            if infos is not None:
                infos[key] = info
        return out

    @staticmethod
    def _light(info, result):
        """What a kept scan lit, frame-relative [x0, y0, x1, y1] of its Mapping's output (its
        region, all of it for a scan of the whole output): a camera-mapped surface keeps it, so
        "Light: this surface" lights its tile again, not just its pin's box."""
        w, h = result.corr.size
        x, y, rw, rh = info.get("region") or [0, 0, w, h]
        return [x / w, y / h, (x + rw) / w, (y + rh) / h]

    def apply_across(self, projectors, quad, target="Target", rows=scan_module.MESH_SIZE, cols=scan_module.MESH_SIZE,
                     blend="auto"):
        """One target across several projectors (#364, stage 2 of #309; scan.across): `quad` the
        target's corners on the projectors' shared camera picture (frame-relative, pin order),
        `projectors` their keys (as start_scan_set's), each with its own kept scan. Each projector
        that covers part of the target gets a surface showing its share of the picture (input
        region), aimed by corner pin and mesh at its part of the target, with soft edges where
        it overlaps a neighbour: the surface camera-mapped to this target and projector before,
        else a tile's own surface or a Mapping's one surface not camera-mapped yet, else a new
        one named after the target. Flip, turn and the keystone frame are kept; one undo step
        per Mapping. Where soft edges can't describe the overlaps, or `blend` is "map", each
        Mapping gets a blend map instead (#365, blend_maps); else any it had goes ("soft" keeps
        soft edges whatever). Returns {"surfaces": {key: {"mapping", "surface", "span", "soft"}},
        "blend": "soft" | "map" | None, "overlaps": [[key, key]], "outside": [keys], "warnings":
        [text]}. Raises ValueError."""
        name = str(target or "").strip() or "Target"
        try:
            q = [[float(x), float(y)] for x, y in quad]
            if len(q) != 4:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("a target's corners on the camera picture are four [x, y]") from None
        try:
            rows, cols = int(rows), int(cols)
        except (TypeError, ValueError):
            raise ValueError(f"a mesh's rows and columns are whole numbers, not {rows!r} x {cols!r}") from None
        with self.lock:
            keys = [self._projector(k)[0] for k in dict.fromkeys(projectors or [])]
            if not keys:
                raise ValueError("Apply to all needs one projector or more")
            infos = {}
            scans = self._set_scans(keys, infos)
            have = {k for k, _, _ in scans}
            missing = [k for k in keys if k not in have]
            if missing:
                raise ValueError("no scan yet of " + ", ".join(self._projector_name(*self._projector(k)[1:]) for k in missing))
            for key, _, result in scans:
                _, inst, _ = self._projector(key)
                if tuple(MappingService.output_size(self.graph.values(inst))) != tuple(result.corr.size):
                    raise ValueError(f"the scan of {self._projector_name(*self._projector(key)[1:])} was taken at another "
                                     "output size: scan it again")
            w, h = scans[0][2].corr.camera_size
            try:
                plan = scan_module.across({k: r.corr for k, _, r in scans}, [[x * w - 0.5, y * h - 0.5] for x, y in q],
                                          rows, cols, blend=blend)
            except scan_module.ScanError as e:
                raise ValueError(str(e)) from None
            results = {k: r for k, _, r in scans}
            mappings, out = {}, {}
            for key, got in plan["surfaces"].items():
                _, inst, sid = self._projector(key)
                m = mappings.setdefault(inst.id, mapping_module.normalize(inst.extra.get(mapping_module.FIELD)))
                ss = m["surfaces"]
                mine = [x for x in ss if (x.get("camera") or {}).get("target") == name
                        and (x.get("camera") or {}).get("projector") == key]
                free = [x for x in ss if not (x.get("camera") or {}).get("target")]
                if mine:
                    surface = mine[0]
                elif sid and any(x["id"] == sid for x in free):
                    surface = next(x for x in free if x["id"] == sid)
                elif not sid and len(ss) == 1 and free:
                    surface = free[0]
                else:
                    surface = mapping_module.surface(mapping_module.free_id(m), name)
                    ss.append(surface)
                surface["from"], surface["to"], surface["mesh"], surface["soft"] = got["from"], got["to"], got["mesh"], got["soft"]
                surface["camera"] = {"target": name, "projector": key, "quad": q, "rows": rows, "cols": cols,
                                     "light": self._light(infos[key], results[key])}
                out[key] = {"mapping": inst.id, "surface": surface["id"], "span": got["span"], "soft": got["soft"]}
            for m in mappings.values():
                m[mapping_module.FIT] = True
            if plan["blend"] == "map":
                self._blend_into(mappings, [(k, r) for k, _, r in scans if k in plan["surfaces"]])
            else:
                for m in mappings.values():
                    m.pop(mapping_module.BLEND_MAP, None)
        self.apply_edits([{"op": mapping_module.MAP, "id": iid, "mapping": m} for iid, m in mappings.items()],
                         label="Camera map")
        return {"surfaces": out, "blend": plan["blend"], "overlaps": plan["overlaps"], "outside": plan["outside"],
                "warnings": plan["warnings"]}

    def _blend_into(self, mappings, scans):
        """Put a blend map (scan.blend_weights) into each Mapping the projectors of `scans` [(key,
        Result)] belong to, in `mappings` {Mapping id: normalized mapping, edited in place; the
        rest are read from their instances and added}, from each projector's outline: every
        surface of its Mapping (a tile's scan reaches only its tile). Under the lock. Raises
        ValueError."""
        corrs, outlines, mapping_of, sizes = {}, {}, {}, {}
        for key, result in scans:
            _, inst, _ = self._projector(key)
            m = mappings.setdefault(inst.id, mapping_module.normalize(inst.extra.get(mapping_module.FIELD)))
            corrs[key], mapping_of[key] = result.corr, inst.id
            sizes[inst.id] = MappingService.output_size(self.graph.values(inst))
            outlines[key] = [mapping_module.surface_outline(s) for s in m["surfaces"]]
        try:
            maps = scan_module.blend_weights(corrs, outlines, mapping_of, sizes, mapping_module.BLEND_MAP_MOST)
        except scan_module.ScanError as e:
            raise ValueError(str(e)) from None
        for iid, weights in maps.items():
            mappings[iid][mapping_module.BLEND_MAP] = mapping_module.blend_map_field(weights)
            mappings[iid][mapping_module.FIT] = True

    def blend_maps(self, projectors):
        """Blend maps from these projectors' kept scans and their Mappings' surfaces as they are
        now (#365), for overlaps however they were made: one undo step per Mapping. Returns
        {"mappings": [ids]}. Raises ValueError."""
        with self.lock:
            keys = [self._projector(k)[0] for k in dict.fromkeys(projectors or [])]
            if len(keys) < 2:
                raise ValueError("a blend map needs two projectors or more")
            scans = self._set_scans(keys)
            missing = [k for k in keys if k not in {s[0] for s in scans}]
            if missing:
                raise ValueError("no scan yet of " + ", ".join(self._projector_name(*self._projector(k)[1:]) for k in missing))
            for key, _, result in scans:
                _, inst, _ = self._projector(key)
                if tuple(MappingService.output_size(self.graph.values(inst))) != tuple(result.corr.size):
                    raise ValueError(f"the scan of {self._projector_name(*self._projector(key)[1:])} was taken at another "
                                     "output size: scan it again")
            mappings = {}
            self._blend_into(mappings, [(k, r) for k, _, r in scans])
        self.apply_edits([{"op": mapping_module.MAP, "id": iid, "mapping": m} for iid, m in mappings.items()],
                         label="Blend map")
        return {"mappings": list(mappings)}

    def clear_blend(self, mapping_ids):
        """Take the blend map off each of these Mappings that has one: one undo step each.
        Returns {"mappings": [ids it came off]}. Raises ValueError."""
        with self.lock:
            mappings = {}
            for iid in dict.fromkeys(mapping_ids or []):
                m = mapping_module.normalize(self._mapping(str(iid)).extra.get(mapping_module.FIELD))
                if m.pop(mapping_module.BLEND_MAP, None) is not None:
                    mappings[str(iid)] = m
        if mappings:
            self.apply_edits([{"op": mapping_module.MAP, "id": iid, "mapping": m} for iid, m in mappings.items()],
                             label="Clear blend map")
        return {"mappings": list(mappings)}

    def _scan_colours(self, scans):
        """Each scanned projector's colour in the coverage view, "#rrggbb", each its own: a whole
        Mapping's is its Mapping colour (#461) unless an earlier one in the set has it; a surface's
        part (a tile), or one whose colour is taken, gets the first palette colour the set hasn't."""
        out = []
        for key, _, _ in scans:
            inst = None if "/" in key else self.graph.instances.get(key)
            own = mapping_module.colour_or_none(inst.extra.get(mapping_module.COLOUR)) if inst is not None else None
            free = [c for c in mapping_module.PALETTE if c not in out]
            out.append(own if own and own not in out else
                       free[0] if free else mapping_module.PALETTE[len(out) % len(mapping_module.PALETTE)])
        return out

    def scan_coverage(self, projectors):
        """Where several projectors' kept scans (one camera picture) light, and overlap (#363):
        {"camera_size", "projectors": [{"key", "name", "coverage" (its share of the camera
        picture), "colour"}], "overlap" (share lit by two or more), "lit" (by one or more),
        "missing": [keys with no scan]}. Raises ValueError where the scans don't share a
        camera picture."""
        with self.lock:
            scans = self._set_scans(projectors)
            missing = [self._projector(k)[0] for k in dict.fromkeys(projectors or [])]
            missing = [k for k in missing if k not in {s[0] for s in scans}]
            if not scans:
                return {"camera_size": None, "projectors": [], "overlap": 0.0, "lit": 0.0, "missing": missing}
            try:
                count, _ = scan_module.coverage([r.corr for _, _, r in scans])
            except scan_module.ScanError as e:
                raise ValueError(str(e)) from None
            colours = self._scan_colours(scans)
            return {"camera_size": list(scans[0][2].corr.camera_size),
                    "projectors": [{"key": k, "name": n, "coverage": round(r.corr.coverage(), 4), "colour": c}
                                   for (k, n, r), c in zip(scans, colours)],
                    "overlap": round(float((count >= 2).mean()), 4), "lit": round(float((count >= 1).mean()), 4),
                    "missing": missing}

    def coverage_view(self, projectors):
        """The coverage view's picture (RGB uint8): the camera under white (the brightest of the
        scans), each projector's part tinted its colour (_scan_colours), overlaps striped white over the mix.
        Raises ValueError with no scans, or scans of different camera pictures."""
        with self.lock:
            scans = self._set_scans(projectors)
            colours = self._scan_colours(scans)
        if not scans:
            raise ValueError("no scans of these projectors yet")
        try:
            count, which = scan_module.coverage([r.corr for _, _, r in scans])
        except scan_module.ScanError as e:
            raise ValueError(str(e)) from None
        grey = np.max([r.white for _, _, r in scans], axis=0)
        rgb = np.repeat(np.clip(grey * 255, 0, 255)[..., None], 3, axis=2).astype(np.float32)
        tint = np.zeros_like(rgb)
        for i in range(len(scans)):
            on = (which >> np.uint32(i)) & 1 == 1
            tint[on] += np.array(mapping_module.rgb(colours[i]), np.float32)
        lit = count >= 1
        tint[lit] /= count[lit][:, None]
        rgb[lit] = rgb[lit] * 0.35 + tint[lit] * 0.65
        ys, xs = np.indices(count.shape)
        stripes = (count >= 2) & (((xs + ys) // 4) % 2 == 0)
        rgb[stripes] = rgb[stripes] * 0.4 + 255 * 0.6
        return np.clip(rgb, 0, 255).astype(np.uint8)

    @staticmethod
    def _scan_rect(inst, full, surface_id, region):
        """The part of a Mapping's output (W, H) a scan lights: (x, y, width, height) in px, from
        `region` (frame-relative [x0, y0, x1, y1]), else the box round surface `surface_id`'s
        corner pin, else all of it."""
        w, h = full
        if region is None and surface_id:
            s = mapping_module.find(mapping_module.normalize(inst.extra.get(mapping_module.FIELD)), surface_id)
            if s is None:
                raise ValueError(f"{inst.name!r} has no surface {surface_id!r}")
            light = (s.get("camera") or {}).get("light")
            if isinstance(light, list) and len(light) == 4:
                region = light                  # camera-mapped: the part its scan lit (its tile)
            else:
                xs, ys = [p[0] for p in s["to"]], [p[1] for p in s["to"]]
                region = [min(xs), min(ys), max(xs), max(ys)]
        if region is None:
            return (0, 0, w, h)
        try:
            x0, y0, x1, y1 = (min(max(float(v), 0.0), 1.0) for v in region)
        except (TypeError, ValueError):
            raise ValueError("a scan's region is [x0, y0, x1, y1], parts of the output") from None
        left, top = math.floor(min(x0, x1) * w + 1e-6), math.floor(min(y0, y1) * h + 1e-6)
        right, bottom = math.ceil(max(x0, x1) * w - 1e-6), math.ceil(max(y0, y1) * h - 1e-6)
        if right - left < 8 or bottom - top < 8:
            raise ValueError(f"a scan's region needs 8 px or more each way of the output, not {right - left} x {bottom - top}")
        return (left, top, right - left, bottom - top)

    def _parameter(self, instance_id, k):
        with self.lock:
            return self.graph.values(self.graph.instances[instance_id])[k]

    def scan_status(self):
        """The last scan's status (scanner.Scan.status, with what it scans), or None."""
        s = self._scan
        return None if s is None else {**s.status(), **s.info}

    def _scan_file(self, mapping_id, surface_id=None, exact=False):
        """(Mapping instance, scanner.Result, info) of the Mapping's kept scan: surface
        `surface_id`'s own (a scan of its part of the output), else (unless `exact`) the whole
        output's. Raises ValueError where it has none."""
        inst = self._mapping(mapping_id)
        paths = [] if self.folder is None else [scanner_module.path_for(self.folder, inst.name, surface_id)] * bool(surface_id) \
            + [scanner_module.path_for(self.folder, inst.name)] * (not (exact and surface_id))
        path = next((p for p in paths if os.path.exists(p)), None)
        if path is None:
            raise ValueError(f"no scan of {inst.name!r} yet")
        cached = self._scan_cache.get(path)
        when = os.path.getmtime(path)
        if cached is None or cached[0] != when:
            try:
                cached = self._scan_cache[path] = (when, *scanner_module.load(path))
            except (OSError, ValueError, KeyError) as e:
                raise ValueError(f"the scan of {inst.name!r} can't be read: {e}") from None
        return inst, cached[1], {**cached[2], "when": when}

    def scan_info(self, mapping_id, surface_id=None):
        """What the Mapping's kept scan is (surface `surface_id`'s, else the whole output's):
        {"camera_size", "size", "coverage", "latency", "camera", "surface" (whose: None for the
        whole output), "region" ([x, y, width, height] it lit, output px), "when"}, or None."""
        with self.lock:
            try:
                _, result, info = self._scan_file(mapping_id, surface_id)
            except ValueError:
                return None
            c = result.corr
            return {"camera_size": list(c.camera_size), "size": list(c.size), "coverage": round(c.coverage(), 4),
                    "latency": result.latency, "camera": info.get("camera"), "surface": info.get("surface"),
                    "region": info.get("region") or [0, 0, *c.size], "when": info["when"]}

    def scan_view(self, mapping_id, surface_id=None):
        """The Mapping's kept scan as the calibration pane shows it: the camera's picture under
        white (RGB uint8, top row first), where the scan decoded the projector tinted."""
        with self.lock:
            _, result, _ = self._scan_file(mapping_id, surface_id)
        grey = np.clip(result.white * 255, 0, 255).astype(np.uint8)
        rgb = np.dstack([grey, grey, grey]).astype(np.uint16)
        valid = result.corr.valid
        rgb[valid] = (rgb[valid] * 3 + np.array([40, 200, 120])) // 4      # decoded: a green tint
        return rgb.astype(np.uint8)

    def detect_corners(self, mapping_id, surface_id=None):
        """The printed corner markers (scan.find_corners) in the Mapping's kept scan's picture,
        frame-relative in pin order. Raises ValueError."""
        with self.lock:
            _, result, _ = self._scan_file(mapping_id, surface_id)
        try:
            quad = scan_module.find_corners(result.white)
        except scan_module.ScanError as e:
            raise ValueError(str(e)) from None
        w, h = result.corr.camera_size
        return [[float((x + 0.5) / w), float((y + 0.5) / h)] for x, y in quad]

    def apply_scan(self, mapping_id, surface_id, quad, rows=scan_module.MESH_SIZE, cols=scan_module.MESH_SIZE):
        """Camera-map a surface (#343): its corner pin and mesh from its four corners on the
        Mapping's kept scan's picture (the surface's own, else the whole output's; `quad`,
        frame-relative, pin order; scan.solve), as one
        `map` edit, so one undo step. Its flip, turn and soft edges are kept; the quad is kept
        with it ("camera") so it can be applied again. Raises ValueError."""
        with self.lock:
            inst, result, scan_info = self._scan_file(mapping_id, surface_id)
            try:
                q = [[float(x), float(y)] for x, y in quad]
                if len(q) != 4:
                    raise ValueError
            except (TypeError, ValueError):
                raise ValueError("a surface's corners on the camera picture are four [x, y]") from None
            try:
                rows, cols = int(rows), int(cols)
            except (TypeError, ValueError):
                raise ValueError(f"a mesh's rows and columns are whole numbers, not {rows!r} x {cols!r}") from None
            size = tuple(MappingService.output_size(self.graph.values(inst)))
            if size != tuple(result.corr.size):
                raise ValueError(f"the scan of {inst.name!r} was taken at {result.corr.size[0]} x {result.corr.size[1]}, "
                                 f"its output is {size[0]} x {size[1]} now: scan it again")
            w, h = result.corr.camera_size
            try:
                solved = scan_module.solve(result.corr, [[x * w - 0.5, y * h - 0.5] for x, y in q], rows, cols)
            except scan_module.ScanError as e:
                raise ValueError(str(e)) from None
            mapping = mapping_module.normalize(inst.extra.get(mapping_module.FIELD))
            s = mapping_module.find(mapping, surface_id)
            if s is None:
                raise ValueError(f"{inst.name!r} has no surface {surface_id!r}")
            s["to"], s["mesh"] = solved["to"], solved["mesh"]
            s["camera"] = {"quad": q, "rows": rows, "cols": cols, "light": self._light(scan_info, result)}
            mapping[mapping_module.FIT] = True
            mapping.pop(mapping_module.BLEND_MAP, None)     # made for the surfaces as they were (#365)
            iid = inst.id
        self.apply_edits([{"op": mapping_module.MAP, "id": iid, "mapping": mapping}], label="Camera map")

    def cancel_scan(self):
        """Cancel the running scan, if there is one: the Mapping and camera are put back."""
        if self._scan is not None:
            self._scan.cancel()

    def _projector_closed(self, instance_id):
        """Esc closed a Mapping's projector window (frame thread): its screen says so from the
        next frame, as the View menu's Close does."""
        self._pending_edits.append(([{"op": mapping_module.MAP_SCREEN, "id": instance_id, "screen": None}], None, None))

    def projector_list(self):
        """The patch's projectors, as the Mapping pane lists them (projector_list.lines, #967)."""
        with self.lock:
            if self.graph is None:
                return []
            return projector_list_module.lines(list(self.graph.instances.values()), self.sends.projectors, self.sends.screens)

    def other_outputs(self):
        """The Outputs that send the whole picture, as the Output list shows them (projector_list.others, #975)."""
        with self.lock:
            if self.graph is None:
                return []
            return projector_list_module.others(list(self.graph.instances.values()), self.sends.system,
                                                self.sends.screens.statuses(), self.sends.status)

    def add_output(self, picture, over, screen=None):
        """Add a Viewport Out showing `picture` ([instance, output]) and place it, as one edit
        (new_output.add_edits, #975). Returns its id. Raises ManifestError, as while editing is locked."""
        with self.lock:
            patch = self.patch()
            batch, iid = new_output.add_edits(patch, self.module_of({"module": mapping_module.MODULE}), picture, over, screen)
            self.apply_edits(batch, label=f"Add {edits_module.default_name(iid, mapping_module.MODULE)}", before=patch, outputs=True)
            return iid

    def place_full_screen(self, instance_id):
        """Put a Viewport Out in the place of a Full Screen, on the same display, so that what it shows can
        be placed on the canvas: one edit (new_output.place_edits). Returns its id. Raises
        ManifestError, as for one that shows a Viewport Out's picture, and while editing is locked."""
        with self.lock:
            inst = self._instance(str(instance_id))
            if inst is None or "fullscreen" not in inst.manifest.services:
                raise ManifestError(f"{instance_id!r} isn't a Full Screen of this patch")
            by = projector_list_module.placed_by(inst, list(self.graph.instances.values()))
            if by is not None:
                raise ManifestError(f"{inst.name} shows {by.name}'s picture: place that one")
            patch = self.patch()
            display = projector_list_module.full_screen_at(inst, self.sends.screens, self.sends.projectors)
            batch, iid = new_output.place_edits(patch, inst.id, display)
            self.apply_edits(batch, label=f"Place {inst.name} on the canvas", before=patch, outputs=True)
            return iid

    def identify_screens(self):
        """Show each screen's number on it for a few seconds, with the names of the outputs on it
        (projectors.Projectors.identify)."""
        with self.lock:
            instances = list(self.graph.instances.values()) if self.graph is not None else []
            names = projector_list_module.named_on(instances, self.projector_list(), self.sends.projectors, self.sends.screens)
        self.sends.projectors.identify(names)

    def mapping_names(self):
        """The mapping files kept (mapping.Mappings), sorted ignoring case."""
        return self.mappings.names()

    def save_mapping(self, instance_id, name, notify=True):
        """Save a Mapping's calibration (its mapping, output size and blend parameters) as a mapping file; returns
        the name as kept. Raises ValueError (not a Mapping, a name that can't be a file name, no
        settings folder) or OSError."""
        with self.lock:
            state = self.mapping(instance_id)
            targets = self._mapping(instance_id).values.targets     # not mid-glide
        kept = self.mappings.save(name, state["mapping"], *state["size"],
                                  blend={k: targets[k] for k in mapping_module.BLEND_PARAMETERS})
        if notify:
            self._changed()
        return kept

    def load_mapping(self, instance_id, name, notify=True):
        """Load a mapping file onto a Mapping: its mapping replaces the instance's as one live edit
        (one undo step, which brings the surfaces back), and its output size and blend parameters
        are set (as a control message sets them: outside the undo). Raises ValueError: not a Mapping, or
        no such file."""
        doc = self.mappings.read(name)
        with self.lock:
            inst = self._mapping(instance_id)
            self.apply_edits([{"op": mapping_module.MAP, "id": inst.id, "mapping": doc["mapping"]}])
            for key in ("width", "height"):
                if key in doc:
                    inst.values.set(key, [doc[key]])
            for key, value in doc.get("blend", {}).items():     # its blend curve and black level
                if inst.manifest.parameter(key) is not None:
                    inst.values.set(key, [value])
        if notify:
            self._changed()

    def _library_name(self, name):
        """A library Group's name as the library has it (`name` matched ignoring case)."""
        key = str(name).strip().lower()
        return next((n for n in self.group_library.names() if n.lower() == key), str(name).strip())

    def swap_group(self, gid, name):
        """Swap Group gid's inside for the library Group `name` (swap.py), as one live edit
        (apply_edits: compiled and run once off air, swapped in on a frame boundary; one undo
        step), a cue: it goes in while editing is locked. Raises ValueError (ManifestError included):
        no such Group or library Group, or one the host can't run; nothing changes."""
        doc = self.group_library.read(name)
        with self.lock, self._as_cue():
            if self.graph is None:
                raise RuntimeError("no patch loaded")
            patch = self.patch()
            batch = swap_module.swap_edits(patch, gid, doc, self._library_name(name))
            self.apply_edits(batch, label=swap_module.label(patch, gid, self._library_name(name)), before=patch)

    def save_look(self, router_id, input_, name):
        """Save chain to library (the deprecated /look/save): the chain upstream of a Router input
        (n, or its port id) is grouped, as one undo step, unless a Group's output already feeds it,
        and that Group is saved to the Group library as `name`, replacing one of that name (as
        saving a Look did). Returns {"name" as kept, "revision"}. Raises ValueError (nothing wired
        there, a name that can't be a file name, no settings folder) or OSError."""
        with self.lock:
            if self.graph is None:
                raise RuntimeError("no patch loaded")
            target = self._look_target(router_id, input_)
            group_library_module.check(name)                # refused before the patch changes
            if self.group_library.folder is None:
                raise ValueError("there is no settings folder to keep Groups in")
            patch = self.patch()
            gid = swap_module.feeding(patch, target)
            if gid is not None:
                return node_graph.save_group(self, gid, name, replace=True)
            ids = looks_module.upstream(patch, target)
            if not ids:
                raise ManifestError(f"nothing is wired into {target[0]}/{target[1]}")
            inside = next((g for g in groups_module.of(patch) if set(g["members"]) & set(ids)), None)
            if inside is not None:
                raise ManifestError(f"the chain on {target[0]}/{target[1]} holds part of {inside.get('name')}, and "
                                    "Groups don't nest yet: save that Group, or group the chain by hand")
            gid = edits_module.free_id(patch, groups_module.PREFIX)
            self.apply_edits([{"op": groups_module.GROUP, "ids": ids, "id": gid, "name": name.strip()}], before=patch)
            try:
                return node_graph.save_group(self, gid, name, replace=True)
            except Exception:
                self.undo()                                 # the grouping too: nothing changes
                raise

    def load_look(self, router_id, input_, name):
        """The deprecated Look alias: the library Group `name` onto a Router input (n, or its
        port id): a Swap of the Group feeding it, else its chain replaced by the Group, as one live
        edit (swap.look_edits), a cue as a Swap is. Raises ValueError (ManifestError included): no such
        library Group or input, or one the host can't run; nothing changes."""
        doc = self.group_library.read(name)
        with self.lock, self._as_cue():
            if self.graph is None:
                raise RuntimeError("no patch loaded")
            patch = self.patch()
            target = self._look_target(router_id, input_)
            kept = self._library_name(name)
            gid = swap_module.feeding(patch, target)
            if gid:
                label = swap_module.label(patch, gid, kept)
            else:
                router = next(i for i in patch["instances"] if i["id"] == target[0])
                label = f"Add {kept} on {router.get('name') or router['id']} {target[1]}"
            self.apply_edits(swap_module.look_edits(patch, doc, target, kept), label=label, before=patch)

    def rename_instance(self, old, new):
        """Give an instance a new id; its control addresses follow. Ids are lowercase letters,
        digits and _, starting with a letter. Raises ValueError."""
        with self.lock:
            inst = self._instance(old)
            if inst is None:
                raise ValueError(f"no instance {old!r} in the patch")
            if not INSTANCE_ID.match(new):
                raise ValueError(f"an instance id is lowercase letters, digits and _, not {new!r}")
            if new in HOST_IDS:
                raise ValueError(f"{new!r} is the host's own (its addresses), not an instance id")
            if new != inst.id and self._instance(new) is not None:
                raise ValueError(f"there is already an instance {new!r}")
            if groups_module.find(self.fields, new) is not None:
                raise ValueError(f"there is already a Group {new!r}")
            if groups_module.FIELD in self.fields:          # its Group's members, ports and Controls follow it
                self.fields[groups_module.FIELD] = groups_module.rename(self.fields[groups_module.FIELD], inst.id, new)
            if perform_module.FIELD in self.fields:         # its Perform view entries follow it
                self.fields[perform_module.FIELD] = perform_module.rename(self.fields[perform_module.FIELD], inst.id, new)
            if cues_module.FIELD in self.fields:            # and its cues
                self.fields[cues_module.FIELD] = cues_module.rename(self.fields[cues_module.FIELD], inst.id, new)
                self.cue_list.rename(inst.id, new)
            if "layout" in self.fields:                     # a Viewer's pane follows it
                self.fields["layout"] = layout_module.rename(self.fields["layout"], inst.id, new)
            if new != inst.id:                              # Viewers following it follow it (#401)
                follow_rename(self.graph.instances, inst.id, new)
            self.graph.rename(inst.id, new)
            self._edits_applied += 1
            if new != inst.id:              # the history's steps name the old id
                self._graph_history.clear()
        self._changed()

    def reroll_seed(self, instance_id):
        """Give an instance a new random seed (a variation without touching its parameters);
        returns it. Raises ValueError for an unknown instance."""
        with self.lock:
            inst = self._known_instance(instance_id)
            old = inst.seed
            while inst.seed == old:
                inst.seed = secrets.randbelow(SEEDS)
        self._changed()
        return inst.seed

    # ------------------------------------------------------------ live edits (edits.py)
    def apply_edits(self, edits, label=None, before=None, outputs=False):
        """Apply live edits (edits.py) to the running patch as one change: the edited patch is
        checked as load_patch checks one, compiled and run once off air, then swapped in on a
        frame boundary; instances it keeps keep their values, glides and rate positions, and
        feedback loops their memory. Raises ManifestError (a ValueError) for an edit that can't
        apply; the running patch is unchanged. From a thread other than the one that made the
        host, the edits are checked now and applied between frames: their graph is built and
        warmed up as the next frame ends and swapped in as the one after starts (#735), so neither
        frame takes all of it (_apply_pending_edits). Edits that only place or name boxes (the
        node graph's) apply at once, in place, compiling nothing (from another thread, at the next
        frame, after any edit before them).
        A batch that changes the graph's structure or layout is one step of the node graph's
        history (graph_history.py), named `label` (else graph_history.label says what it did);
        [{"op": "undo"}] and [{"op": "redo"}], a batch of their own, take one back or again
        (undo, redo); a reset's step (reset) sets its values back, or again, compiling nothing.
        `before`: the running patch, from a caller that has just read it (patch()) in this same hold of
        the lock; nothing may change it after (the history keeps it). `outputs`: made in the Outputs
        window, whose own Undo and Redo ([{"op": "outputs_undo"}], [{"op": "outputs_redo"}],
        outputs_undo.py) then have it among their steps; from another thread it is Edit > Undo's only."""
        with self.lock:
            if self.graph is None:
                raise RuntimeError("no patch loaded")
            if before is None:
                before = self.patch()
            self._outputs_order.batch()
            window, took = outputs_undo.op_of(edits), None
            if window is not None:
                histories = {i: h for i, h in self._map_history.items() if i in self.graph.instances}
                took = outputs_undo.plan(self._outputs_order, histories, self._graph_history, window)
                edits, self.outputs_stepped = took.edits, {"ids": took.ids, "what": took.what, "passed": took.passed}
            back = self._history_op(edits)
            wanted = self._graph_history.values(back) if back is not None else None
            if wanted is not None:                  # a reset's step: its values put back as they were
                for iid, pid, v in wanted:
                    inst = self.graph.instances.get(iid)
                    p = inst.manifest.parameter(pid) if inst is not None else None
                    if p is not None:
                        self._put_value(inst, p, v)
                self._graph_history.moved(back, self._outputs_order.now)
            elif back is not None and self._graph_history.states(back) is not None:
                for iid, state in self._graph_history.states(back):     # a copy's, swap's or reset to defaults'
                    inst = self.graph.instances.get(iid)
                    if inst is not None:
                        self._put_state(inst, state)
                self._graph_history.moved(back, self._outputs_order.now)
            elif back is not None:
                edited, _ = self._graph_history.target(before, back)    # raises: nothing changes
                if not self._apply_edited(before, edited, edits, label, in_place=self._same_graph(before, edited)):
                    return
                self._graph_history.moved(back, self._outputs_order.now)
                for iid in took.ids if took else ():                    # a lock the Mapping keeps as well
                    self._map_history[iid].step(None, back)
                self._record_mappings(before, edited, edits, set(took.ids if took else ()))     # one it turned is a step there too
            elif not self._edit(before, edits, label, outputs and not took):       # an undo makes no step
                return
            elif took and took.twin is not None:
                self._graph_history.unstamp(took.twin)
        self._changed()                         # outside the lock, as load_patch's

    def _edit(self, before, edits, label, outputs=False):
        """apply_edits for a batch other than undo or redo (host locked): whether it applied now
        (False: nothing to apply, or it waits for the next frame)."""
        saved, made = {iid: h.saved() for iid, h in self._map_history.items()}, self._outputs_order.made
        selected, marks = dict(self._map_selected), dict(self._map_marks)
        try:
            edits, undoing, sizes = self._map_history_edits(before, edits)
            if edits is None:               # only a gesture's start or end, or an output's size: nothing to apply
                self._take_sizes(sizes, undoing)
                return bool(sizes)
            edited = edits_module.apply(before, edits, self._main_ports, self._base_name)
            if old_names.mentioned(edits):      # a Group file's or a copy's from 0.3 (else no look: every edit pays)
                edited = old_names.bring_up_to_date(edited, self.registry)
            self._check_controls(edited)
            self._check_inputs(before, edited, edits)
            self._check_marks(edited, edits)
            self._record_mappings(before, edited, edits, undoing)
        except Exception:                   # nothing applied: the undo history as it was
            for iid, state in saved.items():
                self._map_history[iid].restore(state)
            for iid in set(self._map_history) - set(saved):
                del self._map_history[iid]
            self._outputs_order.made = made
            self._map_selected.clear()
            self._map_selected.update(selected)
            self._map_marks.clear()
            self._map_marks.update(marks)
            raise
        was = {iid: inst.manifest for iid, inst in self.graph.instances.items()}
        if not self._apply_edited(before, edited, edits, label, self._in_place(edits)):
            return False
        self._take_sizes(sizes, undoing)
        after = self._patch_after(before, edited, was)
        had = {i["id"] for i in before["instances"]}
        for iid in [i for i in self._map_history if i not in had and i in self.graph.instances]:
            del self._map_history[iid]      # a new output under a removed one's id: those steps weren't its own
        at = self._outputs_order.now if outputs else None
        if self._graph_history.record(label or graph_history.label(before, edits, after), before, after, at) and at is not None:
            self._outputs_order.make()
        return True

    def _check_controls(self, edited):
        """Raises ManifestError for a Group's Control, or a Perform view entry, on a parameter its
        instance's module hasn't, as edited: its rows grown (a Compositor's opacity2, #560)."""
        raw = {i["id"]: i for i in edited["instances"]}
        wired_in, wired_out = _wired(edited)
        picked = [c["param"] for g in groups_module.of(edited) for c in g.get("controls", [])]
        grown = {}
        for iid, pid in picked + [e["param"] for e in perform_module.of(edited)]:
            if iid not in grown:
                grown[iid] = self._grown(raw[iid], wired_in, wired_out)
            m = grown[iid]
            if not m.missing and m.parameter(pid) is None:      # a stand-in keeps the instance's (#430)
                raise ManifestError(f"{raw[iid].get('name') or iid} has no parameter {pid!r}")

    def _check_inputs(self, before, edited, edits):
        """Raises ManifestError for a group_input edit of an output its source's module hasn't."""
        wanted = [e for e in edits if isinstance(e, dict) and e.get("op") == groups_module.ADD_INPUT]
        if not wanted:
            return
        raw = {i["id"].lower(): i for i in edited["instances"]}
        # as the source was: a batch may move a Matrix's only wire from that output onto the Group
        wired_in, wired_out = _wired({**before, "wires": before.get("wires", []) + edited.get("wires", [])})
        for e in wanted:
            inst = raw.get(str(e["from"][0]).lower())
            if inst is None:
                continue
            m = self._grown(inst, wired_in, wired_out)
            if not m.missing and e["from"][1] not in {p.id for p in m.outputs}:
                raise ManifestError(f"{inst.get('name') or inst['id']} has no output {e['from'][1]!r}")

    def _regrows(self, before, edited):
        """Whether going from patch `before` to `edited` gives an instance other ports though no
        wire changed: a Matrix output a Group holds, or no longer does."""
        changed = {iid for iid, _ in groups_module.all_held(before) ^ groups_module.all_held(edited)}
        if not changed:
            return False
        wired_in, wired_out = _wired(edited)
        return any(self._grown(raw, wired_in, wired_out) != self.graph.instances[raw["id"]].manifest
                   for raw in edited["instances"] if raw["id"] in changed and raw["id"] in self.graph.instances)

    def _check_marks(self, edited, edits):
        """Each instance a batch marks for performance (performance_marks.py) keeps only the marks
        that differ from its module's, and one it puts on or takes off the controller
        (controller_flag.py) its flags by its parameters' ids; raises ManifestError for a parameter
        it hasn't."""
        ops = (*performance_marks.OPS, *controller_flag.OPS)
        marks = [e for e in edits if isinstance(e, dict) and e.get("op") in ops and "param" in e]
        marking = {str(e["param"][0]).lower() for e in marks}
        wired_in, wired_out = _wired(edited)
        for n, raw in enumerate(edited["instances"]):
            if raw["id"].lower() not in marking:
                continue
            raw = edited["instances"][n] = dict(raw)        # (edits.apply's result shares its instances)
            m = self._grown(raw, wired_in, wired_out)       # as edited: its rows grown, its items held
            for e in marks:
                if str(e["param"][0]).lower() == raw["id"].lower() and m.parameter(e["param"][1]) is None:
                    raise ManifestError(f"{raw.get('name') or raw['id']} has no parameter {e['param'][1]!r}")
            performance_marks.normalize(raw, m)
            controller_flag.normalize(raw, m)

    def performance_marked(self, iid):
        """The ids of instance `iid`'s parameters marked for performance (performance_marks.py,
        MagicLumenSynth#552), in its module's order: what the TouchOSC export draws faders for
        under a Matrix output that routes it. Raises KeyError for an instance the patch hasn't."""
        with self.lock:
            inst = self._instance(str(iid))
            if inst is None:
                raise KeyError(f"no instance {iid!r} in the patch")
            return performance_marks.marked(inst.manifest, inst.extra)

    def undo(self):
        """Take back the node graph's last step (graph_history.py), as a live edit. Raises
        ManifestError when there is nothing to undo or the graph has changed since."""
        self.apply_edits([{"op": graph_history.UNDO}])

    def redo(self):
        """Apply again the node graph's last step undone. Raises ManifestError as undo does."""
        self.apply_edits([{"op": graph_history.REDO}])

    def perform(self):
        """The Perform view's entries (perform.py, MagicLumenSynth#403): [{"param": [instance,
        parameter], "name"?}, ...] in their order, a copy; [] with none picked."""
        with self.lock:
            return copy.deepcopy(perform_module.of(self.fields))

    def _deck(self):
        """What the cue list works the running patch through (cue_deck.Deck, host locked)."""
        def fire(inst, tid):
            inst.values.set(tid, [])
            for fn in list(self.trigger_listeners):
                fn(inst.id, tid)

        def cut(router, n):             # now, in place of any cut still waiting for its beat or bar
            self._queued = [q for q in self._queued if not (q[1] is router and q[2] == bus_router.BUSES[0])]
            router.values.set(bus_router.BUSES[0], [n])
        return cue_deck.Deck(self.graph, fire, cut)

    def _step_cues(self, cuts):
        """Start the cue whose time has come (host locked), once the frame's Triggers and the operator's
        `cuts` (_land_triggers) have landed."""
        cues, last = cues_module.of(self.fields), self._cues_time
        self._cues_time = self.time
        if not cues and self.cue_list.current is None:
            return
        dt = 0.0 if last is None else min(max(self.time - last, 0.0), MAX_STEP)    # as the Media step
        if self.cue_list.step(cues, dt, self._deck(), cuts):
            self._changed()

    def cues(self):
        """The cue list for the page (cues.py): {"cues": [{"id", "media", "end", "name"?, "problem" (why it
        wouldn't play, or None)}], "current" and "next" (places, 1 the first; 0: none), "remaining"
        (seconds left of the running one's clip, or None)}."""
        with self.lock:
            cues, deck = cues_module.of(self.fields), self._deck()
            at, following = self.cue_list.place(cues), self.cue_list.next(cues)
            return {"cues": [{**c, "problem": deck.problem(c["media"]) if cues_module.plays(c) else cues_module.UNKNOWN} for c in cues],
                    "current": 0 if at is None else at + 1, "next": 0 if following is None else following + 1,
                    "remaining": None if at is None else deck.remaining(self.cue_list.playing)}

    def history(self):
        """What the node graph's Undo and Redo would take: {"undo": its step's label, or None,
        "redo": likewise} (Edit > Undo Remove Pattern 3)."""
        with self.lock:
            return self._graph_history.labels()

    def history_only(self, field):
        """Whether the step Undo, and the one Redo, would take changed only the patch's `field`:
        {"undo": bool, "redo": bool} (graph_history.History.only)."""
        with self.lock:
            return self._graph_history.only(field)

    @staticmethod
    def _history_op(edits):
        """True for an undo batch, False for a redo one, None for any other. Raises ManifestError
        for undo or redo among other edits."""
        if not isinstance(edits, (list, tuple)):
            return None
        ops = [e.get("op") if isinstance(e, dict) else None for e in edits]
        found = [op for op in ops if op in (graph_history.UNDO, graph_history.REDO)]
        if not found:
            return None
        if len(ops) != 1:
            raise ManifestError(f"{found[0]} is a batch of its own")
        return found[0] == graph_history.UNDO

    @staticmethod
    def _same_graph(a, b):
        """Whether patches a and b have the same instances (modules, versions) and wires, so going
        from one to the other only moves, names or shows boxes: nothing to compile."""
        def shape(p):
            return ({(i["id"], i.get("module"), i.get("version")) for i in p["instances"]},
                    graph_history.structure(p)[1])
        return shape(a) == shape(b)

    def _apply_edited(self, before, edited, edits, label, in_place):
        """apply_edits' step from the patch `before` to `edited` (host locked): in place, or
        compiled and swapped in. False if it waits for the next frame (_swap_in)."""
        self._rename_sources(before, edited)
        if in_place and not self._regrows(before, edited):
            same = {id(raw) for raw in before["instances"]}
            for raw in edited["instances"]:         # boxes moved or named in the node graph:
                if id(raw) in same:                 # (the edits left this one alone)
                    continue
                raw = plain_copy(raw)               # what is set below is the instance's own
                inst = self.graph.instances[raw["id"]]     # in place, nothing compiles (any thread)
                inst.name = str(raw.get("name", raw["id"]))
                if short_labels.own(raw):               # its own short label (#581)
                    inst.extra[short_labels.FIELD] = short_labels.own(raw)
                else:
                    inst.extra.pop(short_labels.FIELD, None)
                if "position" in raw:
                    inst.extra["position"] = raw["position"]
                else:
                    inst.extra.pop("position", None)
                for key in (edits_module.HIDDEN, compositor_module.ORDER):   # a Matrix's visible
                    if key in raw:                      # points, a Compositor's z order
                        inst.extra[key] = list(raw[key])
                    else:
                        inst.extra.pop(key, None)
                if matrix_module.is_matrix(inst):       # a Matrix's outputs' labels (#551)
                    if matrix_module.labels(raw):         # those well formed (a hand-edited patch's)
                        inst.extra[matrix_module.LABELS] = matrix_module.labels(raw)
                    else:
                        inst.extra.pop(matrix_module.LABELS, None)
                if mapping_module.COLOUR in raw:        # a Mapping's colour (#461)
                    inst.extra[mapping_module.COLOUR] = raw[mapping_module.COLOUR]
                for lock in mapping_module.LOCKS:       # a Mapping's locks (#465)
                    if raw.get(lock) is True:
                        inst.extra[lock] = True
                    else:
                        inst.extra.pop(lock, None)
                if mapping_module.FIELD in raw:         # a Mapping's surfaces: drawn next frame
                    inst.extra[mapping_module.FIELD] = raw[mapping_module.FIELD]
                if combine_module.FIELD in raw:         # a Combine's tiles and screen: next frame
                    inst.extra[combine_module.FIELD] = raw[combine_module.FIELD]
                if performance_marks.overrides(raw):    # its Performance marks (#552)
                    inst.extra[performance_marks.FIELD] = dict(performance_marks.overrides(raw))
                else:
                    inst.extra.pop(performance_marks.FIELD, None)
                if isinstance(raw.get(controller_flag.FIELD), dict):    # its parameters off the controller (#835)
                    inst.extra[controller_flag.FIELD] = dict(raw[controller_flag.FIELD])
                else:
                    inst.extra.pop(controller_flag.FIELD, None)
            self._regrow_mappings(edited)
        elif not self._swap_in(before, edited, edits, label):
            return False
        self.fields.pop(groups_module.FIELD, None)      # the Groups as edited (a view: nothing compiles)
        if groups_module.of(edited):
            self.fields[groups_module.FIELD] = plain_copy(groups_module.of(edited))
        self.fields.pop(perform_module.FIELD, None)     # the Perform view as edited (a view too)
        if perform_module.of(edited):
            self.fields[perform_module.FIELD] = plain_copy(perform_module.of(edited))
        self.fields.pop(cues_module.FIELD, None)        # the cue list as edited
        if cues_module.lists(edited):
            self.fields[cues_module.FIELD] = plain_copy(cues_module.lists(edited))
        self.fields.pop(controller_layout.FIELD, None)  # the Layout document as edited (the builder's, #688)
        if controller_layout.of(edited):
            self.fields[controller_layout.FIELD] = plain_copy(controller_layout.of(edited))
        self._forget_surfaces(before, edited)
        self._place_viewports()
        self._edits_applied += 1
        return True

    def _place_viewports(self):
        """Every 1:1 viewport on its pixels (mapping.placed, #972), from its output's size and the
        canvas's now (host locked): before a frame is drawn and before a Mapping is read, so nothing
        sees a region that a change of either has left behind. A new field where one moved, never a
        change in place: the service checks a field again only when it is a new one."""
        for inst in self.graph.instances.values() if self.graph is not None else ():
            field = inst.extra.get(mapping_module.FIELD)
            if field is None or not mapping_module.is_mapping(inst):
                continue
            if any(mapping_module.PIXELS in s for s in field["surfaces"]):
                inst.extra[mapping_module.FIELD] = mapping_module.placed(
                    field, MappingService.output_size(self.graph.values(inst)), self.size)

    def _regrow_mappings(self, edited):
        """After in-place edits (host locked): each Mapping's per-surface parameters follow its
        surfaces, added at their defaults or dropped (modulators too), nothing compiling."""
        wired_in, wired_out = _wired(edited)
        for raw in edited["instances"]:
            if raw.get("module") == mapping_module.MODULE:
                inst, m = self.graph.instances[raw["id"]], self._grown(raw, wired_in, wired_out)
                if m != inst.manifest:              # surfaces added or removed (not a drag)
                    inst.manifest = m
                    inst.values.adopt(m)

    def _forget_surfaces(self, before, edited):
        """A surface an edit removed from a Mapping that stays takes the MIDI mappings of its
        parameters with it, as its id may come back for a new surface (host locked)."""
        after = {raw["id"]: raw for raw in edited["instances"]}
        for raw in before["instances"]:
            if raw.get("module") != mapping_module.MODULE or raw["id"] not in after:
                continue
            gone = set(mapping_module.items(mapping_module.of(raw))[mapping_module.SURFACES]) - set(
                mapping_module.items(mapping_module.of(after[raw["id"]]))[mapping_module.SURFACES])
            per_item = [p.id for p in self.module_of(raw).parameters if p.per_item == mapping_module.SURFACES]
            self.midi_map.forget([f"{PREFIX}/{raw['id']}/{sid}_{pid}" for sid in sorted(gone) for pid in per_item])

    def _history(self, iid):
        if iid not in self._map_history:
            self._map_history[iid] = mapping_module.History(order=self._outputs_order)
        return self._map_history[iid]

    def _map_history_edits(self, before, edits):
        """`edits` with a Mapping's undo, redo and gesture marks and transforms (mapping.HOST_OPS)
        turned into the edits they stand for (host locked; a transform reads the mapping as it was
        before the batch): (edits, or None when nothing is left to apply; the Mapping ids undone or
        redone; {id: the [width, height] its output takes, _take_sizes}). Raises ManifestError."""
        if not isinstance(edits, (list, tuple)):
            return edits, (), {}
        # an undone Mapping records no step, so a lock turned in the same batch would be none, and
        # Undo could then take back what was done before it while it is on
        dicts = [e for e in edits if isinstance(e, dict)]
        stepped = {str(e.get("id", "")).lower() for e in dicts
                   if e.get("op") in (mapping_module.MAP_UNDO, mapping_module.MAP_REDO)}
        for e in dicts:
            turns = e.get("op") == mapping_module.LOCK_OP or mapping_module.LOCKED in e     # or a padlock
            if turns and str(e.get("id", "")).lower() in stepped:
                raise ManifestError(f'{e.get("id")}: send its Undo or Redo apart from an edit that sets "locked"')
        out, undoing, now, sizes = [], set(), {}, {}
        for e in edits:
            op = e.get("op") if isinstance(e, dict) else None
            if op not in mapping_module.HOST_OPS:
                out.append(e)
                continue
            if op == mapping_module.MAP_BLEND:        # several Mappings: a `map` edit each
                out += self._blend_edits(before, e)
                continue
            raw = edits_module.instance(before, e.get("id"))
            if raw.get("module") != mapping_module.MODULE:
                raise ManifestError(f"{raw['id']} isn't a Viewport Out")
            if op == mapping_module.MAP_SELECT:        # the editor's selection: nothing to apply
                sid = e.get("surface")
                try:
                    self._map_selected[raw["id"]] = None if sid is None else mapping_module.find(
                        mapping_module.of(raw), sid)["id"]
                    if "points" in e or "keystone" in e:
                        corner = e.get("keystone")
                        if corner is not None and (isinstance(corner, bool) or corner not in (1, 2, 3, 4)):
                            raise mapping_module.MappingError(f"a keystone corner is 1-4, not {corner!r}")
                        self._map_marks[raw["id"]] = {"points": mapping_module.marks(e.get("points") or []),
                                                      "keystone": corner}
                except mapping_module.MappingError as err:
                    raise ManifestError(f"{raw['id']}: {err}") from None
                continue
            if op == mapping_module.MAP_TRANSFORM:     # px: of the output, or of the input (the canvas)
                inst = self.graph.instances[raw["id"]]
                size = (MappingService.output_size(self.graph.values(inst)) if e.get("which", "to") == "to"
                        else self.size)
                try:
                    moves = mapping_module.transform(mapping_module.of(raw), e, size)
                except mapping_module.MappingError as err:
                    raise ManifestError(f"{raw['id']}: {err}") from None
                out += [{**m, "id": raw["id"], **self._sent_by(e)} for m in moves]     # the pane's move stays the pane's
                continue
            if op == mapping_module.MAP_SIZE:          # its width and height, and its viewport with them
                size, m = e.get("size"), mapping_module.of(raw)
                limits = [self.graph.instances[raw["id"]].manifest.parameter(p).range for p in ("width", "height")]
                if not (isinstance(size, (list, tuple)) and len(size) == 2 and all(
                        isinstance(v, int) and not isinstance(v, bool) and low <= v <= high
                        for v, (low, high) in zip(size, limits))):
                    raise ManifestError(f"{raw['id']}: a size is [width, height], whole px, not {size!r}")
                try:
                    if e.get(mapping_module.HAND) is True:
                        mapping_module.refuse_resize(m, raw.get(mapping_module.LOCKED) is True)
                except mapping_module.MappingError as err:
                    raise ManifestError(f"{raw['id']}: {err}") from None
                was = MappingService.output_size(self.graph.values(self.graph.instances[raw["id"]]))
                corners = mapping_module.reshaped(m, self.size, was, size)
                if corners is not None:
                    out.append({"op": mapping_module.MAP_POINTS, "id": raw["id"], "surface": m["surfaces"][0]["id"], "which": "from",
                                "points": [[n, *p] for n, p in enumerate(corners, 1)], **self._sent_by(e)})
                self._history(raw["id"]).end()
                sizes[raw["id"]] = list(size)
                continue
            if op == mapping_module.MAP_KEYSTONE:      # the frame's corners: every point follows
                if e.get(mapping_module.HAND) is True and raw.get(mapping_module.KEYSTONE_LOCKED) is True:
                    raise ManifestError(f"{raw['id']}: the keystone is locked: unlock it beside the Keystone button")
                inst = self.graph.instances[raw["id"]]
                try:
                    moves = mapping_module.keystone(mapping_module.of(raw), e,
                                                    MappingService.output_size(self.graph.values(inst)))
                except mapping_module.MappingError as err:
                    raise ManifestError(f"{raw['id']}: {err}") from None
                out += [{**m, "id": raw["id"], **({mapping_module.OSC: True} if mapping_module.OSC in self._sent_by(e) else {})}
                        for m in moves]
                continue
            history = self._history(raw["id"])
            if op == mapping_module.MAP_GESTURE:
                if e.get("gesture") not in ("start", "end"):
                    raise ManifestError(f"a gesture starts or ends, not {e.get('gesture')!r}")
                history.start() if e["gesture"] == "start" else history.end()
                continue
            if raw["id"] not in now:
                now[raw["id"]] = mapping_module.of(raw)
            back = op == mapping_module.MAP_UNDO
            to = history.step(now[raw["id"]], back)
            if to is None:                  # nothing to undo (or redo): nothing changes
                continue
            if (took := history.top(not back)).sizes is not None:      # the output's size goes with it
                sizes[raw["id"]] = took.sizes[0 if back else 1]
            if isinstance(to, tuple):       # a lock turned: turn it back
                field, on = to
                part = {"part": mapping_module.KEYSTONE} if field == mapping_module.KEYSTONE_LOCKED else {}
                out.append({"op": mapping_module.LOCK_OP, "id": raw["id"], "locked": on, **part})
            else:
                out.append({"op": mapping_module.MAP, "id": raw["id"], "mapping": to})
                now[raw["id"]] = to         # where the batch's next step of it goes from
            undoing.add(raw["id"])
        return (None if edits and not out else out), undoing, sizes

    def _take_sizes(self, sizes, undoing):
        """Give each Viewport Out in `sizes`, {id: [width, height]}, its output size (FOLLOWS: the
        canvas's again), and keep what it had with its undo step, but for those `undoing` (host locked)."""
        for iid, size in sizes.items():
            inst = self.graph.instances[iid]
            ps = [inst.manifest.parameter(p) for p in ("width", "height")]
            was = [self._now_value(inst, p) for p in ps]
            for p, v in zip(ps, size):
                self._put_value(inst, p, v)
            if iid not in undoing and was != list(size):
                self._history(iid).record_size(mapping_module.of(inst.extra), was, list(size))

    @staticmethod
    def _sent_by(e):
        """An edit's marks of who sent it (mapping.HAND, mapping.OSC), for the edits it stands for."""
        return {mark: True for mark in (mapping_module.HAND, mapping_module.OSC) if e.get(mark) is True}

    def _blend_edits(self, before, e):
        """The blend helper's edit (mapping.MAP_BLEND) as one `map` edit per Mapping it names
        (host locked): each is its own Mapping's undo step. Raises ManifestError."""
        raws = self._blend_mappings(before, e.get("ids"))
        try:
            sizes = self._blend_sizes(raws)
            if mapping_module.unmatched(e["columns"], e["rows"], sizes, e.get("footprints"), e.get("overlap"),
                                        e.get("overlap_px")):     # unmatched projectors (#352)
                blended = mapping_module.blend_unmatched(
                    [mapping_module.of(raw) for raw in raws], e["columns"], e["rows"], sizes,
                    **{k: e[k] for k in ("footprints", "overlap", "overlap_px", "align") if e.get(k) is not None})
                return [{"op": mapping_module.MAP, "id": raw["id"], "mapping": m} for raw, m in zip(raws, blended)]
            shares = mapping_module.blend_shares(self._blend_sizes(raws), e.get("overlap"), e.get("overlap_px"),
                                                 e.get("columns"), e.get("rows"))
            blended = mapping_module.blend([mapping_module.of(raw) for raw in raws], e.get("columns"),
                                           e.get("rows"), shares)
        except mapping_module.MappingError as err:
            raise ManifestError(str(err)) from None
        return [{"op": mapping_module.MAP, "id": raw["id"], "mapping": m} for raw, m in zip(raws, blended)]

    def _blend_sizes(self, raws):
        """The output sizes (px) of the Mappings whose patch entries are `raws` (host locked; the
        batch's own patch is the running one, so they are all in the graph)."""
        return [MappingService.output_size(self.graph.values(self.graph.instances[raw["id"]])) for raw in raws]

    @staticmethod
    def _blend_mappings(before, ids):
        """The blend helper's Mappings' patch entries, in its order. Raises ManifestError."""
        if not isinstance(ids, list) or not ids:
            raise ManifestError(f"the blend helper's ids are a list of Viewport Outs, not {ids!r}")
        raws = [edits_module.instance(before, iid) for iid in ids]
        for raw in raws:
            if raw.get("module") != mapping_module.MODULE:
                raise ManifestError(f"{raw['id']} isn't a Viewport Out")
        if len({raw["id"] for raw in raws}) != len(raws):
            raise ManifestError("the blend helper names each Viewport Out once")
        return raws

    def blend_plan(self, ids, columns, rows, overlap=None, overlap_px=None, footprints=None, align=None):
        """What the blend helper would do with these Mappings on this canvas (mapping.blend_plan:
        their parts, stretch, and the canvas or overlap that keeps pixels square; for a row or
        column of unmatched projectors, or one with footprints, mapping.plan_unmatched), for the
        Mapping pane's preview. Raises ValueError."""
        with self.lock:
            raws = self._blend_mappings({"instances": [{"id": i.id, "module": i.manifest.id}
                                                       for i in self.graph.instances.values()]}, ids)
            try:
                sizes = self._blend_sizes(raws)
                if mapping_module.unmatched(columns, rows, sizes, footprints, overlap, overlap_px):
                    kw = {"footprints": footprints, "overlap": overlap, "overlap_px": overlap_px, "align": align}
                    return mapping_module.plan_unmatched(columns, rows, self.size, sizes,
                                                         **{k: v for k, v in kw.items() if v is not None})
                return mapping_module.blend_plan(columns, rows, self.size, sizes, overlap, overlap_px)
            except mapping_module.MappingError as err:
                raise ValueError(str(err)) from None

    def _record_mappings(self, before, edited, edits, undoing):
        """Keep each changed Mapping's mapping as it was, and each of its locks turned on or off, for
        its undo (host locked)."""
        was = {raw["id"]: raw for raw in before["instances"] if raw.get("module") == mapping_module.MODULE}
        for raw in edited["instances"]:
            old = was.get(raw["id"])
            if old is None or raw["id"] in undoing:
                continue
            turned = [f for f in mapping_module.LOCKS if (old.get(f) is True) != (raw.get(f) is True)]
            # a lock taken off is a step before the change it came with, one put on a step after it:
            # so Undo never takes back under a lock what was done before it
            for f in turned:
                if old.get(f) is True:
                    self._history(raw["id"]).record_lock(f, True)
            if old.get(mapping_module.FIELD) != raw.get(mapping_module.FIELD):
                mine = [e for e in edits if isinstance(e, dict) and str(e.get("id", "")).lower() == raw["id"].lower()]
                ops = {e.get("op") for e in mine}
                # the machine's screen and whether it is on are not the calibration: no step; nor is what OSC
                # moved, which would bury the window's own steps under one a message (#977)
                if (not ops or ops - {mapping_module.MAP_SCREEN, mapping_module.MAP_ON}) and not (
                        mine and all(e.get(mapping_module.OSC) is True for e in mine)):
                    # a 1:1 surface's region as it will be worked out (_place_viewports)
                    after = mapping_module.placed(mapping_module.of(raw), MappingService.output_size(
                        self.graph.values(self.graph.instances[raw["id"]])), self.size)
                    self._history(raw["id"]).record(        # a keystone drag: points and its frame
                        mapping_module.of(old), after,
                        bool(ops) and ops <= {mapping_module.MAP_POINTS, mapping_module.MAP_FRAME})
            for f in turned:
                if old.get(f) is not True:
                    self._history(raw["id"]).record_lock(f, False)

    def _rename_sources(self, before, edited):
        """Followers of a renamed instance's Measurements follow its new name (host locked)."""
        names = {raw["id"]: raw.get("name", raw["id"]) for raw in edited["instances"]}
        for raw in before["instances"]:
            old, new = raw.get("name", raw["id"]), names.get(raw["id"])
            if new is not None and new != old:
                self.measurements.rename(old, new)
                self.measures_out = [new + n[len(old):] if n.startswith(old + "/") else n
                                     for n in self.measures_out]
                for m, _ in self.measure_triggers:
                    if m["measure"].startswith(old + "/"):
                        m["measure"] = new + m["measure"][len(old):]
                for inst in self.graph.instances.values():
                    inst.values.rename_source(old, new)

    def measures(self):
        """The Measurements as of the last frame, for the page: [{"name", "label", "group",
        "polarity", "value", "send", "triggers"}] in the order offered; send: whether it goes out
        over OSC; triggers: the mappings it fires, [{"index", "target", "args", "level", "gap"}
        and "falls": true for one that fires falling]
        (index: its place in the patch's measure_triggers, for /lumensynth/measure/trigger/...)."""
        with self.lock:
            snap, out = self.measured, set(self.measures_out)
            fired = [{"index": n, **copy.deepcopy(m)} for n, (m, _) in enumerate(self.measure_triggers)]
        return [{"name": o.name, "label": o.label, "group": o.group, "polarity": o.polarity,
                 "value": snap.value(o.name), "send": o.name in out,
                 "triggers": [{k: v for k, v in t.items() if k != "measure"} for t in fired if t["measure"] == o.name]}
                for o in snap.offers()]

    def _measure_trigger(self, action, args):
        """/lumensynth/measure/trigger/add <measure> <Trigger's address> [<its args>...]: a new
        mapping (measure_triggers.LEVEL and GAP); .../set <index> <level> <gap> [<falls 1|0>]
        (falls: it fires falling past the level; left out, it stays as it was); .../remove
        <index>. Kept in the patch."""
        if action == "add":
            if len(args) < 2 or not all(isinstance(a, str) for a in args[:2]):
                return False, "not a Measurement's name and a Trigger's address"
            known = {address_key(t["address"]) for t in self.triggers()}
            if address_key(args[1]) not in known:
                return False, f"no Trigger {args[1]!r} in the patch"
            m = {"measure": args[0], "target": args[1], "args": list(args[2:]),
                 "level": measure_triggers_module.LEVEL, "gap": measure_triggers_module.GAP}
            self.measure_triggers.append((m, measure_triggers_module.Crossing(m["level"], m["gap"])))
            return True, ""
        n = whole(args[0]) if args else None
        if n is None or not 0 <= n < len(self.measure_triggers):
            return False, "not a mapping's index"
        if action == "remove" and len(args) == 1:
            del self.measure_triggers[n]
            return True, ""
        if action == "set" and len(args) in (3, 4):
            level, gap = first_number(args[1:2]), first_number(args[2:3])
            falls = whole(args[3]) if len(args) == 4 else None
            if level is None or gap is None or gap < 0 or (len(args) == 4 and falls not in (0, 1)):
                return False, "not a level, a gap (0 or more) and, if given, falls 1 or 0"
            m, crossing = self.measure_triggers[n]
            m["level"], m["gap"] = crossing.level, crossing.gap = float(level), float(gap)
            if falls is not None and bool(falls) != crossing.falls:
                crossing.falls, crossing.armed = bool(falls), False     # the other way: arm afresh
                if falls:
                    m["falls"] = True
                else:
                    m.pop("falls", None)
            return True, ""
        return False, "not add, set or remove with its arguments"

    def _measure_send(self, args):
        """/lumensynth/measure/send <name> <1|0>: send a Measurement out over OSC, or stop. The
        switch is kept by name, in the patch, even while nothing offers that Measurement."""
        n = whole(args[1]) if len(args) == 2 else None
        if not isinstance(args[0] if args else None, str) or n not in (0, 1):
            return False, "not a Measurement's name and 1 or 0"
        name = args[0]
        if n and name not in self.measures_out:
            self.measures_out.append(name)
        elif not n and name in self.measures_out:
            self.measures_out.remove(name)
        return True, ""

    def shown_outputs(self):
        """The ids of the Outputs someone can be watching, as far as the host can tell: a Full
        Screen or a Mapping's projector showing on a display, or an NDI or OMT Output with a
        receiver. Spout and Syphon send whether or not anything receives them, so they don't count."""
        shown = {i for i, o in self.sends.status.items() if o.get("sending") and o.get("system") in ("ndi", "omt")}
        for windows in (self.sends.screens, self.sends.projectors):
            shown |= {i for i, o in windows.statuses().items() if o.get("showing")}
        return sorted(shown)

    def _shown_names(self):
        """shown_outputs' names (host locked)."""
        g = self.graph
        return [g.instances[i].name if i in g.instances else i for i in self.shown_outputs()] if g is not None else []

    def edit_lock(self):
        """The edit lock (edit_lock.py): {"on_air": the names of the Outputs that engage it, "locked",
        "why": what an edit is refused with, or ""}."""
        with self.lock:
            names = self._shown_names()
            locked = self._edit_lock.locked(names)
            return {"on_air": names, "locked": locked, "why": edit_lock.refusal(names) if locked else ""}

    def lock_edits(self, locked=True):
        """Lock editing on air again, or unlock it by hand (locked=False), until the Outputs have gone
        off air. Off air it does nothing."""
        with self.lock:
            self._edit_lock.set(locked, self.shown_outputs())

    def check_unlocked(self):
        """Raises ManifestError while editing is locked (edit_lock): what would rebuild the running
        patch asks this first, unless it is a cue."""
        why = self.edit_lock()["why"]
        if why:
            raise ManifestError(why)

    @contextlib.contextmanager
    def _as_cue(self):
        """An edit applied in here (host locked) goes in though editing is locked: one a show plays,
        or one let in before the lock engaged."""
        was, self._cue = self._cue, True
        try:
            yield
        finally:
            self._cue = was

    def edit_refused(self, count=None):
        """Why a live edit that rebuilds the patch, leaving `count` instances (the same if None),
        can't go in now even with editing unlocked, or "": an Output is on air and the graphics card
        hasn't the room (edit_room.py)."""
        with self.lock:
            g = self.graph
            names = self._shown_names()
            if not names:
                return ""
            grows = count / max(1, len(g.instances)) if count is not None else 1.0
            return edit_room.refusal(names, self.memory.free,
                                     edit_room.needed(self._pictures, self.pool.spare_bytes, grows),
                                     exact=quality_module.LEVELS[self.quality].wires == "f4")

    def _swap_in(self, before, edited, edits, label=None):
        """apply_edits' compile and swap (host locked); False if the edits wait for the next frame."""
        had = {i["id"] for i in before["instances"]}
        for raw in edited["instances"]:
            if raw["id"] not in had and not INSTANCE_ID.match(str(raw["id"])):
                raise ManifestError(f"an instance id is lowercase letters, digits and _, not {raw['id']!r}")
            if raw["id"] not in had and raw["id"] in HOST_IDS:
                raise ManifestError(f"{raw['id']!r} is the host's own (its addresses), not an instance id")
        waits = threading.get_ident() != self._gl_thread or self._in_jobs     # OSC's: at_next_frame
        old = self.graph
        try:
            instances = self._instances(edited, None if waits else old.instances)
            for iid, inst in instances.items():     # a stand-in only keeps the place of one the patch
                if iid not in had and iid not in self._standins and inst.manifest.missing:     # opened with (#430)
                    raise ManifestError(inst.manifest.missing)
            if edits and self._ready is None:       # (one built ahead has its memory; [] is the host's own rebuild)
                if not self._cue:
                    self.check_unlocked()
                why = self.edit_refused(len(instances))
                if why:
                    raise ManifestError(why)
        except Exception:
            self._play_on(old)
            raise
        if waits:       # what was checked is what its graph is built of, if the patch is still the same then
            self._pending_edits.append((list(edits), label, (old, self._edits_applied, instances)))
            return False
        self._carry_values(instances)
        graph, self._ready = self._ready, None
        if graph is not None and not graph.adopt(instances):    # staged for a patch that has changed since
            self._release_staged(graph)
            graph = None
        staged = graph is not None
        try:
            if graph is None:
                graph = self._new_graph(self.size, instances)
                graph.warm_up(self.time, old=old)           # off air: compiles and runs once
            graph.take_over(old)
        except Exception:
            self._play_on(old)
            if staged:
                self._release_staged(graph)
            else:
                graph.release()
                self.programs.age()                         # what it compiled isn't kept for good
                self.pool.age()
            raise
        self.graph = graph                                  # the swap: the next frame runs it
        self._queued = [(point, graph.instances[q.id], pid, value)    # waiting Triggers and cuts
                        for point, q, pid, value in self._queued      # stay with the instances
                        if graph.instances.get(q.id) is not None]     # the edit keeps
        self._held = {id(graph.instances[q.id]): (graph.instances[q.id], ports)  # and so do held
                      for q, ports in self._held.values() if graph.instances.get(q.id) is not None}
        self._salvo_loaded = {id(graph.instances[q.id]): (graph.instances[q.id], name)     # and the Salvo
                              for q, name in self._salvo_loaded.values()                  # each loaded last
                              if graph.instances.get(q.id) is not None}
        self._filter_set_loaded = {id(graph.instances[q.id]): (graph.instances[q.id], name)   # and Filter set
                                   for q, name in self._filter_set_loaded.values()
                                   if graph.instances.get(q.id) is not None}
        old.release()
        self.programs.age()         # what only `old` drew with is spare for a few edits, then released
        self.pool.age()             # and so are the textures the new graph didn't take
        return True

    @staticmethod
    def _play_on(graph):
        """An edit of `graph` failed after its instances' values were given to the edited ones: they
        play on, their values their own again."""
        for inst in graph.instances.values():
            inst.play(inst.values)

    def _library_changed(self):
        if self._precompiled:               # (precompiled at launch: keep it so)
            self._precompile_due = True

    def precompile(self):
        """Compile what the Group library's Groups draw with, ahead of a Swap to them (#735): the
        app does it at launch, and the next frame after a Group is saved or removed does it again.
        Programs already compiled (the running patch's, a Group's that hasn't changed) aren't
        compiled again; what each Group needs is kept (programs.py: a holder of its own) until the
        library no longer has it. It also leaves spare textures for the running patch's wires in
        the pool (gl_pool.py), so the first edit's graph has them as later ones do. A Group the
        host can't build (a module it hasn't) is passed over. On the frame thread (GL)."""
        self._precompile_due = False
        old, self._precompiled = self._precompiled, []
        empty = {"format": PATCH_FORMAT, "instances": [], "wires": []}
        targets = collections.Counter()     # the pass targets a Group needs at most, by shape
        new = []                            # (program, its outputs) compiled now
        for name in self.group_library.names():
            try:
                doc = self.group_library.read(name)
                placed, _ = group_library_module.place_edits(empty, doc, name=name)
                patch = old_names.bring_up_to_date(edits_module.apply(empty, placed, self._main_ports, self._base_name),
                                                   self.registry)
                instances = self._instances(patch)
            except Exception as e:      # a Group the host can't build (a hand-edited file, a missing module)
                log.info("didn't precompile the Group %r: %s", name, e)
                continue
            holder = _Precompiled(name)
            self._precompiled.append(holder)
            watched = {source for inst in instances.values() for source in inst.wires.values()}
            watched |= {tuple(p["port"]) for g in groups_module.of(patch) for p in g.get("ports", [])
                        if p.get("dir") == groups_module.OUT}       # what it feeds outside, as placed
            targets |= collections.Counter(shape for inst in instances.values()
                                           for shape in target_shapes(inst.manifest, self.size))
            for inst in instances.values():
                m = inst.manifest
                if not m.outputs or m.missing:
                    continue
                rendered = [n for n, port in enumerate(m.outputs)
                            if n == 0 or (inst.id, port.id) in watched or any(h.port == port.id for h in m.history)]
                try:
                    fragment, passes = pass_sources(m, rendered)
                    for text, vertex, outputs in ((fragment, vertex_source(m), 1 if m.per_port_pass else len(rendered)),
                                                  *((p, VERTEX, 1) for p in passes)):
                        compiled = self.programs.compiled
                        program = self.programs.take(holder, vertex_shader=vertex, fragment_shader=text)
                        if self.programs.compiled != compiled:
                            new.append((program, outputs))
                except moderngl.Error as e:         # it fails as the Swap builds it, and says so there
                    log.info("didn't precompile %s in the Group %r: %s", inst.label, name, e)
        self._first_draws(new)
        for holder in old:
            self.programs.drop(holder)
        if self.graph is not None and not self._pool_filled:
            self._pool_filled = True
            shapes = collections.Counter(self.graph.shapes())
            self.pool.reserve((shapes | targets).elements())

    def _first_draws(self, programs):
        """Draw each of `programs` [(program, outputs it writes)] once, into a pixel of its own: a
        driver finishes compiling a program as it first draws with it (on the GPU, about as long
        as compiling), which would otherwise fall on the frame a Swap's graph warms up in."""
        if not programs:
            return
        textures = [self.ctx.texture((1, 1), 4, dtype="f2") for _ in range(max(n for _, n in programs))]
        fbos = {}
        try:
            for program, n in programs:
                if n not in fbos:
                    fbos[n] = self.ctx.framebuffer(color_attachments=textures[:n])
                fbos[n].use()
                vao = self.ctx.vertex_array(program, [])
                vao.render(moderngl.TRIANGLES, vertices=3)
                vao.release()
            self.ctx.finish()
        finally:
            for obj in (*fbos.values(), *textures):
                obj.release()

    def _carry_values(self, instances):
        """A live edit's `instances` (_instances') take the running graph's values where it has
        them, so each is where it was: its glides, rate positions; a new one starts as a patch
        load starts it."""
        old = self.graph
        for iid, inst in instances.items():
            was = old.instances.get(iid)
            if was is not None and _placeholder(was.manifest) != _placeholder(inst.manifest):
                # a placeholder became its plugin or shader (or back): its values as the patch
                inst.values.advance(self.time, clock=self.clock.reading(), measures=self.measured)
                # kept them (the placeholder had no parameters to carry)
            elif was is not None:
                inst.play(was.values)                       # where it is: glides, rate positions
                inst.values.adopt(inst.manifest)            # a grown or shrunk row's parameters
            else:
                inst.values.advance(self.time, clock=self.clock.reading(), measures=self.measured)   # as load_patch

    def _main_ports(self, raw):
        """(main input, main output) port ids of a patch instance's module (node_graph.main_ports)."""
        inst = self.graph.instances.get(raw.get("id")) if self.graph is not None else None
        if inst is not None and inst.manifest.missing:      # a stand-in: its ports are its wires' (#430)
            return node_graph.main_ports(inst.manifest)
        return node_graph.main_ports(self.module_of(raw))

    def _base_name(self, raw):
        """What a new box of a patch instance's module is called before its number
        (edits.apply's base_name): a pasted shader's, the name it was pasted with; None for others."""
        try:
            m = self.module_of(raw)
        except ManifestError:
            return None
        return shader_sources.pasted_tabs(m) and m.name

    def add_instance(self, instance):
        """Add an instance (a patch's instance dict; without an id it gets one) to the running
        patch; returns its id. See apply_edits."""
        with self.lock:
            instance, before = dict(instance), None
            if "id" not in instance and self.graph is not None:
                before = self.patch()
                instance["id"] = edits_module.free_id(before, instance.get("module"))
            self.apply_edits([{"op": edits_module.ADD, "instance": instance}], before=before)
            return instance.get("id")

    def remove_instance(self, instance_id):
        """Remove an instance and every wire into and out of it. See apply_edits."""
        self.apply_edits([{"op": edits_module.REMOVE, "id": instance_id}])

    def add_wire(self, source, target):
        """Wire `source` (instance, output port) into `target` (instance, input port or field-driven
        parameter), replacing the wire into it if there is one. See apply_edits."""
        self.apply_edits([{"op": edits_module.ADD_WIRE_OP, "from": list(source), "to": list(target)}])

    def remove_wire(self, target):
        """Remove the wire into `target` (instance, input port or parameter). See apply_edits."""
        self.apply_edits([{"op": edits_module.REMOVE_WIRE_OP, "to": list(target)}])

    def _apply_pending_edits(self):
        """At a frame's start: the live edits other threads sent, in order (#735). One that may
        compile (any but in-place edits) waits, with those behind it, for its graph, built and
        warmed up as this frame ends (_stage_pending), and lands at the start of the next, so a
        Swap's work is split between two frames instead of falling on one."""
        staged, self._staged = self._staged, None
        while self._pending_edits:
            edits, label, _ = self._pending_edits[0]
            mine = staged is not None and staged[0] is edits
            if not mine and not self._in_place(edits):
                break                                       # built as this frame ends
            self._pending_edits.pop(0)
            if mine and staged[1] is self.graph:
                self._ready = staged[2]
            elif mine and staged[2] is not None:            # built for a patch since replaced
                self._release_staged(staged[2])
            staged = None
            try:
                with self._as_cue():                        # they were let in as they were sent
                    self.apply_edits(edits, label)
            except ValueError as e:                         # the patch changed since they were checked
                log.warning("ignored live edit %s: %s", edits, e)
            finally:
                self._drop_ready()
        if staged is not None and staged[2] is not None:    # (none of its edits is left: a patch loaded)
            self._release_staged(staged[2])

    @staticmethod
    def _in_place(edits):
        """Whether a batch only places, names or shows boxes (edits.IN_PLACE): it compiles nothing."""
        return bool(edits) and all(isinstance(e, dict) and e.get("op") in edits_module.IN_PLACE for e in edits)

    def _drop_ready(self):
        graph, self._ready = self._ready, None
        if graph is not None:                               # not taken: its edits failed, or compiled nothing
            self._release_staged(graph)

    def _release_staged(self, graph):
        """Give up a staged graph. Its warm-up claimed the running FFGL plugin instances of the
        instances it shares with the running graph (ffgl_host.Pool.claim): they go back to the
        running graph's services first, so its release leaves them running."""
        claims = getattr(graph, "ffgl_claims", {})
        mine = {id(s) for inst in graph.instances.values() for s in inst.services}
        claims = {iid: (r, owner) for iid, (r, owner) in claims.items() if id(r.owner) in mine}   # not claimed since
        for r, owner in claims.values():
            r.owner = owner
        try:
            graph.release()
        finally:
            for iid, (r, owner) in claims.items():      # one it made afresh in its place is gone with it
                if owner is not None and iid not in self.ffgl.running:
                    self.ffgl.running[iid] = r
            self.programs.age()
            self.pool.age()

    def _stage_pending(self):
        """At a frame's end: build and warm up the graph of the first live edit waiting (see
        _apply_pending_edits), off air, without waiting for the GPU. An edit that won't apply, or
        compiles nothing, is staged with no graph: it applies, or fails, as it lands."""
        if not self._pending_edits or self._staged is not None:
            return
        edits, _, checked = self._pending_edits[0]
        graph = None
        try:
            graph = self._staged_graph(edits, checked)
        except Exception as e:                              # it fails again as it lands, and says why there
            log.debug("couldn't build live edit %s ahead: %s", edits, e)
        self._staged = (edits, self.graph, graph)

    def _staged_graph(self, edits, checked=None):
        """The Graph `edits` would swap in, warmed up, or None where it swaps nothing in. `checked`:
        (the graph running, how many edits had applied, the edited patch's instances) as the edits were
        checked: with neither changed since, their graph is built of those (#893)."""
        back = self._history_op(edits)
        if checked is not None and checked[0] is self.graph and checked[1] == self._edits_applied:
            instances = checked[2]
        elif back is not None:
            if self._graph_history.values(back) is not None or self._graph_history.states(back) is not None:
                return None                                 # a reset's, copy's or swap's step: values only
            before = self.patch()
            edited, _ = self._graph_history.target(before, back)
            if self._same_graph(before, edited):
                return None
            instances = self._instances(edited)
        else:
            instances = self._instances(edits_module.apply(self.patch(), edits, self._main_ports, self._base_name))
        for inst in instances.values():     # values of their own, as the patch has them: the running
            inst.values.advance(self.time, clock=self.clock.reading(), measures=self.measured)
        claims = {iid: (r, r.owner) for iid, r in self.ffgl.running.items()}
        graph = self._new_graph(self.size, instances)       # instances' are theirs until it lands (adopt)
        graph.ffgl_claims = claims          # what _release_staged hands back if it is given up
        try:
            graph.warm_up(self.time, wait=False, old=self.graph)
        except BaseException:
            self._release_staged(graph)
            raise
        return graph

    def _library_message(self, name, args):
        """/lumensynth/library/place <name> [<instance> <input>], /lumensynth/library/save <group>
        <name> (group_library.py)."""
        if not args or not all(isinstance(a, str) and a for a in args):
            return False, "not a Group's name"
        try:
            if name == group_library_module.SAVE_ADDRESS:
                if len(args) != 2:
                    return False, "not a Group and the name to save it as"
                node_graph.save_group(self, args[0], args[1])
            elif len(args) in (1, 3):
                node_graph.place_group(self, args[0], on=list(args[1:]) if len(args) == 3 else None)
            else:
                return False, "not a Group's name, and the instance and input whose wire it goes onto"
        except (ValueError, OSError) as e:                  # GroupExists and ManifestError are ValueErrors
            return False, f"can't: {e}"
        return True, ""

    def _edit_message(self, name, args):
        """/lumensynth/instance/add|remove|rename, /lumensynth/wire/add|remove (edits.py)."""
        try:
            if name == edits_module.RENAME_INSTANCE:
                if len(args) != 2 or not all(isinstance(a, str) for a in args):
                    return False, "not an instance and its new id"
                self.rename_instance(args[0], args[1])
                return True, ""
            found = edits_module.message(name, args)
            if found is None:
                return False, "not the edit's arguments"
            self.apply_edits(found)
        except ValueError as e:                             # ManifestError is a ValueError
            return False, f"can't apply the edit: {e}"
        return True, ""

    def breathe(self):
        """Between the steps of a long job that holds the lock once, on a thread other than the
        frame thread (a full listing for feedback or OSCQuery, 8-20 ms on a big patch): when a frame
        waits for the lock (run_live), let it go until the frame has it, then wait for it back. What
        the job reads after may be a frame newer than what it read before (#683). In a job
        (background.py) it lets go before the frame asks: as it is about to start, until it is over."""
        job = background_module.current()
        if not (self.frame_due or job is not None and job.due()) or self.lock._recursion_count() != 1:    # held
            time.sleep(0)                   # again: letting go once frees nothing; the GIL, to a frame thread waking up
            return
        self.lock.release()
        try:
            background_module.give_way()
            until = time.monotonic() + BREATHE_MOST
            while self.frame_due and time.monotonic() < until:
                time.sleep(0)               # the frame thread takes the lock
        finally:
            self.lock.acquire()

    def controls(self, breathe=False):
        """Every parameter's set value as [(address, [args])], in patch and manifest order and
        real units, with /norm for floats and /depth for field-driven ones: what feedback sends.
        A gliding float reports where it is going. A modulated parameter reports its value as
        modulated now (a rate: its speed), and its modulator's settings (/mod/<setting>): these
        change every frame, so feedback sends them at its capped rate (OscFeedback.tick). Last,
        the master clock's priority order (/lumensynth/clock_priority), whose first source is the
        one a controller's clock source shows; Link; the patch's saved colours (saved_colours.py); the Blackout (/lumensynth/blackout, where it is
        going: 1 on); the frame rate setting and its readout
        (/lumensynth/frame_rate, /lumensynth/fps, feedback only); the master tempo
        (/lumensynth/bpm, text to one decimal, feedback only). Each Router also reports how many inputs it offers
        (/lumensynth/<router>/inputs <n>, routers.inputs_in_use) and their labels
        (/lumensynth/<router>/inputs/labels <text> ..., routers.shown_input_labels), feedback only;
        each Matrix the Salvo it loaded last (/lumensynth/<matrix>/salvo/loaded <name>, "" none)
        and, after each output's crosspoint address, the inputs that routed there feed back
        (/lumensynth/<matrix>/<output>/loops <n> ..., matrix.feedback with every_route, #660), the
        inputs it offers and those its Filter unchecks (/lumensynth/<matrix>/<output>/offered <n> ...,
        /filtered <n> ..., #640, #941) and the
        Filter set loaded last (/lumensynth/<matrix>/filterset/loaded <name>);
        each parameter's label (_labels: a Control's name, a Matrix output's label) at its address
        + /label, feedback only (#526), and each instance's and Group's short label
        (/lumensynth/<id>/short_label, #581). Then each
        Measurement switched on to go out over OSC that something offers, as of the last frame
        (/lumensynth/measure/<name> <value>, measure_address), feedback only. Each instance's
        tally comes first among its values (/lumensynth/<instance>/tally on_air|previewed|idle,
        feedback only, #396), and each Take's /pending (1 while it waits for its point, #395).
        `breathe`: let a frame have the lock between instances (breathe; the caller mustn't hold it)."""
        out = []
        with self.lock:
            self._place_viewports()
            waiting, graph = self._waiting(), self.graph
            for inst in (list(graph.instances.values()) if graph else ()):
                if breathe:
                    self.breathe()
                    if self.graph is not graph:     # another patch loaded meanwhile: list that one
                        break
                if not is_viewer(inst):
                    out.append((TALLY_ADDRESS.format(instance=inst.id), [self._tally(inst.id)]))
                for p in inst.manifest.parameters:
                    self._param_feedback(inst, p, waiting, out)
                if routers.of(inst) is not None:    # how many inputs a controller's row offers, and their labels
                    out.append((ROUTER_INPUTS.format(instance=inst.id), [routers.inputs_in_use(inst)]))
                    out.append((ROUTER_LABELS.format(instance=inst.id),
                                routers.shown_input_labels(inst, self.graph.instances, groups_module.of(self.fields),
                                                          self.fields.get("name"))))
                if matrix_module.is_matrix(inst):   # the Salvo it loaded last, for a controller's light
                    self._matrix_feedback(inst, out)
                if mapping_module.is_mapping(inst):     # its surfaces' corners and mesh points
                    for surface in mapping_module.normalize(inst.extra.get(mapping_module.FIELD))["surfaces"]:
                        for word, which in WHICH_ADDRESS.items():
                            out += [(SURFACE_ADDRESS.format(instance=inst.id, surface=surface["id"], which=word,
                                                            n=n + 1), [float(x), float(y)])
                                    for n, (x, y) in enumerate(surface[which])]
                        mesh = surface.get("mesh")      # its mesh points, unless there are very many
                        if mesh and (mesh["rows"] + 1) * (mesh["cols"] + 1) <= mapping_module.MESH_FEEDBACK_MOST:
                            out += [(MESH_ADDRESS.format(instance=inst.id, surface=surface["id"], row=r, col=c), xy)
                                    for r, row in enumerate(mapping_module.mesh_output(surface) or []) for c, xy in enumerate(row)]
                    for m in mapping_module.normalize(inst.extra.get(mapping_module.FIELD))["masks"]:  # its masks'
                        out += [(MASK_ADDRESS.format(instance=inst.id, mask=m["id"], n=n + 1), [float(x), float(y)])
                                for n, (x, y) in enumerate(m["points"])]
                        out.append((MASK_ENABLED_ADDRESS.format(instance=inst.id, mask=m["id"]), [int(m["enabled"])]))
                    frame = mapping_module.frame(mapping_module.normalize(inst.extra.get(mapping_module.FIELD)))
                    out += [(KEYSTONE_ADDRESS.format(instance=inst.id, n=n + 1), [float(x), float(y)])
                            for n, (x, y) in enumerate(frame)]
            if self.clock.priority:             # the clock source a controller picked (#79)
                out.append((CLOCK_PRIORITY, list(self.clock.priority)))
            out.append((LINK_ADDRESS, [int(self.link.enabled)]))
            out += [(RESTART_ON_BAR, [int(self.clock.restart)]), (QUANTIZE_ADDRESS, [self.clock.quantize]),
                    (QUANTIZE_ADDRESS + LABEL, [QUANTIZE_SHORT[self.clock.quantize]]),
                    (BEATS_PER_BAR, [int(self.clock.beats_per_bar)]), (CLOCK_SOURCE, [self._clock_source()])]
            out.append((BLACKOUT_ADDRESS, [int(self.blackout.on)]))
            out += self.transport.controls()
            out += self.cue_list.controls(cues_module.of(self.fields))
            out += saved_colours_module.feedback(self.saved_colours)
            out += [(FRAME_RATE_ADDRESS, [str(self.frame_rate["rate"])]), (FPS_ADDRESS, [self.fps_readout]),
                    (BPM_ADDRESS, [f"{self.clock.bpm:.1f}"])]
            out += [(measure_address(n), [float(self.measured.value(n))])
                    for n in self.measures_out if n in self.measured]
            out += self._labels()
            out += self._control_feedback(out)
            again = self.graph is not graph
        return self.controls(breathe) if again else out

    def _matrix_feedback(self, inst, out):
        """What controls() says of a Matrix beside its parameters (host locked), added to `out`."""
        out.append((SALVO_LOADED.format(instance=inst.id), [self.salvo_loaded(inst)]))
        loops = matrix_module.feedback(inst, self.graph.instances, every_route=True)
        out += [(PARAM_ADDRESS.format(instance=inst.id, param=p.id) + LOOPS, loops.get(p.id, []))
                for p in inst.manifest.outputs]     # where a layout's button takes a hold (#660)
        off = matrix_module.filtered(inst)          # what each output offers, for its panel (#941),
        for p in inst.manifest.outputs:             # and leaves out, for a layout made before that
            address = PARAM_ADDRESS.format(instance=inst.id, param=p.id)
            out += [(address + OFFERED, matrix_module.offered(inst, p.id)), (address + FILTERED, off.get(p.id, []))]
        out.append((FILTER_SET_LOADED.format(instance=inst.id), [self.filter_set_loaded(inst)]))

    def _param_feedback(self, inst, p, waiting, out):
        """A parameter's entries in controls() (host locked), added to `out`: a Take's /pending,
        else its value (as modulated now), /norm for a float, /depth for a field-driven one and
        its modulator's settings (/mod/<setting>)."""
        if p.type == "trigger":
            if armable(inst, p):            # a Take: armed while it waits for its point
                out.append((PARAM_ADDRESS.format(instance=inst.id, param=p.id) + PENDING,
                            [int((id(inst), p.id) in waiting)]))
            return
        values = inst.values
        v, mod = values.targets[p.id], values.mods.get(p.id)
        key = seen = None
        if mod is None:                     # its entries kept while what they show stays (#669: a full
            seen = (v, values.range(p) if p.type == "float" else None,     # listing of a big patch
                    values.depths[p.id] if p.field else None)               # formatted thousands)
            key = (inst.id, p.id)
            kept = self._feedback_kept.get(key)
            if kept is not None and kept[0] is p and kept[1] == seen:
                out += kept[2]
                return
        else:
            v = values.modulated(p)
        addr = PARAM_ADDRESS.format(instance=inst.id, param=p.id)
        if p.type == "float":
            mine = [(addr, [float(v)]), (addr + "/norm", [float(to_norm(p, v, values.range(p)))])]
        elif p.type == "toggle":
            mine = [(addr, [int(v)])]
        else:
            mine = [(addr, [v])]
        if p.field:
            mine.append((addr + "/depth", [float(values.depths[p.id])]))
        if mod is not None:
            mine += [(f"{addr}/mod/{k}", [int(v) if isinstance(v, bool) else v]) for k, v in mod.shown().items()]
        elif key is not None:
            if len(self._feedback_kept) > FEEDBACK_KEPT:
                self._feedback_kept.clear()
            self._feedback_kept[key] = (p, seen, mine)
        out += mine

    def controls_of(self, params):
        """controls()' entries for the parameters `params` ({(instance id, parameter id)}), and the
        Group Controls that show them: what a batch of value messages changed (control_listeners),
        so a fader's stream doesn't list every value of the patch for each message (#669). With a
        route (a Matrix's crosspoint, a Router's output) among them, every Matrix's own entries too:
        which inputs feed back there, and what an output offers, follow the routes. Their
        instances' tallies, which a value can change (a Mixer at an end stops reading a side), go
        with moving_controls."""
        out, routed = [], False
        with self.lock:
            waiting = self._waiting()
            instances = self.graph.instances if self.graph else {}
            for iid, pid in sorted(params):
                inst = instances.get(iid)
                p = inst.manifest.parameter(pid) if inst is not None else None
                if p is not None:
                    self._param_feedback(inst, p, waiting, out)
                    routed = routed or _crosspoint(inst, p) or (
                        routers.of(inst) is not None and any(q.id == pid for q in inst.manifest.outputs))
            if routed:
                for inst in instances.values():
                    if matrix_module.is_matrix(inst):
                        self._matrix_feedback(inst, out)
            out += self._control_feedback(out)
        return out

    def moving_params(self):
        """{(instance id, parameter id)} of the parameters that move with no edit: modulated, or
        faded by an Auto (fades.py). OSCQuery streams these each tick (oscquery.values_of)."""
        with self.lock:
            fading = self.fades.moving()
            return {(inst.id, p.id) for inst in (self.graph.instances.values() if self.graph else ())
                    for p in inst.manifest.parameters
                    if p.type != "trigger" and (p.id in inst.values.mods or (id(inst.values), p.id) in fading)}

    def moving_controls(self):
        """The part of controls() that moves with no edit, from frame to frame: each instance's
        tally, each Take's /pending, each modulated parameter's and each fading one's (an Auto,
        fades.py) entries, the show position, the
        frame rate readout, the tempo and the Measurements; and the Group Controls that show
        those. Feedback lists these at its capped rate while a controller is connected
        (OscFeedback.tick), where listing every value (thousands, with labels) cost the frames
        several ms each time; an edit lists everything, a value message only its own (Host.control_listeners)."""
        out = []
        with self.lock:
            waiting, fading = self._waiting(), self.fades.moving()
            for inst in (self.graph.instances.values() if self.graph else ()):
                if not is_viewer(inst):
                    out.append((TALLY_ADDRESS.format(instance=inst.id), [self._tally(inst.id)]))
                for p in inst.manifest.parameters:
                    if (p.id in inst.values.mods or (id(inst.values), p.id) in fading
                            or (p.type == "trigger" and armable(inst, p))):
                        self._param_feedback(inst, p, waiting, out)
            out += self.transport.controls()
            out += [(FPS_ADDRESS, [self.fps_readout]), (BPM_ADDRESS, [f"{self.clock.bpm:.1f}"]),
                    (CLOCK_SOURCE, [self._clock_source()])]
            out += [(measure_address(n), [float(self.measured.value(n))])
                    for n in self.measures_out if n in self.measured]
            out += self._control_feedback(out)
        return out

    def _labels(self):
        """Each parameter's label (host locked; #526), feedback only, at its address + LABEL: a
        Group's Control's name; a Matrix output's label (matrix.output_label) where it isn't a
        Control. _control_feedback repeats a Control's at its own address, so a layout playing
        /lumensynth/<group>/<control> (or, later, a Control slot) relabels across a Swap too."""
        out, named = [], set()
        instances = self.graph.instances if self.graph else {}
        for g in groups_module.of(self.fields):
            for c in g.get("controls", []):
                if c["param"][0] in instances:
                    addr = PARAM_ADDRESS.format(instance=c["param"][0], param=c["param"][1])
                    named.add(addr)
                    out.append((addr + LABEL, [str(c.get("name") or groups_module.readable(c["id"]))]))
        for inst in instances.values():
            if matrix_module.is_matrix(inst):
                for p in inst.manifest.parameters:
                    addr = PARAM_ADDRESS.format(instance=inst.id, param=p.id)
                    if _crosspoint(inst, p) and addr not in named:
                        out.append((addr + LABEL, [matrix_module.output_label(inst, p.id)]))
        return out + self._short_labels()

    def short_labels(self):
        """{id: short label} of every instance and Group (#581): its own, else its name shortened (short_labels.py).
        Kept, and worked out again only after what can change one: an edit (a name, a label, a Group and who is in
        it; Undo too), an id's rename, another patch. Read it, never change it."""
        with self.lock:
            graph = self.graph
            if graph is None:
                return {}
            of = (weakref.ref(graph), self._edits_applied)
            if self._shorts[0] != of:
                self._shorts = (of, short_labels.labels(short_labels.of_instances(graph.instances),
                                                        groups_module.of(self.fields), self.fields.get("name")))
            return self._shorts[1]

    def _short_labels(self):
        """Each instance's and Group's short label (host locked), at /lumensynth/<id>/short_label."""
        return [(SHORT_LABEL.format(instance=iid), [text]) for iid, text in self.short_labels().items()]

    def _control_feedback(self, sent):
        """Each Group's Controls' feedback (host locked): what `sent` (controls()) has at the inner
        parameter's address and those below it, at the Control's own."""
        groups = groups_module.of(self.fields)
        if not groups or not sent:
            return []
        below = {}                          # (instance id, parameter id) -> what `sent` has at and below its
        for a, v in sent:                   # address, in order: looked through once, not once per Control
            parts = a.split("/", 4)         # "", "lumensynth", instance, parameter, the rest
            if len(parts) >= 4:
                below.setdefault((parts[2], parts[3]), []).append((a, v))
        out = []
        for g in groups:                    # an address made only for a Control whose parameter `sent` has:
            for c in g.get("controls", []):     # a fader's batch has one, a big patch hundreds of Controls,
                found = below.get((c["param"][0], c["param"][1]))   # whose addresses cost 0.8 ms (#683)
                if found:
                    cut = len(PARAM_ADDRESS.format(instance=c["param"][0], param=c["param"][1]))
                    own = PARAM_ADDRESS.format(instance=g["id"], param=c["id"])
                    out += [(own + a[cut:], v) for a, v in found]
        return out

    # ------------------------------------------------------------ Ableton Link (link_clock.py)
    def _link_path(self):
        return None if self.folder is None else os.path.join(self.folder, LINK_FILE)

    def _link_saved(self):
        """Whether Link was on when the host last ran (the settings folder's link.json)."""
        path = self._link_path()
        try:
            return path is not None and read_json(path, {}).get("enabled") is True
        except (OSError, ValueError):
            return False

    def set_link(self, on):
        """Switch Ableton Link on or off, and keep it in the settings folder. False if it
        couldn't be switched on (no Link here: Host.status's link error says why)."""
        with self.lock:
            ok = self.link.set_enabled(on)
        if ok and self._link_path() is not None:
            try:
                write_json(self._link_path(), {"enabled": self.link.enabled})
            except OSError:
                pass
        self._changed()
        return ok

    def check_quality(self, doc):
        """Raises ManifestError for a Quality that would rebuild the patch while editing is locked."""
        with self.lock:
            if quality_module.LEVELS[doc["level"]].wires != quality_module.LEVELS[self.quality].wires:
                self.check_unlocked()

    def set_quality(self, doc):
        """Set the Quality ({"level"}: quality.LEVELS) and keep it in the settings folder. Where
        it changes how the wires are kept, the running patch is loaded again as it is, at once
        on the frame thread and before the next frame from another (as a canvas change is: its
        feedback loops and histories start empty). Returns the setting; raises ValueError for
        one that won't do."""
        with self.lock:
            doc = settings_module.check_quality(doc)
            wires = quality_module.LEVELS[self.quality].wires
            self.check_quality(doc)
            self.quality = doc["level"]
            if self.graph is not None and quality_module.LEVELS[self.quality].wires != wires:
                if threading.get_ident() == self._gl_thread:
                    self._resize(self.size)
                elif self._pending_canvas is None:
                    self._pending_canvas = self.size
        if self.folder is not None:
            try:
                settings_module.write_quality(self.folder, doc)
            except OSError:
                pass
        self._changed()
        return doc

    def set_frame_rate(self, doc):
        """Set the frame rate, headroom and/or Viewers' fps ({"rate"?, "headroom"?, "viewers"?}; the rest stays) and keep
        them in the settings folder. Returns the setting; raises ValueError for one that won't do."""
        with self.lock:
            doc = settings_module.check_frame_rate({**self.frame_rate, **doc})
            self.frame_rate = doc
        if self.folder is not None:
            try:
                settings_module.write_frame_rate(self.folder, doc)
            except OSError:
                pass
        self._changed()
        return doc

    def _changed(self, params=None):
        """Tell the listeners of a control change; `params`: control_listeners'."""
        self.revision += 1
        if params is None:
            self.structure += 1
        for fn in list(self.listeners):
            fn()
        for fn in list(self.control_listeners):
            fn(params)

    def _keep(self, name, key, build):
        """build()'s result (host locked), kept until `key` differs or the patch changes by more than parameters'
        values: its instances, wires, names, Groups, a Matrix's Salvos. The page asks for these at every poll."""
        of = (weakref.ref(self.graph), self._edits_applied, self.structure)
        if self._kept[0] != of:
            self._kept = (of, {})
        kept = self._kept[1]
        found = kept.get(name)
        if found is None or found[0] != key:
            found = kept[name] = (key, build())
        return found[1]

    def inputs(self, instance_id):
        """An instance's input ports, in order: its module's, with a growing row (a Router's)
        as the instance has it now, up to one spare. Raises KeyError for an unknown instance."""
        with self.lock:
            inst = self._instance(instance_id)
            if inst is None:
                raise KeyError(f"no instance {instance_id!r} in the patch")
            return [p.id for p in inst.manifest.inputs]

    def input_labels(self, instance_id):
        """A Router's inputs' labels, in order (routers.input_labels, #551): what is wired into each
        (a Matrix output's label, a Group's or an instance's name), else its number. Raises
        KeyError for an unknown instance."""
        with self.lock:
            inst = self._instance(instance_id)
            if inst is None:
                raise KeyError(f"no instance {instance_id!r} in the patch")
            return self._keep(("input labels", inst.id), None, lambda: routers.input_labels(
                inst, self.graph.instances, groups_module.of(self.fields)))

    def matrix(self, instance_id):
        """A Matrix router's grid, as the Parameters pane draws it (matrix.grid), with the
        crosspoints waiting for its quantize point and those held for its Take. Raises KeyError
        for an instance that isn't a Matrix."""
        with self.lock:
            inst = self._instance(instance_id)
            if inst is None or not matrix_module.is_matrix(inst):
                raise KeyError(f"no Matrix router {instance_id!r} in the patch")
            pending = {pid: value for _, q, pid, value in self._queued if q is inst}     # the last one wins
            held = self._held.get(id(inst), (inst, {}))[1]
            return self._keep(("matrix", inst.id), (dict(inst.values.targets), pending, dict(held)), lambda: matrix_module.grid(
                inst, self.graph.instances, pending, held, groups_module.of(self.fields)))

    def watch(self, instance_ids):
        """Set the instances the window shows (Viewers; an Output's full preview): from the next frame they
        run, with what feeds them, even where nothing on air reads them (on_air.py)."""
        with self.lock:
            self.watching = set(instance_ids)

    def choose_preview(self, instance_id):
        """An instance clicked in the page: Viewers following the last Preview show it (its main
        output) until a Router's Preview changes or another is clicked; while a shown Viewer
        shows it, it runs (viewers.py). Raises KeyError for an unknown instance."""
        with self.lock:
            if self.graph is None or instance_id not in self.graph.instances:
                raise KeyError(f"no instance {instance_id!r} in the patch")
            self.last_preview.choose(instance_id)
            self.graph.chosen = self.last_preview.source(self.graph)

    def last_preview_instance(self):
        """The id of the instance the last Preview shows now (what a Viewer following it
        shows), or None."""
        with self.lock:
            source = self.last_preview.source(self.graph)
            return source[0] if source else None

    def layout(self):
        """The patch's pane layout (layout.py): as saved in it, fitted to its Viewers, or the
        default one for a patch without one."""
        with self.lock:
            return layout_module.normalize(self.fields.get("layout"), self._panes())

    def edit_layout(self, op):
        """Rearrange the panes (layout.apply: move one, send one to a window, resize a split...);
        the layout is saved in the patch. Returns the new layout; raises LayoutError (a
        ValueError) for a change that can't apply, changing nothing."""
        with self.lock:
            self.fields["layout"] = layout_module.apply(self.fields.get("layout"), op, self._panes())
            out = copy.deepcopy(self.fields["layout"])
        self._changed()
        return out

    def _panes(self):
        instances = list(self.graph.instances.values()) if self.graph else []
        return layout_module.panes_for([i.id for i in instances if is_viewer(i)],
                                       mapping=any(mapping_module.is_mapping(i) for i in instances),
                                       matrix=any(matrix_module.is_matrix(i) for i in instances),
                                       perform=bool(perform_module.of(self.fields)))

    def viewers(self):
        """The patch's Viewers (viewers.py): {viewer id: {"follows", "refresh_cap" (fps), "shows":
        (instance id, output port) or None, "output": {"id", "name"} of the Output it follows or
        None, "lost": the id of an Output it names but can't follow (gone: it shows its wire) or
        None}}, in patch order."""
        with self.lock:
            if self.graph is None:
                return {}
            chosen, everyone = self.last_preview.source(self.graph), self.graph.instances
            out = {}
            for inst in everyone.values():
                if is_viewer(inst):
                    o = followed(inst, everyone)
                    out[inst.id] = {"follows": inst.values.targets["follows"],
                                    "refresh_cap": inst.values.targets["refresh_cap"],
                                    "shows": shows(inst, chosen, everyone),
                                    "output": {"id": o.id, "name": o.name} if o is not None else None,
                                    "lost": lost(inst, everyone)}
            return out

    def refresh(self, instance_ids):
        """Bring idle instances' outputs up to the last frame by running them (and what feeds
        them) once, off air: for a thumbnail of one that was edited. Frame thread only."""
        with self.lock:
            if self.graph is not None:
                self.graph.inspect([i for i in instance_ids if i in self.graph.instances])

    def service(self, instance_id, name):
        """An instance's host service (services.py) by name, e.g. its "light" (for counters)."""
        if self.graph is None or instance_id not in self.graph.instances:
            raise KeyError(f"no instance {instance_id!r} in the patch")
        inst = self.graph.instances[instance_id]
        return inst.services[inst.manifest.services.index(name)]

    def read_output(self, instance_id, port=None):
        """An instance's output from the last frame (its main output unless `port` is given), as
        float32 (height, width, 4), top row first. Pictures are linear and premultiplied. An idle
        instance (status()["ran"]) runs for it, with what feeds it, once (Host.refresh)."""
        if self.graph is None:
            raise RuntimeError("no patch loaded")
        return self.graph.read(instance_id, port)

    def sent_frame(self, instance_id):
        """What an Output sent (or would have, where its system isn't available) on the last
        frame: uint8 (height, width, 4), sRGB with straight alpha, top row first."""
        if self.graph is None:
            raise RuntimeError("no patch loaded")
        inst = self.graph.instances.get(instance_id)
        send = inst.send if inst else None
        if send is None:
            raise KeyError(f"{instance_id!r} isn't an Output in the patch")
        w, h = send.texture.size                # the canvas's, or a Mapping's or Combine's own (#427)
        return np.frombuffer(send.texture.read(), np.uint8).reshape(h, w, 4)[::-1].copy()

    def release(self):
        if self._scan is not None:
            self._scan.cancel()
            self._scan.join(5)
        self.resolume_poll.stop()
        self.pulse_out.close()
        self.link.release()
        self.midi_map.close()
        if self._staged is not None and self._staged[2] is not None:
            self._release_staged(self._staged[2])
        self._staged = None
        if self.graph is not None:
            self.graph.release()
            self.graph = None
        self.programs.release()
        self.pool.release()
        self.sends.release()
        self.receives.release()
        if self._own_ctx and self.ctx is not None:
            self.ctx.release()
            self.ctx = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()
