"""Patches (#53) through the headless Host seam: save and load, seeds, the starter patch, and
MagicLumenSynth's own settings folder. A patch is checked by the frames it gives and by the
file it writes. The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux
(Mesa llvmpipe) and macOS."""
import json
import os
import sys
import threading

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host, ManifestError, bundled, rig, settings  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.modulators import DIVISIONS, SHAPES  # noqa: E402
from lumensynth.patch import PATCH_FORMAT  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402
import moire_studio  # noqa: E402  (Magic Moire Studio, the submodule: conftest.py)
from app_state import DEFAULT_LAYERS  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def no_senders(system, name):
    """The starter patch has an Output: these tests don't send it anywhere."""
    raise Unavailable("the tests send nothing")


def make_host(ctx, size=(W, H)):
    return Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=no_senders)


def frames(host, *instance_ids, t=0.0):
    host.set_time(t)
    host.run_frame()
    return [host.read_output(i) for i in instance_ids]


def assert_same_render(got, want):
    """Two renders of the same patch at the same time on the host's clock, from shaders compiled
    separately (another load, another instance). macOS's Apple Software Renderer can differ in
    the last bit between two compiles of the same shader with the same uniforms (measured on CI:
    Pattern's phase output changes between loads, never between frames, by float rounding, which
    Interference's fringes turn into up to 6e-5); every other renderer gives identical frames.
    1e-4 is far below what a wrong parameter, seed or time changes."""
    np.testing.assert_allclose(got, want, rtol=0, atol=1e-4)


TWO_PATTERNS = {
    "format": 1,
    "instances": [
        {"id": "fringes", "module": "interference", "params": {"wavelength": 610.0}},
        {"id": "left", "module": "pattern", "params": {"pattern": "circles", "spacing": 0.05, "spin": 10.0}},
        {"id": "right", "module": "pattern", "params": {"spacing": 0.04, "angle": 12.0}, "glide": {"angle": 0.0}}],
    "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
              {"from": ["right", "phase"], "to": ["fringes", "beam_b"]}]}


# --- Save and load

def test_a_saved_patch_loads_to_identical_frames(ctx, tmp_path):
    with make_host(ctx) as host:
        host.load_patch(TWO_PATTERNS)
        host.apply_control_message("/lumensynth/right/angle", [30.0])          # no glide: lands now
        host.apply_control_message("/lumensynth/fringes/coherence/norm", [0.5])
        host.set_time(1.0)                                                     # coherence glides in
        host.save_patch(tmp_path / "look.json")
        want = frames(host, "fringes", "left", "right", t=2.0)
    with make_host(ctx) as host:
        host.open_patch(tmp_path / "look.json")
        got = frames(host, "fringes", "left", "right", t=2.0)
    for g, w in zip(got, want):
        assert_same_render(g, w)


# --- Same patch, same clock, same frames; seeds

def test_the_same_patch_and_clock_give_the_same_frames_whenever_the_patch_is_loaded(ctx):
    with make_host(ctx) as host:
        host.load_patch(TWO_PATTERNS)
        want = frames(host, "fringes", t=3.0)[0]
    with make_host(ctx) as host:
        host.load_patch(TWO_PATTERNS)
        host.set_time(5.0)
        host.load_patch(TWO_PATTERNS)               # loaded mid-show, the clock already at 5 s
        got = frames(host, "fringes", t=3.0)[0]
    assert_same_render(got, want)


SPECKLES = {"format": 1, "instances": [{"id": "one", "module": "speckle", "seed": 7},
                                        {"id": "two", "module": "speckle", "seed": 7},
                                        {"id": "lines", "module": "pattern"}], "wires": []}


