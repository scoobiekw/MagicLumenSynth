"""MIDI clock for the master clock (MagicLumenSynth, #58): the 24-PPQN clock tracker fed bytes
with injected times, rtpMIDI's session protocol fed packets, and the rtpMIDI and USB MIDI
sources leading the Host's master clock.

Nothing here needs MIDI hardware or python-rtmidi: USB MIDI is read through a fake port, and
rtpMIDI's sockets only ever talk to localhost. Times are injected, so nothing sleeps.

Worked example used throughout: 120 BPM is 2 beats a second, a pulse every 1/48 s."""
import os
import socket
import struct
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.midi import MidiClock  # noqa: E402
from lumensynth.midi import RtpMidiServer  # noqa: E402
from lumensynth.midi import RtpMidiSession  # noqa: E402
from lumensynth.midi import UsbMidiInput  # noqa: E402
from lumensynth.midi import rtpmidi_source  # noqa: E402
from lumensynth.midi import usb_midi_source  # noqa: E402

CLOCK, START, CONTINUE, STOP, SONG_POSITION = 0xF8, 0xFA, 0xFB, 0xFC, 0xF2
PULSE_120 = 1 / 48          # seconds between pulses at 120 BPM


def pulses(clock, n, start, gap=PULSE_120, jitter=0.0):
    """Feed n clock bytes from `start`, `gap` apart, with +-jitter s of network jitter; returns
    the time of the last one."""
    t = start
    for k in range(n):
        clock.feed(bytes([CLOCK]), t + (jitter, -jitter, 0.0)[k % 3])
        t += gap
    return t - gap


def test_clock_bytes_at_120_bpm_give_120_bpm_through_network_jitter():
    clock = MidiClock()
    pulses(clock, 24 * 8, 1.0, jitter=0.0004)
    assert clock.bpm == pytest.approx(120, abs=0.05)


def test_there_is_no_tempo_until_a_beats_worth_of_pulses_and_a_second_s_gap_starts_it_again():
    clock = MidiClock()
    pulses(clock, 24, 1.0)
    assert clock.bpm is None
    last = pulses(clock, 1, 1.0 + 24 * PULSE_120)
    assert clock.bpm == pytest.approx(120)
    pulses(clock, 24, last + 1.5)                   # a gap: the tempo is measured afresh
    assert clock.bpm is None


def test_start_plays_the_song_from_its_downbeat_at_the_next_pulse():
    clock = MidiClock()
    pulses(clock, 48, 1.0)
    assert clock.position(1.99) is None             # clock without Start: a tempo, no song playing
    clock.feed(bytes([START]), 1.99)
    assert clock.position(1.995) is None            # waiting for its first pulse
    pulses(clock, 25, 2.0)
    assert clock.position(2.5) == pytest.approx(1.0)        # the 25th pulse: the second beat
    assert clock.position(2.5 + PULSE_120 / 2) == pytest.approx(1.0 + 1 / 48)


def test_stop_holds_the_song_where_it_is_and_continue_plays_on_from_there():
    clock = MidiClock()
    clock.feed(bytes([START]), 1.0)
    last = pulses(clock, 61, 1.0)                   # 2.5 beats played
    clock.feed(bytes([STOP]), last + 0.01)
    pulses(clock, 48, last + PULSE_120)             # the sender's clock runs on while stopped
    assert clock.position(last + 1.0) is None
    assert clock.bpm == pytest.approx(120)
    clock.feed(bytes([CONTINUE]), last + 1.01)
    pulses(clock, 1, last + 1.02)
    assert clock.position(last + 1.02) == pytest.approx(2.5 + 1 / 24)


def test_song_position_moves_the_song_in_sixteenths_and_start_returns_it_to_the_downbeat():
    clock = MidiClock()
    clock.feed(bytes([SONG_POSITION, 0x10]), 1.0)   # 16 + 128 = 144 sixteenths: beat 36,
    clock.feed(bytes([0x01, CONTINUE]), 1.0)        # split across two reads
    pulses(clock, 1, 1.1)
    assert clock.position(1.1) == pytest.approx(36)
    clock.feed(bytes([START]), 1.2)
    pulses(clock, 1, 1.3)
    assert clock.position(1.3) == 0


def test_only_real_clock_bytes_count_among_notes_running_status_and_sysex():
    clock = MidiClock()
    clock.feed(bytes([START]), 1.0)
    stream = bytes([0x90, 0x3C, 0x64, CLOCK, 0x3E, 0x64,       # a note, a pulse, a note by running status
                    0xF0, 0x7E, 0x01, 0xF7,                      # SysEx: skipped to its end
                    0xB0, 0x07, 0x7F, CLOCK])
    clock.feed(stream, 1.0)
    clock.feed(bytes([CLOCK]), 1.0 + PULSE_120)
    assert clock.position(1.0 + PULSE_120) == pytest.approx(2 / 24)     # the third pulse


