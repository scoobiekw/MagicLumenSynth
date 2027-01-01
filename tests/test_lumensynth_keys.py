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

from key_dispatch import dispatch  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from key_dispatch import ran  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth.screens import _toggle_key  # noqa: E402

NODE = shutil.which("node")


def page():
    return page_source.page_text()


# --- The table

def test_every_binding_is_well_formed_and_every_action_has_a_scope():
    for a in keys.ACTIONS:
        assert a.scope in keys.SCOPES, a.id
        assert a.label, a.id
        for b in a.keys:
            assert keys.check(b, family=a.family) == b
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


# --- The Performing and Node graph scopes (#452)


def test_the_performing_scope_holds_take_the_input_families_and_tap():
    performing = {a.id: (a.keys, a.family) for a in keys.ACTIONS if a.scope == keys.PERFORMING}
    assert performing == {"take": (("Space",), False), "preview_input": (("1-9",), True),
                          "program_input": (("Shift+1-9",), True), "tap_tempo": (("T",), False)}


def test_the_node_graph_scope_holds_every_key_the_graph_answers():
    graph = {a.id: a.keys for a in keys.ACTIONS if a.scope == keys.NODE_GRAPH}
    assert graph == {
        "graph_open": ("Tab",), "graph_leave": ("Escape",), "graph_fit": ("F",), "graph_find": ("Mod+F",),
        "graph_undo": ("Mod+Z",), "graph_redo": ("Mod+Y", "Mod+Shift+Z"),
        "graph_copy": ("Mod+C",), "graph_duplicate": ("Mod+D",), "graph_select_all": ("Mod+A",),
        "graph_group": ("Mod+G",), "graph_ungroup": ("Mod+Shift+G",),
        "graph_paste": ("Mod+V",), "graph_paste_inputs": ("Mod+Shift+V",),
        "delete_selected": ("Delete", "Backspace"), "graph_bypass": ("B",)}
    # held, these run again, as they did before the table
    assert {a.id for a in keys.ACTIONS if a.repeats and a.scope == keys.NODE_GRAPH} == {
        "graph_undo", "graph_redo", "graph_duplicate", "delete_selected"}


def test_a_family_is_bound_by_its_modifier_and_the_digits_follow():
    assert keys.check("Shift+1-9", family=True) == "Shift+1-9"
    with pytest.raises(ValueError):
        keys.check("Shift+1-9")                     # only a family's binding
    with pytest.raises(ValueError):
        keys.check("Shift+1", family=True)          # a family's key is the digits
    assert keys.display("Shift+1-9", mac=False) == "Shift+1 – 9"


def test_every_pane_and_performing_action_has_a_handler_in_the_page():
    text, perform = page(), page_code("performKeys")
    for a in keys.ACTIONS:
        if a.scope == keys.NODE_GRAPH:
            assert f'keyBindings.on("{a.id}",' in text, a.id
        elif a.scope == keys.PERFORMING:
            assert f'"{a.id}"' in perform, a.id


def press(key, code, **more):
    return {"e": {"key": key, "code": code, **more}}


def in_graph(key, code, **more):
    return {"e": {"key": key, "code": code, "target": {"pane": "node_graph"}, **more}}


def test_a_pane_key_works_only_while_that_pane_has_the_focus():
    assert ran([press("Delete", "Delete"), press("b", "KeyB"), press("f", "KeyF"), press("Tab", "Tab"),
                in_graph("Delete", "Delete"), in_graph("Backspace", "Backspace"), in_graph("b", "KeyB"),
                in_graph("f", "KeyF"), in_graph("Tab", "Tab"), in_graph("Escape", "Escape"),
                in_graph("z", "KeyZ", ctrlKey=True), in_graph("Z", "KeyZ", ctrlKey=True, shiftKey=True),
                in_graph("a", "KeyA", ctrlKey=True)]) == [
        None, None, None, None,                     # Delete and B no longer act page-wide (#452)
        "delete_selected", "delete_selected", "graph_bypass", "graph_fit", "graph_open", "graph_leave",
        "graph_undo", "graph_redo", "graph_select_all"]


