"""Serve the running patch's TouchOSC layout to TouchOSC itself (MagicLumenSynth#583), as
TouchOSC's editor serves a layout over the network: TouchOSC on the iPad connects (Connections >
Editor, manual mode: this computer's address and the port, File > Settings > TouchOSC) and
loads the layout, with no .tosc to export and open in the editor. While it stays connected, a
label renamed or a colour changed reaches it as an update of those controls alone; a bigger
change (a control added or gone) sends it the whole layout again.

The protocol, as captured between TouchOSC's editor and an iPad (2026-12-16; see #583):

- ZeroMQ's ZMTP 3 over TCP, NULL security (no login, no encryption). The server is a ROUTER, the
  iPad a DEALER: each TCP connection is one iPad.
- The iPad asks with two frames, "lx" and "17" (17: the network protocol version, which the
  editor's Bonjour record also gives, NPV=17), about once a second.
- The server answers each request with three frames: "lx", "17" and a body. The body is "s" and
  the whole layout (touchosc_wire.document) the first time, "u" and one control
  (touchosc_wire.node) for each that changed since, then "h" (nothing new).

What TouchOSC does with them (TouchOSC for Windows as the client, 2026-12-18, #659):

- A change in shape (a control added or gone, anywhere) goes as the whole layout again: the editor
  itself sends "s" for one, and a "u" of a group neither adds nor removes its children.
- TouchOSC keeps each control's values by its id over a "u", a whole layout and a connection made
  again, and starts every script again on a whole layout (a "u" starts the script of the control
  it brings). The pages shown are properties, which a whole layout sets: the tab rows show their
  kept step's page again once started (touchosc_export.TAB_SCRIPT).
- A label's text is a value, so the layout's new text doesn't show: a label whose text changed
  while served gets a script that sets it (touchosc_wire.retext), kept from then on.

The editor advertises itself over Bonjour as _lxeditor._tcp with TXT NPV=17 and IID (an id of
its own); the app advertises this server likewise (advertise.py), so TouchOSC lists it.

No extra dependencies: the little of ZMTP this needs (RFC 23 and 37: the greeting, READY, PING
and PONG, frames) is written here.
"""
import json
import logging
import socket
import struct
import threading
import time
import uuid

from . import touchosc_wire

log = logging.getLogger(__name__)

PORT = 6667                                 # the editor's own 6666, plus one: both can serve on one computer
SERVICE = "_lxeditor._tcp.local"            # its Bonjour service type
PROTOCOL = b"17"                            # the network protocol version both sides send
APP = b"lx"
WHOLE, UPDATE, NOTHING = b"s", b"u", b"h"
IDLE = 10.0                                 # seconds without a request before a connection is dropped
POLL = 0.5                                  # seconds between looks at whether the layout changed
MAX_UPDATES = 64                            # more controls changed than this: the whole layout instead

MORE, LONG, COMMAND = 1, 2, 4               # a ZMTP frame's flags
SIGNATURE = b"\xff" + bytes(8) + b"\x7f"
MECHANISM = b"NULL"


# ------------------------------------------------------------ ZMTP
def greeting(as_server=False):
    """Our 64-byte ZMTP greeting: version 3.1, the NULL mechanism."""
    return SIGNATURE + bytes((3, 1)) + MECHANISM.ljust(20, b"\0") + bytes((int(as_server),)) + bytes(31)


def check_greeting(data):
    """Raises ValueError unless `data` is a ZMTP 3 greeting with the NULL mechanism."""
    if len(data) != 64 or data[0] != 0xFF or data[9] != 0x7F:
        raise ValueError("not a ZMTP greeting")
    if data[10] < 3:
        raise ValueError(f"ZMTP {data[10]}.{data[11]}: 3 or later is needed")
    mechanism = data[12:32].rstrip(b"\0")
    if mechanism != MECHANISM:
        raise ValueError(f"the {mechanism.decode('ascii', 'replace')} mechanism: only NULL is served")


def frame(body, more=False, command=False):
    """A ZMTP frame of `body`."""
    flags = (MORE if more else 0) | (COMMAND if command else 0)
    if len(body) > 255:
        return bytes((flags | LONG,)) + struct.pack(">Q", len(body)) + body
    return bytes((flags, len(body))) + body


def command(name, data=b""):
    """A ZMTP command frame."""
    return frame(bytes((len(name),)) + name + data, command=True)


def ready(socket_type):
    """The READY command naming our socket type (its only property)."""
    key, value = b"Socket-Type", socket_type
    return command(b"READY", bytes((len(key),)) + key + struct.pack(">I", len(value)) + value)


def message(*parts):
    """A ZMTP message: its frames, MORE on all but the last."""
    return b"".join(frame(p, more=k < len(parts) - 1) for k, p in enumerate(parts))


FAILED = object()       # no signature: a layout that failed, or none failed
RETRY = 15.0            # seconds before a layout that failed is made again, its signature the same

