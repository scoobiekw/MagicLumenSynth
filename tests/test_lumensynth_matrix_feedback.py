"""Feedback crosspoints (scoobiekw/MagicLumenSynth#553): a Matrix crosspoint that routes an input
into an output that can lead back to that input's source needs confirming. The rule is a static
check over the patch's wires (matrix.feedback); the Host refuses a plain set of one and takes a
confirmed one ("confirm" after the value); a Salvo's load applies without asking; the page asks
Route / Cancel; an exported TouchOSC button takes a hold and sends the confirmed form.

The rig stands in for the performance instrument's (#548): a Matrix whose outputs feed two decks
(echo test modules) that each Side's Bus router picks from, an FX send and its return, and whose
inputs are a camera (flat) and the re-entries: Side A, Side B and the FX return."""
import os
import sys
import xml.etree.ElementTree as ET
import zlib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import matrix  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
OUT = "/lumensynth/matrix1/output{}"


def rig():
    """matrix1: input1 the camera, input2 Side A, input3 Side B, input4 the FX return.
    output1 -> Deck A, output2 -> Deck B, output3 -> FX. Side A (a Bus router) picks from Deck A
    and a clip, Side B from Deck B and the clip; the FX echoes back. Side A picks the clip, so no
    picture loops yet: the rule is over the wires, through any choice."""
    echo = lambda iid, name: {"id": iid, "module": "echo", "name": name}    # noqa: E731
    return {"format": 3,
            "instances": [{"id": "matrix1", "module": "matrix", "name": "Matrix 1", "params": {"quantize": "immediate"}},
                          {"id": "cam", "module": "flat", "name": "Camera"},
                          {"id": "clip", "module": "flat", "name": "Clip"},
                          echo("deck_a", "Deck A"), echo("deck_b", "Deck B"), echo("fx", "FX"),
                          {"id": "side_a", "module": "router", "name": "Side A", "params": {"program": 2}},
                          {"id": "side_b", "module": "router", "name": "Side B", "params": {"program": 2}},
                          {"id": "view", "module": "viewer", "name": "View"}],
            "wires": [{"from": ["cam", "picture"], "to": ["matrix1", "input1"]},
                      {"from": ["side_a", "program"], "to": ["matrix1", "input2"]},
                      {"from": ["side_b", "program"], "to": ["matrix1", "input3"]},
                      {"from": ["fx", "out"], "to": ["matrix1", "input4"]},
                      {"from": ["matrix1", "output1"], "to": ["deck_a", "source"]},
                      {"from": ["matrix1", "output2"], "to": ["deck_b", "source"]},
                      {"from": ["matrix1", "output3"], "to": ["fx", "source"]},
                      {"from": ["deck_a", "out"], "to": ["side_a", "input1"]},
                      {"from": ["clip", "picture"], "to": ["side_a", "input2"]},
                      {"from": ["deck_b", "out"], "to": ["side_b", "input1"]},
                      {"from": ["clip", "picture"], "to": ["side_b", "input2"]},
                      {"from": ["side_a", "program"], "to": ["view", "picture"]}]}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(rig())
        yield h


def live(host):
    return [o["live"] for o in host.matrix("matrix1")["outputs"][:3]]


def test_the_rule_finds_exactly_the_feedback_crosspoints(host):
    m = host.graph.instances["matrix1"]
    # Side A into Deck A (though Side A picks the clip), Side B into Deck B, the FX return into the FX
    assert matrix.feedback(m, host.graph.instances) == {"output1": [2], "output2": [3], "output3": [4]}
    assert [o["feedback"] for o in host.matrix("matrix1")["outputs"]] == [[2], [3], [4], []]


def test_the_rule_follows_this_matrixs_other_routes(host):
    assert host.apply_control_message(OUT.format(2), [2])        # Side A into Deck B: no loop alone
    host.run_frame()
    m = host.graph.instances["matrix1"]
    # now Deck A -> Side A -> (output2) Deck B -> Side B: Side B into Deck A would close a loop
    assert matrix.feedback(m, host.graph.instances)["output1"] == [2, 3]
    assert matrix.feedback(m, host.graph.instances)["output2"] == [3]


