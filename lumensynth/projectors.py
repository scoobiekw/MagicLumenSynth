"""A Mapping's projector window (#64, #67): its output, full screen on a screen of its own, with
no title bar, edges or cursor, at the screen's refresh with vsync.

Nothing here is Mapping-specific: a window shows any Output's full-resolution encoded frame
(services.SendService.show_projector, with the screen from its projector_screen), so another
Output (a Combine tiling Mappings for a splitter such as a Datapath FX4, #197; its screen in its
`combine` field) reuses it, a 3840 x 2160 "screen" matched by the same rules. The Mapping keeps
its screen in mapping.screen.

A Mapping keeps the screen it shows on in its `mapping.screen` (mapping.py):
{"name", "x", "y", "width", "height", "window": true}. The window finds that screen again
(match) by its position and size, else by its name and size, else by its size, else by its name,
never taking by a fallback a screen another Mapping's window is on (#350); with none of those
connected it opens as an ordinary window instead, so a changed rig never blocks a show. Found by
size alone, its status says its screen isn't connected. With
"window": false (or no screen) nothing opens. The View menu sets it ("Output on a screen"), and
Esc on the window closes it, and only it, as the menu's Close does; Ctrl+Shift+D on it calls
on_toggle, as on a Full Screen window (the host switches every projector off, and back on), and
Ctrl+Shift+B on_blackout (the host's master Blackout, blackout.py).

The windows are drawn on the frame thread, after the frame's sends (Sends.end_frame): each
window's GL context shares objects with the host's, so it draws the Mapping's frame as it was
sent (MappingService.texture: RGBA8, sRGB, straight alpha, at the Mapping's own size), with no
copy through the CPU. Every window draws first (end_frame), then every window swaps (present):
heads that aren't locked to each other still drift by up to a frame (no fixed delay can stop
that), and swapping them together keeps any one window from landing a frame behind the rest.
Each window measures the rate it presents at (status "rate").

A swap waits for its screen's refresh, so the swaps are no part of the frame's work (#506): the
frame thread presents after it has let Host.lock go and the frame meter has the frame's time
(live.run_live), so neither the page nor a control message waits for a screen, and the wait
isn't counted as render time. One swap waits per screen (swap interval 1): each window that is
full screen on a screen of its own waits for it, so it never tears, and of the ordinary windows
(the desktop composes those: they can't tear) one waits, and only when no full-screen window
does, since a second wait for the same screen is a wait for nothing. Screens at different rates
would need a thread per window: here the frame thread waits for each in turn.

Identify puts each screen's number on it for IDENTIFY_SECONDS, as the View menu numbers them.

Windows only for now (the GL contexts share through WGL), and only where the app asks for them
(Projectors.enabled): headless (tests, CI, --headless) opens nothing, and says why.
"""
import ctypes
import logging
import sys
import threading
import time
from collections import namedtuple

import moderngl

from .screens import GLFW_LOCK
from .screens import _app_windows
from .screens import _toggle_key
from .screens import named
from .screens import placement
from .screens import video_mode

log = logging.getLogger(__name__)

LIST_EVERY = 1.0            # s between looks at the screens (plugged in, unplugged, moved)
IDENTIFY_SECONDS = 3.0      # how long Identify shows the numbers
RATE_SMOOTHING = 0.1        # how fast the measured rate follows a change (per frame)
WINDOWED = (1280, 720)      # the most an ordinary window (no screen found) opens at

Monitor = namedtuple("Monitor", "name x y width height")


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


WAYS = ("exact", "name and size", "size", "name")   # how a stored screen is found again, best first


