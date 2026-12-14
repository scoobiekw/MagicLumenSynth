"""The Tracker module through the headless Host (#118, modulation sources step C): its colour key,
the `mask` and `around` outputs, the clean plate Triggers, blob counts and picking the dye.

A stand-in NDI source (as test_lumensynth_sources.py's) sends a picture of coloured discs on a
white backlight, stretched over the canvas; the dish takes in all of it. The Tracker measures on its own thread a frame or two
behind, so the tests run frames until it has. They skip without an OpenGL 3.3 context."""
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
from test_lumensynth_sources import Receivers  # noqa: E402
from test_lumensynth_sources import srgb  # noqa: E402

W, H, R = 128, 72, 10                       # the canvas and the discs' radius, px
RED, GREEN, WHITE = (220, 0, 0), (30, 200, 30), (245, 245, 245)        # RGB


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def picture(*placed, background=WHITE):
    """An RGBA picture, top row first, with a disc of each (colour, (x, y)) in px."""
    f = np.zeros((H, W, 4), np.uint8)
    f[...] = (*background, 255)
    yy, xx = np.mgrid[0:H, 0:W]
    for colour, (x, y) in placed:
        f[(xx + 0.5 - x) ** 2 + (yy + 0.5 - y) ** 2 <= R ** 2] = (*colour, 255)
    return f


def rig(**params):
    return {"format": 4, "instances": [
        {"id": "in1", "module": "ndi_in", "params": {"fit": "stretch"}},
        {"id": "tracker1", "module": "tracker", "params": {"dish_radius": 2, **params}}],
        "wires": [{"from": ["in1", "picture"], "to": ["tracker1", "picture"]}]}


class Rig:
    def __init__(self, ctx, first, **params):
        self.receivers = Receivers()
        self.receivers.pictures[("ndi", "any")] = [first]
        self.host = Host((W, H), ctx=ctx, receivers=self.receivers)
        self.host.load_patch(rig(**params))
        self.host.watch(["tracker1"])
        self.service = self.host.service("tracker1", "tracker")
        # a shader that doesn't compile runs as a passthrough: say so, rather than read wrong outputs
        assert self.host.graph.instances["tracker1"].error is None, self.host.graph.instances["tracker1"].error

    def send(self, pic):
        """The source's next picture (it holds the last one it sent)."""
        self.receivers.opened[-1].pictures.append(pic)

    def settle(self, until=lambda m: m.area > 0, frames=4):
        """Run frames until the Tracker's latest Measurement passes `until`, then `frames` more,
        so the Measurement reaches the shader."""
        deadline = time.monotonic() + 5
        while True:
            self.host.run_frame()
            m = self.service.tracker.result()
            if until(m):
                break
            assert time.monotonic() < deadline, f"the Tracker never measured what was wanted: {m}"
            time.sleep(0.005)
        for _ in range(frames):
            self.host.run_frame()
            time.sleep(0.005)
        return self.service.tracker.result()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.host.release()


def test_a_colour_key_tracks_one_dye_and_its_mask_is_that_dye(ctx):
    pic = picture((RED, (40, 36)), (GREEN, (88, 36)))
    with Rig(ctx, pic, key="colour", hue=0.0, tolerance=0.08, soften=0.0) as r:
        m = r.settle()
        assert m.cx == pytest.approx(40 / W * 2 - 1, abs=0.02) and m.cy == pytest.approx(0.0, abs=0.02)
        mask = r.host.read_output("tracker1", "mask")
        assert np.allclose(mask[36, 40], (srgb(220), 0, 0, 1), atol=2e-3)      # the dye, opaque
        assert np.allclose(mask[36, 88], 0, atol=1e-6)                         # the other dye
        assert np.allclose(mask[5, 5], 0, atol=1e-6)                           # the backlight


def test_soften_feathers_the_masks_edge_in_the_dyes_colour(ctx):
    pic = picture((RED, (64, 36)))
    out = (36, 64 + R + 2)                              # a backlight pixel just off the disc
    with Rig(ctx, pic, key="colour", hue=0.0, tolerance=0.08, soften=0.0) as r:
        r.settle()
        assert r.host.read_output("tracker1", "mask")[out][3] == 0
        r.host.apply_control_message("/lumensynth/tracker1/soften", [0.2])     # 7.2 px here
        r.host.set_time(r.host.time + 5)                                        # past its glide
        r.host.run_frame()
        mask = r.host.read_output("tracker1", "mask")
        a = mask[out][3]
        assert 0 < a < 1
        assert np.allclose(mask[out], (srgb(220) * a, 0, 0, a), atol=2e-3)     # red, not white
        assert mask[36, 64, 3] == 1 and mask[36, 64 + R + 9, 3] == 0


