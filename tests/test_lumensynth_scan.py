"""Camera-assisted mapping's maths (#341, stage 1 of #309): the patterns, the decode and the
solve, on rendered stand-ins: a synthetic projector lights a synthetic surface (curved), seen by
a synthetic camera from elsewhere, with blur, noise, room light and an uneven surface colour."""
import cv2
import numpy as np
import pytest

from lumensynth import mapping
from lumensynth import mesh as meshes
from lumensynth import regions
from lumensynth import scan

PROJECTOR = (1024, 768)
CAMERA = (1280, 960)


class World:
    """A projector at the origin looking down +z (OpenCV's axes: +x right, +y down), a screen
    z = depth + bow·x² (bow 0: flat), and a camera off to one side, aimed at the screen's middle."""

    def __init__(self, bow=0.12, depth=3.0, camera_at=(0.6, -0.3, 0.2)):
        self.bow, self.depth = bow, depth
        w, h = PROJECTOR
        self.kp = np.array([[1150.0, 0, (w - 1) / 2], [0, 1150.0, (h - 1) / 2], [0, 0, 1]])
        cw, ch = CAMERA
        self.kc = np.array([[1350.0, 0, (cw - 1) / 2], [0, 1350.0, (ch - 1) / 2], [0, 0, 1]])
        self.c = np.array(camera_at, float)
        forward = np.array([0, 0, depth]) - self.c
        forward /= np.linalg.norm(forward)
        right = np.cross([0, 1, 0], forward)
        right /= np.linalg.norm(right)
        down = np.cross(forward, right)
        self.r = np.stack([right, down, forward])           # world -> camera
        self.maps = self._camera_to_projector()

    def _hit(self, o, d):
        """Where rays o + t d (d: (..., 3)) meet the screen."""
        a = self.bow * d[..., 0] ** 2
        b = 2 * self.bow * o[..., 0] * d[..., 0] - d[..., 2]
        c = self.depth + self.bow * o[..., 0] ** 2 - o[..., 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            disc = np.sqrt(np.maximum(b * b - 4 * a * c, 0))
            t = np.where(np.abs(a) > 1e-12, (-b - disc) / (2 * a), -c / b)
            t = np.where(t > 0, t, (-b + disc) / (2 * np.where(np.abs(a) > 1e-12, a, 1)))
        return o + t[..., None] * d

    def camera_rays(self, px):
        d = np.concatenate([px, np.ones(px.shape[:-1] + (1,))], axis=-1) @ np.linalg.inv(self.kc).T
        return self._hit(np.broadcast_to(self.c, d.shape), d @ self.r)

    def to_projector(self, world):
        p = world @ self.kp.T
        return p[..., :2] / p[..., 2:3]

    def to_camera(self, world):
        p = (world - self.c) @ self.r.T @ self.kc.T
        return p[..., :2] / p[..., 2:3]

    def projector_to_camera(self, px):
        d = np.concatenate([px, np.ones(px.shape[:-1] + (1,))], axis=-1) @ np.linalg.inv(self.kp).T
        return self.to_camera(self._hit(np.zeros_like(d), d))

    def _camera_to_projector(self):
        cw, ch = CAMERA
        xs, ys = np.meshgrid(np.arange(cw, dtype=float), np.arange(ch, dtype=float))
        p = self.to_projector(self.camera_rays(np.stack([xs, ys], axis=-1)))
        return p[..., 0].astype(np.float32), p[..., 1].astype(np.float32)

    def capture(self, picture, rng):
        """What the camera sees of the projector showing `picture` (uint8): uint8 luma."""
        light = cv2.remap(picture.astype(np.float32) / 255, *self.maps, cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        cw, ch = CAMERA
        xs, ys = np.meshgrid(np.linspace(0, 1, cw), np.linspace(0, 1, ch))
        albedo = 0.55 + 0.3 * np.sin(3 * xs + 1) * np.cos(2 * ys)
        seen = albedo * (0.03 + 0.75 * light) + 0.08 * (1 - 0.5 * ys)        # projector black, room light
        seen = cv2.GaussianBlur(seen.astype(np.float32), (0, 0), 0.7)
        seen += rng.normal(0, 0.01, seen.shape)
        return np.clip(np.round(seen * 255), 0, 255).astype(np.uint8)

    def scan(self, seed=1):
        rng = np.random.default_rng(seed)
        frames = {p: self.capture(scan.draw(p, PROJECTOR), rng) for p in scan.sequence(PROJECTOR)}
        return scan.decode(frames, PROJECTOR)


@pytest.fixture(scope="module")
def curved():
    world = World()
    return world, world.scan()


def test_sequence_has_white_black_and_each_bit_with_its_inverse():
    patterns = scan.sequence((1920, 1080))
    assert len(patterns) == 46
    assert patterns[:2] == [scan.Pattern(scan.WHITE), scan.Pattern(scan.BLACK)]
    assert len(scan.sequence(PROJECTOR)) == 2 * (10 + 10) + 2
    assert str(patterns[3]) == "x0~"


def test_gray_code_bits_and_inverses():
    size = (1920, 1080)
    columns = np.zeros(size[0], int)
    for b in range(scan.bits(size[0])):
        plain = scan.draw(scan.Pattern(scan.GRAY, "x", b), size)
        inverse = scan.draw(scan.Pattern(scan.GRAY, "x", b, True), size)
        assert plain.shape == (1080, 1920)
        assert (plain.astype(int) + inverse == 255).all()
        assert (plain == plain[:1]).all()                       # vertical stripes
        columns = (columns << 1) | (plain[0] > 0)
    assert (np.diff(columns) != 0).all()
    assert all(bin(int(v)).count("1") == 1 for v in columns[1:] ^ columns[:-1])     # one bit apart
    rows = scan.draw(scan.Pattern(scan.GRAY, "y", 0), size)
    assert (rows == rows[:, :1]).all()


def test_decode_of_the_patterns_themselves_is_exact():
    size = (300, 200)
    frames = {p: scan.draw(p, size) for p in scan.sequence(size)}
    corr = scan.decode(frames, size)
    assert corr.valid.all()
    xs, ys = np.meshgrid(np.arange(300), np.arange(200))
    assert (corr.xy[..., 0] == xs).all() and (corr.xy[..., 1] == ys).all()


def test_decode_needs_every_frame():
    size = (64, 32)
    frames = {p: scan.draw(p, size) for p in scan.sequence(size)[:-1]}
    with pytest.raises(scan.ScanError, match="y4~"):
        scan.decode(frames, size)


def test_decode_marks_unlit_pixels_invalid(curved):
    world, corr = curved
    def inside(margin):
        x, y = world.maps
        return ((x >= -margin) & (x <= PROJECTOR[0] - 1 + margin)
                & (y >= -margin) & (y <= PROJECTOR[1] - 1 + margin))

    assert 0.3 < corr.coverage() < 0.98
    assert not (corr.valid & ~inside(2.0)).any()        # nothing decoded off the projector (blur aside)
    inside = inside(0.0)
    assert corr.valid[inside].mean() > 0.97
    assert (corr.xy[~corr.valid] == -1).all()
    truth = np.stack(world.maps, axis=-1)[corr.valid]
    assert np.percentile(np.abs(corr.xy[corr.valid] - truth).max(axis=-1), 99) <= 1.5


def test_lookup_recovers_projector_coordinates_within_half_a_pixel(curved):
    world, corr = curved
    rng = np.random.default_rng(7)
    eroded = cv2.erode(corr.valid.astype(np.uint8), np.ones((2 * scan.RADIUS + 1,) * 2, np.uint8)) > 0
    ys, xs = np.nonzero(eroded)
    pick = rng.choice(len(xs), 1500, replace=False)
    points = np.stack([xs[pick] + rng.uniform(-0.5, 0.5, 1500), ys[pick] + rng.uniform(-0.5, 0.5, 1500)], -1)
    found = scan.lookup(corr, points)
    truth = world.to_projector(world.camera_rays(points))
    error = np.linalg.norm(found - truth, axis=-1)
    assert not np.isnan(error).any()
    assert np.median(error) < 0.5
    assert np.percentile(error, 95) < 1.0


def test_lookup_off_the_projector_is_nan(curved):
    _, corr = curved
    assert np.isnan(scan.lookup(corr, [[2.0, 2.0], [-50.0, 10.0]])).all()


def _target(world):
    """A surface's corners on the camera picture: where four points of the screen are seen."""
    corners = np.array([[-0.36, -0.26], [0.38, -0.27], [0.35, 0.25], [-0.37, 0.27]])     # x / z, y / z from the projector
    d = np.concatenate([corners, np.ones((4, 1))], axis=1)
    on_screen = world._hit(np.zeros((4, 3)), d)
    return world.to_camera(on_screen)


def test_solve_straightens_a_curved_screen_from_the_camera(curved):
    world, corr = curved
    quad = _target(world)
    solved = scan.solve(corr, quad)
    surface = mapping._surface({"id": "surface1", "to": solved["to"], "mesh": solved["mesh"]})
    assert surface["mesh"]["rows"] == surface["mesh"]["cols"] == scan.MESH_SIZE
    # the picture's grid, finer than the mesh, through the pin and mesh onto the projector, onto
    # the screen and into the camera: it lands on the target quad's grid
    us = np.linspace(0, 1, 49)
    on_pin = meshes.at(surface["mesh"], us, us)
    pin = regions.homography(regions.UNIT, surface["to"])
    projector = meshes.through(pin, on_pin) * np.array(PROJECTOR) - 0.5
    seen = world.projector_to_camera(projector)
    wanted = meshes.through(regions.homography(regions.UNIT, [tuple(p) for p in quad]), meshes.regular(48, 48))
    error = np.linalg.norm(seen - wanted, axis=-1)
    assert error.max() < 1.0, error.max()
    # and a plain corner pin (no mesh) would not have done it: the screen is curved
    flat = world.projector_to_camera(meshes.through(pin, meshes.regular(48, 48)) * np.array(PROJECTOR) - 0.5)
    assert np.linalg.norm(flat - wanted, axis=-1).max() > 10


def test_solve_on_a_flat_screen_needs_no_bend():
    world = World(bow=0.0, camera_at=(-0.5, 0.2, 0.1))
    corr = world.scan(seed=3)
    solved = scan.solve(corr, _target(world), rows=4, cols=4)
    points = np.asarray(solved["mesh"]["points"])
    assert np.abs(points - meshes.regular(4, 4).reshape(-1, 2)).max() < 0.002     # a flat screen: the pin alone


def test_solve_refuses_a_quad_outside_the_scan(curved):
    _, corr = curved
    with pytest.raises(scan.ScanError, match="outside"):
        scan.solve(corr, [[1, 1], [600, 1], [600, 400], [1, 400]])
    with pytest.raises(scan.ScanError, match="degenerate"):
        scan.solve(corr, [[1, 1], [2, 2], [3, 3], [1, 400]])


def test_aruco_grid_is_found_where_it_says():
    size = (1280, 720)
    img, corners = scan.aruco_grid(size)
    assert img.shape == (720, 1280) and len(corners) >= 12
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, scan.ARUCO_DICTIONARY))
    found, ids, _ = cv2.aruco.ArucoDetector(dictionary).detectMarkers(img)
    assert sorted(int(i) for i in ids.ravel()) == sorted(corners)
    for quad, mid in zip(found, ids.ravel()):
        assert np.abs(quad.reshape(4, 2) - corners[int(mid)]).max() < 1.0
    assert (scan.draw(scan.Pattern(scan.ARUCO), size) == img).all()


