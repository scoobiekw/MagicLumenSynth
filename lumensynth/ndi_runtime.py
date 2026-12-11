"""The NDI runtime NDI In and NDI Out use: the one installed on this computer, never one shipped
in the app.

NDI® is a registered trademark of Vizrt NDI AB (https://ndi.video). NDI In receives and NDI Out
sends through cyndilib, whose wheels carry a copy of the NDI runtime. The NDI SDK's licence would make the whole
app's licence forbid modification and reverse engineering, which the GPL can't, so the app's builds
leave that copy out (build_lumensynth.bat) and NDI In and NDI Out use the NDI runtime installed on the
computer instead: the NDI 6 Runtime (https://ndi.link/NDIRedistV6), which NDI Tools also installs.
Running from source, cyndilib's own copy is used when no runtime is installed.

On Windows, the NDI 6 Runtime's installer sets NDI_RUNTIME_DIR_V6 to its folder; NDI Tools sets it
too. That folder goes on the DLL search path before cyndilib is imported, so cyndilib's modules
find Processing.NDI.Lib.x64.dll there.

The macOS build doesn't include NDI yet (cyndilib's macOS modules link to their own copy of the
runtime by path): NDI In and NDI Out say so there.
"""
import importlib
import os
import sys
import threading

RUNTIME_URL = "https://ndi.link/NDIRedistV6"         # the NDI 6 Runtime's download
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


def runtime_folder(environ=None, exists=os.path.isfile):
    """The folder of the NDI runtime installed on this Windows computer, or None."""
    environ = os.environ if environ is None else environ
    folders = [environ.get(name) for name in ENV] + list(FOLDERS)
    return next((f for f in folders if f and exists(os.path.join(f, DLL))), None)


def missing(error=None, module="NDI In"):
    """Why `module` (NDI In or NDI Out) can't work here, for its status; `error`: what importing
    cyndilib raised."""
    if getattr(sys, "frozen", False) and sys.platform == "darwin":
        return f"{module} isn't in the macOS app yet"
    folder = None if _prepared is _UNSET else _prepared
    if folder is not None and "procedure could not be found" in str(error):
        # cyndilib calls functions an older runtime lacks (NDI Tools 6.1 installs 6.1.1)
        return (f"{module} needs a newer NDI runtime than this computer's ({folder}): "
                f"install the NDI 6 Runtime, {MIN_VERSION} or later: {RUNTIME_URL}")
    return f"{module} needs the NDI 6 Runtime, installed on this computer: {RUNTIME_URL}"


def prepare():
    """Make the installed NDI runtime the one cyndilib loads; call before importing cyndilib.
    Returns the runtime's folder, or None (cyndilib's own copy, running from source, or none)."""
    global _prepared
    if _prepared is not _UNSET:
        return _prepared
    folder = runtime_folder() if sys.platform == "win32" else None
    if folder is not None:
        os.add_dll_directory(folder)
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        # cyndilib adds its own bin folder to the DLL search path on import, and that fails
        # where the folder isn't there: the build leaves the runtime in it out.
        os.makedirs(os.path.join(sys._MEIPASS, "cyndilib", "wrapper", "bin"), exist_ok=True)
    _prepared = folder
    return folder


def load():
    """Prepare the runtime and import cyndilib's modules (MODULES), one thread at a time; call
    before importing from cyndilib (NDI In's finder and receivers, and NDI Out's senders, each
    open on a thread of their own). Raises ImportError or OSError where cyndilib or the runtime
    is missing."""
    with _loading:
        prepare()
        for name in MODULES:
            importlib.import_module(name)
