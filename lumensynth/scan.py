"""Camera-assisted mapping's maths (#341, stage 1 of #309): the calibration patterns a Mapping
shows, the decode of what a camera saw of them, and the solve that turns a surface's four corners
on the camera picture into its corner pin and mesh. Numpy, and OpenCV (in every build, for Camera
In; imported only when needed, so the host runs without it) for the ArUco markers and the local
homographies: the capture loop (#342) shows the patterns and collects the frames, the
calibration pane (#343) asks for the solve.

A **Scan** projects the patterns from one Mapping and captures them from one camera view; its
result is a **Correspondence map**: for each camera pixel, the projector pixel that lit it.

Coordinates are pixels with their centres on whole numbers (OpenCV's): projector pixel x covers
x - 0.5 .. x + 0.5, so a frame-relative output point is (x + 0.5) / width.

The patterns (sequence(), draw()), for a projector W x H:
- white and black, which say where the projector reaches and how bright it is there;
- Gray code columns, then rows, most significant bit first, each followed by its inverse:
  bits(W) + bits(H) pairs, 2 (bits(W) + bits(H)) + 2 frames in all (42 for 1024 x 768, 46 for
  1920 x 1080). Each bit is read as the sign of pattern − inverse, so the room's own light and
  the surface's colour cancel. A Gray code changes one bit between neighbouring columns, so a
  pixel on a stripe's edge, whose bit is a toss-up, is off by at most one projector pixel;
- an ArUco grid (aruco_grid()), the quick first pass that says whether, and roughly where, the
  camera sees the projector.

decode() gives each camera pixel's whole projector column and row and a confidence mask; lookup()
gives sub-pixel projector coordinates at chosen camera points by fitting a homography to the
decoded pixels around each (Moreno and Taubin's local homographies), since the solve needs them
only at a surface's mesh points. solve() is #309's "How it works", step 5.
"""
import math
from dataclasses import dataclass

import numpy as np

from . import mesh as meshes
from . import regions

WHITE, BLACK, GRAY, ARUCO = "white", "black", "gray", "aruco"
AXES = ("x", "y")               # Gray code columns (x: the stripes are vertical), then rows
MIN_RANGE = 0.04                # white − black, in the frames' units (0..1), below which a pixel isn't lit
COARSE_BITS = 4                 # the bits of each axis that must read clearly for a pixel to count
CLEAR = 0.2                     # ... |pattern − inverse| over white − black, for those bits
RADIUS = 6                      # lookup(): camera pixels around a point its homography is fitted to
MIN_PIXELS = 24                 # ... decoded pixels it needs there
OUTLIER = 2.0                   # ... projector px: a decoded pixel this far off the first fit is dropped
MESH_SIZE = 16                  # solve()'s mesh, rows and columns, unless asked otherwise
MESH_MOST = 64                  # ... and its most: lookup() fits one homography per mesh point
SPREAD = 1.5                    # lookup(): camera px the decoded pixels must spread across, each way
ARUCO_DICTIONARY = "DICT_4X4_250"
ARUCO_MARKERS = 250             # ... its markers (ids 0..249)
ARUCO_ACROSS = 6                # aruco_grid()'s markers across (and as many down as fit)
CORNER_IDS = (0, 1, 2, 3)       # printed markers (#343): their ids, a surface's corners in pin order


class ScanError(ValueError):
    """A scan can't be decoded or solved as asked."""


@dataclass(frozen=True)
class Pattern:
    """One frame of a scan: white, black, Gray code `bit` (0: the most significant) of `axis`
    ("x" or "y"), plain or `inverse`, or the ArUco grid."""
    kind: str
    axis: str = ""
    bit: int = 0
    inverse: bool = False

    def __str__(self):
        if self.kind != GRAY:
            return self.kind
        return f"{self.axis}{self.bit}{'~' if self.inverse else ''}"


def bits(n):
    """The Gray code bits that number n columns (or rows)."""
    return max(1, math.ceil(math.log2(n)))


def sequence(size):
    """The patterns of a Gray code scan at `size` (width, height), in the order they are shown:
    white, black, then each column bit and its inverse, then each row bit and its inverse."""
    out = [Pattern(WHITE), Pattern(BLACK)]
    for axis, n in zip(AXES, size):
        for b in range(bits(n)):
            out += [Pattern(GRAY, axis, b), Pattern(GRAY, axis, b, True)]
    return out


def gray(n):
    """Gray codes of the integers in n (an array)."""
    n = np.asarray(n)
    return n ^ (n >> 1)


