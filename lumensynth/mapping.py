"""The Mapping output's data (#64, #65): its surfaces, the edits that change them, and mapping
files. Pure data: the Host keeps a Mapping instance's `mapping` field (an instance field, like
the node graph's `position`) and its service (services.MappingService) draws it.

    "mapping": {
      "surfaces": [
        {"id": "surface1", "name": "Left wall", "input": 1,
         "from": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]],
         "to":   [[0.02, 0.05], [0.97, 0.0], [1.0, 0.96], [0.0, 1.0]],
         "flip": [false, false], "turn": 0}],
      "masks": [], "screen": {...}}

Every point is frame-relative 0..1, origin top-left, +y down (regions.py); corners run top-left,
top-right, bottom-right, bottom-left. `from` is the surface's input region in its input picture
(`input`: the Mapping's input picture<n>), `to` its corner pin on the output. `flip` mirrors
the picture [horizontally, vertically] inside the pin, and `turn` turns it 0-3 quarter turns
clockwise (the corner cycle), so `from` and `to` stay in screen order whichever way it is
pinned. Surfaces draw in order, later ones over
earlier ones. Absent `mapping`: one surface showing all of picture1 over all of the output
(default()). `screen` is the projector window's
(map_screen, projectors.py). Fields this build doesn't read (masks, a surface's mesh or soft
edges: later tickets) are kept as they are.

Each surface also has two parameters, `<surface id>_opacity` and `<surface id>_visible` (#72):
the Mapping manifest declares them "per_item" on its surfaces (manifest.py, items()), so they
come and go with the surfaces and are ordinary parameters (OSC, MIDI learn, modulators, Presets,
patches). The service multiplies each surface by its opacity and skips hidden ones.

Edits (edits.py's form; the Host applies them in place: nothing compiles):
    {"op": "map", "id": "mapping1", "mapping": {...}}     replace the whole mapping
    {"op": "map_points", "id", "surface", "which": "to" | "from", "points": [[n, x, y], ...]}
        set corners n (1-4) of one surface's corner pin or input region
    {"op": "map_add", "id", "surface": {fields}?, "copy": "<surface id>"?}
        a new surface at the end (a copy of another, with "copy"); it gets the next free id
        (surface<n>) and a name ("Surface <n>", or "<name> copy")
    {"op": "map_remove", "id", "surface"}
    {"op": "map_order", "id", "order": [surface ids]}     every surface, in its new order
    {"op": "map_surface", "id", "surface", "name"?, "input"?, "flip"?, "turn"?}   its other fields
    {"op": "map_cycle", "id", "surface"}
        cycle which corner is which: the picture turns a quarter turn clockwise inside the pin
        (its top-left goes where the top-right corner is), for a surface pinned rotated; its
        corners keep their places
    {"op": "map_screen", "id", "screen": {"name"?, "x"?, "y"?, "width"?, "height"?} | null}
        open the projector window (projectors.py) on that screen (no fields: an ordinary
        window), kept as `screen` with "window": true; null closes it ("window": false), keeping
        the screen for next time. The screen is the machine's, not the calibration's: only this
        edit changes it (a `map`, an undo or a mapping file keeps it), and it is outside the undo
The Host also takes, for its undo (Host.apply_edits, History):
    {"op": "map_gesture", "id", "gesture": "start" | "end"}   a drag: the map_points edits
                                                              between are one undo step
    {"op": "map_undo", "id"}, {"op": "map_redo", "id"}
    {"op": "map_transform", "id", "which", "points": [[surface id, n], ...], "move"?, "rotate"?,
     "scale"?, "about"?}
        move, turn (clockwise) and scale a selection of points, in px of the output ("to") or of
        the input picture ("from"): transform() makes it map_points edits (the editor pane's
        nudge, rotate and scale, and OSC's nudge)
    {"op": "map_select", "id", "surface": "<surface id>" | null}
        the surface the editor pane has selected, which edit mode highlights on the output (#68):
        the Host's, for the running patch only (not in the patch, not an undo step)

Mapping files (Mappings): a calibration kept on its own, `<name>.lsmap` in the settings
folder's `mappings` folder: {"format": 1, "mapping": {...}, "width", "height"}.
"""
import copy
import math
import os
import re
import time

from . import regions
from .store import Library

