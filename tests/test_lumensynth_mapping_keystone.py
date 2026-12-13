"""The keystone (#305): moving a corner of a Mapping's keystone frame (at first the output's
corners) moves every surface's corner pin and every mask point by the homography from the frame
as it was to the frame as it is: a perspective correction of the whole output, applied to the
data. Through the headless Host seam, with the Mapping tests' Markers picture and helpers.

Worked example: the frame's top corners moved in to (0.25, 0) and (0.75, 0) make the output a
symmetric trapezoid (top 0.25..0.75, bottom 0..1). That perspective takes the square's centre,
where its diagonals cross, to where the trapezoid's cross: (0.5, 1/3)."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_mapping import make_host, mapped, surfaces, where  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()

TRAPEZOID = [[1, 0.25, 0], [2, 0.75, 0]]       # the frame's top corners, moved in


def keystone(host, points, mid="map1"):
    host.apply_edits([{"op": "map_keystone", "id": mid, "points": points}])


def pins(host, mid="map1"):
    return [s["to"] for s in host.mapping(mid)["mapping"]["surfaces"]]


def test_the_worked_trapezoid_moves_the_pin_and_the_centre_to_the_hand_computed_points(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped(width=256, height=256))
        keystone(host, TRAPEZOID)
        assert np.allclose(pins(host)[0], [[0.25, 0], [0.75, 0], [1, 1], [0, 1]], atol=1e-9)
        assert host.mapping("map1")["keystone"] == [[0.25, 0], [0.75, 0], [1, 1], [0, 1]]
        host.run_frame()
        assert where(host.sent_frame("map1"), "magenta") == pytest.approx((0.5, 1 / 3), abs=0.01)


def test_every_surface_and_mask_point_moves_by_the_one_perspective(ctx):
    left = {"to": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}
    right = {"to": [[0.5, 0], [1, 0], [1, 1], [0.5, 1]]}
    m = surfaces(left, right)
    m["masks"] = [{"id": "mask1", "points": [[0.5, 0.5], [1, 0], [1, 1]]}]
    with make_host(ctx) as host:
        host.load_patch(mapped(m))
        keystone(host, TRAPEZOID)
        got = host.mapping("map1")["mapping"]
        # the shared edge x = 0.5 stays the trapezoid's middle line; the centre goes to (0.5, 1/3)
        assert np.allclose(got["surfaces"][0]["to"], [[0.25, 0], [0.5, 0], [0.5, 1], [0, 1]], atol=1e-9)
        assert np.allclose(got["surfaces"][1]["to"], [[0.5, 0], [0.75, 0], [1, 1], [0.5, 1]], atol=1e-9)
        assert np.allclose(got["masks"][0]["points"], [[0.5, 1 / 3], [0.75, 0], [1, 1]], atol=1e-9)


def test_a_mesh_rides_with_its_pin_and_two_keystones_equal_one(ctx):
    meshed = {"mesh": {"rows": 2, "cols": 2, "smooth": False,
                       "points": [[0, 0], [0.5, 0], [1, 0], [0, 0.5], [0.6, 0.4], [1, 0.5], [0, 1], [0.5, 1], [1, 1]]}}
    with make_host(ctx) as host:
        host.load_patch(mapped(surfaces(meshed)))
        before = host.mapping("map1")["mapping"]["surfaces"][0]["mesh"]["points"]
        keystone(host, [[1, 0.1, 0.05]])
        keystone(host, [[3, 0.9, 0.95]])
        stepped = host.mapping("map1")["mapping"]["surfaces"][0]
        assert stepped["mesh"]["points"] == before          # kept in the pin's own unit square
        host.load_patch(mapped(surfaces(meshed)))
        keystone(host, [[1, 0.1, 0.05], [3, 0.9, 0.95]])
        assert np.allclose(stepped["to"], pins(host)[0], atol=1e-9)


def test_a_keystone_drag_is_one_undo_step_and_undo_starts_the_frame_again(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        start = pins(host)[0]
        host.apply_edits([{"op": "map_gesture", "id": "map1", "gesture": "start"}])
        for x in (0.05, 0.1, 0.15):
            keystone(host, [[1, x, x]])
        host.apply_edits([{"op": "map_gesture", "id": "map1", "gesture": "end"}])
        assert pins(host)[0][0] == pytest.approx([0.15, 0.15])
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert pins(host)[0] == start
        assert host.mapping("map1")["keystone"] == [[0, 0], [1, 0], [1, 1], [0, 1]]


def test_a_reset_moves_nothing_and_a_bent_frame_is_refused(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        keystone(host, TRAPEZOID)
        pinned = pins(host)
        host.apply_edits([{"op": "map_keystone", "id": "map1", "reset": True}])
        assert pins(host) == pinned and host.mapping("map1")["keystone"] == [[0, 0], [1, 0], [1, 1], [0, 1]]
        with pytest.raises(ManifestError):          # three corners on a line
            keystone(host, [[2, 0.5, 0.5]])
        assert pins(host) == pinned and host.mapping("map1")["keystone"] == [[0, 0], [1, 0], [1, 1], [0, 1]]


def test_osc_moves_the_keystone_with_feedback(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        assert host.apply_control_message("/lumensynth/map1/keystone/1", [0.25, 0])
        assert host.apply_control_message("/lumensynth/map1/keystone/2", [0.75, 0])
        assert np.allclose(pins(host)[0], [[0.25, 0], [0.75, 0], [1, 1], [0, 1]], atol=1e-9)
        controls = dict(host.controls())
        assert controls["/lumensynth/map1/keystone/2"] == [0.75, 0]
        assert host.apply_control_message("/lumensynth/map1/keystone/reset", [])
        assert dict(host.controls())["/lumensynth/map1/keystone/2"] == [1, 0]
        assert not host.apply_control_message("/lumensynth/map1/keystone/5", [0, 0])


def test_mask_handles_go_through_the_perspective_and_a_replaced_mapping_restarts_the_frame(ctx):
    m = surfaces({})
    m["masks"] = [{"id": "mask1", "points": [[0.5, 0.5], [1, 0], [1, 1]],
                   "handles": [[[0.5, 0.5], [0.5, 0.5]], None, None]}]
    with make_host(ctx) as host:
        host.load_patch(mapped(m))
        keystone(host, TRAPEZOID)
        got = host.mapping("map1")["mapping"]["masks"][0]["handles"][0]
        assert np.allclose(got, [[0.5, 1 / 3], [0.5, 1 / 3]], atol=1e-9)    # the centre's place
        host.apply_edits([{"op": "map", "id": "map1", "mapping": surfaces({})}])
        assert host.mapping("map1")["keystone"] == [[0, 0], [1, 0], [1, 1], [0, 1]]
