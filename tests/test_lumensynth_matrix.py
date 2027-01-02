"""The Matrix router through the headless Host (MagicLumenSynth, #86): a growing row of picture
inputs and a growing row of picture outputs, each output showing one input or none. Each output
is a whole-number parameter, output<n>, holding its input's number (0: nothing), and changes wait
for the Matrix's quantize point as a Bus router's cuts do.

Time is the Host's own (set_time): the master clock runs on tap tempo's default 120 BPM, so beat
b falls at b / 2 seconds. Inputs are the flat test module, input n a grey n / 8; outputs are
wired into Viewers (view<n>), so reading output n says which input it shows."""
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
import zlib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import matrix  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import on_air  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import routers  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import instance  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def rig(inputs=3, outputs=3, params=None):
    """flat1 .. flat<inputs> into matrix1's inputs; its outputs 1 .. <outputs> into view<n>."""
    flats = [{"id": f"flat{n}", "module": "flat", "name": f"Flat {n}", "params": {"level": n / 8}}
             for n in range(1, inputs + 1)]
    views = [{"id": f"view{n}", "module": "viewer", "name": f"View {n}"} for n in range(1, outputs + 1)]
    return {"format": 3,
            "instances": [{"id": "matrix1", "module": "matrix", "name": "Matrix 1", "params": params or {}},
                          *flats, *views],
            "wires": [{"from": [f"flat{n}", "picture"], "to": ["matrix1", f"input{n}"]} for n in range(1, inputs + 1)]
            + [{"from": ["matrix1", f"output{n}"], "to": [f"view{n}", "picture"]} for n in range(1, outputs + 1)]}


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(rig(params={"output1": 1, "output2": 2, "output3": 3}))
        yield h


def shown(host, beat=None, outputs=3):
    """Run a frame (at `beat`, if given): the input each output shows, by its grey (0: none,
    transparent black)."""
    if beat is not None:
        host.set_time(beat / 2)
    host.run_frame()
    out = []
    for n in range(1, outputs + 1):
        r, g, b, a = host.read_output("matrix1", f"output{n}")[0, 0].tolist()
        out.append(round(r * 8) if a else 0)
        if not a:
            assert (r, g, b) == (0, 0, 0)
    return out


def ports(host, side):
    box = next(b for b in node_graph.describe(host)["instances"] if b["id"] == "matrix1")
    return [p["id"] for p in box[side]]


def cut(host, output, input_):
    assert host.apply_control_message(f"/lumensynth/matrix1/output{output}", [input_])


def test_each_output_shows_its_selected_inputs_picture(host):
    assert shown(host) == [1, 2, 3]


def test_one_input_feeds_several_outputs(host):
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    cut(host, 1, 2)
    cut(host, 3, 2)
    assert shown(host) == [2, 2, 2]


def test_nothing_and_an_unwired_input_both_show_transparent_black(host):
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    cut(host, 1, 0)
    cut(host, 2, 4)                                     # the spare input: unwired
    cut(host, 3, 9)                                     # past the last input
    assert shown(host) == [0, 0, 0]


def test_inputs_and_outputs_each_keep_one_spare(host):
    assert ports(host, "inputs") == ["input1", "input2", "input3", "input4"]
    assert ports(host, "outputs") == ["output1", "output2", "output3", "output4"]


def test_changes_wait_for_the_next_beat_by_default(host):
    shown(host, 1.25)
    cut(host, 1, 3)
    assert shown(host, 1.9) == [1, 2, 3]
    assert shown(host, 2.05) == [3, 2, 3]


def test_quantize_next_bar_and_immediate(host):
    host.apply_control_message("/lumensynth/matrix1/quantize", ["next_bar"])
    shown(host, 1.25)
    cut(host, 1, 3)
    assert shown(host, 3.9) == [1, 2, 3]
    assert shown(host, 4.1) == [3, 2, 3]
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    cut(host, 2, 1)
    assert shown(host, 4.15) == [3, 1, 3]


def test_changes_on_one_beat_land_together_in_the_order_made(host):
    shown(host, 1.25)
    cut(host, 1, 3)
    cut(host, 2, 3)
    cut(host, 1, 2)                                     # the later change to output 1 wins
    assert shown(host, 1.9) == [1, 2, 3]
    assert shown(host, 2.05) == [2, 3, 3]


def test_a_queued_change_survives_wiring_a_spare_input_and_output(host):
    shown(host, 1.25)
    cut(host, 4, 2)                                     # the spare output, queued
    host.add_instance({"id": "flat4", "module": "flat", "params": {"level": 4 / 8}})
    host.add_wire(("flat4", "picture"), ("matrix1", "input4"))
    host.add_instance({"id": "view4", "module": "viewer"})
    host.add_wire(("matrix1", "output4"), ("view4", "picture"))
    cut(host, 1, 4)
    assert shown(host, 2.05, outputs=4) == [4, 2, 3, 2]


def test_unwiring_an_input_keeps_the_crosspoints_that_point_at_it(host):
    host.remove_wire(("matrix1", "input2"))
    assert shown(host) == [1, 0, 3]
    host.add_wire(("flat2", "picture"), ("matrix1", "input2"))
    assert shown(host) == [1, 2, 3]


def test_outputs_are_set_over_osc_and_reported_back(host):
    shown(host, 1.25)
    cut(host, 2, 1)
    assert dict(host.controls())["/lumensynth/matrix1/output2"] == [2.0]     # not landed yet
    shown(host, 2.05)
    controls = dict(host.controls())
    assert controls["/lumensynth/matrix1/output2"] == [1.0]
    assert controls["/lumensynth/matrix1/quantize"] == ["next_beat"]


def test_a_modulated_output_stays_a_whole_input(host):
    host.apply_control_message("/lumensynth/matrix1/output1/mod/shape", ["sine"])
    host.apply_control_message("/lumensynth/matrix1/output1/mod/depth", [0.04])
    for beat in (0.3, 0.9, 1.6, 2.2):
        host.set_time(beat / 2)
        host.run_frame()
        r = host.read_output("matrix1", "output1")[0, 0, 0] * 8
        assert abs(r - round(r)) < 1e-4


