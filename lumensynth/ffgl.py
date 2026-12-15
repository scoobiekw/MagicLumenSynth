"""FFGL plugins (scoobiekw/MagicLumenSynth#175): the FFGL 2 ABI, through ctypes.

A plugin is a DLL (Windows; a macOS `.bundle` later) exporting one function, plugMain(code,
input, instance), where input and the result are an FFMixed: a 32-bit number or a pointer. This
module reads what a plugin reports (`read_info`, no GL needed) and runs an instance of it
(`PluginInstance`, with its own GL context current: ffgl_gl.py). Everything here is what the
FFGL SDK's FFGL.h defines (resolume/ffgl, the commit Magic Moire Studio's resolume/CMakeLists.txt
pins); its function codes, types and structs are copied, not included.

Parameter values (what FF_SET_PARAMETER sends): a float for every type but text and file, which
take a char*. A standard or integer parameter with a range (FFGL 2.2 GetRange) takes its value
in that range, as the SDK's ParamRange keeps it (and Resolume sends it): a range of 0..1 is
the old normalized value. An option takes its element's value. An FFT buffer (FF_TYPE_BUFFER
with FF_USAGE_FFT) takes its elements one by one (FF_SET_PARAMETER_ELEMENT_VALUE), each a float,
and FF_SET_SAMPLERATE says what rate they came from (PluginInstance.set_buffer, set_samplerate).

A call that fails (FF_FAIL) raises PluginError; a crash inside the plugin raises OSError
(ctypes turns a Windows access violation into one). The caller disables the instance.
"""
import atexit
import ctypes
import re
import struct
import sys
import threading
from dataclasses import dataclass
from dataclasses import field
from pathlib import Path

import numpy as np

# function codes (FFGL.h)
FF_GET_INFO = 0
FF_INITIALISE_V2 = 34
FF_DEINITIALISE = 2
FF_GET_NUM_PARAMETERS = 4
FF_GET_PARAMETER_NAME = 5
FF_GET_PARAMETER_DEFAULT = 6
FF_SET_PARAMETER = 8
FF_GET_PARAMETER = 9
FF_GET_PLUGIN_CAPS = 10
FF_GET_EXTENDED_INFO = 13
FF_GET_PARAMETER_TYPE = 15
FF_PROCESS_OPENGL = 17
FF_INSTANTIATE_GL = 18
FF_DEINSTANTIATE_GL = 19
FF_SET_TIME = 20
FF_CONNECT = 21
FF_RESIZE = 23
FF_GET_NUM_PARAMETER_ELEMENTS = 31
FF_GET_PARAMETER_USAGE = 32
FF_GET_PARAMETER_ELEMENT_NAME = 35
FF_GET_PARAMETER_ELEMENT_VALUE = 36
FF_SET_PARAMETER_ELEMENT_VALUE = 37
FF_SET_BEATINFO = 38
FF_SET_HOSTINFO = 39
FF_SET_SAMPLERATE = 40
FF_GET_RANGE = 41
FF_GET_PARAMETER_VISIBILITY = 45
FF_GET_PARAMETER_EVENTS = 46
FF_GET_PARAM_GROUP = 50
FF_GET_PARAM_DISPLAY_NAME = 51

FF_SUCCESS, FF_FAIL = 0, 0xFFFFFFFF
FF_EFFECT, FF_SOURCE, FF_MIXER = 0, 1, 2
TYPES = {FF_EFFECT: "effect", FF_SOURCE: "source", FF_MIXER: "mixer"}
FF_CAP_SET_TIME = 5
FF_CAP_MINIMUM_INPUT_FRAMES = 10
FF_CAP_MAXIMUM_INPUT_FRAMES = 11

