"""MIDI mapping (#72): a controller's CCs set parameters and its notes and buttons fire Triggers.

Learn mode maps by moving the control once: learn(address) waits for the next message that fits
the target, binds it, and stops learning (cancel() stops it without binding, and so does
LEARN_TIMEOUT seconds with nothing bound, #408: a learn left armed would take the next control
touched, possibly mid-show).
  a parameter (/lumensynth/<instance>/<param>, a float or a choice), or a modulator's depth,
      rate, min or max, or a Follower's gain, attack or release (/lumensynth/<instance>/<param>/mod/<setting>):
      the next CC that moves. Its values
      0-127 then set the target's /norm (0..1 through its curve, over its Range), so they glide as any change
      does.
  a toggle (/lumensynth/<instance>/<param>): the next note or CC press. A note on then flips
      it; a CC sets it on above 0 and off at 0 (a latching switch, or held while pressed).
  a Trigger (/lumensynth/<instance>/<trigger>, or /lumensynth/tap), or a rate's ÷2 or ×2 button
      (/lumensynth/<instance>/<rate>/halve or /double): the next note or CC press.
      A note on (velocity above 0) or a CC above 0 then fires it, with the Trigger's own quantize;
      note offs and a button's release (CC 0) do nothing. A Trigger fired with arguments
      (Host.triggers() "args": a Group's swap, the library Group's name; a Router's look, its input
      and the name) is learned with them, and each set of arguments is a target of its own.
  one value of a parameter (learn(address, value=v), e.g. a Router's /program 3: a button that
      cuts input 3 to Program): the next note or CC press. Pressing it then sets that value.
The message that binds a control only binds it. One control drives one target (a target being
its address with its args or its value) and a target has one control: binding either replaces
the mapping it had.

A control is its port (the MIDI source's id: "usb_midi" or "rtpmidi"), the message ("cc" or
"note"), its channel (1-16) and number (0-127). Mappings are the host's, not the patch's: kept
in the settings folder by target address, which names the instance and the parameter or
Trigger, so a controller works with any patch built on the same rig. A mapping whose target the
running patch lacks is kept and does nothing.

    midi_mappings.json  {"format": 1, "mappings": [{"target": "/lumensynth/pattern1/spacing",
                         "port": "usb_midi", "message": "cc", "channel": 1, "number": 7}, ...]}
                        a value's mapping has its "value" too (a number, or a choice's name)

A MIDI input's messages are applied once a frame, as OSC's are (#329): arrived(), on the input's
thread, keeps each with the time it came, and the next frame applies them all before it does
anything else (Host.set_time), in order. So a message acts on the frame after it came, never
later, and a fader's hundreds a second cost a frame one round of feedback, not a hold of the
Host's lock each. A run of CCs moving parameters goes as one batch; a press (a note, a button, a
toggle) goes by itself, since what it changes may move a fader's target, whose control is then
sent where it went. With no frames running they are applied as they come, and LATE seconds after
the frames stopped, those still waiting are too.

Game controllers (#275, gamepad.py) learn and map here too, so one learn takes whichever is
touched first, a MIDI control or a pad's: an axis moved past gamepad.LEARN_TILT binds what a CC
binds, a button pressed what a note binds. Their mappings sit in the same file, by XInput slot:
    {"target", "port": "xinput", "message": "axis", "pad": 1, "control": "left_x",
     "deadzone": 0.15, "invert": false, "mode": "position"}     (set_pad changes the last three)
    {"target", "port": "xinput", "message": "button", "pad": 1, "control": "a"}

DMX learn (#596): a lighting console's channel, over Art-Net or sACN (dmx.py's DmxIn, on the
universes the DMX pane watches), learns and maps here too, in the same learn: a channel that
moves DMX_LEARN_STEP (of 255) or more from its value when learn was armed binds what a CC binds,
and for a press target (a toggle, Trigger or value) one that crosses up past half binds it.
    {"target", "port": "artnet" | "sacn", "message": "dmx", "universe": 0, "channel": 12,
     "fine": false}                                             (set_dmx changes or adds one)
A channel sets its target's /norm as a CC does, 0..255 as 0..1, or with "fine" that channel
(coarse) and the next (fine) as 0..65535. A toggle is on above half and off below, set as the
channel crosses half; a Trigger fires, and a value is set, as it crosses up past half. Consoles
resend every channel all the time, so a mapping applies only when its channel's value changes, and
the first value heard is only recorded: at start, when a sender that was quiet comes back
(DmxIn's `fresh`), and just after a learn or a typed change, so opening the app or a console
reconnecting never yanks the rig. No pickup: the latest change from anywhere wins. A target has
one MIDI-or-pad control and one DMX channel: binding one kind replaces only that kind's mapping.
No feedback goes to the console. DmxIn also watches every universe a DMX mapping uses
(on_dmx_universes), even one taken off the DMX pane's list.

The global switch (#580, View > MIDI input, as Resolume has): with `enabled` False, mapped MIDI
controls and game controllers move nothing (the OSC monitor shows each as not applied, "MIDI input
is off"), for safety and while editing; a control moved is sent its target's state back. Learn still binds, since choosing a control is what
editing is, and feedback still goes out, so LEDs and motorised faders show what the host is
doing; the switch only stops input. A pad's position-mode axis starts again from where it is
when the switch comes back on, so nothing jumps. View > DMX input (`dmx_enabled`, #596) is DMX
mappings' and DMX learn's own switch: off, a channel moves nothing and binds nothing (Followers
and DMX In boxes read DMX as ever: they are the patch's own wiring).

Feedback (#73): the host sends MIDI back to the mapped controls over the port they came from
(the MIDI inputs connect() their port's way back), so LEDs and rings follow the host whoever
changed it (OSC, the page, a Preset, a Take landing). After every control change
(Host.control_listeners) the state of each mapped control, or of those whose parameters the change
named, is compared with what it was last sent, and only what changed goes out. AGAIN seconds after
a change that named its parameters every control is looked at once more, in the frames' spare time,
so a light that follows something else the change moved isn't left behind:
  a CC mapped to a parameter: its value, 0-127 along the parameter's curve (its /norm), as set
      (where a glide goes, without a Modulator's swing); to a modulator's setting: that, 0-127
      along its /norm (nothing while the parameter has no modulator with that setting)
  a toggle's note or CC: 127 (lit) while it is on, else 0
  a value's note or CC (a Router's input buttons): 127 (lit) while the parameter has that value,
      else 0; a note as a note on with that velocity
  a Trigger's control: nothing
A CC isn't sent back the value it just sent (as with OSC feedback: motorised faders would
fight the hand), unless the host refused the last of it (a source a Matrix's Filter leaves out): then
it is sent where the host is. A port that connects is sent every one of its controls' state.
Feedback is decided under the map's own lock from a reading of the Host (Host.control_readings:
the Host's lock stays in the Host, #724), on whichever thread changed something, often the frame
thread: the messages queue, and a thread of their own sends them, so a slow or stuck
device never holds the host up. A control's newer state replaces one still queued.
"""
import logging
import os
import threading
import time
from collections import deque
from typing import NamedTuple

