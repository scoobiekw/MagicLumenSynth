"""FFGL plugins as modules (scoobiekw/MagicLumenSynth#175): plugins loaded in-process, each instance
in its own GL context, their parameters mapped into the graph, saved, controlled, disabled when
they fail, and stood in for when they're missing.

The plugins: Magic Moire Studio's MoirePattern (an effect) and MoireSynth (a source), built from
resolume/, and our own Lumen Test (tests/ffgl/LumenTest.cpp: a mixer with
every parameter type, failing and changing its own parameters on purpose), built by
tools/build_ffgl.py into build/ffgl (it builds them here if they are missing). Windows only: on
Linux and macOS these tests are skipped. The last test loads every plugin in the user's own
Resolume Extra Effects folder, where there is one."""
import ctypes
import functools
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

if sys.platform != "win32":
    pytest.skip("FFGL plugins run on Windows only for now (#175: macOS when Mac testing begins)",
                allow_module_level=True)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")

import build_ffgl  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import audio  # noqa: E402
from lumensynth import ffgl  # noqa: E402
from lumensynth import ffgl_host  # noqa: E402
from lumensynth import ffgl_sources  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import shader_folders  # noqa: E402
from lumensynth import shader_thumbs  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.app import parameter  # noqa: E402
from lumensynth.audio_host import AudioInService  # noqa: E402
from lumensynth.declared_inputs import DeclaredInput  # noqa: E402
from lumensynth.declared_inputs import to_graph  # noqa: E402
from lumensynth.ffgl_host import FfglService  # noqa: E402
from lumensynth.graph import Graph  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.services import SERVICES  # noqa: E402

SIZE = (96, 64)
MOIRE_PATTERN, MOIRE_SYNTH, LUMEN_TEST = "ffgl_mmpe", "ffgl_mmss", "ffgl_ltmx"


@pytest.fixture(scope="module")
def plugins(tmp_path_factory, ctx):
    """A plugins folder holding the three test plugins (built if they're missing or out of date;
    after ctx, so a machine without GL 3.3 skips before building)."""
    try:
        build_ffgl.build()
    except RuntimeError as e:
        pytest.fail(f"the FFGL test plugins didn't build: {e}")
    paths = {name: build_ffgl.dll(name) for name in ("MoirePattern.dll", "MoireSynth.dll", "LumenTest.dll")}
    folder = tmp_path_factory.mktemp("ffgl_plugins")
    for name, p in paths.items():
        shutil.copy(p, folder / name)
    return folder


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, plugin_dirs, folder=None, size=SIZE):
    return Host(size, ctx=ctx, plugin_dirs=[str(d) for d in plugin_dirs], folder=folder)


def run(h, frames=2, t0=0.0):
    """Run frames with every instance watched (else only what is on air runs: on_air.py)."""
    h.watch(list(h.graph.instances))
    for n in range(frames):
        h.set_time(t0 + n / 30)
        h.run_frame()


def running(h, iid):
    """The plugin instance (ffgl_host.Running) behind instance `iid`."""
    return h.ffgl.running[iid]


def plugin_value(h, iid, index):
    """What the plugin holds for parameter `index` (FF_GET_PARAMETER)."""
    return running(h, iid).instance.get_float(index)


def page_params(h, iid):
    return {p.id: p for p in h.graph.instances[iid].manifest.parameters}


# ------------------------------------------------------------------------------- the layer
def test_ffgl_kinds_map_through_the_declared_inputs_layer():
    """The kinds FFGL adds to declared_inputs.py: option, integer, HSB colour, text, a colour
    without alpha, and a group per input."""
    _, params, inputs = to_graph([
        DeclaredInput("Shape", "option", "Shape", 2.0, values=(0.0, 1.0, 2.0), labels=("Circle", "Square", "Star")),
        DeclaredInput("Steps", "integer", "Steps", 3.0, 1, 10, group="Grid"),
        DeclaredInput("Glow", "hsb", "Glow", [0, 1, 1, 1]),
        DeclaredInput("Tint", "color", "Tint", [0.5, 0.25, 1.0], alpha=False),
        DeclaredInput("Caption", "text", "Caption", ""),
    ], "Parameters")
    by = {p.id: p for p in params}
    assert by["Shape"].type == "choice" and by["Shape"].choices == ("Circle", "Square", "Star")
    assert by["Shape"].default == "Star" and inputs[0].values == (0.0, 1.0, 2.0)
    assert by["Steps"].whole and by["Steps"].range == (1.0, 10.0) and by["Steps"].group == "Grid"
    assert by["Glow"].type == "color" and by["Glow"].default == "#00ffff" and "Glow.alpha" in by
    assert by["Tint"].default == "#8040ff" and "Tint.alpha" not in by
    assert by["Caption"].type == "text" and by["Caption"].default == ""


def test_an_fft_buffers_port_leaves_the_parameters_ids_as_they_were():
    """A buffer named as a parameter after it, or as the main input: the parameter keeps its id
    (saved patches keep their values), the port takes another."""
    info = ffgl.PluginInfo("x.dll", "ABCD", "Thing", "effect", (2, 2), (1, 0), params=(
        ffgl.ParamInfo(0, "Level", ffgl.FF_TYPE_BUFFER, 0.0, usage=ffgl.FF_USAGE_FFT),
        ffgl.ParamInfo(1, "input", ffgl.FF_TYPE_BUFFER, 0.0, usage=ffgl.FF_USAGE_FFT),
        ffgl.ParamInfo(2, "Level", ffgl.FF_TYPE_STANDARD, 0.5)))
    m = ffgl_sources.manifest(info)
    assert [p.id for p in m.parameters if p.id not in ("mix", "half_size", "bypass")] == ["Level"]
    assert [(p.id, p.name) for p in m.inputs] == [("input", "Input"), ("Level_2", "Level (Spectrum)"),
                                                  ("input_2", "input (Spectrum)")]


# ------------------------------------------------------------------------------- the scan
def test_a_plugin_reports_what_it_is(plugins):
    info = ffgl.read_info(str(plugins / "LumenTest.dll"))
    assert (info.unique_id, info.name, info.type, info.version) == ("LTMX", "Lumen Test", "mixer", (1, 2))
    assert info.api >= (2, 1) and info.max_inputs == 2
    pattern = ffgl.read_info(str(plugins / "MoirePattern.dll"))
    assert (pattern.unique_id, pattern.type) == ("MMPE", "effect")


