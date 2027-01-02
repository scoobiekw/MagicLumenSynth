"""Full Screen outputs: each draws its picture over the whole of a display, with no title bar,
edges or cursor, and no taskbar entry (Windows only for now).

The host renders in a GL context of its own with no window, so a Full Screen output's frame
reaches its window over Spout, on the GPU: its service (services.py) sends it under a name of its
own (sender_name), and the window receives it in a GL context of the window's own. All the windows
belong to one thread, which GLFW needs: it opens, moves and closes them as the Outputs ask
(Screens.show, once a frame), lists the displays, and draws each window at the display's refresh
with vsync, so the output never tears. Where the display refreshes a whole number of times a frame,
each frame stays up for that many (Hold), then the newest is taken. How many refreshes each
frame stays up is counted as it goes (present_log.py: Screens.shown, logs/present.log).

A window shows the picture placed by its Output's Scaling (placement): fit (all of it, black
bars), fill (cropped to cover), stretch, or 1:1 (pixel for pixel, centred).

Displays are named by their own names (the monitor's), so a patch finds its display again
after they are rearranged; two of the same name are told apart by a number after it.

A way out: Ctrl+Shift+D on a Full Screen window calls on_toggle (the host switches every
projector off, and the next press back on), and Ctrl+Shift+B calls on_blackout (the host's master
Blackout, blackout.py); the page and projector windows have the same two keys. check() says whether a
display is the one MagicLumenSynth's own window is on, so the page can ask before covering it.

A display can drop out at any moment (an HDMI handshake, a cable, a projector switched off), and
GLFW then fails halfway through a call. The windows' thread outlives that: a listing that fails
leaves the last one standing, a window that fails is closed and opened again, anything else is
logged and tried again, and a thread that ended all the same is started again (_start). A display
keeps its name while others come and go (named): a projector that drops out doesn't hand its name,
and its picture, to the next display of the same name. The names are kept in the settings folder
(remember), so the same is true of a projector that is off when MagicLumenSynth starts: its Full
Screen waits for it.

At startup (guard_startup) nothing opens until the app's own window has been seen, or `seconds`
pass with none (--no-window, --browser), and a Full Screen asked for on the app's display is not
opened: on_blocked(owner) is called (the host switches its On off) and its status says why.
"""
import logging
import os
import sys
import threading
import time
from collections import deque
from collections import namedtuple

from . import keys
from . import present_log
from . import store

log = logging.getLogger(__name__)

SCALINGS = ("fit", "fill", "stretch", "one_to_one")
SENDER = "Magic LumenSynth Full Screen {owner}"     # the Spout name a Full Screen shares its frame as
LIST_EVERY = 1.0        # s between looks at the displays (plugged in, unplugged, moved)
AGAIN = 1.0             # s before a window that couldn't open or draw is opened again
SAY_EVERY = 60.0        # s between log lines about the same failure
NAMES_FILE = "displays.json"    # in the settings folder: the names the displays were given (Screens.remember)
STARTUP_GUARD = 10.0    # s at most that startup waits to see the app's own window
HOLD_OVER = 30          # frames that Hold works out the refreshes a frame from, half of them at least
HOLD_NEAR = 0.1         # ... which count as a whole number this near one (30 fps with a frame late here and there)
HOLD_MOST = 0.05        # s a frame is held at most, whatever the refreshes say (a frame at 24 fps is 0.042)
HOLD_EACH = 20          # refreshes a frame at most (24 fps on 480 Hz): with more, the swaps aren't waiting for a display
HOLD_PAUSE = 0.1        # s without a new frame, after which the refreshes a frame are worked out afresh

Display = namedtuple("Display", "name label device x y width height")
# GLFW keeps one list of windows and monitors for the process: the Full Screen windows' thread and
# the projector windows (projectors.py, on the frame thread) take this around every GLFW call but
# a window's own drawing and swap (which GLFW lets any thread make)
GLFW_LOCK = threading.RLock()
Want = namedtuple("Want", "display scaling sender")


def sender_name(owner):
    return SENDER.format(owner=owner)


