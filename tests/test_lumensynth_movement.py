"""Movement in time (MagicLumenSynth #529): an LFO's once shape (one pass, started by a trigger,
then held), restart on the bar (per modulator, or as the master clock says) against free running,
a scale on each rate, and the shapes' names for playing (loop, bounce).

The first tests drive modulators.Lfo with clock readings; the rest play the dial test module
through the headless Host's control path, as test_lumensynth_modulators.py does (the master
clock at 120 bpm, two beats a second, from beat 0)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth.clock import ClockReading  # noqa: E402
from lumensynth.clock import MasterClock  # noqa: E402
from lumensynth.modulators import Lfo  # noqa: E402
from lumensynth.modulators import bars_between  # noqa: E402


def at(beat, restart=False, bpb=4):
    return ClockReading(beat=beat, beats_per_bar=bpb, restart=restart)


def run(lfo, beat, dt=0.0, **clock):
    lfo.advance(dt, clock=at(beat, **clock))
    return lfo.value(at(beat, **clock))


# ------------------------------------------------------------------ once
def test_once_rests_until_started_then_makes_one_pass_and_holds():
    lfo = Lfo({"shape": "once", "sync": True, "rate": "1"})       # a pass a beat
    assert run(lfo, 10.0) == pytest.approx(-1.0)                    # not started: at rest
    assert run(lfo, 10.4) == pytest.approx(-1.0)
    assert lfo.set("start", [])
    assert run(lfo, 10.5) == pytest.approx(-1.0)                    # starts here
    assert run(lfo, 10.75) == pytest.approx(-0.5)                   # a quarter through
    assert run(lfo, 11.0) == pytest.approx(0.0)                     # half way
    assert run(lfo, 11.6) == pytest.approx(1.0)                     # past the end: held
    assert run(lfo, 40.0) == pytest.approx(1.0)                     # ...however long
    lfo.set("start", [1])
    assert run(lfo, 40.0) == pytest.approx(-1.0)                    # again, from the start
    assert run(lfo, 40.25) == pytest.approx(-0.5)


def test_once_free_runs_on_seconds_and_scale_stretches_its_pass():
    lfo = Lfo({"shape": "once", "sync": False, "rate": 2.0})       # half a second a pass
    lfo.set("start", [])
    lfo.advance(0.0)
    lfo.advance(0.125)
    assert lfo.value() == pytest.approx(-0.5)
    lfo.set("scale", [2.0])                                         # now a second a pass, on from here
    lfo.advance(0.25)
    assert lfo.value() == pytest.approx(0.0)
    lfo.advance(10.0)
    assert lfo.value() == pytest.approx(1.0)


def test_once_under_restart_on_the_bar_waits_for_the_next_bar_line():
    lfo = Lfo({"shape": "once", "sync": True, "rate": "1", "restart": "bar"})
    run(lfo, 5.0)
    lfo.set("start", [])
    assert run(lfo, 5.5) == pytest.approx(-1.0)                     # waits for beat 8
    assert run(lfo, 7.9) == pytest.approx(-1.0)
    assert run(lfo, 8.5) == pytest.approx(0.0)                      # started on beat 8
    lfo.set("start", [])
    assert run(lfo, 12.0) == pytest.approx(-1.0)                    # on a bar line: starts there
    assert run(lfo, 12.25) == pytest.approx(-0.5)


def test_the_clocks_restart_on_the_bar_quantises_a_once_that_leaves_it_to_the_clock():
    lfo = Lfo({"shape": "once", "sync": True, "rate": "1"})
    run(lfo, 1.0, restart=True)
    lfo.set("start", [])
    assert run(lfo, 1.5, restart=True) == pytest.approx(-1.0)
    assert run(lfo, 4.5, restart=True) == pytest.approx(0.0)


def test_start_is_a_onces_alone_and_a_once_comes_in_at_rest():
    lfo = Lfo({"shape": "saw_up", "sync": True, "rate": "1"})
    before = run(lfo, 2.25)
    assert not lfo.set("start", [])
    assert run(lfo, 2.25) == pytest.approx(before)
    lfo.set("shape", ["once"])
    assert run(lfo, 3.0) == pytest.approx(-1.0)                     # the start before it counts for nothing
    lfo.set("start", [])
    run(lfo, 3.0)
    assert run(lfo, 5.0) == pytest.approx(1.0)
    lfo.set("shape", ["loop"])
    lfo.set("shape", ["once"])
    assert run(lfo, 6.0) == pytest.approx(-1.0)                     # back to rest, not held


def test_a_clock_that_steps_back_holds_a_pass_where_it_is():
    lfo = Lfo({"shape": "once", "sync": True, "rate": "1"})
    run(lfo, 8.0)
    lfo.set("start", [])
    run(lfo, 8.0)
    assert run(lfo, 8.5) == pytest.approx(0.0)
    assert run(lfo, 7.0) == pytest.approx(0.0)                      # a handover moved the beat back
    assert run(lfo, 7.25) == pytest.approx(0.5)


# ------------------------------------------------------------------ restart on the bar
def test_restart_on_the_bar_brings_the_phase_to_0_at_each_bar_line():
    lfo = Lfo({"shape": "loop", "sync": True, "rate": "1 dotted", "restart": "bar"})   # 1.5 beats
    for bar in range(4):
        assert lfo.value(at(4.0 * bar)) == pytest.approx(-1.0)     # phase 0: the loop's start
        assert lfo.value(at(4.0 * bar + 0.75)) == pytest.approx(0.0)
        assert lfo.value(at(4.0 * bar + 3.0)) == pytest.approx(-1.0)    # a second cycle in the bar
    free = Lfo({"shape": "loop", "sync": True, "rate": "1 dotted", "restart": "free"})
    assert free.value(at(4.0)) == pytest.approx(1 / 3)              # runs on: 2 2/3 cycles in


def test_restart_follows_the_clock_unless_the_modulator_says_otherwise():
    lfo = Lfo({"shape": "loop", "sync": True, "rate": "1 dotted"})
    assert lfo.settings().get("restart") is None                    # "clock", the default, isn't kept
    assert lfo.value(at(4.0, restart=True)) == pytest.approx(-1.0)
    assert lfo.value(at(4.0, restart=False)) == pytest.approx(1 / 3)
    lfo.set("restart", ["free"])
    assert lfo.value(at(4.0, restart=True)) == pytest.approx(1 / 3)
    lfo.set("restart", [1])                                         # by index: bar
    assert lfo.restart == "bar" and lfo.value(at(4.0)) == pytest.approx(-1.0)
    assert not lfo.set("restart", ["sometimes"]) and lfo.restart == "bar"


def test_a_movement_longer_than_a_bar_restarts_on_every_bar_line_its_length_reaches():
    assert bars_between(4.0, 4) == 1 and bars_between(2.0, 4) == 1 and bars_between(6.0, 4) == 2
    lfo = Lfo({"shape": "loop", "sync": True, "rate": "2 bars dotted", "restart": "bar"})   # 12 beats
    assert lfo.value(at(12.0)) == pytest.approx(-1.0)
    assert lfo.value(at(6.0)) == pytest.approx(0.0)                 # half way, through bar 2's line
    assert lfo.value(at(18.0)) == pytest.approx(0.0)


def test_a_free_lfo_restarts_on_the_bar_at_its_speed_in_hz_only_when_it_says_so():
    lfo = Lfo({"shape": "loop", "sync": False, "rate": 1.0, "restart": "bar"})   # 2 beats at 120 bpm
    lfo.advance(0.37)                                               # its own count doesn't matter now
    assert lfo.value(at(4.0)) == pytest.approx(-1.0)
    assert lfo.value(at(5.0)) == pytest.approx(0.0)
    lfo.set("restart", ["clock"])                                   # left to the clock: free runs free
    assert lfo.value(at(4.0, restart=True)) == pytest.approx(2 * 0.37 - 1)


def test_synced_shapes_on_a_division_of_the_bar_are_the_same_either_way():
    for rate in ("1/4", "1", "2", "1 bar"):
        a = Lfo({"shape": "sine", "sync": True, "rate": rate, "restart": "bar"})
        b = Lfo({"shape": "sine", "sync": True, "rate": rate, "restart": "free"})
        for beat in (0.3, 3.7, 9.1, 30.6):
            assert a.value(at(beat)) == pytest.approx(b.value(at(beat)), abs=1e-9)


def test_a_patch_says_restart_on_the_bar_with_true_or_1_and_anything_else_is_off():
    assert [MasterClock.read({"restart_on_bar": v})[2] for v in (True, 1, False, 0, "yes", 2)] == \
        [True, True, False, False, False, False]
    clock = MasterClock()
    assert "restart_on_bar" not in clock.settings() and not clock.reading().restart
    clock.load({"restart_on_bar": True})
    assert clock.settings()["restart_on_bar"] is True and clock.reading().restart


# ------------------------------------------------------------------ scale
def test_scale_multiplies_the_period():
    lfo = Lfo({"shape": "loop", "sync": True, "rate": "1 bar", "scale": 1.5})    # 6 beats
    assert lfo.value(at(3.0)) == pytest.approx(0.0)
    assert lfo.value(at(6.0)) == pytest.approx(-1.0)
    assert lfo.period(at(0.0)) == pytest.approx(6.0)
    free = Lfo({"shape": "loop", "sync": False, "rate": 2.0, "scale": 0.75})
    assert free.period(at(0.0)) == pytest.approx(0.75)              # half a second x 0.75, at 2 beats/s
    free.advance(0.1875)                                            # half of its 0.375 s
    assert free.value() == pytest.approx(0.0)


def test_scale_is_kept_only_when_it_isnt_1_clamps_and_takes_norm_on_a_log_curve():
    lfo = Lfo()
    assert "scale" not in lfo.settings() and lfo.shown()["scale"] == 1.0
    assert lfo.norm("scale") == pytest.approx(0.5)
    lfo.set("scale", [1.0], norm=True)
    assert lfo.scale == pytest.approx(4.0)
    lfo.set("scale", [0.25], norm=True)
    assert lfo.scale == pytest.approx(0.5)
    lfo.set("scale", [100])
    assert lfo.scale == 4.0 and lfo.settings()["scale"] == 4.0
    assert Lfo(lfo.settings()).scale == 4.0


# ------------------------------------------------------------------ names for playing
def test_loop_and_bounce_are_the_saw_and_the_triangle_and_patches_keep_the_old_names():
    lfo = Lfo({"shape": "loop"})
    assert lfo.shape == "saw_up" and lfo.settings()["shape"] == "saw_up"
    lfo.set("shape", ["Bounce"])
    assert lfo.shape == "triangle"
    assert Lfo({"shape": "triangle"}).shape == "triangle"
    assert set(Lfo({"shape": "triangle", "rate": "1"}).settings()) == {"shape", "sync", "rate", "phase", "depth"}


# ------------------------------------------------------------------ through the host
pytest.importorskip("moderngl")
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch({"format": 1, "instances": [{"id": "dial1", "module": "dial", "params": {"level": 5.0}}]})
        yield h


def level(host, t):
    host.set_time(t)
    host.run_frame()
    return float(host.read_output("dial1")[0, 0, 0])


def mod(host, **settings):
    for k, v in settings.items():
        assert host.apply_control_message(f"/lumensynth/dial1/level/mod/{k}", [v]), k


def test_a_once_is_started_over_osc_and_listed_as_a_trigger(host):
    start = "/lumensynth/dial1/level/mod/start"
    assert not host.apply_control_message(start, [])                # no modulator: nothing to start
    assert "mods" not in host.patch()["instances"][0]
    mod(host, shape="once", rate="1", depth=0.5)                    # a beat a pass: half a second
    assert start in [t["address"] for t in host.triggers()]
    assert level(host, 1.0) == pytest.approx(0.0, abs=1e-4)         # at rest: level 5, swung down by 0.5
    assert host.apply_control_message(start, [1])
    assert level(host, 1.0) == pytest.approx(0.0, abs=1e-4)
    assert level(host, 1.25) == pytest.approx(5.0, abs=1e-4)        # half way
    assert level(host, 2.0) == pytest.approx(10.0, abs=1e-4)        # held at the end
    assert host.patch()["instances"][0]["mods"]["level"]["shape"] == "once"
    mod(host, shape="bounce")
    assert start not in [t["address"] for t in host.triggers()]
    assert host.patch()["instances"][0]["mods"]["level"]["shape"] == "triangle"


def test_restart_on_the_bar_is_a_clock_setting_saved_with_the_patch(host, ctx, tmp_path):
    assert "restart_on_bar" not in host.patch()["clock"]
    mod(host, shape="loop", rate="1 dotted", depth=0.5)
    assert level(host, 2.0) == pytest.approx(5.0 + 5.0 / 3, abs=1e-3)    # beat 4: free running
    assert host.apply_control_message("/lumensynth/restart_on_bar", [1])
    assert level(host, 2.0) == pytest.approx(0.0, abs=1e-4)              # beat 4: a bar line, phase 0
    assert host.status()["clock"]["restart_on_bar"] is True
    assert ("/lumensynth/restart_on_bar", [1]) in host.controls()
    assert host.patch()["clock"]["restart_on_bar"] is True
    path = tmp_path / "p.lumen"
    host.save_patch(path)
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as again:
        again.open_patch(path)
        assert again.clock.restart is True
        assert level(again, 2.0) == pytest.approx(0.0, abs=1e-4)
    mod(host, restart="free")
    assert level(host, 2.0) == pytest.approx(5.0 + 5.0 / 3, abs=1e-3)
    assert host.patch()["instances"][0]["mods"]["level"]["restart"] == "free"
    assert host.apply_control_message("/lumensynth/restart_on_bar", [0])
    assert "restart_on_bar" not in host.patch()["clock"]
    assert not host.apply_control_message("/lumensynth/restart_on_bar", [2])


def test_scale_is_reachable_over_osc_and_its_norm(host):
    mod(host, shape="loop", rate="1", depth=0.5)
    assert host.apply_control_message("/lumensynth/dial1/level/mod/scale/norm", [0.75])    # x2
    assert level(host, 0.5) == pytest.approx(5.0, abs=1e-4)          # beat 1 of a 2-beat loop
    assert host.patch()["instances"][0]["mods"]["level"]["scale"] == pytest.approx(2.0)
