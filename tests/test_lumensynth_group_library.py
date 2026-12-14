"""The Group library (scoobiekw/MagicLumenSynth#244): Groups (#243) saved as files in the settings
folder's Groups folder, listed in the node graph's add menu and the Group library pane, placed with
fresh ids as one live edit (onto a wire: wired through), and moved between computers by Export and
Import (or the clipboard). A Look file reads as a Group with one output.

The library-level tests need no GL; the Host ones skip without an OpenGL 3.3 context."""
import copy
import json
import os
import re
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
from lumensynth import menu  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.group_library import FORMAT  # noqa: E402
from lumensynth.group_library import GroupExists  # noqa: E402
from lumensynth.group_library import GroupLibrary  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.rig import LOOKS  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_patches import assert_same_render  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
THREE = ["key1", "color1", "geometry1"]


def chain():
    """Media -> [Key -> Color -> Geometry, grouped, two Controls] -> Compositor layer1."""
    patch = {"format": 5, "instances": [
        {"id": "media1", "module": "media", "name": "Media 1", "position": [0, 0]},
        {"id": "key1", "module": "key", "version": "0.1.0", "name": "Key 1", "params": {"tolerance": 0.3},
         "position": [200, 40]},
        {"id": "color1", "module": "color", "version": "0.1.0", "name": "Color 1", "params": {"hue_shift": 40.0},
         "mods": {"saturation": {"shape": "sine", "sync": False, "rate": 0.5, "phase": 0.0, "depth": 0.2}},
         "position": [400, 20]},
        {"id": "geometry1", "module": "geometry", "version": "0.1.0", "name": "Geometry 1", "position": [600, 0]},
        {"id": "compositor1", "module": "compositor", "name": "Compositor 1", "position": [800, 0]}],
        "wires": [{"from": ["media1", "picture"], "to": ["key1", "picture"]},
                  {"from": ["key1", "picture"], "to": ["color1", "picture"]},
                  {"from": ["color1", "picture"], "to": ["geometry1", "picture"]},
                  {"from": ["geometry1", "picture"], "to": ["compositor1", "layer1"]}]}
    return edits.apply(patch, [{"op": "group", "ids": THREE, "name": "Layer FX 1"},
                               {"op": "show_on_group", "param": ["key1", "tolerance"], "name": "Key"},
                               {"op": "show_on_group", "param": ["color1", "hue_shift"]}])


def empty():
    return {"format": 5, "instances": [], "wires": []}


def by_id(patch):
    return {i["id"]: i for i in patch["instances"]}


def saved(name="Layer FX"):
    return group_library.from_patch(chain(), "group1", name, description="Key, colour, place")


# --- The Group file (group_library.from_patch)

def test_a_group_file_has_its_format_name_description_revision_members_wires_ports_and_controls():
    doc = saved()
    assert doc["format"] == FORMAT and doc["name"] == "Layer FX" and doc["revision"] == 1
    assert doc["description"] == "Key, colour, place"
    assert [i["id"] for i in doc["instances"]] == THREE
    assert [i["version"] for i in doc["instances"]] == ["0.1.0"] * 3              # versions pinned
    assert by_id(doc)["key1"]["params"] == {"tolerance": 0.3}                      # the Control values
    assert by_id(doc)["color1"]["mods"]["saturation"]["depth"] == 0.2
    assert doc["wires"] == [{"from": ["key1", "picture"], "to": ["color1", "picture"]},
                            {"from": ["color1", "picture"], "to": ["geometry1", "picture"]}]   # only inside
    g = doc["group"]
    assert g["name"] == "Layer FX 1"
    assert g["ports"] == [{"id": "picture", "dir": "in", "port": ["key1", "picture"]},
                          {"id": "picture", "dir": "out", "port": ["geometry1", "picture"]}]
    assert [(c["id"], c["name"], c["param"]) for c in g["controls"]] == [
        ("tolerance", "Key", ["key1", "tolerance"]), ("hue_shift", "Hue Shift", ["color1", "hue_shift"])]
    assert "members" not in g and "library" not in g and "id" not in g    # every instance is a member
    json.dumps(doc)


