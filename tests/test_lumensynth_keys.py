"""The table of Actions (scoobiekw/MagicLumenSynth#451, design in #204, docs/adr/0010): every
Global key comes from keys.py, the page's one dispatcher (keyBindings) runs it, and the menus'
labels, Help > Keyboard shortcuts and the Full Screen windows take their keys from the same table.

The page's matching (keyMatches, keyAction, isTyping in page.html) runs here under Node, when it
is installed."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import keys  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth.screens import _toggle_key  # noqa: E402

NODE = shutil.which("node")
PAGE = os.path.join(ROOT, "lumensynth", "page.html")


def page():
    with open(PAGE, encoding="utf-8") as f:
        return f.read()


# --- The table

def test_every_binding_is_well_formed_and_every_action_has_a_scope():
    for a in keys.ACTIONS:
        assert a.scope in keys.SCOPES, a.id
        assert a.label, a.id
        for b in a.keys:
            assert keys.check(b) == b
    assert len(keys.BY_ID) == len(keys.ACTIONS)                 # ids are unique


@pytest.mark.parametrize("bad", ["", "Mod+", "Shift+Mod+S", "Mod+Mod+S", "Ctrl+s", "Hyper+S", "F13", "Mod+é", None])
def test_check_refuses_what_isnt_a_binding(bad):
    with pytest.raises(ValueError):
        keys.check(bad)


def test_inside_one_scope_a_key_does_one_thing():
    seen = {}
    for a in keys.ACTIONS:
        for b in a.keys:
            assert (a.scope, b) not in seen, f"{b} is {seen.get((a.scope, b))}'s and {a.id}'s"
            seen[(a.scope, b)] = a.id


def test_the_global_scope_holds_the_keys_that_act_whatever_has_the_focus():
    globals_ = {a.id: a.keys for a in keys.ACTIONS if a.scope == keys.GLOBAL}
    assert globals_ == {"patch_new": ("Mod+N",), "save": ("Mod+S",), "save_as": ("Mod+Shift+S",),
                        "fullscreen": ("F11",), "outputs_toggle": ("Ctrl+Shift+D",), "blackout": ("Ctrl+Shift+B",)}


def test_every_global_action_has_a_handler_in_the_page():
    text = page()
    for a in keys.ACTIONS:
        if a.scope != keys.GLOBAL:
            continue
        own = f'keyBindings.on("{a.id}",' in text
        assert own or a.id in menu.ACTIONS, f"{a.id}: no keyBindings.on and no menu action"


def test_display_names_keys_as_the_platform_does():
    assert keys.display("Mod+Shift+S", mac=False) == "Ctrl+Shift+S"
    assert keys.display("Mod+Shift+S", mac=True) == "Cmd+Shift+S"
    assert keys.display("Delete", mac=False) == "Del"
    assert keys.display("F11", mac=False) == "F11"


# --- Menus and Help take them from the table

def test_menu_items_show_the_tables_first_key():
    built = menu.build("main", {})
    items = {}

    def walk(its):
        for it in its:
            if it.get("action"):
                items.setdefault(it["action"], it)
            walk(it.get("items", []))
    for m in built["menus"]:
        walk(m["items"])
    for a in keys.ACTIONS:
        if a.id in items and a.keys:
            assert items[a.id]["shortcut"] == keys.display(a.keys[0]), a.id
    assert not hasattr(menu, "SHORTCUTS")


def test_help_lists_every_action_with_keys_and_the_page_gets_the_table():
    built = menu.build("main", {})
    assert built["keys"] == keys.table()
    rows = built["shortcuts"]
    for a in keys.ACTIONS:
        if a.keys:
            assert [", ".join(keys.display(b) for b in a.keys), a.label] in rows, a.id
    assert menu.build("window2", {})["keys"] == keys.table()      # a pane window's keys too


def test_the_page_has_one_global_dispatcher_and_no_key_list_of_its_own():
    text = page()
    assert "SHORTCUT_ACTIONS" not in text
    assert "keyBindings.set(model.keys)" in text
    # no handler of its own for the Global keys any more
    assert not re.search(r'e\.key\.toLowerCase\(\) === "[db]" && e\.shiftKey', text)


# --- Full Screen windows

class Glfw:
    MOD_SHIFT, MOD_CONTROL, MOD_ALT, MOD_SUPER, MOD_CAPS_LOCK = 1, 2, 4, 8, 16
    KEY_D, KEY_B, KEY_S, KEY_F11, PRESS, RELEASE = 68, 66, 83, 300, 1, 0


def test_a_full_screen_window_takes_its_keys_from_the_table(monkeypatch):
    calls = []
    on_key = _toggle_key(Glfw, lambda: calls.append("d"), lambda: calls.append("b"))
    ctrl_shift = Glfw.MOD_CONTROL | Glfw.MOD_SHIFT
    monkeypatch.setattr(sys, "platform", "win32")
    on_key(None, Glfw.KEY_D, 0, Glfw.PRESS, ctrl_shift | Glfw.MOD_CAPS_LOCK)     # Caps Lock doesn't count
    on_key(None, Glfw.KEY_D, 0, Glfw.RELEASE, ctrl_shift)
    on_key(None, Glfw.KEY_S, 0, Glfw.PRESS, ctrl_shift)
    assert calls == ["d"]
    assert keys.glfw_binding("Mod+Shift+B", Glfw, mac=True) == (Glfw.KEY_B, Glfw.MOD_SUPER | Glfw.MOD_SHIFT)
    assert keys.glfw_binding("F11", Glfw, mac=False) == (Glfw.KEY_F11, 0)
    monkeypatch.setattr(sys, "platform", "darwin")                              # Ctrl+Shift+D on a Mac too
    on_key(None, Glfw.KEY_D, 0, Glfw.PRESS, ctrl_shift)
    assert calls == ["d", "d"]


# --- The page's matching, under Node

def run_js(cases):
    if NODE is None:
        pytest.skip("Node isn't installed")
    found = [re.search(rf"^function {name}\(.*?^}}$", page(), re.S | re.M) for name in ("isTyping", "keyMatches", "keyAction")]
    assert all(found)
    script = "\n".join(f.group(0) for f in found) + f"""
