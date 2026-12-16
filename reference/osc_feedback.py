"""OSC feedback for Magic Moire Studio: send state changes back to controllers
(TouchOSC, Lemur, Open Stage Control, TouchDesigner...) so their controls follow the app.

Every StateStore change arrives in on_change(); only values that differ from what was
last sent go out, as one OSC bundle per change. Each target gets at most one bundle per
`min_interval` (~30/s); changes in between are merged and the latest value wins.

A controller isn't sent back the value it just set (that makes faders jitter), but it
does get the side effects: a pattern change resetting the count, a reset, a preset recall.
"""
import socket
import struct
import threading
import time
from contextlib import contextmanager

from app_state import CHOICES
from app_state import layer_ranges
from blend import BACKGROUNDS
from blend import CURLS
from blend import background_color
from osc_control import LAYER_ALIASES
from osc_control import PARAM_ALIASES
from osc_control import build_message

LAYER_NAMES = ("a", "b")
# state key -> name in the address, as documented in osc_control.ADDRESS_HELP
KEY_ADDR = {"kind": "pattern", "period": "spacing", "duty": "weight"}
RANGED = ("period", "duty", "count", "spin", "angle", "x", "y", "zoom")
PRESET_ADDR = {"look": "/moire/preset/names", "output": "/moire/output/names"}
GLOBAL_VALUES = ("mode", "background", "play", "time", "width", "height", "fps")


def build_bundle(messages):
    """Encode [(address, [args])] as one OSC bundle, time tag 'immediately'."""
    out = b"#bundle\0" + struct.pack(">Q", 1)
    for addr, args in messages:
        m = build_message(addr, *args)
        out += struct.pack(">i", len(m)) + m
    return out


def state_messages(state, pattern_keys):
    """Every feedback value for a state, as an ordered {address: [args]}."""
    out = {}
    ranges = layer_ranges(state)
    for name, L in zip(LAYER_NAMES, state["layers"]):
        p = f"/moire/{name}"
        out[f"{p}/pattern"] = [L["kind"]]
        if L["kind"] in pattern_keys:
            out[f"{p}/pattern/index"] = [pattern_keys.index(L["kind"])]
        out[f"{p}/color"] = [L["color"].lower()]
        out[f"{p}/curl"] = [CURLS.index(L.get("curl", "spin"))]
        if name != "a":                      # layer A is always on
            out[f"{p}/on"] = [int(bool(L.get("on", True)))]
        for key in RANGED:
            lo, hi = ranges[key]
            v = L[key]
            addr = f"{p}/{KEY_ADDR.get(key, key)}"
            out[addr] = [int(v) if key == "count" else float(v)]
            out[f"{addr}/norm"] = [(float(v) - lo) / (hi - lo)]
    out["/moire/mode"] = [CHOICES["mode"].index(state["mode"])]
    names = [background_color(n) for n in BACKGROUNDS]       # transparent, white, black: 0-2, as before
    if state["background"] in names:
        out["/moire/background"] = [names.index(state["background"])]
    out["/moire/background/color"] = [state["background"]]
    out["/moire/play"] = [int(bool(state["playing"]))]
    out["/moire/live"] = [int(bool(state["enabled"]))]
    out["/moire/live/flip"] = [int(bool(state["flip"]))]
    out["/moire/live/name"] = [str(state["name"])]
    out["/moire/width"] = [int(state["width"])]
    out["/moire/height"] = [int(state["height"])]
    out["/moire/fps"] = [float(state["fps"])]
    return out


def value_address(addr):
    """The feedback address an incoming message sets directly, or None for actions
    (resets, recalls, renders...) whose results the sender should see."""
    parts = [p for p in addr.lower().split("/") if p]
    if len(parts) < 2 or parts[0] != "moire":
        return None
    if parts[1] in LAYER_ALIASES:
        if len(parts) < 3 or parts[2] not in PARAM_ALIASES:
            return None
        if len(parts) > 3 and parts[3] not in ("norm", "index"):
            return None
        key = PARAM_ALIASES[parts[2]]
        return f"/moire/{LAYER_NAMES[LAYER_ALIASES[parts[1]]]}/{KEY_ADDR.get(key, key)}"
    if parts[1] in GLOBAL_VALUES and len(parts) == 2:
        return f"/moire/{parts[1]}"
    if parts[1:] == ["background", "color"]:
        return "/moire/background/color"
    if parts[1] == "live" and len(parts) <= 3:
        return "/" + "/".join(parts)
    return None


