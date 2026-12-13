"""Colour of light, for the modules that model a Light (Interference, Polarizer): the spectral table.

Colour matching uses the Wyman, Sloan & Shirley (2013) multi-lobe fits to CIE 1931 (within the
variance of the CIE data, with no data file to ship or license); colours are linear Rec.709 on
the D65 display, at their real chromaticity (not balanced to neutral).

The interference colour of a Light at path difference delta (nm) is, by Wiener-Khinchin, its
spectrum weighted by the colour-matching functions, times cos(2 pi delta sigma) per wavenumber
sigma = 1/lambda:
    T(delta) = sum_k c_k cos(2 pi delta sigma_k)        c_k: linear Rec.709 of line or sample k
scaled so the Light's own white T(0) has luminance 1. A narrow Light's T has fringes 550 nm
apart under an envelope hundreds of micrometres long (Band's coherence length, Two lines'
synthetic wavelength), too much for any table of T itself. So the table holds the envelope:
    E(delta) = sum_k c_k exp(2 pi i delta (sigma_k - sigma_0)),   T = Re(E exp(2 pi i delta sigma_0))
with the carrier sigma_0 the Light's luminance-weighted mean wavenumber, so E varies only as
fast as the spectrum is wide. |gamma(delta)|, the fringe visibility, is |E|'s luminance.
"""
from dataclasses import dataclass

import numpy as np

XYZ_TO_709 = np.array([[3.2406, -1.5372, -0.4986],
                       [-0.9689, 1.8758, 0.0415],
                       [0.0557, -0.2040, 1.0570]])
LUMA = np.array([0.2126, 0.7152, 0.0722])                   # Rec.709: the Y row of 709 -> XYZ
LIGHTS = ("laser", "two_lines", "band", "white")
TABLE_SIZE = 4096
WHITE_EXTENT_NM = 20000.0       # a white light's fringes are gone well before this (~1-2 um)
BAND_EXTENT = 4.0               # Band's table runs to this many coherence lengths (|gamma| ~ 2^-16)
TAPER = 0.25                    # the last quarter of a non-repeating table eases E to 0: no edge
NUFFT_OVERSAMPLE = 2            # envelope(): the FFT grid is this many times TABLE_SIZE
NUFFT_SPREAD = 12               # envelope(): grid points each side a sample spreads onto (error ~1e-13)
DIRECT_LINES = 8                # envelope(): this many lines or fewer are summed directly (faster)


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


def planck(lam_nm, kelvin):
    """A blackbody's spectral radiance at `lam_nm`, up to a constant (c2 = 1.4388e7 nm K)."""
    return lam_nm ** -5.0 / np.expm1(1.4388e7 / (lam_nm * kelvin))


def band_coherence_length(wavelength, bandwidth):
    """lambda^2 / delta-lambda, nm: where a Band's fringe visibility has fallen to half."""
    return wavelength ** 2 / bandwidth


def spectrum(light, wavelength=550.0, wavelength_2=600.0, bandwidth=40.0, temperature=5200.0):
    """A Light as lines: (wavenumbers 1/nm, (n, 3) linear Rec.709 colours) with luminance
    summing to 1.

    laser      one line.
    two_lines  two lines of equal luminance, so their beat envelope goes fully dark.
    band       Gaussian in wavenumber about 1/wavelength, of a width that puts half visibility
               at the coherence length wavelength^2 / bandwidth: |gamma| = 2^-(delta/Lc)^2.
    white      a Planck blackbody at `temperature` K, 380-780 nm.
    """
    if light == "laser":
        lam, weight = np.array([wavelength]), np.array([1.0])
    elif light == "two_lines":
        lam = np.array([wavelength, wavelength_2])
        weight = 1.0 / cmf(lam)[:, 1]                       # equal luminance
    elif light == "band":
        s = np.sqrt(np.log(2.0) / 2.0) / (np.pi * band_coherence_length(wavelength, bandwidth))
        u = np.linspace(-5.0, 5.0, 401)
        sigma = 1.0 / wavelength + s * u
        keep = sigma > 1.0 / 2000.0
        lam, weight = 1.0 / sigma[keep], np.exp(-0.5 * u[keep] ** 2)
    elif light == "white":
        lam = np.arange(380.0, 780.5, 1.0)
        weight = planck(lam, temperature)
    else:
        raise ValueError(f"unknown Light {light!r}")
    xyz = cmf(lam) * np.asarray(weight, dtype=float)[:, None]
    xyz /= xyz[:, 1].sum()
    return 1.0 / lam, xyz @ XYZ_TO_709.T


