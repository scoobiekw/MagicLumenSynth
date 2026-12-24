"""ISF and Shadertoy shaders as modules (#172): shaders read unchanged, their inputs as ports and
parameters, their built-in variables from the host, their passes and persistent buffers run, and
reference frames to compare with.

The ISF shaders in tests/shaders/isf come from the ISF editor's library (https://editor.isf.video/shaders;
tests/shaders/README.md says which), as they are there. The reference frames in tests/shaders/reference
were rendered by this host and checked by eye; where a shader's result can be worked out another
way (Life's rules, a transition's ends, a flat colour), the tests check that too. Set
LUMENSYNTH_UPDATE_REFERENCES=1 to write them again.

The input to effects is the testcard test module: detail everywhere, and a disc that moves."""
import io
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from PIL import Image  # noqa: E402

from lumensynth import Host  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.shader_host import evaluate  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
SHADERS = os.path.join(ROOT, "tests", "shaders")
ISF = os.path.join(SHADERS, "isf")
REFERENCE = os.path.join(SHADERS, "reference")
SIZE = (128, 72)
UPDATE = bool(os.environ.get("LUMENSYNTH_UPDATE_REFERENCES"))


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, shader_dirs=(ISF,), folder=None, size=SIZE):
    return Host(size, ctx=ctx, module_dirs=[TEST_MODULES], shader_dirs=list(shader_dirs), folder=folder)


def srgb8(linear_rgba):
    """A frame as a viewer sees it: un-premultiplied, sRGB-encoded, 8-bit RGBA."""
    a = np.clip(linear_rgba[..., 3:4], 0, 1)
    c = np.where(a > 0, linear_rgba[..., :3] / np.maximum(a, 1e-6), 0)
    c = np.clip(c, 0, 1)
    c = np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)
    return (np.concatenate([c, a], axis=-1) * 255 + 0.5).astype(np.uint8)


