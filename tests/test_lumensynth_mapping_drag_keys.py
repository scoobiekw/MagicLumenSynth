"""Drag keys and snapping on the Mapping stage (scoobiekw/MagicLumenSynth#960): pressed once a drag
is under way, Shift keeps it to one axis and Ctrl/Cmd stops snapping (held at the press they stay
the selection modifiers), and with Snap on, corners also snap to the frame's edges and centre,
which the pane shows. The snapping through the headless Host; the page's preview of it (mapSnap)
against the Host's under Node, where it is installed; and the real page in a headless Edge or
Chrome with real pointer and key events."""
import json
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import mapping  # noqa: E402
from test_lumensynth_mapping_stage import Stage  # noqa: E402
from test_lumensynth_mapping_stage import in_a_browser  # noqa: E402
from test_lumensynth_mesh import host_with  # noqa: E402
from test_lumensynth_mesh import stored  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

FIRST = [[0.2, 0.2], [0.4, 0.2], [0.4, 0.4], [0.2, 0.4]]
SECOND = [[0.6, 0.6], [0.8, 0.6], [0.8, 0.8], [0.6, 0.8]]
R = 5 / 200                     # the host tests' snap distance: 5 px of a 200 px output


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def move(host, points, surface="surface1", which="to", **fields):
    """A dragged point or points, as the pane sends them with Snap on; the surface's points after."""
    host.apply_edits([{"op": "map_points", "id": "map1", "surface": surface, "which": which,
                       "points": points, "snap": [R, R], **fields}])
    return stored(host, int(surface[-1]) - 1)[which]


def corners(quad):
    return [[n, *p] for n, p in enumerate(quad, 1)]


# --- the Host: the output's edges and centre

def test_a_corner_snaps_to_the_outputs_edges_and_centre_each_axis_apart(ctx):
    with host_with(ctx, FIRST, SECOND, size=200) as host:
        assert move(host, [[1, 0.01, 0.51]])[0] == [0, 0.5]
        assert move(host, [[1, 0.52, 0.3]])[0] == [0.5, 0.3]          # across only: 0.3 is near no line
        assert move(host, [[1, 0.04, 0.2]])[0] == [0.04, 0.2]         # 8 px from the edge: it stays
        assert move(host, [[3, 0.99, 0.98]])[2] == [1, 1]


def test_another_surfaces_corner_wins_over_an_edge_or_the_centre(ctx):
    with host_with(ctx, FIRST, SECOND, size=200) as host:
        move(host, [[1, 0.51, 0.52]], "surface2")                     # 2 and 4 px off the centre lines
        assert stored(host, 1)["to"][0] == [0.5, 0.5]                 # ... so it is on the centre
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface2", "which": "to",
                           "points": [[1, 0.51, 0.52]]}])             # put off it, without a snap
        assert move(host, [[3, 0.505, 0.51]])[2] == [0.51, 0.52]      # the corner there, not the lines


def test_a_surface_dragged_whole_snaps_by_its_nearest_corners_and_keeps_its_shape(ctx):
    with host_with(ctx, FIRST, SECOND, size=200) as host:
        got = move(host, corners([[0.01, 0.59], [0.21, 0.59], [0.21, 0.99], [0.01, 0.99]]))
        assert got == [pytest.approx(p) for p in ([0, 0.6], [0.2, 0.6], [0.2, 1], [0, 1])]


def test_a_drag_held_to_one_axis_snaps_along_it_only(ctx):
    with host_with(ctx, FIRST, SECOND, size=200) as host:
        assert move(host, [[1, 0.01, 0.51]], snap_axis="x")[0] == [0, 0.51]
        assert move(host, [[1, 0.01, 0.51]], snap_axis="y")[0] == [0.01, 0.5]
        # near another surface's corner: in line with it along the free axis, the other left alone
        assert move(host, [[2, 0.59, 0.585]], snap_axis="x")[1] == [0.6, 0.585]
        assert move(host, [[2, 0.59, 0.585]], snap_axis="y")[1] == [0.59, 0.6]


