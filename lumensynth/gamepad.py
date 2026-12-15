"""Game controllers (#275): an Xbox-style pad's sticks, triggers and buttons drive parameters and
Triggers, learned as MIDI is (midimap.py), and kept with the MIDI mappings.

The host reads the pads itself, so they work with the page in the background or minimised, as
MIDI does: XInput through ctypes (Windows; no new dependency), polled on a thread of its own
(GamepadInput), never the frame thread. XInput has four slots, and a pad is named by its slot
("Pad 1" … "Pad 4"): a mapping names its slot, so a pad unplugged and plugged back in (into the
same slot) keeps its mappings. Other platforms have no XInput: the input says it's unavailable
(GamepadInput.status) and nothing is polled. Other controllers (DirectInput joysticks,
PlayStation pads, macOS) can come later behind the same reader: read(slot) -> PadState or None.

A pad's controls:
  axes     left_x, left_y, right_x, right_y (sticks, -1..1, up and right positive) and
           left_trigger, right_trigger (0..1)
  buttons  a, b, x, y, lb, rb, back, start, ls, rs (the sticks pressed), up, down, left, right

What the controls do (MidiMap.pad, with the mapping's own settings, see shape()):
  an axis drives a parameter's /norm (0..1 through its curve, over its Range), or a modulator's
      setting, as a MIDI CC does. Each axis mapping has a deadzone (DEADZONE: sticks 0.15,
      triggers 0), invert, and a mode:
        position  the axis is the value: a stick's middle is the middle of the Range, a
                  trigger's rest its bottom (inverted, its top);
        speed     the axis moves the value: full tilt crosses the whole Range in 1 / SPEED_RATE
                  seconds, back to the deadzone holds it where it is (PTZ pan and tilt driven
                  like a joystick).
  a button presses as a MIDI note does: it fires a Trigger, flips a toggle, or sets the one
      value it was learned with. Its release does nothing.
Nothing is sent back to a pad (no rumble or lights yet).
"""
import ctypes
import logging
import sys
import threading
import time
from typing import NamedTuple

log = logging.getLogger("lumensynth.gamepad")

PORT = "xinput"                 # the port pad mappings name, beside MIDI's "usb_midi" and "rtpmidi"
SLOTS = 4                       # XInput's slots: Pad 1 .. Pad 4
STICKS = ("left_x", "left_y", "right_x", "right_y")
TRIGGERS = ("left_trigger", "right_trigger")
AXES = STICKS + TRIGGERS
BUTTONS = ("a", "b", "x", "y", "lb", "rb", "back", "start", "ls", "rs", "up", "down", "left", "right")
MODES = ("position", "speed")
DEADZONE = {**dict.fromkeys(STICKS, 0.15), **dict.fromkeys(TRIGGERS, 0.0)}
SPEED_RATE = 0.5                # /norm a second at full tilt, in speed mode
LEARN_TILT = 0.5                # how far (past its deadzone) an axis moves to be learned
POLL_RATE = 100.0               # reads a second of the pads that are plugged in
RESCAN_EVERY = 1.0              # seconds between looks at the empty slots (XInput is slow on those)
MAX_STEP = 0.1                  # the longest step speed mode integrates (a stalled poll doesn't leap)

# XInput's button bits (XINPUT_GAMEPAD.wButtons)
_BITS = {"up": 0x0001, "down": 0x0002, "left": 0x0004, "right": 0x0008, "start": 0x0010,
         "back": 0x0020, "ls": 0x0040, "rs": 0x0080, "lb": 0x0100, "rb": 0x0200,
         "a": 0x1000, "b": 0x2000, "x": 0x4000, "y": 0x8000}
_DLLS = ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll")
UNAVAILABLE = "game controllers are read through XInput, which only Windows has"


def pad_name(slot):
    return f"Pad {slot}"


class PadState(NamedTuple):
    """One read of a pad: its axes ({name: value}, sticks -1..1, triggers 0..1) and the
    buttons held (a frozenset of names)."""
    axes: dict
    buttons: frozenset


def shape(axis, raw, deadzone=None, invert=False):
    """An axis's value after its deadzone and invert: a stick's -1..1, a trigger's 0..1
    (inverted, -1..0, so that speed mode drives it down). Inside the deadzone it is 0; past it
    the rest of the travel is spread over the whole range, so the value still reaches 1."""
    dz = DEADZONE[axis] if deadzone is None else deadzone
    mag = abs(raw)
    v = 0.0 if mag <= dz else min((mag - dz) / (1 - dz), 1.0) * (1 if raw > 0 else -1)
    return -v if invert else v


