"""A patch's Layout document onto the served tree (scoobiekw/MagicLumenSynth#688, step 2;
layout_tree.py): what the web controller and TouchOSC draw is the generated layout arranged by
the patch's "controller_layout". The check throughout is the document's own: the arranged tree,
read back (controller_layout.from_tree), stands as the document says. On the Performance
instrument's layout; skips without an OpenGL 3.3 context (the Host that makes it)."""
import copy
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import standalone_context  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from test_lumensynth_controller_layout import instrument_layout  # noqa: E402
from test_lumensynth_controller_layout import widget  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def instrument(ctx, tmp_path_factory):
    return instrument_layout(ctx, tmp_path_factory.mktemp("instrument"))


def frames(doc):
    """{widget id: (its frame on the canvas, its "moves")} of every widget of `doc`."""
    return {w["id"]: (frame, (w.get("settings") or {}).get("moves")) for p in doc["pages"]
            for w, frame in controller_layout.placed(p)}


def edit(fresh, page, wid, change):
    """`fresh` with widget `wid` of its page number `page` edited by `change(widget)`, for every tab
    that shows it: (the document in full, the section a patch stores)."""
    doc = copy.deepcopy(fresh)
    p = doc["pages"][page]
    controller_layout.mark_edited(p, controller_layout.scopes(p)[wid])
    change(next(w for w, _ in controller_layout.placed(p) if w["id"] == wid))
    return doc, controller_layout.stored(doc)


def arranged(root, section):
    """(the tree arranged by `section`, read back as a document; the notes)."""
    tree = copy.deepcopy(root)
    notes = layout_tree.arrange(tree, section)
    return controller_layout.from_tree(tree), notes, tree


def names(tree):
    out = {}

    def walk(n):
        out[controller_layout._name(n)] = n
        for c in n[5]:
            walk(c)
    walk(tree)
    return out


def alone(fresh, kind):
    """A widget of that kind that one Perform tab alone shows (on its module's card)."""
    perform = fresh["pages"][0]
    where = controller_layout.scopes(perform)
    return next(w["id"] for w, _ in controller_layout.placed(perform)
                if w["kind"] == kind and len(where[w["id"]]) == 1 and where[w["id"]] != [None])


def shifted(dx, dy, wider=1):
    def change(widget):
        x, y, w, h = widget["frame"]
        widget["frame"] = [x + dx, y + dy, w * wider, h]
    return change


def test_a_patch_with_nothing_edited_is_served_as_the_generator_made_it(instrument):
    root, _, fresh = instrument
    for section in (None, {}, controller_layout.empty(), controller_layout.stored(fresh), fresh):
        tree = copy.deepcopy(root)
        assert layout_tree.arrange(tree, section) == [] and tree == root


def test_a_widget_moved_and_resized_stands_so_in_the_served_tree_with_its_name(instrument):
    root, _, fresh = instrument
    wid = alone(fresh, "fader")
    x, y, w, h = frames(fresh)[wid][0]
    doc, section = edit(fresh, 0, wid, shifted(40, -16, wider=2))
    shown, notes, tree = arranged(root, section)
    assert notes == [] and frames(shown) == frames(doc)             # that one moved, nothing else
    assert frames(shown)[wid][0] == [x + 40, y - 16, w * 2, h]
    before, after = names(root), names(tree)
    moved = [n for n in before if before[n][2] != after[n][2]]
    control = next(n for n in moved if not n.endswith(("_name", "_label")))
    assert len(moved) > 1 and all(n.startswith(control) for n in moved)     # the fader and what is drawn with it
    assert [before[n][3:5] for n in moved] == [after[n][3:5] for n in moved]    # what they play is the generator's


