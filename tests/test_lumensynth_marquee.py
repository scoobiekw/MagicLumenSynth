"""The node graph's background drag (#260): a plain drag on the background draws the selection box,
selecting every box it touches; Shift+drag adds to the selection, Ctrl/Cmd+drag takes out; a click
there selects none. Middle-drag and Alt+drag pan, anywhere in the graph. View > Background drag >
Pan (settings.py's mouse.json, every window's page following state's "mouse") brings back a plain
drag to pan.

The page's own graphDrag, marqueePick, graphHint and backgroundDrag run here under Node (skipped
where there is none); the rest is checked in the page's source, the settings, the menu and the API."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import keys as keys_module  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import settings  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_menu import CTX  # noqa: E402
from test_lumensynth_menu import item  # noqa: E402
from test_lumensynth_menu import menu_of  # noqa: E402


def page():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        return f.read()


def drag_source():
    """The page's graphDrag, graphHint and marqueePick, and its backgroundDrag, as written there."""
    text = page()
    start = text.index("// What a mousedown in the node graph starts (#260)")
    funcs = text[start:text.index("const graphPane = (() => {", start)]
    setting = text[text.index('let bgDrag = "select"'):text.index("window.interfaceReport")]
    return setting + funcs


def run_js(body):
    node = shutil.which("node")
    if not node:
        pytest.skip("no Node.js to run the page's script")
    script = f"{drag_source()}\nconsole.log(JSON.stringify((() => {{ {body} }})()));"
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# a mousedown: {button, shiftKey, ctrlKey, metaKey, altKey}, on the background or on a box
DRAGS = """
const down = (more) => ({button: 0, shiftKey: false, ctrlKey: false, metaKey: false, altKey: false, ...more});
const cases = {plain: down({}), shift: down({shiftKey: true}), ctrl: down({ctrlKey: true}), cmd: down({metaKey: true}),
               alt: down({altKey: true}), middle: down({button: 1}), right: down({button: 2})};
const out = {};
for (const drag of ["select", "pan"])
  for (const [name, e] of Object.entries(cases)) {
    out[`${drag} ${name} background`] = graphDrag(e, true, drag);
    out[`${drag} ${name} box`] = graphDrag(e, false, drag);
  }
return out;
"""


def test_a_background_drag_selects_and_modifiers_add_or_take_out():
    got = run_js(DRAGS)
    assert got["select plain background"] == "select"
    assert got["select shift background"] == "add"
    assert got["select ctrl background"] == "remove"
    assert got["select cmd background"] == "remove"
    assert got["select right background"] is None          # the add menu's
    for start in ("plain", "shift", "ctrl"):                # a box, port or wire keeps its own drag
        assert got[f"select {start} box"] is None


def test_middle_drag_and_alt_drag_pan_anywhere():
    got = run_js(DRAGS)
    for drag in ("select", "pan"):
        for start in ("middle", "alt"):
            assert got[f"{drag} {start} background"] == got[f"{drag} {start} box"] == "pan"


def test_the_setting_brings_back_drag_to_pan():
    got = run_js(DRAGS)
    assert got["pan plain background"] == "pan"
    assert got["pan shift background"] == "add"             # Shift+drag still selects, as before #260
    assert got["pan ctrl background"] == "remove"
    assert got["pan plain box"] is None


def test_the_page_follows_the_kept_setting():
    got = run_js("""
      const seen = [bgDrag];
      for (const doc of [{background_drag: "pan"}, {background_drag: "select"}, undefined, {background_drag: "pan"}, {}]) {
        backgroundDrag(doc); seen.push(bgDrag);
      }
      return seen;""")
    assert got == ["select", "pan", "select", "select", "pan", "select"]


def test_the_box_selects_adds_or_takes_out_what_it_touches():
    got = run_js("""
      const was = new Set(["a", "b"]), hit = ["b", "c"];
      return {select: marqueePick("select", was, hit), add: marqueePick("add", was, hit),
              remove: marqueePick("remove", was, hit), none: marqueePick("select", was, [])};""")
    assert got == {"select": ["b", "c"], "add": ["a", "b", "c"], "remove": ["a"], "none": []}


def test_the_graphs_hint_says_how_to_select_and_pan():
    got = run_js('return {select: graphHint("select"), pan: graphHint("pan")};')
    text, tip = got["select"]
    assert "drag to select" in text and "Alt+drag to pan" in text
    for words in ("Shift+drag adds", "Ctrl+drag takes them out", "middle-drag or Alt+drag pans",
                  "View > Background drag", "move them all"):
        assert words in tip
    text, tip = got["pan"]
    assert "drag to pan" in text and "Shift+drag adds to the selection" in text
    assert "middle-drag or Alt+drag pans" in tip