def position(axis, v, invert=False):
    """Where a shaped axis value (shape()) puts a parameter in position mode: its /norm 0..1."""
    if axis in TRIGGERS:
        return 1 + v if invert else v
    return (v + 1) / 2


# ------------------------------------------------------------ XInput (Windows)
class _Gamepad(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte),
                ("bRightTrigger", ctypes.c_ubyte), ("sThumbLX", ctypes.c_short),
                ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short)]


class _State(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_uint), ("Gamepad", _Gamepad)]


def decode(g):
    """A PadState from an XINPUT_GAMEPAD (or anything with its fields)."""
    def stick(v):
        return max(v / 32767, -1.0)
    axes = {"left_x": stick(g.sThumbLX), "left_y": stick(g.sThumbLY),
            "right_x": stick(g.sThumbRX), "right_y": stick(g.sThumbRY),
            "left_trigger": g.bLeftTrigger / 255, "right_trigger": g.bRightTrigger / 255}
    return PadState(axes, frozenset(name for name, bit in _BITS.items() if g.wButtons & bit))


class XInput:
    """Reads XInput's slots: read(slot) is the pad in slot 1..4 now (a PadState), or None if none
    is plugged in. .error says why there is nothing to read (not Windows, no XInput DLL)."""

    def __init__(self):
        self.error = ""
        self._get = None
        if sys.platform != "win32":
            self.error = UNAVAILABLE
            return
        for name in _DLLS:
            try:
                dll = ctypes.WinDLL(name)
            except OSError:
                continue
            self._get = dll.XInputGetState
            self._get.argtypes = [ctypes.c_uint, ctypes.POINTER(_State)]
            self._get.restype = ctypes.c_uint
            return
        self.error = "no XInput DLL found (" + ", ".join(_DLLS) + ")"

    @property
    def available(self):
        return self._get is not None

    def read(self, slot):
        if self._get is None:
            return None
        state = _State()
        if self._get(slot - 1, ctypes.byref(state)) != 0:   # ERROR_DEVICE_NOT_CONNECTED
            return None
        return decode(state.Gamepad)


# ------------------------------------------------------------ the polling thread
class GamepadInput:
    """Polls the pads off the frame thread and hands what they do to the host's MIDI map
    (MidiMap.pad, MidiMap.pad_gone). reader: XInput, or a stand-in with .available, .error and
    read(slot); clock: the seconds speed mode integrates over (tests set their own and call
    poll() themselves instead of start())."""

    def __init__(self, midi_map, reader=None, clock=time.monotonic):
        self.midi_map = midi_map
        self.reader = XInput() if reader is None else reader
        self.clock = clock
        self._held = {}                 # slot -> the buttons held at the last read, for a plugged-in pad
        self._last = None               # when poll() last ran
        self._next_scan = float("-inf")
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def status(self):
        """For the page: {"available", "error", "pads": [{"slot", "name"}] (those plugged in)}."""
        with self._lock:
            slots = sorted(self._held)
        return {"available": self.reader.available, "error": self.reader.error,
                "pads": [{"slot": s, "name": pad_name(s)} for s in slots]}

    def poll(self):
        """One read of the pads: what moved goes to the MIDI map. Empty slots are looked at only
        every RESCAN_EVERY seconds."""
        if not self.reader.available:
            return
        now = self.clock()
        dt = 0.0 if self._last is None else min(max(now - self._last, 0.0), MAX_STEP)
        self._last = now
        scan = now >= self._next_scan
        if scan:
            self._next_scan = now + RESCAN_EVERY
        for slot in range(1, SLOTS + 1):
            plugged = slot in self._held
            if not plugged and not scan:
                continue
            state = self.reader.read(slot)
            if state is None:
                if plugged:
                    with self._lock:
                        del self._held[slot]
                    log.info("%s unplugged", pad_name(slot))
                    self.midi_map.pad_gone(slot)
                continue
            if not plugged:
                log.info("%s plugged in", pad_name(slot))
            pressed = state.buttons - self._held.get(slot, state.buttons)   # a pad's first read presses nothing
            with self._lock:
                self._held[slot] = state.buttons
            self.midi_map.pad(slot, state.axes, pressed, dt)

    def start(self):
        """Poll on a thread of its own (POLL_RATE a second); nothing on platforms without XInput."""
        if not self.reader.available or self._thread is not None:
            if not self.reader.available:
                log.info("Game controllers: %s", self.reader.error)
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="gamepad", daemon=True)
        self._thread.start()

    def close(self):
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(2.0)

    def _run(self):
        while not self._stop.wait(1 / POLL_RATE):
            try:
                self.poll()
            except Exception:                   # a bad read never ends the polling
                log.exception("Game controller poll failed")