def placement(src, dst, scaling):
    """Where a `src` (width, height) picture goes on a `dst` (width, height) display: (x, y,
    width, height) in the display's pixels, centred. fit keeps all of it, fill covers the display
    (overhanging it), stretch covers it exactly, one_to_one keeps its pixels."""
    sw, sh = src
    dw, dh = dst
    if scaling == "stretch" or not sw or not sh:
        return 0, 0, dw, dh
    if scaling == "one_to_one":
        w, h = sw, sh
    else:
        k = (min if scaling == "fit" else max)(dw / sw, dh / sh)
        w, h = round(sw * k), round(sh * k)
    return (dw - w) // 2, (dh - h) // 2, w, h


def named(displays, known=None):
    """The displays (name, device, x, y, width, height, Hz, and which monitor it is, _monitor_ids)
    as listed by the system, each given its name (a second of the same name gets " 2") and a label
    for the page. With `known` ({which monitor: (the system's name, the name given)}, kept by the
    caller between listings), a monitor keeps the name it was given: when the first of two alike
    drops out, the second is still " 2", and a new one takes the first name that no display listed
    now has. Without it, or for a display that doesn't say which monitor it is, they are numbered
    as listed."""
    out, known = [], {} if known is None else known
    ids = [d[7] if len(d) > 7 else None for d in displays]
    kept = [known[i][1] if i is not None and known.get(i, ("",))[0] == d[0] else None
            for i, d in zip(ids, displays)]
    taken = {k for k in kept if k is not None}
    for i, (d, which, key) in enumerate(zip(displays, ids, kept), 1):
        name, device, x, y, w, h, hz = d[:7]
        if key is None:
            key, n = name, 1
            while key in taken:
                n += 1
                key = f"{name} {n}"
            taken.add(key)
            for other in [o for o, (_, given) in known.items() if given == key]:
                del known[other]                # one that dropped out: its name is this one's now
            if which is not None:
                known[which] = (name, key)
        out.append(Display(key, f"{i}: {key} {w}×{h}" + (f" {hz} Hz" if hz else ""), device, x, y, w, h))
    return out


NONE = "none"           # the Display a new Full Screen starts with: none chosen yet


def chosen(wanted):
    """Whether `wanted` names a display at all (not empty, not "none")."""
    return (wanted or "").strip().lower() not in ("", NONE)


def find(displays, wanted):
    """The display `wanted` names: its name exactly, else (ignoring case) its number in the
    list, or a part of its name. None if there's none, or none is chosen."""
    wanted = (wanted or "").strip()
    if not chosen(wanted):
        return None
    for d in displays:
        if d.name == wanted:
            return d
    if wanted.isdigit() and 1 <= int(wanted) <= len(displays):
        return displays[int(wanted) - 1]
    low = wanted.lower()
    return next((d for d in displays if low in d.name.lower()), None)


