"""A viewport's numbers, 1:1 switch and snapping on the page (#972): X, Y, W and H in canvas px and
the 1:1 switch, in All outputs (the picked output's surface) and with one output open (the current
one); dragging in All outputs, with edges snapping to the canvas's and the other viewports'.

The page's sums and canvasEdit run under Node (skipped where there is none); the rest drives the
real page in a headless Edge or Chrome with real pointer and key events, while editing is locked on
air. The host's side is in test_lumensynth_viewport.py."""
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
from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from test_lumensynth_canvas_stage import CanvasStage  # noqa: E402
from test_lumensynth_canvas_view import run_js  # noqa: E402
from test_lumensynth_mapping_stage import CTRL  # noqa: E402
from test_lumensynth_mapping_stage import Stage  # noqa: E402
from test_lumensynth_mapping_stage import in_a_browser  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402
from test_lumensynth_viewport import rect  # noqa: E402

# --- the page's sums, under Node

CANVAS = [1000, 500]
DOWN = """
const down = (scene, p, reach) => {          // a press at p, as the window takes it (allDown)
  const on = canvasPart(scene, p, reach);
  if (on) canvasEdit.take(on.region, on.part, p, scene);
  return on;
};
"""


def state(*regions, canvas=CANVAS, output=(300, 200)):
    """A state as the page is sent it: a Mapping for each of `regions` (its surface's fields),
    every one taking the same picture and drawing an output of `output` px."""
    instances = [{"id": "pattern1", "name": "Pattern", "params": []}]
    wires = []
    for i, fields in enumerate(regions, 1):
        instances.append({"id": f"map{i}", "name": f"Map {i}", "params": [],
                          "mapping": {"colour": "#ff0000", "size": list(output), "mapping": {"surfaces": [{"id": "surface1", "input": 1, **fields}]}}})
        wires.append({"from": ["pattern1", "picture"], "to": [f"map{i}", "picture1"]})
    return {"canvas": canvas, "instances": instances, "graph": {"wires": wires}}


def one_to_one(x, y, w=300, h=200):
    return {"from": rect(x, y, w, h, CANVAS), "pixels": [x, y]}


def dragged(scene_state, start, end, selected="map1", reach=0, **how):
    """What canvasEdit sends for a drag from `start` to `end`, canvas px: {n: [x, y] px}. `reach`: how
    near its sides snap; keep: a corner keeps the output's shape; straight: a move along one axis."""
    def frac(p):
        return [p[0] / CANVAS[0], p[1] / CANVAS[1]]

    got = run_js(DOWN + f"""
      const scene = canvasScene(STATE, {json.dumps(selected)});
      down(scene, {json.dumps(frac(start))}, 8);
      return canvasEdit.move({json.dumps(frac(end))}, {json.dumps({"reach": reach, **how})});""", scene_state)
    return {n: [round(x * CANVAS[0], 6), round(y * CANVAS[1], 6)] for n, x, y in got["points"]}


def corners(x, y, w, h):
    return {1: [x, y], 2: [x + w, y], 3: [x + w, y + h], 4: [x, y + h]}


def test_a_1_to_1_viewport_dragged_moves_by_whole_pixels():
    got = dragged(state(one_to_one(100, 100)), (250, 200), (273.4, 205.55))
    assert got == corners(123, 106, 300, 200)


def test_a_viewport_without_1_to_1_moves_as_far_as_dragged():
    got = dragged(state({"from": rect(100, 100, 300, 200, CANVAS)}), (250, 200), (273.4, 205.55))
    assert got == corners(123.4, 105.55, 300, 200)


def test_with_shift_a_viewport_moves_along_one_axis():
    got = dragged(state({"from": rect(100, 100, 300, 200, CANVAS)}), (250, 200), (290, 215), straight=True)
    assert got == corners(140, 100, 300, 200)
    down = dragged(state({"from": rect(100, 100, 300, 200, CANVAS)}), (250, 200), (253, 190), straight=True, reach=5)
    assert down == corners(100, 90, 300, 200)                                # nor does it snap the other way


