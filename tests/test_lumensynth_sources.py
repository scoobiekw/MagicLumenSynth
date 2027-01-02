"""Source modules (Texture In, NDI In, Camera In) through the headless Host seam: what each shows
of the picture its source sends, placed on the canvas by `fit`, as a Picture (linear light,
premultiplied), and which receivers the host keeps open.

Receivers are stand-ins (the Host's `receivers`) that give pictures through the CPU, as NDI,
Syphon and cameras do, so these run where none of the libraries exists. Two tests receive for
real on this computer: Spout (Windows, SpoutGL) and NDI (cyndilib), each sending to itself; they
skip where the library is missing. The GL tests skip without an OpenGL 3.3 context."""
import copy
import os
import sys
import threading
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import receives  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402
from lumensynth.receives import Unavailable  # noqa: E402
from lumensynth.receives import pick  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def srgb(v):
    """What an 8-bit sRGB value is in linear light (worked from the sRGB curve)."""
    c = v / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


class Feed(CpuReceiver):
    """A stand-in source: gives its pictures one a frame, then none new (the last is held)."""

    def __init__(self, system, name, options, pictures, swizzle="RGBA"):
        super().__init__()
        self.system, self.name, self.options = system, name, options
        self.pictures, self.swizzle, self.closed = list(pictures), swizzle, False
        self.source = name

    def latest(self):
        return self.pictures.pop(0) if self.pictures else None

    def close(self):
        self.closed = True
        self.release()


class Receivers:
    """Stands in for the host's receivers: `pictures[(system, name)]` are what that source sends."""

    def __init__(self):
        self.opened, self.pictures, self.swizzle = [], {}, {}

    def __call__(self, system, name, options, receives):
        if system == "camera" and name == "unplugged":
            raise LookupError("no camera called 'unplugged'")
        if system == "nowhere":
            raise Unavailable("not here")
        feed = Feed(system, name, options, self.pictures.get((system, name), []), self.swizzle.get(system, "RGBA"))
        self.opened.append(feed)
        return feed

    def live(self):
        return [(f.system, f.name) for f in self.opened if not f.closed]


def grid():
    """A 4x4 picture whose pixel at row r, column c is (64 c, 64 r, 0, 255): where it lands says
    which of its pixels each canvas pixel shows. Top row first."""
    g = np.zeros((4, 4, 4), np.uint8)
    for r in range(4):
        for c in range(4):
            g[r, c] = (64 * c, 64 * r, 0, 255)
    return g


def which(pixel):
    """The (row, column) of grid() a canvas pixel shows, or None where it is transparent."""
    if pixel[3] == 0:
        return None
    return round(pixel[1] ** (1 / 2.2) * 255 / 64), round(pixel[0] ** (1 / 2.2) * 255 / 64)


def rig(module, **params):
    return {"format": 3, "instances": [{"id": "in1", "module": module, "params": params}], "wires": []}


def show(ctx, size, picture, module="ndi_in", system="ndi", name="any", platform=None, **params):
    receivers = Receivers()
    receivers.pictures[(system, name)] = [picture]
    with Host(size, ctx=ctx, receivers=receivers, platform=platform) as host:
        host.load_patch(rig(module, **params))
        host.watch(["in1"])
        host.run_frame()
        return host.read_output("in1"), host.status()["sources"]["in1"], receivers


def test_a_source_shows_its_picture_right_way_up_in_linear_light_premultiplied(ctx):
    picture = np.zeros((2, 4, 4), np.uint8)
    picture[0, 0] = (255, 0, 0, 255)           # top-left: red
    picture[1, 3] = (128, 128, 128, 128)       # bottom-right: half grey, half covering
    out, status, _ = show(ctx, (4, 2), picture)
    assert np.allclose(out[0, 0], (1, 0, 0, 1), atol=1e-3)
    half = srgb(128) * 128 / 255
    assert np.allclose(out[1, 3], (half, half, half, 128 / 255), atol=2e-3)
    assert status == {"system": "ndi", "source": "any", "receiving": True, "size": [4, 2], "error": None,
                      "rate": 1.0, "dropped": None, "via": None}       # one frame in the last second


def test_alpha_off_makes_it_opaque(ctx):
    picture = np.full((2, 2, 4), (255, 255, 255, 0), np.uint8)
    out, _, _ = show(ctx, (2, 2), picture, alpha=False)
    assert np.allclose(out, 1, atol=1e-3)


def test_fit_shows_all_of_it_with_bars(ctx):
    out, _, _ = show(ctx, (8, 4), grid(), fit="fit")     # square on 2:1: bars left and right
    assert [which(p) for p in out[0]] == [None, None, (0, 0), (0, 1), (0, 2), (0, 3), None, None]
    assert [which(out[r, 2]) for r in range(4)] == [(0, 0), (1, 0), (2, 0), (3, 0)]


def test_fill_crops_to_the_middle(ctx):
    out, _, _ = show(ctx, (4, 2), grid(), fit="fill")    # square on 2:1: the middle two rows
    assert [[which(p) for p in row] for row in out] == [[(1, c) for c in range(4)], [(2, c) for c in range(4)]]


def test_stretch_fills_the_canvas_with_all_of_it(ctx):
    out, _, _ = show(ctx, (4, 4), grid()[:, :2].repeat(2, axis=1), fit="stretch")   # 2 wide, 4 high
    assert [which(p) for p in out[1]] == [(1, 0), (1, 0), (1, 1), (1, 1)]


def test_native_shows_it_pixel_for_pixel_in_the_middle(ctx):
    out, _, _ = show(ctx, (8, 8), grid(), fit="native")
    assert which(out[2, 2]) == (0, 0) and which(out[5, 5]) == (3, 3)
    assert which(out[1, 1]) is None and which(out[6, 6]) is None


def test_a_camera_is_opaque_and_its_bgr_frames_read_right(ctx):
    receivers = Receivers()
    receivers.swizzle["camera"] = "BGR1"
    receivers.pictures[("camera", "any")] = [np.array([[[0, 0, 255]]], np.uint8)]     # BGR: red
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig("camera_in"))
        host.watch(["in1"])
        host.run_frame()
        assert np.allclose(host.read_output("in1"), (1, 0, 0, 1), atol=1e-3)


def test_before_a_frame_comes_it_shows_transparent_black_and_says_it_is_waiting(ctx):
    out, status, _ = show(ctx, (2, 2), None, name="any")         # the source sends nothing yet
    assert not out.any()
    assert status["receiving"] is False and status["error"].startswith("waiting for")


