"""FFGL plugins as modules (scoobiekw/MagicLumenSynth#175): finding them, and their manifests,
built from what each plugin reports (ffgl.py); ffgl_host.py runs them.

Where plugins are found (Plugins.dirs): the Shaders folder's FFGL (shader_folders.py,
docs/adr/0005), subfolders included: each is a submenu of the add menu's Shaders > FFGL, then
the folders added by hand in File > FFGL plugins (kept in settings: settings.read_folders), read
where they are, each a root of that tree too (scoobiekw/MagicLumenSynth#263). A plugin file
picked by hand is copied in. Resolume's Extra Effects folders (for Arena and Avenue,
under the Documents folder Windows gives: its known folder, as it is often redirected to
OneDrive) are offered by File > Scan and Import, not read where they are.

Reading a plugin's info means loading its DLL into this process, so the scan:
  - keeps a cache (ffgl.json in the settings folder) of what each file reported, keyed by its
    path, size and modified time, and loads a DLL only when it is new or has changed;
  - writes down which file it is about to load (ffgl_loading.txt) before loading it, and clears
    that after. A host that died there finds the note on its next start, and marks that file
    bad: it is skipped until the page asks to try it again (Plugins.retry). The host writes the
    same note while an instance of a plugin starts and draws its first frames (ffgl_host.py), so
    a plugin that kills the host as it starts is skipped too, and a patch using it opens with a
    placeholder instead of crashing every start (scoobiekw/MagicLumenSynth#182). Its note also
    names the plugin's module and the patch instance (one per line after the path), so that
    placeholder says the plugin crashed the host last time, in which instance, and Reload there
    tries the file again (Plugins.crash, Host.reload_plugin: scoobiekw/MagicLumenSynth#210).

A plugin's module:
  id         ffgl_<its 4-character unique id, lowercase, other characters as _>
  version    <major>.<minor>.0, from the plugin's version
  name       the plugin's name
  inputs     source: none; effect: input (the main input; an Effect, with Mix); mixer:
             input1 .. input<n>, n the plugin's maximum input count; then an audio input for
             each FFT buffer (FF_USAGE_FFT), named "<its name> (Spectrum)" (fft_ports)
  outputs    picture
  about      the plugin's description and about text, its file, and what the host can't give
             it yet (file parameters, other buffers). The host never enforces a plugin's licence.
Its parameters map through declared_inputs.py (PARAMETERS below for each FFGL type). An id is
the plugin's parameter name (a colour's: its first component's, less "red" or "hue") with each character that can't be in a GLSL identifier made _
(runs of _ made one; "Color green" is Color_green), case kept; one that would be a reserved
word or taken (ignoring case) gets _ or a number after it, so ids are stable across loads.

A patch keeps, for each FFGL module it uses, the plugin's name, file name, type and input count
(hint). An instance of a plugin that isn't installed is a placeholder (placeholder): it keeps
its wires and saved values, passes its main input through and says "<name> (FFGL) not found",
or "<name> (FFGL) crashed the host" for a plugin marked bad as it started (above).
"""
import colorsys
import contextlib
import ctypes
import json
import logging
import os
import re
import shutil
import sys
from dataclasses import dataclass
from dataclasses import replace
from pathlib import Path

from . import ffgl
from . import settings
from . import shader_folders
from .declared_inputs import DeclaredInput
from .declared_inputs import to_graph
from .ffgl import CRASHED
from .ffgl import NOT_FOUND
from .ffgl import Missing
from .ffgl import strip_component
from .manifest import GLSL_RESERVED
from .manifest import MIX
from .manifest import Manifest
from .manifest import Port
from .shader_host import RESULT

log = logging.getLogger("lumensynth.ffgl")

CACHE_FILE = "ffgl.json"                # in the settings folder
LOADING_FILE = "ffgl_loading.txt"       # in the settings folder, while a plugin loads
RESOLUME_APPS = ("Resolume Arena", "Resolume Avenue")
EXTENSIONS = (".dll",) if sys.platform == "win32" else (".bundle",)
OUTPUT = Port("picture", "picture", "Picture")
SERVICE = "ffgl"
PREFIX = "ffgl_"
GROUP = "Parameters"


