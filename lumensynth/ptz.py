"""The PTZ module (scoobiekw/MagicLumenSynth#274): one per camera, it moves a PTZ camera over
VISCA over IP (visca.py). It has no picture: the camera's picture comes in through NDI In or
Camera In as any other. Its controls are ordinary parameters, so OSC, MIDI learn, Modulators,
Presets and patches reach them with nothing more.

The camera: `address` ("host" or "host:port", 52381 by default; "auto": where the NDI source of the
NDI In in its Group is, which for a camera with both is the camera; "none": no camera) and `profile`,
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
reckoned from its speed. A reading far outside the profile's range (fits: a wrong profile, as a
Tongveo on the Sony profile, #676) places no limit on a drive, which goes every way.

VISCA or NDI (#676, docs/adr/0014): a camera that takes both is moved over VISCA first, since
readback keeps the drives within the limits and shows controllers where it is; the two answer
a stick as quickly as each other (tools/ptz_latency.py). While the head's camera doesn't answer
over VISCA (no address yet), its moves go to the NDI In in its Group over NDI instead (Handover).

Profiles (ProfileStore): built in (PROFILES), or kept in settings by name (ptz_profiles/<name>.json),
a saved one over a built-in one of its name. The patch keeps a copy of the profile its module uses
(PROFILE_FIELD), so it opens on a machine without it; a copy that differs from settings' is used
(the patch runs as saved) and the module asks which to keep (profile_state "differs"). Edits and
Learn (ptz_learn.py: the sweep, or jog and mark) change the patch's copy until it is saved to
settings. A camera whose readings don't fit a built-in
profile left as it comes (Sony is the default), and fit just one other known profile, is given that
one (matching): with the Tongveo on Sony's, a tenth of the zoom fader covered its whole zoom. That
moves nothing, happens at most once for each address, and leaves a profile that was edited or learned alone.
A profile's angles (pan_degrees, tilt_degrees) show readback in degrees and let pan and
tilt be set in them; its focal-length table shows the zoom's focal length and field of view. The
actions are OSC: /lumensynth/<ptz>/ptz/<action> (host.py), so a controller can Learn and Mark.

All camera I/O is on the client's thread (visca.Client); a frame only hands it the newest
commands. The service runs on every frame, on air or not (a module with no outputs: graph.py),
but not in a warm-up (graph.on_air False), so a live edit's off-air copy never opens a camera:
the running one is handed over (take_over).
"""
import collections
import copy
import dataclasses
import logging
import math
import os
from dataclasses import dataclass
from dataclasses import field
from dataclasses import fields

from . import ptz_learn
from . import visca
from .store import Library

log = logging.getLogger(__name__)

AXES = ("pan", "tilt", "zoom")
# What a camera can do, and the parameters each feature has: a profile's `supports` lists them,
# and the parameters of one it doesn't, or of a command the camera refuses, show as not supported.
FEATURES = {"pan_tilt": ("pan", "tilt", "pan_mode", "tilt_mode", "pan_speed", "tilt_speed"),
            "zoom": ("zoom", "zoom_mode", "zoom_speed"),
            "focus": ("focus_mode", "focus_one_push", "focus_speed"),
            "focus_position": ("focus",),       # a direct focus position (the Tongveo has none: it is driven there)
            "exposure": ("exposure", "gain", "shutter", "iris"),
            "white_balance": ("white_balance", "white_balance_one_push", "red_gain", "blue_gain"),
            "home": ("home",),
            "presets": ("preset", "recall", "store")}
FOCUSED = {"focus", "focus_position"}   # with either, the focus is read with the position
SETTINGS = ("focus_mode", "exposure", "white_balance", "gain", "shutter", "iris", "red_gain", "blue_gain")
EXPOSURE = ("exposure", "gain", "shutter", "iris")
BALANCE = ("white_balance", "red_gain", "blue_gain")
MODES = {"focus_mode": visca.FOCUS_MODES, "exposure": visca.EXPOSURE_MODES,
         "white_balance": visca.WHITE_BALANCE_MODES}
TAKE_SETTINGS = 1.5     # seconds to wait for the camera's settings before going on without them
PROFILE_SLACK = 0.05    # a reading this far past its profile's ends (a share of the range) still fits
DEADZONE = 0.02         # |speed| below this is still
LOOKAHEAD = 0.35        # seconds of travel a drive stops short of a limit: readback's lag
AUTO = "auto"           # `address`: the NDI In in the head's Group says where its source is
AUTO_EVERY = 0.5        # seconds between asking it, while it isn't known or may have changed
ZOOM_AGAIN = 1.0        # seconds a zoom drive may show no movement before it is asked for again,
ZOOM_STUCK = 4.0        # and before the host gives up and says the zoom doesn't move
ADOPT_AFTER = 1.0       # seconds without a move before readback is taken into a position
FRESH = 1.0             # seconds: readback older than this isn't trusted to move anything
MAX_STEP = 0.25         # seconds: the longest frame step a glide takes (a stall doesn't jump)
FOLLOW_LAG = 0.5        # following the zoom: seconds before a drive or a stop shows in readback (0.4-0.5 measured)
FOLLOW_EASE = 0.5       # seconds it aims to close the distance in: slower as it gets near
FOLLOW_KEEP = (0.3, 0.7)    # it keeps a drive's speed until the one it wants is this share of it slower, or faster
FOLLOW_REST = 0.15      # seconds the target holds still before the last small move onto it
FOCUS_NEAR = 0.003      # a focus driven to a position is there when it reads this close (a share of its range)
FOCUS_DRIFT = 0.005     # in manual, `focus` is left alone until the focus reads this far from it
FOCUS_SLOW = 0.008, 0.5 # and goes at this speed when this near it: readback lags it by 0.4-0.5 s
FOCUS_AGAIN = 0.5       # seconds its drive is sent again after: the Tongveo misses one now and then
FOCUS_HELD = 3.0        # seconds a focus speed may push without the focus moving: then it is at its end
FOCUS_STEP = 0.0075     # a change of `focus` this small is a step, a tap of + or -: a run timed, not watched (_steps)
FOCUS_TIME = 50.0       # seconds such a run would take end to end: the Tongveo's focus at tele, where it goes fastest
FOCUS_QUEUE = 1.0       # seconds of steps still to run beyond which it is driven to the position instead
FOCUS_TURN = 0.1        # seconds from the stop to a run the other way
FOCUS_REST = 0.2, 0.9, 0.5  # seconds after its stop until it is sent once more, readback has caught up, and it has been watched
                        # since: still moving, the stop was missed (_rest)
