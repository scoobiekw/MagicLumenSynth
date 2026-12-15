"""The 3D field names reserved now (MagicLumenSynth#462, #290 "Ready for 3D", docs/adr/0011), so
3D mapping needs no format change: a mapping's `projector` (its projector pose), a surface's
`model` ({"model", "part"}) and the patch's top-level `venue`. Nothing reads them yet; these tests
prove that every path a patch or a mapping takes keeps them as they are."""
import copy
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth import groups  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth import patch as patch_file  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping_blend import TEST_MODULES  # noqa: E402

PROJECTOR = {"position": [1.5, 2.25, -4.0], "orientation": [0.0, 0.7071, 0.0, 0.7071],
             "lens": {"throw_ratio": 1.6, "shift": [0.0, 0.15]}, "solved": "2026-12-14"}
MODEL = {"model": "set/left_flat.glb", "part": "face_3"}
VENUE = {"units": "m", "models": [{"id": "set", "file": "set/left_flat.glb", "at": [0, 0, 0]}],
         "notes": ["anything at all", 3, None]}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as h:
        yield h


def a_mapping():
    return {"projector": copy.deepcopy(PROJECTOR),
            "surfaces": [{"id": "surface1", "model": copy.deepcopy(MODEL), "from": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]},
                         {"id": "surface2"}]}


def a_patch():
    return {"format": 5, "venue": copy.deepcopy(VENUE),
            "instances": [{"id": "src1", "module": "flat"},
                          {"id": "map1", "module": "mapping", "params": {"width": 32, "height": 18},
                           "mapping": a_mapping()}],
            "wires": [{"from": ["src1", "picture"], "to": ["map1", "picture1"]}]}


def the_mapping(p, iid="map1"):
    return next(i for i in p["instances"] if i["id"] == iid)["mapping"]


def kept(m):
    """Whether mapping `m` (a patch's, or normalized) still has the reserved fields as they were."""
    return m.get("projector") == PROJECTOR and m["surfaces"][0].get("model") == MODEL


def test_normalize_keeps_them_as_they_are():
    m = mapping.normalize(a_mapping())
    assert kept(m)
    assert "model" not in m["surfaces"][1]


def test_a_patch_saved_and_opened_keeps_them(host, tmp_path):
    host.load_patch(a_patch())
    assert host.patch()["venue"] == VENUE and kept(the_mapping(host.patch()))
    path = str(tmp_path / "p.json")
    host.save_patch(path)
    saved = patch_file.read(path)
    assert saved["venue"] == VENUE and kept(the_mapping(saved))
    host.load_patch(saved)
    assert host.patch()["venue"] == VENUE and kept(the_mapping(host.patch()))


def test_a_mapping_file_keeps_the_pose_and_the_surfaces_model(host):
    host.load_patch(a_patch())
    host.save_mapping("map1", "pose")
    assert kept(host.mappings.read("pose")["mapping"])
    host.apply_edits([{"op": "map", "id": "map1", "mapping": {"surfaces": [{"id": "surface1"}]}}])
    assert not kept(the_mapping(host.patch()))
    host.load_mapping("map1", "pose")
    assert kept(the_mapping(host.patch()))


@pytest.mark.parametrize("edit", [
    {"op": "map_points", "surface": "surface1", "which": "from", "points": [[2, 0.6, 0]]},
    {"op": "map_points", "surface": "surface1", "which": "to", "points": [[1, 0.1, 0.1]]},
    {"op": "map_surface", "surface": "surface1", "name": "Left flat", "soft": [0, 0.1, 0, 0]},
    {"op": "map_add", "surface": {"name": "Another"}},
    {"op": "map_order", "order": ["surface2", "surface1"]},
    {"op": "map_mesh", "surface": "surface1", "rows": 3, "cols": 3},
])
def test_the_mapping_edits_keep_them(host, edit):
    host.load_patch(a_patch())
    host.apply_edits([{**edit, "id": "map1"}])
    m = the_mapping(host.patch())
    assert m["projector"] == PROJECTOR
    assert mapping.find(m, "surface1")["model"] == MODEL


def test_a_copied_surface_takes_its_model_with_it(host):
    host.load_patch(a_patch())
    host.apply_edits([{"op": "map_add", "id": "map1", "copy": "surface1"}])
    m = the_mapping(host.patch())
    assert [s.get("model") for s in m["surfaces"]] == [MODEL, None, MODEL]


def test_undo_and_redo_keep_the_pose(host):
    host.load_patch(a_patch())
    host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface2", "which": "to", "points": [[1, 0.2, 0.2]]}])
    host.apply_edits([{"op": "map_undo", "id": "map1"}])
    assert kept(the_mapping(host.patch()))
    host.apply_edits([{"op": "map_redo", "id": "map1"}])
    assert kept(the_mapping(host.patch()))


def test_the_venue_survives_node_graph_edits_and_their_undo(host):
    host.load_patch(a_patch())
    host.apply_edits([{"op": "add_instance", "instance": {"id": "flat2", "module": "flat"}}])
    assert host.patch()["venue"] == VENUE
    host.undo()
    assert host.patch()["venue"] == VENUE
    host.redo()
    assert host.patch()["venue"] == VENUE


def test_a_swap_brings_a_library_mappings_pose_and_surfaces_model(host):
    host.load_patch(a_patch())
    host.apply_edits([{"op": "group", "ids": ["map1"], "name": "Projector"}])
    doc = group_library.from_patch(host.patch(), "group1", "Calibrated")
    host.group_library.save("Calibrated", doc)
    host.apply_edits([{"op": "map", "id": "map1", "mapping": {"surfaces": [{"id": "surface1"}]}}])
    host.swap_group("group1", "Calibrated")
    p = host.patch()
    (member,) = groups.find(p, "group1")["members"]
    assert kept(the_mapping(p, member))             # map1's was cleared: this is the library's
    assert p["venue"] == VENUE
