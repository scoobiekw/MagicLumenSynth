"""Rows and columns added to and taken from a surface's mesh one at a time (#961), through the
headless Host seam: a new one goes exactly through the point asked for on the output, and nothing
else moves, on a flat mesh or a smooth one. A mesh keeps where its rows and columns stand in the
picture (`rows_at`, `cols_at`) only while they aren't evenly spaced, so that one without those
fields draws and is saved as ever.

The meshes' own maths (lumensynth/mesh.py) is checked against shapes worked out here: a fold's
straight lines, a parabola, and numbers kept from before the fields were there."""
import numpy as np
import pytest

from gl_context import standalone_context
from lumensynth import mapping
from lumensynth import mesh as meshes
from lumensynth import regions
from test_lumensynth_mapping import make_host
from test_lumensynth_mapping import mapped
from test_lumensynth_mapping import surfaces
from test_lumensynth_mapping import where
from test_lumensynth_mesh import PIN_LEFT
from test_lumensynth_mesh import TRAPEZOID
from test_lumensynth_mesh import frame
from test_lumensynth_mesh import host_with
from test_lumensynth_mesh import mesh_edit
from test_lumensynth_mesh import move
from test_lumensynth_mesh import stored

FULL_HD = (1920, 1080)
WHOLE = [[0, 0], [1, 0], [1, 1], [0, 1]]
T = np.linspace(0, 1, 121)                  # where in the picture a warp is compared
FIELDS = ("rows_at", "cols_at", "rows_added", "cols_added")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def shape(host, t=T):
    """Where the picture lands on the output, in px of a 1920 x 1080 one, at t across and down."""
    s = stored(host)
    pin = regions.homography(regions.UNIT, s["to"])
    return meshes.through(pin, meshes.at(s["mesh"], t, t)) * FULL_HD


def moved_px(a, b):
    return float(np.linalg.norm(a - b, axis=-1).max())


def rows_on_output(host):
    return np.asarray(mapping.mesh_output(stored(host)))


def undo(host, op="map_undo"):
    host.apply_edits([{"op": op, "id": "map1"}])


def pulled(ctx, smooth, rows=2, cols=2, pin=TRAPEZOID, by=(0.05, 0.08), **kw):
    """A host with a mesh whose point (1, 1) has been pulled, by default 96 x 86 px of a Full HD
    output: a strong bend."""
    host = host_with(ctx, pin, **kw)
    host.apply_edits([mesh_edit(rows=rows, cols=cols, smooth=smooth)])
    x, y = rows_on_output(host)[1][1]
    host.apply_edits([move([[1, 1, x + by[0], y + by[1]]])])
    return host


# --- adding

@pytest.mark.parametrize("smooth", [False, True], ids=["flat", "smooth"])
@pytest.mark.parametrize("line, axis", [("row", 0), ("col", 1)])
def test_a_line_added_goes_through_the_point_and_leaves_every_other_point_where_it_was(ctx, smooth, line, axis):
    at = [0.45, 0.37]
    with pulled(ctx, smooth) as host:
        before = rows_on_output(host)
        host.apply_edits([mesh_edit(**{f"add_{line}": at})])
        mesh, after = stored(host)["mesh"], rows_on_output(host)
        assert (mesh["rows"], mesh["cols"]) == ((3, 2) if line == "row" else (2, 3))
        place = mesh[f"{line}s_at"]                         # where it stands in the picture: one more
        assert len(place) == 4 and place[0] == 0 and place[-1] == 1 and 0.5 in place
        new = next(i for i, p in enumerate(place) if p not in (0, 0.5, 1))
        assert np.delete(after, new, axis=axis) == pytest.approx(before, abs=1e-12)
        fine = np.linspace(0, 1, 4001)                      # the line itself, as finely as can be seen
        pin = regions.homography(regions.UNIT, stored(host)["to"])
        one = [place[new]]
        curve = meshes.through(pin, meshes.at(mesh, *((fine, one) if line == "row" else (one, fine)))).reshape(-1, 2)
        assert np.linalg.norm((curve - at) * FULL_HD, axis=1).min() < 0.5, "px off the point asked for"
        assert not any(f in mesh for f in FIELDS if not f.startswith(line)), "the other way is as it was"


