"""A parameter's Range in a patch (scoobiekw/MagicLumenSynth#284): a float's Min..Max, narrowed per
patch, which every 0..1 control covers through the parameter's curve, which clamps a value in real
units, which a modulator swings inside, and which a Group's Control shares with its parameter.

Most tests read the dial test module (test_lumensynth_params), which writes its parameters out as
its shader sees them: level is linear 0..10, gain log 0.01..100."""
import copy
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import looks  # noqa: E402
from lumensynth import midimap  # noqa: E402
from lumensynth.app import parameter  # noqa: E402
from lumensynth.fades import Fade  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.params import Values  # noqa: E402
from test_lumensynth_midi_learn import CC  # noqa: E402
from test_lumensynth_midi_learn import Controller  # noqa: E402
from test_lumensynth_params import seen  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
DIAL = {"format": 1, "instances": [{"id": "dial1", "module": "dial"}]}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, folder=None, patch=DIAL):
    h = Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], **({"folder": str(folder)} if folder else {}))
    h.load_patch(copy.deepcopy(patch))
    return h


@pytest.fixture
def host(ctx):
    with make_host(ctx) as h:
        yield h


def dial(host):
    return next(i for i in host.patch()["instances"] if i["id"] == "dial1")


def test_norm_covers_the_range_through_the_curve(host):
    assert host.apply_control_message("/lumensynth/dial1/level/range", [2, 6])
    assert host.apply_control_message("/lumensynth/dial1/gain/range", [0.1, 10])
    for norm, level, gain in [(0.0, 2.0, 0.1), (0.5, 4.0, 1.0), (1.0, 6.0, 10.0)]:
        assert host.apply_control_message("/lumensynth/dial1/level/norm", [norm])
        assert host.apply_control_message("/lumensynth/dial1/gain/norm", [norm])
        now = seen(host, 100.0 + norm)
        assert now["level"] == pytest.approx(level, rel=1e-5)
        assert now["gain"] == pytest.approx(gain, rel=1e-5)     # log stays log inside it


def test_a_value_in_real_units_clamps_to_the_range(host):
    assert host.apply_control_message("/lumensynth/dial1/level/range", [2, 6])
    assert host.apply_control_message("/lumensynth/dial1/level", [9.0])
    assert dial(host)["params"]["level"] == 6.0
    assert host.apply_control_message("/lumensynth/dial1/level", [-3.0])
    assert dial(host)["params"]["level"] == 2.0


def test_narrowing_the_range_brings_the_value_inside_it(host):
    assert host.apply_control_message("/lumensynth/dial1/level", [9.0])
    assert host.apply_control_message("/lumensynth/dial1/level/range", [2, 6])
    assert dial(host)["params"]["level"] == 6.0
    assert seen(host, 100.0)["level"] == pytest.approx(6.0)


@pytest.mark.parametrize("args", [[6, 2], [3, 3], [1], ["low", 4], [20, 30]])
def test_a_range_must_be_min_below_max_inside_the_manifests(host, args):
    assert not host.apply_control_message("/lumensynth/dial1/level/range", args)
    assert "range" not in dial(host)


def test_a_range_clamps_to_the_manifests_and_only_floats_have_one(host):
    assert host.apply_control_message("/lumensynth/dial1/level/range", [-5, 4])
    assert dial(host)["range"] == {"level": [0.0, 4.0]}
    assert not host.apply_control_message("/lumensynth/dial1/mode/range", [0, 1])


def test_reset_goes_back_to_the_manifests_range_and_writes_nothing(host):
    assert "range" not in dial(host)                    # untouched: nothing written
    assert host.apply_control_message("/lumensynth/dial1/level/range", [2, 6])
    assert host.apply_control_message("/lumensynth/dial1/level/range", [])
    assert "range" not in dial(host)
    assert host.apply_control_message("/lumensynth/dial1/level/norm", [1.0])
    assert dial(host)["params"]["level"] == 10.0
    assert host.apply_control_message("/lumensynth/dial1/level/range", [0, 10])    # the manifest's: as a reset
    assert "range" not in dial(host)


def test_a_modulator_swings_inside_the_range(host):
    assert host.apply_control_message("/lumensynth/dial1/level/range", [2, 6])
    assert host.apply_control_message("/lumensynth/dial1/level", [4.0])
    assert host.apply_control_message("/lumensynth/dial1/level/mod/shape", ["square"])
    assert host.apply_control_message("/lumensynth/dial1/level/mod/sync", [0])
    assert host.apply_control_message("/lumensynth/dial1/level/mod/depth", [1.0])
    levels = {round(seen(host, 10.0 + t / 8)["level"], 4) for t in range(16)}
    assert levels == {2.0, 6.0}                         # a full swing reaches the Range's ends, no further
    assert host.apply_control_message("/lumensynth/dial1/level/mod/depth", [0.25])
    levels = {round(seen(host, 20.0 + t / 8)["level"], 4) for t in range(16)}
    assert levels == {3.0, 5.0}                         # depth is a share of the Range
    assert host.apply_control_message("/lumensynth/dial1/level/mod/min", [0.5])
    levels = {round(seen(host, 30.0 + t / 8)["level"], 4) for t in range(16)}
    assert levels == {4.5, 5.5}                         # so is the Window: 3..5 rescaled onto its top half


