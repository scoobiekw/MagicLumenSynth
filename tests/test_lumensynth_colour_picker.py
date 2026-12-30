"""The controllers' colour picker (scoobiekw/MagicLumenSynth#867): where the generated layout has one,
what it is made of, how the Layout document reads it and the builder adds it, and the patch's eight
saved colours. How its controls act by touch is tests/script_cases.py's."""
import copy
import dataclasses
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from lumensynth import layout_controls  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import saved_colours  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_serve  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth.manifest import Parameter
from test_lumensynth_outputs import Senders  # noqa: E402

INSTRUMENT = "Performance instrument: two sides, a crossfader and mirrors"
PATTERNS = ("gen_spiral", "gen_circles", "gen_zone_plate")


@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((64, 36), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path)) as h:
        yield h


@pytest.fixture(scope="module")
def instrument(ctx, tmp_path_factory):
    """The Performance instrument's Host, loaded once: no test here changes it."""
    with Host((64, 36), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path_factory.mktemp("instrument"))) as h:
        yield run(h, bundled.read(INSTRUMENT))


def run(h, patch):
    h.load_patch(patch)
    h.set_time(0.1)
    h.run_frame()
    return h


def generated(h):
    """(the generated layout's tree, what it holds, its Layout document, the Library's offers)."""
    patch, instances = h.patch(), dict(h.graph.instances)
    xml, info = touchosc_export.xml_for_patch(patch, instances)
    root = touchosc_wire.tree(xml)
    return root, info, layout_tree.from_tree(root), layout_builder.offers(patch, instances)


def every(n):
    yield n
    for c in n[5]:
        yield from every(c)


def prop(n, key):
    return next((v for _, k, v in n[2] if k == key), None)


def pickers(doc):
    """{address or each tab's: (widget, its frame on the canvas, its page's id)} of the document's colour pads."""
    out = {}
    for p in doc["pages"]:
        for w, frame in controller_layout.placed(p):
            if w["kind"] == "colour_pad":
                address = w["bind"]["address"]
                for a in address.values() if isinstance(address, dict) else [address]:
                    out[a] = (w, frame, p["id"])
    return out


def two_patterns(**fields):
    """A made-up patch: two patterns through a Matrix nothing else is on, one in a Group."""
    return {"format": 5, "canvas": [64, 36], "instances": [
        {"id": "p1", "module": "pattern", "name": "One", "params": {"color": "#6b7f99"}},
        {"id": "p2", "module": "pattern", "name": "Two"}, {"id": "out", "module": "video_out", "name": "Out"}],
        "wires": [{"from": ["p1", "picture"], "to": ["out", "picture"]}], **fields}


# --- the generated layout

def test_the_instrument_has_a_picker_for_each_patterns_colour_and_background_on_the_colours_page(instrument):
    root, info, doc, _ = generated(instrument)
    found = pickers(doc)
    assert set(found) == {f"/lumensynth/{i}/{p}" for i in PATTERNS for p in ("color", "background")}
    assert {page for _, _, page in found.values()} == {"colours:inputs"}
    page = next(p for p in doc["pages"] if p["id"] == "colours:inputs")
    assert (page["title"], page["menu"], info["left_out"]) == ("Colors", "inputs", [])
    assert all(w["settings"] == {"picker": True, "popout": True} for w, _, _ in found.values())
    assert all(frame[2:] == [44, 44] for _, frame, _ in found.values())     # a button each: its picker opens over the page
    beside = {w["bind"]["address"] for w, _ in controller_layout.placed(page) if w["kind"] == "fader"}
    assert beside == {f"/lumensynth/{i}/background_opacity" for i in PATTERNS}      # a Background shows once it is up
    assert not controller_layout.warnings(doc)


