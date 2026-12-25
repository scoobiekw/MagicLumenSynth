"""NDI In's PTZ control (scoobiekw/MagicLumenSynth#338): an NDI source that takes PTZ commands
(the NDI SDK's recv_ptz_*, through cyndilib's Receiver.ptz) is moved from NDI In's own
parameters. PTZ over NDI is part of NDI's spec, so it lives in NDI In; the PTZ module (ptz.py)
moves cameras over VISCA. The controls are named as the PTZ module's, so Presets, OSC addresses
and controllers carry across: pan and tilt (-1..1, left to right and down to up) and zoom (0..1,
wide to tele), each in speed mode (the default) or position mode; focus, exposure, white balance; a preset number
with Recall and Store Triggers; max_speed, Stop and command_rate.

NDI In shows the PTZ controls only while its source says it takes PTZ (Receiver.is_ptz_supported,
asked twice a second). NDI has one "supported" for all of PTZ, so a control whose call the source
answers false (the SDK's "not supported") shows as not supported from then on.

NDI has no readback: the module shows what it last sent, and never where the camera is. So:
- connecting never moves the camera: nothing is sent until a parameter changes;
- position mode: the camera is sent towards the parameter, gliding within `max_speed` (a share of
  TOP, a nominal top speed: NDI doesn't say the camera's), and within the parameter's Range (its
  Min/Max, #284: its limits). An axis whose position isn't known (never sent since connecting, or
  since a drive or a Recall) goes straight to its first target, at the camera's own speed.
  NDI's pan/tilt command sets both, so a change to pan or tilt waits while the other's position
  isn't known (its parameter is stale: sending it would move the camera back), until the other is
  set too; the page says which (NdiPtz.report's "waiting");
- speed mode (`pan_speed`, `tilt_speed`, `zoom_speed`, -1..1): NDI's own speed commands, at that
  share of max_speed (pan and tilt from SLOWEST just past the deadzone, so a small push moves), sent again every REPEAT seconds while off zero (NDI expects them repeated),
  and a stop when it comes back. With no readback, a drive can't keep within the Range: only
  position mode keeps to the limits. Pan and tilt share a command: while either drives, a position
  change to the other waits until the drive ends;
- a zoom or focus set while `zoom_mode` is speed (the default: the camera takes no absolute moves) is run
  there instead (#865): zoom's or focus's speed command the way it was turned, for the time the turn takes
  at the Tongveo's measured rates (RUN_RATES). Nothing says where it got to, so it lands near, not exactly;
- Stop sends stops at once, ahead of the rate, sets the speeds to 0, and leaves each position
  parameter at what was last sent.

Presets are the camera's own (0..99): Recall goes at max_speed. Store writes the camera's memory.

What the Tongveo's NDI|HX source does (checked by hand on #338, against its VISCA readback): the
speed commands work (one keeps going until a stop, but now and then one is lost: sent once, a slow
drive moved the head on some tries and not on others, so REPEAT matters there too, #676), pan +1 left and tilt +1 up as NDI says; set_pan_and_tilt_values moves it only for
(0, 0), to its home, and set_zoom_level not at all, though both are answered true. So on that
camera use speed mode, or the PTZ module over VISCA, for positions. Checked again on
scoobiekw/MagicLumenSynth#668 with VISCA readback: set_pan_and_tilt_values (0.3, 0), (0.3, 0.2),
(-0.3, -0.1) and (0.5, 0) left it where it was, (0, 0) sent it home and zoomed it out. So pan,
tilt and zoom default to speed mode; position mode is for cameras that take NDI's absolute moves.
Its zoom runs at the rates in RUN_RATES both ways. Its focus moves at a speed of exactly 0.5 alone
(FOCUS_SPEED), ~11 units/s of its 4876; any other does nothing, and set_focus only nudges it by up to 52
units. Both go the other way than NDI says: +0.5 is far, as its VISCA counts far (measured 2026-12-23).
Exposure works, auto and set_exposure_fine: gain 0..99, iris 0..13 (VISCA reaches 15), shutter the other way
than NDI says, 0 its fastest (raw 27) and 1 its slowest (7) (measured 2026-12-23). So in zoom's speed mode, its
way, focus and shutter are turned round. White balance works as NDI says: auto, indoor, outdoor, one push
and red and blue gain 0..99, as over VISCA. NDI has no one push mode, only the taking of it: choosing it sends
nothing, and the camera keeps the balance it had until white_balance_one_push.
A TouchOSC layout drives pan and tilt as a joystick (touchosc_export.JOYSTICK_SCRIPT), setting speed
mode itself. A PTZ head in NDI In's Group (the performance instrument's NDI PTZ) has priority
over VISCA; while its camera doesn't answer, it hands its moves to NDI In (ptz.Handover, #676).
Studio Monitor showing a PTZ camera says it takes PTZ too, and passes the commands on.

All calls go out on the Worker's thread, coalesced (one slot per kind of command, the newest value
wins) and at most `command_rate` a second, so a frame never waits on the network. Control turns
the parameters into calls without I/O, so the tests drive it with a stand-in receiver.
"""
import logging
import math
import threading
import time
from dataclasses import dataclass
from dataclasses import field

