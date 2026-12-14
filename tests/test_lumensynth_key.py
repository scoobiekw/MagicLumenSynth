"""The Key module through the headless Host (#219): a chroma key, a luma key and a difference key
against a clean plate, the matte's clean-up (clip, grow and choke, blur, invert), its view, its
`picture` (keyed, premultiplied) and `matte` outputs, and picking the key colour in a Viewer.

A stand-in NDI source (as test_lumensynth_tracker.py's) sends generated 8-bit pictures stretched
over the canvas. The Key keys the picture's encoded values over black, as the Tracker does, so the
expected values are worked by hand from the 8-bit values and the definitions it shares with the
Tracker (shaders/LumenKey.glsl):

    Y = 0.2126 R + 0.7152 G + 0.0722 B          Cb = (B - Y) / 1.8556,  Cr = (R - Y) / 1.5748
    over(level, at, soft) = clamp((level - at) / soft + 0.5, 0, 1); with soft 0, level > at
    a chroma or difference key keeps distance d by clamp((d - tolerance) / softness, 0, 1):
    keyed out up to the tolerance, kept from tolerance + softness

The screen green here is (0, 176, 64): Y = 0.51175, Cb = -0.14053, Cr = -0.32496, so a grey's
distance from it in the chroma plane is 0.35405, and the colour halfway from it to a grey
(64, 152, 96) is half that, 0.17702. They skip without an OpenGL 3.3 context."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import tracking  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_sources import Receivers  # noqa: E402

W, H = 160, 120                         # the canvas (and the pictures), px
GREEN, GREY = (0, 176, 64), (128, 128, 128)
HALF = (64, 152, 96)                    # halfway from GREEN to GREY
GREEN_HEX = "#00b040"
HALF_DISTANCE = 0.17702


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def encode(linear):
    """Linear light as sRGB's encoded values (as read_output's are shown)."""
    c = np.clip(np.asarray(linear, dtype=float), 0, None)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def flat(colour):
    f = np.zeros((H, W, 4), np.uint8)
    f[...] = (*colour, 255)
    return f


def columns(*colours):
    """A picture of equal-width vertical stripes, left to right."""
    f = np.zeros((H, W, 4), np.uint8)
    for n, c in enumerate(colours):
        f[:, n * W // len(colours):(n + 1) * W // len(colours)] = (*c, 255)
    return f


def square(left, top, side, colour=(255, 255, 255), background=(0, 0, 0)):
    f = flat(background)
    f[top:top + side, left:left + side] = (*colour, 255)
    return f


def mid(n, count):
    """The middle column of stripe n of `count`."""
    return n * W // count + W // count // 2


class Rig:
    """An NDI In into key1 (and a Tracker, tracker1, when `tracker` gives its parameters)."""

    def __init__(self, ctx, first, tracker=None, **params):
        self.receivers = Receivers()
        self.receivers.pictures[("ndi", "any")] = [first]
        self.host = Host((W, H), ctx=ctx, receivers=self.receivers)
        instances = [{"id": "in1", "module": "ndi_in", "params": {"fit": "stretch"}},
                     {"id": "key1", "module": "key", "params": params}]
        wires = [{"from": ["in1", "picture"], "to": ["key1", "picture"]}]
        if tracker is not None:
            instances.append({"id": "tracker1", "module": "tracker", "params": {"dish_radius": 2, "soften": 0, **tracker}})
            wires.append({"from": ["in1", "picture"], "to": ["tracker1", "picture"]})
        self.host.load_patch({"format": 4, "instances": instances, "wires": wires})
        self.host.watch(["key1"] + (["tracker1"] if tracker is not None else []))
        self.service = self.host.service("key1", "key")
        for iid in ("key1", "tracker1"):
            inst = self.host.graph.instances.get(iid)
            # a shader that doesn't compile runs as a passthrough: say so, rather than read wrong outputs
            assert inst is None or inst.error is None, inst.error

    def send(self, pic):
        self.receivers.opened[-1].pictures.append(pic)

    def set(self, **params):
        for k, v in params.items():
            assert self.host.apply_control_message(f"/lumensynth/key1/{k}", v if isinstance(v, list) else [v]), k

    def frames(self, n=3):
        """Run n frames, past every glide."""
        for _ in range(n):
            self.host.set_time(self.host.time + 10)
            self.host.run_frame()

    def picture(self):
        """The picture output, premultiplied linear (h, w, 4), top row first."""
        return self.host.read_output("key1", "picture")

    def matte(self):
        return self.host.read_output("key1", "matte")[..., 0]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.host.release()


# -- chroma -----------------------------------------------------------------------------------

def test_a_green_screen_keys_to_the_worked_alpha_at_its_edge(ctx):
    pic = columns(GREEN, HALF, GREY)
    with Rig(ctx, pic, key="chroma", screen="picked", key_colour=GREEN_HEX, tolerance=0.1, softness=0.2, spill=0) as r:
        r.frames()
        m = r.matte()
        assert m[60, mid(0, 3)] == pytest.approx(0, abs=1e-3)                 # the screen
        assert m[60, mid(2, 3)] == pytest.approx(1, abs=1e-3)                 # the subject
        # the edge: (0.17702 - 0.1) / 0.2 = 0.38512
        assert m[60, mid(1, 3)] == pytest.approx((HALF_DISTANCE - 0.1) / 0.2, abs=2e-3)
        p = r.picture()
        assert p[60, mid(0, 3), 3] == pytest.approx(0, abs=1e-3)              # transparent
        assert np.allclose(encode(p[60, mid(2, 3), :3]), np.array(GREY) / 255, atol=2e-3)
        a = p[60, mid(1, 3), 3]
        assert a == pytest.approx(0.38512, abs=2e-3)
        assert np.allclose(encode(p[60, mid(1, 3), :3] / a), np.array(HALF) / 255, atol=2e-3)   # premultiplied


def test_softness_0_is_a_hard_key_at_the_tolerance(ctx):
    pic = columns(GREEN, HALF, GREY)
    with Rig(ctx, pic, key="chroma", screen="picked", key_colour=GREEN_HEX, tolerance=0.2, softness=0, spill=0) as r:
        r.frames()
        m = r.matte()
        assert m[60, mid(1, 3)] == 0                                          # 0.17702 is under 0.2
        r.set(tolerance=0.17)
        r.frames()
        assert r.matte()[60, mid(1, 3)] == 1


def test_spill_suppression_takes_the_green_cast_out_of_an_edge_pixel(ctx):
    pic = columns(GREEN, HALF, GREY)
    # HALF's chroma lies wholly toward the green, so all of it goes: grey at its luminance,
    # Y = (0.2126 x 64 + 0.7152 x 152 + 0.0722 x 96) / 255 = 0.50686
    with Rig(ctx, pic, key="chroma", screen="picked", key_colour=GREEN_HEX, tolerance=0.1, softness=0.2, spill=1) as r:
        r.frames()
        p = r.picture()[60, mid(1, 3)]
        assert np.allclose(encode(p[:3] / p[3]), 0.50686, atol=2e-3)
        r.set(spill=0.5)                                                      # half of it goes
        r.frames()
        p = r.picture()[60, mid(1, 3)]
        want = 0.50686 + (np.array(HALF) / 255 - 0.50686) / 2
        assert np.allclose(encode(p[:3] / p[3]), want, atol=2e-3)
        # a colour away from the key's keeps its chroma: the grey subject is untouched
        assert np.allclose(encode(r.picture()[60, mid(2, 3), :3]), np.array(GREY) / 255, atol=2e-3)


def test_the_blue_preset_keys_blue_not_green(ctx):
    blue = (0, 71, 187)
    pic = columns(blue, GREEN)
    with Rig(ctx, pic, key="chroma", screen="blue", tolerance=0.1, softness=0, spill=0) as r:
        r.frames()
        m = r.matte()
        assert m[60, mid(0, 2)] == 0 and m[60, mid(1, 2)] == 1


def test_a_chroma_key_keys_a_darker_and_a_lighter_part_of_the_screen(ctx):
    # the same chroma, brighter or darker by a grey: (80, 216, 120) and (0, 136, 40) are the
    # screen (40, 176, 80) plus and minus 40 on every channel, so their Cb and Cr are its
    pic = columns((80, 216, 120), (0, 136, 40), GREY)
    with Rig(ctx, pic, key="chroma", screen="picked", key_colour="#28b050", tolerance=0.05, softness=0, spill=0) as r:
        r.frames()
        m = r.matte()
        assert m[60, mid(0, 3)] == 0 and m[60, mid(1, 3)] == 0 and m[60, mid(2, 3)] == 1


def test_clicking_the_screen_in_a_viewer_picks_the_key_colour(ctx):
    teal = (0, 128, 128)
    pic = columns(teal, GREY)
    with Rig(ctx, pic, key="chroma", screen="green", tolerance=0.05, softness=0, spill=0) as r:
        r.frames()
        assert r.matte()[60, mid(0, 2)] == 1                                  # not green: kept
        x = mid(0, 2) / W * 2 - 1
        assert r.host.apply_control_message("/lumensynth/key1/pick", [x, 0.0])
        values = r.host.graph.instances["key1"].values.targets
        assert values["key_colour"] == "#008080" and values["screen"] == "picked"
        r.frames()
        assert r.matte()[60, mid(0, 2)] == 0 and r.matte()[60, mid(1, 2)] == 1
        # beside the edge, where one of the five columns picked from is the grey: still the teal
        r.set(key_colour="#000000")
        x = (W // 2 - 2 + 0.5) / W * 2 - 1
        assert r.host.apply_control_message("/lumensynth/key1/pick", [x, 0.0])
        assert r.host.graph.instances["key1"].values.targets["key_colour"] == "#008080"


# -- luma -------------------------------------------------------------------------------------

def test_a_luma_key_gives_the_worked_ramp_at_each_level(ctx):
    # greys: Y is the 8-bit value over 255. low 0.4 (soft 0.2), high 0.8 (soft 0.1):
    #   102 (0.4)       0.5                 115 (0.45098)   0.75490
    #   76 (0.29804)    0 (under 0.3)       153 (0.6)       1
    #   204 (0.8)       0.5                 230 (0.90196)   0
    levels = (76, 102, 115, 153, 204, 230)
    want = (0.0, 0.5, 0.75490, 1.0, 0.5, 0.0)
    pic = columns(*((v, v, v) for v in levels))
    with Rig(ctx, pic, key="luma", low=0.4, low_soft=0.2, high=0.8, high_soft=0.1) as r:
        r.frames()
        got = [r.matte()[60, mid(n, 6)] for n in range(6)]
        assert got == pytest.approx(want, abs=2e-3)
        r.set(keep="outside")                       # under low or over high
        r.frames()
        got = [r.matte()[60, mid(n, 6)] for n in range(6)]
        assert got == pytest.approx((1.0, 0.5, 0.24510, 0.0, 0.5, 1.0), abs=2e-3)


def test_auto_is_the_trackers_otsu_level_on_the_same_picture(ctx):
    pic = square(40, 30, 50, colour=(200, 200, 200), background=(40, 40, 40))
    with Rig(ctx, pic, tracker={"auto": True, "threshold": 0.99}, key="luma", auto=True, low=0.99,
             low_soft=0, high=1, high_soft=0) as r:
        deadline = time.monotonic() + 5
        while r.service.level is None or r.host.service("tracker1", "tracker").tracker.result().area == 0:
            r.frames(1)
            assert time.monotonic() < deadline
            time.sleep(0.005)
        r.frames()
        measured = r.host.service("tracker1", "tracker").tracker.result().threshold
        assert r.service.level == pytest.approx(measured, abs=1e-9)
        small = r.service.last_frame
        assert r.service.level == pytest.approx(tracking.otsu(tracking.luminance(small).ravel(), 0.99))
        assert 40 / 255 < r.service.level < 200 / 255
        m = r.matte()
        assert m[55, 65] == 1 and m[5, 5] == 0


# -- the Key and the Tracker key the same pixels ------------------------------------------------

@pytest.mark.parametrize("tracker, key", [
    ({"threshold": 0.45}, {"key": "luma", "low": 0.45, "high": 1, "low_soft": 0, "high_soft": 0}),
    ({"threshold": 0.45, "invert": True},
     {"key": "luma", "low": 0.45, "high": 1, "low_soft": 0, "high_soft": 0, "keep": "outside"}),
    ({"threshold": 0.99, "auto": True},
     {"key": "luma", "low": 0.99, "high": 1, "low_soft": 0, "high_soft": 0, "auto": True}),
])
def test_the_key_and_the_tracker_key_the_same_pixels(ctx, tracker, key):
    yy, xx = np.mgrid[0:H, 0:W]
    pic = np.zeros((H, W, 4), np.uint8)
    pic[..., 0] = (xx * 255 // (W - 1)).astype(np.uint8)             # a ramp in red,
    pic[..., 1] = (yy * 255 // (H - 1)).astype(np.uint8)             # one in green,
    pic[..., 2] = ((xx + yy) % 37 * 7).astype(np.uint8)              # and a stir in blue
    pic[..., 3] = 255
    with Rig(ctx, pic, tracker=tracker, **key) as r:
        deadline = time.monotonic() + 5
        while key.get("auto") and (r.service.level is None
                                   or not r.host.service("tracker1", "tracker").tracker.measured()):
            r.frames(1)
            assert time.monotonic() < deadline
            time.sleep(0.005)
        r.frames()
        keyed = r.matte()
        tracked = r.host.read_output("tracker1", "mask")[..., 3]
        assert 0.1 < keyed.mean() < 0.9                                 # something either side
        assert np.array_equal(keyed, tracked)


# -- difference -------------------------------------------------------------------------------

def test_a_clean_plate_keeps_only_what_is_new(ctx):
    yy, xx = np.mgrid[0:H, 0:W]
    room = np.zeros((H, W, 4), np.uint8)
    room[..., :3] = (xx * 200 // W)[..., None].astype(np.uint8)        # lights on: a grey ramp
    room[..., 3] = 255
    with Rig(ctx, room, key="difference", tolerance=0.1, softness=0) as r:
        r.frames()
        assert r.matte().min() == 1                                     # no plate: all kept
        r.host.fire("key1", "clean_plate")
        r.frames()
        assert r.matte().max() == 0                                     # the empty room: none
        person = room.copy()
        person[30:90, 60:100, :3] = (200, 40, 40)
        r.send(person)
        r.frames()
        m = r.matte()
        assert m[30:90, 60:100].min() == 1
        m[30:90, 60:100] = 0
        assert m.max() == 0
        # within softness: the colour's distance from the plate's (encoded RGB, over sqrt 3), here
        # 40 / 255 of red: 0.09056, so with tolerance 0.05, (0.09056 - 0.05) / 0.2 = 0.20282
        redder = room.copy()
        redder[30:90, 60:100, 0] += 40
        r.send(redder)
        r.set(tolerance=0.05, softness=0.2)
        r.frames()
        assert r.matte()[60, 80] == pytest.approx(0.20282, abs=2e-3)
        assert r.matte()[5, 5] == 0
        r.host.fire("key1", "clear_plate")
        r.frames()
        assert r.matte().min() == 1


# -- the matte's clean-up, on a generated square ------------------------------------------------

SIDE, LEFT, TOP = 40, 60, 40                # a white square on black, keyed by luma
HARD = {"key": "luma", "low": 0.5, "high": 1, "low_soft": 0, "high_soft": 0}


def box(m):
    """The kept square's (left, top, right, bottom) px, right and bottom exclusive."""
    rows, cols = np.nonzero(m > 0.5)
    return cols.min(), rows.min(), cols.max() + 1, rows.max() + 1


