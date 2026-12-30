"""The Viewer feed (#75; measured in Prototype #63): Viewer pictures to the page, live.

Each Viewer pane the page shows gets its Viewer's picture (viewers.py: what it shows) downscaled
on the GPU to the pane's size and read back through a pixel buffer (GpuReadback), then sent over
a WebSocket as raw bytes, with no PNG, at the Viewer's refresh cap (never above the Output rate).
The page draws them with WebGL.

The frame thread never waits on a Viewer:
  - it asks the GPU for a readback (a downscale and an asynchronous copy into a pixel buffer) and
    takes the bytes out of the buffer at the start of the next frame, before anything of that
    frame is drawn, once a fence says the GPU is done with it (gl_sync.py): while the GPU is
    behind, the page keeps the Viewer's last picture a frame more (gl_sync.MAX_SKIPS);
  - each page has its own sender thread. The frame thread leaves a Viewer's newest frame in the
    page's outbox and goes on; one still unsent there is replaced (dropped), so a page that can't
    keep up drops frames rather than delay the frames.

The WebSocket (RFC 6455, just enough of it; GET /api/viewers on the app's HTTP server):
  page -> host   text: {"show": {"<viewer id>": [width, height], ...}}, the Viewer panes the page
                 shows and their sizes in pixels, sent whenever they change ({} when it shows none);
                 a frame declaring more than MAX_MESSAGE bytes closes the connection (1009)
  host -> page   binary: little-endian uint32 width, height, frame, n; n bytes of the Viewer's id
                 (UTF-8); then width x height RGB bytes (sRGB), bottom row first (the page flips
                 them, as WebGL's texture rows run bottom-up); width and height 0 and no bytes: there
                 is no picture, for a Outputs window's (the page shows none, not the last one)
A Viewer is shown while any page shows it (shown()); the app puts shown Viewers in Host.watch.

The Outputs window's own live picture (#952) goes the same way, asked for in the same "show" by a key
no instance id can be: "mapping:<id>" the Mapping's output, "mapping:<id>/<n>" what is wired into
its input picture<n> (mapping_pictures). It is sent at MAPPING_FPS at most, its longest side at
most MAPPING_PX; a shown one runs its Mapping as a shown Viewer runs what it shows.
"""
import base64
import hashlib
import json
import math
import struct
import threading
import time

from .mapping import is_mapping
from .preview import Previews

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_PANE = 4096             # px a side a page can ask for
MAX_MESSAGE = 16 * 1024     # bytes a page's message can declare: control messages only
CLOSE_TOO_BIG = 1009
OPCODE_TEXT, OPCODE_BINARY, OPCODE_CLOSE, OPCODE_PING, OPCODE_PONG = 1, 2, 8, 9, 10
MAPPING_KEY = "mapping:"    # the keys of the Outputs window's picture (#952)
MAPPING_FPS = 15
MAPPING_PX = 1280           # its longest side at most
MAPPING_STEP = 320          # and in steps: a texture is kept for every size read back (preview.py)


def mapping_pictures(keys, instances):
    """{key: {"mapping": instance id, "shows": (instance id, output port) or None, "refresh_cap"}}
    of those of `keys` a Outputs window asks by (the module docstring), in `instances` ({id:
    graph.Instance}): a Viewer's entry (Host.viewers), for ViewerFeed.request."""
    out = {}
    for key in keys:
        if not key.startswith(MAPPING_KEY):
            continue
        iid, _, n = key[len(MAPPING_KEY):].partition("/")
        inst, shows = instances.get(iid), None
        if inst is not None and is_mapping(inst):
            shows = inst.wires.get(f"picture{n}") if n else (iid, inst.manifest.outputs[0].id)
        out[key] = {"mapping": iid, "shows": shows, "refresh_cap": MAPPING_FPS}
    return out


def accept_key(key):
    """The Sec-WebSocket-Accept answer to a page's Sec-WebSocket-Key."""
    return base64.b64encode(hashlib.sha1(key.strip().encode() + GUID).digest()).decode()


def frame_head(opcode, n):
    """A WebSocket frame's head (final, unmasked) for an n-byte payload."""
    head = bytes([0x80 | opcode])
    if n < 126:
        return head + bytes([n])
    if n < 65536:
        return head + bytes([126]) + struct.pack(">H", n)
    return head + bytes([127]) + struct.pack(">Q", n)


