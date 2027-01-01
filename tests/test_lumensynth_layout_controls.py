"""What the builder binds, names, colours and sets, and adds (scoobiekw/MagicLumenSynth#833, #834; layout_controls.py,
layout_builder.py): any parameter of the patch on a widget of a kind that plays it, drawn by a control
made for it. On the Performance instrument and on a patch made up here; skips without an OpenGL 3.3
context (the Host that makes a layout)."""
import copy
import json
import os
import re
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import standalone_context  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from lumensynth import layout_controls  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from test_lumensynth_controller_layout import INSTRUMENT  # noqa: E402
from test_lumensynth_controller_layout import no_devices  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402

Error = controller_layout.LayoutDocumentError
SATURATION = "perform/fader/side_a_s1_color/saturation"
SIDES = ["side_a_src1", "side_a_src2", "side_b_src1", "side_b_src2"]
HUE = "/lumensynth/uvc1_color/hue_shift"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def made_rig(ctx, folder):
    """The Performance instrument: its tree (`root`), its document (`fresh`), what it offers
    (`offered`) and what makes its controls (`maker`)."""
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(folder)) as h:
        h.load_patch(bundled.read(INSTRUMENT))
        h.set_time(0.1)
        h.run_frame()
        patch, instances = h.patch(), dict(h.graph.instances)
        root = touchosc_wire.tree(touchosc_export.xml_for_patch(patch, instances)[0])
        return types.SimpleNamespace(root=root, fresh=layout_tree.from_tree(root), maker=layout_controls.Maker(patch, instances),
                                    offered=layout_builder.Offered(layout_controls.catalogue(patch, instances)))


@pytest.fixture(scope="module")
def rig(ctx, tmp_path_factory):
    return made_rig(ctx, tmp_path_factory.mktemp("rig"))


def do(rig, section, **op):
    return layout_builder.edit(section, rig.fresh, {"page": "perform", **op}, rig.offered)


def drawn(rig, section):
    return {w["id"]: (w, frame) for p in controller_layout.drawn(controller_layout.check(section), rig.fresh)["pages"]
            for w, frame in controller_layout.placed(p)}


def serve(rig, section):
    """(the tree served, {widget id: its nodes}, the notes)."""
    tree, reading = copy.deepcopy(rig.root), {}
    notes = layout_tree.arrange(tree, section, None, reading, rig.maker)
    every = {}

    def walk(n):
        assert n[0] not in every, f"two nodes {n[0]}"
        every[n[0]] = n
        for c in n[5]:
            walk(c)
    walk(tree)
    return tree, {wid: [every[i] for i in ids if i in every] for wid, ids in reading["nodes"].items()}, notes


def sends(node):
    return [a for a, send, _ in layout_tree._messages(node) if send]


def hears(node):
    return [("".join(p[2] for p in m[7])) for m in node[4][1] if m[2]]


def of_type(rig, type_, but=()):
    return next(a for a, e in rig.offered.items() if e["type"] == type_ and a not in but)


# --- the catalogue

def test_every_parameter_of_every_module_is_offered_even_one_the_layout_leaves_out(rig):
    assert len(rig.offered) > 1500
    placed = {a for p in rig.fresh["pages"] for w, _ in controller_layout.placed(p) for v in (w.get("bind") or {}).values()
              for a in (v.values() if isinstance(v, dict) else [v])}
    assert set(rig.offered) - placed                                # more than the generator has room for
    labels = [m["label"] for m in rig.offered.modules]
    assert "Side A · S1 color" in labels and "Side B · S1 color" in labels        # its Group tells two alike apart
    pad = next(p for p in rig.offered.pads if p["x"] == "/lumensynth/uvc1_geo/position_x")
    assert pad["kind"] == "xy" and pad["y"] == "/lumensynth/uvc1_geo/position_y"
    assert {p["kind"] for p in rig.offered.pads} == {"xy", "joystick"}


@pytest.mark.parametrize("kind, type_, does", [
    ("fader", "float", True), ("wheel", "float", True), ("zoom_rocker", "float", True), ("fader", "toggle", False),
    ("choice", "choice", True), ("choice", "inputs", True), ("choice", "float", False), ("button", "toggle", True),
    ("button", "trigger", True), ("button", "choice", False), ("fader", "color", False), ("button", None, False), ("label", "text", False)])
def test_a_kind_plays_the_parameters_of_its_type(kind, type_, does):
    assert layout_controls.plays(kind, type_) is does


# --- binding, in the document

def test_a_widget_the_four_sides_share_is_bound_to_one_parameter_on_them_all(rig):
    section, did = do(rig, None, do="bind", id=SATURATION, bind={"address": HUE})
    w, frame = drawn(rig, section)[SATURATION]
    was, there = drawn(rig, rig.fresh)[SATURATION]
    assert w["bind"] == {"address": HUE} and frame == there and did == "Bind Saturation to Hue shift"
    page = next(p for p in section["pages"] if p["id"] == "perform")
    assert {t["id"] for t in page["tabs"] if controller_layout.ownership(page, t["id"]) == controller_layout.EDITED} == set(SIDES)
    assert controller_layout.scopes(page)[SATURATION] == SIDES                   # and shows on no other


def test_a_widget_is_bound_to_a_parameter_for_each_of_its_tabs(rig):
    addresses = {t: f"/lumensynth/{i}/contrast" for t, i in zip(SIDES, ("side_a_s1_color", "side_a_s2_color", "side_b_s1_color", "side_b_s2_color"))}
    section, _ = do(rig, None, do="bind", id=SATURATION, bind={"address": addresses})
    assert drawn(rig, section)[SATURATION][0]["bind"]["address"] == addresses
    with pytest.raises(Error, match="names tabs of its page"):
        do(rig, None, do="bind", id=SATURATION, bind={"address": {"nowhere": HUE}})


def test_what_a_kind_cant_play_is_refused_and_says_why(rig):
    for bind, why in (({"address": of_type(rig, "toggle")}, "is a switch: a fader plays a number"),
                      ({"address": of_type(rig, "choice")}, "is a choice: a fader plays a number"),
                      ({"address": of_type(rig, "color")}, "is a color: a fader plays a number"),
                      ({"address": "/lumensynth/nobody/hue"}, "nothing in the patch is at '/lumensynth/nobody/hue'"),
                      ({"x": HUE}, "a fader is bound by its address"), ("hue", "a fader is bound by its address"),
                      ({"address": ["a"]}, "nothing in the patch"), (None, "a fader is bound by its address"),
                      (drawn(rig, rig.fresh)[SATURATION][0]["bind"], "plays that already")):
        with pytest.raises(Error, match=why.replace("(", r"\(")):
            do(rig, None, do="bind", id=SATURATION, bind=bind)
    nest = next(p for p in rig.fresh["pages"] if p["title"] == "Source panel")
    mark = next(w for w in nest["widgets"] if w["kind"] == "mark_fader")
    with pytest.raises(Error, match="routing"):
        do(rig, None, page=nest["id"], do="bind", id=mark["id"], bind={"address": HUE})


