"""Patches (#53) through the headless Host seam: save and load, seeds, the starter patch, and
MagicLumenSynth's own settings folder. A patch is checked by the frames it gives and by the
file it writes. The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux
(Mesa llvmpipe) and macOS."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host, ManifestError  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, size=(W, H)):
    return Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])


def frames(host, *instance_ids, t=0.0):
    host.set_time(t)
    host.run_frame()
    return [host.read_output(i) for i in instance_ids]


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
        np.testing.assert_array_equal(g, w)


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
    np.testing.assert_array_equal(got, want)


SPECKLES = {"format": 1, "instances": [{"id": "one", "module": "speckle", "seed": 7},
                                        {"id": "two", "module": "speckle", "seed": 7},
                                        {"id": "lines", "module": "pattern"}], "wires": []}


def test_instances_with_the_same_seed_draw_the_same_and_a_reroll_changes_only_that_instance(ctx):
    with make_host(ctx) as host:
        host.load_patch(SPECKLES)
        one, two, lines = frames(host, "one", "two", "lines")
        np.testing.assert_array_equal(one, two)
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
        np.testing.assert_array_equal(frames(host, "two")[0], want)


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


def test_a_saved_patch_pins_module_versions_and_holds_the_canvas_names_and_seeds(ctx):
    with make_host(ctx, size=(320, 180)) as host:
        host.load_patch(TWO_PATTERNS)
        saved = host.patch()
    assert saved["format"] == 1
    assert saved["canvas"] == [320, 180]
    for inst in saved["instances"]:
        assert inst["version"] == {"interference": "0.1.0", "pattern": "0.1.0"}[inst["module"]]
        assert inst["name"] and isinstance(inst["seed"], int)
    right = next(i for i in saved["instances"] if i["id"] == "right")
    assert right["glide"] == {"angle": 0.0}


def newer_format():
    return {**TWO_PATTERNS, "format": 2}


def newer_module():
    patch = json.loads(json.dumps(TWO_PATTERNS))
    patch["instances"][1]["version"] = "0.2.0"
    return patch


@pytest.mark.parametrize("patch, says", [(newer_format, "format 2"), (newer_module, "pattern 0.2.0")])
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


# --- The starter patch

def test_a_new_patch_is_two_patterns_into_interferences_beams(ctx):
    with make_host(ctx) as host:
        host.new_patch()
        patch = host.patch()
    modules = {i["id"]: i["module"] for i in patch["instances"]}
    beams = {w["to"][1]: modules[w["from"][0]] for w in patch["wires"] if modules[w["to"][0]] == "interference"}
    assert sorted(modules.values()) == ["interference", "pattern", "pattern"]
    assert beams == {"beam_a": "pattern", "beam_b": "pattern"}
    assert patch["canvas"] == [W, H]                  # the host's canvas, not the starter's own


def test_a_new_patch_renders_fringes(ctx):
    with make_host(ctx, size=(192, 108)) as host:
        host.new_patch()
        fringes = next(i["id"] for i in host.patch()["instances"] if i["module"] == "interference")
        picture = frames(host, fringes)[0]
    lum = picture[..., :3] @ np.array([0.2126, 0.7152, 0.0722])
    row = lum[54]
    bright, dark = row > 0.8 * row.max(), row < 0.2 * row.max()
    assert bright.any() and dark.any()
    crossings = np.count_nonzero(np.diff(bright.astype(int)) == 1)
    assert 2 <= crossings <= 20                        # light and dark bands, each many pixels wide
    assert bright.sum() > 10 and dark.sum() > 10


def test_a_patch_opens_at_its_own_canvas_size(ctx):
    patch = {**TWO_PATTERNS, "canvas": [64, 48]}
    with make_host(ctx, size=(W, H)) as host:
        host.load_patch(patch)
        assert frames(host, "fringes")[0].shape == (48, 64, 4)
