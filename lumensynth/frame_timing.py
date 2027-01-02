"""The frame thread's standing with Windows' scheduler (#703), and its CPU time (ThreadCpu).

frame_thread(), for steadier frame starts under load, is a context manager run_live wraps its frames in, on the frame thread. It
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
import time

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


def _cycles():
    """(QueryThreadCycleTime, the calling thread's constant handle), on Windows."""
    k = ctypes.PyDLL("kernel32")                # keeps the GIL: letting it go for a call this short
    k.GetCurrentThread.restype = ctypes.c_void_p    # can cost the wait to have it back
    k.QueryThreadCycleTime.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint64)]
    return k.QueryThreadCycleTime, k.GetCurrentThread()


_QUERY, _THREAD = _cycles() if sys.platform == "win32" else (None, None)


def thread_count():
    """The calling thread's CPU time so far, in the unit of ThreadCpu.count: any thread's own, where a
    ThreadCpu is one thread's. What another thread's ThreadCpu.seconds() makes seconds of."""
    if _QUERY is None:
        return time.thread_time()
    into = ctypes.c_uint64()
    _QUERY(_THREAD, ctypes.byref(into))
    return into.value


class ThreadCpu:
    """The calling thread's CPU time in seconds, from Windows' cycle counter (time.thread_time
    there moves in 15.6 ms steps); elsewhere time.thread_time. Made on the thread it is for, which
    it keeps busy for about `spin` seconds to learn how many cycles a second of it is."""

    def __init__(self, spin=0.25):
        self.per_second = None
        if sys.platform == "win32":
            self._cycles = ctypes.c_uint64()
            self._query, self._thread, self._into = _QUERY, _THREAD, ctypes.byref(self._cycles)
            t = self._tick()                            # spin: this thread's cycles per second of its own
            a = self.count()                            # CPU time, from one step of its coarse clock to
            end = t                                     # another, so time it was kept off the CPU isn't counted
            while end - t < spin:
                end = self._tick()
            self.per_second = (self.count() - a) / (end - t)

    @staticmethod
    def _tick():
        """Spin until time.thread_time steps; the new value."""
        t = time.thread_time()
        while True:
            now = time.thread_time()
            if now != t:
                return now

    def count(self):
        """The thread's CPU time so far, in a unit of its own: seconds() makes seconds of it."""
        if self.per_second is None and sys.platform != "win32":
            return time.thread_time()
        self._query(self._thread, self._into)           # (GetCurrentThread's is a constant: this thread)
        return self._cycles.value

    def seconds(self, count):
        return count / self.per_second if self.per_second else count

    def now(self):
        return self.seconds(self.count())
