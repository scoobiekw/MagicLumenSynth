"""NDI In's receiver (lumensynth/ndi_receive.py, receives.NdiReceiver): one that goes holds up no frame,
none is left behind, and none shows another's picture. Mostly on a stand-in for the NDI library, whose
destroying takes as long as the test says; the test of the freeze itself is on the real one, sending to
itself, and skips where no source shows up (no network)."""
import ctypes
import gc
import os
import sys
import threading
import time
import types
from fractions import Fraction

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import ndi_receive  # noqa: E402
from lumensynth import ndi_runtime  # noqa: E402
from lumensynth.receives import NdiReceiver  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def rig(*sources):
    """A patch of an NDI In for each of `sources`: in1, in2, ..."""
    return {"instances": [{"id": f"in{n + 1}", "module": "ndi_in", "params": {"source": s, "fit": "stretch"}}
                          for n, s in enumerate(sources)], "connections": []}


class Library:
    """Stands in for the NDI library: each source sends a flat picture, `colours`[its name]. `calls` are
    those that make or end a receiver, as (call, handle); destroying one waits for `may_go`."""

    def __init__(self, colours):
        self.colours, self.calls, self.may_go = colours, [], threading.Event()
        self.may_go.set()
        self.connected, self.held, self.pixels, self.ptz = {}, set(), {}, []
        self._next = iter(range(1, 1000))

    def sources(self):
        return {name: f"192.0.2.{n}:5961" for n, name in enumerate(self.colours)}

    def _made(self, call):
        handle = next(self._next)
        self.calls.append((call, handle))
        return handle

    def NDIlib_recv_create_v3(self, create):
        assert create._obj.color_format == 2 and create._obj.bandwidth == 100
        return self._made("make")

    def NDIlib_framesync_create(self, handle):
        self.connected[handle + 1] = None
        return self._made("sync")                   # the handle after its receiver's

    def NDIlib_recv_connect(self, handle, source):
        name = source._obj.name.decode()
        assert source._obj.url.decode() == self.sources()[name]
        self.connected[handle + 1] = name

    def NDIlib_framesync_capture_video(self, sync, frame, _):
        assert ("unsync", sync) not in self.calls and sync not in self.held
        name = self.connected[sync]
        if name is not None:
            w, h, stride = 8, 4, 40                 # wider rows than the picture's
            rows = self.pixels[sync] = np.zeros((h, stride), np.uint8)
            rows[:, :4 * w] = np.tile(np.uint8(self.colours[name]), w)
            f = frame._obj
            f.xres, f.yres, f.stride, f.data, f.timestamp = w, h, stride, rows.ctypes.data, time.perf_counter_ns()
            self.held.add(sync)

    def NDIlib_framesync_free_video(self, sync, _):
        self.held.remove(sync)

    def NDIlib_framesync_destroy(self, sync):
        assert sync not in self.held                # its last frame is given back first
        self.calls.append(("unsync", sync))

    def NDIlib_recv_destroy(self, handle):
        self.may_go.wait(10)
        self.calls.append(("destroy", handle))

    def NDIlib_recv_ptz_is_supported(self, handle):
        return True

    def NDIlib_recv_ptz_pan_tilt_speed(self, handle, *speeds):
        self.ptz.append((handle, speeds))
        return True

    def count(self, call):
        return sum(1 for c, _ in self.calls if c == call)


@pytest.fixture
def ndi(monkeypatch):
    lib = Library({"CAM (Red)": (255, 0, 0, 255), "CAM (Blue)": (0, 0, 255, 255)})
    monkeypatch.setattr(ndi_receive, "library", lambda: lib)
    monkeypatch.setattr(ndi_runtime, "load", lambda: None)
    monkeypatch.setattr(ndi_runtime, "Finder", lambda: types.SimpleNamespace(sources=lib.sources, close=lambda: None))
    yield lib
    lib.may_go.set()
    NdiReceiver.settle()


def frames(host, until, seconds=5):
    """Run frames until until(); the longest, s."""
    longest, end = 0.0, time.monotonic() + seconds
    while not until():
        assert time.monotonic() < end, host.status()["sources"]
        start = time.perf_counter()
        host.set_time(start)
        host.run_frame()
        longest = max(longest, time.perf_counter() - start)
        time.sleep(0.001)
    return longest


def shows(host, colour, inst="in1"):
    return lambda: np.allclose(host.read_output(inst)[2, 4], np.array(colour) / 255, atol=0.02)


RED, BLUE, NOTHING = (255, 0, 0, 255), (0, 0, 255, 255), (0, 0, 0, 0)


def test_no_frame_waits_for_a_receiver_that_goes(ctx, ndi):
    with Host((16, 8), ctx=ctx) as host:
        host.load_patch(rig("Red"))
        host.watch(["in1"])
        frames(host, shows(host, RED))
        ndi.may_go.clear()                                  # from here on, destroying one hangs
        host.apply_control_message("/lumensynth/in1/source", ["Blue"])
        assert frames(host, shows(host, BLUE)) < 1
        host.load_patch(rig())
        assert frames(host, lambda: ndi.count("unsync") == 2) < 1       # both are being destroyed
        assert not host.receives.receivers and ndi.count("destroy") == 0
        ndi.may_go.set()
        frames(host, lambda: ndi.count("destroy") == 2)