def test_more_colours_than_a_page_holds_go_on_a_second_that_is_edited_on_its_own(host):
    patch = bundled.read(INSTRUMENT)
    more = [f"more{k}" for k in range(1, 17)]
    patch["instances"] += [{"id": i, "module": "pattern"} for i in more] + [{"id": "extra", "module": "matrix"}]
    patch["wires"] += [{"from": [i, "picture"], "to": ["extra", f"input{k}"]} for k, i in enumerate(more, 1)]
    patch["wires"].append({"from": ["extra", "output1"], "to": ["side_a_src1", "input8"]})
    root, info, fresh, offered = generated(run(host, patch))
    found = pickers(fresh)
    assert set(found) == {f"/lumensynth/{i}/{p}" for i in (*PATTERNS, *more) for p in ("color", "background")}
    assert info["left_out"] == [] and [t for t in info["master"] if t.startswith("Colors")] == ["Colors", "Colors 2"]
    pages = [p for p in fresh["pages"] if p["title"].startswith("Colors")]
    assert len({p["id"] for p in pages}) == len({p["source"] for p in pages}) == 2


def test_a_pattern_that_reaches_no_nest_page_has_its_pickers_on_the_colours_page_after_those_that_do(host):
    patch = bundled.read(INSTRUMENT)
    patch["instances"].insert(0, {"id": "loose", "module": "pattern", "name": "Loose"})
    root, info, doc, _ = generated(run(host, patch))
    assert {"/lumensynth/loose/color", "/lumensynth/loose/background"} <= set(pickers(doc)) and info["left_out"] == []
    order = list(pickers(doc))
    assert order.index("/lumensynth/loose/color") > max(order.index(f"/lumensynth/{i}/color") for i in PATTERNS)
    assert "/lumensynth/loose/color" not in addresses(popout(root)[1].popitem()[1])


def test_a_background_picked_on_another_page_leaves_no_opacity_alone_on_the_colours_page(host):
    patch = bundled.read(INSTRUMENT)
    patch["perform"].append({"param": ["gen_spiral", "background"]})
    _, info, doc, _ = generated(run(host, patch))
    assert pickers(doc)["/lumensynth/gen_spiral/background"][2] == "perform" and info["left_out"] == []
    page = next(p for p in doc["pages"] if p["id"] == "colours:inputs")
    there = {w["bind"]["address"] for w, _ in controller_layout.placed(page) if "bind" in w}
    assert there == {f"/lumensynth/{i}/{p}" for i in PATTERNS[1:] for p in ("color", "background", "background_opacity")} | {"/lumensynth/gen_spiral/color"}


def test_a_colours_button_is_the_patchs_colour_and_opens_its_picker_beside_it(instrument):
    root, _, doc, _ = generated(instrument)
    page = next(n for n in every(root) if any(prop(c, "name") == "gen_circles_color_swatch" for c in n[5]))
    kids = {prop(n, "name"): n for n in page[5]}
    button, panel = kids["gen_circles_color_swatch"], kids["gen_circles_color_picker_panel"]
    assert prop(button, "script") == touchosc_export.SWATCH_SCRIPT and prop(panel, "visible") is False
    now = instrument.graph.instances["gen_circles"].values.targets["color"]
    assert list(prop(button, "color"))[:3] == pytest.approx([int(now[k:k + 2], 16) / 255 for k in (1, 3, 5)], abs=0.21)     # a near black, lighter
    assert page[5].index(panel) > max(k for k, n in enumerate(page[5]) if not prop(n, "name").endswith("_picker_panel"))     # over the page
    x, y, w, h = prop(page, "frame")
    assert list(prop(panel, "frame")) == [0, 0, w, h]
    inside = {prop(n, "name"): n for n in panel[5]}
    assert {"gen_circles_color", "gen_circles_color_sat", "gen_circles_color_colour1", "gen_circles_color_colour8"} <= set(inside)
    bx, by, bw, bh = prop(inside["gen_circles_color_picker_panel_back"], "frame")
    a, b, c, d = prop(button, "frame")
    assert bx >= a + c or bx + bw <= a or by >= b + d                       # clear of the button, so its colour shows as it is picked
    assert bx >= 0 and by >= 0 and bx + bw <= w and by + bh <= h
    shield = inside["gen_circles_color_picker_panel_shield"]                # a tap anywhere else closes it
    assert (prop(shield, "script"), prop(shield, "tag")) == (touchosc_export.TIMING_SCRIPT, "gen_circles_color_picker_panel")


