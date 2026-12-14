"""Growing outputs and per-port parameters (#85), through the headless Host.

A module's output can grow, as a Bus router's input does: a row of picture outputs <id>1,
<id>2, ... that always keeps one spare. A parameter declared "per_port" on that row repeats for
each port, named after it, and reaches OSC, feedback, MIDI learn, modulators, Presets and patch
saving as any parameter does.

The test module `fan` has one growing output row, out1, out2, ..., and a per-port parameter
`level`: out<n> is an opaque grey level<n> / 8. Viewers are the destinations its outputs are
wired into (a Viewer has a picture input and no pass)."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def rig(wired=(1, 2), params=None):
    """fan1 with the outputs `wired` each wired into a Viewer of its own (view<n>)."""
    views = [{"id": f"view{n}", "module": "viewer"} for n in wired]
    return {"format": 3,
            "instances": [{"id": "fan1", "module": "fan", "params": params or {}}, *views],
            "wires": [{"from": ["fan1", f"out{n}"], "to": [f"view{n}", "picture"]} for n in wired]}


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(rig(params={"level1": 3, "level2": 5}))
        yield h


def grey(host, port):
    """Run a frame and read one of fan1's outputs: its grey x 8 (out<n> shows level<n> / 8)."""
    host.run_frame()
    r, g, b, a = host.read_output("fan1", port)[0, 0].tolist()
    assert a == 1.0
    return round(r * 8)


def outputs(host):
    """fan1's output ports as the node graph shows them."""
    box = next(b for b in node_graph.describe(host)["instances"] if b["id"] == "fan1")
    return [p["id"] for p in box["outputs"]]


def test_each_output_shows_its_own_per_port_parameter(host):
    assert grey(host, "out1") == 3
    assert grey(host, "out2") == 5
    assert grey(host, "out3") == 0                              # the spare, at its default


def test_the_output_row_keeps_one_spare_as_outputs_are_wired_and_unwired(host):
    assert outputs(host) == ["out1", "out2", "out3"]
    host.add_instance({"id": "view3", "module": "viewer"})
    host.add_wire(("fan1", "out3"), ("view3", "picture"))
    assert outputs(host) == ["out1", "out2", "out3", "out4"]
    host.remove_wire(("view3", "picture"))
    host.remove_wire(("view2", "picture"))
    assert outputs(host) == ["out1", "out2"]


def test_each_port_has_its_own_osc_address_and_reports_back(host):
    assert host.apply_control_message("/lumensynth/fan1/level2", [7])
    assert grey(host, "out2") == 7
    controls = dict(host.controls())
    assert controls["/lumensynth/fan1/level1"] == [3.0]
    assert controls["/lumensynth/fan1/level2"] == [7.0]
    assert "/lumensynth/fan1/level3" in controls                # the spare has one too
    assert "/lumensynth/fan1/level" not in controls             # the declaration isn't a parameter


def test_a_quantized_per_port_parameter_waits_for_its_point(host):
    assert host.apply_control_message("/lumensynth/fan1/quantize", ["next_beat"])
    host.set_time(0.6)                                          # beat 1.2 at 120 BPM
    grey(host, "out1")
    host.apply_control_message("/lumensynth/fan1/level1", [6])
    host.set_time(0.9)
    assert grey(host, "out1") == 3
    host.set_time(1.05)                                         # past beat 2
    assert grey(host, "out1") == 6


def test_a_value_waiting_for_its_point_survives_wiring_the_spare(host):
    assert host.apply_control_message("/lumensynth/fan1/quantize", ["next_beat"])
    host.set_time(0.6)
    grey(host, "out1")
    host.apply_control_message("/lumensynth/fan1/level3", [4])  # the spare, queued
    host.add_instance({"id": "view3", "module": "viewer"})
    host.add_wire(("fan1", "out3"), ("view3", "picture"))
    host.set_time(1.05)
    assert grey(host, "out3") == 4
    assert grey(host, "out1") == 3                              # the others kept their values


def test_a_modulated_per_port_parameter_stays_whole(host):
    assert host.apply_control_message("/lumensynth/fan1/level1/mod/shape", ["sine"])
    assert host.apply_control_message("/lumensynth/fan1/level1/mod/depth", [0.13])
    for t in (0.1, 0.37, 0.61, 0.9):
        host.set_time(t)
        host.run_frame()
        v = host.read_output("fan1", "out1")[0, 0, 0] * 8
        assert abs(v - round(v)) < 1e-4


def test_a_saved_patch_reopens_with_the_same_outputs_and_values(host, ctx):
    host.apply_control_message("/lumensynth/fan1/level3", [2])
    host.run_frame()                                            # it lands (quantize: immediate)
    saved = host.patch()
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.load_patch(saved)
        assert outputs(again) == ["out1", "out2", "out3"]
        assert [grey(again, f"out{n}") for n in (1, 2, 3)] == [3, 5, 2]


def test_a_preset_keeps_and_recalls_the_per_port_values(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=tmp_path) as host:
        host.load_patch(rig(params={"level1": 3, "level2": 5}))
        host.save_preset("fan1", "Pair")
        host.apply_control_message("/lumensynth/fan1/level1", [1])
        assert grey(host, "out1") == 1
        host.recall_preset("fan1", "Pair")
        assert grey(host, "out1") == 3


def test_midi_learn_reaches_a_per_port_parameter(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=tmp_path) as host:
        host.load_patch(rig())
        assert host.resolve("/lumensynth/fan1/level2/norm") is not None   # what a learned CC sets


def test_a_growing_output_must_be_a_picture_and_a_per_port_parameter_names_a_growing_output(tmp_path):
    def module(outputs, parameters):
        d = tmp_path / f"m{len(list(tmp_path.iterdir()))}"
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps({
            "id": "m", "version": "1.0.0", "outputs": outputs, "parameters": parameters,
            "passes": [{"fragment": "m.frag"}]}))
        (d / "m.frag").write_text("layout(location = 0) out vec4 o; void main() { o = vec4(0.0); }")
        return d

    with pytest.raises(ManifestError, match="grows"):
        load_manifest(module([{"id": "out", "kind": "phase", "grows": True}], []))
    with pytest.raises(ManifestError, match="per_port"):
        load_manifest(module([{"id": "out", "kind": "picture"}],
                             [{"id": "level", "type": "float", "range": [0, 1], "default": 0, "per_port": "out"}]))
    with pytest.raises(ManifestError, match="only output"):
        load_manifest(module([{"id": "out", "kind": "picture", "grows": True}, {"id": "x", "kind": "picture"}], []))
    load_manifest(module([{"id": "out", "kind": "picture", "grows": True}],
                         [{"id": "level", "type": "float", "range": [0, 1], "default": 0, "per_port": "out"}]))


def test_a_look_keeps_the_per_port_values(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as host:
        patch = rig(wired=(), params={"level1": 6})
        patch["instances"].append({"id": "router1", "module": "router"})
        patch["wires"].append({"from": ["fan1", "out1"], "to": ["router1", "input1"]})
        host.load_patch(patch)
        host.save_look("router1", 1, "Fan")
        host.load_look("router1", 2, "Fan")
        fans = [i for i in host.patch()["instances"] if i["module"] == "fan" and i["id"] != "fan1"]
        assert fans and fans[0]["params"]["level1"] == 6
