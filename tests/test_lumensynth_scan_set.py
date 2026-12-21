"""Several projectors scanned in turn with one camera (#363, stage 2 of #309), through the headless
Host: a "camera" that sees two Mappings' outputs side by side, overlapping by OVERLAP px (each
projector lights its part; where both light, their light adds), or one Mapping split into two
tiles. While one projector shows its patterns the others are black; each result is kept as it
finishes; the coverage map finds the overlap exactly."""
import os
import sys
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
from test_lumensynth_scan_host import FrameTimed  # noqa: E402

SIZE = (125, 9)
OVERLAP = 25
CAMERA = (2 * SIZE[0] - OVERLAP, SIZE[1])


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Wall(CpuReceiver):
    """A camera that sees map1 at the left of its picture and map2 (if `both`) OVERLAP px into it."""

    def __init__(self, host, both):
        super().__init__()
        self.host, self.both, self.source = host, both, "wall"

    def latest(self):
        out = np.zeros((CAMERA[1], CAMERA[0], 4), np.uint16)
        for iid, x in (("map1", 0), ("map2", SIZE[0] - OVERLAP)) if self.both else (("map1", 0),):
            try:
                frame = self.host.sent_frame(iid)
            except (KeyError, RuntimeError):
                continue
            out[:, x:x + SIZE[0]] += frame
        return np.clip(out, 0, 255).astype(np.uint8)

    def close(self):
        self.release()


def mapping(iid, surfaces=None):
    return {"id": iid, "module": "mapping", "params": {"width": SIZE[0], "height": SIZE[1]},
            **({"mapping": {"surfaces": surfaces}} if surfaces else {})}


def patch(*mappings):
    return {"format": 1, "wires": [], "instances": [
        *mappings, {"id": "cam1", "module": "camera_in"},
        {"id": "ptz1", "module": "ptz", "params": {"address": "none", "exposure": "shutter_priority"}}]}



def frame_timed(monkeypatch):
    """Scans and sets timed by camera frames (test_lumensynth_scan_host.FrameTimed), not wall-clock
    seconds, which a loaded runner draws few frames in: 3 frames' settle, a latency of up to 9, a
    flash of 6."""
    monkeypatch.setattr(scanner, "FrameTap", FrameTimed)
    monkeypatch.setattr(scanner, "SETTLE", 3 / FrameTimed.FPS)
    monkeypatch.setattr(scanner, "LATENCY_MOST", 9 / FrameTimed.FPS)
    monkeypatch.setattr(scanner, "FLASH", 6 / FrameTimed.FPS)


@pytest.fixture
def make(ctx, tmp_path, monkeypatch):
    frame_timed(monkeypatch)
    hosts = []

    def make(both=True):
        holder = {}
        h = Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
                 receivers=lambda *a: Wall(holder["host"], both), folder=str(tmp_path))
        holder["host"] = h
        hosts.append(h)
        return h
    yield make
    for h in hosts:
        h.release()


def lit(p):
    p = p[0] if isinstance(p, tuple) else p
    return p.kind != scan.BLACK


def run(host):
    """Run frames until the set ends, checking that one projector at most is lit at a time."""
    s, deadline, seen = host._scan, time.monotonic() + 120, set()
    while s.state in scanner.RUNNING and time.monotonic() < deadline:
        on = [k for k, p in list(host._scan_patterns.items()) if lit(p)]
        assert len(on) <= 1, on
        seen.update(on)
        host.run_frame()
        time.sleep(0.002)
    s.join(5)
    return seen


def test_two_projectors_are_scanned_in_turn_and_their_overlap_found(make, tmp_path):
    host = make()
    host.load_patch(patch(mapping("map1"), mapping("map2")))
    host.watch(["cam1"])
    host.run_frame()
    status = host.start_scan_set(["map1", "map2"], "cam1", "ptz1")
    assert status["projectors"] == ["map1", "map2"] and status["set"] is True
    assert run(host) == {"map1", "map2"}
    status = host.scan_status()
    assert status["state"] == "done", status
    assert status["done"] == ["map1", "map2"] and not status["unseen"] and not status["failed"]
    assert host._parameter("ptz1", "exposure") == "shutter_priority" and not host._scan_patterns
    xs = np.arange(CAMERA[0])
    for iid, x0 in (("map1", 0), ("map2", SIZE[0] - OVERLAP)):
        back, info = scanner.load(scanner.path_for(str(tmp_path), iid))
        c = back.corr
        assert info["set"] == ["map1", "map2"]
        assert c.valid[:, x0:x0 + SIZE[0]].all() and c.valid.sum() == SIZE[0] * SIZE[1]
        assert (c.xy[:, x0:x0 + SIZE[0], 0] == xs[None, :SIZE[0]]).all()
    cov = host.scan_coverage(["map1", "map2"])
    assert cov["camera_size"] == list(CAMERA) and not cov["missing"]
    assert cov["overlap"] == pytest.approx(OVERLAP / CAMERA[0], abs=1e-3) and cov["lit"] == 1.0
    count, which = scan.coverage([scanner.load(scanner.path_for(str(tmp_path), i))[0].corr for i in ("map1", "map2")])
    both = count == 2
    assert both[:, SIZE[0] - OVERLAP:SIZE[0]].all() and both.sum() == OVERLAP * SIZE[1]
    assert (which[:, :SIZE[0] - OVERLAP] == 1).all() and (which[:, SIZE[0]:] == 2).all()
    view = host.coverage_view(["map1", "map2"])
    assert view.shape == (CAMERA[1], CAMERA[0], 3)
    assert view[0, 0, 0] > view[0, 0, 2] and view[0, -1, 2] > view[0, -1, 0]   # each projector its colour