def shader_value(linear):
    """What a shader wrote (sRGB value, 0..1) for a channel the host decoded to linear light."""
    c = np.clip(np.asarray(linear, dtype=float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def compare(frame, name, mean=1.5, worst=0.02):
    """`frame` (linear, from read_output) against its reference: the mean difference under `mean`
    (of 255) and no more than `worst` of the pixels off by more than 24 (drivers differ a little)."""
    got = srgb8(frame)
    path = os.path.join(REFERENCE, name + ".png")
    if UPDATE or not os.path.exists(path):
        os.makedirs(REFERENCE, exist_ok=True)
        Image.fromarray(got).save(path)
        if not UPDATE:
            pytest.fail(f"no reference frame {name}.png: written now, check it by eye")
    want = np.asarray(Image.open(path).convert("RGBA"))
    diff = np.abs(got.astype(int) - want.astype(int))
    assert diff.mean() < mean, f"{name}: mean difference {diff.mean():.2f}"
    assert (diff.max(axis=-1) > 24).mean() <= worst, f"{name}: {(diff.max(axis=-1) > 24).mean():.3f} of pixels differ"


def run(host, frames, start=0.0, fps=30.0, watch=None):
    host.watch(watch or list(host.graph.instances))
    for f in range(frames):
        host.set_time(start + f / fps)
        host.run_frame()


def card_patch(*instances, wires=()):
    """A patch with a testcard (card) and a moved one (card2), and `instances` (dicts)."""
    return {"instances": [{"id": "card", "module": "testcard"},
                          {"id": "card2", "module": "testcard", "params": {"shift": 0.3}}, *instances],
            "wires": [{"from": [a, "picture"], "to": [b, port]} for a, b, port in wires]}


# ------------------------------------------------------------------------------ manifests
def test_isf_inputs_become_ports_and_parameters(ctx):
    with make_host(ctx) as host:
        paper = host.registry.get("isf_graph_paper")
        assert paper.name == "Graph Paper" and paper.inputs == () and [o.id for o in paper.outputs] == ["picture"]
        p = {q.id: q for q in paper.parameters}
        assert p["bgColor"].type == "color" and p["bgColor"].default == "#f0f0f7"      # 0.94, 0.94, 0.97
        assert p["bgColor.alpha"].type == "float" and p["bgColor.alpha"].default == 1.0  # the alpha's home
        assert p["majorDivisions"].type == "choice" and p["majorDivisions"].default == "3"
        assert p["majorDivisions"].choices[:3] == ("0", "1", "2")
        assert p["TIME"].rate and p["TIME"].default == 1.0
        assert not paper.mix
        assert dict(paper.about)["description"] == "Draws basic graph paper"
        assert dict(paper.about)["categories"] == "Generator"

        flow = host.registry.get("isf_optical_flow_distort")
        assert [i.id for i in flow.inputs] == ["inputImage"] and flow.mix          # one image: an Effect
        q = {x.id: x for x in flow.parameters}
        assert q["amt"].range == (0.0, 1.0) and q["amt"].default == 0.5 and q["amt"].name == "Distortion Amount"
        assert q["resetNow"].type == "trigger"                                     # an event
        assert dict(flow.about)["credit"].startswith("by VIDVOX")
        assert [p.target for p in flow.shader.passes] == ["maskBuffer", "delayBuffer", "lumen_pass2"]

        bars = host.registry.get("isf_bar_transition")
        assert [i.id for i in bars.inputs] == ["to", "from"] and not bars.mix   # two images: a transition
        assert bars.version.startswith("1.0.")


def test_point_bool_and_long_inputs(ctx, tmp_path):
    (tmp_path / "Points.fs").write_text("""/*{"INPUTS": [
        {"NAME": "where", "TYPE": "point2D", "DEFAULT": [0.25, 0.75], "MIN": [0, 0], "MAX": [1, 1]},
        {"NAME": "on", "TYPE": "bool", "DEFAULT": true},
        {"NAME": "pick", "TYPE": "long", "VALUES": [2, 5, 9], "LABELS": ["two", "five", "nine"], "DEFAULT": 5},
        {"NAME": "wave", "TYPE": "audio"}]}*/
void main() { gl_FragColor = vec4(where.x, where.y, on ? float(pick) / 10.0 : 0.0, 1.0); }
""")
    with make_host(ctx, [tmp_path]) as host:
        m = host.registry.get("isf_points")
        ids = [p.id for p in m.parameters]
        assert ids[:4] == ["where.x", "where.y", "on", "pick"]
        assert m.parameter("pick").choices == ("two", "five", "nine") and m.parameter("pick").default == "five"
        assert m.inputs[0].name == "wave (Wave)" and "needs" not in dict(m.about)     # scoobiekw/MagicLumenSynth#384
        host.load_patch({"instances": [{"id": "p", "module": "isf_points"}], "wires": []})
        run(host, 1)
        assert shader_value(host.read_output("p")[0, 0, :3]) == pytest.approx([0.25, 0.75, 0.5], abs=0.01)
        host.apply_control_message("/lumensynth/p/WHERE.X", [0.5])                 # addresses ignore case
        host.apply_control_message("/lumensynth/p/pick", ["nine"])
        run(host, 1, start=5.0)
        assert shader_value(host.read_output("p")[0, 0, :3]) == pytest.approx([0.5, 0.75, 0.9], abs=0.01)
        host.apply_control_message("/lumensynth/p/on", [0])
        run(host, 1, start=6.0)
        assert shader_value(host.read_output("p")[0, 0, 2]) == pytest.approx(0.0, abs=0.01)


# ------------------------------------------------------------------------- reference frames
def test_graph_paper(ctx):
    with make_host(ctx) as host:
        host.load_patch({"instances": [{"id": "paper", "module": "isf_graph_paper"}], "wires": []})
        run(host, 2)
        frame = host.read_output("paper")
        compare(frame, "graph_paper")
        # most of the page is the background colour, as the shader's DEFAULT gives it
        px = srgb8(frame).reshape(-1, 4)
        colours, counts = np.unique(px, axis=0, return_counts=True)
        assert tuple(colours[counts.argmax()][:3]) == pytest.approx((240, 240, 247), abs=1)
        assert colours[counts.argmax()][3] == 255


@pytest.mark.parametrize("module,name,params,mean,worst", [
    ("isf_triple_rotate", "triple_rotate", {"angle1": 0.1, "angle2": 0.3, "angle3": 0.6, "radius2": 0.3}, 1.5, 0.02),
    # a fine halftone, mostly edges: renderers differ more (Apple's software renderer on CI: a mean
    # of 2.06, and 4.5% of pixels off by more than 24)
    ("isf_line_screen", "line_screen", {"sharpness": 0.2, "angle": 0.3}, 2.5, 0.06),
])
def test_effects(ctx, module, name, params, mean, worst):
    with make_host(ctx) as host:
        host.load_patch(card_patch({"id": "fx", "module": module, "params": params}, wires=[("card", "fx", "inputImage")]))
        run(host, 2)
        compare(host.read_output("fx"), name, mean=mean, worst=worst)
        host.apply_control_message("/lumensynth/fx/mix", [0.0])      # an Effect gets Mix: 0 is the input
        run(host, 1, start=10.0)
        assert np.allclose(host.read_output("fx"), host.read_output("card"), atol=1e-4)


def test_bar_transition(ctx):
    with make_host(ctx) as host:
        host.load_patch(card_patch({"id": "bars", "module": "isf_bar_transition",
                                    "params": {"noise": 0.0, "progress": 0.4, "barWidth": 10}},
                                   wires=[("card", "bars", "to"), ("card2", "bars", "from")]))
        run(host, 2)
        compare(host.read_output("bars"), "bar_transition")
        for progress, shows in ((0.0, "card2"), (1.0, "card")):        # its ends: from, then to
            host.apply_control_message("/lumensynth/bars/progress", [progress])
            run(host, 1, start=20.0 + progress)
            assert np.abs(srgb8(host.read_output("bars")).astype(int) - srgb8(host.read_output(shows))).max() <= 1


def test_optical_flow_distort_multi_pass_persistent(ctx):
    with make_host(ctx) as host:
        host.load_patch(card_patch({"id": "flow", "module": "isf_optical_flow_distort"},
                                   wires=[("card", "flow", "inputImage")]))
        run(host, 5)
        host.apply_control_message("/lumensynth/card/shift", [0.15])         # the disc moves: flow
        run(host, 6, start=1.0)
        compare(host.read_output("flow"), "optical_flow_distort", mean=2.5, worst=0.04)
        service = host.service("flow", "shader")
        assert set(service.buffers) == {"maskBuffer", "delayBuffer", "lumen_pass2"}
        assert service.frames == 11                                           # FRAMEINDEX, the warm-up not counted


def conway(cells):
    """One step of Life.fs's rules on a 0/1 grid, the edges repeating (as its clamped reads do)."""
    p = np.pad(cells, 1, mode="edge")
    n = sum(p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx]
            for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dx, dy) != (0, 0))
    return np.where(cells > 0, (n >= 2) & (n < 4), (n > 2) & (n < 4)).astype(np.uint8)


