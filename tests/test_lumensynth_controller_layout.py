"""The Layout document (#688, docs/controller-layout-document.md, ADR 0016): the format a patch's
"controller_layout" keeps, what the patch carries of it, the style rules as warnings on it, and
today's generated layout (touchosc_export) read into it.

The expected documents here are the format's own worked example and small ones written out by
hand; the instrument's is checked against the layout the export makes for the same patch.
"""
import copy
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import patch as patch_files  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth.controller_layout import LayoutDocumentError  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402

DOC = os.path.join(ROOT, "docs", "controller-layout-document.md")
INSTRUMENT = "Performance instrument: two sides, a crossfader and mirrors"


def worked_example():
    """The format's worked example: the last "controller_layout" block of its doc."""
    text = open(DOC, encoding="utf-8").read()
    block = re.findall(r"```json\n(\"controller_layout\": \{.*?)\n```", text, re.DOTALL)[-1]
    return json.loads("{" + block + "}")["controller_layout"]


def page(**fields):
    return {"id": "p", "title": "Page", "menu": "inputs", "ownership": "edited", "widgets": [], **fields}


def widget(id_="w", kind="fader", frame=(8, 64, 48, 248), **fields):
    return {"id": id_, "kind": kind, "frame": list(frame), **fields}


def document(*pages, **fields):
    return {"version": 1, "canvas": [1024, 768], "grid": 8, "pages": list(pages), "unplaced": [], **fields}


# --- the format

def test_the_docs_worked_example_is_a_layout_document():
    doc = worked_example()
    assert controller_layout.check(doc) == doc
    nest = doc["pages"][1]
    assert [w["kind"] for w in nest["widgets"]] == ["tab_row", "destination_panel", "salvo", "viewer_tile", "label"]


def test_a_document_without_a_canvas_or_grid_gets_the_ipads():
    assert controller_layout.check({"version": 1, "pages": []}) == document()


def test_a_newer_version_is_kept_as_it_is_and_never_edited():
    newer = {"version": 2, "layouts": [{"name": "Main", "pages": "whatever version 2 says"}]}
    assert controller_layout.check(newer) == newer
    assert not controller_layout.editable(newer)
    assert controller_layout.editable(document())


@pytest.mark.parametrize("broken, says", [
    ([], "an object"),
    ({"pages": []}, "version"),
    ({"version": 1, "pages": {}}, "pages"),
    ({"version": 1, "canvas": [1024], "pages": []}, "canvas"),
    ({"version": 1, "grid": 0, "pages": []}, "grid"),
    (document(page(), page()), 'two pages "p"'),
    (document(page(menu="extras")), "menu"),
    (document(page(ownership="locked")), "ownership"),
    (document(page(tabs=[{"id": "a", "label": "A", "ownership": "locked"}])), "ownership"),
    (document(page(id="a", menu="perform"), page(id="b", menu="perform")), "one Perform page"),
    (document(page(colour={"role": "layer"})), "index"),
    (document(page(colour={"role": "plaid"})), "role"),
    (document(page(colour={"rgb": "red"})), "#rrggbb"),
    (document(page(widgets=[widget(kind="lua")])), 'kind "lua"'),
    (document(page(widgets=[widget(frame=(0, 0, 48))])), "frame"),
    (document(page(widgets=[widget(frame=(0, 0, 0, 48))])), "frame"),
    (document(page(widgets=[widget("a"), widget("a")])), 'two widgets "a"'),
    (document(page(id="a", widgets=[widget("w")]), page(id="b", widgets=[widget("w")])), 'two widgets "w"'),
    (document(page(widgets=[widget(bind={"address": "lumensynth/x"})])), "address"),
    (document(page(widgets=[widget(bind={"address": {"a": "/lumensynth/x/y"}})])), 'tab "a"'),
    (document(page(widgets=[widget(tabs=["a"])])), 'tab "a"'),
    (document(page(tabs=[{"id": "a", "label": "A"}, {"id": "a", "label": "B"}])), 'two tabs "a"'),
    (document(page(widgets=[widget(widgets=[])])), "container"),
    (document(page(widgets=[widget(kind="container")])), "widgets"),
    (document(page(tabs=[{"id": "a", "label": "A"}], widgets=[widget(bind={"matrix": {"a": [1, None]}})])), "text or a number"),
    (document(page(widgets=[widget(bind={"matrix": None})])), "text or a number"),
    (document(unplaced=[{"page": "p"}]), "address"),
])
def test_a_document_that_isnt_one_is_refused_saying_why(broken, says):
    with pytest.raises(LayoutDocumentError, match=re.escape(says)):
        controller_layout.check(broken)


def test_what_a_later_app_adds_is_kept():
    """An unknown setting is kept and ignored; so is a field this version doesn't know."""
    doc = document(page(note="mine", widgets=[widget(settings={"glow": 3}, hint="x")]), theme="dark")
    assert controller_layout.check(doc) == doc


def test_a_template_pages_widget_binds_by_its_tabs_context_or_an_address_per_tab():
    tabs = [{"id": "a", "label": "Side A", "group": "group3", "colour": {"role": "layer", "index": 0}},
            {"id": "b", "label": "Side B", "group": "group7", "colour": {"role": "layer", "index": 1}}]
    doc = document(page(tabs=tabs, widgets=[
        widget("mix", bind={"address": "/lumensynth/{group}/mix"}, colour={"role": "tab"}),
        widget("hue", frame=(64, 64, 48, 248), bind={"address": {"a": "/lumensynth/colour3/hue", "b": "/lumensynth/colour9/hue"}}),
        widget("blend", "choice", (128, 64, 96, 248), tabs=["b"], bind={"address": "/lumensynth/blend7/mode"})]))
    assert controller_layout.check(doc) == doc


def test_a_container_holds_widgets_placed_from_its_own_corner():
    """A grouping primitive (the maintainer, 2026-12-22): a container moves and is copied with what
    it holds, each still a widget of its own, and may hold containers; with "card" it is drawn as a
    module's card (touchosc-style.md rule 2)."""
    card = widget("colour", "container", (8, 64, 176, 232), settings={"card": True}, widgets=[
        widget("colour/hue", frame=(16, 48, 28, 176), bind={"address": "/lumensynth/colour1/hue"}),
        widget("colour/more", "container", (64, 48, 100, 176), widgets=[
            widget("colour/invert", "button", (8, 8, 44, 44), bind={"address": "/lumensynth/colour1/invert"})])])
    doc = controller_layout.check(document(page(widgets=[card])))
    placed = {w["id"]: frame for w, frame in controller_layout.placed(doc["pages"][0])}
    assert placed == {"colour": [8, 64, 176, 232], "colour/hue": [24, 112, 28, 176],
                      "colour/more": [72, 112, 100, 176], "colour/invert": [80, 120, 44, 44]}


