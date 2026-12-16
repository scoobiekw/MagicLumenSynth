"""How every control path (the Host, its clock sources, OSC) reads a message, so they agree:
addresses match ignoring case and a trailing slash, and a number is a finite int or float (a
bool is not one, though Python counts it as an int). IgnoredLog summarises the messages a path
ignores, so a stream to a wrong address doesn't flood the log. ControlMonitor keeps the latest
messages from outside (OSC, mapped MIDI and controller controls) for the OSC monitor pane."""
import math
import threading
import time
from collections import OrderedDict

PREFIX = "/lumensynth"      # every MagicLumenSynth control address starts with it


def address_key(address):
    """The address as it is matched: lowercase, without a trailing slash."""
    return address.lower().rstrip("/")


def number(arg):
    """`arg` as a finite float, or None if it isn't a number."""
    if isinstance(arg, bool) or not isinstance(arg, (int, float)) or not math.isfinite(arg):
        return None
    return float(arg)


def first_number(args):
    """A message's first argument as a finite float, or None."""
    return number(args[0] if args else None)


def whole(arg):
    """`arg` as an int if it is a whole number, else None."""
    v = number(arg)
    return int(v) if v is not None and v == int(v) else None


QUIET_SECONDS = 10.0        # an address ignored again within this is counted, not logged


class IgnoredLog:
    """Logs "ignored control message" once per address per QUIET_SECONDS: the repeats in
    between are counted and told with the next one that is logged ("... and 499 more"), so a
    timeline sending 50 a second to a wrong address writes one line every 10 s, not 50 (#329)."""

    def __init__(self, logger, quiet=QUIET_SECONDS, now=time.monotonic):
        self.logger, self.quiet, self.now = logger, quiet, now
        self._seen = {}             # address key -> [when last logged, repeats since]

    def warn(self, address, args, why):
        key, t = address_key(address), self.now()
        seen = self._seen.get(key)
        if seen is not None and t - seen[0] < self.quiet:
            seen[1] += 1
            return
        more = f" (and {seen[1]} more like it since)" if seen and seen[1] else ""
        if len(self._seen) > 1000:  # a sender spraying addresses mustn't grow this for ever
            self._seen.clear()
        self._seen[key] = [t, 0]
        self.logger.warning("ignored control message %s %s: %s%s", address, list(args), why, more)


ARG_TEXT = 80                # characters of a string argument the OSC monitor shows


def _shown(arg):
    """`arg` as the OSC monitor sends it to the page: JSON's, and short (a blob as its size, a long
    string cut), so a stream of large ones can't make every read megabytes."""
    if isinstance(arg, (bytes, bytearray)):
        return f"<blob {len(arg)} bytes>"
    if isinstance(arg, str):
        return arg if len(arg) <= ARG_TEXT else arg[:ARG_TEXT] + "…"
    if arg is None or isinstance(arg, bool) or number(arg) is not None:
        return arg
    return _shown(repr(arg))            # NaN, a timetag, ...


class ControlMonitor:
    """The latest control messages from outside the page (OSC, and MIDI and game controller
    controls through their mappings), each with whether the host applied it and, if not, why: the
    OSC monitor pane's list (MagicLumenSynth#145). The page's own edits are never recorded (a
    slider drag would flood it).

    A bounded ring (SIZE lines), kept only while the pane asks for it: read() marks it watched
    for WATCH_SECONDS, and record() does nothing but compare a time while it isn't, so a closed
    pane costs nothing. A message to an address that already has a line, from the same source and
    sender with the same outcome, updates that line (its latest arguments, its count) and brings
    it to the top, so a timeline's stream is one line per address, not a flood."""
    SIZE = 200
    WATCH_SECONDS = 5.0

    def __init__(self, now=time.monotonic, clock=time.time):
        self.now, self.clock = now, clock
        self._lock = threading.Lock()
        self._lines = OrderedDict()     # key -> line, oldest first
        self._read_at = None
        self._rev = 0

    def watched(self):
        """Whether the pane asked within WATCH_SECONDS: only then is anything kept."""
        at = self._read_at
        return at is not None and self.now() - at < self.WATCH_SECONDS

    def record(self, source, address, args, ok, why, sender=None):
        """Note one message: source "OSC", "MIDI", "Controller" or "DMX", sender who sent it (an IP, a
        MIDI port, a pad), ok whether the host applied it, why the host's reason if not."""
        if not self.watched():
            return
        ok = bool(ok)
        key = (source, sender, address_key(address), ok, "" if ok else why)
        with self._lock:
            line = self._lines.pop(key, None)
            count = line["count"] + 1 if line else 1
            self._lines[key] = {"t": self.clock(), "source": source, "from": sender, "address": address,
                                "args": list(args), "ok": ok, "why": "" if ok else str(why or ""), "count": count}
            while len(self._lines) > self.SIZE:
                self._lines.popitem(last=False)
            self._rev += 1

    def read(self, rev=None):
        """{"rev", "entries": the lines, newest first}, or {"rev", "same": True} if nothing
        changed since `rev`. Marks the monitor watched."""
        self._read_at = self.now()
        with self._lock:
            if rev is not None and rev == self._rev:
                return {"rev": self._rev, "same": True}
            lines = [dict(line) for line in reversed(self._lines.values())]
            rev = self._rev
        for line in lines:
            line["args"] = [_shown(a) for a in line["args"]]

        return {"rev": rev, "entries": lines}

    def clear(self):
        with self._lock:
            self._lines.clear()
            self._rev += 1
