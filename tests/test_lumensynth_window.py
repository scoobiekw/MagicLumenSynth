"""MagicLumenSynth's window (#59): how the app shows its page, and --self-test, which opens the
real window and reads the started page from inside it."""
import builtins
import importlib
import importlib.util
import json
import os
import subprocess
import sys
import threading
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import check_context  # noqa: E402
from lumensynth import window  # noqa: E402
from lumensynth.version import APP_VERSION  # noqa: E402
from lumensynth.window import launch_mode  # noqa: E402
from test_lumensynth_app import free_tcp_port  # noqa: E402
from test_lumensynth_app import free_udp_port  # noqa: E402


def test_python_m_lumensynth_opens_its_own_window_by_default():
    assert launch_mode([], {}) == "window"


def test_the_browser_can_be_chosen_instead():
    assert launch_mode(["--browser"], {}) == "browser"


@pytest.mark.parametrize("argv, env", [
    (["--no-window"], {}),
    ([], {"LUMENSYNTH_NO_WINDOW": "1"}),                # tests and dev
])
def test_runs_without_a_window_show_nothing(argv, env):
    assert launch_mode(argv, env) == "none"
    assert launch_mode(argv + ["--browser"], env) == "none"


def test_its_title_is_magic_lumensynths_not_magic_moire_studios():
    assert window.TITLE == "Magic LumenSynth"


def test_without_pywebview_the_caller_falls_back_to_the_browser(monkeypatch, tmp_path):
    real = builtins.__import__

    def no_webview(name, *a, **k):
        if name == "webview":
            raise ImportError("No module named 'webview'")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_webview)
    stopped = threading.Event()
    assert window.run("http://127.0.0.1:1", stopped, stopped.set, str(tmp_path)) is False
    assert not stopped.is_set()                           # the app is left running for the browser


# --self-test's verdict on what it read from the page in the window (its exit code).
# host_frames: the frames the host drew while the self-test watched (STATE.frame moving on)
WORKS = {"ready": True, "title": "Magic LumenSynth", "instances": 4, "host_frames": 12, "patch_viewers": [],
         "menu": ["File", "Edit", "View", "Window", "Help"]}
VIEWER1_OK = {"id": "viewer1", "cap": 10, "fps": 9.5, "seconds": 2}


@pytest.mark.parametrize("change, result", [
    ({}, 0),
    ({"host_frames": 0}, 2),            # the page works, but the host drew nothing: it can't draw (no GPU)
    ({"instances": 0, "host_frames": 0}, 2),
    ({"host_frames": None}, 2),         # the page never had the host's frame count
    ({"ready": False}, 1),              # the page never started
    # ... as the host, drawing on the CPU, drew too slowly for the window to get a turn: can't draw
    ({"ready": False, "renderer": "Apple Software Renderer", "host_fps_by_then": 2.5}, 2),
    ({"ready": False, "renderer": "llvmpipe (LLVM 15.0.7, 256 bits)", "host_fps_by_then": 0}, 2),
    ({"ready": False, "renderer": "Apple M1", "host_fps_by_then": 0}, 1),    # on a GPU: broken
    ({"ready": False, "renderer": "Apple Software Renderer", "host_fps_by_then": 30}, 1),   # fast enough
    ({"ready": False, "renderer": "Apple Software Renderer"}, 1),   # no rate: it gave up for another reason
    ({"title": "Magic Moire Studio"}, 1),
    ({"viewers": [{"id": "viewer1", "cap": 10, "fps": 9.5, "seconds": 2}]}, 0),     # at its refresh cap
    ({"viewers": [{"id": "viewer1", "cap": 10, "fps": 0, "seconds": 0}]}, 1),       # a pane got nothing
    ({"viewers": [{"id": "viewer1", "cap": 10, "fps": 30, "seconds": 2}]}, 1),      # above its cap
    ({"viewers": [{"id": "viewer1", "cap": 10, "fps": 3, "seconds": 2}]}, 1),       # far below it
    ({"missing_windows": ["window2"]}, 1),     # a pane window the layout has never started
    ({"menu": ["View", "Window"]}, 1),         # the main window's menu bar is a pane window's
    ({"menu": []}, 1),                         # no menu bar drawn
    ({"patch_viewers": ["viewer1"], "viewers": [VIEWER1_OK]}, 0),
    ({"patch_viewers": ["viewer1"]}, 1),       # the patch's Viewer has no pane reporting frames
    ({"patch_viewers": ["viewer1", "viewer2"], "viewers": [VIEWER1_OK]}, 1),
])
def test_the_self_test_passes_only_a_window_whose_host_draws(change, result):
    assert window.check({**WORKS, **change}) == result


