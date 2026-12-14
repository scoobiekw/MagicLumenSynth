"""MIDI feedback through the headless Host (MagicLumenSynth, #73): the host sends MIDI back to
the controls mapped to it (midimap.py), over the port they came from, so a controller's LEDs
and rings follow the host. A button mapped to a Router's input lights (note velocity 127, else
0) while that input is on its bus; a knob's CC follows its parameter, whoever changed it; and a
control isn't sent back the value it just sent.

The controller sits on a fake USB MIDI port pair (test_lumensynth_midi's FakeMidiIn, and
FakeMidiOut here recording what the host sends) or on a real rtpMIDI session over loopback UDP;
nothing needs hardware or python-rtmidi. Time is the Host's own: at the default 120 BPM beat b
falls at b / 2 seconds.

Note n on channel 1 is 90 nn vv; CC 7 on channel 1 is B0 07 vv."""
import os
import socket
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from test_lumensynth_midi import DATA  # noqa: E402
from test_lumensynth_midi import FakeMidiIn  # noqa: E402
from test_lumensynth_midi import exchange  # noqa: E402
from test_lumensynth_midi import free_port_pair  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.midi import RtpMidiServer  # noqa: E402
from lumensynth.midi import UsbMidiInput  # noqa: E402
from lumensynth.midi import parse_rtp  # noqa: E402
from lumensynth.midi import rtpmidi_source  # noqa: E402
from lumensynth.midi import usb_midi_source  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
CC, NOTE_ON = 0xB0, 0x90
PROGRAM_NOTES = {1: 36, 2: 37, 3: 38}      # the pads that cut input n to Program
PREVIEW_NOTES = {1: 44, 2: 45, 3: 46}      # and that put it on Preview


def rig():
    """router1 with flat1..flat3 on inputs 1..3, and dial1 (level 0..10, linear)."""
    flats = [{"id": f"flat{n}", "module": "flat", "params": {"level": n / 8}} for n in (1, 2, 3)]
    return {"format": 1,
            "instances": [{"id": "router1", "module": "router"}, {"id": "dial1", "module": "dial"}, *flats],
            "wires": [{"from": [f"flat{n}", "picture"], "to": ["router1", f"input{n}"]} for n in (1, 2, 3)]}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as h:
        h.load_patch(rig())
        yield h


class FakeMidiOut:
    """python-rtmidi's MidiOut, as far as the USB MIDI input uses it: records what is sent."""
    PORTS = ["Fake Sequencer 1"]       # Windows numbers a device's output after its input

    def __init__(self):
        self.opened = None
        self.sent = []

    def get_ports(self):
        return list(self.PORTS)

    def open_port(self, port=0, name=None):
        self.opened = port

    def close_port(self):
        self.opened = None

    def send_message(self, message):
        assert self.opened is not None
        self.sent.append(tuple(message))


class Controller:
    """A MIDI controller on a fake USB MIDI port pair the host reads and answers on."""

    def __init__(self, host):
        self.host = host
        self.fake_in = self.fake_out = None
        source = usb_midi_source()
        host.clock.add_source(source)
        self.input = UsbMidiInput(host, source, now=lambda: host.time, midi_in=self._make_in,
                                  midi_out=self._make_out)
        assert self.input.open(FakeMidiIn.PORTS[0])

    def _make_in(self):
        self.fake_in = FakeMidiIn()
        return self.fake_in

    def _make_out(self):
        self.fake_out = FakeMidiOut()
        return self.fake_out

    def send(self, *message):
        self.fake_in.send(bytes(message))

    def sent(self):
        """What the host has sent since last asked (once its feedback queue has gone out)."""
        self.host.midi_map.flush()
        out, self.fake_out.sent = self.fake_out.sent, []
        return out


def lit(messages):
    """{note: velocity} from the note ons sent (the last for each note)."""
    return {d1: d2 for status, d1, d2 in messages if status == NOTE_ON}


def map_router_buttons(host, pads):
    for n, note in PROGRAM_NOTES.items():
        host.midi_map.learn("/lumensynth/router1/program", value=n)
        pads.send(NOTE_ON, note, 100)
    for n, note in PREVIEW_NOTES.items():
        host.midi_map.learn("/lumensynth/router1/preview", value=n)
        pads.send(NOTE_ON, note, 100)


def frame(host, beat):
    host.set_time(beat / 2)
    host.run_frame()


def test_a_take_changes_which_router_input_buttons_are_lit(host):
    pads = Controller(host)
    map_router_buttons(host, pads)
    host.apply_control_message("/lumensynth/router1/quantize", ["immediate"])
    pads.sent()
    host.apply_control_message("/lumensynth/router1/take", [])
    frame(host, 0.5)
    assert lit(pads.sent()) == {36: 0, 37: 127, 44: 127, 45: 0}   # Program 1 -> 2, Preview 2 -> 1


def test_pressing_a_mapped_router_button_cuts_that_input_and_its_light_follows_the_cut(host):
    pads = Controller(host)
    map_router_buttons(host, pads)
    frame(host, 1.25)
    pads.sent()
    pads.send(NOTE_ON, 38, 100)                         # cut input 3 to Program, on the next beat
    frame(host, 1.5)
    assert lit(pads.sent()) == {}
    frame(host, 2.05)
    assert lit(pads.sent()) == {36: 0, 38: 127}


def test_every_mapped_button_shows_its_state_when_the_port_opens(host):
    pads = Controller(host)
    map_router_buttons(host, pads)
    pads.input.close()
    pads.sent()
    assert pads.input.open(FakeMidiIn.PORTS[0])
    assert lit(pads.sent()) == {36: 127, 37: 0, 38: 0, 44: 0, 45: 127, 46: 0}