@pytest.mark.parametrize("start, end, lands", [
    ((400, 200), (450.3, 260), (100, 100, 350, 200)), ((100, 200), (80, 100), (80, 100, 320, 200)),
    ((250, 100), (300, 130), (100, 130, 300, 170)), ((250, 300), (100, 350), (100, 100, 300, 250))],
    ids=["right", "left", "top", "bottom"])
@pytest.mark.parametrize("one", [False, True])
def test_an_edge_moves_alone(start, end, lands, one):
    first = one_to_one(100, 100) if one else {"from": rect(100, 100, 300, 200, CANVAS)}
    got = dragged(state(first), start, end, keep=True)
    assert got == corners(*lands)


def test_a_corner_keeps_the_viewport_in_its_outputs_shape_unless_it_is_let_free():
    wide = state({"from": rect(100, 100, 300, 200, CANVAS)}, output=[960, 640])
    assert dragged(wide, (400, 300), (550, 400), keep=True) == corners(100, 100, 450, 300)
    assert dragged(wide, (400, 300), (550, 350), keep=False) == corners(100, 100, 450, 250)
    free = dragged(wide, (100, 100), (150, 120), keep=False)                 # the top left: the far one held
    assert free == corners(150, 120, 250, 180)
    assert dragged(wide, (400, 100), (50, 450), keep=False) == corners(100, 299, 1, 1)     # past the far corner: 1 px is left


def test_a_surfaces_shape_is_its_part_of_the_output_and_turns_with_it():
    def shape(output=(1600, 1000), fit=True, **fields):
        made = state({"from": rect(0, 0, 10, 10, CANVAS), **fields}, output=list(output))
        made["instances"][1]["mapping"]["mapping"]["fit"] = fit
        return run_js("return canvasScene(STATE, null).regions[0].shape;", made)

    half = rect(800, 0, 800, 1000, (1600, 1000))                             # a splitter's tile
    assert shape() == pytest.approx(1.6)
    assert shape(to=half) == pytest.approx(0.8)
    assert shape(to=half, turn=1) == pytest.approx(1.25)
    assert shape(to=half, turn=2) == pytest.approx(0.8)
    assert shape(to=[[0.1, 0], [1, 0.1], [1, 1], [0, 1]]) == pytest.approx(1.6)     # warped: the output's
    assert shape(to=half, turn=1, fit=False) == pytest.approx(1.6)           # drawn straight, whatever is kept


def test_the_picked_viewports_edges_are_taken_first_and_a_locked_ones_never():
    two = state({"from": rect(100, 100, 300, 200, CANVAS)}, {"from": rect(395, 100, 300, 200, CANVAS)})
    assert dragged(two, (403, 200), (453, 200)) == corners(100, 100, 350, 200)
    two["instances"][1]["mapping"]["mapping"]["surfaces"][0]["locked"] = True            # its padlock
    got = run_js(DOWN + """const scene = canvasScene(STATE, "map1"), at = [0.25, 0.4];
      return {hit: down(scene, at, 8), nudged: canvasEdit.nudge(scene.regions.find(r => r.current), [1, 0], 1), calls,
              locked: scene.regions.map(r => [r.mapping, r.locked])};""", two)
    assert got == {"hit": None, "nudged": False, "calls": [], "locked": [["map2", False], ["map1", True]]}


@pytest.mark.parametrize("to, lands", [
    ((250 + 292, 200), (400, 100)),        # its sides on the other viewport's, which begins at 400
    ((250 - 93, 200), (0, 100)),           # on the canvas's left edge
    ((250, 200 - 92), (100, 0)),           # its top on the canvas's
    ((250, 200 + 192), (100, 300)),        # its bottom on the canvas's
    ((250 + 40, 200), (140, 100))],        # near nothing: where it was dragged
    ids=["another viewport", "left edge", "top edge", "bottom edge", "nothing near"])