def test_a_patch_without_viewers_passes_on_the_hosts_own_frames():
    # no main view any more: with no Viewer panes, the host's frame count moving on shows it draws
    assert window.check({**WORKS, "patch_viewers": [], "viewers": []}) == 0
    assert "frames" not in WORKS


def test_the_self_test_passes_without_viewer_panes_only_when_the_page_says_the_patch_has_no_viewers():
    unknown = {k: v for k, v in WORKS.items() if k != "patch_viewers"}
    assert window.check(unknown) == 1


# What the self-test reads from the node graph pane (#77): its boxes and wires against the patch,
# and the box it clicked against the last Preview the host then reports.
GRAPH = {"boxes": 4, "instances": 4, "wires": 3, "expected_wires": 3, "dashed": 1, "expected_dashed": 1,
         "coloured": True, "clicked": "pattern1", "last_preview": "pattern1"}


@pytest.mark.parametrize("change, result", [
    ({}, 0),
    ({"boxes": 3}, 1),                      # an instance without its box
    ({"wires": 2}, 1),                      # a wire not drawn
    ({"dashed": 0}, 1),                     # the wire closing a feedback loop isn't dashed
    ({"coloured": False}, 1),               # a wire not in its kind's colour
    ({"last_preview": "pattern2"}, 1),      # clicking a box didn't make it the last Preview
    ({"clicked": None, "last_preview": "router1"}, 0),     # nothing to click (no box with an output)
])
def test_the_self_test_passes_only_a_graph_pane_that_shows_the_patch_and_whose_clicks_choose_the_preview(
        change, result):
    assert window.check({**WORKS, "graph": {**GRAPH, **change}}) == result


def test_a_self_test_that_never_got_a_window_fails(tmp_path):
    report = {"error": "no app window"}
    assert window.write_report(report, str(tmp_path / "self-test.json")) == 1
    assert json.loads((tmp_path / "self-test.json").read_text())["result"] == 1


# How long a test lets --self-test run: past its own page wait (window.PAGE_WAIT) and frames wait,
# so a slow start ends in its report, which says which check failed, not in a subprocess timeout.
SELF_TEST_TIMEOUT = window.PAGE_WAIT + window.FRAMES_WAIT + 60


def _gl_available():
    try:
        check_context(330)          # on a thread of its own: this one's current context stays
        return True
    except (Exception, pytest.skip.Exception, pytest.fail.Exception):
        return False


@pytest.mark.timing      # starts the real window and waits for its page and frames against the clock (#101)
def test_self_test_opens_the_window_and_the_host_draws(tmp_path):
    """The real thing: python -m lumensynth --self-test, on throwaway settings and ports."""
    pytest.importorskip("webview")
    env = {**os.environ, "LUMENSYNTH_CONFIG_DIR": str(tmp_path)}
    env.pop("LUMENSYNTH_NO_WINDOW", None)
    done = subprocess.run([sys.executable, "-m", "lumensynth", "--self-test", "--size", "320x180",
                           "--port", str(free_tcp_port()), "--osc-port", str(free_udp_port()),
                           "--feedback-port", str(free_udp_port()), "--rtpmidi-port", str(free_udp_port(2))],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=SELF_TEST_TIMEOUT)
    report = json.loads((tmp_path / "self-test.json").read_text(encoding="utf-8"))
    expected = 0 if _gl_available() else 2              # the Windows CI runner has no GL 3.3
    assert done.returncode == report["result"] == expected, (report, done.stdout, done.stderr)
    assert report["title"] == "Magic LumenSynth"
    assert report["version"] == APP_VERSION              # release.ps1 checks the built exe's version
    if expected == 0:                                   # the rig (rig.py): four Viewers, the Composition sent
        assert sorted(v["id"] for v in report["viewers"]) == ["composition", "selected", "viewer_a", "viewer_b"]
        assert all(window.viewer_ok(v, report.get("host_fps")) for v in report["viewers"]), report["viewers"]
        assert report["outputs"]["output1"]["sender"] == "Magic LumenSynth"
        assert window.graph_ok(report["graph"]) and report["graph"]["boxes"] == report["graph"]["instances"] > 0, report["graph"]
        assert report["graph"]["clicked"] == report["graph"]["last_preview"], report["graph"]   # the graph pane on the rig
        assert report["menu"] == ["File", "Edit", "View", "Window", "Help"]
        if importlib.util.find_spec("SpoutGL") and sys.platform == "win32":
            assert report["outputs"]["output1"]["sending"], report["outputs"]