def test_a_generated_page_is_stored_as_a_stub_and_an_edited_one_whole():
    doc = worked_example()
    drawn = copy.deepcopy(doc)
    drawn["pages"][0]["widgets"] = [widget("perform/crossfader", frame=(196, 696, 586, 52))]
    drawn["pages"][0]["tabs"] = [{"id": "a1", "label": "A1"}]
    assert controller_layout.stored(drawn) == doc


# --- generated or edited, each tab apart (the maintainer, 2026-12-22)

def tabbed(**fields):
    """A generated page of three tabs: a strip on them all, a fader of a's, one that a and b
    share with an address each, and a card of c's."""
    return page(**{"id": "perform", "ownership": "generated", "source": "perform",
                   "tabs": [{"id": t, "label": t.upper()} for t in "abc"],
                   "widgets": [widget("strip", frame=(8, 600, 900, 52), bind={"address": "/lumensynth/x/fade"}),
                               widget("a's", bind={"address": "/lumensynth/a/hue"}, tabs=["a"]),
                               widget("shared", frame=(64, 64, 48, 248),
                                      bind={"address": {"a": "/lumensynth/a/mix", "b": "/lumensynth/b/mix"}}),
                               widget("card", "container", (200, 64, 176, 232), tabs=["c"], widgets=[
                                   widget("c's", frame=(8, 8, 48, 200), bind={"address": "/lumensynth/c/hue"})])],
                   **fields})


def owned(p):
    return [controller_layout.ownership(p)] + [controller_layout.ownership(p, t["id"]) for t in p.get("tabs", [])]


def test_a_tab_is_generated_or_edited_as_its_page_until_it_says():
    p = tabbed()
    assert owned(p) == ["generated"] * 4
    p["tabs"][1]["ownership"] = "edited"
    assert owned(controller_layout.check(document(p))["pages"][0]) == ["generated", "generated", "edited", "generated"]
    assert owned(tabbed(ownership="edited")) == ["edited"] * 4


def test_a_widget_belongs_to_the_tabs_it_shows_on_or_to_the_page_when_that_is_all_of_them():
    assert controller_layout.scopes(tabbed()) == {"strip": [None], "a's": ["a"], "shared": ["a", "b"], "card": ["c"], "c's": ["c"]}
    assert controller_layout.scopes(page(widgets=[widget()])) == {"w": [None]}


def test_an_edit_to_a_widget_makes_its_tabs_edited_and_leaves_the_rest_generated():
    p = tabbed()
    controller_layout.mark_edited(p, controller_layout.scopes(p)["c's"])
    assert owned(p) == ["generated", "generated", "generated", "edited"]
    assert [w["id"] for w in p["widgets"]] == ["strip", "a's", "shared", "card"]      # nothing shared: nothing split
    controller_layout.mark_edited(p, controller_layout.scopes(p)["shared"])
    assert owned(p) == ["generated", "edited", "edited", "edited"]
    controller_layout.mark_edited(p, controller_layout.scopes(p)["strip"])              # the page's own: its tabs as they were
    assert owned(p) == ["edited"] * 4 and all("ownership" not in t for t in p["tabs"])
    assert controller_layout.check(document(p))


def test_a_tab_edited_alone_takes_its_own_copy_of_a_widget_it_shares():
    """Tab a edited, b still generated: the widget they share becomes a's, kept, and b's, the
    generator's still, which gives up the id."""
    p = tabbed()
    controller_layout.mark_edited(p, ["a"])
    assert owned(p) == ["generated", "edited", "generated", "generated"]
    by = {w["id"]: w for w in p["widgets"]}
    assert list(by) == ["strip", "shared~", "card", "a's", "shared"]                   # the generator's, then the edited tab's
    assert by["shared"]["bind"] == {"address": {"a": "/lumensynth/a/mix"}}
    assert by["shared~"]["bind"] == {"address": {"b": "/lumensynth/b/mix"}}
    assert controller_layout.scopes(p)["shared"] == ["a"] and controller_layout.scopes(p)["shared~"] == ["b"]
    assert controller_layout.check(document(p)) and controller_layout.warnings(document(p)) == []


def test_a_patch_stores_the_edited_tabs_widgets_and_draws_the_rest_from_the_generator():
    fresh = document(tabbed())
    doc = copy.deepcopy(fresh)
    controller_layout.mark_edited(doc["pages"][0], ["a"])
    doc["pages"][0]["widgets"][3]["frame"] = [300, 300, 48, 248]                        # a's fader, moved
    kept = controller_layout.stored(doc)["pages"][0]
    assert [w["id"] for w in kept["widgets"]] == ["a's", "shared"] and [t["id"] for t in kept["tabs"]] == ["a", "b", "c"]
    assert controller_layout.drawn(controller_layout.stored(doc), fresh) == doc
    assert controller_layout.drawn(controller_layout.stored(fresh), fresh) == fresh     # all generated: all the generator's
    # the patch changes under it: the generator moves the strip, renames tab b and gives the page a tab d
    later = copy.deepcopy(fresh)
    made = later["pages"][0]
    made["widgets"][0]["frame"] = [8, 640, 900, 52]
    made["tabs"][1]["label"] = "Bee"
    made["tabs"].append({"id": "d", "label": "D"})
    made["widgets"].append(widget("d's", bind={"address": "/lumensynth/d/hue"}, tabs=["d"]))
    now = controller_layout.drawn(controller_layout.stored(doc), later)["pages"][0]
    by = {w["id"]: w for w in now["widgets"]}
    assert by["strip"]["frame"] == [8, 640, 900, 52] and by["a's"]["frame"] == [300, 300, 48, 248]
    assert [(t["id"], t["label"]) for t in now["tabs"]] == [("a", "A"), ("b", "Bee"), ("c", "C"), ("d", "D")]
    assert owned(now) == ["generated", "edited", "generated", "generated", "generated"] and "d's" in by


