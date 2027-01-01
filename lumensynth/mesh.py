"""Mesh warp (MagicLumenSynth#69, part of the Mapping spec #64): a grid of points inside a
surface's corner pin, and the maths that draws, resizes and moves it. Pure numpy; mapping.py
keeps and checks a surface's `mesh`, services.MappingService draws it.

    "mesh": {"rows": 2, "cols": 3, "smooth": true, "points": [[0, 0], [0.333, 0], ...]}

`points` are row-major, (rows + 1) x (cols + 1), in the corner pin's own unit square: (0, 0) is
the pin's top-left corner and (1, 1) its bottom-right, so moving a corner carries the whole mesh.
Point (r, c) is where the picture's grid point (c / cols, r / rows) lands; an unwarped mesh is
that regular grid, and draws exactly as the bare corner pin. The four corner points are the pin's
corners, always (0, 0), (1, 0), (1, 1), (0, 1). On the output, a point is the pin's homography
applied to it (mapping.mesh_output()).

Rows and columns added or taken away by hand (#961; with_line(), without_line()) needn't be evenly
spaced. Such a mesh keeps where each stands in the picture, and only then, each way apart:

    "rows_at": [0, 0.3, 0.5, 1], "rows_added": [1]            (and "cols_at", "cols_added")

`rows_at` has a place for each row, top to bottom, from 0 to 1, each at least NEAREST past the one
before: point (r, c) is then where the picture's (cols_at[c], rows_at[r]) lands. `rows_added` lists
the rows (by number) added while the mesh was smooth, in the order they were: only the smooth warp
reads it, below. Evenly spaced again, the mesh drops the fields (spaced()), so one that was never
touched this way has none and is drawn and saved as ever. A version from before the fields (0.4.8)
keeps them but takes the rows as evenly spaced: the points land where they did, with the picture
between them stretched. Resizing there leaves fields of the wrong length, dropped on loading.

Between the points, in the pin's unit square, the warp is
- flat: bilinear across each cell, so it folds only at the points and along the lines between;
- smooth: a bicubic patch through the points (Catmull-Rom across and down; at the edges the
  tangent comes from a point mirrored past the end, 2 P0 - P1), so a curve has no corner at a
  point. Unevenly spaced, a point's tangent is the slope there of the parabola through it and its
  neighbours (_curve()), which evenly spaced is the same thing. A row put into that would move the
  tangents beside it, so each added row (`rows_added`) counts as a correction to the warp without
  it (_added()): none until its points are moved, so that adding one moves nothing.
Either is drawn as a finer grid of triangles (fine(): up to SUBDIVIDE across each cell, about
FINE across in all), each projected through the pin with its perspective (triangles()), so the
picture is continuous across cells and an unwarped mesh is exactly the bare pin.

Resizing (resample()) fits the new grid's points to the current warp, so a marker stays where it
was: exactly where the new grid can hold the shape (a flat mesh doubled, say), within about a
pixel when it is finer, and as near as the new grid comes otherwise (a flat mesh's fold at a
point can't survive a grid with no line through that point). The rows of the new grid are evenly
spaced; when only the columns' count changes, the rows stay where they are, and the other way.

Rows and columns go up to MOST each: hand editing uses a few, a camera calibration or a mesh file
(#195) many more. A dense mesh needs no subdividing (fine()).
"""
import math

import numpy as np

MOST = 256          # rows, and columns, a mesh may have
FINE = 64           # a mesh is drawn as about this many cells across (fine())
SUBDIVIDE = 8       # ... with at most this many for each of its own cells
LINES = ("rows", "cols")
SKIRT = 3.0         # px a mesh is drawn past its edge, at least (skirted())
SKIRT_MOST = 64     # ... in cells of its own size, for one with cells of next to no size
TOUCH = 0.25        # px two edges may be apart and still be one that two surfaces share (seams())
UNIT_GRID = np.array([[[0.0, 0.0], [1.0, 0.0]], [[0.0, 1.0], [1.0, 1.0]]])   # a bare pin, as a grid
NEAREST = 0.001     # the least two rows, or columns, stand apart, as a share of the picture
CORNERS = ((0, 0, 1), (0, -1, 2), (-1, -1, 3), (-1, 0, 4))      # (row, col, pin corner n): -1 the last


