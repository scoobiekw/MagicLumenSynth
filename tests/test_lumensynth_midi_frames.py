"""MIDI applied once a frame, as OSC's batches are: what comes between two frames waits for the next one,
without the Host's lock, and keeps its order, its effect and the time it arrived. Each message here comes
from a thread of its own, as python-rtmidi's do, while this thread runs the frames."""
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402
from test_lumensynth_midi import FakeMidiIn  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import midimap  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.messages import address_key  # noqa: E402
from lumensynth.midi import UsbMidiInput  # noqa: E402
from lumensynth.midi import usb_midi_source  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
RIG = {"format": 1, "instances": [{"id": "dial1", "module": "dial"}, {"id": "dial2", "module": "dial"},
                                  {"id": "pads1", "module": "pads", "params": {"quantize": "immediate"}}]}
CC, NOTE_ON, NOTE_OFF = 0xB0, 0x90, 0x80
CLOCK, START = 0xF8, 0xFA
FRAME = 1 / 30


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as h:
        h.load_patch(RIG)
        yield h


class FakeMidiOut(FakeMidiIn):
    PORTS = ["Fake Sequencer 1"]

    def __init__(self):
        super().__init__()
        self.sent = []

    def send_message(self, message):
        self.sent.append(tuple(message))


class Controller:
    """A MIDI controller on a fake USB MIDI port, each message sent from a thread of its own."""

    def __init__(self, host):
        self.host, self.now = host, 0.0
        self.source = usb_midi_source()
        host.clock.add_source(self.source)
        self.fake_in, self.fake_out = FakeMidiIn(), FakeMidiOut()
        self.input = UsbMidiInput(host, self.source, now=lambda: self.now, midi_in=lambda: self.fake_in,
                                  midi_out=lambda: self.fake_out)
        assert self.input.open(FakeMidiIn.PORTS[0])

    def send(self, *messages, t=None):
        """Send `messages` in order (at `t`, the host's seconds); they must not wait for a frame."""
        if t is not None:
            self.now = t
        thread = threading.Thread(target=lambda: [self.fake_in.send(bytes(m)) for m in messages], daemon=True)
        thread.start()
        thread.join(5)
        assert not thread.is_alive(), "a MIDI message waited"

    def learn(self, address, *message, **kw):
        self.host.midi_map.learn(address, **kw)
        self.send(message)
        frame(self.host)
        assert self.host.midi_map.learning is None

    def sent(self):
        self.host.midi_map.flush()
        out, self.fake_out.sent = self.fake_out.sent, []
        return out


def frame(host, t=None):
    host.set_time(host.time + FRAME if t is None else t)
    host.run_frame()


@pytest.fixture
def pads(host):
    frame(host)                                         # frames are running, on this thread
    return Controller(host)


def value(host, iid, pid):
    return host.graph.instances[iid].values.targets[pid]


def fired(host):
    """How many times pads1's go and now have fired."""
    go, now, _, _ = host.read_output("pads1")[0, 0].tolist()
    return {"go": go, "now": now}


def test_a_message_waits_for_the_next_frame_without_the_hosts_lock(host, pads):
    pads.learn("/lumensynth/dial1/level", CC, 7, 1)
    with host.lock:                                     # a frame has it
        pads.send((CC, 7, 127))                         # (send checks it came back)
    assert value(host, "dial1", "level") == pytest.approx(2)
    frame(host)
    assert value(host, "dial1", "level") == pytest.approx(10)


def test_a_faders_stream_is_one_batch_a_frame_with_every_message_in_order(host, pads):
    pads.learn("/lumensynth/dial1/level", CC, 7, 1)
    pads.learn("/lumensynth/dial2/level", CC, 8, 1)
    told, changed = [], []
    host.listeners.append(lambda: told.append(1))
    host.control_listeners.append(changed.append)
    host.monitor.read()                                 # watched from here on
    pads.send(*[(CC, 7 + n % 2, n) for n in range(100)])
    frame(host)
    assert value(host, "dial1", "level") == pytest.approx(10 * 98 / 127)
    assert value(host, "dial2", "level") == pytest.approx(10 * 99 / 127)
    assert len(told) == 1 and changed == [{("dial1", "level"), ("dial2", "level")}]
    assert sum(line["count"] for line in host.monitor.read()["entries"]) == 100


