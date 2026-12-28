"""The TouchOSC layout that ships with MagicLumenSynth (#79), read as TouchOSC reads it, against the
starter rig (#78) through the headless Host seam.

A .tosc file is zlib-compressed XML: nodes (controls) with properties and OSC messages. Faders and
buttons send their own OSC message; a row of choices (a RADIO) is driven by its Lua script, which
reads the control's tag: "<names|numbers> <address> <choice> ...", one choice per step, sent as a
name or a number, and selects the step whose choice the host's feedback names.

Every message a control can send must be one the rig answers (apply_control_message is True), and
every control that follows the host must find its address in what feedback sends (controls()).
The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe) and macOS."""
import functools
import json
import os
import random
import re
import shutil
import sys
import xml.etree.ElementTree as ET
import zlib
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import groups  # noqa: E402
from lumensynth import matrix  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_palette  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth.served_layout import for_touchosc  # noqa: E402
from lumensynth.served_layout import thumbs_of  # noqa: E402
from lumensynth.window import WindowApi  # noqa: E402
from lumensynth.window import copy_file  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402
from touchosc_lua import Control  # noqa: E402

LAYOUT = os.path.join(ROOT, "lumensynth", "touchosc", "MagicLumenSynth.tosc")
W, H = 32, 24


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((W, H), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(rig.starter())
        yield h


def prop(node, key):
    for p in node.findall("properties/property"):
        if p.findtext("key") == key:
            return p.findtext("value")
    return None


@functools.lru_cache(maxsize=4)          # a tenth of a second each, and a test reads one layout many times
def tree(blob=None):
    """The layout's XML root, to read only: the shipped file's, or `blob`'s (a .tosc's bytes)."""
    return ET.fromstring(zlib.decompress(open(LAYOUT, "rb").read() if blob is None else blob))


def controls(blob=None):
    """Every control in the layout: (node type, name, OSC messages, tag, script), where a
    message is {"path", "args": [values it can send], "send", "receive"}."""
    root = tree(blob)
    out = []
    for node in root.iter("node"):
        msgs = []
        for osc in node.findall("messages/osc"):
            path = "".join(p.findtext("value") for p in osc.findall("path/partial"))
            args = []
            for a in osc.findall("arguments/partial"):
                if a.findtext("type") == "CONSTANT":
                    args.append([a.findtext("value")])
                else:                                   # a value: its scale's ends and middle
                    lo, hi = float(a.findtext("scaleMin")), float(a.findtext("scaleMax"))
                    args.append([lo, (lo + hi) / 2, hi])
            msgs.append({"path": path, "args": args, "send": osc.findtext("send") == "1",
                         "receive": osc.findtext("receive") == "1",
                         "triggers": [t.findtext("condition") for t in osc.findall("triggers/trigger")]})
        out.append((node.get("type"), prop(node, "name"), msgs, prop(node, "tag"), prop(node, "script")))
    return out


def rows(blob=None):
    """The rows of choices: (address, kind, choices), one per address. A row of a Router's inputs
    ("inputs") also names the address that gives their count, and grows and shrinks to it. A row on
    a page shared by several Groups (#534) has one address per Group, "a1|a2|..." ("-" for a Group
    without it); a shared page's selector ("targets") picks the Group and the tab row ("tabs") the
    page: they send nothing to the patch."""
    out = []
    for type_, name, _, tag, script in controls(blob):
        if type_ == "RADIO":
            if tag.split()[0] in ("targets", "tabs"):
                continue
            kind, address, *choices = tag.split()
            kind = "names" if kind == "grid" else kind                      # a line of a grid of names
            assert kind in ("names", "numbers", "inputs") and "onReceiveOSC" in script, name
            if kind == "inputs":
                choices = choices[1:]
            assert len(choices) == int(prop_of(name, "steps", blob)), name
            out += [(a, kind, choices) for a in address.split("|") if a != "-"]
    return out


def input_rows():
    """The rows of a Router's inputs: (row name, address, count address, its step labels' names)."""
    names = [n for _, n, _, _, _ in controls()]
    out = []
    for type_, name, _, tag, _ in controls():
        if type_ == "RADIO" and tag.split()[0] == "inputs":
            _, address, count, *_ = tag.split()
            out.append((name, address, count, [n for n in names if n.startswith(name + "_") and n[len(name) + 1:].isdigit()]))
    return out


def prop_of(name, key, blob=None):
    return next(prop(n, key) for n in tree(blob).iter("node") if prop(n, "name") == name)


def sent(kind, choice):
    return float(choice) if kind in ("numbers", "inputs") else choice


# --- What the layout has

def test_the_layout_has_each_routers_inputs_take_and_quantize_the_mixer_and_the_clock():
    addresses = {m["path"] for _, _, msgs, _, _ in controls() for m in msgs} | {a for a, _, _ in rows()}
    for router in ("routera", "routerb"):
        assert {f"/lumensynth/{router}/{p}" for p in ("program", "preview", "take", "quantize")} <= addresses
    assert {"/lumensynth/mixer/crossfade", "/lumensynth/mixer/mode", "/lumensynth/mixer/auto",
            "/lumensynth/tap", "/lumensynth/clock_priority"} <= addresses


def test_buttons_for_triggers_send_once_per_press_not_on_release():
    for type_, name, msgs, _, _ in controls():
        if type_ == "BUTTON":
            assert [m["triggers"] for m in msgs if m["send"]] == [["RISE"]], name


# --- Every control addresses something the rig answers

def test_every_message_a_fader_or_button_sends_is_one_the_rig_answers(host):
    for _, name, msgs, _, _ in controls():
        for m in (m for m in msgs if m["send"]):
            for value in (m["args"][0] if m["args"] else [None]):
                args = [] if value is None else [value]
                assert host.apply_control_message(m["path"], args), (name, m["path"], args)


def test_every_choice_in_a_row_is_one_the_rig_answers(host):
    for address, kind, choices in rows():
        for choice in choices:
            assert host.apply_control_message(address, [sent(kind, choice)]), (address, choice)


def test_router_input_rows_choose_the_rigs_wired_inputs(host):
    for router in ("routera", "routerb"):
        for param in ("program", "preview"):
            row = next(c for a, k, c in rows() if a == f"/lumensynth/{router}/{param}")
            assert row == ["1", "2"]


def test_router_input_rows_grow_with_the_routers_inputs_up_to_16_labels(host):
    found = input_rows()
    assert {a for _, a, _, _ in found} == {f"/lumensynth/{r}/{p}" for r in ("routera", "routerb")
                                            for p in ("program", "preview")}
    fed = dict(host.controls())
    for name, address, count, labels in found:
        assert count == address.rsplit("/", 1)[0] + "/inputs"
        assert fed[count] == [2]                                    # the rig wires two Looks
        assert labels == [f"{name}_{i}" for i in range(1, 17)]
        assert [prop_of(n, "visible") for n in labels] == ["1", "1"] + ["0"] * 14
        script = prop_of(name, "script")
        assert "self.steps" in script and "findByName" in script, name


def test_wiring_another_input_into_a_router_is_fed_back_as_its_count(host):
    src, out = next(w["from"] for w in host.patch()["wires"] if w["to"][0] == "routera")
    assert host.apply_control_message("/lumensynth/wire/add", [src, out, "routera", "input3"])
    assert dict(host.controls())["/lumensynth/routera/inputs"] == [3]


# --- Controls follow the host through feedback

def test_every_control_that_follows_the_host_finds_its_address_in_feedback(host):
    fed = dict(host.controls())
    for _, name, msgs, _, _ in controls():
        for m in (m for m in msgs if m["receive"]):
            assert m["path"] in fed, (name, m["path"])
    for address, kind, choices in rows():
        assert address in fed, address
        assert fed[address][0] in [sent(kind, c) for c in choices], (address, fed[address])


def test_the_layout_sets_the_frame_rate_and_shows_what_the_app_runs_at(host, tmp_path):
    assert ("/lumensynth/frame_rate", "names", ["60", "50", "30", "25", "auto"]) in rows()
    readout = next(m for _, name, msgs, _, _ in controls() if name == "fps_readout" for m in msgs)
    assert (readout["path"], readout["send"], readout["receive"]) == ("/lumensynth/fps", False, True)
    assert host.apply_control_message("/lumensynth/frame_rate", ["auto"])
    assert dict(host.controls())["/lumensynth/frame_rate"] == ["auto"]
    assert host.frame_rate == {"rate": "auto", "headroom": 0.9, "viewers": 60}
    assert (tmp_path / "frame_rate.json").exists()                          # kept, as File > Settings
    assert not host.apply_control_message("/lumensynth/frame_rate", ["48"])
    host.fps_readout = "59 / 60 fps  7 ms"                                  # the app's (App._rate)
    assert dict(host.controls())["/lumensynth/fps"] == ["59 / 60 fps  7 ms"]


def test_a_row_follows_a_change_made_elsewhere(host):
    host.apply_control_message("/lumensynth/mixer/mode", ["difference"])
    host.apply_control_message("/lumensynth/clock_priority", ["resolume"])
    fed = dict(host.controls())
    assert fed["/lumensynth/mixer/mode"] == ["difference"]
    assert fed["/lumensynth/clock_priority"][0] == "resolume"


# --- It ships

# --- A layout for the running patch (scoobiekw/MagicLumenSynth#398: touchosc_export.for_patch)

def patch_layout(host):
    data, info = touchosc_export.for_patch(host.patch(), dict(host.graph.instances), "Rig")
    return data, info


def perform_group(blob):
    """Perform (scoobiekw/MagicLumenSynth#534): the top row's page holding the pages and the strip."""
    return next(n for n in tree(blob).find("node").findall("children/node") if prop(n, "name") == "perform")


TIMING = touchosc_export.TIMING             # the Timing popout's button (#903)


def strip(blob):
    """The controls on the strip (#534), in order: Perform's own, not a page's, nor the tab row."""
    return [prop(n, "name") for n in perform_group(blob).findall("children/node")
            if n.get("type") in ("FADER", "BUTTON", "RADIO") and prop(n, "name") != "tabs"]


SHOW = [("routera", "program"), ("routera", "take"), ("routera", "quantize"), ("routerb", "take"),
        ("mixer", "crossfade"), ("mixer", "auto"), ("mixer", "bypass")]


def picked_for_the_show(host):
    """The Perform view's SHOW, and one Control on the rig's first Group (its first member's first float)."""
    host.apply_edits([{"op": "show_in_perform", "param": list(p)} for p in SHOW])
    group = host.patch()["groups"][0]
    iid = group["members"][0]
    pid = next(p.id for p in host.graph.instances[iid].manifest.parameters if p.type == "float")
    host.apply_edits([{"op": "show_on_group", "param": [iid, pid]}])
    return iid, pid


def test_the_patch_layout_holds_the_routing_basics_the_perform_view_and_the_groups_controls(host):
    # the user's ask: each Bus router's and Matrix's basic controls, then only what the show picked
    blob, info = patch_layout(host)
    basics = 2 * len(touchosc_export.BUS_BASICS)                        # the rig's two Bus routers
    assert (info["laid_out"], info["left_out"], info["pages"], info["master"], info["setup"]) == \
        (basics, [], [], ["Router A", "Router B", "Perform"], [])    # no Matrix: nothing for Routing settings
    named = [n for t, n, _, _, _ in controls(blob) if t in ("BUTTON", "RADIO", "FADER")]
    assert not any(n.startswith("mixer_") for n in named)               # no Mixer unless picked
    iid, pid = picked_for_the_show(host)
    host.apply_edits([{"op": "show_in_perform", "param": [iid, pid]}])     # in both: laid out once
    blob, info = patch_layout(host)
    shown = [p for p in SHOW if p[1] not in ("program", "take")]                  # routera's: already basics
    assert (info["laid_out"], info["left_out"]) == (basics + len(shown) + 1, [])
    named = [n for t, n, _, _, _ in controls(blob) if t in ("FADER", "BUTTON", "RADIO")]
    assert f"{iid}_{pid}" in named and "mixer_crossfade" in named


def wired_matrix(host):
    """The rig with a Matrix outside the Groups, its output1 wired to a Viewer (its other outputs spare)."""
    host.add_instance({"id": "matrix1", "module": "matrix"})
    host.add_instance({"id": "matrix_view", "module": "viewer"})
    host.apply_edits([{"op": "add_wire", "from": ["matrix1", "output1"], "to": ["matrix_view", "picture"]}])
    return host.graph.instances["matrix1"]


def router_page(blob, text):
    """A Router's own page in Routing ▾: the master row's tab named `text`."""
    page = next(p for t, p, _, _ in tab_row(blob, "master") if t == text)
    return next(n for n in tree(blob).find("node").findall("children/node") if prop(n, "name") == page)


def routing_settings(blob):
    """Setup's Routing settings page: Setup's last tab's."""
    return {prop(p, "name"): p for p in setup_pages(blob)}[tab_row(blob, "setup_tabs")[-1][1]]


def addressed(page):
    """The addresses a page's controls play: their messages' and their rows' (a RADIO's tag)."""
    return {a for n in played(page) for a in paths(n)} | \
        {prop(n, "tag").split()[1] for n in played(page) if n.get("type") == "RADIO"}


def test_a_matrix_outside_the_groups_gets_a_router_page_and_a_line_of_routing_settings(host):
    """Routing ▾ and Routing settings (GLOSSARY.md): a Matrix outside the Groups, Salvos or not, has
    a page of its own in Routing ▾ (its tile its short label), its outputs in use as a modal XY router
    panel from the top (no Salvos), the spare ones left off, Take only while Use take is on; its
    Use take on a line of Setup's Routing settings. No Router's Quantize is there: the controller has
    the global one alone (#903)."""
    m = wired_matrix(host)
    blob, info = patch_layout(host)
    assert "Matrix 1" in info["master"] and info["setup"] == ["Routing settings"]
    page = router_page(blob, "Matrix 1")
    name = prop(page, "name")
    dests, d = group_kids(page, f"{name}_destinations")
    assert f"{name}_destination1" in d and f"{name}_destination2" not in d       # output2...: spare
    assert frame(dests)[1] == touchosc_export.MARGIN + touchosc_export.GROUP_GAP
    assert not salvo_buttons(page)
    here = addressed(page)
    assert "/lumensynth/matrix1/take" not in here and not {a for a in here if a.endswith(("/quantize", "/use_take"))}
    settings = addressed(routing_settings(blob))
    assert settings == {"/lumensynth/matrix1/use_take"}
    texts = {prop(n, "name"): text_of(n) for n in routing_settings(blob).iter("node") if n.get("type") == "LABEL"}
    assert "Matrix 1" in texts.values() and not {"Router A", "Router B", "Quantize"} & set(texts.values())
    m.values.targets[matrix.USE_TAKE] = True                    # Use take on: its Take on its page
    blob, _ = patch_layout(host)
    assert "/lumensynth/matrix1/take" in addressed(router_page(blob, "Matrix 1"))


def test_a_bus_router_outside_the_groups_gets_a_router_page(host):
    """The rig's Bus routers: Program, Preview and Take on a page of each's own in Routing ▾."""
    blob, _ = patch_layout(host)
    here = addressed(router_page(blob, "Router A"))
    assert {"/lumensynth/routera/program", "/lumensynth/routera/preview", "/lumensynth/routera/take"} <= here
    assert "/lumensynth/routera/quantize" not in here


def test_the_patch_layout_lays_out_its_routers_and_mixer_and_each_address_answers(host):
    picked_for_the_show(host)
    blob, info = patch_layout(host)
    sends = {m["path"] for _, _, msgs, _, _ in controls(blob) for m in msgs if m["send"]}
    assert {"/lumensynth/routera/take", "/lumensynth/routerb/take", "/lumensynth/mixer/crossfade/norm",
            "/lumensynth/mixer/auto", "/lumensynth/mixer/bypass"} <= sends
    assert {a for a, _, _ in rows(blob)} >= {"/lumensynth/routera/program", "/lumensynth/routera/quantize"}
    assert info["left_out"] == []
    for _, name, msgs, _, _ in controls(blob):
        for m in (m for m in msgs if m["send"]):
            for value in (m["args"][0] if m["args"] else [None]):
                assert host.apply_control_message(m["path"], [] if value is None else [value]), (name, m["path"])
    for address, kind, choices in rows(blob):
        for choice in choices:
            assert host.apply_control_message(address, [sent(kind, choice)]), (address, choice)


def test_the_patch_layouts_controls_that_follow_the_host_find_their_address_in_feedback(host):
    picked_for_the_show(host)
    blob, _ = patch_layout(host)
    fed = dict(host.controls())
    for _, name, msgs, _, _ in controls(blob):
        for m in (m for m in msgs if m["receive"]):
            assert m["path"] in fed, (name, m["path"])


def test_with_a_perform_view_the_patch_layout_is_its_entries_in_order_and_leaves_out_what_has_no_control(host):
    host.apply_edits([{"op": "show_in_perform", "param": ["mixer", "crossfade"], "name": "Fade"},
                      {"op": "show_in_perform", "param": ["routera", "take"]},
                      {"op": "show_in_perform", "param": ["mixer", "bypass"]}])
    blob, info = patch_layout(host)
    assert (info["laid_out"], info["left_out"]) == (2 * len(touchosc_export.BUS_BASICS) + 2, [])  # routera's Take: a basic
    named = [n for t, n, _, _, _ in controls(blob) if t in ("FADER", "BUTTON", "RADIO")]
    # the Perform view's in order, but its first float is the crossfader, along the bottom by Tap
    assert strip(blob) == ["routera_take", "mixer_bypass", TIMING, "tap", "mixer_crossfade"]
    assert named.count("routera_take") == 1                                          # on the strip, not its page too
    assert prop_of("mixer_bypass", "buttonType", blob) == "2"          # on/off, following the host
    labels = [n for n in tree(blob).iter("node") if prop(n, "name") == "mixer_crossfade_name"]
    assert labels and "Fade" in ET.tostring(labels[0], encoding="unicode")


def test_a_take_button_blinks_while_its_take_waits_in_both_layouts(host):
    # scoobiekw/MagicLumenSynth#395: each Take listens to its /pending feedback, read by its script
    picked_for_the_show(host)
    blob, _ = patch_layout(host)
    for layout in (None, blob):
        takes = [(name, msgs, script) for t, name, msgs, _, script in controls(layout)
                 if t == "BUTTON" and name.endswith("_take")]
        assert {n for n, _, _ in takes} == {"routera_take", "routerb_take"}
        for name, msgs, script in takes:
            assert [(m["path"], m["send"], m["receive"]) for m in msgs][1] == \
                (f"/lumensynth/{name[:-5]}/take/pending", False, True)
            assert "onReceiveOSC" in script and "/pending" in script
    host.apply_control_message("/lumensynth/routera/take", [])
    assert dict(host.controls())["/lumensynth/routera/take/pending"] == [1]


# --- The performance instrument on one iPad (scoobiekw/MagicLumenSynth#534)

INSTRUMENT = "Performance instrument: two sides, a crossfader and mirrors"


def no_devices(system, name, options, receives):
    raise LookupError(f"no {system} source in the tests")


@pytest.fixture(scope="module")
def instrument_export(ctx, tmp_path_factory):
    """The instrument's layout and the feedback it is sent, made once for the tests that only read
    them (each instrument host is a full graph's GL textures: one, not one per test)."""
    with Host((W, H), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32",
              folder=str(tmp_path_factory.mktemp("instrument"))) as h:
        h.load_patch(bundled.read(INSTRUMENT))
        h.set_time(0.1)
        h.run_frame()
        blob, _ = instrument_layout(h)
        yield blob, dict(h.controls())


@pytest.fixture
def instrument(ctx, tmp_path):
    with Host((W, H), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(bundled.read(INSTRUMENT))
        h.set_time(0.1)
        h.run_frame()
        yield h


def instrument_layout(h):
    return touchosc_export.for_patch(h.patch(), dict(h.graph.instances), "Performance instrument")


def everything_picked(h):
    """What the old one-page export picked (#398): every Bus router's basics, the Perform view, the
    Groups' Controls (but those marked "on_controller": false, #589); a Matrix's Take only while its Use
    take is on (Routing ▾'s Router pages, GLOSSARY.md)."""
    patch = h.patch()
    out = {tuple(e["param"]) for e in patch["perform"]}
    out |= {tuple(c["param"]) for g in patch["groups"] for c in g["controls"] if groups.on_controller(c)}
    out |= {(i["id"], p) for i in patch["instances"] for p in touchosc_export.basics(h.graph.instances[i["id"]])}
    return {(iid, p) for iid, p in out if p != matrix.TAKE or not matrix.is_matrix(h.graph.instances[iid])
            or h.graph.instances[iid].values.targets.get(matrix.USE_TAKE)}


def coloured(h):
    """What the Colours page plays (#867): the marked colours of what feeds the Source matrix, each with its opacity."""
    fed = {w["from"][0] for w in h.patch()["wires"] if w["to"][0] == "sources"}
    patterns = [i for i in sorted(fed) if h.graph.instances[i].manifest.id == "pattern"]
    return {(i, p) for i in patterns for p in ("color", "background", "background_opacity")}


def pages(blob):
    """Perform's pages, page1, page2, ... (its tab row shows one at a time)."""
    return [n for n in perform_group(blob).findall("children/node")
            if n.get("type") == "GROUP" and prop(n, "name") != f"{TIMING}_panel"]


def top_pages(blob):
    """The master pager's pages beside Perform (the Source panel, Setup): the root's Groups but the top
    bar and its menus (#727)."""
    return [n for n in tree(blob).find("node").findall("children/node")
            if n.get("type") == "GROUP" and prop(n, "name") != "perform" and not is_bar(n)]


def is_bar(n):
    """The top bar or one of its menus (#727)."""
    return prop(n, "name") == "bar" or (prop(n, "name") or "").startswith("menu_")


def bar_kids(blob):
    """The top bar's items, and every menu's: {name: node} (#727)."""
    return {prop(k, "name"): k for n in tree(blob).find("node").findall("children/node") if is_bar(n)
            for k in n.findall("children/node")}


def text_of(n):
    return next(v.findtext("default") for v in n.findall("values/value") if v.findtext("key") == "text")


def tab_row(blob, name="tabs"):
    """A tab row's steps: (text, page name, t, n), as TAB_SCRIPT reads them from its tag: Perform's
    ("tabs"), Setup's ("setup_tabs") or the master pager ("master"); the last two hidden, their texts
    the top bar's and its menus' tiles' (#727), Setup's its bar item's."""
    parent = perform_group(blob) if name == "tabs" else setup_group(blob) if name == "setup_tabs" else tree(blob).find("node")
    tabs = next(n for n in parent.findall("children/node") if prop(n, "name") == name)
    texts = {prop(n, "name"): text_of(n) for n in tree(blob).iter("node") if n.get("type") == "LABEL"}
    texts["master_1"] = texts.get("master_1", "Setup")
    texts.update({f"master_{k + 1}": "Perform" for k, w in enumerate(prop(tabs, "tag").split()[1:]) if w.startswith("perform:")})
    steps = [w.split(":")[:3] for w in prop(tabs, "tag").split()[1:]]
    assert len(steps) == int(prop(tabs, "steps"))
    return [(texts[f"{name}_{k + 1}"], page, int(t), int(n)) for k, (page, t, n) in enumerate(steps)]


def address_of(message):
    return "".join(x.findtext("value") or "" for x in message.findall("path/partial"))


def own_messages(n):
    """A control's messages but MEMORY_SCRIPT's, the receive-only ones at the end that its tag lists."""
    msgs = n.findall("messages/osc")
    if "Remembered values" not in (prop(n, "script") or ""):
        return msgs
    words = (prop(n, "tag") or "").split()
    listed = sum(1 for w in words[1:] if "=" in w for a in w.split("=", 1)[1].split("|") if a != "-")
    return msgs[:len(msgs) - listed]


def played(page):
    """A page's controls, but a wheel and a rocker's buttons: the bar beside them plays their value."""
    return [n for n in page.findall("children/node")
            if n.get("type") in ("FADER", "BUTTON", "RADIO", "XY") and (prop(n, "tag") or "").split()[:1] not in (["targets"], ["wheel"], ["rocker"])]


def paths(n):
    """A control's messages' addresses, but MEMORY_SCRIPT's own (own_messages)."""
    return [address_of(m) for m in own_messages(n)]


def test_the_instrument_fits_one_ipad_with_nothing_dropped_and_under_its_measured_budget(instrument):
    blob, info = instrument_layout(instrument)
    spares = {("sources", "output10"), ("destinations", "output5")}    # the Matrices' spare outputs: nothing to route
    assert info["laid_out"] == len(everything_picked(instrument) - spares | coloured(instrument)) and info["left_out"] == []
    assert info["pages"] == ["A1", "A2", "A FX", "A Kaleido", "B1", "B2", "B FX", "B Kaleido", "Logo", "Mirrors",
                             "FX return", "Composition"]     # as the rig's Resolume tabs, then the FX return, whose
    # level is on the strip (MagicLumenSynth#882); the master's last
    assert info["master"] == ["Setup", "Cam 1", "Cam 2", "PTZ", "Deck 1", "Deck 2", "Clip", "FX", "FX send", "Aux",
                              "Dest", "Colors", "Perform"]       # Aux: the pickers' eighth slot (MagicLumenSynth#882)
    assert info["setup"] == ["UVC Camera 1", "UVC Camera 2", "NDI PTZ", "NDI Phone", "NDI Guest", "Routing settings"]
    assert [text for text, _, _, _ in tab_row(blob)] == info["pages"]
    assert [prop(p, "name") for p in pages(blob) if prop(p, "visible") == "1"] == ["page1"]
    # The budget is measured, not the hand-made rig's 884: on the maintainer's iPad (2026-12-17) this
    # layout with hidden copies of its Perform pages, up to 2,683 nodes (1,218 scripts, 4,160 OSC
    # messages, 4,105 of them receiving feedback), opened, switched tabs, followed a fader both ways
    # and blinked its Takes with no lag. 2,500 keeps a margin under that; past it, measure again
    # (docs/touchosc-style.md, rule 7).
    assert info["controls"] == len(list(tree(blob).iter("node"))) < 2500


def test_a_modules_parameter_marked_off_the_controller_is_nowhere_on_the_layout_but_still_answers(instrument):
    """scoobiekw/MagicLumenSynth#688: an instance's "on_controller": {parameter: false} is a
    Control's flag for a module's own parameter. UVC Camera 1's Brightness has a fader on its
    Setup page and is its first Performance mark on the Source panel: flagged, it has neither, it is
    not counted as left out (that is what didn't fit), and nothing else moves."""
    address = "/lumensynth/uvc1_color/brightness"
    def played(blob):
        return {m["path"].removesuffix("/norm") for _, _, msgs, _, _ in controls(blob) for m in msgs if m["send"]}
    def named(blob):
        return [tag for _, _, _, tag, _ in controls(blob) if address in (tag or "")]
    before, info = instrument_layout(instrument)
    assert address in played(before) and named(before)
    patch = instrument.patch()
    next(i for i in patch["instances"] if i["id"] == "uvc1_color")["on_controller"] = {"brightness": False}
    instrument.load_patch(patch)
    after, info_after = instrument_layout(instrument)
    assert played(after) == played(before) - {address} and not named(after)
    assert info_after["left_out"] == info["left_out"]
    assert instrument.apply_control_message(address, [0.5])
    assert next(i for i in instrument.patch()["instances"] if i["id"] == "uvc1_color")["on_controller"] == {"brightness": False}


def test_a_control_marked_off_the_controller_is_left_off_the_page_but_still_answers(instrument):
    """Kaleidoscope's zoom, rotate, source position, source spin, ratio and polar stay Controls
    (#589) but have no fader: the rig's Texture pad is the source's stretch instead, and its page
    has no Ratio or Polar."""
    blob, _ = instrument_layout(instrument)
    off = [c["param"] for g in instrument.patch()["groups"] for c in g["controls"] if not groups.on_controller(c)]
    assert {pid for _, pid in off} == {"zoom", "rotate", "source_x", "source_y", "source_spin", "ratio", "polar"}
    laid_out = {m["path"] for _, _, msgs, _, _ in controls(blob) for m in msgs}
    for iid, pid in off:
        address = touchosc_export.PARAM_ADDRESS.format(instance=iid, param=pid)
        assert not any(p == address or p.startswith(address + "/") for p in laid_out), address
        assert instrument.apply_control_message(address, [0.5]), address
    texture = [c["param"] for g in instrument.patch()["groups"] for c in g["controls"] if c["id"].startswith("kaleido_texture")]
    assert {pid for _, pid in texture} == {"source_zoom_x", "source_zoom_y"} and len(texture) == 4
    for iid, pid in texture:                            # on the page, where the rig's Texture pad is
        address = touchosc_export.PARAM_ADDRESS.format(instance=iid, param=pid)
        assert any(p.startswith(address + "/") or p == address for p in laid_out), address


def test_every_control_of_the_instrument_layout_addresses_something_in_the_patch(instrument):
    """Every message any control can send (whichever Group a shared page plays) is one the patch
    answers, and every one it follows is in feedback."""
    blob, _ = instrument_layout(instrument)
    fed = dict(instrument.controls())
    for _, name, msgs, _, _ in controls(blob):
        for m in msgs:
            if m["receive"]:
                assert m["path"] in fed, (name, m["path"])
            if m["send"]:
                for v in (m["args"][0] if m["args"] else [None]):
                    assert instrument.apply_control_message(m["path"], [] if v is None else [v]), (name, m["path"])
    for address, kind, choices in rows(blob):
        assert address in fed, address
        for choice in choices:
            assert instrument.apply_control_message(address, [sent(kind, choice)]), (address, choice)


def test_one_set_of_controls_follows_the_tab_row_across_the_sides_chains(instrument):
    """A1, A2, B1 and B2 are one page (the chain each side's source pickers feed): each control has
    a block of messages per tab, side A's first chain's enabled until a tab (TAB_SCRIPT) points it
    elsewhere; A FX and B FX share another page the same way. Resolume's /selected, in the layout."""
    blob, _ = instrument_layout(instrument)
    tabs = tab_row(blob)
    chain = {(text, t, n) for text, page, t, n in tabs if page == tabs[0][1]}
    assert chain == {("A1", 1, 4), ("A2", 2, 4), ("B1", 3, 4), ("B2", 4, 4)}
    fx = {(text, t, n) for text, page, t, n in tabs if page == tabs[2][1]}
    assert fx == {("A FX", 1, 2), ("B FX", 2, 2)}
    page = pages(blob)[0]
    addresses = []
    for n in played(page):
        if prop(n, "name").endswith("_picker"):         # a dropdown's button: its label and panel play
            continue
        msgs = own_messages(n)
        assert len(msgs) % 4 == 0 and "onReceiveNotify" in prop(n, "script"), prop(n, "name")
        quarter = len(msgs) // 4
        tag = prop(n, "tag") or ""                      # one the first tab lacks: all off (layer 2's blend mode)
        first = (tag.split()[1].split("|")[0] != "-") if n.get("type") == "RADIO" else tag[:1] != "0"
        labels = [paths(n)[k].endswith("/labels") for k in range(len(msgs))]    # a Router's inputs' labels: every
        expected = ["1" if first else "0"] * quarter + ["0"] * 3 * quarter       # Group's heard (#526)
        assert [m.findtext("enabled") for m in msgs] == ["1" if lab else e for lab, e in zip(labels, expected)], prop(n, "name")
        if first:                                       # a missing target's block repeats another's address
            addresses.append(paths(n))
    assert len(addresses) > 10
    flat = {a for ps in addresses for a in ps}
    assert {"/lumensynth/side_a_src1/program", "/lumensynth/side_a_src2/take",
            "/lumensynth/side_b_src1/preview", "/lumensynth/side_b_src2/take"} <= flat
    for ps in addresses:                                # block 3 is block 1 with side_b for side_a
        quarter = len(ps) // 4
        assert [p.replace("/side_a", "/side_b") for p in ps[:quarter]] == ps[2 * quarter:3 * quarter]
    assert not any(a.startswith("/lumensynth/side_a_blend/crossfade") for a in flat)   # on the strip instead


def setup_group(blob):
    return next(n for n in tree(blob).find("node").findall("children/node") if prop(n, "name") == "setup")


def setup_pages(blob):
    """Setup's pages (the inputs', Routing's), under its own tab row."""
    return [n for n in setup_group(blob).findall("children/node") if n.get("type") == "GROUP"]


def nest_page(blob):
    """The Source panel (#548): the master row's Group its slot tabs share."""
    page = tab_row(blob, "master")[1][1]
    return next(n for n in tree(blob).find("node").findall("children/node") if prop(n, "name") == page)


def test_the_master_pager_is_setup_the_slots_and_perform_picked_from_the_top_bar(instrument):
    """The master pager's steps: Setup, then as the rig's Nest One, Nest Two, ...: a step per output
    of the Source matrix (its label), sharing the Source panel, then the Destinations Matrix's own page
    (#632; its short label), the Colours page (#867), then Perform, shown at the start. Hidden (#727): the top bar picks them."""
    blob, _ = instrument_layout(instrument)
    top = tab_row(blob, "master")
    slots = ["Cam 1", "Cam 2", "PTZ", "Deck 1", "Deck 2", "Clip", "FX", "FX send", "Aux"]
    assert [text for text, _, _, _ in top] == ["Setup"] + slots + ["Dest", "Colors", "Perform"]
    assert [(t, n) for _, _, t, n in top[1:10]] == [(t, 9) for t in range(1, 10)] and len({p for _, p, _, _ in top[1:10]}) == 1
    root = tree(blob).find("node")
    radio = next(n for n in root.findall("children/node") if prop(n, "name") == "master")
    shown = int(next(v.findtext("default") for v in radio.findall("values/value") if v.findtext("key") == "x"))
    assert top[shown][1] == "perform" and prop(perform_group(blob), "visible") != "0"
    assert prop(nest_page(blob), "visible") == "0" and prop(setup_group(blob), "visible") == "0"
    assert prop(radio, "visible") == "0" and prop(radio, "interactive") == "0"
    _, y, _, h = frame(nest_page(blob))
    grid_top = min(frame(n)[1] for n in nest_page(blob).findall("children/node") if n.get("type") == "BUTTON")
    assert y + grid_top >= touchosc_export.TOP_H and y + h <= touchosc_export.SIZE[1] - 16


def test_each_input_has_a_page_of_its_own_under_setup(instrument):
    """As the rig's Blow, Squish and PTZ pages, set up apart: Setup's own tab row picks an input's
    page (nothing shared, no picker to keep in mind) or Routing settings; an input's page holds its own
    Group's controls alone."""
    blob, _ = instrument_layout(instrument)
    tabs = tab_row(blob, "setup_tabs")
    assert [text for text, _, _, _ in tabs] == ["UVC Camera 1", "UVC Camera 2", "NDI PTZ", "NDI Phone", "NDI Guest",
                                                 "Routing settings"]      # the FX return's page: a Perform tab (#882)
    by_name = {prop(p, "name"): p for p in setup_pages(blob)}
    assert set(by_name) == {page for _, page, _, _ in tabs}
    assert [prop(by_name[page], "visible") for _, page, _, _ in tabs] == ["1"] + ["0"] * (len(tabs) - 1)
    ptz = by_name[tabs[2][1]]
    assert frame(ptz) == (0, 0, touchosc_export.SIZE[0], touchosc_export.SETUP_PAGE_H)
    assert frame(setup_group(blob))[1] == touchosc_export.TOP_H
    addresses = {a for n in played(ptz) for a in paths(n)}
    assert "/lumensynth/ndi_ptz_head/pan_speed" in addresses                 # its joystick (#668)
    assert any(a.startswith("/lumensynth/ndi_ptz_color/") for a in addresses)   # and its colour
    assert {a.split("/")[2] for a in addresses} <= set(next(g for g in instrument.patch()["groups"]
                                                            if g["id"] == "ndi_ptz")["members"])   # its own alone
    assert all(len(n.findall("messages/osc")) <= 3 for n in played(ptz))       # one target: no blocks (a row of
    # inputs: its value, its count and its labels)
    routing = addressed(by_name[tabs[-1][1]])          # the Matrix's crosspoints are the Source panel's, not here
    assert not [a for a in routing if "/lumensynth/sources/output" in a]
    assert "/lumensynth/sources/use_take" in routing
    assert "/lumensynth/sources/take" not in routing


# --- The Source panel (scoobiekw/MagicLumenSynth#548)

RIG_GRID = [(20 + 160 * c, 25 + 50 * r, 120, 34) for r in range(5) for c in range(5)]     # the rig's 25, slimmer rows
RIG_FADERS = [(20 + 57 * k, 335, 18, 200) for k in range(14)]                               # the rig's 14 faders


def scaled(f):
    return tuple(float(round(v * touchosc_export.NEST_SCALE)) for v in f)


def nest_kids(blob):
    return {prop(n, "name"): n for n in nest_page(blob).findall("children/node")}


def test_the_nest_grid_is_the_rigs_5x5_named_after_the_sources_and_follows_the_crosspoint(instrument):
    """The 25 buttons where the rig's Nest One has them (its rows slimmer: 34 high on a 50 pitch), one
    per Source (inputs 1-25), named by its label; an empty slot dim and untouchable. Each button
    listens to every slot tab's crosspoint, the first tab's on, and routes its input through the
    tab picked (NEST_BUTTON_SCRIPT), lit while that output shows it."""
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]
    grid = [kids[f"{page}_in{n}"] for n in range(1, 26)]
    assert [frame(b) for b in grid] == [scaled(f) for f in RIG_GRID]
    labels = {n: text_of(kids[f"{page}_in{n}_label"]) for n in range(1, 20)}
    assert [labels[n] for n in (1, 2, 3, 4, 5, 6, 11, 12, 19)] == [
        "UVC Camera 1", "UVC Camera 2", "NDI PTZ", "NDI Phone", "NDI Guest", "Clip 1", "Spiral Bloom", "Shader Tide", "Zone plate"]
    fed = dict(instrument.controls())["/lumensynth/sources/inputs/labels"]
    assert [labels[n] for n in range(1, 20)] == fed[:19]    # the short labels feedback sends (#581): "Rough", not "Rough surface"
    crosspoints = [f"/lumensynth/sources/output{k}" for k in range(1, 10)]
    for n, b in enumerate(grid, 1):
        words = prop(b, "tag").split()
        assert words[:3] == ["|".join(crosspoints), "|".join([str(n)] * 9), "|".join(["0"] * 9)]   # a Source never feeds back
        assert words[4] == f"{n}:26,27,28,29,30"            # grid place n, packed past the Re-entries (#640)
        assert paths(b) == (crosspoints + ["/lumensynth/sources/inputs/labels"] + [a + "/loops" for a in crosspoints]
                            + [a + "/offered" for a in crosspoints])
        assert [m.findtext("enabled") for m in b.findall("messages/osc")] == ["1"] + ["0"] * 8 + ["1"] * 19
        assert prop(b, "script") == touchosc_export.NEST_BUTTON_SCRIPT and prop(b, "interactive") == ("1" if n < 20 else "0")
        assert f"{page}_in{n}_label" in kids                # unwired (20-25): live, dim, unnamed (#651)
    for n in range(1, 20):                              # what a press sends, routed by the host
        assert instrument.apply_control_message("/lumensynth/sources/output4", [n])
        instrument.set_time(0.1 + n / 30)
        instrument.run_frame()
        assert instrument.graph.instances["sources"].values.targets["output4"] == n
    assert dict(instrument.controls())["/lumensynth/sources/output4"] == [19.0]      # the feedback that lights it


def test_the_served_nest_grid_names_each_sources_picture_and_touchosc_never_gets_it(instrument):
    """The served layout's Source panel buttons (#768) carry a THUMB property: each wired input's feeding
    instance, whose thumbnail the web controller draws on the button showing it. A Bus router's input
    fed by a Matrix output names that output, and the Matrix's inputs' pictures (#788): the page shows
    the one it routes. TouchOSC is served the layout without it, exactly the layout it had,
    and a .tosc never has it."""
    h = instrument
    args = (h.patch(), dict(h.graph.instances), "Performance instrument")
    served = touchosc_wire.tree(touchosc_export.xml_for_patch(*args, thumbs=True)[0])
    plain = touchosc_wire.tree(touchosc_export.xml_for_patch(*args)[0])
    assert for_touchosc(served) == plain
    assert for_touchosc(plain) is plain                 # nothing to drop: nothing copied
    assert b"<key><![CDATA[thumb]]>" not in zlib.decompress(instrument_layout(h)[0])
    sources = h.graph.instances["sources"]
    expected = {p.number: sources.wires[p.id][0] for p in sources.manifest.inputs
                if p.id in sources.wires and not matrix.is_matrix(h.graph.instances[sources.wires[p.id][0]])}
    assert len(expected) >= 19
    found = thumbs_of(served)
    page = tab_row(instrument_layout(h)[0], "master")[1][1]
    buttons = {n[0] for n in (find_named(served, f"{page}_in{k}") for k in range(1, 31))}
    assert buttons <= set(found)                        # every grid place and Re-entry
    assert all(found[b] == [expected] for b in buttons)
    rows = [n for n in nodes_of(served) if n[0] in found and n[0] not in buttons]
    assert rows                                         # a Bus router's row of inputs: each tab's own
    for row in rows:
        tag = next(p[2] for p in row[2] if p[1] == "tag").split()
        assert row[1] == touchosc_wire.TYPES["RADIO"] and tag[0] == "inputs"
        routers = [None if a == "-" else a.split("/")[2] for a in tag[1].split("|")]
        assert len(found[row[0]]) == len(routers)
        for pictures, rid in zip(found[row[0]], routers):
            inst = h.graph.instances.get(rid)
            want = {}
            for p in inst.manifest.inputs if inst is not None else []:
                if p.id in inst.wires:                  # a Matrix output: what it routes, from feedback (#788)
                    src, port = inst.wires[p.id]
                    want[p.number] = f"@{src}:{port}" if src == "sources" else src
                    if src == "sources":
                        want.update({f"@sources:{n}": iid for n, iid in expected.items()})
            assert pictures == want, rid
    sides = [found[r[0]] for r in rows if "/lumensynth/side_a_src1/" in next(p[2] for p in r[2] if p[1] == "tag")]
    assert sides and sides[0][0][1] == "@sources:output1"     # the sides' source pickers: Cam 1 ... (#788)


def test_a_pictures_matrix_fed_by_another_names_both_once_and_a_cycle_of_them_ends():
    """#788: an input fed by a Matrix output names that output; the Matrix's inputs' pictures follow
    once, a Matrix behind it too, and two Matrices feeding each other end (the page follows at most
    a few crosspoints). A Matrix with nothing pictured behind it gives none."""
    def inst(iid, wires, is_matrix=False, n=2):
        services = [matrix.SERVICE] if is_matrix else []
        inputs = [SimpleNamespace(id=f"input{k}", number=k) for k in range(1, n + 1)]
        return SimpleNamespace(id=iid, wires=wires, manifest=SimpleNamespace(services=services, inputs=inputs))
    instances = {i.id: i for i in [
        inst("cam", {}), inst("blank", {}, True),
        inst("a", {"input1": ("cam", "picture"), "input2": ("b", "output1")}, True),
        inst("b", {"input1": ("a", "output2")}, True),
        inst("side", {"input1": ("a", "output1"), "input2": ("blank", "output1")})]}
    assert touchosc_export.thumb_word(instances["side"], instances) == \
        "1=@a:output1 @a:1=cam @a:2=@b:output1 @b:1=@a:output2"


def nodes_of(root):
    yield root
    for c in root[5]:
        yield from nodes_of(c)


def find_named(root, name):
    stack = [root]
    while stack:
        n = stack.pop()
        if any(p[1] == "name" and p[2] == name for p in n[2]):
            return n
        stack += n[5]
    raise KeyError(name)


def test_an_empty_nest_place_is_live_and_wakes_when_a_source_is_wired_there(instrument):
    """An input with nothing wired in at export (#651) still gets a scripted button on the Source
    panel: dim and untouchable, its label empty but there, listening to every slot tab's crosspoint
    and to the Matrix's /inputs/labels, its tag carrying the colour it wakes in. Feedback names an
    unwired input by its number, which the script reads as empty; wire a Source there and feedback
    names it, as the layout made now does, and a press's message routes it."""
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]
    b, wired = kids[f"{page}_in20"], kids[f"{page}_in1"]
    assert prop(b, "interactive") == "0" and colour_of(b) == touchosc_export.NEST_EMPTY
    assert text_of(kids[f"{page}_in20_label"]) == ""
    assert paths(b) == paths(wired) and prop(b, "script") == prop(wired, "script")
    wake = tuple(round(float(c), 2) for c in prop(b, "tag").split()[3].split(","))
    assert wake == colour_of(wired) != colour_of(b)     # it wakes in the tab's colour
    script = prop(b, "script")
    assert "self.interactive = on" in script and "text ~= tostring(input)" in script and "if not wired() then return end" in script
    assert "if input == nil or input < 1 then return false end" in script      # a tab's input 0: filtered out (#640), empty
    assert "local given = tonumber(inputs[active] or inputs[1])" in script      # the input this place routes, per slot tab
    labels = "/lumensynth/sources/inputs/labels"
    fed = dict(instrument.controls())[labels]
    assert fed[19] == "20"                              # an unwired input: its number, so the place stays dim
    instrument.add_wire(("gen_plasma", "picture"), ("sources", "input20"))
    instrument.set_time(0.2)
    instrument.run_frame()
    fed = dict(instrument.controls())[labels]
    assert fed[19] not in ("", "20")                    # wired: named, so the place wakes
    blob, _ = instrument_layout(instrument)
    kids = nest_kids(blob)
    assert text_of(kids[f"{page}_in20_label"]) == fed[19] and prop(kids[f"{page}_in20"], "interactive") == "1"
    assert instrument.apply_control_message("/lumensynth/sources/output4", [20])        # what a press sends
    instrument.set_time(0.3)
    instrument.run_frame()
    assert instrument.graph.instances["sources"].values.targets["output4"] == 20