def test_an_edited_page_is_kept_whole_and_a_generated_one_the_generator_dropped_is_gone():
    mine = page(id="mine", widgets=[widget("w-1")])
    edited = page(id="old", source="setup:gone", widgets=[widget("old/w")])
    stub = {"id": "s", "title": "My title", "menu": "setup", "ownership": "generated", "source": "setup:left", "set": ["title"]}
    fresh = document(tabbed(), page(id="new", ownership="generated", source="setup:new", widgets=[widget("new/w")]))
    doc = document(mine, edited, stub, {"id": "perform", "title": "Play", "menu": "perform", "ownership": "generated",
                                        "source": "perform", "set": ["title"]})
    now = controller_layout.drawn(doc, fresh)
    assert [p["id"] for p in now["pages"]] == ["perform", "new", "mine", "old"]         # the generator's order, then the user's own
    assert now["pages"][2] == mine and now["pages"][3] == edited
    assert now["pages"][0]["title"] == "Play" and now["pages"][0]["widgets"] == fresh["pages"][0]["widgets"]
    assert controller_layout.check(now)
    now = controller_layout.drawn({**doc, "ordered": True}, fresh)
    assert [p["id"] for p in now["pages"]] == ["mine", "old", "perform", "new"]         # the user's order, then what is new
    del doc["pages"][3]["set"]                      # a title nobody gave it follows the patch
    assert controller_layout.drawn(doc, fresh)["pages"][0]["title"] == fresh["pages"][0]["title"]


def test_regenerating_throws_the_edit_away_for_a_tab_or_for_the_whole_page():
    """Back to generated is an overwrite, never a merge (the maintainer, 2026-12-22)."""
    fresh = document(tabbed())
    doc = copy.deepcopy(fresh)
    p = doc["pages"][0]
    controller_layout.mark_edited(p, ["a", "c", None])
    next(w for w in p["widgets"] if w["id"] == "a's")["frame"] = [300, 300, 48, 248]
    next(w for w in p["widgets"] if w["id"] == "card")["frame"] = [500, 64, 176, 232]
    back = controller_layout.regenerated(doc, fresh, "perform", "a")
    assert owned(back["pages"][0]) == ["edited", "generated", "generated", "edited"]
    by = {w["id"]: w for w in back["pages"][0]["widgets"]}
    assert by["a's"]["frame"] == [8, 64, 48, 248] and by["card"]["frame"] == [500, 64, 176, 232]
    assert controller_layout.scopes(back["pages"][0])["shared"] == ["a", "b"]         # one widget again, under its own id
    assert controller_layout.regenerated(doc, fresh, "perform") == fresh
    assert doc["pages"][0]["ownership"] == "edited"                                     # a copy: `doc` is as it was
    with pytest.raises(controller_layout.LayoutDocumentError, match="nothing generates"):
        controller_layout.regenerated(document(page(id="mine")), fresh, "mine")
    with pytest.raises(controller_layout.LayoutDocumentError, match="no tab"):
        controller_layout.regenerated(doc, fresh, "perform", "z")


# --- in the patch

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def test_a_patch_carries_its_layout_document_through_the_host_and_a_file(ctx, tmp_path):
    doc = worked_example()
    with Host((32, 24), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path)) as h:
        h.load_patch({**rig.starter(), controller_layout.FIELD: doc})
        saved = h.patch()
        assert controller_layout.of(saved) == doc
        patch_files.write(tmp_path / "show.json", saved)
    assert controller_layout.of(patch_files.read(tmp_path / "show.json")) == doc
    assert controller_layout.of(rig.starter()) is None          # none: every page generated, as before


# --- the style rules as warnings (docs/touchosc-style.md)

def rules(doc):
    return [(w["rule"], w["page"], w["widgets"]) for w in controller_layout.warnings(controller_layout.check(doc))]


def test_the_worked_example_has_nothing_to_warn_of():
    assert controller_layout.warnings(worked_example()) == []


def test_widgets_that_overlap_are_warned_of_once_and_named():
    doc = document(page(widgets=[widget("a", frame=(8, 64, 48, 248)), widget("b", frame=(40, 64, 48, 248)),
                                 widget("c", frame=(96, 64, 48, 248)),
                                 widget("text", "label", (8, 64, 200, 20), settings={"text": "over a: no touch"})]))
    assert rules(doc) == [(4, "p", ["a", "b"])]
    text = controller_layout.warnings(doc)[0]["text"]
    assert '"a"' in text and '"b"' in text and "overlap" in text


def test_widgets_on_different_tabs_share_a_place_without_overlapping():
    tabs = [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]
    doc = document(page(tabs=tabs, widgets=[widget("a", tabs=["a"]), widget("b", tabs=["b"])]))
    assert rules(doc) == []
    doc["pages"][0]["widgets"].append(widget("both"))
    assert rules(doc) == [(4, "p", ["a", "both"]), (4, "p", ["b", "both"])]


def test_a_widget_in_its_container_doesnt_overlap_it_but_may_overlap_its_neighbour():
    doc = document(page(widgets=[widget("card", "container", (8, 64, 176, 232), widgets=[
        widget("a", frame=(8, 8, 48, 200)), widget("b", frame=(30, 8, 48, 200))])]))
    assert rules(doc) == [(4, "p", ["a", "b"])]


def test_a_frame_leaving_the_canvas_is_warned_of():
    doc = document(page(widgets=[widget("out", frame=(1000, 64, 48, 248)), widget("in", frame=(8, 64, 48, 248))]))
    assert rules(doc) == [(4, "p", ["out"])]


def test_a_button_under_44_points_is_warned_of_on_perform_and_setup_and_under_20_anywhere():
    small = [widget("bypass", "button", (8, 64, 40, 44)), widget("fader", "fader", (64, 64, 28, 176)),
             widget("tiny", "fader", (128, 64, 16, 176)),
             widget("modes", "choice", (200, 64, 150, 100), settings={"choices": ["a", "b", "c", "d"], "columns": 2}),
             widget("row", "choice", (400, 64, 120, 44), settings={"choices": ["a", "b", "c"]}),
             widget("inputs", "choice", (8, 300, 800, 44), settings={"labels": "inputs", "steps": 8}),
             widget("many", "choice", (8, 400, 320, 44), settings={"labels": "inputs", "steps": 8}),
             widget("preview", "choice", (560, 64, 400, 29), settings={"choices": ["a", "b"], "preview": True})]
    assert rules(document(page(menu="setup", widgets=small))) == [
        (5, "p", ["bypass"]), (5, "p", ["tiny"]), (5, "p", ["row"]), (5, "p", ["many"])]
    assert rules(document(page(menu="inputs", widgets=small))) == [(5, "p", ["tiny"])]