def test_colours_take_no_more_room_than_buttons_do(instrument):
    """The maintainer (2026-12-29): "show current color on a button, have the picker on a pop out. no reason to take all that screen real estate"."""
    _, _, doc, _ = generated(instrument)
    page = next(p for p in doc["pages"] if p["id"] == "colours:inputs")
    cards = [f for w, f in controller_layout.placed(page) if w["kind"] == "container"]
    assert len(cards) == len(PATTERNS) and all(f[2] <= 330 for f in cards)      # its two colours and a fader: about 480 as pads


def test_a_pickers_parts_are_touch_targets_clear_of_each_other(instrument):
    root, _, doc, _ = generated(instrument)
    nodes = {prop(n, "name"): n for n in every(root)}
    for i in PATTERNS:
        for p in ("color", "background"):
            name = f"{i}_{p}"
            parts = [nodes[name], nodes[name + "_sat"], *(nodes[f"{name}_colour{k}"] for k in range(1, 9))]
            frames = [prop(n, "frame") for n in parts]
            assert all(f[2] >= 44 and f[3] >= 44 for f in frames), name
            for k, a in enumerate(frames):
                for b in frames[k + 1:]:
                    assert a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1]
            assert frames[0][2] >= 194 and frames[0][3] >= 150             # the pad: a finger places a colour on it


def test_a_colour_a_groups_control_plays_has_its_picker_on_its_card(host):
    controls = [{"id": "tint", "name": "Tint", "param": ["p1", "color"]}, {"id": "zoom", "name": "Zoom", "param": ["p1", "zoom"]}]
    _, info, doc, _ = generated(run(host, two_patterns(groups=[{"id": "g", "name": "Glow", "members": ["p1"], "controls": controls}])))
    found = pickers(doc)
    assert set(found) == {"/lumensynth/p1/color"} and info["left_out"] == []
    card = next(w for p in doc["pages"] for w in p["widgets"] if w["kind"] == "container")
    assert {w["kind"] for w in card["widgets"]} >= {"colour_pad", "fader"}


def test_two_groups_alike_share_a_picker_that_plays_the_tabs_own_colour(host):
    groups = [{"id": g, "name": g.upper(), "members": [i], "controls": [{"id": "tint", "name": "Tint", "param": [i, "color"]},
                                                                      {"id": "zoom", "name": "Zoom", "param": [i, "zoom"]}]}
              for g, i in (("ga", "p1"), ("gb", "p2"))]
    shown = [{"param": [i, "zoom"]} for i in ("p1", "p2")]
    _, _, doc, _ = generated(run(host, two_patterns(groups=groups, perform=shown)))
    (w, _, page), other = (pickers(doc)[f"/lumensynth/{i}/color"] for i in ("p1", "p2"))
    assert other[0] is w and page == "perform" and len(set(w["bind"]["address"])) == 2


def test_a_colour_on_the_perform_view_has_a_page_there(host):
    _, info, doc, _ = generated(run(host, two_patterns(perform=[{"param": ["p1", "color"]}])))
    assert pickers(doc)["/lumensynth/p1/color"][2] == "perform" and info["left_out"] == []


def test_a_patch_with_no_marked_colour_has_no_colours_page(host):
    _, info, doc, _ = generated(run(host, two_patterns()))
    assert not pickers(doc) and "Colors" not in info["master"]


# --- the Source panel's popout

