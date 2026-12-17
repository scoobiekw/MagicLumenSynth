"""Only what's on air runs (MagicLumenSynth, #69), through the headless Host: an instance runs only
if its picture reaches an Output, an instance the window shows (Host.watch), or a Bus router's
selected Preview input. Everything else is idle: no GPU work, while its host-side
time (rates, glides, the clock) keeps going. Host.status()["ran"] says which instances ran on
the last frame.

The rig: a Router whose Program goes to Video Out, with a chain on each of three inputs. Time is
the Host's own (set_time); the master clock runs at tap tempo's default 120 BPM, so beat b falls
at b / 2 seconds and a cut waits for the next beat."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_patches import assert_same_render  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Sender:
    def send(self, texture):
        pass

    def release(self):
        pass


def make_host(ctx):
    return Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=lambda system, name: Sender())


# input 1: flat1; input 2: flat2; input 3: dial3 (its "more" output: R = its Speed's position,
# 10 /s by default) through probe3, a chain of two
RIG = {"format": 2,
       "instances": [{"id": "router1", "module": "router", "params": {"quantize": "next_beat"}},
                     {"id": "out1", "module": "video_out"},
                     {"id": "flat1", "module": "flat", "params": {"level": 0.25}},
                     {"id": "flat2", "module": "flat", "params": {"level": 0.5}},
                     {"id": "dial3", "module": "dial"},
                     {"id": "probe3", "module": "probe"}],
       "wires": [{"from": ["router1", "program"], "to": ["out1", "picture"]},
                 {"from": ["flat1", "picture"], "to": ["router1", "input1"]},
                 {"from": ["flat2", "picture"], "to": ["router1", "input2"]},
                 {"from": ["dial3", "more"], "to": ["probe3", "source"]},
                 {"from": ["probe3", "copy"], "to": ["router1", "input3"]}]}


def frame(host, t):
    host.set_time(t)
    host.run_frame()
    return set(host.status()["ran"])


def test_status_says_which_of_what_ran_was_on_air_and_which_only_previewed(ctx):
    # scoobiekw/MagicLumenSynth#396: the page's tally, red for on air and green for previewed
    with make_host(ctx) as host:
        host.load_patch(RIG)
        assert frame(host, 0.1) == {"router1", "out1", "flat1", "flat2"}
        assert set(host.status()["on_air"]) == {"router1", "out1", "flat1"}     # flat2: Preview only
        host.apply_control_message("/lumensynth/router1/bypass", [1])           # input 1 straight through
        frame(host, 0.2)
        assert set(host.status()["on_air"]) == {"router1", "out1", "flat1"}


def test_each_box_has_a_tally_and_feedback_sends_it_for_a_controllers_light(ctx):
    # scoobiekw/MagicLumenSynth#396: on_air, previewed or idle, at /lumensynth/<instance>/tally
    with make_host(ctx) as h:
        h.load_patch(RIG)
        # the warm-up runs every box, but the tally is what runs on air or as a preview after it
        assert {i: h.tally(i) for i in ("router1", "flat2")} == {"router1": "on_air", "flat2": "previewed"}
        frame(h, 0.1)
        assert {i: h.tally(i) for i in ("router1", "out1", "flat1", "flat2")} == \
            {"router1": "on_air", "out1": "on_air", "flat1": "on_air", "flat2": "previewed"}
        fed = dict(h.controls())
        assert fed["/lumensynth/flat1/tally"] == ["on_air"] and fed["/lumensynth/flat2/tally"] == ["previewed"]
        assert h.status()["tally"]["flat2"] == "previewed"


def test_a_chain_on_an_unselected_router_input_doesnt_run_until_it_is_selected(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        assert frame(host, 0.1) == {"router1", "out1", "flat1", "flat2"}     # Program 1, Preview 2
        runs = host.status()["runs"]
        frame(host, 0.2)
        assert host.status()["runs"]["dial3"] == runs["dial3"]              # no pass while idle
        assert host.apply_control_message("/lumensynth/router1/preview", [3])
        assert frame(host, 0.3) == {"router1", "out1", "flat1", "dial3", "probe3"}  # Preview runs too
        assert host.apply_control_message("/lumensynth/router1/program", [3])     # a cut, at beat 1
        assert host.apply_control_message("/lumensynth/router1/preview", [2])
        assert frame(host, 0.4) == {"router1", "out1", "flat1", "flat2"}     # the cut waits for beat 1
        assert frame(host, 0.55) == {"router1", "out1", "flat2", "dial3", "probe3"}


def test_with_keep_preview_off_the_preview_bus_only_selects(ctx):
    # what Preview lines up runs only while a Viewer following Selected shows it, and on air
    # from the Take
    rig = dict(RIG, instances=RIG["instances"] + [{"id": "sel", "module": "viewer", "params": {"follows": "selected"}}])
    with make_host(ctx) as host:
        host.load_patch(rig)
        assert host.apply_control_message("/lumensynth/router1/keep_preview", [0])
        assert host.apply_control_message("/lumensynth/router1/preview", [3])
        assert frame(host, 0.1) == {"router1", "out1", "flat1"}              # Preview 3 idle
        host.watch(["sel"])                                                 # Selected: router1's Preview
        assert frame(host, 0.2) == {"router1", "out1", "flat1", "sel", "dial3", "probe3"}
        host.watch([])
        assert frame(host, 0.3) == {"router1", "out1", "flat1"}
        assert host.apply_control_message("/lumensynth/router1/take", [])   # lands at beat 1
        assert frame(host, 0.55) == {"router1", "out1", "dial3", "probe3"}     # Preview 1: idle
        assert host.apply_control_message("/lumensynth/router1/keep_preview", [1])
        assert frame(host, 0.6) == {"router1", "out1", "dial3", "probe3", "flat1"}


def test_with_keep_preview_off_a_viewer_on_the_preview_bus_runs_what_it_selects(ctx):
    rig = dict(RIG, instances=RIG["instances"] + [{"id": "next", "module": "viewer"}],
               wires=RIG["wires"] + [{"from": ["router1", "preview"], "to": ["next", "picture"]}])
    with make_host(ctx) as host:
        host.load_patch(rig)
        assert host.apply_control_message("/lumensynth/router1/keep_preview", [0])
        assert host.apply_control_message("/lumensynth/router1/preview", [3])
        assert frame(host, 0.1) == {"router1", "out1", "flat1"}
        host.watch(["next"])
        assert frame(host, 0.2) == {"router1", "out1", "flat1", "next", "dial3", "probe3"}
        speed = host.read_output("router1", "preview")[0, 0, 0]
        assert speed == pytest.approx(2.0)                                  # dial3 moving, 10 /s


def test_a_viewer_runs_what_two_selecting_preview_buses_in_a_row_line_up(ctx):
    rig = dict(RIG, instances=RIG["instances"] + [{"id": "router2", "module": "router"},
                                                  {"id": "next", "module": "viewer"}],
               wires=RIG["wires"] + [{"from": ["flat1", "picture"], "to": ["router2", "input1"]},
                                     {"from": ["router1", "preview"], "to": ["router2", "input2"]},
                                     {"from": ["router2", "preview"], "to": ["next", "picture"]}])
    with make_host(ctx) as host:
        host.load_patch(rig)
        for r in ("router1", "router2"):
            assert host.apply_control_message(f"/lumensynth/{r}/keep_preview", [0])
        assert host.apply_control_message("/lumensynth/router1/preview", [3])
        host.watch(["next"])
        assert {"dial3", "probe3"} <= frame(host, 0.1)


def test_a_rate_parameter_on_an_idle_chain_has_moved_on_by_the_time_it_comes_back(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        frame(host, 0.1)
        assert host.apply_control_message("/lumensynth/router1/quantize", ["next_bar"])
        assert host.apply_control_message("/lumensynth/router1/program", [3])     # a cut, at bar 2
        assert "dial3" not in frame(host, 1.9)                              # idle all along
        assert "dial3" in frame(host, 2.0)                                  # on air at beat 4
        speed = host.read_output("router1", "program")[0, 0, 0]
        assert speed == pytest.approx(20.0)                                 # 10 /s for 2 s


def test_the_outputs_are_what_running_everything_gives(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        for t in (0.1, 0.6, 1.1):                                           # input 3 idle
            frame(host, t)
        host.apply_control_message("/lumensynth/router1/take", [])          # Preview 2 -> Program
        frame(host, 1.6)
        frame(host, 2.1)
        got = host.read_output("out1")
        sent = host.sent_frame("out1")
    with make_host(ctx) as host:                                            # everything watched
        host.load_patch(RIG)
        host.watch(["flat1", "flat2", "dial3", "probe3", "router1", "out1"])
        for t in (0.1, 0.6, 1.1):
            assert frame(host, t) >= {"dial3", "probe3"}
        host.apply_control_message("/lumensynth/router1/take", [])
        frame(host, 1.6)
        frame(host, 2.1)
        assert_same_render(got, host.read_output("out1"))
        assert np.array_equal(sent, host.sent_frame("out1"))
        assert got[0, 0, 0] == pytest.approx(0.5)                           # flat2's on air


def test_an_instance_the_window_watches_runs_with_what_feeds_it(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        host.watch(["probe3"])
        assert {"dial3", "probe3"} <= frame(host, 0.1)
        host.watch([])
        assert not {"dial3", "probe3"} & frame(host, 0.2)


def test_reading_an_idle_instance_runs_it_and_its_chain_once_for_that_frame(ctx):
    with make_host(ctx) as host:
        host.load_patch(RIG)
        frame(host, 1.5)
        runs = host.status()["runs"]["dial3"]
        assert host.read_output("probe3")[0, 0, 0] == pytest.approx(15.0)   # where it is now
        host.read_output("probe3")
        assert host.status()["runs"]["dial3"] == runs + 1
        assert "dial3" not in host.status()["ran"]                          # an inspection, not on air

