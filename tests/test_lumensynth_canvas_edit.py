"""Editing input regions on the Canvas view (#466, #290's stage 1, docs/adr/0011): one Mapping per
edit. Dragging a region's corner, or its inside to move all its corners, sends `map_points`
"which": "from" for that Mapping and surface, one in flight, the latest position, inside one
`map_gesture`, so a drag is one undo step; the arrows nudge the selected region (`map_transform`
"from", canvas px, Shift more, Alt less, as mapping.NUDGE); Ctrl+Z / Ctrl+Y undo and redo the last
Mapping the canvas view edited. A locked Mapping's regions don't start a drag or a nudge, and a
region of any number of points drags as a polygon. The keys are the Canvas Scope's Actions.

The page's canvasEdit, canvasCorner and canvasTarget run under Node (skipped where there is none)
on the state a running app gives for the bundled two-projector patch; what they send is then sent
to it and its state read back. The host's side (a drag is one undo step on its Mapping alone) is
in test_lumensynth_mapping.py.""" 
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from key_dispatch import page  # noqa: E402
from key_dispatch import ran  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import mapping  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import instance  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_canvas_list import run_js  # noqa: E402
from test_lumensynth_canvas_list import send  # noqa: E402
from test_lumensynth_canvas_view import PATCH  # noqa: E402

SETTLE = "const settle = () => new Promise(r => setTimeout(r, 20));\n"


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    needs_gl()
    a = App(tmp_path_factory.mktemp("canvas_edit"), None, "--patch", PATCH)
    yield a
    a.close()


def regions(state):
    return {m: instance(state, m)["mapping"]["mapping"]["surfaces"][0]["from"] for m in ("left", "right")}


def edits(calls):
    assert all(path == "/api/edit" for path, _ in calls), calls
    return [e for _, body in calls for e in body["edits"]]


def put_back(app, start):
    """The two Mappings' regions as they were (whatever a test left)."""
    app.post("/api/edit", {"edits": [{"op": "lock", "id": m, "locked": False} for m in ("left", "right")]})
    app.post("/api/edit", {"edits": [{"op": "map_points", "id": m, "surface": "surface1", "which": "from",
                                      "points": [[n, *p] for n, p in enumerate(start[m], 1)]} for m in start]})


def test_dragging_the_right_mappings_corner_is_one_gesture_on_it_alone_and_ctrl_z_puts_it_back(app):
    state = app.json("/api/state")
    start = regions(state)
    try:
        calls = run_js(app, SETTLE + """
          const scene = canvasScene(STATE, null), r = [0.01, 0.01];
          const hit = canvasEdit.down(scene, [0.995, 0.005], r);          // right's top-right corner
          canvasEdit.move([0.97, 0.02]); canvasEdit.move([0.95, 0.03]);    // one in flight: the latest waits
          canvasEdit.move([0.9, 0.05]);
          await settle();
          canvasEdit.up();
          await settle();
          return {hit: hit && [hit.mapping, hit.surface], calls, last: canvasEdit.last()};""", state)
        assert calls["hit"] == ["right", "surface1"] and calls["last"] == "right"
        sent = edits(calls["calls"])
        assert sent[0] == {"op": "map_gesture", "id": "right", "gesture": "start"}
        assert sent[-1] == {"op": "map_gesture", "id": "right", "gesture": "end"}
        moves = sent[1:-1]
        assert [e["op"] for e in moves] == ["map_points", "map_points"]          # the first, then the latest
        for e in moves:
            assert (e["id"], e["surface"], e["which"]) == ("right", "surface1", "from")
            assert [p[0] for p in e["points"]] == [2]                           # that corner only
        assert moves[-1]["points"][0][1:] == pytest.approx([1 - 0.095, 0.045])
        send(app, calls["calls"])
        after = regions(app.json("/api/state"))
        assert after["left"] == start["left"]
        assert after["right"][1] == pytest.approx([0.905, 0.045])
        assert [after["right"][i] for i in (0, 2, 3)] == [start["right"][i] for i in (0, 2, 3)]
        undo = run_js(app, SETTLE + """
          const scene = canvasScene(STATE, "right");
          canvasEdit.down(scene, [0.905, 0.045], [0.01, 0.01]); canvasEdit.move([0.9, 0.05]);   // where it is now
          await settle(); canvasEdit.up(); await settle();
          calls.length = 0;
          const ran = canvasEdit.undo();
          await settle();
          return {ran: ran !== false, calls};""", app.json("/api/state"))
        assert undo["ran"] is True
        assert edits(undo["calls"]) == [{"op": "map_undo", "id": "right"}]
        app.post("/api/edit", {"edits": [{"op": "map_undo", "id": "right"}]})        # the drag: one step
        assert regions(app.json("/api/state")) == start
        redo = run_js(app, SETTLE + """
          const scene = canvasScene(STATE, "right");
          canvasEdit.nudge(scene, STATE, [1, 0], 1); await settle();
          calls.length = 0; canvasEdit.redo(); await settle(); return calls;""", app.json("/api/state"))
        assert edits(redo) == [{"op": "map_redo", "id": "right"}]
    finally:
        put_back(app, start)