@pytest.mark.parametrize("line", ["row", "col"])
def test_a_flat_mesh_keeps_its_shape_exactly_when_a_line_is_added(ctx, line):
    with pulled(ctx, smooth=False) as host:
        before = shape(host)
        for at in ([0.45, 0.37], [0.6, 0.7], [0.3, 0.6]):
            host.apply_edits([mesh_edit(**{f"add_{line}": at})])
            assert moved_px(shape(host), before) < 1e-6
        assert stored(host)["mesh"][f"{line}s"] == 5


@pytest.mark.parametrize("line", ["row", "col"])
def test_a_smooth_mesh_moves_less_than_a_pixel_when_a_line_is_added(ctx, line):
    with pulled(ctx, smooth=True) as host:
        before = shape(host)
        for at in ([0.45, 0.37], [0.6, 0.7], [0.45, 0.3], [0.3, 0.6]):
            host.apply_edits([mesh_edit(**{f"add_{line}": at})])
            assert moved_px(shape(host), before) < 1


@pytest.mark.parametrize("smooth", [False, True], ids=["flat", "smooth"])
@pytest.mark.parametrize("rows, cols", [(2, 2), (8, 8)])
def test_the_drawn_output_is_the_same_before_and_after_a_line_is_added(ctx, smooth, rows, cols):
    """Full HD frames: what is drawn, not the maths alone. The markers' middles stay within a
    quarter of a pixel, and only pixels on the edges of a square change at all."""
    host = make_host(ctx, size=FULL_HD)
    with host:
        host.load_patch(mapped(surfaces({"to": TRAPEZOID})))
        host.apply_edits([mesh_edit(rows=rows, cols=cols, smooth=smooth)])
        x, y = rows_on_output(host)[1][1]
        host.apply_edits([move([[1, 1, x + 0.02, y + 0.04]])])
        before = frame(host)
        marks = {c: where(before, c) for c in ("magenta", "red", "blue", "cyan")}
        host.apply_edits([mesh_edit(add_row=[0.45, 0.33]), mesh_edit(add_col=[0.42, 0.4])])
        assert stored(host)["mesh"]["rows"] == rows + 1 and stored(host)["mesh"]["cols"] == cols + 1
        after = frame(host)
        for c, at in marks.items():
            off = (np.array(where(after, c)) - at) * FULL_HD
            assert np.linalg.norm(off) < 0.25, f"{c} moved by {off} px"
        changed = np.abs(after.astype(int) - before.astype(int)).max(axis=-1) > 40
        assert changed.mean() < 0.001, f"{changed.sum()} px differ"


def test_a_line_added_to_a_smooth_mesh_bends_with_its_neighbours_once_moved(ctx):
    # Three rows added to a mesh of one cell, then its points put on a parabola, x = 0.4 v(1 - v), a
    # bow of 192 px of a Full HD output. The curve through them follows it from the first row added to
    # the last within a few px, leaning at each as it does (0.4 - 0.8 v): no flat step where a row was
    # added. In the end cells a smooth mesh runs straighter, as one with even rows does.
    with host_with(ctx, WHOLE) as host:
        host.apply_edits([mesh_edit(rows=1, cols=1, smooth=True)])
        for v in (0.2, 0.45, 0.7):
            host.apply_edits([mesh_edit(add_row=[0.5, v])])
        at = stored(host)["mesh"]["rows_at"]
        assert at == pytest.approx([0, 0.2, 0.45, 0.7, 1])
        host.apply_edits([move([[r, c, c + 0.4 * v * (1 - v), v] for r, v in enumerate(at) if 0 < v < 1 for c in (0, 1)])])
        got = meshes.at(stored(host)["mesh"], [0.0], T)[:, 0, 0]
        off = np.abs(got - 0.4 * T * (1 - T)) * 1920
        assert off[(T > 0.2) & (T < 0.7)].max() < 5 and off.max() < 24
        lean = np.gradient(got, T)
        for v in at[1:-1]:
            assert np.interp(v, T, lean) == pytest.approx(0.4 - 0.8 * v, abs=0.07)


