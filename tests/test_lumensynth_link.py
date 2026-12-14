"""Ableton Link as a master clock source (link_clock.py).

Link is a network source, first in the default priority order. It leads only when it is switched
on and another Link app (a peer) is in the session: alone, it would only echo the host's own
tempo. While it leads, the master's bars line up with the session's: Link's quantum is the
host's beats per bar (Link apps such as Pulse assume 4/4; a host set to 3 beats a bar counts its
bars in 3s), so the master's position in the bar is Link's phase, and its beat count carries on
from where it was, moved by whole bars only. While another source leads, the host offers its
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


def test_the_tempo_glides_to_links_and_the_bars_align_once_it_has():
    clock = MasterClock()
    session = FakeSession(peers=0)
    clock.add_source(source(session))
    run(clock, 0.0, 5.0)                                   # tap leads at 120, and Link has it too
    session.peers_ = 1                                     # a peer joins and sets 90
    session.peer_sets(90.0, 5.0)
    clock.update(5.0 + FRAME)
    assert clock.bpm > 90.0                                # gliding from tap tempo's 120
    run(clock, 5.0 + FRAME, 5.0 + TEMPO_GLIDE + 0.5)
    assert clock.bpm == pytest.approx(90.0)
    assert phase(clock.beat, 4) == pytest.approx(phase(session.beat(clock.now, None), 4))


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