def test_a_source_that_stops_holds_its_last_frame(ctx):
    receivers = Receivers()
    receivers.pictures[("ndi", "any")] = [np.full((1, 1, 4), 255, np.uint8)]
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig("ndi_in"))
        host.watch(["in1"])
        for t in range(3):
            host.set_time(t)
            host.run_frame()
        assert np.allclose(host.read_output("in1"), 1, atol=1e-3)
        assert len(receivers.opened) == 1


def test_a_camera_not_plugged_in_says_so_and_shows_nothing(ctx):
    out, status, _ = show(ctx, (2, 2), None, module="camera_in", system="camera", name="unplugged",
                          device="unplugged")
    assert not out.any() and status["error"] == "no camera called 'unplugged'"


def test_texture_in_receives_over_spout_on_windows_and_syphon_on_macos(ctx):
    _, status, receivers = show(ctx, (2, 2), grid(), module="texture_in", system="spout", platform="win32")
    assert status["system"] == "spout" and receivers.opened[0].system == "spout"
    _, status, receivers = show(ctx, (2, 2), grid(), module="texture_in", system="syphon", platform="darwin")
    assert status["system"] == "syphon"


def test_two_modules_on_one_source_share_its_receiver_and_a_new_choice_opens_another(ctx):
    receivers = Receivers()
    patch = rig("ndi_in", source="Camera")
    patch["instances"].append({"id": "in2", "module": "ndi_in", "params": {"source": "Camera"}})
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(patch)
        host.watch(["in1", "in2"])
        host.run_frame()
        assert receivers.live() == [("ndi", "Camera")]
        host.apply_control_message("/lumensynth/in2/bandwidth", ["lowest"])
        host.set_time(1)
        host.run_frame()
        assert [f.options for f in receivers.opened if not f.closed] == [{"bandwidth": "highest"}, {"bandwidth": "lowest"}]
        host.apply_control_message("/lumensynth/in1/source", ["Stage"])
        host.apply_control_message("/lumensynth/in2/source", ["Stage"])
        host.set_time(2)
        host.run_frame()
        assert receivers.live() == [("ndi", "Stage"), ("ndi", "Stage")]      # Camera's are closed


def test_an_idle_source_keeps_its_receiver_open_and_one_taken_out_closes_it(ctx):
    receivers = Receivers()
    patch = rig("ndi_in")
    patch["instances"].append({"id": "in2", "module": "ndi_in", "params": {"source": "Stage"}})
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(patch)
        host.watch(["in1"])
        host.run_frame()
        host.set_time(1)
        host.run_frame()
        assert "in1" in host.status()["ran"] and "in2" not in host.status()["ran"]      # in2 is idle
        assert sorted(receivers.live()) == [("ndi", "Stage"), ("ndi", "any")]
        assert host.status()["sources"]["in2"]["source"] == "Stage"
        host.load_patch(rig("ndi_in", source="Stage"))
        host.set_time(2)
        host.run_frame()
        assert receivers.live() == [("ndi", "Stage")]


def test_a_source_whose_textures_cant_be_released_keeps_no_other_from_closing(ctx, monkeypatch):
    receivers = Receivers()
    patch = rig("ndi_in")
    patch["instances"].append({"id": "in2", "module": "ndi_in", "params": {"source": "Stage"}})
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(patch)
        host.watch(["in1", "in2"])
        host.run_frame()
        assert len(receivers.live()) == 2

        def fails():
            raise RuntimeError("the card said no")
        monkeypatch.setattr(next(iter(host.receives.receivers.values())), "release", fails)
    assert receivers.live() == [] and not host.receives.receivers


@pytest.mark.parametrize("module, system, name", [("ndi_in", "ndi", "Stage"), ("omt_in", "omt", "Stage"),
                                                  ("camera_in", "camera", "Cam"), ("texture_in", "spout", "Stage")])
def test_keep_open_off_closes_an_idle_sources_receiver_and_showing_it_opens_it_again(ctx, module, system, name):
    receivers = Receivers()
    receivers.pictures[(system, name)] = [grid()]
    patch = rig("ndi_in", source="Other")
    source = "device" if module == "camera_in" else "source"
    patch["instances"].append({"id": "in2", "module": module, "params": {source: name, "keep_open": False}})
    with Host((4, 4), ctx=ctx, receivers=receivers, platform="win32") as host:
        host.load_patch(patch)
        host.watch(["in2"])
        host.run_frame()
        assert (system, name) in receivers.live()
        shown = host.read_output("in2")
        host.watch(["in1"])                                 # in2 is idle now
        host.set_time(1)
        host.run_frame()
        assert "in2" not in host.status()["ran"]
        assert receivers.live() == [("ndi", "Other")]       # its receiver closed; in1's, kept open, didn't
        assert host.status()["sources"]["in2"]["resting"] is True
        assert host.status()["sources"]["in2"]["error"] is None
        receivers.pictures[(system, name)] = [grid()]
        host.watch(["in2"])                                 # previewed again: it opens again
        host.set_time(2)
        host.run_frame()
        assert (system, name) in receivers.live()
        assert "resting" not in host.status()["sources"]["in2"]
        assert np.array_equal(host.read_output("in2"), shown)


def test_keep_open_off_leaves_open_a_receiver_another_module_is_on_air_with_and_says_so(ctx):
    receivers = Receivers()
    receivers.pictures[("ndi", "Stage")] = [grid()] * 8
    patch = rig("ndi_in", source="Stage")
    patch["instances"].append({"id": "in2", "module": "ndi_in", "params": {"source": "Stage", "keep_open": False}})
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(patch)
        host.watch(["in1", "in2"])
        host.run_frame()
        opened = host.service("in2", "ndi").opened
        assert opened > 0
        host.watch(["in1"])                                 # in2 idle: the receiver is in1's too
        for t in range(1, 3):
            host.set_time(t)
            host.run_frame()
        assert receivers.live() == [("ndi", "Stage")] and len(receivers.opened) == 1
        assert host.status()["sources"]["in2"]["source"] == "Stage"
        assert "resting" not in host.status()["sources"]["in2"]
        host.watch(["in1", "in2"])                          # back: the same receiver, not a new opening
        host.set_time(3)
        host.run_frame()
        assert host.service("in2", "ndi").opened == opened