def test_grow_and_choke_move_the_mattes_edge_out_and_in(ctx):
    with Rig(ctx, square(LEFT, TOP, SIDE), **HARD) as r:
        r.frames()
        assert box(r.matte()) == (LEFT, TOP, LEFT + SIDE, TOP + SIDE)
        r.set(grow=4 / (H / 2))                                         # 4 px, in half heights
        r.frames()
        assert box(r.matte()) == (LEFT - 4, TOP - 4, LEFT + SIDE + 4, TOP + SIDE + 4)
        r.set(grow=-4 / (H / 2))                                        # choke
        r.frames()
        assert box(r.matte()) == (LEFT + 4, TOP + 4, LEFT + SIDE - 4, TOP + SIDE - 4)
        assert r.picture()[TOP + 2, LEFT + 20, 3] == 0                  # the picture follows it


def test_blur_ramps_the_edge_over_a_box(ctx):
    with Rig(ctx, square(LEFT, TOP, SIDE), **HARD) as r:
        r.set(blur=3 / (H / 2))                                         # a 7 px box
        r.frames()
        m = r.matte()
        row = TOP + SIDE // 2
        # across the left edge, the box covers k of its 7 columns inside: k / 7
        for col, k in ((LEFT - 4, 0), (LEFT - 3, 1), (LEFT - 1, 3), (LEFT, 4), (LEFT + 2, 6), (LEFT + 3, 7)):
            assert m[row, col] == pytest.approx(k / 7, abs=2e-3), col
        assert m[TOP - 1, LEFT - 1] == pytest.approx(9 / 49, abs=2e-3)   # a corner: 3 x 3 of 49


