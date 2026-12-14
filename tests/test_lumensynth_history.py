"""Module history (scoobiekw/MagicLumenSynth#272): a manifest's "history" keeps past frames of one
of the module's inputs or of its own main output, which its shader reads as history_<id>(age),
under the GPU memory budget File > Settings sets.

The manifest seam is checked without GL; the rest through the headless Host, with two test
modules: echo (a one-frame history of its own output, drawn back plus `add`: it counts frames)
and delay_test (a history of its input as long as its `length` parameter, read `age` frames ago).
Its input is an accumulate wired into itself, which counts frames: on frame n it holds n."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import history  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.manifest import HISTORY_PRECISION as PRECISION  # noqa: E402,E501
from lumensynth.manifest import MODULES_DIR  # noqa: E402,E501
from lumensynth.manifest import ManifestError  # noqa: E402,E501
from lumensynth.manifest import load_manifest  # noqa: E402,E501
from lumensynth.prelude import KINDS  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 16, 12
FRAME_16F = W * H * 8               # bytes a frame at 16-bit float, RGBA
# A history of n frames holds n + 1: this frame's too (an input's, written before the pass), or a
# spare its output is written into, so a pass run again in the same frame reads what it read first.
GB = 1024 ** 3


# --- the manifest ---

def manifest(tmp_path, hist, inputs=(("source", "picture"),), params=()):
    raw = {"id": "m", "version": "1.0.0", "inputs": [{"id": i, "kind": k} for i, k in inputs],
           "outputs": [{"id": "out", "kind": "picture"}],
           "parameters": [{"id": "length", "type": "float", "range": [1, 100], "default": 10}, *params],
           "history": hist, "passes": [{"fragment": "m.frag"}]}
    (tmp_path / "manifest.json").write_text(json.dumps(raw))
    (tmp_path / "m.frag").write_text("void main() {}")
    return load_manifest(tmp_path)


def test_a_manifest_keeps_a_fixed_history_of_its_output(tmp_path):
    m = manifest(tmp_path, [{"id": "last", "of": "output", "frames": 1}])
    assert m.history == (history.History("last", "output", 1, 1),)


def test_a_history_of_an_input_can_follow_a_parameter_up_to_its_max(tmp_path):
    m = manifest(tmp_path, [{"id": "past", "of": "source", "frames": "length", "max_frames": 600}])
    assert m.history == (history.History("past", "source", "length", 600),)


def test_a_module_with_history_gets_the_hosts_precision_choice_16_bit_float_by_default(tmp_path):
    m = manifest(tmp_path, [{"id": "last", "of": "output", "frames": 1}])
    p = m.parameter(PRECISION.id)
    assert p is PRECISION
    assert p.type == "choice" and p.default == history.FLOAT16
    assert set(p.choices) == {history.FLOAT16, history.SRGB8, history.FLOAT16_HALF, history.SRGB8_HALF}


def test_a_module_without_history_has_no_precision_choice(tmp_path):
    raw = {"id": "m", "version": "1.0.0", "outputs": [{"id": "out", "kind": "picture"}],
           "passes": [{"fragment": "m.frag"}]}
    (tmp_path / "manifest.json").write_text(json.dumps(raw))
    (tmp_path / "m.frag").write_text("void main() {}")
    m = load_manifest(tmp_path)
    assert m.history == () and m.parameter(PRECISION.id) is None


@pytest.mark.parametrize("hist", [
    {"id": "Bad", "of": "output", "frames": 1},                 # not an id
    {"id": "last", "of": "nothing", "frames": 1},               # no such input
    {"id": "last", "of": "output", "frames": 0},                # not a frame
    {"id": "last", "of": "output", "frames": 1.5},              # not whole
    {"id": "last", "of": "output", "frames": True},
    {"id": "last", "of": "output", "frames": 20, "max_frames": 10},   # over its max
    {"id": "last", "of": "output", "frames": "length"},         # a parameter needs a max
    {"id": "last", "of": "output", "frames": "nope", "max_frames": 10},   # no such parameter
    {"id": "last", "of": "output", "frames": "mode", "max_frames": 10},   # not a float
    {"id": "last", "of": "output", "frames": 1, "max_frames": history.MAX_FRAMES + 1},
    {"id": "last", "of": "output"},                             # no frames
    {"id": "precision", "of": "output", "frames": 1},           # history_precision is the host's
])
def test_a_bad_history_is_refused_at_load(tmp_path, hist):
    with pytest.raises(ManifestError):
        manifest(tmp_path, [hist], params=[{"id": "mode", "type": "choice", "choices": ["a"], "default": "a"}])


def test_a_history_of_the_output_can_name_another_output_port(tmp_path):
    raw = {"id": "m", "version": "1.0.0", "outputs": [{"id": "out", "kind": "picture"}, {"id": "loop", "kind": "picture"}],
           "history": [{"id": "kept", "of": "output", "port": "loop", "frames": 1}], "passes": [{"fragment": "m.frag"}]}
    (tmp_path / "manifest.json").write_text(json.dumps(raw))
    (tmp_path / "m.frag").write_text("void main() {}")
    assert load_manifest(tmp_path).history == (history.History("kept", "output", 1, 1, "loop"),)


@pytest.mark.parametrize("hist", [
    {"id": "kept", "of": "output", "port": "nothing", "frames": 1},     # no such output
    {"id": "kept", "of": "source", "port": "out", "frames": 1},         # a port is an output's
])
def test_a_history_names_an_output_port_it_has(tmp_path, hist):
    with pytest.raises(ManifestError):
        manifest(tmp_path, [hist])


def test_history_ids_are_unique(tmp_path):
    with pytest.raises(ManifestError):
        manifest(tmp_path, [{"id": "a", "of": "output", "frames": 1}, {"id": "a", "of": "source", "frames": 2}])


def test_a_parameter_cant_take_a_name_the_history_declares(tmp_path):
    with pytest.raises(ManifestError):
        manifest(tmp_path, [{"id": "last", "of": "output", "frames": 1}],
                 params=[{"id": "history_last_count", "type": "float", "range": [0, 1], "default": 0}])


def test_a_module_with_no_outputs_keeps_no_history(tmp_path):
    raw = {"id": "m", "version": "1.0.0", "inputs": [{"id": "source", "kind": "picture"}],
           "history": [{"id": "past", "of": "source", "frames": 2}], "passes": []}
    (tmp_path / "manifest.json").write_text(json.dumps(raw))
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)


def test_a_growing_input_keeps_no_history(tmp_path):
    raw = {"id": "m", "version": "1.0.0", "inputs": [{"id": "layer", "kind": "picture", "grows": True}],
           "outputs": [{"id": "out", "kind": "picture"}],
           "history": [{"id": "past", "of": "layer", "frames": 2}], "passes": [{"fragment": "m.frag"}]}
    (tmp_path / "manifest.json").write_text(json.dumps(raw))
    (tmp_path / "m.frag").write_text("void main() {}")
    with pytest.raises(ManifestError):
        load_manifest(tmp_path)


# --- memory ---

def test_a_frame_costs_8_bytes_a_pixel_at_16_bit_float_and_4_at_8_bit_srgb():
    assert history.frame_bytes((1920, 1080), history.FLOAT16) == 1920 * 1080 * 8
    assert history.frame_bytes((1920, 1080), history.SRGB8) == 1920 * 1080 * 4


def test_half_resolution_is_a_quarter_of_the_pixels_rounded_up():
    assert history.frame_bytes((1920, 1080), history.FLOAT16_HALF) == 960 * 540 * 8
    assert history.frame_bytes((15, 9), history.SRGB8_HALF) == 8 * 5 * 4


def test_memory_reads_in_mb_under_a_gb_and_gb_with_a_decimal_over():
    assert history.readable(2 * GB) == "2 GB"
    assert history.readable(int(3.1 * GB)) == "3.1 GB"
    assert history.readable(66 * 1024 ** 2) == "66 MB"
    assert history.readable(0) == "0 MB"


def test_the_refusal_says_what_it_needs_and_what_to_do():
    msg = history.refusal("Delay (delay 1.0.0)", int(3.1 * GB), 2 * GB, 0)
    assert msg == ("Delay (delay 1.0.0) needs 3.1 GB of history, over the 2 GB budget: lower the length or "
                   "precision, or raise the budget in Settings")


# --- on the GPU, through the headless Host ---

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as h:
        yield h


def counter_patch(delay=None, canvas=(W, H)):
    """count1 counts frames (accumulate wired into itself); delay1, a delay_test, reads it."""
    instances = [{"id": "count1", "module": "accumulate", "params": {"add": 1}}]
    wires = [{"from": ["count1", "sum"], "to": ["count1", "source"]}]
    if delay is not None:
        instances.append({"id": "delay1", "module": "delay_test", "params": delay})
        wires.append({"from": ["count1", "sum"], "to": ["delay1", "source"]})
    return {"format": 3, "canvas": list(canvas), "instances": instances, "wires": wires}


def frames(h, n):
    """Run n frames, with every instance watched (so none is idle: idle ones keep no history)."""
    h.watch(h.graph.instances)
    for _ in range(n):
        h.set_time(h.time + 1 / 60)
        h.run_frame()


def value(h, iid, port=None):
    return float(h.read_output(iid, port)[H // 2, W // 2, 0])


def test_a_one_frame_history_of_the_output_reads_the_last_frame(host):
    host.load_patch({"format": 3, "instances": [{"id": "echo1", "module": "echo"}], "wires": []})
    host.read_output("echo1", "count")
    frames(host, 1)
    assert value(host, "echo1") == 1.0          # nothing held yet: transparent black, plus 1
    assert value(host, "echo1", "count") == 0.0
    frames(host, 4)
    assert value(host, "echo1") == 5.0          # each frame its last plus 1
    assert value(host, "echo1", "count") == 1.0     # it holds one frame
    assert host.status()["errors"] == {}


def test_a_history_of_another_output_keeps_it_though_nothing_reads_it(host):
    host.load_patch({"format": 3, "instances": [{"id": "loop1", "module": "loop_test"}], "wires": []})
    frames(host, 4)
    assert value(host, "loop1") == 0.5
    assert value(host, "loop1", "loop") == 4.0      # each frame its last plus 1, from the first
    assert host.status()["errors"] == {}


def test_a_history_of_an_input_reads_it_1_to_10_frames_ago(host):
    host.load_patch(counter_patch({"length": 10, "age": 1}))
    host.read_output("delay1", "count")
    frames(host, 15)                            # the input is 15 now
    assert value(host, "count1") == 15.0
    for age in range(1, 11):
        host.apply_control_message("/lumensynth/delay1/age", [age])
        host.set_time(host.time + 10)           # the glide done, the input one frame on
        host.run_frame()
        assert value(host, "delay1") == value(host, "count1") - age, age
    assert value(host, "delay1", "count") == 10.0


def test_a_fractional_age_blends_the_frames_either_side(host):
    host.load_patch(counter_patch({"length": 10, "age": 2.25}))
    frames(host, 12)                            # input 12: age 2 is 10, age 3 is 9
    assert value(host, "delay1") == pytest.approx(9.75, abs=1e-3)


def test_an_age_beyond_what_is_held_reads_the_oldest_frame_held(host):
    host.load_patch(counter_patch({"length": 10, "age": 50}))
    frames(host, 3)                             # holds 1 and 2 (and age 0 is the input itself)
    assert value(host, "delay1") == 1.0
    frames(host, 20)                            # input 23: holds 13 .. 22
    assert value(host, "delay1") == 13.0
    host.apply_control_message("/lumensynth/delay1/age", [0])
    host.set_time(host.time + 10)
    host.run_frame()                            # input 24: age 0 is this frame's input
    assert value(host, "delay1") == 24.0
    host.apply_control_message("/lumensynth/delay1/age", [0.5])
    host.set_time(host.time + 10)
    host.run_frame()                            # input 25: half way to the last frame
    assert value(host, "delay1") == pytest.approx(24.5, abs=1e-3)


def test_an_empty_history_of_an_input_fills_from_the_first_frame_it_sees(host):
    host.load_patch(counter_patch({"length": 10, "age": 5}))
    host.read_output("delay1", "count")         # read from the start (reading a new output runs its pass again)
    frames(host, 1)
    assert value(host, "delay1") == 1.0         # not black: the frame it sees
    assert value(host, "delay1", "count") == 0.0    # no past frame held yet
    frames(host, 1)
    assert value(host, "delay1") == 1.0 and value(host, "delay1", "count") == 1.0


def test_history_reads_another_pixel_through_its_second_argument(host):
    host.load_patch({"format": 3, "instances": [{"id": "swatch1", "module": "swatch",
                                                  "params": {"r": 1, "g": 1, "b": 1, "split": True}},
                                                 {"id": "delay1", "module": "delay_test"}],
                     "wires": [{"from": ["swatch1", "picture"], "to": ["delay1", "source"]}]})
    frames(host, 3)
    picture, moved = host.read_output("swatch1"), host.read_output("delay1", "moved")
    assert np.allclose(moved[:, 1:], picture[:, :-1], atol=1e-3)     # the pixel to its left
    assert np.allclose(moved[:, 0], picture[:, 0], atol=1e-3)        # the edge clamps


def test_memory_follows_the_length_precision_and_half_resolution(host):
    host.load_patch(counter_patch({"length": 10}))
    frames(host, 2)
    mem = host.status()["history_memory"]
    assert mem["instances"] == {"delay1": 11 * FRAME_16F}
    assert mem["used"] == 11 * FRAME_16F and mem["budget"] == history.DEFAULT_BUDGET
    for precision, expected in ((history.SRGB8, 11 * W * H * 4),
                                (history.FLOAT16_HALF, 11 * (W // 2) * (H // 2) * 8),
                                (history.SRGB8_HALF, 11 * (W // 2) * (H // 2) * 4)):
        host.apply_control_message(f"/lumensynth/delay1/{PRECISION.id}", [precision])
        frames(host, 1)
        assert host.status()["history_memory"]["used"] == expected, precision
    host.apply_control_message("/lumensynth/delay1/length", [20])
    host.set_time(host.time + 10)
    host.run_frame()
    assert host.status()["history_memory"]["used"] == 21 * (W // 2) * (H // 2) * 4


def test_a_precision_or_length_change_starts_the_history_again(host):
    host.load_patch(counter_patch({"length": 10, "age": 5}))
    host.read_output("delay1", "count")
    frames(host, 12)
    host.apply_control_message(f"/lumensynth/delay1/{PRECISION.id}", [history.FLOAT16_HALF])
    frames(host, 1)
    assert value(host, "delay1", "count") == 0.0
    assert value(host, "delay1") == 13.0        # filled from the frame it sees


def test_8_bit_srgb_keeps_pictures_within_a_step_of_8_bits(host):
    host.load_patch(counter_patch({"length": 4, "age": 2, PRECISION.id: history.SRGB8}))
    host.apply_control_message("/lumensynth/count1/add", [0.03])
    host.set_time(host.time + 10)
    frames(host, 10)
    now = host.read_output("count1")[H // 2, W // 2, 0]
    assert value(host, "delay1") == pytest.approx(now - 0.06, abs=0.01)


def test_half_resolution_keeps_a_flat_picture_as_it_was(host):
    host.load_patch(counter_patch({"length": 4, "age": 1, PRECISION.id: history.FLOAT16_HALF}))
    frames(host, 5)
    late = host.read_output("delay1")
    assert np.allclose(late[..., 0], 4.0, atol=1e-2)


def test_a_history_over_the_budget_is_refused_and_the_module_passes_its_input_through(host):
    host.load_patch(counter_patch({"length": 10}))
    frames(host, 2)
    assert host.status()["errors"] == {}
    needed = 601 * FRAME_16F
    host.history_budget = needed - 1              # in bytes: 600 frames of 16 x 12 px are tiny
    host.apply_control_message("/lumensynth/delay1/length", [600])
    host.set_time(host.time + 10)
    frames(host, 2)                               # nothing crashes
    err = host.status()["errors"].get("delay1")
    assert err is not None and "of history, over the" in err and "raise the budget in Settings" in err
    assert value(host, "delay1") == value(host, "count1")      # its input, passed through
    assert host.status()["history_memory"]["instances"] == {}
    host.history_budget = needed                  # raised: it runs again
    frames(host, 1)
    assert host.status()["errors"] == {}
    assert host.status()["history_memory"]["used"] == needed


def test_the_budget_in_settings_is_in_gb_2_by_default_and_kept_in_the_settings_folder(ctx, tmp_path):
    assert settings.read_history(str(tmp_path)) == {"budget_gb": 2.0}
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as h:
        assert h.history_budget == 2 * GB
        assert h.set_history({"budget_gb": 3.5}) == {"budget_gb": 3.5}
        assert h.history_budget == int(3.5 * GB)
        with pytest.raises(ValueError):
            h.set_history({"budget_gb": "lots"})
    assert settings.read_history(str(tmp_path)) == {"budget_gb": 3.5}


def test_a_refused_module_passes_its_inputs_kind_through(host):

    host.load_patch({"format": 3, "instances": [{"id": "pattern1", "module": "pattern"},
                                                 {"id": "delay1", "module": "delay_test"},
                                                 {"id": "probe1", "module": "probe"}],
                     "wires": [{"from": ["pattern1", "phase"], "to": ["delay1", "source"]},
                               {"from": ["delay1", "late"], "to": ["probe1", "source"]}]})
    host.history_budget = 1
    frames(host, 1)
    assert "delay1" in host.status()["errors"]
    probe = host.graph.instances["probe1"]
    assert host.graph.wire_texture(probe, "source")[1] == KINDS.index("phase")


def test_the_budget_counts_every_modules_history(host):
    host.load_patch({"format": 3, "instances": [{"id": "echo1", "module": "echo"}, {"id": "echo2", "module": "echo"}],
                     "wires": []})
    host.history_budget = 3 * FRAME_16F       # room for one (each holds 2 frames)
    frames(host, 2)
    errors = host.status()["errors"]
    assert list(errors) == ["echo2"] and "over the" in errors["echo2"]
    assert host.status()["history_memory"]["used"] == 2 * FRAME_16F


def test_a_lower_budget_than_is_used_starts_the_histories_again_within_it(host):
    host.load_patch(counter_patch({"length": 10}))
    frames(host, 3)
    host.history_budget = 5 * FRAME_16F
    frames(host, 1)
    assert "delay1" in host.status()["errors"]
    assert host.status()["history_memory"]["used"] == 0


def test_a_resize_refills_the_history_without_errors(host):
    host.load_patch(counter_patch({"length": 10, "age": 3}))
    frames(host, 12)
    host.load_patch(counter_patch({"length": 10, "age": 3}, canvas=(W * 2, H * 2)))
    frames(host, 1)
    assert host.status()["errors"] == {}
    assert float(host.read_output("delay1")[H, W, 0]) == 1.0      # filled from the first frame
    assert host.status()["history_memory"]["used"] == 11 * FRAME_16F * 4


def test_a_patch_switch_refills_the_history_without_errors(host):
    host.load_patch({"format": 3, "instances": [{"id": "echo1", "module": "echo"}], "wires": []})
    frames(host, 5)
    host.load_patch({"format": 3, "instances": [{"id": "echo1", "module": "echo", "params": {"add": 2}}],
                     "wires": []})
    frames(host, 1)
    assert host.status()["errors"] == {}
    assert value(host, "echo1") == 2.0          # started again


def test_a_live_edit_keeps_the_history(host):
    host.load_patch({"format": 3, "instances": [{"id": "echo1", "module": "echo"}], "wires": []})
    frames(host, 5)
    host.add_instance({"id": "echo2", "module": "echo"})
    frames(host, 1)
    assert value(host, "echo1") == 6.0          # carried on counting
    assert value(host, "echo2") == 1.0


def test_the_precision_is_saved_in_the_patch(host):
    host.load_patch(counter_patch({"length": 10, PRECISION.id: history.SRGB8_HALF}))
    saved = next(i for i in host.patch()["instances"] if i["id"] == "delay1")
    assert saved["params"][PRECISION.id] == history.SRGB8_HALF