def test_keep_open_off_keeps_a_preview_open_between_the_frames_it_runs_on(ctx):
    receivers = Receivers()
    receivers.pictures[("ndi", "Stage")] = [grid()] * 8
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig("ndi_in", source="Stage", keep_open=False))
        host.quality = "low"                                # previews run every other frame
        host.watch(["in1"])
        for t in range(4):
            host.set_time(t)
            host.run_frame()
            assert receivers.live() == [("ndi", "Stage")] and len(receivers.opened) == 1
        assert "resting" not in host.status()["sources"]["in1"]


def test_a_scan_through_a_resting_camera_says_keep_open_is_off(ctx):
    receivers = Receivers()
    patch = rig("ndi_in", source="Other")
    patch["instances"].append({"id": "cam", "module": "camera_in", "params": {"device": "Cam", "keep_open": False}})
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(patch)
        host.watch(["in1"])
        host.run_frame()
        with pytest.raises(ValueError, match="Keep Open"):
            host.receives.add_tap("cam", object())


def test_a_thumbnail_of_a_source_resting_with_keep_open_off_opens_no_receiver(ctx):
    receivers = Receivers()
    patch = rig("ndi_in", source="Other")
    patch["instances"].append({"id": "in2", "module": "ndi_in", "params": {"source": "Stage", "keep_open": False}})
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(patch)
        host.watch(["in1"])
        host.run_frame()
        host.refresh(["in2"])                               # an inspection: it runs once, off air
        assert "in2" not in host.status()["ran"]
        assert ("ndi", "Stage") not in [(f.system, f.name) for f in receivers.opened]
        assert host.status()["sources"]["in2"]["resting"] is True


def test_a_system_that_isnt_here_says_why(ctx):
    receivers = Receivers()
    with Host((2, 2), ctx=ctx, receivers=receivers, platform="win32") as host:
        host.receives.texture_system = "nowhere"
        host.load_patch(rig("texture_in"))
        host.watch(["in1"])
        host.run_frame()
        assert host.status()["sources"]["in1"]["error"] == "not here"
        assert not host.read_output("in1").any()


def test_a_source_name_picks_exactly_then_by_part_ignoring_case():
    names = ["STAGE-PC (Camera)", "STAGE-PC (Camera 2)", "FOH (Slides)"]
    assert pick(names, "any") == "STAGE-PC (Camera)"
    assert pick(names, "STAGE-PC (Camera 2)") == "STAGE-PC (Camera 2)"
    assert pick(names, "stage-pc (camera 2)") == "STAGE-PC (Camera 2)"
    assert pick(names, "slides") == "FOH (Slides)"
    assert pick(names, "Projector") is None
    assert pick([], "any") is None


# ---- receiving for real, on this computer

def test_spout_receives_a_sender_on_this_computer(ctx):
    SpoutGL = pytest.importorskip("SpoutGL")
    w, h = 8, 4
    picture = np.zeros((h, w, 4), np.uint8)
    picture[..., 3] = 255
    picture[0, 0] = (255, 0, 0, 255)                     # top-left: red
    texture = ctx.texture((w, h), 4, picture[::-1].tobytes())  # GL's rows, bottom up
    sender = SpoutGL.SpoutSender()
    sender.setSenderName("LumenSynth test sender")
    try:
        with Host((w, h), ctx=ctx, platform="win32") as host:
            host.load_patch(rig("texture_in", source="LumenSynth test sender"))
            host.watch(["in1"])
            assert "LumenSynth test sender" not in host.receives.sources("spout")
            for t in range(5):
                sender.sendTexture(texture.glo, 0x0DE1, w, h, True, 0)
                host.set_time(t)
                host.run_frame()
            out = host.read_output("in1")
            assert host.status()["sources"]["in1"]["size"] == [w, h]
            host.receives._lists.clear()
            assert "LumenSynth test sender" in host.receives.sources("spout")       # kept from before it came
    finally:
        sender.releaseSender()
        texture.release()
    assert np.allclose(out[0, 0], (1, 0, 0, 1), atol=1e-2)
    assert np.allclose(out[h - 1, w - 1], (0, 0, 0, 1), atol=1e-2)


def test_texture_in_holds_between_a_spout_senders_frames(ctx):
    SpoutGL = pytest.importorskip("SpoutGL")
    w, h = 8, 4
    texture = ctx.texture((w, h), 4, np.full((h, w, 4), 255, np.uint8).tobytes())
    sender = SpoutGL.SpoutSender()
    sender.setSenderName("LumenSynth hold test sender")
    held = []
    try:
        with Host((w, h), ctx=ctx, platform="win32") as host:
            host.load_patch(rig("texture_in", source="LumenSynth hold test sender"))
            host.watch(["in1"])
            for t in range(9):
                if t % 3 == 0:                              # a new frame every third
                    texture.write(np.full((h, w, 4), (40 * t, 0, 0, 255), np.uint8).tobytes())
                    sender.sendTexture(texture.glo, 0x0DE1, w, h, True, 0)
                host.set_time(t)
                host.run_frame()
                held.append("in1" in host.graph.held)
            out = host.read_output("in1")
    finally:
        sender.releaseSender()
        texture.release()
    assert held[3:] == [False, True, True] * 2
    assert np.allclose(out[0, 0], (srgb(240), 0, 0, 1), atol=1e-2)      # the last frame sent


def test_ndi_receives_a_source_on_this_computer(ctx):
    pytest.importorskip("cyndilib")
    from fractions import Fraction

    from cyndilib.sender import Sender
    from cyndilib.video_frame import VideoSendFrame
    from cyndilib.wrapper.ndi_structs import FourCC
    w, h = 64, 32
    picture = np.zeros((h, w, 4), np.uint8)
    picture[..., 3] = 255
    picture[:8, :8] = (255, 0, 0, 255)                   # top-left: red (NDI's compression blurs edges)
    frame = VideoSendFrame()
    frame.set_resolution(w, h)
    frame.set_frame_rate(Fraction(30))
    frame.set_fourcc(FourCC.RGBA)
    sender = Sender("LumenSynth test source")
    sender.set_video_frame(frame)
    sender.open()
    try:
        with Host((w, h), ctx=ctx) as host:
            host.load_patch(rig("ndi_in", source="LumenSynth test source"))
            host.watch(["in1"])
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline and not host.status()["sources"]["in1"]["receiving"]:
                sender.write_video_async(picture.ravel())
                time.sleep(1 / 30)
                host.set_time(time.monotonic())
                host.run_frame()
            status, out = host.status()["sources"]["in1"], host.read_output("in1")
    finally:
        sender.close()
    if not status["receiving"]:
        pytest.skip(f"no NDI source found on this computer's network: {status['error']}")
    assert status["source"].endswith("(LumenSynth test source)") and status["size"] == [w, h]
    assert np.allclose(out[2, 2], (1, 0, 0, 1), atol=0.05)
    assert np.allclose(out[h - 3, w - 3], (0, 0, 0, 1), atol=0.05)


