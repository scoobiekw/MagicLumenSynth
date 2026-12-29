"""A box added from the node graph's right-click menu (#436): its centre lands under the click at any
pan and zoom, inside an opened Group too, and it is chosen (selected, Parameters showing it); a
graph whose view has no box in it fits itself.

The page's own addMenu, centredAt and anyInView run here under Node (skipped where there is none),
with the click turned into graph units as the view's transform does (translate, then scale)."""
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import page_source
from lumensynth.node_graph import BOX  # noqa: E402

W = BOX["width"]


def graph_pane():
    text = page_source.page_text()
    return text[text.index("const graphPane = (() => {"):]


def between(start, end):
    pane = graph_pane()
    i = pane.index(start)
    return pane[i:pane.index(end, i)]


def run_js(body):
    node = shutil.which("node")
    if not node:
        pytest.skip("no Node.js to run the page's script")
    source = (between("  const centredAt = ", "  function fitAll() {")
              + between("  const wayBack = ", "  const key = (id, port, dir)")
              + between("  function chooseAdded(id) {", "  function choose(id) {"))
    geometry = ", ".join(f"{k} = {BOX[v]}" for k, v in
                         [("W", "width"), ("HEAD", "head"), ("THUMB_H", "thumb"), ("PORTS", "ports"), ("ROW", "row")])
    script = f"""
let {geometry};
let cam = {{k: 1, tx: 0, ty: 0}}, opened = null, graph = null, chosen = null, items = null, added = null;
let selected = new Set(), places = {{}}, shown = {{boxes: []}}, fitted = 0;
const view = {{clientWidth: 800, clientHeight: 600}};
const sent = [];
const choose = id => {{ chosen = id; selected = new Set([id]); }};
const fitAll = () => {{ fitted++; }};
const point = e => ({{x: (e.clientX - cam.tx) / cam.k, y: (e.clientY - cam.ty) / cam.k}});   // the view's inverse
const edit = edits => {{ sent.push(edits); return Promise.resolve({{ok: true, frame: 1, added: ["pattern2"]}}); }};
const placeGroup = () => {{}};
const menubar = {{popup: list => {{ items = list; }}}};
{source}
(async () => {{ {body} }})().then(r => console.log(JSON.stringify(r)));
"""
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


HEIGHT = 137                                # a module's box height, as node_graph.modules gives it

# right-click at screen (sx, sy) with the view at zoom k panned by (tx, ty), pick Pattern; where its
# box's centre is drawn on screen, what was sent and what was chosen
ADD = """
  cam = {{k: {k}, tx: {tx}, ty: {ty}}}; opened = {opened};
  graph = {{modules: [{{id: "pattern", height: {h}}}],
           menu: [{{label: "Patterns", items: [{{label: "Pattern", module: "pattern"}}]}}]}};
  addMenu({{clientX: {sx}, clientY: {sy}, target: {{classList: {{contains: () => false}}}}}});
  items.find(i => i.items).items[0].fn();              // inside a Group, "Back to the patch" comes first
  await null; await null;
  const e = sent[0][0], [x, y] = e.instance.position;
  return {{centre: [(x + W / 2) * cam.k + cam.tx, (y + {h} / 2) * cam.k + cam.ty], edit: e, chosen, added}};
"""

VIEWS = [(1, 0, 0), (1, -350, 220), (0.25, 40, -90), (0.5, 0, 0), (2.5, -600, -400), (3, 123, 45)]


@pytest.mark.parametrize("k, tx, ty", VIEWS)
@pytest.mark.parametrize("opened", ["null", '"group1"'])
def test_a_new_box_is_centred_under_the_click_at_any_pan_and_zoom(k, tx, ty, opened):
    for sx, sy in ((300, 200), (17, 480)):
        r = run_js(ADD.format(k=k, tx=tx, ty=ty, opened=opened, h=HEIGHT, sx=sx, sy=sy))
        # rounding to whole graph units: at most half a unit off, so k / 2 screen px
        assert abs(r["centre"][0] - sx) <= k / 2 + 1e-9 and abs(r["centre"][1] - sy) <= k / 2 + 1e-9, (k, tx, ty, r)
        assert r["edit"]["op"] == "add_instance"
        assert r["edit"].get("group") == (None if opened == "null" else "group1")     # it joins the opened Group


