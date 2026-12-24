"""Feedback wires that cost only what is read (graph.py; scoobiekw/MagicLumenSynth#885, #886).

A feedback wire carries the frame before. An Effect such a wire leaves may be at rest or hold: the
wire then carries what the Effect passed on, or the picture it kept, still one frame late, also on
the frame it comes back. A Matrix draws an output only while something that runs reads it, and a
feedback wire is copied only while the instance it comes into reads it at such an output; the
first frame that reads it again shows the frame before, not one from before the gap.

Each test counts frames or follows a level set by hand round a loop, so a wire a frame early, a
frame more late, or stale, shows as a wrong number. Through the headless Host; the GL tests skip
without an OpenGL 3.3 context."""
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


def frame(host, n):
    host.set_time(n / 10)
    host.run_frame()


def level(host, iid, port=None):
    """An output's first channel at one pixel (the pictures here are flat)."""
    return float(host.read_output(iid, port)[2, 3, 0])


def runs(host, iid):
    return host.status()["runs"].get(iid, 0)


# ------------------------------------------------------------------ an Effect a feedback wire leaves
def loop_through(effect, params):
    """count1 adds 1 to what comes back round the loop through `effect`: count1 is first in the
    patch, so the wire back into it is the feedback wire, and it leaves the Effect."""
    return {"format": 2,
            "instances": [{"id": "count1", "module": "accumulate"},
                          {"id": "fx", "module": effect, "params": params},
                          {"id": "out1", "module": "video_out"}],
            "wires": [wire("count1.sum", "fx.picture"), wire("fx.picture", "count1.source"),
                      wire("count1.sum", "out1.picture")]}


