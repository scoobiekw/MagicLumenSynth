"""A patch's Layout document onto the served tree (scoobiekw/MagicLumenSynth#688, step 2;
layout_tree.py): what the web controller and TouchOSC draw is the generated layout arranged by
the patch's "controller_layout". The check throughout is the document's own: the arranged tree,
read back (layout_tree.from_tree), stands as the document says. The .tosc file File > Export
writes is arranged the same way (layout_tree.exported, scoobiekw/MagicLumenSynth#838). On the
Performance instrument's layout; skips without an OpenGL 3.3 context (the Host that makes it)."""
import copy
import os
import sys
import xml.etree.ElementTree as ET
import zlib
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth.app import App as InProcess  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_controller_layout import INSTRUMENT  # noqa: E402
from test_lumensynth_controller_layout import instrument_layout  # noqa: E402
from test_lumensynth_controller_layout import no_devices  # noqa: E402
from test_lumensynth_controller_layout import widget  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def instrument(ctx, tmp_path_factory):
    return instrument_layout(ctx, tmp_path_factory.mktemp("instrument"))


@pytest.fixture
def buttons(as_buttons, ctx, tmp_path):
    """`instrument`, its choices generated as buttons (as_buttons)."""
    return instrument_layout(ctx, tmp_path)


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
    """A Source panel control stands where its tag says for each routed input ("moves"): moved in the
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


def stands(doc):
    """Where each widget of `doc` stands, whatever its id (a swapped kind's is read back under its new kind's)."""
    return sorted(str(at) for at in frames(doc).values())


def test_a_fader_made_a_zoom_rocker_is_served_as_two_buttons_that_nudge_its_value(instrument):
    root, _, fresh = instrument
    wid = alone(fresh, "fader")
    swap = {"do": "kind", "page": "perform", "id": wid, "kind": "zoom_rocker"}
    doc, shown, notes, tree, nodes = built(root, fresh, swap, {"do": "move", "page": "perform", "id": wid, "frame": [400, 200, 64, 160]})
    assert notes == [] and stands(shown) == stands(doc)
    read = next(w for w, at in controller_layout.placed(shown["pages"][0]) if at == [400, 200, 64, 160])
    assert read["kind"] == "zoom_rocker" and read["settings"] == {"step": 0.05, "repeat": 0.1}
    before, after = names(root), names(tree)
    up, down, value = nodes[wid][:3]
    assert value in before and before[value][0] == after[value][0] and before[value][4] == after[value][4]   # the fader's own: it sends
    assert layout_tree._prop(after[value], "interactive") is False        # and shows the value, a bar beside them, never touched
    for name, step in ((up, "0.05"), (down, "-0.05")):
        button = after[name]
        assert layout_tree._TYPES[button[1]] == "BUTTON" and touchosc_export.ROCKER_SCRIPT in layout_tree._prop(button, "script")
        assert layout_tree._prop(button, "tag") == f"rocker {value} {step} 100"
        assert layout_tree._prop(button, "color") == layout_tree._prop(after[value], "color")
        assert layout_tree._prop(button, "frame")[3] >= 44
    assert layout_tree._prop(after[up], "frame")[1] < layout_tree._prop(after[down], "frame")[1]    # up over down
    again = built(root, fresh, swap, {"do": "move", "page": "perform", "id": wid, "frame": [400, 200, 64, 160]})
    assert again[4] == nodes and names(again[3])[up][0] == after[up][0]   # the same ids each time it is made
    doc, shown, notes, tree, nodes = built(root, fresh, swap, {"do": "kind", "page": "perform", "id": wid, "kind": "fader"})
    assert notes == [] and tree == root                                 # a fader again: as the generator made it


def test_a_zoom_rocker_wider_than_tall_has_down_at_its_left_and_an_added_one_is_served_too(instrument):
    root, _, fresh = instrument
    _, source = next((p["id"], w) for p in fresh["pages"] if p["menu"] == "setup" and "tabs" not in p
                     for w, _ in controller_layout.placed(p) if w["kind"] == "fader" and not layout_tree.uncopied(w))
    section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": "perform", "from": source["id"], "at": [400, 300]})
    added = next(w["id"] for w, _ in controller_layout.placed(controller_layout.drawn(controller_layout.check(section), fresh)["pages"][0])
                 if w["id"].startswith("added/"))
    tree, reading = copy.deepcopy(root), {}
    for op in ({"do": "kind", "page": "perform", "id": added, "kind": "zoom_rocker"},
               {"do": "move", "page": "perform", "id": added, "frame": [400, 304, 200, 56]}):
        section, _ = layout_builder.edit(section, fresh, op)
    assert layout_tree.arrange(tree, section, None, reading) == []
    by_id = {n[0]: n for n in names(tree).values()}
    up, down, value = (by_id[i] for i in reading["nodes"][added][:3])
    assert layout_tree._prop(down, "frame")[0] < layout_tree._prop(up, "frame")[0]
    assert layout_tree._prop(up, "tag").split()[1] == layout_tree._name(value) and layout_tree._name(value) not in names(root)
    assert layout_tree._prop(value, "orientation") == 1                 # its bar lies under them


def test_a_card_added_whole_is_served_as_a_copy_of_the_card_and_of_each_of_its_controls(instrument):
    root, _, fresh = instrument
    source = next(w for p in fresh["pages"] if p["menu"] == "setup" and "tabs" not in p
                  for w in p["widgets"] if w["kind"] == "container" and not layout_tree.uncopied(w))
    section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": "perform", "from": source["id"], "at": [8, 40]})
    doc = controller_layout.drawn(controller_layout.check(section), fresh)
    card = next(w for w in doc["pages"][0]["widgets"] if w["id"].startswith("added/container/"))
    section, _ = layout_builder.edit(section, fresh, {"do": "move", "page": "perform", "id": card["id"], "frame": [16, 48, *card["frame"][2:]]})
    tree, reading = copy.deepcopy(root), {}
    assert layout_tree.arrange(tree, section, None, reading) == []
    by_id = {n[0]: n for n in names(tree).values()}
    assert len(by_id) == len(names(tree))                                # every node an id and a name of its own
    box = by_id[reading["nodes"][card["id"]][0]]
    assert layout_tree._rect(box) == [16, 48, *card["frame"][2:]]        # the Perform page's corner is the canvas's
    for mine, theirs in zip(card["widgets"], source["widgets"]):
        control, made = by_id[reading["nodes"][mine["id"]][0]], by_id[reading["nodes"][theirs["id"]][0]]
        assert control[1] == made[1] and control[4] == made[4]           # the same control, playing the same
        assert layout_tree._rect(control) == [16 + mine["frame"][0], 48 + mine["frame"][1], *layout_tree._rect(made)[2:]]
    named = layout_tree._name(box).removesuffix("_card")                 # its Bypass's copy finds it by name, as the generator's does
    assert layout_tree._name(box).endswith("_card") and named in names(tree) and named not in names(root)
    shown = layout_tree.from_tree(tree)                                  # read back: a card where it was put, holding its widgets
    back = next(w for w in shown["pages"][0]["widgets"] if w["kind"] == "container" and w["frame"] == [16, 48, *card["frame"][2:]])
    held = [(w["kind"], w["frame"]) for w in back["widgets"]]            # (and what of the Perform page it was put over)
    assert all((w["kind"], w["frame"]) in held for w in card["widgets"])


def test_a_copy_on_a_later_page_of_a_fader_made_a_wheel_is_still_a_fader_of_its_own(instrument):
    root, _, fresh = instrument
    wid = alone(fresh, "fader")
    later = next(p["id"] for p in fresh["pages"][1:] if "tabs" not in p)
    section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": later, "from": wid, "at": [400, 300]})
    section, _ = layout_builder.edit(section, fresh, {"do": "kind", "page": "perform", "id": wid, "kind": "wheel"})
    tree, reading = copy.deepcopy(root), {}
    assert layout_tree.arrange(tree, section, None, reading) == []
    added = next(i for i in reading["nodes"] if i.startswith("added/"))
    by_id = {n[0]: n for n in names(tree).values()}
    control, wheel = by_id[reading["nodes"][added][0]], by_id[reading["nodes"][wid][0]]
    assert touchosc_export.WHEEL_SCRIPT in layout_tree._prop(wheel, "script")
    assert touchosc_export.WHEEL_SCRIPT not in (layout_tree._prop(control, "script") or "")     # the copy: the fader as the generator made it
    assert layout_tree._prop(control, "interactive") is not False and control[4][1] != []       # touched, and it sends
    assert len(reading["nodes"][added]) == len(reading["nodes"][wid]) - 1                       # no wheel among its nodes
    assert len(names(tree)) == len({n[0] for n in names(tree).values()})


def test_a_fader_made_a_wheel_is_served_as_a_fader_with_the_wheels_script_beside_the_value(instrument):
    root, _, fresh = instrument
    wid = alone(fresh, "fader")
    swap = {"do": "kind", "page": "perform", "id": wid, "kind": "wheel"}
    doc, shown, notes, tree, nodes = built(root, fresh, swap)
    assert notes == [] and stands(shown) == stands(doc)
    at = frames(doc)[wid][0]
    read = next(w for w, frame in controller_layout.placed(shown["pages"][0]) if frame == at and w["kind"] != "container")
    assert read["kind"] == "wheel" and read["settings"] == {"double_tap": "reset", "sensitivity": 0.5}
    assert read["bind"] == next(w for w, _ in controller_layout.placed(doc["pages"][0]) if w["id"] == wid)["bind"]
    before, after = names(root), names(tree)
    wheel, value = (after[n] for n in nodes[wid][:2])
    assert layout_tree._TYPES[wheel[1]] == "FADER" and touchosc_export.WHEEL_SCRIPT in layout_tree._prop(wheel, "script")
    assert layout_tree._prop(wheel, "tag") == f"wheel {nodes[wid][1]} 0.5 1" and wheel[4][1] == []      # it sends nothing itself
    assert layout_tree._prop(wheel, "bar") is False and layout_tree._prop(wheel, "orientation") == 0
    assert value[0] == before[nodes[wid][1]][0] and value[4] == before[nodes[wid][1]][4]             # the generator's fader sends
    assert layout_tree._prop(value, "interactive") is False
    (wx, wy, ww, wh), (vx, vy, vw, vh) = (layout_tree._prop(n, "frame") for n in (wheel, value))
    assert wh == vh and wy == vy and wx + ww < vx and vw < ww           # the value's bar along its right
    # turned, it lies across with the value under it; a sensitivity of its own goes in its tag
    doc, shown, notes, tree, nodes = built(root, fresh, swap, {"do": "turn", "page": "perform", "id": wid})
    wheel, value = (names(tree)[n] for n in nodes[wid][:2])
    assert notes == [] and stands(shown) == stands(doc)
    assert layout_tree._prop(wheel, "orientation") == 1 and layout_tree._prop(value, "orientation") == 1
    assert layout_tree._prop(wheel, "frame")[1] < layout_tree._prop(value, "frame")[1]
    section = controller_layout.stored(doc)
    for p in section["pages"]:
        for w, _ in controller_layout.placed(p):
            if w["id"] == wid:
                w["settings"] = {"sensitivity": 0.25}
    tree = copy.deepcopy(root)
    assert layout_tree.arrange(tree, section) == []
    assert layout_tree._prop(names(tree)[nodes[wid][0]], "tag").split()[2:] == ["0.25", "0"]


def test_a_row_of_choices_made_a_grid_is_served_as_its_lines_and_a_grid_made_a_row_as_one(buttons):
    root, _, fresh = buttons
    row, grid = "perform/choice/crossfader/mode", "perform/choice/side_a_s1_geo/mirror"
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "kind", "page": "perform", "id": row, "kind": "choice", "columns": 2},
                                           {"do": "kind", "page": "perform", "id": grid, "kind": "choice"})
    assert notes == [] and frames(shown) == frames(doc)
    read = {w["id"]: w for w, _ in controller_layout.placed(shown["pages"][0])}
    was = {w["id"]: w for w, _ in controller_layout.placed(fresh["pages"][0])}
    assert read[row]["settings"] == {**was[row]["settings"], "columns": 2}             # read back from the served tree
    assert read[grid]["settings"] == {k: v for k, v in was[grid]["settings"].items() if k != "columns"}
    after = names(tree)
    first = nodes[row][0]
    lines = [after[n] for n in (first, first + "_line2", first + "_line3")]
    assert first + "_line4" not in after                                 # 5 choices, 2 across: its odd last one on a line of its own
    address = "/lumensynth/crossfader/mode"
    assert [layout_tree._prop(n, "tag") for n in lines] == [f"grid {address} alpha reveal",
                                                            f"grid {address} add difference", f"grid {address} difference_inverted"]
    assert [layout_tree._prop(n, "steps") for n in lines] == [2, 2, 2] and lines[0][4] == lines[1][4] == names(root)[first][4]
    assert all(v[3] == "-1" for n in lines for v in n[3] if v[0] == "x")  # none picked till the host says which line has it
    x, y, w, h = layout_tree._prop(lines[1], "frame")
    named = layout_tree._prop(after[first + "_line2_difference"], "frame")         # each step's name on its step, to the point
    assert all(abs(a - b) <= 1 for a, b in zip(named, [x + w / 2, y, w / 2, h]))
    assert after[first + "_line2_difference"][0] == names(root)[first + "_difference"][0]
    one = nodes[grid][0]
    assert layout_tree._prop(after[one], "steps") == 6 and layout_tree._prop(after[one], "tag").startswith("names ")
    assert not any(n.startswith(one + "_line") for n in after) and one + "_quad" in after
    assert [v[3] for v in after[one][3] if v[0] == "x"] == ["0"]
    again = built(root, fresh, {"do": "kind", "page": "perform", "id": row, "kind": "choice", "columns": 2})
    assert names(again[3])[first + "_line2"][0] == lines[1][0]            # the same ids each time it is made


def test_the_fx_return_tabs_chain_panels_stay_as_generated_whatever_is_edited_around_them(instrument):
    """scoobiekw/MagicLumenSynth#889: the panels of the chains a Bus router picks between are the
    generator's, as a Popout's panel is: the document lists the tab's rows, not what a panel
    holds. So a patch with an edited strip, or with the FX return tab's own row moved, is served
    the panels as they were made, each still shown by its router's Program."""
    root, _, fresh = instrument
    before = names(root)
    panels = [n for n in before if "_chain" in n]
    assert len([n for n in panels if n.endswith("_routes")]) == 4 and not [
        w for w, _ in controller_layout.placed(fresh["pages"][0]) if "/fx_loop_fb/" in w["id"]]
    where = controller_layout.scopes(fresh["pages"][0])
    assert where["perform/fader/side_a_blend/opacity2"] == [None] and len(where["perform/choice/fx_loop_return/mode2"]) == 1
    for wid, change in (("perform/fader/side_a_blend/opacity2", shifted(0, -8)),         # a level on the strip
                        ("perform/choice/fx_loop_return/mode2", shifted(8, 0))):         # the tab's own blend row
        doc, section = edit(fresh, 0, wid, change)
        shown, notes, tree = arranged(root, section)
        after = names(tree)
        assert notes == [] and frames(shown) == frames(doc)
        assert all(after[n] == before[n] for n in panels)


