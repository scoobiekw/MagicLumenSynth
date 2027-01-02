"""Adding an output from the Outputs window (#975, new_output.py): a Viewport Out wired to the picture
shown, at its screen's resolution, 1:1 on the next free place of the canvas, as one edit and one Undo;
removing one and undoing it; and the lines of the Outputs that send the whole picture
(projector_list.others). Through the app, with stand-ins for GLFW and the senders: nothing opens or sends."""
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import page_probe  # noqa: E402
from lumensynth import mapping as mapping_module  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.new_output import filling  # noqa: E402
from lumensynth.new_output import free_place  # noqa: E402
from test_lumensynth_projector_list import LEFT  # noqa: E402
from test_lumensynth_projector_list import Page  # noqa: E402
from test_lumensynth_projector_list import app  # noqa: E402, F401
from test_lumensynth_projector_list import at  # noqa: E402
from test_lumensynth_projector_list import box  # noqa: E402
from test_lumensynth_projector_list import load  # noqa: E402
from test_lumensynth_projector_list import mapping  # noqa: E402
from test_lumensynth_projector_list import needs_browser  # noqa: E402
from test_lumensynth_projector_list import open_on  # noqa: E402
from test_lumensynth_projector_list import params  # noqa: E402
from test_lumensynth_projector_list import until  # noqa: E402
from test_lumensynth_projector_list import wire  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401

STRIPES = ["pattern1", "picture"]


# ---------------------------------------------------------------- the next free place
@pytest.mark.parametrize("canvas, size, taken, place", [
    ((6000, 1200), (1920, 1080), [], [0, 0]),
    ((6000, 1200), (1920, 1080), [(0, 0, 1920, 1080)], [1920, 0]),                          # beside it
    ((6000, 1200), (1920, 1080), [(1920, 0, 3840, 1080)], [0, 0]),                          # a gap is filled first
    ((6000, 1200), (1920, 1080), [(100, 0, 2020, 1080)], [2020, 0]),                        # one too narrow isn't
    ((1920, 2160), (1920, 1080), [(0, 0, 1920, 1080)], [0, 1080]),                          # below, with no room beside
    ((3840, 2160), (1920, 1080), [(0, 0, 1920, 1080), (1920, 0, 3840, 1080)], [0, 1080]),
    ((3840, 1080), (1920, 1080), [(0, 0, 1920.4, 1080), (1920, 0, 3840, 1080)], None),      # full
    ((3840, 1080), (1920, 1080), [(0, 0, 1919.9999, 1080)], [1920, 0]),                     # whole pixels
    ((1920, 1080), (3840, 2160), [], None)])                                                # larger than the canvas
def test_the_next_free_place_is_the_first_from_the_top_left_that_overlaps_none(canvas, size, taken, place):
    assert free_place(canvas, size, taken) == place


@pytest.mark.parametrize("canvas, size, x, y, w, h", [
    ((1280, 720), (1280, 800), 64, 0, 1152, 720),               # a 16:10 projector: the sides are cut, not barred
    ((1280, 720), (3840, 600), 0, 260, 1280, 200),              # a strip: the top and bottom
    ((1280, 720), (3840, 2160), 0, 0, 1280, 720),               # the canvas's own shape: all of it
    ((1280, 720), (1366, 768), 0, 0, 1280, 720),                # and one within a pixel of it
    ((1080, 1920), (1920, 1080), 0, 656, 1080, 608), ((4, 4), (16000, 10), 0, 1, 4, 1)])
def test_an_output_larger_than_the_canvas_is_filled_from_the_middle_of_it_in_its_own_shape(canvas, size, x, y, w, h):
    corners = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    assert filling(canvas, size) == [pytest.approx([px / canvas[0], py / canvas[1]]) for px, py in corners]