def test_instances_with_the_same_seed_draw_the_same_and_a_reroll_changes_only_that_instance(ctx):
    with make_host(ctx) as host:
        host.load_patch(SPECKLES)
        one, two, lines = frames(host, "one", "two", "lines")
        assert_same_render(one, two)
        old = host.patch()["instances"][0]["seed"]
        host.reroll_seed("one")
        new = host.patch()["instances"][0]["seed"]
        one2, two2, lines2 = frames(host, "one", "two", "lines")
    assert new != old
    assert np.abs(one2 - one).max() > 0.5
    np.testing.assert_array_equal(two2, two)
    np.testing.assert_array_equal(lines2, lines)


def test_a_rerolled_seed_is_saved_with_the_patch(ctx):
    with make_host(ctx) as host:
        host.load_patch(SPECKLES)
        host.reroll_seed("two")
        saved = host.patch()
        want = frames(host, "two")[0]
    with make_host(ctx) as host:
        host.load_patch(json.loads(json.dumps(saved)))
        assert_same_render(frames(host, "two")[0], want)


# --- Unknown fields and newer patches

def test_fields_the_host_doesnt_know_survive_load_and_resave(ctx, tmp_path):
    patch = json.loads(json.dumps(TWO_PATTERNS))
    patch["stage_white"] = 4300.0
    patch["clock_priority"] = ["resolume", "tap"]
    patch["outputs"] = [{"to": "spout", "name": "Fringes"}]
    patch["ui"] = {"zoom": 2, "layout": [1, 2]}
    patch["instances"][1]["colour_tag"] = "red"
    patch["wires"][0]["bend"] = 0.3
    (tmp_path / "in.json").write_text(json.dumps(patch), encoding="utf-8")
    with make_host(ctx) as host:
        host.open_patch(tmp_path / "in.json")
        host.apply_control_message("/lumensynth/left/spacing", [0.08])
        host.save_patch(tmp_path / "out.json")
    saved = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert saved["stage_white"] == 4300.0
    assert saved["clock_priority"] == ["resolume", "tap"]
    assert saved["outputs"] == [{"to": "spout", "name": "Fringes"}]
    assert saved["ui"] == {"zoom": 2, "layout": [1, 2]}
    left = next(i for i in saved["instances"] if i["id"] == "left")
    assert left["colour_tag"] == "red"
    assert left["params"]["spacing"] == 0.08
    wire = next(w for w in saved["wires"] if w["from"] == ["left", "phase"])
    assert wire == {"from": ["left", "phase"], "to": ["fringes", "beam_a"], "bend": 0.3}


# A patch as MagicLumenSynth saved it before Video Out, with an Output of each kind it had.
BEFORE_VIDEO_OUT = {
    "format": 1, "canvas": [W, H], "stage_white": 5200.0,
    "clock": {"priority": ["pulse", "resolume", "rtpmidi", "usb_midi"], "beats_per_bar": 4},
    "instances": [
        {"id": "grey", "module": "flat", "version": "1.0.0", "name": "Grey", "seed": 1,
         "params": {"level": 0.5, "coverage": 1.0}, "glide": {}, "depth": {}, "per_beat": []},
        {"id": "stage_left", "module": "spout_out", "version": "0.1.0", "name": "Stage left", "seed": 77,
         "params": {"sender": "Left wall", "highlights": "roll_off"}, "glide": {}, "depth": {}, "per_beat": [],
         "colour_tag": "red"},
        {"id": "stage_right", "module": "syphon_out", "version": "0.1.0", "name": "Stage right", "seed": 78,
         "params": {"sender": "Right wall", "highlights": "clip"}, "glide": {}, "depth": {}, "per_beat": []}],
    "wires": [{"from": ["grey", "picture"], "to": ["stage_left", "picture"]},
              {"from": ["stage_left", "picture"], "to": ["stage_right", "picture"], "bend": 0.2}]}


