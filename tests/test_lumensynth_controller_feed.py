"""The web controller's Viewer pop-out (scoobiekw/MagicLumenSynth#767, controller_feed.py): any
instance, a Group's output or Selected, as JPEG frames over /viewers on the web controller's server,
the pairing code required; nothing done on the frame thread while no page has it open; the page's
pop-out in a headless browser."""
import base64
import io
import json
import os
import socket
import struct
import sys
import threading
import time
import urllib.error
import urllib.request

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from controller_browser import in_a_browser  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import controller_feed  # noqa: E402
from lumensynth import web_controller  # noqa: E402
from lumensynth.controller_feed import SELECTED  # noqa: E402
from lumensynth.controller_feed import ControllerFeed  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.viewer_feed import OPCODE_BINARY  # noqa: E402
from lumensynth.viewer_feed import OPCODE_CLOSE  # noqa: E402
from lumensynth.viewer_feed import OPCODE_TEXT  # noqa: E402
from lumensynth.viewer_feed import GpuReadback  # noqa: E402
from lumensynth.viewer_feed import read_frame  # noqa: E402
from test_lumensynth_viewer_feed import FakeReadback  # noqa: E402
from test_lumensynth_web_controller import CODE  # noqa: E402
from test_lumensynth_web_controller import Page  # noqa: E402
from test_lumensynth_web_controller import page_probe  # noqa: E402

PATCH = {"format": 5, "instances": [
    {"id": "pattern1", "module": "pattern", "name": "Spiral"},
    {"id": "pattern2", "module": "pattern"},
    {"id": "mixer1", "module": "mixer", "name": "Fader"}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["mixer1", "a"]},
              {"from": ["pattern2", "picture"], "to": ["mixer1", "b"]}],
    "groups": [{"id": "side_a", "name": "Side A", "members": ["pattern1"],
                "ports": [{"id": "picture", "dir": "out", "port": ["pattern1", "picture"]}]}]}


# ------------------------------------------------------------ no GL

def test_a_jpeg_is_the_picture_top_row_first():
    w, h = 32, 16
    rows = np.zeros((h, w, 3), np.uint8)
    rows[0] = 255                                   # bottom row first: the first row is the bottom
    data = controller_feed.jpeg(w, h, rows.tobytes())
    got = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"))
    assert got.shape == (h, w, 3)
    assert got[-1].mean() > 200 and got[0].mean() < 30


class Graph:
    def __init__(self, chosen=None):
        self.instances, self.chosen = {}, chosen


class FakeHost:
    def __init__(self, graph):
        self.graph, self.fields, self.lock = graph, {}, threading.RLock()


class Sock:
    def __init__(self):
        self.sent = []

    def sendall(self, data):
        self.sent.append(bytes(data))

    def settimeout(self, t):
        pass

    def setsockopt(self, *a):
        pass

    def shutdown(self, how):
        pass


def test_with_no_page_open_the_frame_thread_does_nothing():
    clock = [0.0]
    feed = ControllerFeed(60, now=lambda: clock[0])
    reader = FakeReadback()
    host = FakeHost(Graph(chosen=("pattern1", "picture")))
    for n in range(120):
        feed.collect(reader, n)
        feed.request(reader, host, n)
        clock[0] += 1 / 60
    assert reader.asked == [] and feed.watched() == []


def test_shown_sources_are_read_back_at_the_pages_rate_and_selected_follows_the_last_preview():
    clock = [0.0]
    feed = ControllerFeed(60, now=lambda: clock[0])
    feed._routes = {}
    feed._looked = (None, -1)
    host = FakeHost(Graph(chosen=("pattern2", "picture")))
    client = feed.attach(Sock(), "peer", CODE)
    try:
        feed._look = lambda host, graph: graph.chosen       # no patch to list: Selected alone
        client.show({SELECTED: [300, 180], "nothing_here": [320, 180]})
        client.set_fps(8)
        reader = FakeReadback()
        for n in range(60):                                 # one second at 60 fps
            feed.collect(reader, n)
            feed.request(reader, host, n)
            clock[0] += 1 / 60
        assert [k for _, k in reader.asked] == [SELECTED] * 8
        assert reader.boxes[SELECTED][0] == (320, 192)          # in steps of SNAP: a texture kept for each
        assert feed.watched() == ["pattern2"]               # it runs while shown
        client.set_fps(1000)
        assert client.fps == controller_feed.MAX_FPS
        client.show({SELECTED: [99999, 5]})
        assert client.tiles == {SELECTED: (controller_feed.MAX_SIDE, controller_feed.SNAP)}
    finally:
        feed.close()
    feed.request(FakeReadback(), host, 61)
    assert feed.watched() == []                             # closed: nothing kept running


# ------------------------------------------------------------ with a Host and the web controller's server

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((64, 36), ctx=ctx) as h:
        h.load_patch(PATCH)
        h.set_time(0.0)
        yield h


