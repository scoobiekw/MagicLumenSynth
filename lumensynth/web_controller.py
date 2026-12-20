"""The web controller (scoobiekw/MagicLumenSynth#684, part of the epic #681): a page a tablet opens
in its browser, from the QR code in File > Settings > Web controller, to play the patch beside or in
place of TouchOSC, with no app to buy.

Its own small HTTP server, on every network, while File > Settings > Web controller is on
(settings.read_controller; its port is the "controller" one, settings.DEFAULT_PORTS). It serves
the controller page and nothing else: the app's page server stays on 127.0.0.1, since its /api
can quit the app and change settings. Every request carries the pairing code (?k=CODE, in the QR
code's link); one without it is refused, and an address that keeps guessing is refused outright
for a while (FAILS within FAIL_WINDOW s).

    GET /?k=CODE               the controller page (web_controller.html)
    GET /manifest.json?k=CODE  for Add to Home Screen: standalone, landscape, starting at the link
    GET /ws?k=CODE             a WebSocket (RFC 6455; the framing is viewer_feed.py's)

The WebSocket carries text frames of JSON, one object each (protocol PROTOCOL):

    page -> host
      {"osc": [[address, [args]], ...]}   control messages, OSC's vocabulary (the addresses
                    TouchOSC and the layout use). They go the OSC server's way, on the frame thread
                    at the start of the next frame (Host.at_next_frame, OscServer.handle_many), so
                    they act exactly as OSC does, the OSC input switch included.
                    /lumensynth/sync is the OSC tablets' own and is dropped: send "sync".
      {"subscribe": [address, ...]}   the addresses whose values the page shows (it replaces the
                    last list; at most MAX_SUBSCRIBED); answered with their values, "full".
      {"sync": true}    every subscribed value again, "full" (a page back from the background:
                    the Host's value wins), and the layout.
      {"ping": t}       answered at once with {"pong": t}, so the page can time the round trip;
      {"rtt": ms}       the round trip it measured, shown in File > Settings.
    host -> page
      {"hello": {"protocol", "layout"}}   on connect.
      {"layout": {...}}   the layout again when it changes (layout(): the Perform view and the
                    PTZ cameras), checked once every LAYOUT_EVERY s.
      {"values": {address: [args]}, "full"?: true}   what changed among the page's subscribed
                    addresses, at most FEEDBACK_HZ a second; all of them when "full".
      {"pong": t}

Feedback never runs on the frame thread: one sender thread, for every page at once, asks the Host
for the subscribed parameters alone (Host.controls_of, a few dozen, under the host's lock for a
moment), diffs them for each page and sends what changed. At most MAX_CLIENTS pages at once (the
maintainer expects two: a main tablet and a backup). The P0 prototype (#682) measured 1 or 2 pages
at 60-120 messages a second adding no measurable frame work on the Performance instrument at
1080p60, where OSC feedback adds 1.5-3 ms.
"""
import hmac
import json
import logging
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs
from urllib.parse import quote
from urllib.parse import urlsplit

from .advertise import lan_addresses
from .advertise import route_to
from .host import PARAM_ADDRESS
from .host import TAP
from .osc import SYNC
from .osc import address_key
from .viewer_feed import OPCODE_CLOSE
from .viewer_feed import OPCODE_PING
from .viewer_feed import OPCODE_PONG
from .viewer_feed import OPCODE_TEXT
from .viewer_feed import accept_key
from .viewer_feed import close_frame
from .viewer_feed import frame_head
from .viewer_feed import read_frame

log = logging.getLogger(__name__)