def test_saving_something_that_isnt_a_group_is_refused():
    with pytest.raises(ManifestError, match="no Group"):
        group_library.from_patch(chain(), "key1", "X")


# --- Placing (group_library.place_edits): AC "same members, wiring, Controls and values, fresh ids"

def placed(patch, doc, **kw):
    batch, ids = group_library.place_edits(patch, doc, **kw)
    return edits.apply(patch, batch), ids


def test_placing_a_saved_group_in_a_new_patch_gives_the_same_members_wiring_controls_and_values():
    doc = saved()
    after, ids = placed(empty(), doc, at=[50, 60])
    (g,) = groups.of(after)
    assert ids == g["members"] + [g["id"]]
    inside = by_id(after)
    assert [inside[m]["module"] for m in g["members"]] == ["key", "color", "geometry"]
    assert inside[g["members"][0]]["params"] == {"tolerance": 0.3}
    assert inside[g["members"][1]]["mods"]["saturation"]["depth"] == 0.2
    k, c, geo = g["members"]
    assert after["wires"] == [{"from": [k, "picture"], "to": [c, "picture"]},
                              {"from": [c, "picture"], "to": [geo, "picture"]}]
    assert [(p["dir"], p["port"]) for p in g["ports"]] == [("in", [k, "picture"]), ("out", [geo, "picture"])]
    assert [(x["name"], x["param"]) for x in g["controls"]] == [("Key", [k, "tolerance"]),
                                                                ("Hue Shift", [c, "hue_shift"])]
    assert g["library"] == {"name": "Layer FX", "revision": 1}
    assert g["position"] == [50, 60]                          # its members' top-left: at the click


def test_placing_twice_gives_fresh_ids_each_time():
    doc = saved()
    once, first = placed(chain(), doc)
    twice, second = placed(once, doc)
    assert not set(first) & set(second)
    assert len(groups.of(twice)) == 3
    taken = [i["id"] for i in twice["instances"]] + groups.ids(twice)
    assert len(taken) == len(set(taken))


def test_dropping_a_library_group_on_a_wire_inserts_it_wired_through():
    patch = edits.apply(empty(), [
        {"op": "add_instance", "instance": {"id": "media1", "module": "media"}},
        {"op": "add_instance", "instance": {"id": "compositor1", "module": "compositor"}},
        {"op": "add_wire", "from": ["media1", "picture"], "to": ["compositor1", "layer2"]}])
    after, ids = placed(patch, saved(), on=["compositor1", "layer2"])
    g = groups.of(after)[0]
    k, c, geo = g["members"]
    wires = [(tuple(w["from"]), tuple(w["to"])) for w in after["wires"]]
    assert (("media1", "picture"), (k, "picture")) in wires
    assert ((geo, "picture"), ("compositor1", "layer2")) in wires
    assert (("media1", "picture"), ("compositor1", "layer2")) not in wires
    assert len(wires) == 4


def test_dropping_on_an_input_port_wires_its_first_output_there():
    patch = edits.apply(empty(), [{"op": "add_instance", "instance": {"id": "compositor1", "module": "compositor"}}])
    after, _ = placed(patch, saved(), into=["compositor1", "layer3"])
    geo = groups.of(after)[0]["members"][2]
    assert {"from": [geo, "picture"], "to": ["compositor1", "layer3"]} in after["wires"]


def test_dropping_on_a_port_or_wire_that_isnt_there_is_refused():
    with pytest.raises(ManifestError):
        group_library.place_edits(empty(), saved(), on=["compositor1", "layer2"])


def test_a_look_file_comes_in_as_a_group_with_one_output_and_no_inputs_or_controls():
    after, ids = placed(empty(), copy.deepcopy(LOOKS["Rings"]), name="Rings")
    (g,) = groups.of(after)
    assert len(g["members"]) == 3 and g["controls"] == []
    assert [p["dir"] for p in g["ports"]] == ["out"]
    assert g["ports"][0]["port"] == [by_id(after)[g["members"][0]]["id"], "picture"]
    assert g["name"] == "Rings" and g["library"] == {"name": "Rings", "revision": 1}
    assert len(after["wires"]) == 2


