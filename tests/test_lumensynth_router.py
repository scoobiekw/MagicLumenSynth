"""The Router through the headless Host (MagicLumenSynth, #68): a module that puts one of its
picture inputs on its Program bus and one on its Preview bus. Take swaps them and setting the
program input cuts straight to Program, both at the Router's Quantize point on the master clock.
Its inputs grow to keep one spare.

Time is the Host's own (set_time), so nothing here sleeps. The master clock runs on tap tempo's
default 120 BPM: beat b falls at b / 2 seconds.

The inputs are the flat test module: a uniform grey picture whose level names it (input n is
grey n / 8), so reading a bus says which input it shows."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def rig(inputs=3, router_params=None):
    """A patch: flat1 .. flat<inputs> (grey n / 8) into router1's inputs 1 .. <inputs>."""
    flats = [{"id": f"flat{n}", "module": "flat", "params": {"level": n / 8}} for n in range(1, inputs + 1)]
    return {"format": 1,
            "instances": [{"id": "router1", "module": "router", "params": router_params or {}}, *flats],
            "wires": [{"from": [f"flat{n}", "picture"], "to": ["router1", f"input{n}"]}
                      for n in range(1, inputs + 1)]}


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(rig())
        yield h


def buses(host, beat=None):
    """Run a frame (at `beat`, if given): which input each bus shows, by its grey (0: none,
    transparent black)."""
    if beat is not None:
        host.set_time(beat / 2)
    host.run_frame()
    out = {}
    for bus in ("program", "preview"):
        r, g, b, a = host.read_output("router1", bus)[0, 0].tolist()
        out[bus] = round(r * 8) if a else 0
        if not a:
            assert (r, g, b) == (0, 0, 0)
    return out


def test_program_and_preview_show_the_selected_inputs_pictures(host):
    assert buses(host) == {"program": 1, "preview": 2}        # the defaults
    assert host.apply_control_message("/lumensynth/router1/preview", [3])
    assert buses(host) == {"program": 1, "preview": 3}        # Preview lines up at once


def test_take_swaps_program_and_preview_on_the_next_beat_by_default(host):
    buses(host, 1.25)
    assert host.apply_control_message("/lumensynth/router1/take", [])
    assert buses(host, 1.5) == {"program": 1, "preview": 2}   # waiting for beat 2
    assert buses(host, 1.95) == {"program": 1, "preview": 2}
    assert buses(host, 2.05) == {"program": 2, "preview": 1}  # the old Program stays ready on Preview
    assert buses(host, 3.05) == {"program": 2, "preview": 1}  # once


def test_a_second_take_while_one_waits_cancels_it_rather_than_cutting_back(host):
    # scoobiekw/MagicLumenSynth#395: a press that seemed to do nothing, pressed again, used to land
    # both Takes, one bar apart, so the picture cut back by itself
    assert host.apply_control_message("/lumensynth/router1/quantize", ["next_bar"])
    buses(host, 1.25)
    host.apply_control_message("/lumensynth/router1/take", [])
    host.apply_control_message("/lumensynth/router1/take", [])     # pressed again before the bar
    assert buses(host, 4.1) == {"program": 1, "preview": 2}        # nothing lands
    assert buses(host, 8.1) == {"program": 1, "preview": 2}
    host.apply_control_message("/lumensynth/router1/take", [])     # a fresh press waits as before
    assert buses(host, 12.1) == {"program": 2, "preview": 1}


def test_feedback_says_a_take_is_waiting_until_it_lands(host):
    pending = "/lumensynth/router1/take/pending"
    buses(host, 1.25)
    assert dict(host.controls())[pending] == [0]
    host.apply_control_message("/lumensynth/router1/take", [])
    assert dict(host.controls())[pending] == [1]                   # armed: a controller's Take can blink
    buses(host, 1.5)
    assert dict(host.controls())[pending] == [1]
    buses(host, 2.05)
    assert dict(host.controls())[pending] == [0]                   # landed
    host.apply_control_message("/lumensynth/router1/take", [])
    host.apply_control_message("/lumensynth/router1/take", [])     # pressed again: called off at once
    assert dict(host.controls())[pending] == [0]
    assert host.pending("router1") == []


def test_setting_the_program_input_cuts_straight_to_program_at_the_quantize_point(host):
    buses(host, 1.25)
    assert host.apply_control_message("/lumensynth/router1/program", [3])
    assert buses(host, 1.95) == {"program": 1, "preview": 2}
    assert buses(host, 2.05) == {"program": 3, "preview": 2}  # Preview untouched