# ------------------------------------------------------------------ through the Host ---
FRAME = 1 / 60


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx) as h:
        yield h


class FakeMidiIn:
    """python-rtmidi's MidiIn, as far as the USB MIDI input uses it, with a sequencer on its one
    port. Like the real one, it drops clock bytes until told not to ignore timing."""
    PORTS = ["Fake Sequencer 0"]

    def __init__(self):
        self.timing_ignored = True
        self.callback = None
        self.opened = None

    def get_ports(self):
        return list(self.PORTS)

    def open_port(self, port=0, name=None):
        self.opened = port

    def close_port(self):
        self.opened = None

    def ignore_types(self, sysex=True, timing=True, active_sense=True):
        self.timing_ignored = timing

    def set_callback(self, func, data=None):
        self.callback = (func, data)

    def cancel_callback(self):
        self.callback = None

    def send(self, message):
        if self.opened is None or self.callback is None or (self.timing_ignored and message[0] == CLOCK):
            return
        func, data = self.callback
        func((list(message), 0.0), data)


class Sequencer:
    """A sequencer on a fake port: plays MIDI clock at `bpm`, its messages arriving at the
    times it says (the reader's `now`)."""

    def __init__(self, host):
        self.now = 0.0
        self.fake = None
        self.source = usb_midi_source()
        host.clock.add_source(self.source)
        self.input = UsbMidiInput(host, self.source, now=lambda: self.now, midi_in=self._make)
        self.next_pulse = None

    def _make(self):
        self.fake = FakeMidiIn()
        return self.fake

    def send(self, t, *message):
        self.now = t
        self.fake.send(bytes(message))

    def clock(self, bpm, start, stop):
        """Pulses from `start` until `stop`: call every(t) each frame."""
        gap = 60 / bpm / 24
        self.next_pulse = start

        def every(t):
            while self.next_pulse <= t and self.next_pulse < stop:
                self.send(self.next_pulse, CLOCK)
                self.next_pulse += gap
        return every


def play(host, until, *every):
    """Play the host's clock in frames to `until`; [(t, leader, beat, bpm)] each frame."""
    seen, t = [], host.time
    while t < until - 1e-9:
        t = min(t + FRAME, until)
        for e in every:
            e(t)
        host.set_time(t)
        c = host.status()["clock"]
        seen.append((t, c["leader"], c["beat"], c["bpm"]))
    return seen


def assert_continuous(seen):
    for (_, _, b0, bpm0), (_, _, b1, bpm1) in zip(seen, seen[1:]):
        assert 0 <= b1 - b0 <= max(bpm0, bpm1) / 60 * FRAME * 1.5 + 1e-9


def test_clock_from_a_usb_midi_port_at_120_bpm_leads_with_a_beat_advancing_2_a_second(host):
    seq = Sequencer(host)
    assert seq.input.open("Fake Sequencer 0")
    assert seq.fake.timing_ignored is False
    seq.send(0.5, START)
    clock = seq.clock(120, start=0.5, stop=60)
    play(host, 4.0, clock)
    status = host.status()["clock"]
    assert status["leader"] == "usb_midi"
    assert status["bpm"] == pytest.approx(120)
    seen = play(host, 6.0, clock)
    assert seen[-1][2] - status["beat"] == pytest.approx(4.0, abs=1e-6)
    assert_continuous(seen)


def test_while_the_song_is_stopped_the_clock_keeps_its_tempo_and_continue_plays_on_without_a_jump(host):
    seq = Sequencer(host)
    seq.input.open("Fake Sequencer 0")
    seq.send(0.5, START)
    clock = seq.clock(120, start=0.5, stop=60)
    play(host, 4.0, clock)
    seq.send(4.0, STOP)
    seen = play(host, 6.0, clock)
    seq.send(6.0, CONTINUE)
    seen += play(host, 8.0, clock)
    assert {leader for _, leader, _, _ in seen} == {"usb_midi"}
    assert all(bpm == pytest.approx(120) for _, _, _, bpm in seen)
    assert seen[-1][2] - seen[0][2] == pytest.approx(2 * (8.0 - seen[0][0]), abs=0.05)
    assert_continuous(seen)


def test_when_the_clock_stops_coming_the_master_fails_over_after_2_beats(host):
    seq = Sequencer(host)
    seq.input.open("Fake Sequencer 0")
    seq.send(0.5, START)
    seen = play(host, 8.0, seq.clock(120, start=0.5, stop=4.0))
    assert_continuous(seen)
    back = next(t for t, leader, _, _ in seen if t > 1 and leader == "tap")
    assert back == pytest.approx(4.0 + 1.0, abs=2 * FRAME)       # 2 beats at 120 BPM after the last pulse


