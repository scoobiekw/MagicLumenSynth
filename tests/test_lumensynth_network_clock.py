"""The master clock's network sources through the headless Host (MagicLumenSynth, #57): Hybrid
Labs Pulse's OSC beat and tempo, and Resolume's tempo controller over OSC, injected through the
control path (apply_control_message) as the OSC server passes them.

Time is the Host's own (set_time), so nothing here sleeps. Expected values come from the
products' message shapes (Pulse: /beat once a beat, /measure the bar position, /bpm the tempo;
Resolume: /composition/tempocontroller/tempo, 0-1 over 20-500 BPM, sent when it changes and
answered to the host's status check, `"?"` every 0.5 s, scoobiekw/LiquidTurntable#44) and the
master clock's rules (2 beats of silence, 3 unanswered status checks for Resolume, a 2 s tempo
glide on a handover)."""
import os
import socket
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.osc import build_message  # noqa: E402
from lumensynth.osc import parse_packet  # noqa: E402

FRAME = 1 / 60
TEMPO = "/composition/tempocontroller/tempo"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx) as h:
        yield h


def pulse(host, bpm, start, stop, measure=True, send_bpm=True):
    """Pulse as checked on the wire: /beat (the int index in a 4/4 bar) once a beat, /bpm, and
    /measure (the bar position in beats) every frame. Call each frame."""
    period, sent = 60 / bpm, []

    def every(t):
        if not start <= t < stop:
            return
        due = start + len(sent) * period
        if due <= t:
            if send_bpm:
                assert host.apply_control_message("/bpm", [float(bpm)])
            assert host.apply_control_message("/beat", [len(sent) % 4])
            sent.append(due)
        if measure and sent:
            position = (len(sent) - 1) % 4 + (t - sent[-1]) / period
            assert host.apply_control_message("/measure", [position])
    return every


class Resolume:
    """Resolume at the far end of the host's sender (the fake the Host is given): each tempo
    query sent to its OSC input is answered with its tempo on the host's OSC port (the control
    path) a frame later, until it `quits`. It also pushes its tempo once at `at`, as Resolume
    does when the tempo changes. Call each frame: it delivers answers, then lets the host's
    status check run."""

    def __init__(self, value, at=0.0, quits=float("inf")):
        self.value, self.at, self.quits = value, at, quits
        self.host = None
        self.now = 0.0
        self.queries = []           # (time, address, args, target) of each message sent to it
        self.pending = 0
        self.pushed = False

    def send(self, data, target):
        for address, args in parse_packet(data):
            self.queries.append((self.now, address, args, target))
            if address == TEMPO and args == ["?"] and self.now < self.quits:
                self.pending += 1

    def close(self):
        pass

    def __call__(self, t):
        self.now = t
        if t >= self.at and not self.pushed and t < self.quits:
            assert self.host.apply_control_message(TEMPO, [self.value])
            self.pushed = True
        while self.pending:
            assert self.host.apply_control_message(TEMPO, [self.value])
            self.pending -= 1
        self.host.resolume_poll.tick(t)


@pytest.fixture
def resolume_host(ctx):
    """A Host whose status-check sender is a fake Resolume: resolume_host(value, ...) makes one."""
    made = []

    def make(value, **kw):
        fake = Resolume(value, **kw)
        h = Host((8, 6), ctx=ctx, resolume_sender=fake)
        fake.host = h
        made.append(h)
        return h, fake
    yield make
    for h in made:
        h.release()