def test_ndi_goes_on_with_transparency_and_a_source_that_comes_back_at_another_size(ctx):
    """Each frame is read from the SDK's own memory, let go of before the next is asked for; two NDI In
    on one source share it."""
    pytest.importorskip("cyndilib")
    from fractions import Fraction

    from cyndilib.sender import Sender
    from cyndilib.video_frame import VideoSendFrame
    from cyndilib.wrapper.ndi_structs import FourCC

    def sending(size, colour, host, done, seconds=15):
        """Send flat `colour` at `size` until done(), a frame of the host's for each sent."""
        frame, sender = VideoSendFrame(), Sender("LumenSynth test returns")
        frame.set_resolution(*size)
        frame.set_frame_rate(Fraction(30))
        frame.set_fourcc(FourCC.RGBA)
        sender.set_video_frame(frame)
        sender.open()
        try:
            deadline = time.monotonic() + seconds
            while not done() and time.monotonic() < deadline:
                sender.write_video_async(np.tile(np.uint8(colour), size[0] * size[1]))
                run_for(host, 1 / 30)
        finally:
            sender.close()

    patch = rig("ndi_in", source="LumenSynth test returns", fit="stretch")
    patch["instances"].append({**patch["instances"][0], "id": "in2"})
    with Host((16, 8), ctx=ctx) as host:
        host.load_patch(patch)
        host.watch(["in1", "in2"])

        def status():
            return host.status()["sources"]["in1"]

        def shows(size, coverage):
            return lambda: (status()["size"] == list(size) and status()["error"] is None
                            and all(abs(host.read_output(i)[4, 8, 3] - coverage) < 0.02 for i in ("in1", "in2")))
        sending((64, 32), (200, 100, 50, 128), host, shows((64, 32), 128 / 255))
        if not status()["size"]:
            pytest.skip(f"no NDI source found on this computer's network: {status()['error']}")
        assert shows((64, 32), 128 / 255)() and len(host.receives.receivers) == 1
        run_for(host, 0.3)                                      # gone: its last picture is held
        assert shows((64, 32), 128 / 255)()
        sending((128, 48), (200, 100, 50, 255), host, shows((128, 48), 1))
        assert shows((128, 48), 1)()


class FakeCamera:
    """A DirectShow camera as OpenCV sees it: a format it doesn't send leaves the one it had.
    With `resets`, setting its size or frame rate puts it back on the format it starts with, as
    a USB HDMI capture dongle (32e4:3415) does."""

    def __init__(self, sends, starts="YUY2", resets=False):
        self.sends, self.starts, self.fourcc, self.resets = set(sends), starts, starts, resets
        self.size, self.fps = [640, 480], None

    def set(self, prop, value):
        import cv2
        if prop == cv2.CAP_PROP_FOURCC:
            asked = int(value).to_bytes(4, "little").decode("latin-1")
            if asked in self.sends:
                self.fourcc = asked
            return True
        if prop == cv2.CAP_PROP_FRAME_WIDTH:
            self.size[0] = int(value)
        elif prop == cv2.CAP_PROP_FRAME_HEIGHT:
            self.size[1] = int(value)
        elif prop == cv2.CAP_PROP_FPS:
            self.fps = int(value)
        if self.resets:
            self.fourcc = self.starts
        return True

    def get(self, prop):
        import cv2
        assert prop == cv2.CAP_PROP_FOURCC
        return float(int.from_bytes(self.fourcc.encode("latin-1"), "little"))


def test_a_camera_that_only_sends_uyvy_is_asked_for_it_not_black_yuy2():
    pytest.importorskip("cv2")
    ndi_webcam = FakeCamera(sends={"UYVY"})
    receives.choose_format(ndi_webcam, "auto", platform="win32")
    assert ndi_webcam.fourcc == "UYVY"
    hd = FakeCamera(sends={"UYVY"})
    receives.choose_format(hd, "1080p", platform="win32")       # MJPG first, which it hasn't
    assert hd.fourcc == "UYVY"


@pytest.mark.parametrize("size, fps", [("720p", "auto"), ("1080p", "60"), ("2160p", "60"), ("2160p", "auto")])
def test_a_camera_that_resets_its_format_with_its_size_keeps_mjpg_at_hd(size, fps):
    pytest.importorskip("cv2")
    dongle = FakeCamera(sends={"YUY2", "MJPG"}, resets=True)
    receives.choose_format(dongle, size, fps, platform="win32")
    assert dongle.fourcc == "MJPG"
    assert tuple(dongle.size) == receives.RESOLUTIONS[size]
    assert dongle.fps == (None if fps == "auto" else int(fps))


def test_a_usb_webcam_keeps_mjpg_for_hd_and_its_own_format_otherwise():
    pytest.importorskip("cv2")
    webcam = FakeCamera(sends={"YUY2", "MJPG"})
    receives.choose_format(webcam, "1080p", platform="win32")
    assert webcam.fourcc == "MJPG"
    webcam = FakeCamera(sends={"YUY2", "MJPG"})
    receives.choose_format(webcam, "auto", platform="win32")
    assert webcam.fourcc == "YUY2"
    mac = FakeCamera(sends={"UYVY", "YUY2"})
    receives.choose_format(mac, "auto", platform="darwin")      # AVFoundation picks for itself
    assert mac.fourcc == "YUY2"


