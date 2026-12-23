"""Half size (graph.py, manifest.HALF_SIZE, scoobiekw/MagicLumenSynth#705), through the headless
Host: an instance whose Half size is on draws at half the canvas's width and height (rounded up),
its pass targets and histories too, while its wires, and so whatever reads them downstream, stay
at the canvas's size; it is kept in the patch (a patch without it opens at full size) and not in
a Preset; a module that can't draw at half size draws at full size, saying why. An imported shader
(ISF, Shadertoy: shader_host.py; scoobiekw/MagicLumenSynth#876) draws its own passes and buffers at
half size too, and sees that size as the canvas's. The GL tests skip without an OpenGL 3.3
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
from lumensynth import graph as graph_module  # noqa: E402
from lumensynth import presets  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import BYPASS  # noqa: E402
from lumensynth.manifest import HALF_SIZE  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 15, 9                # odd, so half size rounds up: 8 x 5
HALF = (8, 5)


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
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=lambda system, name: Sender())


def frame(host, t):
    host.set_time(t)
    host.run_frame()


def wire(a, b):
    return {"from": a.split("."), "to": b.split(".")}


def patch(half=None, module="feedback", params=None):
    """A swatch through `module` (Half size `half`: None leaves it out of the patch) into Video Out."""
    own = dict(params or {})
    if half is not None:
        own["half_size"] = half
    return {"format": 2,
            "instances": [{"id": "src", "module": "swatch", "params": {"r": 1.0, "g": 0.5, "b": 0.25}},
                          {"id": "fx", "module": module, "params": own},
                          {"id": "out1", "module": "video_out"}],
            "wires": [wire("src.picture", "fx.picture"), wire("fx.picture", "out1.picture")]}


def instance(host, iid):
    return host.graph.instances[iid]


# ------------------------------------------------------------------ the parameter
def test_every_module_with_bypass_has_half_size_off_just_before_it():
    registry = Registry([MODULES_DIR])
    for mid in registry.ids():
        m = registry.get(mid)
        assert m.half_size == m.bypass, mid
        if m.half_size:
            assert m.parameters[-2:] == (HALF_SIZE, BYPASS), mid
    assert HALF_SIZE.default is False
    color = registry.get("color")
    assert color.grown(["picture"]).parameters.count(HALF_SIZE) == 1       # not added twice
    assert not registry.get("video_out").half_size                          # an Output has neither


# ------------------------------------------------------------------ kept in the patch
def test_half_size_round_trips_in_the_patch(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=True))
        frame(host, 0.1)
        saved = json.loads(json.dumps(host.patch()))
        assert next(i for i in saved["instances"] if i["id"] == "fx")["params"]["half_size"] is True
        host.load_patch(saved)
        frame(host, 0.2)
        assert instance(host, "fx").half is not None and instance(host, "fx").half.size == HALF
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        saved = json.loads(json.dumps(host.patch()))
        assert next(i for i in saved["instances"] if i["id"] == "fx")["params"]["half_size"] is False


def test_a_patch_without_half_size_opens_at_full_size_and_draws_as_before(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=None))
        for n in range(3):
            frame(host, 0.1 * (n + 1))
        fx = instance(host, "fx")
        assert fx.half is None and fx.target_size == (W, H)
        assert all(r.size == (W, H) for r in fx.histories.values())
        before = host.read_output("out1")
        host.load_patch(patch(half=False))
        for n in range(3):
            frame(host, 0.1 * (n + 1))
        assert np.array_equal(host.read_output("out1"), before)


def test_a_preset_neither_keeps_nor_changes_half_size(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=True))
        frame(host, 0.1)
        fx = instance(host, "fx")
        default = presets.default(fx.manifest)
        assert "half_size" not in default["params"] and "decay" in default["params"]
        presets.apply(fx.values, {**default, "params": {**default["params"], "half_size": False}})
        assert fx.values.targets["half_size"] is True


# ------------------------------------------------------------------ what it draws at
def test_feedback_at_half_size_keeps_its_loop_at_half_size_and_its_wires_at_the_canvas(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=True))
        for n in range(3):
            frame(host, 0.1 * (n + 1))
        fx = instance(host, "fx")
        assert fx.half.size == HALF
        assert {tuple(t.size) for t in fx.half.outputs.values()} == {HALF}
        assert [tuple(r.size) for r in fx.histories.values()] == [HALF]                 # its loop
        assert {tuple(w.texture.size) for w in fx.outputs.values()} == {(W, H)}         # its wires
        assert host.read_output("fx").shape == (H, W, 4)
        assert host.read_output("out1").shape == (H, W, 4)


def halved(size):
    return tuple(-(-n // 2) for n in size)


def test_edges_pass_targets_are_at_half_size(ctx):
    with make_host(ctx) as host:
        host.load_patch(patch(half=True, module="edges", params={"operator": "canny", "paint": 2.0}))
        for n in range(2):
            frame(host, 0.1 * (n + 1))
        fx = instance(host, "edges" if "edges" in host.graph.instances else "fx")
        glow = {name: t for name, t in fx.targets.items() if name.startswith("glow_")}
        assert glow and fx.targets.keys() - glow.keys()
        assert {tuple(t.texture.size) for n, t in fx.targets.items() if n not in glow} == {HALF}
        assert {tuple(t.texture.size) for t in glow.values()} == {halved(HALF)}         # Glow draws at half of the canvas it has
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frame(host, 0.3)
        assert {tuple(t.texture.size) for n, t in fx.targets.items() if n not in glow} == {(W, H)}   # made again at full size
        assert {tuple(fx.targets[n].texture.size) for n in glow} == {halved((W, H))}
        assert fx.half is None


@pytest.mark.parametrize("module, params", [("color", {"invert": True}), ("feedback", {"zoom": 0.9})])
def test_a_flat_picture_comes_out_downstream_at_the_canvas_size_as_at_full_size(ctx, module, params):
    with make_host(ctx) as host:
        host.load_patch(patch(half=False, module=module, params=params))
        for n in range(4):
            frame(host, 0.1 * (n + 1))
        full = host.read_output("out1")
        host.load_patch(patch(half=True, module=module, params=params))
        for n in range(4):
            frame(host, 0.1 * (n + 1))
        assert instance(host, "fx").half is not None
        half = host.read_output("out1")
        assert half.shape == (H, W, 4)
        assert np.allclose(half, full, atol=2e-3)


def test_markers_keep_their_places_at_half_size(ctx):
    with make_host(ctx) as host:
        doc = {"format": 2,
               "instances": [{"id": "src", "module": "markers"},
                             {"id": "fx", "module": "color", "params": {"half_size": True}},
                             {"id": "out1", "module": "video_out"}],
               "wires": [wire("src.picture", "fx.picture"), wire("fx.picture", "out1.picture")]}
        host.load_patch(doc)
        frame(host, 0.1)
        out = host.read_output("out1")              # top row first
        assert out.shape == (H, W, 4)
        assert out[0, 0, 0] > 0.5 and out[0, 0, 1] < 0.5            # red at the top-left
        assert out[0, -1, 1] > 0.5 and out[0, -1, 0] < 0.5          # green at the top-right
        assert out[-1, -1, 2] > 0.5 and out[-1, -1, 0] < 0.5        # blue at the bottom-right


# ------------------------------------------------------------------ refused
def test_a_module_that_cant_draw_at_half_size_refuses_saying_why_and_draws_at_full_size(ctx):
    registry = Registry([MODULES_DIR])
    router = registry.get("router")
    assert router.half_size and "Router" in graph_module.half_refusal(router)
    assert graph_module.half_refusal(registry.get("feedback")) is None
    assert graph_module.half_refusal(registry.get("edges")) is None
    with make_host(ctx) as host:
        doc = patch(half=False, module="kaleidoscope")
        host.load_patch(doc)
        frame(host, 0.1)
        full = host.read_output("out1")
        host.apply_control_message("/lumensynth/fx/half_size", [1])
        frame(host, 0.2)
        why = host.graph.errors.get("fx")
        assert why is not None and "can't draw at half size" in why and "kaleidoscope" in why
        assert instance(host, "fx").half is None
        assert np.array_equal(host.read_output("out1"), full)
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frame(host, 0.3)
        assert "fx" not in host.graph.errors


# ------------------------------------------------------------------ imported shaders (#876)
SHADERS = os.path.join(ROOT, "tests", "shaders")
BIG, BIG_HALF = (128, 72), (64, 36)


def shader_host(ctx, *shader_dirs, size=BIG):
    return Host(size, ctx=ctx, module_dirs=[TEST_MODULES], shader_dirs=[str(d) for d in shader_dirs])


def shader_patch(module, half=None, source=None, port=None, params=None):
    """`module` as fx (Half size `half`: None leaves it out), `source` (a test module) wired into its `port`."""
    own = {**(params or {}), **({} if half is None else {"half_size": half})}
    doc = {"format": 2, "instances": [{"id": "fx", "module": module, "params": own}], "wires": []}
    if source:
        colour = {"r": 1.0, "g": 0.5, "b": 0.25} if source == "swatch" else {}
        doc["instances"].insert(0, {"id": "src", "module": source, "params": colour})
        doc["wires"].append(wire("src.picture", f"fx.{port}"))
    return doc


def frames(host, n, start=0.0):
    host.watch(list(host.graph.instances))
    for k in range(n):
        frame(host, start + k / 30.0)


def shader_value(linear):
    """What a shader wrote (an sRGB value, 0..1) for a channel the host decoded to linear light."""
    c = np.clip(np.asarray(linear, dtype=float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def buffer_sizes(host, iid="fx"):
    """{buffer: its size} of an imported shader's passes' buffers."""
    return {name: tuple(b.size) for name, b in host.service(iid, "shader").buffers.items()}


SMOOTH = """/*{"INPUTS": []}*/
void main()
{
    vec2 p = gl_FragCoord.xy / RENDERSIZE;
    gl_FragColor = vec4(isf_FragNormCoord.x, p.y, 0.5 + 0.5 * sin(6.2832 * (p.x + p.y)), 1.0);
}
"""


def test_a_smooth_isf_generator_at_half_size_looks_as_at_full_size_only_softer(ctx, tmp_path):
    (tmp_path / "Smooth.fs").write_text(SMOOTH)
    with shader_host(ctx, tmp_path) as host:
        assert graph_module.half_refusal(host.registry.get("isf_smooth")) is None
        host.load_patch(shader_patch("isf_smooth"))
        frames(host, 2)
        fx = instance(host, "fx")
        assert fx.half is None and buffer_sizes(host) == {"lumen_pass0": BIG}
        full = host.read_output("fx")
        host.apply_control_message("/lumensynth/fx/half_size", [1])
        frames(host, 2, start=1.0)
        assert "fx" not in host.graph.errors
        assert fx.half.size == BIG_HALF and buffer_sizes(host) == {"lumen_pass0": BIG_HALF}
        assert {tuple(w.texture.size) for w in fx.outputs.values()} == {BIG}           # its wire: the canvas's
        half = host.read_output("fx")
        assert half.shape == full.shape == (BIG[1], BIG[0], 4)
        off = np.abs(half - full)           # the same picture across the frame (it saw the smaller size as
        assert off.mean() < 0.01 and off.max() < 0.1      # its resolution), scaled up: softest at the edges
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frames(host, 1, start=2.0)
        assert fx.half is None and buffer_sizes(host) == {"lumen_pass0": BIG}
        assert np.array_equal(host.read_output("fx"), full)


SIZES = """/*{"INPUTS": [], "PASSES": [{"TARGET": "quarter", "WIDTH": "$WIDTH / 4", "HEIGHT": "floor($HEIGHT / 4)"},
 {"TARGET": "given", "WIDTH": "6", "HEIGHT": 4}, {}]}*/
