"""Shared state for Magic Moire Studio: one source of truth for the browser page,
OSC control and the live (Spout/Syphon) output, plus persistent settings."""
import copy
import json
import os
import sys
import threading
import time

from blend import CURLS
from blend import MODES
from blend import background_color
from blend import bend_at
from blend import curl_target
from blend import layer_turn
from blend import mode_name
from blend import parse_color

APP_VERSION = "1.6.0"
REPO = "scoobiekw/MagicMoireStudio"
DEFAULT_UPDATE_SOURCE = f"github:{REPO}"

DEFAULT_LAYERS = [
    {"kind": "radial", "period": 84, "duty": 0.5, "count": 36, "spin": 4, "angle": 0, "x": 0, "y": 0, "on": True, "color": "#000000",
     "zoom": 1, "curl": "spin"},
    {"kind": "radial", "period": 84, "duty": 0.5, "count": 36, "spin": -6, "angle": 0, "x": 120, "y": 0, "on": True, "color": "#000000",
     "zoom": 1, "curl": "spin"},
]

DEFAULT_STATE = {
    "layers": DEFAULT_LAYERS,
    "mode": "alpha", "background": "#00000000", "codec": "hap",
    "width": 2160, "height": 2160, "fps": 30, "duration_mode": "loop", "duration": 10, "max_loop": 120,
    "enabled": False, "name": "Magic Moire Studio", "flip": False,
    "playing": True, "t": 0.0,
}

# Slider ranges, shared with the page and used for OSC ".../norm" (0..1) messages.
# x / y are for the default canvas; layer_ranges() gives them for the current one.
RANGES = {
    "period": (6, 600), "duty": (0.05, 0.95), "count": (1, 180), "spin": (-90, 90),
    "angle": (-180, 180), "x": (-1080, 1080), "y": (-1080, 1080), "zoom": (0.1, 10),
}
MAX_SIDE = 8192
CHOICES = {
    "mode": MODES,
    "codec": ["hap", "prores", "png"],
    "duration_mode": ["loop", "fixed"],
}
# A layer's keys that belong to the running clock, not to the look: kept out of saved state
# and presets (phase: StateStore._fold; bend*: StateStore._curl).
LIVE_KEYS = ("phase", "bend", "bend_t", "bend_to")
LAYER_KEYS = ("kind", "period", "duty", "count", "spin", "angle", "x", "y", "on", "color", "zoom", "curl")


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def layer_ranges(state):
    """RANGES for this state: offsets reach from the centre to the canvas edge."""
    return dict(RANGES, x=(-state["width"] / 2, state["width"] / 2), y=(-state["height"] / 2, state["height"] / 2))


