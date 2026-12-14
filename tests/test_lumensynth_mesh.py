"""Mesh warp and corner snapping (MagicLumenSynth#69, part of the Mapping spec #64) through the
headless Host seam: a surface's mesh of rows x cols points inside its corner pin, kept in the
pin's own unit square, drawn flat (each cell a perspective quad) or smooth (bicubic through the
points); resizing that keeps the shape; mesh points over the live-edit path and OSC; and snapping
and welding corners of neighbouring surfaces.

Pictures come from the test-only Markers module (tests/lumensynth_modules/markers): coloured
squares at the corners, a magenta one at the centre and a cyan vertical line at x = 0.25 from
y = 0.25 to 0.75. Expected places are worked by hand below, not from the module's own maths."""
import time

import numpy as np
import pytest

from gl_context import standalone_context
from lumensynth import mapping
from lumensynth import mesh
from lumensynth.window import SOFTWARE_RENDERER
from test_lumensynth_mapping import extent
from test_lumensynth_mapping import make_host
from test_lumensynth_mapping import mapped
from test_lumensynth_mapping import surfaces
from test_lumensynth_mapping import where

S = 256                                     # these tests' output, px: a pixel is 1/256
PX = 1 / S
PIN_LEFT = [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]
PIN_RIGHT = [[0.5, 0], [1, 0], [1, 1], [0.5, 1]]
TRAPEZOID = [[0.25, 0.1], [0.75, 0.1], [1, 0.9], [0, 0.9]]


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def host_with(ctx, *pins, size=S, **params):
    """A Host at size x size, loaded with Markers into map1 and one surface per pin."""
    host = make_host(ctx, size=(size, size))
    host.load_patch(mapped(surfaces(*({"to": p} for p in pins)) if pins else None, **params))
    return host


def frame(host):
    host.run_frame()
    return host.sent_frame("map1")


def mesh_edit(**fields):
    return {"op": "map_mesh", "id": "map1", "surface": fields.pop("surface", "surface1"), **fields}


def move(points, surface="surface1"):
    """map_points on the mesh: [[row, col, x, y]], x and y on the output."""
    return {"op": "map_points", "id": "map1", "surface": surface, "which": "mesh", "points": points}


def stored(host, surface=0):
    return host.mapping("map1")["mapping"]["surfaces"][surface]


def cyan_x(f, y):
    """The cyan line's centre (frame-relative x) on the row at frame-relative y."""
    row = f[int(y * f.shape[0]), :, :3].astype(int)
    xs = np.nonzero((row[:, 0] < 60) & (row[:, 1] > 200) & (row[:, 2] > 200))[0]
    assert xs.size, f"no cyan on the row at y = {y}"
    return (xs.mean() + 0.5) / f.shape[1]


# --- The mesh is kept inside the corner pin

def test_a_new_mesh_is_the_regular_grid_and_draws_as_the_bare_corner_pin(ctx):
    host = host_with(ctx, TRAPEZOID)
    with host:
        bare = frame(host)
        for smooth in (False, True):
            host.apply_edits([mesh_edit(rows=3, cols=4, smooth=smooth)])
            mesh = stored(host)["mesh"]
            assert (mesh["rows"], mesh["cols"], mesh["smooth"]) == (3, 4, smooth)
            assert mesh["points"] == [[c / 4, r / 3] for r in range(4) for c in range(5)]    # row-major
            meshed = frame(host)
            differs = np.abs(meshed.astype(int) - bare.astype(int)).max(axis=-1) > 2
            assert differs.mean() < 0.002, f"smooth={smooth}: {differs.sum()} px differ"     # an edge px or so
            assert where(meshed, "magenta") == pytest.approx(where(bare, "magenta"), abs=PX / 2)