def test_a_nest_place_relabels_from_feedback(instrument):
    """A Source replaced or renamed in a place relabels its button with no export (#651): the
    script names it from the Matrix's /inputs/labels feedback, which follows both."""
    script = touchosc_export.NEST_BUTTON_SCRIPT
    assert 'string.match(addresses[1], "^(.*)/[^/]*$") .. "/inputs/labels"' in script
    assert "label.values.text = on and known[input]" in script and "local known = names or given_names" in script
    labels = "/lumensynth/sources/inputs/labels"
    before = dict(instrument.controls())[labels][5]
    instrument.add_wire(("gen_plasma", "picture"), ("sources", "input6"))      # replaced
    instrument.set_time(0.2)
    instrument.run_frame()
    replaced = dict(instrument.controls())[labels][5]
    assert replaced != before and replaced == dict(instrument.controls())[labels][12]     # Plasma's, as input 13's
    assert instrument.apply_control_message("/lumensynth/gen_plasma/short_label", ["Goo"])  # renamed
    instrument.set_time(0.3)
    instrument.run_frame()
    assert dict(instrument.controls())[labels][5] == "Goo"


def test_the_re_entries_row_keeps_live_places_up_to_the_grids_width(instrument):
    """The Re-entries' row (#651): the inputs after the grid that are wired, and the next ones up
    to the grid's width, in order, every place live and where the row had them; none wired, a row
    of empty places that a Re-entry wired later wakes."""
    blob, _ = instrument_layout(instrument)
    page = tab_row(blob, "master")[1][1]
    frames = {n: frame(nest_kids(blob)[f"{page}_in{n}"]) for n in range(26, 31)}
    for n in (27, 29):
        instrument.remove_wire(("sources", f"input{n}"))
    instrument.set_time(0.2)
    instrument.run_frame()
    kids = nest_kids(instrument_layout(instrument)[0])
    assert {n: frame(kids[f"{page}_in{n}"]) for n in range(26, 31)} == frames and f"{page}_in31" not in kids
    assert [prop(kids[f"{page}_in{n}"], "interactive") for n in range(26, 31)] == ["1", "0", "1", "0", "1"]
    assert [text_of(kids[f"{page}_in{n}_label"]) for n in (27, 29)] == ["", ""]
    for n in (26, 28, 30):
        instrument.remove_wire(("sources", f"input{n}"))
    instrument.set_time(0.3)
    instrument.run_frame()
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]       # fewer pages before it now
    assert {n: frame(kids[f"{page}_in{n}"]) for n in range(26, 31)} == frames
    assert all(prop(kids[f"{page}_in{n}"], "script") == touchosc_export.NEST_BUTTON_SCRIPT
               and prop(kids[f"{page}_in{n}"], "interactive") == "0" for n in range(26, 31))


def test_the_re_entries_sit_under_the_grid_and_take_a_hold_where_they_feed_back(instrument):
    """Side A, Side B, Composition, Mirrors and FX return (inputs 26-30) in a row under the grid,
    in its columns, over the faders where the rig has them. Routing one back into what feeds it
    takes a hold (#553), on every slot: each feeds the sides, and FX send may route a side to the
    FX chain later (the export counts any route, matrix.feedback's every_route), so FX return too."""
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]
    row = [kids[f"{page}_in{n}"] for n in range(26, 31)]
    assert [text_of(kids[f"{page}_in{n}_label"]) for n in range(26, 31)] == ["Side A", "Side B", "Composition", "Mirrors",
                                                                             "FX return"]
    y = round((25 + 5 * 50) * touchosc_export.NEST_SCALE)
    assert [frame(b) for b in row] == [(x, float(y), w, h) for x, _, w, h in (scaled(f) for f in RIG_GRID[:5])]
    assert y + frame(row[0])[3] < scaled(RIG_FADERS[0])[1]
    holds = {n: prop(kids[f"{page}_in{n}"], "tag").split()[2].split("|") for n in range(26, 31)}
    assert holds == {n: ["0.6"] * 9 for n in range(26, 31)}
    assert all(f"{page}_in{n}_ring" in kids and f"{page}_in{n}_loop" in kids for n in range(26, 31))
    assert not instrument.apply_control_message("/lumensynth/sources/output8", [30])        # a tap's plain set: refused
    assert instrument.apply_control_message(*touchosc_export.confirmed("/lumensynth/sources/output8", 30))


def test_every_nest_place_has_a_ring_and_a_loop_mark_shown_only_where_it_holds(instrument):
    """#660: a ring and a loop mark for each grid and Re-entries place, hidden where it takes no
    hold at export, so a place that feeds back later can show them; and the same nodes whether a
    Re-entry is wired or not, so a served layout changes by updates alone (#651)."""
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]
    for n in range(1, 31):
        ring, mark = kids[f"{page}_in{n}_ring"], kids[f"{page}_in{n}_loop"]
        shown = "1" if n > 25 else "0"                  # the Re-entries feed back; a Source never does
        assert prop(ring, "visible") == shown and prop(mark, "visible") == shown, n
        assert prop(ring, "interactive") == "0" and text_of(mark) == touchosc_export.LOOP_MARK
    names = set(kids)
    instrument.remove_wire(("sources", "input27"))
    instrument.set_time(0.2)
    instrument.run_frame()
    kids = nest_kids(instrument_layout(instrument)[0])
    assert set(kids) == names                           # nothing added or taken away
    assert prop(kids[f"{page}_in27_ring"], "visible") == "0" and prop(kids[f"{page}_in27_loop"], "visible") == "0"
    assert prop(kids[f"{page}_in27"], "tag").split()[2] == "|".join(["0"] * 9)


def test_feedback_lists_each_crosspoints_feedback_inputs_as_the_wires_change(instrument):
    """#660: after each Matrix output's crosspoint address, /loops lists the inputs that, routed
    there, feed back (matrix.feedback, counting any route as the export does), an empty message
    where none does. Unwire a Re-entry and it leaves every output's list; wire it again and it is
    back, with no export, so the Source panel's place takes its hold."""
    crosspoints = [f"/lumensynth/sources/output{k}" for k in range(1, 10)]
    loops = matrix.feedback(instrument.graph.instances["sources"], instrument.graph.instances, every_route=True)
    fed = dict(instrument.controls())
    assert all(fed[a + "/loops"] == loops.get(f"output{k}", []) for k, a in enumerate(crosspoints, 1))
    assert fed[crosspoints[0] + "/loops"] == [26, 27, 28, 29, 30]
    assert all(fed[f"/lumensynth/destinations/output{k}/loops"] == [] for k in range(1, 6))     # nothing feeds back there
    assert instrument.resolve(crosspoints[0] + "/loops") is None       # feedback only: not a value to set
    source = tuple(instrument.graph.instances["sources"].wires["input27"])
    instrument.remove_wire(("sources", "input27"))
    instrument.set_time(0.2)
    instrument.run_frame()
    fed = dict(instrument.controls())
    assert all(27 not in fed[a + "/loops"] for a in crosspoints) and 26 in fed[crosspoints[0] + "/loops"]
    instrument.add_wire(source, ("sources", "input27"))
    instrument.set_time(0.3)
    instrument.run_frame()
    fed = dict(instrument.controls())
    assert all(27 in fed[a + "/loops"] for a in crosspoints[:8])


def test_a_re_entry_wired_after_export_takes_its_hold_from_feedback(instrument):
    """#660: a Re-entry wired into a place left empty at export: its button listens to each slot
    tab's /loops, and NEST_BUTTON_SCRIPT takes the hold from it, its input among those listed
    (HOLD_SECONDS), so it shows its ring and mark and, held, sends the confirmed form the host
    takes; a tap's plain set is refused. Before that feedback comes, the tag's holds."""
    source = tuple(instrument.graph.instances["sources"].wires["input27"])
    instrument.remove_wire(("sources", "input27"))
    instrument.set_time(0.2)
    instrument.run_frame()
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]
    b = kids[f"{page}_in27"]
    crosspoints = [f"/lumensynth/sources/output{k}" for k in range(1, 10)]
    assert prop(b, "interactive") == "0" and prop(b, "tag").split()[2] == "|".join(["0"] * 9)    # empty, no hold
    assert paths(b)[-18:-9] == [a + "/loops" for a in crosspoints]
    assert all(m.findtext("enabled") == "1" for m in b.findall("messages/osc")[-18:])   # every tab's, whichever is picked
    script = prop(b, "script")
    assert f"local HOLD = {touchosc_export.HOLD_SECONDS}" in script
    assert 'looping[string.lower(a .. "/loops")] = t' in script
    assert "if fed ~= nil then return fed[input] and HOLD or 0 end" in script     # from feedback, else the tag's
    assert "loops[t] = fed" in script and "if t == active then show() end" in script
    instrument.add_wire(source, ("sources", "input27"))
    instrument.set_time(0.3)
    instrument.run_frame()
    fed = dict(instrument.controls())
    assert all(27 in fed[a + "/loops"] for a in crosspoints)               # what the script takes its hold from
    assert not instrument.apply_control_message(crosspoints[3], [27])       # a tap's plain set: refused
    assert instrument.apply_control_message(*touchosc_export.confirmed(crosspoints[3], 27))      # held: routed
    xy = touchosc_export.XY_SOURCE_SCRIPT           # the Destinations page's sources: the same, punch going back
    assert xy.count('self.parent:notify("back")') == 2 and "loops[t] = fed" in xy


def camera_panel(blob):
    """The Source panel's panel of the PTZ input's camera: (its number, its GROUP)."""
    n = next(k for k in nest_kids(blob) if re.search(r"_camera\d+$", k))
    return int(n.rsplit("_camera", 1)[1]), nest_kids(blob)[n]


