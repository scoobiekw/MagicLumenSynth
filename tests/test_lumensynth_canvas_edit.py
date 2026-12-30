"""Moving and resizing viewports in the Outputs window's All outputs (#466, #974, docs/adr/0011): one
Viewport Out per edit. Dragging a viewport's side or corner, or its inside to move all of it, sends
`map_points` "which": "from" for that Mapping and surface, one in flight, the latest position, inside one
`map_gesture`, so a drag is one undo step; the arrows nudge the picked one (`map_transform` "from",
canvas px, Shift more, Alt less, as mapping.NUDGE). A locked Mapping's regions don't start a drag or a
nudge, and a region of any number of points drags as a polygon.

The page's canvasEdit runs under Node (skipped where there is none) on the state a running app gives
for the bundled two-projector patch; what it sends is then sent to it and its state read back. The
host's side (a drag is one undo step on its Mapping alone) is in test_lumensynth_mapping.py, the
shapes and the snapping in test_lumensynth_viewport_page.py, and the page in
test_lumensynth_outputs_window.py."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import instance  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_canvas_list import run_js  # noqa: E402
from test_lumensynth_canvas_list import send  # noqa: E402
from test_lumensynth_canvas_view import PATCH  # noqa: E402

SETTLE = """const settle = () => new Promise(r => setTimeout(r, 20));
const down = (scene, p, reach) => {          // a press at p, as the window takes it (allDown)
  const on = canvasPart(scene, p, reach);
  if (on) canvasEdit.take(on.region, on.part, p, scene);
  return on;
};
"""


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    needs_gl()
    a = App(tmp_path_factory.mktemp("canvas_edit"), None, "--patch", PATCH)
    yield a
    a.close()


def regions(state):
    return {m: instance(state, m)["mapping"]["mapping"]["surfaces"][0]["from"] for m in ("left", "right")}


def edits(calls):
    """The edits sent, each checked to be a hand's (so the host refuses what is locked) and without saying so."""
    assert all(path == "/api/edit" for path, _ in calls), calls
    sent = [dict(e) for _, body in calls for e in body["edits"]]
    assert all(e.pop("hand", None) is True for e in sent), calls
    return sent


def put_back(app, start):
    """The two Mappings' regions as they were (whatever a test left)."""
    app.post("/api/edit", {"edits": [{"op": "lock", "id": m, "locked": False} for m in ("left", "right")]})
    app.post("/api/edit", {"edits": [{"op": "map_points", "id": m, "surface": "surface1", "which": "from",
                                      "points": [[n, *p] for n, p in enumerate(start[m], 1)]} for m in start]})


def test_dragging_the_right_mappings_corner_is_one_gesture_on_it_alone_and_an_undo_puts_it_back(app):
    state = app.json("/api/state")
    start = regions(state)
    try:
        calls = run_js(app, SETTLE + """
          const scene = canvasScene(STATE, null);
          const hit = down(scene, [0.995, 0.005], 20);          // right's top-right corner
          canvasEdit.move([0.97, 0.02]); canvasEdit.move([0.95, 0.03]);    // one in flight: the latest waits
          canvasEdit.move([0.9, 0.05]);
          await settle();
          canvasEdit.up();
          canvasEdit.step("map_undo", "right");                            // pressed before the end is sent: it waits
          await settle();
          return {hit: hit && [hit.region.mapping, hit.region.surface, hit.part], calls, last: canvasEdit.last()};""", state)
        assert calls["hit"] == ["right", "surface1", [1, -1]] and calls["last"] == "right"
        sent = edits(calls["calls"])
        assert sent[0] == {"op": "map_gesture", "id": "right", "gesture": "start"}
        assert sent[-2:] == [{"op": "map_gesture", "id": "right", "gesture": "end"}, {"op": "map_undo", "id": "right"}]
        moves = sent[1:-2]
        assert [e["op"] for e in moves] == ["map_points", "map_points"]          # the first, then the latest
        for e in moves:
            assert (e["id"], e["surface"], e["which"]) == ("right", "surface1", "from")
            assert [p[0] for p in e["points"]] == [1, 2, 3, 4]
        send(app, calls["calls"][:-1])
        after, (x0, _), (_, y1) = regions(app.json("/api/state")), start["right"][0], start["right"][2]
        assert after["left"] == start["left"]
        assert after["right"] == [pytest.approx(p, abs=1 / 1080) for p in           # on whole canvas px
                                  ([x0, 0.045], [0.905, 0.045], [0.905, y1], [x0, y1])]     # the far sides stayed
        app.post("/api/edit", calls["calls"][-1][1])                                         # the drag: one step
        assert regions(app.json("/api/state")) == start
    finally:
        put_back(app, start)