def test_around_is_each_pixels_position_from_the_centroid(ctx):
    pic = picture((WHITE, (40, 20)), background=(0, 0, 0))
    with Rig(ctx, pic, threshold=0.3) as r:
        m = r.settle()
        cx, cy = (m.cx + 1) / 2 * W, (m.cy + 1) / 2 * H            # the centroid in px
        around = r.host.read_output("tracker1", "around")
        for row, col in ((20, 40), (60, 100), (0, 0)):
            want = ((col + 0.5 - cx) / W, (row + 0.5 - cy) / W)   # origin there, y down, long side 1
            assert np.allclose(around[row, col], (*want, 0, 1), atol=1e-3)


def test_auto_and_the_overlay_use_the_threshold_measured(ctx):
    pic = picture((RED, (40, 36)), background=(30, 30, 30))
    with Rig(ctx, pic, threshold=0.99, auto=True, soften=0.0) as r:
        m = r.settle()
        assert 0.1 < m.threshold < 0.3
        assert r.host.read_output("tracker1", "mask")[36, 40, 3] == 1


def test_a_clean_plate_measures_only_what_changed(ctx):
    glare = picture((WHITE, (30, 36)), background=(20, 20, 20))
    with Rig(ctx, glare, threshold=0.3, soften=0.0) as r:
        r.settle()
        r.host.fire("tracker1", "clean_plate")
        r.settle(frames=6)
        r.send(picture((WHITE, (30, 36)), (WHITE, (98, 36)), background=(20, 20, 20)))
        m = r.settle(until=lambda m: m.cx > 0.4)
        assert m.cx == pytest.approx(98 / W * 2 - 1, abs=0.02)
        mask = r.host.read_output("tracker1", "mask")
        assert mask[36, 30, 3] == 0 and mask[36, 98, 3] == 1
        r.host.fire("tracker1", "clear_plate")
        m = r.settle(until=lambda m: m.cx < 0.4)
        assert m.cx == pytest.approx(((30 + 98) / 2) / W * 2 - 1, abs=0.02)


def test_blobs_counts_the_discs(ctx):
    pytest.importorskip("cv2")
    pic = picture((RED, (30, 36)), (RED, (98, 36)))
    with Rig(ctx, pic, key="colour", hue=0.0, most=4) as r:
        assert r.settle(until=lambda m: m.blobs > 0).blobs == pytest.approx(2 / 4)
        name = r.host.graph.instances["tracker1"].name
        assert r.host.measurements.take().value(f"{name}/blobs") == pytest.approx(2 / 4)


def test_clicking_the_dye_picks_its_hue(ctx):
    pic = picture((RED, (30, 36)), (GREEN, (98, 36)))
    with Rig(ctx, pic, key="colour", hue=0.5) as r:
        r.settle(until=lambda m: True)
        r.settle(until=lambda m: True)              # a small frame has been read back
        x, y = 98 / W * 2 - 1, 0.0
        assert r.host.apply_control_message("/lumensynth/tracker1/pick", [x, y])
        assert r.host.graph.instances["tracker1"].values.targets["hue"] == pytest.approx(1 / 3, abs=0.01)
        assert not r.host.apply_control_message("/lumensynth/tracker1/pick", [0.9, -0.9])   # backlight
        assert not r.host.apply_control_message("/lumensynth/in1/pick", [x, y])            # no Tracker
        assert r.settle().cx == pytest.approx(x, abs=0.02)


def test_the_motion_mask_is_what_moved_since_the_frame_before(ctx):
    dark = (20, 20, 20)
    first = picture((WHITE, (40, 36)), (WHITE, (98, 36)), background=dark)
    with Rig(ctx, first, key="motion", threshold=0.3, soften=0.0) as r:
        r.settle(until=lambda m: True)
        r.host.read_output("tracker1", "mask")              # rendered from now on, before it moves
        r.send(picture((WHITE, (52, 36)), (WHITE, (98, 36)), background=dark))
        r.host.run_frame()
        mask = r.host.read_output("tracker1", "mask")
        assert mask[36, 30 + 1, 3] == 1 and mask[36, 60, 3] == 1       # where it left, where it came
        assert mask[36, 46, 3] == 0                                     # under it both times
        assert mask[36, 98, 3] == 0                                     # the still disc
        r.host.run_frame()                                              # it has stopped
        assert not r.host.read_output("tracker1", "mask")[..., 3].any()


def test_flow_follows_a_texture_moving_right(ctx):
    cv2 = pytest.importorskip("cv2")
    noise = np.random.default_rng(3).integers(0, 255, (H, W * 2), dtype=np.uint8)
    t = cv2.normalize(cv2.GaussianBlur(noise, (0, 0), 3), None, 0, 255, cv2.NORM_MINMAX)

    def at(x):                                          # the texture, x px further right
        f = np.empty((H, W, 4), np.uint8)
        f[..., :3] = t[:, W - x:2 * W - x, None]
        f[..., 3] = 255
        return f

    with Rig(ctx, at(0)) as r:
        for x in range(1, 60):
            r.send(at(x))
        m = r.settle(until=lambda m: m.flow_x > 0.2, frames=0)
        assert abs(m.flow_y) < 0.1
        name = r.host.graph.instances["tracker1"].name
        snap = r.host.measurements.take()
        assert all(f"{name}/{k}" in snap for k in ("flow_x", "flow_y", "swirl"))
