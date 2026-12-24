"""Clear page, Start from blank and hidden pages in the builder (scoobiekw/MagicLumenSynth#846;
layout_pages.py, and layout_tree.py's `_opens_on`, `_passed_on` and `_taken_out`): what each leaves
on both controllers, what a layout that starts without Perform opens on, and that Undo and Show bring
all of it back. On the Performance instrument and on a patch made up here; skips without an OpenGL
3.3 context (the Host that makes a layout)."""
import copy
import json
import os
import sys
import time
import zlib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from controller_browser import in_a_browser  # noqa: E402
from controller_browser import until_true  # noqa: E402
from controller_browser import wait_for_the_layout  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from test_lumensynth_layout_builder import BUILDER  # noqa: E402
from test_lumensynth_layout_builder import running  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_builder import served  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_cards import ctx  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_cards import instrument  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_cards import made_up  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_controls import serve  # noqa: E402
from test_lumensynth_layout_pages import OWN  # noqa: E402
from test_lumensynth_layout_pages import add  # noqa: E402
from test_lumensynth_layout_pages import click  # noqa: E402
from test_lumensynth_layout_pages import drawn  # noqa: E402
from test_lumensynth_layout_pages import every  # noqa: E402
from test_lumensynth_layout_pages import page_of  # noqa: E402
from test_lumensynth_layout_pages import run  # noqa: E402
from test_lumensynth_web_controller import CODE  # noqa: E402

Error = controller_layout.LayoutDocumentError
BLANK = {"do": "blank"}


def named(tree, name):
    return next((n for n in every(tree) if layout_tree._name(n) == name), None)


def x_of(radio):
    return next(float(v[3]) for v in radio[3] if v[0] == "x")


def lit(tree, step):
    """The line of the bar (its words) that master step `step` lights, as BAR_SCRIPT finds it."""
    lines = [line.split(" ", 3) for line in layout_tree._prop(named(tree, "bar"), "tag").split("\n")]
    for line in lines:
        go = line[0].split(":")
        if go[0] == str(step) and (len(go) == 1 or x_of(named(tree, go[1])) == int(go[2])):
            return line
    return None


def groups(tree):
    """The pages' groups there are: the root's, and those in Setup's and Perform's."""
    return {layout_tree._name(n) for n in every(tree) if layout_tree._TYPES[n[1]] == "GROUP"}


def items(tree):
    return [layout_tree._name(n)[4:-4] for n in named(tree, "bar")[5] if layout_tree._name(n).endswith("_box")]


def first_difference(a, b, path=""):
    """Where two trees differ first, or None."""
    path += "/" + layout_tree._name(a)
    for k in range(5):
        if a[k] != b[k]:
            return path, a[k], b[k]
    if len(a[5]) != len(b[5]):
        return path, [layout_tree._name(n) for n in a[5]], [layout_tree._name(n) for n in b[5]]
    return next((d for x, y in zip(a[5], b[5]) for d in [first_difference(x, y, path)] if d), None)


def served_again(builder, root):
    """`root` as the layout is served after edits: a label whose text changed meanwhile sets it by a script (touchosc_wire.retext)."""
    return touchosc_wire.retext(copy.deepcopy(root), builder.layout.retexted & touchosc_wire.texts(root).keys())


@pytest.fixture(params=["instrument", "made_up"])
def rig(request):
    return request.getfixturevalue(request.param)


# --- Start from blank