@dataclass(frozen=True)
class Table:
    """The spectral table of one Light.

    texels      float32 (2, TABLE_SIZE, 4): row 0 Re E, row 1 Im E, as (r, g, b, luminance),
                texel i at delta = i / (TABLE_SIZE - 1) * extent_nm
    color       the Light's own white T(0), linear Rec.709, luminance 1
    carrier_nm  1 / sigma_0: one fringe of path difference
    extent_nm   the path difference the table spans
    repeats     True: E repeats every extent_nm (Laser, Two lines); False: past extent_nm the
                Light has no fringes left (E = 0)
    """
    texels: np.ndarray
    color: tuple
    carrier_nm: float
    extent_nm: float
    repeats: bool


def envelope(extent_nm, offsets, weights):
    """E(delta) = sum_k weights_k exp(2 pi i delta offsets_k) at the table's TABLE_SIZE deltas,
    0 .. extent_nm: complex (TABLE_SIZE, channels), float64.

    Summed directly, the TABLE_SIZE x n exponentials took ~45 ms with Band's and White's ~400
    samples (scoobiekw/MagicLumenSynth#360), every frame while they were automated. With
    theta_k = 2 pi offsets_k extent_nm / (TABLE_SIZE - 1), E_j = sum_k w_k exp(i j theta_k) is a
    type-1 non-uniform FFT, done here by Gaussian gridding (Greengard & Lee 2004, "Accelerating
    the nonuniform fast Fourier transform", SIAM Review 46): spread each sample onto a uniform
    grid with a Gaussian, take one FFT, and divide out the Gaussian's own transform. About 2 ms,
    within ~1e-13 of the direct sum (tests/test_lumensynth_spectral.py), while each theta_k is well
    inside (-pi, pi): E changes by much less than a cycle a texel, as a table of it must anyway
    (Band and White reach ~0.04 rad). A Light of a few lines (Laser, Two lines) is summed directly."""
    size, m, spread = TABLE_SIZE, NUFFT_OVERSAMPLE * TABLE_SIZE, NUFFT_SPREAD
    theta = 2.0 * np.pi * extent_nm / (size - 1) * np.asarray(offsets, dtype=float)
    weights = np.asarray(weights, dtype=float)
    if len(theta) <= DIRECT_LINES:
        return np.exp(1j * np.outer(np.arange(size), theta)) @ weights
    assert size % 2 == 0 and np.abs(theta).max() < 0.5 * np.pi, "the gridding needs these"
    tau = np.pi * spread / (size * size * NUFFT_OVERSAMPLE * (NUFFT_OVERSAMPLE - 0.5))
    c = weights * np.exp(0.5j * size * theta)[:, None]        # j = j' + size/2, j' in [-size/2, size/2)
    h = 2.0 * np.pi / m
    near = np.round(theta / h).astype(int)[:, None] + np.arange(-spread, spread + 1)    # (n, 2 spread + 1)
    g = np.exp(-(near * h - theta[:, None]) ** 2 / (4.0 * tau))
    cells, spread_c = near.ravel() % m, (g[:, :, None] * c[:, None, :]).reshape(-1, c.shape[1])
    grid = np.stack([np.bincount(cells, spread_c[:, k].real, m) + 1j * np.bincount(cells, spread_c[:, k].imag, m)
                     for k in range(c.shape[1])], axis=1)
    j = np.arange(-size // 2, size // 2)
    f = np.fft.ifft(grid, axis=0)[j % m]                      # (1/m) sum_cells grid e^{+i j 2 pi cell/m}
    return np.sqrt(np.pi / tau) * np.exp(j * j * tau)[:, None] * f


def table(light, wavelength=550.0, wavelength_2=600.0, bandwidth=40.0, temperature=5200.0):
    sigma, rgb = spectrum(light, wavelength, wavelength_2, bandwidth, temperature)
    weights = np.concatenate([rgb, (rgb @ LUMA)[:, None]], axis=1)       # (n, 4)
    sigma0 = float((weights[:, 3] * sigma).sum() / weights[:, 3].sum())
    beat = np.ptp(sigma) if light == "two_lines" else 0.0
    if light == "laser" or (light == "two_lines" and beat < 1e-12):
        extent, repeats = 1.0 / sigma0, True
    elif light == "two_lines":
        extent, repeats = 2.0 / beat, True                  # sigma_0 is midway: E repeats in 2 synthetic wavelengths
    elif light == "band":
        extent, repeats = BAND_EXTENT * band_coherence_length(wavelength, bandwidth), False
    else:
        extent, repeats = WHITE_EXTENT_NM, False
    delta = np.linspace(0.0, extent, TABLE_SIZE)
    e = envelope(extent, sigma - sigma0, weights)
    texels = np.stack([e.real, e.imag])
    if not repeats:
        u = np.clip((delta / extent - (1.0 - TAPER)) / TAPER, 0.0, 1.0)
        texels *= (0.5 + 0.5 * np.cos(np.pi * u))[None, :, None]
    return Table(texels.astype(np.float32), tuple(float(v) for v in rgb.sum(axis=0)), 1.0 / sigma0,
                 float(extent), repeats)
