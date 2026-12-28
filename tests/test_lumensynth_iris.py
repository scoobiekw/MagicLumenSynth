"""The aperture shape shaders/Iris.glsl gives Depth of field and Flare (scoobiekw/MagicLumenSynth#802),
against its NumPy twin (reference/iris.py) and against what an iris is.

Needs an OpenGL 3.3 context (moderngl): it skips without one, except on CI, where REQUIRE_GL makes that a failure."""
import os

import numpy as np
import pytest

import iris as reference
from gl_context import standalone_context
from lumensynth.prelude import PRELUDE
from lumensynth.prelude import shared_shader

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

BLADES = [0, *range(3, 13)]             # 0: round
CURVES = (0.0, 0.5, 1.0)
TURNS = (0.0, 0.3, -1.3, np.pi / 2)     # radians
TOLERANCE = 1e-3                        # in radii of the CoC: under 0.2 px at a 200 px radius

FRAGMENT = """
uniform sampler2D points;
uniform int blades;
uniform float curve, turn, coc;
layout(location = 0) out vec4 value;
void main()
{
    irisSet(blades, curve, turn);
    vec2 u = texelFetch(points, ivec2(gl_FragCoord.xy), 0).xy;
    float angle = atan(u.y, u.x);
    value = vec4(irisSd(irisFlip(u, coc)), irisRadius(angle), irisScatterRadius(angle, coc), irisSpiralRadius(angle));
}
"""
VERTEX = """#version 330 core
void main() { gl_Position = vec4(vec2((gl_VertexID << 1) & 2, gl_VertexID & 2) * 2.0 - 1.0, 0.0, 1.0); }
"""


@pytest.fixture(scope="module")
def ask():
    """ask(points, blades, curve, turn, coc) -> the shader's (sd of the flipped point, radius,
    scatter radius, spiral radius) at each of the (n, 2) points, as columns. The prelude comes
    first, as in a module: the include has to compile beside it."""
    ctx = standalone_context(330)
    prog = ctx.program(vertex_shader=VERTEX, fragment_shader=PRELUDE + shared_shader("Iris.glsl") + FRAGMENT)
    vao = ctx.vertex_array(prog, [])

    def run(points, blades, curve=0.0, turn=0.0, coc=-1.0):
        points = np.asarray(points, np.float32).reshape(-1, 2)
        n, w = len(points), min(len(points), 1024)
        h = (n + w - 1) // w
        data = np.zeros((h * w, 2), np.float32)
        data[:n] = points
        tex = ctx.texture((w, h), 2, data.tobytes(), dtype="f4")
        target = ctx.texture((w, h), 4, dtype="f4")
        fbo = ctx.framebuffer(color_attachments=[target])
        fbo.use()
        tex.use(0)
        for name, value in (("points", 0), ("blades", blades), ("curve", float(curve)), ("turn", float(turn)),
                            ("coc", float(coc))):
            if name in prog:
                prog[name].value = value
        vao.render(vertices=3)
        out = np.frombuffer(fbo.read(components=4, dtype="f4"), np.float32).reshape(h * w, 4)[:n].copy()
        for o in (fbo, target, tex):
            o.release()
        return out
    yield run
    ctx.release()


def grid(n, span):
    """(n*n, 2) points, cell centres over -span .. span, and the cell's side."""
    h = 2.0 * span / n
    at = -span + (np.arange(n) + 0.5) * h
    return np.stack(np.meshgrid(at, at), axis=-1).reshape(-1, 2), h


def turned(points, angle):
    c, s = np.cos(angle), np.sin(angle)
    return points @ np.array([[c, s], [-s, c]])


POINTS, _ = grid(60, 1.8)       # even: never the very centre, where a shader's atan(0, 0) is undefined


@pytest.mark.parametrize("blades", BLADES)
@pytest.mark.parametrize("curve", CURVES)
def test_the_shader_matches_the_numpy_twin(ask, blades, curve):
    x, y = POINTS[:, 0], POINTS[:, 1]
    angle = np.arctan2(y, x)
    for turn in TURNS:
        want = reference.Iris(blades, curve, turn)
        for coc in (-1.0, 1.0):
            got = ask(POINTS, blades, curve, turn, coc)
            np.testing.assert_allclose(got[:, 0], want.sd(*reference.flip(x, y, coc)), atol=TOLERANCE)
            np.testing.assert_allclose(got[:, 1], want.radius(angle), atol=TOLERANCE)
            np.testing.assert_allclose(got[:, 2], want.scatter_radius(angle, coc), atol=TOLERANCE)
            np.testing.assert_allclose(got[:, 3], want.spiral_radius(angle), atol=TOLERANCE)


@pytest.mark.parametrize("blades", BLADES)
@pytest.mark.parametrize("curve", CURVES)
def test_the_area_is_the_unit_disc_s_whatever_the_shape(ask, blades, curve):
    """The shader's own shape, counted on a fine grid (a ramp one cell wide across the edge), so
    the constants it normalises with are checked, not repeated."""
    points, h = grid(512, 1.7)
    cover = np.clip(0.5 - ask(points, blades, curve, 0.2)[:, 0] / h, 0.0, 1.0)
    assert cover.sum(dtype=np.float64) * h * h == pytest.approx(np.pi, rel=1e-3)