def test_moving_an_interior_point_moves_the_marker_under_it_and_a_corner_carries_the_mesh(ctx):
    # An 8 x 8 mesh's top-left cell is the red corner square (1/8 across): point (1, 1) is its
    # inner corner, at (0.125, 0.125) in the pin's unit square, (0.0625, 0.125) on the output.
    host = host_with(ctx, PIN_LEFT)
    with host:
        host.apply_edits([mesh_edit(rows=8, cols=8)])
        host.apply_edits([move([[1, 1, 0.075, 0.17]])])
        assert stored(host)["mesh"]["points"][10] == pytest.approx([0.15, 0.17])     # in the pin's unit square
        assert extent(frame(host), "red") == pytest.approx((0, 0, 0.075, 0.17), abs=PX)
        # the pin onto the right half: the warp goes with it, 0.5 further right
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "which": "to",
                           "points": [[n + 1, x, y] for n, (x, y) in enumerate(PIN_RIGHT)]}])
        assert stored(host)["mesh"]["points"][10] == pytest.approx([0.15, 0.17])
        assert extent(frame(host), "red") == pytest.approx((0.5, 0, 0.575, 0.17), abs=PX)


def test_a_mesh_corner_is_the_pin_corner(ctx):
    host = host_with(ctx, PIN_LEFT)
    with host:
        host.apply_edits([mesh_edit(rows=2, cols=2), move([[1, 1, 0.3, 0.6]])])
        host.apply_edits([move([[0, 2, 0.75, 0]])])         # the top-right mesh point: the pin's corner 2
        s = stored(host)
        assert s["to"][1] == [0.75, 0]
        assert s["mesh"]["points"][2] == [1, 0] and s["mesh"]["points"][4] == pytest.approx([0.6, 0.6])


# A grid that keeps the current one's lines (doubled, halved back) keeps even a strong bend (the
# centre pulled a fifth of the pin down); a smooth mesh keeps a fine warp through any size. (A
# flat mesh folds at its points, and a grid with no line through a fold can't hold it.)
@pytest.mark.parametrize("smooth, to, sizes", [
    (False, [0.55, 0.55], ((4, 4), (8, 8), (4, 8), (2, 2))),
    (True, [0.55, 0.55], ((4, 4), (8, 8), (4, 8), (2, 2))),
    (True, [0.52, 0.39], ((3, 3), (3, 5), (5, 3), (7, 7), (2, 2)))])
def test_resizing_a_mesh_keeps_its_shape(ctx, smooth, to, sizes):
    host = host_with(ctx, TRAPEZOID)
    with host:
        host.apply_edits([mesh_edit(rows=2, cols=2, smooth=smooth), move([[1, 1, *to]])])
        before = frame(host)
        marks = {c: where(before, c) for c in ("magenta", "red", "blue")}
        for rows, cols in sizes:
            host.apply_edits([mesh_edit(rows=rows, cols=cols)])
            assert stored(host)["mesh"]["smooth"] == smooth
            after = frame(host)
            for c, at in marks.items():
                assert where(after, c) == pytest.approx(at, abs=PX), f"{rows} x {cols}: {c}"


def test_smooth_curves_through_the_points_where_flat_folds_at_them(ctx):
    # A 2 x 4 mesh on the whole output; the point at column 1 of the middle row, on the cyan line
    # (x = 0.25, y = 0.5), moves 0.2 right. Down column 1 the line follows the column's points:
    # x = 0.25, 0.45, 0.25 at y = 0, 0.5, 1.
    # Flat, the line runs straight to the point and folds there: x = X = 0.25 + 0.2 * (y / 0.5).
    # (The line is 1/32 wide, and the cells either side stretch it differently: X / 0.25 to its
    # left, (0.5 - X) / 0.25 to its right, so its middle sits at X + (0.5 - 2X) / 32.)
    # Smooth (Catmull-Rom, the end tangents from a mirrored point 2 * P0 - P1 = 0.05), between
    # y = 0 and 0.5 at t = y / 0.5: x = (0.5 + 0.4t + 0.4t^2 - 0.4t^3) / 2, so x = 0.3988 at
    # y = 0.3 and 0.4462 at y = 0.45; at the point the curve is level (its tangent is 0).
    host = host_with(ctx)
    with host:
        host.apply_edits([mesh_edit(rows=2, cols=4), move([[1, 1, 0.45, 0.5]])])
        flat = frame(host)
        assert cyan_x(flat, 0.3) == pytest.approx(0.37 - 0.24 / 32, abs=PX)
        assert cyan_x(flat, 0.45) == pytest.approx(0.43 - 0.36 / 32, abs=PX)
        host.apply_edits([mesh_edit(smooth=True)])
        smooth = frame(host)
        # (within 1.5 px: the line's middle is found from whole pixels, and it bends across it)
        assert cyan_x(smooth, 0.3) == pytest.approx(0.3988, abs=1.5 * PX)
        assert cyan_x(smooth, 0.45) == pytest.approx(0.4462, abs=1.5 * PX)
        assert cyan_x(smooth, 0.5) == pytest.approx(0.45, abs=1.5 * PX)     # through the point
        for y in (0.45, 0.55):                                          # level there: no fold
            assert abs(cyan_x(smooth, y) - cyan_x(smooth, 0.5)) < 1.5 * PX
            assert abs(cyan_x(flat, y) - cyan_x(flat, 0.5)) > 4 * PX