def assert_follows_conway(ctx, after, before):
    """`after` is one step of Conway's rules on `before`. Exactly, except on macOS's Apple Software
    Renderer: Life.fs reads its neighbours through filtered reads at coordinates its vertex shader
    passes on, which that renderer interpolates a little off the texel centres, so a few cells
    read wrong (CI). There, at most 5% of the cells alive in either may differ: a grid that
    didn't follow the rules differs in most of them."""
    want = conway(before)
    if "Apple Software" not in ctx.info.get("GL_RENDERER", ""):
        assert np.array_equal(after, want)
        return
    alive = np.count_nonzero(after | want)
    assert alive and np.count_nonzero(after != want) <= 0.05 * alive


def test_life_follows_its_rules_and_restarts(ctx):
    """Life (its own vertex shader, a persistent 8-bit buffer, TIME from 0 and an event): it seeds
    itself while TIME < 0.5, then each frame is one step of Conway's rules on the one before."""
    with make_host(ctx) as host:
        host.load_patch({"instances": [{"id": "life", "module": "isf_life"}], "wires": []})
        run(host, 20)                                                         # TIME 0 .. 0.63: seeded, then running
        before = (host.read_output("life")[..., 0] > 0.5).astype(np.uint8)[::-1]
        assert 0.05 < before.mean() < 0.6
        run(host, 1, start=1.0)
        after = (host.read_output("life")[..., 0] > 0.5).astype(np.uint8)[::-1]
        assert_follows_conway(ctx, after, before)
        for _ in range(30):                                                  # it dies down
            host.set_time(host.time + 1 / 30)
            host.run_frame()
        settled = (host.read_output("life")[..., 0] > 0.5).mean()
        host.apply_control_message("/lumensynth/life/restartNow", [])         # the event: seeds again
        host.set_time(host.time + 1 / 30)
        host.run_frame()
        assert (host.read_output("life")[..., 0] > 0.5).mean() > settled + 0.05


# --------------------------------------------------------------------------------- time
TIMER = """/*{"INPUTS": [], "PASSES": [{"TARGET": "t", "FLOAT": true}]}*/
void main() { gl_FragColor = vec4(TIME / 100.0, TIMEDELTA, float(FRAMEINDEX) / 1000.0, 1.0); }
"""


def times(host, iid="timer"):
    """(TIME, TIMEDELTA, FRAMEINDEX) as the shader last saw them."""
    v = shader_value(host.read_output(iid)[0, 0, :3])
    return v[0] * 100, v[1], round(v[2] * 1000)