def test_an_output_wired_straight_back_into_an_input_is_one(host):
    host.apply_edits([{"op": "add_wire", "from": ["matrix1", "output4"], "to": ["matrix1", "input5"]}])
    m = host.graph.instances["matrix1"]
    assert matrix.feedback(m, host.graph.instances)["output4"] == [5]


def test_a_plain_set_of_a_feedback_crosspoint_is_refused_with_a_notice(host):
    assert host.apply_control_message(OUT.format(1), [2], source="OSC") is False
    host.run_frame()
    assert live(host) == [0, 0, 0]
    assert host.apply_control_message(OUT.format(1), ["2"]) is False                  # as text, too


def test_the_notice_says_why(host, caplog):
    with caplog.at_level("WARNING", logger="lumensynth.control"):
        host.apply_control_message(OUT.format(1), [2])
    assert "feeds back into itself" in caplog.text and "confirm" in caplog.text


def test_a_confirmed_set_lands(host):
    assert host.apply_control_message(OUT.format(1), [2, "confirm"])
    assert host.apply_control_message(OUT.format(3), [4.0, matrix.CONFIRM])
    host.run_frame()
    assert live(host) == [2, 0, 4]


def test_other_crosspoints_and_clearing_need_no_confirming(host):
    assert host.apply_control_message(OUT.format(1), [1])       # the camera
    assert host.apply_control_message(OUT.format(2), [2])       # Side A into Deck B
    host.run_frame()
    assert live(host) == [1, 2, 0]
    assert host.apply_control_message(OUT.format(1), [2, "confirm"])
    host.run_frame()
    assert host.apply_control_message(OUT.format(1), [0])        # nothing: never a loop
    assert host.apply_control_message(OUT.format(4), [1, "confirm"])    # confirming one that needn't is fine
    host.run_frame()
    assert live(host) == [0, 2, 0]


def test_held_for_take_it_is_asked_too(host):
    assert host.apply_control_message("/lumensynth/matrix1/use_take", [1])
    assert host.apply_control_message(OUT.format(1), [2]) is False
    assert host.apply_control_message(OUT.format(1), [2, "confirm"])
    assert host.matrix("matrix1")["outputs"][0]["held"] == 2


def test_a_salvo_holding_one_loads_without_asking(host):
    assert host.apply_control_message(OUT.format(1), [2, "confirm"])
    host.run_frame()
    assert host.apply_control_message("/lumensynth/matrix1/salvo/save", ["loop"])
    assert host.apply_control_message(OUT.format(1), [0])
    host.run_frame()
    assert live(host) == [0, 0, 0]
    assert host.apply_control_message("/lumensynth/matrix1/salvo/load", ["loop"])
    host.run_frame()
    assert live(host) == [2, 0, 0]


def test_the_page_asks_route_or_cancel():
    page = page_source.page_text()
    assert "It feeds back into itself (one frame behind)." in page
    assert '[["Route", () => send(addr(o.id), i.number, CFG.matrix.confirm)], ["Cancel", null]]' in page
    assert 'td.classList.add("loop")' in page


# --- The TouchOSC button (touchosc_export.feedback_button)

def button_nodes():
    kids = touchosc_export.feedback_button("x", "Side A", OUT.format(1), 2, (0, 0, 120, 90), (0.1, 0.5, 0.6))
    root = ET.fromstring("<r>" + "".join(kids) + "</r>")
    return {n.findtext("properties/property[key='name']/value"): n for n in root.iter("node")}


def props(node):
    return {p.findtext("key"): p.findtext("value") for p in node.findall("properties/property")}


def test_the_button_sends_nothing_itself_and_its_script_sends_the_confirmed_form_after_a_hold(host):
    nodes = button_nodes()
    b = nodes["x"]
    assert b.get("type") == "BUTTON"
    assert [o.findtext("send") for o in b.findall("messages/osc")] == ["0", "0"]     # a tap sends nothing
    assert [o.findtext("receive") for o in b.findall("messages/osc")] == ["1", "1"]  # it follows the output,
    # and the Matrix's inputs' labels (#526)
    p = props(b)
    assert p["tag"] == OUT.format(1) + " 2 0.6"                              # held 0.6 s
    assert 'sendOSC(address, input, "confirm")' in p["script"]
    assert "if hold <= 0 then\n      sendOSC(address, input)\n" in p["script"]   # only a plain one sends on a press
    address, args = touchosc_export.confirmed(OUT.format(1), 2)
    assert host.apply_control_message(address, args)                         # the form it sends lands
    host.run_frame()
    assert live(host)[0] == 2


