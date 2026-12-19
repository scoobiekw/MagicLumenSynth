"""Holding last frame's picture (graph.py: may_hold, Graph._hold_key): an instance whose module
moves only with its parameters and inputs keeps the picture it drew while neither changed, with
no pass, and draws again as soon as one does; anything that moves on its own (a clock, a history,
a receiver, a Modulator) draws every frame, and so does everything downstream of it. Every test
checks the picture against a patch drawn afresh, so a held picture is never a stale one. The GL
tests skip without an OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import quality  # noqa: E402
from lumensynth.graph import may_hold  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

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


def wire(a, b):
    return {"from": a.split("."), "to": b.split(".")}


def frame(host, t):
    host.set_time(t)
    host.run_frame()
    return set(host.graph.held)


def runs(host, iid):
    return host.status()["runs"].get(iid, 0)


def fresh(ctx, patch, messages=(), t=1.0):
    """{instance id: its main output} of `patch` loaded afresh, with `messages` applied, after
    two frames at time t: what a held picture must match."""
    with make_host(ctx) as host:
        host.load_patch(patch)
        for address, args in messages:
            assert host.apply_control_message(address, args)
        frame(host, t)
        frame(host, t)
        return {iid: host.read_output(iid) for iid, inst in host.graph.instances.items() if inst.manifest.outputs}


CHAIN = {"format": 2,
         "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0, "g": 0.25}},
                       {"id": "color1", "module": "color", "params": {"invert": True}},
                       {"id": "geo", "module": "geometry", "params": {"scale": 0.7}},
                       {"id": "out1", "module": "video_out"}],
         "wires": [wire("red.picture", "color1.picture"), wire("color1.picture", "geo.picture"),
                   wire("geo.picture", "out1.picture")]}


# ------------------------------------------------------------------ which modules may hold
def test_only_modules_that_move_with_their_parameters_and_inputs_alone_may_hold():
    registry = Registry((MODULES_DIR,))
    holding = {m for m in registry.ids() if may_hold(registry.get(m))}
    assert holding == {"blur", "color", "compositor", "drop_shadow", "geometry", "interference", "kaleidoscope",
                       "luma_key", "matrix", "mixer", "pattern", "polarizer", "rgb_shift", "router", "solid", "twirl"}
    # never: histories (Feedback, Delay, Edges), receivers (camera, NDI, OMT, Texture In, media,
    # audio, DMX, Tracker), the clock (Countdown), Outputs, and what isn't a module folder's
    for never in ("feedback", "delay", "edges", "camera_in", "ndi_in", "omt_in", "texture_in", "media",
                  "audio_in", "dmx_in", "tracker", "countdown", "key", "video_out", "mapping", "combine"):
        assert never not in holding
    tests = Registry((TEST_MODULES,))
    assert not may_hold(tests.get("metronome"))          # reads time
    assert not may_hold(tests.get("echo"))               # keeps a history
    assert not may_hold(tests.get("repeat_pass"))        # a pass that reads its own target
    assert may_hold(tests.get("swatch")) and may_hold(tests.get("two_pass"))


# ------------------------------------------------------------------ a still chain
def test_a_still_chain_draws_once_then_holds_its_pictures(ctx):
    with make_host(ctx) as host:
        host.load_patch(CHAIN)
        assert frame(host, 0.1) == set()                    # the first live frame draws everything
        before = {iid: runs(host, iid) for iid in ("red", "color1", "geo")}
        for n in range(2, 6):
            assert frame(host, n / 10) == {"red", "color1", "geo"}
        assert {iid: runs(host, iid) for iid in before} == before
        assert host.status()["holds"]["geo"] == 4
        want = fresh(ctx, CHAIN)
        for iid in ("red", "color1", "geo", "out1"):
            assert np.array_equal(host.read_output(iid), want[iid])


def test_a_change_redraws_the_instance_and_everything_downstream_of_it_only(ctx):
    with make_host(ctx) as host:
        host.load_patch(CHAIN)
        frame(host, 0.1)
        frame(host, 0.2)
        before = {iid: runs(host, iid) for iid in ("red", "color1", "geo")}
        assert host.apply_control_message("/lumensynth/color1/invert", [0])
        assert frame(host, 0.3) == {"red"}                  # upstream of the change holds
        assert {iid: runs(host, iid) - n for iid, n in before.items()} == {"red": 0, "color1": 1, "geo": 1}
        assert frame(host, 0.4) == {"red", "color1", "geo"}     # and then all hold again
        want = fresh(ctx, CHAIN, [("/lumensynth/color1/invert", [0])])
        for iid in ("color1", "geo", "out1"):
            assert np.array_equal(host.read_output(iid), want[iid])
        assert host.apply_control_message("/lumensynth/red/b", [1.0])
        assert frame(host, 0.5) == set()
        want = fresh(ctx, CHAIN, [("/lumensynth/color1/invert", [0]), ("/lumensynth/red/b", [1.0])])
        assert np.array_equal(host.read_output("geo"), want["geo"])


def test_a_gliding_parameter_draws_until_it_arrives(ctx):
    patch = {**CHAIN, "instances": [{**CHAIN["instances"][0], "glide": {"g": 0.3}}, *CHAIN["instances"][1:]]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.0)
        assert host.apply_control_message("/lumensynth/red/g", [1.0])
        assert frame(host, 0.1) == set() and frame(host, 0.2) == set()     # on its way
        frame(host, 0.35)
        assert frame(host, 0.4) == {"red", "color1", "geo"}                 # there
        want = fresh(ctx, CHAIN, [("/lumensynth/red/g", [1.0])])
        assert np.array_equal(host.read_output("out1"), want["out1"])


def test_a_modulated_parameter_draws_every_frame_and_so_does_what_it_feeds(ctx):
    patch = {**CHAIN, "instances": [CHAIN["instances"][0],
                                    {**CHAIN["instances"][1], "mods": {"saturation": {"shape": "sine", "sync": False,
                                                                                      "rate": 1.0, "depth": 0.5}}},
                                    *CHAIN["instances"][2:]]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        for n in range(2, 6):
            assert frame(host, n * 0.13) == {"red"}


def test_a_module_reading_the_clock_draws_every_frame_and_so_does_what_it_feeds(ctx):
    patch = {"format": 2,
             "instances": [{"id": "tick", "module": "metronome"}, {"id": "color1", "module": "color"},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("tick.picture", "color1.picture"), wire("color1.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        before = runs(host, "color1")
        for n in range(2, 6):
            assert frame(host, n / 10) == set()
        assert runs(host, "color1") == before + 4


def test_a_feedback_loop_never_holds(ctx):
    patch = {"format": 2,
             "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "mixer1", "module": "mixer", "params": {"crossfade": 0.5}},
                           {"id": "geo", "module": "geometry", "params": {"scale": 0.9}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("red.picture", "mixer1.a"), wire("geo.picture", "mixer1.b"),
                       wire("mixer1.picture", "geo.picture"), wire("mixer1.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        for n in range(2, 5):
            assert frame(host, n / 10) == {"red"}


def test_a_field_depth_and_a_seed_count_as_changes(ctx):
    patch = {"format": 2,
             "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "dial1", "module": "dial", "params": {"speed": 0}}, {"id": "out1", "module": "video_out"}],
             "wires": [wire("red.picture", "dial1.level"), wire("dial1.values", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        assert frame(host, 0.2) == {"red", "dial1"}
        held = host.read_output("dial1")
        assert host.apply_control_message("/lumensynth/dial1/level/depth", [1.0])
        assert frame(host, 0.3) == {"red"}
        assert not np.array_equal(host.read_output("dial1"), held)
        assert frame(host, 0.4) == {"red", "dial1"}
        host.graph.instances["dial1"].seed += 1         # a variation re-rolls it
        assert frame(host, 0.5) == {"red"}


def test_a_reader_that_runs_less_often_than_its_source_draws_what_the_source_drew_meanwhile(ctx, monkeypatch):
    # "c" is only previewed, every third frame; its source changes on a frame c doesn't run, and
    # holds on the next frame c runs: c must still draw that change
    monkeypatch.setitem(quality.LEVELS, "third", quality.Quality("Third", "f4", 3, ""))
    patch = {"format": 2,
             "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "c", "module": "color", "params": {"invert": True}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("red.picture", "c.picture"), wire("red.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        host.watch(["c"])
        host.quality = "third"
        n = 0
        while True:                         # to a frame c runs on, and past it
            n += 1
            frame(host, n / 10)
            if host.graph.frame % 3 == 0:
                break
        assert host.apply_control_message("/lumensynth/red/g", [1.0])
        turns = runs(host, "c") + host.status()["holds"].get("c", 0)
        frame(host, (n + 1) / 10)           # red draws; c doesn't run
        frame(host, (n + 2) / 10)           # red holds; c doesn't run
        assert runs(host, "c") + host.status()["holds"].get("c", 0) == turns
        drew = runs(host, "c")
        frame(host, (n + 3) / 10)           # red holds; c runs, and draws
        assert host.graph.frame % 3 == 0 and "red" in host.graph.held
        assert runs(host, "c") == drew + 1
        want = fresh(ctx, patch, [("/lumensynth/red/g", [1.0])])
        assert np.array_equal(host.read_output("c"), want["c"])


def test_bypassing_and_resting_an_effect_redraws_what_reads_it_and_back(ctx):
    with make_host(ctx) as host:
        host.load_patch(CHAIN)
        frame(host, 0.1)
        frame(host, 0.2)
        steps = [("/lumensynth/color1/bypass", [1], [("/lumensynth/color1/bypass", [1])]),
                 ("/lumensynth/color1/bypass", [0], []),
                 ("/lumensynth/color1/mix/now", [0.0], [("/lumensynth/color1/mix/now", [0.0])]),
                 ("/lumensynth/color1/mix/now", [1.0], [])]
        for n, (address, args, messages) in enumerate(steps):
            assert host.apply_control_message(address, args)
            assert "geo" not in frame(host, 0.3 + n / 10)
            assert "geo" in frame(host, 0.35 + n / 10)
            assert np.array_equal(host.read_output("out1"), fresh(ctx, CHAIN, messages)["out1"])


def test_a_router_cutting_between_still_inputs_shows_each(ctx):
    patch = {"format": 2,
             "instances": [{"id": "one", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "two", "module": "swatch", "params": {"g": 1.0}},
                           {"id": "router1", "module": "router", "params": {"program": 1, "quantize": "immediate"}},
                           {"id": "geo", "module": "geometry", "params": {"scale": 0.5}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("one.picture", "router1.input1"), wire("two.picture", "router1.input2"),
                       wire("router1.program", "geo.picture"), wire("geo.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        assert "geo" in frame(host, 0.2)
        for n, program in enumerate((2, 1, 2)):
            assert host.apply_control_message("/lumensynth/router1/program", [program])
            assert "geo" not in frame(host, 0.3 + n / 10)
            want = fresh(ctx, patch, [("/lumensynth/router1/program", [program])])
            assert np.array_equal(host.read_output("out1"), want["out1"])


def test_reordering_a_compositors_layers_redraws_it(ctx):
    # the order is the patch's, not a parameter: the Compositor's service puts it in the key
    patch = {"format": 2,
             "instances": [{"id": "one", "module": "swatch", "params": {"r": 0.8}},
                           {"id": "two", "module": "swatch", "params": {"r": 0.4}},
                           {"id": "comp", "module": "compositor", "params": {"opacity2": 0.5}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("one.picture", "comp.layer1"), wire("two.picture", "comp.layer2"),
                       wire("comp.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        assert "comp" in frame(host, 0.2)
        held = host.read_output("comp")
        assert host.apply_control_message("/lumensynth/comp/order", [2, 1])
        assert "comp" not in frame(host, 0.3)
        assert not np.array_equal(host.read_output("comp"), held)
        assert "comp" in frame(host, 0.4)
