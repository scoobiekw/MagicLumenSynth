"""Mouse navigation on File > Settings > Keys (scoobiekw/MagicLumenSynth#455; design in #204,
docs/adr/0010, GLOSSARY.md "Mouse navigation"): four choices for how the node graph answers the
mouse, each from a short list, the LumenSynth Profile's first:

    Background drag       Select (box) | Pan
    Pan                   Middle-drag + Alt+drag | Middle-drag + Right-drag
    Wheel                 Zoom | Pan, with Ctrl+wheel or a pinch to zoom
    Selection modifiers   Shift adds, Ctrl/Cmd removes | Ctrl/Cmd adds, Shift removes

The Mapping stage's Shift-click follows the Selection modifiers. Settings keep only the changes from
the Profile (keys.json's "mouse"), as key changes; #260's View > Background drag (mouse.json) moves
into it. The page's own functions (selectMode, graphDrag, wheelDoes, wheelPan, graphHint, clickPick,
mappingPick, mouseNavigation) run under Node, where it is installed."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from key_dispatch import node  # noqa: E402
from key_dispatch import page  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import settings  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_menu import CTX  # noqa: E402
from test_lumensynth_menu import menu_of  # noqa: E402

PROFILE = {"background_drag": "select", "pan": "middle_alt", "wheel": "zoom", "selection": "shift_adds"}


@pytest.fixture(autouse=True)
def defaults():
    keys.current.set({})
    yield
    keys.current.set({})


def run(body):
    """`body` (returning a value) after the page's Mouse navigation functions, under Node."""
    text = page()
    options = re.search(r"^const MOUSE_OPTIONS = \{.*?\};$", text, re.S | re.M)
    assert options
    code = page_code("selectMode", "graphDrag", "wheelDoes", "wheelPan", "graphHint", "clickPick", "marqueePick",
                     "mappingPick", "mouseNavigation")
    return node(f"let mouseNav;\n{options.group(0)}\n{code}\n"
                f"console.log(JSON.stringify((() => {{ {body} }})()));")


def nav(**choices):
    return json.dumps({**PROFILE, **choices})


# a mousedown or click: {button, shiftKey, ctrlKey, metaKey, altKey}
EVENTS = """
const down = more => ({button: 0, shiftKey: false, ctrlKey: false, metaKey: false, altKey: false, ...more});
const CASES = {plain: down({}), shift: down({shiftKey: true}), ctrl: down({ctrlKey: true}), cmd: down({metaKey: true}),
               alt: down({altKey: true}), middle: down({button: 1}), right: down({button: 2})};
"""


def drags(**choices):
    """graphDrag for every press, on the background and on a box, with Mouse navigation so."""
    return run(EVENTS + f"""
      const n = {nav(**choices)}, out = {{}};
      for (const [name, e] of Object.entries(CASES)) {{
        out[name + " background"] = graphDrag(e, true, n);
        out[name + " box"] = graphDrag(e, false, n);
      }}
      return out;""")


# --- Background drag

def test_background_drag_select_draws_the_selection_box():
    got = drags(background_drag="select")
    assert got["plain background"] == "select"
    assert got["plain box"] is None                     # a box keeps its own drag (move)


def test_background_drag_pan_pans():
    got = drags(background_drag="pan")
    assert got["plain background"] == "pan"
    assert got["shift background"] == "add"             # a modifier still selects
    assert got["ctrl background"] == "remove"
    assert got["plain box"] is None


# --- Pan

def test_pan_middle_and_alt_drag_pan_anywhere_and_a_right_press_is_the_add_menus():
    got = drags(pan="middle_alt")
    for where in ("background", "box"):
        assert got[f"middle {where}"] == got[f"alt {where}"] == "pan"
        assert got[f"right {where}"] is None


def test_pan_middle_and_right_drag_pan_anywhere_and_alt_is_free():
    got = drags(pan="middle_right")
    for where in ("background", "box"):
        assert got[f"middle {where}"] == got[f"right {where}"] == "pan"
    assert got["alt background"] == "select"            # Alt+drag no longer pans: a plain drag
    assert got["alt box"] is None


