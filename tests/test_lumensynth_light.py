"""Interference's Light (#28, #51) through the headless Host seam: Two lines, Band, White and the
host's Stage white, physics checks 3, 4, 5 and 10, each against a numpy reference.

The path difference comes from a `phase_source` ramp into Beam A (freq_x cycles a pixel, at
nm_per_cycle nm a cycle) plus Path offset, so delta in nm is known at every pixel whatever the
Light. The Phase output's B channel is the fringe visibility there,
Coherence x sinc(pi f) x |gamma(delta)| for equal beams, which is how the envelope is read."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 128, 8
LUMA = np.array([0.2126, 0.7152, 0.0722])       # Rec.709
XYZ_TO_709 = np.array([[3.2406, -1.5372, -0.4986],
                       [-0.9689, 1.8758, 0.0415],
                       [0.0557, -0.2040, 1.0570]])


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def patch(params, freq=0.0, beam_b=None):
    """Interference with a phase ramp of `freq` cycles a pixel into Beam A, a dark Picture into
    Path (no tilt), and Beam B as given ((module, port, params), else unplugged)."""
    p = {"format": 1, "instances": [{"id": "fringes", "module": "interference", "params": params},
                                    {"id": "ramp", "module": "phase_source", "params": {"freq_x": freq}},
                                    {"id": "dark", "module": "flat", "params": {"level": 0.0}}],
         "wires": [{"from": ["ramp", "phase"], "to": ["fringes", "beam_a"]},
                   {"from": ["dark", "picture"], "to": ["fringes", "path"]}]}
    if beam_b:
        p["instances"].append({"id": "b", "module": beam_b[0], "params": beam_b[2]})
        p["wires"].append({"from": ["b", beam_b[1]], "to": ["fringes", "beam_b"]})
    return p


def render(ctx, params, freq=0.0, t=0.0, beam_b=None, stage_white=None):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch(params, freq, beam_b))
        if stage_white is not None:
            host.stage_white = stage_white
        host.set_time(t)
        host.run_frame()
        return host.read_output("fringes"), host.read_output("fringes", "phase")


def delta_nm(freq, nm_per_cycle=550.0, offset=0.0):
    """The path difference at each column, nm."""
    return freq * np.arange(W) * nm_per_cycle + offset


def luminance(picture):
    return picture[..., :3] @ LUMA


def chromaticity(rgb):
    xyz = np.linalg.solve(XYZ_TO_709, np.asarray(rgb, dtype=float).T).T
    return xyz[..., :2] / xyz.sum(axis=-1, keepdims=True)


def planckian_xy(kelvin):
    """The Planckian locus in CIE 1931 xy: Kim et al. (2002) cubic spline, 1667-25000 K."""
    t = float(kelvin)
    if t <= 4000:
        x = -0.2661239e9 / t ** 3 - 0.2343589e6 / t ** 2 + 0.8776956e3 / t + 0.179910
    else:
        x = -3.0258469e9 / t ** 3 + 2.1070379e6 / t ** 2 + 0.2226347e3 / t + 0.240390
    if t <= 2222:
        y = -1.1063814 * x ** 3 - 1.34811020 * x ** 2 + 2.18555832 * x - 0.20219683
    elif t <= 4000:
        y = -0.9549476 * x ** 3 - 1.37418593 * x ** 2 + 2.09137015 * x - 0.16748867
    else:
        y = 3.0817580 * x ** 3 - 5.87338670 * x ** 2 + 3.75112997 * x - 0.37001483
    return np.array([x, y])


# --- Physics check 4: Two lines' envelope repeats every lambda1 lambda2 / |lambda1 - lambda2|

TWO = {"light": "two_lines", "wavelength": 520.0, "wavelength_2": 600.0}
SYNTHETIC = 520.0 * 600.0 / 80.0                    # 3900 nm


@pytest.mark.parametrize("offset", [0.0, 1000.0, 0.5 * SYNTHETIC])
def test_two_lines_envelope_repeats_every_synthetic_wavelength(ctx, offset):
    freq = 0.02                                      # 11 nm a pixel: 1400 nm across
    _, here = render(ctx, {**TWO, "path_offset": offset}, freq)
    _, later = render(ctx, {**TWO, "path_offset": offset + SYNTHETIC}, freq)
    assert later[..., 2] == pytest.approx(here[..., 2], abs=2e-3)
    # two lines of equal luminance: |gamma| = |cos(pi delta / synthetic)|
    want = np.abs(np.cos(np.pi * delta_nm(freq, offset=offset) / SYNTHETIC)) * np.sinc(freq)
    assert here[0, :, 2] == pytest.approx(want, abs=3e-3)


def test_two_lines_picture_is_the_sum_of_each_lines_fringes(ctx):
    freq = 0.02
    picture, _ = render(ctx, {**TWO, "path_offset": 2000.0}, freq)
    d = delta_nm(freq, offset=2000.0)
    fade = np.sinc(freq)
    want = 1.0 + fade * (0.5 * np.cos(2 * np.pi * d / 520.0) + 0.5 * np.cos(2 * np.pi * d / 600.0))
    assert luminance(picture)[0] == pytest.approx(want, abs=3e-3)
