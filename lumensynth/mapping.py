"""The Mapping output's data (#64, #65): its surfaces, the edits that change them, and mapping
files. Pure data: the Host keeps a Mapping instance's `mapping` field (an instance field, like
the node graph's `position`) and its service (services.MappingService) draws it.

    "mapping": {
      "surfaces": [
        {"id": "surface1", "name": "Left wall", "input": 1,
         "from": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]],
         "to":   [[0.02, 0.05], [0.97, 0.0], [1.0, 0.96], [0.0, 1.0]],
         "flip": [false, false], "turn": 0, "soft": [0, 0.15, 0, 0]}],
      "masks": [], "screen": {...}, "fit": true}

Every point is frame-relative 0..1, origin top-left, +y down (regions.py); corners run top-left,
top-right, bottom-right, bottom-left. `from` is the surface's input region in its input picture
(`input`: the Mapping's input picture<n>), `to` its corner pin on the output. `flip` mirrors
the picture [horizontally, vertically] inside the pin, and `turn` turns it 0-3 quarter turns
clockwise (the corner cycle), so `from` and `to` stay in screen order whichever way it is
pinned. `soft` is the surface's soft edges (#70): left, right, top and bottom, each a share of
its input region (0-0.5) across which the picture fades out through the Mapping's blend curve
(services.MappingService), measured in the input region's own space so the blend follows the
content through the pin. Surfaces draw in order, later ones over
earlier ones. Absent `mapping`: one surface showing all of picture1 over all of the output
(default()). `screen` is the projector window's
(map_screen, projectors.py). A surface may have a `mesh` (#69): a grid of points inside its
corner pin, kept in the pin's own unit square (mesh.py says how it is kept and drawn). `welds`
lists groups of welded corners, [[surface id, n], ...]: corners of different surfaces that move
together (map_weld). `keystone` is the Mapping's keystone frame (#305, #314): four corners on the
output, as a pin's, that the last map_keystone left; absent, the output's corners (frame()).
Fields this build doesn't read are kept as they are. Two of those names are reserved for 3D
mapping (#290, "Ready for 3D"; docs/adr/0011), kept as they are and not read yet: a mapping's
`projector`, its projector pose (position, orientation and lens), which mapping files carry, as it
is calibration; and a surface's `model`, {"model", "part"}, the part of a venue model it is cut
from, with which `from` will be that part's UV outline and `to` a correction on top of the
projection. tests/test_lumensynth_reserved_3d.py proves every path keeps them.

Beside `mapping`, a Mapping instance has its **Mapping colour** (#461, docs/adr/0011): `colour`,
"#rrggbb", the colour All outputs and the scan coverage view draw it in. It is the patch's,
not the calibration's, so mapping files don't carry it. Every Mapping has one: a patch's Mappings
without one get the first PALETTE colour no other Mapping has (with_colours(), on load and after
every edit batch), and `{"op": "color", "id", "color": "#rrggbb"}` (edits.py) changes it.

`masks` (#71) are shapes in the output, after the warp (_mask() has their form): each blacks out
its inside, or with `invert` keeps only its inside, ramping over its `feather`; enabled masks
multiply the whole output after the surfaces, so moving a surface never moves a mask. Surface
and mask ids are one namespace (surface<n>, mask<n>), since both are OSC address parts.

A surface may be `locked` (its padlock in the pane, #957), kept as true and left out where it
isn't. An edit with `"hand": true` (the Outputs window's, and only the pane's) leaves a locked
surface exactly as it is, removing it included, whether it moves it itself or through a weld, and
the pane's eye is refused for it (Host.apply_control_message). With the Mapping's own lock (#465)
a hand edit changes no surface, mask or weld at all, adding, removing and reordering included.
Neither lock stops anything else: OSC, MIDI, the
keystone, camera mapping, the blend helper, mapping files (which has its own
rule for the Mapping's lock) change locked surfaces as ever, as undo does a padlocked one.

The keystone has a lock of its own (KEYSTONE_LOCKED), since a knocked projector is what a locked
Mapping still needs it for: with it a hand edit can't move or reset the keystone frame. It stops
nothing else either.

Turning a lock on or off is a step of the Mapping's Undo (History), so Undo needs no refusing
while something is locked: the history is one line, and what was done before a lock is only
reached by taking the lock off first.

A surface may be 1:1 (#972, the Mapping as a **Viewport**): `pixels` [x, y], the top-left of its
input region in whole px of its input picture (the canvas's size). Its region is then the output's
size from there, worked out in one place (placed()) whenever the output's size, the picture's or
`pixels` changes, and the service copies those pixels in place of sampling them. Only a surface
that is drawn straight can be (unstraight()): one that stops being loses `pixels`, and keeps the
region it had. A move of its region keeps it, on whole px; any other change of the region drops
it, as the blend helper does.

**Fit to a surface** (#973) is `fit`. On, everything here is drawn. Off, the first surface alone is
drawn, straight over the whole output, with none of what fits a picture to a surface (drawn(): the
one place that says so), and black past the picture's edge. Nothing is taken out of the patch, so
on again gives back the same picture. A new Mapping starts with it off. A mapping from before the
switch has none: it opens with it off only where that draws the same (plain(), and of() for what
the instance's parameters hold), so every old patch sends what it did. An edit that fits the
picture while it is off (a corner from OSC, a surface added, camera mapping, the blend helper)
turns it on, so that nothing set goes unseen.

Each surface also has two parameters, `<surface id>_opacity` and `<surface id>_visible` (#72):
the Mapping manifest declares them "per_item" on its surfaces (manifest.py, items()), so they
come and go with the surfaces and are ordinary parameters (OSC, MIDI learn, modulators, Presets,
patches). The service multiplies each surface by its opacity and skips hidden ones.

Edits (edits.py's form; the Host applies them in place: nothing compiles):
    {"op": "map", "id": "mapping1", "mapping": {...}}     replace the whole mapping
    {"op": "map_points", "id", "surface", "which": "to" | "from", "points": [[n, x, y], ...],
     "snap"?: [rx, ry], "snap_axis"?: "x" | "y", "snap_skip"?: [surface ids]}
        set corners n (1-4) of one surface's corner pin or input region. A corner of the pin
        carries the corners welded to it. With "snap" (radii, frame-relative: the editor's snap
        distance in screen px over the frame's size there), the corners snap (snap()): on the
        output to another surface's corner nearby, else across and down apart to the frame's
        edges and centre (#960); in the input region to the edges and centre alone. The edit's
        other corners move as far with the one that snapped. "snap_axis": the drag is held to
        that axis (Shift), so only that one moves.
        "snap_skip": surfaces whose corners it doesn't snap to (the ones the pane hides)
    {"op": "map_points", "id", "surface", "which": "mesh", "points": [[row, col, x, y], ...]}
        move points of its mesh to (x, y) on the output (a corner of the mesh is the pin's own)
    {"op": "map_mesh", "id", "surface", "rows"?, "cols"?, "smooth"?, "reset"?, "remove"?, "bend"?}
        give it a mesh (rows x cols, the regular grid: 2 x 2 unless given), or resize its mesh
        keeping its shape, set smooth, flatten it (reset: every point where the picture is flat),
        or remove it. A new count of rows, or columns, spaces those evenly (mesh.py); all else
        leaves them where they stand in the picture.
        "bend": [left, right, top, bottom] sets its points for a curved screen (mesh.bent(), #307):
        a surface without a mesh gets a BEND_GRID x BEND_GRID one; a bend makes the mesh smooth
        unless the edit says otherwise
    {"op": "map_mesh", "id", "surface", "add_row" | "add_col": [x, y]}
        add one row, or column, to its mesh, through the point (x, y) on the output, moving nothing
        (#961): where that is in the picture is kept in the mesh's `rows_at` or `cols_at` (mesh.py)
    {"op": "map_mesh", "id", "surface", "remove_row" | "remove_col": n}
        take row, or column, n away (one between the outer ones); the others stay where they are
    {"op": "map_weld", "id", "points": [[surface id, n], ...]}
        weld corners of different surfaces (one each): they move onto the first named, and from
        then on together; welding a corner already welded joins the two welds
    {"op": "map_unweld", "id", "points": [[surface id, n], ...]}    those corners move alone
    {"op": "map_add", "id", "surface": {fields}?, "copy": "<surface id>"?}
        a new surface at the end (a copy of another, with "copy"); it gets the next free id
        (surface<n>) and a name ("Surface <n>", or "<name> copy")
    {"op": "map_remove", "id", "surface"}
    {"op": "map_order", "id", "order": [surface ids]}     every surface, in its new order
    {"op": "map_surface", "id", "surface", "name"?, "input"?, "flip"?, "turn"?, "soft"?, "pixels"?,
     "locked"?}
        its other fields. "pixels": [x, y] turns 1:1 on (refused where it can't be: not_straight()),
        null off, leaving the region where it is. "locked" is its padlock, an undo step as any of these; a hand edit may
        set it on a locked surface, and on a locked Mapping
    {"op": "map_fit", "id", "fit": true | false}     Fit to a surface, on or off (an undo step)
    {"op": "map_cycle", "id", "surface"}
        cycle which corner is which: the picture turns a quarter turn clockwise inside the pin
        (its top-left goes where the top-right corner is), for a surface pinned rotated; its
        corners keep their places
    {"op": "map_points", "id", "mask", "which": "points" | "in" | "out", "points": [[n, x, y], ...]}
        move mask points n (1-based; a point's handles go with it), or set their bezier handles
    {"op": "map_add", "id", "mask": {fields}?, "copy": "<mask id>"?}, {"op": "map_remove", "id", "mask"},
    {"op": "map_order", "id", "masks": [mask ids]}: a mask's, as for surfaces
    {"op": "map_mask", "id", "mask", "name"?, "points"?, "handles"?, "feather"?, "invert"?, "enabled"?}
    {"op": "map_frame", "id", "keystone": [4 corners] | null}
        set the keystone frame alone, moving nothing (null: back on the output's corners). The
        Host's map_keystone ends with one, and the pane's Reset frame is one
    {"op": "map_screen", "id", "screen": {"name"?, "x"?, "y"?, "width"?, "height"?} | null}
        open the projector window (projectors.py) on that screen (no fields: an ordinary
        window), kept as `screen` with "window": true; null closes it ("window": false), keeping
        the screen for next time. The screen is the machine's, not the calibration's: only this
        edit and map_on change it (a `map`, an undo or a mapping file keeps it), and it is outside
        the undo
    {"op": "map_on", "id", "on": true | false}
        the Viewport Out on or off: its projector window (the screen kept) and its feed, kept as
        "feed": false while off. As the screen, it is kept by a `map`, an undo and a mapping file,
        and is outside the undo
The Host also takes, for its undo (Host.apply_edits, History):
    {"op": "map_gesture", "id", "gesture": "start" | "end"}   a drag: the map_points edits
                                                              between are one undo step
    {"op": "map_undo", "id"}, {"op": "map_redo", "id"}        that Viewport Out's own last step: the
                                                              Outputs window's Undo picks which
                                                              one's (outputs_undo.py)
    {"op": "map_transform", "id", "which", "points": [[surface id, n], ...], "move"?, "rotate"?,
     "scale"?, "about"?} or {..., "keystone": [from quad, to quad]}
        move, turn (clockwise) and scale a selection of points, in px of the output ("to") or of
        the input picture ("from"): transform() makes it map_points edits (the editor pane's
        nudge, rotate and scale, and OSC's nudge). On the output, a point may also be a mesh
        point, [surface id, row, col]
    {"op": "map_size", "id", "size": [w, h]}
        the output takes this size, px (its screen's): its width and height, and, with Fit to a
        surface off, its viewport the shape that fills it (reshaped()); one undo step for both
    {"op": "map_select", "id", "surface": "<surface id>" | null, "points"?: [point, ...], "keystone"?: n | null}
        the surface the editor pane has selected, which edit mode highlights on the output (#68),
        and the points it has selected on the output (as map_transform names them; a mask point
        is [mask id, n]) or the keystone corner it has picked, which edit mode marks with a
        crosshair (marked()): the Host's, for the running patch only (not in the patch, not an
        undo step). Without "points" the marked points stay as they were
    {"op": "map_keystone", "id", "points": [[n 1-4, x, y], ...]} | {"op": "map_keystone", "id", "reset": true}
        the keystone (#305): move corners of the Mapping's keystone frame (its `keystone`: at
        first the output's corners) and every surface's corner pin and every mask point moves with
        it, by the homography from the frame as it was to the frame as it is (keystone(): its
        map_points edits, then a map_frame). Reset puts the frame back on the output's corners,
        moving nothing (a map_frame). The frame is part of the mapping (#314), so an undo puts it
        back with the pins, and patches, Swap and mapping files keep it
    {"op": "map_blend", "ids": [Mapping ids], "columns", "rows", "overlap"? | "overlap_px"?}
        the blend helper (#70): Mappings side by side, or in a grid, in reading order, each
        showing its part of the input with `overlap` (a share of each part, or [across, down];
        default OVERLAP) or `overlap_px` ([across, down] in the Mappings' output px, #303) shared
        with its neighbours, soft across it: blend() makes it one `map` edit per Mapping.
        blend_plan() says beforehand what it would do, for the pane's preview. A row or column of
        unmatched projectors (Mappings of different sizes), or one given "footprints" (each
        one's picture on the wall, [width, height] in one unit), and "align" ("start", "centre",
        "end"), is laid out by layout_unmatched() instead (#352): each part sized by its own
        Mapping or footprint, the overlap_px then in those units

Mapping files (Mappings): a calibration kept on its own, `<name>.lsmap` in the settings
folder's `mappings` folder: {"format": 1, "mapping": {...}, "width", "height"}.
"""
import base64
import binascii
import copy
import io
import math
import os
import re
import time
from dataclasses import dataclass
from dataclasses import replace

