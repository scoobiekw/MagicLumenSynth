"""A web controller for MagicLumenSynth: a page a tablet opens in its browser, in place of TouchOSC
(scoobiekw/MagicLumenSynth#682: a throwaway prototype for the epic #681, not for merging).

Its own small HTTP server, on every network (the app's page server stays on 127.0.0.1: its /api can
quit the app and change settings):

    GET /                the controller page (web_controller.html)
    GET /manifest.json   for Add to Home Screen (standalone, landscape)
    GET /layout          what the page shows, as JSON (layout()): the patch's Perform view and its
                         PTZ cameras (NDI In, or any module with pan/tilt/zoom speeds and presets)
    GET /ws              a WebSocket (RFC 6455; the framing is viewer_feed.py's)

The WebSocket, text frames of JSON both ways:
    page -> host   [[address, [args]], ...]  control messages, one frame per animation frame at most.
                   They go the OSC server's way (OscServer.handle_many, on the frame thread at the
                   start of the next frame, Host.at_next_frame), so they act exactly as OSC does.
    host -> page   {"values": {address: [args]}}  what changed among the addresses the layout shows,
                   at most FEEDBACK_HZ a second; everything on connect ({"values", "full": true}).

Feedback never runs on the frame thread: one sender thread, for every page at once, asks the Host
for the layout's parameters alone (Host.controls_of, a few dozen, under the host's lock for a
moment), diffs them for each page and sends what changed. The research (#681) measured OSC
feedback's per-target work and OSCQuery's once-a-second tree on the frame thread costing frames;
this is the alternative under test. At most MAX_CLIENTS pages at once (a main and a backup, the
maintainer's expectation, with room to spare).

While a page is connected, a line a second goes to the log, "web controller stats {...}" (JSON): the
frames of that second (count, fps, mean and worst work in ms, late frames: a gap over 1.5 frames),
and for each page the messages it sent that second, its feedback frames and bytes, and the round
trip it last timed (the page pings every 2 s and reports what it measured).
"""
import json
import logging
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer

from .advertise import lan_addresses
from .host import PARAM_ADDRESS
from .host import TAP
from .viewer_feed import OPCODE_CLOSE
from .viewer_feed import OPCODE_PING
from .viewer_feed import OPCODE_PONG
from .viewer_feed import OPCODE_TEXT
from .viewer_feed import accept_key
from .viewer_feed import close_frame
from .viewer_feed import frame_head
from .viewer_feed import read_frame

log = logging.getLogger(__name__)

PORT = 9013                     # after OSCQuery's 9012; LUMENSYNTH_CONTROLLER_PORT sets another, 0 any free one
MAX_CLIENTS = 4
FEEDBACK_HZ = 30
PRESETS = 8                     # preset buttons per camera
PAGE = os.path.join(os.path.dirname(__file__), "web_controller.html")
MANIFEST = {"name": "MagicLumenSynth controller", "short_name": "Lumen", "display": "standalone",
            "orientation": "landscape", "background_color": "#101010", "theme_color": "#101010", "start_url": "/"}


def _label(entry, inst, p):
    return str(entry.get("name") or p.name or p.id.replace("_", " ").capitalize())


def layout(host):
    """{"title", "controls": [{"kind": fader|choice|trigger|toggle, "label", "address", "norm"?,
    "choices"?}], "cameras": [{"id", "name", "address"}], "tap", "watch": [[instance, parameter]]}:
    the page's controls, and the parameters whose values it shows (feedback)."""
    controls, cameras, watch = [], [], set()
    with host.lock:
        patch = host.patch()
        instances = dict(host.graph.instances) if host.graph else {}
        for entry in patch.get("perform") or []:
            iid, pid = entry["param"]
            found = host.resolve(PARAM_ADDRESS.format(instance=iid, param=pid))
            if found is None:
                continue
            inst, p, _ = found
            address = PARAM_ADDRESS.format(instance=iid, param=pid)
            c = {"label": _label(entry, inst, p), "address": address}
            if p.type == "float":
                c.update(kind="fader", norm=address + "/norm")
            elif p.type == "choice":
                c.update(kind="choice", choices=list(p.choices))
            elif p.type in ("toggle", "trigger"):
                c.update(kind=p.type)
            else:
                continue
            controls.append(c)
            watch.add((inst.id, p.id))
        for inst in instances.values():
            m = inst.manifest
            need = ("pan_speed", "tilt_speed", "zoom_speed", "pan_mode", "tilt_mode", "zoom_mode", "recall", "store")
            if all(m.parameter(n) is not None for n in need):
                cameras.append({"id": inst.id, "name": inst.name or inst.id,
                                "address": PARAM_ADDRESS.format(instance=inst.id, param="")[:-1]})
    return {"title": patch.get("name") or "MagicLumenSynth", "controls": controls, "cameras": cameras,
            "tap": TAP, "presets": PRESETS, "watch": sorted(watch)}