class OscFeedback:
    def __init__(self, pattern_keys, get_state, presets=None):
        self.pattern_keys = list(pattern_keys)
        self.get_state = get_state      # () -> current state
        self.presets = presets          # PresetStore: its names label preset buttons
        self.enabled = False
        self.host, self.port = "", 9001
        self.ip = None                  # host resolved, to recognise it as a sender
        self.reply_to_sender = False    # also send to whichever IP last sent us OSC
        self.echo = False               # also send a value back to the controller that set it
        self.last_sender = None         # last IP that sent us OSC
        self.synced_senders = set()     # IPs already given a full sync
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.lock = threading.RLock()
        self.last = {}                  # address -> args last sent
        self.min_interval = 1 / 30      # seconds between bundles to one target
        self.pending = {}               # ip -> {address: args} waiting for its slot
        self.next_ok = {}               # ip -> time.monotonic() when it may be sent to again
        self.timer = None
        self.closed = False
        self.sent = 0                   # messages sent, for the page
        self.error = ""
        self._incoming = threading.local()   # the controller message being handled

    def configure(self, enabled=None, host=None, port=None, reply_to_sender=None, echo=None):
        if host is not None:
            host = str(host).strip()
            try:                        # outside the lock: a slow lookup mustn't stall OSC
                ip = socket.gethostbyname(host) if host else None
            except OSError:
                ip = None
        with self.lock:
            if enabled is not None:
                self.enabled = bool(enabled)
            if host is not None:
                self.host, self.ip = host, ip
            if port is not None:
                self.port = int(port)
            if reply_to_sender is not None:
                self.reply_to_sender = bool(reply_to_sender)
            if echo is not None:
                self.echo = bool(echo)

    def close(self):
        with self.lock:
            self.closed = True
            if self.timer:
                self.timer.cancel()
                self.timer = None
            self.sock.close()

    def status(self):
        with self.lock:
            return {"enabled": self.enabled, "targets": [f"{ip}:{self.port}" for ip in self.targets()],
                    "host": self.host, "resolved": bool(self.ip) or not self.host,
                    "sent": self.sent, "error": self.error}

    def targets(self):
        out = [self.ip] if self.ip else []
        if self.reply_to_sender and self.last_sender and self.last_sender not in out:
            out.append(self.last_sender)
        return out

    # ---------------------------------------------------------------- events
    @contextmanager
    def incoming(self, ip, addr):
        """Wrap the handling of one controller message, so the value it sets isn't echoed."""
        self._incoming.value = (ip, value_address(addr)) if ip else None
        try:
            yield
        finally:
            self._incoming.value = None

    def on_change(self, state):
        """StateStore.on_change: send what changed since the last send."""
        with self.lock:
            if not self.enabled:
                return
            # Diff the latest state, not `state`: changes from two threads can arrive out of order.
            changed = self._changed(state_messages(self.get_state(), self.pattern_keys).items())
            if state.get("sync"):            # play, pause or seek: move progress displays
                changed.append(("/moire/time", [float(state["t"])]))
            origin, own = getattr(self._incoming, "value", None) or (None, None)
            for ip in self.targets():
                msgs = changed
                if ip == origin and own and not self.echo:
                    msgs = [(a, v) for a, v in changed if a != own and not a.startswith(own + "/")]
                self._queue(msgs, ip)

    def presets_changed(self):
        """A preset was saved, deleted or imported: send the name lists that changed."""
        with self.lock:
            if not self.enabled:
                return
            changed = self._changed(self._preset_messages())
            for ip in self.targets():
                self._queue(changed, ip)

    def seen(self, ip, sync=False):
        """A packet arrived from `ip`. A new controller gets every value; so does /moire/sync."""
        with self.lock:
            self.last_sender = ip
            first = ip not in self.synced_senders
            self.synced_senders.add(ip)
            if sync or (first and ip in self.targets()):
                self.sync(ip)

    def sync(self, ip=None):
        """Send every value to `ip`, or to all targets."""
        with self.lock:
            if not self.enabled:
                return
            state = self.get_state()
            msgs = list(state_messages(state, self.pattern_keys).items()) + self._preset_messages()
            self.last.update(msgs)
            msgs.append(("/moire/time", [float(state["t"])]))
            for target in [ip] if ip else self.targets():
                self.synced_senders.add(target)
                self.pending.pop(target, None)      # superseded by the full set
                self._send(msgs, target)

    def _changed(self, msgs):
        """The (address, args) that differ from what was last sent; remembered as sent."""
        changed = [(a, v) for a, v in msgs if self.last.get(a) != v]
        self.last.update(changed)
        return changed

    def _preset_messages(self):
        if not self.presets:
            return []
        return [(addr, self.presets.names(kind)) for kind, addr in PRESET_ADDR.items()]

    # --------------------------------------------------------------- sending
    def _queue(self, msgs, ip):
        if not msgs:
            return
        self.pending.setdefault(ip, {}).update(msgs)
        wait = self.next_ok.get(ip, 0) - time.monotonic()
        if wait <= 0:
            self._send(list(self.pending.pop(ip).items()), ip)
        elif not self.timer:
            self.timer = threading.Timer(wait, self._flush)
            self.timer.daemon = True
            self.timer.start()

    def _flush(self):
        with self.lock:
            self.timer = None
            if self.closed:
                return
            for ip in list(self.pending):
                self._queue(list(self.pending.pop(ip).items()), ip)

    def _send(self, msgs, ip):
        if not msgs or self.closed:
            return
        try:
            self.sock.sendto(build_bundle(msgs), (ip, self.port))
            self.sent += len(msgs)
            self.error = ""
        except OSError as e:
            self.error = f"Can't send to {ip}:{self.port}: {e}"
        self.next_ok[ip] = time.monotonic() + self.min_interval
