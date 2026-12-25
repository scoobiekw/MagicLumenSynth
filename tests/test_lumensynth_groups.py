"""Groups (scoobiekw/MagicLumenSynth#243): a selection of node-graph boxes collapsed into one box,
with Group ports made from the wires crossing its edge and the inner parameters chosen as its
Controls. A Group is a view: its instances and wires stay in the patch as they were, so what runs
is unchanged; the patch's "groups" field (format 5) holds members, ports and Controls. Each
Control also answers at /lumensynth/<group>/<control>.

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
from lumensynth import graph_history  # noqa: E402
from lumensynth import groups  # noqa: E402
from lumensynth import looks  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.patch import PATCH_FORMAT  # noqa: E402
from test_lumensynth_midi_learn import CC  # noqa: E402
from test_lumensynth_midi_learn import Controller  # noqa: E402
from test_lumensynth_patches import assert_same_render  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


def chain():
    """Media -> Key -> Color -> Geometry -> Compositor layer1."""
    return {"format": 4, "instances": [
        {"id": "media1", "module": "media", "name": "Media 1", "position": [0, 0]},
        {"id": "key1", "module": "key", "name": "Key 1", "params": {"tolerance": 0.3}, "position": [200, 40]},
        {"id": "color1", "module": "color", "name": "Color 1", "position": [400, 20]},
        {"id": "geometry1", "module": "geometry", "name": "Geometry 1", "position": [600, 0]},
        {"id": "compositor1", "module": "compositor", "name": "Compositor 1", "position": [800, 0]}],
        "wires": [{"from": ["media1", "picture"], "to": ["key1", "picture"]},
                  {"from": ["key1", "picture"], "to": ["color1", "picture"]},
                  {"from": ["color1", "picture"], "to": ["geometry1", "picture"]},
                  {"from": ["geometry1", "picture"], "to": ["compositor1", "layer1"]}]}


THREE = ["key1", "color1", "geometry1"]


def grouped(patch=None, ids=THREE, **kw):
    patch = chain() if patch is None else patch
    return edits.apply(patch, [{"op": "group", "ids": ids, **kw}])


def show(patch, iid, pid, **kw):
    return edits.apply(patch, [{"op": "show_on_group", "param": [iid, pid], **kw}])


# --- The Group record (edits.py, groups.py)

def test_grouping_makes_one_record_with_a_port_per_wire_crossing_the_edge_and_no_controls():
    patch = chain()
    after = grouped(patch)
    assert after["instances"] == patch["instances"] and after["wires"] == patch["wires"]   # a view only
    assert after["groups"] == [{
        "id": "group1", "name": "Group 1", "members": THREE,
        "ports": [{"id": "picture", "dir": "in", "port": ["key1", "picture"]},
                  {"id": "picture", "dir": "out", "port": ["geometry1", "picture"]}],
        "controls": [], "collapsed": True, "position": [200, 0]}]      # the members' top-left


def test_an_output_wired_out_twice_is_one_port_and_two_inputs_from_outside_are_two():
    patch = chain()
    patch["instances"].append({"id": "mixer1", "module": "mixer"})
    patch["wires"] += [{"from": ["color1", "picture"], "to": ["compositor1", "layer2"]},
                       {"from": ["color1", "picture"], "to": ["compositor1", "layer3"]},
                       {"from": ["media1", "picture"], "to": ["mixer1", "a"]},
                       {"from": ["media1", "picture"], "to": ["mixer1", "b"]}]
    after = grouped(patch, ["color1", "mixer1"])
    ports = [(p["id"], p["dir"], p["port"]) for p in after["groups"][0]["ports"]]
    assert ports == [("picture", "in", ["color1", "picture"]), ("a", "in", ["mixer1", "a"]),
                     ("b", "in", ["mixer1", "b"]), ("picture", "out", ["color1", "picture"])]


def test_port_ids_on_one_side_are_told_apart():
    patch = chain()
    patch["instances"].append({"id": "media2", "module": "media"})
    patch["instances"].append({"id": "key2", "module": "key"})
    patch["wires"].append({"from": ["media2", "picture"], "to": ["key2", "picture"]})
    after = grouped(patch, ["key1", "key2"])
    assert [p["id"] for p in after["groups"][0]["ports"] if p["dir"] == "in"] == ["picture", "picture_2"]


def test_group_ids_come_from_the_same_pool_as_instance_ids():
    patch = chain()
    patch["instances"].append({"id": "group1", "module": "pattern"})
    after = grouped(patch)
    assert after["groups"][0]["id"] == "group2" and after["groups"][0]["name"] == "Group 2"
    with pytest.raises(ManifestError, match="already"):
        edits.apply(after, [{"op": "add_instance", "instance": {"id": "GROUP2", "module": "pattern"}}])
    assert edits.free_id(after, "group") == "group3"
    with pytest.raises(ManifestError, match="already"):
        grouped(chain(), ["key1"], id="color1")


def test_ungrouping_leaves_the_instances_and_wires_exactly_as_they_were():
    patch = chain()
    back = edits.apply(grouped(patch), [{"op": "ungroup", "id": "group1"}])
    assert back == {**patch, "groups": []} or back == patch


@pytest.mark.parametrize("ids, why", [([], "select"), (["nope"], "no instance"), (["key1", "group1"], "inside"),
                                      (["color1"], "already in")])
def test_grouping_nothing_an_unknown_box_another_group_or_a_member_again_is_refused(ids, why):
    with pytest.raises(ManifestError, match=why):
        edits.apply(grouped(chain(), ["key1", "color1"]), [{"op": "group", "ids": ids}])


def test_removing_an_inner_instance_prunes_its_ports_and_controls_and_an_empty_group_goes():
    patch = show(grouped(), "key1", "tolerance")
    patch = show(patch, "color1", "hue_shift")
    after = edits.apply(patch, [{"op": "remove_instance", "id": "key1"}])
    g = after["groups"][0]
    assert g["members"] == ["color1", "geometry1"]
    assert [p["port"] for p in g["ports"]] == [["geometry1", "picture"]]
    assert [c["id"] for c in g["controls"]] == ["hue_shift"]
    gone = edits.apply(after, [{"op": "remove_instance", "id": i} for i in ("color1", "geometry1")])
    assert gone.get("groups", []) == []


def test_a_wire_into_a_member_from_outside_adds_a_port_and_an_unwired_port_stays():
    patch = grouped()
    patch = edits.apply(patch, [{"op": "remove_wire", "to": ["key1", "picture"]},
                                {"op": "add_wire", "from": ["media1", "picture"], "to": ["color1", "picture"]}])
    ports = [(p["dir"], p["port"]) for p in patch["groups"][0]["ports"]]
    assert ports == [("in", ["key1", "picture"]), ("out", ["geometry1", "picture"]), ("in", ["color1", "picture"])]


def test_controls_are_shown_named_renamed_and_removed():
    patch = show(grouped(), "key1", "tolerance", name="Key")
    patch = show(patch, "color1", "hue_shift")
    g = patch["groups"][0]
    assert g["controls"] == [{"id": "tolerance", "name": "Key", "param": ["key1", "tolerance"]},
                             {"id": "hue_shift", "name": "Hue Shift", "param": ["color1", "hue_shift"]}]
    patch = edits.apply(patch, [{"op": "rename_control", "id": "group1", "control": "hue_shift", "name": "Hue"}])
    assert patch["groups"][0]["controls"][1]["name"] == "Hue"
    patch = edits.apply(patch, [{"op": "remove_from_group", "id": "group1", "control": "tolerance"}])
    assert [c["id"] for c in patch["groups"][0]["controls"]] == ["hue_shift"]
    with pytest.raises(ManifestError, match="already"):
        show(patch, "color1", "hue_shift")
    with pytest.raises(ManifestError, match="isn't in a Group"):
        show(patch, "media1", "speed")


def test_a_control_kept_off_the_controller_layout_keeps_its_flag_through_a_group_op():
    """"on_controller": false (#589) rides a grouping (a library or a paste) and only when false."""
    patch = grouped(controls=[{"param": ["key1", "tolerance"], "on_controller": False},
                              {"param": ["color1", "hue_shift"], "on_controller": True}])
    tolerance, hue = patch["groups"][0]["controls"]
    assert tolerance["on_controller"] is False and not groups.on_controller(tolerance)
    assert "on_controller" not in hue and groups.on_controller(hue)


def test_the_flags_old_name_is_still_read_and_kept_under_the_new_one():
    """Before the Layout document (#688) the flag was "touchosc": a patch saved then still keeps
    its Control off the page, and a grouping writes it under the name it has now."""
    assert not groups.on_controller({"touchosc": False}) and groups.on_controller({"touchosc": True})
    assert groups.on_controller({"touchosc": False, "on_controller": True})         # the new name wins
    patch = grouped(controls=[{"param": ["key1", "tolerance"], "touchosc": False}])
    assert patch["groups"][0]["controls"][0] == {"id": "tolerance", "name": "Tolerance", "param": ["key1", "tolerance"],
                                                 "on_controller": False}


def test_a_control_laid_out_on_another_groups_page_keeps_its_placement_through_a_group_op():
    """"touchosc_page" (MagicLumenSynth#654) rides a grouping (a library or a paste) when it names
    something, and is dropped when it doesn't."""
    patch = grouped(controls=[{"param": ["key1", "tolerance"], "touchosc_page": "logo"},
                              {"param": ["color1", "hue_shift"], "touchosc_page": ""},
                              {"param": ["color1", "saturation"], "touchosc_page": 3}])
    tolerance, hue, saturation = patch["groups"][0]["controls"]
    assert tolerance["touchosc_page"] == "logo" and groups.touchosc_page(tolerance) == "logo"
    assert "touchosc_page" not in hue and "touchosc_page" not in saturation
    assert groups.touchosc_page(hue) is None and groups.touchosc_page({"touchosc_page": 3}) is None


def test_a_control_with_reveal_keeps_it_through_a_group_op():
    patch = grouped(controls=[{"param": ["key1", "tolerance"], "reveal": True},
                              {"param": ["color1", "hue_shift"], "reveal": "yes"}])
    tolerance, hue = patch["groups"][0]["controls"]
    assert groups.reveals(tolerance) and tolerance["reveal"] is True
    assert "reveal" not in hue and not groups.reveals(hue)


def test_two_controls_of_the_same_parameter_name_get_ids_told_apart():
    patch = chain()
    patch["instances"].append({"id": "key2", "module": "key"})
    patch = show(show(grouped(patch, ["key1", "key2"]), "key1", "tolerance"), "key2", "tolerance")
    assert [c["id"] for c in patch["groups"][0]["controls"]] == ["tolerance", "tolerance_2"]


def test_a_group_is_renamed_and_placed_as_a_box_is():
    patch = edits.apply(grouped(), [{"op": "rename", "id": "GROUP1", "name": "Layer FX"},
                                    {"op": "place", "id": "group1", "position": [10, 20]}])
    assert patch["groups"][0]["name"] == "Layer FX" and patch["groups"][0]["position"] == [10.0, 20.0]


def test_a_box_added_inside_an_opened_group_joins_it():
    patch = edits.apply(grouped(), [{"op": "add_instance", "group": "group1",
                                     "instance": {"module": "pattern", "position": [-130, 45]}}])
    assert groups.find(patch, "group1")["members"] == [*THREE, "pattern1"]
    assert patch["instances"][-1]["position"] == [-130, 45]     # where the click put it (#436)
    patch = edits.apply(patch, [{"op": "insert_instance", "group": "group1", "instance": {"module": "color"},
                                 "on": ["color1", "picture"]}], lambda inst: ("picture", "picture"))
    assert "color2" in groups.find(patch, "group1")["members"]
    with pytest.raises(ManifestError, match="no Group"):
        edits.apply(patch, [{"op": "add_instance", "group": "nope", "instance": {"module": "pattern"}}])


def test_group_edits_compile_nothing():
    assert {"group", "ungroup", "show_on_group", "remove_from_group", "rename_control"} <= set(edits.IN_PLACE)


def test_a_matrix_with_salvos_wired_across_the_edge_cant_be_grouped():
    patch = chain()
    patch["instances"].append({"id": "matrix1", "module": "matrix", "salvos": {"A": {"output1": 1}}})
    patch["wires"].append({"from": ["geometry1", "picture"], "to": ["matrix1", "input1"]})
    with pytest.raises(ManifestError, match="Salvo"):
        grouped(patch, ["matrix1"])
    grouped(patch, ["geometry1", "matrix1"])            # its Salvos name only ports inside


def test_a_bus_router_can_be_grouped_without_what_feeds_it():
    """docs/adr/0018: its input is a Group port, so what feeds it can be a Group of its own beside it."""
    patch = chain()
    patch["instances"].append({"id": "router1", "module": "router"})
    patch["wires"].append({"from": ["geometry1", "picture"], "to": ["router1", "input1"]})
    after = grouped(grouped(patch, ["router1"]), THREE)
    assert after["instances"] == edits.apply(patch, [])["instances"] and after["wires"] == patch["wires"]
    assert groups.find(after, "group1")["ports"] == [{"id": "input1", "dir": "in", "port": ["router1", "input1"]}]
    after = edits.apply(after, [{"op": "add_wire", "from": ["media1", "picture"], "to": ["router1", "input2"]}])    # and wired later
    assert [p["id"] for p in groups.find(after, "group1")["ports"]] == ["input1", "input2"]


# --- Copy, Paste and Duplicate (looks.py)

def test_copying_a_group_copies_its_members_and_its_record():
    patch = show(grouped(), "key1", "tolerance")
    clip = looks.cut(patch, ["group1"])
    assert [i["id"] for i in clip["instances"]] == THREE
    assert clip["groups"] == patch["groups"]


def test_pasting_a_group_makes_a_second_one_with_fresh_ids():
    patch = show(edits.apply(grouped(), [{"op": "rename", "id": "group1", "name": "Layer FX 1"}]), "key1", "tolerance")
    batch, ids = looks.paste_edits(patch, looks.cut(patch, ["group1"]), offset=(40, 40))
    after = edits.apply(patch, batch)
    assert ids == ["key2", "color2", "geometry2", "group2"]
    copy_ = groups.find(after, "group2")
    assert copy_["name"] == "Layer FX 2"
    assert copy_["members"] == ["key2", "color2", "geometry2"]
    assert [p["port"] for p in copy_["ports"]] == [["key2", "picture"], ["geometry2", "picture"]]
    assert copy_["controls"] == [{"id": "tolerance", "name": "Tolerance", "param": ["key2", "tolerance"]}]
    assert copy_["position"] == [240, 40]
    assert groups.find(after, "group1") == groups.find(patch, "group1")


def test_a_clip_of_a_group_and_a_box_outside_it_keeps_the_box_out_of_the_copy():
    patch = grouped(chain(), ["key1", "color1"])
    clip = looks.cut(patch, ["group1", "geometry1"])
    batch, ids = looks.paste_edits(patch, clip)
    after = edits.apply(patch, batch)
    assert groups.find(after, "group2")["members"] == ["key2", "color2"]
    assert "geometry2" in ids


# --- Undo labels (graph_history.py)

def test_each_group_edit_has_its_own_undo_label():
    before = show(grouped(), "key1", "tolerance")
    assert graph_history.label(chain(), [{"op": "group", "ids": THREE}]) == "Group 3 boxes"
    assert graph_history.label(before, [{"op": "ungroup", "id": "group1"}]) == "Ungroup Group 1"
    assert graph_history.label(grouped(), [{"op": "show_on_group", "param": ["key1", "tolerance"]}]) \
        == "Show Tolerance on Group 1"
    assert graph_history.label(before, [{"op": "remove_from_group", "id": "group1", "control": "tolerance"}]) \
        == "Remove Tolerance from Group 1"
    assert graph_history.label(before, [{"op": "rename", "id": "group1", "name": "X"}]) == "Rename Group 1"
    assert graph_history.label(before, [{"op": "rename_control", "id": "group1", "control": "tolerance",
                                         "name": "X"}]) == "Rename Tolerance on Group 1"


def test_the_history_sees_a_change_to_groups_alone():
    assert graph_history.structure(chain()) != graph_history.structure(grouped())


# --- The Host

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, folder=None):
    return Host((96, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES],
                folder=None if folder is None else str(folder))


