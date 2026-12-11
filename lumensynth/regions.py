"""Input regions and corner pins: four-corner regions of a frame, and the perspective mapping
(homography) between two of them.

An input region is the part of a picture an Output shows (#64; docs/adr/0004-one-input-region-
for-every-output.md: one idea shared by every Output). It is written once, here, in the form the Mapping's
surfaces keep it: four corners, frame-relative 0..1, origin top-left, +x right, +y down, in the
order top-left, top-right, bottom-right, bottom-left (clockwise on screen). Absent, an Output
shows the whole picture (FULL). The Mapping (mapping.py) uses it for each surface's `from`;
Video Out and Full Screen take it later as an optional instance field.

A corner pin is the same four corners on an output. homography(a, b) is the 3x3 matrix that
maps quad a onto quad b with a true perspective mapping, so straight lines stay straight (no
crease along a diagonal, as two affine triangles leave).
"""
import math

import numpy as np

FULL = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))     # the whole frame
UNIT = FULL                                                 # the unit square, the same corners
REACH = 8.0         # a corner may sit this far outside the frame (off a projector's edge)


class RegionError(ValueError):
    """Not four corners."""


def quad(value, what="a region"):
    """`value` as four (x, y) corners of floats, or raises RegionError. Corners may sit outside
    0..1 (a corner pin past the projector's edge), up to REACH frames away."""
    try:
        points = [(float(x), float(y)) for x, y in value]
    except (TypeError, ValueError):
        raise RegionError(f"{what} is four [x, y] corners, not {value!r}") from None
    if len(points) != 4 or any(isinstance(v, bool) for p in value for v in p):
        raise RegionError(f"{what} is four [x, y] corners, not {value!r}")
    if not all(math.isfinite(v) and -REACH <= v <= 1.0 + REACH for p in points for v in p):
        raise RegionError(f"{what}'s corners lie within {REACH} frames of the frame, not {value!r}")
    return tuple(points)


def as_list(q):
    """A quad as a patch keeps it: [[x, y], ...]."""
    return [[float(x), float(y)] for x, y in q]


def homography(src, dst):
    """The 3x3 matrix H (numpy, row-major) with H (x, y, 1) ~ (x', y', w') mapping each corner
    of quad `src` onto the same corner of `dst` (x = x'/w', y = y'/w'), or None where either quad
    is degenerate (three corners on a line)."""
    a = np.zeros((8, 8))
    b = np.zeros(8)
    for i, ((x, y), (u, v)) in enumerate(zip(src, dst)):
        a[2 * i] = (x, y, 1, 0, 0, 0, -u * x, -u * y)
        a[2 * i + 1] = (0, 0, 0, x, y, 1, -v * x, -v * y)
        b[2 * i], b[2 * i + 1] = u, v
    try:
        h = np.linalg.solve(a, b)
    except np.linalg.LinAlgError:
        return None
    if not np.all(np.isfinite(h)) or np.linalg.cond(a) > 1e12:
        return None
    return np.append(h, 1.0).reshape(3, 3)


def apply(h, point):
    """Where homography `h` maps `point`, (x, y)."""
    x, y, w = h @ np.array([point[0], point[1], 1.0])
    return float(x / w), float(y / w)
