"""The TouchOSC layout served to TouchOSC (scoobiekw/MagicLumenSynth#583, touchosc_serve.py): ZMTP
3 with NULL security, the iPad asking "lx" "17" about once a second, the server answering the
whole layout ("s") the first time, then an update ("u") of each control that changed, then "h".
A TouchOSC is played here by touchosc_serve.Connection as a DEALER, over loopback."""
import os
import socket
import struct
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import advertise  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_serve as serve  # noqa: E402
from lumensynth import touchosc_wire as wire  # noqa: E402
from lumensynth.app import App as InProcess  # noqa: E402


def label(ident, text, x=0):
    return (f"<node ID='{ident}' type='LABEL'><properties>"
            f"<property type='s'><key>name</key><value>{ident}</value></property>"
            f"<property type='r'><key>frame</key><value><x>{x}</x><y>0</y><w>10</w><h>10</h></value></property>"
            "<property type='b'><key>background</key><value>0</value></property>"
            "<property type='c'><key>color</key><value><r>1</r><g>1</g><b>1</b><a>1</a></value></property>"
            "<property type='b'><key>interactive</key><value>0</value></property>"
            "<property type='i'><key>textSize</key><value>14</value></property></properties>"
            f"<values><value><key>text</key><locked>0</locked><lockedDefaultCurrent>0</lockedDefaultCurrent>"
            f"<default>{text}</default><defaultPull>0</defaultPull></value></values><messages/></node>")


def layout(*labels):
    return ("<lexml version='3'><node ID='root' type='GROUP'><properties>"
            "<property type='s'><key>name</key><value>root</value></property>"
            "<property type='r'><key>frame</key><value><x>0</x><y>0</y><w>100</w><h>100</h></value></property>"
            "<property type='b'><key>background</key><value>1</value></property></properties>"
            f"<values/><messages/><children>{''.join(labels)}</children></node></lexml>")


class Layout:
    """What the server serves: `xml`, made again as `sig` changes."""

    def __init__(self, xml):
        self.xml, self.sig, self.made = xml, 0, 0

    def make(self):
        self.made += 1
        return self.xml

    def set(self, xml):
        self.xml, self.sig = xml, self.sig + 1


@pytest.fixture
def served():
    lay = Layout(layout(label("a", "One"), label("b", "Two")))
    server = serve.TouchOscServer(lay.make, lambda: lay.sig, poll=0.02)
    assert server.start(0, "127.0.0.1"), server.error
    yield server, lay
    server.close()


def ipad(server):
    sock = socket.create_connection(("127.0.0.1", server.port), timeout=5)
    conn = serve.Connection(sock, b"DEALER", as_server=False)
    conn.handshake()
    return conn


def ask(conn):
    """One request, and the bodies answered up to and with "h"."""
    conn.send(b"lx", b"17")
    bodies = []
    while True:
        parts = conn.read_message()
        assert parts[:2] == [b"lx", b"17"]
        bodies.append(parts[2])
        if parts[2] == b"h":
            return bodies


