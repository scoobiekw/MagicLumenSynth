"""DMX in over the network (docs/modulation-sources.md, "DMX in"; #121): Art-Net's ArtDmx and
sACN's (ANSI E1.31) data packets read into universes of 512 channels, and DmxIn, which listens
for them and offers each watched universe's channels as Measurements.

    parse(packet) -> (universe, channels) or None
        universe  Art-Net: its 15-bit Port-Address (Net << 8 | Sub-Net << 4 | Universe), from 0;
                  sACN: its universe, 1 .. 63999. The two numberings are kept apart by `protocol`
        channels  a read-only uint8 array of the slots that came (up to 512; channel 1 is [0])

Universes keeps the latest channels of each universe it is told to watch, written from the
receiving thread and read once a frame from the frame thread: `put` copies the packet's slots
into the universe's row under a lock and marks it changed; `take` returns a copy of every row
and whether any changed since the last take, so the frame thread uploads a texture only then.
"""
import collections
import logging
import socket
import threading
import time

import numpy as np

log = logging.getLogger(__name__)

ARTNET_PORT = 6454
SACN_PORT = 5568
CHANNELS = 512
UNIVERSES = {"artnet": (0, 0x7FFF), "sacn": (1, 63999)}     # Art-Net's Port-Address; E1.31's

_ARTNET_ID = b"Art-Net\x00"
_OP_DMX = 0x5000
_OP_POLL = 0x2000
_OP_POLL_REPLY = 0x2100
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


def artpoll_reply(ip, universe, name, bind_index=1):
    """Art-Net 4's ArtPollReply (239 bytes) for one watched universe (a 15-bit Port-Address): a
    node at `ip` with one port that outputs DMX512 from the network, so a console looking for
    nodes sends that universe straight here. A node watching several universes answers once per
    universe, each with its own bind_index (1, 2, ...)."""
    names = name.encode("ascii", "replace")
    out = bytearray(239)
    out[0:8] = _ARTNET_ID
    out[8:10] = _OP_POLL_REPLY.to_bytes(2, "little")
    out[10:14] = bytes(int(part) for part in ip.split("."))
    out[14:16] = ARTNET_PORT.to_bytes(2, "little")
    out[18], out[19] = universe >> 8 & 0x7F, universe >> 4 & 0x0F       # Net, Sub-Net
    out[26:44] = names[:17].ljust(18, b"\0")                            # ends in a NUL
    out[44:108] = names[:63].ljust(64, b"\0")
    out[172:174] = (1).to_bytes(2, "big")                               # one port
    out[174] = 0x80                                                     # outputs DMX512
    out[190] = universe & 0x0F                                          # SwOut: its Universe
    out[211] = bind_index
    return bytes(out)


def sacn_group(universe):
    """The multicast group an sACN universe is sent to: 239.255.<hi>.<lo> (E1.31 section 9.3.1)."""
    return f"239.255.{universe >> 8 & 0xFF}.{universe & 0xFF}"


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
        _, rows, changed = self.take_keyed()
        return rows, changed

    def take_keyed(self):
        """take(), with the universes its rows are, read together: (universes, rows, changed)."""
        with self._lock:
            keys = list(self._rows)
            rows = np.stack(list(self._rows.values())) if self._rows else np.zeros((0, CHANNELS), np.uint8)
            changed, self._changed = self._changed, False
        return keys, rows, changed

    def row(self, universe):
        """A copy of a watched universe's 512 channels (uint8), or None."""
        with self._lock:
            row = self._rows.get(universe)
            return None if row is None else row.copy()

    def value(self, universe, channel, fine=False):
        """A channel (1..512) as 0..1; fine: a 16-bit pair, channel the coarse byte."""
        with self._lock:
            row = self._rows.get(universe)
            if row is None or not 1 <= channel <= CHANNELS - (1 if fine else 0):
                return 0.0
            if fine:
                return (int(row[channel - 1]) << 8 | int(row[channel])) / 65535
            return int(row[channel - 1]) / 255


# ---------------------------------------------------------------- the listeners (#121)

QUIET = 2.5             # seconds without a packet before a sender counts as quiet (E1.31's timeout)
NODE_NAME = "MagicLumenSynth"
PROTOCOLS = ("artnet", "sacn")
PROTOCOL_NAMES = {"artnet": "Art-Net", "sacn": "sACN"}
_DEFAULT_PORTS = {"artnet": ARTNET_PORT, "sacn": SACN_PORT}


