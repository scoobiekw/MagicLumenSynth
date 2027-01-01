"""The Output list in the Outputs window (#967, #974): one row for each Viewport Out and Combine
(projector_list.py): the screen its projector window is on, on/off and blackout, worked while editing
is locked; and the screen menu and on/off again on the module's own card in Parameters. The app through its HTTP API, and the real page in a headless Edge or Chrome, with
stand-ins for GLFW: no window opens on any screen; the browser tests skip without one."""
import os
import sys
import threading
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from lumensynth import edit_room  # noqa: E402
from lumensynth.projectors import Monitor  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_projectors import LAPTOP  # noqa: E402
from test_lumensynth_projectors import Backend  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402
from test_lumensynth_save import sends_through  # noqa: E402
from test_lumensynth_screens import FakeGlfw  # noqa: E402

needs_browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")

LEFT = Monitor("EPSON", 1920, 0, 1920, 1200)
RIGHT = Monitor("EPSON 2", 3840, 0, 1920, 1200)
# the displays a Full Screen opens on: the same three, by GLFW's names
DISPLAYS = [(m.name, rf"\\.\DISPLAY{n}", m.x, m.y, m.width, m.height, 60) for n, m in enumerate((LAPTOP, LEFT, RIGHT), 1)]


def at(monitor):
    """A monitor as map_screen takes it."""
    return monitor._asdict()


def box(iid, name, module, **fields):
    return {"id": iid, "name": name, "module": module, **fields}


def wire(source, port, to, inp):
    return {"from": [source, port], "to": [to, inp]}


def patch(*instances, wires=()):
    return {"format": 3, "canvas": [64, 48], "instances": [box("pattern1", "Stripes", "pattern"), *instances],
            "wires": list(wires)}


def mapping(iid, name, screen=None, send_over=None, **fields):
    held = {} if screen is None else {"mapping": {"screen": screen}}
    params = {"sender": name, **({} if send_over is None else {"send_over": send_over})}
    return box(iid, name, "mapping", params=params, **held, **fields)


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        glfw = FakeGlfw()
        glfw.listed = list(DISPLAYS)
        app.host.sends.screens.backend = glfw        # before any patch with a Full Screen: no real window
        app.host.sends.projectors.backend = Backend(monitors=[LAPTOP, LEFT, RIGHT])
        app.host.sends.projectors.enabled = True
        sends_through(app, Senders())
        app.host.memory = edit_room.Memory(app.host.ctx, read=lambda: None)     # an edit on air isn't refused for what other tests take
        yield app


def is_on(app, iid):
    s = app.state()
    return next(r["on"] for r in [*s["projectors"], *s["other_outputs"]] if r["id"] == iid)


def load(app, doc):
    app.on_frame_thread(lambda: app.host.load_patch(doc))


def lines(app):
    return {line["id"]: line for line in app.state()["projectors"]}


def until(app, seen, what, seconds=20):
    """The lines, once `seen` says they are as expected."""
    end = time.monotonic() + seconds
    while True:
        got = lines(app)
        if seen(got):
            return got
        if time.monotonic() > end:
            raise AssertionError(f"never {what}; the lines are {got!r}")
        time.sleep(0.05)


def screen_of(app, iid):
    return app.host.mapping(iid)["mapping"].get("screen")


def open_on(app):
    """{the Mapping or Combine with an open projector window: its monitor's name}."""
    return {w.title.split("(")[1].rstrip(")"): w.monitor.name if w.monitor else None
            for w in app.host.sends.projectors.backend.open_windows() if w.number is None}


def params(app, iid):
    return app.host.graph.instances[iid].values.targets


