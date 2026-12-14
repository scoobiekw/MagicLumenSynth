"""A rendered stand-in for camera mapping with several projectors (#364): a screen (z = depth + bow
x², curved left to right), projectors each with its own place, aim and resolution, and one camera.
Its correspondences are exact (each camera pixel's projector pixel, rounded as a decode gives
them): decode's own accuracy is test_lumensynth_scan.py's."""
import numpy as np

from lumensynth import scan


def _turn(yaw, pitch):
    """World -> device rotation for a device aimed `yaw` right and `pitch` down (degrees)."""
    a, b = np.radians(yaw), np.radians(pitch)
    ry = np.array([[np.cos(a), 0, -np.sin(a)], [0, 1, 0], [np.sin(a), 0, np.cos(a)]])
    rx = np.array([[1, 0, 0], [0, np.cos(b), -np.sin(b)], [0, np.sin(b), np.cos(b)]])
    return rx @ ry


class Device:
    """A pinhole: `size` (width, height) px, `focal` px, at `at`, aimed by yaw and pitch."""

    def __init__(self, size, focal, at, yaw=0.0, pitch=0.0):
        self.size = tuple(size)
        w, h = size
        self.k = np.array([[focal, 0, (w - 1) / 2], [0, focal, (h - 1) / 2], [0, 0, 1]], float)
        self.c, self.r = np.array(at, float), _turn(yaw, pitch)

    def rays(self, px):
        d = np.concatenate([px, np.ones(px.shape[:-1] + (1,))], axis=-1) @ np.linalg.inv(self.k).T
        return d @ self.r                                   # device -> world

    def project(self, world):
        p = (world - self.c) @ self.r.T @ self.k.T
        with np.errstate(divide="ignore", invalid="ignore"):
            return p[..., :2] / p[..., 2:3], p[..., 2]


class Wall:
    def __init__(self, projectors, camera, bow=0.0, depth=2.0):
        self.projectors, self.camera, self.bow, self.depth = projectors, camera, bow, depth

    def hit(self, o, d):
        a = self.bow * d[..., 0] ** 2
        b = 2 * self.bow * o[..., 0] * d[..., 0] - d[..., 2]
        c = self.depth + self.bow * o[..., 0] ** 2 - o[..., 2]
        with np.errstate(divide="ignore", invalid="ignore"):
            disc = np.sqrt(np.maximum(b * b - 4 * a * c, 0))
            t = np.where(np.abs(a) > 1e-12, (-b - disc) / (2 * a), -c / b)
            t = np.where(t > 0, t, (-b + disc) / (2 * np.where(np.abs(a) > 1e-12, a, 1)))
        return o + t[..., None] * d

    def at(self, x, y):
        """The screen point at x across and y down (world units)."""
        return np.array([x, y, self.depth + self.bow * x * x])

    def to_camera(self, world):
        return self.camera.project(world)[0]

    def projector_to_camera(self, n, px):
        p = self.projectors[n]
        d = p.rays(px)
        return self.to_camera(self.hit(np.broadcast_to(p.c, d.shape), d))

    def correspondence(self, n, offset=(0, 0), output=None):
        """Projector n's Correspondence as a scan gives it: xy its pixel (moved by `offset`, in an
        output of size `output`: a tile of a wider one), valid where it lights the camera pixel."""
        p, cam = self.projectors[n], self.camera
        cw, ch = cam.size
        xs, ys = np.meshgrid(np.arange(cw, dtype=float), np.arange(ch, dtype=float))
        d = cam.rays(np.stack([xs, ys], axis=-1))
        world = self.hit(np.broadcast_to(cam.c, d.shape), d)
        px, z = p.project(world)
        w, h = p.size
        q = np.round(px)
        valid = (z > 0) & (q[..., 0] >= 0) & (q[..., 1] >= 0) & (q[..., 0] < w) & (q[..., 1] < h)
        xy = np.where(valid[..., None], q + np.array(offset), -1).astype(np.int32)
        return scan.Correspondence(xy, valid, valid.astype(np.float32), tuple(output or p.size))
