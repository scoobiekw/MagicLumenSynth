"""The patches that ship with MagicLumenSynth: File > Open patch lists them under the performer's
own (the Patches library), and each opens as an unsaved patch, so saving it asks for a name.

    names() -> [name]       the starter rig first, then the patch files' names, sorted
    read(name) -> patch      a fresh copy; KeyError for a name that isn't one
    about(name) -> {"description", "guide"}     what it teaches, in a sentence or two, and the URL
                             of its guide (docs/patches/<file>.md), or None; KeyError as read
    descriptions() -> {name: description}       File > Open patch's tooltips
    categories() -> [(category, [names])]       File > Open patch's submenus: CATEGORIES in order,
                             each with its patches (the starter rig first of STARTER_CATEGORY's),
                             then OTHER's for a file with none of them; none empty

The starter rig is rig.py's (what the app opens on its first start). The others are the JSON
files in the repo's patches/ folder that have a "name" field (patches/README.md); the builds
carry that folder. A new patch is empty instead (Host.new_patch).

Each patch file's "description" is what the app shows of it (in File > Open patch and when it
opens); its guide, written for a user, is docs/patches/<file>.md, which the builds don't carry, so
the app links to it on GitHub. Its "category", one of CATEGORIES, is the submenu of File > Open
patch it is in (scoobiekw/MagicLumenSynth#496). tests/test_lumensynth_patch_guides.py checks every
file has all three.
"""
import copy
import json
from pathlib import Path

from . import rig

PATCHES_DIR = Path(__file__).resolve().parent.parent / "patches"
STARTER = "Starter rig"
STARTER_DESCRIPTION = ("What the app opens first: two Bus Routers, each with two built-in Groups of the Group library "
                       "on its inputs, into a Mixer and Video Out. Take a Router to bring its other Group on air.")
CATEGORIES = ("Pictures and effects", "Live input", "Control and timing", "Routing and outputs", "Projection mapping")
STARTER_CATEGORY = "Routing and outputs"     # two Bus Routers into a Mixer and Video Out
OTHER = "Other"                              # a file whose "category" isn't one of CATEGORIES
GUIDES = "https://github.com/scoobiekw/MagicLumenSynth/blob/main/docs/patches/"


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


def _field(path, key):
    try:
        text = json.loads(path.read_text(encoding="utf-8")).get(key)
    except (OSError, ValueError, AttributeError):
        return ""
    return text.strip() if isinstance(text, str) else ""


def _description(path):
    return _field(path, "description")


def about(name):
    if name == STARTER:
        return {"description": STARTER_DESCRIPTION, "guide": None}
    path = _files()[name]                   # KeyError: not a bundled patch
    return {"description": _description(path), "guide": GUIDES + path.stem + ".md"}


def descriptions():
    return {STARTER: STARTER_DESCRIPTION, **{name: _description(path) for name, path in _files().items()}}


def read(name):
    if name == STARTER:
        return rig.starter()
    path = _files()[name]                   # KeyError: not a bundled patch
    return copy.deepcopy(json.loads(path.read_text(encoding="utf-8")))


def categories():
    grouped = {c: [] for c in (*CATEGORIES, OTHER)}
    grouped[STARTER_CATEGORY].append(STARTER)
    for name, path in sorted(_files().items(), key=lambda kv: kv[0].lower()):
        category = _field(path, "category")
        grouped[category if category in CATEGORIES else OTHER].append(name)
    return [(c, names) for c, names in grouped.items() if names]
