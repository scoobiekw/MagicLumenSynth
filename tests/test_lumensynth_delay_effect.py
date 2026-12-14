"""The Delay effect (scoobiekw/MagicLumenSynth#257) through the headless Host: its input from some
time ago, in frames, seconds or beats of the master clock (a beat delay follows a change of tempo),
All or RGB (a delay a channel, alpha the largest of the three), sweeps that blend frames and never
show black, a field that gives each pixel its own delay, Freeze and its scrub, Regeneration, and
its memory against the host's budget.

A stand-in NDI source (as test_lumensynth_feedback_effect.py's) sends generated 8-bit pictures
stretched over the canvas, one a frame (the last is held). The default 120 BPM master clock and
60 fps make 30 frames a beat. They skip without an OpenGL 3.3 context."""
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
from lumensynth.app import _history_memory  # noqa: E402
from lumensynth.history import frame_bytes  # noqa: E402
from lumensynth.history import readable  # noqa: E402
from lumensynth.manifest import HISTORY_PRECISION  # noqa: E402
from lumensynth.manifest import MIX  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_sources import Receivers  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 48, 32                           # the canvas (and the pictures), px
DELAYS = ("delay", "delay_red", "delay_green", "delay_blue")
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


def flat(colour, alpha=255):
    f = np.zeros((H, W, 4), np.uint8)
    f[...] = (*colour, alpha)
    return f


