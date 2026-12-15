"""The OSC monitor (MagicLumenSynth#145): a pane listing the latest OSC messages and MIDI- and
controller-mapped controls, each marked applied or ignored with the host's reason, leaving out the
page's own edits. The host keeps them in a bounded ring (messages.ControlMonitor) only while the
pane asks for them, so a closed pane costs nothing."""
import os
import socket
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402
from test_lumensynth_gamepad import Pad  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import layout as layout_module  # noqa: E402
from lumensynth import menu as menu_module  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.messages import ControlMonitor  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.osc import build_message  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
RIG = {"format": 1, "instances": [{"id": "dial1", "module": "dial"}, {"id": "pads1", "module": "pads"}]}
LEVEL = "/lumensynth/dial1/level"
CC = 0xB0


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


# ------------------------------------------------------------ the ring
def test_nothing_is_kept_until_the_pane_asks():
    now = Clock()
    m = ControlMonitor(now=now)
    m.record("OSC", "/lumensynth/pattern1/spacing", [0.1], True, "", sender="10.0.0.2")
    assert not m.watched()
    assert m.read()["entries"] == []                     # the first read starts it
    assert m.watched()
    m.record("OSC", "/lumensynth/pattern1/spacing", [0.1], True, "", sender="10.0.0.2")
    assert len(m.read()["entries"]) == 1


def test_it_stops_keeping_them_once_the_pane_stops_asking():
    now = Clock()
    m = ControlMonitor(now=now)
    m.read()
    now.t += ControlMonitor.WATCH_SECONDS + 0.1
    assert not m.watched()
    m.record("MIDI", "/lumensynth/dial1/level/norm", [0.5], True, "")
    assert m.read()["entries"] == []


def test_entries_come_newest_first_with_whether_each_applied_and_why_not():
    m = ControlMonitor(now=Clock())
    m.read()
    m.record("OSC", "/lumensynth/pattern1/spacing", [0.05], True, "", sender="10.0.0.2")
    m.record("OSC", "/lumensynth/nobody/here", [1], False, "unknown address", sender="10.0.0.2")
    first, second = m.read()["entries"]
    assert first["address"] == "/lumensynth/nobody/here" and first["ok"] is False
    assert first["why"] == "unknown address" and first["source"] == "OSC" and first["from"] == "10.0.0.2"
    assert second["address"] == "/lumensynth/pattern1/spacing" and second["ok"] is True
    assert second["args"] == [0.05] and second["count"] == 1


def test_a_stream_to_one_address_is_one_line_with_its_latest_value_and_count():
    now = Clock()
    m = ControlMonitor(now=now)
    m.read()
    for n in range(50):
        m.record("OSC", "/lumensynth/pattern1/spacing", [n / 100], True, "", sender="10.0.0.2")
        m.record("OSC", "/lumensynth/pattern1/angle", [n], True, "", sender="10.0.0.2")
        now.t += 0.01
    entries = m.read()["entries"]
    assert [e["address"] for e in entries] == ["/lumensynth/pattern1/angle", "/lumensynth/pattern1/spacing"]
    assert entries[1]["args"] == [0.49] and entries[1]["count"] == 50


def test_the_ring_is_bounded():
    m = ControlMonitor(now=Clock())
    m.read()
    for n in range(ControlMonitor.SIZE + 20):
        m.record("OSC", f"/lumensynth/x/p{n}", [], False, "unknown address")
    entries = m.read()["entries"]
    assert len(entries) == ControlMonitor.SIZE
    assert entries[0]["address"] == f"/lumensynth/x/p{ControlMonitor.SIZE + 19}"


def test_a_read_with_the_last_revision_says_nothing_changed():
    m = ControlMonitor(now=Clock())
    rev = m.read()["rev"]
    assert m.read(rev) == {"rev": rev, "same": True}
    m.record("OSC", "/lumensynth/x/y", [], False, "unknown address")
    assert len(m.read(rev)["entries"]) == 1


def test_clear_empties_it():
    m = ControlMonitor(now=Clock())
    m.read()
    m.record("OSC", "/lumensynth/x/y", [], False, "unknown address")
    m.clear()
    assert m.read()["entries"] == []


def test_arguments_are_sent_short_and_as_json():
    m = ControlMonitor(now=Clock())
    m.read()
    m.record("OSC", "/lumensynth/x/y", [b"\x01" * 60000, 3, "a", True, "z" * 500, float("nan")], False, "unknown address")
    blob, n, a, yes, long, nan = m.read()["entries"][0]["args"]
    assert (blob, n, a, yes, nan) == ("<blob 60000 bytes>", 3, "a", True, "nan")
    assert len(long) == 81 and long.endswith("…")


# ------------------------------------------------------------ the pane and its menu item
def test_the_pane_is_one_of_every_patchs_and_starts_hidden():
    assert "monitor" in layout_module.FIXED and layout_module.PANE_NAMES["monitor"] == "OSC monitor"
    lay = layout_module.default(layout_module.panes_for([]))
    assert "monitor" in layout_module.hidden(lay)