from .ptz import AXES
from .ptz import DEADZONE
from .ptz import MAX_STEP
from .ptz import glide
from .ptz import ranges

log = logging.getLogger("lumensynth.ndi_ptz")

TOP = {"pan": 1.0, "tilt": 1.0, "zoom": 0.5}    # nominal top speed, module units a second
SLOWEST = 0.02          # NDI pan/tilt speed: the least that moves the Tongveo's head (0.01 doesn't, #676)
REPEAT = 0.25           # seconds: a speed command is sent again this often while it lasts
LEFT = 1.0              # seconds after which a speed drive no frame has sent again is stopped (Worker)
RATE = 20.0             # calls a second, at most (command_rate)
# Seconds a speed may drive one way: about its whole range at its slowest, so by then it is at its end stop, and
# nothing reads that back over NDI. It stops there until it is let go or turned. (A speed left on drove a
# Tongveo's focus and pan against their ends the day its lens control hung, 2026-12-24.)
DRIVE_MOST = {"pan_tilt": 120.0, "zoom": 20.0, "focus_speed": 450.0}
ASK_EVERY = 0.5         # seconds between asking the receiver whether its source takes PTZ
PRESETS = 99            # NDI's presets are 0..99
FOCUS_SPEED = 0.5       # the one NDI focus speed that moves the Tongveo's focus
# A run to a position by speed: {axis: ((NDI speed, share of the range a second), ...)} as the Tongveo's
# lens went, read over VISCA (zoom of 1437 units, focus of 4876)
RUN_RATES = {"zoom": ((0.0, 0.081), (0.1, 0.081), (0.25, 0.093), (0.5, 0.13), (0.9, 0.24), (1.0, 0.386)),
             "focus": ((FOCUS_SPEED, 0.00226),)}
RUN_LEAST = 0.15        # seconds: a shorter run waits until more is asked, or its stop would overtake it
RUN_TURN = 0.2          # seconds a run rests, stopped, before it goes the other way
REFOCUS = 1.0           # seconds after a zoom that manual focus is taken back from the camera's autofocus

# What NDI PTZ does, and the parameters of each: a kind of call the source refuses shows its
# feature's parameters as not supported.
FEATURES = {"pan_tilt": ("pan", "tilt", "pan_mode", "tilt_mode", "pan_speed", "tilt_speed"),
            "zoom": ("zoom", "zoom_mode", "zoom_speed"),
            "focus": ("focus_mode", "focus", "focus_speed"),
            "exposure": ("exposure", "gain", "shutter", "iris"),
            "white_balance": ("white_balance", "white_balance_one_push", "red_gain", "blue_gain"),
            "presets": ("preset", "recall", "store")}