def test_a_note_on_and_off_inside_one_frame_still_fires(host, pads):
    pads.learn("/lumensynth/pads1/now", NOTE_ON, 36, 100)
    before = fired(host)["now"]
    pads.send((NOTE_ON, 36, 100), (NOTE_OFF, 36, 0))
    frame(host)
    assert fired(host)["now"] == before + 1
    pads.send((NOTE_ON, 36, 100), (NOTE_ON, 36, 0), (NOTE_ON, 36, 100))
    frame(host)
    assert fired(host)["now"] == before + 3             # both presses


def test_presses_and_faders_keep_their_order_inside_one_frame(host, pads):
    pads.learn("/lumensynth/dial1/on", NOTE_ON, 40, 100)
    pads.learn("/lumensynth/dial1/level", CC, 7, 1)
    pads.learn("/lumensynth/dial1/mode", NOTE_ON, 41, 100, value="wild")
    seen = []
    host.control_listeners.append(lambda params: seen.append(
        (value(host, "dial1", "on"), value(host, "dial1", "mode"), round(value(host, "dial1", "level")))))
    pads.send((CC, 7, 127), (NOTE_ON, 40, 100), (CC, 7, 0), (NOTE_ON, 41, 100), (NOTE_ON, 40, 100), (CC, 7, 64))
    frame(host)
    assert seen == [(False, "soft", 10), (True, "soft", 10), (True, "soft", 0), (True, "wild", 0),
                    (False, "wild", 0), (False, "wild", 5)]


def test_a_latching_button_pressed_and_let_go_inside_one_frame_ends_off(host, pads):
    pads.learn("/lumensynth/dial1/on", CC, 9, 127)
    pads.send((CC, 9, 127))
    frame(host)
    assert value(host, "dial1", "on") is True
    pads.send((CC, 9, 0), (CC, 9, 127), (CC, 9, 0))
    frame(host)
    assert value(host, "dial1", "on") is False


def test_the_message_that_binds_a_learn_only_binds_it_and_the_next_in_the_same_frame_sets(host, pads):
    host.midi_map.learn("/lumensynth/dial1/level")
    pads.send((CC, 7, 30))
    frame(host)
    assert [m["number"] for m in host.midi_map.mappings()] == [7]
    assert value(host, "dial1", "level") == pytest.approx(2)
    host.midi_map.learn("/lumensynth/dial2/level")
    pads.send((CC, 7, 127), (CC, 8, 30), (CC, 8, 0))    # the learn takes 7 from dial1: the first that moves
    frame(host)
    assert [(m["target"], m["number"]) for m in host.midi_map.mappings()] == [("/lumensynth/dial2/level", 7)]
    assert (value(host, "dial1", "level"), value(host, "dial2", "level")) == (2, 2)
    host.midi_map.learn("/lumensynth/dial2/gain")
    pads.send((CC, 8, 30), (CC, 8, 127), (CC, 7, 127))
    frame(host)
    assert value(host, "dial2", "gain") == pytest.approx(100) and value(host, "dial2", "level") == pytest.approx(10)


def test_a_button_is_lit_and_a_moving_fader_is_not_sent_its_own_place(host, pads):
    pads.learn("/lumensynth/dial1/level", CC, 7, 1)
    pads.learn("/lumensynth/dial1/on", NOTE_ON, 40, 100)
    pads.sent()
    pads.send((CC, 7, 127))
    frame(host)
    assert pads.sent() == []                            # not sent back what it just sent
    pads.send((NOTE_ON, 40, 100), (NOTE_OFF, 40, 0))
    frame(host)
    assert pads.sent() == [(NOTE_ON, 40, 127)]
    pads.send((CC, 7, 100), (NOTE_ON, 40, 100))
    frame(host)
    assert pads.sent() == [(NOTE_ON, 40, 0)]