def test_an_input_region_snaps_to_the_pictures_edges_and_centre(ctx):
    with host_with(ctx, FIRST, SECOND, size=200) as host:
        assert move(host, [[1, 0.01, 0.49]], which="from")[0] == [0, 0.5]
        # not to another surface's input region: there is no corner snapping in the input
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface2", "which": "from",
                           "points": [[1, 0.3, 0.3]]}])
        assert move(host, [[1, 0.31, 0.31]], which="from")[0] == [0.31, 0.31]
        assert stored(host)["to"] == [list(map(float, p)) for p in FIRST]


def test_without_a_snap_nothing_snaps_and_a_bad_axis_is_refused(ctx):
    with host_with(ctx, FIRST, SECOND, size=200) as host:
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "which": "to",
                           "points": [[1, 0.01, 0.51]]}])
        assert stored(host)["to"][0] == [0.01, 0.51]
        with pytest.raises(ValueError, match="snap_axis"):
            move(host, [[1, 0.01, 0.51]], snap_axis="z")


# --- the page's preview is the Host's: mapSnap against mapping.snap

SNAPS = [  # moved corners, target corners, radii, axis
    ([[0.01, 0.51]], [], [R, R], None),
    ([[0.52, 0.3]], [], [R, R], None),
    ([[0.505, 0.51]], [[0.51, 0.52]], [R, R], None),
    ([[0.01, 0.59], [0.21, 0.59], [0.21, 0.99], [0.01, 0.99]], [[0.6, 0.6]], [R, R], None),
    ([[0.59, 0.585]], [[0.6, 0.6]], [R, R], "x"),
    ([[0.59, 0.585]], [[0.6, 0.6]], [R, R], "y"),
    ([[0.01, 0.51]], [], [R, R], "x"),
    ([[0.01, 0.51], [0.985, 0.49]], [], [R, R], None),            # two corners near: the nearer one wins
    ([[0.3, 0.3]], [[0.7, 0.7]], [R, R], None),                   # nothing near: nothing moves
    ([[0.61, 0.6], [0.79, 0.6]], [[0.6, 0.6], [0.8, 0.6]], [R, R], None),
]


def test_the_panes_preview_snaps_as_the_host_does():
    got = node(f"{page_code('mapSnap')}\nconsole.log(JSON.stringify({json.dumps(SNAPS)}"
               f".map(([m, t, r, a]) => mapSnap(m, t, r, {json.dumps(mapping.SNAP_LINES)}, a).points)));")
    for (moved, targets, radii, axis), page in zip(SNAPS, got):
        host = mapping.snap(dict(enumerate(moved)), targets, radii, axis)
        assert page == [pytest.approx(host[i]) for i in range(len(moved))], (moved, targets, axis)


# --- the page, in a browser

DOOR = [[0.2, 0.2], [0.4, 0.2], [0.4, 0.4], [0.2, 0.4]]
WALL = [[0.75, 0.62], [0.95, 0.62], [0.95, 0.82], [0.75, 0.82]]
PATCH = {"format": 3, "canvas": [64, 48], "instances": [
    {"id": "pattern1", "module": "pattern"},
    {"id": "map1", "module": "mapping", "mapping": {"surfaces": [
        {"id": "surface1", "name": "Door", "from": DOOR, "to": DOOR},
        {"id": "surface2", "name": "Wall", "from": WALL, "to": WALL}]}}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]}
ALT, CTRL, SHIFT = 1, 2, 8
MODIFIER = {SHIFT: ("Shift", "ShiftLeft", 16), CTRL: ("Control", "ControlLeft", 17)}
VIEW = "[...document.querySelectorAll('#mapping .map-top button')].find(b => b.textContent === '{}').click()"


