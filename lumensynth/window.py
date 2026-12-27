"""MagicLumenSynth's window: its page (page.html, served by app.py) in a native window titled
"Magic LumenSynth", so it never looks like Magic Moire Studio's on screen or to capture tools.

pywebview shows the page in the system's web view (Edge WebView2 on Windows, WKWebView on
macOS). Closing the window quits the app. Without a web view the page opens in the browser.
webview.start must run on the main thread (macOS); the app's frames run on their own.

Panes can move into other windows (the pane layout, layout.py): the page in the main window asks
WindowApi.sync_windows to open and close them as the layout has them; each shows the page with
?window=<id>. Closing one sends its panes back to the main window. A pane dragged out of every
window gets one where it was let go: the page asks WindowApi.drop_bounds where that is.

--self-test opens the window (and the pane windows its patch's layout has), waits for the page
to start, the host to draw (its frame count, as the page reads it, moving on) and its Viewer
panes, in any window, to receive frames for two seconds and a box it clicks in the node graph
pane to become the last Preview, writes what it read to self-test.json in the settings folder
and exits with check()'s verdict.

Adapted from Magic Moire Studio's app_window.py (copied, not imported).
"""
import faulthandler
import functools
import json
import math
import os
import re
import sys
import threading
import time
import urllib.parse

from . import layout
from . import logfile

TITLE = "Magic LumenSynth"
PATCH_FILE_TYPES = ("Patches (*.json)", "All files (*.*)")
GROUP_FILE_TYPES = ("Groups (*.json)", "All files (*.*)")
PRESETS_FILE_TYPES = ("Presets (*.json)", "All files (*.*)")
KEYS_FILE_TYPES = ("Keys (*.json)", "All files (*.*)")
TOUCHOSC_FILE_TYPES = ("TouchOSC layouts (*.tosc)", "All files (*.*)")
MEDIA_FILE_TYPES = ("Media (*.mov;*.avi;*.mp4;*.mkv;*.webm;*.mxf;*.m4v;*.wav;*.flac;*.mp3;*.aac;*.m4a;*.ogg;"
                    "*.opus;*.aif;*.aiff;*.png;*.jpg;*.jpeg;*.bmp;*.tif;*.tiff;*.webp;*.qoi;*.tga;*.gif;*.exr)",
                    "All files (*.*)")
SHADER_FILE_TYPES = ("Shaders (*.fs;*.json;*.milk;*.milk2)", "All files (*.*)")
PLUGIN_FILE_TYPES = ("FFGL plugins (*.dll;*.bundle)", "All files (*.*)")
NO_WINDOW_ENV = "LUMENSYNTH_NO_WINDOW"
DROP_MIN = (480, 320)                   # the smallest window a pane dragged out gets
DROP_GRAB = (40, 12)                    # where the pointer is in it, from its top left
PATCHED = "_lumensynth_context_menus"


def native_context_menus(edge_chrome=None):
    """Switches WebView2's own right-click menu back on in every window (#718): pywebview turns it
    off unless it runs in debug mode, which left no Cut, Copy or Paste in the page's text fields
    (the Paste Shadertoy shader dialog's). The page (keys.js: nativeMenu) keeps it to text and
    selected text. edge_chrome: pywebview's EdgeChrome (tests pass their own). False where there is
    none (not Windows, no WebView2): there the web view's menu is as pywebview has it."""
    if edge_chrome is None:
        try:
            from webview.platforms.edgechromium import EdgeChrome as edge_chrome
        except Exception:
            return False
    original = edge_chrome.on_webview_ready
    if getattr(original, PATCHED, False):
        return True

    @functools.wraps(original)
    def on_webview_ready(self, sender, args):        # on the window's UI thread, as WebView2 needs
        original(self, sender, args)
        try:
            sender.CoreWebView2.Settings.AreDefaultContextMenusEnabled = True
        except Exception:                            # it failed to start: pywebview has said so
            pass

    setattr(on_webview_ready, PATCHED, True)
    edge_chrome.on_webview_ready = on_webview_ready
    return True


def launch_mode(argv, env):
    """How to show the page: "window", "browser", or "none" (no window: tests, dev)."""
    if "--no-window" in argv or env.get(NO_WINDOW_ENV) == "1":
        return "none"
    if "--browser" in argv:
        return "browser"
    return "window"