def test_clip_and_invert(ctx):
    levels = (51, 102, 153, 204)               # Y 0.2, 0.4, 0.6, 0.8
    pic = columns(*((v, v, v) for v in levels))
    with Rig(ctx, pic, key="luma", low=0.5, low_soft=0.8, high=1, high_soft=0) as r:
        r.frames()
        # the raw matte: (Y - 0.5) / 0.8 + 0.5 = 0.125, 0.375, 0.625, 0.875
        assert [r.matte()[60, mid(n, 4)] for n in range(4)] == pytest.approx((0.125, 0.375, 0.625, 0.875), abs=2e-3)
        r.set(clip_black=0.25, clip_white=0.75)     # (m - 0.25) / 0.5, clamped
        r.frames()
        assert [r.matte()[60, mid(n, 4)] for n in range(4)] == pytest.approx((0, 0.25, 0.75, 1), abs=2e-3)
        r.set(invert=1)
        r.frames()
        assert [r.matte()[60, mid(n, 4)] for n in range(4)] == pytest.approx((1, 0.75, 0.25, 0), abs=2e-3)


# -- outputs and view ---------------------------------------------------------------------------

def test_the_views_show_the_matte_and_the_key_over_a_checkerboard(ctx):
    pic = columns(GREEN, GREY)
    with Rig(ctx, pic, key="chroma", screen="picked", key_colour=GREEN_HEX, tolerance=0.1, softness=0, spill=0) as r:
        r.set(view="matte")
        r.frames()
        p = r.picture()
        assert np.allclose(p[60, mid(0, 2)], (0, 0, 0, 1)) and np.allclose(p[60, mid(1, 2)], (1, 1, 1, 1))
        assert np.allclose(r.matte()[60, mid(1, 2)], 1)                 # the matte output never changes
        r.set(view="checkerboard")
        r.frames()
        p = r.picture()
        assert np.allclose(p[..., 3], 1)                                # opaque
        screen = p[:, :W // 2, 0]
        assert len(np.unique(np.round(screen, 4))) == 2                 # two greys, where it's keyed
        assert np.allclose(encode(p[60, mid(1, 2), :3]), np.array(GREY) / 255, atol=2e-3)


def test_a_transparent_input_stays_transparent(ctx):
    pic = columns(GREY, GREY)
    pic[:, W // 2:, 3] = 0
    pic[:, W // 2:, :3] = 0
    with Rig(ctx, pic, key="luma", low=0.9, high=1, keep="outside", low_soft=0, high_soft=0) as r:
        r.frames()
        assert r.matte()[60, mid(0, 2)] == 1
        assert r.matte()[60, mid(1, 2)] == 0                            # the matte is the picture's alpha
        assert r.picture()[60, mid(1, 2), 3] == 0


def test_it_is_in_add_module_under_process(ctx):
    m = load_manifest(MODULES_DIR / "key")
    assert node_graph.category(m) == "Process"
    assert [o.id for o in m.outputs] == ["picture", "matte"]
    assert [i.id for i in m.inputs] == ["picture"]                      # no background: the Mixer's job