const TABLE = {json.dumps(keys.table())};
const ev = e => Object.assign({{ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, repeat: false, key: "", code: ""}}, e);
const out = {json.dumps(cases)}.map(c => c.typing !== undefined ? isTyping(c.typing)
  : keyAction(TABLE, ev(c.e), c.scopes || ["global"], !!c.mac));
console.log(JSON.stringify(out));
"""
    done = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_page_matches_keys_as_the_table_says():
    cases = [
        {"e": {"key": "s", "code": "KeyS", "ctrlKey": True}},                                   # save
        {"e": {"key": "S", "code": "KeyS", "ctrlKey": True, "shiftKey": True}},                 # save_as
        {"e": {"key": "s", "code": "KeyS", "ctrlKey": True, "altKey": True}},                   # extra Alt: none
        {"e": {"key": "s", "code": "KeyS", "metaKey": True}},                                   # Win+S: none
        {"e": {"key": "s", "code": "KeyS", "metaKey": True}, "mac": True},                      # Cmd+S on a Mac
        {"e": {"key": "s", "code": "KeyS", "ctrlKey": True}, "mac": True},                      # Ctrl+S there: none
        {"e": {"key": "B", "code": "KeyB", "ctrlKey": True, "shiftKey": True}},                 # blackout
        {"e": {"key": "B", "code": "KeyB", "ctrlKey": True, "shiftKey": True, "repeat": True}},  # held: once
        {"e": {"key": "F11", "code": "F11"}},                                                   # fullscreen
        {"e": {"key": "n", "code": "KeySemicolon", "ctrlKey": True}},                           # by character
        {"e": {"key": "ы", "code": "KeyS", "ctrlKey": True}},                                   # Russian: by place
        {"e": {"key": "B", "code": "KeyB", "ctrlKey": True, "shiftKey": True}, "mac": True},    # Ctrl, on a Mac too
        {"e": {"key": "d", "code": "KeyD", "ctrlKey": True}},                                   # graph's, not global
        {"e": {"key": "d", "code": "KeyD", "ctrlKey": True}, "scopes": ["node_graph"]},
        {"e": {"key": "Backspace", "code": "Backspace"}, "scopes": ["node_graph"]},
        {"typing": {"tagName": "INPUT"}}, {"typing": {"tagName": "DIV", "isContentEditable": True}},
        {"typing": {"tagName": "DIV", "isContentEditable": False}},
    ]
    assert run_js(cases) == ["save", "save_as", None, None, "save", None, "blackout", None, "fullscreen",
                             "patch_new", "save", "blackout", None, "graph_duplicate", "delete_selected", True, True, False]


def test_digits_match_by_the_key_not_the_character():
    if NODE is None:
        pytest.skip("Node isn't installed")
    found = re.search(r"^function keyMatches\(.*?^}$", page(), re.S | re.M).group(0)
    script = found + """
const ev = e => Object.assign({ctrlKey: false, metaKey: false, altKey: false, shiftKey: false}, e);
console.log(JSON.stringify([
  keyMatches("Shift+1", ev({key: "!", code: "Digit1", shiftKey: true}), false),
  keyMatches("1", ev({key: "1", code: "Numpad1"}), false),
  keyMatches("1", ev({key: "&", code: "Digit1"}), false),          // AZERTY's top row
  keyMatches("1", ev({key: "1", code: "Digit2"}), false),
]));
"""
    done = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout) == [True, True, True, False]