class Client:
    """One page's WebSocket: what it was last sent, and a lock for writing to it."""

    def __init__(self, sock, peer):
        self.sock, self.peer = sock, peer
        self.last = {}                  # address -> args last sent
        self.wlock = threading.Lock()
        self.closed = False
        self.received = 0
        self.window = {"msgs": 0, "fb_frames": 0, "fb_bytes": 0}     # this second's, for the stats
        self.rtt = None                 # ms, the page's last ping round trip

    def send_text(self, obj):
        data = json.dumps(obj, separators=(",", ":")).encode()
        with self.wlock:
            if self.closed:
                return
            try:
                self.sock.sendall(frame_head(OPCODE_TEXT, len(data)) + data)
                self.window["fb_frames"] += 1
                self.window["fb_bytes"] += len(data)
            except OSError:
                self.closed = True

    def send_raw(self, data):
        with self.wlock:
            try:
                self.sock.sendall(data)
            except OSError:
                self.closed = True

    def recv(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("closed")
            buf += chunk
        return buf


class WebController:
    """The controller's server and its feedback thread. `osc` is the app's OscServer: messages go
    its way. start() returns False with `error` set if the port can't be had."""

    def __init__(self, host, osc, meter=None):
        self.host, self.osc, self.meter = host, osc, meter      # meter: the app's live.FrameMeter, for the stats
        self.clients = []
        self.lock = threading.Lock()
        self.server = None
        self.port = None
        self.error = ""
        self._layout = None
        self._layout_at = 0.0
        self._stop = threading.Event()
        self.sent_frames = 0

    # ------------------------------------------------------------ layout
    def current_layout(self, fresh=False):
        """layout(host), made again at most once a second (a patch edit shows within a second)."""
        if fresh or self._layout is None or time.monotonic() - self._layout_at > 1.0:
            self._layout, self._layout_at = layout(self.host), time.monotonic()
        return self._layout

    # ------------------------------------------------------------ server
    def start(self, port=None):
        if port is None:
            port = int(os.environ.get("LUMENSYNTH_CONTROLLER_PORT", PORT))
        handler = _handler(self)
        for p in (port, 0):
            try:
                self.server = ThreadingHTTPServer(("0.0.0.0", p), handler)
                break
            except OSError as e:
                self.error = f"Can't serve the web controller on TCP {p}: {e}"
        if self.server is None:
            return False
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self.error = ""
        threading.Thread(target=self.server.serve_forever, daemon=True, name="web controller").start()
        threading.Thread(target=self._feedback_loop, daemon=True, name="web controller feedback").start()
        threading.Thread(target=self._stats_loop, daemon=True, name="web controller stats").start()
        return True

    def urls(self):
        return [f"http://{ip}:{self.port}/" for ip in lan_addresses()] or [f"http://127.0.0.1:{self.port}/"]

    def close(self):
        self._stop.set()
        with self.lock:
            clients, self.clients = self.clients, []
        for c in clients:
            c.send_raw(close_frame(1001))
            c.closed = True
            try:
                c.sock.close()
            except OSError:
                pass
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def status(self):
        with self.lock:
            return {"port": self.port, "urls": self.urls() if self.port else [], "clients": [c.peer for c in self.clients],
                    "error": self.error}

    # ------------------------------------------------------------ a page's WebSocket
    def attach(self, sock, peer):
        """Serve one page's WebSocket (after the handshake) until it closes. False: too many."""
        with self.lock:
            if len(self.clients) >= MAX_CLIENTS:
                return False
            client = Client(sock, peer)
            self.clients.append(client)
        log.info("web controller: %s connected", peer)
        try:
            self._full(client)
            self._serve(client)
        finally:
            with self.lock:
                if client in self.clients:
                    self.clients.remove(client)
            client.closed = True
            log.info("web controller: %s gone", peer)
        return True

    def _serve(self, client):
        sock = client.sock
        sock.settimeout(30.0)               # the page pings every few seconds
        while not client.closed and not self._stop.is_set():
            try:
                opcode, payload = read_frame(client.recv)
            except (OSError, ConnectionError, ValueError):
                return
            if opcode is None or opcode == OPCODE_CLOSE:
                client.send_raw(close_frame(1000))
                return
            if opcode == OPCODE_PING:
                client.send_raw(frame_head(OPCODE_PONG, len(payload)) + payload)
                continue
            if opcode != OPCODE_TEXT:
                continue
            try:
                msg = json.loads(payload)
            except ValueError:
                continue
            if isinstance(msg, dict):       # {"ping": t}: answered at once, so the page can time the round trip
                if "ping" in msg:
                    client.send_text({"pong": msg["ping"]})
                if isinstance(msg.get("rtt"), (int, float)):
                    client.rtt = round(float(msg["rtt"]), 1)
                if msg.get("sync"):
                    self._full(client)
                continue
            messages = [(str(m[0]), list(m[1]) if len(m) > 1 else [], None) for m in msg
                        if isinstance(m, list) and m and isinstance(m[0], str)]
            if not messages:
                continue
            client.received += len(messages)
            client.window["msgs"] += len(messages)
            try:                            # the OSC server's way: on the frame thread, as one batch
                self.host.at_next_frame(lambda: self.osc.handle_many(messages))
            except Exception:
                log.exception("web controller batch")

    # ------------------------------------------------------------ feedback
    def _values(self):
        lay = self.current_layout()
        keys = {tuple(k) for k in lay["watch"]}
        if not keys:
            return {}
        return {a: list(v) for a, v in self.host.controls_of(keys)}

    def _full(self, client):
        values = self._values()
        client.last = dict(values)
        client.send_text({"values": values, "full": True, "layout": self.current_layout()})

    def _feedback_loop(self):
        period = 1.0 / FEEDBACK_HZ
        while not self._stop.wait(period):
            with self.lock:
                clients = [c for c in self.clients if not c.closed]
            if not clients:
                continue
            try:
                values = self._values()
            except Exception:
                log.exception("web controller feedback")
                continue
            for c in clients:
                diff = {a: v for a, v in values.items() if c.last.get(a) != v}
                if diff:
                    c.last.update(diff)
                    c.send_text({"values": diff})
                    self.sent_frames += 1


    # ------------------------------------------------------------ stats (the prototype's recorder)
    def _new_frames(self, after):
        """The meter's frames that started after `after` (time.perf_counter's clock, run_live's):
        [(start, seconds of work)]. Its window is half a second, so this is read 5 times a second."""
        m = self.meter
        if m is None:
            return []
        with m._lock:                   # a prototype: the meter's own window, read in place
            return [f for f in m._frames if f[0] > after]

    def _summary(self, frames):
        if not frames:
            return {"count": 0}
        target = self.meter.target
        works = [w * 1000 for _, w in frames]
        gaps = [b[0] - a[0] for a, b in zip(frames, frames[1:])]
        return {"count": len(frames), "target": target, "work_ms": round(sum(works) / len(works), 2),
                "worst_ms": round(max(works), 2), "late": sum(g > 1.5 / target for g in gaps),
                "worst_gap_ms": round(max(gaps) * 1000, 1) if gaps else None}

    def _stats_loop(self):
        seen, frames, ticks = time.perf_counter(), [], 0
        while not self._stop.wait(0.2):
            try:
                fresh = self._new_frames(seen)
            except Exception:           # never let the recorder take anything down
                fresh = []
            if fresh:
                seen = fresh[-1][0]
                frames += fresh
            ticks += 1
            if ticks < 5:
                continue
            ticks = 0
            with self.lock:
                clients = list(self.clients)
            if clients:
                pages = []
                for c in clients:
                    w, c.window = c.window, {"msgs": 0, "fb_frames": 0, "fb_bytes": 0}
                    pages.append({"peer": c.peer, "rtt_ms": c.rtt, **w})
                frames_out = self._summary(frames) if self.meter is not None else None
                log.info("web controller stats %s",
                         json.dumps({"frames": frames_out, "pages": pages}, separators=(",", ":")))
            frames = []


def _handler(controller):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, status, body, kind):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path == "/ws":
                return self._socket()
            if path == "/":
                with open(PAGE, "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if path == "/manifest.json":
                return self._send(200, json.dumps(MANIFEST).encode(), "application/manifest+json")
            if path == "/layout":
                return self._send(200, json.dumps(controller.current_layout(True)).encode(), "application/json")
            self._send(404, b"not found", "text/plain")

        def _socket(self):
            key = self.headers.get("Sec-WebSocket-Key")
            if not key or "websocket" not in (self.headers.get("Upgrade") or "").lower():
                return self._send(400, b"a WebSocket", "text/plain")
            if len(controller.clients) >= MAX_CLIENTS:
                return self._send(503, b"too many controllers", "text/plain")
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept_key(key))
            self.end_headers()
            self.wfile.flush()
            sock = self.connection
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            controller.attach(sock, f"{self.client_address[0]}:{self.client_address[1]}")
            self.close_connection = True

    return Handler
