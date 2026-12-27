"""The web controller (scoobiekw/MagicLumenSynth#684, web_controller.py): its server, pairing code,
protocol and feedback, with a real headless Host behind it and little WebSocket clients here
playing the page, on 127.0.0.1; its settings (settings.read_controller) and the QR code of its link
(qr.py, read back with OpenCV's QR detector); and two controllers at 60 messages a second on the
Performance instrument holding the frame rate."""
import base64
import contextlib
import ctypes
import http.client
import io
import json
import os
import re
import socket
import statistics
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import controller_latency  # noqa: E402
import page_probe  # noqa: E402
from controller_browser import in_a_browser  # noqa: E402
from controller_browser import until_true  # noqa: E402
from controller_browser import wait_for_the_layout  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import ethernet  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import pairing  # noqa: E402
from lumensynth import qr  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_serve  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth import web_controller  # noqa: E402
from lumensynth.live import run_live  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402
from lumensynth.served_layout import ServedLayout  # noqa: E402
from lumensynth.viewer_feed import OPCODE_CLOSE  # noqa: E402
from lumensynth.viewer_feed import OPCODE_TEXT  # noqa: E402
from lumensynth.viewer_feed import read_frame  # noqa: E402
from test_lumensynth_osc_load import Frames  # noqa: E402

CODE = "ABC234"
FADE = "/lumensynth/mixer1/crossfade"
MODE = "/lumensynth/mixer1/mode"
PATCH = {"format": 1, "instances": [
    {"id": "pattern1", "module": "pattern"},
    {"id": "pattern2", "module": "pattern"},
    {"id": "mixer1", "module": "mixer", "params": {"quantize": "immediate"}},
    {"id": "ptz1", "module": "ptz", "name": "Stage cam"}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["mixer1", "a"]},
              {"from": ["pattern2", "picture"], "to": ["mixer1", "b"]}],
    "perform": [{"param": ["mixer1", "crossfade"], "name": "Fade"}, {"param": ["mixer1", "mode"]},
                {"param": ["mixer1", "auto"]}]}


# ------------------------------------------------------------ the QR code and the settings (no GL)

def decode(text):
    cv2 = pytest.importorskip("cv2")
    m = qr.matrix(text)
    img = np.full((len(m) + 8, len(m) + 8), 255, np.uint8)
    for y, row in enumerate(m):
        for x, dark in enumerate(row):
            if dark:
                img[y + 4, x + 4] = 0
    img = cv2.resize(img, None, fx=8, fy=8, interpolation=cv2.INTER_NEAREST)
    return cv2.QRCodeDetector().detectAndDecode(img)[0]


@pytest.mark.parametrize("text", ["x", web_controller.controller_url("192.168.1.23", 9110, CODE),
                                  web_controller.controller_url("10.0.0.5", 65535, CODE) + "&" + "y" * 60,  # version 7: version bits
                                  "z" * 213])                                                       # version 10, full
def test_the_qr_code_reads_back_as_its_text(text):
    assert decode(text) == text


def test_a_controller_link_is_a_small_qr_code_and_too_long_a_text_is_refused():
    assert len(qr.matrix(web_controller.controller_url("192.168.100.200", 9110, CODE))) <= 33     # version 4 at most
    with pytest.raises(ValueError, match="too long"):
        qr.matrix("z" * 214)
    svg = qr.svg("x")
    assert svg.startswith("<svg") and 'viewBox="0 0 29 29"' in svg          # 21 modules and the quiet zone


def test_the_controller_is_off_with_a_pairing_code_made_once_and_kept(tmp_path):
    first = settings.read_controller(tmp_path)
    assert first["on"] is False
    assert len(first["code"]) == settings.CONTROLLER_CODE_LENGTH
    assert set(first["code"]) <= set(settings.CONTROLLER_CODE_ALPHABET)
    assert settings.read_controller(tmp_path) == first                      # the Home Screen link still works

    assert settings.write_controller(tmp_path, {"on": True}) == {"on": True, "code": first["code"]}
    assert settings.read_controller(tmp_path) == {"on": True, "code": first["code"]}
    assert settings.write_controller(tmp_path, {"on": True, "editing": True}) == {"on": True, "code": first["code"]}   # Allow editing isn't kept
    assert settings.write_controller(tmp_path, {"on": True, "code": CODE})["code"] == CODE
    assert settings.new_controller_code() != settings.new_controller_code()


@pytest.mark.parametrize("doc, why", [
    ({"on": "yes"}, "on \\(true\\) or off"), ({"code": "abc"}, "pairing code"), ({"code": "ABC23O"}, "pairing code"),
    ({"port": 9110}, "must have"), ([], "must have")])
def test_a_controller_setting_that_wont_do_is_refused(tmp_path, doc, why):
    with pytest.raises(ValueError, match=why):
        settings.write_controller(tmp_path, doc)


def test_a_damaged_controller_file_is_off_with_a_fresh_code(tmp_path):
    (tmp_path / settings.CONTROLLER).write_text('{"on": "maybe"}', encoding="utf-8")
    got = settings.read_controller(tmp_path)
    assert got["on"] is False and len(got["code"]) == settings.CONTROLLER_CODE_LENGTH


def test_messages_of_takes_well_formed_control_messages_alone():
    raw = [["/lumensynth/a/b", [0.5, True, "x"]], ["/lumensynth/sync", []], ["no slash", []], [3, []],
           ["/lumensynth/a/c", [{"x": 1}]], ["/lumensynth/a/d"], "junk"]
    assert web_controller.messages_of(raw) == [("/lumensynth/a/b", [0.5, 1, "x"], None), ("/lumensynth/a/d", [], None)]
    assert web_controller.messages_of({"not": "a list"}) == []
    many = [["/lumensynth/a/b", [i]] for i in range(web_controller.MAX_BATCH + 10)]
    assert len(web_controller.messages_of(many)) == web_controller.MAX_BATCH


def test_the_manifest_starts_at_the_link_code_and_all():
    m = web_controller.manifest(CODE)
    assert m["start_url"] == f"/?k={CODE}" and m["display"] == "standalone" and m["orientation"] == "landscape"


# ------------------------------------------------------------ the server, with a Host

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch(PATCH)
        yield h


@pytest.fixture
def osc(host):
    return OscServer(host)                  # handle_many alone: never started


@pytest.fixture
def wc(host, osc, monkeypatch):
    monkeypatch.setattr(web_controller, "FEEDBACK_HZ", 200)     # quick feedback, for short tests
    controller = web_controller.WebController(host, osc, CODE, title=lambda: "Show")
    assert controller.start(0, bind="127.0.0.1"), controller.error
    yield controller
    controller.stop()


def get(wc, path):
    """(status, body bytes, content type) of a GET."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{wc.port}{path}", timeout=5) as r:
            return r.status, r.read(), r.headers.get("Content-Type")
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers.get("Content-Type")


class Page:
    """A WebSocket client, as the controller page: masked JSON text frames out; frames in."""

    def __init__(self, port, code=CODE, page=None, query=""):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        query = f"k={code}" + (f"&c={page}" if page else "") + query
        self.sock.sendall((f"GET /ws?{query} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(1)
            if not chunk:
                break
            head += chunk
        self.status = int(head.split(b" ")[1]) if head else None
        self.buffer = []

    def send(self, obj):
        payload = json.dumps(obj).encode()
        mask = os.urandom(4)
        n = len(payload)
        head = bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n))
        self.sock.sendall(head + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload)))

    def _recv(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError
            buf += chunk
        return buf

    def frame(self, timeout=2.0):
        """The next frame: ("text", message) or ("close", code); None if none comes in time."""
        self.sock.settimeout(timeout)
        try:
            opcode, payload = read_frame(self._recv, most=1 << 26)     # a layout is a megabyte or so
        except (socket.timeout, TimeoutError, ConnectionError):
            return None
        if opcode == OPCODE_TEXT:
            return ("text", json.loads(payload))
        if opcode == OPCODE_CLOSE:
            return ("close", struct.unpack(">H", payload[:2])[0])
        return ("other", opcode)

    def until(self, test, timeout=3.0):
        """The first message (dict) `test` passes, reading for up to `timeout` s; None if none."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            f = self.frame(max(0.05, end - time.monotonic()))
            if f is None:
                continue
            if f[0] == "close":
                return f
            if f[0] == "text" and test(f[1]):
                return f[1]
        return None

    def close(self):
        self.sock.close()


@pytest.fixture
def page(wc):
    p = Page(wc.port)
    assert p.status == 101
    yield p
    p.close()


def value(host, pid):
    with host.lock:
        return host.graph.instances["mixer1"].values.targets[pid]


def connected(wc, n):
    end = time.monotonic() + 5
    while len(wc.status()["clients"]) != n and time.monotonic() < end:
        time.sleep(0.01)
    return len(wc.status()["clients"]) == n


def test_the_page_its_manifest_and_socket_need_the_pairing_code(wc):
    for path in ("/", "/?k=WRONG1", "/manifest.json", "/ws"):
        status, body, _ = get(wc, path)
        assert status == 403, path
        assert b"QR code" in body
    status, body, kind = get(wc, f"/?k={CODE}")
    assert status == 200 and kind.startswith("text/html")
    assert f'href="/manifest.json?k={CODE}"'.encode() in body                 # Add to Home Screen keeps the code
    assert get(wc, f"/?k={CODE.lower()}")[0] == 200                           # typed in lower case
    status, body, kind = get(wc, f"/manifest.json?k={CODE}")
    assert status == 200 and json.loads(body)["start_url"] == f"/?k={CODE}"
    assert get(wc, f"/api/settings?k={CODE}")[0] == 404                       # nothing of the app's own API
    refused = Page(wc.port, code="WRONG1")
    assert refused.status == 403
    refused.close()


