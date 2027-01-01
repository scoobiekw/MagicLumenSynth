"""The Outputs window (scoobiekw/MagicLumenSynth#974): it opens on every output's viewport over the
picture (All outputs), a double-click opens one output, and "All outputs" and Esc step back out, on one
stage; the pick is the node graph's; an edge drags alone, a corner keeps the viewport in its output's
shape unless Shift frees it; and over All outputs the mouse shows on the wall of the output it is over.

viewportOut (where a point of the picture shows on an output) runs under Node, checked against what
the host draws; the rest drives the real page in a headless Edge or Chrome with real pointer and key
events."""
import json
import os
import sys
import time

import numpy as np
import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
import test_lumensynth_viewport as viewports  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from test_lumensynth_canvas_stage import SHIFT  # noqa: E402
from test_lumensynth_canvas_stage import CanvasStage  # noqa: E402
from test_lumensynth_mapping import ctx  # noqa: E402, F401
from test_lumensynth_mapping import make_host  # noqa: E402
from test_lumensynth_mapping_pointer import comes_to  # noqa: E402
from test_lumensynth_mapping_stage import CTRL  # noqa: E402
from test_lumensynth_mapping_stage import in_a_browser  # noqa: E402
from test_lumensynth_projectors import Senders  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402
from test_lumensynth_save import sends_through  # noqa: E402
from test_lumensynth_viewport import rect  # noqa: E402

# --- where a point of the picture shows on an output

CANVAS = (640, 360)
FROM = [[0.1, 0.15], [0.8, 0.1], [0.85, 0.9], [0.15, 0.8]]
PIN = [[0.05, 0.1], [0.9, 0.0], [1.0, 0.95], [0.0, 0.9]]
BENT = {"rows": 2, "cols": 2, "smooth": False, "cols_at": [0, 0.3, 1],
        "points": [[0, 0], [0.4, 0.05], [1, 0], [0.05, 0.5], [0.35, 0.6], [0.95, 0.5], [0, 1], [0.3, 0.95], [1, 1]]}
PLACES = [(0.2, 0.25), (0.5, 0.5), (0.7, 0.3), (0.3, 0.7), (0.75, 0.75), (0.45, 0.2)]


@pytest.mark.parametrize("fields", [{}, {"turn": 1}, {"turn": 3, "flip": [True, False]}, {"flip": [False, True]},
                                    {"mesh": BENT}, {"mesh": BENT, "turn": 2, "flip": [True, False]}],
                         ids=["pinned", "turned", "turned and flipped", "flipped", "meshed", "meshed, turned and flipped"])
def test_a_point_of_the_picture_is_found_where_the_output_draws_it(ctx, fields):  # noqa: F811
    code = page_code("quadTerms", "quadMap", "quadUnit", "viewportOut")
    with make_host(ctx) as host:
        host.load_patch(viewports.patch(CANVAS, (400, 300), spacing=0.25, **{"from": FROM, "to": PIN, **fields}))
        host.run_frame()
        picture, output = viewports.canvas_picture(host), viewports.output_picture(host)
        surface = viewports.surface(host)

    def seen(image, p):
        h, w = image.shape[:2]
        return float(image[int(p[1] * h), int(p[0] * w), 0])

    def drawn_at(s):
        got = node(f"{code}\nconst s = {json.dumps(s)};\n"
                   f"console.log(JSON.stringify({json.dumps(PLACES)}.map(p => viewportOut(s, p))));")
        return [seen(output, p) for p in got]

    want = [seen(picture, p) for p in PLACES]
    assert max(want) - min(want) > 0.3                                  # places that can be told apart
    assert drawn_at(surface) == pytest.approx(want, abs=0.08)
    assert drawn_at({**surface, "flip": [not f for f in surface["flip"]]}) != pytest.approx(want, abs=0.08)


# --- the page

SIZE = (640, 360)
LEFT, RIGHT, WALL = (40, 40, 200, 100), (360, 40, 200, 100), (200, 240, 200, 50)     # viewports, canvas px


def output(mid, name, box, size, **mapping):
    return {"id": mid, "name": name, "module": "mapping", "params": {"width": size[0], "height": size[1], "sender": name},
            "mapping": {"surfaces": [{"id": "surface1", "from": rect(*box, SIZE)}], **mapping}}