def test_a_fader_moved_and_then_overruled_by_a_press_in_the_same_frame_is_sent_the_new_place(host, pads):
    pads.learn("/lumensynth/dial1/mode", CC, 7, 1)
    pads.learn("/lumensynth/dial1/mode", NOTE_ON, 41, 100, value="wild")
    pads.sent()
    pads.send((CC, 7, 0), (NOTE_ON, 41, 100))
    frame(host)
    assert value(host, "dial1", "mode") == "wild"
    assert (CC, 7, 127) in pads.sent()


def lights(sent):
    """{(status, number): the last state sent it}."""
    return {(status, number): state for status, number, state in sent}


def until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while not (found := check()) and time.monotonic() < end:
        time.sleep(0.01)
    return found


def test_after_a_burst_in_one_frame_the_lights_show_its_last_message(host, pads):
    pads.learn("/lumensynth/dial1/mode", NOTE_ON, 41, 100, value="wild")
    pads.learn("/lumensynth/dial1/mode", NOTE_ON, 42, 100, value="hard")
    pads.sent()
    pads.send(*[(NOTE_ON, n, 100) for n in (41, 42, 41, 42, 41)])
    frame(host)
    assert value(host, "dial1", "mode") == "wild" and lights(pads.sent())[NOTE_ON, 41] == 127
    pads.send(*[(NOTE_ON, n, 100) for n in (42, 41, 42)])
    frame(host)
    assert lights(pads.sent()) == {(NOTE_ON, 41): 0, (NOTE_ON, 42): 127}


def test_a_control_whose_last_message_the_host_refuses_is_sent_where_the_host_is(host, pads):
    host.load_patch({"format": 1, "instances": [
        *({"id": f"p{n}", "module": "pattern"} for n in (1, 2, 3)),
        {"id": "m", "module": "matrix", "params": {"output1": 1, "quantize": "immediate"}, "filter": {"output1": [2]}}],
        "wires": [{"from": [f"p{n}", "picture"], "to": ["m", f"input{n}"]} for n in (1, 2, 3)]})
    frame(host)
    pads.learn("/lumensynth/m/output1", CC, 7, 2)
    pads.sent()
    pads.send((CC, 7, 4))                               # input 2, which the Filter leaves out of this output
    frame(host)
    assert value(host, "m", "output1") == 1 and pads.sent() == [(CC, 7, 2)]
    pads.send((CC, 7, 6), (CC, 7, 4))                   # input 3, which it may have, and on to 2
    frame(host)
    assert value(host, "m", "output1") == 3 and pads.sent()[-1] == (CC, 7, 6)


def test_a_light_that_follows_what_a_change_didnt_name_is_right_soon_after(host, pads, monkeypatch):
    monkeypatch.setattr(midimap, "AGAIN", 0.05)
    pads.learn("/lumensynth/dial1/on", NOTE_ON, 40, 100)
    pads.learn("/lumensynth/dial2/level", CC, 8, 1)
    pads.sent()
    host.graph.instances["dial1"].values.set("on", [1])     # with no word to anyone
    pads.send((CC, 8, 100))
    frame(host)
    sent = []
    assert until(lambda: sent.extend(pads.sent()) or sent)
    assert sent == [(NOTE_ON, 40, 127)]                     # and the fader isn't sent its own place


def test_with_the_frames_stopped_the_lights_still_follow(host, pads, monkeypatch):
    monkeypatch.setattr(midimap, "LATE", 0.05)
    pads.learn("/lumensynth/dial1/on", NOTE_ON, 40, 100)
    pads.sent()
    pads.send((NOTE_ON, 40, 100))                           # kept for a frame that never comes
    assert until(lambda: lights(pads.sent())) == {(NOTE_ON, 40): 127}
    host.apply_control_message("/lumensynth/dial1/on", [0])
    assert lights(pads.sent()) == {(NOTE_ON, 40): 0}


def test_taps_count_from_when_they_came_not_from_the_frames_that_applied_them(host, pads):
    pads.learn("/lumensynth/tap", NOTE_ON, 50, 100)
    start = host.time
    for n in range(4):                                  # 100 BPM: between the 30 fps frames
        at = start + 0.011 + n * 0.6
        while host.time + FRAME < at:
            frame(host)
        pads.send((NOTE_ON, 50, 100), (NOTE_OFF, 50, 0), t=at)
        frame(host)
    assert host.clock.tap.tempo == pytest.approx(100, abs=1e-6)
    assert host.clock.tap.taps == pytest.approx([start + 0.011 + n * 0.6 for n in range(4)])


