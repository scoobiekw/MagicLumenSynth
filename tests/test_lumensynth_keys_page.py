"""File > Settings > Keys (scoobiekw/MagicLumenSynth#454; design in #204, docs/adr/0010): every Action
as a row under its Scope, its keys as chips (+ captures one by pressing it, x clears one), Reset on
a row and Reset all. Binding a key another Action of the Scope has asks to move it; a Fixed key is
refused; families choose only their modifier. Settings keep only the changes from the Profile's
defaults (keys.json), never the patch, and every window, the Full Screen ones too, follows at once.

The page's own capture (keyBinding) and Keys page run under Node, where it is installed; the
edits themselves are keys.edited's, which the host runs (POST /api/keys)."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from key_dispatch import dispatch  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.app import App as InProcess  # noqa: E402
from lumensynth.screens import _toggle_key  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402


@pytest.fixture(autouse=True)
def defaults():
    """Every test starts, and leaves the process, with the Profile's own keys."""
    keys.current.set({})
    yield
    keys.current.set({})


def capture(events, mac=False):
    """The bindings the page's keyBinding makes of keydowns (None: not one yet, a modifier alone)."""
    return node(page_code("keyBinding") + f"""
const ev = e => Object.assign({{ctrlKey: false, metaKey: false, altKey: false, shiftKey: false, key: "", code: ""}}, e);
console.log(JSON.stringify({json.dumps(events)}.map(e => keyBinding(ev(e), {json.dumps(mac)}))));
""")


def edit(changes, op, **kw):
    return keys.edited(changes, op, mac=False, **kw)


# --- Capturing a key by pressing it

def test_pressing_a_key_makes_its_binding_as_the_table_writes_it():
    assert capture([
        {"key": "d", "code": "KeyD", "ctrlKey": True},                  # Ctrl is Mod off a Mac
        {"key": "D", "code": "KeyD", "ctrlKey": True, "shiftKey": True},
        {"key": "F5", "code": "F5"},
        {"key": "!", "code": "Digit1", "shiftKey": True},               # a digit by its key
        {"key": "4", "code": "Numpad4"},
        {"key": " ", "code": "Space"},
        {"key": "Delete", "code": "Delete", "altKey": True},
        {"key": "ы", "code": "KeyS", "ctrlKey": True},                  # no Latin letter: by its place
        {"key": "n", "code": "KeySemicolon"},                           # a letter by what it says
        {"key": "Control", "code": "ControlLeft", "ctrlKey": True},     # a modifier alone: wait for the key
        {"key": "Shift", "code": "ShiftRight", "shiftKey": True},
        {"key": "s", "code": "KeyS", "metaKey": True},                  # the Windows key
        {"key": "AudioVolumeUp", "code": "AudioVolumeUp"},              # not one the table can hold
    ]) == ["Mod+D", "Mod+Shift+D", "F5", "Shift+1", "4", "Space", "Alt+Delete", "Mod+S", "N", None, None,
           "Meta+S", None]


def test_on_a_mac_cmd_is_mod_and_ctrl_is_ctrl():
    assert capture([{"key": "d", "code": "KeyD", "metaKey": True},
                    {"key": "d", "code": "KeyD", "ctrlKey": True}], mac=True) == ["Mod+D", "Ctrl+D"]


def test_every_binding_the_page_captures_is_one_the_table_takes():
    named = sorted(keys.NAMED)
    got = capture([{"key": n, "code": n} for n in named] + [{"key": "q", "code": "KeyQ", "altKey": True}])
    for b in got:
        assert keys.check(b) == b


def test_esc_while_capturing_cancels_it():
    setup = "const GOT = []; keyBindings.capture(b => GOT.push(b), () => GOT.push('cancelled'));"
    out = dispatch([{"e": {"key": "Escape", "code": "Escape"}}, {"e": {"key": "s", "code": "KeyS", "ctrlKey": True}}],
                   extra=page_code("keyBinding"), setup=setup, probe="GOT.slice()")
    assert out[0]["probe"] == ["cancelled"] and out[0]["prevented"]     # not the dialog's Esc either
    assert out[1]["ran"] == ["save"]


