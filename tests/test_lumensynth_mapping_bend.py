"""Bend (#307): a surface's mesh set for a curved screen from four edge bows (left, right, top,
bottom; a share of its corner pin, outward positive). Each edge is a parabola, (u, −top·4u(1 − u))
for the top, and the middle a Coons patch through the four, so with the corners fixed a point
(u, v) of the grid lands at
    x = u − (1 − u)·left·4v(1 − v) + u·right·4v(1 − v),  y = v − (1 − v)·top·4u(1 − u) + v·bottom·4u(1 − u)
Through the headless Host seam, with the Mapping tests' Markers picture and helpers."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_mapping import make_host  # noqa: E402
from test_lumensynth_mapping import mapped  # noqa: E402
from test_lumensynth_mapping import where  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def bend(host, bows, **more):
    host.apply_edits([{"op": "map_mesh", "id": "map1", "surface": "surface1", "bend": bows, **more}])


def mesh(host):
    m = host.mapping("map1")["mapping"]["surfaces"][0]["mesh"]
    return m, np.asarray(m["points"]).reshape(m["rows"] + 1, m["cols"] + 1, 2)


def test_no_bow_is_the_regular_grid_and_a_new_mesh_is_eight_by_eight_smooth(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        bend(host, [0, 0, 0, 0])
        m, g = mesh(host)
        assert (m["rows"], m["cols"], m["smooth"]) == (8, 8, True)
        u, v = np.meshgrid(np.linspace(0, 1, 9), np.linspace(0, 1, 9))
        assert np.allclose(g, np.stack([u, v], -1))


def test_a_top_bow_lifts_the_top_edge_as_a_parabola_and_leaves_the_corners(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        bend(host, [0, 0, 0.1, 0])
        _, g = mesh(host)
        assert g[0, 4] == pytest.approx([0.5, -0.1])            # the middle: the bow
        assert g[0, 2] == pytest.approx([0.25, -0.075])         # a quarter along: 0.1 · 4 · ¼ · ¾
        assert g[0, 0] == pytest.approx([0, 0]) and g[0, 8] == pytest.approx([1, 0])
        assert g[8, 4] == pytest.approx([0.5, 1])               # the bottom stays straight


def test_top_and_bottom_bowed_alike_leave_the_centre_and_move_the_edge_middles(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        bend(host, [0, 0, 0.1, 0.1])
        _, g = mesh(host)
        assert g[4, 4] == pytest.approx([0.5, 0.5])
        assert g[0, 4] == pytest.approx([0.5, -0.1]) and g[8, 4] == pytest.approx([0.5, 1.1])


def test_an_inward_top_bow_curves_the_picture_s_top_edge(ctx):
    # top −0.2: the top edge's middle comes down to y 0.2, and the centre to 0.5 + 0.5 · 0.2 = 0.6
    with make_host(ctx) as host:
        host.load_patch(mapped(width=256, height=256))
        bend(host, [0, 0, -0.2, 0])
        host.run_frame()
        f = host.sent_frame("map1")
        alpha = f[..., 3]
        assert alpha[int(0.1 * 256), 128] == 0 and alpha[int(0.3 * 256), 128] == 255     # above the arc: nothing
        assert alpha[int(0.1 * 256), int(0.04 * 256)] == 255                               # near a corner: picture
        assert where(f, "magenta") == pytest.approx((0.5, 0.6), abs=0.01)


def test_bend_keeps_rows_and_cols_is_one_undo_step_and_osc_bends(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        host.apply_edits([{"op": "map_mesh", "id": "map1", "surface": "surface1", "rows": 3, "cols": 5}])
        bend(host, [0.1, 0, 0, 0])
        m, g = mesh(host)
        assert (m["rows"], m["cols"]) == (3, 5)
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert np.allclose(mesh(host)[1][..., 0], np.linspace(0, 1, 6))         # back to the grid
        assert host.apply_control_message("/lumensynth/map1/surface/surface1/bend", [0, 0, 0.1, 0])
        assert mesh(host)[1][0, 0] == pytest.approx([0, 0]) and mesh(host)[1][0, 2][1] < 0
        assert not host.apply_control_message("/lumensynth/map1/surface/surface1/bend", [0, 0])
        with pytest.raises(ManifestError):
            bend(host, [0, 0, 0.6, 0])


def test_a_bend_makes_a_flat_mesh_smooth_unless_told_otherwise(ctx):
    with make_host(ctx) as host:
        host.load_patch(mapped())
        host.apply_edits([{"op": "map_mesh", "id": "map1", "surface": "surface1"}])      # 2 x 2, flat
        bend(host, [0, 0, 0.1, 0])
        assert mesh(host)[0]["smooth"] is True
        bend(host, [0, 0, 0.1, 0], smooth=False)
        assert mesh(host)[0]["smooth"] is False