def test_a_steady_resolume_tempo_answering_the_status_check_stays_the_leader(resolume_host):
    """Resolume sends its tempo only when it changes, so the host asks for it every 0.5 s and
    each answer keeps it alive: a tempo held for 90 s (well past the old 60 s) keeps leading."""
    host, fake = resolume_host(0.125, at=1.0)                         # 80 BPM
    assert host.apply_control_message("/lumensynth/clock_priority", ["resolume"])
    seen = watch(host, 90.0, fake)
    assert_continuous(seen)
    assert {leader for t, leader, _, _ in seen if t > 1.1} == {"resolume"}
    assert seen[-1][3] == pytest.approx(80)
    times = [t for t, *_ in fake.queries]
    assert len(times) == pytest.approx(90 / 0.5, abs=2)
    assert max(b - a for a, b in zip(times, times[1:])) <= 0.5 + FRAME + 1e-9
    assert {(a, tuple(args), target) for _, a, args, target in fake.queries} == {(TEMPO, ("?",), ("127.0.0.1", 7000))}


def watch(host, until, *senders):
    """Play to `until` a frame at a time; [(t, leader, beat, bpm)] each frame."""
    seen = []
    t = host.time
    while t < until - 1e-9:
        t = min(t + FRAME, until)
        for s in senders:
            s(t)
        host.set_time(t)
        c = host.status()["clock"]
        seen.append((t, c["leader"], c["beat"], c["bpm"]))
    return seen


def at(seen, t):
    return min(seen, key=lambda frame: abs(frame[0] - t))


def assert_continuous(seen):
    """No jump in the beat count: every frame moves it on by about its tempo, never back."""
    for (_, _, b0, bpm0), (_, _, b1, bpm1) in zip(seen, seen[1:]):
        assert 0 <= b1 - b0 <= max(bpm0, bpm1) / 60 * FRAME * 1.5 + 1e-9


def rate(seen, t0, t1):
    """Beats per second between t0 and t1."""
    a, b = at(seen, t0), at(seen, t1)
    return (b[2] - a[2]) / (b[0] - a[0])


@pytest.mark.parametrize("bpm", [100, 140])
def test_pulse_messages_drive_the_tempo_and_beat(host, bpm):
    seen = watch(host, 8.0, pulse(host, bpm, start=1.0, stop=60.0))
    assert_continuous(seen)
    assert at(seen, 1.0)[1] == "pulse"
    assert seen[-1][3] == pytest.approx(bpm)
    assert rate(seen, 4.0, 8.0) == pytest.approx(bpm / 60, rel=0.01)
    assert host.status()["clock"]["leader"] == "pulse"


def test_pulses_measure_sets_the_phase_and_a_late_beat_doesnt_jump_it(host):
    """/measure (sent on time) wraps to the next beat a few frames before its /beat (sent late,
    as a network may deliver it): the beat follows /measure's phase and never steps back or
    counts a beat twice."""
    bpm, late = 120, 3 * FRAME
    period, sent = 60 / bpm, []

    def every(t):
        if t < 1.0:
            return
        true = (t - 1.0) / period                       # Pulse's own beat position
        if sent and (true - len(sent) + 1) * period >= late or not sent:
            assert host.apply_control_message("/bpm", [float(bpm)])
            assert host.apply_control_message("/beat", [len(sent) % 4])
            sent.append(t)
        assert host.apply_control_message("/measure", [true % 4])
    seen = watch(host, 8.0, every)
    assert_continuous(seen)
    assert rate(seen, 4.0, 8.0) == pytest.approx(2.0, rel=0.005)
    # once the tempo has glided in, the beat runs as evenly as /measure: a late /beat moves
    # nothing (followed, it would pull the beat back 0.1 each beat)
    steady = [b for t, leader, b, _ in seen if t > 4.0]
    steps = [b1 - b0 for b0, b1 in zip(steady, steady[1:])]
    assert max(steps) - min(steps) < 1e-6


@pytest.mark.parametrize("value, bpm", [(0.25, 140.0), (0.0, 20.0), (1.0, 500.0), (0.5, 260.0)])
def test_resolume_tempo_messages_drive_the_tempo_and_beat(resolume_host, value, bpm):
    """Resolume's tempo controller sends 0-1 over 20-500 BPM, and no beats: the master counts
    them at its tempo."""
    host, fake = resolume_host(value, at=1.0)
    assert host.apply_control_message("/lumensynth/clock_priority", ["resolume"])
    seen = watch(host, 8.0, fake)
    assert_continuous(seen)
    assert at(seen, 1.0)[1] == "resolume"
    assert seen[-1][3] == pytest.approx(bpm)
    assert rate(seen, 4.0, 8.0) == pytest.approx(bpm / 60, rel=1e-6)