def test_a_blank_start_leaves_one_empty_page_the_layout_opens_on(rig):
    section, did = run(rig, BLANK)
    assert did == "Start from blank"
    pages = drawn(rig, section)["pages"]
    page, = controller_layout.shown({"pages": pages})
    assert page["id"] == OWN and page["widgets"] == [] and len(pages) == len(rig.fresh["pages"]) + 1
    tree, _, notes = serve(rig, section)
    master = named(tree, "master")
    steps = layout_tree._steps_of(master)
    assert notes == [] and items(tree) == ["perform", "tab"] and named(tree, "perform") is None and named(tree, "setup") is None
    assert layout_tree._label_text(named(tree, "bar_perform_label")) == "Page"      # in Perform's place on the bar
    assert not [n for n in tree[5] if layout_tree._name(n).startswith("menu_")]
    assert layout_tree._prop(named(tree, "own_1"), "visible") and steps[int(x_of(master))][0] == "own_1"
    # whatever a controller stood on, it shows the page, and the bar lights it
    assert {s[0] for s in steps} == {"own_1"} and layout_tree._prop(master, "steps") == len(steps)
    assert all(lit(tree, k)[1] == "perform" for k in range(len(steps)))
    assert layout_tree.count(tree) < 40


def test_what_the_patch_gains_later_is_on_no_page_of_a_blank_layout(instrument):  # noqa: F811
    section, _ = run(instrument, BLANK)
    # as the layout was begun, the generator hadn't its last page
    known = copy.deepcopy(section)
    late = next(p for p in reversed(instrument.fresh["pages"]) if p["id"] != "perform")
    known["pages"] = [p for p in known["pages"] if p["id"] != late["id"]]
    assert next(p for p in drawn(instrument, known)["pages"] if p["id"] == late["id"])["hidden"] is True
    assert [p["id"] for p in controller_layout.shown(drawn(instrument, known))] == [OWN]
    # one page hidden alone is no blank start: a new page shows
    one, _ = run(instrument, {"do": "hide", "page": "perform"})
    one["pages"] = [p for p in one["pages"] if p["id"] != late["id"]]
    assert "hidden" not in next(p for p in drawn(instrument, one)["pages"] if p["id"] == late["id"])


def test_showing_every_page_again_is_the_layout_as_it_was(instrument):  # noqa: F811
    section, _ = run(instrument, BLANK)
    shows = [{"do": "show", "page": p["id"]} for p in instrument.fresh["pages"]]
    shown, did = run(instrument, *shows, section=section)
    assert did.startswith("Show page ") and controller_layout.BLANK not in shown
    left, _ = run(instrument, {"do": "delete_page", "page": OWN}, section=shown)
    assert left is None                                     # nothing of the user's in it: served as it is generated
    # a page of the generator's shown beside it leaves the bar's first place to the user's own; Perform takes it back
    other = next(p for p in instrument.fresh["pages"] if p["menu"] == "setup")
    tree, _, _ = serve(instrument, run(instrument, {"do": "show", "page": other["id"]}, section=section)[0])
    assert items(tree) == ["perform", "setup", "tab"] and layout_tree._label_text(named(tree, "bar_perform_label")) == "Page"
    tree, _, _ = serve(instrument, run(instrument, {"do": "show", "page": "perform"}, section=section)[0])
    assert layout_tree._label_text(named(tree, "bar_perform_label")) == "Perform" and items(tree) == ["perform", "inputs", "tab"]


def test_the_same_tree_is_served_once_nothing_is_hidden(instrument):  # noqa: F811
    before, _, _ = serve(instrument, None)
    section, _ = run(instrument, {"do": "hide", "page": "perform"}, {"do": "show", "page": "perform"})
    assert section is None
    kept, _ = run(instrument, BLANK)
    kept["pages"] = [{k: v for k, v in p.items() if k != "hidden"} for p in kept["pages"] if p["id"] != OWN]
    kept.pop("blank")
    assert serve(instrument, kept)[0] == before == instrument.root


# --- one page hidden