# ---------------------------------------------------------------- which lines there are
def test_a_line_for_each_mapping_and_combine(app):
    load(app, patch(
        mapping("map1", "Left", {**at(LEFT), "window": True}),
        mapping("map2", "Right", {**at(RIGHT), "window": False}),        # closed: still a projector
        mapping("map3", "Spare"),                                       # no screen yet: a line all the same
        box("combine1", "Splitter", "combine", combine={"screen": {"window": True}}),
        box("combine2", "Unused", "combine"),
        box("out1", "Preview", "fullscreen_out", params={"display": "EPSON 2"}),        # never a line
        wires=[wire("pattern1", "picture", "out1", "picture")]))
    got = lines(app)
    assert list(got) == ["map1", "map2", "map3", "combine1", "combine2"]
    assert [got[i]["kind"] for i in got] == ["window", "window", "none", "window", "none"]
    assert [got[i]["name"] for i in got] == ["Left", "Right", "Spare", "Splitter", "Unused"]
    assert [got[i]["on"] for i in got] == [True, False, True, True, False]     # map3: its feed (#976)
    assert [got[i]["partly"] for i in got] == [False, True, False, False, False]   # map2: its window shut, sending
    assert [got[i]["screen"] for i in got] == [2, 3, None, None, None]
    assert [got[i]["in_window"] for i in got] == [False, False, False, True, False]
    assert not any(got[i]["blackout"] for i in got)
    assert [got[i]["note"] for i in got] == ["", "", "", "", ""]


def test_a_line_says_where_its_picture_goes_on_to(app):
    load(app, patch(
        mapping("map1", "Wired", {**at(LEFT), "window": False}),
        mapping("map2", "Tile"), box("combine1", "Splitter", "combine"),
        mapping("map3", "Tile 2"), box("combine2", "Unshown", "combine"),
        mapping("map4", "Dark"),
        box("out1", "Wall", "fullscreen_out", params={"display": "EPSON"}),
        box("out2", "Tiles", "fullscreen_out", params={"display": "EPSON 2"}),
        box("out3", "Off", "fullscreen_out", params={"on": False}),
        wires=[wire("map1", "picture", "out1", "picture"),
               wire("map2", "picture", "combine1", "picture1"), wire("combine1", "picture", "out2", "picture"),
               wire("map3", "picture", "combine2", "picture1"), wire("map4", "picture", "out3", "picture")]))
    got = until(app, lambda got: got["map1"]["note"] and got["map2"]["note"], "the Full Screens showing")
    assert got["map1"]["note"] == "On a screen through Wall" and not got["map1"]["on"]       # off, and on the wall
    assert got["map2"]["note"] == got["combine1"]["note"] == "On a screen through Tiles"
    assert got["map3"]["note"] == "Goes into Unshown"
    assert got["map4"]["note"] == ""                                    # a Full Screen that is off shows nothing


def test_a_screen_that_is_not_connected_stays_the_one_chosen_and_says_so(app):
    gone = {"name": "SONY", "x": 5760, "y": 0, "width": 1280, "height": 720}
    load(app, patch(mapping("map1", "Left", {**gone, "window": True}),
                    mapping("map2", "Right", {**gone, "window": False})))
    got = lines(app)
    assert got["map1"]["screen"] is None and got["map1"]["missing"] == "SONY 1280 × 720: not connected"
    assert got["map1"]["note"] == "Showing in a window"
    assert got["map2"]["missing"] == "SONY 1280 × 720: not connected" and got["map2"]["note"] == ""


def test_a_screen_taken_over_by_another_of_its_size_says_which(app):
    gone = {"name": "SONY", "x": 5760, "y": 0, "width": 1920, "height": 1200}
    load(app, patch(mapping("map1", "Left", {**gone, "window": True})))
    got = until(app, lambda got: got["map1"]["note"], "a note")
    assert got["map1"]["missing"] == "SONY 1920 × 1200: not connected" and got["map1"]["screen"] is None
    assert got["map1"]["note"] == "Showing on screen 2 instead"


