"""Multi-pass modules (scoobiekw/MagicLumenSynth#291): a manifest's "passes" can list passes before
the module's own, each drawing into a named target the later ones read as pass_<target>; a pass
can repeat (ping-ponging its target, seeing pass_index and pass_count) and run only while an output
of the module is drawn ("when_wired").

The manifest seam is checked without GL; the rest through the headless Host, with three test
modules: two_pass (its input plus `add` into a target, then twice that), repeat_pass (a pass
repeated `times` times, counting its runs into its target) and wired_pass (a pass drawn only while
its `extra` output is)."""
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
W, H = 16, 12


# --- the manifest ---

def manifest(tmp_path, passes, frags=None, params=(), outputs=("out",)):
    raw = {"id": "m", "version": "1.0.0", "inputs": [],
           "outputs": [{"id": o, "kind": "picture"} for o in outputs],
           "parameters": [{"id": "times", "type": "float", "range": [0, 20], "default": 2}, *params],
           "passes": passes}
    (tmp_path / "manifest.json").write_text(json.dumps(raw))
    for p in passes:
        name = p.get("fragment", "")
        text = (frags or {}).get(name, "void main() {}")
        (tmp_path / name).write_text(text)
    return load_manifest(tmp_path)


def test_a_one_pass_manifest_has_no_passes_before_its_own(tmp_path):
    m = manifest(tmp_path, [{"fragment": "m.frag"}])
    assert m.prepasses == ()


def test_passes_before_the_last_draw_into_named_targets(tmp_path):
    m = manifest(tmp_path, [{"fragment": "a.frag", "target": "blur"},
                            {"fragment": "b.frag", "target": "flow", "format": "rgba32f",
                             "repeat": "times", "max_repeat": 8, "when_wired": "out"},
                            {"fragment": "c.frag", "target": "c", "when_wired": ["out", "out2"]},
                            {"fragment": "m.frag"}], outputs=("out", "out2"))
    a, b, c = m.prepasses
    assert (a.target, a.repeat, a.when_wired, a.format) == ("blur", 1, (), "rgba16f")
    assert (b.target, b.repeat, b.max_repeat, b.when_wired, b.format) == ("flow", "times", 8, ("out",), "rgba32f")
    assert c.when_wired == ("out", "out2")                  # any one of them drawn
    assert m.targets == {"blur": "rgba16f", "flow": "rgba32f", "c": "rgba16f"}
    assert "void main" in a.fragment


@pytest.mark.parametrize("passes, frags, says", [
    ([{"fragment": "a.frag"}, {"fragment": "m.frag"}], {}, "target"),
    ([{"fragment": "a.frag", "target": "x"}, {"fragment": "m.frag", "target": "y"}], {}, "last pass"),
    ([{"fragment": "a.frag", "target": "Bad"}, {"fragment": "m.frag"}], {}, "target"),
    ([{"fragment": "a.frag", "target": "index"}, {"fragment": "m.frag"}], {}, "target"),
    ([{"fragment": "a.frag", "target": "x", "format": "rgb8"}, {"fragment": "m.frag"}], {}, "format"),
    ([{"fragment": "a.frag", "target": "x"}, {"fragment": "b.frag", "target": "x", "format": "rgba32f"},
      {"fragment": "m.frag"}], {}, "format"),
    ([{"fragment": "a.frag", "target": "x", "scale": 0}, {"fragment": "m.frag"}], {}, "scale"),
    ([{"fragment": "a.frag", "target": "x", "scale": 1.5}, {"fragment": "m.frag"}], {}, "scale"),
    ([{"fragment": "a.frag", "target": "x", "scale": 2}, {"fragment": "b.frag", "target": "x", "scale": 4},
      {"fragment": "m.frag"}], {}, "scale"),
    ([{"fragment": "a.frag", "target": "x", "repeat": "nothing", "max_repeat": 4}, {"fragment": "m.frag"}], {}, "repeat"),
    ([{"fragment": "a.frag", "target": "x", "repeat": "times"}, {"fragment": "m.frag"}], {}, "max_repeat"),
    ([{"fragment": "a.frag", "target": "x", "repeat": 0}, {"fragment": "m.frag"}], {}, "repeat"),
    ([{"fragment": "a.frag", "target": "x", "when_wired": "nowhere"}, {"fragment": "m.frag"}], {}, "when_wired"),
    ([{"fragment": "a.frag", "target": "x", "when_wired": ["out", "nowhere"]}, {"fragment": "m.frag"}], {}, "when_wired"),
    ([{"fragment": "a.frag", "target": "x", "when_wired": []}, {"fragment": "m.frag"}], {}, "when_wired"),
    ([{"fragment": "a.frag", "target": "x"}, {"fragment": "m.frag"}],
     {"m.frag": "void main() { texelFetch(pass_y, ivec2(0), 0); }"}, "pass_y"),
    ([{"fragment": "a.frag", "target": "x"}, {"fragment": "b.frag", "target": "y"}, {"fragment": "m.frag"}],
     {"a.frag": "void main() { texelFetch(pass_y, ivec2(0), 0); }"}, "before"),
])
def test_a_malformed_pass_list_is_refused_at_load_saying_why(tmp_path, passes, frags, says):
    with pytest.raises(ManifestError, match=says):
        manifest(tmp_path, passes, frags)


