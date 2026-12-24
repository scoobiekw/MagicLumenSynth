"""The web controller's Viewers (scoobiekw/MagicLumenSynth#767, part of #681): live pictures of any
instance, a Group's output or Selected, sent to the controller page as JPEG frames.

The page (web_controller.html, controller_page/viewers.js) opens a pop-out from its top row with tiles, Side A, Side B and
Selected by default; while it is open and the page is seen, it holds a WebSocket at /viewers on the
web controller's own server (web_controller.py: pairing code required, never the app's page server)
and says what each tile shows. Closed, or the page hidden, it closes the socket: nothing is read
back or sent, and the frame thread does nothing for it (request() returns at once with no page).

The pictures are viewer_feed.py's, without a Viewer module: on the frame thread a GpuReadback
downscales each shown source on the GPU and copies it into a pixel buffer, and collect() takes the
bytes out at the start of a later frame, once the GPU is done (the frame thread never waits). Each
page has its own sender thread, which encodes the newest frame of each source as JPEG (Pillow;
never on the frame thread) and sends it; a frame still unsent when the next comes is replaced, so a
page on slow Wi-Fi drops frames rather than queue them. Raw RGB at 320 x 180 is ~170 KB a frame,
too much for venue Wi-Fi; JPEG at QUALITY is ~10-20 KB.

Sources, by id:
  a Group's id        its first output port (the performance instrument's "side_a", "side_b")
  an instance's id    its main output (its first)
  SELECTED            Selected: the host's last Preview (viewers.LastPreview, Graph.chosen)
A shown source runs, with what feeds it, as a shown Viewer's does (Host.watch, on_air.py): a shown
Selected keeps what it points at running.

The WebSocket (RFC 6455, viewer_feed.py's framing; GET /viewers?k=CODE):
  page -> host  text: {"show": {"<source id>": [width, height], ...}, "fps"?: n}, the tiles it
                shows and their sizes in pixels (rounded up to SNAP, at most MAX_SIDE a side; the
                picture is that box's largest of the canvas's shape), whenever they change;
                fps: how often it wants each (at most MAX_FPS, and the Output rate);
                {"ping": t}, answered {"pong": t}
  host -> page  text: {"sources": [[id, name], ...], "selected": [instance id, name] | null} on
                connect and whenever they change: what a tile can show (Groups first);
                binary: little-endian uint32 width, height, frame, n; n bytes of the source id
                (UTF-8); then a JPEG of the picture (top row first, as JPEGs are)
"""
import io
import json
import logging
import math
import socket
import struct
import threading
import time

from PIL import Image

from . import groups as groups_module
from .viewer_feed import OPCODE_BINARY
from .viewer_feed import OPCODE_CLOSE
from .viewer_feed import OPCODE_PING
from .viewer_feed import OPCODE_PONG
from .viewer_feed import OPCODE_TEXT
from .viewer_feed import close_frame
from .viewer_feed import frame_head
from .viewer_feed import read_frame

log = logging.getLogger(__name__)

SELECTED = "@selected"      # never an instance's or a Group's id (host.INSTANCE_ID)
DEFAULT_FPS = 8.0
MAX_FPS = 15.0
MAX_SIDE = 960              # px a side a tile can ask for (a tile tapped larger)
SNAP = 64                   # tile sizes are rounded up to steps of this: each size read back keeps
                            # a texture on the GPU (Previews.targets), so a page resized again and
                            # again must not make a new one each time
MAX_TILES = 8               # sources one page can show at once
QUALITY = 70                # JPEG quality
MAX_CLIENTS = 4             # pages at once (web_controller.MAX_CLIENTS); a window on this computer is over and above them
IDLE = 20.0                 # s a page may say nothing before it counts as gone (it pings every 2 s)
SEND_WAIT = 5.0             # s a send may block (Wi-Fi gone) before the page is dropped
LOOK_EVERY = 1.0            # s between looks at the patch's sources while a page is open


def jpeg(w, h, data, quality=QUALITY):
    """A JPEG of w x h RGB bytes, bottom row first (as the GPU reads them back)."""
    out = io.BytesIO()
    Image.frombuffer("RGB", (w, h), data, "raw", "RGB", 0, -1).save(out, "JPEG", quality=quality)
    return out.getvalue()


def sources(graph, patch):
    """What a tile can show in `graph` with `patch`'s Groups: ([[id, name], ...], {id: (instance
    id, output port)}), Groups with an output first, then each instance with an output, in patch
    order. Groups' and instances' ids never clash (groups.py)."""
    listed, routes = [], {}
    if graph is None:
        return listed, routes
    for g in groups_module.of(patch):
        out = next((p for p in g.get("ports", []) if p.get("dir") == "out"), None)
        gid = g.get("id")
        if out is None or not isinstance(gid, str) or out["port"][0] not in graph.instances:
            continue
        listed.append([gid, str(g.get("name") or gid)])
        routes[gid] = tuple(out["port"])
    for inst in graph.instances.values():
        if inst.manifest.outputs and inst.id not in routes:
            listed.append([inst.id, inst.name or inst.id])
            routes[inst.id] = (inst.id, inst.manifest.outputs[0].id)
    return listed, routes