@dataclass(frozen=True)
class Send:
    """How one module input reaches the plugin: kind (a declared_inputs kind, or "xy" for a
    lone position), the module's parameter ids, the FFGL parameter indices, and an option's
    element values (in its choices' order)."""
    kind: str
    params: tuple
    indices: tuple
    values: tuple = ()


@dataclass(frozen=True)
class Plugin:
    """What a plugin module runs (Manifest.plugin): its file's info, and how its parameters are sent."""
    info: object                # ffgl.PluginInfo
    sends: tuple                # Send


# ---------------------------------------------------------------------------- where they are
def known_folder(guid):
    """A Windows known folder (guid: (Data1, Data2, Data3, (8 bytes))), or None elsewhere or if
    Windows won't say."""
    if sys.platform != "win32":
        return None

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16), ("Data3", ctypes.c_uint16),
                    ("Data4", ctypes.c_ubyte * 8)]

    wanted = GUID(guid[0], guid[1], guid[2], (ctypes.c_ubyte * 8)(*guid[3]))
    path = ctypes.c_wchar_p()
    shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
    shell32.SHGetKnownFolderPath.argtypes = (ctypes.POINTER(GUID), ctypes.c_uint32, ctypes.c_void_p,
                                             ctypes.POINTER(ctypes.c_wchar_p))
    try:
        if shell32.SHGetKnownFolderPath(ctypes.byref(wanted), 0, None, ctypes.byref(path)) != 0:
            return None
        return Path(path.value)
    finally:
        ole32.CoTaskMemFree(path)


def documents_folder():
    """The user's Documents folder as Windows gives it (FOLDERID_Documents: often redirected to
    OneDrive), or None elsewhere or if Windows won't say."""
    return known_folder((0xFDD39AD0, 0x238F, 0x46AF, (0xAD, 0xB4, 0x6C, 0x85, 0x48, 0x03, 0x69, 0xC7)))


def resolume_dirs():
    """Resolume's Extra Effects folders (those that exist or not)."""
    docs = documents_folder()
    return [docs / app / "Extra Effects" for app in RESOLUME_APPS] if docs else []


# ---------------------------------------------------------------------------- the manifest
def module_id(unique_id):
    return PREFIX + (re.sub(r"[^a-z0-9]", "_", str(unique_id).lower()) or "_")


def version(info):
    return f"{int(info.version[0])}.{int(info.version[1])}.0"


def _ident(name, taken):
    """A plugin parameter's name as a module parameter id (see the module docstring)."""
    s = re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9_]", "_", str(name)))
    if not s or s == "_":
        s = "param"
    if s[0].isdigit():
        s = "p" + s
    if s.startswith("gl_"):
        s = "p_" + s
    while s in GLSL_RESERVED:
        s += "_"
    base, n = s, 2
    while s.lower() in taken:
        s = f"{base}_{n}"
        n += 1
    return s


def _run(params, i, types):
    """Whether params[i:] starts with parameters of `types`, in that order."""
    return all(i + k < len(params) and params[i + k].type == t for k, t in enumerate(types))


def _hsb_hex_rgba(h, s, b, a):
    r, g, bl = colorsys.hsv_to_rgb(min(max(h, 0.0), 1.0) % 1.0, min(max(s, 0.0), 1.0), min(max(b, 0.0), 1.0))
    return [r, g, bl, a]