def test_a_pane_key_wins_over_a_performing_or_global_one_and_a_declined_one_falls_through():
    # Space: the graph has none, so it takes; T in the graph: Tap; a graph key the pane declines
    # (Esc outside a Group) leaves the key to the page
    assert ran([in_graph(" ", "Space"), in_graph("t", "KeyT"), in_graph("s", "KeyS", ctrlKey=True)]) == [
        "take", "tap_tempo", "save"]
    out = dispatch([in_graph("Escape", "Escape") | {"decline": ["graph_leave"]}])
    assert (out[0]["ran"], out[0]["prevented"], out[0]["stopped"]) == (["graph_leave"], False, False)


def test_no_pane_or_performing_key_acts_while_typing_in_a_dialog_or_with_a_menu_open():
    field = {"pane": "node_graph", "tagName": "INPUT"}
    assert ran([press(" ", "Space", target={"tagName": "INPUT"}), press("1", "Digit1", target={"inside": ["dialog"]}),
                press(" ", "Space") | {"menu_open": True}, in_graph("f", "KeyF") | {"menu_open": True},
                press("b", "KeyB", target=field), press("Delete", "Delete", target=field),
                # Global keys still do
                press("s", "KeyS", ctrlKey=True, target=field), press("s", "KeyS", ctrlKey=True) | {"menu_open": True}]) == [
        None, None, None, None, None, None, "save", "save"]


def test_the_input_families_pass_the_digit_and_take_the_top_row_or_the_number_pad():
    assert ran([press("3", "Digit3"), press("#", "Digit3", shiftKey=True), press("9", "Numpad9"),
                press("&", "Digit1"),                                   # AZERTY's top row
                press("PageDown", "Numpad3"),                           # Shift+number pad on Windows (NumLock)
                press("3", "Numpad3", shiftKey=True),                   # elsewhere: Program's 3
                press("0", "Digit0"), press("1", "Digit1", ctrlKey=True)]) == [
        "preview_input:3", "program_input:3", "preview_input:9", "preview_input:1", None, "program_input:3", None, None]


def test_a_held_key_runs_once_unless_its_action_repeats_and_its_repeats_do_nothing_else():
    out = dispatch([press(" ", "Space"), press(" ", "Space", repeat=True),
                    in_graph("z", "KeyZ", ctrlKey=True), in_graph("z", "KeyZ", ctrlKey=True, repeat=True),
                    press("x", "KeyX"), press("x", "KeyX", repeat=True)])
    assert [o["ran"] for o in out] == [["take"], [], ["graph_undo"], ["graph_undo"], [], []]
    assert out[1]["prevented"]                      # held Space: not a click on the focused button either
    assert not out[5]["prevented"]                  # a key that ran nothing: its own
    # another key pressed while one is held (Shift) doesn't let the held one's repeats through; its keyup ends it
    out = dispatch([press(" ", "Space"), press("Shift", "ShiftLeft", shiftKey=True),
                    press(" ", "Space", shiftKey=True, repeat=True), press(" ", "Space") | {"up": True},
                    press(" ", "Space", repeat=True)])
    assert out[2]["prevented"] and not out[4]["prevented"]


def test_a_key_the_dispatcher_runs_is_nothing_elses_not_even_the_menu_bars():
    # stopped: stopImmediatePropagation, so the menu bar's keydown listener (on window too, started
    # after it) doesn't see the Tab that just opened the add menu, and close it
    out = dispatch([in_graph("Tab", "Tab"), press(" ", "Space"), press(" ", "Space", repeat=True)])
    assert [o["stopped"] for o in out] == [True, True, True]
    text = page()
    assert text.index("  keyBindings.start();") < text.index("  menubar.start();")