@pytest.mark.parametrize("blades", [3, 4, 5, 6, 7, 12])
def test_the_boundary_is_where_the_distance_is_zero(ask, blades):
    angle = np.linspace(-np.pi, np.pi, 361)
    ring = np.stack([np.cos(angle), np.sin(angle)], axis=1)
    radius = ask(ring, blades, 0.4, 0.7)[:, 1]
    assert np.abs(ask(ring * radius[:, None], blades, 0.4, 0.7)[:, 0]).max() < TOLERANCE


def test_a_round_iris_and_a_full_blade_curve_are_the_circle(ask):
    want = np.hypot(POINTS[:, 0], POINTS[:, 1]) - 1.0
    for blades, curve in ((0, 0.0), (2, 0.0), (3, 1.0), (8, 1.0)):
        np.testing.assert_allclose(ask(POINTS, blades, curve)[:, 0], want, atol=TOLERANCE)


def test_a_corner_points_up_and_iris_rotate_turns_clockwise(ask):
    far = float(reference.Iris(3).scale)                    # a triangle's corner: 1.56
    up, right = (0.0, 0.95 * far), (0.95 * far, 0.0)
    sd = ask([up, right], 3, turn=0.0)[:, 0]
    assert sd[0] < 0 < sd[1]
    sd = ask([up, right], 3, turn=np.pi / 2)[:, 0]          # y is up, so a quarter turn clockwise points it right
    assert sd[1] < 0 < sd[0]


@pytest.mark.parametrize("blades", [4, 6, 8, 10, 12])
def test_an_even_count_has_its_own_symmetry_and_looks_the_same_flipped(ask, blades):
    behind = ask(POINTS, blades, 0.0, 0.1, coc=-1.0)[:, 0]
    np.testing.assert_allclose(ask(turned(POINTS, 2 * np.pi / blades), blades, 0.0, 0.1)[:, 0], behind, atol=TOLERANCE)
    np.testing.assert_allclose(ask(POINTS, blades, 0.0, 0.1, coc=1.0)[:, 0], behind, atol=TOLERANCE)


@pytest.mark.parametrize("blades", [3, 5, 7, 9, 11])
def test_an_odd_count_points_the_other_way_in_front_of_focus(ask, blades):
    """A corner up behind focus is a corner down in front of it."""
    want = reference.Iris(blades)
    near_corner = (want.scale * want.inradius + want.scale) / 2     # past the edge's middle, short of the corner
    up, down = (0.0, near_corner), (0.0, -near_corner)
    behind = ask([up, down], blades, coc=-1.0)[:, 0]
    front = ask([up, down], blades, coc=1.0)[:, 0]
    assert behind[0] < 0 < behind[1]
    assert front[1] < 0 < front[0]


@pytest.mark.parametrize("blades, curve", [(3, 0.0), (5, 0.3), (6, 0.0), (0, 0.0)])
@pytest.mark.parametrize("coc", [-7.0, 7.0])
def test_a_gather_reaches_a_pixel_exactly_where_the_source_s_disc_covers_it(ask, blades, curve, coc):
    """Scatter as gather: from a pixel, a source at `offset` reaches it (nearer than |coc| x its
    scatter radius) exactly where the source's own disc covers the pixel, which lies at -offset from it."""
    offsets, _ = grid(40, 12.0)
    disc = ask(-offsets / abs(coc), blades, curve, 0.4, coc)[:, 0]          # the disc, asked at the pixel
    reach = abs(coc) * ask(offsets / abs(coc), blades, curve, 0.4, coc)[:, 2]
    sure = np.abs(disc) > 0.01
    np.testing.assert_array_equal((np.hypot(offsets[:, 0], offsets[:, 1]) < reach)[sure], disc[sure] < 0)


@pytest.mark.parametrize("blades", BLADES)
def test_a_gather_places_samples_as_far_as_either_side_of_focus_reaches(ask, blades):
    front = ask(POINTS, blades, 0.0, 0.2, coc=1.0)[:, 2]
    behind = ask(POINTS, blades, 0.0, 0.2, coc=-1.0)
    assert (behind[:, 3] >= np.maximum(front, behind[:, 2]) - TOLERANCE).all()
    assert behind[:, 3].max() <= reference.Iris(blades).scale + TOLERANCE


def test_the_stoatworks_notice_is_in_the_shader_and_the_notices():
    with open(os.path.join(ROOT, "THIRD_PARTY_NOTICES.md"), encoding="utf-8") as f:
        notices = f.read()
    with open(os.path.join(ROOT, "shaders", "Iris.glsl"), encoding="utf-8") as f:
        header = f.read()
    for text in (notices, header):
        for part in ("Copyright (c) 2026 Stoatworks Labs", "github.com/stoatworks-labs/hyacinth", "2fce194",
                     "github.com/stoatworks-labs/gaffer", "9c7328f"):
            assert part in text, part


@pytest.mark.parametrize("script, sep", [("build_lumensynth.bat", ";"), ("build_lumensynth_mac.sh", ":")])
def test_the_builds_carry_the_include(script, sep):
    with open(os.path.join(ROOT, script), encoding="utf-8") as f:
        assert f'--add-data "shaders/Iris.glsl{sep}shaders"' in f.read()