class Connection:
    """One ZMTP peer on a connected socket: handshake, then frames in and messages out."""

    def __init__(self, sock, socket_type=b"ROUTER", as_server=True):
        self.sock = sock
        self.socket_type, self.as_server = socket_type, as_server
        self.send_lock = threading.Lock()

    def _recv(self, n):
        out = bytearray()
        while len(out) < n:
            got = self.sock.recv(n - len(out))
            if not got:
                raise ConnectionError("closed")
            out += got
        return bytes(out)

    def handshake(self):
        """Greetings both ways, then READY both ways. Raises ValueError or OSError."""
        self.sock.sendall(greeting(self.as_server))
        check_greeting(self._recv(64))
        self.sock.sendall(ready(self.socket_type))
        flags, body = self.read_frame()
        if not flags & COMMAND or body[1:1 + body[0]] != b"READY":
            name = body[1:1 + body[0]] if flags & COMMAND else b"a message"
            raise ValueError(f"{name.decode('ascii', 'replace')} instead of READY")

    def read_frame(self):
        """(flags, body); raises ValueError for a command frame with no name."""
        flags = self._recv(1)[0]
        size = struct.unpack(">Q", self._recv(8))[0] if flags & LONG else self._recv(1)[0]
        body = self._recv(size)
        if flags & COMMAND and (not body or len(body) < 1 + body[0]):
            raise ValueError("a command frame without its name")
        return flags, body

    def read_message(self):
        """The next message's frames; a PING is answered with its PONG on the way."""
        parts = []
        while True:
            flags, body = self.read_frame()
            if flags & COMMAND:
                name = body[1:1 + body[0]]
                if name == b"PING":                 # TTL (2 bytes), then a context to echo
                    self.send_raw(command(b"PONG", body[1 + body[0] + 2:]))
                elif name == b"ERROR":
                    raise ConnectionError("the peer sent ERROR")
                continue
            parts.append(body)
            if not flags & MORE:
                return parts

    def send(self, *parts):
        self.send_raw(message(*parts))

    def send_raw(self, data):
        with self.send_lock:
            self.sock.sendall(data)

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


# ------------------------------------------------------------ what the layout shows
VALUES = ("params", "glide", "depth", "range", "per_beat", "mods", "position")      # an instance's
PLAYED = ("clock", "stage_white", "transport")                                      # the patch's


def patch_signature(patch):
    """The patch (host.patch()) without what playing it changes (values, glides, the clock) or
    the node graph's places: what the layout is made of, as text. The served layout is made
    again when this changes, not as a fader moves (a layout takes about 0.1 s, under the host's
    lock). A Matrix's routes are values too: its Nest page's faders follow them by feedback."""
    kept = {k: v for k, v in patch.items() if k not in PLAYED}
    kept["instances"] = [{k: v for k, v in i.items() if k not in VALUES} for i in patch.get("instances", [])]
    return json.dumps(kept, sort_keys=True, default=str)


# ------------------------------------------------------------ the server
class _Peer:
    def __init__(self, conn, address):
        self.conn, self.address = conn, address
        self.generation = None              # the whole layout it has (TouchOscServer.generation)
        self.sent = 0                       # how many of that layout's updates it has


