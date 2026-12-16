"""Magic Moire Studio - pick two patterns, tune them, preview live, render a looping MOV.

Run:  python moire_studio.py   (or MagicMoireStudio.exe / Magic Moire Studio.app) - opens http://127.0.0.1:8765
Build: Windows -> build_windows.bat     macOS -> ./build_mac.sh     (see README.md)

Live output: Spout on Windows, Syphon on macOS (live_output.py).
Rendering pipes frames to ffmpeg (next to the app, bundled, or on PATH). Codecs:
  hap      - HAP / HAP Alpha (.mov), plays natively in Resolume
  prores   - ProRes 4444 with alpha (.mov)
"""
import io
import ipaddress
import json
import math
import os
import socket
import socketserver
import subprocess
import sys
import threading
import time
import webbrowser
from fractions import Fraction
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs
from urllib.parse import urlparse

import numpy as np
from PIL import Image

FROZEN = getattr(sys, "frozen", False)
# Bundled files (index.html) live in _MEIPASS when built with PyInstaller.
HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
APP_DIR = os.path.dirname(sys.executable if FROZEN else os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", 8765))
IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"
WINDOWED = sys.stdout is None  # windowed app builds have no console: output goes to log.txt
if WINDOWED:
    sys.stdout = sys.stderr = open(os.devnull, "w")


def _pictures_dir():
    if not IS_WIN:
        return os.path.join(os.path.expanduser("~"), "Pictures")
    try:
        import ctypes
        import uuid
        fid = uuid.UUID("{33E28130-4E1E-4676-835A-98395C3BC3BB}")  # FOLDERID_Pictures
        guid = (ctypes.c_byte * 16).from_buffer_copy(fid.bytes_le)
        p = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(p)) == 0:
            path = p.value
            ctypes.windll.ole32.CoTaskMemFree(p)
            return path
    except Exception:
        pass
    return os.path.join(os.path.expanduser("~"), "Pictures")


DEFAULT_RENDER_DIR = os.environ.get("MOIRE_RENDER_DIR") or os.path.join(_pictures_dir(), "DiffPatterns", "Renders")


def render_dir():
    """Where renders go: the folder chosen in the page (#6), else the default."""
    chosen = settings.data.get("render_dir", "").strip()
    return os.path.expanduser(chosen) if chosen else DEFAULT_RENDER_DIR


def choose_folder(start):
    """Asks for a folder with the system's own dialog. Returns its path, or "" if cancelled."""
    if IS_WIN:
        ps = ("Add-Type -AssemblyName System.Windows.Forms;"
              "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
              "$d.Description = 'Folder for Magic Moire Studio renders';"
              "$d.SelectedPath = $env:MOIRE_START;"
              "$o = New-Object System.Windows.Forms.Form -Property @{TopMost=$true};"
              "if ($d.ShowDialog($o) -eq 'OK') { [Console]::Out.Write($d.SelectedPath) }")
        cmd = ["powershell", "-NoProfile", "-STA", "-Command", ps]
        flags = subprocess.CREATE_NO_WINDOW
    elif IS_MAC:
        cmd = ["osascript", "-e", 'set here to (POSIX file (system attribute "MOIRE_START")) as alias',
               "-e", 'POSIX path of (choose folder with prompt "Folder for Magic Moire Studio renders"'
                     " default location here)"]
        flags = 0
    else:
        cmd = ["zenity", "--file-selection", "--directory", "--filename", start + "/"]
        flags = 0
    env = dict(os.environ, MOIRE_START=start if os.path.isdir(start) else os.path.expanduser("~"))
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, env=env, creationflags=flags, timeout=600)
    except (OSError, subprocess.TimeoutExpired):
        raise RuntimeError("No folder dialog is available here: type the folder's path instead.")
    return r.stdout.strip().rstrip("/") if r.returncode == 0 else ""


def _find_ffmpeg():
    # Order: beside the app, bundled inside the app, PATH, then common Mac
    # install locations (apps started from Finder don't see the shell PATH).
    exe = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    candidates = [os.path.join(APP_DIR, exe), os.path.join(HERE, exe)]
    import shutil
    found = shutil.which("ffmpeg")
    if found:
        candidates.append(found)
    candidates += ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/opt/local/bin/ffmpeg"]
    for c in candidates:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


FFMPEG = _find_ffmpeg()

