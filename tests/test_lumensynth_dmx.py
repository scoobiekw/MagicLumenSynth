"""The DMX-in spike (lumensynth/dmx.py): Art-Net and sACN packets built byte by byte from the
protocols' layouts (Art-Net 4's ArtDmx, ANSI E1.31-2018's data packet), no network."""
import threading

import numpy as np

from lumensynth import dmx


def artdmx(net, subuni, data, op=0x5000):
    return (b"Art-Net\x00" + op.to_bytes(2, "little") + (14).to_bytes(2, "big")
            + bytes([0, 0, subuni, net]) + len(data).to_bytes(2, "big") + bytes(data))


def e131(universe, data, priority=100, options=0, start_code=0):
    dmp = (bytes([0x72, 0x0B, 0x02, 0xA1, 0, 0, 0, 1]) + (len(data) + 1).to_bytes(2, "big")
           + bytes([start_code]) + bytes(data))
    framing = ((0x7000).to_bytes(2, "big") + (2).to_bytes(4, "big") + b"console".ljust(64, b"\0")
               + bytes([priority, 0, 0, 7, options]) + universe.to_bytes(2, "big"))
    root = ((0x0010).to_bytes(2, "big") + (0).to_bytes(2, "big") + b"ASC-E1.17\0\0\0"
            + (0x7000).to_bytes(2, "big") + (4).to_bytes(4, "big") + bytes(range(16)))
    return root + framing + dmp


def test_artdmx_port_address_and_channels():
    data = list(range(1, 513))
    data = [v % 256 for v in data]
    universe, channels = dmx.parse_artnet(artdmx(net=1, subuni=0x23, data=data))
    assert universe == 0x123                    # Net 1, Sub-Net 2, Universe 3
    assert channels[0] == 1 and channels[255] == 0 and len(channels) == 512


def test_artnet_other_opcodes_and_short_packets_are_ignored():
    assert dmx.parse_artnet(artdmx(0, 0, [1, 2], op=0x2000)) is None        # ArtPoll
    assert dmx.parse_artnet(artdmx(0, 0, [1, 2])[:-1]) is None              # cut short
    assert dmx.parse_artnet(b"not art-net at all") is None


def test_sacn_data_packet():
    packet = e131(7, [10, 20, 30])
    assert len(packet) == 126 + 3                                           # E1.31's layout
    universe, channels = dmx.parse_sacn(packet)
    assert universe == 7 and list(channels) == [10, 20, 30]
    assert dmx.sacn_priority(e131(7, [1], priority=150)) == 150


def test_sacn_preview_terminated_and_other_start_codes_are_ignored():
    assert dmx.parse_sacn(e131(1, [1], options=0x80)) is None
    assert dmx.parse_sacn(e131(1, [1], options=0x40)) is None
    assert dmx.parse_sacn(e131(1, [1], start_code=0xDD)) is None            # RDM / per-address priority
    assert dmx.parse_sacn(e131(0, [1])) is None                             # universe 0 is reserved
    assert dmx.parse_sacn(artdmx(0, 0, [1])) is None


def test_universes_take_reports_changes_once():
    u = dmx.Universes(watch=[1, 2])
    rows, changed = u.take()
    assert rows.shape == (2, 512) and changed
    assert not u.take()[1]
    assert u.put(2, np.array([255, 128], np.uint8))
    assert not u.put(9, np.array([1], np.uint8))                           # not watched
    rows, changed = u.take()
    assert changed and rows[1, 0] == 255 and rows[1, 1] == 128 and rows[0].sum() == 0
    u.put(2, np.array([255], np.uint8))                                     # the same again
    assert not u.take()[1]


def test_a_short_packet_keeps_the_other_channels():
    u = dmx.Universes(watch=[1])
    u.put(1, np.full(512, 9, np.uint8))
    u.put(1, np.array([1, 2], np.uint8))
    rows, _ = u.take()
    assert list(rows[0, :3]) == [1, 2, 9]


def test_values_coarse_and_fine():
    u = dmx.Universes(watch=[1])
    u.put(1, np.array([255, 0x80, 0x00], np.uint8))
    assert u.value(1, 1) == 1.0
    assert u.value(1, 2, fine=True) == 0x8000 / 65535
    assert u.value(1, 512, fine=True) == 0.0                                # no byte after it
    assert u.value(5, 1) == 0.0


def test_put_from_another_thread_while_taking():
    u = dmx.Universes(watch=[1])
    stop = threading.Event()

    def send():
        n = 0
        while not stop.is_set():
            u.put(1, np.full(512, n % 256, np.uint8))
            n += 1

    t = threading.Thread(target=send)
    t.start()
    try:
        for _ in range(200):
            rows, _ = u.take()
            assert (rows[0] == rows[0, 0]).all()            # never half of one packet and half of another
    finally:
        stop.set()
        t.join()
