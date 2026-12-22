"""The builder (scoobiekw/MagicLumenSynth#688; layout_builder.py): what the web controller's edit
mode asks, done to a patch's Layout document, kept by the running patch as a step of its undo
history, and shown by the served layout. On the Performance instrument; skips without an OpenGL
3.3 context (the Host that makes its layout)."""
import copy
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import web_controller  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.served_layout import ServedLayout  # noqa: E402
from test_lumensynth_controller_layout import INSTRUMENT  # noqa: E402
from test_lumensynth_controller_layout import instrument_layout  # noqa: E402
from test_lumensynth_controller_layout import no_devices  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402
from test_lumensynth_web_controller import CODE  # noqa: E402
from test_lumensynth_web_controller import Page  # noqa: E402
from test_lumensynth_web_controller import synced  # noqa: E402
from test_lumensynth_web_controller import until_true  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def instrument(ctx, tmp_path_factory):
    return instrument_layout(ctx, tmp_path_factory.mktemp("instrument"))


@pytest.fixture
def running(ctx, tmp_path):
    """The Performance instrument running, its layout served with a Builder: (host, builder)."""
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(bundled.read(INSTRUMENT))
        h.set_time(0.1)
        h.run_frame()
        builder = layout_builder.Builder(h)
        builder.layout = ServedLayout(
            lambda: touchosc_export.xml_for_patch(h.patch(), dict(h.graph.instances), "Performance instrument")[0],
            lambda: json.dumps(h.patch().get(controller_layout.FIELD), sort_keys=True), arrange=builder.arrange)
        builder.layout.refresh()
        yield h, builder


def every(tree):
    """{node id: the node} of a tree and everything under it."""
    out = {}

    def walk(n):
        out[n[0]] = n
        for c in n[5]:
            walk(c)
    walk(tree)
    return out


def placed(doc, page):
    return {w["id"]: (w, frame) for w, frame in controller_layout.placed(next(p for p in doc["pages"] if p["id"] == page))}


def owned(section, page):
    """{None or a tab's id: generated or edited} of a stored section's page."""
    p = next(p for p in section["pages"] if p["id"] == page)
    return {None: p["ownership"], **{t["id"]: controller_layout.ownership(p, t["id"]) for t in p.get("tabs", [])}}


SATURATION = "perform/fader/side_a_s1_color/saturation"
SIDES = ["side_a_src1", "side_a_src2", "side_b_src1", "side_b_src2"]


def setup_fader(fresh):
    """A fader of a Setup page that plays one control: (its page's id, the widget)."""
    return next((p["id"], w) for p in fresh["pages"] if p["menu"] == "setup" and "tabs" not in p
                for w, _ in controller_layout.placed(p) if w["kind"] == "fader" and not layout_builder.addable(w))


# --- an edit, done to the document

def test_a_widget_moved_stands_there_on_every_tab_that_shows_it_and_the_rest_stays_generated(instrument):
    fresh = instrument[2]
    _, was = placed(fresh, "perform")[SATURATION]
    section, did = layout_builder.edit(None, fresh, {"do": "move", "page": "perform", "id": SATURATION,
                                                     "frame": [was[0] + 40, was[1] + 8, was[2], was[3]]})
    assert did == "Move Saturation"
    kept = owned(section, "perform")
    assert {s for s, o in kept.items() if o == controller_layout.EDITED} == set(SIDES)
    assert all(p["ownership"] == controller_layout.GENERATED and "widgets" not in p for p in section["pages"] if p["id"] != "perform")
    drawn = controller_layout.drawn(controller_layout.check(section), fresh)
    assert placed(drawn, "perform")[SATURATION][1] == [was[0] + 40, was[1] + 8, was[2], was[3]]


