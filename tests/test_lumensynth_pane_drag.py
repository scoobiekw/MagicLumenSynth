"""Panes and pane windows dragged between the app's windows and out of them, as the host follows them
(lumensynth/pane_drag.py). The mouse is a dict the tests change: it is never moved. The page's side is
in test_lumensynth_page_drag_window.py."""
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import pane_drag  # noqa: E402
from lumensynth import window  # noqa: E402


class FakeWindow:
    """A pywebview window that keeps what its page is told."""

    def __init__(self):
        self.told = []

    def evaluate_js(self, script):
        self.told.append(script.split("paneDrag.", 1)[1].rsplit(" : ", 1)[0])
        return True

    def heard(self):
        told, self.told = self.told, []
        return told


class FakeOutline:
    """What the outline is asked to show."""

    def __init__(self, owner):
        self.shown = None

    def show(self, frame, name):
        self.shown = (frame, name)

    def hide(self):
        self.shown = None

    def hide_after(self, seconds):
        assert 0 < seconds < 10


@pytest.fixture
def drag(monkeypatch):
    """A PaneDrag of a main window and two pane windows, and the mouse read_pointer finds."""
    windows = {w: FakeWindow() for w in ("main", "window2", "window3")}
    mouse = {"at": (1800, 900), "held": True, "ctrl": False, "over": None, "client": None, "scale": 1.5,
             "area": [0, 0, 3000, 1500]}
    monkeypatch.setattr(pane_drag, "read_pointer", lambda given, skip=None: dict(mouse))
    monkeypatch.setattr(pane_drag, "Outline", FakeOutline)
    return pane_drag.PaneDrag(lambda: windows), windows, mouse


def put(mouse, window, x=10, y=20):
    mouse.update(over=window, client=(x, y) if window is not None else None, at=(mouse["at"][0] + 50, 300))


def test_a_dropped_panes_window_has_the_pointer_near_its_top_left_and_stays_on_the_screen():
    screen = [0, 0, 1920, 1040]
    assert pane_drag.drop_frame((500, 300), (700, 500), screen) == [460, 288, 700, 500]
    assert pane_drag.drop_frame((500, 300), (100, 60), screen) == [460, 288, 480, 320]       # not too small to use
    assert pane_drag.drop_frame((1900, 1030), (700, 500), screen) == [1220, 540, 700, 500]   # pushed back on
    assert pane_drag.drop_frame((5, 2), (4000, 3000), screen) == [0, 0, 1920, 1040]          # no bigger than the screen
    assert pane_drag.drop_frame((-1915, 5), (700, 500), [-1920, 0, 0, 1040]) == [-1920, 0, 700, 500]
    assert pane_drag.drop_frame((100, 1100), (500, 400), [0.3, 1080.7, 1279.6, 1800]) == [60, 1088, 500, 400]


def test_a_point_is_inside_a_frame_from_its_left_top_edge_up_to_its_right_and_bottom():
    frames = [[0, 0, 100, 100], [-300, 50, -100, 250]]
    assert pane_drag.inside((0, 0), frames) and pane_drag.inside((-200, 60), frames)
    assert not pane_drag.inside((100, 50), frames) and not pane_drag.inside((-50, 60), frames)
    assert not pane_drag.inside((5, 5), [])


# --- a pane dragged by its bar

def test_a_pane_dragged_over_another_window_shows_there_and_goes_when_it_leaves(drag):
    follow, windows, mouse = drag
    put(mouse, windows["main"])
    assert follow.over("main", "clock") == {"window": "main"} and windows["main"].heard() == []     # its page knows
    put(mouse, windows["window2"], 30, 40)
    assert follow.over("main", "clock") == {"window": "window2"}
    assert windows["window2"].heard() == ['over({"pane": "clock"}, 30, 40)']
    put(mouse, windows["window3"], 1, 2)
    follow.over("main", "clock")
    assert windows["window2"].heard() == ["over(null, 0, 0)"]
    follow.over("main", None)                                            # Esc
    assert windows["window3"].heard() == ['over({"pane": "clock"}, 1, 2)', "over(null, 0, 0)"]


def test_a_pane_let_go_goes_where_the_mouse_is(drag):
    follow, windows, mouse = drag
    put(mouse, windows["main"])
    assert follow.let_go("main", "clock", 600, 400) == {"window": "main"} and windows["main"].heard() == []
    put(mouse, windows["window2"], 30, 40)
    assert follow.let_go("main", "clock", 600, 400) == {}
    assert windows["window2"].heard() == ['drop({"pane": "clock"}, 30, 40)']
    put(mouse, pane_drag.OURS)
    assert follow.let_go("main", "clock", 600, 400) == {}                # over a projector's picture, say
    put(mouse, None)
    mouse["at"] = (1800, 900)
    assert follow.let_go("main", "clock", 600, 400) == {"bounds": [1160, 588, 600, 400]}      # pywebview's units