def test_aruco_grid_fits_tall_and_short_outputs():
    img, corners = scan.aruco_grid((1080, 1920))                # a portrait projector
    assert img.shape == (1920, 1080) and max(corners) < scan.ARUCO_MARKERS
    with pytest.raises(scan.ScanError, match="too small"):
        scan.aruco_grid((3840, 60))


def test_lookup_skips_a_sliver_of_coverage():
    size = (64, 64)
    xy = np.full((40, 40, 2), -1, np.int32)
    valid = np.zeros((40, 40), bool)
    valid[20, :] = True                                         # one row of camera pixels decoded
    xy[20, :, 0], xy[20, :, 1] = np.arange(40), 20
    corr = scan.Correspondence(xy, valid, valid.astype(np.float32), size)
    assert np.isnan(scan.lookup(corr, [[20.0, 20.0]])).all()


def test_solve_caps_the_mesh(curved):
    world, corr = curved
    with pytest.raises(scan.ScanError, match="rows and columns"):
        scan.solve(corr, _target(world), rows=scan.MESH_MOST + 1)


def test_coverage_finds_three_projectors_overlaps_and_a_gap():
    # #363: three projectors in a row, 15 % overlaps between the first two, a gap before the third
    h, w = 40, 300
    spans = [(0, 115), (100, 215), (230, 300)]
    corrs = []
    for x0, x1 in spans:
        valid = np.zeros((h, w), bool)
        valid[:, x0:x1] = True
        corrs.append(scan.Correspondence(np.zeros((h, w, 2), np.int32), valid, np.ones((h, w), np.float32), (100, 40)))
    count, which = scan.coverage(corrs)
    assert (count[:, 100:115] == 2).all() and (which[:, 100:115] == 0b011).all()
    assert (count[:, 215:230] == 0).all()                         # the gap
    assert (which[:, 230:] == 0b100).all() and (count == 2).sum() == 15 * h
    with pytest.raises(scan.ScanError, match="different camera"):
        scan.coverage([corrs[0], scan.Correspondence(np.zeros((5, 5, 2), np.int32), np.ones((5, 5), bool),
                                                     np.ones((5, 5), np.float32), (5, 5))])