def regular(rows, cols):
    """The unwarped mesh's points, as an array (rows + 1, cols + 1, 2)."""
    us, vs = np.linspace(0.0, 1.0, cols + 1), np.linspace(0.0, 1.0, rows + 1)
    return np.stack(np.meshgrid(us, vs), axis=-1)


BEND_MOST = 0.5     # an edge's bow, either way, as a share of the pin (bent())


def bent(mesh, bows):
    """The points (as a mesh keeps them) of a mesh's rows and columns for a curved screen (#307):
    each edge of the pin's unit square bowed into a parabola by its bow (left, right, top, bottom;
    positive outward, a share of the pin), and the middle a Coons patch through the four edges. The
    top edge, say, is (u, −top·4u(1 − u)): its middle `top` above the corners, which stay put. All
    bows 0: unwarped."""
    left, right, top, bottom = (float(b) for b in bows)
    us, vs = np.meshgrid(places(mesh, "cols"), places(mesh, "rows"))
    hump = lambda t: 4.0 * t * (1.0 - t)                                    # noqa: E731
    # each edge's bulge, outward from the square; the Coons patch adds the two pairs' blends
    # and takes off the corners' bilinear blend, which, with the corners fixed, is the plain grid
    x = us - (1 - us) * left * hump(vs) + us * right * hump(vs)
    y = vs - (1 - vs) * top * hump(us) + vs * bottom * hump(us)
    return [[float(px), float(py)] for px, py in zip(x.ravel(), y.ravel())]


def regular_list(mesh):
    """The points of a mesh's rows and columns unwarped, as a mesh keeps them: [[x, y], ...],
    row-major."""
    across, down = (mesh.get(f"{line}_at") or [n / mesh[line] for n in range(mesh[line] + 1)] for line in ("cols", "rows"))
    return [[x, y] for y in down for x in across]


def places(mesh, line):
    """Where a mesh's rows (`line` "rows"; or "cols") stand in the picture, 0 to 1: an array."""
    at = mesh.get(f"{line}_at")
    return np.linspace(0, 1, mesh[line] + 1) if at is None else np.asarray(at, dtype=float)


def even(at):
    """Whether rows, or columns, at these places are evenly spaced."""
    return bool(np.allclose(at, np.linspace(0, 1, len(at)), rtol=0, atol=1e-9))


def spaced(mesh, line, at, points, added=()):
    """`mesh` with its rows (`line` "rows"; or "cols") at the places `at` in the picture, its points
    `points` (an array), and `added` those of them added while smooth: the fields that keep all
    that only where it isn't evenly spaced."""
    out = {k: v for k, v in mesh.items() if k not in (f"{line}_at", f"{line}_added")}
    out.update({line: len(at) - 1, "points": [[float(x), float(y)] for x, y in points.reshape(-1, 2)]})
    if not even(at):
        out[f"{line}_at"] = [float(t) for t in at]
        if added:
            out[f"{line}_added"] = list(added)
    return out


def grid(mesh):
    """A mesh's points as an array (rows + 1, cols + 1, 2)."""
    return np.asarray(mesh["points"], dtype=float).reshape(mesh["rows"] + 1, mesh["cols"] + 1, 2)


