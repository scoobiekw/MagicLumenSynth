"""The Matrix router through the headless Host (MagicLumenSynth, #86): a growing row of picture
inputs and a growing row of picture outputs, each output showing one input or none. Each output
is a whole-number parameter, output<n>, holding its input's number (0: nothing), and changes wait
for the Matrix's quantize point as a Bus router's cuts do.

Time is the Host's own (set_time): the master clock runs on tap tempo's default 120 BPM, so beat
b falls at b / 2 seconds. Inputs are the flat test module, input n a grey n / 8; outputs are
wired into Viewers (view<n>), so reading output n says which input it shows."""
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host, node_graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_app import App, instance, needs_gl  # noqa: E402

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
    assert grid["inputs"][:2] == [{"id": "input1", "number": 1, "source": "Flat 1", "wired": True, "hidden": False},
                                  {"id": "input2", "number": 2, "source": "Flat 2", "wired": True, "hidden": False}]
    assert grid["inputs"][3] == {"id": "input4", "number": 4, "source": None, "wired": False, "hidden": False}
    assert grid["outputs"][1] == {"id": "output2", "number": 2, "feeds": ["View 2"], "wired": True,
                                  "hidden": False, "live": 2, "pending": 3}
    assert grid["outputs"][3] == {"id": "output4", "number": 4, "feeds": [], "wired": False,
                                  "hidden": False, "live": 0, "pending": None}
    shown(host, 2.05)
    assert host.matrix("matrix1")["outputs"][1]["pending"] is None


def test_an_output_feeding_several_instances_names_them_all(host):
    host.add_instance({"id": "view9", "module": "viewer", "name": "Projector"})
    host.add_wire(("matrix1", "output1"), ("view9", "picture"))
    assert host.matrix("matrix1")["outputs"][0]["feeds"] == ["View 1", "Projector"]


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


def test_the_grid_counts_hidden_outputs_that_are_live(host):
    view(host, "output2")
    view(host, "output4")                                          # the spare: shows nothing
    assert host.matrix("matrix1")["hidden_live"] == 1
    host.apply_control_message("/lumensynth/matrix1/quantize", ["immediate"])
    cut(host, 2, 0)
    shown(host)
    assert host.matrix("matrix1")["hidden_live"] == 0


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

# --- The grid in the Parameters pane (#87): what the page reads and what its clicks send.
# Last in the file: starting the app leaves this module's GL context not current.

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
    finally:
        a.close()