def test_a_mesh_flattens_and_goes(ctx):
    host = host_with(ctx, TRAPEZOID)
    with host:
        bare = frame(host)
        host.apply_edits([mesh_edit(rows=3, cols=3), move([[1, 1, 0.5, 0.5]])])
        host.apply_edits([mesh_edit(reset=True)])
        assert stored(host)["mesh"]["points"] == [[c / 3, r / 3] for r in range(4) for c in range(4)]
        host.apply_edits([mesh_edit(remove=True)])
        assert "mesh" not in stored(host)
        assert (frame(host) == bare).all()


def test_dense_meshes_fit_and_bad_ones_are_refused(ctx):
    host = host_with(ctx)
    with host:
        host.apply_edits([mesh_edit(rows=mesh.MOST, cols=96)])     # camera calibration's (#195)
        assert len(stored(host)["mesh"]["points"]) == (mesh.MOST + 1) * 97
        assert where(frame(host), "magenta") == pytest.approx((0.5, 0.5), abs=PX)
        before = host.patch()
        for edit in (mesh_edit(rows=mesh.MOST + 1), mesh_edit(rows=0), mesh_edit(cols=2.5),
                     mesh_edit(smooth="yes"), move([[1, 97, 0, 0]]), move([[1, 1, float("nan"), 0]]),
                     {"op": "map", "id": "map1", "mapping": surfaces({"mesh": {"rows": 1, "cols": 1, "points": [[0, 0]]}})}):
            with pytest.raises(ValueError):
                host.apply_edits([edit])
        assert host.patch() == before
    host = host_with(ctx)
    with host:
        with pytest.raises(ValueError):                      # no mesh to move a point of
            host.apply_edits([move([[0, 0, 0, 0]])])


# --- Editing: undo, selections, OSC

def test_a_mesh_drag_is_one_undo_step_and_a_resize_another(ctx):
    host = host_with(ctx)
    with host:
        host.apply_edits([mesh_edit(rows=2, cols=2)])
        grid = stored(host)["mesh"]
        host.apply_edits([{"op": "map_gesture", "id": "map1", "gesture": "start"}])
        for x in (0.55, 0.6, 0.65):
            host.apply_edits([move([[1, 1, x, 0.5]])])
        host.apply_edits([{"op": "map_gesture", "id": "map1", "gesture": "end"}])
        host.apply_edits([mesh_edit(rows=4, cols=4)])
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert stored(host)["mesh"]["rows"] == 2
        assert stored(host)["mesh"]["points"][4] == pytest.approx([0.65, 0.5])
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert stored(host)["mesh"] == grid


def test_a_selection_of_mesh_points_and_corners_moves_by_output_pixels(ctx):
    host = host_with(ctx, PIN_LEFT, size=200)
    with host:
        host.apply_edits([mesh_edit(rows=2, cols=2)])
        host.apply_edits([{"op": "map_transform", "id": "map1", "which": "to", "move": [10, -20],
                           "points": [["surface1", 1, 1], ["surface1", 2], ["surface1", 3]]}])
        s = stored(host)
        assert s["to"][1] == pytest.approx([0.55, -0.1]) and s["to"][2] == pytest.approx([0.55, 0.9])
        # the centre point, at (0.25, 0.5) on the output, is at (0.3, 0.4) after the pin moved too
        x, y = mapping.mesh_output(s)[1][1]
        assert (x, y) == pytest.approx((0.3, 0.4))


