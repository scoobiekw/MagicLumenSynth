"""OMT In and OMT Out (#610): Open Media Transport through libomt (omt_runtime.py).

Most of these run against a stand-in for libomt (FakeOmt) that keeps libomt's C calls, structs and
pointers, so they run where libomt isn't (Linux CI, a checkout without tools/fetch_omt.py run):
OMT Out's bytes, OMT In's picture, both through the Host, what each says without libomt, and its
download at first use (never a real one: conftest.py turns downloading off, and these tests turn
it on only with a stand-in for the download). The
last tests use the real libomt where it is here, OMT Out to OMT In on this computer, and skip
where it isn't. The GL tests skip without an OpenGL 3.3 context."""
import ctypes
import os
import shutil
import sys
import threading
import time
import zipfile

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import fetch_omt  # noqa: E402
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import omt_runtime  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.receives import OmtReceiver  # noqa: E402
from lumensynth.receives import omt_image  # noqa: E402
from lumensynth.sends import OmtSender  # noqa: E402
from test_lumensynth_outputs import ndi_picture  # noqa: E402
from test_lumensynth_outputs import uyva  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 32, 24
HOST = "FAKE-PC"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def bgra_frame(image, flags=omt_runtime.FLAG_ALPHA, stride=None):
    """An omt_runtime.MediaFrame over `image` ((h, w, 4) BGRA uint8), as omt_receive gives one.
    Returns (frame, the buffer it points into: keep it alive)."""
    h, w = image.shape[:2]
    stride = stride or w * 4
    buffer = np.zeros((h, stride), np.uint8)
    buffer[:, :w * 4] = image.reshape(h, w * 4)
    frame = omt_runtime.MediaFrame(Type=omt_runtime.FRAME_VIDEO, Codec=omt_runtime.CODEC_BGRA, Width=w,
                                   Height=h, Stride=stride, Flags=flags, Data=buffer.ctypes.data,
                                   DataLength=buffer.size)
    return frame, buffer


class FakeOmt:
    """Stands in for libomt, its C calls as omt_runtime declares them. A sender is listed as
    "FAKE-PC (name)" once made; what it is sent is recorded (sent: the frame's fields and bytes)
    and decoded, as libomt's receivers would (UYVA as NDI decodes it: ndi_picture), to BGRA for
    each receiver connected to it. `connections` is what omt_send_connections says, unless
    receivers are connected."""

    def __init__(self):
        self.lock = threading.Lock()
        self.others = []                # sources from other computers, listed after its own
        self.senders = {}               # handle -> {name, sent, destroyed}
        self.receivers = {}             # handle -> {address, format, flags, frames, destroyed}
        self.connections = 1
        self._handles = iter(range(1000, 10**6))
        self._kept = []                 # what pointers handed out point into

    def listed(self):
        own = [f"{HOST} ({s['name']})" for s in self.senders.values() if not s["destroyed"]]
        return own + self.others

    def omt_discovery_getaddresses(self, count):
        names = self.listed()
        if not names:                   # as libomt: NULL, and the count left alone
            return None
        count._obj.value = len(names)
        array = (ctypes.c_char_p * len(names))(*[n.encode() for n in names])
        self._kept.append(array)
        return ctypes.cast(array, ctypes.POINTER(ctypes.c_char_p))

    def omt_send_create(self, name, quality):
        handle = next(self._handles)
        self.senders[handle] = {"name": name.decode(), "sent": [], "destroyed": False, "quality": quality}
        return handle

    def omt_send_getaddress(self, handle, buffer, most):
        buffer.value = f"{HOST} ({self.senders[handle]['name']})".encode()
        return len(buffer.value) + 1

    def omt_send_connections(self, handle):
        address = f"{HOST} ({self.senders[handle]['name']})"
        live = sum(1 for r in self.receivers.values() if r["address"] == address and not r["destroyed"])
        return live or self.connections

    def omt_send(self, handle, ref):
        f = ref._obj
        data = ctypes.string_at(f.Data, f.DataLength)
        fields = {k: getattr(f, k) for k, _ in omt_runtime.MediaFrame._fields_ if k not in ("Data",)}
        sender = self.senders[handle]
        sender["sent"].append({**fields, "bytes": data})
        fourcc = {omt_runtime.CODEC_UYVA: "UYVA", omt_runtime.CODEC_BGRA: "BGRA"}[f.Codec]
        rgba = ndi_picture(data, "UYVA", f.Width, f.Height) if fourcc == "UYVA" else \
            np.frombuffer(data, np.uint8).reshape(f.Height, f.Width, 4)[..., [2, 1, 0, 3]]
        address = f"{HOST} ({sender['name']})"
        with self.lock:
            for r in self.receivers.values():
                if r["address"] == address:
                    r["frames"].append(np.ascontiguousarray(rgba[..., [2, 1, 0, 3]]))
        return len(data)

    def omt_send_destroy(self, handle):
        self.senders[handle]["destroyed"] = True

    def omt_receive_create(self, address, types, format, flags):
        handle = next(self._handles)
        with self.lock:
            self.receivers[handle] = {"address": address.decode(), "format": format, "flags": flags,
                                      "types": types, "frames": [], "destroyed": False}
        return handle

    def omt_receive(self, handle, types, timeout):
        with self.lock:
            frames = self.receivers[handle]["frames"]
            image = frames.pop(0) if frames else None
        if image is None:
            time.sleep(min(timeout, 5) / 1000)
            return None
        frame, buffer = bgra_frame(image)
        self._kept[-8:] = self._kept[-7:] + [buffer, frame]       # libomt keeps its last frame too
        return ctypes.pointer(frame)

    def omt_receive_destroy(self, handle):
        self.receivers[handle]["destroyed"] = True

    def omt_receive_setflags(self, handle, flags):
        self.receivers[handle]["flags"] = flags


