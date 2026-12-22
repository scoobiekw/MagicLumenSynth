"""Interference's physics checks (#28, #50) through the headless Host seam, each against a numpy
reference written from the spec:

    I = I1 + I2 + 2 sqrt(I1 I2) * Coherence * sinc(pi f) * cos 2 pi delta

with delta in fringes (path difference / wavelength), f the fringes per pixel, and the picture
scaled so two equal unit beams average 1.0 at Exposure 0. A Laser's colour has luminance 1, so
a picture's luminance is I. Beams and Path come from test modules (tests/lumensynth_modules):
`flat` (a uniform grey Picture) and `phase_source` (phase ramps, one phase or a pair)."""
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
W, H = 128, 64
LUMA = np.array([0.2126, 0.7152, 0.0722])       # Rec.709


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def render(ctx, params=None, beam_a=None, beam_b=None, path=None, size=(W, H), t=0.0, fields=None, depth=None):
    """Interference's outputs (picture, phase) with the given sources wired in. Each source is
    (module, output port, params), e.g. ("flat", "picture", {"level": 0.25}). `fields` wires
    sources into field-driven parameters ({parameter: source}), at the `depth` given for each."""
    patch = {"format": 1, "instances": [{"id": "fringes", "module": "interference", "depth": depth or {},
                                        "params": {"light": "laser", **(params or {})}}],
             "wires": []}
    for port, source in (("beam_a", beam_a), ("beam_b", beam_b), ("path", path), *(fields or {}).items()):
        if source:
            module, out, sp = source
            patch["instances"].append({"id": port + "_src", "module": module, "params": sp})
            patch["wires"].append({"from": [port + "_src", out], "to": ["fringes", port]})
    with Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.set_time(t)
        host.run_frame()
        return host.read_output("fringes"), host.read_output("fringes", "phase")


def luminance(picture):
    return picture[..., :3] @ LUMA


def canvas_xy(size=(W, H)):
    """Pixel centres in units of the canvas's long side, origin at the centre, y down."""
    w, h = size
    ref = max(w, h)
    x = (np.arange(w) + 0.5 - w / 2) / ref
    y = (np.arange(h) + 0.5 - h / 2) / ref
    return np.meshgrid(x, y)


def reference(delta, i1=1.0, i2=1.0, coherence=1.0, fade=1.0, exposure=0.0):
    """The spec's two-beam intensity at delta fringes, as the picture's luminance."""
    i = i1 + i2 + 2 * np.sqrt(i1 * i2) * coherence * fade * np.cos(2 * np.pi * delta)
    return 0.5 * 2.0 ** exposure * i


def sinc_fade(f):
    return np.sinc(f)               # numpy's sinc is sin(pi f) / (pi f)


# --- Physics check 8: nothing plugged in gives straight fringes at Tilt angle and Fringe spacing

@pytest.mark.parametrize("angle", [0.0, 90.0, 30.0])
def test_nothing_plugged_in_gives_straight_fringes_at_tilt_angle_and_fringe_spacing(ctx, angle):
    spacing = 4.0                                   # fringes across the long side (128 px)
    picture, _ = render(ctx, {"tilt_angle": angle, "fringe_spacing": spacing})
    x, y = canvas_xy()
    a = np.radians(angle)
    delta = (x * np.cos(a) + y * np.sin(a)) * spacing
    want = reference(delta, fade=sinc_fade(spacing / W))
    assert luminance(picture) == pytest.approx(want, abs=2e-3)
    assert (picture[..., 3] == 1).all()             # unplugged beams count as full coverage


def test_tilt_fringes_at_zero_degrees_run_down_the_canvas_one_period_per_spacing(ctx):
    picture, _ = render(ctx, {"tilt_angle": 0.0, "fringe_spacing": 4.0})
    lum = luminance(picture)
    assert np.allclose(lum, lum[0], atol=1e-4)                       # every row alike: vertical fringes
    assert lum[0, :96] == pytest.approx(lum[0, 32:], abs=1e-3)      # 128 px / 4 fringes = 32 px a period


# --- Physics checks 1 and 2: fringe visibility from the beams' intensities

def visibility(lum):
    return (lum.max() - lum.min()) / (lum.max() + lum.min())


def test_laser_with_equal_unit_beams_gives_fringe_visibility_1(ctx):
    picture, phase = render(ctx, {"fringe_spacing": 1.0})        # one fringe across: no pixel fade to speak of
    lum = luminance(picture)
    assert visibility(lum) == pytest.approx(1.0, abs=1e-3)
    assert lum.min() == pytest.approx(0.0, abs=1e-3)                # dark fringes are dark
    assert phase[..., 2] == pytest.approx(sinc_fade(1 / W), abs=1e-4)


