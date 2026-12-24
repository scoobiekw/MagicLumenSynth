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


# CIE 1931 2-degree standard observer, x-bar, y-bar, z-bar, 380-780 nm every 10 nm (CIE 015:2018's
# table): the published values, not the Wyman-Sloan-Shirley fits the host computes with
CIE_1931 = np.array([
    [0.001368, 0.000039, 0.006450], [0.004243, 0.000120, 0.020050], [0.014310, 0.000396, 0.067850],
    [0.043510, 0.001210, 0.207400], [0.134380, 0.004000, 0.645600], [0.283900, 0.011600, 1.385600],
    [0.348280, 0.023000, 1.747060], [0.336200, 0.038000, 1.772110], [0.290800, 0.060000, 1.669200],
    [0.195360, 0.090980, 1.287640], [0.095640, 0.139020, 0.812950], [0.032010, 0.208020, 0.465180],
    [0.004900, 0.323000, 0.272000], [0.009300, 0.503000, 0.158200], [0.063270, 0.710000, 0.078250],
    [0.165500, 0.862000, 0.042160], [0.290400, 0.954000, 0.020300], [0.433450, 0.994950, 0.008750],
    [0.594500, 0.995000, 0.003900], [0.762100, 0.952000, 0.002100], [0.916300, 0.870000, 0.001650],
    [1.026300, 0.757000, 0.001100], [1.062200, 0.631000, 0.000800], [1.002600, 0.503000, 0.000340],
    [0.854450, 0.381000, 0.000190], [0.642400, 0.265000, 0.000050], [0.447900, 0.175000, 0.000020],
    [0.283500, 0.107000, 0.000000], [0.164900, 0.061000, 0.000000], [0.087400, 0.032000, 0.000000],
    [0.046770, 0.017000, 0.000000], [0.022700, 0.008210, 0.000000], [0.011359, 0.004102, 0.000000],
    [0.005790, 0.002091, 0.000000], [0.002899, 0.001047, 0.000000], [0.001440, 0.000520, 0.000000],
    [0.000690, 0.000249, 0.000000], [0.000332, 0.000120, 0.000000], [0.000166, 0.000060, 0.000000],
    [0.000083, 0.000030, 0.000000], [0.000042, 0.000015, 0.000000]])
CIE_NM = np.arange(380.0, 781.0, 10.0)


def cie_1931(lam):
    """The CIE table at `lam` nm, linearly between its 10 nm rows: (n, 3)."""
    return np.stack([np.interp(lam, CIE_NM, CIE_1931[:, i]) for i in range(3)], axis=-1)


def blackbody(lam_nm, kelvin):
    """Planck's law, spectral radiance per metre of wavelength (W sr^-1 m^-3)."""
    h, c, k = 6.62607015e-34, 2.99792458e8, 1.380649e-23        # SI, exact since 2019
    lam = lam_nm * 1e-9
    return 2 * h * c ** 2 / lam ** 5 / np.expm1(h * c / (lam * k * kelvin))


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


@pytest.mark.parametrize("offset", [0.0, 1000.0, -0.5 * SYNTHETIC])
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


# --- Physics check 3: Band visibility falls to about half at the coherence length lambda^2 / d-lambda

BAND = {"light": "band", "wavelength": 550.0, "bandwidth": 100.0}
COHERENCE_LENGTH = 550.0 ** 2 / 100.0               # 3025 nm


def test_band_visibility_falls_to_about_half_at_the_coherence_length(ctx):
    freq = 0.002                                     # 1.1 nm a pixel: delta about constant across
    _, near = render(ctx, {**BAND, "path_offset": 0.0}, freq)
    _, at = render(ctx, {**BAND, "path_offset": COHERENCE_LENGTH}, freq)
    _, far = render(ctx, {**BAND, "path_offset": 3000.0, "drift": 2000.0}, freq, t=3.0)     # 9000 nm, 3 Lc
    assert near[0, 0, 2] == pytest.approx(1.0, abs=0.01)
    assert at[0, :, 2] == pytest.approx(0.5, abs=0.075)     # about: the eye's weighting narrows the band a little
    assert far[0, :, 2] == pytest.approx(0.0, abs=0.01)


def test_band_fringes_fade_to_the_mean_far_beyond_the_coherence_length(ctx):
    picture, _ = render(ctx, {**BAND, "path_offset": 3000.0, "drift": 2000.0}, 0.05, t=3.0)
    assert luminance(picture) == pytest.approx(1.0, abs=0.01)


# --- Physics check 5: White's zero-order fringe has the Stage white's chromaticity; white at high order

