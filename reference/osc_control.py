"""OSC input for Magic Moire Studio (UDP, no extra dependencies).

Layers are "a" and "b" (or "1" and "2"). Every value address also accepts
".../norm" with 0..1, scaled to the slider range (handy for TouchOSC faders).

    /moire/a/pattern     s|i   pattern key (e.g. "spiral") or index (0..16)
    /moire/a/spacing     f     px at output size          (alias: period)
    /moire/a/weight      f     line weight 0.05..0.95     (alias: duty)
    /moire/a/count       i     rays / arms / spokes
    /moire/a/spin        f     degrees per second, + = clockwise
    /moire/a/angle       f     start angle, degrees
    /moire/a/x, /y       f     offset in px (norm 0..1 = left..right / top..bottom edge)
    /moire/a/zoom        f     pattern scale, 0.1..10 (1 = as drawn)  (alias: scale)
    /moire/a/curl        s|i   spiral curl: spin (follow spin) | cw | ccw   (0, 1, 2)
    /moire/b/on          i|f   1/0 show or hide layer B (no argument toggles)
    /moire/a/color       s|ffff "#ff8800" or "#ff880080" (with alpha), or r g b (a): 0..1, or 0..255 r g b
    /moire/a/<param>/norm f    0..1 mapped onto the range
    /moire/a/<param>/reset     reset one value;  /moire/a/reset  resets the layer
    /moire/mode          s|i   alpha | add | difference | difference_inverted | xor | intersect  (0..5)
    /moire/background    s|i|ffff  transparent | white | black (0, 1, 2), or a colour as /moire/a/color takes it
    /moire/background/color    the same
    /moire/play          i|f   1 = play, 0 = pause (no argument toggles)
    /moire/time          f     jump to this time in seconds
    /moire/live          i|f   1/0 start/stop Spout or Syphon output
    /moire/live/name     s     sender name
    /moire/live/flip     i|f   1/0
    /moire/width         i     output width in px (64..8192)
    /moire/height        i     output height in px (64..8192)
    /moire/size          i     square output: sets width and height
    /moire/fps           f
    /moire/render              start a render (MOV or PNG sequence) with the current settings
    /moire/png                 save the current frame as a PNG
    /moire/cancel              cancel the render
    /moire/reset               reset both layers and blend mode
    /moire/preset/recall s|i [s] [s]  look preset by name or index; target a | b | both; source a | b
    /moire/preset/save   s     save the current look under this name
    /moire/output/recall s|i   output preset (width, height, fps, codec, duration) by name or index
    /moire/output/save   s     save the current output settings under this name
    /moire/sync                send every value back (needs OSC feedback on)
"""
import socket
import struct
import threading
import time
from collections import deque

from app_state import CHOICES
from app_state import layer_ranges
from blend import BACKGROUNDS
from blend import CURLS
from blend import background_color
from blend import mode_name
from blend import parse_color
from blend import rgba_color
from presets import MissingPreset

ADDRESS_HELP = [line.strip() for line in __doc__.splitlines() if line.strip().startswith("/moire")]

LAYER_ALIASES = {"a": 0, "1": 0, "b": 1, "2": 1}
PARAM_ALIASES = {"pattern": "kind", "kind": "kind", "spacing": "period", "period": "period",
                 "weight": "duty", "duty": "duty", "count": "count", "spin": "spin",
                 "angle": "angle", "x": "x", "y": "y", "on": "on", "enable": "on", "show": "on",
                 "color": "color", "colour": "color", "zoom": "zoom", "scale": "zoom", "curl": "curl"}


# ------------------------------------------------------------------- parsing ---
def _read_str(b, i):
    end = b.index(b"\0", i)
    return b[i:end].decode("utf-8", "replace"), (end + 4) & ~3


def parse_packet(b):
    """Yield (address, [args]) for a message or a (nested) bundle."""
    if b.startswith(b"#bundle\0"):
        i = 16
        while i + 4 <= len(b):
            (n,) = struct.unpack(">i", b[i:i + 4])
            yield from parse_packet(b[i + 4:i + 4 + n])
            i += 4 + n
        return
    addr, i = _read_str(b, 0)
    args = []
    if i < len(b) and b[i:i + 1] == b",":
        tags, i = _read_str(b, i)
        for tag in tags[1:]:
            if tag == "i":
                args.append(struct.unpack(">i", b[i:i + 4])[0]); i += 4
            elif tag == "f":
                args.append(struct.unpack(">f", b[i:i + 4])[0]); i += 4
            elif tag == "d":
                args.append(struct.unpack(">d", b[i:i + 8])[0]); i += 8
            elif tag == "h":
                args.append(struct.unpack(">q", b[i:i + 8])[0]); i += 8
            elif tag == "s":
                s, i = _read_str(b, i); args.append(s)
            elif tag == "b":
                (n,) = struct.unpack(">i", b[i:i + 4]); args.append(b[i + 4:i + 4 + n]); i += 4 + ((n + 3) & ~3)
            elif tag == "T":
                args.append(True)
            elif tag == "F":
                args.append(False)
            elif tag in "NI":
                args.append(None)
    yield addr, args