def _state(window):
    """"Normal", "Maximized" or "Minimized" on Windows; "" where the system doesn't tell."""
    return str(getattr(getattr(window, "native", None), "WindowState", ""))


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


def read_pointer(windows):
    """The mouse, for a pane let go: {"at": (x, y), "held": a button is down, "area": its screen's
    working area [left, top, right, bottom], "frames": the app's windows' (`windows`: pywebview's),
    "scale": these units to one of pywebview's}, y down. None where it can't be read."""
    if sys.platform == "win32":
        return _read_pointer_windows(windows)
    if sys.platform == "darwin":
        return _read_pointer_mac()
    return None


def _read_pointer_windows(windows):
    import ctypes
    from ctypes import wintypes

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT),
                    ("flags", wintypes.DWORD)]

    user32 = ctypes.WinDLL("user32")        # one of its own: its argument types are set here alone
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MonitorInfo)]
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]

    point, info = wintypes.POINT(), MonitorInfo(size=ctypes.sizeof(MonitorInfo))
    if not user32.GetCursorPos(ctypes.byref(point)):
        return None
    if not user32.GetMonitorInfoW(user32.MonitorFromPoint(point, 2), ctypes.byref(info)):   # 2: the nearest
        return None
    held = any(user32.GetAsyncKeyState(button) & 0x8000 for button in (1, 2))   # either: they can be swapped
    frames, scale = [], None
    for w in windows:
        hwnd = w.native.Handle.ToInt64()
        rect = wintypes.RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            frames.append([rect.left, rect.top, rect.right, rect.bottom])
        scale = scale or user32.GetDpiForWindow(hwnd) / 96      # the first is the main window
    # a window of the app's that pywebview didn't make (a Full Screen output) is under the mouse
    under, owner = user32.GetAncestor(user32.WindowFromPoint(point), 2), wintypes.DWORD()    # 2: GA_ROOT
    if under:
        user32.GetWindowThreadProcessId(under, ctypes.byref(owner))
    if owner.value == os.getpid():
        frames.append([point.x, point.y, point.x + 1, point.y + 1])
    work = info.work
    return {"at": (point.x, point.y), "held": held, "frames": frames, "scale": scale or 1,
            "area": [work.left, work.top, work.right, work.bottom]}


def _read_pointer_mac():
    import AppKit

    # pywebview places a window from the top left of the main screen, y down (Cocoa's y goes up)
    main = AppKit.NSScreen.mainScreen().frame()
    left, top = main.origin.x, main.origin.y + main.size.height

    def box(r):
        x, y = r.origin.x - left, top - (r.origin.y + r.size.height)
        return [x, y, x + r.size.width, y + r.size.height]

    mouse = AppKit.NSEvent.mouseLocation()
    screen = next((s for s in AppKit.NSScreen.screens()
                   if AppKit.NSMouseInRect(mouse, s.frame(), False)), AppKit.NSScreen.mainScreen())
    return {"at": (mouse.x - left, top - mouse.y), "held": bool(AppKit.NSEvent.pressedMouseButtons()),
            "frames": [box(w.frame()) for w in AppKit.NSApp.windows() if w.isVisible()], "scale": 1,
            "area": box(screen.visibleFrame())}


class PageApi:
    """What a page of the web controller's in a window of the app's can ask of it: Fullscreen (F11, Esc)
    and nothing else, so a window that covers the main one has a way out."""

    def __init__(self, toggle, leave):
        self._toggle, self._leave = toggle, leave

    def fullscreen(self):
        self._toggle()

    def leave_fullscreen(self):
        self._leave()


