"""DMX in (docs/modulation-sources.md, "DMX in"; #121): the listeners, the sACN multicast groups,
the ArtPoll reply and the DMX settings. The listener is tested over loopback UDP on ephemeral
ports; packets are built byte by byte from Art-Net 4 and ANSI E1.31-2018."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lumensynth import dmx  # noqa: E402


def test_the_sacn_multicast_group_is_239_255_and_the_universe_in_two_bytes():
    assert dmx.sacn_group(1) == "239.255.0.1"
    assert dmx.sacn_group(256) == "239.255.1.0"
    assert dmx.sacn_group(63999) == "239.255.249.255"


def test_the_artpoll_reply_says_this_node_takes_one_universe_as_a_dmx_output():
    reply = dmx.artpoll_reply("192.168.1.20", 0x123, "MagicLumenSynth", bind_index=2)
    assert len(reply) == 239                                    # Art-Net 4's ArtPollReply
    assert reply[0:8] == b"Art-Net\x00"
    assert reply[8:10] == bytes([0x00, 0x21])                   # OpPollReply 0x2100, low byte first
    assert reply[10:14] == bytes([192, 168, 1, 20])             # the node's IP
    assert reply[14:16] == bytes([0x36, 0x19])                  # port 6454, low byte first
    assert reply[18] == 0x01 and reply[19] == 0x02              # Net 1, Sub-Net 2
    assert reply[26:44] == b"MagicLumenSynth".ljust(18, b"\0")   # short name
    assert reply[44:108] == b"MagicLumenSynth".ljust(64, b"\0")  # long name
    assert reply[172:174] == bytes([0, 1])                      # one port
    assert reply[174] == 0x80                                   # it outputs DMX512 from the network
    assert reply[190] == 0x03                                   # SwOut: Universe 3
    assert reply[211] == 2                                      # its BindIndex


def test_a_short_name_is_cut_to_fit_and_ends_in_a_nul():
    reply = dmx.artpoll_reply("10.0.0.1", 0, "A very long node name indeed")
    assert reply[26:44] == b"A very long node \0"


# --- The listener, over loopback UDP on ephemeral ports

import socket  # noqa: E402
import time  # noqa: E402

import pytest  # noqa: E402

from lumensynth.measurements import Measurements  # noqa: E402
from test_lumensynth_dmx import artdmx  # noqa: E402
from test_lumensynth_dmx import e131  # noqa: E402


def artpoll():
    return b"Art-Net\x00" + (0x2000).to_bytes(2, "little") + (14).to_bytes(2, "big") + bytes([0, 0])


def named(packet, name, cid):
    """An e131() packet from another source: its CID (root layer) and source name (framing)."""
    packet = bytearray(packet)
    packet[22:38] = cid
    packet[44:108] = name.encode().ljust(64, b"\0")
    return bytes(packet)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def din():
    store, clock = Measurements(), Clock()
    d = dmx.DmxIn(store, ports={"artnet": 0, "sacn": 0}, bind="127.0.0.1", clock=clock)
    d.store, d.clock = store, clock
    yield d
    d.close()


@pytest.fixture
def sender():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(0.5)
    yield s
    s.close()


def settle(store, name, want, timeout=2.0):
    """The Measurement's value once it reads `want` (or whatever it reads after `timeout`)."""
    end = time.monotonic() + timeout
    while True:
        v = store.take().value(name)
        if v == pytest.approx(want) or time.monotonic() > end:
            return v
        time.sleep(0.01)


def test_with_no_universe_watched_nothing_listens(din):
    din.configure({"protocol": "both", "universes": []})
    assert din.ports == {}
    assert not [o for o in din.store.take().offers()]


def test_art_net_channels_arrive_as_measurements_and_fine_reads_a_pair(din, sender):
    din.configure({"protocol": "artnet", "universes": [0x123]})
    names = {o.name for o in din.store.take().offers()}
    assert "dmx/artnet/291/1" in names and "dmx/artnet/291/512" in names and "dmx/artnet/291/511/fine" in names
    assert "dmx/artnet/291/512/fine" not in names                   # no channel 513 to pair with
    sender.sendto(artdmx(net=1, subuni=0x23, data=[255, 0x80, 0x00, 51]), ("127.0.0.1", din.ports["artnet"]))
    assert settle(din.store, "dmx/artnet/291/4", 0.2) == pytest.approx(0.2)
    snap = din.store.take()
    assert snap.value("dmx/artnet/291/1") == 1.0
    assert snap.value("dmx/artnet/291/2/fine") == pytest.approx(0x8000 / 65535)