import numpy as np

from . import background
from . import dmx as dmx_in
from . import gamepad
from .messages import address_key
from .modulators import NORM_SETTINGS
from .old_names import american
from .params import SCALES
from .store import read_json
from .store import write_json

log = logging.getLogger("lumensynth.midi")
MAPPINGS_FILE = "midi_mappings.json"
MAPPINGS_FORMAT = 1
LEARN_TIMEOUT = 10.0                  # seconds learn() waits for a control before it gives up
LATE = 0.5                            # seconds a message waits for a frame before it is applied without one
AGAIN = 1.0                           # seconds after a change that named its parameters that every light is looked at
CC, NOTE_ON, NOTE_OFF = 0xB0, 0x90, 0x80
OFF = "MIDI input is off"            # the OSC monitor's why, while the switch is off (#580)
DMX = "dmx"                           # a DMX mapping's message (#596)
DMX_SOURCE = "DMX"                    # what the OSC monitor calls a DMX mapping's changes
DMX_OFF = "DMX input is off"          # its why, while View > DMX input is off
DMX_LEARN_STEP = 4                    # of 255: how far a channel moves from its value at arming to bind
NORM_TYPES = ("float", "choice")      # parameter types a CC maps to (through /norm)
LEARNABLE_TYPES = (*NORM_TYPES, "toggle", "trigger")
LEARNABLE_MOD = tuple(k for k in ("depth", "rate", "gain", "attack", "release", "min", "max") if k in NORM_SETTINGS)   # learned at <param>/mod/<k>


def learnable():
    """What MIDI learn takes, for the page (/api/config): parameter types, and the modulator
    settings learned at <param>/mod/<setting>."""
    return {"types": list(LEARNABLE_TYPES), "mod": list(LEARNABLE_MOD)}


class Learning(NamedTuple):
    """What learn() is waiting to bind: the target address, the arguments it fires that Trigger
    with, or the value it sets; and when it gives up (MidiMap.clock's time)."""
    target: str
    args: list
    value: object = None
    until: float = float("inf")
    alike: frozenset = frozenset()      # the targets kept that are this one (MidiMap._alike)


class _Move(NamedTuple):
    """A MIDI control moved or pressed: its control's key (MidiMap._control), whether it is a press
    (a note on, a CC above 0), the value it sent (0-127) and when it came (the host's seconds, or None)."""
    key: tuple
    pressed: bool
    value: int
    at: float | None


def _pressed(status, d1, d2):
    """A channel message's (control (message, channel, number), whether it is pressed), or None for
    one that drives nothing: a note off (or a note on at 0), and everything but notes and CCs."""
    kind, channel = status & 0xF0, (status & 0x0F) + 1
    if kind == NOTE_ON and d2 > 0:
        return ("note", channel, d1), True
    return (("cc", channel, d1), d2 > 0) if kind == CC else None


def _american(value):
    return american(value) if isinstance(value, str) else value


