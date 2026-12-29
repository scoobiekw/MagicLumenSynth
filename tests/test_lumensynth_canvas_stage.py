"""The Canvas view's stage (scoobiekw/MagicLumenSynth#958): it pans, zooms, has scrollbars and Fit
as the Mapping pane's stage does (#955), so that a region dragged out of view can be got back and
dragged again. The view's sums are the Mapping stage's (tested in test_lumensynth_mapping_stage.py);
what is the Canvas view's own runs under Node, where it is installed, and the rest drives the real
page in a headless Edge or Chrome with real pointer and key events."""
import json
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import page_probe  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page as page_text  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from key_dispatch import ran  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import mapping  # noqa: E402
from test_lumensynth_mapping_stage import ALT  # noqa: E402
from test_lumensynth_mapping_stage import CTRL  # noqa: E402
from test_lumensynth_mapping_stage import FROM_TO  # noqa: E402
from test_lumensynth_mapping_stage import Stage  # noqa: E402
from test_lumensynth_mapping_stage import in_a_browser  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

SHIFT = 8

# --- what Fit takes in

def box(regions):
    code = page_code("canvasBox")
    return node(f"{code}\nconsole.log(JSON.stringify(canvasBox({json.dumps(regions)})));")


def test_fit_takes_in_the_picture_and_every_region():
    inside = {"points": [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9]]}
    assert box([]) == [0, 0, 1, 1]
    assert box([inside]) == [0, 0, 1, 1]
    left = {"points": [[-0.5, 0.2], [0.2, 0.2], [0.2, 0.4]]}
    low = {"points": [[0.5, 0.5], [1.75, 0.5], [0.5, 2.25]]}
    assert box([inside, left, low]) == [-0.5, 0, 1.75, 2.25]


def test_a_point_thrown_anywhere_doesnt_shrink_the_picture_to_nothing():
    assert box([{"points": [[-500, 0], [500, 0], [0, 500]]}]) == [-10, 0, 11, 11]


# --- its keys

def test_the_canvas_scope_holds_the_views_keys():
    views = {a.id: a.keys for a in keys.ACTIONS if a.scope == keys.CANVAS and not a.id.startswith(
        ("canvas_undo", "canvas_redo", "canvas_nudge"))}
    assert views == {"canvas_fit": ("F", "Mod+0"), "canvas_zoom_in": ("Mod+Equal", "Mod+Shift+Equal"),
                     "canvas_zoom_out": ("Mod+Minus",)}
    assert {a.id for a in keys.ACTIONS if a.scope == keys.CANVAS and a.repeats} >= {"canvas_zoom_in", "canvas_zoom_out"}
    text = page_text()
    assert all(f'keyBindings.on("{a}",' in text for a in views)


def test_f_in_the_canvas_view_fits_it_and_never_the_node_graph():
    def press(key, code, **more):
        return {"e": {"key": key, "code": code, "target": {"pane": "canvas"}, **more}}
    got = ran([press("f", "KeyF"), press("0", "Digit0", ctrlKey=True), press("=", "Equal", ctrlKey=True),
               press("-", "Minus", ctrlKey=True), press(" ", "Space")])
    assert got == ["canvas_fit", "canvas_fit:0", "canvas_zoom_in", "canvas_zoom_out", "take"]     # ":0": the digit
    # not taken (nothing to fit): the key goes on to the page, not to the node graph
    assert ran([{**press("f", "KeyF"), "decline": ["canvas_fit"]}]) == [None]


# --- the page, in a browser

PATCH = {"format": 3, "canvas": [64, 48], "instances": [
    {"id": "pattern1", "module": "pattern"},
    {"id": "map1", "module": "mapping", "mapping": {
        "surfaces": [{"id": "surface1", "name": "Door", "from": FROM_TO, "to": FROM_TO}]}}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]}


