"""tools/fft_profile.py, the throwaway GPU FFT measured for Diffraction (scoobiekw/MagicLumenSynth#764):
its Stockham passes give numpy's transform, |F|^2 over its peak, and white-light lookups that draw."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import fft_profile  # noqa: E402
from gl_context import standalone_context  # noqa: E402

N = 32


@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


@pytest.mark.parametrize("fmt, tol", [("f4", 1e-6), ("f2", 3e-3)])
def test_the_passes_give_numpys_transform_of_both_fields(ctx, fmt, tol):
    rng = np.random.default_rng(0)
    a, b = rng.random((N, N), np.float32), rng.random((N, N), np.float32)
    d = fft_profile.Diffraction(ctx, N, fmt, 8, (64, 36))
    try:
        d.upload(a, b)
        d.fft()
        dt = np.float16 if fmt == "f2" else np.float32
        got = np.frombuffer(d.transformed.read(), dt).reshape(N, N, 4).astype(np.float64)
    finally:
        d.release()
    assert np.abs(got[..., 0] + 1j * got[..., 1] - np.fft.fft2(a) / N ** 2).max() < tol
    assert np.abs(got[..., 2] + 1j * got[..., 3] - np.fft.fft2(b) / N ** 2).max() < tol


@pytest.mark.parametrize("fmt, tol", [("f4", 1e-5), ("f4/f2", 1e-3), ("f2", 6e-3)])
def test_intensity_is_over_its_peak_and_the_lookups_draw(ctx, fmt, tol):
    a = fft_profile.circle(N, N / 8)
    d = fft_profile.Diffraction(ctx, N, fmt, 16, (64, 36))
    try:
        d.upload(a)
        d.frame()
        got = d.read_intensity()
        out = d.read_out()
    finally:
        d.release()
    exact = fft_profile.truth(a)
    assert got[0, 0] == pytest.approx(1.0, rel=1e-3)
    assert np.abs(got - exact).max() < tol
    assert np.isfinite(out).all() and out[..., :3].max() > 0.5     # the bright centre, after Range compression


def test_n_must_be_a_power_of_two(ctx):
    with pytest.raises(ValueError):
        fft_profile.Diffraction(ctx, 48, "f4", 8, (64, 36))


def test_white_light_has_k_lines_of_luminance_summing_to_one():
    lam, colours = fft_profile.white_lines(16)
    assert len(lam) == 16 and 380 < lam.min() < lam.max() < 780
    assert (colours @ np.array([0.2126, 0.7152, 0.0722])).sum() == pytest.approx(1.0, rel=2e-3)


def test_every_true_side_lobe_counts_and_a_flat_profile_shows_none():
    exact = fft_profile.truth(fft_profile.circle(256, 16))[0, :128]
    lobes = fft_profile.lobes(exact)
    assert len(lobes) > 5
    assert fft_profile.visible_lobes(exact, lobes, exact[0], 8) == len(lobes)
    assert fft_profile.visible_lobes(np.full_like(exact, 1e-3), lobes, exact[0], 8) == 0
