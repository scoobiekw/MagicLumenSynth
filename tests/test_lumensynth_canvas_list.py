"""The Output list's controls for All outputs (#465, #974, #290's stage 1, docs/adr/0011): each row's
colour swatch (the palette, sending the `colour` edit), Solo and Hide (the page's view state: not
saved, not undoable, gone after a reload; a hidden Mapping is neither drawn nor counted in the
shading, its output untouched), Lock (the `lock` edit: saved, so it survives a reload; a locked
Mapping's regions can't be picked on the canvas, and show a lock) and the Edit, Test card and
Blackout toggles of the Mapping's own parameters.

The page's mappingList, canvasScene, canvasHit, canvasSvg and canvasOverlapUrl run under Node
(skipped where there is none) on the state a running app gives for the bundled two-projector
patch; what they ask of the host is then sent to it, and its state read back (a reload)."""
import io
import json
import os
import shutil
import subprocess
import sys

import numpy as np
import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import instance  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_canvas_view import PATCH  # noqa: E402
from test_lumensynth_canvas_view import canvas_source  # noqa: E402


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    needs_gl()
    a = App(tmp_path_factory.mktemp("canvas_list"), None, "--patch", PATCH)
    yield a
    a.close()


def run_js(app, body, state):
    """`body` run on the page's canvas code with STATE and the app's CFG: a fresh page each time
    (a reload), its asks of the host in `calls`."""
    node = shutil.which("node")
    if not node:
        pytest.skip("no Node.js to run the page's script")
    script = (f"const STATE = {json.dumps(state)};\nconst CFG = {json.dumps(app.json('/api/config'))};\n"
              "const calls = []; const api = async (path, body) => { calls.push([path, body]); return {ok: true}; };\n"
              "const selectBox = what => api('/api/select', what);\n"
              f"{canvas_source()}\n"
              f"(async () => {{ const out = await (async () => {{ {body} }})(); console.log(JSON.stringify(out)); }})();")
    done = subprocess.run([node, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def send(app, calls):
    for path, body in calls:
        assert app.post(path, body)["ok"], (path, body)


def drawn(app, body, state):
    """What the canvas draws after `body`: {mappings: drawn regions' Mappings, hidden, url, rows}."""
    return run_js(app, body + """
      const scene = canvasScene(STATE, mappingList.follow(STATE), mappingList.drawn(STATE));
      return {mappings: scene.regions.map(r => r.mapping).sort(), hidden: scene.hidden,
              url: canvasOverlapUrl(scene), rows: mappingList.rows(STATE), calls};""", state)


def test_the_palette_picks_a_colour_and_the_outline_takes_it(app):
    state = app.json("/api/state")
    palette = app.json("/api/config")["mapping"]["palette"]
    was = instance(state, "right")["mapping"]["colour"]
    pick = next(c for c in palette if c not in {was, instance(state, "left")["mapping"]["colour"]})
    calls = run_js(app, f"await mappingList.setColour('right', {json.dumps(pick)}); return calls;", state)
    assert calls == [["/api/edit", {"edits": [{"op": "color", "id": "right", "color": pick}], "outputs": True}]]
    send(app, calls)
    try:
        state = app.json("/api/state")
        svg = run_js(app, "return canvasSvg(canvasScene(STATE, null), 300, 108);", state)
        assert 'data-mapping="right"' in svg and f'stroke="{pick}"' in svg
        rows = run_js(app, "return mappingList.rows(STATE);", state)
        assert next(r for r in rows if r["id"] == "right")["colour"] == pick
    finally:
        app.post("/api/edit", {"edits": [{"op": "colour", "id": "right", "colour": was}]})


def test_solo_and_hide_change_what_is_drawn_and_shaded_and_are_gone_after_a_reload(app):
    state = app.json("/api/state")
    both = drawn(app, "", state)
    assert both["mappings"] == ["left", "right"] and both["hidden"] == [] and "hide=" not in both["url"]
    hid = drawn(app, "mappingList.hide('right');", state)
    assert hid["mappings"] == ["left"] and hid["hidden"] == ["right"]
    assert hid["url"] != both["url"] and "&hide=right" in hid["url"]
    assert {r["id"]: r["hidden"] for r in hid["rows"]} == {"left": False, "right": True}
    assert hid["calls"] == []                                       # the page's own: nothing sent
    shown = drawn(app, "mappingList.hide('right'); mappingList.hide('right');", state)
    assert shown["mappings"] == ["left", "right"]                   # a second click shows it again
    solo = drawn(app, "mappingList.solo('right');", state)
    assert solo["mappings"] == ["right"] and solo["hidden"] == ["left"] and solo["calls"] == []
    assert {r["id"]: r["solo"] for r in solo["rows"]} == {"left": False, "right": True}
    other = drawn(app, "mappingList.solo('right'); mappingList.solo('left');", state)
    assert other["mappings"] == ["left"]                            # one solo at a time
    off = drawn(app, "mappingList.solo('right'); mappingList.solo('right');", state)
    assert off["mappings"] == ["left", "right"]
    for url, most in ((both["url"], 2), (hid["url"], 1)):           # the hidden one isn't counted
        body, _ = app.get(url)
        assert int(np.asarray(Image.open(io.BytesIO(body))).max()) // 64 == most
    after = app.json("/api/state")
    assert instance(after, "right")["mapping"] == instance(state, "right")["mapping"]   # nothing kept by the host
    reloaded = drawn(app, "", after)                                # a new page: none hidden, none solo
    assert reloaded["mappings"] == ["left", "right"]
    assert all(not r["solo"] and not r["hidden"] for r in reloaded["rows"])


def test_lock_survives_a_reload_and_a_locked_region_cant_be_picked_and_shows_a_lock(app):
    state = app.json("/api/state")
    calls = run_js(app, "await mappingList.lock('left', true); return calls;", state)
    assert calls == [["/api/edit", {"edits": [{"op": "lock", "id": "left", "locked": True}], "outputs": True}]]
    send(app, calls)
    try:
        state = app.json("/api/state")                              # a reload
        assert instance(state, "left")["mapping"]["locked"] is True
        got = run_js(app, """
          const scene = canvasScene(STATE, null);
          const at = p => { const r = canvasHit(scene, p); return r && r.mapping; };
          return {rows: mappingList.rows(STATE), only_left: at([0.1, 0.5]), both: at([0.5, 0.5]),
                  svg: canvasSvg(scene, 300, 108)};""", state)
        assert {r["id"]: r["locked"] for r in got["rows"]} == {"left": True, "right": False}
        assert got["only_left"] is None                             # can't be picked on the canvas
        assert got["both"] == "right"                               # the unlocked one under it can
        assert 'class="region locked" data-mapping="left"' in got["svg"]
        assert "🔒 Left projector" in got["svg"] and "🔒 Right" not in got["svg"]
        calls = run_js(app, "await mappingList.lock('left', false); return calls;", state)
        send(app, calls)
        assert instance(app.json("/api/state"), "left")["mapping"]["locked"] is False
    finally:
        app.post("/api/edit", {"edits": [{"op": "lock", "id": "left", "locked": False}]})


@pytest.mark.parametrize("param", ["edit", "test_card", "blackout"])
def test_the_edit_test_card_and_blackout_toggles_flip_their_parameters(app, param):
    def value(s):
        return bool(next(p for p in instance(s, "right")["params"] if p["id"] == param)["value"])
    state = app.json("/api/state")
    assert value(state) is False
    row = next(r for r in run_js(app, "return mappingList.rows(STATE);", state) if r["id"] == "right")
    assert row[param] is False
    calls = run_js(app, f"await mappingList.flip(STATE, 'right', '{param}'); return calls;", state)
    send(app, calls)
    try:
        state = app.json("/api/state")
        assert value(state) is True
        assert value(state) != bool(next(p for p in instance(state, "left")["params"] if p["id"] == param)["value"])
        row = next(r for r in run_js(app, "return mappingList.rows(STATE);", state) if r["id"] == "right")
        assert row[param] is True
        send(app, run_js(app, f"await mappingList.flip(STATE, 'right', '{param}'); return calls;", state))
        assert value(app.json("/api/state")) is False
    finally:
        app.post("/api/control", {"address": f"/lumensynth/right/{param}", "args": [0]})


def test_hiding_every_mapping_keeps_the_picture_and_solo_wins_over_hide(app):
    state = app.json("/api/state")
    got = run_js(app, """
      mappingList.hide("left"); mappingList.hide("right");
      const none = canvasScene(STATE, null, mappingList.drawn(STATE));
      mappingList.solo("right");
      const solo = mappingList.drawn(STATE);
      return {picture: none.picture, regions: none.regions.length, hidden: none.hidden, solo};""", state)
    assert got == {"picture": "fringes", "regions": 0, "hidden": ["left", "right"], "solo": ["right"]}


def test_a_removed_mappings_solo_and_hide_are_forgotten(app):
    state = app.json("/api/state")
    gone = {**state, "instances": [i for i in state["instances"] if i["id"] != "right"]}
    got = run_js(app, f"""
      mappingList.hide("right"); mappingList.solo("right");
      mappingList.drawn({json.dumps(gone)});          // the patch without it
      return mappingList.drawn(STATE);""", state)       # one given its id again: drawn
    assert got == ["left", "right"]


def test_two_quick_presses_of_a_toggle_switch_it_on_and_off_again(app):
    state = app.json("/api/state")
    calls = run_js(app, "await mappingList.flip(STATE, 'right', 'blackout'); await mappingList.flip(STATE, 'right', 'blackout'); return calls;",
                   state)
    assert [c[1]["args"] for c in calls] == [[1], [0]]