def test_the_ptz_inputs_nest_controls_are_its_setup_pages_head_without_the_name(instrument):
    """The maintainer's choice: the camera's controls on the Source panel are those of its Setup page's
    head, of the same kinds in the same places from the left, on a card with no name over it; its
    presets as buttons 1-8 beside it (PRESET_SCRIPT: a tap recalls, a hold stores) in place of Setup's
    Preset and Recall. None of its Group's colour or geometry. No control overlaps another."""
    blob, _ = instrument_layout(instrument)
    kids, page, h, head = nest_kids(blob), tab_row(blob, "master")[1][1], instrument, "/lumensynth/ndi_ptz_head"
    ptz, panel = camera_panel(blob)
    assert [k for k in kids if re.search(r"_camera\d+$", k)] == [f"{page}_camera{ptz}"] and ptz == 3

    def controls(group):                            # its head's, (kind, what it plays), from the left
        own = [n for n in played(group) if any(a.startswith(head + "/") for a in paths(n))]
        return [(n.get("type"), tuple(paths(n))) for n in sorted(own, key=lambda n: (frame(n)[1] // 60, frame(n)[0]))]
    setup = {prop(p, "name"): p for p in setup_pages(blob)}[tab_row(blob, "setup_tabs")[2][1]]
    apart = {(f"{head}/preset/norm",), (f"{head}/recall",)}
    assert controls(panel) == [c for c in controls(setup) if c[1] not in apart] and len(controls(panel)) == 8
    for group in (panel, setup):                    # its four exposure modes: a dropdown, on both
        assert any((prop(n, "name") or "").endswith("_exposure_picker") for n in group.findall("children/node"))
    assert {a.split("/")[2] for n in played(panel) for a in paths(n)} == {"ndi_ptz_head"}
    assert "Head" not in [text_of(n) for n in panel.findall("children/node") if n.get("type") == "LABEL"]
    pad = next(n for n in played(panel) if n.get("type") == "XY")
    assert touchosc_export.JOYSTICK_SCRIPT in prop(pad, "script")
    assert all(m.findtext("send") == "0" and m.findtext("receive") == "0" for m in pad.findall("messages/osc"))
    # beside it, the preset buttons
    buttons = [kids[f"{page}_preset{k}"] for k in range(1, touchosc_export.NEST_PRESETS + 1)]
    assert f"{page}_preset{touchosc_export.NEST_PRESETS + 1}" not in kids
    assert all(frames_at(b).keys() == {ptz} for b in buttons)
    x, y, pw, ph = frame(panel)
    card = next(frame(n) for n in panel.findall("children/node") if prop(n, "name").endswith("_card"))
    assert card[0] >= 0 and card[1] >= 0 and card[0] + card[2] <= pw and card[1] + card[3] <= ph
    boxes = [frames_at(b)[ptz] for b in buttons]
    assert all(bw >= touchosc_export.BUTTON and bh >= touchosc_export.BUTTON for _, _, bw, bh in boxes)
    grid = [frame(n) for k, n in kids.items() if re.match(rf"^{page}_in\d+$", k)]
    everything = grid + [(x, y, pw, ph)] + boxes      # its frame too: over the grid it could take its touches
    assert not any(overlap(a, b) for i, a in enumerate(everything) for b in everything[i + 1:])
    assert all(x >= 0 and x + w <= touchosc_export.SIZE[0] and y + bh <= touchosc_export.NEST_H for x, y, w, bh in everything)
    assert all(card[0] <= x and card[1] <= y and x + w <= card[0] + card[2] and y + bh <= card[1] + card[3]
               for x, y, w, bh in map(frame, played(panel)))
    assert [text_of(kids[f"{page}_preset{k}_label"]) for k in range(1, 9)] == [str(k) for k in range(1, 9)]
    for k, b in enumerate(buttons, 1):
        tag = prop(b, "tag").split("\n")
        assert tag[-1] == f"preset {k}" and f"{ptz}={head}" in tag[1:-1]
        assert prop(b, "script") == touchosc_export.PRESET_SCRIPT
        assert [address_of(m) for m in b.findall("messages/osc")] == [w.split("=")[0] for w in tag[0].split()]
    assert h.apply_control_message(f"{head}/recall", [3.0])             # a tap: preset 3, recalled
    assert h.graph.values(h.graph.instances["ndi_ptz_head"])["preset"] == 3
    assert h.apply_control_message(f"{head}/store", [5.0])              # a hold: preset 5, stored
    assert h.graph.values(h.graph.instances["ndi_ptz_head"])["preset"] == 5


def test_routing_another_source_leaves_the_ptz_panel_itself_as_it_was(instrument):
    """A group that changed is served as the whole layout again (served_layout.py): the routes the
    layout was made with are on a control beside the panel, so a rename after routing another
    source still goes as an update of a few controls."""
    before = touchosc_wire.tree(zlib.decompress(instrument_layout(instrument)[0]))
    ptz = camera_panel(instrument_layout(instrument)[0])[0]
    matrix = next(i for i in instrument.graph.instances.values() if i.manifest.id == "matrix")
    for port in [p for p in matrix.values.targets if str(p).startswith("out")]:
        instrument.apply_control_message(f"/lumensynth/{matrix.id}/{port}", [float(ptz)])
    instrument.set_time(0.2)
    instrument.run_frame()
    after = touchosc_wire.tree(zlib.decompress(instrument_layout(instrument)[0]))
    changed = touchosc_wire.changed(before, after)
    assert changed and not any(n[5] for n in changed)


def test_a_ptz_camera_with_more_controls_than_fit_keeps_its_faders_tall(instrument):
    """The panel holds as many of the Group's camera Controls as leave its faders usable, those
    marked for performance first; the rest are on the Setup page."""
    marked = {a for n in played(camera_panel(instrument_layout(instrument)[0])[1]) for a in paths(n)}
    patch = instrument.patch()
    group = next(g for g in patch["groups"] if any(c["param"][0] == "ndi_ptz_head" for c in g["controls"]))
    has = {c["param"][1] for c in group["controls"] if c["param"][0] == "ndi_ptz_head"}
    more = [{"id": f"more_{p.id}", "name": p.name or p.id, "param": ["ndi_ptz_head", p.id]}
            for p in instrument.graph.instances["ndi_ptz_head"].manifest.parameters
            if p.type in touchosc_export.CONTROLS and p.id not in has]
    group["controls"] = more + group["controls"]
    instrument.load_patch(patch)
    _, panel = camera_panel(instrument_layout(instrument)[0])
    w, h = frame(panel)[2:]
    assert marked <= {a for n in played(panel) for a in paths(n)}
    assert all(frame(n)[3] >= touchosc_export.MIN_BODY for n in played(panel) if n.get("type") == "FADER")
    assert all(frame(n)[3] >= touchosc_export.MIN_BODY - touchosc_export.HEAD_H for n in played(panel) if n.get("type") == "XY")
    assert all(x >= 0 and y >= 0 and x + bw <= w and y + bh <= h for x, y, bw, bh in map(frame, panel.findall("children/node")))


def test_a_ptz_groups_nest_controls_need_no_performance_marks(instrument):
    """A patch saved before its PTZ head's parameters were marked for performance has them on the
    Source panel as on its Setup page all the same, and none of its colour's or geometry's marked ones."""
    patch = instrument.patch()
    for i in patch["instances"]:
        if i["id"].startswith("ndi_ptz"):
            i.pop("performance", None)
    instrument.load_patch(patch)
    ptz, panel = camera_panel(instrument_layout(instrument)[0])
    assert {a.split("/")[2] for n in played(panel) for a in paths(n)} == {"ndi_ptz_head"} and len(played(panel)) == 9


def placed(script, tag, enabled, parts):
    """A Source panel control's script run with a frame, and parts (<name><suffix>) with frames of their own."""
    c = Control(script, tag, enabled)
    c.lua.execute("self.name = 'c'; self.visible = true; self.frame = {x = 0, y = 0, w = 0, h = 0}; parts = {}")
    for suffix in parts:
        c.lua.execute(f"parts['c{suffix}'] = {{visible = true, values = {{}}, frame = {{x = 0, y = 400, w = 0, h = 25}}}}")
    c.lua.execute("self.parent = {findByName = function(_, n) return parts[n] end}")
    return c


def frame_of(c, name=None):
    f = c.lua.eval(f"parts['{name}'].frame" if name else "self.frame")
    return tuple(float(f[k]) for k in "xywh")


def route(c, crosspoint, n):
    c.g.onReceiveOSC(c.lua.eval(f"{{'{crosspoint}', {{{{value = {n}}}}}}}"))


def test_a_ptz_cameras_zoom_and_focus_are_rockers(instrument):
    """On the Source panel's panel and the Setup page the PTZ head's zoom and focus positions are
    rockers (ROCKER_SCRIPT): + over \u2212, each a button's size, a press 2 % of the zoom's range or 0.5 %
    of the focus's, a held zoom again no faster than its lens goes, a held focus once, and the value's bar at their side. No other control of the layout is one, and none a wheel."""
    pytest.importorskip("lupa.lua51")
    blob, _ = instrument_layout(instrument)
    head, xml = "/lumensynth/ndi_ptz_head", tree(blob)
    assert not any(touchosc_export.WHEEL_SCRIPT in (prop(n, "script") or "") for n in xml.iter("node"))
    buttons = [n for n in xml.iter("node") if touchosc_export.ROCKER_SCRIPT in (prop(n, "script") or "")]
    beside = {id(n): {prop(m, "name"): m for m in group} for group in xml.iter("children") for n in group}
    plays = []
    for up in (n for n in buttons if prop(n, "name").endswith("_up")):
        name, those = prop(up, "name").removesuffix("_up"), beside[id(up)]
        value, down = those[name], those[name + "_down"]
        step, again = ("0.005", 0) if name.endswith("_focus") else ("0.02", 250)     # sharp is a finer thing to find than a framing
        assert prop(up, "tag") == f"rocker {name} {step} {again}" and prop(down, "tag") == f"rocker {name} -{step} {again}"
        assert not up.findall("messages/osc") and not down.findall("messages/osc")
        assert prop(value, "interactive") == "0" and all(m.findtext("send") == "1" for m in value.findall("messages/osc"))
        (x, y, w, h), (dx, dy, dw, dh), (bx, by, _, bh) = frame(up), frame(down), frame(value)
        assert min(w, h, dw, dh) >= touchosc_export.BUTTON and dx == x and y + h <= dy      # up over down
        assert x + w < bx and (by, by + bh) == (y, dy + dh)                                 # their value's bar at their side
        plays += paths(value)
    assert len(buttons) == 8 and sorted(plays) == [f"{head}/focus/norm"] * 2 + [f"{head}/zoom/norm"] * 2
    assert not any("focus_speed" in a for n in xml.iter("node") for a in paths(n))


def test_a_ptz_cameras_focus_rocker_says_auto_while_the_camera_focuses(instrument):
    """scoobiekw/MagicLumenSynth#865: focus is set by hand in manual alone, so in auto a shade with
    AUTO on it lies over the rocker, clear of its name; it lets touches through."""
    def shades():
        xml = tree(instrument_layout(instrument)[0])
        return [n for n in xml.iter("node") if touchosc_export.AUTO_SCRIPT in (prop(n, "script") or "")], xml
    found, xml = shades()
    mode = "/lumensynth/ndi_ptz_head/focus_mode"
    assert [prop(n, "tag") for n in found] == [f"auto:{mode}=1"] * 2 and all(paths(n) == [mode] for n in found)
    assert all(prop(n, "visible") == "1" and prop(n, "interactive") == "0" for n in found)
    names = {prop(n, "name"): n for n in xml.iter("node")}
    for n in found:
        base = prop(n, "name").removesuffix("_auto")
        assert text_of(names[base + "_auto_label"]) == "AUTO" and not overlap(frame(n), frame(names[base + "_name"]))
        x, y, w, h = frame(names[base + "_up"])
        assert frame(n)[:2] == (x, y) and frame(n)[2] > w
    instrument.apply_control_message(mode, ["manual"])
    instrument.set_time(0.2)
    instrument.run_frame()
    assert [prop(n, "visible") for n in shades()[0]] == ["0", "0"]


def test_the_nest_pads_and_presets_move_to_the_place_of_the_input_routed(instrument):
    """NEST_FADER_SCRIPT and PRESET_SCRIPT run as TouchOSC runs them: when the first tab's output
    routes another input, an XY pad moves to that input's frame (its tag's "at" line), its name
    under it, and a preset button to its PTZ camera's, its ring centred on it and its label on it."""
    pytest.importorskip("lupa.lua51")
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]
    cam1 = "/lumensynth/sources/output1"
    pad = kids[f"{page}_xy1"]
    at = frames_at(pad)
    assert len(set(at.values())) > 2                                    # it moves: inputs' faders differ
    c = placed(prop(pad, "script"), prop(pad, "tag"), [m.findtext("enabled") == "1" for m in pad.findall("messages/osc")],
               ["_name"])
    for n in sorted(at, key=lambda n: at[n][0]):
        route(c, cam1, n)
        assert frame_of(c) == at[n] and c.self.visible
        x, _, w, _ = at[n]
        assert frame_of(c, "c_name") == (x, 400.0, w, 25.0)
    preset = kids[f"{page}_preset1"]
    (ptz, f), = frames_at(preset).items()
    c = placed(touchosc_export.PRESET_SCRIPT, prop(preset, "tag"), [True] * 8, ["_ring", "_label"])
    route(c, cam1, 1)
    assert not c.self.visible
    route(c, cam1, ptz)
    assert c.self.visible and frame_of(c) == f and frame_of(c, "c_label") == f
    x, y, w, h = f
    side = max(8, min(w, h) - 8)
    assert frame_of(c, "c_ring") == (x + (w - side) // 2, y + (h - side) // 2, side, side)


def test_the_faders_follow_what_the_output_routes(instrument):
    """Under the grid the rig's faders and, at their right, an XY pad per X and Y pair (#568), each
    one block per Matrix input: that input's parameter (a pad's X and Y) in its place among those
    marked for performance (a Group's: its marked Controls). The block of the input the first tab's
    output shows is on; the crosspoint's feedback switches it (NEST_FADER_SCRIPT), and every block's
    address is one the patch answers."""
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]
    fed, h = dict(instrument.controls()), instrument
    bloom_inst = h.graph.instances["gen_spiral_bloom"]                       # on Deck 1 (input 11)
    marked = [(bloom_inst.manifest.parameter(pid).name, (bloom_inst, bloom_inst.manifest.parameter(pid)))
              for pid in h.performance_marked("gen_spiral_bloom")]
    bloom_faders, bloom_pads = touchosc_export.nest_items(marked)
    assert [p.id for _, (_, p) in bloom_faders] == ["zoom", "rot", "warp", "decay", "speed", "audio"]
    assert [(a[1][1].id, b[1][1].id) for a, b in bloom_pads] == [("dx", "dy"), ("sx", "sy")]
    n_faders = len([k for k in kids if k.startswith(f"{page}_fader") and not k.endswith("_name")])
    n_pads = len([k for k in kids if k.startswith(f"{page}_xy") and not k.endswith("_name")])
    assert (n_faders, n_pads) == (12, 2)                # Side A's 12 faders and 2 pads (the rig's 14, a pad one), the most any input plays
    faders = [kids[f"{page}_fader{k}"] for k in range(1, n_faders + 1)]
    pads = [kids[f"{page}_xy{k}"] for k in range(1, n_pads + 1)]
    _, _, fader_frames, _, _, _ = touchosc_export.nest_frames(5, n_faders, n_pads)
    assert [frame(f) for f in faders] == [tuple(map(float, f)) for f in fader_frames]
    assert all(frame(p) == frames_at(p)[1] for p in pads if 1 in frames_at(p))     # where Cam 1's output puts them
    crosspoints = [f"/lumensynth/sources/output{k}" for k in range(1, 10)]
    routed = {k: int(h.graph.instances["sources"].values.targets[f"output{k}"]) for k in range(1, 10)}
    for k, f in enumerate(faders + pads):
        per = 2 if f.get("type") == "XY" else 1
        lines = prop(f, "tag").split("\n")
        assert lines[0].split()[k == 0:] == [f"{a}={routed[t]}" for t, a in enumerate(crosspoints, 1)]
        assert lines[-1].startswith("reset:")              # DOUBLE_TAP_SCRIPT's, last (#652)
        blocks = [(int(n), text) for n, text in (line.split("=", 1) for line in lines[1:-1]
                                                 if re.match(r"^\d+=", line))]   # not a joystick's (#668) or at's
        msgs = f.findall("messages/osc")
        assert len(msgs) == per * len(blocks) + 9 and paths(f)[per * len(blocks):] == crosspoints
        on = [n for (n, _), m in zip(blocks, msgs[::per]) if m.findtext("enabled") == "1"]
        assert on == ([1] if 1 in dict(blocks) else [])                       # Cam 1's output shows input 1
        for m in msgs[:per * len(blocks)]:
            path = "".join(p.findtext("value") for p in m.findall("path/partial"))
            assert path in fed and h.apply_control_message(path, [0.5]), path
        if per == 1 and k < len(bloom_faders):
            text, (_, p) = bloom_faders[k]
            assert dict(blocks)[11] == text and f"/lumensynth/gen_spiral_bloom/{p.id}/norm" in paths(f)
    assert dict(line.split("=", 1) for line in prop(pads[0], "tag").split("\n")[1:-1] if "=" in line)["11"] == "Move x / Move y"
    names = [text_of(kids[f"{page}_fader{k}_name"]) for k in range(1, n_faders + 1)]
    cam = [c["name"] for c in next(g for g in h.patch()["groups"] if g["id"] == "uvc1")["controls"]
           if c["param"][1] in h.performance_marked(c["param"][0])
           and h.graph.instances[c["param"][0]].manifest.parameter(c["param"][1]).type == "float"]
    assert cam[3:5] == ["X", "Y"]                       # UVC Camera 1's X and Y: its pad, the rest its faders
    assert names[:len(cam) - 2] == cam[:3] + cam[5:]
    assert all(prop(f, "visible") == ("1" if k < len(cam) - 2 else "0") for k, f in enumerate(faders))
    assert text_of(kids[f"{page}_xy1_name"]) == "X / Y" and prop(pads[0], "visible") == "1" and prop(pads[1], "visible") == "0"
    assert "sync" in prop(faders[0], "tag").split("\n")[0] and "sync" not in prop(faders[1], "tag")
    assert "local per = " in prop(pads[0], "script")    # a pad's block: its X and its Y, switched together


# --- Salvo buttons and the Destinations page (scoobiekw/MagicLumenSynth#632)

def destinations_page(blob):
    """The Destinations Matrix's own page: the master row's tab named "Dest"."""
    page = next(p for text, p, _, _ in tab_row(blob, "master") if text == "Dest")
    return next(n for n in tree(blob).find("node").findall("children/node") if prop(n, "name") == page)


def salvo_buttons(page):
    """A page's Salvo buttons in order: {name as loaded: node}, read from each one's tag."""
    out = {}
    for n in page.findall("children/node"):
        if n.get("type") == "BUTTON" and "Salvo's button" in (prop(n, "script") or ""):
            out[prop(n, "tag").split("\n", 1)[1]] = n
    return out


def test_the_destinations_page_loads_its_salvos_the_safe_ones_set_apart_and_held(instrument):
    """The patch's Salvos in its order along the top, two touch targets tall: Show and Clean from
    the left, Safe: Logo and Safe: Cam 1 at the right end, more than a target's room between, red,
    held for HOLD_SECONDS (a ring each) and named without their "Safe" under a "Safe: hold to load"
    heading. Each sends /lumensynth/destinations/salvo/load <name> (SALVO_SCRIPT) and lights on the
    feedback naming the Salvo loaded last, which the host answers and sends."""
    blob, _ = instrument_layout(instrument)
    page = destinations_page(blob)
    kids = {prop(n, "name"): n for n in page.findall("children/node")}
    buttons = salvo_buttons(page)
    assert list(buttons) == ["Show", "Clean", "Safe: Logo", "Safe: Cam 1"]
    frames = {s: frame(b) for s, b in buttons.items()}
    assert all(w >= 2 * touchosc_export.BUTTON - 1 and h >= 2 * touchosc_export.BUTTON for _, _, w, h in frames.values())
    assert frames["Show"][0] < frames["Clean"][0] < frames["Safe: Logo"][0] < frames["Safe: Cam 1"][0]
    assert frames["Safe: Logo"][0] - (frames["Clean"][0] + frames["Clean"][2]) >= touchosc_export.SAFE_GAP
    assert frames["Safe: Cam 1"][0] + frames["Safe: Cam 1"][2] == touchosc_export.SIZE[0] - touchosc_export.MARGIN
    for s, b in buttons.items():
        load, loaded, hold = prop(b, "tag").split("\n")[0].split()
        assert (load, loaded) == ("/lumensynth/destinations/salvo/load", "/lumensynth/destinations/salvo/loaded")
        assert paths(b) == [loaded] and b.find("messages/osc").findtext("send") == "0"      # the script sends
        safe = s.startswith("Safe")
        assert float(hold) == (touchosc_export.HOLD_SECONDS if safe else 0) and (prop(b, "name") + "_ring" in kids) == safe
        assert near(colour_of(b), touchosc_export.SAFE_COLOUR) == safe
    texts = [text_of(kids[prop(b, "name") + "_label"]) for b in buttons.values()]
    assert texts == ["Show", "Clean", "Logo", "Cam 1"]
    assert {text_of(n) for n in kids.values() if n.get("type") == "LABEL"} >= {"Salvos", "Safe: hold to load"}
    for s in buttons:                                   # what a press sends: the host loads it and says so
        assert instrument.apply_control_message("/lumensynth/destinations/salvo/load", [s])
        assert dict(instrument.controls())["/lumensynth/destinations/salvo/loaded"] == [s]


def group_kids(page, name):
    group = next(n for n in page.findall("children/node") if prop(n, "name") == name)
    return group, {prop(n, "name"): n for n in group.findall("children/node")}


def test_the_destinations_page_is_a_modal_xy_router_panel(instrument):
    """Under the Salvos, as a modal XY router panel (the maintainer's ask, to clear the clutter):
    at first only the Destinations (Projector, NDI, Clean, Record: the outputs in use, by label, the
    spare output5 left out), each showing the source routed there (XY_SHOWS_SCRIPT, from the
    crosspoint's feedback and the inputs' labels). A press picks one (XY_DEST_SCRIPT: notify "pick"),
    and in their place come its Sources (the wired inputs, by label; XY_PANEL_SCRIPT points them at
    it), the one it shows lit; a source's punch routes it there and goes back to the Destinations,
    as Back does without routing. Its Use take on Routing settings, not here, and no Take
    with Use take off. Buttons two touch targets tall."""
    blob, _ = instrument_layout(instrument)
    page = destinations_page(blob)
    name = prop(page, "name")
    dests, d = group_kids(page, f"{name}_destinations")
    sources, s_ = group_kids(page, f"{name}_sources")
    assert prop(dests, "visible") != "0" and prop(sources, "visible") == "0" and frame(dests) == frame(sources)
    crosspoints = [f"/lumensynth/destinations/output{k}" for k in range(1, 5)]
    buttons = [d[f"{name}_destination{k}"] for k in range(1, 5)]
    assert f"{name}_destination5" not in d
    assert [text_of(d[f"{name}_destination{k}_label"]) for k in range(1, 5)] == ["Projector", "NDI", "Clean", "Record"]
    assert [prop(b, "tag") for b in buttons] == [f"{k} 4 {name}_sources" for k in range(1, 5)]
    assert all('notify("pick"' in prop(b, "script") for b in buttons)
    for k, a in enumerate(crosspoints, 1):
        shows = d[f"{name}_destination{k}_shows"]
        assert prop(shows, "tag") == f"{a} /lumensynth/destinations/inputs/labels"
        assert paths(shows) == [a, "/lumensynth/destinations/inputs/labels"]
    assert prop(sources, "tag").split("\n") == [f"destinations {name}_destinations", "Projector", "NDI", "Clean", "Record"]
    script = prop(sources, "script")
    assert 'notify("target", value)' in script and 'sendOSC("/lumensynth/sync", id)' in script
    inst = instrument.graph.instances["destinations"]
    wired = [p.number for p in inst.manifest.inputs if p.id in inst.wires]
    srcs = [n for k, n in s_.items() if k.startswith(f"{name}_in") and n.get("type") == "BUTTON"]
    assert [int(prop(b, "tag").split()[1]) for b in srcs] == wired
    fed = dict(instrument.controls())["/lumensynth/destinations/inputs/labels"]
    assert [text_of(s_[prop(b, "name") + "_label"]) for b in srcs] == [fed[n - 1] for n in wired]
    for b in srcs:
        assert prop(b, "tag").split()[0] == "|".join(crosspoints)
        assert paths(b) == crosspoints + [a + "/offered" for a in crosspoints]      # dim where it isn't offered (#941)
        assert [m.findtext("enabled") for m in b.findall("messages/osc")] == ["1", "0", "0", "0"] + ["1"] * 4
        assert prop(b, "script").count('self.parent:notify("back")') == 2          # a punch, held or not: back
    assert 'notify("back")' in prop(s_[f"{name}_sources_back"], "script")
    assert all(frame(n)[3] >= 2 * touchosc_export.BUTTON for n in buttons + srcs)
    assert all(frame(n)[3] >= touchosc_export.BUTTON for n in (s_[f"{name}_sources_back"],))
    salvo_bottom = max(frame(b)[1] + frame(b)[3] for b in salvo_buttons(page).values())
    kids = {prop(n, "name"): n for n in page.findall("children/node")}
    assert salvo_bottom < frame(dests)[1]
    assert not {k for k in kids if k.startswith(("destinations_take", "destinations_quantize", "destinations_use_take"))}
    assert {"/lumensynth/destinations/use_take"} <= addressed(routing_settings(blob))
    assert instrument.apply_control_message(crosspoints[1], [wired[-1]])      # what a source's punch sends
    instrument.set_time(0.2)
    instrument.run_frame()
    assert dict(instrument.controls())[crosspoints[1]] == [float(wired[-1])]   # the feedback that lights it


def test_the_nest_matrixs_take_is_on_routing_settings_while_its_use_take_is_on(instrument):
    """The Source panel has no room for a Take: the Source matrix's is on its Routing settings line,
    beside its Use take, while that is on; off, nowhere."""
    assert "/lumensynth/sources/take" not in addressed(routing_settings(instrument_layout(instrument)[0]))
    instrument.graph.instances["sources"].values.targets[matrix.USE_TAKE] = True
    blob, _ = instrument_layout(instrument)
    kids = {prop(n, "name"): n for n in routing_settings(blob).findall("children/node")}
    assert "/lumensynth/sources/take" in addressed(routing_settings(blob))
    assert frame(kids["sources_take"])[0] > frame(kids["sources_use_take"])[0]
    assert frame(kids["sources_take"])[1] == frame(kids["sources_use_take"])[1]


def test_a_matrix_without_salvos_keeps_its_page(instrument):
    """A Matrix without Salvos keeps its page in Routing ▾ (before, its basics went to Setup's
    Routing page): its panel from the top, its crosspoints nowhere else."""
    patch = instrument.patch()
    next(i for i in patch["instances"] if i["id"] == "destinations").pop("salvos")
    instrument.load_patch(patch)
    blob, info = instrument_layout(instrument)
    page = router_page(blob, "Dest")
    assert not salvo_buttons(page)
    assert "/lumensynth/destinations/output1" not in addressed(routing_settings(blob))


def test_the_nest_page_has_a_row_of_the_source_matrixs_salvos_over_the_faders(instrument):
    """With Salvos on the Source matrix, the Source panel has a row of them under the Re-entries, a
    touch target tall, in the grid's columns where they fit (the Safe one in the last, a column
    free before it); the faders start under it, their bottoms where the rig has them. A press loads
    the Salvo over OSC."""
    inst = instrument.graph.instances["sources"]
    inst.extra["salvos"] = {"Cams": {"output1": 1, "output2": 2}, "Decks": {"output4": 6}, "Safe: Wide": {"output1": 3}}
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]
    buttons = salvo_buttons(nest_page(blob))
    assert list(buttons) == ["Cams", "Decks", "Safe: Wide"]
    columns = [frame(kids[f"{page}_in{n}"]) for n in range(1, 6)]
    assert [frame(b)[0] for b in buttons.values()] == [columns[0][0], columns[1][0], columns[4][0]]
    assert all(frame(b)[2] == columns[0][2] and frame(b)[3] == touchosc_export.BUTTON for b in buttons.values())
    re_entry = frame(kids[f"{page}_in26"])
    fader = frame(kids[f"{page}_fader1"])
    y = frame(buttons["Cams"])[1]
    assert re_entry[1] + re_entry[3] < y and y + touchosc_export.BUTTON < fader[1]
    rig_bottom = scaled(RIG_FADERS[0])
    assert abs(fader[1] + fader[3] - (rig_bottom[1] + rig_bottom[3])) <= 1
    assert prop(buttons["Safe: Wide"], "tag").split("\n")[0].split()[2] == str(touchosc_export.HOLD_SECONDS)
    assert instrument.apply_control_message("/lumensynth/sources/salvo/load", ["Decks"])
    assert dict(instrument.controls())["/lumensynth/sources/salvo/loaded"] == ["Decks"]
    del inst.extra["salvos"]                            # none: no row, the rig's faders
    blob, _ = instrument_layout(instrument)
    assert not salvo_buttons(nest_page(blob)) and frame(nest_kids(blob)[f"{page}_fader1"])[1] == scaled(RIG_FADERS[0])[1]


def test_salvo_buttons_narrow_to_a_touch_target_and_keep_the_safe_ones_apart():
    """Many Salvos share the row's width out, none under BUTTON wide; the Safe ones stay at the
    right end with SAFE_GAP before them; without columns' room they fall back to that."""
    names = [f"S{k}" for k in range(8)] + ["Safe: A", "SAFE B"]
    frames = touchosc_export.salvo_frames(names, (8, 0, 1008, 44))
    assert all(w >= touchosc_export.BUTTON for _, _, w, _ in frames.values())
    assert frames["SAFE B"][0] + frames["SAFE B"][2] <= 1016 and frames["Safe: A"][0] - (frames["S7"][0] + frames["S7"][2]) >= \
        touchosc_export.SAFE_GAP
    assert not touchosc_export.is_safe("Safety net") and touchosc_export.is_safe(" safe-cam")
    columns = [(10 + 100 * k, 90) for k in range(5)]
    five = touchosc_export.salvo_frames(["a", "b", "c", "d", "Safe"], (10, 0, 490, 44), columns)
    assert [f[0] for f in five.values()] != [c[0] for c in columns]                # no column free: the row's way


def test_every_script_s_strings_close_on_their_line(instrument):
    """A Python "\\n" written as "\\n" inside a script's Lua string literal becomes a line break,
    which Lua refuses ("unfinished string"), and the control's script never runs: so in every
    script of the layout, each line's quotes pair up (its comment aside)."""
    blob, _ = instrument_layout(instrument)
    scripts = {prop(n, "script") for n in tree(blob).iter("node") if prop(n, "script")}
    assert touchosc_export.XY_PANEL_SCRIPT in scripts and touchosc_export.SALVO_SCRIPT in scripts
    for script in scripts:
        for line in script.splitlines():
            code = line.split("--", 1)[0]
            assert code.count('"') % 2 == 0, line


def test_a_crowded_salvo_row_takes_lines_and_keeps_the_safe_ones_apart():
    """More Salvos than a line holds at BUTTON wide: lines of cells, none overlapping, the Safe
    ones from the bottom right, two cells free before them."""
    names = [f"S{k}" for k in range(20)] + ["Safe: A", "Safe: B"]
    frames = touchosc_export.salvo_frames(names, (8, 0, 1008, 88))
    boxes = list(frames.values())
    for i, a in enumerate(boxes):
        assert a[0] >= 8 and a[0] + a[2] <= 1016 and a[1] >= 0 and a[1] + a[3] <= 88
        for b in boxes[i + 1:]:
            assert a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1], (a, b)
    last, first_safe = frames["S19"], frames["Safe: A"]
    assert first_safe[1] > last[1] or first_safe[0] - (last[0] + last[2]) >= touchosc_export.SAFE_GAP
    assert frames["Safe: B"][0] + frames["Safe: B"][2] >= 1016 - touchosc_export.GAP and frames["Safe: B"][1] > 0


