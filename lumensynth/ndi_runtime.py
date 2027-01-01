"""The NDI runtime NDI In and NDI Out use: the one installed on this computer, never one shipped
in the app.

NDI® is a registered trademark of Vizrt NDI AB (https://ndi.video). NDI In receives and NDI Out
sends through cyndilib, whose wheels carry a copy of the NDI runtime. The NDI SDK's licence would make the whole
app's licence forbid modification and reverse engineering, which the GPL can't, so the app's builds
leave that copy out (build_lumensynth.bat) and NDI In and NDI Out use the NDI runtime installed on the
computer instead: the NDI 6 Runtime (https://ndi.link/NDIRedistV6; for macOS
https://ndi.link/NDIRedistV6Apple), which NDI Tools also installs. Running from source, cyndilib's
own copy is used when no runtime is installed.

On Windows, the NDI 6 Runtime's installer sets NDI_RUNTIME_DIR_V6 to its folder; NDI Tools sets it
too. That folder goes on the DLL search path before cyndilib is imported, so cyndilib's modules
find Processing.NDI.Lib.x64.dll there.

On macOS there is no such variable: NDI's SDK docs ("Dynamic Loading of NDI Libraries") say the
redistributable installs in /usr/local/lib, as libndi.dylib for NDI 6 (MAC_LIBRARY). cyndilib's
macOS modules link their own copy by a path relative to themselves (@loader_path/.dylibs), so
build_lumensynth_mac.sh points each one at MAC_LIBRARY instead and leaves the copy out: importing
cyndilib then fails, here, where no runtime is installed (MagicLumenSynth#619).
"""
import ctypes
import importlib
import ipaddress
import os
import re
import sys
import threading

RUNTIME_URL = "https://ndi.link/NDIRedistV6"         # the NDI 6 Runtime's download (Windows)
MAC_RUNTIME_URL = "https://ndi.link/NDIRedistV6Apple"   # and for macOS
MAC_LIBRARY = "/usr/local/lib/libndi.dylib"          # where it installs on macOS (the Mac app links it)
NDI_URL = "https://ndi.video"
TRADEMARK = "NDI® is a registered trademark of Vizrt NDI AB."
DLL = "Processing.NDI.Lib.x64.dll"
MIN_VERSION = "6.3"     # the runtime cyndilib 0.1.4 is built with (the build pins it)
ENV = ("NDI_RUNTIME_DIR_V6", "NDI_RUNTIME_DIR_V5")    # newest first
FOLDERS = (r"C:\Program Files\NDI\NDI 6 Runtime\v6", r"C:\Program Files\NDI\NDI 6 Tools\Runtime")

# cyndilib's modules, imported together by load(): its compiled modules import each other, and
# two threads importing them for the first time at once see each other's half-made modules
# ("cannot import name 'Finder' from partially initialized module")
MODULES = ("cyndilib.finder", "cyndilib.receiver", "cyndilib.sender", "cyndilib.video_frame",
           "cyndilib.wrapper.ndi_recv", "cyndilib.wrapper.ndi_structs")

_UNSET = object()
_prepared = _UNSET      # what prepare() returned, once it has run
_loading = threading.Lock()


def _ip(text):
    try:
        return str(ipaddress.IPv4Address(text))
    except ValueError:
        return None


def address_in(name):
    """The IP address an NDI source's name ends with, as an NDI|HX camera's does
    ("CAMERA (Cam, 192.0.2.7)"), or None."""
    found = re.search(r"([0-9.]+)\)$", name.strip())
    return _ip(found.group(1)) if found else None


class Source(ctypes.Structure):             # NDIlib_source_t
    _fields_ = [("name", ctypes.c_char_p), ("url", ctypes.c_char_p)]


def library():
    """The NDI library cyndilib loaded, through ctypes, whose calls let go of the interpreter; after
    load(). On macOS and Linux it is reached through a module of cyndilib's that links it."""
    if sys.platform == "win32":
        return ctypes.CDLL(DLL)
    return ctypes.CDLL(importlib.import_module("cyndilib.receiver").__file__)


class Finder:
    """Looks for the NDI sources on the network, from when it is made until close(). Any thread."""

    def __init__(self):
        self._lib = lib = library()
        lib.NDIlib_find_create_v2.restype = ctypes.c_void_p
        lib.NDIlib_find_create_v2.argtypes = [ctypes.c_void_p]
        lib.NDIlib_find_get_current_sources.restype = ctypes.POINTER(Source)
        lib.NDIlib_find_get_current_sources.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        lib.NDIlib_find_destroy.restype = None
        lib.NDIlib_find_destroy.argtypes = [ctypes.c_void_p]
        self._lock = threading.Lock()       # a list is the finder's until its next is asked for
        self._finder = lib.NDIlib_find_create_v2(None)
        if not self._finder:
            raise OSError("NDI couldn't look for sources")

    def sources(self):
        """{name: address} of the sources there are now; none once it is closed."""
        n = ctypes.c_uint32()
        with self._lock:
            if self._finder is None:
                return {}
            found = self._lib.NDIlib_find_get_current_sources(self._finder, ctypes.byref(n))
            return {(found[i].name or b"").decode("utf-8", "replace"): (found[i].url or b"").decode("utf-8", "replace")
                    for i in range(n.value)}

    def close(self):
        with self._lock:
            finder, self._finder = self._finder, None
        if finder is not None:
            self._lib.NDIlib_find_destroy(finder)