def _found(monitors, screen, how, skip):
    """The first of `monitors` that `screen` (a stored screen, a dict) names in the way `how`
    (WAYS); the fallbacks (all but "exact") pass over the monitors named in `skip`."""
    at = tuple(screen.get(k) for k in ("x", "y", "width", "height"))
    size, name = at[2:], screen.get("name")
    name = name if isinstance(name, str) and name else None
    sized = all(_number(v) for v in size)
    if how == "exact":
        fits = all(_number(v) for v in at) and (lambda m: (m.x, m.y, m.width, m.height) == at)
    elif how == "name and size":
        fits = sized and name is not None and (lambda m: m.name == name and (m.width, m.height) == size)
    elif how == "size":
        fits = sized and (lambda m: (m.width, m.height) == size)
    else:
        fits = name is not None and (lambda m: m.name == name)
    if not fits:
        return None
    return next((m for m in monitors if (how == "exact" or m.name not in skip) and fits(m)), None)


def place(monitors, screens, avoid=()):
    """Where each stored screen of `screens` ({owner: screen}) finds its monitor among
    `monitors` (each with name, x, y, width, height): {owner: (monitor, how)}, (None, None) for
    an ordinary window. Each is found at its position with its size ("exact"), else by its name
    and size ("name and size": Windows moved it), else by its size alone ("size": another screen
    stands in for it), else by its name ("name": its size changed). Each way is tried for every
    owner before the next, and the fallbacks (all but "exact") pass over the monitors named in
    `avoid` (the app's own window is on them) and those another owner already found (#350: with
    identical projectors, a missing one's window mustn't cover another's). Never raises."""
    out = {o: (None, None) for o in screens}
    for how in WAYS:
        for owner, screen in screens.items():
            if out[owner][0] is not None or not isinstance(screen, dict):
                continue
            held = {m.name for o, (m, _) in out.items() if m is not None and o != owner}
            found = _found(monitors, screen, how, set(avoid) | held)
            if found is not None:
                out[owner] = (found, how)
    return out


def match(monitors, screen, avoid=()):
    """The monitor of `monitors` that a stored screen alone finds (place()), or None (an
    ordinary window)."""
    return place(monitors, {None: screen}, avoid)[None][0]


def wanted(screen):
    """Whether a stored screen asks for the window to be open."""
    return isinstance(screen, dict) and screen.get("window") is True


def described(screen):
    """A stored screen in words, for a status."""
    name = screen.get("name") if isinstance(screen, dict) else None
    if isinstance(name, str) and name:
        return name
    w, h = (screen.get(k) for k in ("width", "height")) if isinstance(screen, dict) else (None, None)
    return f"the {w} × {h} screen" if _number(w) and _number(h) else "its screen"


def scaled(size, monitor):
    """`monitor`'s (width, height) when a frame of `size` shows on it at another size (#346: it
    is resampled to fit, with black bars where the shapes differ), else None: it fits, or it
    shows in an ordinary window (no monitor), which opens at the frame's own size."""
    screen = (monitor.width, monitor.height) if monitor is not None else None
    return screen if screen is not None and tuple(size) != screen else None


