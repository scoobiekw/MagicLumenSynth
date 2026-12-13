"""The PTZ module (scoobiekw/MagicLumenSynth#274): one per camera, it moves a PTZ camera over
VISCA over IP (visca.py). It has no picture: the camera's picture comes in through NDI In or
Camera In as any other. Its controls are ordinary parameters, so OSC, MIDI learn, Modulators,
Presets and patches reach them with nothing more.

The camera: `address` ("host" or "host:port", 52381 by default; "none": no camera) and `profile`,
the name of the camera's profile (PROFILES; unknown: Sony's, and the module says so). A profile
maps the module's pan and tilt (-1..1, left to right and down to up) and zoom (0..1, wide to
tele) onto the camera's raw VISCA range, says whether a raw reading is signed, how fast the head
goes (counts a second for each drive speed byte), its smallest step, and what the camera can do
(`supports`). Cameras don't keep to Sony's ranges: the Tongveo's pan is 0..25100, unsigned.

Each axis (pan, tilt, zoom) has a mode:
- position (`pan`, `tilt`, `zoom`): the host glides there, within `max_speed` (a share of the
  camera's top speed), sending absolute moves as it goes. Cameras ignore an absolute move's
  speed (the Tongveo does), so the host steps the target itself;
- speed (`pan_speed`, `tilt_speed`, `zoom_speed`, -1..1): the camera drives while the value is
  off zero (DEADZONE), at that share of `max_speed`, and stops when it comes back.
Pan and tilt share their VISCA commands: while either drives, the other holds (a position change
to it waits until the drive ends).

Limits are the parameters' own Range (#284: Min..Max in the patch): pan, tilt and zoom never go
outside theirs, nor does a drive, which stops LOOKAHEAD seconds of travel short of the edge
(readback is that far behind) and, if nothing else is driving, goes to the edge with an absolute
move. `max_speed` caps both modes, down to the camera's slowest drive (speed byte 1, or an eighth
of the top zoom speed); an absolute move (the glide's steps, a landing on a limit) runs at the
camera's own speed, so the glide's steps are kept small by sending them often (`command_rate`).
The Stop Trigger halts everything at once: the movement waiting
to go is dropped, stop commands go out ahead of the rate, the speeds go to 0, and the positions
take where the camera is.

Readback: the client asks for pan, tilt and zoom 5 times a second. While the host isn't driving
an axis (speed mode, or position mode with nothing sent for ADOPT_AFTER seconds), the read-back
position is written into the axis's parameter, so the module, and controllers through OSC
feedback, follow a camera moved by its own remote or a preset; switching from speed to position
then starts where the camera is. Connecting to a camera never moves it: each axis takes the
camera's position first, and the host moves an axis only once its parameter is set to something
other than what it took (so a camera reading outside its profile's range, a wrong profile, isn't
pulled in). A drive needs fresh readback to keep within the limits: without it (readback late
or lost) it stops. A camera that refuses an inquiry (visca.Client.unread) has that axis
driven blind: it starts at the parameter's value, without moving, and a drive's position is
reckoned from its speed.

All camera I/O is on the client's thread (visca.Client); a frame only hands it the newest
commands. The service runs on every frame, on air or not (a module with no outputs: graph.py),
but not in a warm-up (graph.on_air False), so a live edit's off-air copy never opens a camera:
the running one is handed over (take_over).
"""
import math
from dataclasses import dataclass, field

from . import visca

AXES = ("pan", "tilt", "zoom")
# What a camera can do, and the parameters each feature has: a profile's `supports` lists them,
# and the parameters of one it doesn't, or of a command the camera refuses, show as not supported.
FEATURES = {"pan_tilt": ("pan", "tilt", "pan_mode", "tilt_mode", "pan_speed", "tilt_speed"),
            "zoom": ("zoom", "zoom_mode", "zoom_speed"),
            "focus": ("focus_mode", "focus_one_push", "focus_speed"),
            "focus_position": ("focus",),       # a direct focus position (the Tongveo has none)
            "exposure": ("exposure", "gain", "shutter", "iris"),
            "white_balance": ("white_balance", "white_balance_one_push", "red_gain", "blue_gain"),
            "home": ("home",),
            "presets": ("preset", "recall", "store")}