def test_a_patch_with_spout_out_or_syphon_out_resaves_them_as_video_out_and_nothing_else(ctx, tmp_path):
    (tmp_path / "old.json").write_text(json.dumps(BEFORE_VIDEO_OUT), encoding="utf-8")
    with make_host(ctx) as host:
        host.open_patch(tmp_path / "old.json")
        frames(host, "stage_right")
        host.save_patch(tmp_path / "new.json")
    saved = json.loads((tmp_path / "new.json").read_text(encoding="utf-8"))
    want = json.loads(json.dumps(BEFORE_VIDEO_OUT))
    want["instances"][1]["module"] = want["instances"][2]["module"] = "video_out"
    want["format"] = PATCH_FORMAT                   # saved as the current format
    assert saved == want


def test_a_saved_patch_pins_module_versions_and_holds_the_canvas_names_and_seeds(ctx):
    with make_host(ctx, size=(320, 180)) as host:
        host.load_patch(TWO_PATTERNS)
        saved = host.patch()
    assert saved["format"] == PATCH_FORMAT
    assert saved["canvas"] == [320, 180]
    for inst in saved["instances"]:
        assert inst["version"] == {"interference": "0.2.0", "pattern": "0.1.0"}[inst["module"]]
        assert inst["name"] and isinstance(inst["seed"], int)
    right = next(i for i in saved["instances"] if i["id"] == "right")
    assert right["glide"] == {"angle": 0.0}


def test_a_patch_pinned_to_an_older_module_version_renders_as_it_did(ctx):
    # Interference 0.1.0, before Balance's ends showed a beam as it shows alone (0.2.0): "A only"
    # of two unit beams was half as bright, and Coherence took no wire
    def fringes(version, *fields):
        patch = {"format": 1, "instances": [
            {"id": "fringes", "module": "interference", "version": version,
             "params": {"light": "laser", "balance": -1.0}},
            {"id": "flat", "module": "flat"}],
            "wires": [{"from": ["flat", "picture"], "to": ["fringes", port]} for port in fields]}
        with make_host(ctx) as host:
            host.load_patch(patch)
            assert host.patch()["instances"][0]["version"] == version
            return frames(host, "fringes")[0][..., :3] @ [0.2126, 0.7152, 0.0722]

    assert fringes("0.1.0") == pytest.approx(0.5, abs=1e-4)
    assert fringes("0.2.0") == pytest.approx(1.0, abs=1e-4)
    with pytest.raises(ManifestError, match="coherence"):
        fringes("0.1.0", "coherence")
    fringes("0.2.0", "coherence")


def newer_format():
    return {**TWO_PATTERNS, "format": PATCH_FORMAT + 1}


def newer_module():
    patch = json.loads(json.dumps(TWO_PATTERNS))
    patch["instances"][1]["version"] = "0.2.0"
    return patch


@pytest.mark.parametrize("patch, says", [(newer_format, f"format {PATCH_FORMAT + 1}"), (newer_module, "pattern 0.2.0")])
def test_a_patch_from_a_newer_version_fails_clearly_and_the_running_patch_plays_on(ctx, patch, says):
    with make_host(ctx) as host:
        host.load_patch(SPECKLES)
        before = frames(host, "one")[0]
        with pytest.raises(ManifestError) as err:
            host.load_patch(patch())
        after = frames(host, "one")[0]
    message = str(err.value)
    assert says in message and "newer" in message and "Update MagicLumenSynth" in message
    np.testing.assert_array_equal(after, before)


# --- Loading a patch over the control path (/lumensynth/patch/load <path>, as OSC sends it)

def test_a_control_message_loads_a_patch_file(ctx, tmp_path):
    (tmp_path / "look.json").write_text(json.dumps(TWO_PATTERNS), encoding="utf-8")
    with make_host(ctx) as host:
        host.load_patch(SPECKLES)
        assert host.apply_control_message("/lumensynth/patch/load", [str(tmp_path / "look.json")])
        assert [i["id"] for i in host.patch()["instances"]] == ["fringes", "left", "right"]
        frames(host, "fringes")


