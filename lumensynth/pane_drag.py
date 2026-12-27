"""Panes dragged between the app's windows, and out of them (window.py's WindowApi; the page's side is
page/tiles.js).

A pane is dragged by its bar in the page, and a pane window by its title bar in the system. Either way
the window under the mouse shows where it would go, as a drag inside one window does, and letting go
puts it there; a pane let go outside every window gets one of its own. Only the host can see which
window is under the mouse, so it reads the mouse (read_pointer) and tells that window's page
(`paneDrag` in tiles.js) what is over it and where.

Windows only, but for drop_frame and read_pointer: elsewhere the page drags as a browser does, and asks
only whether a pane was let go outside (WindowApi.drop_bounds)."""
import ctypes
import json
import math
import os
import sys
import threading
from ctypes import wintypes

DROP_MIN = (480, 320)                   # the smallest window a pane dragged out gets
DROP_GRAB = (40, 12)                    # where the pointer is in it, from its top left
LOOKS = 1 / 30                          # seconds between two looks at the mouse while a window is dragged
OURS = "ours"                           # read_pointer's "over": a window of the app's no pane goes in


def inside(point, frames):
    """Whether a point (x, y) is in one of the frames [left, top, right, bottom]."""
    x, y = point
    return any(left <= x < right and top <= y < bottom for left, top, right, bottom in frames)


def drop_frame(point, size, area):
    """[x, y, width, height] of the window a pane let go at point gets: the pointer near its top
    left, about `size` (the pane's, at least DROP_MIN), wholly inside `area` (a screen's working
    area, [left, top, right, bottom])."""
    left, top = math.ceil(area[0]), math.ceil(area[1])
    right, bottom = math.floor(area[2]), math.floor(area[3])
    width = int(min(max(size[0], DROP_MIN[0]), right - left))
    height = int(min(max(size[1], DROP_MIN[1]), bottom - top))
    x = int(min(max(point[0] - DROP_GRAB[0], left), right - width))
    y = int(min(max(point[1] - DROP_GRAB[1], top), bottom - height))
    return [x, y, width, height]


def new_window(found, width, height):
    """Where a pane width x height let go at read_pointer's `found` gets a window: [x, y, width,
    height] in pywebview's units, or None: over a window of the app's, or a button still held (Esc
    cancelled the drag)."""
    if found is None or found["held"] or found["over"] is not None:
        return None
    size = float(width), float(height)
    if not all(map(math.isfinite, size)):
        return None
    scale = found["scale"]
    return drop_frame([v / scale for v in found["at"]], size, [v / scale for v in found["area"]])


def read_pointer(windows, skip=None):
    """The mouse, and what is under it: {"at": (x, y), "held": a button is down, "ctrl": Ctrl is, "area":
    its screen's working area [left, top, right, bottom], "over": the topmost window there if it is one
    of `windows` (pywebview's), OURS for another of the app's, None for none of them, "client": where
    in that window, in its page's pixels, "scale": these units to one of pywebview's}, y down. `skip`: a
    window looked through (the one being dragged). None where the mouse can't be read."""
    if sys.platform == "win32":
        return _read_windows(windows, skip)
    if sys.platform == "darwin":
        return _read_mac()
    return None


def _user32():
    w = wintypes
    user32 = ctypes.WinDLL("user32")        # one of its own: its argument types are set here alone
    for name, args, result in (
            ("MonitorFromPoint", [w.POINT, w.DWORD], w.HMONITOR), ("GetMonitorInfoW", [w.HMONITOR, w.LPVOID], w.BOOL),
            ("GetWindowRect", [w.HWND, w.LPVOID], w.BOOL), ("GetDpiForWindow", [w.HWND], w.UINT),
            ("GetWindowThreadProcessId", [w.HWND, w.LPVOID], w.DWORD), ("IsWindowVisible", [w.HWND], w.BOOL),
            ("IsIconic", [w.HWND], w.BOOL), ("GetWindowLongW", [w.HWND, ctypes.c_int], w.LONG),
            ("ScreenToClient", [w.HWND, w.LPVOID], w.BOOL), ("GetAsyncKeyState", [ctypes.c_int], w.SHORT),
            ("SendMessageW", [w.HWND, w.UINT, w.WPARAM, w.LPARAM], ctypes.c_ssize_t)):
        getattr(user32, name).argtypes, getattr(user32, name).restype = args, result
    return user32