PATTERNS = {"format": 4, "instances": [
    {"id": "fringes", "module": "interference", "params": {"wavelength": 610.0}, "position": [300, 0]},
    {"id": "left", "module": "pattern", "params": {"pattern": "circles", "spacing": 0.05, "spin": 10.0},
     "position": [0, 0]},
    {"id": "right", "module": "pattern", "params": {"spacing": 0.04, "angle": 12.0}, "position": [0, 200]},
    {"id": "pattern9", "module": "pattern", "params": {"spacing": 0.03}, "position": [0, 400]}],
    "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
              {"from": ["right", "phase"], "to": ["fringes", "beam_b"]}]}


def frame(h, iid, t=0.75):
    h.set_time(t)
    h.run_frame()
    return h.read_output(iid)


def test_the_patch_format_is_5():
    assert PATCH_FORMAT == 5


def test_grouping_three_instances_draws_the_same_and_ungrouping_gives_the_patch_back(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.watch(["fringes"])
        want, before = frame(h, "fringes"), h.patch()
        h.apply_edits([{"op": "group", "ids": ["fringes", "left", "right"]}])
        assert_same_render(frame(h, "fringes"), want)
        assert [g["members"] for g in h.patch()["groups"]] == [["fringes", "left", "right"]]
        h.apply_edits([{"op": "ungroup", "id": "group1"}])
        after = h.patch()
        assert {k: v for k, v in after.items() if k != "groups"} == before
        assert after.get("groups", []) == []


def test_a_control_answers_at_the_groups_address_and_midi_learn_takes_it(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["fringes", "left", "right"]},
                       {"op": "show_on_group", "param": ["left", "spacing"], "name": "Spacing"}])
        assert h.apply_control_message("/lumensynth/group1/spacing", [0.07])
        spacing = lambda: next(i for i in h.patch()["instances"] if i["id"] == "left")["params"]["spacing"]  # noqa: E731
        assert spacing() == pytest.approx(0.07)
        assert h.apply_control_message("/lumensynth/GROUP1/spacing/norm", [0.0])
        assert spacing() == pytest.approx(h.resolve("/lumensynth/left/spacing")[1].range[0])
        assert h.apply_control_message("/lumensynth/group1/spacing/mod/shape", ["sine"])
        assert "spacing" in next(i for i in h.patch()["instances"] if i["id"] == "left")["mods"]
        assert h.apply_control_message("/lumensynth/left/spacing", [0.05])     # the inner address too
        assert not h.apply_control_message("/lumensynth/group1/nope", [1])
        pad = Controller(h)
        h.midi_map.learn("/lumensynth/group1/spacing")
        pad.send(CC, 21, 127)                       # binds it
        pad.send(CC, 21, 0)
        assert spacing() == pytest.approx(h.resolve("/lumensynth/left/spacing")[1].range[0])
        assert h.midi_map.mappings()[0]["target"] == "/lumensynth/group1/spacing"