def test_quantize_next_bar_holds_a_take_until_the_bar_starts(host):
    assert host.apply_control_message("/lumensynth/router1/quantize", ["next_bar"])
    buses(host, 1.25)                                         # 4 beats to the bar: the next starts at beat 4
    host.apply_control_message("/lumensynth/router1/take", [])
    assert buses(host, 3.9) == {"program": 1, "preview": 2}
    assert buses(host, 4.1) == {"program": 2, "preview": 1}


def test_quantize_immediate_cuts_on_the_next_frame(host):
    assert host.apply_control_message("/lumensynth/router1/quantize", ["immediate"])
    buses(host, 1.25)
    host.apply_control_message("/lumensynth/router1/program", [3])
    assert buses(host, 1.3) == {"program": 3, "preview": 2}


def test_a_take_and_a_cut_waiting_for_the_same_beat_land_in_the_order_they_came(host):
    buses(host, 1.25)
    host.apply_control_message("/lumensynth/router1/take", [])      # program 2, preview 1
    host.apply_control_message("/lumensynth/router1/program", [3])  # then cut 3 to Program
    assert buses(host, 2.05) == {"program": 3, "preview": 1}


def test_the_router_takes_its_settings_over_osc_and_reports_them_back(host):
    buses(host, 1.25)
    host.apply_control_message("/lumensynth/router1/program", [3])
    assert ("/lumensynth/router1/program", [1.0]) in host.controls()  # not on air until the beat
    buses(host, 2.05)
    controls = dict(host.controls())
    assert controls["/lumensynth/router1/program"] == [3.0]
    assert controls["/lumensynth/router1/quantize"] == ["next_beat"]
    assert host.patch()["instances"][0]["params"]["program"] == 3


def test_selecting_an_empty_input_outputs_transparent_black(host):
    host.apply_control_message("/lumensynth/router1/preview", [4])       # the spare
    assert buses(host)["preview"] == 0
    host.apply_control_message("/lumensynth/router1/preview", [9])       # past the last input
    assert buses(host)["preview"] == 0
    assert not host.read_output("router1", "preview").any()


def test_a_router_always_keeps_one_spare_input(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(rig(inputs=0))
        host.add_instance({"id": "flat1", "module": "flat"})
        assert host.inputs("router1") == ["input1"]
        host.add_wire(("flat1", "picture"), ("router1", "input1"))          # wiring the spare adds one
        assert host.inputs("router1") == ["input1", "input2"]
        assert host.apply_control_message("/lumensynth/wire/add", ["flat1", "picture", "router1", "input2"])
        assert host.inputs("router1") == ["input1", "input2", "input3"]
        host.remove_wire(("router1", "input1"))                             # not the last: a gap stays
        assert host.inputs("router1") == ["input1", "input2", "input3"]
        host.remove_wire(("router1", "input2"))                             # the last: back to one spare
        assert host.inputs("router1") == ["input1"]


def test_a_take_waiting_for_its_beat_survives_wiring_the_spare(host):
    buses(host, 1.25)
    host.apply_control_message("/lumensynth/router1/take", [])
    host.add_instance({"id": "flat4", "module": "flat", "params": {"level": 0.5}})
    host.add_wire(("flat4", "picture"), ("router1", "input4"))
    assert buses(host, 2.05) == {"program": 2, "preview": 1}


def test_a_router_switches_pictures_and_shows_any_other_kind_as_its_picture(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch({"format": 1, "instances": [
            {"id": "router1", "module": "router"},
            {"id": "beam", "module": "phase_source", "params": {"freq_x": 1.0}},
            {"id": "probe1", "module": "probe"}],
            "wires": [{"from": ["beam", "phase"], "to": ["router1", "input1"]},
                      {"from": ["beam", "phase"], "to": ["probe1", "source"]}]})
        host.run_frame()
        assert host.read_output("router1", "program") == pytest.approx(host.read_output("probe1", "picture"))


def test_a_saved_patch_reopens_with_the_same_inputs_and_buses(ctx, host):
    host.remove_wire(("router1", "input2"))                     # inputs 1, 3 wired; 2 empty; 4 spare
    host.apply_control_message("/lumensynth/router1/preview", [3])
    saved = host.patch()
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.load_patch(saved)
        assert again.inputs("router1") == ["input1", "input2", "input3", "input4"]
        assert buses(again) == {"program": 1, "preview": 3}


def test_a_modulated_whole_parameter_stays_whole(host):
    inst = host.graph.instances["router1"]
    p = inst.manifest.parameter("program")
    assert p.whole and inst.values.modulatable(p)
    assert host.apply_control_message("/lumensynth/router1/program/mod/shape", ["triangle"])
    assert host.apply_control_message("/lumensynth/router1/program/mod/depth", [0.7])
    for t in range(40):
        host.set_time(t * 0.037)
        host.run_frame()
        v = inst.values.modulated(p)
        assert v == round(v)