def _handle(window):
    return window.native.Handle.ToInt64()


def _topmost_at(user32, point, skip):
    """The topmost top-level window at a point that takes the mouse, but `skip` (a handle), or None."""
    dwm = ctypes.WinDLL("dwmapi")
    found = []

    def look(hwnd, _):
        rect, cloaked = wintypes.RECT(), wintypes.DWORD()
        if hwnd == skip or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        if user32.GetWindowLongW(hwnd, -20) & 0x20:          # WS_EX_TRANSPARENT: an overlay the mouse goes through
            return True
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        if not inside((point.x, point.y), [[rect.left, rect.top, rect.right, rect.bottom]]):
            return True
        dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(cloaked), 4)     # DWMWA_CLOAKED: on another desktop
        if cloaked.value:
            return True
        found.append(hwnd)
        return False                                        # they come topmost first

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(look), 0)
    return found[0] if found else None


def _read_windows(windows, skip):
    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT),
                    ("flags", wintypes.DWORD)]

    user32 = _user32()
    point, info = wintypes.POINT(), MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    if not user32.GetCursorPos(ctypes.byref(point)):
        return None
    if not user32.GetMonitorInfoW(user32.MonitorFromPoint(point, 2), ctypes.byref(info)):   # 2: the nearest
        return None
    down = [user32.GetAsyncKeyState(key) < 0 for key in (1, 2, 0x11)]    # left, right (they can be swapped), Ctrl
    handles = {_handle(w): w for w in windows}
    top, owner = _topmost_at(user32, point, _handle(skip) if skip is not None else None), wintypes.DWORD()
    over, client = handles.get(top), None
    if over is not None:
        there = wintypes.POINT(point.x, point.y)
        user32.ScreenToClient(top, ctypes.byref(there))
        zoom = user32.GetDpiForWindow(top) / 96 or 1
        client = (there.x / zoom, there.y / zoom)
    elif top is not None:
        user32.GetWindowThreadProcessId(top, ctypes.byref(owner))
        over = OURS if owner.value == os.getpid() else None     # a Full Screen output, for one
    first = next(iter(handles), None)                           # the main window
    return {"at": (point.x, point.y), "held": down[0] or down[1], "ctrl": down[2], "over": over, "client": client,
            "scale": user32.GetDpiForWindow(first) / 96 or 1 if first else 1,
            "area": [info.work.left, info.work.top, info.work.right, info.work.bottom]}


def _read_mac():
    import AppKit  # noqa: PLC0415  (macOS alone has it)

    # pywebview places a window from the top left of the main screen, y down (Cocoa's y goes up)
    main = AppKit.NSScreen.mainScreen().frame()
    left, top = main.origin.x, main.origin.y + main.size.height

    def box(r):
        x, y = r.origin.x - left, top - (r.origin.y + r.size.height)
        return [x, y, x + r.size.width, y + r.size.height]

    mouse = AppKit.NSEvent.mouseLocation()
    screen = next((s for s in AppKit.NSScreen.screens()
                   if AppKit.NSMouseInRect(mouse, s.frame(), False)), AppKit.NSScreen.mainScreen())
    at = (mouse.x - left, top - mouse.y)
    ours = inside(at, [box(w.frame()) for w in AppKit.NSApp.windows() if w.isVisible()])
    return {"at": at, "held": bool(AppKit.NSEvent.pressedMouseButtons()), "ctrl": False, "over": OURS if ours else None,
            "client": None, "scale": 1, "area": box(screen.visibleFrame())}


def by_title_bar(form):
    """Whether the mouse is on a window's title bar, as a drag of it begins (not on an edge, which
    sizes it)."""
    user32, point = _user32(), wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(point)):
        return False
    at = (point.y & 0xffff) << 16 | point.x & 0xffff
    return user32.SendMessageW(form.Handle.ToInt64(), 0x84, 0, at) == 2       # WM_NCHITTEST, HTCAPTION


