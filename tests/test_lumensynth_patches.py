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