def test_settings_of_the_wrong_shape_warn_of_nothing_and_stop_nothing():
    """The rules warn, never refuse: a setting a later app wrote otherwise is only not counted."""
    doc = document(page(widgets=[widget("row", "choice", (8, 64, 400, 44), settings={"choices": 3, "columns": "two"}),
                                 widget("tabs", "tab_row", (8, 200, 400, 44), settings={"tabs": 3}),
                                 widget("mark", "mark_fader", (8, 300, 48, 200), settings={"inputs": "all", "moves": [1]})]))
    assert rules(doc) == []


def test_widgets_that_follow_the_routing_overlap_only_for_an_input_they_share():
    """A Source panel's marks: each shows for the inputs that have it, and may stand elsewhere for one."""
    def mark(id_, frame, inputs, **settings):
        return widget(id_, "mark_fader", frame, bind={"matrix": "m", "output": "output1"}, settings={"inputs": inputs, **settings})
    fader = mark("fader 7", (356, 455, 23, 256), [17, 18])
    preset = widget("preset", "preset", (356, 455, 45, 59), settings={"slot": 1, "inputs": [3]})
    assert rules(document(page(widgets=[fader, preset]))) == []                         # no input has both
    assert rules(document(page(widgets=[fader, mark("pad", (360, 455, 256, 256), [3, 17])]))) == [(4, "p", ["fader 7", "pad"])]
    moved = mark("pad", (360, 455, 256, 256), [3, 17], moves={"17": [521, 455, 256, 256]})
    assert rules(document(page(widgets=[fader, moved]))) == []                          # for 17 it stands aside
    fixed = widget("salvo", "salvo", (521, 716, 100, 44), settings={"matrix": "m", "salvo": "Show"})
    assert rules(document(page(widgets=[moved, fixed]))) == []
    low = mark("pad", (360, 455, 256, 256), [3, 17], moves={"17": [521, 455, 256, 300]})
    assert rules(document(page(widgets=[low, fixed]))) == [(4, "p", ["pad", "salvo"])]   # where it stands for 17
    off = mark("pad", (360, 455, 256, 256), [3, 17], moves={"17": [900, 455, 256, 256]})
    assert rules(document(page(widgets=[off]))) == [(4, "p", ["pad"])]


def test_a_widget_off_its_tabs_colour_is_warned_of_on_a_template_page():
    tabs = [{"id": "a", "label": "A", "colour": {"role": "layer", "index": 0}},
            {"id": "b", "label": "B", "colour": {"role": "layer", "index": 1}}]
    doc = document(page(tabs=tabs, colour={"role": "layer", "index": 0}, widgets=[
        widget("follows", colour={"role": "tab"}), widget("level b", frame=(64, 64, 48, 248), colour={"role": "layer", "index": 1}),
        widget("fade", frame=(128, 64, 48, 248), colour={"role": "strip"}),
        widget("odd", frame=(192, 64, 48, 248), colour={"role": "layer", "index": 5}),
        widget("own", frame=(256, 64, 48, 248), colour={"rgb": "#ff00ff"}),
        widget("b's on a", frame=(320, 64, 48, 248), colour={"role": "layer", "index": 1}, tabs=["a"])]))
    assert rules(doc) == [(2, "p", ["odd"]), (2, "p", ["own"]), (2, "p", ["b's on a"])]


def card(id_, frame, **fields):
    return widget(id_, "container", frame, settings={"card": True}, widgets=[], **fields)


def test_cards_closer_than_8_points_are_warned_of():
    """Rule 2: module cards stand 8 or more apart, so modules of one colour don't run together."""
    a = card("a", (8, 64, 176, 232))
    assert rules(document(page(widgets=[a, card("b", (192, 64, 176, 232))]))) == []            # 8 apart: just enough
    doc = document(page(widgets=[a, card("b", (188, 64, 176, 232))]))                             # 4 to its right
    assert rules(doc) == [(2, "p", ["a", "b"])]
    text = controller_layout.warnings(doc)[0]["text"]
    assert '"a"' in text and '"b"' in text and "8 points" in text and "4 apart" in text
    assert rules(document(page(widgets=[a, card("under", (8, 300, 176, 100))]))) == [(2, "p", ["a", "under"])]   # 4 under it
    assert rules(document(page(widgets=[a, card("corner", (188, 300, 176, 100))]))) == [(2, "p", ["a", "corner"])]
    assert rules(document(page(widgets=[a, card("over", (100, 100, 176, 232))]))) == [(2, "p", ["a", "over"])]   # one on the other
    assert rules(document(page(widgets=[a, card("far", (188, 400, 176, 100))]))) == []           # 4 to the side, well below
    plain = widget("plain", "container", (188, 64, 176, 232), widgets=[])                        # a container that is no card
    assert rules(document(page(widgets=[a, plain]))) == []


def test_cards_are_too_close_only_on_a_tab_they_share_and_a_card_holds_cards():
    tabs = [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}]
    doc = document(page(tabs=tabs, widgets=[card("a", (8, 64, 176, 232), tabs=["a"]), card("b", (8, 64, 176, 232), tabs=["b"])]))
    assert rules(doc) == []
    doc["pages"][0]["widgets"].append(card("both", (188, 64, 176, 232)))
    assert rules(doc) == [(2, "p", ["a", "both"]), (2, "p", ["b", "both"])]
    inner = [card("left", (8, 8, 60, 100)), card("right", (72, 8, 60, 100))]                      # 4 apart, in their card
    outer = widget("outer", "container", (8, 64, 176, 232), settings={"card": True}, widgets=inner)
    assert rules(document(page(widgets=[outer]))) == [(2, "p", ["left", "right"])]              # not the card that holds them


def test_cards_that_follow_the_routing_are_too_close_only_for_an_input_both_show_for():
    """A camera two inputs play has a panel for each in the same place: never shown together."""
    def panel(wid, x, *inputs):
        return widget(wid, "container", (x, 64, 176, 232), settings={"card": True, "inputs": list(inputs)}, widgets=[])
    assert rules(document(page(widgets=[panel("a", 8, 3), panel("b", 8, 5)]))) == []
    assert rules(document(page(widgets=[panel("a", 8, 3), panel("b", 188, 3, 5)]))) == [(2, "p", ["a", "b"])]
    assert rules(document(page(widgets=[panel("a", 8, 3), card("always", (188, 64, 176, 232))]))) == [(2, "p", ["a", "always"])]


