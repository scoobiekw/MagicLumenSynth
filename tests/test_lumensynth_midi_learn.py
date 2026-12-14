"""MIDI learn through the headless Host (MagicLumenSynth, #72): a controller's CCs set parameters
and its notes and buttons fire Triggers, mapped by moving the control once, and the mappings kept
in the host's settings folder by instance name, so they work with any patch built on the rig.

MIDI arrives through a fake USB MIDI port (test_lumensynth_midi's FakeMidiIn) or as rtpMIDI
packets, exactly as the clock tests feed them; nothing needs hardware or python-rtmidi.

CC 7 on channel 1 is B0 07 vv; note 36 on channel 10 is 99 24 vv (note on), 89 24 00 (note off)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from test_lumensynth_midi import CLOCK  # noqa: E402
from test_lumensynth_midi import START  # noqa: E402
from test_lumensynth_midi import FakeMidiIn  # noqa: E402
from test_lumensynth_midi import rtp  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.midi import RtpMidiServer  # noqa: E402
from lumensynth.midi import UsbMidiInput  # noqa: E402
from lumensynth.midi import rtpmidi_source  # noqa: E402
from lumensynth.midi import usb_midi_source  # noqa: E402
from lumensynth.midimap import LEARN_TIMEOUT  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
RIG = {"format": 1, "instances": [{"id": "dial1", "module": "dial"}, {"id": "pads1", "module": "pads"}]}
CC, NOTE_ON, NOTE_OFF = 0xB0, 0x90, 0x80


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, folder, patch=RIG):
    host = Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(folder))
    host.load_patch(patch)
    return host


@pytest.fixture
def host(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        yield h


class Controller:
    """A MIDI controller on a fake USB MIDI port the host reads."""

    def __init__(self, host):
        self.now, self.fake = 0.0, None
        self.source = usb_midi_source()
        host.clock.add_source(self.source)
        self.input = UsbMidiInput(host, self.source, now=lambda: self.now, midi_in=self._make)
        self.input.open(FakeMidiIn.PORTS[0])

    def _make(self):
        self.fake = FakeMidiIn()
        return self.fake

    def send(self, *message, t=None):
        if t is not None:
            self.now = t
        self.fake.send(bytes(message))


def value(host, iid, pid):
    """A parameter's value as set (where it glides to)."""
    return next(i for i in host.patch()["instances"] if i["id"] == iid)["params"][pid]


def fired(host, beat):
    """Run a frame at `beat` (120 BPM): how many times pads1's go and now have fired."""
    host.set_time(beat / 2)
    host.run_frame()
    go, now, _, _ = host.read_output("pads1")[0, 0].tolist()
    return {"go": go, "now": now}


def test_learn_binds_the_next_cc_that_moves_and_later_values_set_the_parameters_norm(host):
    knob = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level")
    knob.send(CC, 7, 30)                                # the move that binds it
    assert host.midi_map.mappings() == [{"target": "/lumensynth/dial1/level", "port": "usb_midi",
                                         "message": "cc", "channel": 1, "number": 7}]
    knob.send(CC, 7, 127)
    assert value(host, "dial1", "level") == pytest.approx(10)
    knob.send(CC, 7, 0)
    assert value(host, "dial1", "level") == pytest.approx(0)
    host.apply_control_message("/lumensynth/dial1/gain", [1])
    knob.send(CC, 8, 127)                               # an unmapped CC changes nothing
    knob.send(CC | 1, 7, 127)                           # nor does CC 7 on channel 2
    assert value(host, "dial1", "level") == pytest.approx(0)


def test_a_mapped_cc_follows_the_parameters_curve_and_glides(host):
    knob = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/gain")       # 0.01 .. 100, log: the middle is 1
    knob.send(CC, 20, 1)
    knob.send(CC, 20, 127)
    assert value(host, "dial1", "gain") == pytest.approx(100)
    host.midi_map.learn("/lumensynth/dial1/level")      # glide 0.5 s
    knob.send(CC, 21, 1)
    host.set_time(1.0)
    host.run_frame()
    knob.send(CC, 21, 127, t=1.0)
    host.set_time(1.25)
    halfway = host.graph.values(host.graph.instances["dial1"])["level"]
    assert 0 < halfway < 10