import numpy as np
from PIL import Image

from . import mesh as meshes
from . import regions
from .store import Library

MODULE = "mapping"              # the Mapping module's id
FIELD = "mapping"               # the instance field the Host keeps it in
SURFACES = "surfaces"           # its list of surfaces, which per-surface parameters repeat over
MAP, MAP_POINTS, MAP_ADD, MAP_REMOVE, MAP_ORDER, MAP_SURFACE, MAP_CYCLE, MAP_SCREEN = (
    "map", "map_points", "map_add", "map_remove", "map_order", "map_surface", "map_cycle", "map_screen")
MAP_MASK = "map_mask"           # a mask's other fields (#71)
MAP_GESTURE, MAP_UNDO, MAP_REDO, MAP_TRANSFORM = "map_gesture", "map_undo", "map_redo", "map_transform"
MAP_MESH, MAP_WELD, MAP_UNWELD = "map_mesh", "map_weld", "map_unweld"
MAP_SELECT = "map_select"
MAP_SIZE = "map_size"           # an output takes a size, its screen's, and its viewport the shape
MAP_BLEND = "map_blend"
MAP_KEYSTONE = "map_keystone"
MAP_FRAME = "map_frame"         # the keystone frame alone (#314)
MAP_FIT = "map_fit"             # Fit to a surface, on or off (#973)
MAP_ON = "map_on"               # the output, its projector window and its feed, on or off (#976)
FEED = "feed"                   # the mapping's field: false while the feed is switched off (map_on)
FIT = "fit"                     # the mapping's field for it
KEYSTONE = "keystone"           # the mapping's field for its keystone frame
OPS = (MAP, MAP_POINTS, MAP_ADD, MAP_REMOVE, MAP_ORDER, MAP_SURFACE, MAP_CYCLE, MAP_SCREEN,
       MAP_MASK, MAP_MESH, MAP_WELD, MAP_UNWELD, MAP_FRAME, MAP_FIT, MAP_ON)      # edits.py applies
HOST_OPS = (MAP_GESTURE, MAP_UNDO, MAP_REDO, MAP_TRANSFORM, MAP_SELECT, MAP_BLEND,
            MAP_KEYSTONE, MAP_SIZE)                                                       # the Host's own
NUDGE = {"step": 1, "shift": 10, "alt": 0.1}    # the editor's arrow-key nudge, output px (with Shift, Alt)
WHICH = ("to", "from")          # a surface's corner pin, its input region
MESH = "mesh"                   # map_points' third kind of point: its mesh's, on the output
# the edits that can fit a picture to a surface: one that changes what is only drawn with Fit to a
# surface on turns it on (apply())
FITS = (MAP_POINTS, MAP_MESH, MAP_WELD, MAP_CYCLE, MAP_SURFACE, MAP_ADD, MAP_MASK)
SNAP_LINES = (0.0, 0.5, 1.0)    # the frame's edges and centre, across and down, that corners snap to (#960)
PIXELS = "pixels"               # a 1:1 surface's top-left in whole px of its input picture (#972)
PIXELS_MOST = 1 << 20           # how far from the picture's top-left that may be, px
SAME = 1e-9                     # frame-relative: no further apart than rounding makes two places
BEND_GRID = 8                   # rows and columns a bend gives a surface without a mesh (#307)
MARK_MOST = 64                  # selected points edit mode marks on the output (more: none)
POINTER_HOLD = 2.0              # s the pane's mouse stays on the wall after the page last said where (#962)
MESH_FEEDBACK_MOST = 17 * 17    # OSC feedback reports the points of meshes up to this many
UNDO_DEPTH = 200                # undo steps kept per Mapping
GESTURE_IDLE = 5.0              # s: a gesture with no edit for this long has ended (its end was lost)
MAPPINGS = "mappings"           # the settings folder's folder of mapping files
EXT = ".lsmap"
FILE_FORMAT = 1
NO_SOFT = [0, 0, 0, 0]          # a surface's soft edges, left, right, top, bottom: none
SOFT_MOST = 0.5                 # a soft edge's widest, as a share of its viewport
BLEND_MAP = "blend_map"         # a Mapping's blend map (#365): {"size": [w, h], "png": base64 16-bit grey PNG}
BLEND_MAP_MOST = 1024           # ... its widest side, px: it spans the whole output, sampled smoothly
OVERLAP = 0.15                  # the blend helper's overlap, as a share of each Mapping's part
# The Mapping's blend parameters, which a mapping file keeps with the calibration (#70)
BLEND_PARAMETERS = ("blend_power", "blend_luminance", "blend_gamma", "blend_gamma_r", "blend_gamma_g",
                    "blend_gamma_b", "black_level")
_SURFACE_ID = re.compile(r"^[a-z][a-z0-9_]*$")
COLOUR = "colour"               # a Mapping instance's field: its Mapping colour, "#rrggbb" (#461)
COLOUR_OP = "color"             # the edit that sets it: {"op": "color", "id", "color"}
COLOUR_OPS = (COLOUR_OP, "colour")  # and as 0.3 spelled it, still taken ("colour" the field too)
LOCKED = "locked"               # a Mapping instance's field: true where it is locked (#465; the
                                # Outputs window respects it), left out where it isn't; also a surface's field, its padlock (#957)
KEYSTONE_LOCKED = "keystone_locked"  # a Mapping instance's field: true where the pane's hands leave its
                                     # keystone be; a lock of its own, which LOCKED doesn't set
LOCKS = (LOCKED, KEYSTONE_LOCKED)    # a Mapping instance's locks: each turn of one is an Undo step
HAND = "hand"                   # an edit's field: true on the Outputs window's, which respects locks
OSC = "osc"                     # an edit's field: true on one an OSC message sent, which is no step of Undo (#977)
LOCK_OP = "lock"                # the edit that sets it: {"op": "lock", "id", "locked": true | false}
PALETTE = ("#ff785a", "#5aaaff", "#82dc6e", "#f0c846", "#c878f0", "#50dcd2", "#ff96c8", "#b4b4b4")
                                # the colours a new Mapping takes, in order (the scan coverage
                                # view's, #363): clear of each other and of the page's greys
_COLOUR = re.compile(r"^#[0-9a-f]{6}$")


class MappingError(ValueError):
    """A mapping or an edit that isn't one."""


def is_mapping(inst):
    """Whether a graph Instance is a Mapping."""
    return MODULE in inst.manifest.services


def colour(value):
    """A Mapping colour, checked: "#rrggbb", lowercase. Raises MappingError."""
    if not isinstance(value, str) or not _COLOUR.match(value.strip().lower()):
        raise MappingError(f"a Viewport Out's color is #rrggbb, not {value!r}")
    return value.strip().lower()


def colour_or_none(value):
    """A Mapping colour as colour() reads it, or None where it isn't one."""
    try:
        return colour(value)
    except MappingError:
        return None


def rgb(value):
    """A Mapping colour as (r, g, b), 0-255."""
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def with_colours(instances):
    """Give each Mapping among `instances` (a patch's instance dicts, in order) that has no
    colour, or one that isn't #rrggbb, the first PALETTE colour no other Mapping has; once all are
    taken, the palette again from its start: a new dict in the list's place for each it changes.
    Returns whether any changed."""
    mappings = [n for n, i in enumerate(instances) if isinstance(i, dict) and i.get("module") == MODULE]
    given = {}                          # {place in the list: its colour now}
    for n in mappings:                  # "#FF785A " reads as "#ff785a"
        try:
            given[n] = colour(instances[n].get(COLOUR))
        except MappingError:
            continue
    taken = list(given.values())
    for n in mappings:
        if n not in given:
            free = [c for c in PALETTE if c not in taken]
            given[n] = free[0] if free else PALETTE[len(taken) % len(PALETTE)]
            taken.append(given[n])
    changed = [n for n, c in given.items() if instances[n].get(COLOUR) != c]
    for n in changed:
        instances[n] = {**instances[n], COLOUR: given[n]}
    return bool(changed)


def surface(sid, name=None, **fields):
    """A surface with its defaults: all of picture1 over the whole output."""
    return {"id": sid, "name": name or _readable(sid), "input": 1, "from": regions.as_list(regions.FULL),
            "to": regions.as_list(regions.FULL), "flip": [False, False], "turn": 0, "soft": list(NO_SOFT),
            **fields}


def default():
    """The mapping of a Mapping that has none: it passes picture1 through."""
    return {"surfaces": [surface("surface1")], "masks": [], FIT: False}


def _readable(sid):
    m = re.match(r"^(.*?)(\d*)$", sid)
    words = " ".join(w.capitalize() for w in m.group(1).split("_") if w)
    return f"{words} {m.group(2)}".strip() or sid


def _surface(raw):
    if not isinstance(raw, dict):
        raise MappingError(f"a surface is an object, not {raw!r}")
    sid = raw.get("id")
    if not isinstance(sid, str) or not _SURFACE_ID.match(sid):
        raise MappingError(f"a surface's id is lowercase letters, digits and _, not {sid!r}")
    out = copy.deepcopy({k: v for k, v in raw.items() if k != "mesh"})     # a mesh's points: _mesh copies
    name = raw.get("name", _readable(sid))
    if not isinstance(name, str):
        raise MappingError(f"surface {sid}'s name is text, not {name!r}")
    out["name"] = name.strip() or _readable(sid)
    n = raw.get("input", 1)
    if isinstance(n, bool) or not isinstance(n, (int, float)) or n != int(n) or not 1 <= n <= 64:
        raise MappingError(f"surface {sid}'s input is a whole number 1-64, not {n!r}")
    out["input"] = int(n)
    for which in WHICH:
        try:
            out[which] = regions.as_list(regions.quad(raw.get(which, regions.FULL), f"surface {sid}'s {which!r}"))
        except regions.RegionError as e:
            raise MappingError(str(e)) from None
    flip = raw.get("flip", [False, False])
    if not (isinstance(flip, (list, tuple)) and len(flip) == 2 and all(isinstance(f, bool) for f in flip)):
        raise MappingError(f"surface {sid}'s flip is [horizontal, vertical] true/false, not {flip!r}")
    out["flip"] = list(flip)
    turn = raw.get("turn", 0)
    if isinstance(turn, bool) or not isinstance(turn, int) or not 0 <= turn <= 3:
        raise MappingError(f"surface {sid}'s turn is 0-3 quarter turns, not {turn!r}")
    out["turn"] = turn
    soft = raw.get("soft", NO_SOFT)
    if not (isinstance(soft, (list, tuple)) and len(soft) == 4 and all(
            not isinstance(v, bool) and isinstance(v, (int, float)) and 0 <= v <= SOFT_MOST for v in soft)):
        raise MappingError(f"surface {sid}'s soft edges are [left, right, top, bottom], each 0-{SOFT_MOST} "
                           f"of its viewport, not {soft!r}")
    out["soft"] = list(soft)
    locked = raw.get(LOCKED, False)
    if not isinstance(locked, bool):
        raise MappingError(f"surface {sid}'s locked is true or false, not {locked!r}")
    if not locked:
        out.pop(LOCKED, None)
    if "mesh" in raw:
        out["mesh"] = _mesh(raw["mesh"], f"surface {sid}'s mesh")
    if raw.get(PIXELS) is not None:
        out[PIXELS] = _pixels(raw[PIXELS], f"surface {sid}'s pixels")
    else:
        out.pop(PIXELS, None)       # whether it may keep it is the whole mapping's (unstraight())
    return out


def _pixels(raw, what):
    if not (isinstance(raw, (list, tuple)) and len(raw) == 2) or not all(
            not isinstance(v, bool) and isinstance(v, (int, float)) and -PIXELS_MOST <= v <= PIXELS_MOST
            and v == int(v) for v in raw):
        raise MappingError(f"{what} are [x, y], whole px of its input picture, not {raw!r}")
    return [int(raw[0]), int(raw[1])]


def not_straight(s):
    """Why the surface `s` (normalized) can't be 1:1, or None: 1:1 copies the picture's pixels to
    the output's, so the surface must fill its output straight (#972)."""
    moved = any(abs(a - b) > SAME for p, q in zip(s["to"], regions.FULL) for a, b in zip(p, q))
    why = ("it has a mesh" if "mesh" in s else "it is turned" if s["turn"] else
           "it is flipped" if any(s["flip"]) else "its corners on the output are moved" if moved else None)
    return f"1:1 is for a surface that fills its output straight: {why}" if why else None


def holds(mapping):
    """Whether a normalized mapping stores something that fits a picture to a surface, which
    drawn() leaves out with Fit to a surface off (#973): another surface, a surface not filling the
    output straight or with a soft edge, a mask, a keystone frame or a blend map."""
    if len(mapping["surfaces"]) > 1 or mapping["masks"] or KEYSTONE in mapping or BLEND_MAP in mapping:
        return True
    return any(not_straight(s) is not None or any(s["soft"]) for s in mapping["surfaces"])