@pytest.mark.parametrize("args", [["missing.json"], ["not_a_patch.json"], ["newer.json"], [], [3.0]])
def test_a_patch_load_that_cant_load_changes_nothing_and_the_running_patch_plays_on(ctx, tmp_path, args, caplog):
    (tmp_path / "not_a_patch.json").write_text("[1, 2]", encoding="utf-8")
    (tmp_path / "newer.json").write_text(json.dumps(newer_module()), encoding="utf-8")
    args = [str(tmp_path / a) if isinstance(a, str) else a for a in args]
    with make_host(ctx) as host:
        host.load_patch(SPECKLES)
        before = frames(host, "one")[0]
        assert host.apply_control_message("/lumensynth/patch/load", args) is False
        assert [i["id"] for i in host.patch()["instances"]] == ["one", "two", "lines"]
        np.testing.assert_array_equal(frames(host, "one")[0], before)
    assert "/lumensynth/patch/load" in caplog.text


def test_a_patch_load_from_another_thread_lands_at_the_next_frame_on_the_hosts_own(ctx, tmp_path):
    # OSC and the page's HTTP arrive on their own threads; the GL context is the frame thread's
    (tmp_path / "look.json").write_text(json.dumps(TWO_PATTERNS), encoding="utf-8")
    answers = []
    with make_host(ctx) as host:
        host.load_patch(SPECKLES)
        osc = threading.Thread(target=lambda: answers.append(
            host.apply_control_message("/lumensynth/patch/load", [str(tmp_path / "look.json")])))
        osc.start()
        osc.join()
        assert answers == [True]
        assert [i["id"] for i in host.patch()["instances"]] == ["one", "two", "lines"]
        frames(host, "fringes")
        assert [i["id"] for i in host.patch()["instances"]] == ["fringes", "left", "right"]


# --- The starter patch

def test_a_new_patch_is_empty_at_the_hosts_canvas(ctx):
    with make_host(ctx) as host:
        host.load_patch(rig.starter())
        host.new_patch()
        patch = host.patch()
    assert patch["instances"] == [] and patch["wires"] == []
    assert patch["canvas"] == [W, H]


def test_the_starter_rig_opens_at_the_hosts_canvas(ctx):
    # what the rig is: tests/test_lumensynth_rig.py
    with make_host(ctx) as host:
        host.load_patch(bundled.read(bundled.STARTER))
        patch = host.patch()
    assert {"routera", "routerb", "mixer"} <= {i["id"] for i in patch["instances"]}
    assert patch["canvas"] == [W, H]                  # the host's canvas, not the starter's own


def test_the_starter_patch_is_the_same_on_windows_and_macos(ctx, monkeypatch, tmp_path):
    for platform in ("win32", "darwin"):
        monkeypatch.setattr(sys, "platform", platform)
        with make_host(ctx) as host:
            host.load_patch(rig.starter())
            host.save_patch(tmp_path / f"{platform}.json")
    windows, mac = ((tmp_path / f"{p}.json").read_text(encoding="utf-8") for p in ("win32", "darwin"))
    assert windows == mac
    assert '"module": "video_out"' in windows


def test_the_starter_rig_renders_fringes(ctx):
    with make_host(ctx, size=(192, 108)) as host:
        host.load_patch(rig.starter())
        fringes = next(i["id"] for i in host.patch()["instances"] if i["module"] == "interference")
        picture = frames(host, fringes)[0]
    lum = picture[..., :3] @ np.array([0.2126, 0.7152, 0.0722])
    row = lum[54]
    bright, dark = row > 0.8 * row.max(), row < 0.2 * row.max()
    assert bright.any() and dark.any()
    crossings = np.count_nonzero(np.diff(bright.astype(int)) == 1)
    assert 2 <= crossings <= 20                        # light and dark bands, each many pixels wide
    assert bright.sum() > 10 and dark.sum() > 10


