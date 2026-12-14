"""The Feedback's Log-polar space (scoobiekw/MagicLumenSynth#295) through the headless Host: each
repeat reads its picture through log-polar coordinates about the pivot, where zoom and rotate are
slides, folded every Scale times of radius (Droste), so the picture repeats once per ring, in
nested rings (Spiral 0) or a spiral that steps Spiral rings each time round.

The ring it shows unfolded runs from half the canvas's short side in to 1 / Scale of that. The rig
and pictures are test_lumensynth_feedback_effect.py's (96 x 64 px, the pivot at (48, 32)). They
skip without an OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_feedback_effect import BLACK  # noqa: E402
from test_lumensynth_feedback_effect import WHITE  # noqa: E402
from test_lumensynth_feedback_effect import H  # noqa: E402
from test_lumensynth_feedback_effect import Rig  # noqa: E402
from test_lumensynth_feedback_effect import W  # noqa: E402
from test_lumensynth_feedback_effect import flat  # noqa: E402
from test_lumensynth_feedback_effect import lum  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def ring(inner, outer):
    """A white ring about the canvas's centre, `inner` .. `outer` px, over black."""
    f = flat(BLACK)
    y, x = np.mgrid[0:H, 0:W]
    r = np.hypot(x + 0.5 - W / 2, y + 0.5 - H / 2)
    f[(r >= inner) & (r < outer)] = (*WHITE, 255)
    return f


def at(picture, dx, dy=0.0):
    """The luminance `dx` px right of the pivot (and `dy` up)."""
    return lum(picture[int(H / 2 - dy - 0.5), int(W / 2 + dx)])


LOG = {"space": "log_polar", "scale": 4, "repeat": "copies", "copies": 1, "decay": 0, "combine": "max"}


def test_its_controls_and_what_each_space_shows():
    m = load_manifest(MODULES_DIR / "feedback")
    space, scale, spiral = (m.parameter(k) for k in ("space", "scale", "spiral"))
    assert (space.type, space.choices, space.default) == ("choice", ("plane", "log_polar"), "plane")
    assert (tuple(scale.range), scale.default, scale.curve) == ((2, 16), 4, "log")
    assert (tuple(spiral.range), spiral.default, spiral.whole) == ((-3, 3), 1, True)
    assert {m.parameter(k).shown_by for k in ("offset_x", "offset_y", "edge")} == {("space", ("plane",))}
    assert {p.shown_by for p in (scale, spiral)} == {("space", ("log_polar",))}


@pytest.mark.parametrize("repeat", ["copies", "trails"])
def test_with_spiral_0_the_picture_repeats_in_nested_rings_scale_times_smaller(ctx, repeat):
    with Rig(ctx, **{**LOG, "repeat": repeat, "decay": 0 if repeat == "copies" else 0.5}, spiral=0) as r:
        for _ in range(3):
            r.frame(ring(16, 24))                                       # in the unfolded ring (8 .. 32 px)
        picture = r.picture()
        for dx, dy in ((5, 0), (-5, 0), (0, 5), (0, -5)):              # a quarter its size: 4 .. 6 px
            assert at(picture, dx, dy) > 0.5, (dx, dy)
        for dx in (10, -10, 1.5):                                       # between the rings
            assert at(picture, dx) < 0.05, dx


@pytest.mark.parametrize("repeat, frames", [("copies", 2), ("trails", 120)])
def test_with_spiral_1_once_round_steps_one_ring(ctx, repeat, frames):
    with Rig(ctx, **{**LOG, "repeat": repeat, "decay": 0 if repeat == "copies" else 0.5}, spiral=1) as r:
        for _ in range(frames):                                         # Trails: two seconds, and it holds
            r.frame(ring(16, 24))
        picture = r.picture()
        assert at(picture, 5) > 0.5 and at(picture, -5) < 0.05          # half way round: half a ring on
        assert at(picture, -10) > 0.5 and at(picture, 10) < 0.05


def test_spiral_minus_1_turns_the_other_way(ctx):
    with Rig(ctx, **LOG, spiral=-1) as r:
        r.frame(ring(16, 24))
        r.frame()
        picture = r.picture()
        assert at(picture, -5) < 0.05 and at(picture, -10) > 0.5       # half a turn either way: alike
        assert at(picture, 0, 5) < 0.05 or at(picture, 0, -5) < 0.05    # a quarter turn: not a ring


def test_zoom_and_rotate_slide_round_the_rings_with_nothing_from_the_edges(ctx):
    f = flat(BLACK)
    f[:, :3] = (*WHITE, 255)                                            # a bright left edge only
    f[:, -3:] = (*WHITE, 255)
    with Rig(ctx, space="log_polar", decay=0.2, zoom=0.5, rotate=90, combine="max") as log, \
            Rig(ctx, decay=0.2, zoom=0.5, combine="max") as plane:
        for _ in range(60):
            log.frame(f)
            plane.frame(f)
        assert at(plane.loop(), 30) > 0.5                               # Plane pulls the clamped edge in
        assert at(log.loop(), 30) < 0.05                                # Log-polar doesn't


@pytest.mark.parametrize("edge", ["wrap", "mirror"])
def test_the_hidden_edge_mode_changes_nothing_in_log_polar(ctx, edge):
    with Rig(ctx, **LOG, spiral=1, pivot_x=0.4, edge="clamp") as clamp, \
            Rig(ctx, **LOG, spiral=1, pivot_x=0.4, edge=edge) as hidden:
        for _ in range(2):
            clamp.frame(ring(16, 24))
            hidden.frame(ring(16, 24))
        assert np.array_equal(clamp.picture(), hidden.picture())


def test_a_field_into_zoom_still_bends_it_per_pixel(ctx):
    # the swatch is white in the canvas's left half (luminance 1) and transparent in its right (0)
    swatch = {"id": "field1", "module": "swatch", "params": {"r": 1, "g": 1, "b": 1, "split": True}}
    wire = {"from": ["field1", "picture"], "to": ["fb1", "zoom"]}
    with Rig(ctx, extra=[swatch], wires=[wire], depth={"zoom": 1}, **LOG, spiral=0) as r:
        r.frame(ring(16, 24))
        r.frame()
        picture = r.picture()
        assert at(picture, 5) > 0.5                                     # zoom 1 on the right: the ring 4 x smaller
        assert at(picture, -5) < 0.05 and at(picture, -10) > 0.5        # zoom 2 on the left: 2 x smaller


def test_its_parameters_survive_osc_a_save_and_presets(ctx, tmp_path):
    set_ = {"space": "log_polar", "scale": 8.0, "spiral": -2.0}
    with Rig(ctx, folder=tmp_path) as r:
        def now():
            v = r.host.graph.instances["fb1"].values.now()
            return {k: v[k] for k in set_}
        r.set(**set_)
        r.frame(dt=10)
        assert now() == set_
        saved = r.host.patch()
        r.host.save_preset("fb1", "mine")
        r.set(space="plane", scale=4, spiral=1)
        r.host.recall_preset("fb1", "mine")
        r.frame(dt=10)
        assert now() == set_
        r.host.load_patch(saved)
        assert now() == set_