class Client:
    """One page's /viewers WebSocket: the tiles it shows, how often, and its sender thread."""

    def __init__(self, sock, peer, code, feed, local=False):
        self.sock, self.peer, self.code, self.feed = sock, peer, code, feed
        self.local = local              # a window on this computer (web_controller.Client.local)
        self.tiles = {}                 # source id -> (width, height)
        self.fps = DEFAULT_FPS
        self.closed = False
        self.bytes = 0                  # sent: frames and messages
        self.frames = 0
        self.since = time.monotonic()
        self._outbox = {}               # source id -> (w, h, frame, RGB bytes), newest only
        self._have = threading.Condition()
        self._wlock = threading.Lock()
        self._told = None               # the sources version last sent
        self._thread = threading.Thread(target=self._send, name="controller viewers", daemon=True)

    def start(self):
        self._thread.start()

    def show(self, tiles):
        out = {}
        for sid, size in list(dict(tiles).items())[:MAX_TILES]:
            try:
                w, h = (int(v) for v in size)
            except (TypeError, ValueError):
                continue
            if w >= 1 and h >= 1:
                out[str(sid)] = (min(-(-w // SNAP) * SNAP, MAX_SIDE), min(-(-h // SNAP) * SNAP, MAX_SIDE))
        self.tiles = out

    def set_fps(self, fps):
        if isinstance(fps, (int, float)) and not isinstance(fps, bool) and math.isfinite(fps):
            self.fps = min(MAX_FPS, max(1.0, float(fps)))

    def offer(self, sid, w, h, frame, data):
        """Leave a frame for the sender; True if it replaced one not yet sent (a drop)."""
        with self._have:
            dropped = sid in self._outbox
            self._outbox[sid] = (w, h, frame, data)
            self._have.notify()
        return dropped

    def write(self, data):
        with self._wlock:
            if self.closed:
                return False
            try:
                self.sock.sendall(data)
            except OSError:
                self.feed.detach(self)
                return False
            self.bytes += len(data)
            return True

    def send_text(self, obj):
        data = json.dumps(obj, separators=(",", ":")).encode()
        return self.write(frame_head(OPCODE_TEXT, len(data)) + data)

    def _send(self):
        while True:
            with self._have:
                if not self._outbox and not self.closed:
                    self._have.wait(LOOK_EVERY)
                if self.closed:
                    return
                items, self._outbox = list(self._outbox.items()), {}
            told = self.feed.told()
            if told[0] != self._told:
                self._told = told[0]
                if not self.send_text(told[1]):
                    return
            for sid, (w, h, frame, data) in items:
                picture = jpeg(w, h, data)          # here, never on the frame thread
                name = sid.encode("utf-8")
                head = struct.pack("<4I", w, h, frame, len(name)) + name
                if not self.write(frame_head(OPCODE_BINARY, len(head) + len(picture)) + head + picture):
                    return
                self.frames += 1

    def _recv(self, stop):
        def recv(n):
            buf, heard = b"", time.monotonic()
            while len(buf) < n:
                if self.closed or stop.is_set():
                    raise ConnectionError("closed")
                try:
                    chunk = self.sock.recv(n - len(buf))
                except socket.timeout:
                    if time.monotonic() - heard > IDLE:
                        raise ConnectionError("silent") from None
                    continue
                if not chunk:
                    raise ConnectionError("closed")
                buf += chunk
                heard = time.monotonic()
            return buf
        return recv

    def serve(self, stop):
        """Read the page's messages until it closes, or `stop` (an Event) is set."""
        recv = self._recv(stop)
        try:
            while not self.closed:
                opcode, payload = read_frame(recv)
                if opcode is None or opcode == OPCODE_CLOSE:
                    self.write(close_frame(1000))
                    break
                if opcode == OPCODE_PING:
                    self.write(frame_head(OPCODE_PONG, len(payload)) + payload)
                    continue
                if opcode != OPCODE_TEXT:
                    continue
                try:
                    msg = json.loads(payload.decode("utf-8"))
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                if "fps" in msg:
                    self.set_fps(msg["fps"])
                if isinstance(msg.get("show"), dict):
                    self.show(msg["show"])
                if "ping" in msg:
                    self.send_text({"pong": msg["ping"]})
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            self.feed.detach(self)

    def close(self, code=None):
        if code is not None:
            self.write(close_frame(code))
        with self._have:
            self.closed = True
            self._have.notify()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class ControllerFeed:
    """Sends the controller pages' tiles (see the module docstring). `fps`: the Output rate, which
    caps every tile; now(): seconds. Pages attach from the web controller's threads; the frame
    thread calls request(), collect() and watched()."""

    def __init__(self, fps, now=time.monotonic):
        self.fps, self.now = fps, now
        self.clients = []
        self._lock = threading.Lock()
        self._due = {}                  # source id -> when its next readback is due
        self._routes = {}               # source id -> (instance id, output port), as last looked
        self._told = (0, {"sources": [], "selected": None})     # (version, the {"sources"} message)
        self._looked = (None, -math.inf)                        # (graph, when) of the last look
        self._watch = []

    def attach(self, sock, peer, code, local=False):
        """A page's WebSocket after the handshake: a started Client (serve() it), or None when
        MAX_CLIENTS pages are open already. `local`: a window on this computer, which takes no place."""
        client = Client(sock, peer, code, self, local)
        with self._lock:
            if not local and sum(not c.local for c in self.clients) >= MAX_CLIENTS:
                return None
            self.clients.append(client)
        try:
            sock.settimeout(SEND_WAIT)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        client.start()
        return client

    def detach(self, client):
        with self._lock:
            if client in self.clients:
                self.clients.remove(client)
        client.close()

    def close(self, code=None, which=lambda c: True):
        """Close the pages `which` picks (all of them by default), telling them `code`."""
        with self._lock:
            gone = [c for c in self.clients if which(c)]
            self.clients = [c for c in self.clients if c not in gone]
        for c in gone:
            c.close(code)

    def told(self):
        """(version, {"sources", "selected"}): what the pages are to be told of the patch."""
        return self._told

    def status(self):
        """[{"peer", "tiles", "fps", "frames", "kbps"}] of the tablets' open pages: kbps, kilobits a
        second sent since it opened."""
        with self._lock:
            clients = [c for c in self.clients if not c.local]
        now = time.monotonic()
        return [{"peer": c.peer, "tiles": len(c.tiles), "fps": c.fps, "frames": c.frames,
                 "kbps": round(c.bytes * 8 / 1000 / max(1e-3, now - c.since), 1)} for c in clients]

    def _shown(self):
        """{source id: ((width, height), fps)}: the largest tile and the fastest rate any page asks."""
        out = {}
        with self._lock:
            clients = list(self.clients)
        for c in clients:
            for sid, (w, h) in c.tiles.items():
                (ow, oh), of = out.get(sid, ((0, 0), 0.0))
                out[sid] = ((max(w, ow), max(h, oh)), max(c.fps, of))
        return out

    def _look(self, host, graph):
        """Bring the sources (and Selected's) up to date: when the patch changed, or each LOOK_EVERY s."""
        chosen = getattr(graph, "chosen", None)
        now = self.now()
        seen, when = self._looked
        if graph is seen and now - when < LOOK_EVERY:
            return chosen
        self._looked = (graph, now)
        with host.lock:
            listed, routes = sources(graph, host.fields)
        names = {iid: inst.name or iid for iid, inst in graph.instances.items()} if graph is not None else {}
        selected = [chosen[0], names.get(chosen[0], chosen[0])] if chosen else None
        msg = {"sources": listed, "selected": selected}
        if msg != self._told[1]:
            self._told = (self._told[0] + 1, msg)
        self._routes = routes
        return chosen

    def watched(self):
        """The instances the shown tiles show (for Host.watch): they run while shown."""
        return list(self._watch)

    def request(self, reader, host, n):
        """After frame n (frame thread): ask `reader` (a GpuReadback of its own) for the tiles'
        readbacks that are due. With no page open this does nothing."""
        if not self.clients:
            if self._due or self._watch:
                self._due, self._watch = {}, []
            return
        graph = host.graph
        if graph is None:
            return
        chosen = self._look(host, graph)
        shown = self._shown()
        now, sizes, watch = self.now(), {}, []
        for sid, (box, fps) in shown.items():
            source = chosen if sid == SELECTED else self._routes.get(sid)
            if not source:
                continue
            watch.append(source[0])
            period = 1.0 / max(1.0, min(fps, float(self.fps)))
            due = self._due.get(sid, -math.inf)
            if now + 0.5 / self.fps < due:
                continue
            self._due[sid] = due + period if now - due < period else now + period
            sizes[sid] = (source[0], box, source[1])
        self._due = {k: v for k, v in self._due.items() if k in shown}
        self._watch = watch
        if sizes:
            reader.request(graph, sizes, n)

    def collect(self, reader, n):
        """Before frame n is drawn (frame thread): hand the pages' senders the readbacks done."""
        if not self.clients and not reader.pending:
            return
        with self._lock:
            clients = list(self.clients)
        for sid, (w, h), data, frame in reader.ready(n):
            for c in clients:
                if sid in c.tiles:
                    c.offer(sid, w, h, frame, data)