def test_time_follows_the_master_clock_with_a_speed(ctx, tmp_path):
    (tmp_path / "Timer.fs").write_text(TIMER)
    with make_host(ctx, [tmp_path]) as host:
        host.set_time(3.0)
        host.load_patch({"instances": [{"id": "timer", "module": "isf_timer"}], "wires": []})
        run(host, 1, start=3.0)
        assert times(host) == pytest.approx((0.0, 0.0, 0), abs=0.02)        # it starts at 0
        run(host, 1, start=4.0)
        assert times(host) == pytest.approx((1.0, 1.0, 1), abs=0.02)
        host.apply_control_message("/lumensynth/timer/TIME", [2.0])          # twice as fast
        run(host, 1, start=9.0)
        t, _, _ = times(host)
        assert t == pytest.approx(1.0 + 0.05 * 1.5 + 4.95 * 2.0, abs=0.02)   # the speed glides in 0.05 s
        host.apply_control_message("/lumensynth/timer/TIME", [0.0])          # stopped
        run(host, 1, start=10.0)
        stopped = times(host)[0]
        run(host, 1, start=12.0)
        assert times(host)[0] == pytest.approx(stopped, abs=0.01)
        host.apply_control_message("/lumensynth/timer/TIME/mod/depth", [0.25])   # it can be modulated
        assert host.graph.instances["timer"].values.mods["TIME"]


def test_time_per_beat_keeps_in_step_with_the_bar(ctx, tmp_path):
    (tmp_path / "Timer.fs").write_text(TIMER)
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch({"instances": [{"id": "timer", "module": "isf_timer", "per_beat": ["TIME"]}], "wires": []})
        run(host, 1)
        beat = host.clock.beat
        run(host, 1, start=2.0)
        assert times(host)[0] == pytest.approx(host.clock.beat - beat, abs=0.02)    # one per beat
        assert host.patch()["instances"][0]["per_beat"] == ["TIME"]


# ------------------------------------------------------------- patches, Presets, OSC, errors
def test_patch_carries_the_shader_and_reopens_without_it(ctx, tmp_path):
    with make_host(ctx) as host:
        host.load_patch(card_patch({"id": "fx", "module": "isf_triple_rotate"}, wires=[("card", "fx", "inputImage")]))
        host.apply_control_message("/lumensynth/fx/angle2", [0.4])
        run(host, 2, start=1.0)                                             # the glide done
        frame = host.read_output("fx")
        patch = host.patch()
    fx = next(i for i in patch["instances"] if i["id"] == "fx")
    assert fx["params"]["angle2"] == 0.4
    carried = patch["shaders"][fx["module"]][fx["version"]]
    assert carried["dialect"] == "isf" and "Triple Rotate" in carried["name"]
    assert carried["text"] == open(os.path.join(ISF, "Triple Rotate.fs"), encoding="utf-8").read()   # unchanged
    assert set(carried) == {"dialect", "name", "text"}                      # not where it was found
    patch = json.loads(json.dumps(patch))
    with make_host(ctx, []) as other:                                       # another machine: no shaders folder
        other.load_patch(patch)
        run(other, 2)
        assert np.allclose(other.read_output("fx"), frame, atol=2e-3)


def test_a_changed_file_keeps_old_patches_as_they_were(ctx, tmp_path):
    (tmp_path / "Flat.fs").write_text('/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(1.0, 0.0, 0.0, 1.0); }\n')
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch({"instances": [{"id": "flat", "module": "isf_flat"}], "wires": []})
        patch = host.patch()
        (tmp_path / "Flat.fs").write_text('/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(0.0, 0.0, 1.0, 1.0); }\n')
        host.registry.rescan()
        assert host.registry.get("isf_flat").version != patch["instances"][0]["version"]    # new instances: blue
        host.load_patch(patch)                                              # the patch: still red
        run(host, 1)
        assert shader_value(host.read_output("flat")[0, 0, :3]) == pytest.approx([1, 0, 0], abs=0.01)


def test_presets_and_osc_reach_shader_inputs(ctx, tmp_path):
    with make_host(ctx, folder=str(tmp_path)) as host:
        host.load_patch({"instances": [{"id": "paper", "module": "isf_graph_paper"}], "wires": []})
        host.apply_control_message("/lumensynth/paper/bgColor", ["#203040"])
        host.apply_control_message("/lumensynth/paper/majorDivisions", ["5"])
        host.save_preset("paper", "dark")
        host.apply_control_message("/lumensynth/paper/bgColor", ["#ffffff"])
        host.recall_preset("paper", "dark")
        v = host.graph.instances["paper"].values.targets
        assert v["bgColor"] == "#203040" and v["majorDivisions"] == "5"
        addresses = dict(host.controls())
        assert addresses["/lumensynth/paper/bgColor"] == ["#203040"]
        assert "/lumensynth/paper/bgColor.alpha/norm" in addresses