# parameter types
FF_TYPE_BOOLEAN, FF_TYPE_EVENT = 0, 1
FF_TYPE_RED, FF_TYPE_GREEN, FF_TYPE_BLUE = 2, 3, 4
FF_TYPE_XPOS, FF_TYPE_YPOS = 5, 6
FF_TYPE_STANDARD, FF_TYPE_OPTION, FF_TYPE_BUFFER, FF_TYPE_INTEGER, FF_TYPE_FILE = 10, 11, 12, 13, 14
FF_TYPE_TEXT = 100
FF_TYPE_HUE, FF_TYPE_SATURATION, FF_TYPE_BRIGHTNESS, FF_TYPE_ALPHA = 200, 201, 202, 203
FF_USAGE_FFT = 1
TEXT_TYPES = (FF_TYPE_TEXT, FF_TYPE_FILE)

FF_EVENT_FLAG_VISIBILITY = 0x01
FF_EVENT_FLAG_DISPLAY_NAME = 0x02
FF_EVENT_FLAG_VALUE = 0x04
FF_EVENT_FLAG_ELEMENTS = 0x08

HOST_NAME = b"MagicLumenSynth"
MAX_STRING = 256        # characters read from a plugin's string buffers
MAX_BUFFER = 16384      # elements sent to a buffer parameter, at most


NOT_FOUND = "{name} (FFGL) not found"
CRASHED = "{name} (FFGL) crashed the host"


@dataclass(frozen=True)
class Missing:
    """A placeholder's Manifest.plugin (ffgl_sources.placeholder): the plugin it stands in for,
    the patch's hint for finding it, and, for one that stopped the host as it started last time,
    where and in which instance (ffgl_sources.Plugins.crash: {"path", "instance"})."""
    name: str
    hint: dict = field(default_factory=dict, compare=False, hash=False)
    crash: dict = field(default=None, compare=False, hash=False)


def strip_component(name, word):
    """A colour's label from its first component's name ("Color red" -> "Color")."""
    return re.sub(rf"[\s_]*{word}$", "", name, flags=re.IGNORECASE) or name


class PluginError(RuntimeError):
    """A plugin call that returned FF_FAIL, or a plugin the host can't use."""


class PluginInfoStruct(ctypes.Structure):
    _fields_ = [("APIMajorVersion", ctypes.c_uint32), ("APIMinorVersion", ctypes.c_uint32),
                ("PluginUniqueID", ctypes.c_char * 4), ("PluginName", ctypes.c_char * 16),
                ("PluginType", ctypes.c_uint32)]


class PluginExtendedInfoStruct(ctypes.Structure):
    _fields_ = [("PluginMajorVersion", ctypes.c_uint32), ("PluginMinorVersion", ctypes.c_uint32),
                ("Description", ctypes.c_char_p), ("About", ctypes.c_char_p),
                ("FreeFrameExtendedDataSize", ctypes.c_uint32), ("FreeFrameExtendedDataBlock", ctypes.c_void_p)]


class SetParameterStruct(ctypes.Structure):
    _fields_ = [("ParameterNumber", ctypes.c_uint32), ("NewParameterValue", ctypes.c_uint64)]


class SetBeatinfoStruct(ctypes.Structure):
    _fields_ = [("bpm", ctypes.c_float), ("barPhase", ctypes.c_float)]


class SetHostinfoStruct(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char_p), ("version", ctypes.c_char_p)]


class GetRangeStruct(ctypes.Structure):
    _fields_ = [("parameterNumber", ctypes.c_uint32), ("min", ctypes.c_float), ("max", ctypes.c_float)]


class GetStringStruct(ctypes.Structure):
    _fields_ = [("parameterNumber", ctypes.c_uint32), ("address", ctypes.c_char_p),
                ("maxToWrite", ctypes.c_uint32)]


class FFGLViewportStruct(ctypes.Structure):
    _fields_ = [("x", ctypes.c_uint32), ("y", ctypes.c_uint32), ("width", ctypes.c_uint32),
                ("height", ctypes.c_uint32)]


