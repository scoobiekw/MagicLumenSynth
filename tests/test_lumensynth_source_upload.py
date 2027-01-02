"""A source's pictures handed from its thread to the card (lumensynth/source_upload.py): each arrives
whole and never later than it came, whatever the thread is in the middle of; and through the receivers
that use it (receives.ThreadReceiver, PyavCameraReceiver), a scan's taps, a new size, a camera
unplugged and closing included. No camera needed. Skips without an OpenGL 3.3 context."""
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
from lumensynth import source_upload  # noqa: E402
from lumensynth.source_upload import MOST  # noqa: E402
from lumensynth.source_upload import HandOver  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def flat(k, w=64, h=48, c=4):
    return np.full((h, w, c), k, np.uint8)


class Show:
    """Takes a HandOver's pictures as a frame does. `taken`: for each, whether its copy for the card
    was ready, so the frame thread copied nothing."""

    def __init__(self, ctx, handed):
        self.ctx, self.handed, self.texture, self.taken = ctx, handed, None, []

    def take(self):
        """The picture taken, as the card has it, or None."""
        return self._read() if self.handed.take(self.ctx, self._upload) else None

    def _upload(self, picture, buffers):
        h, w, c = picture.arrays[0].shape
        if self.texture is None or self.texture.size != (w, h):
            self.texture = self.ctx.texture((w, h), c, dtype="f1")
        self.texture.write(buffers[0])
        self.taken.append(picture.slot is not None)

    def _read(self):
        w, h = self.texture.size
        return np.frombuffer(self.texture.read(), np.uint8).reshape(h, w, -1)


@pytest.fixture
def show(ctx):
    shows = []

    def make(handed=None):
        shows.append(Show(ctx, handed or HandOver()))
        return shows[-1]
    yield make
    for s in shows:
        assert s.handed.release()
        if s.texture is not None:
            s.texture.release()


