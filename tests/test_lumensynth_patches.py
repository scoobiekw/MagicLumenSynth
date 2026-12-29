"""Patches (#53) through the headless Host seam: save and load, seeds, the starter patch, and
MagicLumenSynth's own settings folder. A patch is checked by the frames it gives and by the
file it writes. The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux
(Mesa llvmpipe) and macOS."""
import json
import os
import sys
import threading
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import blend  # noqa: E402  (Magic Moire Studio, reference/: conftest.py)
import moire_studio  # noqa: E402
from app_state import DEFAULT_LAYERS  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.modulators import DIVISIONS  # noqa: E402
from lumensynth.modulators import SHAPES  # noqa: E402
from lumensynth.patch import PATCH_FORMAT  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402
from test_lumensynth_sources import Receivers  # noqa: E402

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
    want["clock"]["quantize"] = "next_beat"         # the global Quantize (#903)
    want["instances"][0]["params"]["bypass"] = False    # the host's Bypass, which a module that isn't an Output has
    want["instances"][0]["params"]["half_size"] = False     # and its Half size
    assert saved == want


def test_a_saved_patch_pins_module_versions_and_holds_the_canvas_names_and_seeds(ctx):
    with make_host(ctx, size=(320, 180)) as host:
        host.load_patch(TWO_PATTERNS)
        saved = host.patch()
    assert saved["format"] == PATCH_FORMAT
    assert saved["canvas"] == [320, 180]
    for inst in saved["instances"]:
        assert inst["version"] == {"interference": "0.3.0", "pattern": "0.1.0"}[inst["module"]]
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
        ours = host.read_output("over_background")      # the Studio's transparent background: unchanged
    # the same lines: under 0.5% of pixels off by more than half (edges differ a little by driver:
    # 0.03% here on NVIDIA; a reversed spin is 3.7%)
    assert (np.abs(ours[..., 3] - studio) > 0.5).mean() < 0.005
    np.testing.assert_allclose(ours[..., :3], ours[..., 3:].repeat(3, axis=-1), atol=1e-3)   # white, premultiplied


def studio_patch(size, mode, background):
    """patches/magic_moire_studio.json at size x size, its Blend in `mode` and its Background (the
    Solid under the second Mixer) the Studio's `background`: a name or '#rrggbb' / '#rrggbbaa'."""
    with open(os.path.join(ROOT, "patches", "magic_moire_studio.json"), encoding="utf-8") as f:
        patch = json.load(f)
    patch["canvas"] = [size, size]
    *rgb, alpha = blend.hex_rgba(blend.background_color(background))
    params = {i["id"]: i["params"] for i in patch["instances"]}
    params["blend"]["mode"] = mode
    params["background"].update(color="#" + "".join(f"{round(c * 255):02x}" for c in rgb), opacity=alpha)
    return patch