FOCUS_STALL = 1.5       # seconds without getting nearer: it can't get there
REFOCUS = 1.0           # seconds the zoom rests before manual focus is asked for again (Settings._keep_manual)
ZOOM_STEP = 0.025       # a change of `zoom` this small is a step, a tap of + or -: a run timed, at the slowest speed (_step_zoom)
ZOOM_NEAR = 0.004       # it is where it was asked to be when it rests this close
ZOOM_QUEUE = 0.6        # seconds of steps still to run beyond which it is followed instead (a fader, or fast taps)
ZOOM_SLACK = 0.02       # the zoom's landing: its lens rests in steps of up to 1.6% of the Tongveo's range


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
    zoom_rate: float = 6500.0   # raw units/s at the top zoom speed, where zoom_drive isn't measured
    zoom_drive: tuple = ()      # (speed 0..7, raw units/s) of a zoom drive; () (not measured): position mode
                                # glides by absolute moves. With it, it follows by drives (Drive._follow_zoom)
    step: int = 1               # the head's smallest step, in counts
    supports: frozenset = frozenset(FEATURES)       # what the camera can do (FEATURES' keys)
    pan_degrees: tuple = None   # the angles at pan's raw ends (left, right), from the spec sheet
    tilt_degrees: tuple = None  # (down, up); None: not known, so no degrees
    focal: tuple = ()           # ((raw zoom, focal length in px at 1920 wide), ...) as measured
    notes: str = ""

    def degrees(self, axis, v):
        """Module units (-1..1) -> degrees, or None without the angles."""
        ends = getattr(self, f"{axis}_degrees")
        return None if ends is None else ends[0] + (v + 1.0) / 2.0 * (ends[1] - ends[0])

    def from_degrees(self, axis, deg):
        """Degrees -> module units (not clamped), or None without the angles."""
        ends = getattr(self, f"{axis}_degrees")
        return None if ends is None else (deg - ends[0]) / (ends[1] - ends[0]) * 2.0 - 1.0

    def focal_length(self, raw_zoom):
        """The focal length in px (1920 wide) at a raw zoom, interpolated in ln f between the
        measured points (f grows faster towards tele); None without them."""
        pts = sorted(self.focal)
        if not pts:
            return None
        if raw_zoom <= pts[0][0] or len(pts) == 1:
            return pts[0][1]
        for (z0, f0), (z1, f1) in zip(pts, pts[1:]):
            if raw_zoom <= z1:
                return math.exp(math.log(f0) + (math.log(f1) - math.log(f0)) * (raw_zoom - z0) / (z1 - z0))
        return pts[-1][1]

    def to_dict(self):
        """As JSON keeps it (settings, the patch's copy)."""
        d = {}
        for f in fields(self):
            v = getattr(self, f.name)
            if isinstance(v, frozenset):
                v = sorted(v)
            elif isinstance(v, tuple):
                v = [list(x) if isinstance(x, tuple) else x for x in v]
            d[f.name] = v
        return d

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
        return getattr(self, f"{axis}_drive")

    def top(self, axis):
        """The axis's top speed in module units a second."""
        if axis == "zoom":
            return (self.zoom_drive[-1][1] if self.zoom_drive else self.zoom_rate) / self.span("zoom")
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
        """The slowest drive speed byte reaching `counts` a second (at least the table's first, at most its top)."""
        pts = self.drive_table(axis)
        for b in range(pts[0][0], pts[-1][0] + 1):
            if self.drive_rate(axis, b) >= counts - 1e-9:
                return b
        return pts[-1][0]


SONY = Profile("Sony", pan=(-2267, 2267), tilt=(-400, 1200), zoom=(0, 0x4000),
               pan_degrees=(-170.0, 170.0), tilt_degrees=(-20.0, 90.0),
               notes="Sony BRC/SRG: pan +-170 deg, tilt -20..+90 deg, zoom 0..0x4000")
TONGVEO = Profile("Tongveo", pan=(0, 25100), tilt=(0, 12480), zoom=(0, 1437), focus=(724, -4152),
                  signed=frozenset({"focus"}),
                  pan_drive=((1, 532.0), (2, 1064.0), (3, 1592.0), (4, 1913.0), (6, 2231.0), (8, 2758.0),
                             (10, 2972.0), (12, 3399.0), (14, 3700.0), (16, 3899.0), (18, 4117.0),
                             (20, 4413.0), (22, 4848.0), (24, 5363.0)),
                  tilt_drive=((1, 213.0), (2, 320.0), (3, 426.0), (4, 533.0), (6, 744.0), (8, 958.0),
                              (10, 1172.0), (12, 1380.0), (14, 1590.0), (16, 1811.0), (18, 2013.0),
                              (20, 2228.0), (23, 2230.0)),
                  zoom_rate=350.0,      # superseded by zoom_drive, measured 2026-12-22
                  zoom_drive=((0, 117.0), (1, 135.0), (2, 152.0), (3, 177.0), (4, 210.0), (5, 260.0),
                              (6, 370.0), (7, 570.0)), step=2, gain=(0, 99), shutter=(9, 27), iris=(0, 15),
                  red_gain=(0, 99), blue_gain=(0, 99),
                  supports=frozenset(FEATURES) - {"focus_position"},
                  pan_degrees=(-25100 / 96.5 / 2, 25100 / 96.5 / 2),
                  tilt_degrees=(-12480 / 90.9 / 2, 12480 / 90.9 / 2),
                  focal=((0, 3700.0), (1198, 26600.0), (1437, 56500.0)),
                  notes="Measured on #274 (2026-12-12): pan 96.5 counts/deg, tilt 90.9; drive speeds "
                        "re-measured 2026-12-21 (#676): steady counts/s 0.6-1.5 s into a drive, both ways "
                        "agreeing within 1%; tilt tops out at ~2230 from speed 20; "
                        "absolute moves ignore their speed and clamp at the end stops. Ends of every "
                        "control checked 2026-12-21 against readback and the NDI picture: gain, red and "
                        "blue gain take 0..99; shutter 7..27, 7 and 8 as bright as 9; iris takes any number, "
                        "0 closed, nothing changing above 15; focus only drives (a direct position is ignored), near 724 to "
                        "far -4152 at any zoom, ~49 units/s at speed 7 at wide and ~97 at tele (2026-12-23), and its white balance mode reads EE. Presets: a Sony-style preset reset "
                        "(81 01 04 3F 00 pp) lost a different preset on it (#274): don't send one; the "
                        "module never does")
PROFILES = {p.name.lower(): p for p in (SONY, TONGVEO)}


def profile_from_dict(d):
    """A Profile from JSON (to_dict's). Raises ValueError for one that isn't."""
    if not isinstance(d, dict):
        raise ValueError("a profile is a JSON object")
    known = {f.name for f in fields(Profile)}
    if set(d) - known:
        raise ValueError(f"a profile has no {', '.join(sorted(set(d) - known))}")
    name = d.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("a profile needs a name")
    kw = {"name": name.strip()}

    def number(x):
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x):
            raise ValueError(f"profile {name}: {x!r} isn't a number")
        return x

    for k in ("pan", "tilt", "zoom", "focus", "gain", "shutter", "iris", "red_gain", "blue_gain",
              "pan_degrees", "tilt_degrees"):
        if k not in d or (d[k] is None and k.endswith("_degrees")):
            continue
        v = d[k]
        if not isinstance(v, list) or len(v) != 2 or number(v[0]) == number(v[1]):
            raise ValueError(f"profile {name}: {k} is two different numbers")
        kw[k] = tuple(float(x) for x in v) if k.endswith("_degrees") else tuple(int(round(x)) for x in v)
    for k in ("pan_drive", "tilt_drive", "zoom_drive", "focal"):
        if k in d:
            v = d[k]
            if not isinstance(v, list) or not all(isinstance(p, list) and len(p) == 2 for p in v) \
                    or (k in ("pan_drive", "tilt_drive") and not v) or any(number(p[1]) <= 0 for p in v):
                raise ValueError(f"profile {name}: {k} is a list of [speed or zoom, value above 0]")
            kw[k] = tuple((int(round(number(p[0]))), float(p[1])) for p in v)
    for k, allowed in (("signed", ("pan", "tilt", "zoom", "focus")), ("supports", tuple(FEATURES))):
        if k in d:
            if not isinstance(d[k], list) or not set(d[k]) <= set(allowed):
                raise ValueError(f"profile {name}: {k} lists some of {', '.join(allowed)}")
            kw[k] = frozenset(d[k])
    if "zoom_rate" in d:
        kw["zoom_rate"] = float(number(d["zoom_rate"]))
        if kw["zoom_rate"] <= 0:
            raise ValueError(f"profile {name}: zoom_rate is above 0")
    if "step" in d:
        kw["step"] = max(int(round(number(d["step"]))), 1)
    if "notes" in d:
        kw["notes"] = str(d["notes"])
    if "pan" not in kw or "tilt" not in kw or "zoom" not in kw:
        raise ValueError(f"profile {name}: pan, tilt and zoom are needed")
    builtin = PROFILES.get(kw["name"].lower())
    if "zoom_drive" not in d and builtin is not None:       # a copy from before it was measured
        kw["zoom_drive"] = builtin.zoom_drive
    return Profile(**kw)


