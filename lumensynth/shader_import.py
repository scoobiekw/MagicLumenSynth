"""Setting up the Shaders folder (shader_folders.py, docs/adr/0005) and File > Import shaders.

prepare() makes each kind's folder and moves the host's old ones in (Shaders/*.fs and *.json,
FFGL Plugins, and plugin files picked by hand). The host reads nothing elsewhere: File > Import
shaders (scan, bring_in) offers what is in the usual other places (the standard ISF folders,
Resolume's Extra Effects, the Downloads folder) and copies what the user picks in, each into a
subfolder named after where it came from (Shaders/FFGL/Resolume Arena, Shaders/ISF/Downloads).
Nothing is moved or changed where it was found; a file already in is left as it is.
"""
import json
import logging
import os
import shutil
import sys
from pathlib import Path

from . import ffgl_sources, shader_folders, shader_sources

log = logging.getLogger("lumensynth.shaders")

OLD_PLUGINS = "FFGL Plugins"        # the settings folder's plugins folder before this layout
DOWNLOADS_DEPTH = 3                 # how deep the Downloads folder is searched
LARGEST = 8 << 20                   # bytes: a shader file bigger than this in Downloads isn't one


# ------------------------------------------------------------------------------ the layout
def _move(src, dst):
    """Move the file `src` to `dst`, unless there is one there already (logged). Whether it moved."""
    if dst.exists():
        log.warning("left %s where it is: there is a %s already", src, dst)
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return True


def _prune(folder):
    """Remove the empty folders in `folder` and it, if empty."""
    for d in sorted((p for p in folder.rglob("*") if p.is_dir()), key=lambda p: -len(p.parts)):
        try:
            d.rmdir()
        except OSError:
            pass
    try:
        folder.rmdir()
    except OSError:
        pass


def prepare(settings):
    """Make each kind's folder under the settings folder `settings`, first moving the old layout
    in (see the module docstring). Anything left loose in Shaders (not in a kind's folder) is
    sorted in too: a .json to Shadertoy, the rest (an ISF shader and what sits beside it) to ISF."""
    settings = Path(settings)
    root, where = settings / shader_folders.ROOT, shader_folders.folders(settings)
    try:
        if root.is_dir():
            for child in list(root.iterdir()):
                if child.name.lower() in {k.lower() for k in (*shader_folders.KINDS, *shader_folders.PLANNED)}:
                    continue
                files = [child] if child.is_file() else [p for p in child.rglob("*") if p.is_file()]
                for f in files:
                    k = "Shadertoy" if f.suffix.lower() == ".json" else "ISF"
                    _move(f, where[k] / f.relative_to(root))
                if child.is_dir():
                    _prune(child)
        _adopt_plugins(settings, where["FFGL"])
        for d in where.values():
            d.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        log.warning("the Shaders folder can't be set up: %s", e)


def _adopt_plugins(settings, ffgl_root):
    """Move the old FFGL Plugins folder into Shaders/FFGL and copy in the files once picked by
    hand, carrying what the FFGL cache knows of each (so one marked bad stays bad)."""
    cache_path = settings / ffgl_sources.CACHE_FILE
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    except (OSError, ValueError):
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    cache = raw.get("cache") if isinstance(raw.get("cache"), dict) else {}
    picked = [p for p in raw.get("picked", []) if isinstance(p, str)]
    moved = {}
    old = settings / OLD_PLUGINS
    if old.is_dir():
        for f in sorted(p for p in old.rglob("*") if p.is_file()):
            dst = ffgl_root / f.relative_to(old)
            if _move(f, dst):
                moved[str(f)] = str(dst)
        _prune(old)
    for p in picked:
        src = Path(p)
        dst = ffgl_root / src.name
        if not src.exists():
            continue
        if dst.exists():
            log.warning("the FFGL plugin %s picked by hand wasn't copied in: there is a %s already", src, dst)
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        (shutil.copytree if src.is_dir() else shutil.copy2)(str(src), str(dst))
        moved[p] = str(dst)
    if not moved and not picked:
        return
    for a, b in moved.items():
        if a in cache:
            cache[b] = cache.pop(a) if a not in picked else dict(cache[a])
    raw = {**raw, "cache": cache}
    raw.pop("picked", None)
    tmp = cache_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(raw, indent=1), encoding="utf-8")
    os.replace(tmp, cache_path)


# ------------------------------------------------------------------------- Import shaders
def downloads_folder():
    """The user's Downloads folder (Windows: its known folder, as it may be moved), or None."""
    if sys.platform == "win32":
        found = ffgl_sources.known_folder((0x374DE290, 0x123F, 0x4565, (0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B)))
        if found:
            return found
    d = Path.home() / "Downloads"
    return d if d.is_dir() else None


