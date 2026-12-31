"""The Outputs window's projector wizard (#963): Picture, Screen, Aim, Fit, Done. The real page in a
headless Edge or Chrome, with a stand-in for GLFW's screens and projector windows (no window opens,
no number goes on a screen); skips without a browser."""
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from lumensynth.new_output import filling  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_projectors import LAPTOP  # noqa: E402
from test_lumensynth_projectors import PJ  # noqa: E402
from test_lumensynth_projectors import PJ2  # noqa: E402
from test_lumensynth_projectors import Backend  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402

needs_browser = pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
# a patch as most are: a picture going to a Video Out
VIDEO = {"format": 3, "canvas": [64, 48], "instances": [
    {"id": "pattern1", "name": "Stripes", "module": "pattern"},
    {"id": "color1", "name": "Wash", "module": "color"},
    {"id": "video_out1", "name": "Video Out", "module": "video_out"}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["video_out1", "picture"]}]}


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.host.sends.projectors.backend = Backend(monitors=[LAPTOP, PJ, PJ2])    # the app is on the laptop
        app.host.sends.projectors.enabled = True
        app.host.sends.open_sender = Senders()      # sends on any platform (Spout won't open on Linux)
        app.host.sends.unavailable = {}
        yield app


def load(app, patch):
    app.on_frame_thread(lambda: app.host.load_patch(patch))


class Wizard:
    """The wizard in the page, and waiting for what it shows. Its pane shows only in a patch with
    a Mapping; without one its box is built but parked, so it is read and pressed all the same."""

    def __init__(self, browser, instances=0):
        self.browser = browser
        page_probe.settle(browser, instances)

    def js(self, expression):
        return self.browser.evaluate(expression)

    def now(self):
        return self.js("""(() => {
          const w = document.querySelector('#mapping .map-wizard');
          const all = s => [...w.querySelectorAll(s)].map(e => e.textContent);
          const step = w && w.querySelector('.wiz-step.now');
          return w && {step: step ? Number(step.textContent[0]) : null, say: all('.wiz-say').join(' '), warn: all('.wiz-warn'),
                       buttons: Object.fromEntries([...w.querySelectorAll('button.wiz-btn')].map(b =>
                         [b.dataset.act, [b.children[0].textContent, b.children[1].textContent, b.disabled]])),
                       options: all('.wiz-pick option'), picked: (w.querySelector('.wiz-pick') || {}).value || null};
        })()""")

    def until(self, seen, what, seconds=20):
        end = time.monotonic() + seconds
        while True:
            got = self.now()
            if got and seen(got):
                return got
            if time.monotonic() > end:
                raise AssertionError(f"never {what}; it shows {got!r}")
            time.sleep(0.1)

    def step(self, n):
        return self.until(lambda w: w["step"] == n, f"step {n}")

    def press(self, act):
        self.until(lambda w: act in w["buttons"] and not w["buttons"][act][2], f"a {act} button")
        self.js(f"document.querySelector('#mapping .map-wizard button[data-act=\"{act}\"]').click()")

    def pick(self, value):
        self.js("(() => { const s = document.querySelector('#mapping .wiz-pick');"
                f" s.value = {value!r}; s.onchange(); }})()")

    def closed(self):
        return self.until(lambda w: "guide" in w["buttons"], "closed, with its Guide button")


def browser(app):
    return page_probe.Browser(app.url, gpu=False)


def eventually(seen, what, seconds=20):
    end = time.monotonic() + seconds
    while not seen():
        if time.monotonic() > end:
            raise AssertionError(f"never {what}")
        time.sleep(0.05)


def mappings(app):
    return [i for i in app.host.patch()["instances"] if i["module"] == "mapping"]


def screen(app, iid):
    return app.host.mapping(iid)["mapping"].get("screen")


def shown(app, iid, pid):
    return bool(app.host.graph.instances[iid].values.targets[pid])


def windows(app):
    return [(w.title, w.monitor.name) for w in app.host.sends.projectors.backend.open_windows() if w.number is None]