def until(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def test_the_first_request_gets_the_whole_layout_then_h_and_then_only_h(served):
    server, lay = served
    conn = ipad(server)
    first = ask(conn)
    assert [b[:1] for b in first] == [b"s", b"h"]
    doc = wire.unpack(first[0][1:])
    assert doc[:2] == ["lx", 5] and [c[0] for c in doc[2][5]] == ["a", "b"]
    assert ask(conn) == [b"h"]
    assert until(lambda: server.status()["clients"])
    conn.close()
    assert until(lambda: not server.status()["clients"])


def test_a_label_renamed_goes_as_an_update_of_that_label_alone(served):
    server, lay = served
    conn = ipad(server)
    ask(conn)
    lay.set(layout(label("a", "One"), label("b", "Deux")))
    assert until(lambda: server.updates)
    got = ask(conn)
    assert [b[:1] for b in got] == [b"u", b"h"]
    n = wire.unpack(got[0][1:])
    assert n[0] == "b" and n[3][0][3] == "Deux"
    assert ask(conn) == [b"h"]
    late = ipad(server)                         # one that connects after: the layout as it is now
    whole = ask(late)
    assert [b[:1] for b in whole] == [b"s", b"h"]
    assert wire.unpack(whole[0][1:])[2][5][1][3][0][3] == "Deux"


def test_a_control_added_sends_the_whole_layout_again(served):
    server, lay = served
    conn = ipad(server)
    ask(conn)
    lay.set(layout(label("a", "One"), label("b", "Two"), label("c", "Three")))
    assert until(lambda: server.generation == 2)
    got = ask(conn)
    assert [b[:1] for b in got] == [b"s", b"h"]
    assert [c[0] for c in wire.unpack(got[0][1:])[2][5]] == ["a", "b", "c"]


def group(ident, *children):
    return (f"<node ID='{ident}' type='GROUP'><properties>"
            f"<property type='s'><key>name</key><value>{ident}</value></property>"
            "<property type='r'><key>frame</key><value><x>0</x><y>0</y><w>50</w><h>50</h></value></property>"
            "<property type='b'><key>background</key><value>0</value></property></properties>"
            f"<values/><messages/><children>{''.join(children)}</children></node>")


def test_a_change_in_shape_inside_a_page_sends_the_whole_layout_not_an_update_of_the_page(served):
    """#659: TouchOSC's editor sends "s" for a control added anywhere, and a "u" of a group neither
    adds nor removes its children (TouchOSC for Windows kept the page as it was): the whole layout
    again, with the control in its page."""
    server, lay = served
    lay.set(layout(group("page", label("a", "One")), label("b", "Two")))
    conn = ipad(server)
    assert [b[:1] for b in ask(conn)] == [b"s", b"h"]
    for kids in (("a", "c"), ("c",)):                # one added, then one gone
        lay.set(layout(group("page", *(label(k, k) for k in kids)), label("b", "Two")))
        assert until(lambda: [c[0] for c in server.root[5][0][5]] == list(kids))
        got = ask(conn)
        assert [b[:1] for b in got] == [b"s", b"h"]
        page = wire.unpack(got[0][1:])[2][5][0]
        assert page[0] == "page" and [c[0] for c in page[5]] == list(kids)
        assert ask(conn) == [b"h"]


def script_of(n):
    return next(p[2] for p in n[2] if p[1] == "script")


def test_a_label_renamed_carries_a_script_that_shows_its_text_from_then_on(served):
    """#659: TouchOSC keeps a control's values over a "u" of it (and a whole layout), so a label's new
    text shows only through a script, which starts again when a "u" brings it: the label's "u" sets
    its text as it starts, and the layouts after it keep that script."""
    server, lay = served
    conn = ipad(server)
    ask(conn)
    lay.set(layout(label("a", "One"), label("b", "Deux ]] ]=]")))
    assert until(lambda: server.updates)
    got = ask(conn)
    n = wire.unpack(got[0][1:])
    assert n[0] == "b" and script_of(n) == wire.text_script("Deux ]] ]=]")
    assert script_of(n) == "function init()\n  self.values.text = [==[Deux ]] ]=]]==]\nend\n"
    lay.set(layout(label("a", "One"), label("b", "Deux ]] ]=]"), label("c", "Three")))
    assert until(lambda: server.generation == 2)
    a, b, c = wire.unpack(ask(conn)[0][1:])[2][5]
    assert script_of(b) == wire.text_script("Deux ]] ]=]")         # kept in the whole layout
    assert script_of(a) == script_of(c) == ""                        # labels whose text never changed


def test_a_label_with_a_script_of_its_own_keeps_it():
    """A label that follows the host's names has its own script (LABEL_SCRIPT): that one shows its
    text, and isn't replaced."""
    own = label("a", "One").replace("<property type='i'>", "<property type='s'><key>script</key><value>-- mine</value></property><property type='i'>")
    lay = Layout(layout(own, label("b", "Two")))
    server = serve.TouchOscServer(lay.make, lambda: lay.sig)
    server.refresh()
    lay.set(layout(own.replace("One", "Uno"), label("b", "Dos")))
    server.refresh()
    a, b = server.root[5]
    assert script_of(a) == "-- mine" and script_of(b) == wire.text_script("Dos")
    assert server.retexted == {"b"}


def test_the_layout_is_made_again_only_when_the_signature_changes(served):
    server, lay = served
    conn = ipad(server)
    ask(conn)
    made = lay.made
    time.sleep(0.2)                             # ten polls: nothing changed
    assert lay.made == made
    assert ask(conn) == [b"h"]


def test_a_layout_that_wont_serve_keeps_the_last_and_says_why(served):
    server, lay = served
    conn = ipad(server)
    ask(conn)
    lay.set("<not a layout")
    assert until(lambda: server.status()["error"])
    assert "Can't make the TouchOSC layout" in server.status()["error"]
    assert ask(conn) == [b"h"]


def test_a_ping_is_answered_with_its_pong(served):
    server, _ = served
    conn = ipad(server)
    conn.send_raw(serve.command(b"PING", struct.pack(">H", 30) + b"ctx"))
    flags, body = conn.read_frame()
    assert flags & serve.COMMAND and body == b"\x04PONGctx"


def test_a_peer_that_isnt_zmtp_is_dropped_and_the_server_serves_on(served):
    server, _ = served
    with socket.create_connection(("127.0.0.1", server.port), timeout=5) as sock:
        # Its greeting, read before ours goes: once it drops us with our bytes unread, Windows resets
        # the connection and throws away whatever this hadn't read yet (#594).
        got = b""
        while len(got) < 64 and (part := sock.recv(64 - len(got))):
            got += part
        assert got[:1] == b"\xff" and len(got) == 64
        sock.sendall(b"GET / HTTP/1.1\r\n\r\n" + bytes(64))
        assert until(lambda: closed(sock))      # it closes
    assert [b[:1] for b in ask(ipad(server))] == [b"s", b"h"]


def closed(sock):
    try:
        return sock.recv(4096) == b""
    except ConnectionError:                     # reset: closed too (Windows, unread data left)
        return True


def test_a_command_without_its_name_drops_the_peer(served):
    server, _ = served
    conn = ipad(server)
    conn.send_raw(b"\x04\x00")
    assert until(lambda: closed(conn.sock))
    assert [b[:1] for b in ask(ipad(server))] == [b"s", b"h"]


def test_one_that_connects_after_a_change_gets_the_layout_as_it_is_now(served):
    server, lay = served
    ask(ipad(server))                           # made once, then no one connected: not watched
    server.close()
    lay.set(layout(label("a", "One")))
    assert server.start(0, "127.0.0.1")
    got = ask(ipad(server))
    assert [b[:1] for b in got] == [b"s", b"h"]
    assert [c[0] for c in wire.unpack(got[0][1:])[2][5]] == ["a"]


def test_the_greeting_is_zmtp_3_null():
    g = serve.greeting()
    assert len(g) == 64 and g[0] == 0xFF and g[9] == 0x7F and g[10] == 3 and g[12:16] == b"NULL"
    serve.check_greeting(g)
    with pytest.raises(ValueError, match="CURVE"):
        serve.check_greeting(g[:12] + b"CURVE".ljust(20, b"\0") + g[32:])
    with pytest.raises(ValueError, match="3 or later"):
        serve.check_greeting(g[:10] + b"\x02\x00" + g[12:])


def test_frames_long_and_short():
    assert serve.frame(b"lx", more=True) == b"\x01\x02lx"
    big = serve.frame(b"x" * 300)
    assert big[:9] == b"\x02" + struct.pack(">Q", 300) and len(big) == 309


def test_a_port_taken_says_so(served):
    server, lay = served
    other = serve.TouchOscServer(lay.make)
    assert not other.start(server.port, "127.0.0.1")
    assert f"TCP {server.port}" in other.error
    assert not other.status()["running"]


def test_stop_closes_the_connections_and_the_port():
    lay = Layout(layout(label("a", "One")))
    server = serve.TouchOscServer(lay.make, lambda: lay.sig)
    assert server.start(0, "127.0.0.1")
    port = server.port
    conn = ipad(server)
    ask(conn)
    server.stop()
    assert server.status() == {"running": False, "port": None, "error": "", "clients": []}
    with pytest.raises((ConnectionError, OSError)):
        ask(conn)
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1)