@pytest.mark.parametrize("args", [[1.5], [-0.1], [], ["fast"]])
def test_a_resolume_tempo_outside_0_to_1_changes_nothing(host, args):
    assert not host.apply_control_message(TEMPO, args)
    watch(host, 2.0)
    assert host.status()["clock"]["leader"] == "tap"


def test_pulse_leads_resolume_and_its_silence_fails_over_to_resolume(resolume_host):
    """Both are network sources, Pulse first. Pulse's last beat is at 7.5 s; 2 beats of silence
    at 100 BPM later (1.2 s) Resolume leads, the beat carrying on and the tempo gliding from
    100 to Resolume's 140 over 2 s."""
    host, fake = resolume_host(0.25, at=0.5)
    assert host.apply_control_message("/lumensynth/clock_priority", ["pulse", "resolume"])
    seen = watch(host, 14.0, pulse(host, 100, start=1.0, stop=7.65), fake)
    assert_continuous(seen)
    assert at(seen, 6.0)[1:] == ("pulse", pytest.approx(at(seen, 6.0)[2]), pytest.approx(100))
    back = next(t for t, leader, _, _ in seen if t > 6.0 and leader != "pulse")
    assert at(seen, back)[1] == "resolume"
    assert back == pytest.approx(7.6 + 1.2, abs=2 * FRAME)
    assert at(seen, back + 1.0)[3] == pytest.approx(120, abs=1)     # half way from 100 to 140
    assert seen[-1][3] == pytest.approx(140)
    assert rate(seen, 12.0, 14.0) == pytest.approx(140 / 60, rel=1e-6)


def test_pulses_silence_fails_over_to_tap_tempo(host):
    seen = watch(host, 12.0, pulse(host, 150, start=1.0, stop=5.05))
    assert_continuous(seen)
    assert at(seen, 4.0)[1] == "pulse"
    back = next(t for t, leader, _, _ in seen if t > 4.0 and leader == "tap")
    assert back == pytest.approx(5.0 + 0.8, abs=2 * FRAME)          # last beat 5.0, 2 beats at 150
    assert seen[-1][3] == pytest.approx(120)


def test_resolume_not_answering_the_status_check_fails_over_to_tap_tempo(resolume_host):
    """Resolume quits at 10 s: after 3 unanswered status checks (1.5 s since its last answer,
    not the 60 s a tempo-only sender gets) tap tempo leads, the beat carrying on."""
    host, fake = resolume_host(0.125, at=1.0, quits=10.0)          # 80 BPM
    assert host.apply_control_message("/lumensynth/clock_priority", ["resolume"])
    seen = watch(host, 16.0, fake)
    assert_continuous(seen)
    assert at(seen, 9.9)[1:] == ("resolume", pytest.approx(at(seen, 9.9)[2]), pytest.approx(80))
    back = next(t for t, leader, _, _ in seen if t > 2.0 and leader == "tap")
    assert 10.0 + 1.0 <= back <= 10.0 + 1.5 + 2 * FRAME       # its last answer came 0-0.5 s before it quit
    assert seen[-1][3] == pytest.approx(120)
    assert fake.queries[-1][0] > 15.0                           # still asking, so it is taken back


DEFAULT_PRIORITY = ["link", "pulse", "resolume", "rtpmidi", "usb_midi"]      # network first, tap always last