PARAMS = (*(q for ps in FEATURES.values() for q in ps), "max_speed", "stop", "command_rate")
KIND_FEATURE = {"pan_tilt": "pan_tilt", "zoom": "zoom", "focus": "focus", "focus_speed": "focus",
                "exposure": "exposure", "white_balance": "white_balance",
                "white_balance_one_push": "white_balance", "recall": "presets", "store": "presets"}
TRIGGERS = ("white_balance_one_push", "recall", "store")
SETTINGS = ("focus_mode", "focus", "exposure", "gain", "shutter", "iris", "white_balance", "red_gain", "blue_gain")
EXPOSURE = ("exposure", "gain", "shutter", "iris")
BALANCE = ("white_balance", "red_gain", "blue_gain")
WHITE_BALANCE = {"auto": "white_balance_auto", "indoor": "white_balance_indoor",
                 "outdoor": "white_balance_outdoor"}      # one_push: nothing until its button
SPEEDS = ("pan_speed", "tilt_speed", "zoom_speed", "focus_speed")
STOPS = (("pan_tilt", "pan_and_tilt", (0.0, 0.0)), ("zoom", "zoom", (0.0,)), ("focus_speed", "focus", (0.0,)))
DRIVES = {(kind, method) for kind, method, _ in STOPS}


def _unit(v, lo=0.0):
    """Kept to lo..1, as cyndilib insists."""
    return min(max(float(v), lo), 1.0)


def _drive_speed(s, limit, pan_tilt):
    """A speed parameter past the deadzone as NDI's speed: pan and tilt from SLOWEST (the
    deadzone's edge) to `limit` (a full push), so the least push still moves the head; zoom from
    0, its slowest not measured. A `limit` under SLOWEST caps it."""
    s = max(-1.0, min(s, 1.0))
    if not pan_tilt:
        return s * limit
    lo = min(SLOWEST, limit)
    return math.copysign(lo + (abs(s) - DEADZONE) / (1.0 - DEADZONE) * (limit - lo), s)


def run_rate(axis, speed):
    """How fast a run of `axis` goes at NDI `speed`: a share of its range a second."""
    points = RUN_RATES[axis]
    for (s0, r0), (s1, r1) in zip(points, points[1:]):
        if speed <= s1:
            return r0 + (r1 - r0) * max(speed - s0, 0.0) / (s1 - s0)
    return points[-1][1]


@dataclass
class Move:
    """What one frame asks: calls by kind (kind -> (method, args)), urgent ones (Stop) and the
    parameters to set (what was last sent, the speeds at 0)."""
    commands: dict = field(default_factory=dict)
    urgent: list = field(default_factory=list)
    adopt: dict = field(default_factory=dict)