@pytest.mark.parametrize("background", ["white", "black", "#3366cc", "#3366cc80"])
@pytest.mark.parametrize("mode", blend.MODES)
def test_the_magic_moire_studio_patch_shows_the_studios_backgrounds_in_every_mode(ctx, mode, background):
    """#140: the Studio lays its background under the finished blend, source-over, in every mode
    (blend.blend_np); the patch does the same with a Solid as A of a second alpha Mixer, the Blend
    as its B. White, Black, a custom colour and one half see-through, against render_frame.

    Where both draw each layer fully on or fully off (much of the picture) they agree to 8-bit
    rounding: the background's colour and opacity, and the lines over it. Elsewhere, on the lines'
    soft edges, the default-look test's bound holds: the Pattern's edges already differ a little
    from the Studio's (Difference turns that into grey where both lines are), and over a coloured background the colour differs by design too, since the
    Studio composites sRGB values and the Host linear light (as its Mixer always does): half a
    white line over black is 0.5 there and 0.74 here."""
    size, t = 270, 1.3
    layers = [dict(L, period=L["period"] * size / 2160, x=L["x"] * size / 2160, color="#ffffff")    # the patch's
              for L in DEFAULT_LAYERS]                                                              # white lines
    layers[1]["kind"] = "wavy_lines"
    canvases = [moire_studio.layer_canvas(L, size, size) for L in layers]
    studio = moire_studio.render_frame(layers, canvases, size, size, t, mode, background) / 255
    if studio.shape[-1] == 3:                               # opaque: the Studio drops the alpha
        studio = np.concatenate([studio, np.ones(studio.shape[:2] + (1,))], axis=-1)
    studio_layers = [moire_studio.render_frame([L], [c], size, size, t, "alpha")[..., 3] / 255
                     for L, c in zip(layers, canvases)]
    with Host((size, size), ctx=ctx, senders=no_senders) as host:
        host.load_patch(studio_patch(size, mode, background))
        host.set_time(t)
        host.run_frame()
        prem = host.read_output("over_background").astype(float)
        our_layers = [host.read_output(k)[..., 3] for k in ("layer_a", "layer_b")]
    a = prem[..., 3:]
    ours = np.concatenate([linear_to_srgb(np.where(a > 0, prem[..., :3] / np.maximum(a, 1e-8), 0.0)), a], axis=-1)
    off = np.abs(ours - studio)
    off[..., :3] *= studio[..., 3:]                         # colour counts as much as it shows
    off = off.max(axis=-1)
    plain = np.ones((size, size), bool)                     # each layer fully on or off in both
    for theirs, ours_ in zip(studio_layers, our_layers):
        plain &= ((theirs < 0.5 / 255) & (ours_ < 1e-3)) | ((theirs > 254.5 / 255) & (ours_ > 1 - 1e-3))
    assert plain.mean() > 0.4
    assert (off[plain] > 2.5 / 255).mean() < 0.005
    assert (off > 0.5).mean() < 0.005                       # the default-look test's bound


def linear_to_srgb(c):
    c = np.clip(c, 0.0, 1.0)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


# --- The bundled patches (bundled.py): File > Open patch lists them under the saved ones

def test_the_bundled_patches_are_the_rig_then_the_named_files():
    assert bundled.names() == ["Starter rig", "Audio In: sound into light", "Bus Router: Program, Preview and Take",
                              "Camera: a color key", "Camera: clean plate, walk in to cut",
                              "Camera: motion and flow", "Camera: the camera as the light",
                              "Camera: your hand as a controller", "Clip show: four clips on a Chataigne timeline",
                              "Clock: a show synced to the beat",
                              "Color: six grades of one picture", "DMX In: a console's pixel map as light",
                              "Effect chain: moire from a turned copy",
                              "Fields: wires into parameters", "Geometry: mirrors, tiles and edges",
                              "Interference and polarization", "Kaleidoscope",
                              "Laser speckle: a rough surface in a laser's light",
                              "Light: thin film, beats and stacked retarders",
                              "Logo fill 1: a clip inside a solid logo", "Logo fill 2: only a logo's light parts",
                              "Magic Moire Studio",
                              "Mapping: three projectors through a 4K quad splitter", "Mapping: three projectors, edge-blended",
                              "Mapping: two projectors, edge-blended",
                              "Matrix router: sources to screens", "MIDI and OSC: the TouchOSC layout's tour",
                              "Modulation: LFOs and a Tracker", "Outputs: Full Screen and Video Out side by side",
                              "Performance instrument: two sides, a crossfader and mirrors",
                              "Soap film: a draining, swirling thin film",
                              "Video effects rack: another app's picture"]
    with pytest.raises(KeyError):
        bundled.read("nobody")
    first = bundled.read("Magic Moire Studio")
    first["instances"].clear()
    assert bundled.read("Magic Moire Studio")["instances"]          # a fresh copy each time


def no_devices(system, name, options, receives):
    """No camera, NDI source or Spout/Syphon sender, as on CI: the source modules show nothing."""
    raise LookupError(f"no {system} source in the tests")


