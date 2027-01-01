"""A mesh's rows and columns, and its points, worked on the Outputs window's stage (#961): Alt+click or
a double-click on the current surface's mesh adds a row or a column there, Delete removes the whole
one picked, and Tab and Ctrl/Cmd+arrows reach every mesh point. The real page in a headless Edge or
Chrome, with real pointer and key events; what the edits do is tests/test_lumensynth_mapping_mesh_rows.py's."""
import os
import sys
import threading
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import mapping  # noqa: E402
from test_lumensynth_mapping_stage import ALT  # noqa: E402
from test_lumensynth_mapping_stage import CTRL  # noqa: E402
from test_lumensynth_mapping_stage import Stage  # noqa: E402
from test_lumensynth_mapping_stage import in_a_browser  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

SHIFT = 8
DOOR = [[0.1, 0.1], [0.5, 0.1], [0.5, 0.9], [0.1, 0.9]]         # a mesh of 2 x 2: its middle at (0.3, 0.5)
WALL = [[0.6, 0.1], [0.9, 0.1], [0.9, 0.5], [0.6, 0.5]]         # a mesh of 2 x 2: its middle at (0.75, 0.3)
BARE = [[0.6, 0.6], [0.9, 0.6], [0.9, 0.9], [0.6, 0.9]]
MESH = {"rows": 2, "cols": 2, "smooth": False}
PATCH = {"format": 3, "canvas": [64, 48], "instances": [
    {"id": "pattern1", "module": "pattern"},
    {"id": "map1", "module": "mapping", "mapping": {"surfaces": [
        {"id": "surface1", "name": "Door", "to": DOOR, "mesh": MESH},
        {"id": "surface2", "name": "Wall", "to": WALL, "mesh": MESH},
        {"id": "surface3", "name": "Bare", "to": BARE}]}}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]}
ARROWS = {"Left": 37, "Up": 38, "Right": 39, "Down": 40}


class MeshStage(Stage):
    def surface(self, n=0):
        return self.mapping()["surfaces"][n]

    def mesh(self, n=0):
        return self.surface(n)["mesh"]

    def size(self, n=0):
        return self.mesh(n)["rows"], self.mesh(n)["cols"]

    def on_output(self, r, c, n=0):
        return mapping.mesh_output(self.surface(n))[r][c]

    def comes(self, get, want):
        end = time.monotonic() + 10
        while get() != want and time.monotonic() < end:
            time.sleep(0.05)
        assert get() == want

    def sized(self, rows, cols):
        """Waits for the Door's mesh to be this size, on the host and then on the page, whose points are pressed next."""
        self.comes(self.size, (rows, cols))
        self.until("document.querySelectorAll('#mapping circle[data-key^=\"surface1/\"]').length"
                   f" === {(rows + 1) * (cols + 1)}")

    def picks(self, *keys):
        """Waits for exactly these points to be the ones picked."""
        self.comes(lambda: sorted(self.page.evaluate("mappingReport().selected")), sorted(keys))

    def click(self, u, v, modifiers=0, count=1):
        """A press and a let-go at the frame's (u, v), the pointer still."""
        for kind, buttons in (("mousePressed", 1), ("mouseReleased", 0)):
            x, y = self.at(u, v)
            self.page.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", buttons=buttons,
                           modifiers=modifiers, clickCount=count)

    def double_click(self, u, v):
        self.click(u, v)
        time.sleep(0.05)
        self.click(u, v, count=2)

    def apart(self):
        """Longer than a double-click takes."""
        time.sleep(0.6)

    def arrow(self, way, modifiers=0):
        self.key(f"Arrow{way}", f"Arrow{way}", ARROWS[way], modifiers)

    def tab(self, back=False):
        self.key("Tab", "Tab", 9, SHIFT if back else 0)

    def letter(self, ch, modifiers=0):
        self.key(ch, f"Key{ch.upper()}", ord(ch.upper()), modifiers)

    def delete(self):
        self.key("Delete", "Delete", 46)

    def says(self, text):
        self.until(f"document.querySelector('#mapping .map-foot .bad').textContent.includes({text!r})")

    def edit(self, *edits):
        assert self.app.edit(list(edits))["ok"]


@pytest.fixture
def stage(folder):  # noqa: F811
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
            s = MeshStage(app, browser)
            page_probe.settle(browser, 2)
            page_probe.open_output(browser)
            s.until("!!document.querySelector('#mapping circle[data-key=\"surface1/1,1\"]')"
                    " && !!document.querySelector('#mapping .map-stage').offsetParent")
            time.sleep(0.5)                  # its tile and the side panel laid out
            yield s


