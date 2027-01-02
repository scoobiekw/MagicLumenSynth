"""Full Screen outputs (screens.py): where the picture goes on the display, naming and finding
displays, and the windows' thread opening, moving and closing windows as the Outputs ask, with
a stand-in for GLFW."""
import os
import random
import sys
import threading
import time
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from gl_context import standalone_context  # noqa: E402
from lumensynth import projectors  # noqa: E402
from lumensynth import screens  # noqa: E402
from lumensynth.screens import Screens  # noqa: E402
from lumensynth.screens import find  # noqa: E402
from lumensynth.screens import named  # noqa: E402
from lumensynth.screens import placement  # noqa: E402


def test_fit_keeps_all_of_the_picture_with_black_bars():
    assert placement((1920, 1080), (1920, 1200), "fit") == (0, 60, 1920, 1080)
    assert placement((1080, 1080), (1920, 1080), "fit") == (420, 0, 1080, 1080)


def test_fill_covers_the_display_and_overhangs_it():
    assert placement((1920, 1080), (1920, 1200), "fill") == (-107, 0, 2133, 1200)


def test_stretch_and_one_to_one():
    assert placement((1280, 720), (1920, 1200), "stretch") == (0, 0, 1920, 1200)
    assert placement((1280, 720), (1920, 1200), "one_to_one") == (320, 240, 1280, 720)


LISTED = [("DELL U2720Q", r"\\.\DISPLAY1", 0, 0, 3840, 2160, 60),
          ("Generic PnP Monitor", r"\\.\DISPLAY2", 3840, 0, 1920, 1080, 60),
          ("Generic PnP Monitor", r"\\.\DISPLAY3", 5760, 0, 1920, 1080, 30)]


def test_displays_are_named_by_name_a_second_of_a_name_numbered():
    shown = named(LISTED)
    assert [d.name for d in shown] == ["DELL U2720Q", "Generic PnP Monitor", "Generic PnP Monitor 2"]
    assert shown[0].label == "1: DELL U2720Q 3840×2160 60 Hz"


def test_a_display_is_found_by_name_number_or_part_of_its_name():
    shown = named(LISTED)
    assert find(shown, "Generic PnP Monitor 2").device == r"\\.\DISPLAY3"
    assert find(shown, "2").device == r"\\.\DISPLAY2"
    assert find(shown, "dell").device == r"\\.\DISPLAY1"
    assert find(shown, "") is None and find(shown, "Sony") is None


class FakeWindow:
    def __init__(self, log, display, sender, on_toggle=None):
        self.log, self.sender, self.handle, self.scaling = log, sender, id(self), None
        self.on_toggle = on_toggle                  # what Ctrl+Shift+D on the window calls
        self.display = display.name
        log.append(("open", display.name, sender))

    def place(self, display):
        self.display = display.name

    def draw(self, vsync):
        pass

    def close(self):
        self.log.append(("close", self.sender))


class FakeGlfw:
    def __init__(self):
        self.listed, self.ours, self.log = list(LISTED), set(), []

    def poll(self):
        pass

    def displays(self):
        return self.listed

    def app_display_devices(self, exclude=()):
        return self.ours

    def window(self, display, sender, on_toggle=None, on_blackout=None):
        self.last = FakeWindow(self.log, display, sender, on_toggle)
        return self.last

    def terminate(self):
        self.log.append(("terminate",))


