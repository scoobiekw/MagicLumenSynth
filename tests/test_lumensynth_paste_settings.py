"""Copy settings, then Paste settings onto several boxes and the same pair for one parameter
(MagicLumenSynth#866, instance_values.py): the Host keeps what was copied, and a paste is one step
of Undo, over the page's POST /api/values too. The GL tests skip without an OpenGL 3.3 context."""
import copy
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page  # noqa: E402
from key_dispatch import page_code  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
LFO = {"shape": "square", "sync": True, "rate": "1", "phase": 0.0, "depth": 0.25}
PATCH = {"format": 5, "instances": [
    {"id": "a", "module": "pattern", "name": "Deck A", "per_beat": ["spin"], "mods": {"zoom": LFO},
     "params": {"pattern": "circles", "spacing": 0.05, "angle": 30.0}},
    {"id": "b", "module": "pattern", "name": "Deck B", "params": {"spacing": 0.04}},
    {"id": "c", "module": "pattern", "name": "Deck C", "params": {"spacing": 0.03}},
    {"id": "dial1", "module": "dial", "name": "Dial 1", "params": {"level": 7.5}, "depth": {"level": 0.3}},
    {"id": "dial2", "module": "dial", "name": "Dial 2"},
    {"id": "flat", "module": "flat", "name": "Flat"}],
    "groups": [{"id": "group1", "name": "Rings", "members": ["c"], "controls": []}],
    "wires": [{"from": ["flat", "picture"], "to": ["a", "coordinates"]}]}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(copy.deepcopy(PATCH))
        h.run_frame()
        yield h


def look(host, iid):
    """What a paste onto a box carries, as the patch keeps it."""
    i = next(i for i in host.patch()["instances"] if i["id"] == iid)
    return {k: i.get(k) for k in ("params", "depth", "per_beat", "mods")}


def values(host, iid):
    return host.graph.instances[iid].values


def send(host, address, *args):
    assert host.apply_control_message(address, list(args))


# ---------------------------------------------------------------- boxes
def test_settings_paste_onto_several_boxes_as_one_undo_step(host):
    b, c = look(host, "b"), look(host, "c")
    host.copy_settings("a")
    done = host.paste_settings(["b", "c"])
    assert look(host, "b") == look(host, "c") == look(host, "a")
    assert done["pasted"] == ["b", "c"] and done["skipped"] == []
    assert host.history()["undo"] == "Paste Deck A's settings onto 2 boxes"
    host.undo()
    assert look(host, "b") == b and look(host, "c") == c
    assert host.history()["undo"] is None
    host.redo()
    assert look(host, "b") == look(host, "c") == look(host, "a")


def test_boxes_of_another_module_and_groups_are_skipped_and_named(host):
    dial, c = look(host, "dial1"), look(host, "c")
    host.copy_settings("a")
    done = host.paste_settings(["b", "dial1", "group1"])
    assert done["pasted"] == ["b"] and done["skipped"] == ["Dial 1", "Rings"]
    assert "Dial 1" in done["message"] and "Rings" in done["message"]
    assert look(host, "dial1") == dial and look(host, "c") == c
    assert host.history()["undo"] == "Paste Deck A's settings onto Deck B"


def test_when_no_box_fits_nothing_changes_and_it_says_so(host):
    host.copy_settings("a")
    with pytest.raises(ValueError, match="Dial 1"):
        host.paste_settings(["dial1"])
    with pytest.raises(ValueError, match="select"):
        host.paste_settings([])
    assert host.history()["undo"] is None


def test_nothing_copied_yet_says_so(host):
    assert host.copied() == {"settings": None, "parameter": None}
    with pytest.raises(ValueError, match="[Cc]opy"):
        host.paste_settings(["b"])


def test_what_is_pasted_is_what_was_copied_not_what_its_box_has_since(host):
    host.copy_settings("dial1")
    send(host, "/lumensynth/dial1/level", 2)
    host.paste_settings(["dial2"])
    assert look(host, "dial2")["params"]["level"] == 7.5 and look(host, "dial2")["depth"] == {"level": 0.3}
    assert host.copied()["settings"] == {"name": "Dial 1", "module": "Dial (tests only)"}