def test_with_right_drag_panning_a_right_click_still_opens_the_add_menu():
    pane = page()[page().index("const graphPane = (() => {"):]
    # a right press pans (pan()), and its release, unmoved, brings back the contextmenu held from
    # the press (macOS, Linux); after a right drag that panned, the menu that follows (Windows) is dropped
    assert 'if (e.button === 2) rightDrag = {moved: false, menu: null};' in pane
    assert re.search(r"rightDrag = null; rightPanned = moved;\s*"
                     r'if \(menu && !moved\) menu\.target\.dispatchEvent\(new MouseEvent\("contextmenu", menu\)\);', pane)
    capture = re.search(r'view\.addEventListener\("contextmenu", e => \{\s*'
                        r"if \(rightPanned\) \{ rightPanned = false; e\.preventDefault\(\); e\.stopPropagation\(\); return; \}\s*"
                        r"if \(!rightDrag\) return;.*?\}, true\);", pane, re.S)
    assert capture, "caught before a box's or wire's own menu"
    assert "rightPanned = false;\n      const how = graphDrag(e, e.target === svg, mouseNav);" in pane


# --- Wheel

def wheels(**choices):
    return run(f"""
      const n = {nav(**choices)}, w = more => ({{deltaX: 0, deltaY: 100, deltaMode: 0, ctrlKey: false, metaKey: false,
                                               shiftKey: false, ...more}});
      const cases = {{plain: w({{}}), ctrl: w({{ctrlKey: true}}), cmd: w({{metaKey: true}}), shift: w({{shiftKey: true}}),
                     lines: w({{deltaMode: 1, deltaY: 3}}), trackpad: w({{deltaX: 20, deltaY: -10}})}};
      return Object.fromEntries(Object.entries(cases).map(([k, e]) => [k, [wheelDoes(e, n), wheelPan(e)]]));""")


def test_wheel_zoom_zooms_whatever_is_held():
    got = wheels(wheel="zoom")
    assert {k: v[0] for k, v in got.items()} == dict.fromkeys(got, "zoom")


def test_wheel_pan_pans_and_ctrl_or_a_pinch_zooms():
    got = wheels(wheel="pan")
    assert got["plain"] == ["pan", [0, -100]]           # the wheel down: the view moves up, the graph down
    assert got["shift"] == ["pan", [-100, 0]]           # Shift: sideways
    assert got["lines"] == ["pan", [0, -48]]            # a line is 16 px
    assert got["trackpad"] == ["pan", [-20, 10]]        # two fingers: both ways
    assert got["ctrl"][0] == got["cmd"][0] == "zoom"    # a pinch comes as a wheel with ctrlKey


def test_the_graph_wheel_follows_the_choice():
    pane = page()[page().index("const graphPane = (() => {"):]
    assert re.search(r'if \(wheelDoes\(e, mouseNav\) === "pan"\) \{.*?const \[dx, dy\] = wheelPan\(e\);\s*'
                     r"return look\(cam\.k, cam\.tx \+ unzoom\(dx\), cam\.ty \+ unzoom\(dy\)\);", pane, re.S)


# --- Selection modifiers

def test_selection_shift_adds_and_ctrl_or_cmd_removes():
    got = drags(selection="shift_adds")
    assert got["shift background"] == "add"
    assert got["ctrl background"] == got["cmd background"] == "remove"
    clicks = run(EVENTS + f"""
      const n = {nav(selection="shift_adds")}, was = ["a", "b"];
      return Object.fromEntries(["plain", "shift", "ctrl"].map(k => {{
        const mode = selectMode(CASES[k], n);
        return [k, [mode, mode && clickPick(mode, was, "b"), mode && clickPick(mode, was, "c")]];
      }}));""")
    assert clicks["plain"] == [None, None, None]                    # a plain click chooses the box
    assert clicks["shift"] == ["add", ["a"], ["a", "b", "c"]]       # Shift-click: in, or out again
    assert clicks["ctrl"] == ["remove", ["a"], ["a", "b"]]          # Ctrl-click: out


def test_selection_ctrl_or_cmd_adds_and_shift_removes():
    got = drags(selection="mod_adds")
    assert got["ctrl background"] == got["cmd background"] == "add"
    assert got["shift background"] == "remove"
    clicks = run(EVENTS + f"""
      const n = {nav(selection="mod_adds")};
      return ["plain", "shift", "ctrl", "cmd"].map(k => selectMode(CASES[k], n));""")
    assert clicks == [None, "remove", "add", "add"]


def test_the_selection_box_adds_or_takes_out_what_it_touches():
    got = run("""
      const was = new Set(["a", "b"]), hit = ["b", "c"];
      return {select: marqueePick("select", was, hit), add: marqueePick("add", was, hit),
              remove: marqueePick("remove", was, hit)};""")
    assert got == {"select": ["b", "c"], "add": ["a", "b", "c"], "remove": ["a"]}


