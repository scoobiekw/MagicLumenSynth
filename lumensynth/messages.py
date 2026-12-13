"""How every control path (the Host, its clock sources, OSC) reads a message, so they agree:
addresses match ignoring case and a trailing slash, and a number is a finite int or float (a
bool is not one, though Python counts it as an int). IgnoredLog summarises the messages a path
ignores, so a stream to a wrong address doesn't flood the log."""
import math
import time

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
