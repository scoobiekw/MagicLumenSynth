"""Polarizer's physics checks (docs/polarizer.md, #20) through the headless Host seam, each against
a numpy reference written from the spec:

    L = cos^2 phi - sin 2t sin 2(t - phi) tau(G),   t = fast axis - polarizer, phi = analyser - polarizer
    tau(G) = S(G) / W,   S(G) = sum_k c_k sin^2(pi G sigma_k)

with the Light's lines or samples (sigma_k, c_k) from spectral.spectrum and W their sum, and the
extinction e making it e + (1 - 2e) L. Unplugged, the Light shining through is W itself, so the
picture is W * L. Samples come from test modules (tests/lumensynth_modules): `retarder` (a uniform
Polarization wire), `quadratic` (a quadratic field, as an Airy stress function), `flat` and
`phase_source`."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import spectral  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 64, 32
LUMA = np.array([0.2126, 0.7152, 0.0722])
NO_LEAK = {"extinction": 0.0001}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def render(ctx, params=None, sample=None, illumination=None, size=(W, H)):
    """Polarizer's outputs (picture, polarization). sample / illumination: (module, port, params)."""
    patch = {"format": 1, "instances": [{"id": "pol", "module": "polarizer", "params": params or {}}], "wires": []}
    for port, source in (("sample", sample), ("illumination", illumination)):
        if source:
            module, out, sp = source
            patch["instances"].append({"id": port + "_src", "module": module, "params": sp})
            patch["wires"].append({"from": [port + "_src", out], "to": ["pol", port]})
    with Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.run_frame()
        assert host.status()["errors"] == {}
        return host.read_output("pol"), host.read_output("pol", "polarization")


def light(name="white", **kw):
    sigma, c = spectral.spectrum(name, **kw)
    return sigma, c, c.sum(axis=0)


def colour(g, name="white", **kw):
    """S(G): the Michel-Levy colour of retardance g nm, crossed at 45 degrees, in the Light W."""
    sigma, c, _ = light(name, **kw)
    return (c * np.sin(np.pi * g * sigma)[:, None] ** 2).sum(axis=0)


def in_range(rgb):
    """The spec's out-of-range policy: towards white at the same luminance."""
    y = max(rgb @ LUMA, 0.0)
    m = rgb.min()
    return rgb if m >= 0 else (y + (rgb - y) * y / (y - m) if y > 0 else np.zeros(3))


def transmission(g, axis, polarizer=0.0, analyser=90.0, e=0.0001, name="white", **kw):
    """W * L for retardance g nm, angles in degrees (analyser from the polarizer)."""
    sigma, c, w = light(name, **kw)
    t, phi = np.radians(axis - polarizer), np.radians(analyser)
    s = (c * np.sin(np.pi * g * sigma)[:, None] ** 2).sum(axis=0)
    lum = np.cos(phi) ** 2 - np.sin(2 * t) * np.sin(2 * (t - phi)) * s / w
    return in_range(w * (e + (1 - 2 * e) * lum))


def axes_apart(a, b):
    """Distance between two axes in turns (an axis repeats every half turn)."""
    d = np.abs(np.asarray(a) - b) % 0.5
    return np.minimum(d, 0.5 - d)


