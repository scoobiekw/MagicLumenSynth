"""MagicLumenSynth's OSC (#52): a real headless Host behind the OSC server and its feedback, with
local UDP sockets playing the controller. In on 9010, feedback out on 9011."""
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
from lumensynth import feedback as feedback_module  # noqa: E402
from lumensynth.feedback import FEEDBACK_PORT  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from lumensynth.osc import MAX_PACKET  # noqa: E402
from lumensynth.osc import OSC_PORT  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.osc import build_bundles  # noqa: E402
from lumensynth.osc import build_message  # noqa: E402
from lumensynth.osc import parse_packet  # noqa: E402


class Listener:
    """A UDP socket on 127.0.0.1 standing in for a controller's feedback port."""

    def __init__(self, port=0):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", port))
        self.port = self.sock.getsockname()[1]

    def received(self, timeout=0.3):
        """Every (address, args) that arrived, in order, until the socket goes quiet."""
        out = []
        self.sock.settimeout(timeout)
        while True:
            try:
                data, _ = self.sock.recvfrom(65536)
            except socket.timeout:
                return out
            out.extend(parse_packet(data))

    def close(self):
        self.sock.close()


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]})
        yield h


@pytest.fixture
def ctl():
    c = Listener()
    yield c
    c.close()


@pytest.fixture
def rig(host, ctl):
    """The OSC server and feedback, feeding back to the controller's port (not 9011) so tests
    run beside anything else."""
    fb = OscFeedback(host, port=ctl.port)
    yield OscServer(host, fb), fb
    fb.close()


def values(msgs):
    return dict((a, v) for a, v in msgs)