def test_changing_source_again_and_again_leaves_no_receiver_and_shows_no_old_picture(ctx, ndi):
    with Host((16, 8), ctx=ctx) as host:
        host.load_patch(rig("Red"))
        host.watch(["in1"])
        frames(host, shows(host, RED))
        for n in range(10):
            source, colour, old = (("Blue", BLUE, RED), ("Red", RED, BLUE))[n % 2]
            host.apply_control_message("/lumensynth/in1/source", [source])
            host.set_time(time.perf_counter())
            host.run_frame()
            for _ in range(n % 4):                          # some changed again before they show
                assert not shows(host, old)()
                host.run_frame()
        frames(host, shows(host, colour))
        for _ in range(5):                                  # taken out and put back
            host.load_patch(rig())
            host.run_frame()
            host.load_patch(rig("Red"))
            host.watch(["in1"])
            host.run_frame()
            assert shows(host, RED)() or shows(host, NOTHING)()
        frames(host, shows(host, RED))
        frames(host, lambda: ndi.count("destroy") == ndi.count("make") - 1)
        assert len(host.receives.receivers) == 1
    made = [h for call, h in ndi.calls if call == "make"]
    assert sorted(h for call, h in ndi.calls if call == "destroy") == made          # each once, the last at the end
    assert all(ndi.calls.index(("unsync", h + 1)) < ndi.calls.index(("destroy", h)) for h in made)


def test_quitting_lets_every_source_go_and_doesnt_wait_for_one_that_hangs(ctx, ndi, monkeypatch):
    with Host((16, 8), ctx=ctx) as host:
        host.load_patch(rig("Red", "Blue"))
        host.watch(["in1", "in2"])
        frames(host, lambda: shows(host, RED)() and shows(host, BLUE, "in2")())
    assert ndi.count("destroy") == ndi.count("make") == 2
    monkeypatch.setattr(NdiReceiver, "SETTLE", 0.2)
    with Host((16, 8), ctx=ctx) as host:
        host.load_patch(rig("Red", "Blue"))
        host.watch(["in1", "in2"])
        frames(host, lambda: shows(host, RED)() and shows(host, BLUE, "in2")())
        ndi.may_go.clear()
        start = time.perf_counter()
    assert 0.15 < time.perf_counter() - start < 1.5 and ndi.count("unsync") == 4


def test_a_ptz_command_after_its_receiver_went_is_refused_not_sent(ndi):
    receiver = ndi_receive.Receiver()
    assert receiver.ptz.pan_and_tilt(-0.5, 0.25) is True
    with pytest.raises(ValueError):
        receiver.ptz.pan_and_tilt(1.5, 0)
    receiver.destroy()
    receiver.destroy()
    assert receiver.ptz.pan_and_tilt(0.0, 0.0) is False
    assert ndi.ptz == [(1, (-0.5, 0.25))] and ndi.count("destroy") == 1


def test_the_real_library_has_every_call():
    """The structures' sizes are the 64-bit C ones (Processing.NDI.structs.h, Recv.h)."""
    pytest.importorskip("cyndilib")
    try:
        ndi_runtime.load()
    except (ImportError, OSError) as e:
        pytest.skip(f"no NDI runtime: {e}")
    assert ndi_receive.library().NDIlib_recv_destroy.restype is None
    assert ctypes.sizeof(ndi_receive._Create) == 40 and ctypes.sizeof(ndi_receive._Video) == 72


def test_an_ndi_source_that_goes_freezes_nothing(ctx):
    """On NDI itself: cyndilib's receiver, destroyed by the garbage collector, stopped every thread of
    the app for about 0.45 s, some time after its NDI In went."""
    sending = pytest.importorskip("cyndilib.sender")
    frame = pytest.importorskip("cyndilib.video_frame").VideoSendFrame()
    sender = sending.Sender("LumenSynth test goes")
    frame.set_resolution(64, 32)
    frame.set_frame_rate(Fraction(30))
    frame.set_fourcc(pytest.importorskip("cyndilib.wrapper.ndi_structs").FourCC.RGBA)
    sender.set_video_frame(frame)
    sender.open()
    picture, longest, stalls, stop = np.full(64 * 32 * 4, 255, np.uint8), [0.0], [], threading.Event()

    def watch():
        last = time.perf_counter()
        while not stop.wait(0.001):
            now = time.perf_counter()
            longest[0], last = max(longest[0], now - last), now
    watching = threading.Thread(target=watch, daemon=True)
    try:
        with Host((16, 8), ctx=ctx) as host:
            def run(until, seconds):
                end = time.monotonic() + seconds
                while not until() and time.monotonic() < end:
                    sender.write_video_async(picture)
                    host.set_time(time.perf_counter())
                    host.run_frame()
                    time.sleep(0.01)
            host.load_patch(rig("LumenSynth test goes"))
            host.watch(["in1"])
            run(shows(host, (255, 255, 255, 255)), 15)
            if not shows(host, (255, 255, 255, 255))():
                pytest.skip(f"no NDI source found on this computer's network: {host.status()['sources']}")
            gc.collect()
            watching.start()
            for _ in range(3):
                host.load_patch(rig("LumenSynth test goes"))
                host.watch(["in1"])
                run(shows(host, (255, 255, 255, 255)), 5)
                longest[0] = 0.0
                host.load_patch(rig())
                run(lambda: False, 0.1)
                gc.collect()                                # as it does by itself, some time later
                run(lambda: False, 0.1)
                stalls.append(longest[0])
    finally:
        stop.set()
        sender.close()
    assert min(stalls) < 0.15, stalls                       # it froze each time; a busy computer doesn't