def test_a_shader_that_does_not_compile_shows_its_error_and_the_show_goes_on(ctx, tmp_path):
    (tmp_path / "Broken.fs").write_text('/*{"INPUTS": [{"NAME": "inputImage", "TYPE": "image"}]}*/\n'
                                        'void main() { gl_FragColor = nonsense(); }\n')
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch(card_patch({"id": "bad", "module": "isf_broken"}, wires=[("card", "bad", "inputImage")]))
        error = host.status()["errors"]["bad"]
        assert "didn't compile" in error
        run(host, 3)                                                        # frames keep coming
        assert np.allclose(host.read_output("bad"), host.read_output("card"))   # its input passes through


def test_files_that_are_not_shaders_are_passed_over(ctx, tmp_path):
    (tmp_path / "notes.json").write_text('{"just": "notes"}')
    (tmp_path / "plain.fs").write_text("void main() {}\n")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "Deep.fs").write_text('/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(1.0); }\n')
    with make_host(ctx, [tmp_path]) as host:
        shaders = [i for i in host.registry.ids() if i.startswith(("isf_", "shadertoy_"))]
        assert shaders == ["isf_deep"]


def test_add_shader_keeps_it_in_the_settings_folder(ctx, tmp_path):
    with make_host(ctx, shader_sources.shader_dirs(str(tmp_path)), folder=str(tmp_path)) as host:
        mid = host.add_shader("My Glow.fs", '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(0.5); }\n')
        assert mid == "isf_my_glow" and (tmp_path / "Shaders" / "ISF" / "My Glow.fs").is_file()
        assert "isf_my_glow" in host.registry.ids()
        with pytest.raises(ManifestError):
            host.add_shader("nope.fs", "void main() {}")
        tabs = {"Image": "void mainImage(out vec4 c, in vec2 f) { c = vec4(1.0); }"}
        assert host.add_shader("Pasted.json", shader_sources.pasted(tabs, "Pasted")) == "shadertoy_pasted"


def test_imported_images_and_size_expressions(ctx, tmp_path):
    Image.new("RGB", (4, 2), (255, 0, 0)).save(tmp_path / "red.png")
    (tmp_path / "Imported.fs").write_text("""/*{"INPUTS": [{"NAME": "scale", "TYPE": "float", "DEFAULT": 4, "MIN": 1, "MAX": 8}],
 "IMPORTED": {"logo": {"PATH": "red.png"}},
 "PASSES": [{"TARGET": "small", "WIDTH": "floor($WIDTH / $scale)", "HEIGHT": "$HEIGHT / 4.0"}, {}]}*/
void main() {
    if (PASSINDEX == 0) gl_FragColor = vec4(IMG_NORM_PIXEL(logo, vec2(0.5)).r, RENDERSIZE / 100.0, 1.0);
    else gl_FragColor = IMG_NORM_PIXEL(small, isf_FragNormCoord);
}
""")
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch({"instances": [{"id": "imp", "module": "isf_imported"}], "wires": []})
        run(host, 1)
        assert host.service("imp", "shader").buffers["small"].size == (32, 18)
        assert shader_value(host.read_output("imp")[0, 0, :3]) == pytest.approx([1.0, 0.32, 0.18], abs=0.01)


def test_a_carried_shader_finds_its_imported_images_where_it_opens(ctx, tmp_path):
    text = """/*{"INPUTS": [], "IMPORTED": {"logo": {"PATH": "red.png"}}}*/
void main() { gl_FragColor = IMG_NORM_PIXEL(logo, vec2(0.5)); }
"""
    here, there = tmp_path / "here", tmp_path / "there" / "Some Pack"
    for d, colour in ((here, (255, 0, 0)), (there, (0, 255, 0))):
        d.mkdir(parents=True)
        Image.new("RGB", (2, 2), colour).save(d / "red.png")
    (here / "Logo.fs").write_text(text)
    with make_host(ctx, [here]) as host:
        host.load_patch({"instances": [{"id": "logo", "module": "isf_logo"}], "wires": []})
        patch = json.loads(json.dumps(host.patch()))
    with make_host(ctx, [tmp_path / "there"]) as other:                    # its images, in another folder
        other.load_patch(patch)
        run(other, 1)
        assert shader_value(other.read_output("logo")[0, 0, :3]) == pytest.approx([0, 1, 0], abs=0.01)


