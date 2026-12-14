"""Swap (scoobiekw/MagicLumenSynth#246): a Trigger on every Group, /lumensynth/<group>/swap <name>,
that replaces the Group's inside with a Group from the Group library. The Group keeps its id, name,
position and the wires on its Group ports (matched by port id), so its Controls' addresses and MIDI
maps learned on them keep working; Controls take the library Group's values. Looks are retired into
it: /lumensynth/<router>/look <n> <name> stays as a deprecated alias that swaps the Group feeding
input n, or places one there.

The edit-level tests need no GL; the Host ones skip without an OpenGL 3.3 context."""
import copy
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth import groups  # noqa: E402
from lumensynth import layout  # noqa: E402
from lumensynth import swap  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.rig import LOOKS  # noqa: E402
from lumensynth.rig import STARTER_PATCH  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64


def by_id(patch):
    return {i["id"]: i for i in patch["instances"]}


def wires(patch):
    return {(tuple(w["from"]), tuple(w["to"])) for w in patch["wires"]}


def layered():
    """media1 -> [Layer FX 1: key1 -> color1 -> geometry1, Controls Key and Hue] -> compositor1/layer2,
    under flat1 on layer1 (the Compositor's order: layer2 at the bottom)."""
    patch = {"format": 5, "instances": [
        {"id": "media1", "module": "media", "position": [0, 0]},
        {"id": "key1", "module": "key", "version": "0.1.0", "params": {"tolerance": 0.3}, "position": [200, 40]},
        {"id": "color1", "module": "color", "version": "0.1.0", "params": {"hue_shift": 40.0}, "position": [400, 20]},
        {"id": "geometry1", "module": "geometry", "version": "0.1.0", "position": [600, 0]},
        {"id": "flat1", "module": "flat", "position": [600, 300]},
        {"id": "compositor1", "module": "compositor", "order": ["layer2", "layer1"], "position": [800, 0]}],
        "wires": [{"from": ["media1", "picture"], "to": ["key1", "picture"]},
                  {"from": ["key1", "picture"], "to": ["color1", "picture"]},
                  {"from": ["color1", "picture"], "to": ["geometry1", "picture"]},
                  {"from": ["geometry1", "picture"], "to": ["compositor1", "layer2"]},
                  {"from": ["flat1", "picture"], "to": ["compositor1", "layer1"]}]}
    return edits.apply(patch, [{"op": "group", "ids": ["key1", "color1", "geometry1"], "name": "Layer FX 1"},
                               {"op": "show_on_group", "param": ["key1", "tolerance"], "name": "Key"},
                               {"op": "show_on_group", "param": ["color1", "hue_shift"], "name": "Hue"}])


def other_fx():
    """A library Group with the same Group ports and Controls as layered()'s, other values."""
    doc = group_library.from_patch(layered(), "group1", "Warm")
    doc["instances"][1]["params"]["hue_shift"] = 90.0
    doc["instances"][0]["params"]["tolerance"] = 0.6
    return doc


def swapped(patch, gid, doc, name="Warm"):
    batch = swap.swap_edits(patch, gid, doc, name)
    return edits.apply(patch, batch)


# --- swap_edits

def test_a_swap_keeps_the_groups_id_name_position_and_the_wires_on_its_ports():
    patch = layered()
    before = copy.deepcopy(groups.find(patch, "group1"))
    after = swapped(patch, "group1", other_fx())
    g = groups.find(after, "group1")
    assert g["name"] == "Layer FX 1" and g.get("position") == before.get("position")
    assert not set(g["members"]) & set(before["members"])                   # its inside is new
    k, c, geo = g["members"]
    assert by_id(after)[c]["params"]["hue_shift"] == 90.0                   # Controls take the library's values
    assert ((("media1", "picture"), (k, "picture")) in wires(after)
            and ((geo, "picture"), ("compositor1", "layer2")) in wires(after))
    assert [(x["id"], x["param"]) for x in g["controls"]] == [("tolerance", [k, "tolerance"]),
                                                               ("hue_shift", [c, "hue_shift"])]
    assert g["library"] == {"name": "Warm", "revision": 1}
    assert {"key1", "color1", "geometry1"}.isdisjoint(by_id(after))
    assert len(groups.of(after)) == 1