def test_a_learned_note_fires_its_trigger_and_note_off_does_not(host):
    pads = Controller(host)
    host.midi_map.learn("/lumensynth/pads1/now")
    pads.send(NOTE_ON | 9, 36, 100)                     # binds it
    assert fired(host, 0.1)["now"] == 0
    pads.send(NOTE_ON | 9, 36, 100)
    assert fired(host, 0.2)["now"] == 1
    pads.send(NOTE_OFF | 9, 36, 0)
    pads.send(NOTE_ON | 9, 36, 0)                       # note on at velocity 0 is a note off
    assert fired(host, 0.3)["now"] == 1
    assert host.midi_map.mappings()[0]["message"] == "note"


def test_a_button_sending_cc_fires_a_trigger_on_press_not_release(host):
    pad = Controller(host)
    host.midi_map.learn("/lumensynth/pads1/now")
    pad.send(CC, 64, 127)                               # binds it
    pad.send(CC, 64, 0)
    pad.send(CC, 64, 127)
    pad.send(CC, 64, 0)
    assert fired(host, 0.1)["now"] == 1


def test_a_learned_trigger_keeps_its_quantize(host):
    pads = Controller(host)
    host.midi_map.learn("/lumensynth/pads1/go")         # go waits for the next beat
    pads.send(NOTE_ON, 40, 127)
    fired(host, 0.2)
    pads.send(NOTE_ON, 40, 127)
    assert fired(host, 0.6)["go"] == 0
    assert fired(host, 1.0)["go"] == 1


def test_a_note_can_tap_the_tempo(host):
    pad = Controller(host)
    host.midi_map.learn("/lumensynth/tap")
    pad.send(NOTE_ON, 50, 127)
    for t in (10.0, 10.5, 11.0, 11.5):                  # 120 BPM is the default: tap at 100
        host.set_time(t * 1.2)
        pad.send(NOTE_ON, 50, 127, t=t * 1.2)
    assert host.status()["clock"]["bpm"] == pytest.approx(100)


def test_learning_a_parameter_waits_for_a_cc_and_a_note_doesnt_bind_it(host):
    keys = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level")
    keys.send(NOTE_ON, 60, 100)
    assert host.midi_map.mappings() == []
    assert host.midi_map.learning.target == "/lumensynth/dial1/level"
    keys.send(CC, 1, 5)
    assert host.midi_map.learning is None
    assert [m["number"] for m in host.midi_map.mappings()] == [1]


def test_learning_left_armed_gives_up_after_the_timeout_and_the_next_control_binds_nothing(host):
    # #408: a learn left armed would take the next control touched, possibly mid-show
    knob, now = Controller(host), [100.0]
    host.midi_map.clock = lambda: now[0]
    host.midi_map.learn("/lumensynth/dial1/level")
    now[0] += LEARN_TIMEOUT - 0.5
    assert host.midi_map.learning.target == "/lumensynth/dial1/level"
    assert host.midi_map.learning_left() == pytest.approx(0.5)
    now[0] += 0.5
    assert host.midi_map.learning is None and host.midi_map.learning_left() is None
    knob.send(CC, 7, 30)
    assert host.midi_map.mappings() == []
    assert value(host, "dial1", "level") != pytest.approx(30 / 127 * 10)   # nor sets anything


def test_learning_cancelled_binds_nothing(host):
    knob = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level")
    host.midi_map.cancel()                              # the page's Esc, through /api/midi/learn
    assert host.midi_map.learning is None
    knob.send(CC, 7, 30)
    assert host.midi_map.mappings() == []


def test_a_control_drives_one_target_and_a_target_has_one_control(host):
    c = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level")
    c.send(CC, 7, 1)
    host.midi_map.learn("/lumensynth/dial1/gain")
    c.send(CC, 7, 1)                                    # CC 7 moves to gain
    host.midi_map.learn("/lumensynth/dial1/gain")
    c.send(CC, 9, 1)                                    # and gain moves to CC 9
    assert [(m["target"], m["number"]) for m in host.midi_map.mappings()] == [("/lumensynth/dial1/gain", 9)]


