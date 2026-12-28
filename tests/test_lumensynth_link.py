"""Ableton Link as a master clock source (link_clock.py).

Link is a network source, first in the default priority order. It leads only when it is switched
on and another Link app (a peer) is in the session: alone, it would only echo the host's own
tempo. While it leads, the master's bars line up with the session's: Link's quantum is the
host's beats per bar (Link apps such as Pulse assume 4/4; a host set to 3 beats a bar counts its
bars in 3s), so the master's position in the bar is Link's phase, and its beat count carries on
from where it was, moved by whole bars only. It gets there, and follows a move of Link's phase,
by running a little faster or slower, never by a jump or back. While another source leads, the host offers its
tempo to the session, so Link peers follow a tap, MIDI clock or Resolume. Start/stop sync is
off. Link is off until switched on (/lumensynth/link 1|0, kept in the settings folder).

Most of this runs on a fake session (the seam link_clock.py talks to Link through), on test
time: nothing here touches the network. The real binding is only built, never switched on, so a
test run never asks the firewall for anything."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth.clock import DEFAULT_PRIORITY  # noqa: E402
from lumensynth.clock import TEMPO_GLIDE  # noqa: E402
from lumensynth.clock import ClockSource  # noqa: E402
from lumensynth.clock import MasterClock  # noqa: E402
from lumensynth.link_clock import LINK  # noqa: E402
from lumensynth.link_clock import LinkSource  # noqa: E402

FRAME = 1 / 60
TEMPOS_AND_BARS = [(90, 3), (120, 4), (174, 7)]


class FakeSession:
    """A Link session on test time: a timeline (beat b0 at t0, bpm on), its peers, and what the
    host proposed. Beat 0 is a bar's downbeat for any quantum, as in Link."""

    def __init__(self, bpm=120.0, peers=0, b0=0.0, t0=0.0):
        self.enabled = False
        self.peers_ = peers
        self.bpm, self.b0, self.t0 = bpm, b0, t0
        self.proposed = []          # [(bpm, now)] the host set
        self.closed = False

    def peers(self):
        return self.peers_

    def tempo(self, now):
        return self.bpm

    def beat(self, now, quantum):
        return self.b0 + (now - self.t0) * self.bpm / 60.0

    def set_tempo(self, bpm, now):
        self.b0, self.t0 = self.beat(now, None), now
        self.bpm = bpm
        self.proposed.append((bpm, now))

    def close(self):
        self.closed = True

    def peer_sets(self, bpm, now):
        """A peer changes the session's tempo (not the host: nothing is proposed)."""
        self.b0, self.t0, self.bpm = self.beat(now, None), now, bpm


class Leader(ClockSource):
    """A local source that is always there at a fixed tempo (as Pulse would be), named pulse."""
    id, reach = "pulse", "local"

    def __init__(self, bpm):
        self.tempo = bpm

    def alive(self, now):
        return True

    def bpm(self, now):
        return self.tempo


def source(session):
    """A LinkSource over `session`, switched on."""
    s = LinkSource(lambda: session)
    s.set_enabled(True)
    return s


def run(clock, start, stop):
    """Move `clock` from start to stop (seconds) a frame at a time."""
    t = start
    while t < stop:
        clock.update(t)
        t += FRAME
    clock.update(stop)


def phase(beat, bar):
    return beat % bar


# ------------------------------------------------------------------ the source
def test_link_comes_first_in_the_default_priority_order():
    assert DEFAULT_PRIORITY[0] == LINK
    clock = MasterClock()
    clock.add_source(LinkSource(FakeSession))
    assert [s.id for s in clock.order()][0] == LINK


def test_link_is_off_until_switched_on_and_opens_no_session_till_then():
    opened = []
    s = LinkSource(lambda: opened.append(FakeSession(peers=2)) or opened[-1])
    assert not s.enabled and opened == [] and not s.alive(0.0)
    s.set_enabled(True)
    assert s.enabled and len(opened) == 1 and opened[0].enabled


def test_link_leads_only_with_a_peer_to_follow():
    session = FakeSession(bpm=100.0, peers=0)
    s = source(session)
    assert not s.alive(1.0)                 # alone: it would echo the host's own tempo
    session.peers_ = 1
    assert s.alive(1.0) and s.bpm(1.0) == 100.0
    s.set_enabled(False)
    assert not s.alive(1.0) and s.bpm(1.0) is None and not session.enabled


