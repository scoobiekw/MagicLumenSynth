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
"""
import os

from .store import Library

PRESETS = "presets"             # the folder in the settings folder
PRESET_FORMAT = 1


class Presets:
    def __init__(self, folder):
        """folder: the settings folder; None keeps no Presets (saving one raises ValueError)."""
        self.folder = folder

    def library(self, module_id):
        if self.folder is None:
            raise ValueError("there is no settings folder to keep Presets in")
        return Library(os.path.join(self.folder, PRESETS, module_id))

    def names(self, module_id):
        """The module's Presets' names, sorted ignoring case."""
        return [] if self.folder is None else self.library(module_id).names()

    def save(self, inst, name):
        """Save an instance's values (graph.Instance) as a Preset of its module; returns the
        name as kept. Raises ValueError (a name that can't be a file name) or OSError."""
        v, m = inst.values, inst.manifest
        preset = {"format": PRESET_FORMAT, "module": m.id, "version": m.version,
                  "params": {p.id: v.targets[p.id] for p in m.parameters if p.type != "trigger"},
                  "depth": dict(v.depths), "per_beat": sorted(v.per_beat), "mods": v.mod_settings()}
        return self.library(m.id).write(name, preset)

    def recall(self, inst, name):
        """Recall a Preset of the instance's module onto it. Raises ValueError if the module has
        no Preset called `name` (a Preset of another module included) or it can't be read."""
        m = inst.manifest
        try:
            preset = self.library(m.id).read(name)
        except KeyError:
            raise ValueError(f'{m.name} has no Preset called "{name}"') from None
        except OSError as e:
            raise ValueError(f'can\'t read the Preset "{name}": {e}') from None
        if preset.get("module", m.id) != m.id:
            raise ValueError(f'"{name}" is a Preset of {preset.get("module")}, not {m.id}')
        apply(inst.values, preset)


def apply(values, preset):
    """Set a Preset's values (params.Values); what the module doesn't have or take is skipped."""
    m = values.manifest
    params = preset.get("params")
    for pid, value in (params.items() if isinstance(params, dict) else ()):
        p = m.parameter(pid)
        if p is not None and p.type != "trigger":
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