# ---------------------------------------------------------------- adding one
def wide(*instances, wires=(), canvas=(6000, 1200)):
    return {"format": 3, "canvas": list(canvas), "instances": [box("pattern1", "Stripes", "pattern"), *instances], "wires": list(wires)}


def add(app, over, screen=None, picture=STRIPES):  # noqa: F811
    r = app.add_output({"picture": picture, "over": over, "screen": screen})
    assert r["ok"], r
    return r["id"]


def unlocked(app, iid):  # noqa: F811
    """Editing unlocked by hand, once the output `iid` is on air (one that sends or shows locks it)."""
    until(app, lambda _: iid in app.host.shown_outputs(), f"{iid} on air")
    app.host.lock_edits(False)


def viewport(app, iid):  # noqa: F811
    """(its surface's pixels or None, its corners top left and bottom right in canvas px)."""
    s = app.host.mapping(iid)["mapping"]["surfaces"][0]
    w, h = app.host.size
    (x0, y0), _, (x1, y1), _ = s["from"]
    return s.get("pixels"), pytest.approx([x0 * w, y0 * h, x1 * w, y1 * h], abs=0.01)


def wires(app):  # noqa: F811
    return [(tuple(w["from"]), tuple(w["to"])) for w in app.host.patch()["wires"]]


def test_one_for_a_screen_opens_there_at_its_resolution_1_to_1_wired_and_beside_the_last(app):  # noqa: F811
    load(app, wide())
    first = add(app, "screen", at(LEFT))
    until(app, lambda got: got[first]["on"] and got[first]["screen"] == 2, "on screen 2")
    until(app, lambda got: open_on(app).get(first) == "EPSON", "its window there")
    now = params(app, first)
    assert (now["width"], now["height"], now["send_over"]) == (1920, 1200, "nothing")
    assert app.host.mapping(first)["mapping"]["fit"] is False
    assert viewport(app, first) == ([0, 0], [0, 0, 1920, 1200])
    assert (tuple(STRIPES), (first, "picture1")) in wires(app)


@pytest.mark.parametrize("over", ["ndi", "omt", "host"])
def test_one_for_a_feed_sends_over_it_under_a_name_of_its_own(app, over):  # noqa: F811
    load(app, wide())
    one = add(app, over)
    if over != "host":                          # Spout and Syphon send whether or not anyone receives
        unlocked(app, one)
    two = add(app, over)
    names = [params(app, i)["sender"] for i in (one, two)]
    assert names[0] != names[1] and names[1].endswith(" 2")
    assert [params(app, i)["send_over"] for i in (one, two)] == [over, over]
    assert [viewport(app, i)[0] for i in (one, two)] == [[0, 0], [1920, 0]]
    got = until(app, lambda got: got[two]["feed"], "the second's feed")
    assert got[one]["kind"] == "none" and got[one]["on"] and got[two]["on"]


def test_the_place_is_free_of_the_viewports_on_the_same_picture_only(app):  # noqa: F811
    load(app, wide(box("pattern2", "Other", "pattern"), mapping("map1", "Elsewhere"),
                   wires=[wire("pattern2", "picture", "map1", "picture1")]))
    assert viewport(app, add(app, "ndi"))[0] == [0, 0]


def test_one_larger_than_the_canvas_or_with_no_room_left(app):  # noqa: F811
    load(app, wide(canvas=(1280, 720)))
    larger = add(app, "screen", at(LEFT))                           # 1920 × 1200: 1:1 would show black round it
    assert viewport(app, larger) == (None, [64, 0, 1216, 720])      # its shape: nothing stretched, the sides cut
    unlocked(app, larger)
    feed = add(app, "ndi")                                          # a feed has no size of its own: the canvas's
    assert (params(app, feed)["width"], params(app, feed)["height"]) == (1280, 720)
    assert viewport(app, feed) == ([0, 0], [0, 0, 1280, 720])       # no free place: over the other