@pytest.mark.parametrize("i1, i2, coherence, exposure", [(1.0, 0.25, 1.0, 0.0), (4.0, 0.5, 1.0, 1.0),
                                                         (1.0, 1.0, 0.5, 0.0), (0.3, 2.0, 0.8, -2.0)])
def test_unequal_beams_give_visibility_2_sqrt_i1_i2_over_their_sum(ctx, i1, i2, coherence, exposure):
    spacing = 2.0
    picture, phase = render(ctx, {"fringe_spacing": spacing, "coherence": coherence, "exposure": exposure},
                            beam_a=("flat", "picture", {"level": i1}), beam_b=("flat", "picture", {"level": i2}))
    x, _ = canvas_xy()
    fade = sinc_fade(spacing / W)
    want = reference(x * spacing, i1, i2, coherence, fade, exposure)
    assert luminance(picture) == pytest.approx(want, abs=2e-3 * max(1.0, want.max()))
    expected = 2 * np.sqrt(i1 * i2) / (i1 + i2) * coherence
    assert visibility(luminance(picture)) == pytest.approx(expected, abs=2e-3)
    assert phase[..., 2] == pytest.approx(expected * fade, abs=1e-4)      # the Phase output's amplitude


@pytest.mark.parametrize("balance, alone", [(-1.0, 0.75), (1.0, 3.0)])
def test_balance_at_either_end_shows_that_beam_as_it_shows_alone(ctx, balance, alone):
    # the maintainer's decision on #51: a lone beam shows at its own full brightness, so "A only"
    # (-1) is beam A as it shows with no partner, and "B only" (+1) is beam B, without fringes
    picture, _ = render(ctx, {"fringe_spacing": 2.0, "balance": balance},
                        beam_a=("flat", "picture", {"level": 0.75}), beam_b=("flat", "picture", {"level": 3.0}))
    assert luminance(picture) == pytest.approx(alone, rel=1e-4)
    assert picture[..., 3] == pytest.approx(1.0)


def test_balance_at_either_end_of_two_unplugged_beams_is_one_unit_beam(ctx):
    picture, _ = render(ctx, {"fringe_spacing": 2.0, "balance": -1.0})   # A only
    assert luminance(picture) == pytest.approx(1.0, abs=1e-4)             # one unit beam, no fringes


# --- Field-driven Coherence, Balance and Path offset (#28's table): a wire varies them per pixel

def test_a_wire_into_coherence_varies_the_fringe_visibility_per_pixel(ctx):
    # a phase ramp of 1/W cycles a column, at depth 1 on Coherence 0: coherence x / W in column x
    spacing = 4.0                                     # fringes down the canvas (tilt 90): 2 per column
    picture, phase = render(ctx, {"fringe_spacing": spacing, "tilt_angle": 90.0, "coherence": 0.0},
                            fields={"coherence": ("phase_source", "phase", {"freq_x": 1.0 / W})},
                            depth={"coherence": 1.0})
    coherence = np.arange(W) / W
    fade = sinc_fade(spacing / W)
    assert phase[0, :, 2] == pytest.approx(coherence * fade, abs=1e-4)
    lum = luminance(picture)
    seen = (lum.max(axis=0) - lum.min(axis=0)) / (lum.max(axis=0) + lum.min(axis=0))
    assert seen == pytest.approx(coherence * fade, abs=5e-3)          # each column's own visibility


def test_a_wire_into_balance_turns_a_beam_down(ctx):
    # a level-1 picture at depth -1 on Balance 0: Balance -1, A only
    picture, _ = render(ctx, {"fringe_spacing": 2.0}, beam_a=("flat", "picture", {"level": 0.75}),
                        beam_b=("flat", "picture", {"level": 3.0}),
                        fields={"balance": ("flat", "picture", {"level": 1.0})}, depth={"balance": -1.0})
    assert luminance(picture) == pytest.approx(0.75, rel=1e-4)