def test_a_saved_patch_reopens_with_the_same_ports_and_crosspoints(host, ctx):
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    cut(host, 1, 3)
    cut(host, 4, 2)
    shown(host)
    saved = host.patch()
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.load_patch(saved)
        assert ports(again, "outputs") == ["output1", "output2", "output3", "output4"]
        assert shown(again, outputs=4) == [3, 2, 3, 2]


def test_the_host_reports_the_grid(host):
    shown(host, 1.25)
    cut(host, 2, 3)
    grid = host.matrix("matrix1")
    assert grid["inputs"][:2] == [
        {"id": "input1", "number": 1, "source": "Flat 1", "label": "Flat 1", "wired": True, "hidden": False},
        {"id": "input2", "number": 2, "source": "Flat 2", "label": "Flat 2", "wired": True, "hidden": False}]
    assert grid["inputs"][3] == {"id": "input4", "number": 4, "source": None, "label": "4", "wired": False,
                                 "hidden": False}
    assert grid["outputs"][1] == {"id": "output2", "number": 2, "label": "Output 2", "named": False,
                                  "feeds": ["View 2"], "wired": True, "hidden": False, "live": 2, "pending": 3,
                                  "held": None, "feedback": [], "filtered": [], "refused": []}
    assert grid["outputs"][3] == {"id": "output4", "number": 4, "label": "Output 4", "named": False, "feeds": [],
                                  "wired": False, "hidden": False, "live": 0, "pending": None, "held": None,
                                  "feedback": [], "filtered": [], "refused": []}
    shown(host, 2.05)
    assert host.matrix("matrix1")["outputs"][1]["pending"] is None


def use_take(host, on=True):
    assert host.apply_control_message("/lumensynth/matrix1/use_take", [1 if on else 0])


def take(host):
    assert host.apply_control_message("/lumensynth/matrix1/take", [1])


def test_use_take_is_off_by_default_and_changes_land_as_before(host):
    assert dict(host.controls())["/lumensynth/matrix1/use_take"] == [0]
    shown(host, 1.25)
    cut(host, 1, 3)
    assert shown(host, 2.05) == [3, 2, 3]


def test_with_use_take_changes_wait_for_take_and_land_together_at_the_quantize_point(host):
    use_take(host)
    shown(host, 1.25)
    cut(host, 1, 3)
    cut(host, 2, 3)
    cut(host, 1, 2)                                     # the later change to output 1 wins
    assert shown(host, 2.05) == [1, 2, 3]               # a beat passed: still held
    assert shown(host, 5.5) == [1, 2, 3]
    grid = host.matrix("matrix1")["outputs"]
    assert [(o["live"], o["pending"], o["held"]) for o in grid[:3]] == [(1, None, 2), (2, None, 3), (3, None, None)]
    take(host)
    assert shown(host, 5.9) == [1, 2, 3]                # Take waits for the next beat (quantize)
    assert shown(host, 6.05) == [2, 3, 3]
    assert [o["held"] for o in host.matrix("matrix1")["outputs"]] == [None] * 4


def test_a_second_take_while_one_waits_calls_it_off(host):
    # scoobiekw/MagicLumenSynth#395: an armed Take pressed again is called off, as a Bus router's
    use_take(host)
    shown(host, 1.25)
    cut(host, 1, 3)
    take(host)
    assert host.pending("matrix1") == ["take"]
    take(host)
    assert host.pending("matrix1") == []
    assert shown(host, 2.05) == [1, 2, 3]               # nothing landed at the beat
    take(host)
    assert shown(host, 3.05) == [3, 2, 3]               # a fresh press lands as before


def test_take_with_nothing_held_changes_nothing(host):
    use_take(host)
    take(host)
    assert shown(host, 1.05) == [1, 2, 3]


def test_turning_use_take_off_sends_held_changes_on(host):
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    use_take(host)
    cut(host, 3, 1)
    assert shown(host) == [1, 2, 3]
    use_take(host, False)
    assert shown(host) == [1, 2, 1]
    cut(host, 2, 1)                                     # and off, changes land as before
    assert shown(host) == [1, 1, 1]


def test_a_held_change_replaces_one_still_waiting_from_before_use_take(host):
    host.apply_control_message("/lumensynth/matrix1/quantize", ["next_bar"])
    shown(host, 1.25)
    cut(host, 1, 3)                                     # waits for the bar
    use_take(host)
    cut(host, 1, 2)                                     # held: replaces it
    assert host.matrix("matrix1")["outputs"][0]["pending"] is None
    assert host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    take(host)
    assert shown(host, 1.3) == [2, 2, 3]
    assert shown(host, 4.1) == [2, 2, 3]                # the bar passes: the old change doesn't land


def test_unticking_use_take_shows_nothing_held_at_once(host):
    use_take(host)
    cut(host, 1, 3)
    use_take(host, False)
    assert host.matrix("matrix1")["outputs"][0]["held"] is None
    assert host.matrix("matrix1")["outputs"][0]["pending"] == 3


def test_use_take_is_saved_and_take_is_a_trigger(host, ctx):
    use_take(host)
    saved = host.patch()
    matrix = next(i for i in saved["instances"] if i["id"] == "matrix1")
    assert matrix["params"]["use_take"] is True
    assert {"address": "/lumensynth/matrix1/take", "instance": "matrix1", "trigger": "take",
            "quantize": "next_beat"} in host.triggers()
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.load_patch(saved)
        again.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
        again.apply_control_message("/lumensynth/matrix1/output1", [3])
        assert shown(again) == [1, 2, 3]                # held: use take came back on


def test_held_changes_survive_a_live_edit(host):
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    use_take(host)
    cut(host, 1, 3)
    assert host.apply_control_message("/lumensynth/instance/add", ["flat", "flat9"])
    shown(host)
    take(host)
    assert shown(host) == [3, 2, 3]


