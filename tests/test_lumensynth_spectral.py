"""The spectral table (lumensynth/spectral.py) is cheap enough to rebuild every frame
(scoobiekw/MagicLumenSynth#360): automating a Band's bandwidth or a White's temperature rebuilds it
on the frame thread, which took about 50 ms with Band and White. Its texels still match the
envelope's definition, E(delta) = sum_k c_k exp(2 pi i delta (sigma_k - sigma_0)), summed directly."""
import os
import statistics
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import spectral  # noqa: E402

CASES = [("laser", {}), ("laser", {"wavelength": 450.0}),
         ("two_lines", {}), ("two_lines", {"wavelength": 589.0, "wavelength_2": 589.6}),
         ("band", {}), ("band", {"wavelength": 450.0, "bandwidth": 2.0}),
         ("band", {"wavelength": 700.0, "bandwidth": 200.0}),
         ("white", {}), ("white", {"temperature": 2400.0}), ("white", {"temperature": 12000.0})]


def direct(light, **kw):
    """E at every texel, each a sum over every line or sample: the (TABLE_SIZE, n) phases."""
    t = spectral.table(light, **kw)
    sigma, rgb = spectral.spectrum(light, **kw)
    weights = np.concatenate([rgb, (rgb @ spectral.LUMA)[:, None]], axis=1)
    sigma0 = 1.0 / t.carrier_nm
    delta = np.linspace(0.0, t.extent_nm, spectral.TABLE_SIZE)
    phase = 2.0 * np.pi * np.outer(delta, sigma - sigma0)
    texels = np.stack([np.cos(phase) @ weights, np.sin(phase) @ weights])
    if not t.repeats:
        u = np.clip((delta / t.extent_nm - (1.0 - spectral.TAPER)) / spectral.TAPER, 0.0, 1.0)
        texels *= (0.5 + 0.5 * np.cos(np.pi * u))[None, :, None]
    return t, texels


@pytest.mark.parametrize("light,kw", CASES)
def test_the_table_is_the_envelope_summed_over_the_lights_lines(light, kw):
    t, texels = direct(light, **kw)
    assert t.texels.dtype == np.float32 and t.texels.shape == (2, spectral.TABLE_SIZE, 4)
    np.testing.assert_allclose(t.texels, texels, rtol=0, atol=1e-6 * np.abs(texels).max())   # float32


SPREAD = [("laser", {"wavelength": w}) for w in (380.0, 532.0, 780.0)] + \
    [("two_lines", {"wavelength": a, "wavelength_2": b})
     for a, b in ((589.0, 589.6), (550.0, 600.0), (400.0, 760.0), (632.8, 632.8))] + \
    [("band", {"wavelength": w, "bandwidth": bw}) for w in (400.0, 550.0, 760.0) for bw in (0.5, 10.0, 80.0, 300.0)] + \
    [("white", {"temperature": k}) for k in (1000.0, 1800.0, 3200.0, 5200.0, 6500.0, 9300.0, 40000.0)]


@pytest.mark.parametrize("light,kw", SPREAD)
def test_the_fast_envelope_is_the_direct_sum_to_1e_9(light, kw):
    """envelope() is a non-uniform FFT: it must stay the direct sum, in float64, whatever its gridding."""
    t = spectral.table(light, **kw)
    sigma, rgb = spectral.spectrum(light, **kw)
    weights = np.concatenate([rgb, (rgb @ spectral.LUMA)[:, None]], axis=1)
    offsets = sigma - 1.0 / t.carrier_nm
    delta = np.linspace(0.0, t.extent_nm, spectral.TABLE_SIZE)
    exact = np.exp(2j * np.pi * np.outer(delta, offsets)) @ weights
    got = spectral.envelope(t.extent_nm, offsets, weights)
    assert np.abs(got - exact).max() <= 1e-9 * np.abs(exact).max()


@pytest.mark.timing
@pytest.mark.parametrize("light,kw", [("band", {"bandwidth": 40.0}), ("white", {"temperature": 5200.0})])
def test_a_band_or_white_table_builds_well_inside_a_frame(light, kw):
    times = []
    for i in range(12):
        args = {k: v + i * 0.37 for k, v in kw.items()}          # a new table each time, as automation
        start = time.perf_counter()
        spectral.table(light, **args)
        times.append(time.perf_counter() - start)
    median = statistics.median(times[2:])
    # ~3 ms on the maintainer's PC, was ~45; room for a slow CI runner, inside a 16.7 ms frame
    assert median < 0.012, f"{median * 1000:.1f} ms a table"
