"""Delete in the Shader manager (scoobiekw/MagicLumenSynth#477, design: #267, docs/adr/0012): shaders,
plugins and MilkDrop presets go to the operating system's recycle bin (send2trash), with their
companions, so Restore there undoes it.

    plan(settings, items, loaded, running) -> [path, ...]   what would go, each file or folder
                                             once; DeleteError for the first refusal
    delete(settings, items, loaded, running, trash) -> [path, ...]   the same, sent to the bin
                                             (trash: send_to_trash, the tests' stub)
    item: (path of its file, kind: shader_folders.KINDS, module id)

A shader goes with its companions, as it moves (shader_sort.py): the whole folder named after it
(shader_folders.place), or else, for an ISF shader, its .vs and IMPORTED images beside it, less an
image another ISF shader left there still reads. A folder named after it that holds another
shader or plugin of its kind isn't its own, so only it and its companions go.

Refused, before anything goes: a file outside the Shaders folder (a folder added in File > FFGL
plugins, #263, can only be hidden), a file that isn't there any more, and a plugin that is loaded
(`loaded`: ffgl.loaded; Windows won't delete a loaded DLL) or that the running patch uses
(`running`: its module ids). Marks in library.json stay (ADR 0012: they apply again if the file
comes back). The caller rescans.
"""
import ctypes
import os
from pathlib import Path

try:
    from send2trash import send2trash
except ImportError:                     # without it (CI's tests stub the bin) Delete says so
    send2trash = None

from . import shader_folders
from . import shader_sort


class DeleteError(ValueError):
    """Why a delete was refused (nothing was deleted)."""


def _never(path):
    return False


def send_to_trash(path):
    """The operating system's recycle bin (send2trash)."""
    if send2trash is None:
        raise OSError("Delete needs send2trash (pip install send2trash)")
    send2trash(str(path))


def has_bin(path):
    """Whether the drive `path` is on keeps a recycle bin: on Windows, a fixed local drive (a network
    share's or a USB stick's deletes are for good, and send2trash doesn't ask); elsewhere, yes."""
    if os.name != "nt":
        return True
    drive = os.path.splitdrive(os.path.abspath(path))[0]
    if not drive or drive.startswith("\\\\"):
        return False                    # a UNC path: a network share
    return ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") == 3   # DRIVE_FIXED


def _own_folder(f, base, kind):
    """The folder named after the shader or plugin `f` that holds nothing else of its kind, or None."""
    d = f.parent
    if _key(d) == _key(base) or d.name.lower() not in (f.stem.lower(), f.name.lower()):
        return None
    mine = {_key(f), _key(f.with_suffix(".vs"))}
    try:
        others = [q for q in d.rglob("*") if _key(q) not in mine and shader_sort._plugin_like(q, kind)
                  and not any(_key(p) == _key(f) for p in q.parents)]     # (inside a .bundle plugin: its own)
    except OSError:
        return None
    return None if others else d


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def plan(settings, items, loaded=_never, running=frozenset()):
    """What deleting `items` would send to the recycle bin: [Path], each once, a folder rather than
    what is in it. Raises DeleteError for the first one refused (the module docstring)."""
    where = shader_folders.folders(settings)
    files = [(Path(p), kind, mid) for p, kind, mid in items]
    for f, kind, mid in files:
        base = where.get(kind)
        if base is None or not shader_sort._within(f, base) or _key(f) == _key(base):
            raise DeleteError(f"{f.name} is outside the Shaders folder (a folder added by hand): "
                              "it can only be hidden")
        if not f.exists():
            raise DeleteError(f"{f.name} isn't there any more: rescan")
        if kind == "FFGL":
            if mid in running:
                raise DeleteError(f"{f.name} is used by the running patch: take it out of the patch, "
                                  "restart the app, then delete it")
            if any(shader_sort._plugin_like(q, kind) and loaded(q) for q in shader_sort._tree(f)):
                raise DeleteError(f"{f.name} is loaded (it ran or was read this session): "
                                  "restart the app, then delete it before it is used")
    return [p for p, _ in _plan(where, files)]


def _plan(where, files):
    """[(path, the folder it is in that stays)] for plan and delete."""
    leaving = {_key(f) for f, _, _ in files}
    goes = {}
    for f, kind, _ in files:
        own = _own_folder(f, where[kind], kind)
        if own is not None:
            goes.setdefault(_key(own), (own, own.parent))
            continue
        goes.setdefault(_key(f), (f, f.parent))
        if kind == "ISF":
            for c, rel in shader_sort._companions(f):
                if c.suffix.lower() == ".vs" or not shader_sort._still_read(f.parent, rel, leaving):
                    goes.setdefault(_key(c), (c, f.parent))
    whole = [p for p, _ in goes.values() if p.is_dir()]
    return [(p, top) for k, (p, top) in goes.items()
            if not any(_key(d) != k and shader_sort._within(p, d) for d in whole)]


def delete(settings, items, loaded=_never, running=frozenset(), trash=None):
    """Send `items` to the recycle bin with their companions (plan), then remove the folders that
    an image's going left empty (an ISF shader's img/; never a submenu's folder). Returns what went.
    Raises DeleteError (nothing went) or OSError (the bin refused one: those before it went)."""
    plan(settings, items, loaded, running)                  # refused before anything goes
    goes = _plan(shader_folders.folders(settings), [(Path(p), kind, mid) for p, kind, mid in items])
    for p, _ in goes:
        (trash or send_to_trash)(p)
    for p, top in goes:
        for d in p.parents:
            if _key(d) == _key(top) or not shader_sort._within(d, top):
                break
            try:
                if any(d.iterdir()):
                    break
                d.rmdir()
            except OSError:
                break
    return [p for p, _ in goes]