MODULE = "mapping"              # the Mapping module's id
FIELD = "mapping"               # the instance field the Host keeps it in
SURFACES = "surfaces"           # its list of surfaces, which per-surface parameters repeat over
MAP, MAP_POINTS, MAP_ADD, MAP_REMOVE, MAP_ORDER, MAP_SURFACE, MAP_CYCLE, MAP_SCREEN = (
    "map", "map_points", "map_add", "map_remove", "map_order", "map_surface", "map_cycle", "map_screen")
MAP_GESTURE, MAP_UNDO, MAP_REDO, MAP_TRANSFORM = "map_gesture", "map_undo", "map_redo", "map_transform"
MAP_SELECT = "map_select"
OPS = (MAP, MAP_POINTS, MAP_ADD, MAP_REMOVE, MAP_ORDER, MAP_SURFACE, MAP_CYCLE, MAP_SCREEN)     # edits.py applies
HOST_OPS = (MAP_GESTURE, MAP_UNDO, MAP_REDO, MAP_TRANSFORM, MAP_SELECT)             # the Host's own
NUDGE = {"step": 1, "shift": 10, "alt": 0.1}    # the editor's arrow-key nudge, output px (with Shift, Alt)
WHICH = ("to", "from")          # a surface's corner pin, its input region
UNDO_DEPTH = 200                # undo steps kept per Mapping
GESTURE_IDLE = 5.0              # s: a gesture with no edit for this long has ended (its end was lost)
MAPPINGS = "mappings"           # the settings folder's folder of mapping files
EXT = ".lsmap"
FILE_FORMAT = 1
_SURFACE_ID = re.compile(r"^[a-z][a-z0-9_]*$")


class MappingError(ValueError):
    """A mapping or an edit that isn't one."""


def is_mapping(inst):
    """Whether a graph Instance is a Mapping."""
    return MODULE in inst.manifest.services


def surface(sid, name=None, **fields):
    """A surface with its defaults: all of picture1 over the whole output."""
    return {"id": sid, "name": name or _readable(sid), "input": 1, "from": regions.as_list(regions.FULL),
            "to": regions.as_list(regions.FULL), "flip": [False, False], "turn": 0, **fields}


def default():
    """The mapping of a Mapping that has none: it passes picture1 through."""
    return {"surfaces": [surface("surface1")], "masks": []}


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
    out = copy.deepcopy(raw)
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
    return out


def normalize(raw):
    """A mapping as the Host keeps it: checked, with every surface field filled in. Raises
    MappingError. Fields it doesn't know are kept."""
    if raw is None:
        return default()
    if not isinstance(raw, dict):
        raise MappingError(f"a mapping is an object, not {raw!r}")
    out = copy.deepcopy(raw)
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
    out["masks"] = masks
    return out


def of(raw_instance):
    """A patch instance's mapping (normalized; the default where it has none)."""
    return normalize(raw_instance.get(FIELD))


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
    taken = {s["id"] for s in mapping["surfaces"]}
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


