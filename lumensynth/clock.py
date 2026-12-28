"""The master clock: the host owns time, and modules see the beat.

Ported from LiquidTurntable's beat clock (src/ledcore/beat.h) and failover (unit/tempo.cpp,
osc.cpp), with the spec's rules (#26, #47) where they differ: a user-set priority order (network
sources first by default, then local, then tap tempo), continuous beats with the tempo gliding
in on a handover, and a source that went silent leads again only after 4 steady bars.

Every time is the host's (seconds, as Host.set_time sets it), passed in as `now`, so tests
never sleep.

On the source's beats: a leader that sends where its beats fall (`phase`) has the master's whole
beats brought onto its own, so what lands on a beat lands on its beat, and one whose beats carry
the bar (`bars`: Link) has the master's place in the bar brought onto its own. After a takeover's
glide (and when a MIDI Start or Song Position moves the song's beats, or Link's beat moves, or the
beats per bar change under it) the master's beat runs between half and one and a half times as
fast as the leader's until the two agree, the shorter way round: for a beat of the leader's at
most, or a bar with Link. It never jumps or runs back for it and passes no quantize point over.
Only the first leader, before anything is on the beat, takes its place at once.

Lag compensation (#943): the picture is seen late, by the delay of what comes after the host
(`lag_ms`, one amount for the rig). There are two beats:
    beat          the counted beat, as the source and the performer have it: what Tap and Resync
                  act on and what the bar and beat counter and tempo lights show
    picture_beat  the beat the picture is drawn on, `lag_ms` ahead of the counted one: what
                  reading() gives modules, and where Quantize, Autos and the Blackout run
While the leading source's Compensate is off (its sender already compensates) the two are equal.
When the amount, a switch, the leader or the tempo changes, the picture beat gets to where it now
belongs by running between half and one and a half times as fast as the counted one, so for that
it never runs back and passes no quantize point over.

Clock sources sit behind one adapter interface (ClockSource). A source:
    id       its name in the priority order, the patch and Host status: "link" (link_clock.py),
             "pulse", "resolume", "rtpmidi", "usb_midi" (#57, #58) or "tap"
    reach    "network", "local" or "tap": the default priority order ranks them in that order
    handle(address, args, now)   offered every control message first; True if it took it
                                 (how OSC sources such as Pulse and Resolume listen, #57)
    alive(now)   whether it is sending; a source that stops being alive is failed over from
    bpm(now)     its tempo, or None
    beat(now)    its own continuous beat count (42.5: half way from beat 42 to 43), or None for a
                 source that gives only a tempo (the master then counts beats at that tempo)
Optionally:
    phase(now)   how far into its own beat `now` is, 0-1 (0: on a beat), or None while it doesn't
             know (Resolume sends no beats; a stopped MIDI song has none)
    bars     True for a source whose beats carry the bar (Link): while it leads, the master lines
             its bars up with them, its count ending up whole bars away from theirs. The master's
             beat runs at its tempo and is steered onto their place, so when they move it eases
             after them. Such a source has a `quantum`, which the master keeps at its beats per bar.
    on_master(now, bpm, leading)   called after every update with the master's tempo and
             whether it follows this source (how Link offers the host's tempo to its peers)
    take_tempo(bpm, now)   a tempo tapped while this source leads (MasterClock.tap_tempo): a
             source whose tempo is shared (Link) takes it, so tapping moves its peers too
A source fed from elsewhere (a MIDI port's thread, #58) calls its own methods with the host's
time (Host.time) under Host.lock. BeatSource is a base for sources that send beats and tempo.
"""
import math
from dataclasses import dataclass

REACHES = ("network", "local", "tap")       # where a clock source's tempo comes from
DEFAULT_PRIORITY = ("link", "pulse", "resolume", "rtpmidi", "usb_midi", "tap")    # network first
SOURCE_NAMES = {"link": "Link", "pulse": "Pulse", "resolume": "Resolume", "rtpmidi": "rtpMIDI",
                "usb_midi": "USB MIDI", "tap": "Tap"}           # what the page calls each