def test_feedback_sends_each_controls_value_at_the_groups_address_too(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["left"]}, {"op": "show_on_group", "param": ["left", "spacing"]}])
        sent = dict(h.controls())
        assert sent["/lumensynth/group1/spacing"] == sent["/lumensynth/left/spacing"]


def test_removing_an_inner_instance_over_osc_prunes_the_group(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["fringes", "left", "right"]},
                       {"op": "show_on_group", "param": ["left", "spacing"]}])
        assert h.apply_control_message("/lumensynth/instance/remove", ["left"])
        h.run_frame()
        g = h.patch()["groups"][0]
        assert g["members"] == ["fringes", "right"] and g["controls"] == []
        assert all(p["port"][0] != "left" for p in g["ports"])
        assert not h.apply_control_message("/lumensynth/group1/spacing", [0.07])


def test_a_format_4_patch_opens_and_a_format_5_patch_with_groups_round_trips(ctx, tmp_path):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        assert "groups" not in h.patch()
        h.apply_edits([{"op": "group", "ids": ["left", "right"], "name": "Decks"},
                       {"op": "show_on_group", "param": ["right", "angle"]}])
        h.save_patch(tmp_path / "grouped.json")
        saved = json.loads((tmp_path / "grouped.json").read_text(encoding="utf-8"))
        assert saved["format"] == 5 and saved["groups"][0]["name"] == "Decks"
        h.new_patch()
        h.open_patch(tmp_path / "grouped.json")
        assert h.patch()["groups"] == saved["groups"]
        assert h.apply_control_message("/lumensynth/group1/angle", [30.0])


