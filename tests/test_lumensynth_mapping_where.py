"""The Outputs window says where you are and what you are changing (#956): a picker for the Mapping,
whether a drag shows on a wall now, what the view means, which picture, and what a drag moves.
The real page in a headless Edge or Chrome, with a stand-in for GLFW's screens and projector
windows (no window opens); skips without a browser."""
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_projectors import LAPTOP  # noqa: E402
from test_lumensynth_projectors import PJ  # noqa: E402
from test_lumensynth_projectors import Backend  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

needs_browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
# two surfaces side by side on map1, so there is one to dim, and a second Mapping to switch to
LEFT = [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]
RIGHT = [[0.5, 0], [1, 0], [1, 1], [0.5, 1]]
PATCH = {"format": 3, "canvas": [64, 48], "instances": [
    {"id": "pattern1", "name": "Stripes", "module": "pattern"},
    {"id": "color1", "name": "Wash", "module": "color"},
    {"id": "map1", "name": "Mapping 1", "module": "mapping", "mapping": {"surfaces": [
        {"id": "surface1", "name": "Door", "from": LEFT, "to": LEFT},
        {"id": "surface2", "name": "Window", "from": RIGHT, "to": RIGHT}]}},
    {"id": "map2", "name": "Mapping 2", "module": "mapping", "params": {"sender": "Second"}}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]}
SCREEN = {"name": PJ.name, "x": PJ.x, "y": PJ.y, "width": PJ.width, "height": PJ.height}


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.host.sends.projectors.backend = Backend(monitors=[LAPTOP, PJ])
        app.host.sends.projectors.enabled = True
        app.host.sends.open_sender = Senders()      # sends on any platform (Spout won't open on Linux)
        app.host.sends.unavailable = {}
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        yield app


class Page:
    """The page's Outputs window, and waiting until it says something."""

    def __init__(self, browser):
        self.browser = browser
        page_probe.settle(browser, len(PATCH["instances"]))
        page_probe.open_output(browser)

    def js(self, expression):
        return self.browser.evaluate(expression)

    def text(self, part):
        return self.js(f"document.querySelector('#mapping {part}').textContent")

    def lines(self):
        return [self.text(part) for part in (".map-wall", ".map-what", ".map-moving")]

    def choices(self):
        return self.js("[...document.querySelector('#mapping .map-pick').options].map(o => o.text)")

    def picked(self):
        return self.js("document.querySelector('#mapping .map-pick').value")

    def until(self, what, seen, seconds=20):
        end = time.monotonic() + seconds
        while True:
            got = seen()
            if got == what:
                return
            if time.monotonic() > end:
                raise AssertionError(f"never: {what!r}; it says {got!r} (lines {self.lines()})")
            time.sleep(0.1)

    def wall(self, words):
        self.until(words, lambda: self.text(".map-wall"))

    def view(self, words):
        self.until(words, lambda: self.text(".map-what"))

    def moves(self, words):
        self.until(words, lambda: self.text(".map-moving"))

    def show(self, view):                   # Input, Output or Camera, in the top bar
        self.js(f"[...document.querySelectorAll('#mapping .map-top button')].find(b => b.textContent === '{view}').click()")

    def dimmed(self):
        return self.js("[...document.querySelectorAll('#mapping polygon.surf.other')].map(p => p.dataset.sid)")


def browser(app):
    return page_probe.Browser(app.url, gpu=False)


OUTPUT = "Output: where each surface lands on it."
def no_screen(app):
    system = {"spout": "Spout", "syphon": "Syphon"}[app.host.sends.system]
    return f"On no screen. {system} receivers still get your changes"


@needs_browser
def test_the_picker_switches_the_pane_and_stays_in_step_with_the_shared_selection(app):
    with browser(app) as b:
        page = Page(b)
        page.wall(no_screen(app))
        assert app.edit([{"op": "map_fit", "id": "map2", "fit": True}])["ok"]       # with a surface to move
        assert page.choices() == ["Mapping 1, no screen", "Mapping 2, no screen"] and page.picked() == "map1"
        page.js("(() => { const p = document.querySelector('#mapping .map-pick'); p.value = 'map2'; p.onchange(); })()")
        page.moves("Moving: Surface 1, the whole surface")      # map2's own surface
        page.view(f"{OUTPUT} Picture: nothing is wired in.")
        page.until("map2", lambda: app.selection["instance"])   # the node graph's pick
        assert page.js("mappingReport().mapping") == "map2"
        assert page.js("mappingList.follow(STATE)") == "map2"  # as the Output list highlights it
        assert page.js("[...document.querySelectorAll('#graph .node.selected')].map(g => g.dataset.id)") == ["map2"]
        assert app.select("map1")["ok"]                        # a click in the node graph
        page.until("map1", page.picked)
        page.view(f"{OUTPUT} Picture: Stripes.")