def build_message(addr, *args):
    """Encode an OSC message (used by tests and tools)."""
    def pad(s):
        s = s.encode() + b"\0"
        return s + b"\0" * (-len(s) % 4)
    tags, data = ",", b""
    for a in args:
        if isinstance(a, bool):
            tags += "T" if a else "F"
        elif isinstance(a, int):
            tags += "i"; data += struct.pack(">i", a)
        elif isinstance(a, float):
            tags += "f"; data += struct.pack(">f", a)
        else:
            tags += "s"; data += pad(str(a))
    return pad(addr) + pad(tags) + data


# ------------------------------------------------------------------- mapping ---
def _choice(key, arg):
    opts = CURLS if key == "curl" else CHOICES[key]
    if isinstance(arg, str):
        v = mode_name(arg) if key == "mode" else arg.lower()
        return v if v in opts else None
    try:
        return opts[int(arg)] if 0 <= int(arg) < len(opts) else None
    except (TypeError, ValueError):
        return None


def _color(args):
    """A colour from '#rrggbb(aa)', or r g b (a) numbers (0..1, or 0..255 if r, g or b is above 1)."""
    if args and isinstance(args[0], str):
        return parse_color(args[0], None)
    if len(args) >= 3 and all(isinstance(v, (int, float)) for v in args[:4]):
        return rgba_color(args[:4])
    return None


def _background(args):
    """A background from an old name or its index (0-2), or a colour as _color takes it."""
    if len(args) == 1 and isinstance(args[0], (int, float)) and not isinstance(args[0], bool):
        names = list(BACKGROUNDS)
        return BACKGROUNDS[names[int(args[0])]] if 0 <= int(args[0]) < len(names) else None
    if args and isinstance(args[0], str) and args[0].strip().lower() in BACKGROUNDS:
        return background_color(args[0])
    return _color(args)


def _truthy(arg, current):
    if arg is None:
        return not current
    if isinstance(arg, str):
        return arg.lower() in ("1", "true", "on", "yes")
    return float(arg) >= 0.5