def test_a_router_row_names_each_input_after_what_feeds_it(instrument):
    blob, _ = instrument_layout(instrument)
    texts = {prop(n, "name"): text_of(n) for n in tree(blob).iter("node") if n.get("type") == "LABEL"}
    assert [texts[f"page1_m0_program_{i}"] for i in range(1, 8)] == \
        ["Cam 1", "Cam 2", "PTZ", "Deck 1", "Deck 2", "Clip", "FX"]      # the Source matrix's output labels (#551)


def test_the_strip_holds_the_perform_view_tap_and_the_tempo_buttons(instrument):
    """As on the rig's Resolume page: under each tab its level (a side's layer 1 and 2 opacities,
    its FX and kaleidoscope mixes, the logo, the mirrors), the Master at the right under the
    composition's tab, as tall as the others, all down to the crossfader's row (the looks' bars gone,
    as the maintainer asked), the crossfader along the bottom, Timing on its left and Tap, with the tempo, on its right."""
    blob, _ = instrument_layout(instrument)
    root = perform_group(blob)
    nodes = {prop(n, "name"): n for n in root.findall("children/node")}
    texts = {k: text for k, (text, _, _, _) in enumerate(tab_row(blob))}
    tab_x = {text: frame(nodes[f"tabs_{k + 1}"]) for k, text in texts.items()}
    levels = {"A1": "side_a_blend_opacity2", "A2": "side_a_blend_opacity3", "A FX": "side_a_fx_crossfade",
              "A Kaleido": "side_a_kaleido_mix", "B1": "side_b_blend_opacity2", "B2": "side_b_blend_opacity3",
              "B FX": "side_b_fx_crossfade", "B Kaleido": "side_b_kaleido_mix", "Logo": "comp_opacity2",
              "Mirrors": "mirrors_mix_crossfade"}
    for text, name in levels.items():
        x, _, w, _ = tab_x[text]
        fx, fy, fw, _ = frame(nodes[name])
        assert x <= fx and fx + fw <= x + w and fy > tab_x[text][1], (text, name)
    mx, _, mw, mh = frame(nodes["comp_opacity1"])                      # the Master: under Composition, the last
    x, _, w, _ = tab_x["Composition"]
    assert x <= mx and mx + mw <= x + w and x + w == touchosc_export.SIZE[0] - touchosc_export.MARGIN
    assert (mw, mh) == frame(nodes["side_a_blend_opacity2"])[2:]                    # the Master as the others
    assert frame(root) == (0, 0, *touchosc_export.SIZE)
    assert strip(blob)[-4:] == ["comp_opacity1", TIMING, "tap", "crossfader_crossfade"]   # the crossfader's blend:
    comp_page = next(page for text, page, _, _ in tab_row(blob) if text == "Composition")
    comp = next(p for p in pages(blob) if prop(p, "name") == comp_page)                 # on Composition's page
    assert "crossfader_mode" not in nodes and any(prop(n, "name") == "crossfader_mode" for n in comp.iter("node"))
    _, ly, _, lh = frame(nodes["side_a_blend_opacity2"])               # no line of rows: the levels take it
    assert ly + lh == touchosc_export.BOTTOM_Y - touchosc_export.GAP
    assert not [n for n in nodes if n.startswith("reserved")]
    below = touchosc_export.TOP_H + touchosc_export.PAGE_H
    for n in root.findall("children/node"):
        if n.get("type") == "GROUP":
            assert frame(n) == (0, touchosc_export.TOP_H, touchosc_export.SIZE[0], touchosc_export.PAGE_H), prop(n, "name")
        else:
            assert frame(n)[1] >= below, prop(n, "name")


def test_each_effect_on_a_page_is_a_group_with_its_name_over_it_and_a_bypass_under_it(instrument):
    """As the rig's layer panels: an instance's controls stand together under its name, and an
    effect's (Edges, Delay RGB, Feedback, Twirl, RGB shift) have a Bypass under them, which turns
    it off whatever its Mix; on a shared page it follows the tab, as the rest do."""
    blob, _ = instrument_layout(instrument)
    fx = next(p for p in pages(blob) if prop(p, "name") == "page2")         # A FX and B FX
    texts = [text_of(n) for n in fx.findall("children/node") if (prop(n, "name") or "").endswith("_group")]
    assert texts == ["Edges", "Delay RGB", "Feedback", "Twirl", "RGB shift"]
    bypasses = [n for n in played(fx) if (prop(n, "name") or "").endswith("_bypass")]
    assert [sorted(paths(n)) for n in bypasses] == [
        sorted(f"/lumensynth/side_{x}_{e}/bypass" for x in "ab") for e in ("edges", "delay", "feedback", "twirl", "rgb_shift")]
    assert all(prop(n, "buttonType") == "2" for n in bypasses)          # on/off, following the host
    mixes = [n for n in fx.findall("children/node") if (prop(n, "name") or "").endswith("_name") and text_of(n) == "Mix"]
    assert len(mixes) == 5                                              # "Edges" under Edges: its Mix
    instrument.apply_control_message("/lumensynth/side_a_edges/bypass", [1.0])
    assert instrument.graph.bypassed(instrument.graph.instances["side_a_edges"])


def test_layer_2s_blend_mode_sits_with_layer_2_as_the_rigs(instrument):
    """A Control of one input's port (the side's Compositor mode3, of layer3) goes with the chain
    feeding that input: the blend mode on the page A1, A2, B1 and B2 share, working on A2 and B2
    and hidden on A1 and B1 (as A1 opens: hidden from the start, its names too), not on the FX page."""
    blob, _ = instrument_layout(instrument)
    chains, fx = (next(p for p in pages(blob) if prop(p, "name") == n) for n in ("page1", "page2"))
    picked = next(n for n in chains.findall("children/node") if prop(n, "name") == "page1_into_mode_picked")
    assert prop(picked, "tag").split("\n")[0] == "-|/lumensynth/side_a_blend/mode3|-|/lumensynth/side_b_blend/mode3"
    named = [n for n in chains.findall("children/node") if (prop(n, "name") or "").startswith("page1_into_mode")]
    mine = [n for n in named if re.fullmatch(r"page1_into_mode(_picker|_name|_picked|_opens|_picker_panel)", prop(n, "name"))]
    assert len(mine) == 5 and all(prop(n, "visible") == "0" for n in mine)       # its button, texts and panel
    assert "part.visible = has" in prop(picked, "script")
    assert not [n for n in fx.iter("node") if "/lumensynth/side_a_blend/mode3" in paths(n)]
    assert [t for t, *_ in tab_row(blob)][:4] == ["A1", "A2", "A FX", "A Kaleido"]


def test_a_blend_mode_is_a_grid_at_the_pages_right_not_a_line_of_its_own(as_buttons, instrument):
    """Where a blend mode stays buttons, as the maintainer asked: A2's and B2's blend mode, alone on its line, is a grid of two steps
    a line at the page's right, under the source row, the Colour and Geometry groups taking the
    height it freed; each line of it a row on the one address, showing the mode only on the line
    that holds it (CHOICE_SCRIPT selects none, -1, on the others, and each starts so)."""
    blob, _ = instrument_layout(instrument)
    chains = next(p for p in pages(blob) if prop(p, "name") == "page1")
    kids = {prop(n, "name"): n for n in chains.findall("children/node")}
    lines = [kids["page1_into_mode"]] + [kids[f"page1_into_mode_line{k}"] for k in range(2, 5)]
    assert "page1_into_mode_line5" not in kids
    assert [len(prop(n, "tag").split()) - 2 for n in lines] == [2] * 4                 # BLEND_STEPS: 8, 2 a line
    assert {prop(n, "tag").split()[1] for n in lines} == {"-|/lumensynth/side_a_blend/mode3|-|/lumensynth/side_b_blend/mode3"}
    boxes = [frame(n) for n in lines]
    assert len({(x, w) for x, _, w, _ in boxes}) == 1 and all(a[1] + a[3] < b[1] for a, b in zip(boxes, boxes[1:]))
    x, y, w, h = boxes[0]
    _, py, _, ph = frame(kids["page1_m0_preview"])
    assert x + w == touchosc_export.SIZE[0] - touchosc_export.MARGIN and y > py + ph and h >= 40
    assert boxes[-1][1] + boxes[-1][3] == touchosc_export.PAGE_H - touchosc_export.MARGIN
    assert all(frame(n)[0] + frame(n)[2] < x for n in chains.findall("children/node")    # the groups left of it
               if n.get("type") != "LABEL" and frame(n)[1] > py + ph and n not in lines)
    assert all(prop(n, "tag").split()[0] == "grid" for n in lines)                     # CHOICE_SCRIPT: none, -1,
    assert "if picked == nil and grid then picked = -1 end" in prop(lines[0], "script")  # on the lines without it


def page_with(blob, name):
    """The Perform page holding the control named `name`."""
    return next(p for p in pages(blob) if any(prop(n, "name") == name for n in p.findall("children/node")))


def test_the_logo_blend_is_on_the_logo_page_and_the_composition_page_has_hue_rotate_and_saturation(instrument):
    """MagicLumenSynth#654: the Composition's Logo blend (comp's mode2, "touchosc_page": "logo") is
    a dropdown on the Logo page; it
    stays the Composition's Control, answering at /lumensynth/composition/logo_mode. In its place
    the Composition page has Hue rotate and Saturation for the whole composition, its colour
    between its Feedback and its Pan and zoom, as the signal runs."""
    blob, _ = instrument_layout(instrument)
    logo = page_with(blob, "logo_color_brightness")
    kids = {prop(n, "name"): n for n in logo.findall("children/node")}
    assert prop(kids["comp_mode2_picked"], "tag").split("\n")[0] == "/lumensynth/comp/mode2"
    assert "comp_mode2_picker" in kids and "comp_mode2" not in kids                 # one button, its choices in its panel
    comp = page_with(blob, "comp_geo_position_x")
    assert prop(comp, "name") != prop(logo, "name")
    assert not [n for n in comp.iter("node") if "/lumensynth/comp/mode2" in (prop(n, "tag") or "")]
    sent_to = {a for n in played(comp) for a in paths(n)}
    assert {"/lumensynth/comp_color/hue_shift/norm", "/lumensynth/comp_color/saturation/norm"} <= sent_to
    heads = [text_of(n) for n in comp.findall("children/node") if (prop(n, "name") or "").endswith("_group")]
    assert heads.index("Feedback") < heads.index("Color") < heads.index("Pan and zoom")
    assert instrument.apply_control_message("/lumensynth/composition/logo_mode", ["add"])
    assert instrument.graph.instances["comp"].values.targets["mode2"] == "add"


def test_a_control_placed_on_a_page_that_isnt_a_groups_stays_on_its_own(instrument):
    """A "touchosc_page" naming no Group (MagicLumenSynth#654) leaves the Control on its own Group's page."""
    patch = instrument.patch()
    blend = next(c for g in patch["groups"] for c in g["controls"] if c["param"] == ["comp", "mode2"])
    blend["touchosc_page"] = "nowhere"
    blob, info = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Performance instrument")
    assert info["left_out"] == []
    assert prop(page_with(blob, "comp_mode2_picker"), "name") == prop(page_with(blob, "comp_geo_position_x"), "name")


def test_a_control_placed_on_one_copy_of_a_design_keeps_the_copies_one_design(instrument):
    """A Control placed on side A's page (MagicLumenSynth#654) doesn't split the sides' design: A1,
    A2, B1 and B2 still share one page and the Source panel stays."""
    patch = instrument.patch()
    fold = next(c for g in patch["groups"] for c in g["controls"] if c["param"] == ["mirror1", "mirror"])
    fold["touchosc_page"] = "side_a"
    blob, info = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Performance instrument")
    assert info["left_out"] == [] and "Cam 1" in info["master"]
    shared = {text: page for text, page, _, _ in tab_row(blob) if text in ("A1", "A2", "B1", "B2")}
    assert len(shared) == 4 and set(shared.values()) == {"page1"}


def test_a_pick_on_a_grid_line_clears_its_other_lines_itself(as_buttons, instrument):
    """The host sends no value back to the controller that set it, so a grid's line can't wait
    for the feedback to clear: a pick on one line notifies its other lines "clear" (CHOICE_SCRIPT),
    which find each other by name, <row> and <row>_line2.., in their page, a blend mode's and
    Mirror's alike."""
    blob, _ = instrument_layout(instrument)
    script = touchosc_export.CHOICE_SCRIPT % {"max": touchosc_export.MAX_INPUTS}
    assert "if grid then\n    clear_lines()" in script and 'if key == "clear" then' in script
    assert 'string.gsub(self.name, "_line%d+$", "")' in script
    grids = 0
    for page in pages(blob):
        kids = [n for n in page.findall("children/node") if (prop(n, "tag") or "").startswith("grid ")]
        names = {prop(n, "name") for n in kids}
        for n in kids:
            row = re.sub(r"_line\d+$", "", prop(n, "name"))
            found = {row if k == 1 else f"{row}_line{k}" for k in range(1, touchosc_export.MAX_INPUTS + 1)}
            same_address = {prop(m, "name") for m in kids if prop(m, "tag").split()[1] == prop(n, "tag").split()[1]}
            assert same_address <= found & names, (prop(n, "name"), same_address - found)
            grids += 1
    assert grids >= 7                                   # the blend modes' five lines, Mirror's two


def test_each_mirror_is_one_card_with_one_switch(instrument_export):
    """The Mirrors page (the maintainer's ask, 2026-12-25): each mirror and its Mixer are one card,
    whose one Bypass is the Mixer's (in Add a bypassed mirror would double the picture); its fold
    or shape row lifts it and has no Off of its own."""
    blob, _ = instrument_export
    page = page_with(blob, "mirror1_mirror_picker")
    kids = {prop(n, "name"): n for n in page.findall("children/node")}
    assert [n for n in kids if n.endswith("_bypass")] == ["mirror1_bypass", "mirror2_bypass", "mirror3_bypass"]
    for n, row in ((1, "mirror1_mirror"), (2, "mirror2_mirror"), (3, "mirror3_shape")):
        assert f"/lumensynth/mirror{n}_mix/bypass" in ET.tostring(kids[f"mirror{n}_bypass"], encoding="unicode")
        if n < 3:
            panel = kids[row + "_picker_panel"]     # its folds, behind one button (the maintainer: rows take too much room)
            lines = [k for k in panel.findall("children/node") if k.get("type") == "RADIO"]
            assert prop(lines[0], "name") == row and prop(panel, "visible") == "0" and prop(kids[row + "_picker"], "tag") == row + "_picker_panel"
        else:                                       # three shapes: plain buttons
            lines = [kids[row]]
            assert prop(kids[row], "steps") == "3" and row + "_picker" not in kids
        assert not any("off" in prop(k, "tag").split() for k in lines)
        assert all(f'SWITCH = "mirror{n}_bypass"' in prop(k, "script") for k in lines)
        assert f'ROW = "{row}"' in prop(kids[f"mirror{n}_bypass"], "script")
        card = frame(kids[f"mirror{n}_bypass_card"])
        for c in (f"mirror{n}_mix_crossfade", f"mirror{n}_rotate", row + "_picker" if n < 3 else row, f"mirror{n}_mix_mode_picker"):
            f = frame(kids[c])
            assert card[0] <= f[0] and f[0] + f[2] <= card[0] + card[2], c


def test_mirrors_off_is_a_bypass_beside_its_name_over_three_pairs(as_buttons, instrument):
    """Where Mirror stays buttons: on A1, A2, B1 and B2 (the maintainer's ask) Geometry's Mirror offers no Off step: its six
    folds are three lines of two, as tall together as the group's faders, and Off is a Bypass in
    the group's name row, beside Mirror's name, over the grid's second column, as tall as the
    other Bypasses."""
    blob, _ = instrument_layout(instrument)
    kids = {prop(n, "name"): n for n in pages(blob)[0].findall("children/node")}
    row = "page1_m3_mirror"
    lines = [kids[row], kids[row + "_line2"], kids[row + "_line3"]]
    assert row + "_line4" not in kids and row + "_off" not in kids
    assert [prop(n, "tag").split()[2:] for n in lines] == [["left_to_right", "right_to_left"], ["top_to_bottom", "bottom_to_top"],
                                                           ["quad", "quad_flipped"]]
    assert [text_of(kids[f"{row}_left_to_right"]), text_of(kids[f"{row}_line3_quad_flipped"])] == ["L→R", "Quad flip"]
    bypass, name = kids[row + "_bypass"], kids[row + "_name"]
    assert bypass.get("type") == "BUTTON" and prop(bypass, "buttonType") == "2" and text_of(kids[row + "_bypass_label"]) == "Bypass"
    assert prop(bypass, "tag").split()[0] == "off" and prop(bypass, "tag").split()[2:] == [row, "left_to_right"]
    geo = frame(kids["page1_side_a_s1_geo_bypass"])
    b, nm, zoom = frame(bypass), frame(name), frame(kids["page1_m3_scale"])
    first, last = frame(lines[0]), frame(lines[-1])
    assert (b[1], b[3]) == (geo[1], geo[3]) == (nm[1], nm[3]) and nm[0] == first[0] and nm[0] + nm[2] < b[0]
    assert b[0] + b[2] == first[0] + first[2] and b[2] == pytest.approx(first[2] / 2, abs=1)    # over its second column
    assert first[1] == zoom[1] and last[1] + last[3] == zoom[1] + zoom[3]
    assert all(frame(n)[0] == first[0] and frame(n)[2] == first[2] and frame(n)[3] >= touchosc_export.LINE_H for n in lines)


class LuaPage:
    """Some of a page's controls, each its script running in Lua 5.1 as TouchOSC runs it, finding
    the others by name (self.parent:findByName) and notifying them; what they sent, in order."""

    def __init__(self, nodes):
        lua51 = pytest.importorskip("lupa.lua51")
        self.sent, self.controls = [], {}
        page = self

        class Parent:
            def findByName(self, name):         # lupa drops the object a Lua colon call passes
                return page.controls.get(name)

        class Lua:
            def __init__(self, n):
                self.rt, self.name = lua51.LuaRuntime(), prop(n, "name")
                g = self.rt.globals()
                g.sendOSC = lambda path, *args: page.sent.append((path, list(args)))
                self.rt.execute("function Color(r, g, b, a) return {r = r, g = g, b = b, a = a} end "
                                "self = {values = {x = 0}, messages = {OSC = {}}, visible = true, color = Color(1, 0, 0, 1)}")
                g.self.tag, g.self.name, g.self.parent = prop(n, "tag"), prop(n, "name"), Parent()
                for k, m in enumerate(n.findall("messages/osc"), 1):
                    g.self.messages.OSC[k] = self.rt.table(enabled=m.findtext("enabled") == "1")
                self.rt.execute(prop(n, "script"))
                self.rt.execute("function deliver(path, v) return onReceiveOSC({path, {{value = v}}}) end")
                self.g = g
                if g.init is not None:
                    g.init()

            def notify(self, key, value=None):
                self.g.onReceiveNotify(key, value)

            def x(self):
                return self.g.self["values"]["x"]          # .values: a lupa table's own method

            def move(self, x):
                self.g.self["values"]["x"] = x
                self.g.onValueChanged("x")

        for n in nodes:
            self.controls[prop(n, "name")] = Lua(n)

    def feedback(self, path, v):
        for c in self.controls.values():
            c.g.deliver(path, v)

    def target(self, t, n):
        for c in self.controls.values():
            c.notify("target", c.rt.table(t, n))


def test_mirrors_bypass_sends_off_and_puts_the_fold_back(as_buttons, instrument):
    """The Bypass (OFF_SCRIPT) is lit while the host's Mirror is off. Pressed, it sends "off" and
    clears the grid; released, it sends the fold last heard or picked for that Group, the first if
    none, and the grid shows it, as the host sends nothing back to the controller that set it. A
    pick on the grid while bypassed puts the Mirror on air, so the Bypass goes out."""
    blob, _ = instrument_layout(instrument)
    kids = {prop(n, "name"): n for n in pages(blob)[0].findall("children/node")}
    row = "page1_m3_mirror"
    page = LuaPage([kids[n] for n in (row, row + "_line2", row + "_line3", row + "_bypass")])
    lines = [page.controls[n] for n in (row, row + "_line2", row + "_line3")]
    bypass = page.controls[row + "_bypass"]
    a = "/lumensynth/side_a_s1_geo/mirror"
    page.feedback(a, "quad")
    assert [c.x() for c in lines] == [-1, -1, 0] and bypass.x() == 0
    bypass.move(1)
    assert page.sent == [(a, ["off"])] and [c.x() for c in lines] == [-1, -1, -1]
    bypass.move(0)
    assert page.sent[1:] == [(a, ["quad"])] and [c.x() for c in lines] == [-1, -1, 0]
    page.feedback(a, "off")                                 # the host (another controller) turned it off
    assert bypass.x() == 1 and [c.x() for c in lines] == [-1, -1, -1]
    page.target(1, 4)                                       # a tab's colour: still the Bypass look (#736)
    assert bypass.g.self.color.a == 0 and bypass.x() == 1
    lines[1].move(1)                                        # B→T picked
    assert page.sent[2:] == [(a, ["bottom_to_top"])] and bypass.x() == 0 and [c.x() for c in lines] == [-1, 1, -1]
    bypass.move(1)
    bypass.move(0)
    assert page.sent[3:] == [(a, ["off"]), (a, ["bottom_to_top"])]
    page.target(3, 4)                                       # B1: its own fold, none heard yet
    del page.sent[:]
    bypass.move(1)
    bypass.move(0)
    assert page.sent == [("/lumensynth/side_b_s1_geo/mirror", ["off"]), ("/lumensynth/side_b_s1_geo/mirror", ["left_to_right"])]
    page.target(1, 4)                                       # back on A1: its fold kept
    del page.sent[:]
    bypass.move(1)
    bypass.move(0)
    assert page.sent == [(a, ["off"]), (a, ["bottom_to_top"])]


def test_an_effects_bypass_a_group_already_shows_is_not_made_again(instrument):
    """A Group whose Controls hold an effect's Bypass: one Bypass button for it, not two."""
    patch = instrument.patch()
    for g in patch["groups"]:
        if g["id"] in ("side_a", "side_b"):
            g["controls"].append({"id": "edges_bypass", "name": "Edges bypass", "param": [f"{g['id']}_edges", "bypass"]})
    blob, info = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Rig")
    sending = [n for n in tree(blob).iter("node") if "/lumensynth/side_a_edges/bypass" in paths(n)]
    assert len(sending) == 1 and info["left_out"] == []


# --- A Group whose Bus router picks between chains (scoobiekw/MagicLumenSynth#889)

FX_CHAINS = [["fx_loop_fb", "fx_loop_twirl"], ["fx_loop_kaleido", "fx_loop_rgb"], ["fx_loop_edges", "fx_loop_delay"],
             ["fx_loop_preset"]]             # the FX return's, by its Bus router's inputs


def chain_panels(blob):
    """(the page whose Bus router picks between chains, {input: (the box that shows its panel, the panel)})."""
    for page in pages(blob):
        name = prop(page, "name")
        holder = next((n for n in page.findall("children/node") if prop(n, "name") == f"{name}_chains"), None)
        if holder is not None:
            kids = {prop(n, "name"): n for n in holder.findall("children/node")}
            return page, {int(k.rsplit("_chain", 1)[1]): (kids[f"{k}_routes"], n) for k, n in kids.items()
                          if not k.endswith("_routes")}
    return None, {}


def test_a_bus_router_picking_between_chains_of_its_groups_effects_is_told_by_the_wiring(instrument):
    """The FX return's Bus router has a chain of the Group's own Effects on each input, each chain's
    head fed from outside it: found by the wires, whatever anything is called. The Logo's picker
    (clips: nothing feeds them) and the input Groups' (a camera and its standby clips) aren't."""
    patch = instrument.patch()
    pp = touchosc_export._Patch(patch, dict(instrument.graph.instances))
    found = {g["id"]: touchosc_export.picked_chains(pp, g) for g in patch["groups"]}
    assert {gid: f for gid, f in found.items() if f} == {"fx_loop": ("fx_loop_router", FX_CHAINS)}
    for i in patch["instances"]:                        # by another name, the same
        if i["id"].startswith("fx_loop"):
            i["name"] = "Thing"
    fx = next(g for g in patch["groups"] if g["id"] == "fx_loop")
    assert touchosc_export.picked_chains(touchosc_export._Patch(patch, dict(instrument.graph.instances)), fx) == (
        "fx_loop_router", FX_CHAINS)


def test_the_fx_return_tab_shows_its_routers_row_and_the_controls_of_the_chain_on_program_alone(instrument):
    """#889: the tab holds the Bus router's row and the Group's other rows, and under them one
    panel for each chain, the one on Program shown: a group of that chain's controls and no
    other's, beside a box that hears the router's Program and shows it (CAMERA_SCRIPT, as the
    Source panel's camera panel). One chain at a time has the page's width but its blend column: columns 88 wide or more where all
    side by side had 48, an XY pad for each position."""
    blob, info = instrument_layout(instrument)
    page, panels = chain_panels(blob)
    assert [text for text, name, _, _ in tab_row(blob) if name == prop(page, "name")] == ["FX return"]
    own = {a.split("/")[2] for n in played(page) for a in paths(n)}
    assert own == {"fx_loop_router", "fx_loop_return"}                     # the rows: the router's, the level's blend
    assert sorted(panels) == [1, 2, 3, 4] and info["left_out"] == []
    program = "/lumensynth/fx_loop_router/program"
    for n, (box, group) in panels.items():
        inside = [c for c in group.findall("children/node") if c.get("type") in TOUCHED]
        assert {a.split("/")[2] for c in inside for a in paths(c)} == set(FX_CHAINS[n - 1])
        assert prop(group, "visible") == ("1" if n == 1 else "0")          # chain 1 is on Program as the patch opens
        assert prop(box, "script") == touchosc_export.CAMERA_SCRIPT and prop(box, "tag") == f"{program}=1\ninput {n}"
        assert paths(box) == [program] and [m.findtext("send") for m in box.findall("messages/osc")] == ["0"]
        assert prop(box, "visible") == "0" and prop(box, "interactive") == "0"
        faders = [c for c in inside if c.get("type") == "FADER"]
        assert faders and all(frame(c)[2] == 40 and frame(c)[3] >= 176 for c in faders)
        columns = sorted(frame(c)[0] for c in faders)
        assert min(b - a for a, b in zip(columns, columns[1:])) >= 88       # near the widest a page has (PITCH_MAX)
    pads = {n: [paths(c)[:2] for c in group.findall("children/node") if c.get("type") == "XY"] for n, (_, group) in panels.items()}
    assert [[a.split("/")[2:4] for a in pad] for pad in pads[1]] == [
        [["fx_loop_fb", "offset_x"], ["fx_loop_fb", "offset_y"]], [["fx_loop_twirl", "center_x"], ["fx_loop_twirl", "center_y"]]]
    assert len(pads[2]) == 1 and pads[3] == pads[4] == []
    sending = [a for n in tree(blob).iter("node") for a in paths(n) if a.endswith("/bypass") and "/fx_loop_" in a]
    assert sorted(sending) == sorted(f"/lumensynth/{i}/bypass" for chain in FX_CHAINS for i in chain)   # each once: the
    # Source panel makes no second (the panel's new Controls carry no Performance mark, so it plays what it did)
    assert instrument.apply_control_message(program, [3])                # made with another chain on Program: that one shown
    instrument.set_time(0.2)
    instrument.run_frame()
    _, panels = chain_panels(instrument_layout(instrument)[0])
    assert [n for n, (_, group) in panels.items() if prop(group, "visible") == "1"] == [3]
    assert {prop(box, "tag").split("\n")[0] for box, _ in panels.values()} == {f"{program}=3"}