def test_view_has_an_osc_monitor_item_that_shows_the_pane():
    view = next(m for m in menu_module.build("main", {})["menus"] if m["label"] == "View")
    item = next(i for i in view["items"] if i.get("label") == "OSC monitor")
    assert item["action"] == "show_pane" and item["args"] == {"pane": "monitor", "show": True}


# ------------------------------------------------------------ through the host
@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as h:
        h.load_patch(RIG)
        h.monitor.read()                                # the pane is open
        yield h


def test_the_pages_own_edits_are_left_out(host):
    assert host.apply_control_message(LEVEL, [3])
    assert not host.apply_control_message("/lumensynth/nobody/here", [1])
    assert host.monitor.read()["entries"] == []


def test_osc_messages_are_listed_with_their_sender(host):
    server = OscServer(host)
    assert server.handle_many([(LEVEL, [3], "10.0.0.2"), ("/lumensynth/nobody/here", [1], "10.0.0.2")]) == [True, False]
    bad, good = host.monitor.read()["entries"]
    assert (good["source"], good["from"], good["address"], good["ok"]) == ("OSC", "10.0.0.2", LEVEL, True)
    assert (bad["ok"], bad["why"]) == (False, "unknown address")


def test_a_value_the_parameter_cant_take_is_ignored_with_the_hosts_reason(host):
    OscServer(host).handle(LEVEL, ["loud"], "10.0.0.2")
    (e,) = host.monitor.read()["entries"]
    assert e["ok"] is False and e["why"] and e["why"] != "unknown address"


def test_a_batch_the_host_failed_on_is_listed_as_ignored_with_the_error(host, monkeypatch):
    def broken(messages, *via):
        raise RuntimeError("a bug")

    monkeypatch.setattr(host, "apply_control_messages", broken)
    server = OscServer(host)
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    port = rx.getsockname()[1]
    rx.close()
    assert server.start(port), server.error
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        tx.sendto(build_message(LEVEL, 3.0), ("127.0.0.1", port))
        deadline, entries = time.monotonic() + 5, []
        while not entries and time.monotonic() < deadline:
            time.sleep(0.02)
            entries = host.monitor.read()["entries"]
    finally:
        tx.close()
        server.stop()
    (e,) = entries
    assert (e["address"], e["ok"], e["why"]) == (LEVEL, False, "error: a bug")


def test_a_mapped_midi_control_is_listed(host):
    host.midi_map.learn(LEVEL)
    host.midi_map.message("usb_midi", CC | 0, 7, 64)        # learns it
    host.midi_map.message("usb_midi", CC | 0, 7, 127)       # sets it
    (e,) = host.monitor.read()["entries"]
    assert (e["source"], e["from"], e["address"], e["ok"]) == ("MIDI", "usb_midi", LEVEL + "/norm", True)
    assert e["args"] == [pytest.approx(1.0)]


def test_a_mapped_controller_axis_is_listed(host):
    pad = Pad(host)
    host.midi_map.learn(LEVEL)
    pad.move(left_x=0.9)                                    # learns it
    pad.move(left_x=1.0)                                    # sets it
    (e,) = host.monitor.read()["entries"]
    assert (e["source"], e["address"], e["ok"]) == ("Controller", LEVEL + "/norm", True)


# ------------------------------------------------------------ a real OSC send to a running app
def test_a_known_and_an_unknown_address_sent_over_osc_show_in_the_monitor(tmp_path):
    needs_gl()
    app = App(tmp_path / "settings")
    controller = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        assert app.json("/api/monitor")["entries"] == []    # the pane opens: nothing yet
        assert app.control("/lumensynth/nobody/else", 1)["ok"] is False      # the page's: left out
        known = next(i["id"] for i in app.json("/api/state")["instances"] if i["module_id"] == "pattern")
        controller.sendto(build_message(f"/lumensynth/{known}/spacing", 0.05), ("127.0.0.1", app.osc_port))
        controller.sendto(build_message("/lumensynth/nobody/here", 1.0), ("127.0.0.1", app.osc_port))
        deadline, entries = time.monotonic() + 10, []
        while len(entries) < 2 and time.monotonic() < deadline:
            entries = [e for e in app.json("/api/monitor")["entries"] if e["source"] == "OSC"]
            time.sleep(0.05)
        got = {e["address"]: e for e in entries}
        assert got[f"/lumensynth/{known}/spacing"]["ok"] is True
        assert got["/lumensynth/nobody/here"]["ok"] is False
        assert got["/lumensynth/nobody/here"]["why"] == "unknown address"
        assert "/lumensynth/nobody/else" not in got
        assert app.post("/api/monitor", {"clear": True})["ok"]
        assert app.json("/api/monitor")["entries"] == []
    finally:
        controller.close()
        app.close()