def test_adding_is_one_undo_and_refused_while_editing_is_locked(app):  # noqa: F811
    load(app, wide())
    before = app.host.patch()
    iid = add(app, "host")
    app.on_frame_thread(app.host.undo)
    assert iid not in app.host.graph.instances and wires(app) == []
    assert [i["id"] for i in app.host.patch()["instances"]] == [i["id"] for i in before["instances"]]

    load(app, wide(mapping("map1", "Live", {**at(LEFT), "window": True}), wires=[wire("pattern1", "picture", "map1", "picture1")]))
    until(app, lambda _: app.host.edit_lock()["locked"], "editing locked")
    r = app.add_output({"picture": STRIPES, "over": "ndi"})
    assert not r["ok"] and "locked" in r["error"].lower(), r
    assert len(app.host.graph.instances) == 2


@pytest.mark.parametrize("asked, words", [
    ({"picture": STRIPES, "over": "carrier pigeon"}, "carrier pigeon"), ({"picture": ["gone", "picture"], "over": "ndi"}, "gone"),
    ({"picture": None, "over": "ndi"}, "picture"), ({"picture": STRIPES, "over": "screen", "screen": {"width": "wide"}}, "screen")])
def test_what_cant_be_added_says_why_and_changes_nothing(app, asked, words):  # noqa: F811
    load(app, wide())
    r = app.add_output(asked)
    assert not r["ok"] and words in r["error"], r
    assert list(app.host.graph.instances) == ["pattern1"]


# ---------------------------------------------------------------- removing one
def test_a_removed_output_comes_back_with_its_calibration_and_its_screen(app):  # noqa: F811
    corners = [[0.1, 0.0], [1.0, 0.1], [0.9, 1.0], [0.0, 0.9]]
    held = {"surfaces": [{"id": "surface1", "to": corners}], "screen": {**at(LEFT), "window": False}}
    load(app, wide(box("map1", "Left", "mapping", mapping=held), wires=[wire("pattern1", "picture", "map1", "picture1")]))
    kept = app.host.mapping("map1")["mapping"]
    assert app.edit([{"op": "remove_instance", "id": "map1"}])["ok"]
    until(app, lambda got: "map1" not in got, "gone from the list")
    app.on_frame_thread(app.host.undo)
    assert app.host.mapping("map1")["mapping"] == kept
    assert mapping_module.normalize(kept)["surfaces"][0]["to"] == corners
    assert until(app, lambda got: "map1" in got, "back in the list")["map1"]["screen"] == 2


def test_removing_is_refused_while_editing_is_locked(app):  # noqa: F811
    load(app, wide(mapping("map1", "Live", {**at(LEFT), "window": True}), wires=[wire("pattern1", "picture", "map1", "picture1")]))
    until(app, lambda _: app.host.edit_lock()["locked"], "editing locked")
    r = app.edit([{"op": "remove_instance", "id": "map1"}])
    assert not r["ok"] and "locked" in r["error"].lower(), r
    with pytest.raises(ManifestError):
        app.host.check_unlocked()


# ---------------------------------------------------------------- the Outputs that send the whole picture
def others(app):  # noqa: F811
    return {o["id"]: o for o in app.state()["other_outputs"]}


def test_every_other_output_has_a_line_that_says_where_it_sends(app):  # noqa: F811
    load(app, wide(box("video1", "Main", "video_out", params={"sender": "Show"}), box("ndi1", "Stream", "ndi_out", params={"sender": "Cam feed"}),
                   box("omt1", "Relay", "omt_out", params={"sender": "Relay"}), box("full1", "Wall", "fullscreen_out", params={"display": "EPSON"}),
                   box("full2", "Spare", "fullscreen_out", params={"on": False}), mapping("map1", "Left"),
                   wires=[wire("pattern1", "picture", i, "picture") for i in ("video1", "ndi1", "omt1", "full1")]))
    got = others(app)
    assert list(got) == ["video1", "ndi1", "omt1", "full1", "full2"]           # patch order, no Viewport Out
    assert [o["name"] for o in got.values()] == ["Main", "Stream", "Relay", "Wall", "Spare"]
    system = app.host.sends.system.capitalize()
    assert [o["to"] for o in got.values()] == [f"{system}: Show", "NDI: Cam feed", "OMT: Relay", "Full Screen: EPSON", "Full Screen: no display chosen"]
    assert [o["on"] for o in got.values()] == [None, None, None, True, False]   # only a Full Screen has an On
    app.host.apply_control_message("/lumensynth/full1/on", [0])
    assert others(app)["full1"]["on"] is False