def many_patterns(more=5):
    """The Performance instrument with `more` patterns besides its three, on its Sources' free inputs."""
    patch = bundled.read(INSTRUMENT)
    used = {w["to"][1] for w in patch["wires"] if w["to"][0] == "sources"}
    free = [f"input{n}" for n in range(1, 60) if f"input{n}" not in used]
    names = [f"more{k}" for k in range(1, more + 1)]
    patch["instances"] += [{"id": i, "module": "pattern", "name": f"Pattern {k}"} for k, i in enumerate(names, 1)]
    patch["wires"] += [{"from": [i, "picture"], "to": ["sources", port]} for i, port in zip(names, free)]
    return patch, names


def popout(root):
    """(the Source panel's popout's button, {panel's name: its GROUP}) of a layout's tree."""
    nodes = list(every(root))
    button = next(n for n in nodes if prop(n, "script") == touchosc_export.POPOUT_SCRIPT)
    panels = {line.split()[1] for line in prop(button, "tag").split("\n")[2:]}
    return button, {prop(n, "name"): n for n in nodes if prop(n, "name") in panels}


def addresses(n):
    return {a for c in every(n) for a, _, _ in layout_tree._messages(c)}


def test_the_nest_page_has_a_popout_with_the_colours_of_whatever_pattern_is_routed(instrument):
    root, info, doc, _ = generated(instrument)
    button, panels = popout(root)
    assert len(panels) == 1 and info["left_out"] == []
    (panel,) = panels.values()
    assert {f"/lumensynth/{i}/{p}" for i in PATTERNS for p in ("color", "background", "background_opacity/norm")} <= addresses(panel)
    inputs = {w["to"][1]: w["from"][0] for w in instrument.patch()["wires"] if w["to"][0] == "sources"}
    told = {f"input{line.split()[0]}": line.split()[4] for line in prop(button, "tag").split("\n")[2:]}
    assert told == {k: i for k, i in inputs.items() if i in PATTERNS}
    widget = next(w for p in doc["pages"] for w, _ in controller_layout.placed(p) if w["kind"] == "popout" and "inputs" in w["settings"])
    assert sorted(f"input{n}" for n in widget["settings"]["inputs"]) == sorted(told)
    assert not controller_layout.warnings(doc)
    texts = {layout_tree._label_text(n) for n in every(panel) if n[1] == touchosc_wire.TYPES["LABEL"]}
    assert len(texts & {"Spiral", "Circles", "Zone plate"}) == 1            # the heading alone says whose, as it changes


def test_more_patterns_take_no_more_controls_in_the_popout(host):
    few = sum(1 for _ in every(popout(generated(run(host, many_patterns(0)[0]))[0])[1].popitem()[1]))
    patch, names = many_patterns()
    root, info, _, _ = generated(run(host, patch))
    (panel,) = popout(root)[1].values()
    assert sum(1 for _ in every(panel)) == few and info["left_out"] == []
    assert {f"/lumensynth/{i}/color" for i in names} <= addresses(panel)


def test_the_popout_covers_the_sources_and_leaves_the_faders_and_its_button_free(instrument):
    root, _, _, _ = generated(instrument)
    button, panels = popout(root)
    page = next(n for n in every(root) if any(c is button for c in n[5]))
    (panel,) = panels.values()
    x, y, w, h = prop(panel, "frame")
    order = [prop(n, "name") for n in page[5]]
    for n in page[5]:
        script, (a, b, c, d) = prop(n, "script") or "", prop(n, "frame")
        if script.startswith(touchosc_export.NEST_BUTTON_SCRIPT):
            assert y <= b and b + d <= y + h and order.index(prop(n, "name")) < order.index(prop(panel, "name"))
        elif n is button or script.startswith(touchosc_export.NEST_FADER_SCRIPT):
            assert b >= y + h
    inside = [c for c in panel[5] if prop(c, "interactive") is not False]
    for c in inside:
        a, b, cw, ch = prop(c, "frame")
        assert a >= 0 and b >= 0 and a + cw <= w and b + ch <= h, prop(c, "name")


