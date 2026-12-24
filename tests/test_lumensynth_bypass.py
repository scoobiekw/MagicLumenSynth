"""Bypass, unread inputs, previews and Quality (graph.py, on_air.py, quality.py), through the
headless Host: a bypassed instance does no work and passes its main input on untouched; a Mixer
fully on one side, or a Compositor's layer at opacity 0, leaves what feeds the other idle; what
isn't on air runs only while it is shown or lined up on a Bus router's Preview; and the Quality
sets how picture wires are kept and how often previews run. The GL tests skip without an OpenGL
3.3 context."""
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
from lumensynth import quality  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.manifest import BYPASS  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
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


def make_host(ctx, **kwargs):
    return Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=lambda system, name: Sender(),
                **kwargs)


def frame(host, t):
    host.set_time(t)
    host.run_frame()
    return set(host.status()["ran"])


def runs(host, iid):
    return host.status()["runs"].get(iid, 0)


def turns(host, iid):
    """The frames an instance had its turn on: its pass ran, or it held last frame's picture."""
    status = host.status()
    return status["runs"].get(iid, 0) + status["holds"].get(iid, 0)


def wire(a, b):
    return {"from": a.split("."), "to": b.split(".")}


# a red swatch through Color (inverted) into Video Out
CHAIN = {"format": 2,
         "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0}},
                       {"id": "color1", "module": "color", "params": {"invert": True}},
                       {"id": "out1", "module": "video_out"}],
         "wires": [wire("red.picture", "color1.picture"), wire("color1.picture", "out1.picture")]}


# ------------------------------------------------------------------ the parameter
def test_every_module_that_draws_has_bypass_except_the_outputs():
    registry = Registry((MODULES_DIR,))
    without = {m for m in registry.ids() if not registry.get(m).bypass}
    assert without == {"video_out", "ndi_out", "omt_out", "fullscreen_out", "mapping", "combine", "viewer", "ptz"}
    color = registry.get("color")
    assert color.parameters[-1] is BYPASS and color.parameter("bypass").default is False
    assert color.grown(["picture"]).parameters.count(BYPASS) == 1         # not added twice


# ------------------------------------------------------------------ what a bypassed instance does
def test_a_bypassed_effect_passes_its_input_on_untouched_and_does_no_work(ctx):
    with make_host(ctx) as host:
        host.load_patch(CHAIN)
        frame(host, 0.1)
        red = host.read_output("red")
        assert not np.allclose(host.read_output("color1"), red)             # inverted
        assert host.apply_control_message("/lumensynth/color1/bypass", [1])
        before = runs(host, "color1")
        assert frame(host, 0.2) == {"red", "color1", "out1"}                # not idle: it passes on
        frame(host, 0.3)
        assert runs(host, "color1") == before                               # no pass
        assert np.array_equal(host.read_output("color1"), red)
        assert np.array_equal(host.read_output("out1"), red)                # downstream reads the input's wire
        assert host.apply_control_message("/lumensynth/color1/bypass", [0])
        frame(host, 0.4)                    # as it was before the bypass: it keeps the picture it drew then
        assert runs(host, "color1") == before and host.graph.held == {"red", "color1"}
        assert not np.allclose(host.read_output("out1"), red)
        assert host.apply_control_message("/lumensynth/color1/channel_swap", ["bgr"])
        frame(host, 0.5)
        assert runs(host, "color1") == before + 1                           # a change: its pass again
        assert host.apply_control_message("/lumensynth/color1/channel_swap", ["rgb"])
        assert host.apply_control_message("/lumensynth/color1/invert", [0])
        frame(host, 0.6)
        assert runs(host, "color1") == before + 1           # every value neutral: at rest, no pass (#887)
        assert np.allclose(host.read_output("out1"), red)


def test_a_bypassed_source_gives_nothing(ctx):
    with make_host(ctx) as host:
        host.load_patch(CHAIN)
        host.apply_control_message("/lumensynth/color1/invert", [0])
        host.apply_control_message("/lumensynth/red/bypass", [1])
        before = runs(host, "red")
        frame(host, 0.1)
        assert runs(host, "red") == before
        assert not host.read_output("red").any() and not host.read_output("out1").any()


