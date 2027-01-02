"""The builder (scoobiekw/MagicLumenSynth#688; layout_builder.py): what the web controller's edit
mode asks, done to a patch's Layout document, kept by the running patch as a step of its undo
history, and shown by the served layout. On the Performance instrument; skips without an OpenGL
3.3 context (the Host that makes its layout)."""
import copy
import json
import os
import sys
import threading
import time
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from controller_browser import canvas_drag  # noqa: E402
from controller_browser import in_a_browser  # noqa: E402
from controller_browser import until_true  # noqa: E402
from controller_browser import wait_for_the_layout  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth import web_controller  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.served_layout import ServedLayout  # noqa: E402
from lumensynth.touchosc_serve import patch_signature  # noqa: E402
from test_lumensynth_controller_layout import INSTRUMENT  # noqa: E402
from test_lumensynth_controller_layout import document  # noqa: E402
from test_lumensynth_controller_layout import instrument_layout  # noqa: E402
from test_lumensynth_controller_layout import no_devices  # noqa: E402
from test_lumensynth_controller_layout import page as a_page  # noqa: E402
from test_lumensynth_controller_layout import widget  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402
from test_lumensynth_web_controller import CODE  # noqa: E402
from test_lumensynth_web_controller import Page  # noqa: E402
from test_lumensynth_web_controller import synced  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def instrument(ctx, tmp_path_factory):
    return instrument_layout(ctx, tmp_path_factory.mktemp("instrument"))


def signature(h):
    """App.served_touchosc_signature's of a host: what the layout is generated from, then the Layout document."""
    patch = h.patch()
    section = patch.pop(controller_layout.FIELD, None)
    return patch_signature(patch), json.dumps(section, sort_keys=True)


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
            lambda: signature(h), arrange=builder.arrange, generated=lambda sig: sig[:-1])      # as the app's
        builder.layout.refresh()
        yield h, builder


def test_an_edit_arranges_the_layout_kept_and_leaves_it_as_it_was_generated(running):
    h, builder = running
    layout, made = builder.layout, []
    make = layout.make_layout
    layout.make_layout = lambda: made.append(1) or make()
    me = object()
    host_edit = lambda op: builder.edit(me, op)       # noqa: E731
    state = builder.begin(me)
    assert made == [1]                                                   # made afresh as the editing starts
    made.clear()
    kept, read = copy.deepcopy(layout._kept[1]), copy.deepcopy(builder.kept[1].fresh)
    page = next(p for p in state["doc"]["pages"] if p["id"] == "perform")
    fader = placed(state["doc"], "perform")[SATURATION][0]
    to = {"page": page["id"], "id": SATURATION}
    host_edit({"do": "label", **to, "label": "Mine"})
    host_edit({"do": "kind", **to, "kind": "wheel"})
    host_edit({"do": "move", **to, "frame": [600, 300, *fader["frame"][2:]]})
    host_edit({"do": "remove", **to})
    assert not made and builder.kept[0] == layout.generation             # none of them made the layout again
    assert layout._kept[1] == kept and builder.kept[1].fresh == read
    for _ in range(4):
        host_edit({"do": "undo"})
    assert layout.root == touchosc_wire.tree(make())                     # all taken back: as it is generated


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
                for w, _ in controller_layout.placed(p) if w["kind"] == "fader" and not layout_tree.uncopied(w))


def test_a_page_that_has_gone_is_not_given_the_turn(running):
    h, builder = running
    gone, back = types.SimpleNamespace(closed=True), types.SimpleNamespace(closed=False)
    for start in (builder.begin, builder.take):         # it waited behind a slow start, and its socket closed
        with pytest.raises(ValueError, match="gone"):
            start(gone)
        assert builder.editor is None
    builder.begin(back)
    assert builder.editor is back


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
    assert did == "Regenerate B1"
    assert owned(section, "perform")[SIDES[-1]] == controller_layout.EDITED
    section, _ = layout_builder.edit(section, fresh, {"do": "regenerate", "page": "perform", "tab": None})
    assert section is None                          # nothing edited: the patch has no section again


def test_a_widget_dragged_off_the_canvas_is_kept_on_it(instrument):
    fresh = instrument[2]
    _, was = placed(fresh, "perform")[SATURATION]
    section, _ = layout_builder.edit(None, fresh, {"do": "move", "page": "perform", "id": SATURATION, "frame": [5000, -300, was[2], was[3]]})
    assert placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")[SATURATION][1] == [1024 - was[2], 0, was[2], was[3]]
    section, _ = layout_builder.edit(None, fresh, {"do": "move", "page": "perform", "id": SATURATION, "frame": [0, 0, 4000, 4000]})
    assert placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")[SATURATION][1] == [0, 0, 1024, 768]


EDGES = ["side_a_edges", "side_b_edges"]
DELAY = "perform/container/side_a_delay"                # a card both Edges tabs show


def one_tab_edited(fresh, tab):
    """The instrument's section with Perform's `tab` edited alone, nothing moved: a widget it
    shares with another tab is two now, the other tab's with "~" after its id."""
    doc = copy.deepcopy(fresh)
    controller_layout.mark_edited(doc["pages"][0], [tab])
    return controller_layout.stored(controller_layout.check(doc))


def test_an_edit_to_a_widget_is_one_to_every_part_of_it_when_its_tabs_were_edited_apart(instrument):
    """Both controllers have one control for a widget, whatever tabs show it: when one of its tabs
    was edited alone, moving or removing it does so on the other tab too, and both show it."""
    root, _, fresh = instrument
    section = one_tab_edited(fresh, EDGES[0])
    parts = placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")
    assert DELAY in parts and DELAY + "~" in parts and owned(section, "perform")[EDGES[1]] == controller_layout.GENERATED
    x, y, w, h = parts[DELAY][1]
    moved, _ = layout_builder.edit(section, fresh, {"do": "move", "page": "perform", "id": DELAY, "frame": [x + 16, y + 8, w, h]})
    assert [owned(moved, "perform")[t] for t in EDGES] == [controller_layout.EDITED] * 2
    now = placed(controller_layout.drawn(controller_layout.check(moved), fresh), "perform")
    assert now[DELAY][1] == now[DELAY + "~"][1] == [x + 16, y + 8, w, h]
    tree, reading = copy.deepcopy(root), {}
    assert layout_tree.arrange(tree, moved, None, reading) == []        # the one control stands there
    card = every(tree)[reading["nodes"][DELAY][0]]
    was = every(root)[reading["nodes"][DELAY][0]]
    assert layout_tree._prop(card, "frame")[:2] == [v + d for v, d in zip(layout_tree._prop(was, "frame")[:2], (16, 8))]
    gone, _ = layout_builder.edit(section, fresh, {"do": "remove", "page": "perform", "id": DELAY})
    assert not [i for i in placed(controller_layout.drawn(controller_layout.check(gone), fresh), "perform") if i.rstrip("~") == DELAY]
    tree, reading = copy.deepcopy(root), {}
    assert layout_tree.arrange(tree, gone, None, reading) == []
    assert card[0] not in every(tree)


def test_an_edit_to_a_widget_in_a_card_is_kept_when_the_card_shows_on_more_tabs_than_it(instrument):
    """A card is kept whole, so an edit to one of its widgets is one to every tab the card shows
    on: here a card every tab shows, with a fader only the four sides' tabs play."""
    fresh = copy.deepcopy(instrument[2])
    page = fresh["pages"][0]
    card = next(w for w in page["widgets"] if w["kind"] == controller_layout.CONTAINER and any(c["id"] == SATURATION for c in w["widgets"]))
    del card["tabs"]
    for w in card["widgets"]:
        w.pop("tabs", None)
    controller_layout.check(fresh)
    scopes = controller_layout.scopes(page)
    assert scopes[card["id"]] == [None] and scopes[SATURATION] == SIDES
    _, was = placed(fresh, "perform")[SATURATION]
    section, _ = layout_builder.edit(None, fresh, {"do": "move", "page": "perform", "id": SATURATION, "frame": [was[0] + 16, was[1], was[2], was[3]]})
    assert owned(section, "perform")[None] == controller_layout.EDITED
    assert placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")[SATURATION][1][0] == was[0] + 16
    section, _ = layout_builder.edit(section, fresh, {"do": "remove", "page": "perform", "id": SATURATION})
    assert SATURATION not in placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")


def test_a_move_to_where_the_widget_stands_is_refused_and_a_newer_apps_section_is_never_edited(instrument):
    fresh = instrument[2]
    _, was = placed(fresh, "perform")[SATURATION]
    with pytest.raises(controller_layout.LayoutDocumentError, match="stands there already"):
        layout_builder.edit(None, fresh, {"do": "move", "page": "perform", "id": SATURATION, "frame": was})
    newer = {**controller_layout.stored(copy.deepcopy(fresh)), "version": controller_layout.VERSION + 1}
    with pytest.raises(controller_layout.LayoutDocumentError, match="newer"):
        layout_builder.edit(newer, fresh, {"do": "remove", "page": "perform", "id": SATURATION})


def test_a_section_that_holds_something_of_the_users_is_kept_when_nothing_is_edited(instrument):
    """A page's title the user gave lives in the section's stub: regenerating the page keeps it."""
    fresh = instrument[2]
    section, _ = layout_builder.edit(None, fresh, {"do": "remove", "page": "perform", "id": SATURATION})
    section["pages"][0].update(title="Play", set=["title"])
    section, _ = layout_builder.edit(section, fresh, {"do": "regenerate", "page": "perform", "tab": None})
    assert section is not None and not controller_layout.edited(section) and section["pages"][0]["title"] == "Play"


def test_a_tab_the_generator_no_longer_makes_doesnt_hold_the_rest_of_its_page_back(instrument):
    """A made-up case: the document keeps an edited tab the generator has dropped. What every tab
    shows is still one control on the tabs both have, so a move of it is served."""
    root, _, fresh = instrument
    doc = copy.deepcopy(fresh)
    page = doc["pages"][0]
    page["tabs"].append({**page["tabs"][-1], "id": "dropped", "label": "Old"})
    controller_layout.mark_edited(page, ["dropped"])
    section = controller_layout.stored(controller_layout.check(doc))
    scopes = controller_layout.scopes(fresh["pages"][0])
    strip = next(w for w in fresh["pages"][0]["widgets"] if scopes[w["id"]] == [None] and w["kind"] == "fader")
    x, y, w, h = placed(fresh, "perform")[strip["id"]][1]
    section, _ = layout_builder.edit(section, fresh, {"do": "move", "page": "perform", "id": strip["id"], "frame": [x, y - 16, w, h]})
    tree, reading = copy.deepcopy(root), {}
    notes = layout_tree.arrange(tree, section, None, reading)
    assert not [n for n in notes if "differs" in n]
    node = reading["nodes"][strip["id"]][0]
    assert layout_tree._prop(every(tree)[node], "frame")[1] == layout_tree._prop(every(root)[node], "frame")[1] - 16


def test_a_patch_without_a_layout_document_has_none_again_once_nothing_is_edited(instrument):
    fresh = instrument[2]
    section, _ = layout_builder.edit(None, fresh, {"do": "regenerate", "page": "perform", "tab": None})
    assert section is None
    section, _ = layout_builder.edit(None, fresh, {"do": "remove", "page": "perform", "id": SATURATION})
    section, _ = layout_builder.edit(section, fresh, {"do": "regenerate", "page": "perform", "tab": None})
    assert section is None                          # edited, then regenerated: none either