def test_learn_refuses_what_the_patch_has_no_control_for_and_a_mapping_clears(host):
    for address in ("/lumensynth/dial1/nothing", "/lumensynth/nobody/level", "/lumensynth/dial1/mode/norm",
                    "/lumensynth/dial1/level/mod/shape", "/lumensynth/dial1/level/depth"):
        with pytest.raises(ValueError):
            host.midi_map.learn(address)                # not a parameter, nor a modulator's depth or rate
    c = Controller(host)
    host.midi_map.learn("/LumenSynth/Dial1/Level")      # addresses ignore case
    c.send(CC, 7, 1)
    assert host.midi_map.clear("/lumensynth/dial1/level")
    assert host.midi_map.mappings() == []
    assert not host.midi_map.clear("/lumensynth/dial1/level")
    c.send(CC, 7, 127)
    assert value(host, "dial1", "level") == 2           # its default: unmapped
    host.midi_map.learn("/lumensynth/dial1/level")
    host.midi_map.cancel()
    c.send(CC, 7, 1)
    assert host.midi_map.mappings() == []


def test_mappings_persist_across_restarts_and_apply_to_any_patch_with_the_same_instance_names(ctx, tmp_path):
    with make_host(ctx, tmp_path) as first:
        c = Controller(first)
        first.midi_map.learn("/lumensynth/dial1/level")
        c.send(CC, 7, 1)
        first.midi_map.learn("/lumensynth/pads1/now")
        c.send(NOTE_ON, 36, 1)
    other = {"format": 1, "instances": [{"id": "pads1", "module": "pads"},
                                        {"id": "dial1", "module": "dial", "params": {"gain": 3}}]}
    with make_host(ctx, tmp_path, other) as second:
        assert len(second.midi_map.mappings()) == 2
        c = Controller(second)
        c.send(CC, 7, 127)
        assert value(second, "dial1", "level") == pytest.approx(10)
        c.send(NOTE_ON, 36, 1)
        assert fired(second, 0.1)["now"] == 1


def test_a_mapping_whose_instance_the_patch_lacks_is_kept_and_does_nothing(ctx, tmp_path):
    with make_host(ctx, tmp_path) as first:
        c = Controller(first)
        first.midi_map.learn("/lumensynth/dial1/level")
        c.send(CC, 7, 1)
    with make_host(ctx, tmp_path, {"format": 1, "instances": [{"id": "pads1", "module": "pads"}]}) as second:
        c = Controller(second)
        c.send(CC, 7, 127)                              # no dial1: nothing happens
        assert [m["target"] for m in second.midi_map.mappings()] == ["/lumensynth/dial1/level"]


def test_a_damaged_mappings_file_is_reported_and_the_host_runs_on_without_mappings(ctx, tmp_path):
    (tmp_path / "midi_mappings.json").write_text("{not json", encoding="utf-8")
    with make_host(ctx, tmp_path) as host:
        assert host.midi_map.mappings() == []
        assert host.midi_map.error


