"""The Transport: the show position (ADR 0002; scoobiekw/MagicLumenSynth#327).

Three axes of time run side by side:
- host time (Host.time) never jumps or stops, and drives everything that accumulates: glides,
  rates, Modulators, generative content. The shader uniform `time` stays host time;
- the Master clock (clock.py) is the music: beat, tempo, bar;
- the Transport is the show position, in seconds: it plays, pauses, locates, loops and runs at a
  rate. A locate sets only absolute things (a Media that follows it: media_host.py); what
  accumulates carries on.

A show controller (Chataigne, QLab...) drives it over OSC, and the host keeps each frame exact
on its own clock:

    /lumensynth/transport/play             play from where it is (a Trigger)
    /lumensynth/transport/pause            stop where it is (a Trigger)
    /lumensynth/transport/stop             pause and go back to 0 s (a Trigger)
    /lumensynth/transport/playing <1|0>    play or pause
    /lumensynth/transport/locate <s>       jump to a position, playing or not
    /lumensynth/transport/position <s>     the same (feedback sends the position here)
    /lumensynth/transport/rate <x>         show seconds a second, RATE_RANGE (negative: backwards)
    /lumensynth/transport/loop <1|0>       at `length`, go back to 0 s (and on, playing)
    /lumensynth/transport/length <s>       the show's length; 0: open-ended

Feedback sends playing, position, rate, loop and length (Host.controls), the position at
feedback's capped rate while it plays.

Without a length the position runs on from 0 s, never below it. With one, playing forwards stops
at the end (or, looping, wraps to 0 s), and backwards stops at 0 s (or wraps to the end). Rate,
loop and length are saved in the patch ("transport": read/settings); the position and whether it
plays are not, and a patch load leaves them where they are, as it leaves the Master clock.

Pure arithmetic: step(dt) moves it by host time, so tests never sleep.
"""
import math
from dataclasses import dataclass

from .messages import number

ADDRESS = "/lumensynth/transport/"
TRIGGERS = ("play", "pause", "stop")
VALUES = ("playing", "locate", "position", "rate", "loop", "length")
RATE_RANGE = (-4.0, 4.0)
MAX_LENGTH = 7 * 24 * 3600.0        # seconds: a week, so a mistyped length can't overflow anything
DEFAULTS = {"rate": 1.0, "loop": False, "length": 0.0}


@dataclass(frozen=True)
class ShowReading:
    """What modules see of the Transport on a frame: where it is (s), whether it plays, and its
    rate (show seconds a second)."""
    position: float = 0.0
    playing: bool = False
    rate: float = 1.0


class Transport:
    def __init__(self):
        self.position = 0.0
        self.playing = False
        self.rate = DEFAULTS["rate"]
        self.loop = DEFAULTS["loop"]
        self.length = DEFAULTS["length"]

    # ------------------------------------------------------------ running
    def step(self, dt):
        """Move on `dt` seconds of host time (none while paused, or for dt <= 0)."""
        if not self.playing or dt <= 0 or self.rate == 0:
            return
        p = self.position + self.rate * dt
        if self.length <= 0:                       # open-ended: runs on, never below 0 s
            if p < 0:
                p, self.playing = 0.0, False
            self.position = p
            return
        if 0 <= p <= self.length:
            self.position = p
        elif self.loop:
            self.position = p % self.length
        else:
            self.position = self.length if p > self.length else 0.0
            self.playing = False

    def locate(self, seconds):
        """Jump to `seconds` (clamped to 0 s .. length), playing or not."""
        p = max(0.0, float(seconds))
        self.position = min(p, self.length) if self.length > 0 else p

    def reading(self):
        return ShowReading(self.position, self.playing, self.rate)

    # ------------------------------------------------------------ control
    def handle(self, word, args):
        """Apply /lumensynth/transport/<word> with `args`. (ok, why): ok is False with why for a
        value it can't take; None for a word it doesn't know."""
        if word == "play":
            self.playing = True
        elif word == "pause":
            self.playing = False
        elif word == "stop":
            self.playing, self.position = False, 0.0
        elif word in VALUES:
            v = number(args[0]) if len(args) == 1 else None
            if v is None:
                return False, "not a value it takes"
            if word == "playing":
                if v not in (0, 1):
                    return False, "not 0 or 1"
                self.playing = bool(v)
            elif word in ("locate", "position"):
                self.locate(v)
            elif word == "rate":
                self.rate = min(max(v, RATE_RANGE[0]), RATE_RANGE[1])
            elif word == "loop":
                if v not in (0, 1):
                    return False, "not 0 or 1"
                self.loop = bool(v)
            else:
                self.length = min(max(v, 0.0), MAX_LENGTH)
                self.locate(self.position)          # inside the new length
        else:
            return None
        return True, ""

    def controls(self):
        """[(address, [args])] for feedback."""
        return [(ADDRESS + "playing", [int(self.playing)]), (ADDRESS + "position", [float(self.position)]),
                (ADDRESS + "rate", [float(self.rate)]), (ADDRESS + "loop", [int(self.loop)]),
                (ADDRESS + "length", [float(self.length)])]

    def status(self):
        return {"position": self.position, "playing": self.playing, "rate": self.rate, "loop": self.loop,
                "length": self.length}

    # ------------------------------------------------------------ the patch
    @staticmethod
    def read(settings):
        """What load would set from a patch's "transport" (None: the defaults), changing nothing:
        {"rate", "loop", "length"}. Raises (ValueError, TypeError, AttributeError) where load
        would (scoobiekw/MagicLumenSynth#208)."""
        settings = settings or {}
        rate, length = float(settings.get("rate", DEFAULTS["rate"])), float(settings.get("length", DEFAULTS["length"]))
        if not (math.isfinite(rate) and math.isfinite(length)):
            raise ValueError("a transport rate or length that isn't a number")
        loop = settings.get("loop", DEFAULTS["loop"])
        if loop not in (True, False):                   # 0 and 1 too; never "false"
            raise ValueError(f"a transport loop that isn't true or false: {loop!r}")
        return {"rate": min(max(rate, RATE_RANGE[0]), RATE_RANGE[1]), "loop": bool(loop),
                "length": min(max(length, 0.0), MAX_LENGTH)}

    def load(self, settings):
        """Set rate, loop and length from read()'s result; the position stays (inside the length)."""
        self.rate, self.loop, self.length = settings["rate"], settings["loop"], settings["length"]
        self.locate(self.position)

    def settings(self):
        """What the patch saves, or None while everything is the default (a patch without a show
        stays as it was)."""
        s = {"rate": self.rate, "loop": self.loop, "length": self.length}
        return None if s == DEFAULTS else s