def test_a_swap_keeps_the_compositors_order():
    after = swapped(layered(), "group1", other_fx())
    assert by_id(after)["compositor1"]["order"] == ["layer2", "layer1"]


def test_a_group_port_the_library_group_lacks_loses_its_wire():
    after = swapped(layered(), "group1", copy.deepcopy(LOOKS["Rings"]), "Rings")
    g = groups.find(after, "group1")
    assert [p["dir"] for p in g["ports"]] == ["out"] and g["controls"] == []
    assert not any(w[0] == ("media1", "picture") for w in wires(after))     # the input port went with its wire
    assert any(w[1] == ("compositor1", "layer2") and w[0][0] in g["members"] for w in wires(after))


def test_swapping_a_group_the_patch_hasnt_is_refused():
    with pytest.raises(ManifestError, match="no Group"):
        swap.swap_edits(layered(), "group9", other_fx(), "Warm")
    with pytest.raises(ManifestError, match="no Group"):
        swap.swap_edits(layered(), "key1", other_fx(), "Warm")


def test_swapping_twice_gives_fresh_ids_and_keeps_the_group():
    once = swapped(layered(), "group1", other_fx())
    twice = swapped(once, "group1", copy.deepcopy(LOOKS["Grid"]), "Grid")
    assert groups.ids(twice) == ["group1"]
    taken = [i["id"] for i in twice["instances"]] + groups.ids(twice)
    assert len(taken) == len(set(taken))


# --- The /look alias: look_edits

def rig():
    """router1: input1 fed by a Group (Fringes, from the library), input2 by a hand-built chain."""
    patch = {"format": 5, "instances": [{"id": "router1", "module": "router"}], "wires": []}
    batch, _ = group_library.place_edits(patch, copy.deepcopy(LOOKS["Fringes"]), name="Fringes",
                                         into=["router1", "input1"])
    patch = edits.apply(patch, batch)
    return edits.apply(patch, [{"op": "add_instance", "instance": {"id": "grey", "module": "flat"}},
                               {"op": "add_wire", "from": ["grey", "picture"], "to": ["router1", "input2"]}])


def test_the_group_feeding_an_input_is_found_by_its_output_port():
    patch = rig()
    gid = groups.of(patch)[0]["id"]
    assert swap.feeding(patch, ["router1", "input1"]) == gid
    assert swap.feeding(patch, ["router1", "input2"]) is None
    assert swap.feeding(patch, ["router1", "input3"]) is None


def test_look_onto_an_input_fed_by_a_group_swaps_that_group():
    patch = rig()
    gid = groups.of(patch)[0]["id"]
    after = edits.apply(patch, swap.look_edits(patch, copy.deepcopy(LOOKS["Rings"]), ["router1", "input1"], "Rings"))
    assert groups.ids(after) == [gid]
    assert groups.find(after, gid)["library"]["name"] == "Rings"


def test_look_onto_a_hand_built_chain_replaces_it_with_a_group_so_the_next_look_swaps():
    patch = rig()
    after = edits.apply(patch, swap.look_edits(patch, copy.deepcopy(LOOKS["Grid"]), ["router1", "input2"], "Grid"))
    assert "grey" not in by_id(after)
    gid = swap.feeding(after, ["router1", "input2"])
    assert gid is not None and groups.find(after, gid)["name"] == "Grid"
    again = edits.apply(after, swap.look_edits(after, copy.deepcopy(LOOKS["Rings"]), ["router1", "input2"], "Rings"))
    assert swap.feeding(again, ["router1", "input2"]) == gid


def test_the_layout_pane_looks_opens_the_group_library():
    assert "looks" not in layout.FIXED
    old = {"windows": [{"id": "main", "root": {"split": "row", "children": [{"pane": "graph"}, {"pane": "looks"}]}}]}
    fixed = layout.normalize(old, layout.panes_for([]))
    shown = json.dumps(fixed)
    assert '"groups"' in shown and '"looks"' not in shown