PATCH = {"format": 3, "canvas": list(SIZE), "instances": [
    {"id": "black", "module": "solid", "params": {"color": "#000000"}},
    output("map1", "Left", LEFT, (400, 200), fit=True), output("map2", "Right", RIGHT, (400, 200), fit=True),
    output("map3", "Wall", WALL, (400, 100), fit=False)],
    "wires": [{"from": ["black", "picture"], "to": [mid, "picture1"]} for mid in ("map1", "map2", "map3")]}


class Window(CanvasStage):
    """The Outputs window in a page: what it shows, a mouse and keys on it, and the host's viewports."""

    def report(self):
        return self.page.evaluate("mappingReport()")

    def shows(self, view, picked):
        self.until(f"mappingReport().view === '{view}' && mappingReport().mapping === '{picked}'")
        time.sleep(0.3)                  # and laid out

    def px(self, x, y):
        """The window point of a canvas px."""
        return self.at(x / SIZE[0], y / SIZE[1])

    def click(self, at, count=1, modifiers=0):
        self.mouse("mouseMoved", at, button="none", modifiers=modifiers)
        for n in range(1, count + 1):
            for kind, buttons in (("mousePressed", 1), ("mouseReleased", 0)):
                self.page.call("Input.dispatchMouseEvent", type=kind, x=at[0], y=at[1], button="left", buttons=buttons,
                               modifiers=modifiers, clickCount=n)

    def press(self, selector, count=1):
        x, y, w, h = self.rect(selector)
        self.click((x + w / 2, y + h / 2), count)

    def button(self, text):
        self.page.evaluate("[...document.querySelectorAll('#mapping .map-head button')]"
                           f".find(b => b.textContent.endsWith({json.dumps(text)})).click()")

    def row(self, mid, part=".proj-name"):
        return f'#mapping .proj-line[data-id="{mid}"] {part}'

    def viewport(self, mid):
        ok, got = self.app.on_frame_thread(lambda: self.app.host.mapping(mid))
        assert ok, got
        s = got["mapping"]["surfaces"][0]
        (x0, y0), _, (x1, y1), _ = s["from"]
        return [x0 * SIZE[0], y0 * SIZE[1], (x1 - x0) * SIZE[0], (y1 - y0) * SIZE[1]], s.get("pixels")

    def lands(self, mid, box, within=1.01, pixels=None):
        end = time.monotonic() + 10
        while True:
            got, one = self.viewport(mid)
            if (got == pytest.approx(box, abs=within) and one == pixels) or time.monotonic() > end:
                assert got == pytest.approx(box, abs=within) and one == pixels, (got, one)
                return got
            time.sleep(0.05)

    def cursor(self):
        return self.page.evaluate("getComputedStyle(document.querySelector('#mapping .map-stage')).cursor")


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        sends_through(app, Senders())
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        yield app


