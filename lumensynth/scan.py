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
    from PIL import Image
    from PIL import ImageDraw
    from PIL import ImageFont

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


def near(mask, radius):
    """The pixels within `radius` px of `mask`'s (bool, (rows, cols))."""
    import cv2
    if radius <= 0:
        return np.array(mask, bool)
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * radius + 1, 2 * radius + 1))
    return cv2.dilate(np.ascontiguousarray(mask, np.uint8), disc).astype(bool)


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


def solve(corr, quad, rows=MESH_SIZE, cols=MESH_SIZE, smooth=True, region=None):
    """A surface's corner pin and mesh from its four corners on the camera picture (`quad`,
    camera px, in pin order: top-left, top-right, bottom-right, bottom-left), so that, seen from
    the camera, the surface's picture fills that quad as a flat picture would, whatever shape
    the screen under it. Point (u, v) of the pin's unit square is aimed at the quad's homography
    at (u, v); lookup() says which projector pixel lights that camera point.

    Returns {"to": the corner pin, frame-relative; "mesh": {"rows", "cols", "smooth", "points"}
    as mapping.py keeps it}. With `region` (u0, v0, u1, v1), only that rectangle of the quad's
    (u, v) (one projector's share of a picture several projectors show, #364): the pin's unit
    square is aimed at it. Raises ScanError where part of the quad wasn't decoded."""
    if not (1 <= rows <= MESH_MOST and 1 <= cols <= MESH_MOST):
        raise ScanError(f"a camera-mapped mesh has 1-{MESH_MOST} rows and columns, not {rows} x {cols}")
    corners = np.asarray(quad, dtype=float).reshape(4, 2)
    if not _convex(corners):
        raise ScanError("the surface's corners on the camera picture are degenerate: they must make a "
                        "convex quad, in order round it")
    h = regions.homography(regions.UNIT, [tuple(p) for p in corners])
    if h is None:
        raise ScanError("the surface's corners on the camera picture are degenerate (three on a line)")
    grid = meshes.regular(rows, cols)
    if region is not None:
        u0, v0, u1, v1 = (float(v) for v in region)
        if not (0 <= u0 < u1 <= 1 and 0 <= v0 < v1 <= 1):
            raise ScanError(f"a share of the picture is a rectangle inside 0..1, not {region!r}")
        grid = grid * np.array([u1 - u0, v1 - v0]) + np.array([u0, v0])
    camera = meshes.through(h, grid)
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


SPAN_CELLS = 128                # span(): the (u, v) grid a projector's share of a target is found on
SPAN_LEAST = 4                  # ... and the fewest cells across and down a share may have
LOOKUP_RADIUS = 6               # lookup()'s, in camera px: span() keeps that far inside the decoded part


def _largest_rectangle(cover):
    """The largest all-True axis-aligned rectangle of a bool (rows, cols) array: (r0, c0, r1,
    c1), r1 and c1 one past its last, or None."""
    rows, cols = cover.shape
    heights = np.zeros(cols, int)
    best, area = None, 0
    for r in range(rows):
        heights = np.where(cover[r], heights + 1, 0)
        stack = []                              # columns with rising heights
        for c in range(cols + 1):
            hgt = heights[c] if c < cols else 0
            start = c
            while stack and stack[-1][1] >= hgt:
                start, top = stack.pop()
                if top * (c - start) > area:
                    area, best = top * (c - start), (r - top + 1, start, r + 1, c)
            stack.append((start, hgt))
    return best