class Screens:
    """The host's Full Screen windows, kept across patches. The frame thread says each frame
    which Outputs show where (show), then end_frame(); the windows' thread (started when first
    needed) does the rest. status: per Output, {display, showing, error, warning}."""

    def __init__(self, platform=None, backend=None):
        self.platform = platform or sys.platform
        self.backend = backend          # tests: a stand-in for GLFW and the windows (see _Glfw)
        self._lock = threading.Lock()
        self._shown, self._wants = {}, {}
        self.status = {}
        self.displays = []
        self.ui_devices = set()         # the displays (devices) the app's own windows are on
        self.on_toggle = lambda: None   # Ctrl+Shift+D on a Full Screen window
        self.on_blackout = lambda: None     # Ctrl+Shift+B on one
        self._guard = None              # (until, on_blocked) while startup is checking
        self._thread, self._running, self._error = None, False, None
        # the windows' thread's own
        self._listed, self._ours = 0.0, set()   # when it last listed the displays, and those the app's windows are on
        self._names = {}                # the name each monitor was given: see named
        self._names_file, self._names_kept = None, {}   # where they are kept, and what it holds: see remember
        self._unlisted = None           # why the displays couldn't be listed, while none has been
        self._again = {}                # owner: when to open its window again, after it failed
        self._said = {}                 # a failure: when it was last logged
        self.shown = {}                 # owner: how evenly its display shows the frames (present_log.Shown)
        self._counting = True           # until the count fails: it is a log, and must never cost the picture

    def available(self):
        return self.platform == "win32" or self.backend is not None

    def show(self, owner, display, scaling, sender):
        """This frame, `owner` shows the frame it shares as `sender` on `display` (a name)."""
        if not self.available():
            self.status[owner] = {"display": display, "showing": False, "warning": None,
                                  "error": "Full Screen is Windows only for now"}
            return
        self._shown[owner] = Want(display, scaling if scaling in SCALINGS else "fit", sender)
        self._start()

    def end_frame(self, owners):
        """The windows are what was shown since the last end_frame; forget Outputs not in
        `owners` (the running patch's)."""
        with self._lock:
            self._wants, self._shown = self._shown, {}
            self.status = {k: v for k, v in self.status.items() if k in owners}

    def display_list(self):
        """The displays, for the page: [{name, label, ui}], ui: the app's own window is on it.
        Starts looking for them."""
        if not self.available():
            return []
        self._start()
        return [{"name": d.name, "label": d.label, "ui": d.device in self.ui_devices} for d in self.displays]

    def check(self, wanted):
        """{"name": the display `wanted` names (None if none), "ui": whether the app's own window
        is on it}, for the page to ask before a Full Screen covers it."""
        d = find(self.displays, wanted)
        return {"name": d.name if d else None, "ui": bool(d and d.device in self.ui_devices)}

    def remember(self, path):
        """Keep the names the displays are given in the file `path`, those it holds first: called
        before the windows' thread starts. A file that can't be read is started again."""
        self._names_file = path
        try:
            kept = store.read_json(path, {"names": {}})["names"]
            self._names = {str(which): (str(name), str(given)) for which, (name, given) in kept.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            self._say(f"reading {path}", e)
        self._names_kept = dict(self._names)

    def guard_startup(self, on_blocked, seconds=STARTUP_GUARD):
        """From now (the app starting), open nothing until the app's own window is seen (or
        `seconds` pass), and switch off rather than open a Full Screen on its display."""
        self._guard = (time.monotonic() + seconds, on_blocked)

    def statuses(self):
        with self._lock:
            return {k: dict(v) for k, v in self.status.items()}

    def _start(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            if self._thread is not None:
                log.error("the Full Screen windows' thread had ended: started again")
            self._running = True
            self._thread = threading.Thread(target=self._run, name="full screen", daemon=True)
            self._thread.start()

    def release(self):
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3)
            self._thread = None

    # ---------------------------------------------------------------- the windows' thread
    def _set(self, owner, display, showing, error=None, warning=None):
        with self._lock:
            self.status[owner] = {"display": display, "showing": showing, "error": error, "warning": warning}

    def _run(self):
        try:
            glfw = self.backend or _Glfw()
        except Exception as e:                  # no GLFW, or it won't start: say so on every Output
            self._error = f"Full Screen can't start: {e}"
            while self._running:
                with self._lock:
                    wants = dict(self._wants)
                for owner, want in wants.items():
                    self._set(owner, want.display, False, self._error)
                time.sleep(0.2)
            return
        windows = {}
        blocked = set()                 # switched off at startup, until they stop asking
        self._listed, self._again = 0.0, {}
        try:
            while self._running:
                try:
                    self._turn(glfw, windows, blocked)
                except Exception as e:          # the show goes on: the windows stay, and it tries again
                    self._say("Full Screen windows", e)
                    with self._lock:
                        wants = dict(self._wants)
                    for owner, want in wants.items():
                        if owner not in windows:
                            self._set(owner, want.display, False, f"Full Screen failed, trying again: {e}")
                    time.sleep(0.05)
        finally:
            for owner in list(windows):
                self._close(windows, owner)
            try:
                for shown in self.shown.values():
                    shown.close()               # the present log's last line
            except Exception as e:
                self._say("the present log's last line", e)
            glfw.terminate()

    def _count(self, owner, w, waits):
        """Note in the present log which frame `owner`'s window has just shown. If that fails, the
        counting ends and the windows go on."""
        if not self._counting:
            return
        try:
            if owner not in self.shown:
                self.shown[owner] = present_log.Shown(owner)
            self.shown[owner].swap(getattr(w, "frame", None), waits, w.display)
        except Exception as e:
            self._counting = False
            self._say("the present log (it stops counting)", e)

    def _say(self, what, error):
        """Log a failure, the same one at most every SAY_EVERY."""
        key, now = (what, type(error), str(error)), time.monotonic()
        if now - self._said.get(key, -SAY_EVERY) >= SAY_EVERY:
            self._said[key] = now
            log.warning("%s: %s", what, error, exc_info=error)

    def _close(self, windows, owner):
        try:
            windows.pop(owner).close()
        except Exception as e:                  # its display or GL context went first
            self._say(f"closing {owner}'s window", e)

    def _failed(self, windows, owner, display, error):
        """`owner`'s window couldn't open or draw: close it, say why, and open it again after AGAIN."""
        self._say(f"{owner} on {display}", error)
        if owner in windows:
            self._close(windows, owner)
        self._again[owner] = time.monotonic() + AGAIN
        self._set(owner, display, False, f"couldn't show on {display}, trying again: {error}")

    def _list(self, glfw, windows):
        """The displays and the app's own windows, as they are now. One that fails (a display just
        dropped out) leaves the last listing standing until the next."""
        self._listed = time.monotonic()
        try:
            self.displays = named(glfw.displays(), self._names)
            self._unlisted = None
        except Exception as e:
            self._say("listing the displays", e)
            if not self.displays:
                self._unlisted = f"The displays can't be listed, trying again: {e}"
        if self._names_file and self._names != self._names_kept:
            self._names_kept = dict(self._names)
            try:
                store.write_json(self._names_file, {"names": {k: list(v) for k, v in self._names.items()}})
            except OSError as e:
                self._say(f"writing {self._names_file}", e)
        try:
            self._ours = glfw.app_display_devices(exclude=[w.handle for w in windows.values()])
            self.ui_devices = set(self._ours)
        except Exception as e:
            self._say("finding MagicLumenSynth's own windows", e)

    def _turn(self, glfw, windows, blocked):
        """Once round: the events, the displays, and each window opened, moved, closed and drawn."""
        glfw.poll()
        now = time.monotonic()
        if now - self._listed >= LIST_EVERY:
            self._list(glfw, windows)
        ours = self._ours
        with self._lock:
            wants = dict(self._wants)
        blocked &= set(wants)                   # the host has switched them off
        for owner in [o for o in windows if o not in wants or windows[o].sender != wants[o].sender]:
            self._close(windows, owner)
        for owner in [o for o in self._again if o not in wants]:
            del self._again[owner]              # switched off and on again: at once
        with self._lock:                        # off, or off air: on no display now, whatever else it said
            for owner, status in self.status.items():
                if owner not in wants and status["showing"]:
                    status.update(showing=False, warning=None)
        guard = self._guard
        if guard is not None and not ours and now < guard[0]:
            for owner, want in wants.items():
                self._set(owner, want.display, False, "Waiting for MagicLumenSynth's window")
            time.sleep(0.05)
            return                              # startup: open nothing until it's seen
        for owner, want in wants.items():
            if owner in blocked or now < self._again.get(owner, now):
                continue
            d = find(self.displays, want.display)
            if d is None:
                if owner in windows:
                    self._close(windows, owner)
                self._set(owner, want.display, False,
                          "Choose a display" if not chosen(want.display)
                          else self._unlisted or f"No display called {want.display!r} is connected")
                continue
            if guard is not None and d.device in ours:
                guard[1](owner)                 # the host switches its On off
                blocked.add(owner)
                self._set(owner, d.name, False, (
                    f"switched off at startup: {d.name} is the display MagicLumenSynth's own "
                    "window is on. Switch On to cover it anyway (Ctrl+Shift+D ends it)"))
                continue
            try:
                if owner not in windows:
                    windows[owner] = glfw.window(d, want.sender, lambda: self.on_toggle(),
                                                 lambda: self.on_blackout())
                windows[owner].place(d)
                windows[owner].scaling = want.scaling
            except Exception as e:
                self._failed(windows, owner, d.name, e)
                continue
            self._again.pop(owner, None)
            self._set(owner, d.name, True, warning=(
                f"{d.name} is the display MagicLumenSynth's own window is on: Ctrl+Shift+D "
                "switches every projector off") if d.device in ours else None)
        if guard is not None:
            self._guard = None                  # startup's check is done
        for i, (owner, w) in enumerate(list(windows.items())):
            try:
                w.draw(vsync=i == 0)            # one window waits for the refresh, the rest don't
            except Exception as e:
                self._failed(windows, owner, w.display, e)
                continue
            self._count(owner, w, i == 0)
        if not windows:
            time.sleep(0.05)


# ---------------------------------------------------------------- GLFW and Spout (Windows)
VERTEX = """#version 330 core
out vec2 uv;
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    uv = p;
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""
# The frame as sent is sRGB with straight alpha: on a screen it shows over black (a projector's window
# too), so a picture faded by its opacity, such as the Composition's Master, goes dark evenly.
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
GL_TEXTURE_2D = 0x0DE1


def video_mode(glfw, monitor):
    """`monitor`'s video mode, or None while it has none: Windows has just dropped the display (an
    HDMI handshake, a cable), and GLFW lists it until it hears. The glfw package raises for that."""
    try:
        return glfw.get_video_mode(monitor)
    except ValueError:              # ctypes: NULL pointer access
        return None


class _Glfw:
    """GLFW on this (the windows') thread: the displays, the app's own windows, and windows."""

    def __init__(self):
        import glfw
        with GLFW_LOCK:
            if not glfw.init():
                raise RuntimeError("GLFW didn't start")
        self.glfw = glfw

    def poll(self):
        with GLFW_LOCK:
            self.glfw.poll_events()

    def displays(self):
        with GLFW_LOCK:
            return self._displays()

    def _displays(self):
        g, out, ids = self.glfw, [], self.monitor_ids()
        for m in g.get_monitors() or []:
            name = g.get_monitor_name(m)
            name = name.decode("utf-8", "replace") if isinstance(name, bytes) else str(name)
            mode = video_mode(g, m)
            if mode is None:
                continue
            x, y = g.get_monitor_pos(m)
            device = g.get_win32_adapter(m)        # \\.\DISPLAY1, as Windows names a window's display
            device = device.decode() if isinstance(device, bytes) else device
            which = g.get_win32_monitor(m)         # \\.\DISPLAY1\Monitor0
            which = which.decode() if isinstance(which, bytes) else which
            out.append((name, device, x, y, mode.size.width, mode.size.height, mode.refresh_rate, ids.get(which)))
        return out

    def monitor_ids(self):
        return _monitor_ids()

    def app_display_devices(self, exclude=()):
        """The displays (devices, as \\\\.\\DISPLAY1) this process's own visible windows are on,
        other than the windows `exclude`."""
        return _app_display_devices(set(exclude))

    def window(self, display, sender, on_toggle=None, on_blackout=None):
        return _Window(self.glfw, display, sender, on_toggle, on_blackout)

    def terminate(self):
        with GLFW_LOCK:
            self.glfw.terminate()


class Hold:
    """Whether the frame on a window stays for the next refresh, so that each is up as long as the others.

    The frames come on the app's clock and the refreshes on the display's. Taking the newest frame at every
    refresh shows one that came just after a refresh once, and the one before it three times, at 30 fps on a
    60 Hz display: on the show's laptop 45% of the frames, with none of them late (2027-01-01). Held for its two
    refreshes, a frame may come a whole refresh early or late and nothing shows it.

        hold.keep()         once a refresh: True, draw the frame that is up again; False, take the newest
        hold.took(frame)    after a False: the number of the newest frame (None: no picture)

    Frames that don't fit the display a whole number of times (25 fps on 60 Hz), and a display with one refresh
    a frame, are taken as they come."""

    def __init__(self, clock=time.perf_counter):
        self.clock = clock
        self.each = 1                   # the refreshes a frame is held for
        self._refresh = 0
        self._new = deque(maxlen=HOLD_OVER + 1)     # (refresh, frame) as each of the last new frames was taken
        self._ups, self._since = 1, 0.0     # the frame that is up: its refreshes so far (1: none yet, so none is held), and when it was taken

    def keep(self):
        self._refresh += 1
        if self._ups >= self.each or self.clock() - self._since >= HOLD_MOST:
            return False
        self._ups += 1
        return True

    def took(self, frame):
        if frame is None or (self._new and frame < self._new[-1][1]):      # no picture, or its sender began again
            self._new.clear()
            self.each = 1
        if frame is None or (self._new and frame == self._new[-1][1]):
            return
        now = self.clock()
        if now - self._since > HOLD_PAUSE:
            self._new.clear()
        self._new.append((self._refresh, frame))
        self._ups, self._since = 1, now
        each = 1
        if len(self._new) > HOLD_OVER / 2:
            each = (self._refresh - self._new[0][0]) / (frame - self._new[0][1])
        fits = 1 <= round(each) <= HOLD_EACH and abs(each - round(each)) <= HOLD_NEAR
        self.each = round(each) if fits else 1


class _Window:
    def __init__(self, glfw, display, sender, on_toggle=None, on_blackout=None):
        import moderngl
        import SpoutGL
        g = self.glfw = glfw
        with GLFW_LOCK:                 # only the window: its GL and Spout setup below needn't hold it
            g.default_window_hints()
            for hint, value in ((g.DECORATED, False), (g.FLOATING, True), (g.AUTO_ICONIFY, False),
                                (g.FOCUS_ON_SHOW, False), (g.VISIBLE, False), (g.RESIZABLE, False),
                                (g.CONTEXT_VERSION_MAJOR, 3), (g.CONTEXT_VERSION_MINOR, 3),
                                (g.OPENGL_PROFILE, g.OPENGL_CORE_PROFILE)):
                g.window_hint(hint, value)
            self.win = g.create_window(display.width, display.height, f"MagicLumenSynth Full Screen ({sender})", None, None)
        if not self.win:
            raise RuntimeError("GLFW couldn't make the window")
        self.handle = g.get_win32_window(self.win)
        _hide_from_taskbar(self.handle)
        g.set_input_mode(self.win, g.CURSOR, g.CURSOR_HIDDEN)
        self._on_key = _toggle_key(g, on_toggle or (lambda: None), on_blackout)   # kept: GLFW holds no reference
        g.set_key_callback(self.win, self._on_key)
        self.display, self.sender, self.scaling, self._at = display.name, sender, "fit", None
        self.place(display)
        g.show_window(self.win)
        g.make_context_current(self.win)
        self.ctx = moderngl.create_context()
        self.program = self.ctx.program(vertex_shader=VERTEX, fragment_shader=FRAGMENT)
        self.vao = self.ctx.vertex_array(self.program, [])
        self.texture, self._vsync = None, None
        self.frame = None               # the number of the sender's frame the last draw showed (present_log)
        self.hold = Hold()
        self.receiver = SpoutGL.SpoutReceiver()
        self.receiver.setReceiverName(sender)

    def place(self, display):
        at = (display.x, display.y, display.width, display.height)
        if at != self._at:
            with GLFW_LOCK:
                self.glfw.set_window_pos(self.win, display.x, display.y)
                self.glfw.set_window_size(self.win, display.width, display.height)
            self.display, self._at = display.name, at

    def _receive(self):
        glo = self.texture.glo if self.texture is not None else 0
        return self.receiver.receiveTexture(glo, GL_TEXTURE_2D, True, 0)

    def _take(self):
        """The sender's newest frame, into self.texture."""
        self._receive()
        if self.receiver.isUpdated():                       # connected, or the frame's size changed
            if self.texture is not None:
                self.texture.release()
            self.texture = self.ctx.texture((self.receiver.getSenderWidth(), self.receiver.getSenderHeight()), 4)
            self.texture.filter = (self.ctx.LINEAR, self.ctx.LINEAR)
            self._receive()
        self.frame = self._frame_number()

    def _frame_number(self):
        """The number the sender gave the frame just received (present_log), None with no picture or
        where Spout can't say: a count, which must never cost the draw."""
        try:
            if self.texture is None or not self.receiver.isConnected():
                return None
            return self.receiver.getSenderFrame()
        except Exception:
            return None

    def draw(self, vsync):
        g = self.glfw
        g.make_context_current(self.win)
        if vsync != self._vsync:
            g.swap_interval(1 if vsync else 0)
            self._vsync = vsync
        g.set_window_should_close(self.win, False)          # Alt+F4 doesn't take a show down
        if not self.hold.keep():
            self._take()
            self.hold.took(self.frame)
        w, h = g.get_framebuffer_size(self.win)
        self.ctx.screen.use()
        self.ctx.viewport = (0, 0, w, h)
        self.ctx.clear(0.0, 0.0, 0.0, 1.0)
        if self.texture is not None:
            self.ctx.viewport = placement(self.texture.size, (w, h), self.scaling)
            self.texture.use(0)
            self.vao.render(vertices=3)
        g.swap_buffers(self.win)

    def close(self):
        try:
            self.glfw.make_context_current(self.win)
            self.receiver.releaseReceiver()
            for obj in (self.texture, self.vao, self.program):
                if obj is not None:
                    obj.release()
            self.ctx.release()
        finally:
            with GLFW_LOCK:
                self.glfw.destroy_window(self.win)     # which leaves no context current


def _toggle_key(glfw, on_toggle, on_blackout=None):
    """A GLFW key callback for the table's (keys.py) outputs_toggle (Ctrl+Shift+D, Resolume's
    "disable outputs"), which calls on_toggle, and blackout (Ctrl+Shift+B), on_blackout."""
    def on_key(window, key, scancode, action, mods):
        if action != glfw.PRESS:
            return
        if keys.glfw_matches("outputs_toggle", glfw, key, mods):
            on_toggle()
        elif on_blackout is not None and keys.glfw_matches("blackout", glfw, key, mods):
            on_blackout()
    return on_key


def _hide_from_taskbar(hwnd):
    """A tool window: not in the taskbar or Alt+Tab."""
    import ctypes
    GWL_EXSTYLE, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = -20, 0x80, 0x40000
    user32 = ctypes.windll.user32
    style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)