class Projectors:
    """The host's projector windows, kept across patches, all on the frame thread (but the
    listing of the screens and the app's own windows, _Lister's, made on a thread of its own with
    GLFW, `background`, so it never stalls a frame; it is asked for every LIST_EVERY). Each frame
    the Mappings say what they show (show), then end_frame() opens, moves, draws and closes the
    windows, and present(), once Host.lock is free, swaps the ones it drew. status (written in
    end_frame only, so under Host.lock): per Mapping, {screen, number, showing, warning, error, rate,
    fit}; number: the screen's as Identify and the View menu number it, None for an ordinary window;
    fit: the screen's (width, height) when the frame isn't that size (it's scaled to fit it).
    backend: GLFW on this thread (_Glfw, made when first needed); tests give a stand-in.
    enabled: the app has screens to put windows on (not headless). on_closed(owner): a window's
    Esc (or its close box) closed it; the host forgets the screen."""

    def __init__(self, platform=None, backend=None, enabled=False, clock=time.monotonic, background=None):
        self.platform = platform or sys.platform
        self.backend = backend
        self.background = background    # list the screens on a thread of their own (_Lister); None: with GLFW's own backend
        self._lister = None
        self._app_windows = {}          # handle -> the monitor's name, of every window of the app's own (_Lister)
        self._open = set()              # the handles of the windows open here (projectors, Identify's numbers)
        self._gone = {}                 # handle -> _Lister.asked when its window was seen closed: a listing may still have it
        self.enabled = enabled
        self.clock = clock
        self.on_closed = lambda owner: None
        self.on_toggle = lambda: None   # Ctrl+Shift+D on a projector window
        self.on_blackout = lambda: None     # Ctrl+Shift+B on one
        self.status = {}
        self.monitors = []
        self.app_screens = set()        # the names of the monitors the app's own windows are on
        self._shown = {}                # owner -> (screen, texture), this frame
        self._windows = {}              # owner -> _Shown
        self._closed = set()            # Esc'd, until their Mapping stops asking
        self._failed = {}               # owner -> (monitor, when to try again): a window that wouldn't open
        self._numbers, self._numbers_until = [], None
        self._drawn = []                # the windows (and Identify's numbers) end_frame drew: present() swaps them
        self._identify = False
        self._listed = None
        self._error = None

    def why_not(self):
        """Why there are no projector windows here, or None."""
        if self.backend is None and self.platform != "win32":
            return "Outputs open on a screen only on Windows for now"
        if not self.enabled:
            return "No output opens on a screen: MagicLumenSynth is running headless"
        return self._error

    def show(self, owner, screen, texture):
        """This frame, the Mapping `owner` keeps `screen` (its mapping.screen, or None) and sent
        `texture` (moderngl, RGBA8 sRGB straight alpha)."""
        self._shown[owner] = (screen, texture)

    def identify(self):
        """Show each screen's number on it, for IDENTIFY_SECONDS (from the next frame; any thread)."""
        self._identify = True

    def screen_list(self):
        """The screens, numbered as Identify numbers them: [{n, name, x, y, width, height}]."""
        return [{"n": n, **m._asdict()} for n, m in enumerate(self.monitors, 1)]

    def statuses(self):
        return {k: dict(v) for k, v in self.status.items()}

    def _set(self, owner, screen=None, showing=False, warning=None, error=None, rate=None, fit=None, number=None):
        self.status[owner] = {"screen": screen, "number": number, "showing": showing, "warning": warning,
                              "error": error, "rate": rate, "fit": fit}

    def _start(self):
        if self.backend is None:
            self.backend = _Glfw()
            if self.background is None:
                self.background = True
        if self._lister is None:
            self._lister = _Lister(self.backend, bool(self.background))
        return self.backend

    def end_frame(self, owners):
        """After the frame's sends: open, move and close windows as the Mappings asked since the
        last end_frame, and draw every window (present() swaps them); forget Mappings not in
        `owners` (the running patch's)."""
        shown, self._shown = self._shown, {}
        self._drawn = []
        asking = {o: s for o, (s, _) in shown.items() if wanted(s) and o in owners}
        self.status = {k: v for k, v in self.status.items() if k in asking and k in self._failed}
        self._closed &= set(asking)
        why = self.why_not()
        if why is not None:
            for owner, screen in asking.items():
                self._set(owner, None, error=why)
            self._close_all()
            return
        try:
            backend = self._start()
            now = self.clock()
            backend.poll()
            if self._listed is None:            # the first: here, so the first frame knows the screens
                self._lister.list_now()
                self._listed = now
            elif now - self._listed >= LIST_EVERY:
                self._lister.request()          # ready by a later frame (inline: now)
                self._listed = now
            listed = self._lister.take()
            if listed is not None:
                listed_at, monitors, self._app_windows = listed
                self.monitors = [Monitor(*m) for m in monitors]
                self._gone = {h: n for h, n in self._gone.items() if n >= listed_at}
        except Exception as e:                  # no GLFW, or it won't start
            self._error = f"Outputs' windows can't start: {e}"
            for owner in asking:
                self._set(owner, None, error=self._error)
            return
        self._failed = {o: f for o, f in self._failed.items() if o in asking}
        for owner in [o for o in self._windows if o not in asking or o in self._closed]:
            _quietly(self._windows.pop(owner).close)
        self.app_screens = self._app_screens()
        drawn = []
        live = {o: s for o, s in asking.items() if o not in self._closed}
        placed = place(self.monitors, live, self.app_screens)
        waits = any(placed[o][0] is not None for o in live)     # a full-screen window waits for its screen
        for owner in live:
            monitor = placed[owner][0]
            w = self._windows.get(owner)
            if w is not None and w.monitor != monitor:
                _quietly(self._windows.pop(owner).close)
                w = None
            if w is None:
                failed = self._failed.get(owner)
                if failed is not None and failed[0] == monitor and now < failed[1]:
                    continue                    # it said why; try again in a while, not every frame
                try:
                    w = self._windows[owner] = _Shown(owner, monitor, backend.window(
                        monitor, shown[owner][1].size if monitor is None else (monitor.width, monitor.height),
                        f"MagicLumenSynth projector ({owner})", lambda o=owner: self._escaped(o),
                        self._toggled, self._blacked))
                except Exception as e:
                    self._failed[owner] = (monitor, now + LIST_EVERY)
                    self._set(owner, monitor.name if monitor else None,
                              error=f"couldn't open its window: {e}")
                    continue
                self._failed.pop(owner, None)
            try:
                w.window.draw(shown[owner][1], vsync=monitor is not None or not waits)
                drawn.append(w)
                waits = True                    # an ordinary window waits only when nothing else does
            except Exception as e:
                self._set(owner, w.monitor.name if w.monitor else None, error=f"drawing failed: {e}")
        self._draw_numbers(now)
        self._drawn = drawn + self._numbers
        for w in drawn:
            if w.failed is not None:            # its last swap: this frame's is tried all the same
                self._set(w.owner, w.monitor.name if w.monitor else None, error=f"showing failed: {w.failed}")
                continue
            size = shown[w.owner][1].size
            fit = scaled(size, w.monitor)
            warnings = [self._warning(asking[w.owner], w.monitor, placed[w.owner][1]), fit and (
                f"{size[0]} × {size[1]} shown on a {fit[0]} × {fit[1]} screen: scaled to fit"
                + (", with black bars" if size[0] * fit[1] != size[1] * fit[0] else ""))]
            number = self.monitors.index(w.monitor) + 1 if w.monitor in self.monitors else None
            self._set(w.owner, w.monitor.name if w.monitor else None, True, rate=w.rate, fit=fit, number=number,
                      warning="; ".join(x for x in warnings if x) or None)

    def present(self):
        """Swap the windows end_frame drew, together (which of them wait for a screen's
        refresh: the module's docstring). On the frame thread, with Host.lock free:
        it touches no status, and what a swap came to is said by the next end_frame."""
        drawn, self._drawn = self._drawn, []
        for w in drawn:
            if not isinstance(w, _Shown):       # Identify's number
                _quietly(w.swap)
                continue
            try:
                w.window.swap()
            except Exception as e:
                w.failed = str(e)
                continue
            w.failed = None
            w.presented(self.clock())

    def _warning(self, screen, monitor, how):
        """What a status says of where a stored screen's window is, or None."""
        if monitor is None:
            if any(k in screen for k in ("name", "x", "y", "width", "height")):
                return f"{described(screen)} isn't connected, or is MagicLumenSynth's own screen: showing in a window"
            return None                         # "In a window" was asked for
        if how == "size" and any(k in screen for k in ("name", "x", "y")):   # another screen stands in (#350)
            there = any(m.name == screen.get("name") for m in self.monitors)
            return (f"{described(screen)} is connected at another size: on {monitor.name} by size" if there
                    else f"{described(screen)} isn't connected: on {monitor.name} by size")
        return None

    def _toggled(self):
        self._pressed("Ctrl+Shift+D", self.on_toggle)

    def _blacked(self):
        self._pressed("Ctrl+Shift+B", self.on_blackout)

    def _pressed(self, key, call):
        """A window's own key. It arrives in the frame's poll, where a failure would be taken for
        GLFW's and end every projector window: logged instead."""
        try:
            call()
        except Exception:
            log.exception("%s on a projector window failed", key)

    def _escaped(self, owner):
        if owner not in self._closed:
            self._closed.add(owner)
            self.on_closed(owner)

    def _draw_numbers(self, now):
        if self._identify:
            self._identify = False
            self._close_numbers()
            for n, m in enumerate(self.monitors, 1):
                try:
                    self._numbers.append(self.backend.number(m, n))
                except Exception:               # a screen that won't take one: the rest still do
                    pass
            self._numbers_until = now + IDENTIFY_SECONDS
        elif self._numbers and now >= self._numbers_until:
            self._close_numbers()
        for w in self._numbers:
            _quietly(w.draw, None)

    def _app_screens(self):
        """The names of the monitors the app's own windows are on, as the newest listing has them,
        but for the windows opened here: those open now, and those closed since that listing was
        asked for (it may still have them)."""
        is_open = {w.window.handle for w in self._windows.values()} | {w.handle for w in self._numbers}
        for h in self._open - is_open:
            self._gone[h] = self._lister.asked
        self._open = is_open
        ours = is_open | set(self._gone)
        return {name for handle, name in self._app_windows.items() if handle not in ours}

    def _close_numbers(self):
        for w in self._numbers:
            _quietly(w.close)
        self._numbers = []

    def _close_all(self):
        for w in self._windows.values():
            _quietly(w.close)
        self._windows = {}
        self._drawn = []
        self._close_numbers()

    def release(self):
        self._close_all()
        if self._lister is not None:
            self._lister.stop()
            self._lister = None
        self._listed, self._app_windows, self._open, self._gone = None, {}, set(), {}


