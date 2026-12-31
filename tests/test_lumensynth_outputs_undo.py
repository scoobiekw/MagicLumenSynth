"""One Undo for everything done in the Outputs window (#977, outputs_undo.py): the newest step first,
whichever output it was on and wherever it is kept, and Redo the other way."""
import pytest

pytest.importorskip("moderngl")
from lumensynth import mapping as mapping_module  # noqa: E402
from test_lumensynth_add_output import Window  # noqa: E402
from test_lumensynth_add_output import add  # noqa: E402
from test_lumensynth_add_output import wide  # noqa: E402
from test_lumensynth_add_output import wires  # noqa: E402
from test_lumensynth_projector_list import LEFT  # noqa: E402
from test_lumensynth_projector_list import app  # noqa: E402, F401
from test_lumensynth_projector_list import at as screen  # noqa: E402
from test_lumensynth_projector_list import box  # noqa: E402
from test_lumensynth_projector_list import load  # noqa: E402
from test_lumensynth_projector_list import mapping  # noqa: E402
from test_lumensynth_projector_list import needs_browser  # noqa: E402
from test_lumensynth_projector_list import params  # noqa: E402
from test_lumensynth_projector_list import until  # noqa: E402
from test_lumensynth_projector_list import wire  # noqa: E402
from test_lumensynth_save import folder  # noqa: E402, F401
from tools import page_probe  # noqa: E402

UNDO, REDO = [{"op": "outputs_undo"}], [{"op": "outputs_redo"}]


@pytest.fixture
def two(app):  # noqa: F811
    load(app, wide(mapping("left", "Left", send_over="nothing"), mapping("right", "Right", send_over="nothing"), box("pattern2", "Dots", "pattern"),
                   wires=[wire("pattern1", "picture", i, "picture1") for i in ("left", "right")]))
    return app


def did(app, *edits):  # noqa: F811
    """`edits` made in the Outputs window."""
    r = app.edit(list(edits), outputs=True)
    assert r["ok"], r
    return r


def osc(app, address, *args):  # noqa: F811
    assert app.host.apply_control_message(address, list(args)) is not False


def corner(iid, x):
    return {"op": "map_points", "id": iid, "surface": "surface1", "which": "to", "points": [[1, x, 0.0]], "hand": True}


def at(app, *ids):  # noqa: F811
    """Where the first corner of each output is, across."""
    return [round(app.host.mapping(i)["mapping"]["surfaces"][0]["to"][0][0], 3) for i in ids]


def fitted(app):  # noqa: F811
    """Both outputs with corners to move, which is no step of the test's."""
    for i in ("left", "right"):
        did(app, {"op": "map_fit", "id": i, "fit": True})


def test_steps_on_two_outputs_are_undone_and_done_again_in_order(two):
    fitted(two)
    for iid, x in (("left", 0.1), ("right", 0.2), ("left", 0.3)):
        did(two, corner(iid, x))
    seen = [at(two, "left", "right")]
    for batch in (UNDO, UNDO, UNDO, REDO, REDO, REDO):
        r = did(two, *batch)
        seen.append(at(two, "left", "right"))
    assert seen == [[0.3, 0.2], [0.1, 0.2], [0.1, 0.0], [0.0, 0.0], [0.1, 0.0], [0.1, 0.2], [0.3, 0.2]]
    assert r["stepped"] == {"ids": ["left"], "what": None, "passed": None}


def sized(app, iid):  # noqa: F811
    """(its width and height in the patch, None where it follows the canvas; its viewport's left, top, width and height, canvas px)."""
    raw = next(i for i in app.host.patch()["instances"] if i["id"] == iid)
    (x0, y0), _, (x1, y1), _ = app.host.mapping(iid)["mapping"]["surfaces"][0]["from"]
    w, h = app.host.size
    return [raw.get("params", {}).get(p) for p in ("width", "height")], [round(v) for v in (x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h)]


def takes(w, h, iid="map1", **more):
    return {"op": "map_size", "id": iid, "size": [w, h], "hand": True, **more}


@pytest.fixture
def one(app):  # noqa: F811
    load(app, wide(mapping("map1", "Left", send_over="nothing"), wires=[wire("pattern1", "picture", "map1", "picture1")], canvas=(1280, 720)))
    return app