def test_an_opacity_kept_off_the_controller_is_not_in_the_popout_either(host):
    patch = bundled.read(INSTRUMENT)
    next(i for i in patch["instances"] if i["id"] == "gen_spiral")["on_controller"] = {"background_opacity": False}
    root, _, _, _ = generated(run(host, patch))
    played = {a for panel in popout(root)[1].values() for a in addresses(panel)}
    assert "/lumensynth/gen_spiral/background_opacity/norm" not in played and "/lumensynth/gen_circles/background_opacity/norm" in played


def test_choices_of_one_name_with_other_steps_have_a_panel_each(host):
    """Two ISF shaders' inputs may share a name and not what it offers: each row sends its own steps."""
    running = run(host, bundled.read(INSTRUMENT))
    instances = dict(running.graph.instances)
    for iid, steps in (("gen_spiral", ("soft", "hard")), ("gen_circles", ("ring", "star", "grid"))):
        inst = copy.copy(instances[iid])
        mode = Parameter("mode", "choice", steps[0], choices=steps, perform=True)
        inst.manifest = dataclasses.replace(inst.manifest, parameters=(*inst.manifest.parameters, mode))
        instances[iid] = inst
    root = touchosc_wire.tree(touchosc_export.xml_for_patch(running.patch(), instances)[0])
    button, panels = popout(root)
    panel_of = {line.split()[4]: line.split()[1] for line in prop(button, "tag").split("\n")[2:]}
    assert len(set(panel_of.values())) == 3                 # the third pattern has no such choice
    for iid, steps in (("gen_spiral", "soft hard"), ("gen_circles", "ring star grid")):
        rows = [(prop(n, "tag") or "").split() for n in every(panels[panel_of[iid]])]     # a row, or a grid's lines
        assert [step for row in rows if row[1:2] == [f"/lumensynth/{iid}/mode"] for step in row[2:]] == steps.split()


def test_a_patch_with_nothing_more_to_play_has_no_popout(host):
    patch = bundled.read(INSTRUMENT)
    for i in patch["instances"]:
        if i["id"] in PATTERNS:
            i["performance"] = {"color": False, "background": False}
    root, _, _, _ = generated(run(host, patch))
    assert not [n for n in every(root) if prop(n, "script") == touchosc_export.POPOUT_SCRIPT]


# --- the builder

def test_the_library_adds_a_picker_and_a_pad_added_before_there_was_one_stays_a_pad(host):
    root, _, fresh, offered = generated(run(host, two_patterns()))
    page = next(p["id"] for p in fresh["pages"])
    section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": page, "at": [100, 100], "bind": {"address": "/lumensynth/p1/color"}}, offered)
    added = next(w for p in section["pages"] for w, _ in controller_layout.placed(p) if w["kind"] == "colour_pad")
    assert added["settings"] == {"picker": True, "popout": True}
    maker = layout_controls.Maker(host.patch(), dict(host.graph.instances))
    made = maker.make("t", added, [added["bind"]], added["frame"], (1, 1, 1))
    assert [prop(n, "name") for n in made] == ["t_swatch", "t_name", "t_picker_panel"]
    inside = [prop(n, "name") for n in made[-1][5]]
    assert {"t", "t_sat", *(f"t_colour{k}" for k in range(1, 9))} <= set(inside) and "t_name" not in inside
    beside = {**added, "settings": {"picker": True}}                        # one added before it opened from a button stays as it was
    names = [prop(n, "name").split("_")[-1] for n in maker.make("t", beside, [beside["bind"]], [0, 0, 200, 260], (1, 1, 1))]
    assert names == ["t", "sat", *(f"colour{k}" for k in range(1, 9)), "name"]
    bare = {k: v for k, v in added.items() if k != "settings"}
    assert [prop(n, "name") for n in maker.make("t", bare, [bare["bind"]], [0, 0, 160, 120], (1, 1, 1))] == ["t", "t_name"]


