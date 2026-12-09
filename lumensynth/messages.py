"""How every control path (the Host, its clock sources, OSC) reads a message, so they agree:
addresses match ignoring case and a trailing slash, and a number is a finite int or float (a
bool is not one, though Python counts it as an int)."""
import math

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
