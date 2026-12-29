"""The node graph's background drag (#260): a plain drag on the background draws the selection box,
selecting every box it touches; Shift+drag adds to the selection, Ctrl/Cmd+drag takes out; a click
there selects none. Middle-drag and Alt+drag pan, anywhere in the graph. Mouse navigation's
Background drag > Pan (#455, File > Settings > Keys; tests/test_lumensynth_mouse_navigation.py, with
its other choices and the migration of #260's own setting) brings back a plain drag to pan.

The page's own graphDrag and marqueePick run here under Node (skipped where there is none), with
the LumenSynth Profile's Mouse navigation; the rest is checked in the page's source."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import page_source  # noqa: E402


def page():
    return page_source.page_text()


def run_js(body):
    code = page_code("selectMode", "graphDrag", "marqueePick")
    return node(f"{code}\nconsole.log(JSON.stringify((() => {{ {body} }})()));")


# a mousedown: {button, shiftKey, ctrlKey, metaKey, altKey}, on the background or on a box
DRAGS = """
const down = (more) => ({button: 0, shiftKey: false, ctrlKey: false, metaKey: false, altKey: false, ...more});
const cases = {plain: down({}), shift: down({shiftKey: true}), ctrl: down({ctrlKey: true}), cmd: down({metaKey: true}),
               alt: down({altKey: true}), middle: down({button: 1}), right: down({button: 2})};
const out = {};
for (const drag of ["select", "pan"])
  for (const [name, e] of Object.entries(cases)) {
    const nav = {background_drag: drag, pan: "middle_alt", wheel: "zoom", selection: "shift_adds"};
    out[`${drag} ${name} background`] = graphDrag(e, true, nav);
    out[`${drag} ${name} box`] = graphDrag(e, false, nav);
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


def test_the_box_selects_adds_or_takes_out_what_it_touches():
    got = run_js("""
      const was = new Set(["a", "b"]), hit = ["b", "c"];
      return {select: marqueePick("select", was, hit), add: marqueePick("add", was, hit),
              remove: marqueePick("remove", was, hit), none: marqueePick("select", was, [])};""")
    assert got == {"select": ["b", "c"], "add": ["a", "b", "c"], "remove": ["a"], "none": []}


def test_the_graph_wires_the_drag_up():
    text = page()
    pane = text[text.index("const graphPane = (() => {"):]
    # caught before the box or port under it (capture), so middle and Alt+drag pan over boxes too
    assert re.search(r'view\.addEventListener\("mousedown", e => \{.*?graphDrag\(e, e\.target === svg, mouseNav\).*?'
                     r'if \(how === "pan"\) pan\(e\); else marquee\(e, how\);\s*\}, true\);', pane, re.S)
    # ...which the box, port and wire under it leave alone, and an open menu still closes
    assert "e.stopPropagation(); view.focus" not in pane
    assert pane.count("e.defaultPrevented") >= 3
    assert "if (e.button === 0 && e.ctrlKey) return e.preventDefault();" in pane      # a Mac's Ctrl+drag
    assert "selectBoxes(marqueePick(mode, was, hit))" in pane
    assert "if (moved) chooseBoxes([...selected]);" in pane                   # one box alone: Parameters shows it
    assert 'else if (mode === "select") chooseNone();' in pane                # a click on the background
    assert "e.shiftKey ? marquee : pan" not in pane
    assert "[hint.textContent, hint.title] = graphHint(mouseNav);" in pane
    # Alt pressed for a drag doesn't then open the menu bar
    assert 'addEventListener("mousedown", () => { altAlone = false; }, true);' in text


def test_dragging_a_selected_box_moves_the_selection_as_one_edit():
    pane = page()[page().index("  function moveBox(e, b, g) {"):]
    pane = pane[:pane.index("\n  }\n")]
    assert "selected.has(b.id) && selected.size > 1 ? [...selected] : [b.id]" in pane
    assert re.search(r"edit\(ids\.map\(id => \(\{op: \"place\"", pane)       # one edit: one undo step