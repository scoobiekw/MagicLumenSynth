"""Pages and tabs of the user's own in the builder (scoobiekw/MagicLumenSynth#836; layout_pages.py,
layout_tree.py's "pages and tabs of the user's own"): made, copied, named, put in a menu and in
order, coloured and deleted, tabs added and a widget shown on some of them, and drawn by both
controllers from one tree, the top bar with them. On the Performance instrument and on a patch made
up here; skips without an OpenGL 3.3 context (the Host that makes a layout)."""
import copy
import json
import os
import sys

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
from test_lumensynth_layout_controls import hears  # noqa: E402
from test_lumensynth_layout_controls import sends  # noqa: E402
from test_lumensynth_layout_controls import serve  # noqa: E402
from test_lumensynth_web_controller import CODE  # noqa: E402

Error = controller_layout.LayoutDocumentError
OWN = "own:1"


def run(rig, *ops, section=None):
    """The section `ops` leave, and what the last did."""
    did = None
    for op in ops:
        section, did = layout_builder.edit(section, rig.fresh, op, rig.offered)
    return section, did


def drawn(rig, section):
    return controller_layout.drawn(controller_layout.check(section), rig.fresh)


def page_of(rig, section, page=OWN):
    return next(p for p in drawn(rig, section)["pages"] if p["id"] == page)


def every(root):
    out = [root]
    for n in out:
        out.extend(n[5])
    return out


def bar(tree):
    """{menu: [(the tile's text, its "go")]} as the top bar's menus list them, checked against the bar's own lines and the master row."""
    kids = {layout_tree._name(n): n for n in tree[5]}
    lines = [line.split(" ", 3) for line in layout_tree._prop(kids["bar"], "tag").split("\n")]
    out = {}
    for go, menu, rgb, text in lines:
        out.setdefault(menu, []).append((text, go))
    steps = layout_tree._steps_of(kids["master"])
    assert layout_tree._prop(kids["master"], "steps") == len(steps)
    for menu, tiles in out.items():
        for text, go in tiles:
            page = {layout_tree._name(n): n for n in every(tree)}[steps[int(go.split(":")[0])][0]]
            assert page is not None, text
        if menu == "perform":
            continue
        shown = kids[f"menu_{menu}"]
        texts = [layout_tree._label_text(n) for n in shown[5] if layout_tree._TYPES[n[1]] == "LABEL"]
        goes = [layout_tree._prop(n, "tag") for n in shown[5] if layout_tree._name(n).endswith("_go")]
        assert texts == [t for t, _ in tiles] and goes == [f"go:{go}" for _, go in tiles]
    assert {n for n in kids if n.startswith("menu_")} == {f"menu_{m}" for m in out if m != "perform"}
    return out


def shown_by(tree, go, step=None):
    """The names of the groups shown once the bar's `go` is picked, and `step` of the page's own tab
    row: what TAB_SCRIPT does, done to the tree."""
    named = {layout_tree._name(n): n for n in every(tree)}
    k, *inner = go.split(":")
    page = named[layout_tree._steps_of(named["master"])[int(k)][0]]
    out = [layout_tree._name(page)]
    row = next((n for n in page[5] if layout_tree._name(n) in ("tabs", "setup_tabs", out[0] + "_tabs")), None)
    if row is not None:
        assert layout_tree._prop(page, "tag") in (None, "")          # else its row never asks
        out.append(layout_tree._steps_of(row)[int(inner[1]) if inner else step or 0][0])
    return out


def under(tree, wid_nodes, group):
    """Which of a widget's nodes are in the group named `group`."""
    inside = {id(n) for n in every(next(n for n in every(tree) if layout_tree._name(n) == group))}
    return [n for n in wid_nodes if id(n) in inside]


HUE, SPIN = "/lumensynth/tint/hue_shift", "/lumensynth/rings/spin"


def add(address, page=OWN, at=(200, 200), **more):
    return {"do": "add", "page": page, "bind": {"address": address}, "at": list(at), **more}


def by_address(page, address):
    return next(w for w, _ in controller_layout.placed(page) if (w.get("bind") or {}).get("address") == address)


# --- a page of the user's own

