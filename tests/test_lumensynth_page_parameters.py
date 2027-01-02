"""What the Parameters pane shows: the box selected in the node graph alone (by a click or Find), and
the pinned ones; with none selected, what matches the filter typed over it, or, nothing typed, a line
for each box. In a patch of a hundred boxes every card stood under the others, and a scroll that
went too far lost the one just picked. The real page, in a headless Edge or Chrome, with real mouse
and key events (skips without one); the matching itself under Node."""
import json
import os
import socket
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402
from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth.app import App  # noqa: E402

PARAMS = [{"id": "crossfade", "text": "Crossfade crossfade Mix"}, {"id": "key_level", "text": "Key level key level Luma key"},
          {"id": "speed", "text": "Speed speed Motion"}]


def match(query, card="Mixer A Main mixer1 mixer"):
    return node(f"{page_code('paramsMatch')}\nconsole.log(JSON.stringify(paramsMatch({json.dumps(query)}, {json.dumps(card)}, {json.dumps(PARAMS)})));")


def test_a_filter_finds_a_card_by_its_name_or_the_parameters_it_names():
    assert match("mixer") == [] and match("MAIN") == []             # the card's own name, its Group or module: all of it
    assert match("speed") == ["speed"] and match("key") == ["key_level"]
    assert match("mixer cross") == ["crossfade"]                    # every word, on the card or the parameter
    assert match("blur") is None and match("mixer blur") is None
    assert match("luma") == ["key_level"]                           # the heading it stands under


def test_a_parameter_the_source_does_not_take_is_no_match():
    # an NDI camera's Zoom for a source without PTZ: its card stood there with nothing under its name
    def absent(supported, pid="zoom"):
        inst = {"ndi_ptz": {"supported": supported, "params": ["zoom"]}}
        return node(f"{page_code('paramAbsent')}\nconsole.log(JSON.stringify(paramAbsent({json.dumps(inst)}, '{pid}')));")
    assert absent(False) is True and absent(True) is False and absent(False, "fit") is False


page_only = [
    pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless"),
    pytest.mark.skipif(sys.platform != "win32", reason="checked on Windows: on software GL the patch doesn't "
                                                       "reliably reach the page in time")]

BOXES = {"rings": ("Rings", "pattern"), "dots": ("Dots", "pattern"), "mix": ("Main mix", "mixer"), "grade": ("Grade", "color"),
         "out": ("Out", "video_out")}
