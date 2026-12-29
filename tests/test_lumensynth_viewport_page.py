"""A viewport's numbers, 1:1 switch and snapping on the page (#972): X, Y, W and H in canvas px and
the 1:1 switch, in the Canvas view (the picked Mapping's surface) and the Mapping pane (the current
one); dragging on the Canvas view, with edges snapping to the canvas's and the other viewports'.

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


def state(*regions, canvas=CANVAS):
    """A state as the page is sent it: a Mapping for each of `regions` (its surface's fields),
    every one taking the same picture."""
    instances = [{"id": "pattern1", "name": "Pattern", "params": []}]
    wires = []
    for i, fields in enumerate(regions, 1):
        instances.append({"id": f"map{i}", "name": f"Map {i}", "params": [],
                          "mapping": {"colour": "#ff0000", "mapping": {"surfaces": [{"id": "surface1", "input": 1, **fields}]}}})
        wires.append({"from": ["pattern1", "picture"], "to": [f"map{i}", "picture1"]})
    return {"canvas": canvas, "instances": instances, "graph": {"wires": wires}}


def one_to_one(x, y, w=300, h=200):
    return {"from": rect(x, y, w, h, CANVAS), "pixels": [x, y]}


def dragged(scene_state, start, end, snap=None, selected="map1"):
    """What canvasEdit sends for a drag from `start` to `end`, canvas px: {n: [x, y] px}."""
    def frac(p):
        return [p[0] / CANVAS[0], p[1] / CANVAS[1]]

    reach = [snap / CANVAS[0], snap / CANVAS[1]] if snap else None
    got = run_js(f"""
      const scene = canvasScene(STATE, {json.dumps(selected)});
      canvasEdit.down(scene, {json.dumps(frac(start))}, [0.008, 0.016]);
      return canvasEdit.move({json.dumps(frac(end))}, {json.dumps(reach)});""", scene_state)
    return {n: [round(x * CANVAS[0], 6), round(y * CANVAS[1], 6)] for n, x, y in got["points"]}


def corners(x, y, w, h):
    return {1: [x, y], 2: [x + w, y], 3: [x + w, y + h], 4: [x, y + h]}


def test_a_1_to_1_viewport_dragged_moves_by_whole_pixels():
    got = dragged(state(one_to_one(100, 100)), (250, 200), (273.4, 205.55))
    assert got == corners(123, 106, 300, 200)


def test_a_viewport_without_1_to_1_moves_as_far_as_dragged():
    got = dragged(state({"from": rect(100, 100, 300, 200, CANVAS)}), (250, 200), (273.4, 205.55))
    assert got == corners(123.4, 105.55, 300, 200)


def test_a_corner_of_a_1_to_1_viewport_resizes_it_as_a_rectangle():
    got = dragged(state(one_to_one(100, 100)), (400, 300), (450.3, 349.8))
    assert got == corners(100, 100, 350, 250)
    got = dragged(state(one_to_one(100, 100)), (100, 100), (150, 120))       # the top-left: the far one held
    assert got == corners(150, 120, 250, 180)
    got = dragged(state(one_to_one(100, 100)), (400, 100), (50, 450))        # past the far corner: 1 px is left
    assert got == corners(100, 299, 1, 1)


def test_a_corner_of_a_viewport_without_1_to_1_moves_alone():
    got = dragged(state({"from": rect(100, 100, 300, 200, CANVAS)}), (400, 300), (450, 350))
    assert got == {3: [450, 350]}


@pytest.mark.parametrize("to, lands", [
    ((250 + 292, 200), (400, 100)),        # its sides on the other viewport's, which begins at 400
    ((250 - 93, 200), (0, 100)),           # on the canvas's left edge
    ((250, 200 - 92), (100, 0)),           # its top on the canvas's
    ((250, 200 + 192), (100, 300)),        # its bottom on the canvas's
    ((250 + 40, 200), (140, 100))],        # near nothing: where it was dragged
    ids=["another viewport", "left edge", "top edge", "bottom edge", "nothing near"])
def test_a_dragged_viewports_edges_snap(to, lands):
    got = dragged(state(one_to_one(100, 100), one_to_one(400, 100)), (250, 200), to, snap=10)
    assert got == corners(*lands, 300, 200)


def test_a_dragged_corner_snaps_and_snap_off_moves_it_as_dragged():
    two = state({"from": rect(100, 100, 300, 200, CANVAS)}, one_to_one(600, 320, 200, 100))
    assert dragged(two, (400, 300), (593, 327), snap=10) == {3: [600, 320]}
    assert dragged(two, (400, 300), (593, 327)) == {3: [593, 327]}


def viewport(call):
    code = page_code("viewportBox", "viewportSet")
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


def test_a_typed_size_opens_a_region_that_has_none():
    line = [[0.1, 0.2], [0.1, 0.2], [0.1, 0.6], [0.1, 0.6]]                 # no width, 200 px high
    wide = viewport(f"viewportSet({line}, [1000, 500], 2, 250)")
    assert [v for p in wide for v in p] == pytest.approx([0.1, 0.2, 0.35, 0.2, 0.35, 0.6, 0.1, 0.6])
    flat = [[0.1, 0.2], [0.5, 0.2], [0.5, 0.2], [0.1, 0.2]]
    tall = viewport(f"viewportSet({flat}, [1000, 500], 3, 100)")
    assert [v for p in tall for v in p] == pytest.approx([0.1, 0.2, 0.5, 0.2, 0.5, 0.4, 0.1, 0.4])


def test_the_mapping_panes_snap_takes_lines_for_each_way():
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
    """A pane's viewport fields in a page, and the host's surface."""

    def __init__(self, app, stage, pane):
        self.app, self.stage, self.pane = app, stage, pane

    def field(self, name):
        return f'#{self.pane} .viewport input[data-field="{name}"]'

    def box(self):
        return f'#{self.pane} .viewport input[type="checkbox"]'

    def shows(self, *values):
        js = (f"[...document.querySelectorAll('#{self.pane} .viewport input[type=\"number\"]')]"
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


def opened(app, browser, pane):
    ok, got = app.on_frame_thread(lambda: app.host.edit_layout({"op": "activate", "pane": pane}))
    assert ok, got
    stage = CanvasStage(app, browser)
    page_probe.settle(browser, 2)
    stage.until(f"!!document.querySelector('#{pane} .viewport')")
    # a narrow Mapping pane folds its right column away behind Settings
    stage.page.evaluate("(() => { const e = document.querySelector('#mapping .viewport');"
                        " if (e && !e.offsetParent) [...document.querySelectorAll('#mapping .map-fold')]"
                        ".find(b => b.textContent === 'Settings').click(); })()")
    stage.until(f"!!document.querySelector('#{pane} .viewport').offsetParent")
    time.sleep(0.5)                      # its tile and the list laid out
    return stage, Fields(app, stage, pane)


@in_a_browser
@pytest.mark.parametrize("pane", ["canvas", "mapping"])
def test_the_numbers_and_the_switch_place_the_viewport_while_editing_is_locked(app, pane):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        _, fields = opened(app, browser, pane)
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
        fields.type("w", "250")                             # a resize turns it off
        fields.comes_to(100, 50, 250, 108, None)
        fields.checked(False)
        fields.shows(100, 50, 250, 108)


@in_a_browser
def test_a_drag_on_the_canvas_view_keeps_1_to_1_and_snaps_to_the_other_viewport(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage, fields = opened(app, browser, "canvas")
        stage.until("!!document.querySelector('#canvas circle.handle')")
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
        stage, fields = opened(app, browser, "canvas")
        fields.shows(64, 36, 192, 108)
        stage.until(f"document.querySelector({json.dumps(fields.box())}).disabled")
        assert stage.page.evaluate("document.querySelector('#canvas .viewport .why').textContent") == "No 1:1: it is turned"
        assert stage.rect("#canvas .viewport .why")[2] > 100        # to be read, in a narrow pane too
        height = stage.rect("#canvas .viewport")[3]
        stage.page.evaluate("document.querySelector('#canvas .viewport .why').textContent = ''")
        assert stage.rect("#canvas .viewport")[3] == height         # the stage below doesn't jump


def input_view(app, browser):
    """The Mapping pane on map1's Input view: (stage, window point of a canvas px)."""
    ok, got = app.on_frame_thread(lambda: app.host.edit_layout({"op": "activate", "pane": "mapping"}))
    assert ok, got
    stage = Stage(app, CanvasStage(app, browser).page)
    page_probe.settle(browser, 2)
    stage.until("!!document.querySelector('#mapping .map-frame')")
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