PORT = 9013                     # after OSCQuery's 9012 (settings.DEFAULT_PORTS["controller"])
PROTOCOL = 1
MAX_CLIENTS = 4                 # a main and a backup, with room to spare
FEEDBACK_HZ = 30
LAYOUT_EVERY = 1.0              # s between looks at whether the layout changed
MAX_SUBSCRIBED = 512            # addresses a page may subscribe to
MAX_BATCH = 256                 # control messages in one frame from a page
IDLE = 20.0                     # s a page may say nothing before it counts as gone (it pings every 2 s)
SEND_WAIT = 1.0                 # s a send may block (a page whose Wi-Fi went) before that page is dropped
FAILS, FAIL_WINDOW = 10, 60.0   # wrong pairing codes from one address before it is refused for a while
CLOSE_GOING, CLOSE_FULL, CLOSE_CODE = 1001, 1013, 4001      # WebSocket close codes: stopping, too many, new code
PRESETS = 8                     # preset buttons per camera
ROUTE_PROBE = "10.255.255.255"  # an address no packet goes to: asks which network the default route takes
CAMERA_PARAMS = ("pan_speed", "tilt_speed", "zoom_speed", "pan_mode", "tilt_mode", "zoom_mode", "recall", "store")
PAGE = os.path.join(os.path.dirname(__file__), "web_controller.html")
REFUSED_PAGE = ("<!DOCTYPE html><meta name=viewport content='width=device-width'><title>MagicLumenSynth controller</title>"
                "<body style='font:18px system-ui;background:#101010;color:#eee;padding:2em'><h1>Not paired</h1>"
                "<p>Open this controller from the QR code in MagicLumenSynth's File &gt; Settings &gt; Web controller. "
                "Its link carries the pairing code; a link without it, or with an old one, is refused.</p>")


def controller_url(host, port, code):
    """The link the QR code gives: the page at `host`:`port` with the pairing code."""
    return f"http://{host}:{port}/?k={quote(code)}"


def manifest(code):
    """The Home Screen manifest: it starts at the link, code and all (a Home Screen app has
    storage of its own, so the code can't come from the browser's)."""
    return {"name": "MagicLumenSynth controller", "short_name": "Lumen", "display": "standalone",
            "orientation": "landscape", "background_color": "#101010", "theme_color": "#101010",
            "start_url": f"/?k={quote(code)}", "scope": "/"}


def _label(entry, p):
    return str(entry.get("name") or p.name or p.id.replace("_", " ").capitalize())


def layout(host, title=None):
    """What the page shows, as plain data (the page draws it; a later layout document, #688, can
    stand in for it): {"title", "controls": [{"kind": "fader"|"choice"|"toggle"|"trigger",
    "label", "address", "norm"? (a fader's 0-1 address), "choices"?}], "cameras": [{"id", "name",
    "address"}] (modules with pan, tilt and zoom speeds and presets: NDI In's PTZ), "tap",
    "presets"}. The controls are the Perform view's, in its order."""
    controls, cameras = [], []
    entries = host.perform()
    with host.lock:
        for entry in entries:
            iid, pid = entry["param"]
            address = PARAM_ADDRESS.format(instance=iid, param=pid)
            found = host.resolve(address)
            if found is None:
                continue
            inst, p, _ = found
            address = PARAM_ADDRESS.format(instance=inst.id, param=p.id)
            c = {"label": _label(entry, p), "address": address}
            if p.type == "float":
                c.update(kind="fader", norm=address + "/norm")
            elif p.type == "choice":
                c.update(kind="choice", choices=[str(ch) for ch in p.choices])
            elif p.type in ("toggle", "trigger"):
                c.update(kind=p.type)
            else:
                continue
            controls.append(c)
        for inst in (host.graph.instances.values() if host.graph else ()):
            if all(inst.manifest.parameter(n) is not None for n in CAMERA_PARAMS):
                cameras.append({"id": inst.id, "name": inst.name or inst.id,
                                "address": PARAM_ADDRESS.format(instance=inst.id, param="")[:-1]})
    return {"title": title or "MagicLumenSynth", "controls": controls, "cameras": cameras, "tap": TAP,
            "presets": PRESETS}


def _arg(v):
    """A control message's argument as the OSC server takes it, or None for one it can't be."""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float, str)):
        return v
    return None


def messages_of(raw):
    """The page's {"osc": [...]} as OscServer.handle_many takes it, [(address, [args], None)]:
    well-formed messages alone, at most MAX_BATCH, without /lumensynth/sync (the OSC tablets'
    resync: it would resend everything to every one of them). The sender is None, so OSC feedback
    never takes the page for an OSC tablet."""
    out = []
    if not isinstance(raw, list):
        return out
    for m in raw[:MAX_BATCH]:
        if not (isinstance(m, list) and m and isinstance(m[0], str) and m[0].startswith("/")):
            continue
        args = m[1] if len(m) > 1 and isinstance(m[1], list) else []
        args = [_arg(a) for a in args]
        if None in args or address_key(m[0]) == SYNC:
            continue
        out.append((m[0], args, None))
    return out