SETTINGS = ("focus_mode", "exposure", "white_balance", "gain", "shutter", "iris", "red_gain", "blue_gain")
MODES = {"focus_mode": visca.FOCUS_MODES, "exposure": visca.EXPOSURE_MODES,
         "white_balance": visca.WHITE_BALANCE_MODES}
TAKE_SETTINGS = 1.5     # seconds to wait for the camera's settings before going on without them
DEADZONE = 0.02         # |speed| below this is still
LOOKAHEAD = 0.35        # seconds of travel a drive stops short of a limit: readback's lag
ADOPT_AFTER = 1.0       # seconds without a move before readback is taken into a position
FRESH = 1.0             # seconds: readback older than this isn't trusted to move anything
MAX_STEP = 0.25         # seconds: the longest frame step a glide takes (a stall doesn't jump)


@dataclass(frozen=True)
class Profile:
    """A camera's profile: raw VISCA ranges, how fast it goes, and what it can do."""
    name: str
    pan: tuple                  # raw (left, right)
    tilt: tuple                 # raw (down, up)
    zoom: tuple                 # raw (wide, tele)
    focus: tuple = (0x1000, 0xF000)     # raw (near, far)... as the camera counts it
    gain: tuple = (0x00, 0x0F)          # raw positions of the exposure and colour settings
    shutter: tuple = (0x00, 0x15)
    iris: tuple = (0x00, 0x11)
    red_gain: tuple = (0x00, 0xFF)
    blue_gain: tuple = (0x00, 0xFF)
    signed: frozenset = frozenset({"pan", "tilt"})      # readings that are signed 16-bit
    pan_drive: tuple = ((1, 5.0), (24, 1333.0))         # (speed byte, counts/s) of a drive
    tilt_drive: tuple = ((1, 5.0), (23, 1333.0))
    zoom_rate: float = 6500.0   # raw units/s at the top zoom speed
    step: int = 1               # the head's smallest step, in counts
    supports: frozenset = frozenset(FEATURES)       # what the camera can do (FEATURES' keys)
    notes: str = ""

    def span(self, axis):
        lo, hi = getattr(self, axis)
        return hi - lo

    def to_raw(self, axis, v):
        """Module units (pan, tilt -1..1; zoom, focus and the settings 0..1) -> a raw position,
        whole."""
        lo, hi = getattr(self, axis)
        u = (v + 1.0) / 2.0 if axis in ("pan", "tilt") else v
        return int(round(lo + min(max(u, 0.0), 1.0) * (hi - lo)))

    def from_raw(self, axis, raw):
        """A raw reading (unsigned 16-bit, as it came) -> module units (not clamped)."""
        if axis in self.signed:
            raw = visca.signed16(raw)
        lo, hi = getattr(self, axis)
        u = (raw - lo) / (hi - lo)
        return u * 2.0 - 1.0 if axis in ("pan", "tilt") else u

    def drive_table(self, axis):
        return self.pan_drive if axis == "pan" else self.tilt_drive

    def top(self, axis):
        """The axis's top speed in module units a second."""
        if axis == "zoom":
            return self.zoom_rate / self.span("zoom")
        return self.drive_table(axis)[-1][1] / self.span(axis) * 2.0

    def drive_rate(self, axis, byte):
        """Counts a second at drive speed `byte` (the table interpolated)."""
        pts = self.drive_table(axis)
        if byte <= pts[0][0]:
            return pts[0][1]
        for (s0, r0), (s1, r1) in zip(pts, pts[1:]):
            if byte <= s1:
                return r0 + (r1 - r0) * (byte - s0) / (s1 - s0)
        return pts[-1][1]

    def drive_byte(self, axis, counts):
        """The slowest drive speed byte reaching `counts` a second (at least 1, at most the top)."""
        pts = self.drive_table(axis)
        for b in range(pts[0][0], pts[-1][0] + 1):
            if self.drive_rate(axis, b) >= counts - 1e-9:
                return b
        return pts[-1][0]