def test_a_new_page_is_named_ordered_and_deleted_and_every_other_page_stays_generated(made_up):  # noqa: F811
    section, did = run(made_up, {"do": "new_page", "menu": "inputs"})
    page = page_of(made_up, section)
    assert did == "New page Page" and page["title"] == "Page" and page["menu"] == "inputs" and page["widgets"] == []
    assert [p["ownership"] for p in section["pages"]] == ["generated"] * (len(section["pages"]) - 1) + ["edited"]
    tree, _, notes = serve(made_up, section)
    assert notes == [] and ("Page", bar(tree)["inputs"][-1][1]) == bar(tree)["inputs"][-1]
    assert shown_by(tree, bar(tree)["inputs"][-1][1]) == ["own_1"]
    section, did = run(made_up, {"do": "page", "page": OWN, "key": "title", "value": "  My  page "}, section=section)
    assert did == "Rename page Page My page"
    section, _ = run(made_up, {"do": "new_page", "menu": "inputs"}, {"do": "order", "page": "own:2", "by": -1}, section=section)
    assert [t for t, _ in bar(serve(made_up, section)[0])["inputs"]][-2:] == ["Page", "My page"]
    section, did = run(made_up, {"do": "delete_page", "page": OWN}, section=section)
    assert did == "Delete page My page" and "My page" not in str(bar(serve(made_up, section)[0]))
    assert controller_layout.check(json.loads(json.dumps(section))) == section                      # as a patch file holds it


def test_a_control_on_an_empty_page_plays_and_the_page_asks_for_its_values(made_up):  # noqa: F811
    section, _ = run(made_up, {"do": "new_page", "menu": "setup"}, add(HUE), add(SPIN, at=(400, 200)),
                     {"do": "add", "page": OWN, "whole": "tint", "at": [600, 100]})
    tree, nodes, notes = serve(made_up, section)
    page = page_of(made_up, section)
    fader = by_address(page, HUE)
    assert notes == [] and all(nodes[w["id"]] for w, _ in controller_layout.placed(page))
    control = nodes[fader["id"]][0]
    assert HUE + "/norm" in sends(control) and HUE + "/norm" in hears(control)
    group = next(n for n in tree[5] if layout_tree._name(n) == "own_1")
    assert set(layout_tree._prop(group, "tag").split()) == {"tint", "rings", "saved_colour"} and not layout_tree._prop(group, "visible")
    assert layout_tree._frame(control) == fader["frame"]


def test_what_cant_be_done_to_a_page_says_why(made_up):  # noqa: F811
    first = made_up.fresh["pages"][0]["id"]
    section, _ = run(made_up, {"do": "new_page", "menu": "inputs"})
    for op, why in [({"do": "new_page", "menu": "perform"}, "goes in one of the menus"),
                    ({"do": "delete_page", "page": first}, "only a page of your own"),
                    ({"do": "page", "page": first, "key": "menu", "value": "setup"}, "in no menu"),
                    ({"do": "page", "page": OWN, "key": "title", "value": " "}, "1 to 40 characters"),
                    ({"do": "page", "page": OWN, "key": "menu", "value": "perform"}, "one of the menus"),
                    ({"do": "page", "page": OWN, "key": "colour", "value": {"role": "tab"}}, "no tab's to take"),
                    ({"do": "page", "page": OWN, "key": "size", "value": 3}, "no 'size'"),
                    ({"do": "order", "page": OWN, "by": 2}, "one place"),
                    ({"do": "delete_tab", "page": OWN, "tab": "tab:1"}, "no tab"),
                    ({"do": "regenerate", "page": OWN, "tab": None}, "nothing generates"),
                    ({"do": "delete_page", "page": "own:9"}, "no page")]:
        with pytest.raises(Error, match=why):
            run(made_up, op, section=section)


# --- what the bar shows a page of the generator's by