def profile_named(name):
    """The built-in profile called `name` (any case), or None."""
    return PROFILES.get(str(name or "").strip().lower())


def glide(at, want, lo, hi, reach):
    """A glide's next step from `at` towards `want`, at most `reach`, within the Range lo..hi
    (from outside it, from its nearest end). NDI In's PTZ (ndi_ptz.py) glides with it too."""
    inside = min(max(at, lo), hi)
    return inside + max(-reach, min(min(max(want, lo), hi) - inside, reach))


def fits(axis, v):
    """Whether a reading in module units is within its profile's range (and a little): one far past
    it means the profile isn't the camera's, as a Tongveo on the Sony profile reads its middle as
    pan 5.5, tilt 7.3 (#676), so it tells nothing about where the limits are."""
    lo = -1.0 if axis in ("pan", "tilt") else 0.0
    return lo - PROFILE_SLACK <= v <= 1.0 + PROFILE_SLACK


def matching(profile, readback, store):
    """The profile a camera reading raw `readback` should have instead of `profile`, or None to keep
    it: the one of the `store`'s profiles that every axis fits, when `profile` doesn't fit, is a
    built-in one as it comes, and no other one fits as well. Asked every frame until it finds one: a camera pointing where both
    fit is told apart once it moves."""
    if profile != PROFILES.get(profile.name.lower()) or any(a not in readback for a in AXES):
        return None

    def fitting(p):
        return all(fits(a, p.from_raw(a, readback[a])) for a in AXES)
    if fitting(profile):
        return None
    found = [p for p in map(store.get, store.names()) if p is not None and p.name.lower() != profile.name.lower() and fitting(p)]
    return found[0] if len(found) == 1 else None


def ranges(inst, ids=AXES):
    """The Range (Min..Max, #284) of each of `inst`'s parameters `ids`: their limits."""
    return {a: inst.values.range(inst.manifest.parameter(a)) for a in ids}


PROFILE_FIELD = "ptz_profile"   # an instance's copy of its profile, in the patch (Instance.extra)
PROFILE_FOLDER = "ptz_profiles"  # the settings folder's profiles, one <name>.json each


