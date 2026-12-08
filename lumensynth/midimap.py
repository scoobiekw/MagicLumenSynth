"""MIDI mapping (#72): a controller's CCs set parameters and its notes and buttons fire Triggers.

Learn mode maps by moving the control once: learn(address) waits for the next message that fits
the target, binds it, and stops learning (cancel() stops it without binding).
  a parameter (/lumensynth/<instance>/<param>, a float or a choice): the next CC that moves. Its
      values 0-127 then set the parameter's /norm (0..1 through its curve), so they glide as any
      change does.
  a Trigger (/lumensynth/<instance>/<trigger>, or /lumensynth/tap): the next note or CC press.
      A note on (velocity above 0) or a CC above 0 then fires it, with the Trigger's own quantize;
      note offs and a button's release (CC 0) do nothing. A Trigger fired with arguments
      (Host.triggers() "args": a Router's look, its input and the Look's name) is learned with
      them, and each set of arguments is a target of its own.
The message that binds a control only binds it. One control drives one target and a target has
one control: binding either replaces the mapping it had.

A control is its port (the MIDI source's id: "usb_midi" or "rtpmidi"), the message ("cc" or
"note"), its channel (1-16) and number (0-127). Mappings are the host's, not the patch's: kept
in the settings folder by target address, which names the instance and the parameter or
Trigger, so a controller works with any patch built on the same rig. A mapping whose target the
running patch lacks is kept and does nothing.

    midi_mappings.json  {"format": 1, "mappings": [{"target": "/lumensynth/pattern1/spacing",
                         "port": "usb_midi", "message": "cc", "channel": 1, "number": 7}, ...]}
"""
import logging
import os

from .messages import address_key
from .store import read_json, write_json

log = logging.getLogger("lumensynth.midi")
MAPPINGS_FILE = "midi_mappings.json"
MAPPINGS_FORMAT = 1
CC, NOTE_ON, NOTE_OFF = 0xB0, 0x90, 0x80
LEARNABLE = ("float", "choice")       # parameter types a CC maps to (through /norm)


class MidiMap:
    def __init__(self, host, folder):
        """host: the Host the mappings control. folder: the settings folder the mappings are
        kept in; None keeps them only while the host runs."""
        self.host = host
        self.path = None if folder is None else os.path.join(folder, MAPPINGS_FILE)
        self.learning = None            # the target address learn() is waiting to bind, or None
        self.learning_args = []         # and the arguments it fires that Trigger with
        self.error = ""                 # why the saved mappings couldn't be read or written
        self._mappings = self._read()

    # ------------------------------------------------------------ learning
    def learn(self, address, args=None):
        """Bind the next fitting message (see the module docstring) to the parameter or Trigger
        at `address` (fired with `args`, for a Trigger that takes them). Raises ValueError if the
        running patch has no such parameter or Trigger, it is a parameter a CC can't set, or the
        arguments don't fit."""
        target, args = address_key(str(address)), list(args or [])
        with self.host.lock:
            takes = self._trigger_args(target)
            if takes is not None and len(args) != len(takes):
                raise ValueError(f"{address} is fired with {len(takes)} arguments ({', '.join(takes) or 'none'})")
            if takes is None and args:
                raise ValueError(f"{address} isn't a Trigger fired with arguments")
            if takes is None:
                found = self.host.resolve(target)
                if found is None or found[2] != "":
                    raise ValueError(f"no parameter or Trigger {address} in the patch")
                if found[1].type not in LEARNABLE:
                    raise ValueError(f"a CC can't set {address}: a {found[1].type}")
            self.learning, self.learning_args = target, args

    def cancel(self):
        """Stop learning without binding anything."""
        with self.host.lock:
            self.learning, self.learning_args = None, []

    def clear(self, address, args=None):
        """Remove the mapping to `address` (with `args`); False if there was none."""
        target, args = address_key(str(address)), list(args or [])
        with self.host.lock:
            kept = [m for m in self._mappings if (m["target"], m.get("args", [])) != (target, args)]
            if len(kept) == len(self._mappings):
                return False
            self._mappings = kept
            self._write()
            return True

    def mappings(self):
        """The mappings, in the order they were learned: [{"target", "port", "message",
        "channel", "number"}], and "args" for a Trigger fired with arguments."""
        with self.host.lock:
            return [dict(m) for m in self._mappings]

    # ------------------------------------------------------------ messages
    def message(self, port, status, d1, d2):
        """A channel message from a MIDI source (midi.MidiClockSource's listeners): learned, or
        applied to its mapping's target."""
        kind, channel = status & 0xF0, (status & 0x0F) + 1
        if kind == NOTE_ON and d2 > 0:
            control, pressed = ("note", channel, d1), True
        elif kind == CC:
            control, pressed = ("cc", channel, d1), d2 > 0
        else:
            return                      # note offs (and note on at 0), and everything else
        with self.host.lock:
            if self.learning is not None:
                if self._learn(port, control, pressed):
                    return
            m = next((m for m in self._mappings if self._control(m) == (port, *control)), None)
            if m is None:
                return
            target = m["target"]
            if self._is_trigger(target):
                if pressed:
                    self.host.apply_control_message(target, list(m.get("args", [])))
            elif control[0] == "cc" and self.host.resolve(target) is not None:
                self.host.apply_control_message(target + "/norm", [d2 / 127])

    def _learn(self, port, control, pressed):
        """Bind the control if it fits what is being learned; True if it did."""
        target, args = self.learning, self.learning_args
        if self._is_trigger(target):
            if not pressed:
                return False
        elif control[0] != "cc":
            return False
        mapping = {"target": target, **({"args": args} if args else {}), "port": port, "message": control[0],
                   "channel": control[1], "number": control[2]}
        self._mappings = [m for m in self._mappings if (m["target"], m.get("args", [])) != (target, args)
                          and self._control(m) != (port, *control)] + [mapping]
        self.learning, self.learning_args = None, []
        self._write()
        log.info("MIDI: %s %s %d on channel %d maps to %s", port, control[0], control[2], control[1], target)
        return True

    def _is_trigger(self, target):
        return self._trigger_args(target) is not None

    def _trigger_args(self, target):
        """What the Trigger at `target` is fired with (Host.triggers() "args", [] for most), or
        None if it isn't a Trigger."""
        return next((t.get("args", []) for t in self.host.triggers() if address_key(t["address"]) == target), None)

    @staticmethod
    def _control(m):
        return m["port"], m["message"], m["channel"], m["number"]

    # ------------------------------------------------------------ the file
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


def _valid(m):
    """A saved mapping the host can use (others in the file are dropped)."""
    def whole(v, lo, hi):
        return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi
    return (isinstance(m, dict) and isinstance(m.get("target"), str) and isinstance(m.get("port"), str)
            and m.get("message") in ("cc", "note") and whole(m.get("channel"), 1, 16)
            and isinstance(m.get("args", []), list)
            and whole(m.get("number"), 0, 127))
