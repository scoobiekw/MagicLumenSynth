"""Profiles on the Keys page (scoobiekw/MagicLumenSynth#456, docs/adr/0010): read-only bases of Key
bindings and Mouse navigation, LumenSynth (the default) and Drag to pan, with the performer's
changes kept on top when switching; Reset goes back to the chosen Profile's; and an inherited
conflict (a change that took a key another Action has in the Profile) is red on both rows, badged
on the Keys page and the Cheat sheet, and the change wins at the dispatcher."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from key_dispatch import page  # noqa: E402
from key_dispatch import ran  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import settings  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_mouse_navigation import drags  # noqa: E402

DRAG = "Drag to pan"
# a Profile only these tests have: B bypasses in LumenSynth, G here
TEST = {"about": "a test's", "keys": {"graph_bypass": ("G",)}, "mouse": {}}


@pytest.fixture(autouse=True)
def defaults():
    keys.current.set({})
    yield
    keys.current.set({})


@pytest.fixture
def test_profile(monkeypatch):
    monkeypatch.setitem(keys.PROFILES, "Test", TEST)
    return "Test"


def row(model, action):
    return next(r for g in model["groups"] for r in g["actions"] if r["id"] == action)


def keys_in(model, action):
    return [k["binding"] for k in row(model, action)["keys"]]


def mouse_in(model, choice):
    return next(c for c in model["mouse"] if c["id"] == choice)


# --- The Profiles

def test_two_profiles_ship_lumensynth_first_and_it_is_the_default():
    assert list(keys.PROFILES) == [keys.PROFILE, DRAG] and keys.PROFILE == "LumenSynth"
    model = keys.page()
    assert model["profile"] == "LumenSynth"
    assert [p["name"] for p in model["profiles"]] == ["LumenSynth", DRAG]
    assert all(p["about"] for p in model["profiles"])


def test_every_profile_is_differences_from_lumensynth_that_are_real_keys_and_choices():
    for name, p in keys.PROFILES.items():
        for aid, bound in p["keys"].items():
            a = keys.BY_ID[aid]
            assert all(keys.check(b, family=a.family) for b in bound), name
        for cid, option in p["mouse"].items():
            assert option in [v for v, _ in keys.MOUSE_BY_ID[cid].options], name


def test_drag_to_pan_is_lumensynth_but_a_background_drag_pans():
    keys.current.set({}, profile=DRAG)
    assert keys.current.in_use() == keys.Bindings().in_use()           # its keys are LumenSynth's
    got = keys.current.mouse()
    assert got == {**keys.Bindings().mouse(), "background_drag": "pan"}
    assert drags(**got)["plain background"] == "pan"                  # the node graph pans
    assert drags(**keys.Bindings().mouse())["plain background"] == "select"


def test_only_the_changes_from_the_chosen_profile_are_kept():
    # pan is Drag to pan's own background drag, so it isn't a change there; select is
    assert keys.clean_mouse({"background_drag": "pan"}, profile=DRAG) == {}
    assert keys.clean_mouse({"background_drag": "select"}, profile=DRAG) == {"background_drag": "select"}
    assert settings.check_keys({"profile": DRAG, "changes": {}, "mouse": {"background_drag": "pan"}}) == \
        {"profile": DRAG, "changes": {}, "mouse": {}}


def test_a_profile_this_release_hasnt_opens_as_lumensynth_with_the_changes_on_top(tmp_path):
    with open(os.path.join(tmp_path, settings.KEYS), "w", encoding="utf-8") as f:
        json.dump({"profile": "Unreal", "changes": {"graph_fit": ["G"]}, "mouse": {"wheel": "pan"}}, f)
    assert settings.read_keys(str(tmp_path)) == \
        {"profile": "LumenSynth", "changes": {"graph_fit": ["G"]}, "mouse": {"wheel": "pan"}}
    assert keys.profile_name("Unreal") == keys.profile_name(None) == "LumenSynth"


# --- Switching keeps the changes; Reset goes back to the chosen Profile's

def test_switching_profile_keeps_the_changes_and_is_kept_in_settings(tmp_path):
    """--no-gl: no Host (needs no GL), as the setting doesn't."""
    a = App(tmp_path, None, "--no-gl")
    try:
        got = a.post("/api/keys", {"op": "add", "action": "graph_fit", "binding": "G", "old": "F"})
        assert got["ok"] and keys_in(got["keys"], "graph_fit") == ["G"]
        got = a.post("/api/keys", {"op": "mouse", "choice": "wheel", "option": "pan"})
        assert got["ok"]
        got = a.post("/api/keys", {"op": "profile", "profile": DRAG})
        assert got["ok"] and got["keys"]["profile"] == DRAG
        assert keys_in(got["keys"], "graph_fit") == ["G"] and row(got["keys"], "graph_fit")["changed"]
        assert got["mouse"]["wheel"] == "pan" and got["mouse"]["background_drag"] == "pan"
        assert not mouse_in(got["keys"], "background_drag")["changed"]     # the Profile's, not a change
        assert next(t for t in got["table"] if t["id"] == "graph_fit")["keys"] == ["G"]
        with open(os.path.join(tmp_path, settings.KEYS), encoding="utf-8") as f:
            assert json.load(f) == {"profile": DRAG, "changes": {"graph_fit": ["G"]}, "mouse": {"wheel": "pan"}}
        refused = a.post("/api/keys", {"op": "profile", "profile": "Blender"})
        assert refused["ok"] is False and "Blender" in refused["error"]
    finally:
        a.close()
    b = App(tmp_path, None, "--no-gl")                   # a new start: the same Profile, changes on top
    try:
        model = b.json("/api/keys")
        assert model["profile"] == DRAG and keys_in(model, "graph_fit") == ["G"]
        assert b.json("/api/config")["mouse"]["background_drag"] == "pan"
        back = b.post("/api/keys", {"op": "profile", "profile": "LumenSynth"})
        assert back["ok"] and keys_in(back["keys"], "graph_fit") == ["G"]
        assert back["mouse"]["background_drag"] == "select" and back["mouse"]["wheel"] == "pan"
    finally:
        b.close()