def test_while_capturing_the_dispatcher_runs_nothing_and_the_key_goes_to_the_keys_page():
    setup = "const GOT = []; keyBindings.capture(b => GOT.push(b));"
    out = dispatch([{"e": {"key": "Shift", "code": "ShiftLeft", "shiftKey": True}},  # a modifier alone: wait
                    {"e": {"key": "s", "code": "KeyS", "ctrlKey": True}},          # Save: not now, it's bound
                    {"e": {"key": "B", "code": "KeyB", "ctrlKey": True, "shiftKey": True}}],
                   extra=page_code("keyBinding"), setup=setup, probe="GOT.slice()")
    assert [o["ran"] for o in out] == [[], [], ["blackout"]]       # one key: the next runs as before
    assert all(o["prevented"] and o["stopped"] for o in out[:2])
    assert [o["probe"] for o in out] == [[], ["Mod+S"], ["Mod+S"]]
    out = dispatch([{"e": {"key": "s", "code": "KeyS", "ctrlKey": True}}],
                   extra=page_code("keyBinding"), setup=setup + "keyBindings.capture(null);")
    assert out[0]["ran"] == ["save"]


# --- Rebinding, clearing, a second key; the Move prompt; Fixed keys; Reset

def test_rebind_by_pressing_clear_and_add_a_second_key():
    changes = edit({}, "add", action="graph_group", binding="Mod+K")
    assert changes == {"graph_group": ["Mod+G", "Mod+K"]}                  # a second key
    changes = edit(changes, "clear", action="graph_group", binding="Mod+G")
    assert changes == {"graph_group": ["Mod+K"]}                           # rebound
    changes = edit(changes, "add", action="graph_group", binding="Mod+J", old="Mod+K")
    assert changes == {"graph_group": ["Mod+J"]}                           # pressed over its chip
    changes = edit(changes, "clear", action="graph_group", binding="Mod+J")
    assert changes == {"graph_group": []}                                  # none: turned off
    assert keys.Bindings(changes).keys_of("graph_group") == []
    with pytest.raises(ValueError, match="already"):
        edit({}, "add", action="save", binding="Mod+S")                     # one it has already: says so
    with pytest.raises(ValueError, match="already"):
        edit({}, "add", action="graph_redo", binding="Mod+Shift+Z", old="Mod+Y")
    assert edit({}, "add", action="save", binding="Mod+S", old="Mod+S") == {}     # itself in its place


def test_a_key_another_action_of_the_scope_has_asks_to_move_it():
    with pytest.raises(keys.Taken) as taken:
        edit({}, "add", action="graph_group", binding="Mod+D")
    assert (taken.value.binding, taken.value.action) == ("Mod+D", "graph_duplicate")
    assert str(taken.value) == "Ctrl+D already does “Duplicate the node graph's selected boxes”. Move it here?"
    # Move: it leaves Duplicate, which keeps its other keys (none here)
    assert edit({}, "add", action="graph_group", binding="Mod+D", move=True) == {
        "graph_group": ["Mod+G", "Mod+D"], "graph_duplicate": []}
    # a node graph's key in the Mapping scope isn't the node graph's: no prompt
    assert edit({}, "add", action="map_row", binding="Mod+G") == {"map_row": ["R", "Mod+G"]}
    # Global and Performing keys both act page-wide (Global first): one key can't be both
    with pytest.raises(keys.Taken) as taken:
        edit({}, "add", action="tap_tempo", binding="Mod+S")
    assert taken.value.action == "save"
    with pytest.raises(keys.Taken):
        edit({}, "add", action="save", binding="F11")                       # Fullscreen's: same Scope still
    # Ctrl is Mod off a Mac, so Ctrl+D is Duplicate's too
    with pytest.raises(keys.Taken):
        edit({}, "add", action="graph_group", binding="Ctrl+D")


def test_a_fixed_key_is_refused():
    for action, binding, says in (("save", "Mod+C", "text"), ("save", "S", "typing"), ("save", "F10", "menu bar"),
                                  ("graph_fit", "F10", "menu bar"), ("map_edit", "Enter", "mask"),
                                  ("map_edit", "Escape", "mask")):
        with pytest.raises(ValueError, match=says) as refused:
            edit({}, "add", action=action, binding=binding)
        assert not isinstance(refused.value, keys.Taken)
    assert edit({}, "add", action="save", binding="F5") == {"save": ["Mod+S", "F5"]}     # an F key may be Global
    for a in keys.ACTIONS:                          # no default is a Fixed key
        for b in a.keys:
            assert keys.fixed(a.scope, b, mac=False) is None, (a.id, b)


