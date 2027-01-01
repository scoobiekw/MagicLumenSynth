"""The Outputs window's stage (scoobiekw/MagicLumenSynth#955): it pans, zooms, has scrollbars and Fit,
and drags as the node graph does, so that a corner dragged out of view can be got back. The view's
own functions (mapScale, mapFit, mapZoom, mapReach, mapSees) run under Node, where it is installed;
the rest drives the real page in a headless Edge or Chrome with real pointer and key events."""
import json
import os
import re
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
from key_dispatch import page as page_text  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

# --- the view's own functions: a 100 x 50 frame in a 232 x 132 stage (200 x 100 inside the pad)

def view(body):
    options = re.search(r"^const MAP_VIEW = \{.*?\};$", page_text(), re.M)
    assert options
    code = page_code("mapScale", "mapFit", "mapZoom", "mapReach", "mapSees")
    return node(f"{options.group(0)}\n{code}\nconsole.log(JSON.stringify((() => {{ {body} }})()));")


def test_fit_with_everything_in_the_frame_is_todays_view():
    assert view("return mapFit(100, 50, 232, 132, [0, 0, 1, 1]);") == {"s": 2, "x": 16, "y": 16}


def test_fit_takes_in_a_point_left_of_the_frame_and_never_zooms_past_todays_view():
    # a frame to the left again: 200 x 50 to show, so 1 px a px, centred on the frame's left edge
    assert view("return mapFit(100, 50, 232, 132, [-1, 0, 1, 1]);") == {"s": 1, "x": 116, "y": 41}
    assert view("return mapFit(100, 50, 232, 132, [0, 0, 0.5, 0.5]).s;") == 2


def test_a_zoom_keeps_what_is_under_the_pointer_there():
    assert view("return mapZoom({s: 2, x: 16, y: 16}, [116, 66], 2, 2, 2);") == {"s": 4, "x": -84, "y": -34}


def test_a_zoom_goes_from_a_quarter_of_todays_view_or_what_fit_needs_to_eight_times():
    assert view("""const v = {s: 2, x: 16, y: 16}, z = (factor, fitted) => mapZoom(v, [0, 0], factor, 2, fitted).s;
                   return [z(1000, 2), z(0.001, 2), z(0.001, 0.1)];""") == [16, 0.5, 0.1]


def test_a_view_past_eight_times_after_a_resize_never_zooms_the_wrong_way():
    assert view("""const z = factor => mapZoom({s: 20, x: 0, y: 0}, [0, 0], factor, 2, 2).s;
                   return [z(1.25), z(0.8)];""") == [20, 16]


def test_a_scrollbar_is_there_only_while_something_is_out_of_view():
    assert view("return mapReach(16, 184, 200);") is None
    got = view("return mapReach(-100, 200, 200);")
    assert (got["a"], got["b"], got["thumb"], got["at"]) == (-140, 240, 100, 70)


def test_nothing_in_view_is_the_frame_and_every_point_outside_the_stage():
    assert view("""const see = (x, points) => mapSees({x, y: 0}, 100, 100, 200, 200, points);
                   return [see(0, []), see(-200, []), see(-200, [[2.5, 0.5]])];""") == [True, False, True]


# --- the page, in a browser

FROM_TO = [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]
PATCH = {"format": 3, "canvas": [64, 48], "instances": [
    {"id": "pattern1", "module": "pattern"},
    {"id": "map1", "module": "mapping", "mapping": {
        "surfaces": [{"id": "surface1", "name": "Door", "from": FROM_TO, "to": FROM_TO}]}}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]}
EDITS = [{"op": "map_mesh", "id": "map1", "surface": "surface1", "rows": 2, "cols": 2},
         {"op": "map_add", "id": "map1", "mask": {"points": [[0.1, 0.1], [0.2, 0.1], [0.15, 0.2]]}}]     # clear of the handles

in_a_browser = pytest.mark.skipif(sys.platform != "win32" or page_probe.find_browser() is None,
                                  reason="the page's browser tests run on Windows, in headless Edge or Chrome")