def test_reset_returns_to_the_chosen_profiles_defaults(tmp_path):
    a = App(tmp_path, None, "--no-gl")
    try:
        assert a.post("/api/keys", {"op": "profile", "profile": DRAG})["ok"]
        got = a.post("/api/keys", {"op": "mouse", "choice": "background_drag", "option": "select"})
        assert got["mouse"]["background_drag"] == "select" and mouse_in(got["keys"], "background_drag")["changed"]
        got = a.post("/api/keys", {"op": "mouse", "choice": "background_drag", "option": None})     # its Reset
        assert got["mouse"]["background_drag"] == "pan"                  # Drag to pan's, not LumenSynth's
        a.post("/api/keys", {"op": "add", "action": "graph_fit", "binding": "G", "old": "F"})
        a.post("/api/keys", {"op": "mouse", "choice": "background_drag", "option": "select"})
        got = a.post("/api/keys", {"op": "reset_all"})
        assert got["keys"]["profile"] == DRAG                            # Reset all keeps the Profile
        assert keys_in(got["keys"], "graph_fit") == ["F"] and got["mouse"]["background_drag"] == "pan"
    finally:
        a.close()


def test_resetting_an_action_gives_it_the_chosen_profiles_keys(test_profile):
    changes = keys.edited({}, "clear", "graph_bypass", binding="G", profile=test_profile)
    assert changes == {"graph_bypass": []}
    assert keys.edited(changes, "reset", "graph_bypass", profile=test_profile) == {}
    keys.current.set(changes, profile=test_profile)
    assert keys.keys_of("graph_bypass") == []
    keys.current.set({}, profile=test_profile)
    assert keys.keys_of("graph_bypass") == ["G"]                       # the Profile's, not LumenSynth's B


# --- Inherited conflicts

def test_a_switch_that_clashes_with_a_change_shows_on_both_rows_and_badges(test_profile):
    # G was free in LumenSynth, so the performer gave it to Fit; the Test Profile gives G to Bypass
    keys.current.set({"graph_fit": ["G"]}, profile=test_profile)
    model = keys.page()
    bypass, fit = row(model, "graph_bypass"), row(model, "graph_fit")
    assert bypass["lost"] == ["G"] and bypass["keys"] == []             # red, and no key until fixed
    assert fit["takes"] and "Bypass" in fit["takes"][0] and "Test" in fit["takes"][0]
    assert model["inherited"] == 1                                      # the Keys page's badge
    shown = menu.shortcuts()
    assert shown[0][0].startswith(menu.CONFLICTS) and "1 key conflict" in shown[0][0]   # the Cheat sheet's
    assert [menu.CONFLICTS + "none", next(r[1] for r in shown if r[0] == menu.CONFLICTS + "none")] in shown
    assert any("was taken by a change of yours" in r[1] for r in shown if len(r) == 2)


def test_the_change_wins_at_the_dispatcher(test_profile):
    keys.current.set({"graph_fit": ["G"]}, profile=test_profile)
    g = {"e": {"key": "g", "code": "KeyG", "target": {"pane": "node_graph"}}}
    assert ran([g]) == ["graph_fit"]
    keys.current.set({}, profile=test_profile)                          # no change: the Profile's G bypasses
    assert ran([g]) == ["graph_bypass"]


def test_no_conflict_no_badge():
    keys.current.set({"graph_fit": ["G"]})
    model = keys.page()
    assert model["inherited"] == 0 and all(not r["lost"] and not r["takes"] for g in model["groups"]
                                           for r in g["actions"])
    assert not menu.shortcuts()[0][0].startswith(menu.CONFLICTS)


def test_a_release_default_that_clashes_with_a_change_is_the_same_inherited_conflict():
    # a change kept from before (here, by hand) on a key an Action has by default: B bypasses
    keys.current.set({"graph_fit": ["B"]})
    model = keys.page()
    assert row(model, "graph_bypass")["lost"] == ["B"] and row(model, "graph_fit")["takes"]
    assert model["inherited"] == 1


# --- The Keys page

def test_the_keys_page_chooses_the_profile_and_shows_the_conflicts():
    text = page()
    assert 'id: "keysProfileChoice"' in text
    assert 'edit("profile", {action: "profile", profile: profile.value})' in text
    assert "model.inherited" in text and "row.takes" in text
