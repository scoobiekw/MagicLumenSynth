"""The node graph's ports (#434): each has a target of at least 16 screen px around its small dot, and
a dragged wire snaps to the nearest input within 20 screen px, at any zoom; a drop wires it.

The page's own nearestPort and hitRadius run here under Node (skipped where there is none), on a
drag that ends near, not on, a port."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth.node_graph import BOX  # noqa: E402


def page():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        return f.read()


def graph_pane():
    text = page()
    return text[text.index("const graphPane = (() => {"):]


def snapping_source():
    """The page's HIT, SNAP, hitRadius and nearestPort, as written there."""
    pane = graph_pane()
    start = pane.index("  const HIT = ")
    end = pane.index("  function look(k, tx, ty) {", start)
    return pane[start:end]


ROW = BOX["row"]                            # one port under another


def run_js(body):
    node = shutil.which("node")
    if not node:
        pytest.skip("no Node.js to run the page's script")
    script = f"let cam = {{k: 1}};\n{snapping_source()}\nconsole.log(JSON.stringify((() => {{ {body} }})()));"
    done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


# a box's inputs at the graph's (0, 0), (0, ROW), (0, 2 ROW); the drag ends dx, dy screen px off the
# middle one at zoom k; what the drop wires (the page's drag: SNAP / the screen px per graph unit)
DROP = """
  const inputs = [0, 1, 2].map(i => ({{key: `mix/in${{i}}/in`, x: 0, y: i * {row}}}));
  cam = {{k: {k}}};
  const p = {{x: {dx} / {k}, y: {row} + {dy} / {k}}};
  const q = nearestPort(inputs, p, SNAP / {k});
  return {{snapped: q && q.key, hit_px: 2 * hitRadius() * {k}}};
"""


ZOOMS = [0.25, 0.5, 1, 3]                    # zoomed out to the least Fit gives, 1:1, zoomed in to the most


@pytest.mark.parametrize("k", ZOOMS)
def test_a_drop_near_not_on_an_input_wires_it_at_any_zoom(k):
    for dx in (12, -14, 19):            # beside the middle input: the others are further off
        r = run_js(DROP.format(row=ROW, k=k, dx=dx, dy=0))
        assert r["snapped"] == "mix/in1/in", (k, dx, r)


@pytest.mark.parametrize("k", ZOOMS)
def test_a_drop_more_than_20_px_from_every_input_wires_nothing(k):
    for dx in (21, -30, 80):
        r = run_js(DROP.format(row=ROW, k=k, dx=dx, dy=0))
        assert r["snapped"] is None, (k, dx, r)


def test_the_nearest_of_two_inputs_in_reach_wins():
    r = run_js(DROP.format(row=ROW, k=1, dx=3, dy=-6))           # 6.7 px from in1, 9.5 from in0
    assert r["snapped"] == "mix/in1/in", r
    r = run_js(DROP.format(row=ROW, k=1, dx=3, dy=-9))           # 9.5 px from in1, 6.7 from in0
    assert r["snapped"] == "mix/in0/in", r


@pytest.mark.parametrize("k", [0.25, 0.5, 1, 2, 3])
def test_every_port_has_a_target_at_least_16_screen_px_across(k):
    # and never wider than the snap: a drop on a target is a drop it would snap from
    assert 16 <= run_js(DROP.format(row=ROW, k=k, dx=0, dy=0))["hit_px"] <= 2 * 20


def test_the_graph_draws_a_target_round_each_dot_and_drops_on_the_snapped_input():
    pane = graph_pane()
    add_port = pane[pane.index("function addPort("):pane.index("function drawBox(")]
    assert 'class: "port-hit"' in add_port and "r: hitRadius()" in add_port
    assert "hit.onmousedown" in add_port and "c.onmousedown" not in add_port      # the target takes the pointer
    assert re.search(r"#graph \.port \{[^}]*pointer-events: none", page())
    assert re.search(r"#graph \.port\.snap \{", page())                           # the snapped port is highlighted
    look = pane[pane.index("function look(k, tx, ty) {"):pane.index("function zoomAt(")]
    assert '.querySelectorAll(".port-hit")' in look and "hitRadius()" in look      # resized with the zoom
    drag = pane[pane.index("function dragWire("):pane.index("function update(s)")]
    # compatible: what a drop accepted before (#434): any drawn input with a port of its own in the patch
    assert 'q.endsWith("/in") && real(' in drag
    assert "nearestPort(inputs, p, SNAP / cam.k)" in drag                         # screen px, at any zoom
    assert 'classList.add("snap")' in drag and 'classList.remove("snap")' in drag
    assert "snap ? snap.key :" in drag                                            # the drop goes where it snapped
    assert 'if (!moved && dir === "in") return select({wire: target.join("/")})' in drag   # a click picks its wire
    # an unwired input has nothing to pick up: the press is the box's (moving it), not swallowed
    assert re.search(r'if \(dir === "in" && !shown\.wires\.some\(.*\) return;', add_port)
    # what the pointer lands on now is the target, not the dot: a library Group dropped on a port, a
    # Group's port double-clicked
    drop = pane[pane.index("function groupDrop("):]
    drop = drop[:drop.index("\n  }\n")]
    assert drop.count('t.classList.contains("port-hit")') == 2 and 'contains("port")' not in drop
    assert 'if (!e.target.classList.contains("port-hit")) openGroup(b.id)' in pane
