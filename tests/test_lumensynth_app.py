"""MagicLumenSynth's app shell (#59) through its HTTP API, the one the window's page uses: the
real `python -m lumensynth --no-window` on throwaway settings and ports, with UDP sockets
playing an OSC controller."""
import importlib.util
import io
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import numpy as np
import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
MMS_ROOT = os.path.join(ROOT, "reference")    # Magic Moire Studio, as the tests' reference (conftest.py)

import app_state  # noqa: E402
import app_window  # noqa: E402
from gl_context import check_context  # noqa: E402
from lumensynth import address_note  # noqa: E402
from lumensynth import app as lumen_app  # noqa: E402
from lumensynth import blends  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import feedback  # noqa: E402
from lumensynth import first_run  # noqa: E402
from lumensynth import live  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import osc  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth import scan  # noqa: E402
from lumensynth import scanner  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth import thumbs  # noqa: E402
from lumensynth import window  # noqa: E402
from lumensynth.osc import build_message  # noqa: E402
from lumensynth.osc import parse_packet  # noqa: E402
from test_lumensynth_midi import rtp  # noqa: E402
from test_lumensynth_web_controller import Page  # noqa: E402


def free_tcp_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def free_udp_port(count=1):
    """A free UDP port with the `count - 1` after it free too (rtpMIDI takes two)."""
    for _ in range(50):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("0.0.0.0", 0))
            port = s.getsockname()[1]
        socks = []
        try:
            for p in range(port, port + count):
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                socks.append(s)
                s.bind(("0.0.0.0", p))
            return port
        except OSError:
            continue
        finally:
            for s in socks:
                s.close()
    raise RuntimeError("no free UDP ports")


def needs_gl():
    check_context(330)


STARTUP = 90            # seconds the app may take to start: macOS CI draws the rig on a software renderer
REQUEST_TIMEOUT = 30    # seconds a request may wait (an edit recompiles the patch there at a few frames a second)
OPEN_TIMEOUT = 60       # and one that opens a big patch: the app itself gives up after 30 (App.on_frame_thread), and says why

PORT_TRIES = 5          # launches on fresh ports when another process takes one first (#285)


class App:
    """python -m lumensynth --no-window, and its URL once it serves. Its UDP ports are picked
    free here but bound only as the app starts, and its OSCQuery port too, so another process (another
    test run, a copy of the app) can take one in between: the app then says it can't listen, and this
    starts it again on other ports, so OSC, rtpMIDI and OSCQuery run on the ports the tests know."""

    def __init__(self, folder, port=None, *extra):
        self.folder = folder
        with tempfile.TemporaryDirectory() as kept:
            before = os.path.join(kept, "settings") if os.path.isdir(folder) else None
            if before:
                shutil.copytree(folder, before)     # what the test put there: each launch starts from it
            for _ in range(PORT_TRIES):
                self._launch(folder, port, extra)
                clash = [line for line in self.output if re.search(r"can't (listen on UDP|serve OSCQuery on TCP)", line, re.I)]
                if not clash:
                    return
                self.proc.kill()                    # no quit: it would keep the patch it opened
                self.proc.wait()
                shutil.rmtree(folder, ignore_errors=True)
                if before:
                    shutil.copytree(before, folder, dirs_exist_ok=True)
        raise AssertionError(f"no free ports in {PORT_TRIES} launches: {clash}")

    def _launch(self, folder, port, extra):
        self.osc_port, self.feedback_port = free_udp_port(), free_udp_port()
        self.rtpmidi_port = free_udp_port(2)
        self.oscquery_port = free_tcp_port()
        self.controller_port = free_tcp_port()
        env = {**os.environ, "LUMENSYNTH_CONFIG_DIR": str(folder)}
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "lumensynth", "--no-window", "--size", "320x180",
             "--port", str(port or free_tcp_port()), "--osc-port", str(self.osc_port),
             "--feedback-port", str(self.feedback_port), "--rtpmidi-port", str(self.rtpmidi_port),
             "--oscquery-port", str(self.oscquery_port), "--controller-port", str(self.controller_port),
             "--artnet-port", "0", "--sacn-port", "0", "--no-advertise", *extra],
            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.lines = queue.Queue()
        threading.Thread(target=lambda: [self.lines.put(line) for line in self.proc.stdout], daemon=True).start()
        self.output, self.url = [], None
        end = time.monotonic() + STARTUP            # a software renderer starts the rig slowly
        while self.url is None and time.monotonic() < end:
            try:
                line = self.lines.get(timeout=0.5)
            except queue.Empty:
                if self.proc.poll() is not None:
                    break
                continue
            self.output.append(line)
            m = re.search(r"serving (http://\S+)", line)
            if m:
                self.url = m.group(1)
        assert self.url, "".join(self.output)

    def get(self, path):
        with urllib.request.urlopen(self.url + path, timeout=REQUEST_TIMEOUT) as r:
            return r.read(), dict(r.headers)

    def json(self, path):
        return json.loads(self.get(path)[0])

    def post(self, path, body, timeout=REQUEST_TIMEOUT):
        req = urllib.request.Request(self.url + path, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())

    def log(self):
        """The app's log, for an error: after 5 s without a frame it has what each thread was doing (stall.py)."""
        with open(os.path.join(self.folder, "logs", "lumensynth.log"), encoding="utf-8", errors="replace") as f:
            return f.read()

    def control(self, address, *args):
        return self.post("/api/control", {"address": address, "args": list(args)})

    def close(self):
        try:
            self.post("/api/quit", {})
            self.proc.wait(timeout=15)
        except Exception:
            self.proc.kill()
            self.proc.wait()


KEPT_CODE = "ABC234"            # the web controller's pairing code in `app`'s settings as it starts


def thumbnails_on_air(folder):
    """File > Settings > Thumbnails on, so a patch with an Output on air still updates them: the
    tests that read thumbnails (the starter rig has an Output)."""
    os.makedirs(folder, exist_ok=True)
    settings.write_thumbnails(str(folder), {"on_air": True})


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    needs_gl()
    folder = tmp_path_factory.mktemp("settings")
    thumbnails_on_air(folder)
    # Allow editing left on by a version that kept it (scoobiekw/MagicLumenSynth#844)
    (folder / settings.CONTROLLER).write_text(json.dumps({"on": False, "code": KEPT_CODE, "editing": True}), encoding="utf-8")
    a = App(folder)
    yield a
    a.close()


def test_it_logs_to_the_settings_folders_log_file(app):
    """The app keeps a log in its settings folder (#347), as the --windowed exe has no stderr;
    Help > About and Help > Show the log folder name its folder."""
    config = app.json("/api/config")
    assert config["log_folder"] == os.path.join(config["settings_folder"], "logs")
    with open(os.path.join(config["log_folder"], "lumensynth.log"), encoding="utf-8") as f:
        assert "MagicLumenSynth " + config["version"] + " starting" in f.read()


def instance(state, iid):
    return next(i for i in state["instances"] if i["id"] == iid)


PREVIEW_WAIT = 5.0       # seconds a test waits for a new preview on hardware GL
SOFTWARE_PREVIEW_WAIT = 20.0    # and on a software renderer (Mesa llvmpipe on Linux CI), which a loaded runner slows (#99)


def preview_wait(app, timeout=None):
    """How long to wait for a preview from `app`, and the renderer that decided it: `timeout`
    if a test gave one, else longer on a software renderer than on hardware GL."""
    if not hasattr(app, "renderer"):
        app.renderer = app.json("/api/state").get("renderer") or "an unknown renderer"    # none without a host
    if timeout is None:
        timeout = SOFTWARE_PREVIEW_WAIT if window.SOFTWARE_RENDERER.search(app.renderer) else PREVIEW_WAIT
    return timeout, app.renderer


def preview(app, iid, after=-1, timeout=None):
    """An instance's preview (PNG bytes) from a frame run after frame `after`, and that frame."""
    timeout, renderer = preview_wait(app, timeout)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            body, headers = app.get(f"/api/preview/{iid}.png")
        except urllib.error.HTTPError:          # no preview yet
            body, headers = None, {"X-Frame": "-1"}
        if int(headers["X-Frame"]) > after:
            return body, int(headers["X-Frame"])
        time.sleep(0.05)
    raise AssertionError(f"no preview of {iid} after frame {after} in {timeout:g} s on {renderer}")


def needs_real_time(app, fps=30):
    """Skip a test that needs the app drawing in real time (taps are timed by frame; previews
    come every 4th frame) where it can't: GitHub's macOS runners draw the starter patch on
    Apple's software renderer at 0.5 to 10 frames a second. Where REQUIRE_GL is set (Linux CI)
    it runs anyway, so a slow app fails there."""
    first = app.json("/api/state")["frame"]
    time.sleep(1.0)
    state = app.json("/api/state")
    drawn = state["frame"] - first
    if drawn < fps and not os.environ.get("REQUIRE_GL"):
        pytest.skip(f"the app draws {drawn} frames a second here ({state['renderer']}); this test needs {fps}")


# --- The page, its state and the patch it reopens

def test_the_app_serves_its_page_and_the_starter_patch(app):
    page, headers = app.get("/")
    assert b"<title>Magic LumenSynth</title>" in page
    state = app.json("/api/state")
    ids = [i["id"] for i in state["instances"]]                     # the rig (rig.py)
    assert ids[:8] == ["routera", "routerb", "mixer", "output1", "viewer_a", "viewer_b", "composition",
                       "selected"]
    assert {"interference1", "pattern1", "pattern2"} <= set(ids)    # the old starter chain, on Router A
    pattern = instance(state, "pattern1")
    assert pattern["name"] == "Pattern A" and pattern["error"] is None
    spacing = next(p for p in pattern["params"] if p["id"] == "spacing")
    assert spacing["value"] == pytest.approx(0.02) and spacing["unit"] == "canvas" and spacing["group"] == "Shape"
    assert spacing["range"] == [0.001, 0.5] and spacing["curve"] == "log"
    assert state["canvas"] == [320, 180]
    assert "gpu_warning" in state and state["renderer"]
    output = instance(state, "output1")
    assert output["module"] == "Video Out"
    assert output["sends_over"] == ("Syphon" if sys.platform == "darwin" else "Spout")   # this computer's system



def test_the_state_says_the_fps_it_runs_at_against_its_target(app):
    """The status line's FPS: the host times each frame's work and the gaps between frames."""
    deadline = time.monotonic() + 10
    while (fps := app.json("/api/state")["fps"])["actual"] is None and time.monotonic() < deadline:
        time.sleep(0.1)
    assert fps["target"] == lumen_app.FPS
    assert fps["actual"] > 0 and fps["render_ms"] > 0
    assert fps["level"] == live.fps_level(fps["target"], fps["actual"], fps["render_ms"])

def test_with_no_window_it_doesnt_check_for_updates_and_the_page_can_turn_the_check_off(app):
    status = app.json("/api/update")                    # --no-window (tests, dev): no check at start
    assert (status["checked"], status["checking"], status["check_on_start"]) == (False, False, True)
    assert app.post("/api/update/open", {}) == {"ok": False}            # nothing found, nothing to open
    assert app.post("/api/update/install", {})["ok"] is False           # nothing found, nothing to install
    try:
        assert app.post("/api/update/settings", {"check_on_start": False}) == {"ok": True}
        assert app.json("/api/update")["check_on_start"] is False
        help_menu = next(m for m in app.json("/api/menu")["menus"] if m["id"] == "help")
        assert next(i for i in help_menu["items"] if i.get("action") == "check_updates_on_start")["checked"] is False
    finally:
        app.post("/api/update/settings", {"check_on_start": True})


def test_a_fresh_settings_folder_shows_the_first_run_note_until_it_is_dismissed(app):
    note = app.json("/api/config")["first_run"]
    assert note == {"text": first_run.text()}                  # this computer's (test_lumensynth_first_run.py)
    try:
        assert app.post("/api/first_run/dismiss", {}) == {"ok": True}
        assert app.json("/api/config")["first_run"] is None
        assert json.loads((app.folder / first_run.FILE).read_text(encoding="utf-8")) == {"dismissed": True}
    finally:
        (app.folder / first_run.FILE).unlink(missing_ok=True)       # the module's other tests start fresh


def test_the_note_on_04s_addresses_is_shown_until_dismissed(app):
    path = app.folder / address_note.FILE
    assert app.json("/api/config")["address_note"] is None          # a new install's folder
    path.unlink(missing_ok=True)
    try:
        assert app.json("/api/config")["address_note"] == {"text": address_note.TEXT}
        assert app.post("/api/address_note/dismiss", {}) == {"ok": True}
        assert app.json("/api/config")["address_note"] is None
    finally:
        address_note.dismiss(str(app.folder))


def test_file_settings_keeps_the_ports_for_the_next_start_and_says_which_the_command_line_gave(app):
    got = app.json("/api/settings")
    assert got["ports"] == got["defaults"] == {"http": 8775, "osc": 9010, "feedback": 9011, "rtpmidi": 5004,
                                               "oscquery": 9109, "controller": 9110}
    assert got["from_flags"] == ["controller", "feedback", "http", "osc", "oscquery", "rtpmidi"]     # the test gives them all
    assert got["running"]["osc"] == app.osc_port and app.url.endswith(f":{got['running']['http']}")
    wanted = {"http": 8800, "osc": 9100, "feedback": 9101, "rtpmidi": 5104, "oscquery": 9112, "controller": 9113}
    try:
        assert app.post("/api/settings", {"ports": wanted}) == {"ok": True, "ports": wanted}
        assert app.json("/api/settings")["ports"] == wanted
        refused = app.post("/api/settings", {"ports": {**wanted, "feedback": 9100}})
        assert refused["ok"] is False and "different ports" in refused["error"]
        assert refused["field"] == "ports"                       # File > Settings opens its tab (#494)
        assert app.json("/api/settings")["ports"] == wanted                         # nothing changed
        assert app.json("/api/settings")["running"]["osc"] == app.osc_port           # until the next start
    finally:
        app.post("/api/settings", {"ports": got["defaults"]})


def test_allow_editing_is_off_as_the_app_starts_whatever_was_kept_and_is_kept_no_more(app):
    # scoobiekw/MagicLumenSynth#844: it can't be left on into a show
    assert app.json("/api/settings")["controller"] == {"on": False, "code": KEPT_CODE, "editing": False}
    folder = app.json("/api/config")["settings_folder"]
    try:
        assert app.post("/api/settings", {"controller": {"editing": True}})["controller"]["editing"] is True
        assert app.json("/api/settings")["controller"]["editing"] is True
        assert app.post("/api/settings", {"controller": {"on": False}})["controller"]["editing"] is True     # left out: as it is
        with open(os.path.join(folder, settings.CONTROLLER), encoding="utf-8") as f:
            assert json.load(f) == {"on": False, "code": KEPT_CODE}
        assert "allows editing" in app.post("/api/settings", {"controller": {"editing": "yes"}})["error"]
    finally:
        assert app.post("/api/settings", {"controller": {"editing": False}})["controller"]["editing"] is False


