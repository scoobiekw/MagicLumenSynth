"""The Outputs window's surface list (MagicLumenSynth#957, #953): each row's eye, handles switch and
padlock, what a locked surface and a locked Mapping look like and refuse, and the list's height.
The real page in a headless Edge or Chrome, on a Mapping with six surfaces; skips without one. The
host's side is in test_lumensynth_surface_lock.py."""
import json
import os
import sys
import time

import pytest

pytest.importorskip("moderngl")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import page_probe  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import instance  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402

pytestmark = [
    pytest.mark.skipif(sys.platform != "win32", reason="checked on Windows: on software GL the patch doesn't reliably reach the page in time (#918)"),
    pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")]

ROWS = "[...document.querySelectorAll('#mapping .map-surfaces li')]"
# six surfaces, two rows of three, none touching
SURFACES = [{"id": f"surface{n + 1}", "name": f"Panel {n + 1}",
             "to": [[x, y], [x + 0.25, y], [x + 0.25, y + 0.3], [x, y + 0.3]]}
            for n, (x, y) in enumerate((x, y) for y in (0.1, 0.6) for x in (0.05, 0.37, 0.7))]
PATCH = {"format": 1, "canvas": [64, 48],
         "instances": [{"id": "pattern1", "module": "pattern"},
                       {"id": "map1", "module": "mapping", "name": "Left", "params": {"sender": "Left"},
                        "mapping": {"surfaces": SURFACES, "masks": []}}],
         "wires": [{"from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    needs_gl()
    folder = tmp_path_factory.mktemp("surface_lock_page")
    patch = folder / "mapped.json"
    patch.write_text(json.dumps(PATCH), encoding="utf-8")
    a = App(folder, None, "--patch", str(patch))
    yield a
    a.close()


def until(page, js, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if page.evaluate(js):
            return
        time.sleep(0.1)
    raise AssertionError(f"never: {js}")


def opened(app, page):
    page_probe.settle(page, 2)
    page_probe.open_output(page)
    until(page, "typeof mappingReport === 'function' && mappingReport().mapping === 'map1' && mappingReport().surfaces === 6")


def of(app):
    return instance(app.json("/api/state"), "map1")


def surfaces(app):
    return {s["id"]: s for s in of(app)["mapping"]["mapping"]["surfaces"]}


def shown_on_the_wall(app, sid):
    return next(p["value"] for p in of(app)["params"] if p["id"] == f"{sid}_visible")


def reaches(app, sid, shown):
    """Whether the app comes to say the surface is `shown`: the page's row does so as it is pressed."""
    end = time.monotonic() + 20
    while shown_on_the_wall(app, sid) is not shown and time.monotonic() < end:
        time.sleep(0.1)
    return shown_on_the_wall(app, sid) is shown


def press(page, row, control):
    page.evaluate(f"{ROWS}[{row}].querySelector('.row-{control}').click()")


def reset(app):
    app.post("/api/edit", {"edits": [{"op": "lock", "id": "map1", "locked": False}]})
    for sid in surfaces(app):
        app.post("/api/edit", {"edits": [{"op": "map_surface", "id": "map1", "surface": sid, "locked": False}]})
        app.control(f"/lumensynth/map1/{sid}_visible", 1)


def drag_surface(page, sid):
    """A real mouse drag from the middle of a surface on the stage, 20 px right and down."""
    x, y = page.evaluate(f"""(() => {{
      const pts = {json.dumps(next(s['to'] for s in SURFACES if s['id'] == sid))};
      const r = document.querySelector('#mapping .map-frame').getBoundingClientRect();
      const at = i => [r.left + pts[i][0] * r.width, r.top + pts[i][1] * r.height];
      return [(at(0)[0] + at(2)[0]) / 2, (at(0)[1] + at(2)[1]) / 2];
    }})()""")
    page.drag((x, y), (x + 20, y + 20))


@pytest.mark.parametrize("size", [(1280, 800), (1920, 1080)])
def test_the_list_shows_several_rows(app, size):
    with page_probe.Browser(app.url, size=size, gpu=False) as page:
        opened(app, page)
        # filling the window: in a tile this narrow the list's column is folded away (#964)
        page.evaluate("document.querySelector('#mapping .map-fill').click()")
        whole = page.evaluate(f"""(() => {{
          const list = document.querySelector('#mapping .map-surfaces').getBoundingClientRect();
          const side = document.querySelector('#mapping .map-left').getBoundingClientRect();
          return {ROWS}.filter(li => {{ const r = li.getBoundingClientRect();
            return r.height > 0 && r.top >= list.top - 1 && r.bottom <= Math.min(list.bottom, side.bottom) + 1; }}).length;
        }})()""")
    assert whole >= 4, f"{whole} whole rows at {size}"


def test_the_eye_the_handles_switch_and_the_padlock(app):
    reset(app)
    with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as page:
        opened(app, page)

        # the eye: off the wall, and back
        press(page, 0, "eye")
        until(page, f"{ROWS}[0].classList.contains('off')")
        assert reaches(app, "surface1", False)
        press(page, 0, "eye")
        until(page, f"!{ROWS}[0].classList.contains('off')")
        assert reaches(app, "surface1", True)

        # the handles switch: left out of the pane, and nothing else changes
        before = of(app)["mapping"]
        press(page, 0, "handles")
        until(page, "mappingReport().surfaces === 5")
        assert page.evaluate("mappingReport().hidden") == ["surface1"]
        assert page.evaluate("document.querySelector('#mapping circle.handle[data-key^=\"surface1/\"]')") is None
        assert of(app)["mapping"] == before and shown_on_the_wall(app, "surface1") is True
        press(page, 0, "handles")
        until(page, "mappingReport().surfaces === 6")

        # the padlock
        page.evaluate(f"{ROWS}[0].click()")
        press(page, 0, "lock")
        until(page, f"{ROWS}[0].querySelector('.row-lock').getAttribute('aria-pressed') === 'true'")
        assert surfaces(app)["surface1"]["locked"] is True
        until(page, "document.querySelector('#mapping polygon.surf[data-sid=surface1].locked') !== null")
        assert page.evaluate("document.querySelector('#mapping circle.handle[data-key^=\"surface1/\"]')") is None
        assert page.evaluate(f"{ROWS}[0].querySelector('.row-eye').disabled") is True
        assert page.evaluate("mappingReport().selected") == []
        assert page.evaluate("""[...document.querySelectorAll('#mapping .map-fields input')].slice(0, 2)
                                  .every(f => f.disabled)""") is True
        assert page.evaluate("""[...document.querySelectorAll('#mapping .map-left button')]
                                  .find(b => b.textContent === 'Delete').disabled""") is True
        # a drag on it moves nothing; one on its neighbour does
        drag_surface(page, "surface1")
        drag_surface(page, "surface2")
        until(page, "mappingReport().selected.length === 4")
        end = time.monotonic() + 10
        while time.monotonic() < end and surfaces(app)["surface2"]["to"] == SURFACES[1]["to"]:
            time.sleep(0.1)
        assert surfaces(app)["surface2"]["to"] != SURFACES[1]["to"]
        assert surfaces(app)["surface1"]["to"] == SURFACES[0]["to"]
        press(page, 0, "lock")
        until(page, f"!{ROWS}[0].querySelector('.row-eye').disabled")
        assert "locked" not in surfaces(app)["surface1"]


def test_an_arrow_key_doesnt_bend_a_surface_welded_to_a_locked_one(app):
    reset(app)
    welded = [["surface1", 2], ["surface2", 1]]
    assert app.post("/api/edit", {"edits": [{"op": "map_weld", "id": "map1", "points": welded}]})["ok"]
    assert app.post("/api/edit", {"edits": [{"op": "map_surface", "id": "map1", "surface": "surface1",
                                            "locked": True}]})["ok"]
    before = surfaces(app)
    try:
        with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as page:
            opened(app, page)
            page.evaluate(f"{ROWS}[1].click()")
            assert len(page.evaluate("mappingReport().selected")) == 4
            page.evaluate("""document.querySelector('#mapping .map-stage').focus();
              document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight', code: 'ArrowRight',
                                                                                bubbles: true}))""")
            until(page, "document.querySelector('#mapping .bad').textContent.includes('Panel 1 is locked')")
        assert surfaces(app) == before
    finally:
        app.post("/api/edit", {"edits": [{"op": "map_unweld", "id": "map1", "points": welded}]})


def test_a_locked_mapping_says_so_holds_every_surface_and_unlocks_here(app):
    reset(app)
    with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as page:
        opened(app, page)
        note = "document.querySelector('#mapping .map-locknote')"
        assert page.evaluate(f"{note}.hidden") is True
        assert app.post("/api/edit", {"edits": [{"op": "lock", "id": "map1", "locked": True}]})["ok"]
        until(page, f"!{note}.hidden")
        assert page.evaluate("document.querySelectorAll('#mapping polygon.surf.locked').length") == 6
        assert page.evaluate("document.querySelectorAll('#mapping circle.handle').length") == 0
        assert page.evaluate(f"{ROWS}.every(li => li.querySelector('.row-eye').disabled && !li.draggable)") is True
        before = surfaces(app)["surface1"]["to"]
        drag_surface(page, "surface1")
        time.sleep(0.5)
        assert surfaces(app)["surface1"]["to"] == before
        page.evaluate(f"{note}.querySelector('button').click()")
        until(page, f"{note}.hidden")
        assert of(app)["mapping"]["locked"] is False


MOVING = "document.querySelector('#mapping .map-moving').textContent"


def test_the_pane_says_nothing_moves_for_a_locked_or_welded_surface_and_names_one_turned_off(app):
    reset(app)
    welded = [["surface1", 2], ["surface2", 1]]
    assert app.post("/api/edit", {"edits": [{"op": "map_weld", "id": "map1", "points": welded}]})["ok"]
    assert app.post("/api/edit", {"edits": [{"op": "map_surface", "id": "map1", "surface": "surface1",
                                            "locked": True}]})["ok"]
    before = surfaces(app)
    try:
        with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as page:
            opened(app, page)
            page.evaluate(f"{ROWS}[0].click()")
            until(page, f"{MOVING} === 'Nothing moves: Panel 1 is locked'")

            # welded to the locked one: the pane sends nothing (the host would say "Panel 1 is locked")
            drag_surface(page, "surface2")
            until(page, f"{MOVING} === 'Nothing moves: welded to a locked surface'")
            time.sleep(0.5)
            said = page.evaluate("document.querySelector('#mapping .bad').textContent")
            assert "Welded to a locked surface: nothing moves" in said and "Panel 1 is locked: unlock" not in said
            assert surfaces(app) == before

            press(page, 2, "eye")
            page.evaluate(f"{ROWS}[2].click()")
            until(page, f"{MOVING}.endsWith('Panel 3 is turned off: not on the wall')")
    finally:
        app.post("/api/edit", {"edits": [{"op": "map_unweld", "id": "map1", "points": welded}]})
        reset(app)


def test_fit_leaves_out_the_handles_the_pane_hides(app):
    reset(app)
    width = "document.querySelector('#mapping .map-frame').getBoundingClientRect().width"

    def corner(x, y):
        assert app.post("/api/edit", {"edits": [{"op": "map_points", "id": "map1", "surface": "surface1",
                                                "which": "to", "points": [[1, x, y]]}]})["ok"]

    corner(-1.0, 0.1)
    try:
        with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as page:
            opened(app, page)
            fit = "[...document.querySelectorAll('#mapping .map-head button')].find(b => b.textContent === 'Fit').click()"
            page.evaluate(fit)
            time.sleep(0.5)
            wide = page.evaluate(width)
            press(page, 0, "handles")
            until(page, "mappingReport().surfaces === 5")
            page.evaluate(fit)
            until(page, f"{width} > {wide} * 1.2")
    finally:
        corner(*SURFACES[0]["to"][0])


def test_another_patch_opened_hides_no_handles(app):
    reset(app)
    with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as page:
        opened(app, page)
        press(page, 0, "handles")
        until(page, "mappingReport().surfaces === 5")
        # the same ids in the patch opened: map1/surface1 there is another surface
        assert app.post("/api/patch/save", {"name": "hidden handles", "overwrite": True})["ok"]
        assert app.post("/api/patch/open", {"name": "hidden handles"})["ok"]
        until(page, "mappingReport().view === 'all'")            # another patch: all of its outputs
        page_probe.open_output(page)
        until(page, "mappingReport().surfaces === 6 && mappingReport().hidden.length === 0")


def test_lock_keystone_holds_the_frame_in_the_pane_and_says_so(app):
    reset(app)

    def button(name):
        return f"[...document.querySelectorAll('#mapping button')].find(b => b.textContent === '{name}')"

    def key(page, name, code):
        for kind in ("keyDown", "keyUp"):
            page.call("Input.dispatchKeyEvent", type=kind, key=name, code=name, windowsVirtualKeyCode=code)

    with page_probe.Browser(app.url, size=(1920, 1080), gpu=False) as page:
        opened(app, page)
        page.evaluate(f"{button('Keystone')}.click()")
        page.evaluate(f"{button('Lock keystone')}.click()")
        until(page, f"{button('Lock keystone')}.classList.contains('on')")
        colour = "getComputedStyle({}).borderTopColor"
        for name in ("Keystone", "Lock keystone"):      # on, and seen to be: in the right column too
            assert page.evaluate(colour.format(button(name))) != page.evaluate(colour.format(button("Reset frame")))
        assert page.evaluate(f"{button('Reset frame')}.disabled") is True
        before = of(app)["mapping"]
        assert before["keystone_locked"] is True and before["locked"] is False
        x, y = page.evaluate("(r => [r.left + r.width / 2, r.top + r.height / 2])"
                             "(document.querySelector('#mapping rect.khandle').getBoundingClientRect())")
        for kind, to in (("mousePressed", 0), ("mouseMoved", 40), ("mouseReleased", 40)):
            page.call("Input.dispatchMouseEvent", type=kind, x=x + to, y=y + to, button="left", clickCount=1)
        until(page, f"{MOVING} === 'Nothing moves: the keystone is locked'")
        key(page, "ArrowRight", 39)
        time.sleep(0.5)
        assert of(app)["mapping"]["keystone"] == before["keystone"]
        page.evaluate(f"{button('Lock keystone')}.click()")
        until(page, f"!{button('Lock keystone')}.classList.contains('on')")
        until(page, f"{MOVING}.startsWith('Moving: keystone corner 1')")