def test_without_python_rtmidi_there_are_no_usb_ports_and_the_host_runs_on(host, monkeypatch):
    monkeypatch.setitem(sys.modules, "rtmidi", None)       # as if it weren't installed
    source = usb_midi_source()
    host.clock.add_source(source)
    usb = UsbMidiInput(host, source, now=lambda: host.time)
    assert usb.ports() == []
    assert not usb.open("Fake Sequencer 0")
    assert "python-rtmidi" in usb.status()["error"]
    play(host, 1.0)
    assert host.status()["clock"]["leader"] == "tap"


def test_rtpmidi_ranks_as_network_and_usb_midi_as_local_in_the_default_priority_order(host):
    host.clock.add_source(usb_midi_source())
    host.clock.add_source(rtpmidi_source())
    sources = host.status()["clock"]["sources"]
    assert [(s["id"], s["reach"]) for s in sources] == [         # the spec's order: network, local, tap
        ("link", "network"), ("pulse", "network"), ("resolume", "network"), ("rtpmidi", "network"), ("usb_midi", "local"), ("tap", "tap")]


# ------------------------------------------------------------------ rtpMIDI ---
# Apple's session protocol (as LiquidTurntable reads it on the wire): 0xFFFF, a two-letter command,
# then for IN/OK/NO/BY the protocol version 2, the initiator's token, the sender's SSRC and (IN,
# OK) a name ending in 0; CK is the SSRC, a count, 3 reserved bytes and three 64-bit times in
# 100 us. MIDI comes in RTP packets (RFC 6295): a 12-byte header, then the MIDI command section.
CONTROL, DATA = 0, 1
PEER_SSRC = 0x11223344


def exchange(cmd, token=0xCAFEBABE, ssrc=PEER_SSRC, name=None):
    tail = b"" if name is None else name.encode() + b"\0"
    return b"\xff\xff" + cmd.encode() + struct.pack(">III", 2, token, ssrc) + tail


def ck(count, *times):
    times = (list(times) + [0, 0, 0])[:3]
    return b"\xff\xffCK" + struct.pack(">IB3x", PEER_SSRC, count) + struct.pack(">QQQ", *times)


def rtp(commands, z=False, seq=1):
    """An RTP-MIDI packet carrying `commands` (the command list's bytes, deltas included)."""
    header = struct.pack(">BBHII", 0x80, 0x61, seq, 0, PEER_SSRC)
    n = len(commands)
    flags = 0x20 if z else 0
    section = bytes([0x80 | flags | n >> 8, n & 0xFF]) if n > 15 else bytes([flags | n])
    return header + section + bytes(commands)


def invited(source, name="Studio Mac"):
    session = RtpMidiSession(source, name="Magic LumenSynth", ssrc=0xAABBCCDD)
    for port in (CONTROL, DATA):
        session.receive(port, exchange("IN", name=name), 0.0)
    return session


def test_an_invitation_on_each_port_is_accepted_and_names_the_session():
    session = RtpMidiSession(rtpmidi_source(), name="Magic LumenSynth", ssrc=0xAABBCCDD)
    for port in (CONTROL, DATA):
        reply = session.receive(port, exchange("IN", token=0x01020304, name="Studio Mac"), 0.0)
        assert reply == exchange("OK", token=0x01020304, ssrc=0xAABBCCDD, name="Magic LumenSynth")
    assert session.peer == "Studio Mac"


def test_clock_sync_is_answered_with_the_initiators_time_kept_and_ours_added():
    session = invited(rtpmidi_source())
    reply = session.receive(DATA, ck(0, 0x0102030405060708), 2.5)
    assert reply == b"\xff\xffCK" + struct.pack(">IB3xQQQ", 0xAABBCCDD, 1, 0x0102030405060708, 25000, 0)
    assert session.receive(DATA, ck(2, 1, 2, 3), 2.6) is None       # the third of three: nothing to say


def test_malformed_and_foreign_packets_are_ignored():
    source = rtpmidi_source()
    session = invited(source)
    for packet in (b"", b"\xff", b"\x80\x61", b"\xff\xffCK\x00", b"\x40" + rtp([CLOCK])[1:],
                   rtp([CLOCK])[:-1], rtp([0x3C, 0x64])):
        assert session.receive(DATA, packet, 1.0) is None
    session.receive(CONTROL, rtp([START, 0x00, CLOCK]), 1.0)        # MIDI belongs on the data port
    assert source.tracker.last_pulse is None


