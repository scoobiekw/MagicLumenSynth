"""Fit to a surface on the page (#973): with it off, the Outputs window shows none of what fits a
picture to a surface (corners, mesh, soft edges, masks, keystone, blending, the outlines on the
output, the Camera view), says what is kept, and its keys move nothing; All outputs draws the
first surface alone; the projector guide's Fit step turns it on.

The real page in a headless Edge or Chrome, with real pointer and key events; skips without one. The
host's side is in test_lumensynth_fit.py."""
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from test_lumensynth_canvas_stage import CanvasStage  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping_stage import Stage  # noqa: E402
from test_lumensynth_mapping_stage import in_a_browser  # noqa: E402
from test_lumensynth_mapping_wizard import Wizard  # noqa: E402
from test_lumensynth_projectors import LAPTOP  # noqa: E402
from test_lumensynth_projectors import PJ  # noqa: E402
from test_lumensynth_projectors import Backend  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from test_lumensynth_save import running  # noqa: E402
from test_lumensynth_save import sends_through  # noqa: E402
from test_lumensynth_viewport import rect  # noqa: E402

SIZE = (640, 360)
BENT = [[0.1, 0.1], [0.9, 0.0], [1.0, 1.0], [0.0, 0.9]]
MASK = {"id": "mask1", "points": [[0, 0], [0.2, 0], [0.2, 0.2], [0, 0.2]]}


def patch(fit):
    """map1: two surfaces (the first warped, meshed and soft-edged) and a mask; map2: nothing made."""
    first = {"id": "surface1", "from": rect(64, 36, 384, 216, SIZE), "to": BENT, "soft": [0.2, 0, 0, 0],
             "mesh": {"rows": 2, "cols": 2, "smooth": True}}
    second = {"id": "surface2", "from": rect(0, 0, 192, 108, SIZE), "to": rect(1, 1, 2, 2, (4, 4))}
    instances = [{"id": "pattern1", "module": "pattern"},
                 {"id": "map1", "module": "mapping", "mapping": {"surfaces": [first, second], "masks": [MASK], "fit": fit}},
                 {"id": "map2", "module": "mapping"}]
    return {"format": 3, "canvas": list(SIZE), "instances": instances,
            "wires": [{"from": ["pattern1", "picture"], "to": [mid, "picture1"]} for mid in ("map1", "map2")]}


@pytest.fixture
def app(folder):  # noqa: F811
    with running(folder) as app:
        app.on_frame_thread(lambda: app.host.load_patch(patch(False)))
        yield app


def mapping(app, iid="map1"):
    ok, got = app.on_frame_thread(lambda: app.host.mapping(iid))
    assert ok, got
    return got["mapping"]


def eventually(seen, what, seconds=20):
    end = time.monotonic() + seconds
    while not seen():
        assert time.monotonic() < end, f"never {what}"
        time.sleep(0.05)


def outputs(app, browser, iid="map1"):
    """The Outputs window with output `iid` open, or on all of them (None)."""
    ok, got = app.on_frame_thread(lambda: app.host.edit_layout({"op": "activate", "pane": "mapping"}))
    assert ok, got
    stage = Stage(app, CanvasStage(app, browser).page)
    page_probe.settle(browser, 3)
    stage.until("!!document.querySelector('#mapping') && !!document.querySelector('#mapping').offsetParent")
    if iid:
        page_probe.open_output(browser, iid)
    time.sleep(0.5)                      # its tile and the side columns laid out
    return stage


# which of the Outputs window's controls are offered: none hidden by itself or by a section round it.
# A column a narrow pane folds away still counts
OFFERED = """(() => {
  const box = document.querySelector('#mapping');
  const offered = e => { for (; e && e !== box; e = e.parentElement) {
    if (e.hidden || e.style.display === 'none') return false; } return true; };
  const texts = [...box.querySelectorAll('button, summary')].filter(offered).map(e => e.textContent.trim());
  const labels = [...box.querySelectorAll('label')].filter(offered).map(e => e.textContent.trim());
  const check = [...box.querySelectorAll('select[aria-label="Blend check"]')].filter(offered).length;
  return {texts, labels, check};
})()"""

# what a fitted output alone offers: a button or a section's title, or a label
BUTTONS = ["Camera", "Edit", "Keystone", "Add", "Duplicate", "Draw mask"]
SECTIONS = ["Soft edge", "Mesh", "Corners", "Blend helper"]
LABELS = ["Flip H", "Flip V", "Rotate", "Scale %"]