def test_paste_keeps_the_browsers_paste_which_reads_the_clipboard():
    out = dispatch([in_graph("v", "KeyV", ctrlKey=True), in_graph("V", "KeyV", ctrlKey=True, shiftKey=True)])
    assert [o["ran"] for o in out] == [["graph_paste"], ["graph_paste_inputs"]]
    assert not any(o["prevented"] for o in out)
    text = page()
    assert re.search(r'keyBindings\.on\("graph_paste", [^\n]*\{keepDefault: true\}\)', text)


# --- Help > Keyboard shortcuts: by Scope, from the table, with the Mouse and the Fixed keys

def test_help_lists_every_action_under_its_scope():
    rows = menu.build("main", {})["shortcuts"]
    headings = [r[0] for r in rows if len(r) == 1]
    assert headings[:4] == ["Global", "Performing", "Node graph", "Outputs"]
    for a in keys.ACTIONS:
        if not a.keys:
            continue
        row = [", ".join(keys.display(b) for b in a.keys), a.label]
        at = rows.index(row)
        heading = [r[0] for r in rows[:at] if len(r) == 1][-1]
        assert heading == menu.SCOPE_NAMES[a.scope], a.id
    assert not hasattr(menu, "PERFORMING_KEYS")


def test_help_fixes_the_drift_wheel_f10_and_esc_cancelling_learn():
    rows = menu.build("main", {})["shortcuts"]
    fixed = rows[rows.index(["Fixed keys"]) + 1:]
    assert any("F10" in k for k, _ in fixed)
    assert any(k == "Esc" and "MIDI Learn" in says for k, says in fixed)
    assert any("Wheel" in k and "Zoom" in says for k, says in (r for r in rows if len(r) == 2))


# --- The guard: no page code but the dispatcher checks a bindable key