# ---------------------------------------------------------------- while editing is locked
def test_turning_projectors_off_and_on_moving_them_and_blackout_work_while_editing_is_locked(app):
    load(app, patch(
        mapping("map1", "Left", {**at(LEFT), "window": True}),
        mapping("map2", "Right", {**at(RIGHT), "window": True}, locked=True),
        box("combine1", "Splitter", "combine", combine={"screen": {**at(RIGHT), "window": False}})))
    until(app, lambda got: got["map1"]["on"] and app.host.edit_lock()["locked"], "editing locked, projectors on air")

    def locked_edit(*edits):
        assert app.host.edit_lock()["locked"], "the lock let go"
        answer = app.edit(list(edits))
        assert answer["ok"], answer

    refused = app.edit([{"op": "add_instance", "instance": {"module": "color"}}])
    assert not refused["ok"] and refused["error"].startswith("Editing is locked")     # the lock is a real one

    locked_edit({"op": "map_screen", "id": "map1", "screen": None})                  # off
    until(app, lambda got: not got["map1"]["on"] and "map1" not in open_on(app), "Left off")
    locked_edit({"op": "map_screen", "id": "map1", "screen": at(LEFT)})              # on, on its screen
    until(app, lambda got: got["map1"]["on"] and open_on(app).get("map1") == "EPSON", "Left on again")
    locked_edit({"op": "map_screen", "id": "map1", "screen": at(LAPTOP)})            # another screen
    until(app, lambda got: got["map1"]["screen"] == 1 and open_on(app).get("map1") == LAPTOP.name, "Left moved")
    # another screen for one that is off, staying off: the edit twice, in one
    locked_edit({"op": "map_screen", "id": "combine1", "screen": at(LEFT)},
                {"op": "map_screen", "id": "combine1", "screen": None})
    got = until(app, lambda got: got["combine1"]["screen"] == 2, "the Splitter's screen chosen")
    assert not got["combine1"]["on"] and "combine1" not in open_on(app)
    locked_edit({"op": "map_screen", "id": "combine1", "screen": at(LEFT)})
    until(app, lambda got: got["combine1"]["on"], "the Splitter on")
    locked_edit({"op": "map_screen", "id": "map2", "screen": None})                  # a locked Mapping's too

    for address in ("/lumensynth/map1/blackout", "/lumensynth/combine1/blackout"):
        assert app.host.edit_lock()["locked"], "the lock let go"
        assert app.control(address, [1])["ok"]
    until(app, lambda got: got["map1"]["blackout"] and got["combine1"]["blackout"], "both black")


# ---------------------------------------------------------------- the page's list, and the cards'
class Page:
    """The page's Output list, and waiting until it reads something."""

    def __init__(self, browser, instances):
        self.browser = browser
        page_probe.settle(browser, instances)

    def js(self, expression):
        return self.browser.evaluate(expression)

    def rows(self):
        return self.js("""[...document.querySelectorAll('#mapping .proj-line')].map(li => {
          const select = li.querySelector('select'), on = li.querySelector('.proj-on input'), dark = li.querySelector('.proj-blackout input');
          return {id: li.dataset.id, name: li.querySelector('.proj-name').textContent,
                  screen: select.options[select.selectedIndex].textContent,
                  options: [...select.options].map(o => o.textContent),
                  on: on.checked, canSwitch: !on.disabled, blackout: dark.checked,
                  note: li.querySelector('.proj-note').textContent};
        })""")

    def until(self, seen, what, seconds=20):
        end = time.monotonic() + seconds
        while True:
            got = {r["id"]: r for r in self.rows()}
            if seen(got):
                return got
            if time.monotonic() > end:
                raise AssertionError(f"never {what}; it shows {got!r}")
            time.sleep(0.1)

    def at(self, iid):
        """The selector of the line of `iid`."""
        return f'#mapping .proj-line[data-id="{iid}"]'

    def press(self, iid, what):                 # "proj-on" or "proj-blackout"
        self.js(f"document.querySelector('{self.at(iid)} .{what} input').click()")

    def choose(self, iid, text):
        self.js(f"""(() => {{
          const s = document.querySelector('{self.at(iid)} select');
          s.value = [...s.options].find(o => o.textContent.startsWith({text!r})).value;
          s.onchange();
        }})()""")