def test_switching_link_off_and_on_reuses_its_session_and_release_closes_it():
    sessions = []
    s = LinkSource(lambda: sessions.append(FakeSession()) or sessions[-1])
    s.set_enabled(True)
    s.set_enabled(False)
    s.set_enabled(True)
    assert len(sessions) == 1
    s.release()
    assert sessions[0].closed and not s.enabled


# ------------------------------------------------------------------ leading: bars line up
@pytest.mark.parametrize("beats_per_bar", [4, 3])
def test_while_link_leads_the_masters_place_in_the_bar_is_links_phase(beats_per_bar):
    clock = MasterClock()
    clock.set_beats_per_bar(beats_per_bar)
    session = FakeSession(bpm=120.0, peers=1, b0=1.3)     # the session is 1.3 beats into a bar
    clock.add_source(source(session))
    run(clock, 0.0, 2.0)
    assert clock.leader == LINK
    assert phase(clock.beat, beats_per_bar) == pytest.approx(phase(session.beat(2.0, None), beats_per_bar))


def test_taking_the_lead_moves_the_beat_count_by_whole_bars_only():
    clock = MasterClock()                                  # 4 beats a bar
    session = FakeSession(bpm=120.0, peers=0, b0=0.5)
    link = source(session)
    clock.add_source(link)
    run(clock, 0.0, 10.0)                                  # tap leads at 120: 20 beats
    before = clock.beat
    session.peers_ = 1                                     # a peer joins at the same tempo
    run(clock, 10.0, 10.0 + TEMPO_GLIDE + 1.0)
    assert clock.leader == LINK
    expected = before + (TEMPO_GLIDE + 1.0) * 2.0          # where the count would have run on to
    assert abs(clock.beat - expected) <= 2.0               # moved by under half a bar
    assert phase(clock.beat, 4) == pytest.approx(phase(session.beat(clock.now, None), 4))


def test_the_tempo_glides_to_links_and_the_bars_ease_into_line_once_it_has():
    clock = MasterClock()
    session = FakeSession(peers=0)
    clock.add_source(source(session))
    run(clock, 0.0, 5.0)                                   # tap leads at 120, and Link has it too
    session.peers_ = 1                                     # a peer joins and sets 90
    session.peer_sets(90.0, 5.0)
    clock.update(5.0 + FRAME)
    assert clock.bpm > 90.0                                # gliding from tap tempo's 120
    run(clock, 5.0 + FRAME, 5.0 + TEMPO_GLIDE + 4 * 60 / 90 + FRAME)     # ...then at most a bar
    assert clock.bpm == pytest.approx(90.0)
    assert phase(clock.beat, 4) == pytest.approx(phase(session.beat(clock.now, None), 4))


@pytest.mark.parametrize("bpm, bar", TEMPOS_AND_BARS)
def test_link_as_the_very_first_source_takes_its_place_at_once(bpm, bar):
    """Nothing is on the beat yet: no glide of the tempo, and no easing of the beat."""
    clock = MasterClock()
    clock.set_beats_per_bar(bar)
    session = FakeSession(bpm=bpm, peers=1, b0=1.3)
    clock.add_source(source(session))
    clock.update(0.0)
    assert (clock.leader, clock.bpm) == (LINK, bpm)
    assert clock.beat % bar == pytest.approx(1.3)


def test_a_new_bar_length_realigns_to_links_phase_in_it():
    clock = MasterClock()
    session = FakeSession(bpm=120.0, peers=1, b0=2.0)
    clock.add_source(source(session))
    run(clock, 0.0, 1.0)
    clock.set_beats_per_bar(3)
    run(clock, 1.0, 2.0)
    assert phase(clock.beat, 3) == pytest.approx(phase(session.beat(2.0, None), 3))


def test_the_link_reading_follows_the_session_frame_by_frame():
    clock = MasterClock()
    session = FakeSession(bpm=120.0, peers=1)
    clock.add_source(source(session))
    run(clock, 0.0, 1.0)
    start = clock.beat
    session.peer_sets(150.0, 1.0)                          # a peer changes the tempo
    run(clock, 1.0, 3.0)
    assert clock.bpm == pytest.approx(150.0)
    assert clock.beat - start == pytest.approx(2.0 * 150 / 60, abs=1e-6)
    assert session.proposed == []                          # it follows: it never pushes back