@pytest.mark.parametrize("stage_white", [5200.0, 2700.0, 9000.0])
def test_white_zero_order_fringe_has_the_stage_whites_chromaticity(ctx, stage_white):
    picture, _ = render(ctx, {"light": "white"}, 0.0, stage_white=stage_white)
    assert luminance(picture) == pytest.approx(2.0, abs=1e-3)        # the bright zero-order fringe
    assert chromaticity(picture[0, 0, :3]) == pytest.approx(planckian_xy(stage_white), abs=5e-3)


def test_white_follows_the_host_stage_white_by_default_at_5200_k(ctx):
    picture, _ = render(ctx, {"light": "white"}, 0.0)
    assert chromaticity(picture[0, 0, :3]) == pytest.approx(planckian_xy(5200.0), abs=5e-3)


def test_white_fringes_go_white_at_high_order(ctx):
    # 12 um of path (5000 nm offset + 4 s of 1750 nm/s drift): over 20 orders at 550 nm
    picture, phase = render(ctx, {"light": "white", "path_offset": 5000.0, "drift": 1750.0}, 0.05, t=4.0)
    assert phase[..., 2].max() < 0.005                                # no fringes left
    assert luminance(picture) == pytest.approx(1.0, abs=0.005)
    assert chromaticity(picture[0, :, :3]) == pytest.approx(np.tile(planckian_xy(5200.0), (W, 1)), abs=4e-3)


def test_white_fringes_are_newtons_colours_from_its_spectrum(ctx):
    # the spec's reference straight from the spectrum (no envelope, no table), from the published
    # CIE 1931 observer and Planck's law in SI units, not the host's own fits
    lam = np.arange(380.0, 781.0, 0.5)
    xyz = cie_1931(lam) * blackbody(lam, 5200.0)[:, None]
    rgb = xyz @ XYZ_TO_709.T / xyz[:, 1].sum()
    freq = 0.03
    d = delta_nm(freq, offset=-0.5 * freq * 550.0 * W)                # delta = 0 mid-canvas
    t = np.cos(2 * np.pi * d[:, None] / lam[None, :]) @ rgb           # T(delta), (W, 3)
    picture, _ = render(ctx, {"light": "white", "path_offset": float(d[0])}, freq)
    fade = np.sinc(freq)                                              # about a fringe a pixel's fade
    want = rgb.sum(axis=0) + fade * t
    got = picture[0, :, :3]
    assert got @ LUMA == pytest.approx(want @ LUMA, abs=0.01)
    shown = want.min(axis=1) > 0.0                    # the rest desaturate (check 10)
    assert shown.sum() > W // 2
    # the host's multi-lobe fits stay within about 1% of the published observer: a white's
    # red of 1.18 comes out 0.003 lower, and a fringe's colours up to about 0.012 off
    assert got[shown] == pytest.approx(want[shown], abs=0.02)


# --- No seam or bright band at delta ~ 0 (the prototype's table-edge bug)

@pytest.mark.parametrize("light", [BAND, {"light": "white"}, TWO])
def test_no_seam_or_bright_band_where_the_path_difference_crosses_zero(ctx, light):
    freq = 0.01
    picture, _ = render(ctx, {**light, "path_offset": -0.5 * freq * 550.0 * (W - 1)}, freq)
    lum = luminance(picture)[0]
    assert lum == pytest.approx(lum[::-1], abs=2e-3)                  # even about delta = 0
    assert lum.max() <= 2.0 + 2e-3                                    # no brighter than the zero order
    assert np.abs(np.diff(lum, 2)).max() < 0.02                       # smooth: no step anywhere


# --- Physics check 10: out-of-range colours keep hue and luminance

def test_out_of_range_colours_desaturate_towards_white_keeping_hue_and_luminance(ctx):
    # CIE 1931 2-degree x-bar, y-bar, z-bar at 520 nm: a green far outside Rec.709
    raw = XYZ_TO_709 @ (np.array([0.06327, 0.71000, 0.07825]) / 0.71000)       # luminance 1, as two beams average
    assert raw.min() < -0.1
    picture, _ = render(ctx, {"light": "laser", "wavelength": 520.0, "coherence": 0.0}, 0.0)
    out = picture[0, 0, :3].astype(float)
    y = out @ LUMA
    assert y == pytest.approx(raw @ LUMA, abs=1e-3)                                    # luminance kept
    assert out.min() == pytest.approx(0.0, abs=1e-4)                                   # in range, only just
    hue_out, hue_raw = out - y, raw - raw @ LUMA
    cos = hue_out @ hue_raw / np.linalg.norm(hue_out) / np.linalg.norm(hue_raw)
    assert cos == pytest.approx(1.0, abs=5e-3)                                         # hue kept


