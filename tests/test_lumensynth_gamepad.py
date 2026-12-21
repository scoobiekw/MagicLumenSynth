"""Game controllers through the headless Host (MagicLumenSynth, #275): an XInput pad's sticks,
triggers and buttons learned as MIDI is (midimap.py), with deadzone, invert and position or
speed per axis, and kept with the MIDI mappings by XInput slot.

No pad is needed: FakeXInput stands in for XInput, and the tests poll on their own clock."""
import json
import os
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import gamepad  # noqa: E402
from lumensynth.gamepad import GamepadInput  # noqa: E402
from lumensynth.gamepad import PadState  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.midimap import LEARN_TIMEOUT  # noqa: E402
from lumensynth.midimap import MAPPINGS_FILE  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
RIG = {"format": 1, "instances": [{"id": "dial1", "module": "dial"}, {"id": "pads1", "module": "pads"}]}
LEVEL, GAIN = "/lumensynth/dial1/level", "/lumensynth/dial1/gain"     # level: 0..10, linear


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, folder):
    host = Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(folder))
    host.load_patch(RIG)
    return host


@pytest.fixture
def host(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        yield h


class FakeXInput:
    """XInput's four slots, with pads plugged in and moved by hand."""
    available, error = True, ""

    def __init__(self):
        self.slots = {}

    def plug(self, slot):
        self.slots[slot] = PadState(dict.fromkeys(gamepad.AXES, 0.0), frozenset())

    def unplug(self, slot):
        del self.slots[slot]

    def read(self, slot):
        return self.slots.get(slot)


class Pad:
    """A pad in `slot` of a FakeXInput the host's GamepadInput polls, on a clock of its own."""

    def __init__(self, host, slot=1):
        self.slot, self.now, self.xinput = slot, 0.0, FakeXInput()
        self.input = GamepadInput(host.midi_map, self.xinput, clock=lambda: self.now)
        self.xinput.plug(slot)
        self.poll()                     # it is seen, at rest

    def poll(self, dt=0.01):
        self.now += dt
        self.input.poll()

    def move(self, dt=0.01, **axes):
        s = self.xinput.slots[self.slot]
        self.xinput.slots[self.slot] = s._replace(axes={**s.axes, **axes})
        self.poll(dt)

    def press(self, button):
        s = self.xinput.slots[self.slot]
        self.xinput.slots[self.slot] = s._replace(buttons=s.buttons | {button})
        self.poll()
        self.xinput.slots[self.slot] = s._replace(buttons=s.buttons - {button})
        self.poll()


def value(host, iid, pid):
    """A parameter's value as set (where it glides to)."""
    return next(i for i in host.patch()["instances"] if i["id"] == iid)["params"][pid]


def fired(host, beat):
    host.set_time(beat / 2)
    host.run_frame()
    go, now, _, _ = host.read_output("pads1")[0, 0].tolist()
    return {"go": go, "now": now}


def test_learn_binds_a_stick_moved_past_halfway_and_it_then_sets_the_parameters_norm(host):
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(left_x=0.3)                                # a nudge doesn't bind
    assert host.midi_map.mappings() == []
    pad.move(left_x=0.9)                                # binds it, and only binds it
    assert host.midi_map.learning is None
    assert host.midi_map.mappings() == [{"target": LEVEL, "port": "xinput", "message": "axis", "pad": 1,
                                         "control": "left_x", "deadzone": 0.15, "invert": False,
                                         "mode": "position"}]
    pad.move(left_x=1.0)
    assert value(host, "dial1", "level") == pytest.approx(10)
    pad.move(left_x=-1.0)
    assert value(host, "dial1", "level") == pytest.approx(0)
    pad.move(left_x=0.0)                                # the middle of the stick, the middle of the Range
    assert value(host, "dial1", "level") == pytest.approx(5)


def test_learn_binds_a_button_to_a_trigger_and_each_press_fires_it(host):
    pad = Pad(host)
    host.midi_map.learn("/lumensynth/pads1/now")
    pad.move(left_x=1.0)                                # a Trigger waits for a button, not an axis
    assert host.midi_map.mappings() == []
    pad.press("a")                                      # binds it
    assert host.midi_map.mappings() == [{"target": "/lumensynth/pads1/now", "port": "xinput",
                                         "message": "button", "pad": 1, "control": "a"}]
    assert fired(host, 0.1)["now"] == 0
    pad.press("a")
    assert fired(host, 0.2)["now"] == 1
    pad.press("b")                                      # another button fires nothing
    assert fired(host, 0.3)["now"] == 1


def test_a_button_flips_a_toggle_and_sets_a_learned_value(host):
    pad = Pad(host)
    host.midi_map.learn("/lumensynth/dial1/on")
    pad.press("x")
    pad.press("x")
    assert value(host, "dial1", "on") is True
    pad.press("x")
    assert value(host, "dial1", "on") is False
    host.midi_map.learn("/lumensynth/dial1/mode", value="wild")
    pad.press("y")
    pad.press("y")
    assert value(host, "dial1", "mode") == "wild"


def test_a_stick_inside_its_deadzone_sets_nothing_and_past_it_spreads_over_the_whole_range(host):
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(left_y=-0.8)
    pad.move(left_y=0.0)
    assert value(host, "dial1", "level") == pytest.approx(5)
    host.apply_control_message(LEVEL, [2])
    pad.move(left_y=0.1)                                # inside 0.15: still the middle, so no change
    assert value(host, "dial1", "level") == pytest.approx(2)
    pad.move(left_y=0.15 + 0.85 / 2)                    # halfway past the deadzone: 3/4 of the Range
    assert value(host, "dial1", "level") == pytest.approx(7.5)
    pad.move(left_y=1.0)
    assert value(host, "dial1", "level") == pytest.approx(10)


def test_invert_and_deadzone_are_set_per_axis_and_a_trigger_rests_at_the_bottom(host):
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(right_trigger=0.9)
    assert host.midi_map.mappings()[0]["deadzone"] == 0     # triggers have none
    pad.move(right_trigger=0.0)
    assert value(host, "dial1", "level") == pytest.approx(0)
    pad.move(right_trigger=0.5)
    assert value(host, "dial1", "level") == pytest.approx(5)
    pad.move(right_trigger=0.0)
    host.midi_map.set_pad(LEVEL, invert=True, deadzone=0.5)
    pad.poll()                                          # the next read only says where it is
    assert value(host, "dial1", "level") == pytest.approx(0)
    pad.move(right_trigger=0.75)                        # inverted, half past the deadzone
    assert value(host, "dial1", "level") == pytest.approx(5)
    pad.move(right_trigger=0.0)                         # inverted: at rest it is the top
    assert value(host, "dial1", "level") == pytest.approx(10)
    pad.move(right_trigger=0.4)                         # inside the new deadzone
    assert value(host, "dial1", "level") == pytest.approx(10)
    with pytest.raises(ValueError):
        host.midi_map.set_pad(LEVEL, mode="sideways")
    with pytest.raises(ValueError):
        host.midi_map.set_pad(GAIN, invert=True)        # no pad axis is mapped to it


def test_speed_mode_integrates_the_stick_and_centred_holds_where_it_got_to(host):
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(left_x=0.9)
    host.midi_map.set_pad(LEVEL, mode="speed")
    pad.move(left_x=0.0)
    host.apply_control_message(LEVEL, [2])              # 0.2 of the Range
    for _ in range(10):                                 # full tilt for a second: SPEED_RATE of the Range
        pad.move(left_x=1.0, dt=0.1)
    assert value(host, "dial1", "level") == pytest.approx(2 + 10 * gamepad.SPEED_RATE)
    pad.move(left_x=0.0, dt=0.1)                        # centred: it stays
    pad.poll(1.0)
    assert value(host, "dial1", "level") == pytest.approx(7)
    for _ in range(5):                                  # half tilt back (past the deadzone) for half a second
        pad.move(left_x=-(0.15 + 0.85 / 2), dt=0.1)
    assert value(host, "dial1", "level") == pytest.approx(7 - 0.5 * 0.5 * 10 * gamepad.SPEED_RATE)
    for _ in range(100):                                # and it stops at the end of the Range
        pad.move(left_x=-1.0, dt=0.1)
    assert value(host, "dial1", "level") == pytest.approx(0)


def test_a_pad_unplugged_and_plugged_back_in_keeps_its_mappings(host):
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(left_x=0.9)
    host.midi_map.learn("/lumensynth/pads1/now")
    pad.press("a")
    pad.xinput.unplug(1)
    pad.poll(gamepad.RESCAN_EVERY)
    assert pad.input.status()["pads"] == []
    pad.poll(gamepad.RESCAN_EVERY)
    pad.xinput.plug(1)
    pad.poll(gamepad.RESCAN_EVERY)                      # seen again: its first read sets nothing
    assert pad.input.status()["pads"] == [{"slot": 1, "name": "Pad 1"}]
    assert [m["control"] for m in host.midi_map.mappings()] == ["left_x", "a"]
    pad.move(left_x=1.0)
    assert value(host, "dial1", "level") == pytest.approx(10)
    pad.press("a")
    assert fired(host, 0.1)["now"] == 1


def test_pads_are_told_apart_by_slot(host):
    one = Pad(host, slot=1)
    two = Pad(host, slot=2)
    host.midi_map.learn(LEVEL)
    two.move(left_x=0.9)
    assert host.midi_map.mappings()[0]["pad"] == 2
    one.move(left_x=1.0)
    assert value(host, "dial1", "level") == pytest.approx(2)  # Pad 1 isn't mapped
    two.move(left_x=1.0)
    assert value(host, "dial1", "level") == pytest.approx(10)


def test_learn_takes_a_pad_or_a_midi_control_and_times_out_as_midi_does(host):
    pad, now = Pad(host), [100.0]
    host.midi_map.clock = lambda: now[0]
    host.midi_map.learn(LEVEL)
    now[0] += LEARN_TIMEOUT
    pad.move(left_x=0.9)
    assert host.midi_map.mappings() == []
    host.midi_map.learn(LEVEL)
    host.midi_map.message("usb_midi", 0xB0, 7, 64)      # a CC bound it first
    pad.move(left_x=-0.9)
    assert [m["port"] for m in host.midi_map.mappings()] == ["usb_midi"]
    host.midi_map.learn(LEVEL)                          # a pad's axis then replaces it
    pad.move(left_x=0.9)
    assert [m["port"] for m in host.midi_map.mappings()] == ["xinput"]


def test_the_mappings_round_trip_through_the_settings_folder(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        pad = Pad(host, slot=3)
        host.midi_map.learn(LEVEL)
        pad.move(right_y=-0.9)
        host.midi_map.set_pad(LEVEL, invert=True, mode="speed", deadzone=0.25)
        host.midi_map.learn("/lumensynth/pads1/now")
        pad.press("start")
        saved = host.midi_map.mappings()
    with open(os.path.join(tmp_path, MAPPINGS_FILE), encoding="utf-8") as f:
        doc = json.load(f)
    doc["mappings"].append({"target": GAIN, "port": "xinput", "message": "axis", "pad": 5,
                            "control": "left_x", "deadzone": 0.1, "invert": False, "mode": "position"})
    doc["mappings"].append({"target": GAIN, "port": "xinput", "message": "button", "pad": 1, "control": "home"})
    with open(os.path.join(tmp_path, MAPPINGS_FILE), "w", encoding="utf-8") as f:
        json.dump(doc, f)
    with make_host(ctx, tmp_path) as host:
        assert host.midi_map.mappings() == saved        # what doesn't fit (no slot 5, no "home") is dropped
        assert saved[0] == {"target": LEVEL, "port": "xinput", "message": "axis", "pad": 3, "control": "right_y",
                            "deadzone": 0.25, "invert": True, "mode": "speed"}


def test_without_xinput_the_input_says_so_and_polls_nothing():
    reader = types.SimpleNamespace(available=False, error=gamepad.UNAVAILABLE, read=None)
    pads = GamepadInput(midi_map=None, reader=reader)
    pads.start()
    pads.poll()
    assert pads.status() == {"available": False, "error": gamepad.UNAVAILABLE, "pads": []}
    pads.close()


def test_xinput_says_its_unavailable_off_windows(monkeypatch):
    monkeypatch.setattr(gamepad.sys, "platform", "linux")
    reader = gamepad.XInput()
    assert not reader.available and reader.error == gamepad.UNAVAILABLE
    assert reader.read(1) is None


def test_an_xinput_report_decodes_to_axes_and_buttons():
    g = types.SimpleNamespace(wButtons=0x1000 | 0x0001 | 0x0200, bLeftTrigger=255, bRightTrigger=0,
                              sThumbLX=32767, sThumbLY=-32768, sThumbRX=0, sThumbRY=16384)
    s = gamepad.decode(g)
    assert s.buttons == {"a", "up", "rb"}
    assert s.axes["left_x"] == 1 and s.axes["left_y"] == -1 and s.axes["left_trigger"] == 1
    assert s.axes["right_y"] == pytest.approx(0.5, abs=1e-4)


def test_changing_an_axiss_settings_doesnt_move_its_parameter_until_the_pad_moves(host):
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(right_trigger=1.0)                         # binds it at the top
    host.apply_control_message(LEVEL, [3])
    pad.move(right_trigger=0.0)                         # rests: the bottom
    assert value(host, "dial1", "level") == pytest.approx(0)
    host.apply_control_message(LEVEL, [3])
    host.midi_map.set_pad(LEVEL, invert=True)
    pad.poll()                                          # still at rest: the new setting moves nothing yet
    assert value(host, "dial1", "level") == pytest.approx(3)
    pad.move(right_trigger=0.2)
    assert value(host, "dial1", "level") == pytest.approx(8)


def test_speed_mode_carries_on_from_a_change_made_elsewhere_while_the_stick_is_held(host):
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(left_x=0.9)
    host.midi_map.set_pad(LEVEL, mode="speed")
    pad.move(left_x=0.0)
    host.apply_control_message(LEVEL, [5])
    for _ in range(4):
        pad.move(left_x=1.0, dt=0.1)                    # 5 + 4 * 0.05 * 10
    assert value(host, "dial1", "level") == pytest.approx(7)
    host.apply_control_message(LEVEL, [1])              # a Preset, the page, OSC
    pad.poll(0.1)
    assert value(host, "dial1", "level") == pytest.approx(1.5)


def test_speed_mode_steps_through_a_choice(host):
    pad = Pad(host)
    host.midi_map.learn("/lumensynth/dial1/mode")       # soft, hard, wild
    pad.move(left_y=0.9)
    host.midi_map.set_pad("/lumensynth/dial1/mode", mode="speed")
    pad.move(left_y=0.0)
    for _ in range(25):                                 # 2.5 s at full tilt: the whole Range and more
        pad.move(left_y=1.0, dt=0.1)
    assert value(host, "dial1", "mode") == "wild"


def test_an_idle_pad_costs_no_trip_through_the_mappings(host, monkeypatch):
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(left_x=0.9)
    pad.move(left_x=0.0)
    calls = []
    monkeypatch.setattr(host.midi_map, "_readings", lambda targets: calls.append(targets))
    for _ in range(10):
        pad.poll()
    assert calls == []
