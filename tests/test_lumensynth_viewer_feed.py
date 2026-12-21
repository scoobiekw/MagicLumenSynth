"""The Viewer feed (MagicLumenSynth, #75, from Prototype #63): Viewer pictures go to the page as raw
RGB bytes over a WebSocket, bottom row first, each at its refresh cap, and the frame thread never
waits on a Viewer: a pane that can't keep up drops frames.

The frame thread is driven by the real live run (live.run_live) on a fake clock, as the Outputs'
pacing tests do; the GPU readback is a stand-in except in the last test, which reads the GPU."""
import json
import os
import socket
import struct
import sys
import threading

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import live  # noqa: E402
from lumensynth import preview  # noqa: E402
from lumensynth.live import to_srgb8  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.viewer_feed import GpuReadback  # noqa: E402
from lumensynth.viewer_feed import ViewerFeed  # noqa: E402
from test_lumensynth_outputs import FakeHost  # noqa: E402
from test_lumensynth_outputs import FakeTime  # noqa: E402


class FakeReadback:
    """Stands in for GpuReadback: a readback asked for on frame n is ready from frame n + 1, and
    its bytes are the frame number. Reading one back on the frame it was asked for would wait on
    the GPU: that costs `stall` seconds on the fake clock."""

    def __init__(self, clock=None, stall=0.1):
        self.clock, self.stall = clock, stall
        self.pending = []           # [(key, size, frame)]
        self.asked = []             # [(frame, key)]
        self.boxes = {}             # key -> the box asked for, each time

    def request(self, graph, sizes, frame):
        for key, (iid, box, port) in sizes.items():
            self.pending.append((key, box, frame))
            self.asked.append((frame, key))
            self.boxes.setdefault(key, []).append(box)

    def ready(self, frame):
        out = []
        for key, (w, h), asked in self.pending:
            if asked >= frame and self.clock is not None:
                self.clock.now += self.stall
            out.append((key, (w, h), bytes([asked % 256]) * (w * h * 3), asked))
        self.pending = []
        return out

    def release(self):
        pass


class Socket:
    """A page's end of the WebSocket as the feed sees it; `block`: sendall waits until it's set."""

    def __init__(self, block=None):
        self.block, self.sent, self.closed = block, [], False

    def sendall(self, data):
        if self.block is not None:
            self.block.wait()
        self.sent.append(bytes(data))

    def recv(self, n):
        return b""

    def close(self):
        self.closed = True


def frames_in(chunks):
    """The binary WebSocket messages in what the feed sent: [(viewer, w, h, frame, rgb bytes)]."""
    data, out, i = b"".join(chunks), [], 0
    while i < len(data):
        b0, b1 = data[i], data[i + 1]
        n, i = b1 & 0x7F, i + 2
        if n == 126:
            n, i = struct.unpack(">H", data[i:i + 2])[0], i + 2
        elif n == 127:
            n, i = struct.unpack(">Q", data[i:i + 8])[0], i + 8
        payload, i = data[i:i + n], i + n
        assert b0 == 0x82                       # one binary frame
        w, h, frame, name = struct.unpack("<4I", payload[:16])
        out.append((payload[16:16 + name].decode(), w, h, frame, payload[16 + name:]))
    return out


VIEWERS = {"viewer1": {"shows": ("flat1", "picture"), "refresh_cap": 15.0},
           "viewer2": {"shows": ("flat2", "picture"), "refresh_cap": 30.0},
           "viewer3": {"shows": ("flat3", "picture"), "refresh_cap": 60.0},
           "hidden": {"shows": ("flat4", "picture"), "refresh_cap": 60.0}}


def offered(feed, viewer):
    """Frames the feed handed a page's sender for a Viewer (sent, or replaced before they were)."""
    return feed.status().get(viewer, {}).get("offered", 0)


def run(monkeypatch, feed, reader, clock, seconds=1.0, fps=60, cost=0.002):
    monkeypatch.setattr(live, "time", clock)
    host = FakeHost(clock, lambda n: cost)
    result = {}

    def go():
        result["run"] = live.run_live(host, seconds=seconds, fps=fps,
                                      before_frame=lambda n: feed.collect(reader, n),
                                      each_frame=lambda n: feed.request(reader, None, VIEWERS, n))
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(10)
    assert not t.is_alive(), "the frame thread waited on a Viewer"
    return result["run"]