def test_a_row_of_buttons_turned_is_served_as_a_column_and_a_grid_fitted_as_its_lines(buttons):
    root, _, fresh = buttons
    inputs, row = "perform/choice/side_a_src1/program", "perform/choice/crossfader/mode"
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "turn", "page": "perform", "id": inputs},
                                           {"do": "turn", "page": "perform", "id": row})
    assert notes == [] and frames(shown) == frames(doc)
    read = {w["id"]: w for w, _ in controller_layout.placed(shown["pages"][0])}
    was = {w["id"]: w for w, _ in controller_layout.placed(fresh["pages"][0])}
    assert read[inputs]["settings"] == {**was[inputs]["settings"], "columns": 1}       # read back from the served tree: a column
    assert read[row]["settings"] == {**was[row]["settings"], "columns": 1}
    before, after = names(root), names(tree)
    for wid, steps in ((inputs, 8), (row, 5)):          # a picker's eight slots, the crossfader's five blends
        radio = after[nodes[wid][0]]
        x, y, w, h = layout_tree._prop(radio, "frame")
        assert layout_tree._prop(radio, "orientation") == 0 and layout_tree._prop(radio, "steps") == steps and h > w
        assert radio[3:5] == before[nodes[wid][0]][3:5]                  # what it plays is the generator's
        assert layout_tree._prop(radio, "tag") == layout_tree._prop(before[nodes[wid][0]], "tag")
        named = [after[n] for n in nodes[wid][1:] if not n.endswith("_name")][:steps]
        for i, n in enumerate(named):                                    # each step's name on its step, down the column
            assert all(abs(a - b) <= 1 for a, b in zip(layout_tree._prop(n, "frame"), [x, y + i * h / steps, w, h / steps]))
    back = built(root, fresh, {"do": "turn", "page": "perform", "id": row}, {"do": "turn", "page": "perform", "id": row})
    again = {w["id"]: w for w, _ in controller_layout.placed(back[1]["pages"][0])}[row]      # a row again, as big as it was
    assert again["settings"] == was[row]["settings"] and again["frame"][2:] == was[row]["frame"][2:]
    assert layout_tree._prop(names(back[3])[nodes[row][0]], "orientation") == 1
    # a grid 2 across turned: its 3 lines of 2 as 2 lines of 3, and a column fitted in a grid
    grid = "perform/choice/side_a_s1_geo/mirror"
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "turn", "page": "perform", "id": grid},
                                           {"do": "turn", "page": "perform", "id": row},
                                           {"do": "kind", "page": "perform", "id": row, "kind": "choice", "columns": 3})
    assert notes == [] and frames(shown) == frames(doc)
    read = {w["id"]: w for w, _ in controller_layout.placed(shown["pages"][0])}
    assert read[grid]["settings"]["columns"] == 3 and read[row]["settings"]["columns"] == 3
    after = names(tree)
    lines = [after[n] for n in (nodes[row][0], nodes[row][0] + "_line2")]
    assert [layout_tree._prop(n, "steps") for n in lines] == [3, 2] and all(layout_tree._prop(n, "orientation") == 1 for n in lines)
    # an odd last step: on a line of its own, an empty cell after it that sends nothing (the user, 2026-12-22)
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "kind", "page": "perform", "id": row, "kind": "choice", "columns": 2})
    assert notes == [] and frames(shown) == frames(doc)
    after = names(tree)
    lines = [after[nodes[row][0] + end] for end in ("", "_line2", "_line3")]
    boxes = [layout_tree._prop(n, "frame") for n in lines]
    assert [layout_tree._prop(n, "steps") for n in lines] == [2] * 3 and len({b[2] for b in boxes}) == 1
    assert [len(layout_tree._words(n)) - 2 for n in lines] == [2, 2, 1]
    assert [touchosc_export.SPARE_SCRIPT in layout_tree._prop(n, "script") for n in lines] == [False] * 2 + [True]
    last = layout_tree._prop(after[f"{nodes[row][0]}_line3_{layout_tree._words(lines[2])[2]}"], "frame")
    assert abs(last[0] - boxes[2][0]) <= 1 and abs(last[2] - boxes[2][2] / 2) <= 1      # its name on the first cell


