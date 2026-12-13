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

Between the points, in the pin's unit square, the warp is
- flat: bilinear across each cell, so it folds only at the points and along the lines between;
- smooth: a bicubic patch through the points (uniform Catmull-Rom across and down; at the edges
  the tangent comes from a point mirrored past the end, 2 P0 - P1), so a curve has no corner at
  a point.
Either is drawn as a finer grid of triangles (fine(): up to SUBDIVIDE across each cell, about
FINE across in all), each projected through the pin with its perspective (triangles()), so the
picture is continuous across cells and an unwarped mesh is exactly the bare pin.

Resizing (resample()) fits the new grid's points to the current warp, so a marker stays where it
was: exactly where the new grid can hold the shape (a flat mesh doubled, say), within about a
pixel when it is finer, and as near as the new grid comes otherwise (a flat mesh's fold at a
point can't survive a grid with no line through that point).

Rows and columns go up to MOST each: hand editing uses a few, a camera calibration or a mesh file
(#195) many more. A dense mesh needs no subdividing (fine()).
"""
import numpy as np

MOST = 256          # rows, and columns, a mesh may have
FINE = 64           # a mesh is drawn as about this many cells across (fine())
SUBDIVIDE = 8       # ... with at most this many for each of its own cells
CORNERS = ((0, 0, 1), (0, -1, 2), (-1, -1, 3), (-1, 0, 4))      # (row, col, pin corner n): -1 the last


def regular(rows, cols):
    """The unwarped mesh's points, as an array (rows + 1, cols + 1, 2)."""
    us, vs = np.linspace(0.0, 1.0, cols + 1), np.linspace(0.0, 1.0, rows + 1)
    return np.stack(np.meshgrid(us, vs), axis=-1)


BEND_MOST = 0.5     # an edge's bow, either way, as a share of the pin (bent())


def bent(rows, cols, bows):
    """A mesh's points (as a mesh keeps them) for a curved screen (#307): each edge of the pin's
    unit square bowed into a parabola by its bow (left, right, top, bottom; positive outward, a
    share of the pin), and the middle a Coons patch through the four edges. The top edge, say,
    is (u, −top·4u(1 − u)): its middle `top` above the corners, which stay put. All bows 0: the
    regular grid."""
    left, right, top, bottom = (float(b) for b in bows)
    us, vs = np.meshgrid(np.linspace(0.0, 1.0, cols + 1), np.linspace(0.0, 1.0, rows + 1))
    hump = lambda t: 4.0 * t * (1.0 - t)                                    # noqa: E731
    # each edge's bulge, outward from the square; the Coons patch adds the two pairs' blends
    # and takes off the corners' bilinear blend, which, with the corners fixed, is the plain grid
    x = us - (1 - us) * left * hump(vs) + us * right * hump(vs)
    y = vs - (1 - vs) * top * hump(us) + vs * bottom * hump(us)
    return [[float(px), float(py)] for px, py in zip(x.ravel(), y.ravel())]


def regular_list(rows, cols):
    """The unwarped mesh's points as a mesh keeps them: [[x, y], ...], row-major."""
    return [[c / cols, r / rows] for r in range(rows + 1) for c in range(cols + 1)]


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


def _weights(cells, ts, smooth):
    return _catmull_rom(cells, ts) if smooth else _linear(cells, ts)


def at(mesh, us, vs):
    """Where the mesh's warp puts the grid points (u, v) for each u in us and v in vs, in the
    pin's unit square: an array (len(vs), len(us), 2). Flat, it is bilinear in each cell; smooth,
    bicubic; either is linear in the points: weights down, the points, weights across."""
    p, smooth = grid(mesh), bool(mesh.get("smooth"))
    wv, wu = _weights(mesh["rows"], vs, smooth), _weights(mesh["cols"], us, smooth)
    return np.stack([wv @ p[..., k] @ wu.T for k in range(2)], axis=-1)


KEEP = 64           # resample() weighs the current grid's own points this much over the rest


def _fit(cells, ts, smooth, kept):
    """The matrix that fits cells + 1 points to values at ts, weighted (`kept`: the weights)."""
    w = np.sqrt(kept)[:, None]
    return np.linalg.pinv(w * _weights(cells, ts, smooth)) * w.T


def resample(mesh, rows, cols):
    """The mesh at rows x cols, keeping its shape: its points' list. The new points are the
    least-squares fit of the new grid's warp to the current one, sampled finely, weighing the
    current grid's own points KEEP times over: a shape the new grid can hold is kept exactly (a
    flat mesh doubled, say), the points placed stay nearly where they were, and otherwise it is
    the nearest the new grid comes. The corners stay the pin's."""
    smooth = bool(mesh.get("smooth"))
    ts, fits = [], []
    for new, old in ((cols, mesh["cols"]), (rows, mesh["rows"])):
        nodes = np.linspace(0, 1, old + 1)
        t = np.union1d(np.linspace(0, 1, 4 * max(new, old) + 1), nodes)
        kept = np.where(np.isclose(t[:, None], nodes[None, :], atol=1e-9).any(axis=1), KEEP, 1.0)
        ts.append(t)
        fits.append(_fit(new, t, smooth, kept))
    current = at(mesh, *ts)
    out = np.stack([fits[1] @ current[..., k] @ fits[0].T for k in range(2)], axis=-1)
    for r, c, _ in CORNERS:
        out[r, c] = (float(c != 0), float(r != 0))
    return [[float(x), float(y)] for x, y in out.reshape(-1, 2)]


def through(h, points):
    """Homography h (3x3) applied to an array of points (..., 2)."""
    p = np.asarray(points, dtype=float)
    q = p @ h[:, :2].T + h[:, 2]
    return q[..., :2] / q[..., 2:3]


def fine(mesh):
    """The grid the mesh is drawn as: (points (n, m, 2) in the pin's unit square, us (m), vs (n)),
    the picture's grid position of each column and row of points: the mesh's own cells cut into
    up to SUBDIVIDE across and down, about FINE in all."""
    rows, cols = mesh["rows"], mesh["cols"]
    k = max(1, min(SUBDIVIDE, FINE // max(rows, cols)))
    us, vs = np.linspace(0, 1, cols * k + 1), np.linspace(0, 1, rows * k + 1)
    return at(mesh, us, vs), us, vs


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