class CanvasStage(Stage):
    """The Canvas view's stage in a page, as the Mapping stage's test drives it."""

    def stage(self):
        return self.rect("#canvas .canvas-stage")

    def frame(self):
        return self.rect("#canvas .canvas-frame")

    def handle(self, n):
        x, y, w, h = self.rect(f'#canvas circle.handle[data-surface="surface1"][data-corner="{n}"]')
        return x + w / 2, y + h / 2

    def middle(self):
        """The window point of the region's middle."""
        corners = [self.handle(n) for n in (1, 2, 3, 4)]
        return tuple(sum(c[i] for c in corners) / 4 for i in (0, 1))

    def reachable(self, n):
        x, y = self.handle(n)
        left, top, width, height = self.stage()
        return left < x < left + width and top < y < top + height

    def bar(self, which):
        return self.page.evaluate(f"!document.querySelector('#canvas .canvas-scroll.{which}').hidden")

    def focus(self):
        self.page.evaluate("document.querySelector('#canvas .canvas-stage').focus()")

    def region(self):
        ok, got = self.app.on_frame_thread(lambda: self.app.host.mapping("map1"))
        assert ok, got
        return got["mapping"]["surfaces"][0]["from"]

    def comes_to(self, want, within):
        end = time.monotonic() + 10
        while True:
            got = self.region()
            flat, wanted = [v for p in got for v in p], [v for p in want for v in p]
            if flat == pytest.approx(wanted, abs=within) or time.monotonic() > end:
                assert flat == pytest.approx(wanted, abs=within)
                return got
            time.sleep(0.05)


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        app.on_frame_thread(lambda: app.host.edit_layout({"op": "activate", "pane": "canvas"}))
        yield app


def opened(app, browser):
    s = CanvasStage(app, browser)
    page_probe.settle(browser, 2)
    s.until("!!document.querySelector('#canvas circle.handle')"
            " && !!document.querySelector('#canvas .canvas-stage').offsetParent")
    time.sleep(0.5)                      # its tile and the list laid out
    return s


def wheel_up(s, browser, at, times):
    for _ in range(times):
        browser.wheel(*at, -500)
        time.sleep(0.05)
    time.sleep(0.3)


@in_a_browser
@pytest.mark.parametrize("what", ["corner", "region"])
def test_a_region_dragged_past_the_stage_is_got_back_with_fit_and_dragged_again(app, what):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        was, frame = s.region(), s.frame()
        left, top, width, height = s.stage()
        start = s.handle(1) if what == "corner" else s.middle()
        end = (start[0], top - 60) if what == "corner" else (start[0], top - frame[3])     # all of it above
        s.drag(start, end)
        s.until("!document.querySelector('#canvas .canvas-scroll.v').hidden")
        assert s.frame() == pytest.approx(frame, abs=0.5)         # the view stayed where it was
        assert not s.reachable(1)
        time.sleep(0.6)                                          # the host's state back: nor does it move then
        out = s.region()
        assert out[0][1] < was[0][1] - 0.2 and s.frame() == pytest.approx(frame, abs=0.5)
        s.fit()
        time.sleep(0.5)
        assert s.reachable(1) and not s.bar("v")
        x, y, w, h = s.frame()
        start = s.handle(1) if what == "corner" else s.middle()
        back = (x + was[0][0] * w, y + was[0][1] * h) if what == "corner" else (x + 0.5 * w, y + 0.5 * h)
        s.drag(start, back)
        s.comes_to(was, within=2 / min(w, h))
        s.key("z", "KeyZ", 90, CTRL)                             # the drag: one step of Undo
        s.comes_to(out, within=1e-6)


