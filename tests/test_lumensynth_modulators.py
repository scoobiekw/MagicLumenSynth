"""Modulators (MagicLumenSynth, #70): LFOs the host attaches to parameters, played through the
headless Host's control path. The applied value is clamp(curve(norm(base) + depth x lfo)),
rescaled onto the modulator's Min..Max window (0..1 by default), the LFO synced to the master
clock's beat count or free in Hz.

Most tests read the dial test module, which writes its parameters out as its shader sees them.
The master clock starts at 120 bpm (two beats a second) from beat 0."""
import math
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.measurements import BIPOLAR  # noqa: E402
from lumensynth.measurements import UNIPOLAR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def dial(ctx, **raw):
    host = Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    host.load_patch({"format": 1, "instances": [{"id": "dial1", "module": "dial", **raw}]})
    return host


@pytest.fixture
def host(ctx):
    with dial(ctx, params={"level": 5.0}) as h:
        yield h


def seen(host, t=None):
    """What dial1's shader saw at time t (the host's time if None): level, gain, mode, on and the
    speed's position."""
    if t is not None:
        host.set_time(t)
    host.run_frame()
    values = host.read_output("dial1")[0, 0].tolist()
    return dict(zip(("level", "gain", "mode", "on"), values)) | {
        "speed": float(host.read_output("dial1", "more")[0, 0, 0])}


def mod(host, param, **settings):
    for k, v in settings.items():
        assert host.apply_control_message(f"/lumensynth/dial1/{param}/mod/{k}", [v]), k


def test_a_synced_sine_at_depth_half_swings_the_value_on_the_beat(host):
    # level 0..10, set to 5 (norm 0.5); a sine over 2 beats at depth 0.5 swings norm 0 .. 1
    mod(host, "level", shape="sine", sync=1, rate="2", depth=0.5)
    assert seen(host, 0.0)["level"] == pytest.approx(5.0, abs=1e-4)        # beat 0
    assert seen(host, 0.25)["level"] == pytest.approx(10.0, abs=1e-4)      # beat 0.5: the peak
    assert seen(host, 0.5)["level"] == pytest.approx(5.0, abs=1e-4)        # beat 1
    assert seen(host, 0.75)["level"] == pytest.approx(0.0, abs=1e-4)       # beat 1.5: the trough
    assert seen(host, 1.0)["level"] == pytest.approx(5.0, abs=1e-4)        # beat 2: round again


def test_the_swing_clamps_at_the_range_and_follows_the_parameters_curve(host):
    host.apply_control_message("/lumensynth/dial1/level", [8.0])            # norm 0.8
    host.set_time(1.0)                                                      # past level's glide
    mod(host, "level", rate="2", depth=0.5)                                 # a synced sine by default
    mod(host, "gain", rate="2", depth=0.25)                                 # gain: log 0.01..100, at 1
    peak = seen(host, 1.25)                                                 # beat 2.5
    assert peak["level"] == pytest.approx(10.0, abs=1e-4)                  # norm 1.3 clamps at 1
    assert peak["gain"] == pytest.approx(10.0, rel=1e-4)                   # norm 0.75 on the log curve
    assert seen(host, 1.75)["level"] == pytest.approx(3.0, abs=1e-4)       # beat 3.5: norm 0.3


def test_glide_smooths_a_change_of_base_while_the_modulation_stays_sharp(host):
    mod(host, "level", shape="square", rate="1", depth=0.1)
    assert seen(host, 1.0)["level"] == pytest.approx(6.0, abs=1e-4)        # beat 2: up, norm 0.5 + 0.1
    host.apply_control_message("/lumensynth/dial1/level", [1.0])            # glides 5 -> 1 over 0.5 s
    assert seen(host, 1.125)["level"] == pytest.approx(5.0, abs=1e-4)      # base 4, up
    assert seen(host, 1.24)["level"] == pytest.approx(4.08, abs=1e-4)      # base 3.08, still up
    assert seen(host, 1.26)["level"] == pytest.approx(1.92, abs=1e-4)      # base 2.92, down at once
    assert seen(host, 2.0)["level"] == pytest.approx(2.0, abs=1e-4)        # base 1, up