@needs_browser
def test_five_steps_from_an_empty_patch(app):
    load(app, {"format": 3, "canvas": [64, 48], "instances": [], "wires": []})
    with browser(app) as b:
        wizard = Wizard(b)
        first = wizard.step(1)
        assert "no picture to show yet" in first["say"] and list(first["buttons"]) == ["pattern"]
        assert first["buttons"]["pattern"][1] == "not on a screen yet"
        assert app.host.patch()["instances"] == []                  # nothing until a button is pressed
        wizard.press("pattern")

        second = wizard.step(2)                                     # one press: the Pattern, the Mapping, the wire
        assert [i["id"] for i in app.host.patch()["instances"]] == ["pattern1", "mapping1"]
        assert app.host.patch()["wires"] == [{"from": ["pattern1", "picture"], "to": ["mapping1", "picture1"]}]
        assert second["options"][0] == "1: Built-in Display, 1920 × 1080 (MagicLumenSynth is on it)"
        assert second["picked"] == "2"                              # the first screen the app isn't on
        assert second["buttons"]["open"][:2] == ["Open on screen 2", "changes the wall now"]
        assert second["buttons"]["identify"][1] == "numbers on all screens, 3 s"
        assert screen(app, "mapping1") is None and windows(app) == []
        wizard.press("identify")
        log = app.host.sends.projectors.backend.log
        eventually(lambda: ("number", 2, PJ.name) in log, "Identify numbered the screens")
        wizard.press("open")

        third = wizard.step(3)
        eventually(lambda: windows(app) == [("MagicLumenSynth projector (mapping1)", PJ.name)], "the window opened")
        sized = app.host.graph.instances["mapping1"].values.targets          # it has the screen's size, and fills it
        assert (sized["width"], sized["height"]) == (PJ.width, PJ.height)
        assert app.host.mapping("mapping1")["mapping"]["surfaces"][0]["from"] == filling((64, 48), (PJ.width, PJ.height))
        assert not shown(app, "mapping1", "test_card") and third["buttons"]["card"][1] == "changes the wall now"
        wizard.press("card")
        third = wizard.until(lambda w: "card" not in w["buttons"], "the test card showing")
        assert shown(app, "mapping1", "test_card") and shown(app, "mapping1", "edit")
        assert third["step"] == 3 and third["say"].startswith("The test card is on the wall")     # it waits while you aim
        wizard.press("next")

        fourth = wizard.step(4)
        assert "four corners" in fourth["say"] and fourth["buttons"]["next"][1] == "wall unchanged"
        assert wizard.js("mappingReport().view") == "to"
        wizard.press("back")
        wizard.step(3)
        wizard.press("next")
        wizard.press("next")

        fifth = wizard.step(5)
        assert fifth["buttons"]["finish"][1] == "changes the wall now" and "blend" not in fifth["buttons"]
        assert shown(app, "mapping1", "test_card")
        wizard.press("finish")
        closed = wizard.until(lambda w: "guide" in w["buttons"] and not w["warn"], "closed, nothing left on")
        assert closed["step"] is None
        assert not shown(app, "mapping1", "test_card") and not shown(app, "mapping1", "edit")
        assert windows(app) == [("MagicLumenSynth projector (mapping1)", PJ.name)]           # still on the projector
        wizard.press("guide")
        wizard.step(3)                                              # set up, with the card off


@needs_browser
def test_the_step_comes_from_the_patch_and_closing_changes_nothing(app):
    load(app, VIDEO)
    with browser(app) as b:
        wizard = Wizard(b, 3)
        assert app.edit([{"op": "add_instance", "instance": {"module": "mapping", "id": "mapping1"}}])["ok"]
        first = wizard.until(lambda w: "wire it into Viewport Out 1" in w["say"], "step 1 for the Mapping added")
        assert first["step"] == 1 and "Video Out's picture is picked for you" in first["say"]
        assert first["options"][:2] == ["Video Out's picture", "Stripes"] and first["picked"] == '["video_out1","picture"]'
        wizard.press("use")
        wizard.step(2)
        assert app.host.patch()["wires"][-1] == {"from": ["video_out1", "picture"], "to": ["mapping1", "picture1"]}
        wizard.press("back")                                        # Back, and keeping what is wired
        again = wizard.step(1)
        assert again["buttons"]["use"][2] and again["say"].startswith("Viewport Out 1 has Video Out's picture wired in")
        wizard.pick('["color1","picture"]')
        wizard.until(lambda w: not w["buttons"]["use"][2], "Use this picture for another one")
        wizard.press("next")
        wizard.step(2)
        before = app.host.patch()
        wizard.js("document.querySelector('#mapping .wiz-close').click()")
        wizard.closed()
        assert app.host.patch() == before and windows(app) == []
        wizard.press("guide")
        wizard.step(2)
        # set up by hand, the card on: the guide no longer shows by itself, and reopens at the corners
        assert app.edit([{"op": "map_screen", "id": "mapping1",
                          "screen": {"name": PJ.name, "x": PJ.x, "y": PJ.y, "width": PJ.width, "height": PJ.height}}])["ok"]
        app.host.apply_control_message("/lumensynth/mapping1/test_card", [1])
    with browser(app) as b:
        wizard = Wizard(b, 4)
        assert wizard.closed()["warn"] == ["The test card is still on: the Test card button turns it off."]
        wizard.press("guide")
        fourth = wizard.step(4)
        wizard.js("[...document.querySelectorAll('#mapping .map-top button')].find(b => b.textContent === 'Input').click()")
        wizard.until(lambda w: "Press Output above: the corners to drag are there." in w["warn"], "told to go to Output")
        # filling the window, Both has the output's corners in sight too, whichever stage is worked on (#964)
        wizard.js("document.querySelector('#mapping .map-fill').click()")
        wizard.js("[...document.querySelectorAll('#mapping .map-top button')].find(b => b.textContent === 'Both').click()")
        wizard.until(lambda w: "Press Output above: the corners to drag are there." not in w["warn"], "quiet about Output")
        assert fourth["buttons"]["back"][1] == "wall unchanged"
        wizard.press("back")
        wizard.press("back")
        second = wizard.step(2)
        assert second["buttons"]["shut"][1] == "changes the wall now" and "open" not in second["buttons"]
        assert second["say"].startswith("Viewport Out 1 is on screen 2")
        wizard.pick("3")
        moved = wizard.until(lambda w: "open" in w["buttons"], "a Move button")
        assert moved["buttons"]["open"][0] == "Move to screen 3"
        wizard.press("shut")
        eventually(lambda: windows(app) == [], "the window closed")
        wizard.step(2)