class FFGLTextureStruct(ctypes.Structure):
    _fields_ = [("Width", ctypes.c_uint32), ("Height", ctypes.c_uint32), ("HardwareWidth", ctypes.c_uint32),
                ("HardwareHeight", ctypes.c_uint32), ("Handle", ctypes.c_uint32)]


class ProcessOpenGLStruct(ctypes.Structure):
    _fields_ = [("numInputTextures", ctypes.c_uint32),
                ("inputTextures", ctypes.POINTER(ctypes.POINTER(FFGLTextureStruct))),
                ("HostFBO", ctypes.c_uint32)]


class ElementStruct(ctypes.Structure):          # GetParameterElementName/ValueStruct
    _fields_ = [("ParameterNumber", ctypes.c_uint32), ("ElementNumber", ctypes.c_uint32)]


class SetElementStruct(ctypes.Structure):       # SetParameterElementValueStruct
    _fields_ = [("ParameterNumber", ctypes.c_uint32), ("ElementNumber", ctypes.c_uint32),
                ("NewParameterValue", ctypes.c_uint64)]


class ParamEventStruct(ctypes.Structure):
    _fields_ = [("ParameterNumber", ctypes.c_uint32), ("eventFlags", ctypes.c_uint64)]


class GetParamEventsStruct(ctypes.Structure):
    _fields_ = [("numEvents", ctypes.c_uint32), ("events", ctypes.POINTER(ParamEventStruct))]


@dataclass(frozen=True)
class ParamInfo:
    """One FFGL parameter as the plugin reports it, before any instance exists."""
    index: int
    name: str
    type: int
    default: object             # a float; text and file: a str
    range: tuple = (0.0, 1.0)
    group: str = ""
    elements: tuple = ()        # an option's ((name, value), ...)
    usage: int = 0              # FF_USAGE_FFT for a buffer the host fills with audio


@dataclass(frozen=True)
class PluginInfo:
    """What a plugin file reports (read_info): enough to build its module without loading it again."""
    path: str
    unique_id: str              # 4 characters
    name: str
    type: str                   # effect, source or mixer
    api: tuple                  # (major, minor)
    version: tuple              # (major, minor)
    description: str = ""
    about: str = ""
    min_inputs: int = 0
    max_inputs: int = 0
    params: tuple = ()          # ParamInfo
    file_name: str = field(default="", compare=False)

    def to_json(self):
        return {"path": self.path, "unique_id": self.unique_id, "name": self.name, "type": self.type,
                "api": list(self.api), "version": list(self.version), "description": self.description,
                "about": self.about, "min_inputs": self.min_inputs, "max_inputs": self.max_inputs,
                "params": [{"index": p.index, "name": p.name, "type": p.type, "default": p.default,
                            "range": list(p.range), "group": p.group,
                            "elements": [list(e) for e in p.elements], "usage": p.usage} for p in self.params]}

    @classmethod
    def from_json(cls, d):
        params = tuple(ParamInfo(int(p["index"]), str(p["name"]), int(p["type"]), p["default"],
                                 tuple(float(x) for x in p["range"]), str(p.get("group", "")),
                                 tuple((str(n), float(v)) for n, v in p.get("elements", ())), int(p.get("usage", 0)))
                       for p in d["params"])
        return cls(str(d["path"]), str(d["unique_id"]), str(d["name"]), str(d["type"]), tuple(d["api"]),
                   tuple(d["version"]), str(d.get("description", "")), str(d.get("about", "")),
                   int(d.get("min_inputs", 0)), int(d.get("max_inputs", 0)), params, Path(d["path"]).name)


def _text(raw):
    """A plugin's fixed-length or nul-terminated bytes as text."""
    if raw is None:
        return ""
    return bytes(raw).split(b"\0", 1)[0].decode("utf-8", errors="replace").strip()


_strnlen = (ctypes.cdll.msvcrt if sys.platform == "win32" else ctypes.CDLL(None)).strnlen
_strnlen.argtypes, _strnlen.restype = (ctypes.c_void_p, ctypes.c_size_t), ctypes.c_size_t