def test_a_pass_may_draw_into_a_target_a_whole_number_of_times_smaller(tmp_path):
    """scoobiekw/MagicLumenSynth#589: a Blur's passes run at half size. A target keeps one scale,
    which its later passes needn't repeat."""
    m = manifest(tmp_path, [{"fragment": "a.frag", "target": "half", "scale": 2},
                            {"fragment": "b.frag", "target": "half"},
                            {"fragment": "c.frag", "target": "full"},
                            {"fragment": "m.frag"}])
    assert [p.scale for p in m.prepasses] == [2, 2, 1]


def test_a_pass_can_run_only_when_its_modules_parameters_say(tmp_path):
    m = manifest(tmp_path, [{"fragment": "a.frag", "target": "x",
                             "when": [{"parameter": "op", "in": ["b"]}, {"parameter": "times", "above": 0.5}]},
                            {"fragment": "m.frag"}],
                 params=[{"id": "op", "type": "choice", "choices": ["a", "b"], "default": "a"}])
    p = m.prepasses[0]
    assert p.runs({"op": "a", "times": 0}) == 0
    assert p.runs({"op": "b", "times": 0}) == 1
    assert p.runs({"op": "a", "times": 1}) == 1
    single = manifest(tmp_path, [{"fragment": "a.frag", "target": "x", "when": {"parameter": "op", "in": ["b"]}},
                                 {"fragment": "m.frag"}],
                      params=[{"id": "op", "type": "choice", "choices": ["a", "b"], "default": "a"}])
    assert single.prepasses[0].runs({"op": "b", "times": 0}) == 1


@pytest.mark.parametrize("when", [
    {"parameter": "nothing", "in": ["a"]},
    {"parameter": "op", "in": ["z"]},
    {"parameter": "op", "above": 1},
    {"parameter": "times", "in": [1]},
    {"parameter": "times"},
    "op",
])
def test_a_malformed_when_is_refused_at_load(tmp_path, when):
    with pytest.raises(ManifestError, match="when"):
        manifest(tmp_path, [{"fragment": "a.frag", "target": "x", "when": when}, {"fragment": "m.frag"}],
                 params=[{"id": "op", "type": "choice", "choices": ["a", "b"], "default": "a"}])


def test_a_module_with_passes_before_its_own_may_not_name_a_parameter_pass_something(tmp_path):
    with pytest.raises(ManifestError, match="pass_index"):
        manifest(tmp_path, [{"fragment": "a.frag", "target": "x"}, {"fragment": "m.frag"}],
                 params=[{"id": "pass_index", "type": "float", "range": [0, 1], "default": 0}])


def test_a_pass_may_read_its_own_target(tmp_path):
    m = manifest(tmp_path, [{"fragment": "a.frag", "target": "x", "repeat": 3},
                            {"fragment": "m.frag"}],
                 {"a.frag": "void main() { texelFetch(pass_x, ivec2(0), 0); }"})
    assert m.prepasses[0].repeat == 3


def test_every_built_in_module_still_has_one_pass_or_valid_passes():
    for folder in sorted(os.listdir(MODULES_DIR)):
        load_manifest(os.path.join(MODULES_DIR, folder))     # raises if one isn't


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


def frames(h, n=1):
    h.watch(h.graph.instances)
    for _ in range(n):
        h.set_time(h.time + 1 / 60)
        h.run_frame()


