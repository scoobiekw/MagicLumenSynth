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

The host reads nothing elsewhere but the folders of FFGL plugins added by hand in File > FFGL
plugins (ffgl_sources.Plugins.dirs, scoobiekw/MagicLumenSynth#263): shader_import.py moves its old folders in and copies in what
the user picks from the usual other places (File > Import shaders).
"""
import sys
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


# --------------------------------------------------------------------------------- the menu
def _tree(entries):
    subs, leaves = {}, []
    for e in entries:
        if e["folder"]:
            subs.setdefault(e["folder"][0].lower(), (e["folder"][0], []))[1].append({**e, "folder": e["folder"][1:]})
        else:
            leaves.append(e)
    out = [{"label": label, "items": _tree(sub)} for _, (label, sub) in sorted(subs.items())]
    out += [{"label": e["name"], "title": f"{e['name']} ({e['id']} {e['version']})", "module": e["id"]}
            for e in sorted(leaves, key=lambda e: (e["name"].lower(), e["id"]))]
    return out


def menu(entries, where=None):
    """The add menu's Shaders submenu: a submenu per kind (KINDS) holding its modules as their
    folders nest (place), any kind still to come (PLANNED) greyed out, then Rescan. entries: node_graph.modules' entries
    of shader and plugin modules ({"id", "name", "version", "kind", "folder"}); where: {kind:
    its folder} (folders), to say where to put them when a kind has none."""
    items = []
    for k in KINDS:
        sub = _tree([e for e in entries if e["kind"] == k])
        if not sub:
            put = f"put them in {where[k]}, or use File > Import shaders" if where else "none found"
            sub = [{"label": f"No {WHAT[k]} yet", "enabled": False, "title": f"No {WHAT[k]}: {put}"}]
        items.append({"label": k, "items": sub})
    items += [{"label": k, "enabled": False, "title": PLANNED_TIP} for k in PLANNED]
    return items + [{"separator": True}, dict(RESCAN)]