def made_up(*widgets, tabs=("one", "two", "three")):
    """A document of one page with tabs, and what a patch made up for it offers."""
    page = {"id": "p", "title": "P", "menu": "inputs", "ownership": "generated", "source": "p", "widgets": list(widgets),
            "tabs": [{"id": t, "label": t} for t in tabs]}
    modules = [{"id": "m", "label": "M", "pads": [], "params": [
        {"address": "/lumensynth/m/size", "name": "Size", "type": "float"},
        {"address": "/lumensynth/m/look", "name": "Look", "type": "choice", "choices": list("abcdefg")},
        {"address": "/lumensynth/m/two", "name": "Two", "type": "choice", "choices": ["x", "y"]},
        {"address": "/lumensynth/m/on", "name": "On", "type": "toggle"},
        {"address": "/lumensynth/m/go", "name": "Go", "type": "trigger"}]}]
    return controller_layout.check({**controller_layout.empty(), "pages": [page]}), layout_builder.Offered(modules)


def test_a_rebound_widgets_settings_are_the_new_parameters():
    """A choice's steps and a button's way of being pressed come with the parameter; its label was
    the old one's, and its place and colour are its own."""
    fresh, offered = made_up(
        {"id": "c", "kind": "choice", "frame": [0, 0, 400, 80], "bind": {"address": "/lumensynth/m/look"}, "label": "Look", "colour": {"role": "master"},
         "settings": {"labels": "names", "choices": list("abcdefg"), "columns": 4}},
        {"id": "b", "kind": "button", "frame": [0, 100, 60, 44], "bind": {"address": "/lumensynth/m/on"}, "settings": {"mode": "toggle", "role": "bypass"}},
        {"id": "r", "kind": "zoom_rocker", "frame": [0, 200, 60, 90], "bind": {"address": {"two": "/lumensynth/m/gone"}}, "settings": {"step": 0.1, "repeat": 0}})

    def bind(wid, address):
        section, _ = layout_builder.edit(None, fresh, {"do": "bind", "page": "p", "id": wid, "bind": {"address": address}}, offered)
        return next(w for w in section["pages"][0]["widgets"] if w["id"] == wid)
    two = bind("c", "/lumensynth/m/two")
    assert two["settings"] == {"labels": "names", "choices": ["x", "y"]} and "label" not in two and two["colour"] == {"role": "master"}
    with pytest.raises(Error, match="plays nothing that can be changed|stays|plays a switch"):
        bind("b", "/lumensynth/m/size")
    assert bind("r", "/lumensynth/m/size") == {"id": "r", "kind": "zoom_rocker", "frame": [0, 200, 60, 90], "tabs": ["two"],
                                               "bind": {"address": "/lumensynth/m/size"}, "settings": {"step": 0.1, "repeat": 0}}
    assert bind("b", "/lumensynth/m/go")["settings"] == {"mode": "momentary"}


# --- a label, a colour, a setting

def test_a_label_a_colour_and_a_setting_are_changed_each_in_one_named_step(rig):
    section, did = do(rig, None, do="label", id=SATURATION, label="  Drive ")
    assert did == "Rename Saturation Drive"
    section, did = do(rig, section, do="colour", id=SATURATION, colour={"rgb": "#ff8800"})
    assert did == "Color Drive"
    section, did = do(rig, section, do="set", id=SATURATION, key="double_tap", value=None)
    assert did == "Set Drive: Double tap, Off"
    section, did = do(rig, section, do="set", id=SATURATION, key="spring", value=True)
    w = drawn(rig, section)[SATURATION][0]
    assert did == "Set Drive: Let go, Springs back"
    assert (w["label"], w["colour"], w["settings"]) == ("Drive", {"rgb": "#ff8800"}, {"spring": True})
    section, did = do(rig, section, do="label", id=SATURATION, label="")
    assert did == "Unname Drive" and "label" not in drawn(rig, section)[SATURATION][0]


def test_what_isnt_offered_of_a_widget_is_refused(rig):
    bypass = next(w for w, _ in drawn(rig, rig.fresh).values() if (w.get("settings") or {}).get("role") == "bypass" and "off" not in w["settings"])
    card = next(w for w in rig.fresh["pages"][0]["widgets"] if w["kind"] == controller_layout.CONTAINER)
    for op, why in (({"do": "set", "key": "sensitivity", "value": 1}, "has no setting 'sensitivity'"),
                    ({"do": "set", "key": "double_tap", "value": "often"}, "Double tap is one of Off, Resets it"),
                    ({"do": "set", "key": "double_tap", "value": "reset"}, "is set so already"),
                    ({"do": "set", "key": "spring", "value": 1}, "Let go is one of"),
                    ({"do": "label", "label": 5}, "a label is a text"), ({"do": "label", "label": "x" * 99}, "at most 60"),
                    ({"do": "label", "id": bypass["id"], "label": "Off"}, "name can't be changed"),
                    ({"do": "label", "id": card["id"], "label": "Mine"}, "a heading on it"),
                    ({"do": "colour", "colour": {"role": "tab"}}, "is that color already"),
                    ({"do": "colour", "colour": {"role": "mauve"}}, "must have a role"), ({"do": "colour"}, "must have a role")):
        with pytest.raises(Error, match=why):
            do(rig, None, **{"id": SATURATION, **op})


# --- drawn by both controllers

def test_a_rebound_fader_plays_and_hears_its_new_parameter_on_every_tab_in_the_tabs_colour(rig):
    section, _ = do(rig, None, do="bind", id=SATURATION, bind={"address": HUE})
    tree, nodes, notes = serve(rig, section)
    fader, name = nodes[SATURATION]
    assert notes == [] and sends(fader) == [HUE + "/norm"] * 4 and HUE + "/norm" in hears(fader)
    assert layout_tree._words(fader)[0] == "1111" and touchosc_export.COLOUR_SCRIPT not in layout_tree._prop(fader, "script")
    assert layout_tree._label_text(name) == rig.offered[HUE]["name"] and layout_tree._name(name) == layout_tree._name(fader) + "_name"
    again = {w["id"]: w for p in layout_tree.from_tree(tree)["pages"] for w, _ in controller_layout.placed(p)}
    assert "/saturation" not in " ".join(a for n in nodes[SATURATION] for a in hears(n) + sends(n))
    assert [w["bind"] for w in again.values() if "/uvc1_color/hue_shift" in w["id"] and w["id"].startswith("perform/fader")]
    page = next(n for n in tree[5][0][5] if any(c is fader for c in n[5]))
    assert all("uvc1_color" in part.split() for part in layout_tree._prop(page, "tag").split("|"))      # a tab picked asks for its value


