"""The Test grid source module: test patterns at the canvas's size, for setting up projectors and
judging a blend. It is wired into Mappings like any picture (the Mapping's own Test card is
something else).

The design these expect (GLOSSARY "Test grid"): a `pattern` choice of grid, color bars, gray ramp,
red, green, blue or checkerboard. The grid is `squares` true squares down the canvas's height on a flat
`background`, with a grid line through the center both ways; lines `line_width` px wide on a
1080-line canvas, the two center lines twice that and the border four times; and, with `circles`
on, circles a canvas height across, one in the middle and more side by side out to both edges, cut
off where the canvas ends. Black background and white lines make the picture the lines' coverage,
so most grid tests read that.

The gray ramp is eleven steps of a tenth, rising across the top half and falling across the bottom,
so a waveform monitor draws a stepped X. The checkerboard is for LED walls and is measured in canvas
px: tiles of `tile_width` x `tile_height` in `checker_1` and `checker_2`, counted from the top left
corner as panels are, with a line `line_width` px wide on every tile's edge. Every tile names itself
in a 5 x 7 pixel font, as `labels` says: "A1", a letter for its column and a number for its row, A1
at the top left, B1 beside it and A2 below it; "1.1", its column and row as numbers; or "off". A name
is 28 px tall in the tile's bottom left, a tenth of the tile in from both edges; where the longest
name of the wall needs it, the space shrinks first (to 4 px), then the font, 7 px at a time."""
import json
import math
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
    return drawn(ctx, size, background="#000000", line_color="#ffffff", **params)[..., 0]


def runs(profile):
    """(center, width) of each run of covered px along a line of coverage: the center in px from
    the start, the width the coverage summed."""
    on = np.flatnonzero(profile > 1e-3)
    groups = np.split(on, np.flatnonzero(np.diff(on) > 1) + 1)
    return [(float(np.average(g + 0.5, weights=profile[g])), float(profile[g].sum())) for g in groups]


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


def line_px(height):
    """A line's width, px, at the default `line_width` on a canvas `height` high."""
    return max(2.0 * height / 1080.0, 1.0)


def width_at(profile, at):
    """The width of the run of `profile` centered at `at` px."""
    found = [width for c, width in runs(profile) if abs(c - at) < 0.1]
    assert len(found) == 1, (at, runs(profile))
    return found[0]


def not_grid(profile, center, cell):
    """The centers of the runs of `profile` (a row) that are no grid line, the border's two aside."""
    return [c for c, _ in runs(profile)[1:-1] if min((c - center) % cell, (center - c) % cell) > 3]


# ------------------------------------------------------------------ the grid
@pytest.mark.parametrize("size", [(1920, 1080), (3240, 540)], ids=["16:9", "6:1"])
@pytest.mark.parametrize("squares", [2, 9, 16, 32, 64])
def test_the_grid_is_of_true_squares_as_many_down_the_height_as_asked(ctx, size, squares):
    w, h = size
    cov = coverage(ctx, size, squares=squares, circles=False)
    cell = h / squares
    # down a column half a square from the center: the grid's lines, out from a line through the
    # middle, and the border at both ends. An odd number leaves half a square at the top and bottom
    down = [c for c, _ in runs(cov[:, int(w / 2 + cell / 2)])]
    odd = squares % 2
    np.testing.assert_allclose(down[1:-1], [(k + odd / 2) * cell for k in range(1 - odd, squares)], atol=0.01)
    # across a row half a square above the center: the same spacing, out to both edges
    across = [c for c, _ in runs(cov[int(h / 2 - cell / 2)])[1:-1]]
    np.testing.assert_allclose(np.diff(across), cell, atol=0.01)
    assert np.abs(np.array(across) - w / 2).min() < 0.01
    assert across[0] <= cell + 0.01 and across[-1] >= w - cell - 0.01


def test_there_are_16_squares_down_the_height_and_circles_unless_asked(ctx):
    np.testing.assert_array_equal(coverage(ctx), coverage(ctx, squares=16, circles=True, pattern="grid"))


def test_circles_off_leaves_the_grid_and_border_alone(ctx):
    size = (3240, 1080)
    without, with_circles = coverage(ctx, size, circles=False), coverage(ctx, size)
    assert not_grid(without[168], 1620, 67.5) == []
    assert (without <= with_circles).all() and (without != with_circles).any()
    np.testing.assert_array_equal(without[:8], 1.0)                             # the border stays
    assert without[540, 100] == 1.0 and without[100, 1620] == 1.0             # and the center lines


