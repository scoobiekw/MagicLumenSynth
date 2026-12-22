"""A patch's Layout document onto the served tree (scoobiekw/MagicLumenSynth#688, step 2;
layout_tree.py): what the web controller and TouchOSC draw is the generated layout arranged by
the patch's "controller_layout". The check throughout is the document's own: the arranged tree,
read back (layout_tree.from_tree), stands as the document says. On the Performance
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
from lumensynth import layout_builder  # noqa: E402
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
    return layout_tree.from_tree(tree), notes, tree


def names(tree):
    out = {}

    def walk(n):
        out[layout_tree._name(n)] = n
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


def built(root, fresh, *ops):
    """The builder's edits `ops` done one after another to the generator's document `fresh`: (the
    document in full, the tree arranged by it read back, the notes, the tree, {widget id: its
    nodes' names, the control first})."""
    section = None
    for op in ops:
        section, _ = layout_builder.edit(section, fresh, op)
    tree, reading = copy.deepcopy(root), {}
    notes = layout_tree.arrange(tree, section, None, reading)
    ids = {n[0]: name for name, n in names(tree).items()}
    return (controller_layout.drawn(controller_layout.check(section), fresh), layout_tree.from_tree(tree), notes, tree,
            {wid: [ids[i] for i in nodes] for wid, nodes in reading["nodes"].items()})


def test_a_fader_turned_is_served_lying_across_with_its_name_on_it(instrument):
    root, _, fresh = instrument
    wid = alone(fresh, "fader")
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "turn", "page": "perform", "id": wid})
    assert notes == [] and frames(shown) == frames(doc)
    read = next(w for w, _ in controller_layout.placed(shown["pages"][0]) if w["id"] == wid)
    assert read["settings"]["orientation"] == "horizontal"             # read back from the served tree
    before, after, control = names(root), names(tree), nodes[wid][0]
    assert layout_tree._prop(before[control], "orientation") == 0 and layout_tree._prop(after[control], "orientation") == 1
    assert before[control][3:5] == after[control][3:5]                  # it plays what it played
    x, y, w, h = layout_tree._prop(after[control], "frame")
    lx, ly, lw, lh = layout_tree._prop(after[control + "_name"], "frame")
    assert w > h and lh >= 12 and x <= lx and lx + lw <= x + w and y <= ly and ly + lh <= y + h    # its name, readable, on it
    doc, shown, notes, tree, _ = built(root, fresh, *[{"do": "turn", "page": "perform", "id": wid}] * 2)
    assert notes == [] and frames(shown) == frames(doc)                 # stood up again: as the generator's, where it stands now
    assert layout_tree._prop(names(tree)[control], "orientation") == 0


def test_a_tab_row_turned_is_served_as_a_column_of_its_tabs(instrument):
    root, _, fresh = instrument
    wid = next(w["id"] for w in fresh["pages"][0]["widgets"] if w["kind"] == "tab_row")
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "turn", "page": "perform", "id": wid},
                                           {"do": "move", "page": "perform", "id": wid, "frame": [8, 64, 96, 480]})
    assert notes == [] and frames(shown) == frames(doc)
    read = next(w for w in shown["pages"][0]["widgets"] if w["id"] == wid)
    assert read["settings"]["orientation"] == "vertical"
    after, row = names(tree), nodes[wid][0]
    steps = layout_tree._prop(after[row], "steps")
    assert steps > 1 and layout_tree._prop(after[row], "orientation") == 0
    assert layout_tree._prop(after[row], "frame") == [8.0, 64.0, 96.0, 480.0]
    for k in range(steps):                                              # each tab's text and colour on its own step, down the row
        for part in (f"{row}_{k + 1}", f"{row}_{k + 1}_tab"):
            x, y, w, h = layout_tree._prop(after[part], "frame")
            assert 8 <= x and x + w <= 104 and abs(y - (64 + k * 480 / steps)) <= 2 and abs(h - 480 / steps) <= 3


def test_what_the_tree_cant_show_yet_is_noted_and_left_as_the_generator_made_it(instrument):
    root, _, fresh = instrument
    doc = copy.deepcopy(fresh)
    perform = doc["pages"][0]
    controller_layout.mark_edited(perform, [None])
    perform["widgets"].append(widget("w-new", frame=(900, 100, 48, 200), bind={"address": "/lumensynth/nothing/made"}))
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


# --- a PTZ camera's panel on the Nest page (scoobiekw/MagicLumenSynth#840): a group the layout
# shows while a tab's output routes the camera's input, by the box beside it, <group>_routes