def test_a_modulated_rate_parameter_swings_its_speed_and_its_position_never_jumps(host):
    # speed: 10 /s in -50..50 (norm 0.6); a sine at depth 0.2 swings it 10 +/- 20 /s
    before = seen(host, 1.0)["speed"]
    assert before == pytest.approx(10.0, abs=1e-3)
    mod(host, "speed", rate="1", depth=0.2)
    assert seen(host)["speed"] == pytest.approx(before, abs=1e-6)           # attaching it doesn't jump
    last, steps = before, []
    for n in range(1, 121):                                                 # 2 s at 60 fps: 4 cycles
        now = seen(host, 1.0 + n / 60)["speed"]
        steps.append(now - last)
        last = now
    assert max(abs(s) for s in steps) <= 30.0 / 60 + 1e-3                  # never faster than 30 /s
    assert min(steps) < 0 < max(steps)                                      # it does swing backwards
    assert last - before == pytest.approx(20.0, abs=0.05)                  # whole cycles: 10 /s on average


def test_modulators_survive_saving_and_reopening_a_patch(ctx, host, tmp_path):
    mod(host, "level", shape="triangle", rate="1 bar dotted", phase=0.25, depth=-0.3)
    mod(host, "gain", shape="smooth_random", sync=0, rate=2.5, depth=0.5)
    path = tmp_path / "modulated.json"
    host.save_patch(path)
    want = [seen(host, t) for t in (0.3, 1.7, 4.1)]
    with dial(ctx) as reopened:
        reopened.open_patch(path)
        assert reopened.patch()["format"] >= 2                  # one with modulators
        assert reopened.patch()["instances"][0]["mods"] == {
            "level": {"shape": "triangle", "sync": True, "rate": "1 bar dotted", "phase": 0.25, "depth": -0.3},
            "gain": {"shape": "smooth_random", "sync": False, "rate": 2.5, "phase": 0.0, "depth": 0.5}}
        assert [seen(reopened, t) for t in (0.3, 1.7, 4.1)] == want


def test_shape_off_takes_the_modulator_away(host):
    mod(host, "level", shape="square", depth=0.5)
    assert seen(host, 0.1)["level"] == pytest.approx(10.0, abs=1e-4)
    mod(host, "level", shape="off")
    assert seen(host, 0.1)["level"] == pytest.approx(5.0, abs=1e-4)
    assert "mods" not in host.patch()["instances"][0]


def test_a_bar_is_the_master_clocks_bar_and_the_phase_offset_shifts_the_cycle(host):
    host.apply_control_message("/lumensynth/beats_per_bar", [3])
    mod(host, "level", shape="saw_up", rate="1 bar", phase=0.5, depth=0.5)    # 3 beats a cycle
    assert seen(host, 0.0)["level"] == pytest.approx(5.0, abs=1e-4)           # half way: the saw's middle
    assert seen(host, 0.375)["level"] == pytest.approx(7.5, abs=1e-4)         # beat 0.75: 3/4 of the way
    mod(host, "level", rate="1/4 triplet", phase=0.0)                          # 1/6 of a beat a cycle
    assert seen(host, 0.5 + 1 / 48)["level"] == pytest.approx(2.5, abs=1e-3)  # beat 1 + 1/24: a quarter
    assert seen(host, 0.5 + 1 / 24)["level"] == pytest.approx(5.0, abs=1e-3)  # beat 1 + 1/12: half way


def test_a_free_lfo_runs_in_hz_and_a_change_of_rate_never_jumps_its_cycle(host):
    mod(host, "level", shape="square", sync=0, rate=2.0, depth=0.5)
    assert seen(host, 0.1)["level"] == pytest.approx(10.0, abs=1e-4)         # 0.2 cycles: up
    assert seen(host, 0.3)["level"] == pytest.approx(0.0, abs=1e-4)          # 0.6 cycles: down
    mod(host, "level", rate=1.0)
    assert seen(host, 0.55)["level"] == pytest.approx(0.0, abs=1e-4)         # 0.6 + 0.25: still down
    assert seen(host, 0.8)["level"] == pytest.approx(10.0, abs=1e-4)         # 1.1: up again