@in_a_browser
def test_an_undo_pressed_as_the_drag_is_let_go_waits_for_the_drag_to_land(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        was, start = s.region(), s.middle()
        # a busy app: each edit is answered late, so the drag is still on its way as the keys go down
        s.page.evaluate("(f => { window.fetch = (path, o) => path === '/api/edit'"
                        " ? new Promise(r => setTimeout(r, 400)).then(() => f(path, o)) : f(path, o); })(window.fetch)")
        s.drag(start, (start[0] + 60, start[1] + 40))
        s.key("z", "KeyZ", 90, CTRL)
        time.sleep(2.5)
        s.comes_to(was, within=1e-6)
        s.key("y", "KeyY", 89, CTRL)                             # there to redo: it landed, then was undone
        time.sleep(1)
        assert s.region()[0][0] > was[0][0] + 0.01


@in_a_browser
@pytest.mark.parametrize("button, modifiers", [("middle", 0), ("left", ALT)], ids=["middle drag", "Alt+drag"])
def test_a_pan_from_on_a_handle_moves_the_view_and_not_the_region(app, button, modifiers):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        was, frame = s.region(), s.frame()
        x, y = s.handle(1)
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
        assert s.region() == was
        s.fit()                          # the press gave the view the focus
        time.sleep(0.3)
        assert s.frame() == pytest.approx(frame, abs=1)


@in_a_browser
def test_a_pan_goes_as_far_as_the_pointer_at_a_bigger_interface_size(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        browser.evaluate("uiHeld = Infinity; interfaceSize({size: 150})")
        time.sleep(0.8)
        was, frame = s.region(), s.frame()
        x, y = s.handle(1)
        s.drag((x, y), (x + 60, y + 40), button="middle")
        time.sleep(0.4)
        assert s.frame() == pytest.approx([frame[0] + 60, frame[1] + 40, frame[2], frame[3]], abs=1.5)
        assert s.region() == was


@in_a_browser
def test_the_wheel_zooms_about_the_pointer_to_eight_times_and_the_keys_zoom_and_fit(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        browser.evaluate("document.querySelector('#graph svg > g').setAttribute('transform', 'translate(1,2) scale(3)')")
        frame = s.frame()
        under = s.at(0.25, 0.25)
        browser.wheel(*under, -200)
        s.until(f"document.querySelector('#canvas .canvas-frame').getBoundingClientRect().width > {frame[2] * 1.2}")
        assert s.at(0.25, 0.25) == pytest.approx(under, abs=1.5)
        wheel_up(s, browser, under, 12)
        assert s.frame()[2] == pytest.approx(frame[2] * 8, rel=0.01)
        assert s.bar("h") and s.bar("v")
        x, y, w, h = s.rect('#canvas circle.handle[data-corner="1"]')
        assert w == pytest.approx(10, abs=0.5)                   # the handles keep their size on screen (r 5)
        s.focus()
        s.key("0", "Digit0", 48, CTRL)
        s.until(f"Math.abs(document.querySelector('#canvas .canvas-frame').getBoundingClientRect().width - {frame[2]}) < 1")
        assert s.frame() == pytest.approx(frame, abs=1) and not s.bar("h") and not s.bar("v")
        s.key("=", "Equal", 187, CTRL)
        assert s.frame()[2] == pytest.approx(frame[2] * 1.25, rel=0.01)
        s.key("-", "Minus", 189, CTRL)
        assert s.frame()[2] == pytest.approx(frame[2], rel=0.01)
        assert browser.evaluate("devicePixelRatio") == 1        # the browser didn't zoom the page instead
        s.key("f", "KeyF", 70)
        assert browser.evaluate("document.querySelector('#graph svg > g').getAttribute('transform')") == \
            "translate(1,2) scale(3)"                           # F didn't fit the node graph


@in_a_browser
def test_zoomed_in_a_click_picks_and_the_arrows_still_nudge_by_canvas_pixels(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        frame = s.frame()
        wheel_up(s, browser, s.at(0.25, 0.25), 3)
        assert s.frame()[2] > frame[2] * 2
        x, y = s.handle(1)
        s.drag((x + 20, y + 20), (x + 20, y + 20))              # a click inside the region
        was = s.region()
        s.key("ArrowRight", "ArrowRight", 39)
        s.comes_to([[px + mapping.NUDGE["step"] / 64, py] for px, py in was], within=1e-6)
        s.key("ArrowRight", "ArrowRight", 39, SHIFT)
        s.comes_to([[px + (mapping.NUDGE["step"] + mapping.NUDGE["shift"]) / 64, py] for px, py in was], within=1e-6)


@in_a_browser
def test_mouse_navigation_can_pan_with_a_background_drag_and_a_right_drag(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        was, frame = s.region(), s.frame()
        left, top, width, height = s.stage()
        background = (left + 8, top + 8)
        s.drag(background, (left + 58, top + 38))                # by default a drag on the background does nothing
        time.sleep(0.3)
        assert s.frame() == pytest.approx(frame, abs=0.5)
        browser.evaluate("mouseNavHeld = Infinity; mouseNav = {...mouseNav, background_drag: 'pan', pan: 'middle_right'}")
        s.drag(background, (left + 58, top + 38))                # now it pans
        assert s.frame()[:2] == pytest.approx([frame[0] + 50, frame[1] + 30], abs=1)
        x, y = s.handle(1)
        s.drag((x, y), (x - 50, y - 30), button="right")         # a right drag pans, from on a handle
        assert s.frame() == pytest.approx(frame, abs=1)
        assert s.region() == was


@in_a_browser
def test_a_wheel_set_to_pan_pans_and_a_pinch_still_zooms(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        browser.evaluate("mouseNavHeld = Infinity; mouseNav = {...mouseNav, wheel: 'pan'}")
        frame = s.frame()
        at = s.at(0.5, 0.5)
        s.page.call("Input.dispatchMouseEvent", type="mouseWheel", x=at[0], y=at[1], deltaX=30, deltaY=20)
        time.sleep(0.4)
        assert s.frame() == pytest.approx([frame[0] - 30, frame[1] - 20, frame[2], frame[3]], abs=1)
        s.page.call("Input.dispatchMouseEvent", type="mouseWheel", x=at[0], y=at[1], deltaX=0, deltaY=-200,
                    modifiers=CTRL)                               # a trackpad's pinch, as browsers send it
        time.sleep(0.4)
        assert s.frame()[2] > frame[2] * 1.2
        assert browser.evaluate("devicePixelRatio") == 1


@in_a_browser
def test_the_fit_button_fits_and_a_scrollbar_and_a_resize_that_loses_everything_move_the_view(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        frame = s.frame()
        left, top, width, height = s.stage()
        away = (left + width - 5, top + 5)
        s.drag(away, (away[0] - 3000, away[1]), button="middle")               # all of it away
        time.sleep(0.5)                                          # a pan away on purpose stays
        assert s.frame()[0] < left - frame[2] and s.bar("h")
        x, y, w, h = s.rect("#canvas .canvas-scroll.h .thumb")
        s.drag((x + w / 2, y + h / 2), (x + w / 2 - 2000, y + h / 2))          # to the left, where it all is
        assert s.frame()[0] + s.frame()[2] > left and s.frame()[0] > frame[0] - 50
        s.page.evaluate("[...document.querySelectorAll('#canvas button')].find(b => b.textContent === 'Fit').click()")
        s.until(f"Math.abs(document.querySelector('#canvas .canvas-frame').getBoundingClientRect().left - {frame[0]}) < 1")
        assert s.frame() == pytest.approx(frame, abs=1) and not s.bar("h")
        s.drag(away, (away[0] - 3000, away[1]), button="middle")
        browser.call("Emulation.setDeviceMetricsOverride", width=1400, height=900, deviceScaleFactor=1, mobile=False)
        time.sleep(0.8)
        left, top, width, height = s.stage()
        x, y, w, h = s.frame()
        assert left <= x and x + w <= left + width, "the resize left nothing in view: fitted"


@in_a_browser
def test_the_view_holds_still_while_a_region_is_dragged_and_the_stage_changes_size(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        frame = s.frame()
        x, y = s.handle(1)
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
def test_clicking_fit_leaves_the_views_keys_with_the_view(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        frame = s.frame()
        x, y, w, h = s.rect("#canvas .canvas-head button")
        s.drag((x + w / 2, y + h / 2), (x + w / 2, y + h / 2))       # a click on Fit
        s.key("=", "Equal", 187, CTRL)
        time.sleep(0.3)
        assert s.frame()[2] == pytest.approx(frame[2] * 1.25, rel=0.01)
        assert browser.evaluate("devicePixelRatio") == 1


@in_a_browser
def test_another_patch_opened_is_fitted_even_in_the_middle_of_a_pan(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        s = opened(app, browser)
        frame = s.frame()
        wheel_up(s, browser, s.at(0.5, 0.5), 2)
        assert s.frame()[2] > frame[2] * 2
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        app.on_frame_thread(lambda: app.host.edit_layout({"op": "activate", "pane": "canvas"}))
        s.until(f"Math.abs(document.querySelector('#canvas .canvas-frame').getBoundingClientRect().width - {frame[2]}) < 1")
        at = s.at(0.5, 0.5)
        s.drag(at, (at[0] + 40, at[1]), button="middle", release=False)
        # another patch's state, and the pointer moving before the next redraw
        browser.evaluate("window.thrown = []; addEventListener('error', e => window.thrown.push(e.message));"
                         "canvasPane.update({...STATE, patches_opened: STATE.patches_opened + 1});"
                         "document.querySelector('#canvas .canvas-stage').dispatchEvent("
                         f"new PointerEvent('pointermove', {{clientX: {at[0] + 80}, clientY: {at[1]}, bubbles: true}}))")
        assert browser.evaluate("window.thrown") == []
        s.mouse("mouseReleased", (at[0] + 80, at[1]), "middle")