def test_the_graph_uses_the_choices():
    pane = page()[page().index("const graphPane = (() => {"):]
    assert re.search(r'view\.addEventListener\("mousedown", e => \{.*?graphDrag\(e, e\.target === svg, mouseNav\).*?'
                     r'if \(how === "pan"\) pan\(e\); else marquee\(e, how\);\s*\}, true\);', pane, re.S)
    assert "const mode = selectMode(e, mouseNav);" in pane
    assert "if (mode) return selectBoxes(clickPick(mode, selected, b.id));" in pane
    assert "if (e.shiftKey) {                     // add it to the selection" not in pane


# --- The Mapping stage's Shift-click follows the Selection modifiers

def picks(selection):
    return run(EVENTS + f"""
      const n = {nav(selection=selection)}, sel = new Set(["s/1", "s/2"]);
      const out = {{}};
      for (const k of ["plain", "shift", "ctrl"]) {{
        const mode = selectMode(CASES[k], n), show = ([s, kind]) => [[...s].sort(), kind];
        out[k] = {{picked: show(mappingPick(mode, sel, ["s/1"])), other: show(mappingPick(mode, sel, ["t/1"])),
                  surface: show(mappingPick(mode, sel, ["t/1", "t/2"], true)),
                  background: show(mappingPick(mode, sel, null))}};
      }}
      return out;""")


def test_mapping_shift_click_adds_with_the_profiles_modifiers():
    got = picks("shift_adds")
    assert got["shift"] == {"picked": [["s/2"], "none"], "other": [["s/1", "s/2", "t/1"], "points"],
                            "surface": [["s/1", "s/2", "t/1", "t/2"], "points"],
                            "background": [["s/1", "s/2"], "box"]}
    assert got["plain"] == {"picked": [["s/1", "s/2"], "points"], "other": [["t/1"], "points"],
                            "surface": [["t/1", "t/2"], "points"], "background": [[], "box"]}
    assert got["ctrl"]["picked"] == [["s/2"], "none"] and got["ctrl"]["other"] == [["s/1", "s/2"], "none"]


def test_mapping_ctrl_click_adds_and_shift_takes_out_with_the_other_choice():
    got = picks("mod_adds")
    assert got["ctrl"]["other"] == [["s/1", "s/2", "t/1"], "points"]
    assert got["ctrl"]["surface"] == [["s/1", "s/2", "t/1", "t/2"], "points"]
    assert got["ctrl"]["background"] == [["s/1", "s/2"], "box"]
    assert got["shift"]["picked"] == [["s/2"], "none"]
    assert got["shift"]["other"] == [["s/1", "s/2"], "none"]
    assert got["shift"]["background"] == [[], "box"]
    assert got["plain"]["other"] == [["t/1"], "points"]


def test_the_mapping_stage_uses_the_choice():
    text = page()
    stage = text[text.index("  function onDown(e) {"):]
    stage = stage[:stage.index("\n  }\n")]
    assert "mappingPick(selectMode(e, mouseNav), sel" in stage
    assert "e.shiftKey" not in stage


# --- The hints and the Cheat sheet describe the choices in use

def test_the_graphs_hint_follows_each_choice():
    got = run(f"""return {{profile: graphHint({nav()}), pan: graphHint({nav(background_drag="pan")}),
                 right: graphHint({nav(pan="middle_right")}), wheel: graphHint({nav(wheel="pan")}),
                 mod: graphHint({nav(selection="mod_adds")})}};""")
    text, tip = got["profile"]
    assert "drag to select" in text and "Alt+drag to pan" in text
    for words in ("Shift+drag adds", "Ctrl+drag takes them out", "middle-drag or Alt+drag pans", "the wheel zooms",
                  "Shift+click adds", "Mouse navigation", "move them all"):
        assert words in tip, words
    assert "drag to pan" in got["pan"][0] and "Drag the background to pan" in got["pan"][1]
    assert "Right-drag to pan" in got["right"][0] and "middle-drag or right-drag pans" in got["right"][1]
    assert "a right click still adds" in got["right"][1]
    assert "the wheel pans, Ctrl+wheel or a pinch zooms" in got["wheel"][1]
    assert "Ctrl+drag adds" in got["mod"][1] and "Shift+drag takes them out" in got["mod"][1]
    pane = page()[page().index("const graphPane = (() => {"):]
    assert "[hint.textContent, hint.title] = graphHint(mouseNav);" in pane