def plays(nodes):
    """The addresses the nodes of a widget play, or its control's tag names; a colour's button's, those of the pad in its panel."""
    inside = [c for n in nodes if layout_tree._name(n).endswith(touchosc_export.PICKS) for c in n[5]]
    return " ".join([*(a for n in [*nodes, *inside] for a in hears(n) + sends(n)), layout_tree._prop(nodes[0], "tag") or ""])


def test_every_kind_is_served_bound_to_every_type_it_plays(rig):
    """A widget of each kind the generator made, on Perform and elsewhere, bound to a parameter of
    each type its kind plays."""
    widgets = {}
    for p in rig.fresh["pages"]:
        for w, _ in controller_layout.placed(p):
            if "bind" in layout_builder.can(w, rig.offered):
                widgets.setdefault((w["kind"], bool(p.get("tabs"))), (p["id"], w))
    assert {k for k, _ in widgets} >= {"fader", "xy", "choice", "button", "joystick"}
    tried = 0
    for (kind, _), (page, w) in widgets.items():
        pads = [p for p in rig.offered.pads if p["kind"] == kind and p["x"] not in str(w["bind"])][:1]
        binds = ([{"x": p["x"], "y": p["y"]} for p in pads] if kind in layout_controls.PADS else
                 [{"address": of_type(rig, t, str(w["bind"]))} for t in ("float", "choice", "inputs", "toggle", "trigger", "color", "text") if layout_controls.plays(kind, t)])
        for bind in binds:
            section, _ = do(rig, None, page=page, do="bind", id=w["id"], bind=bind)
            _, nodes, notes = serve(rig, section)
            played = plays(nodes[w["id"]])
            assert notes == [] and all(a in played for a in bind.values()), (kind, bind)
            tried += 1
    assert tried >= 10


def test_a_widget_bound_to_what_the_patch_no_longer_has_is_a_grey_box_that_plays_nothing(rig):
    section, _ = do(rig, None, do="bind", id=SATURATION, bind={"address": HUE})
    text = json.dumps(section).replace("uvc1_color/hue_shift", "uvc1_color/gone")
    _, nodes, notes = serve(rig, json.loads(text))
    box, *lines = nodes[SATURATION]
    assert notes == [] and layout_tree._TYPES[box[1]] == "BOX" and "".join(map(layout_tree._label_text, lines)) == "uvc1_color/gone"
    assert not hears(box) and not sends(box)