def test_a_group_file_from_a_newer_build_is_refused_and_nothing_changes():
    doc = {**saved(), "format": FORMAT + 1}
    patch = chain()
    before = copy.deepcopy(patch)
    with pytest.raises(ManifestError, match="newer"):
        group_library.place_edits(patch, doc)
    assert patch == before


@pytest.mark.parametrize("junk", [{}, {"format": 1}, {"format": 1, "instances": [], "group": {}},
                                  {"format": 1, "instances": [{"id": "a", "module": "key"}], "group": []},
                                  [1, 2]])
def test_a_file_that_isnt_a_group_is_refused_with_a_message(junk):
    with pytest.raises(ManifestError):
        group_library.place_edits(empty(), junk)


# --- The library (GroupLibrary): the Groups folder in the settings folder

def test_a_saved_group_is_a_file_in_the_groups_folder_and_reads_back(tmp_path):
    lib = GroupLibrary(str(tmp_path))
    kept = lib.save("Layer FX", saved())
    assert kept == {"name": "Layer FX", "revision": 1}
    path = tmp_path / "Groups" / "Layer FX.json"
    assert path.is_file()
    assert json.loads(path.read_text("utf-8"))["group"]["name"] == "Layer FX 1"
    assert lib.read("layer fx")["instances"] == saved()["instances"]


def test_saving_over_a_name_asks_first_then_bumps_the_revision(tmp_path):
    lib = GroupLibrary(str(tmp_path))
    lib.save("Mine", saved())
    with pytest.raises(GroupExists) as e:
        lib.save("mine", saved())
    assert e.value.name == "Mine"
    assert lib.save("mine", saved(), replace=True) == {"name": "mine", "revision": 2}
    assert lib.read("Mine")["revision"] == 2 and lib.read("Mine")["name"] == "mine"


def test_a_group_saved_in_a_sub_folder_shows_in_a_submenu(tmp_path):
    lib = GroupLibrary(str(tmp_path))
    lib.save("Layers/Layer FX", saved())
    assert (tmp_path / "Groups" / "Layers" / "Layer FX.json").is_file()
    menu = node_graph.add_menu([], None, lib.menu())
    heading = next(m for m in menu if m["label"] == "Groups")
    sub = next(it for it in heading["items"] if it.get("label") == "Layers")
    assert sub["items"] == [{"label": "Layer FX", "title": "Key, colour, place", "library_group": "Layers/Layer FX"}]
    assert "Layers/Layer FX" in lib.names()


def test_the_groups_heading_comes_after_the_modules_headings_with_the_built_in_layer_fx(tmp_path):
    lib = GroupLibrary(str(tmp_path))
    menu = node_graph.add_menu([], None, lib.menu())
    assert menu[-1]["label"] == "Groups"
    assert any(it.get("library_group") == "Layer FX" for it in menu[-1]["items"])


@pytest.mark.parametrize("name", ["", "a/../b", "/x", "x/", "con", "a:b", "x" * 65, "a//b"])
def test_a_name_that_cant_be_a_file_is_refused(tmp_path, name):
    with pytest.raises(ValueError):
        GroupLibrary(str(tmp_path)).save(name, saved())


def test_the_built_in_layer_fx_is_key_color_geometry_with_controls_and_a_users_own_wins(tmp_path):
    lib = GroupLibrary(str(tmp_path))
    built_in = lib.read("Layer FX")
    assert [i["module"] for i in built_in["instances"]] == ["key", "color", "geometry"]
    assert len(built_in["group"]["controls"]) >= 3
    after, _ = placed(empty(), built_in)
    assert len(groups.of(after)[0]["members"]) == 3
    assert [x["builtin"] for x in lib.listing() if x["name"] == "Layer FX"] == [True]
    lib.save("layer fx", {**saved(), "description": "mine"})
    assert lib.read("Layer FX")["description"] == "mine"
    assert [x["builtin"] for x in lib.listing() if x["name"].lower() == "layer fx"] == [False]