SONY = Profile("Sony", pan=(-2267, 2267), tilt=(-400, 1200), zoom=(0, 0x4000),
               notes="Sony BRC/SRG: pan +-170 deg, tilt -20..+90 deg, zoom 0..0x4000")
TONGVEO = Profile("Tongveo", pan=(0, 25100), tilt=(0, 12480), zoom=(0, 1437), focus=(-1973, -3178),
                  signed=frozenset({"focus"}),
                  pan_drive=((1, 110.0), (8, 1550.0), (24, 2850.0)),
                  tilt_drive=((1, 110.0), (8, 1550.0), (23, 2750.0)),
                  zoom_rate=350.0, step=2, gain=(0, 99), shutter=(7, 22),
                  supports=frozenset(FEATURES) - {"focus_position"},
                  notes="Measured on #274 (2026-12-12): pan 96.5 counts/deg, tilt 90.9; "
                        "absolute moves ignore their speed and clamp at the end stops; gain takes 0..99, "
                        "shutter 7..22; focus only drives (a direct position is ignored), ~50 units/s "
                        "at speed 7, and its white balance mode reads EE")
PROFILES = {p.name.lower(): p for p in (SONY, TONGVEO)}


def profile_named(name):
    """The profile called `name` (any case), or None."""
    return PROFILES.get(str(name or "").strip().lower())


def glide(at, want, lo, hi, reach):
    """A glide's next step from `at` towards `want`, at most `reach`, within the Range lo..hi
    (from outside it, from its nearest end). NDI In's PTZ (ndi_ptz.py) glides with it too."""
    inside = min(max(at, lo), hi)
    return inside + max(-reach, min(min(max(want, lo), hi) - inside, reach))


def ranges(inst, ids=AXES):
    """The Range (Min..Max, #284) of each of `inst`'s parameters `ids`: their limits."""
    return {a: inst.values.range(inst.manifest.parameter(a)) for a in ids}


@dataclass
class Move:
    """What one frame asks of the camera: commands by kind (visca.Client slots), urgent ones
    (Stop), and the parameters to take readback into."""
    commands: dict = field(default_factory=dict)
    urgent: list = field(default_factory=list)
    adopt: dict = field(default_factory=dict)