@pytest.fixture
def fake(monkeypatch):
    fake = FakeOmt()
    monkeypatch.setattr(omt_runtime, "load", lambda: fake)
    return fake


def flat_into(level, module, coverage=1.0, **params):
    return {"format": 1, "wires": [{"from": ["flat1", "picture"], "to": ["out1", "picture"]}],
            "instances": [{"id": "flat1", "module": "flat", "params": {"level": level, "coverage": coverage}},
                          {"id": "out1", "module": module, "params": params}]}


def until(done, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not done():
        time.sleep(0.01)
    return done()


def run_until(host, done, seconds=10):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and not done():
        host.set_time(time.monotonic())
        host.run_frame()
        time.sleep(1 / 60)


# --- libomt: where it's found, what it's declared as, what's said without it

def test_the_media_frame_is_laid_out_as_libomt_h_says():
    f = omt_runtime.MediaFrame
    assert ctypes.sizeof(f) == 112
    assert (f.Timestamp.offset, f.Codec.offset, f.AspectRatio.offset, f.Data.offset, f.DataLength.offset,
            f.FrameMetadataLength.offset) == (8, 16, 44, 64, 72, 104)


def test_libomt_is_looked_for_in_the_named_folder_then_the_download_then_beside_the_code(tmp_path):
    env = {omt_runtime.ENV: r"D:\omt", "LUMENSYNTH_CONFIG_DIR": str(tmp_path)}
    downloaded = os.path.join(str(tmp_path), "omt", omt_runtime.RELEASE)
    assert omt_runtime.download_folder(env) == downloaded
    assert omt_runtime.candidates("win32", env) == [
        r"D:\omt", downloaded, os.path.join(omt_runtime.ROOT, "libs", "omt", "windows")]
    del env[omt_runtime.ENV]
    assert omt_runtime.candidates("darwin", env) == [downloaded, os.path.join(omt_runtime.ROOT, "libs", "omt", "macos")]
    there = os.path.join(downloaded, "libomt.dll")
    assert omt_runtime.library_path("win32", env, exists=lambda p: p == there) == there
    assert omt_runtime.library_path("linux", env) is None


def test_without_libomt_each_module_says_why(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    why = omt_runtime.missing(omt_runtime.Missing("libomt isn't here"), "OMT Out")
    assert why.startswith("OMT Out needs libomt") and "downloads when first used" in why
    assert omt_runtime.missing(OSError("bad image"), "OMT In") == "OMT In couldn't load libomt: bad image"
    monkeypatch.setattr(sys, "platform", "linux")
    assert "no release for this platform" in omt_runtime.missing(module="OMT In")


@pytest.mark.parametrize("module", ["omt_out", "omt_in"])
def test_without_libomt_the_modules_run_and_say_so(ctx, monkeypatch, module):
    def missing():
        raise omt_runtime.Missing("libomt isn't here")
    monkeypatch.setattr(omt_runtime, "load", missing)
    patch = flat_into(0.2, module) if module == "omt_out" else \
        {"format": 1, "wires": [], "instances": [{"id": "out1", "module": "omt_in"}]}
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        for _ in range(3):
            host.run_frame()
            time.sleep(0.06)            # the receiver opens on a thread of its own
        status = host.status()
    if module == "omt_out":
        assert not status["outputs"]["out1"]["sending"]
        assert status["outputs"]["out1"]["error"].startswith("OMT Out needs libomt")
    else:
        assert status["sources"]["out1"]["error"].startswith("OMT In needs libomt")
    assert not status["errors"]


# --- OMT Out

def sent_over_omt(ctx, fake, picture, frames=2, name="Stage"):
    """`picture` ((h, w, 4) uint8 RGBA, top row first) sent through an OmtSender over `fake`:
    what omt_send was given, frame by frame."""
    h, w = picture.shape[:2]
    texture, sender = ctx.texture((w, h), 4), OmtSender(name)
    try:
        texture.write(np.ascontiguousarray(picture[::-1]))
        for _ in range(frames):
            sender.send(texture)
        sender.flush()
    finally:
        sender.release()
        texture.release()
    return next(iter(fake.senders.values()))


def test_omt_out_sends_uyva_with_straight_alpha_bt709_a_frame_late(ctx, fake):
    picture = np.random.default_rng(610).integers(0, 256, (18, 34, 4), np.uint8)
    sender = sent_over_omt(ctx, fake, picture, frames=2)
    assert len(sender["sent"]) == 1 and sender["destroyed"]     # a frame late: the second send passes the first on
    f = sender["sent"][0]
    assert (f["Type"], f["Codec"], f["Width"], f["Height"], f["Stride"]) == (
        omt_runtime.FRAME_VIDEO, omt_runtime.CODEC_UYVA, 34, 18, 68)
    assert f["Flags"] == omt_runtime.FLAG_ALPHA and f["ColorSpace"] == omt_runtime.COLOR_SPACE_BT709
    assert (f["FrameRateN"], f["FrameRateD"]) == (60, 1) and f["DataLength"] == 34 * 18 * 3
    assert sender["quality"] == omt_runtime.QUALITY_DEFAULT
    np.testing.assert_array_equal(np.frombuffer(f["bytes"], np.uint8), uyva(picture))


def test_omt_out_sends_an_odd_width_as_bgra(ctx, fake):
    picture = np.random.default_rng(611).integers(0, 256, (17, 33, 4), np.uint8)
    f = sent_over_omt(ctx, fake, picture)["sent"][0]
    assert f["Codec"] == omt_runtime.CODEC_BGRA and f["Stride"] == 33 * 4
    np.testing.assert_array_equal(np.frombuffer(f["bytes"], np.uint8).reshape(17, 33, 4), picture[..., [2, 1, 0, 3]])


def test_omt_out_says_the_hosts_frame_rate_and_counts_time_from_its_first_frame(ctx, fake):
    picture = np.zeros((16, 16, 4), np.uint8)
    texture, sender = ctx.texture((16, 16), 4), OmtSender("Stage")
    try:
        texture.write(picture.tobytes())
        sender.frame_rate = 30000 / 1001
        for _ in range(3):
            sender.send(texture)
            time.sleep(0.02)
        sender.flush()
    finally:
        sender.release()
        texture.release()
    sent = next(iter(fake.senders.values()))["sent"]
    assert [(f["FrameRateN"], f["FrameRateD"]) for f in sent] == [(30000, 1001)] * 2
    assert sent[0]["Timestamp"] == 0 and sent[1]["Timestamp"] > 0


def test_omt_out_is_listed_before_its_first_frame_and_sends_nothing_while_nobody_receives(ctx, fake):
    fake.connections = 0
    texture, sender = ctx.texture((16, 16), 4), OmtSender("Stage")
    try:
        assert until(lambda: fake.listed() == [f"{HOST} (Stage)"])      # made on a thread of its own
        assert sender.address() == f"{HOST} (Stage)"
        for _ in range(3):
            sender.send(texture)
        sender.flush()
        assert sender.waiting and next(iter(fake.senders.values()))["sent"] == []
    finally:
        sender.release()
        texture.release()


def test_omt_out_refuses_a_frame_smaller_than_omt_takes(ctx, fake):
    texture, sender = ctx.texture((8, 8), 4), OmtSender("Stage")
    try:
        sender.send(texture)
        sender.send(texture)
        sender.flush()
        with pytest.raises(RuntimeError, match="16 x 16"):
            sender.send(texture)
    finally:
        sender.release()
        texture.release()


def test_omt_out_and_ndi_out_send_the_same_frame_through_the_host(ctx, fake):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(flat_into(0.2, "omt_out", coverage=0.25, sender="Stage"))
        for _ in range(3):
            host.run_frame()
        host.sends.senders[("omt", "Stage")].flush()
        status = host.status()["outputs"]["out1"]
        frame = host.sent_frame("out1")
    assert status["system"] == "omt" and status["sending"] and status["error"] is None
    got = ndi_picture(fake.senders[next(iter(fake.senders))]["sent"][-1]["bytes"], "UYVA", W, H)
    assert np.abs(got.astype(int) - frame.astype(int)).max() <= 2      # the Output's frame, through UYVA
    assert (got[..., 3] == 64).all()


def test_a_sender_libomt_cant_make_says_so_and_is_tried_again_at_the_next_frame(ctx, fake):
    make, fails = fake.omt_send_create, [1]

    def refuse_once(name, quality):
        if fails:
            fails.pop()
            return None
        return make(name, quality)
    fake.omt_send_create = refuse_once
    texture, sender = ctx.texture((16, 16), 4), OmtSender("Stage")
    try:
        assert until(lambda: sender.error is not None) and "couldn't make the OMT sender 'Stage'" in sender.error
        for _ in range(2):                      # says why until the thread has made it: the first
            with pytest.raises(RuntimeError, match="couldn't make"):     # frame is read back, the
                sender.send(texture)            # second passes it on: the thread makes it, then sends
        sender.flush()
        assert sender.error is None and fake.listed() == [f"{HOST} (Stage)"]
        assert len(next(iter(fake.senders.values()))["sent"]) == 1
    finally:
        sender.release()
        texture.release()


def test_one_omt_out_that_cant_open_leaves_the_others_sending(ctx, fake):
    make = fake.omt_send_create
    fake.omt_send_create = lambda name, quality: None if name == b"Broken" else make(name, quality)
    patch = flat_into(0.2, "omt_out", sender="Broken")
    patch["instances"].append({"id": "out2", "module": "omt_out", "params": {"sender": "Fine"}})
    patch["wires"].append({"from": ["flat1", "picture"], "to": ["out2", "picture"]})
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        run_until(host, lambda: host.status()["outputs"]["out1"]["error"], seconds=5)
        for _ in range(3):
            host.run_frame()
        outputs = host.status()["outputs"]
    assert "couldn't make the OMT sender 'Broken'" in outputs["out1"]["error"]
    assert outputs["out2"]["sending"] and outputs["out2"]["error"] is None


# --- OMT In

def wait_for(receiver, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        image = receiver.latest()
        if image is not None:
            return image
        time.sleep(0.01)
    return None


def test_omt_image_copies_bgra_out_of_libomt_and_makes_bgrx_opaque():
    image = np.random.default_rng(612).integers(0, 256, (5, 7, 4), np.uint8)
    frame, buffer = bgra_frame(image, stride=7 * 4 + 12)
    got = omt_image(frame)
    np.testing.assert_array_equal(got, image)
    buffer[:] = 0                       # libomt reuses its buffer: the image is a copy
    assert (got == image).all()
    frame, _ = bgra_frame(image, flags=0)
    assert (omt_image(frame)[..., 3] == 255).all() and (omt_image(frame)[..., :3] == image[..., :3]).all()
    frame.Codec = omt_runtime.CODEC_UYVY
    assert omt_image(frame) is None


def test_omt_image_refuses_a_frame_shorter_than_its_rows():
    frame, _ = bgra_frame(np.zeros((4, 4, 4), np.uint8))
    frame.DataLength = 4 * 4 * 3
    assert omt_image(frame) is None


def test_omt_image_unpremultiplies_a_premultiplied_source():
    image = np.array([[[50, 100, 128, 128], [0, 0, 0, 0], [255, 255, 255, 255]]], np.uint8)
    frame, _ = bgra_frame(image, flags=omt_runtime.FLAG_ALPHA | omt_runtime.FLAG_PREMULTIPLIED)
    got = omt_image(frame)
    assert got[0, 0].tolist() == [100, 199, 255, 128]        # 50 * 255 / 128 rounds to 100
    assert got[0, 1].tolist() == [0, 0, 0, 0] and got[0, 2].tolist() == [255, 255, 255, 255]


def test_a_null_name_in_libomts_list_is_passed_over(fake):
    def listing(count):
        count._obj.value = 2
        array = (ctypes.c_char_p * 2)(None, b"STAGE-PC (Camera)")
        fake._kept.append(array)
        return ctypes.cast(array, ctypes.POINTER(ctypes.c_char_p))
    fake.omt_discovery_getaddresses = listing
    assert omt_runtime.sources(fake) == ["STAGE-PC (Camera)"]


def test_omt_in_shows_what_libomt_raised_and_goes_on_receiving(fake):
    fake.others = ["STAGE-PC (Camera)"]
    receive, fails = fake.omt_receive, [1]

    def fail_once(handle, types, timeout):
        if fails:
            fails.pop()
            raise OSError("access violation reading 0x0")
        return receive(handle, types, timeout)
    fake.omt_receive = fail_once
    receiver = OmtReceiver("Camera")
    try:
        assert until(lambda: receiver.error is not None)
        assert "OMT receive failed: access violation" in receiver.waiting()
        r = next(iter(fake.receivers.values()))
        with fake.lock:
            r["frames"].append(np.full((16, 16, 4), 7, np.uint8))
        assert (wait_for(receiver) == 7).all() and receiver.error is None
    finally:
        receiver.close()


def test_omt_in_finds_its_source_by_part_of_its_name_and_receives_bgra(fake):
    fake.others = ["STAGE-PC (Lights)", "STAGE-PC (Camera 2)"]
    receiver = OmtReceiver("camera")
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not fake.receivers:
            time.sleep(0.01)
        (handle, r), = fake.receivers.items()
        assert r["address"] == "STAGE-PC (Camera 2)" and r["format"] == omt_runtime.FORMAT_BGRA
        assert r["flags"] == omt_runtime.RECEIVE_NONE and r["types"] == omt_runtime.FRAME_VIDEO
        image = np.random.default_rng(613).integers(0, 256, (16, 20, 4), np.uint8)
        with fake.lock:
            r["frames"].append(image)
        np.testing.assert_array_equal(wait_for(receiver), image)
        assert receiver.source == "STAGE-PC (Camera 2)" and receiver.swizzle == "BGRA"
    finally:
        receiver.close()
    assert until(lambda: fake.receivers[handle]["destroyed"])      # by its thread, not waited for


def test_omt_in_keeps_only_the_newest_frame_and_counts_the_rest_dropped(fake):
    fake.others = ["STAGE-PC (Camera)"]
    receiver = OmtReceiver("any")
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not fake.receivers:
            time.sleep(0.01)
        r = next(iter(fake.receivers.values()))
        frames = [np.full((16, 16, 4), k, np.uint8) for k in range(3)]
        with fake.lock:
            r["frames"].extend(frames)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and r["frames"]:
            time.sleep(0.01)
        time.sleep(0.05)
        assert (receiver.latest() == 2).all() and receiver.dropped == 2 and receiver.latest() is None
    finally:
        receiver.close()


def test_omt_in_asks_for_the_preview_at_the_lowest_bandwidth(fake):
    fake.others = ["STAGE-PC (Camera)"]
    receiver = OmtReceiver("Camera", bandwidth="lowest")
    try:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not fake.receivers:
            time.sleep(0.01)
        assert next(iter(fake.receivers.values()))["flags"] == omt_runtime.RECEIVE_PREVIEW
    finally:
        receiver.close()


def test_omt_in_waits_for_a_source_until_one_shows_up(fake):
    receiver = OmtReceiver("Camera")
    try:
        time.sleep(0.1)
        assert receiver.source is None and fake.receivers == {} and "waiting for a source" in receiver.waiting()
        fake.others = ["STAGE-PC (Camera)"]
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and receiver.source is None:
            time.sleep(0.01)
        assert receiver.source == "STAGE-PC (Camera)"
    finally:
        receiver.close()


def test_omt_out_to_omt_in_through_the_host(ctx, fake):
    """OMT Out's source, received by OMT In in the same Host, over the stand-in."""
    patch = flat_into(0.2, "omt_out", coverage=0.5, sender="Loop")
    patch["instances"].append({"id": "in1", "module": "omt_in", "params": {"source": "Loop", "fit": "stretch"}})
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.watch(["in1"])
        run_until(host, lambda: host.status()["sources"]["in1"]["receiving"])
        status, out = host.status()["sources"]["in1"], host.read_output("in1")
        listed = host.receives.sources("omt")
    assert status["receiving"] and status["source"] == f"{HOST} (Loop)" and status["size"] == [W, H]
    # 0.2 at coverage 0.5: straight on the wire, premultiplied again in linear light
    assert np.allclose(out[H // 2, W // 2], (0.1, 0.1, 0.1, 0.5), atol=0.02), out[H // 2, W // 2]
    assert listed == [f"{HOST} (Loop)"]


# --- The real libomt, where it is here

def real_libomt():
    if omt_runtime.library_path() is None:
        pytest.skip("libomt isn't here: python tools/fetch_omt.py")
    try:
        return omt_runtime.load()
    except OSError as e:
        pytest.skip(f"libomt won't load here: {e}")


def test_the_real_libomt_lists_a_sender_this_process_makes():
    lib = real_libomt()
    name = f"LumenSynth OMT list test {os.getpid()}"
    sender = lib.omt_send_create(name.encode(), omt_runtime.QUALITY_DEFAULT)
    try:
        address = omt_runtime.sender_address(lib, sender)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and address not in omt_runtime.sources(lib):
            time.sleep(0.1)
        assert address.endswith(f"({name})") and address in omt_runtime.sources(lib)
    finally:
        lib.omt_send_destroy(sender)


def test_omt_out_sends_a_source_omt_in_receives_on_this_computer(ctx):
    """libomt itself, both ways: OMT Out's source, received by OMT In in the same Host, with its
    alpha. Skips where libomt isn't here."""
    real_libomt()
    name = f"LumenSynth OMT Out test {os.getpid()}"
    patch = flat_into(0.2, "omt_out", coverage=0.5, sender=name)
    patch["instances"].append({"id": "in1", "module": "omt_in", "params": {"source": name, "fit": "stretch"}})
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.watch(["in1"])
        run_until(host, lambda: host.status()["sources"]["in1"]["receiving"], seconds=15)
        outputs, status, out = host.status()["outputs"]["out1"], host.status()["sources"]["in1"], host.read_output("in1")
    assert outputs["sending"], outputs["error"]
    assert status["receiving"], status["error"]
    assert status["source"].endswith(f"({name})") and status["size"] == [W, H]
    # 0.2 at coverage 0.5, premultiplied on the wire in: 0.1 colour, 0.5 alpha (VMX is lossy)
    assert np.allclose(out[H // 2, W // 2], (0.1, 0.1, 0.1, 0.5), atol=0.03)


# --- the download at first use, and tools/fetch_omt.py

def here_too(monkeypatch):
    """This platform has a libomt release, as Windows does, even where none is (Linux CI)."""
    monkeypatch.setattr(omt_runtime, "FILES", {**omt_runtime.FILES, sys.platform: omt_runtime.FILES["win32"]})


@pytest.fixture
def downloads(monkeypatch, tmp_path):
    """Downloading turned on, into tmp_path, with a stand-in for fetch: libomt (`fake`, if one is
    given with .use(fake)) is "here" once `done` is set. Returns its state: .fetched counts the
    downloads started, .fail makes the next fail."""
    class State:
        fetched, fail, lib = 0, None, None
        done = threading.Event()

        def use(self, lib):
            self.lib = lib
    state = State()
    here_too(monkeypatch)
    monkeypatch.setenv(omt_runtime.DOWNLOAD_ENV, "1")
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(omt_runtime, "_download", omt_runtime._Download())

    def load():
        if not state.done.is_set():
            raise omt_runtime.Missing("libomt isn't here")
        return state.lib

    def fetch(target):
        state.fetched += 1
        assert target == omt_runtime.download_folder()
        if state.fail:
            why, state.fail = state.fail, None
            raise OSError(why)
        state.done.set()
    monkeypatch.setattr(omt_runtime, "load", load)
    monkeypatch.setattr(omt_runtime, "fetch", fetch)
    return state


def test_the_first_omt_module_downloads_libomt_says_so_meanwhile_and_then_works(ctx, downloads):
    fake = FakeOmt()
    downloads.use(fake)
    gate = threading.Event()
    fetch = omt_runtime.fetch
    omt_runtime.fetch = lambda target: (gate.wait(5), fetch(target))
    patch = flat_into(0.2, "omt_out", sender="Stage")
    patch["instances"].append({"id": "in1", "module": "omt_in", "params": {"source": "Stage"}})
    try:
        with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
            host.load_patch(patch)
            host.watch(["in1"])
            for _ in range(3):
                host.run_frame()
                time.sleep(0.06)
            status = host.status()
            assert status["outputs"]["out1"]["error"].startswith("OMT Out is downloading libomt")
            assert status["sources"]["in1"]["error"].startswith("OMT In is downloading libomt")
            assert not status["errors"]
            gate.set()
            run_until(host, lambda: host.status()["outputs"]["out1"]["error"] is None
                      and fake.senders, seconds=5)
            run_until(host, lambda: host.status()["sources"]["in1"]["error"] is None, seconds=8)
            assert fake.listed() == [f"{HOST} (Stage)"]
    finally:
        omt_runtime.fetch = fetch
    assert downloads.fetched == 1           # one download, though both modules asked every frame


def test_a_failed_download_says_why_and_is_tried_again_later(monkeypatch, downloads):
    monkeypatch.setattr(omt_runtime, "RETRY_AFTER", 0.2)
    downloads.fail = "network is unreachable"
    with pytest.raises(omt_runtime.Pending):
        omt_runtime.ensure("OMT Out")
    assert until(lambda: omt_runtime._download.failed is not None)
    with pytest.raises(omt_runtime.Pending, match="OMT Out couldn't download libomt.*network is unreachable"):
        omt_runtime.ensure("OMT Out")
    assert downloads.fetched == 1           # not again until RETRY_AFTER
    time.sleep(0.25)
    with pytest.raises(omt_runtime.Pending, match="is downloading"):
        omt_runtime.ensure("OMT Out")
    assert until(lambda: downloads.done.is_set()) and downloads.fetched == 2


def test_downloading_turned_off_says_libomt_is_missing(monkeypatch, downloads):
    monkeypatch.setenv(omt_runtime.DOWNLOAD_ENV, "0")
    with pytest.raises(omt_runtime.Missing):
        omt_runtime.ensure("OMT In")
    assert downloads.fetched == 0



def release_zip(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("LICENSE.txt", "MIT License")
        for inside, _, names in omt_runtime.FILES.values():
            for n in names:
                z.writestr(f"{inside}/{n}", f"binary {n}")
        z.writestr("omtplugin/Winx64/omtplugin.dll", "not taken")
    return str(path)


def test_fetch_checks_the_release_and_keeps_this_platforms_libraries_and_the_licence(tmp_path):
    zip_path = release_zip(tmp_path / "r.zip")
    target = tmp_path / "settings" / "omt" / omt_runtime.RELEASE
    with pytest.raises(ValueError, match="isn't the one expected"):
        omt_runtime.fetch(str(target), "win32", zip_path=zip_path)
    assert not target.exists()
    digest = omt_runtime.sha256(zip_path)
    copied = []
    omt_runtime.fetch(str(target), "win32", url="https://example.invalid/r.zip", expected=digest,
                      get=lambda url, path: copied.append(url) or shutil.copy(zip_path, path))
    assert copied == ["https://example.invalid/r.zip"]
    assert sorted(os.listdir(target)) == ["LICENSE.txt", "libomt.dll", "libvmx.dll"]
    assert (target / "libvmx.dll").read_text() == "binary libvmx.dll"
    omt_runtime.fetch(str(target), "darwin", expected=digest, zip_path=zip_path)     # replaces it whole
    assert sorted(os.listdir(target)) == ["LICENSE.txt", "libomt.dylib", "libvmx.dylib"]
    assert os.listdir(target.parent) == [omt_runtime.RELEASE]      # nothing left beside it


def test_fetch_omt_refuses_a_release_that_isnt_the_pinned_one(tmp_path, capsys, monkeypatch):
    here_too(monkeypatch)
    monkeypatch.setattr(fetch_omt, "target", lambda platform=None: str(tmp_path / "libs"))
    assert fetch_omt.main(["--zip", release_zip(tmp_path / "r.zip")]) == 1
    assert "isn't the one expected" in capsys.readouterr().err