@pytest.mark.parametrize("height", [540, 1080, 2160])
def test_line_widths_grow_with_the_canvas_height_and_the_center_lines_are_twice_as_wide(ctx, height):
    column = coverage(ctx, (height, height))[:, int(height / 2 + height / 32)]
    assert width_at(column, height / 2) == pytest.approx(2 * line_px(height), abs=0.01)
    assert width_at(column, height / 2 + height / 16) == pytest.approx(line_px(height), abs=0.01)


def test_line_width_sets_the_lines_and_never_thins_them_below_a_pixel(ctx):
    for params, size, want in (({"line_width": 6}, (1920, 1080), 6.0), ({"line_width": 1}, (540, 540), 1.0)):
        w, h = size
        column = coverage(ctx, size, **params)[:, int(w / 2 + h / 32)]
        assert width_at(column, h / 2 + h / 16) == pytest.approx(want, abs=0.01)


@pytest.mark.parametrize("height", [540, 1080, 2160])
def test_the_outer_border_is_four_lines_wide_all_round(ctx, height):
    cov = coverage(ctx, (height * 16 // 9, height))
    border = int(4 * line_px(height))
    for edge in (cov[:border], cov[-border:], cov[:, :border], cov[:, -border:]):
        np.testing.assert_array_equal(edge, 1.0)
    x = int(height * 8 / 9 + height / 32)                   # half a square right of the center
    assert cov[border + 1, x] == 0.0 and cov[-border - 2, x] == 0.0


# ------------------------------------------------------------------ the circles
@pytest.mark.parametrize("size, circles", [((1920, 1080), 3), ((3240, 1080), 3), ((3240, 540), 7)],
                         ids=["16:9", "3:1", "6:1"])
def test_the_circles_are_a_canvas_height_across_side_by_side_and_round(ctx, size, circles):
    """The middle one, and more out to both edges, those the edges cut included."""
    w, h = size
    cov = coverage(ctx, size)
    radius, cell, margin = (h - line_px(h)) / 2, h / 16, 4 * line_px(h) + 4
    seen = 0
    for k in range(-4, 5):
        center = (w / 2 + k * h, h / 2)
        radii = []
        for angle in range(15, 360, 5):
            x = center[0] + radius * math.cos(math.radians(angle))
            y = center[1] + radius * math.sin(math.radians(angle))
            clear = all(min(d % cell, -d % cell) > 5 for d in (x - w / 2, y - h / 2))       # of the grid
            if clear and abs(y - h / 2) > 10 and margin < x < w - margin and margin < y < h - margin:
                radii.append(radius_along(cov, center, angle, radius - 3, radius + 3))
        if radii:
            np.testing.assert_allclose(radii, radius, atol=0.5)
            seen += 1
    assert seen == circles


def test_a_3_to_1_canvas_has_three_circles_and_nothing_else_round(ctx):
    """Row 168's center is 371.5 px above the middle; a circle 539 px in radius crosses it
    sqrt(539² - 371.5²) = 390.5 px either side of its center."""
    others = not_grid(coverage(ctx, (3240, 1080))[168], 1620, 67.5)
    np.testing.assert_allclose(others, [c + d for c in (540, 1620, 2700) for d in (-390.5, 390.5)], atol=1.5)


# ------------------------------------------------------------------ the colors
def test_away_from_the_lines_the_ground_is_one_value_to_the_last_bit(ctx):
    got = drawn(ctx)
    ground = got[100, 320]
    np.testing.assert_allclose(ground, [GRAY_LINEAR] * 3 + [1.0], atol=1e-6)     # mid gray, opaque
    assert (got[70:133, 288:350] == ground).all()           # a whole square between two circles
    assert (got[546:600, 964:1022] == ground).all()         # and one at the middle
    assert (got[..., :3] == ground[:3]).all(axis=-1).mean() > 0.85
    assert (got[..., :3] >= ground[:3]).all()               # white lines only lighten it: no ringing
    np.testing.assert_array_equal(got[..., 3], 1.0)


def test_at_lines_0_only_the_flat_ground_is_left(ctx):
    got = drawn(ctx, lines=0)
    assert np.unique(got.reshape(-1, 4), axis=0).shape == (1, 4)
    np.testing.assert_allclose(got[0, 0], [GRAY_LINEAR] * 3 + [1.0], atol=1e-6)


def test_lines_fades_the_lines_and_circles_toward_the_ground_in_linear_light(ctx):
    full = drawn(ctx, background="#000000", line_color="#ff0000")
    half = drawn(ctx, background="#000000", line_color="#ff0000", lines=0.5)
    np.testing.assert_allclose(half[..., :3], full[..., :3] * 0.5, atol=1e-6)
    np.testing.assert_allclose(full[0, 0], [1.0, 0.0, 0.0, 1.0], atol=1e-6)
    assert full[..., 1:3].max() == 0.0


def test_the_background_color_fills_the_grid_pattern(ctx):
    got = drawn(ctx, background="#ff00ff", lines=0)
    assert np.unique(got.reshape(-1, 4), axis=0).tolist() == [[1.0, 0.0, 1.0, 1.0]]


# ------------------------------------------------------------------ the other patterns
BARS = [(1, 1, 1), (1, 1, 0), (0, 1, 1), (0, 1, 0), (1, 0, 1), (1, 0, 0), (0, 0, 1), (0, 0, 0)]


def encoded(linear_light):
    """Linear light as the signal value sent out (sRGB), 0..1."""
    c = np.asarray(linear_light, dtype=float)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.maximum(c, 0.0) ** (1 / 2.4) - 0.055)


@pytest.mark.parametrize("size", [(1920, 1080), (3000, 1080)], ids=["16:9", "blend"])
def test_color_bars_are_eight_equal_full_bars_across_the_whole_canvas(ctx, size):
    w, h = size
    got = drawn(ctx, size, pattern="color_bars")
    edges = [w * i // 8 for i in range(9)]
    for color, left, right in zip(BARS, edges, edges[1:]):
        np.testing.assert_allclose(got[:, left:right], np.broadcast_to([*color, 1], (h, right - left, 4)), atol=1e-6)


def test_the_gray_ramp_steps_up_across_the_top_and_down_across_the_bottom(ctx):
    """A waveform monitor shows the two as a stepped X, crossing at 50 %."""
    w, h = 1920, 1080
    got = drawn(ctx, (w, h), pattern="gray_ramp")
    assert (got[..., 0] == got[..., 1]).all() and (got[..., 1] == got[..., 2]).all()
    np.testing.assert_array_equal(got[..., 3], 1.0)
    signal = encoded(got[..., 0])
    top, bottom = signal[:h // 2], signal[h // 2:]
    assert (top == top[0]).all() and (bottom == bottom[0]).all()
    step = np.floor((np.arange(w) + 0.5) * 11 / w)
    np.testing.assert_allclose(top[0], step / 10, atol=1e-3)                    # even in the signal
    np.testing.assert_allclose(bottom[0], (10 - step) / 10, atol=1e-3)


@pytest.mark.parametrize("pattern, color", [("red", (1, 0, 0)), ("green", (0, 1, 0)), ("blue", (0, 0, 1))])
def test_the_red_green_and_blue_patterns_are_one_full_color_all_over(ctx, pattern, color):
    got = drawn(ctx, pattern=pattern)
    assert np.unique(got.reshape(-1, 4), axis=0).tolist() == [[*color, 1.0]]


@pytest.mark.parametrize("pattern", ["color_bars", "gray_ramp"])
def test_the_grids_settings_leave_the_other_patterns_alone(ctx, pattern):
    plain = drawn(ctx, pattern=pattern)
    changed = drawn(ctx, pattern=pattern, background="#ff0000", line_color="#00ff00", squares=5,
                    line_width=12, circles=False, lines=0, checker_1="#123456", checker_2="#654321", labels="off",
                    tile_width=33, tile_height=44)
    np.testing.assert_array_equal(plain, changed)


# ------------------------------------------------------------------ the checkerboard
C1, C2, LINE = (1.0, 0.0, 0.0, 1.0), (0.0, 0.0, 1.0, 1.0), (1.0, 1.0, 1.0, 1.0)


def checkers(ctx, size=(1920, 1080), tile=(270, 270), **params):
    return drawn(ctx, size, pattern="checkerboard", tile_width=tile[0], tile_height=tile[1], **params)


def colors(got):
    return sorted(np.unique(got.reshape(-1, 4), axis=0).tolist())


@pytest.mark.parametrize("tile", [(135, 135), (128, 256), (192, 108)], ids=["square", "tall", "wide"])
def test_the_checkerboard_is_tiles_of_the_asked_pixels_from_the_top_left(ctx, tile):
    got = checkers(ctx, (1000, 540), tile, lines=0, labels="off")
    y, x = np.indices((540, 1000))
    odd = ((x // tile[0] + y // tile[1]) % 2 == 1)[..., None]
    np.testing.assert_array_equal(got, np.where(odd, C2, C1))


def test_tiles_are_176_px_unless_asked_and_squares_is_the_grids_alone(ctx):
    np.testing.assert_array_equal(drawn(ctx, pattern="checkerboard", squares=5),
                                  checkers(ctx, tile=(176, 176)))


@pytest.mark.parametrize("line_width, on_boundary", [(2, (-1, 0)), (1, (0,)), (3, (-1, 0, 1))])
@pytest.mark.parametrize("size", [(2000, 1080), (2000, 2160)], ids=["1080", "2160"])
def test_the_checkerboards_lines_are_line_width_canvas_pixels_on_every_tiles_edge(ctx, size, line_width, on_boundary):
    """A tile's first pixel starts it; the line sits on it, and the canvas's edges are outlined. In
    canvas px whatever the canvas's height, unlike the grid's."""
    cell = 270
    got = checkers(ctx, size, (cell, cell), line_width=line_width, labels="off")
    white = (got == LINE).all(axis=-1)
    for along, length in ((white[135], size[0]), (white[:, 135], size[1])):
        want = {b + d for b in range(0, length + 1, cell) for d in on_boundary}
        far = {length - 1 - k for k in range((line_width + 1) // 2)}    # as wide as the line at px 0
        assert set(np.flatnonzero(along)) == {c for c in want if 0 <= c < length} | far


def test_the_checkerboard_has_no_in_between_pixels(ctx):
    assert colors(checkers(ctx, (1280, 720), (97, 61))) == sorted([list(C1), list(C2), list(LINE)])


def test_the_checkerboard_has_its_own_two_colors_and_the_line_color(ctx):
    got = checkers(ctx, checker_1="#00ff00", checker_2="#000000", line_color="#ff00ff", background="#ffff00")
    assert colors(got) == [[0.0, 0.0, 0.0, 1.0], [0.0, 1.0, 0.0, 1.0], [1.0, 0.0, 1.0, 1.0]]


FONT = {                                                    # 5 x 7, as the labels are drawn
    "A": ["..#..", ".#.#.", "#...#", "#...#", "#####", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "2": [".###.", "#...#", "....#", ".###.", "#....", "#....", "#####"],
    "0": [".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."],
    ".": [".....", ".....", ".....", ".....", ".....", ".##..", ".##.."],
    "6": ["..###", ".#...", "#....", "####.", "#...#", "#...#", ".###."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
}


def written(text):
    """`text` in FONT with a column between letters, its empty sides cut off."""
    art = np.array([[c == "#" for c in ".".join(FONT[ch][row] for ch in text)] for row in range(7)])
    used = np.flatnonzero(art.any(axis=0))
    return art[:, used[0]:used[-1] + 1]


def label_in(got, column, row, tile):
    """The label on a tile of a checkerboard drawn without lines, as font pixels, and where it is:
    its left and bottom edges from the square's top left, and its height, px."""
    w, h = tile
    square = (got[row * h:(row + 1) * h, column * w:(column + 1) * w] == LINE).all(axis=-1)
    ys, xs = np.nonzero(square)
    assert len(ys), f"no label on column {column}, row {row}"
    box = square[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    px = box.shape[0] // 7                                  # canvas px to a font px
    assert box.shape[0] == 7 * px and box.shape[1] % px == 0
    small = box[::px, ::px]
    np.testing.assert_array_equal(np.kron(small, np.ones((px, px), bool)), box)     # crisp
    return small, (xs.min(), ys.max() + 1, box.shape[0])


@pytest.mark.parametrize("column, row, name", [(0, 0, "A1"), (1, 0, "B1"), (0, 1, "A2"), (1, 1, "B2")])
def test_each_tile_names_its_column_by_a_letter_and_its_row_by_a_number(ctx, column, row, name):
    got = checkers(ctx, lines=0)
    np.testing.assert_array_equal(label_in(got, column, row, (270, 270))[0], written(name))


@pytest.mark.parametrize("tile, pad", [((176, 176), 18), ((128, 128), 13), ((64, 64), 6), ((256, 128), 13)],
                         ids=["176", "128", "64", "wide"])
def test_names_are_28_px_tall_in_the_tiles_bottom_left(ctx, tile, pad):
    w, h = tile
    got = checkers(ctx, (3 * w, 3 * h), tile, lines=0)
    for column, row in ((0, 0), (1, 1), (2, 2)):
        assert label_in(got, column, row, tile)[1] == (pad, h - pad, 28)


def test_a_long_name_takes_the_space_at_the_side_before_it_shrinks(ctx):
    """"15.10", 29 font px: 116 px at 28 px tall, in a 128 px tile with 6 px left either side."""
    got = checkers(ctx, (1920, 1280), (128, 128), lines=0, labels="1.1")
    assert label_in(got, 14, 9, (128, 128))[1] == (6 + 4, 122, 28)    # a "1" starts a font px in
    assert label_in(got, 0, 0, (128, 128))[1][1:] == (122, 28)                  # one size for all


def test_names_too_long_for_28_px_shrink_to_fit_7_px_at_a_time(ctx):
    """1920 px of 64 px tiles runs to column AD: "AD17" is 23 font px, too long at 28 px."""
    got = checkers(ctx, tile=(64, 64), lines=0)
    assert label_in(got, 29, 15, (64, 64))[1][2] == 14
    np.testing.assert_array_equal(label_in(got, 29, 15, (64, 64))[0], written("AD16"))


@pytest.mark.parametrize("column, row, name", [(0, 0, "1.1"), (1, 0, "2.1"), (0, 1, "1.2"), (9, 1, "10.2")])
def test_number_labels_give_the_column_then_the_row(ctx, column, row, name):
    got = checkers(ctx, tile=(135, 135), lines=0, labels="1.1")
    np.testing.assert_array_equal(label_in(got, column, row, (135, 135))[0], written(name))


def test_every_tile_has_a_label_and_columns_past_z_have_two_letters(ctx):
    got = checkers(ctx, tile=(32, 32), lines=0)
    for row in range(33):                                                   # the whole ones
        for column in range(60):
            label_in(got, column, row, (32, 32))
    np.testing.assert_array_equal(label_in(got, 26, 0, (32, 32))[0], written("AA1"))
    np.testing.assert_array_equal(label_in(got, 27, 1, (32, 32))[0], written("AB2"))


def test_a_tile_cut_off_through_its_name_has_none(ctx):
    """Half a name would read as another one. 1920 px holds 14 tiles of 135 px and 30 px of a 15th;
    1080 lines hold 5 tiles of 200 and 80 lines of a 6th, whose bottom left is off the canvas."""
    got = checkers(ctx, tile=(135, 135), lines=0, labels="1.1")
    assert not (got[:, 14 * 135:] == LINE).all(axis=-1).any()
    label_in(got, 13, 0, (135, 135))                            # the last whole one still has its
    got = checkers(ctx, tile=(200, 200), lines=0)
    assert not (got[5 * 200:] == LINE).all(axis=-1).any()
    label_in(got, 0, 4, (200, 200))


def test_labels_off_or_tiles_too_small_for_them_leave_the_two_colors(ctx):
    for tile, params in (((128, 128), {"labels": "off"}), ((8, 8), {})):
        got = checkers(ctx, tile=tile, lines=0, **params)
        assert colors(got) == sorted([list(C1), list(C2)])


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


def test_the_gray_steps_are_sent_at_their_levels(ctx):
    """What a waveform monitor on a Mapping's output reads, clear of its soft edge."""
    with open(BLEND, encoding="utf-8") as f:
        patch = json.load(f)
    patch["instances"].append({"id": "grid", "module": "test_grid", "params": {"pattern": "gray_ramp"}})
    patch["wires"] = [w for w in patch["wires"] if w["to"][0] != "left"]
    patch["wires"].append({"from": ["grid", "picture"], "to": ["left", "picture1"]})
    with Host((3000, 1080), ctx=ctx, senders=Senders()) as host:
        host.load_patch(patch)
        host.run_frame()
        left = host.sent_frame("left")[..., 0].astype(int)
    middles = [136, 409, 682, 954]                              # of the first four steps, 3000/11 px each
    np.testing.assert_allclose(left[200, middles], [0, 25.5, 51, 76.5], atol=1)
    np.testing.assert_allclose(left[900, middles], [255, 229.5, 204, 178.5], atol=1)


def linear(sent):
    """An Output's sent frame (sRGB, 8-bit) as linear light."""
    c = sent[..., :3] / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