class WindowApi:
    """What the page can ask of its window, as window.pywebview.api.*. pywebview shows the page
    every public attribute, so the windows themselves stay private."""

    def __init__(self, url, closed=None, stopped=None, patches=None, log_folder=None):
        """closed(window id): a pane window the performer closed (not one the layout closed, nor
        one closing because the app stops: stopped is set). patches: what opens and saves patch
        files (the App: open_patch_file(path), save_patch_file(path)). log_folder: the folder
        Help > Show the log folder opens (logfile.folder)."""
        self._url = url
        self._log_folder = log_folder
        self._patches = patches
        self._window = None
        self._full = None
        self._projected = None          # the full preview, where it was opened fullscreen
        self._pages = {}                # "layout editor", "controller" -> (its window, the page it shows)
        self._minimised = set()         # which of those are minimised
        self._panes = {}                # pane window id -> its pywebview window
        self._closing = set()           # pane windows sync_windows is closing
        self._whole = {}                # each window that is fullscreen by fullscreen() -> whether it was maximised before
        self._closed, self._stopped = closed, stopped
        self._lock = threading.Lock()

    def sync_windows(self, windows):
        """The pane layout's windows other than the main one ([{"id", "bounds"?}]): open those
        not open yet (where they were on screen), close those the layout no longer has. Each
        shows the page with ?window=<id>: that window's panes (and &app=1: its frame's bounds
        come from window_bounds)."""
        import webview
        want = {str(w["id"]): w for w in windows or [] if isinstance(w, dict) and w.get("id")}
        with self._lock:
            gone = [(wid, w) for wid, w in self._panes.items() if wid not in want]
            for wid, w in gone:
                del self._panes[wid]
                self._whole.pop(w, None)
                self._closing.add(wid)
            new = [w for wid, w in want.items() if wid not in self._panes]
            for w in new:
                wid = str(w["id"])
                x, y, width, height = w.get("bounds") or (None, None, 960, 640)
                self._panes[wid] = webview.create_window(
                    f"{TITLE} - {wid.replace('window', 'window ')}", f"{self._url}/?window={wid}&app=1",
                    x=x, y=y, width=width, height=height, min_size=(240, 160), background_color="#0b0c0e",
                    js_api=self, fullscreen=bool(self._whole))
                if self._whole:
                    self._whole[self._panes[wid]] = False
                self._panes[wid].events.closed += functools.partial(self._pane_closed, wid)
        for _, w in gone:
            w.destroy()

    def _pane_closed(self, wid):
        with self._lock:
            by_layout = wid in self._closing
            self._closing.discard(wid)
            self._whole.pop(self._panes.pop(wid, None), None)
        if not by_layout and self._closed is not None and not (self._stopped and self._stopped.is_set()):
            self._closed(wid)

    def _pane_windows(self):
        """{window id: pywebview window} of the pane windows open now."""
        with self._lock:
            return dict(self._panes)

    def _window_of(self, wid):
        if wid in (None, "main"):
            return self._window
        with self._lock:
            return self._panes.get(str(wid))

    def fullscreen(self, wid=None):
        """Fullscreen, or back, for every window of the app's, from the main one or a pane window (its id)."""
        self._fullscreen(self._window_of(wid))

    def leave_fullscreen(self, wid=None):
        """Back from Fullscreen, where the windows are (Esc)."""
        self._leave(self._window_of(wid))

    def _leave(self, asked):
        with self._lock:
            asked = asked if asked in self._whole else next(iter(self._whole), None)
        self._fullscreen(asked)

    def _fullscreen(self, asked):
        """Every window goes as `asked` does, that one last, as each comes to the front as it goes. A
        minimised one stays so, and a full preview opened fullscreen (a projector's) as it is."""
        if asked is None:
            return
        with self._lock:
            leaving = asked in self._whole
            every = [self._window, *self._panes.values(), *(w for w, _ in self._pages.values()), self._full]
            turn = [w for w in every if w is not None and w is not asked] + [asked]
            if leaving:
                turn = [w for w in turn if w in self._whole]
                was = {w: self._whole.pop(w) for w in turn}
            else:
                turn = [w for w in turn if w not in self._whole and w is not self._projected and (w is asked or _state(w) != "Minimized")]
                was = {}
                self._whole.update((w, _state(w) == "Maximized") for w in turn)
        for w in turn:
            w.toggle_fullscreen()
            if was.get(w):                          # it comes back as an ordinary window of that size
                w.maximize()

    def focus_window(self, wid):
        """Bring a pane window to the front."""
        w = self._window_of(wid)
        if w is not None:
            w.restore()
            w.show()

    def window_bounds(self, wid):
        """[x, y, width, height] of a pane window's frame, as sync_windows opens one (the page's
        own screenX and outerWidth are its inside's, so a window reopened from them creeps), or
        None."""
        w = self._pane_windows().get(str(wid))
        return None if w is None else [w.x, w.y, w.width, w.height]

    def drop_bounds(self, width, height):
        """Where a pane (or tab) width x height, whose drag ended with no pane taking it, gets a
        window of its own: [x, y, width, height] as sync_windows opens one, when it was let go
        outside every window of the app's. None over one of them, while a button is still held
        (Esc cancelled the drag), or where the mouse can't be read."""
        try:
            size = float(width), float(height)
            if not all(map(math.isfinite, size)):
                return None
            with self._lock:
                every = [self._window, *self._panes.values(), *(w for w, _ in self._pages.values()), self._full]
            found = read_pointer([w for w in every if w is not None])
            if found is None or found["held"] or inside(found["at"], found["frames"]):
                return None
            scale = found["scale"]
            return drop_frame([v / scale for v in found["at"]], size, [v / scale for v in found["area"]])
        except Exception as e:                      # never into the page: the pane stays where it is
            print(f"Can't tell where the pane was dropped: {e}", flush=True)
            return None

    def screens(self):
        """[[width, height]] of the screens, in pywebview's order (the menu's "screen n")."""
        return screens()

    def full_preview(self, output=None, mode="window", screen=None):
        """Show an Output's full-resolution preview (what it sends: /full?output=<id>) in its own
        window, or fullscreen (on screen `screen`, an index into screens(): a projector), replacing
        the one open."""
        import webview
        self.full_preview_close()
        url = self._url + "/full" + (f"?output={urllib.parse.quote(str(output))}" if output else "")
        where = {}
        if mode == "fullscreen":
            where["fullscreen"] = True
            try:
                where["screen"] = webview.screens[int(screen)] if screen is not None else None
            except (IndexError, TypeError, ValueError):
                pass
        full = self._full = webview.create_window(f"{TITLE} - full preview", url,
                                                  background_color="#000000", **where)
        self._projected = full if where else None

        def closed():
            self._whole.pop(full, None)
            if self._full is full:
                self._full = None
        full.events.closed += closed

    def layout_editor(self, url):
        """Show the layout editor (`url`: App.layout_editor's, on this computer) in a window of its
        own, or bring the one open to the front."""
        w = self._controller_page("layout editor", url, width=1320, height=900, maximized=True, min_size=(1060, 600))    # its bar fits
        if w is not None:
            w.maximize()
            w.show()

    def controller(self, url):
        """Show the Controller window (`url`: App.controller_window's, on this computer), which only
        plays, or bring the one open to the front."""
        w = self._controller_page("controller", url, width=1040, height=820, min_size=(480, 380))    # about the layout's 1024 x 768
        if w is not None:
            if "controller" in self._minimised:     # only then: restore() would shrink a maximised one
                w.restore()
            w.show()

    def _page(self, name):
        with self._lock:
            return self._pages.get(name, (None, None))[0]

    def _controller_page(self, name, url, **size):
        """Open `url`, a page of the web controller's on this computer, in the window `name`. The
        window, showing `url`, when it was open already; None when it was opened now, or `url` is
        another computer's."""
        import webview
        if urllib.parse.urlsplit(str(url)).hostname != "127.0.0.1":
            return None
        with self._lock:
            open_now, was = self._pages.get(name, (None, None))
            if open_now is None:
                made = webview.create_window(f"{TITLE} - {name}", str(url), background_color="#101010", fullscreen=bool(self._whole),
                                             js_api=PageApi(lambda: self._fullscreen(self._page(name)), lambda: self._leave(self._page(name))), **size)
                if self._whole:
                    self._whole[made] = bool(size.get("maximized"))
            else:
                made = open_now
            self._pages[name] = made, url
        if open_now is not None:
            if url != was:                          # a new pairing code since: the page there is refused
                open_now.load_url(str(url))
            return open_now

        def closed():
            with self._lock:
                self._pages.pop(name, None)
                self._whole.pop(made, None)
                self._minimised.discard(name)
        made.events.closed += closed
        made.events.minimized += lambda: self._minimised.add(name)
        made.events.maximized += lambda: self._minimised.discard(name)
        made.events.restored += lambda: self._minimised.discard(name)
        return None

    def full_preview_close(self):
        full, self._full = self._full, None
        if full is not None:
            full.destroy()

    def open_patch_file(self):
        """Choose a patch file in the system's dialog and open it; {"ok"...} (None: cancelled)."""
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=PATCH_FILE_TYPES)
        if not chosen:
            return None
        return self._patches.open_patch_file(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)

    def show_log_folder(self):
        """Help > Show the log folder: open it in the system's file manager."""
        if self._log_folder:
            logfile.reveal(self._log_folder)

    def pick_media(self, folder=False):
        """Choose a Media's file (folder: a folder of images, an image sequence) in the system's
        dialog: its path, or None (cancelled). The page sets the instance's `file` to it."""
        import webview
        if folder:
            chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=MEDIA_FILE_TYPES)
        if not chosen:
            return None
        return chosen if isinstance(chosen, str) else chosen[0]

    def pick_shader(self):
        """Choose a shader file (ISF, Shadertoy, MilkDrop) in the system's dialog for File > Add
        shader: its path, or None (cancelled). The host brings the files it links to with it."""
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=SHADER_FILE_TYPES)
        if not chosen:
            return None
        return chosen if isinstance(chosen, str) else chosen[0]

    def pick_plugin(self):
        """Choose an FFGL plugin file in the system's dialog for File > FFGL plugins: its path,
        or None (cancelled). The page puts it in the dialog's path field (scoobiekw/MagicLumenSynth#263)."""
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=PLUGIN_FILE_TYPES)
        if not chosen:
            return None
        return chosen if isinstance(chosen, str) else chosen[0]

    def pick_folder(self):
        """Choose a folder in the system's dialog, for a dialog's field that takes one (File >
        FFGL plugins' and File > Scan and Import's folders to add): its path, or None (cancelled)."""
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not chosen:
            return None
        return chosen if isinstance(chosen, str) else chosen[0]

    def save_patch_file(self, name=None):
        """Choose where to save the running patch in the system's dialog; {"ok"...} (None: cancelled)."""
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=(name or "patch") + ".json",
                                                 file_types=PATCH_FILE_TYPES)
        if not chosen:
            return None
        return self._patches.save_patch_file(chosen if isinstance(chosen, str) else chosen[0])

    def open_group_file(self):
        """Choose a Group file (Import Group) in the system's dialog: {"ok", "text"} or {"ok":
        False, "error"} (None: cancelled). The page imports the text (POST /api/groups)."""
        return self._open_text(GROUP_FILE_TYPES)

    def save_group_file(self, filename, text):
        """Choose where to save a Group file (Export Group) in the system's dialog and write
        `text` there: {"ok", "path"} or {"ok": False, "error"} (None: cancelled)."""
        return self._save_text(filename, text, GROUP_FILE_TYPES, "the Group")

    def open_presets_file(self):
        """Choose a presets file (File > Import presets…) in the system's dialog: as
        open_group_file. The page imports the text (POST /api/presets)."""
        return self._open_text(PRESETS_FILE_TYPES)

    def save_presets_file(self, filename, text):
        """Choose where to save a presets file (File > Export presets…) and write `text` there:
        as save_group_file."""
        return self._save_text(filename, text, PRESETS_FILE_TYPES, "the Presets")

    def open_keys_file(self):
        """Choose a keys file (File > Settings > Keys > Import…, #457): as open_group_file. The
        page imports the text (POST /api/keys)."""
        return self._open_text(KEYS_FILE_TYPES)

    def save_keys_file(self, filename, text):
        """Choose where to save a keys file (Export… on the Keys page) and write `text` there: as
        save_group_file."""
        return self._save_text(filename, text, KEYS_FILE_TYPES, "the keys")

    def _open_text(self, file_types):
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=file_types)
        if not chosen:
            return None
        path = chosen if isinstance(chosen, str) else chosen[0]
        try:
            with open(path, encoding="utf-8") as f:
                return {"ok": True, "text": f.read()}
        except (OSError, UnicodeDecodeError) as e:
            return {"ok": False, "error": f"can't read {os.path.basename(path)}: {e}"}

    def _save_text(self, filename, text, file_types, what):
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename=filename,
                                                 file_types=file_types)
        if not chosen:
            return None
        path = chosen if isinstance(chosen, str) else chosen[0]
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            return {"ok": False, "error": f"can't save {what}: {e}"}
        return {"ok": True, "path": path}

    def save_touchosc_patch_layout(self, name=None):
        """Choose where to save a TouchOSC layout of the running patch (App.save_touchosc_file):
        {"ok", "path", "laid_out", "left_out"} (None: cancelled)."""
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE,
                                                 save_filename=f"{name or 'MagicLumenSynth'}.tosc",
                                                 file_types=TOUCHOSC_FILE_TYPES)
        if not chosen:
            return None
        return self._patches.save_touchosc_file(chosen if isinstance(chosen, str) else chosen[0])

    def save_touchosc_layout(self):
        """Choose where to save the TouchOSC layout in the system's dialog and copy it there:
        {"ok", "path"} (None: cancelled). The window has no downloads folder to send it to."""
        import shutil

        import webview

        from .app import TOUCHOSC_LAYOUT
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE,
                                                 save_filename=os.path.basename(TOUCHOSC_LAYOUT),
                                                 file_types=TOUCHOSC_FILE_TYPES)
        if not chosen:
            return None
        return copy_file(TOUCHOSC_LAYOUT, chosen if isinstance(chosen, str) else chosen[0], shutil.copyfile)


