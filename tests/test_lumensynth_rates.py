"""Rate parameters (scoobiekw/MagicLumenSynth#279): slower than one turn a bar, values between whole
numbers, and the ×2 and ÷2 buttons.

A rate (a manifest "rate": true, a speed per second, or "per_bar", per bar of the master clock)
takes any value in its range, typed into the page's text box or sent over OSC. Its row's ÷2 and
×2 buttons send /lumensynth/<instance>/<rate>/halve and /double: each press halves or doubles the
rate as it is set, as a live change like any other, and stops at the range's ends. MIDI learns
them as it learns a Trigger.

Geometry's input is the swatch test module with a 2x2 white marker in the top-left corner of an
8x8 frame (test_lumensynth_geometry). The master clock runs at 120 BPM in 4/4: a bar is 2 s."""
import os
import re
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from test_lumensynth_geometry import marker  # noqa: E402
from test_lumensynth_geometry import patch  # noqa: E402
from test_lumensynth_midi_learn import NOTE_ON  # noqa: E402
from test_lumensynth_midi_learn import Controller  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.app import parameter  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.params import Values  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
N = 8
SPIN = "/lumensynth/geometry1/spin"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as h:
        h.load_patch({**patch(), "instances": [*patch()["instances"], {"id": "pattern1", "module": "pattern"}]})
        yield h


def value(host, iid, pid):
    """A parameter's value as set (where it glides to)."""
    return next(i for i in host.patch()["instances"] if i["id"] == iid)["params"][pid]


# --- Values between whole numbers, and slower than one turn a bar

@pytest.mark.parametrize("spin", [0.25, 1.5, -0.125, 0.01])
def test_spin_takes_a_value_between_whole_numbers_over_osc(host, spin):
    assert host.apply_control_message(SPIN, [spin])
    assert value(host, "geometry1", "spin") == pytest.approx(spin)


def test_a_quarter_turn_a_bar_has_turned_a_quarter_after_one_bar(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch(spin=0.25))
        host.set_time(1.0)                                      # half a bar: an eighth of a turn
        host.run_frame()
        assert marker(host.read_output("geometry1")) != [(0, 6)]
        host.set_time(2.0)                                      # a bar: a quarter turn clockwise
        host.run_frame()
        assert marker(host.read_output("geometry1")) == [(0, 6)]


def test_a_modulated_rate_swings_between_whole_numbers(host):
    host.apply_control_message(SPIN, [0.25])
    host.apply_control_message(SPIN + "/mod/shape", ["sine"])
    host.apply_control_message(SPIN + "/mod/depth", [0.01])
    inst = host.graph.instances["geometry1"]
    p = inst.manifest.parameter("spin")
    seen = set()
    for i in range(1, 9):
        host.set_time(i * 0.07)                                 # not on a half beat: a sine's 0
        host.run_frame()
        seen.add(round(inst.values.modulated(p), 4))
    assert len(seen) > 2 and all(abs(v - round(v)) > 1e-3 for v in seen)   # never snapped to a whole


# --- ×2 and ÷2

def test_halve_and_double_can_be_pressed_again_and_again(host):
    host.apply_control_message(SPIN, [1])
    for want in (0.5, 0.25, 0.125):
        assert host.apply_control_message(SPIN + "/halve", [])
        assert value(host, "geometry1", "spin") == pytest.approx(want)
    for want in (0.25, 0.5, 1, 2):
        assert host.apply_control_message(SPIN + "/double", [])
        assert value(host, "geometry1", "spin") == pytest.approx(want)


def test_double_stops_at_the_ends_of_the_range(host):
    host.apply_control_message(SPIN, [3])
    host.apply_control_message(SPIN + "/double", [])
    assert value(host, "geometry1", "spin") == 4                # -4..4: the end, not 6
    host.apply_control_message(SPIN + "/double", [])
    assert value(host, "geometry1", "spin") == 4
    host.apply_control_message(SPIN, [-3])
    host.apply_control_message(SPIN + "/double", [1])           # a button's press: its argument is ignored
    assert value(host, "geometry1", "spin") == -4
    host.apply_control_message(SPIN + "/halve", [])
    assert value(host, "geometry1", "spin") == -2               # and back down from the end


def test_halving_again_and_again_never_crosses_0_or_leaves_the_range():
    m = load_manifest(os.path.join(MODULES_DIR, "geometry"))
    values = Values(m)
    spin = m.parameter("spin")
    lo, hi = spin.range
    values.set("spin", [hi])
    for _ in range(40):
        assert values.scale("spin", 0.5)
    assert 0 < values.targets["spin"] < 1e-9                    # halving never crosses 0 or leaves the range
    assert values.scale("spin", 2) and lo <= values.targets["spin"] <= hi


def test_every_rate_has_halve_and_double_and_other_parameters_dont(host):
    for iid in ("geometry1", "pattern1"):
        inst = host.graph.instances[iid]
        for p in inst.manifest.parameters:
            addr = f"/lumensynth/{iid}/{p.id}"
            for suffix in ("halve", "double"):
                assert (host.resolve(f"{addr}/{suffix}") is not None) == bool(p.rate), (addr, suffix)
    assert not host.apply_control_message("/lumensynth/geometry1/scale/double", [])