BUTTONS = {"left": 1, "right": 2, "middle": 4}
ALT, CTRL = 1, 2


class Stage:
    """The Outputs window's stage in a page: what is where on screen, and a mouse and keys on it."""

    def __init__(self, app, page):
        self.app, self.page = app, page

    def until(self, js, seconds=20):
        end = time.monotonic() + seconds
        while not self.page.evaluate(js):
            assert time.monotonic() < end, f"never: {js}"
            time.sleep(0.05)

    def rect(self, selector):
        r = self.page.evaluate(f"(() => {{ const e = document.querySelector({json.dumps(selector)});"
                               " if (!e) return null; const r = e.getBoundingClientRect();"
                               " return [r.left, r.top, r.width, r.height]; })()")
        assert r, selector
        return r

    def stage(self):
        return self.rect("#mapping .map-stage")

    def frame(self):
        return self.rect("#mapping .map-frame")

    def handle(self, key):
        x, y, w, h = self.rect(f'#mapping circle[data-key="{key}"]')
        return x + w / 2, y + h / 2

    def reachable(self, key):
        x, y = self.handle(key)
        left, top, width, height = self.stage()
        return left < x < left + width and top < y < top + height

    def at(self, u, v):
        """The window point of the frame's (u, v)."""
        left, top, width, height = self.frame()
        return left + u * width, top + v * height

    def bar(self, which):
        return self.page.evaluate(f"!document.querySelector('#mapping .map-scroll.{which}').hidden")

    def mouse(self, kind, at, button="left", buttons=0, modifiers=0):
        self.page.call("Input.dispatchMouseEvent", type=kind, x=at[0], y=at[1], button=button, buttons=buttons,
                       modifiers=modifiers, clickCount=1)

    def drag(self, start, end, button="left", modifiers=0, release=True):
        self.mouse("mouseMoved", start, button="none", modifiers=modifiers)
        self.mouse("mousePressed", start, button, BUTTONS[button], modifiers)
        for k in range(1, 9):
            self.mouse("mouseMoved", [a + (b - a) * k / 8 for a, b in zip(start, end)], button, BUTTONS[button], modifiers)
        if release:
            self.mouse("mouseReleased", end, button, 0, modifiers)

    def key(self, key, code, vk, modifiers=0):
        for kind in ("rawKeyDown", "keyUp"):
            self.page.call("Input.dispatchKeyEvent", type=kind, key=key, code=code, windowsVirtualKeyCode=vk,
                           modifiers=modifiers)

    def fit(self):
        self.key("f", "KeyF", 70)

    def mapping(self):
        ok, got = self.app.on_frame_thread(lambda: self.app.host.mapping("map1"))
        assert ok, got
        return got["mapping"]

    def point(self, which):
        m = self.mapping()
        surface = m["surfaces"][0]
        return {"to": surface["to"][0], "from": surface["from"][0], "mesh": surface["mesh"]["points"][4],
                "mask": m["masks"][0]["points"][0]}[which]

    def comes_to(self, which, want, within):
        end = time.monotonic() + 10
        while True:
            got = self.point(which)
            if got == pytest.approx(want, abs=within) or time.monotonic() > end:
                assert got == pytest.approx(want, abs=within), which
                return got
            time.sleep(0.05)


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        assert app.edit(EDITS)["ok"]
        yield app


def opened(app, browser):
    s = Stage(app, browser)
    page_probe.settle(browser, 2)
    page_probe.open_output(browser)
    s.until("!!document.querySelector('#mapping circle[data-key=\"surface1/1\"]')"
            " && !!document.querySelector('#mapping .map-stage').offsetParent")
    time.sleep(0.5)                      # its tile and the side panel laid out
    return s


# (the handle's key, where the host keeps it, the point's place in the frame, the view's button)
MASK = "mask1/1"
HANDLES = [("surface1/1", "to", (0.25, 0.25), None), ("surface1/1,1", "mesh", (0.5, 0.5), None),
           (MASK, "mask", (0.1, 0.1), None), ("surface1/1", "from", (0.25, 0.25), "Input")]


