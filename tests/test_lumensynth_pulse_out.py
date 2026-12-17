"""Tap guides Pulse (scoobiekw/MagicLumenSynth#532): tap, ÷2, ×2 and Resync act on the master
clock and, when File > Settings > Pulse says, go to Pulse's OSC input too, each its address with
a 1 (Pulse's manual, Preferences > OSC Input: "an int32 or float32 with a value of 1").

A stub OSC listener stands in for Pulse: a UDP socket on this machine whose port the setting
names."""
import logging
import os
import socket
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import pulse_out  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.clock import BeatSource  # noqa: E402
from lumensynth.clock import MasterClock  # noqa: E402
from lumensynth.osc import parse_packet  # noqa: E402

PRESSES = {"/lumensynth/tap": "/tap", "/lumensynth/halve_tempo": "/half",
           "/lumensynth/double_tempo": "/double", "/lumensynth/resync": "/resync"}


# --- the setting

def test_the_setting_is_off_by_default_at_pulses_own_port_and_addresses(tmp_path):
    folder = str(tmp_path)
    assert settings.read_pulse(folder) == settings.DEFAULT_PULSE == {
        "on": False, "host": "127.0.0.1", "port": 3334,
        "addresses": {"tap": "/tap", "half": "/half", "double": "/double", "resync": "/resync"}}
    kept = settings.write_pulse(folder, {"on": True, "host": " pulse.local ", "port": "3340",
                                         "addresses": {"resync": "/pulse/resync"}})
    assert kept == {"on": True, "host": "pulse.local", "port": 3340,
                    "addresses": {"tap": "/tap", "half": "/half", "double": "/double", "resync": "/pulse/resync"}}
    assert settings.read_pulse(folder) == kept


@pytest.mark.parametrize("bad", [None, {"on": 1}, {"host": ""}, {"host": "a b"}, {"port": 0}, {"port": 65536},
                                 {"port": "x"}, {"port": True}, {"addresses": {"tap": "tap"}},
                                 {"addresses": {"tap": "/t ap"}}, {"addresses": {"sync": "/sync"}}, {"colour": 1}])
def test_a_setting_that_wont_do_is_refused(bad):
    with pytest.raises(ValueError):
        settings.check_pulse(bad)


def test_a_damaged_file_reads_as_the_default(tmp_path):
    (tmp_path / settings.PULSE).write_text("{not json", encoding="utf-8")
    assert settings.read_pulse(str(tmp_path)) == settings.DEFAULT_PULSE


# --- the master clock's ÷2, ×2 and Resync

class LinkLike(BeatSource):
    """A source whose beats carry the bar and which takes a tapped tempo, as Link does."""
    bars = True

    def __init__(self):
        super().__init__("link")
        self.taken = []

    def take_tempo(self, bpm, now):
        self.taken.append(bpm)


def running_clock():
    c = MasterClock()
    c.update(0.0)
    c.update(1.0)                       # tap tempo leads at 120 BPM: beat 2
    return c


def test_halve_and_double_change_the_tempo_and_the_beat_carries_on():
    c = running_clock()
    assert c.scale_tempo(1.0, 2.0) == 240.0
    c.update(1.0)
    assert c.beat == pytest.approx(2.0) and c.bpm == 240.0      # no jump where it changed
    c.update(1.5)
    assert c.beat == pytest.approx(4.0)                         # at the new tempo from there
    assert c.scale_tempo(1.5, 0.5) == 120.0
    c.update(2.0)
    assert c.beat == pytest.approx(5.0) and c.bpm == 120.0


def test_a_tempo_outside_20_to_500_bpm_is_kept_as_it_is():
    c = running_clock()
    c.tap.set_tempo(1.0, 400.0)
    c.update(1.0)
    assert c.scale_tempo(1.0, 2.0) is None and c.tap.tempo == 400.0


def test_while_link_leads_its_peers_take_the_new_tempo_as_a_taps():
    c = MasterClock()
    link = LinkLike()
    c.add_source(link)
    link.on_bpm(0.0, 120.0)
    link.on_beat(0.0)
    c.update(0.0)
    assert c.leader == "link"
    assert c.scale_tempo(0.0, 0.5) == 60.0 and link.taken == [60.0]


def test_sent_to_pulse_link_isnt_given_the_tempo_pulse_moves_the_session_itself():
    """Measured with Pulse 2.0.1 (BPM Feedback on): ÷2 sent to Pulse and given to Link's peers
    halved the tempo twice, 239.6 to 59.9."""
    c = MasterClock()
    link = LinkLike()
    c.add_source(link)
    link.on_bpm(0.0, 120.0)
    link.on_beat(0.0)
    c.update(0.0)
    assert c.scale_tempo(0.0, 0.5, share=False) is None and c.tap.tempo == 120.0
    for t in (0.5, 1.0, 1.5):
        c.tap_tempo(t, share=False)
    assert link.taken == [] and c.tap.tempo == 120.0


