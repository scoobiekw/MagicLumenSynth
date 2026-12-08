"""The master clock's OSC network sources (#57): Hybrid Labs Pulse and Resolume's tempo
controller, both listened for on the host's OSC port. Every OSC message reaches them through
Host.apply_control_message, which offers it to the clock sources (MasterClock.handle).

Ported from LiquidTurntable (C:\\Software\\LiquidTurntable, scoobiekw/LiquidTurntable): the
handlers in src/osc.cpp (onBpm, onTempoController, onBeat, onMeasure and the dispatch table)
and src/ledcore/beat.h, where Pulse's messages were checked on the wire at 120 BPM. The
master clock's rules (clock.py) decide who leads; these only turn messages into beats and tempo.

Pulse (Hybrid Constructs' Pulse, the spec's "Hybrid Labs Pulse"): Preferences > OSC, "OSC Output
Mapping", https://hybridconstructs.com/support/pulse/preferences. Its default addresses:
    /beat      every beat: an int, the beat's index in a 4/4 bar (0 is the downbeat)
    /measure   the position in the bar, in beats (a float, about 30 a second, wrapping to 0 on
               each downbeat)
    /bpm       the current tempo (a float, sent when it changes)
    /confidence  how sure Pulse is (taken and not used)
The argument shapes are LiquidTurntable's capture (beat.h); the manual doesn't state them. Its
output port defaults to 3335: set it to the host's OSC port. As in LiquidTurntable, /beat's index
is not used (it assumes 4/4; the host's beats per bar says where a beat falls), and /measure
sets the phase between beats without counting them.

Resolume Arena / Avenue: https://resolume.com/support/en/osc (OSC output, Preferences > OSC;
Shortcuts > Edit OSC picks what is sent) and its address list
https://resolume.com/download/Manual/OSC/OSC%20list.txt:
    /composition/tempocontroller/tempo   the tempo, a float 0-1 over 20-500 BPM
Resolume's docs don't give the tempo's range; 20-500 is LiquidTurntable's mapTempoController()
(src/ledcore/unit/tempo.cpp), checked against Resolume. Resolume sends no beats, so it is a
tempo-only source: the master counts beats at its tempo.
"""
import math

from .clock import BeatSource, valid_bpm

PULSE_BEAT = "/beat"
PULSE_MEASURE = "/measure"
PULSE_BPM = "/bpm"
PULSE_CONFIDENCE = "/confidence"
RESOLUME_TEMPO = "/composition/tempocontroller/tempo"
RESOLUME_BPM_RANGE = (20.0, 500.0)      # what the tempo controller's 0-1 maps onto


def _number(args):
    """The first argument as a finite float (OSC int or float), else None."""
    v = args[0] if args else None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


class PulseSource(BeatSource):
    """Pulse's OSC beat and tempo. Pulse's /measure wraps a little before or after the /beat it
    goes with arrives, so each beat and each position goes to the beat nearest where this
    source's clock already is (as a tap does, beat.h's localTap): its count never steps back."""

    def __init__(self):
        super().__init__("pulse", "network")

    def handle(self, address, args, now):
        name = address.lower().rstrip("/")
        if name == PULSE_BEAT:
            self.on_beat(now, self._nearest(now))
            return True
        if name == PULSE_MEASURE:
            v = _number(args)
            if v is None:
                return False
            self.on_position(now, v)
            return True
        if name == PULSE_BPM:
            v = _number(args)
            return v is not None and self.on_bpm(now, v)
        return name == PULSE_CONFIDENCE

    def _position(self, now):
        """Where this source's clock is now, while its beats are fresh; else None."""
        bpm, clock = self.bpm(now), self.clock
        if clock.last_beat is None or not clock.fresh(now, bpm):
            return None
        return clock.position(now, bpm)

    def _nearest(self, now):
        """The count of a beat falling now: the whole beat nearest the clock's position, else
        (the first beat, or after silence) the next count."""
        position = self._position(now)
        return None if position is None else math.floor(position + 0.5)

    def on_position(self, now, position):
        """A bar position: its fraction is the phase. Put the clock at the position with that
        phase nearest where it is, so a /measure that wraps before its /beat doesn't step back."""
        here, bpm = self._position(now), self.bpm(now)
        if here is None or not valid_bpm(bpm):
            return
        frac = position - math.floor(position)
        there = here + ((frac - here) + 0.5) % 1.0 - 0.5
        self.clock.count = math.floor(there)
        self.clock.anchor = now - (there - self.clock.count) * 60.0 / bpm


class ResolumeSource(BeatSource):
    """Resolume's tempo controller tempo: 0-1 onto 20-500 BPM (tempo.cpp's mapTempoController);
    anything outside 0-1 is not a tempo. A tempo-only source (BeatSource's rules)."""

    def __init__(self):
        super().__init__("resolume", "network")

    def handle(self, address, args, now):
        if address.lower().rstrip("/") != RESOLUME_TEMPO:
            return False
        v = _number(args)
        if v is None or not 0.0 <= v <= 1.0:
            return False
        low, high = RESOLUME_BPM_RANGE
        return self.on_bpm(now, low + v * (high - low))