# ---------------------------------------------------------------- the Outputs window
class Window(Page):
    """The Outputs window's list with what #975 adds to it."""

    def __init__(self, app, browser, boxes):  # noqa: F811
        super().__init__(browser, boxes)
        self.app = app
        self.js("mappingPane.setFull(true)")            # View > Outputs, there in a patch with none too
        self.wait("!!document.querySelector('#mapping .proj-add')?.offsetParent", "the Outputs window")

    def wait(self, expression, what, seconds=20):
        end = time.monotonic() + seconds
        while not (got := self.js(expression)):
            assert time.monotonic() < end, f"never {what}: {self.list()}"
            time.sleep(0.05)
        return got

    def list(self):
        return self.js("""(() => {
          const text = (li, s) => { const e = li.querySelector(s); return e && (e.tagName === 'SELECT' ? (e.options[e.selectedIndex] || {}).textContent : e.textContent); };
          const all = [...document.querySelectorAll('#mapping .proj-list > li')], add = document.querySelector('#mapping .proj-add');
          return {rows: all.map(li => ({id: li.dataset.id, name: text(li, '.proj-name'), picture: text(li, '.proj-picture'), to: text(li, '.proj-to'),
                    on: li.querySelector('.proj-on input') && li.querySelector('.proj-on input').checked, note: text(li, '.proj-note'),
                    held: li.querySelector('.proj-remove').disabled, tools: li.querySelectorAll('.proj-tools button:not(.proj-remove)').length})),
                  add: [...add.options].map(o => o.textContent), addable: !add.disabled,
                  state: document.querySelector('#mapping .proj-state').hidden ? '' : document.querySelector('#mapping .proj-state span').textContent};
        })()""")

    def row(self, iid):
        return next((r for r in self.list()["rows"] if r["id"] == iid), None)

    def pick(self, selector, text):
        assert self.js(f"""(() => {{ const s = document.querySelector({selector!r}), o = [...s.options].find(o => o.textContent.startsWith({text!r}));
          if (!o || s.disabled) return false; s.value = o.value; s.onchange(); return true; }})()"""), (selector, text, self.list())

    def to_screen(self, iid, n):
        self.wait(f"""(() => {{ const s = document.querySelector('#mapping .proj-list > li[data-id="{iid}"] > select');
          if (!s || s.disabled || ![...s.options].some(o => o.value === '{n}')) return false; s.value = '{n}'; s.onchange(); return true; }})()""",
                  f"screen {n} chosen for {iid}")

    def click(self, iid, what):
        self.js(f"""document.querySelector('#mapping .proj-list > li[data-id="{iid}"] {what}').click()""")