def test_a_widget_of_another_page_is_added_as_a_copy_that_plays_the_same(instrument):
    fresh = instrument[2]
    home, source = setup_fader(fresh)
    section, did = layout_builder.edit(None, fresh, {"do": "add", "page": "perform", "from": source["id"], "at": [400, 300]})
    assert did.startswith("Add ") and did != "Add fader"
    assert owned(section, "perform")[None] == controller_layout.EDITED
    assert all(o == controller_layout.GENERATED for s, o in owned(section, "perform").items() if s is not None)
    drawn = placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")
    (first, (added, frame)), = ((i, at) for i, at in drawn.items() if i.startswith("added/fader/"))
    assert source["frame"][3] > 256 and frame == [400, 300, source["frame"][2], 256]    # a third of the canvas at most
    assert (added["kind"], added["bind"], added.get("settings")) == (source["kind"], source["bind"], source.get("settings"))
    section, _ = layout_builder.edit(section, fresh, {"do": "add", "page": "perform", "from": source["id"], "at": [500, 300]})
    both = [i for i in placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform") if i.startswith("added/fader/")]
    assert len(both) == 2 and first in both         # each has an id of its own, and keeps it


def setup_card(fresh):
    """A module's card of a Setup page, each of its controls playing one thing: (its page's id, the container)."""
    return next((p["id"], w) for p in fresh["pages"] if p["menu"] == "setup" and "tabs" not in p
                for w in p["widgets"] if w["kind"] == "container" and not layout_tree.uncopied(w))


def test_a_modules_card_is_added_whole_with_a_widget_for_each_of_its_controls(instrument):
    fresh = instrument[2]
    _, source = setup_card(fresh)
    section, did = layout_builder.edit(None, fresh, {"do": "add", "page": "perform", "from": source["id"], "at": [2000, 40]})
    name = source["id"].rsplit("/", 1)[1].replace("_", " ").capitalize()
    assert did == f"Add {name}"
    drawn = placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")
    (cid, (card, frame)), = ((i, at) for i, at in drawn.items() if i.startswith("added/container/"))
    assert frame == [1024 - source["frame"][2], 40, *source["frame"][2:]]              # whole, as big as it is, kept on the canvas
    assert card["label"] == name and card["settings"] == {**source["settings"], "of": source["id"]}
    assert [(w["kind"], w["frame"], w.get("bind"), w.get("settings")) for w in card["widgets"]] == \
           [(w["kind"], w["frame"], w.get("bind"), w.get("settings")) for w in source["widgets"]]
    ids = [w["id"] for w in card["widgets"]]
    assert all(i.startswith(f"added/{w['kind']}/") for i, w in zip(ids, card["widgets"])) and len(set(ids)) == len(ids)
    # its controls are then edited singly, and the card goes with what is left of them
    section, did = layout_builder.edit(section, fresh, {"do": "remove", "page": "perform", "id": ids[0]})
    section, did = layout_builder.edit(section, fresh, {"do": "remove", "page": "perform", "id": cid})
    assert did == f"Remove {name}"
    assert not [i for i in placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform") if i.startswith("added/")]
    offered = {w["id"]: w for p in layout_builder.palette(fresh) for w in p["widgets"]}
    assert offered[source["id"]] == {"id": source["id"], "label": f"{name.lower()} · the whole card", "kind": "container", "why": "",
                                     "plays": [], "colour": source["colour"]}


def test_a_made_up_card_is_added_with_its_heading_and_one_whose_control_cant_be_says_which():
    inner = [widget("gain", frame=(8, 32, 48, 200), bind={"address": "/lumensynth/made/gain"}),
             widget("head", kind="label", frame=(8, 4, 100, 20), settings={"text": "Made", "size": 14})]
    tabbed = [widget("each", frame=(8, 32, 48, 200), bind={"address": {"a": "/lumensynth/one/gain", "b": "/lumensynth/two/gain"}})]
    fresh = document(a_page(id="p", tabs=[{"id": "a", "label": "A"}, {"id": "b", "label": "B"}], widgets=[widget("p/container/made", kind="container", frame=(16, 64, 120, 240), settings={"card": True}, widgets=inner),
                                             widget("p/container/sides", kind="container", frame=(200, 64, 120, 240), settings={"card": True}, widgets=tabbed)]),
                     a_page(id="q", title="Other"))
    for p in fresh["pages"]:
        p.update(ownership="generated", source=p["id"])
    section, did = layout_builder.edit(None, fresh, {"do": "add", "page": "q", "from": "p/container/made", "at": [40, 80]})
    assert did == "Add Made"
    (card, frame), = (at for i, at in placed(section, "q").items() if i.startswith("added/container/"))
    assert frame == [40, 80, 120, 240] and [w["kind"] for w in card["widgets"]] == ["fader", "label"]
    with pytest.raises(controller_layout.LayoutDocumentError, match="Sides: a control on this card can only be added to its own page"):
        layout_builder.edit(None, fresh, {"do": "add", "page": "q", "from": "p/container/sides", "at": [0, 0]})


def test_a_card_resized_scales_its_widgets_with_it_and_moved_takes_them_as_they_are(instrument):
    inner = [widget("gain", frame=(8, 32, 48, 200), bind={"address": "/lumensynth/made/gain"}),
             widget("deep", kind="container", frame=(64, 32, 48, 200), widgets=[widget("pan", frame=(8, 8, 32, 96), bind={"address": "/lumensynth/made/pan"})]),
             widget("head", kind="label", frame=(8, 4, 100, 20), settings={"text": "Made", "size": 14})]
    fresh = made_up(widget("card", kind="container", frame=(16, 64, 120, 240), settings={"card": True}, widgets=inner))
    section, did = layout_builder.edit(None, fresh, {"do": "move", "page": "p", "id": "card", "frame": [200, 64, 120, 240]})
    assert did == "Move Card" and [w["frame"] for w in placed(section, "p")["card"][0]["widgets"]] == [w["frame"] for w in inner]
    section, did = layout_builder.edit(section, fresh, {"do": "move", "page": "p", "id": "card", "frame": [200, 64, 240, 120]})
    assert did == "Resize Card"
    now = placed(section, "p")
    assert [now[i][0]["frame"] for i in ("gain", "deep", "pan", "head")] == [[16, 16, 96, 100], [128, 16, 96, 100], [16, 4, 64, 48], [16, 2, 200, 10]]
    section, _ = layout_builder.edit(section, fresh, {"do": "move", "page": "p", "id": "card", "frame": [200, 64, 8, 8]})
    assert all(min(now[2:]) >= 1 for _, now in placed(section, "p").values())          # however small: every widget still has a size
    # on the instrument: a Setup page's card, added to the Perform page and made a quarter the size, its controls in it still
    _, source = setup_card(instrument[2])
    section, _ = layout_builder.edit(None, instrument[2], {"do": "add", "page": "perform", "from": source["id"], "at": [8, 40]})
    card = next(w for w in section["pages"][0]["widgets"] if w["id"].startswith("added/container/"))
    width, height = card["frame"][2] // 2, card["frame"][3] // 2
    section, _ = layout_builder.edit(section, instrument[2], {"do": "move", "page": "perform", "id": card["id"], "frame": [8, 40, width, height]})
    small = next(w for w in section["pages"][0]["widgets"] if w["id"] == card["id"])
    assert all(0 <= x and 0 <= y and x + w <= width + 1 and y + h <= height + 1 for x, y, w, h in (w["frame"] for w in small["widgets"]))


def test_what_follows_a_pages_tabs_is_added_there_and_says_why_nowhere_else(instrument):
    fresh = instrument[2]
    card = next(w["id"] for w in fresh["pages"][0]["widgets"] if w["kind"] == "container")
    other = setup_fader(fresh)[0]
    for wid in (SATURATION, card):
        section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": "perform", "from": wid, "at": [0, 0]})
        source, made = placed(fresh, "perform")[wid][0], next(w for i, (w, _) in placed(section, "perform").items() if i.startswith("added/"))
        assert made.get("bind") == source.get("bind") and made["settings"]["of"] == wid
        with pytest.raises(controller_layout.LayoutDocumentError, match="only be added to its own page"):
            layout_builder.edit(None, fresh, {"do": "add", "page": other, "from": wid, "at": [0, 0]})
    offered = {w["id"]: w for p in layout_builder.palette(fresh) for w in p["widgets"]}
    assert offered[SATURATION]["why"] and offered[SATURATION]["label"] == "side a s1 color · Saturation"
    assert offered[setup_fader(fresh)[1]["id"]]["why"] == ""


# --- a control changed: its direction (docs/controller-layout-document.md "Changing a control")

def made_up(*widgets):
    """A document of one generated page holding `widgets`, as a generator might make it: no
    instrument's shapes."""
    return document(a_page(ownership=controller_layout.GENERATED, source="perform", widgets=list(widgets)))


def test_a_fader_turned_lies_across_about_its_centre_and_a_second_turn_stands_it_up(instrument):
    fresh = instrument[2]
    _, (x, y, w, h) = placed(fresh, "perform")[SATURATION]
    section, did = layout_builder.edit(None, fresh, {"do": "turn", "page": "perform", "id": SATURATION})
    assert did == "Turn Saturation"
    assert {s for s, o in owned(section, "perform").items() if o == controller_layout.EDITED} == set(SIDES)
    turned, at = placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")[SATURATION]
    assert turned["settings"]["orientation"] == "horizontal" and at[2:] == [h, w]
    assert at[0] % 8 == 0 and at[1] % 8 == 0 and 0 <= at[0] <= 1024 - h and 0 <= at[1] <= 768 - w    # on the grid and the canvas
    section, _ = layout_builder.edit(section, fresh, {"do": "turn", "page": "perform", "id": SATURATION})
    back, at = placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")[SATURATION]
    assert "orientation" not in back.get("settings", {}) and at[2:] == [w, h]
    assert back["bind"] == placed(fresh, "perform")[SATURATION][0]["bind"]


def test_a_turned_control_is_kept_on_the_canvas_and_a_tab_row_turns_too():
    fresh = made_up(widget("mid", frame=(403, 300, 42, 248), bind={"address": "/lumensynth/made/mid"}),
                    widget("edge", frame=(976, 64, 48, 248), bind={"address": "/lumensynth/made/up"}, label="Wobble"),
                    widget("low", frame=(8, 740, 400, 24), bind={"address": "/lumensynth/made/low"},
                           settings={"orientation": "horizontal", "double_tap": "reset"}),
                    widget("row", kind="tab_row", frame=(8, 8, 1008, 48), settings={"tabs": []}),
                    widget("press", kind="button", frame=(500, 300, 48, 48), bind={"address": "/lumensynth/made/go"}))
    section, did = layout_builder.edit(None, fresh, {"do": "turn", "page": "p", "id": "mid"})
    assert did == "Turn Mid" and placed(section, "p")["mid"][1] == [304, 400, 248, 42]      # about its centre (424, 424), on the grid
    section, did = layout_builder.edit(section, fresh, {"do": "turn", "page": "p", "id": "edge"})
    turned = placed(section, "p")
    assert did == "Turn Wobble" and turned["edge"][1] == [776, 168, 248, 48]        # at the right edge: moved in
    section, _ = layout_builder.edit(section, fresh, {"do": "turn", "page": "p", "id": "low"})
    low = placed(section, "p")["low"]
    assert low[1] == [200, 368, 24, 400] and low[0]["settings"] == {"double_tap": "reset"}     # up from the bottom edge
    section, did = layout_builder.edit(section, fresh, {"do": "turn", "page": "p", "id": "row"})
    row = placed(section, "p")["row"]
    assert did == "Turn Tab row" and row[0]["settings"]["orientation"] == "vertical"
    assert row[1] == [488, 0, 48, 768]                                  # no longer than the canvas is high
    section, _ = layout_builder.edit(section, fresh, {"do": "turn", "page": "p", "id": "row"})
    assert "orientation" not in placed(section, "p")["row"][0]["settings"]
    with pytest.raises(controller_layout.LayoutDocumentError, match="Go has no direction to turn"):
        layout_builder.edit(section, fresh, {"do": "turn", "page": "p", "id": "press"})


# --- a control changed: its kind

def test_a_faders_kind_is_swapped_for_another_that_plays_a_number_and_back(instrument):
    fresh = instrument[2]
    was, at = placed(fresh, "perform")[SATURATION]
    section, did = layout_builder.edit(None, fresh, {"do": "kind", "page": "perform", "id": SATURATION, "kind": "zoom_rocker"})
    assert did == "Make Saturation a zoom rocker"
    assert {s for s, o in owned(section, "perform").items() if o == controller_layout.EDITED} == set(SIDES)
    now, stands = placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")[SATURATION]
    assert now["kind"] == "zoom_rocker" and stands == at
    assert [now.get(k) for k in ("bind", "label", "colour")] == [was.get(k) for k in ("bind", "label", "colour")]
    assert now["settings"] == {"step": 0.05, "repeat": 0.1}             # the new kind's, as it is made
    with pytest.raises(controller_layout.LayoutDocumentError, match="Saturation is a zoom rocker already"):
        layout_builder.edit(section, fresh, {"do": "kind", "page": "perform", "id": SATURATION, "kind": "zoom_rocker"})
    section, did = layout_builder.edit(section, fresh, {"do": "kind", "page": "perform", "id": SATURATION, "kind": "fader"})
    back, _ = placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform")[SATURATION]
    assert did == "Make Saturation a fader" and back == was


def test_a_swap_keeps_what_the_new_kind_has_and_refuses_a_kind_that_plays_something_else():
    fresh = made_up(widget("w", frame=(400, 300, 200, 48), bind={"address": "/lumensynth/made/up"}, label="Wobble",
                           colour={"role": "master"}, settings={"orientation": "horizontal", "double_tap": "reset", "step": 0.2}),
                    widget("sprung", bind={"address": "/lumensynth/made/focus"}, settings={"spring": True}),
                    widget("press", kind="button", frame=(500, 400, 48, 48), bind={"address": "/lumensynth/made/go"}, settings={"mode": "toggle"}),
                    widget("pad", kind="xy", frame=(600, 400, 96, 96), bind={"x": "/lumensynth/made/x", "y": "/lumensynth/made/y"}),
                    widget("words", kind="label", frame=(700, 400, 96, 24), settings={"text": "Words"}))
    section, _ = layout_builder.edit(None, fresh, {"do": "kind", "page": "p", "id": "w", "kind": "zoom_rocker"})
    rocker = placed(section, "p")["w"][0]
    assert (rocker["label"], rocker["colour"], rocker["bind"]) == ("Wobble", {"role": "master"}, {"address": "/lumensynth/made/up"})
    assert rocker["settings"] == {"step": 0.2, "repeat": 0.1}           # the step it carried; a rocker has no direction
    for wid, kind, why in (("w", "button", "Wobble plays a number: it can be a fader, a wheel or a zoom rocker, not a button"),
                           ("w", "teapot", "not a teapot"),
                           ("sprung", "zoom_rocker", "Focus springs back when let go: it stays a fader"),
                           ("press", "fader", "no other kind plays what a button does"),
                           ("pad", "fader", "no other kind plays what an XY pad does"),
                           ("words", "fader", "no other kind plays what a label does")):
        with pytest.raises(controller_layout.LayoutDocumentError, match=why):
            layout_builder.edit(section, fresh, {"do": "kind", "page": "p", "id": wid, "kind": kind})
    forms = layout_builder.forms
    assert [f["label"] for f in forms(rocker)] == ["Fader", "Wheel"] and forms(placed(fresh, "p")["press"][0]) == []
    again, _ = layout_builder.edit(section, fresh, {"do": "kind", "page": "p", "id": "w", "kind": "fader"})
    assert placed(again, "p")["w"][0]["settings"] == {"orientation": "horizontal", "double_tap": "reset"}   # a rocker has no direction: as it lies
    section, did = layout_builder.edit(None, fresh, {"do": "kind", "page": "p", "id": "w", "kind": "wheel"})
    wheel = placed(section, "p")["w"]
    assert did == "Make Wobble a wheel" and wheel[1] == [400, 300, 200, 48]
    assert wheel[0]["settings"] == {"orientation": "horizontal", "double_tap": "reset", "sensitivity": 0.5}    # its direction and reset go with it
    section, did = layout_builder.edit(section, fresh, {"do": "turn", "page": "p", "id": "w"})                  # a wheel turns as a fader does
    assert did == "Turn Wobble" and placed(section, "p")["w"][1] == [480, 224, 48, 200]
    assert placed(section, "p")["w"][0]["settings"] == {"double_tap": "reset", "sensitivity": 0.5}
    controller_layout.check(section)
    assert forms(placed(fresh, "p")["sprung"][0]) == [] and forms(placed(fresh, "p")["pad"][0]) == []


def test_a_choice_is_a_row_or_a_grid_of_so_many_columns():
    modes = {"labels": "names", "choices": ["alpha", "mask", "add", "screen", "darken", "lighten"]}
    fresh = made_up(widget("mode", kind="choice", frame=(8, 300, 600, 44), bind={"address": "/lumensynth/made/mode"}, label="Mode", settings=modes),
                    widget("input", kind="choice", frame=(8, 400, 600, 44), bind={"address": "/lumensynth/made/input"},
                           settings={"labels": "inputs", "steps": 6}))
    mode = placed(fresh, "p")["mode"][0]
    assert [(f["label"], f.get("columns")) for f in layout_builder.forms(mode) if not f.get("popout")] == [("Fit in 3 × 2", 3), ("Fit in 2 × 3", 2), ("Column, 1 × 6", 1)]
    section, did = layout_builder.edit(None, fresh, {"do": "kind", "page": "p", "id": "mode", "kind": "choice", "columns": 3})
    grid = placed(section, "p")["mode"][0]
    assert did == "Make Mode a grid" and grid["settings"] == {**modes, "columns": 3} and grid["kind"] == "choice"
    assert grid["frame"] == [8, 300, 300, 90]                           # its steps as big as they were: two lines of three, 2 apart
    assert [(f["label"], f.get("columns")) for f in layout_builder.forms(grid) if not f.get("popout")] == [("Row, 6 × 1", None), ("Fit in 2 × 3", 2), ("Column, 1 × 6", 1)]
    with pytest.raises(controller_layout.LayoutDocumentError, match="Mode is a grid 3 across already"):
        layout_builder.edit(section, fresh, {"do": "kind", "page": "p", "id": "mode", "kind": "choice", "columns": 3})
    section, did = layout_builder.edit(section, fresh, {"do": "kind", "page": "p", "id": "mode", "kind": "choice"})
    assert did == "Make Mode a row" and placed(section, "p")["mode"][0]["settings"] == modes
    assert placed(section, "p")["mode"][0]["frame"] == [8, 300, 600, 44]
    wide = made_up(widget("mode", kind="choice", frame=(900, 700, 120, 60), bind={"address": "/lumensynth/made/mode"},
                          settings={**modes, "choices": modes["choices"] + ["glow"], "columns": 2}))
    row = placed(layout_builder.edit(None, wide, {"do": "kind", "page": "p", "id": "mode", "kind": "choice"})[0], "p")["mode"]
    assert row[1] == [604, 700, 420, 14]                                # four lines (2, 2, 2 and the odd one): kept on the canvas
    with pytest.raises(controller_layout.LayoutDocumentError, match="Input's steps are a Router's inputs, as many as it offers: it is a row or a column"):
        layout_builder.edit(section, fresh, {"do": "kind", "page": "p", "id": "input", "kind": "choice", "columns": 2})
    assert layout_builder.forms(placed(fresh, "p")["input"][0]) == [{"kind": "choice", "label": "Column", "columns": 1}]
    for columns in (0, -1, 2.5, "3", 9, True, 6):                         # 6 across is one line: a row
        with pytest.raises(controller_layout.LayoutDocumentError, match="columns"):
            layout_builder.edit(section, fresh, {"do": "kind", "page": "p", "id": "mode", "kind": "choice", "columns": columns})
    # a grid is more than one line, offered at the fewest columns that hold its steps; steps that aren't names or a list stay a row
    few = made_up(widget("four", kind="choice", frame=(8, 300, 400, 44), bind={"address": "/lumensynth/made/four"}, settings={"labels": "names", "choices": list("abcd")}),
                  widget("three", kind="choice", frame=(8, 400, 300, 44), bind={"address": "/lumensynth/made/three"}, label="Three",
                         settings={"labels": "names", "choices": list("abc")}),
                  widget("count", kind="choice", frame=(8, 500, 300, 44), bind={"address": "/lumensynth/made/count"}, label="Count",
                         settings={"labels": "numbers", "choices": list("1234567")}),
                  widget("bare", kind="choice", frame=(8, 600, 300, 44), bind={"address": "/lumensynth/made/bare"}, settings={"labels": "names", "steps": 6}))
    offered = {wid: [f.get("columns") for f in layout_builder.forms(w) if not f.get("popout")] for wid, (w, _) in placed(few, "p").items()}
    assert offered == {"four": [2, 1], "three": [2, 1], "count": [1], "bare": [1]}             # a column whatever its steps are
    for wid, columns, why in (("four", 4, "columns"), ("three", 3, "columns"), ("count", 3, "Count's steps aren't names: it is a row or a column"), ("bare", 2, "columns")):
        with pytest.raises(controller_layout.LayoutDocumentError, match=why):
            layout_builder.edit(None, few, {"do": "kind", "page": "p", "id": wid, "kind": "choice", "columns": columns})


def test_a_choice_is_a_dropdown_from_its_kind_and_a_row_again(running):
    """Kind offers a choice as one button that opens its choices (the maintainer, 2026-12-25), drawn
    with its panel over the page wherever it is moved to, and back; not one of two choices."""
    h, builder = running
    me = object()
    state = builder.begin(me)
    wid = next(i for i, (w, _) in placed(state["doc"], "perform").items() if w["kind"] == "choice"
               and isinstance(w["bind"]["address"], str) and len(w["settings"].get("choices") or []) > 2 and not w["settings"].get("popout"))
    was, to = placed(state["doc"], "perform")[wid][0], {"page": "perform", "id": wid}
    assert {"kind": "choice", "label": "Dropdown", "popout": True} in layout_builder.forms(was)
    assert not any(f.get("popout") for f in layout_builder.forms({**was, "settings": {**was["settings"], "choices": ["a", "b"]}}))

    def drawn():
        found = [n for n in every(builder.layout.root).values() if layout_tree._name(n).endswith("_picker_panel")
                 and any(was["bind"]["address"] in (layout_tree._prop(k, "tag") or "").split() for k in n[5])]
        return found
    assert not drawn()
    builder.edit(me, {"do": "kind", **to, "kind": "choice", "popout": True})
    assert len(drawn()) == 1
    builder.edit(me, {"do": "move", **to, "frame": [40, 80, 160, 70]})
    panel, = drawn()
    button = next(n for n in every(builder.layout.root).values() if layout_tree._prop(n, "tag") == layout_tree._name(panel) and n not in panel[5])
    assert layout_tree._rect(button)[2:] == [160, 70] and layout_tree._rect(panel)[:2] == [0, 0] and panel[5]
    assert sorted(c for k in panel[5] if layout_tree._TYPES[k[1]] == "RADIO" for c in layout_tree._words(k)[2:]) == sorted(was["settings"]["choices"])
    with pytest.raises(layout_builder.Error, match="already"):
        builder.edit(me, {"do": "kind", **to, "kind": "choice", "popout": True})
    with pytest.raises(layout_builder.Error, match="is a dropdown: it has no way to turn"):
        builder.edit(me, {"do": "turn", **to})
    with pytest.raises(layout_builder.Error, match="make it a row or a column first"):
        builder.edit(me, {"do": "kind", **to, "kind": "choice", "columns": 2})
    builder.edit(me, {"do": "kind", **to, "kind": "choice", "columns": 1})
    assert not drawn()
    # a dropdown moved keeps its names: its mirror's Bypass finds the choices by them (SWITCHED_SCRIPT)
    fold = {"page": "perform", "id": "perform/choice/mirror1/mirror"}
    x, y, w, high = placed(state["doc"], "perform")[fold["id"]][0]["frame"]
    builder.edit(me, {"do": "move", **fold, "frame": [x, y, w - 8, high]})
    called = {layout_tree._name(n) for n in every(builder.layout.root).values()}
    assert {"mirror1_mirror", "mirror1_mirror_picker", "mirror1_mirror_picker_panel", "mirror1_mirror_picked"} <= called
    assert not any("picker_picker" in n for n in called)


def test_a_row_of_buttons_turns_to_a_column_and_fits_the_grids_that_hold_its_steps():
    """The user, 2026-12-22: "rotation of button groups too, a 10x1 should be viewable as a 1x10. Perhaps also allow a
    'Fit inside 5x2 matrix'"."""
    ten = {"labels": "names", "choices": [f"c{i}" for i in range(10)]}
    fresh = made_up(widget("pick", kind="choice", frame=(200, 360, 640, 48), bind={"address": "/lumensynth/made/pick"}, label="Pick", settings=ten),
                    widget("input", kind="choice", frame=(8, 64, 560, 40), bind={"address": "/lumensynth/made/input"}, label="Input",
                           settings={"labels": "inputs", "steps": 7}),
                    widget("go", kind="button", frame=(900, 64, 64, 64), bind={"address": "/lumensynth/made/go"}, label="Go"))
    assert "choice" in layout_builder.TURNS
    pick = placed(fresh, "p")["pick"][0]
    assert [(f["label"], f.get("columns")) for f in layout_builder.forms(pick) if not f.get("popout")] == \
           [("Fit in 5 × 2", 5), ("Fit in 4 × 3", 4), ("Fit in 3 × 4", 3), ("Fit in 2 × 5", 2), ("Column, 1 × 10", 1)]       # 10 × 1 is what it is
    turn = {"do": "turn", "page": "p", "id": "pick"}
    section, did = layout_builder.edit(None, fresh, turn)
    column, frame = placed(section, "p")["pick"]
    assert did == "Turn Pick" and column["settings"] == {**ten, "columns": 1}
    assert frame == [496, 64, 48, 640]                                  # 10 × 1 as 1 × 10: its width and height change places about its centre
    assert [(f["label"], f.get("columns")) for f in layout_builder.forms(column) if not f.get("popout")][0] == ("Row, 10 × 1", None)
    section, did = layout_builder.edit(section, fresh, turn)
    assert placed(section, "p")["pick"] == (pick, [200, 360, 640, 48])   # and back: a row again, where it was
    section, did = layout_builder.edit(None, fresh, {"do": "kind", "page": "p", "id": "pick", "kind": "choice", "columns": 5})
    grid, frame = placed(section, "p")["pick"]
    assert did == "Make Pick a grid" and frame == [200, 360, 320, 98]   # 5 × 2: its steps the size they were, 2 apart
    section, did = layout_builder.edit(section, fresh, turn)             # a grid turned: 5 × 2 as 2 × 5
    turned, frame = placed(section, "p")["pick"]
    assert turned["settings"]["columns"] == 2 and frame == [312, 248, 98, 320]
    section, did = layout_builder.edit(section, fresh, {"do": "kind", "page": "p", "id": "pick", "kind": "choice", "columns": 1})
    assert did == "Make Pick a column" and placed(section, "p")["pick"][0]["settings"]["columns"] == 1
    # 17 steps, 9 × 2 turned: 9 lines of 2, the last cell empty (the user, 2026-12-22)
    many = made_up(widget("pick", kind="choice", frame=(8, 64, 850, 40), bind={"address": "/lumensynth/made/pick"},
                          settings={"labels": "names", "choices": [f"c{i}" for i in range(17)]}))
    section, _ = layout_builder.edit(None, many, {"do": "kind", "page": "p", "id": "pick", "kind": "choice", "columns": 9})
    section, _ = layout_builder.edit(section, many, turn)
    assert placed(section, "p")["pick"][0]["settings"]["columns"] == 2 and controller_layout.lines(17, 2) == [2] * 8 + [1]
    # a Router's inputs, as many as it offers: a row or a column
    section, did = layout_builder.edit(None, fresh, {"do": "turn", "page": "p", "id": "input"})
    assert did == "Turn Input" and placed(section, "p")["input"][0]["settings"] == {"labels": "inputs", "steps": 7, "columns": 1}
    assert placed(section, "p")["input"][1] == [272, 0, 40, 560]         # kept on the canvas
    with pytest.raises(controller_layout.LayoutDocumentError, match="Go has no direction to turn: a fader, a wheel, a row of buttons or a tab row has"):
        layout_builder.edit(None, fresh, {"do": "turn", "page": "p", "id": "go"})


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
    added = next(i for i in reading["nodes"] if isinstance(i, str) and i.startswith("added/fader/"))
    copied = next(n for n in perform[5] if n[0] == reading["nodes"][added][0])
    original = every(tree)[reading["nodes"][source["id"]][0]]
    assert copied[4] == original[4] and copied[0] != original[0]            # it plays the same, a control of its own
    width, height = layout_tree._prop(original, "frame")[2:]
    assert height > 256 and layout_tree._prop(copied, "frame") == [400.0, 300.0, width, 256.0]
    again = copy.deepcopy(root)
    layout_tree.arrange(again, section, None, second := {})
    assert second["nodes"] == reading["nodes"]                        # the same ids each time it is made


def test_an_added_fader_turned_is_served_lying_across(instrument):
    root, _, fresh = instrument
    home, source = setup_fader(fresh)
    section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": "perform", "from": source["id"], "at": [400, 300]})
    added = next(i for i in placed(controller_layout.drawn(controller_layout.check(section), fresh), "perform") if i.startswith("added/fader/"))
    section, did = layout_builder.edit(section, fresh, {"do": "turn", "page": "perform", "id": added})
    tree, reading = copy.deepcopy(root), {}
    assert layout_tree.arrange(tree, section, None, reading) == []
    copied, original = (every(tree)[reading["nodes"][i][0]] for i in (added, source["id"]))
    assert (layout_tree._prop(original, "orientation"), layout_tree._prop(copied, "orientation")) == (0, 1)
    width, height = layout_tree._prop(copied, "frame")[2:]
    assert width == 256 and height == layout_tree._prop(original, "frame")[2]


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


PANEL_ZOOM = "nest:sources/fader/ndi_ptz_head/zoom"         # the PTZ camera's panel on the Source panel: its Zoom


def test_a_ptz_panels_control_is_moved_removed_and_undone_like_any_other_widget(running):
    """scoobiekw/MagicLumenSynth#840: the camera's panel on the Source panel is widgets of the
    document, so the builder moves and removes its controls, and both controllers are served it:
    the control where the document has it, still shown only while its input is routed."""
    host, builder = running
    state = builder.begin("tablet")
    zoom, was = placed(state["doc"], "nest:sources")[PANEL_ZOOM]
    assert state["names"][PANEL_ZOOM] == "Zoom" and zoom["settings"]["inputs"] == [3]
    fader = state["nodes"][PANEL_ZOOM][0]
    before = every(copy.deepcopy(builder.layout.root))
    why = {w["id"]: w["why"] for p in state["palette"] for w in p["widgets"]}
    assert "follows its output's routing" in why[PANEL_ZOOM]            # not one to add elsewhere yet

    state = builder.edit("tablet", {"do": "move", "page": "nest:sources", "id": PANEL_ZOOM, "frame": [600, 96, *was[2:]]})
    assert state["undo"] == "Move Zoom" and state["notes"] == [] and state["nodes"][PANEL_ZOOM][0] == fader
    moved, at = placed(state["doc"], "nest:sources")[PANEL_ZOOM]
    assert at == [600, 96, *was[2:]] and moved["settings"]["inputs"] == [3]
    kept = owned(host.patch()[controller_layout.FIELD], "nest:sources")
    assert [s for s, o in kept.items() if o == controller_layout.EDITED] == [None]      # the page's own: every tab shows it
    served = placed(layout_tree.from_tree(builder.layout.root), "nest:sources")[PANEL_ZOOM]
    assert served[1] == [600, 96, *was[2:]] and served[0]["settings"]["inputs"] == [3]
    assert every(builder.layout.root)[fader][3:5] == before[fader][3:5]                 # it plays what it played

    state = builder.edit("tablet", {"do": "remove", "page": "nest:sources", "id": PANEL_ZOOM})
    assert state["undo"] == "Remove Zoom" and PANEL_ZOOM not in placed(state["doc"], "nest:sources")
    assert fader not in every(builder.layout.root)                      # nor served
    for step in ("Remove Zoom", "Move Zoom"):
        assert builder.steps()["undo"] == step
        state = builder.edit("tablet", {"do": "undo"})
    assert controller_layout.FIELD not in host.patch() and placed(state["doc"], "nest:sources")[PANEL_ZOOM][1] == was
    assert every(builder.layout.root)[fader] == before[fader]           # served as the generator made it again
    builder.end("tablet")


def test_the_builder_undoes_layout_edits_and_leaves_the_node_graphs_steps_to_the_app(running):
    host, builder = running
    host.apply_edits([{"op": "rename", "id": "crossfader", "name": "Crossfade"}])
    assert host.history()["undo"] is not None           # a step of the node graph's
    state = builder.begin("tablet")
    assert state["undo"] is None
    with pytest.raises(ValueError, match="Nothing of the layout to undo"):
        builder.edit("tablet", {"do": "undo"})
    assert host.history()["undo"] is not None           # still there
    state = builder.edit("tablet", {"do": "remove", "page": "perform", "id": SATURATION})
    assert state["undo"] == "Remove Saturation"
    state = builder.edit("tablet", {"do": "undo"})
    assert state["undo"] is None and state["redo"] == "Remove Saturation"
    builder.end("tablet")


def test_an_undo_that_arrives_as_the_app_edits_the_node_graph_leaves_that_step_alone(running, monkeypatch):
    # scoobiekw/MagicLumenSynth#841: the page's Undo is done on the frame thread, a frame after it
    # was asked. An edit of the app's that lands in between is then the patch's last step, and
    # the builder takes back steps of the Layout document only.
    host, builder = running
    state = builder.begin("tablet")
    _, was = placed(state["doc"], "perform")[SATURATION]
    builder.edit("tablet", {"do": "move", "page": "perform", "id": SATURATION, "frame": [was[0] + 40, was[1], was[2], was[3]]})
    at_next_frame = host.at_next_frame

    def after_the_apps_edit(fn, *args, **kwargs):          # the app's page renames a box before the frame takes the Undo
        monkeypatch.setattr(host, "at_next_frame", at_next_frame)
        host.apply_edits([{"op": "rename", "id": "crossfader", "name": "Crossfade"}])
        return at_next_frame(fn, *args, **kwargs)
    monkeypatch.setattr(host, "at_next_frame", after_the_apps_edit)
    with pytest.raises(ValueError, match="Nothing of the layout to undo"):
        builder.edit("tablet", {"do": "undo"})
    assert host.history()["undo"] not in (None, "Move Saturation")      # the app's step: still the patch's last
    assert next(i for i in host.patch()["instances"] if i["id"] == "crossfader")["name"] == "Crossfade"
    assert controller_layout.edited(host.patch()[controller_layout.FIELD])          # and the move still stands
    host.undo()                                                         # the app's Undo takes its own step back,
    assert builder.edit("tablet", {"do": "undo"})["redo"] == "Move Saturation"      # and then the builder's is next
    assert controller_layout.FIELD not in host.patch()
    builder.end("tablet")


def moved(wid, was, by):
    return {"do": "move", "page": "perform", "id": wid, "frame": [was[0] + by, was[1], was[2], was[3]]}


def test_an_edit_that_arrives_as_the_apps_undo_takes_a_layout_step_is_made_to_the_layout_as_that_left_it(running, monkeypatch):
    # scoobiekw/MagicLumenSynth#841: an edit is worked out from the patch's section, then set whole
    # a frame later. Set as worked out, it would bring back a step the app's Undo took in between.
    host, builder = running
    state = builder.begin("tablet")
    _, saturation = placed(state["doc"], "perform")[SATURATION]
    _, hue = placed(state["doc"], "perform")[HUE]
    builder.edit("tablet", moved(SATURATION, saturation, 40))
    at_next_frame = host.at_next_frame

    def after_the_apps_undo(fn, *args, **kwargs):           # Edit > Undo in the app before the frame takes the edit
        monkeypatch.setattr(host, "at_next_frame", at_next_frame)
        host.undo()
        return at_next_frame(fn, *args, **kwargs)
    monkeypatch.setattr(host, "at_next_frame", after_the_apps_undo)
    state = builder.edit("tablet", moved(HUE, hue, 40))
    assert placed(state["doc"], "perform")[SATURATION][1] == saturation          # the app's Undo stands
    assert placed(state["doc"], "perform")[HUE][1][0] == hue[0] + 40 and state["undo"] == "Move Hue shift"
    stored = placed(controller_layout.drawn(host.patch()[controller_layout.FIELD], builder.reading["fresh"]), "perform")
    assert stored[SATURATION][1] == saturation and stored[HUE][1][0] == hue[0] + 40
    builder.edit("tablet", {"do": "undo"})
    assert controller_layout.FIELD not in host.patch()      # one step, from the layout as the app's Undo left it
    builder.end("tablet")


def test_an_edit_the_layout_keeps_changing_under_is_refused_and_nothing_is_set(running, monkeypatch):
    host, builder = running
    state = builder.begin("tablet")
    _, saturation = placed(state["doc"], "perform")[SATURATION]
    _, hue = placed(state["doc"], "perform")[HUE]
    builder.edit("tablet", moved(SATURATION, saturation, 40))
    at_next_frame, steps = host.at_next_frame, [host.undo, host.redo] * 4

    def as_the_app_undoes_and_redoes(fn, *args, **kwargs):  # each time the edit is worked out, the layout is another
        steps.pop(0)()
        return at_next_frame(fn, *args, **kwargs)
    monkeypatch.setattr(host, "at_next_frame", as_the_app_undoes_and_redoes)
    with pytest.raises(ValueError, match="changed as the edit was made"):
        builder.edit("tablet", moved(HUE, hue, 40))
    monkeypatch.setattr(host, "at_next_frame", at_next_frame)
    assert host.history()["undo"] in (None, "Move Saturation") and host.history()["redo"] in (None, "Move Saturation")
    assert builder.edit("tablet", moved(HUE, hue, 40))["undo"] == "Move Hue shift"     # and the next one is made
    builder.end("tablet")


def test_the_builder_warns_of_cards_too_close_and_of_a_layout_over_the_node_budget(running, monkeypatch):
    """scoobiekw/MagicLumenSynth#838: rule 2's 8 points between cards, on the document; rule 7's
    budget, on the count of the layout both controllers are served."""
    host, builder = running
    state = builder.begin("tablet")
    assert state["warnings"] == []
    perform = state["doc"]["pages"][0]
    where = controller_layout.scopes(perform)
    cards = [w for w in perform["widgets"] if w["kind"] == "container" and w["settings"].get("card")]
    a, b = next((a, b) for i, a in enumerate(cards) for b in cards[i + 1:] if where[a["id"]] == where[b["id"]] != [None])
    (ax, ay, aw, _), (_, _, bw, bh) = a["frame"], b["frame"]
    state = builder.edit("tablet", {"do": "move", "page": "perform", "id": b["id"], "frame": [ax + aw + 4, ay, bw, bh]})
    close = [w for w in state["warnings"] if w["rule"] == 2 and set(w["widgets"]) == {a["id"], b["id"]}]
    assert len(close) == 1 and close[0]["page"] == "perform" and "4 apart" in close[0]["text"]
    assert not any(w["rule"] == 7 for w in state["warnings"])            # the instrument is well under 2,500
    state = builder.edit("tablet", {"do": "undo"})
    assert state["warnings"] == []
    count = layout_tree.count(builder.layout.root)
    monkeypatch.setattr(controller_layout, "NODE_BUDGET", count - 1)
    over = builder.edit("tablet", {"do": "redo"})["warnings"]
    assert (over[0]["rule"], over[0]["page"], over[0]["widgets"]) == (7, None, []) and f"{count:,} nodes" in over[0]["text"]
    monkeypatch.setattr(controller_layout, "NODE_BUDGET", count)
    assert not any(w["rule"] == 7 for w in builder.edit("tablet", {"do": "undo"})["warnings"])
    builder.end("tablet")


def test_a_widget_bound_named_coloured_and_set_is_kept_by_the_patch_each_one_step_of_undo(running):
    """scoobiekw/MagicLumenSynth#833: what each edit leaves in the patch is served, saved and undone."""
    host, builder = running
    state = builder.begin("tablet")
    assert set(state["can"][SATURATION]) >= {"bind", "label", "colour", "double_tap", "spring"}
    assert any(m["id"] == "side_a_s1_color" for m in state["modules"]) and state["follows"]["perform"]
    here = {"page": "perform", "id": SATURATION}
    was = placed(state["doc"], "perform")[SATURATION][0]["bind"]["address"]
    contrasts = {t: a.replace("/saturation", "/contrast") for t, a in was.items()}
    first = builder.edit("tablet", {"do": "bind", **here, "bind": {"address": contrasts}})
    assert "modules" not in first and "follows" not in first            # told once: as they were
    steps = [first["undo"], *(builder.edit("tablet", {**op, **here})["undo"] for op in (
        {"do": "label", "label": "Bite"}, {"do": "colour", "colour": {"rgb": "#ff8800"}}, {"do": "set", "key": "spring", "value": True}))]
    assert len(set(steps)) == 4 and all(steps)
    kept, _ = placed(controller_layout.drawn(host.patch()[controller_layout.FIELD], builder.reading["fresh"]), "perform")[SATURATION]
    assert (kept["bind"], kept["label"], kept["colour"], kept["settings"]["spring"]) == ({"address": contrasts}, "Bite", {"rgb": "#ff8800"}, True)
    fader = every(builder.layout.root)[builder.reading["nodes"][SATURATION][0]]
    assert "/contrast" in layout_tree._prop(fader, "tag") and "/saturation" not in layout_tree._prop(fader, "tag")
    assert builder.layout.notes == []
    for step in reversed(steps):
        assert host.history()["undo"] == step
        builder.edit("tablet", {"do": "undo"})
    assert controller_layout.FIELD not in host.patch()
    with pytest.raises(ValueError, match="a fader plays a number"):
        builder.edit("tablet", {"do": "bind", **here, "bind": {"address": "/lumensynth/side_a_s1_color/bypass"}})
    assert controller_layout.FIELD not in host.patch()                  # refused: nothing kept
    builder.end("tablet")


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
    builder.on_air = lambda: "Video Out is on air"
    with pytest.raises(ValueError, match="on air"):
        builder.begin("phone")
    assert builder.editor is None


def test_a_page_takes_the_turn_from_one_left_in_edit_mode(running):
    # scoobiekw/MagicLumenSynth#841: a tablet left in edit mode doesn't keep the other from editing
    host, builder = running
    builder.begin("tablet")
    with pytest.raises(layout_builder.Held, match="Another controller is editing"):
        builder.begin("phone")
    state, was = builder.take("phone")
    assert was == "tablet" and builder.editor == "phone"
    assert state["names"][SATURATION] == "Saturation"       # the builder's state, as begin gives it
    with pytest.raises(layout_builder.Held):
        builder.edit("tablet", {"do": "remove", "page": "perform", "id": SATURATION})
    assert controller_layout.FIELD not in host.patch()
    assert builder.take("phone")[1] is None                 # its own turn already: nobody's taken
    builder.on_air = lambda: "Video Out is on air"
    with pytest.raises(ValueError, match="on air") as refused:
        builder.take("tablet")
    assert not isinstance(refused.value, layout_builder.Held) and builder.editor == "phone"


class Clock:
    """A stand-in for time.monotonic: `now` is moved by hand."""
    now = 1000.0

    def __call__(self):
        return self.now


def test_allow_editing_is_off_at_first_and_goes_off_after_so_long_with_no_edit():
    # scoobiekw/MagicLumenSynth#844: never left on into a show
    clock = Clock()
    allow = layout_builder.AllowEditing(clock)
    assert layout_builder.EDITING_KEPT == 30 * 60 and not allow.on
    allow.switch(True)
    clock.now += layout_builder.EDITING_KEPT - 1
    assert allow.on
    allow.edited()                                          # counted from the last edit
    clock.now += layout_builder.EDITING_KEPT - 1
    assert allow.on
    clock.now += 1
    assert not allow.on
    allow.edited()                                          # an edit in the editor's window never switches it on again
    assert not allow.on
    allow.switch(True)
    allow.switch(False)
    allow.edited()
    assert not allow.on


def test_an_edit_and_an_undo_keep_allow_editing_on_and_starting_or_a_refused_edit_doesnt(running):
    host, builder = running
    clock = Clock()
    allow = layout_builder.AllowEditing(clock)
    builder.offered, builder.edited = lambda: allow.on, allow.edited
    for op in ({"do": "remove", "page": "perform", "id": SATURATION}, {"do": "undo"}):
        allow.switch(True)
        builder.begin("tablet")
        clock.now += layout_builder.EDITING_KEPT - 1
        builder.edit("tablet", op)
        clock.now += layout_builder.EDITING_KEPT - 1
        assert allow.on, op
    with pytest.raises(ValueError, match="no widget"):
        builder.edit("tablet", {"do": "remove", "page": "perform", "id": "nothing"})
    clock.now += 1
    with pytest.raises(ValueError, match="Allow editing"):
        builder.edit("tablet", {"do": "remove", "page": "perform", "id": SATURATION})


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
        synced(tablet, parts=True)
        synced(phone, parts=True)                   # it only plays: always the whole layout, its values asked for again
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
        # a move is sent as where its controls stand now, not as the whole layout again
        assert not [m for m in seen if "layout" in m]
        sent = [m["moves"] for m in seen if "moves" in m]
        assert sent, "the page wasn't sent the layout as the edit left it before the builder's state"
        assert [fader, before[0] + 40, before[1]] in sent[-1]["nodes"]
        again = phone.until(lambda m: "moves" in m or "layout" in m, timeout=10)
        assert layout_tree._prop(every(again["layout"]["root"])[fader], "frame")[0] == before[0] + 40
        # anything more is the group that holds it, here one tab of the page's; the whole layout to the other
        tablet.send({"edit": {"do": "move", "page": "perform", "id": SATURATION, "frame": [was[0] + 40, was[1], was[2] + 8, was[3]]}})
        (part,) = tablet.until(lambda m: "parts" in m or "layout" in m, timeout=10)["parts"]["nodes"]
        assert layout_tree._prop(part, "name") == "page1" and layout_tree._prop(every(part)[fader], "frame")[2] == before[2] + 8
        assert "layout" in phone.until(lambda m: "parts" in m or "layout" in m, timeout=10)
        tablet.send({"edit": {"do": "undo"}})
        tablet.until(lambda m: "editing" in m and m["editing"]["undo"] == "Move Saturation", timeout=10)
        tablet.send({"edit": {"do": "move", "page": "perform", "id": "nothing", "frame": [0, 0, 8, 8]}})
        failed = tablet.until(lambda m: "error" in m, timeout=10)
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


def test_a_second_page_takes_the_edit_turn_over_its_socket_and_the_first_is_told(served):
    host, builder, controller = served
    tablet, phone = Page(controller.port), Page(controller.port)
    try:
        for p in (tablet, phone):
            synced(p)
        tablet.send({"edit": "begin"})
        state = tablet.until(lambda m: "editing" in m, timeout=10)["editing"]
        _, was = placed(state["doc"], "perform")[SATURATION]
        phone.send({"edit": "begin"})
        refused = phone.until(lambda m: "editing" in m, timeout=10)
        assert refused["editing"] is None and refused["held"] is True       # the page offers to take the turn
        phone.send({"edit": "take"})
        taken = phone.until(lambda m: "editing" in m, timeout=10)
        assert "error" not in taken and taken["editing"]["names"][SATURATION] == "Saturation"
        told = tablet.until(lambda m: "editing" in m, timeout=10)
        assert told["editing"] is None and "took over" in told["error"] and "held" not in told
        move = {"do": "move", "page": "perform", "id": SATURATION, "frame": [was[0] + 40, was[1], was[2], was[3]]}
        tablet.send({"edit": move})                         # the first page's turn is over
        late = tablet.until(lambda m: "editing" in m, timeout=10)
        assert late["editing"] is None and late["held"] is True and controller_layout.FIELD not in host.patch()
        phone.send({"edit": move})
        assert phone.until(lambda m: "editing" in m, timeout=10)["editing"]["undo"] == "Move Saturation"
    finally:
        tablet.close()
        phone.close()


def test_open_pages_are_told_when_allow_editing_changes_and_the_one_that_edits_stops(served):
    # scoobiekw/MagicLumenSynth#841: no reload to see Edit layout come or go
    host, builder, controller = served
    allowed = [False]
    builder.offered = lambda: allowed[0]
    tablet, phone = Page(controller.port), Page(controller.port)
    try:
        for p in (tablet, phone):
            assert p.until(lambda m: "hello" in m)["hello"]["edit"] is False
        allowed[0] = True
        controller.tell_editing()
        for p in (tablet, phone):
            assert p.until(lambda m: "edit" in m)["edit"] is True
        tablet.send({"edit": "begin"})
        assert tablet.until(lambda m: "editing" in m, timeout=10)["editing"]
        allowed[0] = False
        controller.tell_editing()
        over = tablet.until(lambda m: "editing" in m)       # the page that edits: its editing is over, and why
        assert over["editing"] is None and "Allow editing" in over["error"]
        for p in (tablet, phone):
            assert p.until(lambda m: "edit" in m)["edit"] is False
        assert builder.editor is None
    finally:
        tablet.close()
        phone.close()


def test_pages_are_told_when_allow_editing_goes_off_by_itself(served):
    # scoobiekw/MagicLumenSynth#844: as when it is switched off, with nobody asking
    host, builder, controller = served
    clock = Clock()
    allow = layout_builder.AllowEditing(clock)
    builder.offered, builder.edited = lambda: allow.on, allow.edited
    allow.switch(True)
    editing, other = Page(controller.port), Page(controller.port)
    try:
        for p in (editing, other):
            assert p.until(lambda m: "hello" in m)["hello"]["edit"] is True
        editing.send({"edit": "begin"})
        assert editing.until(lambda m: "editing" in m, timeout=10)["editing"]
        clock.now += layout_builder.EDITING_KEPT
        over = editing.until(lambda m: "editing" in m, timeout=10)
        assert over["editing"] is None and "Allow editing" in over["error"]
        for p in (editing, other):
            assert p.until(lambda m: "edit" in m, timeout=10)["edit"] is False
        assert builder.editor is None
    finally:
        editing.close()
        other.close()


def test_an_output_going_on_air_ends_editing_and_it_is_offered_again_once_none_is(served):
    # scoobiekw/MagicLumenSynth#844: every page at once, the layout editor's window too, each told once
    host, builder, controller = served
    air = [""]
    builder.on_air = lambda: air[0]
    tablet, editor = Page(controller.port), Page(controller.port, query="&host=1")
    late = None
    try:
        for p in (tablet, editor):
            assert p.until(lambda m: "hello" in m)["hello"]["edit"] is True
        editor.send({"edit": "begin"})
        assert editor.until(lambda m: "editing" in m, timeout=10)["editing"]
        air[0] = "Video Out is on air"
        over = editor.until(lambda m: "editing" in m, timeout=10)
        assert over["editing"] is None and over["error"] == "Video Out is on air" and "held" not in over
        for p in (tablet, editor):
            assert p.until(lambda m: "edit" in m, timeout=10)["edit"] is False
        assert builder.editor is None
        late = Page(controller.port)                        # one that connects meanwhile isn't offered it
        assert late.until(lambda m: "hello" in m)["hello"]["edit"] is False
        air[0] = "Video Out, NDI Out are on air"            # still on air: nothing new to tell
        time.sleep(web_controller.LAYOUT_EVERY * 3)
        air[0] = ""
        for p in (tablet, editor, late):
            assert p.until(lambda m: "edit" in m, timeout=10)["edit"] is True
        builder.offered = lambda: False                     # switched off while on air: it stays away from the tablets
        air[0] = "Video Out is on air"
        for p in (tablet, editor):
            assert p.until(lambda m: "edit" in m, timeout=10)["edit"] is False
        air[0] = ""
        assert editor.until(lambda m: "edit" in m, timeout=10)["edit"] is True
        assert tablet.until(lambda m: "edit" in m, timeout=web_controller.LAYOUT_EVERY * 3) is None
    finally:
        for p in (tablet, editor, late):
            if p is not None:
                p.close()


def test_whether_an_output_is_on_air_is_not_looked_at_while_nobody_may_edit(served):
    # scoobiekw/MagicLumenSynth#844: a show, with Allow editing off, pays nothing for it
    host, builder, controller = served
    looks = []
    builder.offered, builder.on_air = lambda: False, lambda: looks.append(1) or ""
    page = Page(controller.port)
    try:
        page.until(lambda m: "hello" in m)
        time.sleep(web_controller.LAYOUT_EVERY * 3)
        assert not looks
    finally:
        page.close()


def test_the_layout_editors_window_edits_on_this_computer_whatever_allow_editing_says(served):
    host, builder, controller = served
    allowed = [True]
    builder.offered = lambda: allowed[0]
    tablet, editor = Page(controller.port), Page(controller.port, query="&host=1")
    try:
        assert tablet.until(lambda m: "hello" in m)["hello"]["edit"] is True
        assert editor.until(lambda m: "hello" in m)["hello"]["edit"] is True
        editor.send({"edit": "begin"})
        assert editor.until(lambda m: "editing" in m, timeout=10)["editing"]
        allowed[0] = False
        controller.tell_editing()                       # switched off: this one edits on
        assert tablet.until(lambda m: "edit" in m)["edit"] is False
        editor.send({"edit": {"do": "remove", "page": "perform", "id": SATURATION}})
        assert editor.until(lambda m: "editing" in m, timeout=10)["editing"]["undo"] == "Remove Saturation"
        tablet.send({"edit": "take"})
        assert "Allow editing" in tablet.until(lambda m: "editing" in m, timeout=10)["error"]
        assert controller.window_open() and len(controller.status()["clients"]) == 1      # the tablets'
    finally:
        tablet.close()
        editor.close()


def test_the_controller_window_is_refused_every_edit_whatever_allow_editing_says(served):
    # scoobiekw/MagicLumenSynth#906: by the host, not only by a page that hides the button
    host, builder, controller = served
    builder.offered = lambda: True
    window, editor = Page(controller.port, query="&host=play"), Page(controller.port, query="&host=1")
    before = json.dumps(builder.layout.root)
    try:
        assert window.until(lambda m: "hello" in m)["hello"]["edit"] is False
        assert editor.until(lambda m: "hello" in m)["hello"]["edit"] is True
        remove = {"do": "remove", "page": "perform", "id": SATURATION}
        for asked in ("begin", "take", remove, {"do": "undo"}):
            window.send({"edit": asked})
            answer = window.until(lambda m: "editing" in m, timeout=10)
            assert answer["editing"] is None and "only plays" in answer["error"] and "held" not in answer
        assert builder.editor is None and json.dumps(builder.layout.root) == before
        editor.send({"edit": "begin"})
        assert editor.until(lambda m: "editing" in m, timeout=10)["editing"]
        window.send({"edit": "take"})                   # nor does it take the turn from the editor
        assert window.until(lambda m: "editing" in m, timeout=10)["editing"] is None
        controller.tell_editing()                       # what one may do is not told to the other
        assert window.until(lambda m: "edit" in m, timeout=web_controller.LAYOUT_EVERY * 3) is None
        editor.send({"edit": remove})
        assert editor.until(lambda m: "editing" in m, timeout=10)["editing"]["undo"] == "Remove Saturation"
    finally:
        window.close()
        editor.close()


def test_the_controller_window_follows_the_editors_edits_and_stays_when_it_closes(served):
    # scoobiekw/MagicLumenSynth#906
    host, builder, controller = served
    window, editor = Page(controller.port, query="&host=play"), Page(controller.port, query="&host=1")
    try:
        synced(window, parts=True)
        synced(editor, parts=True)
        editor.send({"edit": "begin"})
        assert editor.until(lambda m: "editing" in m, timeout=10)["editing"]
        editor.send({"edit": {"do": "remove", "page": "perform", "id": SATURATION}})
        assert window.until(lambda m: "layout" in m, timeout=10)["layout"]["version"] == builder.layout.version
        editor.close()
        window.send({"ping": 1})
        assert window.until(lambda m: "pong" in m, timeout=10) and controller.window_open()
    finally:
        window.close()
        editor.close()


def test_a_page_that_numbers_its_edits_is_told_what_changed_of_the_state(served):
    host, builder, controller = served
    page = Page(controller.port)
    try:
        page.send({"edit": "begin", "n": 1})
        first = page.until(lambda m: "editing" in m, timeout=10)
        assert first["n"] == 1 and "parts" not in first and len(first["editing"]["doc"]["pages"]) > 5
        page.send({"edit": {"do": "remove", "page": "perform", "id": SATURATION}, "n": 2})
        told = page.until(lambda m: "editing" in m, timeout=10)
        assert told["n"] == 2 and "palette" not in told["editing"]
        assert [p["id"] for p in told["editing"]["doc"]["pages"] if isinstance(p, dict)] == ["perform"]     # the others as they were
        assert SATURATION in told["parts"]["names"]["gone"]
        had = first["editing"]          # and put together it is the whole state
        for key, part in told["parts"].items():
            had[key] = {**{i: v for i, v in had[key].items() if i not in part["gone"]}, **part["set"]}
        was = {p["id"]: p for p in had["doc"]["pages"]}
        told["editing"]["doc"]["pages"] = [was[p] if isinstance(p, str) else p for p in told["editing"]["doc"]["pages"]]
        had.update(told["editing"])
        now = json.loads(json.dumps(builder.state()))
        assert {k: had[k] for k in now} == now
        page.send({"edit": "end", "n": 3})
        page.send({"edit": "begin", "n": 4})
        page.until(lambda m: m.get("n") == 3, timeout=10)
        assert "parts" not in page.until(lambda m: m.get("n") == 4, timeout=10)         # started again: all of it
    finally:
        page.close()


def test_an_edit_asked_again_on_a_pages_next_socket_is_made_once(served):
    host, builder, controller = served
    first, again, other = Page(controller.port, page="mine"), None, None
    undo, remove = {"do": "undo"}, {"do": "remove", "page": "perform", "id": SATURATION}
    try:
        def answer(p, edit, n):
            p.send({"edit": edit, "n": n})
            return p.until(lambda m: "editing" in m and m.get("n") == n, timeout=10)
        answer(first, "begin", 1)
        assert answer(first, remove, 2)["editing"]["undo"] == "Remove Saturation"
        answer(first, {**remove, "id": HUE}, 3)
        assert answer(first, undo, 4)["editing"]["undo"] == "Remove Saturation"
        again = Page(controller.port, page="mine")
        answer(again, "begin", 5)
        assert "error" not in answer(again, undo, 4) and builder.state()["undo"] == "Remove Saturation"     # not undone twice
        refused = answer(again, {**remove, "id": "nothing"}, 6)["error"]
        assert answer(again, {**remove, "id": "nothing"}, 6)["error"] == refused        # what went wrong is told again
        assert answer(again, undo, 7)["editing"]["undo"] is None                        # a new one is made
        other = Page(controller.port, page="other")                                     # another page's numbers are its own
        again.send({"edit": "end", "n": 8})
        again.until(lambda m: m.get("n") == 8, timeout=10)
        answer(other, "begin", 1)
        assert answer(other, remove, 7)["editing"]["undo"] == "Remove Saturation"
    finally:
        for p in (first, again, other):
            if p is not None:
                p.close()


# --- the page's edit mode, in a browser

BUILDER = "window.__lumen.builder"
HUE = "perform/fader/side_a_s1_color/hue_shift"


def snapped(v):
    """`v` on the 8 px grid, as the page snaps it (Math.round: a half goes up)."""
    return int((v / 8 + 0.5) // 1) * 8


@in_a_browser
def test_the_layout_editors_page_starts_in_edit_mode_by_itself(served):
    host, builder, controller = served
    builder.offered = lambda: False
    with page_probe.Browser(web_controller.editor_url(controller.port, CODE), size=(1320, 1060), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the editor's window never started editing")
        assert b.evaluate("getComputedStyle(document.getElementById('edone')).display") == "none"


@in_a_browser
def test_the_controller_windows_page_plays_and_offers_no_editing(served):
    # scoobiekw/MagicLumenSynth#906: no Edit button, no bar, no key, though Allow editing is on
    host, builder, controller = served
    builder.offered = lambda: True
    with page_probe.Browser(web_controller.player_url(controller.port, CODE), size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.getElementById('conn').textContent.endsWith('ms')", why="the page never heard back from the host")
        for name in ("ebtn", "ebar"):
            assert b.evaluate(f"getComputedStyle(document.getElementById('{name}')).display") == "none"
        b.evaluate("document.getElementById('ebtn').click()")       # and if it is reached all the same, nothing starts
        time.sleep(1)
        assert not b.evaluate(f"{BUILDER}.on") and builder.editor is None


@in_a_browser
def test_a_page_whose_connection_goes_before_it_is_told_it_may_edit_asks_again(served, monkeypatch):
    host, builder, controller = served
    begin, asked = builder.begin, []

    def lost_the_first_time(who):
        asked.append(who)
        state = begin(who)
        if len(asked) == 1:
            who.drop()
        return state
    monkeypatch.setattr(builder, "begin", lost_the_first_time)
    with page_probe.Browser(web_controller.editor_url(controller.port, CODE), size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never asked to edit again")
        assert len(asked) == 2 and builder.editor is asked[1]


@in_a_browser
def test_a_page_waits_for_a_host_slow_to_let_it_edit(served, monkeypatch):
    host, builder, controller = served
    begin = builder.begin

    def slowly(who):                    # every time: a page that gave up after its usual 6 s would never edit
        time.sleep(7)
        return begin(who)
    monkeypatch.setattr(builder, "begin", slowly)
    with page_probe.Browser(web_controller.editor_url(controller.port, CODE), size=(1024, 768), gpu=False) as b:
        until_true(b, f"!!(window.__lumen && window.__lumen.builder) && {BUILDER}.on", why="the page never started editing")


@in_a_browser
def test_a_page_keeps_its_socket_when_a_slow_answer_comes_before_the_pongs_it_held_up(served, monkeypatch):
    host, builder, controller = served
    begin, handle, answered = builder.begin, controller.handle, []

    def slowly(who):                    # longer than a page waits with nothing asked (6 s)
        time.sleep(7)
        state = begin(who)
        answered.append(time.monotonic())
        return state

    def late(client, msg):              # and the pongs past the page's next look at it (every 2 s)
        if "ping" in msg and answered:
            time.sleep(max(0, answered[0] + 3 - time.monotonic()))
        handle(client, msg)
    monkeypatch.setattr(builder, "begin", slowly)
    monkeypatch.setattr(controller, "handle", late)
    with page_probe.Browser(web_controller.editor_url(controller.port, CODE), size=(1024, 768), gpu=False) as b:
        until_true(b, f"!!(window.__lumen && window.__lumen.builder) && {BUILDER}.on", why="the page never started editing")
        before, looked = b.evaluate("window.__lumen.sockets()"), time.monotonic()
        time.sleep(3.5)
        sockets = b.evaluate("window.__lumen.sockets()")
        assert sockets == 1, (f"{before} as it started editing, {looked - answered[0]:.1f} s after the first of {len(answered)} "
                              f"answers; looked at again {time.monotonic() - looked:.1f} s later")


@in_a_browser
def test_edits_show_at_once_and_one_made_before_the_last_is_answered_starts_from_it(served, monkeypatch):
    host, builder, controller = served
    edit_, go = builder.edit, threading.Event()
    monkeypatch.setattr(builder, "edit", lambda who, op: go.wait(20) and edit_(who, op))          # a slow host
    frame = f"(() => {{ const it = {BUILDER}.items.find(i => i.id === '{HUE}'); return it ? {BUILDER}.frameOf(it) : null; }})()"
    with page_probe.Browser(web_controller.editor_url(controller.port, CODE), size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        x, y, w, h = b.evaluate(frame)
        node = json.dumps(builder.reading["nodes"][HUE][0])
        stands = (f"(() => {{ const s = document.getElementById('stage').getBoundingClientRect(), k = s.width / 1024;"
                  f" let n; const find = m => {{ if (m.id === {node}) n = m; m.children.forEach(find); }}; find(window.__lumen.root);"
                  " const r = n.el.getBoundingClientRect(); return [r.left - s.left, r.top - s.top, r.width, r.height].map(v => Math.round(v / k)); })()")
        at = b.evaluate(stands)
        canvas_drag(b, [x + w / 2, y + h / 2], [x + w / 2 + 40, y + h / 2])
        first = b.evaluate(frame)
        canvas_drag(b, [first[0] + w / 2, y + h / 2], [first[0] + w / 2 + 40, y + h / 2])       # again, from where it shows
        second = b.evaluate(frame)
        canvas_drag(b, [second[0] + w, y + h], [second[0] + w + 16, y + h + 24])                # and a resize
        last = b.evaluate(frame)
        assert first[0] > x and second[0] > first[0] and last[2] > w and last[3] > h
        assert b.evaluate(f"{BUILDER}.pending") >= 2 and controller_layout.FIELD not in host.patch()
        assert b.evaluate(stands)[0] == at[0] + last[0] - x and b.evaluate(stands)[3] > at[3]   # the control itself, too
        go.set()
        until_true(b, f"{BUILDER}.pending === 0", why="the edits were never all answered")
        assert b.evaluate(frame) == last
        assert placed(builder.state()["doc"], "perform")[HUE][1] == last
        go.clear()                      # there and back while an edit is out: nothing more to ask, and no error
        nudge = "window.dispatchEvent(new KeyboardEvent('keydown', {key: '%s'}))"
        for key in ("ArrowDown", "ArrowRight", "ArrowLeft"):
            b.evaluate(nudge % key)
        assert b.evaluate(f"{BUILDER}.pending") == 1
        b.evaluate("document.getElementById('edelete').click()")
        assert b.evaluate(frame) is None and b.evaluate(f"{BUILDER}.pending") == 2              # gone at once
        go.set()
        until_true(b, f"{BUILDER}.pending === 0", why="the delete was never answered")
        assert not b.evaluate("document.getElementById('etoast').classList.contains('on')")


@in_a_browser
def test_a_tab_drawn_again_alone_is_as_it_was(served):
    host, builder, controller = served
    with page_probe.Browser(web_controller.editor_url(controller.port, CODE), size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        drawn = ("(() => { const out = {}, each = n => { out[n.id] = [n.name, n.el.isConnected, n.el.className, n.el.style.cssText, [...n.el.children].filter(e => !e.__node)"
                 ".map(e => e.outerHTML).join(''), JSON.stringify(n.vals)]; n.children.forEach(each); }; each(window.__lumen.root); return out; })()")
        time.sleep(1)
        was = b.evaluate(drawn)
        b.evaluate("window.bar = window.__lumen.root.findByName('master'); window.tab = window.__lumen.root.findByName('page1', true); 0")
        for do in ({"do": "remove", "page": "perform", "id": SATURATION}, {"do": "undo"}):
            b.evaluate(f"{BUILDER}.ask({json.dumps(do)})")
            until_true(b, f"{BUILDER}.pending === 0", why="the edit was never answered")
        assert b.evaluate("window.bar === window.__lumen.root.findByName('master')")            # the rest never touched
        assert b.evaluate("window.tab !== window.__lumen.root.findByName('page1', true)")
        time.sleep(1)
        now = b.evaluate(drawn)
        assert {was[i][0]: (was[i], now.get(i)) for i in was if was[i] != now.get(i)} == {} and len(now) == len(was)


@in_a_browser
def test_a_drag_dropped_as_the_layout_is_drawn_again_still_counts(served, monkeypatch):
    # on another tab than the first: the layout an answer brings starts on that one until its tab rows run
    host, builder, controller = served
    edit_, go = builder.edit, threading.Event()
    monkeypatch.setattr(builder, "edit", lambda who, op: go.wait(20) and edit_(who, op))
    with page_probe.Browser(web_controller.editor_url(controller.port, CODE), size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        b.evaluate(f"(() => {{ const it = {BUILDER}.items.find(i => i.w.kind === 'tab_row');"
                   f" const id = {BUILDER}.state.nodes[it.id][0]; let n; const find = m => {{ if (m.id === id) n = m; m.children.forEach(find); }};"
                   " find(window.__lumen.root); n.set('x', 1, 'script'); })()")
        b.evaluate("document.getElementById('eplay').click(); document.getElementById('earrange').click()")
        assert b.evaluate(f"{BUILDER}.here.tab.id") == "side_a_src2"
        two = b.evaluate(f"{BUILDER}.items.filter(i => i.w.kind === 'fader' && i.id.includes('side_a_s2_color')).map(i => [i.id, ...{BUILDER}.frameOf(i)])"
                         " .slice(0, 2)") or b.evaluate(f"{BUILDER}.items.filter(i => i.w.kind === 'fader').map(i => [i.id, ...{BUILDER}.frameOf(i)]).slice(0, 2)")
        (one, *a), (other, *c) = two
        b.evaluate(f"{BUILDER}.select({json.dumps(one)})")
        canvas_drag(b, [a[0] + a[2], a[1] + a[3]], [a[0] + a[2] + 16, a[1] + a[3]])         # a resize: a whole layout
        # the drop, in the very task the answer is taken in
        b.evaluate(f"""(() => {{ const s = document.getElementById('stage').getBoundingClientRect(), k = s.width / 1024, ov = document.getElementById('eov');
            ov.setPointerCapture = () => {{}};
            const send = (type, x, y) => ov.dispatchEvent(new PointerEvent(type, {{pointerId: 7, clientX: s.left + x * k, clientY: s.top + y * k, bubbles: true}}));
            const x = {c[0] + c[2] / 2}, y = {c[1] + c[3] / 2};
            send('pointerdown', x, y); send('pointermove', x, y + 40);
            const was = {BUILDER}.state, wait = new MessageChannel();
            wait.port1.onmessage = () => {{ if ({BUILDER}.state === was) wait.port2.postMessage(0); else {{ window.tabThen = ({BUILDER}.here.tab || {{}}).id; send('pointerup', x, y + 40); }} }};
            wait.port2.postMessage(0); }})()""")
        go.set()
        until_true(b, f"window.tabThen && {BUILDER}.pending === 0", why="the edits were never answered")
        assert b.evaluate("window.tabThen") == "side_a_src2"
        page, drop = "perform", placed(builder.state()["doc"], "perform")[other][1]
        assert drop[1] == snapped(c[1] + 40), page


@in_a_browser
def test_the_page_moves_resizes_removes_and_undoes_a_widget_by_touch(served):
    host, builder, controller = served
    frame = f"(() => {{ const b = {BUILDER}, it = b.items.find(i => i.id === '{HUE}'); return it ? b.frameOf(it) : null; }})()"
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        assert b.evaluate(f"{BUILDER}.here.page.id + '/' + {BUILDER}.here.tab.id") == "perform/side_a_src1"
        x, y, w, h = b.evaluate(frame)
        assert (x + 45) % 8 != 4                                      # no tie between two grid lines
        node = builder.reading["nodes"][HUE][0]
        served_at = layout_tree._prop(every(builder.layout.root)[node], "frame")
        canvas_drag(b, [x + w / 2, y + h / 2], [x + w / 2 + 45, y + h / 2 + 2])              # a move snaps to the 8 px grid
        until_true(b, f"{BUILDER}.state.undo === 'Move Hue shift'", why="the move never came back from the host")
        moved = [snapped(x + 45), snapped(y + 2), w, h]
        assert b.evaluate(frame) == moved and b.evaluate(f"{BUILDER}.selected") == HUE
        assert layout_tree._prop(every(builder.layout.root)[node], "frame")[0] == served_at[0] + moved[0] - x   # the served layout's
        canvas_drag(b, [moved[0] + w, moved[1] + h], [moved[0] + w + 17, moved[1] + h - 30])     # by its bottom right corner
        until_true(b, f"{BUILDER}.state.undo === 'Resize Hue shift'", why="the resize never came back")
        right, bottom = snapped(moved[0] + w + 17), snapped(moved[1] + h - 30)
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


SHOWN = "getComputedStyle(document.getElementById('%s')).display !== 'none'"
EDITING = f"{BUILDER}.on && {BUILDER}.items.length > 20"
PLAYING = f"!{BUILDER}.on && !document.getElementById('eov')"


@in_a_browser
def test_the_page_shows_and_hides_edit_layout_as_allow_editing_changes_without_a_reload(served):
    # scoobiekw/MagicLumenSynth#841
    host, builder, controller = served
    allowed = [False]
    builder.offered = lambda: allowed[0]
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        assert not b.evaluate(SHOWN % "ebtn")
        b.evaluate("window.__sameLoad = true")              # gone if the page were loaded again
        allowed[0] = True
        controller.tell_editing()
        until_true(b, SHOWN % "ebtn", why="Edit layout never appeared when editing was allowed")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, EDITING, why="the page never started editing")
        allowed[0] = False
        controller.tell_editing()                           # under a page in edit mode: it leaves it
        until_true(b, f"{PLAYING} && !document.documentElement.classList.contains('can-edit')",
                   why="the page stayed in edit mode with editing switched off")
        assert not b.evaluate(SHOWN % "ebtn") and not b.evaluate(SHOWN % "ebar")
        assert "Allow editing" in b.evaluate("document.getElementById('etoast').textContent")
        assert b.evaluate("window.__sameLoad === true")
    assert builder.editor is None


@in_a_browser
def test_the_page_leaves_edit_mode_as_an_output_goes_on_air_and_is_offered_it_again_after(served):
    # scoobiekw/MagicLumenSynth#844
    host, builder, controller = served
    air = [""]
    builder.on_air = lambda: air[0]
    toast = "document.getElementById('etoast').textContent"
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, SHOWN % "ebtn", why="Edit layout isn't offered")
        b.evaluate("window.__sameLoad = true")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, EDITING, why="the page never started editing")
        air[0] = "Video Out is on air"
        until_true(b, f"{PLAYING} && !document.documentElement.classList.contains('can-edit')",
                   why="the page stayed in edit mode with an Output on air")
        assert not b.evaluate(SHOWN % "ebtn") and not b.evaluate(SHOWN % "ebar")
        assert b.evaluate(toast) == "Video Out is on air"
        air[0] = ""
        until_true(b, SHOWN % "ebtn", why="Edit layout never came back with nothing on air")
        assert b.evaluate(PLAYING)                          # offered, not started again
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, EDITING, why="the page couldn't edit again")
        # its socket goes, and an Output is on air by the time it is back: it leaves edit mode, told why too
        b.evaluate("document.getElementById('etoast').textContent = ''")
        air[0] = "NDI Out is on air"
        for c in list(controller.clients):
            c.drop()
        until_true(b, PLAYING, why="the page stayed in edit mode on its new socket")
        until_true(b, f"{toast} === 'NDI Out is on air'", why="it wasn't told why")
        assert b.evaluate("window.__sameLoad === true")
    assert builder.editor is None


@in_a_browser
def test_a_second_page_takes_the_edit_turn_from_one_left_in_edit_mode_which_drops_back_to_play(served):
    # scoobiekw/MagicLumenSynth#841: two tablets, the first left in edit mode
    host, builder, controller = served
    url = f"http://127.0.0.1:{controller.port}/?k={CODE}"
    frame = f"(() => {{ const b = {BUILDER}, it = b.items.find(i => i.id === '{HUE}'); return it ? b.frameOf(it) : null; }})()"
    with page_probe.Browser(url, size=(1024, 768), gpu=False) as first, \
            page_probe.Browser(url, size=(1024, 768), gpu=False) as second:
        for b in (first, second):
            wait_for_the_layout(b)
            until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        first.evaluate("document.getElementById('ebtn').click()")
        until_true(first, EDITING, why="the first page never started editing")
        second.evaluate("document.getElementById('ebtn').click()")
        until_true(second, "!!document.getElementById('etake')", why="the second page isn't offered the turn")
        assert "Another controller is editing" in second.evaluate("document.getElementById('etoast').textContent")
        assert not second.evaluate(f"{BUILDER}.on") and first.evaluate(f"{BUILDER}.on")
        second.evaluate("document.getElementById('etake').click()")
        until_true(second, EDITING, why="the second page never took the turn")
        until_true(first, PLAYING, why="the first page stayed in edit mode after its turn was taken")
        assert "took over" in first.evaluate("document.getElementById('etoast').textContent")
        assert first.evaluate(SHOWN % "ebtn") and not first.evaluate(SHOWN % "ebar")    # back to Play, Edit layout offered
        assert not second.evaluate(SHOWN % "etoast")
        x, y, w, h = second.evaluate(frame)                 # and the second edits: both pages are served it
        canvas_drag(second, [x + w / 2, y + h / 2], [x + w / 2 + 40, y + h / 2])
        until_true(second, f"{BUILDER}.state.undo === 'Move Hue shift'", why="the second page's move never came back from the host")
        node = builder.reading["nodes"][HUE][0]
        moved = ("(() => { const n = [...document.querySelectorAll('.n')].map(e => e.__node).find(n => n.id === '%s');"
                 " return n ? n.frame.x : null; })()" % node)
        at = second.evaluate(moved)
        until_true(first, f"{moved} === {at}", why="the first page was never served the second's edit")


@in_a_browser
def test_the_page_turns_a_fader_and_swaps_its_kind_from_its_bar(served):
    host, builder, controller = served
    shape = ("(() => { const n = window.__lumen.root && [...document.querySelectorAll('.n')].map(e => e.__node)"
             ".find(n => n.id === '%s'); return n ? [n.props.orientation, n.frame.w, n.frame.h] : null; })()")
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        assert b.evaluate("document.getElementById('eturn').disabled")                  # nothing selected
        node = builder.reading["nodes"][HUE][0]
        _, w, h = b.evaluate(shape % node)
        b.evaluate(f"{BUILDER}.select('{HUE}')")
        assert not b.evaluate("document.getElementById('eturn').disabled")
        b.evaluate("document.getElementById('eturn').click()")
        until_true(b, f"{BUILDER}.state.undo === 'Turn Hue shift'", why="the turn never came back from the host")
        until_true(b, f"JSON.stringify({shape % node}) === '{json.dumps([1, h, w], separators=(',', ':'))}'",
                   why="the fader isn't drawn lying across")
        assert b.evaluate(f"{BUILDER}.selected") == HUE
        # its kind: the bar lists what it can become, and the one picked is asked of the host
        b.evaluate("document.getElementById('ekind').click()")
        offered = "[...document.querySelectorAll('#emenu button')].map(e => e.textContent)"
        assert b.evaluate(offered) == ["Wheel", "Zoom rocker"]
        b.evaluate("document.querySelectorAll('#emenu button')[1].click()")
        until_true(b, f"{BUILDER}.state.undo === 'Make Hue shift a zoom rocker'", why="the swap never came back from the host")
        up, down, value = builder.reading["nodes"][HUE][:3]
        assert value == node
        until_true(b, f"{shape % up} !== null && {shape % down} !== null", why="the rocker's buttons aren't drawn")
        x = f"window.__lumen.root && [...document.querySelectorAll('.n')].map(e => e.__node).find(n => n.id === '{value}').vals.x"
        was = b.evaluate(x)
        b.evaluate("document.getElementById('eplay').click()")                          # played: a press of its + moves the value
        left, top, width, height = b.evaluate(
            f"(() => {{ const r = [...document.querySelectorAll('.n')].find(e => e.__node.id === '{up}').getBoundingClientRect();"
            " return [r.left, r.top, r.width, r.height]; })()")
        b.drag([left + width / 2, top + height / 2], [left + width / 2, top + height / 2 + 1], steps=1)
        until_true(b, f"Math.abs({x} - {min(1.0, was + 0.05)}) < 1e-6", why="a press of the rocker's + never nudged the value")
        b.evaluate("document.getElementById('earrange').click()")
        # a wheel: a drag along it moves the value by its distance times its sensitivity, and its lines turn
        b.evaluate(f"{BUILDER}.ask({{do: 'kind', page: 'perform', id: '{HUE}', kind: 'wheel'}})")
        until_true(b, f"{BUILDER}.state.undo === 'Make Hue shift a wheel'", why="the swap to a wheel never came back from the host")
        wheel, value = builder.reading["nodes"][HUE][:2]
        assert value == node
        turned = f"[...document.querySelectorAll('.n')].map(e => e.__node).find(n => n.id === '{wheel}')"
        until_true(b, f"!!{turned} && {turned}.turned === 0 && {turned}.props.orientation === 1", why="the wheel isn't drawn lying across")
        b.evaluate("document.getElementById('eplay').click()")
        left, top, width, height = b.evaluate(
            f"(() => {{ const r = {turned}.el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }})()")
        was = b.evaluate(x)                                                             # where the rocker left it: the host's too
        way = 1 if was <= 0.5 else -1                                                   # the way it has room to go
        b.drag([left + width * (0.5 - way * 0.25), top + height / 2], [left + width * (0.5 + way * 0.25), top + height / 2], steps=8)
        until_true(b, f"Math.abs({x} - {was + way * 0.25}) < 0.02 && {way} * {turned}.turned > 0.4 && {turned}.vals.x === 0.5",
                   why="a drag half along the wheel never moved the value a quarter of its range")
        b.drag([left + width * (0.5 + way * 0.4), top + height / 2], [left + width * (0.5 - way * 0.4), top + height / 2], steps=8)    # no end stop: on from there
        until_true(b, f"Math.abs({x} - {max(0.0, min(1.0, was - way * 0.15))}) < 0.02", why="a second stroke didn't go on from where the value was")
        b.evaluate("document.getElementById('earrange').click()")
        card = next(w["id"] for w in builder.reading["doc"]["pages"][0]["widgets"] if w["kind"] == "container")
        b.evaluate(f"{BUILDER}.select('{card}')")
        assert b.evaluate("document.getElementById('eturn').disabled && document.getElementById('ekind').disabled")     # a card has neither


@in_a_browser
def test_the_page_adds_a_modules_card_whole_from_add(served):
    host, builder, controller = served
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        _, source = setup_card(builder.reading["fresh"])
        b.evaluate("document.getElementById('eaddb').click()")
        b.evaluate("(() => { const f = document.getElementById('efind'); f.value = 'whole card'; f.dispatchEvent(new Event('input')); })()")
        name = source["id"].rsplit("/", 1)[1].replace("_", " ") + " · the whole card"
        offered = "[...document.querySelectorAll('#elist button')]"
        assert any(t.startswith(name) and "(container)" not in t for t in b.evaluate(f"{offered}.map(e => e.textContent)"))
        assert b.evaluate(f"{offered}.some(e => e.disabled)")                           # a Source panel card's controls belong to their own page
        b.evaluate(f"{offered}.find(e => e.textContent.startsWith({json.dumps(name)})).click()")
        until_true(b, f"({BUILDER}.selected || '').startsWith('added/container/')", why="the added card never came back selected")
        card = b.evaluate(f"{BUILDER}.selected")
        inner = [w["id"] for w in placed(builder.reading["doc"], "perform")[card][0]["widgets"]]
        assert len(inner) == len(source["widgets"])
        drawn = "[...document.querySelectorAll('.n')].map(e => e.__node.id)"
        until_true(b, f"{json.dumps([builder.reading['nodes'][i][0] for i in [card, *inner]])}.every(i => {drawn}.includes(i))",
                   why="the card and its controls aren't drawn")
        assert b.evaluate(f"{BUILDER}.state.undo").startswith("Add ")


@in_a_browser
def test_a_parameter_dragged_from_add_onto_the_page_is_a_control_that_plays_it_and_one_undo(served):
    """scoobiekw/MagicLumenSynth#834: every module is listed; a row dragged out lands where it is
    dropped, on the tab shown alone when This tab is picked."""
    host, builder, controller = served
    hue = "/lumensynth/uvc1_color/hue_shift"
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        b.evaluate("document.getElementById('eaddb').click()")
        rows = "[...document.querySelectorAll('#elist button')]"
        b.evaluate("(() => { const f = document.getElementById('efind'); f.value = 'uvc1_color hue'; f.dispatchEvent(new Event('input')); })()")

        def drag_out(x, y, steps=6):                                                    # a point of the canvas
            left, top, width, height = b.evaluate(f"(() => {{ const r = {rows}[0].getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }})()")
            to = b.evaluate(f"(() => {{ const r = document.getElementById('eov').getBoundingClientRect(); return [r.left + {x} * r.width / 1024, r.top + {y} * r.height / 768]; }})()")
            b.drag([left + width / 2, top + height / 2], to, steps=steps)
        drag_out(304, 304)
        until_true(b, f"({BUILDER}.selected || '').startsWith('added/fader/')", why="the control never came back selected")
        wid = b.evaluate(f"{BUILDER}.selected")
        w, frame = placed(builder.reading["doc"], "perform")[wid]
        assert w["bind"] == {"address": hue} and abs(frame[0] + frame[2] / 2 - 304) <= 8 and abs(frame[1] + frame[3] / 2 - 304) <= 8
        assert b.evaluate("document.getElementById('eghost')") is None and "tabs" not in w
        node = f"[...document.querySelectorAll('.n')].map(e => e.__node).find(n => n.id === '{builder.reading['nodes'][wid][0]}')"
        host.apply_control_message(hue + "/norm", [0.8])                                # it shows the host's value, and moves it
        until_true(b, f"Math.abs({node}?.vals.x - 0.8) < 0.01", why="the value isn't shown on the control")
        b.evaluate("document.getElementById('eplay').click()")
        left, top, width, height = b.evaluate(f"(() => {{ const r = {node}.el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }})()")
        b.drag([left + width / 2, top + height * 0.2], [left + width / 2, top + height * 0.7], steps=6)
        end = time.monotonic() + 5
        while host.control_readings([hue])[hue].norm > 0.6 and time.monotonic() < end:
            time.sleep(0.02)
        assert host.control_readings([hue])[hue].norm < 0.6
        b.evaluate("document.getElementById('earrange').click()")
        b.evaluate("document.getElementById('eundo').click()")
        until_true(b, f"!{BUILDER}.items.some(i => i.id === '{wid}')", why="Undo left the control")
        assert controller_layout.FIELD not in host.patch()                              # the one step it was
        b.evaluate("document.getElementById('eonly').click()")
        drag_out(304, 304, steps=1)                                                     # so quick its first move is outside the list
        until_true(b, f"({BUILDER}.state.undo || '').endsWith(' alone')", why="the control never came back added to the tab alone")
        until_true(b, f"({BUILDER}.selected || '').startsWith('added/fader/')", why="another control was selected than the one added")
        tab = b.evaluate(f"{BUILDER}.here.tab.id")
        assert [w["tabs"] for i, (w, _) in placed(builder.reading["doc"], "perform").items() if i.startswith("added/")] == [[tab]]
        b.evaluate(f"{rows}[0].click()")                                                # by keyboard, after a drag: with no pointer down before it
        until_true(b, f"{BUILDER}.items.filter(i => i.id.startsWith('added/')).length === 2", why="a row activated after a drag added nothing")


@in_a_browser
def test_the_page_binds_names_and_colours_a_control_from_edit(served):
    """scoobiekw/MagicLumenSynth#833: Edit… lists what can change of the control selected; the
    parameter is found by name, and what the page then draws plays and shows it."""
    host, builder, controller = served
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        assert b.evaluate("document.getElementById('eedit').disabled")                  # nothing selected
        b.evaluate(f"{BUILDER}.select('{SATURATION}')")
        b.evaluate("document.getElementById('eedit').click()")
        b.evaluate("document.querySelector('#emenu [data-field=address]').click()")
        listed = "[...document.querySelectorAll('#elist button')]"
        assert b.evaluate(f"{listed}.length") > 20 and "Follows the tabs" in b.evaluate(f"{listed}[0].textContent")     # the Library's places
        b.evaluate("(() => { const f = document.getElementById('efind'); f.value = 'contrast'; f.dispatchEvent(new Event('input')); })()")
        assert b.evaluate(f"{listed}.map(e => e.textContent)")[0].startswith("Contrast")    # the one that follows the tabs first
        b.evaluate(f"{listed}[0].click()")
        until_true(b, f"({BUILDER}.state.undo || '').startsWith('Bind ')", why="the binding never came back from the host")
        node = f"[...document.querySelectorAll('.n')].map(e => e.__node).find(n => n.id === '{builder.reading['nodes'][SATURATION][0]}')"
        until_true(b, f"({node} || {{props: {{}}}}).props.tag?.includes('/contrast')", why="the page doesn't draw the new control")
        host.apply_control_message("/lumensynth/side_a_s1_color/contrast/norm", [0.8])      # feedback: the host's value shows on it
        until_true(b, f"Math.abs({node}.vals.x - 0.8) < 0.01", why="the value isn't shown on the control")
        b.evaluate("document.getElementById('eplay').click()")                          # and played, it moves the parameter
        left, top, width, height = b.evaluate(f"(() => {{ const r = {node}.el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }})()")
        b.drag([left + width / 2, top + height * 0.2], [left + width / 2, top + height * 0.7], steps=6)
        end = time.monotonic() + 5
        contrast = "/lumensynth/side_a_s1_color/contrast"

        def norm():
            return host.control_readings([contrast])[contrast].norm
        while abs(norm() - 0.8) < 0.2 and time.monotonic() < end:
            time.sleep(0.02)
        assert norm() < 0.6
        b.evaluate("document.getElementById('earrange').click()")
        b.evaluate(f"{BUILDER}.select('{SATURATION}')")
        b.evaluate("document.getElementById('eedit').click()")
        b.evaluate("(() => { const f = document.getElementById('ename'); f.value = 'Bite'; f.dispatchEvent(new Event('change')); })()")
        until_true(b, "[...document.querySelectorAll('.n')].some(e => e.textContent === 'Bite' && e.getClientRects().length)", why="the name isn't drawn")
        assert b.evaluate("document.getElementById('emenu').classList.contains('open')")    # still open, for the next change
        b.evaluate("document.querySelectorAll('#emenu .esw button')[3].click()")
        until_true(b, f"({BUILDER}.state.undo || '').startsWith('Color ')", why="the color never came back")
        b.evaluate("[...document.querySelectorAll('#emenu .eopt button')].find(e => e.textContent === 'Springs back').click()")
        until_true(b, f"{BUILDER}.items.find(i => i.id === '{SATURATION}')?.w.settings.spring === true", why="the setting never came back")


@in_a_browser
def test_the_page_edits_the_tab_shown_alone_and_the_others_keep_theirs(served):
    """scoobiekw/MagicLumenSynth#837: with This tab picked an arrow key moves the control on the tab
    shown; the tab row then shows each tab its own, and Regenerate puts the one back."""
    host, builder, controller = served
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        first, second = (t["id"] for t in builder.reading["doc"]["pages"][0]["tabs"][:2])
        assert b.evaluate(f"{BUILDER}.here.tab.id") == first and b.evaluate("document.getElementById('eonly').textContent") == "All tabs"
        drawn = (f"(() => {{ const it = {BUILDER}.items.find(i => i.id.replace(/~+$/, '') === '{SATURATION}'); if (!it) return null;"
                 f" const n = [...document.querySelectorAll('.n')].find(e => {BUILDER}.state.nodes[it.id].includes(e.__node.id) && e.getClientRects().length);"
                 " const s = document.getElementById('eov').getBoundingClientRect(); return [it.frame[0], Math.round((n.getBoundingClientRect().left - s.left) * 1024 / s.width)]; })()")
        was = b.evaluate(drawn)
        b.evaluate("document.getElementById('eonly').click()")
        b.evaluate(f"{BUILDER}.select('{SATURATION}')")
        b.evaluate("window.dispatchEvent(new KeyboardEvent('keydown', {key: 'ArrowRight'}))")
        until_true(b, f"({BUILDER}.state.undo || '').endsWith(' alone')", why="the move never came back from the host")
        until_true(b, f"JSON.stringify({drawn}) === '{json.dumps([v + 8 for v in was], separators=(',', ':'))}'", why="the control isn't drawn moved")
        row = "[...document.querySelectorAll('.n')].find(e => (e.__node.tag || '').startsWith('tabs page1') && e.getClientRects().length)"

        def pick(k):
            left, top, width, height, steps = b.evaluate(
                f"(() => {{ const e = {row}, r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height, e.__node.props.steps]; }})()")
            x = left + width * (k + 0.5) / steps
            b.evaluate("document.getElementById('eplay').click()")
            b.drag([x, top + height / 2], [x, top + height / 2 + 1], steps=1)
            b.evaluate("document.getElementById('earrange').click()")
        pick(1)
        until_true(b, f"{BUILDER}.here.tab?.id === '{second}'", why="the second tab never showed")
        assert b.evaluate(drawn) == was                                                 # its own place still
        assert b.evaluate(f"{BUILDER}.items.filter(i => i.id.replace(/~+$/, '') === '{SATURATION}').length") == 1
        pick(0)
        until_true(b, f"{BUILDER}.here.tab?.id === '{first}'", why="the first tab never showed again")
        assert b.evaluate(drawn) == [v + 8 for v in was]
        b.evaluate("document.getElementById('eregen').click()")
        b.evaluate("[...document.querySelectorAll('#emenu button')].find(e => e.textContent.startsWith('This tab')).click()")
        until_true(b, f"JSON.stringify({drawn}) === '{json.dumps(was, separators=(',', ':'))}'", why="the tab isn't as generated again")
        assert controller_layout.FIELD not in host.patch()


@in_a_browser
def test_the_page_lists_a_warning_of_the_whole_layout_on_every_page(served, monkeypatch):
    """The node budget's warning (scoobiekw/MagicLumenSynth#838) is no one page's: the bar counts
    it and the warnings' list shows it whichever page is shown."""
    host, builder, controller = served
    monkeypatch.setattr(controller_layout, "NODE_BUDGET", 100)
    shown = "[...document.querySelectorAll('#emenu p, #emenu button')].map(e => e.textContent)"
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        assert b.evaluate(f"{BUILDER}.state.warnings.map(w => w.rule)") == [7]
        assert b.evaluate("document.getElementById('ewarn').textContent") == "\u26a0 1"
        b.evaluate("document.getElementById('ewarn').click()")
        listed = b.evaluate(shown)
        assert len(listed) == 1 and "nodes, over the 100" in listed[0]
        b.evaluate("document.getElementById('edone').click()")
        until_true(b, f"!{BUILDER}.on", why="Done never left edit mode")
