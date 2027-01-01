"""The Outputs window's surface list and its keys (#959): a double-click on a surface's name renames it
in place, Ctrl/Cmd+D duplicates the current surface while the pane has the focus, and Reset corners
puts it back over the whole output. The real page in a headless Edge or Chrome, with real pointer
and key events."""
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from test_lumensynth_mapping_stage import CTRL  # noqa: E402
from test_lumensynth_mapping_stage import Stage  # noqa: E402
from test_lumensynth_mapping_stage import in_a_browser  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

DOOR = [[0.2, 0.2], [0.4, 0.2], [0.4, 0.4], [0.2, 0.4]]
WALL = [[0.75, 0.62], [0.95, 0.62], [0.95, 0.82], [0.75, 0.82]]
MESS = [[-0.3, 0.1], [0.4, -0.2], [0.5, 0.6], [0.1, 0.4]]      # a surface dragged partly off the output
WHOLE = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
PATCH = {"format": 3, "canvas": [64, 48], "instances": [
    {"id": "pattern1", "module": "pattern"},
    {"id": "map1", "module": "mapping", "mapping": {"surfaces": [
        {"id": "surface1", "name": "Door", "from": DOOR, "to": DOOR},
        {"id": "surface2", "name": "Wall", "from": WALL, "to": WALL}]}}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]}
RENAME = "#mapping .map-surfaces input.rename"
# the whole window, where the surface list shows beside the stage (a small tile has it behind Surfaces)
FILL = "[...document.querySelectorAll('#mapping button')].find(b => b.textContent === 'Fill window').click()"
RESET = "[...document.querySelectorAll('#mapping button')].find(b => b.textContent === 'Reset corners')"
# a Ctrl+D whose answer says whether the browser's own (its bookmark) was stopped
CTRL_D = """(() => { const e = new KeyboardEvent('keydown', {key: 'd', code: 'KeyD', ctrlKey: true, bubbles: true,
    cancelable: true}); (document.activeElement || document.body).dispatchEvent(e); return e.defaultPrevented; })()"""


class Pane(Stage):
    def surfaces(self):
        return self.mapping()["surfaces"]

    def names(self):
        return [s["name"] for s in self.surfaces()]

    def comes(self, get, want):
        end = time.monotonic() + 10
        while get() != want and time.monotonic() < end:
            time.sleep(0.05)
        assert get() == want

    def row_name(self, sid):
        x, y, w, h = self.rect(f'#mapping .map-surfaces li[data-sid="{sid}"] .name')
        return x + w / 2, y + h / 2

    def click(self, at, count=1):
        for kind, buttons in (("mousePressed", 1), ("mouseReleased", 0)):
            self.page.call("Input.dispatchMouseEvent", type=kind, x=at[0], y=at[1], button="left", buttons=buttons,
                           clickCount=count)

    def double_click_name(self, sid):
        self.click(self.row_name(sid))
        time.sleep(0.1)
        self.click(self.row_name(sid), 2)
        time.sleep(0.2)

    def renaming(self):
        """The rename field's text, or None without one."""
        return self.page.evaluate(f"(() => {{ const e = document.querySelector('{RENAME}');"
                                  " return e ? e.value : null; })()")

    def type(self, text):
        for ch in text:
            code, vk = ("Space", 32) if ch == " " else (f"Key{ch.upper()}", ord(ch.upper()))
            self.page.call("Input.dispatchKeyEvent", type="keyDown", key=ch, code=code, text=ch,
                           windowsVirtualKeyCode=vk)
            self.page.call("Input.dispatchKeyEvent", type="keyUp", key=ch, code=code, windowsVirtualKeyCode=vk)

    def enter(self):
        self.key("Enter", "Enter", 13)

    def escape(self):
        self.key("Escape", "Escape", 27)

    def switch(self, name):
        """The Mapping's parameter `name`, as the host has it."""
        ok, got = self.app.on_frame_thread(lambda: self.app.host.graph.instances["map1"].values.targets.get(name))
        assert ok, got
        return got

    def undo(self):
        assert self.app.edit([{"op": "map_undo", "id": "map1"}])["ok"]

    def edit(self, *edits):
        assert self.app.edit(list(edits))["ok"]

    def lists(self, sid, text):
        """Waits for the list to show surface `sid` as `text`."""
        self.until(f"(document.querySelector('#mapping .map-surfaces li[data-sid=\"{sid}\"]') || {{}}).textContent"
                   f" !== undefined && document.querySelector('#mapping .map-surfaces li[data-sid=\"{sid}\"]')"
                   f".textContent.includes('{text}')")


