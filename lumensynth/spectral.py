"""Colour of light, for the modules that model a Light (Interference).

Colour matching uses the Wyman, Sloan & Shirley (2013) multi-lobe fits to CIE 1931 (within the
variance of the CIE data, with no data file to ship or license); colours are linear Rec.709 on
the D65 display, at their real chromaticity (not balanced to neutral).
"""
import numpy as np

XYZ_TO_709 = np.array([[3.2406, -1.5372, -0.4986],
                       [-0.9689, 1.8758, 0.0415],
                       [0.0557, -0.2040, 1.0570]])


def _lobe(lam, mu, s1, s2):
    s = np.where(lam < mu, s1, s2)
    return np.exp(-0.5 * ((lam - mu) / s) ** 2)


def cmf(lam):
    """CIE 1931 x-bar, y-bar, z-bar at wavelengths `lam` (nm): shape (n, 3)."""
    lam = np.asarray(lam, dtype=float)
    x = 1.056 * _lobe(lam, 599.8, 37.9, 31.0) + 0.362 * _lobe(lam, 442.0, 16.0, 26.7) \
        - 0.065 * _lobe(lam, 501.1, 20.4, 26.2)
    y = 0.821 * _lobe(lam, 568.8, 46.9, 40.5) + 0.286 * _lobe(lam, 530.9, 16.3, 31.1)
    z = 1.217 * _lobe(lam, 437.0, 11.8, 36.0) + 0.681 * _lobe(lam, 459.0, 26.0, 13.8)
    return np.stack([x, y, z], axis=-1)


def line_color(wavelength):
    """Linear Rec.709 colour of one wavelength (nm) with luminance 1. Spectral colours are out
    of the display's range (negative components); the module desaturates its result."""
    xyz = cmf([float(wavelength)])[0]
    return XYZ_TO_709 @ (xyz / xyz[1])