# ---------------------------------------------------------------- patterns ---
# Every pattern is centred on the image centre and defined so that it maps onto
# itself under rotation by `sym` degrees (0 = any angle, i.e. fully circular).
# "count" patterns have sym = 360 / count.
PATTERNS = {
    "lines":              {"label": "Parallel lines",         "sym": 180},
    "wavy_lines":         {"label": "Wavy lines",             "sym": 180},
    "circles":            {"label": "Concentric circles",     "sym": 0},
    "zone_plate":         {"label": "Zone plate",             "sym": 0},
    "radial":             {"label": "Radial lines",           "count": 36},
    "spiral":             {"label": "Spiral",                 "count": 1},
    "log_spiral":         {"label": "Log spiral",             "count": 5},
    "polar_grid":         {"label": "Polar grid",             "count": 24},
    "square_grid":        {"label": "Square grid",            "sym": 90},
    "triangle_grid":      {"label": "Triangle grid",          "sym": 60},
    "checkerboard":       {"label": "Checkerboard",           "sym": 90},
    "dots_square":        {"label": "Dot grid (square)",      "sym": 90},
    "dots_hex":           {"label": "Dot grid (hex)",         "sym": 60},
    "concentric_squares": {"label": "Concentric squares",     "sym": 90},
    "concentric_diamonds": {"label": "Concentric diamonds",   "sym": 90},
    "concentric_hexagons": {"label": "Concentric hexagons",   "sym": 60},
    "hyperbolic":         {"label": "Hyperbolic (x*y)",       "sym": 90},
}


def symmetry(kind, count):
    info = PATTERNS[kind]
    if "count" in info:
        return Fraction(360, max(1, int(count)))
    return Fraction(info["sym"])


def _wrapped(d):
    return (d + 0.5) % 1.0 - 0.5


def stripes(p, duty):
    """Anti-aliased coverage of bands where frac(p) is within duty of 0."""
    gx = np.empty_like(p)
    gy = np.empty_like(p)
    dx = _wrapped(np.diff(p, axis=1))
    dy = _wrapped(np.diff(p, axis=0))
    gx[:, 1:-1] = (dx[:, 1:] + dx[:, :-1]) * 0.5
    gx[:, 0], gx[:, -1] = dx[:, 0], dx[:, -1]
    gy[1:-1] = (dy[1:] + dy[:-1]) * 0.5
    gy[0], gy[-1] = dy[0], dy[-1]
    w = np.clip(np.hypot(gx, gy), 1e-6, 0.5)
    dist = np.abs(((p + 0.5) % 1.0) - 0.5)  # band centred on integer phase
    return np.clip((duty / 2 - dist) / w + 0.5, 0.0, 1.0)


def over(a, b):
    return a + b - a * b