def test_a_dragged_viewports_edges_snap(to, lands):
    got = dragged(state(one_to_one(100, 100), one_to_one(400, 100)), (250, 200), to, reach=10)
    assert got == corners(*lands, 300, 200)


def test_dragged_sides_snap_and_snap_off_leaves_them_where_dragged():
    two = state({"from": rect(100, 100, 300, 200, CANVAS)}, one_to_one(600, 320, 200, 100), output=[300, 200])
    assert dragged(two, (400, 200), (593, 200), reach=10) == corners(100, 100, 500, 200)
    assert dragged(two, (400, 200), (593, 200)) == corners(100, 100, 493, 200)
    assert dragged(two, (400, 300), (593, 327), reach=10, keep=False) == corners(100, 100, 500, 220)
    # in its shape one side lands and the other follows
    assert dragged(two, (400, 300), (592, 428), reach=10, keep=True) == corners(100, 100, 500, 333)


def viewport(call):
    code = page_code("boxOf", "boxFit", "viewportBox", "viewportSet")
    return node(f"{code}\nconsole.log(JSON.stringify({call}));")


def test_a_typed_place_moves_every_point_and_a_typed_size_scales_from_the_left_or_top():
    skew = [[0.1, 0.2], [0.5, 0.2], [0.6, 0.6], [0.1, 0.6]]                 # 100..600 x 100..300
    assert viewport(f"viewportBox({skew}, [1000, 500])") == pytest.approx([100, 100, 500, 200])
    moved = viewport(f"viewportSet({skew}, [1000, 500], 0, 130)")
    assert [v for p in moved for v in p] == pytest.approx([0.13, 0.2, 0.53, 0.2, 0.63, 0.6, 0.13, 0.6])
    wide = viewport(f"viewportSet({skew}, [1000, 500], 2, 250)")
    assert [v for p in wide for v in p] == pytest.approx([0.1, 0.2, 0.3, 0.2, 0.35, 0.6, 0.1, 0.6])
    tall = viewport(f"viewportSet({skew}, [1000, 500], 3, 400)")
    assert [v for p in tall for v in p] == pytest.approx([0.1, 0.2, 0.5, 0.2, 0.6, 1.0, 0.1, 1.0])


def test_a_viewport_filled_is_the_canvass_largest_part_in_its_outputs_shape_where_it_was():
    code = page_code("boxOf", "viewportBox", "viewportIn", "viewportFill", "viewportCorners")

    def fill(box, shape, canvas=(1280, 720)):
        got = node(f"{code}\nconsole.log(JSON.stringify(viewportFill({json.dumps(rect(*box, canvas))}, {json.dumps(canvas)}, {shape})));")
        (x0, y0), (x1, _), (_, y1), _ = [(x * canvas[0], y * canvas[1]) for x, y in got]
        return [round(v, 6) for v in (x0, y0, x1 - x0, y1 - y0)]

    assert fill((0, 0, 1280, 720), 1.6) == [64, 0, 1152, 720]                # a 16:10 projector
    assert fill((0, 100, 320, 200), 1.6) == [0, 0, 1152, 720]                # one at the left stays there
    assert fill((1000, 0, 500, 720), 1.6) == [128, 0, 1152, 720]             # and one past the right comes back in
    assert fill((0, 500, 1280, 100), 6.4) == [0, 450, 1280, 200]             # a strip: up and down
    assert fill((0, 0, 1280, 720), 1366 / 768) == [0, 0, 1280, 720]          # within a pixel of the canvas's shape