def test_the_midi_clock_is_heard_as_it_comes_while_a_frame_has_the_lock(host, pads):
    gap = 60 / 120 / 24
    with host.lock:                                     # one long frame
        pads.send((START,), t=1.0)
        for n in range(49):
            pads.send((CLOCK,), t=1.0 + n * gap)
        assert pads.source.bpm(2.0) == pytest.approx(120)
    frame(host, 1.0 + 48 * gap)
    clock = host.status()["clock"]
    assert clock["leader"] == "usb_midi" and clock["bpm"] == pytest.approx(120)


def test_with_no_frames_running_a_message_acts_at_once(host):
    pads = Controller(host)                             # no frame has run
    host.midi_map.learn("/lumensynth/dial1/level")
    pads.send((CC, 7, 1), (CC, 7, 127))
    assert value(host, "dial1", "level") == pytest.approx(10)


def test_a_message_the_frames_stopped_before_still_acts(host, pads, monkeypatch):
    monkeypatch.setattr(midimap, "LATE", 0.05)
    pads.learn("/lumensynth/dial1/level", CC, 7, 1)
    pads.send((CC, 7, 127))                             # kept for a frame that never comes
    until = time.monotonic() + 5
    while value(host, "dial1", "level") != pytest.approx(10) and time.monotonic() < until:
        time.sleep(0.01)
    assert value(host, "dial1", "level") == pytest.approx(10)


def test_a_message_that_fails_is_logged_and_the_frame_goes_on(host, pads, monkeypatch, caplog):
    pads.learn("/lumensynth/dial1/level", CC, 7, 1)
    monkeypatch.setattr(host, "apply_control_messages", lambda *a, **k: 1 / 0)
    pads.send((CC, 7, 127))
    frame(host)
    assert "ZeroDivisionError" in caplog.text
    real = type(host).apply_control_messages
    monkeypatch.setattr(host, "apply_control_messages", lambda messages, *a, **k: 1 / 0 if "dial2" in messages[0][0]
                        else real(host, messages, *a, **k))
    pads.learn("/lumensynth/dial2/on", NOTE_ON, 41, 100)
    pads.send((NOTE_ON, 41, 100), (CC, 7, 64))          # the one behind it is still applied
    frame(host)
    assert value(host, "dial1", "level") == pytest.approx(10 * 64 / 127)
    monkeypatch.undo()
    pads.send((CC, 7, 0))
    frame(host)
    assert value(host, "dial1", "level") == pytest.approx(0)


def test_a_live_edit_a_note_sends_lands_over_two_frames_as_one_from_osc(host, pads):
    host.apply_edits([{"op": "add_instance", "instance": {"id": "dial3", "module": "dial"}}])
    pads.learn("/lumensynth/undo", NOTE_ON, 60, 100)
    pads.send((NOTE_ON, 60, 100))
    frame(host)                                         # sent, and its graph built as this frame ends
    assert "dial3" in host.instance_ids()
    frame(host)
    assert "dial3" not in host.instance_ids()


def test_the_triggers_a_reading_finds_are_those_the_page_lists(ctx, tmp_path):
    """Host.control_readings asks only the instances named, not all of them."""
    with Host((4, 4), ctx=ctx, folder=str(tmp_path)) as h:
        for name in ("performance_instrument", "kaleidoscope"):
            h.open_patch(os.path.join(ROOT, "patches", f"{name}.json"))
            listed = {address_key(t["address"]): t.get("args", []) for t in h.triggers()}
            values = [f"/lumensynth/{i.id}/{p.id}{s}" for i in h.graph.instances.values()
                      for p in i.manifest.parameters for s in ("", "/norm", "/glide", "/halve")]
            read = h.control_readings([*listed, *values, "/lumensynth/nobody/go", "/lumensynth"])
            assert {a: r.trigger_args for a, r in read.items() if r is not None and r.trigger_args is not None} == listed
            assert read["/lumensynth/nobody/go"] is None