def test_a_copy_of_any_grid_is_as_large_as_the_grid(as_buttons, ctx, tmp_path):
    rig = made_rig(ctx, tmp_path)
    page = rig.fresh["pages"][0]
    grids = [(w, f) for w, f in controller_layout.placed(page) if w["kind"] == "choice" and (w.get("settings") or {}).get("columns", 1) > 1]
    assert grids
    for w, (_, _, width, height) in grids:
        section, _ = do(rig, None, do="copy", id=w["id"])
        copied = next(i for i in {v["id"] for v, _ in controller_layout.placed(controller_layout.drawn(section, rig.fresh)["pages"][0])} if i.startswith("added/"))
        _, nodes, notes = serve(rig, section)
        lines = [layout_tree._rect(n) for n in nodes[copied] if layout_tree._TYPES[n[1]] == "RADIO"]
        groups = max(1, len(nodes[copied]) // len(nodes[w["id"]]))
        _, _, w1, h1 = layout_tree._union(lines[:len(lines) // groups])
        assert notes == [] and len(lines) > 1 and abs(w1 - width) <= 2 and abs(h1 - height) <= 2, (w["id"], [w1, h1], [width, height])


def test_a_label_and_a_colour_are_served_and_the_tab_picked_leaves_them(rig):
    section, _ = do(rig, None, do="label", id=SATURATION, label="Drive")
    section, _ = do(rig, section, do="colour", id=SATURATION, colour={"rgb": "#ff8800"})
    _, nodes, notes = serve(rig, section)
    control = nodes[SATURATION][0]
    was = serve(rig, None)[1][SATURATION]
    assert notes == [] and control[0] == was[0][0] and control[4] == was[0][4]              # the control it was
    assert [round(v, 2) for v in layout_tree._prop(control, "color")[:3]] == [1, 0.53, 0]
    assert layout_tree._prop(control, "script") == layout_tree._prop(was[0], "script") + touchosc_export.COLOUR_SCRIPT
    assert [layout_tree._label_text(n) for n in nodes[SATURATION] if layout_tree._TYPES[n[1]] == "LABEL"] == ["Drive"]
    section, _ = do(rig, section, do="kind", id=SATURATION, kind="wheel")                   # and a wheel made of it is that colour
    _, nodes, notes = serve(rig, section)
    assert notes == [] and all([round(v, 2) for v in layout_tree._prop(n, "color")[:3]] == [1, 0.53, 0]
                               and touchosc_export.COLOUR_SCRIPT in layout_tree._prop(n, "script")
                               for n in nodes[SATURATION] if layout_tree._TYPES[n[1]] == "FADER")


def test_a_cards_colour_keeps_how_opaque_it_is_and_a_headings_text_is_its_own(rig):
    card = next(w for w in rig.fresh["pages"][0]["widgets"] if w["kind"] == controller_layout.CONTAINER and any(c["kind"] == "label" for c in w["widgets"]))
    heading = next(c for c in card["widgets"] if c["kind"] == "label")
    section, _ = do(rig, None, do="colour", id=card["id"], colour={"role": "layer", "index": 4})
    section, did = do(rig, section, do="label", id=heading["id"], label="Mine")
    _, nodes, notes = serve(rig, section)
    was = serve(rig, None)[1][card["id"]]
    assert notes == [] and did.startswith("Rename ") and layout_tree._label_text(nodes[heading["id"]][0]) == "Mine"
    assert not hears(nodes[heading["id"]][0])
    for now, before in zip(nodes[card["id"]][:2], was[:2]):
        assert layout_tree._prop(now, "color") == [0, 0, 1, layout_tree._prop(before, "color")[3]]


def test_a_held_button_an_on_while_pressed_switch_and_a_sprung_fader_are_served(rig):
    page, switch = next((p["id"], w) for p in rig.fresh["pages"] for w, _ in controller_layout.placed(p)
                        if w["kind"] == "button" and "mode" in layout_builder.can(w, rig.offered))
    first = lambda section, wid: serve(rig, section)[1][wid][0]     # noqa: E731
    section, _ = do(rig, None, page=page, do="set", id=switch["id"], key="mode", value="momentary")
    assert layout_tree._prop(first(section, switch["id"]), "buttonType") == 0 and sends(first(section, switch["id"]))
    section, _ = do(rig, None, page=page, do="set", id=switch["id"], key="hold", value=0.6)
    held = first(section, switch["id"])
    assert touchosc_export.HOLD_SCRIPT in layout_tree._prop(held, "script") and "hold:0.6:toggle:" in layout_tree._prop(held, "tag")
    assert not sends(held) and hears(held)
    section, _ = do(rig, None, do="set", id=SATURATION, key="spring", value=True)
    sprung = first(section, SATURATION)
    assert touchosc_export.SPRING_SCRIPT in layout_tree._prop(sprung, "script")
    assert "spring:/lumensynth/side_a_s1_color/saturation/reset|" in layout_tree._prop(sprung, "tag")
    section, _ = do(rig, None, do="set", id=SATURATION, key="double_tap", value=None)
    assert touchosc_export.DOUBLE_TAP_SCRIPT not in layout_tree._prop(first(section, SATURATION), "script")


# --- what follows the tabs

def test_what_follows_a_pages_tabs_is_offered_with_each_tabs_own_module(rig):
    perform = rig.fresh["pages"][0]
    found = {f["label"]: f for f in layout_builder.follows(perform, rig.offered)}
    assert found["Color"]["tabs"] == SIDES
    contrast = next(p for p in found["Color"]["params"] if p["name"] == "Contrast")        # the generator placed none
    assert contrast["bind"]["address"] == {t: f"/lumensynth/{t[:6]}_s{t[-1]}_color/contrast" for t in SIDES}
    assert found["Geometry"]["pads"][0]["bind"]["x"][SIDES[3]] == "/lumensynth/side_b_s2_geo/position_x"
    section, _ = do(rig, None, do="bind", id=SATURATION, bind=contrast["bind"])
    _, nodes, notes = serve(rig, section)
    assert notes == [] and [a.split("/")[2] for a in sends(nodes[SATURATION][0])] == [f"{t[:6]}_s{t[-1]}_color" for t in SIDES]


def test_made_up_modules_follow_the_tabs_their_widgets_play_and_only_what_they_have_alike():
    """Two widgets that agree on a tab are one set of modules; a parameter one of them lacks, or has of
    another type, is bound for the others alone."""
    params = {"m1": [("a", "float"), ("b", "float"), ("c", "toggle")], "m2": [("a", "float"), ("b", "toggle"), ("c", "toggle")], "m3": [("a", "float")]}
    offered = layout_builder.Offered([{"id": i, "label": f"Set {i[1]} thing", "pads": [], "params": [
        {"address": f"/lumensynth/{i}/{p}", "name": p.upper(), "type": t} for p, t in ps]} for i, ps in params.items()])

    def fader(wid, **bind):
        return {"id": wid, "kind": "fader", "frame": [0, 0, 40, 200], "bind": {"address": {t: f"/lumensynth/{i}/a" for t, i in bind.items()}}}
    page = {"id": "p", "tabs": [{"id": t, "label": t} for t in ("x", "y", "z")], "widgets": [fader("1", x="m1", y="m2"), fader("2", y="m2", z="m3")]}
    (only,) = layout_builder.follows(page, offered)
    assert (only["label"], only["tabs"]) == ("Thing", ["x", "y", "z"])
    assert {p["name"]: list(p["bind"]["address"]) for p in only["params"]} == {"A": ["x", "y", "z"], "B": ["x"], "C": ["x", "y"]}


# --- a control of any parameter, added (#834)

def added(rig, section, page="perform"):
    """[(the widget, its frame)] of what the builder added to `page`."""
    found = next(p for p in controller_layout.drawn(controller_layout.check(section), rig.fresh)["pages"] if p["id"] == page)
    return [(w, frame) for w, frame in controller_layout.placed(found) if w["id"].startswith(layout_builder.ADDED)]


@pytest.mark.parametrize("count", [2, 3, 4, 9])
def test_a_choice_of_more_than_three_is_added_as_a_dropdown_and_fewer_as_a_row(count):
    """The maintainer: three choices or fewer are plain buttons, four or more a dropdown; either way
    Kind changes it."""
    choices = [f"c{i}" for i in range(count)]
    offered = layout_builder.Offered([{"id": "m1", "label": "Made up", "pads": [], "params": [
        {"address": "/lumensynth/m1/pick", "name": "Pick", "type": "choice", "choices": choices}]}])
    page = {"id": "p", "title": "P", "menu": "setup", "ownership": "generated", "source": "p", "widgets": []}
    fresh = {"version": controller_layout.VERSION, "canvas": list(controller_layout.CANVAS), "grid": controller_layout.GRID,
             "pages": [page], "unplaced": []}
    section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": "p", "bind": {"address": "/lumensynth/m1/pick"}, "at": [100, 100]}, offered)
    (w, (_, _, width, height)), = added(types.SimpleNamespace(fresh=fresh), section, "p")
    dropdown = count > 3
    assert bool(w["settings"].get("popout")) is dropdown and "columns" not in w["settings"]
    if dropdown:
        assert (width, height) == (touchosc_export.PICK_W, touchosc_export.PICK_MIN)
    assert any(f.get("popout") for f in layout_builder.forms(w)) is (count == 3)       # offered from three up
    other = {"do": "kind", "page": "p", "id": w["id"], "kind": "choice", **({"columns": 1} if dropdown else {})}
    if count != 2:
        layout_builder.edit(section, fresh, other if dropdown else {**other, "popout": True}, offered)


def test_every_parameter_is_added_as_a_kind_that_plays_it_on_the_canvas(rig):
    """Every parameter's widget is made (on an empty page, as on Perform only slower); one of each type is then served."""
    page = {"id": "p", "title": "P", "menu": "setup", "ownership": "generated", "source": "p", "widgets": []}
    fresh = {k: v for k, v in rig.fresh.items() if k != "pages"} | {"pages": [page]}
    wrong = []
    for address, entry in rig.offered.items():
        section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": "p", "bind": {"address": address}, "at": [1000, 700]}, rig.offered)
        (w, (x, y, width, height)), = added(types.SimpleNamespace(fresh=fresh), section, "p")
        if not (layout_controls.plays(w["kind"], entry["type"]) and w["bind"] == {"address": address} and x + width <= 1024 and y + height <= 768):
            wrong.append(address)
    assert not wrong


@pytest.mark.parametrize("type_", ["float", "choice", "inputs", "toggle", "trigger", "color", "text"])
def test_an_added_control_is_served_playing_its_parameter_on_every_tab(rig, type_):
    address = of_type(rig, type_)
    section, did = do(rig, None, do="add", bind={"address": address}, centre=[512, 400])
    (w, _), = added(rig, section)
    tree, nodes, notes = serve(rig, section)
    mine = nodes[w["id"]]
    assert notes == [] and did.startswith("Add ") and "tabs" not in w
    assert touchosc_wire.changed(touchosc_wire.tree(touchosc_wire.xml(tree)), tree) == []       # exported, it is the same
    assert address in plays(mine)
    assert type_ == "text" or layout_tree._prop(mine[0], "interactive") is not False


def test_a_parameter_kept_off_the_layout_by_on_controller_is_added_singly(ctx, tmp_path):
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(tmp_path)) as h:
        h.load_patch({"instances": [{"id": "color1", "module": "color", "on_controller": {"saturation": False}}, {"id": "out1", "module": "output"}],
                      "wires": [{"from": ["color1", "picture"], "to": ["out1", "picture"]}]})
        h.set_time(0.1)
        h.run_frame()
        patch, instances = h.patch(), dict(h.graph.instances)
    root = touchosc_wire.tree(touchosc_export.xml_for_patch(patch, instances)[0])
    small = types.SimpleNamespace(root=root, fresh=layout_tree.from_tree(root), maker=layout_controls.Maker(patch, instances),
                                  offered=layout_builder.Offered(layout_controls.catalogue(patch, instances)))
    address = "/lumensynth/color1/saturation"
    assert address not in json.dumps(small.fresh)
    page = small.fresh["pages"][0]["id"]
    section, _ = do(small, None, page=page, do="add", bind={"address": address}, at=[400, 300])
    (w, _), = added(small, section, page)
    _, nodes, notes = serve(small, section)
    assert notes == [] and sends(nodes[w["id"]][0]) == [address + "/norm"]


def test_a_control_added_to_follow_the_tabs_plays_each_tabs_own_and_shows_on_no_other(rig):
    colour = next(f for f in layout_builder.follows(rig.fresh["pages"][0], rig.offered) if f["label"] == "Color")
    contrast = next(p for p in colour["params"] if p["name"] == "Contrast")
    section, _ = do(rig, None, do="add", bind=contrast["bind"], at=[400, 300])
    (w, _), = added(rig, section)
    _, nodes, notes = serve(rig, section)
    assert notes == [] and controller_layout.scopes(next(p for p in section["pages"] if p["id"] == "perform"))[w["id"]] == SIDES
    assert [a.split("/")[2] for a in sends(nodes[w["id"]][0])] == [f"{t[:6]}_s{t[-1]}_color" for t in SIDES]


@pytest.mark.parametrize("bind", ["one", "each"])
def test_a_control_is_added_to_the_tab_shown_alone_and_the_other_tabs_stay_generated(rig, bind):
    contrast = {t: f"/lumensynth/{t[:6]}_s{t[-1]}_color/contrast" for t in SIDES}
    section, did = do(rig, None, do="add", bind={"address": HUE if bind == "one" else contrast}, at=[400, 300], only=SIDES[1])
    (w, _), = added(rig, section)
    page = next(p for p in section["pages"] if p["id"] == "perform")
    assert did.endswith(" alone") and w["tabs"] == [SIDES[1]] and w["bind"] == {"address": HUE if bind == "one" else contrast[SIDES[1]]}
    assert [t["id"] for t in page["tabs"] if controller_layout.ownership(page, t["id"]) == controller_layout.EDITED] == [SIDES[1]]
    _, nodes, notes = serve(rig, section)
    assert notes == [] and set(sends(nodes[w["id"]][0])) == {w["bind"]["address"] + "/norm"}


def test_a_pad_is_added_for_two_numbers_that_go_together_and_no_others(rig):
    pads = {p["kind"]: p for p in rig.offered.pads}
    for kind, pad in pads.items():
        section, _ = do(rig, None, do="add", bind={"x": pad["x"], "y": pad["y"]}, at=[400, 300])
        (w, _), = added(rig, section)
        _, nodes, notes = serve(rig, section)
        first = nodes[w["id"]][0]
        played = " ".join(sends(first)) + layout_tree._prop(first, "tag")               # a joystick's script sends what its tag says
        assert w["kind"] == kind and notes == [] and pad["x"] in played and pad["y"] in played
    with pytest.raises(Error, match="go together"):
        do(rig, None, do="add", bind={"x": HUE, "y": pads["xy"]["y"]}, at=[0, 0])
    for wrong in ({"address": "/lumensynth/nowhere/gain"}, {"address": 3}, {"z": HUE}, "gain"):
        with pytest.raises(Error):
            do(rig, None, do="add", bind=wrong, at=[0, 0])
    with pytest.raises(Error, match='no tab "nowhere"'):
        do(rig, None, do="add", bind={"address": HUE}, at=[0, 0], only="nowhere")


NEST = "nest:sources"


@pytest.mark.parametrize("kind", ["mark_fader", "mark_xy", "preset", "crosspoint", "container"])
def test_a_nest_control_is_added_to_its_own_page_and_follows_the_routing_as_its_original_does(rig, kind):
    page = next(p for p in rig.fresh["pages"] if p["id"] == NEST)
    source = next(w for w, _ in controller_layout.placed(page) if w["kind"] == kind and layout_tree.uncopied(w))
    section, _ = do(rig, None, page=NEST, do="add", **{"from": source["id"]}, at=[96, 104])
    _, nodes, notes = serve(rig, section)
    every = added(rig, section, NEST)
    assert notes == [] and len(every) == 1 + len(source.get("widgets", [])) and all(nodes[w["id"]] for w, _ in every)
    copy_, theirs = nodes[every[0][0]["id"]][0], nodes[source["id"]][0]
    assert sorted(sends(copy_)) == sorted(sends(theirs)) and layout_tree._prop(copy_, "script") == layout_tree._prop(theirs, "script")
    places = [line.split("=")[1] for line in (layout_tree._prop(copy_, "tag") or "").split("\n") if line.startswith("at ")]
    assert len(set(places)) <= 1                                    # wherever its input is routed, it stands where it was put
    with pytest.raises(Error, match="only be added to its own page"):
        do(rig, None, do="add", **{"from": source["id"]}, at=[0, 0])


def test_every_crosspoint_and_salvo_is_offered_and_a_salvos_button_goes_on_any_page(rig):
    offered = {w["id"]: w for p in layout_builder.palette(rig.fresh) for w in p["widgets"]}
    mine = [w for p in rig.fresh["pages"] for w, _ in controller_layout.placed(p) if w["kind"] in ("crosspoint", "salvo")]
    assert len(mine) > 30 and all(w["id"] in offered for w in mine)
    source = next(w for w in mine if w["kind"] == "salvo")
    assert offered[source["id"]] == {"id": source["id"], "label": f"destinations · {source['settings']['salvo']}", "kind": "salvo", "why": "",
                                         "plays": [], "colour": source["colour"]}
    section, _ = do(rig, None, do="add", **{"from": source["id"]}, at=[400, 300])
    (w, _), = added(rig, section)
    _, nodes, notes = serve(rig, section)
    assert notes == [] and layout_tree._prop(nodes[w["id"]][0], "tag") == layout_tree._prop(nodes[source["id"]][0], "tag")


@pytest.mark.parametrize("only", [None, SIDES[1]])
def test_a_matrix_output_added_is_held_to_confirm_an_input_that_feeds_back(rig, only):
    section, _ = do(rig, None, do="add", bind={"address": "/lumensynth/sources/output1"}, at=[8, 300], **({"only": only} if only else {}))
    (w, _), = added(rig, section)
    _, nodes, notes = serve(rig, section)
    assert notes == [] and any('"confirm"' in (layout_tree._prop(n, "script") or "") for n in nodes[w["id"]])


def test_a_copy_that_stands_in_two_groups_one_edited_apart_has_ids_of_its_own_in_each(rig):
    """serve() refuses two nodes of one id."""
    page = rig.fresh["pages"][0]
    edges = [t["id"] for t in page["tabs"] if t["id"].endswith("_edges")]
    section, _ = do(rig, None, do="add", bind={"address": HUE}, at=[400, 300])
    doc = controller_layout.drawn(section, rig.fresh)
    w = next(w for w in doc["pages"][0]["widgets"] if w["id"].startswith("added/"))
    w["tabs"] = [*SIDES, *edges]
    controller_layout.mark_edited(doc["pages"][0], w["tabs"])
    section = controller_layout.stored(doc)
    x, y, wide, high = drawn(rig, rig.fresh)[SATURATION][1]
    section, _ = do(rig, section, do="move", id=SATURATION, frame=[x + 8, y, wide, high], only=SIDES[0])
    _, nodes, notes = serve(rig, section)
    assert notes == [] and len(nodes[w["id"]]) == 6                 # it and its name, in the edges' group and both of the sides'


def test_a_joystick_that_would_follow_the_tabs_isnt_offered():
    """It plays one camera, so what each tab's own would need is refused."""
    offered = layout_builder.Offered([{"id": i, "label": i, "params": [{"address": f"/lumensynth/{i}/zoom", "name": "Zoom", "type": "float"}],
                                       "pads": [{"kind": "joystick", "name": "Pan / Tilt", "x": f"/lumensynth/{i}/pan_speed", "y": f"/lumensynth/{i}/tilt_speed"}]}
                                      for i in ("cam1", "cam2")])
    zoom = {"id": "z", "kind": "fader", "frame": [0, 0, 40, 200], "bind": {"address": {t: f"/lumensynth/{i}/zoom" for t, i in (("a", "cam1"), ("b", "cam2"))}}}
    (only,) = layout_builder.follows({"id": "p", "tabs": [{"id": "a"}, {"id": "b"}], "widgets": [zoom]}, offered)
    assert only["pads"] == [] and [p["name"] for p in only["params"]] == ["Zoom"]


def test_a_nest_control_is_added_to_one_output_alone(rig):
    page = next(p for p in rig.fresh["pages"] if p["id"] == NEST)
    source = next(w for w, _ in controller_layout.placed(page) if w["kind"] == "mark_fader")
    section, _ = do(rig, None, page=NEST, do="add", **{"from": source["id"]}, at=[96, 104], only="output2")
    (w, _), = added(rig, section, NEST)
    _, nodes, notes = serve(rig, section)
    assert w["tabs"] == ["output2"] and notes == [] and len(nodes[w["id"]]) == 2             # it and its name, once


def test_a_strip_edited_before_the_timing_popout_keeps_its_tempo_buttons_working(rig):
    """#903 put ÷2, ×2 and Resync in the Timing popout, which the generator alone draws: a Perform
    page edited before it still has them on its strip, where they were, sending what they sent."""
    doc = copy.deepcopy(rig.fresh)
    page = next(p for p in doc["pages"] if p["id"] == "perform")
    controller_layout.mark_edited(page, [None])
    page["widgets"] = [w for w in page["widgets"] if not w["id"].endswith("/timing")]
    for k, address in enumerate(("halve_tempo", "double_tempo", "resync")):
        page["widgets"].append({"id": f"perform/button/{address}", "kind": "button", "frame": [794 + 76 * k, 696, 70, 52],
                                "bind": {"address": f"/lumensynth/{address}"}})
    tree = copy.deepcopy(rig.root)
    assert layout_tree.arrange(tree, controller_layout.stored(doc), maker=rig.maker) == []
    shown = {w["id"]: w for w, _ in controller_layout.placed(layout_tree.from_tree(tree)["pages"][0])}
    for k, address in enumerate(("halve_tempo", "double_tempo", "resync")):
        w = shown[f"perform/button/{address}"]
        assert (w["kind"], w["bind"], w["frame"]) == ("button", {"address": f"/lumensynth/{address}"}, [794 + 76 * k, 696, 70, 52])


# --- the cue list's Go and Back, which only the user puts on a page

GO, BACK = "/lumensynth/cues/go", "/lumensynth/cues/back"


def test_go_and_back_are_offered_with_and_without_cues_and_never_laid_out(rig):
    pp = rig.maker.pp
    offered = layout_builder.offers(pp.patch, pp.instances)
    assert "cue_lists" not in pp.patch and [offered[a]["name"] for a in (GO, BACK)] == ["Go", "Back"]
    assert "cues" not in {w["id"] for w in offered.wholes}
    cued = {**pp.patch, "cue_lists": [{"id": 1, "cues": [{"id": 1, "media": "logo1", "end": "next"}]}]}
    xml = touchosc_export.xml_for_patch(cued, pp.instances)[0]
    assert "/lumensynth/cues/" not in xml and xml == touchosc_export.xml_for_patch(pp.patch, pp.instances)[0]


def test_go_and_back_are_added_as_buttons_that_send_one_press_and_can_be_named_and_rebound(rig):
    offered = layout_builder.offers(rig.maker.pp.patch, rig.maker.pp.instances)

    def edit(section, **op):
        return layout_builder.edit(section, rig.fresh, {"page": "perform", **op}, offered)
    section = None
    for address, x in ((GO, 96), (BACK, 200)):
        section, did = edit(section, do="add", bind={"address": address}, at=[x, 600])
        assert did == f"Add {address.rsplit('/', 1)[1].capitalize()}"
    _, nodes, notes = serve(rig, section)
    assert notes == []
    made = {w["bind"]["address"]: w for w, _ in added(rig, section, "perform")}
    for address, text in ((GO, "Go"), (BACK, "Back")):
        button, name = nodes[made[address]["id"]]
        assert len(button[4][1]) == 1 and sends(button) == [address] and hears(button) == []
        assert layout_tree._prop(button, "buttonType") == 0 and next(v[3] for v in name[3] if v[0] == "text") == text
        assert layout_builder.can(made[address], offered) == ["bind", "label", "colour"]
    wid = made[GO]["id"]
    section, _ = edit(section, do="label", id=wid, label="Next clip")
    _, nodes, _ = serve(rig, section)
    assert next(v[3] for v in nodes[wid][1][3] if v[0] == "text") == "Next clip"
    section, _ = edit(section, do="bind", id=wid, bind={"address": BACK})
    _, nodes, notes = serve(rig, section)
    assert notes == [] and sends(nodes[wid][0]) == [BACK]


@pytest.mark.parametrize("tabs", [SIDES[1:2], SIDES[1:3], ["logo_router"], None], ids=["one tab", "two tabs", "another group's", "every tab"])
def test_go_shows_and_sends_on_the_tabs_a_modules_button_to_press_would(rig, tabs):
    offered = layout_builder.offers(rig.maker.pp.patch, rig.maker.pp.instances)
    trigger = next(a for a, e in offered.items() if e["type"] == "trigger" and a not in (GO, BACK))

    def made(address):
        section, _ = layout_builder.edit(None, rig.fresh, {"page": "perform", "do": "add", "bind": {"address": address}, "at": [96, 600]}, offered)
        (w, _), = added(rig, section, "perform")
        if tabs:
            section, _ = layout_builder.edit(section, rig.fresh, {"page": "perform", "do": "tabs", "id": w["id"], "tabs": tabs}, offered)
            (w, _), = added(rig, section, "perform")
        tree, nodes, notes = serve(rig, section)
        assert notes == [] and w.get("tabs") == tabs
        within = {id(c): layout_tree._name(n) for n in walked(tree) for c in n[5]}
        return [(within[id(n)], layout_tree._prop(n, "visible"), layout_tree._prop(n, "tag") if n is nodes[w["id"]][0] else None,
                 [(bool(m[0]), bool(m[1])) for m in n[4][1] if m[1]]) for n in nodes[w["id"]]]
    assert made(GO) == made(trigger)


# --- a control added to the Source panel goes with its source

def shown_for(tree, node):
    """The Matrix input the group `node` stands in is shown for, or None where it is on its page's own group."""
    stack = [tree]
    while stack:
        n = stack.pop()
        stack += n[5]
        if any(c is node for c in n[5]):
            boxes = [b for k in walked(tree) for b in k[5] if layout_tree._name(b) == layout_tree._name(n) + "_routes"]
            return int(layout_tree._prop(boxes[0], "tag").rsplit("input ", 1)[1]) if boxes else None
    raise AssertionError("not in the tree")


def walked(tree):
    out = [tree]
    for n in out:
        out += n[5]
    return out


def input_of(rig, iid):
    (n,) = rig.maker.feeding("sources")[iid]
    return n


@pytest.mark.parametrize("dropdown", [True, False])
def test_two_patterns_pickers_in_one_place_on_the_source_panel_each_show_for_their_own_source(rig, dropdown):
    section, ids = None, {}
    for iid in ("gen_spiral", "gen_circles"):
        section, _ = do(rig, section, page=NEST, do="add", bind={"address": f"/lumensynth/{iid}/pattern"}, at=[880, 456])
        ids[iid] = next(w["id"] for w, _ in added(rig, section, NEST) if w["id"] not in ids.values())
        if not dropdown:                        # so many patterns are added as a dropdown: made a row
            section, _ = do(rig, section, page=NEST, do="kind", id=ids[iid], kind="choice", popout=False)
    assert "inputs" not in json.dumps([w for w, _ in added(rig, section, NEST)])     # by the wires, so nothing stored goes stale
    tree, nodes, notes = serve(rig, section)
    assert notes == [] and input_of(rig, "gen_spiral") != input_of(rig, "gen_circles")
    for iid, wid in ids.items():
        panels = [n for n in nodes[wid] if layout_tree._name(n).endswith(touchosc_export.PICKS)]
        assert len(panels) == dropdown and all(shown_for(tree, n) is None for n in panels)      # over the whole page
        others = [n for n in nodes[wid] if n not in panels]
        assert others and {shown_for(tree, n) for n in others} == {input_of(rig, iid)}


def test_a_float_and_a_pad_go_with_their_source_and_other_modules_controls_stay(rig):
    section, _ = do(rig, None, page=NEST, do="add", bind={"address": "/lumensynth/gen_circles/zoom"}, at=[600, 400])
    section, _ = do(rig, section, page=NEST, do="add", bind={k: f"/lumensynth/gen_circles/offset_{k}" for k in "xy"}, at=[700, 400])
    section, _ = do(rig, section, page=NEST, do="add", bind={"address": HUE}, at=[100, 400])     # of a Group that is a source
    section, _ = do(rig, section, page=NEST, do="add", bind={"address": "/lumensynth/crossfader/crossfade"}, at=[300, 400])
    tree, nodes, notes = serve(rig, section)
    got = {json.dumps(w["bind"]): {shown_for(tree, n) for n in nodes[w["id"]]} for w, _ in added(rig, section, NEST)}
    assert notes == [] and sorted(map(str, got.values())) == sorted(
        map(str, [{input_of(rig, "gen_circles")}] * 2 + [{input_of(rig, "uvc1_color")}] + [{None}]))


def test_the_same_controls_on_another_page_are_always_shown(rig):
    section, _ = do(rig, None, do="add", bind={"address": "/lumensynth/gen_circles/pattern"}, at=[400, 300])
    tree, nodes, _ = serve(rig, section)
    (w, _), = added(rig, section)
    assert {shown_for(tree, n) for n in nodes[w["id"]]} == {None}


def test_a_whole_card_added_goes_with_its_source_in_one_piece(rig):
    pp = rig.maker.pp
    offered = layout_builder.offers(pp.patch, pp.instances)
    whole = next(w["id"] for w in offered.wholes if w["kind"] == "module" and w["id"] == "gen_circles")
    section, _ = layout_builder.edit(None, rig.fresh, {"page": NEST, "do": "add", "whole": whole, "at": [40, 400]}, offered)
    tree, nodes, notes = serve(rig, section)
    every = [n for w, _ in added(rig, section, NEST) for n in nodes[w["id"]] if not layout_tree._name(n).endswith(touchosc_export.PICKS)]
    homes = {id(k) for k in walked(tree) for c in k[5] if any(c is n for n in every)}
    assert notes == [] and len(every) > 10 and len(homes) == 1       # its Bypass finds its card beside it
    assert {shown_for(tree, n) for n in every} == {input_of(rig, "gen_circles")}


# --- the top bar's page button goes by the picked bus

def test_a_cameras_panel_saved_under_an_older_name_shows_its_zoom_and_focus(rig):
    """A container is named after its first control, so a page saved before that changed (Exposure, a
    dropdown now, comes first) has the camera's panel under a name the generator no longer makes. Its
    controls stand in the panel, which is shown for the camera's input: none goes in a second group
    inside it, which would never hear the tab picked and stay hidden."""
    section, _ = do(rig, None, page=NEST, do="add", bind={"address": "/lumensynth/gen_circles/zoom"}, at=[600, 400])
    text = json.dumps(section)
    new = next(w["id"] for w, _ in controller_layout.placed(next(p for p in rig.fresh["pages"] if p["id"] == NEST))
               if w["kind"] == "container" and "ndi_ptz_head" in w["id"])
    old = "nest:sources/container/ndi_ptz_head_older"
    assert f'"{new}"' in text
    tree, nodes, notes = serve(rig, json.loads(text.replace(f'"{new}"', f'"{old}"')))
    page = next(n for n in walked(tree) if any(layout_tree._name(c).endswith("_camera3") for c in n[5]))
    for n in walked(tree):
        if any(layout_tree._name(c).startswith("source~") for c in n[5]):
            assert n is page, layout_tree._name(n)
    for control in ("zoom", "focus", "iris", "shutter", "gain", "max_speed"):
        drawn = nodes[f"nest:sources/fader/ndi_ptz_head/{control}"]
        assert notes == [] and drawn and {shown_for(tree, n) for n in drawn} == {input_of(rig, "ndi_ptz_color")}, control


def test_each_tab_with_a_bus_router_names_the_source_panels_tab_of_each_of_its_inputs(rig):
    box = next(n for n in walked(rig.root) if layout_tree._name(n) == "bar_tab_box")
    lines = {line.split(" ")[1]: line.split(" ")[2:] for line in layout_tree._prop(box, "tag").split("\n") if line.startswith("bus ")}
    names = {layout_tree._name(n) for n in walked(rig.root)}
    assert len(lines) == 4                                  # A1, A2, B1, B2: the effects' and the composition's tabs have none
    master = layout_tree._prop(next(n for n in rig.root[5] if layout_tree._name(n) == "master"), "tag")
    for program, preview, *goes in lines.values():
        assert {program, preview} <= names and program.endswith("_program") and preview.endswith("_preview")
        assert len(goes) > 5 and all(g == "-" or f" {g}:" in master for g in goes) and set(goes) != {"-"}


def test_an_edited_layouts_bar_keeps_following_the_buses(rig):
    def followed(tree):
        return layout_tree._prop(next(n for n in walked(tree) if layout_tree._name(n) == "bar_tab_box"), "tag")
    section, _ = do(rig, None, do="new_page", menu="inputs")
    tree, _, _ = serve(rig, section)
    assert len(layout_tree._prop(next(n for n in tree[5] if layout_tree._name(n) == "bar"), "tag").split("\n")) > len(
        layout_tree._prop(next(n for n in rig.root[5] if layout_tree._name(n) == "bar"), "tag").split("\n"))
    assert followed(tree) == followed(rig.root)


# --- the Source panel popped out over Perform

def popped_out(tree):
    """(the page the bar's "pop" line names, a child of the root; the line's top, foot and most; how its source buttons' names start)."""
    box = next(n for n in walked(tree) if layout_tree._name(n) == "bar_tab_box")
    (line,) = [line for line in layout_tree._prop(box, "tag").split("\n") if line.startswith("pop ")]
    _, name, top, foot, most, *starts = line.split(" ")
    (page,) = [n for n in tree[5] if layout_tree._name(n) == name]
    return page, int(top), int(foot), int(most), tuple(starts)


def test_the_popout_has_a_hidden_shield_over_perform_and_one_over_the_bar(rig):
    page, _, foot, _, _ = popped_out(rig.root)
    names = [layout_tree._name(n) for n in rig.root[5]]
    assert names.index("perform") < names.index("pop_back") < names.index(layout_tree._name(page))
    back = rig.root[5][names.index("pop_back")]
    assert layout_tree._prop(back, "visible") is False
    assert layout_tree._rect(back) == [0, touchosc_export.TOP_H, touchosc_export.SIZE[0], foot - touchosc_export.TOP_H]
    first = rig.root[5][names.index("bar")][5][0]
    assert layout_tree._name(first) == "bar_pop_back" and layout_tree._prop(first, "visible") is False


def test_the_popout_leaves_out_what_picks_a_source_and_nothing_else(rig):
    page, *_, starts = popped_out(rig.root)
    picks = (touchosc_export.NEST_BUTTON_SCRIPT, touchosc_export.SALVO_SCRIPT)
    for n in page[5]:
        script = layout_tree._prop(n, "script") or ""
        if script:
            assert layout_tree._name(n).startswith(starts) == any(p in script for p in picks), layout_tree._name(n)


def test_the_generated_source_panels_controls_have_room_over_the_levels(rig):
    page, top, _, most, starts = popped_out(rig.root)
    spans = [(y, y + h) for n in page[5] if not layout_tree._name(n).startswith(starts)
             and not layout_tree._name(n).endswith(touchosc_export.PICKS) and not re.search(r"_popout\d+$", layout_tree._name(n))
             for _, y, _, h in [layout_tree._rect(n)] if h > 1]
    assert spans and top + max(b for _, b in spans) - min(a for a, _ in spans) <= most


def test_an_edited_layout_keeps_the_popout(rig):
    section, _ = do(rig, None, do="new_page", menu="inputs")
    tree, _, _ = serve(rig, section)
    assert popped_out(tree)[1:] == popped_out(rig.root)[1:]
    names = [layout_tree._name(n) for n in walked(tree)]
    assert names.count("pop_back") == names.count("bar_pop_back") == 1


def test_mirrors_dropdown_and_its_label_bypass_stay_a_pair_edited_and_one_copied_alone_keeps_off(rig):
    """The generator's dropdown has no Off step, its Bypass over it saying Mirror: moved and remade,
    both stay so; a copy of the dropdown alone has no Bypass, so it gets its Off back."""
    widgets = drawn(rig, rig.fresh)
    off = next(i for i, (w, _) in widgets.items() if (w.get("settings") or {}).get("off") and w["settings"].get("popout"))
    picker = next(i for i, (w, _) in widgets.items() if w["kind"] == "choice" and w["bind"] == widgets[off][0]["bind"]
                  and w["settings"].get("popout"))
    assert "off" not in widgets[picker][0]["settings"]["choices"]
    section, _ = do(rig, None, do="move", id=off, frame=[600, 300, 140, 60])
    section, _ = do(rig, section, do="move", id=picker, frame=[600, 370, 140, 100])
    _, nodes, notes = serve(rig, section)
    names = [layout_tree._name(n) for n in nodes[off] + nodes[picker]]
    assert notes == [] and any(n.endswith("_name") for n in [layout_tree._name(n) for n in nodes[off]]), names
    picked = next(n for n in nodes[picker] if layout_tree._name(n).endswith("_picked"))
    button = next(n for n in nodes[off] if layout_tree._name(n).endswith("_bypass"))
    assert "\noff=" not in layout_tree._prop(picked, "tag")
    assert layout_tree._prop(button, "tag").split()[2] == layout_tree._name(picked).removesuffix("_picked")
    root, _, _ = serve(rig, section)                        # and what shades it while bypassed goes with it
    group = next(g for g in layout_tree._every(root) if any(n is not None and layout_tree._name(n) == layout_tree._name(button) for n in g[5]))
    order = [layout_tree._name(n) for n in group[5]]
    at = {layout_tree._name(n): layout_tree._frame(n) for n in group[5]}
    row, shade = layout_tree._name(picked).removesuffix("_picked"), layout_tree._name(button) + "_card_shade"
    assert at[shade] == at[layout_tree._name(button) + "_card_hatch"] == at[row + "_picker"]
    assert order.index(row + "_picker") < order.index(shade) < order.index(row + "_picked")
    section, _ = do(rig, None, do="add", **{"from": picker}, at=[600, 500])
    (w, _), = added(rig, section)
    assert w["settings"]["choices"][0] == "off"