def test_a_generated_pages_title_menu_and_colour_are_kept_and_the_rest_of_it_follows_the_patch(instrument):  # noqa: F811
    theirs = next(p for p in instrument.fresh["pages"] if p["menu"] == "setup" and not p.get("tabs"))
    green = {"rgb": "#22cc44"}
    section, _ = run(instrument, {"do": "page", "page": theirs["id"], "key": "title", "value": "Mine"})
    stub = next(p for p in section["pages"] if p["id"] == theirs["id"])
    assert stub["ownership"] == "generated" and stub["set"] == ["title"] and "widgets" not in stub
    section, _ = run(instrument, {"do": "page", "page": theirs["id"], "key": "menu", "value": "inputs"},
                     {"do": "page", "page": theirs["id"], "key": "colour", "value": green}, section=section)
    tree, nodes, notes = serve(instrument, section)
    was = bar(instrument.root)
    now = bar(tree)
    go = next(g for t, g in was["setup"] if t == theirs["title"])
    assert notes == [] and ("Mine", go) in now["inputs"] and go not in [g for _, g in now["setup"]]
    later = copy.deepcopy(instrument.fresh)
    changed = next(p for p in later["pages"] if p["id"] == theirs["id"])
    changed.update(title="Renamed in the patch")
    changed["widgets"] = changed["widgets"][:1]
    page = next(p for p in controller_layout.drawn(section, later)["pages"] if p["id"] == theirs["id"])
    assert page["title"] == "Mine" and page["menu"] == "inputs" and page["colour"] == green and len(page["widgets"]) == 1
    # its controls take the page's colour with it, and give it back
    mine = next(w for w, _ in controller_layout.placed(theirs) if w.get("colour") == theirs["colour"] and w["kind"] == "fader")
    assert layout_tree._same(layout_tree._prop(nodes[mine["id"]][0], "color"), (0x22 / 255, 0xcc / 255, 0x44 / 255))
    section, _ = run(instrument, *({"do": "page", "page": theirs["id"], "key": k, "value": None} for k in ("title", "menu", "colour")), section=section)
    assert section is None


def test_the_users_order_is_kept_and_a_page_the_generator_adds_comes_last(instrument):  # noqa: F811
    setup = [p for p in instrument.fresh["pages"] if p["menu"] == "setup"]
    section, did = run(instrument, {"do": "order", "page": setup[1]["id"], "by": -1})
    assert did.endswith("earlier") and section["ordered"]
    texts = [t for t, _ in bar(serve(instrument, section)[0])["setup"]]
    assert texts[:2] == [setup[1]["title"], setup[0]["title"]]
    with pytest.raises(Error, match="first of its menu"):
        run(instrument, {"do": "order", "page": setup[1]["id"], "by": -1}, section=section)
    later = copy.deepcopy(instrument.fresh)
    later["pages"].insert(1, {**copy.deepcopy(setup[0]), "id": "setup:new", "source": "setup:new", "widgets": []})
    assert controller_layout.drawn(section, later)["pages"][-1]["id"] == "setup:new"


# --- a page copied

def alike(a, b):
    """Whether two nodes are one control: their messages, their script and their values."""
    return layout_tree._messages(a) == layout_tree._messages(b) and layout_tree._prop(a, "script") == layout_tree._prop(b, "script")


@pytest.mark.parametrize("which", ["perform", "nest:", "routing:", "setup:"])
def test_a_copied_page_plays_what_its_original_does_and_is_edited_apart_from_it(instrument, which):  # noqa: F811
    theirs = next(p for p in instrument.fresh["pages"] if p["id"].startswith(which))
    section, did = run(instrument, {"do": "copy_page", "page": theirs["id"]})
    assert did == f"Copy page {theirs['title']}"
    page = page_of(instrument, section)
    assert page["title"] == f"{theirs['title']} copy" and page["copy_of"] == theirs["source"] and "source" not in page
    tree, nodes, notes = serve(instrument, section)
    assert notes == []
    for (mine, frame), (other, at) in zip(controller_layout.placed(page), controller_layout.placed(theirs), strict=True):
        assert frame == at and len(nodes[mine["id"]]) == len(nodes[other["id"]]), mine["id"]
        assert all(alike(a, b) for a, b in zip(nodes[mine["id"]], nodes[other["id"]])), mine["id"]
        assert not {n[0] for n in nodes[mine["id"]]} & {n[0] for n in nodes[other["id"]]}
    tiles = bar(tree)[page["menu"]]
    of = next(p for p in instrument.fresh["pages"] if p["id"] == theirs["id"])
    per_tab = bool(of.get("tabs")) and not any(w["kind"] == "tab_row" for w in of["widgets"])
    assert len([t for t, _ in tiles if t.startswith(page["title"])]) == (len(of["tabs"]) if per_tab else 1)
    group = shown_by(tree, tiles[-1][1])
    assert group[0] == "own_1" and (len(group) == 2) == (which == "perform")
    # the copy edited: the original is as it was
    wid, (x, y, w, h) = next((v["id"], f) for v, f in controller_layout.placed(page) if v["kind"] not in ("label", "tab_row", "container"))
    section, _ = run(instrument, {"do": "move", "page": OWN, "id": wid, "frame": [x + 16, y + 8, w, h]}, section=section)
    tree, nodes, notes = serve(instrument, section)
    _, before, _ = serve(instrument, None)
    other = theirs["id"] + wid[len(OWN):]
    assert notes == [] and layout_tree._frame(nodes[other][0]) == layout_tree._frame(before[other][0]) != layout_tree._frame(nodes[wid][0])