def test_a_screens_size_and_the_viewport_it_gives_are_undone_together(one):
    unset, whole = [None, None], [0, 0, 1280, 720]
    assert sized(one, "map1") == (unset, whole)
    did(one, takes(1280, 800))
    assert sized(one, "map1") == ([1280, 800], [64, 0, 1152, 720])
    did(one, takes(1920, 1080))                             # another projector: what the last one cut is back
    assert sized(one, "map1") == ([1920, 1080], whole)
    did(one, takes(2560, 1440))                             # the same shape: the size alone is a step too
    seen = []
    for batch in (UNDO, UNDO, UNDO, REDO, REDO, REDO):
        did(one, *batch)
        seen.append(sized(one, "map1"))
    assert seen == [([1920, 1080], whole), ([1280, 800], [64, 0, 1152, 720]), (unset, whole),       # its size the canvas's again
                    ([1280, 800], [64, 0, 1152, 720]), ([1920, 1080], whole), ([2560, 1440], whole)]


def test_a_viewport_placed_by_hand_keeps_the_part_it_showed(one):
    did(one, {"op": "map_points", "id": "map1", "surface": "surface1", "which": "from", "hand": True,
              "points": [[1, 0.5, 0], [2, 1, 0], [3, 1, 0.5], [4, 0.5, 0.5]]})                      # 640 x 360 at 640, 0
    did(one, takes(1280, 800))
    assert sized(one, "map1") == ([1280, 800], [672, 0, 576, 360])


def test_a_one_to_one_viewport_stays_so_while_the_canvas_is_large_enough(one):
    did(one, takes(640, 360))
    did(one, {"op": "map_surface", "id": "map1", "surface": "surface1", "pixels": [100, 50], "hand": True})
    did(one, takes(800, 600))
    assert sized(one, "map1") == ([800, 600], [100, 50, 800, 600])
    did(one, takes(1280, 800))
    assert sized(one, "map1") == ([1280, 800], [64, 0, 1152, 720])
    did(one, *UNDO)
    assert sized(one, "map1") == ([800, 600], [100, 50, 800, 600])


def test_a_size_is_taken_with_no_surface_and_leaves_a_calibration_and_is_refused_where_locked(two):
    did(two, {"op": "map_remove", "id": "left", "surface": "surface1"})
    did(two, takes(1280, 800, "left"))
    assert params(two, "left")["height"] == 800 and two.host.mapping("left")["mapping"]["surfaces"] == []
    did(two, {"op": "map_fit", "id": "right", "fit": True})
    was = sized(two, "right")[1]
    did(two, takes(1280, 800, "right"))
    assert sized(two, "right") == ([1280, 800], was)
    did(two, {"op": "lock", "id": "right", "locked": True})
    for edit in (takes(640, 480, "right"), takes(640, 0, "left"), takes(640.5, 480, "left"), {**takes(1, 1, "left"), "size": [640]}):
        assert not two.edit([edit], outputs=True)["ok"]
    assert sized(two, "right")[0] == [1280, 800] and params(two, "left")["height"] == 800


def test_a_new_step_ends_what_redo_can_bring_back_on_every_output(two):
    fitted(two)
    did(two, corner("left", 0.1))
    did(two, corner("right", 0.2))
    did(two, *UNDO)
    did(two, corner("left", 0.3))                       # right's own history still has its redo
    r = two.edit(REDO, outputs=True)
    assert not r["ok"] and r["error"] == "Nothing to redo in the Outputs window"
    assert at(two, "left", "right") == [0.3, 0.0]


def test_a_drag_is_one_step(two):
    fitted(two)
    did(two, corner("right", 0.5))
    did(two, {"op": "map_gesture", "id": "left", "gesture": "start"}, corner("left", 0.1))
    for x in (0.2, 0.3):
        did(two, corner("left", x))
    did(two, {"op": "map_gesture", "id": "left", "gesture": "end"})
    did(two, *UNDO)
    assert at(two, "left", "right") == [0.0, 0.5]
    did(two, *UNDO)
    assert at(two, "left", "right") == [0.0, 0.0]