def test_a_patch_opened_with_a_group_naming_a_gone_instance_drops_it(ctx):
    with make_host(ctx) as h:
        h.load_patch({**copy.deepcopy(PATTERNS), "format": 5, "groups": [
            {"id": "group1", "name": "G", "members": ["left", "ghost"], "collapsed": True,
             "ports": [{"id": "phase", "dir": "out", "port": ["ghost", "phase"]}],
             "controls": [{"id": "x", "name": "X", "param": ["ghost", "spacing"]}]}]})
        g = h.patch()["groups"][0]
        assert g["members"] == ["left"] and g["controls"] == []
        assert [p["port"] for p in g["ports"]] == [["left", "phase"]]


def test_a_control_on_a_parameter_the_module_hasnt_is_refused_and_nothing_changes(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["left"]}])
        before = h.patch()
        with pytest.raises(ManifestError, match="no parameter"):
            h.apply_edits([{"op": "show_on_group", "param": ["left", "nope"]}])
        assert h.patch() == before


def test_duplicating_a_group_gives_a_second_group_whose_controls_answer_at_its_own_address(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["left", "right"]},
                       {"op": "show_on_group", "param": ["left", "spacing"]}])
        ids = node_graph.duplicate(h, ["group1"])
        assert ids == ["pattern1", "pattern2", "group2"]     # copies are numbered by module
        patch = h.patch()
        g2 = groups.find(patch, "group2")
        assert g2["members"] == ids[:2] and g2["controls"][0]["param"] == ["pattern1", "spacing"]
        assert h.apply_control_message("/lumensynth/group2/spacing", [0.09])
        params = {i["id"]: i["params"] for i in h.patch()["instances"]}
        assert params["pattern1"]["spacing"] == pytest.approx(0.09) and params["left"]["spacing"] == pytest.approx(0.05)
        assert h.history()["undo"] == "Duplicate"