def copy_file(source, path, copy):
    """copy(source, path): {"ok": True, "path"}, or {"ok": False, "error"}."""
    try:
        copy(source, path)
    except OSError as e:
        return {"ok": False, "error": f"can't save the TouchOSC layout: {e}"}
    return {"ok": True, "path": path}


def screens():
    """[[width, height]] of the screens pywebview knows ([] without it)."""
    try:
        import webview
        return [[int(s.width), int(s.height)] for s in webview.screens]
    except Exception:
        return []


# --self-test: the page as it is once it has started, read from inside each window.
PROBE = """(() => {
  const ready = typeof CFG !== "undefined" && !!CFG && !!window.layoutShown;
  const panes = typeof window.paneReport === "function" ? window.paneReport() : {};
  return { ready, title: document.title,
           instances: document.querySelectorAll(".instance").length,
           viewers: typeof window.viewerReport === "function" ? window.viewerReport() : [],
           host_frame: ready && typeof STATE !== "undefined" && STATE ? STATE.frame : null,
           outputs: ready && typeof STATE !== "undefined" && STATE
             ? Object.fromEntries((STATE.instances || []).filter(i => i.output).map(i => [i.id, i.output])) : null,
           patch_viewers: ready && typeof STATE !== "undefined" && STATE ? (STATE.viewers || []).map(v => v.id) : null,
           window: panes.window || null, panes: panes.panes || [], layout_windows: panes.layout_windows || [],
           graph: typeof window.graphReport === "function" ? window.graphReport() : null,
           menu: typeof window.menuReport === "function" ? window.menuReport() : [],
           host_error: ready ? CFG.host_error : null };
})()"""
# --self-test clicks a box in the node graph pane once (#77): it becomes the last Preview
GRAPH_EXERCISE = "typeof window.graphExercise === 'function' ? window.graphExercise() : null"
PAGE_WAIT = 120             # seconds the self-test waits for the page to start (--self-test-wait)
FRAMES_WAIT = 30            # seconds the self-test waits for the host's frames once the page is up
                            # (and the pane windows: a software renderer opens them slowly)