def test_the_fx_return_tabs_router_has_the_full_width_and_its_blend_stands_at_the_right(instrument):
    """The maintainer's layout: the router's Program over its Preview the page's width, for many chains;
    down the right its Take over Alpha, Add, Diff and IDiff, each tall enough to touch; the panels clear of the column."""
    blob, info = instrument_layout(instrument)
    page, panels = chain_panels(blob)
    name = prop(page, "name")
    kids = {prop(n, "name").removeprefix(name + "_"): n for n in page.findall("children/node")}
    program, preview, take, blend = (kids[k] for k in ("fx_loop_router_program", "fx_loop_router_preview", "fx_loop_router_take",
                                                       "fx_loop_return_mode2"))
    assert frame(program)[0] == frame(preview)[0] == 8 and frame(program)[2] == frame(preview)[2] == 1008
    assert not any("quantize" in k for k in kids)
    assert info["left_out"] == []
    assert prop(blend, "tag").split() == ["grid", "/lumensynth/fx_loop_return/mode2", "alpha", "add", "difference", "difference_inverted"]
    assert prop(blend, "orientation") == "0" and prop(blend, "steps") == "4"
    x, y, w, h = frame(blend)
    assert h / 4 >= 44 and x + w == 1016 and frame(take)[::2] == (x, w) and frame(take)[1] + frame(take)[3] < y
    names = [kids[f"fx_loop_return_mode2_{c}"] for c in ("alpha", "add", "difference", "difference_inverted")]
    assert [text_of(n) for n in names] == ["Alpha", "Add", "Diff", "IDiff"]
    assert [frame(n)[1] for n in names] == [round(y + k * h / 4) for k in range(4)]
    for _, group in panels.values():
        assert all(frame(c)[0] + frame(c)[2] < x for c in group.findall("children/node"))


def test_a_group_whose_chains_have_no_control_keeps_its_page_and_one_fader_of_its_own_costs_no_panel(instrument):
    """The panel is for chains with Controls to show: with none of a chain's Controls in the Group
    its page is laid out as any other Group's. A Control of the Group's own that makes no line over the
    panels (a fader) goes on a page after them."""
    patch = instrument.patch()
    fx = next(g for g in patch["groups"] if g["id"] == "fx_loop")
    chains = {i for chain in FX_CHAINS for i in chain}
    kept = fx["controls"]
    fx["controls"] = [c for c in kept if c["param"][0] not in chains]
    blob, info = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Rig")
    assert chain_panels(blob) == (None, {}) and "FX return" in info["pages"] and info["left_out"] == []
    fx["controls"] = kept[:6] + kept[-2:] + [{"id": "under", "name": "Under", "param": ["fx_loop_return", "opacity1"]}]
    blob, info = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Rig")
    assert sorted(chain_panels(blob)[1]) == [1] and info["left_out"] == []      # the one chain with Controls left
    assert [t for t in info["pages"] if t.startswith("FX return")] == ["FX return", "FX return 2"]
    sent_to = {a.removesuffix("/norm") for n in tree(blob).iter("node") for a in paths(n)}
    assert {"/lumensynth/fx_loop_return/opacity1", "/lumensynth/fx_loop_fb/decay"} <= sent_to


def test_a_control_added_last_joins_its_modules_card(instrument):
    """The user, 2026-12-25: the Composition's Invert, added after its Feedback and Geometry in the
    Group's Controls, came out as a second Color card. A module has one card on a page, wherever its
    Controls stand in the Group's list."""
    patch = instrument.patch()
    group = next(g for g in patch["groups"] if g["id"] == "composition")
    assert [c["param"][0] for c in group["controls"]][-1] != "comp_color"
    group["controls"].append({"id": "invert", "name": "Invert", "param": ["comp_color", "invert"]})
    blob, info = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Rig")
    page = next(p for p in pages(blob) if any(prop(n, "name") == "comp_color_invert" for n in p.iter("node")))
    names = [text_of(n) for n in page.iter("node") if (prop(n, "name") or "").endswith("_group")]
    assert len(names) == len(set(names)) and info["left_out"] == [], names
    at = {prop(n, "name"): frame(n) for n in page.iter("node")}
    assert at["comp_color_saturation"][0] < at["comp_color_invert"][0] < at["comp_geo_position_x"][0]


def _broken(blob):
    """What is wrong to look at in a layout's pages and strip, [(what, page, control)]: a control or card off
    its page, two cards over each other, two controls over each other, a card's name twice in a line of cards."""
    out = []

    def over(a, b):
        return all(min(a[i] + a[i + 2], b[i] + b[i + 2]) - max(a[i], b[i]) > 1 for i in (0, 1))
    for page in [n for n in tree(blob).iter("node") if re.fullmatch(r"page\d+(_chain\d+)?|perform", prop(n, "name") or "")]:
        name, (_, _, w, h) = prop(page, "name"), frame(page)
        kids = [(prop(n, "name"), n.get("type"), frame(n)) for n in page.findall("children/node")]
        cards = [(n, f) for n, _, f in kids if n.endswith("_card")]
        played = [(n, f) for n, kind, f in kids if kind in TOUCHED and not n.endswith(("_routes", "_shield"))]
        if re.search(r"_xy\d|_popout", " ".join(n for n, _, _ in kids)):    # Performance's pads over its faders
            continue
        out += [("off the page", name, n) for n, f in cards + played if f[0] < 0 or f[1] < 0 or f[0] + f[2] > w + 1 or f[1] + f[3] > h + 1]
        for some in (cards, played):
            out += [("over each other", name, f"{a} {b}") for k, (a, f) in enumerate(some) for b, g in some[k + 1:] if over(f, g)]
    return out


def _one_group(ctx, folder, modules):
    """The layout of one Group of `modules` [(module, [parameters])], each parameter a Control named after itself."""
    made = [(f"m{n}", module, params) for n, (module, params) in enumerate(modules, 1)]
    patch = {"format": 5, "canvas": [W, H], "wires": [],
             "instances": [{"id": i, "module": module, "name": f"{module.capitalize()} {i[1:]}"} for i, module, _ in made],
             "groups": [{"id": "group1", "name": "Deck", "members": [i for i, _, _ in made], "ports": [], "controls": [
                 {"id": f"{i}_{p}", "name": p.capitalize(), "param": [i, p]} for i, _, params in made for p in params]}]}
    with Host((W, H), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(folder)) as h:
        h.load_patch(patch)
        h.set_time(0.1)
        h.run_frame()
        blob, info = touchosc_export.for_patch(h.patch(), dict(h.graph.instances), "Rig")
    assert _broken(blob) == [] and info["left_out"] == []
    return blob


def _rows(blob):
    """The rows of choice buttons a layout plays on the page, not in a dropdown's panel: [(name, steps)].
    Not a Router's inputs, a Quantize, a chain-picking Router's blend column, a tab row or the
    Timing popout's beats in a bar."""
    out = []

    def walk(n):
        if (prop(n, "name") or "").endswith(("_picker_panel", f"{TIMING}_panel")):
            return
        words = (prop(n, "tag") or "").split()
        if (n.get("type") == "RADIO" and words[:1] in (["names"], ["grid"], ["numbers"])
                and words[2:] != list(touchosc_export.CHAIN_BLENDS) and "/quantize" not in words[1]):
            out.append((prop(n, "name"), int(prop(n, "steps"))))
        for c in n.findall("children/node"):
            walk(c)
    walk(tree(blob).find("node"))
    return out


def test_every_choice_of_more_than_three_is_a_dropdown(instrument):
    blob, info = instrument_layout(instrument)
    assert [r for r in _rows(blob) if r[1] > 3] == [] and info["left_out"] == []


def test_a_made_up_groups_choices_of_four_or_more_are_dropdowns_and_of_three_rows(ctx, tmp_path):
    """One choice alone on its page too: no line of buttons need be saved."""
    blob = _one_group(ctx, tmp_path, [("kaleidoscope", ["mode"]), ("geometry", ["mirror"])])
    rows = _rows(blob)
    pickers = [n for n in tree(blob).iter("node") if (prop(n, "name") or "").endswith("_picker")]
    assert pickers and all(steps <= 3 for _, steps in rows)


def test_a_shared_pages_dropdown_plays_the_tab_picked(instrument):
    """The instrument's chain pages: a blend mode's button names every chain's address, "|" between
    them, and listens to each."""
    blob, _ = instrument_layout(instrument)
    picked = next(n for n in tree(blob).iter("node") if (prop(n, "name") or "").endswith("into_mode_picked"))
    addresses = prop(picked, "tag").split("\n")[0].split("|")
    heard = ["".join(v.text or "" for v in m.findall("path/partial/value")) for m in picked.findall("messages/osc")]
    assert len(addresses) == 4 and heard == [a for a in addresses if a != "-"]       # only A2 and B2 blend into the side


def test_a_dropdown_whose_first_choice_is_off_has_its_label_as_the_bypass(instrument):
    """The maintainer: "Make the label a mirror bypass, outside of picker". On the chain pages Mirror's
    name is a button over its dropdown, which lists the folds alone; both play every tab's address."""
    blob, _ = instrument_layout(instrument)
    page = pages(blob)[0]
    kids = {prop(n, "name"): n for n in page.findall("children/node")}
    row = "page1_m3_mirror"
    bypass, title, picker = kids[row + "_bypass"], kids[row + "_bypass_name"], kids[row + "_picker"]
    assert text_of(title) == "Mirror" and row + "_name" not in kids and frame(title) == frame(bypass)
    (x, y, w, h), (px, py, pw, ph) = frame(bypass), frame(picker)
    assert min(w, h, pw, ph) >= touchosc_export.BUTTON and (x, w) == (px, pw) and y + h <= py
    folds = [c for c, _ in (line.split("=") for line in prop(kids[row + "_picked"], "tag").split("\n")[1:])]
    lines = [n for n in kids[row + "_picker_panel"].findall("children/node") if n.get("type") == "RADIO"]
    assert "off" not in folds and [c for n in lines for c in prop(n, "tag").split()[2:]] == folds and len(folds) == 6
    assert prop(bypass, "tag").split()[2:] == [row, folds[0]] and len(paths(bypass)) == 4
    assert touchosc_export.OFF_SCRIPT in prop(bypass, "script") and touchosc_export.BYPASS_SCRIPT in prop(bypass, "script")
    order = list(kids)
    for part in ("_card_shade", "_card_hatch"):
        assert frame(kids[row + "_bypass" + part]) == frame(picker) and order.index(row + "_bypass" + part) > order.index(row + "_picker")


@pytest.mark.parametrize("patch", [p for p in bundled.names()])
def test_no_bundled_patchs_dropdown_offers_off_without_its_bypass_and_nothing_overlaps(ctx, tmp_path, patch):
    with Host((W, H), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(bundled.read(patch))
        h.set_time(0.1)
        h.run_frame()
        blob, _ = touchosc_export.for_patch(h.patch(), dict(h.graph.instances), "Rig")
    assert _broken(blob) == []
    for group in tree(blob).iter("node"):
        kids = {prop(n, "name"): n for n in group.findall("children/node")}
        for name, n in kids.items():
            if (name or "").endswith("_picked") and "\noff=" in prop(n, "tag"):
                assert "switches" in name or name.removesuffix("_picked") + "_bypass" not in kids
            if (name or "").endswith("_picker"):
                assert min(frame(n)[2:]) >= touchosc_export.BUTTON


def test_choices_named_alike_with_no_card_to_tell_them_apart_say_whose_they_are(as_buttons, ctx, tmp_path):
    """The user, 2026-12-25: three mirrors' "Edge" beside each other, each named just that."""
    def said(modules):
        page = pages(_one_group(ctx, tmp_path, modules))[0]
        return {prop(n, "name"): text_of(n) for n in page.iter("node") if (prop(n, "name") or "").endswith("edge_name")}
    assert set(said([("geometry", ["edge"]), ("geometry", ["edge"])]).values()) == {"Geometry 1 Edge", "Geometry 2 Edge"}
    assert set(said([("geometry", ["edge"])]).values()) == {"Edge"}


def test_a_page_too_full_for_its_group_still_widens_its_faders(ctx, tmp_path):
    """The user, 2026-12-25: a Control that went to a second page left the first one's faders at their narrowest,
    beside room for wider ones."""
    colour = ("color", ["hue_shift", "saturation", "brightness", "contrast", "gamma"])
    place = ("geometry", ["scale", "scale_x", "scale_y", "rotate", "spin"])
    first, *more = pages(_one_group(ctx, tmp_path, [colour, place, colour, place]))
    assert more and min(frame(n)[2] for n in first.iter("node") if n.get("type") == "FADER") > touchosc_export.PITCH / 2


def test_however_controls_are_added_to_a_group_its_pages_stay_whole(instrument):
    """The user, 2026-12-25: three layouts had broken as Controls and modules were added. Whatever a Group is
    given, all of a module's parameters or a handful of any of them, in any order, no control or card runs
    off its page or over another, and each tab has its own name."""
    was, instances, rnd = instrument.patch(), dict(instrument.graph.instances), random.Random(688)
    assert _broken(touchosc_export.for_patch(was, instances, "Rig")[0]) == []
    for g in was["groups"]:
        if g["id"] == "side_b":                     # as Side A
            continue
        have = {tuple(c["param"]) for c in g["controls"]}
        free = [(m, p.id) for m in g["members"] for p in instances[m].manifest.parameters if (m, p.id) not in have]
        most = max(g["members"], key=lambda m: sum(i == m for i, _ in free))
        for some in ([x for x in free if x[0] == most], rnd.sample(free, min(20, len(free)))):
            patch = json.loads(json.dumps(was))
            controls = next(x for x in patch["groups"] if x["id"] == g["id"])["controls"]
            controls += [{"id": f"more{n}", "name": p, "param": [m, p]} for n, (m, p) in enumerate(some)]
            rnd.shuffle(controls)
            blob, info = touchosc_export.for_patch(patch, instances, "Rig")
            assert _broken(blob) == [], g["id"]
            assert len(set(info["pages"])) == len(info["pages"]), info["pages"]


def test_no_way_of_adding_an_effect_takes_the_other_chains_panels_away(instrument):
    """The user, 2026-12-24: adding a Polarizer, fed by a Color Map another chain ends in, laid the whole
    FX return tab out side by side. A chain's panel shows every member its picture runs through, so one
    that two chains share is on both; an input nothing feeds yet has no panel; and what a chain has beyond
    its panel's room goes on a page after it."""
    was = instrument.patch()
    fx = lambda patch: next(g for g in patch["groups"] if g["id"] == "fx_loop")  # noqa: E731

    def laid_out(patch):
        instrument.load_patch(patch)
        instrument.set_time(0.1)
        instrument.run_frame()
        blob, info = touchosc_export.for_patch(instrument.patch(), dict(instrument.graph.instances), "Rig")
        page, panels = chain_panels(blob)
        for holder in page.iter("node"):                # a script finds its neighbours by name
            names = [prop(n, "name") for n in holder.findall("children/node")]
            assert len(names) == len(set(names)), [x for x in names if names.count(x) > 1]
        assert info["left_out"] == []
        return {n: {a.split("/")[2] for c in group.findall("children/node") if c.get("type") in TOUCHED for a in paths(c)}
                for n, (_, group) in panels.items()}, [t for t in info["pages"] if t.startswith("FX return")]
    try:
        patch = json.loads(json.dumps(was))             # input 5: a new effect alone; input 6: another fed by it as well
        patch["instances"] += [{"id": "map", "module": "color"}, {"id": "mix", "module": "mixer"}]
        head = next(w["from"] for w in patch["wires"] if w["to"][0] == "fx_loop_kaleido")
        patch["wires"] += [{"from": head, "to": ["map", "picture"]}, {"from": ["map", "picture"], "to": ["fx_loop_router", "input5"]},
                           {"from": head, "to": ["mix", "a"]}, {"from": ["map", "picture"], "to": ["mix", "b"]},
                           {"from": ["mix", "picture"], "to": ["fx_loop_router", "input6"]}]
        fx(patch)["members"] += ["map", "mix"]
        fx(patch)["controls"] += [{"id": "map_hue", "name": "Hue", "param": ["map", "in_black"]},
                                  {"id": "mix_fade", "name": "Fade", "param": ["mix", "crossfade"]}]
        panels, tabs = laid_out(patch)
        assert {n: panels[n] for n in range(1, 5)} == {n: set(c) for n, c in enumerate(FX_CHAINS, 1)}
        assert (panels[5], panels[6], tabs) == ({"map"}, {"map", "mix"}, ["FX return"])
        gap = json.loads(json.dumps(patch))             # input 5 not wired yet
        gap["wires"] = [w for w in gap["wires"] if w["to"] != ["fx_loop_router", "input5"]]
        panels, tabs = laid_out(gap)
        assert sorted(panels) == [1, 2, 3, 4, 6] and tabs == ["FX return"]
        row = json.loads(json.dumps(patch))             # a row of choices among the faders: a panel with room keeps them all
        next(i for i in row["instances"] if i["id"] == "map")["module"] = "edges"
        fx(row)["controls"] = [c for c in fx(row)["controls"] if c["id"] != "map_hue"] + [
            {"id": f"map_{p}", "name": p, "param": ["map", p]}
            for p in ("threshold", "softness", "width", "source", "smoothing", "paint", "sharpness")]
        panels, tabs = laid_out(row)
        assert sorted(panels) == [1, 2, 3, 4, 5, 6] and tabs == ["FX return"]
        at = {prop(n, "name"): frame(n) for n in chain_panels(touchosc_export.for_patch(
            instrument.patch(), dict(instrument.graph.instances), "Rig")[0])[1][6][1].iter("node")}
        source, bypass, fader = at["map_source"], at["map_bypass"], at["map_threshold"]
        assert source[1] == bypass[1] and source[0] > bypass[0] + bypass[2]        # two choices: beside the Bypass,
        assert source[2] < 260 and fader[1] < bypass[1] + bypass[3] + 20           # no wider than they need, the faders right under
        many = json.loads(json.dumps(patch))            # more Controls than a panel holds
        for n in range(6):
            many["instances"].append({"id": f"more{n}", "module": "color"})
            many["wires"].append({"from": [f"more{n - 1}" if n else "mix", "picture"], "to": [f"more{n}", "picture"]})
            fx(many)["members"].append(f"more{n}")
            fx(many)["controls"] += [{"id": f"m{n}_{p}", "name": f"{p} {n}", "param": [f"more{n}", p]}
                                     for p in ("in_black", "in_white", "levels_gamma", "out_black")]
        next(w for w in many["wires"] if w["to"] == ["fx_loop_router", "input6"])["from"] = ["more5", "picture"]
        panels, tabs = laid_out(many)
        assert {n: panels[n] for n in range(1, 6)} == {**{n: set(c) for n, c in enumerate(FX_CHAINS, 1)}, 5: {"map"}}
        assert "more0" in panels[6] and tabs[:2] == ["FX return", "FX return 2"]
    finally:
        instrument.load_patch(was)


def test_every_perform_view_entry_has_a_control_however_many_spill_off_the_strip(instrument):
    """Perform view entries beyond the strip's room go on Perform pages, whose tabs narrow the
    strip: drawn again till what spills stops changing, so none is lost on the way."""
    patch = instrument.patch()
    patch["perform"] += [{"param": [iid, "bypass"], "name": f"{iid} bypass"}
                         for iid, inst in instrument.graph.instances.items() if inst.manifest.mix]
    blob, info = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Rig")
    sent_to = {a for n in tree(blob).iter("node") for a in paths(n)}
    for e in patch["perform"]:
        inst, p = e["param"]
        assert any(a.startswith(f"/lumensynth/{inst}/{p}") for a in sent_to), e
    assert info["left_out"] == []
    assert any(t.startswith("Perform") for t in info["pages"])


def test_two_matrices_feeding_the_pickers_have_their_slot_tabs_in_patch_order(instrument):
    """A second Matrix feeding a picker gets a Source panel of its own; its slot tabs follow the
    first's on the top row, as they come in the patch."""
    patch = instrument.patch()
    patch["instances"].append({"id": "more", "module": "matrix"})
    patch["wires"] += [{"from": ["gen_plasma", "picture"], "to": ["more", "input1"]},
                       {"from": ["more", "output1"], "to": ["side_a_src1", "input9"]}]
    instrument.load_patch(patch)
    blob, _ = instrument_layout(instrument)
    texts = [t for t, _, _, _ in tab_row(blob, "master")]
    assert texts[0] == "Setup" and texts[1:10] == ["Cam 1", "Cam 2", "PTZ", "Deck 1", "Deck 2", "Clip", "FX", "FX send", "Aux"]
    assert texts[10].endswith("Output 1") and texts[11:] == ["Dest", "Colors", "Perform"]
    assert len({p for _, p, _, _ in tab_row(blob, "master")[1:11]}) == 2


def test_the_spare_output_of_the_source_matrix_is_not_counted_as_laid_out(instrument):
    """A Matrix's spare output (the next to wire, nothing downstream) has no slot tab and no
    crosspoint row: the count leaves it out."""
    m = instrument.graph.instances["sources"]
    wired = [p.id for p in m.manifest.parameters if p.port is not None and p.port[0] == "output"]
    assert wired[-1] == "output10"                      # the spare, after Aux
    blob, info = instrument_layout(instrument)
    addressed = {"".join(p.findtext("value") for p in m_.findall("path/partial"))
                 for n in tree(blob).iter("node") for m_ in n.findall("messages/osc")}
    assert "/lumensynth/sources/output10" not in addressed and info["left_out"] == []
    assert {f"/lumensynth/sources/output{k}" for k in range(1, 10)} <= addressed
    assert info["laid_out"] == 322                      # 330 before the Routers' Quantizes gave way to the global one (#903); 302 before each FX chain's Controls for its panel (#889); 314 before the FX return's level and Aux, and its Color and Geometry gone (#882); 305 before the Colours page, three each of three patterns (#867); 303 before NDI PTZ's Gain and Max speed; 305 before Routing settings: the Matrices' Take only with Use take on; 325 before the input Groups' standby-clip routers went (their Program, Preview, Take, Quantize); the slots' Luma keys (4 x 4); the Mirrors mix's level on the Mirrors page; #654: the Composition's Hue rotate and Saturation; #632: the Destinations' spare output5 not; #631: its outputs, Take, Use take and Quantize; 280 before #548's review: output9 counted; #568's Inverts;
                                                        # #586: each side's kaleidoscope source X, Y, zoom and spin for its centre;
                                                        # #595: the Composition's Kuwahara (paint, paint_mix) gone
                                                        # the FX return's chains behind a Bus router, for MilkDrop's controls


def test_a_re_entry_played_on_the_perform_view_keeps_its_page_there_and_an_input_keeps_setup(instrument):
    """The Matrix's Re-entries (the composition, the mirrors) are played from Perform, so they stay
    there; a camera Group, even with a Control on the Perform view, stays an input under Setup."""
    patch = instrument.patch()
    patch.setdefault("perform", []).append({"param": ["uvc1_geo", "zoom"]})
    blob, _ = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Rig")
    setup = [t for t, _, _, _ in tab_row(blob, "setup_tabs")]
    assert "UVC Camera 1" in setup and "Composition" not in setup and "Mirrors" not in setup


def test_a_blend_mode_shows_eight_modes_short_each_50_right_of_its_full(instrument):
    """The maintainer's eight (BLEND_STEPS), short to fit a step: the Mixer's crossfader row shows the
    five that aren't 50 modes (its 50 modes, #811, differ only on Linear and Equal power); a Compositor's grid shows all eight, two a line,
    Alpha beside Mask, then each Resolume mode with its 50 to its right. The app keeps every mode.
    The crossfader, A2 and B2 have Reveal ("reveal" on their Controls) where the mirrors and the logo have Mask."""
    blob, _ = instrument_layout(instrument)
    texts = {prop(n, "name"): text_of(n) for n in tree(blob).iter("node") if n.get("type") == "LABEL"}
    def steps(name):                                # a row's, or all its lines'
        return [w for n in tree(blob).iter("node") if n.get("type") == "RADIO"
                and re.fullmatch(name + r"(_line\d+)?", prop(n, "name")) for w in prop(n, "tag").split()[2:]]
    assert steps("crossfader_mode") == ["alpha", "reveal", "add", "difference", "difference_inverted"]
    texts.update({re.sub(r"_line\d+_", "_", name): t for name, t in texts.items()})     # a panel's lines are named apart
    assert [texts[f"crossfader_mode_{c}"] for c in ("alpha", "reveal", "add", "difference", "difference_inverted")] == \
        ["Alpha", "Reveal", "Add", "Diff", "IDiff"]
    mirrors = [steps(f"mirror{n}_mix_mode") for n in (1, 2, 3)]
    assert all("mask" in m and "reveal" not in m for m in mirrors)
    assert steps("page1_into_mode") == ["alpha", "reveal", "add", "add_50", "difference", "difference_50",
                                        "difference_inverted", "difference_inverted_50"]


def test_an_input_named_like_the_routing_stays_with_the_inputs(instrument):
    """Setup's tab row puts the inputs before the Routing settings, by what each page is, not its name."""
    patch = instrument.patch()
    next(g for g in patch["groups"] if g["id"] == "uvc1")["name"] = "Routing cam"
    blob, _ = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Rig")
    texts = [t for t, _, _, _ in tab_row(blob, "setup_tabs")]
    assert texts.index("Routing cam") < texts.index("Routing settings")


def test_a_take_on_a_shared_page_takes_its_tabs_colour_and_stops_its_blink(instrument):
    """A Take that blinks (ARMED_SCRIPT) and follows the tab row (TARGET_SCRIPT): changing tab
    hides or shows it, gives it the tab's colour (#568), then stops the blink, which takes that
    colour as its own, so no amber sticks."""
    blob, _ = instrument_layout(instrument)
    both = [prop(n, "script") for n in tree(blob).iter("node")
            if "function retargeted()" in (prop(n, "script") or "") and "onReceiveNotify" in (prop(n, "script") or "")
            and "Remembered values" not in prop(n, "script") and "A grid's Bypass" not in prop(n, "script")]
    assert not any("Remembered values" in s and "armed" in s for s in
                   (prop(n, "script") or "" for n in tree(blob).iter("node")))  # both define retargeted()
    assert both
    for script in both:
        notify = script.split("function onReceiveNotify")[1].split("\nend\n")[0]
        assert "self.visible = has" in notify
        assert notify.index("self.color = Color(value[3]") < notify.index("retargeted()")
        retarget = script.split("function retargeted()")[1].split("\nend")[0]
        assert "armed = false" in retarget and "base = self.color" in retarget


def test_a_bus_row_is_its_program_over_its_preview_unnamed_then_take(instrument):
    """#727: the Program row unnamed, its steps named after what feeds each, the Preview under it
    2/3 its height (the maintainer's), with no names (the row above says them), which tells them
    apart; its Take beside, and no Quantize (#903). The sources take the room: 10 of them would still share the line."""
    blob, _ = instrument_layout(instrument)
    page = pages(blob)[0]
    kids = {prop(n, "name"): n for n in page.findall("children/node")}
    program, preview, take = kids["page1_m0_program"], kids["page1_m0_preview"], kids["page1_m0_take"]
    px, py, pw, ph = frame(program)
    vx, vy, vw, vh = frame(preview)
    assert (vx, vw) == (px, pw) and vy > py + ph and vh == ph * 2 // 3
    assert not [n for n in kids if n.startswith("page1_m0_preview_")]                  # no names
    assert "page1_m0_program_name" not in kids and not any("quantize" in n for n in kids)
    assert [text_of(kids[f"page1_m0_program_{i}"]) for i in (1, 4)] == ["Cam 1", "Deck 1"]
    assert frame(take)[0] > px + pw and frame(take)[1] == py
    assert pw / int(prop(program, "steps")) >= 76                                       # the sources: wide
    room = touchosc_export.SIZE[0] - 2 * touchosc_export.MARGIN - frame(take)[2] - touchosc_export.GAP
    assert room / 10 >= 70 and touchosc_export.FULL_STEPS > 10


def test_a_geometry_cluster_holds_its_rows_and_groups_follow_the_chain(as_buttons, instrument):
    """As the rig's layer page, the geometry (its XY pad, Zoom, Rotate, Flips and its Mirror) is one
    cluster, so the colour faders beside it stand taller than if Mirror took a line across the
    page; Mirror is a grid at its right, between the Flips and the blend grid (the maintainer's
    choice), so its XY pad and faders run the cluster's height, as tall as the colour faders (a
    fader's name inside its foot, the maintainer's choice; the pad's under it); its
    Bypass sits right after its name; and a page's groups run left to right as the signal does
    (#590): a source's Colour, then its Geometry; the Composition's Feedback before its Pan and zoom."""
    blob, _ = instrument_layout(instrument)
    kids = {prop(n, "name"): n for n in pages(blob)[0].findall("children/node")}
    xy, mirror, hue, zoom, flip, blend = (frame(kids[n]) for n in (
        "page1_m3_position_x", "page1_m3_mirror", "page1_m1_hue_shift", "page1_m3_scale", "page1_m3_flip_h", "page1_into_mode"))
    assert hue[0] + hue[2] < xy[0] < zoom[0] < flip[0] < flip[0] + flip[2] <= mirror[0] < mirror[0] + mirror[2] < blend[0]
    under = touchosc_export.LABEL_H                 # a fader's name inside its foot, an XY pad's under it
    assert (xy[1], xy[1] + xy[3] + under) == (hue[1], hue[1] + hue[3]) == (zoom[1], zoom[1] + zoom[3]) and xy[2] == xy[3]
    hue_name = frame(kids["page1_m1_hue_shift_name"])
    assert hue[1] < hue_name[1] and hue_name[1] + hue_name[3] == hue[1] + hue[3]
    assert mirror[3] >= touchosc_export.LINE_H and mirror[2] >= 2 * touchosc_export.BUTTON
    name = next(frame(n) for n in kids.values() if (prop(n, "name") or "").endswith("_group") and text_of(n) == "Geometry")
    bypass = frame(kids["page1_side_a_s1_geo_bypass"])
    assert bypass[0] == name[0] + name[2] + touchosc_export.GAP and bypass[1] == name[1]
    comp = next(p for p in pages(blob) if any(prop(n, "name") == "comp_geo_position_x" for n in p.iter("node")))
    heads = [text_of(n) for n in comp.findall("children/node") if (prop(n, "name") or "").endswith("_group")]
    assert heads.index("Feedback") < heads.index("Pan and zoom")


def test_a_page_spreads_over_its_width_and_height(instrument):
    """#590: as the rig's pages, a page's groups spread across it (the FX page's run to its right
    edge), each fader half its column, up to PAGE_FADER_MAX, as much room between as the rig's
    effect pages have (the maintainer: narrower, more space between), and a Setup
    page in as few bands as hold it, its faders taller (UVC Camera 1's take its height)."""
    blob, _ = instrument_layout(instrument)
    fx = next(p for p in pages(blob) if prop(p, "name") == "page2")         # A FX and B FX
    faders = [frame(n) for n in fx.findall("children/node") if n.get("type") == "FADER"]
    assert max(x + w for x, _, w, _ in faders) > touchosc_export.SIZE[0] - 120
    assert max(w for _, _, w, _ in faders) <= touchosc_export.PAGE_FADER_MAX
    for top in {y for _, y, _, _ in faders}:        # each band's (or cluster's) faders, left to right
        xs = sorted(f for f in faders if f[1] == top)
        assert all(b[0] - (a[0] + a[2]) >= a[2] for a, b in zip(xs, xs[1:]))
    uvc = next(p for p in setup_pages(blob) if any(prop(n, "name") == "uvc1_color_saturation" for n in p.iter("node")))
    sat = next(frame(n) for n in uvc.iter("node") if prop(n, "name") == "uvc1_color_saturation")
    assert sat[3] > touchosc_export.SETUP_PAGE_H * 2 // 3


def test_no_control_name_is_wider_than_its_label(instrument):
    """#590: a control's name, under it or before its row, is drawn at a size it fits at
    (TEXT_PX) in every page; one named after its group drops the group's word, even shortened
    ("Kaleido source zoom" under Kaleidoscope: "Source zoom")."""
    blob, _ = instrument_layout(instrument)
    clipped = [(prop(n, "name"), text_of(n)) for n in tree(blob).iter("node")
               if n.get("type") == "LABEL" and (prop(n, "name") or "").endswith("_name")
               and len(text_of(n)) * touchosc_export.TEXT_PX.get(int(prop(n, "textSize")), 0) > frame(n)[2]]
    assert clipped == []
    assert "Source zoom" in [text_of(n) for n in tree(blob).iter("node") if n.get("type") == "LABEL"]


def test_timing_opens_a_panel_with_the_one_quantize_and_the_tempo(instrument):
    """The Timing popout (#903): its button at the crossfader's left shows the global Quantize; its panel,
    hidden, lies over Perform's pages alone, so the tab row and what is under it stay in reach, and
    holds the global Quantize, the tempo's buttons and the bar. No other Quantize is in the layout."""
    blob, _ = instrument_layout(instrument)
    kids = {prop(n, "name"): n for n in perform_group(blob).findall("children/node")}
    timing, tap, fader, panel = (kids[k] for k in (TIMING, "tap", "crossfader_crossfade", f"{TIMING}_panel"))
    assert frame(timing)[0] + frame(timing)[2] < frame(fader)[0] and frame(fader)[0] + frame(fader)[2] < frame(tap)[0]
    assert frame(timing)[1] == frame(tap)[1] == frame(fader)[1]
    assert paths(kids[f"{TIMING}_shows"]) == ["/lumensynth/quantize/label"]
    assert ("/lumensynth/quantize/label", ["Beat"]) in instrument.controls()
    assert prop(timing, "tag") == prop(panel, "name") and prop(panel, "visible") == "0"
    assert prop(perform_group(blob).findall("children/node")[-1], "name") == f"{TIMING}_panel"      # over the rest
    x, y, w, h = frame(panel)
    assert (x, w) == (0, touchosc_export.SIZE[0]) and y >= touchosc_export.TOP_H and y + h <= touchosc_export.TAB_Y
    inside = {prop(n, "name"): n for n in panel.findall("children/node")}
    assert prop(inside[f"{TIMING}_quantize"], "tag") == "names /lumensynth/quantize immediate next_beat next_bar"
    assert prop(inside[f"{TIMING}_bar"], "tag") == "numbers /lumensynth/beats_per_bar 2 3 4 5 6 7 8"
    sends = {paths(n)[0] for n in inside.values() if n.get("type") == "BUTTON" and paths(n)}
    assert sends == {f"/lumensynth/{a}" for a in ("tempo_down", "tempo_up", "halve_tempo", "double_tempo", "resync")}
    for n in inside.values():                       # each in the panel, a full touch target
        nx, ny, nw, nh = frame(n)
        assert nx >= 0 and ny >= 0 and nx + nw <= w and ny + nh <= h
        if n.get("type") in ("BUTTON", "RADIO"):
            assert nh >= 44 and nw / int(prop(n, "steps") or 1) >= 44
    every = {a for n in tree(blob).iter("node") for a in paths(n)} | \
        {prop(n, "tag").split()[1] for n in tree(blob).iter("node") if n.get("type") == "RADIO"}
    assert {a for a in every if a.endswith("/quantize")} == {"/lumensynth/quantize"}


def test_the_tap_shows_the_tempo_the_host_sends(instrument):
    """Tap's label is the master tempo, the host's feedback on /lumensynth/bpm."""
    blob, _ = instrument_layout(instrument)
    bpm = next(n for n in perform_group(blob).findall("children/node") if prop(n, "name") == "tap_bpm")
    assert paths(bpm) == ["/lumensynth/bpm"]
    assert ("/lumensynth/bpm", ["120.0"]) in instrument.controls()


def frame(n):
    v = n.find("properties/property[key='frame']/value")
    return tuple(float(v.findtext(k)) for k in "xywh")


def frames_at(n):
    """A Source panel control's frame for each input it moves for, from its tag's "at" lines (frame_line)."""
    return {int(m[1]): tuple(float(v) for v in m[2].split())
            for m in re.finditer(r"^at (\d+)=(.*)$", prop(n, "tag") or "", re.M)}


def blocks_of(n):
    """The inputs a Source panel fader or pad plays, from its tag's "<input>=<name>" lines."""
    if prop(n, "script") == touchosc_export.POPOUT_SCRIPT:      # its lines are "<input> <panel> ..."
        return [int(m[1]) for m in re.finditer(r"^(\d+) ", prop(n, "tag") or "", re.M)]
    return [int(m[1]) for m in re.finditer(r"^(\d+)=", prop(n, "tag") or "", re.M)]


TOUCHED = ("FADER", "BUTTON", "RADIO", "XY")


def parents(blob):
    """Each Group holding controls, with the size it has: (node, (w, h))."""
    root = tree(blob).find("node")
    w = touchosc_export.SIZE[0]
    bars = [n for n in root.findall("children/node") if is_bar(n)]
    return ([(root, touchosc_export.SIZE), (perform_group(blob), touchosc_export.SIZE)]
            + [(p, (w, touchosc_export.PAGE_H)) for p in pages(blob)]
            + [(p, frame(p)[2:]) for p in top_pages(blob)] + [(p, frame(p)[2:]) for p in bars]
            + [(g, frame(g)[2:]) for p in top_pages(blob) for g in p.findall("children/node")     # an XY panel's (#632)
               if g.get("type") == "GROUP"]
            + [(p, (w, touchosc_export.SETUP_PAGE_H)) for p in setup_pages(blob)])


def per_input(n):
    """A Source panel fader, pad or preset, or the popout's button: shown, and placed (frames_at), per input routed."""
    script = prop(n, "script") or ""
    return script.startswith(touchosc_export.NEST_FADER_SCRIPT) or script in (touchosc_export.PRESET_SCRIPT, touchosc_export.POPOUT_SCRIPT)


def test_no_control_overlaps_another_or_leaves_its_page(instrument):
    """docs/touchosc-style.md rule 4; on the Source panel, for each input the output may route, the
    controls it shows where they stand for it."""
    blob, _ = instrument_layout(instrument)
    seen = 0
    for parent, (pw, ph) in parents(blob):
        kids = [n for n in parent.findall("children/node") if n.get("type") in TOUCHED
                and not re.search(r"^menu_.*_close$|_shield$", prop(n, "name") or "")]    # a menu's shade under its tiles, a popout's
        fixed = [frame(n) for n in kids if not per_input(n)]
        moving = [n for n in kids if per_input(n)]
        inputs = sorted({k for n in moving for k in blocks_of(n)})
        for boxes in [fixed] + [fixed + [frames_at(n).get(k, frame(n)) for n in moving if k in blocks_of(n)]
                                for k in inputs]:
            for x, y, bw, bh in boxes:
                assert 0 <= x and x + bw <= pw and 0 <= y and y + bh <= ph
            for i, a in enumerate(boxes):
                for b in boxes[i + 1:]:
                    assert a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1], (a, b)
        seen += len(inputs)
    assert seen > 20                                    # the Source panel's inputs