class ProfileStore:
    """The profiles kept in settings by name (PROFILE_FOLDER), over the built-in ones (PROFILES):
    a saved profile of a built-in's name is used instead of it. Without a settings folder (None)
    only the built-in ones. Read once, then kept (save() updates them)."""

    def __init__(self, folder):
        self.library = Library(os.path.join(folder, PROFILE_FOLDER)) if folder else None
        self._read = {}             # name (lower case) -> Profile, or None: not saved (or unreadable)
        self.generation = 0         # counts saves

    def saved(self, name):
        key = str(name or "").strip().lower()
        if key not in self._read:
            self._read[key] = None
            if self.library is not None and self.library.find(key) is not None:
                try:
                    self._read[key] = profile_from_dict(self.library.read(key))
                except (ValueError, OSError, KeyError) as e:
                    log.warning("PTZ profile %r in settings can't be read: %s", name, e)
        return self._read[key]

    def get(self, name):
        """The profile called `name` in settings, else built in, else None."""
        return self.saved(name) or profile_named(name)

    def names(self):
        if getattr(self, "_names", None) is None or self._names[0] != self.generation:
            saved = self.library.names() if self.library is not None else []
            self._names = (self.generation, sorted({p.name for p in PROFILES.values()} | set(saved), key=str.lower))
        return self._names[1]

    def save(self, profile):
        """Keep `profile` in settings under its name. Raises ValueError (no settings folder, or a
        name that can't be a file name), OSError."""
        if self.library is None:
            raise ValueError("there is no settings folder to keep profiles in")
        name = self.library.write(profile.name, profile.to_dict())
        self._read[name.lower()] = dataclasses.replace(profile, name=name)
        self.generation += 1
        return name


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
        self.following = False                  # the zoom is on its way to cmd by drives (_follow_zoom)
        self.zoom_way = 0.0                     # the drive following sent last: raw units/s, signed
        self.asked = collections.deque()        # (from when, raw units/s) of its drives and stops, FOLLOW_LAG back
        self.zoom_steps = 0.0                   # seconds of small steps still to run, tele + (_step_zoom)
        self.zoom_ran = 0.0                     # when they were last reckoned
        self.zoom_rest = None                   # after their stop, until the lens rests: (the way it drove, the readback, since when, stopped twice)
        self.zoom_to = False                    # in speed mode: on its way to a zoom that was set
        self.zoom_still = None                  # following: (the readback, since when, when last asked again)
        self.zoom_stuck = None                  # the readback of a zoom that didn't move when driven
        self.zoom_seen = (None, None)           # the zoom parameter as last seen, and what that frame took from the camera
        self.held = dict.fromkeys(AXES)         # the value an axis's parameter took from the camera,
                                                # while nothing has set it since (None: set since)

    def tolerance(self, axis):
        """How far readback may be from where the host sent it before it counts as moved:
        a few of the head's steps, or 0.1% of the range (ZOOM_SLACK for a zoom that is followed)."""
        if axis == "zoom" and self.profile.zoom_drive:
            return ZOOM_SLACK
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
        zoom_set, first = float(params["zoom"]) not in self.zoom_seen, self.zoom_seen[0] is None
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
                if self.cmd[axis] is not None and params[f"{axis}_speed"]:
                    m.adopt[f"{axis}_speed"] = 0.0      # left on in the patch: finding the camera never moves it
                continue
            if params[f"{axis}_mode"] == "speed":
                s = float(params[f"{axis}_speed"])
                s = 0.0 if abs(s) < DEADZONE else s
                if axis == "zoom":
                    self.zoom_to = not s and (self.zoom_to or zoom_set and not first)
                to = axis == "zoom" and self.zoom_to
            else:
                to = True
            if not to:
                at = self.cmd[axis] if axis in blind else a
                if at is None:
                    s = 0.0                     # readback late or lost: no limit to keep to, so no drive
                else:
                    if axis not in blind and abs(want - a) > self.tolerance(axis):
                        self._take(m, axis, a, lo, hi, now)
                    self.cmd[axis] = at
                    rate = self._rate(axis, abs(s), limit)
                    edge = hi if s > 0 else lo
                    if (s and fits(axis, at)      # a reading past the profile's ends places no limit (#676)
                            and (at + math.copysign(rate * LOOKAHEAD, s) - edge) * math.copysign(1, s) >= 0):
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
                if axis == "zoom" and p.zoom_drive and a is not None:
                    self.cmd[axis] = min(max(want, lo), hi)
                    self._zoom_set(self.cmd[axis] - c)
                else:
                    self.cmd[axis] = glide(c, want, lo, hi, limit * p.top(axis) * dt)
                self.moved_at[axis] = now
                self.pushed.add(axis)
            elif axis == "zoom" and (self.following or self._stepping()):
                pass                            # on its way there
            elif axis == "zoom" and self.zoom_to:
                self.zoom_to = False            # there, or sent there: speed mode reads it back again
            elif (a is not None and now - self.moved_at[axis] > ADOPT_AFTER
                  and abs(a - c) > self.tolerance(axis)):
                self._take(m, axis, a, lo, hi, now, moved=False)       # moved by something else
        self._pan_tilt(m, params, ranges, speeds, limit)
        if actual.get("zoom") not in (None, self.zoom_stuck):
            self.zoom_stuck = None              # it moves again
        self.zoom_seen = float(params["zoom"]), m.adopt.get("zoom")
        if self.following and (self.zoom_to or params["zoom_mode"] == "position") and actual.get("zoom") is not None:
            self._follow_zoom(m, float(actual["zoom"]), ranges["zoom"], now, limit)
        elif self._stepping() and not speeds["zoom"]:
            self._step_zoom(m, actual.get("zoom"), ranges["zoom"], now)
        else:
            self._unfollow()                    # a rocker took over, or the readback is lost
            self._zoom(m, params, ranges, speeds, limit)
        return m

    def _zoom_set(self, by):
        """`zoom` was set, `by` from where it was going: a small step more to run, or a way to follow."""
        run = by * abs(self.profile.span("zoom")) / self.profile.drive_table("zoom")[0][1]
        self.following = self.following or abs(by) > ZOOM_STEP or abs(self.zoom_steps + run) > ZOOM_QUEUE
        self.zoom_steps, self.zoom_rest = (0.0, None) if self.following else (self.zoom_steps + run, self.zoom_rest)

    def _stepping(self):
        return bool(self.zoom_steps) or self.zoom_rest is not None

    def _step_zoom(self, m, a, limits, now):
        """Run the small steps asked for: a drive at the slowest speed, ended by time, as the focus's
        are (Settings._steps), so taps a finger's pace apart are one movement. A jump to a position
        for each made the lens start and stop, and one sent during another's paused it: measured on
        the Tongveo, a second before the first showed, and past the last and back. The stop goes twice, and again
        until readback `a` rests (a missed one would run on to the lens's end), which `zoom` then takes
        unless it is as good as there."""
        way = 1 if self.profile.span("zoom") > 0 else -1        # the raw direction of tele
        going = (self.zoom_way > 0) - (self.zoom_way < 0) if self.driving["zoom"] else 0
        if going:                               # it has run since the last frame
            left = self.zoom_steps - going * (now - self.zoom_ran)
            self.zoom_steps = 0.0 if left * self.zoom_steps <= 0 and self.zoom_steps * going > 0 else left
        self.zoom_ran = now
        to = (self.zoom_steps > 0) - (self.zoom_steps < 0)
        if going and to != going:               # done, or turned round: stopped first
            self.driving["zoom"], self.zoom_rest = False, (going, None, now, False)
            self._going(0.0, now)
            self._ask(m, "zoom", visca.zoom_stop())
        elif to and not going:
            if self.zoom_rest is None or self.zoom_rest[0] == to or now - self.zoom_rest[2] >= FOCUS_TURN:
                self.driving["zoom"], self.zoom_rest = True, None
                speed, rate = self.profile.drive_table("zoom")[0]
                self._going(to * rate, now)
                self._ask(m, "zoom", visca.zoom_drive(to * way, speed))
        elif not to and self.zoom_rest is not None:
            gone, was, since, twice = self.zoom_rest
            again, caught_up, watch = FOCUS_REST
            if was is None:
                if not twice and now - since >= again:
                    m.commands["zoom"] = visca.zoom_stop()
                    self.zoom_rest = gone, None, since, True
                elif a is not None and now - since >= caught_up:
                    self.zoom_rest = gone, a, now, True
            elif a is not None and now - since >= watch:
                if abs(a - was) > 1e-4:
                    m.commands["zoom"] = visca.zoom_stop()
                    self.zoom_rest = gone, None, now, False
                else:
                    self._unfollow()
                    if abs(a - self.cmd["zoom"]) > ZOOM_NEAR:
                        self._take(m, "zoom", a, *limits, now)

    def _follow_zoom(self, m, a, limits, now, limit):
        """Take the zoom to cmd["zoom"], which may be moving (a fader), smoothly. Absolute moves in
        small steps make the lens stop and start (measured on the Tongveo: still half the time),
        and one sent during a drive pauses it, while drives change speed without a break. So: drive
        towards it, slower as it gets near, stop where the lens will come to rest on it, and once
        both rest, make up what is left with one absolute move. Readback is FOLLOW_LAG behind, so
        the travel asked for since then is counted as done."""
        p = self.profile
        if self.zoom_still is None or self.zoom_still[0] != a or not self.driving["zoom"]:
            self.zoom_still = a, now, now
        elif now - self.zoom_still[1] >= ZOOM_STUCK:            # its lens has hung, say: where it is, then
            self.zoom_stuck = a
            self.driving["zoom"] = self.zoom_to = False
            self._unfollow()
            self._ask(m, "zoom", visca.zoom_stop())
            self._take(m, "zoom", a, *limits, now)
            return
        elif now - self.zoom_still[2] >= ZOOM_AGAIN:            # lost, or the camera was turned off and on
            self.zoom_still = *self.zoom_still[:2], now
            m.commands["zoom"] = self.sent["zoom"]
            return
        table, span = p.drive_table("zoom"), p.span("zoom")
        way = 1 if span > 0 else -1             # the raw direction of tele
        left = (self.cmd["zoom"] - a) * abs(span)               # raw units to go, + towards tele
        since = now - FOLLOW_LAG
        while len(self.asked) > 1 and self.asked[1][0] <= since:
            self.asked.popleft()
        coming, until = 0.0, now
        for at, rate in reversed(self.asked):
            coming += rate * (until - max(at, since))
            until = at
        ahead = left - coming
        near, rested = table[0][1] * FOLLOW_EASE, now - self.moved_at["zoom"] >= FOLLOW_REST
        if self.driving["zoom"]:
            if ahead * self.zoom_way <= 0:
                self.driving["zoom"] = False
                self._going(0.0, now)
                self._ask(m, "zoom", visca.zoom_stop())
                return
        elif coming and abs(ahead) <= 2 * near:
            return                              # still coming to rest
        elif abs(left) <= (2 * near if rested else near):       # too near for a drive
            if rested:
                self._unfollow()
                self.moved_at["zoom"] = now
                self._ask(m, "zoom", visca.zoom_absolute(p.to_raw("zoom", self.cmd["zoom"])))
            return
        most = self._drive_byte("zoom", 1.0, limit)
        rate = min(abs(ahead) / FOLLOW_EASE, p.drive_rate("zoom", most))
        speed, (slower, faster) = abs(self.zoom_way), FOLLOW_KEEP
        if self.zoom_way * ahead > 0 and speed * (1 - slower) <= rate <= speed * (1 + faster):
            return                              # near enough: readback's steps aren't a change of speed
        byte = next((b for b in range(most, table[0][0], -1) if p.drive_rate("zoom", b) <= rate), table[0][0])
        self.driving["zoom"] = True
        self._going(math.copysign(p.drive_rate("zoom", byte), ahead), now)
        self._ask(m, "zoom", visca.zoom_drive(way if ahead > 0 else -way, byte))

    def _going(self, rate, now):
        """Note the drive (raw units/s; 0: a stop) the follow asks for from now."""
        if rate != self.zoom_way:
            self.zoom_way = rate
            self.asked.append((now, rate))

    def _unfollow(self):
        self.following, self.zoom_way, self.zoom_still = False, 0.0, None
        self.zoom_steps, self.zoom_rest = 0.0, None
        self.asked.clear()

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
        if axis == "zoom" and not p.zoom_drive:
            return (self._zoom_speed(share, limit) + 1) / 8 * p.top("zoom")
        return p.drive_rate(axis, self._drive_byte(axis, share, limit)) / p.span(axis) * (1.0 if axis == "zoom" else 2.0)

    def _drive_byte(self, axis, share, limit):
        p = self.profile
        top = p.drive_table(axis)[-1][1]
        most = p.drive_byte(axis, limit * top)
        if p.drive_rate(axis, most) > limit * top + 1e-9:
            most = max(most - 1, p.drive_table(axis)[0][0])     # never past max_speed
        return min(p.drive_byte(axis, share * limit * top), most)

    def _zoom_speed(self, share, limit):
        """A zoom drive's speed 0..7, within max_speed: as measured (zoom_drive), or taking speed p
        to go (p + 1) / 8 of the top speed."""
        if self.profile.zoom_drive:
            return self._drive_byte("zoom", share, limit)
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
        self.zoom_to = False
        self._unfollow()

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
        self.zoom_to = False
        self._unfollow()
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
    mode is auto, so switching to manual starts where autofocus left it. A camera that takes no
    direct focus position (the Tongveo) is driven to it by readback (_seek), and `focus`
    then follows where its focus is in manual too, unless it is on its way. A zoom puts the Tongveo's
    autofocus back on, so manual is asked for again after each one (_keep_manual)."""
    TRIGGERS = ("focus_one_push", "white_balance_one_push", "home", "recall", "store")

    def __init__(self, profile):
        self.profile = profile
        self.last = None            # parameter -> value as last sent or taken; None until taken
        self.asked_at = None
        self.fired = None           # the Triggers' counts as last seen
        self.against = None         # a focus speed's (way, the focus as read, since when) it hasn't moved
        self.focusing = None        # the focus drive last sent, while it drives
        self.driven = 0.0           # when that was sent
        self.stopping = None        # after its stop, until it rests: (the way it drove, the focus as read, since when, whether
                                    # the stop has been sent once more) (_rest)
        self.steps = 0.0            # seconds of small steps still to run, far + (_steps)
        self.stepped = 0.0          # and when they were last counted down
        self.stepping = False       # the last run was steps': `focus` keeps what they add up to until the lens rests
        self.goal = None            # the focus position being driven to, by a camera that takes none itself
        self.nearest = None         # how it is getting there (_seek)
        self.zoomed = (None, None)  # the zoom as last read, and since when; no time: nothing to ask for

    def _keep_manual(self, params, zoom, now, client):
        """Ask for manual focus again once a zoom, whoever moved it, has rested REFOCUS s: the
        Tongveo turns its autofocus on with any zoom and leaves it on (measured 2026-12-22), and
        by then it has focused for the new zoom, which manual holds. Not during a focus drive, which
        the zoom may have come after: once it ends."""
        last, since = self.zoomed
        if zoom != last:
            self.zoomed = (zoom, None if last is None else now)
        elif since is not None and now - since >= REFOCUS and self.focusing is None:
            self.zoomed = (zoom, None)
            if params["focus_mode"] == "manual":
                client.send("focus_mode", visca.focus_mode("manual"))

    def _can(self, feature):
        return feature in self.profile.supports

    def _seek(self, at, now):
        """The focus speed (-1..1) that takes a focus read as `at` to `goal`: slow once it is
        near. 0, and no goal any more, once it is there or past it, comes no nearer for
        FOCUS_STALL s, or isn't read (`at` None)."""
        if at is None:
            self.goal = None
            return 0.0
        off = self.goal - at
        if self.nearest is None:
            self.nearest = off, abs(off), now       # (which way it set off, how near it has come, when)
        way, near, since = self.nearest
        if abs(off) < near - 1e-4:
            self.nearest = way, abs(off), now
        elif now - since >= FOCUS_STALL:
            self.goal = None
        if abs(off) <= FOCUS_NEAR or off * way < 0:
            self.goal = None
        near, slow = FOCUS_SLOW
        return 0.0 if self.goal is None else math.copysign(slow if abs(off) <= near else 1.0, off)

    def _steps(self, now):
        """The focus speed (-1, 0 or 1) that runs the small steps asked for: each a moment at full
        speed, ended by time. Readback comes 0.4-0.5 s late, which is longer than a step takes, so
        stopping by it went up to three times as far, or not at all."""
        if self.focusing is not None:       # it has run since the last frame
            ran = self._way() * (now - self.stepped)
            self.steps = 0.0 if abs(ran) >= abs(self.steps) and ran * self.steps > 0 else self.steps - ran
        way = (self.steps > 0) - (self.steps < 0)
        if way and self.focusing is not None and way != self._way():
            return 0                        # turned round: stopped first
        if way and self.focusing is None and self.stopping is not None and self.stopping[0] != way and now - self.driven < FOCUS_TURN:
            return 0
        return way

    def _way(self):
        """The way the focus drive last sent goes: far (1) or near (-1)."""
        return 1 if self.focusing[4] & 0xF0 == visca.focus_drive(1)[4] else -1

    def _rest(self, at, manual, now, client):
        """See that a stopped focus drive has stopped: the Tongveo acknowledges a focus command and
        misses it now and then, and a lens whose stop it missed runs on to its end. So a stop is sent
        twice, and still going the way it drove once readback has caught up, it is told again, until
        it rests."""
        if self.stopping is None or at is None:
            return
        if not manual:                      # the camera focuses for itself now
            self.stopping = None
            return
        way, was, since, twice = self.stopping
        again, caught_up, watch = FOCUS_REST
        if since is None:                   # Stop's, which knows no time
            self.stopping = way, None, now, False
        elif was is None:
            if not twice and now - since >= again:
                client.send("focus_speed", visca.focus_drive(0))
                self.stopping = way, None, since, True
            elif now - since >= caught_up:
                self.stopping = way, at, now, True
        elif now - since >= watch:
            if (at - was) * way > 3e-4:
                client.send("focus_speed", visca.focus_drive(0))
                self.stopping = way, None, now, False
            else:
                self.stopping = None

    def _focus(self, params, status, now, client, limits):
        """The focus: driven by focus_speed in manual, sent to `focus` (or driven there, by a camera
        that takes no position), and read back into it. Returns the value `focus` takes, or None."""
        rb, manual, f = status["readback"], params["focus_mode"] == "manual", float(params["focus"])
        fresh = status.get("read_at") is not None and now - status["read_at"] <= FRESH
        at = min(max(self.profile.from_raw("focus", rb["focus"]), 0.0), 1.0) if "focus" in rb else None
        direct, by = self._can("focus_position"), f - self.last["focus"]
        asked = by != 0
        self.last["focus"] = f
        if self._can("focus"):
            s = float(params["focus_speed"]) if manual else 0.0
            s = 0.0 if abs(s) < DEADZONE else s
            if not s or at is None:
                self.against = None
            elif self.against is None or self.against[0] != (s > 0) or abs(at - self.against[1]) > 1e-4:
                self.against = s > 0, at, now
            elif now - self.against[2] >= FOCUS_HELD:       # at its end: no pushing on until it is let go or turned
                s = 0.0
            if s or not manual:
                self.goal, self.steps = None, 0.0
            elif asked and not direct:
                self.steps, self.stepping = self.steps + by * FOCUS_TIME, True
                if self.goal is not None or at is None or abs(by) > FOCUS_STEP or abs(self.steps) > FOCUS_QUEUE:
                    self.goal, self.nearest, self.steps, self.stepping = f, None, 0.0, False
            if self.goal is not None:
                s = self._seek(at if fresh else None, now)
            elif not s and self.steps:
                s = float(self._steps(now))
            drive = visca.focus_drive((s > 0) - (s < 0), int(math.ceil(abs(s) * 8)) - 1 if s else 0)
            if drive != self.focusing or self.goal is not None and now - self.driven >= FOCUS_AGAIN:
                if s or self.focusing is not None:
                    client.send("focus_speed", drive)
                    self.driven = now
                    self.stopping = None if s else (self._way(), None, now, False)
                self.focusing = drive if s else None
            self.stepped = now                      # every frame: a step may begin while another drive runs
            self._rest(at if fresh else None, manual, now, client)
            self._keep_manual(params, rb.get("zoom"), now, client)
        if direct and manual:
            if asked:
                client.send("focus", visca.focus_absolute(self.profile.to_raw("focus", f)))
            return None
        self.stepping = self.stepping and (self.steps != 0 or self.stopping is not None)
        if at is None or not fresh or self.goal is not None or self.stepping:
            return None                     # on its way, or readback still is
        read = min(max(at, limits[0]), limits[1])
        if abs(read - f) <= (FOCUS_DRIFT if manual else 0.002):
            return None
        self.last["focus"] = read
        return read

    def step(self, params, status, now, client, limits=(0.0, 1.0)):
        """A frame: commands sent through `client` (`limits`: focus's Min and Max); returns (values to take into parameters,
        whether the camera was sent somewhere: Home or a preset)."""
        adopt, moved = {}, False
        p, rb = self.profile, status["readback"]
        names = [n for n in SETTINGS if self._can(_feature(n))]
        if self.fired is None:
            # The Triggers' counts as of the first frame, so a Trigger fired while the camera's
            # settings are still being read (#381) is sent once they have been taken.
            self.fired = {t: params[t] for t in self.TRIGGERS}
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
            if "focus" in rb:
                adopt["focus"] = min(max(p.from_raw("focus", rb["focus"]), limits[0]), limits[1])
            self.last = {n: adopt.get(n, params[n]) for n in (*SETTINGS, "focus")}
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
        focus = self._focus(params, status, now, client, limits)
        if focus is not None:
            adopt["focus"] = focus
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
                if t in ("focus_one_push", "home", "recall"):
                    self.goal, self.steps, self.stopping = None, 0.0, None      # the camera's focus goes elsewhere now
        return adopt, moved

    def stop(self):
        """Stop: the focus drive too. Returns (commands to send now, values to take)."""
        if not self._can("focus"):
            return [], {}
        if self.focusing is not None:
            self.stopping = self._way(), None, None, False
        self.focusing, self.goal, self.steps, self.stepping = None, None, 0.0, False
        return [visca.focus_drive(0)], {"focus_speed": 0.0}

    def _value(self, name, raw):
        """A setting's raw reading as its parameter's value, or None (a mode it hasn't)."""
        if name in MODES:
            return next((k for k, b in MODES[name].items() if b == raw), None)
        return min(max(self.profile.from_raw(name, raw), 0.0), 1.0)


