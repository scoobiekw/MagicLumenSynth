"""A Group or a module added whole in the builder (scoobiekw/MagicLumenSynth#835; layout_cards.py,
layout_controls.wholes, layout_builder.py): a card with a control for each thing on_controller
leaves on, laid out so any number of them fits, drawn by both controllers, copied with what it
holds. On the Performance instrument and on a patch made up here; skips without an OpenGL 3.3
context (the Host that makes a layout)."""
import copy
import json
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import page_probe  # noqa: E402
from controller_browser import in_a_browser  # noqa: E402
from controller_browser import until_true  # noqa: E402
from controller_browser import wait_for_the_layout  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import controller_layout  # noqa: E402
from lumensynth import layout_builder  # noqa: E402
from lumensynth import layout_cards  # noqa: E402
from lumensynth import layout_controls  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from test_lumensynth_controller_layout import INSTRUMENT  # noqa: E402
from test_lumensynth_controller_layout import no_devices  # noqa: E402
from test_lumensynth_layout_builder import BUILDER  # noqa: E402
from test_lumensynth_layout_builder import running  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_builder import served  # noqa: E402, F401 (a fixture)
from test_lumensynth_layout_controls import hears  # noqa: E402
from test_lumensynth_layout_controls import sends  # noqa: E402
from test_lumensynth_layout_controls import serve  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402
from test_lumensynth_web_controller import CODE  # noqa: E402

Error = controller_layout.LayoutDocumentError
MADE_UP = {"format": 5, "canvas": [32, 18], "wires": [],
           "instances": [{"id": "rings", "module": "pattern", "name": "Rings", "on_controller": {"zoom": False}},
                         {"id": "tint", "module": "color", "name": "Tint"}, {"id": "place", "module": "geometry", "name": "Place"}],
           "groups": [{"id": "group1", "name": "Deck", "members": ["rings", "tint", "place"], "ports": [], "controls": [
               {"id": "spin", "name": "Turn", "param": ["rings", "spin"]},
               {"id": "hue_shift", "name": "Hue", "param": ["tint", "hue_shift"]},
               {"id": "position_x", "name": "Across", "param": ["place", "position_x"]},
               {"id": "position_y", "name": "Down", "param": ["place", "position_y"]},
               {"id": "pattern", "name": "Shape", "param": ["rings", "pattern"]},
               {"id": "contrast", "name": "Contrast", "param": ["tint", "contrast"], "on_controller": False}]}]}


def rig_of(ctx, folder, patch):
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(folder)) as h:
        h.load_patch(patch)
        h.set_time(0.1)
        h.run_frame()
        patch, instances = h.patch(), dict(h.graph.instances)
        root = touchosc_wire.tree(touchosc_export.xml_for_patch(patch, instances)[0])
        yield types.SimpleNamespace(root=root, fresh=layout_tree.from_tree(root), maker=layout_controls.Maker(patch, instances),
                                    offered=layout_builder.offers(patch, instances), instances=instances)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def instrument(ctx, tmp_path_factory):
    yield from rig_of(ctx, tmp_path_factory.mktemp("instrument"), bundled.read(INSTRUMENT))


@pytest.fixture(scope="module")
def made_up(ctx, tmp_path_factory):
    yield from rig_of(ctx, tmp_path_factory.mktemp("made_up"), copy.deepcopy(MADE_UP))


def do(rig, section, **op):
    return layout_builder.edit(section, rig.fresh, {"page": "perform", **op}, rig.offered)


def page_of(rig, section, page="perform"):
    return next(p for p in controller_layout.drawn(controller_layout.check(section), rig.fresh)["pages"] if p["id"] == page)


def cards(rig, section, page="perform"):
    return [w for w in page_of(rig, section, page)["widgets"] if w["id"].startswith("added/container/")]


def plays(w):
    return [v for k, v in (w.get("bind") or {}).items()]


# --- what comes with one

def test_a_group_brings_its_controls_and_a_module_its_parameters_less_those_flagged_off(made_up):
    section, did = do(made_up, None, do="add", whole="group1", centre=[512, 400])
    card, = cards(made_up, section)
    assert did == "Add Deck" and card["label"] == "Deck" and card["settings"]["card"]
    assert [plays(w) for w in card["widgets"] if w.get("bind")] == [
        ["/lumensynth/rings/spin"], ["/lumensynth/tint/hue_shift"],
        ["/lumensynth/place/position_x", "/lumensynth/place/position_y"], ["/lumensynth/rings/pattern"]]       # a pad; not Contrast
    assert card["widgets"][0]["settings"]["text"] == "Deck" and card["widgets"][0]["kind"] == "label"
    section, _ = do(made_up, None, do="add", whole="rings", centre=[512, 400])
    played = {a for w in cards(made_up, section)[0]["widgets"] for a in plays(w)}
    manifest = made_up.instances["rings"].manifest
    assert played == {f"/lumensynth/rings/{p.id}" for p in manifest.parameters if not p.hidden and p.id != "zoom"}