@needs_browser
def test_the_lines_change_as_a_projector_window_opens_and_closes(app):
    with browser(app) as b:
        page = Page(b)
        assert app.edit([{"op": "map_screen", "id": "map1", "screen": SCREEN}])["ok"]
        page.wall("On screen 2: changes show on the wall now")
        page.until(["Mapping 1, screen 2", "Mapping 2, no screen"], page.choices)
        assert page.js("document.querySelector('#mapping .map-wall').classList.contains('live')")
        page.show("Camera")
        page.wall("On screen 2: dragging these corners changes nothing until you press Apply")
        page.show("Output")
        assert app.edit([{"op": "map_screen", "id": "map1", "screen": {}}])["ok"]       # In a window
        page.wall("In a window, on no screen of its own: changes show there now")
        assert app.edit([{"op": "map_screen", "id": "map1", "screen": None}])["ok"]
        page.wall(no_screen(app))


@needs_browser
def test_a_screen_reached_through_an_output_is_never_said_to_be_no_screen(app):
    with browser(app) as b:
        page = Page(b)
        assert app.edit([{"op": "add_instance", "instance": {"id": "combine1", "module": "combine", "name": "Splitter"}},
                         {"op": "add_wire", "from": ["map1", "picture"], "to": ["combine1", "picture1"]},
                         {"op": "map_screen", "id": "combine1", "screen": SCREEN}])["ok"]
        page.wall("On screen 2 through Splitter: changes show on the wall now")
        page.until("Mapping 1, screen 2 via Splitter", lambda: page.choices()[0])


@needs_browser
def test_the_lines_follow_the_view_the_picture_and_what_would_move(app):
    with browser(app) as b:
        page = Page(b)
        page.view(f"{OUTPUT} Picture: Stripes.")
        page.moves("Moving: Door, the whole surface")           # nothing selected: the arrows' surface
        page.until(["surface2"], page.dimmed)
        page.js("document.querySelector('#mapping .map-stage').focus()")
        b.call("Input.dispatchKeyEvent", type="keyDown", key="Tab", code="Tab", windowsVirtualKeyCode=9)
        page.moves("Moving: Door, top left corner")
        assert app.edit([{"op": "add_wire", "from": ["color1", "picture"], "to": ["map1", "picture1"]}])["ok"]
        page.view(f"{OUTPUT} Picture: Wash.")
        page.show("Input")
        page.view("Input: which part of the picture each surface takes. Picture: Wash.")
        assert app.edit([{"op": "remove_wire", "to": ["map1", "picture1"]}])["ok"]
        page.view("Input: which part of the picture each surface takes. Picture: nothing is wired in.")


@needs_browser
def test_a_mapping_that_is_not_sending_is_not_said_to_reach_a_receiver(app):
    shared = dict(PATCH, instances=PATCH["instances"][:3] + [{k: v for k, v in PATCH["instances"][3].items() if k != "params"}])
    app.on_frame_thread(lambda: app.host.load_patch(shared))      # both Mappings on the default sender name
    system = {"spout": "Spout", "syphon": "Syphon"}[app.host.sends.system]
    with browser(app) as b:
        page = Page(b)
        def refused():
            return [k for k in ("map1", "map2") if (app.host.sends.status.get(k) or {}).get("error")]
        page.until(1, lambda: len(refused()))       # which one gets the name is the host's choice
        [loser] = refused()
        assert app.select(loser)["ok"]
        page.until(loser, page.picked)
        page.wall(f"On no screen. {system} isn't sending it either (see Parameters)")
        assert app.select("map1" if loser == "map2" else "map2")["ok"]
        page.wall(no_screen(app))


@needs_browser
def test_a_blacked_out_wall_is_never_said_to_show_changes(app):
    def switch(address, on):
        assert app.host.apply_control_message(address, [int(on)])

    with browser(app) as b:
        page = Page(b)
        assert app.edit([{"op": "map_screen", "id": "map1", "screen": SCREEN}])["ok"]
        page.wall("On screen 2: changes show on the wall now")
        switch("/lumensynth/map1/blackout", True)
        page.wall("On screen 2, but the picture is black: this Viewport Out's blackout is on")
        assert not page.js("document.querySelector('#mapping .map-wall').classList.contains('live')")
        switch("/lumensynth/map1/blackout", False)
        page.wall("On screen 2: changes show on the wall now")
        switch("/lumensynth/blackout", True)
        page.wall("On screen 2, but black: Blackout is on")
        assert app.edit([{"op": "map_screen", "id": "map1", "screen": None}])["ok"]
        page.wall("On no screen, and black: Blackout is on")