def test_how_far_a_point_is_from_a_line_through_points():
    far = page_code("farFrom")
    line = [[0, 0], [10, 0], [10, 10]]
    got = node(f"{far}\nconsole.log(JSON.stringify([[5, 3], [12, 5], [-3, 4], [10, 0]].map(p => farFrom(p, {line}))));")
    assert got == [3, 2, 5, 0]
    assert node(f"{far}\nconsole.log(JSON.stringify(farFrom([3, 4], [[0, 0], [0, 0]])));") == 5     # points on one another


# --- adding a row or a column

@in_a_browser
@pytest.mark.parametrize("how", ["Alt+click", "double-click"])
def test_a_click_on_a_line_of_the_mesh_adds_the_row_or_column_that_crosses_it_there(stage, how):
    s = stage
    add = (lambda u, v: s.click(u, v, ALT)) if how == "Alt+click" else s.double_click
    s.edit({"op": "map_points", "id": "map1", "surface": "surface1", "which": "mesh", "points": [[1, 1, 0.35, 0.55]]})
    s.until("Math.abs(document.querySelector('#mapping circle[data-key=\"surface1/1,1\"]').getAttribute('cx')"
            " / document.querySelector('#mapping .map-frame svg').getAttribute('width') - 0.35) < 0.01")
    before = [[s.on_output(r, c) for c in range(3)] for r in range(3)]
    s.click(0.2, 0.2)                                            # the surface picked first, as a hand would
    s.apart()
    dx, dy = 1.5 / s.frame()[2], 1.5 / s.frame()[3]
    add(0.105, 0.3)                                              # by the left edge: a row at that height
    s.sized(3, 2)
    assert s.on_output(1, 0) == pytest.approx([0.1, 0.3], abs=dy)
    assert [s.on_output(r, c) for r in (0, 2, 3) for c in range(3)] == [pytest.approx(p) for row in before for p in row]
    s.picks("surface1/1,0")                                      # the new point there, to drag or nudge
    s.apart()
    add(0.42, 0.105)                                             # by the top edge: a column
    s.sized(3, 3)
    assert s.on_output(0, 2) == pytest.approx([0.42, 0.1], abs=dx)
    s.picks("surface1/0,2")
    s.arrow("Down")                                              # and it is that point the arrows move
    s.comes(lambda: s.on_output(0, 2)[1] > 0.1, True)
    s.letter("z", CTRL)
    s.comes(lambda: s.on_output(0, 2)[1], pytest.approx(0.1))
    s.letter("z", CTRL)                                          # each one step back
    s.sized(3, 2)
    s.letter("z", CTRL)
    s.sized(2, 2)
    assert [[s.on_output(r, c) for c in range(3)] for r in range(3)] == before
    s.letter("y", CTRL)
    s.sized(3, 2)


@in_a_browser
def test_alt_drag_still_pans_and_adds_nothing_and_a_double_press_that_drags_only_moves(stage):
    s = stage
    s.click(0.2, 0.2)
    s.apart()
    left, top, w, h = s.frame()
    x, y = s.at(0.105, 0.3)
    s.drag((x, y), (x + 60, y + 30), modifiers=ALT)
    time.sleep(0.4)
    assert s.frame()[:2] == pytest.approx([left + 60, top + 30], abs=1) and s.size() == (2, 2)
    s.click(0.2, 0.3)
    start = s.at(0.2, 0.3)
    for kind, at, buttons in (("mousePressed", start, 1), ("mouseMoved", (start[0] + 30, start[1]), 1),
                              ("mouseReleased", (start[0] + 30, start[1]), 0)):
        s.page.call("Input.dispatchMouseEvent", type=kind, x=at[0], y=at[1], button="left", buttons=buttons, clickCount=2)
    s.comes(lambda: s.surface()["to"][0][0] > 0.1, True)
    time.sleep(0.4)
    assert s.size() == (2, 2)


@in_a_browser
def test_alt_click_adds_with_nothing_picked_and_where_a_right_drag_pans_and_twice_is_once(stage):
    s = stage
    left, top, w, h = s.stage()
    s.click(0.95, 0.95)                                          # the empty stage: nothing picked
    s.picks()
    s.apart()
    s.click(0.105, 0.3, ALT)
    s.click(0.105, 0.3, ALT, count=2)
    s.sized(3, 2)
    s.picks("surface1/1,0")
    s.page.evaluate("mouseNavHeld = Infinity; mouseNav = {...mouseNav, pan: 'middle_right'}")
    s.apart()
    s.click(0.105, 0.7, ALT)
    s.sized(4, 2)
    s.picks("surface1/3,0")
    s.apart()
    assert s.size() == (4, 2)


