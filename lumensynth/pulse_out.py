"""Tap guides Pulse (scoobiekw/MagicLumenSynth#532, docs/performance-instrument.md 4.7).

Pulse (Hybrid Constructs) detects the tempo and downbeat from live music and leads the master
clock (over Ableton Link, or its OSC output: osc_clock.PulseSource). The performer's tap, ×2, ÷2
and Resync should guide that detection, not replace the clock, so the host forwards each press
to Pulse's OSC input as well as acting on it itself.

Pulse's manual, https://hybridconstructs.com/support/pulse/preferences, "OSC Input": switched
on, Pulse listens on its Input Port (3334 by default) for an address per action, by default
    /tap      a tap (its fifth in time sets the tempo)
    /half     the tempo halved
    /double   the tempo doubled
    /resync   the bar starts on the beat it falls on (the downbeat was wrong, the tempo right)
each taking "an int32 or float32 with a value of 1" (anything else is ignored). The addresses
can be changed in Pulse, so they can here.

The setting (settings.read_pulse, pulse.json in the settings folder; File > Settings > Pulse) is
{"on", "host", "port", "addresses": {action: address}}, off by default. PulseOut.configure
resolves the host name once, off the host's lock, so a press only sends a datagram.
"""
import socket

from .osc import build_message
from .osc_clock import UdpSender

ACTIONS = ("tap", "half", "double", "resync")
DEFAULT = {"on": False, "host": "127.0.0.1", "port": 3334,
           "addresses": {a: "/" + a for a in ACTIONS}}


class PulseOut:
    """Sends a press to Pulse's OSC input, while on. `sender` has send(data, (ip, port)) and
    close() (osc_clock.UdpSender; tests may give a fake)."""

    def __init__(self, setting=None, sender=None):
        self.sender = UdpSender() if sender is None else sender
        self.setting = dict(DEFAULT)
        self.target = None          # (ip, port) while on and the host resolves
        self.sent = 0
        self.error = ""
        self.configure(setting or DEFAULT)

    def configure(self, setting):
        """Take a checked setting (settings.check_pulse): resolve its host while on. Call it
        without the host's lock: a host name may take a moment to resolve."""
        target, error = None, ""
        if setting["on"]:
            try:
                target = (socket.gethostbyname(setting["host"]), setting["port"])
            except OSError as e:
                error = f"can't find Pulse's host {setting['host']}: {e}"
        self.setting, self.target, self.error = setting, target, error

    def press(self, action):
        """Send `action` (one of ACTIONS) to Pulse with a 1, if on; True if it was sent."""
        if self.target is None:
            return False
        try:
            self.sender.send(build_message(self.setting["addresses"][action], 1), self.target)
        except OSError as e:        # a network that's down
            self.error = f"can't send to Pulse at {self.target[0]}:{self.target[1]}: {e}"
            return False
        self.sent += 1
        self.error = ""
        return True

    def status(self):
        return {**self.setting, "sent": self.sent, "error": self.error}

    def close(self):
        self.sender.close()