def test_file_settings_serves_the_web_controller_at_once_with_its_qr_code_and_pairing_code(app):
    # scoobiekw/MagicLumenSynth#684: off as it comes; on, at once, on this run's controller port, and
    # its link (the QR code's) carries the pairing code; New code closes the old link
    got = app.json("/api/settings")
    code = got["controller"]["code"]
    assert got["controller"]["on"] is False and len(code) == 6
    assert got["controller_serving"]["running"] is False and got["controller_serving"]["qrs"] == []
    try:
        saved = app.post("/api/settings", {"controller": {"on": True}})
        assert saved["ok"] and saved["controller"] == {"on": True, "code": code, "editing": False}
        serving = saved["controller_serving"]
        assert serving["running"] and serving["port"] == app.controller_port, serving
        assert serving["urls"][0].endswith(f":{app.controller_port}/?k={code}")
        assert len(serving["qrs"]) == len(serving["urls"]) and serving["qrs"][0].startswith("<svg")
        page = f"http://127.0.0.1:{app.controller_port}/"
        with urllib.request.urlopen(page + f"?k={code}", timeout=5) as r:
            assert r.status == 200 and b"MagicLumenSynth controller" in r.read()
        with pytest.raises(urllib.error.HTTPError) as refused:
            urllib.request.urlopen(page, timeout=5)
        assert refused.value.code == 403
        fresh = app.post("/api/controller/code", {})
        assert fresh["ok"] and fresh["controller"]["code"] != code and fresh["controller_serving"]["running"]
        with pytest.raises(urllib.error.HTTPError) as old:
            urllib.request.urlopen(page + f"?k={code}", timeout=5)
        assert old.value.code == 403
        assert app.json("/api/settings")["controller"] == fresh["controller"]       # kept
    finally:
        off = app.post("/api/settings", {"controller": {"on": False}})
    assert off["ok"] and off["controller_serving"]["running"] is False
    # the layout editor (#688) is served to this computer alone while the web controller is off
    opened = app.post("/api/controller/editor", {})
    assert opened["ok"] and opened["url"].startswith(f"http://127.0.0.1:{app.controller_port}/?k=") and opened["url"].endswith("&host=1")
    with urllib.request.urlopen(opened["url"], timeout=5) as r:
        assert r.status == 200
    assert app.json("/api/settings")["controller_serving"]["running"] is False          # to the tablets it is off
    played = app.post("/api/controller/window", {})         # and so is the Controller window (#906)
    assert played == {"ok": True, "url": opened["url"].replace("&host=1", "&host=play")}
    window = Page(app.controller_port, code=fresh["controller"]["code"], query="&host=play")
    try:
        assert window.until(lambda m: "hello" in m, timeout=10)["hello"]["edit"] is False
    finally:
        window.close()
    try:
        serving = app.post("/api/settings", {"controller": {"on": True}})["controller_serving"]     # on: to every network
        assert serving["running"] and serving["urls"]
    finally:
        assert app.post("/api/settings", {"controller": {"on": False}})["controller_serving"]["running"] is False


def test_an_open_controller_page_is_told_when_allow_editing_changes(app):
    # scoobiekw/MagicLumenSynth#841: the page shows or hides Edit layout without a reload
    code = app.json("/api/settings")["controller"]["code"]
    try:
        assert app.post("/api/settings", {"controller": {"on": True}})["controller_serving"]["running"]
        page = Page(app.controller_port, code=code)
        try:
            assert page.until(lambda m: "hello" in m, timeout=10)["hello"]["edit"] is False
            assert app.post("/api/settings", {"controller": {"editing": True}})["controller"]["editing"] is True
            assert page.until(lambda m: "edit" in m, timeout=10) == {"edit": True}
            assert app.post("/api/settings", {"controller": {"editing": False}})["controller"]["editing"] is False
            assert page.until(lambda m: "edit" in m, timeout=10) == {"edit": False}
        finally:
            page.close()
    finally:
        off = app.post("/api/settings", {"controller": {"on": False, "editing": False}})
    assert off["ok"] and off["controller_serving"]["running"] is False


def wait_for_target(app, target, seconds=10):
    deadline = time.monotonic() + seconds
    while (fps := app.json("/api/state")["fps"])["target"] != target and time.monotonic() < deadline:
        time.sleep(0.05)
    return fps


def test_file_settings_sets_the_frame_rate_headroom_and_viewers_fps_at_once(app):
    got = app.json("/api/settings")
    assert got["frame_rate"] == got["frame_rate_defaults"] == {"rate": 60, "headroom": 0.9, "viewers": 60}
    assert got["viewer_rate_range"] == [1, 60]
    assert got["rates"] == [60, 50, 30, 25] and got["auto"] == "auto" and got["fps_pinned"] is None
    try:
        wanted = {"rate": 30, "headroom": 0.8, "viewers": 12}
        assert app.post("/api/settings", {"frame_rate": wanted}) == {"ok": True, "frame_rate": wanted}
        fps = wait_for_target(app, 30)
        assert (fps["target"], fps["setting"], fps["headroom"]) == (30, 30, 0.8)
        assert app.json("/api/settings")["frame_rate"] == wanted                    # kept
        viewers = app.json("/api/state")["viewers"]                                 # the rig's Viewer, capped
        assert viewers and all(v["refresh_cap"] == 12 for v in viewers)
        refused = app.post("/api/settings", {"frame_rate": {"rate": 48}})
        assert refused["ok"] is False and "60, 50, 30, 25" in refused["error"]
        assert refused["field"] == "frame_rate"
        refused = app.post("/api/settings", {"frame_rate": {"rate": 25, "headroom": 0.9},
                                             "ports": {**got["ports"], "feedback": got["ports"]["osc"]}})
        assert refused["ok"] is False                                               # bad ports: neither kept
        assert app.json("/api/settings")["frame_rate"] == wanted
        assert app.post("/api/settings", {"frame_rate": {"rate": "auto"}})["ok"]
        assert app.json("/api/state")["fps"]["setting"] == "auto"
    finally:
        app.post("/api/settings", {"frame_rate": got["frame_rate_defaults"]})
    assert wait_for_target(app, 60)["target"] == 60


def test_file_settings_sets_the_blackouts_fade_and_the_page_toggles_it_and_shows_its_badge(app):
    # scoobiekw/MagicLumenSynth#433: the beats it fades over are a setting; the page's Ctrl+Shift+B
    # sends CFG.control.blackout; the state carries what the header's badge shows
    got = app.json("/api/settings")
    assert got["blackout"] == got["blackout_default"] == {"beats": 4.0} and got["blackout_range"] == [0.0, 64.0]
    control = app.json("/api/config")["control"]["blackout"]
    try:
        assert app.post("/api/settings", {"blackout": {"beats": 0}}) == {"ok": True, "blackout": {"beats": 0.0}}
        refused = app.post("/api/settings", {"blackout": {"beats": 65}})
        assert refused["ok"] is False and "0 to 64 beats" in refused["error"]
        assert app.post("/api/settings", {"blackout": {"beats": ""}})["ok"] is False      # an empty field
        assert app.json("/api/settings")["blackout"] == {"beats": 0.0}
        assert app.control(control)["ok"]
        deadline = time.monotonic() + 10
        while (b := app.json("/api/state")["blackout"])["level"] != 0.0 and time.monotonic() < deadline:
            time.sleep(0.05)                                # a cut: at the next frame
        assert b == {"on": True, "level": 0.0, "fading": False, "beats": 0.0}
    finally:
        app.control(control, 0)
        app.post("/api/settings", {"blackout": got["blackout_default"]})


def test_file_settings_sends_tap_and_its_buttons_to_pulse_and_keeps_what_a_save_leaves_out(app):
    # scoobiekw/MagicLumenSynth#532: off by default; a save naming only some of it keeps the rest
    got = app.json("/api/settings")
    assert got["pulse"] == got["pulse_default"] and got["pulse"]["on"] is False
    try:
        saved = app.post("/api/settings", {"pulse": {"on": False, "host": "127.0.0.1", "port": 3340,
                                                     "addresses": {"resync": "/p/resync"}}})
        assert saved["ok"] and saved["pulse"]["port"] == 3340
        assert app.post("/api/settings", {"pulse": {"addresses": {"tap": "/p/tap"}}})["ok"]
        kept = app.json("/api/settings")["pulse"]
        assert kept["port"] == 3340 and kept["addresses"]["resync"] == "/p/resync" and kept["addresses"]["tap"] == "/p/tap"
        refused = app.post("/api/settings", {"pulse": {"port": 0}})
        assert refused["ok"] is False and refused["field"] == "pulse"
    finally:
        app.post("/api/settings", {"pulse": got["pulse_default"]})


def test_file_settings_moves_the_shaders_folder_and_the_add_menu_follows(app, tmp_path):
    # scoobiekw/MagicLumenSynth#266: where shaders are kept is a setting; a move takes them along
    got = app.json("/api/settings")["shaders_folder"]
    assert got["path"] == got["default"] and got["set"] is False
    isf = os.path.join(got["path"], "ISF", "Moved here")
    os.makedirs(isf, exist_ok=True)
    with open(os.path.join(isf, "Trek.fs"), "w", encoding="utf-8") as f:
        f.write('/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(1.0); }\n')
    new = str(tmp_path / "Shaders")
    try:
        r = app.post("/api/shaders_folder", {"path": new, "move": True})
        assert r["ok"] and r["root"] == new and r["moved"] == 1 and r["left"] == []
        assert r["shaders_folder"] == {"path": new, "default": got["default"], "set": True}
        assert os.path.isfile(os.path.join(new, "ISF", "Moved here", "Trek.fs"))
        assert app.json("/api/settings")["shaders_folder"]["path"] == new
        refused = app.post("/api/shaders_folder", {"path": os.path.join(new, "ISF", "x"), "move": True})
        assert refused["ok"] is False and "inside the Shaders folder" in refused["error"]
    finally:
        back = app.post("/api/shaders_folder", {"path": "", "move": True})
    assert back["ok"] and back["shaders_folder"]["set"] is False
    assert os.path.isfile(os.path.join(isf, "Trek.fs"))
    os.remove(os.path.join(isf, "Trek.fs"))
    app.post("/api/ffgl", {"action": "rescan"})


def test_file_settings_sets_the_history_budget_at_once_and_the_state_shows_it(app):
    got = app.json("/api/settings")
    assert got["history"] == got["history_defaults"] == {"budget_gb": 2.0}
    assert got["history_range"] == [0.25, 64.0]
    assert app.json("/api/state")["history_memory"] == {"used": 0, "budget": 2 * 1024 ** 3, "text": "",
                                                       "kept_by": []}       # no module keeps one
    try:
        assert app.post("/api/settings", {"history": {"budget_gb": 3}}) == {"ok": True,
                                                                           "history": {"budget_gb": 3.0}}
        assert app.json("/api/state")["history_memory"]["budget"] == 3 * 1024 ** 3
        refused = app.post("/api/settings", {"history": {"budget_gb": 100}})
        assert refused["ok"] is False and "0.25 to 64 GB" in refused["error"]
        assert app.json("/api/settings")["history"] == {"budget_gb": 3.0}
    finally:
        app.post("/api/settings", {"history": got["history_defaults"]})


def test_a_controller_sets_the_frame_rate_and_is_sent_what_it_runs_at(app):
    """The TouchOSC layout's FPS row: /lumensynth/frame_rate sets File > Settings' frame rate,
    and feedback sends it back with /lumensynth/fps, the readout."""
    needs_real_time(app)                    # as the other feedback test: macOS's software GL is too slow
    listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    listener.bind(("127.0.0.1", app.feedback_port))
    listener.settimeout(1.0)
    controller = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        assert app.control("/lumensynth/frame_rate", "50")["ok"]
        assert wait_for_target(app, 50)["setting"] == 50
        assert app.json("/api/settings")["frame_rate"]["rate"] == 50
        assert not app.control("/lumensynth/frame_rate", "48")["ok"]
        deadline, got = time.monotonic() + 10, {}
        while (("/lumensynth/frame_rate" not in got or " / 50 fps" not in got.get("/lumensynth/fps", [""])[0])
               and time.monotonic() < deadline):      # the two can come in separate packets (#379)
            controller.sendto(build_message("/lumensynth/sync"), ("127.0.0.1", app.osc_port))
            try:
                for addr, args in parse_packet(listener.recvfrom(65536)[0]):
                    got[addr] = args
            except socket.timeout:
                pass
        assert got["/lumensynth/frame_rate"] == ["50"]
        assert re.fullmatch(r"\d+ / 50 fps  \d+ ms", got["/lumensynth/fps"][0])
    finally:
        controller.close()
        listener.close()
        app.post("/api/settings", {"frame_rate": {"rate": 60, "headroom": 0.9}})
    assert wait_for_target(app, 60)["target"] == 60


def test_it_reopens_the_last_patch_at_start(tmp_path):
    needs_gl()
    (tmp_path / "last_patch.json").write_text(json.dumps(
        {"format": 1, "instances": [{"id": "mine", "module": "pattern", "params": {"spacing": 0.3}}], "wires": []}),
        encoding="utf-8")
    a = App(tmp_path)
    try:
        state = a.json("/api/state")
    finally:
        a.close()
    assert [i["id"] for i in state["instances"]] == ["mine"]
    assert next(p for p in state["instances"][0]["params"] if p["id"] == "spacing")["value"] == pytest.approx(0.3)


def test_the_page_shows_the_mixers_parameters_and_its_auto_fades_the_crossfade(tmp_path):
    needs_gl()
    (tmp_path / "last_patch.json").write_text(json.dumps(
        {"format": 1, "instances": [{"id": "mixer", "module": "mixer", "params": {"auto_length": "1"}}],
         "wires": []}), encoding="utf-8")
    a = App(tmp_path)
    try:
        params = {p["id"]: p for p in instance(a.json("/api/state"), "mixer")["params"]}
        assert params["mode"]["choices"] == blends.SHARED       # the Compositor's modes too (#811)
        assert params["crossfade"]["range"] == [0, 1] and params["crossfade"]["value"] == 0.5   # the middle: A and B at full
        assert params["auto"]["type"] == "trigger"
        assert params["auto"]["fade"] == {"parameter": "crossfade", "beats": "auto_length"}
        assert params["auto_length"]["choices"] == ["1", "2", "4", "8", "16"]
        assert a.control("/lumensynth/mixer/auto")["ok"]           # the page's Auto button
        end, value = time.monotonic() + 10, 0
        while value < 1 and time.monotonic() < end:     # one beat of 120 BPM: half a second
            time.sleep(0.1)
            value = next(p for p in instance(a.json("/api/state"), "mixer")["params"] if p["id"] == "crossfade")["value"]
    finally:
        a.close()
    assert value == pytest.approx(1.0)