def test_a_plugins_string_is_read_no_further_than_its_end():
    """scoobiekw/MagicLumenSynth#270: a string a plugin returns (a parameter or element name) is
    read up to its nul, never a fixed length past it: one that ends just before memory that isn't
    readable (here a guard page; in the tests, wherever MoireSynth's heap happened to end) crashed
    the read, and the plugin went unlisted for the rest of the process."""
    kernel = ctypes.windll.kernel32
    kernel.VirtualAlloc.restype = ctypes.c_void_p
    kernel.VirtualAlloc.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_uint32)
    kernel.VirtualProtect.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32,
                                      ctypes.POINTER(ctypes.c_uint32))
    kernel.VirtualFree.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32)
    page = 4096
    base = kernel.VirtualAlloc(None, 2 * page, 0x3000, 0x04)     # MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE
    assert base
    try:
        assert kernel.VirtualProtect(base + page, page, 0x01, ctypes.byref(ctypes.c_uint32()))   # PAGE_NOACCESS
        text = b"Ring\0"
        at = base + page - len(text)                             # its nul is the page's last byte
        ctypes.memmove(at, text, len(text))
        lib = ffgl.Library.__new__(ffgl.Library)
        lib._main = lambda code, value, instance: at
        assert lib.string(ffgl.FF_GET_PARAMETER_ELEMENT_NAME, 0) == "Ring"
        ctypes.memmove(base, b"x" * (page - 1) + b"\0", page)    # a long one: still MAX_STRING at most
        lib._main = lambda code, value, instance: base
        assert lib.string(ffgl.FF_GET_PARAMETER_NAME, 0) == "x" * ffgl.MAX_STRING
    finally:
        kernel.VirtualFree(base, 0, 0x8000)                      # MEM_RELEASE


def test_plugins_are_found_in_their_folders_and_offered_under_shaders(ctx, plugins):
    with make_host(ctx, [plugins]) as h:
        found = {f["name"]: f for f in h.plugins_found()}
        assert {"Moire Pattern", "Moire Synth", "Lumen Test"} <= set(found)
        assert all(f["module"] and not f["error"] for f in found.values())
        offered = {m["id"]: m["category"] for m in node_graph.describe(h)["modules"]}
    assert offered[MOIRE_PATTERN] == offered[MOIRE_SYNTH] == offered[LUMEN_TEST] == "Shaders"


def test_the_scan_keeps_a_cache_and_loads_a_plugin_only_when_it_changed(tmp_path, plugins):
    calls = []

    def reader(path):
        calls.append(os.path.basename(path))
        return ffgl.read_info(path)

    folder = tmp_path / "settings"
    own = shader_folders.folders(folder)["FFGL"]
    own.mkdir(parents=True)
    shutil.copy(plugins / "LumenTest.dll", own / "LumenTest.dll")
    first = ffgl_sources.Plugins(folder, [own], reader=reader)
    assert [m.id for m in first.modules()] == [LUMEN_TEST] and calls == ["LumenTest.dll"]
    again = ffgl_sources.Plugins(folder, [own], reader=reader)
    assert [m.id for m in again.modules()] == [LUMEN_TEST] and calls == ["LumenTest.dll"]    # from the cache
    os.utime(own / "LumenTest.dll", (1e9, 1e9))
    assert [m.id for m in again.modules()] == [LUMEN_TEST] and calls == ["LumenTest.dll"] * 2   # changed: loaded


def test_the_scan_skips_a_plugin_that_stopped_the_host_as_it_loaded(tmp_path, plugins):
    """The scan writes down which file it is about to load; a host that died there finds the
    note on its next start and skips that file until asked to try it again."""
    folder = tmp_path / "settings"
    own = shader_folders.folders(folder)["FFGL"]
    own.mkdir(parents=True)
    dll = own / "LumenTest.dll"
    shutil.copy(plugins / "LumenTest.dll", dll)

    notes = []

    def reader(path):
        notes.append((folder / ffgl_sources.LOADING_FILE).read_text(encoding="utf-8"))
        return ffgl.read_info(path)

    ffgl_sources.Plugins(folder, [own], reader=reader).modules()
    assert notes == [str(dll)] and not (folder / ffgl_sources.LOADING_FILE).exists()
    (folder / ffgl_sources.CACHE_FILE).unlink()
    (folder / ffgl_sources.LOADING_FILE).write_text(str(dll), encoding="utf-8")    # a host that died there
    next_start = ffgl_sources.Plugins(folder, [own], reader=lambda p: pytest.fail("loaded a bad plugin"))
    assert next_start.modules() == []
    [entry] = next_start.found
    assert entry["bad"] and "stopped" in entry["error"]
    next_start.retry(str(dll))
    next_start._read = ffgl.read_info
    assert [m.id for m in next_start.modules()] == [LUMEN_TEST]


def test_a_file_that_isnt_a_64_bit_plugin_is_listed_with_why(tmp_path):
    own = tmp_path / "plugins"
    own.mkdir()
    (own / "notes.dll").write_bytes(b"not a DLL at all")
    head = bytearray(512)
    head[:2], head[0x3C:0x40] = b"MZ", (64).to_bytes(4, "little")
    head[64:68], head[68:70] = b"PE\0\0", (0x14C).to_bytes(2, "little")
    (own / "old32.dll").write_bytes(bytes(head))
    scan = ffgl_sources.Plugins(None, [own])
    assert scan.modules() == []
    why = {f["name"]: f["error"] for f in scan.found}
    assert "not a Windows DLL" in why["notes"] and "32-bit" in why["old32"]


# ------------------------------------------------------------------------------- parameters
def test_every_parameter_type_maps_as_the_table_says(ctx, plugins):
    with make_host(ctx, [plugins]) as h:
        m = h.registry.get(LUMEN_TEST)
    by = {p.id: p for p in m.parameters}
    assert [p.id for p in m.inputs] == ["input1", "input2", "Spectrum"] and [p.id for p in m.outputs] == ["picture"]
    assert m.inputs[2].name == "Spectrum" and m.inputs[2].kind == "picture"     # its FFT buffer: an audio input
    assert not m.mix
    assert by["Mix"].type == "float" and by["Mix"].range == (0.0, 1.0) and by["Mix"].group == "Mixing"
    assert by["Gain"].range == (-2.0, 8.0) and by["Gain"].default == 1.0           # its display range
    assert by["Steps"].whole and by["Steps"].range == (1.0, 10.0) and by["Steps"].default == 3.0
    assert by["Show_colour"].type == "toggle" and by["Show_colour"].name == "Show colour"
    assert by["Fire"].type == "trigger"
    assert by["Shape"].type == "choice" and by["Shape"].choices == ("Circle", "Square", "Star")
    assert by["Shape"].default == "Square"
    assert by["Tint"].type == "color" and by["Tint"].default == "#8040ff"
    assert by["Tint.alpha"].default == pytest.approx(0.75)
    assert by["Glow"].type == "color" and by["Glow"].default == "#00ffff" and "Glow.alpha" not in by
    assert by["Pos_X"].type == by["Pos_Y"].type == "float" and by["Pos_X"].default == 0.25
    assert by["Caption"].type == "text" and by["Caption"].default == "hello"
    assert by["Lone_red"].type == "float" and by["Lone_red"].default == pytest.approx(0.2)
    assert "Picture_file" not in by and "Spectrum" not in by
    about = dict(m.about)
    assert "Picture file: not supported yet" in about["needs"] and "Spectrum" not in about["needs"]
    assert ffgl_sources.hint(m) == {"name": "Lumen Test", "file": "LumenTest.dll", "type": "mixer", "inputs": 2,
                                    "audio": [["Spectrum", "Spectrum"]]}
    assert about["description"] == "A test plugin for MagicLumenSynth's FFGL host"