def test_an_unwatched_universe_changes_nothing(din, sender):
    din.configure({"protocol": "artnet", "universes": [0]})
    sender.sendto(artdmx(net=0, subuni=1, data=[255]), ("127.0.0.1", din.ports["artnet"]))
    sender.sendto(artdmx(net=0, subuni=0, data=[0, 255]), ("127.0.0.1", din.ports["artnet"]))
    settle(din.store, "dmx/artnet/0/2", 1.0)
    assert din.store.take().value("dmx/artnet/0/1") == 0.0


def test_art_net_takes_the_latest_packet(din, sender):
    din.configure({"protocol": "artnet", "universes": [0]})
    for v in (10, 200, 51):
        sender.sendto(artdmx(net=0, subuni=0, data=[v]), ("127.0.0.1", din.ports["artnet"]))
    assert settle(din.store, "dmx/artnet/0/1", 0.2) == pytest.approx(0.2)


def test_sacn_takes_the_highest_priority_until_that_source_goes_quiet(din, sender):
    din.configure({"protocol": "sacn", "universes": [1]})
    port = din.ports["sacn"]
    high = lambda v: named(e131(1, [v], priority=150), "Desk", bytes(16))          # noqa: E731
    low = lambda v: named(e131(1, [v], priority=100), "Backup", bytes([1] * 16))   # noqa: E731
    sender.sendto(high(51), ("127.0.0.1", port))
    assert settle(din.store, "dmx/sacn/1/1", 0.2) == pytest.approx(0.2)
    sender.sendto(low(255), ("127.0.0.1", port))
    sender.sendto(high(102), ("127.0.0.1", port))
    assert settle(din.store, "dmx/sacn/1/1", 0.4) == pytest.approx(0.4)    # the backup was ignored
    din.clock.now += dmx.QUIET + 0.1                                       # the desk goes quiet
    sender.sendto(low(255), ("127.0.0.1", port))
    assert settle(din.store, "dmx/sacn/1/1", 1.0) == 1.0


def test_a_sender_that_goes_quiet_holds_its_values_and_the_monitor_says_so(din, sender):
    din.configure({"protocol": "sacn", "universes": [1]})
    sender.sendto(named(e131(1, [0, 0, 153]), "Desk", bytes(16)), ("127.0.0.1", din.ports["sacn"]))
    settle(din.store, "dmx/sacn/1/3", 0.6)
    seen = din.monitor("sacn", 1)
    assert seen["channels"][:3] == [0, 0, 153] and len(seen["channels"]) == 512
    assert [(s["name"], s["ip"], s["quiet"]) for s in seen["senders"]] == [("Desk", "127.0.0.1", False)]
    assert seen["senders"][0]["rate"] == 1
    din.clock.now += dmx.QUIET + 0.1
    assert din.monitor("sacn", 1)["senders"][0]["quiet"]
    assert din.store.take().value("dmx/sacn/1/3") == pytest.approx(0.6)   # held, not blacked out


def test_artpoll_is_answered_only_when_answer_artpoll_is_on(din, sender):
    din.configure({"protocol": "artnet", "universes": [0x123], "answer_artpoll": False})
    sender.sendto(artpoll(), ("127.0.0.1", din.ports["artnet"]))
    with pytest.raises(socket.timeout):
        sender.recvfrom(1024)
    din.configure({"protocol": "artnet", "universes": [0x123], "answer_artpoll": True})
    sender.sendto(artpoll(), ("127.0.0.1", din.ports["artnet"]))
    reply, _ = sender.recvfrom(1024)
    assert reply == dmx.artpoll_reply("127.0.0.1", 0x123, dmx.NODE_NAME, bind_index=1)