def test_the_listing_follows_files_changed_on_disk(tmp_path):
    lib = GroupLibrary(str(tmp_path))
    lib.save("Mine", {**saved(), "description": "one"})
    assert [x["description"] for x in lib.listing() if x["name"] == "Mine"] == ["one"]
    lib.save("Mine", {**saved(), "description": "a longer two"}, replace=True)
    assert [x["description"] for x in lib.listing() if x["name"] == "Mine"] == ["a longer two"]
    lib.delete("Mine")
    assert [x["name"] for x in lib.listing()] == sorted(group_library.BUILT_IN, key=str.lower)   # the built-in ones (#246: the Looks too)


def test_a_look_file_in_the_groups_folder_is_listed_and_reads_as_a_group(tmp_path):
    os.makedirs(tmp_path / "Groups")
    (tmp_path / "Groups" / "Rings.json").write_text(json.dumps(LOOKS["Rings"]), "utf-8")
    lib = GroupLibrary(str(tmp_path))
    assert "Rings" in lib.names()
    after, _ = placed(empty(), lib.read("Rings"), name="Rings")
    assert [p["dir"] for p in groups.of(after)[0]["ports"]] == ["out"]


def test_export_then_import_on_a_fresh_settings_folder_brings_the_group_back(tmp_path):
    a, b = GroupLibrary(str(tmp_path / "a")), GroupLibrary(str(tmp_path / "b"))
    a.save("Layers/Layer FX", saved())
    text, filename = a.export("Layers/Layer FX")
    assert filename == "Layer FX.json"
    assert b.import_text(text) == {"name": "Layer FX", "revision": 1}
    assert b.read("Layer FX")["instances"] == a.read("Layers/Layer FX")["instances"]
    with pytest.raises(GroupExists):
        b.import_text(text)
    assert b.import_text(text, name="Copy of it")["name"] == "Copy of it"


def test_importing_a_newer_or_broken_file_is_refused_and_nothing_is_kept(tmp_path):
    lib = GroupLibrary(str(tmp_path))
    with pytest.raises(ValueError, match="newer"):
        lib.import_text(json.dumps({**saved(), "format": FORMAT + 1}))
    with pytest.raises(ValueError):
        lib.import_text("not json")
    assert not (tmp_path / "Groups").exists()


def test_a_group_file_pasted_from_the_clipboard_is_placed():
    clip = group_library.clipboard_clip(json.loads(json.dumps(saved())))
    assert clip is not None
    batch, ids = group_library.place_edits(empty(), clip)
    assert groups.of(edits.apply(empty(), batch))
    assert group_library.clipboard_clip({"format": 1, "instances": [], "wires": []}) is None   # a copy of boxes


def test_saving_marks_the_group_with_its_library_name_and_revision_as_an_edit():
    after = edits.apply(chain(), [group_library.mark("group1", "Layer FX", 2)])
    assert groups.find(after, "group1")["library"] == {"name": "Layer FX", "revision": 2}
    assert group_library.MARK in edits.IN_PLACE


def test_the_group_library_pane_is_a_fixed_pane_in_the_default_layout_where_the_looks_were():
    assert "groups" in layout.FIXED and layout.PANE_NAMES["groups"] == "Group library"
    lay = layout.default(layout.panes_for([]))
    assert "groups" in json.dumps(lay["windows"]) and "groups" not in json.dumps(lay.get("hidden", []))


# --- Through the Host (GL)

@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