def test_the_home_screens_icon_needs_no_code_and_is_no_guess(wc):
    """Safari asks for the Home Screen's icon without the link's code (#686): it is served, and
    asking for it many times never locks the tablet out."""
    for _ in range(pairing.FAILS + 1):
        for path in ("/icon.png", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"):
            status, body, kind = get(wc, path)
            assert status == 200 and kind == "image/png" and body.startswith(b"\x89PNG"), path
    assert get(wc, f"/?k={CODE}")[0] == 200
    status, body, _ = get(wc, f"/?k={CODE}")
    assert b'rel="apple-touch-icon" href="/icon.png"' in body
    assert web_controller.manifest(CODE)["icons"][0]["src"] == "/icon.png"


@pytest.mark.parametrize("script, sep", [("build_lumensynth.bat", ";"), ("build_lumensynth_mac.sh", ":")])
def test_the_builds_bundle_the_home_screens_icon(script, sep):
    text = (Path(web_controller.__file__).parent.parent / script).read_text(encoding="utf-8")
    assert f'--add-data "lumensynth/web_controller_icon.png{sep}lumensynth"' in text
    assert f'--add-data "lumensynth/controller_page{sep}lumensynth/controller_page"' in text     # the page's scripts


def test_an_address_that_keeps_guessing_is_refused_even_the_right_code(wc, monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(pairing.time, "monotonic", lambda: clock[0])
    for _ in range(pairing.FAILS):
        assert not wc.paired("10.0.0.9", "NOPE22")
    assert not wc.paired("10.0.0.9", CODE)
    assert wc.paired("10.0.0.8", CODE)                                        # another tablet is fine
    clock[0] += pairing.FAIL_WINDOW + 1
    assert wc.paired("10.0.0.9", CODE)


def synced(page, have=None, **more):
    """hello, then the page's sync: the layout and every value it listens on. (layout, values)"""
    hello = page.until(lambda m: "hello" in m)["hello"]
    assert hello["protocol"] == web_controller.PROTOCOL
    page.send({"sync": True, "have": have, "epoch": hello["epoch"], **more})
    lay = page.until(lambda m: "layout" in m) if have is None else None
    full = page.until(lambda m: m.get("full"))
    return (lay["layout"] if lay else None), full["values"]


def nodes(root):
    yield root
    for c in root[5]:
        yield from nodes(c)


def named(root, name):
    return next(n for n in nodes(root) if dict((p[1], p[2]) for p in n[2]).get("name") == name)


def test_the_layout_is_the_touchosc_layout_tree_with_its_scripts_once_each(page, host):
    lay, values = synced(page)
    assert lay["title"] == "Show" and lay["size"] == [1024, 768]
    xml = web_controller.patch_layout(host, "Show")
    root = touchosc_wire.tree(xml)
    unpacked = json.loads(json.dumps(lay["root"]))
    for n in nodes(unpacked):                  # each script an index into "scripts"
        for p in n[2]:
            if p[1] == "script" and isinstance(p[2], int):
                p[2] = lay["scripts"][p[2]]
    assert unpacked == json.loads(json.dumps(root))     # the tree TouchOSC is served
    assert len(lay["scripts"]) == len(set(lay["scripts"]))
    listened = web_controller.listened(root)
    assert FADE + "/norm" in {a for a in values} and set(values) <= set(listened.values())
    assert values[FADE + "/norm"] == [pytest.approx(0.5)]


def test_feedback_sends_what_changes_among_what_the_layout_listens_on(page, host):
    synced(page)
    assert host.apply_control_message(MODE, ["add"])
    changed = page.until(lambda m: "values" in m and MODE in m["values"] and not m.get("full"))
    assert changed["values"][MODE] == ["add"]


def test_a_pages_messages_reach_the_host_as_osc_does(page, host, osc):
    synced(page)
    page.send({"osc": [[FADE + "/norm", [0.25]], [MODE, ["difference"]]]})
    end = time.monotonic() + 3
    while value(host, "mode") != "difference" and time.monotonic() < end:
        time.sleep(0.01)
    assert value(host, "mode") == "difference"
    assert value(host, "crossfade") == pytest.approx(0.25, abs=0.01)
    osc.enabled = False                     # View > OSC input off: the page is refused as OSC is
    page.send({"osc": [[MODE, ["add"]]]})
    page.send({"ping": 1})
    assert page.until(lambda m: "pong" in m)          # handled in order: the message before it is done
    assert value(host, "mode") == "difference"


def test_a_page_is_sent_the_value_again_when_what_it_set_is_refused(page, host, osc):
    """Its control has moved already: it goes back to what is, though that never changed (#941). With
    OSC input off nothing is taken, and its controls stay where they were left, as before."""
    synced(page)
    assert host.apply_control_message(MODE, ["difference"])
    page.until(lambda m: MODE in m.get("values", {}) and not m.get("full"))
    page.send({"osc": [[MODE, ["no such mode"]]]})
    assert page.until(lambda m: MODE in m.get("values", {}) and not m.get("full"))["values"][MODE] == ["difference"]
    osc.enabled = False
    page.send({"osc": [[MODE, ["add"]]]})
    page.send({"ping": 1})
    assert page.until(lambda m: "pong" in m or MODE in m.get("values", {})).get("pong")


def test_a_sync_of_a_page_that_has_the_layout_sends_the_values_alone(wc, page):
    lay, _ = synced(page)
    again = Page(wc.port)
    try:
        hello = again.until(lambda m: "hello" in m)["hello"]
        assert (hello["version"], hello["epoch"]) == (lay["version"], lay["epoch"])
        again.send({"sync": True, "have": lay["version"], "epoch": "another run's"})
        assert "layout" in again.until(lambda m: "layout" in m or m.get("full"))
        again.until(lambda m: m.get("full"))
        again.send({"sync": True, "have": lay["version"], "epoch": lay["epoch"]})
        first = again.until(lambda m: "layout" in m or m.get("full"))
        assert "layout" not in first and FADE + "/norm" in first["values"]
    finally:
        again.close()


def test_a_tab_rows_sync_sends_its_instances_values_alone(page):
    synced(page)
    page.send({"sync": ["Mixer1"]})
    full = page.until(lambda m: m.get("full"))
    assert full["values"] and all(a.lower().startswith("/lumensynth/mixer1/") for a in full["values"])


def test_ping_is_answered_and_the_round_trip_shows_in_the_status(page, wc):
    page.until(lambda m: "hello" in m)
    page.send({"ping": 123.5})
    assert page.until(lambda m: "pong" in m) == {"pong": 123.5}
    page.send({"rtt": 16.25})
    end = time.monotonic() + 3
    while wc.status()["clients"][0]["rtt_ms"] is None and time.monotonic() < end:
        time.sleep(0.01)
    status = wc.status()
    assert status["running"] and status["port"] == wc.port and status["clients"][0]["rtt_ms"] == 16.2
    assert all(u.endswith(f"/?k={CODE}") for u in status["urls"])


def test_a_layout_change_is_sent_to_every_page(host, osc):
    """As touchosc_serve's: a label renamed is an update of that label alone, its text set by a
    script (TouchOSC keeps a control's values by its id, and so does the page); a label added, the
    whole layout again; and every page connected gets them."""
    lay = Layout(layout(label("a", "One"), label("b", "Two")))
    controller = web_controller.WebController(host, osc, CODE, ServedLayout(lay.make, lambda: lay.sig))
    assert controller.start(0, bind="127.0.0.1"), controller.error
    pages = [Page(controller.port), Page(controller.port)]
    try:
        for p in pages:
            first, _ = synced(p)
            assert [n[0] for n in first["root"][5]] == ["a", "b"]
        lay.set(layout(label("a", "One"), label("b", "Deux")))
        for p in pages:
            update = p.until(lambda m: "update" in m, timeout=5)
            assert update is not None, "no update was pushed"
            (node,) = update["update"]["nodes"]
            assert node[0] == "b" and update["update"]["version"] > first["version"]
            script = next(v for k, key, v in node[2] if key == "script")
            assert "Deux" in update["update"]["scripts"][script]          # touchosc_wire.retext
        lay.set(layout(label("a", "One"), label("b", "Deux"), label("c", "Trois")))
        for p in pages:
            whole = p.until(lambda m: "layout" in m, timeout=5)
            assert whole is not None, "no whole layout was pushed"
            assert [n[0] for n in whole["layout"]["root"][5]] == ["a", "b", "c"]
    finally:
        for p in pages:
            p.close()
        controller.stop()



@in_a_browser
def test_a_page_left_open_shows_the_labels_of_the_app_started_again_with_another_patch(host, osc):
    """A page keeps each control's values by its id, a label's text among them, and another patch's
    menu tile has the same id: "Router A" stood on the tile of Cam 1. While it runs the app tells
    which labels changed (touchosc_wire.retext); started again it can't. A text a script or feedback
    gave a label that is still the same one stays."""
    def serving(port, *labels):
        lay = Layout(layout(*labels))
        controller = web_controller.WebController(host, osc, CODE, ServedLayout(lay.make, lambda: lay.sig))
        assert controller.start(port, bind="127.0.0.1"), controller.error
        return controller

    text = "window.__lumen.root.children.map(n => n.values.text).join()"
    controller = serving(0, label("tile", "Router A"), label("same", "One"))
    try:
        port = controller.port
        with page_probe.Browser(f"http://127.0.0.1:{port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
            wait_for_the_layout(b)
            assert b.evaluate(text) == "Router A,One"
            b.evaluate("window.__lumen.root.children[1].values.text = 'set since'")
            controller.stop()
            controller = serving(port, label("tile", "Cam 1"), label("same", "One"), label("new", "PTZ"))
            until_true(b, "window.__lumen.root.children.length === 3", why="the page never took the new layout")
            assert b.evaluate(text) == "Cam 1,set since,PTZ"
    finally:
        controller.stop()


def test_touchosc_and_the_page_get_one_layout_made_once_at_the_same_version(host, osc):
    """#721: the app's one served layout, for both: made once, and the iPad and the page have the same
    version of it."""
    lay = Layout(layout(label("a", "One")))
    made = []
    shared = ServedLayout(lambda: made.append(1) or lay.make(), lambda: lay.sig)
    server = touchosc_serve.TouchOscServer(shared, poll=0.02)
    controller = web_controller.WebController(host, osc, CODE, shared)
    assert server.start(0, "127.0.0.1") and controller.start(0, bind="127.0.0.1")
    page = Page(controller.port)
    sock = socket.create_connection(("127.0.0.1", server.port), timeout=5)
    ipad = touchosc_serve.Connection(sock, b"DEALER", as_server=False)
    try:
        ipad.handshake()
        ipad.send(b"lx", b"17")
        assert ipad.read_message()[2][:1] == b"s"
        first, _ = synced(page)
        assert len(made) == 1 and first["version"] == shared.version
        lay.set(layout(label("a", "Uno")))
        update = page.until(lambda m: "update" in m, timeout=5)
        assert update is not None and update["update"]["version"] == shared.version
        assert len(made) == 2
    finally:
        ipad.close()
        page.close()
        controller.stop()
        server.close()

def label(ident, text):
    return (f"<node ID='{ident}' type='LABEL'><properties>"
            f"<property type='s'><key>name</key><value>{ident}</value></property>"
            "<property type='r'><key>frame</key><value><x>0</x><y>0</y><w>10</w><h>10</h></value></property>"
            "<property type='b'><key>background</key><value>0</value></property>"
            "<property type='c'><key>color</key><value><r>1</r><g>1</g><b>1</b><a>1</a></value></property>"
            "<property type='b'><key>interactive</key><value>0</value></property>"
            "<property type='i'><key>textSize</key><value>14</value></property></properties>"
            f"<values><value><key>text</key><locked>0</locked><lockedDefaultCurrent>0</lockedDefaultCurrent>"
            f"<default>{text}</default><defaultPull>0</defaultPull></value></values><messages/></node>")


def layout(*labels):
    return ("<lexml version='3'><node ID='root' type='GROUP'><properties>"
            "<property type='s'><key>name</key><value>root</value></property>"
            "<property type='r'><key>frame</key><value><x>0</x><y>0</y><w>100</w><h>100</h></value></property>"
            "<property type='b'><key>background</key><value>1</value></property></properties>"
            f"<values/><messages/><children>{''.join(labels)}</children></node></lexml>")


class Layout:
    """What the controller serves: `xml`, made again as `sig` changes."""

    def __init__(self, xml):
        self.xml, self.sig = xml, 0

    def make(self):
        return self.xml

    def set(self, xml):
        self.xml, self.sig = xml, self.sig + 1


def pictured(ident, pictures):
    """A label carrying a THUMB property (served_layout.py): the controller doesn't mind its type."""
    return label(ident, ident).replace("</properties>", f"<property type='s'><key>thumb</key><value>{pictures}</value></property></properties>", 1)


def test_the_pictures_buttons_show_are_versioned_in_feedback_and_served_as_jpegs_for_good(host, osc):
    """#768: the thumbnails the layout's THUMB properties name go to the page as versions
    ({"thumbs"}, with the full sync and whenever one changes), and GET /thumb/<id> serves each as a
    JPEG behind the pairing code, cached for good (a new picture is a new version, a new URL); an
    instance no button shows, or one with no picture yet, is not served."""
    pictures = {"pattern1": (np.full((135, 240, 3), (200, 40, 10), np.uint8), 5)}
    lay = Layout(layout(pictured("a", "1=pattern1 2=pattern2"), label("b", "Two")))
    controller = web_controller.WebController(host, osc, CODE, ServedLayout(lay.make, lambda: lay.sig),
                                              thumb=lambda iid: pictures.get(iid))
    assert controller.start(0, bind="127.0.0.1"), controller.error
    page = Page(controller.port)
    try:
        synced(page)
        v = controller.thumb_version
        assert page.until(lambda m: "thumbs" in m)["thumbs"] == {"pattern1": v(5)}
        assert v(5) != web_controller.WebController(host, osc, CODE).thumb_version(5)   # another run's isn't this one's
        url = f"http://127.0.0.1:{controller.port}/thumb/pattern1?k={CODE}&v={v(5)}"
        with urllib.request.urlopen(url, timeout=5) as r:
            assert r.headers["Content-Type"] == "image/jpeg" and "immutable" in r.headers["Cache-Control"]
            shown = Image.open(io.BytesIO(r.read()))
            assert shown.size == (240, 135) and abs(shown.getpixel((100, 60))[0] - 200) < 8
        with urllib.request.urlopen(url.replace(v(5), v(4)), timeout=5) as r:         # an old version's URL: the
            assert r.headers["Cache-Control"] == "no-store"                         # picture now, never kept under it
        assert get(controller, "/thumb/pattern1?v=5")[0] == 403                   # the pairing code, as ever
        assert get(controller, f"/thumb/pattern2?k={CODE}&v=1")[0] == 404         # no picture yet
        assert get(controller, f"/thumb/mixer1?k={CODE}&v=1")[0] == 404           # no button shows it
        pictures["pattern1"] = (pictures["pattern1"][0], 9)                       # read back again (thumbs.py)
        pictures["pattern2"] = (np.zeros((135, 240, 3), np.uint8), 7)
        assert page.until(lambda m: m.get("thumbs") == {"pattern1": v(9), "pattern2": v(7)}) is not None
        assert get(controller, f"/thumb/pattern2?k={CODE}&v={v(7)}")[0] == 200
    finally:
        page.close()
        controller.stop()


@pytest.mark.parametrize("query", ["&host=1", "&host=play"])         # the layout editor's window, the Controller window (#906)
def test_this_computers_windows_take_no_tablets_place_and_always_get_in(wc, query):
    pages = [Page(wc.port, query=query)] + [Page(wc.port) for _ in range(web_controller.MAX_CLIENTS)]
    try:
        assert all(p.status == 101 for p in pages) and connected(wc, web_controller.MAX_CLIENTS)
        pages.pop(0).close()
        pages.append(Page(wc.port, query=query))
        assert pages[-1].status == 101 and Page(wc.port).status == 503
    finally:
        for p in pages:
            p.close()


def test_a_control_moved_in_the_controller_window_moves_on_a_tablet_and_back(wc, host):
    # scoobiekw/MagicLumenSynth#906
    window, tablet = Page(wc.port, query="&host=play"), Page(wc.port)
    try:
        for p in (window, tablet):
            synced(p)
        for sender, other, x in ((window, tablet, 0.25), (tablet, window, 0.75)):
            sender.send({"osc": [[FADE + "/norm", [x]]]})
            assert other.until(lambda m: FADE + "/norm" in m.get("values", {})
                               and m["values"][FADE + "/norm"][0] == pytest.approx(x, abs=0.01), timeout=10)
            assert value(host, "crossfade") == pytest.approx(x, abs=0.01)
    finally:
        window.close()
        tablet.close()


@pytest.mark.skipif(sys.platform == "darwin", reason="a Mac has no 127.0.0.2")
def test_a_connection_open_from_before_is_refused_once_it_serves_this_computer_alone(wc):
    wc.start(0)                                         # on every network
    port = wc.port
    other = http.client.HTTPConnection("127.0.0.1", port, timeout=5, source_address=("127.0.0.2", 0))       # another computer's
    try:
        other.request("GET", f"/?k={CODE}")
        answer = other.getresponse()
        assert answer.status == 200 and answer.read()
        assert wc.start_alone(port), wc.error
        other.request("GET", f"/?k={CODE}")
        assert other.getresponse().status == 403
        assert get(wc, f"/?k={CODE}")[0] == 200 and wc.status()["running"] is False
    finally:
        other.close()


def test_at_most_max_clients_pages(wc):
    pages = [Page(wc.port) for _ in range(web_controller.MAX_CLIENTS)]
    try:
        assert all(p.status == 101 for p in pages) and connected(wc, web_controller.MAX_CLIENTS)
        extra = Page(wc.port)
        assert extra.status == 503
        extra.close()
        pages.pop().close()
        assert connected(wc, web_controller.MAX_CLIENTS - 1)
        again = Page(wc.port)
        assert again.status == 101
        pages.append(again)
    finally:
        for p in pages:
            p.close()


def test_every_tablet_hears_what_another_plays(wc, host):
    """Several tablets at once (#686), as many as the controller takes: what one plays reaches the
    host and comes back to every other one as feedback."""
    pages = [Page(wc.port) for _ in range(web_controller.MAX_CLIENTS)]
    try:
        for p in pages:
            synced(p)
        for i, player in enumerate(pages):
            x = 0.1 + 0.2 * i
            player.send({"osc": [[FADE + "/norm", [x]]]})
            for other in pages:
                if other is not player:
                    heard = other.until(lambda m: "values" in m and FADE + "/norm" in m["values"]
                                        and m["values"][FADE + "/norm"][0] == pytest.approx(x, abs=0.01))
                    assert isinstance(heard, dict), f"tablet {pages.index(other)} never heard tablet {i}"
    finally:
        for p in pages:
            p.close()


def test_a_page_back_on_a_new_socket_replaces_its_old_one_even_when_full(wc):
    """A tablet whose Wi-Fi dropped comes back on a new socket before the host sees the old one go
    (#686): the old one is closed and the new one takes its place, even with every place taken."""
    pages = [Page(wc.port, page=f"tab{i}") for i in range(web_controller.MAX_CLIENTS)]
    try:
        assert all(p.status == 101 for p in pages) and connected(wc, web_controller.MAX_CLIENTS)
        assert Page(wc.port, page="other").status == 503
        back = Page(wc.port, page="tab0")
        assert back.status == 101
        assert back.until(lambda m: "hello" in m)
        assert pages[0].until(lambda m: False) == ("close", web_controller.CLOSE_REPLACED)
        assert connected(wc, web_controller.MAX_CLIENTS)
        pages[0] = back
    finally:
        for p in pages:
            p.close()


def test_a_latency_probe_is_answered_once_its_frame_has_gone_and_touch_shows_in_the_status(page, wc):
    page.until(lambda m: "hello" in m)
    page.send({"osc": [[FADE + "/norm", [0.25]]], "t": 1234.5})
    shown = page.until(lambda m: "shown" in m)
    assert shown["shown"] == 1234.5 and 0 <= shown["wait"] < 3000
    page.send({"osc": [[FADE + "/norm", [0.5]]]})                      # no "t": no answer
    assert page.until(lambda m: "shown" in m, timeout=0.5) is None
    for ms in (30, 10, 20, True, -1, "9"):                            # the median of the sane ones
        page.send({"touch": ms})
    page.send({"rtt": 5, "awake": True})
    end = time.monotonic() + 3
    while wc.status()["clients"][0]["awake"] is None and time.monotonic() < end:
        time.sleep(0.01)
    client = wc.status()["clients"][0]
    assert client["touch_ms"] == 20 and client["awake"] is True


@contextlib.contextmanager
def frames_at(host, hz):
    """The host as its app runs it: a batch waits for the start of the next frame, `hz` a second."""
    begun, stop = threading.Condition(), threading.Event()

    def run():
        due = time.perf_counter()
        while not stop.is_set():
            due += 1 / hz
            time.sleep(max(0, due - time.perf_counter()))
            with begun:
                begun.notify_all()

    def at_next_frame(fn, wait=1):
        with begun:
            begun.wait(wait)
        return fn()
    thread = threading.Thread(target=run, daemon=True)
    host.at_next_frame = at_next_frame
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        del host.at_next_frame


def test_a_fader_dragged_faster_than_the_frames_never_falls_behind(page, wc, host):
    """The user, 2026-12-25: faders lagged on the iPad, not in TouchOSC. A page sends up to 60 moves a second
    and the host took one a frame, 30 a second: each second of dragging left it a second behind."""
    page.until(lambda m: "hello" in m)
    with frames_at(host, 30):
        start = time.perf_counter()
        for i in range(60):
            time.sleep(max(0, start + i / 60 - time.perf_counter()))
            page.send({"osc": [[FADE + "/norm", [i / 100]]]})
        sent = time.perf_counter()
        page.send({"osc": [[FADE + "/norm", [0.75]]], "t": 1.0})
        shown = page.until(lambda m: "shown" in m, timeout=5)
        behind = time.perf_counter() - sent
        client = wc.clients[0]
    assert shown and behind < 0.4 and shown["wait"] < 400
    assert client.received == 61 and value(host, "crossfade") == pytest.approx(0.75)


def test_a_sync_after_a_move_hears_the_move(page, host):
    """What a page asks for is as its moves before it left it, however many wait for the frame."""
    page.until(lambda m: "hello" in m)
    with frames_at(host, 10):
        for v in (0.1, 0.2, 0.3, 0.6):
            page.send({"osc": [[FADE + "/norm", [v]]]})
        page.send({"sync": [FADE.split("/")[2]]})
        full = page.until(lambda m: m.get("full") and "values" in m, timeout=5)
    assert full["values"][FADE + "/norm"] == [pytest.approx(0.6)]


def test_moves_waiting_for_a_frame_still_land_once_their_page_is_gone(wc, host):
    """They are read as they come, not one a frame: what a closed socket hadn't been read of is lost."""
    p = Page(wc.port)
    p.until(lambda m: "hello" in m)
    client = wc.clients[0]
    with frames_at(host, 1):
        for v in (0.1, 0.2, 0.9):
            p.send({"osc": [[FADE + "/norm", [v]]]})
        end = time.monotonic() + 0.9
        while client.received < 3 and time.monotonic() < end:
            time.sleep(0.005)
        assert client.received == 3             # all of them, within a frame
        p.close()
        end = time.monotonic() + 3
        while value(host, "crossfade") != pytest.approx(0.9) and time.monotonic() < end:
            time.sleep(0.02)
    assert value(host, "crossfade") == pytest.approx(0.9)


def test_a_slow_touch_is_logged_with_where_its_time_went(page, wc, caplog):
    """The user, 2026-12-25: a fader lags now and then on the iPad. Each slow one leaves a line, one at
    most every SLOW_EVERY seconds; a quick one, or one that doesn't say where its time went, leaves none."""
    page.until(lambda m: "hello" in m)
    with caplog.at_level("INFO", logger="lumensynth.web_controller"):
        for msg in ({"touch": 30, "spent": [5, 10, 20]}, {"touch": 400}, {"touch": 400, "spent": [1, "x", 3]},
                    {"touch": 212, "spent": [8, 380, 14]}, {"touch": 500, "spent": [480, 10, 15]}):
            page.send(msg)
        page.send({"rtt": 5, "awake": True})
        end = time.monotonic() + 3
        while wc.status()["clients"][0]["awake"] is None and time.monotonic() < end:
            time.sleep(0.01)
    said = [r.getMessage() for r in caplog.records if "slow touch" in r.getMessage()]
    assert len(said) == 1 and "212 ms to Output (its page 8 ms, the network there and back 380 ms, the app 14 ms)" in said[0]


def test_a_new_code_closes_the_pages_paired_with_the_old_one(wc, page):
    page.until(lambda m: "hello" in m)
    wc.set_code("XYZ789")
    assert page.until(lambda m: False) == ("close", web_controller.CLOSE_CODE)
    assert get(wc, f"/?k={CODE}")[0] == 403 and get(wc, "/?k=XYZ789")[0] == 200


def test_a_page_left_open_with_the_old_code_is_told_so_and_never_locks_its_tablet_out(wc):
    wc.set_code("XYZ789")
    for _ in range(pairing.FAILS + 5):         # a backgrounded tab, reconnecting again and again
        old = Page(wc.port, code=CODE)
        assert old.status == 101 and old.until(lambda m: False) == ("close", web_controller.CLOSE_CODE)
        old.close()
    assert wc.paired("127.0.0.1", "XYZ789")            # the new code still works from the same address


def test_stopping_closes_every_page_and_starting_again_serves(wc, page):
    page.until(lambda m: "hello" in m)
    port = wc.port
    wc.stop()
    assert page.until(lambda m: False) == ("close", web_controller.CLOSE_GOING)
    assert wc.status() == {"running": False, "port": None, "error": "", "urls": [], "clients": []}
    assert wc.start(port, bind="127.0.0.1"), wc.error
    assert get(wc, f"/?k={CODE}")[0] == 200


def test_a_port_taken_says_so(host, osc):
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen()
        controller = web_controller.WebController(host, osc, CODE)
        assert not controller.start(held.getsockname()[1], bind="127.0.0.1")
        assert "Can't serve the web controller" in controller.status()["error"]
        controller.stop()
        assert controller.status()["error"] == ""


@pytest.mark.timing
def test_a_touch_is_on_the_output_within_two_frames(host, osc, wc):
    """Touch to Output (#686): from a page's message leaving it to the end of the frame that drew it
    (the frame then goes to the Output at its present), with the frames running at 60 fps. The
    message waits for the next frame's start (Host.at_next_frame), so at most a frame and that
    frame's work; the network's one way on top is what tools/controller_latency.py measures on the
    show's Wi-Fi."""
    applied, frames, stop = [], [], threading.Event()
    real = osc.handle_many

    def handle_many(messages):
        applied.append(time.perf_counter())
        return real(messages)

    class Meter:
        def add(self, began, end):
            frames.append((began, end))

    osc.handle_many = handle_many
    loop = threading.Thread(target=run_live, args=(host,), kwargs=dict(fps=60, stop=stop, meter=Meter()))
    loop.start()
    page = Page(wc.port)
    took = []
    try:
        synced(page)
        time.sleep(0.5)
        for i in range(30):
            n = len(applied)
            sent = time.perf_counter()
            page.send({"osc": [[FADE + "/norm", [0.2 + 0.02 * i]]]})
            end = time.monotonic() + 2
            while len(applied) == n and time.monotonic() < end:
                time.sleep(0.001)
            assert len(applied) > n, "the message never reached a frame"
            while not any(e >= applied[n] for b, e in frames) and time.monotonic() < end:
                time.sleep(0.001)
            took.append(min(e for b, e in frames if e >= applied[n]) - sent)
            time.sleep(0.023 + 0.007 * (i % 3))         # off the frames' beat, so the waits differ
    finally:
        page.close()
        stop.set()
        loop.join(10)
        osc.handle_many = real
    ms = sorted(t * 1000 for t in took)
    summary = f"touch to Output {statistics.median(ms):.1f} ms median, {ms[-1]:.1f} ms at most"
    print(summary)
    assert ms[-1] < 2 * 1000 / 60, summary


def test_the_latency_tool_moves_a_control_times_it_and_puts_it_back(wc, host, capsys):
    before, stop = value(host, "crossfade"), threading.Event()
    runner = threading.Thread(target=run_live, args=(host,), kwargs=dict(fps=60, stop=stop))
    runner.start()                                  # frames, to apply what it plays
    try:
        controller_latency.main([f"http://127.0.0.1:{wc.port}/?k={CODE}", "--address", FADE + "/norm", "--count", "5"])
        time.sleep(0.2)                             # the last message, putting it back, applied
    finally:
        stop.set()
        runner.join(10)
    out = capsys.readouterr().out
    assert "ping" in out and "played" in out and "touch to Output" in out, out
    assert value(host, "crossfade") == pytest.approx(before, abs=0.01)


# ------------------------------------------------------------ two controllers on the Performance instrument

@pytest.mark.timing
def test_two_controllers_at_60_messages_a_second_hold_the_frame_rate(ctx):
    """A main tablet and a backup, each sending 60 messages a second over its WebSocket (the
    crossfader and a fader) with every value their layout listens on fed back, on the Performance
    instrument running at 60 fps: no more frames late than without them (P0, #682, measured no
    measurable frame work on a real canvas at 1080p60)."""
    def no_senders(system, name):
        raise Unavailable("the tests send nothing")

    def no_devices(system, name, options, receives):
        raise LookupError(f"no {system} source in the tests")

    with Host((96, 54), ctx=ctx, senders=no_senders, receivers=no_devices) as host:
        host.load_patch(bundled.read("Performance instrument: two sides, a crossfader and mirrors"))
        host.run_frame()
        controller = web_controller.WebController(host, OscServer(host), CODE)
        assert controller.start(0, bind="127.0.0.1"), controller.error
        fade = "/lumensynth/crossfader/crossfade"
        pages = [Page(controller.port), Page(controller.port)]
        frames = Frames(host)
        try:
            for p in pages:
                synced(p)
            time.sleep(1.0)                               # settle, then a quiet spell to compare with
            t0 = time.perf_counter()
            time.sleep(2.0)
            t1 = time.perf_counter()
            start, n = time.perf_counter(), 0
            while (now := time.perf_counter()) - start < 3.0:
                x = 0.05 + 0.9 * ((now - start) % 1.5) / 1.5
                pages[0].send({"osc": [[fade + "/norm", [x]]]})
                pages[1].send({"osc": [[fade + "/norm", [1 - x]]]})
                n += 1
                time.sleep(max(0.0, start + n / 60 - time.perf_counter()))
            t2 = time.perf_counter()
            fed = controller.feedback_frames
        finally:
            frames.close()
            for p in pages:
                p.close()
            controller.stop()
    quiet, busy = frames.late(t0, t1) * 3 / 2, frames.late(t1, t2)     # per 3 s
    assert busy <= quiet + 3, f"{busy} frames late with two controllers playing, {quiet} without"
    counted = len([t for t in frames.starts if t1 <= t <= t2]) / (t2 - t1)
    assert counted >= 55, f"{counted:.1f} fps with two controllers playing"
    assert fed > 30                                   # feedback went out the while


def test_every_lua_script_of_the_touchosc_layout_has_its_port_on_the_page():

    html = page_source.controller_text()
    table = html[html.index("const MARKERS = ["):]
    table = table[:table.index("];")]
    markers = {name: json.loads(f'"{mark}"') for name, mark in re.findall(r'\["(\w+)", "((?:[^"\\]|\\.)*)"\]', table)}
    ported = set(re.findall(r"^B\.(\w+) =", html, re.M))
    scripts = {n[:-len("_SCRIPT")]: v for n, v in vars(touchosc_export).items()
               if n.endswith("_SCRIPT") and isinstance(v, str)}
    assert scripts
    for name, text in scripts.items():
        assert name in ported, f"no port of {name}_SCRIPT"
        if name != "XY_SOURCE":                         # NEST_BUTTON's, told apart by its Back
            assert name in markers and markers[name] in text, f"no marker of {name}_SCRIPT"
    assert markers["TEXT"] in touchosc_wire.text_script("x")



@in_a_browser
def test_a_touched_control_keeps_the_hands_value_and_settles_on_the_hosts_after_release(wc, host, page):
    """TouchOSC's way: the host's values don't move a control while a finger is on it (a drag
    bounced in Safari when they did); after release the page asks for its instance's values once and
    lands on the host's."""
    synced(page)
    with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        fader = f"""(() => {{ const L = window.__lumen; let f = null;
            const walk = n => {{ if (!f && n.type === "FADER" && n.messages.OSC.some(m => m.receive
                                     && m.address.toLowerCase().startsWith("{FADE}"))) f = n;
                                n.children.forEach(walk); }};
            if (L && L.root) walk(L.root); return f; }})()"""
        x = f"{fader}.values.x"
        until_true(b, f"!!{fader} && !!document.body && document.body.className === 'on'", why="the page never drew the layout")
        b.evaluate(f"{fader}.set('touch', true, 'touch')")
        b.evaluate(f"{fader}.set('x', 0.2, 'touch')")
        time.sleep(0.5)
        page.send({"osc": [[FADE + "/norm", [0.9]]]})             # another controller, while the finger stays
        end = time.monotonic() + 3
        while value(host, "crossfade") != pytest.approx(0.9, abs=0.01) and time.monotonic() < end:
            time.sleep(0.01)
        time.sleep(0.5)                                          # its feedback reached the page
        assert b.evaluate(x) == pytest.approx(0.2, abs=0.01)
        b.evaluate(f"(() => {{ const f = {fader}; f.set('touch', false, 'touch'); window.__lumen.settle(f); }})()")
        end = time.monotonic() + 5
        while b.evaluate(x) != pytest.approx(0.9, abs=0.01):
            assert time.monotonic() < end, f"never settled on the host's value: {b.evaluate(x)}"
            time.sleep(0.05)


@in_a_browser
def test_no_drag_scrolls_the_page_and_the_layout_fits_whats_seen(wc, page):
    """Chrome on the iPad (scoobiekw/MagicLumenSynth#711): a drag never pulls to refresh or scrolls the
    page (the document cancels every touchmove; controls play on pointer events), and the layout is
    scaled to the visual viewport, so a shorter one (Chrome's toolbar showing) still shows it whole."""
    synced(page)
    with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 600), gpu=False) as b:
        wait_for_the_layout(b)
        assert b.evaluate("""(() => { const e = new Event("touchmove", {bubbles: true, cancelable: true});
            document.querySelector("#stage .n.i").dispatchEvent(e); return e.defaultPrevented; })()""")
        css = b.evaluate("""(() => { const s = getComputedStyle(document.body);
            return [s.touchAction, s.overscrollBehaviorY]; })()""")
        assert css == ["none", "none"]
        r = b.evaluate("""(() => { const r = document.getElementById("stage").getBoundingClientRect(),
            v = window.visualViewport; return [r.top, r.bottom, r.left, r.right, v.height, v.width]; })()""")
        top, bottom, left, right, vh, vw = r
        assert 0 <= top and bottom <= vh + 0.5 and 0 <= left and right <= vw + 0.5, r
        assert bottom - top == pytest.approx(min(vh, vw * 768 / 1024), abs=1), "the layout doesn't fill what's seen"


def stage_fits(b, deadline=3.0):
    """The stage inside the visible area and filling it one way, as fit() scales it; waits out a rotation."""
    end = time.monotonic() + deadline
    while True:
        r = b.evaluate("""(() => { const r = document.getElementById("stage").getBoundingClientRect(),
            v = window.visualViewport; return [r.top, r.bottom, r.left, r.right, v.height, v.width]; })()""")
        top, bottom, left, right, vh, vw = r
        k = min(vh / 768, vw / 1024)
        if (-0.5 <= top and bottom <= vh + 0.5 and -0.5 <= left and right <= vw + 0.5
                and abs((bottom - top) - 768 * k) <= 1 and abs((right - left) - 1024 * k) <= 1):
            return r
        assert time.monotonic() < end, f"the layout doesn't fit what's seen: {r}"
        time.sleep(0.1)



# How the iPad turns, which desktop Edge doesn't: the page hears a rotation's resize while the sizes are
# still the old orientation's, and nothing after it. The page's own resize and orientation listeners are
# held here and fired once, by turn() below, just before the new size lands.
IPAD_TURNS = """(() => {
    const held = [], add = EventTarget.prototype.addEventListener;
    const quiet = (t, type) => (t === window && ["resize", "orientationchange"].includes(type))
        || (window.visualViewport && t === window.visualViewport && type === "resize")
        || (window.screen && t === screen.orientation && type === "change");
    EventTarget.prototype.addEventListener = function (type, fn, opts) {
        if (quiet(this, type)) { held.push(fn); return; }
        return add.call(this, type, fn, opts);
    };
    window.__ipadTurn = () => { for (const fn of held) fn(new Event("resize")); };
})()"""


@in_a_browser
def test_the_layout_fits_after_the_tablet_turns_and_turns_back(wc, page):
    """iPad: turned to portrait the layout fits the narrower screen, and turned back it fills the
    landscape one again. It stayed broken when the page fitted the rotation's one resize, which iOS
    sends with the old orientation's sizes, and never again."""
    synced(page)
    with page_probe.Browser("about:blank", size=(1024, 768), gpu=False) as b:
        b.call("Page.enable")
        b.call("Page.addScriptToEvaluateOnNewDocument", source=IPAD_TURNS)
        b.call("Emulation.setDeviceMetricsOverride", width=1024, height=768, deviceScaleFactor=2, mobile=True,
               screenOrientation={"type": "landscapePrimary", "angle": 0})
        b.call("Page.navigate", url=f"http://127.0.0.1:{wc.port}/?k={CODE}")
        wait_for_the_layout(b)
        stage_fits(b)
        for w, h, kind in [(768, 1024, "portraitPrimary"), (1024, 768, "landscapePrimary"),
                           (768, 1024, "portraitPrimary"), (1024, 768, "landscapePrimary")]:
            b.evaluate("window.__ipadTurn()")
            b.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=2, mobile=True,
                   screenOrientation={"type": kind, "angle": 0 if kind.startswith("landscape") else 90})
            top, bottom, left, right, vh, vw = stage_fits(b)
            assert (vw, vh) == (w, h)