def test_a_resize_is_named_and_never_goes_under_the_grid(instrument):
    fresh = instrument[2]
    _, was = placed(fresh, "perform")[SATURATION]
    section, did = layout_builder.edit(None, fresh, {"do": "move", "page": "perform", "id": SATURATION,
                                                     "frame": [was[0], was[1], 2, was[3] + 16]})
    assert did == "Resize Saturation"
    drawn = controller_layout.drawn(controller_layout.check(section), fresh)
    assert placed(drawn, "perform")[SATURATION][1] == [was[0], was[1], controller_layout.GRID, was[3] + 16]


def test_a_card_moved_takes_its_widgets_and_a_second_edit_builds_on_the_first(instrument):
    fresh = instrument[2]
    card = next(w for w, _ in controller_layout.placed(fresh["pages"][0])
                if w["kind"] == controller_layout.CONTAINER and any(c["id"] == SATURATION for c in w["widgets"]))
    before = placed(fresh, "perform")
    x, y, w, h = before[card["id"]][1]
    section, _ = layout_builder.edit(None, fresh, {"do": "move", "page": "perform", "id": card["id"], "frame": [x + 16, y, w, h]})
    sx, sy, sw, sh = before[SATURATION][1]
    section, _ = layout_builder.edit(section, fresh, {"do": "move", "page": "perform", "id": SATURATION,
                                                      "frame": [sx + 16, sy + 8, sw, sh]})
    after = placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")
    assert after[card["id"]][1] == [x + 16, y, w, h]
    assert after[SATURATION][1] == [sx + 16, sy + 8, sw, sh]


def test_a_widget_removed_is_gone_from_its_tabs_and_regenerating_brings_it_back(instrument):
    fresh = instrument[2]
    section, did = layout_builder.edit(None, fresh, {"do": "remove", "page": "perform", "id": SATURATION})
    assert did == "Remove Saturation"
    assert SATURATION not in placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")
    for tab in SIDES[:-1]:
        section, did = layout_builder.edit(section, fresh, {"do": "regenerate", "page": "perform", "tab": tab})
        assert owned(section, "perform")[tab] == controller_layout.GENERATED
    assert did == "Regenerate A2" or did.startswith("Regenerate ")
    assert owned(section, "perform")[SIDES[-1]] == controller_layout.EDITED
    section, _ = layout_builder.edit(section, fresh, {"do": "regenerate", "page": "perform", "tab": None})
    assert not controller_layout.edited(section)
    assert SATURATION in placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")


def test_a_patch_without_a_layout_document_has_none_again_once_nothing_is_edited(instrument):
    fresh = instrument[2]
    section, _ = layout_builder.edit(None, fresh, {"do": "regenerate", "page": "perform", "tab": None})
    assert section is None