def test_group_ungroup_and_controls_are_one_undo_step_each(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        p0 = h.patch()
        h.apply_edits([{"op": "group", "ids": ["fringes", "left", "right"]}])
        p1 = h.patch()
        h.apply_edits([{"op": "show_on_group", "param": ["left", "spacing"]}])
        p2 = h.patch()
        h.apply_edits([{"op": "ungroup", "id": "group1"}])
        assert h.history()["undo"] == "Ungroup Group 1"
        h.undo()
        assert h.patch() == p2
        h.undo()
        assert h.patch() == p1
        h.undo()
        assert h.patch() == {**p0, **({"groups": []} if "groups" in h.patch() else {})}
        h.redo()
        h.redo()
        assert h.patch() == p2


def test_renaming_an_instance_id_moves_its_group_membership_and_a_group_id_cant_be_taken(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["left"]}, {"op": "show_on_group", "param": ["left", "spacing"]}])
        h.rename_instance("left", "deck_a")
        g = h.patch()["groups"][0]
        assert g["members"] == ["deck_a"] and g["controls"][0]["param"] == ["deck_a", "spacing"]
        assert g["ports"][0]["port"][0] == "deck_a"
        with pytest.raises(ValueError, match="already"):
            h.rename_instance("right", "group1")


# --- The node graph (node_graph.py, page.html)