class MidiMap:
    def __init__(self, host, folder):
        """host: the Host the mappings control. folder: the settings folder the mappings are
        kept in; None keeps them only while the host runs."""
        self.host = host
        self.path = None if folder is None else os.path.join(folder, MAPPINGS_FILE)
        self._lock = threading.RLock()  # the map's own state below; the host is never asked while it's held
        self._learning = None           # a Learning while learn() waits for a control, or None
        self.clock = time.monotonic     # learning's clock (tests set their own)
        self.error = ""                 # why the saved mappings couldn't be read or written
        self._mappings = self._read()
        self._outputs = {}              # port -> send(status, d1, d2): feedback's way back
        self._sender = FeedbackSender()
        self._shown = {}                # control -> the state it was last sent
        self._shown_at = {}             # control -> the host's revision show() last read its state at
        self._moving = {}               # thread id -> the controls whose messages it is handling
        self.waiting = deque()          # (port, status, d1, d2, when it came): MIDI kept for the next frame
        self._came = threading.Event()  # something was kept: _apply_late looks that a frame took it
        self._late = None               # its thread, from the first message kept
        self._named = threading.Event()     # a change named its parameters: _show_all looks at every light
        self._all = None                # its thread, from the first such change
        self._closed = False            # the host is closing
        self._stop = threading.Event()  # set then
        self._pad_at = {}               # a pad axis's control -> the /norm it last put its target at (position mode)
        self._pad_speed = {}            # a pad axis's control -> (where speed mode has moved its target to,
                                        #   where the target landed: a choice's step)
        self._pad_axes = {}             # slot -> its axes at the last read
        self.enabled = True             # the global MIDI input switch (#580): False, mapped controls move nothing
        self.dmx_enabled = True         # View > DMX input (#596): False, DMX mappings and DMX learn do nothing
        self._dmx_at = {}               # a DMX mapping's control -> its channel's value last heard (0..255, 0..65535 fine)
        self._dmx_base = {}             # (protocol, universe) -> its channels at the first packet since learn() armed
        self.on_dmx_universes = None    # f(dmx_universes): told when DMX mappings change (DmxIn.watch_also)
        host.control_listeners.append(self.show)

    def _readings(self, targets, params=None):
        """{target: Host ControlReading or None} for `targets` (with `params`, those of these
        parameters only), read in one go. Never called with
        self._lock held: whoever holds the host's lock may call in here (show, as a listener), so
        the host's lock always comes first."""
        return self.host.control_readings(set(targets), params)

    # ------------------------------------------------------------ learning
    @property
    def learning(self):
        """The Learning learn() waits on, or None: none was asked for, it bound a control, it
        was cancelled, or LEARN_TIMEOUT passed (its .until)."""
        with self._lock:                # the page's polling reads it too: a new learn() isn't cleared
            found = self._learning
            if found is not None and self.clock() >= found.until:
                self._learning = None
                log.info("MIDI learn for %s timed out", found.target)
                return None
            return found

    def learn(self, address, args=None, value=None):
        """Bind the next fitting message (see the module docstring) to the parameter or Trigger
        at `address` (fired with `args`, for a Trigger that takes them), or with `value` to
        setting the parameter to that value. Raises ValueError if the running patch has no such
        parameter or Trigger, it is a parameter a CC can't set, the arguments don't fit, or
        `value` isn't one of its values."""
        target, args, value = self._target(address, args, value)
        alike = self._alike(target)
        with self._lock:
            self._learning = Learning(target, args, value, self.clock() + LEARN_TIMEOUT, alike)
            self._dmx_base = {}         # each universe's channels as the next packet brings them

    def _target(self, address, args, value):
        """(target, args, value) for learn() and set_dmx(), checked (see learn's ValueErrors)."""
        target, args = address_key(str(address)), list(args or [])
        reading = self._readings([target])[target]
        takes = reading.trigger_args if reading is not None else None
        if value is not None:
            if args:
                raise ValueError("a value and arguments can't both be learned")
            takes = None
        elif takes is not None and len(args) != len(takes):
            raise ValueError(f"{address} is fired with {len(takes)} arguments ({', '.join(takes) or 'none'})")
        elif takes is None and args:
            raise ValueError(f"{address} isn't a Trigger fired with arguments")
        if takes is None:
            if reading is None or reading.type is None:
                raise ValueError(f"no parameter or Trigger {address} in the patch")
            if value is not None:
                given = value
                value = self.host.coerce_value(target, value) if reading.suffix == "" else None
                if value is None:
                    raise ValueError(f"{given!r} isn't a value of {address}")
            elif _kind(reading) not in ("norm", "toggle", "trigger"):
                raise ValueError(f"MIDI can't set {address}")
        return target, args, value

    def cancel(self):
        """Stop learning without binding anything."""
        with self._lock:
            self._learning = None

    def clear(self, address, args=None, value=None, kind=None):
        """Remove the mappings to `address` (with `args`, or to that `value` of it): both its
        MIDI-or-pad control and its DMX channel, or with `kind` "midi" or "dmx" only that one;
        False if there was none."""
        alike, args = self._alike(address_key(str(address))), list(args or [])
        with self._lock:
            kept = [m for m in self._mappings if not self._drives(m, alike, args, value)
                    or kind not in (None, _family(m))]
            if len(kept) == len(self._mappings):
                return False
            self._mappings = kept
            self._write()
        self._tell_universes()
        return True

    def set_dmx(self, address, args=None, value=None, protocol=None, universe=None, channel=None, fine=None):
        """Change the DMX channel mapped to `address` (with `args`, or that `value`), or map one
        to it, typed rather than learned (the DMX pane, for channels an LD gives over comms):
        its protocol ("artnet" or "sacn"), universe, channel (1-512) or fine (16-bit); None leaves
        one as it is, and a new mapping needs the first three. The channel's next value is only
        recorded. Raises ValueError if the target can't be learned or the channel doesn't fit."""
        changes = {k: v for k, v in (("port", protocol), ("universe", universe), ("channel", channel),
                                     ("fine", fine)) if v is not None}
        target, args, value = self._target(address, args, value)
        alike = self._alike(target)
        with self._lock:
            old = next((m for m in self._mappings if self._drives(m, alike, args, value) and _family(m) == DMX), None)
            if old is None:
                if not {"port", "universe", "channel"} <= set(changes):
                    raise ValueError(f"no DMX channel is mapped to {address}: give its protocol, universe and channel")
                old = {"target": target, **({"args": args} if args else {}),
                       **({"value": value} if value is not None else {}), "port": "", "message": DMX, "fine": False}
            new = {**old, **changes}
            if not _valid(new) or new["port"] not in dmx_in.PROTOCOLS:
                raise ValueError(f"that isn't a DMX channel: {changes}")
            control = self._control(new)
            kept = [m if m is not old else new for m in self._mappings
                    if m is old or self._control(m) != control]
            self._mappings = kept if old in self._mappings else kept + [new]
            self._dmx_at.pop(control, None)             # its next value is only recorded
            self._write()
        self._tell_universes()

    def set_pad(self, address, args=None, value=None, deadzone=None, invert=None, mode=None):
        """Change the pad axis mapped to `address` (with `args`, or that `value`): its deadzone
        (0..<1), invert, or mode ("position" or "speed"); None leaves one as it is. Raises
        ValueError if no pad axis is mapped to it, or a setting doesn't fit."""
        alike, args = self._alike(address_key(str(address))), list(args or [])
        changes = {k: v for k, v in (("deadzone", deadzone), ("invert", invert), ("mode", mode)) if v is not None}
        with self._lock:
            m = next((m for m in self._mappings if self._drives(m, alike, args, value)
                      and m["message"] == "axis"), None)
            if m is None:
                raise ValueError(f"no game controller axis is mapped to {address}")
            if not _valid({**m, **changes}):
                raise ValueError(f"those settings don't fit a game controller axis: {changes}")
            m.update(changes)
            self._pad_speed.pop(self._control(m), None)
            self._pad_at.pop(self._control(m), None)    # the next read only says where it is
            self._pad_axes.pop(m["pad"], None)          # and isn't skipped as unchanged
            self._write()

    def forget(self, addresses):
        """Remove every mapping to the parameters at `addresses` (their values, modulator settings
        and /norm too): parameters that went for good, such as a removed surface's, whose address
        could come back for another."""
        keys = {address_key(str(a)) for a in addresses}
        if not keys:
            return
        with self._lock:
            kept = [m for m in self._mappings if not any(m["target"] == k or m["target"].startswith(k + "/")
                                                         for k in keys)]
            if len(kept) != len(self._mappings):
                self._mappings = kept
                self._write()
        self._tell_universes()

    def mappings(self):
        """The mappings, in the order they were learned: [{"target", "port", "message",
        "channel", "number"} (a game controller's: "pad" and "control" for those two; a DMX
        channel's: "universe", "channel" and "fine"; see the module docstring), with "args" for a Trigger fired with arguments or "value" for a
        value's."""
        with self._lock:
            found = [dict(m) for m in self._mappings]
        for m in found:                     # one learned in 0.3, as the running patch calls its target now
            if american(m["target"]) != m["target"]:
                m["target"] = self.host.address_now(m["target"])
        return found

    # ------------------------------------------------------------ messages
    def arrived(self, port, status, d1, d2, at=None):
        """A channel message from a MIDI source, on its reader's thread (midi.MidiClockSource's
        listeners), `at` the host's seconds as it came: kept for the next frame (apply_waiting), or
        applied now while none run."""
        if _pressed(status, d1, d2) is None:
            return
        self.waiting.append((port, status, d1, d2, at))
        if not self.host.frames_elsewhere():
            self.apply_waiting()
            return
        if self._late is None:
            with self._lock:
                if self._late is None and not self._closed:
                    self._late = threading.Thread(target=self._apply_late, name="midi-late", daemon=True)
                    self._late.start()
        if not self._came.is_set():
            self._came.set()

    def apply_waiting(self):
        """Apply the messages kept so far, in the order they came: at a frame's start
        (Host.set_time), or from arrived and _apply_late with no frames running. Taken and applied
        in one hold of the Host's lock, so two threads never apply them out of order."""
        self.host.read(lambda: self.messages([self.waiting.popleft() for _ in range(len(self.waiting))]))

    def _apply_late(self):
        """On a thread of its own: LATE after a message was kept, apply what no frame has taken (the
        frames stopped as it came)."""
        while not self._closed:
            self._came.wait()
            self._came.clear()
            while (oldest := self._oldest()) is not None and not self._stop.wait(LATE):
                if self._oldest() is oldest:
                    self.apply_waiting()

    def _oldest(self):
        try:
            return self.waiting[0]
        except IndexError:                  # none (or a frame has just taken it)
            return None

    def message(self, port, status, d1, d2, at=None):
        """One channel message, applied now (messages)."""
        self.messages([(port, status, d1, d2, at)])

    def messages(self, batch):
        """Channel messages [(port, status, d1, d2, when it came or None)], in order: each learned, or
        applied to its mapping's target (see the module docstring on what goes together). One that
        fails is logged, and those after it are still applied."""
        found = [_Move((port, *press[0]), press[1], d2, at) for port, status, d1, d2, at in batch
                 if (press := _pressed(status, d1, d2)) is not None]
        while found:
            try:
                found = found[self._apply_first(found):]
            except Exception:
                log.exception("a MIDI message")
                found = found[1:]           # (a run of faders' others are set again: to where they are)

    def _apply_first(self, moves):
        """Apply the first of `moves` ([_Move]) that does something, with those after it that go
        together with it; how many it dealt with."""
        keys = {move.key for move in moves}
        with self._lock:                # what to read of the host: the learn's target, the mappings'
            learning = self.learning
            mapped = {c: m for m in reversed(self._mappings) if (c := self._control(m)) in keys}
        if learning is None and not mapped:
            return len(moves)
        readings = self._readings([m["target"] for m in mapped.values()]
                                  + ([learning.target] if learning is not None else []))
        sends, going, refused, used = [], [], [], 0     # going: the moves that sent `sends`
        with self._lock:
            learning = self.learning    # read once: it may time out while this runs
            first = moves[0]
            bound = (learning is not None and learning.target in readings
                     and self._learn(learning, readings[learning.target], first.key[0], first.key[1:], first.pressed))
            if bound:
                going, used, moves = [first], 1, []
            for move in moves:
                m, send = mapped.get(move.key), None
                if m is not None and m["target"] in readings and self.enabled:
                    kind = _kind(readings[m["target"]])
                    send, fader = self._send(m, kind, move), kind == "norm" and "value" not in m
                elif m is not None and m["target"] in readings:
                    self._shown.pop(move.key, None)
                    refused.append((m["target"], move))
                if send is not None and sends and not (fader and move.key[0] == going[0].key[0]):
                    break                   # next time round (another port's too: the OSC monitor names one)
                used += 1
                if send is not None:
                    sends.append(send)
                    going.append(move)
                if learning is not None or send is not None and not fader:
                    break                   # a learn takes one at a time, and a press goes by itself
        for target, move in refused:
            self.host.monitor.record("MIDI", target, [move.value], False, OFF, move.key[0])
        if refused:
            self.show()                 # their LEDs or motorised faders back where the host is
        if going:
            me = threading.get_ident()  # a control isn't sent back what it just sent (show)
            with self._lock:
                self._moving[me] = {move.key for move in going}
            oks = []
            try:
                if bound:
                    self.show()         # the new mapping's state
                else:                   # the port: via, for the OSC monitor (#145)
                    oks = self.host.apply_control_messages(sends, "MIDI", going[0].key[0], arrived=[m.at for m in going])
            finally:
                with self._lock:
                    self._moving.pop(me, None)
            last = {move.key: ok for move, ok in zip(going, oks)}       # whether the host took each one's last
            if not all(last.values()):
                with self._lock:
                    for key in (k for k, ok in last.items() if not ok):
                        self._shown.pop(key, None)
                self.show()             # not where it was put: back where the host is
        return used

    def _send(self, m, kind, move):
        """What `move`, of the control mapped by `m`, sends its target (`kind`: _kind's): (address,
        args), or None."""
        cc = move.key[1] == "cc"
        if "value" not in m and kind == "norm":
            return (m["target"] + "/norm", [move.value / 127]) if cc else None
        if "value" not in m and kind == "toggle" and cc:
            return m["target"], [1 if move.pressed else 0]
        return self._press(m, kind) if move.pressed else None

    def _press(self, m, kind):
        """What a note or a button pressed, mapped by `m`, sends (address, args): fire its
        Trigger, flip its toggle, or set its value; None if it does nothing."""
        if kind is None:
            return None
        if "value" in m:
            return m["target"], [m["value"]]
        if kind == "trigger":
            return m["target"], list(m.get("args", []))
        if kind == "toggle":
            return m["target"], []                  # flips it
        return None

    @staticmethod
    def _pressing(learning, reading):
        """Whether `learning` (a Learning; `reading` its target's) binds a press (a note, a
        button), not a CC or axis."""
        return learning.value is not None or _kind(reading) in ("trigger", "toggle")

    def _learn(self, learning, reading, port, control, pressed):
        """Bind the control if it fits `learning` (a Learning); True if it did."""
        if not pressed if self._pressing(learning, reading) else control[0] != "cc":
            return False
        self._bind(learning, {"port": port, "message": control[0], "channel": control[1], "number": control[2]})
        log.info("MIDI: %s %s %d on channel %d maps to %s", port, control[0], control[2], control[1], learning.target)
        return True

    def _bind(self, learning, control):
        """Map the control (its fields: port, message, and channel and number, pad and control,
        or universe, channel and fine) to what `learning` waits for, replacing that control's
        mapping and the target's mapping of the same kind (MIDI and pads one kind, DMX another),
        and stop learning (self._lock held)."""
        target, args, value, _, alike = learning
        mapping = {"target": target, **({"args": args} if args else {}),
                   **({"value": value} if value is not None else {}), **control}
        self._mappings = [m for m in self._mappings
                          if not (self._drives(m, alike, args, value) and _family(m) == _family(mapping))
                          and self._control(m) != self._control(mapping)] + [mapping]
        self._learning = None
        self._write()

    # ------------------------------------------------------------ game controllers
    def pad(self, slot, axes, pressed, dt):
        """A read of the pad in XInput slot `slot` (gamepad.GamepadInput.poll): its axes
        ({name: value}), the buttons pressed since the last read, and the seconds since it
        (speed mode's step). Learned, or applied to the mappings of its controls (see the module
        docstrings here and in gamepad.py)."""
        if (not pressed and axes == self._pad_axes.get(slot) and self._learning is None
                and not any(c[2] == slot for c in list(self._pad_speed))):
            return                      # nothing moved (a stick held over in speed mode still moves)
        with self._lock:
            learning = self.learning
            targets = [m["target"] for m in self._mappings if m["port"] == gamepad.PORT and m["pad"] == slot]
        readings = self._readings(targets + ([learning.target] if learning is not None else []))
        sends, speeds, off = [], [], []
        with self._lock:
            self._pad_axes[slot] = dict(axes)
            learning = self.learning
            if learning is not None and learning.target in readings and self._learn_pad(
                    learning, readings[learning.target], slot, axes, pressed):
                bound = True
            else:
                bound = False
                if not self.enabled:
                    self._forget_pad(slot)  # back on, its axes start again from where they are
                    off = [m["target"] for m in self._mappings
                           if m["port"] == gamepad.PORT and m["pad"] == slot and m["message"] == "button"
                           and m["control"] in pressed]
                else:
                    for m in self._mappings:
                        if m["port"] != gamepad.PORT or m["pad"] != slot or m["target"] not in readings:
                            continue
                        reading = readings[m["target"]]
                        if m["message"] == "button":
                            if m["control"] in pressed and (press := self._press(m, _kind(reading))) is not None:
                                sends.append(press)
                        elif "value" not in m and _kind(reading) == "norm":
                            norm = self._pad_axis(m, reading, axes[m["control"]], dt)
                            if norm is not None:
                                sends.append((m["target"] + "/norm", [norm]))
                                if m["mode"] == "speed":
                                    speeds.append(m)
        if bound:
            self.show()
            return
        for target in off:
            self.host.monitor.record("Controller", target, [], False, OFF, gamepad.pad_name(slot))
        if sends:                       # one listener pass a read, as OSC's batches (#329)
            self.host.apply_control_messages(sends, "Controller", gamepad.pad_name(slot))
        if speeds:                      # where it landed (a choice's step): a change from elsewhere differs
            landed = self._readings(m["target"] for m in speeds)
            with self._lock:
                for m in speeds:
                    if self._control(m) in self._pad_speed and landed[m["target"]] is not None:
                        at, _ = self._pad_speed[self._control(m)]
                        self._pad_speed[self._control(m)] = (at, landed[m["target"]].norm)

    def pad_gone(self, slot):
        """The pad in `slot` was unplugged: its mappings stay, and its axes start again from
        where it is when it comes back."""
        with self._lock:
            self._pad_axes.pop(slot, None)
            self._forget_pad(slot)

    def _forget_pad(self, slot):
        """Where the pad in `slot`'s axes last put their targets: gone, so a first read only says
        where it is."""
        for d in (self._pad_at, self._pad_speed):
            for control in [c for c in d if c[2] == slot]:
                del d[control]

    def _pad_axis(self, m, reading, raw, dt):
        """The /norm a pad axis mapped by `m` sets its target to (`reading`: its target's), or
        None to leave it."""
        control, axis = self._control(m), m["control"]
        v = gamepad.shape(axis, raw, m["deadzone"], m["invert"])
        if m["mode"] == "speed":
            if v == 0:
                self._pad_speed.pop(control, None)      # back in the deadzone: it stays put
                return None
            now = reading.norm
            if now is None:
                return None
            at, landed = self._pad_speed.get(control, (now, now))
            if now != landed:                           # moved from elsewhere (the page, a Preset): from there
                at = now
            at = min(max(at + v * gamepad.SPEED_RATE * dt, 0.0), 1.0)
            self._pad_speed[control] = (at, None)
            return at
        norm = gamepad.position(axis, v, m["invert"])
        before = self._pad_at.get(control)
        self._pad_at[control] = norm
        return norm if before is not None and norm != before else None    # a first read only says where it is

    def _learn_pad(self, learning, reading, slot, axes, pressed):
        """Bind the pad's control if one fits `learning`: a button pressed, or an axis moved
        gamepad.LEARN_TILT past its deadzone; True if it did."""
        if self._pressing(learning, reading):
            button = next((b for b in gamepad.BUTTONS if b in pressed), None)
            if button is None:
                return False
            control = {"port": gamepad.PORT, "message": "button", "pad": slot, "control": button}
        else:
            axis = next((a for a in gamepad.AXES if abs(gamepad.shape(a, axes.get(a, 0.0))) >= gamepad.LEARN_TILT), None)
            if axis is None:
                return False
            control = {"port": gamepad.PORT, "message": "axis", "pad": slot, "control": axis,
                       "deadzone": gamepad.DEADZONE[axis], "invert": False, "mode": "position"}
        self._bind(learning, control)
        if control["message"] == "axis":            # the move that binds it only binds it: the next one sets
            self._pad_at[self._control(control)] = gamepad.position(axis, gamepad.shape(axis, axes[axis]))
        log.info("Game controller: %s %s maps to %s", gamepad.pad_name(slot), control["control"], learning.target)
        return True

    # ------------------------------------------------------------ DMX (#596)
    def dmx(self, protocol, universe, row, fresh=False):
        """A DMX packet's universe, as it now is (dmx.DmxIn's listeners, on its receiving thread):
        `row` its 512 channels (uint8), `fresh` True when no sender of it was heard lately (at
        start, or a sender back from quiet). Learned, or applied to the mappings of its channels
        that changed (see the module docstring)."""
        mapped = [m for m in self._mappings if m["port"] == protocol and m.get("universe") == universe
                  and m["message"] == DMX]
        if not fresh and self._learning is None and all(   # most packets: nothing moved, no lock taken
                self._dmx_at.get(self._control(m)) == _dmx_raw(row, m) for m in mapped):
            return
        with self._lock:
            learning = self.learning
        readings = self._readings([m["target"] for m in mapped] + ([learning.target] if learning is not None else []))
        sends, off = [], []
        with self._lock:
            if fresh:                   # what was heard before the quiet is no guide, nor a learn's base
                for c in [c for c in self._dmx_at if c[0] == protocol and c[2] == universe]:
                    del self._dmx_at[c]
                self._dmx_base.pop((protocol, universe), None)
            learning = self.learning
            if (learning is not None and self.dmx_enabled and learning.target in readings
                    and self._learn_dmx(learning, readings[learning.target], protocol, universe, row)):
                bound = True
            else:
                bound = False
                sends, off = self._apply_dmx(protocol, universe, row, readings)
        if bound:
            self.show()
            self._tell_universes()
            return
        via = f"{dmx_in.PROTOCOL_NAMES[protocol]} {universe}"     # for the OSC monitor
        for target, v in off:
            self.host.monitor.record(DMX_SOURCE, target, [round(v, 4)], False, DMX_OFF, via)
        if sends:
            self.host.apply_control_messages(sends, DMX_SOURCE, via)

    def _apply_dmx(self, protocol, universe, row, readings):
        """What the universe's mappings whose channel changed send ([(address, args)]), and what
        they would have while DMX input is off ([(target, value)]) (self._lock held)."""
        sends, off = [], []
        for m in self._mappings:
            if m["port"] != protocol or m["message"] != DMX or m["universe"] != universe:
                continue
            raw, control = _dmx_raw(row, m), self._control(m)
            before = self._dmx_at.get(control)
            self._dmx_at[control] = raw
            if before is None or raw == before:
                continue                # a first value is only recorded; an unchanged one is a resend
            top = 65535 if m["fine"] else 255
            v, was = raw / top, before / top
            if not self.dmx_enabled:
                off.append((m["target"], v))
                continue
            kind = _kind(readings.get(m["target"]))
            if "value" not in m and kind == "norm":
                sends.append((m["target"] + "/norm", [v]))
            elif "value" not in m and kind == "toggle":
                if (v > 0.5) != (was > 0.5):
                    sends.append((m["target"], [1 if v > 0.5 else 0]))
            elif was <= 0.5 < v and (press := self._press(m, kind)) is not None:
                sends.append(press)
        return sends, off

    def _learn_dmx(self, learning, reading, protocol, universe, row):
        """Bind a channel of the universe if one fits `learning`: moved DMX_LEARN_STEP or more
        from its value at the first packet since arming (for a press target, crossed up past half
        too); True if it did."""
        base = self._dmx_base.get((protocol, universe))
        if base is None:
            self._dmx_base[(protocol, universe)] = row.copy()
            return False
        now, was = row.astype(np.int32), base.astype(np.int32)
        moved = np.abs(now - was) >= DMX_LEARN_STEP
        if self._pressing(learning, reading):
            moved &= (was <= 127) & (now > 127)
        found = np.flatnonzero(moved)
        if not len(found):
            return False
        channel = int(found[np.argmax(np.abs(now - was)[found])]) + 1     # the one moved furthest
        control = {"port": protocol, "message": DMX, "universe": universe, "channel": channel, "fine": False}
        self._bind(learning, control)
        self._dmx_at[self._control(control)] = int(row[channel - 1])       # the move that binds it only binds it
        log.info("DMX: %s %d/%d maps to %s", dmx_in.PROTOCOL_NAMES[protocol], universe, channel, learning.target)
        return True

    def dmx_universes(self):
        """The (protocol, universe)s DMX mappings use: DmxIn watches them, listed or not."""
        with self._lock:
            return {(m["port"], m["universe"]) for m in self._mappings if m["message"] == DMX}

    def _tell_universes(self):
        """Tell on_dmx_universes that DMX mappings may have changed, handing it dmx_universes to
        read when it gets to it (DmxIn.watch_also reads it on a thread of its own, so the latest
        read wins whatever order calls come in, and a caller holding the host's lock never waits)."""
        if self.on_dmx_universes is not None:
            self.on_dmx_universes(self.dmx_universes)

    # ------------------------------------------------------------ feedback
    def connect(self, port, send):
        """A port's way back to its controls: send(status, d1, d2) sends one message there. The
        port's controls are sent their state now."""
        with self._lock:
            self._outputs[port] = send
            self._shown = {c: v for c, v in self._shown.items() if c[0] != port}
        self.show()

    def disconnect(self, port):
        """The port's way back is going: nothing more is queued for it, and what is already
        being sent is let finish."""
        with self._lock:
            self._outputs.pop(port, None)
            self._sender.drop(port)
        self._sender.flush()

    def flush(self, timeout=2.0):
        """Wait until the feedback queued so far has gone out; False if `timeout` seconds passed
        first."""
        return self._sender.flush(timeout)

    def close(self):
        """Stop the map's threads (the host is closing)."""
        with self._lock:
            self._closed = True
        self._stop.set()
        self._came.set()
        self._named.set()
        self._sender.close()

    def show(self, params=None):
        """Send each mapped control on a connected port its state where it changed: see the module
        docstring (one of Host.control_listeners: `params` are those a batch of values set, and only
        their controls are looked at, so a fader's stream doesn't read every mapping's state)."""
        with self._lock:
            targets = [m["target"] for m in self._mappings if m["port"] in self._outputs]
        if not targets:
            return
        if params is not None and not self._named.is_set():
            self._look_again()
        revision = self.host.revision   # before the read: a later show reads at least as new a state
        readings = self._readings(targets, params)
        with self._lock:
            moving = self._moving.get(threading.get_ident(), ())
            for m in self._mappings:
                send = self._outputs.get(m["port"])
                state = None if send is None or m["target"] not in readings else _state(m, readings[m["target"]])
                if state is None:
                    continue
                control = self._control(m)
                if revision < self._shown_at.get(control, -1):
                    continue            # a show that read a newer state ran first: this one's is stale
                self._shown_at[control] = revision
                if control in moving and m["message"] == "cc" and "value" not in m:
                    self._shown[control] = state        # it shows what it just sent
                elif self._shown.get(control) != state:
                    self._shown[control] = state
                    status = (CC if m["message"] == "cc" else NOTE_ON) | (m["channel"] - 1)
                    self._sender.put(m["port"], send, status, m["number"], state)

    def _look_again(self):
        """Have every mapped control looked at AGAIN seconds from now (_show_all)."""
        if self._all is None:
            with self._lock:
                if self._all is None and not self._closed:
                    self._all = threading.Thread(target=self._show_all, name="midi-lights", daemon=True)
                    self._all.start()
        self._named.set()

    def _show_all(self):
        """On a thread of its own, while changes name their parameters: every control's state, AGAIN after one."""
        while True:
            self._named.wait()
            if self._stop.wait(AGAIN):
                return
            self._named.clear()             # first: a change while this looks has another look after it
            try:
                with background.job(self.host, "looking at every MIDI light"):
                    self.show()
            except Exception:
                log.exception("MIDI lights")

    def _alike(self, target):
        """The targets kept that are the parameter at `target`: itself, and in the running patch the
        0.3 name of it (old_names.py). Asks the Host, so never with self._lock held."""
        with self._lock:
            kept = {m["target"] for m in self._mappings}
        spelled = american(target)
        others = {t for t in kept if t != target and american(t) == spelled}
        now = self.host.address_now(target) if others else target
        return frozenset({target} | {t for t in others if self.host.address_now(t) == now})

    @staticmethod
    def _drives(m, alike, args, value):
        """Whether mapping `m` drives one of the targets `alike` with `args`, or to that `value`, a
        choice's by its 0.3 name too."""
        return m["target"] in alike and m.get("args", []) == args and _american(m.get("value")) == _american(value)

    @staticmethod
    def _control(m):
        if m["port"] == gamepad.PORT:
            return m["port"], m["message"], m["pad"], m["control"]
        if m["message"] == DMX:
            return m["port"], m["message"], m["universe"], m["channel"]
        return m["port"], m["message"], m["channel"], m["number"]

    def _read(self):
        if self.path is None:
            return []
        try:
            doc = read_json(self.path, {})
        except (OSError, ValueError) as e:
            self.error = f"can't read the MIDI mappings ({self.path}): {e}"
            log.warning(self.error)
            return []
        found = doc.get("mappings")
        return [m for m in (found if isinstance(found, list) else []) if _valid(m)]

    def _write(self):
        if self.path is None:
            return
        try:
            write_json(self.path, {"format": MAPPINGS_FORMAT, "mappings": self._mappings})
            self.error = ""
        except OSError as e:
            self.error = f"can't save the MIDI mappings ({self.path}): {e}"
            log.warning(self.error)