def test_a_compiled_layout_over_the_node_budget_is_warned_of():
    """Rule 7: the count is the compiled layout's, so whoever compiled it gives it."""
    doc = document(page(widgets=[widget()]))
    assert controller_layout.NODE_BUDGET == 2500
    assert rules(doc) == [] and controller_layout.warnings(doc, nodes=2500) == []
    over = controller_layout.warnings(doc, nodes=2501)
    assert [(w["rule"], w["page"], w["widgets"]) for w in over] == [(7, None, [])]
    assert "2,501 nodes" in over[0]["text"] and "2,500" in over[0]["text"]
    both = document(page(widgets=[widget("a"), widget("b", frame=(40, 64, 48, 248))]))
    assert [w["rule"] for w in controller_layout.warnings(both, nodes=3000)] == [7, 4]          # the whole layout's first
    assert controller_layout.warnings({"version": 2}, nodes=3000) == []                         # a newer app's: none


# --- today's generated layout, read into a document

def no_devices(system, name, options, receives):
    raise LookupError(f"no {system} source in the tests")


def instrument_layout(ctx, folder, change=None):
    """The Performance instrument's generated layout: (its tree, what the export says it holds,
    its document). `change(patch)`: makes the patch another first, for a made-up case."""
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(folder)) as h:
        patch = bundled.read(INSTRUMENT)
        if change is not None:
            change(patch)
        h.load_patch(patch)
        h.set_time(0.1)
        h.run_frame()
        xml, info = touchosc_export.xml_for_patch(h.patch(), dict(h.graph.instances), "Performance instrument")
    root = touchosc_wire.tree(xml)
    return root, info, layout_tree.from_tree(root)


@pytest.fixture(scope="module")
def instrument(ctx, tmp_path_factory):
    return instrument_layout(ctx, tmp_path_factory.mktemp("instrument"))


def by_id(doc):
    return {w["id"]: (w, frame, p) for p in doc["pages"] for w, frame in controller_layout.placed(p)}


def test_the_generated_layout_reads_into_a_document_of_generated_pages(instrument):
    root, _, doc = instrument
    assert controller_layout.check(doc) == doc
    assert json.loads(json.dumps(doc)) == doc
    assert {p["ownership"] for p in doc["pages"]} == {"generated"}
    assert all(set(p) <= {"id", "title", "menu", "colour", "ownership", "source"} for p in controller_layout.stored(doc)["pages"])
    assert layout_tree.from_tree(root) == doc             # the same layout: the same ids
    assert (len(doc["pages"]), len(by_id(doc))) == (10, 357)      # 356 while Mirror's dropdown had no Bypass over it; 351 while chains' blend modes and Mirrors were grids of buttons; 357 while the mirrors' Mixers had cards of their own; 366 while each Router had a Quantize (#903); (11, 410) while the FX return had a Setup page and its own Color and Geometry (#882);
    # 392 while its chains' Controls stood side by side, each a widget: a chain's panel isn't read yet (#889); 365 while its
    # Quantize stood on its tab, not on a named line of the Routing settings


def test_an_edit_on_one_perform_tab_leaves_the_others_generated(instrument):
    """Per tab, not per page (the maintainer, 2026-12-22): a control of one tab's alone makes
    that tab edited; one a Group's copies share (A1's Saturation, which A2, B1 and B2 play too)
    makes those four."""
    _, _, fresh = instrument
    doc = copy.deepcopy(fresh)
    perform = doc["pages"][0]
    where = controller_layout.scopes(perform)
    alone = next(w for w, on in where.items() if len(on) == 1 and on != [None])
    controller_layout.mark_edited(perform, where[alone])
    edited = [t["id"] for t in perform["tabs"] if controller_layout.ownership(perform, t["id"]) == "edited"]
    assert edited == where[alone] and controller_layout.ownership(perform) == "generated"
    kept = controller_layout.stored(doc)
    assert {tuple(on) for on in controller_layout.scopes(kept["pages"][0]).values()} == {tuple(edited)}
    assert all("widgets" not in p for p in kept["pages"][1:])
    assert controller_layout.drawn(kept, fresh) == doc
    assert controller_layout.regenerated(doc, fresh, "perform", edited[0]) == fresh
    sides = ["side_a_src1", "side_a_src2", "side_b_src1", "side_b_src2"]
    assert where["perform/fader/side_a_s1_color/saturation"] == sides
    controller_layout.mark_edited(perform, sides)
    assert sum(controller_layout.ownership(perform, t["id"]) == "edited" for t in perform["tabs"]) == 5
    assert controller_layout.warnings(controller_layout.check(doc)) == []


def test_its_pages_are_the_top_bars_perform_then_each_menus(instrument):
    _, info, doc = instrument
    assert [(p["menu"], p["title"]) for p in doc["pages"]] == (
        [("perform", "Perform"), ("inputs", "Source panel"), ("routing", "Dest"), ("inputs", "Colors")] + [("setup", t) for t in info["setup"]])
    assert [p["source"] for p in doc["pages"][:5]] == ["perform", "nest:sources", "routing:destinations", "colours:inputs", "setup:uvc1_color"]
    perform, nest = doc["pages"][:2]
    assert [t["label"] for t in perform["tabs"]] == info["pages"]
    assert [t["colour"] for t in perform["tabs"][:3]] + [perform["tabs"][-1]["colour"]] == [
        {"role": "layer", "index": 0}, {"role": "layer", "index": 1}, {"role": "layer", "index": 2}, {"role": "master"}]
    assert [t["label"] for t in nest["tabs"]] == info["master"][1:10]
    assert [(t["matrix"], t["output"]) for t in nest["tabs"]] == [("sources", f"output{n}") for n in range(1, 10)]
    assert nest["tabs"][0]["colour"] == {"role": "slot", "index": 0} and doc["pages"][4]["colour"] == {"role": "slot", "index": 0}


def test_the_strips_controls_are_where_the_export_put_them(instrument):
    """Frames and bindings as docs/touchosc-style.md's strip has them (the crossfader's row the
    lowest control, the levels under their tabs)."""
    _, _, doc = instrument
    widgets = by_id(doc)
    fade, frame, _ = widgets["perform/fader/crossfader/crossfade"]         # its name baked in: no feedback names it
    assert fade == {"id": "perform/fader/crossfader/crossfade", "kind": "fader", "frame": [140, 696, 688, 52],
                    "bind": {"address": "/lumensynth/crossfader/crossfade"}, "label": "Crossfader",
                    "colour": {"role": "strip"}, "settings": {"orientation": "horizontal", "double_tap": "reset"}}
    level, frame, _ = widgets["perform/fader/side_a_blend/opacity2"]
    assert (frame, level["colour"], "tabs" in level) == ([24, 456, 52, 234], {"role": "layer", "index": 0}, False)
    tap = widgets["perform/button/tap"][0]
    assert tap["settings"] == {"mode": "momentary", "readout": "/lumensynth/bpm"} and tap["label"] == "Tap"
    row = widgets["perform/tab_row/tabs"][0]
    assert row["frame"] == [8, 404, 1008, 44] and row["settings"]["tabs"] == [t["id"] for t in doc["pages"][0]["tabs"]]


