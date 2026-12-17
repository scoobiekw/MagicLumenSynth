"""An Effect at rest (scoobiekw/MagicLumenSynth#541, graph.py): a mixed module whose Mix is 0 shows
its input unchanged, so it isn't drawn; what reads it reads its input, as for Bypass. It still
draws while another of its outputs is read, or its input carries another kind than a picture.
Coming back from Mix 0, an Effect with a memory (Feedback, Delay) starts it empty. A manifest's
"rests" rests it the same way while that parameter is at its low end (a Blur's Amount at 0,
scoobiekw/MagicLumenSynth#589). Through the headless Host; the GL tests skip without an OpenGL 3.3
context."""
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
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402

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


def frame(host, t):
    host.set_time(t)
    host.run_frame()
    return set(host.status()["ran"])


def runs(host, iid):
    return host.status()["runs"].get(iid, 0)


def turns(host, iid):
    """The frames an instance had its turn on: its pass ran, or it held last frame's picture
    (graph.may_hold), rather than passing its input through."""
    status = host.status()
    return status["runs"].get(iid, 0) + status["holds"].get(iid, 0)


def wire(a, b):
    return {"from": a.split("."), "to": b.split(".")}


def chain(effect, params, extra=(), extra_wires=()):
    """A red swatch through `effect` into Video Out."""
    return {"format": 2,
            "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0}},
                          {"id": "fx", "module": effect, "params": params},
                          {"id": "out1", "module": "video_out"}, *extra],
            "wires": [wire("red.picture", "fx.picture"), wire("fx.picture", "out1.picture"), *extra_wires]}


def test_an_effect_at_mix_0_isnt_drawn_and_shows_its_input_untouched(ctx):
    with make_host(ctx) as host:
        host.load_patch(chain("color", {"invert": True, "mix": 0.0}))
        frame(host, 0.1)
        before = runs(host, "fx")
        assert {"red", "out1"} <= frame(host, 0.2)
        frame(host, 0.3)
        assert runs(host, "fx") == before                                   # no pass
        red = host.read_output("red")
        assert np.array_equal(host.read_output("fx"), red)
        assert np.array_equal(host.read_output("out1"), red)               # downstream reads the input's wire
        assert host.apply_control_message("/lumensynth/fx/mix", [1.0])
        frame(host, 5.0)                                                    # (past Mix's glide)
        assert runs(host, "fx") > before
        assert not np.allclose(host.read_output("out1"), red)              # drawn again: inverted


def test_a_mix_on_its_way_to_0_still_draws_until_it_gets_there(ctx):
    with make_host(ctx) as host:
        host.load_patch(chain("color", {"invert": True, "mix": 1.0}))
        frame(host, 0.1)
        host.apply_control_message("/lumensynth/fx/mix", [0.0])
        before = runs(host, "fx")
        frame(host, 0.11)                                                   # gliding: between 1 and 0
        assert runs(host, "fx") == before + 1
        frame(host, 5.0)
        after = runs(host, "fx")
        frame(host, 5.1)
        assert runs(host, "fx") == after                                    # at 0: resting from then on


def test_an_effect_at_mix_0_still_draws_while_another_of_its_outputs_is_read(ctx):
    """Edges at Mix 0 with its Lines wired on: those are still drawn."""
    patch = chain("edges", {"mix": 0.0}, extra=[{"id": "out2", "module": "video_out", "params": {"sender": "two"}}],
                  extra_wires=[wire("fx.lines", "out2.picture")])
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        before = runs(host, "fx")
        frame(host, 0.2)
        assert runs(host, "fx") == before + 1
        assert np.allclose(host.read_output("out1"), host.read_output("red"), atol=1e-3)     # Mix 0: the input