def _c_string(ptr):
    """The nul-terminated string at `ptr`, MAX_STRING bytes at most, read no further than its nul:
    a short string that ends just before memory that isn't readable must not be read past
    (scoobiekw/MagicLumenSynth#270). Both reads are foreign calls, so a bad pointer raises OSError
    rather than ending the process."""
    return ctypes.string_at(ptr, _strnlen(ptr, MAX_STRING))


def pe_machine(path):
    """The machine a Windows DLL is built for ("x64", "x86", "arm64", or the number), or None for a
    file that isn't a PE image."""
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return None
    if head[:2] != b"MZ" or len(head) < 64:
        return None
    offset = struct.unpack_from("<I", head, 0x3C)[0]
    if offset + 6 > len(head) or head[offset:offset + 4] != b"PE\0\0":
        return None
    machine = struct.unpack_from("<H", head, offset + 4)[0]
    return {0x8664: "x64", 0x14C: "x86", 0xAA64: "arm64"}.get(machine, hex(machine))


LOADING = threading.RLock()
"""Held while a plugin file loads (Library.load) and while the scan or the host has its
"loading" note written (ffgl_sources.Plugins.loading): a rescan on the HTTP thread and an
instance starting on the GL thread take turns (scoobiekw/MagicLumenSynth#181), and while the
scan's tables change (Plugins.cache and its file: #209), so a plugin loads once and a rescan never
sees them half-updated. Taken after the host's lock, never before it."""