class Drag:
    """A left drag on the stage that keys can go down and up in the middle of."""

    def __init__(self, s, start, modifiers=0):
        self.s, self.at, self.mods = s, start, modifiers
        s.mouse("mouseMoved", start, button="none", modifiers=modifiers)
        s.mouse("mousePressed", start, "left", 1, modifiers)

    def to(self, end, steps=8):
        start = self.at
        for k in range(1, steps + 1):
            self.at = [a + (b - a) * k / steps for a, b in zip(start, end)]
            self.s.mouse("mouseMoved", self.at, "left", 1, self.mods)
        return self

    def _key(self, kind, mod):
        key, code, vk = MODIFIER[mod]
        self.s.page.call("Input.dispatchKeyEvent", type=kind, key=key, code=code, windowsVirtualKeyCode=vk,
                         modifiers=self.mods)

    def hold(self, mod):
        self.mods |= mod
        self._key("rawKeyDown", mod)
        return self

    def let_go(self, mod):
        self.mods &= ~mod
        self._key("keyUp", mod)
        return self

    def release(self):
        self.s.mouse("mouseReleased", self.at, "left", 0, self.mods)


class Snapping(Stage):
    def corner(self, surface=0, n=0, which="to"):
        return self.mapping()["surfaces"][surface][which][n]

    def is_at(self, want, within=None, surface=0, n=0, which="to"):
        """Waits for a corner to be at `want`: exactly (a snap), or within `within`."""
        end = time.monotonic() + 10
        while True:
            got = self.corner(surface, n, which)
            near = got == want if within is None else got == pytest.approx(want, abs=within)
            if near or time.monotonic() > end:
                assert near, f"surface {surface + 1} corner {n + 1} is at {got}, not {want}"
                return got
            time.sleep(0.05)

    def px(self, n=1):
        """`n` screen px, as a share of the frame across and down."""
        _, _, w, h = self.frame()
        return n / w, n / h

    def guides(self):
        """The snap guides drawn: the lines' places across ("x") and down ("y"), and the rings', in
        frame fractions."""
        return self.page.evaluate("""(() => {
            const svg = document.querySelector('#mapping .map-frame svg'), w = +svg.getAttribute('width'),
                  h = +svg.getAttribute('height'), out = {x: [], y: [], ring: []};
            for (const l of svg.querySelectorAll('line.snapline')) {
              if (l.getAttribute('x1') === l.getAttribute('x2')) out.x.push(l.getAttribute('x1') / w);
              else out.y.push(l.getAttribute('y1') / h);
            }
            for (const c of svg.querySelectorAll('circle.snapring')) out.ring.push([c.getAttribute('cx') / w, c.getAttribute('cy') / h]);
            return out;
        })()""")


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        yield app


def opened(app, browser):
    s = Snapping(app, browser)
    page_probe.settle(browser, 2)
    page_probe.open_output(browser)
    s.until("!!document.querySelector('#mapping circle[data-key=\"surface1/1\"]')"
            " && !!document.querySelector('#mapping .map-stage').offsetParent")
    time.sleep(0.5)                      # its tile and the side panel laid out
    return s