class TouchOscServer:
    """Serves a layout, as TouchOSC's editor does (see the module docstring). `make_layout()`
    returns the layout's XML (touchosc_export.xml_for_patch's), or None while there is none;
    `signature()` something cheap that changes when the layout would (the server rebuilds the
    layout only then, at most every POLL seconds while TouchOSC is connected)."""

    def __init__(self, make_layout, signature=lambda: None, poll=POLL, idle=IDLE):
        self.make_layout, self.signature = make_layout, signature
        self.poll, self.idle = poll, idle
        self.lock = threading.RLock()
        self.build_lock = threading.Lock()
        self.peers = []
        self.root = None                    # the layout as served (touchosc_wire.tree)
        self.whole = None                   # its "s" message body
        self.generation = 0                 # counts the whole layouts served
        self.updates = []                   # "u" bodies since the generation's layout
        self.texts = None                   # the layout's labels' texts (touchosc_wire.texts), as made
        self.retexted = set()               # labels whose text changed while served: retext keeps them
        self.served_signature = object()    # signature() when the layout was made
        self.failed = (FAILED, 0.0)         # (signature(), time.monotonic()) when making it last failed
        self.sock = None
        self.port = None
        self.error = ""
        self.stopping = threading.Event()
        self.threads = []

    # ------------------------------------------------------------ lifecycle
    def start(self, port=PORT, bind="0.0.0.0"):
        """Serve on TCP `port` (0: any free one). False, with `error` saying why, if it can't."""
        self.stop()
        self.error = ""
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):       # Windows: no other server on our port
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((bind, int(port)))
            s.listen(4)
            s.settimeout(0.5)
        except OSError as e:
            if s is not None:
                s.close()
            self.error = f"Can't serve the TouchOSC layout on TCP {port}: {e}"
            return False
        self.sock, self.port = s, s.getsockname()[1]
        self.stopping = threading.Event()
        self.threads = [threading.Thread(target=self._accept, args=(s, self.stopping), name="touchosc-serve", daemon=True),
                        threading.Thread(target=self._watch, args=(self.stopping,), name="touchosc-watch", daemon=True)]
        for t in self.threads:
            t.start()
        return True

    def stop(self):
        self.stopping.set()
        s, self.sock = self.sock, None
        if s is not None:
            s.close()
        with self.lock:
            peers, self.peers = self.peers, []
        for p in peers:
            p.conn.close()
        for t in self.threads:
            if t is not threading.current_thread():
                t.join(timeout=2)
        self.threads = []
        self.port = None
        self.error = ""                     # not serving: nothing to say went wrong
        self.failed = (FAILED, 0.0)         # started again: tried again

    close = stop

    def status(self):
        with self.lock:
            return {"running": self.sock is not None, "port": self.port, "error": self.error,
                    "clients": [p.address for p in self.peers]}

    # ------------------------------------------------------------ the layout
    def refresh(self, force=False):
        """Make the layout again if signature() changed (or `force`): updates of the controls
        that changed when only those did, else a whole layout for every iPad. Never raises."""
        with self.build_lock:
            sig = FAILED
            try:
                sig = self.signature()
                if not force and self.root is not None and sig == self.served_signature:
                    return
                failed_sig, failed_at = self.failed
                if sig == failed_sig and time.monotonic() - failed_at < RETRY:
                    return                          # it failed as it is: again once that changes, or later
                xml = self.make_layout()
                if xml is None:
                    return
                root = touchosc_wire.tree(xml)
            except Exception as e:
                # remembered, or the watch (and every iPad's request) makes the whole layout again,
                # and fails, at every poll: enough to slow the frames (a Feedback crosspoint's
                # ring, 0.3.05-rc.1)
                self.failed = (sig, time.monotonic())
                log.exception("the TouchOSC layout to serve")
                self.error = f"Can't make the TouchOSC layout: {e}"
                return
            self.failed = (FAILED, 0.0)
            texts = touchosc_wire.texts(root)
            if self.texts is not None:
                self.retexted |= {i for i, t in texts.items() if self.texts.get(i, t) != t}
            self.texts = texts
            touchosc_wire.retext(root, self.retexted & texts.keys())
            whole = WHOLE + touchosc_wire.document(root)
            with self.lock:
                changed = None if self.root is None else touchosc_wire.changed(self.root, root)
                if changed is None or len(changed) > MAX_UPDATES or any(n[5] for n in changed):
                    self.generation += 1            # a node came or went, or a group changed: all again
                    self.updates = []
                else:
                    self.updates += [UPDATE + touchosc_wire.node(n) for n in changed]
                self.root, self.whole, self.served_signature = root, whole, sig
                self.error = ""

    def _watch(self, stopping):
        while not stopping.wait(self.poll):
            with self.lock:
                wanted = bool(self.peers)
            if wanted:
                self.refresh()

    # ------------------------------------------------------------ peers
    def _accept(self, s, stopping):
        while not stopping.is_set():
            try:
                sock, address = s.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            threading.Thread(target=self._serve, args=(sock, f"{address[0]}:{address[1]}", stopping),
                             name="touchosc-peer", daemon=True).start()

    def _serve(self, sock, address, stopping):
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.settimeout(self.idle)
        conn = Connection(sock)
        peer = _Peer(conn, address)
        try:
            conn.handshake()
            with self.lock:
                if stopping.is_set():           # this listener was stopped (a restart's new one isn't ours)
                    return
                self.peers.append(peer)
            log.info("TouchOSC connected from %s", address)
            while True:
                parts = conn.read_message()
                if len(parts) >= 2 and parts[0] == APP:
                    self.answer(peer)
        except (OSError, ValueError, ConnectionError) as e:
            log.info("TouchOSC at %s: %s", address, e)
        finally:
            with self.lock:
                if peer in self.peers:
                    self.peers.remove(peer)
            conn.close()

    def answer(self, peer):
        """Answer a request: the whole layout if the peer hasn't this one, else the updates it
        hasn't had; then "h"."""
        if self.root is None or peer.generation is None:
            self.refresh(force=self.root is None)      # new to it: the layout as it is now, not as last made
        with self.lock:
            if self.whole is None:
                bodies = []
            elif peer.generation != self.generation:
                bodies = [self.whole]
            else:
                bodies = self.updates[peer.sent:]
            peer.generation, peer.sent = self.generation, len(self.updates)
        for body in bodies + [NOTHING]:
            peer.conn.send(APP, PROTOCOL, body)


def instance_id(computer=None):
    """This computer's IID for the Bonjour record: the same on every start."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "magiclumensynth-touchosc-serve/" + (computer or socket.gethostname())))


def txt():
    """The Bonjour TXT strings, as the editor's: the protocol version and an instance id."""
    return [f"NPV={PROTOCOL.decode()}", f"IID={instance_id()}"]

