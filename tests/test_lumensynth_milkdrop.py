"""MilkDrop presets as modules (docs/adr/0006): reading presets, their equations (on the CPU and
on the GPU, which must agree), their HLSL shaders as GLSL, the Shaders > MilkDrop tree, Import
shaders' MilkDrop places, and presets drawn: against frames worked out by hand (borders, gamma,
where things land) and against reference frames.

The presets in tests/shaders/milkdrop were written for these tests (tests/shaders/README.md).
The reference frames in tests/shaders/reference were rendered by this host and checked by eye;
LUMENSYNTH_UPDATE_REFERENCES=1 writes them again."""
import io
import json
import math
import os
import sys
import zipfile
import zlib

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from PIL import Image  # noqa: E402

from lumensynth import Host
from lumensynth import milkdrop_controls
from lumensynth import milkdrop_eel
from lumensynth import milkdrop_hlsl
from lumensynth import milkdrop_sources
from lumensynth import node_graph
from lumensynth import shader_folders
from lumensynth import shader_import  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_shaders import compare  # noqa: E402
from test_lumensynth_shaders import shader_value  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
PRESETS = os.path.join(ROOT, "tests", "shaders", "milkdrop")
SPIRAL = os.path.join(PRESETS, "LumenSynth - Spiral Bloom.milk")
TIDE = os.path.join(PRESETS, "Tests", "LumenSynth - Shader Tide.milk")
SIZE = (128, 72)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, shader_dirs=(PRESETS,), folder=None, size=SIZE):
    return Host(size, ctx=ctx, module_dirs=[TEST_MODULES], folder=folder,
                shader_dirs=None if shader_dirs is None else list(shader_dirs))


def run(host, frames, start=0.0, fps=30.0):
    host.watch(list(host.graph.instances))
    for f in range(frames):
        host.set_time(start + f / fps)
        host.run_frame()


def one(module, **extra):
    return {"instances": [{"id": "md", "module": module, "seed": 1, **extra}], "wires": []}


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# ---------------------------------------------------------------------------------- reading
def test_a_preset_is_read_with_milkdrops_names_and_defaults():
    p = milkdrop_sources.read(open(SPIRAL, encoding="utf-8").read())
    v = p.values
    assert (v["decay"], v["gamma"], v["wave_mode"], v["zoom"], v["wrap"]) == (0.93, 1.0, 0.0, 1.03, 0.0)
    assert v["echo_zoom"] == 1.0 and v["darken_center"] == 1.0
    assert v["mv_l"] == 0.9 and v["ib_r"] == 0.25                             # not in the file: MilkDrop 2's defaults
    [wave], [shape] = p.waves, p.shapes
    assert wave.values["samples"] == 128 and wave.values["additive"] == 1 and wave.per_point is not None
    assert shape.values["sides"] == 6 and shape.values["num_inst"] == 3 and shape.values["thick"] == 1
    assert p.per_frame is not None and p.per_pixel is not None and p.warp is None and p.comp is None
    tide = milkdrop_sources.read(open(TIDE, encoding="utf-8").read())
    assert "shader_body" in tide.warp and "shader_body" in tide.comp          # PSVERSION before the heading
    assert not tide.warp.startswith("`")


def test_a_milk2_offers_its_first_preset_and_bad_code_is_left_out():
    two = "[preset00]\nzoom=1.1\nper_frame_1=q1 = 1;\n[preset01]\nzoom=0.5\n"
    assert milkdrop_sources.read(two).values["zoom"] == 1.1
    m = milkdrop_sources.load("[preset00]\nzoom=1\nper_frame_1=q1 = (2 +;\nper_pixel_1=loop(2, rot = 1);\n", "Bad")
    needs = dict(m.about)["needs"]
    assert "per-frame code left out" in needs and "per-pixel code left out" in needs
    with pytest.raises(ManifestError, match="not a MilkDrop preset"):
        milkdrop_sources.load("hello\nworld\n", "Nothing")


def test_a_presets_module_has_its_base_values_as_parameters():
    m = milkdrop_sources.load_file(SPIRAL)
    assert m.id == "milkdrop_lumensynth_spiral_bloom" and m.name == "LumenSynth - Spiral Bloom"
    assert m.version == milkdrop_sources.load_file(SPIRAL).version                # stable: from its text
    p = {q.id: q for q in m.parameters}
    assert p["zoom"].default == 1.03 and p["zoom"].range == (0.5, 2.0) and p["zoom"].group == "Motion"
    assert p["decay"].default == 0.93 and p["gamma"].default == 1.0
    assert p["speed"].rate and p["audio"].default == 1.0 and p["source_mix"].range == (0.0, 1.0)
    assert [i.id for i in m.inputs] == ["source"] and not m.mix
    assert shader_folders.kind(m) == "MilkDrop"
    assert dict(m.about)["credit"] == "LumenSynth"


# ------------------------------------------------------------------------------ equations
def test_equations_run_as_milkdrop_runs_them():
    def run_code(text, **values):
        out = dict(values)
        milkdrop_eel.python(milkdrop_eel.parse(text))(out)
        return out

    assert run_code("a = 7; b = a / 0; c = 7 % 0; d = 7 % 3; e = 2 ^ 3")["b"] == 0
    got = run_code("a = 7; b = a / 0; c = 7 % 0; d = 7 % 3; e = 2 ^ 3")
    assert (got["c"], got["d"], got["e"]) == (0, 1, 8)
    got = run_code("x = if(above(y, 1), z = 5, w = 6);", y=2)                   # only the branch taken
    assert got["x"] == 5 and got["z"] == 5 and got.get("w", 0) == 0
    got = run_code("q = beat ? (q1 = 3; q2 = 4) : (q3 = 5; 0); r = beat && (q4 = 6; 1);", beat=0)
    assert (got["q"], got["r"], got.get("q1", 0), got.get("q2", 0), got["q3"], got.get("q4", 0)) == (0, 0, 0, 0, 5, 0)
    got = run_code("q = if(beat, q1 = 3; q2 = 4, 0); r = beat || (q4 = 6; 1);", beat=1)
    assert (got["q"], got["q1"], got["r"], got.get("q4", 0)) == (4, 3, 1, 0)   # only what is read runs
    got = run_code("A = 1; a += 2; B = (c = 3) + 1; // a comment\n /* and another */ d = $PI;")
    assert (got["a"], got["b"], got["c"]) == (3, 4, 3) and got["d"] == pytest.approx(math.pi)
    got = run_code("loop(4, n = n + 2); i = 0; while(i = i + 1; i < 10); megabuf(3) = 7; m = megabuf(3) + 2[1];")
    assert (got["n"], got["i"], got["m"]) == (8, 10, 14)                        # 2[1] is megabuf(3)
    got = run_code("a = bnot(0) + band(1, 0) + bor(0, 2) + equal(1, 1.000001) + sign(-3) + (5 > 2) + (1 == 2);")
    assert got["a"] == 1 + 0 + 1 + 1 - 1 + 1 + 0
    got = run_code("a = sqrt(-16) + sqr(-2) + int(2.7) + abs(-4) + min(7, 2) + max(1, 3) + (3 | 4) + (6 & 3);")
    assert got["a"] == 4 + 4 + 2 + 4 + 2 + 3 + 7 + 2
    with pytest.raises(milkdrop_eel.EelError):
        milkdrop_eel.parse("a = nosuch(1);")
    with pytest.raises(milkdrop_eel.EelError, match="nested"):
        milkdrop_eel.parse("a = " + "(" * 2000 + "1" + ")" * 2000 + ";")