@pytest.mark.parametrize("devices", ["none", "silent"])
@pytest.mark.parametrize("name", bundled.names())
def test_every_bundled_patch_opens_and_draws(ctx, name, devices):
    """With no camera, NDI or Spout/Syphon source at all, and with sources that open but send
    nothing yet (a camera starting up)."""
    receivers = no_devices if devices == "none" else Receivers()
    with Host((96, 54), ctx=ctx, senders=no_senders, receivers=receivers) as host:
        host.load_patch(bundled.read(name))
        host.set_time(0.5)
        host.run_frame()
        status = host.status()
        assert status["errors"] == {}
        assert all(np.isfinite(host.read_output(i["id"])).all() for i in host.patch()["instances"]
                   if i["module"] not in ("viewer", "router", "mixer", "video_out", "ptz"))     # ptz: no picture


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


def test_no_bundled_patch_wires_two_pictures_into_one_input():
    """MagicLumenSynth#633: an input takes one wire, and a load keeps one of two quietly, so a
    patch file with two says two things and shows one."""
    for name in bundled.names():
        inputs = [tuple(w["to"]) for w in bundled.read(name)["wires"]]
        assert sorted({i for i in inputs if inputs.count(i) > 1}) == [], name



def test_no_bundled_patch_drifts_a_light_that_isnt_a_laser():
    """Drift adds path difference for ever: past a white or band light's coherence length its
    fringes fade to flat colour within seconds. Only a laser's keep going."""
    for name in bundled.names():
        for inst in bundled.read(name)["instances"]:
            if inst["module"] == "interference" and inst["params"].get("drift"):
                assert inst["params"].get("light") == "laser", f"{name}: {inst['id']}"


TILT = ("tilt_angle", "fringe_spacing")      # Interference's own tilt fringes: drawn only where Path has no coverage


def test_no_bundled_patch_modulates_tilt_fringes_that_a_wired_path_hides():
    """Interference draws its tilt fringes (Tilt angle, Fringe spacing) only where Path has no
    coverage: a Phase in Path covers the whole picture, so a Modulator on either changes nothing
    (scoobiekw/MagicLumenSynth#280: Camera: motion's up and down played a hidden tilt)."""
    for name in bundled.names():
        doc = bundled.read(name)
        pathed = {w["to"][0] for w in doc["wires"] if w["to"][1] == "path"}
        for inst in doc["instances"]:
            if inst["module"] == "interference" and inst["id"] in pathed:
                assert not set(inst.get("mods", {})) & set(TILT), f"{name}: {inst['id']}"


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


def srgb_to_linear(frame):
    """A sent sRGB RGBA8 frame's colour, decoded to linear light."""
    c = frame[..., :3].astype(float) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def test_two_projectors_blend_across_their_overlap_into_the_whole_canvas(ctx):
    """Mapping, two projectors: the patch opens at its own 3000 x 1080 canvas; each Mapping sends
    1920 x 1080, the left showing canvas px 0-1920 and the right 1080-3000, each fading out
    across the 840 px they share. Halfway across the overlap each sends half the canvas's light
    (blend luminance 0.5), and the Wall (the two put back side by side and added) is the canvas."""
    with Host((96, 54), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read("Mapping: two projectors, edge-blended"))
        canvas, wall = frames(host, "fringes", "wall", t=0.5)
        left, right = srgb_to_linear(host.sent_frame("left")), srgb_to_linear(host.sent_frame("right"))
        assert host.status()["errors"] == {}
    assert canvas.shape[:2] == (1080, 3000)
    assert left.shape[:2] == right.shape[:2] == (1080, 1920)
    canvas = canvas[..., :3]
    assert canvas.max() <= 1.0              # nothing to clip: each projector would clip its half on its own
    np.testing.assert_allclose(wall[..., :3], canvas, atol=0.01)
    np.testing.assert_allclose(left[:, :1080], canvas[:, :1080], atol=0.01)        # outside the overlap: all of it
    np.testing.assert_allclose(right[:, 840:], canvas[:, 1920:], atol=0.01)
    mid = canvas[:, 1500]                                         # the overlap's middle: left col 1500, right col 420
    lit = mid > 0.05                                              # not lost in 8 bits
    assert lit.sum() > 100
    for half in (left[:, 1500], right[:, 420]):
        assert np.median(half[lit] / mid[lit]) == pytest.approx(0.5, abs=0.03)
    assert left[:, -1].max() < 0.01 and right[:, 0].max() < 0.01  # each fades to black at its inner edge