def test_a_blur_at_amount_0_on_a_feedback_wire_isnt_drawn_and_the_wire_stays_one_frame_late(ctx):
    """A flat picture blurred is itself, so the loop counts frames whatever the Amount. At rest
    the Blur passes the count on undrawn; coming back from rest and going to it, the wire carries
    what the Blur showed the frame before (what it passed on, then what it drew): a wire that took
    the Blur's own, stale, picture on the frame it came back would count from there again."""
    amounts = [0.0, 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
    with make_host(ctx) as host:
        host.load_patch(loop_through("blur", {"amount": 0.0}))
        fx = host.graph.instances["fx"]
        assert host.graph.feedback == {("count1", "source")}
        counts, drew = [], []
        for n, amount in enumerate(amounts, 1):
            host.apply_control_message("/lumensynth/fx/amount/now", [amount])
            before = runs(host, "fx"), host.graph.pre_runs.get("fx", 0)
            frame(host, n)
            assert host.graph.resting(fx) == (amount == 0.0)
            drew.append((runs(host, "fx") - before[0], host.graph.pre_runs.get("fx", 0) > before[1]))
            counts.append(level(host, "count1"))
        assert drew == [(int(amount > 0), amount > 0) for amount in amounts]    # at rest: no pass, none before it
        np.testing.assert_allclose(counts, range(1, len(amounts) + 1), rtol=1e-3)


def mixes(ctx, values, always_drawn):
    """count1's level on each frame of loop_through a Luma key, its Mix set to each of `values` in
    turn, with how many passes the Luma key ran. always_drawn: its Matte is read, so it is never
    at rest (as every Effect on a feedback wire was before #885)."""
    with make_host(ctx) as host:
        host.load_patch(loop_through("luma_key", {"white": True, "mix": values[0]}))
        if always_drawn:
            host.read_output("fx", "matte")
        start, out = runs(host, "fx"), []
        for n, mix in enumerate(values, 1):
            host.apply_control_message("/lumensynth/fx/mix/now", [mix])
            frame(host, n)
            out.append(level(host, "count1"))
        return out, runs(host, "fx") - start


def test_an_effect_at_mix_0_on_a_feedback_wire_carries_what_it_would_have_drawn(ctx):
    """The same loop with the Effect drawn on every frame, and with it at rest at Mix 0: the
    count is the same on every frame, through rest, back from it and to it again. (White keyed
    out, the wet picture is nothing, so a frame at Mix 0.5 halves what comes back.)"""
    values = [0.0, 0.0, 0.5, 0.5, 0.0, 0.0, 1.0, 0.0, 0.5, 0.0, 0.0]
    drawn_always, passes = mixes(ctx, values, always_drawn=True)
    rested, passes_rested = mixes(ctx, values, always_drawn=False)
    assert rested == drawn_always
    assert passes == len(values) and passes_rested == sum(mix > 0 for mix in values)
    # count1 = what came back + 1, and what comes back is last frame's count x (1 - last frame's Mix)
    expected, back = [], 0.0
    for mix in values:
        expected.append(back + 1.0)
        back = expected[-1] * (1.0 - mix)
    np.testing.assert_allclose(rested, expected, rtol=1e-5)


def test_an_effect_whose_feedback_wire_comes_into_a_bypassed_instance_still_draws(ctx):
    """What reads a bypassed instance reads through it, over the feedback wire too: with the Effect
    at rest as well that could be the reader's own frame as it draws it."""
    with make_host(ctx) as host:
        host.load_patch(loop_through("color", {"mix": 0.0}))
        fx = host.graph.instances["fx"]
        frame(host, 1)
        assert host.graph.resting(fx)
        host.apply_control_message("/lumensynth/count1/bypass", [1])
        before = runs(host, "fx")
        frame(host, 2)
        assert not host.graph.resting(fx) and runs(host, "fx") == before + 1
        host.apply_control_message("/lumensynth/count1/bypass", [0])
        frame(host, 3)
        assert host.graph.resting(fx)


def test_an_effect_a_feedback_wire_comes_into_is_never_at_rest_nor_holds(ctx):
    """It reads last frame's copy, which nothing may read through and no hold key tells apart."""
    patch = {"format": 2,
             "instances": [{"id": "fx", "module": "color", "params": {"mix": 0.0}},
                           {"id": "count1", "module": "accumulate"},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("count1.sum", "fx.picture"), wire("fx.picture", "count1.source"),
                       wire("count1.sum", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert host.graph.feedback == {("fx", "picture")}
        for n in range(1, 5):
            before = runs(host, "fx")
            frame(host, n)
            assert not host.graph.resting(host.graph.instances["fx"]) and runs(host, "fx") == before + 1
            assert level(host, "count1") == n


def test_an_effect_at_rest_whose_input_is_cut_to_nothing_still_shows_the_frame_before_on_its_wire(ctx):
    """A Bus router cuts the resting Effect's input to an empty input: the feedback wire that
    leaves the Effect carries the picture of the frame before on that frame, and nothing from the
    next, as it would with the Effect drawn."""
    patch = {"format": 2,
             "instances": [{"id": "mx", "module": "matrix", "params": {"output1": 1, "output2": 2, "quantize": "immediate"}},
                           {"id": "flat1", "module": "flat", "params": {"level": 0.0}},
                           {"id": "count1", "module": "accumulate"},
                           {"id": "gate", "module": "router",
                            "params": {"program": 1, "quantize": "immediate", "keep_preview": False}},
                           {"id": "fx", "module": "color", "params": {"mix": 0.0}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("flat1.picture", "mx.input1"), wire("fx.picture", "mx.input2"),
                       wire("mx.output1", "count1.source"), wire("count1.sum", "gate.input1"),
                       wire("gate.program", "fx.picture"), wire("mx.output2", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert host.graph.feedback == {("mx", "input2")}
        shown = []
        for n, program in enumerate([1, 1, 1, 2, 2, 1, 1], 1):         # the gate's input 2 is empty
            host.apply_control_message("/lumensynth/gate/program", [program])
            set_level(host, n)
            before = runs(host, "fx")
            frame(host, n)
            assert host.graph.resting(host.graph.instances["fx"]) and runs(host, "fx") == before
            shown.append(level(host, "mx", "output2"))
        assert shown == [0.0, 1 + 1, 2 + 1, 3 + 1, 0.0, 0.0, 6 + 1]


def inverted(ctx, steps):
    """What a Matrix's Re-entry shows on each frame: black, inverted to white by a Color that the
    feedback wire leaves, the Color's Mix and Bypass set to each of `steps` in turn."""
    patch = {"format": 2,
             "instances": [{"id": "mx", "module": "matrix", "params": {"output1": 1, "output2": 2}},
                           {"id": "flat1", "module": "flat", "params": {"level": 0.0}},
                           {"id": "inv", "module": "color", "params": {"invert": True}},
                           {"id": "out1", "module": "video_out"},
                           {"id": "out2", "module": "video_out", "params": {"sender": "two"}}],
             "wires": [wire("flat1.picture", "mx.input1"), wire("inv.picture", "mx.input2"),
                       wire("mx.output1", "inv.picture"), wire("mx.output2", "out1.picture"),
                       wire("inv.picture", "out2.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert host.graph.feedback == {("mx", "input2")}
        shown = []
        for n, (mix, bypass) in enumerate(steps, 1):
            host.apply_control_message("/lumensynth/inv/mix/now", [mix])
            host.apply_control_message("/lumensynth/inv/bypass", [bypass])
            frame(host, n)
            shown.append(round(level(host, "mx", "output2"), 3))
        return shown


def test_a_bypass_on_a_feedback_wire_plays_as_it_did(ctx):
    """Not changed by #885: the frame a module a feedback wire leaves is bypassed, the wire carries
    what the bypass passes on (the black of the frame before, a frame sooner than the white the
    module showed), and the frame the bypass comes off, the module's own picture from before it
    (white)."""
    steps = [(1.0, 0), (1.0, 0), (1.0, 1), (1.0, 1), (1.0, 0), (1.0, 0)]
    assert inverted(ctx, steps) == [0.0, 1.0, 0.0, 0.0, 1.0, 1.0]


def test_a_bypass_let_go_on_an_effect_that_was_at_rest_carries_what_it_passed_on(ctx):
    """At rest, the Effect's own wire holds a picture from before it rested (here, the white it
    drew at Mix 1): bypassed from rest and let go at Mix 1 again, the feedback wire carries on
    that frame what was passed on the frame before (black), and the white only the frame after."""
    steps = [(1.0, 0), (1.0, 0), (0.0, 0), (0.0, 1), (0.0, 1), (1.0, 0), (1.0, 0)]
    assert inverted(ctx, steps) == [0.0, 1.0, 1.0, 0.0, 0.0, 0.0, 1.0]


def test_a_feedback_back_from_mix_0_on_a_feedback_wire_starts_with_no_trails(ctx):
    """An Effect with a memory, a feedback wire leaving it: trails of red (decay 0: they never
    fade) at Mix 1; at Mix 0 it isn't drawn and the source turns blue; back at Mix 1 the trails
    start empty, and the Re-entry shows blue alone on that frame (what was passed on) and on the
    next (what the Feedback drew): no red from before the rest on either."""
    patch = {"format": 2,
             "instances": [{"id": "mx", "module": "matrix", "params": {"output1": 1, "output2": 2}},
                           {"id": "red", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "fx", "module": "feedback", "params": {"decay": 0.0, "combine": "max", "mix": 1.0}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("red.picture", "mx.input1"), wire("fx.picture", "mx.input2"),
                       wire("mx.output1", "fx.picture"), wire("mx.output2", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert host.graph.feedback == {("mx", "input2")}

        def at(seconds):
            host.set_time(seconds)
            host.run_frame()
            return host.read_output("mx", "output2")

        for k in range(1, 6):
            shown = at(k / 10)
        assert shown[..., 0].min() > 0.9                                    # red in the trails, and on the wire
        host.apply_control_message("/lumensynth/fx/mix", [0.0])
        at(5.0)
        before = runs(host, "fx")
        at(5.1)
        host.apply_control_message("/lumensynth/red/r", [0.0])
        host.apply_control_message("/lumensynth/red/b", [1.0])
        at(10.0)                                                            # (past the swatch's glides)
        shown = at(10.1)
        assert runs(host, "fx") == before and host.graph.resting(host.graph.instances["fx"])
        assert shown[..., 0].max() < 0.01 and shown[..., 2].min() > 0.9     # at rest: blue, a frame late
        host.apply_control_message("/lumensynth/fx/mix", [1.0])
        for seconds in (15.0, 15.1):
            shown = at(seconds)
            assert shown[..., 0].max() < 0.01 and shown[..., 2].min() > 0.9
        assert runs(host, "fx") == before + 2
        out = host.read_output("fx")
        assert out[..., 0].max() < 0.01 and out[..., 2].min() > 0.9         # blue alone: no red trail


# ------------------------------------------------------------------ holding on a feedback wire
def re_entry(extra=(), extra_wires=(), **matrix):
    """A Matrix first in the patch, so the wire back into it is the feedback wire (a Re-entry, as
    the Performance instrument's): its output 1 feeds geo1 and then count1 (+1), whose picture
    comes back into its input 2; its output 2 goes to a picker (a Bus router whose Preview only
    selects), on whose Program is the Output. geo1 flips the picture, so it has one of its own
    to keep: a Geometry that changes nothing may be at rest instead (scoobiekw/MagicLumenSynth#887)."""
    params = {"output1": 1, "output2": 2, "quantize": "immediate", **matrix}
    return {"format": 2,
            "instances": [{"id": "mx", "module": "matrix", "params": params},
                          {"id": "flat1", "module": "flat", "params": {"level": 0.0}},
                          {"id": "geo1", "module": "geometry", "params": {"flip_h": True}},
                          {"id": "count1", "module": "accumulate"},
                          {"id": "pick", "module": "router",
                           "params": {"program": 1, "quantize": "immediate", "keep_preview": False}},
                          {"id": "out1", "module": "video_out"},
                          {"id": "out2", "module": "video_out", "params": {"sender": "two"}}, *extra],
            "wires": [wire("flat1.picture", "mx.input1"), wire("count1.sum", "mx.input2"),
                      wire("mx.output1", "geo1.picture"), wire("geo1.picture", "count1.source"),
                      wire("flat1.picture", "pick.input1"), wire("mx.output2", "pick.input2"),
                      wire("pick.program", "out1.picture"), wire("count1.sum", "out2.picture"), *extra_wires]}


def set_level(host, value):
    host.apply_control_message("/lumensynth/flat1/level/now", [float(value)])


def picked(host):
    """The level on the picker's Program: what the Output sends, before it is encoded."""
    return level(host, "pick", "program")


def test_a_module_a_feedback_wire_leaves_holds_while_nothing_moves_and_the_wire_follows_a_frame_late(ctx):
    """count1's picture goes back into the Matrix: with the level still it holds (and geo1 before
    it), the Re-entry showing its picture; a new level is on count1 that frame and on the
    Re-entry the frame after."""
    with make_host(ctx) as host:
        host.load_patch(re_entry())
        assert host.graph.feedback == {("mx", "input2")}
        host.apply_control_message("/lumensynth/pick/program", [2])     # the Re-entry on the Output
        set_level(host, 2)
        frame(host, 1)
        assert (level(host, "count1"), picked(host)) == (3.0, 0.0)       # nothing came back yet
        for n in (2, 3, 4):
            before = runs(host, "count1")
            frame(host, n)
            assert {"flat1", "geo1", "count1"} <= host.graph.held and runs(host, "count1") == before
            assert (level(host, "count1"), picked(host)) == (3.0, 3.0)
        set_level(host, 5)
        frame(host, 5)
        assert "count1" not in host.graph.held
        assert (level(host, "count1"), picked(host)) == (6.0, 3.0)       # the wire: the frame before
        frame(host, 6)
        assert (level(host, "count1"), picked(host)) == (6.0, 6.0)
        assert "count1" in host.graph.held


# ------------------------------------------------------------------ what is read
def copies(host):
    """How many times a feedback wire's picture has been copied (the warm-up copies each once)."""
    return sum(host.graph.copies.values())


def drawn(host, iid, port):
    """How many times a Matrix's own pass has drawn its output `port`."""
    return host.graph.port_runs.get((iid, port), 0)


def test_a_matrix_output_nothing_running_reads_isnt_drawn_nor_its_feedback_wire_copied(ctx):
    """The picker shows its input 1: nothing reads the Matrix's output 2, which shows the
    Re-entry, so the Matrix has no pass and the wire isn't copied. Turned to input 2, the picker
    shows on that frame what count1 drew the frame before, and so on each frame after."""
    with make_host(ctx) as host:
        host.load_patch(re_entry())
        passes, kept, was = runs(host, "mx"), copies(host), drawn(host, "mx", "output2")
        for n in (1, 2, 3):
            set_level(host, n)
            frame(host, n)
            assert picked(host) == n                             # flat1, by the picker's input 1
        assert (runs(host, "mx"), copies(host), drawn(host, "mx", "output2")) == (passes, kept, was)
        host.apply_control_message("/lumensynth/pick/program", [2])
        for n in (4, 5, 6):
            set_level(host, n)
            frame(host, n)
            assert level(host, "count1") == n + 1
            assert picked(host) == (n - 1) + 1                   # count1's, the frame before
        assert (runs(host, "mx"), copies(host), drawn(host, "mx", "output2")) == (passes + 3, kept + 3, was + 3)


def test_a_feedback_wire_read_again_after_a_gap_carries_the_frame_before_not_the_one_before_the_gap(ctx):
    with make_host(ctx) as host:
        host.load_patch(re_entry())
        shown = []
        for n, program in enumerate([2, 2, 1, 1, 1, 2, 2, 1, 2], 1):
            host.apply_control_message("/lumensynth/pick/program", [program])
            set_level(host, n)
            before = copies(host)
            frame(host, n)
            assert copies(host) - before == (program == 2)
            shown.append(picked(host))
        # on input 1 the level itself; on the Re-entry, count1's picture of the frame before: that level + 1
        assert shown == [0.0, 1 + 1, 3, 4, 5, 5 + 1, 6 + 1, 8, 8 + 1]


def test_a_cut_made_while_its_router_was_idle_is_what_the_feedback_wire_shows_when_it_is_read_again(ctx):
    """The Re-entry leaves a Bus router (as the Performance instrument's FX return): what the wire
    carries is what that router cuts to now, so a cut made while nothing read the Re-entry shows
    on the first frame that reads it again, not the input it was on before."""
    patch = {"format": 2,
             "instances": [{"id": "mx", "module": "matrix", "params": {"output1": 1, "output2": 2, "quantize": "immediate"}},
                           {"id": "flat1", "module": "flat", "params": {"level": 0.0}},
                           {"id": "one", "module": "accumulate"},
                           {"id": "ten", "module": "accumulate", "params": {"add": 10}},
                           {"id": "chain", "module": "router",
                            "params": {"program": 1, "quantize": "immediate", "keep_preview": False}},
                           {"id": "pick", "module": "router",
                            "params": {"program": 2, "quantize": "immediate", "keep_preview": False}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("flat1.picture", "mx.input1"), wire("chain.program", "mx.input2"),
                       wire("mx.output1", "one.source"), wire("mx.output1", "ten.source"),
                       wire("one.sum", "chain.input1"), wire("ten.sum", "chain.input2"),
                       wire("flat1.picture", "pick.input1"), wire("mx.output2", "pick.input2"),
                       wire("pick.program", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert host.graph.feedback == {("mx", "input2")}
        shown = []
        for n, (program, chain) in enumerate([(2, 1), (2, 1), (1, 1), (1, 2), (2, 2), (2, 2)], 1):
            host.apply_control_message("/lumensynth/pick/program", [program])
            host.apply_control_message("/lumensynth/chain/program", [chain])
            set_level(host, n)
            frame(host, n)
            assert ("chain" in host.status()["ran"]) == (program == 2)
            shown.append(picked(host))
        # the Re-entry: `one` of the frame before (its level + 1); off it, the level; back on it with
        # the chain on `ten`, which hasn't drawn yet, nothing, then `ten` of the frame before (+ 10)
        assert shown == [0.0, 1 + 1, 3, 4, 0.0, 5 + 10]


def test_a_matrix_output_that_shows_another_kind_is_drawn_only_while_it_is_read(ctx):
    """Not only a Re-entry: a Matrix turns a phase into its picture in its own pass, which it
    needn't while nothing reads that output; held, it draws once more on the frame it is read."""
    patch = {"format": 2,
             "instances": [{"id": "p", "module": "pattern"}, {"id": "flat1", "module": "flat"},
                           {"id": "mx", "module": "matrix", "params": {"output1": 1, "output2": 2, "output3": 1}},
                           {"id": "pick", "module": "router",
                            "params": {"program": 1, "quantize": "immediate", "keep_preview": False}},
                           {"id": "out1", "module": "video_out"},
                           {"id": "out2", "module": "video_out", "params": {"sender": "two"}}],
             "wires": [wire("p.phase", "mx.input1"), wire("flat1.picture", "mx.input2"),
                       wire("mx.output1", "pick.input2"), wire("mx.output2", "pick.input1"),
                       wire("pick.program", "out1.picture"), wire("mx.output3", "out2.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        was = drawn(host, "mx", "output1"), drawn(host, "mx", "output3")
        frame(host, 1)
        frame(host, 2)
        assert (drawn(host, "mx", "output1"), drawn(host, "mx", "output3")) == (was[0], was[1] + 1)   # 3: once, then held
        assert "mx" in host.graph.held
        host.apply_control_message("/lumensynth/pick/program", [2])
        frame(host, 3)
        assert drawn(host, "mx", "output1") == was[0] + 1
        shown = host.read_output("pick", "program")
        assert shown[..., :3].max() > 0.0 and np.array_equal(shown, host.read_output("mx", "output3"))
        frame(host, 4)
        assert drawn(host, "mx", "output1") == was[0] + 1 and "mx" in host.graph.held


def test_a_matrix_output_read_only_on_the_previews_frames_doesnt_stop_the_matrix_holding(ctx, tmp_path):
    """At a Quality that runs previews every other frame, the outputs read change from frame to
    frame: a Matrix that may hold draws the previewed output once and then holds, as do the
    modules after it."""
    patch = {"format": 2,
             "instances": [{"id": "p", "module": "pattern"},
                           {"id": "mx", "module": "matrix", "params": {"output1": 1, "output2": 1}},
                           {"id": "geo1", "module": "geometry"},
                           {"id": "out1", "module": "video_out"},
                           {"id": "view1", "module": "viewer", "params": {"follows": "its_wire"}}],
             "wires": [wire("p.phase", "mx.input1"), wire("mx.output2", "geo1.picture"),
                       wire("geo1.picture", "out1.picture"), wire("mx.output1", "view1.picture")]}
    with Host((8, 6), ctx=ctx, folder=str(tmp_path), module_dirs=[MODULES_DIR, TEST_MODULES],
              senders=lambda system, name: Sender()) as host:
        host.set_quality({"level": "low"})
        host.load_patch(patch)
        host.watch(["view1"])
        for n in (1, 2):
            frame(host, n)
        assert host.graph.preview_every == 2
        before = runs(host, "mx"), runs(host, "geo1"), drawn(host, "mx", "output1")
        for n in range(3, 9):
            frame(host, n)
        assert (runs(host, "mx"), runs(host, "geo1"), drawn(host, "mx", "output1")) == before
        assert np.array_equal(host.read_output("mx", "output1"), host.read_output("mx", "output2"))


def test_a_viewer_reads_a_matrix_output_only_while_it_is_shown(ctx):
    """A Viewer on the Matrix's output 3, which shows the Re-entry: nothing draws it until the
    window shows the Viewer, and then it shows the frame before, as the Output would."""
    patch = re_entry(extra=[{"id": "view1", "module": "viewer", "params": {"follows": "its_wire"}}],
                     extra_wires=[wire("mx.output3", "view1.picture")], output3=2)
    with make_host(ctx) as host:
        host.load_patch(patch)
        was, kept = drawn(host, "mx", "output3"), copies(host)
        for n in (1, 2, 3):
            set_level(host, n)
            frame(host, n)
        assert (drawn(host, "mx", "output3"), copies(host)) == (was, kept)
        host.watch(["view1"])
        set_level(host, 4)
        frame(host, 4)
        assert (drawn(host, "mx", "output3"), copies(host)) == (was + 1, kept + 1)
        assert level(host, "mx", "output3") == 3 + 1 and drawn(host, "mx", "output3") == was + 1
        host.watch([])
        frame(host, 5)
        assert (drawn(host, "mx", "output3"), copies(host)) == (was + 1, kept + 1)


def test_a_bus_routers_preview_that_only_selects_still_shows_a_feedback_wire_a_frame_late(ctx):
    """A Bus router with Keep Preview off doesn't read its Preview input for itself (on_air.py:
    what reads its Preview bus does), but its pass draws both buses: a feedback wire lined up on
    Preview is copied for it, so a Viewer on that bus shows the frame before, not a copy left from
    whenever the wire was last on Program."""
    patch = {"format": 2,
             "instances": [{"id": "pick", "module": "router",
                            "params": {"program": 1, "preview": 2, "quantize": "immediate", "keep_preview": False}},
                           {"id": "flat1", "module": "flat", "params": {"level": 0.0}},
                           {"id": "count1", "module": "accumulate"},
                           {"id": "out1", "module": "video_out"},
                           {"id": "view1", "module": "viewer", "params": {"follows": "its_wire"}}],
             "wires": [wire("flat1.picture", "pick.input1"), wire("count1.sum", "pick.input2"),
                       wire("pick.program", "count1.source"), wire("count1.sum", "out1.picture"),
                       wire("pick.preview", "view1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert host.graph.feedback == {("pick", "input2")}
        for n in (1, 2, 3):
            set_level(host, n)
            frame(host, n)
        host.watch(["view1"])
        for n in (4, 5):
            set_level(host, n)
            frame(host, n)
            assert level(host, "pick", "preview") == (n - 1) + 1       # count1's, the frame before


def test_an_output_nobody_read_is_drawn_when_it_is_read_after_the_frame_and_is_then_this_frames(ctx):
    """read() (the page's thumbnails, these tests) of a Matrix output nothing running read: the
    Matrix draws it then. Its feedback wire wasn't copied before the frame, and what it leaves
    has run since, so it shows this frame's picture; an output that was read during the frame
    shows the frame before, read or inspected as often as you like."""
    with make_host(ctx) as host:
        host.load_patch(re_entry())
        for n in (1, 2, 3):
            set_level(host, n)
            frame(host, n)
        was = drawn(host, "mx", "output2")
        assert level(host, "mx", "output2") == 3 + 1                   # count1's, as it is now
        assert level(host, "mx", "output2") == 3 + 1 and drawn(host, "mx", "output2") == was + 1   # drawn once
        host.apply_control_message("/lumensynth/pick/program", [2])
        set_level(host, 4)
        frame(host, 4)
        assert level(host, "mx", "output2") == 3 + 1 and level(host, "count1") == 4 + 1   # read in the frame
        assert drawn(host, "mx", "output2") == was + 2
