"""DMX in over the network (a spike for docs/modulation-sources.md; nothing in the app uses it
yet): Art-Net's ArtDmx and sACN's (ANSI E1.31) data packets read into universes of 512 channels.

    parse(packet) -> (universe, channels) or None
        universe  Art-Net: its 15-bit Port-Address (Net << 8 | Sub-Net << 4 | Universe), from 0;
                  sACN: its universe, 1 .. 63999. The two numberings are kept apart by `protocol`
        channels  a read-only uint8 array of the slots that came (up to 512; channel 1 is [0])

Universes keeps the latest channels of each universe it is told to watch, written from the
receiving thread and read once a frame from the frame thread: `put` copies the packet's slots
into the universe's row under a lock and marks it changed; `take` returns a copy of every row
and whether any changed since the last take, so the frame thread uploads a texture only then.
"""
import threading

import numpy as np

ARTNET_PORT = 6454
SACN_PORT = 5568
CHANNELS = 512

_ARTNET_ID = b"Art-Net\x00"
_OP_DMX = 0x5000
_ACN_ID = b"ASC-E1.17\x00\x00\x00"
_VECTOR_ROOT_DATA = 0x00000004
_VECTOR_FRAMING_DATA = 0x00000002
_VECTOR_DMP_SET = 0x02
_SACN_TERMINATED = 0x40         # framing options: the source has stopped sending this universe
_SACN_PREVIEW = 0x80            # framing options: preview data, not for the live show


def parse_artnet(packet):
    """An ArtDmx packet -> (port address, channels); None for any other packet."""
    if len(packet) < 18 or packet[:8] != _ARTNET_ID:
        return None
    if int.from_bytes(packet[8:10], "little") != _OP_DMX:
        return None
    sub_uni, net = packet[14], packet[15] & 0x7F
    length = int.from_bytes(packet[16:18], "big")
    if not 1 <= length <= CHANNELS or len(packet) < 18 + length:
        return None
    return (net << 8) | sub_uni, np.frombuffer(packet, np.uint8, length, 18)


def parse_sacn(packet):
    """An E1.31 data packet with DMX (start code 0) -> (universe, channels); None for any other
    packet, a preview or a stream that has terminated (the sender is done: hold what came last)."""
    if len(packet) < 126 or packet[4:16] != _ACN_ID:
        return None
    if int.from_bytes(packet[18:22], "big") != _VECTOR_ROOT_DATA:
        return None
    if int.from_bytes(packet[40:44], "big") != _VECTOR_FRAMING_DATA:
        return None
    if packet[112] & (_SACN_TERMINATED | _SACN_PREVIEW):
        return None
    if packet[117] != _VECTOR_DMP_SET or packet[125] != 0:
        return None
    universe = int.from_bytes(packet[113:115], "big")
    count = int.from_bytes(packet[123:125], "big") - 1          # the start code is one
    if not 1 <= universe <= 63999 or not 0 <= count <= CHANNELS or len(packet) < 126 + count:
        return None
    return universe, np.frombuffer(packet, np.uint8, count, 126)


def sacn_priority(packet):
    """An E1.31 packet's priority (0..200; 100 is the default)."""
    return packet[108]


class Universes:
    """The latest channels of the universes `watch` names, shared between the receiving thread
    (put) and the frame thread (take)."""

    def __init__(self, watch=()):
        self._lock = threading.Lock()
        self._rows = {}
        self._changed = False
        self.watch(watch)

    def watch(self, universes):
        """Keep these universes (a row of zeros each until data comes), in this order: a
        universe's row in take()'s array is its place here."""
        with self._lock:
            old = self._rows
            self._rows = {u: old.get(u, np.zeros(CHANNELS, np.uint8)) for u in universes}
            self._changed = True

    def put(self, universe, channels):
        """Copy a packet's channels into its universe (slots it didn't carry keep their values);
        False for a universe that isn't watched."""
        with self._lock:
            row = self._rows.get(universe)
            if row is None:
                return False
            n = min(len(channels), CHANNELS)
            if not np.array_equal(row[:n], channels[:n]):
                row[:n] = channels[:n]
                self._changed = True
            return True

    def take(self):
        """(a (universes, 512) uint8 copy in watch order, whether anything changed since the
        last take)."""
        with self._lock:
            rows = np.stack(list(self._rows.values())) if self._rows else np.zeros((0, CHANNELS), np.uint8)
            changed, self._changed = self._changed, False
        return rows, changed

    def value(self, universe, channel, fine=False):
        """A channel (1..512) as 0..1; fine: a 16-bit pair, channel the coarse byte."""
        with self._lock:
            row = self._rows.get(universe)
            if row is None or not 1 <= channel <= CHANNELS - (1 if fine else 0):
                return 0.0
            if fine:
                return (int(row[channel - 1]) << 8 | int(row[channel])) / 65535
            return int(row[channel - 1]) / 255