class Drive:
    """The PTZ module's moving, without I/O: each frame step() turns its parameters, Ranges and
    the readback (module units, None where unknown) into a Move."""

    def __init__(self, profile):
        self.profile = profile
        self.cmd = dict.fromkeys(AXES)          # where the host has the camera going (module units)
        self.moved_at = dict.fromkeys(AXES, -math.inf)
        self.blocked = dict.fromkeys(AXES, 0)   # a drive held at a limit: its direction
        self.driving = {"pan_tilt": False, "zoom": False}
        self.sent = {}                          # kind -> the payload last asked for
        self.pushed = set()
        self.held = dict.fromkeys(AXES)         # the value an axis's parameter took from the camera,
                                                # while nothing has set it since (None: set since)

    def tolerance(self, axis):
        """How far readback may be from where the host sent it before it counts as moved:
        a few of the head's steps, or 0.1% of the range."""
        unit = 2.0 / self.profile.span(axis) if axis != "zoom" else 1.0 / self.profile.span(axis)
        return max(4 * self.profile.step * unit, 0.001 * (2.0 if axis != "zoom" else 1.0))

    def step(self, params, ranges, dt, now, actual, blind=frozenset()):
        """A frame: `actual` is the readback in module units (an axis missing: none fresh),
        `blind` the axes the camera can't read back."""
        m = Move()
        self.pushed = set()                     # the axes the host moves this frame
        p = self.profile
        limit = float(params["max_speed"])
        speeds = dict.fromkeys(AXES, 0.0)
        dt = min(max(dt, 0.0), MAX_STEP)
        for axis in AXES:
            lo, hi = ranges[axis]
            a = actual.get(axis)
            if axis in blind:                   # no readback: where the host reckons it is
                a = None
            want = float(params[axis])
            if self.cmd[axis] is None:          # first contact: take where the camera is
                if axis in blind:
                    self.cmd[axis] = self.held[axis] = min(max(want, lo), hi)
                elif a is not None:
                    self._take(m, axis, a, lo, hi, now)
                continue
            if params[f"{axis}_mode"] == "speed":
                s = float(params[f"{axis}_speed"])
                s = 0.0 if abs(s) < DEADZONE else s
                at = self.cmd[axis] if axis in blind else a
                if at is None:
                    s = 0.0                     # readback late or lost: no limit to keep to, so no drive
                else:
                    if axis not in blind and abs(want - a) > self.tolerance(axis):
                        self._take(m, axis, a, lo, hi, now)
                    self.cmd[axis] = at
                    rate = self._rate(axis, abs(s), limit)
                    edge = hi if s > 0 else lo
                    if s and (at + math.copysign(rate * LOOKAHEAD, s) - edge) * math.copysign(1, s) >= 0:
                        self.blocked[axis] = 1 if s > 0 else -1
                if self.blocked[axis] and (s == 0 or (s > 0) != (self.blocked[axis] > 0)):
                    self.blocked[axis] = 0      # released, or turned back
                speeds[axis] = 0.0 if self.blocked[axis] else s
                if axis in blind and speeds[axis]:      # reckon where the drive takes it
                    self.cmd[axis] += math.copysign(self._rate(axis, abs(s), limit) * dt, s)
                continue
            if axis != "zoom" and self.driving["pan_tilt"]:
                continue                        # held while the other drives
            c = self.cmd[axis]
            if self.held[axis] is not None and abs(want - self.held[axis]) < 1e-9:
                if (a is not None and now - self.moved_at[axis] > ADOPT_AFTER
                        and abs(a - c) > self.tolerance(axis)):
                    self._take(m, axis, a, lo, hi, now, moved=False)   # moved by something else
                continue                        # nothing has set it: leave the camera be
            self.held[axis] = None
            if min(max(want, lo), hi) != c:
                self.cmd[axis] = glide(c, want, lo, hi, limit * p.top(axis) * dt)
                self.moved_at[axis] = now
                self.pushed.add(axis)
            elif (a is not None and now - self.moved_at[axis] > ADOPT_AFTER
                  and abs(a - c) > self.tolerance(axis)):
                self._take(m, axis, a, lo, hi, now, moved=False)       # moved by something else
        self._pan_tilt(m, params, ranges, speeds, limit)
        self._zoom(m, params, ranges, speeds, limit)
        return m

    def _take(self, m, axis, a, lo, hi, now, moved=True):
        """Take readback `a` into the axis: where the host has it, and its parameter (clamped to
        its Range, as the parameter is), held until something sets it."""
        self.cmd[axis] = a
        self.held[axis] = m.adopt[axis] = min(max(a, lo), hi)
        if moved:
            self.moved_at[axis] = now

    def _rate(self, axis, share, limit):
        """Module units a second of a drive at `share` of max_speed (as _drive_byte sends it)."""
        p = self.profile
        if axis == "zoom":
            return (self._zoom_speed(share, limit) + 1) / 8 * p.top("zoom")
        return p.drive_rate(axis, self._drive_byte(axis, share, limit)) / p.span(axis) * 2.0

    def _drive_byte(self, axis, share, limit):
        p = self.profile
        top = p.drive_table(axis)[-1][1]
        most = p.drive_byte(axis, limit * top)
        if p.drive_rate(axis, most) > limit * top + 1e-9:
            most = max(most - 1, 1)             # never past max_speed
        return min(p.drive_byte(axis, share * limit * top), most)

    @staticmethod
    def _zoom_speed(share, limit):
        """A zoom drive's speed 0..7: (p + 1) / 8 of the top speed, within max_speed."""
        most = max(int(math.floor(limit * 8)) - 1, 0)
        return min(max(int(math.ceil(share * limit * 8)) - 1, 0), most)

    def _ask(self, m, kind, payload, quiet=False):
        """Ask for `payload` unless it was the last asked; `quiet`: only note it as sent (where
        the camera already is: taken from readback, which mustn't be sent back to it, since it
        lags a camera that something else is moving)."""
        if self.sent.get(kind) != payload:
            self.sent[kind] = payload
            if not quiet:
                m.commands[kind] = payload

    def _pan_tilt(self, m, params, ranges, speeds, limit):
        p = self.profile
        if self.cmd["pan"] is None or self.cmd["tilt"] is None:
            return
        sp, st = speeds["pan"], speeds["tilt"]
        if sp or st:
            self.driving["pan_tilt"] = True
            payload = visca.pan_tilt_drive(
                (visca.RIGHT if sp > 0 else visca.LEFT) if sp else visca.HOLD,
                (visca.UP if st > 0 else visca.DOWN) if st else visca.HOLD,
                self._drive_byte("pan", abs(sp), limit) if sp else 1,
                self._drive_byte("tilt", abs(st), limit) if st else 1)
            self._ask(m, "pan_tilt", payload)
            return
        blocked = [axis for axis in ("pan", "tilt") if self.blocked[axis]]
        if blocked:                             # held at a limit: go there exactly
            for axis in blocked:
                lo, hi = ranges[axis]
                self.cmd[axis] = hi if self.blocked[axis] > 0 else lo
                self.pushed.add(axis)
        elif self.driving["pan_tilt"]:
            self.driving["pan_tilt"] = False
            self._ask(m, "pan_tilt", visca.pan_tilt_stop())
            return
        self.driving["pan_tilt"] = False
        self._ask(m, "pan_tilt", visca.pan_tilt_absolute(p.to_raw("pan", self.cmd["pan"]),
                                                         p.to_raw("tilt", self.cmd["tilt"])),
                  quiet=not self.pushed & {"pan", "tilt"})

    def _zoom(self, m, params, ranges, speeds, limit):
        if self.cmd["zoom"] is None:
            return
        s = speeds["zoom"]
        if s:
            self.driving["zoom"] = True
            self._ask(m, "zoom", visca.zoom_drive(1 if s > 0 else -1, self._zoom_speed(abs(s), limit)))
            return
        if self.blocked["zoom"]:
            lo, hi = ranges["zoom"]
            self.cmd["zoom"] = hi if self.blocked["zoom"] > 0 else lo
            self.pushed.add("zoom")
        elif self.driving["zoom"]:
            self.driving["zoom"] = False
            self._ask(m, "zoom", visca.zoom_stop())
            return
        self.driving["zoom"] = False
        self._ask(m, "zoom", visca.zoom_absolute(self.profile.to_raw("zoom", self.cmd["zoom"])),
                  quiet="zoom" not in self.pushed)

    def release(self, params):
        """The camera was sent somewhere (Home, a preset): stop gliding, and follow it at once."""
        for axis in AXES:
            if self.cmd[axis] is not None:
                self.held[axis] = float(params[axis])
                self.moved_at[axis] = -math.inf
        self.driving = {"pan_tilt": False, "zoom": False}

    def stop(self, actual, ranges):
        """Stop: halt at once; positions take readback (or where they were sent)."""
        m = Move(urgent=[visca.pan_tilt_stop(), visca.zoom_stop()])
        for axis in AXES:
            if actual.get(axis) is not None:
                self.cmd[axis] = actual[axis]
            if self.cmd[axis] is not None:
                lo, hi = ranges[axis]
                self.held[axis] = m.adopt[axis] = min(max(self.cmd[axis], lo), hi)
            m.adopt[f"{axis}_speed"] = 0.0
            self.blocked[axis] = 0
        self.driving = {"pan_tilt": False, "zoom": False}
        self.sent = {}                          # where it stops is where it is: nothing more to send
        p = self.profile
        if self.cmd["pan"] is not None and self.cmd["tilt"] is not None:
            self.sent["pan_tilt"] = visca.pan_tilt_absolute(p.to_raw("pan", self.cmd["pan"]), p.to_raw("tilt", self.cmd["tilt"]))
        if self.cmd["zoom"] is not None:
            self.sent["zoom"] = visca.zoom_absolute(p.to_raw("zoom", self.cmd["zoom"]))
        return m