def settle(s, owner, check, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        st = s.statuses().get(owner)
        if st is not None and check(st):
            return st
        time.sleep(0.02)
    raise AssertionError(f"{owner}: {s.statuses().get(owner)}")


def frame(s, shows, owners=("fs1", "fs2")):
    for owner, display in shows.items():
        s.show(owner, display, "fit", screens.sender_name(owner))
    s.end_frame(set(owners))


def test_a_window_opens_on_its_display_and_closes_when_no_longer_shown(monkeypatch):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    g = FakeGlfw()
    s = Screens(backend=g)
    try:
        frame(s, {"fs1": "DELL"})
        st = settle(s, "fs1", lambda st: st["showing"])
        assert st["display"] == "DELL U2720Q" and st["error"] is None and st["warning"] is None
        assert g.log[0] == ("open", "DELL U2720Q", "Magic LumenSynth Full Screen fs1")
        frame(s, {})                                            # switched off, or off air
        end = time.monotonic() + 3
        while ("close", "Magic LumenSynth Full Screen fs1") not in g.log and time.monotonic() < end:
            time.sleep(0.02)
        assert ("close", "Magic LumenSynth Full Screen fs1") in g.log
        st = settle(s, "fs1", lambda st: not st["showing"])     # and says so: it is watched on no display (App.editing_refused)
        assert st["error"] is None and st["warning"] is None
    finally:
        s.release()
    assert g.log[-1] == ("terminate",)


def test_a_display_not_connected_says_so_and_shows_when_it_comes_back(monkeypatch):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    g = FakeGlfw()
    g.listed = LISTED[:1]
    s = Screens(backend=g)
    try:
        frame(s, {"fs1": "Generic PnP Monitor", "fs2": "none"})
        st = settle(s, "fs1", lambda st: st["error"])
        assert "No display called 'Generic PnP Monitor'" in st["error"] and not st["showing"]
        assert settle(s, "fs2", lambda st: st["error"])["error"] == "Choose a display"
        g.listed = list(LISTED)                                 # plugged in
        frame(s, {"fs1": "Generic PnP Monitor"})
        assert settle(s, "fs1", lambda st: st["showing"])["display"] == "Generic PnP Monitor"
    finally:
        s.release()


def test_covering_the_display_the_app_is_on_warns(monkeypatch):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    g = FakeGlfw()
    g.ours = {r"\\.\DISPLAY1"}
    s = Screens(backend=g)
    try:
        frame(s, {"fs1": "1"})
        st = settle(s, "fs1", lambda st: st["showing"])
        assert "MagicLumenSynth's own window" in st["warning"]
    finally:
        s.release()


def test_off_windows_full_screen_says_it_is_windows_only():
    s = Screens(platform="darwin")
    s.show("fs1", "1", "fit", "x")
    assert s.status["fs1"]["error"] == "Full Screen is Windows only for now"
    assert s.display_list() == []


def test_check_says_which_display_a_choice_names_and_whether_the_app_is_on_it(monkeypatch):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    g = FakeGlfw()
    g.ours = {r"\\.\DISPLAY1"}
    s = Screens(backend=g)
    try:
        s.display_list()                                        # starts looking
        end = time.monotonic() + 3
        while not s.displays and time.monotonic() < end:
            time.sleep(0.02)
        assert s.check("1") == {"name": "DELL U2720Q", "ui": True}
        assert s.check("generic")["ui"] is False
        assert s.check("none") == {"name": None, "ui": False}
        assert [d["ui"] for d in s.display_list()] == [True, False, False]
    finally:
        s.release()


def test_ctrl_shift_d_on_a_full_screen_window_asks_for_the_toggle(monkeypatch):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    g = FakeGlfw()
    asked = []
    s = Screens(backend=g)
    s.on_toggle = lambda: asked.append(1)
    try:
        frame(s, {"fs1": "DELL"})
        settle(s, "fs1", lambda st: st["showing"])
        g.last.on_toggle()                                      # the key, on the window
        assert asked == [1]
    finally:
        s.release()


def test_at_startup_a_full_screen_on_the_apps_display_is_switched_off_not_opened(monkeypatch):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    g = FakeGlfw()
    blocked = []
    s = Screens(backend=g)
    s.guard_startup(blocked.append, seconds=5)
    try:
        frame(s, {"fs1": "1", "fs2": "2"})
        time.sleep(0.2)
        assert g.log == []                                      # nothing opens before the app's window is seen
        g.ours = {r"\\.\DISPLAY1"}                           # the app's window appears, on display 1
        frame(s, {"fs1": "1", "fs2": "2"})
        st = settle(s, "fs1", lambda st: "switched off" in (st["error"] or ""))
        assert "switched off" in st["error"] and not st["showing"] and blocked == ["fs1"]
        assert settle(s, "fs2", lambda st: st["showing"])["display"] == "Generic PnP Monitor"
        assert all(entry[1] != "DELL U2720Q" for entry in g.log)
        frame(s, {"fs1": "1", "fs2": "2"})                      # until the host has switched it off,
        time.sleep(0.2)                                         # it stays closed
        assert all(entry[1] != "DELL U2720Q" for entry in g.log)
        frame(s, {"fs2": "2"})                                  # switched off
        time.sleep(0.1)
        frame(s, {"fs1": "1", "fs2": "2"})                      # switched on again: it opens
        assert settle(s, "fs1", lambda st: st["showing"])["warning"]
    finally:
        s.release()


def test_with_no_app_window_the_startup_check_gives_up_and_opens(monkeypatch):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    g = FakeGlfw()                                              # --no-window, --browser: never ours
    s = Screens(backend=g)
    s.guard_startup(lambda owner: None, seconds=0.3)
    try:
        frame(s, {"fs1": "1"})
        assert settle(s, "fs1", lambda st: st["showing"])
    finally:
        s.release()


# ---------------------------------------------------------------- the app's own windows (Windows)
def test_the_apps_display_devices_leave_out_the_windows_asked(monkeypatch):
    monkeypatch.setattr(screens, "_app_windows", lambda: {1: r"\\.\DISPLAY1", 2: r"\\.\DISPLAY2", 3: r"\\.\DISPLAY1"})
    assert screens._app_display_devices({2}) == {r"\\.\DISPLAY1"}
    assert screens._app_display_devices({1, 3}) == {r"\\.\DISPLAY2"}


def _own_window():
    """A visible 1 x 1 top-level window of this process, far off every screen (none shows)."""
    import ctypes  # noqa: PLC0415 (Windows only)
    from ctypes import wintypes  # noqa: PLC0415
    user32 = ctypes.windll.user32
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                       ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                       wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    WS_POPUP, WS_VISIBLE, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = 0x80000000, 0x10000000, 0x80, 0x08000000
    hwnd = user32.CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, "STATIC", "lumensynth test", WS_POPUP | WS_VISIBLE,
                                  -32000, -32000, 1, 1, None, None, None, None)
    assert hwnd
    return hwnd, lambda: user32.DestroyWindow(wintypes.HWND(hwnd))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_the_apps_own_windows_are_found_with_their_display():
    hwnd, destroy = _own_window()
    try:
        found = screens._app_windows()
        assert found.get(hwnd, "").startswith(r"\\.\DISPLAY")
        assert screens._app_display_devices({hwnd}) == {d for h, d in found.items() if h != hwnd}
    finally:
        destroy()
    assert hwnd not in screens._app_windows()


