"""The global MIDI and OSC input switches (scoobiekw/MagicLumenSynth#580, part 3, as Resolume has):
View > MIDI input and View > OSC input turn mapped input off, for safety and while editing. Off,
incoming messages move nothing; feedback still goes out, MIDI learn still binds, /lumensynth/sync
still answers and the clock sources still take Pulse's beats. The switches are kept in the settings
folder (inputs.json), served in the state so every window's page shows a badge while one is off,
and put on the host at once and at the next start."""
import inspect
import json
import os
import re
import socket
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import standalone_context  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_gamepad import Pad  # noqa: E402
from test_lumensynth_menu import CTX  # noqa: E402
from test_lumensynth_menu import item  # noqa: E402
from test_lumensynth_menu import menu_of  # noqa: E402
from test_lumensynth_midi_feedback import CC  # noqa: E402
from test_lumensynth_midi_feedback import NOTE_ON  # noqa: E402
from test_lumensynth_midi_feedback import Controller  # noqa: E402
from test_lumensynth_midi_feedback import rig  # noqa: E402
from test_lumensynth_osc import Listener  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import app as app_module  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.osc import build_message  # noqa: E402


def page():
    with open(os.path.join(ROOT, "lumensynth", "page.html"), encoding="utf-8") as f:
        return f.read()


# --- settings.py: kept in inputs.json

def test_the_switches_are_kept_and_a_damaged_file_leaves_both_on(tmp_path):
    folder = str(tmp_path)
    assert settings.read_inputs(folder) == settings.DEFAULT_INPUTS == {"midi": True, "osc": True, "dmx": True}
    assert settings.write_inputs(folder, {"midi": False, "osc": True}) == {"midi": False, "osc": True, "dmx": True}
    assert settings.read_inputs(folder) == {"midi": False, "osc": True, "dmx": True}
    assert settings.check_inputs({"osc": False}) == {"midi": True, "osc": False, "dmx": True}     # one left out: on
    for bad in ({"midi": 0}, {"tally": False}, None, "off", {"osc": "off"}):
        with pytest.raises(ValueError):
            settings.check_inputs(bad)
    with open(os.path.join(folder, settings.INPUTS), "w", encoding="utf-8") as f:
        f.write("{not json")
    assert settings.read_inputs(folder) == {"midi": True, "osc": True, "dmx": True}


# --- menu.py: View > MIDI input, OSC input

@pytest.mark.parametrize("window", ["main", "window2"])
def test_view_has_both_switches_checked_while_on_in_every_window(window):
    view = menu_of(menu.build(window, CTX), "View")
    midi, osc = item(view, "MIDI input"), item(view, "OSC input")
    assert (midi["action"], midi["args"], midi["checked"]) == ("midi_input", {"on": False}, True)
    assert (osc["action"], osc["args"], osc["checked"]) == ("osc_input", {"on": False}, True)
    assert "learn still binds" in midi["title"] and "TouchOSC layout" in osc["title"]
    off = menu_of(menu.build(window, {**CTX, "input_switches": {"midi": False, "osc": False}}), "View")
    assert (item(off, "MIDI input")["checked"], item(off, "MIDI input")["args"]) == (False, {"on": True})
    assert (item(off, "OSC input")["checked"], item(off, "OSC input")["args"]) == (False, {"on": True})
    assert {"midi_input", "osc_input"} <= set(menu.ACTIONS)


# --- the page: a badge while off; no learn buttons while learn is hidden

def test_the_page_turns_a_switch_from_the_menu_and_shows_a_badge_while_off():
    text = page()
    assert 'midi_input: a => switchInput("midi", a.on)' in text
    assert 'osc_input: a => switchInput("osc", a.on)' in text
    assert 'api("/api/settings", {input_switches: {[which]: on}})' in text
    assert '<button id="midiOffBadge" class="input-off" hidden' in text
    assert '<button id="oscOffBadge" class="input-off" hidden' in text
    assert "inputBadges(s.input_switches);" in text                 # every poll, so every window
    assert re.search(r"\.input-off \{[^}]*background: var\(--warn\)", text)     # amber, as an armed learn
    assert '$("midiOffBadge").onclick = () => switchInput("midi", true);' in text    # a click turns it on