@in_a_browser
def test_on_a_tablet_the_layout_widens_into_its_side_margins(wc, page, caplog):
    """The status bar and the bottom edge left the 4:3 layout a margin each side on a 4:3 iPad. On a touch
    screen it widens to fill them, by 15 % at most; with a mouse it keeps its shape. The page tells
    the host's log how its screen is laid out, once."""
    synced(page)
    caplog.set_level("INFO", logger="lumensynth.web_controller")
    with page_probe.Browser("about:blank", size=(1024, 768), gpu=False) as b:
        b.call("Emulation.setTouchEmulationEnabled", enabled=True)
        b.call("Emulation.setDeviceMetricsOverride", width=1024, height=768, deviceScaleFactor=1, mobile=True)
        b.call("Page.navigate", url=f"http://127.0.0.1:{wc.port}/?k={CODE}")
        wait_for_the_layout(b)
        assert b.evaluate("matchMedia('(pointer: coarse)').matches")
        box = "(() => { const r = document.getElementById('stage').getBoundingClientRect(); return [r.left, r.right, r.width / 1024, r.height / 768]; })()"

        def sized(w, h):
            b.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=True)
            time.sleep(1.3)
            return b.evaluate(box)

        left, right, kx, ky = sized(1024, 700)
        assert (left, right) == pytest.approx((0, 1024), abs=1) and 1 < kx / ky < 1.15
        left, right, kx, ky = sized(1400, 700)                        # wide: as far as it may, in the middle
        assert kx / ky == pytest.approx(1.15, abs=0.002) and left == pytest.approx(1400 - right, abs=1) and left > 100
        _left, _right, kx, ky = sized(768, 1024)
        assert kx == pytest.approx(ky, abs=0.002)
        b.call("Emulation.setTouchEmulationEnabled", enabled=False)
        _left, _right, kx, ky = sized(1400, 700)
        assert kx == pytest.approx(ky, abs=0.002)
        deadline = time.monotonic() + 5
        while not (said := [r.getMessage() for r in caplog.records if " screen: " in r.getMessage()]):
            assert time.monotonic() < deadline, "the page never said how its screen is"
            time.sleep(0.1)
        assert len(said) == 1 and "display [" in said[0] and "layout [" in said[0]