def test_the_cheat_sheet_follows_each_choice():
    def rows(**choices):
        return dict(keys.mouse_help(choices, mac=False))
    profile = rows()
    assert "Draw a box" in profile["Drag the background"]
    assert "take them out" in profile["Shift+drag / Ctrl+drag"]
    assert "Pan the node graph" in profile["Middle-drag / Alt+drag"]
    assert "Zoom" in profile["Wheel"]
    assert "Pan the node graph" in rows(background_drag="pan")["Drag the background"]
    assert "add menu" in rows(pan="middle_right")["Middle-drag / Right-drag"]
    wheel = rows(wheel="pan")
    assert "Pan" in wheel["Wheel / Shift+wheel"] and "Zoom" in wheel["Ctrl+wheel, pinch"]
    assert "Ctrl+drag / Shift+drag" in rows(selection="mod_adds")
    assert "Cmd+drag / Shift+drag" in dict(keys.mouse_help({"selection": "mod_adds"}, mac=True))
    keys.current.set({}, {"wheel": "pan"})
    shortcuts = menu.shortcuts()
    at = shortcuts.index(["Mouse (node graph)"])
    assert ["Wheel / Shift+wheel", wheel["Wheel / Shift+wheel"]] in shortcuts[at:]


# --- Kept as changes from the Profile, like key changes; the Keys page

def test_only_the_changes_from_the_profile_are_kept(tmp_path):
    folder = str(tmp_path)
    assert settings.read_keys(folder)["mouse"] == {}
    kept = settings.write_keys(folder, {"profile": keys.PROFILE, "changes": {},
                                        "mouse": {"wheel": "pan", "background_drag": "select"}})
    assert kept["mouse"] == {"wheel": "pan"}            # Select is the Profile's: not a change
    assert settings.read_keys(folder)["mouse"] == {"wheel": "pan"}
    for bad in ({"wheel": "spin"}, {"scroll": "pan"}):
        with pytest.raises(ValueError):
            settings.write_keys(folder, {"mouse": bad})
    with open(os.path.join(folder, settings.KEYS), "w", encoding="utf-8") as f:
        json.dump({"changes": {}, "mouse": {"wheel": "pan", "lasso": "on", "pan": "nope"}}, f)
    assert settings.read_keys(folder)["mouse"] == {"wheel": "pan"}     # a newer release's: left out
    assert keys.mouse_in_use({"wheel": "pan"}) == {**PROFILE, "wheel": "pan"}
    assert keys.mouse_edited({"wheel": "pan"}, "wheel", None) == {}
    with pytest.raises(ValueError):
        keys.mouse_edited({}, "wheel", "spin")


def test_the_keys_page_offers_each_choice():
    keys.current.set({}, {"pan": "middle_right"})
    got = {c["id"]: c for c in keys.page(mac=False)["mouse"]}
    assert list(got) == ["background_drag", "pan", "wheel", "selection"]
    assert [o["value"] for o in got["background_drag"]["options"]] == ["select", "pan"]
    assert [o["shown"] for o in got["selection"]["options"]] == ["Shift adds, Ctrl removes", "Ctrl adds, Shift removes"]
    assert got["pan"]["value"] == "middle_right" and got["pan"]["changed"]
    assert got["wheel"]["value"] == "zoom" and not got["wheel"]["changed"]
    assert "Cmd adds" in keys.page(mac=True)["mouse"][3]["options"][1]["shown"]
    text = page()
    kp = text[text.index("  async function keysPage("):]
    kp = kp[:kp.index("\n  }\n") + 4]
    assert 'edit("mouse", {action: "mouse:" + c.id, choice: c.id, option: sel.value})' in kp
    assert "mouseNavigation(r.mouse); mouseNavHeld = performance.now() + 1000;" in kp
    assert "Mouse navigation" in kp


def test_the_page_follows_the_kept_choices():
    got = run("""
      const seen = [];
      for (const doc of [undefined, {wheel: "pan", pan: "middle_right"}, {selection: "lasso"}, {}]) {
        mouseNavigation(doc); seen.push(mouseNav);
      }
      return seen;""")
    assert got == [PROFILE, {**PROFILE, "wheel": "pan", "pan": "middle_right"}, PROFILE, PROFILE]
    text = page()
    assert "mouseNavigation(CFG.mouse)" in text and "mouseNavigation(s.mouse)" in text