def test_outside_every_window_the_one_a_pane_would_get_is_outlined_until_it_opens(drag):
    follow, windows, mouse = drag
    follow.over("main", "clock", 600, 400, "Clock")
    assert follow._outline.shown == ([1740, 882, 900, 600], "Clock")     # 1.5 pixels to one of pywebview's units
    put(mouse, windows["window2"])
    follow.over("main", "clock", 600, 400, "Clock")
    assert follow._outline.shown is None                                 # over a window: marked in it instead
    put(mouse, None)
    follow.over("main", "clock", 600, 400, "Clock")
    follow.over("main", None)                                            # Esc
    assert follow._outline.shown is None
    follow.over("window2", "clock", 0, 0, "Clock")                       # the only pane of a window has one already
    assert follow._outline.shown is None and follow.let_go("window2", "clock", 0, 0) == {}
    follow.over("main", "clock", 600, 400, "Clock")
    bounds = follow.let_go("main", "clock", 600, 400)["bounds"]
    assert follow._outline.shown == (pane_drag.outline_frame(bounds, 1.5), "Clock")     # still there: the window opens in it


def test_a_drag_whose_page_goes_away_leaves_nothing_on_the_screen(drag, monkeypatch):
    monkeypatch.setattr(pane_drag, "MINDS", 0.02)
    follow, windows, mouse = drag
    follow.over("window3", "clock", 600, 400, "Clock")                   # and then its window closes: not a word more
    time.sleep(0.2)
    assert follow._outline.shown                                         # held still: the drag goes on
    mouse["held"] = False
    end = time.monotonic() + 5
    while follow._outline.shown and time.monotonic() < end:
        time.sleep(0.01)
    assert follow._outline.shown is None
    mouse["held"] = True
    put(mouse, windows["window2"], 30, 40)
    follow.over("window3", "clock", 600, 400, "Clock")                   # the same, marked in another window
    mouse["held"] = False
    while windows["window2"].told[-1] != "over(null, 0, 0)" and time.monotonic() < end:
        time.sleep(0.01)
    assert windows["window2"].told[-1] == "over(null, 0, 0)"


def test_what_the_page_asks_never_raises_into_it(monkeypatch):
    api = window.WindowApi("http://127.0.0.1:1")

    def broken(windows, skip=None):
        raise OSError("no")
    for read in (broken, lambda windows, skip=None: None):
        monkeypatch.setattr(pane_drag, "read_pointer", read)
        assert api.drop_bounds(600, 400) is None and api.pane_let_go("main", "clock", 600, 400) is None
        assert api.pane_over("main", None) is None
        api.pane_over("main", "clock")
    monkeypatch.setattr(pane_drag, "read_pointer", lambda windows, skip=None: {"held": False, "over": None})
    assert api.drop_bounds("wide", None) is None


@pytest.mark.parametrize("change", [{"held": True}, {"over": pane_drag.OURS}])
def test_a_browsers_drag_opens_no_window_when_cancelled_or_over_one_of_ours(monkeypatch, change):
    api = window.WindowApi("http://127.0.0.1:1")
    found = {"at": (1800, 900), "held": False, "over": None, "scale": 1.5, "area": [0, 0, 3000, 1500]}
    monkeypatch.setattr(pane_drag, "read_pointer", lambda windows, skip=None: found)
    assert api.drop_bounds(600, 400) == [1160, 588, 600, 400]
    found.update(change)
    assert api.drop_bounds(600, 400) is None


# --- a pane window dragged by its title bar

@pytest.fixture
def moving(drag, monkeypatch):
    """window2 being dragged by its title bar: the PaneDrag's _follow running, and how to end it."""
    follow, windows, mouse = drag
    monkeypatch.setattr(pane_drag, "LOOKS", 0.005)
    ended = threading.Event()
    thread = threading.Thread(target=follow._follow, args=("window2", windows["window2"], ended), daemon=True)

    def finish(held=False):
        mouse["held"] = held
        ended.set()
        thread.join(5)
        assert not thread.is_alive()

    def until(w, said):
        end = time.monotonic() + 5
        while said not in w.told:
            assert time.monotonic() < end, (said, w.told)
            time.sleep(0.005)
    thread.start()
    time.sleep(0.05)
    yield windows, mouse, until, finish
    ended.set()