class Control:
    """NDI In's PTZ without I/O: step() turns a frame's parameters and Ranges into calls."""

    def __init__(self):
        self.started = False
        self.cmd = dict.fromkeys(AXES)      # where the camera was last sent; None: not known
        self.held = {}                      # an axis's parameter while its position isn't known
        self.last = {}                      # a setting as last sent (or as it was on connecting)
        self.fired = {}                     # the Triggers' counts as last seen
        self.since = {}                     # kind -> (the way a speed drives it, since when)
        self.driving = {}                   # kind -> (args, time sent) of a speed drive going on
        self.waiting = set()                # pan or tilt: set it too, so the other can go
        self.runs = dict.fromkeys(RUN_RATES, 0.0)   # zoom and focus: how far there is still to run, + to tele or far
        self.running = {}                   # axis -> the way (+1, -1) it runs now
        self.rests = {}                     # axis -> when it may run again, after a turn
        self.ran = {}                       # zoom and focus as last seen
        self.synced = {}                    # values to take without moving (sync)
        self.time = None                    # when the frame before was
        self.refocus = None                 # when to take manual focus back after a zoom

    def sync(self, values):
        """End any run, and take `values` {parameter: value}, about to be set, as where the camera is:
        a PTZ head begins, or ends, handing its moves over."""
        self.synced = dict(values)
        self.runs = dict.fromkeys(self.runs, 0.0)
        self.refocus = None

    def _run(self, axis, params, allowed, speed, now, dt):
        """The signed NDI speed (+ to tele or far) that runs `axis` as far as its parameter was turned,
        `allowed` (else what is left is dropped): 0 while there is nothing to run."""
        value, was = float(params[axis]), self.ran.get(axis, float(params[axis]))
        self.ran[axis] = value
        if value != was:
            self.runs[axis] += value - self.synced.pop(axis, was)
        rate = run_rate(axis, speed)
        way = self.running.get(axis, 0)
        if not allowed or not speed:
            self.runs[axis], way = 0.0, 0
        elif way:
            self.runs[axis] -= way * rate * dt
            if self.runs[axis] * way <= 0:          # there; any left over is the other way's
                way, self.rests[axis] = 0, now + RUN_TURN
        elif abs(self.runs[axis]) >= rate * RUN_LEAST and now >= self.rests.get(axis, now):
            way = 1 if self.runs[axis] > 0 else -1
        self.running[axis] = way
        return way * speed

    def step(self, params, ranges, dt, now):
        m = Move()
        if not self.started:                # connecting: take the parameters as they are, send nothing
            self.started = True
            self.held = {a: float(params[a]) for a in AXES}
            self.last = {n: params[n] for n in SETTINGS}
            self.fired = {t: params[t] for t in TRIGGERS}
            self.ran = {a: float(params[a]) for a in RUN_RATES}
            self.time = now
            self.synced = {}
            m.adopt = {n: 0.0 for n in SPEEDS if params[n]}      # left on in the patch: connecting never moves the camera
            return m
        since, self.time = min(max(now - self.time, 0.0), LEFT), now    # the Worker stops a drive after LEFT
        limit = _unit(params["max_speed"])
        dt = min(max(dt, 0.0), MAX_STEP)
        speeds, pushed = dict.fromkeys(AXES, 0.0), set()
        for axis in AXES:
            if params[f"{axis}_mode"] == "speed":
                s = float(params[f"{axis}_speed"])
                speeds[axis] = 0.0 if abs(s) < DEADZONE else _drive_speed(s, limit, axis != "zoom")
                if speeds[axis]:            # driven: where it ends up isn't known
                    self.cmd[axis], self.held[axis] = None, float(params[axis])
        by_speed = params["zoom_mode"] == "speed"
        run = self._run("zoom", params, by_speed and not speeds["zoom"], limit, now, since)
        speeds["zoom"] = speeds["zoom"] or run
        if by_speed:                        # a switch to position mode then waits for the next change
            self.cmd["zoom"], self.held["zoom"] = None, float(params["zoom"])
        # pan and tilt share NDI's command: while either drives, or on the frame its stop goes,
        # a position change to the other waits
        pan_tilt_busy = bool(speeds["pan"] or speeds["tilt"]) or "pan_tilt" in self.driving
        # NDI moves pan and tilt only together, so neither goes while the other's position isn't
        # known (connecting, a drive, a Recall): its stale parameter would move the camera.
        # Each waits, unsent, until the other is set too.
        pan_tilt_known = self.cmd["pan"] is not None and self.cmd["tilt"] is not None
        ready = set()                       # pan or tilt set, waiting for the other to be known
        for axis in AXES:
            lo, hi = ranges[axis]
            want = float(params[axis])
            if params[f"{axis}_mode"] == "speed" or (axis != "zoom" and pan_tilt_busy):
                continue
            if axis != "zoom" and not pan_tilt_known:
                c = self.cmd[axis]
                if want != self.held.get(axis) if c is None else min(max(want, lo), hi) != c:
                    ready.add(axis)
                continue
            if self.cmd[axis] is None:
                if want == self.held.get(axis):
                    continue                # not set since its position was lost: leave it be
                self.cmd[axis] = min(max(want, lo), hi)     # from nowhere known: straight there
                pushed.add(axis)
            elif min(max(want, lo), hi) != self.cmd[axis]:
                self.cmd[axis] = glide(self.cmd[axis], want, lo, hi, limit * TOP[axis] * dt)
                pushed.add(axis)
        self.waiting = {a for a in ("pan", "tilt") if self.cmd[a] is None and a not in ready} if ready else set()
        if ready and not self.waiting:      # both known or set: each goes straight to its parameter
            for axis in ready:
                lo, hi = ranges[axis]
                self.cmd[axis] = min(max(float(params[axis]), lo), hi)
                pushed.add(axis)
        self._drive(m, "pan_tilt", "pan_and_tilt", (-speeds["pan"], speeds["tilt"]), now)   # NDI: +pan is left
        if "pan_tilt" not in self.driving and pushed & {"pan", "tilt"}:
            m.commands["pan_tilt"] = ("set_pan_and_tilt_values", (self.cmd["pan"], self.cmd["tilt"]))
        self._drive(m, "zoom", "zoom", (speeds["zoom"],), now)
        if "zoom" not in self.driving and "zoom" in pushed:
            m.commands["zoom"] = ("set_zoom_level", (_unit(self.cmd["zoom"]),))
        self._settings(m, params, now, since, by_speed)
        return m

    def _drive(self, m, kind, method, args, now):
        """A speed drive: sent when it changes and every REPEAT while it lasts; one stop as it ends."""
        way = tuple((a > 0) - (a < 0) for a in args)
        if self.since.get(kind, (None, now))[0] != way:
            self.since[kind] = way, now
        elif now - self.since[kind][1] >= DRIVE_MOST[kind]:
            args = tuple(0.0 for _ in args)
        going = self.driving.get(kind)
        if any(args):
            if going is None or going[0] != args or now - going[1] >= REPEAT:
                m.commands[kind] = (method, args)
                self.driving[kind] = (args, now)
        elif going is not None:
            m.commands[kind] = (method, tuple(0.0 for _ in args))
            del self.driving[kind]

    def _changed(self, params, names):
        changed = [n for n in names if params[n] != self.last[n]]
        for n in names:
            self.last[n] = params[n]
        return changed

    def _settings(self, m, params, now, since, by_speed):
        manual = params["focus_mode"] == "manual"
        for n in ("focus_mode", *EXPOSURE, *BALANCE):   # taken from a head that hands over: nothing to send
            if n in self.synced and params[n] != self.last[n] and self.synced.pop(n) == params[n]:
                self.last[n] = params[n]
        s = float(params["focus_speed"]) if manual else 0.0
        s = 0.0 if abs(s) < DEADZONE else math.copysign(FOCUS_SPEED, s) if by_speed else max(-1.0, min(s, 1.0))
        run = self._run("focus", params, by_speed and manual and not s, FOCUS_SPEED, now, since)
        if by_speed:                            # as zoom's: a switch to position mode sends nothing by itself
            self.last["focus"] = params["focus"]
        if by_speed and manual:                 # any focus drive takes the focus from the camera's autofocus
            if "zoom" in self.driving:          # which a zoom turns on
                self.refocus = now + REFOCUS
            if self.last["focus_mode"] != "manual" or self.refocus is not None and now >= self.refocus:
                self.refocus = None
                self.runs["focus"] = max(self.runs["focus"], 1.5 * RUN_LEAST * run_rate("focus", FOCUS_SPEED), key=abs)
        if self._changed(params, ("focus_mode",)):
            if not manual:
                m.commands["focus"] = ("autofocus", ())
            elif not by_speed:
                m.commands["focus"] = ("set_focus", (_unit(1.0 - float(params["focus"])),))
            self.last["focus"] = params["focus"]
        elif manual and not by_speed and self._changed(params, ("focus",)):
            m.commands["focus"] = ("set_focus", (_unit(1.0 - float(params["focus"])),))   # NDI: 0 is far
        far = 1 if by_speed else -1             # NDI: +1 focuses in (near), but on the Tongveo, out
        self._drive(m, "focus_speed", "focus", (far * (s or run),), now)
        exposure = params["exposure"]
        mode = self._changed(params, EXPOSURE[:1])
        fine = self._changed(params, EXPOSURE[1:])
        if exposure == "manual" and (mode or fine):
            m.commands["exposure"] = ("set_exposure_fine", (
                _unit(params["iris"]), _unit(params["gain"]),
                _unit(1.0 - float(params["shutter"]) if by_speed else params["shutter"])))    # NDI: 0 is slow
        elif mode:
            m.commands["exposure"] = ("exposure_auto", ())
        wb = params["white_balance"]
        mode = self._changed(params, BALANCE[:1])
        gains = self._changed(params, BALANCE[1:])
        if wb == "manual" and (mode or gains):
            m.commands["white_balance"] = ("set_white_balance", (_unit(params["red_gain"]), _unit(params["blue_gain"])))
        elif mode and wb in WHITE_BALANCE:
            m.commands["white_balance"] = (WHITE_BALANCE[wb], ())
        fired = [t for t in TRIGGERS if params[t] != self.fired[t]]
        self.fired = {t: params[t] for t in TRIGGERS}
        preset = min(max(int(round(float(params["preset"]))), 0), PRESETS)
        if "white_balance_one_push" in fired:
            m.commands["white_balance_one_push"] = ("white_balance_oneshot", ())
        if "recall" in fired:
            m.commands["recall"] = ("recall_preset", (preset, _unit(params["max_speed"])))
            self.lose(params)               # the camera goes where the preset says
        if "store" in fired:
            m.commands["store"] = ("store_preset", (preset,))

    def lose(self, params):
        """The camera was sent somewhere unknown: no position is known until its parameter is set."""
        self.cmd = dict.fromkeys(AXES)
        self.held = {a: float(params[a]) for a in AXES}
        self.runs = dict.fromkeys(self.runs, 0.0)

    def stop(self, ranges):
        """Stop: halt at once. Each position parameter takes what was last sent; the speeds go to 0."""
        m = Move(urgent=list(STOPS))
        for axis in AXES:
            if self.cmd[axis] is not None:
                lo, hi = ranges[axis]
                m.adopt[axis] = self.held[axis] = min(max(self.cmd[axis], lo), hi)
            m.adopt[f"{axis}_speed"] = 0.0
        m.adopt["focus_speed"] = 0.0
        self.driving, self.running, self.refocus = {}, {}, None
        self.runs = dict.fromkeys(self.runs, 0.0)
        return m


