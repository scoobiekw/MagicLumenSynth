"""The Group library (scoobiekw/MagicLumenSynth#244): Groups (groups.py) saved as files, to place
again in any patch.

The library is the settings folder's Groups folder, one <name>.json per Group, in sub-folders if
the name has them ("Layers/Layer FX" is Groups/Layers/Layer FX.json). Names are matched ignoring
case, each part 1-64 characters that can be a file name (store.check_name). Beside the user's
Groups are the ones that ship with the host (BUILT_IN); one the user saves under a built-in's name
is the one used, as for Looks.

A Group file:
    {"format": 1, "name": "Layer FX", "description": "Key, colour and place a layer", "revision": 3,
     "instances": [{"id": "key1", "module": "key", "version": "0.1.0", "params": {...}, ...}, ...],
     "wires": [{"from": ["key1", "picture"], "to": ["color1", "picture"]}, ...],
     "group": {"name": "Layer FX 1",
               "ports": [{"id": "picture", "dir": "in", "port": ["key1", "picture"]}, ...],
               "controls": [{"id": "tolerance", "name": "Key", "param": ["key1", "tolerance"]}, ...]}}
- instances and wires are as in a patch (host.py's docstring) and a Look: versions pinned, values
  (the Controls' values are their parameters'), glides, depths, modulators and positions, so a
  Group made with an older module version opens as a patch does, and a plugin that isn't
  installed comes in as a placeholder. Every instance is a member; wires are those between them.
- group: the Group's name, Group ports and Controls (groups.py's forms, naming the file's ids).
- revision: 1, plus one each time a Group is saved over the same name. name: as saved (the last
  part of its library name). description: a line for the add menu's and the pane's tooltips.
- format: FORMAT. A file of a higher format, from a newer build, is refused with a message.
A Look file (looks.py, format 1: "output", no "group") reads as a Group with one output port, its
output, and no inputs or Controls: Looks are retired into this library (#246). The performer's
saved Looks are copied in once (looks.copy_into_groups), and the built-in Looks (rig.LOOKS:
Fringes, Rings, Spirals, Grid) are built-in Groups here. So are the Physics presets
(physics_groups.py, #762), under Physics/.

Placing (place_edits) pastes the file's instances as Paste does (looks.paste_edits: fresh ids
and names, its top-left box at the point given) with a Group record over them, as one live edit,
so one undo step. Onto a wire ("on": [instance, input]), the first input Group port takes the
wire's source and the first output Group port feeds that input (insert_instance's way); onto an
input port ("into"), the first output feeds it. The placed Group records where it came from:
"library": {"name", "revision"} (the mark edit; Linked Groups, #245, would act on it). Saving a
Group in the patch marks it too, which is its undo step (the file stays when it is undone).

Control addresses (Host): /lumensynth/library/place <name> [<instance> <input>] places one (onto
the wire into that input), /lumensynth/library/save <group> <name> saves one, never over a Group
the library has (the page asks first; a controller can't).
"""
import copy
import json
import os

from . import edits as edits_module
from . import groups as groups_module
from . import looks
from . import physics_groups
from . import short_labels
from .edits import ADD_WIRE_OP
from .edits import MARK
from .manifest import ManifestError
from .messages import PREFIX
from .rig import looks as built_in_looks
from .store import check_name
from .store import read_json
from .store import write_json

FOLDER = "Groups"                   # in the settings folder
PLACE_ADDRESS = PREFIX + "/library/place"   # <name> [<instance> <input>]: place one (onto that wire)
SAVE_ADDRESS = PREFIX + "/library/save"     # <group> <name>: save a Group (never over one)
FORMAT = 1
EXT = ".json"
GROUP = "group"                     # a Group file's field: the Group's record


class GroupExists(ValueError):
    """Saving over a Group the library has: ask first, then save with replace."""

    def __init__(self, name):
        super().__init__(f'there is a Group called "{name}" already')
        self.name = name


def _instance(iid, module, params, x):
    return {"id": iid, "module": module, "version": "0.1.0", "name": module.capitalize(), "params": params,
            "position": [x, 0]}