def _quietly(fn, *args):
    """A window's call that mustn't stop the frame if it fails (closing one, Identify's)."""
    try:
        fn(*args)
    except Exception:
        pass


class _Lister:
    """Lists the screens (backend.monitors()) and the app's own windows (backend.app_windows():
    {handle: the monitor's name}) for Projectors, off the frame thread when `threaded`: request()
    asks for a listing, which a thread of its own makes, and take() is the newest listing done that
    take() hasn't given yet, or None. Both listings call into Windows, and each call can wait for the
    GIL behind any other thread busy in Python (screens._user32), so made on the frame thread they
    stalled a frame once a second, by up to tens of ms with cameras and the page busy.
    A listing that fails is raised by take(). With `threaded` False (tests) request() lists at once."""

    def __init__(self, backend, threaded):
        self.backend, self.threaded = backend, threaded
        self._done = None               # the newest listing not yet taken: (asked, monitors, app windows) or the exception
        self._lock = threading.Lock()
        self.asked = 0                  # listings asked for so far: a listing carries the count it was made after
        self._wake = threading.Event()
        self._running = True
        self._thread = None

    def _list(self):
        asked = self.asked
        try:
            done = (asked, self.backend.monitors(), dict(self.backend.app_windows()))
        except Exception as e:
            done = e
        with self._lock:
            self._done = done

    def list_now(self):
        self.asked += 1
        self._list()

    def request(self):
        self.asked += 1
        if not self.threaded:
            self._list()
            return
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="projector screens", daemon=True)
            self._thread.start()
        self._wake.set()

    def take(self):
        with self._lock:
            done, self._done = self._done, None
        if isinstance(done, Exception):
            raise done
        return done

    def _run(self):
        while True:
            self._wake.wait()
            self._wake.clear()
            if not self._running:
                return
            self._list()

    def stop(self):
        self._running = False
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=2)


