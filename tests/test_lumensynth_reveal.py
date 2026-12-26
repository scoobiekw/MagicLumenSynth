"""Reveal, on the Mixer (0.4.0) and the Compositor: Side B arrives in Side A brightest first, over
the whole crossfade, and a layer over those beneath by its opacity, through the headless Host. The reference is masks.reveal_np on the two sides' pictures
as their wires carry them (read_output). Side B is the test card (ramps, checks, a white disc)."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import blends  # noqa: E402
from lumensynth import masks  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
TOL = 4e-3
FADES = [0.0, 0.1, 0.25, 0.4, 0.5, 0.6, 0.75, 0.9, 1.0]
CARD = {"id": "b", "module": "testcard"}


def flat(id_, level, coverage=1.0):
    return {"id": id_, "module": "flat", "params": {"level": level, "coverage": coverage}}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((64, 36), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        yield h


def fader(x):
    """The crossfade that puts the fade at x, between the Mixer's landing zones (its first and last 0.05)."""
    return x if x in (0.0, 1.0) else 0.05 + 0.9 * x


def run(host, b, fade, a=None, curve="full_middle"):
    """(Side A's picture, Side B's, the Mixer's) at `fade`."""
    a = a or flat("a", 0.2)
    host.load_patch({"format": 3, "instances": [a, b, {"id": "mix", "module": "mixer", "params": {
        "mode": "reveal", "crossfade": fader(fade), "curve": curve}}],
        "wires": [{"from": [side, "picture"], "to": ["mix", side]} for side in "ab"]})
    host.watch(["a", "b"])
    host.run_frame()
    return tuple(np.array(host.read_output(i), dtype=np.float64) for i in ("a", "b", "mix"))


def test_reveal_is_the_last_mode_of_both(host):
    host.load_patch({"format": 3, "instances": [{"id": "mix", "module": "mixer"}, {"id": "comp", "module": "compositor"}],
                     "wires": []})
    for address in ("/lumensynth/mix/mode", "/lumensynth/comp/mode1"):
        assert list(host.resolve(address)[1].choices) == blends.SHARED
    assert blends.SHARED[20] == blends.SHARED[-1] == masks.REVEAL      # LumenReveal.glsl's LUMEN_REVEAL


@pytest.mark.parametrize("fade", FADES)
def test_it_matches_its_reference(host, fade):
    a, b, got = run(host, CARD, fade)
    np.testing.assert_allclose(got, masks.reveal_np(a, b, fade), atol=TOL)


def test_the_ends_are_a_alone_and_b_alone(host):
    a, _, got = run(host, CARD, 0.0)
    np.testing.assert_array_equal(got, a)
    _, b, got = run(host, CARD, 1.0)
    np.testing.assert_array_equal(got, b)


def shares(b):
    return [masks.reveal_share(b, x) for x in np.linspace(0, 1, 11)]


def grey(levels):
    """An opaque picture of these encoded brightnesses."""
    levels = np.asarray(levels, dtype=np.float64) ** 2.2
    return np.stack([levels, levels, levels, np.ones_like(levels)], axis=-1)


ramp = np.tile(np.linspace(0, 1, 64), (36, 1))
PICTURES = {"ramp": grey(ramp), "bright": grey(0.75 + 0.25 * ramp), "dark": grey(0.3 * ramp ** 2),
            "half_black": grey(np.clip(2 * ramp - 1, 0, 1)), "flat": grey(np.full((36, 64), 0.5))}


@pytest.mark.parametrize("name", PICTURES)
def test_the_whole_fader_does_something_whatever_the_brightness_of_b(name):
    """No dead stretch, which Mask has where Side B is opaque: each tenth of the fader brings in
    more of B, and by the middle about half of it is there."""
    covered = [s.mean() for s in shares(PICTURES[name])]
    assert covered[0] == 0 and covered[-1] == 1
    assert min(np.diff(covered)) > 0.01, np.round(covered, 2)
    assert 0.25 < covered[5] < 0.75, np.round(covered, 2)