class Client:
    """One page's WebSocket: what it subscribed to and was last sent, and a lock for writing."""

    def __init__(self, sock, peer, code):
        self.sock, self.peer, self.code = sock, peer, code
        self.subs = {}                  # lower-case address -> the page's spelling
        self.params = set()             # {(instance id, parameter id)} the subscriptions show
        self.last = {}                  # lower-case address -> args last sent
        self.lock = threading.Lock()    # subs, params and last: the feedback thread reads them
        self.wlock = threading.Lock()
        self.closed = False
        self.received = 0               # control messages taken
        self.rtt = None                 # ms: the page's last ping round trip

    def send(self, obj):
        data = json.dumps(obj, separators=(",", ":")).encode()
        self.send_raw(frame_head(OPCODE_TEXT, len(data)) + data)

    def send_raw(self, data):
        with self.wlock:
            if self.closed:
                return
            try:
                self.sock.sendall(data)
            except OSError:             # gone, or its Wi-Fi went and SEND_WAIT passed: a frame
                self.drop()             # half sent can't be finished, so it is closed

    def drop(self):
        self.closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass


class WebController:
    """The web controller's server and its feedback thread. `osc` is the app's OscServer: the
    page's messages go its way. `title()`: the running patch's name, for the page. start() returns
    False with `error` set if the port can't be had; stop() ends it and every page."""

    def __init__(self, host, osc, code, title=lambda: None):
        self.host, self.osc, self.code, self.title = host, osc, code, title
        self.clients = []
        self.lock = threading.Lock()
        self.server = None
        self.port = None
        self.error = ""
        self._stop = threading.Event()
        self._layout = None
        self._fails = {}                # ip -> [times of wrong codes]
        self.old_code = None            # the code before New code: refused, but never counted as a guess
        self.feedback_frames = 0

    # ------------------------------------------------------------ the server
    def start(self, port, bind="0.0.0.0"):
        """Serve on `port` (0: any free one) on every network (`bind`: tests give 127.0.0.1).
        True if it serves."""
        self.stop()
        try:
            server = ThreadingHTTPServer((bind, port), _handler(self))
        except OSError as e:
            self.error = f"Can't serve the web controller on TCP port {port}: {e}"
            return False
        server.daemon_threads = True
        self.server, self.port, self.error = server, server.server_address[1], ""
        self._stop = threading.Event()
        threading.Thread(target=server.serve_forever, daemon=True, name="web controller").start()
        threading.Thread(target=self._feedback_loop, args=(self._stop,), daemon=True,
                         name="web controller feedback").start()
        log.info("web controller on TCP %d", self.port)
        return True

    def stop(self):
        """Stop serving; every page is told so and closed. Also clears an error a start left."""
        self._stop.set()
        self.error = ""
        server, self.server = self.server, None
        self._close_clients(CLOSE_GOING)
        if server is not None:
            server.shutdown()
            server.server_close()
            log.info("web controller stopped")

    close = stop

    def set_code(self, code):
        """Pair with `code` from now on: the pages paired with the old one are closed."""
        if code != self.code:
            self.old_code = self.code
        self.code = code
        self._close_clients(CLOSE_CODE, lambda c: c.code != code)

    def _close_clients(self, why, which=lambda c: True):
        with self.lock:
            gone = [c for c in self.clients if which(c)]
            self.clients = [c for c in self.clients if c not in gone]
        for c in gone:
            c.send_raw(close_frame(why))
            c.drop()

    def urls(self):
        """The page's link on each of this computer's networks (the first is the QR code's)."""
        if not self.port:
            return []
        ips = lan_addresses()
        first = route_to(ROUTE_PROBE)       # the network the default route leaves by: a virtual
        if first in ips:                    # adapter's (Hyper-V, WSL) is rarely the tablet's
            ips = [first] + [ip for ip in ips if ip != first]
        return [controller_url(ip, self.port, self.code) for ip in ips or ["127.0.0.1"]]

    def status(self):
        """{"running", "port", "error", "urls", "clients": [{"peer", "rtt_ms", "messages"}]}."""
        with self.lock:
            clients = [{"peer": c.peer, "rtt_ms": c.rtt, "messages": c.received} for c in self.clients]
        running = self.server is not None
        return {"running": running, "port": self.port if running else None, "error": self.error,
                "urls": self.urls() if running else [], "clients": clients}

    # ------------------------------------------------------------ pairing
    def paired(self, ip, code):
        """Whether `code` is the pairing code; a wrong one counts against `ip`, and an `ip` with
        FAILS wrong ones in the last FAIL_WINDOW s is refused whatever it sends."""
        now = time.monotonic()
        with self.lock:
            fails = [t for t in self._fails.get(ip, ()) if now - t < FAIL_WINDOW]
            if len(fails) >= FAILS:
                self._fails[ip] = fails
                return False
            ok = isinstance(code, str) and hmac.compare_digest(code.upper().encode(), self.code.encode())
            if not ok and self.is_old(code):    # a page left open from before New code: not a guess
                return False
            if not ok:
                fails.append(now)
            if fails:
                self._fails[ip] = fails
            else:
                self._fails.pop(ip, None)
            if len(self._fails) > 1000:             # a sweep of addresses: keep the latest
                self._fails = dict(list(self._fails.items())[-100:])
        return ok

    def is_old(self, code):
        """Whether `code` is the one New code replaced."""
        return bool(self.old_code) and isinstance(code, str) and hmac.compare_digest(code.upper().encode(),
                                                                                       self.old_code.encode())

    # ------------------------------------------------------------ layout
    def current_layout(self):
        return layout(self.host, self.title())

    # ------------------------------------------------------------ a page's WebSocket
    def full(self):
        with self.lock:
            return len(self.clients) >= MAX_CLIENTS

    def attach(self, sock, peer, code):
        """Serve one page's WebSocket (after the handshake) until it closes. False: too many."""
        client = Client(sock, peer, code)
        with self.lock:
            if len(self.clients) >= MAX_CLIENTS or self.server is None:
                client.send_raw(close_frame(CLOSE_FULL))
                return False
            self.clients.append(client)
        log.info("web controller: %s connected", peer)
        try:
            sock.settimeout(SEND_WAIT)
            client.send({"hello": {"protocol": PROTOCOL, "layout": self._layout or self.current_layout()}})
            self._serve(client)
        finally:
            with self.lock:
                if client in self.clients:
                    self.clients.remove(client)
            client.drop()
            log.info("web controller: %s gone", peer)
        return True

    def _recv(self, client):
        """recv(n) for read_frame: exactly n bytes, waiting out the socket's short timeout (it is
        short for sends) until IDLE s pass with nothing, or the server stops."""
        stop = self._stop

        def recv(n):
            buf, heard = b"", time.monotonic()
            while len(buf) < n:
                if client.closed or stop.is_set():
                    raise ConnectionError("closed")
                try:
                    chunk = client.sock.recv(n - len(buf))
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

    def _serve(self, client):
        recv = self._recv(client)
        while not client.closed:
            try:
                opcode, payload = read_frame(recv)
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
            if isinstance(msg, dict):
                self.handle(client, msg)

    def handle(self, client, msg):
        """One message from a page (see the module docstring)."""
        if "ping" in msg:
            client.send({"pong": msg["ping"]})
        if isinstance(msg.get("rtt"), (int, float)) and not isinstance(msg["rtt"], bool):
            client.rtt = round(float(msg["rtt"]), 1)
        if "subscribe" in msg:
            self.subscribe(client, msg["subscribe"])
            self.send_full(client)
        if msg.get("sync"):
            client.send({"layout": self._layout or self.current_layout()})
            self.send_full(client)
        messages = messages_of(msg.get("osc"))
        if messages:
            client.received += len(messages)
            try:                            # the OSC server's way: on the frame thread, as one batch
                self.host.at_next_frame(lambda: self.osc.handle_many(messages))
            except Exception:
                log.exception("web controller: a page's messages")

    def subscribe(self, client, addresses):
        """The page shows `addresses` (a list; at most MAX_SUBSCRIBED): those the host has as a
        parameter's (or a Group Control's) are fed back."""
        subs, params = {}, set()
        if isinstance(addresses, list):
            with self.host.lock:
                for a in addresses[:MAX_SUBSCRIBED]:
                    if not isinstance(a, str):
                        continue
                    found = self.host.resolve(a)
                    if found is not None:
                        subs[a.lower()] = a
                        params.add((found[0].id, found[1].id))
        with client.lock:
            client.subs, client.params, client.last = subs, params, {}

    # ------------------------------------------------------------ feedback
    def _values(self, params):
        """{lower-case address: args} of `params`' feedback (Host.controls_of)."""
        if not params:
            return {}
        return {a.lower(): list(v) for a, v in self.host.controls_of(params)}

    def send_full(self, client):
        with client.lock:
            params = set(client.params)
        values = self._values(params)
        with client.lock:
            mine = {a: values[a] for a in client.subs if a in values}
            client.last = dict(mine)
            out = {client.subs[a]: v for a, v in mine.items()}
        client.send({"values": out, "full": True})

    def feedback_once(self, values=None):
        """Send each page what changed among its subscribed values since it was last sent them."""
        with self.lock:
            clients = [c for c in self.clients if not c.closed]
        if not clients:
            return
        if values is None:
            params = set()
            for c in clients:
                with c.lock:
                    params |= c.params
            values = self._values(params)
        for c in clients:
            with c.lock:
                diff = {a: values[a] for a in c.subs if a in values and c.last.get(a) != values[a]}
                c.last.update(diff)
                out = {c.subs[a]: v for a, v in diff.items()}
            if out:
                c.send({"values": out})
                self.feedback_frames += 1

    def layout_once(self):
        """Look at the layout; if it changed, send it to every page."""
        lay = self.current_layout()
        if lay == self._layout:
            return
        self._layout = lay
        with self.lock:
            clients = [c for c in self.clients if not c.closed]
        for c in clients:
            c.send({"layout": lay})

    def _feedback_loop(self, stop):
        period, looked = 1.0 / FEEDBACK_HZ, 0.0
        while not stop.wait(period):
            try:
                if time.monotonic() - looked >= LAYOUT_EVERY:
                    looked = time.monotonic()
                    self.layout_once()
                self.feedback_once()
            except Exception:           # the patch went mid-look, say: never the thread
                log.exception("web controller feedback")