# ------------------------------------------------------------------ following: tempo out
def test_while_another_source_leads_the_host_offers_its_tempo_to_the_session():
    clock = MasterClock()
    session = FakeSession(bpm=120.0, peers=0)
    clock.add_source(source(session))
    for t in (0.0, 0.5, 1.0, 1.5):                         # tapped at 120 BPM
        clock.tap.tap(t)
    clock.tap.tap(2.0)
    clock.tap.tempo = 96.0                                  # ...then a new tempo
    run(clock, 2.0, 3.0)
    assert session.bpm == pytest.approx(96.0)
    assert session.proposed and len(session.proposed) == 1  # once, not every frame


def test_tapping_while_link_leads_sets_the_sessions_tempo_for_every_peer():
    clock = MasterClock()
    session = FakeSession(bpm=120.0, peers=1)
    clock.add_source(source(session))
    run(clock, 0.0, 1.0)
    assert clock.leader == LINK
    assert clock.tap_tempo(1.0) is None and session.proposed == []          # one tap: no tempo yet
    for t in (1.6, 2.2, 2.8):                                               # 100 BPM
        clock.tap_tempo(t)
    assert session.bpm == pytest.approx(100.0) and session.proposed[-1] == (pytest.approx(100.0), 2.8)
    run(clock, 2.8, 4.0)
    assert clock.leader == LINK and clock.bpm == pytest.approx(100.0)       # the host follows it too


def test_a_tap_doesnt_move_link_while_another_source_leads():
    clock = MasterClock()
    session, pulse = FakeSession(bpm=120.0, peers=0), Leader(140.0)
    clock.add_source(source(session))
    clock.add_source(pulse)
    clock.set_priority(["pulse", "link"])
    run(clock, 0.0, 1.0)
    assert clock.leader == "pulse"
    before = list(session.proposed)
    for t in (1.0, 1.6, 2.2):
        clock.tap_tempo(t)
    assert session.proposed == before and session.bpm == pytest.approx(140.0)


def test_switched_off_link_offers_nothing():
    clock = MasterClock()
    session = FakeSession(bpm=120.0, peers=0)
    link = source(session)
    link.set_enabled(False)
    clock.add_source(link)
    clock.tap.tempo = 80.0
    run(clock, 0.0, 1.0)
    assert session.proposed == []


# ------------------------------------------------------------------ the real binding
def test_the_real_binding_reads_a_session_without_joining_the_network():
    pytest.importorskip("link")
    from lumensynth.link_clock import open_session  # noqa: PLC0415

    session = open_session(clock=lambda: 0.0)
    try:
        assert session.enabled is False and session.peers() == 0
        assert session.tempo(0.0) == pytest.approx(120.0)
        a, b = session.beat(0.0, 4), session.beat(0.5, 4)
        assert b - a == pytest.approx(1.0, abs=1e-3)       # 120 BPM: a beat every half second
        session.set_tempo(90.0, 0.0)
        assert session.tempo(0.0) == pytest.approx(90.0)
    finally:
        session.close()


# ------------------------------------------------------------------ through the Host
pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth.host import LINK_ADDRESS  # noqa: E402
from test_lumensynth_lag import assert_runs_on  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def sessions():
    return []


def make_host(ctx, sessions, folder=None):
    return Host((8, 6), ctx=ctx, folder=folder,
                link_session=lambda: sessions.append(FakeSession(peers=1)) or sessions[-1])


def test_link_is_switched_on_and_off_over_osc_and_reported(ctx, sessions):
    with make_host(ctx, sessions) as host:
        assert host.status()["link"] == {"enabled": False, "peers": 0}
        host.apply_control_message(LINK_ADDRESS, [1])
        assert host.status()["link"] == {"enabled": True, "peers": 1}
        assert (LINK_ADDRESS, [1]) in host.controls()
        host.set_time(1.0)
        assert host.status()["clock"]["leader"] == LINK
        host.apply_control_message(LINK_ADDRESS, [0])
        assert host.status()["link"]["enabled"] is False
        assert (LINK_ADDRESS, [0]) in host.controls()


def test_a_tap_over_osc_reaches_links_peers(ctx, sessions):
    with make_host(ctx, sessions) as host:
        host.apply_control_message(LINK_ADDRESS, [1])
        host.set_time(1.0)                                                  # the clock moves on
        assert host.status()["clock"]["leader"] == LINK
        for t in (2.0, 2.5, 3.0):                                           # 120 -> taps at 120
            host.set_time(t)
            assert host.apply_control_message("/lumensynth/tap", [])
        for t in (3.75, 4.5):                                               # ...then at 80
            host.set_time(t)
            host.apply_control_message("/lumensynth/tap", [])
        assert sessions[0].bpm == pytest.approx(90.0)                       # the last 4 taps: 3 beats in 2 s
        host.set_time(5.0)
        assert host.status()["clock"]["bpm"] == pytest.approx(sessions[0].bpm)


