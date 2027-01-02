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
import uuid

from . import cues
from . import mapping
from . import ptz
from . import saved_colours
from . import tcp_port
from . import touchosc_wire
from .matrix import USE_TAKE
from .served_layout import Whole
from .served_layout import for_touchosc

log = logging.getLogger(__name__)

PORT = 6667                                 # the editor's own 6666, plus one: both can serve on one computer
SERVICE = "_lxeditor._tcp.local"            # its Bonjour service type
PROTOCOL = b"17"                            # the network protocol version both sides send
APP = b"lx"
WHOLE, UPDATE, NOTHING = b"s", b"u", b"h"
IDLE = 10.0                                 # seconds without a request before a connection is dropped
POLL = 0.5                                  # seconds between looks at whether the layout changed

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
PLAYED = ("clock", "stage_white", "transport", saved_colours.FIELD)                 # the patch's
# What the patch keeps that no layout shows, by reading what makes one (touchosc_export, layout_builder's Library):
# the app window's panes, which a tab picked there changes, the cues themselves, the canvas's size, what the
# Measurements do, the modules' text. An instance's: its seed, and a camera's profile, which the host keeps
# beside its name; of a Mapping only its surfaces' names, not the corners a controller drags. A field not named
# here counts, so one added later has the layout made again rather than left old.
UNSHOWN = ("layout", cues.FIELD, cues.OLD_FIELD, "canvas", "measures_out", "measure_triggers", "shaders", "ffgl")
UNSHOWN_OF_INSTANCE = ("seed", ptz.PROFILE_FIELD)


def _surfaces(field):
    """What a layout can show of a Mapping's field: its surfaces' ids and names."""
    surfaces = field.get(mapping.SURFACES) if isinstance(field, dict) else None
    return [(s.get("id"), s.get("name")) for s in surfaces or [] if isinstance(s, dict)]


def patch_signature(patch):
    """The patch (host.patch()) without what playing it changes (values, glides, the clock), the
    node graph's places or what no layout shows (UNSHOWN): what the layout is made of, as text. The served layout is made
    again when this changes, not as a fader moves (a layout takes 0.2 s or more). A Matrix's routes
    are values too: its Source panel's faders follow them by feedback. A Matrix's Use take is kept, as
    its Take is laid out only while it is on (GLOSSARY.md: Router page)."""
    kept = {k: v for k, v in patch.items() if k not in PLAYED and k not in UNSHOWN}
    kept["instances"] = [{k: _surfaces(v) if k == mapping.FIELD else v for k, v in i.items()
                          if k not in VALUES and k not in UNSHOWN_OF_INSTANCE} for i in patch.get("instances", [])]
    kept["use_take"] = sorted(i["id"] for i in patch.get("instances", [])     # a Matrix's Take is laid out
                              if (i.get("params") or {}).get(USE_TAKE))      # only while it's on
    return json.dumps(kept, sort_keys=True, default=str)


# ------------------------------------------------------------ the server
class _Peer:
    def __init__(self, conn, address):
        self.conn, self.address = conn, address
        self.version = None                 # the served layout's version it has (ServedLayout.version)


class TouchOscServer:
    """Serves a layout, as TouchOSC's editor does (see the module docstring): an adapter of the
    served layout (served_layout.ServedLayout, shared with the web controller) that encodes what each
    iPad is due as the wire format and sends it. The layout is looked at every POLL seconds while
    TouchOSC is connected (made again only when its signature changes)."""

    def __init__(self, layout, poll=POLL, idle=IDLE):
        self.layout = layout
        self.poll, self.idle = poll, idle
        self.lock = threading.RLock()
        self.peers = []
        self._whole = (None, None)          # ((version, old_names), its "s" body): encoded once for every iPad
        self.old_names = lambda: None       # the names to serve by (use_old_names)
        self.sock = None
        self.port = None
        self.error = ""                     # why it can't serve on its port
        self.stopping = threading.Event()
        self.threads = []

    # ------------------------------------------------------------ lifecycle
    def start(self, port=PORT, bind="0.0.0.0"):
        """Serve on TCP `port` (0: any free one). False, with `error` saying why, if it can't: a
        port another program has on any of this computer's addresses is refused (tcp_port.py)."""
        self.stop()
        self.error = ""
        s = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            tcp_port.bind(s, (bind, int(port)))
            s.listen(4)
            s.settimeout(0.5)
        except OSError as e:
            if s is not None:
                s.close()
            self.error = f"Can't serve the TouchOSC layout on TCP {port}: {tcp_port.refusal(e)}"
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
        self.layout.retry_now()             # started again: tried again

    close = stop

    def status(self):
        with self.lock:
            running = self.sock is not None
            return {"running": running, "port": self.port,
                    "error": self.error or (self.layout.error if running else ""),
                    "clients": [p.address for p in self.peers]}

    # ------------------------------------------------------------ the layout
    def _watch(self, stopping):
        while not stopping.wait(self.poll):
            with self.lock:
                wanted = bool(self.peers)
            if wanted:
                self.layout.refresh()

    def _named(self, n):
        """Node `n` by the names of 0.3 and earlier, where TouchOSC is to have those (old_names.py)."""
        names = self.old_names()
        return n if names is None else names.node(n)

    def use_old_names(self, names):
        """`names()`: the old_names.Names to serve by, or None for those of now. Everyone connected
        is due the whole layout again."""
        with self.lock:
            self.old_names = names
            for peer in self.peers:
                peer.version = None

    def _whole_body(self, due):
        (made, body), wanted = self._whole, (due.version, self.old_names)
        if made != wanted:
            body = WHOLE + touchosc_wire.document(self._named(for_touchosc(due.root)))   # without the web's THUMBs
            self._whole = (wanted, body)
        return body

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
        layout = self.layout
        if layout.root is None or peer.version is None:
            layout.refresh(force=layout.root is None)  # new to it: the layout as it is now, not as last made
        due = layout.since(peer.version)
        if due is None:
            bodies = []
        elif isinstance(due, Whole):
            bodies = [self._whole_body(due)]
        else:
            bodies = [UPDATE + touchosc_wire.node(self._named(for_touchosc(n))) for _, nodes in due.changes for n in nodes]
        if due is not None:
            peer.version = due.version
        for body in bodies + [NOTHING]:
            peer.conn.send(APP, PROTOCOL, body)


def instance_id(computer=None):
    """This computer's IID for the Bonjour record: the same on every start."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "magiclumensynth-touchosc-serve/" + (computer or socket.gethostname())))


def txt():
    """The Bonjour TXT strings, as the editor's: the protocol version and an instance id."""
    return [f"NPV={PROTOCOL.decode()}", f"IID={instance_id()}"]