@pytest.fixture
def feed():
    return ControllerFeed(60)


@pytest.fixture
def wc(host, feed):
    controller = web_controller.WebController(host, OscServer(host), CODE, title=lambda: "Show", feed=feed)
    assert controller.start(0, bind="127.0.0.1"), controller.error
    yield controller
    controller.stop()


class Viewers(Page):
    """A /viewers page: Page's WebSocket at /viewers; binary frames too."""

    def __init__(self, port, code=CODE, query=""):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET /viewers?k={code}{query} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(1)
            if not chunk:
                break
            head += chunk
        self.status = int(head.split(b" ")[1]) if head else None
        self.buffer = []

    def frame(self, timeout=2.0):
        self.sock.settimeout(timeout)
        try:
            opcode, payload = read_frame(self._recv, most=1 << 24)
        except (socket.timeout, TimeoutError, ConnectionError):
            return None
        if opcode == OPCODE_BINARY:
            w, h, frame, n = struct.unpack("<4I", payload[:16])
            return ("picture", (payload[16:16 + n].decode(), (w, h), payload[16 + n:]))
        if opcode == OPCODE_TEXT:
            return ("text", json.loads(payload))
        if opcode == OPCODE_CLOSE:
            return ("close", struct.unpack(">H", payload[:2])[0])
        return ("other", opcode)


def pump(host, feed, reader, frames, start=0):
    for n in range(start, start + frames):
        feed.collect(reader, n)
        host.watch(feed.watched())
        host.run_frame()
        feed.request(reader, host, n)
        host.ctx.finish()
        time.sleep(1 / 120)


def test_the_page_gets_the_sources_and_jpeg_pictures_of_what_it_shows(host, wc, feed):
    page = Viewers(wc.port)
    reader = GpuReadback(host.ctx)
    try:
        assert page.status == 101
        page.send({"show": {"side_a": [32, 18], SELECTED: [32, 18]}, "fps": 15})
        host.choose_preview("mixer1")
        pictures, told = {}, None
        end = time.monotonic() + 10
        n = 0
        while (len(pictures) < 2 or told is None) and time.monotonic() < end:
            pump(host, feed, reader, 4, n)
            n += 4
            f = page.frame(0.05)
            while f is not None:
                if f[0] == "picture":
                    pictures[f[1][0]] = f[1]
                elif f[0] == "text" and f[1].get("sources"):
                    told = f[1]
                f = page.frame(0.01)
        assert told["sources"][0] == ["side_a", "Side A"]               # Groups first
        assert ["mixer1", "Fader"] in told["sources"] and ["pattern2", "pattern2"] in told["sources"]
        assert told["selected"] == ["mixer1", "Fader"]
        assert set(pictures) == {"side_a", SELECTED}
        for sid, size, data in pictures.values():
            assert size == (64, 36)                             # the canvas's shape, in a 64 x 64 box
            assert Image.open(io.BytesIO(data)).format == "JPEG"
        status = wc.status()["viewers"]
        assert len(status) == 1 and status[0]["frames"] >= 2 and status[0]["kbps"] > 0
    finally:
        page.close()
        reader.release()


def test_the_controller_windows_pictures_take_no_tablets_place(wc):
    # scoobiekw/MagicLumenSynth#906
    pages = [Viewers(wc.port, query="&host=play")] + [Viewers(wc.port) for _ in range(controller_feed.MAX_CLIENTS)]
    try:
        for p in pages:
            assert isinstance(p.until(lambda m: "sources" in m), dict)      # let in: a dict, not ("close", why)
        assert len(wc.status()["viewers"]) == controller_feed.MAX_CLIENTS
        pages.append(Viewers(wc.port))
        assert pages[-1].until(lambda m: False) == ("close", web_controller.CLOSE_FULL)
    finally:
        for p in pages:
            p.close()


def test_viewers_need_the_pairing_code_and_a_new_code_or_stopping_closes_them(host, wc):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{wc.port}/viewers?k=WRONG1", timeout=5)
        raise AssertionError("served without the code")
    except urllib.error.HTTPError as e:
        assert e.code == 403
    page = Viewers(wc.port)
    assert page.status == 101
    wc.set_code("XYZ789")
    assert page.until(lambda m: False) == ("close", web_controller.CLOSE_CODE)
    page.close()
    old = Viewers(wc.port)                                 # a tablet left open with the old code: told so
    assert old.status == 101 and old.until(lambda m: False) == ("close", web_controller.CLOSE_CODE)
    old.close()
    page = Viewers(wc.port, code="XYZ789")
    assert page.status == 101
    wc.stop()
    assert page.until(lambda m: False) == ("close", web_controller.CLOSE_GOING)
    page.close()


