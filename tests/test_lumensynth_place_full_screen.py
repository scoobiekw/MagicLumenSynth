"""Place on canvas: a Full Screen, which shows the whole picture, made a Viewport Out on the same display
in its place (new_output.place_edits), so that what it shows can be placed; and Identify, which names the
outputs on each screen (projector_list.named_on). Through the app, with stand-ins for GLFW and the
senders: nothing opens or sends."""
import os
import sys

import numpy as np
import pytest

pytest.importorskip("moderngl")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))

import page_probe  # noqa: E402
from lumensynth import testcard  # noqa: E402
from test_lumensynth_add_output import Window  # noqa: E402
from test_lumensynth_add_output import unlocked  # noqa: E402
from test_lumensynth_add_output import viewport  # noqa: E402
from test_lumensynth_add_output import wide  # noqa: E402
from test_lumensynth_add_output import wires  # noqa: E402
from test_lumensynth_projector_list import LEFT  # noqa: E402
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


def wall(canvas=(1280, 720), extra=(), more=(), **given):
    """A patch whose picture goes to one Full Screen, "Wall", on the 1920 x 1200 EPSON."""
    return wide(box("full1", "Wall", "fullscreen_out", params={"display": "EPSON", **given}, position=[300.0, 40.0]), *extra,
                wires=[wire("pattern1", "picture", "full1", "picture"), *more], canvas=canvas)


def place(app, iid="full1"):  # noqa: F811
    until(app, lambda _: app.host.sends.projectors.monitors, "the screens listed")
    if app.host.edit_lock()["locked"]:
        app.host.lock_edits(False)
    r = app.place_full_screen(iid)
    assert r["ok"], r
    return r["id"]


def test_a_full_screen_becomes_a_viewport_out_that_fills_the_same_display(app):  # noqa: F811
    load(app, wall())
    unlocked(app, "full1")
    new = place(app)
    now = params(app, new)
    assert (now["width"], now["height"], now["send_over"]) == (1920, 1200, "nothing")
    assert viewport(app, new) == (None, [64, 0, 1216, 720])         # a 16:10 display: the sides are cut, no bars
    until(app, lambda _: open_on(app) == {new: "EPSON"}, "its window there")
    assert list(app.host.graph.instances) == ["pattern1", new] and wires(app) == [(("pattern1", "picture"), (new, "picture1"))]
    made = app.host.patch()["instances"][-1]
    assert made["name"] == "Wall" and made["position"] == [300.0, 40.0]
    until(app, lambda _: "full1" not in app.host.sends.screens.statuses(), "its own window let go")


@pytest.mark.parametrize("given, canvas, seen", [
    ({"scaling": "fill"}, (1280, 720), (None, [64, 0, 1216, 720])),
    ({"scaling": "stretch"}, (1280, 720), (None, [0, 0, 1280, 720])),               # as it was: all of it
    ({"scaling": "one_to_one"}, (1280, 720), ([-320, -240], [-320, -240, 1600, 960])),
    ({"scaling": "one_to_one"}, (2880, 1620), ([480, 210], [480, 210, 2400, 1410])),
    ({}, (2880, 1800), (None, [0, 0, 2880, 1800]))])                                # the display's own shape
def test_its_scaling_is_kept_where_it_says_what_is_shown(app, given, canvas, seen):  # noqa: F811
    load(app, wall(canvas, **given))
    unlocked(app, "full1")
    assert viewport(app, place(app)) == seen


def test_one_that_is_off_stays_off_and_one_on_no_display_opens_nothing(app):  # noqa: F811
    load(app, wall(on=False))
    new = place(app)
    line = until(app, lambda got: new in got, "its line")[new]
    assert (line["screen"], line["on"], line["window"]) == (2, False, False) and open_on(app) == {}

    load(app, wall(display="none"))
    new = place(app)
    assert "screen" not in app.host.mapping(new)["mapping"]
    assert app.state()["instances"][-1]["mapping"]["size"] == [1280, 720] and viewport(app, new) == (None, [0, 0, 1280, 720])

    load(app, wall(display="Beamer"))                               # not plugged in: nothing opens on the desktop
    new = place(app)
    line = until(app, lambda got: new in got, "its line")[new]
    assert "Beamer" in line["missing"] and not line["window"] and open_on(app) == {}


def test_what_was_wired_on_and_its_group_and_highlights_are_kept(app):  # noqa: F811
    doc = wall(extra=[box("video1", "Main", "video_out", params={"sender": "Show"})], more=[wire("full1", "picture", "video1", "picture")],
               highlights="roll_off")
    doc["groups"] = [{"id": "group1", "name": "Outputs", "members": ["full1", "video1"]}]
    load(app, doc)
    unlocked(app, "full1")
    new = place(app)
    assert set(wires(app)) == {(("pattern1", "picture"), (new, "picture1")), (("pattern1", "picture"), ("video1", "picture"))}
    assert set(app.host.patch()["groups"][0]["members"]) == {new, "video1"}
    assert params(app, new)["highlights"] == "roll_off"


