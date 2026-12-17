"""libomt, the Open Media Transport library OMT In and OMT Out use, through ctypes (scoobiekw/MagicLumenSynth#610).

Open Media Transport (https://openmediatransport.org) is an open, MIT-licensed protocol for video
over a LAN: a sender encodes with the VMX codec (4:2:2 with alpha) and receivers connect to it over
TCP; sources are found with DNS-SD and named "HOSTNAME (Name)". libomt is its C library (libomt.h),
a .NET NativeAOT build of libomtnet that needs no .NET installed, and it loads libvmx, the codec,
by name when it first encodes or decodes: load() loads libvmx first, by its path, so that is
found. Linux has no released binaries.

The app doesn't include them, like NDI's runtime (ndi_runtime.py): the first OMT In or OMT Out
downloads them (ensure), on a thread of its own, from libomtnet's binaries release on GitHub
(RELEASE_URL), refused unless its SHA-256 is the pinned one (SHA256), and keeps this platform's
libomt and libvmx, with the licence, in the settings folder's omt/<RELEASE>. Meanwhile, and if
the download fails (tried again after RETRY_AFTER), OMT In and OMT Out say so in their status
(Pending) and show or send nothing; the rest of the app runs. LUMENSYNTH_OMT_DOWNLOAD=0 turns
the download off (the tests do).

Where the library is looked for, first found wins:
  LUMENSYNTH_OMT_DIR       a folder holding it (a newer libomt, or one built from source)
  <settings>/omt/<RELEASE> the download
  libs/omt/<platform>      beside the code, running from source: tools/fetch_omt.py puts the
                           pinned release there (the tests' real-library checks use it)

The functions are declared here from libomt.h (release RELEASE), and only what OMT In and OMT Out
use. libomt keeps its logs in C:\\ProgramData\\OMT\\logs (Windows) or ~/.OMT/logs, and reads
~/.OMT/settings.xml (C:\\ProgramData\\OMT\\settings.xml), where a discovery server can be named
instead of DNS-SD: the host leaves both as libomt has them.
"""
import ctypes
import hashlib
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile

from . import settings

OMT_URL = "https://openmediatransport.org"
RELEASE = "v1.0.0.19"                           # libomtnet's binaries release downloaded
RELEASE_URL = ("https://github.com/openmediatransport/libomtnet/releases/download/v1.0.0.19/"
               "OpenMediaTransport.Binaries.Release.v1.0.0.19.zip")
SHA256 = "c62460174499dabe703e3e57372daf5f1dd95f890355d11e30052b9ed35bdac4"     # of that zip
ENV = "LUMENSYNTH_OMT_DIR"
DOWNLOAD_ENV = "LUMENSYNTH_OMT_DOWNLOAD"         # "0": never download
RETRY_AFTER = 60.0                              # s: a failed download is tried again after this
LICENSE = "LICENSE.txt"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# per platform: the folder in the release zip, the folder in libs/omt, and the files, libomt first
FILES = {"win32": ("Libraries/Winx64", "windows", ("libomt.dll", "libvmx.dll")),
         "darwin": ("Libraries/MacOS", "macos", ("libomt.dylib", "libvmx.dylib"))}

# libomt.h's enums
FRAME_VIDEO = 2
CODEC_UYVY, CODEC_BGRA, CODEC_UYVA = 0x59565955, 0x41524742, 0x41565955
QUALITY_DEFAULT = 0
COLOR_SPACE_BT709 = 709
FLAG_ALPHA, FLAG_PREMULTIPLIED, FLAG_PREVIEW = 2, 4, 8
FORMAT_BGRA = 2                                 # OMTPreferredVideoFormat_BGRA
RECEIVE_NONE, RECEIVE_PREVIEW = 0, 1            # OMTReceiveFlags
MAX_STRING = 1024
TICKS = 10_000_000                              # a Timestamp's units a second