def test_it_pastes_into_another_patch(host):
    host.copy_settings("dial1")
    host.load_patch({"format": 5, "instances": [{"id": "x", "module": "dial", "name": "X"}], "wires": []})
    host.paste_settings(["x"])
    assert look(host, "x")["params"]["level"] == 7.5


def test_a_box_already_so_is_not_in_the_undo_step(host):
    host.copy_settings("dial1")
    done = host.paste_settings(["dial1", "dial2"])
    assert done["pasted"] == ["dial1", "dial2"]
    send(host, "/lumensynth/dial1/level", 4)
    host.undo()
    assert look(host, "dial1")["params"]["level"] == 4          # a fader moved since stays
    assert look(host, "dial2")["params"].get("level", 2) == 2


def test_pasting_where_every_box_has_them_already_is_no_undo_step(host):
    host.copy_settings("dial1")
    assert "already" in host.paste_settings(["dial1"])["message"]
    assert host.history()["undo"] is None


def test_ranges_glide_times_bypass_names_and_wires_are_left_alone(host):
    send(host, "/lumensynth/a/zoom/glide", 2.5)
    send(host, "/lumensynth/a/bypass", 1)
    send(host, "/lumensynth/b/spacing/range", 0.03, 0.06)
    wires = host.patch()["wires"]
    host.copy_settings("a")
    host.paste_settings(["b"])
    b = host.graph.instances["b"]
    assert b.name == "Deck B" and b.values.glide_override == {} and not b.values.targets["bypass"]
    assert b.values.range_settings() == {"spacing": [0.03, 0.06]}
    assert host.patch()["wires"] == wires


# ---------------------------------------------------------------- one parameter
def test_a_parameter_pastes_its_value_modulator_and_range_as_one_undo_step(host):
    send(host, "/lumensynth/a/zoom/range", 0.5, 2)
    send(host, "/lumensynth/a/zoom", 1.5)
    before, others = look(host, "b"), look(host, "b")["params"]
    host.copy_parameter("a", "zoom")
    host.paste_parameter("b", "zoom")
    b = look(host, "b")
    assert b["params"]["zoom"] == 1.5 and b["mods"] == {"zoom": LFO}
    assert values(host, "b").range_settings() == {"zoom": [0.5, 2]}
    assert {k: v for k, v in b["params"].items() if k != "zoom"} == {k: v for k, v in others.items() if k != "zoom"}
    assert host.history()["undo"] == "Paste Deck A Zoom onto Deck B Zoom"
    host.undo()
    assert look(host, "b") == before and values(host, "b").range_settings() == {}
    assert host.history()["undo"] is None
    host.redo()
    assert look(host, "b") == b and values(host, "b").range_settings() == {"zoom": [0.5, 2]}


def test_its_undo_leaves_the_instances_other_parameters_where_they_are_now(host):
    host.copy_parameter("a", "zoom")
    host.paste_parameter("b", "zoom")
    send(host, "/lumensynth/b/angle", 45)
    send(host, "/lumensynth/b/spacing/range", 0.03, 0.06)
    send(host, "/lumensynth/b/angle/mod/depth", 0.5)
    running = values(host, "b").mods["angle"]
    host.undo()
    assert look(host, "b")["params"]["angle"] == 45
    assert values(host, "b").range_settings() == {"spacing": [0.03, 0.06]}
    assert values(host, "b").mods == {"angle": running}         # the same one, running on


def test_no_modulator_and_no_range_are_pasted_too(host):
    send(host, "/lumensynth/a/zoom/range", 0.5, 2)
    host.copy_parameter("b", "zoom")
    host.paste_parameter("a", "zoom")
    assert values(host, "a").mods == {} and values(host, "a").range_settings() == {}


def test_it_pastes_onto_a_parameter_of_another_module(host):
    host.copy_parameter("dial1", "level")                       # 7.5
    host.paste_parameter("b", "angle")
    assert look(host, "b")["params"]["angle"] == 7.5


def test_a_value_outside_the_targets_whole_range_lands_at_its_nearest_end(host):
    whole = host.graph.instances["b"].manifest.parameter("spacing").range
    host.copy_parameter("dial1", "level")
    done = host.paste_parameter("b", "spacing")
    assert look(host, "b")["params"]["spacing"] == whole[1] < 7.5
    assert "7.5" in done["note"]