def measure_name(protocol, universe, channel, fine=False):
    """A channel's Measurement: dmx/<protocol>/<universe>/<channel>[/fine]."""
    return f"dmx/{protocol}/{universe}/{channel}" + ("/fine" if fine else "")


def group_name(protocol, universe):
    """What the page lists a watched universe's Measurements under, e.g. "DMX Art-Net 0"."""
    return f"DMX {PROTOCOL_NAMES[protocol]} {universe}"


class _Sender:
    """One sender of one universe, for merging and the monitor."""

    def __init__(self, name, ip):
        self.name, self.ip = name, ip
        self.priority = 0
        self.times = collections.deque()         # its packets in the last second (the rate)

    def heard(self, now, priority=0):
        self.priority = priority
        self.times.append(now)
        while self.times and self.times[0] < now - 1.0:
            self.times.popleft()

    def quiet(self, now):
        return not self.times or now - self.times[-1] > QUIET


class DmxIn:
    """Art-Net and sACN in: one listening thread per protocol, each a UDP socket with
    SO_REUSEADDR and a timeout so it can stop. A watched universe's channels are offered to
    `store` (measurements.py) as dmx/<protocol>/<universe>/<channel>, 0..1, and as .../fine, the
    channel and the next one as a 16-bit pair; each packet that changes them publishes them.

    configure(settings) (settings.check_dmx's) starts, stops or restarts the listeners: nothing
    listens while no universe is watched. A sender that goes quiet holds its last values. For one
    universe sACN takes the highest priority among the senders not quiet, and Art-Net the latest
    packet. With answer_artpoll a console's ArtPoll gets an ArtPollReply per watched universe.

    DMX learn's mappings (midimap.py, #596) are `listeners`: f(protocol, universe, row, fresh),
    called on the receiving thread after every packet taken, with the universe's 512 channels and
    whether no sender of it had been heard lately (at start, or one back from quiet). `also`
    (watch_also) names more (protocol, universe)s to listen to, the universes mappings use: they
    are heard, but only the settings' universes are offered as Measurements.

    `ports` and `bind` are for tests (ephemeral ports on loopback); `clock` gives the time."""

    def __init__(self, store, ports=None, bind="0.0.0.0", clock=time.monotonic, name=NODE_NAME):
        self.store, self.bind, self.clock, self.name = store, bind, clock, name
        self._want_ports = dict(ports or _DEFAULT_PORTS)
        self._lock = threading.Lock()
        self.settings = {"protocol": "both", "interface": "", "universes": [], "answer_artpoll": False}
        self.ports = {}                          # protocol -> the port it listens on
        self.error = None
        self._threads, self._stop = {}, threading.Event()
        self._rows = {p: Universes() for p in PROTOCOLS}
        self._seen = {p: {} for p in PROTOCOLS}  # protocol -> universe -> previous row (to diff)
        self._senders = {p: {} for p in PROTOCOLS}   # protocol -> universe -> {key: _Sender}
        self._version = 0                        # take()'s: changes whenever the channels do
        self.listeners = []                      # f(protocol, universe, row, fresh) after each packet taken
        self.also = frozenset()                  # more (protocol, universe)s to hear (watch_also)
        self._want_also = self.also              # what watch_also last asked for (or a function giving it)
        self._watched = {p: [] for p in PROTOCOLS}   # protocol -> the universes it hears
        self._config_lock = threading.RLock()    # configure, from the HTTP thread or watch_also's
        self._closed = False

    def protocols(self, settings=None):
        """The protocols the settings listen on (none while no universe is watched)."""
        s = settings or self.settings
        if not s["universes"]:
            return ()
        return PROTOCOLS if s["protocol"] == "both" else (s["protocol"],)

    def configure(self, settings, also=None):
        """Listen as `settings` say (keys left out keep their values), and to the `also`
        (protocol, universe)s too (None: as before)."""
        with self._config_lock:
            if self._closed:
                return
            self._close_listeners()
            with self._lock:
                self.settings = {**self.settings, **settings}
                if also is not None:
                    self.also = self._want_also = frozenset(also)
                protocols = self.protocols()
                universes = list(self.settings["universes"])
                self._watched = self._watching(self.also)
                for p in PROTOCOLS:
                    watched = self._watched[p]
                    self._rows[p].watch(watched)
                    self._seen[p] = {u: self._seen[p].get(u, np.zeros(CHANNELS, np.uint8)) for u in watched}
                    self._senders[p] = {u: self._senders[p].get(u, {}) for u in watched}
            self.store.withdraw(self)
            for p in protocols:
                for u in universes:
                    group = group_name(p, u)
                    for c in range(1, CHANNELS + 1):
                        self.store.offer(measure_name(p, u, c), f"ch {c}", "unipolar", group=group, owner=self)
                        if c < CHANNELS:
                            self.store.offer(measure_name(p, u, c, True), f"ch {c} fine", "unipolar", group=group, owner=self)
                    self.store.publish(_values(p, u, self._seen[p][u]))    # withdraw dropped them: Followers keep reading
            self.error = None
            self._stop = threading.Event()
            for p in PROTOCOLS:
                if self._watched[p]:
                    self._listen(p)

    def watch_also(self, keys, wait=False):
        """Hear these (protocol, universe)s too, listed in the settings or not (the universes DMX
        mappings use); `keys` may be a function giving them (MidiMap.dmx_universes), read when
        the listeners restart. They restart on a thread of their own, so a caller holding the
        host's lock (which a listening thread may be waiting for) or a listening thread itself
        never waits for them; the latest call wins. wait: return once it is done (tests)."""
        with self._lock:
            self._want_also = keys
        t = threading.Thread(target=self._rewatch, name="dmx-rewatch", daemon=True)
        t.start()
        if wait and threading.current_thread() not in self._threads.values():
            t.join()

    def _watching(self, also):
        """protocol -> the universes it hears: the settings' (in their order), then `also`'s."""
        protocols, universes = self.protocols(), list(self.settings["universes"])
        out = {}
        for p in PROTOCOLS:
            watched = universes if p in protocols else []
            out[p] = watched + sorted(u for q, u in also if q == p and u not in watched)
        return out

    def _rewatch(self):
        with self._config_lock:
            with self._lock:
                want = self._want_also
            want = frozenset((p, int(u)) for p, u in (want() if callable(want) else want) if p in PROTOCOLS)
            with self._lock:
                if want == self.also:
                    return
                if self._watching(want) == self._watched:   # heard already (on the pane's list): no restart
                    self.also = want
                    return
            self.configure({}, want)

    def _listen(self, protocol):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((self.bind, self._want_ports[protocol]))
        except OSError as e:
            s.close()
            self.error = f"can't listen for {PROTOCOL_NAMES[protocol]} on port {self._want_ports[protocol]}: {e}"
            log.warning("%s", self.error)
            return
        s.settimeout(0.2)
        if protocol == "sacn":
            iface = socket.inet_aton(self.settings["interface"] or "0.0.0.0")
            for u in self._watched["sacn"]:
                try:
                    s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(sacn_group(u)) + iface)
                except OSError as e:                 # no multicast route: unicast still arrives
                    log.info("sACN: can't join %s: %s", sacn_group(u), e)
        self.ports[protocol] = s.getsockname()[1]
        t = threading.Thread(target=self._run, args=(protocol, s, self._stop), name=f"dmx-{protocol}", daemon=True)
        self._threads[protocol] = t
        t.start()

    def _run(self, protocol, sock, stop):
        with sock:
            while not stop.is_set():
                try:
                    packet, addr = sock.recvfrom(1144)
                except socket.timeout:
                    continue
                except OSError:
                    if stop.is_set():
                        return
                    continue
                try:
                    if protocol == "artnet":
                        self._artnet(sock, packet, addr)
                    else:
                        self._sacn(packet, addr)
                except Exception:                    # a bad packet never stops the listener
                    log.exception("DMX: a packet from %s", addr[0])

    def _artnet(self, sock, packet, addr):
        if packet[:8] == _ARTNET_ID and len(packet) >= 10 and int.from_bytes(packet[8:10], "little") == _OP_POLL:
            if self.settings["answer_artpoll"]:
                ip = self.settings["interface"] or _local_ip(addr[0])
                for n, u in enumerate(self._watched["artnet"], 1):
                    sock.sendto(artpoll_reply(ip, u, self.name, bind_index=n), addr)
            return
        got = parse_artnet(packet)
        if got is not None:
            self._take("artnet", got[0], got[1], addr[0], addr[0], 0)

    def _sacn(self, packet, addr):
        got = parse_sacn(packet)
        if got is not None:
            name = packet[44:108].split(b"\0", 1)[0].decode("utf-8", "replace") or addr[0]
            self._take("sacn", got[0], got[1], bytes(packet[22:38]), addr[0], sacn_priority(packet), name)

    def _take(self, protocol, universe, channels, key, ip, priority, name=None):
        now = self.clock()
        with self._lock:
            senders = self._senders[protocol].get(universe)
            if senders is None:
                return                               # not watched
            fresh = all(s.quiet(now) for s in senders.values())    # none heard lately: at start, after quiet
            sender = senders.get(key)
            if sender is None:
                sender = senders[key] = _Sender(name or ip, ip)
            sender.name = name or ip
            sender.heard(now, priority)
            if protocol == "sacn":                   # the highest priority among those not quiet
                top = max(s.priority for s in senders.values() if not s.quiet(now))
                if priority < top:
                    return
            self._rows[protocol].put(universe, channels)
            row = self._rows[protocol].row(universe)
            before = self._seen[protocol][universe]
            self._seen[protocol][universe] = row
        for listen in list(self.listeners):
            try:
                listen(protocol, universe, row, fresh)
            except Exception:                        # a mapping's trouble never stops DMX in
                log.exception("DMX: a listener")
        changed = np.nonzero(row != before)[0]
        if not len(changed):
            return
        values = {}
        for i in changed:
            c = int(i) + 1
            values[measure_name(protocol, universe, c)] = int(row[i]) / 255
            for f in (c - 1, c):                     # the fine pairs this channel is part of
                if 1 <= f < CHANNELS:
                    values[measure_name(protocol, universe, f, True)] = (int(row[f - 1]) << 8 | int(row[f])) / 65535
        self.store.publish(values)

    def monitor(self, protocol, universe):
        """One universe as the DMX pane shows it: {"channels": its 512 values (0..255), "senders":
        [{"name", "ip", "rate" (packets in the last second), "quiet"}]}; None if not watched."""
        now = self.clock()
        with self._lock:
            senders = self._senders.get(protocol, {}).get(universe)
            if senders is None:
                return None
            row = self._seen[protocol][universe]
            return {"channels": [int(v) for v in row],
                    "senders": [{"name": s.name, "ip": s.ip, "quiet": s.quiet(now),
                                 "rate": sum(1 for t in s.times if t >= now - 1.0)} for s in senders.values()]}

    def take(self):
        """What a DMX In reads (services.DmxInService), once a frame: (the watched (protocol,
        universe)s, a (n, 512) uint8 array of their channels in that order, a version that
        changes whenever they do)."""
        keys, blocks, changed = [], [], False
        for p in PROTOCOLS:
            universes, rows, moved = self._rows[p].take_keyed()
            keys += [(p, u) for u in universes]
            blocks.append(rows)
            changed |= moved
        if changed:
            self._version += 1
        return keys, np.concatenate(blocks), self._version

    def status(self):
        """{"listening": {protocol: port}, "error": why one couldn't listen, or None}."""
        return {"listening": dict(self.ports), "error": self.error}

    def _close_listeners(self):
        self._stop.set()
        for t in self._threads.values():
            t.join(timeout=2)
        self._threads, self.ports = {}, {}

    def close(self):
        with self._config_lock:
            self._closed = True
            self._close_listeners()
        self.store.withdraw(self)


def _values(protocol, universe, row):
    """Every Measurement of a universe's channels (and fine pairs) at `row`."""
    out = {}
    for c in range(1, CHANNELS + 1):
        out[measure_name(protocol, universe, c)] = int(row[c - 1]) / 255
        if c < CHANNELS:
            out[measure_name(protocol, universe, c, True)] = (int(row[c - 1]) << 8 | int(row[c])) / 65535
    return out


def _local_ip(toward):
    """This computer's address on the way to `toward` (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect((toward, ARTNET_PORT))
            return s.getsockname()[0]
        except OSError:
            return "0.0.0.0"