def _kind(reading):
    """How MIDI drives a target (`reading`: its Host ControlReading, or None): "trigger",
    "toggle", "norm" (a CC, through its /norm) or "value" (another parameter: only a value's
    control sets it); None if the running patch has no such target."""
    if reading is None:
        return None
    if reading.trigger_args is not None:
        return "trigger"
    if reading.type is None:
        return None
    suffix = reading.suffix
    if suffix in SCALES:                # a rate's ÷2 or ×2 (a Group's Control's too): pressed, as a Trigger
        return "trigger"
    if suffix in [f"mod/{k}" for k in LEARNABLE_MOD] or (suffix == "" and reading.type in NORM_TYPES):
        return "norm"
    if suffix == "":
        return "toggle" if reading.type == "toggle" else "value"
    return None


def _state(m, reading):
    """What a control mapped by `m` shows (0-127; `reading`: its target's); None for a Trigger's
    or a missing target's."""
    kind = _kind(reading)
    if kind in (None, "trigger"):
        return None
    v = reading.value
    if "value" in m or kind == "toggle":
        return 127 if (v == m["value"] if "value" in m else v) else 0
    norm = reading.norm if kind == "norm" else None
    return None if norm is None else min(max(round(norm * 127), 0), 127)


def _family(m):
    """A mapping's kind, of which a target has one: "dmx" (a DMX channel) or "midi" (a MIDI
    control or a game controller's)."""
    return DMX if m["message"] == DMX else "midi"