def test_the_page_lists_a_compositors_layers_and_reorders_them_with_an_edit(tmp_path):
    needs_gl()
    (tmp_path / "last_patch.json").write_text(json.dumps(
        {"format": 3, "instances": [{"id": "pattern1", "module": "pattern"}, {"id": "color1", "module": "color"},
                                    {"id": "comp", "module": "compositor", "params": {"opacity2": 0.5}}],
         "wires": [{"from": ["pattern1", "picture"], "to": ["comp", "layer1"]},
                   {"from": ["color1", "picture"], "to": ["comp", "layer2"]}]}), encoding="utf-8")
    a = App(tmp_path)
    try:
        page = a.get("/")[0].decode("utf-8")
        assert "function layersList(" in page and '{op: "order", id: inst.id' in page
        comp = instance(a.json("/api/state"), "comp")
        names = {i["id"]: i["name"] for i in a.json("/api/state")["instances"]}
        assert comp["layers"] == [                                      # top first, with the spare
            {"port": "layer3", "number": 3, "wired": False, "source": None},
            {"port": "layer2", "number": 2, "wired": True, "source": names["color1"]},
            {"port": "layer1", "number": 1, "wired": True, "source": names["pattern1"]}]
        params = {p["id"]: p for p in comp["params"]}
        assert params["opacity2"]["value"] == 0.5 and params["mode1"]["choices"][0] == "alpha"
        assert {"opacity3", "mode3"} <= set(params)                    # the spare's, ready
        # the page's drag: the new order, top first, sent bottom first as an order edit
        assert a.post("/api/edit", {"edits": [{"op": "order", "id": "comp", "order": ["layer2", "layer1"]}]})["ok"]
        comp = instance(a.json("/api/state"), "comp")
        assert [lay["port"] for lay in comp["layers"]] == ["layer3", "layer1", "layer2"]
        assert a.control("/lumensynth/comp/order", 1, 2)["ok"]         # OSC's form, numbers bottom first
        assert [lay["port"] for lay in instance(a.json("/api/state"), "comp")["layers"]] == ["layer3", "layer2", "layer1"]
        assert not a.post("/api/edit", {"edits": [{"op": "order", "id": "comp", "order": 3}]})["ok"]
    finally:
        a.close()