def test_a_click_without_a_move_sends_no_edit_and_undo_before_any_edit_isnt_taken(app):
    state = app.json("/api/state")
    got = run_js(app, SETTLE + """
      const scene = canvasScene(STATE, null);
      const hit = canvasEdit.down(scene, [0.8, 0.5], [0.01, 0.01]); canvasEdit.up(); await settle();
      return {hit: hit && hit.mapping, calls, undo: canvasEdit.undo(), redo: canvasEdit.redo()};""", state)
    assert got == {"hit": "right", "calls": [], "undo": False, "redo": False}


def test_dragging_a_regions_inside_moves_all_its_corners(app):
    state = app.json("/api/state")
    start = regions(state)
    try:
        calls = run_js(app, SETTLE + """
          const scene = canvasScene(STATE, null);
          canvasEdit.down(scene, [0.1, 0.5], [0.01, 0.01]);           // inside left only
          canvasEdit.move([0.12, 0.45]); await settle(); canvasEdit.up(); await settle();
          return calls;""", state)
        moves = [e for e in edits(calls) if e["op"] == "map_points"]
        assert [(e["id"], e["which"], [p[0] for p in e["points"]]) for e in moves] == [("left", "from", [1, 2, 3, 4])]
        send(app, calls)
        after = regions(app.json("/api/state"))
        assert after["left"] == [pytest.approx([x + 0.02, y - 0.05]) for x, y in start["left"]]
        assert after["right"] == start["right"]
    finally:
        put_back(app, start)


def test_an_arrow_nudges_the_selected_region_in_canvas_px(app):
    start = regions(app.json("/api/state"))
    app.post("/api/edit", {"edits": [{"op": "map_select", "id": "right", "surface": "surface1", "points": []}]})
    app.post("/api/select", {"instance": "right", "show": False})
    state = app.json("/api/state")
    step = app.json("/api/config")["mapping"]["nudge"]["shift"]
    try:
        got = run_js(app, SETTLE + f"""
          const scene = canvasScene(STATE, mappingList.follow(STATE));
          const target = canvasTarget(scene, STATE);
          canvasEdit.nudge(scene, STATE, [1, 0], {step}); await settle();
          return {{target: [target.mapping, target.surface], calls, last: canvasEdit.last()}};""", state)
        assert got["target"] == ["right", "surface1"] and got["last"] == "right"
        assert edits(got["calls"]) == [{"op": "map_transform", "id": "right", "which": "from",
                                        "points": [["surface1", n] for n in (1, 2, 3, 4)], "move": [step, 0]}]
        send(app, got["calls"])
        width = state["canvas"][0]
        after = regions(app.json("/api/state"))
        assert after["right"] == [pytest.approx([x + step / width, y]) for x, y in start["right"]]
        assert after["left"] == start["left"]
    finally:
        put_back(app, start)