def test_a_page_templates_control_binds_an_address_for_each_tab_on_its_modules_card(instrument):
    _, _, doc = instrument
    widgets = by_id(doc)
    sides = ["side_a_src1", "side_a_src2", "side_b_src1", "side_b_src2"]        # A1, A2, B1, B2: one page of four
    fader, frame, _ = widgets["perform/fader/side_a_s1_color/saturation"]
    assert fader["bind"] == {"address": {t: f"/lumensynth/{i}/saturation" for t, i in zip(
        sides, ["side_a_s1_color", "side_a_s2_color", "side_b_s1_color", "side_b_s2_color"])}}
    assert (fader["colour"], frame) == ({"role": "tab"}, [22, 196, 28, 196])
    assert "label" not in fader and "tabs" not in fader         # named by its parameter, shown where its card is
    card = widgets["perform/container/side_a_s1_color"][0]
    assert (card["frame"], card["settings"], card["tabs"]) == ([5, 143, 174, 252], {"card": True}, sides)
    assert fader in card["widgets"] and fader["frame"] == [17, 53, 28, 196]
    name = next(w for w in card["widgets"] if w["kind"] == "label")
    assert name["settings"]["text"] == "Color" and name["settings"]["follow"]["side_b_src2"] == "/lumensynth/side_b_s2_color/short_label"
    bypass = next(w for w in card["widgets"] if w.get("settings", {}).get("role") == "bypass")
    assert bypass["bind"]["address"]["side_b_src2"] == "/lumensynth/side_b_s2_color/bypass"
    blend = widgets["perform/choice/side_a_blend/mode3"][0]                     # only A2 and B2 blend into the side
    assert blend["bind"] == {"address": {"side_a_src2": "/lumensynth/side_a_blend/mode3", "side_b_src2": "/lumensynth/side_b_blend/mode3"}}
    assert blend["settings"]["popout"] and blend["settings"]["choices"][:4] == ["alpha", "reveal", "add", "add_50"]
    pad = widgets["perform/xy/side_a_s1_geo/position_x"][0]
    assert pad["bind"]["y"]["side_a_src1"] == "/lumensynth/side_a_s1_geo/position_y"


def test_the_nest_pages_places_and_marks_are_widgets_of_their_own(instrument):
    """The maintainer, 2026-12-22: the Source panel's source buttons and faders are editable too. Each
    plays whatever its tab's Matrix output routes; frames as the rig's positions scaled put them."""
    _, _, doc = instrument
    nest = doc["pages"][1]
    kinds = [w["kind"] for w in nest["widgets"]]
    assert {k: kinds.count(k) for k in dict.fromkeys(kinds)} == {
        "crosspoint": 30, "mark_fader": 12, "mark_xy": 2, "preset": 8, "container": 1, "popout": 1}     # the last: the PTZ camera's panel
    widgets = {w["id"]: w for w in nest["widgets"]}
    here = {"matrix": "{matrix}", "output": "{output}"}
    first = widgets["nest:sources/crosspoint/place1"]
    assert first == {"id": "nest:sources/crosspoint/place1", "kind": "crosspoint", "frame": [26, 58, 154, 44],
                     "colour": {"role": "tab"}, "settings": {**here, "place": 1}}
    assert [widgets[f"nest:sources/crosspoint/place{k}"]["settings"]["place"] for k in range(1, 26)] == list(range(1, 26))
    re_entry = widgets["nest:sources/crosspoint/input26"]                   # the row under the grid: an input each
    assert (re_entry["frame"], re_entry["settings"]) == ([26, 378, 154, 44], {**here, "input": 26})
    fader = widgets["nest:sources/mark_fader/1"]
    assert (fader["frame"], fader["bind"], fader["settings"]["mark"], fader["settings"]["double_tap"]) == (
        [26, 455, 23, 256], here, 1, "reset")
    assert fader["settings"]["inputs"][:5] == [1, 2, 4, 5, 6] and "moves" not in fader["settings"]     # not the PTZ camera's, 3
    assert widgets["nest:sources/mark_fader/7"]["settings"]["inputs"] == [17, 18, 19, 26, 27, 28, 29, 30]
    pad = widgets["nest:sources/mark_xy/1"]                                 # after each input's own faders
    assert pad["frame"] == [301, 455, 256, 256] and pad["settings"]["moves"]["11"] == [356, 455, 256, 256]
    assert "1" not in pad["settings"]["moves"] and 11 in pad["settings"]["inputs"]
    preset = widgets["nest:sources/preset/1"]                               # the PTZ camera's, input 3
    assert (preset["frame"], preset["bind"], preset["settings"]) == (
        [920, 436, 45, 72], here, {"slot": 1, "store_on_hold": True, "inputs": [3]})


def panels(page):
    """{Matrix input: the widgets of the PTZ camera panel a Source panel `page` shows while its output routes it}."""
    out = {}
    for w, _ in controller_layout.placed(page):
        shown = w.get("settings", {}).get("inputs")
        if w["kind"] not in ("mark_fader", "mark_xy", "preset", "popout") and shown:
            assert len(shown) == 1
            out.setdefault(shown[0], []).append(w)
    return out


def routed_groups(root):
    """{Matrix input: [the groups of generated layout `root` shown while a Source panel tab's output routes it]}:
    each beside the box that shows it, <group>_routes (touchosc_export.CAMERA_SCRIPT). Not the panels
    of the chains a Bus router picks between (#889), shown the same way by its Program."""
    out = {}

    def walk(n):
        kids = {layout_tree._name(c): c for c in n[5]}
        for name, c in kids.items():
            if layout_tree._prop(c, "script") == touchosc_export.CAMERA_SCRIPT and not layout_tree._name(n).endswith("_chains"):
                number = int(layout_tree._prop(c, "tag").rsplit("input ", 1)[1])
                out.setdefault(number, []).append(kids[name.removesuffix("_routes")])
            walk(c)
    walk(root)
    return out