def test_what_the_tree_cant_show_yet_is_noted_and_left_as_the_generator_made_it(instrument):
    root, _, fresh = instrument
    doc = copy.deepcopy(fresh)
    perform = doc["pages"][0]
    controller_layout.mark_edited(perform, [None])
    perform["widgets"].append(widget("w-new", frame=(900, 100, 48, 200), bind={"address": "/lumensynth/nothing/made"}))
    shown, notes, _ = arranged(root, controller_layout.stored(doc))
    assert notes == ['"w-new" on page "perform" is not one the generator makes'] and frames(shown) == frames(fresh)
    # Perform's strip, one control for all its tabs: one of it that a section written by hand has some tabs show
    doc = copy.deepcopy(fresh)
    perform = doc["pages"][0]
    controller_layout.mark_edited(perform, [None, *(t["id"] for t in perform["tabs"])])
    strip = next(w for w in perform["widgets"] if controller_layout.scopes(perform)[w["id"]] == [None] and w["kind"] == "fader")
    strip["tabs"] = ["side_a_src1"]
    shown, notes, _ = arranged(root, controller_layout.stored(doc))
    assert notes == [f'"{strip["id"]}" on page "perform" differs between the tabs that share it']
    assert frames(shown) == frames(fresh)
    rebound = edit(fresh, 0, alone(fresh, "fader"), lambda w: w.update(bind={"address": "/lumensynth/crossfader/crossfade"}))[1]
    assert "plays something else" in arranged(root, rebound)[1][0]
    with pytest.raises(controller_layout.LayoutDocumentError):
        layout_tree.arrange(copy.deepcopy(root), {"version": 1, "pages": [{"id": "p", "ownership": "edited"}]})


