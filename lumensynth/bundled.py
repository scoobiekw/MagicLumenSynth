"""The patches that ship with MagicLumenSynth: File > Open patch lists them under the performer's
own (the Patches library), and each opens as an unsaved patch, so saving it asks for a name.

    names() -> [name]       the starter rig first, then the patch files' names, sorted
    read(name) -> patch      a fresh copy; KeyError for a name that isn't one

The starter rig is rig.py's (what the app opens on its first start). The others are the JSON
files in the repo's patches/ folder that have a "name" field (patches/README.md); the builds
carry that folder. A new patch is empty instead (Host.new_patch).
"""
import copy
import json
from pathlib import Path

from . import rig

PATCHES_DIR = Path(__file__).resolve().parent.parent / "patches"
STARTER = "Starter rig"


def _files():
    """{name: path} of the patch files that name themselves."""
    found = {}
    for path in sorted(PATCHES_DIR.glob("*.json")):
        try:
            name = json.loads(path.read_text(encoding="utf-8")).get("name")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(name, str) and name.strip() and name != STARTER:
            found.setdefault(name.strip(), path)
    return found


def names():
    return [STARTER] + sorted(_files(), key=str.lower)


def read(name):
    if name == STARTER:
        return rig.starter()
    path = _files()[name]                   # KeyError: not a bundled patch
    return copy.deepcopy(json.loads(path.read_text(encoding="utf-8")))