def test_a_patch_without_clock_settings_gets_the_default_priority_and_resolume_is_asked(resolume_host):
    host, fake = resolume_host(0.125, at=0.5)                       # 80 BPM
    watch(host, 1.0, fake)
    assert fake.queries                                             # a new host, no patch yet
    host.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}],
                     "clock": {"priority": ["tap"]}})
    assert host.patch()["clock"]["priority"] == []
    host.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]})
    assert host.patch()["clock"]["priority"] == DEFAULT_PRIORITY
    seen = watch(host, 10.0, fake)
    assert fake.queries
    assert at(seen, 9.0)[1] == "resolume"                           # steady, and still leading


def test_resolume_is_not_asked_for_its_tempo_unless_it_is_in_the_priority_list(resolume_host):
    host, fake = resolume_host(0.125)
    assert host.apply_control_message("/lumensynth/clock_priority", ["pulse"])
    watch(host, 5.0, fake)
    assert fake.queries == []
    assert host.apply_control_message("/lumensynth/clock_priority", ["pulse", "resolume"])
    watch(host, 6.0, fake)
    assert len(fake.queries) == pytest.approx(2, abs=1)
    assert host.apply_control_message("/lumensynth/clock_priority", ["tap"])
    asked = len(fake.queries)
    watch(host, 10.0, fake)
    assert len(fake.queries) == asked


def test_resolumes_osc_ports_are_set_over_the_control_path(resolume_host):
    host, fake = resolume_host(0.125)
    status = host.status()["resolume"]
    assert (status["address"], status["port"], status["listen_port"]) == ("127.0.0.1", 7000, 3335)
    assert host.apply_control_message("/lumensynth/clock_priority", ["resolume"])
    assert host.apply_control_message("/lumensynth/resolume_address", ["192.168.1.20"])
    assert host.apply_control_message("/lumensynth/resolume_port", [3332])
    assert host.apply_control_message("/lumensynth/resolume_listen_port", [9020])
    for address in ("/lumensynth/resolume_port", "/lumensynth/resolume_listen_port"):
        for bad in ([0], [65536], [7000.5], ["7000"], [True], []):
            assert not host.apply_control_message(address, bad)
    for bad in ([""], [7], []):
        assert not host.apply_control_message("/lumensynth/resolume_address", bad)
    watch(host, 1.0, fake)
    assert {target for *_, target in fake.queries} == {("192.168.1.20", 3332)}
    status = host.status()["resolume"]
    assert (status["port"], status["listen_port"]) == (3332, 9020)


def until(done, seconds=5.0):
    """Wait for another thread (the host's listener) to get somewhere: real sockets take time."""
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def free_udp_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_resolume_answers_the_status_check_on_its_output_port_not_the_asking_socket(ctx):
    """Real UDP on localhost, as measured on Resolume Arena 7.29: a socket plays Resolume's OSC
    input; on the query it answers 0.16227 (97.89 BPM) to its output port, which the host
    listens on, not back to the socket that asked. The answer drives the clock."""
    resolume = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    resolume.bind(("127.0.0.1", 0))
    resolume.settimeout(5.0)
    output = free_udp_port()
    try:
        with Host((8, 6), ctx=ctx) as host:
            assert host.apply_control_message("/lumensynth/resolume_port", [resolume.getsockname()[1]])
            assert host.apply_control_message("/lumensynth/resolume_listen_port", [output])
            assert host.apply_control_message("/lumensynth/clock_priority", ["resolume"])
            host.resolume_poll.start()
            assert host.status()["resolume"]["running"]
            data, asker = resolume.recvfrom(65536)
            assert list(parse_packet(data)) == [(TEMPO, ["?"])]
            assert asker[1] != output
            until(lambda: host.status()["resolume"]["listening"] == output)
            resolume.sendto(build_message(TEMPO, 0.16227), ("127.0.0.1", output))
            until(lambda: host.resolume.tempo is not None)
            host.set_time(1.0)
            clock = host.status()["clock"]
            assert clock["leader"] == "resolume"
            assert clock["sources"][0]["bpm"] == pytest.approx(97.89, abs=0.01)
            host.resolume_poll.stop()
            assert not host.status()["resolume"]["running"]
    finally:
        resolume.close()