def in_use(port):
    """Whether something on this computer (MagicLumenSynth itself, on a developer's machine or the
    self-hosted CI runner) already has UDP `port`."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.bind(("0.0.0.0", port))
        return False
    except OSError:
        return True
    finally:
        probe.close()


def test_a_change_over_udp_on_9010_comes_back_as_feedback_on_9011(host):
    busy = [p for p in (OSC_PORT, FEEDBACK_PORT) if in_use(p)]
    if busy:
        pytest.skip(f"UDP {busy} in use here (MagicLumenSynth running?): the default ports can't be tested")
    listener = Listener(FEEDBACK_PORT)
    fb = OscFeedback(host)
    server = OscServer(host, fb)
    try:
        assert server.start(), server.error
        assert server.port == OSC_PORT == 9010
        controller = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        controller.sendto(build_message("/lumensynth/pattern1/spacing", 0.05), ("127.0.0.1", 9010))
        got = values(listener.received(timeout=1.0))
        controller.close()
    finally:
        server.stop()
        fb.close()
        listener.close()
    assert got["/lumensynth/pattern1/spacing"] == [pytest.approx(0.05)]
    # what it did, not the server's log: a tablet on this network may be sending to 9010 too
    # (TouchOSC's /measure), and its messages fill the log
    assert dict(host.controls())["/lumensynth/pattern1/spacing"] == [pytest.approx(0.05)]


def test_feedback_sends_only_what_changed_with_its_norm(rig, host, ctl):
    _, fb = rig
    fb.configure(host="127.0.0.1")
    fb.sync()
    ctl.received()
    host.apply_control_message("/lumensynth/pattern1/zoom/norm", [0.25])    # log 0.1..10
    assert ctl.received() == [("/lumensynth/pattern1/zoom", [pytest.approx(0.1 * 100 ** 0.25)]),
                              ("/lumensynth/pattern1/zoom/norm", [pytest.approx(0.25)])]


def test_a_controller_is_sent_what_an_output_shows_when_its_pick_is_refused(ctx, ctl):
    """A row that lists a Source the Matrix's Filter leaves out has moved to it by the time the Matrix
    refuses: the controller is sent what the output shows, though that never changed (#941)."""
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch({"format": 1, "instances": [
            *({"id": f"p{n}", "module": "pattern"} for n in (1, 2)),
            {"id": "m", "module": "matrix", "params": {"output1": 1, "quantize": "immediate"}, "filter": {"output1": [2]}}],
            "wires": [{"from": [f"p{n}", "picture"], "to": ["m", f"input{n}"]} for n in (1, 2)]})
        fb = OscFeedback(h, port=ctl.port)
        try:
            server = OscServer(h, fb)
            server.handle("/lumensynth/m/output2", [2], sender="127.0.0.1")      # first contact: a full sync
            assert values(ctl.received())["/lumensynth/m/output1"] == [1]
            assert not server.handle("/lumensynth/m/output1", [2], sender="127.0.0.1")
            got = values(ctl.received())
            assert got["/lumensynth/m/output1"] == [1] and got["/lumensynth/m/output1/norm"] == [1 / 64]
            assert got["/lumensynth/m/output1/offered"] == [1]          # (with what it may pick)
            assert all(a.startswith("/lumensynth/m/output1") for a in got)      # and nothing of the rest
        finally:
            fb.close()


def test_a_controller_isnt_sent_back_what_it_just_set_but_gets_other_changes(rig, host, ctl):
    server, _ = rig
    server.handle("/lumensynth/pattern1/opacity", [0.5], sender="127.0.0.1")     # first contact: a full sync
    assert values(ctl.received())["/lumensynth/pattern1/opacity"] == [0.5]
    server.handle("/lumensynth/pattern1/angle/norm", [0.75], sender="127.0.0.1")
    assert ctl.received() == []                                                  # its own value, not echoed
    host.apply_control_message("/lumensynth/pattern1/angle", [10.0])             # set elsewhere
    assert values(ctl.received()) == {"/lumensynth/pattern1/angle": [10.0],
                                      "/lumensynth/pattern1/angle/norm": [pytest.approx(190 / 360)]}


def test_sync_resends_every_value(rig, ctl):
    server, _ = rig
    server.handle("/lumensynth/sync", [], sender="127.0.0.1")
    got = values(ctl.received())
    assert got["/lumensynth/pattern1/pattern"] == ["lines"]
    assert got["/lumensynth/pattern1/color"] == ["#ffffff"]
    assert got["/lumensynth/pattern1/spin/norm"] == [pytest.approx(0.5)]


def test_bundles_split_at_the_packet_size_and_keep_every_message_in_order():
    msgs = [(f"/lumensynth/i{n}/weight/norm", [n / 1000]) for n in range(500)] + [("/lumensynth/x/label", ["y" * 3000])]
    bundles = build_bundles(msgs)
    assert len(bundles) > 1 and all(len(b) <= MAX_PACKET for b in bundles[:-1])
    assert len(bundles[-1]) > MAX_PACKET                      # a message bigger than a packet goes alone
    assert [a for b in bundles for a, _ in parse_packet(b)] == [a for a, _ in msgs]
    assert build_bundles([]) == []


def test_a_sync_of_a_patch_too_big_for_one_packet_arrives_whole(ctx, ctl):
    """A shared TouchOSC page asks for every value on each tab picked: with a big patch (3,733 values,
    186 KB) one bundle was more than UDP carries, nothing was sent, and the page kept the last tab's
    values. It goes as many bundles, each within a packet."""
    instances = [{"id": f"pattern{n}", "module": "pattern"} for n in range(60)]
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch({"format": 1, "instances": instances})
        ctl.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)     # this test reads after the burst
        fb = OscFeedback(h, port=ctl.port)
        try:
            server = OscServer(h, fb)
            server.handle("/lumensynth/sync", [], sender="127.0.0.1")
            packets = []
            ctl.sock.settimeout(0.5)
            while True:
                try:
                    packets.append(ctl.sock.recvfrom(65536)[0])
                except socket.timeout:
                    break
        finally:
            fb.close()
        everything = h.controls()
    assert len(packets) > 1 and all(len(p) <= MAX_PACKET for p in packets)
    got = values(m for p in packets for m in parse_packet(p))
    assert set(got) == {a for a, _ in everything} and got["/lumensynth/pattern59/pattern"] == ["lines"]


def test_a_sync_naming_instances_sends_theirs_alone_in_the_order_asked(ctx, ctl):
    """A TouchOSC tab asks for the instances it shows (/lumensynth/sync <id> ...): their values
    alone, the first id's first, so the section on screen fills from the first packet; a
    controller's first contact still gets every value."""
    instances = [{"id": f"pattern{n}", "module": "pattern"} for n in range(3)]
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch({"format": 1, "instances": instances})
        fb = OscFeedback(h, port=ctl.port)
        try:
            server = OscServer(h, fb)
            server.handle("/lumensynth/sync", ["pattern2", "pattern0"], sender="127.0.0.1")
            first = ctl.received()                  # first contact: everything
            server.handle("/lumensynth/sync", ["pattern2", "pattern0"], sender="127.0.0.1")
            later = ctl.received()
            server.handle("/lumensynth/sync", [1.0], sender="127.0.0.1")       # a button's press: no id
            pressed = ctl.received()
            server.handle("/lumensynth/sync", ["nothing_here"], sender="127.0.0.1")
            unknown = ctl.received()
        finally:
            fb.close()
    assert any(a.startswith("/lumensynth/pattern1/") for a, _ in first)
    assert any(a.startswith("/lumensynth/pattern1/") for a, _ in pressed)     # every value, as before
    assert any(a.startswith("/lumensynth/pattern1/") for a, _ in unknown)
    named = [a.split("/")[2] for a, _ in later]
    assert set(named) == {"pattern2", "pattern0"} and named == sorted(named, key=["pattern2", "pattern0"].index)