def test_while_midi_learn_is_hidden_the_page_builds_no_learn_buttons():
    text = page()
    start = text.index("function midiLearn(addr, value = null, label = \"MIDI\") {")
    assert text[start:].split("\n")[1].strip() == "if (!midiLearnShown()) return learnSlot([addr, value, label]);"
    assert 'document.createComment("MIDI learn")' in text           # a placeholder costing no style or layout
    shown = text[text.index("function showMidiLearn(on) {"):]
    assert "if (midiLearnShown()) buildLearnSlots();" in shown[:shown.index("\n}\n")]
    assert "function buildLearnSlots(root = document) {" in text      # the page, or a card coming back (#580)
    assert "document.createTreeWalker(root, NodeFilter.SHOW_COMMENT)" in text      # found in place, no list kept


# --- midimap.py: MIDI input off (the rest needs GL)

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    modules = os.path.join(ROOT, "tests", "lumensynth_modules")
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, modules], folder=str(tmp_path)) as h:
        patch = rig()
        patch["instances"].append({"id": "pads1", "module": "pads"})
        h.load_patch(patch)
        yield h


def level(host):
    return next(i for i in host.patch()["instances"] if i["id"] == "dial1")["params"]["level"]


def test_the_app_sets_the_switches_before_any_input_opens():
    # kept off, input mustn't apply in the moment between the OSC server starting and the switches
    start = inspect.getsource(app_module.App._start_inputs)
    switched = start.index("self._switch_inputs(host)")
    assert start.index("self.osc = OscServer(") < switched < start.index("self.osc.start(")
    assert switched < start.index("RtpMidiServer(") and switched < start.index("GamepadInput(")


def test_midi_off_a_mapped_cc_moves_nothing_and_the_monitor_says_why(host):
    knob = Controller(host)
    host.midi_map.learn("/lumensynth/dial1/level")      # 0 .. 10, linear
    knob.send(CC, 7, 30)
    knob.send(CC, 7, 127)
    assert level(host) == pytest.approx(10)
    host.monitor.read()                                 # watched: it records
    host.midi_map.enabled = False
    knob.sent()
    knob.send(CC, 7, 0)
    assert level(host) == pytest.approx(10)
    assert knob.sent() == [(CC, 7, 127)]                # a motorised fader goes back where the host is
    line = host.monitor.read()["entries"][0]
    assert (line["source"], line["address"], line["ok"], line["why"]) == (
        "MIDI", "/lumensynth/dial1/level", False, "MIDI input is off")
    host.midi_map.enabled = True
    knob.send(CC, 7, 0)
    assert level(host) == pytest.approx(0)


def test_midi_off_feedback_still_goes_out_and_learn_still_binds(host):
    knob = Controller(host)
    host.midi_map.enabled = False
    host.midi_map.learn("/lumensynth/dial1/level")
    knob.send(CC, 7, 30)                                # learn is choosing a mapping: it binds
    assert [m["number"] for m in host.midi_map.mappings()] == [7]
    knob.sent()
    host.apply_control_message("/lumensynth/dial1/level", [5.0])     # from the page, OSC...
    assert knob.sent() == [(CC, 7, 64)]                 # the controller's LEDs and faders still follow
    host.midi_map.learn("/lumensynth/router1/program", value=2)
    knob.send(NOTE_ON, 37, 100)                         # a press binds a value too
    assert len(host.midi_map.mappings()) == 2
    knob.send(NOTE_ON, 37, 100)                         # but pressing it cuts nothing while off
    program = next(i for i in host.patch()["instances"] if i["id"] == "router1")["params"]["program"]
    assert program != 2


def test_midi_off_a_game_controller_moves_nothing_and_back_on_nothing_jumps(host):
    pad = Pad(host)
    host.midi_map.learn("/lumensynth/dial1/level")
    pad.move(left_x=0.9)                                # binds it
    pad.move(left_x=1.0)
    assert level(host) == pytest.approx(10)
    host.midi_map.enabled = False
    pad.move(left_x=-1.0)
    assert level(host) == pytest.approx(10)
    host.midi_map.learn("/lumensynth/pads1/now")
    pad.press("a")                                      # learn binds a button while off
    assert any(m.get("control") == "a" for m in host.midi_map.mappings())
    host.midi_map.enabled = True
    pad.move(left_x=-0.95)                              # the stick was moved while off: its first read
    assert level(host) == pytest.approx(10)             # back on only says where it is
    pad.move(left_x=-1.0)
    assert level(host) == pytest.approx(0)


# --- osc.py: OSC input off