def test_a_wire_into_path_offset_shifts_the_fringes_as_path_offset_does(ctx):
    # a level-0.5 picture at depth 400 nm: the same fringes as Path offset 200 nm
    driven, _ = render(ctx, {"fringe_spacing": 3.0}, fields={"path_offset": ("flat", "picture", {"level": 0.5})},
                       depth={"path_offset": 400.0})
    offset, _ = render(ctx, {"fringe_spacing": 3.0, "path_offset": 200.0})
    plain, _ = render(ctx, {"fringe_spacing": 3.0})
    assert luminance(driven) == pytest.approx(luminance(offset), abs=1e-4)
    assert np.abs(luminance(driven) - luminance(plain)).max() > 0.1


# --- Physics check 6: fringes finer than a pixel fade to the mean instead of aliasing

@pytest.mark.parametrize("spacing", [160.0, 200.0])           # 1.25 and 1.56 fringes per pixel
def test_tilt_fringes_finer_than_a_pixel_fade_to_the_mean(ctx, spacing):
    picture, phase = render(ctx, {"fringe_spacing": spacing})
    assert luminance(picture) == pytest.approx(1.0, abs=1e-3)
    assert phase[..., 2] == pytest.approx(0.0, abs=1e-4)


def test_phase_fringes_finer_than_a_pixel_fade_to_the_mean(ctx):
    # 0.4 cycles of phase a pixel at 3 wavelengths a cycle: 1.2 fringes a pixel
    picture, _ = render(ctx, {"nm_per_cycle": 1650.0}, beam_a=("phase_source", "phase", {"freq_x": 0.4}))
    assert luminance(picture) == pytest.approx(1.0, abs=1e-3)


def test_fringes_coarser_than_a_pixel_fade_by_sinc(ctx):
    spacing = 64.0                                               # half a fringe a pixel
    picture, _ = render(ctx, {"fringe_spacing": spacing})
    x, _ = canvas_xy()
    want = reference(x * spacing, fade=sinc_fade(0.5))           # 2/pi
    assert luminance(picture) == pytest.approx(want, abs=2e-3)


def test_a_seam_of_whole_cycles_in_a_beams_phase_doesnt_fade_a_line_into_the_picture(ctx):
    params = {"fringe_spacing": 1.0}
    smooth, _ = render(ctx, params, beam_a=("phase_source", "phase", {"freq_x": 0.05}))
    seamed, _ = render(ctx, params, beam_a=("phase_source", "phase", {"freq_x": 0.05, "seam": 3.0}))
    assert luminance(seamed) == pytest.approx(luminance(smooth), abs=1e-3)


# --- Physics check 7: a uniform Picture of luminance L into Path shifts the fringes by L x Path scale

def test_a_uniform_picture_into_path_shifts_the_fringes_by_its_luminance_times_path_scale(ctx):
    beam = ("phase_source", "phase", {"freq_x": 0.05})           # a fringe every 20 px (550 nm a cycle)
    params = {"path_scale": 550.0}
    still, _ = render(ctx, params, beam_a=beam, path=("flat", "picture", {"level": 0.0}))
    shifted, _ = render(ctx, params, beam_a=beam, path=("flat", "picture", {"level": 0.5}))
    # 0.5 x 550 nm = half a fringe = 10 px
    assert luminance(shifted)[:, 10:] == pytest.approx(luminance(still)[:, :-10], abs=2e-3)
    x = np.arange(W)[None, :].repeat(H, 0)
    want = reference(0.05 * x + 0.5 * 550.0 / 550.0, fade=sinc_fade(0.05))
    assert luminance(shifted) == pytest.approx(want, abs=2e-3)


@pytest.mark.parametrize("level, scale, wavelength", [(0.3, 1000.0, 633.0), (1.0, 137.5, 550.0)])
def test_path_shift_is_in_nm_at_any_wavelength(ctx, level, scale, wavelength):
    beam = ("phase_source", "phase", {"freq_x": 0.02})
    picture, phase = render(ctx, {"path_scale": scale, "wavelength": wavelength, "nm_per_cycle": wavelength},
                            beam_a=beam, path=("flat", "picture", {"level": level}))
    x = np.arange(W)[None, :].repeat(H, 0)
    delta = 0.02 * x + level * scale / wavelength
    assert luminance(picture) == pytest.approx(reference(delta, fade=sinc_fade(0.02)), abs=2e-3)
    assert phase[..., 0] == pytest.approx(delta, abs=1e-4)     # the Phase output: delta in fringes


def test_drift_moves_the_path_offset_with_the_clock(ctx):
    drifted, _ = render(ctx, {"fringe_spacing": 3.0, "drift": 275.0}, t=1.0)
    offset, _ = render(ctx, {"fringe_spacing": 3.0, "path_offset": 275.0})
    assert luminance(drifted) == pytest.approx(luminance(offset), abs=1e-4)
    x, _ = canvas_xy()
    want = reference(x * 3.0 + 0.5, fade=sinc_fade(3.0 / W))          # 275 nm is half a 550 nm fringe
    assert luminance(drifted) == pytest.approx(want, abs=2e-3)