def test_link_being_on_is_kept_in_the_settings_folder_not_the_patch(ctx, sessions, tmp_path):
    with make_host(ctx, sessions, str(tmp_path)) as host:
        host.load_patch(rig.starter())
        host.apply_control_message(LINK_ADDRESS, [1])
        assert "enabled" not in str(host.patch())
    assert sessions[-1].closed                             # releasing the Host leaves the session
    with make_host(ctx, sessions, str(tmp_path)) as host:
        assert host.status()["link"]["enabled"] is True


def test_a_saved_priority_order_without_link_keeps_link_after_the_sources_it_lists(ctx, sessions):
    with make_host(ctx, sessions) as host:
        host.load_patch({"format": 1, "clock": {"priority": ["pulse", "resolume", "tap"]},
                         "instances": [], "wires": []})
        ids = [s["id"] for s in host.status()["clock"]["sources"]]
        assert ids.index(LINK) > ids.index("resolume") and ids[-1] == "tap"


# ------------------------------------------------------------------ eased in, never a jump
@pytest.fixture
def eased(ctx, sessions):
    """eased(bpm, bar, place, lag): a Host on tap tempo's 120 BPM with `lag` ms of Lag
    compensation, and Link on, its session at `bpm` and `place` of a bar ahead of the host's
    place in its own, without a peer until join()."""
    made = []

    def make(bpm, bar, place=0.4, lag=0):
        host = make_host(ctx, sessions)
        made.append(host)
        host.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}],
                         "clock": {"beats_per_bar": bar}})
        assert host.apply_control_message("/lumensynth/lag_compensation", [lag])
        assert host.apply_control_message(LINK_ADDRESS, [1])
        session = sessions[-1]
        session.peers_ = 0
        play(host, 3.0)

        def join():
            session.peer_sets(bpm, host.time)
            session.b0 += host.clock.beat + place * bar - session.beat(host.time, bar)
            session.peers_ = 1
        return host, session, join
    yield make
    for host in made:
        host.release()


def play(host, until):
    """[(t, counted beat, picture beat)] now and a frame at a time to `until` seconds: a jump at
    the first of them shows."""
    seen, t = [(host.time, host.clock.beat, host.clock.picture_beat)], host.time
    while t < until - 1e-9:
        t = min(t + FRAME, until)
        host.set_time(t)
        seen.append((t, host.clock.beat, host.clock.picture_beat))
    return seen


def play_for(host, seconds):
    return play(host, host.time + seconds)


def off_the_bar(host, session):
    """How far the counted beat's place in the bar is from Link's, in beats (-bar/2 to bar/2)."""
    bar = host.clock.beats_per_bar
    return (host.clock.beat - session.beat(host.time, bar) + bar / 2) % bar - bar / 2


def assert_no_jump(seen, bpm):
    """Neither beat runs back, nor passes a whole beat (so no bar line) over or meets one twice
    (assert_runs_on), and the counted one moves at most half as fast again as the faster tempo."""
    assert_runs_on(seen)
    assert max(b - a for (_, a, _), (_, b, _) in zip(seen, seen[1:])) <= 1.5 * max(bpm, 120) / 60 * FRAME + 1e-9


def assert_in_line(host, session):
    """On Link's beat and bar, and staying there."""
    bar = host.clock.beats_per_bar
    for t, beat, _ in play_for(host, 1.0):
        off = (beat - session.beat(t, bar) + bar / 2) % bar - bar / 2
        assert off == pytest.approx(0, abs=1e-6), t


@pytest.mark.parametrize("place", [0.3, 0.7, 0.499])      # Link ahead, behind, and half a bar off
@pytest.mark.parametrize("lag", [0, 500, -200])
@pytest.mark.parametrize("bpm, bar", TEMPOS_AND_BARS)
def test_link_taking_over_is_eased_in_onto_its_bar_the_shorter_way(eased, bpm, bar, lag, place):
    host, session, join = eased(bpm, bar, place, lag)
    join()
    seen = play_for(host, TEMPO_GLIDE + 4 * FRAME)          # just past the glide, following
    assert host.clock.leader == LINK
    off, beat, link = off_the_bar(host, session), host.clock.beat, session.beat(host.time, bar)
    seen += play_for(host, bar * 60 / bpm)                 # half a bar at most, at half speed: a bar
    assert_no_jump(seen, bpm)
    moved = (host.clock.beat - beat) - (session.beat(host.time, bar) - link)
    assert moved == pytest.approx(-off, abs=1e-6)          # the shorter way, by what it was off
    assert_in_line(host, session)