PATCH = {"format": 3, "instances": [{"id": i, "name": name, "module": module, "position": [220 * (k % 3), 220 * (k // 3)]}
                                    for k, (i, (name, module)) in enumerate(BOXES.items())],
         "wires": [{"from": ["rings", "picture"], "to": ["mix", "a"]}, {"from": ["dots", "picture"], "to": ["mix", "b"]},
                   {"from": ["mix", "picture"], "to": ["grade", "picture"]}, {"from": ["grade", "picture"], "to": ["out", "picture"]}],
         "groups": [{"id": "looks", "name": "Looks", "members": ["grade"], "ports": [], "position": [0, 220],
                     "controls": [{"id": "sat", "name": "Vividness", "param": ["grade", "saturation"]}]}]}

# the cards to be seen, in order: [id, how: "open", "line" (its header alone) or "some" (some of its parameters), those]
CARDS = """[...document.querySelectorAll('#instances > .box.instance')].filter(b => b.getBoundingClientRect().height).map(b => {
  const seen = e => e.getBoundingClientRect().height > 0, rows = [...b.querySelectorAll('.group > .param')].filter(seen);
  return [b.dataset.id, b.classList.contains('some') ? 'some' : b.classList.contains('folded') ? 'line' : 'open',
          b.classList.contains('some') ? rows.map(r => r.querySelector('.label').textContent.trim()) : rows.length > 0]; })"""
MIDDLE = "(e => { const r = e.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })"


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    check_context(330)
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path / "settings"))
    a = App(str(tmp_path / "settings"), (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
            feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
            oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=10, advertise=False)
    a.start()
    try:
        (tmp_path / "boxes.json").write_text(json.dumps(PATCH), encoding="utf-8")
        opened = a.open_patch_file(str(tmp_path / "boxes.json"))
        assert opened["ok"], opened
        yield a
    finally:
        a.stop()
        a.join()


class Pane:
    def __init__(self, page):
        self.page = page

    def shows(self, wanted, rows=None, seconds=8):
        """Wait until the cards seen are `wanted` ({id: how}) and hold `rows` ({id: [what each
        shows]}, those asked about), and return them whole. A card can show before its rows do."""
        end = time.monotonic() + seconds
        while True:
            got = self.page.evaluate(CARDS)
            held = {c[0]: c[2] for c in got}
            if {c[0]: c[1] for c in got} == wanted and all(held[k] == v for k, v in (rows or {}).items()):
                return held
            assert time.monotonic() < end, got
            time.sleep(0.1)

    def click(self, selector):
        at = self.page.evaluate(f"{MIDDLE}(document.querySelector({json.dumps(selector)}))")
        self.page.drag(at, at, steps=1)

    def type(self, text):
        self.click("#paramsFilter")
        for c in text:
            self.page.call("Input.dispatchKeyEvent", type="keyDown", text=c, key=c)
            self.page.call("Input.dispatchKeyEvent", type="keyUp", key=c)

    def press(self, key):
        code = {"Escape": 27, "Enter": 13}[key]
        for kind in ("keyDown", "keyUp"):
            self.page.call("Input.dispatchKeyEvent", type=kind, key=key, code=key, windowsVirtualKeyCode=code)

    @staticmethod
    def until(check, seconds=8):
        end = time.monotonic() + seconds
        while not (got := check()) and time.monotonic() < end:
            time.sleep(0.1)
        return got

    def picked(self, app, box):
        """Wait until the app has `box` (None: none) as its pick: the page shows a pick before."""
        assert self.until(lambda: app.state()["selection"]["instance"] == box), app.state()["selection"]

    def background(self):
        """Click the node graph where no box is."""
        x, y = self.page.evaluate("(r => [r.right - 12, r.bottom - 12])(document.querySelector('#graph svg').getBoundingClientRect())")
        self.page.drag((x, y), (x, y), steps=1)


LINES = {**dict.fromkeys(BOXES, "line"), "looks": "line"}


@pytest.fixture
def pane(app):
    with page_probe.Browser(app.url, gpu=False) as page:
        page_probe.settle(page, len(BOXES))
        time.sleep(0.5)
        yield Pane(page)


class TestThePane:
    pytestmark = page_only

    def test_it_shows_the_box_clicked_in_the_graph_alone_and_a_line_each_with_none(self, app, pane):
        pane.shows(LINES)
        pane.click("#graph .node[data-id=mix]")
        assert pane.shows({"mix": "open"})["mix"]
        pane.click("#graph .node[data-id=dots]")
        pane.shows({"dots": "open"})
        pane.click("#graph .node[data-id=looks]")                   # a Group: its Controls
        pane.shows({"looks": "open"})
        pane.background()
        pane.shows(LINES)
        pane.picked(app, None)
        pane.click("#instances .box[data-id=grade] .title")         # a line clicked: that box
        pane.shows({"grade": "open"})
        pane.picked(app, "grade")
        pane.click("#paramsAll")
        pane.shows(LINES)

    def test_with_none_selected_the_filter_shows_what_it_matches_until_one_is_chosen(self, app, pane):
        pane.click("#graph .node[data-id=mix]")
        pane.shows({"mix": "open"})
        pane.type("satur")                                          # typed over a selected box: it is let go
        pane.shows({"grade": "some"}, {"grade": ["saturation"]})
        pane.picked(app, None)
        pane.press("Escape")
        pane.shows(LINES)
        pane.type("vivid")                                          # a Group's Control, by its own name there
        pane.shows({"looks": "some"}, {"looks": ["Vividness"]})
        pane.press("Escape")
        pane.type("pattern")                                        # a module's name: its boxes, whole
        pane.shows({"rings": "open", "dots": "open"})
        pane.click("#graph .node[data-id=out]")
        pane.shows({"out": "open"})
        pane.click("#paramsAll")                                    # back to what was typed
        pane.shows({"rings": "open", "dots": "open"})
        assert app.edit([{"op": "rename", "id": "dots", "name": "Spots"}])["ok"]      # an edit makes the cards again: still filtered
        pane.shows({"rings": "open", "dots": "open"})
        pane.click("#paramsFilter")
        pane.press("Enter")                                         # the first of them
        pane.shows({"rings": "open"})

    def test_enter_opens_the_match_not_a_pinned_card_and_the_note_counts_pinned_ones(self, app, pane):
        note = "document.querySelector('.params-bar .note').getBoundingClientRect().height > 0"      # Nothing matches
        pane.click("#graph .node[data-id=rings]")
        pane.shows({"rings": "open"})
        pane.click("#instances .box[data-id=rings] .pin")
        pane.type("rings")
        pane.shows({"rings": "open"})
        assert not pane.page.evaluate(note)
        pane.press("Escape")
        pane.type("main")
        pane.shows({"rings": "open", "mix": "open"})
        pane.press("Enter")
        assert pane.until(lambda: app.state()["selection"]["instance"] == "mix")
        pane.click("#paramsAll")
        pane.press("Escape")
        pane.type("nothing like it")
        assert pane.until(lambda: pane.page.evaluate(note))

    def test_a_double_click_on_a_line_renames_it_and_presses_nothing_in_the_card_it_opens(self, app, pane):
        at = pane.page.evaluate(f"{MIDDLE}(document.querySelector('#instances .box[data-id=rings] .title'))")
        # the second click is one of a double-click for 800 ms (viewers.js), and a busy app takes that long to
        # open the card: the page's clock goes ten times slower, so the click is in time however long that is
        pane.page.evaluate("(() => { const now = performance.now.bind(performance), t = now(); performance.now = () => t + (now() - t) / 10; return 1; })()")
        for n in (1, 2):
            for kind in ("mousePressed", "mouseReleased"):
                pane.page.call("Input.dispatchMouseEvent", type=kind, x=at[0], y=at[1], button="left", clickCount=n)
            if n == 1:
                pane.shows({"rings": "open"})
        assert pane.until(lambda: pane.page.evaluate("document.querySelector('#instances .box[data-id=rings] input.rename')?.value") == "Rings")

    def test_what_is_wrong_shows_on_a_line_and_a_quick_click_away_wins(self, app, pane):
        pane.shows(LINES)
        assert pane.page.evaluate("""(e => { e.textContent = 'broken'; const h = e.getBoundingClientRect().height; e.textContent = ''; return h; })
                                     (updaters.mix.err)""") > 0

    def test_picks_count_in_the_order_they_were_clicked_however_busy_the_app(self, app, pane, monkeypatch):
        # a box's pick waits for the app, no box's doesn't: sent side by side, the last click lost
        choose = app.choose_preview
        monkeypatch.setattr(app, "choose_preview", lambda *a, **k: (time.sleep(0.5 if a[0] == "mix" else 0), choose(*a, **k))[1])
        for last, then in ((None, LINES), ("dots", {"dots": "open"})):
            n = app.state()["selection"]["n"]
            pane.click("#graph .node[data-id=mix]")
            if last is None:
                pane.page.evaluate("dropSelection(); 1")    # what a click on the background does
            else:
                pane.click("#graph .node[data-id=dots]")
            assert pane.until(lambda: app.state()["selection"]["n"] >= n + 2), app.state()["selection"]
            assert app.state()["selection"]["instance"] == last
            pane.shows(then)

    def test_one_box_left_by_a_shift_click_or_a_paste_is_the_one_shown(self, app, pane):
        x, y = pane.page.evaluate(f"{MIDDLE}(document.querySelector('#graph .node[data-id=dots]'))")
        for kind in ("mousePressed", "mouseReleased"):
            pane.page.call("Input.dispatchMouseEvent", type=kind, x=x, y=y, button="left", clickCount=1, modifiers=8)
        pane.shows({"dots": "open"})
        pane.page.evaluate("document.querySelector('#graph svg').parentNode.focus(); 1")
        for kind in ("keyDown", "keyUp"):                           # Ctrl+D: the copy, not the box it was made of
            pane.page.call("Input.dispatchKeyEvent", type=kind, key="d", code="KeyD", windowsVirtualKeyCode=68, modifiers=2)
        assert pane.until(lambda: app.state()["selection"]["instance"] not in (None, "dots")), app.state()["selection"]
        pane.shows({app.state()["selection"]["instance"]: "open"})

    def test_a_drag_round_one_box_shows_it_and_a_drag_round_none_lets_go(self, app, pane):
        x0, y0, x1, y1 = pane.page.evaluate("(r => [r.left, r.top, r.right, r.bottom])(document.querySelector('#graph .node[data-id=dots] .frame').getBoundingClientRect())")
        pane.picked(app, None)
        pane.page.drag((x0 - 6, y1 + 8), (x0 + 12, y1 - 8))          # over its lower left corner
        pane.shows({"dots": "open"})
        pane.page.drag((x0 - 6, y1 + 8), (x0 - 20, y1 + 24))         # over nothing
        pane.shows(LINES)

    def test_a_pinned_card_stays_and_a_removed_box_leaves_the_list(self, app, pane):
        pane.click("#graph .node[data-id=rings]")
        pane.shows({"rings": "open"})
        pane.click("#instances .box[data-id=rings] .pin")
        pane.click("#graph .node[data-id=mix]")
        pane.shows({"rings": "open", "mix": "open"})
        assert app.edit([{"op": "remove_instance", "id": "mix"}])["ok"]
        pane.shows({**{k: v for k, v in LINES.items() if k != "mix"}, "rings": "open"})