def test_each_page_can_be_hidden_alone_and_the_rest_stay_where_they_were(instrument):  # noqa: F811
    before = serve(instrument, None)[0]
    steps = layout_tree._steps_of(named(before, "master"))
    for page in instrument.fresh["pages"]:
        section, did = run(instrument, {"do": "hide", "page": page["id"]})
        assert did == f"Hide page {page['title']}" and controller_layout.check(json.loads(json.dumps(section))) == section
        tree, _, notes = serve(instrument, section)
        now = layout_tree._steps_of(named(tree, "master"))
        assert notes == [] and len(now) == len(steps)
        there = groups(tree)
        assert all(s[0] in there for s in now), page["id"]             # no step shows nothing
        moved = [k for k, (a, b) in enumerate(zip(steps, now)) if a != b]
        assert all(steps[k][0] not in there for k in moved)
        assert all(lit(tree, k) for k in range(len(now)) if now[k][0] != "setup")
        row = named(tree, "setup_tabs")
        if row is not None:
            assert all(s[0] in there for s in layout_tree._steps_of(row)), page["id"]
        texts = [line.split(" ", 3)[3] for line in layout_tree._prop(named(tree, "bar"), "tag").split("\n")]
        assert page["menu"] == "perform" or bool(page.get("tabs")) or page["title"] not in texts


def test_a_hidden_page_keeps_what_was_edited_and_regenerate_shows_it_as_the_app_makes_it(instrument):  # noqa: F811
    perform = page_of(instrument, None or run(instrument, {"do": "new_page", "menu": "inputs"})[0], "perform")
    gone = next(w for w in perform["widgets"] if w["kind"] != "tab_row")
    section, _ = run(instrument, {"do": "remove", "page": "perform", "id": gone["id"]}, {"do": "hide", "page": "perform"})
    kept = page_of(instrument, section, "perform")
    assert kept["hidden"] and gone["id"] not in [w["id"] for w in kept["widgets"]]
    back, _ = run(instrument, {"do": "show", "page": "perform"}, section=section)
    assert gone["id"] not in [w["id"] for w in page_of(instrument, back, "perform")["widgets"]]
    assert run(instrument, {"do": "regenerate", "page": "perform", "tab": None}, section=section)[0] is None


def test_the_last_page_shown_stays(made_up):  # noqa: F811
    section, _ = run(made_up, BLANK)
    for op in ({"do": "hide", "page": OWN}, {"do": "delete_page", "page": OWN}):
        with pytest.raises(Error, match="the only page shown"):
            run(made_up, op, section=section)
    with pytest.raises(Error, match="shown already"):
        run(made_up, {"do": "show", "page": OWN}, section=section)
    # the one page shown is one the patch no longer has: another is
    only = copy.deepcopy(section)
    only["pages"] = [p for p in only["pages"] if p["id"] != OWN]
    assert len(controller_layout.shown(drawn(made_up, only))) == 1
    assert run(made_up, {"do": "copy_page", "page": "perform"}, section=section)[0]["pages"][-1].get("hidden") is None
    for bad in ({**section, "blank": 1}, {**section, "pages": [{**section["pages"][0], "hidden": "yes"}]}):
        with pytest.raises(Error, match="true or false"):
            controller_layout.check(bad)


# --- Clear page

def test_clear_empties_a_page_and_keeps_its_tabs(instrument):  # noqa: F811
    section, did = run(instrument, {"do": "clear", "page": "perform"})
    page, theirs = page_of(instrument, section, "perform"), next(p for p in instrument.fresh["pages"] if p["id"] == "perform")
    assert did == "Clear page Perform" and [w["kind"] for w in page["widgets"]] == ["tab_row"]
    assert [t["id"] for t in page["tabs"]] == [t["id"] for t in theirs["tabs"]]
    _, _, notes = serve(instrument, section)
    assert notes == []
    with pytest.raises(Error, match="nothing to clear"):
        run(instrument, {"do": "clear", "page": "perform"}, section=section)
    # a page without tabs: all of it
    plain = next(p for p in instrument.fresh["pages"] if not p.get("tabs"))
    assert page_of(instrument, run(instrument, {"do": "clear", "page": plain["id"]})[0], plain["id"])["widgets"] == []