def render_pattern(kind, size, period, duty, count, ref, zoom=1.0, bend=1.0):
    """Alpha (float32 0..1) of a size x size image, pattern centred.

    period: px per cycle.  ref: the output frame size at this scale (used by
    patterns whose shape depends on the frame, e.g. zone plate). zoom: the whole
    pattern scaled about its centre (2 = twice as big). bend: the spirals' curl,
    -1..1 (blend.curl_at)."""
    c = (size - 1) / 2
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    x = (x - c) / zoom
    y = (y - c) / zoom
    P = float(period)
    n = max(1, int(count))
    r = np.hypot(x, y)
    th = np.arctan2(y, x)
    tau = 2 * np.pi

    def rot(deg):
        a = np.deg2rad(deg)
        return x * np.cos(a) + y * np.sin(a)

    if kind == "lines":
        return stripes(x / P, duty)
    if kind == "wavy_lines":
        return stripes((y + P * 1.5 * np.sin(x / (P * 4))) / P, duty)
    if kind == "circles":
        return stripes(r / P, duty)
    if kind == "zone_plate":
        return stripes(r * r / (P * ref), duty)
    if kind == "radial":
        return stripes(th / tau * n, duty)
    if kind == "spiral":
        return stripes(bend * r / P - n * th / tau, duty)
    if kind == "log_spiral":
        return stripes(bend * np.log(r + 1) * (ref / (8 * P)) - n * th / tau, duty)
    if kind == "polar_grid":
        return over(stripes(r / P, duty * 0.5), stripes(th / tau * n, duty * 0.5))
    if kind == "square_grid":
        return over(stripes(x / P, duty * 0.5), stripes(y / P, duty * 0.5))
    if kind == "triangle_grid":
        a = stripes(rot(0) / P, duty * 0.4)
        for d in (60, 120):
            a = over(a, stripes(rot(d) / P, duty * 0.4))
        return a
    if kind == "checkerboard":
        a, b = stripes(x / P, 0.5), stripes(y / P, 0.5)
        return a + b - 2 * a * b
    if kind == "dots_square":
        fx = ((x / P + 0.5) % 1 - 0.5) * P
        fy = ((y / P + 0.5) % 1 - 0.5) * P
        return np.clip((duty * 0.5 * P - np.hypot(fx, fy)) * zoom + 0.5, 0, 1)   # edge in output px
    if kind == "dots_hex":
        h = P * np.sqrt(3)
        d1 = np.hypot(((x / P + 0.5) % 1 - 0.5) * P, ((y / h + 0.5) % 1 - 0.5) * h)
        d2 = np.hypot(((x / P) % 1 - 0.5) * P, ((y / h) % 1 - 0.5) * h)
        return np.clip((duty * 0.5 * P - np.minimum(d1, d2)) * zoom + 0.5, 0, 1)
    if kind == "concentric_squares":
        return stripes(np.maximum(np.abs(x), np.abs(y)) / P, duty)
    if kind == "concentric_diamonds":
        return stripes((np.abs(x) + np.abs(y)) / P, duty)
    if kind == "concentric_hexagons":
        m = np.maximum.reduce([np.abs(rot(d)) for d in (0, 60, 120)])
        return stripes(m / P, duty)
    if kind == "hyperbolic":
        return stripes(x * y / (P * ref / 8), duty)
    raise ValueError("unknown pattern " + kind)


_cache = {}
_cache_lock = threading.Lock()


def pattern_u8(kind, size, period, duty, count, ref, zoom=1.0, bend=1.0):
    key = (kind, size, round(period, 3), round(duty, 4), int(count), round(ref, 3), round(zoom, 4), round(bend, 4))
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    a = (render_pattern(kind, size, period, duty, count, ref, zoom, bend) * 255 + 0.5).astype(np.uint8)
    with _cache_lock:
        if len(_cache) > 6:
            _cache.pop(next(iter(_cache)))
        _cache[key] = a
    return a


# -------------------------------------------------------------- loop math ---
def _lcm_frac(a, b):
    return Fraction(math.lcm(a.numerator, b.numerator), math.gcd(a.denominator, b.denominator))


def loop_seconds(layers):
    """Smallest T>0 where every spinning layer is back to an identical look."""
    T = None
    parts = []
    for i, L in enumerate(layers):
        if i > 0 and not L.get("on", True):   # a hidden layer doesn't affect the loop
            parts.append(None)
            continue
        speed = Fraction(str(L["spin"])).limit_denominator(1000)
        sym = symmetry(L["kind"], L.get("count", 1))
        if speed == 0 or sym == 0:
            parts.append(None)
            continue
        Ti = sym / abs(speed)
        parts.append(float(Ti))
        T = Ti if T is None else _lcm_frac(T, Ti)
    return (float(T) if T is not None else None), parts


# ------------------------------------------------------------------ render ---
job = {"state": "idle", "progress": 0, "message": "", "output": None}
job_lock = threading.Lock()
cancel_flag = threading.Event()


def layer_canvas(L, width, height):
    """A square pattern image big enough to cover the width x height frame at any
    rotation and offset (it reaches the frame's far corner)."""
    ox, oy = int(round(L.get("x", 0))), int(round(L.get("y", 0)))
    reach = math.hypot(width / 2 + abs(ox), height / 2 + abs(oy))
    big = int(math.ceil(reach * 2)) + 4
    if (big - width) % 2:       # same odd/even as the frame, so unrotated frames sample pixel centres exactly
        big += 1
    # ref (the frame scale for zone plate etc.) is the long side, so a 1920x1080
    # frame matches the middle of a 1920x1920 one.
    a = pattern_u8(L["kind"], big, L["period"], L["duty"], L.get("count", 1), max(width, height),
                   float(L.get("zoom", 1)), curl_at(L, max(width, height)))
    return Image.fromarray(a, "L"), big, ox, oy