def test_each_shown_viewer_gets_frames_at_its_refresh_cap_and_an_unshown_one_none(monkeypatch):
    clock = FakeTime()
    reader = FakeReadback()
    feed = ViewerFeed(fps=60, now=lambda: clock.now)
    client = feed.attach(Socket())
    client.show({"viewer1": (64, 36), "viewer2": (32, 18), "viewer3": (16, 9)})
    run(monkeypatch, feed, reader, clock)
    feed.close()
    counts = {v: offered(feed, v) for v in VIEWERS}
    assert counts["viewer1"] == pytest.approx(15, abs=1)
    assert counts["viewer2"] == pytest.approx(30, abs=1)
    assert counts["viewer3"] == pytest.approx(60, abs=1)
    assert counts["hidden"] == 0
    assert set(reader.boxes["viewer1"]) == {(64, 36)}          # read back at its pane's size


def test_no_viewer_is_sent_faster_than_the_output_rate(monkeypatch):
    clock = FakeTime()
    feed = ViewerFeed(fps=30, now=lambda: clock.now)
    feed.attach(Socket()).show({"viewer3": (16, 9)})
    run(monkeypatch, feed, FakeReadback(), clock, fps=30)
    feed.close()
    assert offered(feed, "viewer3") == pytest.approx(30, abs=1)


def test_file_settings_viewers_fps_caps_every_viewer_under_its_own_cap(monkeypatch):
    """Settings' Viewers fps (12) caps every Viewer whose own refresh cap is higher (15, 60);
    a Viewer whose own cap is lower keeps its own."""
    clock = FakeTime()
    feed = ViewerFeed(fps=60, now=lambda: clock.now, cap=12)
    feed.attach(Socket()).show({"viewer1": (64, 36), "viewer3": (16, 9)})
    run(monkeypatch, feed, FakeReadback(), clock)
    feed.close()
    assert offered(feed, "viewer1") == pytest.approx(12, abs=1)
    assert offered(feed, "viewer3") == pytest.approx(12, abs=1)
    assert feed.rate(5) == 5 and feed.rate(60) == 12


def test_the_frame_thread_never_waits_on_a_viewers_readback_or_send(monkeypatch):
    clock = FakeTime()
    reader = FakeReadback(clock)
    feed = ViewerFeed(fps=60, now=lambda: clock.now)
    stuck = threading.Event()                   # a page that stops reading: its sends never finish
    sock = Socket(block=stuck)
    feed.attach(sock).show({"viewer3": (16, 9)})
    try:
        frames, late = run(monkeypatch, feed, reader, clock)
        assert (frames, late) == (61, 0)        # no stall: no readback was read the frame it was asked
        assert len(reader.asked) == 61          # one a frame, though none got past the first send
        assert feed.status()["viewer3"]["dropped"] > 50       # replaced while the page was stuck
    finally:
        stuck.set()
        feed.close()


def test_readbacks_are_collected_before_the_next_frame_is_drawn(monkeypatch):
    """Mapping a pixel buffer after a frame's passes are queued waits for the driver to finish
    them (#505): each frame's readbacks are collected at the start of the next frame, before its
    draws, and asked for after them."""
    clock = FakeTime()
    monkeypatch.setattr(live, "time", clock)
    events = []

    class Host(FakeHost):
        def run_frame(self):
            super().run_frame()
            events.append(("draw", len(self.starts)))

    class Reader(FakeReadback):
        def ready(self, frame):
            out = super().ready(frame)
            events.extend(("collect", asked, "before", frame) for _, _, _, asked in out)
            return out

        def request(self, graph, sizes, frame):
            super().request(graph, sizes, frame)
            events.append(("ask", frame))

    reader = Reader()
    feed = ViewerFeed(fps=60, now=lambda: clock.now)
    feed.attach(Socket()).show({"viewer3": (16, 9)})
    live.run_live(Host(clock, lambda n: 0.002), seconds=3.5 / 60,
                  before_frame=lambda n: feed.collect(reader, n),
                  each_frame=lambda n: feed.request(reader, None, VIEWERS, n))
    feed.close()
    assert events == [("draw", 1), ("ask", 1),
                      ("collect", 1, "before", 2), ("draw", 2), ("ask", 2),
                      ("collect", 2, "before", 3), ("draw", 3), ("ask", 3),
                      ("collect", 3, "before", 4), ("draw", 4), ("ask", 4)]
    assert offered(feed, "viewer3") == 3