def test_a_per_second_rate_doubles_too(host):
    host.apply_control_message("/lumensynth/pattern1/spin", [7.5])        # deg/s, -90..90
    host.apply_control_message("/lumensynth/pattern1/spin/double", [])
    assert value(host, "pattern1", "spin") == pytest.approx(15)
    host.apply_control_message("/lumensynth/pattern1/spin/halve", [])
    host.apply_control_message("/lumensynth/pattern1/spin/halve", [])
    assert value(host, "pattern1", "spin") == pytest.approx(3.75)


def test_doubling_a_spin_never_jumps_the_angle(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch(spin=0.5))
        host.set_time(1.0)
        host.run_frame()
        before = host.read_output("geometry1")
        assert host.apply_control_message(SPIN + "/double", [])
        assert value(host, "geometry1", "spin") == 1
        host.run_frame()                                        # same instant: same angle
        assert np.allclose(host.read_output("geometry1"), before)


def test_a_learned_note_halves_and_doubles(host):
    pads = Controller(host)
    host.apply_control_message(SPIN, [1])
    host.midi_map.learn(SPIN + "/halve")
    pads.send(NOTE_ON | 9, 36, 100)                     # binds it
    assert value(host, "geometry1", "spin") == 1
    pads.send(NOTE_ON | 9, 36, 100)
    pads.send(NOTE_ON | 9, 36, 100)
    assert value(host, "geometry1", "spin") == pytest.approx(0.25)
    host.midi_map.learn(SPIN + "/double")
    pads.send(NOTE_ON | 9, 37, 100)
    pads.send(NOTE_ON | 9, 37, 100)
    assert value(host, "geometry1", "spin") == pytest.approx(0.5)
    assert {m["target"] for m in host.midi_map.mappings()} == {SPIN + "/halve", SPIN + "/double"}


def test_a_cc_button_halves_on_press_not_release(host):
    pads = Controller(host)
    host.apply_control_message(SPIN, [2])
    host.midi_map.learn(SPIN + "/halve")
    pads.send(0xB0, 20, 127)                            # binds it
    pads.send(0xB0, 20, 0)                              # the release
    assert value(host, "geometry1", "spin") == 2
    pads.send(0xB0, 20, 127)
    pads.send(0xB0, 20, 0)
    assert value(host, "geometry1", "spin") == 1


def test_a_groups_control_on_a_rate_halves_and_doubles_at_the_groups_address_and_learns_midi(host):
    host.apply_edits([{"op": "group", "ids": ["geometry1"]},
                      {"op": "show_on_group", "param": ["geometry1", "spin"], "name": "Spin"}])
    host.apply_control_message(SPIN, [1])
    assert host.apply_control_message("/lumensynth/group1/spin/halve", [])
    assert value(host, "geometry1", "spin") == pytest.approx(0.5)
    pads = Controller(host)
    host.midi_map.learn("/lumensynth/group1/spin/double")
    pads.send(NOTE_ON | 9, 40, 100)                     # binds it
    pads.send(NOTE_ON | 9, 40, 100)
    assert value(host, "geometry1", "spin") == pytest.approx(1)


def test_the_buttons_are_listed_with_the_triggers(host):
    listed = {t["address"] for t in host.triggers()}
    assert {SPIN + "/halve", SPIN + "/double", "/lumensynth/pattern1/flow/double"} <= listed
    assert "/lumensynth/geometry1/scale/double" not in listed


# --- The page

def page():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        return f.read()


def control_fn():
    text = page()
    start = text.index("function control(inst, p) {")
    return text[start:text.index("\n}\n", start)]


def test_a_floats_text_box_steps_by_a_fraction_of_its_range_not_by_1():
    # step "any" lets a box take a typed decimal, but its arrows and wheel step by 1: from 0 they
    # only reach whole numbers. The box steps by boxStep(p) instead: 1 only for a whole float.
    fn = control_fn()
    assert 'step: "any"' not in fn and "step: boxStep(p)" in fn
    text = page()
    helper = text[text.index("function boxStep(p) {"):]
    helper = helper[:helper.index("\n}\n")]
    assert "p.whole" in helper and "p.range" in helper


def test_rate_rows_have_halve_and_double_buttons_learnable_on_midi():
    fn = control_fn()
    assert "p.rate" in fn
    assert re.search(r'addr \+ "/halve"', fn) and re.search(r'addr \+ "/double"', fn)
    assert "÷2" in fn and "×2" in fn
    assert re.search(r'midiLearn\(addr \+ "/\$\{', fn) or (
        'midiLearn(addr + "/halve"' in fn and 'midiLearn(addr + "/double"' in fn)


def test_a_per_bar_rate_below_1_also_reads_as_bars_a_turn():
    fn = control_fn()
    assert "p.per_bar" in fn and "slowRate(" in fn
    text = page()
    assert "function slowRate(" in text


def test_the_page_is_told_which_rates_run_per_bar(host):
    inst = host.graph.instances["geometry1"]
    spin = parameter(inst.manifest.parameter("spin"), 0.25)
    assert spin["rate"] and spin["per_bar"]
    assert not parameter(host.graph.instances["pattern1"].manifest.parameter("spin"), 1)["per_bar"]