def test_moire_patterns_parameters_show_as_the_table_says(ctx, plugins):
    with make_host(ctx, [plugins]) as h:
        m = h.registry.get(MOIRE_PATTERN)
        h.load_patch({"instances": [{"id": "moire", "module": MOIRE_PATTERN}]})
        run(h, 1)
        shown = page_params(h, "moire")
    by = {p.id: p for p in m.parameters}
    assert m.mix and [p.id for p in m.inputs] == ["input"] and m.version == "1.0.0"
    assert by["Color"].type == "color" and by["Color"].default == "#ffffff"       # one colour
    assert not any(p.id.startswith("Color_") for p in m.parameters)
    assert by["Spacing"].range == (6.0, 600.0) and by["Spacing"].default == 84.0
    assert by["Count"].whole and by["Pattern"].default == "Radial lines"
    assert shown["Spacing"].name == "Spacing (px)" and shown["Color"].name == "Color"   # its display names


def test_values_reach_the_plugin_as_ffgl_values(ctx, plugins):
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST, "params": {
            "Gain": 6.5, "Steps": 7, "Show_colour": True, "Shape": "Star", "Tint": "#ff8000",
            "Tint.alpha": 0.5, "Glow": "#ff0000", "Pos_X": 0.9, "Caption": "lumen", "Lone_red": 0.4}}]})
        run(h, 1)
        v = {i: plugin_value(h, "t", i) for i in range(22)}
        caption = running(h, "t").instance.get_text(15)
    assert v[1] == pytest.approx(6.5)                       # in its range, as the SDK keeps it
    assert v[2] == 7.0 and v[3] == 1.0 and v[5] == 2.0      # an option: its element's value
    assert (v[6], v[7], v[8]) == pytest.approx((1.0, 128 / 255, 0.0)) and v[9] == pytest.approx(0.5)
    assert (v[10], v[11], v[12]) == pytest.approx((0.0, 1.0, 1.0))     # red as hue, saturation, brightness
    assert v[13] == pytest.approx(0.9) and v[18] == pytest.approx(0.4) and caption == "lumen"


def test_a_colour_goes_in_and_out_as_srgb_with_straight_alpha(ctx, plugins):
    """Show colour draws Tint as given: 8-bit sRGB with straight alpha, which the host turns back
    into linear light, premultiplied, on the wire."""
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST,
                                     "params": {"Show_colour": True, "Tint": "#808080", "Tint.alpha": 0.5}}]})
        run(h, 1)
        px = h.read_output("t")[10, 10]
    linear = ((128 / 255 + 0.055) / 1.055) ** 2.4
    assert px[3] == pytest.approx(0.5, abs=1 / 255)
    assert px[:3] == pytest.approx([linear * px[3]] * 3, abs=2 / 255)


# ------------------------------------------------------------------------------- pictures
def native_and_hosted(ctx, plugins, native, hosted, frames=2):
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [native, hosted]})
        run(h, frames)
        assert not h.status()["errors"], h.status()["errors"]
        return h.read_output(native["id"]), h.read_output(hosted["id"])


def close(a, b, mean=0.01, worst=0.02):
    """Two linear premultiplied frames equal within 8-bit precision: the mean difference under
    `mean`, and at most `worst` of the pixels (antialiased edges) off by more than 0.1."""
    diff = np.abs(a - b)
    assert diff.mean() < mean, f"mean difference {diff.mean():.4f}"
    assert (diff.max(axis=-1) > 0.1).mean() <= worst, f"{(diff.max(axis=-1) > 0.1).mean():.3f} of pixels differ"


@pytest.mark.parametrize("pattern,native_pattern", [("Parallel lines", "lines"), ("Concentric circles", "circles"),
                                                    ("Radial lines", "radial"), ("Checkerboard", "checkerboard")])
def test_moire_pattern_draws_what_the_pattern_module_does(ctx, plugins, pattern, native_pattern):
    """MoirePattern on nothing (its input unwired: transparent) is the pattern alone, as the
    native Pattern draws it: spacing in px there, in the canvas's long side here."""
    ref = max(SIZE)
    native = {"id": "native", "module": "pattern", "params": {
        "pattern": native_pattern, "spacing": 12 / ref, "weight": 0.4, "count": 24, "angle": 30}}
    hosted = {"id": "hosted", "module": MOIRE_PATTERN, "params": {
        "Pattern": pattern, "Spacing": 12.0, "Weight": 0.4, "Count": 24, "Angle": 30, "Spin": 0}}
    a, b = native_and_hosted(ctx, plugins, native, hosted)
    assert b[..., 3].max() > 0.9 and b[..., 3].min() < 0.1             # it drew lines
    close(a, b)


@pytest.mark.parametrize("mode", ["A only", "B only"])
def test_moire_synth_draws_what_pattern_modules_do(ctx, plugins, mode):
    """MoireSynth's carriers A and B (B offset across), each as a native Pattern draws it."""
    ref, w = max(SIZE), SIZE[0]
    carrier = {"pattern": "circles", "spacing": 10 / ref, "weight": 0.5}
    native = {"id": "native", "module": "pattern", "params": dict(carrier, **(
        {"offset_x": 0.25 * (w / 2) / ref} if mode == "B only" else {}))}
    hosted = {"id": "hosted", "module": MOIRE_SYNTH, "params": {
        "a_pattern": "Concentric circles", "a_spacing": 10.0, "a_weight": 0.5,
        "b_pattern": "Concentric circles", "b_spacing": 10.0, "b_weight": 0.5, "b_x": 0.25, "b_drift": 0.0,
        "mix_mode": mode, "motion_morph": 0.0, "motion_smooth": 0.0}}
    a, b = native_and_hosted(ctx, plugins, native, hosted, frames=3)
    close(a, b)


def test_the_mixer_takes_two_inputs(ctx, plugins):
    """Lumen Test mixes its two inputs: Mix 0 is input 1, 1 is input 2."""
    patch = {"instances": [{"id": "lines", "module": "pattern", "params": {"pattern": "lines"}},
                           {"id": "rings", "module": "pattern", "params": {"pattern": "circles"}},
                           {"id": "t", "module": LUMEN_TEST, "params": {"Mix": 0.0}}],
             "wires": [{"from": ["lines", "picture"], "to": ["t", "input1"]},
                       {"from": ["rings", "picture"], "to": ["t", "input2"]}]}
    with make_host(ctx, [plugins]) as h:
        h.load_patch(patch)
        run(h, 1)
        close(h.read_output("t"), h.read_output("lines"))
        h.apply_control_message("/lumensynth/t/Mix", [1.0])
        run(h, 10, 1.0)                                     # past Mix's glide
        close(h.read_output("t"), h.read_output("rings"))


def test_a_plugin_that_leaves_gl_state_changed_changes_nothing_else(ctx, plugins):
    """Lumen Test's Leak GL leaves blend, viewport, program, framebuffer, clear colour and texture
    unit changed: in its own GL context, so what every other module draws is the same."""
    def frames(leak):
        patch = {"instances": [{"id": "t", "module": LUMEN_TEST, "params": {"Leak_GL": leak}},
                               {"id": "after", "module": "pattern", "params": {"pattern": "circles"}},
                               {"id": "fx", "module": "color"}],
                 "wires": [{"from": ["t", "picture"], "to": ["fx", "picture"]}]}
        with make_host(ctx, [plugins]) as h:
            h.load_patch(patch)
            run(h, 3)
            assert not h.status()["errors"]
            return h.read_output("after"), h.read_output("fx")
    clean, leaky = frames(False), frames(True)
    assert np.array_equal(clean[0], leaky[0]) and np.array_equal(clean[1], leaky[1])