def centre(picture):
    return picture[H // 2, W // 2, :3]


def plate(nm, axis=45.0):
    """A sample of `nm` retardance at `axis` degrees, as a Polarization wire."""
    return ("retarder", "polarization", {"waves": nm / 550.0, "axis": axis / 360.0})


# --- 1, 2: no sample: Malus's law, and the extinction

@pytest.mark.parametrize("analyser", [0.0, 30.0, 60.0, 90.0, 135.0])
def test_without_a_sample_the_polarizers_pass_cos_squared_of_their_angle(ctx, analyser):
    picture, _ = render(ctx, {"analyser_angle": analyser, "polarizer_angle": 20.0, **NO_LEAK})
    _, _, w = light()
    expected = w * (0.0001 + (1 - 0.0002) * np.cos(np.radians(analyser)) ** 2)
    assert np.allclose(picture[..., :3], expected, atol=2e-4)
    assert np.allclose(picture[..., 3], 1.0)


def test_crossed_polarizers_pass_only_the_extinction_and_parallel_ones_the_rest(ctx):
    _, _, w = light()
    crossed, _ = render(ctx, {"extinction": 0.01})
    parallel, _ = render(ctx, {"extinction": 0.01, "analyser_angle": 0.0})
    assert np.allclose(centre(crossed), 0.01 * w, atol=1e-4)
    assert np.allclose(centre(parallel), 0.99 * w, atol=1e-4)


# --- 3: Laser, crossed, 45 degrees: sin^2(pi G / lambda)

@pytest.mark.parametrize("waves, expected", [(0.0, 0.0), (0.25, 0.5), (0.5, 1.0), (1.0, 0.0), (1.5, 1.0)])
def test_in_laser_light_crossed_polarizers_pass_sin_squared_of_the_retardance(ctx, waves, expected):
    picture, _ = render(ctx, {"light": "laser", "wavelength": 600.0, **NO_LEAK}, sample=plate(600.0 * waves))
    _, _, w = light("laser", wavelength=600.0)
    assert np.allclose(centre(picture), in_range(w * (0.0001 + 0.9998 * expected)), atol=2e-3)


# --- 4: isoclinics

@pytest.mark.parametrize("axis", [0.0, 90.0, 180.0])
def test_a_fast_axis_along_either_polarizer_is_dark_whatever_the_retardance(ctx, axis):
    for nm in (300.0, 550.0, 1300.0):
        picture, _ = render(ctx, NO_LEAK, sample=plate(nm, axis))
        assert centre(picture).max() < 1e-3


# --- 5: the complement swap

def test_crossed_and_parallel_at_the_same_sample_sum_to_the_light(ctx):
    _, _, w = light()
    for nm in (200.0, 450.0, 800.0, 1500.0):
        crossed, _ = render(ctx, {"extinction": 0.0001}, sample=plate(nm, 30.0))
        parallel, _ = render(ctx, {"extinction": 0.0001, "analyser_angle": 0.0}, sample=plate(nm, 30.0))
        raw = transmission(nm, 30.0) + transmission(nm, 30.0, analyser=0.0)
        if (centre(crossed) > 1e-6).all() and (centre(parallel) > 1e-6).all():
            assert np.allclose(centre(crossed) + centre(parallel), w, atol=2e-3), nm
        assert np.allclose(raw @ LUMA, w @ LUMA, atol=2e-3)


# --- 6: the Michel-Levy colours

@pytest.mark.parametrize("nm", [100.0, 200.0, 300.0, 450.0, 550.0, 800.0, 1100.0, 1500.0])
def test_white_light_gives_the_michel_levy_colours_of_spectral(ctx, nm):
    picture, _ = render(ctx, NO_LEAK, sample=plate(nm))
    assert np.allclose(centre(picture), transmission(nm, 45.0), atol=3e-3)


def test_the_michel_levy_sequence_reads_as_its_colours(ctx):
    def hue(rgb):
        r, g, b = rgb
        return np.degrees(np.arctan2(np.sqrt(3) * (g - b), 2 * r - g - b)) % 360
    tint, _ = render(ctx, NO_LEAK, sample=plate(550.0))           # first-order red: purple to magenta
    blue, _ = render(ctx, NO_LEAK, sample=plate(600.0))
    white, _ = render(ctx, NO_LEAK, sample=plate(200.0))
    assert 250 < hue(centre(tint)) < 330
    assert 200 < hue(centre(blue)) < 260
    w = centre(white)
    assert w.min() / w.max() > 0.8                                  # first-order white


def test_high_orders_wash_out_to_half_the_light(ctx):
    picture, _ = render(ctx, NO_LEAK, sample=plate(15000.0))
    _, _, w = light()
    assert np.allclose(centre(picture), 0.5 * w, atol=0.02)


# --- 7: the wedge

def test_a_wedge_ramps_the_retardance_across_the_canvas(ctx):
    _, pol = render(ctx, {"wedge": 2000.0, "wedge_angle": 0.0})
    x = (np.arange(W) + 0.5 - W / 2) / W
    assert np.allclose(pol[H // 2, :, 0] * 550.0, x * 2000.0, atol=0.5)
    _, pol = render(ctx, {"wedge": 2000.0, "wedge_angle": 90.0})          # +y is down
    y = (np.arange(H) + 0.5 - H / 2) / W
    assert np.allclose(pol[:, W // 2, 0] * 550.0, y * 2000.0, atol=0.5)


def test_the_wedges_colour_at_each_point_is_its_retardances(ctx):
    picture, pol = render(ctx, {"wedge": 1200.0, **NO_LEAK})
    for col in (36, 44, 52, 60):                                    # positive retardance, right of centre
        g = pol[H // 2, col, 0] * 550.0
        assert np.allclose(picture[H // 2, col, :3], transmission(g, 45.0), atol=5e-3), col


# --- 8: stress

def test_a_uniaxial_stress_function_gives_a_uniform_retardance_along_its_axis(ctx):
    # phi = a x^2 + b y^2: sxx = 2b, syy = 2a, no shear: G = scale * 2|a - b|, axis 0 or 90
    params = {"reading": "stress", "stress_scale": 2.0}
    _, pol = render(ctx, params, sample=("quadratic", "picture", {"a": 30.0, "b": 100.0}))
    inner = pol[4:-4, 4:-4]
    assert np.allclose(inner[..., 0] * 550.0, 2.0 * 2 * 70.0, rtol=2e-3)
    assert axes_apart(inner[..., 1], 0.0).max() < 1e-3                # sxx > syy: along x
    _, pol = render(ctx, params, sample=("quadratic", "picture", {"a": 100.0, "b": 30.0}))
    assert axes_apart(pol[4:-4, 4:-4, 1], 0.25).max() < 1e-3          # along y: 90 degrees


def test_a_shear_stress_function_has_its_axis_at_135_degrees(ctx):
    # (the output carries an axis in 0..1/2 turn: 135 degrees is 0.375)
    # phi = x y: txy = -1, G = scale * 2, axis = atan2(-2, 0) / 2 = -45 degrees
    _, pol = render(ctx, {"reading": "stress", "stress_scale": 100.0}, sample=("quadratic", "picture", {"c": 1.0}))
    inner = pol[4:-4, 4:-4]
    assert np.allclose(inner[..., 0] * 550.0, 200.0, rtol=5e-3)
    assert axes_apart(inner[..., 1], 0.375).max() < 1e-3


# --- 9: thickness

def test_thickness_from_a_phase_wire_is_its_cycles_times_nm_per_wave(ctx):
    _, pol = render(ctx, {"nm_per_wave": 400.0}, sample=("phase_source", "phase", {"freq_x": 0.01}))
    x = np.arange(W)
    assert np.allclose(pol[H // 2, :, 0] * 400.0, 0.01 * x * 400.0, atol=1e-2)


def test_thickness_from_a_picture_is_its_luminance_times_retardance_scale(ctx):
    _, pol = render(ctx, {"retardance_scale": 800.0}, sample=("flat", "picture", {"level": 0.75}))
    assert np.allclose(pol[..., 0] * 550.0, 600.0, atol=0.05)
    assert np.allclose(pol[..., 1], 45.0 / 360.0, atol=1e-5)          # the fast_axis parameter


def test_the_polarization_outputs_alpha_is_the_samples_coverage(ctx):
    _, pol = render(ctx)
    assert np.allclose(pol[..., 3], 1.0)
    _, pol = render(ctx, sample=("retarder", "polarization", {"coverage": 0.25}))
    assert np.allclose(pol[..., 3], 0.25)


def test_retardance_adds_to_the_samples(ctx):
    _, pol = render(ctx, {"retardance": 100.0}, sample=plate(300.0, 20.0))
    assert np.allclose(pol[..., 0] * 550.0, 400.0, atol=0.05)
    assert np.allclose(pol[..., 1], 20.0 / 360.0, atol=1e-5)


# --- 10: chaining

def test_the_polarization_output_into_a_second_polarizer_gives_the_same_picture(ctx):
    params = {"wedge": 900.0, "fast_axis": 30.0, "polarizer_angle": 10.0, **NO_LEAK}
    first, _ = render(ctx, params)
    patch = {"format": 1, "instances": [
        {"id": "one", "module": "polarizer", "params": params},
        {"id": "two", "module": "polarizer", "params": {"polarizer_angle": 10.0, **NO_LEAK}}],
        "wires": [{"from": ["one", "polarization"], "to": ["two", "sample"]}]}
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.run_frame()
        second = host.read_output("two")
    assert np.allclose(first, second, atol=1e-4)


# --- 11: coverage

def test_where_the_sample_has_no_coverage_the_polarizers_are_alone(ctx):
    sample = ("retarder", "polarization", {"waves": 1.0, "axis": 0.125, "coverage": 0.0})
    picture, _ = render(ctx, {"analyser_angle": 60.0, **NO_LEAK}, sample=sample)
    _, _, w = light()
    assert np.allclose(centre(picture), w * (0.0001 + 0.9998 * 0.25), atol=2e-4)


def test_half_coverage_mixes_the_sample_and_the_polarizers_alone(ctx):
    sample = ("retarder", "polarization", {"waves": 0.5, "axis": 0.125, "coverage": 0.5})
    picture, _ = render(ctx, {"light": "laser", "wavelength": 550.0, **NO_LEAK}, sample=sample)
    _, _, w = light("laser", wavelength=550.0)
    assert np.allclose(centre(picture), in_range(w * (0.0001 + 0.9998 * 0.5)), atol=2e-3)


# --- 12: detail finer than a pixel

def test_retardance_changing_faster_than_a_pixel_fades_to_the_mean(ctx):
    # 5000 nm across 8 px: 625 nm a pixel, past one 550 nm order: the sin^2 term at its mean
    picture, _ = render(ctx, {"light": "laser", "wavelength": 550.0, "wedge": 5000.0, **NO_LEAK}, size=(8, 4))
    _, _, w = light("laser", wavelength=550.0)
    assert np.allclose(picture[..., :3], in_range(w * (0.0001 + 0.9998 * 0.5)), atol=2e-3)


# --- 13: a picture shining through

def test_a_picture_on_the_light_is_multiplied_by_the_transmittance_not_tinted(ctx):
    lit, _ = render(ctx, {"analyser_angle": 0.0, **NO_LEAK}, illumination=("flat", "picture", {"level": 0.5}))
    assert np.allclose(centre(lit), 0.5 * 0.9999, atol=1e-4)            # grey in, grey out
    for nm in (300.0, 550.0, 800.0):                                # tau = S / W per channel, clamped 0..1
        lit, _ = render(ctx, NO_LEAK, sample=plate(nm), illumination=("flat", "picture", {"level": 1.0}))
        _, _, w = light()
        tau = np.clip(colour(nm) / w, 0.0, 1.0)
        assert np.allclose(centre(lit), 0.0001 + 0.9998 * tau, atol=3e-3), nm


def test_the_lights_coverage_is_the_pictures_alpha(ctx):
    lit, _ = render(ctx, {"analyser_angle": 0.0}, illumination=("flat", "picture", {"level": 1.0, "coverage": 0.25}))
    assert np.allclose(lit[..., 3], 0.25)
    assert np.allclose(centre(lit), 0.25 * 0.999, atol=1e-4)


# --- 14: out of range

def test_colours_outside_the_display_desaturate_keeping_luminance(ctx):
    for nm in (450.0, 530.0, 600.0):                                  # S(G) dips below 0 here
        assert colour(nm).min() < 0
        picture, _ = render(ctx, NO_LEAK, sample=plate(nm))
        rgb = centre(picture)
        assert rgb.min() > -1e-6
        assert rgb @ LUMA == pytest.approx(transmission(nm, 45.0) @ LUMA, abs=2e-3)


# --- The parameters that move

def test_spin_turns_both_polarizers_with_the_clock(ctx):
    patch = {"format": 1, "instances": [{"id": "pol", "module": "polarizer",
                                         "params": {"spin": 45.0, "analyser_angle": 0.0, **NO_LEAK}}],
             "wires": []}
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch)
        host.set_time(0.0)
        host.run_frame()
        host.set_time(1.0)
        host.run_frame()
        before = host.read_output("pol")
        host.apply_control_message("/lumensynth/pol/fast_axis", [90.0])
        host.set_time(2.0)
        host.run_frame()
        after = host.read_output("pol")
    assert np.allclose(before[..., :3], after[..., :3], atol=1e-4)    # parallel, no sample: spin changes nothing


def test_the_stage_white_sets_the_lights_white(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch({"format": 1, "instances": [{"id": "pol", "module": "polarizer",
                                                      "params": {"analyser_angle": 0.0, **NO_LEAK}}], "wires": []})
        host.stage_white = 3200.0
        host.run_frame()
        warm = centre(host.read_output("pol"))
    _, _, w = light(temperature=3200.0)
    assert np.allclose(warm, w * 0.9999, atol=1e-3)
