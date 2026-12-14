"""Copy, Paste and Duplicate in the node graph (#242): a selection of boxes cut out of the patch
as a clipboard text (looks.cut: JSON in the Look's shape, plus "inputs", the wires into the
selection from outside) and pasted back as one live edit (looks.paste_edits), with new ids and
names, the wires inside the selection, values, glides, depths and modulators; a Follower of a
copied Tracker follows the copy's Tracker. Ctrl+Shift+V repeats the inputs too.

The edit-level tests need no GL; the Host and HTTP ones skip without an OpenGL 3.3 context."""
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
from lumensynth import looks  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_patches import assert_same_render  # noqa: E402


def chain_into_compositor():
    """Media -> Key -> Color -> Geometry -> Compositor layer1, with values, a glide, a depth and
    an LFO on the way."""
    return {"format": 4, "instances": [
        {"id": "media1", "module": "media", "name": "Media 1", "position": [0, 0]},
        {"id": "key1", "module": "key", "name": "Key 1", "seed": 7, "params": {"threshold": 0.3},
         "glide": {"threshold": 0.5}, "position": [200, 0]},
        {"id": "color1", "module": "color", "name": "Grade", "params": {"saturation": 1.4},
         "mods": {"saturation": {"shape": "sine", "sync": False, "rate": 0.5, "phase": 0.0, "depth": 0.2}},
         "position": [400, 0]},
        {"id": "geometry1", "module": "geometry", "name": "Geometry 1", "depth": {"zoom": 0.1},
         "position": [600, 0]},
        {"id": "compositor1", "module": "compositor", "name": "Compositor 1", "position": [800, 0]}],
        "wires": [{"from": ["media1", "picture"], "to": ["key1", "picture"]},
                  {"from": ["key1", "picture"], "to": ["color1", "picture"]},
                  {"from": ["color1", "picture"], "to": ["geometry1", "picture"]},
                  {"from": ["geometry1", "picture"], "to": ["compositor1", "layer1"]}]}


THREE = ["key1", "color1", "geometry1"]


def paste(patch, clip, **kw):
    """The patch after pasting `clip` (one batch of live edits), and the pasted ids."""
    batch, ids = looks.paste_edits(patch, clip, **kw)
    return edits.apply(patch, batch), ids


def by_id(patch):
    return {i["id"]: i for i in patch["instances"]}


def test_duplicating_three_boxes_gives_three_new_ones_with_the_same_values_wired_as_the_originals():
    patch = chain_into_compositor()
    after, ids = paste(patch, looks.cut(patch, THREE), offset=[40, 40])
    assert ids == ["key2", "color2", "geometry2"]
    inst, old = by_id(after), by_id(patch)
    for new, was in zip(ids, THREE):
        for field in ("module", "params", "glide", "depth", "mods", "seed"):
            assert inst[new].get(field) == old[was].get(field), (new, field)
        assert inst[new]["position"] == [old[was]["position"][0] + 40, old[was]["position"][1] + 40]
    pasted = [(tuple(w["from"]), tuple(w["to"])) for w in after["wires"] if w["to"][0] in ids]
    assert sorted(pasted) == sorted([(("key2", "picture"), ("color2", "picture")),
                                     (("color2", "picture"), ("geometry2", "picture"))])
    assert not any(w["from"][0] in ids for w in after["wires"] if w["to"][0] not in ids)   # unwired out
    assert patch == chain_into_compositor()                  # the patch given is untouched


def test_pasted_boxes_get_fresh_names_and_a_custom_name_stays_told_apart():
    patch = chain_into_compositor()
    after, ids = paste(patch, looks.cut(patch, THREE))
    names = {i["id"]: i["name"] for i in after["instances"]}
    assert (names["key2"], names["geometry2"]) == ("Key 2", "Geometry 2")      # default names follow the id
    assert names["color2"] != "Grade" and names["color2"].startswith("Grade")  # its own, told apart
    assert len(set(names.values())) == len(names)


def test_paste_with_inputs_repeats_the_wire_into_the_first_box_from_the_same_source():
    patch = chain_into_compositor()
    clip = looks.cut(patch, THREE)
    assert clip["inputs"] == [{"from": ["media1", "picture"], "to": ["key1", "picture"]}]
    plain, _ = paste(patch, clip)
    assert not any(w["to"] == ["key2", "picture"] for w in plain["wires"])
    with_inputs, ids = paste(patch, clip, inputs=True)
    assert {"from": ["media1", "picture"], "to": ["key2", "picture"]} in with_inputs["wires"]
    assert {"from": ["media1", "picture"], "to": ["key1", "picture"]} in with_inputs["wires"]   # still there


def test_an_input_from_an_instance_the_patch_doesnt_have_is_left_out():
    patch = chain_into_compositor()
    clip = looks.cut(patch, THREE)
    other = {"format": 4, "instances": [], "wires": []}
    after, ids = paste(other, clip, inputs=True)
    assert ids == ["key1", "color1", "geometry1"]           # free in that patch
    assert len(after["wires"]) == 2