ZOOM = "nest:sources/fader/ndi_ptz_head/zoom"
PANEL = "page15_camera3"                    # the generator's group for the instrument's PTZ input, 3


def above(tree):
    """{a node's name: the node it is a child of}."""
    out = {}

    def walk(n):
        for c in n[5]:
            out[layout_tree._name(c)] = n
            walk(c)
    walk(tree)
    return out


def control_of(root, wid):
    """The name of the control widget `wid` was read from."""
    nodes = {}
    layout_tree.from_tree(root, None, nodes)
    return layout_tree._name(nodes[wid][2][0])


def shows_for(doc, wid):
    return next(w for p in doc["pages"] for w, _ in controller_layout.placed(p) if w["id"] == wid)["settings"]["inputs"]


def test_a_ptz_panels_control_moved_on_its_card_stays_in_the_panel(instrument):
    root, _, fresh = instrument
    control = control_of(root, ZOOM)
    assert layout_tree._name(above(root)[control]) == PANEL
    doc, section = edit(fresh, 1, ZOOM, shifted(8, -16))
    shown, notes, tree = arranged(root, section)
    assert notes == [] and frames(shown) == frames(doc) and shows_for(shown, ZOOM) == [3]
    assert layout_tree._name(above(tree)[control]) == PANEL and layout_tree._name(above(tree)[control + "_name"]) == PANEL
    assert names(tree)[PANEL][2] == names(root)[PANEL][2]              # the panel itself as it was
    before, after = names(root), names(tree)
    assert sorted(n for n in before if before[n][2] != after[n][2]) == [control, control + "_name"]


def test_a_ptz_panels_control_moved_off_its_card_is_still_shown_only_for_its_input(instrument):
    """Off the panel's group it would be cut off by it (TouchOSC draws a group's controls inside
    its frame), and a bigger group would lie over the grid: the control gets a group of its own, no
    bigger than it and its name, shown by a box of its own as the panel is by its."""
    root, _, fresh = instrument
    control = control_of(root, ZOOM)
    card = next(w for w in fresh["pages"][1]["widgets"] if w["kind"] == "container")

    def over_the_grid(widget):                      # its frame is from its card's corner
        widget["frame"] = [600 - card["frame"][0], 96 - card["frame"][1], 40, 200]
    doc, section = edit(fresh, 1, ZOOM, over_the_grid)
    shown, notes, tree = arranged(root, section)
    assert notes == [] and frames(shown) == frames(doc)
    assert frames(shown)[ZOOM][0] == [600, 96, 40, 200] and shows_for(shown, ZOOM) == [3]
    after, up = names(tree), above(tree)
    own = up[control]
    page = up[PANEL]
    assert own is up[control + "_name"] and own is not after[PANEL] and up[layout_tree._name(own)] is page
    box = after[layout_tree._name(own) + "_routes"]
    assert up[layout_tree._name(box)] is page and box[2:5] == [
        [p if p[1] not in ("name", "frame") else [p[0], p[1], layout_tree._prop(box, p[1])] for p in after[PANEL + "_routes"][2]],
        *after[PANEL + "_routes"][3:5]]                                # the panel's box again: its script, its routes, its input
    assert box[0] not in (after[PANEL + "_routes"][0], own[0]) and own[0] != after[PANEL][0]
    for key in ("visible", "interactive", "background"):
        assert layout_tree._prop(own, key) == layout_tree._prop(after[PANEL], key)
    gx, gy, gw, gh = layout_tree._prop(own, "frame")
    px, py = layout_tree._prop(page, "frame")[:2]
    inside = [layout_tree._prop(n, "frame") for n in own[5]]
    assert [gx + px, gy + py] == [min(600, *(gx + px + f[0] for f in inside)), 96]         # its corner the control's, or its name's
    assert all(0 <= x and 0 <= y and x + w <= gw and y + h <= gh for x, y, w, h in inside)
    assert gw <= 60 and gh <= 202                                      # the control and its name, not the page
    assert len(after[PANEL][5]) == len(names(root)[PANEL][5]) - 2
    again = copy.deepcopy(root)
    layout_tree.arrange(again, section)
    same = again == tree                                               # (not in the assert: pytest would diff two whole layouts)
    assert same                                                        # the same ids each time it is made


