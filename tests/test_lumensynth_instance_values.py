"""Copy to…, Swap values with… and Reset to defaults (scoobiekw/MagicLumenSynth#144,
instance_values.py): between two instances of the same module, each carries parameter values,
field depths, per-beat rates and modulators (never wires or names), as one step of Undo, from the
Host's methods and over OSC (/lumensynth/<instance>/copy_to <other>, .../swap_with <other>,
.../defaults). The GL tests skip without an OpenGL 3.3 context."""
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
from lumensynth import app  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")

A = {"id": "a", "module": "pattern", "name": "Deck A",
     "params": {"pattern": "circles", "spacing": 0.05, "angle": 30.0, "follow_spin": True},
     "per_beat": ["spin"], "mods": {"zoom": {"shape": "square", "sync": True, "rate": "1", "phase": 0.0, "depth": 0.25}}}
B = {"id": "b", "module": "pattern", "name": "Deck B", "params": {"spacing": 0.04}}
PATCH = {"format": 5, "instances": [
    A, B,
    {"id": "dial1", "module": "dial", "name": "Dial 1", "params": {"level": 7.5}, "depth": {"level": 0.3}},
    {"id": "dial2", "module": "dial", "name": "Dial 2"},
    {"id": "flat", "module": "flat", "name": "Flat"}],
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


def raw(host, iid):
    return next(i for i in host.patch()["instances"] if i["id"] == iid)


def look(host, iid):
    """What a copy carries, as the patch keeps it."""
    i = raw(host, iid)
    return {k: i.get(k) for k in ("params", "depth", "per_beat", "mods")}


def send(host, address, *args):
    return host.apply_control_message(address, list(args))


def test_copy_to_gives_the_other_instance_the_values_modulators_and_per_beat_rates(host):
    host.copy_values("a", "b")
    b, a = raw(host, "b"), raw(host, "a")
    assert b["params"]["pattern"] == "circles" and b["params"]["spacing"] == 0.05
    assert b["params"]["angle"] == 30.0 and b["params"]["follow_spin"] is True
    assert b["per_beat"] == ["spin"]
    assert b["mods"] == A["mods"]
    assert look(host, "a") == {k: a.get(k) for k in ("params", "depth", "per_beat", "mods")}
    assert b["name"] == "Deck B"                            # never the name
    assert host.patch()["wires"] == PATCH["wires"]          # nor wires


def test_copy_carries_field_depths(host):
    host.copy_values("dial1", "dial2")
    assert raw(host, "dial2")["depth"] == {"level": 0.3}
    assert raw(host, "dial2")["params"]["level"] == 7.5


def test_swap_with_exchanges_the_two_and_is_one_undo_step(host):
    before_a, before_b = look(host, "a"), look(host, "b")
    host.swap_values("a", "b")
    assert look(host, "a") == before_b and look(host, "b") == before_a
    assert host.history()["undo"] == "Swap Deck A with Deck B"
    host.undo()
    assert look(host, "a") == before_a and look(host, "b") == before_b
    host.redo()
    assert look(host, "a") == before_b and look(host, "b") == before_a


def test_reset_to_defaults_makes_the_instance_like_a_new_one(host):
    host.reset_to_defaults("dial1")
    assert look(host, "dial1") == look(host, "dial2")       # dial2 is as a new one starts
    host.reset_to_defaults("a")
    a = raw(host, "a")
    assert a["params"]["spacing"] == 0.02 and a["params"]["pattern"] == "lines"
    assert a["params"]["angle"] == 0.0 and not a.get("mods") and not a.get("per_beat")
    assert a["name"] == "Deck A" and host.patch()["wires"] == PATCH["wires"]


def test_reset_to_defaults_is_not_reset_to_the_patch_as_saved(host):
    send(host, "/lumensynth/a/spacing", 0.3)
    assert send(host, "/lumensynth/a/reset")                # #652: the patch as saved
    assert raw(host, "a")["params"]["spacing"] == 0.05
    assert send(host, "/lumensynth/a/defaults")             # #144: the module's default
    assert raw(host, "a")["params"]["spacing"] == 0.02


def test_each_is_one_undo_step_named_for_edit_undo(host):
    before = look(host, "b")
    host.copy_values("a", "b")
    assert host.history()["undo"] == "Copy Deck A to Deck B"
    host.undo()
    assert look(host, "b") == before
    host.redo()
    assert look(host, "b") == look(host, "a")
    host.undo()
    before = look(host, "a")
    host.reset_to_defaults("a")
    assert host.history()["undo"] == "Reset Deck A to defaults"
    host.undo()
    assert look(host, "a") == before
    assert host.history()["undo"] is None                   # the copy's step went with its undo


def test_one_that_changes_nothing_is_no_undo_step(host):
    assert host.reset_to_defaults("dial2") is False
    assert host.history()["undo"] is None


def test_over_osc(host):
    assert send(host, "/lumensynth/a/copy_to", "b")
    assert look(host, "b") == look(host, "a")
    assert send(host, "/lumensynth/dial1/swap_with", "DIAL2")   # any case, as every id
    assert raw(host, "dial2")["params"]["level"] == 7.5 and raw(host, "dial1")["params"].get("level", 2) == 2
    assert send(host, "/lumensynth/dial2/defaults")
    assert look(host, "dial2") == look(host, "dial1")
    send(host, "/lumensynth/undo")                          # one OSC undo takes back one of them
    assert raw(host, "dial2")["params"]["level"] == 7.5
    assert raw(host, "dial2")["depth"] == {"level": 0.3}


def test_over_osc_a_buttons_release_does_nothing(host):
    assert send(host, "/lumensynth/a/defaults", 0)
    assert raw(host, "a")["params"]["spacing"] == 0.05
    assert host.history()["undo"] is None


def test_only_between_instances_of_the_same_module(host):
    with pytest.raises(ValueError, match="same module"):
        host.copy_values("a", "dial1")
    with pytest.raises(ValueError, match="same instance"):
        host.swap_values("a", "A")
    with pytest.raises(ValueError, match="no instance"):
        host.copy_values("a", "nobody")
    assert not send(host, "/lumensynth/a/swap_with", "dial1")
    assert not send(host, "/lumensynth/a/copy_to")          # no other instance named
    assert host.history()["undo"] is None


def test_copied_values_glide_as_a_hand_move_does(host):
    host.copy_values("dial1", "dial2")                     # level glides over 0.5 s
    g = host.graph.instances["dial2"].values.glides["level"]
    assert g.target == 7.5 and g.duration == 0.5


def page_items(state, inst_id):
    """The page's valuesItems (instances.js) for an instance of `state`, under Node: each item's
    label, whether it's enabled, its submenu's labels, and what picking each sends."""
    return node(page_code("valuesItems") + f"""
const CFG = {{control: {json.dumps(app.CONTROL_ADDRESSES)}}};
const STATE = {json.dumps(state)};
const sent = [];
const send = async (address, ...args) => {{ sent.push([address, ...args]); return {{ok: true}}; }};
const menubar = {{dialog: () => {{}}}};
(async () => {{
  const items = valuesItems(STATE.instances.find(i => i.id === "{inst_id}"));
  const out = [];
  for (const it of items) {{
    const subs = it.items || [];
    for (const s of subs) await s.fn();
    if (it.fn) await it.fn();
    out.push({{label: it.label, enabled: it.enabled !== false, items: subs.map(s => s.label)}});
  }}
  console.log(JSON.stringify({{items: out, sent}}));
}})();
""")


STATE = {"instances": [{"id": "a", "name": "Deck A", "module": "Pattern", "module_id": "pattern"},
                       {"id": "b", "name": "Deck B", "module": "Pattern", "module_id": "pattern"},
                       {"id": "dial1", "name": "Dial 1", "module": "Dial", "module_id": "dial"}]}


def test_the_menu_offers_the_other_instances_of_the_module_and_sends_their_addresses():
    r = page_items(STATE, "a")
    assert r["items"] == [{"label": "Copy values to", "enabled": True, "items": ["Deck B"]},
                          {"label": "Swap values with", "enabled": True, "items": ["Deck B"]},
                          {"label": "Reset to defaults", "enabled": True, "items": []}]
    assert r["sent"] == [["/lumensynth/a/copy_to", "b"], ["/lumensynth/a/swap_with", "b"], ["/lumensynth/a/defaults"]]


def test_with_no_other_instance_of_the_module_copy_and_swap_are_greyed():
    r = page_items(STATE, "dial1")
    assert [(i["label"], i["enabled"]) for i in r["items"]] == [
        ("Copy values to", False), ("Swap values with", False), ("Reset to defaults", True)]


def test_its_names_differ_from_a_groups_swap_with():
    text = page()
    assert '{label: "Swap with"' in text                     # a Group's: its inside for a library Group's
    assert '"Swap values with"' in text and '"Reset to defaults"' in text


def test_the_menu_names_each_other_instance_by_its_group_and_its_id_where_names_repeat():
    state = {"instances": [*STATE["instances"],
                           {"id": "c", "name": "Deck B", "module": "Pattern", "module_id": "pattern"},
                           {"id": "d", "name": "Deck B", "module": "Pattern", "module_id": "pattern"}],
             "graph": {"groups": [{"id": "group1", "name": "Rings", "members": ["c"]}]}}
    assert page_items(state, "a")["items"][0]["items"] == ["Deck B [b]", "Deck B (Rings)", "Deck B [d]"]


def test_a_copy_between_instances_grown_apart_changes_nothing_the_second_time(ctx):
    mod = {"shape": "sine", "sync": True, "rate": "1", "phase": 0.0, "depth": 0.25}
    patch = {"format": 5, "instances": [
        *({"id": f"f{n}", "module": "flat"} for n in (1, 2, 3)),
        {"id": "big", "module": "compositor", "name": "Big", "params": {"opacity1": 0.5},
         "mods": {"opacity3": mod}},
        {"id": "small", "module": "compositor", "name": "Small"}],
        "wires": [{"from": [f"f{n}", "picture"], "to": ["big", f"layer{n}"]} for n in (1, 2, 3)]
        + [{"from": ["f1", "picture"], "to": ["small", "layer1"]}]}
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(patch)
        h.run_frame()
        assert h.graph.instances["small"].manifest.parameter("opacity3") is None    # its rows grown less
        assert h.copy_values("big", "small") is True
        assert h.copy_values("big", "small") is False       # nothing left to change: no second step
        h.undo()
        assert h.history()["undo"] is None


def test_reset_to_defaults_clears_the_patchs_ranges_and_glide_times_and_undo_brings_them_back(host):
    assert send(host, "/lumensynth/a/spacing/range", 0.03, 0.06)
    assert send(host, "/lumensynth/a/zoom/glide", 2.5)
    values = host.graph.instances["a"].values
    host.reset_to_defaults("a")
    assert values.range_settings() == {} and values.glide_override == {}
    assert raw(host, "a")["params"]["spacing"] == 0.02     # the default, outside the old Range: not clamped
    assert not raw(host, "a").get("range") and not raw(host, "a").get("glide")
    host.undo()
    assert values.range_settings() == {"spacing": [0.03, 0.06]} and values.glide_override == {"zoom": 2.5}
    assert raw(host, "a")["params"]["spacing"] == 0.05
    host.redo()
    assert values.range_settings() == {} and values.glide_override == {}


def test_a_ranges_and_glide_alone_are_something_to_reset(host):
    host.reset_to_defaults("dial2")                         # as a new one: nothing to reset
    assert send(host, "/lumensynth/dial2/level/glide", 3)
    assert host.reset_to_defaults("dial2") is True
    assert host.graph.instances["dial2"].values.glide_override == {}


def test_copy_and_swap_leave_ranges_and_glide_times_alone(host):
    assert send(host, "/lumensynth/a/spacing/range", 0.03, 0.06)
    assert send(host, "/lumensynth/b/zoom/glide", 2.5)
    host.swap_values("a", "b")
    host.copy_values("a", "b")
    assert host.graph.instances["a"].values.range_settings() == {"spacing": [0.03, 0.06]}
    assert host.graph.instances["b"].values.range_settings() == {}
    assert host.graph.instances["b"].values.glide_override == {"zoom": 2.5}
    assert host.graph.instances["a"].values.glide_override == {}