def test_add_shader_with_its_vertex_shader_and_images(ctx, tmp_path):
    fs = open(os.path.join(ISF, "Line Screen.fs"), encoding="utf-8").read()
    vs = open(os.path.join(ISF, "Line Screen.vs"), "rb").read()
    with make_host(ctx, shader_sources.shader_dirs(str(tmp_path)), folder=str(tmp_path)) as host:
        assert host.add_shader("Line Screen.fs", fs, {"Line Screen.vs": vs}) == "isf_line_screen"
        assert (tmp_path / "Shaders" / "ISF" / "Line Screen" / "Line Screen.vs").read_bytes() == vs
        assert host.registry.get("isf_line_screen").shader.source["vertex"] == vs.decode("utf-8").replace("\r\n", "\n")
        imported = '/*{"INPUTS": [], "IMPORTED": {"logo": {"PATH": "red.png"}}}*/\nvoid main() { gl_FragColor = IMG_NORM_PIXEL(logo, vec2(0.5)); }\n'
        with pytest.raises(ManifestError, match="pick its IMPORTED image red.png"):
            host.add_shader("Logo.fs", imported)
        png = io.BytesIO()
        Image.new("RGB", (2, 2), (255, 0, 0)).save(png, "PNG")
        host.add_shader("Logo.fs", imported, {"red.png": png.getvalue()})
        assert (tmp_path / "Shaders" / "ISF" / "Logo" / "red.png").is_file()
        host.load_patch({"instances": [{"id": "logo", "module": "isf_logo"}], "wires": []})
        run(host, 1)
        assert shader_value(host.read_output("logo")[0, 0, :3]) == pytest.approx([1, 0, 0], abs=0.01)
        flat = '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(1.0); }\n'
        host.add_shader("Flat.fs", flat)
        host.add_shader("Flat.fs", flat)                                     # the same again: fine
        with pytest.raises(ManifestError, match="different shader called Flat"):
            host.add_shader("Flat.fs", flat.replace("1.0", "0.5"))


def test_size_expressions():
    names = {"WIDTH": 1920, "HEIGHT": 1080, "blur": 2.0}
    assert evaluate("$WIDTH/16.0", names) == 120
    assert evaluate("floor($HEIGHT * 0.3) + max($blur, 1)", names) == 326
    for bad in ("__import__('os')", "$nope", "WIDTH.real"):
        with pytest.raises(ValueError):
            evaluate(bad, names)


def test_live_edit_keeps_a_feedback_shader_going(ctx):
    with make_host(ctx) as host:
        host.load_patch({"instances": [{"id": "life", "module": "isf_life"}], "wires": []})
        run(host, 25)
        before = (host.read_output("life")[..., 0] > 0.5).astype(np.uint8)[::-1]
        host.add_instance({"id": "paper", "module": "isf_graph_paper"})       # a live edit elsewhere
        assert host.service("life", "shader").frames == 25
        host.set_time(host.time + 1 / 30)
        host.run_frame()                                                     # it carries on from where it was
        after = (host.read_output("life")[..., 0] > 0.5).astype(np.uint8)[::-1]
        assert_follows_conway(ctx, after, before)


# ------------------------------------------------------------------------------ Shadertoy
FEEDBACK_TABS = {
    "Common": "float half_of(float x) { return 0.5 * x; }\n",
    "Buffer A": ("void mainImage(out vec4 fragColor, in vec2 fragCoord)\n{\n"
                 "    vec4 last = texture(iChannel0, fragCoord / iResolution.xy);\n"
                 "    fragColor = iFrame == 0 ? vec4(0.0) : last + vec4(0.1, 0.0, 0.0, 0.0);\n}\n"),
    "Image": ("void mainImage(out vec4 fragColor, in vec2 fragCoord)\n{\n"
              "    float m = iMouse.z > 0.0 ? iMouse.x / iResolution.x : 0.0;\n"
              "    fragColor = vec4(texture(iChannel0, fragCoord / iResolution.xy).r, half_of(m), 0.0, 0.0);\n}\n"),
}