# --- Stage white on the Host, and an instance's override

def test_changing_stage_white_changes_a_following_white_and_an_override_ignores_it(ctx):
    p = patch({"light": "white"})
    p["instances"].append({"id": "fixed", "module": "interference",
                           "params": {"light": "white", "temperature": 6500.0}})
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(p)
        host.run_frame()
        follows, fixed = host.read_output("fringes")[0, 0, :3], host.read_output("fixed")[0, 0, :3]
        host.stage_white = 3200.0
        host.run_frame()
        follows2, fixed2 = host.read_output("fringes")[0, 0, :3], host.read_output("fixed")[0, 0, :3]
    assert chromaticity(follows) == pytest.approx(planckian_xy(5200.0), abs=5e-3)
    assert chromaticity(follows2) == pytest.approx(planckian_xy(3200.0), abs=5e-3)
    assert chromaticity(fixed) == pytest.approx(planckian_xy(6500.0), abs=5e-3)
    assert fixed2 == pytest.approx(fixed, abs=1e-6)


def test_the_stage_white_is_set_over_control_messages_and_clamps(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch({"light": "white"}))
        changes = []
        host.listeners.append(lambda: changes.append(host.stage_white))
        assert host.apply_control_message("/lumensynth/stage_white", [3200])
        host.run_frame()
        assert chromaticity(host.read_output("fringes")[0, 0, :3]) == pytest.approx(planckian_xy(3200.0), abs=5e-3)
        assert host.apply_control_message("/LumenSynth/Stage_White", [99999.0])
        assert not host.apply_control_message("/lumensynth/stage_white", ["warm"])
        assert changes == [3200.0, 10000.0]          # the window and the saved patch hear of it


def test_a_patch_sets_the_stage_white(ctx):
    p = {**patch({"light": "white"}), "stage_white": 2400.0}
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(p)
        host.run_frame()
        assert host.stage_white == 2400.0
        assert chromaticity(host.read_output("fringes")[0, 0, :3]) == pytest.approx(planckian_xy(2400.0), abs=5e-3)


# --- The table is rebuilt only when a Light parameter changes

def test_the_table_is_rebuilt_only_when_a_light_parameter_changes(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch({"light": "band", "drift": 100.0}))
        host.watch(["fringes"])                      # it runs every frame (no Output reads it)
        light = host.service("fringes", "light")
        t = 0.0

        def frames(n):
            nonlocal t
            for _ in range(n):
                t += 0.05
                host.set_time(t)
                host.run_frame()

        frames(3)                                    # drift moves the path; no Light change
        assert light.builds == 1
        host.apply_control_message("/lumensynth/fringes/coherence", [0.5])          # not the table's
        host.apply_control_message("/lumensynth/fringes/temperature", [3000.0])     # not Band's
        frames(4)
        assert light.builds == 1
        host.apply_control_message("/lumensynth/fringes/bandwidth", [20.0])         # glides over 0.05 s
        frames(1)
        assert light.builds == 2                     # mid-glide: rebuilt that frame
        frames(3)
        gliding = light.builds
        assert gliding <= 2 + 3                      # at most once a frame
        frames(3)
        assert light.builds == gliding               # arrived: no more
        host.stage_white = 3000.0                    # only a White that follows it cares
        frames(2)
        assert light.builds == gliding
        host.apply_control_message("/lumensynth/fringes/light", ["white"])
        frames(2)
        assert light.builds == gliding + 1


def test_a_saved_patch_keeps_a_white_following_the_stage_white(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch({"light": "white"}))
        saved = host.patch()
        saved.pop("stage_white")                    # reopened where the Stage white is another
        host.stage_white = 2400.0
        host.load_patch(saved)
        host.run_frame()
        assert chromaticity(host.read_output("fringes")[0, 0, :3]) == pytest.approx(planckian_xy(2400.0), abs=5e-3)


def test_a_white_set_over_control_messages_stops_following_the_stage_white(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch({"light": "white"}))
        host.apply_control_message("/lumensynth/fringes/temperature", [6500.0])
        host.set_time(1.0)                           # past its glide
        host.stage_white = 2400.0
        host.run_frame()
        assert chromaticity(host.read_output("fringes")[0, 0, :3]) == pytest.approx(planckian_xy(6500.0), abs=5e-3)