@pytest.mark.parametrize("size", ["auto", "1080p", "2160p"])
def test_uncompressed_asks_for_uyvy_then_yuy2_and_never_mjpg(size):
    pytest.importorskip("cv2")
    converter = FakeCamera(sends={"YUY2", "UYVY", "MJPG"}, starts="MJPG")
    receives.choose_format(converter, size, "auto", platform="win32", format="uncompressed")
    assert converter.fourcc == "UYVY"
    yuy2_only = FakeCamera(sends={"YUY2", "MJPG"}, starts="MJPG")
    receives.choose_format(yuy2_only, size, "auto", platform="win32", format="uncompressed")
    assert yuy2_only.fourcc == "YUY2"
    linux = FakeCamera(sends={"YUY2", "UYVY", "MJPG"}, starts="MJPG")
    receives.choose_format(linux, size, "auto", platform="linux", format="uncompressed")
    assert linux.fourcc == "YUY2"
    mac = FakeCamera(sends={"YUY2", "UYVY", "MJPG"}, starts="MJPG")
    receives.choose_format(mac, size, "auto", platform="darwin", format="uncompressed")
    assert mac.fourcc == "MJPG"                                 # AVFoundation picks for itself


def test_uncompressed_refused_keeps_what_the_camera_had_and_says_so():
    pytest.importorskip("cv2")
    mjpg_only = FakeCamera(sends={"MJPG"}, starts="MJPG")
    receives.choose_format(mjpg_only, "1080p", "auto", platform="win32", format="uncompressed")
    assert mjpg_only.fourcc == "MJPG"
    assert receives.describe_format("MJPG", "uncompressed") == "OpenCV, MJPG (asked for uncompressed: the camera refused)"
    assert receives.describe_format("UYVY", "uncompressed") == "OpenCV, UYVY"
    assert receives.describe_format("YUY2", "auto") == "OpenCV, YUY2"
    assert receives.describe_format("YUY2", "mjpg") == "OpenCV, YUY2 (asked for mjpg: the camera refused)"


def test_mjpg_asks_for_it_at_any_size():
    pytest.importorskip("cv2")
    webcam = FakeCamera(sends={"YUY2", "MJPG"})
    receives.choose_format(webcam, "auto", platform="win32", format="mjpg")
    assert webcam.fourcc == "MJPG"
    webcam = FakeCamera(sends={"YUY2", "MJPG"})
    receives.choose_format(webcam, "auto", platform="win32")               # auto, as before
    assert webcam.fourcc == "YUY2"


def test_camera_in_passes_its_format_to_the_receiver():
    from lumensynth.services import CameraService
    assert "format" in CameraService.options


# ---- opening off the frame thread (MagicLumenSynth#168)

class Blocked:
    """Opens Feed receivers whose open blocks until `gate` is set (never, if it isn't): a camera
    whose driver hangs, as NDI Webcam Video at 2160p does. `opened` gets each once it has."""

    def __init__(self, picture=None):
        self.gate, self.picture, self.started, self.opened = threading.Event(), picture, [], []

    def __call__(self, system, name, options, receives):
        self.started.append(options)
        self.gate.wait()
        feed = Feed(system, name, options, [] if self.picture is None else [self.picture])
        self.opened.append(feed)
        return feed