BUILT_IN = {
    "Layer FX": {
        "format": FORMAT, "name": "Layer FX", "revision": 1,
        "description": "Key, colour and place a picture: one per Compositor layer",
        "instances": [_instance("key1", "key", {}, 0), _instance("color1", "color", {}, 220),
                      _instance("geometry1", "geometry", {}, 440)],
        "wires": [{"from": ["key1", "picture"], "to": ["color1", "picture"]},
                  {"from": ["color1", "picture"], "to": ["geometry1", "picture"]}],
        "group": {"name": "Layer FX 1",
                  "ports": [{"id": "picture", "dir": "in", "port": ["key1", "picture"]},
                            {"id": "picture", "dir": "out", "port": ["geometry1", "picture"]}],
                  "controls": [{"id": "tolerance", "name": "Key", "param": ["key1", "tolerance"]},
                               {"id": "hue_shift", "name": "Hue", "param": ["color1", "hue_shift"]},
                               {"id": "saturation", "name": "Saturation", "param": ["color1", "saturation"]},
                               {"id": "position_x", "name": "X", "param": ["geometry1", "position_x"]},
                               {"id": "position_y", "name": "Y", "param": ["geometry1", "position_y"]},
                               {"id": "scale", "name": "Scale", "param": ["geometry1", "scale"]}]}},
}
for _name, _look in built_in_looks().items():   # the retired Looks (#246): Look files, one output each
    BUILT_IN[_name] = {**_look, "name": _name, "revision": 1,
                       "description": f"{_name}: two Patterns' phases into Interference (once a built-in Look)"}
BUILT_IN.update(physics_groups.built_in(FORMAT))    # the Physics presets (#762), in the Physics/ folder


# ------------------------------------------------------------------ the file
def from_clip(clip, name, description=""):
    """The Group file of a clip (looks.cut) of one Group, saved as `name` (its last part is the
    file's name)."""
    (record,) = clip[groups_module.FIELD]
    return {"format": FORMAT, "name": _last(name), "description": str(description or "").strip(), "revision": 1,
            "instances": clip["instances"], "wires": clip["wires"],
            GROUP: {"name": record.get("name") or _last(name),
                    **({short_labels.FIELD: short_labels.own(record)} if short_labels.own(record) else {}),
                    "ports": copy.deepcopy(record.get("ports", [])),
                    "controls": copy.deepcopy(record.get("controls", []))}}


def from_patch(patch, gid, name, description=""):
    """The Group file of Group `gid` in `patch` (Host.patch()'s). Raises ManifestError for an id
    that isn't a Group's."""
    g = groups_module.find(patch, gid)
    if g is None:
        raise ManifestError(f"no Group {gid!r} in the patch")
    return from_clip(looks.cut(patch, [g["id"]]), name, description)


def _last(name):
    return str(name).replace("\\", "/").rstrip("/").split("/")[-1].strip()


def _check_format(doc):
    fmt = doc.get("format", FORMAT)
    if not isinstance(fmt, int) or isinstance(fmt, bool) or fmt > FORMAT:
        raise ManifestError(f"this Group is format {fmt}, from a newer MagicLumenSynth; update it to place it")


def to_clip(doc, name=None):
    """A Group file (or a Look file) as a clip with one Group record, for looks.paste_edits.
    Raises ManifestError for one from a newer build, or that isn't one."""
    if not isinstance(doc, dict):
        raise ManifestError("this isn't a Group: a Group file is a JSON object")
    _check_format(doc)
    instances, wires = doc.get("instances"), doc.get("wires", [])
    if not (isinstance(instances, list) and instances and all(isinstance(i, dict) and isinstance(i.get("id"), str)
                                                               for i in instances) and isinstance(wires, list)):
        raise ManifestError("a Group has instances, each with an id, and the wires between them")
    shown = name or doc.get("name")
    if GROUP in doc:
        g = doc[GROUP]
        if not (isinstance(g, dict) and isinstance(g.get("ports", []), list)
                and isinstance(g.get("controls", []), list)):
            raise ManifestError("a Group's record has its name, ports and Controls")
        record = {"name": g.get("name") or _last(shown or "Group"), "ports": g.get("ports", []),
                  "controls": g.get("controls", []),
                  **({short_labels.FIELD: short_labels.own(g)} if short_labels.own(g) else {})}
    elif isinstance(doc.get("output"), list) and len(doc["output"]) == 2:       # a Look
        output = doc["output"]
        record = {"name": _last(shown or "Look"), "controls": [],
                  "ports": [{"id": str(output[1]), "dir": groups_module.OUT,
                             "port": list(output)}]}
    else:
        raise ManifestError("this isn't a Group: it has no Group record (a Look's output, or \"group\")")
    ids = [i["id"] for i in instances]
    for p in record["ports"]:
        if not (isinstance(p, dict) and isinstance(p.get("port"), list) and len(p["port"]) == 2
                and p["port"][0] in ids and p.get("dir") in (groups_module.IN, groups_module.OUT)):
            raise ManifestError(f"a Group port is {{id, dir, port: [instance, port]}} of its instances, not {p!r}")
    record.update({"id": "group", "members": ids})
    return {"format": looks.LOOK_FORMAT, "instances": copy.deepcopy(instances), "wires": copy.deepcopy(wires),
            groups_module.FIELD: [copy.deepcopy(record)]}


def parse(text):
    """The JSON in a Group file's text. Raises ManifestError for text that isn't JSON."""
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        raise ManifestError("this isn't a Group: a Group file is JSON") from None