@pytest.fixture
def stage(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        yield opened(app, browser)


@in_a_browser
def test_shift_pressed_once_a_drag_is_under_way_keeps_it_to_one_axis(stage):
    s = stage
    dx, dy = s.px(1.5)
    drag = Drag(s, s.handle("surface1/1")).to(s.at(0.3, 0.23))
    s.is_at([0.3, 0.23], within=max(dx, dy))
    drag.hold(SHIFT)                                             # at once, the pointer still
    s.is_at([0.3, 0.2], within=dx)
    assert s.corner()[1] == 0.2                                  # exactly where it started down
    drag.to(s.at(0.32, 0.26))
    s.is_at([0.32, 0.2], within=dx)
    assert s.corner()[1] == 0.2
    drag.to(s.at(0.22, 0.33))                                    # further down than across now
    s.is_at([0.2, 0.33], within=dy)
    assert s.corner()[0] == 0.2
    drag.let_go(SHIFT).to(s.at(0.23, 0.33))
    s.is_at([0.23, 0.33], within=max(dx, dy))
    drag.release()


@in_a_browser
def test_shift_held_at_the_press_adds_to_the_selection_and_leaves_the_drag_free(stage):
    s = stage
    dx, dy = s.px(1.5)
    s.page.evaluate(VIEW.format("Snap"))                         # off: the selection alone, not the lines
    Drag(s, s.at(0.8, 0.72)).release()                           # the wall picked
    s.until("mappingReport().selected.length === 4 && mappingReport().current === 'surface2'")
    drag = Drag(s, s.at(0.3, 0.3), SHIFT).to(s.at(0.33, 0.35))   # Shift-press on the door: both move
    s.until("mappingReport().selected.length === 8")
    s.is_at([0.23, 0.25], within=max(dx, dy))
    s.is_at([0.78, 0.67], within=max(dx, dy), surface=1)
    drag.let_go(SHIFT).hold(SHIFT).to(s.at(0.38, 0.36))          # let go and pressed again: the axis now
    s.is_at([0.28, 0.2], within=dx)
    assert s.corner()[1] == 0.2
    drag.release()


@in_a_browser
def test_a_corner_snaps_to_an_edge_and_the_centre_with_a_guide_and_ctrl_stops_it(stage):
    s = stage
    left, top, w, h = s.frame()
    x, y = s.px(1.5)
    drag = Drag(s, s.handle("surface1/1")).to((left + 4, top + 0.3 * h))
    s.is_at([0.0, pytest.approx(0.3, abs=y)])
    assert s.guides() == {"x": [0], "y": [], "ring": []}
    drag.hold(CTRL)                                              # at once, the pointer still
    s.is_at([4 / w, 0.3], within=max(x, y))
    assert s.corner()[0] > 0 and s.guides() == {"x": [], "y": [], "ring": []}
    drag.to((left + 0.5 * w - 4, top + 0.5 * h + 3))             # past the middle, still unsnapped
    s.is_at([0.5 - 4 / w, 0.5 + 3 / h], within=max(x, y))
    assert s.guides() == {"x": [], "y": [], "ring": []}
    drag.let_go(CTRL).to((left + 0.5 * w - 3, top + 0.5 * h + 3))
    s.is_at([0.5, 0.5])
    assert s.guides() == {"x": [pytest.approx(0.5, abs=x)], "y": [pytest.approx(0.5, abs=y)], "ring": []}
    drag.to((left + 0.5 * w - 40, top + 0.3 * h))                # away: nothing snapped
    s.is_at([0.5 - 40 / w, 0.3], within=max(x, y))
    assert s.guides() == {"x": [], "y": [], "ring": []}
    drag.to((left + w - 4, top + 0.3 * h)).release()
    s.is_at([1.0, pytest.approx(0.3, abs=y)])
    assert s.guides() == {"x": [], "y": [], "ring": []}           # gone with the drag


@in_a_browser
def test_a_snap_to_another_surfaces_corner_is_ringed_and_snap_off_snaps_nothing(stage):
    s = stage
    x, y = s.px(1.5)
    cx, cy = s.at(0.75, 0.62)
    drag = Drag(s, s.handle("surface1/3")).to((cx - 4, cy - 3))
    s.is_at([0.75, 0.62], n=2)
    assert s.guides() == {"x": [], "y": [], "ring": [[pytest.approx(0.75, abs=x), pytest.approx(0.62, abs=y)]]}
    drag.hold(SHIFT)                                             # held across: that corner is off the line
    s.is_at([0.75 - s.px(4)[0], 0.4], within=x, n=2)
    assert s.corner(n=2)[1] == 0.4 and s.guides() == {"x": [], "y": [], "ring": []}
    left, top, w, h = s.frame()
    drag.to((left + 0.5 * w - 3, s.at(0.4, 0.43)[1]))            # ... and along it the centre still snaps
    s.is_at([0.5, 0.4], n=2)
    assert s.guides() == {"x": [pytest.approx(0.5, abs=x)], "y": [], "ring": []}
    drag.let_go(SHIFT).release()
    s.page.evaluate(VIEW.format("Snap"))
    left, top, w, h = s.frame()
    drag = Drag(s, s.handle("surface1/1")).to((left + 4, top + 0.3 * h))
    s.is_at([4 / w, 0.3], within=max(x, y))
    assert s.corner()[0] > 0 and s.guides() == {"x": [], "y": [], "ring": []}
    drag.release()


@in_a_browser
def test_ctrl_held_at_the_press_is_a_selection_modifier_and_the_drag_still_snaps(stage):
    s = stage
    left, top, w, h = s.frame()
    s.page.evaluate("mouseNavHeld = Infinity; mouseNav = {...mouseNav, selection: 'mod_adds'}")
    drag = Drag(s, s.handle("surface1/1"), CTRL).to((left + 4, top + 0.3 * h))
    s.is_at([0.0, pytest.approx(0.3, abs=s.px(1.5)[1])])
    drag.release()


@in_a_browser
def test_two_surfaces_dragged_together_snap_as_one(stage):
    s = stage
    x, y = s.px(1.5)
    Drag(s, s.at(0.8, 0.72)).release()
    Drag(s, s.at(0.3, 0.3), SHIFT).release()
    s.until("mappingReport().selected.length === 8")
    left, top, w, h = s.frame()
    at = s.handle("surface1/1")
    drag = Drag(s, at).to((left + 4, at[1] + 0.02 * h))          # the door's left edge 4 px off the output's
    s.is_at([0.0, pytest.approx(0.22, abs=y)])
    s.is_at([0.55, pytest.approx(0.64, abs=y)], surface=1)
    wall = s.corner(1)
    assert wall[0] == pytest.approx(0.75 - 0.2, abs=1e-6), "the wall moved as far as the door did, not the pointer"
    assert s.guides()["x"] == [pytest.approx(0, abs=x)]
    drag.release()


@in_a_browser
def test_in_the_input_view_corners_snap_to_the_pictures_edges_and_centre(stage):
    s = stage
    s.page.evaluate(VIEW.format("Input"))
    time.sleep(0.4)
    left, top, w, h = s.frame()
    drag = Drag(s, s.handle("surface1/1")).to((left + 0.5 * w + 4, top + 3))
    s.is_at([0.5, 0.0], which="from")
    assert s.guides() == {"x": [pytest.approx(0.5, abs=s.px(1.5)[0])], "y": [0], "ring": []}
    assert s.corner() == [0.2, 0.2]                              # the output's corner stayed
    drag.release()


@in_a_browser
def test_shift_holds_a_keystone_corner_and_a_cameras_corner_to_one_axis(stage):
    s = stage
    s.page.evaluate("[...document.querySelectorAll('#mapping button')].find(b => b.textContent === 'Keystone').click()")
    s.until("!!document.querySelector('#mapping rect[data-kcorner]')")
    x, y, w, h = s.rect('#mapping rect[data-kcorner="1"]')
    start = (x + w / 2, y + h / 2)
    drag = Drag(s, start).to((start[0] + 40, start[1] + 10)).hold(SHIFT)
    _, _, fw, fh = s.frame()

    def frame_corner():
        ok, got = s.app.on_frame_thread(lambda: s.app.host.mapping("map1"))
        return got["keystone"][0]

    end = time.monotonic() + 10
    while not (frame_corner()[1] == 0 and frame_corner()[0] > 0) and time.monotonic() < end:
        time.sleep(0.05)
    assert frame_corner() == [pytest.approx(40 / fw, abs=2 / fw), 0]
    drag.let_go(SHIFT).release()

    s.page.evaluate(VIEW.format("Camera"))
    s.until("!!document.querySelector('#mapping circle[data-camcorner]')")
    time.sleep(0.4)

    def camera_corner():
        r = s.rect('#mapping circle[data-camcorner="1"]')
        return r[0] + r[2] / 2, r[1] + r[3] / 2

    at = camera_corner()
    drag = Drag(s, at).to((at[0] + 40, at[1] + 10))
    assert camera_corner() == pytest.approx((at[0] + 40, at[1] + 10), abs=1)
    drag.hold(SHIFT)
    assert camera_corner() == pytest.approx((at[0] + 40, at[1]), abs=1)
    drag.let_go(SHIFT).release()