def span(corr, quad, cells=SPAN_CELLS):
    """A projector's share of a target (#364): the largest axis-aligned rectangle (u0, v0, u1,
    v1) of the target quad's (u, v) (`quad` camera px in pin order, as solve's) that its scan
    decoded all over, LOOKUP_RADIUS px inside the decoded part's edges so lookup() finds every
    point of it; None where it covers too little of the target (SPAN_LEAST cells each way)."""
    import cv2
    corners = np.asarray(quad, dtype=float).reshape(4, 2)
    h = regions.homography(regions.UNIT, [tuple(p) for p in corners])
    if h is None or not _convex(corners):
        raise ScanError("the target's corners on the camera picture are degenerate: they must make a "
                        "convex quad, in order round it")
    k = 2 * LOOKUP_RADIUS + 1
    inner = cv2.erode(corr.valid.astype(np.uint8), np.ones((k, k), np.uint8), borderValue=0) > 0
    centres = (np.arange(cells) + 0.5) / cells
    us, vs = np.meshgrid(centres, centres)
    at = meshes.through(h, np.stack([us, vs], axis=-1))
    xs, ys = np.round(at[..., 0]).astype(int), np.round(at[..., 1]).astype(int)
    hgt, wid = inner.shape
    inside = (xs >= 0) & (ys >= 0) & (xs < wid) & (ys < hgt)
    cover = np.zeros(inside.shape, bool)
    cover[inside] = inner[ys[inside], xs[inside]]
    best = _largest_rectangle(cover)
    if best is None or best[2] - best[0] < SPAN_LEAST or best[3] - best[1] < SPAN_LEAST:
        return None
    r0, c0, r1, c1 = best
    edge = lambda i, first: (0.0 if first else 1.0) if i in (0, cells) else (i + (0.5 if first else -0.5)) / cells   # noqa: E731
    return (edge(c0, True), edge(r0, True), edge(c1, False), edge(r1, False))


SOFT_CHECK = 128                # soft_sums(): sample points each way over the target
SOFT_TOLERANCE = 0.02           # ... how far from 1 their sum may be where the target is lit


def soft_sums(spans, soft, cells=SOFT_CHECK):
    """How far separable soft edges (`soft` {key: [l, r, t, b]}, straight ramps over each one's
    share `spans` {key: (u0, v0, u1, v1)}) are from summing to 1, the most, over the points of
    the target some share covers: 0 where soft edges describe every overlap."""
    u = (np.arange(cells) + 0.5) / cells
    uu, vv = np.meshgrid(u, u)
    total, lit = np.zeros_like(uu), np.zeros(uu.shape, bool)
    for key, (u0, v0, u1, v1) in spans.items():
        x, y = (uu - u0) / (u1 - u0), (vv - v0) / (v1 - v0)
        inside = (x >= 0) & (x <= 1) & (y >= 0) & (y <= 1)
        f = np.ones_like(uu)
        for d, w in ((x, soft[key][0]), (1 - x, soft[key][1]), (y, soft[key][2]), (1 - y, soft[key][3])):
            if w > 0:
                f *= np.clip(d / w, 0.0, 1.0)
        total += np.where(inside, f, 0.0)
        lit |= inside
    return float(np.abs(total[lit] - 1.0).max()) if lit.any() else 0.0


