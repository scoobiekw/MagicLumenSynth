"""PROTOTYPE (#25). The Interference module's 1-D spectral table, built on the CPU.

T(delta) = the light's interference colour at path difference delta (nm), as linear Rec.709
RGB scaled so the light's own white (T(0)) has luminance 1. By Wiener-Khinchin this is the
spectrum weighted by the colour-matching functions, times cos(2 pi delta / lambda).
Colour matching: Wyman, Sloan & Shirley (2013) multi-lobe fits to CIE 1931 (spec on #28).
"""
import numpy as np

LAMBDA = np.arange(380.0, 781.0, 1.0)            # nm
XYZ_TO_709 = np.array([[3.2406, -1.5372, -0.4986],
                       [-0.9689, 1.8758, 0.0415],
                       [0.0557, -0.2040, 1.0570]])


def _g(lam, mu, s1, s2):
    s = np.where(lam < mu, s1, s2)
    return np.exp(-0.5 * ((lam - mu) / s) ** 2)


def cmf(lam):
    x = 1.056 * _g(lam, 599.8, 37.9, 31.0) + 0.362 * _g(lam, 442.0, 16.0, 26.7) - 0.065 * _g(lam, 501.1, 20.4, 26.2)
    y = 0.821 * _g(lam, 568.8, 46.9, 40.5) + 0.286 * _g(lam, 530.9, 16.3, 31.1)
    z = 1.217 * _g(lam, 437.0, 11.8, 36.0) + 0.681 * _g(lam, 459.0, 26.0, 13.8)
    return np.stack([x, y, z], axis=1)           # (n, 3)


def planck(lam_nm, kelvin):
    return lam_nm ** -5.0 / np.expm1(1.4388e7 / (lam_nm * kelvin))


def table(kelvin=5200.0, size=4096, max_nm=8000.0):
    """(size, 3) float32 RGB of T(delta) for delta in [0, max_nm]; T(0) has Y = 1."""
    s = planck(LAMBDA, kelvin)
    w = cmf(LAMBDA) * s[:, None]                 # spectrum-weighted XYZ per wavelength
    w /= w[:, 1].sum()                           # white has Y = 1
    rgb_per_lambda = w @ XYZ_TO_709.T            # (n, 3)
    delta = np.linspace(0.0, max_nm, size)
    c = np.cos(2.0 * np.pi * delta[:, None] / LAMBDA[None, :])
    return (c @ rgb_per_lambda).astype(np.float32)


def laser_white(wavelength):
    """Linear Rec.709 colour of one wavelength, luminance 1 (out of gamut: the shader desaturates)."""
    xyz = cmf(np.array([float(wavelength)]))[0]
    return (XYZ_TO_709 @ (xyz / xyz[1])).astype(np.float32)