def test_two_tiles_of_one_mapping_are_scanned_in_turn(make, tmp_path):
    host = make(both=False)
    left = {"id": "left", "to": [[0, 0], [0.6, 0], [0.6, 1], [0, 1]]}
    right = {"id": "right", "to": [[0.4, 0], [1, 0], [1, 1], [0.4, 1]]}
    host.load_patch(patch(mapping("map1", [left, right])))
    host.watch(["cam1"])
    host.run_frame()
    host.start_scan_set(["map1/left", "map1/right"], "cam1")
    run(host)
    assert host.scan_status()["done"] == ["map1/left", "map1/right"], host.scan_status()
    for sid, (x0, x1) in (("left", (0, 75)), ("right", (50, 125))):
        c = scanner.load(scanner.path_for(str(tmp_path), "map1", sid))[0].corr
        assert c.valid[:, x0:x1].all() and c.valid.sum() == (x1 - x0) * SIZE[1]
        assert (c.xy[:, x0:x1, 0] == np.arange(x0, x1)[None]).all()       # the whole output's px
    assert host.scan_coverage(["map1/left", "map1/right"])["overlap"] == pytest.approx(25 / CAMERA[0], abs=1e-3)


def test_a_set_resumes_and_skips_a_projector_the_camera_doesnt_see(make, tmp_path):
    host = make(both=False)                     # the camera sees map1 only
    host.load_patch(patch(mapping("map1"), mapping("map2"), mapping("map3")))
    host.watch(["cam1"])
    host.run_frame()
    host.start_scan_set(["map1", "map2"], "cam1")
    run(host)
    status = host.scan_status()
    assert status["state"] == "done" and status["done"] == ["map1"] and status["unseen"] == ["map2"]
    when = os.path.getmtime(scanner.path_for(str(tmp_path), "map1"))
    host.start_scan_set(["map1", "map3"], "cam1", resume=True)
    run(host)
    status = host.scan_status()
    assert status["kept"] == ["map1"] and status["unseen"] == ["map3"], status
    assert os.path.getmtime(scanner.path_for(str(tmp_path), "map1")) == when      # not scanned again
    assert host.scan_coverage(["map1", "map2", "map3"])["missing"] == ["map2", "map3"]


def test_a_set_that_scans_nothing_fails_and_a_set_can_be_cancelled(make):
    host = make(both=False)
    host.load_patch(patch(mapping("map1"), mapping("map2")))
    host.watch(["cam1"])
    host.run_frame()
    host.start_scan_set(["map2"], "cam1")
    run(host)
    assert host.scan_status()["state"] == "failed" and "doesn't see" in host.scan_status()["error"]
    host.start_scan_set(["map1"], "cam1", "ptz1")
    deadline = time.monotonic() + 30
    while host.scan_status()["state"] in ("ready", "flash") and time.monotonic() < deadline:
        host.run_frame()
        time.sleep(0.002)
    host.cancel_scan()
    run(host)
    assert host.scan_status()["state"] == "cancelled"
    assert host._parameter("ptz1", "exposure") == "shutter_priority" and not host._scan_patterns


def test_a_set_refuses_what_it_cant_scan(make):
    host = make()
    host.load_patch(patch(mapping("map1", [{"id": "s1"}])))
    host.run_frame()
    with pytest.raises(ValueError, match="one projector or more"):
        host.start_scan_set([], "cam1")
    with pytest.raises(ValueError, match="no surface"):
        host.start_scan_set(["map1/s9"], "cam1")
    with pytest.raises(ValueError, match="twice"):
        host.start_scan_set(["map1", "map1/"], "cam1")
    with pytest.raises(ValueError, match="isn't a Camera In"):
        host.start_scan_set(["map1"], "map1")
    assert host.scan_coverage(["map1"]) == {"camera_size": None, "projectors": [], "overlap": 0.0, "lit": 0.0,
                                            "missing": ["map1"]}