def test_clear_empties_one_tab_alone(instrument):  # noqa: F811
    theirs = next(p for p in instrument.fresh["pages"] if p["id"] == "perform")
    was = controller_layout.showing(theirs)
    first, *rest = [t["id"] for t in theirs["tabs"]]
    section, did = run(instrument, {"do": "clear", "page": "perform", "only": first})
    page = page_of(instrument, section, "perform")
    now, scopes = controller_layout.showing(page), controller_layout.scopes(theirs)
    assert did.startswith("Clear page Perform on ") and did.endswith(" alone")
    assert {i for i, on in now.items() if first in on} == {i for i in was if scopes[i] == [None]}       # the strip and the row
    for tab in rest:
        assert {i.rstrip("~") for i, on in now.items() if tab in on} == {i for i, on in was.items() if tab in on}
    assert serve(instrument, section)[2] == []
    with pytest.raises(Error, match="on that tab alone"):
        run(instrument, {"do": "clear", "page": "perform", "only": first}, section=section)


def test_clear_takes_a_ptz_cameras_panel_off_the_nest_page_too(instrument):  # noqa: F811
    nest = next(p for p in instrument.fresh["pages"] if p["id"].startswith("nest:"))
    panels = lambda tree: [n for n in every(tree) if layout_tree._name(n).endswith("_routes")         # noqa: E731
                           and "_chain" not in layout_tree._name(n)]                                 # not Perform's (#889)
    was = len(panels(serve(instrument, None)[0]))
    assert was
    tree, _, notes = serve(instrument, run(instrument, {"do": "clear", "page": nest["id"]})[0])
    assert notes == [] and panels(tree) == []
    # one tab alone: the others keep theirs
    tree, _, notes = serve(instrument, run(instrument, {"do": "clear", "page": nest["id"], "only": nest["tabs"][0]["id"]})[0])
    assert notes == [] and len(panels(tree)) == was


def test_clear_takes_a_tabs_chain_panels_with_the_last_of_its_own_controls(instrument):  # noqa: F811
    """scoobiekw/MagicLumenSynth#889: the FX return tab's panels of its chains are no widgets, so
    Clear can't list them: they go when nothing of the generator's is left on their tab, and stay
    while Perform's other tabs are cleared, or one of the tab's rows is deleted."""
    perform = instrument.fresh["pages"][0]
    fx = next(t["id"] for t in perform["tabs"] if t["label"] == "FX return")
    other = next(t["id"] for t in perform["tabs"] if t["label"] == "Logo")
    panels = lambda tree: [layout_tree._name(n) for n in every(tree) if layout_tree._name(n).endswith("_chains")]  # noqa: E731
    assert len(panels(serve(instrument, None)[0])) == 1
    for op, left in (({"do": "clear", "page": perform["id"]}, 0), ({"do": "clear", "page": perform["id"], "only": fx}, 0),
                     ({"do": "clear", "page": perform["id"], "only": other}, 1),
                     ({"do": "remove", "page": perform["id"], "id": "perform/choice/fx_loop_return/mode2"}, 1)):
        tree, _, notes = serve(instrument, run(instrument, op)[0])
        assert notes == [] and len(panels(tree)) == left, op


def test_the_exported_file_leaves_out_a_page_that_is_only_hidden(running):  # noqa: F811
    host, _ = running
    fresh = layout_tree.from_tree(touchosc_wire.tree(xml_of(host)[0]))
    for op in ({"do": "hide", "page": "perform"}, BLANK):
        section, _ = layout_builder.edit(None, fresh, op)
        data, info = layout_tree.exported(*xml_of(host), section)
        root = touchosc_wire.tree(zlib.decompress(data))
        assert info["notes"] == [] and named(root, "perform") is None
        master = named(root, "master")
        assert layout_tree._steps_of(master)[int(x_of(master))][0] != "perform"


def xml_of(host):
    return touchosc_export.xml_for_patch(host.patch(), dict(host.graph.instances), "Performance instrument")


# --- the running patch: one step of Undo each, and the file