def plain(mapping):
    """Whether a normalized mapping draws the same with Fit to a surface on or off (#973): one
    surface, nothing it holds() left out, and its viewport inside the picture."""
    if len(mapping["surfaces"]) != 1 or holds(mapping):
        return False
    return all(-SAME <= v <= 1.0 + SAME for p in mapping["surfaces"][0]["from"] for v in p)


def drawn(mapping):
    """What a Viewport Out draws of a normalized mapping, itself one: the mapping with Fit to a
    surface on; off, its first surface straight over the whole output, without flips, turn, mesh or
    soft edges, and no mask, keystone frame or blend map. The one place that says so (#973): the
    service, the canvas's readers, the panes and 1:1 ask it. The mapping is left as it is."""
    if mapping[FIT]:
        return mapping
    straight = {"to": regions.as_list(regions.FULL), "flip": [False, False], "turn": 0, "soft": list(NO_SOFT)}
    surfaces = [{**{k: v for k, v in s.items() if k != "mesh"}, **straight} for s in mapping["surfaces"][:1]]
    kept = {k: v for k, v in mapping.items() if k not in (KEYSTONE, BLEND_MAP, "welds")}
    return {**kept, "surfaces": surfaces, "masks": []}


def unstraight(mapping, s):
    """Why the surface `s` of a normalized mapping can't be 1:1, or None: with Fit to a surface off
    it is drawn straight whatever is stored (drawn()), else not_straight()."""
    return not_straight(s) if mapping[FIT] else None


def fitted_by_params(raw_instance):
    """Whether a patch instance's parameters hold something that only a Viewport Out with Fit to a
    surface on draws: a black level (set, or driven), a blend check, or edit mode's outlines. For a
    patch from before the switch."""
    params, mods = raw_instance.get("params") or {}, raw_instance.get("mods") or {}
    level = params.get("black_level", 0)
    return (isinstance(level, (int, float)) and level > 0 or "black_level" in mods
            or params.get("blend_check", "off") not in ("off", None) or bool(params.get("edit")))


def placed(mapping, output, picture):
    """`mapping` (normalized) with each 1:1 surface's input region worked out from its `pixels`,
    its output's size and its input picture's, (width, height) px: the one place that is done
    (#972). The same object where that changes nothing, so a caller can tell. A region reaches no
    further than regions.REACH allows, which only an output many times the canvas would pass: the
    service copies from `pixels`, not from the region."""
    surfaces, changed = [], False
    for s in mapping["surfaces"]:
        if PIXELS in s:
            (x0, x1), (y0, y1) = [[min(max(v / size, -regions.REACH), 1.0 + regions.REACH) for v in (at, at + over)]
                                  for at, over, size in zip(s[PIXELS], output, picture)]
            region = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
            if region != s["from"]:
                s, changed = {**s, "from": region}, True
        surfaces.append(s)
    return {**mapping, "surfaces": surfaces} if changed else mapping


def part_of(size, shape):
    """The [width, height] of the largest part of `size` in the shape of `shape` (both [w, h] px), whole px."""
    k = min(over / px for over, px in zip(size, shape))
    return [min(over, max(1, int(px * k + 0.5))) for over, px in zip(size, shape)]


def reshaped(mapping, canvas, was, size):
    """The viewport, frame-relative corners, that fills an output of `mapping` (normalized) going from
    the size `was` to `size` (px), or None where it stays: with Fit to a surface on it is part of a
    calibration, and one still 1:1 follows by itself while the canvas (px) is large enough. One that filled the
    canvas in the old shape fills it in the new one; any other keeps the largest part of what it showed."""
    if mapping[FIT] or not mapping["surfaces"]:
        return None
    s = mapping["surfaces"][0]
    if PIXELS in s and all(px <= over for px, over in zip(size, canvas)):
        return None
    if PIXELS in s:
        at, box = [0, 0], list(canvas)
    else:
        at = [min(p[a] for p in s["from"]) * canvas[a] for a in (0, 1)]
        box = [max(p[a] for p in s["from"]) * canvas[a] - at[a] for a in (0, 1)]
        if min(box) <= 0:
            at, box = [0, 0], list(canvas)
    if all(abs(px - full) <= 1 for px, full in zip(box, part_of(canvas, was))):
        new = part_of(canvas, size)             # in the canvas, its middle where it was
        at = [int(min(max(x + (old - px) / 2, 0), over - px) + 0.5) for x, old, px, over in zip(at, box, new, canvas)]
    else:
        new = part_of(box, size)
        at = [x + int((old - px) / 2) for x, old, px in zip(at, box, new)]
    (x, y), (w, h) = at, new
    return [[px / canvas[0], py / canvas[1]] for px, py in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))]


def _whole(v, what, low, high):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or not low <= v <= high:
        raise MappingError(f"{what} is a whole number {low}-{high}, not {v!r}")
    return int(v)


def _place(p, what):
    """A point [x, y], checked: finite numbers within regions.REACH frames of the frame."""
    if not (isinstance(p, (list, tuple)) and len(p) == 2) or not all(
            not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)
            and -regions.REACH <= v <= 1.0 + regions.REACH for v in p):
        raise MappingError(f"{what} is [x, y], within {regions.REACH} frames of the frame, not {p!r}")
    return [float(p[0]), float(p[1])]


def _corner(mesh, r, c):
    """The pin corner (1-4) that mesh point (r, c) is, or None."""
    return {(0, 0): 1, (0, mesh["cols"]): 2, (mesh["rows"], mesh["cols"]): 3, (mesh["rows"], 0): 4}.get((r, c))


def _mesh(raw, what):
    """A surface's mesh, checked (mesh.py): rows, cols, smooth, and its points (absent: the
    regular grid), with its corners the pin's. Fields it doesn't know are kept."""
    if not isinstance(raw, dict):
        raise MappingError(f"{what} is an object (rows, cols, smooth, points), not {raw!r}")
    out = copy.deepcopy({k: v for k, v in raw.items() if k != "points"})
    rows = _whole(raw.get("rows"), f"{what}'s rows", 1, meshes.MOST)
    cols = _whole(raw.get("cols"), f"{what}'s columns", 1, meshes.MOST)
    smooth = raw.get("smooth", False)
    if not isinstance(smooth, bool):
        raise MappingError(f"{what}'s smooth is true or false, not {smooth!r}")
    points = raw.get("points")
    out.update(rows=rows, cols=cols, smooth=smooth)
    for line in meshes.LINES:
        for field in (f"{line}_at", f"{line}_added"):
            out.pop(field, None)
        out.update(_spacing(raw, line, out[line], what))
    if points is None:
        points = meshes.regular_list(out)
    elif not isinstance(points, list) or len(points) != (rows + 1) * (cols + 1):
        raise MappingError(f"{what} has (rows + 1) x (cols + 1) = {(rows + 1) * (cols + 1)} points")
    else:
        points = [_place(p, f"{what}'s point") for p in points]     # new lists: a copy
    for r, c in ((0, 0), (0, cols), (rows, cols), (rows, 0)):
        points[r * (cols + 1) + c] = [float(c != 0), float(r != 0)]
    out["points"] = points
    return out


def _spacing(raw, line, count, what):
    """The fields that say where a mesh's rows (`line` "rows"; or "cols"), `count` cells of them,
    stand in the picture (mesh.py), checked: {} where they are evenly spaced, and where there is
    another number of places: a version from before these fields has resized the mesh."""
    at, added = raw.get(f"{line}_at"), raw.get(f"{line}_added", [])
    if at is None:
        return {}
    if not isinstance(at, list) or not all(
            not isinstance(t, bool) and isinstance(t, (int, float)) and math.isfinite(t) for t in at):
        raise MappingError(f"{what}'s {line}_at are places in the picture, 0 to 1, not {at!r}")
    if len(at) != count + 1:
        return {}
    if at[0] != 0 or at[-1] != 1 or min(b - a for a, b in zip(at, at[1:])) < meshes.NEAREST:
        raise MappingError(f"{what}'s {line}_at go from 0 to 1, each at least {meshes.NEAREST} past the last, not {at!r}")
    if not isinstance(added, list) or len({n for n in added if not isinstance(n, bool) and isinstance(n, int)
                                           and 0 < n < count}) != len(added):
        raise MappingError(f"{what}'s {line}_added are different whole numbers 1-{count - 1}, not {added!r}")
    if meshes.even(at):
        return {}
    return {f"{line}_at": [float(t) for t in at], **({f"{line}_added": list(added)} if added else {})}


def mesh_output(surface):
    """Where a surface's mesh points are on the output: rows of [x, y] (frame-relative), or None
    with no mesh (or a pin too degenerate to place one)."""
    mesh, pin = surface.get("mesh"), regions.homography(regions.UNIT, surface["to"])
    if not mesh or pin is None:
        return None
    return [[[float(x), float(y)] for x, y in row] for row in meshes.through(pin, meshes.grid(mesh))]


def _welds(raw, ids):
    """`welds`, checked: groups of [surface id, n], each of two or more corners of different
    surfaces. Corners of surfaces that aren't there are dropped (a removed surface's), and so is
    a group that joins two corners of one surface (a hand-edited patch still opens)."""
    if not isinstance(raw, list):
        raise MappingError(f"welds are a list of groups of [surface id, n], not {raw!r}")
    out = []
    for group in raw:
        if not isinstance(group, list):
            raise MappingError(f"a weld is a list of [surface id, n], not {group!r}")
        kept = []
        for ref in group:
            if not (isinstance(ref, (list, tuple)) and len(ref) == 2 and isinstance(ref[0], str)):
                raise MappingError(f"a welded corner is [surface id, n], not {ref!r}")
            n = _point([ref[1], 0, 0])[0]
            if ref[0] in ids and [ref[0], n] not in kept:
                kept.append([ref[0], n])
        if len(kept) >= 2 and len({sid for sid, _ in kept}) == len(kept):     # else not a weld: dropped
            out.append(kept)
    return out


MASK_DEFAULT = [[0.375, 0.375], [0.625, 0.375], [0.625, 0.625], [0.375, 0.625]]   # a new mask: a square in the middle
MASK_POINTS = 256               # the most points a mask has
MASK_WHICH = ("points", "in", "out")    # a mask's map_points: its points, or their bezier handles


def mask(mid, name=None, **fields):
    """A mask with its defaults: a small square in the middle of the output, blacked out."""
    return {"id": mid, "name": name or _readable(mid), "points": copy.deepcopy(MASK_DEFAULT), "handles": None,
            "feather": 0.0, "invert": False, "enabled": True, **fields}


def _xy(raw, what):
    if not (isinstance(raw, (list, tuple)) and len(raw) == 2 and all(
            not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) for v in raw)):
        raise MappingError(f"{what} is [x, y], not {raw!r}")
    return [raw[0], raw[1]]


def marks(raw):
    """A map_select edit's "points", checked (the shapes only: a point no longer in the mapping
    just isn't drawn): [[id, n] | [surface id, row, col], ...]. Raises MappingError."""
    if not isinstance(raw, list):
        raise MappingError(f"a selection's points are a list, not {raw!r}")
    out = []
    for p in raw:
        ok = isinstance(p, (list, tuple)) and len(p) in (2, 3) and isinstance(p[0], str) and all(
            not isinstance(v, bool) and isinstance(v, int) and v >= 0 for v in p[1:])
        if not ok:
            raise MappingError(f"a selected point is [id, n] or [surface id, row, col], not {p!r}")
        out.append([p[0], *p[1:]])
    return out


def marked(mapping, points, keystone_corner=None, frame=None):
    """Where edit mode's crosshairs go (#317): the output places, frame-relative, of
    `points` (marks()) in a normalized mapping, skipping any it no longer has; or, with
    `keystone_corner` (1-4), that corner of `frame` (the keystone frame) alone. None of them past
    MARK_MOST points."""
    if keystone_corner:
        return [list((frame or regions.as_list(regions.FULL))[keystone_corner - 1])]
    if len(points) > MARK_MOST:
        return []
    surfaces = {s["id"]: s for s in mapping["surfaces"]}
    masks = {m["id"]: m for m in mapping["masks"]}
    out = []
    for p in points:
        if len(p) == 3:
            grid = mesh_output(surfaces[p[0]]) if p[0] in surfaces else None
            if grid and p[1] < len(grid) and p[2] < len(grid[p[1]]):
                out.append(list(grid[p[1]][p[2]]))
        elif p[0] in surfaces and 1 <= p[1] <= 4:
            out.append(list(surfaces[p[0]]["to"][p[1] - 1]))
        elif p[0] in masks and 1 <= p[1] <= len(masks[p[0]]["points"]):
            out.append(list(masks[p[0]]["points"][p[1] - 1]))
    return out


def pointer_place(raw):
    """The pane's mouse on the Output view as the page sends it (#962): [x, y], shares of the
    output, kept near enough to it for the GPU. Raises MappingError."""
    return [min(max(v, -1.0), 2.0) for v in _xy(raw, "the pointer")]


