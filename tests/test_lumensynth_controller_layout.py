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
    (document(page(widgets=[widget(widgets=[])])), "group"),
    (document(page(widgets=[widget(kind="group")])), "widgets"),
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


def test_a_group_holds_widgets_placed_from_its_own_corner():
    """A grouping primitive (the maintainer, 2026-12-22): a group moves and is copied with what it
    holds, and may hold groups; with "card" it is drawn as a module's card (touchosc-style.md rule 2)."""
    card = widget("colour", "group", (8, 64, 176, 232), settings={"card": True}, widgets=[
        widget("colour/hue", frame=(16, 48, 28, 176), bind={"address": "/lumensynth/colour1/hue"}),
        widget("colour/more", "group", (64, 48, 100, 176), widgets=[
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


def test_a_widget_in_its_group_doesnt_overlap_it_but_may_overlap_its_neighbour():
    doc = document(page(widgets=[widget("card", "group", (8, 64, 176, 232), widgets=[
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
             widget("preview", "choice", (560, 64, 400, 29), settings={"choices": ["a", "b"], "preview": True})]
    assert rules(document(page(menu="setup", widgets=small))) == [(5, "p", ["bypass"]), (5, "p", ["tiny"]), (5, "p", ["row"])]
    assert rules(document(page(menu="inputs", widgets=small))) == [(5, "p", ["tiny"])]


def test_a_widget_off_its_tabs_colour_is_warned_of_on_a_template_page():
    tabs = [{"id": "a", "label": "A", "colour": {"role": "layer", "index": 0}},
            {"id": "b", "label": "B", "colour": {"role": "layer", "index": 1}}]
    doc = document(page(tabs=tabs, colour={"role": "layer", "index": 0}, widgets=[
        widget("follows", colour={"role": "tab"}), widget("level b", frame=(64, 64, 48, 248), colour={"role": "layer", "index": 1}),
        widget("fade", frame=(128, 64, 48, 248), colour={"role": "strip"}),
        widget("odd", frame=(192, 64, 48, 248), colour={"role": "layer", "index": 5}),
        widget("own", frame=(256, 64, 48, 248), colour={"rgb": "#ff00ff"})]))
    assert rules(doc) == [(2, "p", ["odd"]), (2, "p", ["own"])]


# --- today's generated layout, read into a document

def no_devices(system, name, options, receives):
    raise LookupError(f"no {system} source in the tests")


@pytest.fixture(scope="module")
def instrument(ctx, tmp_path_factory):
    """The Performance instrument's generated layout: (its tree, what the export says it holds,
    its document)."""
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32",
              folder=str(tmp_path_factory.mktemp("instrument"))) as h:
        h.load_patch(bundled.read(INSTRUMENT))
        h.set_time(0.1)
        h.run_frame()
        xml, info = touchosc_export.xml_for_patch(h.patch(), dict(h.graph.instances), "Performance instrument")
    root = touchosc_wire.tree(xml)
    return root, info, controller_layout.from_tree(root)


def by_id(doc):
    return {w["id"]: (w, frame, p) for p in doc["pages"] for w, frame in controller_layout.placed(p)}


def test_the_generated_layout_reads_into_a_document_of_generated_pages(instrument):
    root, _, doc = instrument
    assert controller_layout.check(doc) == doc
    assert json.loads(json.dumps(doc)) == doc
    assert {p["ownership"] for p in doc["pages"]} == {"generated"}
    assert all(set(p) <= {"id", "title", "menu", "colour", "ownership", "source"} for p in controller_layout.stored(doc)["pages"])
    assert controller_layout.from_tree(root) == doc             # the same layout: the same ids


def test_its_pages_are_the_top_bars_perform_then_each_menus(instrument):
    _, info, doc = instrument
    assert [(p["menu"], p["title"]) for p in doc["pages"]] == (
        [("perform", "Perform"), ("inputs", "Nest"), ("routing", "Dest")] + [("setup", t) for t in info["setup"]])
    assert [p["source"] for p in doc["pages"][:4]] == ["perform", "nest:sources", "routing:destinations", "setup:uvc1_color"]
    perform, nest = doc["pages"][:2]
    assert [t["label"] for t in perform["tabs"]] == info["pages"]
    assert [t["colour"] for t in perform["tabs"][:3]] + [perform["tabs"][-1]["colour"]] == [
        {"role": "layer", "index": 0}, {"role": "layer", "index": 1}, {"role": "layer", "index": 2}, {"role": "master"}]
    assert [t["label"] for t in nest["tabs"]] == info["master"][1:9]
    assert [(t["matrix"], t["output"]) for t in nest["tabs"]] == [("sources", f"output{n}") for n in range(1, 9)]
    assert nest["tabs"][0]["colour"] == {"role": "slot", "index": 0} and doc["pages"][3]["colour"] == {"role": "slot", "index": 0}


def test_the_strips_controls_are_where_the_export_put_them(instrument):
    """Frames and bindings as docs/touchosc-style.md's strip has them (the crossfader's row the
    lowest control, the levels under their tabs)."""
    _, _, doc = instrument
    widgets = by_id(doc)
    fade, frame, _ = widgets["perform/fader/crossfader/crossfade"]
    assert fade == {"id": "perform/fader/crossfader/crossfade", "kind": "fader", "frame": [196, 696, 586, 52],
                    "bind": {"address": "/lumensynth/crossfader/crossfade"}, "label": "Crossfader",
                    "colour": {"role": "strip"}, "settings": {"orientation": "horizontal", "double_tap": "reset"}}
    level, frame, _ = widgets["perform/fader/side_a_blend/opacity2"]
    assert (frame, level["colour"], "tabs" in level) == ([28, 436, 52, 254], {"role": "layer", "index": 0}, False)
    tap = widgets["perform/button/tap"][0]
    assert tap["settings"] == {"mode": "momentary", "readout": "/lumensynth/bpm"} and tap["label"] == "Tap"
    row = widgets["perform/tab_row/tabs"][0]
    assert row["frame"] == [8, 384, 1008, 44] and row["settings"]["tabs"] == [t["id"] for t in doc["pages"][0]["tabs"]]


def test_a_shared_pages_control_binds_an_address_for_each_tab_on_its_modules_card(instrument):
    _, _, doc = instrument
    widgets = by_id(doc)
    sides = ["side_a_src1", "side_a_src2", "side_b_src1", "side_b_src2"]        # A1, A2, B1, B2: one page of four
    fader, frame, _ = widgets["perform/fader/side_a_s1_color/saturation"]
    assert fader["bind"] == {"address": {t: f"/lumensynth/{i}/saturation" for t, i in zip(
        sides, ["side_a_s1_color", "side_a_s2_color", "side_b_s1_color", "side_b_s2_color"])}}
    assert (fader["tabs"], fader["colour"], frame) == (sides, {"role": "tab"}, [22, 196, 28, 176])
    card = widgets["perform/group/side_a_s1_color"][0]
    assert (card["frame"], card["label"], card["settings"], card["tabs"]) == ([5, 143, 174, 232], "Colour", {"card": True}, sides)
    assert fader in card["widgets"] and fader["frame"] == [17, 53, 28, 176]
    bypass = next(w for w in card["widgets"] if w.get("settings", {}).get("role") == "bypass")
    assert bypass["bind"]["address"]["side_b_src2"] == "/lumensynth/side_b_s2_color/bypass"
    blend = widgets["perform/choice/side_a_blend/mode3"][0]                     # only A2 and B2 blend into the side
    assert blend["bind"] == {"address": {"side_a_src2": "/lumensynth/side_a_blend/mode3", "side_b_src2": "/lumensynth/side_b_blend/mode3"}}
    assert blend["settings"]["columns"] == 2 and blend["settings"]["choices"][:4] == ["alpha", "mask", "add", "add_50"]
    pad = widgets["perform/xy/side_a_s1_geo/position_x"][0]
    assert pad["bind"]["y"]["side_a_src1"] == "/lumensynth/side_a_s1_geo/position_y"


def test_the_routers_pages_are_a_destination_panel_and_an_xy_router(instrument):
    _, _, doc = instrument
    nest, dest = doc["pages"][1:3]
    panel = nest["widgets"][0]
    assert (panel["kind"], panel["bind"], panel["colour"]) == (
        "destination_panel", {"matrix": "{matrix}", "output": "{output}"}, {"role": "tab"})
    assert panel["settings"]["grid"] == [5, 5] and panel["settings"]["re_entries"] is True
    assert panel["settings"]["marks"] == {"faders": 12, "pads": True, "presets": 8}    # with two pads, the rig's 14 places
    kinds = [w["kind"] for w in dest["widgets"]]
    assert kinds.count("salvo") == 4 and kinds.count("xy_router") == 1
    router = next(w for w in dest["widgets"] if w["kind"] == "xy_router")
    assert router["bind"] == {"matrix": "destinations"} and router["frame"] == [0, 186, 1024, 138]
    assert router["settings"] == {"outputs": ["output1", "output2", "output3", "output4"], "inputs": 8}
    safe = [w for w in dest["widgets"] if w["kind"] == "salvo" and "hold" in w["settings"]]
    assert [(w["settings"]["salvo"], w["settings"]["hold"], "colour" in w) for w in safe] == [
        ("Safe: Logo", 0.6, False), ("Safe: Cam 1", 0.6, False)]
    joystick = [w for w, _, p in by_id(doc).values() if w["kind"] == "joystick"]
    assert [(w["bind"], w["settings"]["modes"]) for w in joystick] == [
        ({"x": "/lumensynth/ndi_ptz_head/pan_speed", "y": "/lumensynth/ndi_ptz_head/tilt_speed"},
         {"x": "/lumensynth/ndi_ptz_head/pan_mode", "y": "/lumensynth/ndi_ptz_head/tilt_mode"})]


def sent(root):
    """Every parameter address a control of the generated layout plays, outside the Nest pickers
    and marks: what its faders, pads and buttons send, and what its rows of choices pick."""
    types = {v: k for k, v in touchosc_wire.TYPES.items()}
    nest = (touchosc_export.NEST_BUTTON_SCRIPT, touchosc_export.NEST_FADER_SCRIPT, touchosc_export.PRESET_SCRIPT,
            touchosc_export.AUTO_SCRIPT)
    out = set()

    def walk(n):
        props = {k: v for _, k, v in n[2]}
        if types[n[1]] in ("FADER", "XY", "BUTTON") and not any(s in props.get("script", "") for s in nest):
            out.update("".join(p[2] for p in m[7]).removesuffix("/norm") for m in n[4][1] if m[1])
        tag = props.get("tag", "").split()
        if not any(s in props.get("script", "") for s in nest):
            out.update(a for w in tag if w.startswith("joystick:") for a in w[len("joystick:"):].split(",")[:2])
        if types[n[1]] == "RADIO" and tag[:1] and tag[0] in ("names", "numbers", "inputs", "grid"):
            out.update(a for a in tag[1].split("|") if a != "-")
        for c in n[5]:
            walk(c)
    walk(root)
    return out


def test_every_parameter_the_layout_plays_is_bound_by_a_widget_and_no_other(instrument):
    root, _, doc = instrument
    bound = set()
    for w, _, _ in by_id(doc).values():
        for key in controller_layout.ADDRESSES:
            value = w.get("bind", {}).get(key)
            bound.update(value.values() if isinstance(value, dict) else [value] if value else [])
    played = sent(root)
    assert len(played) > 250
    assert bound == played


def test_the_generated_layout_passes_its_own_style_rules_as_a_document(instrument):
    """The style tests on the document (#688's step 1): what tests/test_lumensynth_touchosc.py
    holds the export's tree to (rules 2, 4 and 5), the document's warnings find nothing against."""
    _, _, doc = instrument
    assert controller_layout.warnings(doc) == []


def test_the_starter_rigs_layout_reads_too(ctx, tmp_path):
    with Host((32, 24), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(rig.starter())
        xml, info = touchosc_export.xml_for_patch(h.patch(), dict(h.graph.instances))
    root = touchosc_wire.tree(xml)
    doc = controller_layout.from_tree(root)
    assert controller_layout.check(doc) == doc and doc["pages"][0]["menu"] == "perform"
    bound = {v for w, _, _ in by_id(doc).values() for k in controller_layout.ADDRESSES
             for v in ([w["bind"][k]] if isinstance(w.get("bind", {}).get(k), str) else (w.get("bind", {}).get(k) or {}).values())}
    assert bound == sent(root) and bound
    assert controller_layout.warnings(doc) == []