class _Shown:
    """A projector window and the screen it is on, with the rate it presents at."""

    def __init__(self, owner, monitor, window):
        self.owner, self.monitor, self.window = owner, monitor, window
        self.rate, self._last = None, None
        self.failed = None              # why its last swap failed, if it did

    def presented(self, now):
        if self._last is not None and now > self._last:
            hz = 1.0 / (now - self._last)
            self.rate = hz if self.rate is None else self.rate + RATE_SMOOTHING * (hz - self.rate)
        self._last = now

    def close(self):
        self.window.close()


# ---------------------------------------------------------------- GLFW and WGL (Windows)
VERTEX = """#version 330 core
out vec2 uv;
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    uv = p;
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""
# The frame as sent is sRGB with straight alpha; on a projector it shows over black.
FRAGMENT = """#version 330 core
uniform sampler2D picture;
in vec2 uv;
out vec4 colour;
vec3 linear(vec3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(0.04045, c)); }
vec3 encoded(vec3 c) { return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
void main() {
    vec4 v = texture(picture, uv);
    colour = vec4(encoded(linear(v.rgb) * v.a), 1.0);
}
"""
# Seven segments (a-g) of a digit, as rectangles on a 4 x 7 grid, (x, y, w, h) with y up.
SEGMENTS = {"a": (0, 6, 4, 1), "b": (3, 3, 1, 4), "c": (3, 0, 1, 4), "d": (0, 0, 4, 1),
            "e": (0, 0, 1, 4), "f": (0, 3, 1, 4), "g": (0, 3, 4, 1)}
DIGITS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd",
          "6": "afgedc", "7": "abc", "8": "abcdefg", "9": "abcdfg"}


class _Glfw:
    """GLFW on the frame thread: the screens, and windows whose GL contexts share objects with
    the host's (the context current on this thread when each window is made)."""

    def __init__(self):
        import glfw
        self.glfw, self.lock = glfw, GLFW_LOCK
        with self.lock:
            if not glfw.init():
                raise RuntimeError("GLFW didn't start")

    def poll(self):
        # Not while another thread holds GLFW (_Lister's listing, Full Screen's thread): their
        # calls can wait for the GIL, and the events keep for the next frame's poll.
        if self.lock.acquire(blocking=False):
            try:
                self.glfw.poll_events()
            finally:
                self.lock.release()

    def monitors(self):
        g, out = self.glfw, []
        with self.lock:
            for m in g.get_monitors() or []:
                name = g.get_monitor_name(m)
                name = name.decode("utf-8", "replace") if isinstance(name, bytes) else str(name)
                mode = video_mode(g, m)
                if mode is None:
                    continue
                x, y = g.get_monitor_pos(m)
                out.append((name, m, x, y, mode.size.width, mode.size.height, mode.refresh_rate))
        return [(d.name, d.x, d.y, d.width, d.height) for d in named(out)]

    def app_windows(self):
        """{handle: the name (as monitors() gives it) of the monitor it is on} of this process's
        own visible windows, the projector windows among them (Projectors leaves those out).
        Any thread (_Lister's)."""
        g, out = self.glfw, []
        with self.lock:
            for m in g.get_monitors() or []:
                name = g.get_monitor_name(m)
                name = name.decode("utf-8", "replace") if isinstance(name, bytes) else str(name)
                device = g.get_win32_adapter(m)
                device = device.decode() if isinstance(device, bytes) else device
                out.append((name, device, 0, 0, 0, 0, 0))
        names = {d.device: d.name for d in named(out)}
        return {h: names[device] for h, device in _app_windows().items() if device in names}

    def _handle(self, monitor):
        g = self.glfw
        for m in g.get_monitors() or []:
            x, y = g.get_monitor_pos(m)
            mode = video_mode(g, m)
            if mode is not None and (x, y, mode.size.width, mode.size.height) == (monitor.x, monitor.y, monitor.width, monitor.height):
                return m, mode
        raise RuntimeError(f"{monitor.name} isn't connected")

    def window(self, monitor, size, title, on_close, on_toggle=None, on_blackout=None):
        return _Window(self, monitor, size, title, on_close, on_toggle, on_blackout)

    def number(self, monitor, n):
        return _Number(self, monitor, n)


class _Current:
    """Keeps the GL context current on this thread (the host's) across a window's GL work, and
    GLFW's own idea of the current context (none) with it."""

    def __init__(self, glfw):
        self.glfw = glfw
        self.wgl = ctypes.windll.opengl32

    def __enter__(self):
        self.wgl.wglGetCurrentDC.restype = ctypes.c_void_p
        self.wgl.wglGetCurrentContext.restype = ctypes.c_void_p
        self.dc, self.rc = self.wgl.wglGetCurrentDC(), self.wgl.wglGetCurrentContext()
        return self

    def __exit__(self, *exc):
        self.glfw.make_context_current(None)
        self.wgl.wglMakeCurrent.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.wgl.wglMakeCurrent(self.dc, self.rc)


class _GlWindow:
    """A GLFW window with a GL 3.3 core context of its own; `shared`: sharing the host's."""

    def __init__(self, backend, monitor, size, title, shared, on_close=None, label=False, on_toggle=None,
                 on_blackout=None):
        g = self.glfw = backend.glfw
        self.lock = backend.lock
        with _Current(g) as host:
            if shared and not host.rc:
                raise RuntimeError("there is no GL context to share")
            if shared:
                self.flush = ctypes.windll.opengl32.glFlush
            with self.lock:
                g.default_window_hints()
                hints = [(g.AUTO_ICONIFY, False), (g.FOCUS_ON_SHOW, False), (g.VISIBLE, False),
                         (g.CONTEXT_VERSION_MAJOR, 3), (g.CONTEXT_VERSION_MINOR, 3),
                         (g.OPENGL_PROFILE, g.OPENGL_CORE_PROFILE)]
                if label:                       # Identify's number: on top, with no frame
                    hints += [(g.DECORATED, False), (g.FLOATING, True)]
                handle = None
                if monitor is not None:
                    handle, mode = backend._handle(monitor)
                    hints += [(g.DECORATED, False), (g.RED_BITS, mode.bits.red), (g.GREEN_BITS, mode.bits.green),
                              (g.BLUE_BITS, mode.bits.blue), (g.REFRESH_RATE, mode.refresh_rate)]
                    size = (mode.size.width, mode.size.height)
                else:
                    k = min(1.0, WINDOWED[0] / size[0], WINDOWED[1] / size[1])
                    size = (max(1, round(size[0] * k)), max(1, round(size[1] * k)))
                for hint, value in hints:
                    g.window_hint(hint, value)
                self.win = g.create_window(size[0], size[1], title, handle, None)
            if not self.win:
                raise RuntimeError("GLFW couldn't make the window")
            self.handle = g.get_win32_window(self.win)     # Windows' handle: not among the app's own windows
            try:
                if shared:
                    wgl = ctypes.windll.opengl32
                    wgl.wglShareLists.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
                    if not wgl.wglShareLists(host.rc, g.get_wgl_context(self.win)):
                        raise RuntimeError(f"its GL context can't share the host's (error {ctypes.GetLastError()})")
                if monitor is not None:
                    g.set_input_mode(self.win, g.CURSOR, g.CURSOR_HIDDEN)
                self._on_key = self._key(on_close, on_toggle, on_blackout)     # kept: GLFW holds no reference
                g.set_key_callback(self.win, self._on_key)
                self._on_close = lambda win: on_close and on_close()
                g.set_window_close_callback(self.win, self._on_close)
                g.make_context_current(self.win)
                self.ctx = moderngl.create_context(require=330)
                g.swap_interval(1)
                self._vsync = True
                self.setup()
                with self.lock:
                    g.show_window(self.win)
            except Exception:
                with self.lock:
                    g.destroy_window(self.win)
                raise
        self.rate = None

    def _key(self, on_close, on_toggle=None, on_blackout=None):
        g = self.glfw
        # the table's two keys, as a Full Screen window's
        table = None if on_toggle is None else _toggle_key(g, on_toggle, on_blackout)

        def on_key(window, key, scancode, action, mods):
            if key == g.KEY_ESCAPE and action == g.PRESS and on_close is not None:
                on_close()
            elif table is not None:
                table(window, key, scancode, action, mods)
        return on_key

    def setup(self):
        pass

    def swap(self):
        self.glfw.swap_buffers(self.win)

    def release_gl(self):
        pass

    def close(self):
        with _Current(self.glfw):
            try:
                self.glfw.make_context_current(self.win)
                self.release_gl()
                self.glfw.make_context_current(None)    # before moderngl's release, which clears it behind GLFW's back
                self.ctx.release()
            finally:
                with self.lock:
                    self.glfw.destroy_window(self.win)


class _Window(_GlWindow):
    """A projector window: the host's frame texture, fitted to the screen, over black."""

    def __init__(self, backend, monitor, size, title, on_close, on_toggle=None, on_blackout=None):
        self._texture = None
        super().__init__(backend, monitor, size, title, True, on_close, on_toggle=on_toggle,
                         on_blackout=on_blackout)

    def setup(self):
        self.program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.vao = self.ctx.vertex_array(self.program, [])
        self.sampler = self.ctx.sampler(filter=(moderngl.LINEAR, moderngl.LINEAR), repeat_x=False, repeat_y=False)

    def draw(self, texture, vsync=True):
        """Draw `texture`; vsync: whether this window's swap waits for its screen's refresh."""
        self.flush()                            # the host's frame reaches the GPU before this samples it
        with _Current(self.glfw):
            self.glfw.make_context_current(self.win)
            if vsync != self._vsync:            # the swap interval is the context's: set while it's current
                self.glfw.swap_interval(1 if vsync else 0)
                self._vsync = vsync
            key = (texture.glo, tuple(texture.size))
            if self._texture is None or self._texture[0] != key:
                if self._texture is not None:
                    self._texture[1].release()   # an external texture: only the wrapper goes
                self._texture = key, self.ctx.external_texture(texture.glo, tuple(texture.size), 4, 0, "f1")
            w, h = self.glfw.get_framebuffer_size(self.win)
            self.ctx.screen.use()
            self.ctx.viewport = (0, 0, w, h)
            self.ctx.clear(0.0, 0.0, 0.0, 1.0)
            if w and h:
                self.ctx.viewport = placement(texture.size, (w, h), "fit")
                self._texture[1].use(0)
                self.sampler.use(0)
                self.program["picture"].value = 0
                self.vao.render(vertices=3)

    def release_gl(self):
        for obj in (self._texture[1] if self._texture else None, self.sampler, self.vao, self.program):
            if obj is not None:
                obj.release()


class _Number(_GlWindow):
    """Identify: a screen's number, large, in the middle of it."""

    def __init__(self, backend, monitor, n):
        self.n = n
        side = max(64, min(monitor.width, monitor.height) // 3)
        super().__init__(backend, None, (side, side), f"Screen {n}", False, label=True)
        with self.lock:
            self.glfw.set_window_pos(self.win, monitor.x + (monitor.width - side) // 2,
                                     monitor.y + (monitor.height - side) // 2)
        with _Current(self.glfw):               # the host's context stays the frame thread's
            self.glfw.make_context_current(self.win)
            self.glfw.swap_interval(0)          # never waits: it's on the frame thread too

    def draw(self, _):
        with _Current(self.glfw):
            self.glfw.make_context_current(self.win)
            w, h = self.glfw.get_framebuffer_size(self.win)
            ctx = self.ctx
            ctx.viewport = (0, 0, w, h)
            ctx.clear(0.08, 0.08, 0.08, 1.0)
            digits = str(self.n)
            cell = min(w / (5 * len(digits) + 1), h / 9)
            x0 = (w - cell * (5 * len(digits) - 1)) / 2
            for i, d in enumerate(digits):
                for s in DIGITS[d]:
                    x, y, sw, sh = SEGMENTS[s]
                    ctx.clear(1.0, 0.8, 0.1, 1.0, viewport=(int(x0 + (5 * i + x) * cell), int((h - 7 * cell) / 2 + y * cell),
                                                            int(sw * cell), int(sh * cell)))