# --- the .tosc file File > Export writes (scoobiekw/MagicLumenSynth#838)

TITLE = "Performance instrument"


@pytest.fixture(scope="module")
def running(ctx, tmp_path_factory):
    """The Performance instrument running: (its patch, its instances), for an export of it."""
    folder = tmp_path_factory.mktemp("running")
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(folder)) as h:
        h.load_patch(bundled.read(INSTRUMENT))
        h.set_time(0.1)
        h.run_frame()
        yield h.patch(), dict(h.graph.instances)


def with_layout(patch, section):
    return {**patch, controller_layout.FIELD: section}


def export(patch, instances, title="MagicLumenSynth"):
    """The .tosc of `patch` as the app makes it (App.touchosc_layout): the generator's XML, then
    arranged by the patch's Layout document. (bytes, info)."""
    xml, info = touchosc_export.xml_for_patch(patch, instances, title)
    return layout_tree.exported(xml, info, controller_layout.of(patch))


def file_nodes(data):
    """{node id: its element} of a .tosc file's bytes."""
    return {n.get("ID"): n for n in ET.fromstring(zlib.decompress(data)).iter("node")}


def file_frame(el):
    value = el.find("properties/property[key='frame']/value")
    return [float(value.findtext(k)) for k in "xywh"]


def test_a_patch_with_nothing_edited_exports_the_same_file_as_before(running, instrument):
    patch, instances = running
    _, _, fresh = instrument
    data, info = touchosc_export.for_patch(patch, instances, TITLE)
    assert export(patch, instances, TITLE) == (data, {**info, "notes": []})
    newer = {"version": controller_layout.VERSION + 1, "pages": [{"id": "p", "ownership": "edited"}]}     # shown, never arranged
    for section in (controller_layout.empty(), controller_layout.stored(fresh), newer):
        assert export(with_layout(patch, section), instances, TITLE) == (data, {**info, "notes": []})


