"""The camera's aperture in NumPy: the reference for shaders/Iris.glsl (scoobiekw/MagicLumenSynth#802,
tests/test_lumensynth_iris.py). Not Magic Moire Studio's: it is here with the other references.

Adapted from Stoatworks Labs' work (MIT; THIRD_PARTY_NOTICES.md), Copyright (c) 2026 Stoatworks Labs:
https://github.com/stoatworks-labs/hyacinth @ 2fce194 and https://github.com/stoatworks-labs/gaffer
@ 9c7328f (the shader's header says which parts).

Coordinates are the shader's: +x right, +y up, in radii of the circle of confusion. Angles are
radians from +x towards +y. A CoC is signed, positive in front of focus.
"""
import numpy as np


class Iris:
    """`blades` 3 .. 12 (under 3, round), `curve` 0 straight .. 1 a circle, `turn` radians clockwise
    on screen (at 0 a corner points up). Its area is pi, the unit disc's, whatever its shape."""

    def __init__(self, blades=0, curve=0.0, turn=0.0):
        self.blades = 0 if blades < 3 else min(int(blades), 12)
        self.curve = min(max(float(curve), 0.0), 1.0)
        self.corner = np.pi / 2 - turn
        self.scale, self.inradius = 1.0, 1.0
        if self.blades:
            half = np.pi / self.blades
            self.inradius = np.cos(half)
            # area at circumradius 1 = N x integral of edge(off)^2 over 0 .. pi/N, to far more
            # digits than the shader needs
            x, w = np.polynomial.legendre.leggauss(64)
            area = self.blades * np.sum(0.5 * half * w * self._edge(0.5 * half * (x + 1)) ** 2)
            self.scale = float(np.sqrt(np.pi / area))

    def _edge(self, off):
        """The boundary's distance at circumradius 1, `off` radians from the nearest edge's normal."""
        c = self.curve
        return ((1 - c) * self.inradius + c) / ((1 - c) * np.cos(off) + c)

    def _off(self, angle):
        step = 2 * np.pi / self.blades
        return np.mod(np.asarray(angle) - self.corner, step) - step / 2

    def radius(self, angle):
        """The boundary's distance from the centre towards `angle`, behind focus."""
        if not self.blades:
            return np.ones_like(np.asarray(angle, float))
        return self.scale * self._edge(self._off(angle))

    def sd(self, x, y):
        """Signed distance at (x, y), negative inside, as it shows behind focus: the half planes of
        the blades' edges (their maximum) mixed with the circle by the curve."""
        x, y = np.asarray(x, float), np.asarray(y, float)
        r = np.hypot(x, y)
        if not self.blades:
            return r - 1.0
        normals = self.corner + (2 * np.arange(self.blades) + 1) * np.pi / self.blades
        across = np.max(x[..., None] * np.cos(normals) + y[..., None] * np.sin(normals), axis=-1) / self.scale
        poly = across - self.inradius
        return self.scale * (poly + (r / self.scale - 1.0 - poly) * self.curve)

    def scatter_radius(self, angle, coc):
        """A source towards `angle` from a pixel, with a CoC of `coc`, reaches the pixel when it is
        nearer than |coc| x this (the pixel lies the other way; in front the aperture is turned round)."""
        return self.radius(np.where(np.asarray(coc) > 0, angle, np.asarray(angle) + np.pi))

    def spiral_radius(self, angle):
        """How far a gather places its samples towards `angle`: either side of focus."""
        return np.maximum(self.radius(angle), self.radius(np.asarray(angle) + np.pi))


def flip(x, y, coc):
    """(x, y) as the disc of a point with this CoC shows it: turned half round in front of focus."""
    sign = np.where(np.asarray(coc) > 0, -1.0, 1.0)
    return sign * x, sign * y