def test_an_8_by_8_matrix_routes_every_output(ctx):
    order = [3, 8, 1, 6, 2, 7, 4, 5]                               # past any GPU's 8 colour attachments with the spare
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(rig(8, 8, {f"output{n}": i for n, i in enumerate(order, 1)}))
        assert ports(host, "outputs")[-1] == "output9"
        assert shown(host, outputs=8) == order


def test_the_matrix_runs_only_the_inputs_it_shows(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(rig(params={"output1": 2}))
        host.watch(["view1"])
        host.run_frame()
        assert "flat2" in host.status()["ran"]
        assert "flat1" not in host.status()["ran"]


def test_only_a_matrix_output_that_reaches_an_output_keeps_its_input_on_air(ctx):
    """MagicLumenSynth#631: on air follows the port a wire leaves from. Output 1 goes to a Full
    Screen and keeps Flat 1 running; output 2, on a Viewer alone, keeps nothing on air, so Flat 2
    is idle until the Viewer is shown (and then only previewed)."""
    patch = rig(params={"output1": 1, "output2": 2})
    patch["instances"].append({"id": "out", "module": "fullscreen_out", "name": "Out", "params": {"display": "none"}})
    patch["wires"].append({"from": ["matrix1", "output1"], "to": ["out", "picture"]})
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.run_frame()
        live = on_air.live(host.graph)
        assert {"flat1", "matrix1", "out"} <= live and not {"flat2", "flat3"} & live
        assert "flat2" not in host.status()["ran"]
        host.watch(["view2"])
        host.run_frame()
        assert "flat2" in on_air.previewed(host.graph, ["view2"]) and "flat2" not in on_air.live(host.graph)


def test_the_matrix_and_the_bus_router_are_in_the_module_list(host):
    names = {m["id"]: m["name"] for m in node_graph.describe(host)["modules"]}
    assert names["matrix"] == "Matrix Router"
    assert names["router"] == "Bus Router"


def test_a_new_instance_gets_a_readable_name(host):
    iid = host.add_instance({"module": "matrix"})
    assert iid == "matrix2"
    assert next(i for i in host.patch()["instances"] if i["id"] == iid)["name"] == "Matrix 2"


# --- Visible points (#88): which of a Matrix's inputs and outputs its grid shows

def view(host, port, hidden=True, matrix="matrix1"):
    host.apply_edits([{"op": "view", "id": matrix, "port": port, "hidden": hidden}])


def hidden(host, matrix="matrix1"):
    grid = host.matrix(matrix)
    return [p["id"] for side in ("inputs", "outputs") for p in grid[side] if p["hidden"]]


def test_everything_is_visible_until_hidden(host):
    assert hidden(host) == []
    assert "hidden" not in host.patch()["instances"][0]           # omitted when nothing is hidden


def test_hiding_a_point_changes_the_grid_but_not_routing_osc_or_the_node_graph(host):
    view(host, "input2")
    view(host, "output3")
    assert hidden(host) == ["input2", "output3"]
    assert shown(host) == [1, 2, 3]                                # still routing
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    cut(host, 3, 2)                                                # OSC reaches a hidden output
    assert shown(host) == [1, 2, 2]
    assert "input2" in ports(host, "inputs") and "output3" in ports(host, "outputs")
    view(host, "input2", hidden=False)
    assert hidden(host) == ["output3"]


def test_spares_and_newly_wired_points_are_visible_until_hidden(host):
    assert hidden(host) == []                                      # the spares start shown
    view(host, "input4")
    assert hidden(host) == ["input4"]                              # and can be hidden
    host.add_wire(("flat1", "picture"), ("matrix1", "input4"))     # wiring it shows it again,
    assert hidden(host) == []                                      # and the new spare is shown
    view(host, "input3")
    host.remove_wire(("matrix1", "input3"))
    host.add_wire(("flat3", "picture"), ("matrix1", "input3"))     # newly wired: shown again
    assert hidden(host) == []


def test_hidden_points_are_saved_per_matrix_and_reopen(host, ctx):
    host.add_instance({"id": "matrix2", "module": "matrix"})
    host.add_wire(("flat1", "picture"), ("matrix2", "input1"))
    view(host, "output1")
    view(host, "input1", matrix="matrix2")
    saved = host.patch()
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.load_patch(saved)
        assert hidden(again) == ["output1"]
        assert hidden(again, "matrix2") == ["input1"]

# --- Labels (#551): an output's name, set in the Matrix and kept with it; a Bus router input
# wired from an output takes it, in the page and in a TouchOSC export.

def label(host, port, text, matrix="matrix1"):
    host.apply_edits([{"op": "label", "id": matrix, "port": port, "label": text}])


def labels(host):
    return [o["label"] for o in host.matrix("matrix1")["outputs"]]


def with_bus_router(host):
    """routera, a Bus router, fed by matrix1's output1 and output2 and by flat3 straight in."""
    host.add_instance({"id": "routera", "module": "router", "name": "Side A"})
    host.add_wire(("matrix1", "output1"), ("routera", "input1"))
    host.add_wire(("matrix1", "output2"), ("routera", "input2"))
    host.add_wire(("flat3", "picture"), ("routera", "input3"))


def test_an_output_named_in_the_matrix_is_kept_in_the_patch_and_survives_save_and_load(host, ctx):
    assert labels(host) == ["Output 1", "Output 2", "Output 3", "Output 4"]
    label(host, "output2", "  Deck 1 ")
    assert labels(host)[1] == "Deck 1" and host.matrix("matrix1")["outputs"][1]["named"]
    assert host.patch()["instances"][0]["labels"] == {"output2": "Deck 1"}
    assert shown(host) == [1, 2, 3]                                  # routing as it was
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.load_patch(host.patch())
        assert labels(again)[1] == "Deck 1"
    label(host, "output2", None)                                     # null: the name taken off
    assert labels(host)[1] == "Output 2" and "labels" not in host.patch()["instances"][0]


def test_naming_an_output_is_a_step_of_undo(host):
    label(host, "output1", "Cam 1")
    assert host.history()["undo"] == "Rename an output of Matrix 1"
    host.undo()
    assert labels(host)[0] == "Output 1"
    host.redo()
    assert labels(host)[0] == "Cam 1"


def test_an_empty_over_long_or_misplaced_label_edit_is_refused(host):
    for port, text in (("output1", ""), ("output1", "x" * 33), ("input1", "Cam"), ("output1", 5)):
        with pytest.raises(ManifestError):
            label(host, port, text)
    with pytest.raises(ManifestError):
        label(host, "output1", "Cam", matrix="flat1")                # only a Matrix has labels
    assert labels(host)[0] == "Output 1"


def test_an_output_is_named_over_osc_and_an_empty_or_over_long_name_refused(host):
    assert host.apply_control_message("/lumensynth/matrix1/label/output3", ["PTZ"])
    assert labels(host)[2] == "PTZ"
    assert host.history()["undo"] == "Rename an output of Matrix 1"
    for args in ([""], ["   "], ["x" * 33], [], [3]):
        assert not host.apply_control_message("/lumensynth/matrix1/label/output3", args)
    assert not host.apply_control_message("/lumensynth/matrix1/label/output9", ["Nine"])     # no such output
    assert not host.apply_control_message("/lumensynth/flat1/label/output1", ["Cam"])        # not a Matrix
    assert labels(host)[2] == "PTZ"


def test_a_malformed_labels_field_in_a_patch_neither_shows_nor_stops_an_edit(host, ctx):
    patch = host.patch()
    patch["instances"][0]["labels"] = "Deck"
    host.load_patch(patch)
    assert labels(host)[0] == "Output 1"
    host.apply_edits([{"op": "place", "id": "flat1", "position": [10, 10]}])     # in place: still applies
    label(host, "output1", "Cam 1")
    assert host.patch()["instances"][0]["labels"] == {"output1": "Cam 1"}


def test_another_instances_parameter_called_label_keeps_its_addresses(host):
    """Only /lumensynth/<matrix>/label/output<n> is a label: anything else under /label/ goes on
    to the parameters (here none is called label, so it is refused as unknown, not as a label)."""
    assert host._label_message("/lumensynth/flat1/label/norm", [0.5]) is None
    assert host._label_message("/lumensynth/matrix1/label/norm", [0.5]) is None


def test_renaming_an_output_relabels_the_bus_router_inputs_it_feeds(host):
    with_bus_router(host)
    assert host.input_labels("routera") == ["Matrix 1 · Output 1", "Matrix 1 · Output 2", "Flat 3", "4"]
    label(host, "output2", "Deck 1")
    assert host.input_labels("routera") == ["Matrix 1 · Output 1", "Deck 1", "Flat 3", "4"]
    host.undo()
    assert host.input_labels("routera")[1] == "Matrix 1 · Output 2"


def test_a_matrix_input_wired_from_a_group_shows_the_groups_name(host):
    host.apply_edits([{"op": "group", "ids": ["flat1"], "name": "Cam A"}])
    assert [i["label"] for i in host.matrix("matrix1")["inputs"]] == ["Cam A", "Flat 2", "Flat 3", "4"]


def test_a_touchosc_export_names_the_buttons_after_the_labels(host):
    with_bus_router(host)
    label(host, "output1", "Cam 1")
    blob, _ = touchosc_export.for_patch(host.patch(), dict(host.graph.instances), "Rig")
    texts = {n.findtext("properties/property[key='name']/value"): n.findtext("values/value[key='text']/default")
             for n in ET.fromstring(zlib.decompress(blob)).iter("node") if n.get("type") == "LABEL"}
    assert [texts[f"routera_program_{n}"] for n in (1, 2, 3, 4)] == ["Cam 1", "Matrix 1 · Output 2", "Flat 3", "4"]
    page = next(k[:-len("_destination1_label")] for k, t in texts.items()     # matrix1's Router page (Routing ▾)
                if k.endswith("_destination1_label") and t == "Cam 1")
    assert [texts[f"{page}_destination{k}_label"] for k in (1, 2)] == ["Cam 1", "Output 2"]
    sources = sorted((k, t) for k, t in texts.items() if re.fullmatch(rf"{page}_in\d+_label", k))
    assert [t for _, t in sources] == ["Flat 1", "Flat 2", "Flat 3"]


def test_the_matrix_pane_names_an_output_on_a_double_click_and_router_rows_show_labels():
    page = page_source.page_text()
    assert 'th.ondblclick = e => { if (!["BUTTON", "INPUT"].includes(e.target.tagName)) rename(th, o); };' in page
    assert 'api("/api/edit", {edits: [{op: "label", id: inst.id, port: o.id, label: text || null}]});' in page
    assert "(inst.input_labels || [])[k]" in page                     # a Bus router's rows


# --- The grid in the Parameters pane (#87): what the page reads and what its clicks send.
# Last in the file: starting the app leaves this module's GL context not current.

# --- Salvos: named sets of crosspoints (matrix.py)

def salvo(host, action, name, ok=True):
    assert host.apply_control_message(f"/lumensynth/matrix1/salvo/{action}", [name]) is ok


def test_a_salvo_saved_with_nothing_held_is_every_outputs_routing(host):
    salvo(host, "save", "all")
    assert host.matrix("matrix1")["salvos"] == ["all"]
    matrix = next(i for i in host.patch()["instances"] if i["id"] == "matrix1")
    assert matrix["salvos"] == {"all": {"output1": 1, "output2": 2, "output3": 3, "output4": 0}}


def test_in_take_mode_a_salvo_saves_what_is_held_and_loads_held_for_take(host):
    use_take(host)
    cut(host, 2, 1)
    cut(host, 3, 1)
    salvo(host, "save", " Ones ")                       # trimmed
    matrix = next(i for i in host.patch()["instances"] if i["id"] == "matrix1")
    assert matrix["salvos"] == {"Ones": {"output2": 1, "output3": 1}}
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    take(host)
    assert shown(host) == [1, 1, 1]
    cut(host, 2, 2)
    cut(host, 3, 3)
    take(host)
    assert shown(host) == [1, 2, 3]
    salvo(host, "load", "Ones")
    assert shown(host) == [1, 2, 3]                     # held
    assert [o["held"] for o in host.matrix("matrix1")["outputs"][:3]] == [None, 1, 1]
    take(host)
    assert shown(host) == [1, 1, 1]


def test_outside_take_mode_a_salvo_loads_at_once_not_at_the_quantize_point(host):
    shown(host, 1.25)
    cut(host, 1, 3)                                     # waits for the beat: the salvo replaces it
    salvo(host, "save", "now")                          # 1, 2, 3 (the change is only waiting)
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    cut(host, 1, 2)
    cut(host, 3, 2)
    assert shown(host, 1.3) == [2, 2, 2]
    host.apply_control_message("/lumensynth/matrix1/quantize", ["next_bar"])
    salvo(host, "load", "now")
    assert shown(host, 1.35) == [1, 2, 3]
    assert shown(host, 4.1) == [1, 2, 3]


def test_salvos_are_kept_in_the_patch_and_can_be_removed(host, ctx):
    salvo(host, "save", "b")
    salvo(host, "save", "A")
    assert host.matrix("matrix1")["salvos"] == ["A", "b"]
    saved = host.patch()
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.load_patch(saved)
        assert again.matrix("matrix1")["salvos"] == ["A", "b"]
    salvo(host, "remove", "A")
    salvo(host, "remove", "b")
    assert host.matrix("matrix1")["salvos"] == []
    assert "salvos" not in next(i for i in host.patch()["instances"] if i["id"] == "matrix1")


def test_a_salvo_survives_a_live_edit_and_skips_outputs_that_have_gone(host):
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    salvo(host, "save", "x")                            # 1, 2, 3
    host.graph.instances["matrix1"].extra["salvos"]["x"]["output9"] = 2    # an output it no longer has
    assert host.apply_control_message("/lumensynth/instance/add", ["flat", "flat9"])
    cut(host, 1, 3)
    assert shown(host) == [3, 2, 3]
    salvo(host, "load", "x")
    assert shown(host) == [1, 2, 3]
    assert ports(host, "outputs") == ["output1", "output2", "output3", "output4"]


def test_feedback_names_the_salvo_loaded_last_for_a_controllers_light(host):
    """/lumensynth/<matrix>/salvo/loaded (feedback only, #632): "" till one loads, then its name,
    held for Take or not; removing it puts the light out."""
    def loaded():
        return dict(host.controls())["/lumensynth/matrix1/salvo/loaded"]
    salvo(host, "save", "Show")
    salvo(host, "save", "Safe: Logo")
    assert loaded() == [""]
    salvo(host, "load", " Show ")
    assert loaded() == ["Show"]
    use_take(host)
    salvo(host, "load", "Safe: Logo")                   # held for Take: still the one loaded last
    assert loaded() == ["Safe: Logo"]
    salvo(host, "remove", "Show")
    assert loaded() == ["Safe: Logo"]
    salvo(host, "remove", "Safe: Logo")
    assert loaded() == [""]


def test_the_salvo_loaded_last_stays_lit_across_a_live_edit(host):
    """A live edit makes new instances (the graph's swap): the Salvo loaded last goes with them."""
    salvo(host, "save", "Show")
    salvo(host, "load", "Show")
    assert host.apply_control_message("/lumensynth/instance/add", ["flat", "flat9"])
    assert dict(host.controls())["/lumensynth/matrix1/salvo/loaded"] == ["Show"]


@pytest.mark.parametrize("action, name", [("load", "nothing"), ("remove", "nothing"), ("save", ""), ("save", "x" * 65)])
def test_bad_salvo_messages_are_refused(host, action, name):
    salvo(host, action, name, ok=False)


def test_a_patch_salvo_that_isnt_a_number_is_passed_over(host):
    host.graph.instances["matrix1"].extra["salvos"] = {"x": {"output1": float("nan"), "output2": 3}, "y": "no"}
    assert host.matrix("matrix1")["salvos"] == ["x"]
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    salvo(host, "load", "x")
    assert shown(host) == [1, 3, 3]


def test_a_salvo_isnt_for_other_modules(host):
    assert host.apply_control_message("/lumensynth/flat1/salvo/save", ["x"]) is False
    with pytest.raises(ValueError):
        host.save_salvo("flat1", "x")


def test_the_page_offers_salvos_in_take_mode():
    page = page_source.page_text()
    assert "setHidden(el, !m.use_take);" in page
    assert 'CFG.control[`salvo_${action}`]' in page


def test_the_page_gets_the_grid_and_a_click_routes(tmp_path):
    # (that a click waits for the quantize point is the Host's: test_changes_wait_for_the_next_beat_by_default)
    needs_gl()
    patch = rig(params={"output1": 1, "output2": 2, "output3": 3, "quantize": "immediate"})
    for inst in patch["instances"]:             # the app has only its own modules: Patterns for the flats
        if inst["module"] == "flat":
            inst.update(module="pattern", params={})
    (tmp_path / "last_patch.json").write_text(json.dumps(patch), encoding="utf-8")
    a = App(tmp_path)
    try:
        grid = instance(a.json("/api/state"), "matrix1")["matrix"]
        assert [i["source"] for i in grid["inputs"]] == ["Flat 1", "Flat 2", "Flat 3", None]
        assert [o["feeds"] for o in grid["outputs"]] == [["View 1"], ["View 2"], ["View 3"], []]
        assert [o["live"] for o in grid["outputs"]] == [1, 2, 3, 0]
        assert a.control("/lumensynth/matrix1/output2", 3)["ok"]          # a cell clicked
        assert a.post("/api/edit", {"edits": [{"op": "rename", "id": "flat3", "name": "Kaleido"}]})["ok"]
        end = time.monotonic() + 10
        while time.monotonic() < end:
            grid = instance(a.json("/api/state"), "matrix1")["matrix"]
            if grid["outputs"][1]["live"] == 3 and grid["inputs"][2]["source"] == "Kaleido":
                break
            time.sleep(0.1)
        assert grid["outputs"][1]["live"] == 3
        assert grid["inputs"][2]["source"] == "Kaleido"                   # renames relabel at once
        params = [p["id"] for p in instance(a.json("/api/state"), "matrix1")["params"]]
        assert "output4" in params and "quantize" in params               # OSC, MIDI learn: still parameters
        take_ = next(p for p in instance(a.json("/api/state"), "matrix1")["params"] if p["id"] == "take")
        assert take_["shown_by"] == "use_take"                            # the page hides it while that's off
    finally:
        a.close()



@pytest.mark.parametrize("shown_by", ["nothing", "amount", "go"])
def test_a_parameter_is_shown_by_a_toggle_of_its_module(tmp_path, shown_by):
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "x.frag").write_text("void main() {}")
    (folder / "manifest.json").write_text(json.dumps({
        "id": "bad", "version": "1.0.0", "outputs": [{"id": "out", "kind": "picture"}],
        "parameters": [{"id": "amount", "type": "float", "range": [0, 1], "default": 0},
                       {"id": "on", "type": "toggle", "default": False},
                       {"id": "go", "type": "trigger", "shown_by": shown_by}],
        "passes": [{"fragment": "x.frag"}]}))
    with pytest.raises(ManifestError):
        load_manifest(folder)
    (folder / "manifest.json").write_text((folder / "manifest.json").read_text().replace(f'"{shown_by}"}}', '"on"}'))
    assert load_manifest(folder).parameter("go").shown_by == "on"


