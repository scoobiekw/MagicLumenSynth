"""Twirl and RGB shift (scoobiekw/MagicLumenSynth#531), through the headless Host: two Effects for
the performance instrument's FX chain. Twirl turns the picture about a centre, most at the centre
and none at the radius; RGB shift moves each colour channel by its own distance and direction,
and turns the three directions together. Each is compared with a reference in numpy, on the
Markers test picture (tests/lumensynth_modules/markers), read top row first: as the shared
contract (CODING_STANDARDS.md) says, positive angles turn clockwise and +y is down. Their
parameters answer at /lumensynth/<instance>/<parameter>, and at Mix 0 neither is drawn (#541)."""
import math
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

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64                           # the frame, px: landscape, so aspect mistakes show


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def patch(module, **params):
    return {"format": 3,
            "instances": [{"id": "markers1", "module": "markers"},
                          {"id": "fx", "module": module, "params": params},
                          {"id": "out1", "module": "video_out"}],
            "wires": [{"from": ["markers1", "picture"], "to": ["fx", "picture"]},
                      {"from": ["fx", "picture"], "to": ["out1", "picture"]}]}


def make_host(ctx, module, **params):
    h = Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    h.load_patch(patch(module, **params))
    return h


def frame(host, **params):
    """fx's output with `params` sent to it by OSC (glides done), top row first."""
    for k, v in params.items():
        assert host.apply_control_message(f"/lumensynth/fx/{k}", [v])
    host.set_time(host.time + 10)
    host.run_frame()
    return host.read_output("fx")


def bilinear(src, x, y):
    """src (top row first) at pixel positions x, y (arrays; y down), between its texels, clamped at
    its edges: what the shaders read."""
    h, w = src.shape[:2]
    tx, ty = x - 0.5, y - 0.5
    ix, iy = np.floor(tx).astype(int), np.floor(ty).astype(int)
    fx, fy = (tx - ix)[..., None], (ty - iy)[..., None]

    def tap(i, j):
        return src[np.clip(j, 0, h - 1), np.clip(i, 0, w - 1)]
    return (tap(ix, iy) * (1 - fx) + tap(ix + 1, iy) * fx) * (1 - fy) + \
           (tap(ix, iy + 1) * (1 - fx) + tap(ix + 1, iy + 1) * fx) * fy


def pixels():
    y, x = np.mgrid[0:H, 0:W].astype(np.float64) + 0.5
    return x, y


def twirled(src, angle, radius, centre_x, centre_y):
    """The reference Twirl: each output pixel reads the source at its place turned back (anti-
    clockwise on screen) by angle x (1 - r / radius)^2 about the centre, radius in frame heights."""
    x, y = pixels()
    cx, cy = centre_x * W, centre_y * H
    dx, dy = x - cx, y - cy
    r = radius * H
    w = np.maximum(1 - np.hypot(dx, dy) / r, 0) if r > 0 else np.zeros_like(x)
    a = math.radians(angle) * w * w
    c, s = np.cos(a), np.sin(a)
    return bilinear(src, cx + c * dx + s * dy, cy - s * dx + c * dy)


def shifted(src, moves, rotate=0.0):
    """The reference RGB shift: channel k moved by moves[k] = (distance in frame heights, direction
    in degrees, clockwise from right), every direction turned by rotate; alpha the most of the
    three places' alphas."""
    x, y = pixels()
    reads = []
    for distance, direction in moves:
        a = math.radians(direction + rotate)
        reads.append(bilinear(src, x - distance * H * math.cos(a), y - distance * H * math.sin(a)))
    out = np.stack([reads[0][..., 0], reads[1][..., 1], reads[2][..., 2],
                    np.maximum(np.maximum(reads[0][..., 3], reads[1][..., 3]), reads[2][..., 3])], axis=-1)
    return out


def source(host):
    host.run_frame()
    return host.read_output("markers1").astype(np.float64)


# ---------------------------------------------------------------- Twirl

def test_twirl_at_angle_0_passes_the_picture_through(ctx):
    with make_host(ctx, "twirl") as h:
        src = source(h)
        np.testing.assert_allclose(frame(h, angle=0.0), src, atol=1e-6)


@pytest.mark.parametrize("params", [
    {"angle": 180.0, "radius": 0.5, "centre_x": 0.5, "centre_y": 0.5},      # the defaults
    {"angle": -270.0, "radius": 0.8, "centre_x": 0.5, "centre_y": 0.5},
    {"angle": 90.0, "radius": 0.4, "centre_x": 0.3, "centre_y": 0.6},       # off centre
    {"angle": 720.0, "radius": 1.5, "centre_x": 0.0, "centre_y": 0.0},      # about a corner
])
def test_twirl_matches_its_reference(ctx, params):
    with make_host(ctx, "twirl") as h:
        src = source(h)
        out = frame(h, **params)
        np.testing.assert_allclose(out, twirled(src, **params), atol=5e-3)