@pytest.mark.timing      # starts the real window and waits for its page against the clock (#101)
def test_self_test_with_no_gl_checks_the_window_alone(tmp_path):
    """--self-test --no-gl (the Intel Mac release build: a runner too slow to draw): the window and
    its page work, the host draws nothing on purpose, so it exits 2."""
    pytest.importorskip("webview")
    env = {**os.environ, "LUMENSYNTH_CONFIG_DIR": str(tmp_path)}
    env.pop("LUMENSYNTH_NO_WINDOW", None)
    done = subprocess.run([sys.executable, "-m", "lumensynth", "--self-test", "--no-gl",
                           "--port", str(free_tcp_port()), "--osc-port", str(free_udp_port()),
                           "--feedback-port", str(free_udp_port()), "--rtpmidi-port", str(free_udp_port(2))],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=SELF_TEST_TIMEOUT)
    report = json.loads((tmp_path / "self-test.json").read_text(encoding="utf-8"))
    assert done.returncode == report["result"] == 2, (report, done.stdout, done.stderr)
    assert report["ready"] and report["title"] == "Magic LumenSynth"
    assert report["menu"] == ["File", "Edit", "View", "Window", "Help"]
    assert "--no-gl" in report["host_error"]


VIEWER_PATCH = {"format": 2, "canvas": [320, 180],
                "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.05}},
                              {"id": "pattern2", "module": "pattern", "params": {"spacing": 0.08}},
                              {"id": "router1", "module": "router"},
                              {"id": "viewer1", "module": "viewer", "params": {"refresh_cap": 10}},
                              {"id": "viewer2", "module": "viewer",
                               "params": {"follows": "selected", "refresh_cap": 5}}],
                "wires": [{"from": ["pattern1", "phase"], "to": ["viewer1", "picture"]},
                          {"from": ["pattern2", "phase"], "to": ["router1", "input2"]}]}   # on its Preview


@pytest.mark.timing      # starts the real window and waits for its page and frames against the clock (#101)
def test_self_test_shows_every_viewer_pane_receiving_frames_at_its_refresh_cap(tmp_path):
    """--self-test on a patch with two Viewers (10 and 5 fps): each pane draws at its cap."""
    pytest.importorskip("webview")
    patch = tmp_path / "viewers.json"
    patch.write_text(json.dumps(VIEWER_PATCH), encoding="utf-8")
    env = {**os.environ, "LUMENSYNTH_CONFIG_DIR": str(tmp_path)}
    env.pop("LUMENSYNTH_NO_WINDOW", None)
    done = subprocess.run([sys.executable, "-m", "lumensynth", "--self-test", "--patch", str(patch),
                           "--port", str(free_tcp_port()), "--osc-port", str(free_udp_port()),
                           "--feedback-port", str(free_udp_port()), "--rtpmidi-port", str(free_udp_port(2))],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=SELF_TEST_TIMEOUT)
    report = json.loads((tmp_path / "self-test.json").read_text(encoding="utf-8"))
    if not _gl_available():                             # the Windows CI runner has no GL 3.3
        assert done.returncode == report["result"] == 2, (report, done.stdout, done.stderr)
        return
    assert done.returncode == report["result"] == 0, (report, done.stdout, done.stderr)
    assert {v["id"]: v["cap"] for v in report["viewers"]} == {"viewer1": 10, "viewer2": 5}
    assert all(window.viewer_ok(v, report.get("host_fps")) for v in report["viewers"]), report["viewers"]