# --- Reflected (#763's follow-up): a half wave between the beams at every wavelength

def test_reflected_light_is_a_half_fringe_on_at_every_wavelength(ctx):
    """A laser: Reflected moves the fringes by half a fringe, as a 275 nm path offset does at 550 nm."""
    reflected, phase = render(ctx, {"fringe_spacing": 3.0, "reflected": True})
    offset, _ = render(ctx, {"fringe_spacing": 3.0, "path_offset": 275.0})
    assert luminance(reflected) == pytest.approx(luminance(offset), abs=2e-3)
    plain, plain_phase = render(ctx, {"fringe_spacing": 3.0})
    assert phase[..., 0] == pytest.approx(plain_phase[..., 0] + 0.5, abs=1e-4)   # the phase output agrees
    assert phase[..., 2] == pytest.approx(plain_phase[..., 2], abs=1e-5)         # and its visibility is the same


def test_reflected_white_light_is_black_at_zero_path_and_the_complement_elsewhere(ctx):
    """White light: at zero path difference two equal beams cancel at every wavelength, so the
    thinnest film is black (a 275 nm offset is only right near 550 nm), and everywhere reflected
    and transmitted add up to twice the mean, in luminance (a colour outside the display goes
    towards white at the same luminance, so its components don't add)."""
    flat = ("flat", "picture", {"level": 0.0})
    black, _ = render(ctx, {"light": "white", "reflected": True}, path=flat)
    assert np.abs(black[..., :3]).max() < 1e-3
    offset, _ = render(ctx, {"light": "white", "path_offset": 275.0}, path=flat)
    assert luminance(offset).mean() > 0.02                                       # the old stand-in isn't black
    ramp = ("flat", "picture", {"level": 0.9})                                 # 900 nm: a coloured order
    on, _ = render(ctx, {"light": "white", "reflected": True}, path=ramp)
    off, _ = render(ctx, {"light": "white"}, path=ramp)
    white, _ = render(ctx, {"light": "white", "coherence": 0.0}, path=ramp)
    assert luminance(on) + luminance(off) == pytest.approx(2 * luminance(white), abs=2e-3)
    assert np.abs(on[..., :3] - off[..., :3]).max() > 0.1                       # and they differ: a coloured order


# --- Physics check 9: coverage 0 on one beam lets the other show through without fringes

@pytest.mark.parametrize("uncovered", [("flat", "picture", {"coverage": 0.0}),
                                       ("phase_source", "phase", {"amplitude": 1.0, "coverage": 0.0})])
def test_coverage_0_on_one_beam_lets_the_other_show_through_without_fringes(ctx, uncovered):
    picture, phase = render(ctx, {"fringe_spacing": 4.0}, beam_a=("flat", "picture", {"level": 2.0}),
                            beam_b=uncovered)
    assert luminance(picture) == pytest.approx(2.0, abs=1e-4)           # beam A alone, flat, at its own level
    assert picture[..., 3] == pytest.approx(1.0)
    assert phase[..., 2] == pytest.approx(0.0)


@pytest.mark.parametrize("exposure", [0.0, 1.5])
def test_a_lone_beam_shows_at_its_own_intensity_times_two_to_the_exposure(ctx, exposure):
    # the maintainer's decision on #51: a beam with no partner shows at full brightness, not half
    picture, _ = render(ctx, {"fringe_spacing": 4.0, "exposure": exposure},
                        beam_a=("flat", "picture", {"coverage": 0.0}), beam_b=("flat", "picture", {"level": 0.75}))
    assert luminance(picture) == pytest.approx(0.75 * 2.0 ** exposure, abs=1e-4)


def test_where_both_beams_are_half_covered_the_straight_colour_is_their_mean(ctx):
    picture, _ = render(ctx, {"coherence": 0.0}, beam_a=("flat", "picture", {"level": 1.0, "coverage": 0.5}),
                        beam_b=("flat", "picture", {"level": 3.0, "coverage": 0.5}))
    assert picture[..., 3] == pytest.approx(0.5)
    assert luminance(picture) / picture[..., 3] == pytest.approx(2.0, abs=1e-4)    # premultiplied