class Settings:
    """Focus, exposure, white balance, Home and presets: each setting's command goes when its
    parameter changes, each Trigger's when it fires. When the camera is found, its settings are
    read once (visca.Client.ask) and taken into the parameters, so connecting changes none of them
    (a mode outside the module's choices, such as the Tongveo's white balance EE, is left as the
    parameter has it). Focus, read back with the position, is taken into `focus` while the focus
    mode is auto, so switching to manual starts where autofocus left it."""
    TRIGGERS = ("focus_one_push", "white_balance_one_push", "home", "recall", "store")

    def __init__(self, profile):
        self.profile = profile
        self.last = None            # parameter -> value as last sent or taken; None until taken
        self.asked_at = None
        self.fired = None           # the Triggers' counts as last seen
        self.focusing = None        # the focus drive last sent while focus_speed is off zero

    def _can(self, feature):
        return feature in self.profile.supports

    def step(self, params, status, now, client):
        """A frame: commands sent through `client`; returns (values to take into parameters,
        whether the camera was sent somewhere: Home or a preset)."""
        adopt, moved = {}, False
        p, rb = self.profile, status["readback"]
        names = [n for n in SETTINGS if self._can(_feature(n))]
        if self.last is None:
            if self.asked_at is None:
                client.ask(names)
                self.asked_at = now
            missing = [n for n in names if n not in rb and n not in status["unread"]]
            if missing and now - self.asked_at < TAKE_SETTINGS:
                return adopt, moved
            for n in names:
                if n in rb:
                    v = self._value(n, rb[n])
                    if v is not None:
                        adopt[n] = v
            if self._can("focus_position") and "focus" in rb:
                adopt["focus"] = min(max(p.from_raw("focus", rb["focus"]), 0.0), 1.0)
            self.last = {n: adopt.get(n, params[n]) for n in (*SETTINGS, "focus")}
            self.fired = {t: params[t] for t in self.TRIGGERS}
            return adopt, moved
        for n in names:                         # a setting changed: send it
            v = params[n]
            if v != self.last[n]:
                self.last[n] = v
                if n in MODES:
                    sender = {"focus_mode": visca.focus_mode, "exposure": visca.exposure_mode,
                              "white_balance": visca.white_balance_mode}[n]
                    client.send(n, sender(v))
                else:
                    client.send(n, visca.setting(n, p.to_raw(n, float(v))))
        if self._can("focus"):                  # focus_speed: drive it, in manual
            s = float(params["focus_speed"]) if params["focus_mode"] == "manual" else 0.0
            s = 0.0 if abs(s) < DEADZONE else s
            drive = visca.focus_drive((s > 0) - (s < 0), int(math.ceil(abs(s) * 8)) - 1 if s else 0)
            if drive != self.focusing:
                if s or self.focusing is not None:
                    client.send("focus_speed", drive)
                self.focusing = drive if s else None
        if self._can("focus_position"):
            f = float(params["focus"])
            if params["focus_mode"] == "auto":  # autofocus: the parameter follows the camera
                if "focus" in rb:
                    read = min(max(p.from_raw("focus", rb["focus"]), 0.0), 1.0)
                    if abs(read - f) > 0.002:
                        adopt["focus"] = read
                        self.last["focus"] = read
            elif f != self.last["focus"]:
                self.last["focus"] = f
                client.send("focus", visca.focus_absolute(p.to_raw("focus", f)))
        fired = {t: params[t] != self.fired[t] for t in self.TRIGGERS}
        self.fired = {t: params[t] for t in self.TRIGGERS}
        preset = int(round(float(params["preset"])))
        for t, payload, feature in (("focus_one_push", visca.focus_one_push(), "focus"),
                                    ("white_balance_one_push", visca.white_balance_one_push(), "white_balance"),
                                    ("home", visca.home(), "home"),
                                    ("recall", visca.preset_recall(preset), "presets"),
                                    ("store", visca.preset_store(preset), "presets")):
            if fired[t] and self._can(feature):
                client.send(t, payload)
                moved = moved or t in ("home", "recall")
        return adopt, moved

    def stop(self):
        """Stop: the focus drive too. Returns (commands to send now, values to take)."""
        if not self._can("focus"):
            return [], {}
        self.focusing = None
        return [visca.focus_drive(0)], {"focus_speed": 0.0}

    def _value(self, name, raw):
        """A setting's raw reading as its parameter's value, or None (a mode it hasn't)."""
        if name in MODES:
            return next((k for k, b in MODES[name].items() if b == raw), None)
        return min(max(self.profile.from_raw(name, raw), 0.0), 1.0)