def test_a_copy_of_an_edited_page_and_of_a_copy_have_what_those_show(instrument):  # noqa: F811
    theirs = next(p for p in instrument.fresh["pages"] if p["id"].startswith("setup:") and any(w["kind"] == "fader" for w, _ in controller_layout.placed(p)))
    fader, (x, y, w, h) = next((v, f) for v, f in controller_layout.placed(theirs) if v["kind"] == "fader")
    address = next(a for a, e in instrument.offered.items() if e["type"] == "float" and a != fader["bind"]["address"])
    section, _ = run(instrument, {"do": "move", "page": theirs["id"], "id": fader["id"], "frame": [x + 24, y, w, h]}, add(address, page=theirs["id"]),
                     {"do": "copy_page", "page": theirs["id"]}, {"do": "copy_page", "page": OWN})
    first, second = page_of(instrument, section), page_of(instrument, section, "own:2")
    tree, nodes, notes = serve(instrument, section)
    assert notes == [] and second["title"].endswith("copy copy")
    for page in (first, second):
        wid = page["id"] + fader["id"][len(theirs["id"]):]
        assert layout_tree._frame(nodes[wid][0])[0] == layout_tree._frame(nodes[fader["id"]][0])[0]
        assert nodes[by_address(page, address)["id"]]


# --- tabs

def test_tabs_on_a_page_of_the_users_own_show_their_own_widgets_and_share_the_rest(made_up):  # noqa: F811
    section, did = run(made_up, {"do": "new_page", "menu": "inputs"}, add(HUE), {"do": "new_tab", "page": OWN})
    page = page_of(made_up, section)
    assert did == "New tab Tab 2 on Page" and [t["label"] for t in page["tabs"]] == ["Tab 1", "Tab 2"]
    row = next(w for w in page["widgets"] if w["kind"] == "tab_row")
    first, second = (t["id"] for t in page["tabs"])
    assert by_address(page, HUE)["tabs"] == [first] and row["settings"]["tabs"] == [first, second]
    section, _ = run(made_up, add(SPIN, only=second), {"do": "tab", "page": OWN, "tab": second, "key": "label", "value": "Rings"},
                     {"do": "tab", "page": OWN, "tab": second, "key": "colour", "value": {"rgb": "#ff0000"}}, section=section)
    page = page_of(made_up, section)
    tree, nodes, notes = serve(made_up, section)
    go = bar(tree)["inputs"][-1][1]
    one, two = shown_by(tree, go, 0)[-1], shown_by(tree, go, 1)[-1]
    hue, spin = nodes[by_address(page, HUE)["id"]], nodes[by_address(page, SPIN)["id"]]
    assert notes == [] and under(tree, hue, one) and not under(tree, hue, two) and under(tree, spin, two) and not under(tree, spin, one)
    texts = [layout_tree._label_text(n) for n in nodes[row["id"]] if layout_tree._TYPES[n[1]] == "LABEL"]
    assert texts == ["Tab 1", "Rings"] and layout_tree._same(layout_tree._prop(spin[0], "color"), (1, 0, 0))
    # shown on both: one control for them all; on the second alone: there
    section, did = run(made_up, {"do": "tabs", "page": OWN, "id": by_address(page, HUE)["id"], "tabs": [first, second]}, section=section)
    assert did == "Show Hue shift on every tab" and "tabs" not in by_address(page_of(made_up, section), HUE)
    tree, nodes, notes = serve(made_up, section)
    hue = nodes[by_address(page, HUE)["id"]]
    assert notes == [] and under(tree, hue, "own_1") and not under(tree, hue, one) and not under(tree, hue, two)
    groups = {layout_tree._name(n): n for n in every(tree)}
    assert layout_tree._prop(groups[one], "tag") == "tint" and set(layout_tree._prop(groups[two], "tag").split()) == {"rings", "tint"}
    section, _ = run(made_up, {"do": "tabs", "page": OWN, "id": by_address(page, HUE)["id"], "tabs": [second]}, section=section)
    # the second deleted takes what it alone shows, and the page has no tabs again
    section, did = run(made_up, {"do": "delete_tab", "page": OWN, "tab": second}, section=section)
    page = page_of(made_up, section)
    assert did == "Delete tab Rings of Page" and page["widgets"] == [] and "tabs" not in page