def test_a_line_added_just_outside_the_picture_goes_in_at_its_edge(ctx):
    with host_with(ctx, PIN_LEFT) as host:
        host.apply_edits([mesh_edit(rows=1, cols=1)])
        host.apply_edits([mesh_edit(add_row=[-0.002, 0.25]), mesh_edit(add_col=[0.1, 1.002])])
        mesh = stored(host)["mesh"]
        assert mesh["rows_at"] == pytest.approx([0, 0.25, 1]) and mesh["cols_at"] == pytest.approx([0, 0.2, 1])


# --- taking away

@pytest.mark.parametrize("smooth", [False, True], ids=["flat", "smooth"])
@pytest.mark.parametrize("line", ["row", "col"])
def test_removing_the_line_just_added_leaves_the_mesh_as_it_was(ctx, smooth, line):
    with pulled(ctx, smooth, rows=3, cols=3) as host:
        was = stored(host)["mesh"]
        host.apply_edits([mesh_edit(**{f"add_{line}": [0.45, 0.45]})])
        place = stored(host)["mesh"][f"{line}s_at"]
        n = next(i for i, p in enumerate(place) if min(abs(p - k / 3) for k in range(4)) > 1e-6)
        host.apply_edits([mesh_edit(**{f"remove_{line}": n})])
        assert stored(host)["mesh"] == was


@pytest.mark.parametrize("smooth", [False, True], ids=["flat", "smooth"])
def test_removing_a_row_leaves_the_others_and_what_they_show_where_they_are(ctx, smooth):
    with pulled(ctx, smooth, rows=4, cols=3) as host:
        before = rows_on_output(host)
        host.apply_edits([mesh_edit(remove_row=2)])
        mesh = stored(host)["mesh"]
        assert mesh["rows"] == 3 and mesh["rows_at"] == [0, 0.25, 0.75, 1] and "cols_at" not in mesh
        assert rows_on_output(host) == pytest.approx(np.delete(before, 2, axis=0), abs=1e-12)
        pin = regions.homography(regions.UNIT, stored(host)["to"])
        shown = meshes.through(pin, meshes.at(mesh, np.linspace(0, 1, 4), [0, 0.25, 0.75, 1]))
        assert shown == pytest.approx(np.delete(before, 2, axis=0), abs=1e-9), "the picture's quarter is still on row 1"
        host.apply_edits([mesh_edit(remove_col=1)])
        assert stored(host)["mesh"]["cols_at"] == pytest.approx([0, 2 / 3, 1])


def test_a_mesh_evenly_spaced_again_drops_the_fields(ctx):
    with host_with(ctx, WHOLE) as host:
        host.apply_edits([mesh_edit(rows=4, cols=1)])
        even = stored(host)["mesh"]
        host.apply_edits([mesh_edit(remove_row=1)])
        assert stored(host)["mesh"]["rows_at"] == [0, 0.5, 0.75, 1]
        host.apply_edits([mesh_edit(add_row=[0.5, 0.25])])
        assert stored(host)["mesh"] == {**even, "points": [pytest.approx(p) for p in even["points"]]}
        host.apply_edits([mesh_edit(remove_row=3), mesh_edit(remove_row=1)])
        assert stored(host)["mesh"]["rows"] == 2 and not any(f in stored(host)["mesh"] for f in FIELDS)