VIEWER_TOLERANCE = 0.5      # a Viewer pane's frames a second may be this much off its refresh cap
TIMED_FPS = 10              # below this host frame rate (a software renderer) Viewers aren't timed
MAIN_MENU = ["File", "Edit", "View", "Window", "Help"]     # the main window's menu bar (menu.py)
SOFTWARE_RENDERER = re.compile(r"software|llvmpipe|softpipe|swiftshader", re.I)
EVAL_WAIT = 10              # seconds the self-test waits for a window to answer a script: pywebview's
                            # evaluate_js waits for ever on macOS (WKWebView) if the page never answers


def viewer_ok(viewer, host_fps=None, renderer=None):
    """Whether a Viewer pane (PROBE's viewers) received frames at its refresh cap, or at the
    host's own frame rate (host_fps, the self-test's measure) where that is lower: a Viewer can't
    get more frames than the host draws. Measured over at least a second, within VIEWER_TOLERANCE.
    A host drawing under TIMED_FPS is too slow to time a Viewer by, and so is any software
    renderer (`renderer`, the GL renderer's name): its readbacks are CPU copies whose pace says
    nothing about the app's (a GPU-less CI Mac drew 33-50 fps with Viewers at 9-13). There a
    Viewer only has to be getting frames."""
    cap, fps = viewer.get("cap") or 0, viewer.get("fps") or 0
    untimed = (host_fps is not None and host_fps < TIMED_FPS) or bool(SOFTWARE_RENDERER.search(renderer or ""))
    if untimed:                                         # frames coming is enough
        return viewer.get("seconds", 0) >= 1 and fps > 0
    if host_fps:
        cap = min(cap, host_fps)
    return viewer.get("seconds", 0) >= 1 and (1 - VIEWER_TOLERANCE) * cap <= fps <= (1 + VIEWER_TOLERANCE) * cap + 1