def test_pasted_shadertoy_tabs_feedback_common_and_mouse(ctx, tmp_path):
    (tmp_path / "Pasted.json").write_text(shader_sources.pasted(FEEDBACK_TABS, "Pasted"))
    with make_host(ctx, [tmp_path]) as host:
        m = host.registry.get("shadertoy_pasted")
        assert [p.id for p in m.parameters][:4] == ["iTime", "iMouse.x", "iMouse.y", "iMouse.pressed"]
        assert m.parameter("image.iChannel0").default == "Buffer A"            # a channel reads its letter's buffer
        assert m.parameter("buffer_a.iChannel0").default == "Buffer A"
        assert [p.id for p in m.inputs] == ["iChannel0"] and m.mix
        host.load_patch({"instances": [{"id": "toy", "module": "shadertoy_pasted"}], "wires": []})
        run(host, 4)
        out = shader_value(host.read_output("toy")[0, 0])
        assert out[0] == pytest.approx(0.3, abs=0.01) and out[1] == pytest.approx(0.0, abs=0.01)
        assert host.read_output("toy")[0, 0, 3] == 1.0                         # Shadertoy's Image is opaque
        for k, v in (("iMouse.x", 0.5), ("iMouse.pressed", 1)):
            host.apply_control_message(f"/lumensynth/toy/{k}", [v])
        run(host, 1, start=1.0)
        out = shader_value(host.read_output("toy")[0, 0])
        assert out[0] == pytest.approx(0.4, abs=0.01) and out[1] == pytest.approx(0.25, abs=0.01)


def test_pasted_channel_wired_from_the_graph(ctx, tmp_path):
    tabs = {"Image": "void mainImage(out vec4 c, in vec2 f) { c = 1.0 - texture(iChannel0, f / iResolution.xy); }"}
    (tmp_path / "Invert.json").write_text(shader_sources.pasted(tabs, "Invert"))
    with make_host(ctx, [tmp_path]) as host:
        assert host.registry.get("shadertoy_invert").parameter("image.iChannel0").default == "input"
        host.load_patch(card_patch({"id": "inv", "module": "shadertoy_invert"}, wires=[("card", "inv", "iChannel0")]))
        run(host, 1)
        card = shader_value(host.read_output("card")[..., :3])
        assert np.allclose(shader_value(host.read_output("inv")[..., :3]), 1 - card, atol=0.01)


def export(passes, name="Export test"):
    """A Shadertoy JSON export, as its API gives one."""
    return json.dumps({"Shader": {"ver": "0.1", "info": {"id": "abcdef", "name": name, "username": "someone",
                                                         "description": "a test", "tags": ["test"]},
                                  "renderpass": passes}})


def test_shadertoy_export_channels_as_it_says(ctx, tmp_path):
    buf = {"type": "buffer", "name": "Buffer A", "outputs": [{"id": "4dXGR8", "channel": 0}],
           "inputs": [{"id": "4dXGR8", "channel": 0, "ctype": "buffer", "sampler": {"filter": "linear", "wrap": "clamp"}}],
           "code": "void mainImage(out vec4 c, in vec2 f) { c = texture(iChannel0, f / iResolution.xy) + 0.25; }"}
    image = {"type": "image", "name": "Image", "outputs": [], "inputs": [
                {"id": "4dXGR8", "channel": 0, "ctype": "buffer"},
                {"id": "XsfGRn", "channel": 1, "ctype": "texture", "src": "/media/a/x.png"},
                {"id": "4dXGRr", "channel": 2, "ctype": "keyboard"}],
             "code": ("void mainImage(out vec4 c, in vec2 f) { vec2 uv = f / iResolution.xy;\n"
                      "  c = vec4(texture(iChannel0, uv).r, texture(iChannel1, uv).g, texture(iChannel2, uv).b, 1.0); }")}
    (tmp_path / "export.json").write_text(export([image, buf]))
    with make_host(ctx, [tmp_path]) as host:
        m = host.registry.get("shadertoy_export_test")
        assert [p.id for p in m.inputs] == ["iChannel1"] and "texture" in m.inputs[0].name
        assert not m.mix                                                    # iChannel0 is a buffer
        about = dict(m.about)
        assert about["credit"] == "someone on Shadertoy (shadertoy.com/view/abcdef)"
        assert "keyboard" in about["needs"]
        assert not any("." in p.id and "iChannel" in p.id for p in m.parameters)   # wired as it says
        host.load_patch(card_patch({"id": "e", "module": "shadertoy_export_test"}, wires=[("card", "e", "iChannel1")]))
        run(host, 3)
        out = shader_value(host.read_output("e")[0, 0])
        assert out[0] == pytest.approx(0.75, abs=0.01)                      # Buffer A ran first, three times
        assert out[1] == pytest.approx(shader_value(host.read_output("card")[0, 0, 1]), abs=0.01)
        assert out[2] == pytest.approx(0.0, abs=0.01)                       # the keyboard reads black


# ------------------------------------------------------------- Shadertoy shaders, unedited
SHADERTOY = os.path.join(SHADERS, "shadertoy")