class Cards(Page):
    """The same controls on the modules' cards in Parameters."""

    def rows(self):
        return self.js("""[...document.querySelectorAll('.instance .proj-card')].map(line => {
          const select = line.querySelector('select'), on = line.querySelector('.proj-on input');
          return {id: line.closest('.instance').dataset.id,
                  screen: select.options[select.selectedIndex].textContent,
                  on: on.checked, canSwitch: !on.disabled,
                  note: line.querySelector('.proj-note').textContent};
        })""")

    def at(self, iid):
        return f'.instance[data-id="{iid}"] .proj-card'

    def open(self, iid):
        """Pick the box, which opens its card, and wait until its controls are in sight."""
        self.js(f"selectBox({{instance: '{iid}'}})")
        self.until(lambda _: self.js(f"!!document.querySelector('{self.at(iid)} select').offsetParent"), f"{iid}'s card open")


PAGE_PATCH = patch(
    mapping("map1", "Left", {**at(LEFT), "window": True}),
    mapping("map2", "Spare", send_over="nothing"),       # nothing to switch until it has a screen
    mapping("map3", "Wired"),
    box("combine1", "Splitter", "combine", combine={"screen": {**at(RIGHT), "window": False}}),
    box("out1", "Wall", "fullscreen_out", params={"display": "EPSON 2"}),
    wires=[wire("pattern1", "picture", "map1", "picture1"), wire("map3", "picture", "out1", "picture")])


@needs_browser
def test_the_list_turns_projectors_off_and_on_and_moves_them(app):
    load(app, PAGE_PATCH)
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Page(b, 6)
        got = page.until(lambda r: r.get("map3", {}).get("note"), "the list")
        assert list(got) == ["map1", "map2", "map3", "combine1"]
        assert got["map1"]["screen"] == "2: 1920 × 1200, EPSON" and got["map1"]["on"] and not got["map1"]["blackout"]
        assert got["map1"]["options"] == ["1: 1920 × 1080, MagicLumenSynth is on it, Built-in Display",
                                          "2: 1920 × 1200, EPSON", "3: 1920 × 1200, EPSON 2", "In a window"]
        assert got["map2"]["screen"] == "No screen: choose one" and got["map2"]["note"] == ""
        assert not got["map2"]["canSwitch"]
        assert got["map3"]["note"] == "On a screen through Wall"

        # each step waits for the app, then for the row: a pressed switch flips before the app answers
        def then(seen, row, what):
            until(app, seen, what)
            return page.until(row, what)

        page.press("map1", "proj-on")                                   # off, its screen kept
        then(lambda got: not got["map1"]["on"],
             lambda r: not r["map1"]["on"] and r["map1"]["screen"].startswith("2:"), "Left off")
        assert screen_of(app, "map1")["window"] is False
        page.choose("map1", "3:")                                       # another screen, staying off
        then(lambda got: got["map1"]["screen"] == 3, lambda r: r["map1"]["screen"].startswith("3:"), "Left's screen chosen")
        assert screen_of(app, "map1") == {**at(RIGHT), "window": False} and "map1" not in open_on(app)
        page.press("map1", "proj-on")
        then(lambda got: got["map1"]["on"], lambda r: r["map1"]["on"], "Left on")
        until(app, lambda got: open_on(app).get("map1") == "EPSON 2", "its window on screen 3")
        page.press("map1", "proj-blackout")
        then(lambda got: got["map1"]["blackout"], lambda r: r["map1"]["blackout"], "Left black")
        assert params(app, "map1")["blackout"]

        page.choose("map2", "In a window")                              # no projector yet: it opens
        then(lambda got: got["map2"]["on"], lambda r: r["map2"]["on"] and r["map2"]["screen"] == "In a window",
             "Spare in a window")
        page.press("combine1", "proj-on")                               # a Combine's, the same way
        then(lambda got: got["combine1"]["on"], lambda r: r["combine1"]["on"], "the Splitter on")
        until(app, lambda got: open_on(app).get("combine1") == "EPSON 2", "its window on screen 3")