def test_renaming_an_instance_moves_its_feedback_address(rig, host, ctl):
    _, fb = rig
    fb.configure(host="127.0.0.1")
    fb.sync()
    ctl.received()
    host.rename_instance("pattern1", "left")
    host.apply_control_message("/lumensynth/left/weight", [0.25])
    got = values(ctl.received())
    assert got["/lumensynth/left/weight"] == [0.25]
    assert not any(a.startswith("/lumensynth/pattern1/") for a in got)


def test_rapid_changes_coalesce_and_the_latest_wins(rig, host, ctl):
    _, fb = rig
    fb.configure(host="127.0.0.1")
    fb.sync()
    ctl.received()
    with fb.worker.held():              # four changes faster than one batch's turn, however busy the
        for v in (0.1, 0.2, 0.3, 0.4):  # machine: unheld, a loaded runner's worker woke between
            host.apply_control_message("/lumensynth/pattern1/weight", [v])     # them (#644)
    got = ctl.received()
    weights = [v[0] for a, v in got if a == "/lumensynth/pattern1/weight"]
    assert weights == [pytest.approx(0.4)]          # merged into one value: the latest


def test_modulated_values_go_out_as_they_move_at_most_about_30_times_a_second(rig, host, ctl):
    _, fb = rig
    fb.configure(host="127.0.0.1")
    fb.sync()
    ctl.received()
    host.apply_control_message("/lumensynth/pattern1/angle/mod/depth", [0.5])      # a sine on the beat
    assert values(ctl.received())["/lumensynth/pattern1/angle/mod/depth"] == [0.5]
    start, n = time.monotonic(), 0
    while n < 60 or time.monotonic() - start < 0.5:             # at least 60 frames over at least 0.5 s
        n += 1                                                  # (a coarse sleep, as on macOS runners,
        host.set_time(n / 120)                                  # stretches the time, not the frame count)
        fb.tick()                                               # each frame (the app calls it)
        time.sleep(1 / 120)
    seconds = time.monotonic() - start
    angles = [v[0] for a, v in ctl.received() if a == "/lumensynth/pattern1/angle"]
    assert 5 <= len(angles) <= seconds * 30 + 2
    assert len(set(angles)) >= 5 and max(map(abs, angles)) > 10       # it moves


def test_a_modulator_set_over_osc_isnt_echoed_to_the_controller_that_set_it(rig, host, ctl):
    server, _ = rig
    server.handle("/lumensynth/pattern1/opacity", [0.5], sender="127.0.0.1")     # first contact: a full sync
    ctl.received()
    server.handle("/lumensynth/pattern1/angle/mod/depth/norm", [0.75], sender="127.0.0.1")
    got = values(ctl.received())
    assert "/lumensynth/pattern1/angle/mod/depth" not in got
    assert got["/lumensynth/pattern1/angle/mod/shape"] == ["sine"]                # its other settings, new


def test_a_modulators_min_and_max_are_set_over_osc_and_fed_back(rig, host, ctl):
    server, fb = rig
    server.handle("/lumensynth/pattern1/opacity", [0.5], sender="127.0.0.1")     # first contact: a full sync
    ctl.received()
    server.handle("/lumensynth/pattern1/angle/mod/min", [0.25], sender="127.0.0.1")
    server.handle("/lumensynth/pattern1/angle/mod/max/norm", [0.75], sender="127.0.0.1")
    assert {k: v for k, v in host.patch()["instances"][0]["mods"]["angle"].items() if k in ("min", "max")} == {
        "min": 0.25, "max": 0.75}
    host.apply_control_message("/lumensynth/pattern1/angle/mod/max", [0.5])        # from elsewhere: fed back
    fb.tick()
    got = values(ctl.received())
    assert got["/lumensynth/pattern1/angle/mod/max"] == [0.5]
    host.apply_control_message("/lumensynth/pattern1/angle/mod/min", [0.0])        # the default still goes out
    fb.tick()
    assert values(ctl.received())["/lumensynth/pattern1/angle/mod/min"] == [0.0]


def test_unknown_addresses_are_logged_and_send_nothing(rig, host, ctl, caplog):
    server, fb = rig
    fb.configure(host="127.0.0.1")
    fb.sync()
    ctl.received()
    assert not server.handle("/lumensynth/nobody/spacing", [0.1])
    assert "/lumensynth/nobody/spacing" in caplog.text
    assert ctl.received() == []