def test_a_range_is_cut_to_the_targets_whole_range(host):
    p = host.graph.instances["b"].manifest.parameter("spacing")
    lo, hi = p.range
    send(host, "/lumensynth/dial1/level/range", (lo + hi) / 2, 9)
    host.copy_parameter("dial1", "level")
    host.paste_parameter("b", "spacing")
    assert values(host, "b").range(p) == pytest.approx(((lo + hi) / 2, hi))
    assert values(host, "b").targets["spacing"] == hi


def test_a_range_wholly_outside_leaves_the_targets_own_and_the_value_inside_it(host):
    send(host, "/lumensynth/dial1/level/range", 7, 9)
    send(host, "/lumensynth/b/spacing/range", 0.03, 0.06)
    host.copy_parameter("dial1", "level")
    host.paste_parameter("b", "spacing")
    assert values(host, "b").range_settings() == {"spacing": [0.03, 0.06]}
    assert values(host, "b").targets["spacing"] == 0.06


def test_only_onto_a_parameter_of_the_same_type(host):
    host.copy_parameter("a", "zoom")
    with pytest.raises(ValueError, match="float.*choice"):
        host.paste_parameter("b", "pattern")
    host.copy_parameter("a", "pattern")
    host.paste_parameter("b", "pattern")
    assert look(host, "b")["params"]["pattern"] == "circles"
    host.load_patch({"format": 5, "instances": [{"id": "mix", "module": "mixer"}], "wires": []})
    other = next(p.id for p in host.graph.instances["mix"].manifest.parameters if p.type == "choice")
    with pytest.raises(ValueError, match="no choice 'circles'"):
        host.paste_parameter("mix", other)
    assert host.history()["undo"] is None


def test_what_a_copy_never_carries_is_refused(host):
    with pytest.raises(ValueError, match="[Bb]ypass"):
        host.copy_parameter("a", "bypass")
    with pytest.raises(ValueError, match="no parameter"):
        host.copy_parameter("a", "nothing")
    with pytest.raises(ValueError, match="[Cc]opy"):
        host.paste_parameter("a", "zoom")


def test_one_that_changes_nothing_is_no_undo_step(host):
    host.copy_parameter("a", "zoom")
    host.paste_parameter("a", "zoom")
    assert host.history()["undo"] is None
    assert host.copied()["parameter"] == {"name": "Deck A Zoom", "type": "float"}


def test_the_two_copies_are_kept_apart(host):
    host.copy_settings("a")
    host.copy_parameter("dial1", "level")
    host.paste_settings(["b"])
    assert look(host, "b") == look(host, "a")
    host.paste_parameter("dial2", "level")
    assert look(host, "dial2")["params"]["level"] == 7.5


def test_a_parameter_following_the_host_pastes_as_following_or_as_its_value(ctx):
    patch = {"format": 5, "stage_white": 4000, "instances": [
        {"id": "i1", "module": "interference"}, {"id": "i2", "module": "interference", "params": {"temperature": 6000}},
        {"id": "p", "module": "pattern"}], "wires": []}
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(patch)
        h.run_frame()
        h.copy_parameter("i1", "temperature")
        h.paste_parameter("i2", "temperature")
        assert "temperature" not in h.graph.instances["i2"].values.overrides
        h.undo()
        assert h.graph.instances["i2"].values.targets["temperature"] == 6000
        assert "temperature" in h.graph.instances["i2"].values.overrides
        done = h.paste_parameter("p", "angle")          # one that doesn't follow it: the 4000 K it shows
        assert "4000" in done["note"]


# ---------------------------------------------------------------- the page's menus
def menu(state, call, *functions, selected=None):
    """The items of the menu `call` makes: each label, whether enabled, and what each posts."""
    return node(page_code(*functions) + f"""
const window = {{{'graphSelected: () => ' + json.dumps(selected) if selected is not None else ''}}};
const CFG = {{control: {{}}, bypass: "bypass"}};
const STATE = {json.dumps(state)};
const posts = [], said = [];
const api = async (path, body) => {{ posts.push([path, body]); return {{ok: true, message: "done"}}; }};
const menubar = {{dialog: (title, text) => said.push(text)}};
(async () => {{
  const items = {call};
  for (const it of items) if (it.enabled !== false) await it.fn();
  console.log(JSON.stringify({{items: items.map(i => [i.label, i.enabled !== false]), posts, said}}));
}})();
""")


