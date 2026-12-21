"""Setting up the Shaders folder (shader_folders.py, docs/adr/0005) and File > Scan and Import.

prepare() makes each kind's folder and moves the host's old ones in (Shaders/*.fs and *.json,
FFGL Plugins, and plugin files picked by hand). relocate() sets the Shaders folder somewhere else
(File > Settings, scoobiekw/MagicLumenSynth#266), moving what the kinds' folders hold there or not. The host reads nothing elsewhere (but the
folders of FFGL plugins added by hand: ffgl_sources): File > Scan and Import (scan, bring_in) offers what is in the usual other places (the standard ISF folders,
Resolume's Extra Effects, NestDrop's, Winamp's and projectM's MilkDrop presets, with the
textures folder beside them, the Downloads folder, and the folders the user added to look in:
settings.read_folders "import", scoobiekw/MagicLumenSynth#263) and copies what the user picks in, each into a
subfolder named after where it came from (Shaders/FFGL/Resolume Arena, Shaders/ISF/Downloads).
In Downloads, zips are looked into too, if they pass a reality check (not too big, not too many
files, no zip bomb); what they hold is copied into a folder named after each zip.
Nothing is moved or changed where it was found; a file already in is left as it is.
"""
import contextlib
import json
import logging
import os
import shutil
import sys
import zipfile
from pathlib import Path
from pathlib import PurePosixPath

from . import ffgl_sources
from . import milkdrop_sources
from . import shader_folders
from . import shader_sources
from .settings import read_folders
from .settings import write_shaders_folder

log = logging.getLogger("lumensynth.shaders")

OLD_PLUGINS = "FFGL Plugins"        # the settings folder's plugins folder before this layout
DOWNLOADS_DEPTH = 3                 # how deep the Downloads folder is searched
LARGEST = 8 << 20                   # bytes: a shader file bigger than this in Downloads isn't one
ZIP_LARGEST = 100 << 20             # bytes: a zip in Downloads bigger than this isn't opened
ZIP_ENTRIES = 2000                  # a zip with more files than this isn't looked through
ZIP_UNPACKED = 512 << 20            # bytes: nor one that unpacks to more than this
ZIP_MEMBER_LARGEST = 64 << 20       # bytes: a file in a zip bigger than this isn't read
ZIP_RATIO = 200                     # a file packed smaller than 1/this of its size isn't (a zip bomb)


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


def _loose_kind(path):
    """The kind's folder a file left loose in Shaders belongs in: a .json is Shadertoy's, a .milk
    or .milk2 MilkDrop's, the rest (an ISF shader and what sits beside it) ISF's."""
    suffix = path.suffix.lower()
    if suffix == ".json":
        return "Shadertoy"
    return "MilkDrop" if suffix in shader_folders.EXTENSIONS["MilkDrop"] else "ISF"


def prepare(settings):
    """Make each kind's folder in the Shaders folder of the settings folder `settings`
    (shader_folders.root), first moving the old layout in (see the module docstring). Anything
    left loose in the settings folder's Shaders (not in a kind's folder) is sorted in too
    (_loose_kind), but for its marks (shader_folders.MARKS); a folder named after NestDrop (OLD_NAMES), once offered as a kind to come, goes
    into MilkDrop's whole. A Shaders folder set elsewhere is the performer's: nothing loose in it is
    touched."""
    settings = Path(settings)
    root, where = shader_folders.root(settings), shader_folders.folders(settings)
    try:
        if root == shader_folders.default_root(settings) and root.is_dir():
            for child in list(root.iterdir()):
                if child.name.lower() in {k.lower() for k in (*shader_folders.KINDS, *shader_folders.PLANNED)}:
                    continue
                if child.name.lower() in (shader_folders.MARKS, shader_folders.MARKS + ".part"):
                    continue                # the marks (#473), not a Shadertoy export
                old_kind = "MilkDrop" if child.name.lower() in {n.lower() for n in shader_folders.OLD_NAMES} else None
                files = [child] if child.is_file() else [p for p in child.rglob("*") if p.is_file()]
                for f in files:
                    k = old_kind or _loose_kind(f)
                    _move(f, where[k] / f.relative_to(root))
                if child.is_dir():
                    _prune(child)
        _adopt_plugins(settings, where["FFGL"])
        for d in where.values():
            d.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        log.warning("the Shaders folder can't be set up: %s", e)