def _app_display_devices(exclude):
    """The displays (devices, as \\\\.\\DISPLAY1) this process's own visible top-level windows are
    on, other than the windows (handles) in `exclude`."""
    return {device for hwnd, device in _app_windows().items() if hwnd not in exclude}


def _monitor_ids():
    """{a monitor's device name (as \\\\.\\DISPLAY1\\Monitor0): which monitor it is, its model and the
    connector it is on (its interface path)}. The device name alone doesn't say: Windows can give it
    to another monitor when one is unplugged, and duplicated displays share their display's."""
    import ctypes
    from ctypes import wintypes

    class Device(ctypes.Structure):             # DISPLAY_DEVICEW
        _fields_ = [("cb", wintypes.DWORD), ("name", wintypes.WCHAR * 32), ("text", wintypes.WCHAR * 128),
                    ("flags", wintypes.DWORD), ("id", wintypes.WCHAR * 128), ("key", wintypes.WCHAR * 128)]

    def each(of, flags):
        n = 0
        while True:
            d = Device(cb=ctypes.sizeof(Device))
            if not user32.EnumDisplayDevicesW(of, n, ctypes.byref(d), flags):
                return
            yield d
            n += 1
    user32 = ctypes.windll.user32
    INTERFACE_NAME = 1                          # EDD_GET_DEVICE_INTERFACE_NAME
    return {m.name: m.id for adapter in each(None, 0) for m in each(adapter.name, INTERFACE_NAME) if m.id}