class MediaFrame(ctypes.Structure):
    """libomt.h's OMTMediaFrame, field for field. Zeroed when made, as libomt asks."""
    _fields_ = [("Type", ctypes.c_int), ("Timestamp", ctypes.c_int64), ("Codec", ctypes.c_int),
                ("Width", ctypes.c_int), ("Height", ctypes.c_int), ("Stride", ctypes.c_int),
                ("Flags", ctypes.c_int), ("FrameRateN", ctypes.c_int), ("FrameRateD", ctypes.c_int),
                ("AspectRatio", ctypes.c_float), ("ColorSpace", ctypes.c_int),
                ("SampleRate", ctypes.c_int), ("Channels", ctypes.c_int), ("SamplesPerChannel", ctypes.c_int),
                ("Data", ctypes.c_void_p), ("DataLength", ctypes.c_int),
                ("CompressedData", ctypes.c_void_p), ("CompressedLength", ctypes.c_int),
                ("FrameMetadata", ctypes.c_void_p), ("FrameMetadataLength", ctypes.c_int)]


# name: (restype, argtypes). The instances are pointers (omt_send_t*, omt_receive_t*): void* here.
_P, _INT, _STR = ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p
SIGNATURES = {
    "omt_discovery_getaddresses": (ctypes.POINTER(ctypes.c_char_p), [ctypes.POINTER(_INT)]),
    "omt_send_create": (_P, [_STR, _INT]),
    "omt_send_destroy": (None, [_P]),
    "omt_send": (_INT, [_P, ctypes.POINTER(MediaFrame)]),
    "omt_send_connections": (_INT, [_P]),
    "omt_send_getaddress": (_INT, [_P, ctypes.c_char_p, _INT]),
    "omt_receive_create": (_P, [_STR, _INT, _INT, _INT]),
    "omt_receive_destroy": (None, [_P]),
    "omt_receive": (ctypes.POINTER(MediaFrame), [_P, _INT, _INT]),
    "omt_receive_setflags": (None, [_P, _INT]),
}

_UNSET = object()
_lib = _UNSET               # the loaded library, or the error loading it raised
_loading = threading.Lock()
_companions = []            # libvmx, loaded before libomt and kept loaded
_discovery = threading.Lock()   # omt_discovery_getaddresses's array lasts until its next call


class Missing(OSError):
    """libomt isn't on this computer (yet)."""


class Pending(RuntimeError):
    """libomt is being downloaded, or its download failed and is tried again later: asked again,
    the module may work. Its message is the module's status."""


def download_folder(environ=None):
    """Where the download keeps this platform's libomt and libvmx: the settings folder's
    omt/<RELEASE>."""
    return os.path.join(settings.config_dir(environ, create=False), "omt", RELEASE)


def candidates(platform=None, environ=None):
    """The folders libomt is looked for in on `platform`, in order (see the docstring)."""
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    folders = [environ[ENV]] if environ.get(ENV) else []
    folders.append(download_folder(environ))
    if platform in FILES:
        folders.append(os.path.join(ROOT, "libs", "omt", FILES[platform][1]))
    return folders


def library_path(platform=None, environ=None, exists=os.path.isfile):
    """The libomt file to load, or None where there is none."""
    platform = platform or sys.platform
    if platform not in FILES:
        return None
    name = FILES[platform][2][0]
    return next((os.path.join(f, name) for f in candidates(platform, environ)
                 if exists(os.path.join(f, name))), None)


def missing(error=None, module="OMT In"):
    """Why `module` (OMT In or OMT Out) can't work here, for its status; `error`: what loading
    libomt raised."""
    if sys.platform not in FILES:
        return f"{module} needs libomt, which has no release for this platform yet ({OMT_URL})"
    if error is not None and not isinstance(error, Missing):
        return f"{module} couldn't load libomt: {error}"
    return (f"{module} needs libomt, Open Media Transport's library, which this app downloads "
            f"when first used (turned off here: {DOWNLOAD_ENV}=0) ({OMT_URL})")


# --- the download
def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, path):
    with urllib.request.urlopen(url, timeout=60) as response, open(path, "wb") as f:
        while block := response.read(1 << 20):
            f.write(block)


def extract(zip_path, platform, target):
    """Take `platform`'s libomt and libvmx, and the licence, out of the release zip into `target`.
    Returns the files written."""
    inside, _, names = FILES[platform]
    os.makedirs(target, exist_ok=True)
    written = []
    with zipfile.ZipFile(zip_path) as z:
        for member, name in [(f"{inside}/{n}", n) for n in names] + [(LICENSE, LICENSE)]:
            path = os.path.join(target, name)
            with z.open(member) as src, open(path, "wb") as dst:
                shutil.copyfileobj(src, dst)
            written.append(path)
    return written