def test_per_point_code_carries_its_variables_from_point_to_point():
    run = milkdrop_eel.python_loop(milkdrop_eel.parse("n = n + 1; x = sample; y = value1 * n;"), ("x", "y"))
    v = {"n": 10.0}
    got = run(v, [(0.0, 1.0, 0.0), (0.5, 2.0, 0.0), (1.0, 3.0, 0.0)])
    assert got == [(0.0, 11.0), (0.5, 24.0), (1.0, 39.0)] and v["n"] == 13


VECTOR_CASES = [                       # per-point code a whole wave runs at once: every operator and function
    "x = sample; y = value1 * 2 - value2; r = sample / (value1 - 0.5); g = (value1 * 9) % (value2 * 3 - 1);",
    "x = sample ^ value1; y = (value1 - 0.5) ^ (1/3); r = 0 ^ (value2 - 0.5); g = pow(-value1, 2) + pow(value1, -2);",
    "x = sqrt(value1 - 0.5) + sqr(value2 - 0.5) + int(value1 * 4 - 2) + abs(value2 - 0.5) + sign(value1 - 0.5);",
    "x = min(value1, value2) + max(value1, value2); y = above(value1, value2) + below(value1, 0.5) + equal(value1, value1 + 1e-6);",
    "x = (value1 * 7 | value2 * 5) + (value1 * 7 & value2 * 5) + bnot(value1 > 0.5) + band(value1, value2 < 0.5) + bor(0, value2);",
    "x = sin(value1 * 9) + cos(value2) + tan(value1 * 3) + atan(value2) + atan2(value1 - 0.5, value2 - 0.5);",
    "x = asin(value1 * 3 - 1.5) + acos(value2 * 3 - 1.5) + exp(value1 * 800) + log(value1 - 0.5) + log10(value2 * 100);",
    "x = invsqrt(value1 - 0.5) + sigmoid(value1 - 0.5, 2000) + floor(value2 * 3 - 1) + ceil(value1 * 3 - 1) + fmod(value1 * 7, value2 - 0.5);",
    "x = value1 > 0.5 ? value1 : -value1; y = if(value2 < 0.3, 1, if(value2 < 0.6, 2, 3)); r = !(value1 < 0.5) + (value1 == value2) + (value1 != value2);",
    "x = value1 > 0.3 && value2 < 0.6; y = value1 > 0.3 || value2 < 0.6; r = exec2(value1, value2); g = exec3(1, 2, value1);",
    "t = sample * 2; t += value1; t *= 3; t -= 1; t /= value2 - 0.5; t %= 5; t ^= 2; x = t; y = -t; r = +t;",
    "n = n + 1; m = m + sample * 0.5; k += value1; j -= 2; i = value2 + i; x = n + m; y = k - j + i;",
    "x = q1 + time; y = t1 * sample + b;",                         # read, never set: the same every point
    "",                                                             # no code: the outputs as they were
]


@pytest.mark.parametrize("text", VECTOR_CASES)
def test_per_point_code_runs_over_a_whole_wave_at_once_as_point_by_point(text):
    node = milkdrop_eel.parse(text)
    out = ("x", "y", "r", "g", "b", "a")
    vector = milkdrop_eel.vector(node, ("sample", "value1", "value2"), out)
    assert vector is not None
    rng = np.random.default_rng(7)
    n = 300
    cols = (np.arange(n) / (n - 1), rng.random(n), rng.random(n))
    cols[1][::17] = 0.5                                             # edges: 0 / 0, 0 ^ -x, log 0 ...
    cols[2][::13] = 0.5
    start = {"n": 3.0, "m": -1.0, "k": 0.25, "j": 9.0, "i": 0.0, "q1": 0.5, "time": 2.0, "t1": 4.0, "b": 0.75, "a": 1.0}
    want_v, got_v = dict(start), dict(start)
    want = np.array(milkdrop_eel.python_loop(node, out)(want_v, list(zip(*(c.tolist() for c in cols)))))
    got = vector(got_v, cols, n)
    assert got.shape == want.shape
    np.testing.assert_allclose(got, want, rtol=1e-12, atol=1e-12)
    assert got_v.keys() == want_v.keys()
    np.testing.assert_allclose([got_v[k] for k in want_v], [want_v[k] for k in want_v], rtol=1e-12, atol=1e-12)
    assert all(type(got_v[k]) is float for k in got_v)


@pytest.mark.parametrize("text", [
    "megabuf(sample * 10) = value1; x = megabuf(3);",               # memory: points read what others wrote
    "x = rand(10);",                                                # random numbers: drawn point by point
    "loop(3, x = x + 1);",
    "x = x * 0.5 + sample;",                                        # carried, and not a running total
    "y = n; n = n + 1;",                                            # a total read before it is added to
    "n = n + 1; n = n + 2;",
    "n = n + n * 0.5;",
    "y = (z = 2) + 1;",                                             # set inside an expression
    "x = value1 > 0.5 ? (y = 1) : 0;",
])
def test_code_that_reads_what_the_point_before_left_runs_point_by_point(text):
    assert milkdrop_eel.vector(milkdrop_eel.parse(text), ("sample", "value1", "value2"), ("x", "y")) is None