def _catmull_rom(cells, ts):
    """The weights (len(ts), cells + 1) that evaluate a uniform Catmull-Rom curve through
    cells + 1 points at parameters ts (0..1 along all of it), with mirrored end points."""
    ts = np.clip(np.asarray(ts, dtype=float), 0.0, 1.0) * cells
    i = np.minimum(ts.astype(int), cells - 1)
    s = ts - i
    w = 0.5 * np.stack([-s + 2 * s ** 2 - s ** 3, 2 - 5 * s ** 2 + 3 * s ** 3,
                        s + 4 * s ** 2 - 3 * s ** 3, -s ** 2 + s ** 3], axis=-1)
    out = np.zeros((len(ts), cells + 3))          # columns -1 .. cells + 1, then the mirrored ends folded in
    for k in range(4):
        out[np.arange(len(ts)), i + k] += w[:, k]
    out[:, 1] += 2 * out[:, 0]                      # P(-1) = 2 P0 - P1
    out[:, 2] -= out[:, 0]
    out[:, cells + 1] += 2 * out[:, cells + 2]      # P(n + 1) = 2 Pn - Pn-1
    out[:, cells] -= out[:, cells + 2]
    out = out[:, 1:cells + 2]
    return out


def _linear(cells, ts):
    """The weights (len(ts), cells + 1) that evaluate the straight lines through cells + 1 points
    at parameters ts (0..1 along all of them)."""
    ts = np.clip(np.asarray(ts, dtype=float), 0.0, 1.0) * cells
    i = np.minimum(ts.astype(int), cells - 1)
    out = np.zeros((len(ts), cells + 1))
    out[np.arange(len(ts)), i] += 1 - (ts - i)
    out[np.arange(len(ts)), i + 1] += ts - i
    return out


def _even_weights(cells, ts, smooth):
    return _catmull_rom(cells, ts) if smooth else _linear(cells, ts)


def _along(at, ts):
    """For each of ts (0..1 along the picture), among lines at the places `at`: the cell it is in,
    how far along that it is (0..1), and the cell's length."""
    ts = np.clip(np.asarray(ts, dtype=float), 0.0, 1.0)
    i = np.clip(np.searchsorted(at, ts, side="right") - 1, 0, len(at) - 2)
    return i, (ts - at[i]) / (at[i + 1] - at[i]), at[i + 1] - at[i]


def _straight(at, ts):
    """_linear() for points at the places `at`."""
    i, s, _ = _along(at, ts)
    out = np.zeros((len(s), len(at)))
    out[np.arange(len(s)), i] = 1 - s
    out[np.arange(len(s)), i + 1] = s
    return out


def _curve(at, ts):
    """_catmull_rom() for points at the places `at`: a cubic across each cell between its two points,
    with the slope at a point that of the parabola through it and its neighbours, and at an end that
    of the straight line to the next point."""
    n, h = len(at), np.diff(at)[:, None]
    point = np.eye(n)
    slope = np.diff(point, axis=0) / h                                      # each cell's own
    slope = np.concatenate([slope[:1], (h[1:] * slope[:-1] + h[:-1] * slope[1:]) / (h[1:] + h[:-1]), slope[-1:]])
    i, s, length = _along(at, ts)
    s, length = s[:, None], length[:, None]
    return ((1 + 2 * s) * (1 - s) ** 2 * point[i] + s ** 2 * (3 - 2 * s) * point[i + 1]
            + length * s * (1 - s) * ((1 - s) * slope[i] - s * slope[i + 1]))


def _added(at, added, ts):
    """_curve() where the lines numbered `added` were put in one by one, in that order: each is a
    correction to the curve without it, as large as its point is off that curve and in the shape
    _curve() gives that point alone. So a line put in on the curve leaves it exactly as it was."""
    ts = np.asarray(ts, dtype=float)
    here = [k for k in range(len(at)) if k not in added]
    every = np.concatenate([ts, at[added]])                # the curve at the added lines' places too
    out = np.zeros((len(every), len(at)))
    out[:, here] = _curve(at[here], every)
    for n, k in enumerate(added):
        here = sorted([*here, k])
        bump = _curve(at[here], every)[:, here.index(k)]
        out -= np.outer(bump, out[len(ts) + n])
        out[:, k] += bump
    return out[:len(ts)]