def test_osc_sets_a_mesh_point_with_feedback(ctx):
    host = host_with(ctx, PIN_LEFT)
    with host:
        address = "/lumensynth/map1/surface/surface1/mesh/1/1"
        assert not host.apply_control_message(address, [0.3, 0.6])         # no mesh yet
        host.apply_edits([mesh_edit(rows=2, cols=2)])
        assert dict(host.controls())[address] == pytest.approx([0.25, 0.5])     # on the output
        assert host.apply_control_message(address, [0.3, 0.6])
        assert stored(host)["mesh"]["points"][4] == pytest.approx([0.6, 0.6])
        assert dict(host.controls())[address] == pytest.approx([0.3, 0.6])
        assert not host.apply_control_message("/lumensynth/map1/surface/surface1/mesh/3/1", [0, 0])
        assert not host.apply_control_message("/lumensynth/map1/surface/surface1/mesh/1/x", [0, 0])
        assert not host.apply_control_message(address, [0.3])


# --- Snapping and welding corners of neighbouring surfaces

def test_a_dragged_corner_snaps_onto_a_neighbours_corner_nearby(ctx):
    host = host_with(ctx, PIN_LEFT, [[0.6, 0.1], [1, 0], [1, 1], [0.6, 0.9]], size=200)
    with host:
        snap = [5 / 200, 5 / 200]                                   # 5 output px
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface2", "which": "to",
                           "points": [[1, 0.52, 0.01]], "snap": snap}])
        assert stored(host, 1)["to"][0] == [0.5, 0]                 # onto surface1's corner 2
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface2", "which": "to",
                           "points": [[4, 0.56, 0.95]], "snap": snap}])
        assert stored(host, 1)["to"][3] == [0.56, 0.95]             # 12 px away: it stays
        # a whole surface dragged snaps as one: by the corner nearest a neighbour's
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface2", "which": "to", "snap": snap,
                           "points": [[1, 0.51, 0.02], [2, 0.91, 0.02], [3, 0.91, 1.02], [4, 0.51, 1.02]]}])
        assert stored(host, 1)["to"] == [pytest.approx(p) for p in ([0.5, 0], [0.9, 0], [0.9, 1], [0.5, 1])]


def test_welded_corners_move_together_survive_a_reopen_and_unweld(ctx):
    host = host_with(ctx, PIN_LEFT, PIN_RIGHT, size=200)
    with host:
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface2", "which": "to", "points": [[4, 0.52, 1]]}])
        host.apply_edits([{"op": "map_weld", "id": "map1", "points": [["surface1", 3], ["surface2", 4]]}])
        assert stored(host, 1)["to"][3] == [0.5, 1]                 # onto the first named
        saved = host.patch()
    host = make_host(ctx, size=(200, 200))
    with host:
        host.load_patch(saved)
        assert host.patch() == saved
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "which": "to", "points": [[3, 0.45, 0.9]]}])
        assert stored(host, 1)["to"][3] == [0.45, 0.9]
        assert host.apply_control_message("/lumensynth/map1/surface/surface2/nudge", [10, 0])
        assert stored(host, 0)["to"][2] == pytest.approx([0.5, 0.9])     # either way round
        host.apply_edits([{"op": "map_mesh", "id": "map1", "surface": "surface1", "rows": 1, "cols": 1},
                          move([[1, 1, 0.55, 0.95]])])                    # its mesh corner is the pin's
        assert stored(host, 1)["to"][3] == pytest.approx([0.55, 0.95])
        host.apply_edits([{"op": "map_unweld", "id": "map1", "points": [["surface2", 4]]}])
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "which": "to", "points": [[3, 0.5, 1]]}])
        assert stored(host, 1)["to"][3] == pytest.approx([0.55, 0.95])