def test_the_page_hides_a_parameter_while_its_toggle_is_off_and_the_grid_shows_held_points():
    page = page_source.page_text()
    assert "setHidden(row, !shownBy(inst, p.shown_by));" in page
    assert ".param[hidden] { display: none; }" in page        # .param's display: grid would show it
    assert 'held ? "held" : ""' in page


def test_the_page_shows_the_grid_in_the_matrix_pane_not_in_the_parameters_pane():
    page = page_source.page_text()
    assert "matrixPane.update(s);" in page                       # a pane of its own, placed by tiles
    assert 'box = el("div", {className: "box", id: "matrix"});' in page
    assert "popover matrix-popout" not in page                   # no longer a panel over the page
    assert 'await selectBox({instance: inst.id});' in page    # Grid: every window's pane shows it
    assert "new ResizeObserver(fit).observe(scroll);" in page    # the cells grow with the pane


# --- The Matrix pane (layout.py "matrix"; its place and size: test_lumensynth_layout.py).

def nodes(node):
    yield node
    for c in node.get("children", []):
        yield from nodes(c)


def test_selecting_a_matrix_shows_its_pane_tab_and_the_config_names_the_pane(tmp_path):
    needs_gl()
    patch = rig()
    for inst in patch["instances"]:
        if inst["module"] == "flat":
            inst.update(module="pattern", params={})
    (tmp_path / "last_patch.json").write_text(json.dumps(patch), encoding="utf-8")
    a = App(tmp_path)
    try:
        config = a.json("/api/config")
        assert "matrix" in config["layout"]["optional"] and config["layout"]["names"]["matrix"] == "Matrix"
        assert config["matrix"]["max_cell"] >= 20
        assert a.post("/api/layout", {"op": "tab", "pane": "matrix", "to": "parameters"})["ok"]
        assert a.post("/api/layout", {"op": "activate", "pane": "parameters"})["ok"]

        def group():
            return next(n for n in nodes(a.json("/api/state")["layout"]["windows"][0]["root"])
                        if "matrix" in n.get("tabs", []))
        assert a.post("/api/select", {"instance": "matrix1"})["ok"]
        assert group()["active"] == "matrix"
        assert a.json("/api/state")["selection"]["instance"] == "matrix1"     # every window's pane follows it
        assert a.post("/api/select", {"instance": "flat1"})["ok"]           # not a Matrix: Parameters
        assert group()["active"] == "parameters"
    finally:
        a.close()