def test_it_is_one_undo_and_refused_while_editing_is_locked(app):  # noqa: F811
    load(app, wall())
    until(app, lambda _: app.host.edit_lock()["locked"], "editing locked")
    r = app.place_full_screen("full1")
    assert not r["ok"] and "locked" in r["error"].lower(), r
    before = app.host.patch()
    place(app)
    app.on_frame_thread(app.host.undo)
    after = app.host.patch()
    assert (after["instances"], after["wires"]) == (before["instances"], before["wires"])


@pytest.mark.parametrize("iid", ["pattern1", "nobody", None])
def test_only_a_full_screen_can_be_placed(app, iid):  # noqa: F811
    load(app, wall(on=False))
    r = app.place_full_screen(iid)
    assert not r["ok"] and "Full Screen" in r["error"], r
    assert list(app.host.graph.instances) == ["pattern1", "full1"]


@pytest.mark.parametrize("through", [False, True])
def test_one_that_shows_a_viewport_outs_picture_is_placed_there(app, through):  # noqa: F811
    doc = wall(on=False, extra=[mapping("map1", "Left"), box("video1", "Main", "video_out", params={"sender": "Show"})])
    doc["wires"] = [wire("pattern1", "picture", "map1", "picture1"), wire("map1", "picture", "video1", "picture"),
                    wire("video1" if through else "map1", "picture", "full1", "picture")]
    load(app, doc)
    assert {o["id"]: o["placed"] for o in app.state()["other_outputs"]} == {"full1": "Left", "video1": None}
    r = app.place_full_screen("full1")
    assert not r["ok"] and "Wall shows Left's picture" in r["error"], r
    assert "full1" in app.host.graph.instances


# ---------------------------------------------------------------- Identify
def test_identify_names_the_outputs_on_each_screen(app):  # noqa: F811
    load(app, wall(extra=[mapping("map1", "Left", {**at(LEFT), "window": False}), box("full2", "Spare", "fullscreen_out", params={"display": "EPSON 2", "on": False}),
                          box("full3", "Nowhere", "fullscreen_out")]))
    backend = app.host.sends.projectors.backend
    until(app, lambda _: app.host.sends.screens.statuses().get("full1", {}).get("showing"), "the Full Screen showing")
    until(app, lambda got: got["map1"]["screen"] == 2, "the Viewport Out's screen")
    app.host.identify_screens()
    until(app, lambda _: len([w for w in backend.windows if w.number]) == 3, "the numbers")
    assert {w.number: w.names for w in backend.windows if w.number} == {1: [], 2: ["Left (off)", "Wall"], 3: ["Spare (off)"]}


@pytest.mark.parametrize("size", [(360, 360), (720, 360), (64, 64), (480, 240)])
@pytest.mark.parametrize("names", [[], ["Old projector"], ["A name so long that it can't be shown at its full size on any screen", "Two", "Three", "Four"]])
def test_a_screens_number_and_names_fit_their_window(size, names):
    img = testcard.screen_label(size, 12, names).astype(int)
    assert img.shape == (size[1], size[0], 3)
    lit = np.abs(img - np.array(testcard.NUMBER_GROUND)).max(axis=2) > 40
    assert lit.any() and not lit[0].any() and not lit[-1].any() and not lit[:, 0].any() and not lit[:, -1].any()
    under = lit[int(0.6 * size[1]):].any()
    assert under if names else lit[:, :].any()


def test_a_line_break_in_a_name_is_shown_as_a_space():
    one, other = (testcard.screen_label((720, 360), 2, [name]) for name in ("Left\nwall", "Left wall"))
    assert (one == other).all()


# ---------------------------------------------------------------- the Outputs window
@needs_browser
def test_a_full_screens_row_places_it_on_the_canvas(app):  # noqa: F811
    load(app, wall(on=False, extra=[box("video1", "Main", "video_out", params={"sender": "Show"})]))
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Window(app, b, 3)
        page.wait("document.querySelectorAll('#mapping .proj-list > li').length === 2", "the rows")
        assert page.js("[...document.querySelectorAll('#mapping .proj-place')].map(b => b.closest('li').dataset.id)") == ["full1"]     # Video Out has no screen
        page.click("full1", ".proj-place")
        new = until(app, lambda got: got, "the Viewport Out").popitem()[0]
        page.wait(f"mappingReport().mapping === '{new}'", "it picked")
        page.wait("document.querySelectorAll('#mapping .proj-list > li').length === 2", "its row in the other's place")
        assert [r["name"] for r in page.list()["rows"]] == ["Wall", "Main"]
        page.wait("!!document.querySelector('#mapping .viewport')?.offsetParent", "its viewport's numbers")


@needs_browser
def test_a_full_screen_on_air_says_why_it_cant_be_placed(app):  # noqa: F811
    load(app, wall())
    until(app, lambda _: app.host.edit_lock()["locked"], "editing locked")
    with page_probe.Browser(app.url, gpu=False) as b:
        page = Window(app, b, 2)
        page.wait("document.querySelector('#mapping .proj-place')?.disabled", "its button held")
        app.host.lock_edits(False)
        page.wait("!document.querySelector('#mapping .proj-place').disabled", "its button free")