def test_every_group_and_module_of_the_instrument_fits_the_page_with_nothing_left_out_or_overlapping(instrument):
    assert {o["kind"] for o in instrument.offered.wholes} == {"group", "module"} and len(instrument.offered.wholes) > 60
    for whole in instrument.offered.wholes:
        section, _ = do(instrument, None, do="add", whole=whole["id"], centre=[512, 400])
        card, = cards(instrument, section)
        x, y, w, h = card["frame"]
        assert x >= 0 and y >= layout_cards.TOP and x + w <= 1024 and y + h <= 768, whole["id"]
        assert len(card["widgets"]) == len(whole["binds"]) + 1 + bool(whole["bypass"])
        apart(card)


def apart(card):
    """Every widget of `card` is on it, and none overlaps another."""
    _, _, w, h = card["frame"]
    frames = [c["frame"] for c in card["widgets"]]
    for k, (ax, ay, aw, ah) in enumerate(frames):
        assert ax >= 0 and ay >= 0 and ax + aw <= w and ay + ah <= h and aw > 0 and ah > 0
        for bx, by, bw, bh in frames[k + 1:]:
            assert ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay


@pytest.mark.parametrize("count", [0, 1, 7, 60, 400])
def test_any_number_of_controls_is_laid_out_smaller_rather_than_left_out(count):
    kinds = [("fader", [48, 200]), ("choice", [320, 44]), ("button", [96, 44]), ("xy", [200, 200])]
    widgets = [{"kind": kinds[k % 4][0], "frame": [0, 0, *kinds[k % 4][1]]} for k in range(count)]
    head, bypass = {"kind": "label"}, {"kind": "button"}
    size = layout_cards.pack(head, bypass, widgets)
    assert size[0] <= 1024 and size[1] <= layout_cards.MOST[1]
    apart({"frame": [0, 0, *size], "widgets": [head, bypass, *widgets]})
    if count == 7:                                  # room enough: each as big as it was
        assert [w["frame"][2:] for w in widgets] == [kinds[k % 4][1] for k in range(count)]


def test_one_the_patch_hasnt_or_with_nothing_to_add_is_refused(made_up):
    with pytest.raises(Error, match="no Group or module 'nobody'"):
        do(made_up, None, do="add", whole="nobody", centre=[512, 400])


# --- as both controllers draw it

def test_a_whole_module_is_served_as_a_card_its_bypass_dims_with_a_control_for_each_parameter(made_up):
    section, _ = do(made_up, None, do="add", whole="tint", centre=[512, 400])
    tree, nodes, notes = serve(made_up, section)
    card, = cards(made_up, section)
    assert notes == [] and all(nodes[w["id"]] for w in card["widgets"])
    x, y, _, _ = card["frame"]
    for w in card["widgets"]:
        control = nodes[w["id"]][0]
        mine = list(nodes[w["id"]])                  # a dropdown's or a colour's: its button, label and panel
        for n in mine:
            mine += n[5]
        for a in plays(w):
            assert any(s.startswith(a) for n in (mine if w["kind"] in ("choice", "colour_pad") else [control]) for s in hears(n)), w["id"]
            assert any(a in " ".join(sends(n)) + (layout_tree._prop(n, "tag") or "")        # its tag: what its script sends
                       for n in (mine if w["kind"] in ("choice", "colour_pad") else [control])), w["id"]
    bypass = next(w for w in card["widgets"] if (w.get("settings") or {}).get("role") == "bypass")
    called = layout_tree._name(nodes[bypass["id"]][0])
    assert [layout_tree._name(n) for n in nodes[card["id"]]] == [called + part for part in ("_card", "_card_edge", "_card_shade")]
    assert touchosc_export.BYPASS_SCRIPT in layout_tree._prop(nodes[bypass["id"]][0], "script")
    heading = nodes[card["widgets"][0]["id"]][0]
    assert layout_tree._label_text(heading) == "Tint" and hears(heading) == ["/lumensynth/tint/short_label"]
    exported = touchosc_wire.xml(tree)
    assert "/lumensynth/tint/short_label" in exported and called + "_card" in exported


def test_a_group_added_to_the_instrument_is_served_on_every_tab_and_on_one_alone(instrument):
    group = next(o for o in instrument.offered.wholes if o["kind"] == "group" and len(o["binds"]) > 3)
    section, _ = do(instrument, None, do="add", whole=group["id"], centre=[512, 400])
    _, nodes, notes = serve(instrument, section)
    card, = cards(instrument, section)
    assert notes == [] and all(nodes[w["id"]] for w in [card, *card["widgets"]])
    section, did = do(instrument, None, do="add", whole=group["id"], centre=[512, 400], only="side_a_src1")
    card, = cards(instrument, section)
    assert card["tabs"] == ["side_a_src1"] and did.endswith("alone")
    shown = controller_layout.showing(page_of(instrument, section))
    assert all(shown[w["id"]] == ["side_a_src1"] for w in card["widgets"])          # hidden with their card on every other
    _, nodes, notes = serve(instrument, section)
    assert notes == [] and all(len([n for n in nodes[w["id"]] if sends(n)]) <= 1 for w in card["widgets"])     # in one group