def square(cx, side, colour=WHITE, background=GREY):
    """A square `side` px wide centred at x = cx (px), half way up, over `background`."""
    f = flat(background)
    f[H // 2 - side // 2:H // 2 - side // 2 + side, cx - side // 2:cx - side // 2 + side] = (*colour, 255)
    return f


def level(i):
    """Frame i's grey (sRGB, 0..255): each of 30 frames in a row its own."""
    return 10 + 8 * (i % 30)


def numbered(i):
    return flat((level(i),) * 3)


def which(px):
    """Which numbered frame (mod 30) a pixel's linear grey is."""
    found = [abs(decode(level(i) / 255) - px[0]) for i in range(30)]
    k = int(np.argmin(found))
    assert found[k] < 0.004, px
    return k


class Rig:
    """An NDI In into dl1, a Delay, watched; time starts at 0 (beat 0)."""

    def __init__(self, ctx, extra=(), wires=(), depth=None, folder=None, glide=None, **params):
        self.receivers = Receivers()
        self.host = Host((W, H), ctx=ctx, receivers=self.receivers, module_dirs=[MODULES_DIR, TEST_MODULES],
                         folder=folder)
        # the delays don't glide, so a step lands on the next frame (glide: other times)
        dl = {"id": "dl1", "module": "delay", "params": params,
              "glide": glide if glide is not None else {k: 0 for k in DELAYS}}
        if depth:
            dl["depth"] = depth
        instances = [{"id": "in1", "module": "ndi_in", "params": {"fit": "stretch"}}, dl, *extra]
        self.host.load_patch({"format": 4, "instances": instances,
                              "wires": [{"from": ["in1", "picture"], "to": ["dl1", "picture"]}, *wires]})
        self.host.watch(["dl1"])
        inst = self.host.graph.instances["dl1"]
        assert inst.error is None, inst.error       # a shader that didn't compile runs as a passthrough
        self.host.set_time(0.0)
        self.sent = 0

    def frame(self, picture=None, dt=1 / 60):
        """Run a frame `dt` seconds on, the source sending `picture` (None: it holds its last)."""
        if picture is not None:
            self.receivers.opened[-1].pictures.append(picture)
        self.host.set_time(self.host.time + dt)
        self.host.run_frame()

    def number(self, n=1, dt=1 / 60):
        """Send the next n numbered frames, one a frame."""
        for _ in range(n):
            self.frame(numbered(self.sent), dt)
            self.sent += 1

    def set(self, **params):
        for k, v in params.items():
            assert self.host.apply_control_message(f"/lumensynth/dl1/{k}", v if isinstance(v, list) else [v]), k

    def picture(self):
        """The picture output, premultiplied linear (h, w, 4), top row first."""
        return self.host.read_output("dl1", "picture")

    def ago(self, at=(H // 2, W // 2)):
        """How many frames ago the frame shown at `at` was sent (0: the last one sent)."""
        return (self.sent - 1 - which(self.picture()[at])) % 30

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.host.release()


def lum(px):
    return float(np.dot(px[..., :3], (0.2126, 0.7152, 0.0722)))


# -- the module ---------------------------------------------------------------------------------

def test_it_is_an_effect_under_process_keeping_a_history_of_what_it_records(ctx):
    m = load_manifest(MODULES_DIR / "delay")
    assert node_graph.category(m) == "Process"
    assert m.mix and m.parameter(MIX.id) is not None
    assert m.parameter(HISTORY_PRECISION.id) is not None
    assert [i.id for i in m.inputs] == ["picture"]
    assert [o.id for o in m.outputs] == ["picture", "record"]
    assert [(h.of, h.port, h.frames) for h in m.history] == [("output", "record", "max_length")]
    assert m.history[0].max_frames == 2047
    assert m.parameter("mode").choices == ("all", "rgb", "spectrum") and m.parameter("mode").default == "all"
    assert m.parameter("unit").choices == ("beats", "seconds", "frames") and m.parameter("unit").default == "beats"
    assert {p.id for p in m.parameters if p.field} == {"delay", "delay_red", "delay_green", "delay_blue"}
    assert m.parameter("freeze").type == "trigger"
    assert m.parameter("regeneration").range == (0.0, 1.0) and m.parameter("regeneration").default == 0
    assert m.parameter("max_length").whole


# -- how long ago -------------------------------------------------------------------------------

@pytest.mark.parametrize("n", [1, 4, 11])
def test_a_delay_of_n_frames_returns_the_input_n_frames_ago(ctx, n):
    with Rig(ctx, unit="frames", delay=n, max_length=16) as r:
        r.number(20)
        assert r.ago() == n


def test_a_delay_of_0_is_the_input_now(ctx):
    with Rig(ctx, unit="frames", delay=0) as r:
        r.number(5)
        assert r.ago() == 0


@pytest.mark.parametrize("fps", [30, 60])
def test_seconds_convert_at_the_frame_rate(ctx, fps):
    with Rig(ctx, unit="seconds", delay=0.1, max_length=16) as r:
        r.number(20, dt=1 / fps)
        assert r.ago() == round(0.1 * fps)


def test_beats_convert_at_the_tempo_and_follow_a_change_of_tempo(ctx):
    with Rig(ctx, delay=0.1, max_length=16) as r:          # beats, the default: at 120 BPM a beat is 30 frames
        r.number(20)
        assert r.ago() == 3
        r.host.clock.tap.tempo = 60.0                   # half the tempo: twice the time
        r.number(20)
        assert r.host.status()["clock"]["bpm"] == pytest.approx(60)
        assert r.ago() == 6


def test_a_fractional_delay_blends_the_frames_either_side(ctx):
    with Rig(ctx, unit="frames", delay=2.5, max_length=8) as r:
        r.number(10)
        a, b = decode(level(r.sent - 3) / 255), decode(level(r.sent - 4) / 255)
        assert r.picture()[H // 2, W // 2, 0] == pytest.approx((a + b) / 2, abs=0.003)


def test_a_delay_past_max_length_reads_the_oldest_frame_held(ctx):
    with Rig(ctx, unit="frames", delay=12, max_length=5) as r:
        r.number(20)
        assert r.ago() == 5


# -- All or RGB ---------------------------------------------------------------------------------

def test_rgb_mode_delays_each_channel_on_its_own(ctx):
    with Rig(ctx, mode="rgb", unit="frames", delay_red=1, delay_green=3, delay_blue=5, max_length=8) as r:
        for _ in range(4):
            r.frame(flat(BLACK))
        r.frame(flat(WHITE))
        seen = []
        for _ in range(6):
            r.frame(flat(BLACK))
            seen.append(tuple(np.round(r.picture()[H // 2, W // 2], 2)))
        assert seen == [(1, 0, 0, 1), (0, 0, 0, 1), (0, 1, 0, 1), (0, 0, 0, 1), (0, 0, 1, 1), (0, 0, 0, 1)]


def test_rgb_mode_takes_the_largest_alpha_and_each_channel_out_of_premultiplied_form(ctx):
    with Rig(ctx, mode="rgb", unit="frames", delay_red=2, delay_green=1, delay_blue=1, max_length=4) as r:
        for _ in range(3):
            r.frame(flat(BLACK, 0))                     # transparent
        r.frame(flat(WHITE, 128))                       # half-transparent white: red's, 2 frames on
        r.frame(flat((0, 255, 0), 255))                 # opaque green: green's and blue's, 1 frame on
        r.frame(flat(BLACK, 0))
        px = r.picture()[H // 2, W // 2]
        # red as white was before it was premultiplied (1), at the largest alpha (1)
        assert px == pytest.approx((1, 1, 0, 1), abs=0.01)
        r.frame(flat(BLACK, 0))
        r.frame(flat(BLACK, 0))
        assert r.picture()[H // 2, W // 2] == pytest.approx((0, 0, 0, 0), abs=0.01)   # all transparent


def test_all_mode_uses_one_delay_for_every_channel(ctx):
    with Rig(ctx, unit="frames", delay=2, delay_red=0, delay_green=5, delay_blue=7, max_length=8) as r:
        r.number(10)
        px = r.picture()[H // 2, W // 2]
        assert px[0] == px[1] == px[2] and r.ago() == 2


# -- sweeps -------------------------------------------------------------------------------------

def test_sweeping_the_delay_over_a_moving_picture_never_shows_black(ctx):
    with Rig(ctx, glide={}, unit="frames", delay=0, max_length=12) as r:      # the delay glides, as it comes
        darkest = []
        for k in range(120):
            if k == 60:
                r.set(max_length=6)                         # a new length: the history starts again
            r.set(delay=6 + 6 * np.sin(k / 5))          # an LFO's sweep, and a step every 15 frames
            if k % 15 == 0:
                r.set(delay=float(k % 13))
            r.frame(square(4 + (k * 3) % (W - 8), 6))
            darkest.append(float((r.picture()[..., :3] @ (0.2126, 0.7152, 0.0722)).min()))
        assert min(darkest) > 0.15                      # the grey background (0.22) at least, everywhere


def test_a_sweep_moves_smoothly_through_the_frames(ctx):
    with Rig(ctx, unit="frames", delay=0, max_length=16, mode="all") as r:
        r.number(20)
        r.set(freeze=1)                                 # held, so the frames stay where they are
        for k in range(15):                             # back half a frame a frame: each shows the
            r.set(delay=1 + k * 0.5)                    # blend of the frames either side
            r.frame()
            lo = int(np.floor(1 + k * 0.5))
            f = 1 + k * 0.5 - lo
            a, b = decode(level(r.sent - lo) / 255), decode(level(r.sent - lo - 1) / 255)
            assert r.picture()[H // 2, W // 2, 0] == pytest.approx(a + (b - a) * f, abs=0.003), k


# -- time displacement --------------------------------------------------------------------------

def test_a_field_wired_into_the_delay_gives_each_pixel_its_own(ctx):
    # the swatch is white in the canvas's left half (luminance 1) and transparent in its right (0)
    swatch = {"id": "field1", "module": "swatch", "params": {"r": 1, "g": 1, "b": 1, "split": True}}
    with Rig(ctx, extra=[swatch], wires=[{"from": ["field1", "picture"], "to": ["dl1", "delay"]}],
             depth={"delay": 4}, unit="frames", delay=1, max_length=8) as r:
        r.number(10)
        assert r.ago((H // 2, W // 4)) == 5 and r.ago((H // 2, 3 * W // 4)) == 1


def test_in_rgb_mode_a_field_sets_each_channels_delay_per_pixel(ctx):
    swatch = {"id": "field1", "module": "swatch", "params": {"r": 1, "g": 1, "b": 1, "split": True}}
    with Rig(ctx, extra=[swatch], wires=[{"from": ["field1", "picture"], "to": ["dl1", "delay_green"]}],
             depth={"delay_green": 3}, mode="rgb", unit="frames", delay_red=0, delay_green=0, delay_blue=0,
             max_length=8) as r:
        r.number(10)
        left, right = r.picture()[H // 2, W // 4], r.picture()[H // 2, 3 * W // 4]
        now, then = float(decode(level(r.sent - 1) / 255)), float(decode(level(r.sent - 4) / 255))
        assert list(left[:3]) == pytest.approx([now, then, now], abs=0.003)
        assert list(right[:3]) == pytest.approx([now, now, now], abs=0.003)


# -- Freeze and Regeneration --------------------------------------------------------------------

def test_freeze_holds_the_history_and_the_delay_scrubs_it(ctx):
    with Rig(ctx, unit="frames", delay=2, max_length=8) as r:
        r.number(12)                                    # frames 0 .. 11 sent
        r.set(freeze=1)
        r.number(5)                                     # 12 .. 16 don't enter
        assert which(r.picture()[H // 2, W // 2]) == 10     # still two before the freeze
        held = []
        for d in range(1, 9):                           # scrub back through the 8 frames held
            r.set(delay=d)
            r.frame()
            held.append(which(r.picture()[H // 2, W // 2]))
        assert held == [11, 10, 9, 8, 7, 6, 5, 4]
        r.set(delay=0)
        r.frame()
        assert which(r.picture()[H // 2, W // 2]) == 11     # frozen, 0 is the last frame held
        r.set(freeze=1, delay=2)                        # let go: it records again
        r.frame()
        r.number(4)
        assert r.ago() == 2


def test_a_frozen_history_started_again_shows_the_input(ctx):
    with Rig(ctx, unit="frames", delay=3, max_length=8) as r:
        r.number(5)
        r.set(freeze=1)
        r.set(max_length=6)                             # a new length: an empty history, held
        r.number(3)
        assert r.ago() == 0


def test_regeneration_repeats_echoes_beyond_max_length(ctx):
    def flash(regeneration):
        with Rig(ctx, unit="frames", delay=4, max_length=4, regeneration=regeneration) as r:
            for _ in range(6):
                r.frame(flat(BLACK))
            r.frame(flat(WHITE))
            seen = []
            for _ in range(12):
                r.frame(flat(BLACK))
                seen.append(round(lum(r.picture()[H // 2, W // 2]), 2))
            return seen
    assert flash(0.5) == [0, 0, 0, 1, 0, 0, 0, 0.5, 0, 0, 0, 0.25]
    assert flash(0.0) == [0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0]


# -- memory -------------------------------------------------------------------------------------

def test_its_memory_follows_max_length_and_shows_beside_its_precision(ctx):
    with Rig(ctx, unit="frames", delay=1, max_length=30) as r:
        r.number(2)
        frame = frame_bytes((W, H), "float16")
        assert r.host.status()["history_memory"]["instances"] == {"dl1": 31 * frame}
        note = _history_memory(r.host, r.host.graph.instances["dl1"])
        assert note == f"{readable(31 * frame)}: 30 frames, 0.5 s at 60 fps"


def test_over_the_budget_it_passes_its_input_through_and_says_why(ctx):
    with Rig(ctx, unit="frames", delay=3, max_length=30) as r:
        r.number(5)
        r.host.history_budget = 10 * frame_bytes((W, H), "float16")
        r.number(5)
        err = r.host.status()["errors"].get("dl1")
        assert err is not None and "of history, over the" in err and "raise the budget in Settings" in err
        assert r.ago() == 0                             # its input, passed through
        note = _history_memory(r.host, r.host.graph.instances["dl1"])
        assert note.startswith("needs ") and note.endswith(": over the budget")
        r.set(max_length=9)                                 # within it: it runs again
        r.frame()
        r.number(5)
        assert r.host.status()["errors"] == {} and r.ago() == 3


# -- saving, Presets and OSC --------------------------------------------------------------------

SET = {"mode": "rgb", "unit": "seconds", "delay": 0.75, "delay_red": 0.25, "delay_green": 0.5, "delay_blue": 1.0,
       "max_length": 90.0, "regeneration": 0.3}


def values(host):
    v = host.graph.instances["dl1"].values.now()
    return {k: v[k] for k in SET}


def test_parameters_survive_osc_a_save_and_presets(ctx, tmp_path):
    with Rig(ctx, folder=tmp_path) as r:
        r.set(**SET)
        r.frame(dt=10)                                  # past every glide
        assert values(r.host) == SET
        saved = r.host.patch()
        r.host.save_preset("dl1", "mine")
        r.set(mode="all", delay=2, regeneration=0)
        r.host.recall_preset("dl1", "mine")
        r.frame(dt=10)
        assert values(r.host) == SET
        r.host.load_patch(saved)
        assert values(r.host) == SET