def test_a_tab_added_to_perform_has_a_step_and_a_group_and_the_strip_shows_on_it(instrument):  # noqa: F811
    perform = instrument.fresh["pages"][0]
    section, _ = run(instrument, {"do": "new_tab", "page": "perform"})
    page = page_of(instrument, section, "perform")
    tab = page["tabs"][-1]["id"]
    assert len(page["tabs"]) == len(perform["tabs"]) + 1 and page["ownership"] == "generated"
    assert [t["id"] for t in page["tabs"] if t.get("ownership") == "edited"] == [tab]
    address = next(a for a, e in instrument.offered.items() if e["type"] == "float")
    section, _ = run(instrument, add(address, page="perform", only=tab), section=section)
    tree, nodes, notes = serve(instrument, section)
    page = page_of(instrument, section, "perform")
    made = next(w for w in page["widgets"] if w["id"].startswith("added/"))
    group = shown_by(tree, bar(tree)["perform"][0][1], len(page["tabs"]) - 1)[-1]
    assert notes == [] and under(tree, nodes[made["id"]], group) and layout_tree._prop(next(n for n in every(tree) if layout_tree._name(n) == group), "tag") == address.split("/")[2]
    # every other tab, and its controls, as they were
    _, before, _ = serve(instrument, None)
    for w, _ in controller_layout.placed(perform):
        if w["kind"] != "tab_row":
            assert [n[0] for n in nodes[w["id"]]] == [n[0] for n in before[w["id"]]]
    with pytest.raises(Error, match="only a tab of your own"):
        run(instrument, {"do": "delete_tab", "page": "perform", "tab": page["tabs"][0]["id"]}, section=section)
    assert run(instrument, {"do": "delete_tab", "page": "perform", "tab": tab}, section=section)[0] is None


def test_a_control_of_a_side_is_shown_on_chosen_tabs_and_plays_there(instrument):  # noqa: F811
    section, _ = run(instrument, {"do": "new_tab", "page": "perform"})
    page = page_of(instrument, section, "perform")
    shown, scopes = controller_layout.showing(page), controller_layout.scopes(page)
    side = next(w for w in page["widgets"] if w["kind"] == "container" and len(shown[w["id"]]) == 4)
    fader = next(w for w in page["widgets"] if scopes[w["id"]] == [None] and w["kind"] == "fader")
    mine, other = page["tabs"][-1]["id"], shown[side["id"]][1]
    for w, tabs in ((side, [shown[side["id"]][0], mine]), (fader, [mine, other]), (side, [other])):
        after, _ = run(instrument, {"do": "tabs", "page": "perform", "id": w["id"], "tabs": tabs}, section=section)
        now = page_of(instrument, after, "perform")
        new = next(v for v in now["widgets"] if v["id"] == w["id"] or v["id"].startswith("added/"))
        assert controller_layout.showing(now)[new["id"]] == [t["id"] for t in page["tabs"] if t["id"] in tabs]
        assert not [v for v in now["widgets"] if v["id"].rstrip("~") == w["id"] and v is not new]
        tree, nodes, notes = serve(instrument, after)
        assert notes == []
        go = bar(tree)["perform"][0][1]
        for k, t in enumerate(now["tabs"]):
            group = shown_by(tree, go, k)[-1]
            for v, _ in controller_layout.placed({"widgets": [new]}):
                assert bool(under(tree, nodes[v["id"]], group)) == (t["id"] in tabs), (v["id"], t["id"])