def test_a_page_says_what_it_shows_over_a_websocket_and_gets_raw_frames_bottom_row_first():
    feed, reader = ViewerFeed(fps=60, now=lambda: 0.0), FakeReadback()
    page, server = socket.socketpair()
    try:
        client = feed.attach(server)
        threading.Thread(target=client.serve, daemon=True).start()
        text = json.dumps({"show": {"viewer2": [32, 18]}}).encode()
        mask = b"\x01\x02\x03\x04"                  # a page's frames are masked
        page.sendall(bytes([0x81, 0x80 | len(text)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(text)))
        for _ in range(200):
            if feed.shown():
                break
            threading.Event().wait(0.01)
        assert feed.shown() == {"viewer2": (32, 18)}
        feed.request(reader, None, VIEWERS, 1)      # after frame 1: asks for the readback
        feed.collect(reader, 2)                     # before frame 2: sends it
        page.settimeout(5)
        data = b""
        while len(data) < 4 + 16 + 7 + 32 * 18 * 3:
            data += page.recv(65536)
        [(viewer, w, h, frame, rgb)] = frames_in([data])
        assert (viewer, w, h, frame, rgb) == ("viewer2", 32, 18, 1, b"\x01" * (32 * 18 * 3))
        page.sendall(bytes([0x88, 0x80]) + mask)    # the page closes
        for _ in range(200):
            if not feed.shown():
                break
            threading.Event().wait(0.01)
        assert feed.shown() == {}
    finally:
        page.close()
        feed.close()


def test_the_gpu_readback_is_the_pictures_rows_bottom_row_first_a_frame_later():
    ctx = standalone_context(330)
    modules = [MODULES_DIR, os.path.join(ROOT, "tests", "lumensynth_modules")]
    try:
        with Host((16, 8), ctx=ctx, module_dirs=modules) as host:
            host.load_patch({"instances": [{"id": "speckle1", "module": "speckle"}], "wires": []})
            host.watch(["speckle1"])
            host.set_time(0.0)
            host.run_frame()
            reader = GpuReadback(ctx)
            reader.request(host.graph, {"v": ("speckle1", (16, 8), "picture")}, 1)
            assert reader.ready(1) == []                    # not on the frame it was asked for
            ctx.finish()                                    # the GPU done with it: its fence passed
            [(key, size, data, frame)] = reader.ready(2)
            reader.release()
            want = to_srgb8(host.read_output("speckle1"))[::-1, :, :3]     # bottom row first
            got = np.frombuffer(data, np.uint8).reshape(8, 16, 3)
            assert (key, size, frame) == ("v", (16, 8), 1)
            assert np.abs(got.astype(int) - want).max() <= 1
    finally:
        ctx.release()


def test_readbacks_reuse_their_pixel_buffers_and_keep_a_few_of_each_size():
    """A pixel buffer once read is used again for the next readback of its size (no ctx.buffer
    per readback), and only a few of a few sizes are kept: a pane being resized asks for a new
    size each frame."""
    ctx = standalone_context(330)
    modules = [MODULES_DIR, os.path.join(ROOT, "tests", "lumensynth_modules")]
    try:
        with Host((16, 8), ctx=ctx, module_dirs=modules) as host:
            host.load_patch({"instances": [{"id": "speckle1", "module": "speckle"}], "wires": []})
            host.watch(["speckle1"])
            host.set_time(0.0)
            host.run_frame()
            reader = GpuReadback(ctx)
            sizes = {"v": ("speckle1", (16, 8), "picture")}
            reader.request(host.graph, sizes, 1)
            first = reader.pending[0][2]
            ctx.finish()
            [(_, _, was, _)] = reader.ready(2)
            reader.request(host.graph, sizes, 2)
            assert reader.pending[0][2] is first            # the same buffer, read, used again
            ctx.finish()
            [(_, _, data, _)] = reader.ready(3)
            assert data == was                              # whole again: no frame ran between
            previews = reader.previews
            made = [previews._buffer(64) for _ in range(preview.SPARE + 2)]
            for buf in made:
                previews.give_back(buf)
            assert len(previews.spare[64]) == preview.SPARE   # the rest released
            for n in range(preview.SPARE_SIZES):
                previews.give_back(previews._buffer(100 + n))
            assert len(previews.spare) == preview.SPARE_SIZES and 64 not in previews.spare   # oldest size gone
            reader.release()
            assert previews.spare == {}
    finally:
        ctx.release()


def test_a_page_declaring_more_than_a_control_message_is_closed_unread():
    """Pages only send small control messages: a frame declaring a longer payload closes the
    connection (close code 1009, too big) without the feed reading or buffering it."""
    feed = ViewerFeed(fps=60, now=lambda: 0.0)
    page, server = socket.socketpair()
    try:
        client = feed.attach(server)
        threading.Thread(target=client.serve, daemon=True).start()
        page.sendall(bytes([0x81, 0x80 | 127]) + struct.pack(">Q", 1 << 40) + bytes([1, 2, 3, 4]))
        page.settimeout(5)
        got = b""
        while True:
            try:
                chunk = page.recv(4096)
            except ConnectionResetError:        # Windows resets a socket closed with bytes unread
                break
            if not chunk:
                break
            got += chunk
        assert got[0] == 0x88 and struct.unpack(">H", got[2:4])[0] == 1009     # a close frame: too big
        for _ in range(200):
            if not feed.clients:
                break
            threading.Event().wait(0.01)
        assert feed.clients == []
    finally:
        page.close()
        feed.close()