@pytest.mark.timing
@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_listing_the_apps_windows_never_waits_on_a_thread_busy_in_python():
    # Through ctypes.windll each of the hundreds of calls gave the GIL away and waited up to the
    # switch interval (5 ms) for it back: with one busy thread a listing took seconds.
    stop = threading.Event()

    def busy():
        while not stop.is_set():
            pass
    t = threading.Thread(target=busy, daemon=True)
    t.start()
    try:
        times = []
        for _ in range(5):
            start = time.perf_counter()
            screens._app_windows()
            times.append(time.perf_counter() - start)
    finally:
        stop.set()
        t.join()
    assert max(times) < 0.1, times


# ---------------------------------------------------------------- a display that drops out (an HDMI handshake, a cable)
class Mode:
    class size:
        width, height = 1920, 1080
    refresh_rate = 60


class FakeLib:
    """The glfw package as _Glfw and the projector windows read monitors from it. Windows has just
    dropped the monitor `gone`: GLFW still lists it, but it has no video mode, which glfw raises for."""
    gone = "b"

    def get_monitors(self):
        return ["a", "b"]

    def get_monitor_name(self, m):
        return f"Monitor {m}".encode()

    def get_video_mode(self, m):
        if m == self.gone:
            raise ValueError("NULL pointer access")
        return Mode

    def get_monitor_pos(self, m):
        return {"a": (0, 0), "b": (1920, 0)}[m]

    def get_win32_adapter(self, m):
        return {"a": rb"\\.\DISPLAY1", "b": rb"\\.\DISPLAY2"}[m]

    def get_win32_monitor(self, m):
        return self.get_win32_adapter(m) + rb"\Monitor0"


def test_a_display_windows_has_just_dropped_is_left_out_of_the_list_until_it_is_back():
    g = object.__new__(screens._Glfw)
    g.glfw = FakeLib()
    g.monitor_ids = lambda: {r"\\.\DISPLAY1\Monitor0": "LAPTOP on 1", r"\\.\DISPLAY2\Monitor0": "PROJECTOR on 2"}
    assert [(d[0], d[7]) for d in g.displays()] == [("Monitor a", "LAPTOP on 1")]
    g.glfw.gone = None
    assert [(d[0], d[7]) for d in g.displays()] == [("Monitor a", "LAPTOP on 1"), ("Monitor b", "PROJECTOR on 2")]


@pytest.mark.skipif(sys.platform != "win32", reason="reads Windows' displays")
def test_windows_says_which_monitor_each_display_is():
    ids = screens._monitor_ids()
    assert all(k.startswith("\\\\.\\DISPLAY") for k in ids) and len(set(ids.values())) == len(ids)