def declared(info):
    """(DeclaredInputs, Sends, notes) for a plugin's parameters, as the module docstring says:

      standard            float over its range (GetRange), else 0..1
      integer             a whole float over its range
      boolean             toggle             event          Trigger
      option              choice (its element names)
      red, green, blue    one colour (#rrggbb, sRGB); an alpha after them: <id>.alpha
      hue, sat., bright.  one colour, sent as HSB; an alpha after them: <id>.alpha
      x, y position       a float each (0..1)
      text                text
      file, buffer        not yet (a note in about)
      FFT buffer          an audio input port (Send kind "fft"; ffgl_host.py fills it)
    A colour component with no neighbours to group with is a plain float."""
    params, taken = info.params, ({MIX.id} if info.type == "effect" else set())
    out, sends, notes, audio = [], [], [], []
    i = 0
    while i < len(params):
        p = params[i]
        group = p.group or ""
        rgb = _run(params, i, (ffgl.FF_TYPE_RED, ffgl.FF_TYPE_GREEN, ffgl.FF_TYPE_BLUE))
        hsb = _run(params, i, (ffgl.FF_TYPE_HUE, ffgl.FF_TYPE_SATURATION, ffgl.FF_TYPE_BRIGHTNESS))
        if rgb or hsb:
            alpha = _run(params, i + 3, (ffgl.FF_TYPE_ALPHA,))
            n = 4 if alpha else 3
            comps = [float(params[i + k].default) for k in range(n)] + ([] if alpha else [1.0])
            label = strip_component(p.name, "red" if rgb else "hue")      # "Tint red": Tint
            pid = _ident(label, taken)
            taken.add(pid.lower())
            if alpha:
                taken.add((pid + ".alpha").lower())
            rgba = comps if rgb else _hsb_hex_rgba(*comps)
            out.append(DeclaredInput(pid, "color" if rgb else "hsb", label, rgba, group=group, alpha=alpha,
                                     tip=f"{label}: a colour of the plugin's"))
            sends.append(Send("color" if rgb else "hsb", (pid,) + ((pid + ".alpha",) if alpha else ()),
                              tuple(range(i, i + n))))
            i += n
            continue
        i += 1
        if p.type == ffgl.FF_TYPE_FILE:
            notes.append(f"its file parameter {p.name}: not supported yet")
            continue
        if p.type == ffgl.FF_TYPE_BUFFER:
            if p.usage == ffgl.FF_USAGE_FFT:
                audio.append(p)
            else:
                notes.append(f"its buffer parameter {p.name}: not supported yet")
            continue
        pid = _ident(p.name, taken)
        taken.add(pid.lower())
        tip = f"{p.name}: a parameter of the plugin's"
        if p.type in (ffgl.FF_TYPE_STANDARD, ffgl.FF_TYPE_RED, ffgl.FF_TYPE_GREEN, ffgl.FF_TYPE_BLUE,
                      ffgl.FF_TYPE_HUE, ffgl.FF_TYPE_SATURATION, ffgl.FF_TYPE_BRIGHTNESS, ffgl.FF_TYPE_ALPHA,
                      ffgl.FF_TYPE_XPOS, ffgl.FF_TYPE_YPOS):
            lo, hi = p.range if p.type == ffgl.FF_TYPE_STANDARD else (0.0, 1.0)
            out.append(DeclaredInput(pid, "float", p.name, float(p.default), lo, hi, group=group, tip=tip))
            sends.append(Send("float", (pid,), (p.index,)))
        elif p.type == ffgl.FF_TYPE_INTEGER:
            out.append(DeclaredInput(pid, "integer", p.name, float(p.default), p.range[0], p.range[1], group=group,
                                     tip=tip))
            sends.append(Send("float", (pid,), (p.index,)))
        elif p.type == ffgl.FF_TYPE_BOOLEAN:
            out.append(DeclaredInput(pid, "bool", p.name, float(p.default) >= 0.5, group=group, tip=tip))
            sends.append(Send("bool", (pid,), (p.index,)))
        elif p.type == ffgl.FF_TYPE_EVENT:
            out.append(DeclaredInput(pid, "event", p.name, group=group, tip=tip))
            sends.append(Send("event", (pid,), (p.index,)))
        elif p.type == ffgl.FF_TYPE_OPTION:
            elements = p.elements or (("0", 0.0),)
            values = tuple(v for _, v in elements)
            out.append(DeclaredInput(pid, "option", p.name, float(p.default), values=values,
                                     labels=tuple(n for n, _ in elements), group=group, tip=tip))
            sends.append(Send("option", (pid,), (p.index,), values))
        elif p.type == ffgl.FF_TYPE_TEXT:
            out.append(DeclaredInput(pid, "text", p.name, str(p.default or ""), group=group, tip=tip))
            sends.append(Send("text", (pid,), (p.index,)))
        else:
            notes.append(f"its parameter {p.name} is of a type the host doesn't know ({p.type})")
    # an FFT buffer's port: its id after every parameter's, so theirs are as they were before it was one
    taken |= {p.id for p in input_ports(info.type, info.max_inputs)}
    for p in audio:
        pid = _ident(p.name, taken)
        taken.add(pid.lower())
        sends.append(Send("fft", (pid,), (p.index,)))
    return out, sends, notes