@in_a_browser
def test_over_that_strip_the_instruments_own_empty_foot_goes_below_the_page(ctx):
    """The maintainer's iPad, 1080 x 778 of 810: the crossfader's row ends at the page's foot, and all of
    it shows; a control standing in the layout's foot (an edited page's) keeps the whole layout in."""
    with Host((8, 6), ctx=ctx) as host:
        host.load_patch(bundled.read("Performance instrument: two sides, a crossfader and mirrors"))
        controller = web_controller.WebController(host, OscServer(host), CODE)
        assert controller.start(0, bind="127.0.0.1"), controller.error
        try:
            with page_probe.Browser("about:blank", size=(1080, 810), gpu=False) as b:
                b.call("Emulation.setTouchEmulationEnabled", enabled=True)
                b.call("Emulation.setDeviceMetricsOverride", width=1080, height=778, screenWidth=810, screenHeight=1080, deviceScaleFactor=1, mobile=True)
                b.call("Page.enable")
                b.call("Page.addScriptToEvaluateOnNewDocument", source="Object.defineProperty(navigator, 'standalone', {value: true})")
                b.call("Page.navigate", url=f"http://127.0.0.1:{controller.port}/?k={CODE}")
                wait_for_the_layout(b)
                fade = "[...document.querySelectorAll('.n.i')].filter(e => e.offsetParent).map(e => e.getBoundingClientRect()).filter(r => r.width < 1000).map(r => r.bottom)"
                assert 776 < b.evaluate(f"Math.max(...{fade})") <= 778.5
                b.evaluate("""(() => { const f = (c, y) => { const at = y + c.frame.y; if (c.type === "FADER" && at + c.frame.h === 748) c.frame.y += 20; c.children.forEach(n => f(n, at)); };
                    f(__lumen.root, 0); window.dispatchEvent(new Event("resize")); })()""")
                time.sleep(1.2)
                assert b.evaluate("document.getElementById('stage').getBoundingClientRect().bottom") <= 778.5
        finally:
            controller.stop()