class Addresses:
    """The IP addresses NDI sources are at, by name, from a finder of its own, opened on a thread the
    first time one is asked for."""

    def __init__(self, open_finder=None):
        self._open_finder = open_finder or self._library_finder
        self._lock = threading.Lock()       # a list is the finder's until its next is asked for
        self._thread = self._list = self._close = None
        self._closed = False

    @staticmethod
    def _library_finder():
        """(list its sources, close it): [(name, url)] as the runtime has them now."""
        load()
        finder = Finder()
        return lambda: list(finder.sources().items()), finder.close

    def _start(self):
        try:
            sources, close = self._open_finder()
        except (ImportError, OSError, AttributeError):
            return                          # no runtime here: the names' own addresses alone
        with self._lock:
            if not self._closed:
                self._list, self._close = sources, close
                return
        close()

    def of(self, name):
        """The address of the source called `name`: its name's own, else what NDI says; None while
        it isn't known."""
        own = address_in(name)
        if own is not None:
            return own
        with self._lock:
            if self._thread is None and not self._closed:
                self._thread = threading.Thread(target=self._start, name="ndi addresses", daemon=True)
                self._thread.start()
            url = next((u for n, u in self._list() if n == name), "") if self._list is not None else ""
        return _ip(url.rpartition(":")[0] or url)

    def close(self):
        with self._lock:
            self._closed, close = True, self._close
            self._list = self._close = None
            if close is not None:
                close()


def runtime_folder(environ=None, exists=os.path.isfile):
    """The folder of the NDI runtime installed on this Windows computer, or None."""
    environ = os.environ if environ is None else environ
    folders = [environ.get(name) for name in ENV] + list(FOLDERS)
    return next((f for f in folders if f and exists(os.path.join(f, DLL))), None)


def runtime_url():
    """Where to download the NDI 6 Runtime for this computer."""
    return MAC_RUNTIME_URL if sys.platform == "darwin" else RUNTIME_URL


def mac_runtime(exists=os.path.isfile):
    """The folder of the NDI runtime installed on this Mac (MAC_LIBRARY's), or None."""
    return os.path.dirname(MAC_LIBRARY) if exists(MAC_LIBRARY) else None


def missing(error=None, module="NDI In"):
    """Why `module` (NDI In or NDI Out) can't work here, for its status; `error`: what importing
    cyndilib raised."""
    folder = None if _prepared is _UNSET else _prepared
    url = runtime_url()
    if folder is not None and any(s in str(error) for s in ("procedure could not be found", "Symbol not found")):
        # cyndilib calls functions an older runtime lacks (NDI Tools 6.1 installs 6.1.1)
        return (f"{module} needs a newer NDI runtime than this computer's ({folder}): "
                f"install the NDI 6 Runtime, {MIN_VERSION} or later: {url}")
    if folder is not None and sys.platform == "darwin" and any(
            s in str(error) for s in ("libndi", "Library not loaded", "image")):
        # there, but it didn't load: an unreadable /usr/local/lib (NDI's guides say so), or a damaged copy
        return (f"{module} couldn't load the NDI runtime at {MAC_LIBRARY}: check that {folder} is "
                f"readable, or install the NDI 6 Runtime again: {url}")
    if folder is not None:      # a runtime is installed, and something else failed
        return f"{module} couldn't start NDI: {error}"
    return f"{module} needs the NDI 6 Runtime, installed on this computer: {url}"


def prepare():
    """Make the installed NDI runtime the one cyndilib loads; call before importing cyndilib.
    Returns the runtime's folder, or None (cyndilib's own copy, running from source, or none)."""
    global _prepared
    if _prepared is not _UNSET:
        return _prepared
    folder = (runtime_folder() if sys.platform == "win32" else
              mac_runtime() if sys.platform == "darwin" and getattr(sys, "frozen", False) else None)
    if folder is not None and sys.platform == "win32":     # the Mac app links MAC_LIBRARY itself
        os.add_dll_directory(folder)
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        # cyndilib adds its own bin folder to the DLL search path on import, and that fails
        # where the folder isn't there: the build leaves the runtime in it out.
        os.makedirs(os.path.join(sys._MEIPASS, "cyndilib", "wrapper", "bin"), exist_ok=True)
    _prepared = folder
    return folder


def load():
    """Prepare the runtime and import cyndilib's modules (MODULES), one thread at a time; call
    before importing from cyndilib or library() (NDI In's finder and receivers, and NDI Out's senders,
    each open on a thread of their own). Raises ImportError or OSError where cyndilib or the runtime
    is missing."""
    with _loading:
        prepare()
        for name in MODULES:
            importlib.import_module(name)