def _handler(controller):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "MagicLumenSynth"

        def log_message(self, fmt, *args):      # quiet
            pass

        def _send(self, status, body, kind):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path not in ("/", "/manifest.json", "/ws"):
                return self._send(404, b"not found", "text/plain")
            code = (parse_qs(url.query).get("k") or [""])[0]
            if url.path == "/ws" and controller.is_old(code):
                return self._socket(None)           # told so in the WebSocket, so the page stops retrying
            if not controller.paired(self.client_address[0], code):
                self.close_connection = True
                return self._send(403, REFUSED_PAGE.encode(), "text/html; charset=utf-8")
            if url.path == "/ws":
                return self._socket(code.upper())
            if url.path == "/":
                with open(PAGE, "rb") as f:         # its manifest link carries the code (a known-good one)
                    page = f.read().replace(b"__CODE__", quote(controller.code).encode())
                return self._send(200, page, "text/html; charset=utf-8")
            self._send(200, json.dumps(manifest(controller.code)).encode(), "application/manifest+json")

        def _socket(self, code):
            key = self.headers.get("Sec-WebSocket-Key")
            if not key or "websocket" not in (self.headers.get("Upgrade") or "").lower():
                return self._send(400, b"a WebSocket", "text/plain")
            if controller.full():
                return self._send(503, b"too many controllers", "text/plain")
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept_key(key))
            self.end_headers()
            self.wfile.flush()
            sock = self.connection
            self.close_connection = True
            if code is None:                        # the old code: closed at once with CLOSE_CODE
                self.wfile.write(close_frame(CLOSE_CODE))
                return
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            controller.attach(sock, f"{self.client_address[0]}:{self.client_address[1]}", code)
            self.close_connection = True

    return Handler