def test_a_bus_router_keeping_its_preview_from_a_matrix_output_keeps_only_that_input_running(ctx):
    """MagicLumenSynth#631: a Bus router's Preview kept running (keep_preview on) reads the one
    Matrix output it is wired from, not every input the Matrix's other outputs show."""
    patch = rig(params={"output1": 1, "output2": 2})
    patch["instances"].append({"id": "bus", "module": "router", "name": "Bus", "params": {"program": 2, "preview": 1}})
    patch["wires"] += [{"from": ["matrix1", "output1"], "to": ["bus", "input1"]},
                       {"from": ["flat3", "picture"], "to": ["bus", "input2"]}]
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.run_frame()
        kept = on_air.previewed(host.graph)
        assert {"matrix1", "flat1"} <= kept and "flat2" not in kept


# --- The Filter (#640): which Sources each output's own panel offers

def check(host, port, n, checked):
    return host.apply_control_message(f"/lumensynth/matrix1/filter/{port}", [n, 1 if checked else 0])


def filtered(host):
    return {o["id"]: o["filtered"] for o in host.matrix("matrix1")["outputs"] if o["filtered"]}


def immediate(host):
    assert host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])


def test_an_unchecked_source_is_kept_in_the_patch_and_what_is_live_stays(host, ctx):
    """Unchecking a Source for an output cuts nothing: an output showing it goes on showing it.
    The Filter is kept in the patch, and checking a Source again takes it out of it."""
    assert check(host, "output1", 1, False) and check(host, "output1", 3, False) and check(host, "output2", 1, False)
    assert filtered(host) == {"output1": [1, 3], "output2": [1]}
    assert shown(host) == [1, 2, 3]                     # output 1 shows input 1, left off it since
    saved = host.patch()
    assert next(i for i in saved["instances"] if i["id"] == "matrix1")["filter"] == {"output1": [1, 3], "output2": [1]}
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.load_patch(saved)
        assert filtered(again) == {"output1": [1, 3], "output2": [1]}
        assert shown(again) == [1, 2, 3]                # and as the patch opens
    assert check(host, "output2", 1, True)
    assert filtered(host) == {"output1": [1, 3]}
    assert host.apply_control_message("/lumensynth/matrix1/filter/clear", [])
    assert filtered(host) == {}
    assert "filter" not in next(i for i in host.patch()["instances"] if i["id"] == "matrix1")