def test_the_starter_rig_is_built_of_groups_from_the_built_in_looks():
    marks = sorted(g["library"]["name"] for g in groups.of(STARTER_PATCH))
    assert marks == ["Fringes", "Grid", "Rings", "Spirals"]
    for g in groups.of(STARTER_PATCH):
        assert [p["dir"] for p in g["ports"]] == ["out"] and g["name"] == g["library"]["name"]
    assert '"looks"' not in json.dumps(STARTER_PATCH["layout"])


def test_the_built_in_looks_are_built_in_groups(tmp_path):
    lib = group_library.GroupLibrary(str(tmp_path))
    for name in LOOKS:
        assert name in lib.names()
        assert lib.read(name)["instances"] == LOOKS[name]["instances"]


# --- Through the Host (GL)

@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


def make_host(ctx, folder):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(folder))


PATTERNS = {"format": 5, "instances": [
    {"id": "fringes", "module": "interference", "params": {"wavelength": 610.0}, "position": [300, 0]},
    {"id": "left", "module": "pattern", "params": {"pattern": "circles", "spacing": 0.05}, "position": [0, 0]},
    {"id": "right", "module": "pattern", "params": {"spacing": 0.04, "angle": 12.0}, "position": [0, 200]},
    {"id": "compositor1", "module": "compositor", "position": [600, 0]}],
    "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
              {"from": ["right", "phase"], "to": ["fringes", "beam_b"]},
              {"from": ["fringes", "picture"], "to": ["compositor1", "layer1"]}]}


def grouped(h):
    h.load_patch(copy.deepcopy(PATTERNS))
    h.apply_edits([{"op": "group", "ids": ["fringes", "left", "right"], "name": "Moire"},
                   {"op": "show_on_group", "param": ["left", "spacing"]}])


def test_a_swap_on_a_compositor_layers_group_keeps_its_control_addresses_and_midi_maps(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        grouped(h)
        doc = group_library.from_patch(h.patch(), "group1", "Wide")
        next(i for i in doc["instances"] if i["id"] == "left")["params"]["spacing"] = 0.08
        h.group_library.save("Wide", doc)
        h.midi_map.learn("/lumensynth/group1/spacing")
        h.midi_map.message("usb_midi", 0xB0, 7, 64)                         # binds CC 7
        assert h.apply_control_message("/lumensynth/group1/swap", ["Wide"])
        g = groups.find(h.patch(), "group1")
        left = next(m for m in g["members"] if by_id(h.patch())[m]["module"] == "pattern"
                    and by_id(h.patch())[m]["params"].get("pattern") == "circles")
        assert left != "left" and by_id(h.patch())[left]["params"]["spacing"] == 0.08
        assert any(w["to"] == ["compositor1", "layer1"] and w["from"][0] in g["members"] for w in h.patch()["wires"])
        assert h.resolve("/lumensynth/group1/spacing")[0].id == left
        assert h.apply_control_message("/lumensynth/group1/spacing", [0.06])
        assert by_id(h.patch())[left]["params"]["spacing"] == pytest.approx(0.06)
        h.midi_map.message("usb_midi", 0xB0, 7, 0)                          # the CC moves the new inside
        assert by_id(h.patch())[left]["params"]["spacing"] != pytest.approx(0.06)


def test_a_swap_is_one_undo_step(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        grouped(h)
        before = h.patch()
        h.swap_group("group1", "Rings")
        assert h.history()["undo"] == "Swap Moire to Rings"
        h.undo()
        assert h.patch() == before


def test_every_group_has_a_swap_trigger_learnable_on_midi(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        grouped(h)
        t = next(t for t in h.triggers() if t["instance"] == "group1")
        assert t == {"address": "/lumensynth/group1/swap", "instance": "group1", "trigger": "swap",
                     "quantize": "immediate", "args": ["name"]}
        h.midi_map.learn("/lumensynth/group1/swap", ["Grid"])
        h.midi_map.message("usb_midi", 0x90, 40, 100)                       # binds note 40
        h.midi_map.message("usb_midi", 0x90, 40, 100)                       # fires it
        assert groups.find(h.patch(), "group1")["library"]["name"] == "Grid"
        assert not h.apply_control_message("/lumensynth/group1/swap", ["No such group"])
        assert not h.apply_control_message("/lumensynth/group1/swap", [])


def test_look_on_the_starter_rig_brings_rings_onto_input_2_and_a_second_look_swaps_the_same_group(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(STARTER_PATCH))
        assert h.apply_control_message("/lumensynth/routera/look", [2, "Rings"])
        gid = swap.feeding(h.patch(), ["routera", "input2"])
        assert groups.find(h.patch(), gid)["library"]["name"] == "Rings"
        assert h.history()["undo"] == "Swap Rings to Rings"         # the rig's input 2 is a Group already
        assert h.apply_control_message("/lumensynth/routera/look", [2, "Spirals"])
        assert swap.feeding(h.patch(), ["routera", "input2"]) == gid
        assert groups.find(h.patch(), gid)["library"]["name"] == "Spirals"


def test_a_midi_map_learned_on_a_look_trigger_before_the_change_still_fires_it(ctx, tmp_path):
    (tmp_path / "midi_mappings.json").write_text(json.dumps({"format": 1, "mappings": [
        {"target": "/lumensynth/routera/look", "args": [2, "Grid"], "port": "usb_midi", "message": "note",
         "channel": 10, "number": 36}]}), "utf-8")
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(STARTER_PATCH))
        h.midi_map.message("usb_midi", 0x99, 36, 100)
        gid = swap.feeding(h.patch(), ["routera", "input2"])
        assert groups.find(h.patch(), gid)["library"]["name"] == "Grid"


def test_look_save_groups_the_chain_and_saves_it_to_the_group_library(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "add_instance", "instance": {"id": "router1", "module": "router"}},
                       {"op": "add_wire", "from": ["fringes", "picture"], "to": ["router1", "input1"]}])
        assert h.apply_control_message("/lumensynth/router1/look/save", [1, "Circles"])
        assert (tmp_path / "Groups" / "Circles.json").is_file()
        gid = swap.feeding(h.patch(), ["router1", "input1"])
        assert gid is not None and set(groups.find(h.patch(), gid)["members"]) == {"fringes", "left", "right"}
        assert h.apply_control_message("/lumensynth/router1/look/save", [1, "Circles"])    # saved over, as Looks were
        assert h.group_library.read("Circles")["revision"] == 2


