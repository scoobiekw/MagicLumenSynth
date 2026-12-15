"""Sort into folders (scoobiekw/MagicLumenSynth#478, design: #267, docs/adr/0012): the Shader
manager's moves within the Shaders folder (shader_folders.py), where each subfolder of a kind's
folder is a submenu of the add menu.

    move(settings, paths, kind, to)          the shaders and plugins at `paths` into the folder
                                             `to` ([names] below kind's folder), each with its
                                             companions -> {"moved": {old path: new path}}
    new_folder(settings, kind, parts)        make a folder (and those above it)
    rename_folder(settings, kind, parts, name) -> {"moved": {old path: new path}}
    remove_folder(settings, kind, parts)     an empty one only (empty folders in it go too)
    folders(settings) -> {kind: [[names], ...]}  the submenu folders, empty ones included

A shader moves with its companions: an ISF shader's .vs and IMPORTED images (an image another
shader left behind still reads is copied, not moved), or the whole folder named after it, which is
that shader's (shader_folders.place: File > Add shader keeps one with images in a folder of its
own, and plugins often come in one). Shaders are never renamed (ADR 0012: an ISF, Shadertoy or
MilkDrop module's id comes from its name), and a folder named after the shader it holds is not a
submenu, so it is never renamed or removed here either.

Refused, before anything moves: a file outside the Shaders folder (a folder added in File > FFGL
plugins, #263, can only be hidden), one of another kind, a plugin that is loaded (`loaded`:
ffgl.loaded; Windows won't move a loaded DLL, and plugins stay loaded for the life of the
process), a name that won't do as a folder's on every system, and a file already there. The
caller carries the FFGL cache (ffgl_sources.Plugins.moved, with the returned "moved") and rescans:
module ids don't change, so patches, marks (library.json), Used by and thumbnails (keyed by
content) are unaffected.
"""
import filecmp
import os
import re
import shutil
from pathlib import Path

from . import shader_folders
from . import shader_sources

JUNK = {".ds_store", "thumbs.db", "desktop.ini"}                 # what a folder holds that the system put there
RESERVED = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)), *(f"lpt{n}" for n in range(1, 10))}
BAD_CHARACTERS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class SortError(ValueError):
    """Why a move or a folder's change was refused (nothing was changed)."""


def _never(path):
    return False


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _within(path, folder):
    """Whether `path` is `folder` or below it."""
    p, f = _key(path), _key(folder)
    return p == f or p.startswith(f.rstrip(os.sep) + os.sep)


def check_name(name):
    """`name` as a folder's name, stripped; SortError for one that won't do on every system (so the
    Shaders folder can be copied to another computer)."""
    name = str(name or "").strip()
    if not name or name.startswith(".") or BAD_CHARACTERS.search(name) or name.endswith("."):
        raise SortError(f"{name!r} won't do as a folder's name" if name else "the folder needs a name")
    if name.split(".")[0].lower() in RESERVED:
        raise SortError(f"{name!r} is a name Windows keeps for itself: pick another")
    return name


def _base(settings, kind):
    if kind not in shader_folders.KINDS:
        raise SortError(f"no kind {kind!r}: one of {', '.join(shader_folders.KINDS)}")
    return shader_folders.folders(settings)[kind]


def _plugin_like(path, kind):
    """A .bundle plugin is a folder: it is a file here."""
    return path.suffix.lower() in shader_folders.EXTENSIONS[kind]


def _own(folder, kind):
    """Whether `folder` is a shader's or plugin's own: named after one of its kind directly in it."""
    name = folder.name.lower()
    try:
        return any(_plugin_like(c, kind) and name in (c.stem.lower(), c.name.lower()) for c in folder.iterdir())
    except OSError:
        return False


def _folder(settings, kind, parts, make=False):
    """The folder `parts` below kind's folder, each name as it is on disk where one matches ignoring
    case. SortError for a bad name, or one inside a shader's own folder."""
    base = here = _base(settings, kind)
    for part in parts:
        part = check_name(part)
        found = None
        if here.is_dir():
            found = next((c for c in here.iterdir() if c.is_dir() and c.name.lower() == part.lower()), None)
        here = found or here / part
        if here.exists() and (not here.is_dir() or _plugin_like(here, kind) or _own(here, kind)):
            raise SortError(f"{here.relative_to(base)} is a shader's or plugin's own, not a folder of {kind}")
    if make:
        here.mkdir(parents=True, exist_ok=True)
    return here


def _tree(path):
    """`path` and, for a folder, everything in it."""
    return [path, *path.rglob("*")] if path.is_dir() else [path]


def _check_loaded(paths, kind, loaded):
    if kind != "FFGL":
        return
    for p in paths:
        for q in _tree(p):
            if _plugin_like(q, kind) and loaded(q):
                raise SortError(f"{q.name} is loaded (it ran or was read this session): "
                                "restart the app, then move it before it is used")


