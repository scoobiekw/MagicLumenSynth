"""tools/dmx_send.py, the stand-in console for checking DMX in by hand: what it sends is what
DMX in reads."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import dmx_send  # noqa: E402

from lumensynth import dmx  # noqa: E402


def test_art_net_packets_read_back_as_their_universe_and_channels():
    data = dmx_send.fader(0.0)
    universe, channels = dmx.parse_artnet(dmx_send.artdmx(0x123, data))
    assert universe == 0x123
    assert list(channels) == data


def test_sacn_packets_read_back_as_their_universe_and_channels():
    data = dmx_send.fader(1.0)
    universe, channels = dmx.parse_sacn(dmx_send.e131(7, data, sequence=3))
    assert universe == 7
    assert list(channels) == data


def test_a_map_runs_into_the_next_universe_without_splitting_a_pixel():
    universes = dmx_send.pixel_map(0.0, 10)          # 100 pixels: 170 a universe
    assert len(universes) == 1
    universes = dmx_send.pixel_map(0.0, 14)          # 196 pixels: 170, then 26
    assert len(universes) == 2
    assert all(len(u) == 512 for u in universes)
    assert universes[0][510:] == [0, 0]               # channels 511, 512 unused
    assert any(universes[1][:78]) and not any(universes[1][78:])