def test_osc_off_control_messages_move_nothing_but_sync_and_the_clock_still_work(host):
    ctl = Listener()
    fb = OscFeedback(host, port=ctl.port)
    try:
        server = OscServer(host, fb)
        assert server.handle("/lumensynth/dial1/level", [2.0], "127.0.0.1")
        ctl.received()
        host.monitor.read()
        server.enabled = False
        got = server.handle_many([("/lumensynth/dial1/level", [7.0], "127.0.0.1"),
                                  ("/lumensynth/dial1/level/norm", [1.0], "127.0.0.1"),
                                  ("/lumensynth/tap", [], "127.0.0.1"),
                                  ("/beat", [1], "127.0.0.1")])
        assert got[:3] == [False, False, False]
        assert level(host) == pytest.approx(2)
        # the fader the hand moved is sent the host's value back, so it doesn't show 7
        assert ("/lumensynth/dial1/level", [pytest.approx(2.0)]) in ctl.received()
        lines = {e["address"]: (e["ok"], e["why"]) for e in host.monitor.read()["entries"]}
        assert lines["/lumensynth/dial1/level"] == lines["/lumensynth/tap"] == (False, "OSC input is off")
        assert lines["/beat"] == (True, "")
        assert got[3] is True                           # Pulse's beat: the clock still takes it
        # /lumensynth/sync still answers: TouchOSC asks for every value as it connects
        assert server.handle("/lumensynth/sync", [], "127.0.0.1")
        assert ("/lumensynth/dial1/level", [pytest.approx(2.0)]) in ctl.received()
        # and feedback still goes out for a change made elsewhere (the page)
        host.apply_control_message("/lumensynth/dial1/level", [4.0])
        fb.tick()
        assert ("/lumensynth/dial1/level", [pytest.approx(4.0)]) in ctl.received()
        server.enabled = True
        assert server.handle("/lumensynth/dial1/level", [7.0], "127.0.0.1")
        assert level(host) == pytest.approx(7)
    finally:
        fb.close()
        ctl.close()


# --- the App: kept, served, put on the host at once and at the next start

def send_osc(port, address, *args):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(build_message(address, *args), ("127.0.0.1", port))


def wait_level(app, want, timeout=5.0):
    """pattern1's spacing in the state once it is `want`, else what it is after `timeout`."""
    end = time.monotonic() + timeout
    while True:
        got = app.json("/api/state")
        inst = next(i for i in got["instances"] if i["id"] == "pattern1")
        v = next(p["value"] for p in inst["params"] if p["id"] == "spacing")
        if v == pytest.approx(want) or time.monotonic() > end:
            return v
        time.sleep(0.1)


def test_the_app_keeps_the_switches_puts_them_on_the_host_and_reads_them_at_the_next_start(tmp_path):
    needs_gl()
    folder = tmp_path / "settings"
    folder.mkdir()
    with open(folder / "last_patch.json", "w", encoding="utf-8") as f:
        json.dump({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]}, f)
    a = App(folder)
    try:
        assert a.json("/api/state")["input_switches"] == {"midi": True, "osc": True, "dmx": True}
        assert a.json("/api/settings")["input_switches"] == {"midi": True, "osc": True, "dmx": True}
        send_osc(a.osc_port, "/lumensynth/pattern1/spacing", 0.05)
        assert wait_level(a, 0.05) == pytest.approx(0.05)
        got = a.post("/api/settings", {"input_switches": {"osc": False}})
        assert got == {"ok": True, "input_switches": {"midi": True, "osc": False, "dmx": True}}    # MIDI left as it was
        assert a.json("/api/state")["input_switches"] == {"midi": True, "osc": False, "dmx": True}     # every window's badge
        view = next(m["items"] for m in a.json("/api/menu?window=main")["menus"] if m["id"] == "view")
        assert next(i for i in view if i.get("label") == "OSC input")["checked"] is False
        send_osc(a.osc_port, "/lumensynth/pattern1/spacing", 0.08)
        assert wait_level(a, 0.08, timeout=1.5) == pytest.approx(0.05)    # at once: nothing moved
        refused = a.post("/api/settings", {"input_switches": {"osc": "off"}})
        assert refused["ok"] is False and refused["field"] == "input_switches"
        assert a.post("/api/settings", {"input_switches": {"midi": False}})["ok"]
    finally:
        a.close()
    assert settings.read_inputs(str(folder)) == {"midi": False, "osc": False, "dmx": True}
    b = App(folder)
    try:
        assert b.json("/api/state")["input_switches"] == {"midi": False, "osc": False, "dmx": True}
        send_osc(b.osc_port, "/lumensynth/pattern1/spacing", 0.08)
        assert wait_level(b, 0.08, timeout=1.5) != pytest.approx(0.08)    # off from the start
        b.post("/api/settings", {"input_switches": {"osc": True, "midi": True}})
        send_osc(b.osc_port, "/lumensynth/pattern1/spacing", 0.08)
        assert wait_level(b, 0.08) == pytest.approx(0.08)
    finally:
        b.close()