class PaneDrag:
    """The drag going on, told to the page of the window under the mouse."""

    def __init__(self, windows, others=lambda: []):
        """windows(): {window id: pywebview window} of the main window and the pane windows open now;
        others(): the app's other pywebview windows, which take no pane."""
        self._windows, self._others = windows, others
        self._marked = None             # the window whose page shows where the drag would go
        self._lock = threading.Lock()   # one look at a time: a drag's last word is the last one said

    def _look(self, skip=None):
        """(read_pointer's answer, the id of the window under the mouse that takes panes or None)."""
        windows = self._windows()
        found = read_pointer([*windows.values(), *self._others()], skip)
        over = found and found["over"]
        return found, next((wid for wid, w in windows.items() if w is over), None)

    def _tell(self, wid, call, *args):
        """Run paneDrag.<call>(...) in a window's page; what it answers, or None."""
        window = self._windows().get(wid)
        if window is None:
            return None
        said = ", ".join(json.dumps(a) for a in args)
        try:
            return window.evaluate_js(f"window.paneDrag ? paneDrag.{call}({said}) : null")
        except Exception as e:          # it closed meanwhile, or hasn't loaded
            print(f"Can't tell {wid} of a pane dragged over it: {e}", flush=True)
            return None

    def _mark(self, wid, what=None, client=None):
        if self._marked not in (None, wid):
            self._tell(self._marked, "over", None, 0, 0)
        self._marked = wid
        if wid is not None:
            self._tell(wid, "over", what, *client)

    # -- a pane, by its bar: the page it is dragged from follows the mouse and asks

    def over(self, wid, pane):
        """A pane of window wid's is being dragged: the window under the mouse (its id, or None), told
        where the pane is over it unless it is wid itself (which knows). pane None: the drag is over."""
        with self._lock:
            if pane is None:
                self._mark(None)
                return None
            found, over = self._look()
            self._mark(over if over != wid else None, {"pane": pane}, found and found["client"])
            return {"window": over}

    def let_go(self, wid, pane, width, height):
        """The pane is let go: {"window": wid} over its own window (its page puts it there), {"bounds":
        [x, y, width, height]} outside every window of the app's, {} otherwise: over another window (told,
        so it is there now) or one that takes none; None where the mouse can't be read."""
        with self._lock:
            found, over = self._look()
            self._mark(None)
            if found is None:
                return None
            if over == wid:
                return {"window": wid}
            if over is not None:
                self._tell(over, "drop", {"pane": pane}, *found["client"])
                return {}
            bounds = new_window({**found, "held": False}, width, height)     # the page saw the button come up
            return {"bounds": bounds} if bounds else {}

    # -- a pane window, by its title bar: the system moves it, and says when a move begins and ends

    def watch(self, wid, window):
        """Follow a pane window's moves from when it shows (it may have already: the app is running)."""
        if sys.platform != "win32":
            return
        once = threading.Lock()

        def shown(*_):
            if not once.acquire(blocking=False):
                return
            form, ended = window.native, threading.Event()

            def begin(sender, args):
                ended.clear()
                if by_title_bar(form):
                    threading.Thread(target=self._follow, args=(wid, window, ended), daemon=True,
                                     name=f"drag {wid}").start()
            form.ResizeBegin += begin               # a move's too (WM_ENTERSIZEMOVE)
            form.ResizeEnd += lambda sender, args: ended.set()
        window.events.shown += shown
        if window.events.shown.is_set():
            shown()

    def _follow(self, wid, window, ended):
        """From a title bar pressed to let go (`ended`): mark where its panes would go, then put them
        there; Ctrl keeps it a window of its own, and Esc (the button still held) puts it back."""
        what, start, moved = {"window": wid}, None, False
        while True:
            last = ended.wait(LOOKS)
            with self._lock:
                try:
                    found, over = self._look(skip=window)
                except Exception as e:              # it closed under the mouse
                    print(f"Can't follow {wid}: {e}", flush=True)
                    found = over = None
                if found is None:
                    self._mark(None)
                    return
                start = start or found["at"]
                moved = moved or max(abs(a - b) for a, b in zip(found["at"], start)) > 4
                if not moved or found["ctrl"] or last:
                    self._mark(None)
                else:
                    self._mark(over, what, found["client"])
                if last:
                    if moved and over is not None and not found["held"] and not found["ctrl"]:
                        self._tell(over, "drop", what, *found["client"])
                    return