def test_depth_and_rate_take_norm_as_a_midi_controller_sends(host):
    assert host.apply_control_message("/lumensynth/dial1/level/mod/sync", [0])
    assert host.apply_control_message("/lumensynth/dial1/level/mod/depth/norm", [0.75])   # -1..1: 0.5
    assert host.apply_control_message("/lumensynth/dial1/level/mod/rate/norm", [0.5])     # 0.01..20 Hz, log
    lfo = host.patch()["instances"][0]["mods"]["level"]
    assert lfo["depth"] == pytest.approx(0.5)
    assert lfo["rate"] == pytest.approx((0.01 * 20.0) ** 0.5)
    assert not host.apply_control_message("/lumensynth/dial1/level/mod/shape/norm", [0.5])  # no /norm


def test_random_step_holds_through_a_cycle_and_smooth_random_glides_between_its_steps(host):
    mod(host, "level", shape="random_step", rate="1", depth=1.0)
    steps = [seen(host, t)["level"] for t in (0.05, 0.2, 0.55, 0.7, 1.05)]    # beats 0.1, 0.4, 1.1, 1.4, 2.1
    assert steps[0] == steps[1] and steps[2] == steps[3]
    assert len({steps[0], steps[2], steps[4]}) == 3
    mod(host, "level", shape="smooth_random")
    path = [seen(host, 2.0 + n / 240)["level"] for n in range(240)]          # 2 beats in small steps
    assert max(abs(b - a) for a, b in zip(path, path[1:])) < 0.5
    assert all(0.0 <= v <= 10.0 for v in steps + path)


def test_a_choice_and_a_toggle_swing_through_0_to_1(host):
    mod(host, "mode", shape="square", depth=0.5)                               # soft (0) .. wild (1)
    mod(host, "on", shape="square", depth=-0.6)
    assert {k: seen(host, 0.1)[k] for k in ("mode", "on")} == {"mode": 1, "on": 0}   # 0.5, then 0 - 0.6
    host.apply_control_message("/lumensynth/dial1/on", [1])
    assert {k: seen(host, 0.4)[k] for k in ("mode", "on")} == {"mode": 0, "on": 1}   # 0.5 - 0.5, 1 + 0.6


def test_a_trigger_or_a_parameter_the_host_doesnt_have_takes_no_modulator(host):
    assert not host.apply_control_message("/lumensynth/dial1/fire/mod/depth", [0.5])
    assert not host.apply_control_message("/lumensynth/dial1/nope/mod/depth", [0.5])
    assert not host.apply_control_message("/lumensynth/dial1/level/mod/wobble", [0.5])
    assert not host.apply_control_message("/lumensynth/dial1/level/mod/shape", ["wobbly"])
    assert "mods" not in host.patch()["instances"][0]


# Followers (#115): a Modulator that follows one Measurement (measurements.py), with gain, attack
# and release. The applied value is clamp(curve(norm(base) + depth x shaped)), as an LFO's.

E = math.e


def offer(host, name="test/in", polarity=UNIPOLAR):
    host.measurements.offer(name, name.split("/")[-1], polarity)


def publish(host, value, name="test/in"):
    host.measurements.publish({name: value})


def test_a_follower_rises_63_percent_of_the_way_in_one_attack_time_and_falls_in_its_release(host):
    offer(host)
    mod(host, "level", source="test/in", gain=1, attack=0.5, release=1.0, depth=0.5)
    publish(host, 1.0)
    for n in range(1, 6):                                        # 0.5 s in steps of 0.1
        host.set_time(n / 10)
    rise = 1 - 1 / E                                             # one time constant: 63.2%
    assert seen(host)["level"] == pytest.approx(5.0 + 5.0 * rise, abs=1e-3)   # norm 0.5 + 0.5 x 0.632
    publish(host, 0.0)
    assert seen(host, 1.5)["level"] == pytest.approx(5.0 + 5.0 * rise / E, abs=1e-3)   # one release time


def test_a_unipolar_measurement_pushes_one_way_and_a_bipolar_one_swings_both_ways(host):
    offer(host, "test/up", UNIPOLAR)
    offer(host, "test/both", BIPOLAR)
    mod(host, "level", source="test/up", depth=0.5)              # attack and release 0: instant
    mod(host, "gain", source="test/both", depth=0.25)            # gain: log 0.01..100, at 1 (norm 0.5)
    host.measurements.publish({"test/up": -1.0, "test/both": -1.0})
    v = seen(host, 0.1)
    assert v["level"] == pytest.approx(5.0, abs=1e-4)            # below a unipolar range: 0
    assert v["gain"] == pytest.approx(0.1, rel=1e-4)             # norm 0.25 on the log curve
    host.measurements.publish({"test/up": 1.0, "test/both": 1.0})
    v = seen(host, 0.2)
    assert v["level"] == pytest.approx(10.0, abs=1e-4)
    assert v["gain"] == pytest.approx(10.0, rel=1e-4)            # norm 0.75