@pytest.fixture
def pane(folder):  # noqa: F811
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(PATCH))
        with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
            s = Pane(app, browser)
            page_probe.settle(browser, 2)
            page_probe.open_output(browser)
            s.until("!!document.querySelector('#mapping .map-surfaces li[data-sid=\"surface2\"]')"
                    " && !!document.querySelector('#mapping .map-stage').offsetParent")
            browser.evaluate(FILL)
            time.sleep(0.5)                  # the window and the side panel laid out
            yield s


@in_a_browser
def test_a_double_click_on_a_name_renames_it_in_place_and_its_letters_are_typed_not_keys(pane):
    s = pane
    s.double_click_name("surface1")
    assert s.renaming() == "Door"
    s.type("Tef Rc")                                             # the pane's T, E, F, R, C and Space's Take
    assert s.renaming() == "Tef Rc"                              # over the old name, which was selected
    assert not s.switch("test_card") and not s.switch("edit")
    s.enter()
    s.comes(s.names, ["Tef Rc", "Wall"])
    assert s.renaming() is None
    s.lists("surface1", "Tef Rc")
    s.undo()                                                     # one step
    s.comes(s.names, ["Door", "Wall"])


@in_a_browser
def test_esc_or_a_click_elsewhere_keeps_the_old_name(pane):
    s = pane
    s.double_click_name("surface2")
    s.type("Gate")
    s.escape()
    assert s.renaming() is None
    s.double_click_name("surface2")
    assert s.renaming() == "Wall"
    s.type("Gate")
    s.click(s.at(0.6, 0.1))                                      # the empty stage
    s.until(f"!document.querySelector('{RENAME}')")
    time.sleep(0.5)
    assert s.names() == ["Door", "Wall"]


@in_a_browser
def test_a_name_being_typed_outlives_the_list_being_redrawn(pane):
    s = pane
    s.double_click_name("surface1")
    s.type("Ha")
    s.edit({"op": "map_surface", "id": "map1", "surface": "surface2", "name": "Gate"})
    time.sleep(1.0)                                              # a poll or more
    assert s.renaming() == "Ha"
    s.type("tch")
    s.enter()
    s.comes(s.names, ["Hatch", "Gate"])
    s.lists("surface2", "Gate")                                  # the list caught up


@in_a_browser
@pytest.mark.parametrize("lock", [{"op": "map_surface", "id": "map1", "surface": "surface1", "locked": True},
                                  {"op": "lock", "id": "map1", "locked": True}], ids=["surface", "mapping"])
def test_nothing_locked_is_renamed_or_reset(pane, lock):
    s = pane
    s.edit({"op": "map_points", "id": "map1", "surface": "surface1", "which": "to",
            "points": [[n, *p] for n, p in enumerate(MESS, 1)]}, lock)
    s.until("!!document.querySelector('#mapping .map-surfaces li[data-sid=\"surface1\"] .row-lock[aria-pressed=\"true\"]')"
            " || !document.querySelector('#mapping .map-locknote').hidden")
    s.double_click_name("surface1")
    assert s.renaming() is None
    s.until(f"{RESET}.disabled")
    assert not s.app.edit([{"op": "map_points", "id": "map1", "surface": "surface1", "which": "to", "hand": True,
                            "points": [[n, *p] for n, p in enumerate(WHOLE, 1)]}])["ok"]
    assert s.surfaces()[0]["to"] == MESS