def test_router_buttons_are_kept_in_the_settings_folder_and_refuse_a_value_the_parameter_lacks(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as h:
        h.load_patch(rig())
        map_router_buttons(h, Controller(h))
        with pytest.raises(ValueError):
            h.midi_map.learn("/lumensynth/router1/quantize", value="on_the_hour")
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as h:
        h.load_patch(rig())
        pads = Controller(h)
        assert lit(pads.sent()) == {36: 127, 37: 0, 38: 0, 44: 0, 45: 127, 46: 0}
        pads.send(NOTE_ON, 46, 100)                     # Preview: at once
        assert lit(pads.sent()) == {45: 0, 46: 127}


def test_changing_a_mapped_parameter_from_osc_sends_its_cc_back_on_the_mapped_port(host):
    knob = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level")      # 0 .. 10, linear
    knob.send(CC, 7, 30)
    knob.sent()
    host.apply_control_message("/lumensynth/dial1/level", [5.0])
    assert knob.sent() == [(CC, 7, 64)]                 # 0.5 of the way: 63.5 rounds up
    host.apply_control_message("/lumensynth/dial1/level", [5.0])
    assert knob.sent() == []                            # unchanged: nothing sent


def test_a_control_is_not_sent_back_the_value_it_just_sent(host):
    knob = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level")
    knob.send(CC, 7, 30)
    knob.sent()
    knob.send(CC, 7, 100)
    knob.send(CC, 7, 101)
    assert knob.sent() == []
    host.apply_control_message("/lumensynth/dial1/gain", [2.0])     # another change: still nothing for it
    assert knob.sent() == []


def test_an_rtpmidi_session_gets_its_feedback_over_the_session(host):
    source = rtpmidi_source()
    host.clock.add_source(source)
    server = RtpMidiServer(host, source, now=lambda: host.time)
    port = free_port_pair()
    assert server.start(port)
    peer = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    peer.bind(("127.0.0.1", 0))
    peer.settimeout(2.0)
    try:
        for p in (port, port + 1):
            peer.sendto(exchange("IN", token=7, name="Studio Mac"), ("127.0.0.1", p))
            peer.recvfrom(256)
        with host.lock:
            host.midi_map.learn("/lumensynth/dial1/level")
            source.message(CC | 2, 20, 1)               # CC 20 on channel 3, as the session would read it
        host.apply_control_message("/lumensynth/dial1/level", [10.0])
        packet, sender = peer.recvfrom(256)
        assert sender == ("127.0.0.1", port + DATA)
        assert parse_rtp(packet) == [(CC | 2, 20, 127)]
    finally:
        server.stop()
        peer.close()


def test_a_look_mapping_and_a_value_mapping_coexist_and_both_persist(ctx, host, tmp_path):
    host.save_look("router1", 1, "Fringes")
    look = "/lumensynth/router1/look"
    host.midi_map.learn("/lumensynth/router1/program", value=2)
    host.midi_map.message("usb_midi", NOTE_ON, 37, 100)
    host.midi_map.learn(look, [2, "Fringes"])
    host.midi_map.message("usb_midi", NOTE_ON, 50, 100)
    host.midi_map.learn("/lumensynth/router1/program", value=3)         # another value of the same target
    host.midi_map.message("usb_midi", NOTE_ON, 38, 100)
    expected = [
        {"target": "/lumensynth/router1/program", "value": 2, "port": "usb_midi", "message": "note",
         "channel": 1, "number": 37},
        {"target": look, "args": [2, "Fringes"], "port": "usb_midi", "message": "note", "channel": 1,
         "number": 50},
        {"target": "/lumensynth/router1/program", "value": 3, "port": "usb_midi", "message": "note",
         "channel": 1, "number": 38}]
    assert host.midi_map.mappings() == expected
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as again:
        assert again.midi_map.mappings() == expected                    # all three came back
        assert again.midi_map.clear(look, [2, "Fringes"])               # clearing one leaves the others
        assert [m["number"] for m in again.midi_map.mappings()] == [37, 38]
        assert again.midi_map.clear("/lumensynth/router1/program", value=2)
        assert [m["number"] for m in again.midi_map.mappings()] == [38]


def test_a_toggles_button_lights_while_it_is_on_and_a_depth_knob_follows_its_modulator(host):
    c = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/on")
    c.send(NOTE_ON, 40, 100)
    host.midi_map.learn("/lumensynth/dial1/level/mod/depth")
    c.send(CC, 10, 64)
    c.sent()
    host.apply_control_message("/lumensynth/dial1/on", [1])
    assert c.sent() == [(NOTE_ON, 40, 127)]
    host.apply_control_message("/lumensynth/dial1/level/mod/depth", [1.0])
    assert c.sent() == [(CC, 10, 127)]                  # depth -1 .. +1: +1 is the top
    host.apply_control_message("/lumensynth/dial1/level/mod/depth", [-1.0])
    assert c.sent() == [(CC, 10, 0)]


def test_feedback_is_sent_off_the_thread_that_changed_the_value(host):
    """A change under the host's lock (the frame thread's) only queues the feedback: a slow
    device never holds the host up, and the newest value for a control is what goes out."""
    knob = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level")
    knob.send(CC, 7, 30)
    knob.sent()
    gate, senders = threading.Event(), []
    real = knob.fake_out.send_message

    def slow(message):
        senders.append(threading.current_thread())
        gate.wait(5)
        real(message)
    knob.fake_out.send_message = slow
    for v in (2.0, 4.0, 6.0, 10.0):
        host.apply_control_message("/lumensynth/dial1/level", [v])     # returns though the port is stuck
    gate.set()
    host.midi_map.flush()
    assert threading.current_thread() not in senders
    sent = knob.sent()
    assert sent[-1] == (CC, 7, 127) and len(sent) < 4                  # stale values were dropped
