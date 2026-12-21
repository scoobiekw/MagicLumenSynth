"""The Shaders folder (docs/adr/0005): where the host keeps the shaders and plugins it offers, one
folder per kind under it, and the add menu's Shaders tree built from them. It is the settings
folder's Shaders unless another is set in File > Settings (root; settings.read_shaders_folder,
scoobiekw/MagicLumenSynth#266: shader_import.relocate moves it):

    <settings>/Shaders/ISF          ISF shaders (.fs, with a .vs and IMPORTED images beside them)
    <settings>/Shaders/Shadertoy    Shadertoy shaders (.json)
    <settings>/Shaders/FFGL         FFGL plugins (.dll on Windows)
    <settings>/Shaders/MilkDrop     MilkDrop presets (.milk, .milk2): NestDrop's, Winamp's,
                                    projectM's... (docs/adr/0006: named after the format, as
                                    every one of those apps plays the same presets), with the
                                    images their shaders read beside them or in its textures

Each subfolder of a kind's folder is a submenu (place). A folder named after the one shader or
plugin it holds is that shader, not a submenu: File > Add shader keeps an ISF shader with images
in a folder of its own, and plugins often come in one.

Hidden and Favourite (scoobiekw/MagicLumenSynth#473, docs/adr/0012) are kept in the Shaders folder's
library.json, {"hidden": [module ids], "favourites": [module ids]}, by module id: they go with the
folder when it moves (shader_import.relocate) and stay with a file moved within it, and a mark
for an id no file has is kept. Hidden modules are left out of the add menu (menu) and nothing
else: a patch still runs them. Favourites also get a ★ Favourites submenu first.

The last import (scoobiekw/MagicLumenSynth#479) is kept there too, as "last_import": [module ids],
the modules File > Scan and Import last brought in (set_last_import): the Shader manager's Last
import filter. The next import that brings any in replaces it.

The host reads nothing elsewhere but the folders of FFGL plugins added by hand in File > FFGL
plugins (ffgl_sources.Plugins.dirs, scoobiekw/MagicLumenSynth#263): shader_import.py moves its old folders in and copies in what
the user picks from the usual other places (File > Scan and Import).
"""
import json
import os
import sys
import threading
from pathlib import Path

from .settings import read_shaders_folder

ROOT = "Shaders"                    # in the settings folder, unless another is set (root)
KINDS = ("ISF", "Shadertoy", "FFGL", "MilkDrop")
PLANNED = ()                        # kinds to come: shown greyed out in the menu, no folder yet
PLANNED_TIP = "coming later"
OLD_NAMES = ("NestDrop",)           # folders once kept for a planned kind: left alone by prepare
EXTENSIONS = {"ISF": (".fs",), "Shadertoy": (".json",), "FFGL": (".dll",) if sys.platform == "win32" else (".bundle",),
              "MilkDrop": (".milk", ".milk2")}
WHAT = {"ISF": "ISF shaders", "Shadertoy": "Shadertoy shaders", "FFGL": "FFGL plugins", "MilkDrop": "MilkDrop presets"}
MARKS = "library.json"              # in the Shaders folder: Hidden and Favourite, and the last import, by module id
FAVOURITES = "★ Favourites"
RESCAN = {"label": "Rescan the Shaders folder", "action": "rescan_shaders",
          "title": "Look again for shaders and plugins added to the Shaders folder or moved within it"}


def default_root(settings):
    """The Shaders folder when none is set: the settings folder `settings`'s Shaders."""
    return Path(settings) / ROOT


def root(settings):
    """The Shaders folder of the settings folder `settings`: the one set in File > Settings
    (settings.read_shaders_folder), else default_root."""
    set_to = read_shaders_folder(settings)
    return Path(set_to) if set_to else default_root(settings)


def folders(settings):
    """{kind: its folder} under the Shaders folder (root) of the settings folder `settings`."""
    where = root(settings)
    return {k: where / k for k in KINDS}


def kind(m):
    """Which of KINDS a module (manifest.Manifest) is, or None for one that isn't a shader's or plugin's."""
    if m.plugin is not None:
        return "FFGL"
    if m.shader is not None:
        return {"isf": "ISF", "shadertoy": "Shadertoy", "milkdrop": "MilkDrop"}.get(m.shader.dialect)
    return None


def place(path, root):
    """The submenus a shader or plugin file at `path` sits in under its kind's folder `root`: its
    folders below root, less a last one named after it (with or without its extension). () for
    one not under root."""
    path = Path(path)
    try:
        parts = path.parent.relative_to(root).parts
    except ValueError:
        return ()
    if parts and parts[-1].lower() in (path.stem.lower(), path.name.lower()):
        parts = parts[:-1]
    return tuple(parts)


# --------------------------------------------------------------------------------- the marks
NO_MARKS = {"hidden": frozenset(), "favourites": frozenset(), "last_import": frozenset()}
_marks_lock = threading.Lock()
WRITING = threading.RLock()         # held through a change of a library.json: read, change, write (set_marks, relocate)
_marks_read = {}                    # {library.json's path: ((its mtime, size), its marks)}: read again when it changes


def _ids(value):
    return frozenset(i for i in value if isinstance(i, str)) if isinstance(value, list) else frozenset()


def _raw(path, damaged=None):
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return damaged if path.exists() else {}
    return raw if isinstance(raw, dict) else damaged