def test_an_edited_layout_is_exported_as_both_controllers_are_served_it(running, instrument):
    patch, instances = running
    root, made, fresh = instrument
    moved, gone = [w["id"] for w, _ in controller_layout.placed(fresh["pages"][0])
                   if w["kind"] == "fader" and len(controller_layout.scopes(fresh["pages"][0])[w["id"]]) == 1][:2]
    setup = next(w["id"] for p in fresh["pages"] if p["menu"] == "setup" for w, _ in controller_layout.placed(p) if w["kind"] == "fader")
    x, y, w, h = frames(fresh)[moved][0]
    section = None
    for op in ({"do": "move", "page": "perform", "id": moved, "frame": [x + 40, y - 16, w * 2, h]},
               {"do": "remove", "page": "perform", "id": gone},
               {"do": "add", "page": "perform", "from": setup, "at": [640, 200]}):
        section, _ = layout_builder.edit(section, fresh, op)
    doc = controller_layout.drawn(controller_layout.check(section), fresh)
    data, info = export(with_layout(patch, section), instances, TITLE)
    # the file, read as TouchOSC reads one, is the layout both controllers are served
    served, reading = copy.deepcopy(root), {}
    assert layout_tree.arrange(served, section, None, reading) == [] == info["notes"]
    exported = touchosc_wire.tree(zlib.decompress(data))
    assert exported == served
    added = next(wid for wid in reading["nodes"] if wid.startswith(layout_builder.ADDED))
    shown, wanted = frames(layout_tree.from_tree(exported)), frames(doc)
    assert {k: v for k, v in wanted.items() if k != added}.items() <= shown.items()    # every widget where the document has it,
    assert [v for k, v in shown.items() if k not in wanted] == [wanted[added]]         # the added one read by what it plays
    # and in the file itself: the moved fader 40 right, 16 up and twice as wide, the removed one gone, the added one there
    before, after = file_nodes(touchosc_export.for_patch(patch, instances, TITLE)[0]), file_nodes(data)
    ids = {wid: [n[0] for n in ns] for wid, (_, _, ns) in ((k, v) for k, v in nodes_of(root).items())}
    fx, fy, fw, fh = file_frame(before[ids[moved][0]])
    assert file_frame(after[ids[moved][0]]) == [fx + 40, fy - 16, fw * 2, fh]
    assert all(i in before and i not in after for i in ids[gone])
    copies = [after[i] for i in reading["nodes"][added]]
    assert copies and not any(i in before for i in reading["nodes"][added])
    assert [m.findtext("path/partial/value") for m in copies[0].findall("messages/osc")] == [
        m.findtext("path/partial/value") for m in before[ids[setup][0]].findall("messages/osc")]     # it plays what its original plays
    assert info["controls"] == len(after) == made["controls"] - len(ids[gone]) + len(copies)
    assert {k: v for k, v in info.items() if k not in ("controls", "notes")} == {k: v for k, v in made.items() if k != "controls"}