def test_the_graph_wires_the_drag_up():
    text = page()
    pane = text[text.index("const graphPane = (() => {"):]
    # caught before the box or port under it (capture), so middle and Alt+drag pan over boxes too
    assert re.search(r'view\.addEventListener\("mousedown", e => \{.*?graphDrag\(e, e\.target === svg, bgDrag\).*?'
                     r'if \(how === "pan"\) pan\(e\); else marquee\(e, how\);\s*\}, true\);', pane, re.S)
    # ...which the box, port and wire under it leave alone, and an open menu still closes
    assert "e.stopPropagation(); view.focus" not in pane
    assert pane.count("e.defaultPrevented") >= 3
    assert "if (e.button === 0 && e.ctrlKey) return e.preventDefault();" in pane      # a Mac's Ctrl+drag
    assert "selectBoxes(marqueePick(mode, was, hit))" in pane
    assert 'if (!moved && mode === "select") select(null);' in pane           # a click on the background
    assert "e.shiftKey ? marquee : pan" not in pane
    assert "[hint.textContent, hint.title] = graphHint(bgDrag);" in pane
    # Alt pressed for a drag doesn't then open the menu bar
    assert 'addEventListener("mousedown", () => { altAlone = false; }, true);' in text
    assert "backgroundDrag(CFG.mouse)" in text and "backgroundDrag(s.mouse)" in text
    assert re.search(r'background_drag: async a => \{\s*const r = await done\(await api\("/api/settings", '
                     r'\{mouse: \{background_drag: a\.drag\}\}\)\)', text)


def test_dragging_a_selected_box_moves_the_selection_as_one_edit():
    pane = page()[page().index("  function moveBox(e, b, g) {"):]
    pane = pane[:pane.index("\n  }\n")]
    assert "selected.has(b.id) && selected.size > 1 ? [...selected] : [b.id]" in pane
    assert re.search(r"edit\(ids\.map\(id => \(\{op: \"place\"", pane)       # one edit: one undo step


def test_the_setting_is_kept(tmp_path):
    folder = str(tmp_path)
    assert settings.read_mouse(folder) == settings.DEFAULT_MOUSE == {"background_drag": "select"}
    assert settings.write_mouse(folder, {"background_drag": "pan"}) == {"background_drag": "pan"}
    assert settings.read_mouse(folder) == {"background_drag": "pan"}
    assert settings.check_mouse({}) == {"background_drag": "select"}
    for bad in ({"background_drag": "zoom"}, {"wheel": "zoom"}, None, "pan"):
        with pytest.raises(ValueError):
            settings.check_mouse(bad)
    with open(os.path.join(folder, settings.MOUSE), "w", encoding="utf-8") as f:
        f.write("{not json")
    assert settings.read_mouse(folder) == {"background_drag": "select"}


@pytest.mark.parametrize("window", ["main", "window2"])
def test_view_offers_background_drag_with_the_one_in_use_checked(window):
    drags = item(menu_of(menu.build(window, {**CTX, "background_drag": "pan"}), "View"), "Background drag")
    assert [(i["label"], i["action"], i["args"], i["checked"]) for i in drags["items"]] == [
        ("Select boxes", "background_drag", {"drag": "select"}, False),
        ("Pan", "background_drag", {"drag": "pan"}, True)]
    assert "background_drag" in menu.ACTIONS
    plain = item(menu_of(menu.build(window, CTX), "View"), "Background drag")["items"]
    assert [i["checked"] for i in plain] == [True, False]


def test_the_app_keeps_it_serves_it_and_reads_it_again_at_the_next_start(tmp_path):
    """--no-gl: no Host (needs no GL), as the setting doesn't."""
    a = App(tmp_path, None, "--no-gl")
    try:
        assert a.json("/api/config")["mouse"] == {"background_drag": "select"}
        assert a.json("/api/state")["mouse"] == {"background_drag": "select"}
        got = a.json("/api/settings")
        assert got["mouse"] == {"background_drag": "select"} and got["background_drags"] == ["select", "pan"]
        assert a.post("/api/settings", {"mouse": {"background_drag": "pan"}}) == {
            "ok": True, "mouse": {"background_drag": "pan"}}
        refused = a.post("/api/settings", {"mouse": {"background_drag": "zoom"}})
        assert refused["ok"] is False and "select or pan" in refused["error"]
        assert a.json("/api/state")["mouse"] == {"background_drag": "pan"}     # every window's page follows it
        view = next(m["items"] for m in a.json("/api/menu?window=main")["menus"] if m["id"] == "view")
        drags = next(i for i in view if i.get("label") == "Background drag")["items"]
        assert [i["checked"] for i in drags] == [False, True]
    finally:
        a.close()
    b = App(tmp_path, None, "--no-gl")
    try:
        assert b.json("/api/config")["mouse"] == {"background_drag": "pan"}
    finally:
        b.close()


def test_keyboard_shortcuts_say_how_to_select_and_pan():
    keys = dict(keys_module.MOUSE)
    assert "View > Background drag" in keys["Drag the background"]
    assert "take them out" in keys["Shift+drag / Ctrl+drag"]
    assert "Pan the node graph" in keys["Middle-drag / Alt+drag"]
    assert "one undo step" in keys["Drag a selected box"]