@needs_browser
def test_a_mappings_and_a_combines_own_card_turn_it_off_and_on_and_move_it(app):
    load(app, PAGE_PATCH)
    with page_probe.Browser(app.url, gpu=False) as b:
        cards, listed = Cards(b, 6), Page(b, 6)
        got = cards.until(lambda r: r.get("map3", {}).get("note"), "the cards")
        assert list(got) == ["map1", "map2", "map3", "combine1"]        # no other box's card has one
        assert got["map1"]["screen"] == "2: 1920 × 1200, EPSON" and got["map1"]["on"]
        assert got["map2"]["screen"] == "No screen: choose one" and not got["map2"]["canSwitch"]
        assert got["map3"]["note"] == "On a screen through Wall"
        until(app, lambda _: app.host.edit_lock()["locked"], "editing locked")

        cards.open("map1")
        cards.press("map1", "proj-on")
        until(app, lambda got: not got["map1"]["on"], "Left off")
        listed.until(lambda r: not r["map1"]["on"], "the pane's list says so too")
        cards.choose("map1", "3:")                                      # staying off
        until(app, lambda got: got["map1"]["screen"] == 3, "Left's screen chosen")
        cards.until(lambda r: r["map1"]["screen"].startswith("3:") and not r["map1"]["on"], "the card to say so")
        cards.press("map1", "proj-on")
        until(app, lambda got: open_on(app).get("map1") == "EPSON 2", "its window on screen 3")
        cards.open("combine1")
        cards.press("combine1", "proj-on")
        until(app, lambda got: open_on(app).get("combine1") == "EPSON 2", "the Splitter's window")
        assert app.host.edit_lock()["locked"], "the lock let go"


@needs_browser
def test_a_long_list_leaves_the_stage_its_height_and_an_open_outputs_surfaces_in_sight(app):
    many = [mapping(f"map{n}", f"Projector {n}") for n in range(1, 9)]
    load(app, patch(*many[:1]))

    def boxes(page):
        return page.js("""(() => {
          const box = s => document.querySelector('#mapping ' + s).getBoundingClientRect();
          const list = document.querySelector('#mapping .proj-list'), left = box('.map-left'), surfaces = box('.map-surfaces');
          return {list: box('.proj-list').height, line: box('.proj-line').height, scrolls: list.scrollHeight > list.clientHeight + 1,
                  stage: box('.map-stage').height, surfaces: surfaces.height > 0 && surfaces.bottom <= left.bottom};
        })()""")

    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as b:
        page = Page(b, 2)
        b.evaluate("mappingPane.setFull(true)")             # the whole window, a known size
        page.until(lambda r: list(r) == ["map1"], "one row")
        page_probe.open_output(b)
        one = boxes(page)
        assert one["list"] <= one["line"] + 6 and not one["scrolls"] and one["surfaces"]
        load(app, patch(*many))
        page.until(lambda r: len(r) == 8, "eight rows")
        page_probe.open_output(b)
        got = boxes(page)
        assert got["scrolls"] and got["surfaces"] and got["stage"] == pytest.approx(one["stage"], abs=2)
        page.js("mappingPane.out()")                        # All outputs: the column is the list's
        page.until(lambda _: page.js("mappingReport().view === 'all'"), "all of them")
        got = boxes(page)
        assert not got["scrolls"] and got["list"] > 7 * got["line"] and got["stage"] >= one["stage"] - 40