def fails(times, then):
    """A stand-in for one of FakeGlfw's calls that raises `times` times, then is `then`."""
    left = [times]

    def call(*args, **kwargs):
        if left[0] > 0:
            left[0] -= 1
            raise ValueError("NULL pointer access")
        return then(*args, **kwargs)
    call.left = left
    return call


@pytest.mark.parametrize("call", ["displays", "app_display_devices", "poll"])
def test_the_windows_thread_outlives_a_call_that_fails_and_the_window_stays_open(monkeypatch, call):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    monkeypatch.setattr(screens, "OURS_EVERY", 0.0)
    g = FakeGlfw()
    s = Screens(backend=g)
    try:
        frame(s, {"fs1": "DELL"})
        settle(s, "fs1", lambda st: st["showing"])
        thread, failing = s._thread, fails(3, getattr(g, call))
        setattr(g, call, failing)
        end = time.monotonic() + 5
        while failing.left[0] and time.monotonic() < end:
            time.sleep(0.02)
        assert not failing.left[0], "it stopped calling: the thread has ended"
        settle(s, "fs1", lambda st: st["showing"])
        assert s._thread is thread and thread.is_alive()
        assert [e[0] for e in g.log] == ["open"]            # the same window, never closed
    finally:
        s.release()


def test_a_full_screen_switched_on_after_a_failed_listing_opens(monkeypatch):
    # as at 22:42 on 2026-12-26: a display dropped out with nothing showing, and every Full Screen
    # switched on after it said it was on air and opened no window
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    g = FakeGlfw()
    g.displays = fails(3, g.displays)
    s = Screens(backend=g)
    try:
        s.display_list()                                    # the page is open: the displays are listed
        end = time.monotonic() + 5
        while g.displays.left[0] and time.monotonic() < end:
            time.sleep(0.02)
        frame(s, {"fs1": "DELL"})
        settle(s, "fs1", lambda st: st["showing"])
    finally:
        s.release()


def test_a_windows_thread_that_has_ended_is_started_again():
    g = FakeGlfw()
    s = Screens(backend=g)
    try:
        s._thread = threading.Thread(target=lambda: None)   # ended, however it did
        s._thread.start()
        s._thread.join()
        frame(s, {"fs1": "DELL"})
        settle(s, "fs1", lambda st: st["showing"])
    finally:
        s.release()


def test_a_window_that_cant_draw_is_closed_and_opened_again(monkeypatch):
    monkeypatch.setattr(screens, "AGAIN", 0.05)
    g = FakeGlfw()
    s = Screens(backend=g)
    try:
        frame(s, {"fs1": "DELL"})
        settle(s, "fs1", lambda st: st["showing"])
        g.last.draw = fails(1, lambda vsync: None)          # its GL context went with the display
        end = time.monotonic() + 3
        while [e[0] for e in g.log] != ["open", "close", "open"] and time.monotonic() < end:
            time.sleep(0.02)
        assert [e[0] for e in g.log] == ["open", "close", "open"]
        settle(s, "fs1", lambda st: st["showing"] and st["error"] is None)
    finally:
        s.release()


def test_a_display_keeps_its_name_when_another_of_the_same_name_drops_out(monkeypatch):
    # three alike: the middle one is the projector, and mustn't hand its name, and its picture, to the last
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    def pnp(n, which):
        return ("PnP", rf"\\.\DISPLAY{n}", 1920 * n, 0, 1920, 1080, 60, which)
    three = [pnp(1, "laptop"), pnp(2, "projector"), pnp(3, "pad")]
    known = {}
    assert [d.name for d in named(three, known)] == ["PnP", "PnP 2", "PnP 3"]
    assert [(d.name, d.device) for d in named([three[0], three[2]], known)] == [
        ("PnP", r"\\.\DISPLAY1"), ("PnP 3", r"\\.\DISPLAY3")]
    assert [d.name for d in named(three, known)] == ["PnP", "PnP 2", "PnP 3"]
    # Windows gives the one left the dropped one's number: it is still the same monitor
    assert [(d.name, d.device) for d in named([three[0], pnp(2, "pad")], known)] == [
        ("PnP", r"\\.\DISPLAY1"), ("PnP 3", r"\\.\DISPLAY2")]
    # another projector, or another socket: the name no display listed now has is its own
    assert [d.name for d in named([three[0], three[2], pnp(7, "another")], known)] == ["PnP", "PnP 3", "PnP 2"]
    # and the first projector, back beside it, is a fourth
    assert [d.name for d in named([*three, pnp(7, "another")], known)] == ["PnP", "PnP 4", "PnP 3", "PnP 2"]

    g = FakeGlfw()
    g.listed = list(three)
    s = Screens(backend=g)
    try:
        frame(s, {"fs1": "PnP 2"})
        settle(s, "fs1", lambda st: st["showing"])
        g.listed = [three[0], three[2]]
        st = settle(s, "fs1", lambda st: not st["showing"])
        assert "No display called" in st["error"]
        time.sleep(0.2)
        assert [e[:2] for e in g.log] == [("open", "PnP 2"), ("close", "Magic LumenSynth Full Screen fs1")]
        g.listed = list(three)
        settle(s, "fs1", lambda st: st["showing"] and st["display"] == "PnP 2")
    finally:
        s.release()