def test_a_widget_deleted_from_an_edited_tab_is_not_served(instrument):
    root, _, fresh = instrument
    wid = alone(fresh, "fader")
    doc = copy.deepcopy(fresh)
    perform = doc["pages"][0]
    controller_layout.mark_edited(perform, controller_layout.scopes(perform)[wid])
    for w, _ in controller_layout.placed(perform):
        if w["kind"] == "container":
            w["widgets"] = [c for c in w["widgets"] if c["id"] != wid]
    shown, notes, tree = arranged(root, controller_layout.stored(doc))
    assert notes == [] and frames(shown) == frames(doc) and wid not in frames(shown)
    assert len(names(root)) - len(names(tree)) >= 2                 # the fader and its name


def test_a_card_moved_takes_its_controls_with_it(instrument):
    root, _, fresh = instrument
    perform = fresh["pages"][0]
    card = next(w["id"] for w in perform["widgets"] if w["kind"] == "container")
    doc, section = edit(fresh, 0, card, shifted(8, 24))
    shown, notes, _ = arranged(root, section)
    assert notes == [] and frames(shown) == frames(doc)
    inside = next(c["id"] for c in next(c for c in perform["widgets"] if c["id"] == card)["widgets"])
    assert frames(shown)[inside][0][:2] == [frames(fresh)[inside][0][0] + 8, frames(fresh)[inside][0][1] + 24]


def test_a_nest_pad_moved_stands_there_whatever_its_output_routes(instrument):
    """A Nest control stands where its tag says for each routed input ("moves"): moved in the
    builder it has one place, and its tag says that for every input."""
    root, _, fresh = instrument
    wid = "nest:sources/mark_xy/1"
    assert frames(fresh)[wid][1]                                     # the generator's: a place for each input

    def move(widget):
        widget["frame"] = [700, 455, 256, 256]
        del widget["settings"]["moves"]
    doc, section = edit(fresh, 1, wid, move)
    shown, notes, tree = arranged(root, section)
    assert notes == [] and frames(shown) == frames(doc) and frames(shown)[wid] == ([700, 455, 256, 256], None)
    crosspoint = "nest:sources/crosspoint/place1"
    doc, section = edit(fresh, 1, crosspoint, lambda widget: widget.update(frame=[26, 58, 100, 44]))
    shown, notes, _ = arranged(root, section)
    assert notes == [] and frames(shown) == frames(doc)


def test_what_the_tree_cant_show_yet_is_noted_and_left_as_the_generator_made_it(instrument):
    root, _, fresh = instrument
    doc = copy.deepcopy(fresh)
    perform = doc["pages"][0]
    controller_layout.mark_edited(perform, [None])
    perform["widgets"].append(widget("w-new", frame=(900, 100, 48, 200), bind={"address": "/lumensynth/crossfader/crossfade"}))
    shown, notes, _ = arranged(root, controller_layout.stored(doc))
    assert notes == ['"w-new" on page "perform" is not one the generator makes'] and frames(shown) == frames(fresh)
    # one side's tab edited alone: the Saturation fader it shares with the other three can't stand apart yet
    doc = copy.deepcopy(fresh)
    perform = doc["pages"][0]
    controller_layout.mark_edited(perform, ["side_a_src1"])
    fader = next(w for w, _ in controller_layout.placed(perform) if w["id"] == "perform/fader/side_a_s1_color/saturation")
    fader["frame"] = [fader["frame"][0] + 30, *fader["frame"][1:]]
    shown, notes, _ = arranged(root, controller_layout.stored(doc))
    assert notes == ['"perform/fader/side_a_s1_color/saturation" on page "perform" differs between the tabs that share it']
    assert frames(shown) == frames(fresh)
    rebound = edit(fresh, 0, alone(fresh, "fader"), lambda w: w.update(bind={"address": "/lumensynth/crossfader/crossfade"}))[1]
    assert "plays something else" in arranged(root, rebound)[1][0]
    with pytest.raises(controller_layout.LayoutDocumentError):
        layout_tree.arrange(copy.deepcopy(root), {"version": 1, "pages": [{"id": "p", "ownership": "edited"}]})
