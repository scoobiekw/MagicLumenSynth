"""HAP frames as the compressed textures they already are (ADR 0007).

A HAP frame is a texture in the card's own compressed format, its blocks of 4 x 4 pixels usually
packed once more with Snappy, often in a few chunks. FFmpeg unpacks both on the CPU, to RGBA. Here
only the Snappy is undone, and the blocks go to the card as they are (pixel_upload.PixelUpload): a
quarter of the bytes (HAP: an eighth), and none of the work of decoding them.

    blocks(packet, size)   a frame's packet -> its pixel_upload.Blocks, for the kinds in KINDS:
                           HAP, HAP Alpha and HAP Q
    readable(packet)       whether blocks() takes this kind of HAP, with the packages installed

HAP Q Alpha, whose alpha is a second texture, isn't readable, and a packet that isn't what it says
raises Damaged: media.py then has FFmpeg decode it, as any other codec. (HAP R and HAP HDR FFmpeg
doesn't open either.) The format is Vidvox's "HapVideoDRAFT.md" (github.com/Vidvox/hap): a frame is sections, each
with its length, its type and its data.
"""
import numpy as np

from . import pixel_upload

try:
    from cramjam import snappy
except ImportError:             # running from source without it: only HAP without Snappy is readable
    snappy = None

KINDS = {0xB: (pixel_upload.BC1, False), 0xE: (pixel_upload.BC3, False), 0xF: (pixel_upload.BC3, True)}   # type -> format, YCoCg
PLAIN, SNAPPY, CHUNKED = 0xA, 0xB, 0xC      # how a frame's data is packed (a section type's high half); a chunk's too
CHUNK_PACKING, CHUNK_SIZES, CHUNK_OFFSETS = 0x02, 0x03, 0x04    # the tables of a chunked frame


class Damaged(ValueError):
    """A packet that isn't the HAP frame it says it is."""


def _section(data, at, end):
    """(type, start, end) of the section at `at`, which must lie before `end`."""
    if end - at < 4:
        raise Damaged("a section is cut short")
    size, kind, start = int.from_bytes(data[at:at + 3], "little"), int(data[at + 3]), at + 4
    if size == 0:                           # too long for 3 bytes: in the next 4
        if end - at < 8:
            raise Damaged("a section is cut short")
        size, start = int.from_bytes(data[at + 4:at + 8], "little"), at + 8
    if size > end - start:
        raise Damaged("a section is longer than its frame")
    return kind, start, start + size


def _chunks(data, at, end):
    """[(packing, start, end)] of a chunked frame's chunks, from its tables."""
    _, table, tables_end = _section(data, at, end)
    tables = {}
    while table < tables_end:
        kind, start, table = _section(data, table, tables_end)
        tables[kind] = data[start:table]
    if CHUNK_PACKING not in tables or CHUNK_SIZES not in tables:
        raise Damaged("a table of its chunks is missing")
    packing, count = tables[CHUNK_PACKING], len(tables[CHUNK_PACKING])
    offsets = tables.get(CHUNK_OFFSETS)
    if not count or len(tables[CHUNK_SIZES]) != 4 * count or offsets is not None and len(offsets) != 4 * count:
        raise Damaged("the tables of its chunks don't agree")
    sizes = np.frombuffer(tables[CHUNK_SIZES], "<u4").astype(np.int64)
    starts = np.cumsum(sizes) - sizes if offsets is None else np.frombuffer(offsets, "<u4").astype(np.int64)
    chunks = [(int(p), tables_end + int(s), tables_end + int(s + n)) for p, s, n in zip(packing, starts, sizes)]
    if any(stop > end for _, _, stop in chunks):
        raise Damaged("a chunk is longer than its frame")
    return chunks


def _parts(data):
    """(the frame's kind, [(packing, start, end)] of its data in order)."""
    kind, start, end = _section(data, 0, len(data))
    packing = kind >> 4
    return kind & 0xF, _chunks(data, start, end) if packing == CHUNKED else [(packing, start, end)]


def readable(packet):
    """Whether blocks() takes this kind of frame (a clip's frames are all of one kind)."""
    try:
        kind, parts = _parts(np.frombuffer(packet, np.uint8))
    except Damaged:
        return False
    return kind in KINDS and (snappy is not None or all(p == PLAIN for p, _, _ in parts))


def blocks(packet, size):
    """The Blocks of a frame `size` (w, h) px, from its packet (any buffer). Lets the interpreter go
    while it unpacks."""
    data = np.frombuffer(packet, np.uint8)
    kind, parts = _parts(data)
    if kind not in KINDS:
        raise Damaged(f"its kind changes to {kind:#x}")
    fmt, ycocg = KINDS[kind]
    out = np.empty(pixel_upload.blocks_bytes(fmt, size), np.uint8)
    at = 0
    for packing, start, end in parts:
        chunk = data[start:end]
        if packing == SNAPPY:
            at += _unpack(chunk, out[at:])
        elif packing == PLAIN and len(chunk) <= len(out) - at:
            out[at:at + len(chunk)] = chunk
            at += len(chunk)
        else:
            raise Damaged("a chunk isn't packed in a way HAP has, or is too long")
    if at != len(out):
        raise Damaged(f"it holds {at} bytes of picture, not {len(out)}")
    return pixel_upload.Blocks(size, fmt, out, ycocg)


def _unpack(chunk, out):
    """Unpack a Snappy chunk to the start of `out`; its length unpacked."""
    try:
        n = snappy.decompress_raw_len(chunk)
        if n > len(out):
            raise Damaged("a chunk is too long")
        return snappy.decompress_raw_into(chunk, out[:n])
    except Damaged:
        raise
    except Exception as e:                  # cramjam.DecompressionError, or none of its own
        raise Damaged(f"a chunk doesn't unpack: {e}") from e