# ------------------------------------------------------------------------------- control
def test_parameters_survive_a_save_and_reload_presets_and_osc(ctx, plugins, tmp_path):
    with make_host(ctx, [plugins], folder=tmp_path) as h:
        h.load_patch({"instances": [{"id": "moire", "module": MOIRE_PATTERN}]})
        run(h, 1)
        for address, args in (("/lumensynth/moire/spacing", [120.0]), ("/lumensynth/moire/Color", ["#ff0000"]),
                              ("/lumensynth/moire/pattern", ["Checkerboard"]), ("/lumensynth/moire/count", [12])):
            h.apply_control_message(address, args)          # OSC: lowercase addresses reach them too
        run(h, 10, 1.0)
        assert plugin_value(h, "moire", 1) == pytest.approx(120.0) and plugin_value(h, "moire", 0) == 10.0
        assert (plugin_value(h, "moire", 8), plugin_value(h, "moire", 9)) == (1.0, 0.0)
        h.save_preset("moire", "red checks")
        saved = h.patch()
        assert saved["ffgl"][MOIRE_PATTERN] == {"name": "Moire Pattern", "file": "MoirePattern.dll",
                                                 "type": "effect", "inputs": 1}
        h.apply_control_message("/lumensynth/moire/Spacing", [30.0])
        h.load_patch(json.loads(json.dumps(saved)))
        run(h, 1)
        assert h.patch()["instances"][0]["params"] == saved["instances"][0]["params"]
        assert plugin_value(h, "moire", 1) == pytest.approx(120.0) and plugin_value(h, "moire", 3) == 12.0
        h.apply_control_message("/lumensynth/moire/Spacing", [30.0])
        h.recall_preset("moire", "red checks")
        run(h, 10, 2.0)
        assert plugin_value(h, "moire", 1) == pytest.approx(120.0)


def test_a_trigger_from_an_event_parameter_fires_once(ctx, plugins):
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST}]})
        run(h, 2)
        assert plugin_value(h, "t", 4) == 0
        h.apply_control_message("/lumensynth/t/Fire", [])
        run(h, 4, 1.0)
        assert plugin_value(h, "t", 4) == 1
        h.fire("t", "Fire")
        run(h, 4, 2.0)
        assert plugin_value(h, "t", 4) == 2


def test_a_plugins_own_changes_show_on_the_page(ctx, plugins):
    """Firing Change makes Lumen Test set Gain to 4, hide Steps, rename Pos X and replace Shape's
    elements; the ids stay, so saving and control keep working."""
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST, "params": {"Shape": "Star"}}]})
        run(h, 2)
        h.apply_control_message("/lumensynth/t/Change", [])
        run(h, 3, 1.0)
        inst = h.graph.instances["t"]
        shown = {p.id: parameter(p, inst.values.targets[p.id], inst.values) for p in inst.manifest.parameters}
        assert inst.values.targets["Gain"] == 4.0 and plugin_value(h, "t", 1) == 4.0
        assert shown["Steps"].get("hidden") and "Steps" in h.patch()["instances"][0]["params"]
        assert shown["Pos_X"]["name"] == "Across"
        assert shown["Shape"]["choices"] == ["Ring", "Line"] and shown["Shape"]["value"] == "Ring"
        assert h.apply_control_message("/lumensynth/t/steps", [9]) is not False
        h.apply_control_message("/lumensynth/t/Shape", ["Line"])
        run(h, 1, 2.0)
        assert plugin_value(h, "t", 2) == 9.0 and plugin_value(h, "t", 5) == 1.0


def test_a_failing_plugin_is_disabled_alone_and_reload_brings_it_back(ctx, plugins):
    patch = {"instances": [{"id": "rings", "module": "pattern", "params": {"pattern": "circles"}},
                           {"id": "bad", "module": LUMEN_TEST, "params": {"Mix": 0.0}},
                           {"id": "good", "module": LUMEN_TEST, "params": {"Mix": 0.0}}],
             "wires": [{"from": ["rings", "picture"], "to": ["bad", "input1"]},
                       {"from": ["rings", "picture"], "to": ["good", "input1"]}]}
    for mode in ("FF_FAIL", "Crash"):
        with make_host(ctx, [plugins]) as h:
            h.load_patch(patch)
            run(h, 2)
            lib = running(h, "bad").instance.lib
            alive = lib.instances
            h.apply_control_message("/lumensynth/bad/Fail_mode", [mode])
            run(h, 3, 1.0)
            assert lib.instances == alive - 1                   # not counted: deinitialised at exit
            errors = h.status()["errors"]
            assert "bad" in errors and "disabled" in errors["bad"] and "good" not in errors
            assert ("crashed" in errors["bad"]) == (mode == "Crash")
            assert running(h, "bad").context is None            # its GL context is released
            close(h.read_output("bad"), h.read_output("rings"))  # its main input passed through
            close(h.read_output("good"), h.read_output("rings"))
            h.apply_edits([])                                    # a live edit: still disabled
            run(h, 1, 2.0)
            assert "disabled" in h.status()["errors"]["bad"]
            h.apply_control_message("/lumensynth/bad/Fail_mode", ["None"])
            h.reload_plugin("bad")
            run(h, 2, 3.0)
            assert "bad" not in h.status()["errors"] and running(h, "bad").failed is None


def test_a_live_edit_keeps_the_same_plugin_instance(ctx, plugins):
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST}]})
        run(h, 2)
        before = running(h, "t")
        h.apply_edits([{"op": "add_instance", "instance": {"id": "p", "module": "pattern"}}])
        run(h, 1, 1.0)
        assert running(h, "t") is before and before.context is not None
        h.load_patch(h.patch())                                  # loading the patch again: a fresh one
        run(h, 1, 2.0)
        assert running(h, "t") is not before and running(h, "t").frames == 2     # its warm-up and a frame
        assert before.context is None                            # the old one released


def test_at_exit_plugins_are_deinitialised_unless_an_instance_is_alive(ctx, plugins):
    """A plugin may start a thread when initialised and wait for it as it unloads (Resolume's Chaser
    plugins): without FF_DEINITIALISE the process never ends. One with an instance alive is left."""
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": MOIRE_SYNTH}]})
        run(h, 1)
        lib = running(h, "t").instance.lib
        assert lib.instances == 1
        ffgl.Library.deinitialise_all()
        assert lib.initialised
        run(h, 1, 1.0)
    assert lib.instances == 0
    ffgl.Library.deinitialise_all()
    assert not lib.initialised
    assert ffgl.Library.load(lib.path) is lib and lib.initialised       # and it starts again when used