class Pointer:
    """The Outputs window's mouse on a Mapping's Output view (#962), which edit mode draws on the
    wall: one Mapping's at a time, and gone POINTER_HOLD s after it was last put there, so a page
    that closes or loses its connection can't leave it on the wall. Not in the patch. What is held
    is replaced whole, never changed, so it is read without a lock."""

    def __init__(self):
        self.clock = time.monotonic
        self._held = None           # (Mapping id, [x, y], gone at)

    def put(self, mid, place):
        """It is at `place` (pointer_place()) on Mapping `mid`; None: gone, if it is there."""
        if place is not None:
            self._held = (mid, place, self.clock() + POINTER_HOLD)
        elif self._held is not None and self._held[0] == mid:
            self._held = None

    def at(self, mid):
        """Where Mapping `mid` draws it, [x, y], or None."""
        held = self._held
        return held[1] if held is not None and held[0] == mid and self.clock() < held[2] else None

    def clear(self):
        self._held = None


def _mask(raw):
    """A mask (#71) checked, with every field filled in:
        {"id", "name", "points": [[x, y], ...] (3 or more, output space),
         "handles": null | [null | [[in x, in y], [out x, out y]], ...] (one per point),
         "feather" (the ramp's full width across the edge, a share of the output's width, 0-1),
         "invert" (keep only its inside), "enabled"}
    An edge from point n to n + 1 is a cubic through n's out handle and n + 1's in handle; a
    point without handles is sharp (its handles are itself)."""
    if not isinstance(raw, dict):
        raise MappingError(f"a mask is an object, not {raw!r}")
    mid = raw.get("id")
    if not isinstance(mid, str) or not _SURFACE_ID.match(mid):
        raise MappingError(f"a mask's id is lowercase letters, digits and _, not {mid!r}")
    out = copy.deepcopy(raw)
    name = raw.get("name", _readable(mid))
    if not isinstance(name, str):
        raise MappingError(f"mask {mid}'s name is text, not {name!r}")
    out["name"] = name.strip() or _readable(mid)
    points = raw.get("points", MASK_DEFAULT)
    if not isinstance(points, list) or not 3 <= len(points) <= MASK_POINTS:
        raise MappingError(f"mask {mid}'s points are a list of 3 to {MASK_POINTS} [x, y]")
    out["points"] = [_xy(p, f"mask {mid}'s point") for p in points]
    handles = raw.get("handles")
    if handles is not None:
        if not isinstance(handles, list) or len(handles) != len(points):
            raise MappingError(f"mask {mid}'s handles are null or one per point (null, or [in, out])")
        out["handles"] = [None if h is None else [_xy(p, f"mask {mid}'s handle") for p in _pair_of(h, mid)]
                          for h in handles]
        if all(h is None for h in out["handles"]):
            out["handles"] = None
    else:
        out["handles"] = None
    feather = raw.get("feather", 0.0)
    if isinstance(feather, bool) or not isinstance(feather, (int, float)) or not 0 <= feather <= 1:
        raise MappingError(f"mask {mid}'s feather is 0-1 (a share of the output's width), not {feather!r}")
    out["feather"] = float(feather)
    for key, default in (("invert", False), ("enabled", True)):
        v = raw.get(key, default)
        if not isinstance(v, bool):
            raise MappingError(f"mask {mid}'s {key} is true or false, not {v!r}")
        out[key] = v
    return out


def _pair_of(h, mid):
    if not (isinstance(h, (list, tuple)) and len(h) == 2):
        raise MappingError(f"mask {mid}'s point handles are [[in x, in y], [out x, out y]], not {h!r}")
    return h


def find_mask(mapping, mid):
    """The mask with id `mid` (ignoring case). Raises MappingError."""
    if isinstance(mid, str):
        for m in mapping["masks"]:
            if m["id"].lower() == mid.lower():
                return m
    raise MappingError(f"no mask {mid!r}")


def _is_mask(mapping, mid):
    return isinstance(mid, str) and any(m["id"].lower() == mid.lower() for m in mapping["masks"])


OUTLINE_MOST = 1024             # the most points a mask's outline has (a texture's guaranteed width)


def surface_outline(s):
    """Where a surface draws on its output: a closed polygon [(x, y), ...], frame-relative: its
    corner pin, or with a mesh, the mesh's edge through the pin (#365's blend maps)."""
    pin = regions.homography(regions.UNIT, s["to"])
    if pin is None:
        return []
    if not s.get("mesh"):
        return [tuple(p) for p in s["to"]]
    edge = meshes.rim(meshes.fine(s["mesh"])[0])
    h = edge @ pin[:, :2].T + pin[:, 2]
    return [tuple(p) for p in (h[:, :2] / h[:, 2:]).tolist()]