def test_one_undo_brings_back_a_clear_and_a_blank_start_and_the_file_keeps_hidden_pages(running):  # noqa: F811
    host, builder = running
    me = object()
    builder.begin(me)
    before, root = copy.deepcopy(builder.reading["doc"]), copy.deepcopy(builder.layout.root)
    fader = next(m for m in builder.reading["offered"].modules)["params"][0]["address"]
    for op in ({"do": "clear", "page": "perform"}, BLANK, {"do": "hide", "page": "perform"}):
        state = builder.edit(me, op)
        assert builder.layout.root != root and state["undo"]
        builder.edit(me, {"do": "undo"})
        assert controller_layout.of(host.patch()) is None and builder.reading["doc"] == before
        assert first_difference(builder.layout.root, served_again(builder, root)) is None
    # an edited page comes back edited
    builder.edit(me, {"do": "new_page", "menu": "inputs"})
    builder.edit(me, add(fader))
    kept, tree = copy.deepcopy(controller_layout.of(host.patch())), copy.deepcopy(builder.layout.root)
    for op in ({"do": "clear", "page": OWN}, BLANK):
        builder.edit(me, op)
        builder.edit(me, {"do": "undo"})
        assert controller_layout.of(host.patch()) == kept and first_difference(builder.layout.root, served_again(builder, tree)) is None
    state = builder.edit(me, BLANK)
    assert [p["title"] for p in controller_layout.shown(state["doc"])] == ["Page 2"]
    assert set(state["pages"]) == {"own:2"} and all(w["page"] in (None, "own:2") for w in state["warnings"])
    saved = json.loads(json.dumps(host.patch()))
    builder.end(me)
    host.load_patch(saved)
    assert controller_layout.of(host.patch()) == saved[controller_layout.FIELD]
    assert named(builder.layout.root, "own_2") is not None and named(builder.layout.root, "perform") is None


@in_a_browser
def test_the_page_starts_from_blank_shows_a_hidden_page_and_undoes(served):  # noqa: F811
    host, builder, controller = served
    here = f"({BUILDER}.here.page || {{}}).id"
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        pages = "document.getElementById('epages').click()"
        b.evaluate(pages)
        click(b, "Start from blank")
        until_true(b, f"{here} === '{OWN}'", why="the empty page is never shown")
        assert b.evaluate("window.__lumen.root.findByName('bar_perform_label', true).values.text") == "Page"
        assert b.evaluate(f"{BUILDER}.items.length") == 0
        if not b.evaluate("document.getElementById('emenu').classList.contains('open')"):
            b.evaluate(pages)
        assert b.evaluate("[...document.querySelectorAll('#emenu button')].find(e => e.textContent.startsWith('Hide page')).disabled")
        b.evaluate("document.querySelector('#emenu [data-page=perform]').click()")
        until_true(b, f"{here} === 'perform' && {BUILDER}.items.length > 20", why="Perform is never shown again")
        for _ in range(2):
            b.evaluate("document.getElementById('eundo').click()")
            until_true(b, f"{BUILDER}.pending === 0", why="the undo was never answered")
        until_true(b, f"!{BUILDER}.state.undo && {here} === 'perform' && {BUILDER}.items.length > 20", why="Undo never brought the layout back")
        assert controller_layout.of(host.patch()) is None
        until_true(b, "window.__lumen.root.findByName('bar_perform_box', true).color.a === 1", why="the bar doesn't light Perform again")
        # one that only plays, standing on a page hidden under it, shows the one the bar's first item is
        b.evaluate("document.getElementById('edone').click()")
        until_true(b, f"!{BUILDER}.on", why="the editing never ended")
        end = time.monotonic() + 10
        while builder.editor is not None and time.monotonic() < end:
            time.sleep(0.05)
        other = object()
        builder.begin(other)
        builder.edit(other, BLANK)
        until_true(b, "(() => { const g = window.__lumen.root.findByName('own_1', true); return !!g && g.visible; })()", why="the page playing shows nothing")
