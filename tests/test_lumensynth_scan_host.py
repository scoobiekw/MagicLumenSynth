"""A camera-mapping scan through the headless Host (#342): the Mapping draws the scan's pattern
pixel for pixel in place of everything else, and a whole scan runs with a "camera" that sees the
Mapping's own output (a projector and camera in perfect register), holding a PTZ module's focus,
exposure and white balance while it scans and putting them back after."""
import os
import sys
import threading
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import scan  # noqa: E402
from lumensynth import scanner  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping_blend import TEST_MODULES  # noqa: E402

SIZE = (125, 9)                  # widths not a multiple of 4: rows packed tight


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Mirror(CpuReceiver):
    """A camera that sees what the Mapping sent on the frame before, a new frame each frame."""

    def __init__(self, host):
        super().__init__()
        self.host, self.source = host, "mirror"

    def latest(self):
        try:
            return self.host.sent_frame("map1").copy()
        except (KeyError, RuntimeError):
            return None

    def close(self):
        self.release()


def patch(**mapping_params):
    return {"format": 1, "wires": [{"from": ["src1", "picture"], "to": ["map1", "picture1"]}], "instances": [
        {"id": "src1", "module": "flat", "params": {"level": 0.5}},
        {"id": "map1", "module": "mapping", "params": {"sender": "Map 1", "width": SIZE[0], "height": SIZE[1],
                                                       **mapping_params},
         "mapping": {"surfaces": [{"id": "surface1", "to": [[0.1, 0.1], [0.9, 0], [1, 1], [0, 0.9]]}],
                     "masks": [{"id": "mask1", "points": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}]}},
        {"id": "cam1", "module": "camera_in"},
        {"id": "ptz1", "module": "ptz", "params": {"address": "none", "exposure": "shutter_priority"}}]}


@pytest.fixture
def host(ctx, tmp_path):
    holder = {}

    def receivers(system, name, options, receives):
        return Mirror(holder["host"])

    with Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              receivers=receivers, folder=str(tmp_path)) as h:
        holder["host"] = h
        yield h


def test_the_mapping_draws_the_pattern_pixel_for_pixel_over_everything(host):
    host.load_patch(patch(edit=True, black_level=0.2))
    host.run_frame()
    before = host.sent_frame("map1").copy()
    for p in (scan.Pattern(scan.GRAY, "x", 6), scan.Pattern(scan.GRAY, "y", 2, True), scan.Pattern(scan.WHITE)):
        host._scan_patterns["map1"] = p
        host.run_frame()
        sent = host.sent_frame("map1")
        assert (sent[..., 0] == scan.draw(p, SIZE)).all(), p        # no mask, no surfaces, no overlay
        assert (sent[..., 0] == sent[..., 1]).all() and (sent[..., 3] == 255).all()
    host._scan_patterns.clear()
    host.run_frame()
    assert (host.sent_frame("map1") == before).all()                # the picture, its mask and overlay are back


class FrameTimed(scanner.FrameTap):
    """A tap whose clock is the camera frames it has been handed, at 30 a second: the scan's
    settle, latency and holds counted in frames the host ran, not wall-clock seconds, which a
    loaded runner draws few frames in (#740: the latency's white was watched for 0.3 s, which
    one frame, still black, could fill)."""
    FPS = 30

    def __init__(self):
        self.frames = 0
        super().__init__(clock=lambda: self.frames / self.FPS)

    def put(self, image, swizzle="RGBA"):
        self.frames += 1                # the frame thread's alone
        super().put(image, swizzle)

    def next_after(self, t, timeout=None, cancel=None):
        """As FrameTap's, but a wait spans frames, which a loaded runner may take seconds to draw:
        the scan's FRAME_WAIT (2 s of wall clock) would fail a 9-frame latency watch at 0.25 s a
        frame. 30 s here only catches a scan that hangs."""
        return super().next_after(t, 30.0 if timeout is None else timeout, cancel)


@pytest.fixture
def frame_timed(monkeypatch):
    """Scans timed by FrameTimed, quickly: 3 frames' settle, a latency of up to 9."""
    monkeypatch.setattr(scanner, "FrameTap", FrameTimed)
    monkeypatch.setattr(scanner, "SETTLE", 3 / FrameTimed.FPS)
    monkeypatch.setattr(scanner, "LATENCY_MOST", 9 / FrameTimed.FPS)


def _run(host, s):
    """Run frames until scan `s` ends (as the frame thread would)."""
    deadline = time.monotonic() + 60
    while s.state in scanner.RUNNING and time.monotonic() < deadline:
        host.run_frame()
        time.sleep(0.002)
    s.join(5)