class Worker:
    """Sends PTZ calls to a receiver's PTZ (cyndilib's Receiver.ptz, or a stand-in) on a thread of
    its own: one slot per kind, the newest wins, sent in the order first set, at most `rate` a
    second; urgent calls (Stop) go first, ahead of the rate. A speed drive that isn't sent again within LEFT
    s (the frames hang, or no longer reach NDI In) is stopped. A call answered false marks its kind
    refused (the source doesn't do it); one answered true clears that."""
    SENT_KEPT = 200

    def __init__(self, rate=RATE, clock=time.monotonic):
        self.rate = float(rate)
        self.clock = clock
        self.lock = threading.Lock()
        self.ptz = None
        self.slots = {}                     # kind -> (method, args)
        self.refused = set()
        self.error = None
        self.sent = []                      # (clock(), kind, method, args), the last SENT_KEPT
        self._urgent = []                   # (ptz, kind, method, args)
        self._live = {}                     # kind -> when a drive of it going on was last asked for
        self._last_send = -1e9
        self._closed = False
        self._wake = threading.Event()
        self._thread = threading.Thread(target=self._run, name="ndi ptz", daemon=True)
        self._thread.start()

    # ---------------------------------------------------------------- from the frame thread
    def target(self, ptz):
        """Send to `ptz` from now on (None: nowhere); the slots and what was refused are forgotten.
        A drive going on at the old one is stopped first."""
        with self.lock:
            if ptz is self.ptz:
                return
            if self.ptz is not None:
                self._urgent += [(self.ptz, *s) for s in STOPS]
            self.ptz, self.slots, self.refused, self.error = ptz, {}, set(), None
            self._live = {}
        self._wake.set()

    def send(self, kind, method, args=()):
        with self.lock:
            self.slots[kind] = (method, tuple(args))
            if (kind, method) in DRIVES and any(args):
                self._live[kind] = self.clock()
            else:
                self._live.pop(kind, None)
        self._wake.set()

    def urgent(self, calls, clear=()):
        """Send `calls` ((kind, method, args)) now, dropping the slots `clear` (Stop)."""
        with self.lock:
            for kind in clear:
                self.slots.pop(kind, None)
                self._live.pop(kind, None)
            self._urgent += [(self.ptz, *c) for c in calls]
        self._wake.set()

    def status(self):
        with self.lock:
            return {"refused": sorted(self.refused), "error": self.error}

    def close(self, last=()):
        """Stop the thread, sending `last` first (stops, so a drive doesn't run on)."""
        self.urgent(last)
        self._closed = True
        self._wake.set()
        self._thread.join(timeout=2)

    # ---------------------------------------------------------------- the thread
    def _run(self):
        while True:
            closed = self._closed
            try:
                wait = self._step()
            except Exception as e:          # a bug: say so, and keep the thread going
                log.exception("NDI PTZ")
                with self.lock:
                    self.error = f"internal error: {e}"
                wait = 0.1
            if closed:
                return
            self._wake.wait(wait)
            self._wake.clear()

    def _step(self):
        """Send what is due; returns how long to wait before stepping again."""
        with self.lock:
            left = [k for k, asked in self._live.items() if self.clock() - asked >= LEFT]
            for kind in left:
                self._live.pop(kind)
                self.slots.pop(kind, None)
            urgent = self._urgent + [(self.ptz, *s) for s in STOPS if s[0] in left]
            self._urgent = []
        for ptz, kind, method, args in urgent:
            self._call(ptz, kind, method, args)
        if self._closed:
            return 0.0
        now = self.clock()
        interval = 1.0 / max(self.rate, 1e-3)
        if now - self._last_send < interval:
            return interval - (now - self._last_send)
        with self.lock:
            kind = next(iter(self.slots), None)
            method, args = self.slots.pop(kind) if kind is not None else (None, None)
            ptz = self.ptz
        if kind is None:
            return 0.1
        self._call(ptz, kind, method, args)
        # on the ideal beat, so the rate holds on average; never earlier than one interval ago
        self._last_send = max(self._last_send + interval, now - interval)
        return 0.0 if self.slots else 0.1

    def _call(self, ptz, kind, method, args):
        if ptz is None:
            return
        try:
            ok = getattr(ptz, method)(*args)
        except Exception as e:              # a receiver that went away, or a value out of range
            with self.lock:
                self.error = f"{method} failed: {e}"
            return
        with self.lock:
            self.sent.append((self.clock(), kind, method, tuple(args)))
            del self.sent[:-self.SENT_KEPT]
            if ptz is self.ptz:
                self.error = None
                if ok is False:
                    self.refused.add(kind)
                else:
                    self.refused.discard(kind)