def graph_ok(graph):
    """Whether the node graph pane (PROBE's graph; None where the page has none to report) shows
    a box per instance and every wire, in its kind's colour, the feedback ones dashed, and the box
    the self-test clicked became the last Preview."""
    if graph is None:
        return True
    return (graph.get("boxes") == graph.get("instances") and graph.get("wires") == graph.get("expected_wires")
            and graph.get("dashed") == graph.get("expected_dashed") and bool(graph.get("coloured"))
            and (graph.get("clicked") is None or graph.get("last_preview") == graph.get("clicked")))


def viewers_covered(report):
    """Whether every Viewer the patch has ("patch_viewers", from the page's state) has a pane
    reporting in some window; False when the page didn't say which Viewers the patch has."""
    want = report.get("patch_viewers")
    if not isinstance(want, list):
        return False
    return set(want) <= {v.get("id") for v in report.get("viewers") or []}


def too_slow_to_start(report):
    """Whether the page didn't start because the host draws on the CPU (a software renderer,
    "renderer") at under TIMED_FPS ("host_fps_by_then", while the self-test waited): each draw
    holds Python's lock, so the window's callbacks and the page's requests wait (GitHub's Intel Mac
    runner: a native sample shows the main thread waiting for the lock all along). That machine
    can't draw well enough to test the window, rather than the window being broken."""
    fps = report.get("host_fps_by_then")
    return (not report.get("ready") and fps is not None and fps < TIMED_FPS
            and bool(SOFTWARE_RENDERER.search(report.get("renderer") or "")))