def test_gain_multiplies_the_measurement_and_it_clamps_to_the_polarity(host):
    offer(host)
    mod(host, "level", source="test/in", gain=2, depth=1.0)
    publish(host, 0.2)
    assert seen(host, 0.1)["level"] == pytest.approx(9.0, abs=1e-4)          # 0.5 + 0.4
    mod(host, "level", gain=4, depth=0.25)
    publish(host, 0.5)                                                      # 2 clamps to 1
    assert seen(host, 0.2)["level"] == pytest.approx(7.5, abs=1e-4)


def test_a_missing_measurement_reads_0_and_the_follower_keeps_its_source(host):
    mod(host, "level", source="Tracker 9/x", depth=0.5)
    publish(host, 1.0, "Tracker 9/x")                            # nobody offers it: ignored
    assert seen(host, 0.1)["level"] == pytest.approx(5.0, abs=1e-4)
    assert host.patch()["instances"][0]["mods"]["level"]["source"] == "Tracker 9/x"
    offer(host, "Tracker 9/x", BIPOLAR)                         # the input returns
    publish(host, 1.0, "Tracker 9/x")
    assert seen(host, 0.2)["level"] == pytest.approx(10.0, abs=1e-4)


def test_each_follower_shapes_its_own_copy_of_one_measurement(host):
    offer(host)
    mod(host, "level", source="test/in", attack=0.0, depth=0.5)
    mod(host, "gain", source="test/in", attack=10.0, depth=0.5)
    publish(host, 1.0)
    v = seen(host, 0.1)
    assert v["level"] == pytest.approx(10.0, abs=1e-4)                       # tight
    assert v["gain"] == pytest.approx(1.0, rel=0.05)                         # lazy: barely moved


def test_followers_survive_saving_and_reopening_a_patch_and_older_patches_still_load(ctx, host, tmp_path):
    mod(host, "level", source="Tracker 1/x", gain=1.5, attack=0.02, release=0.3, depth=0.5)
    mod(host, "gain", shape="square", depth=0.25)
    path = tmp_path / "followed.json"
    host.save_patch(path)
    with dial(ctx) as reopened:
        reopened.open_patch(path)
        saved = reopened.patch()
        assert saved["format"] >= 4                 # Followers came in format 4
        assert saved["instances"][0]["mods"] == {
            "level": {"source": "Tracker 1/x", "gain": 1.5, "attack": 0.02, "release": 0.3, "depth": 0.5},
            "gain": {"shape": "square", "sync": True, "rate": "1", "phase": 0.0, "depth": 0.25}}
    with dial(ctx, params={"level": 5.0}, mods={"level": {"shape": "square", "rate": "1", "depth": 0.5}}) as old:
        assert seen(old, 0.1)["level"] == pytest.approx(10.0, abs=1e-4)   # a format 2 patch: an LFO


def test_source_swaps_an_lfo_for_a_follower_and_back_keeping_depth(host):
    offer(host)
    mod(host, "level", shape="square", depth=0.4)
    mod(host, "level", source="test/in")
    assert host.patch()["instances"][0]["mods"]["level"] == {
        "source": "test/in", "gain": 1.0, "attack": 0.0, "release": 0.0, "depth": 0.4}
    assert not host.apply_control_message("/lumensynth/dial1/level/mod/rate", ["1"])   # an LFO's setting
    mod(host, "level", source="LFO")
    assert host.patch()["instances"][0]["mods"]["level"]["shape"] == "sine"
    assert host.patch()["instances"][0]["mods"]["level"]["depth"] == 0.4
    mod(host, "level", gain=2.0)                                  # a Follower's setting on an LFO
    assert host.patch()["instances"][0]["mods"]["level"]["source"] == ""
    mod(host, "level", shape="triangle")
    assert host.patch()["instances"][0]["mods"]["level"]["shape"] == "triangle"