def test_without_a_settings_folder_mappings_work_until_the_host_closes(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(RIG)
        c = Controller(host)
        host.midi_map.learn("/lumensynth/dial1/level")
        c.send(CC, 7, 1)
        c.send(CC, 7, 127)
        assert value(host, "dial1", "level") == pytest.approx(10)


def test_midi_clock_still_leads_on_the_port_that_carries_the_controls(host):
    c = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level")
    c.send(CC, 7, 1, t=0.0)
    c.send(START, t=0.0)
    t = 0.0
    for k in range(24 * 8):                             # 4 s of 120 BPM clock, CCs between pulses
        t = k / 48
        c.send(CLOCK, t=t)
        if k % 12 == 0:
            c.send(CC, 7, 127 if k % 24 else 0, t=t)
        host.set_time(t)
    clock = host.status()["clock"]
    assert clock["leader"] == "usb_midi"
    assert clock["bpm"] == pytest.approx(120)
    assert value(host, "dial1", "level") == pytest.approx(10)


def test_cc_and_notes_over_rtpmidi_are_mapped_as_its_own_port(host):
    source = rtpmidi_source()
    host.clock.add_source(source)
    server = RtpMidiServer(host, source, now=lambda: host.time)
    session = server.session
    host.midi_map.learn("/lumensynth/dial1/level")
    session.receive(1, rtp([CC, 7, 1]), 0.0)
    session.receive(1, rtp([CC, 7, 127], seq=2), 0.0)
    assert value(host, "dial1", "level") == pytest.approx(10)
    assert host.midi_map.mappings()[0]["port"] == "rtpmidi"
    usb = Controller(host)
    usb.send(CC, 7, 0)                                  # the same CC from the USB port isn't mapped
    assert value(host, "dial1", "level") == pytest.approx(10)


def mod(host, iid, pid):
    """A parameter's modulator settings."""
    return next(i for i in host.patch()["instances"] if i["id"] == iid)["mods"][pid]


def test_a_note_learned_for_a_toggle_flips_it_on_each_press(host):
    pad = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/on")
    pad.send(NOTE_ON, 40, 100)                          # binds it
    assert value(host, "dial1", "on") is False
    pad.send(NOTE_ON, 40, 100)
    assert value(host, "dial1", "on") is True
    pad.send(NOTE_OFF, 40, 0)                           # a release does nothing
    assert value(host, "dial1", "on") is True
    pad.send(NOTE_ON, 40, 100)
    assert value(host, "dial1", "on") is False


def test_a_cc_learned_for_a_toggle_sets_it_on_above_0_and_off_at_0(host):
    switch = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/on")
    switch.send(CC, 64, 127)                            # binds it
    switch.send(CC, 64, 127)
    assert value(host, "dial1", "on") is True
    switch.send(CC, 64, 90)                             # still on
    assert value(host, "dial1", "on") is True
    switch.send(CC, 64, 0)
    assert value(host, "dial1", "on") is False


def test_a_modulators_depth_and_rate_learn_a_cc_across_their_norm(host):
    knobs = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level/mod/depth")
    knobs.send(CC, 10, 5)                               # binds it
    knobs.send(CC, 10, 127)
    assert mod(host, "dial1", "level")["depth"] == pytest.approx(1)
    knobs.send(CC, 10, 0)
    assert mod(host, "dial1", "level")["depth"] == pytest.approx(-1)
    host.midi_map.learn("/lumensynth/dial1/level/mod/rate")
    knobs.send(CC, 11, 5)
    knobs.send(CC, 11, 0)                               # synced: the shortest division
    assert mod(host, "dial1", "level")["rate"] == "1/16 triplet"
    knobs.send(CC, 11, 127)                             # and the longest
    assert mod(host, "dial1", "level")["rate"] == "16 bars dotted"
    assert [m["target"] for m in host.midi_map.mappings()] == [
        "/lumensynth/dial1/level/mod/depth", "/lumensynth/dial1/level/mod/rate"]


def test_a_followers_gain_attack_and_release_learn_a_cc_across_their_norm(host):
    host.apply_control_message("/lumensynth/dial1/level/mod/source", ["Tracker 1/x"])
    knobs = Controller(host)
    for n, setting in enumerate(("gain", "attack", "release")):
        host.midi_map.learn(f"/lumensynth/dial1/level/mod/{setting}")
        knobs.send(CC, 20 + n, 5)                       # binds it
        knobs.send(CC, 20 + n, 127)
    follower = mod(host, "dial1", "level")
    assert (follower["gain"], follower["attack"], follower["release"]) == pytest.approx((4.0, 10.0, 10.0))
    knobs.send(CC, 20, 0)
    assert mod(host, "dial1", "level")["gain"] == pytest.approx(0.0)
    assert mod(host, "dial1", "level")["source"] == "Tracker 1/x"
