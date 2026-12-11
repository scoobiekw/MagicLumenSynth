"""Stand in for a lighting console: send DMX to MagicLumenSynth, to check DMX in by hand.

    python tools/dmx_send.py fader                 # Art-Net universe 0: channel 1 rises and falls
    python tools/dmx_send.py map --size 8          # an 8 x 8 RGB pixel map, a hue sweep (DMX In)
    python tools/dmx_send.py map --protocol sacn --universe 1 --port 5568 --seconds 30

It sends to 127.0.0.1 by default, 30 times a second. A copy started with tools/own_copy.ps1
listens on ports of its own: read them from its DMX pane (or its log) and pass --port.

fader: channel 1 follows a sine (one cycle in about 6 s); channels 2..33 hold a ramp, 0..248.
map:   size x size RGB pixels from channel 1, rows top first, left to right; past channel 512
       it carries on in the next universe, never splitting a pixel, as DMX In reads it.
"""
import argparse
import colorsys
import math
import socket
import time

CHANNELS = 512


def fader(t):
    """The 512 channels of the fader pattern at `t` seconds."""
    return [round(127.5 + 127.5 * math.sin(t))] + [i * 8 for i in range(32)] + [0] * 479


def pixel_map(t, size):
    """The universes (lists of 512 channels) of a size x size RGB hue sweep at `t` seconds."""
    per = CHANNELS // 3
    pixels = []
    for row in range(size):
        for col in range(size):
            r, g, b = colorsys.hsv_to_rgb(((col + row) / (2 * size) + t / 4) % 1, 1,
                                          1 if (row + col) % 2 else 0.6)
            pixels.append([round(r * 255), round(g * 255), round(b * 255)])
    out = []
    for i in range(0, len(pixels), per):
        u = [v for p in pixels[i:i + per] for v in p]
        out.append(u + [0] * (CHANNELS - len(u)))
    return out


def artdmx(universe, data, sequence=0):
    """An ArtDmx packet: `universe` is the 15-bit Port-Address."""
    return (b"Art-Net\x00" + (0x5000).to_bytes(2, "little") + (14).to_bytes(2, "big")
            + bytes([sequence, 0, universe & 0xFF, (universe >> 8) & 0x7F])
            + len(data).to_bytes(2, "big") + bytes(data))


def e131(universe, data, sequence=0, name=b"dmx_send", cid=bytes(range(16)), priority=100):
    """An E1.31 (sACN) data packet."""
    dmp = ((0x7000 | (11 + len(data))).to_bytes(2, "big") + bytes([0x02, 0xA1, 0, 0, 0, 1])
           + (len(data) + 1).to_bytes(2, "big") + bytes([0]) + bytes(data))
    framing_len = 77 + len(dmp)
    framing = ((0x7000 | framing_len).to_bytes(2, "big") + (2).to_bytes(4, "big") + name[:63].ljust(64, b"\0")
               + bytes([priority, 0, 0, sequence, 0]) + universe.to_bytes(2, "big"))
    root_len = 22 + framing_len
    root = ((0x0010).to_bytes(2, "big") + (0).to_bytes(2, "big") + b"ASC-E1.17\0\0\0"
            + (0x7000 | root_len).to_bytes(2, "big") + (4).to_bytes(4, "big") + cid)
    return root + framing + dmp


# protocol: (its port, its first universe, its packet)
PROTOCOLS = {"artnet": (6454, 0, artdmx), "sacn": (5568, 1, e131)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("fader", "map"))
    ap.add_argument("--protocol", choices=tuple(PROTOCOLS), default="artnet")
    ap.add_argument("--universe", type=int, default=None, help="the first universe (Art-Net 0, sACN 1)")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=None, help="default: the protocol's own (6454, 5568)")
    ap.add_argument("--size", type=int, default=8, help="map: pixels a side")
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--rate", type=float, default=30.0, help="packets a second, per universe")
    a = ap.parse_args(argv)
    port, first, build = PROTOCOLS[a.protocol]
    first = a.universe if a.universe is not None else first
    to = (a.host, a.port or port)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    start = time.monotonic()
    seq = 0
    while (t := time.monotonic() - start) < a.seconds:
        universes = [fader(t)] if a.mode == "fader" else pixel_map(t, a.size)
        seq = seq % 255 + 1
        for k, data in enumerate(universes):
            s.sendto(build(first + k, data, seq), to)
        time.sleep(1 / a.rate)
    s.close()


if __name__ == "__main__":
    main()