def test_a_ptz_cameras_panel_on_the_nest_page_is_widgets_shown_for_the_input_that_routes_it(instrument):
    """scoobiekw/MagicLumenSynth#840: the camera's controls there, laid out as on its Setup page,
    are widgets of the document like the page's others, each showing for the camera's input
    ("inputs") and standing where the export put it."""
    root, _, doc = instrument
    nest = doc["pages"][1]
    (number, panel), = panels(nest).items()
    (group,), = routed_groups(root).values()
    assert number == 3 and sorted(routed_groups(root)) == [3]       # the PTZ Group's input, as the box that shows it says
    kinds = [w["kind"] for w in panel]
    assert {k: kinds.count(k) for k in dict.fromkeys(kinds)} == {"container": 1, "joystick": 1, "fader": 4, "zoom_rocker": 2, "choice": 2}
    card = panel[0]
    assert card in nest["widgets"] and card["widgets"] == panel[1:]         # its card, holding its controls
    assert card["settings"] == {"card": True, "inputs": [3]}
    assert {w["id"].split("/")[0] for w in panel} == {"nest:sources"}
    at = {w["id"]: frame for w, frame in controller_layout.placed(nest)}
    nodes = {}
    assert layout_tree.from_tree(root, None, nodes) == doc
    assert layout_tree._frame(group) == [0, 410, 914, 308]          # on its page, which stands under the top bar (26)
    for w in panel:                                 # each read from a control of the panel's group, standing there
        home, corner, (control, *others) = nodes[w["id"]]
        parts = [control, *(n for n in others if w["kind"] == "zoom_rocker" and layout_tree._name(n).endswith(("_up", "_down")))]     # its value's bar, and them
        x, y, width, height = layout_tree._union([layout_tree._frame(n) for n in parts])
        assert home is group and corner == (0, 436) and at[w["id"]] == [x, 436 + y, width, height]
        assert w["colour"] == {"role": "tab"} and "tabs" not in w             # every tab's, in the picked tab's colour
    zoom = next(w for w in panel if w.get("bind") == {"address": "/lumensynth/ndi_ptz_head/zoom"})
    assert zoom["id"] == "nest:sources/fader/ndi_ptz_head/zoom" and zoom["settings"] == {"step": 0.02, "repeat": 0.0, "inputs": [3]}
    assert at[zoom["id"]] == [402, 489, 51, 252]
    # as on its Setup page: each control there too, playing the same in the same way
    setup = {(w["kind"], json.dumps(w["bind"], sort_keys=True)): w for w, _, p in by_id(doc).values()
             if p["menu"] == "setup" and w.get("bind")}
    for w in panel[1:]:
        twin = setup[w["kind"], json.dumps(w["bind"], sort_keys=True)]
        assert w["settings"] == {**twin.get("settings", {}), "inputs": [3]} and w.get("label") == twin.get("label")
    assert controller_layout.scopes(nest)[zoom["id"]] == [None]                # an edit to it is one to the page's own


def test_a_camera_two_inputs_play_has_a_panel_for_each_of_them(ctx, tmp_path):
    """A made-up patch: the PTZ Group feeds the Matrix's input 5 as well as 3, and has no Iris. A
    panel for each input, of the same controls with ids of their own, each showing for its input."""
    def change(patch):
        next(w for w in patch["wires"] if w["to"] == ["sources", "input5"])["from"] = ["ndi_ptz_geo", "picture"]
        group = next(g for g in patch["groups"] if g["id"] == "ndi_ptz")
        group["controls"] = [c for c in group["controls"] if c["param"] != ["ndi_ptz_head", "iris"]]
    root, _, doc = instrument_layout(ctx, tmp_path, change)
    assert controller_layout.check(doc) == doc and controller_layout.warnings(doc) == []
    found = panels(doc["pages"][1])
    assert sorted(found) == [3, 5] and sorted(routed_groups(root)) == [3, 5]
    plays = [[(w["kind"], w.get("bind")) for w in found[n]] for n in (3, 5)]
    assert plays[0] == plays[1] and len(plays[0]) == 9                      # the card and eight controls: no Iris
    assert not any("iris" in json.dumps(w.get("bind")) for w in found[3])
    assert [w["id"] for w in found[5]] == [w["id"] + "#2" for w in found[3]]
    assert all(w["settings"]["inputs"] == [n] for n in (3, 5) for w in found[n])
    presets = [w for w in doc["pages"][1]["widgets"] if w["kind"] == "preset"]
    assert len(presets) == 8 and all(w["settings"]["inputs"] == [3, 5] for w in presets)
    left = unread(root)
    assert left["lost"] == [] and any("_popout" in name for name in left["not read yet"])


def test_a_router_page_is_its_salvos_and_an_xy_router(instrument):
    _, _, doc = instrument
    dest = doc["pages"][2]
    kinds = [w["kind"] for w in dest["widgets"]]
    assert kinds.count("salvo") == 4 and kinds.count("xy_router") == 1
    router = next(w for w in dest["widgets"] if w["kind"] == "xy_router")
    assert router["bind"] == {"matrix": "destinations"} and router["frame"] == [0, 186, 1024, 138]
    assert router["settings"] == {"outputs": ["output1", "output2", "output3", "output4"], "inputs": 8}
    salvos = [w for w in dest["widgets"] if w["kind"] == "salvo"]
    assert [w["settings"] for w in salvos] == [
        {"matrix": "destinations", "salvo": "Show"}, {"matrix": "destinations", "salvo": "Clean"},
        {"matrix": "destinations", "salvo": "Safe: Logo", "hold": 0.6}, {"matrix": "destinations", "salvo": "Safe: Cam 1", "hold": 0.6}]
    assert ["colour" in w for w in salvos] == [True, True, False, False]    # a Safe Salvo's red is the renderer's
    joystick = [w for w, _, p in by_id(doc).values() if w["kind"] == "joystick"]
    assert [(w["bind"], w["settings"]["modes"]) for w in joystick] == [
        ({"x": "/lumensynth/ndi_ptz_head/pan_speed", "y": "/lumensynth/ndi_ptz_head/tilt_speed"},
         {"x": "/lumensynth/ndi_ptz_head/pan_mode", "y": "/lumensynth/ndi_ptz_head/tilt_mode"})] * 2    # the Source panel's panel, and Setup


