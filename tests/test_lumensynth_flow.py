"""Flow (scoobiekw/MagicLumenSynth#874) through the headless Host. The spec: a picture moving
right reads its speed in `x`, in frame heights a second, and nothing in `y`; moving down reads it
in `y` (+x right, +y down); a still picture reads 0 everywhere, camera noise under Floor too;
`speed` is bright only where the picture moves; the same motion reads the same at 30 and 60 frames
a second, and Steady eases it in as fast at both; a source slower than the canvas reads its own
speed on every frame; after a stall it starts again; `flow` carries x and y as one coordinates
wire; Gain multiplies them all; View shows the input or the flow as colour; wired into a
Feedback's Offset X and Offset Y, the trail moves the way the picture moved; it runs only while
something reads it, and reads about the same at Half size.

A stand-in NDI source (as test_lumensynth_feedback_effect.py's) sends generated 8-bit pictures
stretched over the canvas, one a frame (the last is held): a soft random texture, moved by whole
and part pixels (a phase ramp on its Fourier transform, so it wraps round the frame and its speed
is exact). They skip without an OpenGL 3.3 context."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.graph import may_hold  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_sources import Receivers  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 256, 144                         # the canvas (and the pictures), px: landscape, so a mistake with the aspect shows
EDGE = 24                               # px from the frame's edge left out of what is checked: the
                                        # texture wraps round there, and the blur has less to go on
SPEED = 0.25                            # frame heights a second: 0.6 px a frame at 60 frames a second
OUTPUTS = ("picture", "x", "y", "speed", "flow")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Texture:
    """A soft grey texture with detail every way, none finer than `finest` cycles a frame height."""

    def __init__(self, finest=6.0, seed=1):
        rng = np.random.default_rng(seed)
        fy, fx = np.meshgrid(np.fft.fftfreq(H) * H, np.fft.fftfreq(W) * H, indexing="ij")
        self.spectrum = np.fft.fft2(rng.standard_normal((H, W))) * np.exp(-0.5 * (fx * fx + fy * fy) / finest ** 2)
        self.noise = np.random.default_rng(seed + 1)

    def moved(self, right=0.0, down=0.0, noise=0.0):
        """The texture moved `right` and `down` px, as an 8-bit picture, with `noise` (the standard
        deviation, in 8-bit steps) of a camera's noise on top, new each time."""
        fy, fx = np.meshgrid(np.fft.fftfreq(H), np.fft.fftfreq(W), indexing="ij")
        grey = np.real(np.fft.ifft2(self.spectrum * np.exp(-2j * np.pi * (fx * right + fy * down))))
        grey = 0.5 + 0.2 * grey / grey.std()
        if noise:
            grey = grey + self.noise.normal(0.0, noise / 255, grey.shape)
        v = np.clip(np.round(grey * 255), 0, 255).astype(np.uint8)
        return np.dstack([v, v, v, np.full_like(v, 255)])


def black():
    f = np.zeros((H, W, 4), np.uint8)
    f[..., 3] = 255
    return f