# --- MagicLumenSynth's own settings folder; the last patch reopens

@pytest.mark.parametrize("platform, env, under", [
    ("win32", {"APPDATA": "R"}, "R"),
    ("darwin", {}, os.path.expanduser("~/Library/Application Support")),
    ("linux", {"XDG_CONFIG_HOME": "X"}, "X"),
])
def test_the_settings_folder_is_magiclumensynths_own_beside_magic_moire_studios(tmp_path, platform, env, under):
    moire = str(tmp_path / "moire")
    env = {k: str(tmp_path / v) if len(v) == 1 else v for k, v in env.items()}
    under = str(tmp_path / under) if len(under) == 1 else under
    got = settings.config_dir({**env, "MOIRE_CONFIG_DIR": moire}, platform, create=False)
    assert got == os.path.join(under, "MagicLumenSynth")
    assert got != moire


def test_an_environment_variable_moves_the_settings_folder_for_tests_and_dev(tmp_path):
    got = settings.config_dir({"LUMENSYNTH_CONFIG_DIR": str(tmp_path / "dev"), "APPDATA": str(tmp_path)}, "win32")
    assert got == str(tmp_path / "dev")
    assert os.path.isdir(got)


def test_the_last_patch_reopens_at_start_and_moire_studios_folder_is_never_touched(ctx, tmp_path, monkeypatch):
    moire, ours = tmp_path / "moire", tmp_path / "ours"
    moire.mkdir()
    monkeypatch.setenv("MOIRE_CONFIG_DIR", str(moire))
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(ours))
    with make_host(ctx) as host:
        session = settings.Session(host, settings.config_dir())
        session.start()                                  # first run: the starter patch
        starter = host.patch()
        host.apply_control_message("/lumensynth/pattern2/angle", [9.0])
        host.reroll_seed("pattern1")
        want_patch = host.patch()
        want = frames(host, "interference1", t=1.0)[0]      # the angle has glided in
        session.close()
    with make_host(ctx) as host:
        session = settings.Session(host, settings.config_dir())
        session.start()
        assert host.patch() == want_patch
        assert_same_render(frames(host, "interference1", t=1.0)[0], want)      # both at 1 s
        session.close()
    assert want_patch != starter
    assert list(moire.iterdir()) == []


def test_a_last_patch_that_wont_open_starts_the_starter_patch_and_is_kept(ctx, tmp_path):
    (tmp_path / "last_patch.json").write_text(json.dumps(newer_format()), encoding="utf-8")
    with make_host(ctx) as host:
        session = settings.Session(host, str(tmp_path))
        session.start()
        assert [i["id"] for i in host.patch()["instances"]][:3] == ["routera", "routerb", "mixer"]   # the rig
        assert f"format {PATCH_FORMAT + 1}" in session.error
        session.close()
    kept = json.loads((tmp_path / "last_patch.unopened.json").read_text(encoding="utf-8"))
    assert kept["format"] == PATCH_FORMAT + 1


def test_a_patch_opens_at_its_own_canvas_size(ctx):
    patch = {**TWO_PATTERNS, "canvas": [64, 48]}
    with make_host(ctx, size=(W, H)) as host:
        host.load_patch(patch)
        assert frames(host, "fringes")[0].shape == (48, 64, 4)