@in_a_browser
def test_a_page_left_open_over_an_update_loads_the_new_one_once(wc, page, monkeypatch):
    """The user, 2026-12-24: the iPad kept its page in memory and ran the old one against a new build. A dropped
    connection to the same build never reloads it: that would blank a controller mid-show."""
    synced(page)
    with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)

        def reconnected():
            """Drop the page's connection; whether the page that comes back is a new one."""
            b.evaluate("window.stayed = true")
            for client in list(wc.clients):
                web_controller._close(client, web_controller.CLOSE_REPLACED)
            time.sleep(2.5)
            wait_for_the_layout(b)
            return not b.evaluate("window.stayed === true")

        assert reconnected() is False                                  # the same build
        build = page_source.controller_build
        monkeypatch.setattr(page_source, "controller_build", lambda text=None: "updated")
        assert reconnected() is True
        assert reconnected() is False                                  # now it is that build
        monkeypatch.setattr(page_source, "controller_build", lambda text=None: build() if text else "another")
        assert reconnected() is True                                   # served a page that never matches: once only
        assert reconnected() is False


@in_a_browser
@pytest.mark.parametrize("home, screen, window, below", [
    (True, (810, 1080), (1080, 778), 0),        # the maintainer's iPad: 32 empty under the page already
    (True, (810, 1080), (810, 1048), 0),        # upright
    (True, (810, 1080), (1080, 810), 20),       # a page as tall as the screen keeps its room
    (True, (810, 1080), (1080, 798), 8),        # a strip smaller than the room: the rest of it
    (True, (810, 1080), (760, 720), 20),        # in a window: not the screen's edge
    (False, (810, 1080), (1080, 778), 20),      # in a browser's tab
])
def test_the_strip_ipados_leaves_under_a_home_screen_page_stands_in_for_the_room_at_the_edge(wc, page, home, screen, window, below):
    synced(page)
    with page_probe.Browser("about:blank", size=(1080, 810), gpu=False) as b:
        b.call("Emulation.setTouchEmulationEnabled", enabled=True)
        b.call("Emulation.setDeviceMetricsOverride", width=window[0], height=window[1], screenWidth=screen[0], screenHeight=screen[1],
               deviceScaleFactor=1, mobile=True)
        b.call("Page.enable")
        if home:
            b.call("Page.addScriptToEvaluateOnNewDocument", source="Object.defineProperty(navigator, 'standalone', {value: true})")
        b.call("Page.navigate", url=f"http://127.0.0.1:{wc.port}/?k={CODE}")
        wait_for_the_layout(b)
        assert b.evaluate("[screen.width, screen.height, innerWidth, innerHeight]") == [*screen, *window]
        room, stage, k = b.evaluate("(() => { const at = id => document.getElementById(id).getBoundingClientRect(); return [at('screen').bottom, at('stage').bottom, at('stage').height / 768]; })()")
        assert window[1] - room == pytest.approx(below, abs=0.5)
        if below:
            assert stage <= room + 0.5
        else:                                                         # and the layout's own empty foot goes below it
            foot = stage - touchosc_export.CLEAR * k
            assert foot <= room + 0.5 and (window[1] > window[0] or foot == pytest.approx(room, abs=1))
            lowest = b.evaluate("Math.max(...[...document.querySelectorAll('.n.i')].filter(e => e.offsetParent).map(e => e.getBoundingClientRect().bottom))")
            assert lowest <= room + 0.5                                # no control is cut off