def places():
    """The other places shaders and plugins are often found: [(kind, name, folder, everything)],
    name the subfolder they are copied into, everything whether the folder's whole tree is copied
    (a folder made for them) or only the shaders and plugins in it, and what they read (Downloads)."""
    out = []
    for n, d in enumerate(shader_sources.standard_dirs()):
        out.append(("ISF", "ISF" if n == 0 else f"ISF {n + 1}", d, True))
    out += [("FFGL", app, d, True) for app, d in zip(ffgl_sources.RESOLUME_APPS, ffgl_sources.resolume_dirs())]
    down = downloads_folder()
    if down is not None:
        out += [(k, "Downloads", down, False) for k in shader_folders.KINDS]
    return out


def place_id(k, name, folder):
    """A place's id (scan, bring_in): the same however the places are listed."""
    return f"{k}|{name}|{folder}"


def _is_shader(path, k):
    """Whether a file in Downloads is a shader or plugin of kind `k`, read without running it."""
    try:
        if k == "FFGL":
            return _holds(path, b"plugMain")                                 # its export, by name
        if path.stat().st_size > LARGEST:
            return False
        text = path.read_text(encoding="utf-8", errors="replace")
        if k == "ISF":
            return shader_sources.isf_header(text) is not None
        data = json.loads(text)
        data = data[0] if isinstance(data, list) and data else data
        data = data.get("Shader", data) if isinstance(data, dict) else data
        return isinstance(data, dict) and (isinstance(data.get("renderpass"), list)
                                           or isinstance(data.get("shadertoy_tabs"), dict))
    except (OSError, ValueError):
        return False


def _holds(path, needle, chunk=1 << 20):
    """Whether the file at `path` holds the bytes `needle`, read a chunk at a time."""
    with open(path, "rb") as f:
        tail = b""
        while block := f.read(chunk):
            if needle in tail + block:
                return True
            tail = block[-len(needle):]
    return False


def _walk(folder, depth):
    """The files under `folder`, `depth` folders deep at most (None: all)."""
    todo = [(Path(folder), 0)]
    while todo:
        d, n = todo.pop()
        try:
            children = sorted(d.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for p in children:
            if p.is_dir() and not p.name.startswith(".") and (depth is None or n < depth):
                todo.append((p, n + 1))
            elif p.is_file():
                yield p


def _files(k, folder, everything, walked=None):
    """The files a place offers: [(the file, what goes with it)], paths relative to the folder.
    walked: {(folder, depth): its files}, kept across calls so a folder is walked once."""
    ext = shader_folders.EXTENSIONS[k]
    out = []
    depth = None if everything else DOWNLOADS_DEPTH
    walked = {} if walked is None else walked
    if (folder, depth) not in walked:
        walked[(folder, depth)] = list(_walk(folder, depth))
    for p in walked[(folder, depth)]:
        if p.suffix.lower() not in ext or (not everything and not _is_shader(p, k)):
            continue
        rel, extra = p.relative_to(folder), []
        if k == "ISF":
            text = p.read_text(encoding="utf-8", errors="replace")
            extra = [rel.with_suffix(".vs")] + [rel.parent / i for i in shader_sources.imported_paths(text)]
            extra = [e for e in extra if not e.is_absolute() and not e.anchor and ".." not in e.parts
                     and (folder / e).is_file()]
        out.append((rel, extra))
    return out


def scan(settings):
    """File > Import shaders: what each place (places) has to bring in, for those that hold any:
    [{"id", "kind", "name", "folder", "files": [names], "new": how many aren't in yet, "into"}]."""
    where, out, walked = shader_folders.folders(settings), [], {}
    for k, name, folder, everything in places():
        if folder is None or not Path(folder).is_dir():
            continue
        files = _files(k, Path(folder), everything, walked)
        if not files:
            continue
        into = where[k] / name
        out.append({"id": place_id(k, name, folder), "kind": k, "name": name, "folder": str(folder), "into": str(into),
                    "files": [str(rel) for rel, _ in files],
                    "new": sum(not (into / rel).exists() for rel, _ in files)})
    return out


def bring_in(settings, ids):
    """Copy the shaders and plugins of the places `ids` (scan's) into the kinds' folders, each into
    a subfolder named after its place (a whole folder made for them as it is, with everything
    in it; from Downloads, each shader with its .vs and images). A file already there is left as
    it is. Returns how many files were copied."""
    where, copied, walked = shader_folders.folders(settings), 0, {}
    for k, name, folder, everything in places():
        if place_id(k, name, folder) not in ids or folder is None or not Path(folder).is_dir():
            continue
        folder, into = Path(folder), where[k] / name
        if everything:
            files = [p.relative_to(folder) for p in _walk(folder, None)]
        else:
            files = [f for rel, extra in _files(k, folder, False, walked) for f in (rel, *extra)]
        for rel in files:
            dst = into / rel
            if dst.exists():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(folder / rel, dst)
            copied += 1
    return copied