# --- The Matrix does its own filtering (#941): an output routes only what its Filter leaves in

def test_an_output_refuses_a_source_its_filter_leaves_out(host):
    """However it is picked (its number, or 0 to 1 as a knob sends), an output's left out Source is
    refused and what it shows stays; another output still takes it, and nothing (0) always goes."""
    immediate(host)
    check(host, "output1", 2, False)
    assert not host.apply_control_message("/lumensynth/matrix1/output1", [2])
    assert not host.apply_control_message("/lumensynth/matrix1/output1/norm", [2 / 64])
    assert not host.apply_control_message("/lumensynth/matrix1/output1", [2, "confirm"])
    assert shown(host) == [1, 2, 3]
    cut(host, 3, 2)
    cut(host, 1, 3)
    assert shown(host) == [3, 2, 2]
    cut(host, 1, 0)
    assert shown(host) == [0, 2, 2]
    check(host, "output1", 2, True)
    cut(host, 1, 2)
    assert shown(host) == [2, 2, 2]


def test_picking_again_the_left_out_source_an_output_still_shows_is_no_error(host):
    """A left out Source an output still shows can be sent to it again (a pad pressed twice, a
    controller that repeats itself); once something else is routed there, it can't come back."""
    immediate(host)
    check(host, "output1", 1, False)
    cut(host, 1, 1)
    assert shown(host)[0] == 1
    cut(host, 1, 3)
    assert shown(host)[0] == 3
    assert not host.apply_control_message("/lumensynth/matrix1/output1", [1])