@pytest.fixture
def gate(monkeypatch):
    """Holds a source's thread in the middle of its copy, half of it done: (it is there, let it go on)."""
    halfway, go, copyto = threading.Event(), threading.Event(), np.copyto

    def copy(into, a):
        copyto(into[:len(a) // 2], a[:len(a) // 2])
        halfway.set()
        assert go.wait(10)
        copyto(into, a)
    monkeypatch.setattr(source_upload.np, "copyto", copy)
    yield halfway, go
    go.set()


def warm(s, **size):
    """Two pictures taken: from now there is a buffer for the thread to fill."""
    for k in (1, 2):
        s.handed.give([flat(k, **size)])
        assert (s.take() == k).all()


def test_each_picture_reaches_the_card_from_the_buffer_its_thread_filled(show):
    s = show()
    for k in range(1, 30):
        s.handed.give([flat(k)])
        assert (s.take() == k).all()
        assert s.take() is None             # given once
    assert not s.taken[0] and all(s.taken[1:])      # the first has no buffer to go in yet
    assert s.handed.dropped == 0 and s.handed._made <= MOST


def test_pictures_are_whole_and_never_go_back_while_the_thread_gives_them_as_fast_as_it_can(show):
    s, stop, given = show(), threading.Event(), [0]

    def source():
        while not stop.is_set():
            given[0] += 1
            s.handed.give([np.full((360, 640, 4), given[0] % 251, np.uint8)], number=given[0], about=given[0])
    thread = threading.Thread(target=source)
    thread.start()
    last, seen = 0, 0
    try:
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            numbers = []
            def upload(picture, buffers):
                numbers.append(picture.about)
                s._upload(picture, buffers)
            if s.handed.take(s.ctx, upload):
                got = s._read()
                assert (got == numbers[0] % 251).all(), "a torn picture, or another's"
                assert numbers[0] > last
                last, seen = numbers[0], seen + 1
    finally:
        stop.set()
        thread.join()
    assert seen > 20 and any(s.taken) and s.handed._made <= MOST
    s.handed.newest()
    assert s.handed.dropped >= given[0] - seen - 1


def test_a_picture_still_being_copied_is_shown_at_once_whole(show, monkeypatch, request):
    s = show()
    warm(s)
    halfway, go = request.getfixturevalue("gate")
    thread = threading.Thread(target=s.handed.give, args=([flat(3)],))
    thread.start()
    assert halfway.wait(5)
    assert (s.take() == 3).all() and not s.taken[-1]        # it isn't a frame late: copied here, as ever
    go.set()
    thread.join()
    assert s.take() is None                                 # nor shown twice
    s.handed.give([flat(4)])
    assert (s.take() == 4).all()


def test_a_newer_picture_while_an_older_is_copied_wins(show, request):
    s = show()
    warm(s)
    halfway, go = request.getfixturevalue("gate")
    thread = threading.Thread(target=s.handed.give, args=([flat(3)], 3))
    thread.start()
    assert halfway.wait(5)
    s.handed.give([flat(4)], 4)                             # another decoder's: no buffer free, so none copied
    go.set()
    thread.join()
    assert (s.take() == 4).all() and s.take() is None and s.handed.dropped == 1


def test_a_picture_shown_is_freed_by_its_source_not_the_frame(show):
    """Freeing a 1080p picture takes the thread that does it 0.2 ms."""
    s, freed = show(), []

    class Own(np.ndarray):
        def __del__(self):
            if self.base is None:
                freed.append(threading.get_ident())

    def give(k):
        a = Own((48, 64, 4), np.uint8)
        a[:] = k
        s.handed.give([a])
    for k in range(1, 6):
        thread = threading.Thread(target=give, args=(k,))
        thread.start()
        thread.join()
        assert (s.take() == k).all()
    assert len(freed) == 4 and threading.get_ident() not in freed


def test_an_older_picture_than_the_newest_is_dropped(show):
    s = show()
    s.handed.give([flat(5)], 5)
    s.handed.give([flat(4)], 4)
    assert (s.take() == 5).all() and s.handed.dropped == 1
    s.handed.give([flat(3)], 3)
    assert s.take() is None and s.handed.dropped == 2


def test_a_source_that_changes_size_mid_stream_goes_on_whole(show):
    s, k = show(), 0
    for size in ({"w": 64, "h": 48}, {"w": 30, "h": 20}, {"w": 64, "h": 48, "c": 3}, {"w": 128, "h": 96}):
        for _ in range(4):
            k += 1
            s.handed.give([flat(k, **size)])
            got = s.take()
            assert got.shape[:2] == (size["h"], size["w"]) and (got == k).all()
        assert s.taken[-1]                                  # in buffers of the new size
        assert s.handed._made <= MOST


def test_pictures_go_on_where_the_driver_loses_or_maps_no_buffer(show, monkeypatch):
    s = show()
    warm(s)
    unmap = source_upload.Mapping.unmap
    monkeypatch.setattr(source_upload.Mapping, "unmap", lambda self, b: unmap(self, b) and False)
    for k in range(3, 8):
        s.handed.give([flat(k)])
        assert (s.take() == k).all()                        # from its own memory instead
    monkeypatch.undo()
    monkeypatch.setattr(source_upload.Mapping, "map", lambda self, b: None)
    for k in range(8, 20):
        s.handed.give([flat(k)])
        assert (s.take() == k).all()
    assert not s.taken[-1] and s.handed._made <= MOST
    monkeypatch.setattr(source_upload.gl_sync, "functions", lambda protos: None)
    none = show()
    for k in range(1, 12):
        none.handed.give([flat(k)])
        assert (none.take() == k).all()
    assert not any(none.taken) and none.handed._made <= MOST


def test_a_card_that_falls_behind_keeps_no_fence_of_a_buffer_taken_back(show, monkeypatch):
    s = show()
    warm(s)
    class Behind:                                           # no fence is ever passed
        live, n = set(), 0
        def fence(self):
            self.n += 1
            self.live.add(self.n)
            return self.n
        def done(self, sync):
            return sync is None
        def delete(self, sync):
            self.live.discard(sync)
    for slot in s.handed._card:
        s.handed._fences.delete(slot.fence)
        slot.fence = None
    s.handed._fences = Behind()
    for k in range(3, 30):
        s.handed.give([flat(k)])
        assert (s.take() == k).all()
    assert s.handed._made <= MOST and len(Behind.live) <= MOST


def test_pictures_come_back_after_the_card_was_out_of_memory(show, monkeypatch):
    s = show()
    def full(*args):
        raise MemoryError("out of memory")
    with monkeypatch.context() as m:
        m.setattr(source_upload, "Slot", full)
        for k in range(1, 8):
            s.handed.give([flat(k)])
            with pytest.raises(MemoryError):
                s.take()
    for k in range(8, 14):
        s.handed.give([flat(k)])
        assert (s.take() == k).all()
    def broken(picture, buffers):
        raise OSError("upload failed")
    for k in range(14, 24):
        s.handed.give([flat(k)])
        with pytest.raises(OSError):
            s.handed.take(s.ctx, broken)
    s.handed.give([flat(24)])
    assert (s.take() == 24).all() and s.handed._made <= MOST


def test_a_decoder_goes_on_after_a_frame_that_cant_be_handed_over():
    lost, got = threading.Event(), threading.Event()

    def give(number, frame):
        if frame == 1:
            lost.set()
            raise ValueError("no such format")
        got.set()

    def packets():
        yield 1
        lost.wait(5)
        yield 2
    pool = receives.DecodePool(packets(), lambda: lambda packet: [packet], workers=1, give=give)
    try:
        assert got.wait(5) and pool.dropped == 1
    finally:
        pool.close()


def test_let_go_while_its_thread_fills_a_buffer_that_buffer_goes_later(show, request):
    s = show()
    warm(s)
    halfway, go = request.getfixturevalue("gate")
    thread = threading.Thread(target=s.handed.give, args=([flat(3)],))
    thread.start()
    assert halfway.wait(5)
    assert s.handed.release() is False and s.handed._made == 1
    assert s.handed.release() is False                      # the thread still writes to its memory
    go.set()
    thread.join()
    assert s.handed.release() and s.handed._made == 0
    s.handed.give([flat(4)])                                # a reader that stops after it is let go
    assert s.take() is None


# --- through the receivers


class Source(receives.ThreadReceiver):
    swizzle = "BGR1"


class Tap:
    def __init__(self):
        self.got = []

    def put(self, image, swizzle):
        self.got.append((image, swizzle))


def test_a_thread_receiver_shows_its_frames_taps_them_and_holds_the_last(ctx):
    source, tap = Source(), Tap()
    source.taps = (tap,)
    frames = [flat(k, c=3) for k in range(1, 5)]
    textures = []
    for frame in frames:
        source.handed.give([frame])
        textures.append(source.texture(ctx))
    assert source.texture(ctx) is textures[-1] and source.frames == 4 and source.size == (64, 48)
    assert textures[-1].swizzle == "BGR1" and set(textures[-1].read()) == {4}
    source.handed.give([flat(9, c=3)])
    source.feed_taps()                                      # idle: the scan's alone
    assert source.frames == 4 and source.texture(ctx) is textures[-1]
    assert [int(image[0, 0, 0]) for image, _ in tap.got] == [1, 2, 3, 4, 9] and {s for _, s in tap.got} == {"BGR1"}
    assert source.release() and source.size is None


class Yuv:
    """A decoded frame, as PyAV gives it: planes of a flat grey, each row with 4 bytes of padding."""

    class Plane(bytearray):
        pass

    def __init__(self, level, w=32, h=16):
        self.width, self.height, self.color_range, self.colorspace = w, h, 2, 5
        self.format = type("Format", (), {"name": "yuvj420p"})()
        self.planes = []
        for value, pw, ph in ((level, w, h), (128, w // 2, h // 2), (128, w // 2, h // 2)):
            plane = self.Plane(bytes([value]) * ((pw + 4) * ph))
            plane.width, plane.height, plane.line_size = pw, ph, pw + 4
            self.planes.append(plane)


def test_a_camera_read_with_pyav_shows_its_newest_frame_from_its_decoders_buffers(ctx, monkeypatch):
    av = pytest.importorskip("av")
    sent, more, over = [], threading.Condition(), []

    class Container:
        class streams:
            video = [type("Stream", (), {"codec_context": type("Codec", (), {"name": "mjpeg"})()})()]

        def demux(self, stream):
            while not over:
                with more:
                    more.wait_for(lambda: sent or over, 1)
                    packet = sent.pop(0) if sent else None
                if packet is not None:
                    yield type("Packet", (), {"size": 1, "level": packet})()

        def close(self):
            pass

    monkeypatch.setattr(receives, "camera_names", lambda: ["Cam Link"])
    monkeypatch.setattr(av, "open", lambda *a, **k: Container())
    monkeypatch.setattr(receives.Decoders, "make", lambda self: lambda packet: [Yuv(packet.level)])
    receiver = receives.PyavCameraReceiver("Cam Link", "1080p", decoder="software")
    copied = []
    convert = receives.YuvUpload.convert
    monkeypatch.setattr(receives.YuvUpload, "convert", lambda self, frame, buffers=None: copied.append(buffers) or convert(self, frame, buffers))
    try:
        for level in (20, 90, 160, 230):
            with more:
                sent.append(level)
                more.notify()
            frames, deadline = receiver.frames, time.monotonic() + 5
            while receiver.frames == frames and time.monotonic() < deadline:
                texture = receiver.texture(ctx)
            assert receiver.size == (32, 16)
            got = np.frombuffer(texture.read(), np.uint8).reshape(-1, 4)
            assert (abs(got[:, :3].astype(int) - level) <= 1).all() and (got[:, 3] == 255).all()
        assert receiver.dropped == 0 and len(copied) == 4 and all(len(buffers) == 3 for buffers in copied)
    finally:
        over.append(True)
        receiver.close()
        assert receiver.release()


class PluggedCamera:
    """A camera OpenCV reads, at 200 frames a second, each frame's pixels all its level."""
    level = 200

    def __init__(self, index, api):
        self.plugged = True

    def isOpened(self):
        return True

    def set(self, prop, value):
        return True

    def get(self, prop):
        return float(int.from_bytes(b"YUY2", "little"))

    def read(self):
        time.sleep(0.005)
        return (True, np.full((72, 128, 3), self.level, np.uint8)) if self.plugged else (False, None)

    def release(self):
        pass


@pytest.fixture
def camera(monkeypatch):
    """A Camera In's real receiver on a PluggedCamera: (the camera list, the captures opened)."""
    cv2 = pytest.importorskip("cv2")
    names, caps = ["HDMI"], []
    monkeypatch.setattr(receives, "camera_names", lambda: list(names))
    monkeypatch.setattr(receives, "RETRY_AFTER", 0.05)
    monkeypatch.setattr(receives.CameraReceiver, "LOOK_EVERY", 0.05)
    monkeypatch.setattr(cv2, "VideoCapture", lambda i, api: caps.append(PluggedCamera(i, api)) or caps[-1])
    return names, caps


def run_until(host, done, seconds=5):
    deadline = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < deadline, host.status()["sources"]
        host.set_time(time.monotonic())
        host.run_frame()
        time.sleep(0.002)


def patch(*ids, **params):
    return {"format": 3, "instances": [{"id": i, "module": "camera_in", "params": {"device": "HDMI", **params}} for i in ids],
            "wires": []}


def test_a_camera_unplugged_mid_show_comes_back_and_closes_cleanly(ctx, camera):
    names, caps = camera
    with Host((32, 18), ctx=ctx) as host:
        host.load_patch(patch("in1"))
        host.watch(["in1"])
        def status():
            return host.status()["sources"].get("in1", {})
        run_until(host, lambda: status().get("receiving"))
        first = next(iter(host.receives.receivers.values()))
        names.clear()
        caps[0].plugged = False
        run_until(host, lambda: status()["error"] and not host.receives.receivers)
        assert first.handed._made == 0 and not host.receives._leaving      # its buffers went with it
        names.append("HDMI")
        PluggedCamera.level, was = 90, PluggedCamera.level
        try:
            run_until(host, lambda: status().get("receiving") and len(caps) == 2)
            run_until(host, lambda: abs(host.read_output("in1")[9, 16, 0] - (((90 / 255) + 0.055) / 1.055) ** 2.4) < 0.01)
        finally:
            PluggedCamera.level = was
        second = next(iter(host.receives.receivers.values()))
    assert second.handed._made == 0 and not host.receives._leaving and not second._thread.is_alive()


def test_a_camera_taken_out_of_the_patch_while_it_copies_is_let_go_on_the_frame_thread(ctx, camera, monkeypatch):
    frame_thread, elsewhere = threading.get_ident(), []
    release = HandOver.release
    monkeypatch.setattr(HandOver, "release",
                        lambda self: (threading.get_ident() != frame_thread and elsewhere.append(1)) or release(self))
    with Host((32, 18), ctx=ctx) as host:
        for _ in range(5):
            host.load_patch(patch("in1"))
            host.watch(["in1"])
            run_until(host, lambda: host.status()["sources"].get("in1", {}).get("receiving"))
            receiver = next(iter(host.receives.receivers.values()))
            host.load_patch({"format": 3, "instances": [], "wires": []})
            run_until(host, lambda: not host.receives.receivers and not host.receives._leaving)
            assert receiver.handed._made == 0
    assert not elsewhere


class LentFeed(receives.CpuReceiver):
    """As NDI In's receiver: each frame is the library's own memory, which the next overwrites."""
    lent = True

    def __init__(self):
        super().__init__()
        self.memory, self.k = np.zeros((4, 4, 4), np.uint8), 0

    def latest(self):
        self.k += 1
        self.memory[:] = self.k
        return self.memory


def test_a_scan_keeps_copies_of_frames_whose_memory_is_only_lent(ctx):
    feed, tap = LentFeed(), Tap()
    feed.taps = (tap,)
    feed.texture(ctx)
    feed.feed_taps()
    feed.texture(ctx)
    assert [int(image[0, 0, 0]) for image, _ in tap.got] == [1, 2, 3]
    feed.release()