class StateStore:
    """Thread-safe state with a version counter that clients can long-poll."""

    def __init__(self, patterns, on_change=None):
        self.patterns = patterns
        self.on_change = on_change
        self.cond = threading.Condition()
        self.data = copy.deepcopy(DEFAULT_STATE)
        self.version = 0
        self.source = ""
        self.time_version = 0          # bumps when play/pause/time is set
        self._t_base = 0.0
        self._wall = time.perf_counter()

    # play clock ------------------------------------------------------------
    def _now(self):
        if self.data["playing"]:
            return self._t_base + (time.perf_counter() - self._wall)
        return self._t_base

    def snapshot(self):
        with self.cond:
            return self._snapshot()

    def _snapshot(self):
        s = copy.deepcopy(self.data)
        s["t"] = self._now()
        return {"v": self.version, "source": self.source, "time_v": self.time_version, "state": s}

    # updates ---------------------------------------------------------------
    def apply(self, patch, source, sync=False):
        """Merge a (partial) state. `layers` may be a list or {index: {...}}."""
        with self.cond:
            d = self.data
            t_before = self._now()
            before = self._motion(t_before)
            curls = [(bend_at(L, t_before), float(L.get("bend_to", curl_target(L)))) for L in d["layers"]]
            if "size" in patch:                 # square shorthand (OSC /moire/size, old presets)
                patch = {"width": patch["size"], "height": patch["size"], **patch}
            canvas_changed = False
            for k in ("width", "height"):
                if k in patch:
                    try:
                        v = int(_clamp(float(patch[k]), 64, MAX_SIDE))
                    except (TypeError, ValueError):
                        continue
                    canvas_changed |= v != d[k]
                    d[k] = v
            ranges = layer_ranges(d)
            if canvas_changed:                  # keep offsets on the (smaller) canvas
                for L in d["layers"]:
                    for k in ("x", "y"):
                        L[k] = _clamp(L[k], *ranges[k])
            layers = patch.get("layers")
            if isinstance(layers, list):
                layers = dict(enumerate(layers))
            for i, lp in (layers or {}).items():
                i = int(i)
                if i not in (0, 1) or not isinstance(lp, dict):
                    continue
                L = d["layers"][i]
                if "kind" in lp and lp["kind"] in self.patterns and lp["kind"] != L["kind"]:
                    L["kind"] = lp["kind"]
                    if "count" not in lp and "count" in self.patterns[L["kind"]]:
                        L["count"] = self.patterns[L["kind"]]["count"]
                if "color" in lp:
                    L["color"] = parse_color(lp["color"], L["color"])
                if lp.get("curl") in CURLS:
                    L["curl"] = lp["curl"]
                if "on" in lp and i > 0:       # layer A is always on
                    L["on"] = bool(lp["on"])
                for k, (lo, hi) in ranges.items():
                    if k in lp:
                        try:
                            v = _clamp(float(lp[k]), lo, hi)
                        except (TypeError, ValueError):
                            continue
                        L[k] = int(round(v)) if k == "count" else round(v, 4)  # OSC floats are 32-bit
            if "mode" in patch:
                patch = dict(patch, mode=mode_name(patch["mode"]))   # accepts old names like "union"
            if "background" in patch and background_color(patch["background"]):
                d["background"] = background_color(patch["background"])   # a colour, or an old name
            for k, opts in CHOICES.items():
                if k in patch and patch[k] in opts:
                    d[k] = patch[k]
            num = {"fps": (1, 120), "duration": (0.1, 3600), "max_loop": (1, 36000)}
            for k, (lo, hi) in num.items():
                if k in patch:
                    try:
                        d[k] = _clamp(float(patch[k]), lo, hi)
                    except (TypeError, ValueError):
                        pass
            for k in ("enabled", "flip"):
                if k in patch:
                    d[k] = bool(patch[k])
            if "name" in patch and str(patch["name"]).strip():
                d["name"] = str(patch["name"]).strip()[:250]
            self._curl(curls, t_before, settle="t" in patch)
            if "t" not in patch:
                self._fold(before, t_before)
            if sync or "t" in patch or "playing" in patch:
                t_now = float(patch["t"]) if "t" in patch else self._now()
                if "playing" in patch:
                    d["playing"] = bool(patch["playing"])
                self._t_base, self._wall = t_now, time.perf_counter()
                self.time_version += 1
                sync = True
            self.version += 1
            self.source = source
            snap = self._snapshot()
            self.cond.notify_all()
        if self.on_change:
            self.on_change(dict(snap["state"], sync=sync))
        return snap

    # Spin changes never jump. Players (the live output, the preview) turn a layer by
    # blend.layer_turn: angle + phase + spin * t (+ a following spiral's lag while its spin
    # eases), with t the running clock, unwrapped (it only wraps at the loop length for the
    # scrub bar and renders, where the picture repeats anyway). A new spin (or curl, or
    # pattern, which can start or end the easing) would move the layer at once, so phase
    # takes that back: the layer carries on from where it was, and the clock isn't touched.
    # A new angle is meant to move it, so it isn't folded.
    def _motion(self, t):
        return [layer_turn(L, t) - float(L.get("angle", 0)) for L in self.data["layers"]]

    def _fold(self, before, t):
        for L, old in zip(self.data["layers"], before):
            jump = layer_turn(L, t) - float(L.get("angle", 0)) - old
            if abs(jump) > 1e-9:
                L["phase"] = round((float(L.get("phase", 0.0)) - jump + 180.0) % 360.0 - 180.0, 4)

    # Spiral curl (blend.bend_at): when the bend a layer settles at changes, it moves on from
    # where it is now, so a reversal winds the arms round instead of flipping them; a second
    # change part way through carries on from there. A jump in time settles every layer.
    def _curl(self, before, t, settle=False):
        for L, (now, was) in zip(self.data["layers"], before):
            to = curl_target(L, was)
            if settle or to == was:
                if settle:
                    L.pop("bend", None)
                    L.pop("bend_t", None)
                L["bend_to"] = to
                continue
            L.update(bend=round(now, 4), bend_t=round(t, 4), bend_to=to)

    def settle(self):
        """Every spiral curl where it is going, at once (a state restored at start-up)."""
        with self.cond:
            self._curl([(0.0, curl_target(L)) for L in self.data["layers"]], 0.0, settle=True)

    def reset(self, what, source):
        """what: 'all', 0 or 1 (a layer), or (layer, key)."""
        if what == "all":
            return self.apply({"layers": copy.deepcopy(DEFAULT_LAYERS), "mode": "alpha"}, source)
        if isinstance(what, tuple) and what[1] == "on":
            return self.apply({"layers": {what[0]: {"on": True}}}, source)
        if isinstance(what, tuple):
            i, k = what
            v = DEFAULT_LAYERS[i][k]
            if k == "count":
                v = self.patterns[self.data["layers"][i]["kind"]].get("count", v)
            return self.apply({"layers": {i: {k: v}}}, source)
        return self.apply({"layers": {what: copy.deepcopy(DEFAULT_LAYERS[what])}}, source)

    def wait(self, since, timeout=15.0):
        with self.cond:
            self.cond.wait_for(lambda: self.version > since, timeout)
            return self._snapshot()