# --------------------------------------------------------------------------------- moving
def _companions(f):
    """An ISF shader's .vs and IMPORTED images beside it: [(path, relative to its folder)]."""
    out = []
    try:
        out += [(c, Path(c.name)) for c in f.parent.iterdir()
                if c.is_file() and c.name.lower() == f.stem.lower() + ".vs"]
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for p in shader_sources.imported_paths(text):
        rel = Path(os.path.normpath(p.replace("\\", "/")))
        if rel.is_absolute() or ".." in rel.parts or ":" in str(rel) or not rel.parts:
            continue
        if (f.parent / rel).is_file():
            out.append((f.parent / rel, rel))
    return out


def _still_read(folder, rel, leaving):
    """Whether an ISF shader in `folder` that isn't moving (its path's key not in `leaving`) reads
    the image `rel`."""
    want = os.path.normcase(str(rel))
    for fs in folder.glob("*"):
        if fs.suffix.lower() != ".fs" or _key(fs) in leaving or not fs.is_file():
            continue
        if any(os.path.normcase(str(r)) == want for c, r in _companions(fs) if c.suffix.lower() != ".vs"):
            return True
    return False


def move(settings, paths, kind, to, loaded=_never):
    """Move the shaders or plugins at `paths` (each of kind `kind`, in its folder of the Shaders
    folder of the settings folder `settings`) into the folder `to` ([names] below kind's folder;
    made if need be), each with its companions (the module docstring). Returns {"moved": {old path:
    new path}} for every file and folder moved (copies left out). Raises SortError, having moved
    nothing (the module docstring), or OSError if the disk refuses (what had moved is moved back)."""
    base = _base(settings, kind)
    where = shader_folders.folders(settings)
    dest = _folder(settings, kind, list(to))
    moving = [Path(p) for p in paths]
    for f in moving:
        if not _within(f, base):
            other = next((k for k, d in where.items() if _within(f, d)), None)
            if other:
                raise SortError(f"{f.name} is one of the {shader_folders.WHAT[other]}: it moves only within {other}")
            raise SortError(f"{f} is outside the Shaders folder (a folder added by hand): it can only be hidden")
        if not f.exists():
            raise SortError(f"{f} isn't there any more: rescan")
    leaving = {_key(f) for f in moving}
    plan = {}                       # source's key: [source, destination, how]: "move", "copy" (another
    for f in moving:                # shader left behind reads it), "drop" or "keep" (its twin is there)
        if f.parent != base and f.parent.name.lower() in (f.stem.lower(), f.name.lower()):
            units = [(f.parent, Path(f.parent.name), False)]           # its own folder, whole
            source = f.parent.parent
        else:
            units = [(f, Path(f.name), False)]
            if kind == "ISF":
                units += [(c, r, c.suffix.lower() != ".vs" and _still_read(f.parent, r, leaving))
                          for c, r in _companions(f)]
            source = f.parent
        if _key(source) == _key(dest):
            continue                                                   # there already
        if dest != base and source == f.parent and dest.name.lower() in (f.stem.lower(), f.name.lower()):
            raise SortError(f"{f.name} in a folder named {dest.name} would be taken for its own folder, "
                            "not a submenu: pick another")
        for src, rel, shared in units:
            plan.setdefault(_key(src), [src, dest / rel, "copy" if shared else "move", source])
    whole = [s for s, *_ in plan.values() if s.is_dir()]
    plan = {k: v for k, v in plan.items()                              # one inside a folder that moves whole goes with it
            if not any(_key(d) != k and _within(v[0], d) for d in whole)}
    _check_loaded([s for s, _, how, _ in plan.values() if how == "move"], kind, loaded)
    taken = {}
    for key, (src, dst, how, _) in plan.items():
        if _key(dst) in taken and taken[_key(dst)] != key:
            raise SortError(f"two of them would be {dst.name} in {dest.name or kind}: move them one at a time")
        taken[_key(dst)] = key
        if dst.exists():
            if src.is_file() and dst.is_file() and src.suffix.lower() not in (".fs", ".vs") \
                    and not _plugin_like(src, kind) and filecmp.cmp(src, dst, shallow=False):
                plan[key][2] = "keep" if how == "copy" else "drop"     # an image, the same there already
                continue
            raise SortError(f"there is a {dst.name} in {dst.parent} already: nothing was moved")
    moved, done, made = {}, [], []
    try:
        for src, dst, how, _ in plan.values():
            if how in ("keep", "drop"):
                continue
            made += [d for d in reversed(dst.parents) if not d.exists()]
            dst.parent.mkdir(parents=True, exist_ok=True)
            if how == "copy":
                shutil.copy2(src, dst)
                done.append((None, dst))
            else:
                inside = [(q, dst / q.relative_to(src)) for q in _tree(src)]
                shutil.move(str(src), str(dst))
                done.append((src, dst))
                moved.update({str(a): str(b) for a, b in inside})
    except OSError:
        for src, dst in reversed(done):                                # put back what moved
            try:
                if src is None:
                    os.remove(dst)
                else:
                    shutil.move(str(dst), str(src))
            except OSError:
                pass
        for d in reversed(made):                                       # and the folders it made
            try:
                d.rmdir()
            except OSError:
                pass
        raise
    for src, _, how, top in plan.values():                             # last: nothing to put back after
        try:
            if how == "drop":
                os.remove(src)
            if how in ("move", "drop"):                                # a companion's folder it leaves empty (img/) goes
                for d in src.parents:
                    if _key(d) == _key(top) or not _within(d, top) or any(d.iterdir()):
                        break
                    d.rmdir()
        except OSError:
            pass
    return {"moved": moved}