def nodes_of(root):
    """{widget id: (home, corner, its nodes)} of the generated tree `root`, as from_tree read it."""
    nodes = {}
    layout_tree.from_tree(copy.deepcopy(root), None, nodes)
    return {wid: entry for wid, entry in nodes.items() if isinstance(wid, str)}


def test_a_layout_document_that_cant_be_arranged_exports_the_generators_file_and_says_why(running):
    patch, instances = running
    broken = {"version": 1, "pages": [{"id": "p", "ownership": "edited"}]}
    data, info = export(with_layout(patch, broken), instances, TITLE)
    made, plain = touchosc_export.for_patch(patch, instances, TITLE)
    assert data == made and info == {**plain, "notes": [info["notes"][0]]}
    assert info["notes"][0].startswith("The patch's controller layout can't be shown: ")


@pytest.mark.parametrize("step", ["tree", "xml"])
def test_a_layout_that_cant_be_read_or_written_exports_the_generators_file_too(running, instrument, monkeypatch, step):
    """Whatever stops the arranging (the tree read, the file written), File > Export still saves a layout."""
    patch, instances = running
    _, _, fresh = instrument
    section, _ = layout_builder.edit(None, fresh, a_move(fresh)[2])
    made, plain = touchosc_export.for_patch(patch, instances, TITLE)

    def refuses(*args):
        raise ValueError("a node of type 42 isn't known here")
    monkeypatch.setattr(touchosc_wire, step, refuses)
    data, info = export(with_layout(patch, section), instances, TITLE)
    assert data == made and info == {**plain, "notes": ["The patch's controller layout can't be shown: a node of type 42 isn't known here"]}


def test_the_app_makes_and_arranges_the_export_off_the_hosts_lock(tmp_path, monkeypatch):
    """Only copying the patch holds the Host (#894): making a layout and arranging it each take
    long, and no frame lands while the Host is held."""
    app = InProcess(str(tmp_path), None, draw=False, advertise=False)
    held, seen = [], {}
    section = {"version": 1, "pages": [{"id": "p", "title": "P", "menu": "inputs", "ownership": "edited"}]}

    def read(fn):
        held.append(True)
        try:
            return fn()
        finally:
            held.pop()

    def patch():
        seen["copied"] = bool(held)
        return {"instances": [], controller_layout.FIELD: section}

    def xml_for_patch(patch, instances, title, palette=None, saved=None):
        seen["generated"] = bool(held)
        return "<lexml/>", {"left_out": []}

    def exported(xml, info, section, palette=None, maker=None):
        seen.update(arranged=bool(held), section=section)
        return b"file", {**info, "notes": []}
    monkeypatch.setattr(touchosc_export, "xml_for_patch", xml_for_patch)
    monkeypatch.setattr(layout_tree, "exported", exported)
    app.host = SimpleNamespace(read=read, patch=patch, saved_patch=lambda: None, graph=SimpleNamespace(instances={}))
    assert app.touchosc_layout() == (b"file", {"left_out": [], "notes": []}, "MagicLumenSynth.tosc")
    assert seen == {"copied": True, "generated": False, "arranged": False, "section": section}