void main()
{
    if (PASSINDEX < 2) gl_FragColor = vec4(RENDERSIZE / 100.0, 0.0, 1.0);
    else gl_FragColor = vec4(RENDERSIZE / 100.0, IMG_NORM_PIXEL(quarter, vec2(0.5)).r + IMG_NORM_PIXEL(given, vec2(0.5)).g, 1.0);
}
"""


def test_an_isf_shader_sees_the_smaller_size_and_a_pass_with_a_size_of_its_own_follows_or_keeps_it(ctx, tmp_path):
    (tmp_path / "Sizes.fs").write_text(SIZES)
    with shader_host(ctx, tmp_path) as host:
        host.load_patch(shader_patch("isf_sizes", half=True))
        frames(host, 1)
        # $WIDTH and $HEIGHT are the smaller size's; a size given as a number stays
        assert buffer_sizes(host) == {"quarter": (16, 9), "given": (6, 4), "lumen_pass2": BIG_HALF}
        seen = shader_value(host.read_output("fx")[5, 5, :3])       # RENDERSIZE, and the two passes' (0.16 + 0.04)
        assert seen == pytest.approx([0.64, 0.36, 0.20], abs=0.01)
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frames(host, 1, start=1.0)
        assert buffer_sizes(host) == {"quarter": (32, 18), "given": (6, 4), "lumen_pass2": BIG}
        assert shader_value(host.read_output("fx")[5, 5, :3]) == pytest.approx([1.0, 0.72, 0.36], abs=0.01)


COUNTER = """/*{"INPUTS": [], "PASSES": [{"TARGET": "count", "PERSISTENT": true, "FLOAT": true}, {}]}*/
void main()
{
    if (PASSINDEX == 0) gl_FragColor = vec4(IMG_THIS_PIXEL(count).r + 0.125, 0.0, 0.0, 1.0);
    else gl_FragColor = vec4(IMG_THIS_PIXEL(count).r, float(FRAMEINDEX) / 10.0, 0.0, 1.0);
}
"""


def test_switching_half_size_clears_an_isf_shaders_persistent_buffer_and_nothing_else(ctx, tmp_path):
    (tmp_path / "Counter.fs").write_text(COUNTER)
    with shader_host(ctx, tmp_path) as host:
        host.load_patch(shader_patch("isf_counter"))

        def counted():
            """(what its buffer has counted up to, FRAMEINDEX) as its last pass saw them."""
            v = shader_value(host.read_output("fx")[5, 5, :2])
            return round(float(v[0]) * 8), round(float(v[1]) * 10)

        frames(host, 3)
        assert counted() == (3, 2) and buffer_sizes(host)["count"] == BIG
        service = host.service("fx", "shader")
        host.apply_control_message("/lumensynth/fx/half_size", [1])
        frames(host, 1, start=1.0)
        assert buffer_sizes(host) == {"count": BIG_HALF, "lumen_pass1": BIG_HALF}
        assert counted() == (1, 3)                      # its buffer began again; its frame count went on
        assert service.last_time == pytest.approx(1.0)  # and its time
        frames(host, 2, start=1.0 + 1 / 30)
        assert counted() == (3, 5)                      # at half size it keeps its buffer from frame to frame
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frames(host, 1, start=2.0)
        assert counted() == (1, 6) and buffer_sizes(host)["count"] == BIG


THROUGH = """/*{"INPUTS": [{"NAME": "inputImage", "TYPE": "image"}]}*/
void main() { gl_FragColor = IMG_THIS_PIXEL(inputImage); }
"""


def test_an_isf_effect_at_half_size_reads_its_picture_input_made_smaller(ctx, tmp_path):
    (tmp_path / "Through.fs").write_text(THROUGH)
    with shader_host(ctx, tmp_path) as host:
        assert host.registry.get("isf_through").mix                         # one image: an Effect
        host.load_patch(shader_patch("isf_through", half=True, source="markers", port="inputImage"))
        frames(host, 2)
        service = host.service("fx", "shader")
        assert tuple(service.converted["inputImage"].size) == BIG_HALF     # its input, as the shader reads it
        assert buffer_sizes(host) == {"lumen_pass0": BIG_HALF}
        out = host.read_output("fx")                                        # top row first
        assert out.shape == (BIG[1], BIG[0], 4)
        assert out[2, 2, 0] > 0.9 and out[2, 2, 1] < 0.1                    # red at the top-left
        assert out[2, -3, 1] > 0.9 and out[2, -3, 0] < 0.1                  # green at the top-right
        assert out[-3, -3, 2] > 0.9 and out[-3, -3, 0] < 0.1                # blue at the bottom-right
        assert out[-3, 2, 0] > 0.9 and out[-3, 2, 1] > 0.9 and out[-3, 2, 2] < 0.1     # yellow at the bottom-left
        host.load_patch(shader_patch("isf_through", half=True, source="swatch", port="inputImage"))
        frames(host, 2)
        assert np.allclose(host.read_output("fx"), host.read_output("src"), atol=2e-3)      # a flat picture: as it came
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frames(host, 1, start=1.0)
        assert tuple(host.service("fx", "shader").converted["inputImage"].size) == BIG     # made again at the canvas's size
        assert np.allclose(host.read_output("fx"), host.read_output("src"), atol=2e-3)


TOY_TABS = {
    "Buffer A": ("void mainImage(out vec4 c, in vec2 f)\n{\n"
                 "    c = iFrame == 0 ? vec4(0.0) : texture(iChannel0, f / iResolution.xy) + vec4(0.125, 0.0, 0.0, 0.0);\n}\n"),
    "Buffer B": ("void mainImage(out vec4 c, in vec2 f)\n{\n"
                 "    c = vec4(texture(iChannel0, f / iResolution.xy).r, iResolution.x / 100.0, iMouse.x / 100.0, 1.0);\n}\n"),
    "Image": "void mainImage(out vec4 c, in vec2 f) { c = texture(iChannel1, f / iResolution.xy); }\n",
}


def test_a_multi_buffer_shadertoy_at_half_size_runs_every_buffer_at_half_size(ctx, tmp_path):
    """Buffer A counts in its own last frame, Buffer B reads it and says what it sees (iResolution,
    iMouse), Image shows Buffer B."""
    (tmp_path / "Toy.json").write_text(shader_sources.pasted(TOY_TABS, "Toy"))
    with shader_host(ctx, tmp_path) as host:
        m = host.registry.get("shadertoy_toy")
        assert graph_module.half_refusal(m) is None
        assert (m.parameter("buffer_b.iChannel0").default, m.parameter("image.iChannel1").default) == ("Buffer A", "Buffer B")
        host.load_patch(shader_patch("shadertoy_toy", half=True, params={"iMouse.x": 0.5}))
        frames(host, 4)
        assert buffer_sizes(host) == {"Buffer A": BIG_HALF, "Buffer B": BIG_HALF, "lumen_image": BIG_HALF}
        out = host.read_output("fx")
        assert out.shape == (BIG[1], BIG[0], 4)
        # three counts after its first frame; iResolution.x 64; the mouse half way across those 64 px
        assert shader_value(out[5, 5, :3]) == pytest.approx([0.375, 0.64, 0.32], abs=0.01)
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frames(host, 2, start=1.0)
        assert buffer_sizes(host) == {"Buffer A": BIG, "Buffer B": BIG, "lumen_image": BIG}
        assert shader_value(host.read_output("fx")[5, 5, :3]) == pytest.approx([0.25, 1.0, 0.64], abs=0.01)   # A began again


def shadertoy_folder(tmp_path, name):
    """A Shadertoy shader of tests/shaders/shadertoy (its tabs, as published) pasted into a shader folder."""
    tabs = {f[:-5]: open(os.path.join(SHADERS, "shadertoy", name, f), encoding="utf-8").read()
            for f in os.listdir(os.path.join(SHADERS, "shadertoy", name)) if f.endswith(".glsl")}
    (tmp_path / f"{name}.json").write_text(shader_sources.pasted(tabs, name), encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("module, port, buffers", [
    ("isf_graph_paper", None, {"lumen_pass0"}),                                     # a generator
    ("isf_life", None, {"lastData"}),                                               # a persistent buffer
    ("isf_optical_flow_distort", "inputImage", {"maskBuffer", "delayBuffer", "lumen_pass2"}),      # an Effect, three passes
    ("shadertoy_deformation_feedback", "iChannel1", {"Buffer A", "lumen_image"}),   # Buffer A feeds back, and reads a picture
])
def test_published_shaders_draw_at_half_size_and_give_a_canvas_size_picture(ctx, tmp_path, module, port, buffers):
    with shader_host(ctx, os.path.join(SHADERS, "isf"), shadertoy_folder(tmp_path, "deformation_feedback")) as host:
        host.load_patch(shader_patch(module, half=True, source="testcard" if port else None, port=port))
        frames(host, 4)
        assert "fx" not in host.graph.errors
        assert instance(host, "fx").half.size == BIG_HALF
        assert buffer_sizes(host) == {name: BIG_HALF for name in buffers}
        assert {tuple(t.size) for t in host.service("fx", "shader").converted.values()} == ({BIG_HALF} if port else set())
        out = host.read_output("fx")
        assert out.shape == (BIG[1], BIG[0], 4) and np.isfinite(out).all() and out[..., :3].max() > 0.05     # a picture


@pytest.mark.parametrize("module, port", [("isf_graph_paper", None), ("isf_optical_flow_distort", "inputImage")])
def test_an_imported_shader_with_half_size_off_draws_as_one_without_it(ctx, module, port):
    with shader_host(ctx, os.path.join(SHADERS, "isf")) as host:
        shown = []
        for half in (None, False):
            host.load_patch(shader_patch(module, half=half, source="testcard" if port else None, port=port))
            frames(host, 4)
            assert instance(host, "fx").half is None and set(buffer_sizes(host).values()) == {BIG}
            shown.append(host.read_output("fx"))
        assert np.array_equal(*shown)
