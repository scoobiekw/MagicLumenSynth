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


def test_the_app_arranges_the_export_off_the_hosts_lock(tmp_path, monkeypatch):
    """Only the generating reads the Host: arranging a layout takes as long again, and no frame
    lands while the Host is held."""
    app = InProcess(str(tmp_path), None, draw=False, advertise=False)
    held, seen = [], {}
    section = {"version": 1, "pages": [{"id": "p", "title": "P", "menu": "inputs", "ownership": "edited"}]}

    def read(fn):
        held.append(True)
        try:
            return fn()
        finally:
            held.pop()

    def xml_for_patch(patch, instances, title, palette=None, saved=None):
        seen["generated"] = bool(held)
        return "<lexml/>", {"left_out": []}

    def exported(xml, info, section, palette=None):
        seen.update(arranged=bool(held), section=section)
        return b"file", {**info, "notes": []}
    monkeypatch.setattr(touchosc_export, "xml_for_patch", xml_for_patch)
    monkeypatch.setattr(layout_tree, "exported", exported)
    app.host = SimpleNamespace(read=read, patch=lambda: {"instances": [], controller_layout.FIELD: section},
                               saved_patch=lambda: None, graph=SimpleNamespace(instances={}))
    assert app.touchosc_layout() == (b"file", {"left_out": [], "notes": []}, "MagicLumenSynth.tosc")
    assert seen == {"generated": True, "arranged": False, "section": section}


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