def test_three_projectors_blend_across_both_overlaps_into_the_whole_canvas(ctx):
    """Mapping, three projectors: a 5184 x 1080 canvas across three 1920 x 1080 projectors
    overlapping by 288 px (15 %), which the blend helper keeps square. The left shows canvas px
    0-1920, the middle 1632-3552 and the right 3264-5184; halfway across each overlap each
    neighbour sends half the canvas's light, and the Wall (the three put back and added) is the
    canvas: no band at either overlap, at any grey of the ramp."""
    plan = mapping.blend_plan(3, 1, (5184, 1080), [(1920, 1080)] * 3, overlap_px=[288, 0])
    assert plan["overlap_fit"] == [288, 0] and plan["canvas_fit"] == [5184, 1080]
    with Host((96, 54), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read("Mapping: three projectors, edge-blended"))
        canvas, wall = frames(host, "picture", "wall", t=0.5)
        sent = {k: srgb_to_linear(host.sent_frame(k)) for k in ("left", "middle", "right")}
        assert host.status()["errors"] == {}
    assert canvas.shape[:2] == (1080, 5184)
    assert all(f.shape[:2] == (1080, 1920) for f in sent.values())
    canvas = canvas[..., :3]
    assert canvas.max() <= 1.0
    np.testing.assert_allclose(wall[..., :3], canvas, atol=0.01)
    left, middle, right = sent["left"], sent["middle"], sent["right"]
    np.testing.assert_allclose(left[:, :1632], canvas[:, :1632], atol=0.01)          # outside the overlaps
    np.testing.assert_allclose(middle[:, 288:1632], canvas[:, 1920:3264], atol=0.01)
    np.testing.assert_allclose(right[:, 288:], canvas[:, 3552:], atol=0.01)
    for a, ac, b, bc, x in ((left, 1776, middle, 144, 1776), (middle, 1776, right, 144, 3408)):   # each overlap's middle
        lit = canvas[:, x] > 0.05
        assert lit.sum() > 100
        for half in (a[:, ac], b[:, bc]):
            assert np.median(half[lit] / canvas[:, x][lit]) == pytest.approx(0.5, abs=0.03)
    grey = canvas[:, 2646, 0]                            # between the grid's lines: the ramp, white at the top to black at the bottom
    assert np.median(grey[:40]) > 0.8 and np.median(grey[-40:]) < 0.05