# --------------------------------------------------------------------------------- folders
def _existing(settings, kind, parts):
    if not parts:
        raise SortError(f"that is {kind}'s own folder: pick one in it")
    d = _folder(settings, kind, list(parts))
    if not d.is_dir():
        raise SortError(f"there is no folder {' / '.join(parts)} in {kind}")
    return d


def new_folder(settings, kind, parts):
    """Make the folder `parts` ([names]) in kind's folder, and those above it. Returns its path.
    SortError for one there already or a bad name."""
    if not parts:
        raise SortError("the folder needs a name")
    d = _folder(settings, kind, list(parts))
    if d.exists():
        raise SortError(f"there is a folder {' / '.join(parts)} in {kind} already")
    d.mkdir(parents=True)
    return d


def rename_folder(settings, kind, parts, name, loaded=_never):
    """Rename the folder `parts` in kind's folder to `name` (its submenu with it). Returns
    {"moved": {old path: new path}} for everything in it. SortError for a name taken, a shader's
    own folder, or one holding a loaded plugin."""
    d = _existing(settings, kind, parts)
    name = check_name(name)
    target = d.parent / name
    if name == d.name:
        return {"moved": {}}
    case_only = name.lower() == d.name.lower()
    if not case_only and any(c.name.lower() == name.lower() for c in d.parent.iterdir()):
        raise SortError(f"there is a {name} beside it already")
    if any(_plugin_like(c, kind) and name.lower() in (c.stem.lower(), c.name.lower()) for c in d.iterdir()):
        raise SortError(f"{name} would be taken for the folder of the {name} in it, not a submenu: pick another name")
    _check_loaded([d], kind, loaded)
    moved = {str(q): str(target / q.relative_to(d)) for q in _tree(d)}
    if case_only:                                                      # a case-blind disk: by way of another name
        step, n = d.with_name(d.name + ".renaming"), 1
        while step.exists():
            n += 1
            step = d.with_name(f"{d.name}.renaming{n}")
        d.rename(step)
        try:
            step.rename(target)
        except OSError:
            step.rename(d)
            raise
    else:
        d.rename(target)
    return {"moved": moved}


def remove_folder(settings, kind, parts):
    """Remove the folder `parts` in kind's folder, and the empty folders in it. SortError for one
    that holds any file but what the system puts there (JUNK: those go too)."""
    d = _existing(settings, kind, parts)
    found = [p for p in d.rglob("*") if p.is_file()]
    if any(p.name.lower() not in JUNK for p in found):
        raise SortError(f"{' / '.join(parts)} isn't empty: move what is in it out first")
    for p in found:
        p.unlink()
    for sub in sorted((p for p in d.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
        sub.rmdir()
    d.rmdir()


def _scan(folder, kind, parts, out):
    """Add the submenu folders in `folder` to `out`; returns (whether a shader is below, whether
    any file is)."""
    shaders = files = False
    try:
        children = sorted(folder.iterdir(), key=lambda p: p.name.lower())
    except OSError:
        return False, True
    for c in children:
        if c.name.lower() in JUNK or c.name.startswith(".") and c.is_dir():
            continue
        if _plugin_like(c, kind):
            shaders = files = True
        elif c.is_dir():
            if _own(c, kind):
                shaders = files = True
                continue
            at = len(out)
            out.append(parts + [c.name])
            s, f = _scan(c, kind, parts + [c.name], out)
            if f and not s:                                            # images only (MilkDrop's textures)
                del out[at:]
            shaders, files = shaders or s, files or f
        else:
            files = True
    return shaders, files


def folders(settings):
    """{kind: [[names], ...]}: the folders in each kind's folder that are submenus (holding one of
    its shaders somewhere below), and the empty ones (made to move some into), parents first."""
    out = {}
    for kind, d in shader_folders.folders(settings).items():
        found = []
        if d.is_dir():
            _scan(d, kind, [], found)
        out[kind] = found
    return out