# --- The rig's style, docs/touchosc-style.md (scoobiekw/MagicLumenSynth#568)

# The web controller draws touchosc_wire.tree of the layout TouchOSC is served (#685): the rules
# below run against both, the tree read back as the XML these helpers read.
def _value_xml(kind, v, el):
    if kind in ("r", "c"):
        for k, x in zip("xywh" if kind == "r" else "rgba", v):
            ET.SubElement(el, k).text = f"{float(x):.7g}"           # float32s, as sent
    elif kind == "b":
        el.text = "1" if v else "0"
    elif kind == "f":
        el.text = f"{float(v):.7g}"
    else:
        el.text = str(v)


def _node_xml(n, parent):
    types = {v: k for k, v in touchosc_wire.TYPES.items()}
    el = ET.SubElement(parent, "node", ID=n[0], type=types[n[1]])
    props = ET.SubElement(el, "properties")
    for kind, key, value in n[2]:
        p = ET.SubElement(props, "property", type=kind)
        ET.SubElement(p, "key").text = key
        _value_xml(kind, value, ET.SubElement(p, "value"))
    values = ET.SubElement(el, "values")
    for key, locked, ldc, default, _, pull in n[3]:
        v = ET.SubElement(values, "value")
        for tag, text in (("key", key), ("locked", int(locked)), ("lockedDefaultCurrent", int(ldc)),
                          ("default", default), ("defaultPull", pull)):
            ET.SubElement(v, tag).text = str(text)
    messages = ET.SubElement(el, "messages")
    partials = {v: k for k, v in touchosc_wire.PARTIALS.items()}
    conversions = {v: k for k, v in touchosc_wire.CONVERSIONS.items()}
    conditions = {v: k for k, v in touchosc_wire.CONDITIONS.items()}
    for enabled, send, receive, feedback, _, connections, triggers, path, args in n[4][1]:
        m = ET.SubElement(messages, "osc")
        for tag, flag in (("enabled", enabled), ("send", send), ("receive", receive), ("feedback", feedback)):
            ET.SubElement(m, tag).text = "1" if flag else "0"
        ET.SubElement(m, "connections").text = connections
        ts = ET.SubElement(m, "triggers")
        for var, condition in triggers:
            t = ET.SubElement(ts, "trigger")
            ET.SubElement(t, "var").text = var
            ET.SubElement(t, "condition").text = conditions[condition]
        for tag, parts in (("path", path), ("arguments", args)):
            holder = ET.SubElement(m, tag)
            for type_, conversion, value, lo, hi in parts:
                q = ET.SubElement(holder, "partial")
                for k, text in (("type", partials[type_]), ("conversion", conversions[conversion]),
                                ("value", value), ("scaleMin", f"{float(lo):.7g}"), ("scaleMax", f"{float(hi):.7g}")):
                    ET.SubElement(q, k).text = text
    children = ET.SubElement(el, "children")
    for c in n[5]:
        _node_xml(c, children)


def served(blob):
    """`blob` (a .tosc's bytes) as the web controller draws it: touchosc_wire.tree of its XML,
    read back into a .tosc's bytes."""
    root = ET.Element("lexml", version="5")
    _node_xml(touchosc_wire.tree(zlib.decompress(blob)), root)
    return zlib.compress(ET.tostring(root))


@pytest.fixture(params=["tosc", "page"])
def styled(request):
    """The instrument's layout as a rule below reads it: the .tosc's, or the page's (served)."""
    def layout(h):
        blob, rest = instrument_layout(h)
        return (blob if request.param == "tosc" else served(blob)), rest
    return layout


def colour_of(n):
    v = n.find("properties/property[key='color']/value")
    return tuple(round(float(v.findtext(k)), 2) for k in "rgb")


def tab_colours_of(blob, name):
    """A tab row's colours, each step's: (its BOX's, the one its tag carries)."""
    kids = {prop(n, "name"): n for n in tree(blob).iter("node")}
    kids.update({f"master_{k + 1}_tab": kids[f"bar_{w.split(':')[0]}_box"]
                 for k, w in enumerate(prop(kids["master"], "tag").split()[1:]) if w.split(":")[0] in ("setup", "perform")})
    words = prop(kids[name], "tag").split()[1:]
    return [(colour_of(kids[f"{name}_{k + 1}_tab"]),
             tuple(round(int(w.split(":")[3][i:i + 2], 16) / 255, 2) for i in (0, 2, 4))) for k, w in enumerate(words)]


def near(a, b):
    return all(abs(x - y) <= 0.01 for x, y in zip(a, b))


def test_a_top_bar_picks_the_page_and_nothing_sits_under_the_crossfader(instrument, styled):
    """Rule 1 (#727): a top bar of labelled items 44 high, Perform at its left, Inputs, Routing and
    Setup menus (Setup at the far right), over every page; the crossfader's row the lowest control,
    20 clear under it (the Home indicator's); Perform's tab row under its pages, spanning the margins."""
    blob, _ = styled(instrument)
    w, h = touchosc_export.SIZE
    bar = bar_kids(blob)
    items = [n for n in bar.values() if n.get("type") == "BUTTON" and (prop(n, "name") or "").startswith("bar_")]
    texts = {prop(n, "name"): text_of(n) for n in bar.values() if (prop(n, "name") or "").endswith("_label")}
    assert [texts[f"{prop(n, 'name')}_label"] for n in items] == ["Perform", "Inputs \u25be", "Routing \u25be", "Setup \u25be", ""]
    frames = {prop(n, "name"): frame(n) for n in items}
    assert all(f[1] + f[3] <= touchosc_export.TOP_H and f[3] >= 44 and f[2] >= 44 for f in frames.values())
    assert frames["bar_perform"][0] == touchosc_export.MARGIN
    assert frames["bar_setup"][0] + frames["bar_setup"][2] == w - touchosc_export.MARGIN
    assert prop(bar["bar_tab"], "visible") == "0"                    # a menu's page's tab: once one shows
    for page in pages(blob) + top_pages(blob):
        assert frame(page)[1] + min([frame(n)[1] for n in page.findall("children/node")
                                     if n.get("type") in TOUCHED] or [0]) >= touchosc_export.TOP_H, prop(page, "name")
    lowest = max(frame(n)[1] + frame(n)[3] for n in tree(blob).iter("node") if n.get("type") in TOUCHED
                 and prop(n, "visible") != "0" and not (prop(n, "name") or "").startswith("menu_"))
    perform = {prop(n, "name"): frame(n) for n in perform_group(blob).findall("children/node")}
    assert lowest == perform["crossfader_crossfade"][1] + perform["crossfader_crossfade"][3] == h - touchosc_export.CLEAR
    tabs = next(n for n in perform_group(blob).findall("children/node") if prop(n, "name") == "tabs")
    assert all(frame(p)[1] + frame(p)[3] <= frame(tabs)[1] for p in pages(blob))
    x, _, rw, _ = frame(tabs)
    assert (x, rw) == (touchosc_export.MARGIN, w - 2 * touchosc_export.MARGIN)


def test_the_bar_s_menus_hold_a_tile_per_page_and_close(instrument, styled):
    """Rule 1 (#727): Inputs holds the Source panel's slot tabs, Routing the Destinations' page, Setup
    its tabs, each a tile at least 44 either way in its page's colour, that picks its page of the
    hidden master pager (MENU_SCRIPT's "go"), Setup's through its own hidden tab row; a press under
    the bar closes a menu. Each menu starts hidden."""
    blob, _ = styled(instrument)
    root = tree(blob).find("node")
    menus = {prop(n, "name"): n for n in root.findall("children/node") if (prop(n, "name") or "").startswith("menu_")}
    assert set(menus) == {"menu_inputs", "menu_routing", "menu_setup"}
    master = tab_row(blob, "master")
    for name, menu in menus.items():
        assert prop(menu, "visible") == "0"
        kids = {prop(n, "name"): n for n in menu.findall("children/node")}
        assert prop(kids[f"{name}_close"], "tag") == "close"
        assert frame(menu)[1] + frame(kids[f"{name}_close"])[1] == touchosc_export.TOP_H
        tiles = [n for k, n in kids.items() if k.endswith("_go")]
        assert tiles and all(frame(n)[2] >= 44 and frame(n)[3] >= 44 for n in tiles)
        assert all(prop(n, "script") == touchosc_export.MENU_SCRIPT for n in tiles)
    tiles = {prop(n, "name"): n for m in menus.values() for n in m.findall("children/node")}
    go = {text_of(n): prop(tiles[k + "_go"], "tag") for k, n in tiles.items() if k + "_go" in tiles}
    assert [k for k, (text, _, _, _) in enumerate(master) if text == "Dest"] == [int(go["Dest"][3:])]
    assert go["Cam 1"] == "go:1" and go["NDI PTZ"] == "go:0:setup_tabs:2"
    bar = next(n for n in root.findall("children/node") if prop(n, "name") == "bar")
    lines = prop(bar, "tag").split("\n")
    assert prop(bar, "script") == touchosc_export.BAR_SCRIPT and lines[0].split()[1] == "perform"
    assert [ln.split()[1] for ln in lines].count("setup") == len(tab_row(blob, "setup_tabs"))


def test_nothing_over_the_top_bar_takes_its_touches(instrument, styled):
    """TouchOSC gives a touch to the group on top, empty there or not: a menu whose group covered the bar
    left Perform dead while it was open (2026-12-26). The web page lets such a touch through, so only
    the layout shows it."""
    blob, _ = styled(instrument)
    kids = tree(blob).find("node").findall("children/node")
    names = [prop(n, "name") for n in kids]
    over = kids[names.index("bar") + 1:]
    assert {"menu_inputs", "menu_routing", "menu_setup"} <= {prop(n, "name") for n in over}
    covering = [prop(n, "name") for n in over if prop(n, "interactive") != "0" and frame(n)[2] and frame(n)[3]
                and frame(n)[1] < touchosc_export.TOP_H]
    assert covering == []


def test_what_opens_over_a_page_has_a_border_that_stands_out(instrument, styled):
    """Each menu, dropdown, popout and the Timing panel is framed in one light colour, whatever the page under it."""
    blob, _ = styled(instrument)
    every = {prop(n, "name"): n for n in tree(blob).iter("node")}
    panels = [n for n in every if re.search(r"^menu_[a-z]+$|_picker_panel$|_popout\d+$|^timing_panel$|^pop_back$", n or "")]
    assert len(panels) > 8
    for name in panels:
        edge = every[name + "_edge"]
        assert prop(edge, "outline") == "1" and prop(edge, "background") == "0" and prop(edge, "interactive") == "0"
        behind = every.get(name + "_back") or every.get(name + "_box") or every.get(name + "_panel")
        assert behind is None or frame(edge) == frame(behind)


def test_each_module_stands_on_a_card_of_its_own(instrument, styled):
    """Rule 2 (#727): on Perform and Setup pages each instance's name, Bypass and controls stand on
    its card, its colour at 13% with a 50% outline, cards 8 or more apart, none inside another's;
    a Bypass's card dims and shades its controls while it is on (BYPASS_SCRIPT)."""
    blob, _ = styled(instrument)
    seen = 0
    for page in pages(blob) + setup_pages(blob) + [panel for _, panel in chain_panels(blob)[1].values()]:   # a chain's panel too (#889)
        kids = page.findall("children/node")
        cards = {prop(n, "name"): frame(n) for n in kids if (prop(n, "name") or "").endswith("_card")}
        boxes = list(cards.values())
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                gap = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]), b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]))
                assert gap >= 8, (prop(page, "name"), a, b)
        for n in kids:
            name = prop(n, "name") or ""
            if name.endswith("_card"):
                c = n.find("properties/property[key='color']/value")
                assert float(c.findtext("a")) == touchosc_export.CARD_FILL
                edge = next(k for k in kids if prop(k, "name") == name + "_edge")
                assert float(edge.find("properties/property[key='color']/value").findtext("a")) == touchosc_export.CARD_EDGE
                seen += 1
            if name.endswith("_bypass") and n.get("type") == "BUTTON" and name + "_card" in cards:
                assert touchosc_export.BYPASS_SCRIPT in prop(n, "script")
                x, y, w, h = cards[name + "_card"]
                bx, by, bw, bh = frame(n)
                assert x <= bx and bx + bw <= x + w and y <= by and by + bh <= y + h
        for n in kids:                                  # every control on a card, or on a line, or a page's grid
            if not boxes or n.get("type") not in TOUCHED or frame(n)[1] < min(c[1] for c in boxes):
                continue
            fx, fy, fw, fh = frame(n)
            inside = [c for c in boxes if c[0] <= fx and fx + fw <= c[0] + c[2] and c[1] <= fy and fy + fh <= c[1] + c[3]]
            assert len(inside) == 1 or "_into_" in prop(n, "name") or "mode" in prop(n, "name"), (prop(n, "name"), frame(n))
    assert seen > 35                                    # 39: 41 with the FX return's Color and Geometry (#882)
    ids = [n.get("ID") for n in tree(blob).iter("node") if (prop(n, "name") or "").endswith(("_card", "_card_edge"))]
    assert len(ids) == len(set(ids))                    # a card a part, each its own node
    a1 = {prop(n, "name"): n for n in pages(blob)[0].findall("children/node")}
    black, invert = frame(a1["page1_m2_black"]), frame(a1["page1_m1_invert"])     # Luma key's own, not under Colour's
    assert black[0] > invert[0] + invert[2]


def test_a_tab_its_level_and_its_page_share_a_colour(instrument, styled):
    """Rule 2: each Perform tab in the rig's colours, in order (the Master's Composition its
    magenta), dim behind and full when picked; the level under it and its page's controls in the
    same colour; a page several tabs share carries each tab's colour to its controls."""
    blob, _ = styled(instrument)
    tabs = tab_row(blob)
    colours = tab_colours_of(blob, "tabs")
    assert all(near(box, tag) for box, tag in colours)
    perform = [box for box, _ in colours]
    assert [near(c, e) for c, e in zip(perform, touchosc_palette.LAYER_COLOURS[:10])] == [True] * 10
    assert near(perform[-1], touchosc_palette.MASTER_COLOUR) and tabs[-1][0] == "Composition"
    assert len(set(perform)) == len(perform)                       # one colour per layer
    root = perform_group(blob)
    nodes = {prop(n, "name"): n for n in root.findall("children/node")}
    box = next(n for n in root.iter("node") if prop(n, "name") == "tabs_1_tab")
    assert float(box.find("properties/property[key='color']/value").findtext("a")) == touchosc_export.TAB_OFF
    assert near(colour_of(nodes["tabs"]), perform[0])             # the picked tab: full
    levels = {"A1": "side_a_blend_opacity2", "B1": "side_b_blend_opacity2", "Logo": "comp_opacity2",
              "Mirrors": "mirrors_mix_crossfade", "Composition": "comp_opacity1"}
    for k, (text, page, t, n) in enumerate(tabs):
        if text in levels:
            assert near(colour_of(nodes[levels[text]]), perform[k]), text
        controls = played(next(p for p in pages(blob) if prop(p, "name") == page))
        if t == 1:
            assert controls and all(near(colour_of(c), perform[k]) for c in controls), text
        else:                                                       # recoloured as the tab points them
            page_of = next(p for p in pages(blob) if prop(p, "name") == page)
            picked = [n for n in page_of.findall("children/node") if (prop(n, "name") or "").endswith("_picked")]
            assert all("Color(value[3], value[4], value[5])" in prop(c, "script") for c in picked
                       + [c for c in controls if not prop(c, "name").endswith("_picker")]), text     # a picker's: its label recolors it
    assert "self.color = Color(c[1], c[2], c[3])" in prop(nodes["tabs"], "script")


def test_the_master_row_and_setup_colour_their_pages_as_the_rigs_outer_pager(instrument, styled):
    """Rule 2 on the master row (Setup grey, the slot tabs and the Destinations' in the rig's outer
    pager's colours, Perform the Master's tab's, the way back to the show) and Setup's tab row: the Source panel in its first slot tab's colour,
    the Destinations' page and each input's page in its tab's (a Safe Salvo red)."""
    blob, _ = styled(instrument)
    master = [box for box, _ in tab_colours_of(blob, "master")]
    assert [near(c, e) for c, e in zip(master[1:11], touchosc_palette.SLOT_COLOURS[:10])] == [True] * 10
    assert near(master[12], touchosc_palette.MASTER_COLOUR) and near(master[0], touchosc_palette.SETUP_COLOUR)
    dest = [n for n in destinations_page(blob).findall("children/node") if n.get("type") in TOUCHED]
    assert dest and all(near(colour_of(n), touchosc_export.SAFE_COLOUR if "Safe" in (prop(n, "tag") or "") else master[10])
                        for n in dest)
    nest = [n for n in nest_page(blob).findall("children/node") if n.get("type") in TOUCHED and prop(n, "interactive") != "0"]
    assert nest and all(near(colour_of(n), master[1]) for n in nest)
    setup = [box for box, _ in tab_colours_of(blob, "setup_tabs")]
    by_name = {prop(p, "name"): p for p in setup_pages(blob)}
    for (text, page, _, _), c in zip(tab_row(blob, "setup_tabs"), setup):
        assert all(near(colour_of(n), c) for n in played(by_name[page])), text


def test_a_tab_continuing_a_page_keeps_its_colour():
    """A1, A1 2, Logo, Logo 2, Logo 3, UVC Camera 1, UVC Camera 2, Composition: a page's more
    pages its colour; two Groups whose names only look like a continuation ("UVC Camera 1",
    "UVC Camera 2") each their own."""
    more = [False, True, False, True, True, False, False, False]
    palette = [(k / 10, 0, 0) for k in range(10)]
    got = touchosc_export.tab_colours(more, palette, {7: (1, 1, 1)})
    assert got == [palette[0], palette[0], palette[1], palette[1], palette[1], palette[2], palette[3], (1, 1, 1)]


def test_an_empty_palette_entry_keeps_the_rigs(instrument):
    blob, _ = touchosc_export.for_patch(instrument.patch(), dict(instrument.graph.instances), "Rig", {"layers": []})
    assert near(tab_colours_of(blob, "tabs")[0][0], touchosc_palette.LAYER_COLOURS[0])


class _P:
    def __init__(self, pid):
        self.id, self.type = pid, "float"


class _I:
    id = "cam"


def test_an_x_and_its_y_pair_whichever_comes_first_and_the_cap_keeps_them_whole():
    ip = {k: (_I, _P(k)) for k in ("tilt", "pan", "zoom", "offset_y", "offset_x")}
    played = [(k, ip[k]) for k in ("tilt", "zoom", "pan", "offset_y", "offset_x")]
    faders, pads = touchosc_export.nest_items(played)
    assert [f[0] for f in faders] == ["zoom"]
    assert [(x[0], y[0]) for x, y in pads] == [("pan", "tilt"), ("offset_x", "offset_y")]
    faders, pads = touchosc_export.nest_items(played, most=2)       # the pad counts as one: offset stays out whole
    assert [f[0] for f in faders] == ["zoom"] and [(x[0], y[0]) for x, y in pads] == [("pan", "tilt")]


def test_a_palette_replaces_the_rigs_colours(instrument):
    """for_patch's palette (Settings' colour coding): the tabs take it."""
    red = (0.5, 0.1, 0.1)
    blob, _ = touchosc_export.for_patch(instrument.patch(), dict(instrument.graph.instances), "Rig",
                                        {"layers": [red], "perform": (0.2, 0.2, 0.2)})
    perform = [box for box, _ in tab_colours_of(blob, "tabs")]
    assert all(near(c, red) for c in perform[:-1]) and near(perform[-1], touchosc_palette.MASTER_COLOUR)
    assert near(tab_colours_of(blob, "master")[-1][0], touchosc_palette.MASTER_COLOUR)   # Perform, last: the Master's
    patch = instrument.patch()
    patch["perform"] = [e for e in patch["perform"] if (e.get("name") or "").lower() != "master"]
    blob, _ = touchosc_export.for_patch(patch, dict(instrument.graph.instances), "Rig", {"perform": (0.2, 0.2, 0.2)})
    assert near(tab_colours_of(blob, "master")[-1][0], (0.2, 0.2, 0.2))       # no Master: the palette's


def norm_param(address):
    """(instance, parameter) of a /lumensynth/<instance>/<parameter>/norm address."""
    parts = address.split("/")
    return parts[2], parts[3]