def test_the_button_has_a_ring_that_fills_and_a_loop_mark():
    nodes = button_nodes()
    assert nodes["x_ring"].get("type") == "RADIAL"
    assert props(nodes["x_ring"])["interactive"] == "0"
    assert 'findByName(self.name .. "_ring")' in props(nodes["x"])["script"]
    assert nodes["x_loop"].findtext("values/value/default") == "↻"


def test_the_button_makes_a_valid_layout():
    kids = touchosc_export.feedback_button("x", "Side A", OUT.format(1), 2, (0, 0, 120, 90), (0.1, 0.5, 0.6))
    root = touchosc_export.node("GROUP", "t", (0, 0, 200, 200), children=kids)
    xml = "<?xml version='1.0' encoding='UTF-8'?><lexml version='3'>" + root + "</lexml>"
    ET.fromstring(zlib.decompress(zlib.compress(xml.encode("utf-8"))))


@pytest.mark.parametrize("suffix, args", [("/glide", [2]), ("/range", [2, 3]), ("/depth", [0.5]),
                                          ("/mod/rate", [2])])
def test_a_crosspoints_settings_are_never_asked(host, caplog, suffix, args):
    with caplog.at_level("WARNING", logger="lumensynth.control"):
        host.apply_control_message(OUT.format(1) + suffix, args)
    assert "feeds back" not in caplog.text                  # (some it may refuse for reasons of its own)


def test_confirm_is_read_in_any_case(host):
    assert host.apply_control_message(OUT.format(1), [2, "Confirm"])
    host.run_frame()
    assert live(host)[0] == 2


def layout(host):
    blob, _ = touchosc_export.for_patch(host.patch(), dict(host.graph.instances), "Rig")
    root = ET.fromstring(zlib.decompress(blob))
    return {n.findtext("properties/property[key='name']/value"): n for n in root.iter("node")}


def source_buttons(nodes):
    """matrix1's Router page's source buttons (Routing ▾, its modal XY panel): {input number: node}."""
    return {int(props(n)["tag"].split()[1]): n for n in nodes.values()
            if n.get("type") == "BUTTON" and (props(n).get("tag") or "").startswith(OUT.format(1))}


def test_the_patch_layout_holds_a_source_where_it_would_feed_back(host):
    """On matrix1's Router page each source button routes into the output picked, held (0.6 s)
    where that output's route would feed back; the spare output4 has no destination."""
    nodes = layout(host)
    # every_route: Side B into Deck A may loop once Side A goes to Deck B, so it is held too
    m = host.graph.instances["matrix1"]
    loops = matrix.feedback(m, host.graph.instances, every_route=True)
    assert loops["output1"] == [2, 3, 4]
    buttons = source_buttons(nodes)
    assert buttons
    for n, b in buttons.items():
        addresses, number, holds = props(b)["tag"].split()[:3]
        assert addresses.split("|") == [OUT.format(k) for k in (1, 2, 3)] and int(number) == n
        assert holds.split("|") == [str(touchosc_export.HOLD_SECONDS) if n in loops.get(f"output{k}", []) else "0"
                                    for k in (1, 2, 3)]
    held = [n for n in buttons if n in loops["output1"]]
    assert held and all(f"{props(buttons[n])['name']}_ring" in nodes for n in held)


def test_what_the_layouts_crosspoint_buttons_send_lands(host):
    for n, node in source_buttons(layout(host)).items():
        addresses, _, holds = props(node)["tag"].split()[:3]
        for address, hold in zip(addresses.split("|"), holds.split("|")):
            message = touchosc_export.confirmed(address, n) if float(hold) else (address, [n])
            assert host.apply_control_message(*message), (address, n)
            assert host.apply_control_message(address, [0])