def read_frame(recv, most=MAX_MESSAGE):
    """(opcode, payload) of the next WebSocket frame, unmasked; recv(n) gives exactly n bytes.
    (None, None) for a frame declaring more than `most` bytes, whose payload is never read."""
    b0, b1 = recv(2)
    n = b1 & 0x7F
    if n == 126:
        n = struct.unpack(">H", recv(2))[0]
    elif n == 127:
        n = struct.unpack(">Q", recv(8))[0]
    mask = recv(4) if b1 & 0x80 else None
    if n > most:                        # never read (or buffer) a payload that long
        return None, None
    payload = bytes(recv(n))
    if mask is not None:                # as two whole numbers: a byte at a time, a megabyte takes half a second
        key = (mask * (n // 4 + 1))[:n]
        payload = (int.from_bytes(payload, "little") ^ int.from_bytes(key, "little")).to_bytes(n, "little")
    return b0 & 0x0F, payload


def close_frame(code):
    """A close frame giving `code` (server to client: unmasked)."""
    payload = struct.pack(">H", code)
    return frame_head(OPCODE_CLOSE, len(payload)) + payload


class GpuReadback:
    """Viewer pictures read back from the GPU (frame thread only): request() downscales and
    starts the copy into pixel buffers; ready() hands back those asked for on earlier frames."""

    def __init__(self, ctx):
        self.previews = Previews(ctx)
        self.pending = []           # [(key, size, buffer, frame, fence)]

    def request(self, graph, sizes, frame):
        """sizes: {key: (instance id, box, output port)} (see Previews.request)."""
        self.previews.request(graph, sizes, frame)
        self.pending += self.previews.pending
        self.previews.pending = []

    def ready(self, frame):
        """[(key, (w, h), RGB bytes bottom row first, the frame it shows)] asked for before
        `frame` whose copies the GPU is done with (or overdue: Previews.done), so reading them
        doesn't wait on it; frame inf: all of them, waiting if need be."""
        out, keep = [], []
        for key, size, buf, asked, sync in self.pending:
            if asked >= frame or not self.previews.done(sync, asked, None if frame == math.inf else frame):
                keep.append((key, size, buf, asked, sync))
                continue
            out.append((key, size, buf.read(), asked))
            self.previews.give_back(buf)            # for the next readback of its size
        self.pending = keep
        return out

    def release(self):
        for _, _, buf, _, sync in self.pending:
            self.previews.fences.delete(sync)
            buf.release()
        self.pending = []
        self.previews.release()


class Client:
    """One page's WebSocket: the Viewer panes it shows, and the thread that sends to it."""

    def __init__(self, sock, feed):
        self.sock, self.feed = sock, feed
        self.panes = {}                 # viewer id -> (width, height)
        self.closed = False
        self._outbox = {}               # viewer id -> (head, picture bytes), newest only
        self._have = threading.Condition()
        self._thread = threading.Thread(target=self._send, name="viewer feed", daemon=True)
        self._thread.start()

    def show(self, panes):
        """The Viewer panes the page shows: {viewer id (or a Outputs window's key): (width, height)}."""
        out = {}
        for vid, size in dict(panes).items():
            try:
                w, h = (int(v) for v in size)
            except (TypeError, ValueError):
                continue
            if w >= 1 and h >= 1:
                if str(vid).startswith(MAPPING_KEY):    # a square box, whatever the canvas's shape
                    w = h = min(MAPPING_PX, -(-max(w, h) // MAPPING_STEP) * MAPPING_STEP)
                out[str(vid)] = (min(w, MAX_PANE), min(h, MAX_PANE))
        self.panes = out

    def offer(self, vid, head, data):
        """Leave a frame for the sender; True if it replaced one not yet sent (a drop)."""
        with self._have:
            dropped = vid in self._outbox
            self._outbox[vid] = (head, data)
            self._have.notify()
        return dropped

    def _send(self):
        while True:
            with self._have:
                while not self._outbox and not self.closed:
                    self._have.wait()
                if self.closed:
                    return
                items, self._outbox = list(self._outbox.items()), {}
            for vid, (head, data) in items:
                try:
                    self.sock.sendall(frame_head(OPCODE_BINARY, len(head) + len(data)) + head)
                    self.sock.sendall(data)
                except OSError:
                    self.feed.detach(self)
                    return
                self.feed.count(vid, "sent")

    def _recv(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("the page closed")
            buf += chunk
        return buf

    def serve(self):
        """Read the page's messages until it closes (on the thread that accepted it)."""
        try:
            while not self.closed:
                opcode, payload = read_frame(self._recv)
                if opcode is None:
                    self._close_frame(CLOSE_TOO_BIG)
                    break
                if opcode == OPCODE_CLOSE:
                    break
                if opcode == OPCODE_TEXT:
                    try:
                        msg = json.loads(payload.decode("utf-8"))
                    except ValueError:
                        continue
                    if isinstance(msg, dict) and isinstance(msg.get("show"), dict):
                        self.show(msg["show"])
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            self.feed.detach(self)

    def _close_frame(self, code):
        """Tell the page why it is being closed (from the reading thread; best effort)."""
        try:
            self.sock.sendall(close_frame(code))
        except OSError:
            pass

    def close(self):
        with self._have:
            self.closed = True
            self._have.notify()
        try:
            self.sock.close()
        except OSError:
            pass


class ViewerFeed:
    """Sends shown Viewers' pictures to the pages (see the module docstring). `fps` is the
    Output rate, which caps every Viewer, and `cap` File > Settings' Viewers fps, which caps them
    too (None: no cap of its own); now(): seconds, for the refresh caps. The pages attach from any
    thread; the frame thread hands collect() and request() its GPU reader."""

    def __init__(self, fps, now=time.monotonic, cap=None):
        self.fps, self.now, self.cap = fps, now, cap
        self.clients = []
        self._lock = threading.Lock()
        self._due = {}                  # viewer id -> when its next readback is due
        self._stats = {}                # viewer id -> {"sent", "dropped"}

    def rate(self, refresh_cap):
        """The fps a Viewer with this refresh cap is sent at most: its cap, the Output rate and
        File > Settings' Viewers fps, whichever is lowest."""
        return min(float(refresh_cap), float(self.fps), float(self.cap if self.cap is not None else self.fps))

    def attach(self, sock):
        """A page's WebSocket, after the handshake: a Client (call its serve() to read it)."""
        client = Client(sock, self)
        with self._lock:
            self.clients.append(client)
        return client

    def detach(self, client):
        with self._lock:
            if client in self.clients:
                self.clients.remove(client)
        client.close()

    def shown(self):
        """{viewer id (or a Outputs window's key): (width, height)} of the panes any page shows (the
        largest pane)."""
        out = {}
        with self._lock:
            clients = list(self.clients)
        for c in clients:
            for vid, (w, h) in c.panes.items():
                ow, oh = out.get(vid, (0, 0))
                out[vid] = (max(w, ow), max(h, oh))
        return out

    def status(self):
        """{viewer id: {"offered": frames handed to pages' senders, "sent": sent to pages,
        "dropped": replaced before they were sent}}, a frame shown on two pages counting twice."""
        with self._lock:
            return {k: dict(v) for k, v in self._stats.items()}

    def count(self, vid, what):
        """Count a frame "offered", "sent" or "dropped" for a Viewer (status())."""
        with self._lock:
            stats = self._stats.setdefault(vid, {"offered": 0, "sent": 0, "dropped": 0})
            stats[what] += 1

    def collect(self, reader, n):
        """Before frame n is drawn (frame thread): send the pages the readbacks asked for after
        earlier frames. `reader`: a GpuReadback, made on the frame thread. Done here and not
        after the frame, where mapping a pixel buffer waits for the driver to finish the passes
        the frame has just queued (#505: 2 to 8 ms a frame with four Viewers)."""
        for vid, size, data, frame in reader.ready(n):
            self._offer(vid, size, data, frame)

    def _offer(self, vid, size, data, frame):
        """Leave the picture of frame `frame` with the sender of every page that shows `vid`."""
        with self._lock:
            clients = list(self.clients)
        name = vid.encode("utf-8")
        head = struct.pack("<4I", *size, frame, len(name)) + name
        for c in clients:
            if vid not in c.panes:
                continue
            self.count(vid, "offered")
            if c.offer(vid, head, data):
                self.count(vid, "dropped")

    def request(self, reader, graph, viewers, n):
        """After frame n (frame thread): ask `reader` for the readbacks that are due; collect()
        sends them before the next frame is drawn. viewers: Host.viewers()."""
        shown = self.shown()
        now, sizes = self.now(), {}
        for vid, box in shown.items():
            info = viewers.get(vid)
            if not info or not info.get("shows"):
                continue
            period = 1.0 / max(1.0, self.rate(info["refresh_cap"]))
            due = self._due.get(vid, -math.inf)
            if now + 0.5 / self.fps < due:
                continue
            self._due[vid] = due + period if now - due < period else now + period
            iid, port = info["shows"]
            if "mapping" in info and graph.shown(iid, port) is None:    # a Router on no input, say: the
                self._offer(vid, (0, 0), b"", n)                        # Mapping reads black there
                continue
            sizes[vid] = (iid, box, port)
        self._due = {k: v for k, v in self._due.items() if k in shown}
        if sizes:
            reader.request(graph, sizes, n)

    def close(self):
        with self._lock:
            clients, self.clients = list(self.clients), []
        for c in clients:
            c.close()