def test_a_page_of_the_generators_given_tabs_has_all_it_showed_on_the_first(instrument):  # noqa: F811
    theirs = next(p for p in instrument.fresh["pages"] if p["menu"] == "setup" and not p.get("tabs"))
    section, _ = run(instrument, {"do": "new_tab", "page": theirs["id"]})
    page = page_of(instrument, section, theirs["id"])
    tree, nodes, notes = serve(instrument, section)
    assert notes == []
    named = {layout_tree._name(n): n for n in every(tree)}
    row = next(w for w in page["widgets"] if w["kind"] == "tab_row")
    one, two = (named[s[0]] for s in layout_tree._steps_of(nodes[row["id"]][0]))
    _, before, _ = serve(instrument, None)
    for w, _ in controller_layout.placed(theirs):
        assert under(tree, nodes[w["id"]], layout_tree._name(one)), w["id"]
        assert layout_tree._messages(nodes[w["id"]][0]) == layout_tree._messages(before[w["id"]][0])
    assert two[5] == []
    assert run(instrument, {"do": "regenerate", "page": theirs["id"], "tab": None}, section=section)[0] is None


def overlaps(doc, page):
    return [w["text"] for w in controller_layout.warnings(doc) if w["page"] == page and w["rule"] == 4]


def test_a_new_tab_row_has_what_the_page_showed_move_clear_of_it(instrument, made_up):  # noqa: F811
    section, _ = run(made_up, {"do": "new_page", "menu": "inputs"}, add(HUE, at=(100, 60)), add(SPIN, at=(300, 300)))
    before = {w["id"]: w["frame"] for w in page_of(made_up, section)["widgets"]}
    section, _ = run(made_up, {"do": "new_tab", "page": OWN}, section=section)
    page = page_of(made_up, section)
    row = next(w for w in page["widgets"] if w["kind"] == "tab_row")["frame"]
    downs = {w["frame"][1] - before[w["id"]][1] for w in page["widgets"] if w["id"] in before}
    assert len(downs) == 1 and downs.pop() > 0 and overlaps(drawn(made_up, section), OWN) == []        # all as far, none resized
    assert all(w["frame"][2:] == before[w["id"]][2:] and w["frame"][1] >= row[1] + row[3] for w in page["widgets"] if w["id"] in before)
    # low enough: left alone
    section, _ = run(made_up, {"do": "new_page", "menu": "inputs"}, add(HUE, at=(100, 400)))
    was = page_of(made_up, section)["widgets"][0]["frame"]
    section, _ = run(made_up, {"do": "new_tab", "page": OWN}, section=section)
    assert page_of(made_up, section)["widgets"][0]["frame"] == was
    # a page that is full, the generator's: shrunk to fit, and no page is left with more in the way than it had
    shrunk = 0
    for theirs in [p for p in instrument.fresh["pages"] if not p.get("tabs")]:
        if any(w["kind"] == "xy_router" for w, _ in controller_layout.placed(theirs)):
            continue
        section, _ = run(instrument, {"do": "new_tab", "page": theirs["id"]})
        doc = drawn(instrument, section)
        assert len(overlaps(doc, theirs["id"])) <= len(overlaps(instrument.fresh, theirs["id"])), theirs["id"]
        page = next(p for p in doc["pages"] if p["id"] == theirs["id"])
        high = {w["id"]: f[3] for w, f in controller_layout.placed(theirs)}
        shrunk += any(f[3] < high.get(w["id"], 0) for w, f in controller_layout.placed(page))
        assert serve(instrument, section)[2] == [], theirs["id"]
    assert shrunk


def test_a_nest_tab_is_an_output_so_none_can_be_added_beside_it(instrument):  # noqa: F811
    nest = next(p for p in instrument.fresh["pages"] if p["id"].startswith("nest:"))
    with pytest.raises(Error, match="its Matrix's outputs"):
        run(instrument, {"do": "new_tab", "page": nest["id"]})
    section, _ = run(instrument, {"do": "tab", "page": nest["id"], "tab": nest["tabs"][1]["id"], "key": "label", "value": "Mine"})
    tree, _, notes = serve(instrument, section)
    assert notes == [] and "Mine" in [t for t, _ in bar(tree)[nest["menu"]]]


# --- the file, the patch and the builder's page

