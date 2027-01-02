"""Outputs (#55) through the headless Host seam: Video Out sends the frame a receiving app would
see, sRGB RGBA8 with straight alpha, under the sender names the patch gives, over Spout on
Windows and Syphon on macOS, whatever platform the patch was saved on; NDI Out (#188) sends the
same frame over NDI on both.

Sends go to a recording stand-in for Spout, Syphon and NDI (the Host's `senders`), so these run
where no library exists; NDI's real send is tested too, where cyndilib is installed. The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux
(Mesa llvmpipe) and macOS. The Syphon test needs syphon-python: the macOS CI job installs it."""
import importlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import types
from fractions import Fraction

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import live  # noqa: E402
from lumensynth import ndi_runtime  # noqa: E402
from lumensynth import sends  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.screens import Handover  # noqa: E402
from lumensynth.screens import slots  # noqa: E402
from lumensynth.sends import Sends  # noqa: E402
from lumensynth.sends import open_sender  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 32, 24


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Senders:
    """Stands in for Spout and Syphon: records every sender opened, what it was sent (as top-down
    RGBA8, as a receiver sees it) and whether it was released."""

    def __init__(self):
        self.opened = []            # Sender, in the order opened

    def __call__(self, system, name):
        sender = Sender(system, name)
        self.opened.append(sender)
        return sender

    def live(self):
        return {s.name: s for s in self.opened if not s.released}


class Sender:
    def __init__(self, system, name):
        self.system, self.name = system, name
        self.frames = []
        self.released = False

    def send(self, texture):
        w, h = texture.size
        self.frames.append(np.frombuffer(texture.read(), np.uint8).reshape(h, w, 4)[::-1].copy())

    def release(self):
        self.released = True


def make_host(ctx, senders, platform="win32"):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=senders, platform=platform)


def flat_into_output(level, coverage=1.0, module="video_out", **output):
    return {"format": 1, "wires": [{"from": ["flat1", "picture"], "to": ["out1", "picture"]}],
            "instances": [{"id": "flat1", "module": "flat", "params": {"level": level, "coverage": coverage}},
                          {"id": "out1", "module": module, "params": output}]}


def sent(ctx, patch, instance="out1"):
    """The frame the host would send for `instance` after one frame, top row first."""
    with make_host(ctx, Senders()) as host:
        host.load_patch(patch)
        host.run_frame()
        return host.sent_frame(instance)


# --- What an Output sends: sRGB RGBA8, straight alpha

def test_an_output_sends_srgb_rgba8_with_straight_alpha(ctx):
    frame = sent(ctx, flat_into_output(0.2, coverage=0.25))
    assert frame.dtype == np.uint8 and frame.shape == (H, W, 4)
    # 0.2 linear is 0.4845 in sRGB (IEC 61966-2-1): 124 of 255, whatever the coverage (straight);
    # coverage 0.25 is alpha 64
    assert (frame == [124, 124, 124, 64]).all()


def test_an_output_clips_above_one_by_default(ctx):
    assert (sent(ctx, flat_into_output(2.0)) == 255).all()
    assert (sent(ctx, flat_into_output(16.0)) == 255).all()


@pytest.mark.parametrize("level, want", [
    (0.2, 124),         # below the knee (0.5): as clipped
    (1.0, 225),         # 0.5 + 0.5 * 0.5 / 1.0 = 0.75 linear, 0.8808 sRGB
    (2.0, 240),         # 0.5 + 0.5 * 1.5 / 2.0 = 0.875 linear, 0.9429 sRGB
    (4.0, 248),         # 0.5 + 0.5 * 3.5 / 4.0 = 0.9375 linear, 0.9720 sRGB
])
def test_the_soft_roll_off_brings_values_above_one_under_white(ctx, level, want):
    frame = sent(ctx, flat_into_output(level, coverage=0.25, highlights="roll_off"))
    assert np.abs(frame[..., :3].astype(int) - want).max() <= 1
    assert (frame[..., 3] == 64).all()


# What Spout Out (0.1.0, before Video Out replaced it) sent for a flat grey of each level, per
# highlights mode: the sRGB byte of every colour channel. Recorded from Spout Out itself, at
# levels whose sRGB value isn't near a rounding edge, so every GPU gives the same bytes.
SPOUT_OUT_SENT = {
    "clip": {0.0: 0, 0.05: 63, 0.1: 89, 0.15: 108, 0.25: 137, 0.3: 149, 0.35: 160, 0.4: 170,
             0.45: 179, 0.55: 196, 0.65: 211, 0.7: 218, 0.75: 225, 0.8: 231, 0.85: 237,
             0.95: 249, 1.0: 255, 1.5: 255, 4.0: 255},
    "roll_off": {0.25: 137, 0.45: 179, 0.55: 195, 0.6: 201, 0.75: 213, 0.9: 221, 1.0: 225,
                 1.15: 229, 1.5: 235, 1.9: 240, 2.45: 243, 2.9: 245, 3.5: 247, 4.0: 248},
}


@pytest.mark.parametrize("highlights", sorted(SPOUT_OUT_SENT))
def test_video_out_sends_the_frame_spout_out_sent(ctx, highlights):
    for level, want in SPOUT_OUT_SENT[highlights].items():
        for coverage, alpha in ((1.0, 255), (0.25, 64)):
            frame = sent(ctx, flat_into_output(level, coverage, module="video_out", highlights=highlights))
            assert (frame == [want, want, want, alpha]).all(), (level, coverage, frame[0, 0])


# --- One Video Out on every platform

@pytest.mark.parametrize("saved_as, platform, system", [
    ("spout_out", "darwin", "syphon"),      # saved on Windows, opened on a Mac
    ("syphon_out", "win32", "spout"),       # saved on a Mac, opened on Windows
    ("video_out", "darwin", "syphon"),
    ("video_out", "win32", "spout"),
])
def test_an_output_sends_over_the_platforms_system_whatever_it_was_saved_as(ctx, saved_as, platform, system):
    senders = Senders()
    patch = flat_into_output(0.2, module=saved_as, sender="Stage")
    patch["instances"][1]["version"] = "0.1.0"
    with make_host(ctx, senders, platform) as host:
        host.load_patch(patch)
        host.run_frame()
        status = host.status()["outputs"]["out1"]
    assert [(s.system, s.name, len(s.frames)) for s in senders.opened] == [(system, "Stage", 1)]
    assert (senders.opened[0].frames[0] == [124, 124, 124, 255]).all()
    assert status == {"system": system, "sender": "Stage", "sending": True, "error": None, "waiting": None,
                      "frame": {"size": [W, H], "from": None, "note": None}}


# --- Senders

