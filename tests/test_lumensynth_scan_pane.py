"""The calibration pane's host side (#343): a Mapping's kept scan (rendered: the curved screen of
test_lumensynth_scan.py), its picture with the decoded part tinted, the printed corner markers
found in it, and Apply, which camera-maps a surface as one undo step."""
import os
import sys

import cv2
import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth import scan  # noqa: E402
from lumensynth import scanner  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping_blend import TEST_MODULES  # noqa: E402
from test_lumensynth_scan import CAMERA  # noqa: E402
from test_lumensynth_scan import PROJECTOR  # noqa: E402
from test_lumensynth_scan import World  # noqa: E402
from test_lumensynth_scan import _target  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def world():
    w = World()
    return w, w.scan()


def patch():
    return {"format": 1, "wires": [], "instances": [
        {"id": "map1", "module": "mapping", "params": {"width": PROJECTOR[0], "height": PROJECTOR[1]},
         "mapping": {"surfaces": [{"id": "surface1", "flip": [True, False], "soft": [0, 0.1, 0, 0]}]}}]}


def keep(folder, corr, white):
    result = scanner.Result(corr, white, np.zeros_like(white), 0.1, 0.2, 0)
    scanner.save(scanner.path_for(folder, "map1"), result, {"camera": "cam1"})


@pytest.fixture
def host(ctx, tmp_path, world):
    w, corr = world
    keep(str(tmp_path), corr, np.full(CAMERA[::-1], 0.6, np.float32))
    with Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as h:
        h.load_patch(patch())
        yield h


def test_info_and_view_of_the_kept_scan(host, world):
    _, corr = world
    info = host.scan_info("map1")
    assert info["camera_size"] == list(CAMERA) and info["size"] == list(PROJECTOR)
    assert info["coverage"] == pytest.approx(corr.coverage(), abs=1e-3) and info["camera"] == "cam1"
    view = host.scan_view("map1")
    assert view.shape == (CAMERA[1], CAMERA[0], 3)
    inside, outside = view[corr.valid], view[~corr.valid]
    assert (outside == round(0.6 * 255)).all()                       # the camera's picture, grey
    assert (inside[:, 1] > inside[:, 0]).all()                       # decoded: tinted green


def test_no_scan_yet_says_so(ctx, tmp_path):
    with Host((64, 64), ctx=ctx, senders=Senders(), folder=str(tmp_path)) as h:
        h.load_patch(patch())
        assert h.scan_info("map1") is None
        with pytest.raises(ValueError, match="no scan"):
            h.apply_scan("map1", "surface1", [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]])


def test_apply_camera_maps_the_surface_as_one_undo_step(host, world):
    w, corr = world
    quad = _target(w)
    rel = [[(x + 0.5) / CAMERA[0], (y + 0.5) / CAMERA[1]] for x, y in quad]
    before = host.mapping("map1")["mapping"]
    host.apply_scan("map1", "surface1", rel, 12, 12)
    s = mapping.find(host.mapping("map1")["mapping"], "surface1")
    want = scan.solve(corr, quad, 12, 12)
    assert np.allclose(s["to"], want["to"]) and np.allclose(s["mesh"]["points"], want["mesh"]["points"])
    assert s["mesh"]["rows"] == 12 and s["mesh"]["smooth"] is True
    assert s["flip"] == [True, False] and s["soft"] == [0, 0.1, 0, 0]     # a layer over the surface
    assert s["camera"] == {"quad": rel, "rows": 12, "cols": 12, "light": [0, 0, 1, 1]}    # kept, to apply again
    host.apply_edits([{"op": "map_undo", "id": "map1"}])
    assert host.mapping("map1")["mapping"] == before


def test_apply_replaces_a_mesh_whose_rows_were_put_in_by_hand(host, world):
    w, corr = world
    quad = _target(w)
    one = {"op": "map_mesh", "id": "map1", "surface": "surface1"}
    corner = mapping.find(host.mapping("map1")["mapping"], "surface1")["to"]
    at = [sum(p[k] * share for p, share in zip(corner, (0.35, 0.35, 0.15, 0.15))) for k in (0, 1)]
    host.apply_edits([{**one, "rows": 12, "cols": 12}, {**one, "add_row": at}, {**one, "remove_row": 9}])       # (#961)
    assert "rows_at" in mapping.find(host.mapping("map1")["mapping"], "surface1")["mesh"]
    host.apply_scan("map1", "surface1", [[(x + 0.5) / CAMERA[0], (y + 0.5) / CAMERA[1]] for x, y in quad], 12, 12)
    mesh = mapping.find(host.mapping("map1")["mapping"], "surface1")["mesh"]
    assert mesh == scan.solve(corr, quad, 12, 12)["mesh"]                 # the camera's own, evenly spaced


def test_apply_refuses_what_it_cant_do(host):
    with pytest.raises(ValueError, match="no surface"):
        host.apply_scan("map1", "surface9", [[0.3, 0.3], [0.6, 0.3], [0.6, 0.6], [0.3, 0.6]])
    with pytest.raises(ValueError, match="outside"):
        host.apply_scan("map1", "surface1", [[0, 0], [0.2, 0], [0.2, 0.2], [0, 0.2]])
    with pytest.raises(ValueError, match="four"):
        host.apply_scan("map1", "surface1", [[0, 0], [1, 1]])
    with pytest.raises(ValueError, match="whole numbers"):
        host.apply_scan("map1", "surface1", [[0.3, 0.3], [0.6, 0.3], [0.6, 0.6], [0.3, 0.6]], None, 8)
    host.apply_control_message("/lumensynth/map1/width", [PROJECTOR[0] // 2])
    with pytest.raises(ValueError, match="scan it again"):
        host.apply_scan("map1", "surface1", [[0.3, 0.3], [0.6, 0.3], [0.6, 0.6], [0.3, 0.6]])


def test_the_printed_markers_are_found_at_their_centres(host, world, tmp_path):
    _, corr = world
    white = np.full(CAMERA[::-1], 200, np.uint8)
    centres = [(200, 180), (1050, 150), (1100, 800), (160, 820)]
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, scan.ARUCO_DICTIONARY))
    for mid, (cx, cy) in zip(scan.CORNER_IDS, centres):
        m = cv2.aruco.generateImageMarker(dictionary, mid, 60)
        white[cy - 50:cy + 50, cx - 50:cx + 50] = 255                    # a white margin round it
        white[cy - 30:cy + 30, cx - 30:cx + 30] = m
    keep(str(tmp_path), corr, white.astype(np.float32) / 255)
    quad = host.detect_corners("map1")
    got = np.array(quad) * np.array(CAMERA) - 0.5
    assert np.abs(got - np.array(centres) + 0.5).max() < 1.0
    keep(str(tmp_path), corr, np.full(CAMERA[::-1], 0.6, np.float32))
    with pytest.raises(ValueError, match="corner 1, 2, 3, 4"):
        host.detect_corners("map1")


def test_the_marker_sheet_reads_back_in_corner_order():
    sheet = scan.marker_sheet(200)
    quad = scan.find_corners(sheet)
    assert quad[0][0] < quad[1][0] and quad[0][1] < quad[3][1]            # top-left, top-right, ..., bottom-left
    assert quad[2][0] > quad[3][0] and quad[2][1] > quad[1][1]