def test_twirl_turns_clockwise_about_its_centre_and_leaves_the_outside_alone(ctx):
    """The cyan line left of the centre swings up (clockwise) for a positive angle, down for a
    negative one; the corner markers, outside the radius, don't move; the centre stays put."""
    with make_host(ctx, "twirl") as h:
        src = source(h)

        def cyan(out):
            rows = np.nonzero(np.all(np.isclose(out[..., :3], (0, 1, 1), atol=0.1), axis=2))[0]
            return (rows.mean() + 0.5) / H
        for angle, side in ((90.0, -1), (-90.0, 1)):
            out = frame(h, angle=angle, radius=0.45)
            assert np.sign(cyan(out) - 0.5) == side
            corners = [(slice(0, 4), slice(0, 4)), (slice(0, 4), slice(W - 4, W)),
                       (slice(H - 4, H), slice(0, 4)), (slice(H - 4, H), slice(W - 4, W))]
            for rows, cols in corners:
                np.testing.assert_allclose(out[rows, cols], src[rows, cols], atol=1e-6)
            centre = (slice(H // 2 - 1, H // 2 + 1), slice(W // 2 - 1, W // 2 + 1))
            np.testing.assert_allclose(out[centre], src[centre], atol=1e-3)


def test_twirl_keeps_its_circle_round_on_a_landscape_frame(ctx):
    """The radius is in frame heights and the turn is done in pixels: a pixel just outside the
    radius to the right (in x) is untouched, as one just outside it below (in y) is."""
    with make_host(ctx, "twirl") as h:
        src = source(h)
        out = frame(h, angle=360.0, radius=0.25)
        changed = np.any(np.abs(out - src) > 1e-4, axis=2)
        ys, xs = np.nonzero(changed)
        assert changed.any()
        reach_x = np.abs(xs + 0.5 - W / 2).max()
        reach_y = np.abs(ys + 0.5 - H / 2).max()
        assert reach_x <= 0.25 * H + 1 and reach_y <= 0.25 * H + 1
        assert abs(reach_x - reach_y) <= 2


# ---------------------------------------------------------------- RGB shift

def test_rgb_shift_at_distance_0_passes_the_picture_through(ctx):
    with make_host(ctx, "rgb_shift") as h:
        src = source(h)
        np.testing.assert_allclose(frame(h, distance_r=0.0, distance_g=0.0, distance_b=0.0), src, atol=1e-6)


def test_rgb_shift_moves_each_channel_its_own_way(ctx):
    """Red 8 px right, green 8 px down (90: clockwise from right), blue untouched: whole pixels, so
    each channel is the source's channel moved, edges clamped."""
    d = 8 / H
    with make_host(ctx, "rgb_shift") as h:
        src = source(h)
        out = frame(h, distance_r=d, direction_r=0.0, distance_g=d, direction_g=90.0, distance_b=0.0)
        cols = np.clip(np.arange(W) - 8, 0, W - 1)
        rows = np.clip(np.arange(H) - 8, 0, H - 1)
        np.testing.assert_allclose(out[..., 0], src[:, cols, 0], atol=1e-6)
        np.testing.assert_allclose(out[..., 1], src[rows, :, 1], atol=1e-6)
        np.testing.assert_allclose(out[..., 2], src[..., 2], atol=1e-6)
        np.testing.assert_allclose(out[..., 3], 1.0, atol=1e-6)     # opaque stays opaque


def test_rgb_shift_rotate_turns_the_three_directions_together(ctx):
    with make_host(ctx, "rgb_shift") as h:
        moved = frame(h, distance_r=0.1, direction_r=90.0, distance_g=0.05, direction_g=-30.0,
                      distance_b=0.07, direction_b=150.0, rotate=0.0)
        turned = frame(h, direction_r=0.0, direction_g=-120.0, direction_b=60.0, rotate=90.0)
        np.testing.assert_allclose(turned, moved, atol=1e-4)


@pytest.mark.parametrize("params", [
    {},                                                                     # the defaults
    {"distance_r": 0.03, "direction_r": 45.0, "distance_g": 0.0, "distance_b": 0.11,
     "direction_b": -170.0, "rotate": 33.0},
    {"distance_r": 0.25, "direction_r": 180.0, "distance_g": 0.2, "direction_g": -90.0,
     "distance_b": 0.013, "direction_b": 10.0, "rotate": -300.0},
])
def test_rgb_shift_matches_its_reference(ctx, params):
    defaults = {"distance_r": 0.01, "direction_r": 0.0, "distance_g": 0.01, "direction_g": 120.0,
                "distance_b": 0.01, "direction_b": -120.0, "rotate": 0.0}
    p = dict(defaults, **params)
    with make_host(ctx, "rgb_shift") as h:
        src = source(h)
        out = frame(h, **params)
        expected = shifted(src, [(p["distance_r"], p["direction_r"]), (p["distance_g"], p["direction_g"]),
                                 (p["distance_b"], p["direction_b"])], p["rotate"])
        np.testing.assert_allclose(out, expected, atol=5e-3)


# ---------------------------------------------------------------- both

@pytest.mark.parametrize("module", ["twirl", "rgb_shift"])
def test_at_mix_0_it_isnt_drawn_and_passes_its_input_on(ctx, module):
    """#541: an Effect at Mix 0 does no work; what reads it reads its input."""
    with make_host(ctx, module, mix=0.0) as h:
        for t in (0.1, 0.2):
            h.set_time(t)
            h.run_frame()
        before = h.status()["runs"].get("fx", 0)
        h.set_time(0.3)
        h.run_frame()
        assert h.status()["runs"].get("fx", 0) == before
        np.testing.assert_array_equal(h.read_output("out1"), h.read_output("markers1"))
        h.apply_control_message("/lumensynth/fx/mix", [1.0])
        h.set_time(10.0)
        h.run_frame()
        assert h.status()["runs"].get("fx", 0) > before
        assert np.abs(h.read_output("out1") - h.read_output("markers1")).max() > 0.1