def test_a_picker_added_to_a_generated_page_has_the_page_ask_for_the_saved_colours(instrument):
    root, _, fresh, offered = generated(instrument)
    page = next(p for p in fresh["pages"] if p["source"] == "setup:uvc1_color")
    section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": page["id"], "at": [600, 100],
                                                   "bind": {"address": "/lumensynth/side_a_black/color"}}, offered)
    maker = layout_controls.Maker(instrument.patch(), dict(instrument.graph.instances))
    assert layout_tree.arrange(root, section, maker=maker) == []
    home = next(n for n in every(root) if any(prop(c, "script") == touchosc_export.SWATCH_SCRIPT and "made~" in prop(c, "name") for c in n[5]))
    assert {"side_a_black", "saved_color"} <= set(prop(home, "tag").split())


def test_a_colour_added_low_on_a_tall_page_opens_beside_its_button_over_the_whole_page(instrument):
    root, _, fresh, offered = generated(instrument)
    page = next(p for p in fresh["pages"] if p["id"] == "colours:inputs")
    section, _ = layout_builder.edit(None, fresh, {"do": "add", "page": page["id"], "at": [700, 600], "bind": {"address": "/lumensynth/side_a_black/color"}}, offered)
    maker = layout_controls.Maker(instrument.patch(), dict(instrument.graph.instances))
    assert layout_tree.arrange(root, section, maker=maker) == []
    home = next(n for n in every(root) if any((prop(c, "name") or "").endswith("_swatch") and "made~" in prop(c, "name") for c in n[5]))
    button = next(n for n in home[5] if "made~" in prop(n, "name") and prop(n, "name").endswith("_swatch"))
    panel = next(n for n in home[5] if prop(n, "name") == prop(button, "name").replace("_swatch", "_picker_panel"))
    assert prop(panel, "frame")[2:] == prop(home, "frame")[2:] and home[5][-1] is panel
    _, by, _, bh = prop(next(n for n in panel[5] if prop(n, "name").endswith("_back")), "frame")
    assert by <= prop(button, "frame")[1] <= by + bh <= prop(home, "frame")[3]


def test_a_copy_of_a_colours_button_opens_a_picker_of_its_own_beside_it(instrument):
    root, _, fresh, offered = generated(instrument)
    page = next(p for p in fresh["pages"] if p["id"] == "colours:inputs")
    source = next(w for w, _ in controller_layout.placed(page) if w["kind"] == "colour_pad")
    section, _ = layout_builder.edit(None, fresh, {"do": "copy", "page": page["id"], "id": source["id"]}, offered)
    maker = layout_controls.Maker(instrument.patch(), dict(instrument.graph.instances))
    assert layout_tree.arrange(root, section, maker=maker) == []
    home = next(n for n in every(root) if any("made~" in (prop(c, "name") or "") for c in n[5]))
    names = [prop(c, "name") for c in home[5]]
    assert len(names) == len(set(names))
    button = next(c for c in home[5] if "made~" in prop(c, "name") and prop(c, "name").endswith("_swatch"))
    panel = next(c for c in home[5] if prop(c, "name") == prop(button, "name").replace("_swatch", "_picker_panel"))
    shield, pad = panel[5][0], next(c for c in panel[5] if prop(c, "name") == prop(button, "name").removesuffix("_swatch"))
    assert prop(shield, "tag") == prop(panel, "name") and f"colour:{source['bind']['address']}" in prop(pad, "tag")