def make_host(ctx, folder):
    return Host((96, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(folder))


PATTERNS = {"format": 5, "instances": [
    {"id": "fringes", "module": "interference", "params": {"wavelength": 610.0}, "position": [300, 0]},
    {"id": "left", "module": "pattern", "params": {"pattern": "circles", "spacing": 0.05}, "position": [0, 0]},
    {"id": "right", "module": "pattern", "params": {"spacing": 0.04, "angle": 12.0}, "position": [0, 200]}],
    "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
              {"from": ["right", "phase"], "to": ["fringes", "beam_b"]}]}


def frame(h, iid, t=0.75):
    h.set_time(t)
    h.run_frame()
    return h.read_output(iid)


def test_save_then_add_from_the_add_menu_in_a_new_patch_draws_the_same(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["fringes", "left", "right"], "name": "Fringes"},
                       {"op": "show_on_group", "param": ["left", "spacing"]}])
        h.watch(["fringes"])
        want = frame(h, "fringes")
        assert node_graph.save_group(h, "group1", "Moire/Fringes", "two Patterns") == {
            "name": "Moire/Fringes", "revision": 1}
        heading = next(m for m in node_graph.describe(h)["menu"] if m["label"] == "Groups")
        assert any(it.get("label") == "Moire" for it in heading["items"])
        h.new_patch()
        ids = node_graph.place_group(h, "Moire/Fringes", at=[10, 10])
        patch = h.patch()
        (g,) = groups.of(patch)
        assert ids == g["members"] + [g["id"]]
        (control,) = g["controls"]
        assert control["param"][1] == "spacing" and by_id(patch)[control["param"][0]]["params"]["spacing"] == 0.05
        assert g["library"] == {"name": "Moire/Fringes", "revision": 1}
        fringes = next(m for m in g["members"] if by_id(patch)[m]["module"] == "interference")
        h.watch([fringes])
        assert_same_render(frame(h, fringes), want)
        assert h.history()["undo"] == "Add Moire/Fringes"
        h.undo()
        assert groups.of(h.patch()) == [] and h.patch()["instances"] == []


def test_saving_a_group_is_one_undo_step_and_saving_again_asks(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["left", "right"]}])
        before = h.patch()
        node_graph.save_group(h, "group1", "Pair")
        assert groups.find(h.patch(), "group1")["library"] == {"name": "Pair", "revision": 1}
        assert h.history()["undo"] == "Save Group 1 to the Group library"
        h.undo()
        assert h.patch() == before
        assert (tmp_path / "Groups" / "Pair.json").is_file()           # the file stays
        h.redo()
        with pytest.raises(GroupExists):
            node_graph.save_group(h, "group1", "pair")
        assert node_graph.save_group(h, "group1", "pair", replace=True)["revision"] == 2


def test_a_group_made_with_an_older_module_version_opens_as_a_patch_does(ctx, tmp_path):
    doc = {"format": FORMAT, "name": "Old", "description": "", "revision": 1,
           "instances": [{"id": "fringes", "module": "interference", "version": "0.1.0"},
                         {"id": "left", "module": "pattern"}],
           "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]}],
           "group": {"name": "Old", "ports": [{"id": "picture", "dir": "out", "port": ["fringes", "picture"]}],
                     "controls": []}}
    with make_host(ctx, tmp_path) as h:
        h.new_patch()
        ids = node_graph.place_group(h, doc)
        versions = {i["module"]: i.get("version") for i in h.patch()["instances"]}
        assert versions["interference"] == "0.1.0" and len(ids) == 3