def test_look_onto_a_hand_built_chain_is_undone_as_adding_the_group(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "add_instance", "instance": {"id": "router1", "module": "router"}},
                       {"op": "add_wire", "from": ["fringes", "picture"], "to": ["router1", "input1"]}])
        h.load_look("router1", 1, "grid")
        assert h.history()["undo"] == "Add Grid on Router 1 input1"


def test_a_save_chain_that_cant_save_leaves_the_patch_as_it_was(ctx, tmp_path):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:      # no settings folder
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "add_instance", "instance": {"id": "router1", "module": "router"}},
                       {"op": "add_wire", "from": ["fringes", "picture"], "to": ["router1", "input1"]}])
        before = h.patch()
        assert not h.apply_control_message("/lumensynth/router1/look/save", [1, "Circles"])
        assert h.patch() == before
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "add_instance", "instance": {"id": "router1", "module": "router"}},
                       {"op": "add_wire", "from": ["fringes", "picture"], "to": ["router1", "input1"]}])
        before = h.patch()
        assert not h.apply_control_message("/lumensynth/router1/look/save", [1, "a:b"])     # not a file name
        assert h.patch() == before


def test_save_chain_on_a_chain_holding_part_of_a_group_says_why(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "add_instance", "instance": {"id": "router1", "module": "router"}},
                       {"op": "add_wire", "from": ["fringes", "picture"], "to": ["router1", "input1"]},
                       {"op": "group", "ids": ["left", "right"], "name": "Pair"}])
        with pytest.raises(ManifestError, match="holds part of Pair"):
            h.save_look("router1", 1, "Circles")


def test_saved_looks_are_in_the_group_library_after_the_first_start(ctx, tmp_path):
    os.makedirs(tmp_path / "looks")
    (tmp_path / "looks" / "My look.json").write_text(json.dumps(LOOKS["Spirals"]), "utf-8")
    with make_host(ctx, tmp_path) as h:
        assert "My look" in h.group_library.names()
        h.load_patch(copy.deepcopy(STARTER_PATCH))
        assert h.apply_control_message("/lumensynth/routerb/look", [1, "My look"])
    assert (tmp_path / "looks" / "My look.json").is_file()