class OscControl:
    def __init__(self, store, patterns, actions, presets=None, feedback=None):
        self.store = store
        self.presets = presets
        self.feedback = feedback             # OscFeedback, told who is talking to us
        self.pattern_keys = list(patterns)
        self.actions = actions               # {"render": fn, "cancel": fn}
        self.log = deque(maxlen=12)
        self.sock = None
        self.thread = None
        self.port = None
        self.error = ""

    # ------------------------------------------------------------- lifecycle
    def start(self, port):
        self.stop()
        self.error = ""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("0.0.0.0", int(port)))   # all interfaces, so tablets on the LAN can reach it
            s.settimeout(0.5)
        except OSError as e:
            self.error = f"Can't listen on UDP {port}: {e}"
            return False
        self.sock, self.port = s, int(port)
        self.thread = threading.Thread(target=self._loop, args=(s,), daemon=True)
        self.thread.start()
        return True

    def stop(self):
        if self.sock:
            s, self.sock = self.sock, None
            s.close()
            if self.thread:
                self.thread.join(timeout=2)
        self.port = None

    def status(self):
        return {"running": self.sock is not None, "port": self.port, "error": self.error,
                "log": list(self.log), "addresses": ADDRESS_HELP,
                "feedback": self.feedback.status() if self.feedback else None}

    def _loop(self, s):
        while self.sock is s:
            try:
                data, sender = s.recvfrom(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                for addr, args in parse_packet(data):
                    ok = self.handle(addr, args, sender=sender[0])
                    shown = " ".join(f"{a:.3f}" if isinstance(a, float) else str(a) for a in args)
                    self.log.appendleft({"t": time.strftime("%H:%M:%S"), "from": sender[0],
                                         "msg": f"{addr} {shown}".strip(), "ok": ok})
            except Exception as e:  # malformed packet
                self.log.appendleft({"t": time.strftime("%H:%M:%S"), "from": sender[0],
                                     "msg": f"bad packet: {e}", "ok": False})

    def _preset(self, kind, action, args):
        name = args[0]
        if action == "save":
            self.presets.save(kind, str(name), self.store.snapshot()["state"])
            if self.feedback:
                self.feedback.presets_changed()
            return True
        if action != "recall":
            return False
        if not isinstance(name, str):                 # an index into the list
            names = self.presets.names(kind)
            i = int(name)
            if not 0 <= i < len(names):
                return False
            name = names[i]
        target = str(args[1]).lower() if len(args) > 1 else "both"
        source = str(args[2]).lower() if len(args) > 2 else None
        if target not in ("a", "b", "both") or source not in (None, "a", "b"):
            return False
        try:
            patch = self.presets.recall(kind, name, target, source)
        except MissingPreset:
            return False
        self.store.apply(patch, "osc")
        return True

    # -------------------------------------------------------------- dispatch
    def handle(self, addr, args, sender=None):
        """Apply one message. `sender` is the controller's IP, so feedback isn't echoed to it."""
        if not self.feedback:
            return self._dispatch(addr, args)
        with self.feedback.incoming(sender, addr):
            ok = self._dispatch(addr, args)
        wants_sync = addr.lower().rstrip("/") == "/moire/sync"
        if sender:
            self.feedback.seen(sender, sync=wants_sync)
        elif wants_sync:
            self.feedback.sync()
        return ok or wants_sync

    def _dispatch(self, addr, args):
        parts = [p for p in addr.lower().split("/") if p]
        if not parts or parts[0] != "moire":
            return False
        parts = parts[1:]
        arg = args[0] if args else None
        st = self.store.snapshot()["state"]
        def apply(patch, **kw):
            return self.store.apply(patch, "osc", **kw)

        if parts and parts[0] in LAYER_ALIASES:
            i = LAYER_ALIASES[parts[0]]
            rest = parts[1:]
            if rest == ["reset"]:
                self.store.reset(i, "osc"); return True
            if not rest or rest[0] not in PARAM_ALIASES:
                return False
            key = PARAM_ALIASES[rest[0]]
            mod = rest[1] if len(rest) > 1 else None
            if mod == "reset":
                self.store.reset((i, key), "osc"); return True
            if key == "color":
                c = _color(args)
                if not c:
                    return False
                apply({"layers": {i: {"color": c}}}); return True
            if key == "on":
                if i == 0:
                    return False            # layer A is always on
                cur = st["layers"][i].get("on", True)
                apply({"layers": {i: {"on": _truthy(arg, cur)}}}); return True
            if key == "curl":
                c = _choice("curl", arg)
                if c is None:
                    return False
                apply({"layers": {i: {"curl": c}}}); return True
            if key == "kind":
                if isinstance(arg, str):
                    kind = arg if arg in self.pattern_keys else None
                elif mod == "norm" and arg is not None:
                    kind = self.pattern_keys[min(len(self.pattern_keys) - 1, int(float(arg) * len(self.pattern_keys)))]
                elif arg is not None:
                    n = int(arg)
                    kind = self.pattern_keys[n] if 0 <= n < len(self.pattern_keys) else None
                else:
                    kind = None
                if not kind:
                    return False
                apply({"layers": {i: {"kind": kind}}}); return True
            if arg is None or isinstance(arg, (str, bytes)):
                return False
            v = float(arg)
            if mod == "norm":
                lo, hi = layer_ranges(st)[key]
                v = lo + max(0.0, min(1.0, v)) * (hi - lo)
            apply({"layers": {i: {key: v}}}); return True

        head = parts[0] if parts else ""
        if head in ("preset", "output") and len(parts) == 2 and self.presets and arg is not None:
            return self._preset("look" if head == "preset" else "output", parts[1], args)
        if head == "background" and (len(parts) == 1 or parts[1:] == ["color"]):
            c = _background(args)
            if c is None:
                return False
            apply({"background": c}); return True
        if head == "mode" and len(parts) == 1:
            c = _choice(head, arg)
            if c is None:
                return False
            apply({head: c}); return True
        if head == "play":
            apply({"playing": _truthy(arg, st["playing"])}); return True
        if head == "time" and arg is not None:
            apply({"t": max(0.0, float(arg))}); return True
        if head == "live":
            if len(parts) == 1:
                apply({"enabled": _truthy(arg, st["enabled"])}); return True
            if parts[1] == "name" and isinstance(arg, str):
                apply({"name": arg}); return True
            if parts[1] == "flip":
                apply({"flip": _truthy(arg, st["flip"])}); return True
            return False
        if head in ("width", "height", "size", "fps") and arg is not None:
            apply({head: float(arg)}); return True
        if head == "reset":
            self.store.reset("all", "osc"); return True
        if head in self.actions:
            self.actions[head](); return True
        return False