def _feature(param):
    return next(f for f, ps in FEATURES.items() if param in ps)


class Handover:
    """VISCA has priority, NDI is the fallback (#676, docs/adr/0014): while a PTZ head's camera
    doesn't answer over VISCA (no address, or not answering), what is done to the head is done to
    the NDI In in its Group (the performance instrument's NDI PTZ), whose source takes PTZ over
    NDI. Only changes go over, as they happen, so handing over never moves the camera by itself;
    once the camera answers over VISCA, NDI In's drives are stopped and it is left alone. No I/O:
    step() says what to set on the partner."""
    MIRRORED = ("pan_mode", "tilt_mode", "zoom_mode", "pan", "tilt", "zoom", "pan_speed", "tilt_speed",
                "zoom_speed", "max_speed", "focus_mode", "focus", "focus_speed", "preset",
                *EXPOSURE, *BALANCE)
    TAKEN = ("focus_mode", "zoom", "focus", "max_speed", *EXPOSURE, *BALANCE)   # as it begins
    TRIGGERS = ("recall", "store", "stop", "focus_one_push", "white_balance_one_push")
    SPEEDS = ("pan_speed", "tilt_speed", "zoom_speed", "focus_speed")
    FIRE = object()                         # step()'s value for a Trigger to fire

    def __init__(self):
        self.last = None                    # the head's values as last seen while handing over
        self.owed = set()                   # the settings to send again once VISCA answers: NDI may not have given them all

    @staticmethod
    def for_ndi(pid, v):
        """`v` of the head's `pid` as NDI In has it: a priority mode is auto there."""
        return "auto" if pid == "exposure" and v != "manual" else v

    def step(self, params, handing):
        """{partner parameter: value, or FIRE} for this frame: the head's changes while `handing`,
        and the speeds back to 0 the frame it stops handing."""
        if not handing:
            out = dict.fromkeys(self.SPEEDS, 0.0) if self.last is not None else {}
            self.last = None
            return out
        now = {k: params[k] for k in (*self.MIRRORED, *self.TRIGGERS) if k in params}
        last, self.last = self.last, now
        if last is None:                    # just began: from here on
            return {}
        return {k: (self.FIRE if k in self.TRIGGERS else v) for k, v in now.items() if last.get(k) != v}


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
        self.profile_state = "built-in"     # where the profile came from (report's "profile_state")
        self._resolved = None               # what the profile was resolved from, so it's done once
        self.learn = None                   # the running (or last) Learn sweep (ptz_learn.Sweep)
        self.marks = {}                     # jog and mark: (axis, end) -> raw reading, as read
        self._matched = False               # whether this camera was given a profile that fits it (matching)
        self.note = ""                      # what the last action said
        self._stops = None                  # the stop Trigger's count as last seen
        self._time = None
        self._handed = False
        self._auto = (None, None, None)     # AUTO: (the source NDI In is set to, its address, when asked)
        self.handover = Handover()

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
        profile = self._resolve(inst, params["profile"])
        address = self._address(inst, params["address"])
        if address != self.opened or profile != self.profile:
            self._open(address, profile)
        self._hand_over(inst, params)
        if self.client is None:
            return
        self.client.rate = float(params["command_rate"])
        status = self.client.status()
        now = self.client.clock()
        actual = self._actual(status, now)
        if actual and not self._matched and self.profile_known and (self.learn is None or self.learn.done) \
                and not any(self.drive.driving.values()):       # a new Drive wouldn't stop the old one's
            found = matching(profile, status["readback"], self._store())
            if found is not None:
                self._matched = True
                inst.values.set("profile", [found.name])
                self.note = f"the camera reads outside {profile.name}'s range and fits {found.name}'s: using {found.name}"
                return                      # the next frame opens with it, taking the camera's position
        stops = params["stop"]
        if self._stops is not None and stops != self._stops:
            move = self.drive.stop(actual, self._ranges(inst))
            urgent, adopt = self.settings.stop()
            self.client.urgent(move.urgent + urgent, clear=("pan_tilt", "zoom", "focus_speed"))
            adopt = {**move.adopt, **adopt}
            self._adopt(inst, adopt)
            params = {**params, **adopt}        # this frame goes on as stopped
            if self.learn is not None:
                self.client.urgent(self.learn.cancel("stopped"))
        self._stops = stops
        if self.learn is not None and not self.learn.done:
            adopt, moved = self.settings.step(params, status, now, self.client, ranges(inst, ("focus",))["focus"])
            self._adopt(inst, adopt)
            if moved:                           # Home or a preset: the camera goes there, not back
                self.client.urgent(self.learn.abandon("the camera was sent elsewhere"))
            self._learning(inst, status, now)
            return
        blind = {a for a, inquiry in (("pan", "pan_tilt"), ("tilt", "pan_tilt"), ("zoom", "zoom"))
                 if inquiry in status["unread"]}
        adopt, moved = self.settings.step(params, status, now, self.client, ranges(inst, ("focus",))["focus"])
        if moved:
            self.drive.release(params)
        self._adopt(inst, adopt)
        stuck = self.drive.zoom_stuck
        move = self.drive.step(params, self._ranges(inst), dt, now, actual, blind)
        if self.drive.zoom_stuck is not None and stuck is None:
            log.warning("PTZ %s: %s:%s acknowledges a zoom and doesn't move (at %.3f); the last commands: %s", inst.id,
                        *self.opened, self.drive.zoom_stuck, ", ".join(f"{kind} {at - now:.1f}s" for at, kind in self.client.sent[-12:]))
        for kind, payload in move.commands.items():
            self.client.send(kind, payload)
        self._adopt(inst, move.adopt)

    def _partner(self, inst):
        """The NDI In in the head's Group, or None."""
        partner_of = getattr(self.graph, "ptz_partner", None)
        return partner_of(inst.id) if partner_of is not None else None

    def _address(self, inst, text):
        """`address` as (host, port), or None. AUTO: where the source of the NDI In in the head's Group
        is, kept while NDI In is set to it, so a source that drops out for a moment (or a receiver
        closed while idle) doesn't let the camera go."""
        if str(text).strip().lower() != AUTO:
            self._auto = (None, None, None)
            return visca.parse_address(text)
        partner = self._partner(inst)
        if partner is None:
            self._auto = (None, None, None)
            return None
        wanted = self.graph.values(partner)["source"]
        source, host, asked = self._auto
        if source != wanted:
            host, asked = None, None
        if asked is None or not 0 <= self.graph.frame_time - asked < AUTO_EVERY:
            host, asked = self.graph.receives.ndi_address(partner.id, wanted) or host, self.graph.frame_time
        self._auto = (wanted, host, asked)
        return None if host is None else (host, visca.PORT)

    def _hand_over(self, inst, params):
        """NDI as the fallback (Handover): the NDI In in the head's Group, if any, gets the head's
        changes while its camera doesn't answer over VISCA. As that begins NDI In takes the head's zoom and
        focus as they are, moving nothing: what they are then turned by is how far it runs them (#865); and
        the exposure and white balance settings, which NDI sends together. NDI has no priority modes: they go
        as auto."""
        partner = self._partner(inst)
        answering = self.client is not None and self.client.status()["answering"]
        handing, began = partner is not None and not answering, self.handover.last is None
        if partner is not None:
            partner.ptz_yield = None if handing else self.graph.frame_time      # NDI In sends nothing meanwhile
        if partner is not None and handing == began:            # it begins, or it ends
            now = {k: Handover.for_ndi(k, params[k]) for k in Handover.TAKEN} if handing else {}
            had = {k: partner.values.targets[k] for k in now}
            for pid, v in now.items():
                partner.values.set(pid, [v], now=True)
            took = {k: partner.values.targets[k] for k in now}      # within its own Range
            partner.ptz_sync = {k: v for k, v in took.items() if v != had[k]}
        for pid, v in self.handover.step(params, handing).items():
            if partner is not None and partner.manifest.parameter(pid) is not None:
                if pid == "white_balance_one_push" and params["white_balance"] != "one_push":
                    continue                    # over VISCA it does nothing then; NDI's would change the mode
                v = Handover.for_ndi(pid, v)
                if pid in EXPOSURE:
                    self.handover.owed.update(EXPOSURE)
                    if pid == "exposure" and partner.values.targets[pid] == v:      # from one priority to another, or auto
                        partner.ptz_again = True
                if pid == "white_balance":       # NDI sends nothing for one_push
                    self.handover.owed.add(pid)
                partner.values.set(pid, [] if v is Handover.FIRE else [v], now=True)
        if answering and self.handover.owed:     # VISCA is back: the camera gets what NDI couldn't give it
            if self.settings.last is not None:      # else a new client, about to take the camera's own
                self.settings.last.update(dict.fromkeys(self.handover.owed))
            self.handover.owed = set()

    # ---------------------------------------------------------------- profiles
    def _store(self):
        store = getattr(self.graph, "ptz_profiles", None)
        if store is None:
            store = self.graph.ptz_profiles = ProfileStore(None)
        return store

    def _resolve(self, inst, name):
        """The profile to use: the patch's copy if it is of this name (so the patch runs as it
        was saved), else the one in settings or built in, which becomes the patch's copy; else
        Sony's, and the module says the name wasn't found."""
        store = self._store()
        raw = inst.extra.get(PROFILE_FIELD)
        key = (str(name).strip().lower(), raw, store.generation)
        if key == self._resolved:           # asked every frame
            return self.profile
        self._resolved = copy.deepcopy(key)     # so that an edit of the patch's copy in place shows
        own = None
        if raw is not None:
            try:
                own = profile_from_dict(raw)
            except ValueError as e:
                log.warning("%s: the patch's PTZ profile can't be read: %s", inst.id, e)
        kept = store.get(name)
        if own is not None and own.name.lower() == key[0]:
            self.profile_known = True
            self.profile_state = ("same" if kept == own else "patch only" if kept is None else "differs")
            return own
        if kept is not None:
            inst.extra[PROFILE_FIELD] = kept.to_dict()
            self._resolved = (key[0], copy.deepcopy(inst.extra[PROFILE_FIELD]), store.generation)
            self.profile_known, self.profile_state = True, "same"
            return kept
        self.profile_known, self.profile_state = False, "not found"
        return SONY

    def _edited(self, inst, profile, note):
        """Make `profile` the patch's copy (an edit, or what Learn found)."""
        profile_from_dict(profile.to_dict())          # still a profile (raises ValueError)
        inst.extra[PROFILE_FIELD] = profile.to_dict()
        self.note = note

    def action(self, inst, action, args):
        """A profile or Learn action (Host's /lumensynth/<ptz>/ptz/<action>): returns what it did;
        raises ValueError for one it can't do."""
        params = self.graph.values(inst)
        p, store = self.profile, self._store()
        status = self.client.status() if self.client is not None else {"readback": {}, "read_at": None}
        if action == "learn":
            what = args[0] if args else "sweep"
            if what == "cancel":
                if self.learn is None or self.learn.done:
                    raise ValueError("Learn isn't running")
                self.client.urgent(self.learn.cancel())
                return "cancelled"
            if what != "sweep":
                raise ValueError("learn sweep or learn cancel")
            if self.client is None or not status.get("answering"):
                raise ValueError("Learn needs a camera that answers")
            narrowed = [a for a in AXES if tuple(map(float, inst.values.range(inst.manifest.parameter(a))))
                        != tuple(map(float, inst.manifest.parameter(a).range))]
            if narrowed:
                raise ValueError(f"{' and '.join(narrowed)}'s Range is narrowed: widen it to sweep, or jog and mark")
            rb = status["readback"]
            if any(a not in rb for a in AXES):
                raise ValueError("Learn needs pan, tilt and zoom read back")
            share = float(params["max_speed"])         # a limit: the sweep goes no faster
            speeds = {a: min(ptz_learn.PAN_TILT_SPEED, p.drive_byte(a, share * p.drive_table(a)[-1][1]))
                      for a in ("pan", "tilt")}
            speeds["zoom"] = min(ptz_learn.ZOOM_SPEED, max(int(math.ceil(share * 8)) - 1, 0))
            self.learn = ptz_learn.Sweep({a: rb[a] for a in AXES}, self.client.clock(), speeds)
            return self.learn.status()
        if action == "mark":
            if not args or args[0] not in ptz_learn.MARKS:
                raise ValueError(f"mark {' | '.join(ptz_learn.MARKS)}")
            axis, end = ptz_learn.MARKS[args[0]]
            read_at = status.get("read_at")
            if self.client is None or read_at is None or self.client.clock() - read_at > FRESH \
                    or axis not in status["readback"]:
                raise ValueError(f"marking needs {axis} read back from the camera")
            self.marks[(axis, end)] = status["readback"][axis]
            ends = [self.marks.get((axis, e), getattr(p, axis)[e] & 0xFFFF) for e in (0, 1)]
            ranges, signed = ptz_learn.learned({axis: ends}, p.signed)
            if ranges[axis][0] == ranges[axis][1]:
                raise ValueError(f"{args[0]} is where {axis}'s other end is: move it first")
            self._edited(inst, dataclasses.replace(p, **{axis: ranges[axis]}, signed=signed),
                         f"marked {args[0]}: {axis} {ranges[axis][0]}..{ranges[axis][1]}")
            return self.note
        if action == "edit":
            fields_ = ("pan", "tilt", "zoom", "focus", "pan_degrees", "tilt_degrees")
            if len(args) != 3 or args[0] not in fields_:
                raise ValueError(f"edit {' | '.join(fields_)} <low> <high>")
            d = p.to_dict()
            d[args[0]] = [args[1], args[2]]
            self._edited(inst, profile_from_dict(d), f"{args[0]} {args[1]}..{args[2]}")
            return self.note
        if action == "save":
            name = args[0] if args else p.name
            if not isinstance(name, str):
                raise ValueError("save <name>")
            kept = store.save(dataclasses.replace(p, name=name.strip()))
            inst.extra[PROFILE_FIELD] = store.get(kept).to_dict()
            if kept != params["profile"]:
                inst.values.set("profile", [kept])
            self.note = f"saved {kept} to settings"
            return self.note
        if action == "use":
            if args[:1] == ["patch"]:
                return self.action(inst, "save", [])
            if args[:1] == ["settings"]:
                kept = store.get(params["profile"])
                if kept is None:
                    raise ValueError(f"settings have no profile {params['profile']}")
                inst.extra[PROFILE_FIELD] = kept.to_dict()
                self.note = f"using settings' {kept.name}"
                return self.note
            raise ValueError("use patch or use settings")
        if action == "degrees":
            if len(args) != 2 or args[0] not in ("pan", "tilt") or isinstance(args[1], str):
                raise ValueError("degrees pan|tilt <degrees>")
            v = p.from_degrees(args[0], float(args[1]))
            if v is None:
                raise ValueError(f"the {p.name} profile has no angles for {args[0]}")
            lo, hi = inst.values.range(inst.manifest.parameter(args[0]))
            inst.values.set(args[0], [min(max(v, lo), hi)])
            return f"{args[0]} {args[1]} deg"
        raise ValueError(f"no PTZ action {action!r}")

    def _learning(self, inst, status, now):
        """A frame of the sweep; once it is done, what it found becomes the patch's copy."""
        for payload in self.learn.step(status["readback"], status["read_at"], now):
            self.client.urgent([payload])
        if not self.learn.done:
            return
        self.drive = Drive(self.profile)        # the camera moved: take its position afresh
        if self.learn.error is None:
            ranges, signed = ptz_learn.learned(self.learn.ends, self.profile.signed)
            flat = [a for a, (lo, hi) in ranges.items() if lo == hi]
            if flat:
                self.learn.error = f"{' and '.join(flat)} didn't move"
            else:
                self._edited(inst, dataclasses.replace(self.profile, **ranges, signed=signed),
                             "learned: " + ", ".join(f"{a} {lo}..{hi}" for a, (lo, hi) in ranges.items()))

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
            self._close()                   # its stops end a sweep too: it is given up
            self.opened = address
            self.learn, self.marks = None, {}
            self._matched = False
            if address is not None:
                polled = ("pan_tilt", "zoom", *(("focus",) if FOCUSED & profile.supports else ()))
                self.client = self.client_factory(address, inquiries=polled)
        elif self.client is not None and self.drive is not None:        # the new Drive and Settings wouldn't
            if any(self.drive.driving.values()):
                self.client.urgent([visca.pan_tilt_stop(), visca.zoom_stop()])
            if self.settings.goal is not None:
                self.client.urgent([visca.focus_drive(0)], clear=("focus_speed",))
        self.profile = profile
        self.drive = Drive(profile)         # a new camera or profile: take its position afresh
        self.settings = Settings(profile)

    def take_over(self, old):
        """Carry on with the old service's camera (a live edit)."""
        for k in ("client", "opened", "drive", "settings", "profile", "profile_known", "profile_state",
                  "learn", "marks", "note", "_matched", "_stops", "_time", "handover", "_auto"):
            setattr(self, k, getattr(old, k))
        old._handed = True

    def report(self):
        """{"status", "error", "readback", "unsupported"} for the page: unsupported lists the
        parameters of what the profile says the camera can't do, or a command it refused."""
        params = {q for ps in FEATURES.values() for q in ps}
        lacking = {q for f, ps in FEATURES.items() if f not in self.profile.supports for q in ps}
        if "focus" in self.profile.supports:
            lacking.discard("focus")        # driven there instead (Settings._seek)
        about = self._about()
        if self.opened is None:
            looking = self._auto[0] is not None         # an NDI In beside it, its source not found yet
            return {"status": "No camera yet: waiting for the NDI source beside it" if looking else
                    "No camera: set its address (host or host:port)", "error": None,
                    "readback": {}, "unsupported": sorted(lacking), **about}
        host, port = self.opened
        s = self.client.status() if self.client else {"answering": False, "error": None, "readback": {},
                                                       "unsupported": [], "unread": [], "read_at": None}
        refused = {q for k in s["unsupported"] for q in (FEATURES[k] if k in FEATURES else (k,) if k in params else ())}
        rb = {axis: round(self.profile.from_raw(axis, s["readback"][axis]), 3)
              for axis in AXES if axis in s["readback"]}
        deg = {a: self.profile.degrees(a, rb[a]) for a in ("pan", "tilt") if a in rb}
        where = "  ".join(f"{a} {v:+.3f}" + (f" ({deg[a]:+.1f} deg)" if deg.get(a) is not None else "")
                          if a != "zoom" else f"{a} {v:.3f}" for a, v in rb.items())
        f = self.profile.focal_length(s["readback"]["zoom"]) if "zoom" in s["readback"] else None
        if f is not None:
            where += f"  f {f:.0f} px, {math.degrees(2 * math.atan(960 / f)):.1f} deg wide"
        if "focus" in s["readback"]:
            where += f"  focus {self.profile.from_raw('focus', s['readback']['focus']):.3f}"
        state = "answering" if s["answering"] else "not answering"
        outside = [a for a, v in rb.items() if not fits(a, v)]
        if outside:
            state += f"; {' and '.join(outside)} read outside the profile's range: is it the right profile?"
        if s["answering"] and self.drive is not None and self.drive.zoom_stuck is not None:
            state += ", but its zoom doesn't move: turn the camera off and on"
        profile = self.profile.name if self.profile_known else f"{self.profile.name} (profile not found)"
        return {"status": f"VISCA {host}:{port}, {profile}: {state}" + (f"  ·  {where}" if where else ""),
                "error": s["error"], "readback": rb, "answering": s["answering"],
                "unsupported": sorted(lacking | refused), "degrees": {a: v for a, v in deg.items() if v is not None},
                "focal": f, **about}

    def _about(self):
        """The profile and Learn, for the page: the profile as used, where it came from
        (profile_state: "same" as settings', "differs" from settings', "patch only", "not found",
        "built-in"), the profiles in settings, Learn's state, the last action's note."""
        learning = self.learn is not None and not self.learn.done
        return {"profile": self.profile.to_dict(), "profile_state": self.profile_state,
                "profiles": self._store().names(), "learning": learning,
                "learn": self.learn.status() if self.learn is not None else "", "note": self.note}

    def _close(self):
        if self.client is not None:         # stop whatever it was doing: a drive would run on
            self.client.close(last=(visca.pan_tilt_stop(), visca.zoom_stop(),
                                    *((visca.focus_drive(0),) if "focus" in self.profile.supports else ())))
        self.client = None

    def release(self):
        if not self._handed:
            self._close()
