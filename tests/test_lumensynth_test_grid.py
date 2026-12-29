"""The Test grid source module: a flat ground color over the whole canvas with a grid of true squares,
round circles and lines on the canvas's edge, for setting up projectors and judging a blend. It is
wired into Mappings like any picture (the Mapping's own Test card is something else).

The design these expect (GLOSSARY "Test grid"): `squares` squares down the canvas's height, the
grid symmetric about the canvas's center; lines `line_width` px wide on a 1080-line canvas, the
two center lines twice that; one large circle in the middle, and three rows of circles an eighth of
the height across, touching, a quarter, half and three quarters of the way down. Black ground and white lines make the picture the lines'
coverage, so most tests read that."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402

BLEND = os.path.join(ROOT, "patches", "mapping_two_projector_blend.json")
# sRGB 0x80 = 128/255, decoded to linear light: ((0.50196 + 0.055) / 1.055) ** 2.4
GRAY_LINEAR = 0.2158605
ANGLES = (30, 45, 60, 120, 135, 150, 210, 225, 240, 300, 315, 330)      # clear of the two center lines


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def drawn(ctx, size=(1920, 1080), **params):
    """A Test grid alone on a `size` canvas: (height, width, 4), linear, top row first."""
    patch = {"format": 4, "instances": [{"id": "grid", "module": "test_grid", "params": params}], "wires": []}
    with Host(size, ctx=ctx, senders=Senders()) as host:
        host.load_patch(patch)
        host.run_frame()
        return host.read_output("grid")


def coverage(ctx, size=(1920, 1080), **params):
    """How much of each pixel the lines and circles cover, 0..1: white lines on black."""
    return drawn(ctx, size, color="#000000", line_color="#ffffff", **params)[..., 0]


def runs(profile):
    """(center, width) of each run of covered px along a line of coverage: the center in px from
    the start, the width the coverage summed."""
    on = np.flatnonzero(profile > 1e-3)
    groups = np.split(on, np.flatnonzero(np.diff(on) > 1) + 1)
    return [(float(np.average(g + 0.5, weights=profile[g])), float(profile[g].sum())) for g in groups]


def circle_crossing(y, height):
    """Whether a run at `y` down a column near an edge is a row's circle, not a grid line."""
    return any(height / 40 < abs(y - height * q / 4) < height / 12 for q in (1, 2, 3))


def sample(cov, x, y):
    """`cov` at points (x, y), px from the top left, between pixel centers."""
    x0, y0 = np.floor(x - 0.5).astype(int), np.floor(y - 0.5).astype(int)
    fx, fy = x - 0.5 - x0, y - 0.5 - y0
    top = cov[y0, x0] * (1 - fx) + cov[y0, x0 + 1] * fx
    bottom = cov[y0 + 1, x0] * (1 - fx) + cov[y0 + 1, x0 + 1] * fx
    return top * (1 - fy) + bottom * fy


def radius_along(cov, center, angle, near, far):
    """How far from `center` the ring lies along `angle` degrees, looking from `near` to `far` px."""
    r = np.arange(near, far, 0.1)
    a = np.radians(angle)
    at = sample(cov, center[0] + r * np.cos(a), center[1] + r * np.sin(a))
    assert at.max() > 0.5, f"no ring at {angle}° between {near} and {far} px of {center}"
    first = np.flatnonzero(at > 0.05)
    first = first[:np.argmax(np.diff(first, append=first[-1] + 2) > 1) + 1]     # the first run only
    return float(np.average(r[first], weights=at[first]))


