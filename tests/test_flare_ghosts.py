"""The Flare module's ghost tables (#800): reference/flare_ghosts.py and tools/flare_lenses.py.

Run with:  python -m pytest tests/test_flare_ghosts.py -v

What the lens designs must reproduce comes from their patents (focal length, back focus), and what
the first-order matrices must reproduce comes from tracing the same paths ray by ray on the real
spheres with Snell's law, which shares none of their arithmetic.
"""
import importlib.util
import os
import threading

import numpy as np
import pytest

import flare_ghosts  # reference/, which conftest.py puts on the path
from gl_context import standalone_context

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _tool():
    spec = importlib.util.spec_from_file_location("flare_lenses", os.path.join(ROOT, "tools", "flare_lenses.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


flare_lenses = _tool()


# ---- the prescriptions are the patents' --------------------------------------------------------

@pytest.mark.parametrize("key, tolerance", [("doublet", 5e-4), ("gauss", 2e-4), ("zoom", 2e-4)])
def test_a_design_has_the_focal_length_its_patent_states(key, tolerance):
    design = flare_ghosts.lens(key)
    assert flare_ghosts.system(design).focal == pytest.approx(design.focal, rel=tolerance)


def test_the_doublets_stop_is_as_wide_as_its_patent_states():
    """US 1,643,865, Example 3: a diaphragm 8.8 across behind the lens makes it f/9. Here the
    f-number is given and the stop worked out from it."""
    assert 2.0 * flare_ghosts.system(flare_ghosts.lens("doublet")).iris == pytest.approx(8.8, abs=0.05)


def test_the_double_gauss_has_the_back_focus_its_patent_states():
    """US 4,123,144, Example 1: s' = 59.21 for f = 100."""
    assert flare_ghosts.system(flare_ghosts.lens("gauss")).back_focus == pytest.approx(59.21, abs=0.01)


def test_the_retrofocus_has_its_patents_proportions():
    """US 2,649,022, Table I, states F = 100 and a back focal length of 105. Its rows give both 1.1%
    longer, in the stated proportion: the table is the patent's (docs/research/flare-ghosts.md)."""
    system = flare_ghosts.system(flare_ghosts.lens("retrofocus"))
    assert system.focal == pytest.approx(100.0, rel=0.012)
    assert system.back_focus / system.focal == pytest.approx(1.05, rel=1e-3)


@pytest.mark.parametrize("focal", [135.00, 194.01])
def test_the_zoom_has_each_focal_length_its_patent_states(focal):
    """US 5,537,259, first numerical embodiment: f = 72.10 (above), 135.00 and 194.01 at its three
    settings, and a sensor that stays put as it zooms."""
    zoom = flare_ghosts.lens("zoom")
    assert [f for f, _ in zoom.settings] == [135.00, 194.01]
    system = flare_ghosts.system(flare_ghosts.zoomed(zoom, focal))
    assert system.focal == pytest.approx(focal, rel=2e-4)
    assert system.back_focus == pytest.approx(52.5, abs=0.03)


@pytest.mark.parametrize("design", flare_ghosts.LENSES, ids=lambda d: d.key)
def test_a_design_has_a_ghost_for_every_pair_of_surfaces(design):
    """Hullin et al. 2011: n surfaces give n (n - 1) / 2 two-reflection paths."""
    surfaces = {"doublet": 4, "gauss": 10, "retrofocus": 11, "zoom": 33}[design.key]
    found = flare_ghosts.ghosts(design)
    assert len(found) == surfaces * (surfaces - 1) // 2
    assert len({g.pair for g in found}) == len(found)


# ---- the coating -------------------------------------------------------------------------------

def test_a_quarter_wave_layer_reflects_least_at_its_wavelength():
    """Hecht's worked case: on glass of 1.5, magnesium fluoride (1.38) a quarter wave thick leaves
    ((1.38^2 - 1.5) / (1.38^2 + 1.5))^2 = 1.41% at its wavelength, against bare glass's 4%."""
    assert flare_ghosts.reflectance(1.0, 1.5, np.array([532.0]), 532.0)[0] == pytest.approx(0.01411, abs=2e-5)
    assert flare_ghosts.reflectance(1.0, 1.5, np.array([532.0]))[0] == pytest.approx(0.04)
    either_side = flare_ghosts.reflectance(1.0, 1.5, np.array([430.0, 660.0]), 532.0)
    assert (either_side > 0.0145).all() and (either_side < 0.04).all()
    assert flare_ghosts.reflectance(1.5, 1.0, np.array([450.0]), 532.0) == pytest.approx(
        flare_ghosts.reflectance(1.0, 1.5, np.array([450.0]), 532.0))


def test_bare_glass_ghosts_are_white_and_coated_ones_coloured():
    """The 1927 doublet is bare: every wavelength reflects alike but for the glass's dispersion, so
    its ghosts are the light's white, a touch blue. A coated pair reflects least in the middle."""
    bare = flare_ghosts.ghosts(flare_ghosts.lens("doublet"))
    for ghost in bare:
        assert max(ghost.tint) / min(ghost.tint) < 1.12 and ghost.tint[2] > ghost.tint[0]
        assert ghost.reflect == pytest.approx(0.0024, rel=0.15)         # two surfaces of about 5% each
    gauss = flare_ghosts.lens("gauss")
    coats = flare_ghosts.coat_of(gauss)
    coated = [g for g in flare_ghosts.ghosts(gauss) if coats[g.pair[0]] and coats[g.pair[1]]]
    assert len(coated) == 28 and min(max(g.tint) / min(g.tint) for g in coated) > 1.3


def test_only_glass_to_air_surfaces_are_coated():
    gauss = flare_ghosts.lens("gauss")
    coats = flare_ghosts.coat_of(gauss)
    assert [bool(c) for c in coats] == [True, True, True, False, True, True, False, True, True, True]
    assert not flare_ghosts.coat_of(flare_ghosts.lens("doublet")).any()


# ---- first order is the exact trace's limit -----------------------------------------------------

def _near_axis(design, pairs):
    """The worst difference, over `pairs`, between where the matrices put a few rays close to the
    axis and where the exact trace does, as a share of the largest."""
    lay = flare_ghosts.layout(design)
    system = flare_ghosts.system(design, lay)
    y0 = np.array([1.0e-3, -2.0e-3, 0.0, 1.5e-3]) * system.pupil
    angle = np.array([0.0, 1.0e-4, -2.0e-4, 2.0e-4])
    p = np.stack([np.zeros(4), y0, np.zeros(4)], axis=1)
    d = np.stack([np.zeros(4), np.sin(angle), np.cos(angle)], axis=1)
    worst = 0.0
    for pair in pairs:
        *_, m = flare_ghosts.matrices(lay, system.sensor_z, pair)
        xy, alive = flare_ghosts.trace_rays(lay, system, pair, p, d)
        assert alive.all()
        want = m[0, 0] * y0 + m[0, 1] * np.tan(angle)
        worst = max(worst, np.abs(xy[:, 1] - want).max() / np.abs(want).max())
    return worst


@pytest.mark.parametrize("key, every", [("doublet", 1), ("gauss", 1), ("retrofocus", 1), ("zoom", 5)])
def test_the_matrices_are_the_exact_trace_near_the_axis(key, every):
    design = flare_ghosts.lens(key)
    k = len(flare_ghosts.layout(design).z)
    pairs = [None] + [(i, j) for j in range(k) for i in range(j)][::every]
    assert _near_axis(design, pairs) < 2e-4


def test_the_trace_brings_a_light_to_a_focus_where_first_order_says():
    """The picture itself: a light 5 degrees off the axis of the double Gauss lands at f tan(5
    degrees) (its distortion is small) in a spot a few hundredths of a millimetre across, and all
    of the pupil's light arrives."""
    gauss = flare_ghosts.lens("gauss")
    system = flare_ghosts.system(gauss)
    centre, core, reach, share = flare_ghosts.measured(gauss, None, np.radians(5.0), 96)
    assert centre * system.half_diagonal == pytest.approx(100.0 * np.tan(np.radians(5.0)), rel=5e-3)
    assert reach * system.half_diagonal < 0.2
    assert share == pytest.approx(1.0, abs=0.03)


def test_a_slow_lenss_ghost_is_where_and_as_big_as_first_order_says():
    """At f/9 there is little aberration: the doublet's brightest ghost (off its two inner
    surfaces), traced for a light a fifth and a half of the way to the corner, sits at first
    order's place and has first order's radius."""
    doublet = flare_ghosts.lens("doublet")
    system = flare_ghosts.system(doublet)
    ghost = flare_ghosts.table(doublet)[0]
    assert ghost.pair == (1, 2) and ghost.swell == pytest.approx(1.0, abs=0.05)
    for field in (0.2, 0.5):
        angle = np.arctan(field * system.half_diagonal / system.image)
        light = flare_ghosts.measured(doublet, None, angle, 96)
        centre, core, reach, _ = flare_ghosts.measured(doublet, ghost.pair, angle, 96)
        assert centre / light[0] == pytest.approx(ghost.place, rel=0.03)
        assert core == pytest.approx(ghost.lit(), rel=0.25 if field > 0.3 else 0.06)    # the rim cuts into it further out


def test_a_ghost_that_passes_the_iris_three_times_is_its_smallest_image():
    """On the axis the three images of the iris are discs about one centre, so the ghost is the
    smallest. Stopped well down (so first order holds, and no rim cuts it), the traced ghost has
    that radius."""
    gauss = flare_ghosts.lens("gauss")
    ghost = next(g for g in flare_ghosts.ghosts(gauss) if g.pair == (2, 5))
    assert ghost.passes == 3
    _, core, reach, _ = flare_ghosts.measured(gauss, ghost.pair, 0.0, 128, stop=0.25)
    assert core == pytest.approx(abs(ghost.size) * 0.25, rel=0.05)
    assert reach == pytest.approx(abs(ghost.size) * 0.25, rel=0.05)


def test_swell_is_the_traced_ghosts_reach_over_first_orders():
    """The fast designs' near-focus ghosts are spread by aberration: the double Gauss's ghost off
    surfaces 8 and 5, 0.11 of the half diagonal by first order, traces to four times that. The
    figure comes from a fan of rays along one radius; the whole beam, traced as a grid, agrees."""
    gauss = flare_ghosts.lens("gauss")
    by_pair = {g.pair: g for g in flare_ghosts.table(gauss)}
    ghost = by_pair[(4, 7)]
    reach = flare_ghosts.measured(gauss, (4, 7), 0.0, 128)[2]
    assert ghost.swell > 3.0
    assert ghost.swell * ghost.lit() == pytest.approx(reach, rel=0.1)
    unswollen = next(g for g in flare_ghosts.ghosts(gauss) if g.pair == (4, 7))
    assert ghost.level == pytest.approx(unswollen.level / ghost.swell ** 2)


# ---- the table and its file --------------------------------------------------------------------

@pytest.mark.parametrize("design", flare_ghosts.LENSES, ids=lambda d: d.key)
def test_the_table_is_the_brightest_sixteen_at_most(design):
    kept = flare_ghosts.table(design)
    assert len(kept) == min(flare_ghosts.GHOSTS, len(flare_ghosts.ghosts(design)))
    assert [g.level for g in kept] == sorted((g.level for g in kept), reverse=True)
    for ghost in kept:
        assert all(v >= 0.0 for v in ghost.tint) and ghost.level > 0.0
        assert abs(ghost.size) > 0.0 and abs(ghost.size2) > 0.0


def test_a_ghost_cut_by_two_shapes_sits_between_them_and_goes_where_they_part():
    """The double Gauss's ghost off surfaces 9 and 2 passes the iris three times, and two of its
    images, much the same size, sit at 0.98 and 2.11 times the light's place. A fifth of the way
    to the corner they overlap and the traced ghost is in the overlap; half way they have all but
    parted, and the trace finds nothing."""
    gauss = flare_ghosts.lens("gauss")
    system = flare_ghosts.system(gauss)
    ghost = next(g for g in flare_ghosts.ghosts(gauss) if g.pair == (1, 8))
    assert ghost.passes == 3 and not ghost.by_rim
    assert (ghost.place, ghost.place2) == pytest.approx((0.98, 2.11), abs=0.01)
    near = flare_ghosts.measured(gauss, ghost.pair, np.arctan(0.2 * system.half_diagonal / system.image), 96)
    assert near[0] == pytest.approx(ghost.middle(0.2), abs=0.05)
    assert abs(ghost.middle(0.5) - (0.5 * ghost.place + ghost.lit())) < 0.02        # a sliver at the first's edge is left
    assert flare_ghosts.measured(gauss, ghost.pair, np.arctan(0.5 * system.half_diagonal / system.image), 96) is None


def test_the_picture_puts_each_ghost_on_the_line_through_the_centre():
    """render() draws a ghost at its place times the light's place: the doublet's brightest, place
    1.1, just beyond the light from the centre, and nothing at the mirror point."""
    doublet = flare_ghosts.lens("doublet")
    ghost = flare_ghosts.table(doublet)[0]
    light = (-0.3, 0.2)
    picture = flare_ghosts.render(doublet, light, 320, 180, found=[ghost])
    x, y, _ = flare_ghosts._frame(320, 180)

    def at(px, py):
        return picture[np.argmin(np.abs(y[:, 0] - py)), np.argmin(np.abs(x[0] - px))]

    off_light = (ghost.place * light[0] + 0.8 * ghost.lit() * 0.6, ghost.place * light[1] - 0.8 * ghost.lit() * 0.8)
    assert at(*off_light) == pytest.approx(np.array(ghost.tint) / ghost.swell ** 2, rel=1e-6)
    assert not at(-off_light[0], -off_light[1]).any()
    assert at(*light) == pytest.approx(1.0 + np.array(ghost.tint) / ghost.swell ** 2)


def test_the_shader_file_is_current():
    """shaders/FlareLenses.glsl is what tools/flare_lenses.py writes from the reference."""
    assert flare_lenses.current(), "run: python tools/flare_lenses.py"


def test_same_allows_a_last_digit_and_nothing_else():
    assert flare_lenses.same("vec4(1.2345, -0.5000)", "vec4(1.2346, -0.5001)")
    assert flare_lenses.same("vec4(1.234e-07)", "vec4(1.235e-07)")
    assert not flare_lenses.same("vec4(1.234e-07)", "vec4(9.000e-06)")
    assert not flare_lenses.same("vec4(1.2345, -0.5000)", "vec4(1.2445, -0.5000)")
    assert not flare_lenses.same("vec4(1.2345)", "vec3(1.2345)")


def test_the_shader_file_compiles_and_holds_the_tables():
    """The include as a module would use it: under the host's #version 330 core, a fragment shader
    that reads every table compiles, and a row comes back as the reference has it. On a thread of
    its own, so that releasing the context leaves this thread's alone (gl_context.check_context)."""
    outcome = []

    def run():
        try:
            _compile_and_read()
        except BaseException as e:          # pytest's skip and fail are BaseExceptions
            outcome.append(e)

    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    if outcome:
        raise outcome[0]


def _compile_and_read():
    ctx = standalone_context(330)
    try:
        with open(flare_lenses.OUT, encoding="utf-8") as f:
            include = f.read()
        gauss = [d.key for d in flare_ghosts.LENSES].index("gauss")
        program = ctx.program(
            vertex_shader="#version 330 core\nin vec2 in_pos;\nvoid main() { gl_Position = vec4(in_pos, 0.0, 1.0); }\n",
            fragment_shader="#version 330 core\n" + include + f"""
                out vec4 colour;
                void main() {{
                    int r = {gauss} * FLARE_GHOSTS + 1;
                    colour = vec4(FLARE_CUTS[r].xy, FLARE_TINT[r].a, FLARE_FRINGE[r].z + float(FLARE_COUNT[{gauss}]));
                }}""")
        target = ctx.framebuffer(color_attachments=[ctx.texture((1, 1), 4, dtype="f4")])
        target.use()
        quad = ctx.buffer(np.array([-1, -1, 3, -1, -1, 3], dtype="f4").tobytes())
        ctx.vertex_array(program, [(quad, "2f", "in_pos")]).render()
        got = np.frombuffer(target.read(components=4, dtype="f4"), dtype="f4")
        ghost = flare_ghosts.table(flare_ghosts.lens("gauss"))[1]
        assert got == pytest.approx([ghost.place, ghost.size, ghost.swell, float(ghost.by_rim) + 16.0], abs=6e-3)
    finally:
        ctx.release()