@in_a_browser
def test_a_point_let_go_never_goes_back_for_a_poll_read_before_it_landed(app):
    was, polls, late, next_one = app.poll_state, [], threading.Event(), threading.Event()

    def poll_state(since=None):                                  # the first is held till the drag has landed, the next ones after it
        got = was(since)
        polls.append(got)
        (late if len(polls) == 1 else next_one).wait(20)
        return got
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        x, y = s.handle("surface1/1")
        app.poll_state = poll_state
        end = time.monotonic() + 10
        while not polls and time.monotonic() < end:
            time.sleep(0.02)
        s.drag((x, y), (x + 60, y + 40))
        there = s.handle("surface1/1")
        assert there != pytest.approx((x, y), abs=20)
        while s.point("to") == pytest.approx([0.25, 0.25], abs=0.01) and time.monotonic() < end:
            time.sleep(0.02)
        time.sleep(0.3)                                          # the page has its answers
        late.set()
        while len(polls) < 2 and time.monotonic() < end:
            time.sleep(0.02)
        assert len(polls) == 2                                   # the first is drawn, and nothing after it
        assert s.handle("surface1/1") == pytest.approx(there, abs=1)
        next_one.set()
        assert s.handle("surface1/1") == pytest.approx(there, abs=1)


@in_a_browser
@pytest.mark.parametrize("key, which, place, button", HANDLES, ids=["corner", "mesh", "mask", "input corner"])
def test_a_point_dragged_past_the_stage_is_got_back_with_fit(app, key, which, place, button):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        if button:
            s.page.evaluate(f"[...document.querySelectorAll('#mapping .map-head button')]"
                            f".find(b => b.textContent === '{button}').click()")
            time.sleep(0.3)
        was = s.point(which)
        frame = s.frame()
        left, top, width, height = s.stage()
        s.drag(s.handle(key), (left - 20, top - 40))             # above the stage, clear of a snap (#960)
        s.until("!document.querySelector('#mapping .map-scroll.v').hidden")
        assert s.frame() == pytest.approx(frame, abs=0.5)         # the view stayed where it was
        assert not s.reachable(key)
        end = time.monotonic() + 10
        while s.point(which) == pytest.approx(was, abs=0.05):     # the host has it up there, a moment after the page
            assert time.monotonic() < end, which
            time.sleep(0.05)
        time.sleep(0.5)                                          # nor does it move at the next polls
        assert s.frame() == pytest.approx(frame, abs=0.5)
        s.fit()
        s.until(f"document.querySelector('#mapping .map-frame').getBoundingClientRect().height < {frame[3] - 1}")
        assert s.reachable(key)
        s.drag(s.handle(key), s.at(*place))
        x, y, w, h = s.frame()
        s.comes_to(which, was, within=2 / min(w, h) * (2 if which == "mesh" else 1))
        assert s.reachable(key)


@in_a_browser
@pytest.mark.parametrize("button, modifiers", [("middle", 0), ("left", ALT)], ids=["middle drag", "Alt+drag"])
def test_a_pan_from_on_a_handle_moves_the_view_and_not_the_point(app, button, modifiers):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        was, frame = s.point("to"), s.frame()
        x, y = s.handle("surface1/1")
        if modifiers:                    # Alt goes down, as a hand holds it through the drag
            s.page.call("Input.dispatchKeyEvent", type="rawKeyDown", key="Alt", code="AltLeft",
                        windowsVirtualKeyCode=18, modifiers=ALT)
        s.drag((x, y), (x + 60, y + 40), button=button, modifiers=modifiers)
        if modifiers:                    # letting go of Alt after a drag doesn't open the menu bar
            s.page.call("Input.dispatchKeyEvent", type="keyUp", key="Alt", code="AltLeft", windowsVirtualKeyCode=18)
            time.sleep(0.3)
            assert not s.page.evaluate("!!document.querySelector('.menu')")
        time.sleep(0.5)
        assert s.frame() == pytest.approx([frame[0] + 60, frame[1] + 40, frame[2], frame[3]], abs=1)
        assert s.point("to") == was