FIXED_LITERALS = {"Enter", "Escape", "Alt", "F10", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"}
# whole handlers of Fixed keys: the menu bar's (menu navigation, the add menu's typing) and the
# Mapping stage's while drawing a mask (Enter, Esc, Backspace), and the Shader manager's list (its
# arrows, Enter and Ctrl+A, as a list's)
EXEMPT = ("  function onKey(e) {\n    const key = e.key;",           # menubar
          "  function onKey(e) {                     // the Fixed keys while drawing a mask",
          "    list.onkeydown = e => {")
DISPATCHER = ("function keyMatches(", "function keyDigit(", "function keyBinding(", "const keyBindings = (() => {")


def key_checks(text):
    """Every comparison of a key event's key or code with a literal (or a regex), and every copy of
    one into a variable to compare later, outside the dispatcher and the exempt handlers:
    [(line, literal or None)]."""
    spans = []
    for start in EXEMPT + DISPATCHER:
        at = text.index(start)
        indent = start[:len(start) - len(start.lstrip())]
        end = re.compile("\n" + indent + r"\}(?:\)\(\))?;?\n")      # its closing brace (an IIFE's, an arrow's too)
        spans.append((at, end.search(text, at).start()))
    found = []
    pattern = re.compile(r'\b(?:e|ev|event)\.(?:key|code)(?:\.toLowerCase\(\)|\.toUpperCase\(\))?'
                         r'\s*[!=]==\s*["\']([^"\']*)["\']|["\']([^"\']*)["\']\s*[!=]==\s*(?:e|ev|event)\.(?:key|code)'
                         r'|switch\s*\((?:e|ev|event)\.(?:key|code)'
                         r'|\{[^{}=]*\b(?:key|code)\b[^{}=]*\}\s*=\s*(?:e|ev|event)\b'
                         r'|\.(?:test|exec)\((?:e|ev|event)\.(?:key|code)\)'
                         r'|[^=!<>]=\s*(?:e|ev|event)\.(?:key|code)(?:\.to\w+\(\))?\s*[;,]')       # kept to compare later
    for m in pattern.finditer(text):
        if any(a <= m.start() < b for a, b in spans):
            continue
        literal = m.group(1) if m.group(1) is not None else m.group(2)
        if literal in FIXED_LITERALS:
            continue
        found.append((text.count("\n", 0, m.start()) + 1, literal))
    return found


def test_no_page_code_outside_the_dispatcher_checks_a_bindable_key():
    assert key_checks(page()) == []


def test_the_guard_catches_a_key_check():
    assert key_checks(page() + '\nfoo.onkeydown = e => { if (e.key === "Delete") go(); };\n') != []
    assert key_checks(page() + '\nfoo.onkeydown = e => { if (e.key.toLowerCase() === "b") go(); };\n') != []
    assert key_checks(page() + '\nfoo.onkeydown = e => { if (/^Digit/.test(e.code)) go(); };\n') != []
    assert key_checks(page() + '\nfoo.onkeydown = e => { const k = e.key; if (k === "x") go(); };\n') != []
    assert key_checks(page() + "\nfoo.onkeydown = e => { if (e.key === 'b') go(); };\n") != []
    assert key_checks(page() + "\nfoo.onkeydown = e => { switch (e.key) { case 'b': go(); } };\n") != []
    assert key_checks(page() + "\nfoo.onkeydown = e => { const {key} = e; if (key === 'b') go(); };\n") != []
# --- The Mapping scope (#453): the Outputs window's keys, while the focus is inside its stage

MAPPING = {"map_undo": ("Mod+Z",), "map_redo": ("Mod+Y", "Mod+Shift+Z"),
           "map_nudge_left": ("ArrowLeft",), "map_nudge_right": ("ArrowRight",),
           "map_nudge_up": ("ArrowUp",), "map_nudge_down": ("ArrowDown",),
           "map_nudge_left_more": ("Shift+ArrowLeft",), "map_nudge_right_more": ("Shift+ArrowRight",),
           "map_nudge_up_more": ("Shift+ArrowUp",), "map_nudge_down_more": ("Shift+ArrowDown",),
           "map_nudge_left_less": ("Alt+ArrowLeft",), "map_nudge_right_less": ("Alt+ArrowRight",),
           "map_nudge_up_less": ("Alt+ArrowUp",), "map_nudge_down_less": ("Alt+ArrowDown",),
           "map_next_point": ("Tab",), "map_previous_point": ("Shift+Tab",),
           "map_beside_left": ("Mod+ArrowLeft",), "map_beside_right": ("Mod+ArrowRight",),
           "map_beside_up": ("Mod+ArrowUp",), "map_beside_down": ("Mod+ArrowDown",),
           "map_row": ("R",), "map_column": ("C",), "map_remove": ("Delete", "Backspace"),
           "map_edit": ("E",), "map_test_card": ("T",), "map_duplicate": ("Mod+D",),
           "map_fit": ("F", "Mod+0"), "map_zoom_in": ("Mod+Equal", "Mod+Shift+Equal"), "map_zoom_out": ("Mod+Minus",)}


def test_the_mapping_scope_holds_the_mapping_panes_keys():
    assert {a.id: a.keys for a in keys.ACTIONS if a.scope == keys.MAPPING} == MAPPING
    held = {a.id for a in keys.ACTIONS if a.scope == keys.MAPPING and a.repeats}
    assert held == {i for i in MAPPING if i.startswith(("map_nudge", "map_beside", "map_next", "map_previous", "map_undo",
                                                        "map_redo", "map_zoom"))}


def test_every_mapping_action_has_a_handler_and_the_stage_keeps_only_the_fixed_keys():
    text = page()
    loops = tuple(f"map_{does}_" for does, name in (("nudge", "map_nudge_${way}${size}"), ("beside", "map_beside_${way}"))
                  if f"keyBindings.on(`{name}`," in text)                          # the arrows', in one loop
    assert len(loops) == 2
    for a in keys.ACTIONS:
        if a.scope == keys.MAPPING:
            assert f'keyBindings.on("{a.id}",' in text or a.id.startswith(loops), a.id
    stage_keys = re.search(r"^  function onKey\(e\) \{[^\n]*\n    if \(!drawing\).*?^  \}$", text, re.S | re.M)
    assert stage_keys, "the stage's own handler: the keys while drawing a mask, and nothing else"
    for gone in ("Arrow", '"Tab"', '"Delete"', "selectLine", "map_undo", "flip("):
        assert gone not in stage_keys.group(0), gone


def test_help_lists_every_mapping_key_and_the_mask_drawing_fixed_keys():
    rows = menu.shortcuts()
    says = {r[0]: r[1] for r in rows if len(r) == 2}
    assert "row" in says["R"] and "column" in says["C"]
    assert not hasattr(menu, "OTHER_KEYS")                                           # from the table now
    fixed = rows[rows.index(["Fixed keys"]) + 1:]
    assert any("Enter" in k and "Backspace" in k and "mask" in says for k, says in fixed)


def test_the_mapping_stage_runs_its_scope_ahead_of_the_global_one():
    cases = [
        {"e": {"key": "ArrowLeft", "code": "ArrowLeft"}, "scopes": ["mapping", "global"]},
        {"e": {"key": "ArrowLeft", "code": "ArrowLeft", "repeat": True}, "scopes": ["mapping", "global"]},    # held: nudges on
        {"e": {"key": "ArrowUp", "code": "ArrowUp", "shiftKey": True}, "scopes": ["mapping", "global"]},
        {"e": {"key": "ArrowDown", "code": "ArrowDown", "altKey": True}, "scopes": ["mapping", "global"]},
        {"e": {"key": "Tab", "code": "Tab", "shiftKey": True}, "scopes": ["mapping", "global"]},
        {"e": {"key": "r", "code": "KeyR"}, "scopes": ["mapping", "global"]},
        {"e": {"key": "t", "code": "KeyT"}, "scopes": ["mapping", "global"]},
        {"e": {"key": "t", "code": "KeyT", "repeat": True}, "scopes": ["mapping", "global"]},         # held: once
        {"e": {"key": "Z", "code": "KeyZ", "ctrlKey": True, "shiftKey": True}, "scopes": ["mapping", "global"]},
        {"e": {"key": "Backspace", "code": "Backspace"}, "scopes": ["mapping", "global"]},
        {"e": {"key": "Enter", "code": "Enter"}, "scopes": ["mapping", "global"]},                    # a Fixed key
        {"e": {"key": "s", "code": "KeyS", "ctrlKey": True}, "scopes": ["mapping", "global"]},        # Global still
        {"e": {"key": "t", "code": "KeyT"}},                                                          # not the stage
    ]
    assert run_js(cases) == ["map_nudge_left", "map_nudge_left", "map_nudge_up_more", "map_nudge_down_less",
                             "map_previous_point", "map_row", "map_test_card", None, "map_redo", "map_remove",
                             None, "save", None]


def in_map(key, code, **more):
    return {"e": {"key": key, "code": code, "target": {"pane": "mapping", "inside": [".map-stage"]}, **more}}


def test_the_mapping_panes_keys_win_while_its_stage_has_the_focus_and_one_it_declines_goes_on():
    assert ran([in_map("t", "KeyT"), in_map("Tab", "Tab"), in_map("Delete", "Delete"), in_map(" ", "Space"),
                in_map("z", "KeyZ", ctrlKey=True), in_map("t", "KeyT") | {"menu_open": True},
                press("t", "KeyT"), press("ArrowLeft", "ArrowLeft")]) == [
        "map_test_card", "map_next_point", "map_remove", "take", "map_undo", None, "tap_tempo", None]
    # declined (the Camera view, drawing a mask): the key goes on, to Performing's T here (whose own
    # handler declines inside the stage, in the page)
    out = dispatch([in_map("t", "KeyT") | {"decline": ["map_test_card"]}])
    assert out[0]["ran"] == ["map_test_card", "tap_tempo"]