# ------------------------------------------------------------------------------- missing plugins
def test_a_missing_plugin_is_a_placeholder_that_saves_unchanged_and_becomes_the_module(ctx, plugins, tmp_path):
    later = tmp_path / "later"
    later.mkdir()
    patch = {"format": 1, "instances": [
                 {"id": "rings", "module": "pattern", "params": {"pattern": "circles"}},
                 {"id": "t", "module": LUMEN_TEST, "version": "1.2.0", "name": "t",
                  "params": {"Mix": 0.25, "Tint": "#ff0000", "Gone": 3}, "glide": {"Mix": 0.5},
                  "mods": {"Mix": {"shape": "sine", "rate": 1.0, "depth": 0.5}}},
                 {"id": "after", "module": "color"}],
             "wires": [{"from": ["rings", "picture"], "to": ["t", "input1"]},
                       {"from": ["t", "picture"], "to": ["after", "picture"]}],
             "ffgl": {LUMEN_TEST: {"name": "Lumen Test", "file": "LumenTest.dll", "type": "mixer", "inputs": 2}}}
    with make_host(ctx, [later]) as h:
        h.load_patch(json.loads(json.dumps(patch)))
        run(h, 2)
        assert h.status()["errors"]["t"].endswith("Lumen Test (FFGL) not found")
        assert h.graph.instances["t"].manifest.name == "Lumen Test (FFGL) not found"
        close(h.read_output("t"), h.read_output("rings"))       # its main input passed through
        saved = h.patch()
        [t] = [i for i in saved["instances"] if i["id"] == "t"]
        assert t["module"] == LUMEN_TEST and t["version"] == "1.2.0"
        assert t["params"] == {**patch["instances"][1]["params"], "half_size": False, "bypass": False} and t["glide"] == {"Mix": 0.5}
        assert t["mods"] == patch["instances"][1]["mods"]
        assert saved["wires"] == patch["wires"] and saved["ffgl"] == patch["ffgl"]
        shutil.copy(plugins / "LumenTest.dll", later / "LumenTest.dll")      # the plugin turns up
        h.rescan_plugins()
        run(h, 2, 1.0)
        inst = h.graph.instances["t"]
        assert inst.manifest.plugin is not None and inst.manifest.name == "Lumen Test"
        assert "t" not in h.status()["errors"]
        assert inst.values.targets["Mix"] == 0.25 and inst.values.targets["Tint"] == "#ff0000"
        assert h.patch()["instances"][1]["params"]["Gone"] == 3      # an id it doesn't have: kept


def test_another_version_of_a_plugin_loads_with_a_note(ctx, plugins):
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST, "version": "1.1.0",
                                     "params": {"Gain": 2.0, "Old_one": 1}}]})
        run(h, 1)
        m = h.graph.instances["t"].manifest
        assert m.version == "1.2.0" and "version 1.1.0" in dict(m.about)["note"]
        assert h.patch()["instances"][0]["params"]["Old_one"] == 1 and plugin_value(h, "t", 1) == 2.0


def test_a_plugin_id_isnt_a_module_folders(ctx):
    with pytest.raises(ManifestError):
        with make_host(ctx, []) as h:
            h.registry.add(ffgl_sources.placeholder("pattern", "1.0.0", {}))


def test_placeholder_ports_follow_the_hint():
    m = ffgl_sources.placeholder("ffgl_abcd", "2.0.0", {"name": "Thing", "type": "mixer", "inputs": 3})
    assert [p.id for p in m.inputs] == ["input1", "input2", "input3"] and m.version == "2.0.0"
    assert "ffgl" in m.services and isinstance(m.plugin, ffgl.Missing)
    m = ffgl_sources.placeholder("ffgl_abcd", "2.0.0", {"name": "Thing", "type": "effect", "inputs": 1,
                                                        "audio": [["FFT", "FFT"], ["input", "taken"], ["bad id", "x"], 3]})
    assert [(p.id, p.name) for p in m.inputs] == [("input", "Input"), ("FFT", "FFT")]     # its audio input keeps its wires


# ------------------------------------------------------------------------------- audio
AUDIO_RATE = 48000.0


class Stream:
    """An audio device standing in for a real one (no audio device in CI)."""
    def __init__(self, device, rate, channels, callback, finished):
        self.channels, self.callback, self.finished = channels, callback, finished

    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        self.finished()

    def feed(self, mono):
        x = np.repeat(np.asarray(mono, np.float32)[:, None], self.channels, axis=1)
        for at in range(0, len(x), audio.HOP):
            part = np.ascontiguousarray(x[at:at + audio.HOP])
            self.callback(part, len(part), None, None)


@pytest.fixture
def mic(monkeypatch):
    """[the stream] an Audio In opens on its device "Mic"."""
    opened = []
    monkeypatch.setattr(AudioInService, "stream_factory",
                        staticmethod(lambda *a: opened.append(Stream(*a)) or opened[-1]))
    monkeypatch.setattr(AudioInService, "query", (
        lambda: [{"name": "Mic", "hostapi": 0, "max_input_channels": 1, "max_output_channels": 0,
                  "default_samplerate": AUDIO_RATE}], lambda: [{"name": "Windows WASAPI"}]))
    monkeypatch.setattr(AudioInService, "outputs", staticmethod(lambda: []))
    return opened


def hear(h, stream, freq, frames=4):
    """Feed a steady sine and run a frame after each window is analysed."""
    a = next(s for s in h.graph.instances["a"].services if isinstance(s, AudioInService)).audio
    for k in range(frames):
        n = np.arange(audio.WINDOW) + k * audio.WINDOW
        stream.feed(0.5 * np.sin(2 * np.pi * freq * n / AUDIO_RATE))
        while a._written - a.analysed >= audio.HOP:
            threading.Event().wait(0.005)
        run(h, 1, 1.0 + k / 30)


def spectrum_index(h):
    return next(p.index for p in running(h, "t").plugin.info.params if p.name == "Spectrum")


def audio_patch(source_port="spectrum", extra=()):
    return {"instances": [{"id": "a", "module": "audio_in", "params": {"device": "Mic"}},
                          {"id": "lines", "module": "pattern", "params": {"pattern": "lines"}},
                          {"id": "rings", "module": "pattern", "params": {"pattern": "circles"}},
                          {"id": "t", "module": LUMEN_TEST, "params": {"Mix": 0.0}}, *extra],
            "wires": [{"from": ["lines", "picture"], "to": ["t", "input1"]},
                      {"from": ["rings", "picture"], "to": ["t", "input2"]},
                      {"from": ["a", source_port] if source_port else ["lines", "picture"], "to": ["t", "Spectrum"]}]}


def test_an_audio_in_fills_a_plugins_fft_buffer_with_its_spectrum_and_rate(ctx, plugins, mic):
    """Lumen Test's Spectrum (16 elements, 0 Hz to 24 kHz: 1.5 kHz each) hears a 6 kHz tone in
    its fifth element, is told the rate, and still mixes its two pictures (the buffer is no texture)."""
    with make_host(ctx, [plugins]) as h:
        h.load_patch(audio_patch())
        run(h, 1)
        r, index = running(h, "t"), spectrum_index(h)
        assert r.sizes[index] == 16
        assert [r.instance.element_value(index, e) for e in range(16)] == [0.0] * 16     # silence
        hear(h, mic[0], 6000.0)
        got = [r.instance.element_value(index, e) for e in range(16)]
        assert int(np.argmax(got)) == 4 and got[4] > 0.8, got
        assert max(got[:3] + got[6:]) < 0.3, got
        assert r.rate == AUDIO_RATE and r.failed is None
        close(h.read_output("t"), h.read_output("lines"))