def test_a_locked_mapping_doesnt_drag_or_nudge(app):
    start = regions(app.json("/api/state"))
    app.post("/api/edit", {"edits": [{"op": "lock", "id": "right", "locked": True}]})
    app.post("/api/select", {"instance": "right", "show": False})
    try:
        state = app.json("/api/state")
        got = run_js(app, SETTLE + """
          const scene = canvasScene(STATE, mappingList.follow(STATE));
          const corner = canvasEdit.down(scene, [0.995, 0.005], [0.01, 0.01]);   // right's alone
          canvasEdit.move([0.9, 0.1]); await settle(); canvasEdit.up(); await settle();
          canvasEdit.nudge(scene, STATE, [1, 0], 1); await settle();
          return {corner, calls};""", state)
        assert got == {"corner": None, "calls": []}
        assert regions(app.json("/api/state")) == start
    finally:
        put_back(app, start)


def test_a_region_of_any_number_of_points_drags_by_its_corner_and_its_inside(app):
    state = app.json("/api/state")
    instance(state, "right")["mapping"]["mapping"]["surfaces"][0]["from"] = [
        [0.5, 0], [1, 0.5], [0.5, 1], [0.4, 0.5], [0.45, 0.4]]                     # five points
    got = run_js(app, SETTLE + """
      const scene = canvasScene(STATE, "right"), out = {};
      const c = canvasCorner(scene, [0.448, 0.402], [0.01, 0.01]);
      out.corner = c && [c.region.mapping, c.n];
      canvasEdit.down(scene, [0.448, 0.402], [0.01, 0.01]); canvasEdit.move([0.46, 0.41]);
      await settle(); canvasEdit.up(); await settle();
      out.one = edits().filter(e => e.op === "map_points").map(e => e.points.map(p => p[0]));
      calls.length = 0;
      canvasEdit.down(scene, [0.7, 0.5], [0.01, 0.01]); canvasEdit.move([0.71, 0.5]);
      await settle(); canvasEdit.up(); await settle();
      out.all = edits().filter(e => e.op === "map_points").map(e => e.points.map(p => p[0]));
      return out;
      function edits() { return calls.flatMap(([, b]) => b.edits); }""", state)
    assert got == {"corner": ["right", 5], "one": [[5]], "all": [[1, 2, 3, 4, 5]]}


def test_a_press_inside_the_region_on_top_near_a_corner_under_it_moves_the_one_on_top(app):
    state = app.json("/api/state")
    got = run_js(app, SETTLE + """
      const scene = canvasScene(STATE, "right");                        // right on top, over left's corner
      const hit = canvasEdit.down(scene, [0.635, 0.005], [0.01, 0.01]); canvasEdit.move([0.62, 0.02]);
      await settle(); canvasEdit.up(); await settle();
      return {hit: hit.mapping, moved: calls.flatMap(([, b]) => b.edits).filter(e => e.op === "map_points")
                                           .map(e => [e.id, e.points.map(p => p[0])])};""", state)
    assert got == {"hit": "right", "moved": [["right", [1, 2, 3, 4]]]}


def test_mid_drag_undo_does_nothing_and_the_next_drag_starts_after_the_last_ones_end(app):
    state = app.json("/api/state")
    got = run_js(app, SETTLE + """
      const scene = canvasScene(STATE, null), r = [0.01, 0.01];
      canvasEdit.down(scene, [0.8, 0.5], r); canvasEdit.move([0.81, 0.5]); await settle();
      const mid = canvasEdit.undo();
      canvasEdit.up();                                                  // its end goes out now...
      canvasEdit.down(scene, [0.8, 0.5], r); canvasEdit.move([0.82, 0.5]);   // ...and this waits for it
      await settle(); canvasEdit.up(); await settle();
      return {mid: mid === undefined, ops: calls.map(([, b]) => b.edits.map(e => e.gesture || e.op))};""", state)
    assert got["mid"]
    assert got["ops"] == [["start", "map_points"], ["end"], ["start", "map_points"], ["end"]]


def test_an_arrow_with_nothing_to_nudge_isnt_taken(app):
    state = app.json("/api/state")
    got = run_js(app, "return {none: canvasEdit.nudge(canvasScene(STATE, null), STATE, [1, 0], 1), calls};", state)
    assert got == {"none": False, "calls": []}