@pytest.fixture
def window(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = Window(app, browser)
        page_probe.settle(browser, len(PATCH["instances"]))
        browser.evaluate("mappingPane.setFull(true)")           # the whole window: room for both columns
        s.until("mappingReport().full && document.querySelectorAll('#mapping polygon.region').length === 3"
                " && !!document.querySelector('#mapping rect.vhandle')")
        time.sleep(0.5)
        yield s


@in_a_browser
def test_it_opens_on_all_outputs_and_a_double_click_opens_one_and_back_out_again(app, window):
    s = window
    s.shows("all", "map1")
    assert s.report()["regions"] == 3 and s.report()["picture"] == "black"
    names = "[...document.querySelectorAll('#mapping .proj-list .proj-name')].map(e => e.textContent)"
    shown = "[...document.querySelectorAll('#mapping .one-only')].filter(e => e.offsetParent).length"
    assert s.page.evaluate(names) == ["Left", "Right", "Wall"] and s.page.evaluate(shown) == 0
    s.page.evaluate("document.querySelector('#mapping .map-stage').focus()")
    s.key("=", "Equal", 187, CTRL)                              # a zoom, to be found again
    time.sleep(0.3)
    zoomed = s.frame()

    s.click(s.px(460, 90), count=2)                             # Right's viewport
    s.shows("to", "map2")
    assert s.page.evaluate(names) == ["Left", "Right", "Wall"] and s.page.evaluate(shown) > 0
    assert s.page.evaluate("[...document.querySelectorAll('#mapping .all-only')].every(e => !e.offsetParent)")
    assert s.page.evaluate("document.querySelectorAll('#mapping circle[data-key]').length") == 4      # its corners
    assert s.viewport("map2")[0] == pytest.approx(RIGHT)        # the double-click moved nothing
    s.button("All outputs")
    s.shows("all", "map2")
    assert s.frame() == pytest.approx(zoomed, abs=1)

    s.press(s.row("map3"), count=2)                             # from the list, too
    s.shows("to", "map3")
    s.key("Escape", "Escape", 27)
    s.shows("all", "map3")
    assert s.report()["full"]                                   # one step at a time
    s.key("Escape", "Escape", 27)
    s.until("!mappingReport().full")


@in_a_browser
def test_a_pick_in_either_view_the_list_or_the_node_graph_is_one_pick(app, window):
    s = window

    def picked(mid, name):
        s.until(f"mappingReport().mapping === '{mid}' && document.querySelector('#mapping .map-outname').textContent === '{name}'"
                f" && document.querySelector('#mapping .proj-line.selected').dataset.id === '{mid}'")
        s.until(f"[...document.querySelectorAll('#graph .node.selected')].map(g => g.dataset.id).join() === '{mid}'")
        end = time.monotonic() + 10
        while app.selection["instance"] != mid:
            assert time.monotonic() < end
            time.sleep(0.05)

    s.click(s.px(460, 90))
    picked("map2", "Right")
    assert s.page.evaluate("document.querySelector('#mapping rect.vhandle').dataset.mapping") == "map2"
    s.press(s.row("map3"))
    picked("map3", "Wall")
    app.select("map1")                                          # a node-graph click, there or in another window
    s.until("mappingReport().mapping === 'map1'")
    assert s.report()["view"] == "all"                          # which leaves the window on all of them
    s.click(s.px(460, 90), count=2)
    s.shows("to", "map2")
    picked("map2", "Right")
    time.sleep(0.3)                                             # both clicks' picks have reached the app
    app.select("map3")                                          # and with one open, opens that one
    s.shows("to", "map3")


@in_a_browser
def test_an_edge_moves_alone_a_corner_keeps_the_shape_and_shift_frees_it(app, window):
    s = window
    s.page.evaluate("[...document.querySelectorAll('#mapping .map-head button')].find(b => b.textContent === 'Snap').click()")
    x, y, w, h = LEFT
    s.mouse("mouseMoved", s.px(x + w, y + h / 2), button="none")
    assert s.cursor() == "ew-resize"
    s.mouse("mouseMoved", s.px(x + w, y + h), button="none")
    assert s.cursor() == "nwse-resize"
    s.mouse("mouseMoved", s.px(x + w / 2, y + h / 2), button="none")
    assert s.cursor() == "move"

    s.drag(s.px(x + w, y + h / 2), s.px(x + w + 40, y + h / 2 + 30))
    s.lands("map1", [x, y, w + 40, h])                          # its right side alone
    time.sleep(1.2)                                             # past the drag's hold on what is shown
    s.drag(s.px(x + w / 2, y), s.px(x + w / 2, y + 20))
    s.lands("map1", [x, y + 20, w + 40, h - 20])                # its top alone
    time.sleep(1.2)
    s.drag(s.px(x + w + 40, y + h), s.px(x + 300, y + 170))
    s.lands("map1", [x, y + 20, 300, 150], within=2.1)          # a corner: 2:1 again, as its output is
    time.sleep(1.2)
    s.drag(s.px(x + 300, y + 170), s.px(x + 200, y + 160), modifiers=SHIFT)
    s.lands("map1", [x, y + 20, 200, 140])                      # any shape
    time.sleep(1.2)
    s.drag(s.px(x + 100, y + 90), s.px(x + 120, y + 100))
    s.lands("map1", [x + 20, y + 30, 200, 140])                 # the middle: all of it
    for _ in range(5):
        s.key("z", "KeyZ", 90, CTRL)
        time.sleep(0.3)
    s.lands("map1", LEFT, within=1e-6)                          # five drags, five steps


@in_a_browser
def test_shift_pressed_with_the_drag_under_way_frees_the_corner_at_once(app, window):
    s, (x, y, w, h) = window, LEFT
    s.page.evaluate("[...document.querySelectorAll('#mapping .map-head button')].find(b => b.textContent === 'Snap').click()")
    kept = [x, y, 250, 125]                                     # 2:1, where the pointer is nearest its diagonal
    s.drag(s.px(x + w, y + h), s.px(x + w + 60, y + h + 5), release=False)
    s.lands("map1", kept, within=2.1)
    s.page.call("Input.dispatchKeyEvent", type="rawKeyDown", key="Shift", code="ShiftLeft", windowsVirtualKeyCode=16, modifiers=SHIFT)
    s.lands("map1", [x, y, 260, 105], within=2.1)
    s.page.call("Input.dispatchKeyEvent", type="keyUp", key="Shift", code="ShiftLeft", windowsVirtualKeyCode=16)
    s.mouse("mouseMoved", s.px(x + w + 61, y + h + 5), buttons=1)          # let go, it acts at the next move
    s.lands("map1", kept, within=2.1)
    s.mouse("mouseReleased", s.px(x + w + 60, y + h + 5))


@in_a_browser
def test_a_resized_viewport_is_no_longer_1_to_1_and_its_edge_snaps_to_the_others(app, window):
    s = window
    x, y, w, h = WALL
    s.click(s.px(x + 20, y + 25))
    s.shows("all", "map3")
    s.page.evaluate("document.querySelector('#mapping .viewport input.one').click()")
    s.lands("map3", [x, y, 400, 100], pixels=[x, y])            # its output's size
    time.sleep(1.2)
    s.drag(s.px(x + 200, y + 50), s.px(x + 230, y + 50))
    s.lands("map3", [x + 30, y, 400, 100], pixels=[x + 30, y], within=1.01)     # moved: 1:1 still
    time.sleep(1.2)
    left, scale = x + 30, s.frame()[2] / SIZE[0]
    s.drag(s.px(left, y + 50), s.px(LEFT[0] + LEFT[2] + 4 / scale, y + 50))        # to 4 screen px short of Left's right side
    s.lands("map3", [240, y, left + 400 - 240, 100], within=1e-6)                # landed on it


@in_a_browser
def test_a_typed_width_changes_the_height_with_it_unless_the_lock_is_off(app, window):
    s = window

    def typed(field, text):
        s.page.evaluate(f"(() => {{ const e = document.querySelector('#mapping .viewport input[data-field=\"{field}\"]');"
                        " e.focus(); e.select(); })()")
        s.page.call("Input.insertText", text=text)
        s.key("Tab", "Tab", 9)

    x, y, w, h = LEFT
    typed("w", "300")
    s.lands("map1", [x, y, 300, 150], within=1e-6)
    s.until("document.activeElement.dataset.field === 'h' && document.activeElement.value === '150'")     # Tab went on to it
    typed("h", "100")
    s.lands("map1", [x, y, 200, 100], within=1e-6)
    s.page.evaluate("document.querySelector('#mapping .viewport input.keeps').click()")
    typed("w", "250")
    s.lands("map1", [x, y, 250, 100], within=1e-6)
    time.sleep(1.2)
    s.drag(s.px(x + 250, y + 100), s.px(x + 270, y + 180))      # and a corner is free without Shift
    s.lands("map1", [x, y, 270, 180])


@in_a_browser
def test_a_locked_output_isnt_moved_and_its_surface_keeps_its_fields(app, window):
    s, (x, y, w, _) = window, LEFT
    s.press(s.row("map1", ".proj-lock"))
    s.until("STATE.instances.find(i => i.id === 'map1').mapping.locked && !document.querySelector('#mapping rect.vhandle')")
    s.drag(s.px(x + 100, y + 50), s.px(x + 150, y + 80))
    s.drag(s.px(x + w, y + 50), s.px(x + w + 50, y + 50))
    s.page.evaluate("document.querySelector('#mapping .map-stage').focus()")
    s.key("ArrowRight", "ArrowRight", 39)
    time.sleep(0.8)
    assert s.viewport("map1")[0] == pytest.approx(LEFT)
    assert "is locked" in s.page.evaluate("document.querySelector('#mapping .map-moving').textContent")


@in_a_browser
def test_the_lists_buttons_solo_hide_colour_and_show_the_test_card(app, window):
    s = window

    def regions(*ids):
        s.until("[...new Set([...document.querySelectorAll('#mapping polygon.region')].map(e => e.dataset.mapping))].sort().join()"
                f" === '{','.join(ids)}'")

    s.press(s.row("map2", ".proj-solo"))
    regions("map2")
    s.press(s.row("map2", ".proj-solo"))
    s.press(s.row("map1", ".proj-hide"))
    regions("map2", "map3")
    assert "is hidden" in s.page.evaluate("document.querySelector('#mapping .map-moving').textContent")
    s.press(s.row("map1", ".proj-hide"))
    regions("map1", "map2", "map3")
    s.press(s.row("map3", ".proj-card-on"))
    s.until("STATE.instances.find(i => i.id === 'map3').params.find(p => p.id === 'test_card').value")
    s.press(s.row("map2", ".swatch"))
    s.press(s.row("map2", ".palette .swatch:nth-child(4)"))
    colour = s.page.evaluate(f"document.querySelector({json.dumps(s.row('map2', '.palette .swatch:nth-child(4)'))}).dataset.colour")
    s.until(f"STATE.instances.find(i => i.id === 'map2').mapping.colour === '{colour}'")
    assert s.report()["mapping"] == "map1"                      # a control's click isn't a pick


@in_a_browser
def test_the_keys_that_need_an_output_open_do_nothing_in_all_outputs(app, window):
    s = window
    s.click(s.px(460, 90))
    s.shows("all", "map2")
    before = app.on_frame_thread(lambda: app.host.mapping("map2"))
    s.key("Delete", "Delete", 46)
    s.until("document.querySelector('#mapping .map-foot .bad').textContent.includes('Open an output')")
    s.key("d", "KeyD", 68, CTRL)
    s.key("r", "KeyR", 82)
    time.sleep(0.5)
    assert app.on_frame_thread(lambda: app.host.mapping("map2")) == before
    s.key("e", "KeyE", 69)                                      # these are the picked output's in either view
    s.until("STATE.instances.find(i => i.id === 'map2').params.find(p => p.id === 'edit').value")
    s.key("ArrowRight", "ArrowRight", 39)
    s.lands("map2", [RIGHT[0] + 1, *RIGHT[1:]], within=1e-6)


@in_a_browser
def test_over_all_outputs_the_mouse_shows_on_the_wall_of_the_output_it_is_over(app, window):
    s = window
    s.page.evaluate("mappingList.flip(STATE, 'map2', 'edit')")
    s.until("STATE.instances.find(i => i.id === 'map2').params.find(p => p.id === 'edit').value")
    s.mouse("mouseMoved", s.px(RIGHT[0] + 0.3 * RIGHT[2], RIGHT[1] + 0.6 * RIGHT[3]), button="none")
    comes_to(app, (0.3, 0.6), mid="map2")
    s.mouse("mouseMoved", s.px(100, 90), button="none")         # Left's Edit is off
    comes_to(app, None, mid="map2")


@in_a_browser
def test_another_patch_and_the_open_output_removed_go_back_to_all_outputs(app, window):
    s = window
    s.click(s.px(460, 90), count=2)
    s.shows("to", "map2")
    app.on_frame_thread(lambda: app.host.remove_instance("map2"))
    s.shows("all", "map1")
    s.click(s.px(100, 90), count=2)
    s.shows("to", "map1")
    app.on_frame_thread(lambda: app.host.load_patch(PATCH))
    s.until("mappingReport().view === 'all' && mappingReport().regions === 3")


@in_a_browser
def test_the_input_view_resizes_by_an_edge_and_a_corner_there_still_moves_alone(app, window):
    s, (x, y, w, h) = window, LEFT
    s.click(s.px(100, 90), count=2)
    s.shows("to", "map1")
    s.button("Input")
    s.shows("from", "map1")
    s.page.evaluate("[...document.querySelectorAll('#mapping .map-head button')].find(b => b.textContent === 'Snap').click()")
    s.drag(s.px(x + w, y + h / 2), s.px(x + w + 30, y + h / 2))
    s.lands("map1", [x, y, w + 30, h])
    time.sleep(1.2)
    s.drag(s.px(x, y), s.px(x - 20, y - 10))
    s.until("Math.abs(STATE.instances.find(i => i.id === 'map1').mapping.mapping.surfaces[0].from[0][0] * 640 - 20) < 1.5")
    corners = s.page.evaluate("STATE.instances.find(i => i.id === 'map1').mapping.mapping.surfaces[0].from")
    assert np.array(corners[1:]) * SIZE == pytest.approx(np.array([[x + w + 30, y], [x + w + 30, y + h], [x, y + h]]), abs=1.01)