def test_a_plugins_fft_buffer_reads_a_wave_a_picture_and_silence(ctx, plugins, mic):
    with make_host(ctx, [plugins]) as h:
        h.load_patch(audio_patch("wave"))
        run(h, 1)
        hear(h, mic[0], 375.0)
        r, index = running(h, "t"), spectrum_index(h)
        got = np.array([r.instance.element_value(index, e) for e in range(16)])
        assert got.min() < 0.4 and got.max() > 0.6           # the Wave's samples: 0.5 silence
        h.load_patch(audio_patch(None))                      # the lines picture: its middle row's red across
        run(h, 2)
        r = running(h, "t")
        out = h.read_output("lines")
        rows, cols = out.shape[:2]
        row = out[rows - 1 - rows // 2, :, 0]                # the middle row, as GL counts from the bottom
        across = row[((np.arange(ffgl_host.READ_ACROSS) + 0.5) / ffgl_host.READ_ACROSS * cols).astype(int)]
        got = np.array([r.instance.element_value(index, e) for e in range(16)])
        np.testing.assert_allclose(got, ffgl_host.fit(across, 16, False), atol=1e-4)
        assert got.max() > got.min()
        patch = audio_patch(None)
        patch["wires"] = patch["wires"][:2]                  # unwired: silence
        h.load_patch(patch)
        run(h, 1)
        r = running(h, "t")
        assert [r.instance.element_value(index, e) for e in range(16)] == [0.0] * 16


def test_fit_spreads_values_across_or_takes_each_stretchs_loudest():
    assert ffgl_host.fit(None, 3, True).tolist() == [0.0, 0.0, 0.0]
    assert ffgl_host.fit([0, 1, 0, 0, 0, 0.5, 0, 0], 4, True).tolist() == [1.0, 0.0, 0.5, 0.0]
    assert ffgl_host.fit([0.0, 1.0], 4, False).tolist() == pytest.approx([0.0, 0.25, 0.75, 1.0])
    assert ffgl_host.fit([0.0, 1.0], 4, True).tolist() == pytest.approx([0.0, 0.25, 0.75, 1.0])


# ------------------------------------------------------------------------------- local only
def test_a_failed_patch_load_leaves_the_running_plugins_as_they_were(ctx, plugins, monkeypatch):
    """#180: a load that fails after its plugins were renewed puts the Pool back, so the running
    patch carries on with the same plugin instances (state and all), and the failed graph's own
    instances are released."""
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST}]})
        run(h, 2)
        before = running(h, "t")
        made = []
        warm_up = Graph.warm_up

        def failing(graph, time):
            warm_up(graph, time)                                 # its plugins start (fresh)...
            made.append(graph.ffgl.running["t"])
            raise ManifestError("a load that fails late")        # ...then the load fails

        monkeypatch.setattr(Graph, "warm_up", failing)
        with pytest.raises(ManifestError):
            h.load_patch(h.patch())
        monkeypatch.undo()
        [fresh] = made
        assert fresh is not before and fresh.context is None     # the failed graph's: released
        assert running(h, "t") is before and not h.ffgl.stale
        frames = before.frames
        run(h, 1, 1.0)
        assert running(h, "t") is before and before.frames == frames + 1 and before.context is not None


@pytest.mark.parametrize("bad", [{"clock": {"beats_per_bar": "many"}}, {"clock": 5}, {"stage_white": "warm"},
                                 {"measures_out": 5}, {"measure_triggers": 5}],
                         ids=["beats_per_bar", "clock", "stage_white", "measures_out", "measure_triggers"])
def test_a_patch_load_that_fails_after_its_warm_up_keeps_the_running_plugins(ctx, plugins, bad):
    """scoobiekw/MagicLumenSynth#208: a field read after the new graph warmed up (its plugins
    renewed) that the host can't take fails the load before anything changes, so the running
    patch carries on with the same plugin instance, its state and all."""
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST, "params": {"Steps": 7}}]})
        run(h, 2)
        before, graph, beats = running(h, "t"), h.graph, h.clock.beats_per_bar
        with pytest.raises((ValueError, TypeError, AttributeError)):
            h.load_patch({**h.patch(), **bad})
        assert h.graph is graph and h.clock.beats_per_bar == beats and not h.ffgl.stale
        assert running(h, "t") is before and before.context is not None
        frames = before.frames
        run(h, 1, 1.0)
        assert running(h, "t") is before and before.frames == frames + 1
        assert plugin_value(h, "t", 2) == 7.0                    # what it held, it still holds


def test_loading_a_plugin_waits_while_another_is_loading_or_starting(plugins):
    """#181: Library.load and the loading note (Plugins.loading) take turns, so a rescan on the
    HTTP thread and an instance starting on the GL thread never load a plugin at once."""
    scan = ffgl_sources.Plugins(None, [plugins])
    entered, done = threading.Event(), []
    path = str(plugins / "LumenTest.dll")

    def other():
        entered.wait()
        done.append(ffgl.Library.load(path))

    t = threading.Thread(target=other, daemon=True)
    with scan.loading(path):
        t.start()
        entered.set()
        t.join(0.3)
        assert t.is_alive() and not done                         # waiting its turn
    t.join(10)
    assert not t.is_alive() and done and done[0].initialised
    assert ffgl.Library.load(path) is done[0]                    # loaded once


def test_a_rescan_racing_an_instance_start_loads_the_plugin_once(ctx, plugins, tmp_path, monkeypatch, caplog):
    """#209: the HTTP threads (a rescan, File > FFGL plugins…, a retry) and the GL thread (an
    instance starting) all reach the plugin and the scan's tables at once, many times over: the
    plugin loads and initialises once, nothing raises, and the cache stays whole."""
    folder, plugin_dir = tmp_path / "settings", tmp_path / "plugins"
    plugin_dir.mkdir()
    dll = plugin_dir / "LumenTestRace.dll"                   # a path no other test has loaded
    shutil.copy(plugins / "LumenTest.dll", dll)
    key = str(dll.resolve()).lower()
    made, inits = [], []
    init, call = ffgl.Library.__init__, ffgl.Library.call

    def counting_init(self, path):
        if str(Path(path).resolve()).lower() == key:
            made.append(threading.current_thread().name)
        init(self, path)

    def counting_call(self, code, *args, **kwargs):
        if code == ffgl.FF_INITIALISE_V2 and str(Path(self.path).resolve()).lower() == key:
            inits.append(threading.current_thread().name)
        return call(self, code, *args, **kwargs)

    monkeypatch.setattr(ffgl.Library, "__init__", counting_init)
    monkeypatch.setattr(ffgl.Library, "call", counting_call)
    rounds, errors, stop = 40, [], threading.Event()
    with make_host(ctx, [plugin_dir], folder=folder) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST, "params": {"Mix": 0.0}}]})

        def http(work):
            def loop():
                while not stop.is_set():
                    try:
                        work()
                    except Exception as e:                  # noqa: BLE001 (any is the bug)
                        errors.append(repr(e))
                        return
            return threading.Thread(target=loop, daemon=True)

        def rescan():
            h.plugins.retry(str(dll))                        # loaded afresh by the scan
            h.rescan_plugins()
            assert [e["module"] for e in h.plugins_found()] == [LUMEN_TEST]

        def pick():
            assert h.pick_plugin(str(dll)) == LUMEN_TEST     # File > FFGL plugins…, the same file

        def read():
            h.plugins.retry(str(dll))
            assert ffgl_sources.module_id(h.plugins.read(str(dll)).unique_id) == LUMEN_TEST

        threads = [http(rescan), http(pick), http(read)]
        for t in threads:
            t.start()
        try:
            for n in range(rounds):                          # the GL thread: a fresh instance each frame
                h.reload_plugin("t")
                run(h, 1, n / 10)
                assert "t" not in h.status()["errors"], h.status()["errors"]
                assert running(h, "t").frames >= 1
        finally:
            stop.set()
            for t in threads:
                t.join(30)
        assert not any(t.is_alive() for t in threads)
        h.rescan_plugins()
        kept = json.loads((folder / ffgl_sources.CACHE_FILE).read_text(encoding="utf-8"))["cache"]
        assert kept == h.plugins.cache and "info" in kept[str(dll)]     # no write lost or torn
    assert errors == []
    assert len(made) == 1 and len(inits) == 1, (made, inits)
    assert not [r for r in caplog.records if "can't be kept" in r.getMessage()]