@pytest.mark.timing      # starts the real window and waits for its page and frames against the clock (#101)
@pytest.mark.xfail(sys.platform == "darwin", strict=False,
                   reason="#82: on macOS CI the second window never reports a started page")
def test_self_test_shows_a_viewer_pane_moved_to_another_window_receiving_frames_there(tmp_path):
    """--self-test on the same patch with viewer2's pane moved to a second window (its layout,
    as the menu's "New window" leaves it): that window opens, shows the pane, and the
    pane receives frames at its refresh cap there, as viewer1's does in the main window."""
    pytest.importorskip("webview")
    patch = tmp_path / "viewers.json"
    layout = {"windows": [{"id": "main", "root": {"split": "column", "sizes": [0.5, 0.5],
                                                  "children": [{"pane": "viewer:viewer1"}, {"pane": "graph"}]}},
                          {"id": "window2", "root": {"pane": "viewer:viewer2"}}]}
    patch.write_text(json.dumps({**VIEWER_PATCH, "format": 3, "layout": layout}), encoding="utf-8")
    env = {**os.environ, "LUMENSYNTH_CONFIG_DIR": str(tmp_path)}
    env.pop("LUMENSYNTH_NO_WINDOW", None)
    done = subprocess.run([sys.executable, "-m", "lumensynth", "--self-test", "--patch", str(patch),
                           "--port", str(free_tcp_port()), "--osc-port", str(free_udp_port()),
                           "--feedback-port", str(free_udp_port()), "--rtpmidi-port", str(free_udp_port(2))],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=SELF_TEST_TIMEOUT)
    report = json.loads((tmp_path / "self-test.json").read_text(encoding="utf-8"))
    if not _gl_available():                             # the Windows CI runner has no GL 3.3
        assert done.returncode == report["result"] == 2, (report, done.stdout, done.stderr)
        return
    why = {k: report.get(k) for k in ("missing_windows", "windows", "viewers", "host_fps", "host_frames", "error")}
    assert done.returncode == report["result"] == 0, json.dumps(why) + "\n" + done.stderr[-2000:]
    assert report["windows"]["window2"] == ["viewer:viewer2"]
    assert {v["id"]: v["window"] for v in report["viewers"]} == {"viewer1": "main", "viewer2": "window2"}
    assert all(window.viewer_ok(v, report.get("host_fps")) for v in report["viewers"]), report["viewers"]


LOOP_PATCH = {"format": 3, "canvas": [320, 180],
              "instances": [{"id": "pattern1", "module": "pattern"}, {"id": "interference1", "module": "interference"}],
              "wires": [{"from": ["pattern1", "phase"], "to": ["interference1", "beam_a"]},
                        {"from": ["interference1", "picture"], "to": ["pattern1", "coordinates"]}]}   # a loop


@pytest.mark.timing      # starts the real window and waits for its page and frames against the clock (#101)
def test_self_test_reads_the_node_graph_pane_and_clicks_a_box_to_make_it_the_last_preview(tmp_path):
    """--self-test on a patch with a feedback loop: the graph pane has a box per instance and every
    wire in its kind's colour, the one closing the loop dashed, and the box it clicks becomes the
    last Preview."""
    pytest.importorskip("webview")
    patch = tmp_path / "loop.json"
    patch.write_text(json.dumps(LOOP_PATCH), encoding="utf-8")
    env = {**os.environ, "LUMENSYNTH_CONFIG_DIR": str(tmp_path)}
    env.pop("LUMENSYNTH_NO_WINDOW", None)
    done = subprocess.run([sys.executable, "-m", "lumensynth", "--self-test", "--patch", str(patch),
                           "--port", str(free_tcp_port()), "--osc-port", str(free_udp_port()),
                           "--feedback-port", str(free_udp_port()), "--rtpmidi-port", str(free_udp_port(2))],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=SELF_TEST_TIMEOUT)
    report = json.loads((tmp_path / "self-test.json").read_text(encoding="utf-8"))
    if not _gl_available():                             # the Windows CI runner has no GL 3.3
        assert done.returncode == report["result"] == 2, (report, done.stdout, done.stderr)
        return
    assert done.returncode == report["result"] == 0, (report, done.stdout, done.stderr)
    graph = report["graph"]
    assert (graph["boxes"], graph["wires"], graph["dashed"], graph["coloured"]) == (2, 2, 1, True), graph
    assert graph["clicked"] == graph["last_preview"] == "pattern1", graph

