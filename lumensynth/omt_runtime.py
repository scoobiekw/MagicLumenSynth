"""libomt, the Open Media Transport library OMT In and OMT Out use, through ctypes (scoobiekw/MagicLumenSynth#610).

Open Media Transport (https://openmediatransport.org) is an open, MIT-licensed protocol for video
over a LAN: a sender encodes with the VMX codec (4:2:2 with alpha) and receivers connect to it over
TCP; sources are found with DNS-SD and named "HOSTNAME (Name)". libomt is its C library (libomt.h),
a .NET NativeAOT build of libomtnet that needs no .NET installed, and it loads libvmx, the codec,
by name when it first encodes or decodes: load() loads libvmx first, by its path, so that is
found. Both are MIT, so the builds bundle them (THIRD_PARTY_NOTICES.md): the Windows build
libomt.dll (the release's) and libvmx.dll (built from source with MSVC by tools/build_libvmx.py,
not the release's, which Intel's compiler built), the macOS build the release's libomt.dylib and
libvmx.dylib (one universal file each, arm64 and x86_64). Linux has no released binaries.

Where the library is looked for, first found wins:
  LUMENSYNTH_OMT_DIR   a folder holding it (a newer libomt, or one built from source)
  the build's own copy  omt/ inside the app (build_lumensynth.bat, build_lumensynth_mac.sh)
  libs/omt/<platform>  beside the code, running from source: tools/fetch_omt.py puts the pinned
                       release there (RELEASE, SHA256), checked, and on Windows builds libvmx
Without it, OMT In and OMT Out say so (missing) and show or send nothing; the rest of the app runs.

The functions are declared here from libomt.h (release RELEASE), and only what OMT In and OMT Out
use. libomt keeps its logs in C:\\ProgramData\\OMT\\logs (Windows) or ~/.OMT/logs, and reads
~/.OMT/settings.xml (C:\\ProgramData\\OMT\\settings.xml), where a discovery server can be named
instead of DNS-SD: the host leaves both as libomt has them.
"""
import ctypes
import os
import sys
import threading

OMT_URL = "https://openmediatransport.org"
RELEASE = "v1.0.0.19"                           # libomtnet's binaries release the builds bundle
RELEASE_URL = ("https://github.com/openmediatransport/libomtnet/releases/download/v1.0.0.19/"
               "OpenMediaTransport.Binaries.Release.v1.0.0.19.zip")
SHA256 = "c62460174499dabe703e3e57372daf5f1dd95f890355d11e30052b9ed35bdac4"     # of that zip
ENV = "LUMENSYNTH_OMT_DIR"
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
    """libomt isn't on this computer, or won't load."""


def candidates(platform=None, environ=None, frozen=None, meipass=None):
    """The folders libomt is looked for in on `platform`, in order (see the docstring)."""
    platform = platform or sys.platform
    environ = os.environ if environ is None else environ
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    folders = [environ[ENV]] if environ.get(ENV) else []
    if frozen:
        folders.append(os.path.join(meipass or getattr(sys, "_MEIPASS", ""), "omt"))
    if platform in FILES:
        folders.append(os.path.join(ROOT, "libs", "omt", FILES[platform][1]))
    return folders


def library_path(platform=None, environ=None, frozen=None, meipass=None, exists=os.path.isfile):
    """The libomt file to load, or None where there is none."""
    platform = platform or sys.platform
    if platform not in FILES:
        return None
    name = FILES[platform][2][0]
    return next((os.path.join(f, name) for f in candidates(platform, environ, frozen, meipass)
                 if exists(os.path.join(f, name))), None)


def missing(error=None, module="OMT In"):
    """Why `module` (OMT In or OMT Out) can't work here, for its status; `error`: what loading
    libomt raised."""
    if sys.platform not in FILES:
        return f"{module} needs libomt, which has no release for this platform yet ({OMT_URL})"
    if getattr(sys, "frozen", False):
        return f"{module} couldn't load the libomt this app carries: {error}"
    if error is not None and not isinstance(error, Missing):
        return f"{module} couldn't load libomt: {error}"
    return f"{module} needs libomt: run python tools/fetch_omt.py ({OMT_URL})"


def _declare(lib):
    for name, (restype, argtypes) in SIGNATURES.items():
        fn = getattr(lib, name)
        fn.restype, fn.argtypes = restype, argtypes
    return lib


def load():
    """libomt, loaded once (ctypes.CDLL: calls let the GIL go) and its functions declared. Raises
    Missing, or OSError where it is there and won't load; again on every call after a failure."""
    global _lib
    with _loading:
        if _lib is _UNSET:
            path = library_path()
            try:
                if path is None:
                    raise Missing("libomt isn't here")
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