@pytest.mark.parametrize("watched", [True, False])     # previewed, or idle: either feeds the scan
def test_a_scan_through_the_host_decodes_its_own_output_and_puts_the_camera_back(host, frame_timed, tmp_path,
                                                                                watched):
    host.load_patch(patch())
    if watched:
        host.watch(["cam1"])
    host.run_frame()
    seen = []
    status = host.start_scan("map1", "cam1", "ptz1")
    assert status["state"] in scanner.RUNNING and status["mapping"] == "map1"
    s = host._scan
    show = s.show

    def watch(pattern):                         # what the PTZ held while each pattern showed
        seen.append({k: host._parameter("ptz1", k) for k in scanner.LOCKED})
        show(pattern)
    s.show = watch
    with pytest.raises(ValueError, match="already running"):
        host.start_scan("map1", "cam1")
    _run(host, s)
    status = host.scan_status()
    assert status["state"] == "done", status
    assert status["coverage"] == 1.0 and status["camera_size"] == list(SIZE)
    xs, ys = np.meshgrid(np.arange(SIZE[0]), np.arange(SIZE[1]))
    corr = s.result.corr
    assert (corr.xy[..., 0] == xs).all() and (corr.xy[..., 1] == ys).all()
    assert all(v == scanner.LOCKED for v in seen)
    assert {k: host._parameter("ptz1", k) for k in scanner.LOCKED} == {
        "focus_mode": "auto", "exposure": "shutter_priority", "white_balance": "auto"}
    assert "map1" not in host._scan_patterns
    back, info = scanner.load(scanner.path_for(str(tmp_path), "map1"))
    assert (back.corr.xy == corr.xy).all() and info["camera"] == "cam1"
    assert not any(r.taps for r in host.receives.receivers.values())          # the tap is gone


def test_a_scan_can_be_cancelled_through_the_host(host, monkeypatch):
    monkeypatch.setattr(scanner, "SETTLE", 0.1)
    monkeypatch.setattr(scanner, "LATENCY_MOST", 0.3)
    host.load_patch(patch())
    host.watch(["cam1"])
    host.run_frame()
    host.start_scan("map1", "cam1", "ptz1")
    timer = threading.Timer(0.2, host.cancel_scan)
    timer.start()
    _run(host, host._scan)
    assert host.scan_status()["state"] == "cancelled"
    assert host._parameter("ptz1", "exposure") == "shutter_priority" and "map1" not in host._scan_patterns


def test_a_scan_needs_a_mapping_a_camera_in_and_a_ptz(host):
    host.load_patch(patch())
    with pytest.raises(ValueError, match="isn't a Mapping"):
        host.start_scan("cam1", "cam1")
    with pytest.raises(ValueError, match="isn't a Camera In"):
        host.start_scan("map1", "src1")
    host.run_frame()
    with pytest.raises(ValueError, match="isn't a PTZ"):
        host.start_scan("map1", "cam1", "src1")
    assert host.scan_status() is None


def test_a_camera_whose_frames_dont_come_through_the_cpu_is_refused(host):
    host.load_patch(patch())
    host.run_frame()
    receiver = next(iter(host.receives.receivers.values()))
    receiver.__class__ = type("OnTheGpu", (object,), {"via": "PyAV, MJPG", "taps": ()})
    with pytest.raises(ValueError, match="format to uncompressed"):
        host.start_scan("map1", "cam1")


TILE = (25, 0, 75, 9)            # [0.2, 0, 0.8, 1] of SIZE, in px: one projector's part of the output


def test_a_tile_scan_lights_only_its_rectangle(host):
    host.load_patch(patch())
    p = scan.Pattern(scan.GRAY, "x", 5)
    host._scan_patterns["map1"] = (p, TILE, SIZE)
    host.run_frame()
    sent = host.sent_frame("map1")[..., 0]
    x, y, w, h = TILE
    assert (sent[:, x:x + w] == scan.draw(p, (w, h))).all()
    assert not sent[:, :x].any() and not sent[:, x + w:].any()          # the other projectors: black


def test_a_scans_rectangle_from_a_region_or_a_surfaces_pin(host):
    host.load_patch(patch())
    inst = host.graph.instances["map1"]
    assert host._scan_rect(inst, SIZE, None, None) == (0, 0, *SIZE)
    assert host._scan_rect(inst, SIZE, "surface1", [0.2, 0, 0.8, 1]) == TILE
    assert host._scan_rect(inst, SIZE, "surface1", None) == (0, 0, *SIZE)     # its pin's box: all of it
    with pytest.raises(ValueError, match="8 px"):
        host._scan_rect(inst, SIZE, None, [0.2, 0, 0.21, 1])
    with pytest.raises(ValueError, match="no surface"):
        host._scan_rect(inst, SIZE, "surface9", None)


def test_a_tile_scan_decodes_in_the_whole_outputs_px_and_is_kept_as_the_surfaces(host, frame_timed, tmp_path):
    host.load_patch(patch())
    host.watch(["cam1"])
    host.run_frame()
    host.start_scan("map1", "cam1", None, "surface1", [0.2, 0, 0.8, 1])
    _run(host, host._scan)
    assert host.scan_status()["state"] == "done", host.scan_status()
    back, info = scanner.load(scanner.path_for(str(tmp_path), "map1", "surface1"))
    x, y, w, h = TILE
    xs, ys = np.meshgrid(np.arange(SIZE[0]), np.arange(SIZE[1]))
    corr = back.corr
    assert corr.size == SIZE and info["region"] == list(TILE) and info["surface"] == "surface1"
    assert corr.valid[:, x:x + w].all() and not corr.valid[:, :x].any() and not corr.valid[:, x + w:].any()
    assert (corr.xy[:, x:x + w, 0] == xs[:, x:x + w]).all() and (corr.xy[:, x:x + w, 1] == ys[:, x:x + w]).all()
    assert host.scan_info("map1", "surface1")["surface"] == "surface1"
    assert host.scan_info("map1") is None                                # no scan of the whole output
    assert host.scan_info("map1", "surface2") is None
