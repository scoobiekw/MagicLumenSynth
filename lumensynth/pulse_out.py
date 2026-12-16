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
{"on", "host", "port", "addresses": {action: address}}, off by default. PulseOut looks a host
name up on a thread of its own and keeps the address, so neither the app's start nor a press
waits on a name that doesn't resolve: until it does, presses aren't sent (the host still acts on
them), the failure is logged once and shown in the status, and the next press or a save of the
setting tries again. An IP address needs no lookup.
"""
import ipaddress
import logging
import socket
import threading

from .osc import build_message
from .osc_clock import UdpSender

ACTIONS = ("tap", "half", "double", "resync")
DEFAULT = {"on": False, "host": "127.0.0.1", "port": 3334,
           "addresses": {a: "/" + a for a in ACTIONS}}

log = logging.getLogger("lumensynth.pulse")


def lookup(host):
    """Pulse's host name to an IPv4 address (socket.gethostbyname); raises OSError."""
    return socket.gethostbyname(host)


class PulseOut:
    """Sends a press to Pulse's OSC input, while on. `sender` has send(data, (ip, port)) and
    close() (osc_clock.UdpSender; tests may give a fake); `resolve` looks a host name up (lookup)."""

    def __init__(self, setting=None, sender=None, resolve=None):
        self.sender = UdpSender() if sender is None else sender
        self.resolve = resolve
        self.setting = dict(DEFAULT)
        self.target = None          # (ip, port) while on and the host is found
        self.sent = 0
        self.error = ""
        self._lock = threading.Lock()
        self._generation = 0        # a lookup for an older setting is dropped
        self._thread = None         # the lookup running, if one is
        self.configure(setting or DEFAULT)

    def configure(self, setting):
        """Take a checked setting (settings.check_pulse); while on, find its host: an IP address
        at once, a name on a thread of its own. Returns at once."""
        with self._lock:
            self._generation += 1
            self.setting, self.target, self.error = setting, None, ""
        if setting["on"]:
            self._find()

    def _find(self):
        host, port = self.setting["host"], self.setting["port"]
        try:
            self.target = (str(ipaddress.ip_address(host)), port)
            return
        except ValueError:
            pass
        with self._lock:
            if self._thread is not None:
                return                      # one is already looking
            self._thread = threading.Thread(target=self._look_up, args=(self._generation, host, port),
                                            name="pulse-lookup", daemon=True)
            thread = self._thread
        thread.start()

    def _look_up(self, generation, host, port):
        try:
            target, error = ((self.resolve or lookup)(host), port), ""
        except (OSError, UnicodeError) as e:
            target, error = None, f"can't find Pulse's host {host}: {e}"
        with self._lock:
            self._thread = None
            stale = generation != self._generation
            if not stale:
                if error and error != self.error:
                    log.warning("%s", error)    # once, not at every press that retries
                self.target, self.error = target, error
        if stale and self.setting["on"] and self.target is None:
            self._find()                    # the setting changed meanwhile: its host, now

    def wait(self, timeout=None):
        """Wait for a lookup that is running (tests); True once none is."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
        return self._thread is None

    def press(self, action):
        """Send `action` (one of ACTIONS) to Pulse with a 1, if on; True if it was sent. While
        the host isn't found it isn't sent, and the host is looked for again."""
        target = self.target
        if target is None:
            if self.setting["on"]:
                self._find()
            return False
        try:
            self.sender.send(build_message(self.setting["addresses"][action], 1), target)
        except OSError as e:        # a network that's down
            self.error = f"can't send to Pulse at {target[0]}:{target[1]}: {e}"
            return False
        self.sent += 1
        self.error = ""
        return True

    def status(self):
        return {**self.setting, "sent": self.sent, "error": self.error,
                "looking_up": self._thread is not None}

    def close(self):
        with self._lock:
            self._generation += 1           # a lookup still running is dropped
        self.sender.close()