def test_the_exported_file_has_the_pages_too(made_up):  # noqa: F811
    section, _ = run(made_up, {"do": "new_page", "menu": "inputs"}, add(HUE), {"do": "new_tab", "page": OWN})
    xml = touchosc_wire.xml(made_up.root)
    data, info = layout_tree.exported(xml, {}, section, None, made_up.maker)
    tree, _, _ = serve(made_up, section)
    assert info["notes"] == [] and data == touchosc_export.packed(touchosc_wire.xml(tree))


def test_a_page_is_one_undo_and_saved_with_the_patch_whatever_the_patch_does_after(running):  # noqa: F811
    host, builder = running
    who = object()
    builder.begin(who)
    state = builder.edit(who, {"do": "new_page", "menu": "inputs"})
    assert state["undo"] == "New page Page" and state["pages"][OWN]["goes"]
    address = next(a for a, e in builder.reading["offered"].items() if e["type"] == "float")
    state = builder.edit(who, add(address))
    held = copy.deepcopy(host.patch()[controller_layout.FIELD])
    gone = next(i for i in host.patch()["instances"] if i["id"] != address.split("/")[2])["id"]
    host.at_next_frame(lambda: host.apply_edits([{"op": "remove_instance", "id": gone}]))
    builder.layout.refresh()
    assert host.patch()[controller_layout.FIELD] == held
    assert next(p for p in builder.state()["doc"]["pages"] if p["id"] == OWN)["widgets"]
    host.at_next_frame(lambda: host.apply_edits([{"op": "undo"}]))
    builder.layout.refresh()
    builder.edit(who, {"do": "undo"})
    builder.edit(who, {"do": "undo"})
    assert controller_layout.FIELD not in host.patch()


def click(b, text, within="#emenu"):
    b.evaluate(f"[...document.querySelectorAll('{within} button')].find(e => e.textContent.startsWith({json.dumps(text)})).click()")


def name(b, field, text):
    b.evaluate(f"(() => {{ const f = document.getElementById('{field}'); f.value = {json.dumps(text)}; f.dispatchEvent(new Event('change')); }})()")


@in_a_browser
def test_the_page_makes_a_page_with_tabs_and_puts_a_control_on_each(served):  # noqa: F811
    host, builder, controller = served
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        pages = "document.getElementById('epages').click()"
        b.evaluate(pages)
        click(b, "New page in Inputs")
        until_true(b, f"{BUILDER}.here.page && {BUILDER}.here.page.id === '{OWN}'", why="the new, empty page is never shown")
        b.evaluate(pages)
        name(b, "epname", "Mine")
        until_true(b, f"{BUILDER}.here.page.title === 'Mine'", why="the page was never renamed")
        click(b, "New tab")
        until_true(b, f"({BUILDER}.here.tab || {{}}).label === 'Tab 2'", why="the new tab is never shown")
        plays = [m["label"] for m in builder.reading["offered"].modules if any(p["type"] == "float" for p in m["params"])][0]
        b.evaluate("document.getElementById('eonly').click()")
        b.evaluate("document.getElementById('eaddb').click()")
        b.evaluate(f"(() => {{ const f = document.getElementById('efind'); f.value = {json.dumps(plays)}; f.dispatchEvent(new Event('input')); }})()")
        b.evaluate("[...document.querySelectorAll('#elist button')].find(e => e.row && e.row.bind && !e.row.pad).click()")
        until_true(b, f"({BUILDER}.selected || '').startsWith('added/')", why="the control never came back selected")
        added = b.evaluate(f"{BUILDER}.selected")
        until_true(b, f"{BUILDER}.items.some(i => i.id === '{added}')", why="the control isn't shown on the new tab")
        # shown on the first tab too, from Edit...
        b.evaluate("document.getElementById('eedit').click()")
        click(b, "Tab 1")
        until_true(b, f"({BUILDER}.state.undo || '').endsWith('on every tab')", why="it was never shown on both tabs")
        section = host.patch()[controller_layout.FIELD]
        mine = next(p for p in section["pages"] if p["id"] == OWN)
        assert mine["title"] == "Mine" and [t["label"] for t in mine["tabs"]] == ["Tab 1", "Tab 2"]
        assert "tabs" not in next(w for w in mine["widgets"] if w["id"] == added)
        # and the bar goes there as to any page
        b.evaluate("document.getElementById('eplay').click()")
        assert b.evaluate("window.__lumen.root.findByName('bar_tab_label', true).values.text") == "Mine"
