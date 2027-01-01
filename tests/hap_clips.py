"""HAP clips for the tests, written here frame by frame: PyAV has no HAP encoder, and ffmpeg's writes only some of what the format allows."""
from fractions import Fraction

import numpy as np
import pytest

snappy = pytest.importorskip("cramjam").snappy

KINDS = {"hap": (0xB, b"Hap1", 8), "hap_alpha": (0xE, b"Hap5", 16), "hap_q": (0xF, b"HapY", 16), "hap_r": (0xC, b"Hap7", 16),
         "hap_q_alpha": (0xF, b"HapM", 16)}


def section(kind, data, long=False):
    """A section of a HAP frame: its length in 3 bytes, or (long, or too much for 3) in 8."""
    if long or not 0 < len(data) < 1 << 24:
        return bytes([0, 0, 0, kind]) + len(data).to_bytes(4, "little") + data
    return len(data).to_bytes(3, "little") + bytes([kind]) + data


def packet(blocks, kind="hap_alpha", packing="snappy", chunks=4, offsets=False, long=False):
    """A frame's packet: its blocks (bytes) packed as `packing` ("snappy", "none", or "mixed" by turns),
    in `chunks` chunks (0: not chunked), with a table of their `offsets` (the chunks then lie in
    the file last first) or without."""
    of_type = KINDS[kind][0]

    def packed(data, plain):
        return data if plain else bytes(snappy.compress_raw(data))
    if not chunks:
        plain = packing == "none"
        return section((0xA0 if plain else 0xB0) | of_type, packed(blocks, plain), long)
    step = -(-len(blocks) // chunks)
    plains = [packing == "none" or packing == "mixed" and n % 2 == 1 for n in range(chunks)]
    parts = [packed(blocks[n * step:(n + 1) * step], plains[n]) for n in range(chunks)]
    tables = section(0x02, bytes(0xA if plain else 0xB for plain in plains))
    tables += section(0x03, b"".join(len(p).to_bytes(4, "little") for p in parts))
    body = b"".join(parts)
    if offsets:
        body = b"".join(reversed(parts))
        tables += section(0x04, b"".join(sum(map(len, parts[n + 1:])).to_bytes(4, "little") for n in range(chunks)))
    return section(0xC0 | of_type, section(0x01, tables) + body, long)


def write(path, packets, size, kind="hap_alpha", fps=10):
    """A .mov of these packets, `size` px."""
    av = pytest.importorskip("av")
    with av.open(str(path), "w", format="mov") as c:
        s = c.add_mux_stream("hap", rate=fps, width=size[0], height=size[1])
        for n, data in enumerate(packets):
            p = av.Packet(data)
            p.stream, p.time_base, p.pts, p.dts, p.duration, p.is_keyframe = s, Fraction(1, fps), n, n, 1, True
            c.mux(p)
    with open(path, "r+b") as f:            # the muxer calls every kind Hap1
        data = f.read()
        at = data.index(b"Hap1", data.index(b"stsd"))
        f.seek(at)
        f.write(KINDS[kind][1])
    return str(path)


def count(size):
    """The 4 x 4 blocks of a picture `size` px."""
    return (size[0] + 3) // 4 * ((size[1] + 3) // 4)


def noise(size, kind, seed=0):
    """Blocks of a frame, any bits at all: every mode of BC1 and BC3 comes up. HAP Q's keep the scale
    of their colour steady in each block, as its encoders do."""
    rng = np.random.default_rng(seed)
    blocks = rng.integers(0, 256, (count(size), KINDS[kind][2]), np.uint8)
    if kind == "hap_q":
        scale = rng.choice([0, 1, 3], count(size)).astype(np.uint16)
        ends = blocks[:, 8:12].copy().view("<u2")
        ends[:] = ends & 0xFFE0 | scale[:, None]
        blocks[:, 8:12] = ends.view(np.uint8)
    return blocks.tobytes()


def solid(size, kind, red, alpha=255):
    """Blocks of a frame of one red (0..31) and alpha."""
    color = (red << 11).to_bytes(2, "little") * 2 + bytes(4)
    return (color if kind == "hap" else bytes([alpha, alpha]) + bytes(6) + color) * count(size)