def fft_ports(info, sends):
    """An audio input port for each FFT buffer (an Audio In's Spectrum or Wave fills it)."""
    out = []
    for s in sends:
        if s.kind == "fft":
            name = info.params[s.indices[0]].name
            label = name if re.search(r"spectrum|fft", name, re.IGNORECASE) else f"{name} (Spectrum)"
            out.append(Port(s.params[0], "picture", label))
    return tuple(out)


def input_ports(ptype, n_inputs):
    if ptype == "effect":
        return (Port("input", "picture", "Input"),)
    if ptype == "mixer":
        return tuple(Port(f"input{k}", "picture", f"Input {k}") for k in range(1, max(n_inputs, 2) + 1))
    return ()


def manifest(info):
    """The module for a plugin's PluginInfo. Raises ManifestError for one whose parameters can't map."""
    decl, sends, notes = declared(info)
    taken = (MIX.id,) if info.type == "effect" else ()
    _, params, _ = to_graph(decl, GROUP, taken)
    inputs = input_ports(info.type, info.max_inputs) + fft_ports(info, sends)
    mix = info.type == "effect"
    if mix:
        params.append(MIX)
    about = [(what, text) for what, text in (("description", info.description), ("about", info.about)) if text]
    about.append(("file", f"{info.path} (FFGL {info.api[0]}.{info.api[1]} {info.type})"))
    if notes:
        about.append(("needs", "; ".join(notes)))
    return Manifest(module_id(info.unique_id), version(info), info.name, inputs, (OUTPUT,), tuple(params), RESULT,
                    (SERVICE,), mix, about=tuple(about), plugin=Plugin(info, tuple(sends)))


def hint(m):
    """What a patch keeps of a plugin module, to find it again (and to stand in for it)."""
    info = m.plugin.info
    audio = {s.params[0] for s in m.plugin.sends if s.kind == "fft"}
    out = {"name": info.name, "file": Path(info.path).name, "type": info.type,
           "inputs": sum(1 for p in m.inputs if p.kind == "picture" and p.id not in audio)}
    if audio:
        out["audio"] = [[p.id, p.name] for p in m.inputs if p.id in audio]
    return out


def placeholder(mid, ver, hint_, crash=None):
    """A stand-in for an instance of a plugin that isn't installed: its ports (from the patch's
    hint), no parameters (the instance keeps its saved values as they are: host.py), and a
    service that says it's missing, so it passes its main input through. `crash` (Plugins.crash):
    the plugin is installed but stopped the host as it started last time, which it says instead."""
    h = hint_ if isinstance(hint_, dict) else {}
    name = str(h.get("name") or mid)
    ptype = h.get("type") if h.get("type") in ("effect", "source", "mixer") else "effect"
    n = h.get("inputs") if isinstance(h.get("inputs"), int) and 0 <= h.get("inputs") <= 16 else 2
    ports = input_ports(ptype, n)
    for a in (h.get("audio") if isinstance(h.get("audio"), list) else [])[:16]:     # its audio inputs, so wires keep
        if (isinstance(a, list) and len(a) == 2 and all(isinstance(v, str) for v in a)
                and re.fullmatch(r"[A-Za-z_]\w*", a[0]) and a[0] not in {p.id for p in ports}):
            ports += (Port(a[0], "picture", a[1][:80]),)
    if crash:
        where = f", in instance {crash['instance']}" if crash.get("instance") else ""
        about = (("crashed", f"the FFGL plugin {name} ({crash['path']}) stopped the host as it started last "
                             f"time{where}, so it is off: Reload to try it again"),)
        title = CRASHED.format(name=name)
    else:
        about = (("missing", f"the FFGL plugin {name} ({h.get('file') or 'file unknown'}) isn't installed: put it "
                             f"in a plugins folder, or point the host at its file, and it takes this one's place"),)
        title = NOT_FOUND.format(name=name)
    return Manifest(mid, ver if isinstance(ver, str) else "0.0.0", title,
                    ports, (OUTPUT,), (), RESULT, (SERVICE,), False, about=about,
                    plugin=Missing(name, dict(h), dict(crash) if crash else None))