def layer_frame(img, big, ox, oy, width, height, angle):
    """The width x height frame of a layer_canvas image, turned `angle` degrees clockwise.

    One affine resample (the same mapping as the GPU shader), so the pattern stays
    exactly centred whether or not width and height are odd."""
    a = math.radians(angle)
    c, s = math.cos(a), math.sin(a)
    x0, y0 = -width / 2 - ox, -height / 2 - oy        # frame's top-left, relative to the layer centre
    data = (c, s, c * x0 + s * y0 + big / 2, -s, c, -s * x0 + c * y0 + big / 2)
    out = img.transform((width, height), Image.Transform.AFFINE, data, resample=Image.Resampling.BICUBIC)
    return np.asarray(out, np.float32) / 255.0


def active_layers(layers):
    """Layer A always; later layers only when switched on."""
    return [L for i, L in enumerate(layers) if i == 0 or L.get("on", True)]


def render_frame(layers, canvases, width, height, t, mode, background="transparent"):
    """One coloured frame at time t: uint8 RGBA (transparent) or RGB (opaque background)."""
    fr = []
    for L, (img, big, ox, oy) in zip(layers, canvases):
        ang = float(L.get("angle", 0)) + float(L.get("phase", 0)) + float(L["spin"]) * t
        fr.append(np.clip(layer_frame(img, big, ox, oy, width, height, ang), 0, 1))
    col_b = layers[1].get("color") if len(layers) > 1 else None
    return blend_np(fr[0], fr[1] if len(fr) > 1 else None, layers[0].get("color"), col_b, mode, background)


def _unique_path(base, ext):
    """render_dir()/base.ext, adding _2, _3... rather than overwriting."""
    out, n = os.path.join(render_dir(), base + ext), 2
    while os.path.exists(out):
        out = os.path.join(render_dir(), f"{base}_{n}{ext}")
        n += 1
    return out


def _base_name(layers):
    kinds = "_".join(L["kind"] for L in layers)
    return f"moire_{kinds}_{time.strftime('%Y%m%d_%H%M%S')}"


