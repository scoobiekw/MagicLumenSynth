"""Copy settings, then Paste settings onto several boxes (MagicLumenSynth#866, instance_values.py):
the Host keeps what was copied, and a paste is one step of Undo, over the page's POST /api/values
too. The GL tests skip without an OpenGL 3.3 context."""
import copy
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from key_dispatch import node  # noqa: E402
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
        assert a.post("/api/values", {"action": "dance"})["ok"] is False
    finally:
        a.close()