def test_bypass_is_kept_in_the_patch(ctx):
    with make_host(ctx) as host:
        host.load_patch(CHAIN)
        host.apply_control_message("/lumensynth/color1/bypass", [1])
        saved = json.loads(json.dumps(host.patch()))
        assert next(i for i in saved["instances"] if i["id"] == "color1")["params"]["bypass"] is True
        host.load_patch(saved)
        frame(host, 0.1)
        assert np.array_equal(host.read_output("out1"), host.read_output("red"))


def test_a_chain_of_bypassed_instances_reads_through_all_of_them(ctx):
    patch = {"format": 2,
             "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "c1", "module": "color", "params": {"invert": True, "bypass": True}},
                           {"id": "c2", "module": "color", "params": {"invert": True, "bypass": True}},
                           {"id": "c3", "module": "color", "params": {"invert": True}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("red.picture", "c1.picture"), wire("c1.picture", "c2.picture"),
                       wire("c2.picture", "c3.picture"), wire("c3.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host, 0.1)
        got = host.read_output("out1")
        host.apply_control_message("/lumensynth/c1/bypass", [0])
        host.apply_control_message("/lumensynth/c2/bypass", [0])
        host.apply_control_message("/lumensynth/c3/bypass", [1])
        frame(host, 0.2)
        twice = host.read_output("out1")                    # inverted twice: the swatch again
        assert np.allclose(twice, host.read_output("red"), atol=1e-5)
        assert not np.allclose(got, twice)                  # inverted once


def test_what_feeds_only_a_bypassed_instances_other_inputs_goes_idle(ctx):
    patch = {"format": 2,
             "instances": [{"id": "a", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "b", "module": "swatch", "params": {"g": 1.0}},
                           {"id": "mixer1", "module": "mixer"},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("a.picture", "mixer1.a"), wire("b.picture", "mixer1.b"),
                       wire("mixer1.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert frame(host, 0.1) == {"a", "b", "mixer1", "out1"}
        host.apply_control_message("/lumensynth/mixer1/bypass", [1])
        assert frame(host, 0.2) == {"a", "mixer1", "out1"}                  # its main input, A, only
        assert np.array_equal(host.read_output("out1"), host.read_output("a"))


def test_a_loop_closed_through_a_bypassed_instance_still_reads_the_frame_before(ctx):
    # accumulate adds 1 to what loops back each frame; the loop goes back through a Color
    patch = {"format": 2,
             "instances": [{"id": "acc", "module": "accumulate"},
                           {"id": "c1", "module": "color"},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("acc.sum", "c1.picture"), wire("c1.picture", "acc.source"),
                       wire("acc.sum", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        values = []
        for n in range(1, 4):
            frame(host, n / 10)
            values.append(float(host.read_output("acc")[0, 0, 0]))
        host.apply_control_message("/lumensynth/c1/bypass", [1])
        for n in range(4, 7):
            frame(host, n / 10)
            values.append(float(host.read_output("acc")[0, 0, 0]))
        steps = np.diff(values)
        assert np.allclose(steps, steps[0])                                 # it kept counting, as before


# ------------------------------------------------------------------ unread inputs
MIX = {"format": 2,
       "instances": [{"id": "a", "module": "swatch", "params": {"r": 1.0}},
                     {"id": "b", "module": "swatch", "params": {"g": 1.0}},
                     {"id": "cb", "module": "color"},
                     {"id": "mixer1", "module": "mixer", "params": {"crossfade": 0.0}},
                     {"id": "out1", "module": "video_out"}],
       "wires": [wire("a.picture", "mixer1.a"), wire("b.picture", "cb.picture"), wire("cb.picture", "mixer1.b"),
                 wire("mixer1.picture", "out1.picture")]}


@pytest.mark.parametrize("mode", ["alpha", "add", "difference", "difference_inverted", "xor", "intersect",
                                  "mask", "mask_inverted", "luma_mask", "luma_mask_inverted"])
def test_a_mixer_fully_on_one_side_leaves_the_other_sides_chain_idle(ctx, mode):
    with make_host(ctx) as host:
        host.load_patch(MIX)
        host.apply_control_message("/lumensynth/mixer1/mode", [mode])
        assert frame(host, 0.1) == {"a", "mixer1", "out1"}                  # fully A: B's chain is idle
        assert np.allclose(host.read_output("out1"), host.read_output("a"), atol=1e-6)
        host.apply_control_message("/lumensynth/mixer1/crossfade/now", [0.5])
        assert frame(host, 0.2) == {"a", "b", "cb", "mixer1", "out1"}
        host.apply_control_message("/lumensynth/mixer1/crossfade/now", [1.0])
        assert frame(host, 0.3) == {"b", "cb", "mixer1", "out1"}            # fully B
        assert np.allclose(host.read_output("out1"), host.read_output("b"), atol=1e-6)


def test_a_compositors_layer_at_opacity_0_leaves_its_chain_idle(ctx):
    patch = {"format": 2,
             "instances": [{"id": "a", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "b", "module": "swatch", "params": {"g": 1.0}},
                           {"id": "comp", "module": "compositor"},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("a.picture", "comp.layer1"), wire("b.picture", "comp.layer2"),
                       wire("comp.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert frame(host, 0.1) == {"a", "b", "comp", "out1"}
        host.apply_control_message("/lumensynth/comp/opacity2/now", [0.0])
        assert frame(host, 0.2) == {"a", "comp", "out1"}
        assert np.allclose(host.read_output("out1"), host.read_output("a"), atol=1e-6)


def test_unread_names_a_float_of_the_module(tmp_path):
    def manifest(unread):
        folder = tmp_path / f"m{len(list(tmp_path.iterdir()))}"
        folder.mkdir()
        (folder / "m.frag").write_text("layout(location = 0) out vec4 picture;\nvoid main() { picture = vec4(0.0); }\n")
        (folder / "manifest.json").write_text(json.dumps({
            "id": "m", "version": "1.0.0", "inputs": [{"id": "a", "kind": "picture", "unread": unread}],
            "outputs": [{"id": "picture", "kind": "picture"}],
            "parameters": [{"id": "level", "type": "float", "range": [0, 1], "default": 0},
                           {"id": "on", "type": "toggle", "default": False}],
            "passes": [{"fragment": "m.frag"}]}))
        return load_manifest(folder)

    assert manifest({"parameter": "level", "at": 0}).unread == (("a", "level", 0.0, 0.0),)
    assert manifest({"parameter": "level", "at": [0.95, 1]}).unread == (("a", "level", 0.95, 1.0),)
    for bad in ({"parameter": "on", "at": 0}, {"parameter": "nope", "at": 0}, {"parameter": "level"}, "level",
                {"parameter": "level", "at": [1, 0]}, {"parameter": "level", "at": [0]}, {"parameter": "level", "at": [0, "1"]}):
        with pytest.raises(ManifestError, match="unread"):
            manifest(bad)


# ------------------------------------------------------------------ on air, previewed, idle
# a Bus router whose Program reaches Video Out only while the Mixer isn't fully on A
BUS = {"format": 2,
       "instances": [{"id": "one", "module": "swatch", "params": {"r": 1.0}},
                     {"id": "two", "module": "swatch", "params": {"g": 1.0}},
                     {"id": "three", "module": "swatch", "params": {"b": 1.0}},
                     {"id": "router1", "module": "router", "params": {"program": 1, "preview": 2}},
                     {"id": "a", "module": "swatch"},
                     {"id": "mixer1", "module": "mixer", "params": {"crossfade": 0.0}},
                     {"id": "out1", "module": "video_out"}],
       "wires": [wire("one.picture", "router1.input1"), wire("two.picture", "router1.input2"),
                 wire("three.picture", "router1.input3"), wire("a.picture", "mixer1.a"),
                 wire("router1.program", "mixer1.b"), wire("mixer1.picture", "out1.picture")]}


def test_a_bus_router_that_reaches_no_output_keeps_only_its_preview_input_running(ctx):
    with make_host(ctx) as host:
        host.load_patch(BUS)
        assert frame(host, 0.1) == {"a", "mixer1", "out1", "two"}           # Program's input 1 is idle
        host.apply_control_message("/lumensynth/mixer1/crossfade/now", [1.0])
        assert frame(host, 0.2) == {"router1", "one", "two", "mixer1", "out1"}


def test_what_is_only_previewed_runs_every_nth_frame_at_a_quality_that_says_so(ctx, monkeypatch):
    monkeypatch.setitem(quality.LEVELS, "third", quality.Quality("Third", "f4", 3, ""))
    with make_host(ctx) as host:
        host.load_patch(BUS)
        host.watch(["three"])
        host.quality = "third"
        before = {iid: turns(host, iid) for iid in ("three", "two", "a")}
        for n in range(1, 7):
            assert {"three", "two", "a"} <= frame(host, n / 10)             # previewed: not idle
        assert turns(host, "a") == before["a"] + 6                          # on air: every frame
        assert turns(host, "three") == before["three"] + 2                  # shown: every third
        assert turns(host, "two") == before["two"] + 2                      # lined up on Preview: too
        fresh = runs(host, "three")
        host.read_output("three")                                           # read between its frames: run once
        assert runs(host, "three") in (fresh, fresh + 1)


# ------------------------------------------------------------------ Quality
def test_the_levels_run_lowest_first_and_a_host_without_a_folder_is_exact(ctx):
    assert list(quality.LEVELS) == ["low", "medium", "high"]
    assert quality.LEVELS[quality.EXACT].wires == "f4" and quality.LEVELS[quality.EXACT].preview_every == 1
    assert quality.LEVELS["medium"].preview_every == 1      # a preview shows feedback and delays as on air
    with make_host(ctx) as host:
        assert host.quality == quality.EXACT


def test_picture_wires_are_16_bit_below_high_and_the_other_kinds_stay_32_bit(ctx):
    patch = {"format": 2, "instances": [{"id": "dial", "module": "pattern"}, {"id": "red", "module": "swatch",
                                                                              "params": {"r": 1.0, "a": 0.5}}]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        host.watch(["red", "dial"])
        frame(host, 0.1)
        exact = host.read_output("red")
        assert host.graph.instances["red"].outputs["picture"].texture.dtype == "f4"
        assert host.set_quality({"level": "medium"}) == {"level": "medium"}
        frame(host, 0.2)
        host.read_output("dial", "phase")                   # an output nothing read is drawn from now on
        graph = host.graph
        assert graph.instances["red"].outputs["picture"].texture.dtype == "f2"
        kinds = {w.kind: w.texture.dtype for w in graph.instances["dial"].outputs.values()}
        assert set(kinds) - {"picture"}
        assert all(dtype == ("f2" if kind == "picture" else "f4") for kind, dtype in kinds.items())
        got = host.read_output("red")
        assert got.dtype == np.float32 and np.allclose(got, exact, atol=1e-3)


def test_the_quality_is_kept_in_the_settings_folder(ctx, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DEFAULT_QUALITY", {"level": quality.DEFAULT})    # the app's own, not the tests'
    assert settings.read_quality(str(tmp_path)) == {"level": quality.DEFAULT}
    with make_host(ctx, folder=str(tmp_path)) as host:
        assert host.quality == quality.DEFAULT
        host.set_quality({"level": "low"})
    assert settings.read_quality(str(tmp_path)) == {"level": "low"}
    with make_host(ctx, folder=str(tmp_path)) as host:
        assert host.quality == "low"
    for bad in ({"level": "ultra"}, {"level": 3}, {"speed": "low"}, "low"):
        with pytest.raises(ValueError):
            settings.check_quality(bad)


# ------------------------------------------------------------------ a Router's cut costs nothing
def test_a_bus_router_showing_pictures_has_no_pass_and_quantized_cuts_still_land_on_the_beat(ctx):
    with make_host(ctx) as host:
        host.load_patch(BUS)
        host.apply_control_message("/lumensynth/mixer1/crossfade/now", [1.0])
        host.apply_control_message("/lumensynth/router1/quantize", ["next_beat"])
        frame(host, 0.1)
        before = runs(host, "router1")
        assert np.array_equal(host.read_output("out1"), host.read_output("one"))
        assert np.array_equal(host.read_output("router1", "preview"), host.read_output("two"))
        host.apply_control_message("/lumensynth/router1/program", [3])     # a cut, at beat 1 (0.5 s)
        frame(host, 0.3)
        assert np.array_equal(host.read_output("out1"), host.read_output("one"))    # not yet
        assert "router1" in frame(host, 0.55) and "one" not in host.status()["ran"]
        assert np.array_equal(host.read_output("out1"), host.read_output("three"))
        assert runs(host, "router1") == before                              # never a pass of its own


def test_a_matrix_output_showing_a_picture_has_no_pass_and_one_on_nothing_is_empty(ctx):
    patch = {"format": 2,
             "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0}},
                           {"id": "mx", "module": "matrix", "params": {"output1": 1, "output2": 0}},
                           {"id": "out1", "module": "video_out"}, {"id": "c2", "module": "color"}],
             "wires": [wire("red.picture", "mx.input1"), wire("mx.output1", "out1.picture"),
                       wire("mx.output2", "c2.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        before = runs(host, "mx")
        frame(host, 0.1)
        frame(host, 0.2)
        assert runs(host, "mx") == before
        assert np.array_equal(host.read_output("out1"), host.read_output("red"))
        assert np.array_equal(host.read_output("mx", "output1"), host.read_output("red"))
        assert not host.read_output("mx", "output2").any() and not host.read_output("c2").any()


def test_a_router_showing_another_kind_still_draws_its_picture(ctx):
    patch = {"format": 2,
             "instances": [{"id": "p", "module": "pattern"},
                           {"id": "router1", "module": "router", "params": {"program": 1, "preview": 1}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("p.phase", "router1.input1"), wire("router1.program", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        before = runs(host, "router1")
        frame(host, 0.1)
        assert runs(host, "router1") == before + 1                          # a phase, turned into its picture
        assert not np.allclose(host.read_output("router1", "program"), host.read_output("p", "phase"))


def test_a_loop_closed_through_a_bypass_or_a_cut_keeps_counting_across_an_edit(ctx):
    for between, params, out in (("color", {"bypass": True}, "picture"), ("matrix", {"output1": 1}, "output1")):
        entry = "input1" if between == "matrix" else "picture"
        patch = {"format": 2,
                 "instances": [{"id": "count1", "module": "accumulate"},
                               {"id": "mid", "module": between, "params": params},
                               {"id": "out1", "module": "video_out"}],
                 "wires": [wire("count1.sum", f"mid.{entry}"), wire(f"mid.{out}", "count1.source"),
                           wire("count1.sum", "out1.picture")]}
        with make_host(ctx) as host:
            host.load_patch(patch)
            for t in (0.1, 0.2, 0.3):
                frame(host, t)
            host.add_instance({"id": "red", "module": "swatch"})
            frame(host, 0.4)
            assert host.read_output("count1")[0, 0, 0] == 4.0, between     # frames 1, 2, 3, then 4


def test_a_matrix_draws_only_the_outputs_that_arent_a_cut(ctx):
    patch = {"format": 2,
             "instances": [{"id": "red", "module": "swatch", "params": {"r": 1.0}}, {"id": "p", "module": "pattern"},
                           {"id": "mx", "module": "matrix", "params": {"output1": 1, "output2": 2}},
                           {"id": "out1", "module": "video_out"}, {"id": "out2", "module": "video_out"}],
             "wires": [wire("red.picture", "mx.input1"), wire("p.phase", "mx.input2"),
                       wire("mx.output1", "out1.picture"), wire("mx.output2", "out2.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        own = host.graph.instances["mx"].outputs["output1"].texture     # drawn once, in the warm-up
        before, was = runs(host, "mx"), own.read()
        host.apply_control_message("/lumensynth/red/r/now", [0.25])
        frame(host, 0.1)
        assert runs(host, "mx") == before + 1                               # output 2: a phase, as its picture
        assert not np.allclose(host.read_output("mx", "output2"), host.read_output("p", "phase"))
        assert own.read() == was                                            # output 1 isn't drawn again
        assert np.array_equal(host.read_output("out1"), host.read_output("red"))
        assert host.read_output("red")[0, 0, 0] < 0.5                       # (the new red, not the warm-up's)


def test_a_loop_through_a_bypass_keeps_another_kind_in_32_bit_below_high(ctx, tmp_path):
    patch = {"format": 2,
             "instances": [{"id": "p", "module": "pattern"},
                           {"id": "color1", "module": "color", "params": {"bypass": True}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("p.coordinates", "color1.picture"), wire("color1.picture", "p.coordinates"),
                       wire("p.picture", "out1.picture")]}
    with make_host(ctx, folder=str(tmp_path)) as host:
        host.set_quality({"level": "medium"})
        host.load_patch(patch)
        frame(host, 0.1)
        frame(host, 0.2)
        assert ("color1", "picture") in host.graph.previous                 # the loop closes behind the bypass
        assert {tex.dtype for tex, _, _ in host.graph.previous.values()} == {"f4"}