def test_a_plugin_that_stops_the_host_as_it_starts_is_skipped_next_time(ctx, plugins, tmp_path, monkeypatch):
    """#182: while an instance starts and draws its first frames, its file (and module and
    instance: #210) is written down as the scan's loads are; a host that died there skips that
    plugin on its next start, so the patch opens with a placeholder instead of crashing again."""
    folder = tmp_path / "settings"
    own = shader_folders.folders(folder)["FFGL"]
    own.mkdir(parents=True)
    dll = own / "LumenTest.dll"
    shutil.copy(plugins / "LumenTest.dll", dll)
    note = folder / ffgl_sources.LOADING_FILE
    seen = []
    instantiate, process = ffgl.PluginInstance.__init__, ffgl.PluginInstance.process

    def noting_init(self, *a, **k):
        seen.append(("start", note.read_text(encoding="utf-8") if note.exists() else None))
        instantiate(self, *a, **k)

    def noting_process(self, *a, **k):
        seen.append(("draw", note.read_text(encoding="utf-8") if note.exists() else None))
        process(self, *a, **k)

    monkeypatch.setattr(ffgl.PluginInstance, "__init__", noting_init)
    monkeypatch.setattr(ffgl.PluginInstance, "process", noting_process)
    with make_host(ctx, [own], folder=folder) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST}]})
        run(h, ffgl_host.GUARDED_FRAMES + 2)
        patch = h.patch()
    monkeypatch.undo()
    noted, guarded = "\n".join((str(dll), LUMEN_TEST, "t")), ffgl_host.GUARDED_FRAMES
    draws = [n for what, n in seen if what == "draw"]
    assert seen[0] == ("start", noted)                               # written down while it starts
    assert draws[:guarded] == [noted] * guarded                      # and draws its first frames
    assert draws[guarded:] and all(n is None for n in draws[guarded:])  # and not after those
    assert not note.exists()

    note.write_text(str(dll), encoding="utf-8")                      # a host that died as it started (a
                                                                     # note from before #210: its path alone)
    with make_host(ctx, [own], folder=folder) as h:
        h.load_patch(patch)
        run(h, 1)
        assert isinstance(h.graph.instances["t"].manifest.plugin, ffgl.Missing)
        [entry] = h.plugins_found()
        assert entry["bad"] and "starting" in entry["error"]


def test_a_plugin_that_stops_the_host_as_its_thumbnail_renders_is_skipped_next_time(ctx, plugins, tmp_path, monkeypatch):
    """#474: a Shader manager thumbnail renders a plugin with its file, module and the thumbnail
    instance written down throughout, so a host that dies there marks it bad on its next start,
    as one that dies as it loads."""
    folder = tmp_path / "settings"
    own = shader_folders.folders(folder)["FFGL"]
    own.mkdir(parents=True)
    dll = own / "LumenTest.dll"
    shutil.copy(plugins / "LumenTest.dll", dll)
    note = folder / ffgl_sources.LOADING_FILE
    seen, process = [], ffgl.PluginInstance.process

    def noting_process(self, *a, **k):
        seen.append(note.read_text(encoding="utf-8") if note.exists() else None)
        process(self, *a, **k)

    monkeypatch.setattr(ffgl.PluginInstance, "process", noting_process)
    with make_host(ctx, [own], folder=folder) as h:
        pixels = shader_thumbs.render_thumbnail(h, LUMEN_TEST, str(dll), "FFGL")
        assert not h.ffgl.running                                   # the patch's plugins untouched
    monkeypatch.undo()
    noted = "\n".join((str(dll), LUMEN_TEST, shader_thumbs.THUMB_INSTANCE))
    assert pixels.shape == (*reversed(shader_thumbs.SIZE), 3)
    assert seen and all(n == noted for n in seen) and not note.exists()     # every draw written down

    note.write_text(noted, encoding="utf-8")                        # a host that died as it rendered
    with make_host(ctx, [own], folder=folder) as h:
        assert h.plugins.crash(LUMEN_TEST) == {"path": str(dll), "instance": shader_thumbs.THUMB_INSTANCE}


CRASH_RUN = r"""
import json, sys
root, folder, patch = sys.argv[1:4]
sys.path[:0] = [root, root + "/tests"]
from gl_context import standalone_context
from lumensynth import Host
with Host((96, 64), ctx=standalone_context(330), folder=folder) as h:
    h.load_patch(json.loads(open(patch, encoding="utf-8").read()))
    h.watch(list(h.graph.instances))
    for n in range(5):
        h.set_time(n / 30)
        h.run_frame()
print("survived")
"""