def across(corrs, quad, rows=MESH_SIZE, cols=MESH_SIZE, smooth=True, blend="auto"):
    """One target across several projectors (#364, stage 2 of #309): `corrs` {projector key:
    its Correspondence, all of one camera picture}, `quad` the target's corners on that picture.
    For each projector that covers some of it: its share of the picture (span(), a surface's
    input region "from"), the corner pin and mesh that aim that share at its part of the target
    (solve() with the region), and soft edges [left, right, top, bottom] where its share
    overlaps a neighbour's in a straight band: the band's width as a share of each one's region,
    so both blend over the same part of the picture and add up to 1 through the blend curve.
    Where soft edges can't describe the overlaps (they wouldn't add up to 1 everywhere: three
    shares over one point off a grid, a share overlapping only part of a neighbour's side), or
    `blend` is "map", there are none and "blend" says "map": blend_weights() gives each Mapping
    a blend map for them (#365); "soft" keeps soft edges whatever. Returns {"surfaces": {key:
    {"span", "from", "to", "mesh", "soft"}}, "blend": "soft" | "map" | None (no overlap),
    "overlaps": [[key, key], ...], "outside": [keys that cover too little of it], "warnings":
    [text]}. Raises ScanError (a degenerate quad, scans of different camera pictures, or no
    projector covering it)."""
    if blend not in ("auto", "soft", "map"):
        raise ScanError(f"blend is auto, soft or map, not {blend!r}")
    if len({c.valid.shape for c in corrs.values()}) > 1:
        raise ScanError("the scans are of different camera pictures: scan every projector with the camera where it is now")
    spans, outside = {}, []
    for key, corr in corrs.items():
        got = span(corr, quad)
        (outside.append(key) if got is None else spans.__setitem__(key, got))
    if not spans:
        raise ScanError("no projector covers the target: is it on the camera picture where the projectors light?")
    soft = {k: [0.0, 0.0, 0.0, 0.0] for k in spans}
    warnings = []
    for a, (au0, av0, au1, av1) in spans.items():
        aw, ah = au1 - au0, av1 - av0
        for b, (bu0, bv0, bu1, bv1) in spans.items():
            if a == b:
                continue
            across_ = min(au1, bu1) - max(au0, bu0)          # how much they share across, and down
            down = min(av1, bv1) - max(av0, bv0)
            if across_ <= 0 or down <= 0:
                continue
            if down >= 0.5 * ah and bu0 > au0 and bu1 > au1:          # b on a's right
                soft[a][1] = max(soft[a][1], across_ / aw)
            if down >= 0.5 * ah and bu0 < au0 and bu1 < au1:          # on its left
                soft[a][0] = max(soft[a][0], across_ / aw)
            if across_ >= 0.5 * aw and bv0 > av0 and bv1 > av1:       # below it
                soft[a][3] = max(soft[a][3], down / ah)
            if across_ >= 0.5 * aw and bv0 < av0 and bv1 < av1:       # above it
                soft[a][2] = max(soft[a][2], down / ah)
    from .mapping import SOFT_MOST
    overlaps = [[a, b] for i, (a, sa) in enumerate(spans.items()) for b, sb in list(spans.items())[i + 1:]
                if min(sa[2], sb[2]) > max(sa[0], sb[0]) and min(sa[3], sb[3]) > max(sa[1], sb[1])]
    clamped = {k: [min(e, SOFT_MOST) for e in v] for k, v in soft.items()}
    mode = None
    if overlaps:
        mode = blend if blend != "auto" else ("soft" if soft_sums(spans, clamped) <= SOFT_TOLERANCE else "map")
    out = {}
    for key, (u0, v0, u1, v1) in spans.items():
        edges = soft[key] if mode == "soft" else [0.0] * 4
        if any(e > SOFT_MOST for e in edges):
            warnings.append(f"{key}: an overlap wider than half its share; its soft edge stops at half, so the blend there won't add up to 1")
            edges = [min(e, SOFT_MOST) for e in edges]
        solved = solve(corrs[key], quad, rows, cols, smooth, region=(u0, v0, u1, v1))
        out[key] = {"span": [u0, v0, u1, v1], "from": [[u0, v0], [u1, v0], [u1, v1], [u0, v1]],
                    "to": solved["to"], "mesh": solved["mesh"], "soft": [round(e, 6) for e in edges]}
    return {"surfaces": out, "blend": mode, "overlaps": overlaps, "outside": outside, "warnings": warnings}


BLEND_CLEAN = 3                 # blend_weights(): camera px, the opening that drops specks from a projector's part
BLEND_FILL = 6                  # ... passes that carry weights into blend map cells the camera saw none of
BLEND_SMOOTH = 1.0              # ... cells, the smoothing over each projector's lit part