def test_a_typed_size_opens_a_region_that_has_none():
    line = [[0.1, 0.2], [0.1, 0.2], [0.1, 0.6], [0.1, 0.6]]                 # no width, 200 px high
    wide = viewport(f"viewportSet({line}, [1000, 500], 2, 250)")
    assert [v for p in wide for v in p] == pytest.approx([0.1, 0.2, 0.35, 0.2, 0.35, 0.6, 0.1, 0.6])
    flat = [[0.1, 0.2], [0.5, 0.2], [0.5, 0.2], [0.1, 0.2]]
    tall = viewport(f"viewportSet({flat}, [1000, 500], 3, 100)")
    assert [v for p in tall for v in p] == pytest.approx([0.1, 0.2, 0.5, 0.2, 0.5, 0.4, 0.1, 0.4])


def test_the_stages_snap_takes_lines_for_each_way():
    code = page_code("mapSnap")
    got = node(f"""{code}
      const s = mapSnap([[0.39, 0.51]], [], [0.02, 0.02], [[0.4, 1], [0.9]]);
      console.log(JSON.stringify([s.points, s.x, s.y]));""")
    assert got == [[[0.4, 0.51]], 0.4, None]


# --- the page, in a browser

SIZE = (640, 360)


def surface(x, y, **more):
    return {"id": "surface1", "from": rect(x, y, 192, 108, SIZE), **more}


def patch(first, second):
    return {"format": 3, "canvas": list(SIZE), "instances": [{"id": "pattern1", "module": "pattern"}] + [
        {"id": mid, "module": "mapping", "params": {"width": 192, "height": 108}, "mapping": {"surfaces": [s]}}
        for mid, s in (("map1", first), ("map2", second))],
        "wires": [{"from": ["pattern1", "picture"], "to": [mid, "picture1"]} for mid in ("map1", "map2")]}


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(patch(surface(64, 36), surface(320, 180, pixels=[320, 180]))))
        app.host.shown_outputs = lambda: ["map1"]           # its projector showing: editing is locked
        end = time.monotonic() + 10
        while not app.host.edit_lock()["locked"]:
            assert time.monotonic() < end
            time.sleep(0.05)
        yield app


class Fields:
    """The Outputs window's viewport fields in a page, and the host's surface."""

    def __init__(self, app, stage):
        self.app, self.stage = app, stage

    def field(self, name):
        return f'#mapping .viewport input[data-field="{name}"]'

    def box(self):
        return "#mapping .viewport input.one"

    def shows(self, *values):
        js = ("[...document.querySelectorAll('#mapping .viewport input[type=\"number\"]')]"
              ".map(e => e.value)")
        want, end = [str(v) for v in values], time.monotonic() + 20
        while self.stage.page.evaluate(js) != want:
            assert time.monotonic() < end, f"the fields show {self.stage.page.evaluate(js)}, not {want}"
            time.sleep(0.05)

    def checked(self, on):
        self.stage.until(f"document.querySelector({json.dumps(self.box())}).checked === {json.dumps(on)}")

    def type(self, name, text):
        page = self.stage.page
        page.evaluate(f"(() => {{ const e = document.querySelector({json.dumps(self.field(name))}); e.focus(); e.select(); }})()")
        page.call("Input.insertText", text=text)
        for kind, more in (("keyDown", {"text": "\r"}), ("keyUp", {})):
            page.call("Input.dispatchKeyEvent", type=kind, key="Enter", code="Enter", windowsVirtualKeyCode=13, **more)
        page.evaluate("document.activeElement.blur()")

    def switch(self):
        x, y, w, h = self.stage.rect(self.box())
        at = (x + w / 2, y + h / 2)
        self.stage.mouse("mouseMoved", at, button="none")
        self.stage.mouse("mousePressed", at, buttons=1)
        self.stage.mouse("mouseReleased", at)

    def surface(self):
        ok, got = self.app.on_frame_thread(lambda: self.app.host.mapping("map1"))
        assert ok, got
        return got["mapping"]["surfaces"][0]

    def comes_to(self, x, y, w, h, pixels):
        end = time.monotonic() + 10
        while True:
            s = self.surface()
            got = [v for p in s["from"] for v in p]
            want = [v for p in rect(x, y, w, h, SIZE) for v in p]
            if (got == pytest.approx(want, abs=1e-9) and s.get("pixels") == pixels) or time.monotonic() > end:
                assert got == pytest.approx(want, abs=1e-9) and s.get("pixels") == pixels, s
                return
            time.sleep(0.05)