@needs_browser
def test_the_window_adds_outputs_changes_their_picture_and_removes_them(app):  # noqa: F811
    load(app, wide(box("pattern2", "Dots", "pattern")))
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Window(app, b, 2)
        page.wait("document.querySelectorAll('#mapping .proj-add option').length > 1", "the places")
        system = app.host.sends.system.capitalize()
        assert page.list()["add"] == ["+ Add output", "On screen 1: 1920 × 1080, MagicLumenSynth is on it, Built-in Display", "On screen 2: 1920 × 1200, EPSON",
                                      "On screen 3: 1920 × 1200, EPSON 2", "In a window", f"Over {system}", "Over NDI", "Over OMT"]
        page.pick("#mapping .proj-add", f"Over {system}")
        first = until(app, lambda got: len(got) == 1 and got, "the first output").popitem()[0]
        page.wait(f"mappingReport().mapping === '{first}'", "it picked")
        page.wait(f"!!document.querySelector('#mapping li[data-id=\"{first}\"] .proj-picture')?.value", "its row, with its picture")      # picked before its row is drawn
        assert page.row(first)["picture"] == "Stripes"                      # none shown yet: the patch's first
        page.wait("!document.querySelector('#mapping .wiz-steps')?.offsetParent", "the guide shut: a feed needs no screen")

        page.pick(f'#mapping li[data-id="{first}"] .proj-picture', "Dots")
        until(app, lambda _: (("pattern2", "picture"), (first, "picture1")) in wires(app), "its other picture")
        page.wait("/: Dots[.,]/.test(document.querySelector('#mapping .map-what').textContent)", "the pane says so")   # it has heard; the row's menu says so at once
        page.wait(f"document.querySelector('#mapping li[data-id=\"{first}\"] .proj-picture').value === '[\"pattern2\",\"picture\"]'", "the row says so")

        page.pick("#mapping .proj-add", "On screen 2")                       # of the picture shown now, beside the first
        second = next(iter(set(until(app, lambda got: len(got) == 2 and got, "the second output")) - {first}))
        assert (("pattern2", "picture"), (second, "picture1")) in wires(app) and viewport(app, second)[0] == [1920, 0]

        until(app, lambda _: app.host.edit_lock()["locked"], "editing locked")       # it is on a screen now
        page.wait("document.querySelector('#mapping .proj-add').disabled", "adding held")
        shown = page.list()
        assert all(r["held"] for r in shown["rows"]) and shown["state"].startswith("Editing is locked while Viewport Out 2 is on air")
        page.js("document.querySelector('#mapping .proj-state button').click()")
        page.wait("!document.querySelector('#mapping .proj-add').disabled", "unlocked")
        assert page.list()["state"] == ""

        page.click(second, ".proj-remove")
        until(app, lambda got: list(got) == [first], "the second removed")
        page.wait("document.querySelectorAll('#mapping .proj-list > li').length === 1", "its row gone")


@needs_browser
def test_a_row_drawn_before_its_output_is_known_has_all_its_controls(app):  # noqa: F811
    """A poll can bring a new output's line before its instance: its row isn't a Combine's for that."""
    load(app, wide(mapping("map1", "Left", send_over="nothing"), box("combine1", "Splitter", "combine")))
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Window(app, b, 3)
        page.wait("document.querySelectorAll('#mapping .proj-list > li').length === 2", "the rows")
        got = page.js("""(() => {
          const now = STATE, late = id => ({...now.projectors.find(l => l.id === id), id: 'late_' + id});
          projectorList.update({...now, projectors: [...now.projectors, late('map1'), late('combine1')]});
          const has = ['late_map1', 'late_combine1'].map(id => document.querySelector(`#mapping li[data-id="${id}"]`))
            .map(li => [li.querySelectorAll('.proj-tools button').length, !!li.querySelector('.proj-picture')]);
          projectorList.update(now);
          return has;
        })()""")
        assert got == [[5, True], [0, False]]


@needs_browser
def test_the_guide_stays_shut_for_an_output_the_page_hears_of_late(app):  # noqa: F811
    """One added for a feed needs no screen; a poll sent before it was added may still come after the answer."""
    load(app, wide(mapping("map1", "Left", send_over="nothing")))
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Window(app, b, 2)
        page.wait("!!document.querySelector('#mapping .wiz-steps')?.offsetParent", "the guide, for one with no screen")
        got = page.js("""(() => {
          const now = STATE, before = {...now, instances: now.instances.filter(i => i.id !== 'map1')}, mine = now.instances.find(i => i.id === 'map1');
          const open = () => !!document.querySelector('#mapping .wiz-steps')?.offsetParent;
          mapWizard.update(before, null);
          mapWizard.shut('map1');
          mapWizard.update(before, null);               // the late poll
          mapWizard.update(now, mine);
          const late = open();
          mapWizard.update(before, null);               // removed: its id goes to the next one added, which has its guide
          mapWizard.update(now, mine);
          return [late, open()];
        })()""")
        assert got == [False, True]