# ------------------------------------------------------------- saved state ---
class StateFile:
    """Keeps the state in a file so the app picks up where it left off (#10).

    Everything is kept except the clock and the live output switch: a restart begins
    playing from 0 with Spout/Syphon off. Writes wait `delay` seconds after the last
    change, so dragging a slider doesn't write the file on every step."""

    SKIP = ("t", "playing", "enabled", "sync")

    def __init__(self, path, delay=1.0):
        self.path = str(path)
        self.delay = delay
        self._lock = threading.Lock()
        self._pending = None
        self._timer = None

    def restore(self, store):
        try:
            with open(self.path, encoding="utf-8") as f:
                saved = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(saved, dict):
            store.apply({k: v for k, v in saved.items() if k not in self.SKIP}, "saved")
            store.settle()             # open curled the way it was left, not winding round

    def changed(self, state):
        with self._lock:
            self._pending = {k: v for k, v in state.items() if k not in self.SKIP}
            if self.delay <= 0:
                timer = None
            elif self._timer is None:
                self._timer = timer = threading.Timer(self.delay, self.flush)
                timer.daemon = True
            else:
                return
        if timer:
            timer.start()
        else:
            self.flush()

    def flush(self):
        with self._lock:
            pending, self._pending, self._timer = self._pending, None, None
        if pending is None:
            return
        layers = [{k: v for k, v in L.items() if k not in LIVE_KEYS} for L in pending.get("layers", [])]
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(dict(pending, layers=layers), f, indent=2)
            os.replace(tmp, self.path)
        except OSError:
            pass                        # a full or read-only disk mustn't stop the show


# ---------------------------------------------------------------- settings ---
def config_dir():
    if os.environ.get("MOIRE_CONFIG_DIR"):          # tests, portable installs
        path = os.environ["MOIRE_CONFIG_DIR"]
        os.makedirs(path, exist_ok=True)
        return path
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    path = os.path.join(base, "MoireStudio")
    os.makedirs(path, exist_ok=True)
    return path


DEFAULT_SETTINGS = {
    "osc_enabled": True,
    "osc_port": 9000,
    "osc_feedback": False,           # send state changes back to controllers
    "osc_feedback_host": "",         # fixed target, e.g. a TouchDesigner machine
    "osc_feedback_port": 9001,       # TouchOSC's usual receive port
    "osc_feedback_reply": True,      # also send to whichever IP last sent us OSC
    "osc_feedback_echo": False,      # send a change back to the controller that made it
    "update_source": DEFAULT_UPDATE_SOURCE,   # "github:owner/repo" or a URL to a JSON manifest
    "check_updates": True,
    "render_dir": "",                # blank: the default renders folder
    "remote_control": False,         # other devices on the network may open the page and control
    "open_in_browser": False,        # show the page in the browser rather than the app's own window
}


class Settings:
    def __init__(self):
        self.path = os.path.join(config_dir(), "settings.json")
        self.data = dict(DEFAULT_SETTINGS)
        try:
            with open(self.path, encoding="utf-8") as f:
                self.data.update({k: v for k, v in json.load(f).items() if k in DEFAULT_SETTINGS})
        except (OSError, ValueError):
            pass
        if not self.data["update_source"]:      # blank means "use the official releases"
            self.data["update_source"] = DEFAULT_UPDATE_SOURCE

    def update(self, patch):
        for k, v in patch.items():
            if k not in DEFAULT_SETTINGS:
                continue
            if k in ("osc_port", "osc_feedback_port"):
                v = int(_clamp(int(v), 1024, 65535))
            elif isinstance(DEFAULT_SETTINGS[k], bool):
                v = bool(v)
            else:
                v = str(v).strip()
                if k == "update_source" and not v:
                    v = DEFAULT_UPDATE_SOURCE
            self.data[k] = v
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2)
        return self.data
