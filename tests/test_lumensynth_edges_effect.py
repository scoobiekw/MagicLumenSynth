"""The Edges effect (scoobiekw/MagicLumenSynth#259) through the headless Host: Sobel and DoG lines on
a picture's luma, exact contours from a phase or coordinates wire, line width and smoothing, the
three colour modes (hue from direction following a Modulator), what is behind the lines, Steady
(easing each edge's `strength` and keeping a frame of it) and its parameters through a save, Presets and OSC.

A stand-in NDI source (as test_lumensynth_feedback_effect.py's) sends generated 8-bit pictures
stretched over the canvas, one a frame (the last is held). They skip without an OpenGL 3.3
context."""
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
from lumensynth.manifest import MIX  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_feedback_effect import M1  # noqa: E402
from test_lumensynth_feedback_effect import M2  # noqa: E402
from test_lumensynth_feedback_effect import flat  # noqa: E402
from test_lumensynth_feedback_effect import square  # noqa: E402
from test_lumensynth_sources import Receivers  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64                           # the canvas (and the pictures), px
WHITE, BLACK, GREY = (255, 255, 255), (0, 0, 0), (128, 128, 128)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def hue(c):
    """OKLCH's hue of linear sRGB, in degrees."""
    lab = M2 @ np.cbrt(M1 @ np.asarray(c, dtype=float))
    return float(np.degrees(np.arctan2(lab[2], lab[1])) % 360)


def turn(a, b):
    """How far round the circle from hue a to hue b, -180 .. 180."""
    return (b - a + 180) % 360 - 180


def runs(row, level=0.5):
    lit = np.concatenate([[False], np.asarray(row) > level, [False]])
    return int(np.sum(lit[1:] & ~lit[:-1]))


class Rig:
    """An NDI In (or what `extra` and `feed` give) into edges1, watched; time starts at 0."""

    def __init__(self, ctx, extra=(), wires=(), feed=("in1", "picture"), folder=None, **params):
        self.receivers = Receivers()
        self.host = Host((W, H), ctx=ctx, receivers=self.receivers, module_dirs=[MODULES_DIR, TEST_MODULES],
                         folder=folder)
        instances = [{"id": "in1", "module": "ndi_in", "params": {"fit": "stretch"}},
                     {"id": "edges1", "module": "edges", "params": params}, *extra]
        self.host.load_patch({"format": 4, "instances": instances,
                              "wires": [{"from": list(feed), "to": ["edges1", "picture"]}, *wires]})
        self.host.watch(["edges1"])
        self.host.read_output("edges1", "lines")
        self.host.read_output("edges1", "strength")
        inst = self.host.graph.instances["edges1"]
        assert inst.error is None, inst.error
        self.host.set_time(0.0)

    def frame(self, picture=None, dt=1 / 60):
        if picture is not None:
            self.receivers.opened[-1].pictures.append(picture)
        self.host.set_time(self.host.time + dt)
        self.host.run_frame()

    def set(self, **params):
        for k, v in params.items():
            assert self.host.apply_control_message(f"/lumensynth/edges1/{k}", v if isinstance(v, list) else [v]), k

    def picture(self):
        """The picture output, premultiplied linear (h, w, 4), top row first."""
        return self.host.read_output("edges1", "picture")

    def lines(self):
        """The `lines` output's alpha: how much line each pixel has, 0..1."""
        return self.host.read_output("edges1", "lines")[..., 3]

    def strength(self):
        """The `strength` output: each edge's response after Steady (1: a step of 1 in luma)."""
        return self.host.read_output("edges1", "strength")[..., 0]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.host.release()


