"""The Feedback effect (scoobiekw/MagicLumenSynth#258) through the headless Host: its own loop (a
one-frame history of its `loop` output), Trails that fade per second and Copies that draw exactly
N, the field-driven transform, the OKLCH hue walk, the entry and reveal keys, On the beat, Reset
and Freeze, and its parameters through a save, Presets and OSC.

A stand-in NDI source (as test_lumensynth_key.py's) sends generated 8-bit pictures stretched over
the canvas, one a frame (the last is held). The default 120 BPM master clock puts beat b at b / 2
seconds. They skip without an OpenGL 3.3 context."""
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
from test_lumensynth_sources import Receivers  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64                           # the canvas (and the pictures), px
WHITE, BLACK, GREY = (255, 255, 255), (0, 0, 0), (128, 128, 128)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def decode(c):
    """sRGB's encoded values (0..1) as linear light."""
    c = np.asarray(c, dtype=float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def flat(colour):
    f = np.zeros((H, W, 4), np.uint8)
    f[...] = (*colour, 255)
    return f


def square(cx, cy, side, colour=WHITE, background=BLACK):
    """A square `side` px wide centred on (cx, cy) (px, top row 0) over `background`."""
    f = flat(background)
    f[cy - side // 2:cy - side // 2 + side, cx - side // 2:cx - side // 2 + side] = (*colour, 255)
    return f


def halves(left, right):
    f = flat(left)
    f[:, W // 2:] = (*right, 255)
    return f


def runs(row, level=0.25):
    """How many separate runs of pixels brighter than `level` a row (of luminances) has."""
    lit = np.concatenate([[False], np.asarray(row) > level, [False]])
    return int(np.sum(lit[1:] & ~lit[:-1]))


# OKLab (Björn Ottosson's), on linear sRGB
M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566],
               [0.0883024619, 0.2817188376, 0.6299787005]])
M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468], [1.9779984951, -2.4285922050, 0.4505937099],
               [0.0259040371, 0.7827717662, -0.8086757660]])


def oklch(c):
    """Linear sRGB as OKLCH's (lightness, chroma, hue in degrees)."""
    lab = M2 @ np.cbrt(M1 @ np.asarray(c, dtype=float))
    return lab[0], float(np.hypot(lab[1], lab[2])), float(np.degrees(np.arctan2(lab[2], lab[1])) % 360)


def rgb_hue_rotate(deg):
    """The usual RGB hue rotation (CSS's hue-rotate() matrix), what the OKLCH walk is set against."""
    a = np.radians(deg)
    c, s = np.cos(a), np.sin(a)
    return np.array([[0.213 + c * 0.787 - s * 0.213, 0.715 - c * 0.715 - s * 0.715, 0.072 - c * 0.072 + s * 0.928],
                     [0.213 - c * 0.213 + s * 0.143, 0.715 + c * 0.285 + s * 0.140, 0.072 - c * 0.072 - s * 0.283],
                     [0.213 - c * 0.213 - s * 0.787, 0.715 - c * 0.715 + s * 0.715, 0.072 + c * 0.928 + s * 0.072]])


class Rig:
    """An NDI In into fb1, a Feedback, both watched; time starts at 0 (beat 0)."""

    def __init__(self, ctx, extra=(), wires=(), depth=None, feed=("in1", "picture"), folder=None, **params):
        self.receivers = Receivers()
        self.host = Host((W, H), ctx=ctx, receivers=self.receivers, module_dirs=[MODULES_DIR, TEST_MODULES],
                         folder=folder)
        fb = {"id": "fb1", "module": "feedback", "params": params}
        if depth:
            fb["depth"] = depth
        instances = [{"id": "in1", "module": "ndi_in", "params": {"fit": "stretch"}}, fb, *extra]
        self.host.load_patch({"format": 4, "instances": instances,
                              "wires": [{"from": list(feed), "to": ["fb1", "picture"]}, *wires]})
        self.host.watch(["fb1"])
        self.host.read_output("fb1", "loop")
        inst = self.host.graph.instances["fb1"]
        assert inst.error is None, inst.error       # a shader that didn't compile runs as a passthrough
        self.host.set_time(0.0)

    def frame(self, picture=None, dt=1 / 60):
        """Run a frame `dt` seconds on, the source sending `picture` (None: it holds its last)."""
        if picture is not None:
            self.receivers.opened[-1].pictures.append(picture)
        self.host.set_time(self.host.time + dt)
        self.host.run_frame()

    def set(self, **params):
        for k, v in params.items():
            assert self.host.apply_control_message(f"/lumensynth/fb1/{k}", v if isinstance(v, list) else [v]), k

    def picture(self):
        """The picture output, premultiplied linear (h, w, 4), top row first."""
        return self.host.read_output("fb1", "picture")

    def loop(self):
        return self.host.read_output("fb1", "loop")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.host.release()