@pytest.mark.parametrize("lag", [0, 500])
@pytest.mark.parametrize("bpm, bar", TEMPOS_AND_BARS)
def test_a_move_of_links_phase_while_it_leads_is_eased_too(eased, bpm, bar, lag):
    """A peer joining or restarting the session's bar moves the beat Link gives: on, back, a
    little, half a bar, or back to 0."""
    host, session, join = eased(bpm, bar, lag=lag)
    join()
    play_for(host, TEMPO_GLIDE + bar * 60 / bpm + 1.0)
    for move in (1.3, -1.3, 0.04, -0.04, bar / 2, "restart"):
        if move == "restart":
            session.b0, session.t0 = 0.0, host.time
        else:
            session.b0 += move
        assert_no_jump(play_for(host, bar * 60 / bpm + 3 * FRAME), bpm)
        assert off_the_bar(host, session) == pytest.approx(0, abs=1e-6), move


def test_a_link_tempo_past_the_clocks_range_still_has_its_beat_followed():
    clock = MasterClock()
    session = FakeSession(bpm=120.0, peers=1)
    clock.add_source(source(session))
    run(clock, 0.0, 1.0)
    session.peer_sets(600.0, 1.0)                           # Link allows it; the clock's tempo stays
    start = clock.beat
    run(clock, 1.0, 3.0)
    assert clock.beat - start == pytest.approx(2.0 * 600 / 60, abs=1e-6)


@pytest.mark.parametrize("bpm, bar", TEMPOS_AND_BARS)
def test_a_new_bar_length_while_link_leads_is_eased_too(eased, bpm, bar):
    host, session, join = eased(bpm, bar)
    join()
    play_for(host, TEMPO_GLIDE + bar * 60 / bpm + 1.0)
    for new in (5, 2, bar):
        assert host.apply_control_message("/lumensynth/beats_per_bar", [new])
        assert_no_jump(play_for(host, new * 60 / bpm + 3 * FRAME), bpm)
        assert off_the_bar(host, session) == pytest.approx(0, abs=1e-6), new


@pytest.mark.parametrize("bpm, bar", TEMPOS_AND_BARS)
def test_resync_and_tap_while_link_eases_in_act_as_ever(eased, bpm, bar):
    """Resync keeps Link's bars (moving nothing), and a tap's tempo goes into the session."""
    host, session, join = eased(bpm, bar)
    join()
    play_for(host, TEMPO_GLIDE + 3 * FRAME)
    beat = host.clock.beat
    assert host.apply_control_message("/lumensynth/resync", [])
    assert host.clock.beat == beat
    seen = []
    for _ in range(3):                                      # taps half a second apart: 120 BPM
        assert host.apply_control_message("/lumensynth/tap", [])
        seen += play_for(host, 0.5)
    assert session.bpm == pytest.approx(120)
    seen += play_for(host, bar * 0.5 + 1.0)
    assert_no_jump(seen, bpm)
    assert off_the_bar(host, session) == pytest.approx(0, abs=1e-6)


@pytest.mark.parametrize("bpm, bar", TEMPOS_AND_BARS)
def test_restart_on_the_bar_restarts_once_a_bar_and_then_on_links_bars(eased, bpm, bar):
    """A saw over a bar that restarts on it, through Link's takeover: it drops back once for each
    bar line the clock passes, and once the beat is in line, on Link's."""
    host, session, join = eased(bpm, bar, place=0.6)
    lfo = "/lumensynth/pattern1/angle/mod/"
    for setting, value in (("shape", "saw_up"), ("rate", "1 bar"), ("restart", "bar"), ("depth", 0.25)):
        assert host.apply_control_message(lfo + setting, [value])
    play_for(host, FRAME)
    first, last, drops = host.clock.beat, None, []
    join()
    start = host.time
    while host.time < start + TEMPO_GLIDE + 3 * bar * 60 / bpm:
        play_for(host, FRAME)
        host.run_frame()
        value = dict(host.controls())["/lumensynth/pattern1/angle"][0]
        if last is not None and value < last - 1:
            drops.append((host.time, session.beat(host.time, bar) % bar))
        last = value
    assert len(drops) == host.clock.beat // bar - first // bar
    in_line = start + TEMPO_GLIDE + bar * 60 / bpm
    after = [place for t, place in drops if t > in_line]
    assert after and all(place < 1.5 * bpm / 60 * FRAME for place in after), drops