def test_a_viewer_is_held_to_the_hosts_own_frame_rate_where_that_is_below_its_cap():
    viewer = {"id": "v", "cap": 30, "fps": 3, "seconds": 2}     # a software renderer: 3 frames a second
    assert not window.viewer_ok(viewer)
    assert window.viewer_ok(viewer, host_fps=3.2)                # too slow to time: frames are enough
    assert window.viewer_ok({**viewer, "fps": 0.5}, host_fps=3.2)
    assert not window.viewer_ok({**viewer, "fps": 0}, host_fps=3.2)
    assert window.viewer_ok({**viewer, "fps": 12}, host_fps=12)
    assert not window.viewer_ok({**viewer, "fps": 3}, host_fps=12)
    assert window.viewer_ok({**viewer, "fps": 30}, host_fps=60)  # a fast host: still the cap


def test_a_viewer_on_a_software_renderer_only_has_to_get_frames():
    # a GPU-less CI Mac (0.3.05-rc.1): the host drew 42 fps in software, the Viewers got 13
    viewer = {"id": "v", "cap": 30, "fps": 13, "seconds": 2}
    assert not window.viewer_ok(viewer, host_fps=42.7)
    assert window.viewer_ok(viewer, host_fps=42.7, renderer="Apple Software Renderer")
    assert window.viewer_ok(viewer, host_fps=42.7, renderer="llvmpipe (LLVM 15.0.7, 256 bits)")
    assert not window.viewer_ok({**viewer, "fps": 0}, host_fps=42.7, renderer="Apple Software Renderer")
    assert not window.viewer_ok(viewer, host_fps=42.7, renderer="NVIDIA GeForce RTX 2070 Super/PCIe/SSE2")
    report = {"ready": True, "title": window.TITLE, "menu": window.MAIN_MENU, "instances": 24,
              "host_frames": 108, "host_fps": 42.7, "renderer": "Apple Software Renderer",
              "missing_windows": [], "graph": None, "patch_viewers": ["v"], "windows": {"main": ["viewer:v"]},
              "viewers": [viewer]}
    assert window.viewers_covered(report)
    assert window.check(report) == 0


@pytest.fixture
def opened(monkeypatch):
    """What the windows of the controller's page did, in order, on a stand-in for pywebview."""
    done = []

    class Closed(list):
        def __iadd__(self, fn):
            self.append(fn)
            return self

    class Editor:
        def __init__(self, title, url, **size):
            done.append(url)
            self.maximized = size.get("maximized", False)
            self.events = types.SimpleNamespace(**{e: Closed() for e in ("closed", "minimized", "maximized", "restored")})

        def load_url(self, url):
            done.append(("load", url))

        def maximize(self):
            done.append("full")

        def restore(self):
            done.append("restored")

        def show(self):
            done.append("front")
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(create_window=Editor))
    return done


def test_the_layout_editor_opens_one_window_and_shows_only_this_computers_page(opened):
    done, api = opened, window.WindowApi("http://127.0.0.1:1")
    api.layout_editor("http://example.com/?k=A&host=1")
    assert done == []
    first, second = "http://127.0.0.1:9110/?k=A&host=1", "http://127.0.0.1:9110/?k=B&host=1"
    for url in (first, first, second):                  # the second: a new pairing code since
        api.layout_editor(url)
    assert done == [first, "full", "front", ("load", second), "full", "front"]
    assert api._pages["layout editor"][0].maximized     # else its edit bar can be below a small screen
    api._pages["layout editor"][0].events.closed[0]()
    api.layout_editor(second)
    assert done[-1] == second