@in_a_browser
def test_the_pop_out_shows_pictures_only_while_open_and_remembers_its_tiles(host, wc, feed):
    """The pop-out on the page: closed, no socket; open, its three tiles (Side A, Side B and
    Selected by default) draw the pictures; a tile's source is kept in localStorage."""
    host.choose_preview("mixer1")
    reader = GpuReadback(host.ctx)
    url = f"http://127.0.0.1:{wc.port}/?k={CODE}"
    try:
        with page_probe.Browser(url, size=(1024, 768), gpu=False) as b:
            deadline = time.monotonic() + 30
            while not b.evaluate("!!(window.__lumen && window.__lumen.viewers)"):
                assert time.monotonic() < deadline, "the page never started"
                time.sleep(0.2)
            assert b.evaluate("window.__lumen.viewers.socket") is None and not feed.clients
            b.evaluate("document.getElementById('vbtn').click()")
            drawn = "[...document.querySelectorAll('#viewers .vtile')].map(t => !t.classList.contains('stale'))"
            n, deadline = 0, time.monotonic() + 30
            while b.evaluate(drawn) != [True, False, True]:        # Side B isn't in this patch
                assert time.monotonic() < deadline, b.evaluate(drawn)
                pump(host, feed, reader, 6, n)
                n += 6
            assert b.evaluate("window.__lumen.viewers.pick") == ["side_a", "side_b", SELECTED]
            b.evaluate("""(() => { const s = document.querySelectorAll('#viewers .vtile select')[1];
                s.value = 'pattern2'; s.dispatchEvent(new Event('change')); })()""")
            assert b.evaluate("JSON.parse(localStorage.getItem('lumen.viewers')).tiles") == ["side_a", "pattern2", SELECTED]
            b.evaluate("document.getElementById('vclose').click()")
            deadline = time.monotonic() + 5
            while feed.clients:
                assert time.monotonic() < deadline, "closing the pop-out left its socket open"
                time.sleep(0.05)
    finally:
        reader.release()


@in_a_browser
def test_the_pop_out_toggles_between_three_side_by_side_and_one_large(host, wc, feed):
    """A clear layout toggle, 3 × 1 or 1 large; in 1 large a row of the three sources picks which
    one; tapping a picture still swaps. The choice is this tablet's own, kept over a reload."""
    url = f"http://127.0.0.1:{wc.port}/?k={CODE}"
    shown = "[...document.querySelectorAll('#viewers .vtile')].map(t => t.offsetWidth > 0)"
    on = "['vthree', 'vone'].map(id => document.getElementById(id).classList.contains('on'))"
    with page_probe.Browser(url, size=(1024, 768), gpu=False) as b:
        deadline = time.monotonic() + 30
        while not b.evaluate("!!(window.__lumen && window.__lumen.viewers)"):
            assert time.monotonic() < deadline, "the page never started"
            time.sleep(0.2)
        b.evaluate("document.getElementById('vbtn').click()")
        assert b.evaluate(shown) == [True, True, True] and b.evaluate(on) == [True, False]
        assert b.evaluate("getComputedStyle(document.getElementById('vpick')).display") == "none"
        b.evaluate("document.getElementById('vone').click()")
        assert b.evaluate(shown) == [True, False, False] and b.evaluate(on) == [False, True]
        b.evaluate("document.querySelectorAll('#vpick button')[2].click()")
        assert b.evaluate(shown) == [False, False, True]
        assert b.evaluate("[...document.querySelectorAll('#vpick button')].map(x => x.classList.contains('on'))") \
            == [False, False, True]
        b.evaluate("document.getElementById('vthree').click()")
        assert b.evaluate(shown) == [True, True, True]
        b.evaluate("document.getElementById('vone').click()")          # back to the one last made large
        assert b.evaluate(shown) == [False, False, True]
        b.evaluate("location.reload()")
        time.sleep(1)
        deadline = time.monotonic() + 30
        while not b.evaluate("!!(window.__lumen && window.__lumen.viewers)"):
            assert time.monotonic() < deadline, "the page never started again"
            time.sleep(0.2)
        b.evaluate("document.getElementById('vbtn').click()")
        assert b.evaluate(shown) == [False, False, True] and b.evaluate(on) == [False, True]