def test_a_weld_goes_with_its_surface_and_refuses_one_surface_alone(ctx):
    host = host_with(ctx, PIN_LEFT, PIN_RIGHT, [[0, 0], [1, 0], [1, 1], [0, 1]])
    with host:
        host.apply_edits([{"op": "map_weld", "id": "map1", "points": [["surface1", 2], ["surface2", 1], ["surface3", 1]]}])
        assert host.mapping("map1")["mapping"]["welds"] == [[["surface1", 2], ["surface2", 1], ["surface3", 1]]]
        assert stored(host, 2)["to"][0] == [0.5, 0]
        host.apply_edits([{"op": "map_remove", "id": "map1", "surface": "surface2"}])
        assert host.mapping("map1")["mapping"]["welds"] == [[["surface1", 2], ["surface3", 1]]]
        host.apply_edits([{"op": "map_remove", "id": "map1", "surface": "surface3"}])
        assert host.mapping("map1")["mapping"]["welds"] == []
        for points in ([["surface1", 1], ["surface1", 2]], [["surface1", 1]], [["surface1", 5], ["surface2", 1]]):
            with pytest.raises(ValueError):
                host.apply_edits([{"op": "map_weld", "id": "map1", "points": points}])


# --- Within the frame budget

BARE_EDIT_S = 0.0006     # a bare corner pin's fastest edit on the maintainer's PC, idle
SLOWER_AT_MOST = 3       # the allowance grows no further, so a slower edit can't hide a slower mesh


@pytest.mark.timing
def test_an_8x8_smooth_mesh_dragged_every_frame_fits_the_frame_budget(ctx):
    """A drag rebuilds the mesh each frame: at 1080p, an 8 x 8 smooth mesh costs a frame (its edit
    included) no more than a few ms over the bare corner pin (the budget, at 60 fps, is 16.7 ms).

    Wall-clock time on a shared machine (MagicLumenSynth#240): two Hosts, one bare and one meshed,
    take turns frame by frame, so a burst of load from another process lands on both sides alike
    rather than on one side's whole run, and the fastest frame of each side is compared, the one
    with the least load on it. A busy CPU still runs all of it slower (with other suites running,
    about 1.5 times: the mesh's 2.9 ms grows to 4.3), so the 4 ms allowance grows by how much slower
    the bare edit, plain Python on this thread, runs here and now than BARE_EDIT_S, up to
    SLOWER_AT_MOST times.

    Skipped on software GL (Linux CI's llvmpipe): there the CPU rasterizes the mesh's triangles
    too, so it costs about a third more frame whatever the load, and the budget is about a GPU."""
    if SOFTWARE_RENDERER.search(ctx.info.get("GL_RENDERER", "")):
        pytest.skip("the frame budget is for a GPU; software GL rasterizes the mesh on the CPU")
    with make_host(ctx, size=(1920, 1080)) as bare, make_host(ctx, size=(1920, 1080)) as meshed:
        hosts = [bare, meshed]
        for host in hosts:
            host.load_patch(mapped(surfaces({"to": TRAPEZOID})))
        meshed.apply_edits([mesh_edit(rows=8, cols=8, smooth=True)])
        drags = {
            bare: lambda i: {"op": "map_points", "id": "map1", "surface": "surface1", "which": "to",
                             "points": [[1, 0.25 + i / 1000, 0.1]]},
            meshed: lambda i: move([[4, 4, 0.5 + i / 1000, 0.5]]),
        }
        frames, edits = {bare: [], meshed: []}, {bare: [], meshed: []}
        for i in range(32):
            for host in hosts if i % 2 else hosts[::-1]:     # each side goes first half the time
                ctx.finish()                                # from an idle GPU ...
                start = time.perf_counter()                 # ... the edit too: it holds the Host's lock
                host.apply_edits([drags[host](i)])
                edited = time.perf_counter()
                host.run_frame()
                ctx.finish()                                # ... to the frame drawn
                if i >= 2:                                  # the first frames warm up
                    frames[host].append(time.perf_counter() - start)
                    edits[host].append(edited - start)
    bare_s, meshed_s = min(frames[bare]), min(frames[meshed])
    slower = min(max(1.0, min(edits[bare]) / BARE_EDIT_S), SLOWER_AT_MOST)
    # 4 ms (times how much slower the CPU is), or a quarter more where frames are slow anyway
    # (software GL, where the frame grows with the load by itself)
    assert meshed_s - bare_s < max(0.004 * slower, 0.25 * bare_s), (
        f"bare {bare_s * 1000:.1f} ms, meshed {meshed_s * 1000:.1f} ms, the CPU {slower:.2f} times slower "
        f"(fastest of {len(frames[bare])} each)")