def _same(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _inside(a, b):
    """Whether the folder `a` is inside the folder `b` (not b itself)."""
    return any(_same(p, b) for p in Path(os.path.abspath(a)).parents)


def relocate(settings, new, move=True):
    """Set the Shaders folder of the settings folder `settings` to `new` (settings.write_shaders_folder;
    "" or the default, shader_folders.default_root: the default again), making each kind's folder
    in it. move: what the old one's kinds' folders hold is moved into the new one's, each file to
    the same place under its kind (a file already there, or one that can't be moved, as a plugin
    in use, is left where it was); else the old one is left as it is and the new one starts with
    what it holds. The marks (shader_folders.MARKS: Hidden and Favourite, #473) go with a move,
    joined with any the new one has; without one each folder keeps its own. The setting is kept before anything moves, so a move cut short leaves each file
    where the setting finds it or where it was. Returns {"root": the new one, "moved": {old path:
    new path}, "left": [paths]}. Raises ValueError for a folder that is a file, or inside the old
    one, or one File > Scan and Import looks in (or holding one: its copies would be found again by
    the next look), or OSError if it can't be made."""
    settings = Path(settings)
    old = shader_folders.root(settings)
    text = str(new or "").strip().strip('"')
    default = shader_folders.default_root(settings)
    new = Path(os.path.abspath(text)) if text and not _same(text, default) else default    # the default as folders() gives it
    out = {"root": str(new), "moved": {}, "left": []}
    if _same(new, old):
        return out
    if new.exists() and not new.is_dir():
        raise ValueError(f"{new} is a file, not a folder")
    if _inside(new, old):
        raise ValueError(f"{new} is inside the Shaders folder it would move from ({old}): pick a folder outside it")
    for looked in [Path(f) for f in read_folders(settings, "import")] + [p[2] for p in places()]:
        if _same(new, looked) or _inside(new, looked) or _inside(looked, new):
            raise ValueError(f"File > Scan and Import looks in {looked}: pick a Shaders folder outside it, "
                             "and not holding it, or its copies would be found again")
    for k in shader_folders.KINDS:
        (new / k).mkdir(parents=True, exist_ok=True)
    write_shaders_folder(settings, None if new == default else new)
    if move:
        for k in shader_folders.KINDS:
            src = old / k
            if not src.is_dir():
                continue
            for f in sorted(p for p in src.rglob("*") if p.is_file()):
                dst = new / k / f.relative_to(src)
                there = dst.exists()
                try:
                    if _move(f, dst):
                        out["moved"][str(f)] = str(dst)
                        continue
                except OSError as e:
                    log.warning("left %s where it is: %s", f, e)
                    if not there and dst.exists() and f.exists():    # copied to another drive, not deleted (in use)
                        try:
                            dst.unlink()
                        except OSError:
                            pass
                out["left"].append(str(f))
            _prune(src)
        _carry_marks(old, new)
    return out


def _carry_marks(old, new):
    """Move the Shaders folder `old`'s marks (library.json) to `new`, each list joined with what
    new's has, so nothing marked in either is lost. A damaged one (in either) is left as it is."""
    if not (old / shader_folders.MARKS).is_file():
        return
    with shader_folders.WRITING:
        moving, raw = shader_folders.read_marks_file(old), shader_folders.read_marks_file(new)
        if moving is None or raw is None:
            log.warning("left the marks in %s: %s or %s isn't readable", old, old / shader_folders.MARKS, new / shader_folders.MARKS)
            return
        for key in ("hidden", "favourites"):
            raw[key] = sorted({*(i for i in (raw.get(key) if isinstance(raw.get(key), list) else []) if isinstance(i, str)),
                               *(i for i in (moving.get(key) if isinstance(moving.get(key), list) else []) if isinstance(i, str))})
        for key, value in moving.items():
            raw.setdefault(key, value)
        try:
            shader_folders.write_marks(new, raw)
            (old / shader_folders.MARKS).unlink()
        except OSError as e:
            log.warning("left the marks in %s: %s", old, e)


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


# ------------------------------------------------------------------------ Scan and Import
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
    out += [("MilkDrop", name, d, True) for name, d in milkdrop_sources.standard_dirs()]
    down = downloads_folder()
    if down is not None:
        out += [(k, "Downloads", down, False) for k in shader_folders.KINDS]
    return out


def added_places(settings, usual=()):
    """The places (as places gives them) of the folders added by hand to look in (settings.read_folders
    "import"): each read as Downloads is, its shaders and plugins only, and named after the folder,
    with a number after it where another place (of `usual`, or added before it) has that name, so
    each is copied into a folder of its own."""
    out, taken = [], {name.lower() for _, name, _, _ in usual}
    for f in read_folders(settings, "import"):
        base = Path(f).name or str(f).strip("\\/:") or "Folder"       # a drive's root: its letter
        name, n = base, 1
        while name.lower() in taken:
            n += 1
            name = f"{base} {n}"
        taken.add(name.lower())
        out += [(k, name, Path(f), False) for k in shader_folders.KINDS]
    return out


def _all_places(settings):
    usual = places()
    return usual + added_places(settings, usual)


def place_id(k, name, folder):
    """A place's id (scan, bring_in): the same however the places are listed."""
    return f"{k}|{name}|{folder}"


def _looks_like(k, data):
    """Whether the bytes `data` (a whole file) are a shader or plugin of kind `k`, read without
    running anything: an ISF header, a Shadertoy export or pasted tabs, a DLL exporting plugMain."""
    if k == "FFGL":
        return b"plugMain" in data
    if len(data) > LARGEST:
        return False
    if k == "MilkDrop":
        return milkdrop_sources.looks_like(data)
    text = data.decode("utf-8", errors="replace")
    if k == "ISF":
        return shader_sources.isf_header(text) is not None
    try:
        parsed = json.loads(text)
    except ValueError:
        return False
    parsed = parsed[0] if isinstance(parsed, list) and parsed else parsed
    parsed = parsed.get("Shader", parsed) if isinstance(parsed, dict) else parsed
    return isinstance(parsed, dict) and (isinstance(parsed.get("renderpass"), list)
                                         or isinstance(parsed.get("shadertoy_tabs"), dict))


def _is_shader(path, k):
    """Whether a file in Downloads is a shader or plugin of kind `k` (_looks_like)."""
    try:
        if k == "FFGL":
            return ffgl_sources.holds(path, b"plugMain")                     # read a chunk at a time
        if path.stat().st_size > LARGEST:
            return False
        return _looks_like(k, path.read_bytes())
    except OSError:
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


def _safe(rel):
    """Whether a relative path (a shader's IMPORTED image, a zip member) stays where it is put."""
    rel = PurePosixPath(str(rel).replace("\\", "/"))
    return bool(rel.parts) and not rel.is_absolute() and ".." not in rel.parts and ":" not in str(rel)


def _zip_members(zip_path):
    """The members of a zip in Downloads worth looking at: {name: ZipInfo}, or {} for a zip that
    fails the reality check (ZIP_LARGEST, ZIP_ENTRIES, ZIP_UNPACKED, or one that won't open).
    Encrypted members, unsafe names, folders and macOS's __MACOSX copies are left out."""
    try:
        if zip_path.stat().st_size > ZIP_LARGEST:
            log.info("passed over %s: bigger than %d MB", zip_path, ZIP_LARGEST >> 20)
            return {}
        with zipfile.ZipFile(zip_path) as z:
            infos = z.infolist()
    except (OSError, zipfile.BadZipFile, ValueError, NotImplementedError) as e:
        log.info("passed over %s: %s", zip_path, e)
        return {}
    if len(infos) > ZIP_ENTRIES or sum(i.file_size for i in infos) > ZIP_UNPACKED:
        log.info("passed over %s: too many or too big files inside", zip_path)
        return {}
    return {i.filename: i for i in infos if not i.is_dir() and not i.flag_bits & 0x1 and _safe(i.filename)
            and not i.filename.startswith("__MACOSX/")
            and i.file_size <= ZIP_MEMBER_LARGEST and i.file_size <= max(i.compress_size, 1) * ZIP_RATIO}


def _zip_files(folder, zip_path):
    """The shaders and plugins in a zip in Downloads, {kind: as _files}, each copied from the zip
    into a folder named after it (Pack.zip's x.fs: Pack/x.fs)."""
    members = _zip_members(zip_path)
    if not members:
        return {}
    base = zip_path.relative_to(folder).with_suffix("")
    found = {}
    try:
        with zipfile.ZipFile(zip_path) as z:
            for name in sorted(members):
                k = next((k for k, ext in shader_folders.EXTENSIONS.items()
                          if PurePosixPath(name).suffix.lower() in ext), None)
                if k is None:
                    continue
                if k != "FFGL" and members[name].file_size > LARGEST:
                    continue
                data = z.read(name)
                if not _looks_like(k, data):
                    continue
                copies = [(base / name, (zip_path, name))]
                if k == "ISF":
                    member = PurePosixPath(name)
                    text = data.decode("utf-8", errors="replace")
                    for e in [member.with_suffix(".vs").name, *shader_sources.imported_paths(text)]:
                        if _safe(e):
                            other = str(member.parent / PurePosixPath(e.replace("\\", "/")))
                            if other in members:
                                copies.append((base / other, (zip_path, other)))
                found.setdefault(k, []).append((base / name, copies))
    except (OSError, zipfile.BadZipFile, ValueError, NotImplementedError, RuntimeError) as e:
        log.info("passed over %s: %s", zip_path, e)
        return {}
    return found


def _files(k, folder, everything, walked=None):
    """The files a place offers: [(its name, [(where it goes, where it comes from), ...])], names
    and where they go relative to the place's folder and its folder in Shaders; the first of each
    is the shader or plugin itself, then what goes with it (an ISF shader's .vs and images). From
    Downloads, a shader may come from a zip (_zip_files): its source is then (the zip, its member).
    walked: {(folder, depth): its files, ("zip", zip): what it holds}, kept across calls so a
    folder is walked, and a zip read, once."""
    ext = shader_folders.EXTENSIONS[k]
    out, seen = [], set()
    depth = None if everything else DOWNLOADS_DEPTH
    walked = {} if walked is None else walked
    if (folder, depth) not in walked:
        walked[(folder, depth)] = list(_walk(folder, depth))
    for p in walked[(folder, depth)]:
        if not everything and p.suffix.lower() == ".zip":
            if ("zip", p) not in walked:                        # read once for every kind
                walked[("zip", p)] = _zip_files(folder, p)
            found = walked[("zip", p)].get(k, [])
        elif p.suffix.lower() not in ext or (not everything and not _is_shader(p, k)):
            continue
        else:
            rel, copies = p.relative_to(folder), [(p.relative_to(folder), p)]
            if k == "ISF":
                try:
                    text = p.read_text(encoding="utf-8", errors="replace")
                except OSError:                         # unreadable (online-only): bring_in skips it
                    text = ""
                for e in [rel.with_suffix(".vs")] + [rel.parent / i for i in shader_sources.imported_paths(text)]:
                    if _safe(e) and (folder / e).is_file():
                        copies.append((e, folder / e))
            found = [(rel, copies)]
        for rel, copies in found:
            if str(rel).lower() not in seen:                    # Pack.zip and Pack unzipped: once
                seen.add(str(rel).lower())
                out.append((rel, copies))
    return out


def scan(settings):
    """File > Scan and Import: what each place (places) has to bring in, for those that hold any:
    [{"id", "kind", "name", "folder", "files": [names], "new": how many aren't in yet, "into"}]."""
    where, out, walked = shader_folders.folders(settings), [], {}
    for k, name, folder, everything in _all_places(settings):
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


class Unreadable(OSError):
    """A file to bring in that can't be read where it is (_copy_in): an online-only file whose
    cloud provider (OneDrive) isn't running, a file another program has locked."""


CHUNK = 1 << 20                     # bytes read at a time when a file is copied in


def _copy_in(src, dst):
    """Copy `src` (a path, or (a zip, its member)) to `dst`, making its folder. Raises Unreadable
    if `src` can't be read, leaving nothing at `dst`; any other OSError (writing `dst`) as it is."""
    with contextlib.ExitStack() as stack:
        try:
            if isinstance(src, tuple):
                f = stack.enter_context(stack.enter_context(zipfile.ZipFile(src[0])).open(src[1]))
            else:
                f = stack.enter_context(open(src, "rb"))
            chunk = f.read(CHUNK)                   # an online-only file fails here, not at open
        except (OSError, zipfile.BadZipFile, KeyError) as e:
            raise Unreadable(str(e)) from e
        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(dst, "wb") as out:
                while chunk:
                    out.write(chunk)
                    try:
                        chunk = f.read(CHUNK)
                    except (OSError, zipfile.BadZipFile) as e:
                        raise Unreadable(str(e)) from e
        except BaseException:                       # no half-copied file left behind
            dst.unlink(missing_ok=True)
            raise
    if not isinstance(src, tuple):
        try:
            shutil.copystat(src, dst)
        except OSError:
            pass


def skipped_message(skipped):
    """Why the files `skipped` (bring_in's: [(the file, the OSError)]) weren't copied in, for the
    user: how many, an example, and what to do if OneDrive is the cause."""
    n, (src, e) = len(skipped), skipped[0]
    name = f"{src[0]} ({src[1]})" if isinstance(src, tuple) else str(src)
    what = f"{n} file{'' if n == 1 else 's'} couldn't be read, so {'it was' if n == 1 else 'they were'} skipped"
    why = f" (such as {name}: {e.__cause__ or e})"
    cloud = any("onedrive" in str(s[0] if isinstance(s, tuple) else s).lower()
                or getattr(err.__cause__, "winerror", None) == 362 for s, err in skipped)
    hint = (". Online-only files in OneDrive can't be copied while OneDrive isn't running: start OneDrive,"
            " or make the folder available offline, then import again." if cloud else ".")
    return what + why + hint


def bring_in(settings, ids, kept=None, skipped=None):
    """Copy the shaders and plugins of the places `ids` (scan's) into the kinds' folders, each into
    a subfolder named after its place (a whole folder made for them as it is, with everything
    in it; from Downloads, each shader with its .vs and images). A file already there is left as
    it is. Returns how many files were copied; the paths they were copied to are added to the
    list `kept`, if given (Host.import_shaders: the last import). A file that can't be read where
    it is (Unreadable: an online-only file in OneDrive while OneDrive isn't running) is skipped and
    added, with why, to the list `skipped` as (the file, the error), if given, else raised; one
    that can't be written into the Shaders folder raises OSError."""
    where, copied, walked = shader_folders.folders(settings), 0, {}
    for k, name, folder, everything in _all_places(settings):
        if place_id(k, name, folder) not in ids or folder is None or not Path(folder).is_dir():
            continue
        folder, into = Path(folder), where[k] / name
        if everything:
            copies = [(p.relative_to(folder), p) for p in _walk(folder, None)]
            textures = milkdrop_sources.textures_beside(folder) if k == "MilkDrop" else None
            if textures is not None:                            # the images MilkDrop's shaders read
                copies += [(Path("textures") / p.relative_to(textures), p) for p in _walk(textures, None)]
        else:
            copies = [c for _, cs in _files(k, folder, False, walked) for c in cs]
        for rel, src in copies:
            dst = into / rel
            if dst.exists():
                continue
            try:
                _copy_in(src, dst)
            except Unreadable as e:
                if skipped is None:
                    raise
                log.info("skipped %s: %s", src, e)
                skipped.append((src, e))
                continue
            copied += 1
            if kept is not None:
                kept.append(dst)
    return copied