def test_alpha_is_the_larger_of_the_beams_coverages(ctx):
    picture, _ = render(ctx, beam_a=("flat", "picture", {"coverage": 0.25}),
                        beam_b=("flat", "picture", {"coverage": 0.6}))
    assert picture[..., 3] == pytest.approx(0.6)


# --- Crossed grids: Path adds to both components of a phase pair, and the fringe terms multiply

def test_crossed_grids_path_shifts_both_fringe_sets_equally_and_the_terms_multiply(ctx):
    fx, fy, level, scale = 0.05, 0.0625, 0.25, 550.0
    picture, phase = render(ctx, {"path_scale": scale},
                            beam_a=("phase_source", "pair", {"freq_x": fx, "freq_y": fy}),
                            beam_b=("phase_source", "pair", {}), path=("flat", "picture", {"level": level}))
    x, y = np.meshgrid(np.arange(W), np.arange(H))
    shift = level * scale / 550.0                                        # a quarter fringe
    dx, dy = fx * x + shift, fy * y + shift
    fade = sinc_fade(fx) * sinc_fade(fy)
    want = 0.5 * (2 + 2 * fade * np.cos(2 * np.pi * dx) * np.cos(2 * np.pi * dy))
    assert luminance(picture) == pytest.approx(want, abs=2e-3)
    assert phase[..., 0] == pytest.approx(dx, abs=1e-4)
    assert phase[..., 1] == pytest.approx(dy, abs=1e-4)
    only_r = 0.5 * (2 + 2 * fade * np.cos(2 * np.pi * dx) * np.cos(2 * np.pi * (fy * y)))
    assert np.abs(want - only_r).max() > 0.5                            # the check can tell


def test_one_phase_on_a_beam_gives_one_fringe_set(ctx):
    picture, phase = render(ctx, beam_a=("phase_source", "phase", {"freq_x": 0.05, "freq_y": 0.0625}),
                            beam_b=("phase_source", "pair", {}), path=("flat", "picture", {"level": 0.0}))
    x = np.arange(W)[None, :].repeat(H, 0)
    assert luminance(picture) == pytest.approx(reference(0.05 * x, fade=sinc_fade(0.05)), abs=2e-3)
    assert phase[..., 1] == pytest.approx(0.0)


def test_a_laser_is_the_colour_of_its_wavelength_at_every_fringe(ctx):
    for wavelength, brightest in ((630.0, 0), (532.0, 1), (450.0, 2)):
        picture, _ = render(ctx, {"wavelength": wavelength, "fringe_spacing": 2.0})
        lit = picture[luminance(picture) > 0.1][:, :3]
        assert (lit.argmax(axis=1) == brightest).all()
        assert (lit > -1e-6).all()                                      # spectral colours desaturate, not clip
        chroma = lit / lit.sum(axis=1, keepdims=True)
        assert np.abs(chroma - chroma[0]).max() < 1e-3


# --- Two Patterns into the beams, as the starter patch has them

def test_two_grid_patterns_into_the_beams_give_crossed_fringes_from_their_phases(ctx):
    patch = {"format": 1, "instances": [
        {"id": "fringes", "module": "interference", "params": {"light": "laser"}},
        {"id": "grid_a", "module": "pattern", "params": {"pattern": "square_grid", "spacing": 0.25, "angle": 10.0}},
        {"id": "grid_b", "module": "pattern", "params": {"pattern": "square_grid", "spacing": 0.5}},
        {"id": "dark", "module": "flat", "params": {"level": 0.0}}],
        "wires": [{"from": ["grid_a", "phase"], "to": ["fringes", "beam_a"]},
                  {"from": ["grid_b", "phase"], "to": ["fringes", "beam_b"]},
                  {"from": ["dark", "picture"], "to": ["fringes", "path"]}]}
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.run_frame()
        picture = host.read_output("fringes")
        a, b = host.read_output("grid_a", "phase"), host.read_output("grid_b", "phase")
    delta = a[..., :2] - b[..., :2]                     # 550 nm a cycle and a 550 nm laser: cycles are fringes
    fade = np.ones((H, W))
    for c in (0, 1):
        gy, gx = np.gradient(delta[..., c])
        fade *= sinc_fade(np.hypot(gx, gy))
    want = 0.5 * (2 + 2 * fade * np.cos(2 * np.pi * delta[..., 0]) * np.cos(2 * np.pi * delta[..., 1]))
    assert np.ptp(delta[..., 1]) > 1                                      # both sets are there
    assert luminance(picture) == pytest.approx(want, abs=5e-3)