class Library:
    """A loaded plugin file and its plugMain. Plugins stay loaded for the life of the process (a
    plugin that is unloaded while its static state is in use crashes), so there is one per path.
    As the process ends each is deinitialised (deinitialise_all), unless an instance of it is still
    alive: a plugin may start a thread when initialised that it waits for as it unloads, which would
    keep the process from ending (Resolume's Chaser plugins do)."""
    _loaded = {}

    def __init__(self, path):
        if sys.platform != "win32":
            raise PluginError("FFGL plugins run on Windows for now (macOS: when Mac testing begins)")
        machine = pe_machine(path)
        if machine is None:
            raise PluginError("not a Windows DLL")
        if machine != "x64":
            raise PluginError(f"a {'32-bit' if machine == 'x86' else machine} plugin: only 64-bit plugins load")
        self.path = str(path)
        self.dll = ctypes.WinDLL(self.path)
        try:
            main = self.dll.plugMain
        except AttributeError:
            raise PluginError("not an FFGL plugin (no plugMain)") from None
        main.argtypes = (ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)
        main.restype = ctypes.c_uint64
        self._main = main
        self.initialised = False
        self.instances = 0      # alive (PluginInstance): it isn't deinitialised while any is

    @classmethod
    def load(cls, path):
        key = str(Path(path).resolve()).lower()
        with LOADING:
            lib = cls._loaded.get(key)
            if lib is None:
                lib = cls._loaded[key] = cls(path)
            if not lib.initialised:
                lib.call(FF_INITIALISE_V2, 0, None, check=True)
                lib.initialised = True
            return lib

    @classmethod
    def deinitialise_all(cls):
        """FF_DEINITIALISE every loaded plugin with no instance alive (at exit, atexit)."""
        for lib in list(cls._loaded.values()):
            if lib.initialised and lib.instances == 0:
                lib.initialised = False
                try:
                    lib.call(FF_DEINITIALISE)
                except OSError:
                    pass

    def call(self, code, value=0, instance=None, check=False):
        """plugMain(code, value, instance): value is a number or a ctypes object (passed by
        pointer). Returns the 64-bit result. With check, FF_FAIL raises PluginError."""
        if isinstance(value, (ctypes.Structure, ctypes.Array, ctypes.c_double)):
            value = ctypes.addressof(value)
        out = self._main(code, value, instance)
        if check and (out & 0xFFFFFFFF) == FF_FAIL:
            raise PluginError(f"FFGL call {code} failed")
        return out

    def uint(self, code, value=0, instance=None):
        return self.call(code, value, instance) & 0xFFFFFFFF

    def float_result(self, code, value=0, instance=None):
        return struct.unpack("<f", struct.pack("<I", self.uint(code, value, instance)))[0]

    def string(self, code, value=0, instance=None):
        """A char* result (None for a NULL or FF_FAIL pointer) as text."""
        ptr = self.call(code, value, instance)
        if ptr in (0, FF_FAIL):
            return None
        return _text(_c_string(ptr))

    def buffer_string(self, code, index, instance=None):
        """A string the plugin writes into a host buffer (FF_GET_PARAM_GROUP, _DISPLAY_NAME), or None."""
        buf = ctypes.create_string_buffer(MAX_STRING + 1)
        s = GetStringStruct(index, ctypes.cast(buf, ctypes.c_char_p), MAX_STRING)
        if (self.call(code, s, instance) & 0xFFFFFFFF) == FF_FAIL:
            return None
        return _text(buf.raw)

    # ------------------------------------------------------------------------- what it reports
    def info(self):
        ptr = self.call(FF_GET_INFO)
        if ptr in (0, FF_FAIL):
            raise PluginError("it reports no plugin info")
        info = PluginInfoStruct.from_address(ptr)
        uid = bytes(info.PluginUniqueID).decode("latin-1")
        name = _text(info.PluginName) or uid
        ptype = TYPES.get(info.PluginType)
        if ptype is None:
            raise PluginError(f"a plugin of an unknown type ({info.PluginType})")
        api = (int(info.APIMajorVersion), int(info.APIMinorVersion))
        if api[0] < 2:
            raise PluginError(f"an FFGL {api[0]}.{api[1]} plugin: only FFGL 2 plugins load")
        ext = self.call(FF_GET_EXTENDED_INFO)
        version, description, about = (0, 0), "", ""
        if ext not in (0, FF_FAIL):
            e = PluginExtendedInfoStruct.from_address(ext)
            version = (int(e.PluginMajorVersion), int(e.PluginMinorVersion))
            description, about = _text(e.Description), _text(e.About)
        min_in = max_in = 0
        if ptype != "source":
            min_in = self.uint(FF_GET_PLUGIN_CAPS, FF_CAP_MINIMUM_INPUT_FRAMES)
            max_in = self.uint(FF_GET_PLUGIN_CAPS, FF_CAP_MAXIMUM_INPUT_FRAMES)
            min_in = 0 if min_in == FF_FAIL else min(min_in, 16)
            max_in = 1 if max_in in (FF_FAIL, 0) else min(max_in, 16)
            if ptype == "effect":
                max_in = 1
            elif ptype == "mixer":
                max_in = max(max_in, 2)
        params = tuple(self._param(i) for i in range(self.uint(FF_GET_NUM_PARAMETERS)))
        return PluginInfo(self.path, uid, name, ptype, api, version, description, about, min_in, max_in, params,
                          Path(self.path).name)

    def _param(self, i):
        ptype = self.uint(FF_GET_PARAMETER_TYPE, i)
        name = self.string(FF_GET_PARAMETER_NAME, i) or f"Parameter {i + 1}"
        if ptype in TEXT_TYPES:
            default = self.string(FF_GET_PARAMETER_DEFAULT, i) or ""
        else:
            default = self.float_result(FF_GET_PARAMETER_DEFAULT, i)
        rng = (0.0, 1.0)
        if ptype in (FF_TYPE_STANDARD, FF_TYPE_INTEGER):
            r = GetRangeStruct(i, 0.0, 1.0)
            if (self.call(FF_GET_RANGE, r) & 0xFFFFFFFF) == FF_SUCCESS and r.min < r.max:
                rng = (float(r.min), float(r.max))
        group = self.buffer_string(FF_GET_PARAM_GROUP, i) or ""
        elements = self.elements(i) if ptype == FF_TYPE_OPTION else ()
        usage = self.uint(FF_GET_PARAMETER_USAGE, i) if ptype == FF_TYPE_BUFFER else 0
        return ParamInfo(i, name, ptype, default, rng, group, elements, 0 if usage == FF_FAIL else usage)

    def elements(self, i, instance=None):
        """An option parameter's ((name, value), ...), from an instance when given (its elements
        can change: FF_EVENT_FLAG_ELEMENTS)."""
        n = self.uint(FF_GET_NUM_PARAMETER_ELEMENTS, i, instance)
        if n == FF_FAIL:
            return ()
        out = []
        for e in range(min(n, 1024)):
            s = ElementStruct(i, e)
            name = self.string(FF_GET_PARAMETER_ELEMENT_NAME, s, instance) or f"{e}"
            value = struct.unpack("<f", struct.pack("<I", self.uint(FF_GET_PARAMETER_ELEMENT_VALUE, s, instance)))[0]
            out.append((name, float(value)))
        return tuple(out)