def test_the_graph_describes_each_group_with_its_ports_kinds_controls_and_place(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["left", "right"], "name": "Decks"},
                       {"op": "show_on_group", "param": ["right", "angle"]}])
        shown = node_graph.describe(h)
    g = shown["groups"][0]
    assert (g["id"], g["name"], g["members"]) == ("group1", "Decks", ["left", "right"])
    assert [(p["id"], p["dir"], p["kind"]) for p in g["outputs"]] == [("phase", "out", "phase"),
                                                                     ("phase_2", "out", "phase")]
    assert g["inputs"] == [] and g["thumb"] == "left"           # its first output's instance
    assert g["controls"] == [{"id": "angle", "name": "Angle", "param": ["right", "angle"],
                              "address": "/lumensynth/group1/angle", "on_controller": True}]
    assert g["place"] == [0, 0]
    assert {b["id"]: b.get("group") for b in shown["instances"]} == {
        "fringes": None, "left": "group1", "right": "group1", "pattern9": None}


def test_the_add_menus_headings_are_categories_in_code(ctx):
    with make_host(ctx) as h:
        shown = node_graph.describe(h)
    assert set(shown["categories"]) == set(node_graph.CATEGORIES)
    assert all("category" in m for m in shown["modules"])
    assert not hasattr(node_graph, "GROUP_COLOURS") and not hasattr(node_graph, "GROUPS")