SQUARE = square(W // 2, H // 2, 32)     # white, x 32 .. 63, rows 16 .. 47, on black


# -- the module ---------------------------------------------------------------------------------

def test_it_is_an_effect_under_process_keeping_a_frame_of_its_strength(ctx):
    m = load_manifest(MODULES_DIR / "edges")
    assert node_graph.category(m) == "Process"
    assert m.mix and m.parameter(MIX.id) is not None
    assert [i.id for i in m.inputs] == ["picture"]
    assert [o.id for o in m.outputs] == ["picture", "lines", "strength", "outline", "distance"]
    assert [(h.of, h.port, h.frames) for h in m.history] == [("output", "strength", 1)]
    assert m.parameter("operator").choices == ("sobel", "dog", "flow_dog", "canny")
    assert m.parameter("source").choices == ("luma", "wire")
    assert m.parameter("colour_mode").choices == ("colour", "input", "direction")
    assert m.parameter("behind").choices == ("transparent", "black", "input", "painted")


# -- Sobel and DoG ------------------------------------------------------------------------------

@pytest.mark.parametrize("operator", ["sobel", "dog"])
def test_each_operator_draws_lines_on_the_squares_edges_and_nowhere_else(ctx, operator):
    with Rig(ctx, operator=operator, steady=0) as r:
        r.frame(SQUARE)
        lines = r.lines()
        row = lines[H // 2]
        assert row[30:34].max() > 0.9 and row[62:66].max() > 0.9        # its left and right edges
        assert lines[H // 2 - 4:H // 2 + 4, 40:56].max() < 0.05         # not inside it
        assert lines[:, :24].max() < 0.05 and lines[:4].max() < 0.05    # nor on the black round it
        assert lines[14:18, W // 2].max() > 0.9                         # its top edge


def test_dogs_lines_are_thinner_than_sobels_at_the_same_threshold(ctx):
    widths = {}
    for operator in ("sobel", "dog"):
        with Rig(ctx, operator=operator, threshold=0.3, width=4, steady=0) as r:
            r.frame(SQUARE)
            widths[operator] = int((r.lines()[H // 2, 16:48] > 0.5).sum())     # across the left edge
    assert 0 < widths["dog"] < widths["sobel"]


@pytest.mark.parametrize("operator", ["sobel", "dog"])
def test_the_line_width_is_in_canvas_pixels(ctx, operator):
    widths = []
    for width in (2, 6):
        with Rig(ctx, operator=operator, width=width, steady=0) as r:
            r.frame(SQUARE)
            widths.append(int((r.lines()[H // 2, 16:48] > 0.5).sum()))
    assert widths[1] >= 2 * widths[0] > 0                               # three times the width: twice the px or more


def test_smoothing_quiets_the_lines_noise_draws(ctx):
    rng = np.random.default_rng(1)
    noisy = square(W // 2, H // 2, 32, GREY)
    noisy[..., :3] = np.clip(noisy[..., :3].astype(int) + rng.integers(-60, 61, (H, W, 1)), 0, 255)
    lit = []
    for smoothing in (0, 2):
        with Rig(ctx, threshold=0.2, smoothing=smoothing, steady=0) as r:
            r.frame(noisy)
            lit.append(int((r.lines()[H // 2 - 8:H // 2 + 8, 40:56] > 0.5).sum()))   # inside the square
    assert lit[0] > 20 and lit[1] < lit[0] / 4


# -- contours from a wire -----------------------------------------------------------------------

PATTERN = {"id": "pat1", "module": "pattern", "params": {"pattern": "circles", "spacing": 0.08}}


def test_from_a_phase_wire_the_lines_are_its_contours_the_same_every_frame(ctx):
    with Rig(ctx, extra=[PATTERN], feed=("pat1", "phase"), source="wire", width=1.5, steady=1) as r:
        r.frame()
        first = r.lines().copy()
        for _ in range(5):
            r.frame()
        assert np.array_equal(r.lines(), first)                         # a still pattern: still lines
        phase = r.host.read_output("pat1", "phase")[H // 2, :, 0]
        crossings = int(np.sum(np.floor(phase[1:]) != np.floor(phase[:-1])))
        assert crossings >= 6
        assert runs(first[H // 2]) == crossings                         # a line at each whole cycle
        near = np.abs(phase - np.round(phase)) / np.maximum(np.abs(np.gradient(phase)), 1e-6)
        assert first[H // 2][near > 2].max() < 0.05                     # and nowhere 2 px from one


def test_from_a_coordinates_wire_the_lines_are_a_grid_of_its_contours(ctx):
    with Rig(ctx, extra=[PATTERN], feed=("pat1", "coordinates"), source="wire", spacing=0.25, width=1.5,
             steady=0) as r:
        r.frame()
        coords = r.host.read_output("pat1", "coordinates")
        across = coords[H // 2 + 3, :, 0] / 0.25
        crossings = int(np.sum(np.floor(across[1:]) != np.floor(across[:-1])))
        assert crossings >= 2
        assert runs(r.lines()[H // 2 + 3]) == crossings


def test_a_picture_wire_with_source_wire_still_has_luma_edges(ctx):
    with Rig(ctx, source="wire", steady=0) as r:
        r.frame(SQUARE)
        assert r.lines()[H // 2, 30:34].max() > 0.9


# -- colour -------------------------------------------------------------------------------------

def test_one_colour_colours_the_lines(ctx):
    with Rig(ctx, colour_mode="colour", color="#ff0000", behind="black", steady=0) as r:
        r.frame(SQUARE)
        line = r.picture()[H // 2, 31]
        assert line[0] > 0.8 and line[1] < 0.02 and line[2] < 0.02


def test_the_inputs_own_colour_colours_the_lines(ctx):
    green = square(W // 2, H // 2, 32, (40, 220, 60))
    with Rig(ctx, colour_mode="input", behind="black", steady=0) as r:
        r.frame(green)
        line = r.picture()[H // 2, 31:34].max(axis=0)
        assert hue(line[:3]) == pytest.approx(hue(r.host.read_output("in1")[H // 2, W // 2, :3]), abs=5)


def test_hue_from_direction_turns_half_way_round_from_one_side_to_the_other(ctx):
    with Rig(ctx, colour_mode="direction", behind="black", steady=0) as r:
        r.frame(SQUARE)
        left, right = r.picture()[H // 2, 31, :3], r.picture()[H // 2, 64, :3]
        assert abs(turn(hue(left), hue(right))) == pytest.approx(180, abs=8)
        r.set(rotation=90)
        r.frame(dt=1)                                   # past the glide
        assert turn(hue(left), hue(r.picture()[H // 2, 31, :3])) == pytest.approx(90, abs=8)


def test_the_hue_rotation_follows_a_modulator(ctx):
    with Rig(ctx, colour_mode="direction", behind="black", steady=0) as r:
        r.frame(SQUARE)
        still = hue(r.picture()[H // 2, 31, :3])
        for k, v in {"shape": "square", "sync": 0, "rate": 2.0, "depth": 0.25}.items():
            assert r.host.apply_control_message(f"/lumensynth/edges1/rotation/mod/{k}", [v]), k
        r.host.set_time(0.1)                            # 0.2 cycles: up, +90 degrees
        r.host.run_frame()
        up = hue(r.picture()[H // 2, 31, :3])
        r.host.set_time(0.3)                            # 0.6 cycles: down, -90
        r.host.run_frame()
        down = hue(r.picture()[H // 2, 31, :3])
        assert turn(still, up) == pytest.approx(90, abs=8)
        assert turn(still, down) == pytest.approx(-90, abs=8)


# -- behind -------------------------------------------------------------------------------------

def test_behind_the_lines_is_transparent_black_or_the_input(ctx):
    with Rig(ctx, colour_mode="colour", glow=0, behind="transparent", steady=0) as r:
        r.frame(SQUARE)
        p = r.picture()
        assert p[H // 2, W // 2, 3] == 0 and p[H // 2, 31, 3] > 0.9            # alpha is the line
        r.set(behind="black")
        r.frame()
        p = r.picture()
        assert p[H // 2, W // 2].tolist() == [0, 0, 0, 1]
        r.set(behind="input", color="#ff0000")
        r.frame()
        p = r.picture()
        assert p[H // 2, W // 2] == pytest.approx([1, 1, 1, 1], abs=0.01)     # the white square
        assert p[H // 2, 31, 1] < 0.1                                           # a red line over it


# -- Steady -------------------------------------------------------------------------------------

def shimmer(ctx, steady, seed=2, frames=30):
    """How much the line pixels change frame to frame on a noisy square, on average."""
    rng = np.random.default_rng(seed)
    with Rig(ctx, steady=steady) as r:
        changes, last = [], None
        for _ in range(frames):
            noisy = SQUARE.copy()
            noisy[..., :3] = np.clip(noisy[..., :3].astype(int) + rng.integers(-60, 61, (H, W, 1)), 0, 255)
            r.frame(noisy)
            lines = r.lines().copy()
            if last is not None:
                changes.append(np.abs(lines - last).mean())
            last = lines
        return float(np.mean(changes[5:]))


def test_steady_cuts_the_shimmer_on_a_noisy_input(ctx):
    off, on = shimmer(ctx, 0), shimmer(ctx, 1)
    assert off > 0.005                                  # the noise does make lines shimmer
    assert on < off / 3


def test_steady_holds_a_line_down_to_a_lower_threshold(ctx):
    weak = square(W // 2, H // 2, 32, (90, 90, 90))     # an edge just under the threshold (0.33 encoded)
    for steady, held in ((0, False), (1, True)):
        with Rig(ctx, threshold=0.4, steady=steady) as r:
            for _ in range(10):
                r.frame(SQUARE)
            for _ in range(30):
                r.frame(weak)
            assert (r.lines()[H // 2, 30:34].max() > 0.5) == held, steady
            r.frame(flat(BLACK))                        # no edge at all: it goes
            for _ in range(30):
                r.frame()
            assert r.lines().max() < 0.05


def test_steady_eases_the_strength_over_time_the_same_at_30_and_60_fps(ctx):
    seen = {}
    for fps in (30, 60):
        with Rig(ctx, steady=1) as r:
            r.frame(flat(BLACK), 1 / fps)
            curve = []
            for k in range(fps // 2):                   # the square comes on: half a second
                r.frame(SQUARE, 1 / fps)
                if (k + 1) % (fps // 10) == 0:           # every tenth of a second
                    curve.append(float(r.strength()[H // 2, 31]))
            seen[fps] = curve
    assert seen[30][0] < 0.7                            # it eases in (1 - 1/e at 0.1 s), not at once
    assert seen[30][-1] > 0.95
    assert seen[30] == pytest.approx(seen[60], abs=0.03)


def test_with_steady_a_moving_edge_leaves_no_trail_even_on_a_noisy_input(ctx):
    rng = np.random.default_rng(3)
    with Rig(ctx, threshold=0.2, steady=1) as r:
        for k in range(40):                             # a square moving right 1 px a frame, then gone
            noisy = square(24 + k, H // 2, 16) if k < 20 else flat(BLACK)
            noisy[..., :3] = np.clip(noisy[..., :3].astype(int) + rng.integers(-30, 31, (H, W, 1)), 0, 255)
            r.frame(noisy)
            if k == 19:
                assert r.lines()[H // 2, 24 + k - 8 - 1:24 + k - 8 + 1].max() > 0.5     # its left edge, now
                assert r.lines()[H // 2 - 4:H // 2 + 4, 14:20].max() < 0.5              # not where it was
        assert r.lines()[H // 2 - 10:H // 2 + 10, 20:56].mean() < 0.05                  # gone a third of a second on


def test_steady_off_follows_the_input_at_once(ctx):
    with Rig(ctx, steady=0) as r:
        r.frame(flat(BLACK))
        r.frame(SQUARE)
        assert r.lines()[H // 2, 31] > 0.95
        r.frame(flat(BLACK))
        assert r.lines().max() == 0


# -- saving, Presets and OSC --------------------------------------------------------------------

SET = {"operator": "dog", "source": "wire", "threshold": 0.35, "width": 3.0, "smoothing": 1.5,
       "colour_mode": "direction", "rotation": 45.0, "behind": "input", "steady": 0.5, "softness": 0.1}


def values(host):
    v = host.graph.instances["edges1"].values.now()
    return {k: v[k] for k in SET}


def test_parameters_survive_osc_a_save_and_presets(ctx, tmp_path):
    with Rig(ctx, folder=tmp_path) as r:
        r.set(**SET)
        r.frame(dt=10)
        assert values(r.host) == SET
        saved = r.host.patch()
        r.host.save_preset("edges1", "mine")
        r.set(operator="sobel", width=1, rotation=0)
        r.host.recall_preset("edges1", "mine")
        r.frame(dt=10)
        assert values(r.host) == SET
        r.host.load_patch(saved)
        assert values(r.host) == SET