def test_gain_attack_and_release_take_norm_as_a_midi_controller_sends(host):
    mod(host, "level", source="test/in")
    for setting, v in (("gain", 0.25), ("attack", 0.5), ("release", 1.0)):
        assert host.apply_control_message(f"/lumensynth/dial1/level/mod/{setting}/norm", [v])
    follower = host.patch()["instances"][0]["mods"]["level"]
    assert follower["gain"] == pytest.approx(1.0)                 # 0..4
    assert follower["attack"] == pytest.approx(0.1)               # 1 ms .. 10 s, log: the middle
    assert follower["release"] == pytest.approx(10.0)


def test_renaming_an_input_moves_the_followers_of_its_measurements(ctx):
    with dial(ctx) as host:
        host.apply_control_message("/lumensynth/dial1/name", ["Tracker 1"])
        mod(host, "level", source="Tracker 1/x")
        mod(host, "gain", source="Tracker 10/x")
        host.apply_control_message("/lumensynth/dial1/name", ["Dish"])
        mods = host.patch()["instances"][0]["mods"]
        assert (mods["level"]["source"], mods["gain"]["source"]) == ("Dish/x", "Tracker 10/x")


def test_measures_lists_every_measurement_with_its_value_as_of_the_last_frame(host):
    offer(host, "Tracker 1/x", BIPOLAR)
    publish(host, -0.5, "Tracker 1/x")
    host.set_time(0.1)
    assert host.measures() == [{"name": "Tracker 1/x", "label": "x", "group": "Tracker 1",
                                "polarity": BIPOLAR, "value": -0.5, "send": False, "triggers": []}]


# ---------------------------------------------------------------- Min and Max
# A modulator's min and max (0..1 along the parameter's curve) are the window its modulated value
# is rescaled onto: curve(min + (max - min) x clamp01(norm(base) + depth x swing)).

def test_min_and_max_rescale_an_lfos_swing_into_their_window(host):
    # level 0..10 at 5 (norm 0.5); a sine over 2 beats at depth 0.5 swings norm 0..1, which
    # Min 0.2 .. Max 0.6 maps onto 2..6
    mod(host, "level", shape="sine", rate="2", depth=0.5, min=0.2, max=0.6)
    assert seen(host, 0.0)["level"] == pytest.approx(4.0, abs=1e-4)        # norm 0.5 -> 0.4
    assert seen(host, 0.25)["level"] == pytest.approx(6.0, abs=1e-4)       # the peak: Max
    assert seen(host, 0.75)["level"] == pytest.approx(2.0, abs=1e-4)       # the trough: Min
    path = [seen(host, 1.0 + n / 120)["level"] for n in range(120)]        # two cycles
    assert all(2.0 - 1e-4 <= v <= 6.0 + 1e-4 for v in path)
    assert max(path) == pytest.approx(6.0, abs=0.01) and min(path) == pytest.approx(2.0, abs=0.01)


def test_depth_still_scales_the_swing_inside_the_window_and_too_much_clamps_at_its_ends(host):
    mod(host, "level", shape="sine", rate="2", depth=0.25, min=0.2, max=0.6)
    assert seen(host, 0.25)["level"] == pytest.approx(5.0, abs=1e-4)       # norm 0.75 -> 0.5
    assert seen(host, 0.75)["level"] == pytest.approx(3.0, abs=1e-4)       # norm 0.25 -> 0.3
    mod(host, "level", depth=1.0)                                          # norm -0.5 .. 1.5
    assert seen(host, 1.25)["level"] == pytest.approx(6.0, abs=1e-4)
    assert seen(host, 1.75)["level"] == pytest.approx(2.0, abs=1e-4)


def test_the_window_follows_the_parameters_curve_and_min_above_max_turns_it_over(host):
    mod(host, "gain", shape="sine", rate="2", depth=0.5, min=0.25, max=0.75)   # log 0.01..100
    assert seen(host, 0.25)["gain"] == pytest.approx(10.0, rel=1e-4)       # norm 1 -> 0.75
    assert seen(host, 0.75)["gain"] == pytest.approx(0.1, rel=1e-4)        # norm 0 -> 0.25
    mod(host, "level", shape="sine", rate="2", depth=0.5, min=0.8, max=0.2)
    assert seen(host, 1.25)["level"] == pytest.approx(2.0, abs=1e-4)       # the peak at Max, below Min
    assert seen(host, 1.75)["level"] == pytest.approx(8.0, abs=1e-4)