# --- each edited singly, and the card with what it holds

def test_each_control_is_edited_singly_and_the_card_moves_and_copies_with_them(made_up):
    section, _ = do(made_up, None, do="add", whole="group1", centre=[400, 300])
    card, = cards(made_up, section)
    x, y, w, h = card["frame"]
    fader = next(c for c in card["widgets"] if c["kind"] == "fader")
    fx, fy, fw, fh = fader["frame"]
    section, _ = do(made_up, section, do="move", id=fader["id"], frame=[x + fx, y + fy, fw, fh - 80])
    section, _ = do(made_up, section, do="remove", id=next(c["id"] for c in card["widgets"] if c["kind"] == "choice"))
    section, _ = do(made_up, section, do="move", id=card["id"], frame=[x + 40, y + 16, w, h])
    section, did = do(made_up, section, do="copy", id=card["id"])
    first, second = cards(made_up, section)
    assert did == "Copy Deck" and second["frame"] == [x + 40 + 16, y + 16 + 16, w, h]
    assert [(c["frame"], c.get("bind")) for c in first["widgets"]] == [(c["frame"], c.get("bind")) for c in second["widgets"]]
    assert next(c for c in first["widgets"] if c["id"] == fader["id"])["frame"] == [fx, fy, fw, fh - 80]
    assert not {c["id"] for c in first["widgets"]} & {c["id"] for c in second["widgets"]}
    tree, nodes, notes = serve(made_up, section)
    assert notes == [] and all(nodes[c["id"]] for card in (first, second) for c in card["widgets"])
    section, _ = do(made_up, section, do="remove", id=first["id"])
    assert [c["id"] for c in cards(made_up, section)] == [second["id"]]


def test_a_control_and_a_card_of_the_generators_are_copied_on_the_tabs_they_show_on(instrument):
    perform = instrument.fresh["pages"][0]
    scopes = controller_layout.scopes(perform)
    card = next(w for w in perform["widgets"] if w["kind"] == "container" and len(scopes[w["id"]]) == 4)
    for wid in (card["id"], next(w["id"] for w in card["widgets"] if w["kind"] == "fader")):
        section, _ = do(instrument, None, do="copy", id=wid)
        page = page_of(instrument, section)
        made = next(w for w in page["widgets"] if w["id"].startswith("added/"))
        assert controller_layout.scopes(page)[made["id"]] == scopes[card["id"]]
        _, nodes, notes = serve(instrument, section)
        assert notes == [] and nodes[made["id"]]
        assert [layout_tree._messages(n) for n in nodes[made["id"]]] == [layout_tree._messages(n) for n in nodes[wid]]
    with pytest.raises(Error, match="one is enough"):
        do(instrument, None, do="copy", id=next(w["id"] for w in perform["widgets"] if w["kind"] == "tab_row"))


@in_a_browser
def test_the_page_adds_a_group_whole_and_copies_its_card(served):  # noqa: F811
    host, builder, controller = served
    with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        until_true(b, "document.documentElement.classList.contains('can-edit')", why="the page isn't offered Edit layout")
        b.evaluate("document.getElementById('ebtn').click()")
        until_true(b, f"{BUILDER}.on && {BUILDER}.items.length > 20", why="the page never started editing")
        whole = next(o for o in builder.reading["offered"].wholes if o["kind"] == "group" and len(o["binds"]) > 3)
        b.evaluate("document.getElementById('eaddb').click()")
        b.evaluate("(() => { const f = document.getElementById('efind'); f.value = 'whole'; f.dispatchEvent(new Event('input')); })()")
        name = f"{whole['label']}, whole: a card of {len(whole['binds'])} controls"
        b.evaluate(f"[...document.querySelectorAll('#elist button')].find(e => e.textContent === {json.dumps(name)}).click()")
        until_true(b, f"({BUILDER}.selected || '').startsWith('added/container/')", why="the card never came back selected")
        first = b.evaluate(f"{BUILDER}.selected")
        assert b.evaluate(f"{BUILDER}.items.filter(i => i.parent && i.parent.id === '{first}').length") == len(whole["binds"]) + 1
        b.evaluate("document.getElementById('ecopy').click()")
        until_true(b, f"{BUILDER}.selected !== '{first}' && ({BUILDER}.selected || '').startsWith('added/container/')", why="the copy never came back selected")
        assert b.evaluate(f"{BUILDER}.state.undo") == f"Copy {whole['label']}"
