"""Camera In's PyAV path (receives.py, docs/camera-capture.md): the decode pool that keeps only the
newest frame, the YUV planes converted to RGB on the GPU against OpenCV's decoding of the same
JPEG, when Camera In tries PyAV and how it falls back to OpenCV, and the frames a second a
receiver reports. No camera needed: JPEGs are made with OpenCV and decoded with PyAV."""
import os
import random
import sys
import threading
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import receives  # noqa: E402
from lumensynth.receives import DecodePool  # noqa: E402

# --- The decode pool


def slow_decoder(times):
    """A decoder taking a random time per packet (from `times`), giving the packet back as its frame."""
    def make():
        rnd = random.Random(threading.get_ident())
        def decode(packet):
            time.sleep(rnd.uniform(*times))
            return [packet]
        return decode
    return make


def test_frames_never_go_backwards_though_decoders_finish_out_of_order():
    pool = DecodePool(iter(range(1, 301)), slow_decoder((0.0005, 0.004)), workers=3)
    seen = []
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and (not seen or seen[-1] < 300):
        f = pool.latest()
        if f is not None:
            seen.append(f)
        time.sleep(0.001)
    pool.close()
    assert seen == sorted(seen) and len(set(seen)) == len(seen)
    assert seen[-1] == 300                                  # the newest always arrives
    assert pool.received == 300
    assert pool.dropped == 300 - len(seen)                  # every packet is shown or counted dropped


def test_when_every_decoder_is_busy_the_oldest_waiting_packet_is_dropped():
    gate = threading.Event()
    def make():
        def decode(packet):
            gate.wait(5)
            return [packet]
        return decode
    packets = iter(range(1, 11))
    pool = DecodePool(packets, make, workers=2)
    deadline = time.monotonic() + 5
    while pool.received < 10 and time.monotonic() < deadline:
        time.sleep(0.005)
    gate.set()                                              # 1, 2 decoding; 9, 10 the last waiting
    frames = []
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and (not frames or frames[-1] != 10):
        f = pool.latest()
        if f is not None:
            frames.append(f)
        time.sleep(0.002)
    pool.close()
    assert frames[-1] == 10
    assert not set(frames) & set(range(3, 9))               # 3..8 were dropped while waiting
    assert pool.dropped >= 6


def test_a_source_that_stops_is_reported_and_the_last_frame_is_still_given():
    def packets():
        yield 1
        raise OSError("device unplugged")
    pool = DecodePool(packets(), slow_decoder((0, 0)), workers=2)
    deadline = time.monotonic() + 5
    frame = None
    while frame is None and time.monotonic() < deadline:
        frame = pool.latest()
        time.sleep(0.002)
    pool.close()
    assert frame == 1 and pool.error == "device unplugged"


def test_latest_gives_each_frame_once():
    pool = DecodePool(iter([1]), slow_decoder((0, 0)), workers=1)
    deadline = time.monotonic() + 5
    first = None
    while first is None and time.monotonic() < deadline:
        first = pool.latest()
    pool.close()
    assert first == 1 and pool.latest() is None


# --- YUV planes to RGB on the GPU