def test_min_and_max_hold_a_followers_value_in_their_window(host):
    offer(host, "test/both", BIPOLAR)
    mod(host, "level", source="test/both", depth=0.5, min=0.5, max=0.9)
    publish(host, 1.0, "test/both")
    assert seen(host, 0.1)["level"] == pytest.approx(9.0, abs=1e-4)        # norm 1 -> 0.9
    publish(host, -1.0, "test/both")
    assert seen(host, 0.2)["level"] == pytest.approx(5.0, abs=1e-4)        # norm 0 -> 0.5


def test_a_choice_and_a_toggle_go_through_the_window_too(host):
    mod(host, "mode", shape="square", depth=0.5, min=0.0, max=0.4)          # soft (0) .. wild (1)
    mod(host, "on", shape="square", depth=0.6, min=0.6, max=1.0)
    assert {k: seen(host, 0.1)[k] for k in ("mode", "on")} == {"mode": 0, "on": 1}   # 1 -> 0.4; 0.6 -> 0.84
    assert {k: seen(host, 0.4)[k] for k in ("mode", "on")} == {"mode": 0, "on": 1}   # 0 -> 0; 0 -> 0.6


def test_the_default_window_leaves_the_value_and_the_saved_patch_as_they_were(ctx, host):
    plain = {"shape": "sine", "sync": True, "rate": "2", "phase": 0.0, "depth": 0.5}
    with dial(ctx, params={"level": 8.0}, mods={"level": plain}) as old:
        want = [seen(old, t)["level"] for t in (0.6, 0.85, 1.1, 1.35)]
        assert old.patch()["instances"][0]["mods"] == {"level": plain}     # no min or max written
    with dial(ctx, params={"level": 8.0}, mods={"level": {**plain, "min": 0.0, "max": 1.0}}) as full:
        assert [seen(full, t)["level"] for t in (0.6, 0.85, 1.1, 1.35)] == want
        assert full.patch()["instances"][0]["mods"] == {"level": plain}
    # beats 1.2, 1.7, 2.2, 2.7: norm 0.8 + 0.5 sin(2 pi x 0.6, 0.85, 0.1, 0.35), the last two past 1
    assert want == pytest.approx([8.0 + 5.0 * math.sin(2 * math.pi * c) for c in (0.6, 0.85)] + [10.0, 10.0], abs=1e-4)


def test_min_and_max_survive_saving_reopening_and_swapping_lfo_for_follower(ctx, host, tmp_path):
    mod(host, "level", shape="triangle", depth=0.3, min=0.1, max=0.7)
    mod(host, "gain", source="Tracker 1/x", depth=0.5, max=0.4)
    path = tmp_path / "windowed.json"
    host.save_patch(path)
    with dial(ctx) as reopened:
        reopened.open_patch(path)
        assert reopened.patch()["instances"][0]["mods"] == {
            "level": {"shape": "triangle", "sync": True, "rate": "1", "phase": 0.0, "depth": 0.3, "min": 0.1, "max": 0.7},
            "gain": {"source": "Tracker 1/x", "gain": 1.0, "attack": 0.0, "release": 0.0, "depth": 0.5, "max": 0.4}}
        mod(reopened, "level", source="Tracker 1/y")                       # an LFO becomes a Follower
        mod(reopened, "gain", shape="sine")                                # and a Follower an LFO
        mods = reopened.patch()["instances"][0]["mods"]
        assert (mods["level"]["min"], mods["level"]["max"], mods["gain"]["max"]) == (0.1, 0.7, 0.4)


def test_min_and_max_take_0_to_1_as_values_or_through_norm_clamped_to_it(host):
    for address, v in (("min/norm", 0.3), ("max", 0.8)):
        assert host.apply_control_message(f"/lumensynth/dial1/level/mod/{address}", [v])
    assert host.patch()["instances"][0]["mods"]["level"]["min"] == pytest.approx(0.3)
    assert host.patch()["instances"][0]["mods"]["level"]["max"] == pytest.approx(0.8)
    mod(host, "level", min=-2, max=7)
    lfo = host.patch()["instances"][0]["mods"]["level"]
    assert "min" not in lfo and "max" not in lfo                           # 0 and 1: the defaults
    assert not host.apply_control_message("/lumensynth/dial1/level/mod/min", ["low"])
