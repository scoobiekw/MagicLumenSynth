"""The Router family (routers.py, #73) on plain instances, without GL: which input each of a
Router's outputs shows, what it reads, what it keeps on air, its input numbering, and a Matrix's
grid.

The rule both kinds share: each output has a whole-number parameter of the same name holding the
number of the input it shows (input n is port input<n>); 0, or a number past the last input,
shows nothing. A Bus router's outputs are its buses, program and preview, and the inputs on its
buses stay on air even when nothing watches it; a Matrix's outputs are output1, output2, ..."""
import os
import sys
from pathlib import Path

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")        # graph.py imports it; nothing here makes a GL context
from lumensynth import bus_router  # noqa: E402
from lumensynth import matrix  # noqa: E402
from lumensynth import routers  # noqa: E402
from lumensynth.edits import HIDDEN  # noqa: E402
from lumensynth.graph import Instance  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.params import Values  # noqa: E402

MANIFESTS = {m: load_manifest(Path(MODULES_DIR) / m) for m in ("router", "matrix", "color", "viewer")}


def instance(iid, module, wires=None, params=None, name=None, wired_outputs=(), extra=None):
    """A graph.Instance of `module`, its growing rows grown for its wires, with no GL."""
    wires = wires or {}
    manifest = MANIFESTS[module].grown(set(wires), set(wired_outputs))
    return Instance(iid, manifest, Values(manifest, params or {}), wires=wires, name=name or iid,
                    extra=extra or {})


def sources(n):
    """Wires from src1 .. src<n> into input1 .. input<n>."""
    return {f"input{i}": (f"src{i}", "picture") for i in range(1, n + 1)}


# ------------------------------------------------------------------ the kinds
def test_of_names_each_kind_and_nothing_else():
    assert routers.of(instance("bus", "router")) is bus_router
    assert routers.of(instance("mx", "matrix")) is matrix
    assert routers.of(instance("c", "color")) is None
    assert routers.of(instance("v", "viewer")) is None


def test_the_kind_checks_agree_with_of():
    bus, mx = instance("bus", "router"), instance("mx", "matrix")
    assert bus_router.is_bus_router(bus) and not bus_router.is_bus_router(mx)
    assert matrix.is_matrix(mx) and not matrix.is_matrix(bus)


# ------------------------------------------------------------------ numbering
def test_input_n_is_port_input_n():
    assert routers.input_port(1) == "input1"
    assert routers.input_port(12) == "input12"


@pytest.mark.parametrize("module", ["router", "matrix"])
def test_the_inputs_in_use_run_to_the_highest_wired_not_counting_the_spare(module):
    assert routers.inputs_in_use(instance("r", module)) == 0
    assert routers.inputs_in_use(instance("r", module, sources(3))) == 3
    gap = {"input1": ("src1", "picture"), "input4": ("src4", "picture")}
    assert routers.inputs_in_use(instance("r", module, gap)) == 4           # 2 and 3 are choices too


def test_a_grown_port_knows_its_number_in_its_row():
    mx = instance("mx", "matrix", sources(2), wired_outputs={"output1"})
    assert [(p.id, p.number) for p in mx.manifest.inputs] == [("input1", 1), ("input2", 2), ("input3", 3)]
    assert [(p.id, p.number) for p in mx.manifest.outputs] == [("output1", 1), ("output2", 2)]
    assert instance("c", "color").manifest.inputs[0].number is None


# ------------------------------------------------------------------ selection
def test_a_bus_routers_buses_show_the_inputs_they_name():
    bus = instance("bus", "router", sources(3), {"program": 3, "preview": 1})
    assert routers.selected(bus) == {"program": "input3", "preview": "input1"}


def test_a_bus_naming_an_input_past_the_last_shows_nothing():
    bus = instance("bus", "router", sources(2), {"program": 9, "preview": 4})      # input3 is the last
    assert routers.selected(bus) == {"program": None, "preview": None}


def test_an_output_naming_input_0_shows_nothing():
    mx = instance("mx", "matrix", sources(2), {"output1": 0}, wired_outputs={"output1"})
    assert routers.selected(mx)["output1"] is None


def test_the_spare_input_can_be_selected_though_it_is_unwired():
    bus = instance("bus", "router", sources(2), {"program": 3})       # input3 is the spare
    assert routers.selected(bus)["program"] == "input3"


def test_a_matrixs_outputs_show_the_inputs_they_name():
    mx = instance("mx", "matrix", sources(3), {"output1": 2, "output2": 0, "output3": 3},
                  wired_outputs={"output1", "output2", "output3"})
    assert routers.selected(mx) == {"output1": "input2", "output2": None, "output3": "input3", "output4": None}


def test_one_input_can_feed_many_matrix_outputs():
    mx = instance("mx", "matrix", sources(2), {"output1": 1, "output2": 1}, wired_outputs={"output1", "output2"})
    assert routers.selected(mx) == {"output1": "input1", "output2": "input1", "output3": None}