def test_a_pasted_pattern_follows_the_pasted_tracker():
    patch = {"format": 4, "instances": [
        {"id": "tracker1", "module": "tracker", "name": "Tracker 1"},
        {"id": "pattern1", "module": "pattern", "name": "Pattern 1",
         "mods": {"angle": {"source": "Tracker 1/x", "gain": 1, "attack": 0.02, "release": 0.3, "depth": 0.5},
                  "spacing": {"source": "Audio/level", "gain": 1, "attack": 0.02, "release": 0.3, "depth": 0.1}}}],
        "wires": [{"from": ["tracker1", "around"], "to": ["pattern1", "coordinates"]}]}
    after, ids = paste(patch, looks.cut(patch, ["tracker1", "pattern1"]))
    inst = by_id(after)
    assert inst["tracker2"]["name"] == "Tracker 2"
    assert inst["pattern2"]["mods"]["angle"]["source"] == "Tracker 2/x"
    assert inst["pattern2"]["mods"]["spacing"]["source"] == "Audio/level"    # not a copied one's
    assert inst["pattern1"]["mods"]["angle"]["source"] == "Tracker 1/x"      # the original's stays
    alone, _ = paste(patch, looks.cut(patch, ["pattern1"]))                  # its Tracker not copied:
    assert by_id(alone)["pattern2"]["mods"]["angle"]["source"] == "Tracker 1/x"   # follows the original


def test_the_clipboard_text_is_readable_json_in_the_looks_shape_and_pastes_into_another_patch():
    patch = chain_into_compositor()
    text = looks.clipboard_text(looks.cut(patch, THREE))
    assert "\n" in text                                     # readable in a text editor: indented
    clip = json.loads(text)
    assert set(clip) == {"format", "instances", "wires", "inputs"}
    assert clip["format"] == looks.LOOK_FORMAT
    assert [i["id"] for i in clip["instances"]] == THREE
    other = {"format": 4, "instances": [{"id": "key1", "module": "key"}], "wires": []}
    after, ids = paste(other, looks.read_clipboard(text))
    assert ids == ["key2", "color1", "geometry1"]
    assert len(after["instances"]) == 4 and len(after["wires"]) == 2


@pytest.mark.parametrize("junk", ["", "hello", "[1, 2]", "{}", '{"instances": []}', '{"instances": [3]}',
                                  '{"instances": [{"id": "a"}]}',
                                  '{"instances": [{"id": "a", "module": "key"}], "wires": [{"from": ["b", "x"], "to": ["a", "picture"]}]}',
                                  '{"format": 99, "instances": [{"id": "a", "module": "key"}]}',
                                  '{"instances": [{"module": "key"}]}',
                                  '{"instances": [{"id": "a", "module": "key", "mods": [1]}]}'])
def test_junk_on_the_clipboard_is_refused_with_a_message(junk):
    with pytest.raises(ManifestError) as e:
        looks.paste_edits(chain_into_compositor(), looks.read_clipboard(junk))
    assert str(e.value)


def test_a_default_name_another_box_already_shows_is_told_apart():
    patch = chain_into_compositor()
    patch["instances"][0]["name"] = "Key 2"                 # media1, renamed
    after, ids = paste(patch, looks.cut(patch, ["key1"]))
    assert by_id(after)["key2"]["name"] == "Key 2 2"


def test_pasting_at_a_point_puts_the_selections_top_left_there():
    patch = chain_into_compositor()
    after, ids = paste(patch, looks.cut(patch, THREE), at=[1000, 500])
    inst = by_id(after)
    assert [inst[i]["position"] for i in ids] == [[1000, 500], [1200, 500], [1400, 500]]


def test_the_same_chain_goes_onto_four_compositor_layers():
    # the issue's "done when": Key -> Color -> Geometry copied onto four Compositor layers
    patch = chain_into_compositor()
    clip = looks.cut(patch, THREE)
    for n in range(2, 5):
        batch, ids = looks.paste_edits(patch, clip, inputs=True)
        batch.append({"op": "add_wire", "from": [ids[-1], "picture"], "to": ["compositor1", f"layer{n}"]})
        patch = edits.apply(patch, batch)
    into = sorted(w["from"][0] for w in patch["wires"] if w["to"][0] == "compositor1")
    assert into == ["geometry1", "geometry2", "geometry3", "geometry4"]
    assert sum(w["from"] == ["media1", "picture"] for w in patch["wires"]) == 4


def test_the_chain_upstream_of_an_input_is_still_walked_for_save_chain_to_library():
    patch = chain_into_compositor()                         # Looks are retired (#246); their walk stays
    assert looks.upstream(patch, ["compositor1", "layer1"]) == ["media1", *THREE]


# --- Through the Host and the HTTP API (GL)

@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