@in_a_browser
def test_the_wheel_zooms_about_the_pointer_to_eight_times_and_fit_undoes_it(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        frame = s.frame()
        under = s.at(0.25, 0.25)
        browser.wheel(*under, -200)
        s.until(f"document.querySelector('#mapping .map-frame').getBoundingClientRect().width > {frame[2] * 1.2}")
        assert s.at(0.25, 0.25) == pytest.approx(under, abs=1.5)
        for _ in range(12):
            browser.wheel(*under, -500)
            time.sleep(0.05)
        time.sleep(0.3)
        assert s.frame()[2] == pytest.approx(frame[2] * 8, rel=0.01)
        assert s.bar("h") and s.bar("v")
        s.page.evaluate("document.querySelector('#mapping .map-stage').focus()")
        s.key("0", "Digit0", 48, CTRL)
        s.until(f"Math.abs(document.querySelector('#mapping .map-frame').getBoundingClientRect().width - {frame[2]}) < 1")
        assert s.frame() == pytest.approx(frame, abs=1) and not s.bar("h") and not s.bar("v")
        s.key("=", "Equal", 187, CTRL)
        assert s.frame()[2] == pytest.approx(frame[2] * 1.25, rel=0.01)
        s.key("-", "Minus", 189, CTRL)
        assert s.frame()[2] == pytest.approx(frame[2], rel=0.01)
        assert browser.evaluate("devicePixelRatio") == 1        # the browser didn't zoom the page instead


@in_a_browser
def test_tab_pans_to_a_point_out_of_view(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        x, y = s.handle("surface1/1")
        for _ in range(12):
            browser.wheel(x, y, -500)
            time.sleep(0.05)
        time.sleep(0.3)
        s.page.evaluate("document.querySelector('#mapping .map-stage').focus()")
        assert not s.reachable("surface1/2")
        s.key("Tab", "Tab", 9)                                   # the first point, then the next
        s.key("Tab", "Tab", 9)
        assert browser.evaluate("mappingReport().selected") == ["surface1/2"]
        assert s.reachable("surface1/2")


@in_a_browser
def test_a_scrollbar_moves_the_view_and_a_resize_that_loses_everything_fits_it(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        frame = s.frame()
        left, top, width, height = s.stage()
        s.drag((left + width - 5, top + 5), (left + width - 5 - 3000, top + 5), button="middle")    # all of it away
        time.sleep(0.5)                                          # a pan away on purpose stays
        assert s.frame()[0] < left - frame[2] and s.bar("h")
        x, y, w, h = s.rect("#mapping .map-scroll.h .thumb")
        s.drag((x + w / 2, y + h / 2), (x + w / 2 - 2000, y + h / 2))          # to the left, where it all is
        assert s.frame()[0] + s.frame()[2] > left and s.frame()[0] > frame[0] - 50
        s.fit()
        s.drag((left + width - 5, top + 5), (left + width - 5 - 3000, top + 5), button="middle")
        browser.call("Emulation.setDeviceMetricsOverride", width=1400, height=900, deviceScaleFactor=1, mobile=False)
        time.sleep(0.8)
        left, top, width, height = s.stage()
        x, y, w, h = s.frame()
        assert left <= x and x + w <= left + width, "the resize left nothing in view: fitted"


@in_a_browser
def test_the_view_holds_still_while_a_point_is_dragged_and_the_stage_changes_size(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        frame = s.frame()
        x, y = s.handle("surface1/1")
        s.drag((x, y), (x + 20, y + 20), release=False)
        browser.call("Emulation.setDeviceMetricsOverride", width=1300, height=800, deviceScaleFactor=1, mobile=False)
        time.sleep(0.8)
        assert s.frame()[2:] == pytest.approx(frame[2:], abs=0.5)
        s.page.call("Input.dispatchMouseEvent", type="mouseWheel", x=x, y=y, deltaX=0, deltaY=-300)
        s.fit()
        time.sleep(0.3)
        assert s.frame()[2:] == pytest.approx(frame[2:], abs=0.5)
        s.mouse("mouseReleased", (x + 20, y + 20))


@in_a_browser
def test_mouse_navigation_can_pan_with_a_background_drag_and_a_right_drag(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        browser.evaluate("mouseNavHeld = Infinity; mouseNav = {...mouseNav, background_drag: 'pan', pan: 'middle_right'}")
        was, frame = s.point("to"), s.frame()
        left, top, width, height = s.stage()
        keystone = "[...document.querySelectorAll('#mapping button')].find(b => b.textContent === 'Keystone').click()"
        browser.evaluate(keystone)
        s.until("!!document.querySelector('#mapping rect[data-kcorner]')")
        x, y, w, h = s.rect('#mapping rect[data-kcorner="1"]')
        s.drag((x + w / 2, y + h / 2), (x + w / 2, y + h / 2))              # pick a keystone corner
        assert browser.evaluate("!!document.querySelector('#mapping rect.khandle.selected')")
        background = (left + 8, top + 8)
        s.drag(background, background)                                     # a click there picks none
        time.sleep(0.3)
        assert not browser.evaluate("!!document.querySelector('#mapping rect.khandle.selected')")
        browser.evaluate(keystone)
        s.drag(background, (left + 58, top + 38))                          # the background pans
        assert s.frame()[:2] == pytest.approx([frame[0] + 50, frame[1] + 30], abs=1)
        x, y = s.handle("surface1/1")
        s.drag((x, y), (x - 50, y - 30), button="right")                   # a right drag pans, from on a handle
        assert s.frame() == pytest.approx(frame, abs=1)
        assert s.point("to") == was


@in_a_browser
def test_r_pans_to_its_row_and_survives_a_mesh_made_smaller(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        browser.evaluate("window.thrown = []; addEventListener('error', e => window.thrown.push(e.message))")
        x, y = s.handle("surface1/1,1")
        s.drag((x, y), (x, y))                                             # the mesh point R goes from
        s.page.evaluate("document.querySelector('#mapping .map-stage').focus()")
        for _ in range(12):
            browser.wheel(x, y, -500)
            time.sleep(0.05)
        time.sleep(0.3)
        assert not s.reachable("surface1/1,0")
        s.key("r", "KeyR", 82)                                             # its row: both ends are off view
        assert s.reachable("surface1/1,0")
        assert app.edit([{"op": "map_mesh", "id": "map1", "surface": "surface1", "rows": 1, "cols": 1}])["ok"]
        s.until("!document.querySelector('#mapping circle.mhandle')")
        s.key("r", "KeyR", 82)
        time.sleep(0.3)
        assert browser.evaluate("window.thrown") == []


@in_a_browser
@pytest.mark.parametrize("late", [0, 400], ids=["at once", "a busy app"])
@pytest.mark.parametrize("by", ["key", "button"])
def test_an_undo_pressed_as_a_drag_is_let_go_waits_for_the_drag_to_land(app, by, late):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        was, start = s.mapping()["surfaces"][0]["to"], s.handle("surface1/1")
        s.page.evaluate("(f => { window.fetch = (path, o) => path === '/api/edit'"
                        " ? new Promise(r => setTimeout(r, %d)).then(() => f(path, o)) : f(path, o); })(window.fetch)" % late)
        s.drag(start, (start[0] + 60, start[1] + 40))
        if by == "key":
            s.key("z", "KeyZ", 90, CTRL)
        else:
            s.page.evaluate("[...document.querySelectorAll('#mapping button')].find(b => b.textContent === 'Undo').click()")
        end = time.monotonic() + 20
        while app.state()["history"]["redo"] is None and time.monotonic() < end:         # there to redo: it landed, then was undone
            time.sleep(0.05)
        assert s.mapping()["surfaces"][0]["to"] == was
        s.key("y", "KeyY", 89, CTRL)
        while s.mapping()["surfaces"][0]["to"] == was and time.monotonic() < end:
            time.sleep(0.05)
        assert s.mapping()["surfaces"][0]["to"][0][0] > was[0][0] + 0.01