_USER32 = None


def _user32():
    """user32's calls that _app_windows makes, through ctypes.PyDLL: they keep the GIL. Through
    ctypes.windll each call (and each EnumWindows callback, one per top-level window of every
    process: hundreds) hands the GIL to any other thread that wants it and waits up to the switch
    interval (5 ms) to get it back, so with another thread busy in Python one listing took
    seconds, not a millisecond.
    None of these calls sends a message to a window, so holding the GIL can't wait on another
    thread: a hung window's owner never blocks them."""
    global _USER32
    if _USER32 is None:
        import ctypes
        from ctypes import wintypes
        u = ctypes.PyDLL("user32")
        u.each = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u.EnumWindows.argtypes, u.EnumWindows.restype = [u.each, wintypes.LPARAM], wintypes.BOOL
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowThreadProcessId.restype = wintypes.DWORD
        u.IsWindowVisible.argtypes, u.IsWindowVisible.restype = [wintypes.HWND], wintypes.BOOL
        u.MonitorFromWindow.argtypes, u.MonitorFromWindow.restype = [wintypes.HWND, wintypes.DWORD], wintypes.HMONITOR
        u.GetMonitorInfoW.argtypes, u.GetMonitorInfoW.restype = [wintypes.HMONITOR, ctypes.c_void_p], wintypes.BOOL
        _USER32 = u
    return _USER32


def _app_windows():
    """{handle: device (as \\\\.\\DISPLAY1)} of this process's own visible top-level windows."""
    import ctypes
    from ctypes import wintypes
    user32 = _user32()

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                    ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]

    pid, found = os.getpid(), {}
    MONITOR_DEFAULTTONEAREST = 2
    owner, info = wintypes.DWORD(), MONITORINFOEXW()

    def each(hwnd, _):
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(hwnd):
            info.cbSize = ctypes.sizeof(info)
            if user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), ctypes.byref(info)):
                found[hwnd] = info.szDevice
        return True

    user32.EnumWindows(user32.each(each), 0)
    return found
