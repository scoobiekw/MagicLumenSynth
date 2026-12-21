"""The frame thread's standing with Windows' scheduler (scoobiekw/MagicLumenSynth#703).

frame_timing registers the frame thread as an MMCSS "Games" task, falling back to the thread's
highest priority, on Windows only, and quietly does nothing when a call fails or elsewhere. It
never touches the process's priority class (#718's keyboard lag)."""
import ctypes
import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import frame_timing  # noqa: E402
from lumensynth import live  # noqa: E402


class Fn:
    """A DLL function: records its calls, returns `result` (or raises it)."""

    def __init__(self, result=1):
        self.result, self.calls = result, []

    def __call__(self, *args):
        self.calls.append(args)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class Dll:
    def __init__(self, **fns):
        self.__dict__.update(fns)


def avrt(handle=1234):
    return Dll(AvSetMmThreadCharacteristicsW=Fn(handle), AvRevertMmThreadCharacteristics=Fn(1))


def kernel32(set_priority=1, before=0):
    return Dll(GetCurrentThread=Fn(-2), GetThreadPriority=Fn(before), SetThreadPriority=Fn(set_priority))


def test_the_frames_run_as_an_mmcss_games_task_reverted_even_when_they_fail():
    a, k = avrt(), kernel32()
    with pytest.raises(RuntimeError):
        with frame_timing.frame_thread(kernel32=k, avrt=a) as done:
            assert done == "mmcss"
            assert a.AvSetMmThreadCharacteristicsW.calls[0][0] == "Games"
            raise RuntimeError("a frame failed")
    assert a.AvRevertMmThreadCharacteristics.calls == [(1234,)]
    assert k.SetThreadPriority.calls == []                  # MMCSS took it: no fallback


@pytest.mark.parametrize("refusing", [avrt(handle=None), Dll(),
                                      Dll(AvSetMmThreadCharacteristicsW=Fn(OSError("no MMCSS service")),
                                          AvRevertMmThreadCharacteristics=Fn(1))],
                         ids=["refused", "missing", "failing"])
def test_without_mmcss_the_thread_gets_its_highest_priority_and_it_is_put_back(refusing):
    k = kernel32(before=0)
    with frame_timing.frame_thread(kernel32=k, avrt=refusing) as done:
        assert done == "priority"
        assert k.SetThreadPriority.calls == [(-2, 2)]       # THREAD_PRIORITY_HIGHEST
    assert k.SetThreadPriority.calls[-1] == (-2, 0)


def test_when_nothing_takes_the_frames_run_as_they_are():
    k = kernel32(set_priority=0)
    with frame_timing.frame_thread(kernel32=k, avrt=avrt(handle=None)) as done:
        assert done is None
    assert k.SetThreadPriority.calls == [(-2, 2)]           # refused, so not put back
    with frame_timing.frame_thread(kernel32=Dll(), avrt=Dll()) as done:
        assert done is None


def test_nothing_happens_off_windows(monkeypatch):
    monkeypatch.setattr(frame_timing.sys, "platform", "linux")
    with frame_timing.frame_thread() as done:
        assert done is None


def test_run_live_raises_its_thread_for_the_frames_and_puts_it_back(monkeypatch):
    events = []

    class Raise:
        def __enter__(self):
            events.append("raised")

        def __exit__(self, *exc):
            events.append("put back")

    class Host:
        lock, frame_due, time = threading.Lock(), False, 0.0

        def set_time(self, t):
            pass

        def run_frame(self):
            events.append("frame")

        def present(self):
            pass

        def status(self):
            return {"errors": {}, "outputs": {}}

    monkeypatch.setattr(live.frame_timing, "frame_thread", Raise)
    frames, _ = live.run_live(Host(), seconds=0.05, fps=60)
    assert frames >= 2
    assert events[0] == "raised" and events[-1] == "put back"
    assert events.count("raised") == 1 and set(events[1:-1]) == {"frame"}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own scheduler")
def test_on_windows_the_thread_is_raised_and_put_back_and_the_process_class_kept():
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentThread.restype = k.GetCurrentProcess.restype = ctypes.c_void_p
    k.GetThreadPriority.argtypes = k.GetPriorityClass.argtypes = [ctypes.c_void_p]
    seen = {}

    def frame_thread():
        thread, process = k.GetCurrentThread(), k.GetCurrentProcess()
        seen["class"] = k.GetPriorityClass(process)
        seen["before"] = k.GetThreadPriority(thread)
        with frame_timing.frame_thread() as done:
            seen["done"] = done
            seen["during"] = k.GetThreadPriority(thread)
            seen["class during"] = k.GetPriorityClass(process)
        seen["after"] = k.GetThreadPriority(thread)

    t = threading.Thread(target=frame_thread)
    t.start()
    t.join()
    assert seen["done"] in ("mmcss", "priority")
    assert seen["during"] > seen["before"]
    assert seen["after"] == seen["before"]
    assert seen["class during"] == seen["class"]