PAGE = {"instances": [{"id": "a", "name": "Deck A"}, {"id": "b", "name": "Deck B"}],
        "copied": {"settings": {"name": "Deck A", "module": "Pattern"}, "parameter": None}}
BOX = 'settingsItems({id: "a", name: "Deck A"}, () => {})'


def test_the_box_menu_pastes_onto_every_selected_box():
    r = menu(PAGE, BOX, "settingsItems", selected=["a", "b", "group1"])
    assert r["items"] == [["Copy settings", True], ["Paste settings onto 3 selected boxes", True]]
    assert r["posts"] == [["/api/values", {"action": "copy", "instance": "a"}],
                          ["/api/values", {"action": "paste", "instances": ["a", "b", "group1"]}]]


def test_a_box_outside_the_selection_is_pasted_onto_alone():
    r = menu(PAGE, BOX, "settingsItems", selected=["b"])
    assert r["items"][1] == ["Paste settings", True]
    assert r["posts"][1][1]["instances"] == ["a"]


def test_paste_is_greyed_until_something_is_copied():
    r = menu({**PAGE, "copied": {"settings": None, "parameter": None}}, BOX, "settingsItems")
    assert r["items"] == [["Copy settings", True], ["Paste settings", False]]


def param_menu(ptype, copied, pid="zoom"):
    state = {**PAGE, "copied": {"settings": None, "parameter": copied}}
    return menu(state, f'parameterItems({{id: "a", name: "Deck A"}}, {{id: "{pid}", type: "{ptype}"}})', "parameterItems")


def test_a_parameters_menu_copies_and_pastes_it():
    r = param_menu("float", {"name": "Deck B Zoom", "type": "float"})
    assert r["items"] == [["Copy parameter settings", True], ["Paste parameter settings (Deck B Zoom)", True]]
    assert r["posts"] == [["/api/values", {"action": "copy", "instance": "a", "param": "zoom"}],
                          ["/api/values", {"action": "paste", "instance": "a", "param": "zoom"}]]


def test_a_parameter_of_another_type_or_nothing_copied_greys_paste():
    assert param_menu("choice", {"name": "Deck B Zoom", "type": "float"})["items"][1][1] is False
    assert param_menu("float", None)["items"][1] == ["Paste parameter settings", False]


def test_a_trigger_text_or_bypass_has_no_pair():
    for ptype, pid in (("trigger", "take"), ("text", "file"), ("toggle", "bypass")):
        assert param_menu(ptype, None, pid)["items"] == []


def test_a_groups_control_the_perform_view_and_a_parameters_row_offer_the_pair():
    text = page()
    for where in ("function controlMenu(", "function menu(e, entry, i, n, inst, p)", "double-click to rename`;\n    label.ondblclick"):
        assert "parameterItems(" in text.split(where, 1)[1][:700], where


# last: its GL check makes a context of its own current
def test_copy_and_paste_settings_through_the_http_api(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        state = a.json("/api/state")
        assert state["copied"] == {"settings": None, "parameter": None}
        assert a.post("/api/values", {"action": "paste", "instances": []})["ok"] is False
        first = state["instances"][0]
        assert a.post("/api/values", {"action": "copy", "instance": first["id"]}) == {"ok": True}
        assert a.json("/api/state")["copied"]["settings"]["name"] == first["name"]
        done = a.post("/api/values", {"action": "paste", "instances": [first["id"]]})
        assert done["ok"] and done["pasted"] == [first["id"]] and "already" in done["message"]
        assert a.post("/api/values", {"action": "copy", "instance": "nobody"})["ok"] is False
        iid, pid = next((i["id"], p["id"]) for i in state["instances"] for p in i["params"] if p["type"] == "float")
        assert a.post("/api/values", {"action": "copy", "instance": iid, "param": pid}) == {"ok": True}
        assert a.json("/api/state")["copied"]["parameter"]["type"] == "float"
        assert a.post("/api/values", {"action": "paste", "instance": iid, "param": pid})["ok"] is True
        assert a.post("/api/values", {"action": "paste", "instance": iid, "param": "nothing"})["ok"] is False
        assert a.post("/api/values", {"action": "dance"})["ok"] is False
    finally:
        a.close()
