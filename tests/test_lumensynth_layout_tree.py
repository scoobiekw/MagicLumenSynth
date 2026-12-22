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
from lumensynth import touchosc_export  # noqa: E402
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


def test_a_row_of_choices_made_a_grid_is_served_as_its_lines_and_a_grid_made_a_row_as_one(instrument):
    root, _, fresh = instrument
    row, grid = "perform/choice/mirror1/mirror", "perform/choice/side_a_s1_geo/mirror"
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "kind", "page": "perform", "id": row, "kind": "choice", "columns": 3},
                                           {"do": "kind", "page": "perform", "id": grid, "kind": "choice"})
    assert notes == [] and frames(shown) == frames(doc)
    read = {w["id"]: w for w, _ in controller_layout.placed(shown["pages"][0])}
    was = {w["id"]: w for w, _ in controller_layout.placed(fresh["pages"][0])}
    assert read[row]["settings"] == {**was[row]["settings"], "columns": 3}             # read back from the served tree
    assert read[grid]["settings"] == {k: v for k, v in was[grid]["settings"].items() if k != "columns"}
    after = names(tree)
    first = nodes[row][0]
    lines = [after[n] for n in (first, first + "_line2")]
    assert first + "_line3" not in after                                 # 7 choices, 3 across: its odd last one joins the line before
    address = "/lumensynth/mirror1/mirror"
    assert [layout_tree._prop(n, "tag") for n in lines] == [f"grid {address} off left_to_right right_to_left",
                                                            f"grid {address} top_to_bottom bottom_to_top quad quad_flipped"]
    assert [layout_tree._prop(n, "steps") for n in lines] == [3, 4] and lines[0][4] == lines[1][4] == names(root)[first][4]
    assert all(v[3] == "-1" for n in lines for v in n[3] if v[0] == "x")  # none picked till the host says which line has it
    x, y, w, h = layout_tree._prop(lines[1], "frame")
    named = layout_tree._prop(after[first + "_line2_quad"], "frame")         # each step's name on its step, to the point
    assert all(abs(a - b) <= 1 for a, b in zip(named, [x + w / 2, y, w / 4, h]))
    assert after[first + "_line2_quad"][0] == names(root)[first + "_quad"][0]
    one = nodes[grid][0]
    assert layout_tree._prop(after[one], "steps") == 6 and layout_tree._prop(after[one], "tag").startswith("names ")
    assert not any(n.startswith(one + "_line") for n in after) and one + "_quad" in after
    assert [v[3] for v in after[one][3] if v[0] == "x"] == ["0"]
    again = built(root, fresh, {"do": "kind", "page": "perform", "id": row, "kind": "choice", "columns": 3})
    assert names(again[3])[first + "_line2"][0] == lines[1][0]            # the same ids each time it is made


def test_a_row_of_buttons_turned_is_served_as_a_column_and_a_grid_fitted_as_its_lines(instrument):
    root, _, fresh = instrument
    inputs, row = "perform/choice/side_a_src1/program", "perform/choice/mirror1/mirror"
    doc, shown, notes, tree, nodes = built(root, fresh, {"do": "turn", "page": "perform", "id": inputs},
                                           {"do": "turn", "page": "perform", "id": row})
    assert notes == [] and frames(shown) == frames(doc)
    read = {w["id"]: w for w, _ in controller_layout.placed(shown["pages"][0])}
    was = {w["id"]: w for w, _ in controller_layout.placed(fresh["pages"][0])}
    assert read[inputs]["settings"] == {**was[inputs]["settings"], "columns": 1}       # read back from the served tree: a column
    assert read[row]["settings"] == {**was[row]["settings"], "columns": 1}
    before, after = names(root), names(tree)
    for wid, steps in ((inputs, 7), (row, 7)):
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
                                           {"do": "kind", "page": "perform", "id": row, "kind": "choice", "columns": 4})
    assert notes == [] and frames(shown) == frames(doc)
    read = {w["id"]: w for w, _ in controller_layout.placed(shown["pages"][0])}
    assert read[grid]["settings"]["columns"] == 3 and read[row]["settings"]["columns"] == 4
    after = names(tree)
    lines = [after[n] for n in (nodes[row][0], nodes[row][0] + "_line2")]
    assert [layout_tree._prop(n, "steps") for n in lines] == [4, 3] and all(layout_tree._prop(n, "orientation") == 1 for n in lines)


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