def test_the_app_sets_each_choice_and_every_window_follows(tmp_path):
    """--no-gl: no Host (needs no GL), as the setting doesn't."""
    a = App(tmp_path, None, "--no-gl")
    try:
        assert a.json("/api/config")["mouse"] == PROFILE
        assert a.json("/api/state")["mouse"] == PROFILE
        for choice, option in (("background_drag", "pan"), ("pan", "middle_right"), ("wheel", "pan"),
                               ("selection", "mod_adds")):
            got = a.post("/api/keys", {"op": "mouse", "choice": choice, "option": option})
            assert got["ok"] and got["mouse"][choice] == option
            assert next(c for c in got["keys"]["mouse"] if c["id"] == choice)["changed"]
        changed = {"background_drag": "pan", "pan": "middle_right", "wheel": "pan", "selection": "mod_adds"}
        assert a.json("/api/state")["mouse"] == changed
        refused = a.post("/api/keys", {"op": "mouse", "choice": "wheel", "option": "spin"})
        assert refused["ok"] is False and "zoom or pan" in refused["error"]
        back = a.post("/api/keys", {"op": "mouse", "choice": "wheel", "option": None})
        assert back["ok"] and back["mouse"]["wheel"] == "zoom"
        with open(os.path.join(tmp_path, settings.KEYS), encoding="utf-8") as f:
            assert json.load(f)["mouse"] == {"background_drag": "pan", "pan": "middle_right", "selection": "mod_adds"}
    finally:
        a.close()
    b = App(tmp_path, None, "--no-gl")
    try:
        assert b.json("/api/config")["mouse"] == {**changed, "wheel": "zoom"}
        assert b.post("/api/keys", {"op": "reset_all"})["mouse"] == PROFILE      # Reset all: the mouse's too
    finally:
        b.close()


# --- #260's "Background drag" setting moves into Mouse navigation

def test_a_settings_folder_with_260s_background_drag_migrates(tmp_path):
    folder = str(tmp_path)
    with open(os.path.join(folder, "mouse.json"), "w", encoding="utf-8") as f:
        json.dump({"background_drag": "pan"}, f)
    settings.write_keys(folder, {"changes": {"save": ["Mod+Shift+K"]}})
    settings.migrate_mouse(folder)
    assert not os.path.exists(os.path.join(folder, "mouse.json"))
    kept = settings.read_keys(folder)
    assert kept["mouse"] == {"background_drag": "pan"}
    assert kept["changes"] == {"save": ["Mod+Shift+K"]}            # the key changes stay
    settings.migrate_mouse(folder)                                  # once only: nothing left to do
    assert settings.read_keys(folder)["mouse"] == {"background_drag": "pan"}


def test_a_newer_choice_wins_and_a_damaged_or_default_one_is_dropped(tmp_path):
    folder = str(tmp_path)
    mouse = os.path.join(folder, "mouse.json")
    for old in ('{"background_drag": "select"}', "{not json", '{"background_drag": "zoom"}'):
        with open(mouse, "w", encoding="utf-8") as f:
            f.write(old)
        settings.migrate_mouse(folder)
        assert not os.path.exists(mouse) and settings.read_keys(folder)["mouse"] == {}
    with open(os.path.join(folder, settings.KEYS), "w", encoding="utf-8") as f:
        json.dump({"changes": {}, "mouse": {"background_drag": "pan"}}, f)
    with open(mouse, "w", encoding="utf-8") as f:
        f.write('{"background_drag": "select"}')
    settings.migrate_mouse(folder)
    assert settings.read_keys(folder)["mouse"] == {"background_drag": "pan"}


def test_the_app_migrates_at_start_and_view_has_no_background_drag(tmp_path):
    with open(os.path.join(tmp_path, "mouse.json"), "w", encoding="utf-8") as f:
        json.dump({"background_drag": "pan"}, f)
    a = App(tmp_path, None, "--no-gl")
    try:
        assert a.json("/api/config")["mouse"] == {**PROFILE, "background_drag": "pan"}
        assert not os.path.exists(os.path.join(tmp_path, "mouse.json"))
        view = next(m["items"] for m in a.json("/api/menu?window=main")["menus"] if m["id"] == "view")
        assert not any(i.get("label") == "Background drag" for i in view)
        assert "mouse" not in a.json("/api/settings")
        refused = a.post("/api/settings", {"mouse": {"background_drag": "pan"}})
        assert "mouse" not in refused
    finally:
        a.close()
    assert "background_drag" not in menu.ACTIONS
    assert not any(i.get("label") == "Background drag" for i in menu_of(menu.build("main", CTX), "View"))
    assert "background_drag: async" not in page() and "bgDrag" not in page()


def test_the_page_knows_every_choice_and_option_the_table_has():
    got = run("return MOUSE_OPTIONS;")
    assert got == {c.id: [v for v, _ in c.options] for c in keys.MOUSE_CHOICES}
    assert run("mouseNavigation(undefined); return mouseNav;") == PROFILE == keys.mouse_in_use({})
