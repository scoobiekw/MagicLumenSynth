"""DMX learn (scoobiekw/MagicLumenSynth#596): a lighting console's channel, over Art-Net or sACN,
learned onto a control by the same learn as MIDI (midimap.py) and kept with the MIDI mappings.
A channel applies only when its value changes, and the first value heard is only recorded (at
start, after a quiet sender comes back, after a learn). A target has one MIDI-or-pad control and
one DMX channel. View > DMX input turns DMX mappings and DMX learn off, not Followers.

Most tests hand MidiMap.dmx a universe's channels as dmx.DmxIn does; the loopback tests send real
Art-Net and sACN packets to a DmxIn on ephemeral ports, and the App test runs the app."""
import itertools
import json
import os
import socket
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import standalone_context  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_dmx import artdmx  # noqa: E402
from test_lumensynth_dmx import e131  # noqa: E402
from test_lumensynth_menu import CTX  # noqa: E402
from test_lumensynth_menu import item  # noqa: E402
from test_lumensynth_menu import menu_of  # noqa: E402
from test_lumensynth_midi_feedback import CC  # noqa: E402
from test_lumensynth_midi_feedback import Controller  # noqa: E402
from test_lumensynth_midi_feedback import rig  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import dmx  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import page_source  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.measurements import Measurements  # noqa: E402
from lumensynth.midimap import DMX_LEARN_STEP  # noqa: E402
from lumensynth.midimap import MAPPINGS_FILE  # noqa: E402

LEVEL, ON, MODE = "/lumensynth/dial1/level", "/lumensynth/dial1/on", "/lumensynth/dial1/mode"
QUANTIZE = "/lumensynth/pads1/quantize"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, folder):
    modules = os.path.join(ROOT, "tests", "lumensynth_modules")
    host = Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, modules], folder=str(folder))
    patch = rig()
    patch["instances"].append({"id": "pads1", "module": "pads"})
    host.load_patch(patch)
    return host


