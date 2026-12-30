"""The Canvas view (#463, #290's stage 1, docs/adr/0011): a pane showing the input picture most
surfaces take with every Mapping's input regions over it, each a polygon in its Mapping colour
labelled "Mapping name / surface name", beside the Mappings list. A click on a region or a row
selects that Mapping through the shared selection a node-graph click sets (POST /api/select,
without bringing the Mapping pane's tab forward) and its surface (map_select); a double-click
brings the Mapping pane forward too.

The page's own mappingList, canvasScene, canvasHit and canvasSvg run here under Node (skipped
where there is none) on the state a running app gives for the bundled two-projector patch; what
they ask of the host is then sent to it. canvasShade shades the host's Overlap picture (#464)."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error

import numpy as np
import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import page_source
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import instance  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_app import tab_groups  # noqa: E402

PATCH = os.path.join(ROOT, "patches", "mapping_two_projector_blend.json")


def page():
    return page_source.page_text()


def canvas_source():
    """The page's picked output and All outputs' scene, hit test and drawing, as written there."""
    text = page()
    start = text.index("// ---------------------------------------------------------------- boxes on a picture (#974)")
    return text[start:text.index("const canvasView = (() => {", start)]


def run_js(body, state):
    node = shutil.which("node")
    if not node:
        pytest.skip("no Node.js to run the page's script")
    script = (f"const STATE = {json.dumps(state)};\n"
              "const calls = []; const api = async (path, body) => { calls.push([path, body]); return {ok: true}; };\n"
              "const selectBox = what => api('/api/select', what);\n"
              f"{canvas_source()}\n"
              f"(async () => {{ const out = await (async () => {{ {body} }})(); console.log(JSON.stringify(out)); }})();")
    done = subprocess.run([node, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    needs_gl()
    a = App(tmp_path_factory.mktemp("canvas"), None, "--patch", PATCH)
    yield a
    a.close()


def test_both_mappings_regions_are_drawn_as_polygons_in_their_colours_with_labels(app):
    state = app.json("/api/state")
    colours = {m: instance(state, m)["mapping"]["colour"] for m in ("left", "right")}
    assert colours["left"] != colours["right"]
    got = run_js("""
      const scene = canvasScene(STATE, mappingList.follow(STATE));
      return {scene, svg: canvasSvg(scene, 300, 108)};""", state)
    scene, svg = got["scene"], got["svg"]
    assert scene["picture"] == "fringes"                           # the picture both Mappings take
    assert scene["size"] == state["canvas"]
    regions = {r["mapping"]: r for r in scene["regions"]}
    assert set(regions) == {"left", "right"}
    assert regions["left"]["points"] == [[0, 0], [0.64, 0], [0.64, 1], [0, 1]]
    assert regions["right"]["points"] == [[0.36, 0], [1, 0], [1, 1], [0.36, 1]]
    polygons = re.findall(r'<polygon [^>]*data-mapping="(\w+)"[^>]*points="([^"]+)"[^>]*stroke="(#[0-9a-f]{6})"', svg)
    assert {m: c for m, _, c in polygons} == colours
    assert dict((m, p) for m, p, _ in polygons)["right"] == "108,0 300,0 300,108 108,108"
    assert "Left projector / Left projector" in svg and "Right projector / Right projector" in svg


def test_a_region_of_any_number_of_points_draws_and_hits_as_a_polygon(app):
    state = app.json("/api/state")
    right = instance(state, "right")["mapping"]["mapping"]["surfaces"][0]
    right["from"] = [[0.5, 0], [1, 0.5], [0.5, 1], [0.4, 0.5], [0.45, 0.4]]          # five points: a 3D outline's
    got = run_js("""
      const scene = canvasScene(STATE, null);
      const at = p => { const r = canvasHit(scene, p); return r && r.mapping; };
      return {points: canvasSvg(scene, 100, 100).match(/data-mapping="right"[^>]*points="([^"]+)"/)[1],
              middle: at([0.7, 0.5]), corner: at([0.95, 0.05]), left: at([0.1, 0.5]), outside: at([1.5, 0.5])};""", state)
    assert got["points"] == "50,0 100,50 50,100 40,50 45,40"
    assert got == {**got, "middle": "right", "corner": None, "left": "left", "outside": None}


def test_a_click_on_the_right_region_selects_that_mapping_and_its_surface_leaving_the_tabs_as_they_are(app):
    app.post("/api/layout", {"op": "tab", "pane": "mapping", "to": "graph"})
    app.post("/api/layout", {"op": "activate", "pane": "graph"})
    state = app.json("/api/state")
    asks = run_js("""
      const scene = canvasScene(STATE, mappingList.follow(STATE));
      const hit = canvasHit(scene, [0.9, 0.5]);
      await mappingList.select(hit.mapping, hit.surface, false);
      return calls;""", state)
    assert asks[0] == ["/api/edit", {"edits": [{"op": "map_select", "id": "right", "surface": "surface1", "points": []}]}]
    assert asks[1] == ["/api/select", {"instance": "right", "show": False}]
    for path, body in asks:
        assert app.post(path, body)["ok"]
    after = app.json("/api/state")
    assert after["selection"]["instance"] == "right" and after["selection"]["n"] > state["selection"]["n"]
    assert instance(after, "right")["mapping"]["selected"] == "surface1"
    group = next(g for g in tab_groups(after["layout"]) if "mapping" in g["tabs"])
    assert group["active"] == "graph"                                   # a click leaves the tab in front there
    asks = run_js("""
      await mappingList.select("right", "surface1", true);
      return calls;""", after)
    assert asks[-1] == ["/api/select", {"instance": "right", "show": True}]
    assert app.post(*asks[-1])["ok"]
    group = next(g for g in tab_groups(app.json("/api/state")["layout"]) if "mapping" in g["tabs"])
    assert group["active"] == "mapping"                                 # a double-click: the Outputs window


def test_selecting_in_the_node_graph_highlights_that_mapping_in_the_canvas_and_the_list(app):
    assert app.post("/api/select", {"instance": "left"})["ok"]          # a node-graph click
    state = app.json("/api/state")
    got = run_js("""
      const picked = mappingList.follow(STATE), scene = canvasScene(STATE, picked);
      return {picked, rows: mappingList.rows(STATE), drawn: scene.regions.map(r => [r.mapping, r.selected]),
              svg: canvasSvg(scene, 300, 108)};""", state)
    assert got["picked"] == "left"
    assert got["drawn"] == [["right", False], ["left", True]]           # the selected one drawn on top
    assert re.search(r'<polygon class="region selected" data-mapping="left"', got["svg"])
    assert re.search(r'<polygon class="region" data-mapping="right"', got["svg"])
    rows = {r["id"]: r for r in got["rows"]}
    assert rows["left"]["selected"] and not rows["right"]["selected"]
    assert rows["left"]["name"] == "Left projector" and rows["left"]["size"] == "1920 × 1080"
    assert rows["right"]["colour"] == instance(state, "right")["mapping"]["colour"]


def test_a_selection_that_isnt_a_mapping_keeps_the_mapping_picked_last(app):
    state = app.json("/api/state")
    got = run_js("""
      const first = mappingList.follow({...STATE, selection: {instance: "right", n: 1000}});
      const then = mappingList.follow({...STATE, selection: {instance: "fringes", n: 1001}});
      const gone = mappingList.follow({...STATE, instances: STATE.instances.filter(i => i.id !== "right")});
      const none = mappingList.follow({...STATE, instances: STATE.instances.filter(i => !i.mapping)});
      return [first, then, gone, none];""", state)
    assert got == ["right", "right", "left", None]


def test_a_hidden_surface_and_one_taking_another_picture_arent_drawn(app):
    state = app.json("/api/state")
    left = instance(state, "left")
    next(p for p in left["params"] if p["id"] == "surface1_visible")["value"] = False
    state["graph"]["wires"] = [w for w in state["graph"]["wires"] if w["to"] != ["right", "picture1"]] + [
        {"from": ["source_a", "picture"], "to": ["right", "picture1"]}]
    got = run_js("const s = canvasScene(STATE, null); return [s.picture, s.regions.map(r => r.mapping)];", state)
    assert got == ["source_a", ["right"]]           # the left surface is hidden: the right's picture counts


def test_a_label_is_escaped():
    state = {"canvas": [100, 100], "graph": {"wires": []}, "selection": None,
             "instances": [{"id": "m", "name": "<b>&", "params": [], "mapping": {
                 "colour": "red;x", "size": [10, 10], "mapping": {"surfaces": [
                     {"id": "surface1", "name": "\"s\"", "input": 1, "from": [[0, 0], [1, 0], [1, 1], [0, 1]]}]}}}]}
    svg = run_js("return canvasSvg(canvasScene(STATE, null), 10, 10);", state)
    assert "&lt;b&gt;&amp; / &quot;s&quot;" in svg and "<b>" not in svg
    assert 'stroke="red;x"' not in svg                                  # not a colour: grey


def test_an_unwired_picture_wins_only_when_no_surface_has_one(app):
    state = app.json("/api/state")
    left = instance(state, "left")["mapping"]["mapping"]
    left["surfaces"] += [dict(left["surfaces"][0], id=f"surface{n}", input=2) for n in (2, 3, 4)]   # picture2: no wire
    got = run_js("const s = canvasScene(STATE, null); return [s.picture, s.regions.length];", state)
    assert got == ["fringes", 2]
    state["graph"]["wires"] = []
    got = run_js("const s = canvasScene(STATE, null); return [s.picture, s.regions.length];", state)
    assert got == [None, 5]


def test_labels_move_down_only_where_they_would_cover_another():
    square = [[0, 0], [0.2, 0], [0.2, 0.2], [0, 0.2]]
    def region(i, x):
        return {"id": f"surface{i}", "name": f"s{i}", "input": 1, "from": [[px + x, py] for px, py in square]}
    state = {"canvas": [100, 100], "graph": {"wires": []}, "selection": None,
             "instances": [{"id": "m", "name": "M", "params": [], "mapping": {"colour": "#ff0000", "size": [10, 10],
                            "mapping": {"surfaces": [region(1, 0), region(2, 0), region(3, 0.7)]}}}]}
    ys = run_js("return [...canvasSvg(canvasScene(STATE, null), 1000, 1000).matchAll(/<text [^>]*y=\"([\\d.]+)\"/g)].map(m => +m[1]);",
                state)
    assert ys == [100, 114, 100]           # the second covers the first; the third is far from both


def test_the_overlap_band_is_striped_and_a_gap_dimmed_from_the_hosts_overlap_picture(app):
    """#464: the page asks for the Overlap picture of the scene's picture, stamped with its
    regions, and shades it: no Mapping (a gap) dimmed, two or more (an Overlap) striped, one
    left clear. The left region is narrowed to leave a gap, then put back."""
    state = app.json("/api/state")
    before = instance(state, "left")["mapping"]["mapping"]
    narrowed = json.loads(json.dumps(before))
    narrowed["surfaces"][0]["from"] = [[0, 0], [0.3, 0], [0.3, 1], [0, 1]]             # a gap 0.3 .. 0.36
    stamps = []
    try:
        for m in (before, narrowed):
            assert app.post("/api/edit", {"edits": [{"op": "map", "id": "left", "mapping": m}]})["ok"]
            state = app.json("/api/state")
            url = run_js("return canvasOverlapUrl(canvasScene(STATE, null));", state)
            assert url.startswith("/api/canvas/overlap.png?picture=fringes&v=")
            stamps.append(url)
            body, headers = app.get(url)
            assert headers["Content-Type"] == "image/png"
            grey = np.asarray(Image.open(io.BytesIO(body)))
            assert set(np.unique(grey)) <= {0, 64, 128}                             # 64 a Mapping
            count = grey // 64
            assert count.shape == (184, 512)
            h, w = count.shape
            rgba = run_js(f"return Array.from(canvasShade({json.dumps(count.flatten().tolist())}, {w}, {h}));", state)
            rgba = np.array(rgba, np.uint8).reshape(h, w, 4)
            one, band, gap = int(0.1 * w), slice(int(0.37 * w), int(0.63 * w)), int(0.33 * w)
            assert (rgba[:, one, 3] == 0).all()                                     # one Mapping: clear
            if m is before:
                assert (count[:, band] == 2).all() and count.min() == 1
                striped = rgba[:, band]
                assert 0.3 < (striped[..., 3] > 0).mean() < 0.7                    # stripes, not a fill
                assert (striped[striped[..., 3] > 0][:, :3] > 200).all()            # light ones
            else:
                assert (count[:, gap] == 0).all() and count.max() == 1
                assert (rgba[:, gap, 3] > 100).all() and (rgba[:, gap, :3] < 40).all()   # dimmed
                assert (rgba[..., 3] == 0)[:, band].all()                            # no overlap any more
    finally:
        app.post("/api/edit", {"edits": [{"op": "map", "id": "left", "mapping": before}]})
    assert stamps[0] != stamps[1]                                                    # a new picture for new regions
    picked = run_js("return canvasOverlapUrl(canvasScene(STATE, \"left\"));", state)
    assert picked == run_js("return canvasOverlapUrl(canvasScene(STATE, null));", state)   # not the selection's


def test_the_overlap_picture_of_no_such_picture_is_not_found(app):
    with pytest.raises(urllib.error.HTTPError) as e:
        app.get("/api/canvas/overlap.png?picture=nothing&v=1")
    assert e.value.code == 404