@needs_browser
def test_a_lines_on_covers_its_window_and_its_feed_and_shows_when_only_one_is_on(app):
    load(app, patch(mapping("map1", "Old", {**at(LEFT), "window": False}), mapping("map2", "Feed", send_over="ndi")))
    own = "Syphon" if sys.platform == "darwin" else "Spout"

    def feeds():                        # the names something is sent under: the host's senders
        return {name for _, name in app.host.sends.senders}

    boxes = """[...document.querySelectorAll('#mapping .proj-line .proj-on')].map(label => {
        const box = label.querySelector('input');
        return [box.checked, box.indeterminate, !box.disabled, label.title];
    })"""
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Page(b, 3)

        def reads(left, feed, what):
            page.until(lambda _: [row[:3] for row in page.js(boxes)] == [left, feed], what)
            return [row[3] for row in page.js(boxes)]

        # its window shut and its feed sending, as an old patch can be: neither on nor off
        titles = reads([False, True, True], [True, False, True], "half on")
        assert titles == [f"On: it shows on its screen and sends over {own}", "Off: it stops sending over NDI"]
        page.press("map1", "proj-on")                                   # both on
        reads([True, False, True], [True, False, True], "on")
        until(app, lambda _: open_on(app).get("map1") == "EPSON" and "Old" in feeds(), "its window and its feed")
        page.press("map1", "proj-on")                                   # both off
        reads([False, False, True], [True, False, True], "off")
        until(app, lambda _: "map1" not in open_on(app) and "Old" not in feeds(), "neither")
        page.press("map2", "proj-on")
        until(app, lambda _: "Feed" not in feeds(), "the feed stopped")
        # its own card: map1's says it too. By then the page has a poll read after the press, so its switch stays off
        card = "document.querySelector('.instance[data-id=\"map2\"]').textContent"
        page.until(lambda _: "Feed switched off" in page.js(card), "its card says so")
        page.press("map2", "proj-on")
        until(app, lambda _: "Feed" in feeds(), "the feed again")


@needs_browser
@pytest.mark.parametrize("iid", ["map1", "full1"])
def test_a_switch_never_goes_back_for_a_poll_read_before_the_press(app, iid):
    load(app, patch(mapping("map1", "Left", screen={**at(LEFT), "window": True}), box("full1", "Wall", "fullscreen_out", params={"display": "EPSON 2", "on": True}),
                    wires=[wire("pattern1", "picture", "map1", "picture1"), wire("pattern1", "picture", "full1", "picture")]))
    was, polls, late, next_one = app.poll_state, [], threading.Event(), threading.Event()

    def poll_state(since=None):                             # a whole state from before the press, held till after its answer; then no more
        got = was(None)
        polls.append(got)
        (late if len(polls) == 1 else next_one).wait(20)
        return got
    with page_probe.Browser(app.url, gpu=False) as b:
        on = f"document.querySelector('#mapping li[data-id=\"{iid}\"] .proj-on input').checked"
        end = time.monotonic() + 20
        while not b.evaluate(f"!!document.querySelector('#mapping li[data-id=\"{iid}\"]') && {on}"):
            assert time.monotonic() < end
            time.sleep(0.05)
        app.poll_state = poll_state
        try:
            while not polls and time.monotonic() < end:
                time.sleep(0.02)
            b.evaluate(f"document.querySelector('#mapping li[data-id=\"{iid}\"] .proj-on input').click()")
            b.evaluate("window.drawn = 0; (r => { window.render = s => { r(s); drawn++; }; })(window.render)")
            while is_on(app, iid) and time.monotonic() < end:
                time.sleep(0.02)
            time.sleep(0.3)                                 # the page has its answer
            late.set()
            while not b.evaluate("drawn") and time.monotonic() < end:
                time.sleep(0.02)
            assert b.evaluate("drawn") == 1 and not b.evaluate(on)          # the old poll is drawn, and the switch stays off
        finally:
            next_one.set()


@needs_browser
def test_a_change_shows_before_the_next_poll_and_the_next_change_goes_by_it(app):
    load(app, PAGE_PATCH)
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Page(b, 6)
        page.until(lambda r: r.get("map1", {}).get("on"), "the list")
        page.js("window.render = () => {}")                 # the page hears nothing more from the app
        page.press("map1", "proj-on")
        until(app, lambda got: not got["map1"]["on"], "Left off")
        time.sleep(0.5)                                     # the page has had its answer
        assert not {r["id"]: r for r in page.rows()}["map1"]["on"]          # the switch stays as pressed
        page.choose("map1", "3:")                           # and this knows it is off: it stays off
        until(app, lambda got: got["map1"]["screen"] == 3, "Left's screen chosen")
        assert screen_of(app, "map1") == {**at(RIGHT), "window": False} and "map1" not in open_on(app)
        time.sleep(0.5)
        page.press("map1", "proj-on")                       # on, on the screen just chosen
        until(app, lambda _: open_on(app).get("map1") == "EPSON 2", "its window on screen 3")