def test_while_a_source_that_sends_only_its_tempo_leads_halve_and_double_leave_it():
    """Pulse over OSC or Resolume: the tempo is theirs (Pulse is told over OSC), and tap tempo,
    should it lead later, keeps its own."""
    c = MasterClock()
    pulse = BeatSource("pulse")
    c.add_source(pulse)
    pulse.on_bpm(0.0, 128.0)
    c.update(0.0)
    assert c.leader == "pulse" and c.scaled_tempo(0.0, 0.5) == 64.0
    assert c.scale_tempo(0.0, 0.5) is None and c.tap.tempo == 120.0


@pytest.mark.parametrize("beat, moved", [(8.2, 0), (9.0, -1), (10.0, -2), (11.0, 1), (6.9, 1), (0.9, 3), (1.0, -1)])
def test_resync_makes_the_nearest_beat_a_bars_first_by_as_few_beats_as_it_can(beat, moved):
    c = running_clock()
    c.beat = beat
    c.held = True                       # the beat stays where the test put it
    assert c.resync() == moved
    assert c.beat == pytest.approx(beat + moved) and round(c.beat) % c.beats_per_bar == 0 and c.beat >= 0


def test_resync_carries_on_from_the_new_bar():
    c = running_clock()                 # beat 2: the nearest bar start is 2 back or 2 on
    assert c.resync() == -2
    c.update(1.5)
    assert c.beat == pytest.approx(1.0)


def test_resync_keeps_links_bars():
    c = MasterClock()
    link = LinkLike()
    c.add_source(link)
    link.on_bpm(0.0, 120.0)
    link.on_beat(0.0)
    c.update(0.0)
    c.update(0.5)
    assert c.resync() is None and c.beat == pytest.approx(1.0)


# --- through the host, to a stub Pulse

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((8, 6), ctx=ctx, folder=str(tmp_path)) as h:
        yield h


@pytest.fixture
def stub_pulse():
    """Pulse's OSC input: a UDP socket listening on a free port of this machine."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(2.0)
    yield s
    s.close()


def received(sock):
    data, _ = sock.recvfrom(65536)
    return list(parse_packet(data))


def nothing_came(sock):
    sock.settimeout(0.2)
    try:
        sock.recvfrom(65536)
    except socket.timeout:
        return True
    finally:
        sock.settimeout(2.0)
    return False


def test_each_press_sends_its_address_with_a_1_to_pulse(host, stub_pulse):
    port = stub_pulse.getsockname()[1]
    host.set_pulse({"on": True, "host": "localhost", "port": port})
    assert host.pulse_out.wait(5)                   # a name: looked up on a thread of its own
    for press, address in PRESSES.items():
        assert host.apply_control_message(press, [1.0])
        [(got, args)] = received(stub_pulse)
        assert (got, args) == (address, [1]) and type(args[0]) is int      # an int32 1
    assert host.status()["pulse_out"]["sent"] == 4


def test_pulses_addresses_are_those_set(host, stub_pulse, tmp_path):
    port = stub_pulse.getsockname()[1]
    addresses = {"tap": "/p/tap", "half": "/p/half", "double": "/p/double", "resync": "/p/resync"}
    host.set_pulse({"on": True, "port": port, "addresses": addresses})
    assert settings.read_pulse(str(tmp_path))["addresses"] == addresses     # kept in the settings folder
    for press, action in zip(PRESSES, ("tap", "half", "double", "resync")):
        assert host.apply_control_message(press, [])
        assert received(stub_pulse) == [(addresses[action], [1])]


def test_off_nothing_goes_to_pulse_but_the_presses_still_work(host, stub_pulse):
    host.set_pulse({"on": False, "port": stub_pulse.getsockname()[1]})
    host.set_time(0.0)
    bpm = host.clock.bpm
    assert host.apply_control_message("/lumensynth/double_tempo", [])
    assert host.clock.tap.tempo == 2 * bpm
    for press in PRESSES:
        assert host.apply_control_message(press, [])
    assert nothing_came(stub_pulse) and host.status()["pulse_out"]["sent"] == 0


def test_a_buttons_release_is_no_press(host, stub_pulse):
    """A controller's button sends 1 on press and 0 on release: only the press counts, as in
    Pulse's own input."""
    host.set_pulse({"on": True, "port": stub_pulse.getsockname()[1]})
    host.set_time(0.0)
    bpm = host.clock.tap.tempo
    for press in PRESSES:
        for release in ([0], [0.0], [False]):
            assert host.apply_control_message(press, release)
    assert nothing_came(stub_pulse) and host.clock.tap.tempo == bpm