@in_a_browser
def test_a_faders_ends_read_full_0_and_1_and_the_handle_stays_under_the_finger(ctx):
    """The user, 2026-12-24: "Many are short throw, but it needs to be able to read 0 or 1 fully". Half a
    handle at each end of a fader is 0 or 1, the middle stays the middle, and between them the value runs
    on with no jump, tall or short, whichever way it is turned. The crossfader has its own ends (the Mixer's)."""
    with Host((8, 6), ctx=ctx) as host:
        host.load_patch(bundled.read("Performance instrument: two sides, a crossfader and mirrors"))
        controller = web_controller.WebController(host, OscServer(host), CODE)
        assert controller.start(0, bind="127.0.0.1"), controller.error
        try:
            with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
                wait_for_the_layout(b)
                got = b.evaluate("""(() => {
                    const all = []; const each = n => { all.push(n); n.children.forEach(each); }; each(__lumen.root);
                    const faders = all.filter(n => n.type === "FADER" && n.interactive && n.el);
                    const fades = n => n.messages.OSC.some(m => m.address.endsWith("/crossfade/norm"));
                    const plain = faders.filter(n => !fades(n) && n.turned === undefined && n.props.cursor !== false
                        && !n.tag.includes("spring:") && !(n.props.script || "").includes("Nest page"));
                    const long = n => (n.orientation % 2 ? n.frame.w : n.frame.h);
                    plain.sort((a, b) => long(a) - long(b));
                    const read = (n, us) => us.map(u => {
                        const o = n.orientation, r = {left: 100, top: 100, width: n.frame.w, height: n.frame.h};
                        n.el.getBoundingClientRect = () => r;
                        const at = o === 0 || o === 3 ? 1 - u : u, across = o % 2;
                        const e = {bubbles: true, pointerId: 7, clientX: 100 + r.width * (across ? at : 0.5), clientY: 100 + r.height * (across ? 0.5 : at)};
                        n.el.dispatchEvent(new PointerEvent("pointerdown", e));
                        const x = n.vals.x;
                        n.el.dispatchEvent(new PointerEvent("pointerup", e));
                        return x;
                    });
                    const us = Array.from({length: 101}, (_, k) => k / 100), out = {};
                    for (const [name, n] of [["short", plain[0]], ["tall", plain[plain.length - 1]]]) {
                        const f = {...n.props.frame}, was = n.props.orientation;
                        out[name] = [0, 1, 2, 3].map(o => {
                            const turn = o % 2 !== (was ?? 0) % 2;
                            n.props.orientation = o; n.props.frame = turn ? {...f, w: f.h, h: f.w} : {...f}; n.frameObj = null;
                            const thick = o % 2 ? n.frame.h : n.frame.w;          // the handle as it is drawn (draw.js)
                            return {end: Math.min(thick * 1.15, long(n) / 3) / long(n) / 2, xs: read(n, us)};
                        });
                    }
                    const fade = faders.find(fades);
                    out.crossfader = read(fade, [0.03, 0.25, 0.97]);
                    return out;
                })()""")
        finally:
            controller.stop()
    for name in ("short", "tall"):
        for way in got[name]:
            end, xs = way["end"], way["xs"]
            assert 0.01 < end <= 1 / 6 + 1e-6, (name, end)
            for k, x in enumerate(xs):
                u = k / 100
                if u < end - 1e-6:
                    assert x == 0, (name, u, x)
                elif u > 1 - end + 1e-6:
                    assert x == 1, (name, u, x)
            assert xs[50] == pytest.approx(0.5, abs=1e-6)
            assert all(0 <= b - a <= 0.0151 for a, b in zip(xs, xs[1:])), (name, xs)      # no jump
    assert got["crossfader"] == pytest.approx([0.03, 0.25, 0.97], abs=1e-6)


@in_a_browser
def test_the_viewers_button_never_covers_a_control(wc, page):
    """On a 4:3 iPad the layout fills the width, and the Viewers button sat on Setup: where the margin
    right of the layout has no room, the button moves into the top row, left of its rightmost control.
    With room (a wide screen) it stays in the margin."""
    synced(page)
    overlaps = """(() => { const b = document.getElementById('vbtn').getBoundingClientRect();
        return [...document.querySelectorAll('#stage .n.i')].map(e => e.getBoundingClientRect())
          .filter(e => e.width && e.height && e.left < b.right && b.left < e.right && e.top < b.bottom && b.top < e.bottom).length; })()"""
    with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        wait_for_the_layout(b)
        for w, h in [(1024, 768), (1180, 820), (1400, 800), (1024, 768)]:
            b.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)
            time.sleep(0.3)
            assert b.evaluate(overlaps) == 0, (w, h)
            box = b.evaluate("(() => { const r = document.getElementById('vbtn').getBoundingClientRect();"
                             " return [r.left, r.top, r.right, r.bottom, innerWidth, innerHeight]; })()")
            assert 0 <= box[0] and box[2] <= box[4] and 0 <= box[1] and box[3] <= box[5], (w, h, box)
        stage_right = b.evaluate("document.getElementById('stage').getBoundingClientRect().right")
        b.call("Emulation.setDeviceMetricsOverride", width=1400, height=800, deviceScaleFactor=1, mobile=False)
        time.sleep(0.3)
        assert b.evaluate("document.getElementById('vbtn').getBoundingClientRect().left") > \
            b.evaluate("document.getElementById('stage').getBoundingClientRect().right"), "not in the wide screen's margin"
        assert stage_right > 0


# The sides' source pickers (#788): a Bus router whose inputs are a Source matrix's outputs, and one
# fed through a second Matrix
SIDES = {"format": 1, "instances": [
    {"id": "pattern1", "module": "pattern"}, {"id": "pattern2", "module": "pattern"},
    {"id": "sources", "module": "matrix", "params": {"quantize": "immediate"}},
    {"id": "more", "module": "matrix", "params": {"quantize": "immediate"}},
    {"id": "side", "module": "router"}, {"id": "out", "module": "viewer"}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["sources", "input1"]},
              {"from": ["pattern2", "picture"], "to": ["sources", "input2"]},
              {"from": ["sources", "output1"], "to": ["side", "input1"]},
              {"from": ["sources", "output2"], "to": ["side", "input2"]},
              {"from": ["sources", "output3"], "to": ["more", "input1"]},
              {"from": ["more", "output1"], "to": ["side", "input3"]},
              {"from": ["side", "program"], "to": ["out", "picture"]}]}