def pattern_chain():
    return {"format": 4, "instances": [
        {"id": "pattern1", "module": "pattern", "params": {"spacing": 0.05},
         "mods": {"spacing": {"shape": "sine", "sync": False, "rate": 0.5, "phase": 0.0, "depth": 0.2}}},
        {"id": "color1", "module": "color", "params": {"saturation": 1.4}},
        {"id": "router1", "module": "router"}],
        "wires": [{"from": ["pattern1", "picture"], "to": ["color1", "picture"]},
                  {"from": ["color1", "picture"], "to": ["router1", "input1"]}]}


def make_host(ctx):
    return Host((96, 64), ctx=ctx, module_dirs=[MODULES_DIR, os.path.join(ROOT, "tests", "lumensynth_modules")])


def test_a_duplicate_is_one_live_edit_and_its_copy_draws_what_the_original_does(ctx):
    with make_host(ctx) as h:
        h.load_patch(pattern_chain())
        drawn = {b["id"]: b["place"] for b in node_graph.describe(h)["instances"]}
        calls = []
        real = h.apply_edits
        h.apply_edits = lambda e, **kw: (calls.append(e), real(e, **kw))[1]
        ids = node_graph.duplicate(h, ["pattern1", "color1"])
        assert ids == ["pattern2", "color2"] and len(calls) == 1      # one live edit: one undo step (#247)
        h.apply_edits = real
        h.apply_edits([{"op": "add_wire", "from": ["color2", "picture"], "to": ["router1", "input2"]}])
        h.set_time(1.25)
        h.run_frame()
        assert_same_render(h.read_output("color2"), h.read_output("color1"))
        boxes = {b["id"]: b for b in node_graph.describe(h)["instances"]}
        assert boxes["pattern1"]["place"] == drawn["pattern1"]       # the originals don't move
        assert boxes["pattern2"]["place"] == [boxes["pattern1"]["place"][0] + node_graph.DUPLICATE_OFFSET[0],
                                              boxes["pattern1"]["place"][1] + node_graph.DUPLICATE_OFFSET[1]]


def test_pasting_junk_through_the_host_changes_nothing(ctx):
    with make_host(ctx) as h:
        h.load_patch(pattern_chain())
        before = h.patch()
        for junk in ("not json", '{"instances": [{"id": "x", "module": "no_such_module"}]}'):
            with pytest.raises(ManifestError):
                node_graph.paste(h, junk)
            assert h.patch() == before


def test_paste_with_inputs_into_a_patch_whose_same_named_source_lacks_the_port_leaves_that_wire_out(ctx):
    with make_host(ctx) as h:
        h.load_patch(pattern_chain())
        text = node_graph.copy_text(h, ["color1"])         # its input: pattern1/picture
        h.load_patch({"format": 4, "instances": [{"id": "pattern1", "module": "router"}], "wires": []})
        ids = node_graph.paste(h, text, inputs=True)
        assert ids == ["color1"] and h.patch()["wires"] == []


def test_copy_of_nothing_or_an_unknown_box_is_refused(ctx):
    with make_host(ctx) as h:
        h.load_patch(pattern_chain())
        for ids in ([], ["nope"]):
            with pytest.raises(ManifestError):
                node_graph.copy_text(h, ids)


def test_cut_keeps_only_whats_selected():
    patch = chain_into_compositor()
    clip = looks.cut(patch, ["COLOR1"])                      # ids ignoring case, as edits match them
    assert [i["id"] for i in clip["instances"]] == ["color1"]
    assert clip["wires"] == []
    assert clip["inputs"] == [{"from": ["key1", "picture"], "to": ["color1", "picture"]}]
    clip["instances"][0]["params"]["saturation"] = 0
    assert by_id(patch)["color1"]["params"]["saturation"] == 1.4    # a copy, not the patch's own
    assert copy.deepcopy(clip) == clip


# last: its GL check makes a context of its own current
def test_copy_and_paste_through_the_http_api(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        state = a.json("/api/state")
        first = state["graph"]["instances"][0]["id"]
        copied = a.post("/api/graph/copy", {"ids": [first]})
        assert copied["ok"], copied
        clip = json.loads(copied["text"])
        assert [i["id"] for i in clip["instances"]] == [first]
        pasted = a.post("/api/graph/paste", {"text": copied["text"], "at": [5, 7]})
        assert pasted["ok"], pasted
        boxes = {b["id"]: b for b in a.json("/api/state")["graph"]["instances"]}
        assert len(pasted["ids"]) == 1 and boxes[pasted["ids"][0]]["position"] == [5, 7]
        junk = a.post("/api/graph/paste", {"text": "hello"})
        assert junk["ok"] is False and junk["error"]
        assert len(a.json("/api/state")["graph"]["instances"]) == len(boxes)
        dup = a.post("/api/graph/duplicate", {"ids": [first]})
        assert dup["ok"] and len(dup["ids"]) == 1
    finally:
        a.close()