def test_a_value_sent_to_now_lands_unglided_and_isnt_echoed_to_its_sender(rig, host, ctl):
    """#328: a timeline's automation goes to /now (and /norm/now); feedback treats it as the
    value's own address."""
    server, _ = rig
    server.handle("/lumensynth/pattern1/opacity", [0.5], sender="127.0.0.1")     # first contact: a full sync
    ctl.received()
    assert server.handle("/lumensynth/pattern1/opacity/norm/now", [0.25], sender="127.0.0.1")
    assert ctl.received() == []
    host.run_frame()
    inst = host.graph.instances["pattern1"]
    assert inst.values.current(inst.manifest.parameter("opacity")) == pytest.approx(0.25)    # no glide


def test_feedback_goes_to_every_recent_controller_not_only_the_last(host):
    # scoobiekw/MagicLumenSynth#398: TouchOSC and Chataigne at once both follow the host
    fb = OscFeedback(host)
    sent = []
    fb._deliver = lambda ips, msgs: sent.extend((ip, dict(msgs)) for ip in ips)      # instead of UDP
    try:
        fb.seen("10.0.0.2")                                   # a tablet, then a laptop
        fb.seen("10.0.0.3")
        assert fb.targets() == ["10.0.0.2", "10.0.0.3"]
        assert fb.wait_sent()
        sent.clear()
        host.apply_control_message("/lumensynth/pattern1/angle", [33.0])
        assert fb.wait_sent()
        got = {ip for ip, msgs in sent if msgs.get("/lumensynth/pattern1/angle") == [33.0]}
        assert got == {"10.0.0.2", "10.0.0.3"}
        for n in range(10, 10 + feedback_module.MAX_SENDERS):  # more controllers than it keeps
            fb.seen(f"10.0.1.{n}")
        assert "10.0.0.2" not in fb.targets() and len(fb.targets()) == feedback_module.MAX_SENDERS
        assert fb.wait_sent()
        sent.clear()
        fb.seen("10.0.0.2")                                   # back: every value again
        assert fb.wait_sent()
        assert sent and sent[-1][0] == "10.0.0.2" and "/lumensynth/pattern1/angle" in sent[-1][1]
    finally:
        fb.close()


def test_moving_controls_are_the_controls_that_move_with_no_edit(host):
    """Host.moving_controls: a modulated parameter's entries, the tallies and the tempo, with
    their values as controls() has them; an unmodulated parameter isn't among them."""
    host.apply_control_message("/lumensynth/pattern1/angle/mod/depth", [0.5])
    host.set_time(0.3)
    everything, moving = dict(host.controls()), dict(host.moving_controls())
    assert all(everything[a] == v for a, v in moving.items())
    assert {"/lumensynth/pattern1/angle", "/lumensynth/pattern1/angle/norm", "/lumensynth/pattern1/angle/mod/depth",
            "/lumensynth/pattern1/tally", "/lumensynth/bpm"} <= set(moving)
    assert "/lumensynth/pattern1/spacing" in everything and "/lumensynth/pattern1/spacing" not in moving
    assert len(moving) < len(everything) / 2


def test_a_tick_lists_only_the_moving_values_but_every_value_each_second(rig, host, ctl, monkeypatch):
    """Listing every value at each tick cost a big patch's frames several ms, 30 times a second,
    while a controller was connected: a tick lists Host.moving_controls, and every value only
    once each FULL_EVERY (what changes with no edit and isn't among them still goes out)."""
    _, fb = rig
    fb.configure(host="127.0.0.1")
    fb.sync()
    ctl.received()
    calls = []
    real = host.controls
    monkeypatch.setattr(host, "controls", lambda **kw: calls.append(1) or real(**kw))
    now = [time.monotonic() + 10]
    monkeypatch.setattr(feedback_module.time, "monotonic", lambda: now[0])
    for _ in range(30):                                         # a second's ticks
        now[0] += 1 / 30
        fb.tick()
        assert fb.wait_sent()
    assert len(calls) == 1                                      # the first: every value, once
    now[0] += feedback_module.FULL_EVERY
    fb.tick()
    assert fb.wait_sent()
    assert len(calls) == 2
    ctl.received()
    host.apply_control_message("/lumensynth/pattern1/angle/mod/depth", [0.5])      # a sine on the beat
    assert fb.wait_sent()
    ctl.received()
    for n in range(1, 6):                                       # the ticks between: the moving values go
        host.set_time(n / 4)
        now[0] += 1 / 30
        fb.tick()
        assert fb.wait_sent()
    assert len(calls) == 3                                      # (the edit listed everything)
    angles = [v for a, v in ctl.received() if a == "/lumensynth/pattern1/angle"]
    assert len(angles) >= 4