def fitting(stage):
    """(the fitting controls offered, those not) on the pane as it is."""
    got = stage.page.evaluate(OFFERED)
    all_of = BUTTONS + SECTIONS + LABELS + ["Blend check"]
    there = [n for n in BUTTONS + SECTIONS if n in got["texts"]] + [n for n in LABELS if any(t.startswith(n) for t in got["labels"])]
    there += ["Blend check"] * got["check"]
    return sorted(there), sorted(set(all_of) - set(there))


def report(stage):
    return stage.page.evaluate("window.mappingReport()")


def switch(stage):
    stage.page.evaluate("document.querySelector('#mapping input.map-fit').click()")


def switched(stage, on):
    stage.until(f"document.querySelector('#mapping input.map-fit').checked === {'true' if on else 'false'}")


def projector_side(stage):
    """The right column on the output's own settings (a press on the empty stage gets there too)."""
    stage.page.evaluate("(() => { const b = [...document.querySelectorAll('#mapping .map-sidehead button')]"
                        ".find(b => b.textContent.endsWith('▸') && !b.hidden); if (b) b.click(); })()")
    time.sleep(0.3)


@in_a_browser
def test_off_the_pane_offers_only_the_picture_and_its_viewport(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage = outputs(app, browser)
        switched(stage, False)
        there, missing = fitting(stage)
        assert there == [], there
        got = report(stage)
        assert (got["surfaces"], got["mesh_handles"], got["soft_zones"], got["masks"], got["keystone_handles"]) == (0,) * 5
        assert stage.page.evaluate("document.querySelectorAll('#mapping .map-surfaces li').length") == 1
        note = stage.page.evaluate("(() => { const e = document.querySelector('#mapping .map-kept');"
                                   " return e && !e.hidden ? e.textContent : ''; })()")
        assert "Only the first surface is drawn" in note and "kept" in note
        said = stage.page.evaluate("(() => { const e = document.querySelector('#mapping .map-moving');"
                                   " return e && e.offsetParent ? e.textContent : ''; })()")
        assert "Only the first surface is drawn" in said and "kept" in said     # in sight with that column folded
        offered = stage.page.evaluate(OFFERED)["texts"]
        assert "Test card" in offered and "Input" in offered and "Output" in offered

        # the keys move and remove nothing: there are no corners, outlines or mesh to see
        before = mapping(app)
        stage.page.evaluate("document.querySelector('#mapping .map-stage').focus()")
        for key, code, vk in (("ArrowRight", "ArrowRight", 39), ("Delete", "Delete", 46), ("Tab", "Tab", 9),
                              ("ArrowDown", "ArrowDown", 40), ("e", "KeyE", 69)):
            stage.key(key, code, vk)
        box = stage.frame()
        stage.drag((box[0] + 5, box[1] + 5), (box[0] + box[2] - 5, box[1] + box[3] - 5))     # a box round it all
        stage.key("ArrowLeft", "ArrowLeft", 37)
        time.sleep(1.0)
        assert mapping(app) == before and report(stage)["selected"] == []
        assert app.host.graph.instances["map1"].values.targets["edit"] is False

        projector_side(stage)                               # the mapping file alone
        there, _ = fitting(stage)
        assert there == [] and "Load" in stage.page.evaluate(OFFERED)["texts"]


@in_a_browser
def test_off_the_viewport_is_still_placed_and_dragged(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage = outputs(app, browser)
        stage.page.evaluate("[...document.querySelectorAll('#mapping button')].find(b => b.textContent === 'Input').click()")
        stage.until("!!document.querySelector('#mapping circle[data-key]')")
        time.sleep(0.5)
        got = report(stage)
        assert got["surfaces"] == 1 and got["soft_zones"] == 0
        start, end = stage.at(0.4, 0.4), stage.at(0.5, 0.4)     # the whole viewport, a tenth of the picture right
        stage.drag(start, end)
        eventually(lambda: mapping(app)["surfaces"][0]["from"][0][0] > 0.15, "moved")
        assert mapping(app)["fit"] is False and mapping(app)["surfaces"][0]["to"] == BENT


@in_a_browser
def test_the_switch_turns_it_on_and_off_and_keeps_what_was_made(app):
    made = mapping(app)
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage = outputs(app, browser)
        switch(stage)
        eventually(lambda: mapping(app)["fit"] is True, "turned on")
        stage.until("window.mappingReport().surfaces === 2")
        got = report(stage)
        assert got["mesh_handles"] > 0 and got["soft_zones"] > 0 and got["masks"] == 1
        there, missing = fitting(stage)
        assert missing == ["Blend helper", "Keystone"] or missing == ["Blend helper"], missing     # the projector's side
        projector_side(stage)
        there, _ = fitting(stage)
        assert "Blend helper" in there and "Keystone" in there
        assert stage.page.evaluate("document.querySelector('#mapping .map-kept').hidden")

        switch(stage)
        eventually(lambda: mapping(app)["fit"] is False, "turned off")
        stage.until("window.mappingReport().surfaces === 0")
        assert fitting(stage)[0] == []
        assert mapping(app) == made                             # nothing cleared


@in_a_browser
def test_a_locked_viewport_outs_switch_cant_be_turned(app):
    ok, got = app.on_frame_thread(lambda: app.host.apply_edits([{"op": "lock", "id": "map1", "locked": True}]))
    assert ok, got
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage = outputs(app, browser)
        stage.until("document.querySelector('#mapping input.map-fit').disabled")


@in_a_browser
def test_the_blend_helper_checks_the_fitted_outputs(app):
    app.on_frame_thread(lambda: app.host.load_patch(patch(True)))
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage = outputs(app, browser)
        checked = ("[...document.querySelectorAll('#mapping .blend-list input')].map(e => e.checked)")
        stage.until(f"JSON.stringify({checked}) === '[true,false]'")     # map2 is new: a wall, left alone
        app.on_frame_thread(lambda: app.host.apply_edits([{"op": "map_fit", "id": "map2", "fit": True}]))
        stage.until(f"JSON.stringify({checked}) === '[true,true]'")


@in_a_browser
def test_all_outputs_draws_an_unfitted_outputs_first_surface_alone(app):
    with page_probe.Browser(app.url, size=(1600, 1000), gpu=False) as browser:
        stage = outputs(app, browser, None)
        stage.until("!!document.querySelector('#mapping polygon.region')")
        drawn = ("[...document.querySelectorAll('#mapping polygon.region')]"
                 ".map(e => `${e.dataset.mapping}/${e.dataset.surface}`).sort().join()")
        stage.until(f"{drawn} === 'map1/surface1,map2/surface1'")
        edit_buttons = "[...document.querySelectorAll('#mapping .proj-list .proj-edit')].map(b => b.disabled)"
        assert stage.page.evaluate(edit_buttons) == [True, True]
        app.on_frame_thread(lambda: app.host.apply_edits([{"op": "map_fit", "id": "map1", "fit": True}]))
        stage.until(f"{drawn} === 'map1/surface1,map1/surface2,map2/surface1'")
        stage.until(f"JSON.stringify({edit_buttons}) === '[false,true]'")


@in_a_browser
def test_the_guides_fit_step_turns_it_on(folder):  # noqa: F811
    with running(folder) as app:
        app.host.sends.projectors.backend = Backend(monitors=[LAPTOP, PJ])
        app.host.sends.projectors.enabled = True
        sends_through(app, Senders())
        app.on_frame_thread(lambda: app.host.load_patch(
            {"format": 3, "canvas": [64, 48], "instances": [{"id": "pattern1", "module": "pattern"},
                                                            {"id": "map1", "module": "mapping"}],
             "wires": [{"from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]}))
        with page_probe.Browser(app.url, gpu=False) as browser:
            wizard = Wizard(browser, 2)
            wizard.step(2)
            wizard.press("open")
            wizard.step(3)
            assert mapping(app)["fit"] is False
            wizard.press("card")
            wizard.press("next")
            wizard.step(4)
            eventually(lambda: mapping(app)["fit"] is True, "turned on by the Fit step")

            # turned off again on the Fit step: it says so, and offers it
            app.on_frame_thread(lambda: app.host.apply_edits([{"op": "map_fit", "id": "map1", "fit": False}]))
            wizard.until(lambda w: "fit" in w["buttons"], "a button to turn it on")
            assert any("Fit to a surface" in line for line in wizard.now()["warn"])
            wizard.press("fit")
            eventually(lambda: mapping(app)["fit"] is True, "turned on again")