def test_a_shapes_instances_run_at_once_as_one_by_one():
    node = milkdrop_eel.parse("x = 0.1 + instance * 0.2; ang = ang + instance; total = total + instance; rad = rad * 2 + total;")
    keys, resets = ("x", "ang", "rad"), {"x", "ang", "rad", "num_inst"}
    base = {"x": 0.5, "ang": 1.0, "rad": 0.1, "num_inst": 4.0, "total": 10.0}
    vector = milkdrop_eel.vector(node, ("instance",), keys, resets)
    got_v = dict(base)
    got = vector(got_v, (np.arange(4.0),), 4)
    run, want_v, want = milkdrop_eel.python(node, keys), dict(base), []
    for n in range(4):
        want_v.update({k: base[k] for k in resets})                 # as the host sets them back for each instance
        want_v["instance"] = float(n)
        run(want_v)
        want.append([want_v[k] for k in keys])
    np.testing.assert_allclose(got, want, rtol=1e-12)
    assert got_v == pytest.approx(want_v, rel=1e-12)
    assert milkdrop_eel.vector(milkdrop_eel.parse("rad = rad * 2;"), ("instance",), keys, set()) is None   # carried


GLSL_CASES = [
    "out = 7 / 0 + 7 % 3 + 2 ^ 3;",
    "a = 2; out = if(above(a, 1), a * 10, -1) + (a > 3 ? 100 : 1);",
    "out = sqrt(-16) + sqr(-2) + int(2.7) + int(-1.5) + abs(-4) + min(7, 2) + max(1, 3) + sign(-3);",
    "out = (3 | 4) + (6 & 3) + bnot(0) + band(1, 0) + bor(0, 2) + equal(1, 1.000001) + (2 == 2) + (2 != 2);",
    "out = sin(1) + cos(2) + tan(0.5) + atan2(1, -1) + asin(2) + log(-1) + log10(100) + pow(-8, 1/3) + sigmoid(0, 1);",
    "a = 1; a += 4; a *= 3; b = (c = 2) + 1; out = a + b + c;",
]


@pytest.mark.parametrize("text", GLSL_CASES)
def test_per_pixel_code_on_the_gpu_agrees_with_the_cpu(ctx, text):
    tree = milkdrop_eel.parse(text)
    want = milkdrop_eel.python(tree)({})["out"]
    names = milkdrop_eel.names(tree)
    fragment = ("#version 330 core\nuniform float lumen_seed;\nout vec4 o;\n" + milkdrop_eel.GLSL_HELPERS
                + "void main() {\n" + "".join(f"    float md_{n} = 0.0;\n" for n in names)
                + milkdrop_eel.glsl(tree) + "    o = vec4(md_out);\n}\n")
    vertex = "#version 330 core\nvoid main() { gl_Position = vec4(vec2((gl_VertexID << 1) & 2, gl_VertexID & 2) * 2.0 - 1.0, 0.0, 1.0); }"
    prog = ctx.program(vertex_shader=vertex, fragment_shader=fragment)
    tex = ctx.texture((1, 1), 4, dtype="f4")
    fbo = ctx.framebuffer(color_attachments=[tex])
    fbo.use()
    ctx.vertex_array(prog, []).render(vertices=3)
    got = np.frombuffer(tex.read(), np.float32)[0]
    # float32 on the GPU, whose sin, log and pow may be a little out (Apple's software renderer:
    # 8e-4 on GLSL_CASES[4]); a real disagreement (a clamp, a guard, a wrong branch) is far more
    assert got == pytest.approx(want, rel=1e-4, abs=2e-3)


def test_cpu_only_code_is_refused_on_the_gpu():
    with pytest.raises(milkdrop_eel.EelError, match="per-frame"):
        milkdrop_eel.glsl(milkdrop_eel.parse("megabuf(1) = 2;"))


# ------------------------------------------------------------------------------------ HLSL
def test_hlsl_becomes_glsl_with_hlsls_conversions():
    code = milkdrop_hlsl.translate("""sampler sampler_pw_noise_lq;
float4 texsize_noise_lq;
static const float k = 0.5;
float3 tint(float3 input) { return lerp(input, input.zxy, k); }
shader_body
{
    float2 d = 0.1;
    float3 c = tex2D(sampler_main, uv + d);
    float4x3 m;
    float texture = frac(time);
    ret = 0.5;
    ret = mul(c, (float3x3)0);
}""")
    assert "void lumen_body()" in code and "shader_body" not in code
    assert "sampler sampler_pw" not in code and "texsize_noise_lq;" not in code    # the host declares them
    assert "const float k" in code and "static" not in code
    assert "vec3 tint(vec3 lumen_u_input)" in code
    assert "vec2 d = lumen_vec2(0.1);" in code and "vec3 c = lumen_vec3(tex2D(sampler_main, uv + d));" in code
    assert "mat4x3 m;" in code and "float lumen_u_texture = lumen_float(frac(time));" in code
    assert "ret = lumen_vec3(0.5);" in code
    assert milkdrop_hlsl.samplers("tex2D(sampler_pw_noise_lq, uv)")["sampler_pw_noise_lq"] == ("noise_lq", "nearest", "repeat")
    assert milkdrop_hlsl.samplers("sampler_fc_main")["sampler_fc_main"] == ("main", "linear", "clamp")
    assert milkdrop_hlsl.samplers("x")["sampler_main"] == ("main", "linear", None)       # the preset's wrap
    assert milkdrop_hlsl.texsizes("texsize_noise_lq.zw + texsize_clouds.xy") == ["noise_lq", "clouds"]


# ------------------------------------------------------------------------------- the tree
def test_presets_are_offered_under_shaders_milkdrop_with_their_folders(ctx, tmp_path):
    write(tmp_path / "Shaders" / "MilkDrop" / "NestDrop" / "Cream" / "A - One.milk", "[preset00]\nzoom=1.01\n")
    write(tmp_path / "Shaders" / "MilkDrop" / "Loose.milk", "[preset00]\nrot=0.01\n")
    write(tmp_path / "Shaders" / "MilkDrop" / "notes.milk", "not a preset")
    with make_host(ctx, None, folder=str(tmp_path)) as host:
        shaders = node_graph.describe(host)["menu"]
        shaders = next(i for i in shaders if i.get("label") == "Shaders")["items"]
        milk = next(i for i in shaders if i.get("label") == "MilkDrop")["items"]
        assert [i["label"] for i in milk] == ["NestDrop", "Loose"]
        cream = milk[0]["items"][0]
        assert cream["label"] == "Cream" and cream["items"][0]["module"] == "milkdrop_a_one"