def test_the_edges_stay_and_what_cant_be_done_is_refused(ctx):
    with host_with(ctx, WHOLE, PIN_LEFT) as host:
        host.apply_edits([mesh_edit(rows=2, cols=3)])
        before = host.patch()
        for edit, why in ((mesh_edit(remove_row=0), "outer"), (mesh_edit(remove_row=2), "outer"),
                          (mesh_edit(remove_col=0), "outer"), (mesh_edit(remove_col=3), "outer"),
                          (mesh_edit(remove_row=1.5), "whole number"), (mesh_edit(remove_row=9), "outer"),
                          (mesh_edit(add_row=[0.3, 0.5]), "already"), (mesh_edit(add_row=[0.3, 0.5004]), "already"),
                          (mesh_edit(add_row=[0.3, 0.0]), "already"), (mesh_edit(add_row=0.3), "add_row"),
                          (mesh_edit(add_col=[0.3, float("nan")]), "add_col"),
                          (mesh_edit(add_row=[0.3, 0.3], rows=4), "one"), (mesh_edit(add_row=[0.3, 0.3], remove_col=1), "one"),
                          (mesh_edit(surface="surface2", add_row=[0.3, 0.3]), "no mesh"),
                          (mesh_edit(surface="surface2", remove_row=1), "no mesh")):
            with pytest.raises(ValueError, match=why):
                host.apply_edits([edit])
        assert host.patch() == before
        host.apply_edits([mesh_edit(rows=meshes.MOST, cols=1)])
        with pytest.raises(ValueError, match=str(meshes.MOST)):
            host.apply_edits([mesh_edit(add_row=[0.3, 0.301])])
        assert stored(host)["mesh"]["rows"] == meshes.MOST


# --- a mesh from before

KEPT = {"rows": 2, "cols": 3, "smooth": True,
        "points": [[0, 0], [0.3, -0.04], [0.7, -0.04], [1, 0], [0.02, 0.5], [0.4, 0.55], [0.7, 0.5], [1.03, 0.48],
                   [0, 1], [0.33, 1.05], [0.66, 1.02], [1, 1]]}


def test_a_mesh_without_the_fields_is_saved_as_it_was_and_drawn_to_the_same_places(ctx):
    for smooth in (True, False):
        mesh = {**KEPT, "smooth": smooth}
        with host_with(ctx, TRAPEZOID) as host:
            host.load_patch(mapped(surfaces({"to": TRAPEZOID, "mesh": mesh})))
            assert stored(host)["mesh"] == mesh
            saved = next(i for i in host.patch()["instances"] if i["id"] == "map1")
            assert saved["mapping"]["surfaces"][0]["mesh"] == mesh
            # moving a point, or its smoothing, gives it none either
            host.apply_edits([move([[1, 1, 0.5, 0.5]]), mesh_edit(smooth=not smooth), mesh_edit(rows=3)])
            assert not any(f in stored(host)["mesh"] for f in FIELDS)
        points, us, vs = meshes.fine(mesh)
        assert points.shape == (17, 25, 2)                  # eight to a cell, as many as ever
        assert us == pytest.approx(np.arange(25) / 24) and vs == pytest.approx(np.arange(17) / 16)
        assert points[OLD_AT] == pytest.approx(np.array(OLD_POINTS[smooth]), abs=1e-12)


# points of KEPT's fine grid as mesh.fine() gave them at 0.4.8, before a mesh had the fields
OLD_AT = ([3, 5, 8, 11, 14], [2, 7, 12, 19, 23])
OLD_POINTS = {True: [[0.09269210815429688, 0.187384033203125], [0.3315203666687012, 0.3353202819824219],
                     [0.553125, 0.5293749999999999], [0.8111826419830322, 0.6856153011322021],
                     [0.9665335845947265, 0.8716341400146485]],
              False: [[0.09, 0.1859375], [0.31875, 0.32671875], [0.55, 0.525], [0.81015625, 0.6875], [0.9653125, 0.8725]]}


def test_spacing_written_out_though_even_draws_the_very_same_frame_and_is_dropped(ctx):
    with host_with(ctx, TRAPEZOID) as host:
        host.load_patch(mapped(surfaces({"to": TRAPEZOID, "mesh": KEPT})))
        old = frame(host)
        host.load_patch(mapped(surfaces({"to": TRAPEZOID, "mesh": {
            **KEPT, "rows_at": [0, 0.5, 1], "cols_at": [0, 1 / 3, 2 / 3, 1], "rows_added": [1]}})))
        assert stored(host)["mesh"] == KEPT
        assert (frame(host) == old).all()