def two_outputs():
    """A Pattern's picture and a flat grey, each sent under its own name."""
    return {"format": 1,
            "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.2}},
                          {"id": "flat1", "module": "flat", "params": {"level": 0.2}},
                          {"id": "lines", "module": "video_out", "params": {"sender": "Lines"}},
                          {"id": "grey", "module": "video_out", "params": {"sender": "Grey"}}],
            "wires": [{"from": ["pattern1", "picture"], "to": ["lines", "picture"]},
                      {"from": ["flat1", "picture"], "to": ["grey", "picture"]}]}


def test_a_patch_with_two_outputs_sends_two_named_senders(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(two_outputs())
        for t in (0.0, 0.1):
            host.set_time(t)
            host.run_frame()
        live = senders.live()
        assert {(s.system, s.name) for s in live.values()} == {("spout", "Lines"), ("spout", "Grey")}
        for name, instance in (("Lines", "lines"), ("Grey", "grey")):
            assert len(live[name].frames) == 2                  # one a frame; none in the warm-up
            np.testing.assert_array_equal(live[name].frames[-1], host.sent_frame(instance))
        assert (live["Grey"].frames[-1] == [124, 124, 124, 255]).all()
        lines = live["Lines"].frames[-1]
        assert lines[..., 3].min() == 0 and lines[..., 3].max() == 255      # lines on transparent
        assert host.status()["outputs"] == {
            "lines": {"system": "spout", "sender": "Lines", "sending": True, "error": None, "waiting": None,
                     "frame": {"size": [W, H], "from": None, "note": None}},
            "grey": {"system": "spout", "sender": "Grey", "sending": True, "error": None, "waiting": None,
                     "frame": {"size": [W, H], "from": None, "note": None}}}


def test_renaming_a_sender_over_osc_releases_the_old_name(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(two_outputs())
        host.run_frame()
        assert host.apply_control_message("/lumensynth/lines/sender", ["Stage left"])
        host.run_frame()
        assert set(senders.live()) == {"Stage left", "Grey"}
        assert [s.name for s in senders.opened if s.released] == ["Lines"]
        assert host.patch()["instances"][2]["params"]["sender"] == "Stage left"
        assert not host.apply_control_message("/lumensynth/lines/sender", [1.0])     # a name is text


def test_two_outputs_cant_share_a_sender_name(ctx):
    patch = two_outputs()
    patch["instances"][3]["params"]["sender"] = "Lines"
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(patch)
        host.run_frame()
        outputs = host.status()["outputs"]
    assert [s.name for s in senders.opened] == ["Lines"]
    assert len(senders.opened[0].frames) == 1
    sending = [k for k, v in outputs.items() if v["sending"]]
    refused = [v["error"] for v in outputs.values() if not v["sending"]]
    assert len(sending) == 1 and "already sends as Spout 'Lines'" in refused[0]


def test_loading_a_patch_that_keeps_a_sender_name_keeps_the_sender(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(two_outputs())
        host.run_frame()
        changed = two_outputs()
        changed["instances"][1]["params"]["level"] = 1.0
        host.load_patch(changed)
        host.run_frame()
    assert [(s.name, len(s.frames)) for s in senders.opened] == [("Lines", 2), ("Grey", 2)]
    assert (senders.opened[1].frames[-1] == 255).all()
    assert all(s.released for s in senders.opened)                  # released with the host


def test_outputs_render_where_neither_spout_nor_syphon_exists(ctx, monkeypatch):
    monkeypatch.setitem(sys.modules, "SpoutGL", None)       # import SpoutGL raises ImportError
    monkeypatch.setitem(sys.modules, "syphon", None)
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:     # the real senders
        host.load_patch(two_outputs())
        host.run_frame()
        outputs = host.status()["outputs"]
        grey = host.sent_frame("grey")
    assert (grey == [124, 124, 124, 255]).all()
    system = "Syphon" if sys.platform == "darwin" else "Spout"
    for output in ("lines", "grey"):
        assert not outputs[output]["sending"] and system in outputs[output]["error"]


def test_syphon_out_publishes_a_frame_on_macos():
    """Syphon itself: the macOS CI job installs syphon-python and sets REQUIRE_SYPHON, so there a
    missing library fails rather than skips. A Mac tester checks it in Resolume (#61)."""
    if os.environ.get("REQUIRE_SYPHON"):
        importlib.import_module("syphon")
    else:
        pytest.importorskip("syphon")
    if sys.platform != "darwin":
        pytest.skip("Syphon is macOS only")
    metal = importlib.import_module("Metal")        # pyobjc-framework-metal, which syphon-python needs
    if metal.MTLCreateSystemDefaultDevice() is None:
        pytest.skip("syphon-python imports, but this Mac (a CI VM?) has no Metal device to publish on")
    sender = open_sender("syphon", "LumenSynth test")
    try:
        assert sender.name == "LumenSynth test"
        image = np.zeros((H, W, 4), np.uint8)
        image[: H // 2] = [255, 128, 0, 255]
        sender.send_image(image)
        sender.send_image(image[::-1])
    finally:
        sender.release()


# --- NDI Out (#188): the same frame, as an NDI source, on every platform

@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_ndi_out_sends_the_frame_video_out_sends_over_ndi_on_every_platform(ctx, platform):
    senders = Senders()
    patch = flat_into_output(0.2, coverage=0.25, module="ndi_out", sender="Stage")
    with make_host(ctx, senders, platform) as host:
        host.load_patch(patch)
        host.run_frame()
        status = host.status()["outputs"]["out1"]
    assert [(s.system, s.name, len(s.frames)) for s in senders.opened] == [("ndi", "Stage", 1)]
    assert (senders.opened[0].frames[0] == [124, 124, 124, 64]).all()
    assert status == {"system": "ndi", "sender": "Stage", "sending": True, "error": None, "waiting": None,
                      "frame": {"size": [W, H], "from": None, "note": None}}


def test_video_out_and_ndi_out_can_send_under_the_same_name(ctx):
    patch = flat_into_output(0.2, sender="Stage")
    patch["instances"].append({"id": "out2", "module": "ndi_out", "params": {"sender": "Stage"}})
    patch["wires"].append({"from": ["flat1", "picture"], "to": ["out2", "picture"]})
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch(patch)
        host.run_frame()
        outputs = host.status()["outputs"]
    assert sorted((s.system, s.name) for s in senders.opened) == [("ndi", "Stage"), ("spout", "Stage")]
    assert outputs["out1"]["sending"] and outputs["out2"]["sending"]


def test_ndi_out_renders_where_cyndilib_is_missing_and_says_why(ctx, monkeypatch):
    monkeypatch.setitem(sys.modules, "cyndilib", None)          # import cyndilib raises ImportError
    monkeypatch.setitem(sys.modules, "cyndilib.sender", None)
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:     # the real senders
        host.load_patch(flat_into_output(0.2, module="ndi_out"))
        host.run_frame()
        status, frame = host.status()["outputs"]["out1"], host.sent_frame("out1")
    assert (frame == [124, 124, 124, 255]).all()
    assert not status["sending"] and status["error"].startswith("NDI Out")


def ndi_picture(data, fourcc, w, h):
    """What an NDI receiver makes of a frame sent as `fourcc`: (h, w, 4) uint8 RGBA, top row
    first. UYVA as NDI decodes it: BT.709, studio range, each two pixels' chroma shared."""
    b = np.frombuffer(bytes(data), np.uint8)
    if fourcc == "RGBA":
        return b.reshape(h, w, 4)
    assert fourcc == "UYVA" and b.size == w * h * 3
    u, y0, v, y1 = np.moveaxis(b[:w * h * 2].reshape(h, w // 2, 4).astype(float), -1, 0)
    ey = (np.stack([y0, y1], -1).reshape(h, w) - 16) / 219
    cb, cr = ((np.repeat(c, 2, axis=1) - 128) / 224 for c in (u, v))
    kr, kb = 0.2126, 0.0722
    r, bl = ey + 2 * (1 - kr) * cr, ey + 2 * (1 - kb) * cb
    g = (ey - kr * r - kb * bl) / (1 - kr - kb)
    rgb = np.clip(np.floor(np.stack([r, g, bl], -1) * 255 + 0.5), 0, 255).astype(np.uint8)
    return np.dstack([rgb, b[w * h * 2:].reshape(h, w)])


def uyva(picture):
    """`picture` ((h, w, 4) uint8 RGBA, top row first) as the UYVA bytes NDI Out should send:
    UYVY (BT.709, studio range, each two pixels' chroma averaged), then the alpha plane."""
    kr, kb = 0.2126, 0.0722
    luma = np.array([kr, 1 - kr - kb, kb])
    c = picture[..., :3] / 255
    pair = (c[:, 0::2] + c[:, 1::2]) / 2
    y, yc = 16 + 219 * (c @ luma), pair @ luma
    u, v = 128 + 224 * (pair[..., 2] - yc) / (2 * (1 - kb)), 128 + 224 * (pair[..., 0] - yc) / (2 * (1 - kr))
    uyvy = np.clip(np.floor(np.stack([u, y[:, 0::2], v, y[:, 1::2]], -1) + 0.5), 0, 255).astype(np.uint8)
    return np.concatenate([uyvy.ravel(), picture[..., 3].ravel()])


class FakeNdi:
    """Stands in for cyndilib's Sender and VideoSendFrame: records each stream opened (its name,
    size, rate, whether it is clocked, its colour form) and the frames written to it, as a
    receiver sees them (ndi_picture); `connections` receivers are connected to each. A name in
    `taken` is another program's: opening it fails as cyndilib does, and is listed in `refused`."""

    def __init__(self):
        self.streams = []
        self.taken, self.refused = set(), []
        self.connections = 1            # receivers connected to each stream
        fake = self

        class VideoSendFrame:
            def set_resolution(self, w, h):
                self.size = (w, h)

            def set_frame_rate(self, rate):
                self.rate = rate

            def set_fourcc(self, fourcc):
                self.fourcc = fourcc

        class Sender:
            def __init__(self, name, clock_video=True):
                self.name, self.clock_video, self.frames, self.raw, self.closed = name, clock_video, [], [], False
                self.audio = None

            def set_video_frame(self, frame):
                self.frame = frame

            def set_audio_frame(self, frame):
                self.audio = frame

            def open(self):
                if self.name in fake.taken:
                    fake.refused.append(self.name)
                    assert self.audio is not None, "cyndilib 0.1.4 crashes the app here"
                    raise MemoryError
                fake.streams.append(self)

            def write_video_async(self, data):
                self.raw.append(np.array(data, np.uint8))
                self.frames.append(ndi_picture(data, self.frame.fourcc, *self.frame.size))

            def get_num_connections(self, timeout):
                return fake.connections

            def close(self):
                self.closed = True

        self.Sender, self.VideoSendFrame = Sender, VideoSendFrame


def fake_cyndilib(monkeypatch):
    fake = FakeNdi()
    modules = {"cyndilib": types.ModuleType("cyndilib"),
               "cyndilib.audio_frame": types.SimpleNamespace(AudioSendFrame=type("AudioSendFrame", (), {})),
               "cyndilib.sender": types.SimpleNamespace(Sender=fake.Sender),
               "cyndilib.video_frame": types.SimpleNamespace(VideoSendFrame=fake.VideoSendFrame),
               "cyndilib.wrapper": types.ModuleType("cyndilib.wrapper"),
               "cyndilib.wrapper.ndi_structs": types.SimpleNamespace(FourCC=types.SimpleNamespace(RGBA="RGBA", UYVA="UYVA"))}
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(ndi_runtime, "load", lambda: None)
    return fake


def test_an_ndi_stream_goes_a_frame_late_right_way_up_and_reopens_for_a_new_size_or_rate(ctx, monkeypatch):
    fake = fake_cyndilib(monkeypatch)
    patch = {"format": 1, "wires": [{"from": ["card", "picture"], "to": ["out1", "picture"]}],
             "instances": [{"id": "card", "module": "testcard"},       # green rises bottom to top
                           {"id": "out1", "module": "ndi_out", "params": {"sender": "Stage"}}]}

    def frames(n):          # each sent before the next (a newer frame replaces one still waiting)
        for _ in range(n):
            host.run_frame()
            host.sends.senders[("ndi", "Stage")].flush()

    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:     # the real senders
        host.load_patch(patch)
        frames(3)
        assert [(s.name, s.clock_video, s.frame.size, s.frame.rate, s.frame.fourcc, len(s.frames))
                for s in fake.streams] == [("Stage", False, (W, H), Fraction(60), "UYVA", 2)]   # unclocked, a frame late
        sent = fake.streams[0].frames[-1]
        off = np.abs(fake.streams[0].raw[-1].astype(int) - uyva(host.sent_frame("out1")))
        assert off.max() <= 1                                               # the picture doesn't move
        assert sent[0, 0, 1] > 200 and sent[-1, 0, 1] < 50                 # top row first
        host.sends.frame_rate = 30                      # the app's rate (Automatic chose it)
        frames(1)
        host.load_patch({**patch, "canvas": [W * 2, H]})         # same sender name: the same sender
        frames(2)
        assert host.status()["outputs"]["out1"]["sending"]
    assert [(s.frame.size, s.frame.rate, len(s.frames), s.closed) for s in fake.streams] == [
        ((W, H), Fraction(60), 2, True), ((W, H), Fraction(30), 1, True), ((W * 2, H), Fraction(30), 1, True)]


def uniform_frames_sent(ctx, monkeypatch, size, count, write):
    """Send `count` frames of `size` through an NdiSender whose NDI is the stand-in: frame k is
    byte k all over. Yields, after each send and again after a flush, what NDI has been given so
    far, as (lowest alpha, highest alpha) of each frame, or (-1, -2) for one whose colour isn't
    one all over (its alpha plane and colour were sent apart: UYVA); `write(nth)` runs inside the
    nth write_video_async, on the NDI thread."""
    fake = fake_cyndilib(monkeypatch)
    received = []

    def write_video_async(self, data):
        frame = ndi_picture(data, self.frame.fourcc, *self.frame.size)     # as NDI does: copied first
        colour, alpha = frame[..., :3], frame[..., 3]
        uniform = (colour == colour[0, 0]).all()
        received.append((int(alpha.min()), int(alpha.max())) if uniform else (-1, -2))
        write(len(received))
    monkeypatch.setattr(fake.Sender, "write_video_async", write_video_async)
    w, h = size
    texture, sender = ctx.texture(size, 4), open_sender("ndi", "Stage")
    try:
        for k in range(count):
            texture.write(bytes([k]) * (w * h * 4))
            sender.send(texture)
            yield received
        sender.flush()
        yield received
    finally:
        sender.release()
        texture.release()


def test_a_newer_frame_replaces_the_one_waiting_while_ndi_is_busy(ctx, monkeypatch):
    in_ndi, go_on = threading.Event(), threading.Event()

    def held(nth):                  # NDI holds the first frame until told to go on
        in_ndi.set()
        assert go_on.wait(10)
    sends = uniform_frames_sent(ctx, monkeypatch, (W, H), 6, held)
    next(sends)                     # frame 0: read on the GPU, nothing passed on yet
    next(sends)                     # frame 1: frame 0 goes to NDI, which holds it
    assert in_ndi.wait(10)
    for _ in range(4):              # frames 2 to 5 pass on 1 to 4, each replacing the one waiting
        next(sends)
    go_on.set()
    assert next(sends) == [(0, 0), (4, 4)]          # whole frames, the newest, none twice


def test_no_ndi_frame_is_torn_or_repeated_when_ndi_is_slower_than_the_frames(ctx, monkeypatch):
    count = 200
    *_, received = uniform_frames_sent(ctx, monkeypatch, (512, 512), count,
                                       lambda nth: time.sleep(0.002 * (nth % 3)))
    assert all(low == high for low, high in received), "a frame was sent while it was being written"
    order = [low for low, _ in received]
    assert order == sorted(set(order)), "a frame was sent twice, or out of order"
    assert order[-1] == count - 2                   # a frame late, and the newest got through


def test_an_ndi_send_that_fails_says_why(ctx, monkeypatch):
    fake = fake_cyndilib(monkeypatch)

    def refuse(self, data):
        raise RuntimeError("no room")
    monkeypatch.setattr(fake.Sender, "write_video_async", refuse)
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(flat_into_output(0.2, module="ndi_out", sender="Stage"))
        host.run_frame()
        host.run_frame()
        host.sends.senders[("ndi", "Stage")].flush()
        host.run_frame()
        status = host.status()["outputs"]["out1"]
    assert not status["sending"] and status["error"] == "NDI send failed: no room"


def ndi_frames(host, n, output="out1"):
    """Run `n` frames, each sent before the next, and return `output`'s status."""
    for _ in range(n):
        host.run_frame()
        for (system, _name), sender in list(host.sends.senders.items()):
            if system == "ndi":
                sender.flush()
    return host.status()["outputs"][output]


def test_an_ndi_name_another_program_has_is_an_error_until_it_is_free(ctx, monkeypatch):
    """NDI makes no second sender of a name on a computer, and cyndilib crashed the app over it."""
    fake, now = fake_cyndilib(monkeypatch), [100.0]
    monkeypatch.setattr(sends, "time", types.SimpleNamespace(monotonic=lambda: now[0]))
    fake.taken = {"Stage"}
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(flat_into_output(0.2, module="ndi_out", sender="Stage"))
        status = ndi_frames(host, 10)
        assert not status["sending"] and status["error"] == (
            "NDI send failed: another program on this computer already sends as NDI 'Stage': "
            "give this Output another sender name")
        assert fake.refused == ["Stage"]                # not asked again every frame
        now[0] += 1.5
        assert ndi_frames(host, 5)["error"] == status["error"] and fake.refused == ["Stage"] * 2
        fake.taken = set()                              # the other program lets it go
        now[0] += 1.5
        status = ndi_frames(host, 3)
        assert status["sending"] and status["error"] is None
    stream, = fake.streams
    assert stream.name == "Stage" and stream.frames and stream.closed


def test_an_ndi_out_sends_at_once_when_a_taken_name_is_changed(ctx, monkeypatch):
    fake = fake_cyndilib(monkeypatch)
    fake.taken = {"Stage"}
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(flat_into_output(0.2, module="ndi_out", sender="Stage"))
        assert "already sends as NDI 'Stage'" in ndi_frames(host, 3)["error"]
        assert host.apply_control_message("/lumensynth/out1/sender", ["Stage left"])
        status = ndi_frames(host, 3)
        assert status["sender"] == "Stage left" and status["sending"] and status["error"] is None
    assert [s.name for s in fake.streams] == ["Stage left"]


def test_two_ndi_outs_cant_share_a_sender_name(ctx, monkeypatch):
    fake = fake_cyndilib(monkeypatch)
    patch = flat_into_output(0.2, module="ndi_out", sender="Stage")
    patch["instances"].append({"id": "out2", "module": "ndi_out", "params": {"sender": "Stage"}})
    patch["wires"].append({"from": ["flat1", "picture"], "to": ["out2", "picture"]})
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        ndi_frames(host, 3)
        outputs = host.status()["outputs"]
        refused, = [k for k, v in outputs.items() if not v["sending"]]
        assert outputs[refused]["error"].endswith("already sends as NDI 'Stage': give this Output another sender name")
        assert host.apply_control_message(f"/lumensynth/{refused}/sender", ["Stage left"])
        ndi_frames(host, 3)
        assert all(v["sending"] for v in host.status()["outputs"].values())
    assert [s.name for s in fake.streams] == ["Stage", "Stage left"] and not fake.refused


def test_an_ndi_name_longer_than_ndi_takes_says_so(ctx, monkeypatch):
    fake = fake_cyndilib(monkeypatch)
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(flat_into_output(0.2, module="ndi_out", sender="x" * 255))
        assert "too long for NDI" in ndi_frames(host, 3)["error"]
    assert not fake.streams


@pytest.mark.skipif(sys.platform != "win32", reason="what NDI does with a taken name is known on Windows only")
def test_ndi_itself_refuses_a_name_already_sent_on_this_computer(ctx, monkeypatch):
    """The real cyndilib and NDI: the second sender of a name says why, and opens once the first
    is gone. (Without NdiSender's audio frame, cyndilib 0.1.4 ends the process here.)"""
    pytest.importorskip("cyndilib")
    name = f"LumenSynth NDI name test {os.getpid()}"
    monkeypatch.setattr(sends.NdiSender, "RETRY", 0.0)
    texture, first, second = ctx.texture((W, H), 4), open_sender("ndi", name), open_sender("ndi", name)

    def error(sender):
        """What the frame passed on by this send came to."""
        for _ in range(2):              # a frame late
            try:
                sender.send(texture)
            except RuntimeError:
                pass
            sender.flush()
        return sender.error
    try:
        if error(first) is not None:
            pytest.skip(f"NDI doesn't send here: {first.error}")
        assert "another program on this computer already sends as NDI" in error(second)
        first.release()
        assert error(second) is None
    finally:
        first.release()
        second.release()
        texture.release()


def sent_over_ndi(ctx, monkeypatch, picture):
    """`picture` ((h, w, 4) uint8 RGBA, top row first) sent through an NdiSender whose NDI is the
    stand-in: the stream's colour form and what a receiver makes of the frame."""
    fake = fake_cyndilib(monkeypatch)
    h, w = picture.shape[:2]
    texture, sender = ctx.texture((w, h), 4), open_sender("ndi", "Stage")
    try:
        texture.write(np.ascontiguousarray(picture[::-1]).tobytes())       # GL's rows are bottom-up
        sender.send(texture)
        sender.send(texture)                # a frame late
        sender.flush()
    finally:
        sender.release()
        texture.release()
    stream, = fake.streams
    return stream.frame.fourcc, stream.frames[-1]


@pytest.mark.parametrize("size", [(64, 48), (62, 47), (1280, 720)])
def test_ndi_out_sends_uyva_the_right_way_up_as_close_to_rgba_as_its_rounding_allows(ctx, monkeypatch, size):
    """UYVA (#517): UYVY and an alpha plane, packed on the GPU, the right way up. Every two pixels
    share their chroma, so here they share their colour too; alpha is each pixel's own, and an
    odd height (47) ends the alpha plane part way through a texel."""
    w, h = size
    rng = np.random.default_rng(517)
    colour = np.repeat(rng.integers(0, 256, (h, w // 2, 3), np.uint8), 2, axis=1)
    picture = np.dstack([colour, rng.integers(0, 256, (h, w), np.uint8)])
    fourcc, got = sent_over_ndi(ctx, monkeypatch, picture)
    assert fourcc == "UYVA"
    np.testing.assert_array_equal(got[..., 3], picture[..., 3])           # alpha exactly, top row first
    assert np.abs(got[..., :3].astype(int) - colour).max() <= 2           # colour, but for rounding


def test_ndi_out_sends_rgba_the_right_way_up_at_an_odd_width(ctx, monkeypatch):
    """UYVY can't carry an odd width: such a frame goes as RGBA, flipped on the GPU, as it is."""
    picture = np.random.default_rng(517).integers(0, 256, (24, 33, 4), np.uint8)
    fourcc, got = sent_over_ndi(ctx, monkeypatch, picture)
    assert fourcc == "RGBA"
    np.testing.assert_array_equal(got, picture)


def test_ndi_out_sends_a_source_ndi_in_receives_on_this_computer(ctx):
    """NDI itself, both ways: NDI Out's source, received by NDI In in the same Host. Skips where
    there is no cyndilib, or no NDI source shows up (no network)."""
    pytest.importorskip("cyndilib")
    name = f"LumenSynth NDI Out test {os.getpid()}"
    patch = flat_into_output(0.2, module="ndi_out", sender=name)
    patch["instances"].append({"id": "in1", "module": "ndi_in", "params": {"source": name}})
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.watch(["in1"])
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and not host.status()["sources"]["in1"]["receiving"]:
            time.sleep(1 / 30)
            host.set_time(time.monotonic())
            host.run_frame()
        outputs, status, out = host.status()["outputs"]["out1"], host.status()["sources"]["in1"], host.read_output("in1")
    assert outputs["sending"], outputs["error"]
    if not status["receiving"]:
        pytest.skip(f"NDI Out sent, but no NDI source showed up on this computer's network: {status['error']}")
    assert status["source"].endswith(f"({name})") and status["size"] == [W, H]
    assert np.allclose(out[H // 2, W // 2], (0.2, 0.2, 0.2, 1), atol=0.03)       # back to linear light


# --- Sending nothing while there is nothing to send (#510)

def no_send_calls(host, monkeypatch):
    """Fail the test on any send through host.sends."""
    def refuse(*args, **kwargs):
        raise AssertionError(f"sent {args}")
    monkeypatch.setattr(host.sends, "send", refuse)


def test_a_patch_with_no_output_opens_no_sender_and_sends_nothing(ctx, monkeypatch):
    senders = Senders()
    patch = {"format": 1, "wires": [{"from": ["flat1", "picture"], "to": ["view", "picture"]}],
             "instances": [{"id": "flat1", "module": "flat", "params": {"level": 0.2}},
                           {"id": "view", "module": "viewer"}]}
    with make_host(ctx, senders) as host:
        host.load_patch(patch)
        no_send_calls(host, monkeypatch)
        for _ in range(3):
            host.run_frame()
        assert host.status()["outputs"] == {} and host.sends.senders == {}
    assert senders.opened == []


def test_an_output_behind_a_bypassed_source_sends_its_clear_frame_once_then_waits(ctx):
    senders = Senders()
    patch = flat_into_output(0.2, sender="Stage")
    patch["instances"][0]["params"]["bypass"] = True        # a source gives nothing
    with make_host(ctx, senders) as host:
        host.load_patch(patch)
        for _ in range(3):
            host.run_frame()
        status = host.status()["outputs"]["out1"]
        assert host.apply_control_message("/lumensynth/flat1/bypass", [0.0])
        host.run_frame()
    assert [s.name for s in senders.opened] == ["Stage"]
    frames = senders.opened[0].frames
    assert (status["sending"], status["waiting"]) == (False, "a picture")
    assert len(frames) == 2 and (frames[0] == 0).all() and (frames[1] == [124, 124, 124, 255]).all()


def test_a_video_out_with_nothing_wired_in_sends_its_clear_frame_once_then_waits(ctx):
    senders = Senders()
    unwired = flat_into_output(0.2, sender="Stage")
    unwired["wires"] = []
    with make_host(ctx, senders) as host:
        host.load_patch(unwired)
        for _ in range(4):
            host.run_frame()
        stage = senders.live()["Stage"]
        assert len(stage.frames) == 1 and (stage.frames[0] == 0).all()     # what it sent before: clear
        assert host.sent_frame("out1").shape == (H, W, 4)
        status = host.status()["outputs"]["out1"]
        assert (status["sending"], status["waiting"], status["error"]) == (False, "a picture", None)
        host.load_patch({**unwired, "canvas": [W * 2, H]})         # a new size: its clear frame again
        host.run_frame()
        host.run_frame()
        assert [f.shape for f in stage.frames] == [(H, W, 4), (H, W * 2, 4)]
        host.load_patch(flat_into_output(0.2, sender="Stage"))      # wired: it sends every frame
        host.run_frame()
        host.run_frame()
        assert host.status()["outputs"]["out1"]["sending"] and len(stage.frames) == 4
        assert (stage.frames[-1] == [124, 124, 124, 255]).all()
    assert senders.opened == [stage]                                # one sender all along


def test_a_video_out_with_nothing_wired_in_follows_the_blackout(ctx):
    senders = Senders()
    unwired = flat_into_output(0.2, sender="Stage")
    unwired["wires"] = []
    with make_host(ctx, senders) as host:
        host.load_patch(unwired)
        host.blackout.beats = 0                                 # a cut
        host.run_frame()
        assert host.apply_control_message("/lumensynth/blackout", [1])
        for _ in range(3):
            host.run_frame()
        assert host.apply_control_message("/lumensynth/blackout", [0])
        for _ in range(3):
            host.run_frame()
        frames = senders.live()["Stage"].frames
    assert len(frames) == 3                                     # clear, black, clear: each once
    assert (frames[0] == 0).all() and (frames[1] == [0, 0, 0, 255]).all() and (frames[2] == 0).all()


def counting_reads(monkeypatch, sender):
    """Count the frames `sender` (an NdiSender) packs and reads back: a list, one entry a read."""
    reads, draw = [], sender._draw_packed

    def counted(texture):
        reads.append(1)
        draw(texture)
    monkeypatch.setattr(sender, "_draw_packed", counted)
    return reads


def test_an_ndi_stream_nobody_receives_reads_nothing_back_until_a_receiver_connects(ctx, monkeypatch):
    fake = fake_cyndilib(monkeypatch)
    fake.connections = 0
    texture, sender = ctx.texture((W, H), 4), open_sender("ndi", "Stage")
    reads = counting_reads(monkeypatch, sender)
    try:
        for _ in range(2):              # the first frame read, then passed on: the stream opens
            sender.send(texture)
        sender.flush()
        assert [len(s.frames) for s in fake.streams] == [1] and len(reads) == 2
        for _ in range(10):             # announced, nobody receives: nothing read, nothing sent
            sender.send(texture)
            assert sender.waiting
        sender.flush()
        assert [len(s.frames) for s in fake.streams] == [1] and len(reads) == 2
        fake.connections = 1            # a receiver connects: it is sent the frame after next
        sender.send(texture)
        sender.send(texture)
        sender.flush()
        assert not sender.waiting and len(reads) == 4
        assert [len(s.frames) for s in fake.streams] == [2]         # the same stream, still open
    finally:
        sender.release()
        texture.release()


def test_an_ndi_out_nobody_receives_says_it_is_waiting_for_a_receiver(ctx, monkeypatch):
    fake = fake_cyndilib(monkeypatch)
    fake.connections = 0
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(flat_into_output(0.2, module="ndi_out", sender="Stage"))
        for _ in range(3):
            host.run_frame()
            host.sends.senders[("ndi", "Stage")].flush()
        status = host.status()["outputs"]["out1"]
        assert (status["sending"], status["waiting"], status["error"]) == (False, "a receiver", None)
        fake.connections = 1
        host.run_frame()
        status = host.status()["outputs"]["out1"]
        assert (status["sending"], status["waiting"]) == (True, None)


# --- Running live

class FakeTime:
    """Stands in for the time module in live.py: a clock that moves only when slept on, run
    frames or read (a little each read, so a busy wait ends)."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []            # when each sleep started

    def perf_counter(self):
        self.now += 1e-5
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(self.now)
        self.now += seconds


class FakeHost:
    """Records when each frame started; frame n (from 1) takes cost(n) seconds on the fake clock."""

    def __init__(self, clock, cost):
        self.clock, self.cost = clock, cost
        self.lock, self.time, self.starts = threading.Lock(), 0.0, []

    def set_time(self, t):
        self.time = t

    def run_frame(self):
        self.starts.append(self.clock.now)
        self.clock.now += self.cost(len(self.starts))

    def present(self):
        pass

    def status(self):
        return {"errors": {}, "outputs": {}}


def test_the_live_run_paces_frames_at_60_a_second(monkeypatch):
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    host = FakeHost(clock, lambda n: 0.002)
    assert live.run_live(host, seconds=1.0) == (61, 0)                  # at 0 s, 1/60 s, ... 1 s
    gaps = np.diff(host.starts)
    assert np.allclose(gaps, 1 / 60, atol=1e-3)
    assert host.time == pytest.approx(host.starts[-1], abs=1e-3)       # the clock follows the wall clock


def test_the_live_run_calls_before_frame_then_the_frame_then_each_frame_inside_the_meter(monkeypatch):
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    calls = []

    class Host(FakeHost):
        def set_time(self, t):
            super().set_time(t)
            calls.append("time")

        def run_frame(self):
            super().run_frame()
            calls.append("frame")

    class Meter:
        def __init__(self):
            self.took = []

        def add(self, began, ended):
            self.took.append(ended - began)

    def before(n):
        calls.append(("before", n))
        clock.now += 0.001

    meter = Meter()
    live.run_live(Host(clock, lambda n: 0.002), seconds=1.5 / 60, before_frame=before,
                  each_frame=lambda n: calls.append(("each", n)), meter=meter)
    assert calls == [("before", 1), "time", "frame", ("each", 1), ("before", 2), "time", "frame", ("each", 2)]
    assert meter.took == pytest.approx([0.003, 0.003], abs=1e-4)      # before_frame's time is the frame's work too


def test_the_live_run_presents_each_frame_with_the_lock_free_and_outside_the_meter(monkeypatch):
    """The projector windows' swaps wait for a screen's refresh (#506): run_live presents a frame
    after it lets Host.lock go, so the page and OSC never wait for a screen, and after the meter
    has the frame's work, so the wait isn't counted as render time."""
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    host = FakeHost(clock, lambda n: 0.002)
    meter = live.FrameMeter(60)
    seen = []

    def present():
        free = host.lock.acquire(blocking=False)        # a plain Lock: held, this thread can't take it
        if free:
            host.lock.release()
        seen.append((free, len(meter._frames), len(host.starts)))
        clock.now += 0.010                              # the wait for the screen
    host.present = present
    frames, late = live.run_live(host, seconds=0.1, meter=meter)
    assert seen[:3] == [(True, 1, 1), (True, 2, 2), (True, 3, 3)] and len(seen) == frames
    assert meter.status()["render_ms"] == pytest.approx(2.0, abs=0.1)        # not 12
    assert late == 0 and np.allclose(np.diff(host.starts), 1 / 60, atol=1e-3)     # the pace holds


def test_after_a_slow_frame_the_live_run_keeps_its_pace_rather_than_rushing(monkeypatch):
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    host = FakeHost(clock, lambda n: 0.1 if n == 10 else 0.002)        # frame 10 takes 6 frames' time
    frames, late = live.run_live(host, seconds=1.0)
    assert late == 1
    assert frames == 61 - 5                                             # the 5 frames it overran are skipped
    assert np.diff(host.starts).min() > 1 / 60 - 1e-3                   # never two frames in a rush


def test_a_live_run_that_cant_keep_up_still_lets_control_messages_in(monkeypatch):
    """Host.lock isn't fair: a frame thread that takes it straight back after each frame kept
    the page and OSC waiting many frames on a slow renderer. Between every two frames it sleeps,
    with the lock free, however late it is."""
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    host = FakeHost(clock, lambda n: 0.1)                               # 10 frames a second at most
    frames, late = live.run_live(host, seconds=1.0)
    assert frames >= 9 and late == frames - 1
    for before, after in zip(host.starts, host.starts[1:]):
        assert any(before < s < after for s in clock.sleeps)


def test_python_m_lumensynth_runs_the_patch_live(ctx, tmp_path):
    """The real headless run, end to end. How many frames a second it manages depends on the
    machine (a busy CI runner drops some), so its pacing is tested above, on a fake clock."""
    patch = {"format": 1, "wires": [], "instances": [{"id": "pattern1", "module": "pattern"}]}
    (tmp_path / "patch.json").write_text(json.dumps(patch), encoding="utf-8")
    env = {**os.environ, "LUMENSYNTH_CONFIG_DIR": str(tmp_path / "settings")}
    done = subprocess.run([sys.executable, "-m", "lumensynth", "--size", "64x48", "--patch", str(tmp_path / "patch.json"), "--headless",
                           "--seconds", "1"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    frames = int(re.search(r"ran (\d+) frames", done.stdout).group(1))
    assert 1 <= frames <= 61                        # it ran live, and never faster than 60 a second
    kept = json.loads((tmp_path / "settings" / "last_patch.json").read_text(encoding="utf-8"))
    assert [i["module"] for i in kept["instances"]] == ["pattern"]      # what reopens next time


# --- Full Screen (screens.py): its frame goes over Spout under its own name to its window

class FakeScreens:
    """Stands in for the Full Screen windows: records what the Outputs ask to show."""

    def __init__(self):
        self.shown, self.handover = [], Handover()

    def show(self, owner, display, scaling, sender):
        self.shown.append((owner, display, scaling, sender))

    def end_frame(self, owners):
        pass

    def statuses(self):
        return {"out1": {"display": "Projector", "showing": True, "error": None, "warning": None}}

    def display_list(self):
        return []

    def release(self):
        pass


def two_full_screens_and_one_off():
    patch = flat_into_output(0.2, module="fullscreen_out", display="Projector")
    patch["instances"] += [{"id": "out2", "module": "fullscreen_out", "params": {"display": "2"}},
                           {"id": "out3", "module": "fullscreen_out", "params": {"display": "3", "on": False}}]
    patch["wires"] += [{"from": ["flat1", "picture"], "to": [o, "picture"]} for o in ("out2", "out3")]
    return patch


def ons(host):
    return {i["id"]: i["params"]["on"] for i in host.patch()["instances"] if i["module"] == "fullscreen_out"}


def test_the_full_screen_toggle_switches_them_off_and_back_on(ctx):
    # Ctrl+Shift+D (Resolume's "disable outputs"), or /lumensynth/fullscreen/toggle from a controller
    with make_host(ctx, Senders()) as host:
        host.sends.screens = FakeScreens()
        host.load_patch(two_full_screens_and_one_off())
        assert host.apply_control_message("/lumensynth/fullscreen/toggle", [])
        assert ons(host) == {"out1": False, "out2": False, "out3": False}     # kept in the patch
        assert host.apply_control_message("/lumensynth/fullscreen/toggle", [])
        assert ons(host) == {"out1": True, "out2": True, "out3": False}       # the ones it switched off


def test_a_full_screen_window_key_and_the_startup_check_reach_the_host(ctx):
    with make_host(ctx, Senders()) as host:
        host.load_patch(two_full_screens_and_one_off())
        host.sends.screens.on_toggle()                         # Ctrl+Shift+D on a Full Screen window
        assert not any(ons(host).values())
        host.sends.screens.on_toggle()
        host.guard_full_screens()                              # the app starting with its window
        host.sends.screens._guard[1]("out2")                   # out2 was on the app's display
        assert ons(host) == {"out1": True, "out2": False, "out3": False}


def test_a_full_screen_switched_off_is_not_on_air(ctx):
    with make_host(ctx, Senders()) as host:
        host.sends.screens = FakeScreens()
        host.load_patch(flat_into_output(0.2, module="fullscreen_out", display="Projector"))
        host.run_frame()
        assert host.status()["tally"] == {"flat1": "on_air", "out1": "on_air"}
        assert host.status()["outputs"]["out1"]["sending"]
        for watching in ([], ["out1"]):                                 # nothing shows it, then a full preview does
            host.watch(watching)
            host.apply_control_message("/lumensynth/out1/on", [0])
            host.run_frame()
            status = host.status()
            assert status["on_air"] == []
            assert status["tally"]["out1"] == status["tally"]["flat1"] == ("previewed" if watching else "idle")
            assert not status["outputs"]["out1"].get("sending")
            host.apply_control_message("/lumensynth/out1/on", [1])      # and back at once
            host.run_frame()
            assert host.status()["tally"]["out1"] == "on_air" and host.status()["outputs"]["out1"]["sending"]


def test_a_full_screen_with_no_window_on_its_display_is_not_on_air(ctx):
    # 2026-12-26: a display dropped out, and the Full Screen said it was on air with nothing on the projector
    class Dark(FakeScreens):
        showing, error = False, "No display called 'Projector' is connected"

        def statuses(self):
            return {"out1": {"display": "Projector", "showing": self.showing, "error": self.error, "warning": None}}
    with make_host(ctx, Senders()) as host:
        host.sends.screens = Dark()
        host.load_patch(flat_into_output(0.2, module="fullscreen_out", display="Projector"))
        host.run_frame()
        assert host.status()["tally"] == {"flat1": "on_air", "out1": "previewed"}   # it still runs, ready for the display
        assert dict(host.controls())["/lumensynth/out1/tally"] == ["previewed"]     # and a controller's light says so
        host.sends.screens.showing = True                                           # the display is back
        assert host.status()["tally"]["out1"] == "on_air"


def test_a_full_screen_output_shares_its_frame_and_asks_for_its_window_while_on(ctx):
    senders, screens = Senders(), FakeScreens()
    with make_host(ctx, senders) as host:
        host.sends.screens = screens
        host.load_patch(flat_into_output(0.2, module="fullscreen_out", display="Projector", scaling="fill"))
        host.run_frame()
        assert screens.shown[-1] == ("out1", "Projector", "fill", "Magic LumenSynth Full Screen out1")
        sender = senders.live()["Magic LumenSynth Full Screen out1"]
        assert sender.system == "spout" and (sender.frames[-1] == [124, 124, 124, 255]).all()
        assert host.status()["outputs"]["out1"]["screen"]["display"] == "Projector"
        asked = len(screens.shown)
        host.apply_control_message("/lumensynth/out1/on", [0])          # its window comes down
        host.run_frame()
        host.run_frame()
        assert len(screens.shown) == asked


def test_a_full_screen_sends_each_frame_once_to_its_two_senders_in_turn(ctx):
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.sends.screens = FakeScreens()
        handover = host.sends.screens.handover
        host.load_patch(flat_into_output(0.2, module="fullscreen_out", display="Projector"))
        first, second = slots("Magic LumenSynth Full Screen out1")

        def frames():
            return [len(senders.live()[n].frames) if n in senders.live() else 0 for n in (first, second)]
        counts, held = [], []
        for _ in range(4):
            host.run_frame()
            counts.append(frames())
            held.append(dict(handover.held["out1"]))
            status = host.status()["outputs"]["out1"]
            assert status["sending"] and status["sender"] == first      # one name, whichever sender it was
        assert counts == [[1, 0], [1, 1], [2, 1], [2, 2]] and len(senders.opened) == 2
        assert held == [{first: 1}, {first: 1, second: 2}, {first: 3, second: 2}, {first: 3, second: 4}]
        handover.spare = False                                          # File > Settings > Rendering
        host.run_frame()
        host.run_frame()
        assert frames() == [4, 0] and handover.held["out1"] == {first: 6}


@pytest.mark.parametrize("broken", [0, 1])
def test_a_full_screen_whose_one_sender_fails_sends_every_frame_to_the_other(ctx, broken):
    senders, names = Senders(), slots("Magic LumenSynth Full Screen out1")

    def opens(system, name):
        if name == names[broken]:
            raise RuntimeError("no room for another sender")
        return senders(system, name)
    with make_host(ctx, opens) as host:
        host.sends.screens = FakeScreens()
        host.load_patch(flat_into_output(0.2, module="fullscreen_out", display="Projector"))
        works = names[1 - broken]
        for n in range(1, 5):
            host.run_frame()
            assert host.sends.screens.handover.held["out1"] == {works: n}
            assert len(senders.live()[works].frames) == n and host.status()["outputs"]["out1"]["sending"]


# --- A frame too big for what carries it (scoobiekw/MagicLumenSynth#970): Spout shares a Direct3D
# 11 texture, at most 16384 px a side; OMT's codec (libvmx) takes at most 7680 x 4320 px. NDI's
# documentation gives no limit, and none is made up here.

class Sized:
    """A texture's size alone, so nothing this big is made."""

    def __init__(self, w, h):
        self.size = (w, h)


class Taking:
    """A sender that notes the sizes it is given."""

    def __init__(self, taken):
        self.taken = taken

    def send(self, texture):
        self.taken.append(texture.size)

    def release(self):
        pass


def sending(taken):
    return Sends(lambda system, name: Taking(taken))


@pytest.mark.parametrize("system, w, h", [("spout", 16384, 16384), ("omt", 7680, 4320), ("ndi", 24576, 17280),
                                          ("syphon", 16384, 16384)])
def test_a_frame_its_system_carries_is_sent(system, w, h):
    taken = []
    sends = sending(taken)
    sends.send(system, "Out", Sized(w, h), "out1")
    assert taken == [(w, h)] and sends.status["out1"]["sending"] and sends.status["out1"]["error"] is None


@pytest.mark.parametrize("system, w, h, why", [
    ("spout", 16385, 1080, "Spout can't send 16385 × 1080: a Direct3D 11 texture"),
    ("spout", 1920, 16385, "Spout can't send 1920 × 16385: a Direct3D 11 texture"),
    ("omt", 7682, 1080, "OMT can't send 7682 × 1080: its codec takes at most 7680 × 4320 px"),
    ("omt", 1920, 4321, "OMT can't send 1920 × 4321: its codec takes at most 7680 × 4320 px"),
])
def test_a_frame_too_big_for_its_system_is_not_sent_and_the_output_says_why(system, w, h, why):
    taken = []
    sends = sending(taken)
    sends.send(system, "Out", Sized(w, h), "out1")
    assert not taken and not sends.status["out1"]["sending"]
    assert sends.status["out1"]["error"].startswith(why), sends.status["out1"]["error"]
    sends.send(system, "Out", Sized(64, 36), "out1")        # a size it carries again: sent, nothing said
    assert taken == [(64, 36)] and sends.status["out1"]["error"] is None


@pytest.mark.parametrize("module, canvas, why", [
    ("video_out", (16385, 4), "Spout can't send 16385 × 4"),
    ("omt_out", (7682, 4), "OMT can't send 7682 × 4"),
])
def test_an_output_on_a_canvas_too_wide_for_it_says_so_on_its_card(ctx, module, canvas, why):
    if ctx.info["GL_MAX_TEXTURE_SIZE"] < canvas[0]:
        pytest.skip(f"this card draws no {canvas[0]} px")
    senders = Senders()
    with make_host(ctx, senders) as host:
        host.load_patch({**flat_into_output(0.5, module=module), "canvas": list(canvas)})
        host.run_frame()
        said = host.status()["outputs"]["out1"]["error"]        # what the page puts on the card
    assert said and said.startswith(why), said
    assert not [f for sender in senders.opened for f in sender.frames]


def test_a_sender_is_let_go_when_the_frame_grows_past_what_it_carries():
    taken, released = [], []

    class Sender(Taking):
        def release(self):
            released.append(True)

    sends = Sends(lambda system, name: Sender(taken))
    sends.send("spout", "Out", Sized(64, 36), "out1")
    sends.send("spout", "Out", Sized(16385, 36), "out1")
    assert released and not sends.senders                   # no receiver left with a frozen picture
    sends.send("spout", "Out", Sized(64, 36), "out1")       # and back: opened again
    assert taken == [(64, 36), (64, 36)]