def test_presets_of_the_same_name_in_two_packs_are_both_offered(ctx, tmp_path):
    milk = tmp_path / "Shaders" / "MilkDrop"
    write(milk / "Pack A" / "Tunnel.milk", "[preset00]\nzoom=1.01\n")
    write(milk / "Pack B" / "Tunnel.milk", "[preset00]\nzoom=0.99\n")
    write(milk / "Pack B" / "星.milk", "[preset00]\nrot=0.01\n")
    write(milk / "Pack B" / "月.milk", "[preset00]\nrot=0.02\n")
    found = milkdrop_sources.find([milk])
    ids = sorted(m.id for m in found)
    assert len(set(ids)) == 4 and "milkdrop_tunnel" in ids and "milkdrop_pack_b_tunnel" in ids
    with make_host(ctx, None, folder=str(tmp_path)) as host:            # the patch carries its id's key
        host.load_patch(one("milkdrop_pack_b_tunnel"))
        patch = host.patch()
    for d in (milk / "Pack A", milk / "Pack B"):
        for f in d.iterdir():
            f.unlink()
    with make_host(ctx, None, folder=str(tmp_path)) as host:
        host.load_patch(patch)
        assert host.graph.instances["md"].manifest.shader.preset.values["zoom"] == pytest.approx(0.99)


# ----------------------------------------------------------------------- frames by hand
BORDERS = """[preset00]
fDecay=1.0
fGammaAdj=2.0
fWaveAlpha=0.0
bTexWrap=0
zoom=1.0
warp=0.0
ob_size=0.1
ob_r=0.25
ob_g=0.0
ob_b=0.0
ob_a=1.0
ib_size=0.05
ib_r=0.0
ib_g=0.0
ib_b=0.5
ib_a=1.0
shapecode_0_enabled=1
shapecode_0_sides=4
shapecode_0_x=0.25
shapecode_0_y=0.75
shapecode_0_rad=0.1
shapecode_0_r=0.0
shapecode_0_g=0.5
shapecode_0_b=0.0
shapecode_0_a=1.0
shapecode_0_r2=0.0
shapecode_0_g2=0.5
shapecode_0_b2=0.0
shapecode_0_a2=1.0
shapecode_0_border_a=0.0
"""


BUSY = """[preset00]
fDecay=0.9
nMotionVectorsX=24
nMotionVectorsY=16
mv_a=0.8
mv_r=1.0
mv_dx=0.02
zoom=1.02
rot=0.03
fWaveAlpha=0.0
shapecode_0_enabled=1
shapecode_0_sides=5
shapecode_0_num_inst=40
shapecode_0_rad=0.05
shapecode_0_a=0.6
shapecode_0_g2=1.0
shapecode_0_a2=0.3
shapecode_0_border_a=0.7
shape_0_per_frame1=x = 0.5 + 0.4 * cos(instance * 0.7 + time); y = 0.5 + 0.4 * sin(instance * 1.3);
shape_0_per_frame2=sides = 3 + instance % 7; additive = instance % 3 == 0; textured = instance % 4 == 1;
shape_0_per_frame3=thick = instance % 2; a2 = if(above(instance, 30), 0, a2); border_a = instance % 5 * 0.2;
shape_0_per_frame4=tex_zoom = 1 + instance * 0.1; ang = instance * 0.3; spin = spin + 0.01; tex_ang = spin;
wavecode_0_enabled=1
wavecode_0_samples=512
wavecode_0_sep=20
wavecode_0_bDrawThick=1
wavecode_0_scaling=2.0
wavecode_0_smoothing=0.3
wavecode_0_a=1.0
wave_0_per_point1=n = n + 1; x = sample; y = 0.5 + value1 * 0.4 + 0.1 * sin(sample * 30 + time);
wave_0_per_point2=r = above(value2, 0); g = n / 1000; b = (sample * 7) % 2;
wavecode_1_enabled=1
wavecode_1_samples=40
wavecode_1_bUseDots=1
wave_1_per_point1=x = sample; y = 0.2 + 0.1 * value2;
"""


def test_whole_waves_and_shapes_at_once_draw_what_point_by_point_draws(ctx, tmp_path, monkeypatch):
    write(tmp_path / "Busy.milk", BUSY)
    frames = []
    for vector in (True, False):
        if not vector:
            monkeypatch.setattr(milkdrop_eel, "vector", lambda *a, **k: None)
        with make_host(ctx, [tmp_path], size=(320, 180)) as host:
            host.load_patch(one("milkdrop_busy"))
            store, owner = host.measurements, object()
            store.offer("audio/low", "audio/low", "unipolar", owner=owner)
            t = np.arange(2048) / 48000
            store.publish_samples("audio/wave", 0.7 * np.sin(2 * math.pi * 330 * t), owner=owner)
            run(host, 12)
            service = host.service("md", "milkdrop")
            assert [vec is not None for *_, vec in service.run_waves + service.run_shapes] == [vector] * 3
            assert not host.graph.errors
            frames.append((host.read_output("md"), dict(service.shape_vars[0]), dict(service.wave_vars[0])))
    (a, shape_a, wave_a), (b, shape_b, wave_b) = frames
    assert a.max() > 0.1
    assert np.abs(a - b).max() < 1e-6
    assert shape_a == pytest.approx(shape_b, rel=1e-9) and wave_a == pytest.approx(wave_b, rel=1e-9)
    assert wave_a["n"] == 12 * 512 and shape_a["spin"] == pytest.approx(12 * 40 * 0.01)