def _weights(mesh, line, ts):
    """The weights (len(ts), points along it) of a mesh's rows (`line` "rows"; or "cols") at ts."""
    smooth = bool(mesh.get("smooth"))
    if f"{line}_at" not in mesh:
        return _even_weights(mesh[line], ts, smooth)
    at, added = places(mesh, line), mesh.get(f"{line}_added")
    if not smooth:
        return _straight(at, ts)
    return _added(at, added, ts) if added else _curve(at, ts)


def at(mesh, us, vs):
    """Where the mesh's warp puts the grid points (u, v) for each u in us and v in vs, in the
    pin's unit square: an array (len(vs), len(us), 2). Flat, it is bilinear in each cell; smooth,
    bicubic; either is linear in the points: weights down, the points, weights across."""
    p = grid(mesh)
    wv, wu = _weights(mesh, "rows", vs), _weights(mesh, "cols", us)
    return np.stack([wv @ p[..., k] @ wu.T for k in range(2)], axis=-1)


KEEP = 64           # resample() weighs the current grid's own points this much over the rest


def _fit(cells, ts, smooth, kept):
    """The matrix that fits cells + 1 points to values at ts, weighted (`kept`: the weights)."""
    w = np.sqrt(kept)[:, None]
    return np.linalg.pinv(w * _even_weights(cells, ts, smooth)) * w.T


def resample(mesh, rows, cols):
    """The mesh at rows x cols, evenly spaced, keeping its shape: its points' list. Rows or columns
    whose count stays, and which aren't evenly spaced, stay where they are. The new points are the
    least-squares fit of the new grid's warp to the current one, sampled finely, weighing the
    current grid's own points KEEP times over: a shape the new grid can hold is kept exactly (a
    flat mesh doubled, say), the points placed stay nearly where they were, and otherwise it is
    the nearest the new grid comes. The corners stay the pin's."""
    smooth = bool(mesh.get("smooth"))
    ts, fits = [], []
    for new, line in ((cols, "cols"), (rows, "rows")):
        old, nodes = mesh[line], places(mesh, line)
        if new == old and f"{line}_at" in mesh:
            ts.append(nodes)
            fits.append(np.eye(new + 1))
            continue
        t = np.union1d(np.linspace(0, 1, 4 * max(new, old) + 1), nodes)
        kept = np.where(np.isclose(t[:, None], nodes[None, :], atol=1e-9).any(axis=1), KEEP, 1.0)
        ts.append(t)
        fits.append(_fit(new, t, smooth, kept))
    current = at(mesh, *ts)
    out = np.stack([fits[1] @ current[..., k] @ fits[0].T for k in range(2)], axis=-1)
    for r, c, _ in CORNERS:
        out[r, c] = (float(c != 0), float(r != 0))
    return [[float(x), float(y)] for x, y in out.reshape(-1, 2)]


def with_line(mesh, line, t):
    """`mesh` with one more row (`line` "rows"; or "cols") where the picture's t (0 to 1 down it; or
    across) is, on the warp as it is: nothing moves."""
    at, axis = places(mesh, line), LINES.index(line)
    n = int(np.searchsorted(at, t))
    new = np.tensordot(_weights(mesh, line, [t])[0], grid(mesh), axes=(0, axis))
    added = [k + (k >= n) for k in mesh.get(f"{line}_added", [])] + ([n] if mesh.get("smooth") else [])
    return spaced(mesh, line, np.insert(at, n, t), np.insert(grid(mesh), n, new, axis=axis), added)


def without_line(mesh, line, n):
    """`mesh` without its row (`line` "rows"; or "cols") n, one between its outer ones: every other
    point stays, still showing the same place in the picture."""
    added = [k - (k > n) for k in mesh.get(f"{line}_added", []) if k != n]
    return spaced(mesh, line, np.delete(places(mesh, line), n), np.delete(grid(mesh), n, axis=LINES.index(line)), added)


def rim(points):
    """The edge of a grid of points (n, m, 2), once round from its first: (2(n + m) - 4, 2)."""
    return np.concatenate([points[0, :-1], points[:-1, -1], points[-1, :0:-1], points[:0:-1, 0]])