@pytest.mark.parametrize("when", ["instantiate", "draw"])
def test_a_plugin_that_kills_the_host_opens_named_as_the_cause_next_time_and_reload_tries_it(ctx, plugins, tmp_path,
                                                                                          when):
    """#210: Lumen Test ends the host's process hard (as an abort or fail-fast does, which ctypes
    can't catch) as an instance starts, or as it draws. The next start opens the patch with that
    instance a placeholder that names the plugin and instance as the cause, keeping its values and
    passing its main input through; Reload tries the plugin again."""
    folder = tmp_path / "settings"
    own = shader_folders.folders(folder)["FFGL"]
    own.mkdir(parents=True)
    dll = own / "LumenTest.dll"
    shutil.copy(plugins / "LumenTest.dll", dll)
    patch = {"format": 1, "instances": [
                 {"id": "rings", "module": "pattern", "params": {"pattern": "circles"}},
                 {"id": "t", "module": LUMEN_TEST, "version": "1.2.0", "params": {"Mix": 0.25}}],
             "wires": [{"from": ["rings", "picture"], "to": ["t", "input1"]}],
             "ffgl": {LUMEN_TEST: {"name": "Lumen Test", "file": "LumenTest.dll", "type": "mixer", "inputs": 2}}}
    (tmp_path / "patch.json").write_text(json.dumps(patch), encoding="utf-8")
    (tmp_path / "crash_run.py").write_text(CRASH_RUN, encoding="utf-8")
    r = subprocess.run([sys.executable, str(tmp_path / "crash_run.py"), ROOT, str(folder), str(tmp_path / "patch.json")],
                       env={**os.environ, "LUMEN_TEST_ABORT": when}, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0xC0000409 and "survived" not in r.stdout, (r.returncode, r.stdout, r.stderr[-3000:])
    note = folder / ffgl_sources.LOADING_FILE
    assert note.read_text(encoding="utf-8").splitlines() == [str(dll), LUMEN_TEST, "t"]

    with make_host(ctx, [own], folder=folder) as h:                  # the next start
        assert not note.exists()
        h.load_patch(json.loads(json.dumps(patch)))
        run(h, 2)
        t = h.graph.instances["t"]
        assert isinstance(t.manifest.plugin, ffgl.Missing) and t.manifest.name == "Lumen Test (FFGL) crashed the host"
        error = h.status()["errors"]["t"]
        assert "crashed the host last time, in instance t" in error and "Reload" in error
        assert str(dll) in dict(t.manifest.about)["crashed"]
        close(h.read_output("t"), h.read_output("rings"))           # its main input passed through
        [entry] = h.plugins_found()
        assert entry["bad"] and entry["module"] is None
        assert h.patch()["instances"][1]["params"] == {"Mix": 0.25, "half_size": False, "bypass": False}   # its values kept as saved

        h.reload_plugin("t")                                         # tries it again
        run(h, 2, 1.0)
        t = h.graph.instances["t"]
        assert isinstance(t.manifest.plugin, ffgl_sources.Plugin) and t.manifest.name == "Lumen Test"
        assert "t" not in h.status()["errors"] and running(h, "t").failed is None
        assert t.values.targets["Mix"] == 0.25 and plugin_value(h, "t", 0) == 0.25
        [entry] = h.plugins_found()
        assert not entry["bad"] and entry["module"] == LUMEN_TEST
    assert not note.exists()


def _extra_effects():
    dirs = [d for d in ffgl_sources.resolume_dirs() if d.is_dir() and any(d.rglob("*.dll"))]
    return dirs


@pytest.mark.skipif(not _extra_effects(), reason="no Resolume Extra Effects folder with plugins here (local only)")
def test_every_plugin_in_the_users_extra_effects_folder_loads_and_draws_or_is_disabled(ctx):
    """The maintainer's Resolume plugins (Resolume's own and third parties', which we can't
    redistribute): each loads and draws a few frames, or is disabled with a reason; none stops the host."""
    dirs = _extra_effects()
    with make_host(ctx, dirs) as h:
        found = h.plugins_found()
        assert found
        for f in found:
            if f["module"] is None:
                assert f["error"], f
                print(f"{f['name']}: can't load: {f['error']}")
                continue
            m = h.registry.get(f["module"])
            n = sum(1 for p in m.inputs if p.kind == "picture")
            instances = [{"id": "rings", "module": "pattern", "params": {"pattern": "circles"}},
                         {"id": "plugin", "module": m.id, "version": m.version}]
            wires = [{"from": ["rings", "picture"], "to": ["plugin", p.id]} for p in m.inputs[:n]]
            h.load_patch({"instances": instances, "wires": wires})
            run(h, 3)
            error = h.status()["errors"].get("plugin")
            if error is None:
                assert np.isfinite(h.read_output("plugin")).all(), f["name"]
            else:
                assert "disabled" in error, (f["name"], error)
            print(f"{f['name']}: {'draws' if error is None else error}")


def test_the_service_is_registered():
    assert SERVICES["ffgl"] is FfglService


def test_the_plugins_dialog_browses_to_a_plugin_and_adds_a_folder_that_is_then_scanned(ctx, plugins, tmp_path):
    """scoobiekw/MagicLumenSynth#263: File > FFGL plugins' Browse… gives a plugin file's path (Add
    copies it in), and a folder added is scanned where it is, kept in settings, until removed."""
    folder = tmp_path / "settings"
    elsewhere = tmp_path / "My plugins"
    elsewhere.mkdir()
    shutil.copy(plugins / "MoirePattern.dll", elsewhere / "MoirePattern.dll")
    (elsewhere / "Other.dll").write_bytes(b"MZ not a plugin")        # another app's DLL: never loaded
    with Host(SIZE, ctx=ctx, folder=folder) as h:
        dialog = functools.partial(App.ffgl, SimpleNamespace(host=h))
        r = dialog({"action": "pick", "path": str(plugins / "LumenTest.dll")})      # a path Browse… gave
        assert r["ok"] and r["module"] == LUMEN_TEST and r["added"] == []
        r = dialog({"action": "add_folder", "path": str(elsewhere)})
        assert r["ok"] and r["added"] == [str(elsewhere)] and str(elsewhere) in r["folders"]
        assert {e["module"] for e in r["found"]} == {LUMEN_TEST, MOIRE_PATTERN}
        assert MOIRE_PATTERN in h.registry.ids()                                # in the add menu
        assert not (shader_folders.folders(folder)["FFGL"] / "MoirePattern.dll").exists()   # read where it is
        bad = dialog({"action": "add_folder", "path": str(tmp_path / "nowhere")})
        assert not bad["ok"] and "isn't a folder" in bad["error"] and bad["added"] == [str(elsewhere)]
        drive = dialog({"action": "add_folder", "path": Path(tmp_path).anchor})
        assert not drive["ok"] and "whole drive" in drive["error"]
        assert str(elsewhere / "Other.dll") not in h.plugins.cache                 # not loaded
    with Host(SIZE, ctx=ctx, folder=folder) as h:                                   # kept for the next start
        dialog = functools.partial(App.ffgl, SimpleNamespace(host=h))
        assert MOIRE_PATTERN in h.registry.ids()
        r = dialog({"action": "remove_folder", "path": str(elsewhere)})
        assert r["ok"] and r["added"] == [] and {e["module"] for e in r["found"]} == {LUMEN_TEST}
        assert str(elsewhere) not in r["folders"]


def test_a_staged_edit_given_up_leaves_the_running_plugin_instance_running(ctx, plugins, monkeypatch):
    """#735: an edit from another thread is built and warmed up a frame early, claiming the running
    plugin instance; if it fails as it lands, the instance stays the running patch's."""
    with make_host(ctx, [plugins]) as h:
        h.load_patch({"instances": [{"id": "t", "module": LUMEN_TEST}]})
        run(h, 2)
        before = running(h, "t")
        t = threading.Thread(target=lambda: h.apply_edits([{"op": "add_instance", "instance": {"id": "p", "module": "pattern"}}]))
        t.start()
        t.join()
        run(h, 1, 1.0)                                          # staged: its warm-up claims t's instance

        def changed(edited):
            raise ManifestError("the patch changed since")      # as it lands (the patch moved on)
        monkeypatch.setattr(h, "_check_controls", changed)
        run(h, 1, 2.0)                                          # it fails; its graph is given up
        assert "p" not in h.graph.instances
        assert running(h, "t") is before and before.context is not None
        frames = before.frames
        run(h, 1, 3.0)
        assert before.frames > frames