@pytest.mark.parametrize("t", [0.0, 1.3])          # 1.3 s: no layer has turned a whole symmetry
def test_the_magic_moire_studio_patch_draws_the_studios_default_look(ctx, t):
    """patches/magic_moire_studio.json is Magic Moire Studio 1.6's default screen as a patch: its
    two layers, blend and live output, with white lines (to show on a Viewer) and Layer B's
    pattern wavy lines. Its spacing and offsets are relative to the canvas, so at 540 px it
    matches the Studio's default layers so changed, scaled to 540 px."""
    size = 540
    with open(os.path.join(ROOT, "patches", "magic_moire_studio.json"), encoding="utf-8") as f:
        patch = json.load(f)
    patch["canvas"] = [size, size]
    layers = [dict(L, period=L["period"] * size / 2160, x=L["x"] * size / 2160) for L in DEFAULT_LAYERS]
    layers[1]["kind"] = "wavy_lines"
    canvases = [moire_studio.layer_canvas(L, size, size) for L in layers]
    studio = moire_studio.render_frame(layers, canvases, size, size, t, "alpha")[..., 3] / 255
    with Host((size, size), ctx=ctx, senders=no_senders) as host:
        host.load_patch(patch)
        host.set_time(t)
        host.run_frame()
        ours = host.read_output("blend")
    # the same lines: under 0.5% of pixels off by more than half (edges differ a little by driver:
    # 0.03% here on NVIDIA; a reversed spin is 3.7%)
    assert (np.abs(ours[..., 3] - studio) > 0.5).mean() < 0.005
    np.testing.assert_allclose(ours[..., :3], ours[..., 3:].repeat(3, axis=-1), atol=1e-3)   # white, premultiplied


# --- The bundled patches (bundled.py): File > Open patch lists them under the saved ones

def test_the_bundled_patches_are_the_rig_then_the_named_files():
    assert bundled.names() == ["Starter rig", "Bus Router: Program, Preview and Take",
                              "Color: six grades of one picture", "Effect chain: moire from a turned copy",
                              "Fields: wires into parameters", "Geometry: mirrors, tiles and edges",
                              "Interference and polarization", "Kaleidoscope", "Magic Moire Studio",
                              "Matrix router: sources to screens", "Modulation: LFOs and a Tracker"]
    with pytest.raises(KeyError):
        bundled.read("nobody")
    first = bundled.read("Magic Moire Studio")
    first["instances"].clear()
    assert bundled.read("Magic Moire Studio")["instances"]          # a fresh copy each time


@pytest.mark.parametrize("name", bundled.names())
def test_every_bundled_patch_opens_and_draws(ctx, name):
    with Host((96, 54), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read(name))
        host.set_time(0.5)
        host.run_frame()
        status = host.status()
        assert status["errors"] == {}
        assert all(np.isfinite(host.read_output(i["id"])).all() for i in host.patch()["instances"]
                   if i["module"] not in ("viewer", "router", "mixer", "video_out"))


def light_patch(size):
    doc = bundled.read("Interference and polarization")
    doc["canvas"] = list(size)
    return doc


def test_the_photoelastic_disc_shows_the_dark_cross_of_crossed_polarizers(ctx):
    """A point load under crossed polarizers (0 and 90 degrees, Spin not yet turned): where the
    principal stresses lie along the polarizers (the isoclinics, the horizontal and vertical
    through the load) no light passes; along the diagonals the stress colours do."""
    w, h = 160, 160
    with Host((w, h), ctx=ctx, senders=no_senders) as host:
        host.load_patch(light_patch((w, h)))
        lum = frames(host, "photoelastic")[0][..., :3] @ np.array([0.2126, 0.7152, 0.0722])
    c, r = w // 2, 30
    on_axes = [lum[c, c + r], lum[c, c - r], lum[c + r, c], lum[c - r, c]]
    diagonals = [lum[c + d, c + e] for d in (-21, 21) for e in (-21, 21)]
    assert max(on_axes) < 0.05 and min(diagonals) > 0.2


