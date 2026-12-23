"""The Colour map Effect (scoobiekw/MagicLumenSynth#871), through the headless Host. The ticket's
spec: each pixel takes a colour from a ramp by its brightness (the picture over black as displayed,
Rec.709's weights on its sRGB-encoded values), in the ramp's order from black to white; Cycles 2
shows the ramp twice, with Fold (on in a new one) forwards then backwards, so with no seam, and
without it starting again; Bands n cuts a cycle into n flat steps; Shift 0.5 moves the colours half a
cycle, and a field into Shift moves them only where it is bright; Cycle walks them, so many cycles
a bar of the master clock, and the module holds while it is 0; Lines draws a contour line at each
band's edge, as wide (in frame heights) on any canvas; Keep at 1 leaves every pixel as bright as it
was; alpha is kept.

Most pictures here are the grey_ramp test module's: a grey whose brightness as displayed rises
evenly from left to right, (column + 0.5) / width, so a ramp's colours are laid out along a row.
Custom's four colours sit at the start, a third, two thirds and the end of a cycle. Colours are
read back un-premultiplied and encoded to sRGB: what a performer sees."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.graph import may_hold  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64                                           # 3:2, so a mistake with the aspect shows
BLACK, RED, GREEN, BLUE, WHITE = (0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1)
# Custom's colours for these tests: black, red, green and blue, so each stop is easy to tell
PRIMARIES = {"ramp": "custom", "colour_a": "#000000", "colour_b": "#ff0000", "colour_c": "#00ff00", "colour_d": "#0000ff"}
# a ramp that is black all the way, for looking at the lines alone (white, the default Line colour)
ALL_BLACK = {"ramp": "custom", **{f"colour_{k}": "#000000" for k in "abcd"}}
# the built-in ramps' four colours, as colour_map.frag's comment gives them
BUILT_IN = {"fire": ["#000000", "#c21500", "#ffb400", "#ffffff"],
            "thermal": ["#00000a", "#8c0aa5", "#f58a0a", "#fffff0"],
            "ocean": ["#00061f", "#0a3f9e", "#19c2c2", "#eafff7"],
            "neon": ["#0d0221", "#ff2ec4", "#25e8ff", "#f6ff8a"],
            "sunset": ["#1b0b3a", "#b3125f", "#ff7a1a", "#ffe9a8"]}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, source="grey_ramp", source_params=None, field=None, size=(W, H), **params):
    """`source` (a test module, with `source_params`) through Colour map (`fx`) into a Video Out.
    `field` is (module, output port, params) wired into Shift, at depth 1."""
    patch = {"format": 3,
             "instances": [{"id": "src", "module": source, "params": source_params or {}},
                           {"id": "fx", "module": "colour_map", "params": params, "depth": {"shift": 1.0}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [{"from": ["src", "picture"], "to": ["fx", "picture"]},
                       {"from": ["fx", "picture"], "to": ["out1", "picture"]}]}
    if field:
        module, port, field_params = field
        patch["instances"].insert(0, {"id": "field", "module": module, "params": field_params})
        patch["wires"].append({"from": ["field", port], "to": ["fx", "shift"]})
    host = Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None)
    host.load_patch(patch)
    return host


def srgb(linear):
    c = np.clip(np.asarray(linear, dtype=float), 0, None)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def brightness(picture):
    """A picture's brightness as the ticket reads it: over black, Rec.709's weights on its
    sRGB-encoded values."""
    return srgb(np.clip(picture[..., :3], 0, 1)) @ np.array([0.2126, 0.7152, 0.0722])


def shown(host, t=None, instance="fx"):
    """The colours `instance` sends at `t` seconds (or now), as displayed: (height, width, 3),
    top row first, un-premultiplied and sRGB-encoded (black where there is no alpha)."""
    if t is not None:
        host.set_time(t)
    host.run_frame()
    assert host.graph.instances["fx"].error is None
    out = host.read_output(instance).astype(float)
    alpha = out[..., 3:]
    return srgb(np.divide(out[..., :3], alpha, out=np.zeros_like(out[..., :3]), where=alpha > 0))


def render(ctx, **kwargs):
    with make_host(ctx, **kwargs) as host:
        return shown(host)


def grey(level):
    """A flat grey of that brightness, as make_host's source."""
    return {"source": "swatch", "source_params": {"r": level, "g": level, "b": level}}


