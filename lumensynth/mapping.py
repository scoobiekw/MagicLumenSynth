"""The Mapping output's data (#64, #65): its surfaces, the edits that change them, and mapping
files. Pure data: the Host keeps a Mapping instance's `mapping` field (an instance field, like
the node graph's `position`) and its service (services.MappingService) draws it.

    "mapping": {
      "surfaces": [
        {"id": "surface1", "name": "Left wall", "input": 1,
         "from": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]],
         "to":   [[0.02, 0.05], [0.97, 0.0], [1.0, 0.96], [0.0, 1.0]],
         "flip": [false, false]}],
      "masks": [], "screen": {...}}

Every point is frame-relative 0..1, origin top-left, +y down (regions.py); corners run top-left,
top-right, bottom-right, bottom-left. `from` is the surface's input region in its input picture
(`input`: the Mapping's input picture<n>), `to` its corner pin on the output. `flip` mirrors
the picture [horizontally, vertically] inside the pin. Surfaces draw in order, later ones over
earlier ones. Absent `mapping`: one surface showing all of picture1 over all of the output
(default()). Fields this build doesn't read (masks, screen, a surface's mesh or soft edges:
later tickets) are kept as they are.

Edits (edits.py's form; the Host applies them in place: nothing compiles):
    {"op": "map", "id": "mapping1", "mapping": {...}}     replace the whole mapping
    {"op": "map_points", "id", "surface", "which": "to" | "from", "points": [[n, x, y], ...]}
        set corners n (1-4) of one surface's corner pin or input region
    {"op": "map_add", "id", "surface": {fields}?, "copy": "<surface id>"?}
        a new surface at the end (a copy of another, with "copy"); it gets the next free id
        (surface<n>) and a name ("Surface <n>", or "<name> copy")
    {"op": "map_remove", "id", "surface"}
    {"op": "map_order", "id", "order": [surface ids]}     every surface, in its new order
    {"op": "map_surface", "id", "surface", "name"?, "input"?, "flip"?}   its other fields
    {"op": "map_cycle", "id", "surface"}
        cycle which corner is which: the picture turns a quarter turn clockwise inside the pin
        (its top-left goes where the top-right corner is), for a surface pinned rotated
The Host also takes, for its undo (Host.apply_edits):
    {"op": "map_gesture", "id", "gesture": "start" | "end"}   a drag: the edits between are
                                                              one undo step
    {"op": "map_undo", "id"}, {"op": "map_redo", "id"}

Mapping files (Mappings): a calibration kept on its own, `<name>.lsmap` in the settings
folder's `mappings` folder: {"format": 1, "mapping": {...}, "width", "height"}.
"""
import copy
import os
import re

from . import regions
from .store import Library

MODULE = "mapping"              # the Mapping module's id
FIELD = "mapping"               # the instance field the Host keeps it in
MAP, MAP_POINTS, MAP_ADD, MAP_REMOVE, MAP_ORDER, MAP_SURFACE, MAP_CYCLE = (
    "map", "map_points", "map_add", "map_remove", "map_order", "map_surface", "map_cycle")
MAP_GESTURE, MAP_UNDO, MAP_REDO = "map_gesture", "map_undo", "map_redo"
OPS = (MAP, MAP_POINTS, MAP_ADD, MAP_REMOVE, MAP_ORDER, MAP_SURFACE, MAP_CYCLE)     # edits.py applies
HOST_OPS = (MAP_GESTURE, MAP_UNDO, MAP_REDO)                                        # the Host's own
WHICH = ("to", "from")          # a surface's corner pin, its input region
UNDO_DEPTH = 200                # undo steps kept per Mapping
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
            "to": regions.as_list(regions.FULL), "flip": [False, False], **fields}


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


def apply(mapping, edit):
    """`mapping` (normalized, or None for the default) with one edit (OPS) applied, as a new
    normalized mapping. Raises MappingError."""
    op = edit.get("op")
    if op == MAP:
        return normalize(edit.get("mapping"))
    m = normalize(mapping)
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
        for key in ("name", "input", "flip"):
            if key in edit:
                s[key] = edit[key]
    elif op == MAP_CYCLE:
        s["to"] = s["to"][1:] + s["to"][:1]
    else:
        raise MappingError(f"not a mapping edit: {edit!r}")
    index = next(i for i, x in enumerate(m["surfaces"]) if x["id"] == s["id"]) if op != MAP_REMOVE else None
    if index is not None:
        m["surfaces"][index] = _surface(s)
    return m


def nudge(surface_, dx, dy, size):
    """The map_points edit's points moving a surface's corner pin by (dx, dy) output pixels, on
    an output `size` (width, height) px."""
    w, h = size
    return [[n + 1, x + dx / w, y + dy / h] for n, (x, y) in enumerate(surface_["to"])]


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