def test_brighter_parts_of_b_never_arrive_after_darker_ones():
    for share in shares(PICTURES["ramp"]):
        assert (np.diff(share[0]) >= -1e-9).all()


def test_a_flat_side_b_dissolves(host):
    a, b, got = run(host, flat("b", 0.7), 0.3)
    np.testing.assert_allclose(got, a * 0.7 + b * 0.3, atol=TOL)


def test_opaque_sides_stay_opaque(host):
    for fade in FADES:
        np.testing.assert_allclose(run(host, CARD, fade)[2][..., 3], 1.0, atol=TOL)


@pytest.mark.parametrize("curve, at", [("s_curve", 0.15625), ("ease_center", 0.32635), ("linear", 0.25), ("equal_power", 0.25)])
def test_the_curves_ease_its_position_as_the_masks(host, curve, at):
    a, b, got = run(host, CARD, 0.25, curve=curve)
    np.testing.assert_allclose(got, masks.reveal_np(a, b, at), atol=TOL)


def test_an_unplugged_side_b_fades_a_out(host):
    a = flat("a", 0.8)
    host.load_patch({"format": 3, "instances": [a, {"id": "mix", "module": "mixer", "params": {"mode": "reveal", "crossfade": 0.5}}],
                     "wires": [{"from": ["a", "picture"], "to": ["mix", "a"]}]})
    host.run_frame()
    np.testing.assert_allclose(host.read_output("mix"), [[[0.4, 0.4, 0.4, 0.5]] * 64] * 36, atol=TOL)


def composited(host, layers, order=None):
    """A Compositor's picture of `layers` [(instance, mode, opacity)], bottom first, and each layer's own."""
    comp = {"id": "comp", "module": "compositor", **({"order": order} if order else {}), "params": {
        k: v for n, (_, mode, opacity) in enumerate(layers, 1) for k, v in ((f"mode{n}", mode), (f"opacity{n}", opacity))}}
    host.load_patch({"format": 3, "instances": [*(i for i, _, _ in layers), comp],
                     "wires": [{"from": [i["id"], "picture"], "to": ["comp", f"layer{n}"]} for n, (i, _, _) in enumerate(layers, 1)]})
    host.watch([i["id"] for i, _, _ in layers])
    host.run_frame()
    return [np.array(host.read_output(i), dtype=np.float64) for i in ("comp", *(i["id"] for i, _, _ in layers))]


@pytest.mark.parametrize("opacity", FADES)
def test_a_layer_arrives_over_the_one_beneath_by_its_opacity(host, opacity):
    got, a, b = composited(host, [(flat("a", 0.2), "alpha", 1.0), (CARD, "reveal", opacity)])
    np.testing.assert_allclose(got, masks.reveal_np(a, b, opacity), atol=TOL)


def test_each_layer_is_measured_by_itself_and_in_z_order(host):
    """Two Reveal layers, wired top first, over a flat one: each arrives by its own brightness."""
    top, middle, bottom = (flat("t", 0.9), "reveal", 0.3), (CARD, "reveal", 0.6), (flat("a", 0.1), "alpha", 1.0)
    got, t, m, b = composited(host, [top, middle, bottom], order=["layer3", "layer2", "layer1"])
    want = masks.reveal_np(masks.reveal_np(b, m, 0.6), t, 0.3)
    np.testing.assert_allclose(got, want, atol=TOL)


def test_the_compositor_reads_no_more_textures_than_a_mac_allows(host):
    """macOS gives a fragment shader 16 samplers and no more, and the layers take them all."""
    host.load_patch({"format": 3, "instances": [{"id": "comp", "module": "compositor"}], "wires": []})
    program = host.graph.instances["comp"].program
    assert sum(getattr(program[name], "gl_type", None) == 0x8B5E for name in program) == 16      # GL_SAMPLER_2D