def clipboard_clip(doc):
    """The Group file in a clipboard's JSON, or None when it is a copy of boxes (or a Look),
    which paste as boxes."""
    return doc if isinstance(doc, dict) and GROUP in doc else None


def mark(gid, name, revision):
    """The edit that records where Group gid came from in the library (compiles nothing)."""
    return {"op": MARK, "id": gid, "library": {"name": name, "revision": revision}}


def _unique_name(wanted, patch):
    taken = {str(g.get("name", "")).lower() for g in groups_module.of(patch)}
    return wanted if wanted.lower() not in taken else looks._next_name(wanted, taken)


def place_edits(patch, doc, name=None, at=None, on=None, into=None):
    """The live edits that place the Group file (or Look file) `doc` in `patch` as one batch, and
    the new ids: its instances' in its order, then the Group's. name: its library name (recorded
    in the Group's "library"; else the file's own). at: [x, y] of its top-left box. on: [instance,
    input], a wire it goes onto; into: [instance, input] its first output feeds. Raises
    ManifestError (nothing to apply)."""
    clip = to_clip(doc, name)
    record = clip[groups_module.FIELD][0]
    batch, ids = looks.paste_edits(patch, clip, at=at)
    names = dict(zip([i["id"] for i in clip["instances"]], ids))
    gid = ids[-1]
    group_edit = next(e for e in batch if e.get("op") == groups_module.GROUP)
    group_edit["name"] = _unique_name(str(record["name"]), patch)
    if at is not None and not any(looks._point(i.get("position")) for i in clip["instances"]):
        group_edit["position"] = [round(at[0]), round(at[1])]
    first = {d: next(([names[p["port"][0]], p["port"][1]] for p in record["ports"] if p["dir"] == d), None)
             for d in (groups_module.IN, groups_module.OUT)}
    target = on if on is not None else into
    if target is not None:
        if not (isinstance(target, (list, tuple)) and len(target) == 2):
            raise ManifestError(f"a port is [instance, input], not {target!r}")
        dst = [edits_module.instance(patch, target[0])["id"], target[1]]
        if first[groups_module.OUT] is None:
            raise ManifestError(f"{group_edit['name']} has no output to feed {dst[0]}/{dst[1]}")
        if on is not None:
            wire = next((w for w in patch["wires"] if list(w["to"]) == dst), None)
            if wire is None:
                raise ManifestError(f"no wire into {dst[0]}/{dst[1]}")
            if first[groups_module.IN] is None:
                raise ManifestError(f"{group_edit['name']} has no input to take the wire in")
            batch.append({"op": ADD_WIRE_OP, "from": list(wire["from"]), "to": first[groups_module.IN]})
        batch.append({"op": ADD_WIRE_OP, "from": first[groups_module.OUT], "to": dst})
    library = name or doc.get("name")
    if isinstance(library, str) and library.strip():
        revision = doc.get("revision", 1)
        batch.append(mark(gid, library.strip(), revision if isinstance(revision, int) else 1))
    return batch, ids


# --------------------------------------------------------------- the library
def check(name):
    """A library name as it will be kept: its parts, joined by "/", each trimmed and one that can
    be a file name. Raises ValueError."""
    if not isinstance(name, str):
        raise ValueError(f"a name is text, not {name!r}")
    parts = name.replace("\\", "/").split("/")
    return "/".join(check_name(p) for p in parts)