def a_move(fresh):
    """(a widget's id, where to, the builder's edit that moves it there): the first control document
    `fresh` has that plays something, on its Perform page, a little down and to the right or left."""
    page = fresh["pages"][0]
    w, (x, y, width, height) = next((w, f) for w, f in controller_layout.placed(page) if w.get("bind") and w["kind"] != "container")
    to = [x + 16 if x + 16 + width <= 1024 else x - 16, y + 8 if y + 8 + height <= 768 else y - 8, width, height]
    return w["id"], to, {"do": "move", "page": page["id"], "id": w["id"], "frame": to}


def test_another_patchs_edited_layout_is_exported_so_too(ctx, tmp_path):
    """The rule on a patch that isn't the instrument: the starter rig, one of its Perform buttons moved."""
    made_up = rig.starter()
    with Host((32, 24), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(made_up)
        patch, instances = h.patch(), dict(h.graph.instances)
        plain, _ = touchosc_export.for_patch(patch, instances)
        fresh = layout_tree.from_tree(touchosc_wire.tree(zlib.decompress(plain)))
        wid, to, op = a_move(fresh)
        section, did = layout_builder.edit(None, fresh, op)
        data, info = export(with_layout(patch, section), instances)
        assert export(patch, instances)[0] == plain
    assert did.startswith("Move ") and data != plain and info["notes"] == []
    shown = layout_tree.from_tree(touchosc_wire.tree(zlib.decompress(data)))
    assert frames(shown) == frames(controller_layout.drawn(controller_layout.check(section), fresh))
    assert frames(shown)[wid][0] == to


def test_the_app_exports_the_layout_as_the_patchs_document_arranges_it(tmp_path):
    """File > Export TouchOSC layout for this patch, through the app (last here: needs_gl makes a
    context of its own)."""
    needs_gl()
    app = App(tmp_path)
    try:
        plain, _ = app.get("/touchosc/patch.tosc")
        fresh = layout_tree.from_tree(touchosc_wire.tree(zlib.decompress(plain)))
        wid, to, op = a_move(fresh)
        section, _ = layout_builder.edit(None, fresh, op)
        assert app.post("/api/edit", {"edits": [{"op": controller_layout.OP, "section": section}]})["ok"]
        edited, headers = app.get("/touchosc/patch.tosc")
        assert app.post("/api/edit", {"edits": [{"op": controller_layout.OP, "section": None}]})["ok"]
        again, _ = app.get("/touchosc/patch.tosc")
    finally:
        app.close()
    assert "attachment" in headers["Content-Disposition"]
    assert frames(layout_tree.from_tree(touchosc_wire.tree(zlib.decompress(edited))))[wid][0] == to
    assert again == plain                                   # nothing edited: the file as before


# --- a PTZ camera's panel on the Source panel (scoobiekw/MagicLumenSynth#840): a group the layout
# shows while a tab's output routes the camera's input, by the box beside it, <group>_routes

ZOOM = "nest:sources/fader/ndi_ptz_head/zoom"
PANEL = "page16_camera3"                    # the generator's group for the instrument's PTZ input, 3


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


def shows(doc, wid):
    return next(w for p in doc["pages"] for w, _ in controller_layout.placed(p) if w["id"] == wid)


def shows_for(doc, wid):
    return shows(doc, wid)["settings"]["inputs"]


@pytest.mark.parametrize("kind, settings", [("fader", {"double_tap": "reset"}), ("wheel", {"sensitivity": 0.5, "double_tap": "reset"})])
def test_a_page_edited_when_a_cameras_zoom_was_another_kind_keeps_it(instrument, kind, settings):
    """The generator makes a PTZ camera's zoom and focus rockers; a page edited when they were
    faders, or wheels (scoobiekw/MagicLumenSynth#865), keeps what the user left, whole."""
    root, fresh = instrument[0], copy.deepcopy(instrument[2])
    zoom, focus = shows(fresh, ZOOM), shows(fresh, ZOOM.replace("zoom", "focus"))
    assert zoom["kind"] == focus["kind"] == "zoom_rocker" and zoom["settings"] == {"step": 0.02, "repeat": 0.0, "inputs": [3]}
    assert focus["settings"] == {"step": 0.005, "repeat": 0.0, "inputs": [3]}
    was = frames(fresh)[ZOOM]
    nest = fresh["pages"][1]
    controller_layout.mark_edited(nest, [None])
    zoom["kind"], zoom["settings"] = kind, {**settings, "inputs": [3]}
    shown, notes, tree = arranged(root, controller_layout.stored(fresh))
    assert notes == [] and shows(shown, ZOOM)["kind"] == kind and frames(shown)[ZOOM] == was
    assert shows(shown, ZOOM)["settings"] == zoom["settings"]
    assert shows(shown, focus["id"])["kind"] == "zoom_rocker" and frames(shown) == frames(fresh)
    control = control_of(root, ZOOM)
    parts = {control + end for end in ("_up", "_down", "_up_label", "_down_label")}
    assert parts <= set(names(root)) and not parts & set(names(tree))
    assert (control + "_wheel" in names(tree)) == (kind == "wheel")
    if kind == "fader":                         # as the generator makes any other
        other = next(n for n in names(tree).values() if layout_tree._name(n) == control_of(root, ZOOM.replace("zoom", "gain")))
        ours = names(tree)[control]
        assert {k: v for _, k, v in ours[2] if k not in ("name", "frame", "tag")} == {k: v for _, k, v in other[2] if k not in ("name", "frame", "tag")}
    # and a rocker left as made is the generator's own, node for node, on a page edited elsewhere
    doc, section = edit(instrument[2], 1, ZOOM.replace("zoom", "gain"), shifted(0, 8))
    _, _, tree = arranged(root, section)
    assert all(names(tree)[n] == names(root)[n] for n in parts | {control})


def test_a_cameras_rocker_takes_what_the_builder_gives_it(instrument):
    root, _, fresh = instrument
    of = {"page": "nest:sources", "id": ZOOM}
    for kind in ("fader", "wheel"):
        doc, shown, notes, tree, nodes = built(root, fresh, {"do": "kind", **of, "kind": kind})
        assert notes == [] and shows(shown, ZOOM)["kind"] == kind and frames(shown) == frames(doc)
    doc = copy.deepcopy(fresh)
    controller_layout.mark_edited(doc["pages"][1], [None])
    shows(doc, ZOOM)["settings"]["step"] = 0.1
    shown, notes, tree = arranged(root, controller_layout.stored(doc))
    assert notes == [] and shows(shown, ZOOM)["settings"]["step"] == 0.1
    reading = {}
    assert layout_tree.arrange(copy.deepcopy(root), None, None, reading) == []
    by_id = {n[0]: layout_tree._name(n) for n in names(root).values()}
    control = control_of(root, ZOOM)            # its buttons first, for the builder: what is touched
    assert [by_id[i] for i in reading["nodes"][ZOOM][:3]] == [control + "_up", control + "_down", control]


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
    assert sorted(n for n in before if before[n][2] != after[n][2]) == [
        control, *(control + end for end in ("_down", "_down_label", "_name", "_up", "_up_label"))]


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
    assert layout_tree._prop(own, "outline") is False                  # else TouchOSC draws a black frame round the control
    gx, gy, gw, gh = layout_tree._prop(own, "frame")
    px, py = layout_tree._prop(page, "frame")[:2]
    inside = [layout_tree._prop(n, "frame") for n in own[5]]
    assert [gx + px, gy + py] == [min(600, *(gx + px + f[0] for f in inside)), 96]         # its corner the control's, or its name's
    assert all(0 <= x and 0 <= y and x + w <= gw and y + h <= gh for x, y, w, h in inside)
    assert gw <= 60 and gh <= 202                                      # the control and its name, not the page
    assert len(after[PANEL][5]) == len(names(root)[PANEL][5]) - 6     # its bar, its name, its two buttons and their signs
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
    assert len(names(root)[PANEL][5]) - len(names(tree)[PANEL][5]) == 6    # the rocker's buttons, their signs, its value's bar and its name


def test_a_setup_control_is_still_copied_from_setup_when_the_nest_panel_has_it_too(instrument):
    """The builder's Add copies the generator's control that plays the same: the Setup page's, not
    the panel's, which follows the routing and is in the panel's colours."""
    root, _, fresh = instrument
    setup_zoom = next(w["id"] for p in fresh["pages"] if p["menu"] == "setup" for w, _ in controller_layout.placed(p)
                      if w.get("bind") == {"address": "/lumensynth/ndi_ptz_head/zoom"})
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "add", "page": "perform", "from": setup_zoom, "at": [400, 300]})
    added = next(i for i in nodes if isinstance(i, str) and i.startswith("added/zoom_rocker/"))
    up, down, value = nodes[added][:3]
    assert notes == [] and value.startswith(nodes[setup_zoom][2] + "~") and (up, down) == (value + "_up", value + "_down")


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