def canvas_size(params, multiple=1):
    """(width, height) of the output, rounded down to `multiple` (HAP needs 4, ProRes 2)."""
    return tuple(max(64, int(params[k])) // multiple * multiple for k in ("width", "height"))


# Renders round width and height down to these multiples; live output always uses 4.
ROUND_TO = {"hap": 4, "prores": 2, "png": 1, "live": 4}
CODEC_NAMES = {"hap": "HAP", "prores": "ProRes", "png": "PNG sequence"}


def export_png(params, t):
    """Save the frame at time t as a PNG. Returns its path."""
    width, height = canvas_size(params)
    layers = active_layers(params["layers"])
    T, _ = loop_seconds(params["layers"])
    if T:
        t = float(t) % T          # same point in the loop the preview shows
    canv = [layer_canvas(L, width, height) for L in layers]
    img = render_frame(layers, canv, width, height, float(t), params.get("mode", "alpha"),
                       params.get("background", "transparent"))
    os.makedirs(render_dir(), exist_ok=True)
    out = _unique_path(_base_name(layers) + f"_t{float(t):.2f}s", ".png")
    Image.fromarray(img, "RGBA" if img.shape[2] == 4 else "RGB").save(out, optimize=True)
    return out


def run_render(params):
    try:
        codec = params.get("codec", "hap")
        width, height = canvas_size(params, ROUND_TO.get(codec, 4))
        rounded = (width, height) != canvas_size(params)
        if not FFMPEG:
            raise RuntimeError("ffmpeg not found. Put ffmpeg.exe next to MagicMoireStudio.exe or add it to PATH.")
        fps = float(params["fps"])
        layers = active_layers(params["layers"])
        mode = params.get("mode", "alpha")
        bg = params.get("background", "transparent")
        if params.get("duration_mode") == "loop":
            T, _ = loop_seconds(layers)
            if T is None:
                raise ValueError("Nothing spins, so there is no loop. Use a fixed duration.")
            if T > float(params.get("max_loop", 120)):
                raise ValueError(f"Loop is {T:.1f}s, longer than the {params.get('max_loop')}s limit.")
        else:
            T = float(params["duration"])
        nframes = max(1, round(T * fps))

        os.makedirs(render_dir(), exist_ok=True)
        alpha = not opaque(bg)          # any see-through background keeps an alpha channel
        if codec == "png":   # numbered PNG frames in a folder of their own
            out = _unique_path(_base_name(layers), "")
            os.makedirs(out)
            target = os.path.join(out, "frame_%05d.png")
            venc = ["-c:v", "png", "-pix_fmt", "rgba" if alpha else "rgb24"]
        else:
            out = _unique_path(_base_name(layers), ".mov")
            target = out
        name = os.path.basename(out)

        if codec == "png":
            pass
        elif codec == "prores":
            venc = ["-c:v", "prores_ks", "-profile:v", "4444" if alpha else "3",
                    "-pix_fmt", "yuva444p10le" if alpha else "yuv422p10le", "-vendor", "apl0"]
        else:
            venc = ["-c:v", "hap", "-format", "hap_alpha" if alpha else "hap", "-chunks", "4"]
        cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
               "-f", "rawvideo", "-pix_fmt", "rgba" if alpha else "rgb24",
               "-s", f"{width}x{height}", "-r", f"{fps}", "-i", "-",
               *venc, target]

        with job_lock:
            job.update(state="preparing", progress=0, message="Rendering pattern layers…", output=None)
        canv = [layer_canvas(L, width, height) for L in layers]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        t0 = time.time()
        for i in range(nframes):
            if cancel_flag.is_set():
                proc.stdin.close()
                proc.kill()
                proc.wait()
                if codec == "png":
                    import shutil
                    shutil.rmtree(out, ignore_errors=True)   # the folder we created
                elif os.path.exists(out):
                    os.remove(out)
                with job_lock:
                    job.update(state="idle", message="Cancelled.")
                return
            t = i * T / nframes  # frame nframes == frame 0, so the loop is seamless
            proc.stdin.write(render_frame(layers, canv, width, height, t, mode, bg).tobytes())
            el = time.time() - t0
            eta = el / (i + 1) * (nframes - i - 1)
            with job_lock:
                job.update(state="rendering", progress=(i + 1) / nframes,
                           message=f"Frame {i + 1}/{nframes} · {T:.2f}s @ {fps:g}fps · ~{eta:.0f}s left")
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed: " + err[-400:])
        dims = f"{width}×{height}"
        if rounded:
            dims += f", rounded to a multiple of {ROUND_TO[codec]} for {CODEC_NAMES[codec]}"
        with job_lock:
            job.update(state="done", progress=1,
                       message=(f"Saved {nframes} PNG frames ({dims}, {T:.2f}s) in folder {name}" if codec == "png"
                                else f"Saved {name} ({dims}, {nframes} frames, {T:.2f}s)"), output=out)
    except Exception as e:  # report to UI
        with job_lock:
            job.update(state="error", message=str(e))


# ------------------------------------------------------------ live output ---
LIVE_BACKEND = "Syphon" if IS_MAC else "Spout"
try:
    from live_output import LiveOutput
    live = LiveOutput(list(PATTERNS), lambda P: canvas_size(P, ROUND_TO["live"]))
    LIVE_ERROR = ""
except Exception as e:  # missing SpoutGL / syphon / OpenGL packages
    live = None
    LIVE_ERROR = f"{LIVE_BACKEND} unavailable: {e}"
server_ref = {}


class Server(ThreadingHTTPServer):
    """Binds without looking up the computer's name, as HTTPServer does (socket.getfqdn): where
    the lookup gets no answer (GitHub's macOS runners) that held start-up past 15 s."""

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def start_render(params):
    """Start a MOV render in the background. Returns an error string or None."""
    with job_lock:
        if job["state"] in ("preparing", "rendering"):
            return "A render is already running."
        job.update(state="preparing", progress=0, message="Starting…", output=None)
    cancel_flag.clear()
    threading.Thread(target=run_render, args=(params,), daemon=True).start()
    return None


# ------------------------------------------------- shared state, OSC, updates ---
import app_window
from app_state import APP_VERSION
from app_state import CHOICES
from app_state import DEFAULT_LAYERS
from app_state import DEFAULT_STATE
from app_state import RANGES
from app_state import Settings
from app_state import StateFile
from app_state import StateStore
from app_state import config_dir
from app_window import launch_mode
from blend import CURL_LABELS
from blend import CURL_SECONDS
from blend import CURLED
from blend import MODE_LABELS
from blend import TRAIL_TURNS
from blend import blend_np
from blend import curl_at
from blend import fragment_shader
from blend import opaque
from osc_control import OscControl
from osc_feedback import OscFeedback
from presets import KINDS
from presets import MissingPreset
from presets import PresetStore
from updater import Updater