def test_watching_other_universes_offers_theirs_and_withdraws_the_rest(din):
    din.configure({"protocol": "both", "universes": [1]})
    groups = {o.group for o in din.store.take().offers()}
    assert groups == {"DMX Art-Net 1", "DMX sACN 1"}
    din.configure({"protocol": "sacn", "universes": [2]})
    assert {o.group for o in din.store.take().offers()} == {"DMX sACN 2"}
    assert set(din.ports) == {"sacn"}


# --- The DMX settings: host-wide, kept in the settings folder

from lumensynth import settings  # noqa: E402


def test_the_dmx_settings_are_checked_kept_and_read_back(tmp_path):
    assert settings.read_dmx(str(tmp_path)) == settings.DEFAULT_DMX
    assert settings.DEFAULT_DMX == {"protocol": "both", "interface": "", "universes": [], "answer_artpoll": False}
    kept = settings.write_dmx(str(tmp_path), {"protocol": "sacn", "universes": [3, "1", 3], "answer_artpoll": True})
    assert kept == {"protocol": "sacn", "interface": "", "universes": [3, 1], "answer_artpoll": True}
    assert settings.read_dmx(str(tmp_path)) == kept


@pytest.mark.parametrize("bad", [{"protocol": "midi"}, {"universes": [0x8000]}, {"universes": "1"},
                                 {"interface": "not an address"}, {"answer_artpoll": "yes"}, {"colour": 1}])
def test_dmx_settings_that_wont_do_are_refused_and_nothing_is_kept(tmp_path, bad):
    with pytest.raises(ValueError):
        settings.write_dmx(str(tmp_path), bad)
    assert settings.read_dmx(str(tmp_path)) == settings.DEFAULT_DMX


def test_sacn_has_no_universe_0_but_art_net_does(tmp_path):
    assert settings.check_dmx({"protocol": "artnet", "universes": [0]})["universes"] == [0]
    with pytest.raises(ValueError):
        settings.check_dmx({"protocol": "sacn", "universes": [0]})


def test_a_damaged_dmx_file_reads_as_the_defaults(tmp_path):
    (tmp_path / settings.DMX).write_text("{not json")
    assert settings.read_dmx(str(tmp_path)) == settings.DEFAULT_DMX


# --- The DMX pane: in every layout, hidden until shown from the Window menu

from lumensynth import layout  # noqa: E402


def test_the_dmx_pane_starts_hidden_beside_the_master_clock():
    panes = layout.panes_for([])
    assert "dmx" in panes and layout.PANE_NAMES["dmx"] == "DMX"
    for start in (layout.default(panes), layout.normalize({"windows": [{"id": "main", "root": {"pane": "clock"}}]}, panes)):
        assert "dmx" in layout.hidden(start)
        assert "dmx" not in [p for w in start["windows"] for p in layout._panes(w["root"])]
        shown = layout.apply(start, {"op": "show", "pane": "dmx"}, panes)
        assert "dmx" not in layout.hidden(shown)
        path = layout._find(shown["windows"][0]["root"], "dmx")
        assert path is not None


def test_a_dmx_pane_once_shown_stays_shown():
    panes = layout.panes_for([])
    shown = layout.apply(layout.default(panes), {"op": "show", "pane": "dmx"}, panes)
    assert "dmx" not in layout.hidden(layout.normalize(shown, panes))


def test_take_gives_the_watched_universes_rows_and_a_version_that_changes_with_them(din, sender):
    """What a DMX In's service reads (services.DmxInService): every protocol's watched universes."""
    din.configure({"protocol": "both", "universes": [1, 2]})
    keys, rows, version = din.take()
    assert keys == [("artnet", 1), ("artnet", 2), ("sacn", 1), ("sacn", 2)] and rows.shape == (4, 512)
    assert din.take()[2] == version                                 # nothing changed
    sender.sendto(artdmx(net=0, subuni=2, data=[0, 77]), ("127.0.0.1", din.ports["artnet"]))
    settle(din.store, "dmx/artnet/2/2", 77 / 255)
    keys, rows, after = din.take()
    assert after != version and rows[1, 1] == 77