@in_a_browser
def test_a_pickers_matrix_fed_inputs_show_what_their_outputs_route_and_follow_a_reroute(ctx):
    """#788: a side's source picker (a Bus router's row of inputs, each a Source matrix output) shows
    on each step the picture of the Source that output routes now, looked up on the page from the
    crosspoint feedback (through a second Matrix too), and follows a reroute within a second or
    two; an output routing nothing shows none. No picture is read back for it: the Sources' own."""
    pictures = {iid: (np.full((135, 240, 3), (40 * k, 80, 10), np.uint8), 3) for k, iid in enumerate(["pattern1", "pattern2"])}
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch(SIDES)
        controller = web_controller.WebController(h, OscServer(h), CODE, thumb=lambda iid: pictures.get(iid))
        assert controller.start(0, bind="127.0.0.1"), controller.error
        page = Page(controller.port)
        try:
            synced(page)
            assert controller.thumb_ids == {"pattern1", "pattern2"}         # the Sources' pictures alone
            row = """(() => { let f = null;
                const walk = n => { if (!f && n.type === "RADIO" && n.tag.startsWith("inputs /lumensynth/side/program")) f = n;
                                    n.children.forEach(walk); };
                walk(window.__lumen.root); return f; })()"""
            with page_probe.Browser(f"http://127.0.0.1:{controller.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
                wait_for_the_layout(b)

                def shows(want, why):
                    end = time.monotonic() + 2
                    while (got := b.evaluate(f"{row}.pictures")) != want:
                        assert time.monotonic() < end, f"{why}: {got}"
                        h.set_time(time.monotonic())                # a Matrix routes on its next frame
                        h.run_frame()
                        time.sleep(0.05)

                shows([None, None, None], "nothing routed, no picture")
                page.send({"osc": [["/lumensynth/sources/output1", [2]], ["/lumensynth/sources/output2", [1]],
                                   ["/lumensynth/sources/output3", [2]], ["/lumensynth/more/output1", [1]]]})
                shows(["pattern2", "pattern1", "pattern2"], "routed")
                end = time.monotonic() + 2
                while "/thumb/pattern2" not in b.evaluate(f"{row}.el.innerHTML"):
                    assert time.monotonic() < end, "the picture is never drawn"
                    time.sleep(0.05)
                page.send({"osc": [["/lumensynth/sources/output3", [1]]]})      # through the second Matrix
                shows(["pattern2", "pattern1", "pattern1"], "rerouted upstream")
                page.send({"osc": [["/lumensynth/sources/output1", [1]], ["/lumensynth/more/output1", [0]]]})
                shows(["pattern1", "pattern1", None], "rerouted")
                # a crosspoint heard before any picture follows it (another tab's, picked later): kept
                b.evaluate("window.__lumen.heard({'/lumensynth/other/output1': [2]}, false)")
                b.evaluate(f"(() => {{ const r = {row}; r.props.thumb = '1=@other:output1 @other:2=pattern2'; r.repicture(); }})()")
                assert b.evaluate(f"{row}.pictures")[0] == "pattern2"
        finally:
            page.close()
            controller.stop()


@in_a_browser
def test_after_release_a_late_echo_waits_for_the_hosts_answer(wc, host, page):
    """A fader released in Safari went back, then forward (#686): an echo of an earlier value, held
    back by Wi-Fi, came after the release. Until the host answers the page's sync, no other feedback
    of the control's instance moves it; the answer does."""
    synced(page)
    with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        fader = f"""(() => {{ const L = window.__lumen; let f = null;
            const walk = n => {{ if (!f && n.type === "FADER" && n.messages.OSC.some(m => m.receive
                                     && m.address.toLowerCase().startsWith("{FADE}"))) f = n;
                                n.children.forEach(walk); }};
            if (L && L.root) walk(L.root); return f; }})()"""
        x = f"{fader}.values.x"
        until_true(b, f"!!{fader} && !!document.body && document.body.className === 'on'", why="the page never drew the layout")
        # the page's syncs held back, as a slow network would
        b.evaluate("""(() => { const send = WebSocket.prototype.send; window.__held = [];
            WebSocket.prototype.send = function (d) {
              if (!window.__release && String(d).includes('"sync"')) { window.__held.push([this, d]); return; }
              send.call(this, d); };
            window.__flush = () => { window.__release = true; for (const [w, d] of window.__held) send.call(w, d); }; })()""")
        b.evaluate(f"{fader}.set('touch', true, 'touch')")
        b.evaluate(f"{fader}.set('x', 0.7, 'touch')")
        end = time.monotonic() + 3
        while value(host, "crossfade") != pytest.approx(0.7, abs=0.01) and time.monotonic() < end:
            time.sleep(0.01)
        b.evaluate(f"(() => {{ const f = {fader}; f.set('touch', false, 'touch'); window.__lumen.settle(f); }})()")
        time.sleep(0.5)                                          # past QUIET
        assert b.evaluate("window.__held.length") >= 1, "the page never asked for the host's value"
        b.evaluate(f"window.__lumen.heard({{'{FADE}/norm': [0.3]}}, false)")      # a late echo
        assert b.evaluate(x) == pytest.approx(0.7, abs=0.01)
        time.sleep(2.2)                     # Wi-Fi can hold an echo for seconds: no short timer gives up
        b.evaluate(f"window.__lumen.heard({{'{FADE}/norm': [0.35]}}, false)")
        assert b.evaluate(x) == pytest.approx(0.7, abs=0.01)
        b.evaluate("window.__flush()")
        end = time.monotonic() + 5
        while b.evaluate(x) != pytest.approx(0.7, abs=0.01) or b.evaluate(f"window.__lumen.heard({{'{FADE}/norm': [0.4]}}, false), {x}") != pytest.approx(0.4, abs=0.01):
            assert time.monotonic() < end, f"feedback never moved it after the host's answer: {b.evaluate(x)}"
            time.sleep(0.05)


# Inbound socket messages held, in order, while window.__holdUntil (performance.now()) is ahead: Wi-Fi
# holding the host's feedback back (TCP delays, never reorders)
HOLD_INBOUND = """(() => { const W = window.WebSocket;
  window.WebSocket = function (url) {
    const ws = new W(url);
    let q = Promise.resolve();
    return new Proxy(ws, {
      set(t, k, v) {
        if (k !== "onmessage") { t[k] = v; return true; }
        t.onmessage = e => { const data = e.data, until = window.__holdUntil || 0;
          if (performance.now() >= until) { q = q.then(() => v({data})); return; }
          q = q.then(() => new Promise(r => setTimeout(r, until - performance.now()))).then(() => v({data})); };
        return true; },
      get(t, k) { const v = t[k]; return typeof v === "function" ? v.bind(t) : v; } }); };
  window.WebSocket.prototype = W.prototype; })()"""


def webkit():
    """Playwright and its WebKit (requirements/dev.txt, then `python -m playwright install webkit`),
    or skip."""
    sync_api = pytest.importorskip("playwright.sync_api")
    pw = sync_api.sync_playwright().start()
    try:
        return pw, pw.webkit.launch()
    except Exception as e:
        pw.stop()
        pytest.skip(f"no Playwright WebKit: {str(e).splitlines()[0]}")


def test_in_webkit_a_released_fader_never_goes_back_however_long_wifi_holds_its_echoes(wc, host):
    """#686, in Safari's engine: a crossfader dragged up with a touch screen's viewport, the host's
    feedback held back by Wi-Fi for longer than a short timer waits (2.6 s) from just before the
    release. Released, the fader never moves back to an echo of an earlier value, then forward."""
    pw, browser = webkit()
    try:
        context = browser.new_context(viewport={"width": 1024, "height": 768}, has_touch=True)
        p = context.new_page()
        p.add_init_script(HOLD_INBOUND)
        p.goto(f"http://127.0.0.1:{wc.port}/?k={CODE}")
        p.wait_for_function(f"!!{FADER} && document.body.className === 'on'", timeout=30000)
        p.evaluate(f"""(() => {{ const f = {FADER}; window.__after = null; const set = f.set.bind(f);
            f.set = (k, v, s) => {{ set(k, v, s);
                if (k === "touch" && !f.vals.touch) window.__after = [];
                else if (k === "x" && window.__after) window.__after.push(f.vals.x); }}; }})()""")
        r = p.evaluate(f"(() => {{ const r = {FADER}.el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }})()")
        cy, x0, x1 = r[1] + r[3] / 2, r[0] + r[2] * 0.2, r[0] + r[2] * 0.8
        p.mouse.move(x0, cy)
        p.mouse.down()
        for k in range(1, 41):
            if k == 36:
                p.evaluate("window.__holdUntil = performance.now() + 2600")
            p.mouse.move(x0 + (x1 - x0) * k / 40, cy)
            time.sleep(0.016)
        time.sleep(0.05)
        p.mouse.up()
        released = p.evaluate(f"{FADER}.values.x")
        assert released == pytest.approx(0.8, abs=0.02)
        time.sleep(3.6)                                         # the hold and its burst of echoes
        assert p.evaluate("window.__holdUntil < performance.now()")
        moves = p.evaluate("window.__after")
        assert moves is not None, "the release never reached the page"
        assert all(v == pytest.approx(released, abs=0.002) for v in moves), f"moved after release: {moves}"
        assert p.evaluate(f"{FADER}.values.x") == pytest.approx(released, abs=0.002)
        assert value(host, "crossfade") == pytest.approx(released, abs=0.002)
    finally:
        browser.close()
        pw.stop()


FADER = f"""(() => {{ const L = window.__lumen; let f = null;
    const walk = n => {{ if (!f && n.type === "FADER" && n.messages.OSC.some(m => m.receive
                             && m.address.toLowerCase().startsWith("{FADE}"))) f = n;
                        n.children.forEach(walk); }};
    if (L && L.root) walk(L.root); return f; }})()"""

# Screen Wake Lock as Safari offers it, counted: each request held until __hide(), which releases it as
# iPadOS does when the page goes to the background; the page's sends noted
WAKE_LOCK = """(() => {
    window.__locks = 0; window.__sent = []; let held = null;
    Object.defineProperty(navigator, "wakeLock", {configurable: true, value: {request: async type => {
        window.__locks++; held = {type, onrelease: null}; return held; }}});
    window.__hide = () => { if (held && held.onrelease) held.onrelease(); held = null; };
    const send = WebSocket.prototype.send;
    WebSocket.prototype.send = function (d) { window.__sent.push(String(d)); return send.call(this, d); };
})()"""


@in_a_browser
def test_the_screen_is_kept_awake_from_the_first_touch_and_again_back_from_the_background(wc, page):
    """#686: Wake Lock wants a touch first, and iPadOS lets it go when the page is hidden. The page asks
    on the first touch, not again while it holds one, and again when it's seen again, then asks the
    host for every value (the Host's win)."""
    synced(page)
    with page_probe.Browser("about:blank", size=(1024, 768), gpu=False) as b:
        b.call("Page.enable")
        b.call("Page.addScriptToEvaluateOnNewDocument", source=WAKE_LOCK)
        b.call("Page.navigate", url=f"http://127.0.0.1:{wc.port}/?k={CODE}")
        wait_for_the_layout(b)
        assert b.evaluate("window.__locks") == 0
        touch = "document.getElementById('stage').dispatchEvent(new PointerEvent('pointerdown', {bubbles: true}))"
        b.evaluate(touch)
        until_true(b, "window.__locks === 1", why="no wake lock on the first touch")
        b.evaluate(touch)
        time.sleep(0.3)
        assert b.evaluate("window.__locks") == 1, "asked again while it held one"
        b.evaluate("window.__hide(); window.__sent.length = 0; document.dispatchEvent(new Event('visibilitychange'))")
        until_true(b, "window.__locks === 2", why="no wake lock back from the background")
        until_true(b, "window.__sent.some(d => JSON.parse(d).sync === true)", why="no sync back from the background")


@in_a_browser
def test_a_wifi_drop_that_says_nothing_reconnects_and_takes_the_hosts_values(wc, host, page, monkeypatch):
    """#686: the tablet's Wi-Fi goes and its socket dies unseen, no close ever coming (an iPad
    backgrounded, or out of the access point's reach). The page notices within its pings' 6 s, opens
    a new socket without waiting for the dead one's close, and takes what the host has now."""
    synced(page)
    cut_on, gone, cut = threading.Event(), threading.Event(), []
    real = wc.handle

    def handle(client, msg):
        if cut_on.is_set() and "ping" in msg and (not cut or cut[0] is client):
            if not cut:                                  # nothing reaches it, and it reads nothing more
                cut.append(client)
                client.send = client.send_raw = lambda *a: None
            gone.wait(60)
            return
        real(client, msg)

    monkeypatch.setattr(wc, "handle", handle)
    try:
        with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
            wait_for_the_layout(b)
            until_true(b, f"!!{FADER}")
            cut_on.set()
            until_true(b, "document.body.className === 'off'", timeout=15, why="the page never noticed the drop")
            assert cut
            assert host.apply_control_message(FADE + "/norm", [0.85])     # played while it was away
            until_true(b, "document.body.className === 'on'", timeout=10,
                       why="the page waited on the dead socket instead of reconnecting")
            until_true(b, f"Math.abs({FADER}.values.x - 0.85) < 0.01", why="the host's value never reached the page")
    finally:
        gone.set()


def drawn(b):
    """Wait for the page to draw the layout and connect."""
    until_true(b, f"!!{FADER} && !!document.body && document.body.className === 'on'", why="the page never drew the layout")


def one_client(wc, other=None, timeout=10.0):
    """The page's one client once there is exactly one (and its peer isn't `other`)."""
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        clients = wc.status()["clients"]
        if len(clients) == 1 and clients[0]["peer"] != other:
            return clients[0]
        time.sleep(0.05)
    raise AssertionError(f"clients: {wc.status()['clients']}")


@in_a_browser
def test_a_drag_reports_touch_to_output_and_a_touch_screen_keeps_clear_of_the_bottom_edge(wc, host):
    """#686: a drag on the page is timed from the touch to the frame going to Output, shown in
    File > Settings; on a touch screen the layout stops short of the bottom edge's system gesture."""
    with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        drawn(b)
        assert b.evaluate("innerHeight - document.getElementById('screen').getBoundingClientRect().bottom") == 0
        r = b.evaluate(f"(() => {{ const r = {FADER}.el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }})()")
        cy = r[1] + r[3] / 2                                    # the crossfader: across
        for k in range(3):                                      # a probe at most every PROBE_EVERY ms
            b.drag((r[0] + r[2] * 0.2, cy), (r[0] + r[2] * (0.6 + 0.1 * k), cy))
            time.sleep(0.6)
        end = time.monotonic() + 5
        while one_client(wc)["touch_ms"] is None:
            assert time.monotonic() < end, "no touch-to-Output sample"
            time.sleep(0.05)
        assert 0 <= one_client(wc)["touch_ms"] < 3000
        b.call("Emulation.setTouchEmulationEnabled", enabled=True, maxTouchPoints=5)
        b.call("Emulation.setEmitTouchEventsForMouse", enabled=True)
        end = time.monotonic() + 5
        while b.evaluate("innerHeight - document.getElementById('screen').getBoundingClientRect().bottom") != 20:
            assert time.monotonic() < end, "the layout reaches the bottom edge on a touch screen"
            time.sleep(0.1)


@in_a_browser
def test_back_from_the_background_the_page_connects_afresh_in_its_own_place(wc, host):
    """#686: iPadOS freezes a page in the background and the socket may die unseen. Back after more
    than AWAY ms, the page connects again at once; the host closes its old socket, so it never holds
    a second place, and the page has the host's values with no reload."""
    with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        drawn(b)
        before = one_client(wc)["peer"]
        b.evaluate("window.__loaded = true")
        # the browser's own visibilitychange (trusted) would start the page's time away again: only ours count
        b.evaluate("""(() => { window.__vis = 'hidden';
            window.addEventListener('visibilitychange', e => { if (e.isTrusted) e.stopImmediatePropagation(); }, true);
            Object.defineProperty(document, 'visibilityState', {configurable: true, get: () => window.__vis});
            document.dispatchEvent(new Event('visibilitychange')); })()""")
        with host.lock:                                         # the host moves on meanwhile
            host.apply_control_message(FADE + "/norm", [0.85])
        time.sleep(3.3)
        b.evaluate("window.__vis = 'visible'; document.dispatchEvent(new Event('visibilitychange'))")
        one_client(wc, other=before)
        end = time.monotonic() + 5
        while b.evaluate(f"{FADER}.values.x") != pytest.approx(0.85, abs=0.01):
            assert time.monotonic() < end, f"never took the host's value: {b.evaluate(f'{FADER}.values.x')}"
            time.sleep(0.05)
        assert b.evaluate("window.__loaded === true && document.body.className === 'on'")   # no reload


@in_a_browser
def test_a_socket_gone_silent_is_given_up_and_the_page_reconnects(wc, host, monkeypatch):
    """#686: a Wi-Fi drop leaves the socket open in the browser's eyes, perhaps for minutes. With no
    pong for STALE ms the page gives it up and connects again, in its own place."""
    with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        drawn(b)
        before = one_client(wc)["peer"]
        handle = wc.handle
        deaf = [True]
        monkeypatch.setattr(wc, "handle", lambda client, msg: None if deaf[0] and client.peer == before
                            else handle(client, msg))
        one_client(wc, other=before, timeout=15)
        deaf[0] = False
        end = time.monotonic() + 5
        while b.evaluate("document.body.className") != "on":
            assert time.monotonic() < end, "the page never came back on"
            time.sleep(0.05)


@pytest.mark.parametrize("cabled, first", [({"172.16.0.5"}, "172.16.0.5"), (set(), "10.1.0.7"),
                                           ({"172.16.0.5", "10.1.0.7"}, "10.1.0.7")])
def test_the_qr_codes_link_is_ethernets_then_the_default_routes(wc, monkeypatch, cabled, first):
    monkeypatch.setattr(web_controller, "lan_addresses", lambda: ["10.1.0.7", "172.16.0.5", "192.168.9.1"])
    monkeypatch.setattr(web_controller, "route_to", lambda ip: "10.1.0.7")
    monkeypatch.setattr(web_controller, "wired", lambda: cabled)
    urls = wc.urls()
    assert urls[0] == web_controller.controller_url(first, wc.port, CODE) and len(urls) == 3


def test_a_virtual_adapter_or_an_unplugged_cable_is_not_ethernet():
    assert ethernet.is_wired(6, 1, 1)
    assert not ethernet.is_wired(6, 0, 1)            # Hyper-V's, Bluetooth's
    assert not ethernet.is_wired(6, 1, 2)            # no cable
    assert not ethernet.is_wired(71, 1, 1)           # Wi-Fi
    assert ethernet.wired() <= {ip for ip, _ in ethernet._addresses(ctypes.WinDLL("iphlpapi"))} if sys.platform == "win32" else ethernet.wired() == set()


@in_a_browser
def test_a_pad_dragged_up_on_the_page_moves_geometrys_picture_up_and_follows_it(wc, host):
    """Geometry's Position Y counts down the picture (its manifest's "down"): the pad turns it over."""
    y = "/lumensynth/geometry1/position_y"
    host.load_patch({"format": 3, "instances": [{"id": "pattern1", "module": "pattern"}, {"id": "geometry1", "module": "geometry"}],
                     "wires": [{"from": ["pattern1", "picture"], "to": ["geometry1", "picture"]}],
                     "groups": [{"id": "logo", "name": "Logo", "members": ["pattern1", "geometry1"],
                                 "controls": [{"id": a, "name": a[-1].upper(), "param": ["geometry1", a]} for a in ("position_x", "position_y")]}]})
    pad = """(() => { const walk = n => n.type === "XY" && n.messages.OSC.some(m => /\\/position_y\\/norm$/.test(m.address)) ? n
        : n.children.map(walk).find(Boolean); return walk(window.__lumen.root); })()"""

    def until(true, what):
        end = time.monotonic() + 20
        while not true():
            assert time.monotonic() < end, what
            time.sleep(0.05)

    def at():
        with host.lock:
            return host.graph.instances["geometry1"].values.targets["position_y"]
    with page_probe.Browser(f"http://127.0.0.1:{wc.port}/?k={CODE}", size=(1024, 768), gpu=False) as b:
        until(lambda: b.evaluate(f"!!(window.__lumen && window.__lumen.root && {pad} && {pad}.el.getBoundingClientRect().width)"), "no pad shows")
        left, top, w, h = b.evaluate(f"(() => {{ const r = {pad}.el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }})()")
        b.drag((left + w / 2, top + h / 2), (left + w / 2, top + h * 0.2))
        until(lambda: at() < -0.3, f"dragged up, the picture is at {at()} (negative: up)")
        time.sleep(1)                                           # the page takes no value it may have sent itself
        host.apply_control_message(y, [0.5])                    # set elsewhere, halfway down: the pad follows it down
        host.run_frame()
        until(lambda: abs(b.evaluate(f"{pad}.values.y") - 0.25) < 0.02, "the pad doesn't follow")
