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
"""
import os

from .manifest import BYPASS
from .manifest import HALF_SIZE
from .store import Library

_HOSTS = (BYPASS, HALF_SIZE)      # the host's switches a Preset leaves alone

PRESETS = "presets"             # the folder in the settings folder
PRESET_FORMAT = 1
DEFAULT = "Default"             # the built-in Preset: the module's defaults


class Presets:
    def __init__(self, folder):
        """folder: the settings folder; None keeps no Presets (saving one raises ValueError)."""
        self.folder = folder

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
        if preset.get("module", m.id) != m.id:
            raise ValueError(f'"{name}" is a Preset of {preset.get("module")}, not {m.id}')
        apply(inst.values, preset)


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