def test_a_full_picker_on_a_page_edited_before_stays_one(instrument):
    root, _, fresh, offered = generated(instrument)
    w, frame, page = pickers(fresh)["/lumensynth/gen_circles/background"]
    section, _ = layout_builder.edit(None, fresh, {"do": "move", "page": page, "id": w["id"], "frame": [500, 100, 200, 240]}, offered)
    mine = next(v for p in section["pages"] for v, _ in controller_layout.placed(p) if v["id"] == w["id"])
    mine["settings"] = {"picker": True}
    maker = layout_controls.Maker(instrument.patch(), dict(instrument.graph.instances))
    assert layout_tree.arrange(root, section, maker=maker) == []
    now, at, _ = pickers(layout_tree.from_tree(root))["/lumensynth/gen_circles/background"]
    assert now["settings"] == {"picker": True} and at[2:] == pytest.approx([200, 240], abs=1.5)


def test_a_colours_button_moved_and_renamed_takes_its_picker_along(instrument):
    root, _, fresh, offered = generated(instrument)
    w, frame, page = pickers(fresh)["/lumensynth/gen_circles/background"]
    to = [frame[0] + 8, frame[1], 88, 60]
    section, _ = layout_builder.edit(None, fresh, {"do": "move", "page": page, "id": w["id"], "frame": to}, offered)
    maker = layout_controls.Maker(instrument.patch(), dict(instrument.graph.instances))
    assert layout_tree.arrange(root, section, maker=maker) == []
    now, at, _ = pickers(layout_tree.from_tree(root))["/lumensynth/gen_circles/background"]
    assert at == pytest.approx(controller_layout_frame(section, w["id"]), abs=1.5) and now["settings"] == {"picker": True, "popout": True}
    names = [prop(n, "name") for n in every(root)]
    assert names.count("gen_circles_background_picker_panel") == names.count("gen_circles_background") == 1


def controller_layout_frame(section, wid):
    return next(f for p in section["pages"] for w, f in controller_layout.placed(p) if w["id"] == wid)


# --- the patch's saved colours

def test_a_colour_saved_is_the_patchs_and_every_controller_is_told(host):
    run(host, two_patterns())
    assert host.patch().get("saved_colours") is None                        # nothing of the user's in it
    layout = touchosc_serve.patch_signature(host.patch())
    assert host.apply_control_message("/lumensynth/saved_color/3", [0x6b / 255, 0x7f / 255, 0x99 / 255])
    assert host.apply_control_message("/lumensynth/saved_color/8", ["#8C857B"])
    told = dict(host.controls())
    assert (told["/lumensynth/saved_color/3"], told["/lumensynth/saved_color/8"]) == (["#6b7f99"], ["#8c857b"])
    patch = host.patch()
    assert patch["saved_colours"] == [*saved_colours.DEFAULTS[:2], "#6b7f99", *saved_colours.DEFAULTS[3:7], "#8c857b"]
    assert touchosc_serve.patch_signature(patch) == layout                  # the layout isn't made again for it
    run(host, two_patterns())
    assert host.saved_colours == list(saved_colours.DEFAULTS)               # another look: its own
    assert run(host, patch).patch()["saved_colours"] == patch["saved_colours"]


def test_what_is_no_saved_colour_is_refused(host):
    run(host, two_patterns())
    for address, args in (("/lumensynth/saved_color/9", ["#ffffff"]), ("/lumensynth/saved_color/0", ["#ffffff"]),
                          ("/lumensynth/saved_color/1", ["red"]), ("/lumensynth/saved_color/1", [])):
        assert not host.apply_control_message(address, args), address
    assert host.saved_colours == list(saved_colours.DEFAULTS)


@pytest.mark.parametrize("field", [None, 5, "red", ["red", None, 3], []])
def test_a_field_that_is_no_list_of_colours_reads_as_the_defaults(field):
    assert saved_colours.read(field) == list(saved_colours.DEFAULTS)


def test_a_short_list_keeps_its_colours_and_the_rest_are_the_defaults():
    assert saved_colours.read(["#6B7F99"]) == ["#6b7f99", *saved_colours.DEFAULTS[1:]]