def _dmx_raw(row, m):
    """A DMX mapping's channel in `row` (512 uint8): 0..255, or with "fine" 0..65535."""
    c = m["channel"]
    return int(row[c - 1]) << 8 | int(row[c]) if m["fine"] else int(row[c - 1])


def _valid(m):
    """A saved mapping the host can use (others in the file are dropped)."""
    def whole(v, lo, hi):
        return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi
    if not (isinstance(m, dict) and isinstance(m.get("target"), str) and isinstance(m.get("port"), str)
            and isinstance(m.get("args", []), list)
            and isinstance(m.get("value", 0), (int, float, str)) and not isinstance(m.get("value"), bool)):
        return False
    if m["port"] in dmx_in.PROTOCOLS:
        lo, hi = dmx_in.UNIVERSES[m["port"]]
        fine = m.get("fine")
        return (m.get("message") == DMX and whole(m.get("universe"), lo, hi) and isinstance(fine, bool)
                and whole(m.get("channel"), 1, dmx_in.CHANNELS - fine))
    if m["port"] != gamepad.PORT:
        return m.get("message") in ("cc", "note") and whole(m.get("channel"), 1, 16) and whole(m.get("number"), 0, 127)
    if not whole(m.get("pad"), 1, gamepad.SLOTS):
        return False
    if m.get("message") == "button":
        return m.get("control") in gamepad.BUTTONS
    dz = m.get("deadzone")
    return (m.get("message") == "axis" and m.get("control") in gamepad.AXES
            and isinstance(dz, (int, float)) and not isinstance(dz, bool) and 0 <= dz < 1
            and isinstance(m.get("invert"), bool) and m.get("mode") in gamepad.MODES)