def test_the_monitor_says_why_a_left_out_source_was_refused(host):
    host.monitor.read()                                 # as its pane asking: watched
    check(host, "output1", 2, False)
    host.apply_control_message("/lumensynth/matrix1/output1", [2], source="OSC")
    line = host.monitor.read()["entries"][0]
    assert not line["ok"] and "Filter" in line["why"]


@pytest.mark.parametrize("take", [False, True])
def test_a_pick_left_out_while_it_waits_never_lands(host, take):
    """A pick waiting for its bar, or held for Take, whose Source is left out meanwhile doesn't
    land: what the output shows stays. The other outputs' picks land as they would."""
    host.apply_control_message("/lumensynth/matrix1/quantize", ["next_bar"])
    host.apply_control_message("/lumensynth/matrix1/use_take", [take])
    shown(host, 0.5)
    cut(host, 1, 2)
    cut(host, 2, 3)
    check(host, "output1", 2, False)
    if take:
        host.apply_control_message("/lumensynth/matrix1/take", [1])
    assert shown(host, 4.5) == [1, 3, 3]


def test_a_salvo_passes_over_what_the_filter_leaves_out_but_a_safe_one_loads_whole(host):
    """A Salvo routes the outputs that still offer what it holds; a Safe Salvo (the panic button)
    routes all of it, with Use take on too."""
    immediate(host)
    for n in (1, 2, 3):
        cut(host, n, 2)
    assert shown(host) == [2, 2, 2]
    for name in ("All two", "Safe: two"):
        assert host.apply_control_message("/lumensynth/matrix1/salvo/save", [name])
    for n in (1, 2, 3):
        cut(host, n, 1)
    assert shown(host) == [1, 1, 1]
    check(host, "output1", 2, False)
    assert host.apply_control_message("/lumensynth/matrix1/salvo/load", ["All two"])
    assert shown(host) == [1, 2, 2]
    assert host.apply_control_message("/lumensynth/matrix1/salvo/load", ["Safe: two"])
    assert shown(host) == [2, 2, 2]
    for n in (1, 2, 3):
        cut(host, n, 1)
    assert shown(host) == [1, 1, 1]
    host.apply_control_message("/lumensynth/matrix1/use_take", [True])
    assert host.apply_control_message("/lumensynth/matrix1/salvo/load", ["All two"])
    held = {o["id"]: o["held"] for o in host.matrix("matrix1")["outputs"][:3]}
    assert held == {"output1": None, "output2": 2, "output3": 2}
    assert host.apply_control_message("/lumensynth/matrix1/salvo/load", ["Safe: two"])
    host.apply_control_message("/lumensynth/matrix1/take", [1])
    assert shown(host) == [2, 2, 2]