class GroupLibrary:
    """The Group library in the settings folder (None: only the built-in Groups; saving raises
    ValueError)."""

    def __init__(self, folder):
        self.folder = None if folder is None else os.path.join(folder, FOLDER)
        self._listed = (None, [])           # (the files' names, sizes and times, listing()): the page polls it
        self.on_change = None               # called after a Group is saved or removed (the Host compiles it: #735)

    def _own(self):
        """{name: path} of the user's Groups, names with "/" for sub-folders."""
        found = {}
        if self.folder is None or not os.path.isdir(self.folder):
            return found
        for here, dirs, files in os.walk(self.folder):
            dirs[:] = sorted(d for d in dirs if not d.startswith("."))
            rel = os.path.relpath(here, self.folder)
            for f in files:
                if f.lower().endswith(EXT) and not f.startswith("."):
                    name = f[:-len(EXT)] if rel == "." else os.path.join(rel, f[:-len(EXT)]).replace(os.sep, "/")
                    found[name] = os.path.join(here, f)
        return found

    def files(self):
        """{name: path} of the user's own Groups (names with "/" for sub-folders): Used by's (used_by.py)."""
        return self._own()

    def find(self, name):
        """The user's own Group matching `name` ignoring case, as stored, or None."""
        try:
            key = check(name).lower()
        except ValueError:
            return None
        return next((n for n in self._own() if n.lower() == key), None)

    def names(self):
        """Every Group's name, the built-in ones included, sorted ignoring case."""
        own = list(self._own())
        taken = {n.lower() for n in own}
        return sorted(own + [n for n in BUILT_IN if n.lower() not in taken], key=str.lower)

    def read(self, name):
        """The Group file called `name` (ignoring case): the user's, else a built-in. Raises
        ValueError if there is none or it can't be read."""
        own = self._own()
        found = self.find(name)
        if found is not None:
            try:
                return read_json(own[found])
            except (OSError, ValueError) as e:
                raise ValueError(f'can\'t read the Group "{found}": {e}') from None
        key = name.strip().lower() if isinstance(name, str) else None
        built_in = next((v for n, v in BUILT_IN.items() if n.lower() == key), None)
        if built_in is None:
            raise ValueError(f'there is no Group called "{name}" in the Group library')
        return copy.deepcopy(built_in)

    def save(self, name, doc, replace=False):
        """Keep the Group file `doc` as `name`: {"name" as kept, "revision"}. Raises GroupExists
        for a Group of that name (unless replace: its revision goes up one), ValueError (a name that
        can't be a file name, no settings folder, a file that isn't a Group) or OSError."""
        if self.folder is None:
            raise ValueError("there is no settings folder to keep Groups in")
        name = check(name)
        to_clip(doc)                                            # a Group (or Look) this build can place
        old = self.find(name)
        revision = 1
        if old is not None:
            if not replace:
                raise GroupExists(old)
            try:
                was = read_json(self._own()[old]).get("revision", 0)
            except (OSError, ValueError):
                was = 0
            revision = (was if isinstance(was, int) and not isinstance(was, bool) else 0) + 1
        kept = {**doc, "name": _last(name), "revision": revision}
        path = os.path.join(self.folder, *name.split("/")) + EXT
        if old is not None and old != name:
            os.remove(self._own()[old])                         # "pair" over "Pair": kept as now typed
        write_json(path, kept)
        self._changed()
        return {"name": name, "revision": revision}

    def _changed(self):
        if self.on_change is not None:
            self.on_change()

    def delete(self, name):
        """Remove the user's Group called `name`; False if there was none (a built-in stays)."""
        found = self.find(name)
        if found is None:
            return False
        os.remove(self._own()[found])
        self._changed()
        return True

    def listing(self):
        """What the pane and add menu list: [{"name", "label", "folder": [parts], "description",
        "revision", "builtin", "look"}] sorted by name ignoring case (an unreadable file is left out)."""
        own = self._own()
        stamp = []
        for name, path in sorted(own.items()):
            try:
                st = os.stat(path)
                stamp.append((name, st.st_mtime_ns, st.st_size))
            except OSError:
                stamp.append((name, None, None))
        if self._listed[0] == stamp:
            return copy.deepcopy(self._listed[1])
        out = []
        for name in self.names():
            builtin = name not in own
            try:
                doc = copy.deepcopy(BUILT_IN[name]) if builtin else read_json(own[name])
            except (OSError, ValueError):
                continue
            parts = name.split("/")
            description = doc.get("description") if isinstance(doc.get("description"), str) else ""
            out.append({"name": name, "label": parts[-1], "folder": parts[:-1], "description": description,
                        "revision": doc.get("revision", 1), "builtin": builtin, "look": GROUP not in doc})
        self._listed = (stamp, out)
        return copy.deepcopy(out)

    def menu(self):
        """The add menu's Groups items: {"label", "title", "library_group": name}, each folder a
        submenu {"label", "items"} before the Groups beside it."""
        root = {"items": [], "folders": {}}
        for g in self.listing():
            node = root
            for part in g["folder"]:
                node = node["folders"].setdefault(part, {"items": [], "folders": {}})
            node["items"].append({"label": g["label"], "title": g["description"] or g["label"],
                                  "library_group": g["name"]})

        def items(node):
            return ([{"label": f, "items": items(sub)} for f, sub in sorted(node["folders"].items(),
                                                                            key=lambda kv: kv[0].lower())]
                    + node["items"])
        return items(root)

    def export(self, name):
        """(the Group file's text, a file name for it): Export Group. Raises ValueError."""
        doc = self.read(name)
        return json.dumps(doc, indent=1), _last(check(name)) + EXT

    def import_text(self, text, name=None, replace=False):
        """Keep the Group file in `text` (Export's) as `name` (else the file's own name): as save.
        Raises ManifestError (a ValueError) for text that isn't a Group this build can place."""
        doc = parse(text)
        to_clip(doc)
        name = name or (doc.get("name") if isinstance(doc.get("name"), str) else None)
        if not name:
            raise ManifestError("give the Group a name to import it as")
        return self.save(name, doc, replace)