def shadertoy_folder(tmp_path, *names):
    """The Shadertoy shaders `names` (tests/shaders/shadertoy/<name>/<tab>.glsl, as each tab
    reads on shadertoy.com) pasted tab by tab into a shader folder."""
    for name in names:
        tabs = {f[:-5]: open(os.path.join(SHADERTOY, name, f), encoding="utf-8").read()
                for f in os.listdir(os.path.join(SHADERTOY, name)) if f.endswith(".glsl")}
        (tmp_path / f"{name}.json").write_text(shader_sources.pasted(tabs, name), encoding="utf-8")
    return [tmp_path]


def test_shadertoy_disk_image_only_and_mouse(ctx, tmp_path):
    """iq's "Disk - distance 2D" (Image only, iMouse): its frame, then the mouse pressed."""
    with make_host(ctx, shadertoy_folder(tmp_path, "disk_distance_2d")) as host:
        host.load_patch({"instances": [{"id": "disk", "module": "shadertoy_disk_distance_2d"}], "wires": []})
        run(host, 1)
        compare(host.read_output("disk"), "shadertoy_disk")
        for k, v in (("iMouse.x", 0.75), ("iMouse.y", 0.5), ("iMouse.pressed", 1)):
            host.apply_control_message(f"/lumensynth/disk/{k}", [v])
        run(host, 1, start=1.0)
        compare(host.read_output("disk"), "shadertoy_disk_mouse")


def test_shadertoy_deformation_feedback(ctx, tmp_path):
    """iq's "Deformation Feedback": Buffer A reads its own last frame and a picture (wired from
    the graph where Shadertoy has its wood texture); Image reads Buffer A."""
    with make_host(ctx, shadertoy_folder(tmp_path, "deformation_feedback")) as host:
        host.load_patch(card_patch({"id": "fb", "module": "shadertoy_deformation_feedback"},
                                   wires=[("card", "fb", "iChannel1")]))
        run(host, 12)
        compare(host.read_output("fb"), "shadertoy_deformation_feedback")


def test_shadertoy_game_of_life_follows_its_rules(ctx, tmp_path):
    """iq's "GameOfLife" (Buffer A reads and writes itself; texelFetch, textureSize, iFrame): it
    seeds itself on its first two frames, then each frame is one step of Conway's rules on a
    torus (its VARIANT 1: k == 3, 11 or 12)."""
    with make_host(ctx, shadertoy_folder(tmp_path, "game_of_life")) as host:
        host.load_patch({"instances": [{"id": "life", "module": "shadertoy_game_of_life"}], "wires": []})
        run(host, 4)
        before = (host.read_output("life")[..., 0] > 0.5).astype(np.uint8)
        assert 0.005 < before.mean() < 0.5
        run(host, 1, start=1.0)
        after = (host.read_output("life")[..., 0] > 0.5).astype(np.uint8)
        p = np.pad(before, 1, mode="wrap")
        n = sum(p[1 + dy:p.shape[0] - 1 + dy, 1 + dx:p.shape[1] - 1 + dx]
                for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dx, dy) != (0, 0))
        assert np.array_equal(after, ((n == 3) | ((before == 1) & (n == 2))).astype(np.uint8))


def test_add_shader_from_a_path_brings_its_vertex_shader_and_images(ctx, tmp_path):
    src = tmp_path / "Downloads" / "Logo"
    src.mkdir(parents=True)
    Image.new("RGB", (2, 2), (255, 0, 0)).save(src / "red.png")
    (src / "Logo.fs").write_text('/*{"INPUTS": [], "IMPORTED": {"logo": {"PATH": "red.png"}}}*/\n'
                                 "void main() { gl_FragColor = IMG_NORM_PIXEL(logo, vec2(0.5)); }\n")
    vs = open(os.path.join(ISF, "Line Screen.vs"), "rb").read()
    (src / "logo.VS").write_bytes(vs)
    (src / "unrelated.png").write_bytes(b"x")
    filename, text, extra = shader_sources.from_path(src / "Logo.fs")
    assert filename == "Logo.fs" and sorted(extra) == ["logo.VS", "red.png"]
    with make_host(ctx, shader_sources.shader_dirs(str(tmp_path)), folder=str(tmp_path)) as host:
        assert host.add_shader(filename, text, extra) == "isf_logo"
        assert sorted(p.name for p in (tmp_path / "Shaders" / "ISF" / "Logo").iterdir()) == ["Logo.fs", "Logo.vs", "red.png"]
    (src / "red.png").unlink()
    with pytest.raises(ManifestError, match="red.png isn't beside it"):
        shader_sources.from_path(src / "Logo.fs")
    with pytest.raises(ManifestError, match="there is no file"):
        shader_sources.from_path(src / "Gone.fs")
    with pytest.raises(ManifestError, match="a shader is"):
        shader_sources.from_path(src / "unrelated.png")
