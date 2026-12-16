"""Named presets for Magic Moire Studio.

A preset is a snapshot of part of the app state. Recalling one returns a patch
for StateStore.apply, so the page, OSC and the live output all follow.
"""
import copy
import json
import os

from app_state import DEFAULT_LAYERS
from app_state import LIVE_KEYS

# Layer settings added after presets were first saved, at what an older preset was drawn with.
ADDED_LATER = {k: DEFAULT_LAYERS[0][k] for k in ("zoom", "curl")}

LOOK_KEYS = ("mode", "background")
OUTPUT_KEYS = ("codec", "width", "height", "fps", "duration_mode", "duration", "max_loop")
KINDS = ("look", "output")
LAYER_INDEX = {"a": 0, "b": 1}


class MissingPreset(LookupError):
    def __init__(self, kind, name):
        super().__init__(f'No {kind} preset called "{name}".')


class PresetStore:
    def __init__(self, path):
        self.path = str(path)
        self.presets = {k: {} for k in KINDS}
        try:
            with open(self.path, encoding="utf-8") as f:
                self.presets.update(json.load(f))
        except (OSError, ValueError):
            pass

    def _write(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.presets, f, indent=2)
        os.replace(tmp, self.path)

    def names(self, kind):
        return list(self.presets[kind])

    def save(self, kind, name, state):
        if kind == "output":
            self.presets[kind][name] = {k: state[k] for k in OUTPUT_KEYS}
        else:
            layers = [{k: v for k, v in L.items() if k not in LIVE_KEYS} for L in state["layers"][:2]]
            self.presets[kind][name] = {"layers": copy.deepcopy(layers),
                                        **{k: state[k] for k in LOOK_KEYS}}
        self._write()

    def delete(self, kind, name):
        if self.presets[kind].pop(name, None) is not None:
            self._write()

    def export(self):
        """Everything, as a JSON-ready dict (the file format for Export / Import)."""
        return {"app": "Magic Moire Studio", "format": 1, "presets": copy.deepcopy(self.presets)}

    def import_(self, data):
        """Merge an exported dict in. Clashing names get " (2)", " (3)"... Returns the names added."""
        added = {}
        for kind, items in (data.get("presets") or {}).items():
            if kind not in self.presets:
                continue
            for name, preset in items.items():
                new, n = name, 2
                while new in self.presets[kind]:
                    new, n = f"{name} ({n})", n + 1
                self.presets[kind][new] = copy.deepcopy(preset)
                added.setdefault(kind, []).append(new)
        self._write()
        return added

    def recall(self, kind, name, target="both", source=None):
        """target "both", or "a"/"b" with an optional source layer ("a"/"b", default = target)."""
        p = self.presets.get(kind, {}).get(name)
        if p is None:
            raise MissingPreset(kind, name)
        if kind == "output":
            return dict(p)          # an old preset's "size" sets a square (see StateStore.apply)
        if target == "both":
            return {"layers": {i: {**ADDED_LATER, **copy.deepcopy(L)} for i, L in enumerate(p["layers"])},
                    **{k: p[k] for k in LOOK_KEYS}}
        src, dst = LAYER_INDEX[source or target], LAYER_INDEX[target]
        layer = {**ADDED_LATER, **{k: v for k, v in p["layers"][src].items() if k != "on"}}
        if dst == 1:
            layer["on"] = True          # recalling into B shows it
        return {"layers": {dst: layer}}