def test_a_preset_passes_over_what_the_filter_leaves_out(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as host:
        host.load_patch(rig(params={"output1": 2, "output2": 2, "output3": 3}))
        host.save_preset("matrix1", "Two")
        immediate(host)
        cut(host, 1, 1)
        cut(host, 2, 1)
        assert shown(host) == [1, 1, 3]
        check(host, "output1", 2, False)
        host.recall_preset("matrix1", "Two")
        assert shown(host) == [1, 2, 3]


@pytest.mark.parametrize("fails", [False, True])
def test_the_filter_is_the_running_patchs_after_an_edit(host, monkeypatch, fails):
    """After a live edit, one that failed too (its shader doesn't compile) and left the patch running
    as it was, an output refuses what the running Matrix's Filter leaves out, not an older one's."""
    immediate(host)
    if fails:
        with monkeypatch.context() as m:
            def broken(*args, **kwargs):
                raise RuntimeError("it doesn't compile")
            m.setattr(type(host.graph), "warm_up", broken)
            with pytest.raises(RuntimeError):
                host.add_instance({"id": "flat9", "module": "flat"})
    else:
        host.add_instance({"id": "flat9", "module": "flat"})
    check(host, "output1", 2, False)
    host.graph.instances["matrix1"].values.set("output1", [2])
    assert shown(host)[0] == 1
    assert next(o for o in host.matrix("matrix1")["outputs"] if o["id"] == "output1")["refused"] == [2]


def test_a_modulator_never_shows_what_the_filter_leaves_out(host):
    """Modulating a crosspoint sweeps it over the inputs: over one left out, the output shows the
    Source routed to it."""
    inst = host.graph.instances["matrix1"]
    check(host, "output1", 2, False)
    now = {**inst.values.targets, "output1": 2.0}       # as an LFO at its top has it
    assert routers.selected(inst, now)["output1"] == "input1"
    assert routers.selected(inst, {**now, "output1": 3.0})["output1"] == "input3"


def test_a_filter_message_for_an_input_or_output_it_lacks_is_refused(host):
    assert not check(host, "output9", 1, False)
    assert not check(host, "output1", 9, False)
    assert not host.apply_control_message("/lumensynth/matrix1/filter/output1", ["two", 0])
    assert filtered(host) == {}


def test_feedback_sends_what_each_output_offers(host):
    """With no Filter an output offers every input in its place, the unwired spare too; with one,
    its checked, wired inputs (#941). The inputs left out go out too, for layouts exported before."""
    check(host, "output3", 1, False)
    sent = dict(host.controls())
    assert sent["/lumensynth/matrix1/output3/offered"] == [2, 3]
    assert sent["/lumensynth/matrix1/output1/offered"] == [1, 2, 3, 4]
    assert sent["/lumensynth/matrix1/output3/filtered"] == [1]
    assert sent["/lumensynth/matrix1/output1/filtered"] == []


def test_filter_sets_are_named_copies_of_the_whole_filter_loaded_and_removed(host, ctx):
    """A Filter set (like a Salvo) keeps the whole Filter under a name in the patch; loading one
    replaces the Filter, outputs it doesn't name offering everything again; feedback names the one
    loaded (or saved) last."""
    def loaded():
        return dict(host.controls())["/lumensynth/matrix1/filterset/loaded"]
    assert loaded() == [""]
    check(host, "output1", 3, False)
    assert host.apply_control_message("/lumensynth/matrix1/filterset/save", ["Cameras"])
    host.apply_control_message("/lumensynth/matrix1/filter/clear", [])
    check(host, "output2", 1, False)
    assert host.apply_control_message("/lumensynth/matrix1/filterset/save", [" Decks "])
    assert host.matrix("matrix1")["filter_sets"] == ["Cameras", "Decks"]
    assert loaded() == ["Decks"]
    assert host.apply_control_message("/lumensynth/matrix1/filterset/load", ["Cameras"])
    assert filtered(host) == {"output1": [3]} and loaded() == ["Cameras"]
    assert not host.apply_control_message("/lumensynth/matrix1/filterset/load", ["Nope"])
    saved = host.patch()
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.load_patch(saved)
        assert again.matrix("matrix1")["filter_sets"] == ["Cameras", "Decks"]
        assert again.apply_control_message("/lumensynth/matrix1/filterset/load", ["Decks"])
        assert {o["id"]: o["filtered"] for o in again.matrix("matrix1")["outputs"] if o["filtered"]} == {"output2": [1]}
    assert host.apply_control_message("/lumensynth/matrix1/filterset/remove", ["Cameras"])
    assert loaded() == [""]
    host.apply_control_message("/lumensynth/matrix1/filterset/remove", ["Decks"])
    assert "filter_sets" not in next(i for i in host.patch()["instances"] if i["id"] == "matrix1")


def test_the_grid_and_the_input_labels_are_kept_until_something_they_show_changes(host):
    """Host.matrix, Host.input_labels: asked for at every poll, worked out again after every kind of change that
    reaches them, and after no other (a fader)."""
    def fresh():
        inst, instances = host.graph.instances["matrix1"], host.graph.instances
        pending = {pid: value for _, q, pid, value in host._queued if q is inst}
        held = host._held.get(id(inst), (inst, {}))[1]
        return matrix.grid(inst, instances, pending, held, host.fields.get("groups") or [])

    osc = host.apply_control_message
    host.run_frame()
    changes = [lambda: osc("/lumensynth/matrix1/output1", [3]),                                     # waits for the next bar
               lambda: shown(host, 4),                                                              # and lands
               lambda: osc("/lumensynth/matrix1/use_take", [1]),
               lambda: osc("/lumensynth/matrix1/output2", [1]),                                     # held for Take
               lambda: osc("/lumensynth/matrix1/take", [1]) and shown(host, 8),
               lambda: osc("/lumensynth/matrix1/filter/output1", [2, 0]),
               lambda: osc("/lumensynth/matrix1/filterset/save", ["Cameras"]),
               lambda: osc("/lumensynth/matrix1/filter/clear", []),
               lambda: osc("/lumensynth/matrix1/salvo/save", ["all"]),
               lambda: host.remove_salvo("matrix1", "all"),
               lambda: host.apply_edits([{"op": "rename", "id": "flat2", "name": "Camera"}]),
               lambda: host.apply_edits([{"op": "undo"}]),
               lambda: host.apply_edits([{"op": "label", "id": "matrix1", "port": "output2", "label": "Deck 1"}]),
               lambda: host.remove_wire(("matrix1", "input3"))]
    for n, change in enumerate(changes):
        before = host.matrix("matrix1")
        assert host.matrix("matrix1") is before == fresh()                             # kept, and right
        assert osc("/lumensynth/flat2/level", [0.3])
        host.run_frame()
        assert host.matrix("matrix1") is before                                         # a fader reaches none of it
        change()
        assert host.matrix("matrix1") == fresh(), n
        assert fresh() != before, n
        assert host.input_labels("matrix1") == routers.input_labels(
            host.graph.instances["matrix1"], host.graph.instances, host.fields.get("groups") or [])