def test_the_controller_window_opens_beside_the_layout_editor_and_each_closes_alone(opened):
    # scoobiekw/MagicLumenSynth#906
    done, api = opened, window.WindowApi("http://127.0.0.1:1")
    api.controller("http://example.com/?k=A&host=play")
    assert done == []
    edits, plays = "http://127.0.0.1:9110/?k=A&host=1", "http://127.0.0.1:9110/?k=A&host=play"
    api.layout_editor(edits)
    api.controller(plays)
    api.controller(plays)
    assert done == [edits, plays, "front"]              # one window, left the size it is: maximised, say
    events = api._pages["controller"][0].events
    events.minimized[0]()
    api.controller(plays)
    assert done[3:] == ["restored", "front"]
    events.restored[0]()
    api.controller(plays)
    assert done[5:] == ["front"]
    api._pages["layout editor"][0].events.closed[0]()
    assert list(api._pages) == ["controller"]
    api.layout_editor(edits)
    api._pages["controller"][0].events.closed[0]()
    assert list(api._pages) == ["layout editor"]


@pytest.fixture
def screenful(monkeypatch):
    """(a WindowApi with a main window, what makes a stand-in for a pywebview window, [the windows made])."""
    made = []

    class Window:
        def __init__(self, title="", url="", state="Normal", **size):
            self.title, self.whole, self.turns, self.size = title, bool(size.get("fullscreen")), [], size
            self.native = types.SimpleNamespace(WindowState="Maximized" if size.get("maximized") else state)
            events = ("closed", "minimized", "maximized", "restored")
            self.events = types.SimpleNamespace(**{e: type("Event", (list,), {"__iadd__": lambda s, f: s.append(f) or s})() for e in events})
            made.append(self)

        def toggle_fullscreen(self):
            self.whole = not self.whole
            self.native.WindowState = "Maximized" if self.whole else "Normal"
            order.append(self)

        def maximize(self):
            self.native.WindowState = "Maximized"
    order = []
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(create_window=Window, screens=["one"]))
    api = window.WindowApi("http://127.0.0.1:1")
    api._window = Window("main")
    return types.SimpleNamespace(api=api, make=Window, made=made, order=order)


def test_fullscreen_takes_every_window_the_one_asked_in_front_and_back_as_they_were(screenful):
    api, main = screenful.api, screenful.api._window
    pane = api._panes["window2"] = screenful.make("pane")
    api.layout_editor("http://127.0.0.1:9110/?host=1")
    api.controller("http://127.0.0.1:9110/?host=play")
    editor, plays = (api._pages[n][0] for n in ("layout editor", "controller"))
    plays.native.WindowState = "Minimized"
    api.fullscreen("main")
    assert main.whole and pane.whole and editor.whole and not plays.whole and screenful.order[-1] is main
    editor.size["js_api"].fullscreen()                  # the editor's own F11, whatever covers it
    assert not (main.whole or pane.whole or editor.whole or plays.whole) and screenful.order[-1] is editor
    assert editor.native.WindowState == "Maximized" and main.native.WindowState == "Normal"


def test_escape_only_ever_leaves_fullscreen_and_from_any_window(screenful):
    api, main = screenful.api, screenful.api._window
    api.leave_fullscreen()
    assert not main.whole
    pane = api._panes["window2"] = screenful.make("pane")
    api.fullscreen("window2")
    api.controller("http://127.0.0.1:9110/?host=play")  # opened while they are
    plays = api._pages["controller"][0]
    assert main.whole and pane.whole and plays.whole
    plays.size["js_api"].leave_fullscreen()
    assert not (main.whole or pane.whole or plays.whole)
    plays.size["js_api"].leave_fullscreen()
    assert not (main.whole or pane.whole or plays.whole)


def test_a_projectors_full_preview_and_a_closed_window_are_left_out_of_fullscreen(screenful):
    api = screenful.api
    api.full_preview("out", "fullscreen", 0)
    projected = api._full
    api.controller("http://127.0.0.1:9110/?host=play")
    plays = api._pages["controller"][0]
    api.fullscreen()
    assert projected.whole and not api._whole.get(projected) and plays.whole
    plays.events.closed[0]()
    api.leave_fullscreen()
    assert projected.whole and projected not in screenful.order and screenful.order.count(plays) == 1
    assert not api._window.whole


def test_a_page_window_can_ask_for_fullscreen_and_nothing_else():
    assert [n for n in dir(window.PageApi) if not n.startswith("_")] == ["fullscreen", "leave_fullscreen"]