FRESH_BEATS = 2.0           # beats of silence before a beat sender counts as gone (beat.h)
TEMPO_ONLY_TIMEOUT = 60.0   # seconds a tempo-only sender stays alive after its last tempo
BPM_RANGE = (20.0, 500.0)   # every tempo input's range (tempo.cpp)
RETURN_BARS = 4             # bars a returning higher source must be steady before it leads
TEMPO_GLIDE = 2.0           # seconds over which the tempo glides to a new leader's
TAP_WINDOW = 15.0           # seconds without a tap before tapping starts a new tempo
TAP_DEBOUNCE = 0.05         # seconds: a second tap closer than this is a bounce
TAP_HISTORY = 4             # the tempo is averaged over the last 4 taps
DEFAULT_BPM = 120.0
DEFAULT_BEATS_PER_BAR = 4
MAX_BEATS_PER_BAR = 16
LAG_RANGE = (-200.0, 500.0)  # ms of Lag compensation: how late the picture is seen (minus: early)
LAG_GLIDE = 0.5             # the share of the counted beat's step the picture beat may gain or lose on it
PHASE_GLIDE = 0.5           # the share of the leader's step the beat may gain or lose coming onto its place
QUANTIZE = ("immediate", "next_beat", "next_bar")      # when a Trigger lands on the master clock
DEFAULT_QUANTIZE = "next_beat"                          # the global one's (MasterClock.quantize, #903)


def valid_bpm(bpm):
    return bpm is not None and math.isfinite(bpm) and BPM_RANGE[0] <= bpm <= BPM_RANGE[1]


def fresh(since, bpm):
    """Whether a sender whose last beat (or MIDI clock pulse) was `since` seconds ago, at `bpm`,
    is still sending: FRESH_BEATS beats of silence end it."""
    return valid_bpm(bpm) and since <= FRESH_BEATS * 60.0 / bpm


@dataclass(frozen=True)
class ClockReading:
    """What the master clock gives modules: a continuous beat count (42.5: half way from beat
    42 to 43; the picture beat, ahead of the counted one by the Lag compensation), the tempo,
    the bar's length in beats, and whether modulators restart on the bar (modulators.py: those
    that leave it to the clock; #529)."""
    beat: float = 0.0
    bpm: float = DEFAULT_BPM
    beats_per_bar: int = DEFAULT_BEATS_PER_BAR
    restart: bool = False


class BeatClock:
    """beat.h's Clock: an anchor (when the beat was last known to fall) and a count, running on
    at the tempo between beats. Times are float seconds, so there is no millisecond drift to
    keep (localRun's anchorFracMs) and position() needs no local run."""

    def __init__(self):
        self.anchor = None          # when the current beat (count) fell; None until anything
        self.count = 0              # beats counted
        self.last_beat = None       # when the last beat event arrived
        self.period = 0.0           # smoothed gap between beat events, seconds; 0 until known

    def beat_event(self, now, index=None):
        """One beat. `index` is a beat count from a sender that counts them (MIDI clock's beats
        since Start); without one the count just advances. Gaps of 0.15-3 s feed the smoothed
        period; others (a restart, a dropped run of beats) don't."""
        if self.last_beat is not None:
            gap = now - self.last_beat
            if 0.15 <= gap <= 3.0:
                self.period = 0.5 * self.period + 0.5 * gap if self.period > 0 else gap
        self.last_beat = now
        self.count = int(index) if index is not None else (self.count + 1 if self.anchor is not None else 0)
        self.anchor = now

    def position_event(self, now, position, bpm):
        """A position within the bar in beats (Pulse's /measure): its fraction is the phase, so
        the beat fell frac beats ago."""
        if not valid_bpm(bpm) or not math.isfinite(position):
            return
        if self.anchor is None:
            self.count = 0
        self.anchor = now - (position - math.floor(position)) * 60.0 / bpm

    def tap(self, now, bpm):
        """A tap on the local tempo: a beat, now. In the second half of a beat it is the next
        beat; in the first half (a little late for the one just counted) that one, moved."""
        if self.anchor is None:
            self.count = 0
        elif valid_bpm(bpm):
            self.count += int(math.floor(self.position(now, bpm) - self.count + 0.5))
        self.anchor = now

    def fresh(self, now, bpm):
        return self.anchor is not None and fresh(now - self.anchor, bpm)

    def position(self, now, bpm):
        """The count plus the beats since its anchor; None before the first anchor."""
        if self.anchor is None or not valid_bpm(bpm):
            return None
        return self.count + (now - self.anchor) * bpm / 60.0