class Rig:
    """An NDI In (`texture`) into flow1, a Flow, watched (or what `watch` names), its outputs all
    read; time starts at 0. `extra` and `wires` add to the patch."""

    def __init__(self, ctx, extra=(), wires=(), watch=("flow1",), feed=("in1", "picture"), **params):
        self.receivers = Receivers()
        self.host = Host((W, H), ctx=ctx, receivers=self.receivers, module_dirs=[MODULES_DIR, TEST_MODULES])
        instances = [{"id": "in1", "module": "ndi_in", "params": {"fit": "stretch", "source": "texture"}},
                     {"id": "flow1", "module": "flow", "params": params}, *extra]
        self.host.load_patch({"format": 4, "instances": instances,
                              "wires": ([{"from": list(feed), "to": ["flow1", "picture"]}] if feed else []) + list(wires)})
        self.host.watch(list(watch))
        for port in OUTPUTS[1:]:                # read from the start, so no frame draws the Flow twice
            self.host.read_output("flow1", port)
        self.check()
        self.host.set_time(0.0)
        self.texture = Texture()

    def check(self):
        inst = self.host.graph.instances["flow1"]
        assert inst.error is None, inst.error       # a shader that didn't compile runs as a passthrough

    def feed(self, name):
        return next(f for f in self.receivers.opened if f.name == name)

    def frame(self, picture=None, dt=1 / 60, to="texture"):
        """Run a frame `dt` seconds on, the source `to` sending `picture` (None: it holds its last)."""
        if picture is not None:
            self.feed(to).pictures.append(picture)
        self.host.set_time(self.host.time + dt)
        self.host.run_frame()

    def move(self, right=0.0, down=0.0, seconds=0.5, fps=60, noise=0.0, picture=None):
        """Run `seconds` of the texture (or what `picture(px right, px down)` gives) moving at
        `right` and `down` frame heights a second, at `fps` frames a second, on from where the
        last move left it."""
        made = picture or (lambda x, y: self.texture.moved(x, y, noise))
        at = getattr(self, "at", (0.0, 0.0))
        for _ in range(int(round(seconds * fps))):
            at = (at[0] + right * H / fps, at[1] + down * H / fps)
            self.frame(made(*at), 1 / fps)
        self.at = at
        self.check()

    def set(self, **params):
        for k, v in params.items():
            assert self.host.apply_control_message(f"/lumensynth/flow1/{k}", v if isinstance(v, list) else [v]), k

    def read(self, port, instance="flow1"):
        """An output, premultiplied linear (h, w, 4), top row first."""
        return self.host.read_output(instance, port)

    def grey(self, port):
        """A grey output's value at each pixel, away from the frame's edge; checks it is grey and opaque."""
        out = self.read(port)
        np.testing.assert_array_equal(out[..., 0], out[..., 1])
        np.testing.assert_array_equal(out[..., 0], out[..., 2])
        np.testing.assert_array_equal(out[..., 3], 1.0)
        return out[EDGE:-EDGE, EDGE:-EDGE, 0]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.host.release()


class Sender:
    """Stands in for a Video Out's sender."""

    def send(self, texture):
        pass

    def release(self):
        pass


def close_to(values, target, within):
    """The share of `values` within `within` of `target`."""
    return float(np.mean(np.abs(values - target) <= within))


# ------------------------------------------------------------------ the manifest
def test_the_manifest_has_the_ports_and_controls_the_ticket_names():
    m = load_manifest(MODULES_DIR / "flow")
    assert [(p.id, p.kind) for p in m.inputs] == [("picture", "picture")]
    assert [(p.id, p.kind) for p in m.outputs] == [("picture", "picture"), ("x", "picture"), ("y", "picture"),
                                                   ("speed", "picture"), ("flow", "coordinates")]
    own = [p.id for p in m.parameters if p.id not in ("half_size", "bypass")]
    assert own == ["view", "gain", "noise_floor", "smoothing", "steady"]
    assert all(p.tip for p in m.parameters if p.id in own)
    assert not m.mix
    assert not may_hold(m)              # it remembers a frame: a still input isn't a still Flow


# ------------------------------------------------------------------ which way, and how fast
def test_a_picture_moving_right_reads_its_speed_in_x_and_nothing_in_y(ctx):
    with Rig(ctx) as rig:
        rig.move(right=SPEED)
        x, y, speed = rig.grey("x"), rig.grey("y"), rig.grey("speed")
    assert abs(np.median(x) - SPEED) < 0.1 * SPEED
    assert close_to(x, SPEED, 0.2 * SPEED) > 0.9            # nearly everywhere, the texture having detail everywhere
    assert abs(np.median(y)) < 0.02 * SPEED and close_to(y, 0.0, 0.2 * SPEED) > 0.9
    np.testing.assert_allclose(speed, np.hypot(x, y), atol=1e-4)