def sent(root):
    """Every parameter address a control of the generated layout plays, outside the Source panel pickers
    and marks: what its faders, pads and buttons send, and what its rows of choices pick."""
    types = {v: k for k, v in touchosc_wire.TYPES.items()}
    nest = (touchosc_export.NEST_BUTTON_SCRIPT, touchosc_export.NEST_FADER_SCRIPT, touchosc_export.PRESET_SCRIPT)
    out = set()

    def walk(n):
        props = {k: v for _, k, v in n[2]}
        if types[n[1]] in ("FADER", "XY", "BUTTON") and not any(s in props.get("script", "") for s in nest):
            out.update("".join(p[2] for p in m[7]).removesuffix("/norm") for m in n[4][1] if m[1])
        tag = props.get("tag", "").split()
        if not any(s in props.get("script", "") for s in nest):
            out.update(a for w in tag if w.startswith("joystick:") for a in w[len("joystick:"):].split(",")[:2])
            out.update(a for w in tag if w.startswith("colour:") for a in w[len("colour:"):].split("|") if a != "-")
        if types[n[1]] == "RADIO" and tag[:1] and tag[0] in ("names", "numbers", "inputs", "grid"):
            out.update(a for a in tag[1].split("|") if a != "-")
        for c in n[5]:
            walk(c)
    walk(root)
    return out


def timing_panel(root):
    """What Timing opens (#903): the reader leaves it to the generator."""
    return next(n for n in layout_tree._every(root) if layout_tree._name(n) == f"{touchosc_export.TIMING}_panel")


def test_every_parameter_the_layout_plays_is_bound_by_a_widget_and_no_other(instrument):
    root, _, doc = instrument
    bound = set()
    for w, _, _ in by_id(doc).values():
        for key in controller_layout.ADDRESSES:
            value = w.get("bind", {}).get(key)
            bound.update(value.values() if isinstance(value, dict) else [value] if value else [])
    played = sent(root)
    assert len(played) > 250
    panels = sent(next(n for n in layout_tree._every(root) if layout_tree._name(n).endswith("_chains")))     # not read yet (#889)
    assert len(panels) == 41 and all(a.startswith("/lumensynth/fx_loop_") for a in panels) and not panels & bound
    timing = sent(timing_panel(root))
    assert timing >= {"/lumensynth/quantize", "/lumensynth/resync", "/lumensynth/beats_per_bar"} and not timing & bound
    assert bound == played - panels - timing


PLAYED = ("FADER", "XY", "RADIO", "BUTTON", "RADIAL", "ENCODER")     # the node types a hand plays
NOT_READ_YET = (re.compile(r"_popout\d+$"), re.compile(r"_chains$"), re.compile(r"^timing_panel$"))   # the names of the groups the reader doesn't read yet
# (docs/controller-layout-document.md, "Not built yet"): what a Source panel's popout opens, and the panels of the
# chains a Group's Bus router picks between (#889), and what Timing opens (#903)


def unread(root):
    """The controls of generated layout `root` that no widget of its document holds, as
    {"navigation": the top bar's, its menus' and what its popout covers Perform with: the document's pages, not widgets;
    "not read yet": NOT_READ_YET's; "lost": any other} of names."""
    nodes, held = {}, set()
    layout_tree.from_tree(root, None, nodes)

    def hold(n):
        held.add(n[0])
        for c in n[5]:
            hold(c)
    for _, _, ns in nodes.values():
        for n in ns:
            hold(n)
    types = {v: k for k, v in touchosc_wire.TYPES.items()}
    out = {"navigation": [], "not read yet": [], "lost": []}

    def walk(n, above):
        name = layout_tree._name(n)
        if types[n[1]] in PLAYED and n[0] not in held and layout_tree._prop(n, "interactive") is not False:
            where = ("navigation" if any(a in ("bar", "pop_back") or a.startswith("menu_") for a in above)
                     else "not read yet" if any(r.search(a) for r in NOT_READ_YET for a in above) else "lost")
            out[where].append(name)
        for c in n[5]:
            walk(c, above + [name])
    walk(root, [])
    return out


def test_every_control_the_generator_makes_is_held_by_a_widget_of_the_document(instrument):
    """A control the generator makes that the reader doesn't know is left out of the document
    without a word: the builder can't select it, and nothing fails. (A PTZ camera's panel went so
    when the generator gained it, 2026-12-22, until scoobiekw/MagicLumenSynth#840 read it.) So
    every control a hand plays is held by a widget, but for the navigation and what NOT_READ_YET
    names: what a Source panel's popout opens, the FX return tab's panels of its chains, and what
    Timing opens."""
    found = unread(instrument[0])
    timing = [layout_tree._name(n) for n in layout_tree._every(timing_panel(instrument[0]))]
    assert found["lost"] == [] and all("_popout" in name or name.startswith("fx_loop_") or name in timing for name in found["not read yet"])
    assert found["navigation"]
    # a made-up layout: a panel the reader doesn't know (the box that shows it has another script) is lost, and said to be
    odd = copy.deepcopy(instrument[0])

    def forget(n):
        for prop in n[2]:
            if prop[1] == "script" and prop[2] == touchosc_export.CAMERA_SCRIPT:
                prop[2] = "-- a script the reader hasn't met"
        for c in n[5]:
            forget(c)
    forget(odd)
    lost = unread(odd)["lost"]
    assert len(lost) == 13 and all("_ndi_ptz_head_" in name for name in lost)


def test_the_generated_layout_passes_its_own_style_rules_as_a_document(instrument):
    """The style tests on the document (#688's step 1): what tests/test_lumensynth_touchosc.py
    holds the export's tree to (rules 2, 4, 5 and 7), the document's warnings find nothing against."""
    root, info, doc = instrument
    assert layout_tree.count(root) == info["controls"] < controller_layout.NODE_BUDGET
    assert controller_layout.warnings(doc, nodes=info["controls"]) == []
    assert sum(w["kind"] == "container" and w["settings"].get("card") for p in doc["pages"] for w, _ in controller_layout.placed(p)) > 32


def test_the_starter_rigs_layout_reads_too(ctx, tmp_path):
    with Host((32, 24), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(rig.starter())
        xml, info = touchosc_export.xml_for_patch(h.patch(), dict(h.graph.instances))
    root = touchosc_wire.tree(xml)
    doc = layout_tree.from_tree(root)
    assert controller_layout.check(doc) == doc and doc["pages"][0]["menu"] == "perform"
    assert unread(root)["lost"] == []
    bound = {v for w, _, _ in by_id(doc).values() for k in controller_layout.ADDRESSES
             for v in ([w["bind"][k]] if isinstance(w.get("bind", {}).get(k), str) else (w.get("bind", {}).get(k) or {}).values())}
    assert bound == sent(root) - sent(timing_panel(root)) and bound
    assert controller_layout.warnings(doc) == []