def test_an_x_and_its_y_are_one_xy_pad_on_the_addresses_they_had(instrument, styled):
    """Rule 3: no page holds an X fader beside its Y fader (position_x and position_y, dx and dy,
    a PTZ head's pan and tilt...); each pad sends and follows both addresses, x then y, a block per
    tab or routed input; the PTZ head's pan and tilt are one pad on its Setup page and on the
    Source panel (its routed input's)."""
    blob, _ = styled(instrument)
    faders = {norm_param(a) for n in tree(blob).iter("node") if n.get("type") == "FADER"
              for a in paths(n) if a.endswith("/norm")}
    for iid, pid in faders:
        partner = "tilt" if pid == "pan" else pid[:-1] + "y" if pid.endswith("x") else None
        assert (iid, partner) not in faders, (iid, pid)
    pads = [n for n in tree(blob).iter("node") if n.get("type") == "XY"]
    for n in pads:
        msgs = [m for m in n.findall("messages/osc") if m.findtext("arguments/partial/value") in ("x", "y")]
        variables = [m.findtext("arguments/partial/value") for m in msgs]
        assert variables == ["x", "y"] * (len(msgs) // 2), prop(n, "name")
        enabled = [m.findtext("enabled") for m in msgs]
        assert enabled[::2] == enabled[1::2], prop(n, "name")
    pan = [n for n in pads if "/lumensynth/ndi_ptz_head/pan_speed" in paths(n)]       # as a joystick (#668)
    assert len(pan) == 2 and all("/lumensynth/ndi_ptz_head/tilt_speed" in paths(n) for n in pan)
    fed = dict(instrument.controls())
    for n in pads:
        for a in paths(n):
            if a.endswith("/norm"):
                assert a in fed and instrument.apply_control_message(a, [0.25]), a


def test_dragging_a_pad_up_moves_the_picture_up(instrument):
    """The app's modules count Y down the picture (CODING_STANDARDS.md) and a pad counts it up: a pad
    turns such a Y over as it sends it, follows it and starts, in the blocks of the parameters
    that say so ("down"), on its page and on the Source panel; every other axis goes as it is."""
    data, _ = touchosc_export.for_patch(instrument.patch(), dict(instrument.graph.instances), "Rig", saved=instrument.saved_patch())
    turned, straight = set(), set()
    for n in tree(data).iter("node"):
        if n.get("type") != "XY" or "reset:" not in (prop(n, "tag") or ""):      # a color pad picks a color
            continue
        entries, msgs = resets_of(n), n.findall("messages/osc")
        marks = next((w[len("ydown:"):] for w in prop(n, "tag").split() if w.startswith("ydown:")), "0" * len(entries))
        assert len(marks) == len(entries), prop(n, "name")
        for k, addresses in enumerate(entries):
            for m, address in zip(msgs[2 * k:2 * k + 2], addresses):
                _, iid, pid = address.rsplit("/", 2)
                p = instrument.graph.instances[iid].manifest.parameter(pid)
                ends = [float(m.findtext(f"arguments/partial/{e}")) for e in ("scaleMin", "scaleMax")]
                assert ends == ([1, 0] if p.down else [0, 1]), address
                if pid.endswith("y"):
                    assert marks[k] == str(int(p.down)), address
                    (turned if p.down else straight).add(instrument.graph.instances[iid].manifest.id)
                if m.findtext("enabled") == "1" and p.down:
                    inst = instrument.graph.instances[iid]
                    saved = touchosc_export.to_norm(p, instrument.saved_value(iid, pid), inst.values.range(p))
                    assert default_of(n, "y") == pytest.approx(1 - saved, abs=1e-6), address
    assert "geometry" in turned, (turned, straight)


def overlap(a, b):
    return not (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])