def test_families_choose_only_their_modifier():
    assert edit({}, "family", action="program_input", binding="Alt+1-9") == {"program_input": ["Alt+1-9"]}
    assert edit({}, "family", action="program_input", binding=None) == {"program_input": []}      # off
    with pytest.raises(ValueError):
        edit({}, "add", action="program_input", binding="Alt+3")              # not a single key
    with pytest.raises(ValueError):
        edit({}, "family", action="take", binding="Alt+1-9")                  # not a family
    with pytest.raises(keys.Taken) as taken:
        edit({}, "family", action="program_input", binding="1-9")             # Preview input n's
    assert taken.value.action == "preview_input"
    assert edit({}, "family", action="program_input", binding="1-9", move=True) == {
        "program_input": ["1-9"], "preview_input": []}
    # a single digit a family holds can't be taken from it: change its modifier first
    with pytest.raises(ValueError, match="modifier") as refused:
        edit({}, "add", action="tap_tempo", binding="Shift+3", move=True)
    assert not isinstance(refused.value, keys.Taken)
    # and a family's new modifier asks to move a single digit bound with it
    changes = edit({}, "add", action="tap_tempo", binding="Alt+3")
    with pytest.raises(keys.Taken) as taken:
        edit(changes, "family", action="program_input", binding="Alt+1-9")
    assert taken.value.action == "tap_tempo"
    assert edit(changes, "family", action="program_input", binding="Alt+1-9", move=True) == {
        "program_input": ["Alt+1-9"]}                                      # Tap tempo: only its T again


def test_reset_a_row_and_reset_all():
    changes = edit(edit({}, "add", action="graph_group", binding="Mod+K"), "clear", action="graph_fit", binding="F")
    assert edit(changes, "reset", action="graph_group") == {"graph_fit": []}
    assert edit(changes, "reset_all") == {}
    # a reset that takes back a key moved to another Action asks first
    moved = edit({}, "add", action="graph_group", binding="Mod+D", move=True)
    with pytest.raises(keys.Taken) as taken:
        edit(moved, "reset", action="graph_duplicate")
    assert taken.value.action == "graph_group"
    assert edit(moved, "reset", action="graph_duplicate", move=True) == {}     # Group is back to its own too


def test_an_edit_refuses_what_it_doesnt_know():
    for op, kw in (("add", {"action": "nope", "binding": "F5"}), ("add", {"action": "save", "binding": "Ctrl+s"}),
                   ("clear", {"action": "save", "binding": "F5"}), ("dance", {"action": "save"})):
        with pytest.raises(ValueError):
            edit({}, op, **kw)


# --- Notes: a pane key over a Global or Performing one; a conflict inherited

def rows():
    return {r["id"]: r for g in keys.page(mac=False)["groups"] for r in g["actions"]}


def test_the_page_groups_every_action_by_scope_with_its_keys_as_this_platform_names_them():
    model = keys.page(mac=False)
    assert model["profile"] == "LumenSynth"
    assert [g["name"] for g in model["groups"]] == ["Global", "Performing", "Node graph", "Outputs"]
    assert sum(len(g["actions"]) for g in model["groups"]) == len(keys.ACTIONS)
    r = rows()
    assert [k["shown"] for k in r["save_as"]["keys"]] == ["Ctrl+Shift+S"]
    assert [k["shown"] for k in keys.page(mac=True)["groups"][0]["actions"][1]["keys"]] == ["Cmd+S"]
    assert r["program_input"]["family"] and r["program_input"]["modifier"] == "Shift"
    assert {"", "Shift", "Alt"} <= {m["value"] for m in model["family_modifiers"]}
    assert model["fixed"] == [list(f) for f in keys.FIXED]


def test_a_pane_key_over_a_global_or_performing_key_is_a_grey_note_not_a_conflict():
    r = rows()
    assert "In Outputs, T is" in " ".join(r["tap_tempo"]["notes"])
    assert "over Performing's Tap tempo" in " ".join(r["map_test_card"]["notes"])
    assert not any(row["conflicts"] or row["lost"] for row in r.values())    # the Profile has none