def test_editing_acts_only_on_the_picked_pictures_drawn_regions(app):
    state = app.json("/api/state")
    for w in state["graph"]["wires"]:                                   # right takes Source A, left Fringes
        if w["to"] == ["right", "picture1"]:
            w["from"] = ["source_a", "picture"]
    got = run_js(app, SETTLE + """
      const r = [0.01, 0.01], on = pick => canvasScene(STATE, "right", null, pick);
      const off = canvasEdit.down(on("fringes"), [0.9, 0.5], r); canvasEdit.up();
      const corner = canvasEdit.down(on("fringes"), [0.995, 0.005], r); canvasEdit.up();
      const nudge = canvasEdit.nudge(on("fringes"), STATE, [1, 0], 1);
      const shown = canvasEdit.down(on("source_a"), [0.9, 0.5], r); canvasEdit.up();
      await settle();
      return {off, corner, nudge, shown: shown && shown.mapping, calls};""", state)
    assert got == {"off": None, "corner": None, "nudge": False, "shown": "right", "calls": []}


def test_handles_are_drawn_on_the_selected_unlocked_regions_corners(app):
    state = app.json("/api/state")
    svg = run_js(app, "return canvasSvg(canvasScene(STATE, 'right'), 300, 108);", state)
    assert svg.count('class="handle"') == 4 and 'data-corner="2"' in svg
    instance(state, "right")["mapping"]["locked"] = True
    svg = run_js(app, "return canvasSvg(canvasScene(STATE, 'right'), 300, 108);", state)
    assert 'class="handle"' not in svg


# --- the keys: the Canvas Scope's Actions, through keyBindings

CANVAS = {"canvas_undo": ("Mod+Z",), "canvas_redo": ("Mod+Y", "Mod+Shift+Z"),
          **{f"canvas_nudge_{way}{size}": (mod + key,)
             for size, mod in (("", ""), ("_more", "Shift+"), ("_less", "Alt+"))
             for way, key in (("left", "ArrowLeft"), ("right", "ArrowRight"), ("up", "ArrowUp"), ("down", "ArrowDown"))},
          # its view's (#958; test_lumensynth_canvas_stage.py drives them)
          "canvas_fit": ("F", "Mod+0"), "canvas_zoom_in": ("Mod+Equal", "Mod+Shift+Equal"), "canvas_zoom_out": ("Mod+Minus",)}


def test_the_canvas_scope_holds_the_canvas_views_keys_and_each_has_a_handler():
    assert keys.CANVAS in keys.SCOPES and keys.CANVAS in keys.PANES
    assert {a.id: a.keys for a in keys.ACTIONS if a.scope == keys.CANVAS} == CANVAS
    assert {a.id for a in keys.ACTIONS if a.scope == keys.CANVAS and not a.repeats} == {"canvas_fit"}
    assert mapping.NUDGE.keys() == {"step", "shift", "alt"}
    text = page()
    assert 'keyBindings.pane("canvas",' in text
    for a in keys.ACTIONS:
        if a.scope == keys.CANVAS:
            assert f'keyBindings.on("{a.id}",' in text or (a.id.startswith("canvas_nudge_")
                                                           and "keyBindings.on(`canvas_nudge_${way}${size}`," in text), a.id
    groups = {g["scope"]: g for g in keys.page()["groups"]}
    assert groups["canvas"]["name"] == "Canvas" and len(groups["canvas"]["actions"]) == len(CANVAS)


def in_canvas(key, code, **more):
    return {"e": {"key": key, "code": code, "target": {"pane": "canvas"}, **more}}


def test_the_canvas_keys_win_while_it_has_the_focus():
    assert ran([in_canvas("ArrowLeft", "ArrowLeft"), in_canvas("ArrowUp", "ArrowUp", shiftKey=True),
                in_canvas("ArrowDown", "ArrowDown", altKey=True), in_canvas("ArrowRight", "ArrowRight", repeat=True),
                in_canvas("z", "KeyZ", ctrlKey=True), in_canvas("y", "KeyY", ctrlKey=True),
                in_canvas("s", "KeyS", ctrlKey=True)]) == [
        "canvas_nudge_left", "canvas_nudge_up_more", "canvas_nudge_down_less", "canvas_nudge_right",
        "canvas_undo", "canvas_redo", "save"]


def test_the_canvas_actions_are_described_for_the_keys_page():
    labels = json.dumps([a.label for a in keys.ACTIONS if a.scope == keys.CANVAS])
    assert "Canvas" in labels and "nudge" in labels.lower()