def locate(mesh, point):
    """Which place in the picture, (u, v), is drawn at `point` in the pin's unit square: by the
    triangles that draw it (the last of them, where the mesh folds over itself), or outside them all,
    the place on the mesh's edge nearest to it."""
    points, us, vs = fine(mesh)
    points, uv = points - np.asarray(point, dtype=float), np.stack(np.meshgrid(us, vs), axis=-1)

    def turn(a, b):
        return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]

    best = None                                 # (its cell, which of the two triangles, its corners' shares)
    around = [(slice(None, -1), slice(None, -1)), (slice(None, -1), slice(1, None)),
              (slice(1, None), slice(1, None)), (slice(1, None), slice(None, -1))]
    for half, corners in enumerate(((0, 1, 2), (0, 2, 3))):                     # as triangles() cuts a cell
        a, b, c = (points[around[k]] for k in corners)
        shares = np.stack([turn(b, c), turn(c, a), turn(a, b)], axis=-1)
        whole = shares.sum(axis=-1, keepdims=True)
        shares = np.divide(shares, whole, out=np.full_like(shares, -1.0), where=whole != 0)
        hits = np.argwhere((shares >= -1e-12).all(axis=-1))
        if len(hits):
            r, c = hits[-1]
            if best is None or (r, c, half) > best[0]:
                best = (r, c, half), sum(w * uv[around[k]][r, c] for w, k in zip(shares[r, c], corners))
    if best is not None:
        return tuple(float(t) for t in best[1])
    a, to = rim(points), rim(uv)
    step = np.roll(a, -1, axis=0) - a
    along = np.clip(-(a * step).sum(axis=1) / np.maximum((step ** 2).sum(axis=1), 1e-300), 0, 1)[:, None]
    k = np.linalg.norm(a + along * step, axis=1).argmin()
    return tuple(float(t) for t in to[k] + along[k] * (np.roll(to, -1, axis=0)[k] - to[k]))


def through(h, points):
    """Homography h (3x3) applied to an array of points (..., 2)."""
    p = np.asarray(points, dtype=float)
    q = p @ h[:, :2].T + h[:, 2]
    return q[..., :2] / q[..., 2:3]


