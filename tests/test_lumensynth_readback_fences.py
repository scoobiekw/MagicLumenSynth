"""Readbacks that never stall the frame (#704): the Tracker's and the Key's small frames are mapped
before the frame draws anything (Graph.run), and only once a fence says the GPU is done with them
(gl_sync.py); one not done is passed over a frame, the last picture kept, and mapped anyway the
frame after. The Viewers' and the thumbnails' readbacks (preview.py) do the same, and every path
reuses its pixel buffers. A stand-in for the fences decides when the GPU is "done". They skip
without an OpenGL 3.3 context."""
import _ctypes
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import gl_sync  # noqa: E402
from lumensynth import tracking  # noqa: E402
from lumensynth.live import to_srgb8  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.readback import Readback  # noqa: E402
from lumensynth.viewer_feed import GpuReadback  # noqa: E402

MODULES = [MODULES_DIR, os.path.join(ROOT, "tests", "lumensynth_modules")]


class FakeFences:
    """Stands in for gl_sync.Fences: the GPU is done with every fence while `ready`."""

    def __init__(self):
        self.ready, self.made, self.deleted = True, 0, 0

    def fence(self):
        self.made += 1
        return object()

    def done(self, sync):
        if self.ready:
            self.deleted += 1
        return self.ready

    def delete(self, sync):
        self.deleted += 1


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def fences(monkeypatch):
    fake = FakeFences()
    monkeypatch.setattr(gl_sync, "fences", lambda: fake)
    return fake


def speckle_host(ctx, extra=()):
    host = Host((64, 32), ctx=ctx, module_dirs=MODULES)
    host.load_patch({"instances": [{"id": "speckle1", "module": "speckle"}, *extra],
                     "wires": [{"from": ["speckle1", "picture"], "to": [e["id"], "picture"]} for e in extra]})
    host.watch(["speckle1"])
    return host


def frame(host):
    host.set_time(host.time + 1 / 60)
    host.run_frame()


def test_the_fences_answer_without_waiting_and_pass_once_the_gpu_is_done(ctx):
    f = gl_sync.Fences()
    if not f.ok:
        pytest.skip("no GL fences on this driver")
    sync = f.fence()
    f.done(sync)                            # done or not, it answers at once
    sync = f.fence()
    ctx.finish()
    assert f.done(sync)


def test_a_readback_maps_before_the_frames_draws_once_its_fence_passes(ctx, fences):
    with speckle_host(ctx) as host:
        frame(host)
        rb = Readback(host.graph)
        texture = host.graph.instances["speckle1"].outputs["picture"].texture
        assert rb.read(texture, 0) == 1 and rb.take() is None           # nothing mapped yet
        mapped = []
        inner = rb.collect
        rb.collect = lambda: (mapped.append(host.graph.runs.get("speckle1")), inner())
        runs = host.graph.runs.get("speckle1")
        frame(host)
        assert mapped == [runs]                     # before this frame's passes ran
        small = rb.take()
        want = to_srgb8(host.read_output("speckle1"))[..., 2::-1]     # BGR, top row first (a still picture)
        assert rb.taken == 1 and np.abs(small.astype(int) - want.astype(int)).max() <= 1
        assert rb.take() is None                    # once
        rb.release()
        assert rb not in host.graph.readbacks


def test_a_readback_not_done_is_passed_over_a_frame_and_then_mapped_anyway(ctx, fences):
    with speckle_host(ctx) as host:
        frame(host)
        rb = Readback(host.graph)
        texture = host.graph.instances["speckle1"].outputs["picture"].texture
        rb.read(texture, 0)
        fences.ready = False
        frame(host)                                 # due, not done: passed over
        assert rb.take() is None and len(rb.flight) == 1
        assert rb.read(texture, 0) == 2             # the other buffer
        assert rb.read(texture, 0) is None          # both waiting: no third read
        frame(host)                                 # the first is overdue: mapped anyway
        assert rb.take() is not None and rb.taken == 1 and len(rb.flight) == 1
        fences.ready = True
        frame(host)
        assert rb.take() is not None and rb.taken == 2 and rb.flight == []
        assert fences.made == fences.deleted == 2   # every fence forgotten
        rb.release()


def test_a_readback_takes_the_newest_done_and_drops_the_older_unmapped(ctx, fences):
    with speckle_host(ctx) as host:
        frame(host)
        rb = Readback(host.graph)
        texture = host.graph.instances["speckle1"].outputs["picture"].texture
        rb.read(texture, 0)
        fences.ready = False
        frame(host)
        rb.read(texture, 0)
        fences.ready = True
        frame(host)
        assert rb.take() is not None and rb.taken == 2 and rb.flight == []
        rb.release()