def test_a_projector_off_as_the_app_starts_keeps_its_name_and_its_full_screen_waits_for_it(monkeypatch, tmp_path):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    laptop, projector, pad, another = [
        ("PnP", rf"\\.\DISPLAY{n}", 1920 * n, 0, 1920, 1080, 60, which)
        for n, which in enumerate(("laptop", "projector", "pad", "another"), 1)]
    kept = tmp_path / screens.NAMES_FILE

    def run(first, then=None):
        """The app started with the displays `first`, then `then` connected: where fs1's window opened."""
        g = FakeGlfw()
        g.listed = first
        s = Screens(backend=g)
        s.remember(str(kept))
        try:
            frame(s, {"fs1": "PnP 2"})
            if then is not None:
                st = settle(s, "fs1", lambda st: st["error"])
                assert "No display called 'PnP 2'" in st["error"] and not g.log
                g.listed = then
            settle(s, "fs1", lambda st: st["showing"])
            return next(d.device for d in s.displays if d.name == "PnP 2")
        finally:
            s.release()
    assert run([laptop, projector, pad]) == projector[1]
    assert run([laptop, pad], [laptop, pad, projector]) == projector[1]     # GLFW lists a late one last
    assert run([laptop, pad], [laptop, pad, another]) == another[1]         # a venue's own projector stands in
    kept.write_text("{broken")
    assert run([laptop, projector, pad]) == projector[1]                    # begun again


def test_duplicated_displays_share_a_device_and_each_has_a_name_of_its_own():
    both = [("PnP", r"\\.\DISPLAY1", 0, 0, 1920, 1080, 60, which) for which in ("laptop", "projector")]
    known = {}
    for _ in range(2):
        assert [d.name for d in named(both, known)] == ["PnP", "PnP 2"]
    unread = [d[:7] for d in both]                              # Windows wouldn't say which monitor each is
    for _ in range(2):
        assert [d.name for d in named(unread, {})] == ["PnP", "PnP 2"]


class Pointer:
    """A GLFW monitor pointer, which can't be a dict's key."""
    __hash__ = None

    def __init__(self, m):
        self.m = m


def test_projector_windows_list_glfws_own_monitor_pointers():
    class Lib(FakeLib):
        gone = None

        def get_monitors(self):
            return [Pointer("a"), Pointer("b")]
    for call in ("get_monitor_name", "get_video_mode", "get_monitor_pos", "get_win32_adapter"):
        setattr(Lib, call, lambda self, p, real=getattr(FakeLib, call): real(self, p.m))
    g = object.__new__(projectors._Glfw)
    g.glfw, g.lock = Lib(), threading.RLock()
    assert [m[0] for m in g.monitors()] == ["Monitor a", "Monitor b"]


def test_projector_windows_leave_out_a_display_windows_has_just_dropped():
    g = object.__new__(projectors._Glfw)
    g.glfw, g.lock = FakeLib(), threading.RLock()
    assert [m[0] for m in g.monitors()] == ["Monitor a"]
    with pytest.raises(RuntimeError, match="isn't connected"):
        g._handle(projectors.Monitor("Monitor b", 1920, 0, 1920, 1080))


def test_a_full_screen_that_keeps_failing_says_why(monkeypatch):
    monkeypatch.setattr(screens, "LIST_EVERY", 0.0)
    g = FakeGlfw()
    g.displays = fails(10 ** 6, g.displays)
    s = Screens(backend=g)
    try:
        frame(s, {"fs1": "DELL"})
        st = settle(s, "fs1", lambda st: st["error"])
        assert "NULL pointer access" in st["error"] and not st["showing"]
    finally:
        s.release()


# ---------------------------------------------------------------- what a window draws of a frame