def blend_weights(corrs, outlines, mapping_of, sizes, most=1024):
    """Blend maps from a scan set (#365, Raskar et al.): `corrs` {projector key: Correspondence,
    one camera picture, projector px of its Mapping's whole output}, `outlines` {key: [polygons
    (frame-relative, its Mapping's output) where it shows the picture]}, `mapping_of` {key:
    Mapping id}, `sizes` {Mapping id: (width, height)}. Each camera pixel a projector lights
    inside its outlines gets that projector's distance to the edge of its part (camera px),
    over the sum of every projector's there: so the weights over one camera point sum to 1. They
    go back to each projector's own pixels through its correspondences: {Mapping id: weights
    (rows, cols) float32 0..1, top row first, over its whole output, at most `most` px each way}.
    1 where no other projector reaches, and where the camera saw nothing. Raises ScanError."""
    import cv2
    if len({c.valid.shape for c in corrs.values()}) > 1:
        raise ScanError("the scans are of different camera pictures: scan every projector with the camera where it is now")
    grids = {}
    for mid, (w, h) in sizes.items():
        s = min(1.0, most / max(w, h))
        grids[mid] = (max(1, round(w * s)), max(1, round(h * s)))
    kernel = np.ones((BLEND_CLEAN, BLEND_CLEAN), np.uint8)
    parts, dist = {}, {}
    for key, corr in corrs.items():
        cols, rows = grids[mapping_of[key]]
        lit = np.zeros((rows, cols), np.uint8)
        for poly in outlines.get(key, []):
            if len(poly) >= 3:
                cv2.fillPoly(lit, [np.round(np.asarray(poly, np.float64) * (cols, rows) * 16).astype(np.int32)], 1,
                             lineType=cv2.LINE_8, shift=4)
        w, h = corr.size
        cx = np.clip(((corr.xy[..., 0] + 0.5) / w * cols).astype(np.int64), 0, cols - 1)
        cy = np.clip(((corr.xy[..., 1] + 0.5) / h * rows).astype(np.int64), 0, rows - 1)
        part = (corr.valid & (lit[cy, cx] > 0)).astype(np.uint8)
        part = cv2.morphologyEx(part, cv2.MORPH_OPEN, kernel)
        parts[key] = (part > 0, cx, cy, lit > 0)
        dist[key] = cv2.distanceTransform(part, cv2.DIST_L2, 5)
    total = np.sum(list(dist.values()), axis=0)
    out = {mid: [np.zeros(g[::-1]), np.zeros(g[::-1]), np.zeros(g[::-1], bool)] for mid, g in grids.items()
           if mid in mapping_of.values()}
    for key, (part, cx, cy, lit) in parts.items():
        acc, cnt, lit_all = out[mapping_of[key]]
        wgt = np.where(part, dist[key] / np.maximum(total, 1e-9), 0.0)
        at = (cy[part] * acc.shape[1] + cx[part]).ravel()
        acc += np.bincount(at, wgt[part].ravel(), acc.size).reshape(acc.shape)
        cnt += np.bincount(at, None, acc.size).reshape(acc.shape)
        lit_all |= lit
    maps = {}
    for mid, (acc, cnt, lit) in out.items():
        seen = cnt > 0
        weight = np.where(seen, acc / np.maximum(cnt, 1), 1.0)
        known = seen.astype(np.float64)
        for _ in range(BLEND_FILL):                 # carry weights into lit cells between camera samples
            todo = lit & (known == 0)
            if not todo.any():
                break
            a = cv2.blur(weight * known, (3, 3), borderType=cv2.BORDER_REPLICATE)
            n = cv2.blur(known, (3, 3), borderType=cv2.BORDER_REPLICATE)
            grow = todo & (n > 0)
            weight[grow] = a[grow] / n[grow]
            known[grow] = 1.0
        weight[lit & (known == 0)] = 1.0           # out of the camera's sight: no overlap known
        m = lit.astype(np.float64)                  # smoothed within the lit part, so its edge keeps its weight
        a = cv2.GaussianBlur(weight * m, (0, 0), BLEND_SMOOTH)
        n = cv2.GaussianBlur(m, (0, 0), BLEND_SMOOTH)
        weight = np.where(lit & (n > 1e-6), a / np.maximum(n, 1e-6), np.where(lit, weight, 1.0))
        maps[mid] = np.clip(weight, 0.0, 1.0).astype(np.float32)
    return maps