def test_the_nest_pads_stand_as_tall_as_the_faders_just_after_each_inputs_own():
    """Rule 3 on the Source panel: each input's XY pads just after its own last fader, so an input with fewer faders gives its pads their room; the pads as tall as the
    faders, square where they fit. The faders close up (to the rig's layer pages' pitch at most)
    for the input that needs it, and only that input's pads narrow, never below a touch target.
    None of an input's overlap or leave the page."""
    te = touchosc_export
    shapes = [(12, 2), (6, 2), (5, 1), (3, 0), (1, 1), (0, 0)]     # the instrument's
    _, _, faders, _, pads, _ = te.nest_frames(5, 12, 2, shapes=shapes)
    w = te.SIZE[0]
    assert len(faders) == 12 and faders[1][0] - faders[0][0] == round(te.NEST_PITCH_MIN * te.NEST_SCALE)
    _, fy, _, fh = faders[0]
    for (f, p), own_pads in zip(shapes, pads):
        assert len(own_pads) == p
        assert all(y == fy and ph == fh and pw >= 44 for _, y, pw, ph in own_pads)       # as tall as the faders
        boxes = faders[:f] + own_pads
        assert all(x + bw <= w - 20 for x, _, bw, _ in boxes)
        assert not any(overlap(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
        if f and own_pads:                                 # just after its own last fader
            assert min(x for x, _, _, _ in own_pads) < faders[f - 1][0] + 80
    assert [pw for _, _, pw, _ in pads[1] + pads[2] + pads[4]] == [fh] * 4   # square where they fit: PTZ, Cam 1
    assert all(pw < fh for _, _, pw, _ in pads[0])                     # Side A's re-entry: 12 faders, narrower
    _, _, faders, _, pads, _ = te.nest_frames(5, 8, 2)
    assert faders[1][0] - faders[0][0] > round(te.NEST_PITCH_MIN * te.NEST_SCALE)       # closed up only as needed
    assert [(pw, ph) for _, _, pw, ph in pads[0]] == [(faders[0][3], faders[0][3])] * 2
    assert te.nest_frames(5, 14, 0)[2:4] == te.nest_frames()[2:4]   # no pads: the rig's


def test_perform_and_setup_buttons_are_a_standard_ipads_touch_target(instrument, styled):
    """Rule 5, as the maintainer asked ("Buttons, scaled for standard iPad"): on Perform and Setup
    every button, Bypass and Take, and each step of a row of choices (a grid's lines too), is at
    least 44 px either way, Apple's 44 pt on a 1024 x 768 pt iPad, the tab rows' steps too (the
    master row's, below); a Preview under its Program (half height, as the rig's) aside."""
    blob, _ = styled(instrument)
    seen = 0
    for root in (perform_group(blob), setup_group(blob)):
        for n in root.iter("node"):
            name = prop(n, "name") or ""
            if n.get("type") not in ("BUTTON", "RADIO") or prop(n, "interactive") == "0":
                continue
            if name.endswith("_preview"):
                continue
            _, _, w, h = frame(n)
            if n.get("type") == "RADIO":
                steps = int(prop(n, "steps"))
                w, h = (w, h / steps) if prop(n, "orientation") == "0" else (w / steps, h)       # a column's down it
            assert w >= 44 and h >= 44, (name, w, h)
            seen += 1
    assert seen > 80
    master = next(n for n in tree(blob).find("node").findall("children/node") if prop(n, "name") == "master")
    assert frame(master)[3] >= 44 and frame(master)[2] / int(prop(master, "steps")) >= 44


def test_every_touch_target_is_at_least_20_px_either_way(instrument, styled):
    """Rule 5 (the rig's smallest, 17 x 20, scaled): a row's each step, too."""
    blob, _ = styled(instrument)
    for n in tree(blob).iter("node"):
        if n.get("type") in TOUCHED and prop(n, "interactive") != "0":
            _, _, w, h = frame(n)
            if n.get("type") == "RADIO":
                steps = int(prop(n, "steps"))
                w, h = (w, h / steps) if prop(n, "orientation") == "0" else (w / steps, h)       # a column's down it
            assert w >= 20 and h >= 20, prop(n, "name")


def test_edges_line_up(instrument, styled):
    """Rule 6: faders that start together end together; the levels, the Master's too, share their
    top and bottom; a tab row's steps abut."""
    blob, _ = styled(instrument)
    for parent, _ in parents(blob):
        ends = {}
        for n in parent.findall("children/node"):
            if n.get("type") == "FADER" and prop(n, "orientation") == "0" and not prop(n, "name").endswith("_sat"):
                x, y, w, h = frame(n)               # (a colour picker's saturation ends with its pad)
                ends.setdefault(y, set()).add(y + h)
        assert all(len(e) == 1 for e in ends.values()), (prop(parent, "name"), ends)
    levels = [frame(n) for n in perform_group(blob).findall("children/node")
              if n.get("type") == "FADER" and prop(n, "orientation") == "0"]
    assert len(levels) == 12 and len({(y, w, h) for _, y, w, h in levels}) == 1
    for name, parent in (("tabs", perform_group(blob)), ("setup_tabs", setup_group(blob)), ("master", tree(blob).find("node"))):
        boxes = sorted(frame(n) for n in parent.findall("children/node") if (prop(n, "name") or "").startswith(name + "_")
                       and n.get("type") == "BOX")
        assert all(abs(b[0] - (a[0] + a[2]) - 2) <= 1 for a, b in zip(boxes, boxes[1:])), name


# --- Labels follow the patch over feedback (scoobiekw/MagicLumenSynth#526)

def label_shown(tag, active, names):
    """What LABEL_SCRIPT shows, its rules in Python: tab `active`'s line of its tag, given the
    names feedback last sent ({address in lower case: text}); None for a tab without it."""
    f = tag.split("\n")[active - 1].split("\t")
    if len(f) < 5:
        return None
    parts = []
    for i in range(1, len(f) - 3, 4):
        address, raw, cut, baked = f[i:i + 4]
        now = names.get(address.lower())
        if now is None or now == raw:
            parts.append(baked)
        elif cut and len(now) > len(cut) and now[:len(cut)].lower() == cut.lower():
            parts.append(now[len(cut)].upper() + now[len(cut) + 1:])
        else:
            parts.append(now)
    return f[0] + " / ".join(parts)


def following(blob):
    """The labels that follow the host's names (LABEL_SCRIPT): {name: node}."""
    return {prop(n, "name"): n for n in tree(blob).iter("node")
            if n.get("type") == "LABEL" and prop(n, "script") == touchosc_export.LABEL_SCRIPT}


def rename(h, gid, cid, name):
    """A Control renamed in the running patch's Groups, as the rename_control edit leaves them (the
    instrument's bundled patch is loaded without its devices, so a live edit's check would refuse
    it; reloading it would build a second graph)."""
    with h.lock:
        next(c for g in h.fields["groups"] if g["id"] == gid for c in g["controls"] if c["id"] == cid)["name"] = name


def names_fed(h):
    return {a.lower(): v[0] for a, v in h.controls() if a.endswith(LABEL_SUFFIX)}


LABEL_SUFFIX = "/label"


def test_the_tab_rows_note_their_steps_in_a_label_of_the_roots_own(instrument_export):
    """#659: a served layout sent whole again shows the layout's pages, and TouchOSC keeps the
    values of the root's own controls only, not a tab row's inside Perform or Setup: each row notes
    its step in the root's hidden memory label (TAB_SCRIPT's MEMORY, "<row>:<step> ...") and, once
    started, takes it back and shows its page."""
    blob, _ = instrument_export
    top = tree(blob).find("node")
    memory = [n for n in top.findall("children/node") if prop(n, "name") == touchosc_export.TAB_MEMORY]
    assert len(memory) == 1 and memory[0].get("type") == "LABEL" and prop(memory[0], "visible") == "0"
    assert f'local MEMORY = "{touchosc_export.TAB_MEMORY}"' in touchosc_export.TAB_SCRIPT
    rows = [prop(n, "name") for n in tree(blob).iter("node") if prop(n, "script") == touchosc_export.TAB_SCRIPT]
    assert {"master", "tabs", "setup_tabs"} <= set(rows)
    assert len(set(rows)) == len(rows) and all(re.fullmatch(r"[^\s:]+", r) for r in rows)   # one key each
    for part in ("function update()", "self.values.x = step", "if not reshow then note(math.floor(self.values.x)) end"):
        assert part in touchosc_export.TAB_SCRIPT


def test_every_address_the_instrument_layout_listens_on_is_in_feedback(instrument_export):
    blob, fed = instrument_export
    for _, name, msgs, _, _ in controls(blob):
        for m in (m for m in msgs if m["receive"]):
            assert m["path"] in fed, (name, m["path"])


def test_the_instruments_control_labels_show_what_they_did_at_export_until_one_is_renamed(instrument):
    blob, _ = instrument_layout(instrument)
    labels = following(blob)
    controls_ = sum(len(g["controls"]) for g in instrument.patch()["groups"])
    assert len(labels) > controls_ // 3                     # shared pages: one label for several Controls
    names = names_fed(instrument)
    for name, n in labels.items():
        lines = prop(n, "tag").split("\n")
        for t in range(1, len(lines) + 1):
            assert label_shown(prop(n, "tag"), t, names) in (None, text_of(n)), (name, t)
    # side A's first source's saturation, on the page the sides' source chains share
    lbl = next(n for n in labels.values() if "/lumensynth/side_a_s1_color/saturation/label" in prop(n, "tag"))
    assert text_of(lbl) == "Saturation"                     # "1 Saturation", "2 Saturation": what they say alike
    rename(instrument, "side_a", "s1_saturation", "1 Color")
    names = names_fed(instrument)
    lines = prop(lbl, "tag").split("\n")
    tab = {key: next(t for t, line in enumerate(lines, 1) if f"/lumensynth/{key}/saturation/label" in line)
           for key in ("side_a_s1_color", "side_b_s1_color")}
    assert label_shown(prop(lbl, "tag"), tab["side_a_s1_color"], names) == "Color"       # its chain's "1 " cut
    assert label_shown(prop(lbl, "tag"), tab["side_b_s1_color"], names) == "Saturation"   # side B's unchanged
    # an effect's under its name: "Feedback decay" under Feedback reads "Decay"
    lbl = next(n for n in labels.values() if "/lumensynth/side_a_feedback/decay/label" in prop(n, "tag"))
    assert text_of(lbl) == "Decay"
    rename(instrument, "side_a", "feedback_decay", "Feedback fade")
    assert label_shown(prop(lbl, "tag"), 1, names_fed(instrument)) == "Fade"


def test_the_instruments_router_rows_take_their_inputs_labels_from_feedback(instrument_export):
    blob, fed = instrument_export
    texts = {prop(n, "name"): text_of(n) for n in tree(blob).iter("node") if n.get("type") == "LABEL"}
    checked = 0
    for _, name, msgs, tag, _ in controls(blob):
        words = (tag or "").split()
        if words[:1] != ["inputs"]:
            continue
        count = words[2].split("|")[0]
        steps = [texts.get(f"{name}_{k}") for k in range(1, len(words) - 2)]
        if None in steps:                                   # a Preview under its Program: no names to set
            assert count + "/labels" not in [m["path"] for m in msgs], name
            continue
        assert count + "/labels" in [m["path"] for m in msgs], name
        if "|" in words[1]:                                 # a shared page's: named only when alike
            continue
        assert steps == fed[count + "/labels"][:len(steps)], name                   # baked as feedback says
        checked += 1
    assert checked


def test_a_matrix_outputs_label_and_its_routers_inputs_follow_feedback(host):
    wired_matrix(host)
    blob, _ = patch_layout(host)
    page = prop(router_page(blob, "Matrix 1"), "name")
    lbl = following(blob)[f"{page}_destination1_label"]
    assert text_of(lbl) == "Output 1"
    host.apply_edits([{"op": "label", "id": "matrix1", "port": "output1", "label": "Deck 1"}])
    assert label_shown(prop(lbl, "tag"), 1, names_fed(host)) == "Deck 1"


def test_a_feedback_crosspoints_buttons_take_their_names_from_the_matrixs_inputs_labels():
    nodes = touchosc_export.crosspoint_buttons("m_output1", "/lumensynth/m/output1", [1, 2], [2],
                                               (0, 0, 200, 40), (1, 1, 1))
    xml = ET.fromstring("<n>" + "".join(nodes) + "</n>")
    buttons = [n for n in xml if n.get("type") == "BUTTON"]
    for b in buttons:
        paths_ = ["".join(p.findtext("value") for p in m.findall("path/partial")) for m in b.findall("messages/osc")]
        assert "/lumensynth/m/inputs/labels" in paths_
    assert "/inputs/labels" in touchosc_export.CROSSPOINT_SCRIPT


def test_a_shared_rows_labels_messages_are_heard_for_every_group(instrument_export):
    """CHOICE_SCRIPT keeps each Group's inputs' labels, so a tab switch names the steps after the
    Group picked: every block's labels message is enabled, the rest one block's alone."""
    blob, _ = instrument_export
    shared = 0
    for n in tree(blob).iter("node"):
        words = (prop(n, "tag") or "").split()
        if n.get("type") != "RADIO" or words[:1] != ["inputs"] or "|" not in words[1]:
            continue
        msgs = n.findall("messages/osc")
        labels = [m for m in msgs if "".join(p.findtext("value") for p in m.findall("path/partial")).endswith("/labels")]
        if labels:
            shared += 1
            assert all(m.findtext("enabled") == "1" for m in labels)
            assert sum(m.findtext("enabled") == "1" for m in msgs if m not in labels) == 2      # one Group's
    assert shared

def shorts_fed(h):
    """The short labels feedback sends (#581): {address in lower case: text}."""
    return {a.lower(): v[0] for a, v in h.controls() if a.endswith("/short_label")}


def test_the_instruments_group_names_over_their_controls_follow_their_short_labels(instrument):
    """#581: a group's name over its controls is its instance's short label, and an edit relabels it."""
    blob, _ = instrument_layout(instrument)
    heads = {name: n for name, n in following(blob).items() if name.endswith("_group")}
    lbl = next(n for n in heads.values() if "/lumensynth/side_a_s1_color/short_label" in prop(n, "tag"))
    assert text_of(lbl) == "Color"                         # "S1 colour", "S2 colour": what they say alike
    lines = prop(lbl, "tag").split("\n")
    tab = next(t for t, line in enumerate(lines, 1) if "/lumensynth/side_a_s1_color/short_label" in line)
    other = next(t for t, line in enumerate(lines, 1) if "/lumensynth/side_b_s1_color/short_label" in line)
    instrument.apply_edits([{"op": "short_label", "id": "side_a_s1_color", "short_label": "S1 grade"}])
    names = shorts_fed(instrument)
    assert label_shown(prop(lbl, "tag"), tab, names) == "Grade"         # its chain's "S1 " cut, as at export
    assert label_shown(prop(lbl, "tag"), other, names) == "Color"      # side B's unchanged
    fx = next(n for n in heads.values() if "/lumensynth/fx_loop_preset/short_label" in prop(n, "tag"))
    assert text_of(fx) == "Preset"                          # "FX loop" all its Group's members share: gone


def test_a_groups_tab_is_its_short_label_and_follows_it(instrument):
    instrument.apply_edits([{"op": "short_label", "id": "uvc1", "short_label": "Cam A"}])
    blob, info = instrument_layout(instrument)
    assert info["setup"][0] == "Cam A"
    tab = following(blob)["setup_tabs_1"]
    assert "/lumensynth/uvc1/short_label" in [p for m in [tab] for p in paths(m)]
    instrument.apply_edits([{"op": "short_label", "id": "uvc1", "short_label": "Cam B"}])
    assert label_shown(prop(tab, "tag"), 1, shorts_fed(instrument)) == "Cam B"
    instrument.apply_edits([{"op": "short_label", "id": "uvc1", "short_label": ""}])
    assert label_shown(prop(tab, "tag"), 1, shorts_fed(instrument)) == "UVC Camera 1"   # fits: its name


def test_a_level_named_after_its_group_stays_under_its_tab_when_the_tab_shows_a_short_label(instrument):
    """The Perform view's "Logo" level sits under the Logo Group's tab, also once its tab reads
    the Group's short label (#581): no name of its own under it, none spilled to a page."""
    instrument.apply_edits([{"op": "short_label", "id": "logo", "short_label": "Lg"}])
    blob, info = instrument_layout(instrument)
    assert "Lg" in info["pages"] and not any(p.startswith("Perform") for p in info["pages"])
    names = {prop(n, "name") for n in perform_group(blob).findall("children/node")}
    assert "comp_opacity2" in names and "comp_opacity2_name" not in names


# (Before the App tests below: an App makes and closes a GL context of its own, and on Linux the
# module's context is no longer current after it, so a GL test placed after them can't make textures.)

def test_the_app_serves_the_patch_layout(tmp_path):
    needs_gl()
    app = App(tmp_path)
    try:
        body, headers = app.get("/touchosc/patch.tosc")
    finally:
        app.close()
    assert tree(body).iter("node")                          # a layout, empty until the show picks controls
    assert "attachment" in headers["Content-Disposition"] and headers["X-Left-Out"] == "0"


def test_both_builds_carry_the_layout():
    for script, sep in (("build_lumensynth.bat", ";"), ("build_lumensynth_mac.sh", ":")):
        with open(os.path.join(ROOT, script)) as f:
            assert f'--add-data "lumensynth/touchosc{sep}lumensynth/touchosc"' in f.read(), script


def test_the_app_serves_the_layout_to_download(tmp_path):
    needs_gl()
    app = App(tmp_path)
    try:
        body, headers = app.get("/touchosc/MagicLumenSynth.tosc")
    finally:
        app.close()
    assert body == open(LAYOUT, "rb").read()
    assert "attachment" in headers["Content-Disposition"]


class FileDialogWindow:
    """A pywebview window whose save dialog answers `chosen` (None: cancelled)."""

    def __init__(self, chosen):
        self.chosen, self.asked = chosen, []

    def create_file_dialog(self, kind, **options):
        self.asked.append((kind, options))
        return self.chosen


def test_the_app_window_asks_where_to_save_the_layout(tmp_path):
    """The app window has no downloads folder: following the download link saved it nowhere."""
    webview = pytest.importorskip("webview")
    api = WindowApi("http://127.0.0.1:1")
    path = str(tmp_path / "mine.tosc")
    api._window = FileDialogWindow((path,))
    assert api.save_touchosc_layout() == {"ok": True, "path": path}
    assert open(path, "rb").read() == open(LAYOUT, "rb").read()
    kind, options = api._window.asked[0]
    assert kind == webview.FileDialog.SAVE and options["save_filename"] == "MagicLumenSynth.tosc"


def test_cancelling_the_save_dialog_saves_nothing(tmp_path):
    pytest.importorskip("webview")
    api = WindowApi("http://127.0.0.1:1")
    api._window = FileDialogWindow(None)
    assert api.save_touchosc_layout() is None
    assert os.listdir(tmp_path) == []


def test_a_layout_that_cant_be_saved_says_why(tmp_path):
    r = copy_file(LAYOUT, str(tmp_path / "no-such-folder" / "x.tosc"), shutil.copyfile)
    assert r["ok"] is False and "can't save the TouchOSC layout" in r["error"]


def test_the_page_saves_the_layout_through_the_window_when_it_has_one():
    page = page_source.page_text()
    assert "winApi().save_touchosc_layout()" in page

def test_every_label_shows_its_text_not_touchoscs_default():
    """TouchOSC shows a label's "text" value; with only the property set every label reads "Label"."""
    root = ET.fromstring(zlib.decompress(open(LAYOUT, "rb").read()))
    labels = {n.findtext("properties/property[key='name']/value"):
              {v.findtext("key"): v.findtext("default") for v in n.findall("values/value")}
              for n in root.iter("node") if n.get("type") == "LABEL"}
    assert labels and all(v.get("text") for v in labels.values()), labels
    assert labels["routera_program_label"]["text"] == "Program"
    assert labels["mixer_mode_intersect"]["text"] != "Label"


def test_every_row_of_choices_runs_left_to_right_under_its_labels():
    """A RADIO's orientation 0 (north) stacks its steps top to bottom; 1 (east) runs them left to
    right, the way the labels over them are laid out."""
    root = ET.fromstring(zlib.decompress(open(LAYOUT, "rb").read()))
    radios = {n.findtext("properties/property[key='name']/value"): prop(n, "orientation")
              for n in root.iter("node") if n.get("type") == "RADIO"}
    assert radios and set(radios.values()) == {"1"}, radios


def test_every_row_of_choices_receives_its_address_so_feedback_reaches_its_script():
    """TouchOSC only hands a control the messages one of its OSC messages receives: without a
    receive-only message for its address, a row's onReceiveOSC never hears the host (a Take's
    swapped Program and Preview didn't show). A row of a Router's inputs also hears their count
    and their labels (#526)."""
    for node_type, name, msgs, tag, _ in controls():
        if node_type != "RADIO":
            continue
        kind, address, *rest = tag.split()
        heard = [address] + ([rest[0], rest[0] + "/labels"] if kind == "inputs" else [])     # and a Router's inputs
        assert [(m["path"], m["send"], m["receive"]) for m in msgs] == [(a, False, True) for a in heard], name


def test_the_layout_asks_for_every_value_as_it_opens():
    """Opened, the layout sends /lumensynth/sync (and again a second later), so the host's feedback
    sets every row and fader before anything is touched; the host answers it even when it has
    already synced that controller (test_lumensynth_osc.py)."""
    root = ET.fromstring(zlib.decompress(open(LAYOUT, "rb").read())).find("node")
    script = prop(root, "script")
    init = script[script.index("function init()"):]
    assert 'sendOSC("/lumensynth/sync")' in init[:init.index("\nend")]
    assert "function update()" in script and script.count('sendOSC("/lumensynth/sync")') == 2


# --- The layout served to TouchOSC (scoobiekw/MagicLumenSynth#583: touchosc_wire.py)

def test_the_served_layout_and_the_tosc_describe_the_same_tree(instrument_export):
    """touchosc_wire.tree reads the .tosc's own XML: every node, in its place, with every property,
    value and OSC message the XML gives it, and each type's other properties at the editor's
    defaults (so no node of ours lacks one whose default isn't known)."""
    blob, _ = instrument_export
    xml = zlib.decompress(blob)
    served = touchosc_wire.unpack(touchosc_wire.document(touchosc_wire.tree(xml)))
    assert served[:2] == ["lx", 5] and served[3] == []
    codes = {v: k for k, v in touchosc_wire.TYPES.items()}
    count = [0]

    def same(el, n):
        count[0] += 1
        assert n[0] == el.get("ID") and codes[n[1]] == el.get("type")
        props = {p[1]: p for p in n[2]}
        assert [p[1] for p in n[2]] == sorted(props) == sorted(k for _, k, _ in touchosc_wire.DEFAULTS[el.get("type")])
        for p in el.findall("./properties/property"):
            kind, key, v = p.get("type"), p.find("key").text, p.find("value")
            got = props[key]
            assert got[0] == kind, key
            if kind == "s":
                assert got[2] == (v.text or "")
            elif kind == "b":
                assert got[2] is (v.text == "1")
            elif kind == "i":
                assert got[2] == int(v.text)
            else:
                want = [float(v.find(k).text) for k in ("xywh" if kind == "r" else "rgba")]
                assert got[2] == pytest.approx(want, abs=1e-6)
        values = el.findall("./values/value")
        assert [v[0] for v in n[3]][:len(values)] == [v.find("key").text for v in values]
        assert [v[3] for v in n[3]][:len(values)] == [v.find("default").text or "" for v in values]
        osc = el.findall("./messages/osc")
        assert [[m[1], m[2]] for m in n[4][1]] == [[m.find("send").text == "1", m.find("receive").text == "1"] for m in osc]
        assert [m[7][0][2] for m in n[4][1]] == [m.find("./path/partial/value").text for m in osc]
        kids = el.findall("./children/node")
        assert len(kids) == len(n[5])
        for k, c in zip(kids, n[5]):
            same(k, c)
    same(ET.fromstring(xml).find("node"), served[2])
    assert count[0] == xml.count(b"<node ") > 500


def test_a_pages_tag_lists_each_tabs_instances_for_its_tab_row_to_sync(instrument):
    """Picking a tab asks the host for the values of the instances that tab shows alone (TAB_SCRIPT:
    /lumensynth/sync <id> ...), as every value of a big patch is more than one packet holds: a page's
    tag lists them per tab, "|" between, each id a control plays for tab t in tab t's part."""
    blob, _ = instrument_layout(instrument)
    shared = [p for p in pages(blob) if "|" in (prop(p, "tag") or "")]
    assert shared
    for page in pages(blob):
        parts = [part.split() for part in (prop(page, "tag") or "").split("|")]
        assert all(parts)
        for n in played(page):
            msgs = own_messages(n)
            has = prop(n, "tag") if len(parts) > 1 else "1"
            per = len(msgs) // len(parts)
            for t, part in enumerate(parts):
                if has[t] != "1":
                    continue
                for m in msgs[t * per:(t + 1) * per]:
                    address = "".join(x.findtext("value") or "" for x in m.findall("path/partial"))
                    if address.count("/") > 2:
                        assert address.split("/")[2] in part, (prop(page, "name"), t, address)


def test_labels_have_no_outline(instrument):
    """TouchOSC draws a label's outline as corner marks unless told not to: no label has one."""
    blob, _ = instrument_layout(instrument)
    labels = [n for n in tree(blob).iter("node") if n.get("type") == "LABEL"]
    assert labels and all(prop(n, "outline") == "0" for n in labels)


def test_shared_faders_and_toggles_remember_each_targets_values(instrument):
    """A shared page's faders, toggles and XY pads hear every target's feedback and keep it
    (MEMORY_SCRIPT), so picking a tab shows its values at once: their tag gives each value's
    address for each target, the addresses the control's messages use."""
    blob, _ = instrument_layout(instrument)
    kinds = set()
    for page in pages(blob):
        for n in played(page):
            words = (prop(n, "tag") or "").split()
            if not words or set(words[0]) - {"0", "1"} or len(words[0]) < 2:
                continue
            kept = dict(w.split("=", 1) for w in words[1:] if not w.startswith(("reset:", "ydown:")))    # DOUBLE_TAP_SCRIPT's, down_word
            toggle = n.get("type") == "BUTTON" and prop(n, "buttonType") == "2"
            if n.get("type") in ("FADER", "XY") or toggle:
                kinds.add(n.get("type"))
                script = prop(n, "script")
                assert script.index("onReceiveNotify") < script.index("Remembered values")      # after TARGET_SCRIPT
                assert set(kept) == ({"x", "y"} if n.get("type") == "XY" else {"x"})
                listed = [a for addrs in kept.values() for a in addrs.split("|") if a != "-"]
                assert all(len(addrs.split("|")) == len(words[0]) for addrs in kept.values())
                msgs = n.findall("messages/osc")
                tail = msgs[len(msgs) - len(listed):]               # one receive-only message each, always on
                assert [address_of(m) for m in tail] == listed
                assert all(m.findtext("enabled") == "1" and m.findtext("send") == "0" and m.findtext("receive") == "1"
                           and not m.findall("arguments/partial") for m in tail)
                assert set(listed) <= {address_of(m) for m in own_messages(n)}
            else:
                assert not kept and "Remembered values" not in (prop(n, "script") or "")
    assert {"FADER", "BUTTON"} <= kinds


def test_a_side_grid_that_doesnt_fit_goes_on_rather_than_lost(instrument, monkeypatch):
    """A group's own grid (Mirror) too wide to sit beside its columns goes on to the next band or
    page with the rest of the group, never lost and never over the page's blend grid."""
    monkeypatch.setattr(touchosc_export, "GRID_W", 700)
    blob, info = instrument_layout(instrument)
    assert not [s for s in info["left_out"] if "mirror" in str(s)]
    for page in pages(blob):
        frames = {prop(n, "name"): frame(n) for n in page.findall("children/node")}
        mirror = next((f for n, f in frames.items() if n.endswith("_m3_mirror")), None)
        blend = next((f for n, f in frames.items() if n.endswith("_into_mode")), None)
        if mirror and blend:
            assert mirror[0] + mirror[2] <= blend[0] or blend[1] + blend[3] <= mirror[1]
    assert any((prop(n, "name") or "").endswith("_m3_mirror") for p in pages(blob) for n in p.iter("node"))


# --- Double-tap to reset (scoobiekw/MagicLumenSynth#652)

def test_a_joystick_sets_speed_mode_drives_past_its_dead_zone_and_stops_when_let_go(instrument):
    """JOYSTICK_SCRIPT run as TouchOSC runs it (#668), on the PTZ head's pad on its Setup page: a
    touch sets both modes to speed; the speeds follow the pad's distance from its centre, 0 inside
    the dead zone and squared past it, so a small push is slow; let go, the pad springs back to the
    middle and sends 0. The host takes each message, and the camera's speeds go back to 0."""
    pytest.importorskip("lupa.lua51")
    blob, _ = instrument_layout(instrument)
    head = "/lumensynth/ndi_ptz_head"
    pad = next(n for n in tree(blob).iter("node") if n.get("type") == "XY"
               and f"{head}/pan_speed" in paths(n) and len(n.findall("messages/osc")) == 2)     # its Setup page's
    assert default_of(pad, "x") == default_of(pad, "y") == 0.5
    enabled = [m.findtext("enabled") == "1" for m in pad.findall("messages/osc")]
    c = Control(prop(pad, "script"), prop(pad, "tag"), enabled)
    c.self["values"]["x"], c.self["values"]["y"] = 0.5, 0.5
    c.at(0).touch(True)
    assert c.sent[:2] == [(f"{head}/pan_mode", ["speed"]), (f"{head}/tilt_mode", ["speed"])]
    assert c.sent[2:] == [(f"{head}/pan_speed", [0]), (f"{head}/tilt_speed", [0])]
    for path, args in c.sent:
        assert instrument.apply_control_message(path, args), path
    c.sent.clear()
    c.at(20).move(x=0.5 + touchosc_export.STICK_DEAD / 2 * 0.9)          # inside the dead zone: still
    assert [v for _, (v,) in c.sent] == [0, 0]
    c.sent.clear()
    c.at(40).move(x=1.0, y=0.25)                                        # full right, half down
    (_, (pan,)), (_, (tilt,)) = c.sent[-2:]
    dead = touchosc_export.STICK_DEAD
    assert pan == pytest.approx(1.0) and tilt == pytest.approx(-((0.5 - dead) / (1 - dead)) ** 2)
    for path, args in c.sent:
        assert instrument.apply_control_message(path, args), path
    values = instrument.graph.values(instrument.graph.instances["ndi_ptz_head"])
    assert values["pan_mode"] == "speed" and values["pan_speed"] == pytest.approx(1.0)
    c.sent.clear()
    c.at(60).touch(False)
    assert c.self["values"]["x"] == 0.5 and c.self["values"]["y"] == 0.5
    assert c.sent == [(f"{head}/pan_speed", [0]), (f"{head}/tilt_speed", [0])]
    for path, args in c.sent:
        assert instrument.apply_control_message(path, args), path
    values = instrument.graph.values(instrument.graph.instances["ndi_ptz_head"])
    assert values["pan_speed"] == 0 and values["tilt_speed"] == 0
    c.sent.clear()
    c.at(80).move(x=0.9)                                                # not touched: nothing
    assert c.sent == []
    c.at(100).touch(True).move(x=1.0)                                   # the tab changes mid-touch: the
    for m in c.self["messages"]["OSC"].values():                         # stop still goes to this camera
        m["enabled"] = False
    c.sent.clear()
    c.at(120).touch(False)
    assert c.sent == [(f"{head}/pan_speed", [0]), (f"{head}/tilt_speed", [0])]


def default_of(n, key):
    return float(next(v.findtext("default") for v in n.findall("values/value") if v.findtext("key") == key))


def resets_of(n):
    """A fader's or XY pad's reset entries, from its tag's "reset:" word (reset_word): for each block
    of its messages, its parameters' addresses ([] for a block that plays nothing)."""
    word = next(w for w in (prop(n, "tag") or "").split() if w.startswith("reset:"))
    return [[] if e == "-" else e.split(",") for e in word[len("reset:"):].split("|")]


def test_every_fader_and_xy_pad_double_taps_to_its_parameters_reset(instrument):
    """Each fader and XY pad (pages, strip, Source panel) runs DOUBLE_TAP_SCRIPT after its own and lists in
    its tag the parameter each block of its messages plays; a double-tap sends the reset of the
    block enabled (the tab picked, the input routed), which the host answers."""
    pytest.importorskip("lupa.lua51")
    blob, _ = instrument_layout(instrument)
    kinds, sent = set(), set()
    for n in tree(blob).iter("node"):
        if n.get("type") not in ("FADER", "XY") or touchosc_export.WHEEL_SCRIPT in (prop(n, "script") or ""):
            continue                                # a wheel's two taps are its own script's (script_cases.py)
        if any(s in (prop(n, "script") or "") for s in (touchosc_export.COLOUR_PAD_SCRIPT, touchosc_export.SATURATION_SCRIPT)):
            continue                                # a colour is picked: a tap on a saved one puts it back
        kinds.add(n.get("type"))
        script, per = prop(n, "script"), 2 if n.get("type") == "XY" else 1
        assert script.endswith(touchosc_export.DOUBLE_TAP_SCRIPT)
        entries, msgs = resets_of(n), n.findall("messages/osc")
        assert len(msgs) >= per * len(entries)
        for k, addresses in enumerate(entries):
            if addresses:
                assert [address_of(m) for m in msgs[k * per:(k + 1) * per]] == [a + "/norm" for a in addresses]
        enabled = [m.findtext("enabled") == "1" for m in msgs]
        c = Control(script, prop(n, "tag"), enabled)
        for start in (0, 150):
            c.at(start).touch(True).at(start + 60).touch(False)
        played = next((a for k, a in enumerate(entries) if a and enabled[k * per]), [])
        resets = [(p, v) for p, v in c.sent if p.endswith("/reset") or p in played]    # a joystick also drives (#668)
        assert [p for p, _ in resets] == [a + "/reset" for a in played]
        for path, _ in resets:
            assert instrument.apply_control_message(path, []), path
            sent.add(path)
    assert kinds == {"FADER", "XY"} and len(sent) > 20


def test_a_faders_touchosc_default_is_its_value_in_the_patch_as_saved(instrument):
    """The editor's own reset, and the value a control starts at, agree with the host's reset: the
    patch as saved's value, normalized as /norm takes it, not where it is now (#652)."""
    blob, _ = instrument_layout(instrument)
    strip = [n for n in perform_group(blob).iter("node") if n.get("type") == "FADER" and resets_of(n)[0]]
    n = strip[0]
    address = resets_of(n)[0][0]
    _, iid, pid = address.rsplit("/", 2)
    inst = instrument.graph.instances[iid]
    p = inst.manifest.parameter(pid)
    saved = touchosc_export.to_norm(p, instrument.saved_value(iid, pid), inst.values.range(p))
    instrument.apply_control_message(address + "/norm", [0.9 if saved < 0.5 else 0.1])
    data, _ = touchosc_export.for_patch(instrument.patch(), dict(instrument.graph.instances), "Rig",
                                        saved=instrument.saved_patch())
    moved = next(m for m in tree(data).iter("node") if prop(m, "name") == prop(n, "name"))
    assert default_of(moved, "x") == pytest.approx(saved, abs=1e-6)
    now, _ = touchosc_export.for_patch(instrument.patch(), dict(instrument.graph.instances), "Rig")
    here = next(m for m in tree(now).iter("node") if prop(m, "name") == prop(n, "name"))
    assert default_of(here, "x") == pytest.approx(0.9 if saved < 0.5 else 0.1, abs=1e-6)     # without it: as now
    pads = [m for m in tree(data).iter("node") if m.get("type") == "XY"]
    assert pads and all(0 <= default_of(m, k) <= 1 for m in pads for k in ("x", "y"))


# --- The Source matrix's Filter on the Source panel (#640)

NEST_LUA_PRELUDE = ("Color = function(r, g, b) return {r, g, b} end\n"
                    "self.parent = {findByName = function(_, name) return nil end}\n")


def nest_button(lua_tag):
    """NEST_BUTTON_SCRIPT running in Lua with the tag given, two slot tabs (/m/output1, /m/output2)."""
    pytest.importorskip("lupa.lua51")
    c = Control(NEST_LUA_PRELUDE + touchosc_export.NEST_BUTTON_SCRIPT, lua_tag, (True, False))
    c.g.init()
    return c


def receive(c, path, *args):
    return c.g.onReceiveOSC(c.lua.table(path, c.lua.table(*[c.lua.table(value=a) for a in args])))


def press(c):
    c.sent.clear()
    c.move(x=1)
    c.move(x=0)
    return c.sent


LABELS = ["Cam 1", "Cam 2", "PTZ", "Deck", "5", "Clip"] + [str(n) for n in range(7, 26)] + ["Side A", "Side B", "Clip 2"]


def test_a_nest_grid_place_takes_its_turn_of_what_the_tabs_output_offers():
    """Grid place 3 (row: inputs 26 and 27): it routes the third input its tab's output offers
    (/offered, the Matrix's Filter's work: #941) but for the row's, so what is left out closes up, and
    an input past 25 that isn't the row's (28) fills in; each tab its own."""
    c = nest_button("/m/output1|/m/output2 3 0 0.5,0.5,0.5 3:26,27")
    receive(c, "/m/inputs/labels", *LABELS)
    assert press(c) == [("/m/output1", [3])]                       # none heard yet: the tag's
    receive(c, "/m/output1/offered", *range(1, 29))
    assert press(c) == [("/m/output1", [3])]                       # all of them: input 3 in place 3
    receive(c, "/m/output1/offered", 1, 3, 4, 6)
    assert press(c) == [("/m/output1", [4])]
    receive(c, "/m/output2/offered", 26, 27, 28)                   # tab 2 offers only what's past 25
    c.g.onReceiveNotify("target", c.lua.table(2, 2))
    assert press(c) == []                                          # 28 alone: place 3 is empty there
    receive(c, "/m/output2/offered", 1, 2, 26, 27, 28)
    assert press(c) == [("/m/output2", [28])]                      # 1, 2, then 28 (26, 27: the row's)
    c.g.onReceiveNotify("target", c.lua.table(1, 2))
    assert press(c) == [("/m/output1", [4])]


def test_a_re_entry_place_is_empty_on_a_tab_that_doesnt_offer_it():
    c = nest_button("/m/output1|/m/output2 26 0 0.5,0.5,0.5 row:26")
    receive(c, "/m/inputs/labels", *LABELS)
    receive(c, "/m/output1/offered", 1, 2)
    assert press(c) == []
    assert c.self.interactive is False
    receive(c, "/m/output1/offered", 1, 2, 26)
    assert press(c) == [("/m/output1", [26])]


def test_a_destinations_source_is_dead_for_a_destination_that_doesnt_offer_it(instrument):
    """The Destinations page's sources each keep their place; one the destination picked doesn't
    offer is dim there and routes nothing (#941)."""
    pytest.importorskip("lupa.lua51")
    assert instrument.apply_control_message("/lumensynth/destinations/filter/output1", [2, 0])
    blob, _ = instrument_layout(instrument)
    places = [n for n in tree(blob).iter("node") if prop(n, "script") == touchosc_export.XY_SOURCE_SCRIPT]
    second = next(n for n in places if prop(n, "tag").split()[4] == "row:2")
    outputs = prop(second, "tag").split()[0].split("|")
    assert paths(second) == outputs + [a + "/offered" for a in outputs]
    c = Control(NEST_LUA_PRELUDE.replace("return nil end}", "return nil end, notify = function() end}")
                + touchosc_export.XY_SOURCE_SCRIPT, prop(second, "tag"), (True,) * len(paths(second)))
    c.g.init()
    fed = dict(instrument.controls())
    for a in outputs:
        receive(c, a + "/offered", *fed[a + "/offered"])
    c.g.onReceiveNotify("target", c.lua.table(1, len(outputs)))
    assert press(c) == [] and c.self.interactive is False
    c.g.onReceiveNotify("target", c.lua.table(2, len(outputs)))
    assert press(c) == [(outputs[1], [2])] and c.self.interactive is True


def test_a_groups_row_of_a_matrix_output_lists_only_what_it_offers(host):
    """A Matrix output played as a Group's Control: with a Filter on it, a button per input it offers,
    each routing its own (#941); without one, the row of every input as before."""
    wired_matrix(host)
    for n in (1, 2, 3):
        host.add_instance({"id": f"src{n}", "module": "pattern"})
        host.apply_edits([{"op": "add_wire", "from": [f"src{n}", "picture"], "to": ["matrix1", f"input{n}"]}])
    patch = host.patch()
    patch["groups"] = [{"id": "g", "name": "Sends", "members": ["matrix1"], "ports": [],
                        "controls": [{"id": "deck", "name": "Deck", "param": ["matrix1", "output1"]}]}]
    host.load_patch(patch)
    address = "/lumensynth/matrix1/output1"

    def played():
        blob, _ = patch_layout(host)
        return ([n for n in tree(blob).iter("node") if n.get("type") == "RADIO" and address in (prop(n, "tag") or "")],
                sorted(int(prop(n, "tag").split()[1]) for n in tree(blob).iter("node")
                       if prop(n, "script") == touchosc_export.CROSSPOINT_SCRIPT and prop(n, "tag").split()[0] == address))
    rows, buttons = played()
    assert len(rows) == 1 and buttons == []
    assert host.apply_control_message("/lumensynth/matrix1/filter/output1", [2, 0])
    assert played() == ([], [1, 3])


def test_the_export_packs_each_tabs_filtered_sources_into_its_grid(instrument):
    """The layout exported with a Filter starts as the feedback will pack it: Cam 1's tab offers
    UVC Camera 1 and the clips first, Deck 1's the generators, each its own list in the tags."""
    m = "/lumensynth/sources/filter"
    for n in range(2, 6):
        assert instrument.apply_control_message(f"{m}/output1", [n, 0])         # Cam 1: no other camera
    for n in range(1, 11):
        assert instrument.apply_control_message(f"{m}/output4", [n, 0])         # Deck 1: generators alone
    assert instrument.apply_control_message("/lumensynth/sources/filterset/save", ["Split"])
    blob, _ = instrument_layout(instrument)
    kids, page = nest_kids(blob), tab_row(blob, "master")[1][1]
    tabs = [prop(kids[f"{page}_in{n}"], "tag").split()[1].split("|") for n in range(1, 4)]
    assert [t[0] for t in tabs] == ["1", "6", "7"]                 # Cam 1: UVC Camera 1, Clip 1, Clip 2
    assert [t[3] for t in tabs] == ["11", "12", "13"]              # Deck 1: Spiral Bloom, Shader Tide, Plasma
    assert [t[1] for t in tabs] == ["1", "2", "3"]                 # Cam 2: no Filter, the rig's places
    assert text_of(kids[f"{page}_in2_label"]) == "Clip 1"
    sets = [n for n in kids if n.startswith(f"{page}_filterset")]
    assert sets and text_of(kids[f"{page}_filterset1_label"]) == "Split"
    fed = dict(instrument.controls())
    assert fed["/lumensynth/sources/output1/filtered"] == [2, 3, 4, 5]
    assert fed["/lumensynth/sources/output1/offered"] == [1, *range(6, 20), *range(26, 31)]    # the Re-entries too


def test_a_packed_nest_place_names_each_tabs_source_before_feedback():
    """Until the host's labels feedback comes, a place names and wakes per tab from its tag's lines
    ("<input>=<label>"): the first tab's packed Source isn't shown on a tab without a Filter."""
    pytest.importorskip("lupa.lua51")
    prelude = ("Color = function(r, g, b) return {r, g, b} end\n"
               "LABEL = {values = {text = ''}}\n"
               "self.parent = {findByName = function(_, name) if string.find(name, '_label$') then return LABEL end end}\n"
               "self.name = 'p_in2'\n")
    c = Control(prelude + touchosc_export.NEST_BUTTON_SCRIPT,
                "/m/output1|/m/output2 6|0 0|0 0.5,0.5,0.5 2:26,27\n6=Clip 1", (True, False))
    c.g.init()
    c.g.onReceiveNotify("target", c.lua.table(1, 2))
    assert c.g.LABEL["values"]["text"] == "Clip 1" and c.self.interactive is True
    c.g.onReceiveNotify("target", c.lua.table(2, 2))
    assert c.g.LABEL["values"]["text"] == "" and c.self.interactive is False
    assert press(c) == []


# --- The top bar, its menus and the module cards' scripts (scoobiekw/MagicLumenSynth#727), in Lua

LUA_TREE = """
function Color(r, g, b, a) return {r = r, g = g, b = b, a = a or 1} end
local function find(self, name, deep)
  for _, c in ipairs(self.children) do if c.name == name then return c end end
  if deep then for _, c in ipairs(self.children) do local f = find(c, name, true); if f then return f end end end
  return nil
end
function make(name, parent, props)
  local n = props or {}
  n.name, n.children, n.values, n.parent = name, {}, n.values or {x = 0}, parent
  if n.visible == nil then n.visible = true end
  n.color = n.color or Color(1, 0, 0, 1)
  n.tag = n.tag or ""
  n.findByName = find
  if parent then parent.children[#parent.children + 1] = n end
  return n
end
function run(src, node)
  local env = setmetatable({self = node, root = root}, {__index = _G})
  local f = assert(loadstring(src)); setfenv(f, env); f()
  node.env = env
  if env.init then env.init() end
  return env
end
"""


def lua_tree():
    lua = pytest.importorskip("lupa.lua51").LuaRuntime()
    lua.execute(LUA_TREE)
    return lua


def test_the_bar_s_menus_open_close_and_pick_a_page_in_lua():
    """MENU_SCRIPT: "open:" toggles its menu and closes the others; a tile's "go:" closes them and
    picks the master pager's step, first Setup's own tab row's; BAR_SCRIPT then lights the item
    and puts that page's tab in the bar, kept (dim) when Perform shows again."""
    te = touchosc_export
    lua = lua_tree()
    lua.execute("""
      root = make("root")
      master = make("master", root); setup = make("setup", root); setup_tabs = make("setup_tabs", setup)
      bar = make("bar", root, {tag = "2 perform ff0000 Perform\\n1 inputs 00ff00 Cam 1\\n0:setup_tabs:2 setup 0000ff NDI PTZ"})
      for _, item in ipairs({"perform", "inputs", "setup", "tab"}) do make("bar_" .. item .. "_box", bar) end
      tab = make("bar_tab", bar, {visible = false}); tab_label = make("bar_tab_label", bar, {visible = false, values = {text = ""}})
      inputs = make("menu_inputs", root, {visible = false}); setupm = make("menu_setup", root, {visible = false})
      opener = make("bar_inputs", bar, {tag = "open:menu_inputs"})
      tile = make("setup_tabs_3_go", setupm, {tag = "go:0:setup_tabs:2"})
      bar.notify = function(self, key) told = key end
    """)
    menu, bar = te.MENU_SCRIPT, te.BAR_SCRIPT
    g = lua.globals()
    opener = lua.eval("run")(menu, g.opener)
    tile = lua.eval("run")(menu, g.tile)
    bar_env = lua.eval("run")(bar, g.bar)
    g.master["values"]["x"] = 2
    bar_env.update()
    assert g.bar.children[1].color.a == 1 and g.bar.children[3].color.a == touchosc_export.TAB_OFF      # Perform lit, Setup dim
    g.setupm.visible = True
    g.opener["values"]["x"] = 1
    opener.onValueChanged("x")
    assert g.inputs.visible and not g.setupm.visible
    opener.onValueChanged("x")                                       # again: closed
    assert not g.inputs.visible
    g.inputs.visible = True
    g.tile["values"]["x"] = 1
    tile.onValueChanged("x")
    assert (g.master["values"]["x"], g.setup_tabs["values"]["x"], g.inputs.visible) == (0, 2, False)
    assert g.told == "close"                                         # what the bar had popped out goes too
    bar_env.update()
    assert g.bar.children[3].color.a == 1 and g.bar.children[1].color.a == touchosc_export.TAB_OFF
    assert (g.tab.visible, g.tab.tag, g.tab_label["values"]["text"]) == (True, "go:0:setup_tabs:2", "NDI PTZ")
    g.master["values"]["x"] = 2
    bar_env.update()
    assert g.tab.visible and g.bar.children[4].color.a == touchosc_export.TAB_OFF      # kept, dim


def test_a_bypass_dims_its_card_and_says_bypassed_in_lua():
    """BYPASS_SCRIPT (after any other script of the button): on, the button's fill goes, its label
    reads "Bypassed" outlined, its card and edge dim and its shade shows; off, back. CARD_SCRIPT
    recolours a card for the tab picked, as opaque as it was."""
    te = touchosc_export
    lua = lua_tree()
    lua.execute(f"""
      root = make("root"); page = make("page", root)
      card = make("b_card", page, {{color = Color(1, 0, 0, {te.CARD_FILL})}})
      edge = make("b_card_edge", page, {{color = Color(1, 0, 0, {te.CARD_EDGE})}})
      b = make("b", page); l = make("b_label", page, {{values = {{text = "Bypass"}}, outline = false}})
      shade = make("b_card_shade", page, {{visible = false}}); hatch = make("b_card_hatch", page, {{visible = false}})
    """)
    g = lua.globals()
    env = lua.eval("run")(te.TARGET_SCRIPT + te.BYPASS_SCRIPT, g.b)
    g.b["values"]["x"] = 1
    env.onValueChanged("x")
    assert (g.b.color.a, g.l["values"]["text"], g.l.outline, g.shade.visible, g.hatch.visible) == (0, "Bypassed", True, True, True)
    assert (g.card.color.a, g.edge.color.a) == (0.05, 0.25)
    g.b["values"]["x"] = 0
    env.onValueChanged("x")
    assert (g.b.color.a, g.l["values"]["text"], g.l.outline, g.shade.visible, g.hatch.visible) == (1, "Bypass", False, False, False)
    assert (g.card.color.a, g.edge.color.a) == (te.CARD_FILL, te.CARD_EDGE)
    card = lua.eval("run")(te.CARD_SCRIPT, g.card)
    card.onReceiveNotify("target", lua.table(2, 2, 0.0, 1.0, 0.0))
    assert (g.card.color.g, g.card.color.a) == (1.0, te.CARD_FILL)


def test_a_bypassed_card_is_hatched_and_mirrors_bypass_looks_like_the_others(as_buttons, instrument):
    """#736: each card with a Bypass has a hatch, rows of faint slashes over the card's controls,
    hidden till the Bypass is on (BYPASS_SCRIPT), touches passing through. No slash crosses a label's
    text, and the labels are drawn over the shade and the hatch, so a bypassed card still reads.
    Mirror's Off-as-Bypass is a Bypass as the others: the Bypass look in its script, "Bypassed" in an
    outline box, and while on, a shade and a hatch over its grid's lines (Mirror stands in
    Geometry's card, which its own Bypass dims)."""
    blob, _ = instrument_layout(instrument)
    kids = {prop(n, "name"): n for n in pages(blob)[0].findall("children/node")}
    hatches = [n for name, n in kids.items() if name.endswith("_card_hatch") and name[:-len("_hatch")] in kids]
    assert len(hatches) == 3                                                    # Colour, Luma key, Geometry
    for h in hatches:
        card = kids[prop(h, "name")[:-len("_hatch")]]
        assert (h.get("type"), prop(h, "visible"), prop(h, "interactive")) == ("GROUP", "0", "0")
        rows = h.findall("children/node")                       # a label a row: TouchOSC draws one line
        assert frame(h) == frame(kids[prop(card, "name") + "_shade"]) and len(rows) > 5     # under the name row
        assert all(prop(r, "textClip") == "1" and "/ /" in r.find("values/value/default").text for r in rows)
        assert max(frame(r)[1] + frame(r)[3] for r in rows) <= frame(h)[3]
    order = list(kids)
    covers = [n for name, n in kids.items() if name.endswith("_card_hatch")]
    labels = [n for n in kids.values() if n.get("type") == "LABEL"]
    crossed = 0
    for h in covers:
        hx, hy, hw, hh = frame(h)
        for n in labels:
            x, y, w, tall = frame(n)
            line = float(prop(n, "textSize")) / 2                               # its text: half a line about its middle
            top, bottom = y + tall / 2 - line, y + tall / 2 + line
            if x + w <= hx or x >= hx + hw or bottom <= hy or top >= hy + hh:
                continue
            crossed += 1
            assert order.index(prop(n, "name")) > order.index(prop(h, "name")), prop(n, "name")
            for r in h.findall("children/node"):
                rx, ry, rw, rh = frame(r)
                assert hx + rx >= x + w or hx + rx + rw <= x or hy + ry >= bottom or hy + ry + rh <= top, prop(n, "name")
    assert crossed > 10
    row = "page1_m3_mirror_bypass"                                              # inside Geometry's card:
    assert "page1_m3_mirror_bypass_card" not in kids                             # its lines dim, not the card
    for part in ("_card_shade", "_card_hatch"):
        assert prop(kids[row + part], "visible") == "0"
        assert order.index(row + part) > order.index("page1_m3_mirror_line3"), part     # over its lines
    assert "-- A module's Bypass for MagicLumenSynth" in prop(kids[row], "script")
    assert prop(kids[row + "_label"], "outlineStyle") == "0"


def test_every_tabs_label_stays_white_on_any_colour_in_lua():
    """The maintainer's choice (2026-12-23, over #736's dark ink on light colours): a picked tab stands
    out by its full colour, the others at TAB_OFF, and TAB_SCRIPT leaves every label as made, white."""
    te = touchosc_export
    lua = lua_tree()
    lua.execute("""
      root = make("root"); make("tab_memory", root, {values = {text = ""}})
      bar = make("bar", root)
      p1 = make("p1", root); p2 = make("p2", root)
      row = make("tabs", bar, {tag = "tabs p1:1:1:ffff00 p2:1:1:0000ff"})
      for k = 1, 2 do make("tabs_" .. k, bar, {values = {text = "T" .. k}, textColor = "as made"}) end
      function sendOSC() end
    """)
    g = lua.globals()
    env = lua.eval("run")(te.TAB_SCRIPT, g.row)
    for step in (0, 1):                                                  # yellow picked, then blue
        g.row["values"]["x"] = step
        env.onValueChanged("x")
        assert [g.bar.children[k + 1].textColor for k in (1, 2)] == ["as made"] * 2