def test_a_widget_of_another_page_is_added_as_a_copy_that_plays_the_same(instrument):
    fresh = instrument[2]
    home, source = setup_fader(fresh)
    section, did = layout_builder.edit(None, fresh, {"do": "add", "page": "perform", "from": source["id"], "at": [400, 300]})
    assert did.startswith("Add ") and did != "Add fader"
    assert owned(section, "perform")[None] == controller_layout.EDITED
    assert all(o == controller_layout.GENERATED for s, o in owned(section, "perform").items() if s is not None)
    drawn = placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")
    added, frame = drawn["added/fader/1"]
    assert frame == [400, 300, min(source["frame"][2], 1024 // 3), min(source["frame"][3], 768 // 3)]
    assert (added["kind"], added["bind"], added.get("settings")) == (source["kind"], source["bind"], source.get("settings"))
    section, _ = layout_builder.edit(section, fresh, {"do": "add", "page": "perform", "from": source["id"], "at": [500, 300]})
    assert "added/fader/2" in placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")


def test_what_cant_be_added_yet_says_why(instrument):
    fresh = instrument[2]
    for wid, why in ((SATURATION, "each tab"), (next(w["id"] for w in fresh["pages"][0]["widgets"] if w["kind"] == "container"), "card")):
        with pytest.raises(controller_layout.LayoutDocumentError, match=why):
            layout_builder.edit(None, fresh, {"do": "add", "page": "perform", "from": wid, "at": [0, 0]})
    offered = {w["id"]: w for p in layout_builder.palette(fresh) for w in p["widgets"]}
    assert offered[SATURATION]["why"] and offered[SATURATION]["label"] == "side a s1 color · Saturation"
    assert offered[setup_fader(fresh)[1]["id"]]["why"] == ""


@pytest.mark.parametrize("op, why", [
    ({"do": "move", "page": "nowhere", "id": SATURATION, "frame": [0, 0, 8, 8]}, 'no page "nowhere"'),
    ({"do": "move", "page": "perform", "id": "nothing", "frame": [0, 0, 8, 8]}, 'no widget "nothing"'),
    ({"do": "move", "page": "perform", "id": SATURATION, "frame": [0, 0, "8", 8]}, "4 numbers"),
    ({"do": "add", "page": "perform", "from": "nothing", "at": [0, 0]}, "makes no widget"),
    ({"do": "regenerate", "page": "perform", "tab": "nowhere"}, 'no tab "nowhere"'),
    ({"do": "dance", "page": "perform"}, "no edit 'dance'"),
])
def test_an_edit_that_cant_be_done_says_why(instrument, op, why):
    with pytest.raises(controller_layout.LayoutDocumentError, match=why):
        layout_builder.edit(None, instrument[2], op)


# --- shown by the served layout

def test_an_added_widget_is_drawn_as_a_copy_of_the_generators_control(instrument):
    root, _, fresh = instrument
    home, source = setup_fader(fresh)
    section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": "perform", "from": source["id"], "at": [400, 300]})
    tree, reading = copy.deepcopy(root), {}
    assert layout_tree.arrange(tree, section, None, reading) == []
    perform = next(n for n in tree[5] if layout_tree._name(n) == "perform")
    copied = next(n for n in perform[5] if n[0] == reading["nodes"]["added/fader/1"][0])
    original = every(tree)[reading["nodes"][source["id"]][0]]
    assert copied[4] == original[4] and copied[0] != original[0]            # it plays the same, a control of its own
    width, height = layout_tree._prop(original, "frame")[2:]
    assert layout_tree._prop(copied, "frame") == [400.0, 300.0, min(width, 1024 // 3), min(height, 768 // 3)]
    again = copy.deepcopy(root)
    layout_tree.arrange(again, section, None, second := {})
    assert second["nodes"] == reading["nodes"]                        # the same ids each time it is made


# --- one host's edit mode

def test_an_edit_is_kept_by_the_patch_shown_by_the_served_layout_and_undone(running):
    host, builder = running
    state = builder.begin("tablet")
    assert state["undo"] is None and state["grid"] == controller_layout.GRID and state["notes"] == []
    assert state["names"][SATURATION] == "Saturation"
    _, was = placed(state["doc"], "perform")[SATURATION]
    fader = state["nodes"][SATURATION][0]
    before = layout_tree._prop(every(builder.layout.root)[fader], "frame")
    state = builder.edit("tablet", {"do": "move", "page": "perform", "id": SATURATION, "frame": [was[0] + 40, was[1], was[2], was[3]]})
    assert state["undo"] == "Move Saturation"
    assert placed(state["doc"], "perform")[SATURATION][1][0] == was[0] + 40
    assert controller_layout.edited(host.patch()[controller_layout.FIELD])
    assert layout_tree._prop(every(builder.layout.root)[fader], "frame")[0] == before[0] + 40
    state = builder.edit("tablet", {"do": "undo"})
    assert controller_layout.FIELD not in host.patch() and state["redo"] == "Move Saturation"
    assert placed(state["doc"], "perform")[SATURATION][1] == was
    state = builder.edit("tablet", {"do": "redo"})
    assert placed(state["doc"], "perform")[SATURATION][1][0] == was[0] + 40
    builder.end("tablet")
    assert builder.editor is None


def test_one_page_edits_at_a_time_and_only_while_it_is_allowed(running):
    host, builder = running
    builder.begin("tablet")
    with pytest.raises(ValueError, match="Another controller is editing"):
        builder.begin("phone")
    with pytest.raises(ValueError, match="Another controller is editing"):
        builder.edit("phone", {"do": "undo"})
    builder.end("phone")
    assert builder.editor == "tablet"
    builder.end("tablet")
    with pytest.raises(ValueError, match="Start editing first"):
        builder.edit("phone", {"do": "undo"})
    builder.allowed = lambda: "Video Out is on air"
    with pytest.raises(ValueError, match="on air"):
        builder.begin("phone")
    assert builder.editor is None


# --- over the web controller's socket

@pytest.fixture
def served(running):
    """(host, builder, the web controller serving its layout with it)."""
    host, builder = running
    controller = web_controller.WebController(host, OscServer(host), CODE, builder.layout, builder=builder)
    assert controller.start(0, bind="127.0.0.1"), controller.error
    yield host, builder, controller
    controller.stop()


def test_a_page_edits_over_its_socket_and_every_page_is_sent_the_layout_as_it_left_it(served):
    host, builder, controller = served
    tablet, phone = Page(controller.port), Page(controller.port)
    try:
        for p in (tablet, phone):
            synced(p)
        tablet.send({"edit": "begin"})
        state = tablet.until(lambda m: "editing" in m, timeout=10)["editing"]
        fader = state["nodes"][SATURATION][0]
        _, was = placed(state["doc"], "perform")[SATURATION]
        before = layout_tree._prop(every(builder.layout.root)[fader], "frame")
        phone.send({"edit": "begin"})
        refused = phone.until(lambda m: "editing" in m, timeout=10)
        assert refused["editing"] is None and "Another controller is editing" in refused["error"]
        tablet.send({"edit": {"do": "move", "page": "perform", "id": SATURATION, "frame": [was[0] + 40, was[1], was[2], was[3]]}})
        seen = []
        after = tablet.until(lambda m: seen.append(m) or "editing" in m, timeout=10)
        assert "error" not in after and after["editing"]["undo"] == "Move Saturation"
        # a whole layout, so every control's script starts again as its tab row tells it (a colour, a name's fit)
        sent = [m["layout"] for m in seen if "layout" in m]
        assert sent, "the page wasn't sent the layout as the edit left it before the builder's state"
        assert layout_tree._prop(every(sent[-1]["root"])[fader], "frame")[0] == before[0] + 40
        again = phone.until(lambda m: "update" in m or "layout" in m, timeout=10)
        assert layout_tree._prop(every(again["layout"]["root"])[fader], "frame")[0] == before[0] + 40
        tablet.send({"edit": {"do": "move", "page": "perform", "id": "nothing", "frame": [0, 0, 8, 8]}})
        failed = tablet.until(lambda m: "editing" in m, timeout=10)
        assert 'no widget "nothing"' in failed["error"] and failed["editing"]["undo"] == "Move Saturation"
        tablet.close()                              # a page that goes gives its turn back
        end = time.monotonic() + 5
        while builder.editor is not None and time.monotonic() < end:
            time.sleep(0.02)
        phone.send({"edit": "begin"})
        assert phone.until(lambda m: "editing" in m, timeout=10)["editing"]["undo"] == "Move Saturation"
    finally:
        tablet.close()
        phone.close()


def test_pages_are_told_whether_they_may_edit_and_refused_when_they_may_not(served):
    host, builder, controller = served
    builder.offered = lambda: False
    page = Page(controller.port)
    try:
        assert page.until(lambda m: "hello" in m)["hello"]["edit"] is False
        page.send({"edit": "begin"})
        refused = page.until(lambda m: "editing" in m, timeout=10)
        assert refused["editing"] is None and "Allow editing" in refused["error"]
    finally:
        page.close()


# --- the page's edit mode, in a browser

BUILDER = "window.__lumen.builder"
HUE = "perform/fader/side_a_s1_color/hue_shift"


def drag(b, start, end):
    """A pointer pressed on the edit mode's overlay at `start`, moved to `end` and let go (canvas px)."""
    b.evaluate("""(() => {
      const ov = document.getElementById('eov'), s = document.getElementById('stage').getBoundingClientRect(), k = s.width / 1024;
      const at = (type, [x, y]) => ov.dispatchEvent(new PointerEvent(type, {bubbles: true, cancelable: true, pointerId: 7,
        clientX: s.left + x * k, clientY: s.top + y * k}));
      ov.setPointerCapture = () => {};
      const [a, z] = %s;
      at('pointerdown', a); at('pointermove', [(a[0] + z[0]) / 2, (a[1] + z[1]) / 2]); at('pointermove', z); at('pointerup', z);
    })()""" % json.dumps([start, end]))


@pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
@pytest.mark.skipif(sys.platform != "win32", reason="the page's browser tests run on Windows")
def test_the_page_moves_resizes_removes_and_undoes_a_widget_by_touch(served):
    host, builder, controller = served
    frame = f"(() => {{ const b = {BUILDER}, it = b.items.find(i => i.id === '{HUE}'); return it ? b.frameOf(it) : null; }})()"
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        until_true(b, "document.body.className === 'on' && document.documentElement.classList.contains('can-edit')",
                   why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        assert b.evaluate(f"{BUILDER}.here.page.id + '/' + {BUILDER}.here.tab.id") == "perform/side_a_src1"
        x, y, w, h = b.evaluate(frame)
        node = builder.reading["nodes"][HUE][0]
        served_at = layout_tree._prop(every(builder.layout.root)[node], "frame")
        drag(b, [x + w / 2, y + h / 2], [x + w / 2 + 43, y + h / 2 + 2])              # a move snaps to the 8 px grid
        until_true(b, f"{BUILDER}.state.undo === 'Move Hue shift'", why="the move never came back from the host")
        moved = [round((x + 43) / 8) * 8, round((y + 2) / 8) * 8, w, h]
        assert b.evaluate(frame) == moved and b.evaluate(f"{BUILDER}.selected") == HUE
        assert layout_tree._prop(every(builder.layout.root)[node], "frame")[0] == served_at[0] + moved[0] - x   # the served layout's
        drag(b, [moved[0] + w, moved[1] + h], [moved[0] + w + 17, moved[1] + h - 30])     # by its bottom right corner
        until_true(b, f"{BUILDER}.state.undo === 'Resize Hue shift'", why="the resize never came back")
        right, bottom = round((moved[0] + w + 17) / 8) * 8, round((moved[1] + h - 30) / 8) * 8
        assert b.evaluate(frame) == [moved[0], moved[1], right - moved[0], bottom - moved[1]]
        b.evaluate("document.getElementById('edelete').click()")
        until_true(b, f"{BUILDER}.state.undo === 'Remove Hue shift' && {frame} === null", why="the widget was never removed")
        for _ in range(3):
            b.evaluate("document.getElementById('eundo').click()")
        until_true(b, f"{BUILDER}.state.undo === null && JSON.stringify({frame}) === '{json.dumps([x, y, w, h], separators=(',', ':'))}'",
                   why="Undo never put the widget back")
        assert controller_layout.FIELD not in host.patch()
        b.evaluate("document.getElementById('edone').click()")
        until_true(b, f"!{BUILDER}.on && !document.getElementById('eov')", why="Done never left edit mode")
    end = time.monotonic() + 5
    while builder.editor is not None and time.monotonic() < end:
        time.sleep(0.02)
    assert builder.editor is None