# ---------------------------------------------------------------------------- the scan
def holds(path, needle, chunk=1 << 20):
    """Whether the file at `path` holds the bytes `needle`, read a chunk at a time."""
    with open(path, "rb") as f:
        tail = b""
        while block := f.read(chunk):
            if needle in tail + block:
                return True
            tail = block[-len(needle):]
    return False


def _a_plugin(path):
    """Whether a file found in a folder added by hand looks like a plugin, read without loading
    it: a DLL exporting plugMain (a .bundle, a folder, is taken as one). So adding a folder that
    holds other DLLs never loads them."""
    if os.path.isdir(path):
        return True
    try:
        return holds(path, b"plugMain")
    except OSError:
        return False


class Plugins:
    """The plugins the host knows: those in its folder, scanned as the module docstring says.
    `folder` is the settings folder (None: no cache and no own folder; tests). `dirs` replaces
    the folders searched (tests); each is a root of the menu's tree (shader_folders.place).

    The HTTP threads (a rescan, a file picked, a retry) and the GL thread (an instance starting,
    the Pool's guard: loading) use it at once, so its tables, `cache` and the cache file, change
    only with ffgl.LOADING held: the lock a plugin's load takes too (scoobiekw/MagicLumenSynth#209).
    Nothing holding it waits on the GL thread or the host's lock, so a frame never deadlocks on it."""

    def __init__(self, folder=None, dirs=None, reader=ffgl.read_info):
        self.folder = Path(folder) if folder is not None else None
        self._dirs = None if dirs is None else [Path(d) for d in dirs]
        self._read = reader
        self.cache = {}             # path -> {"size", "mtime", "info"} or {..., "error"} or {..., "bad"}
        self.found = []             # the last scan's: [{"path", "name", "module", "error"}]
        self._load_cache()
        self._crashed()

    @property
    def dirs(self):
        """The folders scanned: the plugins folder (the Shaders folder's FFGL: what pick copies
        into), then those added by hand in File > FFGL plugins (added), read where they are."""
        return self._own() + [Path(f) for f in self.added()]

    def _own(self):
        if self._dirs is not None:
            return list(self._dirs)
        return [shader_folders.folders(self.folder)["FFGL"]] if self.folder is not None else []

    def added(self):
        """The folders added by hand to scan (settings.read_folders "ffgl"): [str]."""
        return settings.read_folders(self.folder, "ffgl")

    def add_folder(self, path):
        """Scan a folder of plugins too, kept in the settings folder; the next scan reads it.
        Raises PluginError without a settings folder or for a path that isn't a folder."""
        if self.folder is None:
            raise ffgl.PluginError("there is no settings folder to keep the folder in")
        where = Path(os.path.abspath(str(path).strip().strip('"'))) if str(path).strip() else None
        if where is not None and where.parent == where:
            raise ffgl.PluginError(f"{where} is a whole drive: add the folder that holds the plugins")
        try:
            settings.add_folder(self.folder, "ffgl", path)
        except (ValueError, OSError) as e:
            raise ffgl.PluginError(str(e)) from e

    def remove_folder(self, path):
        """Stop scanning a folder added by hand (add_folder)."""
        if self.folder is not None:
            settings.remove_folder(self.folder, "ffgl", path)

    def _cache_path(self):
        return self.folder / CACHE_FILE if self.folder is not None else None

    def _load_cache(self):
        path = self._cache_path()
        if path is None or not path.is_file():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            log.warning("the FFGL cache can't be read (%s): scanning afresh", e)
            return
        if isinstance(raw, dict):
            self.cache = raw.get("cache", {}) if isinstance(raw.get("cache"), dict) else {}

    def _save_cache(self):
        path = self._cache_path()
        if path is None:
            return
        with ffgl.LOADING:          # one writer of the file, and the cache not changing as it's written
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"cache": self.cache}, indent=1), encoding="utf-8")
                os.replace(tmp, path)
            except OSError as e:
                log.warning("the FFGL cache can't be kept: %s", e)

    def _loading_path(self):
        return self.folder / LOADING_FILE if self.folder is not None else None

    @contextlib.contextmanager
    def loading(self, path, module=None, instance=None):
        """Write down that `path` is loading or starting (the note _crashed reads), for as long as
        the block runs; one at a time (ffgl.LOADING). An instance starting names its `module` and
        patch `instance` too."""
        note = self._loading_path()
        with ffgl.LOADING:
            if note is not None:
                try:
                    note.parent.mkdir(parents=True, exist_ok=True)
                    extra = [" ".join(str(x or "").split()) for x in (module, instance)] if module or instance else []
                    lines = [str(path)] + extra     # one per line: no line breaks inside
                    note.write_text("\n".join(lines), encoding="utf-8")
                except OSError as e:
                    log.warning("the FFGL loading note can't be written: %s", e)
                    note = None
            try:
                yield
            finally:
                if note is not None:
                    try:
                        note.unlink()
                    except OSError:
                        pass

    def _crashed(self):
        """A note left by a host that died loading or starting a plugin: mark that file bad."""
        note = self._loading_path()
        if note is None or not note.is_file():
            return
        try:
            lines = [line.strip() for line in note.read_text(encoding="utf-8").splitlines()]
            note.unlink()
        except OSError:
            return
        path, module, instance = (lines + ["", "", ""])[:3]
        if path:
            log.warning("the host stopped while loading or starting the FFGL plugin %s last time%s: skipping it",
                        path, f" (instance {instance})" if instance else "")
            entry = {**self._stamp(path), "bad": "the host stopped while loading or starting it last time"}
            if module:
                entry.update(module=module, instance=instance)
            self.cache[path] = entry
            self._save_cache()

    def crash(self, mid):
        """For a plugin module marked bad because the host stopped as an instance of it started:
        {"path", "instance"}; else None."""
        for path, entry in list(self.cache.items()):        # a copy: a rescan may change it meanwhile
            if entry.get("module") == mid and "bad" in entry:
                return {"path": path, "instance": entry.get("instance") or ""}
        return None

    @staticmethod
    def _stamp(path):
        try:
            st = os.stat(path)
            return {"size": st.st_size, "mtime": st.st_mtime}
        except OSError:
            return {"size": None, "mtime": None}

    def files(self, dirs=None):
        """Every plugin file in the folders (`dirs`, default self.dirs), each once. In a folder
        added by hand, only those that look like plugins (_a_plugin) unless the cache knows them."""
        out, seen = [], set()
        dirs = self.dirs if dirs is None else dirs
        own = set(self._own())
        for d in dirs:
            if not d.is_dir():
                continue
            for p in sorted(d.rglob("*"), key=lambda q: str(q).lower()):
                if p.suffix.lower() in EXTENSIONS and (p.is_file() or p.suffix.lower() == ".bundle"):
                    key = str(p.resolve()).lower()
                    if key not in seen and (d in own or str(p) in self.cache or _a_plugin(p)):
                        seen.add(key)
                        out.append(str(p))
        return out

    def _place(self, path, dirs=None):
        """Where a plugin file sits in the menu's tree (shader_folders.place), from its root folder."""
        path = Path(path)
        return next((shader_folders.place(path, d) for d in (self.dirs if dirs is None else dirs)
                     if d in path.parents), ())

    def read(self, path):
        """What the file at `path` reports, from the cache while it is unchanged; loads it otherwise
        (writing down that it is loading it first). Returns a PluginInfo, or raises PluginError
        (with why it can't be used). Under ffgl.LOADING throughout, so a file is loaded once however
        many threads ask for it at once."""
        with ffgl.LOADING:
            return self._read_locked(path)

    def _read_locked(self, path):
        stamp = self._stamp(path)
        cached = self.cache.get(path)
        if cached and cached.get("size") == stamp["size"] and cached.get("mtime") == stamp["mtime"]:
            if "bad" in cached:
                raise ffgl.PluginError(cached["bad"])
            if "error" in cached:
                raise ffgl.PluginError(cached["error"])
            if "info" in cached:
                try:
                    return ffgl.PluginInfo.from_json(cached["info"])
                except (KeyError, TypeError, ValueError):
                    pass
        try:
            with self.loading(path):
                info = self._read(path)
        except (ffgl.PluginError, OSError) as e:
            self.cache[path] = {**stamp, "error": str(e) or type(e).__name__}
            self._save_cache()
            raise ffgl.PluginError(self.cache[path]["error"]) from e
        self.cache[path] = {**stamp, "info": info.to_json()}
        self._save_cache()
        return info

    def modules(self):
        """A module for each plugin found that can be used (the first of each id and version);
        `found` says what became of every file (one whose id and version a file found before it
        has: "by", that file's path, the Shader manager's Shadowed, #475)."""
        out, found, ids, dirs = [], [], {}, self.dirs     # the folders read once for the whole scan
        for path in self.files(dirs):
            entry = {"path": path, "name": Path(path).stem, "module": None, "error": None}
            try:
                with ffgl.LOADING:      # what is cached of it as it's read (a retry may be clearing it)
                    entry["bad"] = "bad" in self.cache.get(path, {})
                    info = self.read(path)
                m = replace(manifest(info), folder=self._place(path, dirs), file=str(path))
                entry["name"] = m.name
                if (m.id, m.version) in ids:
                    entry["error"] = f"another plugin file has its id ({m.id} {m.version})"
                    entry["by"] = ids[(m.id, m.version)]
                else:
                    ids[(m.id, m.version)] = path
                    entry["module"] = m.id
                    out.append(m)
            except (ffgl.PluginError, ValueError) as e:
                entry["error"] = str(e)
                log.info("FFGL plugin %s passed over: %s", path, e)
            found.append(entry)
        self.found = found
        return out

    def pick(self, path):
        """Copy a plugin file picked by hand (or its .bundle) into the plugins folder, so a rescan
        offers it; returns where it was copied to. Raises PluginError if it can't be used (or
        there is no plugins folder), OSError if it can't be copied."""
        src = Path(path)
        manifest(self.read(str(src)))
        if not self._own():
            raise ffgl.PluginError("there is no plugins folder to copy it into")
        own = self._own()[0]
        dst = own / src.name
        if dst.exists():
            if dst.resolve() == src.resolve():
                return str(dst)
            raise ffgl.PluginError(f"there is a {src.name} in {own} already")
        dst.parent.mkdir(parents=True, exist_ok=True)
        (shutil.copytree if src.is_dir() else shutil.copy2)(str(src), str(dst))
        with ffgl.LOADING:
            if str(src) in self.cache and self._stamp(str(dst)) == self._stamp(str(src)):
                self.cache[str(dst)] = dict(self.cache[str(src)])     # the same file: not loaded again
                self._save_cache()
        return str(dst)

    def moved(self, moves):
        """Files moved ({old path: new path}: shader_import.relocate): what was cached of each
        (whether it loads, or is marked bad) goes with it."""
        with ffgl.LOADING:
            hit = False
            for a, b in moves.items():
                if a in self.cache:
                    self.cache[b] = self.cache.pop(a)
                    hit = True
            if hit:
                self._save_cache()

    def retry(self, path):
        """Forget what was cached of `path` (a file marked bad, say): the next scan loads it again."""
        with ffgl.LOADING:
            if self.cache.pop(path, None) is not None:
                self._save_cache()