def test_the_pane_layout_the_page_changes_is_saved_and_reopens_with_the_app(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        assert [w["id"] for w in a.json("/api/state")["layout"]["windows"]] == ["main"]    # the default
        moved = a.post("/api/layout", {"op": "window", "pane": "clock", "window": None})
        refused = a.post("/api/layout", {"op": "close_window", "window": "main"})
        time.sleep(1.5)                                 # the session saves the patch a second after a change
    finally:
        a.close()
    assert moved["ok"] and moved["layout"]["windows"][1] == {"id": "window2", "root": {"pane": "clock"}}
    assert refused["ok"] is False and refused["error"]
    b = App(tmp_path)
    try:
        assert b.json("/api/state")["layout"] == moved["layout"]
    finally:
        b.close()


def test_selecting_a_box_brings_the_parameters_tab_forward_and_tells_every_window(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        a.post("/api/layout", {"op": "tab", "pane": "parameters", "to": "groups"})
        a.post("/api/layout", {"op": "activate", "pane": "groups"})
        first = a.json("/api/state")["selection"]
        picked = a.post("/api/select", {"instance": "pattern1"})
        state = a.json("/api/state")
        a.post("/api/layout", {"op": "hide", "pane": "parameters"})
        again = a.post("/api/select", {"instance": "pattern2"})
        hidden = a.json("/api/state")
        refused = a.post("/api/select", {"instance": "nope"})
        none = a.post("/api/select", {"instance": None})            # a click on the node graph's background
        let_go = a.json("/api/state")
    finally:
        a.close()
    assert picked["ok"] and state["last_preview"] == "pattern1"
    def groups(node):
        return [node] if "tabs" in node else [g for c in node.get("children", []) for g in groups(c)]
    assert groups(state["layout"]["windows"][0]["root"]) == [
        {"tabs": ["groups", "parameters"], "active": "parameters"}]                # Parameters shows
    assert state["selection"]["instance"] == "pattern1" and state["selection"]["n"] > first["n"]
    assert again["ok"] and hidden["selection"] == {"instance": "pattern2", "n": state["selection"]["n"] + 1}
    assert "parameters" in [h["pane"] for h in hidden["layout"]["hidden"]]        # selecting doesn't unhide it
    assert none["ok"] and let_go["selection"] == {"instance": None, "n": hidden["selection"]["n"] + 1}
    assert let_go["last_preview"] == "pattern2"                                   # the Viewers go on showing it
    assert refused["ok"] is False and refused["error"]


def full_preview(app, output=None, after=-1, timeout=None):
    """The full preview (PNG bytes) of an Output (None: the first), from a frame after `after`."""
    query = "" if output is None else "?output=" + urllib.parse.quote(output)
    timeout, renderer = preview_wait(app, timeout)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        try:
            body, headers = app.get("/api/preview/full.png" + query)
        except urllib.error.HTTPError:          # no preview yet: the first ask starts it
            body, headers = None, {"X-Frame": "-1"}
        if int(headers["X-Frame"]) > after:
            return body, int(headers["X-Frame"])
        time.sleep(0.05)
    raise AssertionError(f"no full preview of {output} after frame {after} in {timeout:g} s on {renderer}")


def test_every_instance_has_a_thumbnail_and_there_is_no_main_view(app):
    for iid in ("interference1", "pattern1", "pattern2", "output1"):
        body, _ = preview(app, iid)
        assert Image.open(io.BytesIO(body)).size == (240, 135)
    with pytest.raises(urllib.error.HTTPError) as e:        # Viewers replaced the main view
        app.get("/api/preview/main.png")
    assert e.value.code == 404
    state = app.json("/api/state")
    assert "main" not in state and "preview_frame" not in state


def test_the_full_preview_shows_the_chosen_output_at_full_resolution(app):
    assert app.json("/api/state")["outputs"] == [{"id": "output1", "name": "Video Out"}]   # the rig's one Output
    body, _ = full_preview(app, "output1")
    image = Image.open(io.BytesIO(body))
    assert image.size == (320, 180)                                   # the canvas, not a thumbnail
    assert image.convert("L").getextrema()[1] > 0                     # the Composition: fringes, not black
    body, _ = full_preview(app)                                       # no choice: the first Output
    assert Image.open(io.BytesIO(body)).size == (320, 180)
    for nobody in ("pattern1", "nobody"):                             # not an Output
        with pytest.raises(urllib.error.HTTPError) as e:
            app.get("/api/preview/full.png?output=" + nobody)
        assert e.value.code == 404
    page, _ = app.get("/full?output=output1")
    assert b"full preview" in page


TWO_OUTPUTS = {"format": 3, "canvas": [64, 48],
               "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.1}},
                             {"id": "lit", "module": "video_out", "name": "Lit", "params": {"sender": "LS test lit"}},
                             {"id": "dark", "module": "video_out", "name": "Dark",
                              "params": {"sender": "LS test dark"}}],
               "wires": [{"from": ["pattern1", "phase"], "to": ["lit", "picture"]}]}


def test_with_several_outputs_the_full_preview_shows_the_one_chosen(tmp_path):
    needs_gl()
    patch = tmp_path / "two.json"
    patch.write_text(json.dumps(TWO_OUTPUTS), encoding="utf-8")
    a = App(tmp_path, None, "--patch", str(patch))
    try:
        assert a.json("/api/state")["outputs"] == [{"id": "lit", "name": "Lit"}, {"id": "dark", "name": "Dark"}]
        lit = Image.open(io.BytesIO(full_preview(a, "lit")[0])).convert("L")
        dark = Image.open(io.BytesIO(full_preview(a, "dark")[0])).convert("L")
        first = Image.open(io.BytesIO(full_preview(a)[0])).convert("L")
    finally:
        a.close()
    assert lit.size == dark.size == (64, 48)
    assert lit.getextrema()[1] > 0 and dark.getextrema()[1] == 0      # dark has nothing wired into it
    assert first.getextrema()[1] > 0                                 # the first Output: lit


def test_without_outputs_there_is_no_full_preview(tmp_path):
    needs_gl()
    (tmp_path / "last_patch.json").write_text(json.dumps(
        {"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}], "wires": []}), encoding="utf-8")
    a = App(tmp_path)
    try:
        assert a.json("/api/state")["outputs"] == []
        with pytest.raises(urllib.error.HTTPError) as e:
            a.get("/api/preview/full.png")
        assert e.value.code == 404
    finally:
        a.close()


# --- Parameters: the panel's change reaches the next frame and OSC feedback

def test_changing_a_parameter_in_the_panel_changes_the_next_frame_and_sends_feedback(app):
    needs_real_time(app)
    controller = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    listener.bind(("127.0.0.1", app.feedback_port))
    listener.settimeout(1.0)
    try:
        controller.sendto(build_message("/lumensynth/sync"), ("127.0.0.1", app.osc_port))
        listener.recvfrom(65536)                        # the controller's first sync
        before, _ = preview(app, "pattern1")
        done = app.control("/lumensynth/pattern1/spacing/norm", 0.8)
        assert done["ok"]
        after, _ = preview(app, "pattern1", after=done["frame"])
        got = {}                                        # the sync may still be arriving: wait for 0.8
        while got.get("/lumensynth/pattern1/spacing/norm") != [pytest.approx(0.8)]:
            for addr, args in parse_packet(listener.recvfrom(65536)[0]):
                got[addr] = args
    finally:
        controller.close()
        listener.close()
    assert after != before
    assert got["/lumensynth/pattern1/spacing/norm"] == [pytest.approx(0.8)]
    assert instance(app.json("/api/state"), "pattern1")["params"][1]["norm"] == pytest.approx(0.8)


def test_the_page_sees_a_modulated_parameters_live_value_moving_against_its_base(app):
    config = app.json("/api/config")["modulators"]
    assert "smooth_random" in config["shapes"] and "16 bars" in config["divisions"]
    assert app.control("/lumensynth/pattern1/angle", 10.0)["ok"]
    assert app.control("/lumensynth/pattern1/angle/mod/sync", 0)["ok"]           # free: 1 Hz
    assert app.control("/lumensynth/pattern1/angle/mod/depth", 0.25)["ok"]
    lives = set()
    for _ in range(10):
        angle = next(p for p in instance(app.json("/api/state"), "pattern1")["params"] if p["id"] == "angle")
        assert angle["value"] == 10.0                                            # the base stays put
        assert angle["mod"]["depth"] == 0.25 and angle["mod"]["shape"] == "sine"
        lives.add(angle["live"])
        time.sleep(0.05)
    assert len(lives) > 1 and all(-80.0 <= v <= 100.0 for v in lives)            # 10 +/- a quarter of 360


def test_a_control_the_host_doesnt_know_is_refused(app):
    assert app.control("/lumensynth/nobody/spacing", 1.0)["ok"] is False


def test_the_page_takes_its_addresses_and_limits_from_the_host(app):
    # "Python owns shared values": the page sends to the addresses /api/config gives, with
    # beats per bar's limit from the clock, and keeps no copy of them
    config = app.json("/api/config")
    control = config["control"]
    assert config["max_beats_per_bar"] == 16 and config["stage_white_range"] == [1800.0, 10000.0]
    param = control["param"].replace("{instance}", "pattern1").replace("{param}", "spacing")
    assert app.control(param, 0.03)["ok"]
    assert app.control(control["beats_per_bar"], 16)["ok"] and not app.control(control["beats_per_bar"], 17)["ok"]
    assert app.control(control["beats_per_bar"], 4)["ok"]
    assert app.control(control["stage_white"], 5200.0)["ok"]
    assert app.control(control["clock_priority"], "pulse", "resolume")["ok"]
    assert app.control(control["tap"])["ok"]
    assert app.control(control["fullscreen_toggle"])["ok"]
    assert app.control(control["measure_send"], "Tracker 1/x", 1)["ok"]
    tap = next(t["address"] for t in app.json("/api/state")["triggers"] if t["trigger"] == "tap")
    assert app.control(control["measure_trigger"] + "add", "Tracker 1/x", tap)["ok"]  # Triggers from Measurements
    assert app.control(control["measure_trigger"] + "remove", 0)["ok"]       # it was there to remove
    assert not app.control(control["measure_trigger"] + "remove", 0)["ok"]   # and is gone
    assert config["graph_box"] == node_graph.BOX        # the node graph's boxes: Tidy lays them out
    page, _ = app.get("/")
    assert b"/lumensynth/" not in page
    learn = config["midi_learn"]                # what MIDI learn takes, for the page's MIDI buttons
    assert learn == {"types": ["float", "choice", "toggle", "trigger"], "mod": ["depth", "rate", "gain", "attack", "release", "min", "max"]}
    assert app.post("/api/midi/learn", {"address": "/lumensynth/pattern1/angle/mod/depth"})["ok"]
    assert app.post("/api/midi/learn", {"address": None})["ok"]


def test_the_page_can_ask_whether_a_display_is_the_one_its_window_is_on(app):
    # before a Full Screen covers it, the page asks "are you sure?"
    assert app.post("/api/full_screen/check", {"display": "none"}) == {"ok": True, "name": None, "ui": False}


def test_the_page_takes_panes_buses_and_choice_labels_from_the_host(app):
    # "Python owns shared values": the pane ids, a Viewer pane's prefix and the default layout
    # (layout.py), the Router's buses and the labels of quantize and follows choices
    config = app.json("/api/config")
    panes = config["layout"]
    assert panes["fixed"] == ["clock", "groups", "parameters", "graph", "dmx", "audio", "shaders", "monitor", "now_playing", "cues"]   # no main view: Viewers
    assert panes["viewer_prefix"] == "viewer:"
    assert set(panes["names"]) == set(panes["fixed"]) | set(panes["optional"])     # optional: the Outputs window (#66)
    assert [w["id"] for w in panes["default"]["windows"]] == ["main"]
    assert config["router"]["buses"] == ["program", "preview"]
    assert config["router"]["names"] == {"program": "Program", "preview": "Preview"}
    labels = config["choice_labels"]
    assert {"immediate", "next_beat", "next_bar", "its_wire", "selected"} <= set(labels)
    assert config["quantizes"] == {"immediate": "Now", "next_beat": "Beat", "next_bar": "Bar"}
    page, _ = app.get("/")
    for copy in (b'"viewer:"', b'"next_bar"', b'"next_beat"', b'"immediate"', b'=== "selected"',
                 b'["program", "preview"]', b'pane: "clock"'):
        assert copy not in page, copy


def test_the_page_lists_saves_and_recalls_presets(app):
    control = app.json("/api/config")["control"]
    save, recall = (control[k].replace("{instance}", "pattern1") for k in ("preset_save", "preset_recall"))
    assert app.control("/lumensynth/pattern1/spacing", 0.05)["ok"]
    assert app.control(save, "Wide")["ok"]
    state = app.json("/api/state")
    assert instance(state, "pattern1")["presets"] == ["Default", "Wide"]
    assert instance(state, "pattern2")["presets"] == ["Default", "Wide"]             # the same module's
    assert instance(state, "interference1")["presets"] == ["Default"]
    assert app.control(recall.replace("pattern1", "pattern2"), "Wide")["ok"]
    spacing = next(p for p in instance(app.json("/api/state"), "pattern2")["params"] if p["id"] == "spacing")
    assert spacing["value"] == 0.05


def test_stage_white_is_set_from_the_page(app):
    assert app.control("/lumensynth/stage_white", 3200.0)["ok"]
    assert app.json("/api/state")["stage_white"] == 3200.0


# --- The clock panel

@pytest.mark.timing
def test_the_clock_shows_its_leader_bpm_and_beat_and_tap_sets_the_tempo(app):
    needs_real_time(app)
    # the priority this checks, set here: in CI's timing pass the test that sets it doesn't run first
    assert app.control(app.json("/api/config")["control"]["clock_priority"], "pulse", "resolume")["ok"]
    first = app.json("/api/state")["clock"]
    time.sleep(0.3)
    clock = app.json("/api/state")["clock"]
    assert clock["leader"] == "tap" and clock["bpm"] == pytest.approx(120.0)
    assert clock["beat"] > first["beat"]                            # it runs
    ids = [s["id"] for s in clock["sources"]]
    assert ids[:2] == ["pulse", "resolume"] and "link" in ids and ids[-1] == "tap"
    for _ in range(4):                                               # 0.3 s apart: 200 BPM
        app.control("/lumensynth/tap")
        time.sleep(0.3)
    assert app.json("/api/state")["clock"]["bpm"] == pytest.approx(200.0, rel=0.1)


def test_the_midi_clock_sources_are_on_the_clock(app):
    state = app.json("/api/state")
    assert state["midi"]["rtpmidi"]["running"] and state["midi"]["rtpmidi"]["port"] == app.rtpmidi_port
    has_usb = importlib.util.find_spec("rtmidi") is not None
    assert ("usb_midi" in [s["id"] for s in state["clock"]["sources"]]) == has_usb
    assert state["osc"]["running"] and state["osc"]["port"] == app.osc_port


def until(check, timeout=5.0):
    end = time.monotonic() + timeout
    while not check() and time.monotonic() < end:
        time.sleep(0.05)
    return check()


def test_the_page_learns_a_midi_cc_for_a_parameter_shows_the_mapping_and_clears_it(app):
    """A controller on rtpMIDI (packets to its data port, the one after rtpmidi_port)."""
    def cc(number, value):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(rtp([0xB0, number, value]), ("127.0.0.1", app.rtpmidi_port + 1))

    def curl():
        return next(p for p in instance(app.json("/api/state"), "pattern1")["params"] if p["id"] == "curl")["value"]

    assert app.post("/api/midi/learn", {"address": "/lumensynth/pattern1/nothing"})["ok"] is False
    assert app.post("/api/midi/learn", {"address": "/lumensynth/pattern1/curl"})["ok"]
    learning = app.json("/api/state")["midi"]
    assert learning["learning"] == "/lumensynth/pattern1/curl"
    assert 0 < learning["learning_left"] <= 10                     # the page counts down to the host giving up
    cc(74, 64)
    assert until(lambda: app.json("/api/state")["midi"]["mappings"])
    state = app.json("/api/state")["midi"]
    assert state["learning"] is None
    assert state["mappings"] == [{"target": "/lumensynth/pattern1/curl", "port": "rtpmidi", "message": "cc",
                                  "channel": 1, "number": 74}]
    cc(74, 127)                                                     # curl runs -1 .. 1
    assert until(lambda: curl() == pytest.approx(1.0))
    assert app.post("/api/midi/clear", {"address": "/lumensynth/pattern1/curl"})["ok"]
    assert app.json("/api/state")["midi"]["mappings"] == []
    assert app.post("/api/midi/learn", {"address": "/lumensynth/pattern1/curl"})["ok"]
    assert app.post("/api/midi/learn", {"address": None})["ok"]     # cancels
    assert app.json("/api/state")["midi"]["learning"] is None
    assert app.json("/api/state")["midi"]["learning_left"] is None
    assert app.post("/api/midi/learn", {"address": "/lumensynth/pattern1/curl", "value": 0.5})["ok"]
    assert app.json("/api/state")["midi"]["learning_value"] == 0.5  # a button that sets curl to 0.5


def test_the_app_asks_resolume_for_its_tempo_and_follows_the_answers(tmp_path):
    """The status check runs from start, beside the OSC server: a socket plays Resolume's OSC
    input, set over OSC, and answers each `?` on Resolume's output port (not to the asker), as
    Resolume Arena 7.29 does. Resolume leads at its tempo; quitting the app stops the asking."""
    needs_gl()
    resolume = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    resolume.bind(("127.0.0.1", 0))
    resolume.settimeout(5.0)
    answers = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)     # Resolume's output: another socket
    output = free_udp_port()
    a = App(tmp_path)
    try:
        assert a.json("/api/state")["resolume"]["running"]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as controller:
            for address, value in (("resolume_listen_port", output), ("resolume_port", resolume.getsockname()[1])):
                controller.sendto(build_message(f"/lumensynth/{address}", value), ("127.0.0.1", a.osc_port))
        end = time.monotonic() + 10
        while a.json("/api/state")["clock"]["leader"] != "resolume":
            assert time.monotonic() < end, a.json("/api/state")["resolume"]
            data, _ = resolume.recvfrom(65536)
            assert list(parse_packet(data)) == [("/composition/tempocontroller/tempo", ["?"])]
            answers.sendto(build_message("/composition/tempocontroller/tempo", 0.16227), ("127.0.0.1", output))
            time.sleep(0.05)
        source = next(s for s in a.json("/api/state")["clock"]["sources"] if s["id"] == "resolume")
        assert source["bpm"] == pytest.approx(97.89, abs=0.01)
    finally:
        a.close()
        answers.close()
    resolume.settimeout(1.5)
    with pytest.raises(socket.timeout):
        while True:                                     # a query already on its way, then none
            resolume.recvfrom(65536)
    resolume.close()


# --- Canvas size

def test_choosing_a_canvas_size_runs_the_patch_at_it(app):
    needs_real_time(app)
    done = app.post("/api/canvas", {"width": 1280, "height": 960})
    assert done["ok"], done
    body, _ = full_preview(app, "output1", after=done["frame"])
    assert Image.open(io.BytesIO(body)).size == (1280, 960)         # the full preview: the whole canvas
    body, _ = preview(app, "pattern1", after=done["frame"])
    assert Image.open(io.BytesIO(body)).size == (180, 135)          # thumbnails fit 240 x 135
    assert app.json("/api/state")["canvas"] == [1280, 960]
    assert app.post("/api/canvas", {"width": 0, "height": 480})["ok"] is False


@pytest.mark.parametrize("width, height", [(0, 480), (640, 0), (1 << 20, 480),       # past any card's limit
                                           (640.5, 480), ("wide", 480), (None, 480), (True, 480)])
def test_a_canvas_that_isnt_one_is_refused_and_says_why(app, width, height):
    before = app.json("/api/state")["canvas"]
    done = app.post("/api/canvas", {"width": width, "height": height})
    assert done["ok"] is False and "canvas" in done["error"]
    assert app.json("/api/state")["canvas"] == before


def test_a_custom_canvas_is_typed_in_and_listed_while_it_runs(app):
    # scoobiekw/MagicLumenSynth#353: Edit > Canvas size > Custom... takes any size up to the most
    needs_real_time(app)
    config = app.json("/api/config")
    assert config["max_canvas"] >= 8192             # what the card draws, a side (#970)
    assert config["control"]["canvas"] == "/lumensynth/canvas"
    try:
        done = app.post("/api/canvas", {"width": "1000", "height": "300"})     # as the dialog's fields give them
        assert done["ok"], done
        assert app.json("/api/state")["canvas"] == [1000, 300]
        edit = next(m["items"] for m in app.json("/api/menu?window=main")["menus"] if m["label"] == "Edit")
        sizes = next(i for i in edit if i.get("label") == "Canvas size")["items"]
        assert next(i for i in sizes if i.get("checked"))["label"] == "1000 × 300"
        assert sizes[-1]["action"] == "canvas_custom" and sizes[-1]["args"] == {"width": 1000, "height": 300}
        page, _ = app.get("/")
        assert b"canvas_custom:" in page                # the page carries the action out
    finally:
        app.post("/api/canvas", {"width": 1920, "height": 1080})


# --- Live edits (#66)

def test_the_page_edits_the_running_patch_and_a_bad_edit_changes_nothing(tmp_path):
    needs_gl()
    thumbnails_on_air(tmp_path)
    a = App(tmp_path)
    try:
        needs_real_time(a)
        ids = [i["id"] for i in a.json("/api/state")["instances"]]
        done = a.post("/api/edit", {"edits": [
            {"op": "add_instance", "instance": {"module": "pattern", "id": "pattern9"}},
            {"op": "add_wire", "from": ["pattern9", "phase"], "to": ["interference1", "beam_b"]}]})
        assert done["ok"] and done["added"] == ["pattern9"], done     # the page selects it (#436)
        state = a.json("/api/state")
        assert [i["id"] for i in state["instances"]] == ids + ["pattern9"]
        preview(a, "pattern9", after=done["frame"])
        refused = a.post("/api/edit", {"edits": [{"op": "add_wire", "from": ["pattern9", "phase"],
                                                  "to": ["interference1", "beam_z"]}]})
        assert refused["ok"] is False and "beam_z" in refused["error"]
        assert a.post("/api/edit", {"edits": [{"op": "remove_instance", "id": "pattern9"}]})["ok"]
        assert a.post("/api/edit", {"edits": "not a list"})["ok"] is False
        assert [i["id"] for i in a.json("/api/state")["instances"]] == ids
    finally:
        a.close()


def test_a_box_added_or_moved_to_a_position_leaves_the_boxes_without_one_where_they_are(tmp_path):
    # #436: places() lays out the boxes without a position below every box with one, so the first
    # box added at a click (or moved) pushed the starter patch's boxes down, out of view. /api/edit
    # pins them where they are drawn in the same batch: one undo step, named for what it did
    needs_gl()
    a = App(tmp_path)
    try:
        needs_real_time(a)
        def drawn():
            return {b["id"]: b["place"] for b in a.json("/api/state")["graph"]["instances"]}
        def unplaced():
            return [b["id"] for b in a.json("/api/state")["graph"]["instances"] if b["position"] is None]
        assert unplaced(), "the starter patch's boxes have no position"
        was = drawn()
        done = a.post("/api/edit", {"edits": [{"op": "add_instance", "instance": {"module": "pattern", "position": [300, 900]}}]})
        assert done["ok"], done
        now = drawn()
        (new,) = done["added"]
        assert now[new] == [300, 900]
        def near(a, b):                                         # pins round to whole units
            return a.keys() == b.keys() and all(abs(a[i][0] - b[i][0]) <= 0.5 and abs(a[i][1] - b[i][1]) <= 0.5 for i in a)
        assert near({i: now[i] for i in was}, was)              # nothing else moved
        assert a.json("/api/state")["history"]["undo"].startswith("Add ")
        assert a.post("/api/edit", {"edits": [{"op": "undo"}]})["ok"]
        assert drawn() == was and len(unplaced()) == len(was)   # as it was: positions taken away again
        moved = unplaced()[0]
        assert a.post("/api/edit", {"edits": [{"op": "place", "id": moved, "position": [0, 2000]}]})["ok"]
        assert near({i: p for i, p in drawn().items() if i != moved}, {i: p for i, p in was.items() if i != moved})
        assert a.json("/api/state")["history"]["undo"].startswith("Move ")
    finally:
        a.close()


def test_tidy_lays_out_every_box_and_its_undo_puts_back_exactly_what_was_there(tmp_path):
    # #131: Tidy is one edit of place ops; since #247 it is one ordinary undo step (Edit > Undo
    # Tidy, Ctrl+Z, posted as {"op": "undo"}), restoring every position, taking it away from the
    # boxes that had none; Tidy on a tidy patch changes nothing
    needs_gl()
    a = App(tmp_path)
    try:
        needs_real_time(a)
        assert a.post("/api/edit", {"edits": [{"op": "place", "id": "pattern1", "position": [900, 700]}]})["ok"]
        def positions():                                        # every box's, the rig's Groups' too (#246)
            graph = a.json("/api/state")["graph"]
            return {**{b["id"]: b["position"] for b in graph["instances"]},
                    **{g["id"]: g.get("position") for g in graph.get("groups", [])}}
        before = positions()
        assert before["pattern1"] == [900, 700] and None in before.values()      # the rig places none
        done = a.post("/api/graph/tidy", {})
        assert done["ok"], done
        assert "undo" not in done                               # no Undo Tidy of its own
        tidy = positions()
        assert None not in tidy.values() and tidy["pattern1"] != [900, 700]
        assert done["positions"] == tidy                        # so the page knows its Tidy's own change
        edit_menu = next(m for m in a.json("/api/menu?window=main")["menus"] if m["id"] == "edit")["items"]
        undo = next(i for i in edit_menu if i.get("label") == "Undo Tidy")
        assert (undo["action"], undo.get("enabled", True)) == ("graph_undo", True)
        again = a.post("/api/graph/tidy", {})
        assert again["ok"] and positions() == tidy                               # already tidy
        assert a.post("/api/edit", {"edits": [{"op": "undo"}]})["ok"]
        assert positions() == before
        assert a.json("/api/state")["history"] == {"undo": "Move Pattern A", "redo": "Tidy"}
        assert a.post("/api/edit", {"edits": [{"op": "redo"}]})["ok"]
        assert positions() == tidy
    finally:
        a.close()


def test_the_node_graph_pane_undoes_on_ctrl_z_and_its_tidy_button_always_tidies():
    # #247: the graph pane's keys send the host's undo and redo; the old Undo Tidy button is gone
    page = page_source.page_text()
    start = page.index("const graphPane = (() => {")
    pane = page[start:page.index("\n})();", start)]
    assert "Undo Tidy" not in page
    assert 'edit([{op: "undo"}])' in pane and 'edit([{op: "redo"}])' in pane
    assert 'keyBindings.on("graph_undo", () => { undo(); })' in pane and 'keyBindings.on("graph_redo", () => { redo(); })' in pane
    assert 'graph_undo:' in page and 'graph_redo:' in page     # Edit > Undo / Redo


# --- What runs (#69): static thumbnails, dimmed while idle

def test_thumbnails_are_static_refresh_after_an_edit_and_say_while_their_instance_is_idle(tmp_path):
    needs_gl()
    thumbnails_on_air(tmp_path)
    a = App(tmp_path)
    try:
        needs_real_time(a)
        done = a.post("/api/edit", {"edits": [{"op": "add_instance", "instance": {"module": "pattern",
                                                                                  "id": "pattern9"}}]})
        assert done["ok"], done
        preview(a, "pattern9", after=done["frame"])     # an idle instance's thumbnail, for the edit
        idle = {i["id"]: i["idle"] for i in a.json("/api/state")["instances"]}
        assert idle["pattern9"] and not any(idle[i] for i in ("interference1", "pattern1", "pattern2", "output1"))
                                                        # nothing on air reads pattern9; Router A's Program does
        time.sleep(thumbs.THUMB_SETTLE + 0.5)
        _, settled = preview(a, "pattern9")
        time.sleep(0.5)
        assert preview(a, "pattern9")[1] == settled     # static: no new frame without an edit
        done = a.control("/lumensynth/pattern9/spacing", 0.3)
        assert done["ok"]
        preview(a, "pattern9", after=done["frame"])
    finally:
        a.close()


def test_thumbnails_pause_while_an_output_is_on_air_and_catch_up_when_settings_allow(tmp_path):
    """By default no thumbnail is worked out or read back again while an Output is on air (the
    starter rig's is): the page is told they're paused, and each keeps its last. An instance with
    none yet (the patch opened, a module added) gets one, once. File > Settings > Thumbnails turns
    them back on, and an edit made meanwhile gets its thumbnail then."""
    needs_gl()
    a = App(tmp_path)
    try:
        needs_real_time(a)
        assert a.json("/api/settings")["thumbnails"] == {"on_air": False}
        _, first = preview(a, "pattern1")                                   # the patch opened: one each
        done = a.post("/api/edit", {"edits": [{"op": "add_instance", "instance": {"module": "pattern",
                                                                                  "id": "pattern9"}}]})
        assert done["ok"], done
        preview(a, "pattern9", after=done["frame"])                         # a module added: one
        done = a.control("/lumensynth/pattern1/spacing", 0.3)
        assert done["ok"]
        time.sleep(thumbs.THUMB_SETTLE + 1.0)
        state = a.json("/api/state")
        assert state["thumbs_paused"] is True
        assert instance(state, "pattern1")["thumb_frame"] == first          # kept, not read back
        assert a.post("/api/settings", {"thumbnails": {"on_air": True}})["thumbnails"] == {"on_air": True}
        preview(a, "pattern1", after=done["frame"])                         # caught up
        assert a.json("/api/state")["thumbs_paused"] is False
        assert settings.read_thumbnails(str(tmp_path)) == {"on_air": True}  # kept for the next start
    finally:
        a.close()


# --- Beside Magic Moire Studio

def test_it_runs_beside_magic_moire_studio_even_on_the_same_http_port(tmp_path):
    port = free_tcp_port()
    env = {**os.environ, "PORT": str(port), "MOIRE_CONFIG_DIR": str(tmp_path / "mms"), "MOIRE_NO_BROWSER": "1"}
    os.makedirs(tmp_path / "mms")
    (tmp_path / "mms" / "settings.json").write_text('{"osc_enabled": false, "check_updates": false}')
    mms = subprocess.Popen([sys.executable, os.path.join(MMS_ROOT, "moire_studio.py"), "--no-browser"], cwd=MMS_ROOT,
                           env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    lumen = None
    try:
        end = time.monotonic() + STARTUP
        while True:
            try:                    # its page: /api/config looks up the computer's own addresses, which
                                    # took 70 s on GitHub's macOS runners
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1)
                break
            except OSError:
                assert time.monotonic() < end, "Magic Moire Studio didn't start"
                time.sleep(0.2)
        lumen = App(tmp_path / "lumen", port)
        assert lumen.url != f"http://127.0.0.1:{port}"                  # took the next port
        assert b"Magic LumenSynth" in lumen.get("/")[0]
        mms_page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5).read()
        assert b"Magic Moire Studio" in mms_page
    finally:
        if lumen:
            lumen.close()
        mms.kill()
        mms.wait()


def test_the_http_server_starts_without_looking_up_the_computers_name(monkeypatch):
    """HTTPServer looks it up (socket.getfqdn) as it binds; where that gets no answer (GitHub's
    macOS runners) the app didn't serve for over 30 s."""
    def no_lookup(*args):
        raise AssertionError("looked up the computer's name")
    monkeypatch.setattr(socket, "getfqdn", no_lookup)
    server = lumen_app._Server(("127.0.0.1", 0), lumen_app.BaseHTTPRequestHandler)
    try:
        assert server.server_port == server.server_address[1] > 0
    finally:
        server.server_close()


def test_its_ports_settings_folder_and_title_are_its_own():
    """The spec's names and ports (#47), none of them Magic Moire Studio's."""
    assert (window.TITLE, app_window.TITLE) == ("Magic LumenSynth", "Magic Moire Studio")
    assert (lumen_app.HTTP_PORT, osc.OSC_PORT, feedback.FEEDBACK_PORT) == (8775, 9010, 9011)
    mms = app_state.DEFAULT_SETTINGS
    assert {osc.OSC_PORT, feedback.FEEDBACK_PORT}.isdisjoint({mms["osc_port"], mms["osc_feedback_port"]})
    assert settings.FOLDER == "MagicLumenSynth"


def test_the_page_lists_the_group_library_and_the_deprecated_look_addresses_still_save_and_load(tmp_path):
    needs_gl()
    (tmp_path / "last_patch.json").write_text(json.dumps(
        {"format": 2, "instances": [{"id": "router1", "module": "router"},
                                    {"id": "pattern1", "module": "pattern", "params": {"spacing": 0.05}}],
         "wires": [{"from": ["pattern1", "picture"], "to": ["router1", "input1"]}]}), encoding="utf-8")
    a = App(tmp_path)
    try:
        needs_real_time(a)
        control = a.json("/api/config")["control"]
        look, save = (control[k].replace("{instance}", "router1") for k in ("look", "look_save"))
        state = a.json("/api/state")
        names = [g["name"] for g in state["group_library"]]
        assert set(rig.LOOKS) <= set(names)                                 # the built-in Looks are built-in Groups
        assert instance(state, "router1")["inputs"] == ["input1", "input2"]   # where /look can go
        assert a.control(save, 1, "Wide")["ok"]                             # Save chain to library
        assert "Wide" in [g["name"] for g in a.json("/api/state")["group_library"]]
        done = a.control(look, 2, "Wide")
        assert done["ok"]
        preview(a, "pattern2", after=done["frame"])                          # the copy runs
        assert instance(a.json("/api/state"), "router1")["inputs"] == ["input1", "input2", "input3"]
        assert a.post("/api/midi/learn", {"address": look, "args": [1, "Wide"]})["ok"]
        assert a.json("/api/state")["midi"]["learning_args"] == [1, "Wide"]
    finally:
        a.close()


# --- Viewers (#75): raw frames over a WebSocket

def viewer_socket(app):
    """A page's WebSocket to the Viewer feed (GET /api/viewers), past the handshake."""
    host, port = app.url.split("//")[1].split(":")
    sock = socket.create_connection((host, int(port)), timeout=10)
    sock.sendall(b"GET /api/viewers HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                 b"Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nSec-WebSocket-Version: 13\r\n\r\n")
    head = b""
    while b"\r\n\r\n" not in head:
        head += sock.recv(1)
    assert head.startswith(b"HTTP/1.1 101")
    assert b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in head          # RFC 6455's worked example
    return sock


def ws_text(sock, obj):
    """Send a page's (masked) text message."""
    data, mask = json.dumps(obj).encode(), b"\x07\x01\x02\x03"
    assert len(data) < 126
    sock.sendall(bytes([0x81, 0x80 | len(data)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))


def ws_frames(sock, seconds):
    """The Viewer frames that arrive in `seconds`: [(viewer, w, h, frame, rgb bytes)]."""
    def exact(n):
        buf = b""
        while len(buf) < n:
            chunk = sock.recv(n - len(buf))
            assert chunk, "the feed closed"
            buf += chunk
        return buf

    out, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        b0, b1 = exact(2)
        n = b1 & 0x7F
        if n == 126:
            n = int.from_bytes(exact(2), "big")
        elif n == 127:
            n = int.from_bytes(exact(8), "big")
        payload = exact(n)
        assert b0 == 0x82
        w, h, frame, name = (int.from_bytes(payload[i:i + 4], "little") for i in range(0, 16, 4))
        out.append((payload[16:16 + name].decode(), w, h, frame, payload[16 + name:]))
    return out


def test_a_viewer_showing_a_trackers_picture_picks_its_dye(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        done = a.post("/api/edit", {"edits": [
            {"op": "add_instance", "instance": {"module": "tracker", "id": "tracker1"}},
            {"op": "add_instance", "instance": {"module": "viewer", "id": "viewer1"}},
            {"op": "add_instance", "instance": {"module": "viewer", "id": "viewer2"}},
            {"op": "add_wire", "from": ["tracker1", "picture"], "to": ["viewer1", "picture"]},
            {"op": "add_wire", "from": ["tracker1", "mask"], "to": ["viewer2", "picture"]}]})
        assert done["ok"], done
        picks = {v["id"]: v["picks"] for v in a.json("/api/state")["viewers"]}
        assert picks["viewer1"] == "hue" and not picks["viewer2"]
    finally:
        a.close()


def test_a_viewer_showing_a_keys_picture_picks_its_key_color(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        done = a.post("/api/edit", {"edits": [
            {"op": "add_instance", "instance": {"module": "key", "id": "key1"}},
            {"op": "add_instance", "instance": {"module": "viewer", "id": "viewer1"}},
            {"op": "add_instance", "instance": {"module": "viewer", "id": "viewer2"}},
            {"op": "add_wire", "from": ["key1", "picture"], "to": ["viewer1", "picture"]},
            {"op": "add_wire", "from": ["key1", "matte"], "to": ["viewer2", "picture"]}]})
        assert done["ok"], done
        picks = {v["id"]: v["picks"] for v in a.json("/api/state")["viewers"]}
        assert picks["viewer1"] == "color" and not picks["viewer2"]
    finally:
        a.close()


def test_a_viewer_following_an_output_names_it_and_says_when_it_is_gone(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        done = a.post("/api/edit", {"edits": [
            {"op": "add_instance", "instance": {"module": "pattern", "id": "pattern9"}},
            {"op": "add_instance", "instance": {"module": "video_out", "id": "out9", "name": "Stage"}},
            {"op": "add_instance", "instance": {"module": "viewer", "id": "viewer9",
                                                "params": {"follows": "output", "output": "out9"}}},
            {"op": "add_wire", "from": ["pattern9", "phase"], "to": ["out9", "picture"]}]})
        assert done["ok"], done
        state = a.json("/api/state")
        v = next(v for v in state["viewers"] if v["id"] == "viewer9")
        assert (v["follows_label"], v["shows"]) == ("Stage", "pattern9")
        offered = instance(state, "viewer9")["outputs"]
        assert {"name": "out9", "label": "Stage"} in offered
        assert a.post("/api/edit", {"edits": [{"op": "remove_instance", "id": "out9"}]})["ok"]
        v = next(v for v in a.json("/api/state")["viewers"] if v["id"] == "viewer9")
        assert (v["follows_label"], v["shows"]) == ("its wire (no Output out9)", None)
    finally:
        a.close()


def test_a_shown_viewer_pane_gets_raw_frames_at_its_refresh_cap_and_runs_what_it_shows(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        needs_real_time(a)
        done = a.post("/api/edit", {"edits": [
            {"op": "add_instance", "instance": {"module": "pattern", "id": "pattern9"}},
            {"op": "add_instance", "instance": {"module": "viewer", "id": "viewer1", "params": {"refresh_cap": 10}}},
            {"op": "add_wire", "from": ["pattern9", "phase"], "to": ["viewer1", "picture"]}]})
        assert done["ok"], done
        state = a.json("/api/state")
        assert [v for v in state["viewers"] if v["id"] == "viewer1"] == [{"id": "viewer1", "name": "Viewer 1", "follows": "its_wire", "follows_label": "its wire",
                                     "refresh_cap": 10.0, "shows": "pattern9", "picks": False, "offered": 0, "sent": 0, "dropped": 0}]
        assert instance(state, "pattern9")["idle"]                  # no page shows viewer1 yet
        sock = viewer_socket(a)
        ws_text(sock, {"show": {"viewer1": [64, 64]}})
        ws_frames(sock, 0.5)                                        # settling in
        got = ws_frames(sock, 2.0)
        assert 14 <= len(got) <= 22                                 # 10 a second
        assert {(v, w, h) for v, w, h, _, _ in got} == {("viewer1", 64, 36)}   # the pane, at the canvas's shape
        assert all(len(rgb) == 64 * 36 * 3 for *_, rgb in got)
        assert not instance(a.json("/api/state"), "pattern9")["idle"]          # shown: it runs
        ws_text(sock, {"show": {}})
        time.sleep(0.3)
        assert instance(a.json("/api/state"), "pattern9")["idle"]
        sock.close()
    finally:
        a.close()


def test_a_clicked_instance_becomes_the_last_preview(tmp_path):
    needs_gl()
    a = App(tmp_path)
    try:
        assert a.post("/api/last_preview", {"instance": "pattern2"}) == {"ok": True}
        assert a.json("/api/state")["last_preview"] == "pattern2"
        assert a.post("/api/last_preview", {"instance": "nobody"})["ok"] is False
    finally:
        a.close()


# --- The node graph (#77)

def graph_wires(wires):
    return sorted((tuple(w["from"]), tuple(w["to"])) for w in wires)


def test_the_graph_panes_edits_are_saved_as_the_graph_shows_them(tmp_path):
    """The page's graph pane: drop a Pattern clear of the wires, wire it, drop a Mixer on the
    wire, unwire, remove, move a box. The patch saved in the settings folder is what it shows."""
    needs_gl()
    (tmp_path / "last_patch.json").write_text(json.dumps(
        {"format": 3, "instances": [{"id": "pattern1", "module": "pattern"}, {"id": "router1", "module": "router"}],
         "wires": [{"from": ["pattern1", "picture"], "to": ["router1", "input1"]}]}), encoding="utf-8")
    a = App(tmp_path)
    try:
        shown = a.json("/api/state")["graph"]
        router = next(i for i in shown["instances"] if i["id"] == "router1")
        assert [p["id"] for p in router["inputs"]] == ["input1", "input2"]
        assert shown["wires"] == [{"from": ["pattern1", "picture"], "to": ["router1", "input1"],
                                   "kind": "picture", "feedback": False}]
        assert {m["id"] for m in shown["modules"]} >= {"pattern", "interference", "router", "mixer", "viewer",
                                                         "video_out"}
        for edits in ([{"op": "add_instance", "instance": {"module": "pattern", "position": [20, 260]}}],
                      [{"op": "add_wire", "from": ["pattern2", "picture"], "to": ["router1", "input2"]}],
                      [{"op": "insert_instance", "instance": {"module": "mixer"}, "on": ["router1", "input2"]}],
                      [{"op": "remove_wire", "to": ["router1", "input1"]}],
                      [{"op": "remove_instance", "id": "pattern1"}],
                      [{"op": "place", "id": "router1", "position": [400, 40]}]):
            done = a.post("/api/edit", {"edits": edits})
            assert done["ok"], (edits, done)
        shown = a.json("/api/state")["graph"]
        time.sleep(1.5)                                 # the session saves the patch a second after a change
    finally:
        a.close()
    saved = json.loads((tmp_path / "last_patch.json").read_text(encoding="utf-8"))
    assert graph_wires(shown["wires"]) == graph_wires(saved["wires"]) == [
        (("mixer1", "picture"), ("router1", "input2")), (("pattern2", "picture"), ("mixer1", "a"))]
    assert {i["id"]: i["module"] for i in shown["instances"]} == {i["id"]: i["module"] for i in saved["instances"]}
    assert {i["id"]: i["position"] for i in shown["instances"]} == {
        i["id"]: i.get("position") for i in saved["instances"]} == {
        "router1": [400, 40], "pattern2": [20, 260], "mixer1": [20, 411]}    # pinned where drawn by the move (#436)


def test_each_instance_says_which_frame_its_static_thumbnail_is_from(tmp_path):
    """The graph pane fetches a box's thumbnail only when it changes (thumbs.py)."""
    needs_gl()
    thumbnails_on_air(tmp_path)
    a = App(tmp_path)
    try:
        iid = a.json("/api/state")["instances"][0]["id"]
        _, frame = preview(a, iid)
        assert instance(a.json("/api/state"), iid)["thumb_frame"] >= frame
    finally:
        a.close()


# --- Patches: the page opens, saves and starts patches (the Patches library in the settings folder)

MINE = {"format": 3, "canvas": [64, 48],
        "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.07}},
                      {"id": "output1", "module": "video_out", "params": {"sender": "LS test patches"}}],
        "wires": [{"from": ["pattern1", "phase"], "to": ["output1", "picture"]}]}


def instance_ids(app):
    return [i["id"] for i in app.json("/api/state")["instances"]]


def test_open_patch_lists_the_last_saved_first(tmp_path):
    """Not by name: the one being worked on is on top, and saving another over puts that there."""
    needs_gl()
    a = App(tmp_path)

    def listed():
        file = next(m for m in a.json("/api/menu?window=main")["menus"] if m["id"] == "file")
        opens = next(i for i in file["items"] if i.get("label") == "Open patch")["items"]
        return [i["label"] for i in opens if i.get("action") == "patch_open"]
    try:
        for age, name in enumerate(["beta", "Alpha", "gamma"]):
            assert a.post("/api/patch/save", {"name": name})["ok"]
            os.utime(tmp_path / "patches" / f"{name}.json", (1e9 + age, 1e9 + age))
        assert listed() == ["gamma", "Alpha", "beta"]
        assert a.post("/api/patch/save", {"name": "beta", "overwrite": True})["ok"]
        assert listed() == ["beta", "gamma", "Alpha"]
    finally:
        a.close()


def test_the_page_saves_lists_and_opens_patches_and_starts_a_new_one(tmp_path):
    needs_gl()
    (tmp_path / "last_patch.json").write_text(json.dumps(MINE), encoding="utf-8")
    a = App(tmp_path)
    try:
        state = a.json("/api/state")
        assert state["patches"] == [] and state["patch_name"] is None      # nothing saved yet
        saved = a.post("/api/patch/save", {"name": "Gig one"})
        assert saved["ok"] and saved["name"] == "Gig one"
        assert (tmp_path / "patches" / "Gig one.json").exists()
        mine = json.loads((tmp_path / "patches" / "Gig one.json").read_text(encoding="utf-8"))
        assert [i["id"] for i in mine["instances"]] == ["pattern1", "output1"]
        state = a.json("/api/state")
        assert state["patches"] == ["Gig one"] and state["patch_name"] == "Gig one"

        again = a.post("/api/patch/save", {"name": "gig ONE"})                 # over it: the page asks first
        assert again["ok"] is False and again["exists"] == "Gig one"
        assert a.post("/api/patch/save", {"name": "gig ONE", "overwrite": True})["ok"]
        for bad in ("", "a/b", "con", "x" * 65, None):
            refused = a.post("/api/patch/save", {"name": bad})
            assert refused["ok"] is False and refused["error"], bad

        new = a.post("/api/patch/new", {})
        assert new["ok"]
        assert instance_ids(a) == []                                           # a new patch is empty
        assert a.json("/api/state")["patch_name"] is None

        rig = a.post("/api/patch/open", {"name": "Starter rig", "bundled": True})
        assert rig["ok"] and rig["name"] is None                               # bundled: opened unsaved
        assert rig["about"] == {"description": bundled.STARTER_DESCRIPTION, "guide": None}
        assert a.post("/api/patch/guide", {"name": "Starter rig"}) == {"ok": False}   # no guide to open
        assert a.post("/api/patch/guide", {"name": "nobody"}) == {"ok": False}        # only a bundled one's
        assert instance_ids(a)[:4] == ["routera", "routerb", "mixer", "output1"]   # the rig (rig.py)
        assert a.json("/api/state")["patch_name"] is None
        assert a.post("/api/patch/open", {"name": "Gig one", "bundled": True})["ok"] is False   # not a bundled one
        menu_file = next(m for m in a.json("/api/menu?window=main")["menus"] if m["id"] == "file")
        opens = next(i for i in menu_file["items"] if i.get("label") == "Open patch")["items"]
        opens = [i for o in opens for i in o.get("items", [o])]                   # the bundled ones' submenus
        assert {"label": "Starter rig", "action": "patch_open", "args": {"name": "Starter rig", "bundled": True}}.items() \
            <= next(i for i in opens if i.get("label") == "Starter rig").items()
        mms = next(i for i in opens if i.get("label") == "Magic Moire Studio")
        assert mms["title"] == bundled.about("Magic Moire Studio")["description"]   # what it teaches, as its tooltip

        opened = a.post("/api/patch/open", {"name": "GIG one"})
        assert opened["ok"] and opened["name"] == "gig ONE"
        state = a.json("/api/state")
        assert [i["id"] for i in state["instances"]] == ["pattern1", "output1"]
        spacing = next(p for p in instance(state, "pattern1")["params"] if p["id"] == "spacing")
        assert spacing["value"] == pytest.approx(0.07) and state["canvas"] == [64, 48]
        assert state["patch_name"] == "gig ONE"
        missing = a.post("/api/patch/open", {"name": "nobody"})
        assert missing["ok"] is False and missing["error"]
        assert instance_ids(a) == ["pattern1", "output1"]                      # nothing changed
        time.sleep(1.5)                                 # the session saves the running patch a second after
    finally:
        a.close()
    last = json.loads((tmp_path / "last_patch.json").read_text(encoding="utf-8"))
    assert [i["id"] for i in last["instances"]] == ["pattern1", "output1"]     # last_patch.json still follows


def file_menu(app):
    menus = app.json("/api/menu?window=main")["menus"]
    return next(m for m in menus if m["id"] == "file")["items"]


def opening_asks(app):
    """What File > Open patch's items and Open file… ask first (None: they open at once)."""
    items = file_menu(app)
    opens = [i for i in next(i for i in items if i.get("label") == "Open patch")["items"] if i.get("action")]
    asks = {i.get("confirm") for i in opens + [next(i for i in items if i.get("label") == "Open file…")]}
    assert len(asks) == 1, asks                         # all alike
    return asks.pop()


def test_an_edit_marks_the_patch_unsaved_and_opening_another_then_asks_first(tmp_path):
    # scoobiekw/MagicLumenSynth#400: the header shows "Patch: Name •" while "unsaved"; Save, Save
    # as and Open clear it; File > Open patch and Open file… ask first only while it is set.
    needs_gl()
    (tmp_path / "last_patch.json").write_text(json.dumps(MINE), encoding="utf-8")
    a = App(tmp_path)
    try:
        assert a.json("/api/state")["unsaved"] is False                      # as it opened
        assert opening_asks(a) is None
        assert a.post("/api/patch/save", {"name": "Gig one"})["ok"]
        assert a.control("/lumensynth/pattern1/spacing", 0.2)["ok"]
        assert a.json("/api/state")["unsaved"] is True
        assert opening_asks(a) == menu.OPEN_PATCH_CONFIRM
        assert next(i for i in file_menu(a) if i.get("label") == "New patch")["confirm"] == menu.NEW_PATCH_CONFIRM
        assert a.post("/api/patch/save", {"name": "Gig one", "overwrite": True})["ok"]       # Save
        assert a.json("/api/state")["unsaved"] is False and opening_asks(a) is None
        assert a.post("/api/edit", {"edits": [{"op": "add_instance", "instance": {"module": "pattern", "id": "p2"}}]})["ok"]
        assert a.json("/api/state")["unsaved"] is True
        assert a.post("/api/patch/save", {"name": "Gig two"})["ok"]                          # Save as
        assert a.json("/api/state")["unsaved"] is False
        assert a.control("/lumensynth/pattern1/spacing", 0.4)["ok"]
        assert a.json("/api/state")["unsaved"] is True
        assert a.post("/api/canvas", {"width": 80, "height": 60})["ok"]                       # loaded again
        assert a.json("/api/state")["unsaved"] is True                                        # not opened
        assert a.post("/api/patch/open", {"name": "Gig one"})["ok"]                          # Open
        assert a.json("/api/state")["unsaved"] is False
        assert a.control("/lumensynth/pattern1/spacing", 0.5)["ok"]
        assert a.post("/api/patch/new", {})["ok"]                                            # a fresh patch
        assert a.json("/api/state")["unsaved"] is False and opening_asks(a) is None
        assert a.post("/api/patch/open", {"name": "Starter rig", "bundled": True})["ok"]
        assert a.json("/api/state")["unsaved"] is False
    finally:
        a.close()
    page = page_source.page_text()
    assert '(s.unsaved ? " •" : "")' in page                                 # the header's marker


# --- The menu bar (menu.py): built from what the host knows, drawn by the page

def test_the_page_opens_its_dialogs_through_the_menu_bar_outside_it():
    # dialog() is the menu bar's own; outside it the global `dialog` is the <dialog id="dialog">
    # element, so a bare call there throws instead of showing anything (FFGL Reload's error did)
    page = page_source.page_text()
    start = page.index("const menubar = (() => {")
    end = page.index("\n})();", start)
    outside = page[:start] + page[end:]
    assert not re.findall(r"(?<![.\w])dialog\(", outside)
    assert "menubar.dialog(\"Reload\"" in outside


def test_an_armed_midi_learn_is_amber_says_what_it_waits_for_and_esc_cancels_it_on_the_host():
    # #408: an armed learn showed only "…" and stayed armed until a control came
    page = page_source.page_text()
    assert re.search(r"button\.learning \{[^}]*background: var\(--warn\)", page)       # filled amber
    assert '<footer><span id="learning"></span>' in page                          # the status line's start
    assert "`Learning: ${learningWhat(midi, instances)} (Esc cancels${left})`" in page
    assert "updateMidiLearn(s.midi, s.instances)" in page
    start = page.index('addEventListener("keydown", e => {        // Esc cancels an armed learn')
    esc = page[start:page.index("}, true);", start)]
    assert 'e.key !== "Escape" || !midiLearning' in esc                    # only while learning
    assert "stopPropagation" not in esc and "preventDefault" not in esc    # a menu or dialog's Esc still works
    assert 'api("/api/midi/learn", {address: null})' in esc                # disarms the host's learn


def test_nothing_in_a_parameter_row_covers_its_modulator_or_midi_buttons():
    # The value cell holds the number box, the unit ('deg', 'turns/bar') and the ~ button. In a
    # fixed-width column a unit pushed ~ out under the MIDI buttons, so a click there started MIDI
    # learn instead of opening the modulator: that column must size to what it holds.
    page = page_source.page_text()
    columns = dict(re.findall(r"\n\s*(\.param(?:\.learnable)?) \{[^}]*?grid-template-columns: ([^;]+);", page))
    assert set(columns) == {".param", ".param.learnable"}
    for selector, tracks in columns.items():
        value = re.findall(r"minmax\([^)]*\)|\S+", tracks)[2]                 # label, slider, value[, MIDI]
        assert "max-content" in value or value in ("auto", "max-content"), (selector, tracks)
    # ~ goes in the value cell, beside the unit (not a rate's ÷2 ×2 line, the row's last child there)
    assert '(row.querySelector(":scope > .val") || row.lastChild).append(btn)' in page
    # that line takes the row's second line, and an open modulator panel the third
    assert re.search(r"\.param \.rates \{[^}]*grid-row: 2", page) and re.search(r"\.rates ~ \.modpanel \{[^}]*grid-row: 3", page)
    assert re.search(r"\.param \.val \{[^}]*white-space: nowrap", page)    # and stays on its line
    # in a narrow pane a list or text box shrinks rather than pushing MIDI out past the row's edge
    assert re.search(r"\.param > select, \.param > input \{[^}]*min-width: 0", page)
    # an open modulator panel takes the row's second line, so MIDI stays beside ~ (it comes after
    # the panel in the row, and would otherwise drop under it)
    assert re.search(r"\.modpanel \{[^}]*grid-row: 2", page)


def test_the_page_takes_its_menu_bar_from_the_host(app):
    bar = app.json("/api/menu?window=main")
    assert [m["label"] for m in bar["menus"]] == ["File", "Edit", "View", "Window", "Help"]
    view = next(m["items"] for m in bar["menus"] if m["label"] == "View")
    full = next(i for i in view if i.get("label") == "Full preview")
    assert [o["label"] for o in full["items"] if "items" in o] == ["Video Out"]       # the rig's one Output
    edit = next(m["items"] for m in bar["menus"] if m["label"] == "Edit")
    sizes = next(i for i in edit if i.get("label") == "Canvas size")["items"]
    presets = [i["args"] for i in sizes if i.get("action") == "canvas"][:len(lumen_app.CANVAS_SIZES)]
    assert presets == [{"width": w, "height": h} for w, h in lumen_app.CANVAS_SIZES]
    assert sizes[-1]["label"] == "Custom…"
    assert [m["label"] for m in app.json("/api/menu?window=window2")["menus"]] == ["View", "Window"]
    config = app.json("/api/config")
    assert config["version"] and config["settings_folder"]                          # for Help > About
    page, _ = app.get("/")
    assert b'"File"' not in page and b"Full preview" not in page                   # no copy in the page


def test_a_source_module_shows_what_it_receives_over_and_the_sources_found(app):
    assert app.post("/api/edit", {"edits": [{"op": "add_instance", "instance": {"module": "ndi_in", "id": "ndi9"}}]})["ok"]
    try:
        end = time.monotonic() + 10
        while time.monotonic() < end:
            inst = instance(app.json("/api/state"), "ndi9")
            if inst.get("source") and (inst["source"]["source"] or inst["source"]["error"]):
                break
            time.sleep(0.1)
        assert inst["receives_over"] == "NDI" and inst["names_source"] == "source"
        assert isinstance(inst["sources"], list)            # what this network has: none in CI
        assert inst["source"]["system"] == "ndi"            # waiting, or no NDI here: it says which
        assert inst["source"]["source"] or inst["source"]["error"]      # the source it found, or why none
    finally:
        app.post("/api/edit", {"edits": [{"op": "remove_instance", "id": "ndi9"}]})


def test_no_gl_serves_the_page_without_drawing(tmp_path):
    """--no-gl: no Host, as on a computer without GL 3.3 (needs no GL itself); the page says why."""
    a = App(tmp_path, None, "--no-gl")
    try:
        assert a.json("/api/config")["host_error"] == lumen_app.NO_GL_ERROR
        state = a.json("/api/state")
        assert state["host_error"] == lumen_app.NO_GL_ERROR and state["instances"] == []
        assert b"<html" in a.get("/")[0].lower()
    finally:
        a.close()


def test_audio_settings_are_kept_and_the_pane_reads_the_meters(app):
    """Audio in (MagicLumenSynth#123): the Audio pane's settings, its devices when asked, its meters."""
    got = app.json("/api/audio")
    assert got["settings"] == got["defaults"] and got["devices"] is None
    assert got["status"]["capturing"] is None and set(got["meters"]) == {"level", "low", "mid", "high"}
    assert isinstance(app.json("/api/audio?devices=1")["devices"], list)
    assert not app.post("/api/audio", {"settings": {"edges": [20, 4000, 250, 16000]}})["ok"]
    done = app.post("/api/audio", {"settings": {"trim": 6, "edges": [30, 200, 5000, 15000]}})
    assert done["ok"] and done["settings"]["trim"] == 6.0 and app.json("/api/audio")["settings"]["edges"][0] == 30.0
    gone = app.post("/api/audio", {"settings": {"device": "No such input", "api": ""}})
    assert not gone["ok"] and "No such input" in gone["error"]
    assert app.json("/api/audio")["status"]["error"] == gone["error"]
    assert app.post("/api/audio", {"settings": {"device": ""}})["ok"]
    assert not [m for m in app.json("/api/state")["measures"] if m["name"].startswith("audio/")]


def test_dmx_settings_are_kept_and_a_watched_universe_listens_and_shows_in_the_monitor(app):
    """DMX in (#121): the DMX pane's settings, the listener they start, and its monitor."""
    got = app.json("/api/dmx")
    assert got["settings"]["universes"] == [] and got["status"]["listening"] == {}
    assert not app.post("/api/dmx", {"settings": {"protocol": "midi"}})["ok"]
    done = app.post("/api/dmx", {"settings": {"protocol": "artnet", "universes": [0]}})
    assert done["ok"] and done["settings"]["universes"] == [0]
    port = app.json("/api/dmx")["status"]["listening"]["artnet"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(b"Art-Net\x00" + (0x5000).to_bytes(2, "little") + (14).to_bytes(2, "big")
                 + bytes([0, 0, 0, 0]) + (2).to_bytes(2, "big") + bytes([0, 51]), ("127.0.0.1", port))
    end = time.monotonic() + 5
    while time.monotonic() < end:
        seen = app.json("/api/dmx?protocol=artnet&universe=0")["monitor"]
        if seen["channels"][1] == 51:
            break
        time.sleep(0.05)
    assert seen["channels"][:2] == [0, 51] and seen["senders"][0]["ip"] == "127.0.0.1"
    state = app.json("/api/state")
    assert state["dmx"]["universes"] == [{"protocol": "artnet", "universe": 0, "group": "DMX Art-Net 0"}]
    assert not [m for m in state["measures"] if m["name"].startswith("dmx/")]     # too many to send 10 times a second
    spacing = app.json("/api/config")["control"]["param"].replace("{instance}", "pattern1").replace("{param}", "spacing")
    assert app.control(spacing + "/mod/source", "dmx/artnet/0/2")["ok"]     # a Follower on channel 2
    assert app.control(spacing + "/mod/shape", "off")["ok"]
    assert app.post("/api/dmx", {"settings": {"universes": []}})["ok"]
    assert app.json("/api/dmx")["status"]["listening"] == {}


# --- The Mapping (#65): its surfaces in the state, edited and kept in mapping files over HTTP

MAPPING_PATCH = {"format": 1, "canvas": [64, 48],
                 "instances": [{"id": "pattern1", "module": "pattern"},
                               {"id": "map1", "module": "mapping", "name": "Left", "params": {"sender": "Left"}}],
                 "wires": [{"from": ["pattern1", "picture"], "to": ["map1", "picture1"]}]}


def test_the_page_sees_a_mappings_surfaces_edits_them_and_keeps_mapping_files(tmp_path):
    needs_gl()
    patch = tmp_path / "mapped.json"
    patch.write_text(json.dumps(MAPPING_PATCH), encoding="utf-8")
    a = App(tmp_path, None, "--patch", str(patch))
    try:
        state = a.json("/api/state")
        m = instance(state, "map1")["mapping"]
        assert m["size"] == [64, 48] and [s["id"] for s in m["mapping"]["surfaces"]] == ["surface1"]
        assert {"id": "map1", "name": "Left"} in state["outputs"]
        edit = {"op": "map_points", "id": "map1", "surface": "surface1", "points": [[2, 0.75, 0.1]]}
        assert a.post("/api/edit", {"edits": [edit]})["ok"]
        assert instance(a.json("/api/state"), "map1")["mapping"]["mapping"]["surfaces"][0]["to"][1] == [0.75, 0.1]
        assert a.post("/api/mapping", {"action": "save", "instance": "map1", "name": "Venue"})["ok"]
        assert a.post("/api/mapping", {"action": "list"})["names"] == ["Venue"]
        assert a.json("/api/state")["mappings"] == ["Venue"]
        assert a.post("/api/edit", {"edits": [{"op": "map", "id": "map1", "mapping": {"surfaces": []}}]})["ok"]
        assert a.post("/api/mapping", {"action": "load", "instance": "map1", "name": "venue"})["ok"]
        assert instance(a.json("/api/state"), "map1")["mapping"]["mapping"]["surfaces"][0]["to"][1] == [0.75, 0.1]
        assert not a.post("/api/mapping", {"action": "load", "instance": "map1", "name": "Nowhere"})["ok"]
    finally:
        a.close()
    assert (tmp_path / "mappings" / "Venue.lsmap").exists()


def test_the_calibration_pane_shows_a_kept_scan_and_applies_it(tmp_path):
    # the Camera view (#343): a scan kept for Mapping "Left" (here a camera that sees the output
    # pixel for pixel), its info and picture, the printed markers, and Apply over HTTP
    needs_gl()
    xs, ys = np.meshgrid(np.arange(64), np.arange(48))
    corr = scan.Correspondence(np.dstack([xs, ys]).astype(np.int32), np.ones((48, 64), bool),
                               np.ones((48, 64), np.float32), (64, 48))
    white = np.full((48, 64), 0.5, np.float32)
    scanner.save(scanner.path_for(str(tmp_path), "Left"), scanner.Result(corr, white, white * 0, 0.1, 0.2, 0))
    patch = tmp_path / "mapped.json"
    patch.write_text(json.dumps(MAPPING_PATCH), encoding="utf-8")
    a = App(tmp_path, None, "--patch", str(patch))
    try:
        info = a.post("/api/scan", {"action": "info", "mapping": "map1"})["info"]
        assert info["camera_size"] == [64, 48] and info["coverage"] == 1
        png, headers = a.get("/api/scan/view.png?mapping=map1")
        assert headers["Content-Type"] == "image/png" and Image.open(io.BytesIO(png)).size == (64, 48)
        assert Image.open(io.BytesIO(a.get("/api/scan/markers.png")[0])).mode == "L"
        assert "marker" in a.post("/api/scan", {"action": "detect", "mapping": "map1"})["error"]
        quad = [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]
        assert a.post("/api/scan", {"action": "apply", "mapping": "map1", "surface": "surface1", "quad": quad,
                                    "rows": 4, "cols": 4})["ok"]
        s = instance(a.json("/api/state"), "map1")["mapping"]["mapping"]["surfaces"][0]
        assert np.allclose(s["to"], quad, atol=0.01) and s["mesh"]["rows"] == 4 and s["camera"]["quad"] == quad
        assert not a.post("/api/scan", {"action": "apply", "mapping": "map1", "surface": "nope", "quad": quad})["ok"]
    finally:
        a.close()


def test_the_page_sees_and_drags_a_mappings_keystone(tmp_path):
    # the keystone (#305): the state carries its frame, and the pane's drag (map_keystone in a
    # gesture) moves the corner pin and is one undo step
    needs_gl()
    patch = tmp_path / "mapped.json"
    patch.write_text(json.dumps(MAPPING_PATCH), encoding="utf-8")
    a = App(tmp_path, None, "--patch", str(patch))
    try:
        def m():
            return instance(a.json("/api/state"), "map1")["mapping"]
        assert m()["keystone"] == [[0, 0], [1, 0], [1, 1], [0, 1]]
        for x in (0.1, 0.2):                # as the pane's pump sends a drag: the gesture's start once
            start = [{"op": "map_gesture", "id": "map1", "gesture": "start"}] if x == 0.1 else []
            assert a.post("/api/edit", {"edits": start + [{"op": "map_keystone", "id": "map1", "points": [[1, x, 0]]}]})["ok"]
        assert a.post("/api/edit", {"edits": [{"op": "map_gesture", "id": "map1", "gesture": "end"}]})["ok"]
        assert m()["keystone"][0] == [0.2, 0] and m()["mapping"]["surfaces"][0]["to"][0] == pytest.approx([0.2, 0])
        assert a.post("/api/edit", {"edits": [{"op": "map_undo", "id": "map1"}]})["ok"]
        assert m()["mapping"]["surfaces"][0]["to"][0] == [0, 0] and m()["keystone"][0] == [0, 0]
    finally:
        a.close()


def test_the_blend_helper_plans_over_http_and_fit_canvas_keeps_the_picture_square(tmp_path):
    # the blend helper's preview (#303): two 32 x 48 projectors on a 64 x 48 canvas overlap by
    # nothing to stay square; at an 8 px overlap the square canvas is 56 x 48, which the page sets
    needs_gl()
    doc = json.loads(json.dumps(MAPPING_PATCH))
    doc["instances"] = [doc["instances"][0]] + [
        {"id": f"map{n}", "module": "mapping", "params": {"sender": f"M{n}", "width": 32, "height": 48}} for n in (1, 2)]
    doc["wires"] = [{"from": ["pattern1", "picture"], "to": [f"map{n}", "picture1"]} for n in (1, 2)]
    patch = tmp_path / "blend.json"
    patch.write_text(json.dumps(doc), encoding="utf-8")
    a = App(tmp_path, None, "--patch", str(patch))
    try:
        ask = {"action": "blend_plan", "ids": ["map1", "map2"], "columns": 2, "rows": 1}
        plan = a.post("/api/mapping", {**ask, "overlap_px": [8, 0]})["plan"]
        assert plan["overlap_fit"] == [0, 0] and plan["canvas_fit"] == [56, 48]
        assert not a.post("/api/mapping", {**ask, "columns": 3})["ok"]
        assert a.post("/api/canvas", {"width": 56, "height": 48})["ok"]
        plan = a.post("/api/mapping", {**ask, "overlap_px": [8, 0]})["plan"]
        assert [p["stretch"] for p in plan["parts"]] == pytest.approx([1, 1])
        assert a.post("/api/edit", {"edits": [{"op": "map_blend", **{k: v for k, v in ask.items() if k != "action"},
                                               "overlap_px": [8, 0]}]})["ok"]
        assert instance(a.json("/api/state"), "map2")["mapping"]["mapping"]["surfaces"][0]["soft"] == [0.25, 0, 0, 0]
    finally:
        a.close()


def test_the_canvas_wizard_measures_and_scales_to_each_projector(tmp_path):
    # the Canvas wizard (#591), in File and in Edit > Canvas size, asks /api/canvas/wizard, which
    # measures what a frame costs, weighs the largest canvas of the surface's shape against the
    # surface's own px in the feed, and says how much each Mapping scales the canvas
    needs_gl()
    doc = json.loads(json.dumps(MAPPING_PATCH))
    doc["canvas"] = [96, 32]
    doc["instances"] = [doc["instances"][0]] + [
        {"id": f"map{n}", "module": "mapping", "params": {"sender": f"M{n}", "width": 64, "height": 36},
         "mapping": {"surfaces": [{"id": "surface1", "from": [[x0, 0], [x0 + 0.5, 0], [x0 + 0.5, 1], [x0, 1]]}]}}
        for n, x0 in ((1, 0.0), (2, 0.5))]
    doc["wires"] = [{"from": ["pattern1", "picture"], "to": [f"map{n}", "picture1"]} for n in (1, 2)]
    patch = tmp_path / "wall.json"
    patch.write_text(json.dumps(doc), encoding="utf-8")
    a = App(tmp_path, None, "--patch", str(patch))
    try:
        menus = {m["label"]: m["items"] for m in a.json("/api/menu?window=main")["menus"]}
        sizes = next(i for i in menus["Edit"] if i.get("label") == "Canvas size")["items"]
        assert any(i.get("action") == "canvas_wizard" for i in sizes)
        assert any(i.get("action") == "canvas_wizard" for i in menus["File"])
        ask = "/api/canvas/wizard?aspect=3:1&feed=projectors&across=2&down=1&projector=64x36&overlap=8"
        deadline = time.monotonic() + STARTUP
        while True:
            got = a.json(ask)
            assert got["ok"], got
            if got["plan"]["measured"] or time.monotonic() > deadline:
                break
            time.sleep(0.5)
        plan = got["plan"]
        assert plan["measured"] and plan["canvas"] == [96, 32] and plan["aspect_label"] == "3:1"
        assert plan["gpu_ms"] is not None or plan["gpu_error"]
        # two 64 x 36 projectors sharing 8 px light 120 x 36; a 3:1 surface is 108 x 36 of it,
        # which any GPU draws at the frame rate: set it, and each Mapping shows 54 x 36 of it
        assert got["feed"] == {"kind": "projectors", "size": [120, 36], "native": [108, 36], "bars": None}
        assert got["recommend"]["size"] == [108, 36] and got["recommend"]["why"] in ("native", "cpu"), (got["recommend"], {k: plan[k] for k in ("gpu_ms", "cpu_ms", "fixed_ms", "per_mpx_ms", "largest", "limit")})
        maps = {o["id"]: o for o in got["outputs"] if o["kind"] == "mapping"}
        assert maps["map1"]["size"] == [64, 36] and maps["map1"]["region"] == [0, 0, 0.5, 1]
        assert maps["map2"]["region"] == [0.5, 0, 1, 1]
        # half of 96 x 32 is 48 x 32, onto 64 x 36: x1.33 across, x1.125 down
        assert maps["map1"]["scale"] == pytest.approx([64 / 48, 36 / 32])
        assert maps["map1"]["scale_set"] == pytest.approx([64 / 54, 1.0])
        # a UHD wall controller input: the 3:1 surface is as wide, black above and below
        got = a.json("/api/canvas/wizard?aspect=3:1&feed=controller&input=3840x2160")
        assert got["feed"] == {"kind": "controller", "size": [3840, 2160], "native": [3840, 1280], "bars": "top and bottom"}
        assert a.json("/api/canvas/wizard?aspect=wide")["field"] == "aspect"     # the page goes back to step 1
        for bad in ("aspect=wide", "feed=controller&input=3840", "feed=projectors&across=two&projector=64x36",
                    "feed=projectors&across=2&projector=64x36&overlap=40", "feed=cables"):
            assert a.json("/api/canvas/wizard?" + bad)["ok"] is False, bad
    finally:
        a.close()


def test_the_mapping_pane_follows_the_selected_mapping_and_its_drags_undo_in_one_step(tmp_path):
    # the editor pane (#66): its pane and nudge steps come from the host, a selected Mapping's tab
    # shows, a drag (a gesture around throttled point moves) undoes in one step, a nudge moves by
    # output px, and a corner set over OSC shows in the state the pane draws from
    needs_gl()
    patch = tmp_path / "mapped.json"
    patch.write_text(json.dumps(MAPPING_PATCH), encoding="utf-8")
    a = App(tmp_path, None, "--patch", str(patch))
    try:
        config = a.json("/api/config")
        assert "mapping" in config["layout"]["optional"] and config["layout"]["names"]["mapping"] == "Outputs"
        assert config["mapping"]["nudge"] == {"step": 1, "shift": 10, "alt": 0.1}
        assert a.post("/api/layout", {"op": "tab", "pane": "mapping", "to": "parameters"})["ok"]
        assert a.post("/api/layout", {"op": "activate", "pane": "parameters"})["ok"]
        assert a.post("/api/select", {"instance": "map1"})["ok"]
        group = next(n for n in tab_groups(a.json("/api/state")["layout"]) if "mapping" in n["tabs"])
        assert group["active"] == "mapping"
        assert a.post("/api/select", {"instance": "pattern1"})["ok"]          # not a Mapping: Parameters
        group = next(n for n in tab_groups(a.json("/api/state")["layout"]) if "mapping" in n["tabs"])
        assert group["active"] == "parameters"

        def corners():
            return instance(a.json("/api/state"), "map1")["mapping"]["mapping"]["surfaces"][0]["to"]
        start = corners()
        drag = [{"op": "map_gesture", "id": "map1", "gesture": "start"}]
        for x in (0.1, 0.2, 0.3):
            assert a.post("/api/edit", {"edits": drag + [{"op": "map_points", "id": "map1", "surface": "surface1",
                                                          "points": [[1, x, 0.05]]}]})["ok"]
            drag = []
        assert a.post("/api/edit", {"edits": [{"op": "map_gesture", "id": "map1", "gesture": "end"}]})["ok"]
        assert corners()[0] == [0.3, 0.05]
        assert a.post("/api/edit", {"edits": [{"op": "map_undo", "id": "map1"}]})["ok"]
        assert corners() == start
        assert a.post("/api/edit", {"edits": [{"op": "map_transform", "id": "map1", "which": "to",
                                               "points": [["surface1", 2]], "move": [-16, 0]}]})["ok"]
        assert corners()[1] == [0.75, 0]                                       # 16 px of the 64 px output
        assert a.control("/lumensynth/map1/surface/surface1/corner/3", 0.5, 0.5)["ok"]
        assert corners()[2] == [0.5, 0.5]
        state = instance(a.json("/api/state"), "map1")["mapping"]
        assert state["input_size"] == [64, 48]
    finally:
        a.close()


def test_the_mapping_pane_selects_a_surface_and_flips_edit_and_the_test_card(tmp_path):
    # edit on the output (#68): the pane tells the host its current surface (map_select), which the
    # state reports for edit mode's highlight, and E and T set the Mapping's edit and test_card
    needs_gl()
    patch = tmp_path / "mapped.json"
    patch.write_text(json.dumps(MAPPING_PATCH), encoding="utf-8")
    a = App(tmp_path, None, "--patch", str(patch))
    try:
        assert instance(a.json("/api/state"), "map1")["mapping"]["selected"] is None
        assert a.post("/api/edit", {"edits": [{"op": "map_select", "id": "map1", "surface": "surface1"}]})["ok"]
        assert instance(a.json("/api/state"), "map1")["mapping"]["selected"] == "surface1"
        assert not a.post("/api/edit", {"edits": [{"op": "map_select", "id": "map1", "surface": "nowhere"}]})["ok"]
        param = a.json("/api/config")["control"]["param"].replace("{instance}", "map1")
        for pid in ("edit", "test_card"):
            assert a.control(param.replace("{param}", pid), 1)["ok"]
            values = {p["id"]: p["value"] for p in instance(a.json("/api/state"), "map1")["params"]}
            assert values[pid]
    finally:
        a.close()


def test_the_mapping_pane_draws_edits_and_switches_masks_through_the_state(tmp_path):
    # masks (#71): the pane closes a drawn shape as map_add, its fields are map_mask, a dragged
    # point carries its handles, and a mask switched over OSC shows in the state it draws from
    needs_gl()
    patch = tmp_path / "mapped.json"
    patch.write_text(json.dumps(MAPPING_PATCH), encoding="utf-8")
    a = App(tmp_path, None, "--patch", str(patch))
    try:
        def masks():
            return instance(a.json("/api/state"), "map1")["mapping"]["mapping"]["masks"]
        assert masks() == []
        door = [[0.4, 0.5], [0.6, 0.5], [0.6, 1], [0.4, 1]]
        assert a.post("/api/edit", {"edits": [{"op": "map_add", "id": "map1", "mask": {"points": door}}]})["ok"]
        assert [(m["id"], m["points"]) for m in masks()] == [("mask1", door)]
        handles = [[[0.4, 0.5], [0.4, 0.3]], [[0.6, 0.3], [0.6, 0.5]], None, None]
        assert a.post("/api/edit", {"edits": [{"op": "map_mask", "id": "map1", "mask": "mask1", "name": "Door",
                                               "feather": 0.05, "handles": handles}]})["ok"]
        assert a.post("/api/edit", {"edits": [{"op": "map_points", "id": "map1", "mask": "mask1",
                                               "points": [[1, 0.3, 0.5]]}]})["ok"]
        m = masks()[0]
        assert m["name"] == "Door" and m["feather"] == 0.05 and m["handles"][0] == [[0.3, 0.5], [0.3, 0.3]]
        assert a.control("/lumensynth/map1/mask/mask1/enabled", 0)["ok"]
        assert masks()[0]["enabled"] is False
        assert not a.post("/api/edit", {"edits": [{"op": "map_add", "id": "map1", "mask": {"points": door[:2]}}]})["ok"]
    finally:
        a.close()


def tab_groups(layout):
    def walk(node):
        if node is None:
            return
        if "tabs" in node:
            yield node
        for c in node.get("children", []):
            yield from walk(c)
    return [n for w in layout["windows"] for n in walk(w["root"])]


def test_add_shader_takes_a_presets_path_and_says_which_images_it_couldnt_find(app, tmp_path):
    md2 = tmp_path / "Milkdrop2"
    (md2 / "presets").mkdir(parents=True)
    (md2 / "textures").mkdir()
    (md2 / "presets" / "Path Clouds.milk").write_text(
        "[preset00]\nPSVERSION=2\nwarp_1=`shader_body { ret = tex2D(sampler_clouds, uv).xyz"
        " + 0.0 * tex2D(sampler_lost, uv).xyz; }\n", encoding="utf-8")
    (md2 / "textures" / "clouds.png").write_bytes(b"\x89PNG not really")
    r = app.post("/api/shader", {"path": str(md2 / "presets" / "Path Clouds.milk")})
    assert r == {"ok": True, "module": "milkdrop_path_clouds", "missing": ["lost"]}
    milk = os.path.join(app.json("/api/config")["settings_folder"], "Shaders", "MilkDrop")
    assert os.path.isfile(os.path.join(milk, "Path Clouds.milk")) and os.path.isfile(os.path.join(milk, "textures", "clouds.png"))
    r = app.post("/api/shader", {"path": str(md2 / "presets" / "Gone.milk")})
    assert r["ok"] is False and "there is no file" in r["error"]


# --- The tally, an armed Take and Bypass where it can't be missed (scoobiekw/MagicLumenSynth#395-#397)

def test_the_state_says_what_is_on_air_and_which_take_waits_and_the_page_shows_them(tmp_path):
    # A Take armed for the next bar lands once the master clock reaches that bar line, so on a
    # slow, loaded machine (Mesa llvmpipe in CI) a bar line could fall between the two presses
    # and the second press would arm a new Take instead of calling off the first
    # (scoobiekw/MagicLumenSynth#421). --hold-clock keeps the master clock on its first beat:
    # no bar line can fall, however long the presses take, and the clock read at each step
    # proves it stayed put.
    needs_gl()
    app = App(tmp_path, None, "--hold-clock")
    try:
        assert app.control("/lumensynth/routera/quantize", "next_bar")["ok"]
        state = app.json("/api/state")
        held = state["clock"]["beat"]
        assert instance(state, "output1")["on_air"] and instance(state, "mixer")["on_air"]
        assert not instance(state, "routerb")["on_air"]           # the Mixer is fully on A: B isn't seen
        assert instance(state, "routera")["pending"] == []
        buses = router_buses(state)
        assert app.control("/lumensynth/routera/take")["ok"]
        state = app.json("/api/state")
        assert instance(state, "routera")["pending"] == ["take"]
        assert app.control("/lumensynth/routera/take")["ok"]       # pressed again: called off
        state = app.json("/api/state")
        assert instance(state, "routera")["pending"] == []
        assert router_buses(state) == buses                         # neither Take landed
        assert state["clock"]["beat"] == held                       # no bar line fell in between
        assert app.json("/api/config")["bypass"] == "bypass"
        page = app.get("/")[0].decode()
        for hook in ("showTally(u, inst)", "bypass-toggle", "bypass-note", "changes show when it's back on",
                     "bypassSelected()", 'classList.toggle("armed"', 'classList.toggle("on-air"'):
            assert hook in page, hook
        assert ["B", "Bypass the node graph's selected boxes, or bring them back"] \
            in app.json("/api/menu?window=main")["shortcuts"]
    finally:
        app.close()


def router_buses(state):
    values = {p["id"]: p["value"] for p in instance(state, "routera")["params"]}
    return values["program"], values["preview"]


def test_the_perform_view_is_in_the_state_gets_its_pane_and_the_page_builds_it(app):
    # scoobiekw/MagicLumenSynth#403: picking a parameter adds it to state["perform"] and the pane
    # to the layout; the last one taken out takes the pane away again
    pick = {"op": "show_in_perform", "param": ["routera", "take"]}
    assert app.post("/api/edit", {"edits": [pick]})["ok"]
    try:
        state = app.json("/api/state")
        assert state["perform"] == [{"param": ["routera", "take"]}]
        assert "perform" in json.dumps(state["layout"])
    finally:
        assert app.post("/api/edit", {"edits": [{"op": "remove_from_perform", "param": ["routera", "take"]}]})["ok"]
    state = app.json("/api/state")
    assert state["perform"] == [] and '"perform"' not in json.dumps(state["layout"])
    page = app.get("/")[0].decode()
    for hook in ("performPane.update(s)", "Show in Perform view", "Copy OSC address", '"move_in_perform"',
                 "osc_help: () => dialog(\"OSC addresses\", oscHelp())", "oscSearch"):
        assert hook in page, hook


def test_an_instances_performance_marks_are_in_the_state_and_the_page_toggles_them(app):
    # scoobiekw/MagicLumenSynth#552: right-click a parameter > Show on Source panel (not the Perform view)
    mixer = next(i for i in app.json("/api/state")["instances"] if i["module_id"] == "mixer")
    assert mixer["performance"] == ["crossfade"]
    mark = {"op": "mark_for_performance", "param": [mixer["id"], "crossfade"], "marked": False}
    assert app.post("/api/edit", {"edits": [mark]})["ok"]
    try:
        assert instance(app.json("/api/state"), mixer["id"])["performance"] == []
    finally:
        assert app.post("/api/edit", {"edits": [{**mark, "marked": True}]})["ok"]
    assert instance(app.json("/api/state"), mixer["id"])["performance"] == ["crossfade"]
    page = app.get("/")[0].decode()
    for hook in ('"Show on Source panel"', '"mark_for_performance"', "markItem(inst, p.id)"):
        assert hook in page, hook


def test_the_page_puts_a_parameter_on_the_controller_or_leaves_it_off(app):
    # #835: right-click a parameter, or a Group's Control in its panel > Allow on controller
    mixer = next(i for i in app.json("/api/state")["instances"] if i["module_id"] == "mixer")
    assert mixer["off_controller"] == []
    flag = {"op": "on_controller", "param": [mixer["id"], "crossfade"], "shown": False}
    assert app.post("/api/edit", {"edits": [flag]})["ok"]
    try:
        assert instance(app.json("/api/state"), mixer["id"])["off_controller"] == ["crossfade"]
    finally:
        assert app.post("/api/edit", {"edits": [{**flag, "shown": True}]})["ok"]
    assert instance(app.json("/api/state"), mixer["id"])["off_controller"] == []
    page = app.get("/")[0].decode()
    assert page.count("controllerItem({") == 2      # a parameter's menu, and a Group Control's


def test_the_clock_pane_shows_the_source_that_leads_and_settings_orders_them(app):
    # the Master clock pane says which source leads; their order is File > Settings > Clock sources
    page = app.get("/")[0].decode()
    pane = page[page.index('<div class="box" id="clock">'):page.index('<section id="instances">')]
    assert 'id="leader"' in pane and 'id="sources"' not in pane
    assert '"Clock sources"' in page and "clockSources()" in page and "CFG.control.clock_priority" in page
    assert '"OSC feedback goes to"' in page and "feedbackTargets" in page
    assert app.json("/api/state")["clock"]["leader"] == "tap"


def test_the_parameters_pane_narrows_and_take_and_bypass_go_to_the_perform_view_together(app):
    # scoobiekw/MagicLumenSynth#403: a narrow pane puts the value under the slider (what the pane
    # shows is in test_lumensynth_page_parameters.py)
    page = app.get("/")[0].decode()
    for hook in ("@container (max-width: 420px)", "Show Take and Bypass in Perform view"):
        assert hook in page, hook


def test_a_card_names_its_group_and_a_routers_buses_are_buttons_only(app):
    # scoobiekw/MagicLumenSynth#403: "Fringes · Pattern A" tells the same-named boxes apart; a
    # Bus router's program and preview are set by its input buttons, not a slider a slip moves
    page = app.get("/")[0].decode()
    assert ".title[data-group]::before" in page and "u.title.dataset.group = groupName" in page
    assert "Nothing to export yet" in page                      # the TouchOSC export holds only what was picked
    assert "if (buses && CFG.router.buses.includes(p.id)) { rows[p.id] = () => {}; continue; }" in page
    groups = app.json("/api/state")["graph"]["groups"]
    assert groups and all("name" in g and "members" in g for g in groups)