@in_a_browser
def test_ctrl_d_duplicates_the_current_surface_with_the_stage_focused_and_is_not_the_bookmark(pane):
    s = pane
    s.click(s.at(0.3, 0.3))                                      # the door, on the stage
    s.until("mappingReport().current === 'surface1'")
    assert s.page.evaluate(CTRL_D)
    s.comes(s.names, ["Door", "Wall", "Door copy"])
    new = s.surfaces()[2]
    s.until(f"mappingReport().current === '{new['id']}'")
    assert new["to"] == DOOR
    s.undo()
    s.comes(s.names, ["Door", "Wall"])


@in_a_browser
def test_ctrl_d_and_undo_work_from_the_list_where_t_is_still_not_the_test_card(pane):
    s = pane
    s.click(s.row_name("surface2"))
    s.until("mappingReport().current === 'surface2'")
    s.type("t")
    assert s.page.evaluate(CTRL_D)
    s.comes(s.names, ["Door", "Wall", "Wall copy"])
    assert not s.switch("test_card")                             # test_card only from the stage
    s.key("z", "KeyZ", 90, CTRL)
    s.comes(s.names, ["Door", "Wall"])


@in_a_browser
def test_ctrl_d_from_a_button_of_the_pane_and_on_a_locked_mapping(pane):
    s = pane
    s.click(s.row_name("surface1"))
    s.page.evaluate("document.querySelector('#mapping .map-left button').focus()")
    assert s.page.evaluate(CTRL_D)
    s.comes(s.names, ["Door", "Wall", "Door copy"])
    s.edit({"op": "lock", "id": "map1", "locked": True})
    s.until("!document.querySelector('#mapping .map-locknote').hidden")
    s.click(s.row_name("surface2"))
    assert s.page.evaluate(CTRL_D)                               # taken all the same: no bookmark
    time.sleep(0.5)
    assert s.names() == ["Door", "Wall", "Door copy"]


@in_a_browser
def test_ctrl_d_from_a_tick_box_duplicates_and_from_a_box_typed_in_is_only_taken(pane):
    s = pane
    s.click(s.row_name("surface1"))
    s.page.evaluate("document.querySelector('#mapping .map-fields input[type=checkbox]').focus()")
    assert s.page.evaluate(CTRL_D)
    s.comes(s.names, ["Door", "Wall", "Door copy"])
    s.page.evaluate("document.querySelector('#mapping .map-fields input[type=number]').focus()")
    assert s.page.evaluate(CTRL_D)                               # no bookmark, and nothing made of a slip in a box
    time.sleep(0.5)
    assert s.names() == ["Door", "Wall", "Door copy"]


@in_a_browser
def test_a_row_switch_clicked_during_a_rename_ends_it_and_shows(pane):
    s = pane
    s.double_click_name("surface1")
    s.type("Gate")
    x, y, w, h = s.rect('#mapping .map-surfaces li[data-sid="surface2"] .row-handles')
    s.click((x + w / 2, y + h / 2))
    s.until("!!document.querySelector('#mapping .map-surfaces li[data-sid=\"surface2\"] .row-handles.off')")
    assert s.renaming() is None and s.names() == ["Door", "Wall"]


@in_a_browser
def test_reset_corners_puts_the_current_surface_over_the_whole_output_as_one_step(pane):
    s = pane
    s.edit({"op": "map_points", "id": "map1", "surface": "surface1", "which": "to",
            "points": [[n, *p] for n, p in enumerate(MESS, 1)]})
    s.click(s.row_name("surface1"))
    s.until(f"mappingReport().current === 'surface1' && !{RESET}.disabled")
    s.page.evaluate(f"{RESET}.click()")
    s.comes(lambda: s.surfaces()[0]["to"], WHOLE)
    assert s.surfaces()[0]["from"] == DOOR and s.surfaces()[1]["to"] == WALL
    s.undo()
    s.comes(lambda: s.surfaces()[0]["to"], MESS)