def test_a_frame_shows_over_black_so_a_fader_that_lowers_its_opacity_darkens_it():
    """The Composition's Master leaves the sent colour as it was and lowers only its alpha."""
    ctx = standalone_context(330)
    try:
        program = ctx.program(vertex_shader=screens.VERTEX, fragment_shader=screens.FRAGMENT)
        vao, fbo = ctx.vertex_array(program, []), ctx.simple_framebuffer((1, 1), 4)
        shown = []
        for alpha in (255, 128, 64, 0):
            texture = ctx.texture((1, 1), 4, bytes((200, 120, 0, alpha)))
            texture.use(0)
            fbo.use()
            vao.render(vertices=3)
            shown.append(list(fbo.read(components=4)))
        # 128/255 and 64/255 of the light of sRGB 200 are 147 and 106; of 120, 87 and 61 (sRGB's own formula, by hand)
        for got, want in zip(shown, ([200, 120, 0], [147, 87, 0], [106, 61, 0], [0, 0, 0])):
            assert got[:3] == pytest.approx(want, abs=1) and got[3] == 255
    finally:
        ctx.release()


# ---------------------------------------------------------------- how long a frame stays up (Hold)
def ups(fps, hz, phase, hold=True, spare=False, seconds=60, late=0.0, seed=1):
    """How many refreshes each frame is up on a display at `hz`, and how many frames are never shown, for frames
    handed over at `fps` about 7 ms after each is due (the laptop's times) and `phase` ms after a refresh. `late`: the
    share of the window's turns that come 6 to 22 ms after their refresh. hold=False: the newest at every refresh.
    spare: the frame before the newest can be had as well, and one waits."""
    r, now = random.Random(seed), [0.0]
    ready = [n / fps + (phase + r.uniform(6.5, 9.5)) / 1000 for n in range(int(seconds * fps))]
    h, waiting, n, got, shown, counted, never, turn = screens.Hold(clock=lambda: now[0]), screens.Waiting(), 0, 0, None, [], 0, 0.0
    for refresh in range(1, int(seconds * hz)):
        turn = now[0] = max(turn + 0.0003, refresh / hz + (r.uniform(0.006, 0.022) if r.random() < late else 0.0))
        while n < len(ready) and ready[n] <= turn:
            n += 1
        keep = hold and h.keep()
        kept = spare and h.fits
        if kept or not keep:                        # the window's turn, as _Window.draw has it
            for frame in range(max(got + 1, n - int(spare)), n + 1):
                waiting.came(frame, None)
            got = n
        if not keep:
            taken, _ = waiting.take(kept)
            if taken is not None:
                never += taken[0] - shown - 1 if shown else 0
                counted.append(0)
                shown = taken[0]
            h.took(shown)
        if counted:
            counted[-1] += 1
    return counted[1:-1], never


def uneven(counted, each, after=0):
    return sum(1 for c in counted[after:] if c != each) / len(counted[after:])


@pytest.mark.parametrize("fps, hz, each", [(30, 60.0, 2), (30, 59.94, 2), (30, 60.003, 2), (25, 50.0, 2), (30, 119.88, 4), (24, 72.0, 3), (30, 300.0, 10)])
def test_each_frame_is_up_as_long_as_the_others_wherever_it_falls_between_two_refreshes(fps, hz, each):
    worst = 0.0
    for phase in range(0, 42, 2):
        counted, never = ups(fps, hz, phase)
        # from its third second on; the two clocks drift apart, so now and then a frame has to slip. (At 300 Hz a
        # refresh is as long as the frames' own jitter, so a few slip until they settle.)
        assert uneven(counted, each, after=2 * fps) <= 0.01 and never <= 6, phase
        worst = max(worst, uneven(ups(fps, hz, phase, hold=False)[0], each, after=2 * fps))
    assert worst > 0.05                         # what the newest frame at every refresh comes to


def test_a_window_whose_thread_is_often_late_still_shows_nearly_every_frame_evenly():
    for phase in range(0, 34, 3):
        held, newest = ups(30, 60.0, phase, late=0.07), ups(30, 60.0, phase, hold=False, late=0.07)
        assert uneven(held[0], 2, after=60) < 0.06 and uneven(held[0], 2, after=60) < uneven(newest[0], 2, after=60), phase


@pytest.mark.parametrize("fps, hz", [(60, 60.0), (50, 60.0), (25, 60.0), (60, 30.0), (30, 3000.0)])
def test_frames_that_dont_fit_the_display_or_have_one_refresh_each_are_taken_as_they_come(fps, hz):
    for phase in (1, 9, 15):
        assert ups(fps, hz, phase) == ups(fps, hz, phase, hold=False)