def test_borders_gamma_and_where_a_shape_lands(ctx, tmp_path):
    write(tmp_path / "Borders.milk", BORDERS)
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch(one("milkdrop_borders"))
        run(host, 3)
        frame = shader_value(host.read_output("md")[..., :3])                  # top row first
        h, w = frame.shape[:2]
        # the outer border, 10% of each side: red 0.25, shown twice as bright (gamma 2)
        for y, x in ((h // 2, 2), (2, w // 2), (h - 3, w // 2), (h // 2, w - 3)):
            assert frame[y, x] == pytest.approx([0.5, 0, 0], abs=0.01)
        # the inner border inside it: blue 0.5, at gamma 2 full
        assert frame[h // 2, int(w * 0.125)] == pytest.approx([0, 0, 1], abs=0.01)
        assert frame[h // 2, w // 2] == pytest.approx([0, 0, 0], abs=0.01)    # nothing in the middle
        # the shape: its centre at x 0.25 across, y 0.75 up (MilkDrop's y runs up): the top left
        assert frame[int(h * 0.25), int(w * 0.25)] == pytest.approx([0, 1, 0], abs=0.01)
        assert host.read_output("md")[..., 3].min() == 1.0                    # opaque
        host.apply_control_message("/lumensynth/md/gamma", [1.0])               # a parameter: its base value
        run(host, 3, start=1.0)
        assert shader_value(host.read_output("md")[h // 2, 2, :3]) == pytest.approx([0.25, 0, 0], abs=0.01)


def test_the_warp_moves_the_last_frame(ctx, tmp_path):
    """dx moves what was drawn across by dx of the width each frame (to the right: MilkDrop's
    u -= dx samples from the left); decay 1 keeps it."""
    text = BORDERS.replace("ob_a=1.0", "ob_a=0.0").replace("ib_a=1.0", "ib_a=0.0")
    text += "per_frame_1=dx = if(above(frame, 0), 0.25, 0);\n"
    text = text.replace("shapecode_0_enabled=1", "shapecode_0_enabled=1\nshape_0_per_frame1=a = below(frame, 1); a2 = a;")
    write(tmp_path / "Mover.milk", text)
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch(one("milkdrop_mover"))
        run(host, 1)
        first = shader_value(host.read_output("md")[..., 1])
        run(host, 1, start=1.0)
        moved = shader_value(host.read_output("md")[..., 1])
        h, w = first.shape
        cols = np.nonzero(first[int(h * 0.25)] > 0.5)[0]
        cols2 = np.nonzero(moved[int(h * 0.25)] > 0.5)[0]
        assert len(cols) and len(cols2)
        assert cols2.mean() == pytest.approx(cols.mean() + 0.25 * w, abs=1.5)


# -------------------------------------------------------------------------- the audio
def test_the_audio_input_reaches_the_preset(ctx, tmp_path):
    text = ("[preset00]\nfDecay=0\nnWaveMode=6\nfWaveAlpha=1\nfWaveParam=0\nwave_y=0.5\nbMaximizeWaveColor=1\n"
            "per_frame_1=q1 = bass;\n")
    write(tmp_path / "Ears.milk", text)
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch(one("milkdrop_ears"))
        run(host, 2)
        service = host.service("md", "milkdrop")
        assert service.frame_vars["bass"] == 1.0                              # no audio input: normal
        flat = host.read_output("md")[..., 1]
        rows = np.nonzero(flat.max(axis=1) > 0.5)[0]
        assert len(rows) <= 3                                                   # a still line across
        store = host.measurements
        owner = object()
        for name in ("audio/low", "audio/mid", "audio/high"):
            store.offer(name, name, "unipolar", owner=owner)
        store.publish({"audio/low": 0.5, "audio/mid": 0.5, "audio/high": 0.5})
        t = np.arange(2048) / 48000
        store.publish_samples("audio/wave", 0.8 * np.sin(2 * math.pi * 300 * t), owner=owner)
        run(host, 60, start=1.0)                                                # its long-term average settles
        store.publish({"audio/low": 0.8})                                       # a kick: +18 dB in the bass
        run(host, 1, start=3.0)
        assert service.frame_vars["bass"] > 2.0 and service.frame_vars["mid"] == pytest.approx(1.0, abs=0.1)
        wavy = host.read_output("md")[..., 1]
        assert len(np.nonzero(wavy.max(axis=1) > 0.5)[0]) > 10                 # the waveform: across many rows
        host.apply_control_message("/lumensynth/md/audio", [0.0])               # Audio response 0: steady
        run(host, 6, start=4.0)
        assert service.frame_vars["bass"] == pytest.approx(1.0)
        store.withdraw(owner)
        assert store.take().samples("audio/wave") is None


# --------------------------------------------------------------------- reference frames
@pytest.mark.parametrize("module,name", [("milkdrop_lumensynth_spiral_bloom", "milkdrop_spiral_bloom"),
                                         ("milkdrop_lumensynth_shader_tide", "milkdrop_shader_tide")])
def test_reference_frames(ctx, module, name):
    with make_host(ctx) as host:
        host.load_patch(one(module))
        run(host, 45)
        service = host.service("md", "milkdrop")
        assert service.fallbacks == []                                          # its shaders translated
        assert not host.graph.errors
        compare(host.read_output("md"), name, mean=2.5, worst=0.04)


def test_patch_carries_the_preset_and_reopens_without_it(ctx, tmp_path):
    with make_host(ctx) as host:
        host.load_patch(one("milkdrop_lumensynth_shader_tide", params={"zoom": 0.97}))
        run(host, 10)
        frame = host.read_output("md")
        patch = json.loads(json.dumps(host.patch()))
    md = patch["instances"][0]
    carried = patch["shaders"][md["module"]][md["version"]]
    assert carried == {"dialect": "milkdrop", "name": "LumenSynth - Shader Tide",
                       "text": open(TIDE, encoding="utf-8").read()}
    with make_host(ctx, []) as other:
        other.load_patch(patch)
        run(other, 10)
        assert np.abs(other.read_output("md") - frame).mean() < 2e-3
        assert other.graph.instances["md"].values.targets["zoom"] == 0.97


def test_a_live_edit_keeps_the_feedback_going(ctx):
    with make_host(ctx) as host:
        host.load_patch(one("milkdrop_lumensynth_spiral_bloom"))
        run(host, 20)
        before = host.read_output("md")
        assert host.service("md", "milkdrop").frame == 20
        host.add_instance({"id": "card", "module": "testcard"})                 # a live edit elsewhere
        after = host.service("md", "milkdrop")
        assert after.frame == 20 and after.frame_vars is not None
        host.set_time(host.time + 1 / 30)
        host.run_frame()
        assert after.frame == 21
        assert np.abs(host.read_output("md") - before).mean() < 0.05             # carried on, not started again


def test_picture_in_is_drawn_into_the_feedback(ctx, tmp_path):
    write(tmp_path / "Plain.milk", "[preset00]\nfDecay=0\nfGammaAdj=1\nfWaveAlpha=0\nzoom=1\nwarp=0\n")
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch({"instances": [{"id": "card", "module": "testcard"},
                                       {"id": "md", "module": "milkdrop_plain", "seed": 1, "params": {"source_mix": 1.0}}],
                         "wires": [{"from": ["card", "picture"], "to": ["md", "source"]}]})
        run(host, 2)
        got, card = host.read_output("md"), host.read_output("card")
        assert np.abs(got[..., :3] - card[..., :3] / np.maximum(card[..., 3:], 1e-6)).mean() < 0.02   # the right way up


# ---------------------------------------------------------------------------- Half size
HALF = (SIZE[0] // 2, SIZE[1] // 2)


def frame_sizes(service):
    """The sizes of what a preset draws into: its two frames, its result and its largest blur's."""
    return {tuple(t.size) for t in (*(tex for tex, _ in service.frames), service.result)} | {
        (service.blurs[0][0].size[0] * 2, service.blurs[0][0].size[1] * 2)}


def test_at_half_size_a_preset_draws_its_frames_at_half_size_and_lands_where_it_did(ctx, tmp_path):
    """Half size (scoobiekw/MagicLumenSynth#876): BORDERS, worked out by hand as above, at half size."""
    write(tmp_path / "Borders.milk", BORDERS)
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch(one("milkdrop_borders", params={"half_size": True}))
        run(host, 3)
        assert not host.graph.errors
        service = host.service("md", "milkdrop")
        assert host.graph.instances["md"].half.size == HALF and frame_sizes(service) == {HALF}
        assert service.frame_vars["pixelsx"] == HALF[0] and service.frame_vars["pixelsy"] == HALF[1]
        frame = shader_value(host.read_output("md")[..., :3])                  # the canvas's size, top row first
        h, w = frame.shape[:2]
        assert (w, h) == SIZE
        for y, x in ((h // 2, 2), (2, w // 2), (h - 3, w // 2), (h // 2, w - 3)):          # the outer border
            assert frame[y, x] == pytest.approx([0.5, 0, 0], abs=0.01)
        assert frame[h // 2, int(w * 0.125)] == pytest.approx([0, 0, 1], abs=0.01)         # the inner one inside it
        assert frame[h // 2, w // 2] == pytest.approx([0, 0, 0], abs=0.01)
        assert frame[int(h * 0.25), int(w * 0.25)] == pytest.approx([0, 1, 0], abs=0.01)   # the shape, at the top left
        assert host.read_output("md")[..., 3].min() == 1.0


def test_switching_half_size_starts_the_feedback_again_and_the_presets_code_carries_on(ctx):
    with make_host(ctx) as host:
        host.load_patch(one("milkdrop_lumensynth_spiral_bloom"))
        run(host, 20)
        service = host.service("md", "milkdrop")
        assert frame_sizes(service) == {SIZE} and host.graph.instances["md"].half is None
        variables = service.frame_vars
        host.apply_control_message("/lumensynth/md/half_size", [1])
        run(host, 1, start=1.0)
        assert frame_sizes(service) == {HALF}                                   # made again at half size
        assert service.frame == 21 and service.frame_vars is variables          # its frame count and variables went on
        assert host.read_output("md").shape == (SIZE[1], SIZE[0], 4)
        run(host, 20, start=1.0 + 1 / 30)
        assert not host.graph.errors and host.read_output("md")[..., :3].max() > 0.1    # and it draws
        host.apply_control_message("/lumensynth/md/half_size", [0])
        run(host, 1, start=2.0)
        assert frame_sizes(service) == {SIZE} and service.frame == 42


def test_picture_in_at_half_size_is_the_picture_made_smaller_the_right_way_up(ctx, tmp_path):
    write(tmp_path / "Plain.milk", "[preset00]\nfDecay=0\nfGammaAdj=1\nfWaveAlpha=0\nzoom=1\nwarp=0\n")
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch({"instances": [{"id": "card", "module": "markers"},
                                       {"id": "md", "module": "milkdrop_plain", "seed": 1,
                                        "params": {"source_mix": 1.0, "half_size": True}}],
                         "wires": [{"from": ["card", "picture"], "to": ["md", "source"]}]})
        run(host, 2)
        assert tuple(host.service("md", "milkdrop").converted.size) == HALF
        out = host.read_output("md")                                            # top row first
        assert out.shape == (SIZE[1], SIZE[0], 4)
        assert out[2, 2, 0] > 0.9 and out[2, 2, 1] < 0.1                        # red at the top-left
        assert out[2, -3, 1] > 0.9 and out[2, -3, 0] < 0.1                      # green at the top-right
        assert out[-3, -3, 2] > 0.9 and out[-3, -3, 0] < 0.1                    # blue at the bottom-right


# ---------------------------------------------------------------------------- importing
def test_import_finds_nestdrop_winamp_and_presets_in_downloads(ctx, tmp_path, monkeypatch):
    home, programs = tmp_path / "home", tmp_path / "Program Files"
    nest = home / "Desktop" / "NestDrop Classic" / "Plugins" / "Milkdrop2"
    write(nest / "Presets" / "Pack" / "A - One.milk", "[preset00]\nwarp_1=`shader_body { ret = tex2D(sampler_clouds, uv).xyz; }\n"
          "PSVERSION=2\n")
    (nest / "textures").mkdir(parents=True)
    Image.new("RGB", (4, 4), (255, 0, 0)).save(nest / "textures" / "clouds.png")
    write(programs / "Winamp" / "Plugins" / "Milkdrop2" / "presets" / "B.milk", "[preset00]\nzoom=1\n")
    found = milkdrop_sources.standard_dirs(home, {"ProgramFiles": str(programs)})
    assert found == [("Winamp", programs / "Winamp" / "Plugins" / "Milkdrop2" / "presets"),
                     ("NestDrop Classic", nest / "Presets")] or sorted(found) == sorted(
        [("Winamp", programs / "Winamp" / "Plugins" / "Milkdrop2" / "presets"), ("NestDrop Classic", nest / "Presets")])
    down = tmp_path / "Downloads"
    write(down / "C.milk", "[preset00]\nrot=0.1\n")
    write(down / "fake.milk", "not one")
    with zipfile.ZipFile(down / "Pack.zip", "w") as z:
        z.writestr("Deep/D.milk", "[preset00]\nrot=0.2\n")
    places = [("MilkDrop", name, d, True) for name, d in found] + [("MilkDrop", "Downloads", down, False)]
    monkeypatch.setattr(shader_import, "places", lambda: places)
    settings = tmp_path / "settings"
    offered = {p["name"]: p for p in shader_import.scan(settings)}
    assert offered["NestDrop Classic"]["files"] == [os.path.join("Pack", "A - One.milk")]
    assert sorted(offered["Downloads"]["files"]) == ["C.milk", os.path.join("Pack", "Deep", "D.milk")]
    copied = shader_import.bring_in(settings, {p["id"] for p in offered.values()})
    assert copied == 5                                                          # A, its texture, B, C, D
    milk = shader_folders.folders(settings)["MilkDrop"]
    assert (milk / "NestDrop Classic" / "textures" / "clouds.png").is_file()
    with make_host(ctx, None, folder=str(settings)) as host:
        host.load_patch(one("milkdrop_a_one", params={"source_mix": 0.0}))
        run(host, 1)
        assert host.service("md", "milkdrop").fallbacks == []
        assert shader_value(host.read_output("md")[10, 10, :3]) == pytest.approx([1, 0, 0], abs=0.01)  # its texture


# ------------------------------------------------------------------------ File > Add shader
CLOUDS = ("[preset00]\nPSVERSION=2\nwarp_1=`shader_body { ret = tex2D(sampler_fw_clouds, uv).xyz; }\n"
          "comp_1=`shader_body { ret = tex2D(sampler_main, uv).xyz + 0.0 * tex2D(sampler_rand00_tiled, uv).xyz"
          " + 0.0 * tex2D(sampler_nowhere, uv).xyz * texsize_nowhere.x; }\n")


def png(colour):
    out = io.BytesIO()
    Image.new("RGB", (4, 4), colour).save(out, "PNG")
    return out.getvalue()


def test_add_shader_from_a_path_brings_the_images_its_shaders_read(ctx, tmp_path):
    # MilkDrop's layout: Milkdrop2/presets/<pack>/x.milk, with the images in Milkdrop2/textures
    md2 = tmp_path / "Plugins" / "Milkdrop2"
    write(md2 / "presets" / "Pack" / "A - Clouds.milk", CLOUDS)
    (md2 / "textures").mkdir()
    for name, colour in (("clouds.png", (255, 0, 0)), ("tiled_a.jpg", (0, 255, 0)), ("Tiled_B.png", (0, 0, 255)),
                         ("other.png", (9, 9, 9))):
        Image.new("RGB", (4, 4), colour).save(md2 / "textures" / name)
    Image.new("RGB", (4, 4), (9, 9, 9)).save(md2 / "presets" / "tiled_photo.png")   # beside it, not a texture
    filename, text, extra = shader_sources.from_path(f'"{md2 / "presets" / "Pack" / "A - Clouds.milk"}"')
    assert (filename, text) == ("A - Clouds.milk", CLOUDS)
    assert sorted(extra) == ["Tiled_B.png", "clouds.png", "tiled_a.jpg"]        # rand00_tiled: every tiled*
    settings = tmp_path / "settings"
    with make_host(ctx, None, folder=str(settings)) as host:
        missing = []
        assert host.add_shader(filename, text, extra, missing) == "milkdrop_a_clouds"
        assert missing == ["nowhere"]
        milk = shader_folders.folders(settings)["MilkDrop"]
        assert (milk / "A - Clouds.milk").read_text(encoding="utf-8") == CLOUDS
        assert sorted(p.name for p in (milk / "textures").iterdir()) == ["Tiled_B.png", "clouds.png", "tiled_a.jpg"]
        host.load_patch(one("milkdrop_a_clouds", params={"source_mix": 0.0}))
        run(host, 1)
        assert shader_value(host.read_output("md")[10, 10, :3]) == pytest.approx([1, 0, 0], abs=0.01)
        patch = json.loads(json.dumps(host.patch()))
    with make_host(ctx, None, folder=str(settings)) as other:              # a patch carrying it finds them too
        other.load_patch(patch)
        run(other, 1)
        assert shader_value(other.read_output("md")[10, 10, :3]) == pytest.approx([1, 0, 0], abs=0.01)


def test_add_shader_keeps_a_picked_presets_images_and_leaves_kept_ones(ctx, tmp_path):
    settings = tmp_path / "settings"
    textures = shader_folders.folders(settings)["MilkDrop"] / "textures"
    textures.mkdir(parents=True)
    (textures / "clouds.png").write_bytes(png((0, 0, 255)))                  # kept before: stays as it is
    with make_host(ctx, None, folder=str(settings)) as host:
        missing = []
        host.add_shader("B.milk", CLOUDS, {"clouds.png": png((255, 0, 0)), "tiled_x.png": png((0, 255, 0)),
                                           "junk.png": png((1, 1, 1)), "notes.txt": b"no"}, missing)
        assert missing == ["nowhere"]
        assert sorted(p.name for p in textures.iterdir()) == ["clouds.png", "tiled_x.png"]
        assert (textures / "clouds.png").read_bytes() == png((0, 0, 255))
        host.add_shader("B.milk", CLOUDS)                                      # the same again: fine
        with pytest.raises(ManifestError, match="different preset called B"):
            host.add_shader("B.milk", CLOUDS.replace("PSVERSION=2", "PSVERSION=2\nzoom=0.9"))
        with pytest.raises(ManifestError, match="not a MilkDrop preset"):
            host.add_shader("C.milk", "not one")
        assert not (textures.parent / "C.milk").exists()


# ------------------------------------------------------- NestDrop's controls (#535)
MOVER = BORDERS.replace("ob_a=1.0", "ob_a=0.0").replace("ib_a=1.0", "ib_a=0.0").replace(
    "shapecode_0_enabled=1", "shapecode_0_enabled=1\nshape_0_per_frame1=a = below(frame, 1); a2 = a;")
MOTIONS = ("zoom", "rot", "warp", "dx", "dy", "sx", "sy")


def test_every_preset_has_nestdrops_controls_at_a_new_minor_version():
    m = milkdrop_sources.load_file(SPIRAL)
    p = {q.id: q for q in m.parameters}
    for pid, label in (("zoom_speed", "Zoom speed"), ("rot_speed", "Rotation speed"), ("warp_speed", "Warp speed"),
                       ("dx_speed", "Horizontal speed"), ("dy_speed", "Vertical speed"),
                       ("stretch_speed", "Stretch speed")):
        assert (p[pid].default, p[pid].name, p[pid].group) == (1.0, label, "Speeds")
    assert "strobe" not in p                                                   # a generic effect's job, not the preset's
    assert [p[k].default for k in ("bass_gain", "mid_gain", "treb_gain")] == [1.0, 1.0, 1.0]
    assert p["wave_override"].default == "preset" and len(p["wave_override"].choices) == 9
    major, minor, crc = m.version.split(".")
    assert (major, minor) == ("1", "1") and int(crc) == zlib.crc32(open(SPIRAL, encoding="utf-8").read().encode("utf-8"))


def test_the_speeds_run_the_presets_motion_faster_or_slower():
    """As NestDrop's speed faders: a frame's zoom and stretch to the speed's power (two frames'
    worth at 2), its rotation, warp and motion times the speed; 1 leaves every value as it is."""
    frame = {"zoom": 1.02, "rot": 0.1, "warp": 0.5, "dx": 0.01, "dy": -0.02, "sx": 0.99, "sy": 1.01, "q1": 3.0}
    assert milkdrop_controls.respeed(dict(frame), {}) == frame
    assert milkdrop_controls.respeed(dict(frame), {k: 1.0 for k, *_ in milkdrop_controls.SPEEDS}) == frame
    got = milkdrop_controls.respeed(dict(frame), {"zoom_speed": 2.0, "rot_speed": -1.0, "warp_speed": 0.0,
                                              "dx_speed": 3.0, "dy_speed": 0.5, "stretch_speed": 2.0})
    assert got["zoom"] == pytest.approx(1.02 * 1.02)                           # two frames' zoom
    assert got["rot"] == pytest.approx(-0.1)                                   # turned back
    assert got["warp"] == 0.0                                                  # held still
    assert (got["dx"], got["dy"]) == (pytest.approx(0.03), pytest.approx(-0.01))
    assert (got["sx"], got["sy"]) == (pytest.approx(0.99 ** 2), pytest.approx(1.01 ** 2))
    assert got["q1"] == 3.0
    assert milkdrop_controls.respeed({"zoom": 1.05}, {"zoom_speed": 0.0})["zoom"] == 1.0      # no zoom


def test_the_wave_mode_and_gains_as_stated():
    assert milkdrop_controls.wave_override({"wave_mode": 5.0}, {})["wave_mode"] == 5.0      # the preset's own
    assert milkdrop_controls.wave_override({"wave_mode": 5.0}, {"wave_override": "circle"})["wave_mode"] == 0.0
    assert milkdrop_controls.wave_override({"wave_mode": 5.0}, {"wave_override": "double_line"})["wave_mode"] == 7.0
    sound = {"bass": 1.5, "mid": 1.0, "treb": 0.5, "bass_att": 1.2, "mid_att": 1.0, "treb_att": 0.8,
             "vol": 1.0, "vol_att": 1.0}
    assert milkdrop_controls.gained(sound, {}) == sound
    got = milkdrop_controls.gained(sound, {"bass_gain": 2.0, "mid_gain": 1.0, "treb_gain": 0.0})
    assert (got["bass"], got["bass_att"], got["mid"], got["treb"], got["treb_att"]) == (3.0, 2.4, 1.0, 0.0, 0.0)
    assert got["vol"] == pytest.approx(4.0 / 3) and got["vol_att"] == pytest.approx(3.4 / 3)


CONTROLLED = ("[preset00]\nfDecay=0.9\nnWaveMode=2\nper_frame_1=zoom = 1.05; rot = 0.2; warp = 2; dx = 0.01; "
              "dy = 0.02; sx = 1.1; sy = 0.9; wave_mode = 3;\n")


def test_the_controls_change_the_per_frame_variables_the_preset_runs_with(ctx, tmp_path):
    write(tmp_path / "Controlled.milk", CONTROLLED)
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch(one("milkdrop_controlled"))
        run(host, 2)
        fv = host.service("md", "milkdrop").frame_vars
        assert [fv[k] for k in MOTIONS] == [1.05, 0.2, 2.0, 0.01, 0.02, 1.1, 0.9]   # the defaults: as the code set them
        assert fv["wave_mode"] == 3.0 and fv["bass"] == 1.0 and fv["vol"] == 1.0
        for pid, v in (("zoom_speed", 2.0), ("rot_speed", 0.5), ("warp_speed", 0.0), ("dx_speed", -1.0),
                       ("dy_speed", 1.5), ("stretch_speed", 2.0), ("bass_gain", 2.0), ("treb_gain", 0.5)):
            host.apply_control_message(f"/lumensynth/md/{pid}", [v])
        host.apply_control_message("/lumensynth/md/wave_override", ["line"])
        run(host, 40, start=1.0)                                               # past the glide
        fv = host.service("md", "milkdrop").frame_vars
        assert [fv[k] for k in MOTIONS] == pytest.approx([1.05 ** 2, 0.1, 0.0, -0.01, 0.03, 1.1 ** 2, 0.9 ** 2])
        assert fv["wave_mode"] == 6.0
        assert (fv["bass"], fv["mid"], fv["treb"]) == pytest.approx((2.0, 1.0, 0.5))
        assert fv["vol"] == pytest.approx(3.5 / 3)


def shape_column(host):
    g = shader_value(host.read_output("md")[..., 1])
    cols = np.nonzero(g[int(g.shape[0] * 0.25)] > 0.5)[0]
    assert len(cols)
    return cols.mean(), g.shape[1]


@pytest.mark.parametrize("code", ["per_frame_1=dx = if(above(frame, 0), 0.125, 0);",
                                  "per_pixel_1=dx = dx + if(above(frame, 0), 0.125, 0);"])
def test_horizontal_speed_moves_the_picture_further_from_per_frame_and_per_pixel_code(ctx, tmp_path, code):
    """dx 0.125 a frame at Horizontal speed 2 moves the shape a quarter of the width in one frame,
    whether the per-frame code sets it or the per-pixel code adds it (scaled in the mesh)."""
    write(tmp_path / "Mover.milk", MOVER + code + "\n")
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch(one("milkdrop_mover", params={"dx_speed": 2.0}))
        run(host, 1)
        before, w = shape_column(host)
        run(host, 1, start=1.0)
        after, _ = shape_column(host)
        assert after == pytest.approx(before + 0.25 * w, abs=1.5)


@pytest.mark.parametrize("module", ["milkdrop_lumensynth_spiral_bloom", "milkdrop_lumensynth_shader_tide"])
def test_the_controls_defaults_draw_the_preset_exactly_as_before(ctx, module):
    """Every control set to its default draws the same frames as none set (a patch from before
    them), and the reference frames, rendered before them, still match."""
    defaults = {c.id: c.default for c in milkdrop_sources.CONTROLS}
    frames = []
    for params in ({}, defaults):
        with make_host(ctx) as host:
            host.load_patch(one(module, params=params))
            run(host, 45)
            frames.append(host.read_output("md"))
    assert np.array_equal(frames[0], frames[1])


def test_a_patch_pinned_before_the_controls_opens_with_them(ctx, tmp_path):
    with make_host(ctx) as host:
        host.load_patch(one("milkdrop_lumensynth_shader_tide", params={"zoom": 0.97}))
        run(host, 10)
        frame = host.read_output("md")
        patch = json.loads(json.dumps(host.patch()))
    md = patch["instances"][0]
    old = "1.0." + md["version"].split(".")[2]                                  # as a patch saved before #535 pins it
    patch["shaders"][md["module"]] = {old: patch["shaders"][md["module"]][md["version"]]}
    md["version"] = old
    with make_host(ctx, []) as other:                                           # carried in the patch
        other.load_patch(patch)
        run(other, 10)
        assert np.abs(other.read_output("md") - frame).mean() < 2e-3
        assert other.graph.instances["md"].manifest.version.startswith("1.1.")
    del patch["shaders"]
    with make_host(ctx) as other:                                               # found in the Shaders folder
        other.load_patch(patch)
        assert other.graph.instances["md"].manifest.version.startswith("1.1.")