def test_spacing_an_older_version_left_behind_is_dropped_and_a_bad_one_refused(ctx):
    uneven = {**KEPT, "rows_at": [0, 0.3, 1], "rows_added": [1]}
    with host_with(ctx, TRAPEZOID) as host:
        host.load_patch(mapped(surfaces({"to": TRAPEZOID, "mesh": uneven})))
        assert stored(host)["mesh"] == uneven
        # 0.4.8 keeps fields it doesn't know, and typing Rows there leaves them behind
        grown = {**uneven, "rows": 3, "points": meshes.regular_list({"rows": 3, "cols": 3})}
        host.load_patch(mapped(surfaces({"to": TRAPEZOID, "mesh": grown})))
        assert stored(host)["mesh"] == {k: v for k, v in grown.items() if k not in FIELDS}
        for bad in ({"rows_at": "even"}, {"rows_at": [0, 0.3, "1"]}, {"rows_at": [0.1, 0.3, 1]}, {"rows_at": [0, 0.3, 0.9]},
                    {"rows_at": [0, 1.2, 1]}, {"rows_at": [0, 0.0001, 1]}, {"rows_at": [0, float("nan"), 1]},
                    {"rows_added": [0]}, {"rows_added": [1, 1]}, {"rows_added": 1}, {"rows_added": [True]}):
            with pytest.raises(ValueError, match="mesh"):
                host.apply_edits([{"op": "map", "id": "map1", "mapping": surfaces({"mesh": {**uneven, **bad}})}])


# --- everything else that reads a mesh

def uneven(ctx, smooth=False):
    """A 3 x 2 mesh with a pulled point and its rows at 0, 0.3, 0.5 and 1 of the picture."""
    host = pulled(ctx, smooth, pin=WHOLE, by=(0.05, 0.04))
    host.apply_edits([mesh_edit(add_row=[0, 0.3])])
    assert stored(host)["mesh"]["rows_at"] == pytest.approx([0, 0.3, 0.5, 1], abs=1e-3)
    return host


@pytest.mark.parametrize("smooth", [False, True], ids=["flat", "smooth"])
def test_typing_a_count_spaces_those_evenly_keeps_the_shape_and_leaves_the_other_way_alone(ctx, smooth):
    with uneven(ctx, smooth) as host:
        host.apply_edits([mesh_edit(add_col=[0.7, 0.9])])
        before, cols_at = shape(host), stored(host)["mesh"]["cols_at"]
        host.apply_edits([mesh_edit(rows=20)])              # a grid with a line at 0.3 and at 0.5 of the picture
        mesh = stored(host)["mesh"]
        assert mesh["rows"] == 20 and "rows_at" not in mesh and mesh["cols_at"] == cols_at
        assert moved_px(shape(host), before) < 1
        host.apply_edits([mesh_edit(cols=8)])
        assert not any(f in stored(host)["mesh"] for f in FIELDS)


def test_flatten_and_bend_leave_the_rows_where_they_stand_in_the_picture(ctx):
    with uneven(ctx, True) as host:
        rows_at = stored(host)["mesh"]["rows_at"]
        host.apply_edits([mesh_edit(reset=True)])
        mesh = stored(host)["mesh"]
        assert mesh["rows_at"] == rows_at
        assert mesh["points"] == [pytest.approx([c / 2, v]) for v in rows_at for c in range(3)]
        flat = shape(host) / FULL_HD
        assert flat == pytest.approx(np.stack(np.meshgrid(T, T), axis=-1), abs=1e-9)        # the bare pin
        host.apply_edits([mesh_edit(bend=[0, 0.1, 0, 0])])  # the right edge out: x = 1 + 0.1 * 4v(1 - v)
        mesh = stored(host)["mesh"]
        assert mesh["rows_at"] == rows_at
        assert [mesh["points"][3 * r + 2] for r in range(4)] == [pytest.approx([1 + 0.4 * v * (1 - v), v]) for v in rows_at]
        host.apply_edits([mesh_edit(bend=[0, 0.1, 0, 0], rows=6)])
        assert "rows_at" not in stored(host)["mesh"] and stored(host)["mesh"]["points"][3 * 3 + 2] == pytest.approx([1.1, 0.5])