def test_a_frame_is_never_held_past_hold_most_and_a_sender_that_begins_again_is_learned_again():
    now = [0.0]
    h = screens.Hold(clock=lambda: now[0])
    for refresh in range(80):                   # 30 fps on 60 Hz: two refreshes each
        now[0] = refresh / 60
        if not h.keep():
            h.took(1 + refresh // 2)
    assert h.each == 2
    now[0] += 1 / 60
    assert not h.keep()
    h.took(100)
    now[0] += screens.HOLD_MOST + 0.001         # the display stood still
    assert not h.keep()
    h.took(3)                                   # another sender: its numbers begin again
    assert h.each == 1 and not h.keep()
    h.took(None)                                # no picture
    assert h.each == 1 and not h.keep()


@pytest.mark.parametrize("fps, hz, each, most", [(30, 60.0, 2, 3), (30, 59.94, 2, 3), (25, 50.0, 2, 3), (30, 300.0, 10, 0)])
def test_with_a_frame_kept_ready_a_window_often_late_shows_every_frame(fps, hz, each, most):
    with_it, without = [], []
    for phase in range(0, 34, 3):
        counted, never = ups(fps, hz, phase, spare=True, late=0.09)
        assert never <= most and uneven(counted, each, after=2 * fps) <= 0.02, phase
        with_it.append(never)
        without.append(ups(fps, hz, phase, late=0.09)[1])
    assert sum(with_it) <= sum(without) / 8         # (the few are from before it has learned the display)


def test_at_a_frame_a_refresh_the_frame_before_makes_up_for_most_late_turns():
    with_it, without = (sum(ups(60, 60.0, phase, spare=spare, late=0.09)[1] for phase in range(0, 17, 3)) for spare in (True, False))
    assert with_it < without / 4


def test_the_frames_waiting_are_shown_in_turn_and_a_window_far_behind_lets_one_go():
    w = screens.Waiting()
    assert w.take(True) == (None, [])
    assert w.came(1, "a") == [] and w.came(2, "b") == []
    assert w.take(True) == ((1, "a"), []) and w.take(True) == ((2, "b"), [])
    w.came(3, "c"), w.came(4, "d")
    assert w.came(5, "e") == ["c"]
    assert w.take(True) == ((4, "d"), []) and w.take(True) == ((5, "e"), [])
    w.came(6, "f"), w.came(7, "g")
    assert w.take(False) == ((7, "g"), ["f"])       # without the spare: the newest


def test_which_monitor_each_display_is_is_asked_only_around_a_change(monkeypatch):
    now, asked = [100.0], []
    monkeypatch.setattr(screens.time, "monotonic", lambda: now[0])
    rows = {"a": ("Dell", 0), "b": ("Dell", 1920)}
    mode = types.SimpleNamespace(size=types.SimpleNamespace(width=1920, height=1080), refresh_rate=60)
    g = screens._Glfw.__new__(screens._Glfw)
    g.glfw = types.SimpleNamespace(get_monitors=lambda: list(rows), get_monitor_name=lambda m: rows[m][0], get_video_mode=lambda m: mode,
                                   get_monitor_pos=lambda m: (rows[m][1], 0), get_win32_adapter=lambda m: m, get_win32_monitor=lambda m: m + "0")
    g.monitor_ids = lambda: asked.append(now[0]) or {m + "0": f"id {m}" for m in rows}

    def look(seconds):
        now[0] += seconds
        return [d[7] for d in g.displays()]
    assert look(0) == ["id a", "id b"]
    for _ in range(20):
        assert look(1) == ["id a", "id b"]
    assert len(asked) == 6                          # as it was first listed, and for IDS_FOR after
    del rows["a"]
    assert look(1) == ["id b"] and asked[-1] == now[0]


@pytest.fixture
def sender_and_window(monkeypatch):
    """A Full Screen's own senders and window on this thread, the window never shown: send(grey, size) as the Full Screen's
    service does, and turn(keep) -> (the number of the frame up, the grey of its picture's corner)."""
    if sys.platform != "win32":
        pytest.skip("Spout is Windows'")
    glfw, moderngl, SpoutGL = (pytest.importorskip(m) for m in ("glfw", "moderngl", "SpoutGL"))
    if not glfw.init():
        pytest.skip("GLFW didn't start")
    name = f"LumenSynth test {os.getpid()} {time.monotonic_ns()}"
    for call in ("show_window", "swap_buffers"):
        monkeypatch.setattr(glfw, call, lambda win: None)
    glfw.default_window_hints()
    glfw.window_hint(glfw.VISIBLE, False)
    home = glfw.create_window(64, 64, name, None, None)
    if not home:
        pytest.skip("no GL window here")
    glfw.make_context_current(home)
    ctx, handover = moderngl.create_context(), screens.Handover()
    senders = {n: SpoutGL.SpoutSender() for n in screens.slots(name)}
    for n, sender in senders.items():
        sender.setSenderName(n)
    w = screens._Window(glfw, screens.Display("Test", "Test", "", 0, 0, 64, 32), name)

    def send(grey, size=(64, 32)):
        glfw.make_context_current(home)
        number, slots = handover.number("fs"), handover.slots(name)
        n = slots[(number - 1) % len(slots)]
        handover.writing("fs", n)
        texture = ctx.texture(size, 4, bytes((grey, grey, grey, 255)) * (size[0] * size[1]))
        senders[n].sendTexture(texture.glo, screens.GL_TEXTURE_2D, *size, True, 0)
        ctx.finish()
        texture.release()
        handover.wrote("fs", n, number)

    def turn(keep=False):
        w.hold.keep, w.held = lambda: keep, handover.held.get("fs", {})
        w.draw(vsync=False)
        return w.frame, w.texture.read()[0] if w.texture is not None else None

    w.hold.fits, w.hold.took = True, lambda frame: None
    w.send, w.turn, w.handover = send, turn, handover
    w.stop = lambda: [handover.wrote("fs", n, None) for n in screens.slots(name)]
    yield w
    w.close()
    glfw.make_context_current(home)
    for sender in senders.values():
        sender.releaseSender()
    glfw.make_context_current(None)
    glfw.destroy_window(home)


def test_a_window_shows_each_frame_it_is_sent_once_and_in_turn(sender_and_window):
    w = sender_and_window
    assert w.turn() == (None, None)                 # nothing sent yet
    w.send(10)
    assert w.turn() == (1, 10) and w.turn() == (1, 10)
    w.send(20)
    assert w.turn(keep=True) == (1, 10)             # held: the next is fetched and waits
    w.send(30)
    assert w.turn() == (2, 20) and w.turn() == (3, 30) and w.turn() == (3, 30)
    w.send(40), w.send(50)                          # the window's turn came too late for 40
    assert w.turn() == (4, 40) and w.turn() == (5, 50)
    w.spare = False                                 # the frames don't fit the display: still sent to both in turn
    w.send(60), w.send(70)
    assert w.turn() == (7, 70)                      # the newest
    w.handover.spare = False                        # switched off: every frame goes to the first
    w.send(80), w.send(90)
    assert w.turn() == (9, 90) and list(w.held) == [w.sender]
    w.spare = w.handover.spare = True               # and on again
    w.send(100), w.send(110)
    assert w.turn() == (10, 100) and w.turn() == (11, 110)


def test_a_window_connects_to_both_its_senders_before_it_misses_a_frame(sender_and_window):
    w = sender_and_window
    for grey in (10, 20):
        w.send(grey)
        assert w.turn()[1] == grey
    assert len(w._receivers) == len(w._sizes) == 2
    w.send(30), w.send(40)
    assert w.turn() == (3, 30) and w.turn() == (4, 40)


def test_a_window_follows_its_senders_size_and_keeps_the_last_picture_when_it_stops(sender_and_window):
    w = sender_and_window
    for grey in range(10, 90, 10):
        w.send(grey)
        assert w.turn()[1] == grey
    assert len(w._free) <= 3                        # the pictures are used again
    w.send(100, (32, 32)), w.send(110, (32, 32))
    assert w.turn()[1] == 100 and w.turn()[1] == 110 and w.texture.size == (32, 32)
    w.send(120, (32, 32))
    assert w.turn()[1] == 120 and {p.size for p in w._free} == {(32, 32)}
    w.stop()
    assert w.turn() == (None, 120)


def test_a_frame_written_over_while_it_is_received_is_left_for_later(sender_and_window):
    w = sender_and_window
    w.send(10)
    assert w.turn() == (1, 10)
    w.send(20)
    fetch = w._fetch

    def overtaken(sender):
        picture = fetch(sender)
        w.held[sender] = None                       # the frame thread has begun to write the next
        return picture
    w._fetch = overtaken
    assert w.turn() == (1, 10)