def test_a_ptz_panels_card_moved_takes_the_panel_and_a_control_removed_is_not_served(instrument):
    root, _, fresh = instrument
    card = next(w["id"] for w in fresh["pages"][1]["widgets"] if w["kind"] == "container")
    doc, section = edit(fresh, 1, card, shifted(16, -104))
    shown, notes, tree = arranged(root, section)
    assert notes == [] and frames(shown) == frames(doc) and shows_for(shown, ZOOM) == [3]
    x, y, w, h = layout_tree._prop(names(root)[PANEL], "frame")
    assert layout_tree._prop(names(tree)[PANEL], "frame") == [x + 16, y - 104, w, h]
    assert [n[0] for n in names(tree)[PANEL][5]] == [n[0] for n in names(root)[PANEL][5]]      # all of it, in its group still
    assert [layout_tree._prop(n, "frame") for n in names(tree)[PANEL][5]] == [layout_tree._prop(n, "frame") for n in names(root)[PANEL][5]]
    # the builder's own edits, one on another: the card moved, a control then moved on it and one off it; the card made smaller
    cx, cy, cw, ch = frames(fresh)[card][0]
    moves = [{"do": "move", "page": "nest:sources", "id": card, "frame": [cx + 16, cy - 104, cw, ch]},
             {"do": "move", "page": "nest:sources", "id": ZOOM, "frame": [344, 432, 40, 202]},
             {"do": "move", "page": "nest:sources", "id": "nest:sources/fader/ndi_ptz_head/gain", "frame": [960, 40, 40, 202]}]
    doc, shown, notes, tree, nodes = built(root, fresh, *moves)
    assert notes == [] and frames(shown) == frames(doc)
    up = above(tree)
    assert layout_tree._name(up[nodes[ZOOM][0]]) == PANEL and layout_tree._name(up[nodes["nest:sources/fader/ndi_ptz_head/gain"][0]]) != PANEL
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "move", "page": "nest:sources", "id": card, "frame": [cx, cy, cw // 2, ch]})
    assert notes == [] and frames(shown) == frames(doc)
    assert layout_tree._prop(names(tree)[PANEL], "frame")[2] == w / 2    # the panel as wide as its card: what stands past it, apart
    assert all(shows_for(shown, i) == [3] for i in nodes if isinstance(i, str) and "ndi_ptz_head" in i and i.startswith("nest:"))
    doc = copy.deepcopy(fresh)
    nest = doc["pages"][1]
    controller_layout.mark_edited(nest, [None])
    held = next(w for w in nest["widgets"] if w["id"] == card)
    held["widgets"] = [w for w in held["widgets"] if w["id"] != ZOOM]
    shown, notes, tree = arranged(root, controller_layout.stored(doc))
    assert notes == [] and frames(shown) == frames(doc) and ZOOM not in frames(shown)
    assert len(names(root)[PANEL][5]) - len(names(tree)[PANEL][5]) == 2    # the fader and its name


def test_a_setup_control_is_still_copied_from_setup_when_the_nest_panel_has_it_too(instrument):
    """The builder's Add copies the generator's control that plays the same: the Setup page's, not
    the panel's, which follows the routing and is in the panel's colours."""
    root, _, fresh = instrument
    setup_zoom = next(w["id"] for p in fresh["pages"] if p["menu"] == "setup" for w, _ in controller_layout.placed(p)
                      if w.get("bind") == {"address": "/lumensynth/ndi_ptz_head/zoom"})
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "add", "page": "perform", "from": setup_zoom, "at": [400, 300]})
    added = next(i for i in nodes if isinstance(i, str) and i.startswith("added/fader/"))
    assert notes == [] and nodes[added][0].startswith(nodes[setup_zoom][0] + "~")


def test_a_nest_page_edited_before_the_panel_was_read_keeps_the_panel_as_the_generator_made_it(instrument):
    """A page stored before scoobiekw/MagicLumenSynth#840 has none of the panel's widgets, which is
    not a panel taken out control by control: it is served as generated, and noted, until the
    page is regenerated (a card removed whole reads the same, and is kept the same)."""
    root, _, fresh = instrument
    doc = copy.deepcopy(fresh)
    nest = doc["pages"][1]
    controller_layout.mark_edited(nest, [None])
    place = next(w for w in nest["widgets"] if w["kind"] == "crosspoint")
    place["frame"][0] += 8
    nest["widgets"] = [w for w in nest["widgets"] if w["kind"] != "container"]      # as the reader made the page then
    shown, notes, tree = arranged(root, controller_layout.stored(doc))
    assert notes == ['the PTZ camera\'s panel for input 3 on page "nest:sources" is not in the page\'s layout: '
                     "it is as the generator made it until the page is regenerated"]
    assert names(tree)[PANEL] == names(root)[PANEL] and names(tree)[PANEL + "_routes"] == names(root)[PANEL + "_routes"]
    assert frames(shown)[place["id"]] == frames(doc)[place["id"]] != frames(fresh)[place["id"]]
    assert frames(shown)[ZOOM] == frames(fresh)[ZOOM]