def test_selection_follows_the_values_given_over_the_targets():
    bus = instance("bus", "router", sources(3), {"program": 1, "preview": 2})
    assert routers.selected(bus, {"program": 2.4, "preview": 2.6}) == {"program": "input2", "preview": "input3"}


# ------------------------------------------------------------------ what it reads
def test_a_bus_router_reads_only_the_inputs_on_its_buses():
    bus = instance("bus", "router", sources(4), {"program": 2, "preview": 4})
    assert routers.reads(bus, bus.values.targets) == {"src2", "src4"}


def test_a_matrix_reads_only_the_inputs_its_outputs_show():
    mx = instance("mx", "matrix", sources(3), {"output1": 3, "output2": 3}, wired_outputs={"output1", "output2"})
    assert routers.reads(mx, mx.values.targets) == {"src3"}


def test_a_router_showing_nothing_reads_nothing():
    mx = instance("mx", "matrix", sources(2), {"output1": 0}, wired_outputs={"output1"})
    assert routers.reads(mx, mx.values.targets) == set()


# ------------------------------------------------------------------ kept previewed
def test_a_bus_router_keeps_its_preview_input_running():
    bus = instance("bus", "router", sources(3), {"program": 1, "preview": 3})
    assert routers.kept_previewed(bus, bus.values.targets) == {"src3"}


def test_a_bus_on_an_unwired_input_keeps_nothing_on_air():
    bus = instance("bus", "router", sources(1), {"program": 2, "preview": 2})      # input2 is the spare
    assert routers.kept_previewed(bus, bus.values.targets) == set()


def test_a_matrix_keeps_nothing_on_air_by_itself():
    mx = instance("mx", "matrix", sources(2), {"output1": 1}, wired_outputs={"output1"})
    assert routers.kept_previewed(mx, mx.values.targets) == set()


# ------------------------------------------------------------------ a Matrix's grid
def grid_rig():
    """src1, src2 into mx's input1, input2; mx's output1 into Viewers A and B, output2 into C;
    output1 shows input2, output2 shows input1, and output2 and input1 are hidden."""
    mx = instance("mx", "matrix", sources(2), {"output1": 2, "output2": 1}, name="Matrix",
                  wired_outputs={"output1", "output2"}, extra={HIDDEN: ["input1", "output2"]})
    viewers = [instance(f"v{n}", "viewer", {"picture": ("mx", port)}, name=f"Viewer {n}")
               for n, port in ((1, "output1"), (2, "output1"), (3, "output2"))]
    srcs = [instance(f"src{n}", "color", name=f"Source {n}") for n in (1, 2)]
    return mx, {i.id: i for i in [*srcs, mx, *viewers]}


def test_the_grid_lists_inputs_with_what_is_wired_in():
    mx, instances = grid_rig()
    assert matrix.grid(mx, instances, {})["inputs"] == [
        {"id": "input1", "number": 1, "source": "Source 1", "wired": True, "hidden": True},
        {"id": "input2", "number": 2, "source": "Source 2", "wired": True, "hidden": False},
        {"id": "input3", "number": 3, "source": None, "wired": False, "hidden": False}]


def test_the_grid_lists_outputs_with_what_they_feed_and_show():
    mx, instances = grid_rig()
    assert matrix.grid(mx, instances, {})["outputs"] == [
        {"id": "output1", "number": 1, "feeds": ["Viewer 1", "Viewer 2"], "wired": True, "hidden": False,
         "live": 2, "pending": None, "held": None, "feedback": []},
        {"id": "output2", "number": 2, "feeds": ["Viewer 3"], "wired": True, "hidden": True,
         "live": 1, "pending": None, "held": None, "feedback": []},
        {"id": "output3", "number": 3, "feeds": [], "wired": False, "hidden": False, "live": 0, "pending": None,
         "held": None, "feedback": []}]


def test_the_grid_shows_the_crosspoints_waiting_for_the_quantize_point():
    mx, instances = grid_rig()
    outputs = matrix.grid(mx, instances, {"output1": 1.0, "output3": 2.0})["outputs"]
    assert [o["pending"] for o in outputs] == [1, None, 2]
    assert [o["live"] for o in outputs] == [2, 1, 0]


def test_the_grid_shows_the_crosspoints_held_for_take():
    mx, instances = grid_rig()
    outputs = matrix.grid(mx, instances, {}, {"output2": 3.0})["outputs"]
    assert [o["held"] for o in outputs] == [None, 3, None]
    assert [o["live"] for o in outputs] == [2, 1, 0]


def test_the_grid_counts_hidden_outputs_that_still_route():
    mx, instances = grid_rig()
    assert matrix.grid(mx, instances, {})["hidden_live"] == 1
    mx.values.targets["output2"] = 0
    assert matrix.grid(mx, instances, {})["hidden_live"] == 0


def test_hidden_points_come_from_the_patch():
    mx, _ = grid_rig()
    assert matrix.hidden(mx) == {"input1", "output2"}
    assert matrix.hidden(instance("mx2", "matrix")) == set()