def test_a_conflict_inherited_shows_on_both_rows_and_the_change_wins():
    # a release's new default (or a hand-edited file) can't be stopped by the page
    b = keys.Bindings({"graph_group": ["Mod+D"]})
    assert b.keys_of("graph_group") == ["Mod+D"] and b.keys_of("graph_duplicate") == []    # the change wins
    keys.current.set({"graph_group": ["Mod+D"]})
    r = rows()
    assert r["graph_group"]["changed"] and r["graph_duplicate"]["lost"] == ["Ctrl+D"]


# --- Settings: only the changes, never the patch

def test_settings_keep_only_the_changes_from_the_profile(tmp_path):
    folder = str(tmp_path)
    assert settings.read_keys(folder) == {"profile": "LumenSynth", "changes": {}, "mouse": {}}
    kept = settings.write_keys(folder, {"profile": "LumenSynth",
                                        "changes": {"graph_group": ["Mod+K"], "save": ["Mod+S"]}})
    assert kept == {"profile": "LumenSynth", "changes": {"graph_group": ["Mod+K"]}, "mouse": {}}     # Save's is its default
    with open(os.path.join(folder, settings.KEYS), encoding="utf-8") as f:
        assert json.load(f) == kept
    assert settings.read_keys(folder) == kept
    for bad in ({"changes": {"nope": ["F5"]}}, {"changes": {"save": ["Ctrl+s"]}}, {"changes": {"save": "F5"}},
                {"wheel": 1}, None):
        with pytest.raises(ValueError):
            settings.check_keys(bad)
    # an Action a newer release had, or a damaged file: the rest still holds, or the defaults
    with open(os.path.join(folder, settings.KEYS), "w", encoding="utf-8") as f:
        json.dump({"profile": "Someone's", "changes": {"from_the_future": ["F5"], "graph_fit": ["F6"]}}, f)
    assert settings.read_keys(folder) == {"profile": "LumenSynth", "changes": {"graph_fit": ["F6"]}, "mouse": {}}
    with open(os.path.join(folder, settings.KEYS), "w", encoding="utf-8") as f:
        f.write("{not json")
    assert settings.read_keys(folder) == {"profile": "LumenSynth", "changes": {}, "mouse": {}}


# --- The host: every window follows at once, the Full Screen ones too; a patch changes no key

class Glfw:
    PRESS, MOD_SHIFT, MOD_CONTROL, MOD_ALT, MOD_SUPER = 1, 1, 2, 4, 8
    KEY_B, KEY_D, KEY_F9 = 66, 68, 298


def test_the_canvas_views_saved_keys_become_the_outputs_windows(tmp_path):
    """Its Scope went with the pane (scoobiekw/MagicLumenSynth#974): a change someone made there holds in the
    one window, unless the window has its own for that, or something else there has the key."""
    def read(changes):
        settings.write_json(os.path.join(str(tmp_path), settings.KEYS), {"profile": "LumenSynth", "changes": changes})
        got = settings.read_keys(str(tmp_path))["changes"]
        assert keys.import_doc({"kind": keys.FILE_KIND, "format": keys.FILE_FORMAT, "changes": changes})["changes"] == got      # a keys file too
        return got

    assert read({"canvas_fit": ["G"], "canvas_undo": [], "graph_fit": ["F6"]}) == {
        "map_fit": ["G"], "map_undo": [], "graph_fit": ["F6"]}
    assert read({"canvas_fit": ["G"], "map_fit": ["H"]}) == {"map_fit": ["H"]}
    assert read({"canvas_fit": ["T"]}) == {}                            # T is the test card's there
    assert read({"canvas_fit": ["G"], "map_test_card": ["G"]}) == {"map_test_card": ["G"]}
    assert read({"canvas_fit": ["T"], "map_test_card": ["Y"]}) == {"map_fit": ["T"], "map_test_card": ["Y"]}
    for damaged in ("G", ["not a key+"], [3], None, {"a": 1}):
        assert read({"canvas_fit": damaged, "canvas_gone": ["G"]}) == {}