def test_readbacks_reuse_their_two_pixel_buffers(ctx, fences):
    with speckle_host(ctx) as host:
        frame(host)
        rb = Readback(host.graph)
        made = list(rb.buffers)
        texture = host.graph.instances["speckle1"].outputs["picture"].texture
        used = set()
        for n in range(10):
            fences.ready = n % 3 != 0               # now and then not done
            rb.read(texture, 0)
            used |= {id(buffer) for _, buffer, _, _ in rb.flight}
            frame(host)
            rb.take()
        assert rb.buffers == made and used == {id(b) for b in made}
        rb.release()


def test_the_tracker_keeps_its_last_frame_while_the_gpu_is_behind_and_measures_the_same(ctx, fences):
    tracker = {"id": "tracker1", "module": "tracker", "params": {"key": "brightness", "auto": True}}
    with speckle_host(ctx, [tracker]) as host:
        for _ in range(3):
            frame(host)
        service = host.graph.instances["tracker1"].services[0]
        last = service.last_frame
        assert last is not None
        fences.ready = False
        frame(host)
        assert service.last_frame is last           # passed over: the last picture kept
        frame(host)
        assert service.last_frame is not last       # overdue: mapped anyway
        fences.ready = True
        frame(host)
        # what it measures from is the picture itself, shrunk as tracking.shrink shrinks it
        want = tracking.shrink(to_srgb8(host.read_output("speckle1"))[..., 2::-1].copy())
        assert np.abs(service.last_frame.astype(int) - want.astype(int)).max() <= 1


def test_the_viewers_readback_not_done_is_passed_over_a_frame_then_read(ctx, fences):
    with speckle_host(ctx) as host:
        frame(host)
        reader = GpuReadback(ctx)
        reader.request(host.graph, {"v": ("speckle1", (64, 32), "picture")}, 1)
        fences.ready = False
        assert reader.ready(2) == []                # due, not done: the page keeps its last
        [(key, size, data, asked)] = reader.ready(3)    # overdue: read anyway
        assert (key, asked) == ("v", 1) and len(data) == 64 * 32 * 3
        fences.ready = True
        reader.request(host.graph, {"v": ("speckle1", (64, 32), "picture")}, 3)
        assert len(reader.ready(4)) == 1
        reader.release()


def test_thumbnails_not_done_wait_for_the_next_collect(ctx, fences):
    with speckle_host(ctx) as host:
        frame(host)
        reader = GpuReadback(ctx)
        previews = reader.previews
        previews.request(host.graph, {"speckle1": ("speckle1", (32, 16))}, 5)
        fences.ready = False
        assert previews.collect(6) == {} and len(previews.pending) == 1
        assert set(previews.collect(7)) == {"speckle1"} and previews.pending == []
        previews.request(host.graph, {"speckle1": ("speckle1", (32, 16))}, 8)
        assert set(previews.collect()) == {"speckle1"}  # no frame: all, as the Shader manager's
        reader.release()


def test_a_fence_lookup_that_finds_none_is_asked_again(monkeypatch):
    """No context current where fences() was first asked (another thread, say): it doesn't keep
    that answer, so the frame thread's later readbacks still get fences."""
    monkeypatch.setattr(gl_sync, "_shared", None)
    found = iter([None, ("fence", "wait", "delete")])
    monkeypatch.setattr(gl_sync, "_functions", lambda: next(found))
    assert not gl_sync.fences().ok
    assert gl_sync.fences().ok and gl_sync.fences() is gl_sync.fences()


def test_flow_after_a_skipped_readback_is_a_frames_worth():
    """A Tracker's flow is per frame: from a frame two frames before (a readback skipped between)
    it reads half what the same movement reads in one."""
    pytest.importorskip("cv2")
    rng = np.random.default_rng(3)
    base = rng.random((60, 160))
    base = (base + np.roll(base, 1, 1) + np.roll(base, 1, 0)) / 3          # some texture to follow
    moved = np.roll(base, 2, axis=1)                                         # 2 px to the right
    one = tracking.flow(base, moved, (0.0, 0.0, 1.0))
    two = tracking.flow(base, moved, (0.0, 0.0, 1.0), frames=2)
    assert one[0] > 0.05 and abs(two[0] - one[0] / 2) < 1e-6 and abs(two[2] - one[2] / 2) < 1e-6


def test_gl_is_called_without_letting_go_of_the_interpreter(ctx):
    """Another thread, busy, would take it for up to 5 ms at each call (HAP's upload makes three a frame)."""
    found = gl_sync.functions({"glFenceSync": gl_sync._PROTOS["glFenceSync"]})
    if found is None:
        pytest.skip("no GL functions through ctypes here")
    assert type(found[0])._flags_ & _ctypes.FUNCFLAG_PYTHONAPI