def check(report):
    """The self-test's verdict: 0 the window works, the host draws ("host_frames": frames it
    drew while the self-test watched), every pane window the layout has opened, every Viewer the
    patch has has a pane, in any window, receiving frames at its refresh cap (none only for a
    patch the page says has no Viewers), the node graph pane shows the patch (graph_ok) and the
    main window's menu bar is MAIN_MENU; 2 the page works but the host draws nothing (it can't:
    no GPU), or the page never started as the host draws too slowly, in software (too_slow_to_start);
    1 it doesn't work."""
    if too_slow_to_start(report):
        return 2
    if not report.get("ready") or report.get("title") != TITLE or report.get("menu") != MAIN_MENU:
        return 1
    if not (report.get("instances") and (report.get("host_frames") or 0) > 0):
        return 2
    if report.get("missing_windows"):
        return 1
    if not graph_ok(report.get("graph")) or not viewers_covered(report):
        return 1
    return 0 if all(viewer_ok(v, report.get("host_fps"), report.get("renderer"))
                    for v in report.get("viewers") or []) else 1


def _evaluate(window, js, wait=EVAL_WAIT):
    """window.evaluate_js(js), or {"error": ...} if it raises (not loaded yet) or doesn't answer in
    wait seconds (it's left running on its daemon thread)."""
    answer = {"error": f"the window didn't answer a script in {wait} s"}

    def ask():
        nonlocal answer
        try:
            answer = window.evaluate_js(js)
        except Exception as e:                   # not loaded yet
            answer = {"error": str(e)}

    t = threading.Thread(target=ask, daemon=True)
    t.start()
    t.join(wait)
    return answer


def _probe(window):
    r = _evaluate(window, PROBE)
    return r if isinstance(r, dict) else {"error": repr(r)}


def merge(main, others):
    """One report from the main window's PROBE and the pane windows' ({window id: PROBE}): the
    main window's, with every window's Viewer panes (each with its "window"), the pane windows'
    panes ("windows": {id: [panes]}) and the layout's pane windows that haven't started
    ("missing_windows")."""
    out = dict(main)
    out["viewers"] = [dict(v, window="main") for v in main.get("viewers") or []]
    out["windows"] = {"main": main.get("panes") or []}
    for wid, r in others.items():
        if r.get("ready"):
            out["viewers"] += [dict(v, window=wid) for v in r.get("viewers") or []]
            out["windows"][wid] = r.get("panes") or []
    out["missing_windows"] = [w for w in main.get("layout_windows") or [] if w not in out["windows"]]
    return out