@pytest.fixture
def host(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        yield h


class Console:
    """A lighting console's universe, handed to the host's MidiMap as DmxIn hands it each packet."""

    def __init__(self, host, protocol="artnet", universe=0):
        self.map, self.protocol, self.universe = host.midi_map, protocol, universe
        self.row = np.zeros(dmx.CHANNELS, np.uint8)
        self.fresh = True                   # nothing heard from it yet

    def send(self, **channels):
        """Set channels (ch12=200) and send the whole universe, as consoles always do."""
        for name, v in channels.items():
            self.row[int(name[2:]) - 1] = v
        self.map.dmx(self.protocol, self.universe, self.row.copy(), self.fresh)
        self.fresh = False


def param(host, iid, pid):
    """A parameter's value as set (where it glides to)."""
    return next(i for i in host.patch()["instances"] if i["id"] == iid)["params"][pid]


def level(host):
    return param(host, "dial1", "level")


def fired(host, beat):
    host.set_time(beat / 2)
    host.run_frame()
    go, now, _, _ = host.read_output("pads1")[0, 0].tolist()
    return {"go": go, "now": now}


# --- learn

def test_learn_binds_a_channel_moved_a_few_steps_and_only_its_next_change_sets_the_norm(host):
    desk = Console(host)
    desk.send(ch12=100, ch40=7)                     # a console already sending
    host.midi_map.learn(LEVEL)
    desk.send()                                     # the first packet since arming: the values to move from
    desk.send(ch40=7 + DMX_LEARN_STEP - 1)          # a flicker doesn't bind
    assert host.midi_map.mappings() == []
    desk.send(ch12=100 + DMX_LEARN_STEP)            # binds it, and only binds it
    assert host.midi_map.learning is None
    assert host.midi_map.mappings() == [{"target": LEVEL, "port": "artnet", "message": "dmx", "universe": 0,
                                         "channel": 12, "fine": False}]
    assert level(host) == pytest.approx(2)          # the module's default: the binding move set nothing
    desk.send()                                     # a resend of the same values: nothing
    assert level(host) == pytest.approx(2)
    desk.send(ch12=255)                             # 0..255 is the Range, along its curve
    assert level(host) == pytest.approx(10)
    desk.send(ch12=51)
    assert level(host) == pytest.approx(2)


def test_learn_takes_whichever_comes_first_and_the_timeout_and_cancel_cover_dmx(host):
    desk, knob = Console(host), Controller(host)
    host.midi_map.learn(LEVEL)
    knob.send(CC, 7, 30)                            # the CC came first
    desk.send(ch5=200)
    desk.send(ch5=10)
    assert [m["message"] for m in host.midi_map.mappings()] == ["cc"]
    host.midi_map.learn(LEVEL)
    host.midi_map.cancel()
    desk.send(ch5=200)
    assert [m["message"] for m in host.midi_map.mappings()] == ["cc"]


def test_a_press_target_binds_a_channel_crossing_up_past_half(host):
    desk = Console(host)
    desk.send(ch3=200, ch4=10)
    host.midi_map.learn("/lumensynth/pads1/now")
    desk.send()
    desk.send(ch3=150, ch4=100)                     # moved, but neither crossed up past half
    assert host.midi_map.mappings() == []
    desk.send(ch4=140)
    assert [m["channel"] for m in host.midi_map.mappings()] == [4]


def test_a_console_back_from_quiet_while_learn_is_armed_binds_nothing_by_itself(host):
    desk = Console(host)
    desk.send(ch1=10, ch2=10)
    host.midi_map.learn(LEVEL)
    desk.send()
    desk.fresh = True                               # it went quiet, and comes back on another cue
    desk.send(ch1=200, ch2=90)
    assert host.midi_map.mappings() == []           # the values it came back with are learn's base
    desk.send(ch2=60)
    assert [m["channel"] for m in host.midi_map.mappings()] == [2]


def test_learn_hears_nothing_while_dmx_input_is_off(host):
    desk = Console(host)
    host.midi_map.dmx_enabled = False
    host.midi_map.learn(LEVEL)
    desk.send(ch1=0)
    desk.send(ch1=200)
    assert host.midi_map.mappings() == [] and host.midi_map.learning is not None


# --- only changes apply; first values are only recorded

def test_the_first_value_heard_is_only_recorded_at_start_and_after_a_quiet_sender_returns(host):
    host.midi_map.set_dmx(LEVEL, protocol="artnet", universe=0, channel=1)
    desk = Console(host)
    desk.send(ch1=255)                              # the app has just started: where the fader is
    assert level(host) == pytest.approx(2)
    desk.send(ch1=255)
    assert level(host) == pytest.approx(2)
    desk.send(ch1=0)
    assert level(host) == pytest.approx(0)
    host.apply_control_message(LEVEL, [6.0])        # from the iPad: consoles resend, but unchanged isn't applied
    desk.send(ch1=0)
    assert level(host) == pytest.approx(6)
    desk.fresh = True                               # the console went quiet and comes back elsewhere
    desk.send(ch1=128)
    assert level(host) == pytest.approx(6)          # never yanked on reconnecting
    desk.send(ch1=102)
    assert level(host) == pytest.approx(4)


def test_a_typed_mapping_records_its_channels_next_value_before_it_applies(host):
    desk = Console(host)
    desk.send(ch9=50)
    host.midi_map.set_dmx(LEVEL, protocol="artnet", universe=0, channel=9)
    desk.send(ch9=255)                              # first heard since the mapping: recorded
    assert level(host) == pytest.approx(2)
    desk.send(ch9=0)
    assert level(host) == pytest.approx(0)


# --- values, toggles, Triggers, choices, 16-bit

def test_a_16_bit_pair_reads_the_channel_coarse_and_the_next_fine(host):
    host.midi_map.set_dmx(LEVEL, protocol="artnet", universe=0, channel=20, fine=True)
    desk = Console(host)
    desk.send(ch20=0, ch21=0)
    desk.send(ch20=0x80, ch21=0x00)
    assert level(host) == pytest.approx(10 * 0x8000 / 65535)
    desk.send(ch21=0xFF)                            # the fine byte alone moves it a little
    assert level(host) == pytest.approx(10 * 0x80FF / 65535)
    with pytest.raises(ValueError):                 # channel 512 has no next to pair with
        host.midi_map.set_dmx(LEVEL, channel=512)


def test_a_toggle_is_on_above_half_and_off_below_set_as_it_crosses(host):
    host.midi_map.set_dmx(ON, protocol="artnet", universe=0, channel=2)
    desk = Console(host)
    desk.send(ch2=0)
    desk.send(ch2=200)
    assert param(host, "dial1", "on") is True
    host.apply_control_message(ON, [0])             # off from the iPad
    desk.send(ch2=210)                              # still above half: it doesn't fight the iPad
    assert param(host, "dial1", "on") is False
    desk.send(ch2=100)
    desk.send(ch2=128)
    assert param(host, "dial1", "on") is True
    desk.send(ch2=127)
    assert param(host, "dial1", "on") is False


def test_a_trigger_fires_once_crossing_up_past_half(host):
    host.midi_map.set_dmx("/lumensynth/pads1/now", protocol="artnet", universe=0, channel=3)
    desk = Console(host)
    desk.send(ch3=0)
    assert fired(host, 0.1)["now"] == 0
    desk.send(ch3=255)
    assert fired(host, 0.2)["now"] == 1
    desk.send(ch3=200)                              # still up: nothing more
    desk.send(ch3=0)                                # down: nothing
    assert fired(host, 0.3)["now"] == 1
    desk.send(ch3=255)
    assert fired(host, 0.4)["now"] == 2


def test_a_value_mapping_sets_its_value_crossing_up_and_a_choice_goes_through_its_norm(host):
    host.midi_map.set_dmx(QUANTIZE, value="next_bar", protocol="sacn", universe=1, channel=1)
    host.midi_map.set_dmx(MODE, protocol="sacn", universe=1, channel=2)
    desk = Console(host, "sacn", 1)
    desk.send(ch1=0, ch2=0)
    desk.send(ch1=255, ch2=255)
    assert param(host, "pads1", "quantize") == "next_bar"
    assert param(host, "dial1", "mode") == "wild"
    host.apply_control_message(QUANTIZE, ["immediate"])
    desk.send(ch1=10)
    assert param(host, "pads1", "quantize") == "immediate"      # crossing down sets nothing


# --- one MIDI-or-pad control and one DMX channel per target

def test_a_target_keeps_its_cc_and_its_dmx_channel_and_learning_one_never_removes_the_other(host):
    desk, knob = Console(host), Controller(host)
    host.midi_map.learn(LEVEL)
    knob.send(CC, 7, 30)
    host.midi_map.learn(LEVEL)
    desk.send(ch12=0)
    desk.send(ch12=200)
    assert sorted(m["message"] for m in host.midi_map.mappings()) == ["cc", "dmx"]
    host.midi_map.learn(LEVEL)
    knob.send(CC, 8, 30)                            # another CC replaces the CC only
    assert sorted((m["message"], m["channel"]) for m in host.midi_map.mappings()) == [("cc", 1), ("dmx", 12)]
    assert next(m for m in host.midi_map.mappings() if m["message"] == "cc")["number"] == 8
    host.midi_map.learn(LEVEL)
    desk.send()
    desk.send(ch13=200)                             # another channel replaces the channel only
    assert sorted((m["message"], m["channel"]) for m in host.midi_map.mappings()) == [("cc", 1), ("dmx", 13)]
    knob.send(CC, 8, 127)                           # both drive it; the latest wins
    assert level(host) == pytest.approx(10)
    desk.send(ch13=0)
    assert level(host) == pytest.approx(0)
    assert host.midi_map.clear(LEVEL, kind="dmx")   # the DMX pane's clear: that one only
    assert [m["message"] for m in host.midi_map.mappings()] == ["cc"]
    host.midi_map.set_dmx(LEVEL, protocol="artnet", universe=0, channel=13)
    assert host.midi_map.clear(LEVEL)               # the learn button's ×: both
    assert host.midi_map.mappings() == []


def test_one_channel_drives_one_target(host):
    host.midi_map.set_dmx(LEVEL, protocol="artnet", universe=0, channel=5)
    host.midi_map.set_dmx("/lumensynth/dial1/gain", protocol="artnet", universe=0, channel=5)
    assert [m["target"] for m in host.midi_map.mappings()] == ["/lumensynth/dial1/gain"]
    host.midi_map.set_dmx("/lumensynth/dial1/gain", channel=6)        # changed in place
    assert [(m["target"], m["channel"]) for m in host.midi_map.mappings()] == [("/lumensynth/dial1/gain", 6)]


def test_typed_mappings_that_wont_do_are_refused(host):
    with pytest.raises(ValueError, match="protocol, universe and channel"):
        host.midi_map.set_dmx(LEVEL, channel=4)
    for bad in ({"protocol": "usb_midi", "universe": 0, "channel": 1}, {"protocol": "sacn", "universe": 0, "channel": 1},
                {"protocol": "artnet", "universe": 0, "channel": 513}, {"protocol": "artnet", "universe": "0", "channel": 1}):
        with pytest.raises(ValueError):
            host.midi_map.set_dmx(LEVEL, **bad)
    with pytest.raises(ValueError):
        host.midi_map.set_dmx("/lumensynth/nobody/level", protocol="artnet", universe=0, channel=1)
    assert host.midi_map.mappings() == []


# --- View > DMX input, and the monitor

def test_dmx_input_off_moves_nothing_and_the_monitor_says_why(host):
    host.midi_map.set_dmx(LEVEL, protocol="artnet", universe=0, channel=1)
    desk = Console(host)
    desk.send(ch1=0)
    host.monitor.read()                             # watched: it records
    desk.send(ch1=255)
    assert level(host) == pytest.approx(10)
    line = host.monitor.read()["entries"][0]
    assert (line["source"], line["from"], line["address"], line["ok"]) == ("DMX", "Art-Net 0", LEVEL + "/norm", True)
    host.midi_map.dmx_enabled = False
    desk.send(ch1=0)
    assert level(host) == pytest.approx(10)
    line = host.monitor.read()["entries"][0]
    assert (line["source"], line["address"], line["ok"], line["why"]) == ("DMX", LEVEL, False, "DMX input is off")
    host.midi_map.dmx_enabled = True
    desk.send(ch1=0)                                # where it was moved to while off: no jump on coming back
    assert level(host) == pytest.approx(10)
    desk.send(ch1=51)
    assert level(host) == pytest.approx(2)


def test_view_has_a_dmx_input_switch_beside_midi_and_osc():
    view = menu_of(menu.build("main", CTX), "View")
    labels = [i.get("label") for i in view]
    assert labels.index("DMX input") == labels.index("OSC input") + 1 == labels.index("MIDI input") + 2
    sw = item(view, "DMX input")
    assert (sw["action"], sw["args"], sw["checked"]) == ("dmx_input", {"on": False}, True)
    assert "Followers" in sw["title"]
    off = menu_of(menu.build("main", {**CTX, "input_switches": {"midi": True, "osc": True, "dmx": False}}), "View")
    assert (item(off, "DMX input")["checked"], item(off, "DMX input")["args"]) == (False, {"on": True})
    assert settings.check_inputs({"dmx": False}) == {"midi": True, "osc": True, "dmx": False}
    assert "dmx_input" in menu.ACTIONS


# --- kept with the MIDI mappings

def test_dmx_mappings_are_kept_with_the_midi_mappings_and_bad_ones_are_dropped(ctx, tmp_path):
    with make_host(ctx, tmp_path) as h:
        h.midi_map.set_dmx(LEVEL, protocol="sacn", universe=12, channel=100, fine=True)
        Controller(h)
        h.midi_map.learn(LEVEL)
        h.midi_map.message("usb_midi", CC, 7, 30)
    with open(tmp_path / MAPPINGS_FILE, encoding="utf-8") as f:
        doc = json.load(f)
    assert {"target": LEVEL, "port": "sacn", "message": "dmx", "universe": 12, "channel": 100, "fine": True} in doc["mappings"]
    doc["mappings"] += [{"target": ON, "port": "sacn", "message": "dmx", "universe": 0, "channel": 1, "fine": False},
                        {"target": ON, "port": "artnet", "message": "dmx", "universe": 0, "channel": 1},
                        {"target": ON, "port": "artnet", "message": "dmx", "universe": 0, "channel": 512, "fine": True}]
    with open(tmp_path / MAPPINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(doc, f)
    with make_host(ctx, tmp_path) as h:
        assert sorted(m["message"] for m in h.midi_map.mappings()) == ["cc", "dmx"]
        assert h.midi_map.dmx_universes() == {("sacn", 12)}
        h.midi_map.forget([LEVEL])
        assert h.midi_map.mappings() == []


# --- DmxIn: real packets, and a mapping's universe stays watched

@pytest.fixture
def din(host):
    d = dmx.DmxIn(Measurements(), ports={"artnet": 0, "sacn": 0}, bind="127.0.0.1")
    d.listeners.append(host.midi_map.dmx)
    host.midi_map.on_dmx_universes = lambda keys: d.watch_also(keys, wait=True)
    yield d
    d.close()


@pytest.fixture
def sender():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    yield s
    s.close()


def settle(read, want, timeout=2.0):
    end = time.monotonic() + timeout
    while True:
        v = read()
        if v == pytest.approx(want) or time.monotonic() > end:
            return v
        time.sleep(0.01)


def test_a_fader_learned_over_art_net_drives_the_parameter(host, din, sender):
    din.configure({"protocol": "artnet", "universes": [0x10]})
    to = ("127.0.0.1", din.ports["artnet"])
    sender.sendto(artdmx(net=0, subuni=0x10, data=[0] * 16), to)
    time.sleep(0.1)
    host.midi_map.learn(LEVEL)
    sender.sendto(artdmx(net=0, subuni=0x10, data=[0] * 16), to)
    time.sleep(0.1)
    sender.sendto(artdmx(net=0, subuni=0x10, data=[0] * 7 + [60] + [0] * 8), to)
    assert settle(lambda: len(host.midi_map.mappings()), 1) == 1
    assert host.midi_map.mappings()[0]["channel"] == 8
    sender.sendto(artdmx(net=0, subuni=0x10, data=[0] * 7 + [255] + [0] * 8), to)
    assert settle(lambda: level(host), 10) == pytest.approx(10)


def test_sacn_drives_a_mapping_whose_universe_isnt_on_the_panes_list(host, din, sender):
    din.configure({"protocol": "artnet", "universes": [0]})     # the pane listens for Art-Net 0 only
    host.midi_map.set_dmx(LEVEL, protocol="sacn", universe=7, channel=2)
    assert din.ports.get("sacn")                    # its universe is watched, so sACN listens
    names = {o.name for o in din.store.take().offers()}
    assert "dmx/sacn/7/2" not in names              # heard, not offered as a Measurement
    to = ("127.0.0.1", din.ports["sacn"])
    sender.sendto(e131(7, [0, 0]), to)
    time.sleep(0.1)
    sender.sendto(e131(7, [0, 255]), to)
    assert settle(lambda: level(host), 10) == pytest.approx(10)
    din.configure({"universes": []})                # the pane's list emptied: the mapping still hears
    assert din.ports.get("sacn")
    host.midi_map.clear(LEVEL)
    assert not din.ports                            # no mapping, no list: nothing listens


def test_dmx_input_off_leaves_followers_reading(host, din, sender):
    din.configure({"protocol": "artnet", "universes": [0]})
    host.midi_map.set_dmx(LEVEL, protocol="artnet", universe=0, channel=1)
    host.midi_map.dmx_enabled = False
    to = ("127.0.0.1", din.ports["artnet"])
    sender.sendto(artdmx(net=0, subuni=0, data=[0]), to)
    time.sleep(0.1)
    sender.sendto(artdmx(net=0, subuni=0, data=[255]), to)
    assert settle(lambda: din.store.take().value("dmx/artnet/0/1"), 1.0) == 1.0     # what a Follower reads
    time.sleep(0.1)
    assert level(host) == pytest.approx(2)


# --- the page: the badge, the learn button's both kinds, the DMX pane's mappings

def page():
    return page_source.page_text()


def test_the_page_has_a_dmx_badge_and_turns_the_switch_from_the_menu():
    text = page()
    assert '<button id="dmxOffBadge" class="input-off" hidden' in text
    assert 'setHidden($("dmxOffBadge"), sw.dmx !== false);' in text
    assert '$("dmxOffBadge").onclick = () => switchInput("dmx", true);' in text
    assert 'dmx_input: a => switchInput("dmx", a.on),' in text


def test_the_learn_button_shows_every_mapping_its_target_has_and_names_dmx_channels():
    text = page()
    learn = text[text.index('function midiLearn(addr, value = null, label = "MIDI") {'):]
    learn = learn[:learn.index("\n}\n")]
    assert 'all.map(controlName).join(" · ")' in learn          # "CC 7 · Art-Net 0/12"
    assert "DMX console" in learn                               # its title says a fader learns too
    assert 'm.message === "dmx"' in text[text.index("function controlName(m) {"):][:400]


def test_the_dmx_pane_lists_edits_adds_and_clears_mappings():
    text = page()
    pane = text[text.index("const dmxPanel = (() => {"):]
    pane = pane[:pane.index("\n})();\n")]
    assert 'api("/api/midi/dmx", {...who, ...change})' in pane                  # a row's edits
    assert 'api("/api/midi/clear", {...who, kind: "dmx"})' in pane              # a row's ×: DMX only
    assert 'api("/api/midi/dmx", {address, protocol: proto.value' in pane       # the typed row
    assert 'document.activeElement.tagName === "INPUT"' in pane              # never redrawn under typing


# --- the App: typed over HTTP, kept, a mapped universe heard off the pane's list, the switch

def test_the_app_drives_a_mapping_over_art_net_keeps_it_and_switches_dmx_off(tmp_path):
    needs_gl()
    folder = tmp_path / "settings"
    folder.mkdir()
    with open(folder / "last_patch.json", "w", encoding="utf-8") as f:
        json.dump({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]}, f)
    spacing = "/lumensynth/pattern1/spacing"            # 0.001 .. 0.5
    marks = itertools.count()

    def value(app):
        inst = next(i for i in app.json("/api/state")["instances"] if i["id"] == "pattern1")
        return next(p["value"] for p in inst["params"] if p["id"] == "spacing")

    def listening(app):
        """The port the app hears Art-Net on, once its listener is up: it restarts on a thread of
        its own, after a mapping is typed or, at start, once the kept ones are read (#613)."""
        end = time.monotonic() + 20
        while not (status := app.json("/api/dmx")["status"])["listening"].get("artnet") and time.monotonic() < end:
            time.sleep(0.05)
        assert status["listening"].get("artnet"), f"not listening for Art-Net: {status}"
        return status["listening"]["artnet"]

    def taken(app, port, v):
        """Send channel 3 = v, with a mark of its own on channel 5, and wait until the app's monitor
        shows the mark: the packet was taken (#613)."""
        mark = next(marks) % 255 + 1
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(artdmx(net=0, subuni=7, data=[0, 0, v, 0, mark, 0]), ("127.0.0.1", port))
            sent = time.monotonic()
        seen = settle(lambda: app.json("/api/dmx?protocol=artnet&universe=7")["monitor"]["channels"][4], mark, 20)
        assert seen == mark, "the app never took the packet"
        return sent

    def heard(app, port, v):
        """Send channel 3 = v, and wait until the mappings have had it: they run on the receiving
        thread after the packet is taken, so before the next packet is."""
        taken(app, port, v)
        return taken(app, port, v)

    def drive(app, port, base, v):
        """Channel 3 from base to v, the change a mapping applies. A sender quiet for longer than
        dmx.QUIET between the two (a loaded runner) is back from quiet, so its v is only recorded:
        then, and only then, try again."""
        for _ in range(5):
            base_sent = heard(app, port, base)
            before = value(app)
            heard(app, port, v)
            if value(app) != pytest.approx(before) or time.monotonic() - base_sent <= dmx.QUIET:
                break
        return value(app)

    # Port 0: the app binds a free port itself and says which (#613). A port picked here and handed
    # over could be taken in between by another worker's process (a headless Edge's sockets on
    # Windows are exclusive, so the app's bind then fails), and was, on the self-hosted runner.
    a = App(folder, None, "--artnet-port", "0")
    try:
        assert a.json("/api/dmx")["status"]["listening"] == {}              # nothing watched, nothing mapped
        assert a.post("/api/midi/dmx", {"address": spacing, "protocol": "artnet", "universe": 7, "channel": 3}) == {"ok": True}
        port = listening(a)
        assert a.post("/api/midi/dmx", {"address": spacing, "channel": 0})["ok"] is False
        heard(a, port, 0)                               # the first value: recorded
        assert value(a) == pytest.approx(0.02)
        assert drive(a, port, 0, 255) == pytest.approx(0.5)
        line = next(m for m in a.json("/api/state")["midi"]["mappings"] if m["message"] == "dmx")
        assert (line["port"], line["universe"], line["channel"]) == ("artnet", 7, 3)
        assert a.post("/api/settings", {"input_switches": {"dmx": False}})["input_switches"]["dmx"] is False
        heard(a, port, 0)
        assert value(a) == pytest.approx(0.5)           # off: nothing moved
    finally:
        a.close()
    b = App(folder, None, "--artnet-port", "0")
    try:
        assert b.json("/api/state")["input_switches"]["dmx"] is False
        port = listening(b)                             # the kept mapping's universe
        assert b.post("/api/settings", {"input_switches": {"dmx": True}})["ok"]
        heard(b, port, 255)                             # first heard since the start: recorded
        assert drive(b, port, 255, 0) == pytest.approx(0.001)
        assert b.post("/api/midi/clear", {"address": spacing, "kind": "dmx"}) == {"ok": True}
        assert settle(lambda: b.json("/api/dmx")["status"]["listening"], {}, 20) == {}
    finally:
        b.close()


def test_a_mapping_changing_the_universes_heard_leaves_followers_their_values(host, din, sender):
    din.configure({"protocol": "artnet", "universes": [0]})
    to = ("127.0.0.1", din.ports["artnet"])
    sender.sendto(artdmx(net=0, subuni=0, data=[51]), to)
    assert settle(lambda: din.store.take().value("dmx/artnet/0/1"), 0.2) == pytest.approx(0.2)
    host.midi_map.set_dmx(LEVEL, protocol="sacn", universe=9, channel=1)    # the listeners restart
    assert din.ports.get("sacn")
    assert din.store.take().value("dmx/artnet/0/1") == pytest.approx(0.2)   # still there, unchanged packets or not


def test_watch_also_reads_the_latest_universes_whatever_order_calls_land_in(host, din):
    din.configure({"protocol": "artnet", "universes": [0]})
    used = {("sacn", 4)}
    din.watch_also(lambda: used, wait=True)
    assert ("sacn", 4) in din.also
    used = set()                                    # a later change, told before an earlier call ran
    din.watch_also({("sacn", 4)}, wait=False)
    din.watch_also(lambda: used, wait=True)
    time.sleep(0.3)                                 # the earlier call's thread too, whenever it ran
    assert din.also == frozenset()
