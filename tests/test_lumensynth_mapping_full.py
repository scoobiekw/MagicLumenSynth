"""The Outputs window filling the window (MagicLumenSynth#964): View > Mapping with and without a
Mapping, the pane's own button and Esc, what stays in sight, Space and Blackout, and the columns
folding away in a narrow tile. The real page in a headless Edge or Chrome; skips without one."""
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

pytestmark = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")

# a Bus router for Space to take on, and no Mapping yet
PATCH = {"format": 3, "canvas": [64, 48], "instances": [
    {"id": "pattern1", "name": "Stripes", "module": "pattern"}, {"id": "router1", "module": "router"}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["router1", "input1"]}]}
MAPPING = [{"op": "add_instance", "instance": {"id": "map1", "module": "mapping", "name": "Mapping 1"}},
           {"op": "add_wire", "from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]
FIT = [{"op": "map_fit", "id": "map1", "fit": True}]        # with a mask to draw and corners to drag
CTRL, SHIFT = 2, 8


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        yield app


class Page:
    def __init__(self, browser):
        self.browser = browser
        page_probe.settle(browser, len(PATCH["instances"]))
        # what the page sends the patch, for Space
        self.js("window.__sent = []; const real = window.fetch; window.fetch = (path, o) => {"
                " if (path === '/api/control') __sent.push(JSON.parse(o.body).address); return real(path, o); };")

    def js(self, expression):
        return self.browser.evaluate(expression)

    def until(self, expression, seconds=20):
        end = time.monotonic() + seconds
        while not self.js(expression):
            assert time.monotonic() < end, f"never: {expression}"
            time.sleep(0.1)

    def shown(self, selector):
        return self.js(f"(e => !!e && e.getClientRects().length > 0)(document.querySelector('{selector}'))")

    def size(self, selector):
        return self.js(f"(r => [r.width, r.height])(document.querySelector('{selector}').getBoundingClientRect())")

    def press(self, element, at=(0.5, 0.5)):
        """A real left click on what the JavaScript `element` gives."""
        x, y = self.js(f"(r => [r.left + r.width * {at[0]}, r.top + r.height * {at[1]}])(({element}).getBoundingClientRect())")
        for kind in ("mousePressed", "mouseReleased"):
            self.browser.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1)

    def click(self, selector, **kw):
        self.press(f"document.querySelector('{selector}')", **kw)

    def key(self, key, code, vk, modifiers=0, **more):
        for kind in ("keyDown", "keyUp"):
            self.browser.call("Input.dispatchKeyEvent", type=kind, key=key, code=code, windowsVirtualKeyCode=vk,
                              modifiers=modifiers, **more)

    def view_mapping(self):
        """View > Mapping, as a hand does it: full screen the menu bar is off the window until F10."""
        if self.full():
            self.key("F10", "F10", 121)
        self.until("document.querySelector('#menubar button.top').getBoundingClientRect().top >= 0")
        self.press("[...document.querySelectorAll('#menubar button.top')].find(b => b.textContent === 'View')")
        item = ("[...document.querySelectorAll('ul.menu li')]"
                ".find(li => li.querySelector('.label')?.textContent === 'Outputs')")
        self.until(f"!!({item})")
        checked = self.js(f"({item}).getAttribute('aria-checked')")
        self.press(item)
        return checked

    def full(self):
        return self.js("document.body.classList.contains('mapping-full')")


def test_view_mapping_fills_the_window_with_and_without_a_mapping(app):
    with page_probe.Browser(app.url, size=(1280, 800), gpu=False) as browser:
        page = Page(browser)
        window = page.js("[innerWidth, innerHeight]")

        # with no Mapping: the pane alone, saying how to get one
        assert page.view_mapping() == "false"
        page.until("mappingReport().full")
        assert page.size("#mapping") == window
        assert not page.shown("#tiles") and not page.shown("footer") and page.shown("#mapping .map-nomapping")
        assert page.shown("#mapping .proj-add") and not page.shown("#mapping .map-side")       # its list adds one (#975)
        assert page.view_mapping() == "true"                # the same item goes back
        page.until("!mappingReport().full")
        assert page.shown("#tiles") and page.shown("#menubar") and page.js("$('mapping').parentNode.id") == "parked"

        # with one: the stage between its columns, nothing else
        assert app.edit(MAPPING)["ok"] and app.edit(FIT)["ok"]
        page.until("mappingReport().mapping === 'map1'")
        page_probe.open_output(browser)
        page.until("!!document.querySelector('#mapping').closest('.tile-body')")
        tile = page.size("#mapping .map-frame")
        page.view_mapping()
        page.until("mappingReport().full && document.activeElement.classList.contains('map-stage')")
        assert page.size("#mapping") == window and not page.shown("#tiles")
        assert page.js("document.querySelector('header').getBoundingClientRect().bottom <= 0")
        for part in (".map-top", ".map-where", ".map-left", ".map-stage", ".map-side", ".map-foot"):
            assert page.shown(f"#mapping {part}"), part
        page.until(f"document.querySelector('#mapping .map-frame').getBoundingClientRect().width > {tile[0] * 2}")

        # Space takes, also after a tick box of the pane; blackout works and its badge shows
        page.click("#mapping .map-side input.keeps")
        page.until("__sent.length === 0 && mappingReport().full && document.activeElement.classList.contains('map-stage')")
        page.key(" ", "Space", 32, text=" ")
        page.until("__sent.includes('/lumensynth/router1/take')")
        page.key("B", "KeyB", 66, modifiers=CTRL | SHIFT)
        page.until("!$('blackoutBadge').hidden")
        assert page.shown("#blackoutBadge")
        assert page.js("$('blackoutBadge').getBoundingClientRect().bottom <= innerHeight")
        page.key("B", "KeyB", 66, modifiers=CTRL | SHIFT)
        page.until("$('blackoutBadge').hidden")                 # its line goes too, and the buttons below move up (#986)

        # Esc: not out of a mask being drawn, then back to the panes
        page.press("[...document.querySelectorAll('#mapping .map-left button')].find(b => b.textContent === 'Draw mask')")
        page.click("#mapping .map-frame", at=(0.3, 0.3))
        page.until("!!document.querySelector('#mapping .drawing-pt')")
        page.key("Escape", "Escape", 27)
        assert page.full()
        # nor with the focus off the stage: the mask is dropped first
        page.press("[...document.querySelectorAll('#mapping .map-left button')].find(b => b.textContent === 'Draw mask')")
        page.click("#mapping .map-frame", at=(0.3, 0.3))
        page.until("!!document.querySelector('#mapping .drawing-pt')")
        page.js("document.activeElement.blur()")
        page.key("Escape", "Escape", 27)
        assert page.full() and not page.shown("#mapping .drawing-pt")
        page.key("Escape", "Escape", 27)                        # then out of the output, and only then out of the window
        page.until("mappingReport().view === 'all'")
        assert page.full()
        page.key("Escape", "Escape", 27)
        page.until("!mappingReport().full")
        assert page.shown("#tiles") and page.js("!!$('mapping').closest('.tile-body')")


def test_the_panes_button_and_what_the_right_column_holds(app):
    assert app.edit(MAPPING)["ok"]
    with page_probe.Browser(app.url, size=(1280, 800), gpu=False) as browser:
        page = Page(browser)
        page.until("mappingReport().mapping === 'map1' && !!$('mapping').closest('.tile-body')")
        page_probe.open_output(browser)
        page.click("#mapping .map-fill")
        page.until("mappingReport().full")
        # the surface picked: its name and sections; none after a press on the empty stage: the projector's
        assert page.shown("#mapping input.map-title") and not page.shown("#mapping .map-projector")
        page.click("#mapping .map-stage", at=(0.01, 0.01))
        page.until("!mappingReport().picked")
        assert page.shown("#mapping .map-projector") and not page.shown("#mapping input.map-title")
        page.click("#mapping .map-sidehead button")             # back to the surface's
        page.until("mappingReport().picked")
        assert page.shown("#mapping input.map-title")
        page.click("#mapping .map-fill")                        # the same button goes back
        page.until("!mappingReport().full")
        assert page.shown("#tiles") and page.js("!!$('mapping').closest('.tile-body')")


def test_the_tiles_place_it_again_from_behind_a_tab_and_after_a_rebuild(app):
    assert app.edit(MAPPING)["ok"]
    with page_probe.Browser(app.url, size=(1280, 800), gpu=False) as browser:
        page = Page(browser)
        page.until("mappingReport().mapping === 'map1' && !!$('mapping').closest('.tile-body')")
        # behind another pane's tab: full, and back behind it
        page.js("api('/api/layout', {op: 'tab', pane: 'groups', to: 'mapping'})")
        page.until("$('mapping').parentNode.id === 'parked'")
        page.view_mapping()
        page.until("mappingReport().full")
        assert page.shown("#mapping")
        page.click("#mapping .map-fill")
        page.until("!mappingReport().full && $('mapping').parentNode.id === 'parked'")
        page.js("api('/api/layout', {op: 'activate', pane: 'mapping'})")
        page.until("!!$('mapping').closest('.tile-body')")
        # a pane hidden while it fills the window (as another window's menu could): the tiles are rebuilt
        page.click("#mapping .map-fill")
        page.until("mappingReport().full")
        page.js("api('/api/layout', {op: 'hide', pane: 'clock'})")
        page.until("$('clock').parentNode.id === 'parked'")
        assert page.full() and page.shown("#mapping .map-stage")
        page.click("#mapping .map-fill")
        page.until("!mappingReport().full && !!$('mapping').closest('.tile-body')")
        assert page.shown("#mapping .map-stage") and not page.shown("#clock")


def test_both_shows_the_input_above_the_output_and_each_is_dragged_on_its_own(app):
    assert app.edit(MAPPING)["ok"]
    inset = [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]
    for which in ("from", "to"):
        assert app.edit([{"op": "map_points", "id": "map1", "surface": "surface1", "which": which,
                          "points": [[n + 1, *p] for n, p in enumerate(inset)]}])["ok"]

    def corner(which):
        ok, got = app.on_frame_thread(lambda: app.host.mapping("map1"))
        assert ok, got
        return got["mapping"]["surfaces"][0][which][0]

    def corner_at(which, n):
        ok, got = app.on_frame_thread(lambda: app.host.mapping("map1"))
        assert ok, got
        return got["mapping"]["surfaces"][0][which][n]

    def stage(n):                       # 1: the input's, above; 2: the output's
        return f"#mapping .map-middle .map-view:nth-child({n}) .map-stage"

    with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as browser:
        page = Page(browser)
        page.until("mappingReport().mapping === 'map1' && !!$('mapping').closest('.tile-body')")
        page_probe.open_output(browser)
        page.click("#mapping .map-fill")
        page.until("mappingReport().full")
        top = "[...document.querySelectorAll('#mapping .map-top button')].find(b => b.textContent === '{}')"
        page.press(top.format("Both"))
        page.until("mappingReport().both")
        page.until(f"document.querySelectorAll('{stage(1)} circle[data-key]').length === 4"
                   f" && document.querySelectorAll('{stage(2)} circle[data-key]').length === 4")
        assert page.size(stage(1))[1] > 200 and page.size(stage(2))[1] > 200
        assert page.js(f"(s => s.map(e => e.getBoundingClientRect().top))(['{stage(1)}', '{stage(2)}']"
                       ".map(q => document.querySelector(q))).reduce((a, b) => a < b)")

        def drag(n, which):
            other = "to" if which == "from" else "from"
            was, still = corner(which), corner(other)
            x, y = page.js(f"(r => [r.x + r.width / 2, r.y + r.height / 2])(document.querySelector("
                           f"'{stage(n)} circle[data-key=\"surface1/1\"]').getBoundingClientRect())")
            browser.drag((x, y), (x + 30, y + 20))
            end = time.monotonic() + 10
            while corner(which) == was and time.monotonic() < end:
                time.sleep(0.05)
            now = None
            while now != corner(which) and time.monotonic() < end:       # the drag's last move has landed too
                now = corner(which)
                time.sleep(0.4)
            assert corner(which) != was and corner(other) == still, which
            assert page.js("mappingReport().view") == which

        drag(1, "from")
        drag(2, "to")
        drag(1, "from")

        # a value typed for one stage's point goes to it, though the other is pressed before Enter
        def pick(n):
            page.press(f"document.querySelector('{stage(n)} circle[data-key=\\'surface1/3\\']')")
            page.until("mappingReport().selected.length === 1 && !!mappingReport().point.x")

        pick(1)
        pick(2)
        was = corner_at("from", 2), corner_at("to", 2)
        page.js("(f => { f.focus(); f.select(); })(document.querySelector('#mapping .map-side .map-sect input'))")
        browser.call("Input.insertText", text="40")            # px of the 64 wide output
        page.press(f"document.querySelector('{stage(1)}')", at=(0.02, 0.5))
        end = time.monotonic() + 10
        while corner_at("to", 2) == was[1] and time.monotonic() < end:
            time.sleep(0.05)
        assert corner_at("to", 2)[0] == pytest.approx(40 / 64, abs=0.002) and corner_at("from", 2) == was[0]

        # deleting a surface whose point is picked on the other stage leaves that stage drawing
        assert app.edit([{"op": "map_add", "id": "map1"}])["ok"]
        page.until(f"document.querySelectorAll('{stage(2)} polygon.surf').length === 2")
        page.js("window.__errors = []; addEventListener('error', e => __errors.push(String(e.message)))")
        pick(1)
        assert app.edit([{"op": "map_remove", "id": "map1", "surface": "surface1"}])["ok"]
        page.until(f"document.querySelectorAll('{stage(1)} polygon.surf').length === 1"
                   f" && document.querySelectorAll('{stage(2)} polygon.surf').length === 1")
        assert page.js("__errors") == []
        assert app.edit([{"op": "map_undo", "id": "map1"}])["ok"]
        # Input leaves it, and the output's stage is the one left
        page.press(top.format("Output"))
        page.until("!mappingReport().both && mappingReport().view === 'to'")
        assert page.js("document.querySelectorAll('#mapping .map-stage').length") == 1
        page.press(top.format("Both"))
        page.press(top.format("Input"))
        page.until("!mappingReport().both && mappingReport().view === 'from'")
        page.until("document.querySelectorAll('#mapping circle[data-key]').length === 8")
        page.press(top.format("Both"))
        page.press(top.format("Camera"))
        page.until("!mappingReport().both && mappingReport().view === 'camera'")
        # back in a narrow tile there is room for one: the one worked on
        page.press(top.format("Both"))
        browser.call("Emulation.setDeviceMetricsOverride", width=1280, height=800, deviceScaleFactor=1, mobile=False)
        page.click("#mapping .map-fill")
        page.until("!mappingReport().full && mappingReport().both && !!$('mapping').closest('.tile-body')")
        assert not page.shown(stage(1)) and page.shown(stage(2))


def test_in_a_narrow_tile_the_side_columns_fold_away(app):
    assert app.edit(MAPPING)["ok"]
    with page_probe.Browser(app.url, size=(1280, 800), gpu=False) as browser:
        page = Page(browser)
        page.until("mappingReport().mapping === 'map1' && !!$('mapping').closest('.tile-body')")
        assert page.size("#mapping")[0] < 760, "the default layout's tile, narrow enough to fold"
        # All outputs has room for them above and below its picture
        side, stage, left = (page.js(f"document.querySelector('#mapping .map-{c}').getBoundingClientRect().top")
                             for c in ("side", "middle", "left"))
        assert side < stage < left and page.size("#mapping .map-stage")[1] >= 120
        assert not page.shown("#mapping .map-fold")
        page_probe.open_output(browser)
        assert not page.shown("#mapping .map-left") and not page.shown("#mapping .map-side")
        fold = "[...document.querySelectorAll('#mapping .map-fold')].find(b => b.textContent === '{}')"
        page.js(f"({fold.format('Lists')}).click()")
        assert page.shown("#mapping .map-left") and not page.shown("#mapping .map-side")
        page.js(f"({fold.format('Settings')}).click()")
        assert page.shown("#mapping .map-side") and not page.shown("#mapping .map-left")
        page.js(f"({fold.format('Settings')}).click()")
        assert not page.shown("#mapping .map-side")