def outline(m, steps=24):
    """A mask's edge as a closed polygon, [(x, y), ...] of at most OUTLINE_MOST points: its curved
    edges flattened into `steps` straight pieces each (fewer where there are many): what its
    coverage is drawn from."""
    pts, handles = m["points"], m.get("handles") or [None] * len(m["points"])
    curved = sum(1 for h in handles if h) * 2           # an edge is curved by a handle at either end
    steps = max(1, min(steps, (OUTLINE_MOST - len(pts)) // max(curved, 1) + 1))
    out = []
    for i, p0 in enumerate(pts):
        j = (i + 1) % len(pts)
        p3 = pts[j]
        c1 = handles[i][1] if handles[i] else p0
        c2 = handles[j][0] if handles[j] else p3
        out.append(tuple(p0))
        if c1 == p0 and c2 == p3:
            continue                    # a straight edge
        for k in range(1, steps):
            t = k / steps
            a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
            out.append((a * p0[0] + b * c1[0] + c * c2[0] + d * p3[0], a * p0[1] + b * c1[1] + c * c2[1] + d * p3[1]))
    return out


OVERLAP_SIDE = 512              # an Overlap picture's longest side, px (#464)


def overlap_size(picture):
    """An Overlap picture's (width, height) for an input picture of `picture` (w, h) px: its
    longest side OVERLAP_SIDE, at the picture's aspect, at least 1 px a side."""
    w, h = (max(1, int(v)) for v in picture)
    k = OVERLAP_SIDE / max(w, h)
    return max(1, round(w * k)), max(1, round(h * k))


def _inside(points, size):
    """Which pixels of a (w, h) picture a polygon of points (0..1 of it, any number) covers, by
    each pixel's centre (even-odd): a (h, w) bool array."""
    w, h = size
    xs = (np.arange(w, dtype=np.float64) + 0.5) / w
    ys = ((np.arange(h, dtype=np.float64) + 0.5) / h)[:, None]
    inside = np.zeros((h, w), bool)
    pts = [(float(x), float(y)) for x, y in points]
    for (xi, yi), (xj, yj) in zip(pts, pts[-1:] + pts[:-1]):
        if yi == yj:
            continue                                    # a level edge crosses no row's ray
        rows = (yi > ys) != (yj > ys)                   # (h, 1): the rows this edge spans
        cross = (xj - xi) * (ys - yi) / (yj - yi) + xi  # (h, 1): where it crosses each
        inside ^= rows & (xs < cross)
    return inside


def overlap_picture(polygons, size):
    """The Overlap picture (GLOSSARY; #464) of one input picture at `size` (w, h) px, from
    `polygons`: per Mapping, the input regions ("from", points 0..1) of its surfaces that count.
    (count, which): count (h, w) uint8 how many Mappings show each pixel (0: a gap, 2 or more:
    an Overlap; at most 255), a Mapping's surfaces over each other counting once; which (h, w) uint64 a bit
    per Mapping in `polygons`' order (the first 64), as scan.coverage gives for scans. Each
    polygon is rasterized per pixel, so a turned region or one of any number of points counts
    by its shape, not its bounding box."""
    w, h = size
    count = np.zeros((h, w), np.uint16)
    which = np.zeros((h, w), np.uint64)
    for i, shapes in enumerate(polygons):
        shows = np.zeros((h, w), bool)
        for points in shapes:
            if len(points) >= 3:
                shows |= _inside(points, size)
        count += shows
        if i < 64:
            which |= shows.astype(np.uint64) << np.uint64(i)
    return np.minimum(count, 255).astype(np.uint8), which


def _apply_mask(m, op, edit):
    """A mask edit (one naming "mask", or map_order with "masks") applied to `m` (normalized, a
    copy): the mapping it leaves, normalized."""
    if op == MAP_ADD:
        fields = edit.get("mask") or {}
        if not isinstance(fields, dict):
            raise MappingError(f"a new mask's fields are an object, not {fields!r}")
        if edit.get("copy") is not None:
            base = copy.deepcopy(find_mask(m, edit["copy"]))
            fields = {**base, "name": f"{base['name']} copy", **fields}
        mid = free_id(m, "mask")
        m["masks"].append({**mask(mid), **fields, "id": mid})
        return normalize(m)
    if op == MAP_ORDER:
        order = edit.get("masks")
        if not isinstance(order, list):
            raise MappingError(f"an order of masks is a list of mask ids, not {order!r}")
        masks = [find_mask(m, mid) for mid in order]
        if sorted(x["id"] for x in masks) != sorted(x["id"] for x in m["masks"]):
            raise MappingError("an order lists every mask once")
        m["masks"] = masks
        return m
    x = find_mask(m, edit.get("mask"))
    index = next(i for i, y in enumerate(m["masks"]) if y is x)
    if op == MAP_REMOVE:
        del m["masks"][index]
        return m
    if op == MAP_POINTS:
        which, points = edit.get("which", "points"), edit.get("points")
        if which not in MASK_WHICH:
            raise MappingError(f"a mask's points are its {MASK_WHICH}, not {which!r}")
        if not isinstance(points, list):
            raise MappingError(f"points are a list of [n, x, y], not {points!r}")
        pts = [list(p) for p in x["points"]]
        handles = copy.deepcopy(x["handles"]) or [None] * len(pts)
        for raw in points:
            if not (isinstance(raw, (list, tuple)) and len(raw) == 3):
                raise MappingError(f"a point is [n, x, y], not {raw!r}")
            n = raw[0]
            if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(pts):
                raise MappingError(f"mask {x['id']} has points 1-{len(pts)}, not {n!r}")
            xy = _xy(raw[1:], f"mask {x['id']}'s point")
            if which == "points":       # its handles go with it
                dx, dy = xy[0] - pts[n - 1][0], xy[1] - pts[n - 1][1]
                if handles[n - 1]:
                    handles[n - 1] = [[hx + dx, hy + dy] for hx, hy in handles[n - 1]]
                pts[n - 1] = xy
            else:
                h = handles[n - 1] or [list(pts[n - 1]), list(pts[n - 1])]
                h[MASK_WHICH.index(which) - 1] = xy
                handles[n - 1] = h
        x = {**x, "points": pts, "handles": handles}
    elif op == MAP_MASK:
        fields = {k: edit[k] for k in ("name", "points", "handles", "feather", "invert", "enabled") if k in edit}
        if isinstance(fields.get("points"), list) and len(fields["points"]) != len(x["points"]):
            fields.setdefault("handles", None)      # a new count of points: the old handles don't fit
        x = {**x, **fields}
    else:
        raise MappingError(f"not a mask edit: {edit!r}")
    m["masks"][index] = _mask(x)
    return m


def normalize(raw):
    """A mapping as the Host keeps it: checked, with every surface field filled in. Raises
    MappingError. Fields it doesn't know are kept."""
    if raw is None:
        return default()
    if not isinstance(raw, dict):
        raise MappingError(f"a mapping is an object, not {raw!r}")
    out = copy.deepcopy({k: v for k, v in raw.items() if k != "surfaces"})     # _surface copies each
    surfaces = raw.get("surfaces", [])
    if not isinstance(surfaces, list):
        raise MappingError("a mapping's surfaces are a list")
    out["surfaces"] = [_surface(s) for s in surfaces]
    ids = [s["id"] for s in out["surfaces"]]
    if len(set(ids)) != len(ids):
        raise MappingError(f"every surface needs its own id (got {ids})")
    masks = raw.get("masks", [])
    if not isinstance(masks, list):
        raise MappingError("a mapping's masks are a list")
    out["masks"] = [_mask(m) for m in masks]
    if "welds" in raw:
        out["welds"] = _welds(raw["welds"], set(ids))
    if BLEND_MAP in raw:
        b = raw[BLEND_MAP]
        if not (isinstance(b, dict) and isinstance(b.get("png"), str) and isinstance(b.get("size"), (list, tuple))
                and len(b["size"]) == 2 and all(isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= BLEND_MAP_MOST
                                                for v in b["size"])):
            raise MappingError(f"a mapping's blend map is {{\"size\": [w, h], \"png\": base64 PNG}}, not {str(b)[:60]!r}")
    if raw.get(KEYSTONE) is not None:
        out[KEYSTONE] = _frame(raw[KEYSTONE])
    else:
        out.pop(KEYSTONE, None)
    ids = [s["id"] for s in out["surfaces"]] + [m["id"] for m in out["masks"]]
    if len(set(ids)) != len(ids):
        raise MappingError(f"every surface and mask needs its own id (got {ids})")
    if FIT not in raw:                  # from before the switch: off only where that draws the same
        out[FIT] = not plain(out)
    elif not isinstance(raw[FIT], bool):
        raise MappingError(f"Fit to a surface is true or false, not {raw[FIT]!r}")
    for s in out["surfaces"]:
        if PIXELS in s and unstraight(out, s):
            del s[PIXELS]
    return out


def blend_map_field(weights):
    """A Mapping's blend map field (BLEND_MAP) from its weights, (rows, cols) 0..1 over its whole
    output, top row first: a 16-bit grey PNG, base64, so patches and mapping files carry it."""
    w = np.clip(np.nan_to_num(np.asarray(weights, dtype=np.float64), nan=1.0), 0.0, 1.0)
    if w.ndim != 2 or min(w.shape) < 1 or max(w.shape) > BLEND_MAP_MOST:
        raise MappingError(f"a blend map is 1-{BLEND_MAP_MOST} px each way, not {w.shape}")
    buf = io.BytesIO()
    Image.fromarray(np.round(w * 65535).astype(np.uint16)).save(buf, "PNG", optimize=True)
    return {"size": [int(w.shape[1]), int(w.shape[0])], "png": base64.b64encode(buf.getvalue()).decode("ascii")}


def blend_map_weights(field):
    """The weights (rows, cols) float32 0..1, top row first, of a blend map field. Raises
    MappingError where it isn't one."""
    try:
        with Image.open(io.BytesIO(base64.b64decode(field["png"], validate=True))) as im:
            mode, a = im.mode, np.asarray(im)
    except (KeyError, TypeError, ValueError, OSError, binascii.Error) as e:
        raise MappingError(f"a blend map that can't be read: {e}") from None
    if a.ndim != 2 or [a.shape[1], a.shape[0]] != list(field.get("size", [])):
        raise MappingError("a blend map's picture isn't gray, or isn't its size")
    return (a.astype(np.float32) / (255.0 if mode == "L" else 65535.0)).clip(0.0, 1.0)


def for_page(mapping):
    """A normalized mapping as the page is sent it: a blend map's picture left out (its size
    kept), so the state stays small. The page never sends a whole mapping back."""
    if not isinstance(mapping.get(BLEND_MAP), dict):
        return mapping
    return dict(mapping, **{BLEND_MAP: {"size": mapping[BLEND_MAP].get("size")}})


def _frame(raw):
    """A keystone frame, checked: four corners, frame-relative, a convex quad, clockwise on
    screen (+y down), or the picture would fold. Raises MappingError."""
    try:
        to = regions.as_list(regions.quad(raw, "the keystone frame"))
    except ValueError as e:
        raise MappingError(str(e)) from None
    turns = [(b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
             for a, b, c in zip(to, to[1:] + to[:1], to[2:] + to[:2])]
    if not all(t > 0 for t in turns):
        raise MappingError("the keystone frame must stay a convex quad, its corners clockwise, "
                           "or the picture would fold")
    return to


def frame(mapping):
    """A normalized mapping's keystone frame: its `keystone`, or the output's corners."""
    return copy.deepcopy(mapping.get(KEYSTONE)) or regions.as_list(regions.FULL)


def of(raw_instance):
    """A patch instance's mapping (normalized; the default where it has none). One from before Fit
    to a surface has it on too where the instance's parameters need it (fitted_by_params())."""
    raw = raw_instance.get(FIELD)
    m = normalize(raw)
    if not (isinstance(raw, dict) and FIT in raw) and fitted_by_params(raw_instance):
        m[FIT] = True
    return m


def items(mapping):
    """The lists a Mapping holds that its per-item parameters repeat over (manifest "per_item"),
    from a normalized mapping: {"surfaces": [surface ids, in order]}."""
    return {SURFACES: [s["id"] for s in mapping["surfaces"]]}


def find(mapping, sid):
    """The surface with id `sid` (ignoring case). Raises MappingError."""
    if isinstance(sid, str):
        for s in mapping["surfaces"]:
            if s["id"].lower() == sid.lower():
                return s
    raise MappingError(f"no surface {sid!r}")


def free_id(mapping, prefix="surface"):
    taken = {s["id"] for s in mapping["surfaces"]} | {m["id"] for m in mapping.get("masks", [])}
    n = 1
    while f"{prefix}{n}" in taken:
        n += 1
    return f"{prefix}{n}"


def _point(raw):
    if not (isinstance(raw, (list, tuple)) and len(raw) == 3):
        raise MappingError(f"a point is [n, x, y], not {raw!r}")
    n = raw[0]
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= 4:
        raise MappingError(f"a corner is 1-4 (top-left, top-right, bottom-right, bottom-left), not {n!r}")
    return n, raw[1], raw[2]


SCREEN_FIELDS = {"name": str, "x": int, "y": int, "width": int, "height": int}


def _screen(raw):
    """A map_screen edit's screen, checked: the fields it gives, as SCREEN_FIELDS."""
    if not isinstance(raw, dict):
        raise MappingError(f"a screen is an object (name, x, y, width, height), not {raw!r}")
    out = {}
    for key, kind in SCREEN_FIELDS.items():
        if key in raw:
            v = raw[key]
            if isinstance(v, bool) or not isinstance(v, kind):
                raise MappingError(f"a screen's {key} is {'text' if kind is str else 'a whole number'}, not {v!r}")
            out[key] = v
    return out


def apply(mapping, edit, locked=False, picture=None):
    """`mapping` (normalized, or None for the default) with one edit (OPS) applied, as a new
    normalized mapping. A hand edit ({"hand": true}) doesn't change a locked surface, or, with
    `locked` (the Mapping's own lock), any surface or mask. `picture`: the size of its input
    pictures (the canvas's), px, by which a moved 1:1 surface finds its new `pixels`. Raises
    MappingError."""
    before = normalize(mapping)
    after = _apply(before, edit)
    if edit.get("op") in FITS and not after[FIT] and _fitting(after) != _fitting(before):
        after[FIT] = True
    after = _one_to_one(before, after, edit, picture)
    if edit.get(HAND) is True:
        _refuse_locked(before, after, locked)
    return after


def _fitting(mapping):
    """What of a mapping is only drawn with Fit to a surface on, and is set by hand: each surface's
    place on the output, flips, turn, soft edges and mesh, and the masks' shapes."""
    return ([(s["to"], s["flip"], s["turn"], s["soft"], s.get("mesh")) for s in mapping["surfaces"]],
            [{k: v for k, v in m.items() if k != "name"} for m in mapping["masks"]])


def _one_to_one(before, after, edit, picture):
    """`after` (the edit's new mapping, ours to change) with its 1:1 surfaces kept true (#972): one
    whose region was only moved keeps 1:1, on the whole px it came to; one resized or reshaped
    gives it up, as one no longer straight does (by a weld or the keystone too). A `map` edit
    (undo, a file, the blend helper) is the whole mapping as it gives it."""
    if edit.get("op") == MAP:
        return after
    was = {s.get("id"): s.get("from") for s in (before or {}).get("surfaces", []) if PIXELS in s}
    for s in after["surfaces"]:
        if PIXELS not in s:
            continue
        old = was.get(s["id"])
        if unstraight(after, s):
            del s[PIXELS]
        elif old is not None and s["from"] != old:
            by = [(a - c, b - d) for (a, b), (c, d) in zip(s["from"], old)]
            if picture is None or any(abs(v - w) > SAME for p in by for v, w in zip(p, by[0])):
                del s[PIXELS]
                continue
            at = [math.floor(v * size + 0.5) for v, size in zip(s["from"][0], picture)]
            if at == s[PIXELS]:
                s["from"] = old         # under half a px: nothing moved
            s[PIXELS] = _pixels(at, f"surface {s['id']}'s pixels")
    return after


def _bare(s):
    """A surface but for its padlock, which a hand edit may set."""
    return {k: v for k, v in s.items() if k != LOCKED}


def refuse_resize(mapping, whole):
    """Raise MappingError if a hand may not give the output of `mapping` (normalized) another size: it
    is locked (`whole`, its own lock), or the surface drawn straight over it is."""
    if whole:
        raise MappingError("this Viewport Out is locked: unlock it above its surfaces")
    for s in mapping["surfaces"][:1] if not mapping[FIT] else ():
        if s.get(LOCKED):
            raise MappingError(f"{s['name']} is locked: unlock it (its padlock) to change it")


def _refuse_locked(before, after, whole):
    """Raise MappingError if `after` changes what is locked in `before` (both normalized): a locked
    surface, or, with `whole` (the Mapping's lock), any surface or mask, or their order."""
    if whole and (before[FIT] != after[FIT]
                  or [_bare(s) for s in before["surfaces"]] != [_bare(s) for s in after["surfaces"]]
                  or before["masks"] != after["masks"] or before.get("welds", []) != after.get("welds", [])):
        raise MappingError("this Viewport Out is locked: unlock it above its surfaces")
    now = {s["id"]: s for s in after["surfaces"]}
    for s in before["surfaces"]:
        if s.get(LOCKED) and (s["id"] not in now or _bare(now[s["id"]]) != _bare(s)):
            raise MappingError(f"{s['name']} is locked: unlock it (its padlock) to change it")


def switched_off(fields):
    """Whether the Viewport Out instance with the fields `fields` has its feed switched off (map_on)."""
    return (fields.get(FIELD) or {}).get(FEED) is False


def switch(edit):
    """A map_on edit's `on`, checked."""
    if not isinstance(edit.get("on"), bool):
        raise MappingError(f"on is true or false, not {edit.get('on')!r}")
    return edit["on"]


def eye_refusal(fields, sid):
    """Why the pane's eye may not change surface `sid` of the Mapping instance with the fields
    `fields` (its padlock, or the Mapping's lock), or "" where it may."""
    if fields.get(LOCKED) is True:
        return "this Viewport Out is locked"
    s = next((s for s in of(fields)["surfaces"] if s["id"] == sid), None)
    return f"{s['name']} is locked" if s and s.get(LOCKED) else ""


def _apply(mapping, edit):
    op = edit.get("op")
    if op == MAP:               # the screen and a switched-off feed stay: map_screen and map_on change them
        m = normalize(edit.get("mapping"))
        for key in ("screen", FEED):
            m.pop(key, None)
            if isinstance(mapping, dict) and key in mapping:
                m[key] = copy.deepcopy(mapping[key])
        return m
    m = normalize(mapping)
    if "mask" in edit or (op == MAP_ORDER and "masks" in edit) or (op == MAP_ADD and _is_mask(m, edit.get("copy"))):
        return _apply_mask(m, op, edit)
    if op == MAP_FRAME:                         # moves nothing: map_keystone moved the points
        m.pop(KEYSTONE, None)
        if edit.get(KEYSTONE) is not None:
            m[KEYSTONE] = _frame(edit[KEYSTONE])
            if m[KEYSTONE] == regions.as_list(regions.FULL):
                del m[KEYSTONE]                 # the output's corners: as a mapping without one
        return m
    if op == MAP_FIT:
        if not isinstance(edit.get(FIT), bool):
            raise MappingError(f"Fit to a surface is true or false, not {edit.get(FIT)!r}")
        m[FIT] = edit[FIT]
        for s in m["surfaces"]:                 # turned on over a warp: not 1:1 any more
            if PIXELS in s and unstraight(m, s):
                del s[PIXELS]
        return m
    if op == MAP_SCREEN:
        screen = edit.get("screen")
        if screen is None:
            if isinstance(m.get("screen"), dict):
                m["screen"] = {**m["screen"], "window": False}
        else:
            m["screen"] = {**_screen(screen), "window": True}
        return m
    if op == MAP_ON:
        on = switch(edit)
        if on:
            m.pop(FEED, None)
        else:
            m[FEED] = False
        if isinstance(m.get("screen"), dict):
            m["screen"] = {**m["screen"], "window": on}
        return m
    if op == MAP_ADD:
        sid = free_id(m)
        fields = edit.get("surface") or {}
        if not isinstance(fields, dict):
            raise MappingError(f"a new surface's fields are an object, not {fields!r}")
        if edit.get("copy") is not None:
            base = copy.deepcopy(find(m, edit["copy"]))
            base.pop(LOCKED, None)              # a copy starts unlocked, as a copied Mapping does
            if "from" in fields:                # a region of its own, not the source's 1:1 place
                base.pop(PIXELS, None)
            fields = {**base, "name": f"{base['name']} copy", **fields}
        m["surfaces"].append(_surface({**surface(sid), **fields, "id": sid}))
        return m
    if op == MAP_ORDER:
        order = edit.get("order")
        if not isinstance(order, list):
            raise MappingError(f"an order is a list of surface ids, not {order!r}")
        surfaces = [find(m, sid) for sid in order]
        if sorted(s["id"] for s in surfaces) != sorted(s["id"] for s in m["surfaces"]):
            raise MappingError("an order lists every surface once")
        m["surfaces"] = surfaces
        return m
    if op in (MAP_WELD, MAP_UNWELD):
        _weld(m, edit, op == MAP_WELD)
        return m
    s = find(m, edit.get("surface"))
    if op == MAP_REMOVE:
        m["surfaces"] = [x for x in m["surfaces"] if x is not s]
        if "welds" in m:
            m["welds"] = _welds(m["welds"], {x["id"] for x in m["surfaces"]})
    elif op == MAP_POINTS:
        which, points = edit.get("which", "to"), edit.get("points")
        if which not in (*WHICH, MESH):
            raise MappingError(f"points are a surface's {(*WHICH, MESH)}, not {which!r}")
        if not isinstance(points, list):
            raise MappingError(f"points are a list of [n, x, y] (a mesh's: [row, col, x, y]), not {points!r}")
        snapping, skip = _snapping(edit), edit.get("snap_skip", [])
        if not isinstance(skip, list) or not all(isinstance(i, str) for i in skip):
            raise MappingError(f"snap_skip is a list of surface ids, not {skip!r}")
        if which == MESH:
            _move_mesh(m, s, points, snapping, skip)
        else:
            moved = {}
            for n, x, y in map(_point, points):
                moved[n] = _place([x, y], f"surface {s['id']}'s corner {n}")
            if which == "to":
                _move_corners(m, s, moved, snapping, skip)
            else:
                if snapping is not None:        # the picture's edges and centre alone
                    moved = snap(moved, [], *snapping)
                s[which] = [moved.get(n, list(p)) for n, p in enumerate(s[which], 1)]
    elif op == MAP_MESH:
        _set_mesh(s, edit)
    elif op == MAP_SURFACE:
        for key in ("name", "input", "flip", "turn", "soft", PIXELS, LOCKED):
            if key in edit:
                s[key] = edit[key]
        if edit.get(PIXELS) is not None and (why := unstraight(m, _surface(s))):
            raise MappingError(why)
    elif op == MAP_CYCLE:
        s["turn"] = (s.get("turn", 0) + 1) % 4
    else:
        raise MappingError(f"not a mapping edit: {edit!r}")
    index = next(i for i, x in enumerate(m["surfaces"]) if x["id"] == s["id"]) if op != MAP_REMOVE else None
    if index is not None:
        m["surfaces"][index] = _surface(s)
    return m


def _set_mesh(s, edit):
    """A map_mesh edit on surface s (in place)."""
    if edit.get("remove"):
        s.pop("mesh", None)
        return
    if any(k in edit for k in MESH_LINES):
        _set_line(s, edit)
        return
    old, bend = s.get("mesh"), edit.get("bend")
    fresh = BEND_GRID if bend is not None else 2                # a new mesh's rows and columns
    rows = _whole(edit.get("rows", old["rows"] if old else fresh), "a mesh's rows", 1, meshes.MOST)
    cols = _whole(edit.get("cols", old["cols"] if old else fresh), "a mesh's columns", 1, meshes.MOST)
    smooth = edit.get("smooth", True if bend is not None else old["smooth"] if old else False)   # a bend curves
    if not isinstance(smooth, bool):
        raise MappingError(f"a mesh's smooth is true or false, not {smooth!r}")
    # those whose count changes are evenly spaced from here; the others stand where they did
    resized = {f"{line}_{field}" for line, n in (("rows", rows), ("cols", cols)) if old and n != old[line]
               for field in ("at", "added")}
    new = {**{k: v for k, v in (old or {}).items() if k not in resized}, "rows": rows, "cols": cols, "smooth": smooth}
    if bend is not None:                                        # a curved screen's shape (#307)
        if not (isinstance(bend, (list, tuple)) and len(bend) == 4 and all(
                not isinstance(b, bool) and isinstance(b, (int, float)) and abs(b) <= meshes.BEND_MOST for b in bend)):
            raise MappingError(f"a bend is [left, right, top, bottom], each -{meshes.BEND_MOST} to "
                               f"{meshes.BEND_MOST}, not {bend!r}")
        points = meshes.bent(new, bend)
    elif old is None or edit.get("reset"):
        points = meshes.regular_list(new)
    elif (rows, cols) != (old["rows"], old["cols"]):
        points = meshes.resample(old, rows, cols)       # its shape, as it is drawn now
    else:
        points = old["points"]
    s["mesh"] = {**new, "points": points}


# a map_mesh edit's fields that add or take away one row or column (#961): the mesh's lines, adding or not
MESH_LINES = {"add_row": ("rows", True), "add_col": ("cols", True), "remove_row": ("rows", False), "remove_col": ("cols", False)}


def _set_line(s, edit):
    """A map_mesh edit that adds or removes one row or column of surface s's mesh (in place)."""
    mesh, asked = s.get("mesh"), [k for k in (*MESH_LINES, "rows", "cols", "smooth", "reset", "bend") if k in edit]
    if len(asked) != 1:
        raise MappingError(f"an edit adds or removes one row or column of a mesh and does nothing else to it, not {asked}")
    if not mesh:
        raise MappingError(f"surface {s['id']} has no mesh")
    line, add = MESH_LINES[asked[0]]
    one = "row" if line == "rows" else "column"
    if not add:
        n = _whole(edit[asked[0]], f"a mesh's {one}", 0, meshes.MOST)
        if not 0 < n < mesh[line]:
            raise MappingError(f"a mesh's outer {one}s stay: only one between them can be removed, not {n}")
        s["mesh"] = meshes.without_line(mesh, line, n)
        return
    xy, pin = _xy(edit[asked[0]], asked[0]), regions.homography(regions.UNIT, s["to"])
    if pin is None:
        raise MappingError(f"surface {s['id']}'s corner pin is too out of shape to place a {one} in")
    if mesh[line] >= meshes.MOST:
        raise MappingError(f"a mesh has at most {meshes.MOST} {one}s")
    u, v = meshes.locate(mesh, meshes.through(np.linalg.inv(pin), xy))
    t = v if line == "rows" else u
    if np.abs(meshes.places(mesh, line) - t).min() < meshes.NEAREST:
        raise MappingError(f"there is a {one} there already")
    s["mesh"] = meshes.with_line(mesh, line, t)


def _partners(m, sid, n):
    """The corners welded to corner n of surface sid: [[surface id, n], ...]."""
    return [ref for group in m.get("welds", []) if [sid, n] in group for ref in group if ref != [sid, n]]


def _snapping(edit):
    """A map_points edit's snap, checked: ([rx, ry], axis), or None without one."""
    axis = edit.get("snap_axis")
    if axis not in (None, "x", "y"):
        raise MappingError(f'a snap_axis is "x" or "y", not {axis!r}')
    if edit.get("snap") is None:
        return None
    rx, ry = _pair(edit["snap"], "snap")
    if rx <= 0 or ry <= 0:
        raise MappingError(f"a snap is two radii over 0, not {edit['snap']!r}")
    return (rx, ry), axis


def snap(moved, targets, radii, axis=None):
    """Where dragged corners `moved` ({key: [x, y]}, frame-relative) land with Snap on: the one
    nearest one of the corners `targets` within `radii` ([rx, ry]) lands on it, else across and
    down each take the nearest of the frame's edges and centre (SNAP_LINES). The others move as
    far with it, so a shape keeps its shape. `axis` ("x" or "y"): the drag is held to it, so only
    that one moves. The pane previews this (mapping.js's mapSnap)."""
    best = None                             # (how near, the corner, the target)
    for key, (x, y) in moved.items():
        for tx, ty in targets:
            d = ((tx - x) / radii[0]) ** 2 + ((ty - y) / radii[1]) ** 2
            if d <= 1 and (best is None or d < best[0]):
                best = (d, key, (tx, ty))
    out = {key: list(p) for key, p in moved.items()}
    for a in (0, 1):
        if axis not in (None, "xy"[a]):
            continue
        if best is not None:
            key, where = best[1], best[2][a]
        else:
            near = [(abs(line - p[a]), key, line) for key, p in moved.items() for line in SNAP_LINES
                    if abs(line - p[a]) <= radii[a]]
            if not near:
                continue
            _, key, where = min(near, key=lambda n: n[0])
        by = where - moved[key][a]
        for k, p in out.items():
            p[a] = float(where) if k == key else p[a] + by
    return out


def _move_corners(m, s, moved, snapping, skip=()):
    """Move corners of surface s's pin ({n: [x, y]}, checked), snapping (_snapping's, but not to
    the surfaces in `skip`) and carrying the corners welded to them (in place)."""
    if snapping is not None:
        own = {(s["id"], n) for n in moved} | {tuple(ref) for n in moved for ref in _partners(m, s["id"], n)}
        targets = [xy for o in m["surfaces"] if o["id"] != s["id"] and o["id"] not in skip
                   for k, xy in enumerate(o["to"], 1) if (o["id"], k) not in own]
        moved = snap(moved, targets, *snapping)
    s["to"] = [list(moved.get(n, p)) for n, p in enumerate(s["to"], 1)]
    for n, xy in moved.items():
        for sid, k in _partners(m, s["id"], n):
            other = find(m, sid)
            other["to"] = [list(xy) if j == k else p for j, p in enumerate(other["to"], 1)]


def _move_mesh(m, s, points, snapping, skip=()):
    """Move mesh points of surface s ([[row, col, x, y]] on the output; in place): a corner is
    the pin's, so it moves first, then the others land where they are told on the new pin."""
    mesh = s.get("mesh")
    if not mesh:
        raise MappingError(f"surface {s['id']} has no mesh")
    rows, cols = mesh["rows"], mesh["cols"]
    corners, inner = {}, []
    for p in points:
        if not (isinstance(p, (list, tuple)) and len(p) == 4):
            raise MappingError(f"a mesh point is [row, col, x, y], not {p!r}")
        r, c = _whole(p[0], "a mesh point's row", 0, rows), _whole(p[1], "a mesh point's column", 0, cols)
        xy = _place(p[2:], f"surface {s['id']}'s mesh point {r}, {c}")
        n = _corner(mesh, r, c)
        if n is not None:
            corners[n] = xy
        else:
            inner.append((r, c, xy))
    if corners:
        _move_corners(m, s, corners, snapping, skip)
    if inner:
        pin = regions.homography(regions.UNIT, s["to"])
        if pin is None:
            raise MappingError(f"surface {s['id']}'s corner pin is too out of shape to place mesh points in")
        unit = meshes.through(np.linalg.inv(pin), [xy for _, _, xy in inner])
        moved = [list(p) for p in mesh["points"]]
        for (r, c, _), (x, y) in zip(inner, unit):
            moved[r * (cols + 1) + c] = [float(x), float(y)]
        s["mesh"] = {**mesh, "points": moved}


def _weld(m, edit, weld):
    """A map_weld (weld) or map_unweld edit (in place)."""
    chosen = edit.get("points")
    if not isinstance(chosen, list) or not chosen:
        raise MappingError(f"welded corners are [[surface id, n], ...], not {chosen!r}")
    refs = []
    for p in chosen:
        if not (isinstance(p, (list, tuple)) and len(p) == 2):
            raise MappingError(f"a welded corner is [surface id, n], not {p!r}")
        ref = [find(m, p[0])["id"], _point([p[1], 0, 0])[0]]
        if ref not in refs:
            refs.append(ref)
    welds = m.get("welds", [])
    if not weld:
        m["welds"] = _welds([[ref for ref in g if ref not in refs] for g in welds], {x["id"] for x in m["surfaces"]})
        return
    touched = [g for g in welds if any(ref in g for ref in refs)]
    group = []
    for ref in refs + [ref for g in touched for ref in g]:
        if ref not in group:
            group.append(ref)
    if len(group) < 2 or len({sid for sid, _ in group}) != len(group):
        raise MappingError("a weld joins corners of two or more surfaces, one corner of each")
    sid, n = refs[0]
    x, y = find(m, sid)["to"][n - 1]
    for sid, n in group:
        other = find(m, sid)
        other["to"] = [[x, y] if k == n else p for k, p in enumerate(other["to"], 1)]
    m["welds"] = [g for g in welds if g not in touched] + [group]


def _number(v, what):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise MappingError(f"a transform's {what} is a number, not {v!r}")
    return float(v)


def _pair(v, what):
    if not (isinstance(v, (list, tuple)) and len(v) == 2):
        raise MappingError(f"a transform's {what} is [x, y], not {v!r}")
    return _number(v[0], what), _number(v[1], what)


def transform(mapping, edit, size):
    """The map_points edits (without "id") that move, turn and scale some points of a mapping
    (normalized), one per surface they touch, in the order first named:
        {"which": "to" | "from", "points": [[surface id, n 1-4], ...],
         "move": [dx, dy] px, "rotate": degrees, "scale": factor, "about": [x, y]}
    `size` is the frame the points are in, (width, height) px: the output for "to", the input
    picture (the canvas) for "from". The points scale and turn about `about` (frame-relative;
    absent: the centre of the box around them), a positive angle clockwise on screen, then move.
    The turn is in px, so a square stays square on a frame that isn't.

    With "keystone": [from quad, to quad] (#305: two quads on the output, frame-relative, corners
    in screen order) in place of move, rotate and scale, the points move by the homography that
    takes the one onto the other: a perspective correction of the whole output. That is exact for
    a corner pin (a homography after a pin's is the pin of its moved corners), and a surface's
    mesh, kept in its pin's unit square, rides with its corners: its points are moved only on a
    surface whose corners aren't. Raises MappingError."""
    which = edit.get("which", "to")
    if which not in WHICH:
        raise MappingError(f"points are a surface's {WHICH}, not {which!r}")
    chosen = edit.get("points")
    if not isinstance(chosen, list) or not chosen:
        raise MappingError(f"a transform's points are [[surface id, n], ...], not {chosen!r}")
    w, h = size
    picked = {}                     # surface or mask id -> {n or (row, col): (x, y) px}, in the order named
    masks = set()                   # those that are masks (in the output: "to")
    for p in chosen:
        if not (isinstance(p, (list, tuple)) and len(p) in (2, 3)):
            raise MappingError(f"a transform's point is [surface or mask id, n] (a mesh's: "
                               f"[surface id, row, col]), not {p!r}")
        if which == "to" and len(p) == 2 and _is_mask(mapping, p[0]):
            s = find_mask(mapping, p[0])
            at = p[1]
            if isinstance(at, bool) or not isinstance(at, int) or not 1 <= at <= len(s["points"]):
                raise MappingError(f"mask {s['id']} has points 1-{len(s['points'])}, not {at!r}")
            x, y = s["points"][at - 1]
            masks.add(s["id"])
        else:
            s = find(mapping, p[0])
            if len(p) == 2:
                at = _point([p[1], 0, 0])[0]
                x, y = s[which][at - 1]
            elif which != "to" or not s.get("mesh"):
                raise MappingError(f"mesh points are moved on the output, on a surface with a mesh, not {p!r}")
            else:
                mesh = s["mesh"]
                r = _whole(p[1], "a mesh point's row", 0, mesh["rows"])
                c = _whole(p[2], "a mesh point's column", 0, mesh["cols"])
                at = _corner(mesh, r, c) or (r, c)
                x, y = s["to"][at - 1] if isinstance(at, int) else mesh_output(s)[r][c]
        picked.setdefault(s["id"], {})[at] = (x * w, y * h)
    if edit.get("keystone") is not None:
        return _keystone(picked, masks, edit, size)
    if edit.get("about") is not None:
        ax, ay = _pair(edit["about"], "about")
        cx, cy = ax * w, ay * h
    else:
        every = [xy for pts in picked.values() for xy in pts.values()]
        xs, ys = [x for x, _ in every], [y for _, y in every]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    dx, dy = _pair(edit.get("move", [0, 0]), "move")
    k = _number(edit.get("scale", 1), "scale")
    turn = math.radians(_number(edit.get("rotate", 0), "rotate"))
    cos, sin = math.cos(turn), math.sin(turn)
    def moved(x, y):
        ox, oy = (x - cx) * k, (y - cy) * k                 # +y is down, so this turns clockwise
        return [(cx + ox * cos - oy * sin + dx) / w, (cy + ox * sin + oy * cos + dy) / h]

    out, mesh_out = [], []          # the corners first: mesh points land on the moved pins
    for sid, pts in picked.items():
        corners = sorted(n for n in pts if isinstance(n, int))
        inner = [rc for rc in pts if not isinstance(rc, int)]
        if sid in masks:
            out.append({"op": MAP_POINTS, "mask": sid, "points": [[n, *moved(*pts[n])] for n in corners]})
            continue
        if corners:
            out.append({"op": MAP_POINTS, "surface": sid, "which": which,
                        "points": [[n, *moved(*pts[n])] for n in corners]})
        if inner:
            mesh_out.append({"op": MAP_POINTS, "surface": sid, "which": MESH,
                             "points": [[r, c, *moved(*pts[(r, c)])] for r, c in inner]})
    return out + mesh_out


def keystone(mapping, edit, size):
    """A map_keystone edit (#305) on a mapping (normalized): the edits, without "id", that do it:
    map_points edits that move every surface's corner pin and every mask point with the frame
    (frame()), then a map_frame that keeps the frame as it now is (#314). `size`: the output, px.
    Raises MappingError."""
    if edit.get("reset"):
        return [{"op": MAP_FRAME, KEYSTONE: None}]
    raw = edit.get("points")
    if not isinstance(raw, list) or not raw:
        raise MappingError(f"a keystone moves its frame's corners, [[n, x, y], ...], not {raw!r}")
    was = frame(mapping)
    to = [list(c) for c in was]
    for p in raw:
        n, x, y = _point(p)
        to[n - 1] = _xy([x, y], "a keystone corner")
    to = _frame(to)
    keep = [{"op": MAP_FRAME, KEYSTONE: to}]
    points = ([[s["id"], n] for s in mapping["surfaces"] for n in (1, 2, 3, 4)]
              + [[m["id"], n] for m in mapping["masks"] for n in range(1, len(m["points"]) + 1)])
    if not points:
        return keep
    moves = transform(mapping, {"which": "to", "points": points, "keystone": [was, to]}, size)
    h = regions.homography(was, to)         # bezier handles: through it too, after their points
    for m in mapping["masks"]:
        for which, side in (("in", 0), ("out", 1)):
            pts = [[n, *regions.apply(h, hs[side])] for n, hs in enumerate(m["handles"] or [], 1) if hs]
            if pts:
                moves.append({"op": MAP_POINTS, "mask": m["id"], "which": which, "points": pts})
    return moves + keep


def _keystone(picked, masks, edit, size):
    """transform()'s keystone (#305): `picked` as transform() gathers it (px)."""
    if any(edit.get(k) is not None for k in ("move", "rotate", "scale", "about")) or edit.get("which", "to") != "to":
        raise MappingError("a keystone moves points on the output (which: to), and nothing else with it")
    raw = edit["keystone"]
    if not (isinstance(raw, (list, tuple)) and len(raw) == 2):
        raise MappingError(f"a keystone is [from quad, to quad], not {raw!r}")
    try:
        src, dst = (regions.quad(q, "a keystone's quad") for q in raw)
    except ValueError as e:
        raise MappingError(str(e)) from None
    h = regions.homography(src, dst)
    if h is None:
        raise MappingError("a keystone's quads must each have no three corners on a line")
    w, ht = size

    def moved(x, y):
        return list(regions.apply(h, (x / w, y / ht)))

    out = []
    for sid, pts in picked.items():
        corners = sorted(n for n in pts if isinstance(n, int))
        if sid in masks:
            out.append({"op": MAP_POINTS, "mask": sid, "points": [[n, *moved(*pts[n])] for n in corners]})
            continue
        if corners:
            out.append({"op": MAP_POINTS, "surface": sid, "which": "to",
                        "points": [[n, *moved(*pts[n])] for n in corners]})
        else:               # mesh points alone: each moves itself (with its corners, the mesh rides)
            out.append({"op": MAP_POINTS, "surface": sid, "which": MESH,
                        "points": [[r, c, *moved(*pts[(r, c)])] for r, c in pts]})
    return out


def _shares(overlap):
    """The blend helper's overlap, a share or [across, down] (0-SOFT_MOST each), as (across,
    down). Raises MappingError."""
    pair = list(overlap) if isinstance(overlap, (list, tuple)) else [overlap, overlap]
    if len(pair) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= SOFT_MOST
                             for v in pair):
        raise MappingError(f"the blend helper's overlap is a share 0-{SOFT_MOST}, or [across, down] of them, "
                           f"not {overlap!r}")
    return float(pair[0]), float(pair[1])


def _grid(columns, rows):
    for v, what in ((columns, "columns"), (rows, "rows")):
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 16:
            raise MappingError(f"the blend helper's {what} are a whole number 1-16, not {v!r}")


def _spans(n, share):
    """[(start, end, soft before, soft after)] of n parts along one side, each overlapping its
    neighbours by `share` of its own length: each is w = 1 / (n − (n − 1)·share) long, at steps
    of w·(1 − share); a shared side is soft by `share`, an outer side not at all."""
    w = 1 / (n - (n - 1) * share)
    return [(i * w * (1 - share), min(1.0, i * w * (1 - share) + w),
             share if i > 0 else 0, share if i < n - 1 else 0) for i in range(n)]


def blend_shares(sizes, overlap=None, overlap_px=None, columns=2, rows=2):
    """The blend helper's overlap as shares (across, down) of each part: `overlap` (a share, or
    [across, down]), or `overlap_px` ([across, down] in the Mappings' own output px, over their
    width and height, so they must all be one size). A side with one part (`columns` or `rows`
    1) has no overlap. Raises MappingError."""
    if overlap_px is None:
        return _shares(OVERLAP if overlap is None else overlap)
    if len({tuple(s) for s in sizes}) > 1:
        raise MappingError("the Viewport Outs are different sizes, so an overlap in px means different shares "
                           "of each: give the overlap as a share")
    if (not isinstance(overlap_px, (list, tuple)) or len(overlap_px) != 2
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 for v in overlap_px)):
        raise MappingError(f"the blend helper's overlap_px is [across, down] in px, not {overlap_px!r}")
    w, h = sizes[0]
    shares = (overlap_px[0] / w if columns != 1 else 0.0), (overlap_px[1] / h if rows != 1 else 0.0)
    if max(shares) > SOFT_MOST:
        raise MappingError(f"an overlap of {overlap_px[0]:g} x {overlap_px[1]:g} px is more than half of a "
                           f"{w} x {h} Viewport Out")
    return shares


def blend(mappings, columns, rows, overlap=OVERLAP):
    """The blend helper (#70): `mappings` (normalized, columns × rows of them in reading order)
    with every surface of each showing its part of the input picture and soft across the parts it
    shares. `overlap` is a share of each part's width and height, or [across, down] (_spans says
    how the parts are laid). Raises MappingError."""
    _grid(columns, rows)
    across, down = _shares(overlap)
    if len(mappings) != columns * rows:
        raise MappingError(f"{columns} × {rows} is {columns * rows} Viewport Outs, not {len(mappings)}")
    out = []
    for i, m in enumerate(mappings):
        (x0, x1, left, right), (y0, y1, top, bottom) = _spans(columns, across)[i % columns], _spans(rows, down)[i // columns]
        m = normalize(m)
        m[FIT] = True                           # soft edges: a projector's
        for s in m["surfaces"]:
            s["from"] = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
            s.pop(PIXELS, None)
            s["soft"] = [left, right, top, bottom]
        out.append(m)
    return out


def blend_plan(columns, rows, canvas, sizes, overlap=None, overlap_px=None):
    """What the blend helper would do, for its preview (#303): `sizes` are the Mappings' output
    sizes (columns × rows of them, reading order) and `canvas` the input picture's size, px.

    {"overlap": [across, down] shares, "overlap_px": [across, down] px of the first Mapping,
     "parts": [{"region": [x0, y0, x1, y1] (frame-relative), "stretch"}], "canvas_fit",
     "overlap_fit", "why"}

    A part's stretch is its canvas px per output px across over those down: 1 keeps pixels
    square; less shows the picture wider than it is on the wall (1 / stretch times), more narrower. `canvas_fit` is the canvas size, at one canvas px per output
    px, that makes them square at this overlap; `overlap_fit` the overlap (px) that does on this
    canvas, keeping the overlap down when there are columns to fit (across otherwise). Either is
    None, with `why`, when it can't be: Mappings of different sizes, one Mapping alone, or a
    canvas the projectors can't cover square. Raises MappingError."""
    _grid(columns, rows)
    if len(sizes) != columns * rows:
        raise MappingError(f"{columns} × {rows} is {columns * rows} Viewport Outs, not {len(sizes)}")
    across, down = blend_shares(sizes, overlap, overlap_px, columns, rows)
    across, down = across if columns > 1 else 0.0, down if rows > 1 else 0.0     # one part: no overlap
    cw, ch = canvas
    xs, ys = _spans(columns, across), _spans(rows, down)
    parts = []
    for i, (w, h) in enumerate(sizes):
        (x0, x1, *_), (y0, y1, *_) = xs[i % columns], ys[i // columns]
        parts.append({"region": [x0, y0, x1, y1], "stretch": ((x1 - x0) * cw / w) / ((y1 - y0) * ch / h)})
    out = {"overlap": [across, down], "overlap_px": [across * sizes[0][0], down * sizes[0][1]], "parts": parts,
           "canvas_fit": None, "overlap_fit": None, "why": None}
    if len({tuple(s) for s in sizes}) > 1:
        out["why"] = ("the Viewport Outs are different sizes: in a grid the helper can't make every one square, "
                      "so blend a row or a column at a time")
        return out
    (w, h), (ox, oy) = sizes[0], out["overlap_px"]
    out["canvas_fit"] = [round(columns * w - (columns - 1) * ox), round(rows * h - (rows - 1) * oy)]
    if columns == 1 and rows == 1:
        out["why"] = "one Viewport Out has no overlap to fit: set the canvas to its shape"
        return out
    # solve along the side with several parts, holding the other side's scale (canvas px per
    # output px) as it is: n parts of w = 1 / (n − (n − 1)·share) each must span size·scale px
    fit_across = columns > 1
    n, length, size = (columns, cw, w) if fit_across else (rows, ch, h)
    held = (ys[0][1] - ys[0][0]) * ch / h if fit_across else (xs[0][1] - xs[0][0]) * cw / w
    part = held * size / length                     # the part's share of the canvas that is square
    share = (n - 1 / part) / (n - 1)
    if share < 0:
        out["why"] = (f"the canvas is wider than {n} projectors cover without stretching, even with no overlap"
                      if fit_across else
                      f"the canvas is taller than {n} projectors cover without stretching, even with no overlap")
    elif share > SOFT_MOST:
        out["why"] = ("the canvas is so narrow the overlap would be more than half of each projector"
                      if fit_across else "the canvas is so short the overlap would be more than half of each projector")
    else:
        out["overlap_fit"] = [round(share * w), round(oy)] if fit_across else [round(ox), round(share * h)]
    return out


ALIGNS = ("start", "centre", "end")     # an unmatched row's parts, down (a column's, across): top, middle, bottom


def unmatched(columns, rows, sizes, footprints=None, overlap=None, overlap_px=None):
    """Whether the blend helper lays these Mappings out by their own sizes (unmatched(), #352):
    a row or a column of Mappings of different sizes, or any row or column given `footprints`.
    A grid of different sizes keeps the share layout (blend()), with an overlap as a share.
    Raises MappingError, for a bad grid too."""
    _grid(columns, rows)
    if columns > 1 and rows > 1:
        if footprints is not None or (overlap_px is not None and len({tuple(s) for s in sizes}) > 1):
            raise MappingError("Viewport Outs of different sizes, or with footprints, are blended a row or a "
                               "column at a time")
        return False
    return footprints is not None or len({tuple(s) for s in sizes}) > 1


def _footprints(raw, n):
    if not (isinstance(raw, (list, tuple)) and len(raw) == n and all(
            isinstance(f, (list, tuple)) and len(f) == 2 and all(
                not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in f)
            for f in raw)):
        raise MappingError(f"footprints are one [width, height] per Viewport Out, each over 0, not {raw!r}")
    return [(float(w), float(h)) for w, h in raw]


def layout_unmatched(columns, rows, sizes, footprints=None, overlap=None, overlap_px=None, align="centre"):
    """The blend helper's parts for a row (or column) of projectors that aren't matched (#352):
    each Mapping's part of the canvas is sized by its own footprint, so every projector keeps square
    pixels, and the overlap is the same stretch of wall in each.

    A footprint is how big its picture is on the wall, [width, height] in any one unit (cm, say);
    without footprints, each is its Mapping's size in px (its px all the same size on the wall), so
    the overlap is in every projector's own px. `overlap_px` is the overlap in those units, along
    the row (across; [across, down], the other ignored); else `overlap` (a share, default OVERLAP)
    of the narrowest part. Along the row the parts follow each other, each overlapping the next;
    the other way they are aligned at the `align` side ("start": top, or left in a column), the
    middle, or the "end".

    {"parts": [{"region": [x0, y0, x1, y1], "soft": [l, r, t, b]}], "overlap": [across, down]
    units, "length": [w, h] units the row spans, "scale": the most px per unit}. Raises MappingError."""
    n = len(sizes)
    if columns * rows != n:
        raise MappingError(f"{columns} × {rows} is {columns * rows} Viewport Outs, not {n}")
    if align not in ALIGNS:
        raise MappingError(f"the blend helper's align is one of {ALIGNS}, not {align!r}")
    down = rows > 1                             # a column: swap across and down, and back at the end
    feet = _footprints(footprints, n) if footprints is not None else [(float(w), float(h)) for w, h in sizes]
    if down:
        feet = [(h, w) for w, h in feet]
    along = [f[0] for f in feet]
    if overlap_px is not None:
        if (not isinstance(overlap_px, (list, tuple)) or len(overlap_px) != 2 or any(
                isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 for v in overlap_px)):
            raise MappingError(f"the blend helper's overlap_px is [across, down], not {overlap_px!r}")
        o = float(overlap_px[1] if down else overlap_px[0])
    else:
        across_share, down_share = _shares(OVERLAP if overlap is None else overlap)
        o = (down_share if down else across_share) * min(along)
    if n == 1:
        o = 0.0
    if o > SOFT_MOST * min(along):
        raise MappingError(f"an overlap of {o:g} is more than half of the narrowest projector ({min(along):g})")
    length = sum(along) - (n - 1) * o
    tall = max(f[1] for f in feet)
    k = {"start": 0.0, "centre": 0.5, "end": 1.0}[align]
    parts, at = [], 0.0
    for i, (fw, fh) in enumerate(feet):
        x0, x1 = at / length, (at + fw) / length
        y0 = (tall - fh) * k / tall
        y1 = y0 + fh / tall
        soft = [o / fw if i > 0 else 0.0, o / fw if i < n - 1 else 0.0, 0.0, 0.0]
        if down:
            x0, y0, x1, y1 = y0, x0, y1, x1
            soft = soft[2:] + soft[:2]
        parts.append({"region": [x0, y0, x1, y1], "soft": soft})
        at += fw - o
    scale = max((h if down else w) / f[0] for (w, h), f in zip(sizes, feet))     # px per unit, along
    return {"parts": parts, "overlap": [0.0, o] if down else [o, 0.0],
            "length": [tall, length] if down else [length, tall], "scale": scale}


def blend_unmatched(mappings, columns, rows, sizes, **kw):
    """blend() for unmatched projectors (layout_unmatched's parts and keywords)."""
    out = []
    for m, part in zip(mappings, layout_unmatched(columns, rows, sizes, **kw)["parts"]):
        x0, y0, x1, y1 = part["region"]
        m = normalize(m)
        m[FIT] = True
        for s in m["surfaces"]:
            s["from"] = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
            s.pop(PIXELS, None)
            s["soft"] = list(part["soft"])
        out.append(m)
    return out


def plan_unmatched(columns, rows, canvas, sizes, **kw):
    """blend_plan()'s form for unmatched projectors (layout_unmatched's keywords): the parts and
    their stretch, the overlap in footprint units (px without footprints), and the canvas and the
    overlap that keep every projector square."""
    lay = layout_unmatched(columns, rows, sizes, **kw)
    cw, ch = canvas
    parts = [{"region": p["region"], "stretch": ((p["region"][2] - p["region"][0]) * cw / w)
              / ((p["region"][3] - p["region"][1]) * ch / h)} for p, (w, h) in zip(lay["parts"], sizes)]
    down = rows > 1
    first = (kw.get("footprints") or sizes)[0]
    o = lay["overlap"][1] if down else lay["overlap"][0]
    out = {"overlap": [0.0, o / first[1]] if down else [o / first[0], 0.0], "overlap_px": lay["overlap"],
           "parts": parts, "canvas_fit": [round(v * lay["scale"]) for v in lay["length"]], "overlap_fit": None,
           "why": None, "unmatched": True}
    n = len(sizes)
    if n == 1:
        out["why"] = "one Viewport Out has no overlap to fit: set the canvas to its shape"
        return out
    wide, tall = lay["length"]
    if down:                                    # solve along the column: tall + o = sum of heights
        fit = (tall + (n - 1) * o - ch * wide / cw) / (n - 1)
    else:
        fit = (wide + (n - 1) * o - cw * tall / ch) / (n - 1)
    narrowest = min(f[1] if down else f[0] for f in (kw.get("footprints") or sizes))
    if fit < 0:
        out["why"] = (f"the canvas is {'taller' if down else 'wider'} than these projectors cover without "
                      "stretching, even with no overlap")
    elif fit > SOFT_MOST * narrowest:
        out["why"] = "the canvas is so " + ("short" if down else "narrow") + " the overlap would be more than half of a projector"
    else:
        out["overlap_fit"] = [0, round(fit)] if down else [round(fit), 0]
    return out


class Mappings:
    """Mapping files in the settings folder's `mappings` folder (store.Library, as `.lsmap`)."""

    def __init__(self, folder):
        self.folder = folder

    def library(self):
        if self.folder is None:
            raise ValueError("there is no settings folder to keep mapping files in")
        return Library(os.path.join(self.folder, MAPPINGS), ext=EXT)

    def names(self):
        return [] if self.folder is None else self.library().names()

    def save(self, name, mapping, width, height, blend=None):
        """Keep a calibration, with its blend parameters (BLEND_PARAMETERS: values); returns its
        name as kept. Raises ValueError or OSError."""
        doc = {"format": FILE_FORMAT, "mapping": normalize(mapping), "width": int(width), "height": int(height)}
        if blend:
            doc["blend"] = {k: float(blend[k]) for k in BLEND_PARAMETERS if k in blend}
        return self.library().write(name, doc)

    def read(self, name):
        """{"mapping" (normalized), "width", "height", "blend"?} of a mapping file. Raises
        ValueError (no such file, or one that isn't a mapping)."""
        try:
            doc = self.library().read(name)
        except KeyError:
            raise ValueError(f"there is no mapping file {name!r}") from None
        except OSError as e:
            raise ValueError(f"can't read the mapping file {name!r}: {e}") from None
        fmt = doc.get("format", FILE_FORMAT)
        if not isinstance(fmt, int) or fmt > FILE_FORMAT:
            raise ValueError(f"the mapping file {name!r} is from a newer MagicLumenSynth")
        out = {"mapping": normalize(doc.get("mapping"))}
        for key in ("width", "height"):
            v = doc.get(key)
            if v is not None:
                if isinstance(v, bool) or not isinstance(v, int) or v < 1:
                    raise MappingError(f"the mapping file's {key} is a whole number of px, not {v!r}")
                out[key] = v
        blend = doc.get("blend")
        if blend is not None:
            if not isinstance(blend, dict):
                raise MappingError(f"the mapping file's blend is an object, not {blend!r}")
            out["blend"] = {k: blend[k] for k in BLEND_PARAMETERS
                            if not isinstance(blend.get(k), bool) and isinstance(blend.get(k), (int, float))}
        kept = doc.get("mapping")               # a file from before Fit to a surface: as a patch is
        if not (isinstance(kept, dict) and FIT in kept) and fitted_by_params({"params": out.get("blend")}):
            out["mapping"][FIT] = True
        return out


_GONE = object()        # taken_back: no such key, or no such surface or mask


def taken_back(now, after, before):
    """`now` with a step's change from `before` to `after` taken back, and whatever else has changed
    since left as it is: a point OSC has moved, the screen picked. Something the step changed that is
    gone from `now` stays gone. A list of surfaces or masks goes by their ids, and a point is one value."""
    if now == after:
        return before
    if after == before or now is _GONE:
        return now
    if all(isinstance(m, dict) for m in (now, after, before)):
        return _merged(now, after, before)
    if all(isinstance(m, list) for m in (now, after, before)):
        by_id = [{x["id"]: x for x in m if isinstance(x, dict) and "id" in x} for m in (now, after, before)]
        if all(len(d) == len(m) for d, m in zip(by_id, (now, after, before))):
            return list(_merged(*by_id).values())
        if len(now) == len(after) == len(before) and any(isinstance(x, (dict, list)) for x in now):
            return [taken_back(*each) for each in zip(now, after, before)]
    return before


def _merged(now, after, before):
    """taken_back() of each key of three dicts: in `before`'s order, then what has come since."""
    each = {k: taken_back(now.get(k, _GONE), after.get(k, _GONE), before.get(k, _GONE)) for k in {**before, **now}}
    return {k: v for k, v in each.items() if v is not _GONE}


@dataclass
class Step:
    """One step of a History: what it changed, from `before` to `after` (two mappings, or for a lock,
    whether it was on and is), the `lock` it turned (one of LOCKS), else None, `at`, the Outputs
    window's stamp (outputs_undo.py): the batch that made it, undid it or did it again, and `sizes`, the
    output's (width, height) before and after where it took another with it (map_size; the Host's), else None."""
    before: object
    after: object
    lock: str | None = None
    at: int | None = None
    sizes: tuple | None = None


class History:
    """A Mapping's undo and redo: one Step per edit, or per gesture (a drag: the map_points edits
    between its start and end). Any other edit ends a gesture, and so does GESTURE_IDLE seconds
    without one, so a lost end never folds the rest of the session into one step. `clock`: seconds,
    monotonic (tests give their own). `order`: what stamps the steps (outputs_undo.Order, #977), or None."""

    def __init__(self, clock=time.monotonic, order=None):
        self.undo, self.redo = [], []
        self.order = order
        self.clock = clock
        self._gesture = None        # the time of the open gesture's last edit, or None
        self._pushed = False        # the open gesture has its undo step

    def saved(self):
        """Its state, for restore(): an edit that fails leaves the history as it was."""
        return [replace(s) for s in self.undo], [replace(s) for s in self.redo], self._gesture, self._pushed

    def restore(self, state):
        undo, redo, self._gesture, self._pushed = state
        self.undo, self.redo = list(undo), list(redo)

    def top(self, back=True):
        """The Step Undo (back) or Redo would take, or None."""
        steps = self.undo if back else self.redo
        return steps[-1] if steps else None

    def start(self):
        self._gesture, self._pushed = self.clock(), False

    def end(self):
        self._gesture, self._pushed = None, False

    def record(self, before, after, points_only):
        """An edit changed the mapping from `before` to `after`; `points_only`: it only moved points
        (a gesture coalesces those)."""
        if not points_only or (self._gesture is not None and self.clock() - self._gesture > GESTURE_IDLE):
            self.end()
        if self._gesture is not None:
            self._gesture = self.clock()
            if self._pushed:            # a drag: its first edit made the step
                self.undo[-1].after = after
                return
            self._pushed = True
        self._made(Step(before, after))

    def record_lock(self, field, was):
        """A lock of the Mapping's (LOCKS) was turned on or off from `was`: a step of its own,
        which ends a gesture."""
        self.end()
        self._made(Step(was, not was, lock=field))

    def record_size(self, mapping, was, size):
        """The batch under way changed the output's size from `was` to `size`: with the step it made
        of `mapping`, or, where that didn't change, as one of its own."""
        self.end()
        if not (self.undo and self.order and self.undo[-1].at == self.order.now):
            self._made(Step(mapping, mapping))
        self.undo[-1].sizes = (was, size)

    def _made(self, step):
        step.at = self.order.make() if self.order else None
        self.undo = (self.undo + [step])[-UNDO_DEPTH:]
        self.redo = []

    def step(self, current, back=True):
        """Undo (back) or redo: the mapping to go to from `current` (taken_back()), or a lock to set,
        (field, on), or None when there is nothing to; the step goes onto the other list."""
        self.end()
        take, give = (self.undo, self.redo) if back else (self.redo, self.undo)
        if not take:
            return None
        step = take.pop()
        give.append(replace(step, at=self.order.now if self.order else None))
        was, to = (step.after, step.before) if back else (step.before, step.after)
        return (step.lock, to) if step.lock else taken_back(current, was, to)