def test_the_quad_splitter_patch_sends_the_three_projectors_in_three_tiles_of_one_4k_output(ctx):
    """Mapping, three projectors through a 4K quad splitter: one 3840 x 2160 Mapping whose three
    surfaces, each pinned to its 1080p tile (1 2 / 3 4, left to right, top to bottom), are what
    the three-projector patch's three Mappings send, so the wall controller cuts it into the same
    three pictures; tile 4 is black."""
    with Host((96, 54), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read("Mapping: three projectors, edge-blended"))
        frames(host, "picture", t=0.5)
        three = [host.sent_frame(k).astype(int) for k in ("left", "middle", "right")]
        host.load_patch(bundled.read("Mapping: three projectors through a 4K quad splitter"))
        frames(host, "picture", t=0.5)
        one = host.sent_frame("splitter").astype(int)
        assert host.status()["errors"] == {}
    assert one.shape[:2] == (2160, 3840)
    tiles = [one[1080 * (i // 2):1080 * (i // 2 + 1), 1920 * (i % 2):1920 * (i % 2 + 1)] for i in range(4)]
    assert tiles[3][..., :3].max() == 0                         # tile 4: no projector, black
    for i, tile in enumerate(three):
        diff = np.abs(tiles[i] - tile).max(axis=2)
        # the same picture: a few antialiased line edges differ (the pins are 6-decimal shares of
        # the output, a fraction of a px apart), never a band or a shift
        assert np.percentile(diff, 99.5) <= 2 and diff.max() <= 16 and diff.mean() < 0.1, f"tile {i + 1}"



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


def logo_fill(ctx, name, one_box, *ids):
    """Those modules' pictures in a Logo fill patch, once its two files are open, with a Shape mask
    ("one_box", with these parameters) wired to its Logo and Fill, as its guide's last exercise has it."""
    patch = bundled.read(name)
    patch["instances"].append({"id": "one_box", "module": "shape_mask", "params": one_box})
    patch["wires"] += [{"from": ["logo", "picture"], "to": ["one_box", "picture"]},
                       {"from": ["fill", "picture"], "to": ["one_box", "fill"]}]
    with Host((320, 180), ctx=ctx, senders=no_senders) as host:
        host.load_patch(patch)
        host.set_time(1.0)
        ends = time.monotonic() + 20
        while time.monotonic() < ends:
            host.run_frame()
            if host.read_output("logo")[..., 3].max() > 0 and host.read_output("fill")[..., 3].min() > 0:
                break
            time.sleep(0.01)
        return [host.read_output(i) for i in ("logo", "fill", *ids, "one_box")]


def test_logo_fill_1_keeps_the_clip_inside_the_logo_as_a_shape_mask_does(ctx):
    logo, fill, black, masked, result, one_box = logo_fill(
        ctx, "Logo fill 1: a clip inside a solid logo", {"fills": "whole_shape"}, "black", "masked", "result")
    solid, clear = logo[..., 3] > 0.99, logo[..., 3] < 0.01
    assert 0.1 < solid.mean() < 0.6 and clear.mean() > 0.2                          # a logo, not a full frame
    assert black[solid][:, :3].max() < 0.01 and black[clear][:, :3].min() > 0.04    # step 1 can be seen
    np.testing.assert_allclose(masked[solid], fill[solid], atol=0.01)
    np.testing.assert_allclose(masked[clear], 0, atol=0.01)
    np.testing.assert_allclose(result[solid], fill[solid], atol=0.01)
    np.testing.assert_allclose(result[clear], black[clear], atol=0.01)
    np.testing.assert_allclose(one_box, masked, atol=0.01)


def test_logo_fill_2_fills_the_light_parts_and_keeps_the_shading_as_a_shape_mask_does(ctx):
    logo, fill, light, filled, result, one_box = logo_fill(
        ctx, "Logo fill 2: only a logo's light parts", {}, "light", "light_filled", "result")
    solid = logo[..., 3] > 0.99
    lum = logo[..., :3] @ np.array([0.2126, 0.7152, 0.0722])
    letters, plate = solid & (lum > 0.2), solid & (lum < 0.005)
    assert letters.mean() > 0.1 and plate.mean() > 0.02
    assert light[letters][:, 3].min() > 0.99 and light[plate][:, 3].max() < 0.01    # the Luma key tells them apart
    np.testing.assert_allclose(filled[letters], fill[letters], atol=0.01)           # flat: no shading yet
    np.testing.assert_allclose(result[letters][:, :3], fill[letters][:, :3] * lum[letters][:, None], atol=0.02)
    assert result[plate][:, :3].max() < 0.02                                        # the black outline is back
    np.testing.assert_allclose(one_box[solid], result[solid], atol=0.03)


# --- The camera patches, with a stand-in camera (test_lumensynth_sources.Receivers) showing
# generated pictures: CI has no camera

CW, CH = 160, 90


def room(*shapes, grey=40):
    """A dim room (an RGBA picture, top row first) with shapes in it: ("disc", (x, y), r, colour)
    or ("box", (x0, y0, x1, y1), colour), in px."""
    f = np.zeros((CH, CW, 4), np.uint8)
    f[...] = (grey, grey, grey, 255)
    yy, xx = np.mgrid[0:CH, 0:CW]
    for shape in shapes:
        if shape[0] == "disc":
            _, (x, y), r, colour = shape
            f[(xx + 0.5 - x) ** 2 + (yy + 0.5 - y) ** 2 <= r ** 2] = (*colour, 255)
        else:
            _, (x0, y0, x1, y1), colour = shape
            f[y0:y1, x0:x1] = (*colour, 255)
    return f


WHITE_LIGHT, RED, GREEN = (240, 235, 225), (220, 20, 20), (30, 200, 30)


class Camera:
    """A bundled patch with a stand-in camera ("any") showing `picture`; show() changes it."""

    def __init__(self, ctx, name, picture, system="camera"):
        self.receivers = Receivers()
        self.receivers.pictures[(system, "any")] = [picture]
        self.host = Host((CW, CH), ctx=ctx, senders=no_senders, receivers=self.receivers)
        self.host.load_patch(bundled.read(name))
        instances = self.host.patch()["instances"]
        self.host.watch([i["id"] for i in instances if i["module"] == "viewer"])
        self.trackers = [self.host.service(i["id"], "tracker").tracker for i in instances if i["module"] == "tracker"]
        self.t = 0.0
        deadline = time.monotonic() + 5
        while not self.receivers.opened:            # the receiver opens on a thread of its own
            assert time.monotonic() < deadline, "the stand-in source never opened"
            self.run(1 / 30)

    def show(self, picture):
        self.receivers.opened[-1].pictures.append(picture)

    def run(self, seconds, each=None):
        """Run frames at 30 fps for `seconds` on the host's clock. each(): a picture to show
        before each frame. The Trackers measure on their own threads a frame behind: each frame
        waits (up to 0.2 s) for them to measure the frame before, so on a slow machine the
        Measurements keep up with the host's clock, as they do at 30 fps on a real one."""
        for _ in range(round(seconds * 30)):
            if each is not None and self.receivers.opened:
                self.show(each())
            before = [tracker.result() for tracker in self.trackers]
            self.t += 1 / 30
            self.host.set_time(self.t)
            self.host.run_frame()
            deadline = time.monotonic() + 0.2
            while self.receivers.opened and time.monotonic() < deadline and any(
                    tracker.result() is old for tracker, old in zip(self.trackers, before)):
                time.sleep(0.001)

    def measure(self, name):
        return self.host.measured.value(name)

    def value(self, instance, param):
        """A parameter's value now, as modulated."""
        return dict(self.host.controls())[f"/lumensynth/{instance}/{param}"][0]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.host.release()


def test_a_hand_in_front_of_the_camera_steers_the_fringes_and_turns_the_analyser(ctx):
    """Camera: your hand as a controller. A bright hand (a disc) right of centre makes Hand/x
    positive, and its Follower moves Fringes' Path offset up from 0; left of centre, down. Its
    area turns the Wedge's analyser from crossed (90) towards parallel."""
    name = "Camera: your hand as a controller"
    with Camera(ctx, name, room()) as cam:
        cam.run(1.0)
        assert cam.value("fringes", "path_offset") == pytest.approx(0, abs=1)        # nothing bright: at rest
        assert cam.value("wedge", "analyzer_angle") == pytest.approx(90, abs=0.5)
        cam.show(room(("disc", (130, 45), 18, WHITE_LIGHT)))
        cam.run(1.5)
        assert cam.measure("Hand/x") > 0.5
        assert cam.value("fringes", "path_offset") > 500
        assert cam.value("wedge", "analyzer_angle") < 85
        cam.show(room(("disc", (30, 45), 18, WHITE_LIGHT)))
        cam.run(1.5)
        assert cam.measure("Hand/x") < -0.5
        assert cam.value("fringes", "path_offset") < -500


def test_more_green_dye_makes_more_kaleidoscope_segments_and_red_counts_for_nothing(ctx):
    """Camera: a color key. The Tracker keys green (hue 1/3) and counts the green blobs; its blobs
    Measurement (out of Most, 6) adds segments to the Kaleidoscope's 3. A red disc (or skin) isn't green."""
    name = "Camera: a color key"
    segments = []
    pictures = [room(("disc", (40, 45), 10, RED)),
                room(("disc", (40, 45), 10, RED), ("disc", (80, 20), 10, GREEN)),
                room(("disc", (40, 45), 10, RED), ("disc", (80, 20), 10, GREEN), ("disc", (120, 70), 10, GREEN),
                     ("disc", (20, 15), 10, GREEN))]
    with Camera(ctx, name, pictures[0]) as cam:
        for greens, pic in zip((0, 1, 3), pictures):
            cam.show(pic)
            cam.run(3.0)                    # the Follower's release is 1 s
            assert cam.measure("Dye/blobs") == pytest.approx(greens / 6, abs=0.01)
            segments.append(cam.value("kaleido", "segments"))
    assert segments[0] == pytest.approx(3, abs=0.1)
    assert segments[0] + 1 < segments[1] < segments[2] - 2


def test_moving_across_the_camera_turns_the_rings_flow_and_keeping_still_lets_it_settle(ctx):
    """Camera: motion and flow. A disc moving right gives a positive flow_x, and the Rings' flow
    follows it; moving left, the other way. Kept still, the flow eases back (release 1.5 s).
    Moving down gives a positive flow_y, which the Film's Path offset follows; up, the other way."""
    name = "Camera: motion and flow"
    with Camera(ctx, name, room()) as cam:
        for direction in (1, -1):
            x = [80 - 60 * direction]

            def moving():
                x[0] += 1.5 * direction
                return room(("disc", (x[0], 45), 14, WHITE_LIGHT))
            cam.run(2.5, each=moving)          # long enough to undo the other way's release
            assert cam.measure("Motion/flow_x") * direction > 0.02
            assert cam.value("rings", "flow") * direction > 0.1
        cam.run(6.0)                         # still: nothing moves
        assert abs(cam.value("rings", "flow")) < 0.05
        for direction in (1, -1):              # down, then up: the Film's Path offset follows flow_y
            y = [45 - 30 * direction]

            def moving_up_or_down():
                y[0] += 1.0 * direction
                return room(("disc", (80, y[0]), 14, WHITE_LIGHT))
            cam.run(2.5, each=moving_up_or_down)
            assert cam.measure("Motion/flow_y") * direction > 0.02
            assert cam.value("film", "path_offset") * direction > 50       # nm: the rings' colours shift


def test_a_clean_plate_keys_only_whats_new_and_walking_in_takes_the_next_look(ctx):
    """Camera: clean plate, walk in to cut. Without a plate the brightness key takes the lamp; with
    the empty room kept as the plate, only what has come in since. Someone walking in (a tall box)
    lifts Scene/area past 0.15, which fires the Looks' Take (the patch's measure_triggers): on the
    next beat, You, in light goes on air."""
    name = "Camera: clean plate, walk in to cut"
    lamp = ("disc", (30, 20), 10, WHITE_LIGHT)
    with Camera(ctx, name, room(lamp)) as cam:
        cam.run(1.0)
        assert cam.host.read_output("scene", "mask")[20, 30, 3] > 0.9        # the lamp, keyed
        cam.host.apply_control_message("/lumensynth/scene/clean_plate", [])
        cam.run(0.5)
        assert cam.value("router", "program") == 1
        cam.show(room(lamp, ("box", (90, 10, 130, 90), (200, 180, 160))))
        cam.run(1.5)
        assert cam.measure("Scene/area") > 0.2
        mask = cam.host.read_output("scene", "mask")
        assert mask[20, 30, 3] < 0.1 and mask[50, 110, 3] > 0.9             # not the lamp: the newcomer
        assert cam.value("router", "program") == 2
        lit = cam.host.read_output("lit")
        assert lit[50, 110, 3] > 0.9 and lit[50, 50, 3] < 0.1                # fringes only on them


def test_the_camera_lights_the_sheet_and_its_brightness_is_the_films_thickness(ctx):
    """Camera: the camera as the light. Into the Polarizer's Light, the camera's picture is the
    light: half as bright a camera, half as bright a picture. Into Interference's Path, its
    luminance is path difference: dark and bright give different interference colours."""
    name = "Camera: the camera as the light"
    got = {}
    for level in (255, 186):                      # 186: half of 255 in linear light, near enough
        with Camera(ctx, name, room(grey=level)) as cam:
            cam.run(0.5)
            got[level] = cam.host.read_output("sheet")[..., :3], cam.host.read_output("film")[..., :3]
    sheet_full, sheet_half = got[255][0], got[186][0]
    lit = sheet_full.max(axis=-1) > 0.1
    ratio = sheet_half[lit].sum() / sheet_full[lit].sum()
    assert ratio == pytest.approx(0.5, abs=0.05)
    assert np.abs(got[255][1].mean(axis=(0, 1)) - got[186][1].mean(axis=(0, 1))).max() > 0.1


def test_a_reversed_wedge_cancels_the_first_and_two_lines_beat(ctx):
    """Light: stacked retarders and two-line beats. At the start (the reversed wedge's LFO at its
    centre) the reversed wedge takes away the first one's retardance, leaving the plate's own:
    one flat colour, where one wedge alone runs through its orders. Two lines, 532 and 600 nm,
    beat: their fringes fall in and out of step across the picture."""
    w, h = 320, 20
    with Host((w, h), ctx=ctx, senders=no_senders) as host:
        host.load_patch(bundled.read("Light: thin film, beats and stacked retarders"))
        wedge, stack, beats = frames(host, "wedge", "reversed", "beats", t=0.0)
    row = h // 2
    assert np.ptp(stack[row, :, :3], axis=0).max() < 0.02
    assert np.ptp(wedge[row, :, :3], axis=0).max() > 0.5
    # red is mostly the 600 nm line's fringes, green the 532's: in step at a beat's peak, out of
    # step at its null, so over two fringes at a time (16 px) they swing from together to opposite
    red, green = beats[row, :, 0], beats[row, :, 1]
    step = [np.corrcoef(red[k:k + 16], green[k:k + 16])[0, 1] for k in range(0, w - 16, 8)]
    assert max(step) > 0.7 and min(step) < -0.7


def test_the_rack_grades_and_mirrors_another_apps_picture(ctx):
    """Video effects rack: an NDI source (here a stand-in) on the Source router's input 2 goes
    through the Grade and comes out mirrored left to right: the same both sides of the centre."""
    name = "Video effects rack: another app's picture"
    picture = room(("disc", (40, 30), 20, RED), ("box", (100, 50, 150, 80), GREEN), grey=90)
    with Camera(ctx, name, picture, system="ndi") as cam:
        cam.host.apply_control_message("/lumensynth/source/program", [2])
        cam.run(1.0)
        out, graded = cam.host.read_output("mirror"), cam.host.read_output("grade")
    assert out[..., :3].max() > 0.3
    np.testing.assert_allclose(out, out[:, ::-1], atol=0.03)
    assert np.abs(graded - out).mean() > 0.01            # mirrored: not the graded picture as it was


def test_the_show_name_is_reserved_a_show_section_survives_load_and_resave(ctx, tmp_path):
    """The `show` section is reserved for a Show (docs/media-server.md, ADR 0009): the timeline is
    deferred to a show controller, and nothing else may claim the name. Whatever is there is
    kept as it is."""
    patch = json.loads(json.dumps(TWO_PATTERNS))
    patch["show"] = {"tracks": [{"layer": 1, "clips": [{"from": 0.0, "to": 12.5, "chain": "left"}]}],
                     "cues": [{"at": 4.0, "fire": ["/lumensynth/fringes/take"], "hold": True}]}
    (tmp_path / "in.json").write_text(json.dumps(patch), encoding="utf-8")
    with make_host(ctx) as host:
        host.open_patch(tmp_path / "in.json")
        host.save_patch(tmp_path / "out.json")
    assert json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["show"] == patch["show"]