def apply(mapping, edit):
    """`mapping` (normalized, or None for the default) with one edit (OPS) applied, as a new
    normalized mapping. Raises MappingError."""
    op = edit.get("op")
    if op == MAP:                               # the screen stays: only map_screen changes it
        m = normalize(edit.get("mapping"))
        m.pop("screen", None)
        if isinstance(mapping, dict) and "screen" in mapping:
            m["screen"] = copy.deepcopy(mapping["screen"])
        return m
    m = normalize(mapping)
    if op == MAP_SCREEN:
        screen = edit.get("screen")
        if screen is None:
            if isinstance(m.get("screen"), dict):
                m["screen"] = {**m["screen"], "window": False}
        else:
            m["screen"] = {**_screen(screen), "window": True}
        return m
    if op == MAP_ADD:
        sid = free_id(m)
        fields = edit.get("surface") or {}
        if not isinstance(fields, dict):
            raise MappingError(f"a new surface's fields are an object, not {fields!r}")
        if edit.get("copy") is not None:
            base = copy.deepcopy(find(m, edit["copy"]))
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
    s = find(m, edit.get("surface"))
    if op == MAP_REMOVE:
        m["surfaces"] = [x for x in m["surfaces"] if x is not s]
    elif op == MAP_POINTS:
        which, points = edit.get("which", "to"), edit.get("points")
        if which not in WHICH:
            raise MappingError(f"points are a surface's {WHICH}, not {which!r}")
        if not isinstance(points, list):
            raise MappingError(f"points are a list of [n, x, y], not {points!r}")
        corners = [list(p) for p in s[which]]
        for n, x, y in map(_point, points):
            corners[n - 1] = [x, y]
        s[which] = corners
    elif op == MAP_SURFACE:
        for key in ("name", "input", "flip", "turn"):
            if key in edit:
                s[key] = edit[key]
    elif op == MAP_CYCLE:
        s["turn"] = (s.get("turn", 0) + 1) % 4
    else:
        raise MappingError(f"not a mapping edit: {edit!r}")
    index = next(i for i, x in enumerate(m["surfaces"]) if x["id"] == s["id"]) if op != MAP_REMOVE else None
    if index is not None:
        m["surfaces"][index] = _surface(s)
    return m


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
    The turn is in px, so a square stays square on a frame that isn't. Raises MappingError."""
    which = edit.get("which", "to")
    if which not in WHICH:
        raise MappingError(f"points are a surface's {WHICH}, not {which!r}")
    chosen = edit.get("points")
    if not isinstance(chosen, list) or not chosen:
        raise MappingError(f"a transform's points are [[surface id, n], ...], not {chosen!r}")
    w, h = size
    picked = {}                     # surface id -> {n: (x, y) px}, in the order named
    for p in chosen:
        if not (isinstance(p, (list, tuple)) and len(p) == 2):
            raise MappingError(f"a transform's point is [surface id, n], not {p!r}")
        s = find(mapping, p[0])
        n = _point([p[1], 0, 0])[0]
        x, y = s[which][n - 1]
        picked.setdefault(s["id"], {})[n] = (x * w, y * h)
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
    out = []
    for sid, pts in picked.items():
        moved = []
        for n, (x, y) in sorted(pts.items()):
            ox, oy = (x - cx) * k, (y - cy) * k             # +y is down, so this turns clockwise
            moved.append([n, (cx + ox * cos - oy * sin + dx) / w, (cy + ox * sin + oy * cos + dy) / h])
        out.append({"op": MAP_POINTS, "surface": sid, "which": which, "points": moved})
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

    def save(self, name, mapping, width, height):
        """Keep a calibration; returns its name as kept. Raises ValueError or OSError."""
        doc = {"format": FILE_FORMAT, "mapping": normalize(mapping), "width": int(width), "height": int(height)}
        return self.library().write(name, doc)

    def read(self, name):
        """{"mapping" (normalized), "width", "height"} of a mapping file. Raises ValueError (no
        such file, or one that isn't a mapping)."""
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
        return out


class History:
    """A Mapping's undo and redo: its mappings as they were before each edit, one step per edit,
    or per gesture (a drag: the map_points edits between its start and end). Any other edit ends
    a gesture, and so does GESTURE_IDLE seconds without one, so a lost end never folds the rest
    of the session into one step. `clock`: seconds, monotonic (tests give their own)."""

    def __init__(self, clock=time.monotonic):
        self.undo, self.redo = [], []
        self.clock = clock
        self._gesture = None        # the time of the open gesture's last edit, or None
        self._pushed = False        # the open gesture has its undo step

    def saved(self):
        """Its state, for restore(): an edit that fails leaves the history as it was."""
        return list(self.undo), list(self.redo), self._gesture, self._pushed

    def restore(self, state):
        undo, redo, self._gesture, self._pushed = state
        self.undo, self.redo = list(undo), list(redo)

    def start(self):
        self._gesture, self._pushed = self.clock(), False

    def end(self):
        self._gesture, self._pushed = None, False

    def record(self, before, points_only):
        """An edit changed the mapping from `before`; `points_only`: it only moved points (a
        gesture coalesces those)."""
        if not points_only or (self._gesture is not None and self.clock() - self._gesture > GESTURE_IDLE):
            self.end()
        if self._gesture is not None:
            self._gesture = self.clock()
            if self._pushed:
                return                  # a drag: its first edit kept the step
            self._pushed = True
        self.undo = (self.undo + [before])[-UNDO_DEPTH:]
        self.redo = []

    def step(self, current, back=True):
        """Undo (back) or redo: the mapping to go to, or None when there is nothing to; `current`
        goes onto the other list."""
        self.end()
        take, give = (self.undo, self.redo) if back else (self.redo, self.undo)
        if not take:
            return None
        give.append(current)
        return take.pop()