def test_the_quartz_wedge_is_dark_at_zero_retardance_and_coloured_away_from_it(ctx):
    """Michel-Levy: a wedge under crossed polarizers is black where its retardance is zero (the
    middle of the canvas) and shows interference colours of the first orders beside it."""
    w, h = 200, 20
    with Host((w, h), ctx=ctx, senders=no_senders) as host:
        host.load_patch(light_patch((w, h)))
        row = frames(host, "wedge")[0][h // 2, :, :3]
    assert row[w // 2].max() < 0.02
    spread = row.max(axis=1) - row.min(axis=1)                 # saturation, roughly
    assert spread[w // 2 + 20:].max() > 0.3


def test_a_phase_wired_into_the_fast_axis_makes_a_vortex_plate_with_four_dark_brushes(ctx):
    """Fields: a radial Pattern's phase (two cycles a turn) wired into Polarizer's Fast axis at
    depth 180 turns the axis with the angle round the centre (a q-plate). Under crossed
    polarizers it is dark where the axis lies along one of them: four brushes, along the canvas's
    axes before Spin has turned anything; bright between them."""
    w = h = 160
    doc = bundled.read("Fields: wires into parameters")
    doc["canvas"] = [w, h]
    with Host((w, h), ctx=ctx, senders=no_senders) as host:
        host.load_patch(doc)
        lum = frames(host, "qplate")[0][..., :3] @ np.array([0.2126, 0.7152, 0.0722])
    c, r, d = w // 2, 40, 28
    on_axes = [lum[c, c + r], lum[c, c - r], lum[c + r, c], lum[c - r, c]]
    diagonals = [lum[c + a, c + b] for a in (-d, d) for b in (-d, d)]
    assert max(on_axes) < 0.05 and min(diagonals) > 0.15


def test_the_bundled_patches_modulators_name_real_shapes_and_rates():
    """A modulator with a shape or rate the host doesn't know falls back to a sine quietly: a
    bundled patch must name ones it knows."""
    for name in bundled.names():
        for inst in bundled.read(name)["instances"]:
            for param, mod in (inst.get("mods") or {}).items():
                where = f"{name}: {inst['id']}.{param}"
                if "source" in mod:                                 # a Follower
                    continue
                assert mod["shape"] in SHAPES, where
                if mod.get("sync"):
                    assert mod["rate"] in DIVISIONS, where



def test_no_bundled_patch_drifts_a_light_that_isnt_a_laser():
    """Drift adds path difference for ever: past a white or band light's coherence length its
    fringes fade to flat colour within seconds. Only a laser's keep going."""
    for name in bundled.names():
        for inst in bundled.read(name)["instances"]:
            if inst["module"] == "interference" and inst["params"].get("drift"):
                assert inst["params"].get("light") == "laser", f"{name}: {inst['id']}"


def shows(host, port, sources):
    """Which of `sources` (instance ids) an output port (instance, port) shows: its 1-based
    number, or 0 for none of them."""
    got = host.read_output(*port)
    diffs = [np.abs(got - host.read_output(s)).mean() for s in sources]
    return 1 + int(np.argmin(diffs)) if min(diffs) < 1e-3 else 0


LIGHTS = ["fringes", "wedge", "disc", "spiral"]          # the router patches' inputs 1-4


def test_the_matrix_shows_one_input_on_two_screens_and_steps_the_centre_on_the_beat(ctx):
    """Matrix router: outputs 1 and 3 both show input 1; an LFO (a rising saw over 4 bars,
    2 +- 1.4) moves output 2 through inputs 1, 2 and 3, each change landing on a beat (the
    Matrix's quantize, next_beat: at 120 BPM every half second)."""
    with Host((64, 36), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read("Matrix router: sources to screens"))
        centre, changes = [], []
        for k in range(161):                             # 16 s: two of the LFO's cycles
            host.set_time(k / 10)
            host.run_frame()
            assert shows(host, ("matrix", "output1"), LIGHTS) == shows(host, ("matrix", "output3"), LIGHTS) == 1
            now = shows(host, ("matrix", "output2"), LIGHTS)
            if centre and now != centre[-1]:
                changes.append(k / 10)
            centre.append(now)
    assert set(centre) == {1, 2, 3}
    assert changes and all(t % 0.5 < 0.15 for t in changes)          # on a beat (seen within a frame of it)


def test_a_take_swaps_program_and_preview_on_the_next_bar_and_the_second_router_adds_the_effect(ctx):
    """Bus Router: Program shows input 1 and Preview input 3. A Take waits for the next bar
    (quantize next_bar: 4 beats, 2 s at 120 BPM), then swaps them. The second router puts
    Program on air clean; its Take puts the kaleidoscoped Program on air instead."""
    with Host((64, 36), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read("Bus Router: Program, Preview and Take"))
        frames(host, "router", t=0.5)
        assert shows(host, ("router", "program"), LIGHTS) == 1
        assert shows(host, ("router", "preview"), LIGHTS) == 3
        np.testing.assert_allclose(host.read_output("fx", "program"), host.read_output("router", "program"), atol=1e-6)
        host.apply_control_message("/lumensynth/router/take", [])
        frames(host, "router", t=1.5)                    # not yet: the bar starts at 2 s
        assert shows(host, ("router", "program"), LIGHTS) == 1
        frames(host, "router", t=2.1)
        assert shows(host, ("router", "program"), LIGHTS) == 3
        assert shows(host, ("router", "preview"), LIGHTS) == 1
        host.apply_control_message("/lumensynth/fx/take", [])
        frames(host, "router", t=2.6)                    # the effect's router cuts on the beat
        np.testing.assert_allclose(host.read_output("fx", "program"), host.read_output("kaleido"), atol=1e-6)



def linear(hex_colour):
    """An sRGB #rrggbb as linear Rec.709, as a colour parameter reaches the shader."""
    c = np.array([int(hex_colour[k:k + 2], 16) / 255 for k in (1, 3, 5)])
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def test_the_color_grades_threshold_to_black_and_white_and_tint_between_two_colours(ctx):
    """Color: Threshold leaves only black and white; a Duotone (no saturation, Tint amount 1)
    puts every pixel on the line from Tint A (the darks) to Tint B (the lights)."""
    doc = bundled.read("Color: six grades of one picture")
    with Host((96, 54), ctx=ctx, senders=no_senders) as host:
        host.load_patch(doc)
        thresh, duo = frames(host, "thresh", "duotone", t=0.0)     # the LFO at its centre: level 0.7
    levels = np.unique(np.round(thresh[..., :3], 3))
    assert set(levels) <= {0.0, 1.0} and len(levels) == 2
    tints = {i["id"]: i["params"] for i in doc["instances"]}["duotone"]
    a, b = linear(tints["tint_a"]), linear(tints["tint_b"])
    rgb = duo[..., :3].reshape(-1, 3)
    t = np.clip((rgb - a) @ (b - a) / ((b - a) @ (b - a)), 0, 1)
    assert np.abs(rgb - (a + t[:, None] * (b - a))).max() < 0.02


def test_the_quad_mirror_is_symmetric_both_ways(ctx):
    """Geometry: Mirror quad folds the top-left quarter into all four: the picture is the same
    flipped left to right and top to bottom."""
    with Host((96, 54), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read("Geometry: mirrors, tiles and edges"))
        quad = frames(host, "quad", t=1.0)[0]
    np.testing.assert_allclose(quad, quad[:, ::-1], atol=0.02)
    np.testing.assert_allclose(quad, quad[::-1, :], atol=0.02)


def test_xor_of_a_pattern_and_its_turned_copy_covers_where_exactly_one_does(ctx):
    """Effect chain: the Mixer's xor of the Lines and their turned, scaled copy (Geometry) covers
    a + b - 2ab: where exactly one of them has a line. That is the moire."""
    with Host((160, 90), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read("Effect chain: moire from a turned copy"))
        lines, turned, moire = frames(host, "lines", "turned", "moire", t=1.0)
    a, b = lines[..., 3], turned[..., 3]
    np.testing.assert_allclose(moire[..., 3], a + b - 2 * a * b, atol=0.02)