def test_a_picture_moving_down_reads_its_speed_in_y(ctx):
    with Rig(ctx) as rig:
        rig.move(down=SPEED)
        x, y = rig.grey("x"), rig.grey("y")
    assert abs(np.median(y) - SPEED) < 0.1 * SPEED and close_to(y, SPEED, 0.2 * SPEED) > 0.9
    assert abs(np.median(x)) < 0.02 * SPEED and close_to(x, 0.0, 0.2 * SPEED) > 0.9


def test_left_and_up_read_negative_and_flow_carries_both_as_coordinates(ctx):
    with Rig(ctx) as rig:
        rig.move(right=-0.2, down=-0.1)
        x, y, flow = rig.grey("x"), rig.grey("y"), rig.read("flow")
    assert abs(np.median(x) + 0.2) < 0.02 and abs(np.median(y) + 0.1) < 0.02
    inner = flow[EDGE:-EDGE, EDGE:-EDGE]
    np.testing.assert_array_equal(inner[..., 0], x)
    np.testing.assert_array_equal(inner[..., 1], y)
    np.testing.assert_array_equal(flow[..., 2], 0.0)
    np.testing.assert_array_equal(flow[..., 3], 1.0)        # its coverage: all of it


# ------------------------------------------------------------------ still, and noise
def test_a_still_picture_reads_0_everywhere(ctx):
    with Rig(ctx) as rig:
        rig.move(seconds=0.25)
        for port in ("x", "y", "speed"):
            np.testing.assert_array_equal(rig.read(port)[..., :3], 0.0)
        np.testing.assert_array_equal(rig.read("flow")[..., :2], 0.0)


def test_camera_noise_on_a_still_picture_reads_0_under_floor_and_shows_without_it(ctx):
    # Smoothing at its widest: on a canvas this small the default window holds a texel or two,
    # where a 1080p canvas's holds a hundred to average the noise over
    with Rig(ctx, smoothing=0.1) as rig:
        rig.move(seconds=0.5, noise=1.0)
        np.testing.assert_array_equal(rig.grey("speed"), 0.0)       # the default Floor
        rig.set(noise_floor=0.0)
        rig.move(seconds=0.2, noise=1.0)
        bare = rig.grey("speed")
    assert 0.0 < bare.max() < 0.01      # what Floor took out: the noise, all of it slower than Floor


def test_floor_takes_out_what_is_slower_and_leaves_what_is_faster_as_it_is(ctx):
    with Rig(ctx, noise_floor=0.2) as rig:
        rig.move(right=0.1)
        np.testing.assert_array_equal(rig.grey("speed"), 0.0)       # under Floor: nothing
        rig.set(noise_floor=0.04)
        rig.move(right=0.1, seconds=0.1)
        assert abs(np.median(rig.grey("x")) - 0.1) < 0.01          # over twice Floor: all of it