SCREEN_SIZE = "[...document.querySelectorAll('#mapping .viewport button.screen')].filter(e => !e.hidden && !e.disabled).map(e => e.textContent)[0]"


@needs_browser
def test_a_screen_gives_an_output_its_size_and_the_viewport_its_shape(app):  # noqa: F811
    """On a canvas of another shape than the screen: no black bars, and nothing stretched."""
    def size(iid):
        return params(app, iid)["width"], params(app, iid)["height"]

    warped = {"surfaces": [{"id": "surface1", "to": [[0.1, 0], [1, 0], [1, 1], [0, 1]]}], "fit": True}
    load(app, wide(mapping("map1", "New", send_over="nothing"), box("map2", "Set", "mapping", params={"send_over": "nothing", "width": 1280, "height": 720}),
                   box("map3", "Fitted", "mapping", params={"send_over": "nothing"}, mapping=warped),
                   wires=[wire("pattern1", "picture", i, "picture1") for i in ("map1", "map2", "map3")], canvas=(1280, 720)))
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Window(app, b, 4)
        page.wait("document.querySelectorAll('#mapping .proj-list > li').length === 3", "the rows")
        page.to_screen("map1", 2)
        until(app, lambda _: open_on(app).get("map1") == "EPSON" and size("map1") == (1920, 1200), "the screen's size, on it")
        until(app, lambda _: viewport(app, "map1") == (None, [64, 0, 1216, 720]), "its shape")

        page.to_screen("map2", 3)            # it has a size of its own: kept, with a button to change it
        until(app, lambda _: open_on(app).get("map2") == "EPSON 2", "on screen 3")
        page.js("mappingList.select('map2', null, false)")
        assert page.wait(SCREEN_SIZE, "the button") == "Use the screen's size (1920 × 1200)"
        assert size("map2") == (1280, 720) and viewport(app, "map2") == (None, [0, 0, 1280, 720])
        assert app.edit([{"op": "lock", "id": "map2", "locked": True}])["ok"]          # its padlock holds the viewport, so the size too
        page.wait(f"!({SCREEN_SIZE})", "the padlock seen")      # or it could grey the button after the wait below, and the press do nothing
        page.js("projectorList.takeSize('map2', [1920, 1200])")
        assert size("map2") == (1280, 720) and viewport(app, "map2") == (None, [0, 0, 1280, 720])
        assert app.edit([{"op": "lock", "id": "map2", "locked": False}])["ok"]
        page.wait(SCREEN_SIZE, "the button again")
        page.js("document.querySelector('#mapping .viewport button.screen').click()")
        until(app, lambda _: size("map2") == (1920, 1200) and viewport(app, "map2") == (None, [64, 0, 1216, 720]), "its size and shape")
        page.wait(f"!({SCREEN_SIZE})", "nothing more to take")

        page.js("mappingList.select('map3', null, false)")                          # corners set at the size it has: a screen changes neither
        page.to_screen("map3", 2)
        until(app, lambda _: open_on(app).get("map3") == "EPSON", "on screen 2 too")
        assert "width" not in next(i for i in app.host.patch()["instances"] if i["id"] == "map3")["params"]
        assert viewport(app, "map3") == (None, [0, 0, 1280, 720])