def run_for(host, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        host.set_time(time.monotonic())
        host.run_frame()
        time.sleep(0.01)


def test_a_source_that_hangs_opening_stops_nothing_and_says_it_is_opening(ctx):
    receivers = Blocked(np.full((1, 1, 4), 255, np.uint8))
    with Host((2, 2), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig("camera_in", device="NDI Webcam Video 1", size="2160p"))
        host.watch(["in1"])
        start = time.monotonic()
        for t in range(10):
            host.set_time(t)
            host.run_frame()
        assert time.monotonic() - start < 2         # ten frames, not stuck on the open
        status = host.status()["sources"]["in1"]
        assert status["error"].startswith("opening Camera 'NDI Webcam Video 1'") and not status["receiving"]
        assert host.receives.last_frames["in1"] is None and not host.read_output("in1").any()
        assert len(receivers.started) == 1          # one open, not one a frame
        receivers.gate.set()                        # it opens at last: its picture shows
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not host.status()["sources"]["in1"]["receiving"]:
            run_for(host, 0.02)
        assert host.status()["sources"]["in1"]["receiving"]
        assert np.allclose(host.read_output("in1"), 1, atol=1e-3)


def test_a_hung_open_doesnt_hold_up_a_reopen_removing_it_or_quitting(ctx):
    receivers = Blocked()
    host = Host((2, 2), ctx=ctx, receivers=receivers)
    try:
        host.load_patch(rig("camera_in", size="2160p"))
        host.watch(["in1"])
        run_for(host, 0.1)
        start = time.monotonic()
        host.apply_control_message("/lumensynth/in1/size", ["1080p"])     # reopen with new options
        run_for(host, 0.1)
        assert [o["size"] for o in receivers.started] == ["2160p", "1080p"]
        assert len(host.receives.opening) == 1                  # the 2160p one is let go
        host.apply_control_message("/lumensynth/in1/size", ["2160p"])     # and wanted again: not reopened
        run_for(host, 0.1)
        assert [o["size"] for o in receivers.started] == ["2160p", "1080p"]
        host.load_patch(rig("ndi_in"))                          # Camera In taken out
        run_for(host, 0.1)
        assert not any(k[0] == "camera" for k in host.receives.opening)
        assert time.monotonic() - start < 2
    finally:
        start = time.monotonic()
        host.release()                                          # quitting doesn't wait on them
        assert time.monotonic() - start < 2
    receivers.gate.set()                                        # they open, long after: each is closed
    deadline = time.monotonic() + 5
    done = lambda: len(receivers.opened) == len(receivers.started) and all(f.closed for f in receivers.opened)  # noqa: E731
    while time.monotonic() < deadline and not done():
        time.sleep(0.01)
    assert len(receivers.started) == 3 and done()               # two cameras and the NDI In


def test_a_camera_that_hangs_opening_says_so_also_picked_again_and_the_log_says_how_it_went(monkeypatch, caplog):
    """Picked again, a camera whose driver hangs isn't opened a second time beside the first (#891): it
    says it isn't answering and what to do, not "opening" for ever; what cameras did is in the log."""
    monkeypatch.setattr(receives, "HUNG_AFTER", 0.2)
    monkeypatch.setattr(receives, "RETRY_AFTER", 0.0)
    answers, asked = threading.Event(), []

    def opens(system, name, options, _):
        asked.append(name)
        if name == "HDMI USB Camera":
            answers.wait(10)
        elif name == "Gone":
            raise LookupError("no camera called 'Gone'")
        camera = CpuReceiver()
        camera.source, camera.latest = name, lambda: None
        return camera

    r = receives.Receives(open_receiver=opens, list_sources=lambda *a: [])

    def picked(name):
        r.keep("camera", name, "cam")
        r.end_frame({"cam"})
        return r.status["cam"]["error"]

    with caplog.at_level("INFO", logger="lumensynth.receives"):
        try:
            assert picked("HDMI USB Camera").startswith("opening")
            time.sleep(0.25)
            assert "isn't answering: unplug it" in picked("HDMI USB Camera")
            for _ in range(3):
                assert picked("Gone") == "no camera called 'Gone'"
            assert "isn't answering: unplug it" in picked("HDMI USB Camera")
            assert asked.count("HDMI USB Camera") == 1
        finally:
            answers.set()
        assert wait_until(lambda: picked("HDMI USB Camera") != "" and r.status["cam"]["source"] == "HDMI USB Camera")
    said = [m.getMessage() for m in caplog.records]
    assert sum("hasn't answered" in m for m in said) == 1 and said.count("no camera called 'Gone'") == 1
    assert any(m.startswith("Camera 'HDMI USB Camera' opened in") for m in said)
    r.release()


def test_an_open_that_fails_off_the_frame_thread_is_tried_again_after_a_while(ctx):
    calls = []

    def failing(system, name, options, receives_):
        calls.append(time.monotonic())
        time.sleep(0.1)
        raise RuntimeError("in use")

    with Host((2, 2), ctx=ctx, receivers=failing) as host:
        host.load_patch(rig("camera_in", device="HDMI"))
        host.watch(["in1"])
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and "couldn't" not in (host.status()["sources"]["in1"]["error"] or ""):
            run_for(host, 0.02)
        assert host.status()["sources"]["in1"]["error"] == "couldn't open Camera 'HDMI': in use"
        run_for(host, 0.3)
        assert len(calls) == 1                                  # not again before RETRY_AFTER


def test_no_frame_waits_for_a_camera_that_isnt_there_however_often_it_is_tried(monkeypatch):
    """A patch that names a camera which isn't connected: listing the cameras took 20 ms, and every
    RETRY_AFTER one frame waited for it. Here a try ends only once its frame has, so a frame that waited for
    one would show; and no frame starts a thread, which waits until that runs (15.6 ms on a busy computer).
    No clock: on a busy computer that counts the waits for a turn of its own too."""
    begin, starters = threading.Thread.start, []
    monkeypatch.setattr(threading.Thread, "start", lambda self: (starters.append(threading.get_ident()), begin(self))[1])
    monkeypatch.setattr(receives.Receives, "grace", 0.0)        # as in a show
    monkeypatch.setattr(receives, "RETRY_AFTER", 0.0)
    tried, waited_for, frame_over, frame_thread = [], [], threading.Event(), threading.get_ident()

    def missing(system, name, options, receives_):
        tried.append(threading.get_ident())
        if not frame_over.wait(5):
            waited_for.append(len(tried))
        raise LookupError("no camera called 'Gone'")

    r = receives.Receives(open_receiver=missing, list_sources=lambda *a: [])
    starters.clear()                    # the one that starts the others (thread_start) may begin here, before any frame
    said = []
    try:
        deadline = time.monotonic() + 20
        while len(tried) < 12 and time.monotonic() < deadline:
            frame_over.clear()
            r.keep("camera", "Gone", "cam")
            r.end_frame({"cam"})
            said.append(r.status["cam"]["error"])
            frame_over.set()
            time.sleep(0.002)
    finally:
        r.release()
    assert len(tried) >= 12 and frame_thread not in tried
    assert waited_for == [] and frame_thread not in starters
    first = said.index("no camera called 'Gone'")
    assert set(said[:first]) == {"opening Camera 'Gone'…"}              # the first try says so,
    assert set(said[first:]) == {"no camera called 'Gone'"}             # and the others don't flicker


def test_a_camera_that_comes_back_slowly_says_it_is_opening(monkeypatch):
    monkeypatch.setattr(receives, "RETRY_AFTER", 0.0)
    monkeypatch.setattr(receives, "RETRY_SHOWN", 0.05)
    answers, there = threading.Event(), []

    def opens(system, name, options, receives_):
        if not there:
            there.append(True)
            raise LookupError("no camera called 'HDMI'")
        answers.wait(10)
        return Feed(system, name, options, [])

    r = receives.Receives(open_receiver=opens, list_sources=lambda *a: [])

    def says():
        r.keep("camera", "HDMI", "cam")
        r.end_frame({"cam"})
        return r.status["cam"]["error"]
    try:
        assert wait_until(lambda: says() == "no camera called 'HDMI'")
        assert wait_until(lambda: says() == "opening Camera 'HDMI'…")       # plugged in again, and slow to open
        answers.set()
        assert wait_until(lambda: says() is None and r.status["cam"]["source"] == "HDMI")
    finally:
        answers.set()
        r.release()


def test_out_waits_for_a_source_that_opens_at_once_and_a_show_does_not(ctx, monkeypatch):
    monkeypatch.undo()                                          # the app's own grace, not the tests'
    gate = threading.Event()

    def opens(system, name, options, receives_):
        gate.wait(0.02)
        return Feed(system, name, options, [np.full((1, 1, 4), 255, np.uint8)])

    def first_frame(grace):
        with Host((2, 2), ctx=ctx, receivers=opens) as host:
            if grace is not None:
                host.receives.grace = grace
            host.load_patch(rig("ndi_in"))
            host.watch(["in1"])
            host.run_frame()
            return host.status()["sources"]["in1"]["receiving"]
    assert receives.Receives.grace == 0 and not first_frame(None)
    assert first_frame(1.0)


def test_listing_spout_senders_keeps_the_receiver_it_asks_with(monkeypatch):
    """Making one holds the interpreter for 9 ms, and the page asks every LIST_EVERY."""
    import types
    made = []

    class SpoutReceiver:
        def __init__(self):
            made.append(self)

        def getSenderList(self):
            return ["Stage"]
    monkeypatch.setitem(sys.modules, "SpoutGL", types.SimpleNamespace(SpoutReceiver=SpoutReceiver))
    monkeypatch.setattr(receives, "LIST_EVERY", -1.0)           # asked again each time
    r = receives.Receives()
    assert [r.sources("spout") for _ in range(3)] == [["Stage"]] * 3 and len(made) == 1
    r.release()


def test_any_picks_a_real_camera_before_a_virtual_one():
    names = ["NDI Webcam Video 1", "NDI Webcam Video 2", "OBS Virtual Camera", "HDMI USB Camera ", "USB Camera"]
    real = receives.virtual_camera
    assert [n for n in names if not real(n)] == ["HDMI USB Camera ", "USB Camera"]
    assert pick(names, "any", real) == "HDMI USB Camera "
    assert pick(names, "camera", real) == "HDMI USB Camera "           # several contain it: real first
    assert pick(names, "NDI Webcam Video 1", real) == "NDI Webcam Video 1"     # named exactly: picked
    assert pick(names, "obs virtual camera", real) == "OBS Virtual Camera"
    assert pick(names, "webcam", real) == "NDI Webcam Video 1"         # only virtual ones match
    assert pick(names[:3], "any", real) == "NDI Webcam Video 1"        # only virtual ones there
    assert pick(names, "any") == "NDI Webcam Video 1"                  # other systems: the first


def test_camera_in_opens_the_real_camera_for_any(monkeypatch):
    pytest.importorskip("cv2")
    names = ["NDI Webcam Video 1", "OBS Virtual Camera", "HDMI USB Camera "]
    monkeypatch.setattr(receives, "camera_names", lambda: names)
    asked = []

    class Capture:
        def __init__(self, index, api):
            asked.append(index)

        def isOpened(self):
            return False

    import cv2
    monkeypatch.setattr(cv2, "VideoCapture", Capture)
    with pytest.raises(RuntimeError, match="HDMI USB Camera"):
        receives.CameraReceiver("any")
    assert asked == [2]                                 # OpenCV's index of the real one


class OneAtATime:
    """A capture whose driver has no lock, as OpenCV's DirectShow: notes any two opened, set up or
    released at once."""
    busy, overlaps, calls = 0, 0, 0
    counting = threading.Lock()

    def _work(self):
        cls = OneAtATime
        with cls.counting:
            cls.busy += 1
            cls.calls += 1
            cls.overlaps += cls.busy > 1
        time.sleep(0.01)
        with cls.counting:
            cls.busy -= 1

    def __init__(self, index, api):
        self._work()

    def isOpened(self):
        return True

    def set(self, prop, value):
        self._work()

    def get(self, prop):
        return 0

    def read(self):
        time.sleep(0.001)
        return True, np.zeros((1, 1, 3), np.uint8)

    def release(self):
        self._work()


@pytest.fixture
def driver(monkeypatch):
    cv2 = pytest.importorskip("cv2")
    monkeypatch.setattr(receives, "camera_names", lambda: ["USB Camera", "Capture card", "Webcam"])
    monkeypatch.setattr(cv2, "VideoCapture", OneAtATime)
    OneAtATime.busy = OneAtATime.overlaps = OneAtATime.calls = 0
    return OneAtATime


def test_cameras_are_opened_and_released_one_at_a_time(driver):
    """#891: two opened at once can crash OpenCV's DirectShow."""
    def play(name):
        for _ in range(3):
            receives.CameraReceiver(name, size="1080p").close()
    threads = [threading.Thread(target=play, args=(name,)) for name in receives.camera_names()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert driver.calls >= 9 * 3 and driver.overlaps == 0


def test_a_camera_that_cannot_have_its_turn_is_refused_not_opened(driver, monkeypatch):
    """Another camera's driver hung while opening: this one says so, and is tried again later."""
    monkeypatch.setattr(receives.CameraReceiver, "OPEN_WAIT", 0.05)
    with receives.CAPTURES:
        with pytest.raises(RuntimeError, match="still opening"):
            receives.CameraReceiver("any")
    assert driver.calls == 0
    receives.CameraReceiver("any").close()              # its turn has come


def test_a_camera_is_opened_once_whatever_the_second_asks_for(driver):
    """The maintainer's rule (#891): one Camera In a camera, a Matrix for the rest."""
    first = receives.CameraReceiver("any", size="720p")
    calls = driver.calls
    for name in ("any", "USB Camera", "usb"):
        with pytest.raises(LookupError, match="already used by another Camera In.*Matrix"):
            receives.CameraReceiver(name, size="1080p")
    assert driver.calls == calls                        # refused before the driver is asked
    other = receives.CameraReceiver("Webcam")           # another camera opens beside it
    first.close()
    receives.CameraReceiver("any", size="1080p").close()        # free again
    other.close()


def test_a_camera_whose_release_fails_can_be_opened_again(driver, monkeypatch):
    """OpenCV's DirectShow has thrown from release() on the show PC (#891)."""
    release = driver.release

    def throws(self):
        release(self)
        raise RuntimeError("Unknown C++ exception from OpenCV code")
    first = receives.CameraReceiver("any")
    monkeypatch.setattr(driver, "release", throws)
    first.close()
    monkeypatch.setattr(driver, "release", release)
    receives.CameraReceiver("any").close()


def test_a_camera_asked_for_at_another_size_waits_for_the_first_to_close(driver):
    first = receives.CameraReceiver("any", size="720p")
    receives.CAMERAS.settle(first.source, first, False)         # closing, as a patch with another size loads
    opened = []
    second = threading.Thread(target=lambda: opened.append(receives.CameraReceiver("any", size="1080p")))
    second.start()
    second.join(0.1)
    assert second.is_alive() and not opened
    first.close()
    second.join(5)
    assert len(opened) == 1 and driver.overlaps == 0
    opened[0].close()


def test_a_second_camera_in_on_one_camera_says_whose_it_is_until_the_first_lets_go(ctx):
    def cameras(system, name, options, receives_):
        return Feed(system, name, options, [np.full((1, 1, 4), 255, np.uint8)] * 1000)

    patch = rig("camera_in", device="HDMI")
    patch["instances"].append({**copy.deepcopy(patch["instances"][0]), "id": "second"})
    with Host((2, 2), ctx=ctx, receivers=cameras) as host:
        host.load_patch(patch)
        host.watch(["in1", "second"])
        run_for(host, 0.1)
        status = host.status()["sources"]
        assert status["in1"]["receiving"] and status["in1"]["error"] is None
        assert not status["second"]["receiving"]
        assert "already used by in1" in status["second"]["error"] and "Matrix" in status["second"]["error"]
        assert host.read_output("second").max() == 0
        host.apply_control_message("/lumensynth/in1/device", ["Webcam"])
        run_for(host, 0.2)
        status = host.status()["sources"]
        assert status["second"]["receiving"] and status["second"]["error"] is None


def test_a_camera_that_fails_to_open_gives_up_its_turn(driver, monkeypatch):
    monkeypatch.setattr(driver, "isOpened", lambda self: False)
    with pytest.raises(RuntimeError, match="couldn't open"):
        receives.CameraReceiver("any")
    assert not receives.CAPTURES.locked() and not receives.CAMERAS._holders


def test_a_camera_unplugged_while_it_runs_says_so_and_is_opened_again_when_it_comes_back(ctx, monkeypatch):
    """#716: a receiver whose camera went away (Receiver.lost) is closed, its module shows
    nothing new and says why, and it is opened again, every RETRY_AFTER, until the camera is
    back."""
    monkeypatch.setattr(receives, "RETRY_AFTER", 0.1)
    plugged = [True]
    opened = []

    def cameras(system, name, options, receives_):
        if not plugged[0]:
            raise LookupError(f"no camera called {name!r}")
        feed = Feed(system, name, options, [np.full((1, 1, 4), 255, np.uint8)] * 1000)
        opened.append(feed)
        return feed

    with Host((2, 2), ctx=ctx, receivers=cameras) as host:
        host.load_patch(rig("camera_in", device="HDMI"))
        host.watch(["in1"])
        run_for(host, 0.1)
        assert len(opened) == 1 and host.status()["sources"]["in1"]["receiving"]
        plugged[0] = False
        opened[0].lost = "camera 'HDMI' went away"
        run_for(host, 0.05)
        assert opened[0].closed
        assert host.status()["sources"]["in1"]["error"] in ("camera 'HDMI' went away", "no camera called 'HDMI'")
        run_for(host, 0.3)
        assert len(opened) == 1 and host.status()["sources"]["in1"]["error"] == "no camera called 'HDMI'"
        plugged[0] = True
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline and not host.status()["sources"]["in1"]["receiving"]:
            run_for(host, 0.02)
        assert len(opened) == 2 and host.status()["sources"]["in1"]["receiving"]
        assert np.allclose(host.read_output("in1"), 1, atol=1e-3)


class UnpluggableCamera(FakeCamera):
    """A camera OpenCV reads (FakeCamera) that can be unplugged: its reads then fail, as
    DirectShow's do. It notes a release that comes while a read is still in progress: OpenCV's
    capture isn't safe across threads, and freeing it under a read corrupts the heap (#716)."""

    def __init__(self, index, api):
        super().__init__({"YUY2"})
        self.plugged, self.released, self.overlapped = True, False, False
        self.reading, self.hung, self.gate = False, False, threading.Event()
        self.gate.set()

    def isOpened(self):
        return True

    def read(self):
        self.reading = True
        try:
            self.hung = not self.gate.is_set()
            self.gate.wait()
            time.sleep(0.002)
            if self.released:
                self.overlapped = True
            return (True, np.zeros((2, 2, 3), np.uint8)) if self.plugged else (False, None)
        finally:
            self.reading = False

    def release(self):
        self.overlapped |= self.reading
        self.released = True


@pytest.fixture
def unpluggable(monkeypatch):
    """Camera In's OpenCV receiver on an UnpluggableCamera named "HDMI USB Camera": (the names
    the camera list gives, a callable giving the capture once opened)."""
    cv2 = pytest.importorskip("cv2")
    names, caps = ["HDMI USB Camera"], []
    monkeypatch.setattr(receives, "camera_names", lambda: list(names))
    monkeypatch.setattr(cv2, "VideoCapture", lambda i, api: caps.append(UnpluggableCamera(i, api)) or caps[-1])
    return names, lambda: caps[-1]


def wait_until(done, seconds=3):
    """Whether `done()` came true within `seconds` (asked once each time: it may take a frame)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if done():
            return True
        time.sleep(0.01)
    return False


def test_an_unplugged_camera_is_lost_and_let_go_without_a_read_under_its_release(unpluggable):
    names, cap = unpluggable
    receiver = receives.CameraReceiver("HDMI")
    try:
        assert wait_until(lambda: receiver.latest() is not None)
        assert receiver.lost is None
        cap().plugged = False
        names.clear()
        assert wait_until(lambda: receiver.lost is not None)
        assert "HDMI USB Camera" in receiver.lost
        assert wait_until(lambda: cap().released) and not cap().overlapped      # the device is free again
    finally:
        receiver.close()


def test_a_camera_still_plugged_in_that_sends_nothing_is_not_lost(unpluggable, monkeypatch):
    monkeypatch.setattr(receives.CameraReceiver, "LOOK_EVERY", 0.05)
    _, cap = unpluggable
    receiver = receives.CameraReceiver("HDMI")
    try:
        cap().plugged = False               # no picture (an HDMI dongle with nothing on its input)
        time.sleep(0.3)
        assert receiver.lost is None and not cap().released
    finally:
        receiver.close()


def test_a_camera_plugged_back_in_before_it_was_missed_is_still_let_go(unpluggable, monkeypatch):
    """Unplugged and plugged back in between two looks at the list, its old capture never reads
    again: reads failing for STALE_AFTER, it is lost though the camera is listed, and reopened."""
    monkeypatch.setattr(receives.CameraReceiver, "LOOK_EVERY", 0.05)
    monkeypatch.setattr(receives.CameraReceiver, "STALE_AFTER", 0.3)
    _, cap = unpluggable
    receiver = receives.CameraReceiver("HDMI")
    try:
        cap().plugged = False               # the camera list still has it: plugged back in already
        assert wait_until(lambda: receiver.lost is not None)
        assert "HDMI USB Camera" in receiver.lost and wait_until(lambda: cap().released)
    finally:
        receiver.close()


def test_closing_a_camera_whose_read_hangs_never_frees_it_under_the_read(unpluggable, monkeypatch):
    monkeypatch.setattr(receives.CameraReceiver, "CLOSE_WAIT", 0.1)
    _, cap = unpluggable
    receiver = receives.CameraReceiver("HDMI")
    assert wait_until(lambda: receiver.latest() is not None)
    cap().gate.clear()                      # the driver hangs in a read, as one can on an unplug
    assert wait_until(lambda: cap().hung)
    receiver.close()                        # returns: it doesn't wait on the driver for ever
    assert not cap().released
    cap().gate.set()
    assert wait_until(lambda: cap().released) and not cap().overlapped