def test_tidy_lays_out_a_group_as_one_box_and_keeps_its_inside_apart(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["left", "right"]}])
        laid = node_graph.tidy(h)
        assert "group1" in laid
        assert groups.find(h.patch(), "group1")["position"] == laid["group1"]
        assert h.history()["undo"] == "Tidy"


def page():
    return page_source.page_text()


def test_the_page_groups_opens_and_shows_controls():
    text = page()
    start = text.index("const graphPane = (() => {")
    graph = text[start:]
    assert 'keyBindings.on("graph_group",' in graph and 'keyBindings.on("graph_ungroup",' in graph
    assert '{op: "group", ids' in graph and '{op: "ungroup", id' in graph
    assert "breadcrumb" in graph and 'keyBindings.on("graph_leave",' in graph and 'keyBindings.on("graph_open",' in graph
    assert "Show in Group controls (" in text and "Remove from Group" not in text      # one tick, on and off
    assert '"show_on_group"' in text and '"remove_from_group"' in text and '"rename_control"' in text
    assert "window.graphOpen" in graph and "window.graphGroup" in graph


def test_the_glossary_names_group_group_port_and_control():
    with open(os.path.join(ROOT, "GLOSSARY.md"), encoding="utf-8") as f:
        text = f.read()
    for term in ("**Group**:", "**Group port**:", "**Control** (of a Group):"):
        assert term in text
    parameter = text[text.index("**Parameter**:"):]
    assert "_Avoid_: control (a Group's Control" in parameter[:parameter.index("\n\n")]


# --- Review fixes

def test_a_group_position_that_isnt_one_is_refused():
    for bad in ("x", [1, 2, 3], [True, 0]):
        with pytest.raises(ManifestError, match="position"):
            grouped(position=bad)


def test_malformed_or_clashing_group_records_are_dropped_not_raised():
    patch = {**chain(), "groups": [{"id": "g", "members": None}, "junk", {"id": "h", "members": 3},
                                   {"id": "key1", "members": ["color1"]},
                                   {"id": "ok", "members": ["color1"], "ports": None, "controls": "x"}]}
    groups.prune(patch)
    assert [(g["id"], g["members"], g["controls"]) for g in patch["groups"]] == [("ok", ["color1"], [])]