def test_what_osc_moves_is_no_step_and_undo_leaves_it_where_osc_put_it(two):
    fitted(two)
    did(two, corner("left", 0.1))
    for y in (0.7, 0.8, 0.9):                           # a pad on a controller, a message at a time
        osc(two, "/lumensynth/left/surface/surface1/corner/3", 1.0, y)
    did(two, *UNDO)
    surface = two.host.mapping("left")["mapping"]["surfaces"][0]
    assert surface["to"][0] == [0.0, 0.0] and surface["to"][2] == [1.0, pytest.approx(0.9)]
    did(two, *REDO)
    surface = two.host.mapping("left")["mapping"]["surfaces"][0]
    assert surface["to"][0] == [0.1, 0.0] and surface["to"][2] == [1.0, pytest.approx(0.9)]


def test_undo_leaves_the_screen_picked_since_and_whether_it_is_on(two):
    fitted(two)
    did(two, corner("left", 0.1))
    did(two, {"op": "map_on", "id": "left", "on": False})
    was = {k: v for k, v in two.host.mapping("left")["mapping"].items() if k != "surfaces"}
    did(two, *UNDO)
    now = two.host.mapping("left")["mapping"]
    assert at(two, "left") == [0.0] and {k: v for k, v in now.items() if k != "surfaces"} == was


def test_1_to_1_is_undone_to_where_the_viewport_was_with_the_outputs_size_changed_since_too(two):
    was = two.host.mapping("left")["mapping"]["surfaces"][0]["from"]
    did(two, {"op": "map_surface", "id": "left", "surface": "surface1", "pixels": [100, 8]})
    osc(two, "/lumensynth/left/width", 800)
    did(two, *UNDO)
    surface = two.host.mapping("left")["mapping"]["surfaces"][0]
    assert "pixels" not in surface and surface["from"] == was


def test_a_step_is_taken_back_out_of_what_has_changed_since():
    before = {"surfaces": [{"id": "a", "to": [[0, 0], [1, 0]]}], "masks": [], "fit": True}
    after = {"surfaces": [{"id": "a", "to": [[0.2, 0], [1, 0]]}, {"id": "b", "to": [[0, 0], [1, 0]]}], "masks": [], "fit": True}
    now = {"surfaces": [{"id": "a", "to": [[0.2, 0], [0.9, 0]]}, {"id": "b", "to": [[0, 0], [0.5, 0]]}], "masks": [{"id": "m"}],
           "fit": True, "on": False}
    back = mapping_module.taken_back(now, after, before)
    assert back == {"surfaces": [{"id": "a", "to": [[0, 0], [0.9, 0]]}], "masks": [{"id": "m"}], "fit": True, "on": False}
    assert mapping_module.taken_back(after, after, before) == before
    assert mapping_module.taken_back({"surfaces": []}, after, {"surfaces": [{"id": "a", "to": [[0, 0], [1, 0]]}]}) == {"surfaces": []}


def test_a_batch_that_changed_several_outputs_is_one_step(two):
    before = [two.host.mapping(i)["mapping"] for i in ("left", "right")]
    did(two, {"op": "map_blend", "ids": ["left", "right"], "columns": 2, "rows": 1, "overlap": 0.1})
    assert [two.host.mapping(i)["mapping"] for i in ("left", "right")] != before
    r = did(two, *UNDO)
    assert sorted(r["stepped"]["ids"]) == ["left", "right"]
    assert [two.host.mapping(i)["mapping"] for i in ("left", "right")] == before


def test_adding_placing_and_removing_an_output_are_undone_in_order_with_the_rest(two):
    new = add(two, "host")
    did(two,
        {"op": "map_transform", "id": new, "which": "from", "points": [["surface1", n] for n in (1, 2, 3, 4)], "move": [300, 0]})
    placed = two.host.mapping(new)["mapping"]
    did(two, {"op": "color", "id": new, "color": "#123456"})
    did(two, {"op": "remove_instance", "id": new})
    assert did(two, *UNDO)["stepped"]["what"].startswith("Remove Viewport Out")
    assert two.host.mapping(new)["mapping"] == placed           # back with its place
    did(two, *UNDO)                                             # its color
    did(two, *UNDO)                                             # its place
    assert two.host.mapping(new)["mapping"] != placed and new in two.host.graph.instances
    assert did(two, *UNDO)["stepped"]["what"].startswith("Add Viewport Out")
    assert new not in two.host.graph.instances
    for _ in range(2):
        did(two, *REDO)
    assert two.host.mapping(new)["mapping"] == placed