def test_a_click_without_a_move_sends_no_edit(app):
    state = app.json("/api/state")
    got = run_js(app, SETTLE + """
      const scene = canvasScene(STATE, null);
      const hit = down(scene, [0.8, 0.5], 20); canvasEdit.up(); await settle();
      return {hit: hit && hit.region.mapping, calls, last: canvasEdit.last(), ahead: canvasEdit.ahead(STATE)};""", state)
    assert got == {"hit": "right", "calls": [], "last": None, "ahead": None}


def test_a_drag_is_shown_ahead_of_the_host_until_it_has_it(app):
    state = app.json("/api/state")
    got = run_js(app, SETTLE + """
      const scene = canvasScene(STATE, null), out = [], own = () => { const a = canvasEdit.ahead(STATE); return a && a.points[0].map(v => +v.toFixed(3)); };
      down(scene, [0.1, 0.5], 20); canvasEdit.move([0.12, 0.45]); out.push(own());
      canvasEdit.up(); await settle(); out.push(own());                    // this state was asked for before
      const s = STATE.instances.find(i => i.id === "left").mapping.mapping.surfaces[0];
      s.from = s.from.map(([x, y]) => [x + 0.02, y - 0.05]); out.push(own());
      return out;""", state)
    x, y = regions(state)["left"][0]
    there = [1, pytest.approx(x + 0.02, abs=1e-3), pytest.approx(y - 0.05, abs=1e-3)]
    assert got == [there, there, None]


def test_dragging_a_regions_inside_moves_all_its_corners(app):
    state = app.json("/api/state")
    start = regions(state)
    try:
        calls = run_js(app, SETTLE + """
          const scene = canvasScene(STATE, null);
          down(scene, [0.1, 0.5], 20);           // inside left only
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
          const target = scene.regions.find(r => r.current);
          canvasEdit.nudge(target, [1, 0], {step}); await settle();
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
          const corner = down(scene, [0.995, 0.005], 20);   // right's alone
          canvasEdit.move([0.9, 0.1]); await settle(); canvasEdit.up(); await settle();
          canvasEdit.nudge(scene.regions.find(r => r.current), [1, 0], 1); await settle();
          return {corner, calls};""", state)
        assert got == {"corner": None, "calls": []}
        assert regions(app.json("/api/state")) == start
    finally:
        put_back(app, start)


def test_a_region_of_any_number_of_points_drags_by_its_box_and_its_inside(app):
    state = app.json("/api/state")
    instance(state, "right")["mapping"]["mapping"]["surfaces"][0]["from"] = [
        [0.5, 0], [1, 0.5], [0.5, 1], [0.4, 0.5], [0.45, 0.4]]                     # five points
    got = run_js(app, SETTLE + """
      const scene = canvasScene(STATE, "right"), out = {}, at = () => canvasEdit.ahead(STATE).points.map(p => p.map(v => +v.toFixed(6)));
      down(scene, [0.45, 0.75], 4); canvasEdit.move([0.75, 0.75]); out.half = at();        // its left side
      await settle(); canvasEdit.up(); await settle();
      down(scene, [0.7, 0.5], 4); canvasEdit.move([0.71, 0.5]); out.all = at();
      await settle(); canvasEdit.up(); await settle();
      return out;""", state)
    assert got["half"] == [[1, 0.75, 0], [2, 1, 0.5], [3, 0.75, 1], [4, 0.7, 0.5], [5, 0.725, 0.4]]
    assert got["all"] == [[1, 0.51, 0], [2, 1.01, 0.5], [3, 0.51, 1], [4, 0.41, 0.5], [5, 0.46, 0.4]]


