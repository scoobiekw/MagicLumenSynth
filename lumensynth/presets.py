"""Presets: one instance's saved parameter values, recalled onto that instance or another of
the same module.

They are kept per module in the settings folder, presets/<module>/<name>.json (store.Library):
    {"format": 1, "module": "pattern", "version": "0.1.0",
     "params": {"spacing": 0.02, ...}, "depth": {"spacing": 0.01}, "per_beat": ["flow"],
     "mods": {"angle": {"shape": "sine", "sync": true, "rate": "1 bar", "phase": 0.0, "depth": 0.25}}}
params are in the manifest's real units, as in a patch (host.py's docstring); triggers aren't
saved. Recalling a Preset that has "mods" gives the instance exactly its modulators (a Preset
saved before modulators leaves them as they are). A recalled value glides as any change does. A Preset made with another version of the
module recalls what still applies: a parameter the module no longer has, or a value it no
longer takes, is skipped, and parameters the Preset doesn't have keep their values.

Every module also has a built-in Preset, DEFAULT ("Default"), listed first: its manifest's
defaults, no field depths, per-beat rates or modulators, so recalling it brings an instance back
to how it starts. It isn't a file and can't be saved over. A text parameter (a name, such as an
Output's sender) keeps its value, and one that follows a host-wide value follows it again.

The host's Bypass (manifest.BYPASS) and Half size (manifest.HALF_SIZE) aren't a Preset's: they say
what the instance does in the patch and what it costs, not how it looks, so a Preset neither keeps
nor changes them (the Default included).

File > Export presets… and Import presets… (#146) move them between computers as one file, a
presets file (export_doc / import_doc):
    {"kind": "magiclumensynth-presets", "format": 1,
     "presets": {"pattern": {"Red spiral": {...a Preset, as kept...}, ...}, ...}}
Importing adds every Preset in it and overwrites nothing: a name the module's Presets already
have (or "Default") comes in renamed, "Red spiral (2)". A file that isn't a presets file, from a
newer build, or with a Preset that isn't one is refused before anything is written; Presets of a
module this copy doesn't have are skipped and listed.
"""
import json
import logging
import os
import re
import shutil

from .manifest import BYPASS
from .manifest import HALF_SIZE
from .manifest import RENAMED
from .store import MAX_NAME
from .store import Library
from .store import check_name

log = logging.getLogger(__name__)
_HOSTS = (BYPASS, HALF_SIZE)      # the host's switches a Preset leaves alone

PRESETS = "presets"             # the folder in the settings folder
PRESET_FORMAT = 1
DEFAULT = "Default"             # the built-in Preset: the module's defaults
FILE_KIND = "magiclumensynth-presets"    # a presets file's "kind" (Export presets…)
FILE_FORMAT = 1
FILE_NAME = "MagicLumenSynth presets.json"
_MODULE_ID = re.compile(r"^[a-z][a-z0-9_]*$")     # manifest.py's ids: also a safe folder name


class Presets:
    def __init__(self, folder):
        """folder: the settings folder; None keeps no Presets (saving one raises ValueError)."""
        self.folder = folder
        self._respell()

    def _respell(self):
        """Copy the Presets kept under a module's id of 0.3 (manifest.RENAMED's respelled ones) to
        its id now, once: 0.3 still finds its own."""
        for old, (now, version) in RENAMED.items() if self.folder is not None else ():
            was, to = (os.path.join(self.folder, PRESETS, m) for m in (old, now))
            if version is None and os.path.isdir(was) and not os.path.exists(to):
                try:
                    shutil.copytree(was, to)
                except OSError as e:
                    log.warning("couldn't copy the Presets of %s to %s: %s", old, now, e)

    def library(self, module_id):
        if self.folder is None:
            raise ValueError("there is no settings folder to keep Presets in")
        return Library(os.path.join(self.folder, PRESETS, module_id))

    def names(self, module_id):
        """The module's Presets' names: DEFAULT, then the saved ones sorted ignoring case."""
        saved = [] if self.folder is None else self.library(module_id).names()
        return [DEFAULT] + [n for n in saved if not _is_default(n)]

    def save(self, inst, name):
        """Save an instance's values (graph.Instance) as a Preset of its module; returns the
        name as kept. Raises ValueError (a name that can't be a file name) or OSError."""
        if _is_default(name):
            raise ValueError(f'"{DEFAULT}" is built in: save under another name')
        v, m = inst.values, inst.manifest
        preset = {"format": PRESET_FORMAT, "module": m.id, "version": m.version,
                  "params": {p.id: v.targets[p.id] for p in m.parameters if p.type != "trigger" and p not in _HOSTS},
                  "depth": dict(v.depths), "per_beat": sorted(v.per_beat), "mods": v.mod_settings()}
        return self.library(m.id).write(name, preset)

    def recall(self, inst, name):
        """Recall a Preset of the instance's module onto it. Raises ValueError if the module has
        no Preset called `name` (a Preset of another module included) or it can't be read."""
        m = inst.manifest
        if _is_default(name):
            apply(inst.values, default(m))
            inst.values.overrides -= {p.id for p in m.parameters if p.follows}
            return
        try:
            preset = self.library(m.id).read(name)
        except KeyError:
            raise ValueError(f'{m.name} has no Preset called "{name}"') from None
        except OSError as e:
            raise ValueError(f'can\'t read the Preset "{name}": {e}') from None
        if _now(preset.get("module", m.id)) != m.id:
            raise ValueError(f'"{name}" is a Preset of {preset.get("module")}, not {m.id}')
        apply(inst.values, preset)

    def modules(self):
        """The module ids that have saved Presets, sorted."""
        if self.folder is None:
            return []
        try:
            entries = os.listdir(os.path.join(self.folder, PRESETS))
        except OSError:
            return []
        return sorted(e for e in entries if _now(e) == e and os.path.isdir(os.path.join(self.folder, PRESETS, e)))

    def export_doc(self):
        """Every saved Preset, as a presets file (Export presets…). One that can't be read is
        left out."""
        out = {}
        for mid in self.modules():
            library = self.library(mid)
            kept = {}
            for name in library.names():
                try:
                    kept[name] = library.read(name)
                except (KeyError, ValueError, OSError):
                    continue
            if kept:
                out[mid] = kept
        return {"kind": FILE_KIND, "format": FILE_FORMAT, "presets": out}

    def export_text(self):
        """(the presets file's text, a file name for it)."""
        return json.dumps(self.export_doc(), indent=1), FILE_NAME

    def import_doc(self, doc, modules):
        """Add the Presets in a presets file (Import presets…) to those of the modules in
        `modules` (the ids this copy has); overwrites nothing. Returns {"imported": [{"module",
        "name", "as"}], "skipped": [{"module", "presets": how many}]}. Raises ValueError, with
        nothing written, for a file that isn't a presets file this build reads; OSError."""
        presets = check_file(doc)
        known = set(modules)
        imported, skipped = [], []
        for mid in sorted(presets):
            if mid not in known:
                skipped.append({"module": mid, "presets": len(presets[mid])})
                continue
            library = self.library(mid)
            taken = {n.lower() for n in library.names()} | {DEFAULT.lower()}
            for name, preset in presets[mid]:
                kept = library.write(free_name(name, taken), dict(preset, module=mid))
                taken.add(kept.lower())
                imported.append({"module": mid, "name": name, "as": kept})
        return {"imported": imported, "skipped": skipped}

    def import_text(self, text, modules):
        """import_doc of a presets file's text."""
        try:
            doc = json.loads(text)
        except (TypeError, ValueError):
            raise ValueError("this isn't a presets file: it isn't JSON") from None
        return self.import_doc(doc, modules)