def pixel(h, iid, port=None):
    return h.read_output(iid, port)[H // 2, W // 2]


def test_two_passes_draw_what_both_together_should(host):
    host.load_patch({"format": 3, "instances": [
        {"id": "flat1", "module": "flat", "params": {"level": 0.25}},
        {"id": "two1", "module": "two_pass", "params": {"add": 1.5}}],
        "wires": [{"from": ["flat1", "picture"], "to": ["two1", "source"]}]})
    frames(host)
    flat = pixel(host, "flat1")
    assert pixel(host, "two1") == pytest.approx(2 * (flat + 1.5), abs=1e-3)
    assert host.status()["errors"] == {}


@pytest.mark.parametrize("times", [1, 3, 7])
def test_a_repeated_pass_runs_n_times_ping_ponging_and_sees_its_index(host, times):
    host.load_patch({"format": 3, "instances": [{"id": "rep1", "module": "repeat_pass", "params": {"times": times}}],
                     "wires": []})
    frames(host, 2)
    r, g, b, a = pixel(host, "rep1")
    assert r == times                           # each run read the last one's
    assert g == times - 1                       # the last run's index
    assert b == times                           # pass_count
    assert a == sum(range(times))
    assert host.status()["errors"] == {}


def test_a_repeat_of_0_runs_the_pass_not_at_all(host):
    host.load_patch({"format": 3, "instances": [{"id": "rep1", "module": "repeat_pass", "params": {"times": 0}}],
                     "wires": []})
    frames(host, 2)
    assert list(pixel(host, "rep1")[:2]) == [0.0, -1.0]      # what the seed drew


def test_a_when_wired_pass_runs_only_while_its_output_is_drawn(host):
    host.load_patch({"format": 3, "instances": [{"id": "wp1", "module": "wired_pass"}], "wires": []})
    host.graph.holding = set()                  # it draws every frame, not keeping its picture (may_hold)
    frames(host, 3)
    assert host.graph.pre_runs.get("wp1", 0) == 0
    assert pixel(host, "wp1")[0] == 0.5
    host.read_output("wp1", "extra")            # read once: drawn from now on
    before = host.graph.pre_runs.get("wp1", 0)
    frames(host, 3)
    assert host.graph.pre_runs["wp1"] - before == 3
    assert pixel(host, "wp1", "extra")[0] == 7.0


def test_a_when_pass_runs_only_while_a_parameter_says_so(host):
    host.load_patch({"format": 3, "instances": [{"id": "w1", "module": "when_pass"}], "wires": []})
    host.graph.holding = set()                  # it draws every frame, not keeping its picture (may_hold)
    frames(host, 2)
    assert host.graph.pre_runs.get("w1", 0) == 0
    for change, value in (("mode", "on"), ("mode", "off"), ("amount", 0.5)):
        host.apply_control_message(f"/lumensynth/w1/{change}", [value])
        before = host.graph.pre_runs.get("w1", 0)
        frames(host, 2)
        ran = host.graph.pre_runs.get("w1", 0) - before
        assert ran == (0 if value == "off" else 2), (change, value)


def test_a_pass_that_wont_compile_fails_the_module_which_passes_its_input_through(host, tmp_path):
    folder = tmp_path / "bad_pass"
    folder.mkdir()
    (folder / "manifest.json").write_text(json.dumps({
        "id": "bad_pass", "version": "1.0.0", "inputs": [{"id": "source", "kind": "picture"}],
        "outputs": [{"id": "out", "kind": "picture"}], "parameters": [],
        "passes": [{"fragment": "a.frag", "target": "x"}, {"fragment": "m.frag"}]}))
    (folder / "a.frag").write_text("layout(location = 0) out vec4 x; void main() { x = nonsense; }")
    (folder / "m.frag").write_text("layout(location = 0) out vec4 out_; void main() { out_ = texelFetch(pass_x, ivec2(0), 0); }")
    with Host((W, H), ctx=host.ctx, module_dirs=[MODULES_DIR, TEST_MODULES, str(tmp_path)], folder=None) as h:
        h.load_patch({"format": 3, "instances": [
            {"id": "flat1", "module": "flat"}, {"id": "bad1", "module": "bad_pass"}],
            "wires": [{"from": ["flat1", "picture"], "to": ["bad1", "source"]}]})
        frames(h)
        assert "bad1" in h.status()["errors"]
        assert np.allclose(pixel(h, "bad1"), pixel(h, "flat1"))


# --- a vertex stage of its own (the Mixer's and the Compositor's Reveal) ---

def test_the_last_pass_may_have_a_vertex_stage_of_its_own(tmp_path):
    (tmp_path / "m.vert").write_text("// mine\n")
    m = manifest(tmp_path, [{"fragment": "m.frag", "vertex": {"file": "m.vert", "include": ["LumenMask.glsl"]}}])
    assert m.vertex.endswith("// mine\n") and "LUMEN_MASK_LUMA" in m.vertex
    assert manifest(tmp_path, [{"fragment": "m.frag"}]).vertex == ""


@pytest.mark.parametrize("passes", [
    [{"fragment": "m.frag", "vertex": "m.vert"}],
    [{"fragment": "m.frag", "vertex": {"file": "missing.vert"}}],
    [{"fragment": "a.frag", "target": "t", "vertex": {"file": "m.vert"}}, {"fragment": "m.frag"}]])
def test_a_vertex_stage_that_cant_be_is_refused(tmp_path, passes):
    (tmp_path / "m.vert").write_text("")
    with pytest.raises(ManifestError):
        manifest(tmp_path, passes)