def test_the_signature_leaves_out_what_playing_changes():
    patch = {"format": 1, "clock": {"bpm": 120}, "groups": [{"name": "G"}],
             "instances": [{"id": "a", "module": "m", "name": "A", "params": {"x": 0.1}, "glide": {}, "position": [1, 2]}]}
    played = {**patch, "clock": {"bpm": 90},
              "instances": [{**patch["instances"][0], "params": {"x": 0.9}, "position": [5, 5]}]}
    renamed = {**patch, "instances": [{**patch["instances"][0], "name": "B"}]}
    assert serve.patch_signature(patch) == serve.patch_signature(played)
    assert serve.patch_signature(patch) != serve.patch_signature(renamed)


def test_it_is_advertised_as_the_editor_is():
    a = advertise.advert_for(6667, computer="Box", addresses=["10.0.0.2"], service=serve.SERVICE,
                             name_port=9010, txt=serve.txt())
    rec = a.records()[(a.full.lower(), advertise.TXT)][0]
    assert b"\x06NPV=17" in rec and b"IID=" + serve.instance_id().encode() in rec
    assert a.full == "MagicLumenSynth on Box._lxeditor._tcp.local"
    assert serve.instance_id("Box") == serve.instance_id("Box") != serve.instance_id("Other")


def test_also_adds_and_removes_a_service_while_advertising(monkeypatch):
    adv = advertise.Advertiser()
    sent = []
    adv.sock = object()                         # as if running: what it would send
    adv.adverts = [advertise.advert_for(9010, computer="Box", addresses=["10.0.0.2"])]
    monkeypatch.setattr(adv, "_multicast", lambda s, make: sent.append(make("10.0.0.2")))
    adv.also(serve.SERVICE, 6667, serve.txt())
    assert [a.service for a in adv.adverts] == [advertise.SERVICE, serve.SERVICE]
    assert b"_lxeditor" in sent[-1]
    adv.also(serve.SERVICE, None)
    assert [a.service for a in adv.adverts] == [advertise.SERVICE] and adv.extra == {}
    assert b"_lxeditor" in sent[-1]             # its goodbye


