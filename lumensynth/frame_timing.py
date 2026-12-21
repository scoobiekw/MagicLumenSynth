"""The frame thread's standing with Windows' scheduler (#703): steadier frame starts under load.

frame_thread() is a context manager run_live wraps its frames in, on the frame thread. It
registers the thread as an MMCSS "Games" task (avrt.dll), which Windows' multimedia scheduler
runs ahead of normal threads for most of each period, and falls back to the thread's highest
normal priority (SetThreadPriority) where MMCSS isn't available. On a fully loaded PC this took
late frames from about 1 in 15 to none (docs/research/render-performance.md, "Addendum,
2026-12-21"). It never raises the process's priority class: #718 found MIDI ports had left the
process high, which lagged USB keyboards. Windows only, and quiet: elsewhere, or when a call
fails, the frames run as they are."""
import contextlib
import ctypes
import sys

MMCSS_TASK = "Games"            # a task in HKLM\...\Multimedia\SystemProfile\Tasks
THREAD_PRIORITY_HIGHEST = 2     # the fallback: the highest priority of a normal process's threads


def _dll(name):
    """A private handle on a Windows DLL (its own argtypes, never windll's shared ones), or None."""
    if sys.platform != "win32":
        return None
    try:
        return ctypes.WinDLL(name, use_last_error=True)
    except OSError:
        return None


@contextlib.contextmanager
def frame_thread(kernel32=None, avrt=None):
    """Raise the calling thread for the duration; yields how: "mmcss", "priority" or None."""
    done, undo = None, None
    for raise_it, dll in ((_mmcss, avrt or _dll("avrt")), (_priority, kernel32 or _dll("kernel32"))):
        try:
            done, undo = raise_it(dll) if dll is not None else (None, None)
        except (AttributeError, OSError):       # a missing function or service
            done, undo = None, None
        if done:
            break
    try:
        yield done
    finally:
        if undo is not None:
            with contextlib.suppress(AttributeError, OSError):
                undo()


def _mmcss(avrt):
    avrt.AvSetMmThreadCharacteristicsW.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_ulong)]
    avrt.AvSetMmThreadCharacteristicsW.restype = ctypes.c_void_p
    avrt.AvRevertMmThreadCharacteristics.argtypes = [ctypes.c_void_p]
    index = ctypes.c_ulong(0)
    handle = avrt.AvSetMmThreadCharacteristicsW(MMCSS_TASK, ctypes.byref(index))
    if not handle:
        return None, None
    return "mmcss", lambda: avrt.AvRevertMmThreadCharacteristics(handle)


def _priority(k):
    k.GetCurrentThread.restype = ctypes.c_void_p
    k.GetThreadPriority.argtypes = [ctypes.c_void_p]
    k.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
    thread = k.GetCurrentThread()
    before = k.GetThreadPriority(thread)
    if not k.SetThreadPriority(thread, THREAD_PRIORITY_HIGHEST):
        return None, None
    return "priority", lambda: k.SetThreadPriority(k.GetCurrentThread(), before)