def test_a_press_inside_the_region_on_top_near_a_corner_under_it_moves_the_one_on_top(app):
    state = app.json("/api/state")
    got = run_js(app, SETTLE + """
      const scene = canvasScene(STATE, "right");                        // right on top, over left's corner
      const hit = down(scene, [0.635, 0.02], 8); canvasEdit.move([0.62, 0.02]);
      await settle(); canvasEdit.up(); await settle();
      return {hit: hit.region.mapping, part: hit.part, moved: calls.flatMap(([, b]) => b.edits).filter(e => e.op === "map_points")
                                           .map(e => [e.id, e.points.map(p => p[0])])};""", state)
    assert got == {"hit": "right", "part": [0, 0], "moved": [["right", [1, 2, 3, 4]]]}


def test_mid_drag_undo_does_nothing_and_the_next_drag_starts_after_the_last_ones_end(app):
    state = app.json("/api/state")
    got = run_js(app, SETTLE + """
      const scene = canvasScene(STATE, null), r = 20;
      down(scene, [0.8, 0.5], r); canvasEdit.move([0.81, 0.5]); await settle();
      canvasEdit.step("map_undo", "right");
      canvasEdit.up();                                                  // its end goes out now...
      down(scene, [0.8, 0.5], r); canvasEdit.move([0.82, 0.5]);   // ...and this waits for it
      await settle(); canvasEdit.up(); await settle();
      return {ops: calls.map(([, b]) => b.edits.map(e => e.gesture || e.op))};""", state)
    assert got["ops"] == [["start", "map_points"], ["end"], ["start", "map_points"], ["end"]]


def test_an_arrow_with_nothing_to_nudge_isnt_taken(app):
    state = app.json("/api/state")
    got = run_js(app, "return {none: canvasEdit.nudge(canvasScene(STATE, null).regions.find(r => r.current), [1, 0], 1), calls};", state)
    assert got == {"none": False, "calls": []}


def test_editing_acts_only_on_the_picked_pictures_drawn_regions(app):
    state = app.json("/api/state")
    for w in state["graph"]["wires"]:                                   # right takes Source A, left Fringes
        if w["to"] == ["right", "picture1"]:
            w["from"] = ["source_a", "picture"]
    got = run_js(app, SETTLE + """
      const r = 20, on = pick => canvasScene(STATE, "right", null, pick);
      const off = down(on("fringes"), [0.9, 0.5], r); canvasEdit.up();
      const corner = down(on("fringes"), [0.995, 0.005], r); canvasEdit.up();
      const nudge = canvasEdit.nudge(on("fringes").regions.find(r => r.current), [1, 0], 1);
      const shown = down(on("source_a"), [0.9, 0.5], r); canvasEdit.up();
      await settle();
      return {off, corner, nudge, shown: shown && shown.region.mapping, calls};""", state)
    assert got == {"off": None, "corner": None, "nudge": False, "shown": "right", "calls": []}


def test_handles_are_drawn_on_the_picked_unlocked_viewports_corners_and_edges(app):
    state = app.json("/api/state")
    svg = run_js(app, "return canvasSvg(canvasScene(STATE, 'right'), 300, 108);", state)
    assert svg.count('class="vhandle"') == 8 and 'data-corner="2"' in svg and 'data-edge="4"' in svg
    surfaces = instance(state, "right")["mapping"]["mapping"]["surfaces"]
    surfaces.append({**surfaces[0], "id": "surface2"})                  # two of its own: only the current one's
    svg = run_js(app, "return canvasSvg(canvasScene(STATE, 'right', null, null, 'surface2'), 300, 108);", state)
    assert svg.count('class="vhandle"') == svg.count('class="vhandle" data-mapping="right" data-surface="surface2"') == 8
    instance(state, "right")["mapping"]["locked"] = True
    svg = run_js(app, "return canvasSvg(canvasScene(STATE, 'right'), 300, 108);", state)
    assert 'class="vhandle"' not in svg
