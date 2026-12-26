"""Used by (scoobiekw/MagicLumenSynth#476, design: #267, docs/adr/0012): which saved patches, Groups
and Presets use a module, and whether the running patch does, for the Shader manager's details and
Delete's warning (#477).

    Index(folder)          an index by module id over the settings folder's libraries, built now:
                           the Patches library (patches/<name>.json; patch files kept anywhere else
                           aren't searched), the Group library (Groups/, its sub-folders too) and
                           Presets (presets/<module id>/<name>.json)
    Index.build()          build it again: only the files new or changed since (size, time) are read
    Index.of(id, running)  {"patches": [names], "groups": [names, "/" for sub-folders], "presets":
                           [names], "running": whether `running` (the running patch's module ids,
                           which needs no save) has it}, names sorted ignoring case
    text(used)             "Used by: 3 patches (Club, Dawn, Eve, …), 1 Group, 2 Presets and the
                           running patch" (NAMED patches named, then "…")
    warning(used, kind)    Delete's (#477): text(used) and what happens to what uses it: an ISF,
                           Shadertoy or MilkDrop shader is carried in a patch, so patches still open;
                           a plugin (FFGL) isn't, so patches and Groups open with a placeholder; just
                           text(used) for a module of any other kind; "" if nothing uses it

A patch or Group uses the modules its instances name (a replaced module counts as what replaced it,
manifest.RENAMED), each once however many instances it has; a Preset is its module's, by folder.
A file that can't be read is left out. The index is built when the Shader manager opens and asked
again as it shows a module (App.used_by), so saves are seen without being told of each one.
"""
import json
import os
import threading

from .group_library import GroupLibrary
from .manifest import RENAMED
from .presets import PRESETS
from .store import Library

PATCHES = "patches"                 # the Patches library, in the settings folder
NAMED = 3                           # patches named in text(); the rest are counted
PLUGINS = ("FFGL",)                 # kinds (shader_folders.KINDS) a patch doesn't carry
CARRIED = ("ISF", "Shadertoy", "MilkDrop")  # kinds whose text a patch carries (host.py)
NONE = {"patches": [], "groups": [], "presets": [], "running": False}


def _modules(path):
    """The module ids a patch or Group file's instances name, or None if it can't be read."""
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    found = doc.get("instances") if isinstance(doc, dict) else None
    if not isinstance(found, list):
        return None
    ids = (i.get("module") for i in found if isinstance(i, dict))
    return frozenset(RENAMED.get(m, (m,))[0] for m in ids if isinstance(m, str))


def _stamp(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


class Index:
    def __init__(self, folder):
        """folder: the settings folder; None: nothing uses anything."""
        self.folder = None if folder is None else str(folder)
        self._read = {}                     # path -> (its stamp, _modules's)
        self._by = {"patches": {}, "groups": {}, "presets": {}}     # library -> {module id: [names]}
        self._lock = threading.Lock()
        self.build()

    def _files(self):
        """(library, name, path) of every patch and Group file."""
        if self.folder is None:
            return
        patches = Library(os.path.join(self.folder, PATCHES))
        for name in patches.names():
            yield "patches", name, os.path.join(patches.folder, name + patches.ext)
        for name, path in GroupLibrary(self.folder).files().items():
            yield "groups", name, path

    def _presets(self):
        """{module id: [Preset names]}."""
        root = os.path.join(self.folder, PRESETS) if self.folder is not None else None
        try:
            ids = [d for d in os.listdir(root) if os.path.isdir(os.path.join(root, d))] if root else []
        except OSError:
            ids = []
        found = {}
        for mid in ids:                     # a replaced module's Presets are what replaced it's
            names = Library(os.path.join(root, mid)).names()
            if names:
                kept = found.setdefault(RENAMED.get(mid, (mid,))[0], [])
                kept += [n for n in names if n not in kept]     # (a respelled one's: copied, presets.py)
        for names in found.values():
            names.sort(key=str.lower)
        return found

    def build(self):
        """Build the index again, reading only the files that are new or changed."""
        with self._lock:
            read, by = {}, {"patches": {}, "groups": {}}
            for lib, name, path in self._files():
                stamp = _stamp(path)
                old = self._read.get(path)
                ids = old[1] if old is not None and old[0] == stamp else _modules(path)
                read[path] = (stamp, ids)
                for mid in ids or ():
                    by[lib].setdefault(mid, []).append(name)
            self._read = read
            for names in (*by["patches"].values(), *by["groups"].values()):
                names.sort(key=str.lower)
            self._by = {**by, "presets": self._presets()}

    def of(self, module_id, running=()):
        """What uses `module_id`: {"patches", "groups", "presets", "running"}."""
        with self._lock:
            return {"patches": list(self._by["patches"].get(module_id, [])),
                    "groups": list(self._by["groups"].get(module_id, [])),
                    "presets": list(self._by["presets"].get(module_id, [])),
                    "running": module_id in running}


def _count(n, what, many="s"):
    return f"{n} {what}" + ("" if n == 1 else many)


def _and(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def text(used):
    """One line saying what uses a module (Index.of's)."""
    parts = []
    patches = used["patches"]
    if patches:
        names = ", ".join(patches[:NAMED]) + (", …" if len(patches) > NAMED else "")
        parts.append(f"{_count(len(patches), 'patch', 'es')} ({names})")
    if used["groups"]:
        parts.append(_count(len(used["groups"]), "Group"))
    if used["presets"]:
        parts.append(_count(len(used["presets"]), "Preset"))
    if used["running"]:
        parts.append("the running patch")
    if not parts:
        return "Not used by a saved patch, Group or Preset, nor the running patch"
    return "Used by: " + _and(parts)


def warning(used, kind):
    """Delete's warning (#477) for a module of `kind` (shader_folders.KINDS) that Index.of says
    `used` uses: "" if nothing does."""
    if not (used["patches"] or used["groups"] or used["presets"] or used["running"]):
        return ""
    said = text(used) + "."
    if kind in PLUGINS and (used["patches"] or used["groups"]):
        return f"{said} Those patches and Groups open with a placeholder for it."
    if kind in CARRIED and used["patches"]:
        return f"{said} Those patches still open: they carry the shader."
    return said