def test_a_pane_window_reports_its_frame_where_sync_windows_would_reopen_it():
    # the page's screenX / outerWidth are its inside's: a window reopened from them crept down
    # and shrank each time (the Matrix pane's window, among others)
    class Pane:
        x, y, width, height = 120, 60, 1500, 950
    api = window.WindowApi("http://127.0.0.1:1")
    api._panes["window2"] = Pane()
    assert api.window_bounds("window2") == [120, 60, 1500, 950]
    assert api.window_bounds("window3") is None


# --- A pane dragged out of every window (WindowApi.drop_bounds)

def test_a_dropped_panes_window_has_the_pointer_near_its_top_left_and_stays_on_the_screen():
    screen = [0, 0, 1920, 1040]
    assert window.drop_frame((500, 300), (700, 500), screen) == [460, 288, 700, 500]
    assert window.drop_frame((500, 300), (100, 60), screen) == [460, 288, 480, 320]       # not too small to use
    assert window.drop_frame((1900, 1030), (700, 500), screen) == [1220, 540, 700, 500]   # pushed back on
    assert window.drop_frame((5, 2), (4000, 3000), screen) == [0, 0, 1920, 1040]          # no bigger than the screen
    assert window.drop_frame((-1915, 5), (700, 500), [-1920, 0, 0, 1040]) == [-1920, 0, 700, 500]
    assert window.drop_frame((100, 1100), (500, 400), [0.3, 1080.7, 1279.6, 1800]) == [60, 1088, 500, 400]


def test_a_point_is_inside_a_frame_from_its_left_top_edge_up_to_its_right_and_bottom():
    frames = [[0, 0, 100, 100], [-300, 50, -100, 250]]
    assert window.inside((0, 0), frames) and window.inside((-200, 60), frames)
    assert not window.inside((100, 50), frames) and not window.inside((-50, 60), frames)
    assert not window.inside((5, 5), [])


@pytest.fixture
def mouse(monkeypatch):
    """A WindowApi with a window of each kind, and the mouse read_pointer finds (a dict to change)."""
    api = window.WindowApi("http://127.0.0.1:1")
    api._window, api._panes["window2"], api._full = "main", "pane", "full"
    api._pages["controller"] = ("controller", "url")
    frames = {"main": [0, 0, 1500, 900], "pane": [1600, 0, 2000, 400], "controller": [2100, 0, 2400, 400],
              "full": [2500, 0, 2900, 400]}
    found = {"at": (1800, 900), "held": False, "scale": 1.5, "area": [0, 0, 3000, 1500]}
    monkeypatch.setattr(window, "read_pointer",
                        lambda windows: dict(found, frames=[frames[w] for w in windows]))
    return api, found


def test_a_pane_let_go_outside_every_window_gets_bounds_in_pywebviews_units(mouse):
    api, found = mouse
    assert api.drop_bounds(600, 400) == [1160, 588, 600, 400]


@pytest.mark.parametrize("at", [(10, 10), (1700, 100), (2200, 100), (2600, 100)])
def test_a_pane_let_go_over_any_window_of_the_apps_stays(mouse, at):
    api, found = mouse
    found["at"] = at
    assert api.drop_bounds(600, 400) is None


def test_a_drag_cancelled_with_a_button_still_held_moves_nothing(mouse):
    api, found = mouse
    found["held"] = True
    assert api.drop_bounds(600, 400) is None


def test_where_the_mouse_cant_be_read_a_pane_stays_and_nothing_raises(monkeypatch):
    api = window.WindowApi("http://127.0.0.1:1")

    def broken(windows):
        raise OSError("no")
    for read in (broken, lambda windows: None):
        monkeypatch.setattr(window, "read_pointer", read)
        assert api.drop_bounds(600, 400) is None
    assert api.drop_bounds("wide", None) is None
    monkeypatch.undo()
    monkeypatch.setattr(window.sys, "platform", "linux")
    assert api.drop_bounds(600, 400) is None


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows reading")
def test_windows_tells_the_mouse_and_its_screen_without_any_window_of_ours():
    # reads only: the mouse is never moved
    found = window.read_pointer([])
    if found is None:
        pytest.skip("no desktop to read a mouse on (a locked session)")
    left, top, right, bottom = found["area"]
    assert left < right and top < bottom and found["scale"] == 1 and isinstance(found["held"], bool)