def test_an_effect_at_mix_0_on_another_kind_than_a_picture_still_draws(ctx):
    """Its Mix 0 shows the input read as a picture, which passing the wire on wouldn't."""
    patch = {"format": 2,
             "instances": [{"id": "rings", "module": "pattern", "params": {"pattern": "circles"}},
                           {"id": "fx", "module": "color", "params": {"mix": 0.0}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("rings.phase", "fx.picture"), wire("fx.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        before = turns(host, "fx")
        frame(host, 0.2)
        assert turns(host, "fx") == before + 1             # its pass, or the picture it drew, kept


def test_a_feedback_back_from_mix_0_starts_with_no_trails(ctx):
    """Trails of red (decay 0: they never fade) at Mix 1; at Mix 0 the source turns blue; back at
    Mix 1 the loop starts empty: blue, with no red left from before it rested."""
    with make_host(ctx) as host:
        host.load_patch(chain("feedback", {"decay": 0.0, "combine": "max", "mix": 1.0}))
        for k in range(1, 6):
            frame(host, k / 10)
        assert host.read_output("fx")[..., 0].min() > 0.9                  # red in the loop
        host.apply_control_message("/lumensynth/fx/mix", [0.0])
        frame(host, 5.0)
        frame(host, 5.1)
        host.apply_control_message("/lumensynth/red/r", [0.0])
        host.apply_control_message("/lumensynth/red/b", [1.0])
        frame(host, 10.0)                                                   # (past the swatch's glides)
        before = runs(host, "fx")
        host.apply_control_message("/lumensynth/fx/mix", [1.0])
        frame(host, 15.0)
        assert runs(host, "fx") == before + 1
        out = host.read_output("fx")
        assert out[..., 0].max() < 0.01 and out[..., 2].min() > 0.9         # blue alone: no red trail


def test_a_delay_back_from_mix_0_holds_none_of_the_frames_from_before(ctx):
    with make_host(ctx) as host:
        host.load_patch(chain("delay", {"unit": "frames", "delay": 3, "max_length": 8, "mix": 1.0}))
        for k in range(1, 12):
            frame(host, k / 10)
        ring = host.graph.instances["fx"].histories["record"]
        assert ring.count == 8
        host.apply_control_message("/lumensynth/fx/mix", [0.0])
        frame(host, 5.0)
        frame(host, 5.1)
        assert ring.count == 8                                              # at rest: held, not written
        host.apply_control_message("/lumensynth/red/r", [0.0])
        host.apply_control_message("/lumensynth/red/b", [1.0])
        frame(host, 10.0)
        host.apply_control_message("/lumensynth/fx/mix", [1.0])
        frame(host, 15.0)
        assert host.read_output("fx")[..., 0].max() < 0.01                  # none of the red frames
        assert ring.count == 0                                              # started again
        frame(host, 15.1)
        assert ring.count == 1


def test_the_warm_up_still_draws_an_effect_at_mix_0_once(ctx):
    """So its program is drawn (and the driver has compiled it) before it is first needed."""
    with make_host(ctx) as host:
        host.load_patch(chain("color", {"invert": True, "mix": 0.0}))
        assert runs(host, "fx") >= 1


def test_a_feedback_at_mix_0_with_its_loop_wired_on_still_draws(ctx):
    """Its Loop output carries the trails, which only its pass draws (Delay's Record and Edges'
    Strength the same)."""
    patch = chain("feedback", {"mix": 0.0}, extra=[{"id": "out2", "module": "video_out", "params": {"sender": "two"}}],
                  extra_wires=[wire("fx.loop", "out2.picture")])
    with make_host(ctx) as host:
        host.load_patch(patch)
        for k in range(1, 4):
            frame(host, k / 10)
        assert not host.graph.resting(host.graph.instances["fx"])
        assert host.read_output("fx", "loop")[..., 0].min() > 0.5            # the trails, not black


def test_an_output_read_from_the_page_wakes_an_effect_at_rest(ctx):
    with make_host(ctx) as host:
        host.load_patch(chain("edges", {"mix": 0.0}))
        frame(host, 0.1)
        assert host.graph.resting(host.graph.instances["fx"])
        host.read_output("fx", "lines")
        assert not host.graph.resting(host.graph.instances["fx"])


def test_an_effect_at_mix_0_behind_a_bypass_still_draws(ctx):
    """What it would pass on behind the bypass may be another kind than a picture."""
    patch = {"format": 2,
             "instances": [{"id": "rings", "module": "pattern", "params": {"pattern": "circles"}},
                           {"id": "c0", "module": "color", "params": {"bypass": True}},
                           {"id": "fx", "module": "color", "params": {"mix": 0.0}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("rings.phase", "c0.picture"), wire("c0.picture", "fx.picture"),
                       wire("fx.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        before = turns(host, "fx")
        frame(host, 0.2)
        assert turns(host, "fx") == before + 1             # its pass, or the picture it drew, kept


def test_an_effect_on_a_feedback_loop_isnt_at_rest(ctx):
    """Passed through, the instance after it could read its own frame as it draws it."""
    patch = {"format": 2,
             "instances": [{"id": "fx", "module": "color", "params": {"mix": 0.0}},
                           {"id": "c2", "module": "color", "params": {}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("c2.picture", "fx.picture"), wire("fx.picture", "c2.picture"),
                       wire("c2.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        assert not host.graph.resting(host.graph.instances["fx"])
        assert not host.graph.resting(host.graph.instances["c2"])


def test_a_frozen_delay_back_from_mix_0_records_again(ctx):
    """Starting fresh lets go of Freeze too, so it doesn't hold an empty history."""
    with make_host(ctx) as host:
        host.load_patch(chain("delay", {"unit": "frames", "delay": 1, "max_length": 4, "mix": 1.0}))
        for k in range(1, 6):
            frame(host, k / 10)
        assert host.apply_control_message("/lumensynth/fx/freeze", [1])
        frame(host, 0.6)
        host.apply_control_message("/lumensynth/fx/mix", [0.0])
        frame(host, 5.0)
        host.apply_control_message("/lumensynth/fx/mix", [1.0])
        frame(host, 10.0)
        frame(host, 10.1)
        frame(host, 10.2)
        assert host.graph.instances["fx"].histories["record"].count == 2
        assert host.read_output("fx")[..., 0].min() > 0.9                  # red again, not empty


def test_a_mix_through_0_on_frames_it_isnt_run_still_empties_the_memory(ctx):
    """Off air (nothing reads it but the page, now and then), its Mix goes to 0 and back between
    two looks: it still starts fresh."""
    patch = {"format": 2,
             "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "fx", "module": "feedback", "params": {"decay": 0.0, "combine": "max"}}],
             "wires": [wire("red.picture", "fx.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        for k in range(1, 4):
            frame(host, k / 10)
            host.read_output("fx")
        assert host.read_output("fx")[..., 0].min() > 0.9
        host.apply_control_message("/lumensynth/fx/mix", [0.0])
        frame(host, 5.0)                                                    # not run: off air
        host.apply_control_message("/lumensynth/red/r", [0.0])
        host.apply_control_message("/lumensynth/red/b", [1.0])
        host.apply_control_message("/lumensynth/fx/mix", [1.0])
        frame(host, 10.0)
        assert host.read_output("fx")[..., 0].max() < 0.01                  # no red trail


def test_an_effect_whose_rests_parameter_is_at_its_low_end_isnt_drawn(ctx):
    """A Blur at Amount 0 rests as at Mix 0: no pass, its input on its output; above 0 it draws."""
    with make_host(ctx) as host:
        host.load_patch(chain("blur", {"amount": 0.0}))
        frame(host, 0.1)
        before = runs(host, "fx")
        frame(host, 0.2)
        frame(host, 0.3)
        assert runs(host, "fx") == before                                   # no pass
        assert np.array_equal(host.read_output("out1"), host.read_output("red"))
        assert host.apply_control_message("/lumensynth/fx/amount", [0.5])
        frame(host, 5.0)
        assert runs(host, "fx") > before


@pytest.mark.parametrize("rests, mix, says", [
    ("nothing", True, "rests"),
    ("pick", True, "rests"),             # not a float
    ("amount", False, "rests"),          # not a mixed module
    ("spin", True, "rests"),             # a rate: its low end is a speed, not stillness
])
def test_a_malformed_rests_is_refused_at_load(tmp_path, rests, mix, says):
    raw = {"id": "m", "version": "1.0.0", "inputs": [{"id": "picture", "kind": "picture"}],
           "outputs": [{"id": "picture", "kind": "picture"}],
           "parameters": [{"id": "amount", "type": "float", "range": [0, 1], "default": 0.5},
                          {"id": "pick", "type": "choice", "choices": ["a", "b"], "default": "a"},
                          {"id": "spin", "type": "float", "range": [0, 1], "default": 0, "rate": True}],
           "mix": mix, "rests": rests, "passes": [{"fragment": "m.frag"}]}
    (tmp_path / "manifest.json").write_text(json.dumps(raw))
    (tmp_path / "m.frag").write_text("void main() {}")
    with pytest.raises(ManifestError, match=says):
        load_manifest(tmp_path)