def opened(app, browser, view="all"):
    ok, got = app.on_frame_thread(lambda: app.host.edit_layout({"op": "activate", "pane": "mapping"}))
    assert ok, got
    stage = CanvasStage(app, browser)
    page_probe.settle(browser, 2)
    stage.until("!!document.querySelector('#mapping .viewport')")
    if view != "all":
        page_probe.open_output(browser)
    # with one output open, a narrow tile folds the right column away behind Settings
    stage.page.evaluate("(() => { const e = document.querySelector('#mapping .viewport');"
                        " if (e && !e.offsetParent) [...document.querySelectorAll('#mapping .map-fold')]"
                        ".find(b => b.textContent === 'Settings').click(); })()")
    stage.until("!!document.querySelector('#mapping .viewport').offsetParent")
    time.sleep(0.5)                      # its tile and the list laid out
    return stage, Fields(app, stage)


@in_a_browser
@pytest.mark.parametrize("view", ["all", "to"])
def test_the_numbers_and_the_switch_place_the_viewport_while_editing_is_locked(app, view):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        _, fields = opened(app, browser, view)
        fields.shows(64, 36, 192, 108)
        fields.checked(False)
        fields.type("x", "100")
        fields.comes_to(100, 36, 192, 108, None)
        fields.shows(100, 36, 192, 108)
        fields.switch()
        fields.comes_to(100, 36, 192, 108, [100, 36])
        fields.checked(True)
        fields.type("y", "50.4")                            # a move keeps 1:1, on a whole px
        fields.comes_to(100, 50, 192, 108, [100, 50])
        fields.shows(100, 50, 192, 108)
        fields.type("w", "250")                             # a resize turns it off, and keeps its output's shape
        fields.comes_to(100, 50, 250, 141, None)
        fields.checked(False)
        fields.shows(100, 50, 250, 141)


@in_a_browser
@pytest.mark.parametrize("view", ["all", "to"])
def test_fill_canvas_takes_the_outputs_shape_and_is_one_undo(app, view):
    for name, px in (("width", 1280), ("height", 800)):         # on a 640 x 360 canvas
        app.host.apply_control_message(f"/lumensynth/map1/{name}", [px])
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage, fields = opened(app, browser, view)
        fields.shows(64, 36, 192, 108)
        stage.page.evaluate("document.querySelector('#mapping .viewport button.fill').click()")
        fields.comes_to(0, 0, 576, 360, None)               # its middle was at the left: so is this
        fields.shows(0, 0, 576, 360)
        fields.type("x", "40")                              # then it is placed by hand
        fields.comes_to(40, 0, 576, 360, None)
        for back in ((0, 0, 576, 360), (64, 36, 192, 108)):
            ok, got = app.on_frame_thread(lambda: app.host.apply_edits([{"op": "outputs_undo"}], outputs=True))
            assert ok, got
            fields.comes_to(*back, None)