class FeedbackSender:
    """Sends feedback off the host's lock: put() queues a control's state, and a thread of its
    own sends it. A control's newer state replaces one still queued."""

    def __init__(self):
        self._cond = threading.Condition()
        self._pending = {}              # (port, status, d1) -> (send, d2)
        self._busy = False              # a batch is being sent
        self._closed = False
        self._thread = None

    def put(self, port, send, status, d1, d2):
        with self._cond:
            if self._closed:
                return
            self._pending.pop((port, status, d1), None)     # the newest goes to the back
            self._pending[(port, status, d1)] = (send, d2)
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="midi-feedback", daemon=True)
                self._thread.start()
            self._cond.notify_all()

    def drop(self, port):
        """Forget what is queued for `port`."""
        with self._cond:
            self._pending = {k: v for k, v in self._pending.items() if k[0] != port}

    def flush(self, timeout=2.0):
        """Wait until everything queued has been sent; False if `timeout` seconds passed first."""
        with self._cond:
            return self._cond.wait_for(lambda: not self._pending and not self._busy, timeout)

    def close(self):
        with self._cond:
            self._closed = True
            self._pending = {}
            self._cond.notify_all()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(2.0)

    def _run(self):
        while True:
            with self._cond:
                self._cond.wait_for(lambda: self._pending or self._closed)
                if self._closed:
                    return
                batch, self._pending, self._busy = self._pending, {}, True
            for (port, status, d1), (send, d2) in batch.items():
                try:
                    send(status, d1, d2)
                except Exception as e:                  # a device unplugged: the host runs on
                    log.warning("MIDI feedback to %s failed: %s", port, e)
            with self._cond:
                self._busy = False
                self._cond.notify_all()