def test_a_picture_is_a_step_and_what_the_node_graph_did_elsewhere_is_not(two):
    fitted(two)
    did(two, {"op": "add_wire", "from": ["pattern2", "picture"], "to": ["left", "picture1"]})
    did(two, corner("right", 0.2))
    assert two.edit([{"op": "rename", "id": "pattern2", "name": "Spots"}])["ok"]        # in the node graph
    did(two, *UNDO)
    assert at(two, "right") == [0.0] and two.host.graph.instances["pattern2"].name == "Spots"
    r = did(two, *UNDO)                                         # the picture is under the rename: passed over, and said
    assert r["stepped"]["passed"] == "Wire Dots to Left" and (("pattern2", "picture"), ("left", "picture1")) in wires(two)
    two.on_frame_thread(two.host.undo)                          # the rename, in the node graph
    did(two, *UNDO)                                             # and now it can be
    assert (("pattern1", "picture"), ("left", "picture1")) in wires(two)


def test_a_covered_step_with_nothing_before_it_says_where_to_undo_it(two):
    did(two, {"op": "add_wire", "from": ["pattern2", "picture"], "to": ["left", "picture1"]})
    assert two.edit([{"op": "rename", "id": "pattern2", "name": "Spots"}])["ok"]
    r = two.edit(UNDO, outputs=True)
    assert not r["ok"] and "Wire Dots to Left" in r["error"] and "Edit > Undo" in r["error"]


def test_a_lock_is_a_step_and_undo_never_goes_under_it(two):
    fitted(two)
    did(two, corner("left", 0.1))
    did(two, {"op": "lock", "id": "left", "locked": True})
    did(two, corner("right", 0.2))
    did(two, *UNDO)
    did(two, *UNDO)                                             # the lock, before what was done under it
    assert two.host.mapping("left")["locked"] is False and at(two, "left", "right") == [0.1, 0.0]
    did(two, *UNDO)
    assert at(two, "left") == [0.0]


def test_a_lock_after_a_step_the_node_graph_keeps_doesnt_bury_it(two):
    was = two.host.mapping("left")["colour"]
    did(two, {"op": "color", "id": "left", "color": "#123456"})
    did(two, {"op": "lock", "id": "left", "locked": True})
    did(two, {"op": "lock", "id": "right", "locked": True})
    seen = []
    for batch in (UNDO, UNDO, UNDO, REDO, REDO, REDO, UNDO, UNDO, UNDO):
        assert did(two, *batch)["stepped"]["passed"] is None
        left = two.host.mapping("left")
        seen.append((left["colour"] != was, left["locked"], two.host.mapping("right")["locked"]))
    down = [(True, True, False), (True, False, False), (False, False, False)]
    assert seen == [*down, (True, False, False), (True, True, False), (True, True, True), *down]
    assert two.edit(UNDO, outputs=True)["error"] == "Nothing to undo in the Outputs window"


def test_a_lock_the_node_graph_has_buried_is_still_undone_before_what_it_holds(two):
    fitted(two)
    did(two, corner("left", 0.1))
    did(two, {"op": "lock", "id": "left", "locked": True})
    assert two.edit([{"op": "rename", "id": "pattern2", "name": "Spots"}])["ok"]
    did(two, *UNDO)
    assert two.host.mapping("left")["locked"] is False and at(two, "left") == [0.1]
    did(two, *UNDO)
    assert at(two, "left") == [0.0]


def test_undoing_an_added_output_waits_while_editing_is_locked_and_placing_does_not(app):  # noqa: F811
    load(app, wide())
    new = add(app, "screen", screen(LEFT))
    until(app, lambda _: app.host.edit_lock()["locked"], "editing locked")
    did(app, {"op": "map_transform", "id": new, "which": "from", "points": [["surface1", n] for n in (1, 2, 3, 4)], "move": [300, 0]})
    did(app, *UNDO)
    r = app.edit(UNDO, outputs=True)
    assert not r["ok"] and "locked" in r["error"].lower() and new in app.host.graph.instances
    app.host.lock_edits(False)
    did(app, *UNDO)                                             # the refused step is still there
    assert new not in app.host.graph.instances