def rtp_clock(session, bpm, start, stop):
    """An rtpMIDI sender at `bpm`: Start, then a packet per pulse (every other one with a delta
    time first), each arriving when its pulse is due."""
    gap, due, sent = 60 / bpm / 24, [start], [0]
    session.receive(DATA, rtp([START]), start)

    def every(t):
        while due[0] <= t and due[0] < stop:
            session.receive(DATA, rtp([0x00, CLOCK], z=True) if sent[0] % 2 else rtp([CLOCK]), due[0])
            due[0] += gap
            sent[0] += 1
    return every


def test_midi_clock_over_an_rtpmidi_session_leads_the_host_as_a_network_source(host):
    source = rtpmidi_source()
    host.clock.add_source(source)
    host.clock.add_source(usb_midi_source())
    session = invited(source)
    clock = rtp_clock(session, 120, start=0.5, stop=60)
    play(host, 4.0, clock)
    status = host.status()["clock"]
    assert (status["leader"], status["bpm"]) == ("rtpmidi", pytest.approx(120))
    seen = play(host, 6.0, clock)
    assert seen[-1][2] - status["beat"] == pytest.approx(4.0, abs=1e-6)
    assert_continuous(seen)


def test_the_rtp_command_list_reads_deltas_running_status_sysex_and_long_lists():
    source = rtpmidi_source()
    session = invited(source)
    session.receive(DATA, rtp([0x00, START], z=True), 1.0)               # Z: a delta time first
    session.receive(DATA, rtp([0x90, 0x3C, 0x64, 0x81, 0x00, 0x3E, 0x64,   # a note, a long delta, running status
                               0x00, 0xF0, 0x7E, 0x01, 0xF7,               # SysEx: skipped
                               0x00, CLOCK]), 1.0)
    session.receive(DATA, rtp([CLOCK] + [0x00, CLOCK] * 9), 1.0)         # 10 pulses: a 12-bit length
    assert source.tracker.position(1.0) == pytest.approx(10 / 24)


def test_bye_ends_the_session_and_the_master_fails_over_at_once(host):
    source = rtpmidi_source()
    host.clock.add_source(source)
    session = invited(source)
    play(host, 4.0, rtp_clock(session, 120, start=0.5, stop=60))
    assert host.status()["clock"]["leader"] == "rtpmidi"
    session.receive(CONTROL, exchange("BY"), 4.0)
    assert session.peer is None
    play(host, 4.0 + FRAME)
    assert host.status()["clock"]["leader"] == "tap"


def is_free(port):
    """Whether UDP `port` can be had on every interface, as RtpMidiServer takes it, and on 127.0.0.1, where the
    tests send to it: Windows gives a program either one while another program has the other."""
    for address in ("0.0.0.0", "127.0.0.1"):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                s.bind((address, port))
            except OSError:
                return False
    return True


def free_port_pair():
    """A UDP port whose next port is free too (rtpMIDI's control and data ports)."""
    for _ in range(50):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port < 65535 and is_free(port) and is_free(port + 1):
            return port
    pytest.skip("no two free UDP ports in a row")


def start_on_free_ports(server):
    """Start an RtpMidiServer on a free pair of ports; returns the first. Free ports are handed out in a row, so a
    test running beside this one can be given the second before the server has it: then another pair is tried (#944)."""
    for _ in range(10):
        port = free_port_pair()
        if server.start(port):
            return port
    raise AssertionError(server.error)


@pytest.fixture
def peer():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(2.0)
    yield s
    s.close()


def test_a_computer_on_the_network_opens_a_session_and_its_clock_reaches_the_host(host, peer):
    source = rtpmidi_source()
    host.clock.add_source(source)
    server = RtpMidiServer(host, source, now=lambda: 3.0, name="Magic LumenSynth")
    port = start_on_free_ports(server)
    try:
        for p in (port, port + 1):
            peer.sendto(exchange("IN", token=7, name="Studio Mac"), ("127.0.0.1", p))
            assert peer.recvfrom(256)[0][:16] == exchange("OK", token=7, ssrc=server.session.ssrc)[:16]
        assert server.status()["session"] == "Studio Mac"
        peer.sendto(rtp([START, 0x00, CLOCK]), ("127.0.0.1", port + 1))
        peer.sendto(ck(0, 99), ("127.0.0.1", port + 1))         # answered after the MIDI before it is read
        assert struct.unpack(">QQ", peer.recvfrom(256)[0][12:28]) == (99, 30000)
        assert source.tracker.last_pulse == 3.0
    finally:
        server.stop()
    assert not server.status()["running"]


def test_a_taken_port_is_reported_and_the_host_runs_on(host):
    port = free_port_pair()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as taken:
        taken.bind(("0.0.0.0", port + 1))
        server = RtpMidiServer(host, rtpmidi_source(), now=lambda: host.time)
        assert not server.start(port)
    assert str(port + 1) in server.status()["error"]
    assert not server.status()["running"]