def fine(mesh):
    """The grid the mesh is drawn as: (points (n, m, 2) in the pin's unit square, us (m), vs (n)),
    the picture's grid position of each column and row of points: the mesh's own cells cut into
    up to SUBDIVIDE across and down, about FINE in all (unevenly spaced, a cell for its size)."""
    rows, cols = mesh["rows"], mesh["cols"]
    if any(f"{line}_at" in mesh for line in LINES):
        us, vs = _cuts(places(mesh, "cols")), _cuts(places(mesh, "rows"))
        return at(mesh, us, vs), us, vs
    k = max(1, min(SUBDIVIDE, FINE // max(rows, cols)))
    us, vs = np.linspace(0, 1, cols * k + 1), np.linspace(0, 1, rows * k + 1)
    return at(mesh, us, vs), us, vs


def _cuts(at):
    """fine()'s positions along rows, or columns, at the places `at`: each cell in steps of at most
    1 / FINE of the picture, or into SUBDIVIDE."""
    cuts = [np.linspace(a, b, max(1, min(SUBDIVIDE, math.ceil((b - a) * FINE - 1e-9))), endpoint=False)
            for a, b in zip(at, at[1:])]
    return np.concatenate([*cuts, [1.0]])


def skirted(pin, points, us, vs, size):
    """fine()'s grid with a row or a column more past each edge, its cells there carried straight on
    for SKIRT px or more of an output of `size` px: the pixels a smooth edge lights in part have
    their centre up to half a pixel outside it (services.SURFACE). Returns (points, us, vs)."""
    lines = [np.asarray(vs, dtype=float), np.asarray(us, dtype=float)]
    for axis in (0, 1):
        grid, at = np.moveaxis(points, axis, 0), lines[axis]
        ends = []
        for edge, inner in ((0, 1), (-1, -2)):
            long = np.linalg.norm((through(pin, grid[edge]) - through(pin, grid[inner])) * size, axis=-1)
            on = min(SKIRT / max(float(long.min()), 1e-6), SKIRT_MOST)
            ends.append((grid[edge] + (grid[edge] - grid[inner]) * on, at[edge] + (at[edge] - at[inner]) * on))
        (first, start), (last, stop) = ends
        points = np.moveaxis(np.concatenate([first[None], grid, last[None]]), 0, axis)
        lines[axis] = np.concatenate([[start], at, [stop]])
    return points, lines[1], lines[0]


def sides(pin, points, size):
    """The lines of points that a drawn grid's edges are, left, right, top, bottom, in px of an
    output of `size` px. A bare pin's grid is UNIT_GRID."""
    return [through(pin, line) * size for line in (points[:, 0], points[:, -1], points[0], points[-1])]


def seams(outlines):
    """For each of these surfaces (its sides(), in the order they are drawn) and each of its edges:
    the places in the order of the later ones it meets there. Two surfaces meet at an edge when
    their lines lie on each other, within TOUCH px from end to end, with a surface on either side."""
    out = [[[] for _ in own] for own in outlines]
    if len(outlines) < 2:
        return out
    ends = np.array([[(line[0], line[-1]) for line in own] for own in outlines]).reshape(-1, 2, 2)
    apart = [np.abs(ends[:, None] - other[None]).max(axis=(2, 3)) for other in (ends, ends[:, ::-1])]
    near = np.argwhere(np.minimum(*apart) <= TOUCH)     # the few edges whose ends agree, either way round
    middles = [np.mean([line.mean(axis=0) for line in own], axis=0) for own in outlines]
    for i, j in near.tolist():
        (n, side), (later, its_side) = divmod(i, 4), divmod(j, 4)
        if later <= n or later in out[n][side]:
            continue
        a, b = outlines[n][side], outlines[later][its_side]
        x, y = a[-1] - a[0]
        lies = [x * (m[1] - a[0][1]) - y * (m[0] - a[0][0]) for m in (middles[n], middles[later])]
        if lies[0] * lies[1] < 0 and max(_off(a, b), _off(b, a)) <= TOUCH:
            out[n][side].append(later)
    return out


def _off(points, line):
    """The furthest any of `points` is from the line through the points `line`."""
    start, along = line[:-1], np.diff(line, axis=0)
    from_start = points[:, None] - start
    t = np.clip((from_start * along).sum(-1) / np.maximum((along * along).sum(-1), 1e-12), 0.0, 1.0)
    return float(np.linalg.norm(from_start - t[..., None] * along, axis=-1).min(axis=1).max())


def triangles(pin, points, us, vs):
    """The vertices that draw a grid of points (n, m, 2) in the pin's unit square whose columns
    and rows show the picture at us and vs, through the pin's homography `pin` (unit square ->
    output, frame-relative, +y down): float32 (cells x 6, 6), each vertex its homogeneous clip
    position (x, y, 0, w), so GL interpolates across a triangle linearly in the pin's unit square
    and the pin's perspective holds (an unwarped grid draws exactly as the bare pin), and its
    picture position (u, v)."""
    if (pin @ (0.5, 0.5, 1.0))[2] < 0:
        pin = -pin                              # w > 0 inside the pin, as GL wants
    x, y, w = np.moveaxis(points @ pin[:, :2].T + pin[:, 2], -1, 0)
    u, v = np.meshgrid(us, vs)
    vertex = np.stack([2 * x - w, w - 2 * y, np.zeros_like(w), w, u, v], axis=-1)
    corners = [vertex[:-1, :-1], vertex[:-1, 1:], vertex[1:, 1:], vertex[1:, :-1]]
    cells = np.stack([corners[k] for k in (0, 1, 2, 0, 2, 3)], axis=-2)     # two triangles, across 0-2
    return np.ascontiguousarray(cells.reshape(-1, 6), dtype=np.float32)