class ClockSource:
    """The adapter interface (see the module docstring). The defaults: takes no messages, is
    never alive, has no tempo and no beats."""
    id = "source"
    reach = "network"
    bars = False

    def handle(self, address, args, now):
        return False

    def alive(self, now):
        return False

    def bpm(self, now):
        return None

    def beat(self, now):
        return None

    def phase(self, now):
        return None


class BeatSource(ClockSource):
    """A sender of beats and tempo: on_beat for each beat, on_bpm for a tempo, on_position for
    a position in the bar. Alive while its beats keep coming (2 beats of silence ends it), or,
    if it has sent only a tempo, for tempo_timeout (TEMPO_ONLY_TIMEOUT unless the source sets
    its own) after the last one. Beats from a source
    count only while it is alive and the master follows it, which the master decides."""

    def __init__(self, id, reach="network"):
        self.id, self.reach = id, reach
        self.clock = BeatClock()
        self.tempo = None           # the sender's own tempo, if it says
        self.last_tempo = None      # when it last did
        self.tempo_timeout = TEMPO_ONLY_TIMEOUT     # seconds alive after a tempo, without beats

    def on_beat(self, now, index=None):
        self.clock.beat_event(now, index)

    def on_bpm(self, now, bpm):
        """A tempo from the sender; True if it is one (20-500 BPM). Every valid one is stamped,
        however fast (tempo.cpp's fixed bug)."""
        bpm = float(bpm)
        if not valid_bpm(bpm):
            return False
        self.tempo, self.last_tempo = bpm, now
        return True

    def on_position(self, now, position):
        self.clock.position_event(now, float(position), self.bpm(now))

    def bpm(self, now):
        if self.tempo is not None:
            return self.tempo
        return 60.0 / self.clock.period if self.clock.period > 0 else None

    def alive(self, now):
        bpm = self.bpm(now)
        if self.clock.last_beat is not None:
            return fresh(now - self.clock.last_beat, bpm)
        return self.last_tempo is not None and now - self.last_tempo <= self.tempo_timeout

    def beat(self, now):
        if self.clock.last_beat is None:
            return None
        return self.clock.position(now, self.bpm(now))

    def phase(self, now):
        beat = self.beat(now)                   # its count's whole numbers are its beats
        return None if beat is None else beat % 1.0