def fetch(target, platform=None, url=RELEASE_URL, expected=SHA256, zip_path=None, get=download):
    """Download the pinned release (or use `zip_path`), check its SHA-256, and put `platform`'s
    libomt and libvmx, with the licence, in `target`: all of them or, failing, none (made in a
    folder beside it, then renamed). Raises ValueError for a release that isn't the pinned one."""
    platform = platform or sys.platform
    parent = os.path.dirname(os.path.abspath(target))
    os.makedirs(parent, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent, prefix=".omt-") as tmp:
        if zip_path is None:
            zip_path = os.path.join(tmp, "release.zip")
            get(url, zip_path)
        got = sha256(zip_path)
        if got != expected:
            raise ValueError(f"the libomt release downloaded isn't the one expected (SHA-256 {got})")
        staging = os.path.join(tmp, "omt")
        extract(zip_path, platform, staging)
        shutil.rmtree(target, ignore_errors=True)
        os.replace(staging, target)
    return target


class _Download:
    """The one download of libomt, on a thread of its own: started by ensure(), asked again by it."""
    def __init__(self):
        self.lock = threading.Lock()
        self.thread = None
        self.failed = None          # (time.monotonic(), why) of the last failure

    def start(self, target):
        with self.lock:
            if self.thread is not None and self.thread.is_alive():
                return
            if self.failed is not None and time.monotonic() - self.failed[0] < RETRY_AFTER:
                return
            self.failed = None
            self.thread = threading.Thread(target=self._run, args=(target,), name="libomt download", daemon=True)
            self.thread.start()

    def _run(self, target):
        try:
            fetch(target)
        except Exception as e:
            with self.lock:
                self.failed = (time.monotonic(), str(e))

    def status(self, module):
        with self.lock:
            if self.failed is not None:
                return (f"{module} couldn't download libomt, Open Media Transport's library: "
                        f"{self.failed[1]} (tried again in a minute)")
            return (f"{module} is downloading libomt, Open Media Transport's library, from "
                    f"github.com/openmediatransport (once, about 36 MB)…")


_download = _Download()


def ensure(module="OMT In"):
    """libomt, loaded (load), downloading it first where it isn't here. Raises Pending while it
    downloads, or after its download failed until it is tried again; Missing where downloading
    is turned off (DOWNLOAD_ENV) or there's no release for this platform; OSError where it is
    here and won't load. Never waits for the download: the frame thread asks."""
    try:
        return load()
    except Missing as e:
        if sys.platform not in FILES or os.environ.get(DOWNLOAD_ENV) == "0":
            raise
        _download.start(download_folder())
        raise Pending(_download.status(module)) from e


def _declare(lib):
    for name, (restype, argtypes) in SIGNATURES.items():
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = restype, argtypes
    return lib


def load():
    """libomt, loaded once (ctypes.CDLL: calls let the GIL go) and its functions declared. Raises
    Missing while it isn't here (looked for again on every call: the download may bring it), or
    OSError where it is here and won't load (again on every call after)."""
    global _lib
    with _loading:
        if _lib is _UNSET:
            path = library_path()
            if path is None:
                raise Missing("libomt isn't here")
            try:
                # libomt loads libvmx by name (.NET's DllImport), which doesn't search the folder
                # it's in, nor os.add_dll_directory's: loaded first, by its path, it's found loaded
                folder = os.path.dirname(path)
                _companions[:] = [ctypes.CDLL(os.path.join(folder, n)) for n in FILES[sys.platform][2][1:]]
                _lib = _declare(ctypes.CDLL(path))
            except (OSError, AttributeError) as e:
                _lib = e if isinstance(e, OSError) else OSError(str(e))
        if isinstance(_lib, BaseException):
            raise _lib
        return _lib


def sources(lib):
    """The OMT sources found on the network now, as "HOSTNAME (Name)"."""
    count = ctypes.c_int(0)
    with _discovery:
        names = lib.omt_discovery_getaddresses(ctypes.byref(count))
        return [names[i].decode("utf-8", "replace") for i in range(count.value) if names[i]] if names else []


def sender_address(lib, sender):
    """A sender's name as receivers list it: "HOSTNAME (Name)"."""
    buffer = ctypes.create_string_buffer(MAX_STRING)
    lib.omt_send_getaddress(sender, buffer, MAX_STRING)
    return buffer.value.decode("utf-8", "replace")