# --- File > Settings > TouchOSC: serving it (settings.py, app.py)

def test_the_setting_is_off_by_default_and_checked(tmp_path):
    folder = str(tmp_path)
    assert settings.read_touchosc(folder)["serve"] == {"on": False, "port": 6667}
    kept = settings.write_touchosc(folder, {"serve": {"on": True, "port": "7000"}})
    assert kept == {"palette": {}, "serve": {"on": True, "port": 7000}} == settings.read_touchosc(folder)
    for bad, says in (({"on": "yes"}, "on"), ({"port": 80}, "1024"), ({"port": "x"}, "whole number"),
                      ({"port": 1.5}, "whole number"), ({"where": 1}, "must have"), ([], "must have")):
        with pytest.raises(ValueError, match=says):
            settings.check_touchosc({"serve": bad})


def test_saving_serves_at_once_and_keeps_what_it_leaves_out(tmp_path):
    app = InProcess(str(tmp_path), None, draw=False, advertise=False)
    app.touchosc_server = serve.TouchOscServer(lambda: None)
    try:
        assert app.settings_state()["touchosc_serving"]["running"] is False
        out = app.save_settings({"touchosc": {"serve": {"on": True, "port": 0}}})
        assert out["ok"] is False and out["field"] == "touchosc"            # 0 is no port to keep
        port = _free_port()
        out = app.save_settings({"touchosc": {"serve": {"on": True, "port": port}}})
        assert out == {"ok": True, "touchosc": {"palette": {}, "serve": {"on": True, "port": port}},
                       "touchosc_serving": {"running": True, "port": port, "error": "", "clients": []}}
        out = app.save_settings({"touchosc": {"palette": {"setup": "#ff00ff"}}})      # serving: as kept
        assert out["touchosc"]["serve"] == {"on": True, "port": port} and app.touchosc_server.status()["running"]
        out = app.save_settings({"touchosc": {"serve": {"on": False}}})               # its port: as kept
        assert out["touchosc"]["serve"] == {"on": False, "port": port}
        assert not app.touchosc_server.status()["running"]
        holder = socket.socket()                                    # a port taken: saved, and said
        holder.bind(("0.0.0.0", port))
        holder.listen(1)
        try:
            out = app.save_settings({"touchosc": {"serve": {"on": True}}})
            assert out["ok"] and f"TCP {port}" in out["touchosc_serving"]["error"]
        finally:
            holder.close()
        out = app.save_settings({"touchosc": {"serve": {"on": False}}})                # off: nothing wrong now
        assert out["touchosc_serving"] == {"running": False, "port": None, "error": "", "clients": []}
    finally:
        app.touchosc_server.close()


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_a_layout_that_fails_is_made_again_only_once_the_patch_changes_or_later(monkeypatch):
    """Making a layout that fails (a node the wire format can't send) logged and returned, and the
    watch made it again at every poll while an iPad was connected: enough to slow the frames."""
    lay = Layout("<lexml version='3'><node ID='root' type='NOPE'/></lexml>")
    server = serve.TouchOscServer(lay.make, lambda: lay.sig)
    server.refresh()
    server.refresh()
    assert lay.made == 1 and server.error
    server.refresh(force=True)                      # an iPad's request: no more than the watch
    assert lay.made == 1
    later = time.monotonic() + serve.RETRY + 1
    monkeypatch.setattr(serve.time, "monotonic", lambda: later)
    server.refresh()                                # later: tried again
    assert lay.made == 2
    lay.set(layout(label("a", "One")))
    server.refresh()
    assert lay.made == 3 and not server.error and server.root is not None


def test_a_feedback_crosspoints_ring_is_sent_as_the_wire_format_knows_it():
    """A Matrix's Feedback crosspoint has a hold ring (a RADIAL): every property its wire format
    needs, so a layout with one is served (0.3.05-rc.1 failed on its 'visible', at every poll)."""
    nodes = touchosc_export.crosspoint_button("m_3", "3", "/lumensynth/m/output1", 3, (0, 0, 60, 40), (1, 0, 0), hold=True)
    assert any("RADIAL" in n for n in nodes)
    assert wire.tree(layout(*nodes)) is not None