@in_a_browser
def test_a_surface_whose_handles_are_hidden_takes_no_clicks_and_the_both_view_takes_them(stage):
    s = stage
    s.click(0.2, 0.2)
    s.apart()
    s.page.evaluate("document.querySelectorAll('#mapping li[data-sid=surface1] button')[1].click()")
    s.until("!document.querySelector('#mapping polygon[data-sid=surface1]')")
    s.click(0.105, 0.3, ALT)
    s.apart()
    assert s.size() == (2, 2)
    s.page.evaluate("document.querySelectorAll('#mapping li[data-sid=surface1] button')[1].click()")
    s.until("!!document.querySelector('#mapping polygon[data-sid=surface1]')")
    s.page.evaluate("document.querySelector('#mapping .map-fill').click()")          # a narrow tile shows one of the two
    s.until("mappingReport().full")
    s.page.evaluate("[...document.querySelectorAll('#mapping .map-top button')].find(b => b.textContent === 'Both').click()")
    s.until("[...document.querySelectorAll('#mapping .map-stage')].filter(x => x.offsetParent).length === 2")
    time.sleep(0.5)
    box = s.page.evaluate("""(() => { const e = [...document.querySelectorAll('#mapping polygon[data-sid=surface1]')]
        .find(p => p.closest('.map-stage').querySelector('.meshline')).getBoundingClientRect(); return [e.x, e.y, e.width, e.height]; })()""")
    for _ in range(2):                                           # the first picks the surface on that stage
        for kind, buttons in (("mousePressed", 1), ("mouseReleased", 0)):
            s.page.call("Input.dispatchMouseEvent", type=kind, x=box[0] + 3, y=box[1] + box[3] * 0.25, button="left",
                        buttons=buttons, modifiers=ALT, clickCount=1)
        s.apart()
        if s.size() != (2, 2):
            break
    s.comes(s.size, (3, 2))


@in_a_browser
def test_only_the_mesh_of_the_surface_being_worked_on_takes_the_clicks(stage):
    s = stage
    s.click(0.2, 0.2)
    s.apart()
    patch = s.mapping()
    s.click(0.65, 0.35, ALT)                                     # another surface's mesh
    s.apart()
    s.double_click(0.65, 0.35)                                   # ... which this picks, and no more
    s.until("mappingReport().current === 'surface2'")
    s.apart()
    assert s.mapping() == patch
    s.double_click(0.65, 0.35)                                   # picked: now it is the one
    s.comes(lambda: sum(s.size(1)), 5)
    s.apart()
    patch = s.mapping()
    s.click(0.7, 0.8)
    s.apart()
    s.double_click(0.7, 0.8)                                     # no mesh: nothing new
    s.apart()
    s.click(0.7, 0.8, ALT)
    s.apart()
    s.page.evaluate("[...document.querySelectorAll('#mapping .map-top button')].find(b => b.textContent === 'Input').click()")
    time.sleep(0.4)
    s.click(0.3, 0.02, ALT)                                      # nor in the Input view
    s.double_click(0.3, 0.02)
    s.apart()
    assert s.mapping() == patch


@in_a_browser
def test_a_locked_surface_says_why_and_a_mesh_too_dense_for_handles_takes_no_clicks(stage):
    s = stage
    s.click(0.2, 0.2)
    s.apart()
    s.edit({"op": "map_surface", "id": "map1", "surface": "surface1", "locked": True})
    s.until("!!document.querySelector('#mapping polygon.surf.locked')")
    s.click(0.105, 0.3, ALT)
    s.says("Door is locked")
    assert s.size() == (2, 2)
    s.edit({"op": "map_surface", "id": "map1", "surface": "surface1", "locked": False},
           {"op": "map_mesh", "id": "map1", "surface": "surface1", "rows": 40, "cols": 40})
    s.until("!document.querySelector('#mapping polygon.surf.locked') && mappingReport().mesh_handles === 0"
            " && document.querySelectorAll('#mapping .meshline').length > 70")
    s.apart()
    s.click(0.105, 0.305, ALT)
    s.apart()
    s.double_click(0.105, 0.305)
    s.apart()
    assert s.size() == (40, 40)
    s.edit({"op": "map_mesh", "id": "map1", "surface": "surface1", "rows": 4, "cols": 216})     # handles, just
    s.until("mappingReport().mesh_handles > 0")
    s.click(0.3, 0.2, ALT)                                       # one more row, and it would have none
    s.says("too dense")
    assert s.size() == (4, 216)