settings = Settings()
presets = PresetStore(os.path.join(config_dir(), "presets.json"))
store = StateStore(PATTERNS)
saved_state = StateFile(os.path.join(config_dir(), "state.json"))
feedback = OscFeedback(list(PATTERNS), lambda: store.snapshot()["state"], presets)


def _on_change(st):
    if live:
        live.update(st)
    feedback.on_change(st)
    saved_state.changed(st)


store.on_change = _on_change
saved_state.restore(store)       # pick up where the last session left off (#10)
osc = OscControl(store, PATTERNS, {
    "render": lambda: start_render(store.snapshot()["state"]),
    "cancel": cancel_flag.set,
    "png": lambda: (lambda snap: export_png(snap["state"], snap["state"]["t"]))(store.snapshot()),
}, presets, feedback)
updater = Updater(settings, APP_VERSION, HERE, FROZEN, f"MagicMoireStudio/{APP_VERSION}")


def configure_feedback(s):
    feedback.configure(enabled=s["osc_feedback"], host=s["osc_feedback_host"], port=s["osc_feedback_port"],
                       reply_to_sender=s["osc_feedback_reply"], echo=s["osc_feedback_echo"])


def apply_settings(patch):
    old = dict(settings.data)
    new = settings.update(patch)
    fb_keys = [k for k in new if k.startswith("osc_feedback")]
    if any(new[k] != old[k] for k in fb_keys):
        configure_feedback(new)
        feedback.sync()                  # a new or changed target catches up at once
    if (new["osc_enabled"], new["osc_port"]) != (old["osc_enabled"], old["osc_port"]) or not osc.port:
        if new["osc_enabled"]:
            osc.start(new["osc_port"])
        else:
            osc.stop()
    if new["update_source"] != old["update_source"] and new["update_source"]:
        updater.check_async()
    return new


# ------------------------------------------------------------------ server ---
# Another device on the network (a phone, an iPad) can open the page and control the app once
# remote_control is on. These stay with the computer running the app: settings (the update source
# and renders folder among them), installing updates, the folder dialogs, and quitting.
LOCAL_ONLY = {"/api/settings", "/api/update/check", "/api/update/install", "/api/choose_folder",
              "/api/open_folder", "/api/quit"}