def test_a_whole_parameter_rounds_its_range():
    m = load_manifest(os.path.join(MODULES_DIR, "feedback"))
    copies = m.parameter("copies")                      # whole, 1..32
    v = Values(m)
    assert v.set_range("copies", [2.4, 9.6])
    assert v.range(copies) == (2.0, 10.0)
    assert not v.set_range("copies", [3.2, 3.4])        # both round to 3: Min isn't below Max
    assert v.set("copies", [0.5], norm=True) and v.targets["copies"] == 6.0


def test_the_range_round_trips_through_the_patch_and_survives_a_live_edit(ctx):
    with make_host(ctx) as h:
        assert h.apply_control_message("/lumensynth/dial1/gain/range", [0.1, 10])
        saved = h.patch()
        assert dial(h)["range"] == {"gain": [0.1, 10.0]}
        h.apply_edits([{"op": "add_instance", "instance": {"module": "dial"}}])      # a live edit keeps it
        assert dial(h)["range"] == {"gain": [0.1, 10.0]}
    with make_host(ctx, patch=saved) as h:
        assert dial(h)["range"] == {"gain": [0.1, 10.0]}
        assert h.apply_control_message("/lumensynth/dial1/gain/norm", [1.0])
        assert dial(h)["params"]["gain"] == pytest.approx(10.0)


def test_a_patch_value_outside_its_range_loads_clamped_and_a_bad_range_is_ignored(ctx):
    patch = {"format": 1, "instances": [{"id": "dial1", "module": "dial", "params": {"level": 9, "gain": 50},
                                         "range": {"level": [2, 6], "gain": [5, 1], "nope": [0, 1]}}]}
    with make_host(ctx, patch=patch) as h:
        d = dial(h)
        assert d["params"]["level"] == 6.0 and d["params"]["gain"] == 50.0
        assert d["range"] == {"level": [2.0, 6.0]}


def test_copy_and_paste_carries_the_range(host):
    assert host.apply_control_message("/lumensynth/dial1/level/range", [2, 6])
    clip = looks.cut(host.patch(), ["dial1"])
    host.apply_edits(looks.paste_edits(host.patch(), clip)[0])
    pasted = [i for i in host.patch()["instances"] if i["id"] != "dial1"]
    assert [i["range"] for i in pasted] == [{"level": [2.0, 6.0]}]


def test_a_groups_control_shares_its_parameters_range(host):
    host.apply_edits([{"op": "group", "ids": ["dial1"]},
                      {"op": "show_on_group", "param": ["dial1", "level"], "name": "Level"}])
    assert host.apply_control_message("/lumensynth/group1/level/range", [2, 6])
    assert dial(host)["range"] == {"level": [2.0, 6.0]}
    assert host.apply_control_message("/lumensynth/group1/level/norm", [0.5])
    assert dial(host)["params"]["level"] == pytest.approx(4.0)


def test_feedback_and_midi_follow_the_range(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        assert h.apply_control_message("/lumensynth/dial1/level/range", [2, 6])
        assert h.apply_control_message("/lumensynth/dial1/level", [5.0])
        sent = dict(h.controls())
        assert sent["/lumensynth/dial1/level/norm"] == [pytest.approx(0.75)]
        knob = Controller(h)
        h.midi_map.learn("/lumensynth/dial1/level")
        knob.send(CC, 7, 30)
        knob.send(CC, 7, 127)
        assert dial(h)["params"]["level"] == pytest.approx(6.0)
        knob.send(CC, 7, 0)
        assert dial(h)["params"]["level"] == pytest.approx(2.0)
        mapping = h.midi_map.mappings()[0]
        reading = h.control_readings([mapping["target"]])[mapping["target"]]
        assert midimap._state(mapping, reading) == 0


def test_the_page_sees_the_range_and_the_manifests(host):
    assert host.apply_control_message("/lumensynth/dial1/gain/range", [0.1, 10])
    assert host.apply_control_message("/lumensynth/dial1/gain", [1.0])
    inst = host.graph.instances["dial1"]
    p = inst.manifest.parameter("gain")
    shown = parameter(p, inst.values.targets["gain"], inst.values)
    assert shown["range"] == [0.1, 10.0] and shown["full_range"] == [0.01, 100.0]
    assert shown["norm"] == pytest.approx(0.5)
    assert parameter(p, 1.0)["range"] == [0.01, 100.0]          # without Values: the manifest's


def test_setting_the_range_stops_an_auto_inside_it(host):
    inst = host.graph.instances["dial1"]
    p = inst.manifest.parameter("level")
    host.fades._running[(id(inst.values), "level")] = Fade(inst.values, "level", 0.0, 10.0, 0.0, 4.0)
    assert host.apply_control_message("/lumensynth/dial1/level/range", [2, 6])
    assert (id(inst.values), "level") not in host.fades._running
    assert 2.0 <= inst.values.targets[p.id] <= 6.0


def test_halve_and_double_stop_at_the_ranges_ends(host):
    assert host.apply_control_message("/lumensynth/dial1/speed/range", [5, 30])     # a rate: -50..50
    assert dial(host)["params"]["speed"] == 10.0
    assert host.apply_control_message("/lumensynth/dial1/speed/double", [])
    assert dial(host)["params"]["speed"] == 20.0
    assert host.apply_control_message("/lumensynth/dial1/speed/double", [])
    assert dial(host)["params"]["speed"] == 30.0                    # not 40: the Range's Max
    for _ in range(4):
        assert host.apply_control_message("/lumensynth/dial1/speed/halve", [])
    assert dial(host)["params"]["speed"] == 5.0                     # not 1.875: the Range's Min