class TapTempo(ClockSource):
    """Tap tempo, the always-present last source: from the second tap in a 15 s window, the
    tempo is the average of the last (up to 4) taps' gaps; each tap is a beat."""
    id = "tap"
    reach = "tap"

    def __init__(self, bpm=DEFAULT_BPM):
        self.tempo = float(bpm)
        self.clock = BeatClock()
        self.taps = []

    def tap(self, now):
        """A tap; returns the tempo it makes (from the second tap in a run), else None."""
        if self.taps and now - self.taps[-1] > TAP_WINDOW:
            self.taps = []
        if self.taps and now - self.taps[-1] <= TAP_DEBOUNCE:
            return None
        self.clock.tap(now, self.tempo)
        self.taps = (self.taps + [now])[-TAP_HISTORY:]
        if len(self.taps) >= 2:
            bpm = 60.0 * (len(self.taps) - 1) / (self.taps[-1] - self.taps[0])
            if valid_bpm(bpm):
                self.tempo = bpm
                return bpm
        return None

    def set_tempo(self, now, bpm):
        """Set the tempo (×2, ÷2) without moving the beat: it carries on from where it is now."""
        if not valid_bpm(bpm):
            return False
        position = self.clock.position(now, self.tempo)
        self.tempo = float(bpm)
        if position is not None:
            self.clock.count = math.floor(position)
            self.clock.anchor = now - (position - self.clock.count) * 60.0 / self.tempo
        return True

    def alive(self, now):
        return True

    def bpm(self, now):
        return self.tempo

    def beat(self, now):
        if self.clock.anchor is None:       # never tapped: it runs from the first time it's asked
            self.clock.anchor = now
        return self.clock.position(now, self.tempo)