def network_addresses():
    """This computer's IPv4 addresses on its networks, the one with the default route first."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))     # picks the outgoing interface; sends nothing
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    ips = [ipaddress.ip_address(a) for a in dict.fromkeys(found)]
    return [str(ip) for ip in ips if not (ip.is_loopback or ip.is_link_local)]


def remote_urls():
    port = server_ref["srv"].server_address[1] if "srv" in server_ref else PORT
    return [f"http://{a}:{port}/" for a in network_addresses()]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _local(self):
        return ipaddress.ip_address(self.client_address[0]).is_loopback

    def _refused(self, path):
        """True when this is another device's request that isn't allowed; it has been refused."""
        if self._local():
            return False
        if not settings.data["remote_control"]:
            msg = "Control from other devices is off. Turn it on in Magic Moire Studio on the computer."
        elif path in LOCAL_ONLY:
            msg = "Only the computer running Magic Moire Studio can do that."
        else:
            return False
        if path.startswith("/api/"):
            self._json({"error": msg}, 403)
            return True
        page = f"<!doctype html><meta name=viewport content='width=device-width'><p style='font:16px system-ui;padding:24px'>{msg}</p>"
        self._send(403, page.encode(), "text/html; charset=utf-8")
        return True

    def _send(self, code, body, ctype, headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if self._refused(u.path):
            return
        if u.path in ("/", "/view"):         # /view: the same page showing only the picture
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if u.path == "/api/patterns":
            return self._json(PATTERNS)
        if u.path == "/api/pattern.png":
            a = pattern_u8(q["kind"], int(q["size"]), float(q["period"]), float(q["duty"]),
                           int(q.get("count", 1)), float(q["ref"]))
            rgba = np.zeros(a.shape + (4,), np.uint8)
            rgba[..., 3] = a
            buf = io.BytesIO()
            Image.fromarray(rgba, "RGBA").save(buf, "PNG", compress_level=1)
            return self._send(200, buf.getvalue(), "image/png")
        if u.path == "/api/config":
            return self._json({"version": APP_VERSION, "defaults": DEFAULT_LAYERS, "ranges": RANGES,
                               "choices": CHOICES, "backend": LIVE_BACKEND, "settings": settings.data,
                               "platform": sys.platform, "mode_labels": MODE_LABELS, "app_dir": HERE,
                               "round_to": ROUND_TO, "codec_names": CODEC_NAMES,
                               "render_dir": render_dir(), "default_render_dir": DEFAULT_RENDER_DIR,
                               "curls": CURL_LABELS, "curl_seconds": CURL_SECONDS, "curled": CURLED,
                               "trail_turns": TRAIL_TURNS, "local": self._local(),
                               "remote_urls": remote_urls(),
                               "look_defaults": {k: DEFAULT_STATE[k] for k in ("mode", "background")}})
        if u.path == "/api/shader":
            return self._send(200, fragment_shader(webgl=True).encode(), "text/plain; charset=utf-8")
        if u.path == "/api/state":
            v = int(q.get("v", -1))
            return self._json(store.snapshot() if v < 0 else store.wait(v))
        if u.path == "/api/osc":
            return self._json(osc.status())
        if u.path == "/api/update":
            return self._json(updater.status())
        if u.path == "/api/live":
            st = dict(live.status) if live else {"running": False, "error": LIVE_ERROR,
                                                  "backend": LIVE_BACKEND}
            return self._json(st)
        if u.path == "/api/presets":
            return self._json({k: presets.names(k) for k in KINDS})
        if u.path == "/api/presets/export":
            fname = f"magic_moire_presets_{time.strftime('%Y%m%d_%H%M%S')}.json"
            return self._send(200, json.dumps(presets.export(), indent=2).encode(), "application/json",
                              {"Content-Disposition": f'attachment; filename="{fname}"'})
        if u.path == "/api/status":
            with job_lock:
                return self._json(dict(job))
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        u = urlparse(self.path)
        if self._refused(u.path):
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if u.path == "/api/loop":
            T, parts = loop_seconds(body["layers"])
            return self._json({"seconds": T, "layers": parts})
        if u.path == "/api/render":
            err = start_render(body)
            return self._json({"error": err}, 409) if err else self._json({"ok": True})
        if u.path == "/api/png":
            try:
                st = body.get("state") or store.snapshot()["state"]     # default: the app's current state
                path = export_png(st, float(body.get("t", st.get("t", 0))))
            except Exception as e:
                return self._json({"error": f"PNG export failed: {e}"}, 500)
            return self._json({"ok": True, "path": path, "name": os.path.basename(path)})
        if u.path == "/api/state":
            if body.get("state", {}).get("enabled") and not live:
                return self._json({"error": LIVE_ERROR}, 503)
            snap = store.apply(body.get("state", {}), str(body.get("client", "web")), bool(body.get("sync")))
            return self._json({"v": snap["v"]})
        if u.path == "/api/settings":
            return self._json({"settings": apply_settings(body), "osc": osc.status(),
                               "render_dir": render_dir()})
        if u.path == "/api/update/check":
            updater.check_async()
            return self._json({"ok": True})
        if u.path == "/api/update/install":
            try:
                updater.install_async(lambda: threading.Thread(
                    target=server_ref["srv"].shutdown, daemon=True).start())
            except RuntimeError as e:
                return self._json({"error": str(e)}, 400)
            return self._json({"ok": True})
        if u.path == "/api/cancel":
            cancel_flag.set()
            return self._json({"ok": True})
        if u.path == "/api/choose_folder":
            try:
                return self._json({"path": choose_folder(render_dir())})
            except RuntimeError as e:
                return self._json({"error": str(e)}, 501)
        if u.path == "/api/open_folder":
            os.makedirs(render_dir(), exist_ok=True)
            if IS_WIN:
                os.startfile(render_dir())
            else:
                subprocess.Popen(["open" if IS_MAC else "xdg-open", render_dir()])
            return self._json({"ok": True})
        if u.path == "/api/presets/save":
            presets.save(body["kind"], body["name"], store.snapshot()["state"])
            feedback.presets_changed()
            return self._json({k: presets.names(k) for k in KINDS})
        if u.path == "/api/presets/delete":
            presets.delete(body["kind"], body["name"])
            feedback.presets_changed()
            return self._json({k: presets.names(k) for k in KINDS})
        if u.path == "/api/presets/import":
            added = presets.import_(body)
            feedback.presets_changed()
            return self._json({"added": added})
        if u.path == "/api/presets/recall":
            try:
                patch = presets.recall(body["kind"], body["name"], body.get("target", "both"), body.get("source"))
            except MissingPreset as e:
                return self._json({"error": str(e)}, 404)
            store.apply(patch, str(body.get("client", "preset")))
            return self._json({"ok": True})
        if u.path == "/api/quit":
            self._json({"ok": True})
            cancel_flag.set()
            threading.Thread(target=server_ref["srv"].shutdown, daemon=True).start()
            return
        self._send(404, b"not found", "text/plain")


if __name__ == "__main__":
    if WINDOWED:  # what a console would have shown, for when something goes wrong
        try:
            sys.stdout = sys.stderr = open(os.path.join(config_dir(), "log.txt"), "w", encoding="utf-8", buffering=1)
        except OSError:
            pass
    # --self-test: open the app window, check the page started in it (menus, panes, WebGL), write
    # self-test.json in the settings folder, and exit 0 (works), 2 (no WebGL) or 1 (doesn't work).
    # release.ps1 runs it on the built exe, and the Mac release workflow on the built app.
    SELF_TEST = "--self-test" in sys.argv
    Updater.cleanup_old()
    configure_feedback(settings.data)
    if settings.data["osc_enabled"] and not SELF_TEST:
        osc.start(settings.data["osc_port"])
    if settings.data["check_updates"] and settings.data["update_source"] and not SELF_TEST:
        updater.check_async()
    srv = None
    for port in range(PORT, PORT + 20):  # skip ports in use (e.g. a second copy)
        try:
            # every interface, so other devices can reach the page once remote_control is on
            srv = Server(("0.0.0.0", port), Handler)
            break
        except OSError:
            continue
    if srv is None:
        sys.exit("No free port found.")
    server_ref["srv"] = srv
    url = f"http://127.0.0.1:{port}"
    print(f"Magic Moire Studio running at {url}  (Ctrl+C to stop)", flush=True)
    print(f"Renders go to {render_dir()}")
    print(f"ffmpeg: {FFMPEG or 'NOT FOUND - rendering will fail'}")
    print(f"Magic Moire Studio {APP_VERSION}, serving {HERE}")
    print(f"Live output: {LIVE_BACKEND}" + (f" ({LIVE_ERROR})" if LIVE_ERROR else ""))
    print("OSC: " + (f"UDP port {osc.port}" if osc.port else (osc.error or "off")))
    mode = "window" if SELF_TEST else launch_mode(sys.argv, os.environ, settings.data["open_in_browser"])
    report = {} if SELF_TEST else None
    print("Close the app window, or use Quit in the page, to quit." if mode == "window" else
          "Use the Quit button in the page, or close this window, to quit.", flush=True)
    stopped = threading.Event()

    def serve():
        try:
            srv.serve_forever()
        finally:
            stopped.set()

    def stop():  # from another thread than serve(): shutdown() waits for serve_forever to end
        threading.Thread(target=srv.shutdown, daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    try:
        if mode == "window" and app_window.run(url, stopped, stop, config_dir(), report):
            srv.shutdown()
        elif SELF_TEST:
            report["error"] = "no app window"
        else:
            if mode != "none":
                threading.Timer(0.5, lambda: webbrowser.open(url)).start()
            while not stopped.wait(0.5):  # a timeout, so Ctrl+C still works
                pass
    except KeyboardInterrupt:
        pass
    finally:
        cancel_flag.set()
        osc.stop()
        feedback.close()
        saved_state.flush()
        if live:
            live.stop()
        if updater.restart_exe:  # a new version was installed: start it
            # A PyInstaller one-file app must not pass its own runtime variables to
            # the new copy, or the new copy tries to reuse our temp folder.
            env = {k: v for k, v in os.environ.items() if not k.startswith(("_PYI", "_MEI"))}
            env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
            flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            subprocess.Popen([updater.restart_exe], creationflags=flags, close_fds=True, env=env,
                             cwd=os.path.dirname(updater.restart_exe))
    if SELF_TEST:
        sys.exit(app_window.write_report(report, os.path.join(config_dir(), "self-test.json")))