def loaded(path):
    """Whether the plugin file at `path` is loaded into this process (it stays so: Library)."""
    return str(Path(path).resolve()).lower() in Library._loaded


def read_info(path):
    """What the plugin file at `path` reports (PluginInfo). Loads it into this process. Raises
    PluginError or OSError (a plugin that crashes as it loads may take the process with it: the
    scan writes down which file it is loading first, ffgl_sources.py)."""
    return Library.load(path).info()


def _float_bits(v):
    return struct.unpack("<I", struct.pack("<f", float(v)))[0]


class PluginInstance:
    """One instance of a plugin, made with its own GL context current (the caller's job, around
    every call: ffgl_gl.PluginContext). `size` is the viewport, the canvas in px."""

    def __init__(self, library, info, size):
        self.lib, self.info, self.size = library, info, tuple(size)
        self._keep = []         # ctypes buffers a text value points at, while the plugin may read them
        viewport = FFGLViewportStruct(0, 0, *self.size)
        handle = library.call(FF_INSTANTIATE_GL, viewport)
        if handle in (0, FF_FAIL):
            raise PluginError(f"{info.name} wouldn't start (FF_INSTANTIATE_GL failed)")
        self.handle = ctypes.c_void_p(handle)
        library.instances += 1
        host = SetHostinfoStruct(HOST_NAME, b"1")
        library.call(FF_SET_HOSTINFO, host, self.handle)

    def _check(self, out, what):
        if (out & 0xFFFFFFFF) == FF_FAIL:
            raise PluginError(f"{self.info.name}: {what} failed (FF_FAIL)")

    def set_float(self, index, value):
        s = SetParameterStruct(index, _float_bits(value))
        self._check(self.lib.call(FF_SET_PARAMETER, s, self.handle), f"setting parameter {index + 1}")

    def set_text(self, index, text):
        buf = ctypes.create_string_buffer(str(text).encode("utf-8"))
        self._keep = [b for b in self._keep if b is not None][-8:] + [buf]
        s = SetParameterStruct(index, ctypes.addressof(buf))
        self._check(self.lib.call(FF_SET_PARAMETER, s, self.handle), f"setting parameter {index + 1}")

    def get_float(self, index):
        return self.lib.float_result(FF_GET_PARAMETER, index, self.handle)

    def buffer_size(self, index):
        """How many elements a buffer parameter has (0 if it won't say)."""
        n = self.lib.uint(FF_GET_NUM_PARAMETER_ELEMENTS, index, self.handle)
        return 0 if n == FF_FAIL else min(int(n), MAX_BUFFER)

    def set_buffer(self, index, values, sent=None):
        """Send a buffer parameter's elements, `values` (floats), skipping each that is the same
        in `sent` (what was sent last: a float32 array of the same length, or None)."""
        values = np.asarray(values, np.float32)
        changed = range(len(values)) if sent is None or len(sent) != len(values) else np.flatnonzero(values != sent)
        bits = values.view(np.uint32)
        s = SetElementStruct(index, 0, 0)
        for e in changed:
            s.ElementNumber, s.NewParameterValue = int(e), int(bits[e])
            self._check(self.lib.call(FF_SET_PARAMETER_ELEMENT_VALUE, s, self.handle),
                        f"setting parameter {index + 1}, element {int(e) + 1}")

    def element_value(self, index, element):
        """A buffer or option parameter's element, as the plugin has it."""
        bits = self.lib.uint(FF_GET_PARAMETER_ELEMENT_VALUE, ElementStruct(index, element), self.handle)
        return struct.unpack("<f", struct.pack("<I", bits))[0]

    def set_samplerate(self, rate):
        """The sample rate an FFT buffer's audio came from (plugins that don't ask ignore it)."""
        self.lib.call(FF_SET_SAMPLERATE, int(rate), self.handle)

    def get_text(self, index):
        return self.lib.string(FF_GET_PARAMETER, index, self.handle) or ""

    def display_name(self, index):
        return self.lib.buffer_string(FF_GET_PARAM_DISPLAY_NAME, index, self.handle)

    def visible(self, index):
        v = self.lib.uint(FF_GET_PARAMETER_VISIBILITY, index, self.handle)
        return v != 0           # FF_FAIL (not supported) counts as visible

    def elements(self, index):
        return self.lib.elements(index, self.handle)

    def set_time(self, seconds):
        self.lib.call(FF_SET_TIME, ctypes.c_double(float(seconds)), self.handle)

    def set_beat(self, bpm, bar_phase):
        self.lib.call(FF_SET_BEATINFO, SetBeatinfoStruct(float(bpm), float(bar_phase)), self.handle)

    def resize(self, size):
        self.size = tuple(size)
        self.lib.call(FF_RESIZE, FFGLViewportStruct(0, 0, *self.size), self.handle)

    def process(self, inputs, fbo):
        """Draw into the bound framebuffer `fbo` (its GL name in the plugin's context), reading
        `inputs`: [(texture GL name, (width, height))]."""
        structs = [FFGLTextureStruct(w, h, w, h, glo) for glo, (w, h) in inputs]
        pointers = (ctypes.POINTER(FFGLTextureStruct) * max(len(structs), 1))(
            *(ctypes.pointer(s) for s in structs))
        p = ProcessOpenGLStruct(len(structs), pointers, fbo)
        self._check(self.lib.call(FF_PROCESS_OPENGL, p, self.handle), "drawing (FF_PROCESS_OPENGL)")

    def events(self):
        """The parameter events since the last call: [(index, flags)] (FFGL 2.1; none from older
        plugins)."""
        q = GetParamEventsStruct(0, None)
        if (self.lib.call(FF_GET_PARAMETER_EVENTS, q, self.handle) & 0xFFFFFFFF) == FF_FAIL or not q.numEvents:
            return []
        n = min(int(q.numEvents), 4096)
        buf = (ParamEventStruct * n)()
        q = GetParamEventsStruct(n, buf)
        if (self.lib.call(FF_GET_PARAMETER_EVENTS, q, self.handle) & 0xFFFFFFFF) == FF_FAIL:
            return []
        return [(int(buf[i].ParameterNumber), int(buf[i].eventFlags)) for i in range(min(int(q.numEvents), n))]

    def abandon(self):
        """Stop counting it as alive without calling it (it failed: the host never calls it again),
        so its plugin is still deinitialised at exit (Library.deinitialise_all)."""
        if self.handle is not None:
            self.handle = None
            self.lib.instances -= 1

    def release(self):
        """FF_DEINSTANTIATE_GL (with its context current). Not called on an instance that failed."""
        if self.handle is not None:
            handle, self.handle = self.handle, None
            self.lib.instances -= 1
            self.lib.call(FF_DEINSTANTIATE_GL, 0, handle)


atexit.register(Library.deinitialise_all)