@in_a_browser
def test_a_drag_in_all_outputs_keeps_1_to_1_and_snaps_to_the_other_viewport(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage, fields = opened(app, browser)
        stage.until("!!document.querySelector('#mapping rect.vhandle')")
        fields.switch()
        fields.comes_to(64, 36, 192, 108, [64, 36])
        time.sleep(0.5)                                     # the page has it too
        _, _, width, _ = stage.frame()
        px = width / SIZE[0]                                # screen px a canvas px
        x, y = stage.middle()
        stage.drag((x, y), (x + 62 * px, y))                # its right side 2 px short of map2's left
        fields.comes_to(128, 36, 192, 108, [128, 36])
        fields.shows(128, 36, 192, 108)
        time.sleep(1.2)                                     # past the drag's hold on what is shown
        x, y = stage.middle()
        stage.drag((x, y), (x - 6, y))                      # near enough to snap back to where it was
        time.sleep(1.2)
        fields.comes_to(128, 36, 192, 108, [128, 36])
        x, y = stage.middle()                               # Ctrl once it is under way: no snap; still whole px
        stage.mouse("mouseMoved", (x, y), button="none")
        stage.mouse("mousePressed", (x, y), buttons=1)
        for k in range(1, 9):
            stage.mouse("mouseMoved", (x - 6 * k / 8, y), buttons=1, modifiers=CTRL)
        stage.mouse("mouseReleased", (x - 6, y), modifiers=CTRL)
        left = round(128 - 6 / px)
        fields.comes_to(left, 36, 192, 108, [left, 36])


@in_a_browser
def test_the_switch_is_off_and_says_why_for_a_surface_that_isnt_straight(app):
    app.on_frame_thread(lambda: app.host.load_patch(patch(surface(64, 36, turn=1), surface(320, 180))))
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage, fields = opened(app, browser)
        fields.shows(64, 36, 192, 108)
        stage.until(f"document.querySelector({json.dumps(fields.box())}).disabled")
        assert stage.page.evaluate("document.querySelector('#mapping .viewport .why').textContent") == "No 1:1: it is turned"
        assert stage.rect("#mapping .viewport .why")[2] > 100        # to be read, in a narrow pane too
        height = stage.rect("#mapping .viewport")[3]
        stage.page.evaluate("document.querySelector('#mapping .viewport .why').textContent = ''")
        assert stage.rect("#mapping .viewport")[3] == height         # the stage below doesn't jump


def input_view(app, browser):
    """The Outputs window on map1's Input view: (stage, window point of a canvas px)."""
    ok, got = app.on_frame_thread(lambda: app.host.edit_layout({"op": "activate", "pane": "mapping"}))
    assert ok, got
    stage = Stage(app, CanvasStage(app, browser).page)
    page_probe.settle(browser, 2)
    page_probe.open_output(browser)
    stage.page.evaluate("[...document.querySelectorAll('#mapping button')].find(b => b.textContent === 'Input').click()")
    stage.until("!!document.querySelector('#mapping circle[data-key]')")
    time.sleep(0.5)
    return stage, lambda x, y: stage.at(x / SIZE[0], y / SIZE[1])


@in_a_browser
@pytest.mark.parametrize("off", [False, True])
def test_a_drag_in_the_input_view_snaps_to_the_other_viewports_of_its_picture(app, off):
    # off: the dragged surface is switched off and takes a picture no other surface does
    second = surface(400, 220, pixels=[400, 220])
    made = patch(surface(64, 36), second)
    if off:
        made["instances"].append({"id": "pattern2", "module": "pattern"})
        made["instances"][1]["params"]["surface1_visible"] = False
        made["wires"][0] = {"from": ["pattern2", "picture"], "to": ["map1", "picture1"]}
    app.on_frame_thread(lambda: app.host.load_patch(made))
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage, at = input_view(app, browser)
        stage.drag(at(160, 90), at(160 + 142, 90))          # its right side 2 px short of map2's left
        left = 206 if off else 208
        end = time.monotonic() + 10
        while True:
            ok, got = app.on_frame_thread(lambda: app.host.mapping("map1"))
            assert ok, got
            x = got["mapping"]["surfaces"][0]["from"][0][0] * SIZE[0]
            if x == pytest.approx(left, abs=0.6) or time.monotonic() > end:
                break
            time.sleep(0.05)
        assert x == pytest.approx(left, abs=0.6 if off else 1e-6)