@needs_browser
def test_another_projector_obeys_the_edit_lock_and_adds_a_mapping_of_its_own(app):
    load(app, VIDEO)
    with browser(app) as b:
        wizard = Wizard(b, 3)
        wizard.press("use")                                         # no Mapping yet: it adds one and wires it
        wizard.step(2)
        assert [m["id"] for m in mappings(app)] == ["mapping1"]
        assert mappings(app)[0]["params"]["send_over"] == "nothing"     # made for a screen (#976)
        wizard.press("open")
        wizard.press("card")
        wizard.press("next")
        wizard.press("next")
        wizard.step(5)
        eventually(lambda: app.host.edit_lock()["locked"], "editing locked, the projector showing")
        wizard.press("another")
        eventually(lambda: not shown(app, "mapping1", "test_card"), "the card went off")
        locked = wizard.until(lambda w: w["step"] == 1 and "unlock" in w["buttons"], "step 1, locked")
        assert locked["buttons"]["use"][2] and "Editing is locked while Viewport Out 1 is on air" in locked["warn"][0]
        assert len(mappings(app)) == 1
        wizard.press("unlock")
        wizard.press("use")
        second = wizard.until(lambda w: w["step"] == 2 and w["picked"], "the second Viewport Out's screen")
        assert [m["id"] for m in mappings(app)] == ["mapping1", "mapping2"]
        assert mappings(app)[1]["params"]["sender"] == "Magic LumenSynth Mapping 2"     # each sends under its own name
        assert second["picked"] == "3" and second["options"][1].endswith("(Viewport Out 1 is on it)")
        wizard.press("open")
        wizard.step(3)
        wizard.press("next")
        wizard.press("next")
        # offered once the page has heard that the Fit step turned Fit to a surface on (#973)
        fifth = wizard.until(lambda w: w["step"] == 5 and "blend" in w["buttons"], "step 5, with the blend helper")
        assert fifth["buttons"]["blend"][:2] == ["Show the blend helper", "wall unchanged"]
        wizard.press("blend")
        assert wizard.js("document.querySelectorAll('#mapping .blend-list.wiz-flash').length") == 1
        # the pane brought it into sight: the projector's column, the blend helper unfolded (#964)
        assert wizard.js("!document.querySelector('#mapping .map-projector').hidden"
                         " && document.querySelector('#mapping .blend-list').closest('details').open")


@needs_browser
def test_where_there_are_no_projector_windows_it_says_so_and_goes_on(app):
    projectors = app.host.sends.projectors
    projectors.backend, projectors.platform = None, "darwin"        # a Mac
    load(app, VIDEO)
    with browser(app) as b:
        wizard = Wizard(b, 3)
        wizard.press("use")
        second = wizard.step(2)
        assert mappings(app)[0]["params"]["send_over"] == "host"        # no window here: it goes out this way
        assert second["say"].startswith("Outputs open on a screen only on Windows for now.")
        assert list(second["buttons"]) == ["elsewhere", "back"]
        wizard.press("elsewhere")
        third = wizard.step(3)
        assert third["buttons"]["card"][1] == "changes the wall now" and screen(app, "mapping1") is None
        # no Mapping here has a screen: Another projector adds one, not bouncing between the ones set up
        for n in (2, 3):
            wizard.press("next")
            wizard.press("next")
            wizard.press("another")
            wizard.until(lambda w: w["step"] == 1 and "One more projector" in w["say"], "one more projector")
            wizard.press("use")
            wizard.step(2)
            assert [m["id"] for m in mappings(app)][-1] == f"mapping{n}"
            wizard.press("elsewhere")
            wizard.step(3)
        # another patch with the same ids: nothing of the last one's steps is kept
        load(app, dict(VIDEO, instances=[*VIDEO["instances"], {"id": "mapping3", "name": "Mapping 3", "module": "mapping"}],
                       wires=[*VIDEO["wires"], {"from": ["video_out1", "picture"], "to": ["mapping3", "picture1"]}]))
        wizard.until(lambda w: w["step"] == 2 and "elsewhere" in w["buttons"], "the screen step again")