def self_test(window, report, timeout=60, pane_windows=dict, drawn=None):
    """Waits for the page to start in the window (and in the pane windows its layout opens:
    pane_windows() gives them), the host to draw and its Viewer panes to get frames, reads PROBE into
    report (merge), closes the window. Once the page is up it clicks a box in the node graph pane
    (GRAPH_EXERCISE), and waits for the host to make it the last Preview. If the page never
    starts, the host's frame rate while it waited (from drawn(), the frames the host has drawn)
    goes in the report as "host_fps_by_then"."""
    t0 = time.monotonic()
    end = t0 + timeout
    started, clicked, first = None, False, None
    drawn_before = drawn() if drawn is not None else None
    print("Self-test: waiting for the page", flush=True)
    while time.monotonic() < end:
        r = _probe(window)
        others = {wid: _probe(w) for wid, w in pane_windows().items()} if r.get("ready") else {}
        r = merge(r, others)
        if isinstance(r.get("host_frame"), int):        # the host's own frame rate (viewer_ok)
            first = first or (time.monotonic(), r["host_frame"])
            seconds = time.monotonic() - first[0]
            r["host_frames"] = r["host_frame"] - first[1]
            if seconds >= 1:
                r["host_fps"] = r["host_frames"] / seconds
        report.clear()
        report.update(r)
        if r.get("ready"):
            if not started:
                started = time.monotonic()
                print(f"Self-test: the page started after {started - t0:.1f} s", flush=True)
            if not clicked and r.get("graph") is not None:
                clicked = True
                _evaluate(window, GRAPH_EXERCISE)
            measured = all(v.get("seconds", 0) >= 2 for v in r["viewers"]) and not r["missing_windows"]
            measured = measured and viewers_covered(r) and r.get("menu") == MAIN_MENU
            measured = measured and (clicked or r.get("graph") is None) and graph_ok(r.get("graph"))
            if (r.get("host_frames", 0) >= 3 and measured) or time.monotonic() - started > FRAMES_WAIT:
                break
        time.sleep(0.5)
    else:
        report["error"] = report.get("error") or "the page didn't start in time"
        if drawn is not None:
            report["host_fps_by_then"] = round((drawn() - drawn_before) / (time.monotonic() - t0), 2)
        try:                                     # say where the app is stuck (stderr, if it has one)
            faulthandler.dump_traceback(all_threads=True)
        except (RuntimeError, ValueError, AttributeError):
            pass
    print(f"Self-test: done after {time.monotonic() - t0:.1f} s, closing the window", flush=True)
    window.destroy()

def run(url, stopped, stop, storage, report=None, closed=None, patches=None, page_wait=None, drawn=None):
    """Shows url in a window until it's closed (then calls stop()) or stopped is set, with the
    pane windows its layout has (WindowApi.sync_windows; closed(window id) when the performer
    closes one). With a report dict (--self-test) it reads the started page into report and
    closes (self_test), waiting up to page_wait seconds (PAGE_WAIT) for the page to start (drawn:
    the frames the host has drawn, for the report if it doesn't). patches opens and saves patch files from the File menu's dialogs
    (WindowApi). Returns False if no window could be made; the caller then opens the browser."""
    try:
        import webview
    except Exception as e:                       # not installed / no web view backend
        print(f"App window unavailable ({e}); opening the browser instead.", flush=True)
        return False
    native_context_menus()
    api = WindowApi(url, closed, stopped, patches, log_folder=logfile.folder(storage))
    window = webview.create_window(TITLE, url, width=layout.WINDOW_WIDTH, height=900, min_size=(720, 480),
                                   background_color="#0b0c0e", js_api=api)
    api._window = window

    def close_when_stopped():
        stopped.wait()
        for w in list(webview.windows):
            try:
                w.destroy()
            except Exception:
                pass

    threading.Thread(target=close_when_stopped, daemon=True).start()
    if report is not None:
        threading.Thread(target=self_test, args=(window, report, page_wait or PAGE_WAIT, api._pane_windows, drawn), daemon=True).start()
    window.events.closed += stop
    try:
        # private_mode off + a storage folder: the page's localStorage survives restarts.
        webview.start(private_mode=False, storage_path=os.path.join(storage, "webview"))
    except Exception as e:                       # e.g. no WebView2 runtime
        print(f"App window failed ({e}); opening the browser instead.", flush=True)
        return False
    return True


def write_report(report, path):
    """Saves a self-test's report (with its verdict) where CI and the release script read it."""
    report["result"] = check(report)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1)
    print("Self-test:", json.dumps(report), flush=True)
    return report["result"]