# --- taking one away

@in_a_browser
def test_delete_removes_the_whole_row_or_column_picked_and_never_the_surface_with_it(stage):
    s = stage
    s.edit({"op": "map_mesh", "id": "map1", "surface": "surface1", "rows": 4, "cols": 3})
    s.until("!!document.querySelector('#mapping circle[data-key=\"surface1/2,1\"]')")
    kept = [[s.on_output(r, c) for c in range(4)] for r in (0, 1, 3, 4)]
    x, y = s.handle("surface1/2,1")
    s.drag((x, y), (x, y))
    s.picks("surface1/2,1")
    s.delete()                                                   # one point: not a row
    s.says("R or C")
    s.letter("r")
    s.picks(*(f"surface1/2,{c}" for c in range(4)))
    s.delete()
    s.sized(3, 3)
    assert [[s.on_output(r, c) for c in range(4)] for r in range(4)] == [[pytest.approx(p) for p in row] for row in kept]
    s.delete()                                                   # pressed again: a point is picked, not the surface
    s.says("R or C")
    s.letter("c")
    s.delete()
    s.sized(3, 2)
    s.drag(s.handle("surface1/0,1"), s.handle("surface1/0,1"))
    s.letter("r")                                                # the top row, corners and all
    s.picks("surface1/1", "surface1/2", "surface1/0,1")
    s.delete()
    s.says("outer")
    assert s.size() == (3, 2) and len(s.mapping()["surfaces"]) == 3
    s.click(0.2, 0.2)
    s.letter("z", CTRL)
    s.sized(3, 3)
    s.letter("z", CTRL)
    s.sized(4, 3)
    s.click(0.2, 0.2)                                            # the surface itself picked: as ever
    s.delete()
    s.comes(lambda: [x["id"] for x in s.mapping()["surfaces"]], ["surface2", "surface3"])


# --- the points picked by key

@in_a_browser
def test_tab_steps_through_the_mesh_points_after_the_corners_and_r_goes_from_there(stage):
    s = stage
    s.edit({"op": "map_add", "id": "map1", "mask": {"points": [[0.92, 0.1], [0.98, 0.1], [0.95, 0.2]]}})
    s.until("!!document.querySelector('#mapping circle[data-key=\"mask1/1\"]')")
    corner = s.handle("surface1/4")
    s.drag(corner, corner)
    s.picks("surface1/4")
    for key in ("0,1", "1,0", "1,1", "1,2", "2,1"):              # row by row, the corners' own left out
        s.tab()
        s.picks(f"surface1/{key}")
    s.tab()
    s.picks("surface2/1")
    s.tab(back=True)
    s.picks("surface1/2,1")
    s.tab(back=True)
    s.tab(back=True)
    s.picks("surface1/1,1")
    assert s.page.evaluate("mappingReport().current") == "surface1"
    s.letter("r")
    s.picks("surface1/1,0", "surface1/1,1", "surface1/1,2")
    s.edit({"op": "map_surface", "id": "map1", "surface": "surface1", "locked": True})
    s.until("!!document.querySelector('#mapping polygon.surf.locked')")
    corner = s.handle("mask1/3")
    s.drag(corner, corner)
    s.tab()
    s.picks("surface2/1")                                        # none of a locked one's


@in_a_browser
def test_a_poll_read_before_the_last_pick_was_told_never_takes_the_pick_back(stage):
    """The host's word of the surface picked is another window's, or this page's own of a moment ago."""
    s, was, held, sent, let_go = stage, stage.app.poll_state, [], [], threading.Event()

    def poll_state(since=None):
        sent.append(len(held))
        got = was(since)
        if not held and s.app.host.mapping("map1")["selected"] == "surface2":
            held.append(got)
            let_go.wait(20)
        return got
    s.app.poll_state = poll_state
    corner = s.handle("surface2/1")
    s.drag(corner, corner)
    s.picks("surface2/1")
    s.comes(lambda: len(held), 1)                                # the first poll to say the Wall is picked
    s.tab(back=True)
    s.picks("surface1/2,1")
    s.comes(lambda: s.app.host.mapping("map1")["selected"], "surface1")
    time.sleep(0.3)                                             # the page has its answer
    let_go.set()
    s.comes(lambda: sum(sent) > 2, True)                         # that poll is drawn, and the next one
    s.picks("surface1/2,1")
    assert s.page.evaluate("mappingReport().current") == "surface1"
    s.edit({"op": "map_select", "id": "map1", "surface": "surface2", "points": []})      # another window's still shows
    s.until("mappingReport().current === 'surface2'")