def test_a_tempo_outside_20_to_500_bpm_is_refused_and_pulse_isnt_told(host, stub_pulse):
    host.set_pulse({"on": True, "port": stub_pulse.getsockname()[1]})
    host.set_time(0.0)
    assert host.apply_control_message("/lumensynth/double_tempo", [])          # 240
    assert received(stub_pulse) == [("/double", [1])]
    host.set_time(0.1)
    assert host.apply_control_message("/lumensynth/double_tempo", [])          # 480
    received(stub_pulse)
    host.set_time(0.2)
    assert not host.apply_control_message("/lumensynth/double_tempo", [])      # 960: refused
    assert nothing_came(stub_pulse) and host.clock.tap.tempo == 480.0


def test_saving_the_same_setting_again_keeps_the_count(host, stub_pulse):
    doc = {"on": True, "port": stub_pulse.getsockname()[1]}
    host.set_pulse(doc)
    assert host.apply_control_message("/lumensynth/tap", [])
    received(stub_pulse)
    host.set_pulse(doc)
    host.set_pulse({**doc, "addresses": {"tap": "/t"}})
    assert host.status()["pulse_out"]["sent"] == 1


def test_a_host_that_doesnt_resolve_says_so_and_sends_nothing(host):
    host.set_pulse({"on": True, "host": "no-such-host.invalid"})
    assert host.pulse_out.wait(30)
    assert host.apply_control_message("/lumensynth/tap", [])
    assert host.pulse_out.wait(30)      # the press tried again: let that lookup end here, not in the next test
    status = host.status()["pulse_out"]
    assert status["sent"] == 0 and "no-such-host.invalid" in status["error"]


def test_a_host_name_that_takes_its_time_holds_up_neither_the_start_nor_a_press(ctx, tmp_path, monkeypatch):
    """The maintainer's ask: a Pulse host name that doesn't resolve (a Mac off the network) must
    not hang the app's start. The lookup here waits until the test lets it go."""
    let_go, asked = threading.Event(), []

    def slow(name):
        if name != "pulse-mac.invalid":     # an earlier test's lookup thread, still running
            raise socket.gaierror(11001, "getaddrinfo failed")
        asked.append(name)
        let_go.wait(30)
        raise socket.gaierror(11001, "getaddrinfo failed")
    monkeypatch.setattr(pulse_out, "lookup", slow)
    settings.write_pulse(str(tmp_path), {"on": True, "host": "pulse-mac.invalid", "port": 3336})
    try:
        with Host((8, 6), ctx=ctx, folder=str(tmp_path)) as h:   # starts while the lookup waits
            assert h.status()["pulse_out"]["looking_up"]
            start = time.monotonic()
            assert h.apply_control_message("/lumensynth/tap", [])   # taken, not sent
            assert time.monotonic() - start < 1.0
            assert h.status()["pulse_out"]["sent"] == 0 and asked == ["pulse-mac.invalid"]  # one lookup, not one a press
            let_go.set()
            assert h.pulse_out.wait(5)
            assert "pulse-mac.invalid" in h.status()["pulse_out"]["error"]
    finally:
        let_go.set()


def test_a_failed_lookup_is_logged_once_tried_again_at_a_press_and_then_sends(monkeypatch, stub_pulse, caplog):
    found = []

    def lookup(name):
        if not found:
            raise socket.gaierror(11001, "getaddrinfo failed")
        return "127.0.0.1"
    monkeypatch.setattr(pulse_out, "lookup", lookup)
    out = pulse_out.PulseOut(settings.check_pulse({"on": True, "host": "pulse-mac", "port": stub_pulse.getsockname()[1]}))
    with caplog.at_level(logging.WARNING, logger="lumensynth.pulse"):
        assert out.wait(5)
        for _ in range(3):
            assert not out.press("tap")                         # dropped; each tries again
            assert out.wait(5)
    assert [r.getMessage() for r in caplog.records] == ["can't find Pulse's host pulse-mac: [Errno 11001] getaddrinfo failed"]
    found.append(True)                                          # back on the network
    assert not out.press("tap") and out.wait(5)                 # this press looks it up...
    assert out.press("resync") and received(stub_pulse) == [("/resync", [1])]   # ...the next is sent
    assert out.status()["error"] == ""
    out.close()


def test_an_ip_address_is_used_at_once_with_no_lookup(monkeypatch):
    monkeypatch.setattr(pulse_out, "lookup", lambda name: pytest.fail("looked up an IP address"))
    out = pulse_out.PulseOut(settings.check_pulse({"on": True, "host": "10.1.10.14", "port": 3336}))
    assert out.target == ("10.1.10.14", 3336) and not out.status()["looking_up"]
    out.close()


def test_the_presses_are_listed_as_the_hosts_triggers_for_midi_learn(host):
    listed = {t["address"]: t["trigger"] for t in host.triggers() if t["instance"] is None}
    assert {p: listed[p] for p in PRESSES} == {"/lumensynth/tap": "tap", "/lumensynth/halve_tempo": "tempo ÷2",
                                              "/lumensynth/double_tempo": "tempo ×2", "/lumensynth/resync": "resync"}