def test_a_newer_group_file_through_the_host_changes_nothing(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        before = h.patch()
        with pytest.raises(ManifestError, match="newer"):
            node_graph.place_group(h, {**saved(), "format": FORMAT + 1})
        assert h.patch() == before


def test_pasting_a_group_files_text_places_it(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.new_patch()
        ids = node_graph.paste(h, json.dumps(GroupLibrary(str(tmp_path)).read("Layer FX")), at=[0, 0])
        assert groups.of(h.patch())[0]["library"]["name"] == "Layer FX" and len(ids) == 4


def test_osc_saves_a_group_and_places_one_onto_a_wire(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["left"]}])
        assert h.apply_control_message("/lumensynth/library/save", ["group1", "Lefty"])
        assert (tmp_path / "Groups" / "Lefty.json").is_file()
        assert not h.apply_control_message("/lumensynth/library/save", ["group1", "lefty"])   # never over one
        assert h.apply_control_message("/lumensynth/library/place", ["Lefty"])
        assert len(groups.of(h.patch())) == 2
        h.apply_edits([{"op": "add_instance", "instance": {"id": "color1", "module": "color"}},
                       {"op": "add_instance", "instance": {"id": "color2", "module": "color"}},
                       {"op": "add_wire", "from": ["color1", "picture"], "to": ["color2", "picture"]}])
        assert h.apply_control_message("/lumensynth/library/place", ["Layer FX", "color2", "picture"])
        g = next(g for g in groups.of(h.patch()) if g["library"]["name"] == "Layer FX")
        assert {"from": [g["members"][2], "picture"], "to": ["color2", "picture"]} in h.patch()["wires"]
        assert not h.apply_control_message("/lumensynth/library/place", ["No such group"])


# --- The page

def page():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        return f.read()


def test_the_page_saves_places_drags_imports_and_exports_groups():
    text = page()
    assert "Save to Group library" in text and "Export Group" in text and "Import Group" in text
    assert "library_group" in text and "text/x-group" in text
    assert '"/api/groups"' in text and 'action: "place"' in text and 'action: "save"' in text
    assert re.search(r"groupLibraryPanel\s*=", text)


def test_the_file_menu_has_import_and_export_group():
    labels = [i.get("label") for i in menu._file({})]
    assert "Import Group…" in labels and "Export Group" in labels
    assert "group_import" in menu.ACTIONS and "group_export" in menu.ACTIONS


def test_the_glossary_names_the_group_library():
    with open(os.path.join(ROOT, "GLOSSARY.md"), encoding="utf-8") as f:
        assert "**Group library**:" in f.read()


# last: its GL check makes a context of its own current
def test_save_place_export_and_import_through_the_http_api(tmp_path):
    needs_gl()
    a = App(tmp_path / "one")
    try:
        state = a.json("/api/state")
        grouped = {m for g in state["graph"].get("groups", []) for m in g["members"]}    # the rig's chains (#246)
        ids = [b["id"] for b in state["graph"]["instances"] if b["id"] not in grouped and b["module"] == "viewer"][:2]
        assert a.post("/api/edit", {"edits": [{"op": "group", "ids": ids}]})["ok"]
        gid = next(g["id"] for g in a.json("/api/state")["graph"]["groups"] if g["members"] == ids)
        r = a.post("/api/groups", {"action": "save", "group": gid, "name": "Starter bit"})
        assert r == {"ok": True, "name": "Starter bit", "revision": 1}
        again = a.post("/api/groups", {"action": "save", "group": gid, "name": "starter bit"})
        assert again["ok"] is False and again["exists"] == "Starter bit"
        listed = a.json("/api/state")["group_library"]
        assert any(x["name"] == "Starter bit" and not x["builtin"] for x in listed)
        assert any(x["name"] == "Layer FX" and x["builtin"] for x in listed)
        exported = a.post("/api/groups", {"action": "export", "name": "Starter bit"})
        assert exported["ok"] and exported["file"] == "Starter bit.json"
        placed_ = a.post("/api/groups", {"action": "place", "name": "Starter bit", "at": [0, 400]})
        assert placed_["ok"] and placed_["ids"], placed_
        newer = a.post("/api/groups", {"action": "place", "text": json.dumps({**json.loads(exported["text"]),
                                                                                "format": FORMAT + 1})})
        assert newer["ok"] is False and "newer" in newer["error"]
    finally:
        a.close()
    b = App(tmp_path / "two")
    try:
        r = b.post("/api/groups", {"action": "import", "text": exported["text"]})
        assert r == {"ok": True, "name": "Starter bit", "revision": 1}
        assert any(x["name"] == "Starter bit" for x in b.json("/api/state")["group_library"])
    finally:
        b.close()