def draw(pattern, size):
    """A pattern at `size` (width, height): an (height, width) uint8 array, 0 or 255, first row
    the top. A Gray code bit is white where the column's (or row's) code has that bit set."""
    w, h = size
    if pattern.kind == WHITE:
        return np.full((h, w), 255, np.uint8)
    if pattern.kind == BLACK:
        return np.zeros((h, w), np.uint8)
    if pattern.kind == ARUCO:
        return aruco_grid(size)[0]
    if pattern.kind != GRAY:
        raise ScanError(f"no pattern {pattern.kind!r}")
    n = w if pattern.axis == "x" else h
    on = (gray(np.arange(n)) >> (bits(n) - 1 - pattern.bit)) & 1
    if pattern.inverse:
        on = 1 - on
    line = (on * 255).astype(np.uint8)
    return np.broadcast_to(line[None, :] if pattern.axis == "x" else line[:, None], (h, w)).copy()


def aruco_grid(size, across=ARUCO_ACROSS):
    """An ArUco grid at `size`: (the picture, an (height, width) uint8 array, black markers on
    white; {marker id: its four corners in projector px, (4, 2), top-left first, clockwise}).
    Markers are square, `across` of them across, with a marker's width of white between and
    around them, centred."""
    import cv2
    w, h = size
    dictionary = _dictionary()
    side = int(w // (2 * across + 1))
    down = min(int((h - side) // (2 * side)), ARUCO_MARKERS // across)
    if side < 12 or down < 1:
        raise ScanError(f"{w} x {h} is too small for an ArUco grid {across} across")
    img = np.full((h, w), 255, np.uint8)
    x0 = (w - (2 * across - 1) * side) // 2
    y0 = (h - (2 * down - 1) * side) // 2
    corners = {}
    for r in range(down):
        for c in range(across):
            mid = r * across + c
            x, y = x0 + 2 * c * side, y0 + 2 * r * side
            img[y:y + side, x:x + side] = cv2.aruco.generateImageMarker(dictionary, mid, side)
            corners[mid] = np.array([[x - 0.5, y - 0.5], [x + side - 0.5, y - 0.5],
                                     [x + side - 0.5, y + side - 0.5], [x - 0.5, y + side - 0.5]])
    return img, corners


def _dictionary():
    import cv2
    return cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, ARUCO_DICTIONARY))


def marker_sheet(side=400):
    """The printed corner markers (#343): an (side * 2 + margins) square uint8 page, markers
    CORNER_IDS each at its corner of the page, with their corner's number under each, for sticking at a
    surface's corners (each marker's centre marks its corner)."""
    import cv2
    from PIL import Image, ImageDraw, ImageFont

    pad = side // 4
    page = Image.new("L", (2 * side + 3 * pad, 2 * side + 3 * pad + pad), 255)
    d = ImageDraw.Draw(page)
    font = ImageFont.load_default(size=max(10, pad // 2))
    names = ("1 top-left", "2 top-right", "3 bottom-right", "4 bottom-left")
    for (col, row), mid, name in zip(((0, 0), (1, 0), (1, 1), (0, 1)), CORNER_IDS, names):
        x, y = pad + col * (side + pad), pad + row * (side + pad + pad // 2)
        page.paste(Image.fromarray(cv2.aruco.generateImageMarker(_dictionary(), mid, side)), (x, y))
        d.text((x, y + side + 4), f"corner {name}", font=font, fill=0)
    return np.asarray(page)


def find_corners(image):
    """The printed corner markers in a camera picture (luma, uint8 or 0..1): the four corners
    (4, 2) in camera px, in pin order (each marker's centre). Raises ScanError naming the
    markers it can't find."""
    import cv2
    a = np.asarray(image)
    if a.dtype != np.uint8:
        a = np.clip(np.round(a * 255), 0, 255).astype(np.uint8)
    found, ids, _ = cv2.aruco.ArucoDetector(_dictionary()).detectMarkers(a)
    seen = {} if ids is None else {int(i): q.reshape(4, 2).mean(axis=0) for q, i in zip(found, ids.ravel())}
    missing = [n + 1 for n, mid in enumerate(CORNER_IDS) if mid not in seen]
    if missing:
        raise ScanError("can't see the printed marker for corner " + ", ".join(map(str, missing)))
    return np.array([seen[mid] for mid in CORNER_IDS])


@dataclass
class Correspondence:
    """A scan's result, decode()'s: `xy` (camera height, width, 2) int32, the projector column
    and row each camera pixel saw (-1 where `valid` is False); `valid` the confidence mask;
    `contrast` white − black at each pixel; `size` the projector's (width, height)."""
    xy: np.ndarray
    valid: np.ndarray
    contrast: np.ndarray
    size: tuple

    @property
    def camera_size(self):
        return self.valid.shape[1], self.valid.shape[0]

    def coverage(self):
        """The share of the camera picture the projector was decoded in."""
        return float(self.valid.mean())


def coverage(corrs):
    """Which projectors decoded each camera pixel (#363), from several projectors' scans in one
    camera frame (Correspondences of one camera size): (count, which), count (height, width)
    uint8 how many (0: a gap, 2 or more: an overlap), which uint32 a bit per projector, in
    `corrs`' order (at most 32)."""
    corrs = list(corrs)
    if not corrs:
        raise ScanError("no scans to compare")
    if len(corrs) > 32:
        raise ScanError(f"at most 32 projectors at once, not {len(corrs)}")
    shape = corrs[0].valid.shape
    if any(c.valid.shape != shape for c in corrs):
        raise ScanError("the scans are of different camera pictures: scan every projector with the camera where it is now")
    count = np.zeros(shape, np.uint8)
    which = np.zeros(shape, np.uint32)
    for i, c in enumerate(corrs):
        count += c.valid
        which |= c.valid.astype(np.uint32) << np.uint32(i)
    return count, which


def _luma(frame):
    """A captured frame as float32 luma, 0..1: from uint8 or float, grey or RGB(A) (not BGR:
    convert OpenCV's frames first; the bits read the same either way, only the contrast moves)."""
    a = np.asarray(frame)
    scale = 255.0 if a.dtype == np.uint8 else (65535.0 if a.dtype == np.uint16 else 1.0)
    a = a.astype(np.float32) / scale
    if a.ndim == 3:
        a = a[..., :3] @ np.array([0.2126, 0.7152, 0.0722], np.float32) if a.shape[2] >= 3 else a[..., 0]
    return a


def decode(frames, size, min_range=MIN_RANGE, clear=CLEAR):
    """The correspondence map from a scan's captured frames: `frames` maps each Pattern of
    sequence(size) to what the camera saw of it (luma or RGB, not BGR; uint8 or 0..1 floats). A pixel is
    valid where white − black is at least `min_range`, each axis's COARSE_BITS most significant
    bits read clearly (|pattern − inverse| at least `clear` of white − black: a shadow, a
    reflection or a pixel off the projector reads none clearly), and the code is inside the
    projector."""
    try:
        white, black = _luma(frames[Pattern(WHITE)]), _luma(frames[Pattern(BLACK)])
    except KeyError as e:
        raise ScanError(f"the scan has no {e.args[0]} frame") from None
    contrast = white - black
    valid = contrast >= min_range
    xy = np.zeros(contrast.shape + (2,), np.int32)
    for k, (axis, n) in enumerate(zip(AXES, size)):
        code = np.zeros(contrast.shape, np.int32)
        for b in range(bits(n)):
            try:
                plain = _luma(frames[Pattern(GRAY, axis, b)])
                inverse = _luma(frames[Pattern(GRAY, axis, b, True)])
            except KeyError as e:
                raise ScanError(f"the scan has no {e.args[0]} frame") from None
            diff = plain - inverse
            code = (code << 1) | (diff > 0)
            if b < COARSE_BITS:
                valid &= np.abs(diff) >= clear * contrast
        binary = code.copy()                        # Gray to binary: each bit xor the ones above it
        shift = code >> 1
        while shift.any():
            binary ^= shift
            shift >>= 1
        valid &= binary < n
        xy[..., k] = binary
    xy[~valid] = -1
    return Correspondence(xy, valid, contrast, tuple(int(v) for v in size))


def _fit(src, dst):
    """The homography (3x3) taking points src (n, 2) to dst (n, 2), least squares (normalised
    DLT), or None where they don't fix one."""
    import cv2
    h, _ = cv2.findHomography(src.astype(np.float64), dst.astype(np.float64), 0)
    return h


def lookup(corr, points, radius=RADIUS):
    """The projector coordinates (n, 2), sub-pixel, at camera points (n, 2) (camera px): for
    each, a homography fitted from the camera pixels within `radius` to the projector pixels
    they decoded, refitted without any more than OUTLIER px off, and evaluated at the point.
    NaN where fewer than MIN_PIXELS decoded pixels are near it (off the projector, or a hole),
    or they lie nearly on a line (less than SPREAD px across one way). One fit per point, so it
    suits hundreds of points, not a whole picture."""
    pts = np.asarray(points, dtype=float).reshape(-1, 2)
    out = np.full(pts.shape, np.nan)
    width, height = corr.camera_size
    for i, (px, py) in enumerate(pts):
        if not (math.isfinite(px) and math.isfinite(py)):
            continue
        cx, cy = int(round(px)), int(round(py))
        x0, x1 = max(0, cx - radius), min(width, cx + radius + 1)
        y0, y1 = max(0, cy - radius), min(height, cy + radius + 1)
        if x0 >= x1 or y0 >= y1:
            continue
        ok = corr.valid[y0:y1, x0:x1]
        if ok.sum() < MIN_PIXELS:
            continue
        ys, xs = np.nonzero(ok)
        src = np.stack([xs + x0, ys + y0], axis=-1).astype(float)
        if np.linalg.eigvalsh(np.cov(src.T))[0] < SPREAD ** 2:
            continue                                # a sliver, nearly a line: no homography from it
        dst = corr.xy[y0:y1, x0:x1][ok].astype(float)
        h = _fit(src, dst)
        if h is None:
            continue
        keep = np.linalg.norm(meshes.through(h, src) - dst, axis=1) <= OUTLIER
        if keep.sum() < MIN_PIXELS:
            continue
        if not keep.all():
            h = _fit(src[keep], dst[keep])
            if h is None:
                continue
        out[i] = meshes.through(h, np.array([px, py]))
    return out


def _convex(quad):
    """Whether four points make a convex quad, in order round it (either way), with some area."""
    edges = np.roll(quad, -1, axis=0) - quad
    turns = edges[:, 0] * np.roll(edges, -1, axis=0)[:, 1] - edges[:, 1] * np.roll(edges, -1, axis=0)[:, 0]
    return bool(np.isfinite(quad).all() and ((turns > 1e-6).all() or (turns < -1e-6).all()))


def solve(corr, quad, rows=MESH_SIZE, cols=MESH_SIZE, smooth=True):
    """A surface's corner pin and mesh from its four corners on the camera picture (`quad`,
    camera px, in pin order: top-left, top-right, bottom-right, bottom-left), so that, seen from
    the camera, the surface's picture fills that quad as a flat picture would, whatever shape
    the screen under it. Point (u, v) of the pin's unit square is aimed at the quad's homography
    at (u, v); lookup() says which projector pixel lights that camera point.

    Returns {"to": the corner pin, frame-relative; "mesh": {"rows", "cols", "smooth", "points"}
    as mapping.py keeps it}. Raises ScanError where part of the quad wasn't decoded."""
    if not (1 <= rows <= MESH_MOST and 1 <= cols <= MESH_MOST):
        raise ScanError(f"a camera-mapped mesh has 1-{MESH_MOST} rows and columns, not {rows} x {cols}")
    corners = np.asarray(quad, dtype=float).reshape(4, 2)
    if not _convex(corners):
        raise ScanError("the surface's corners on the camera picture are degenerate: they must make a "
                        "convex quad, in order round it")
    h = regions.homography(regions.UNIT, [tuple(p) for p in corners])
    if h is None:
        raise ScanError("the surface's corners on the camera picture are degenerate (three on a line)")
    camera = meshes.through(h, meshes.regular(rows, cols))
    projector = lookup(corr, camera.reshape(-1, 2)).reshape(camera.shape)
    missing = np.isnan(projector).any(axis=-1)
    if missing.any():
        raise ScanError(f"{int(missing.sum())} of the surface's {missing.size} mesh points are outside "
                        "where the scan saw the projector")
    w, h_ = corr.size
    output = (projector + 0.5) / np.array([w, h_], float)            # frame-relative
    to = [[float(x), float(y)] for x, y in (output[0, 0], output[0, -1], output[-1, -1], output[-1, 0])]
    pin = regions.homography(regions.UNIT, [tuple(p) for p in to])
    if pin is None:
        raise ScanError("the solved corner pin is degenerate")
    points = meshes.through(np.linalg.inv(pin), output)
    for r, c, _ in meshes.CORNERS:
        points[r, c] = (float(c != 0), float(r != 0))
    return {"to": to, "mesh": {"rows": rows, "cols": cols, "smooth": bool(smooth),
                               "points": [[float(x), float(y)] for x, y in points.reshape(-1, 2)]}}