def test_a_change_reaches_a_pane_window_and_a_full_screen_window_without_restarting(tmp_path):
    a = InProcess(str(tmp_path), None, draw=False, advertise=False)
    fired = []
    on_key = _toggle_key(Glfw, lambda: fired.append("toggle"), lambda: fired.append("blackout"))
    on_key(None, Glfw.KEY_B, 0, Glfw.PRESS, Glfw.MOD_CONTROL | Glfw.MOD_SHIFT)
    assert fired == ["blackout"]
    got = a.keys_edit({"op": "add", "action": "blackout", "binding": "F9"})
    assert got["ok"] and [k["shown"] for k in got["keys"]["groups"][0]["actions"][5]["keys"]] == ["Ctrl+Shift+B", "F9"]
    on_key(None, Glfw.KEY_F9, 0, Glfw.PRESS, 0)                         # a Full Screen window, at once
    assert fired == ["blackout", "blackout"]
    a.keys_edit({"op": "clear", "action": "blackout", "binding": "Ctrl+Shift+B"})
    on_key(None, Glfw.KEY_B, 0, Glfw.PRESS, Glfw.MOD_CONTROL | Glfw.MOD_SHIFT)
    assert fired == ["blackout", "blackout"]                            # cleared: nothing
    window2 = {k["id"]: k for k in a.menu("window2")["keys"]}             # a pane window's next menu fetch
    assert window2["blackout"]["keys"] == ["F9"]
    shown = dict(r for r in a.menu("main")["shortcuts"] if len(r) == 2)
    assert shown["F9"].startswith("Blackout")                           # the Cheat sheet shows it
    assert settings.read_keys(str(tmp_path))["changes"] == {"blackout": ["F9"]}
    # the Move prompt's answer comes back for the page to ask
    taken = a.keys_edit({"op": "add", "action": "save", "binding": "Mod+N"})
    assert taken == {"ok": False, "taken": {"binding": "Mod+N", "shown": "Ctrl+N", "action": "patch_new",
                                            "label": "New patch"}, "error": "Ctrl+N already does “New patch”. Move it here?"}
    refused = a.keys_edit({"op": "add", "action": "save", "binding": "Mod+V"})
    assert refused["ok"] is False and "taken" not in refused
    for bad in ({"op": "add", "action": ["save"], "binding": "Mod+K"}, {"op": "add", "action": "save", "binding": 5},
                {"op": ["add"]}, {}):
        assert a.keys_edit(bad)["ok"] is False
    # a new start reads them again
    keys.current.set({})
    InProcess(str(tmp_path), None, draw=False, advertise=False)
    assert keys.current.keys_of("blackout") == ["F9"]


def test_opening_another_patch_changes_no_key(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        assert a.post("/api/keys", {"op": "add", "action": "graph_fit", "binding": "F6"})["ok"]
        assert a.post("/api/patch/new", {})["ok"]
        assert a.post("/api/patch/open", {"name": "Starter rig", "bundled": True})["ok"]
        fit = next(k for k in a.json("/api/menu?window=main")["keys"] if k["id"] == "graph_fit")
        assert fit["keys"] == ["F", "F6"] and fit["changed"]
        assert settings.read_keys(str(tmp_path))["changes"] == {"graph_fit": ["F", "F6"]}
    finally:
        a.close()
    # Read once the app has quit: it saves a moment after each change, and quitting writes what's
    # pending, so no save can be replacing the file as it's read (#549).
    assert a.proc.returncode == 0
    with open(os.path.join(str(tmp_path), settings.LAST_PATCH), encoding="utf-8") as f:
        assert "F6" not in f.read()                                     # the patch has no keys


# --- The page: File > Settings > Keys and the Cheat sheet's Change…

def test_settings_and_the_cheat_sheet_open_the_keys_page():
    text = page()
    settings_dialog = text[text.index("  async function settingsDialog("):text.index("  function samePath(")]
    assert "keysPage()" in settings_dialog
    shortcuts = re.search(r"    shortcuts: \(\) => \{.*?\n    \},", text, re.S).group(0)
    assert '["Change…", () => keysPage()]' in shortcuts


def test_the_keys_page_applies_each_change_at_once_in_this_window():
    text = page()
    kp = text[text.index("  async function keysPage("):]
    kp = kp[:kp.index("\n  }\n") + 4]
    assert 'api("/api/keys"' in kp and "keyBindings.set(" in kp and "keyBindings.capture(" in kp
    for word in ("Move", "Cancel", "Reset all", "Reset", "search"):
        assert word in kp, word