class NdiPtz:
    """NDI In's PTZ, run by its service each frame on air (NdiService): finds whether the source
    takes PTZ, and sends the calls Control makes through a Worker, made on first need."""
    worker_factory = Worker                 # tests may stand one in

    def __init__(self):
        self.worker = None
        self.control = Control()
        self.receiver = None                # the receiver last asked
        self.target = None                  # its PTZ, while its source takes PTZ
        self.yields = False                 # a PTZ head in its Group has the camera over VISCA
        self.supported = None               # whether the source takes PTZ (None: no source yet)
        self._asked = -math.inf
        self._time = None
        self._stops = None

    def tick(self, inst, params, receiver, frame_time, now=None):
        """A frame: `receiver` is the module's (receives.NdiReceiver, or None while it opens)."""
        now = time.monotonic() if now is None else now
        if receiver is not self.receiver or now - self._asked >= ASK_EVERY:
            self.receiver, self._asked = receiver, now
            target = receiver.ptz_target() if receiver is not None and hasattr(receiver, "ptz_target") else None
            self.supported = None if receiver is None or receiver.source is None else target is not None
            if target is not self.target:   # a new source, or it stopped taking PTZ: start afresh
                self.target, self.control = target, Control()
                if self.worker is not None:
                    self.worker.target(target)
        dt = 0.0 if self._time is None else max(frame_time - self._time, 0.0)
        self._time = frame_time
        stopped = self._stops is not None and params["stop"] != self._stops
        self._stops = params["stop"]
        if self.target is None:
            return
        if self.worker is None:
            self.worker = self.worker_factory()
            self.worker.target(self.target)
        self.worker.rate = float(params["command_rate"])
        at = getattr(inst, "ptz_yield", None)
        self.yields = at is not None and 0 <= frame_time - at < LEFT
        if self.yields:                     # one of them drives the camera, never both
            calls = STOPS if stopped else [s for s in STOPS if s[0] in self.control.driving]
            if calls or self.control.started:
                self.worker.urgent(calls, clear=tuple(KIND_FEATURE))
                self._adopt(inst, dict.fromkeys(SPEEDS, 0.0))
                self.control = Control()
            return
        rng = ranges(inst)
        if stopped and self.control.started:
            move = self.control.stop(rng)
            self.worker.urgent(move.urgent, clear=("pan_tilt", "zoom", "focus_speed"))
            self._adopt(inst, move.adopt)
            params = {**params, **move.adopt}   # this frame goes on as stopped
        synced = getattr(inst, "ptz_sync", None)
        if synced is not None:              # a PTZ head begins or ends handing over (ptz.PtzService._hand_over)
            inst.ptz_sync = None
            self.control.sync(synced)
        if getattr(inst, "ptz_again", False):       # the head's exposure mode changed, though not NDI's word for it
            inst.ptz_again = False
            if self.control.started:
                self.control.last["exposure"] = None
        move = self.control.step(params, rng, dt, now)
        for kind, (method, args) in move.commands.items():
            if (kind, method) in DRIVES and not any(args):      # a drive's stop: at once, ahead of the rate
                self.worker.urgent(((kind, method, args),), clear=(kind,))
            else:
                self.worker.send(kind, method, args)
        self._adopt(inst, move.adopt)

    @staticmethod
    def _adopt(inst, values):
        for pid, v in values.items():
            inst.values.set(pid, [float(v)])

    def report(self):
        """{"supported", "unsupported", "params", "error", "waiting", "yields"} for the page: the PTZ
        controls show while supported; unsupported lists the parameters of calls the source
        refused; waiting, pan or tilt, the one to set so a change to the other can go; yields, the PTZ head
        in its Group has the camera, so nothing goes over NDI."""
        s = self.worker.status() if self.worker is not None and self.target is not None else {"refused": [], "error": None}
        unsupported = sorted({q for k in s["refused"] for q in FEATURES[KIND_FEATURE[k]]})
        waiting = sorted(self.control.waiting) if self.target is not None else []
        return {"supported": self.supported, "unsupported": unsupported, "params": list(PARAMS),
                "error": s["error"], "waiting": waiting, "yields": self.yields and self.target is not None}

    def close(self):
        if self.worker is not None:
            self.worker.close(last=STOPS if self.target is not None else ())
            self.worker = None