def colour(hex_colour):
    return [int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def flat(picture, want, tol=0.01):
    np.testing.assert_allclose(picture, np.broadcast_to(want, picture.shape), atol=tol)


# ---------------------------------------------------------------- brightness to colour

def test_a_grey_ramp_comes_out_in_the_ramps_order(ctx):
    """Black, red, green, blue from black to white: red is strongest a third of the way along
    (between columns 31 and 32), green two thirds (63 and 64), blue at the white end."""
    got = render(ctx, **PRIMARIES)
    np.testing.assert_allclose(got, np.broadcast_to(got[:1], got.shape), atol=1e-3)     # the same down each column
    row = got[H // 2]
    flat(row[0], BLACK, 0.05)
    assert int(row[:, 0].argmax()) in (31, 32) and int(row[:, 1].argmax()) in (63, 64) and int(row[:, 2].argmax()) == W - 1
    assert (np.diff(row[:32, 0]) > 0).all() and (np.diff(row[32:64, 0]) < 0).all()      # up to red and away from it
    assert (np.diff(row[32:64, 1]) > 0).all() and (np.diff(row[64:, 1]) < 0).all()      # up to green and away from it


@pytest.mark.parametrize("level, want", [(0.0, BLACK), (1 / 3, RED), (2 / 3, GREEN), (1.0, BLUE)])
def test_customs_four_colours_are_at_the_start_the_thirds_and_the_end(ctx, level, want):
    """White is the end of the ramp, not the start of the next cycle."""
    flat(render(ctx, **grey(level), **PRIMARIES), want)


def test_between_two_stops_the_colours_are_mixed_in_oklab(ctx):
    """Halfway from black to white in OKLab is lightness 0.5: a grey of 0.5 cubed in linear light."""
    black_then_white = {"ramp": "custom", "colour_a": "#000000", "colour_b": "#000000",
                        "colour_c": "#ffffff", "colour_d": "#ffffff"}
    flat(render(ctx, **grey(0.5), **black_then_white), srgb([0.125] * 3))


def test_spectrum_goes_round_the_hue_circle_from_red(ctx):
    """Red, yellow, green, cyan, blue, magenta, a sixth of the way apart (16 columns)."""
    row = render(ctx, ramp="spectrum")[H // 2]
    hues = [RED, (1, 1, 0), GREEN, (0, 1, 1), BLUE, (1, 0, 1)]
    for k, want in enumerate(hues):
        flat(row[16 * k], want, 0.05)
    flat(row[W - 1], RED, 0.05)                         # and round to red: no seam


@pytest.mark.parametrize("name", sorted(BUILT_IN))
def test_a_built_in_ramp_runs_through_its_four_colours(ctx, name):
    for level, want in zip((0.0, 1 / 3, 2 / 3, 1.0), BUILT_IN[name]):
        flat(render(ctx, ramp=name, **grey(level)), colour(want))


def test_the_built_in_ramps_run_from_dark_to_light(ctx):
    """So black stays the darkest part of the picture and white the lightest, each third of the
    ramp lighter than the one before."""
    for name in BUILT_IN:
        with make_host(ctx, ramp=name) as host:
            shown(host)
            row = brightness(host.read_output("fx"))[H // 2]
        assert row.argmin() == 0 and row.argmax() == W - 1, name
        assert (np.diff(row[[0, 32, 64, W - 1]]) > 0.1).all(), name


def test_folded_cycles_2_shows_the_ramp_forwards_then_backwards(ctx):
    """The left half is the ramp, as with Fold off; the right half is the left in a mirror, so blue
    meets blue in the middle and the white end is the ramp's first colour again."""
    got = render(ctx, cycles=2.0, **PRIMARIES)
    np.testing.assert_allclose(got[:, :W // 2], render(ctx, cycles=2.0, fold=False, **PRIMARIES)[:, :W // 2], atol=2e-3)
    np.testing.assert_allclose(got[:, W // 2:], got[:, W // 2 - 1::-1], atol=2e-3)
    row = got[H // 2]
    assert int(row[:48, 0].argmax()) in (15, 16) and int(row[48:, 0].argmax()) + 48 in (79, 80)     # red, a third in from each end
    assert row[47, 2] > 0.95 and row[48, 2] > 0.95      # blue either side of the fold
    flat(row[W - 1], BLACK, 0.05)


@pytest.mark.parametrize("name", ["spectrum", *sorted(BUILT_IN), "custom"])
@pytest.mark.parametrize("cycles", [2.0, 3.0])
def test_folded_no_ramp_has_a_seam(ctx, name, cycles):
    """Along a grey ramp no column jumps from the one before, where with Fold off every ramp but
    Spectrum does, by most of the way from its last colour to its first."""
    folded = render(ctx, ramp=name, cycles=cycles)[H // 2]
    assert np.abs(np.diff(folded, axis=0)).max() < 0.3
    if name != "spectrum":
        assert np.abs(np.diff(render(ctx, ramp=name, cycles=cycles, fold=False)[H // 2], axis=0)).max() > 0.6


@pytest.mark.parametrize("cycles", [0.5, 1.0])
def test_fold_changes_nothing_up_to_one_cycle(ctx, cycles):
    for look in (PRIMARIES, {"ramp": "spectrum"}, {"ramp": "fire", "bands": 4.0}):
        np.testing.assert_allclose(render(ctx, cycles=cycles, **look), render(ctx, cycles=cycles, fold=False, **look), atol=1e-5)


@pytest.mark.parametrize("fold, cycles, want", [(True, 1.0, BLUE), (True, 2.0, BLACK), (True, 3.0, BLUE),
                                                (False, 2.0, BLUE), (False, 3.0, BLUE)])
def test_white_is_the_end_of_the_last_cycle(ctx, fold, cycles, want):
    """Custom's last colour, or folded an even number of cycles, where the way back ends: its first."""
    flat(render(ctx, cycles=cycles, fold=fold, **grey(1.0), **PRIMARIES), want)


def test_folded_spectrum_turns_its_hues_back(ctx):
    """Red round to red, then back the way it came: yellow is a sixth in from each end."""
    row = render(ctx, ramp="spectrum", cycles=2.0)[H // 2]
    np.testing.assert_allclose(row[W // 2:], row[W // 2 - 1::-1], atol=2e-3)
    flat(row[8], (1, 1, 0), 0.07)
    flat(row[W - 1 - 8], (1, 1, 0), 0.07)


def test_cycles_2_without_fold_shows_the_ramp_twice(ctx):
    """The right half repeats the left, and each has the ramp's stops: red a third of the way
    along each half (between columns 15 and 16, and 63 and 64)."""
    got = render(ctx, cycles=2.0, fold=False, **PRIMARIES)
    np.testing.assert_allclose(got[:, W // 2:], got[:, :W // 2], atol=2e-3)
    row = got[H // 2]
    assert int(row[:48, 0].argmax()) in (15, 16) and int(row[48:, 0].argmax()) + 48 in (63, 64)
    assert row[47, 2] > 0.95 and row[47, :2].max() < 0.2        # nearly at the first cycle's blue end
    flat(row[48], BLACK, 0.05)                          # and the second starts again


def test_bands_cut_a_cycle_into_that_many_flat_steps(ctx):
    """4 bands of Custom are its four colours, each 24 columns wide, the first the ramp's first
    colour and the last its last."""
    got = render(ctx, bands=4.0, **PRIMARIES)
    for k, want in enumerate((BLACK, RED, GREEN, BLUE)):
        flat(got[:, 24 * k:24 * (k + 1)], want)


@pytest.mark.parametrize("n", [1, 2, 3, 6, 16])
def test_bands_n_gives_n_flat_steps(ctx, n):
    row = render(ctx, ramp="fire", bands=float(n))[H // 2]
    steps = np.abs(np.diff(row, axis=0)).max(axis=1)    # how much each column differs from the one before
    assert int((steps > 0.02).sum()) == n - 1           # n steps have n - 1 edges
    assert (steps[steps <= 0.02] < 1e-3).all()          # and are flat between them
    edges = np.flatnonzero(steps > 0.02) + 1
    assert edges.tolist() == [W * k // n for k in range(1, n)]      # evenly spaced


def test_folded_bands_come_back_in_the_same_colours_with_one_step_across_the_fold(ctx):
    """Cycles 2, Bands 4: black, red, green, blue and back, 12 columns a step; blue is one step
    of 24 across the fold."""
    got = render(ctx, cycles=2.0, bands=4.0, **PRIMARIES)
    for k, want in enumerate((BLACK, RED, GREEN, BLUE, BLUE, GREEN, RED, BLACK)):
        flat(got[:, 12 * k:12 * (k + 1)], want)


def test_bands_of_spectrum_are_evenly_spaced_hues(ctx):
    """Spectrum comes round to red, so 3 bands are red, green and blue, not red, cyan and red."""
    got = render(ctx, ramp="spectrum", bands=3.0)
    for k, want in enumerate((RED, GREEN, BLUE)):
        flat(got[:, 32 * k:32 * (k + 1)], want)


# ---------------------------------------------------------------- moving the colours

def test_shift_half_moves_the_colours_half_a_cycle(ctx):
    """Black now starts halfway through the ramp, so the ramp's second half is on the left. Past
    its end, on the right, it folds back through that half again; with Fold off it starts again,
    the first half wrapped round."""
    still = render(ctx, **PRIMARIES)
    moved = render(ctx, shift=0.5, **PRIMARIES)
    np.testing.assert_allclose(moved[:, :W // 2], still[:, W // 2:], atol=2e-3)
    np.testing.assert_allclose(moved[:, W // 2:], still[:, :W // 2 - 1:-1], atol=2e-3)
    wrapped = render(ctx, shift=0.5, fold=False, **PRIMARIES)
    np.testing.assert_allclose(wrapped, np.roll(still, W // 2, axis=1), atol=2e-3)
    assert np.abs(wrapped - still).max() > 0.5


def test_folded_shift_1_turns_the_ramp_round(ctx):
    still = render(ctx, **PRIMARIES)
    np.testing.assert_allclose(render(ctx, shift=1.0, **PRIMARIES), still[:, ::-1], atol=2e-3)
    np.testing.assert_allclose(render(ctx, shift=1.0, fold=False, **PRIMARIES), still, atol=2e-3)


def test_a_field_into_shift_moves_the_colours_only_where_it_is_bright(ctx):
    """phase_source's seam: 0 on the left half, a third on the right. A grey a third of the way
    up Custom is red; shifted a third of a cycle it is green."""
    got = render(ctx, field=("phase_source", "phase", {"seam": 1 / 3}), **grey(1 / 3), **PRIMARIES)
    flat(got[:, :W // 2 - 1], RED)
    flat(got[:, W // 2 + 2:], GREEN)


def test_cycle_walks_the_colours_that_many_cycles_a_bar(ctx):
    """At 120 BPM in 4/4 a bar is 2 s: half a cycle after 1 s, as Shift 0.5; and back after 2."""
    still = render(ctx, fold=False, **PRIMARIES)
    with make_host(ctx, cycle=1.0, fold=False, **PRIMARIES) as host:
        np.testing.assert_allclose(shown(host, 1.0), np.roll(still, W // 2, axis=1), atol=5e-3)
        np.testing.assert_allclose(shown(host, 2.0), still, atol=5e-3)


def test_cycle_walks_the_folded_ramp_and_comes_round_every_two_cycles(ctx):
    """Half a cycle after 1 s, as Shift 0.5; the ramp turned round after one cycle (2 s); back
    after two (4 s). From frame to frame nothing jumps: no pixel moves more than the picture's own
    steepest step along the ramp, here and across the turn at 2 s."""
    still = render(ctx, **PRIMARIES)
    with make_host(ctx, cycle=1.0, **PRIMARIES) as host:
        np.testing.assert_allclose(shown(host, 1.0), render(ctx, shift=0.5, **PRIMARIES), atol=5e-3)
        before = shown(host, 2.0 - 1 / 96)              # a 96th of a cycle, a column's worth, a frame
        np.testing.assert_allclose(shown(host, 2.0), still[:, ::-1], atol=5e-3)
        after = shown(host, 2.0 + 1 / 96)
        steepest = np.abs(np.diff(still, axis=1)).max()
        assert np.abs(shown(host, 2.0) - before).max() <= steepest + 5e-3
        assert np.abs(after - before).max() <= 2 * steepest + 5e-3
        np.testing.assert_allclose(shown(host, 4.0), still, atol=5e-3)


def test_it_holds_while_cycle_is_0_and_draws_while_it_runs(ctx):
    with make_host(ctx) as host:
        assert may_hold(host.graph.instances["fx"].manifest)

        def runs():
            return host.status()["runs"]["fx"]
        shown(host, 0.1)
        before = runs()
        shown(host, 0.2)
        shown(host, 0.3)
        assert "fx" in host.graph.held and runs() == before         # nothing changed: it keeps its picture
        assert host.apply_control_message("/lumensynth/fx/cycle", [1.0])
        shown(host, 0.4)
        shown(host, 0.5)
        assert "fx" not in host.graph.held and runs() == before + 2
        assert host.apply_control_message("/lumensynth/fx/cycle/now", [0.0])
        shown(host, 0.6)
        shown(host, 0.7)
        assert "fx" in host.graph.held


# ---------------------------------------------------------------- lines

def line_width(ctx, size, down=False, **params):
    """How wide the one line Bands 2 draws across a grey ramp is, in px: white on a ramp that is
    black all the way, so the light along a row (or, `down`, a column) adds up to it."""
    with make_host(ctx, size=size, source_params={"down": down}, bands=2.0, **ALL_BLACK, **params) as host:
        shown(host)
        light = host.read_output("fx")[..., 0]
    w, h = size
    return float(light[:, w // 2].sum() if down else light[h // 2].sum())


def test_a_line_runs_along_each_bands_edge(ctx):
    """Bands 4 has three edges, at columns 24, 48 and 72; the line is centred on each."""
    with make_host(ctx, size=(480, 300), bands=4.0, lines=0.01, **ALL_BLACK) as host:
        shown(host)
        light = host.read_output("fx")[150, :, 0]
    assert np.flatnonzero(light > 0.75).tolist() == [119, 120, 239, 240, 359, 360]
    np.testing.assert_allclose(light[[118, 121, 238, 241, 358, 361]], 0.5, atol=0.01)   # 3 px wide: two whole, half each side
    assert light.sum() == pytest.approx(9.0, abs=0.05)


@pytest.mark.parametrize("size", [(480, 300), (240, 150), (640, 300), (150, 240)])
def test_a_line_is_as_wide_in_frame_heights_on_any_canvas(ctx, size):
    assert line_width(ctx, size, lines=0.01) == pytest.approx(0.01 * size[1], abs=0.05)
    assert line_width(ctx, size, down=True, lines=0.01) == pytest.approx(0.01 * size[1], abs=0.05)


def test_a_fold_has_no_line(ctx):
    """Cycles 2, Bands 2, folded: the band edges are at columns 120 and 360, and the fold between
    them, at 240, has the same step either side and no line. With no bands there is no edge at all."""
    with make_host(ctx, size=(480, 300), cycles=2.0, bands=2.0, lines=0.01, **ALL_BLACK) as host:
        shown(host)
        light = host.read_output("fx")[150, :, 0]
    assert np.flatnonzero(light > 0.75).tolist() == [119, 120, 359, 360]
    assert light[200:280].max() == 0
    with make_host(ctx, size=(480, 300), cycles=2.0, lines=0.01, **ALL_BLACK) as host:
        shown(host)
        assert not host.read_output("fx")[..., :3].any()


def test_lines_with_no_bands_or_fold_run_where_the_ramp_starts_again(ctx):
    """Cycles 2: one seam, halfway along, and none at the ramp's two ends."""
    with make_host(ctx, size=(480, 300), cycles=2.0, fold=False, lines=0.01, **ALL_BLACK) as host:
        shown(host)
        light = host.read_output("fx")[150, :, 0]
    assert np.flatnonzero(light > 0.75).tolist() == [239, 240]
    assert light[:200].max() == 0 and light[280:].max() == 0


def test_lines_take_the_line_colour(ctx):
    got = render(ctx, size=(480, 300), bands=2.0, lines=0.01, line_colour="#00ff00", **ALL_BLACK)
    flat(got[:, 239:241], GREEN)
    flat(got[:, :230], BLACK)


def test_a_fields_slope_draws_whole_lines_across_a_flat_picture(ctx):
    """A black picture with a field into Shift that rises one cycle across the frame (column / 480):
    Bands 2's edge is at column 240, and its line is whole, 1.5 px either side of that column's
    centre, though brightness alone never crosses the ramp's start."""
    field = ("phase_source", "phase", {"freq_x": 1 / 480})
    with make_host(ctx, size=(480, 300), field=field, bands=2.0, lines=0.01, **grey(0.0), **ALL_BLACK) as host:
        shown(host)
        light = host.read_output("fx")[150, 200:280, 0]
    assert (np.flatnonzero(light > 0.75) + 200).tolist() == [239, 240, 241]
    assert light.sum() == pytest.approx(3.0, abs=0.05)


def test_a_black_part_of_the_picture_keeps_the_ramps_first_colour_to_its_rim(ctx):
    """quadratic: a black disc whose rim rises smoothly into grey. Black sits on the ramp's start,
    which brightness can't cross, so the rim gets neither a line nor any of the ramp's last colour."""
    disc = {"source": "quadratic", "source_params": {"a": 4.0, "b": 4.0, "offset": -0.1}}
    red_to_blue = {"ramp": "custom", "colour_a": "#ff0000", "colour_b": "#ff0000", "colour_c": "#0000ff", "colour_d": "#0000ff"}
    with make_host(ctx, **disc, lines=0.01, line_colour="#00ff00", **red_to_blue) as host:
        got = shown(host)
        black = brightness(host.read_output("src")) == 0
    assert 100 < black.sum() < black.size / 2           # the disc, and a rim round it
    flat(got[black], RED, 1e-3)


def test_a_flat_picture_has_no_line_even_at_a_bands_edge(ctx):
    """A grey of 0.5 sits on the edge between Bands 2's two steps, black and blue: it is all one
    of them (which, a rounding decides), with none of the line's green."""
    got = render(ctx, bands=2.0, lines=0.01, line_colour="#00ff00", **grey(0.5), **PRIMARIES)
    assert np.ptp(got, axis=(0, 1)).max() < 1e-6
    assert got[..., :2].max() < 1e-3


def test_a_hard_edge_in_the_picture_gets_no_line_and_no_other_bands_colour(ctx):
    """plate: a rectangle of one brightness, 0.49, on nothing, its left and top edges on odd
    pixels, where a 2 x 2 block's derivative sees the whole step. With Bands 4 it is all the
    second band, Custom's red, to its rim."""
    a = ((0.49 + 0.055) / 1.055) ** 2.4                 # white at this alpha is 0.49 bright over black
    with make_host(ctx, size=(100, 60), source="plate", source_params={"a": a}, bands=4.0, lines=0.01,
                   line_colour="#00ff00", **PRIMARIES) as host:
        got = shown(host)
        inside = host.read_output("src")[..., 3] > 0
    assert inside[15:45, 25:50].all() and inside.sum() == 30 * 25
    flat(got[inside], RED, 1e-3)


def test_a_step_of_nearly_a_cycle_in_the_picture_is_still_a_hard_edge(ctx):
    """plate again, 0.475 bright on nothing, through four smooth cycles of a ramp that is black all
    the way: its rim steps 1.9 cycles, which is no gentle slope of 0.1 the other way round the
    ramp, so it has no line."""
    a = ((0.475 + 0.055) / 1.055) ** 2.4
    with make_host(ctx, size=(300, 180), source="plate", source_params={"a": a}, cycles=4.0, fold=False, lines=0.01,
                   **ALL_BLACK) as host:
        shown(host)
        assert host.read_output("src")[45, 75, 3] > 0 and host.read_output("src")[44, 74, 3] == 0   # odd edges
        assert not host.read_output("fx")[..., :3].any()


def test_a_whole_cycle_step_in_shifts_field_shows_nothing(ctx):
    """phase_source's seam of 1: the field is 0 on the left half and a whole cycle on the right,
    as an unwrapped phase steps. With Fold off a whole cycle on is the same colour, so the picture
    is flat; folded it takes two cycles to come round, and one turns the ramp round: band 1 of 4,
    red, becomes band 2, green."""
    look = dict(bands=4.0, lines=0.01, line_colour="#00ff00", **grey(0.4), **PRIMARIES)
    flat(render(ctx, field=("phase_source", "phase", {"seam": 1.0}), fold=False, **look), RED, 1e-3)
    flat(render(ctx, field=("phase_source", "phase", {"seam": 2.0}), **look), RED, 1e-3)
    turned = render(ctx, field=("phase_source", "phase", {"seam": 1.0}), **look)
    flat(turned[:, :W // 2 - 1], RED, 1e-3)
    flat(turned[:, W // 2 + 2:], GREEN, 1e-3)


# ---------------------------------------------------------------- brightness and alpha

def test_keep_at_1_leaves_each_pixels_brightness_as_it_was(ctx):
    """A testcard (colours, hard edges, a white disc) through three cycles of Spectrum: every
    pixel as bright as it was, and coloured."""
    with make_host(ctx, source="testcard", ramp="spectrum", cycles=3.0, keep=1.0) as host:
        got = shown(host)
        np.testing.assert_allclose(brightness(host.read_output("fx")), brightness(host.read_output("src")), atol=2e-3)
    assert np.ptp(got, axis=2).max() > 0.5              # and it has Spectrum's colours
    with make_host(ctx, source="testcard", ramp="spectrum", cycles=3.0) as host:
        shown(host)
        assert np.abs(brightness(host.read_output("fx")) - brightness(host.read_output("src"))).max() > 0.3


def test_keep_holds_brightness_under_a_half_transparent_picture_too(ctx):
    """And no channel holds more than the alpha's worth, which would add light over another picture:
    a ramp that is all blue, the darkest primary, has to pale towards grey to be as bright."""
    all_blue = {"ramp": "custom", **{f"colour_{k}": "#0000ff" for k in "abcd"}}
    for look in ({"ramp": "neon", "cycles": 2.0}, all_blue):
        with make_host(ctx, source_params={"a": 0.5}, keep=1.0, **look) as host:
            shown(host)
            out, src = host.read_output("fx"), host.read_output("src")
        np.testing.assert_allclose(brightness(out), brightness(src), atol=2e-3)
        assert (out[..., :3] <= out[..., 3:] + 1e-4).all()


def test_alpha_is_kept(ctx):
    """plate: a half-transparent white rectangle on transparent black. Spectrum gives black red,
    but where there is no picture there is still none."""
    with make_host(ctx, source="plate", source_params={"a": 0.5}, ramp="spectrum") as host:
        shown(host)
        out, src = host.read_output("fx"), host.read_output("src")
    np.testing.assert_allclose(out[..., 3], src[..., 3], atol=1e-6)
    assert set(np.unique(src[..., 3]).round(3).tolist()) == {0.0, 0.5}
    assert not out[src[..., 3] == 0].any()
    assert out[src[..., 3] > 0][:, :3].max() > 0.1      # and the rectangle has a colour


def test_unplugged_it_is_transparent_black(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as host:
        host.load_patch({"format": 3, "instances": [{"id": "fx", "module": "colour_map"}]})
        host.run_frame()
        assert host.graph.instances["fx"].error is None
        assert not host.read_output("fx").any()


# ---------------------------------------------------------------- as a module

def test_at_half_size_the_bands_and_the_lines_are_where_they_were(ctx):
    """Half size draws 48 x 32 and scales it up: away from the edges it softens, each band has
    its colour, and the line is as wide in frame heights."""
    with make_host(ctx, bands=4.0, half_size=True, **PRIMARIES) as host:
        assert host.graph.halved(host.graph.instances["fx"])
        got = shown(host)
    for k, want in enumerate((BLACK, RED, GREEN, BLUE)):
        flat(got[:, 24 * k + 3:24 * (k + 1) - 3], want)
    assert line_width(ctx, (480, 300), lines=0.01, half_size=True) == pytest.approx(3.0, abs=0.1)


def test_mix_blends_the_colours_over_the_picture(ctx):
    """The host's Mix, in linear light: halfway from a white picture to Custom's blue end."""
    with make_host(ctx, mix=0.5, **grey(1.0), **PRIMARIES) as host:
        shown(host)
        np.testing.assert_allclose(host.read_output("fx")[0, 0], (0.5, 0.5, 1.0, 1.0), atol=2e-3)


def test_the_add_menu_lists_it_with_the_effects(ctx):
    with make_host(ctx) as host:
        menu = node_graph.describe(host)["menu"]
    process = next(g for g in menu if g["label"] == "Process")
    assert any(i.get("module") == "colour_map" and i["label"] == "Colour map" for i in process["items"])


def test_its_parameters_are_the_tickets_and_a_few_are_marked_for_performance():
    m = Registry((MODULES_DIR,)).get("colour_map")
    assert [p.id for p in m.parameters if p.perform] == ["cycles", "shift", "cycle", "bands"]
    ramp, cycles, shift, cycle, bands = (m.parameter(p) for p in ("ramp", "cycles", "shift", "cycle", "bands"))
    assert ramp.choices[0] == "spectrum" and ramp.choices[-1] == "custom" and set(BUILT_IN) < set(ramp.choices)
    assert ramp.default == "fire"                       # black stays black when it is first added
    assert m.parameter("fold").type == "toggle" and m.parameter("fold").default is True
    assert cycles.curve == "log" and cycles.default == 1.0
    assert shift.field and shift.range == (0.0, 1.0)
    assert cycle.rate and cycle.per_bar and cycle.default == 0.0
    assert bands.whole and bands.default == 0.0
    assert m.mix and [p.id for p in m.parameters if p.type == "color"] == ["colour_a", "colour_b", "colour_c", "colour_d",
                                                                             "line_colour"]