def _feature(param):
    return next(f for f, ps in FEATURES.items() if param in ps)


class PtzService:
    """The PTZ module's service ("services": ["ptz"]; see the module docstring). Sets nothing."""
    watched = False
    client_factory = visca.Client           # tests may stand one in

    def __init__(self, graph):
        self.graph = graph
        self.client = None
        self.opened = None                  # the address the client talks to
        self.drive = None
        self.settings = None
        self.profile = SONY
        self.profile_known = True
        self._stops = None                  # the stop Trigger's count as last seen
        self._time = None
        self._handed = False

    # The graph's Service interface (services.py)
    def uniforms(self, params, unit):
        return {}

    def port_uniforms(self, inst, params, unit, index):
        return {}

    def after(self, inst, params, on_air):
        pass

    def holds_history(self, params):
        return False

    def reset(self):
        self._time = None

    def idle(self, inst):
        if self.graph.on_air:               # never in a warm-up: that copy is thrown away
            self._tick(inst, self.graph.values(inst))

    def _tick(self, inst, params):
        g = self.graph
        dt = 0.0 if self._time is None else max(g.frame_time - self._time, 0.0)
        self._time = g.frame_time
        found = profile_named(params["profile"])
        self.profile_known = found is not None
        profile = found or SONY
        address = visca.parse_address(params["address"])
        if address != self.opened or profile != self.profile:
            self._open(address, profile)
        if self.client is None:
            return
        self.client.rate = float(params["command_rate"])
        status = self.client.status()
        now = self.client.clock()
        actual = self._actual(status, now)
        stops = params["stop"]
        if self._stops is not None and stops != self._stops:
            move = self.drive.stop(actual, self._ranges(inst))
            urgent, adopt = self.settings.stop()
            self.client.urgent(move.urgent + urgent, clear=("pan_tilt", "zoom", "focus_speed"))
            adopt = {**move.adopt, **adopt}
            self._adopt(inst, adopt)
            params = {**params, **adopt}        # this frame goes on as stopped
        self._stops = stops
        blind = {a for a, inquiry in (("pan", "pan_tilt"), ("tilt", "pan_tilt"), ("zoom", "zoom"))
                 if inquiry in status["unread"]}
        adopt, moved = self.settings.step(params, status, now, self.client)
        if moved:
            self.drive.release(params)
        self._adopt(inst, adopt)
        move = self.drive.step(params, self._ranges(inst), dt, now, actual, blind)
        for kind, payload in move.commands.items():
            self.client.send(kind, payload)
        self._adopt(inst, move.adopt)

    @staticmethod
    def _ranges(inst):
        return ranges(inst)

    def _actual(self, status, now):
        """Readback in module units, if fresh enough to act on."""
        rb, at = status["readback"], status["read_at"]
        if at is None or now - at > FRESH:
            return {}
        return {axis: self.profile.from_raw(axis, rb[axis]) for axis in AXES if axis in rb}

    @staticmethod
    def _adopt(inst, values):
        for pid, v in values.items():
            inst.values.set(pid, [v if isinstance(v, str) else float(v)])

    def _open(self, address, profile):
        if address != self.opened:
            self._close()
            self.opened = address
            if address is not None:
                polled = ("pan_tilt", "zoom", *(("focus",) if "focus_position" in profile.supports else ()))
                self.client = self.client_factory(address, inquiries=polled)
        self.profile = profile
        self.drive = Drive(profile)         # a new camera or profile: take its position afresh
        self.settings = Settings(profile)

    def take_over(self, old):
        """Carry on with the old service's camera (a live edit)."""
        for k in ("client", "opened", "drive", "settings", "profile", "profile_known", "_stops", "_time"):
            setattr(self, k, getattr(old, k))
        old._handed = True

    def report(self):
        """{"status", "error", "readback", "unsupported"} for the page: unsupported lists the
        parameters of what the profile says the camera can't do, or a command it refused."""
        params = {q for ps in FEATURES.values() for q in ps}
        lacking = {q for f, ps in FEATURES.items() if f not in self.profile.supports for q in ps}
        if self.opened is None:
            return {"status": "No camera: set its address (host or host:port)", "error": None,
                    "readback": {}, "unsupported": sorted(lacking)}
        host, port = self.opened
        s = self.client.status() if self.client else {"answering": False, "error": None, "readback": {},
                                                       "unsupported": [], "unread": [], "read_at": None}
        refused = {q for k in s["unsupported"] for q in (FEATURES[k] if k in FEATURES else (k,) if k in params else ())}
        rb = {axis: round(self.profile.from_raw(axis, s["readback"][axis]), 3)
              for axis in AXES if axis in s["readback"]}
        where = "  ".join(f"{a} {v:+.3f}" if a != "zoom" else f"{a} {v:.3f}" for a, v in rb.items())
        if "focus" in s["readback"] and "focus_position" in self.profile.supports:
            where += f"  focus {self.profile.from_raw('focus', s['readback']['focus']):.3f}"
        state = "answering" if s["answering"] else "not answering"
        outside = [a for a, v in rb.items() if not (-1.05 if a != "zoom" else -0.05) <= v <= 1.05]
        if outside:
            state += f"; {' and '.join(outside)} read outside the profile's range: is it the right profile?"
        profile = self.profile.name if self.profile_known else f"{self.profile.name} (profile not found)"
        return {"status": f"VISCA {host}:{port}, {profile}: {state}" + (f"  ·  {where}" if where else ""),
                "error": s["error"], "readback": rb, "answering": s["answering"],
                "unsupported": sorted(lacking | refused)}

    def _close(self):
        if self.client is not None:         # stop whatever it was doing: a drive would run on
            self.client.close(last=(visca.pan_tilt_stop(), visca.zoom_stop(),
                                    *((visca.focus_drive(0),) if "focus" in self.profile.supports else ())))
        self.client = None

    def release(self):
        if not self._handed:
            self._close()