class MasterClock:
    """Chooses the leading source by the priority order and turns it into what modules see:
    seconds, a continuous beat count, BPM and beats per bar, that beat ahead by the Lag
    compensation (the module docstring). Call update(now) as time moves."""

    def __init__(self):
        self.tap = TapTempo()
        self.sources = {self.tap.id: self.tap}
        self.priority = []              # the user's order (ids, kept even for absent sources)
        self.set_priority(DEFAULT_PRIORITY)
        self.beats_per_bar = DEFAULT_BEATS_PER_BAR
        self.restart = False            # modulators restart on the bar (those that ask the clock)
        self.quantize = DEFAULT_QUANTIZE    # the global Quantize: where a module whose own is "global" lands (#903)
        self.held = False               # update() keeps the beat where it is (--hold-clock: tests)
        self.leader = None
        self.now = None
        self.beat = 0.0                 # the counted beat: as the source and the performer have it
        self.bpm = DEFAULT_BPM
        self.lag_ms = 0.0               # Lag compensation: how late the picture is seen, ms
        self.uncompensated = set()      # ids of the sources whose Compensate is off
        self._early = 0.0               # beats the picture beat is ahead of the counted one now
        self._offset = 0.0              # master beat - leader's beat, while following it
        self._following = None          # whose beats the offset is for
        self._own = 0.0                 # the leader's beat at the last update, while following it
        self._glide = None              # (start time, from bpm) while the tempo glides in
        self._alive_since = {}          # id -> when it last became alive (None: not alive)
        self._returning = set()         # sources that went silent: they wait 4 steady bars

    # ------------------------------------------------------------ setup
    def add_source(self, source):
        """Add a clock source (the adapter interface). The tap is always there."""
        if source.reach not in REACHES[:2]:
            raise ValueError(f"a clock source is network or local, not {source.reach!r}")
        if source.id in self.sources:
            raise ValueError(f"there is already a clock source {source.id!r}")
        self.sources[source.id] = source
        if source.bars:
            source.quantum = self.beats_per_bar

    def order(self):
        """The sources in priority order: the user's order first, then the rest network before
        local; tap tempo always last."""
        listed = [i for i in self.priority if i in self.sources and i != self.tap.id]
        rest = sorted((s for i, s in self.sources.items() if i not in listed and i != self.tap.id),
                      key=lambda s: REACHES.index(s.reach))
        return [self.sources[i] for i in listed] + rest + [self.tap]

    def set_priority(self, ids):
        self.priority = [str(i).lower() for i in ids if str(i).lower() != self.tap.id]

    def set_beats_per_bar(self, n):
        n = int(n)
        if not 1 <= n <= MAX_BEATS_PER_BAR:
            return False
        if n != self.beats_per_bar:
            self.beats_per_bar = n
            for s in self.sources.values():
                if s.bars:
                    s.quantum = n
            leader = self.sources.get(self.leader)
            if leader is not None and leader.bars and self._following == leader.id:
                self._following = None          # line its bars up again, in the new length
        return True

    def set_lag(self, ms):
        """Set the Lag compensation (LAG_RANGE ms); False, changing nothing, for one outside it."""
        if not LAG_RANGE[0] <= ms <= LAG_RANGE[1]:
            return False
        self.lag_ms = float(ms)
        return True

    def set_compensate(self, source_id, on):
        """Switch a source's Compensate (off: its sender already compensates); False for an id
        that is no clock source here or anywhere (SOURCE_NAMES: USB MIDI keeps its switch with
        no port open)."""
        if source_id not in self.sources and source_id not in SOURCE_NAMES:
            return False
        (self.uncompensated.discard if on else self.uncompensated.add)(source_id)
        return True

    def compensates(self, source_id):
        return source_id not in self.uncompensated

    def load(self, settings):
        """A patch's "clock": {"priority": [ids], "beats_per_bar": n, "restart_on_bar": bool,
        "quantize": a QUANTIZE}; missing ones default (DEFAULT_PRIORITY, DEFAULT_BEATS_PER_BAR, off,
        DEFAULT_QUANTIZE)."""
        priority, beats, restart, quantize = self.read(settings)
        self.set_priority(priority)
        self.set_beats_per_bar(beats)
        self.restart = restart
        self.quantize = quantize

    @staticmethod
    def read(settings):
        """What load would set from `settings`, changing nothing: (priority, beats_per_bar,
        restart on the bar, the global Quantize).
        Raises (ValueError, TypeError, AttributeError) where load would, so a patch load can find
        out before it changes anything (scoobiekw/MagicLumenSynth#208)."""
        settings = settings or {}
        priority = list(settings.get("priority", DEFAULT_PRIORITY))
        beats = int(settings.get("beats_per_bar", DEFAULT_BEATS_PER_BAR))
        restart = settings.get("restart_on_bar", False)
        restart = restart if isinstance(restart, bool) else restart in (0, 1) and bool(restart)   # true/false or 1/0; else off
        quantize = settings.get("quantize")
        return (priority, beats if 1 <= beats <= MAX_BEATS_PER_BAR else DEFAULT_BEATS_PER_BAR, restart,
                quantize if quantize in QUANTIZE else DEFAULT_QUANTIZE)

    def settings(self):
        """The patch's "clock", as load takes it (restart_on_bar only when on, so a patch saved
        without it is saved the same). "quantize" is always there: a patch without it is from
        before the global Quantize (Host's _quantize_as_saved)."""
        return {"priority": list(self.priority), "beats_per_bar": self.beats_per_bar, "quantize": self.quantize,
                **({"restart_on_bar": True} if self.restart else {})}

    # ------------------------------------------------------------ running
    def tap_tempo(self, now, share=True):
        """A tap on tap tempo (/lumensynth/tap). Once the taps make a tempo, a leading source that
        takes one (take_tempo: Link) is given it, so the session's peers follow the tap, unless
        not `share` (the tap goes to Pulse, which moves the session itself: pulse_out.py); while
        tap tempo leads, on_master offers it as for any tempo."""
        bpm = self.tap.tap(now)
        if bpm is not None and share:
            self._share(bpm, now)
        return bpm

    def _share(self, bpm, now):
        """Give `bpm` to a leading source that takes a tempo (Link), so its peers follow."""
        leader = self.sources.get(self.leader)
        take = getattr(leader, "take_tempo", None) if leader is not None and leader is not self.tap else None
        if take is not None:
            take(bpm, now)

    def scaled_tempo(self, now, factor=1.0, step=0.0):
        """The leader's tempo times `factor` plus `step` BPM (the master's before anything leads),
        or None outside 20-500 BPM: what ×2, ÷2, +1 or −1 would make it."""
        leader = self.sources.get(self.leader)
        bpm = leader.bpm(now) if leader is not None else None
        bpm = (bpm if valid_bpm(bpm) else self.bpm) * factor + step
        return bpm if valid_bpm(bpm) else None

    def scale_tempo(self, now, factor=1.0, share=True, step=0.0):
        """Tap tempo's ×2 or ÷2 (/lumensynth/double_tempo, /lumensynth/halve_tempo, #532), or +1 or
        −1 BPM (`step`: /lumensynth/tempo_up, /lumensynth/tempo_down, #903): the
        leader's tempo times `factor` plus `step` (scaled_tempo), for tap tempo while it leads, or as a tap's
        (`share`) for a leading source that takes a tempo (Link: its peers follow; tap tempo
        keeps in step). A source that only sends its own tempo (Pulse over OSC, Resolume) keeps
        leading at it: Pulse is told over OSC (pulse_out.py). Returns the new tempo, or None when
        nothing takes it (or it is outside 20-500 BPM)."""
        bpm = self.scaled_tempo(now, factor, step)
        leader = self.sources.get(self.leader)
        take = getattr(leader, "take_tempo", None) if leader not in (None, self.tap) else None
        if bpm is None or not (leader in (None, self.tap) or share and take is not None):
            return None
        self.tap.set_tempo(now, bpm)
        if take is not None:
            take(bpm, now)
        return bpm

    def resync(self):
        """Resync (/lumensynth/resync, #532), as Pulse's: the beat nearest now starts a bar. The
        count moves by whole beats, by as few as it can (a bar's half or less, back or on). While
        a source whose beats carry the bar leads (Link) its bars are kept: Pulse, told over OSC,
        moves the session's. In the first bar it moves on, never back before the clock's start.
        Returns the beats moved, or None when kept."""
        leader = self.sources.get(self.leader)
        if leader is not None and leader.bars:
            return None
        bar = self.beats_per_bar
        k = round(self.beat) % bar
        shift = -k if k <= bar / 2 and self.beat >= k else (bar - k) % bar     # never before beat 0
        self.beat += shift
        self._offset += shift               # while following a leader's beats, they move too
        return shift

    def handle(self, address, args, now):
        """Offer a control message to the sources; True if one took it."""
        return any(s.handle(address, args, now) for s in self.order())

    def _steady(self, source, now):
        since, bpm = self._alive_since.get(source.id), source.bpm(now)
        return since is not None and valid_bpm(bpm) and (now - since) * bpm / 60.0 >= RETURN_BARS * self.beats_per_bar

    def _choose(self, now):
        order = self.order()
        current = self.sources.get(self.leader)
        if current is None or self._alive_since.get(current.id) is None:
            return next(s for s in order if self._alive_since.get(s.id) is not None)
        for s in order[:order.index(current)]:
            if self._alive_since.get(s.id) is not None and (s.id not in self._returning or self._steady(s, now)):
                return s
        return current

    def update(self, now):
        """Move the clock on to `now`: check who is alive, hand over if the leader changes, and
        advance the beat. Held (once it has a leader), it only notes the time: the beat, the
        tempo and the leader stay as they are and the sources aren't read, so a test's quantized
        Take can't land; let go, the beat carries on from where it was held."""
        if self.held and self.leader is not None:
            self.now = now
            self._following = None              # let go: the leader's beats carry on from ours
            self._glide = None
            return
        dt = 0.0 if self.now is None else max(now - self.now, 0.0)
        self.now = now
        first, counted = self.leader is None, self.beat
        for s in self.sources.values():
            if s.alive(now):
                if self._alive_since.get(s.id) is None:
                    self._alive_since[s.id] = now
            elif self._alive_since.get(s.id) is not None:
                self._alive_since[s.id] = None
                self._returning.add(s.id)
        leader = self._choose(now)
        if leader.id != self.leader:
            self.leader = leader.id
            self._returning.discard(leader.id)
            self._glide = None if first else (now, self.bpm)
        self._advance(leader, now, dt, first)
        self._move_early(self.beat - counted, first)
        for s in self.sources.values():
            hook = getattr(s, "on_master", None)
            if hook is not None:
                hook(now, self.bpm, s.id == self.leader)

    def _advance(self, leader, now, dt, first):
        target = leader.bpm(now)
        target = target if valid_bpm(target) else self.bpm
        own = leader.beat(now)
        if self._glide is not None:
            start, from_bpm = self._glide
            g = min((now - start) / TEMPO_GLIDE, 1.0)
            bpm = from_bpm + (target - from_bpm) * g
            self.beat += dt * (self.bpm + bpm) / 120.0      # the mean tempo over the step
            self.bpm = bpm
            if g >= 1.0:
                self._glide = None
                self._following = None                      # follow its beats from here on
            return
        self.bpm = target
        if own is None:                                     # a tempo-only source: count at it
            self.beat += dt * target / 60.0
            self._following = None
            return
        if self._following != leader.id:                    # its beats, carrying on from ours
            self._offset = self.beat - own
            self._following = leader.id
            if first:                                       # nothing is on the beat yet: there at once
                self._offset += self._short(leader, now, own)
        else:
            step = own - self._own
            if leader.bars and valid_bpm(leader.bpm(now)):  # its beat may move (a peer joins): ours runs
                step = dt * target / 60.0                   # on at the tempo and eases after it
                self._offset = self.beat + step - own
            most = PHASE_GLIDE * max(step, 0.0)             # of the leader's step: so never back
            self._offset += min(max(self._short(leader, now, own), -most), most)
        self._own = own
        self.beat = own + self._offset

    def _short(self, leader, now, own):
        """The shorter way, in beats, from where `own` plus the offset stands to the leader's
        place: in its bar for one whose beats carry it (Link), else in its beat; 0 for one that
        says neither."""
        length = self.beats_per_bar if leader.bars else 1
        place = own % length if leader.bars else leader.phase(now)
        if place is None:
            return 0.0
        return (place - (own + self._offset) + length / 2) % length - length / 2

    def _move_early(self, step, first):
        """Move how far ahead the picture beat is towards what the amount, the leader's switch and
        the tempo call for: at once before the first beat, else by at most LAG_GLIDE of the counted
        beat's own `step`, so the picture beat never runs back for it."""
        wanted = self.lag_ms / 1000.0 * self.bpm / 60.0 if self.compensates(self.leader) else 0.0
        most = math.inf if first else LAG_GLIDE * max(step, 0.0)
        self._early += min(max(wanted - self._early, -most), most)

    @property
    def picture_beat(self):
        """The beat the picture is drawn on: the counted one (`beat`), ahead by the Lag compensation."""
        return self.beat + self._early

    def reading(self):
        """The clock as modules see it now (ClockReading), its beat the picture beat."""
        return ClockReading(self.picture_beat, self.bpm, self.beats_per_bar, self.restart)

    def status(self, now):
        """ "beat" is the counted beat, for the bar and beat counter and the tempo light; "lag" is the
        Lag compensation: {"ms": the amount, "early_ms": how far ahead the picture beat is now,
        "compensated": whether the leading source is}."""
        return {"leader": self.leader, "bpm": self.bpm, "beat": self.beat, "picture_beat": self.picture_beat,
                "beats_per_bar": self.beats_per_bar, "restart_on_bar": self.restart,
                "quantize": self.quantize,
                "lag": {"ms": self.lag_ms, "early_ms": self._early * 60000.0 / self.bpm,
                        "compensated": self.compensates(self.leader)},
                "sources": [{"id": s.id, "reach": s.reach, "alive": bool(s.alive(now)), "bpm": s.bpm(now),
                             "compensate": self.compensates(s.id)} for s in self.order()]}