def test_the_new_box_is_chosen_so_parameters_shows_it_once_it_is_drawn():
    # the edit's answer before the graph shows the box: chosen when build draws it
    r = run_js(ADD.format(k=1, tx=0, ty=0, opened="null", h=HEIGHT, sx=100, sy=100))
    assert r["chosen"] is None and r["added"] == "pattern2"
    # the graph came first: chosen at once
    r = run_js("places = {pattern2: {x: 0, y: 0}};\n" + ADD.format(k=1, tx=0, ty=0, opened="null", h=HEIGHT, sx=100, sy=100))
    assert r["chosen"] == "pattern2" and r["added"] is None


def test_a_box_clicked_before_the_add_is_answered_keeps_the_selection():
    body = ADD.replace("await null; await null;", "choose('router1'); await null; await null;")
    r = run_js("places = {pattern2: {x: 0, y: 0}};\n" + body.format(k=1, tx=0, ty=0, opened="null", h=HEIGHT, sx=100, sy=100))
    assert r["chosen"] == "router1" and r["added"] is None


def test_the_offered_modules_say_their_box_height():
    with open(os.path.join(ROOT, "lumensynth", "node_graph.py"), encoding="utf-8") as f:
        assert '"height": box_height(' in f.read()     # node_graph's own test checks the heights


# boxes at graph (0, 0) and (400, 300), HEIGHT tall, in an 800 × 600 view
IN_VIEW = """
  cam = {{k: {k}, tx: {tx}, ty: {ty}}};
  return anyInView([{{x: 0, y: 0, h: {h}}}, {{x: 400, y: 300, h: {h}}}], 800, 600);
"""


@pytest.mark.parametrize("k, tx, ty, shows", [
    (1, 0, 0, True),
    (1, -500, -400, True),                  # only the second box, at the view's top-left
    (1, -570, 0, False),                    # both left of the view
    (1, 0, 610, False),                     # both below it
    (0.25, -50, -40, True),                 # zoomed out: only the second, small, near the corner
    (3, -3000, -3000, False),               # zoomed in on the space between them
    (1, 800, 0, False),                     # right of the view
])
def test_any_in_view_says_whether_a_box_shows(k, tx, ty, shows):
    assert run_js(IN_VIEW.format(k=k, tx=tx, ty=ty, h=HEIGHT)) is shows


# fitIfLost (a resize, another patch drawn) with boxes as above in an 800 × 600 view: how often it fits
FIT = """
  graph = {{}}; cam = {{k: {k}, tx: {tx}, ty: {ty}}};
  const box = id => ({{id, inputs: [], outputs: [], fields: []}});    // the page's height(): one port row
  shown = {{boxes: [box("a"), box("b")]}};
  places = {{a: {{x: 0, y: 0}}, b: {{x: 400, y: 300}}}};
  view.clientWidth = {vw}; view.clientHeight = {vw} * 0.75;
  fitIfLost();
  return fitted;
"""


@pytest.mark.parametrize("k, tx, ty, vw, fits", [
    (1, 0, 0, 800, 0),                      # in view: left alone
    (1, -570, 0, 800, 1),                   # panned off every box: Fit
    (3, -3000, -3000, 800, 1),
    (1, -570, 0, 0, 0),                     # hidden (no size): nothing to fit to yet
])
def test_the_graph_fits_itself_only_when_no_box_is_in_view(k, tx, ty, vw, fits):
    assert run_js(FIT.format(k=k, tx=tx, ty=ty, vw=vw, h=HEIGHT)) == fits


def test_a_resize_and_every_rebuild_check_the_view():
    pane = graph_pane()
    # the view's ResizeObserver keeps its size for the scrollbars (#635) and checks the view
    observer = pane[pane.index("new ResizeObserver(entries =>"):]
    observer = observer[:observer.index("}).observe(view);")]
    assert "fitIfLost();" in observer and "showBars();" in observer
    assert "else fitIfLost();" in pane      # after build: another patch, an undo
