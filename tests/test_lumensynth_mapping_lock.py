"""A Mapping's Lock, kept in the patch (MagicLumenSynth#465, docs/adr/0011): `"locked": true` on
the instance, set and cleared by the `lock` edit (a node-graph undo step, as `colour` is), refused
for what isn't a Mapping, kept through save and load, and not carried by mapping files. Only the Outputs
window's hands ({"hand": true}) respect it: OSC's and other edits still apply."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping_blend import TEST_MODULES  # noqa: E402
from test_lumensynth_mapping_colour import mappings  # noqa: E402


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


def locks(host):
    return {i["id"]: i.get("locked") for i in host.patch()["instances"]}


def test_the_lock_edit_sets_the_field_and_clears_it_on_a_patch_dict():
    p = edits.apply(mappings(None, None), [{"op": "lock", "id": "MAP2", "locked": True}])
    assert [i.get("locked") for i in p["instances"]] == [None, None, True]
    p = edits.apply(p, [{"op": "lock", "id": "map2", "locked": False}])
    assert all("locked" not in i for i in p["instances"])            # unlocked: no field at all
    assert mapping.LOCK_OP in edits.IN_PLACE                         # compiles nothing


def test_lock_is_a_node_graph_undo_step_and_shows_in_the_mappings_state(host):
    host.load_patch(mappings(None, None))
    assert host.mapping("map1")["locked"] is False
    host.apply_edits([{"op": "lock", "id": "map1", "locked": True}])
    assert locks(host)["map1"] is True and host.mapping("map1")["locked"] is True
    assert host.unsaved() and host.history()["undo"]
    host.undo()
    assert locks(host)["map1"] is None and host.mapping("map1")["locked"] is False
    host.redo()
    assert locks(host)["map1"] is True
    host.apply_edits([{"op": "lock", "id": "map1", "locked": False}])
    assert locks(host)["map1"] is None
    host.undo()
    assert locks(host)["map1"] is True


def test_a_locked_mapping_is_still_edited_by_its_own_edits(host):
    """Only the Outputs window's own edits ({"hand": true}) respect a lock: OSC's and others still apply."""
    host.load_patch(mappings(None))
    host.apply_edits([{"op": "lock", "id": "map1", "locked": True}])
    host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "which": "from",
                       "points": [[1, 0.1, 0.1]]}])
    assert host.mapping("map1")["mapping"]["surfaces"][0]["from"][0] == [0.1, 0.1]
    assert locks(host)["map1"] is True


@pytest.mark.parametrize("edit", [{"op": "lock", "id": "src1", "locked": True},
                                  {"op": "lock", "id": "map1", "locked": "yes"},
                                  {"op": "lock", "id": "map1"},
                                  {"op": "lock", "id": "nothing", "locked": True}])
def test_a_lock_for_what_isnt_a_mapping_or_isnt_true_or_false_is_refused_and_nothing_changes(host, edit):
    host.load_patch(mappings(None))
    before = host.patch()
    with pytest.raises(ManifestError):
        host.apply_edits([edit])
    assert host.patch() == before


def test_a_saved_patch_keeps_the_lock_and_a_mapping_file_doesnt_carry_it(host, tmp_path):
    host.load_patch(mappings(None, None))
    host.apply_edits([{"op": "lock", "id": "map1", "locked": True}])
    path = str(tmp_path / "p.json")
    host.save_patch(path)
    with open(path, encoding="utf-8") as f:
        saved = json.load(f)
    assert {i["id"]: i.get("locked") for i in saved["instances"]} == {"src1": None, "map1": True, "map2": None}
    host.load_patch(mappings(None, None))
    assert locks(host)["map1"] is None
    host.load_patch(saved)
    assert locks(host)["map1"] is True and host.mapping("map1")["locked"] is True
    host.save_mapping("map1", "calibrated")
    text = open(os.path.join(str(tmp_path), mapping.MAPPINGS, "calibrated" + mapping.EXT), encoding="utf-8").read()
    assert "locked" not in text
    host.load_mapping("map2", "calibrated")
    assert locks(host)["map2"] is None


def test_the_overlap_picture_leaves_out_the_mappings_asked(host):
    """Hide (All outputs', #465) leaves a Mapping out of the shading, its output untouched."""
    host.load_patch(mappings(None, None))
    both = host.overlap("src1")
    assert both["mappings"] == ["map1", "map2"] and int(both["count"].max()) == 2
    one = host.overlap("src1", leave_out=["MAP2"])
    assert one["mappings"] == ["map1"] and int(one["count"].max()) == 1
    assert host.overlap("src1")["mappings"] == ["map1", "map2"]


def test_a_copy_of_a_locked_mapping_starts_unlocked():
    p = edits.apply(mappings(None), [{"op": "lock", "id": "map1", "locked": True}])
    copy = {**next(i for i in p["instances"] if i["id"] == "map1"), "id": "map2"}
    p = edits.apply(p, [{"op": "add_instance", "instance": copy}])
    assert {i["id"]: i.get("locked") for i in p["instances"]} == {"src1": None, "map1": True, "map2": None}
