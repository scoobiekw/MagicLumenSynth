"""Each Mapping's colour, kept in the patch (MagicLumenSynth#461, docs/adr/0011): the first free
palette colour for a new Mapping or one from before colours, the `colour` edit (a node-graph undo
step), not in mapping files, and the scan coverage view drawing each Mapping in it."""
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

P = mapping.PALETTE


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


def mappings(*colours):
    """Mappings map1, map2, ... fed from one Flat, each with the colour given (None: none)."""
    instances = [{"id": "src1", "module": "flat"}]
    for n, c in enumerate(colours, 1):
        instances.append({"id": f"map{n}", "module": "mapping", "params": {"width": 32, "height": 18},
                          **({"colour": c} if c is not None else {})})
    return {"format": 1, "instances": instances,
            "wires": [{"from": ["src1", "picture"], "to": [f"map{n}", "picture1"]} for n in range(1, len(colours) + 1)]}


def colours(host):
    return {i["id"]: i.get("colour") for i in host.patch()["instances"]}


# --- mapping.with_colours, on patch dicts

def test_mappings_without_a_colour_get_the_first_free_ones_in_order_and_the_ninth_cycles():
    insts = [{"id": f"m{n}", "module": "mapping"} for n in range(9)] + [{"id": "f", "module": "flat"}]
    insts[1]["colour"] = P[0]
    assert mapping.with_colours(insts)
    assert [i.get("colour") for i in insts] == [P[1], P[0], *P[2:], P[0], None]
    assert not mapping.with_colours(insts)          # nothing more to do


def test_a_colour_is_hash_rrggbb_read_lowercase_and_anything_else_is_replaced():
    insts = [{"id": "a", "module": "mapping", "colour": " #5AAAFF"},
             {"id": "b", "module": "mapping", "colour": "red"}, {"id": "c", "module": "mapping", "colour": 3}]
    assert mapping.with_colours(insts)
    assert [i["colour"] for i in insts] == [P[1], P[0], P[2]]
    for bad in ("#12345", "#gggggg", None, "", [1, 2, 3]):
        with pytest.raises(mapping.MappingError):
            mapping.colour(bad)
    assert mapping.rgb("#ff785a") == (255, 120, 90)


def test_every_edit_batch_gives_an_added_mapping_a_free_colour_and_a_copy_another():
    p = edits.apply(mappings(None), [])
    assert colours_of(p) == {"map1": P[0]}
    p = edits.apply(p, [{"op": "add_instance", "instance": {"id": "map2", "module": "mapping"}}])
    assert colours_of(p) == {"map1": P[0], "map2": P[1]}
    copy = {"id": "map3", "module": "mapping", "colour": P[1]}            # a duplicate of map2
    p = edits.apply(p, [{"op": "add_instance", "instance": copy}])
    assert colours_of(p)["map3"] == P[2]
    kept = {"id": "map4", "module": "mapping", "colour": "#123456"}        # a free colour it brings
    assert colours_of(edits.apply(p, [{"op": "add_instance", "instance": kept}]))["map4"] == "#123456"
    shouted = {"id": "map4", "module": "mapping", "colour": "#5AAAFF"}      # map2's, written differently
    assert colours_of(edits.apply(p, [{"op": "add_instance", "instance": shouted}]))["map4"] == P[3]


def test_a_batch_adding_several_mappings_gives_each_its_own_colour():
    p = edits.apply(mappings(), [{"op": "add_instance", "instance": {"module": "mapping"}},
                                 {"op": "add_instance", "instance": {"module": "mapping"}}])
    assert sorted(colours_of(p).values()) == sorted(P[:2])


def colours_of(p):
    return {i["id"]: i["colour"] for i in p["instances"] if i.get("module") == "mapping"}


# --- The Host

def test_loading_a_patch_from_before_colours_fills_them_in_and_leaves_nothing_unsaved(host):
    host.load_patch(mappings(None, P[0], None))
    assert colours(host) == {"src1": None, "map1": P[1], "map2": P[0], "map3": P[2]}
    assert not host.unsaved()
    assert host.mapping("map1")["colour"] == P[1]


def test_the_colour_edit_sets_it_and_is_a_node_graph_undo_step(host):
    host.load_patch(mappings(None, None))
    host.apply_edits([{"op": "colour", "id": "map2", "colour": "#C878F0"}])
    assert colours(host)["map2"] == "#c878f0" and host.mapping("map2")["colour"] == "#c878f0"
    assert host.unsaved()
    assert host.history()["undo"]
    host.undo()
    assert colours(host)["map2"] == P[1]
    host.redo()
    assert colours(host)["map2"] == "#c878f0"


@pytest.mark.parametrize("edit", [{"op": "colour", "id": "src1", "colour": "#ffffff"},
                                  {"op": "colour", "id": "map1", "colour": "blue"},
                                  {"op": "colour", "id": "map1"},
                                  {"op": "colour", "id": "nothing", "colour": "#ffffff"}])
def test_a_colour_for_what_isnt_a_mapping_or_isnt_a_colour_is_refused_and_nothing_changes(host, edit):
    host.load_patch(mappings(None))
    before = host.patch()
    with pytest.raises(ManifestError):
        host.apply_edits([edit])
    assert host.patch() == before


def test_a_saved_patch_keeps_the_colours_and_a_mapping_file_doesnt_carry_one(host, tmp_path):
    host.load_patch(mappings("#123456", None))
    path = str(tmp_path / "p.json")
    host.save_patch(path)
    with open(path, encoding="utf-8") as f:
        saved = json.load(f)
    assert colours_of(saved) == {"map1": "#123456", "map2": P[0]}
    host.load_patch(saved)
    assert colours(host)["map1"] == "#123456"
    host.save_mapping("map1", "calibrated")
    text = open(os.path.join(str(tmp_path), mapping.MAPPINGS, "calibrated" + mapping.EXT), encoding="utf-8").read()
    assert "colour" not in text and "#123456" not in text
    host.load_mapping("map2", "calibrated")
    assert colours(host)["map2"] == P[0]


def test_the_scan_coverage_colours_are_the_mappings_and_a_tile_takes_the_palettes(host):
    host.load_patch(mappings("#123456", None))
    scans = [("map1", "Map 1", None), ("map2", "Map 2", None), ("map1/surface1", "Map 1: S", None)]
    assert host._scan_colours(scans) == ["#123456", P[0], P[1]]
    tile_first = [("map1/surface1", "Map 1: S", None), ("map2", "Map 2", None)]     # the tile took map2's
    assert host._scan_colours(tile_first) == [P[0], P[1]]