def lum(px):
    return float(np.dot(px[..., :3], (0.2126, 0.7152, 0.0722)))


# -- the module ---------------------------------------------------------------------------------

def test_it_is_an_effect_under_process_with_a_loop_output(ctx):
    m = load_manifest(MODULES_DIR / "feedback")
    assert node_graph.category(m) == "Process"
    assert m.mix and m.parameter(MIX.id) is not None
    assert [i.id for i in m.inputs] == ["picture"]
    assert [o.id for o in m.outputs] == ["picture", "loop"]
    assert [(h.of, h.port, h.frames) for h in m.history] == [("output", "loop", 1)]
    assert {p.id for p in m.parameters if p.field} == {"zoom", "rotate", "offset_x", "offset_y", "pivot_x", "pivot_y"}
    assert m.parameter("repeat").choices == ("trails", "copies")
    assert m.parameter("combine").choices == ("over", "add", "screen", "max")
    assert m.parameter("edge").choices == ("clamp", "wrap", "mirror")
    assert m.parameter("reset").type == m.parameter("freeze").type == "trigger"


# -- Trails and Copies --------------------------------------------------------------------------

@pytest.mark.parametrize("fps", [30, 60])
def test_trails_fade_by_decay_per_second_at_any_frame_rate(ctx, fps):
    with Rig(ctx, decay=0.5) as r:
        for _ in range(3):
            r.frame(flat(WHITE), 1 / fps)
        r.frame(flat(BLACK), 1 / fps)               # the trail starts here: one frame faded
        for _ in range(fps - 1):
            r.frame(dt=1 / fps)
        assert lum(r.picture()[H // 2, W // 2]) == pytest.approx(0.5, abs=0.01)     # half gone in a second
        for _ in range(fps):
            r.frame(dt=1 / fps)
        assert lum(r.picture()[H // 2, W // 2]) == pytest.approx(0.25, abs=0.01)


@pytest.mark.parametrize("fps", [30, 60])
def test_a_trails_offset_moves_as_far_in_a_second_at_any_frame_rate(ctx, fps):
    with Rig(ctx, decay=0, offset_x=0.25) as r:
        r.frame(square(16, H // 2, 4), 1 / fps)    # one frame of a square, then black (max: no change)
        for _ in range(fps):
            r.frame(flat(BLACK), 1 / fps)
        row = r.loop()[H // 2, :, 0]
        assert abs(int(np.argmax(row)) - (16 + W // 4)) <= 2        # a quarter of the width on


@pytest.mark.parametrize("n", [1, 3, 6])
def test_copies_draws_exactly_n_copies(ctx, n):
    with Rig(ctx, repeat="copies", copies=n, decay=0, offset_x=0.12) as r:
        r.frame(square(8, H // 2, 4))
        r.frame()
        row = r.picture()[H // 2, :, 0]
        assert runs(row) == n + 1                   # the picture and n copies
        assert row[8 + round(n * 0.12 * W)] > 0.5   # the last n offsets on
        assert row[8 + round((n + 1) * 0.12 * W)] < 0.25


def test_each_copy_fades_by_decay(ctx):
    with Rig(ctx, repeat="copies", copies=2, decay=0.5, offset_x=0.25) as r:
        r.frame(square(12, H // 2, 4))
        r.frame()
        row = r.picture()[H // 2, :, 0]
        assert row[12] == pytest.approx(1, abs=0.01)
        assert row[12 + W // 4] == pytest.approx(0.5, abs=0.01)
        assert row[12 + W // 2] == pytest.approx(0.25, abs=0.01)


# -- the transform ------------------------------------------------------------------------------

def centre(picture, skip):
    """The centre (x, y) of what is lit, px from the canvas centre, +y up, leaving out what lies
    within 3 px of `skip` (the same, the picture's own square)."""
    lit = picture[..., 0].copy()
    ys, xs = np.mgrid[0:H, 0:W]
    x, y = xs + 0.5 - W / 2, H / 2 - (ys + 0.5)
    lit[(np.abs(x - skip[0]) < 4) & (np.abs(y - skip[1]) < 4)] = 0
    return float((lit * x).sum() / lit.sum()), float((lit * y).sum() / lit.sum())


@pytest.mark.parametrize("params, at", [
    ({"offset_x": 0.25}, (10 + W / 4, 0)),
    ({"offset_y": 0.25}, (10, H / 4)),                  # +y is up
    ({"zoom": 2}, (20, 0)),                             # about the pivot, the centre
    ({"rotate": 90}, (0, 10)),                          # anticlockwise
    ({"zoom": 2, "pivot_x": -10 / W}, (30, 0)),         # about a pivot 10 px left of the centre
])
def test_zoom_rotate_and_offset_move_each_repeat(ctx, params, at):
    with Rig(ctx, repeat="copies", copies=1, decay=0, **params) as r:
        r.frame(square(W // 2 + 10, H // 2, 2))
        x, y = centre(r.picture(), (10, 0))
        assert x == pytest.approx(at[0], abs=0.5) and y == pytest.approx(at[1], abs=0.5)


def test_a_field_wired_into_the_offset_bends_it_per_pixel(ctx):
    # the swatch is white in the canvas's left half (luminance 1) and transparent in its right (0)
    swatch = {"id": "field1", "module": "swatch", "params": {"r": 1, "g": 1, "b": 1, "split": True}}
    with Rig(ctx, extra=[swatch], wires=[{"from": ["field1", "picture"], "to": ["fb1", "offset_y"]}],
             depth={"offset_y": 0.25}, repeat="copies", copies=1, decay=0) as r:
        stripe = flat(BLACK)
        stripe[H // 2 + 8:H // 2 + 10] = (*WHITE, 255)
        r.frame(stripe)
        r.frame()
        p = r.picture()[..., 0]
        left, right = p[:, W // 4], p[:, 3 * W // 4]
        assert runs(left) == 2 and runs(right) == 1         # a copy a quarter up on the left only
        assert left[H // 2 + 9 - H // 4] > 0.5


# -- the hue walk -------------------------------------------------------------------------------

def test_the_hue_walk_stays_saturated_over_50_repeats_where_an_rgb_rotation_muddies(ctx):
    colour = (204, 77, 51)                              # an orange
    with Rig(ctx, decay=0, hue_walk=180, on_beat=True, beat_unit="bar") as r:   # 6 degrees a frame at 30 fps
        r.frame(flat(colour), 1 / 30)                   # captured on the first frame: no more till beat 4
        r.frame(flat(BLACK), 1 / 30)
        for _ in range(49):
            r.frame(dt=1 / 30)
        walked = r.picture()[H // 2, W // 2, :3]
    start = decode(np.array(colour) / 255)
    rotated = start.copy()
    for _ in range(50):
        rotated = np.clip(rgb_hue_rotate(6) @ rotated, 0, 1)
    _, c0, h0 = oklch(start)
    _, c1, h1 = oklch(walked)
    assert c1 == pytest.approx(c0, rel=0.05)            # as saturated as it began
    assert (h1 - h0) % 360 == pytest.approx(300, abs=3)     # 50 steps of 6 degrees round
    assert oklch(rotated)[1] < 0.7 * c0                 # the RGB rotation lost a third or more


# -- the keys -----------------------------------------------------------------------------------

def test_the_entry_key_limits_what_enters_the_loop(ctx):
    both = square(24, H // 2, 8)
    both[H // 2 - 4:H // 2 + 4, 68:76] = (*GREY, 255)   # a grey square right of a white one
    with Rig(ctx, decay=0, entry_threshold=0.75) as r:
        r.frame(both)
        r.frame()
        loop, picture = r.loop(), r.picture()
        assert lum(loop[H // 2, 24]) > 0.9 and lum(loop[H // 2, 72]) == 0       # only the white entered
        assert lum(picture[H // 2, 72]) > 0.1                                   # the picture still shows the grey
        r.set(entry_invert=True)
        r.set(reset=1)
        r.frame()
        assert lum(r.loop()[H // 2, 24]) == 0 and lum(r.loop()[H // 2, 72]) > 0.1


def test_the_reveal_key_limits_where_the_trails_show(ctx):
    with Rig(ctx, decay=0, reveal_threshold=0.5) as r:
        for _ in range(3):
            r.frame(flat(GREY))                         # the loop fills with grey
        r.frame(halves(BLACK, WHITE))
        loop, picture = r.loop(), r.picture()
        assert lum(loop[H // 2, W // 4]) > 0.1          # grey trails on the left
        assert lum(picture[H // 2, W // 4]) == 0        # but hidden there: the input is dark
        r.set(reveal_invert=True)                       # now they show where the input is dark
        r.frame()
        assert lum(r.picture()[H // 2, W // 4]) == pytest.approx(lum(loop[H // 2, W // 4]), abs=0.01)


# -- On the beat, Reset and Freeze --------------------------------------------------------------

def test_on_the_beat_captures_a_new_copy_only_on_the_beats(ctx):
    with Rig(ctx, decay=0, on_beat=True) as r:
        seen = []
        for k in range(12):                             # a square further right each frame, at 0.05 .. 1.15 s
            r.frame(square(6 + 7 * k, H // 2, 4), 0.1 if k else 0.05)
            seen.append(6 + 7 * k)
        row = r.loop()[H // 2, :, 0]
        kept = [x for x in seen if row[x] > 0.5]
        # the first frame captures, then the first frames past beat 1 (0.5 s) and beat 2 (1 s)
        assert kept == [6, 6 + 7 * 5, 6 + 7 * 10]


def test_reset_clears_the_loop(ctx):
    with Rig(ctx, decay=0) as r:
        for _ in range(3):
            r.frame(flat(WHITE))
        r.frame(flat(BLACK))
        assert lum(r.loop()[H // 2, W // 2]) > 0.9      # decay 0: it would stay
        r.set(reset=1)
        r.frame()
        assert np.abs(r.loop()[..., :3]).max() == 0 and np.abs(r.picture()[..., :3]).max() == 0
        r.frame()
        assert np.abs(r.loop()[..., :3]).max() == 0


def test_freeze_holds_the_loop_and_freeze_again_lets_it_go(ctx):
    with Rig(ctx, decay=0.5) as r:
        for _ in range(3):
            r.frame(flat(WHITE))
        r.set(freeze=1)
        r.frame(square(W // 2, H // 2, 4, BLACK, WHITE))    # what comes in now doesn't enter
        for _ in range(60):
            r.frame(flat(BLACK))
        assert lum(r.loop()[H // 2, W // 2]) == pytest.approx(1, abs=0.01)    # a second on: held
        assert lum(r.picture()[H // 2, W // 2]) == pytest.approx(1, abs=0.01)
        r.set(freeze=1)
        for _ in range(60):
            r.frame()
        assert lum(r.loop()[H // 2, W // 2]) == pytest.approx(0.5, abs=0.02)


def test_a_bad_frame_doesnt_stick_in_the_loop(ctx):
    poison = {"id": "nan1", "module": "nan_source"}
    with Rig(ctx, extra=[poison], feed=("nan1", "picture"), decay=0) as r:
        r.frame()                                       # NaN and Inf come in
        r.host.apply_control_message("/lumensynth/nan1/poison", [0])
        for _ in range(3):
            r.frame()
        assert np.isfinite(r.loop()).all() and np.isfinite(r.picture()).all()
        assert np.abs(r.loop()).max() < 2


def test_a_loop_wire_in_the_graph_still_works(ctx):
    with Rig(ctx, feed=("fb1", "picture"), decay=0.5) as r:
        for _ in range(3):
            r.frame()
        assert r.host.status()["errors"] == {}
        assert np.isfinite(r.picture()).all()


# -- saving, Presets and OSC --------------------------------------------------------------------

SET = {"repeat": "copies", "copies": 7, "zoom": 1.5, "rotate": 30.0, "hue_walk": 45.0, "combine": "screen",
       "edge": "mirror", "entry_invert": True, "reveal_threshold": 0.4, "on_beat": True, "beat_unit": "bar"}


def values(host):
    v = host.graph.instances["fb1"].values.now()
    return {k: v[k] for k in SET}


def test_parameters_survive_osc_a_save_and_presets(ctx, tmp_path):
    with Rig(ctx, folder=tmp_path) as r:
        r.set(**SET)
        r.frame(dt=10)                                  # past every glide
        assert values(r.host) == SET
        saved = r.host.patch()
        r.host.save_preset("fb1", "mine")
        r.set(repeat="trails", zoom=1, hue_walk=0)
        r.host.recall_preset("fb1", "mine")
        r.frame(dt=10)
        assert values(r.host) == SET
        r.host.load_patch(saved)
        assert values(r.host) == SET
