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
import functools
import json
import os
from pathlib import Path

from . import rig
from .old_names import american

PATCHES_DIR = Path(__file__).resolve().parent.parent / "patches"
STARTER = "Starter rig"
STARTER_DESCRIPTION = ("What the app opens first: two Bus Routers, each with two built-in Groups of the Group library "
                       "on its inputs, into a Mixer and Video Out. Take a Router to bring its other Group on air.")
CATEGORIES = ("Pictures and effects", "Live input", "Control and timing", "Routing and outputs", "Projection mapping")
STARTER_CATEGORY = "Routing and outputs"     # two Bus Routers into a Mixer and Video Out
OTHER = "Other"                              # a file whose "category" isn't one of CATEGORIES
GUIDES = "https://github.com/scoobiekw/MagicLumenSynth/blob/main/docs/patches/"


def _patches():
    """{name: (path, its fields)} of the patch files that name themselves. The page asks for its
    menu, which lists them, after every edit, so the folder is listed once for all of them and a
    file is read again only once it changes."""
    try:
        with os.scandir(PATCHES_DIR) as entries:
            stamp = tuple(sorted((e.name, e.stat().st_mtime_ns, e.stat().st_size) for e in entries if e.name.endswith(".json")))
    except OSError:
        return {}
    return _read_patches(PATCHES_DIR, stamp)


@functools.lru_cache(maxsize=2)
def _read_patches(folder, stamp):
    found = {}
    for file, _, _ in stamp:
        try:
            patch = json.loads((folder / file).read_text(encoding="utf-8"))
            fields = {k: patch.get(k) for k in ("name", "description", "category")}
        except (OSError, ValueError, AttributeError):
            continue
        fields = {k: v.strip() if isinstance(v, str) else "" for k, v in fields.items()}
        if fields["name"] and fields["name"] != STARTER:
            found.setdefault(fields["name"], (folder / file, fields))
    return found


def _named(name):
    """(path, its fields) of the patch called `name`, or called it in 0.3 (old_names.py)."""
    found = _patches()
    return found[name if name in found else american(name)]


def names():
    return [STARTER] + sorted(_patches(), key=str.lower)


def about(name):
    if name == STARTER:
        return {"description": STARTER_DESCRIPTION, "guide": None}
    path, fields = _named(name)         # KeyError: not a bundled patch
    return {"description": fields["description"], "guide": GUIDES + path.stem + ".md"}


def descriptions():
    return {STARTER: STARTER_DESCRIPTION, **{name: fields["description"] for name, (_, fields) in _patches().items()}}


def read(name):
    if name == STARTER:
        return rig.starter()
    path, _ = _named(name)              # KeyError: not a bundled patch
    return json.loads(path.read_text(encoding="utf-8"))


def categories():
    grouped = {c: [] for c in (*CATEGORIES, OTHER)}
    grouped[STARTER_CATEGORY].append(STARTER)
    for name, (_, fields) in sorted(_patches().items(), key=lambda kv: kv[0].lower()):
        category = fields["category"]
        grouped[category if category in CATEGORIES else OTHER].append(name)
    return [(c, names) for c, names in grouped.items() if names]