# ------------------------------------------------------------------ the grid
@pytest.mark.parametrize("size", [(1920, 1080), (3240, 540)], ids=["16:9", "6:1"])
def test_the_grid_is_of_true_squares_centered_on_the_canvas(ctx, size):
    w, h = size
    cov = coverage(ctx, size)                               # 8 squares down the height
    cell = h / 8
    across = [c for c, _ in runs(cov[h // 36])]             # a row through the top squares, above the circles
    inner = np.array(across[1:-1])                          # without the two edge lines
    np.testing.assert_allclose(np.diff(inner), cell, atol=0.01)
    assert np.abs(inner - w / 2).min() < 0.01               # a line through the center
    assert inner[0] - cell < 1 and inner[-1] + cell > w - 1  # out to both edges
    # down a column: the circles' crossings (between h/40 and h/12 from a row's middle) aside
    down = [c for c, _ in runs(cov[:, h // 36]) if not circle_crossing(c, h)]
    np.testing.assert_allclose(down[1:-1], [k * cell for k in range(1, 8)], atol=0.01)


def test_squares_says_how_many_go_down_the_height_and_the_grid_stays_centered(ctx):
    cov = coverage(ctx, squares=5)                          # odd: the center is a square's middle
    across = np.array([c for c, _ in runs(cov[30])][1:-1])
    cell = 1080 / 5
    steps = (across - 960) / cell
    steps = steps[np.abs(steps) > 1e-3]                     # the heavy center line aside
    np.testing.assert_allclose(steps % 1.0, 0.5, atol=1e-3)
    # 15 px in from their centers, the rows' circles cross this column 65.8 px above and below
    down = [c for c, _ in runs(cov[:, 30]) if min(abs(abs(c - y) - 65.8) for y in (270, 540, 810)) > 5]
    np.testing.assert_allclose(down[1:-1], [216, 432, 540, 648, 864], atol=0.01)     # 540: the center line


@pytest.mark.parametrize("height, normal", [(540, 1.0), (1080, 2.0), (2160, 4.0)])
def test_line_widths_grow_with_the_canvas_height_and_the_center_lines_are_twice_as_wide(ctx, height, normal):
    cov = coverage(ctx, (height, height))
    widths = {round(c): width for c, width in runs(cov[height // 36])}
    assert widths[round(height / 2)] == pytest.approx(2 * normal, abs=0.01)
    assert widths[round(height / 2 + height / 8)] == pytest.approx(normal, abs=0.01)
    column = {round(c): width for c, width in runs(cov[:, height // 36])}
    assert column[round(height / 2)] == pytest.approx(2 * normal, abs=0.01)


def test_line_width_sets_the_lines_and_never_thins_them_below_a_pixel(ctx):
    for params, size, want in (({"line_width": 6}, (1920, 1080), 6.0), ({"line_width": 1}, (540, 540), 1.0)):
        cov = coverage(ctx, size, **params)
        middle = size[0] / 2 + size[1] / 8
        assert dict((round(c), width) for c, width in runs(cov[size[1] // 36]))[round(middle)] \
            == pytest.approx(want, abs=0.01)


def test_a_line_is_on_the_canvas_edge_all_round(ctx):
    cov = coverage(ctx)
    for edge in (cov[0], cov[1], cov[-1], cov[-2], cov[:, 0], cov[:, 1], cov[:, -1], cov[:, -2]):
        np.testing.assert_array_equal(edge, 1.0)
    assert cov[30, 7] == 0.0 and cov[30, -8] == 0.0


# ------------------------------------------------------------------ the circles
@pytest.mark.parametrize("size", [(1920, 1080), (3240, 540)], ids=["16:9", "6:1"])
def test_the_large_circle_in_the_middle_is_round(ctx, size):
    w, h = size
    cov = coverage(ctx, size, squares=2)                    # no grid line inside it but the center ones
    clear = [a + q for q in (0, 180) for a in (15, 20, 55, 65, 75, 105, 115, 125, 160, 165)]     # of the rows
    radii = [radius_along(cov, (w / 2, h / 2), a, 0.4 * h, 0.475 * h) for a in clear]
    assert max(radii) - min(radii) < 0.5, radii
    assert radii[0] > 0.4 * h                               # large


@pytest.mark.parametrize("size", [(1920, 1080), (3240, 540)], ids=["16:9", "6:1"])
def test_the_rows_of_circles_are_round_and_equal(ctx, size):
    w, h = size
    cov = coverage(ctx, size, squares=2)
    for k, y in ((-5, h / 4), (0, h / 2), (2, h / 2), (5, 3 * h / 4)):     # clear of the large circle
        radii = [radius_along(cov, (w / 2 + k * h / 8, y), a, 0.02 * h, 0.08 * h) for a in ANGLES]
        np.testing.assert_allclose(radii, h / 16, atol=0.5)


@pytest.mark.parametrize("size", [(540, 540), (960, 540), (1500, 540), (3240, 540)],
                         ids=["1:1", "16:9", "two projectors", "6:1"])
def test_every_stretch_a_quarter_of_the_height_wide_has_a_whole_circle(ctx, size):
    """In each of the three rows: so every projector, and every overlap at least that wide (the
    blend helper's 15 % between columns is wider), has one to judge geometry by."""
    w, h = size
    cov = coverage(ctx, size, squares=2)
    radius, a = h / 16, np.radians(ANGLES)
    stretch = h / 4 + 2                                     # +2: the pixel of margin asked for below
    for y in (h / 4, h / 2, 3 * h / 4):
        whole = [c for c in (w / 2 + k * h / 8 for k in range(-60, 61))
                 if radius + 1 <= c <= w - radius - 1
                 and sample(cov, c + radius * np.cos(a), y + radius * np.sin(a)).min() > 0.4]
        spans = [(c - radius, c + radius) for c in whole]
        assert spans[0][1] <= stretch and w - spans[-1][0] <= stretch
        assert max(b[1] - a_[0] for a_, b in zip(spans, spans[1:])) <= stretch


@pytest.mark.parametrize("rows", [2, 3])
def test_stacked_projectors_each_have_a_whole_circle(ctx, rows):
    """Rows at the blend helper's 15 % overlap: each part is 1 / (n - (n - 1) 0.15) of the height."""
    cov = coverage(ctx, squares=2)
    part = 1080 / (rows - (rows - 1) * 0.15)
    radius, a = 1080 / 16, np.radians(ANGLES)
    for i in range(rows):
        top = i * part * 0.85
        assert any(top <= y - radius and y + radius <= top + part
                   and sample(cov, 1230 + radius * np.cos(a), y + radius * np.sin(a)).min() > 0.4
                   for y in (270, 540, 810)), f"row {i} of {rows}"


# ------------------------------------------------------------------ the colors
def test_away_from_the_lines_the_ground_is_one_value_to_the_last_bit(ctx):
    got = drawn(ctx)
    ground = got[30, 75]
    np.testing.assert_allclose(ground, [GRAY_LINEAR] * 3 + [1.0], atol=1e-6)     # mid gray, opaque
    rows = [got[4:60], got[1020:1076]]                      # the top and bottom squares, above and below the circles
    for band in rows:
        for x in range(19, 1800, 135):                      # between the grid's verticals (15, 150, ...)
            assert (band[:, x:x + 127] == ground).all()
    assert (got[140:198, 19:142] == ground).all() and (got[882:940, 1779:1901] == ground).all()
    assert (got[..., :3] == ground[:3]).all(axis=-1).mean() > 0.9
    assert (got[..., :3] >= ground[:3]).all()               # white lines only lighten it: no ringing
    np.testing.assert_array_equal(got[..., 3], 1.0)


def test_at_lines_0_only_the_flat_ground_is_left(ctx):
    got = drawn(ctx, lines=0)
    assert np.unique(got.reshape(-1, 4), axis=0).shape == (1, 4)
    np.testing.assert_allclose(got[0, 0], [GRAY_LINEAR] * 3 + [1.0], atol=1e-6)


def test_lines_fades_the_lines_and_circles_toward_the_ground_in_linear_light(ctx):
    full = drawn(ctx, color="#000000", line_color="#ff0000")
    half = drawn(ctx, color="#000000", line_color="#ff0000", lines=0.5)
    np.testing.assert_allclose(half[..., :3], full[..., :3] * 0.5, atol=1e-6)
    np.testing.assert_allclose(full[0, 0], [1.0, 0.0, 0.0, 1.0], atol=1e-6)
    assert full[..., 1:3].max() == 0.0


# ------------------------------------------------------------------ in the app
def test_the_add_menu_lists_test_grid_under_sources(ctx):
    with Host((64, 36), ctx=ctx, senders=Senders()) as host:
        host.load_patch({"format": 4, "instances": [{"id": "grid", "module": "test_grid"}], "wires": []})
        menu = node_graph.describe(host)["menu"]
    sources = next(g for g in menu if g["label"] == "Sources")
    assert any(i.get("module") == "test_grid" and i["label"] == "Test grid" for i in sources["items"])


@pytest.mark.parametrize("lines", [0, 1])
def test_through_the_two_projector_blend_the_two_outputs_add_up_to_the_grid_again(ctx, lines):
    """What the projectors are sent, laid over each other at their 840 px overlap and added in
    linear light, is the Test grid again: flat ground at lines 0, and the lines where they were."""
    with open(BLEND, encoding="utf-8") as f:
        patch = json.load(f)
    patch["instances"].append({"id": "grid", "module": "test_grid", "params": {"lines": lines}})
    patch["wires"] = [w for w in patch["wires"] if w["to"][0] not in ("left", "right")]
    patch["wires"] += [{"from": ["grid", "picture"], "to": [m, "picture1"]} for m in ("left", "right")]
    with Host((3000, 1080), ctx=ctx, senders=Senders()) as host:
        host.load_patch(patch)
        host.run_frame()
        grid = host.read_output("grid")[..., :3]
        left, right = (linear(host.sent_frame(m)) for m in ("left", "right"))
    assert left.shape == right.shape == (1080, 1920, 3)
    np.testing.assert_allclose(grid[30, 75], GRAY_LINEAR, atol=1e-3)            # a grid was drawn
    assert grid.max() == pytest.approx(1.0 if lines else GRAY_LINEAR, abs=1e-3)
    wall = np.zeros((1080, 3000, 3))
    wall[:, :1920] += left
    wall[:, 1080:] += right
    # the sent frames are rounded to 8 bits: a step is 0.0037 linear at mid gray, 0.009 at white
    np.testing.assert_allclose(wall, grid, atol=0.01)
    if lines == 0:
        np.testing.assert_allclose(wall, GRAY_LINEAR, atol=0.004)
        # and both projectors do fade: each gives half the light in the middle of the overlap
        np.testing.assert_allclose([left[300, 1500, 0], right[300, 1500 - 1080, 0]], GRAY_LINEAR / 2, atol=0.003)


def linear(sent):
    """An Output's sent frame (sRGB, 8-bit) as linear light."""
    c = sent[..., :3] / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