def test_wiring_a_grouped_matrix_with_salvos_from_outside_later_is_refused():
    patch = chain()
    patch["instances"].append({"id": "matrix1", "module": "matrix", "salvos": {"A": {"output1": 1}}})
    patch["wires"].append({"from": ["geometry1", "picture"], "to": ["matrix1", "input1"]})
    patch = grouped(patch, ["geometry1", "matrix1"])
    with pytest.raises(ManifestError, match="Salvo"):
        edits.apply(patch, [{"op": "add_wire", "from": ["media1", "picture"], "to": ["matrix1", "input2"]}])
    edits.apply(patch, [{"op": "place", "id": "group1", "position": [0, 0]}])     # other edits still apply


def test_pasting_into_an_opened_group_makes_the_copies_members():
    patch = grouped()
    batch, ids = looks.paste_edits(patch, looks.cut(patch, ["key1"]), offset=(40, 40), group="group1")
    after = edits.apply(patch, batch)
    assert ids == ["key2"] and groups.find(after, "group1")["members"] == [*THREE, "key2"]
    with pytest.raises(ManifestError, match="inside another Group"):
        looks.paste_edits(patch, looks.cut(patch, ["group1"]), group="group1")


def test_pasted_ids_never_take_a_group_id():
    patch = grouped(chain(), ["key1"], id="color2")
    batch, ids = looks.paste_edits(patch, looks.cut(patch, ["color1"]))
    assert ids == ["color3"]


def test_undo_labels_use_the_given_name_and_count_groups():
    patch = grouped(grouped(chain(), ["key1"]), ["color1"])
    assert graph_history.label(patch, [{"op": "ungroup", "id": "group1"}, {"op": "ungroup", "id": "group2"}]) \
        == "Ungroup 2 Groups"
    assert graph_history.label(patch, [{"op": "show_on_group", "param": ["key1", "tolerance"], "name": "Key"}]) \
        == "Show Key on Group 1"


def test_duplicating_inside_an_opened_group_through_the_host_keeps_the_copy_inside(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["left", "right"]}])
        ids = node_graph.duplicate(h, ["left"], group="group1")
        assert groups.find(h.patch(), "group1")["members"] == ["left", "right", *ids]
        assert h.history()["undo"] == "Duplicate"


def test_the_page_pastes_and_duplicates_into_the_opened_group_and_counts_boxes_from_the_state():
    graph = page()[page().index("const graphPane = (() => {"):]
    assert graph.count("...(opened ? {group: opened} : {})") == 2
    assert "instances: expectedBoxes()" in graph and "state.instances.filter" in graph


def test_live_edits_apply_with_a_control_and_a_perform_entry_on_a_grown_row(ctx):
    """MagicLumenSynth#560: a Control and a Perform entry on a Compositor's grown row (opacity2,
    there only because layer1 is wired) don't stop the patch's live edits."""
    patch = grouped(ids=["geometry1", "compositor1"])
    patch = show(patch, "compositor1", "opacity2", name="Layer 2")
    patch = edits.apply(patch, [{"op": "show_in_perform", "param": ["compositor1", "opacity2"]}])
    with make_host(ctx) as h:
        h.load_patch(patch)
        h.apply_edits([{"op": "rename_control", "id": "group1", "control": "opacity2", "name": "Top"}])
        h.apply_edits([{"op": "place", "id": "media1", "position": [10, 10]}])
        h.apply_edits([{"op": "rename", "id": "key1", "name": "Keyer"}])
        after = h.patch()
    assert [c["name"] for c in after["groups"][0]["controls"]] == ["Top"]
    instances = {i["id"]: i for i in after["instances"]}
    assert instances["media1"]["position"] == [10, 10]
    assert instances["key1"]["name"] == "Keyer"