@needs_browser
def test_the_padlock_holds_an_outputs_picture_and_removal_and_a_refusal_is_said(app):  # noqa: F811
    load(app, wide(mapping("map1", "Left", send_over="nothing", locked=True), wires=[wire("pattern1", "picture", "map1", "picture1")]))
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Window(app, b, 2)
        page.wait("document.querySelectorAll('#mapping .proj-list > li').length === 1", "its row")
        assert page.row("map1")["held"] and page.js("document.querySelector('#mapping .proj-picture').disabled")
        page.js("document.querySelector('#mapping .proj-lock').click()")
        page.wait("!document.querySelector('#mapping .proj-remove').disabled", "the padlock open")

    load(app, {**wide(), "instances": []})
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Window(app, b, 0)
        page.pick("#mapping .proj-add", "Over NDI")
        page.wait("!document.querySelector('#mapping .proj-state').hidden", "why not")
        assert page.list()["state"] == "There is no picture to show yet: add a source in the node graph first"


@needs_browser
def test_the_outputs_that_send_the_whole_picture_have_rows_after_the_others(app):  # noqa: F811
    load(app, wide(box("video1", "Main", "video_out", params={"sender": "Show"}), box("full1", "Wall", "fullscreen_out", params={"on": False, "display": "EPSON"}),
                   mapping("map1", "Left", send_over="nothing"), box("combine1", "Splitter", "combine"),
                   wires=[wire("pattern1", "picture", "video1", "picture"), wire("video1", "picture", "full1", "picture")]))
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Window(app, b, 5)
        page.wait("document.querySelectorAll('#mapping .proj-list > li').length === 4", "the rows")
        rows = {r["id"]: r for r in page.list()["rows"]}
        assert list(rows) == ["map1", "combine1", "video1", "full1"]
        assert rows["video1"]["on"] is None and rows["video1"]["to"].endswith(": Show") and rows["video1"]["picture"] == "Stripes"
        assert rows["full1"]["on"] is False and rows["full1"]["to"] == "Full Screen: EPSON" and rows["full1"]["picture"] == "Main's picture"
        assert rows["map1"]["picture"] == "No picture: choose one" and rows["combine1"]["picture"] is None
        assert rows["map1"]["tools"] == 5 and rows["combine1"]["tools"] == 0     # a Combine has no viewport to solo or lock
        page.click("full1", ".proj-on input")
        until(app, lambda _: params(app, "full1")["on"], "Full Screen on")
        page.wait("document.querySelector('#mapping li[data-id=\"full1\"] .proj-on input').checked", "its row says so")
        page.click("video1", ".proj-name")
        page.wait("STATE.selection && STATE.selection.instance === 'video1'", "it picked in the node graph")


@needs_browser
def test_two_new_outputs_names_can_be_told_apart_and_nothing_runs_over_a_rows_edge(app):  # noqa: F811
    load(app, wide(mapping("map1", "Viewport Out 1"), mapping("map2", "Viewport Out 12"), box("video1", "Main", "video_out"),
                   wires=[wire("pattern1", "picture", i, "picture1") for i in ("map1", "map2")]))
    with page_probe.Browser(app.url, gpu=False, size=(1500, 950)) as b:
        page = Window(app, b, 4)
        page.wait("document.querySelectorAll('#mapping .proj-list > li').length === 3", "the rows")
        for font in ("", "Verdana, DejaVu Sans"):           # this computer's own, and one as wide as Linux's
            page.js(f"document.body.style.fontFamily = '{font}'")
            cut = page.js("[...document.querySelectorAll('#mapping .proj-name')].filter(e => e.scrollWidth > e.clientWidth).map(e => e.textContent)")
            assert cut == [], font
        over = page.js("""[...document.querySelectorAll('#mapping .proj-list > li')].flatMap(li => {
          const edge = li.getBoundingClientRect().right;
          return [...li.querySelectorAll('button, select, label')].filter(e => e.offsetParent && e.getBoundingClientRect().right > edge)
                 .map(e => `${li.dataset.id} ${e.className}`); })""")
        assert over == []