def test_a_new_output_that_takes_a_removed_ones_id_doesnt_take_its_steps(two):
    fitted(two)
    did(two, corner("left", 0.1))
    did(two, {"op": "remove_instance", "id": "left"})
    did(two, {"op": "add_instance", "instance": {"module": "mapping", "id": "left"}})
    fresh = two.host.mapping("left")["mapping"]
    two.edit([{"op": "map_undo", "id": "left"}])
    assert two.host.mapping("left")["mapping"] == fresh


def test_the_windows_undo_is_a_batch_of_its_own_and_a_loaded_patch_starts_with_none(two):
    fitted(two)
    r = two.edit(UNDO + [corner("left", 0.1)], outputs=True)
    assert not r["ok"] and "batch of its own" in r["error"]
    load(two, wide(mapping("left", "Left", send_over="nothing")))
    assert two.edit(UNDO, outputs=True)["error"] == "Nothing to undo in the Outputs window"


def test_the_pages_state_is_read_again_when_an_output_goes_while_it_is_being_read(two, monkeypatch):
    real = two.host.mapping

    def going(iid):
        monkeypatch.setattr(two.host, "mapping", real)
        did(two, {"op": "remove_instance", "id": iid})
        return real(iid)
    monkeypatch.setattr(two.host, "mapping", going)
    assert [i["id"] for i in two.state()["instances"] if "mapping" in i] == ["right"]


# ---------------------------------------------------------------- the window's buttons and keys
def press(page, text):
    page.js(f"[...document.querySelectorAll('#mapping .map-undo')].find(b => b.textContent === {text!r}).click()")


def foot(page):
    return page.js("document.querySelector('#mapping .map-foot .bad').textContent")


@needs_browser
def test_the_windows_buttons_undo_on_any_output_and_bring_back_the_last_one_removed(two):
    fitted(two)
    with page_probe.Browser(two.url, gpu=False) as b:
        page = Window(two, b, 2)
        page.wait("document.querySelectorAll('#mapping .proj-list > li').length === 2", "both rows")
        page.js("mappingList.setColour('left', '#123456')")                 # the list's color button
        page.wait("mappingList.colour(STATE.instances.find(i => i.id === 'left')) === '#123456'", "its color")
        page.js("canvasEdit.nudge(canvasScene(STATE, null).regions.find(r => r.mapping === 'left'), [-1, 0], 40)")
        until(two, lambda _: place(two, "left") != place(two, "right"), "left's viewport moved")

        page.js("mappingPane.open('right')")                                # another output open: the foot says whose it was
        page.wait("mappingReport().mapping === 'right'", "right open")
        press(page, "Undo")
        until(two, lambda _: place(two, "left") == place(two, "right"), "the viewport back")
        page.wait("document.querySelector('#mapping .map-foot .bad').textContent !== ''", "whose step it was")
        assert foot(page) == "Undone on Left"
        press(page, "Undo")
        page.wait("mappingList.colour(STATE.instances.find(i => i.id === 'left')) !== '#123456'", "the color back")
        press(page, "Redo")
        page.wait("mappingList.colour(STATE.instances.find(i => i.id === 'left')) === '#123456'", "the color again")

        for iid in ("left", "right"):
            page.click(iid, ".proj-remove")
            until(two, lambda got, iid=iid: iid not in got, f"{iid} removed")
        page.wait("document.querySelector('#mapping').classList.contains('map-empty')", "no output left")
        assert page.js("[...document.querySelectorAll('#mapping .map-undo')].map(b => !!b.offsetParent)") == [True, True]
        press(page, "Undo")
        until(two, lambda got: list(got) == ["right"], "the last one back")
        page.wait("mappingReport().mapping === 'right'", "it picked")
        page.js("document.activeElement.blur()")
        page.pick("#mapping .proj-add", f"Over {two.host.sends.system.capitalize()}")     # a menu leaves the keys to the window
        page.js("document.querySelector('#mapping .proj-add').dispatchEvent(new Event('change', {bubbles: true}))")
        until(two, lambda got: len(got) == 2, "one more")
        assert page.js("document.querySelector('#mapping').contains(document.activeElement)")
        for kind in ("rawKeyDown", "keyUp"):
            b.call("Input.dispatchKeyEvent", type=kind, key="z", code="KeyZ", windowsVirtualKeyCode=90, modifiers=2)      # Ctrl
        until(two, lambda got: list(got) == ["right"], "it undone")


def place(app, iid):  # noqa: F811
    return app.host.mapping(iid)["mapping"]["surfaces"][0]["from"]