def test_a_copy_a_mapping_file_and_a_reopened_patch_keep_the_spacing(ctx, tmp_path):
    with make_host(ctx, folder=str(tmp_path)) as host:
        host.load_patch(mapped(surfaces({"to": TRAPEZOID})))
        host.apply_edits([mesh_edit(rows=2, cols=2, smooth=True), mesh_edit(add_row=[0.45, 0.33])])
        mesh = stored(host)["mesh"]
        assert mesh["rows_added"] == [1]
        host.apply_edits([{"op": "map_add", "id": "map1", "copy": "surface1"}])
        assert stored(host, 1)["mesh"] == mesh
        host.save_mapping("map1", "uneven")
        saved, drawn = host.patch(), frame(host)
        host.apply_edits([mesh_edit(remove=True)])
        host.load_mapping("map1", "uneven")
        assert stored(host)["mesh"] == mesh
    with make_host(ctx) as host:
        host.load_patch(saved)
        assert stored(host)["mesh"] == mesh and host.patch() == saved
        assert (frame(host) == drawn).all()


def test_osc_moves_a_point_of_an_added_row_and_feeds_it_back(ctx):
    with uneven(ctx) as host:
        address = "/lumensynth/map1/surface/surface1/mesh/1/0"
        assert dict(host.controls())[address] == pytest.approx([0, 0.3], abs=1e-3)
        assert host.apply_control_message(address, [0.1, 0.35])
        assert rows_on_output(host)[1][0] == pytest.approx([0.1, 0.35])
        assert "/lumensynth/map1/surface/surface1/mesh/3/1" in dict(host.controls())


def test_a_surfaces_outline_follows_an_uneven_mesh(ctx):
    with uneven(ctx) as host:
        host.apply_edits([move([[1, 0, 0.1, 0.3]])])
        edge = np.array(mapping.surface_outline(stored(host)))
        assert np.linalg.norm(edge - [0.1, 0.3], axis=1).min() < 1e-6 and [1, 0.3] in edge.round(3).tolist()


# --- by hand: Undo, and the locks

def test_each_is_one_step_of_undo_and_redo(ctx):
    with pulled(ctx, True) as host:
        was = stored(host)["mesh"]
        host.apply_edits([mesh_edit(add_row=[0.45, 0.33], hand=True)])
        added = stored(host)["mesh"]
        host.apply_edits([mesh_edit(remove_col=1, hand=True)])
        removed = stored(host)["mesh"]
        undo(host)
        assert stored(host)["mesh"] == added
        undo(host)
        assert stored(host)["mesh"] == was
        undo(host, "map_redo")
        assert stored(host)["mesh"] == added
        undo(host, "map_redo")
        assert stored(host)["mesh"] == removed


@pytest.mark.parametrize("lock", [{"op": "map_surface", "id": "map1", "surface": "surface1", "locked": True},
                                  {"op": "lock", "id": "map1", "locked": True}], ids=["the surface", "the Mapping"])
def test_a_lock_refuses_both_by_hand(ctx, lock):
    with pulled(ctx, False) as host:
        host.apply_edits([lock])
        was = stored(host)
        for edit in (mesh_edit(add_row=[0.45, 0.33], hand=True), mesh_edit(remove_col=1, hand=True)):
            with pytest.raises(ValueError, match="locked"):
                host.apply_edits([edit])
        assert stored(host) == was
        host.apply_edits([mesh_edit(add_row=[0.45, 0.33])])                  # not a hand's: a script's
        assert stored(host)["mesh"]["rows"] == 3