def test_speed_is_bright_only_where_the_picture_moves(ctx):
    with Rig(ctx) as rig:
        still = rig.texture.moved()

        def half_moving(right, down):
            picture = still.copy()
            picture[:, W // 2:] = rig.texture.moved(right, down)[:, W // 2:]
            return picture

        rig.move(right=SPEED, picture=half_moving)
        speed = rig.grey("speed")
    seam = W // 2 - EDGE                # the seam's column in what grey() gives
    np.testing.assert_array_equal(speed[:, :seam - 24], 0.0)        # (the window reaches a little over the seam)
    assert np.median(speed[:, seam + 24:]) > 0.8 * SPEED


# ------------------------------------------------------------------ frame rate, and Steady
def test_the_same_motion_reads_the_same_at_30_and_60_frames_a_second(ctx):
    read = {}
    for fps in (30, 60):
        with Rig(ctx) as rig:
            rig.move(right=SPEED, down=-0.5 * SPEED, fps=fps)
            read[fps] = (float(np.median(rig.grey("x"))), float(np.median(rig.grey("y"))))
    for fps in (30, 60):
        assert abs(read[fps][0] - SPEED) < 0.1 * SPEED and abs(read[fps][1] + 0.5 * SPEED) < 0.1 * SPEED
    assert abs(read[30][0] - read[60][0]) < 0.03 * SPEED and abs(read[30][1] - read[60][1]) < 0.03 * SPEED


def test_steady_eases_the_motion_in_as_fast_at_any_frame_rate_and_0_is_off(ctx):
    # Steady 1 eases with a time constant of a fifth of a second, so a fifth of a second after a
    # still picture starts to move it reads 1 - 1/e of its speed
    for fps in (30, 60):
        with Rig(ctx, steady=1.0) as rig:
            rig.move(seconds=0.5, fps=fps)
            rig.move(right=SPEED, seconds=0.2, fps=fps)
            assert abs(np.median(rig.grey("x")) / SPEED - (1 - np.exp(-1))) < 0.06, fps
    with Rig(ctx, steady=0.0) as rig:
        rig.move(seconds=0.1, noise=0.5)
        rig.move(right=SPEED, seconds=2 / 60, noise=0.5)    # a frame to see the change, on from the still one
        assert abs(np.median(rig.grey("x")) - SPEED) < 0.1 * SPEED
        rig.move(seconds=2 / 60, noise=0.5)                 # and, as a camera's noise says each frame is new, it stops at once
        assert abs(np.median(rig.grey("x"))) < 0.05 * SPEED


# ------------------------------------------------------------------ the source's own frames
def test_a_source_at_half_the_frame_rate_reads_its_speed_on_every_frame(ctx):
    # A 30 frames a second source on a 60 frames a second canvas shows each picture twice. With
    # Steady off, every frame reads the motion between the source's pictures, over the source's
    # own step: not twice the speed on a new picture and nothing on one shown again.
    with Rig(ctx, steady=0.0) as rig:
        for k in range(1, 13):
            rig.frame(rig.texture.moved(SPEED * H * k / 30, 0.0, noise=0.5))
            new = float(np.median(rig.grey("x")))
            rig.frame()
            again = float(np.median(rig.grey("x")))
            if k > 2:                   # (the first picture has none before it, and the second takes the first for a still one)
                assert abs(new - SPEED) < 0.1 * SPEED and again == new, k


def test_a_picture_with_no_noise_that_stops_reads_still_within_a_tenth_of_a_second(ctx):
    # Without noise a picture that stops looks like a source's frame shown again, for as long as
    # the slowest source followed (10 frames a second) would show one
    with Rig(ctx, steady=0.0) as rig:
        rig.move(right=SPEED, seconds=0.2)
        rig.move(seconds=3 / 60)
        assert abs(np.median(rig.grey("x")) - SPEED) < 0.1 * SPEED
        rig.move(seconds=5 / 60)
        np.testing.assert_array_equal(rig.grey("speed"), 0.0)
        rig.move(right=SPEED, seconds=1 / 60)       # and a change after it is taken as one frame's
        assert abs(np.median(rig.grey("x")) - SPEED) < 0.1 * SPEED


def test_after_a_stall_or_an_idle_it_starts_again_and_the_old_motion_is_gone(ctx):
    # A second passes between two frames (the Flow idle, or the app stalled), and the picture is
    # somewhere else: that isn't a speed, and the motion from before is over
    with Rig(ctx) as rig:
        rig.move(right=SPEED, seconds=0.5)
        rig.frame(rig.texture.moved(60.0, 20.0), dt=1.0)
        assert abs(np.median(rig.grey("x"))) < 0.1 * SPEED and np.abs(rig.grey("speed")).max() < SPEED
        rig.at = (60.0, 20.0)
        rig.move(seconds=0.1)
        np.testing.assert_array_equal(rig.grey("speed"), 0.0)
        rig.move(down=SPEED, seconds=0.5)           # and it measures again
        assert abs(np.median(rig.grey("y")) - SPEED) < 0.1 * SPEED


# ------------------------------------------------------------------ Gain and View
def test_gain_multiplies_every_output(ctx):
    with Rig(ctx, gain=4.0) as rig:
        rig.move(right=SPEED, down=-0.5 * SPEED)
        x, y, speed, flow = rig.grey("x"), rig.grey("y"), rig.grey("speed"), rig.read("flow")
    assert abs(np.median(x) - 4 * SPEED) < 0.4 * SPEED and abs(np.median(y) + 2 * SPEED) < 0.4 * SPEED
    np.testing.assert_allclose(speed, np.hypot(x, y), atol=1e-4)
    np.testing.assert_array_equal(flow[EDGE:-EDGE, EDGE:-EDGE, 0], x)


def test_view_shows_the_input_or_the_flow_as_colour(ctx):
    with Rig(ctx) as rig:
        rig.move(right=SPEED)
        np.testing.assert_array_equal(rig.read("picture"), rig.read("picture", "in1"))      # Input: as it came in
        rig.set(view="flow")
        rig.move(right=SPEED, seconds=0.1)
        right = rig.read("picture")[EDGE:-EDGE, EDGE:-EDGE]
        rig.move(down=SPEED, seconds=0.5)
        down = rig.read("picture")[EDGE:-EDGE, EDGE:-EDGE]
        rig.move(seconds=0.5)
        still = rig.read("picture")
    np.testing.assert_array_equal(right[..., 3], 1.0)
    r, g, b = (float(np.median(right[..., k])) for k in range(3))
    assert abs(r - SPEED) < 0.1 * SPEED and g < 0.1 * SPEED and b < 0.1 * SPEED       # right: red, as bright as it is fast
    r, g, b = (float(np.median(down[..., k])) for k in range(3))
    assert abs(g - SPEED) < 0.1 * SPEED and abs(r - 0.5 * SPEED) < 0.1 * SPEED and b < 0.1 * SPEED     # down: yellow-green
    np.testing.assert_array_equal(still[..., :3], 0.0)                                 # still: black


# ------------------------------------------------------------------ into a Feedback
@pytest.mark.parametrize("right, down", [(SPEED, 0.0), (0.0, SPEED), (-SPEED, -0.6 * SPEED)])
def test_wired_into_a_feedbacks_offsets_the_trail_moves_the_way_the_picture_moved(ctx, right, down):
    # A Feedback that keeps a dot it was shown for one frame (no decay), its offsets driven by the
    # Flow of the moving texture. Offset X is in canvas widths and Offset Y is up, so x goes in at
    # a depth of height / width and y at -1; the dot then drifts as the texture does.
    extra = [{"id": "in2", "module": "ndi_in", "params": {"fit": "stretch", "source": "dot"}},
             {"id": "fb1", "module": "feedback", "params": {"decay": 0.0},
              "depth": {"offset_x": H / W, "offset_y": -1.0}}]
    wires = [{"from": ["in2", "picture"], "to": ["fb1", "picture"]},
             {"from": ["flow1", "x"], "to": ["fb1", "offset_x"]},
             {"from": ["flow1", "y"], "to": ["fb1", "offset_y"]}]
    dot = black()
    dot[H // 2 - 4:H // 2 + 4, W // 2 - 4:W // 2 + 4, :3] = 255

    def centre(rig):
        light = rig.read("loop", "fb1")[..., :3].sum(axis=2)
        assert light.sum() > 0
        rows, columns = np.indices(light.shape)
        return float((columns * light).sum() / light.sum()), float((rows * light).sum() / light.sum())

    with Rig(ctx, extra=extra, wires=wires, watch=("fb1",), smoothing=0.1) as rig:
        rig.host.read_output("fb1", "loop")
        rig.frame(black(), to="dot")
        rig.move(right=right, down=down, seconds=0.5)       # the Flow settles on the motion
        rig.frame(dot, to="dot")
        rig.at = (rig.at[0] + right * H / 60, rig.at[1] + down * H / 60)
        rig.frame(rig.texture.moved(*rig.at))               # (the dot is in the loop now)
        start = centre(rig)
        rig.feed("dot").pictures.append(black())
        seconds = 0.5
        rig.move(right=right, down=down, seconds=seconds)
        end = centre(rig)
        assert rig.host.graph.instances["fb1"].error is None
    np.testing.assert_allclose((end[0] - start[0], end[1] - start[1]), (right * seconds * H, down * seconds * H), atol=2.5)


# ------------------------------------------------------------------ what it costs, and what it is given
def test_it_runs_only_while_something_reads_it(ctx):
    extra = [{"id": "fb1", "module": "feedback"}, {"id": "out1", "module": "video_out"}]
    wires = [{"from": ["in1", "picture"], "to": ["fb1", "picture"]}, {"from": ["fb1", "picture"], "to": ["out1", "picture"]}]
    with Host((W, H), ctx=ctx, receivers=Receivers(), module_dirs=[MODULES_DIR, TEST_MODULES],
              senders=lambda system, name: Sender()) as host:
        host.load_patch({"format": 4,
                         "instances": [{"id": "in1", "module": "ndi_in"}, {"id": "flow1", "module": "flow"}, *extra],
                         "wires": [{"from": ["in1", "picture"], "to": ["flow1", "picture"]}, *wires]})
        host.set_time(0.0)
        host.run_frame()
        host.set_time(0.1)
        host.run_frame()
        assert "fb1" in host.status()["ran"] and "flow1" not in host.status()["ran"]       # nothing reads it: idle
        before = dict(host.graph.pre_runs).get("flow1", 0)
        host.add_wire(["flow1", "x"], ["fb1", "offset_x"])
        host.set_time(0.2)
        host.run_frame()
        assert "flow1" in host.status()["ran"]                                              # its x drives what is on air
        before = host.graph.pre_runs["flow1"]
        host.set_time(0.3)
        host.run_frame()
        assert host.graph.pre_runs["flow1"] - before == 11                                  # its small passes, once a frame
        assert host.graph.instances["flow1"].error is None


def test_at_half_size_it_reads_about_the_same(ctx):
    with Rig(ctx, half_size=True) as rig:
        rig.texture = Texture(finest=3.0)           # detail a half-size Flow's coarser texels still hold
        rig.move(right=SPEED, down=0.5 * SPEED)
        x, y = rig.grey("x")[16:-16, 16:-16], rig.grey("y")[16:-16, 16:-16]    # (its edge texels are twice as wide too)
        assert not rig.host.graph.errors
    assert abs(np.median(x) - SPEED) < 0.15 * SPEED and abs(np.median(y) - 0.5 * SPEED) < 0.15 * SPEED
    assert close_to(x, SPEED, 0.3 * SPEED) > 0.9


def test_unplugged_every_output_is_transparent_black(ctx):
    with Rig(ctx, feed=None) as rig:
        rig.frame()
        rig.frame()
        for port in OUTPUTS:
            np.testing.assert_array_equal(rig.read(port), 0.0)


def test_a_bad_frame_does_not_stick(ctx):
    # NaN from its source reads as black: the Flow stays finite, and measures again afterwards
    extra = [{"id": "nan1", "module": "nan_source"}, {"id": "router1", "module": "router", "params": {"quantize": "immediate"}}]
    wires = [{"from": ["nan1", "picture"], "to": ["router1", "input1"]}, {"from": ["in1", "picture"], "to": ["router1", "input2"]}]
    with Rig(ctx, extra=extra, wires=wires, feed=("router1", "program")) as rig:
        rig.move(right=SPEED, seconds=0.1)
        for port in OUTPUTS[1:]:                    # (Input shows the picture as it came in, NaN and all)
            assert np.isfinite(rig.read(port)).all(), port
        assert rig.host.apply_control_message("/lumensynth/router1/program", [2])
        rig.move(right=SPEED, seconds=0.6)
        assert abs(np.median(rig.grey("x")) - SPEED) < 0.1 * SPEED