@in_a_browser
def test_a_popout_opens_over_the_viewer_and_takes_its_touches(host, wc, feed):
    """The user, 2026-12-25: "Dropdowns draw under viewer". While a popout is open the viewer has a hole
    where it stands, wherever the viewer is dragged; closed, the viewer is whole again."""
    url = f"http://127.0.0.1:{wc.port}/?k={CODE}"
    ready = "!!(window.__lumen && window.__lumen.viewers && document.querySelector('#stage .n.pop'))"
    show = "window.__pop.parentElement.__node.visible = {}"
    find = """(() => { const e = window.__pop = document.querySelector('#stage .n.pop');         // Timing's, on its tab
        for (let el = e.parentElement; el.__node; el = el.parentElement) el.__node.visible = true; })()"""
    later = "new Promise(yes => requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(() => yes({})))))"
    where = "(r => [r.left, r.top, r.right, r.bottom])({}.getBoundingClientRect())"

    def on_top():                       # of the middle of where the two overlap
        p, v = at, b.evaluate(later.format(where.format("document.getElementById('viewers')")))
        x0, y0, x1, y1 = max(p[0], v[0]), max(p[1], v[1]), min(p[2], v[2]), min(p[3], v[3])
        assert x1 - x0 > 60 and y1 - y0 > 60, (p, v)
        return "viewer" if b.evaluate(f"!!document.elementFromPoint({(x0 + x1) / 2}, {(y0 + y1) / 2}).closest('#viewers')") else "popout"

    def drag(dx, dy):
        x, y = b.evaluate("(() => { const r = document.getElementById('vhead').getBoundingClientRect(); return [r.left + 30, r.top + 8]; })()")
        b.drag((x, y), (x + dx, y + dy))
    with page_probe.Browser(url, size=(1024, 768), gpu=False) as b:
        deadline = time.monotonic() + 30
        while not b.evaluate(ready):
            assert time.monotonic() < deadline, "the page never drew a popout"
            time.sleep(0.2)
        b.evaluate("window.__lumen.viewers.setOpen(true)")
        drag(-900, 200)
        b.evaluate(find)
        at = b.evaluate(later.format(where.format("window.__pop")))
        assert on_top() == "popout"
        drag(60, 40)                                                  # moved, the hole stays on the popout
        assert on_top() == "popout"
        b.evaluate(show.format("false"))
        assert on_top() == "viewer" and b.evaluate("document.getElementById('viewers').style.clipPath") == ""
        b.evaluate(show.format("true"))
        assert on_top() == "popout"


@in_a_browser
def test_three_side_by_side_is_dragged_by_its_bar_and_one_large_stays(host, wc, feed):
    """Three side by side covered the Bus router: its bar drags it anywhere on the screen, never off
    it, kept over a reload and a turned screen; two taps on the bar put it back. One large doesn't move."""
    url = f"http://127.0.0.1:{wc.port}/?k={CODE}"

    def box(of="viewers"):
        return b.evaluate(f"(() => {{ const r = document.getElementById('{of}').getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; }})()")

    def opened():
        deadline = time.monotonic() + 30
        while not b.evaluate("!!(window.__lumen && window.__lumen.viewers)"):
            assert time.monotonic() < deadline, "the page never started"
            time.sleep(0.2)
        b.evaluate("window.__lumen.viewers.setOpen(true)")

    def drag(dx, dy):
        x, y = box("vhead")[0] + 30, box("vhead")[1] + 8
        b.drag((x, y), (x + dx, y + dy))

    with page_probe.Browser(url, size=(1024, 768), gpu=False) as b:
        b.call("Emulation.setDeviceMetricsOverride", width=1024, height=768, deviceScaleFactor=1, mobile=False)
        opened()
        home = box()
        drag(-120, 300)
        moved = box()
        assert [m - h for m, h in zip(moved, home)] == pytest.approx([-120, 300, -120, 300], abs=1.5)
        drag(-3000, 3000)                                             # past the corner: held whole on the screen
        left, _top, _right, bottom = box()
        assert left == pytest.approx(6, abs=1) and bottom == pytest.approx(762, abs=1)
        b.evaluate("location.reload()")
        time.sleep(1)
        opened()
        assert box()[0] == pytest.approx(6, abs=1) and box()[3] == pytest.approx(762, abs=1)
        b.call("Emulation.setDeviceMetricsOverride", width=768, height=600, deviceScaleFactor=1, mobile=False)
        time.sleep(0.3)
        assert box()[0] >= 0 and box()[3] <= 600                      # a smaller screen still shows all of it
        b.call("Emulation.setDeviceMetricsOverride", width=1024, height=768, deviceScaleFactor=1, mobile=False)
        time.sleep(0.3)
        b.evaluate("window.__lumen.viewers.setBig(0)")
        large = box()
        assert large[2] - large[0] > 0.9 * 1024                       # so wide that iPadOS blurs down to it if it is fixed
        assert b.evaluate("getComputedStyle(document.getElementById('viewers')).position") == "absolute"
        drag(-60, 200)
        assert box() == large and large[1] == pytest.approx(home[1], abs=1)
        b.evaluate("window.__lumen.viewers.setBig(-1)")
        assert box()[0] == pytest.approx(6, abs=1)                    # back to three: where it was left, and shown
        assert b.evaluate("document.getElementById('viewers').offsetHeight") > 0
        drag(0, 0), drag(0, 0)
        assert box() == pytest.approx(home, abs=1)
