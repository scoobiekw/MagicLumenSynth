"""Ableton Link as a master clock source (clock.py's adapter interface).

Link (https://www.ableton.com/link/) shares a tempo and a beat timeline between apps on a local
network, so their bars line up. Here it is the network source "link", first in the default
priority order:

  alive     while it is switched on and another Link app (a peer) is in the session. Alone, the
            session holds only the host's own tempo, so following it would follow itself.
  bpm, beat the session's tempo and its beat at the host's time, with the host's beats per bar
            as Link's quantum: Link apps such as Pulse assume 4/4, and a host set to 3 beats a
            bar counts its bars in 3s. `bars` tells the master to line its bars up with these
            beats (MasterClock._advance): its place in the bar becomes Link's phase, eased onto
            after a takeover and whenever Link's moves.
  on_master while another source leads, the host's tempo goes into the session (only when it
            changes), so Link peers follow a tap, MIDI clock or Resolume. It never moves the
            session's beat, and start/stop sync stays off: the host has no transport.
  take_tempo while Link leads, a tempo tapped on tap tempo (MasterClock.tap_tempo) goes into the
            session, as Live's Tap does: every peer, and the host following it, takes it.

It is off until switched on (Host.set_link, /lumensynth/link 1|0); the Host keeps whether it is
on in the settings folder. Switching it on the first time opens the session, which on Windows
asks the firewall to let Link's UDP multicast through (port 20808) and on macOS asks for local
network access.

The source talks to Link through a session (the seam): open_session() is the real one, over the
LinkPython-extern binding (`import link`, which bundles Ableton's Link, GPL-2.0-or-later); tests
give a fake. A session's interface:
    enabled            whether it is in the network session (set it to join or leave)
    peers()            how many other Link apps are in it
    tempo(now)         its tempo, BPM
    beat(now, quantum) its beat at host time `now` (seconds) for that quantum
    set_tempo(bpm, now)
    close()
Link's calls are cheap and thread-safe; the source is called on the frame thread under
Host.lock like every clock source.
"""
import time

try:
    import link as ableton_link  # LinkPython-extern
except ImportError:                     # without it there is no Link, and the host runs on
    ableton_link = None

from .clock import DEFAULT_BEATS_PER_BAR
from .clock import DEFAULT_BPM
from .clock import ClockSource
from .clock import valid_bpm

LINK = "link"               # the source's id
TEMPO_STEP = 0.001          # BPM: a smaller change in the host's tempo isn't offered to the session


class RealSession:
    """A Link session over the binding. Link keeps its own clock (microseconds); `clock` gives
    the host's time in seconds (App.now), and each call maps one onto the other by sampling
    both, so the host's `now` lands on Link's timeline."""

    def __init__(self, clock, bpm=DEFAULT_BPM):
        self._link = ableton_link.Link(float(bpm))
        self._link.startStopSyncEnabled = False
        self._clock = clock

    def _micros(self, now):
        offset = self._link.clock().micros() - self._clock() * 1e6
        return max(int(round(now * 1e6 + offset)), 0)

    @property
    def enabled(self):
        return bool(self._link.enabled)

    @enabled.setter
    def enabled(self, on):
        self._link.enabled = bool(on)

    def peers(self):
        return int(self._link.numPeers())

    def tempo(self, now):
        return float(self._link.captureAppSessionState().tempo())

    def beat(self, now, quantum):
        state = self._link.captureAppSessionState()
        return float(state.beatAtTime(self._micros(now), float(quantum)))

    def set_tempo(self, bpm, now):
        state = self._link.captureAppSessionState()
        state.setTempo(float(bpm), self._micros(now))
        self._link.commitAppSessionState(state)

    def close(self):
        self._link.enabled = False
        self._link = None


def available():
    """Whether the Link binding is installed."""
    return ableton_link is not None


def open_session(clock=time.perf_counter):
    """A real Link session, not yet in the network session. `clock`: the host's time in seconds
    (the one Host.set_time is given). Raises RuntimeError without the binding."""
    if ableton_link is None:
        raise RuntimeError("Ableton Link isn't installed (pip install LinkPython-extern)")
    return RealSession(clock)


class LinkSource(ClockSource):
    """Ableton Link as a clock source (see the module docstring). `open`: makes its session,
    the first time it is switched on."""
    id = LINK
    reach = "network"
    bars = True                 # its beats carry the bar: the master lines its bars up with them

    def __init__(self, open=open_session):
        self._open = open
        self._session = None
        self.enabled = False
        self.quantum = DEFAULT_BEATS_PER_BAR       # the master's beats per bar (MasterClock keeps it)
        self.error = None           # why it couldn't be switched on, for status

    def set_enabled(self, on):
        """Join (True) or leave the network session; False if it couldn't be opened."""
        on = bool(on)
        if on and self._session is None:
            try:
                self._session = self._open()
            except (OSError, RuntimeError) as e:
                self.error = str(e)
                return False
        self.error = None
        if self._session is not None:
            self._session.enabled = on
        self.enabled = on and self._session is not None
        return True

    def peers(self):
        return self._session.peers() if self.enabled else 0

    def alive(self, now):
        return self.enabled and self._session.peers() >= 1

    def bpm(self, now):
        if not self.enabled:
            return None
        bpm = self._session.tempo(now)
        return bpm if valid_bpm(bpm) else None

    def beat(self, now):
        return self._session.beat(now, self.quantum) if self.enabled else None

    def on_master(self, now, bpm, leading):
        """The master moved on to `now` at `bpm`; `leading`: whether it follows this source. While
        it doesn't, its tempo goes into the session."""
        if self.enabled and not leading and valid_bpm(bpm) and abs(self._session.tempo(now) - bpm) >= TEMPO_STEP:
            self._session.set_tempo(bpm, now)

    def take_tempo(self, bpm, now):
        """A tempo tapped while Link leads: the session (and so every peer) takes it."""
        if self.enabled and valid_bpm(bpm):
            self._session.set_tempo(bpm, now)

    def status(self):
        return {"enabled": self.enabled, "peers": self.peers(), **({"error": self.error} if self.error else {})}

    def release(self):
        """Leave the session and close it."""
        if self._session is not None:
            self._session.close()
            self._session = None
        self.enabled = False