def marks(root):
    """The marks kept in the Shaders folder `root` (its library.json): {"hidden": frozenset of module
    ids, "favourites": the same, "last_import": the same (set_last_import)}; none for no file, a
    damaged one, or root None."""
    if root is None:
        return NO_MARKS
    path = Path(root) / MARKS
    try:
        st = path.stat()
    except OSError:
        return NO_MARKS
    stamp = (st.st_mtime_ns, st.st_size)
    with _marks_lock:
        got = _marks_read.get(str(path))
        if got and got[0] == stamp:
            return got[1]
    raw = _raw(path, {})
    out = {key: _ids(raw.get(key)) for key in NO_MARKS}
    with _marks_lock:
        _marks_read[str(path)] = (stamp, out)
    return out


def set_marks(root, ids, hidden=None, favourite=None):
    """Mark the module ids `ids` in the Shaders folder `root`: hidden True hides them, False shows
    them; favourite the same for Favourite (None: that mark is left as it is). Marks of other ids,
    and anything else library.json holds, are kept. Returns the marks now (marks). Raises
    ValueError for a damaged library.json (left as it is), OSError if it can't be written."""
    with WRITING:
        return _set_marks(Path(root) / MARKS, root, {str(i) for i in ids}, hidden, favourite)


def _set_marks(path, root, ids, hidden, favourite):
    raw = _raw(path, None)
    if raw is None:
        raise ValueError(f"{path} can't be read: mend it or delete it, then mark them again")
    for key, on in (("hidden", hidden), ("favourites", favourite)):
        if on is None:
            continue
        now = set(_ids(raw.get(key)))
        raw[key] = sorted(now | ids if on else now - ids)
    raw.setdefault("hidden", [])
    raw.setdefault("favourites", [])
    write_marks(root, raw)
    return marks(root)


def set_last_import(root, ids):
    """Keep the module ids `ids` as the Shaders folder `root`'s last import (#479), in place of the
    one before; the marks, and anything else library.json holds, are kept. Raises ValueError for a
    damaged library.json (left as it is), OSError if it can't be written."""
    with WRITING:
        path = Path(root) / MARKS
        raw = _raw(path, None)
        if raw is None:
            raise ValueError(f"{path} can't be read: mend it or delete it")
        raw["last_import"] = sorted({str(i) for i in ids})
        write_marks(root, raw)


def write_marks(root, raw):
    """Keep `raw` ({"hidden": [...], "favourites": [...], ...}) as the Shaders folder `root`'s
    library.json, whole or not at all."""
    path = Path(root) / MARKS
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(MARKS + ".part")
    with WRITING:
        part.write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(part, path)
    with _marks_lock:
        _marks_read.pop(str(path), None)    # read again: a write within the clock's tick looks unchanged


def read_marks_file(root):
    """library.json of the Shaders folder `root` as it is: {} for none, None for a damaged one
    (what shader_import.relocate carries to a new folder; a damaged one is left where it is)."""
    return _raw(Path(root) / MARKS)


# --------------------------------------------------------------------------------- the menu
def _tree(entries):
    subs, leaves = {}, []
    for e in entries:
        if e["folder"]:
            subs.setdefault(e["folder"][0].lower(), (e["folder"][0], []))[1].append({**e, "folder": e["folder"][1:]})
        else:
            leaves.append(e)
    out = [{"label": label, "items": _tree(sub)} for _, (label, sub) in sorted(subs.items())]
    out += [_item(e) for e in sorted(leaves, key=lambda e: (e["name"].lower(), e["id"]))]
    return out


def _item(e):
    item = {"label": e["name"], "title": f"{e['name']} ({e['id']} {e['version']})", "module": e["id"]}
    if e.get("favourite"):
        item["favourite"] = True
    return item


def menu(entries, where=None, marks=None):
    """The add menu's Shaders submenu: a submenu per kind (KINDS) holding its modules as their
    folders nest (place), any kind still to come (PLANNED) greyed out, then Rescan. entries: node_graph.modules' entries
    of shader and plugin modules ({"id", "name", "version", "kind", "folder"}); where: {kind:
    its folder} (folders), to say where to put them when a kind has none; marks: the Shaders
    folder's (marks): hidden ones are left out, and favourites are listed in a ★ Favourites
    submenu first ({"favourites": True}: the page's search doesn't list them twice), each one
    {"favourite": True} there and where it lives (the search lists them first)."""
    marks = marks or NO_MARKS
    hidden, favourites = marks["hidden"], marks["favourites"]
    offered = [{**e, "favourite": True} if e["id"] in favourites else e for e in entries if e["id"] not in hidden]
    items = []
    starred = sorted((e for e in offered if e.get("favourite")), key=lambda e: (e["name"].lower(), e["id"]))
    if starred:
        items.append({"label": FAVOURITES, "favourites": True, "items": [_item(e) for e in starred],
                      "title": "The ones marked Favourite in the Shader manager"})
    for k in KINDS:
        sub = _tree([e for e in offered if e["kind"] == k])
        if not sub and any(e["kind"] == k for e in entries):
            sub = [{"label": "All hidden", "enabled": False,
                    "title": f"Every one of the {WHAT[k]} is hidden: the Shader manager's Show hidden lists them"}]
        elif not sub:
            put = f"put them in {where[k]}, or use File > Scan and Import" if where else "none found"
            sub = [{"label": f"No {WHAT[k]} yet", "enabled": False, "title": f"No {WHAT[k]}: {put}"}]
        items.append({"label": k, "items": sub})
    items += [{"label": k, "enabled": False, "title": PLANNED_TIP} for k in PLANNED]
    return items + [{"separator": True}, dict(RESCAN)]