def test_a_window_dragged_over_another_shows_where_it_would_dock_and_docks_there(moving):
    windows, mouse, until, finish = moving
    put(mouse, windows["main"], 30, 40)
    until(windows["main"], 'over({"window": "window2"}, 30, 40)')
    finish()
    assert windows["main"].told[-2:] == ["over(null, 0, 0)", 'drop({"window": "window2"}, 30, 40)']


@pytest.mark.parametrize("how", ["Esc", "Ctrl", "outside"])
def test_a_window_dragged_stays_one_with_esc_or_ctrl_or_nothing_under_it(moving, how):
    windows, mouse, until, finish = moving
    put(mouse, windows["main"], 30, 40)
    until(windows["main"], 'over({"window": "window2"}, 30, 40)')
    if how == "Ctrl":
        mouse["ctrl"] = True
    elif how == "outside":
        put(mouse, None)
    if how != "Esc":
        until(windows["main"], "over(null, 0, 0)")                       # the mark goes at once
    finish(held=how == "Esc")
    assert windows["main"].told[-1] == "over(null, 0, 0)" and not any("drop" in t for t in windows["main"].told)


def test_a_press_on_a_title_bar_that_moves_nothing_docks_nothing(moving):
    windows, mouse, until, finish = moving
    mouse.update(over=windows["main"], client=(5, 5))                    # behind it, all along
    time.sleep(0.05)
    finish()
    assert windows["main"].told == []


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows reading")
def test_windows_tells_the_mouse_and_its_screen_without_any_window_of_ours():
    found = pane_drag.read_pointer([])
    if found is None:
        pytest.skip("no desktop to read a mouse on (a locked session)")
    left, top, right, bottom = found["area"]
    assert left < right and top < bottom and found["scale"] == 1
    assert isinstance(found["held"], bool) and isinstance(found["ctrl"], bool)


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows windows")
def test_a_real_window_that_starts_and_stops_moving_docks_in_the_one_under_it(tmp_path):
    """Two pywebview windows, off the screen: Windows' own messages for a move by the title bar begin
    and end it (the mouse, and where on the window it is, are given)."""
    pytest.importorskip("webview")
    script = tmp_path / "two.py"
    script.write_text(textwrap.dedent('''
        import json, sys, threading, time
        import webview
        from lumensynth import pane_drag
        page = "<script>window.told = []; window.paneDrag = {over: (...a) => told.push(['over', ...a]), drop: (...a) => told.push(['drop', ...a])}</script>"
        at = dict(x=-9000, y=-9000, width=300, height=200)
        main = webview.create_window("main", html=page, **at)
        windows = {"main": main}
        mouse = {"at": (0, 0), "held": True, "ctrl": False, "over": main, "client": (7, 8), "scale": 1, "area": [0, 0, 9, 9]}
        skipped, pane = [], None
        pane_drag.read_pointer = lambda given, skip=None: (skipped.append(skip is pane), dict(mouse))[1]
        pane_drag.by_title_bar = lambda form: True
        def go():
            global pane
            try:
                main.events.loaded.wait(30)
                pane = windows["window2"] = webview.create_window("pane", html=page, **at)     # as sync_windows: the app is running
                pane.events.loaded.wait(30)                 # shown long since
                pane_drag.PaneDrag(lambda: windows).watch("window2", pane)
                say = lambda message: pane_drag._user32().SendMessageW(pane_drag._handle(pane), message, 0, 0)
                say(0x231); time.sleep(0.3); mouse["at"] = (50, 50); time.sleep(0.5)
                mouse["held"] = False; say(0x232); time.sleep(0.8)
                print("TOLD", json.dumps([main.evaluate_js("told"), pane.evaluate_js("told"), all(skipped)]), flush=True)
            finally:
                for w in windows.values(): w.destroy()
        webview.start(go)
    '''), encoding="utf-8")
    ran = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=90,
                         env={**os.environ, "PYTHONPATH": ROOT}, cwd=ROOT)
    said = [line for line in ran.stdout.splitlines() if line.startswith("TOLD ")]
    if not said and "webview" in ran.stderr.lower() and "runtime" in ran.stderr.lower():
        pytest.skip("no WebView2 runtime here")
    assert said, ran.stderr[-1500:]
    main, pane, skipped = json.loads(said[0][5:])
    assert ["over", {"window": "window2"}, 7, 8] in main and main[-1] == ["drop", {"window": "window2"}, 7, 8]
    assert pane == [] and skipped


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows windows")
def test_the_real_outline_is_where_it_should_be_and_takes_neither_mouse_nor_focus(tmp_path):
    pytest.importorskip("webview")
    script = tmp_path / "outline.py"
    script.write_text(textwrap.dedent('''
        import ctypes, json, time
        from ctypes import wintypes
        import webview
        from lumensynth import pane_drag
        main = webview.create_window("main", html="main", x=-9000, y=-9000, width=300, height=200, focus=False)
        def drawn(form):                                # its edge, its middle's lightest, and a corner of the inside
            from System import Action
            from System.Drawing import Bitmap, Rectangle
            size, got = (form.Width, form.Height), {}
            def look():
                picture = Bitmap(*size)
                form.DrawToBitmap(picture, Rectangle(0, 0, *size))
                rgb = lambda x, y: [picture.GetPixel(x, y).R, picture.GetPixel(x, y).G, picture.GetPixel(x, y).B]
                got.update(edge=rgb(1, 1), inside=rgb(12, 12), letters=max(rgb(x, y)[0] for x in range(200, 300) for y in range(150, 190)))
            form.Invoke(Action(look))
            return got
        def go():
            try:
                main.events.loaded.wait(30)
                user32, outline, rect = pane_drag._user32(), pane_drag.Outline(lambda: main), wintypes.RECT()
                front = user32.GetForegroundWindow()
                for x in range(-8000, -7900, 5):                        # as a drag asks, many times a second
                    outline.show([x, -8000, 500, 340], "Clock")
                    time.sleep(0.01)
                time.sleep(0.4)
                hwnd = outline._form.Handle.ToInt64()
                user32.GetWindowRect(hwnd, ctypes.byref(rect))
                said = {"frame": [rect.left, rect.top, rect.right, rect.bottom], "shown": user32.IsWindowVisible(hwnd),
                        "style": user32.GetWindowLongW(hwnd, -20), "drawn": drawn(outline._form),
                        "at": pane_drag._topmost_at(user32, wintypes.POINT(-7800, -7800), None) == hwnd,
                        "focus": [front, user32.GetForegroundWindow(), hwnd, main.native.Handle.ToInt64()]}
                outline.hide_after(0.1); time.sleep(0.5)
                said["hidden"] = not user32.IsWindowVisible(hwnd)
                print("SAID", json.dumps(said), flush=True)
            finally:
                main.destroy()
        webview.start(go)
    '''), encoding="utf-8")
    ran = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=90,
                         env={**os.environ, "PYTHONPATH": ROOT}, cwd=ROOT)
    said = [line for line in ran.stdout.splitlines() if line.startswith("SAID ")]
    assert said, (ran.stdout[-500:], ran.stderr[-1500:])
    said = json.loads(said[0][5:])
    assert said["frame"] == [-7905, -8000, -7405, -7660] and said["shown"] and said["hidden"], said
    assert said["style"] & 0x080000A0 == 0x080000A0 and not said["at"], said     # the mouse goes through
    before, after, outline, main = said["focus"]
    assert after != outline and (after != main or before == main), said      # (someone at the PC may change windows meanwhile)
    assert said["drawn"]["edge"] == [0x7f, 0xb4, 0xff] and said["drawn"]["inside"] == [0x16, 0x29, 0x3f], said
    assert said["drawn"]["letters"] > 200, said                             # its name, in white


@pytest.mark.skipif(sys.platform != "win32", reason="only there is a pane window's move followed")
def test_a_window_that_opens_where_it_was_outlined_never_waits_for_itself(monkeypatch):
    class Shown(list):                          # pywebview's event, of a window that shows as it is made
        def __iadd__(self, fn):
            self.append(fn)
            return self

        def is_set(self):
            return True

    class Asks(FakeOutline):                    # the real one hides on the UI thread of a window it asks for
        def __init__(self, owner):
            self.hide = lambda: owner() and hidden.append(True)

    form = types.SimpleNamespace(ResizeBegin=Shown(), ResizeEnd=Shown())
    made = types.SimpleNamespace(native=form, events=types.SimpleNamespace(shown=Shown(), closed=Shown()))
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(create_window=lambda *a, **k: made))
    monkeypatch.setattr(pane_drag, "Outline", Asks)
    hidden, api = [], window.WindowApi("http://127.0.0.1:1")
    opening = threading.Thread(target=api.sync_windows, args=([{"id": "window2"}],), daemon=True)
    opening.start()
    opening.join(5)
    assert not opening.is_alive() and hidden and not api._lock.locked()
    assert len(form.ResizeBegin) == 1           # and it is followed