@in_a_browser
def test_a_whole_row_with_a_point_at_the_views_edge_pans_no_further_than_it_needs(stage):
    s = stage
    s.edit({"op": "map_points", "id": "map1", "surface": "surface1", "which": "mesh", "points": [[1, 1, 0.3, -0.04]]})
    s.until("Number(document.querySelector('#mapping circle[data-key=\"surface1/1,1\"]').getAttribute('cy')) < 0")
    left, top, _, _ = s.stage()
    _, frame_top, _, h = s.frame()
    s.drag((left + 100, top + 40), (left + 100, top + 40 - (frame_top - top) + 0.04 * h + 4), modifiers=ALT)
    assert s.handle("surface1/1,1")[1] - top == pytest.approx(4, abs=1.5)        # half in view: that is out of it
    s.drag(s.handle("surface1/1,0"), s.handle("surface1/1,0"))
    was = s.frame()
    s.letter("r")
    s.picks("surface1/1,0", "surface1/1,1", "surface1/1,2")
    time.sleep(0.3)
    assert s.handle("surface1/1,1")[1] - top >= 10 and s.frame()[0] == was[0]
    assert abs(s.frame()[1] - was[1]) < 60


@in_a_browser
def test_ctrl_and_an_arrow_pick_the_point_beside_it(stage):
    s = stage
    middle = s.handle("surface1/1,1")
    s.drag(middle, middle)
    s.picks("surface1/1,1")
    was = s.mapping()
    for way, key in (("Right", "1,2"), ("Right", "1,2"), ("Up", "2"), ("Left", "0,1"), ("Left", "1"), ("Down", "1,0"),
                     ("Down", "4"), ("Right", "2,1"), ("Up", "1,1")):
        s.arrow(way, CTRL)                                       # at an edge it stays; at a corner, the pin's own
        s.picks(f"surface1/{key}")
    s.click(0.7, 0.8)                                            # a surface without a mesh: its corners
    s.drag(s.handle("surface3/1"), s.handle("surface3/1"))
    s.arrow("Down", CTRL)
    s.picks("surface3/4")
    s.arrow("Right", CTRL)
    s.picks("surface3/3")
    assert s.mapping() == was, "picking moves nothing"
    there = s.handle("surface3/1")
    s.edit({"op": "map_points", "id": "map1", "surface": "surface3", "which": "to",         # pinned a quarter turn round
            "points": [[1, 0.9, 0.6], [2, 0.9, 0.9], [3, 0.6, 0.9], [4, 0.6, 0.6]]})
    s.comes(lambda: s.handle("surface3/1") != there, True)
    s.arrow("Up", CTRL)                                          # up on the screen, whichever corner that is
    s.picks("surface3/4")
    s.edit({"op": "map_add", "id": "map1", "mask": {"points": [[0.55, 0.1], [0.58, 0.1], [0.56, 0.2]]}})
    s.until("!!document.querySelector('#mapping circle[data-key=\"mask1/1\"]')")
    s.drag(s.handle("mask1/1"), s.handle("mask1/1"))
    for way, key in (("Right", "2"), ("Down", "3"), ("Up", "1")):         # along a mask's outline
        s.arrow(way, CTRL)
        s.picks(f"mask1/{key}")


@in_a_browser
def test_a_point_picked_stays_that_point_when_rows_come_and_go_elsewhere(stage):
    s = stage
    middle = s.handle("surface1/1,1")
    s.drag(middle, middle)
    s.picks("surface1/1,1")
    s.edit({"op": "map_mesh", "id": "map1", "surface": "surface1", "add_row": [0.1, 0.3]})       # another window's
    s.picks("surface1/2,1")
    s.edit({"op": "map_undo", "id": "map1"})
    s.picks("surface1/1,1")
    s.click(0.14, 0.102, ALT)                                    # a column hard by the left edge ...
    s.sized(2, 3)
    s.picks("surface1/0,1")
    s.letter("z", CTRL)                                          # ... gone again: never a corner in its place
    s.sized(2, 2)
    time.sleep(0.3)
    s.picks("surface1/0,1")
    s.edit({"op": "map_mesh", "id": "map1", "surface": "surface1", "rows": 1, "cols": 1})
    s.picks()