def check_file(doc):
    """A presets file's {module: [(name, Preset)]}, names as they will be kept (store.check_name).
    Raises ValueError for one that isn't a presets file, is from a newer build, or holds a
    Preset that isn't one."""
    if not isinstance(doc, dict) or doc.get("kind") != FILE_KIND:
        raise ValueError("this isn't a presets file (File > Export presets… makes one)")
    fmt = doc.get("format")
    if not isinstance(fmt, int) or isinstance(fmt, bool) or fmt < 1:
        raise ValueError("this presets file has no format version")
    if fmt > FILE_FORMAT:
        raise ValueError(f"this presets file is format {fmt}, from a newer MagicLumenSynth; update it to import it")
    presets = doc.get("presets")
    if not isinstance(presets, dict):
        raise ValueError('this presets file has no "presets"')
    out = {}
    for mid, named in presets.items():
        if not isinstance(named, dict) or not isinstance(mid, str) or not _MODULE_ID.match(mid):
            raise ValueError(f"this presets file's {mid!r} isn't a module's Presets")
        now = _now(mid)
        kept = out.setdefault(now, [])
        for name, preset in named.items():
            name = check_name(name)
            if not isinstance(preset, dict) or not isinstance(preset.get("params", {}), dict) \
                    or _now(preset.get("module", mid)) != now:
                raise ValueError(f'"{name}" in this presets file isn\'t a Preset of {mid}')
            kept.append((name, preset))
    return out


def _now(module_id):
    """A module's id now: its own, or for one respelled since 0.3 the new one."""
    now, version = RENAMED.get(module_id, (module_id, None)) if isinstance(module_id, str) else (module_id, None)
    return now if version is None else module_id


def free_name(name, taken):
    """`name`, or "name (2)", "name (3)"... : the first whose lowercase isn't in `taken`."""
    if name.lower() not in taken:
        return name
    n = 2
    while True:
        tail = f" ({n})"
        candidate = name[:MAX_NAME - len(tail)].rstrip() + tail
        if candidate.lower() not in taken:
            return candidate
        n += 1


def _is_default(name):
    return isinstance(name, str) and name.strip().lower() == DEFAULT.lower()


def default(manifest):
    """The built-in DEFAULT Preset of a module (params.Values' manifest): its defaults."""
    return {"format": PRESET_FORMAT, "module": manifest.id, "version": manifest.version,
            "params": {p.id: p.default for p in manifest.parameters
                       if p.type not in ("trigger", "text") and p not in _HOSTS},
            "depth": {p.id: 0.0 for p in manifest.parameters if p.field}, "per_beat": [], "mods": {}}


def apply(values, preset):
    """Set a Preset's values (params.Values); what the module doesn't have or take is skipped."""
    m = values.manifest
    params = preset.get("params")
    params = params.items() if isinstance(params, dict) else ()
    absorbs = {p.id for p in m.parameters if p.absorbs}
    for pid, value in sorted(params, key=lambda kv: kv[0] in absorbs):     # after the rate it absorbs
        p = m.parameter(pid)
        if p is not None and p.type != "trigger" and p not in _HOSTS:
            values.set(pid, [value])
    depth = preset.get("depth")
    for pid, value in (depth.items() if isinstance(depth, dict) else ()):
        values.set_depth(pid, [value])
    per_beat = preset.get("per_beat")
    if isinstance(per_beat, list):
        rates = {p.id for p in m.parameters if p.rate}
        values.per_beat = {k for k in per_beat if isinstance(k, str) and k in rates}
    mods = preset.get("mods")
    if isinstance(mods, dict):
        values.set_mods(mods)