@pytest.fixture(scope="module")
def ctx():
    pytest.importorskip("moderngl")
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def a_picture(w, h):
    """Gradients and a few flat colours, as BGR."""
    y, x = np.mgrid[0:h, 0:w]
    img = np.stack([x * 255 // max(w - 1, 1), y * 255 // max(h - 1, 1), (x + y) * 255 // (w + h)], -1).astype(np.uint8)
    img[: h // 4, : w // 4] = (0, 0, 255)                   # red
    img[: h // 4, w // 4: w // 2] = (0, 255, 0)              # green
    img[: h // 4, w // 2: 3 * w // 4] = (255, 0, 0)          # blue
    img[: h // 4, 3 * w // 4:] = (255, 255, 255)
    return img


@pytest.mark.parametrize("size, sampling", [((100, 60), "420"), ((64, 32), "420"), ((90, 50), "422"), ((90, 50), "444")])
def test_yuv_planes_become_the_same_rgb_as_opencv_decodes(ctx, size, sampling):
    av = pytest.importorskip("av")
    cv2 = pytest.importorskip("cv2")
    w, h = size
    factors = {"420": cv2.IMWRITE_JPEG_SAMPLING_FACTOR_420, "422": cv2.IMWRITE_JPEG_SAMPLING_FACTOR_422,
               "444": cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444}
    ok, jpeg = cv2.imencode(".jpg", a_picture(w, h), [cv2.IMWRITE_JPEG_QUALITY, 95,
                                                      cv2.IMWRITE_JPEG_SAMPLING_FACTOR, factors[sampling]])
    assert ok
    frame = av.CodecContext.create("mjpeg", "r").decode(av.Packet(jpeg.tobytes()))[-1]
    upload = receives.YuvUpload(ctx)
    try:
        texture = upload.convert(frame)
        got = np.frombuffer(texture.read(), np.uint8).reshape(h, w, 4)[..., :3].astype(int)
    finally:
        upload.release()
    want = cv2.cvtColor(cv2.imdecode(jpeg, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB).astype(int)
    assert np.abs(got - want).mean() < 1.0                  # rounding, and chroma upsampling at edges
    assert np.abs(got - want).max() <= 12
    assert np.abs(got[1, 1] - want[1, 1]).max() <= 3        # the top-left is red: right way up


# --- When Camera In uses PyAV, and falling back


def test_pyav_is_tried_on_windows_at_hd_sizes_only():
    assert receives.pyav_wanted({"size": "2160p", "fps": "60"}, platform="win32")
    assert receives.pyav_wanted({"size": "720p", "fps": "auto"}, platform="win32")
    assert not receives.pyav_wanted({"size": "auto", "fps": "auto"}, platform="win32")
    assert not receives.pyav_wanted({"size": "1080p", "fps": "auto"}, platform="darwin")
    assert not receives.pyav_wanted({"size": "1080p", "fps": "auto", "format": "uncompressed"}, platform="win32")
    assert receives.pyav_wanted({"size": "1080p", "fps": "auto", "format": "mjpg"}, platform="win32")


class Opened:
    def __init__(self, name, size="auto", fps="auto", format="auto"):
        self.name, self.size, self.fps, self.format, self.via = name, size, fps, format, "OpenCV"


def test_a_camera_pyav_cant_read_falls_back_to_opencv_and_says_why(monkeypatch):
    def refuses(name, size, fps):
        raise RuntimeError("the camera sends rawvideo, not MJPG, at 1080p")
    monkeypatch.setattr(receives, "PyavCameraReceiver", refuses)
    monkeypatch.setattr(receives, "CameraReceiver", Opened)
    r = receives.open_camera("HDMI", {"size": "1080p", "fps": "60"}, platform="win32")
    assert isinstance(r, Opened) and (r.size, r.fps) == ("1080p", "60")
    assert r.via == "OpenCV (not PyAV: the camera sends rawvideo, not MJPG, at 1080p)"


def test_a_camera_that_isnt_there_isnt_looked_for_again_with_opencv(monkeypatch):
    def missing(name, size, fps):
        raise LookupError("no camera called 'HDMI'")
    monkeypatch.setattr(receives, "PyavCameraReceiver", missing)
    monkeypatch.setattr(receives, "CameraReceiver", Opened)
    with pytest.raises(LookupError):
        receives.open_camera("HDMI", {"size": "1080p", "fps": "auto"}, platform="win32")


def test_uncompressed_reads_with_opencv_and_gets_its_format(monkeypatch):
    monkeypatch.setattr(receives, "PyavCameraReceiver", lambda *a, **k: pytest.fail("PyAV tried"))
    monkeypatch.setattr(receives, "CameraReceiver", Opened)
    r = receives.open_camera("HDMI", {"size": "1080p", "fps": "auto", "format": "uncompressed"}, platform="win32")
    assert isinstance(r, Opened) and r.format == "uncompressed"


def test_auto_size_reads_with_opencv_as_before(monkeypatch):
    monkeypatch.setattr(receives, "PyavCameraReceiver", lambda *a, **k: pytest.fail("PyAV tried"))
    monkeypatch.setattr(receives, "CameraReceiver", Opened)
    r = receives.open_camera("any", {"size": "auto", "fps": "auto"}, platform="win32")
    assert isinstance(r, Opened) and r.via == "OpenCV"


# --- Frames a second


def test_a_receivers_rate_counts_its_new_frames_in_the_last_second(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(receives.time, "monotonic", lambda: now[0])
    r = receives.Receiver()
    for i in range(25):                                     # 25 a second, 100.00 .. 100.96
        now[0] = 100.0 + i * 0.04
        r._new_frame()
    now[0] = 100.98
    assert r.rate == 25.0
    now[0] = 101.5
    assert r.rate == 12.0                                   # only 100.52 .. 100.96 are in the last second


# --- NVIDIA's decoder (docs/camera-capture.md section 9)


def test_nv12_planes_become_the_same_rgb_as_opencv_decodes(ctx):
    av = pytest.importorskip("av")
    cv2 = pytest.importorskip("cv2")
    w, h = 100, 60
    ok, jpeg = cv2.imencode(".jpg", a_picture(w, h), [cv2.IMWRITE_JPEG_QUALITY, 95])
    frame = av.CodecContext.create("mjpeg", "r").decode(av.Packet(jpeg.tobytes()))[-1]
    nv12 = frame.reformat(format="nv12")
    upload = receives.YuvUpload(ctx)
    try:
        got = np.frombuffer(upload.convert(nv12).read(), np.uint8).reshape(h, w, 4)[..., :3].astype(int)
        yuv = np.frombuffer(upload.convert(frame).read(), np.uint8).reshape(h, w, 4)[..., :3].astype(int)
    finally:
        upload.release()
    want = cv2.cvtColor(cv2.imdecode(jpeg, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB).astype(int)
    assert np.abs(got - want).mean() < 1.5 and np.abs(got - yuv).mean() < 1.0


class Frame:
    def __init__(self, fmt):
        self.format = type("F", (), {"name": fmt})()


class FakeContext:
    def __init__(self, out=None, fails=False):
        self.out, self.fails, self.decoded = out, fails, 0

    def decode(self, packet):
        self.decoded += 1
        if self.fails:
            raise OSError("CUDA error")
        return [Frame(self.out)]


class FakeAv:
    """av.CodecContext.create: hardware contexts as `hardware` says (an exception class to raise,
    or a FakeContext), software ones giving yuvj420p."""
    def __init__(self, hardware):
        self.hardware, self.made = hardware, []
        av = self

        class CodecContext:
            @staticmethod
            def create(name, mode, hwaccel=None):
                if hwaccel is None:
                    c = FakeContext("yuvj420p")
                elif isinstance(av.hardware, type):
                    raise av.hardware("no CUDA device")
                else:
                    c = av.hardware
                av.made.append((hwaccel is not None, c))
                return c
        self.CodecContext = CodecContext


def decoders(av, choice="auto"):
    d = receives.Decoders(av, choice)
    d._hwaccel = lambda: "cuda"
    return d


def test_auto_decodes_on_nvidia_where_there_is_one():
    hw = FakeContext("nv12")
    d = decoders(FakeAv(hw))
    assert d.describe() == "trying NVIDIA"
    decode = d.make()
    assert decode(b"jpeg")[-1].format.name == "nv12"
    assert d.hardware is True and d.describe() == "NVIDIA" and hw.decoded == 1


def test_without_an_nvidia_gpu_it_decodes_in_software_and_says_why():
    av = FakeAv(OSError)
    d = decoders(av)
    assert d.make()(b"jpeg")[-1].format.name == "yuvj420p"
    assert d.describe() == "software (no NVIDIA decoder: no CUDA device)"


def test_a_failing_nvidia_decoder_hands_over_to_software_for_every_decoder():
    hw = FakeContext("nv12", fails=True)
    d = decoders(FakeAv(hw))
    first, second = d.make(), d.make()
    assert first(b"jpeg")[-1].format.name == "yuvj420p"      # this packet, decoded again in software
    assert second(b"jpeg")[-1].format.name == "yuvj420p" and hw.decoded == 1
    assert d.describe() == "software (NVIDIA decoder failed: CUDA error)"


def test_a_device_that_decodes_in_software_anyway_isnt_called_nvidia():
    d = decoders(FakeAv(FakeContext("yuvj420p")))
    assert d.make()(b"jpeg")[-1].format.name == "yuvj420p"
    assert d.hardware is False and "decoded in software" in d.describe()


def test_software_never_tries_nvidia():
    av = FakeAv(FakeContext("nv12"))
    d = decoders(av, "software")
    assert d.make()(b"jpeg")[-1].format.name == "yuvj420p"
    assert [hw for hw, _ in av.made] == [False] and d.describe() == "software"


def nvidia_decoder(av):
    try:
        cuda = av.codec.hwaccel.HWAccel("cuda", allow_software_fallback=False)
        return av.CodecContext.create("mjpeg", "r", hwaccel=cuda)
    except Exception:
        return None


def test_nvidias_decoder_gives_the_same_picture_as_software(ctx):
    av = pytest.importorskip("av")
    cv2 = pytest.importorskip("cv2")
    hw = nvidia_decoder(av)
    w, h = 320, 192
    ok, jpeg = cv2.imencode(".jpg", a_picture(w, h), [cv2.IMWRITE_JPEG_QUALITY, 95])
    try:
        frames = hw.decode(av.Packet(jpeg.tobytes())) if hw else []
    except Exception:
        frames = []
    if not frames or frames[-1].format.name != "nv12":
        pytest.skip("no NVIDIA decoder here")
    sw = av.CodecContext.create("mjpeg", "r").decode(av.Packet(jpeg.tobytes()))[-1]
    upload = receives.YuvUpload(ctx)
    try:
        got = np.frombuffer(upload.convert(frames[-1]).read(), np.uint8).reshape(h, w, 4).astype(int)
        want = np.frombuffer(upload.convert(sw).read(), np.uint8).reshape(h, w, 4).astype(int)
    finally:
        upload.release()
    assert np.abs(got - want).mean() < 1.0 and np.abs(got - want).max() <= 8


def test_a_camera_unplugged_under_pyav_is_lost_and_closes(monkeypatch):
    """#716: the camera's packets ending (DirectShow's error on an unplug) makes the receiver
    `lost`, which Receives closes and opens again later; closing closes its container."""
    av = pytest.importorskip("av")

    class Container:
        closed = False

        class streams:
            video = [type("Stream", (), {"codec_context": type("Codec", (), {"name": "mjpeg"})()})()]

        def demux(self, stream):
            raise OSError("I/O error")
            yield

        def close(self):
            self.closed = True

    container = Container()
    monkeypatch.setattr(receives, "camera_names", lambda: ["HDMI USB Camera"])
    monkeypatch.setattr(av, "open", lambda *a, **k: container)
    receiver = receives.PyavCameraReceiver("HDMI", "1080p", decoder="software")
    deadline = time.monotonic() + 5
    while receiver.lost is None and time.monotonic() < deadline:
        time.sleep(0.01)
    assert receiver.lost == "camera 'HDMI USB Camera' stopped: I/O error"
    receiver.close()
    assert container.closed


def test_a_camera_hung_in_a_read_is_closed_and_free_again_once_the_read_ends(monkeypatch):
    class Container:
        closed = False

        def close(self):
            self.closed = True

    read = threading.Event()

    def packets():
        read.wait(30)
        yield from ()
    receiver = receives.PyavCameraReceiver.__new__(receives.PyavCameraReceiver)
    receiver.source, receiver.container = "Hung", Container()
    receiver.pool = DecodePool(packets(), slow_decoder((0, 0)), workers=1)
    monkeypatch.setattr(receiver.pool, "close", lambda: DecodePool.close(receiver.pool, timeout=0.05))
    receives.CAMERAS.take("Hung", receiver)
    receiver.close()
    assert not receiver.container.closed                        # never under the read
    monkeypatch.setattr(receives.CAMERAS, "WAIT", 0.0)
    with pytest.raises(receives.CameraInUse, match="closing"):
        receives.CAMERAS.take("Hung", object())
    read.set()
    monkeypatch.setattr(receives.CAMERAS, "WAIT", 10.0)
    again = object()
    receives.CAMERAS.take("Hung", again)                        # waits until it is free
    receives.CAMERAS.give_back("Hung", again)
    assert receiver.container.closed
