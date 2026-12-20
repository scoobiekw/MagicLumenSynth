"""The web controller (scoobiekw/MagicLumenSynth#684, part of the epic #681): a page a tablet opens
in its browser, from the QR code in File > Settings > Web controller, to play the patch beside or in
place of TouchOSC, with no app to buy. The page draws the patch's TouchOSC layout (#685): the tree
the TouchOSC server serves (touchosc_wire.tree of App.served_touchosc_layout's XML), at 1024 x 768
scaled to the screen, and runs its controls' scripts as JavaScript ports of touchosc_export's Lua.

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
      {"osc": [[address, [args]], ...]}   control messages, OSC's vocabulary (the layout's own
                    addresses, as TouchOSC sends them). They go the OSC server's way, on the frame
                    thread at the start of the next frame (Host.at_next_frame, OscServer.handle_many),
                    so they act exactly as OSC does, the OSC input switch included.
                    /lumensynth/sync is the OSC tablets' own and is dropped: send "sync".
      {"sync": true | [id, ...], "have"?: version, "epoch"?: epoch}   the values the layout listens on again, "full"
                    (a page back from the background: the Host's value wins); with ids (a tab row's
                    /lumensynth/sync <id> ...) those at /lumensynth/<id>/... alone. With "have", the
                    layout too unless the page has that version of this run's layouts, "epoch" (a layout is
                    megabytes; versions count again from 0 when the app starts again).
      {"ping": t}       answered at once with {"pong": t}, so the page can time the round trip;
      {"rtt": ms}       the round trip it measured, shown in File > Settings.
    host -> page
      {"hello": {"protocol", "version", "epoch"}}   on connect; the page answers with a sync and "have".
      {"layout": {"version", "epoch", "title", "size", "root", "scripts"}}   the whole layout: the root node
                    as touchosc_wire.tree gives it ([id, type, properties, values, messages,
                    children]), each script property's text an index into "scripts" (they repeat
                    hundreds of times). Sent when its shape changes (a control came or went).
      {"update": {"version", "nodes", "scripts"}}   nodes that changed alone (a label renamed, a
                    colour changed), as TouchOSC gets a "u" of each (touchosc_serve.py).
      {"values": {address: [args]}, "full"?: true}   what changed among the addresses the layout
                    listens on (its OSC messages that receive), at most FEEDBACK_HZ a second; all of
                    them when "full".
      {"pong": t}

Feedback never runs on the frame thread, and lists what TouchOSC's OSC feedback would (feedback.py):
the parameters a batch of messages set (Host.control_listeners notes them; Host.controls_of lists
them), what moves with no edit (Host.moving_controls) at FEEDBACK_HZ, and every value once every
LIST_EVERY s (labels, a Matrix's /loops and Salvo, a Router's inputs); one sender thread, for every
page at once, diffs them for each page and sends what changed. At most MAX_CLIENTS pages at once
(the maintainer expects two: a main tablet and a backup).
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

from . import touchosc_export
from . import touchosc_wire
from .advertise import lan_addresses
from .advertise import route_to
from .messages import PREFIX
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
PROTOCOL = 2                    # 2: the TouchOSC layout's tree (#685); 1 drew the Perform view alone
MAX_CLIENTS = 4                 # a main and a backup, with room to spare
FEEDBACK_HZ = 30
LIST_EVERY = 1.0                # s between listings of every value (feedback.FULL_EVERY's)
LAYOUT_EVERY = 0.5              # s between looks at whether the layout changed (touchosc_serve.POLL's)
RETRY = 15.0                    # s before a layout that failed is made again, its signature the same
MAX_UPDATES = 64                # more nodes changed than this: the whole layout instead (touchosc_serve's)
MAX_BATCH = 256                 # control messages in one frame from a page
IDLE = 20.0                     # s a page may say nothing before it counts as gone (it pings every 2 s)
SEND_WAIT = 5.0                 # s a send may block (a page whose Wi-Fi went) before that page is dropped
FAILS, FAIL_WINDOW = 10, 60.0   # wrong pairing codes from one address before it is refused for a while
CLOSE_GOING, CLOSE_FULL, CLOSE_CODE = 1001, 1013, 4001      # WebSocket close codes: stopping, too many, new code
ROUTE_PROBE = "10.255.255.255"  # an address no packet goes to: asks which network the default route takes
PAGE = os.path.join(os.path.dirname(__file__), "web_controller.html")
REFUSED_PAGE = ("<!DOCTYPE html><meta name=viewport content='width=device-width'><title>MagicLumenSynth controller</title>"
                "<body style='font:18px system-ui;background:#101010;color:#eee;padding:2em'><h1>Not paired</h1>"
                "<p>Open this controller from the QR code in MagicLumenSynth's File &gt; Settings &gt; Web controller. "
                "Its link carries the pairing code; a link without it, or with an old one, is refused.</p>")
SCRIPT = "script"


def controller_url(host, port, code):
    """The link the QR code gives: the page at `host`:`port` with the pairing code."""
    return f"http://{host}:{port}/?k={quote(code)}"


def manifest(code):
    """The Home Screen manifest: it starts at the link, code and all (a Home Screen app has
    storage of its own, so the code can't come from the browser's)."""
    return {"name": "MagicLumenSynth controller", "short_name": "Lumen", "display": "standalone",
            "orientation": "landscape", "background_color": "#101010", "theme_color": "#101010",
            "start_url": f"/?k={quote(code)}", "scope": "/"}


def patch_layout(host, title=None):
    """The running patch's TouchOSC layout's XML (touchosc_export.xml_for_patch, the rig's palette),
    or None without a patch: what the app serves when it has no layout of its own to give
    (App.served_touchosc_layout, with File > Settings > TouchOSC's palette)."""
    with host.lock:
        if host.graph is None:
            return None
        xml, _ = touchosc_export.xml_for_patch(host.patch(), dict(host.graph.instances), title or "MagicLumenSynth",
                                               None, host.saved_patch())
    return xml


def listened(root):
    """The addresses a tree's controls listen on: each OSC message that receives, its path when it
    is all constant ({lower-case address: its spelling}). Enabled or not: a script turns them on
    and off as tabs are picked."""
    out = {}

    def walk(n):
        for m in n[4][1]:
            path = m[7]
            if m[2] and path and all(p[0] == touchosc_wire.PARTIALS["CONSTANT"] for p in path):
                address = "".join(str(p[2]) for p in path)
                out.setdefault(address.lower(), address)
        for c in n[5]:
            walk(c)
    walk(root)
    return out


def packed(nodes):
    """`nodes` (touchosc_wire.tree's) as the page gets them: copies whose script properties are each
    an index into the returned list of scripts, every text once. (nodes, scripts)"""
    scripts, index = [], {}

    def pack(n):
        props = []
        for kind, key, v in n[2]:
            if key == SCRIPT and v:
                if v not in index:
                    index[v] = len(scripts)
                    scripts.append(v)
                v = index[v]
            props.append([kind, key, v])
        return [n[0], n[1], props, n[3], n[4], [pack(c) for c in n[5]]]
    return [pack(n) for n in nodes], scripts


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


def _owner(address):
    """The id an address is under (/lumensynth/<id>/...), lower case, or None."""
    parts = address.lower().split("/")
    return parts[2] if len(parts) > 3 and parts[1] == PREFIX.strip("/") else None


class Client:
    """One page's WebSocket: what it was last sent, and a lock for writing."""

    def __init__(self, sock, peer, code):
        self.sock, self.peer, self.code = sock, peer, code
        self.last = {}                  # lower-case address -> args last sent
        self.version = None             # the layout version it has
        self.lock = threading.Lock()    # last and version: the feedback thread reads them
        self.wlock = threading.Lock()
        self.llock = threading.Lock()   # its layout: a version and what brings it there, in order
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
    page's messages go its way. `make_layout()`: the TouchOSC layout's XML, or None while there is
    none (App.served_touchosc_layout; patch_layout by default); `signature()` something cheap that
    changes when the layout would (it is made again only then, as touchosc_serve's). `title()`:
    the running patch's name, for the page. start() returns False with `error` set if the port
    can't be had; stop() ends it and every page."""

    def __init__(self, host, osc, code, make_layout=None, signature=lambda: None, title=lambda: None):
        self.host, self.osc, self.code, self.title = host, osc, code, title
        self.make_layout = make_layout or (lambda: patch_layout(host, title()))
        self.signature = signature
        self.clients = []
        self.lock = threading.Lock()
        self.server = None
        self.port = None
        self.error = ""
        self._stop = threading.Event()
        self._fails = {}                # ip -> [times of wrong codes]
        self.old_code = None            # the code before New code: refused, but never counted as a guess
        self.feedback_frames = 0
        # the layout, as served (touchosc_serve.TouchOscServer.refresh's, for the page)
        self.layout_lock = threading.Lock()
        self.root = None                # touchosc_wire.tree of the layout
        self.version = 0                # counts the layouts and updates made
        self.epoch = os.urandom(6).hex()  # this run's: a page's version from another run is no use
        self.base = None                # the version of the last whole layout
        self.updates = []               # [(version, {"update"} message)] since it
        self._whole = None              # the {"layout"} message of the version it names, once made
        self.subs = {}                  # lower-case address -> spelling: what the layout listens on
        self.params = set()             # {(instance id, parameter id)} of those
        self._texts = None              # touchosc_wire.texts of the layout, as made
        self._retexted = set()
        self._signature = object()
        self._failed = (object(), 0.0)
        # feedback: what the frame thread noted (control_listeners), listed by the feedback thread
        self._set_lock = threading.Lock()
        self._set = set()
        self._set_all = False
        self._listener = None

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
        self._listener = self._on_set
        self.host.control_listeners.append(self._listener)
        threading.Thread(target=server.serve_forever, daemon=True, name="web controller").start()
        threading.Thread(target=self._feedback_loop, args=(self._stop,), daemon=True,
                         name="web controller feedback").start()
        log.info("web controller on TCP %d", self.port)
        return True

    def stop(self):
        """Stop serving; every page is told so and closed. Also clears an error a start left."""
        self._stop.set()
        self.error = ""
        if self._listener is not None:
            try:
                self.host.control_listeners.remove(self._listener)
            except ValueError:
                pass
            self._listener = None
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

    # ------------------------------------------------------------ the layout
    def refresh(self, force=False):
        """Make the layout again if signature() changed (or `force`, or there is none yet): the
        nodes that changed as an update when only those did, else a whole layout, sent to every
        page. Never raises. As touchosc_serve.TouchOscServer.refresh, labels whose text changed
        while served keep a script that sets it (touchosc_wire.retext), so the page acts as
        TouchOSC does: it keeps a control's values by its id."""
        with self.layout_lock:
            sig = None
            try:
                sig = self.signature()
                if not force and self.root is not None and sig == self._signature:
                    return
                if sig == self._failed[0] and time.monotonic() - self._failed[1] < RETRY:
                    return
                xml = self.make_layout()
                if xml is None:
                    return
                root = touchosc_wire.tree(xml)
            except Exception:
                self._failed = (sig, time.monotonic())
                log.exception("the web controller's layout")
                return
            self._failed = (object(), 0.0)
            texts = touchosc_wire.texts(root)
            if self._texts is not None:
                self._retexted |= {i for i, t in texts.items() if self._texts.get(i, t) != t}
            self._texts = texts
            touchosc_wire.retext(root, self._retexted & texts.keys())
            changed = None if self.root is None else touchosc_wire.changed(self.root, root)
            self._signature = sig
            if changed == []:
                self.root = root
                return
            subs = listened(root)
            params = set()
            with self.host.lock:
                for a in subs:
                    found = self.host.resolve(a)
                    if found is not None:
                        params.add((found[0].id, found[1].id))
            self.version += 1
            if changed is None or len(changed) > MAX_UPDATES:
                self.base, self.updates = self.version, []
            else:
                nodes, scripts = packed(changed)
                self.updates.append((self.version, {"update": {"version": self.version, "nodes": nodes,
                                                               "scripts": scripts}}))
            self.root, self.subs, self.params, self._whole = root, subs, params, None
        with self.lock:
            clients = [c for c in self.clients if not c.closed and c.version is not None]
        for c in clients:
            self._send_layout(c)

    def whole(self):
        """The {"layout"} message of the layout as it is now (None before there is one)."""
        with self.layout_lock:
            if self.root is None:
                return None
            if self._whole is None or self._whole["layout"]["version"] != self.version:
                nodes, scripts = packed([self.root])
                self._whole = {"layout": {"version": self.version, "epoch": self.epoch, "title": self.title() or "MagicLumenSynth",
                                          "size": list(touchosc_export.SIZE), "root": nodes[0], "scripts": scripts}}
            return self._whole

    def _send_layout(self, client, have=None):
        """Bring `client` to the layout's version (`have`: the one it says it has, else the one it
        was last sent): the updates since, if it has the whole layout they follow, else the whole."""
        with client.llock:              # the socket's thread and the feedback thread both bring it
            with self.layout_lock:
                base, updates, version = self.base, list(self.updates), self.version
            if base is None:
                return
            with client.lock:
                has = client.version if have is None else have
                client.version = version
            if has == version:
                return
            if isinstance(has, int) and has >= base:
                for v, m in updates:
                    if v > has:
                        client.send(m)
            else:
                client.send(self.whole())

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
            client.send({"hello": {"protocol": PROTOCOL, "version": self.version, "epoch": self.epoch}})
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
        sync = msg.get("sync")
        if sync:
            if "have" in msg:
                if self.root is None:
                    self.refresh(force=True)
                have = msg["have"]
                ok = isinstance(have, int) and not isinstance(have, bool) and msg.get("epoch") == self.epoch
                self._send_layout(client, have if ok else -1)
            only = {str(i).lower() for i in sync} if isinstance(sync, list) else None
            self.send_full(client, only)
        messages = messages_of(msg.get("osc"))
        if messages:
            client.received += len(messages)
            try:                            # the OSC server's way: on the frame thread, as one batch
                self.host.at_next_frame(lambda: self.osc.handle_many(messages))
            except Exception:
                log.exception("web controller: a page's messages")

    # ------------------------------------------------------------ feedback
    def _on_set(self, params):
        """Host.control_listeners (the frame thread): only note what a batch set; None, everything."""
        with self._set_lock:
            if params is None:
                self._set_all = True
            else:
                self._set |= set(params)

    def _noted(self):
        """What _on_set noted since last asked, forgotten: ({(instance id, parameter id)}, every)."""
        with self._set_lock:
            params, every = self._set, self._set_all
            self._set, self._set_all = set(), False
        return params, every

    def _listed(self, values):
        """{lower-case address: args} of `values` ([(address, args)]) the layout listens on."""
        subs = self.subs
        return {a.lower(): list(v) for a, v in values if a.lower() in subs}

    def send_full(self, client, only=None):
        """Every value the layout listens on, "full"; with `only` (lower-case ids), those under
        them (/lumensynth/<id>/...) alone."""
        values = self._listed(self.host.controls(breathe=True))
        if only is not None:
            values = {a: v for a, v in values.items() if _owner(a) in only}
        subs = self.subs
        with client.lock:
            client.last.update(values)
        client.send({"values": {subs.get(a, a): v for a, v in values.items()}, "full": True})

    def feedback_once(self, every=False):
        """Send each page what changed among the values the layout listens on since it was last
        sent them: the parameters set since (and what moves with no edit), or with `every` (or
        an edit) every value."""
        with self.lock:
            clients = [c for c in self.clients if not c.closed]
        if not clients or not self.subs:
            return
        params, edited = self._noted()
        if every or edited:
            values = self.host.controls(breathe=True)
        else:
            values = (self.host.controls_of(params & self.params) if params & self.params else [])
            values += self.host.moving_controls()
        values = self._listed(values)
        subs = self.subs
        for c in clients:
            with c.lock:
                diff = {a: v for a, v in values.items() if c.last.get(a) != v}
                c.last.update(diff)
            if diff:
                c.send({"values": {subs.get(a, a): v for a, v in diff.items()}})
                self.feedback_frames += 1

    def _feedback_loop(self, stop):
        period, looked, listed = 1.0 / FEEDBACK_HZ, 0.0, 0.0
        while not stop.wait(period):
            try:
                with self.lock:
                    wanted = any(not c.closed for c in self.clients)
                if not wanted:
                    self._noted()           # nothing to send it to: forgotten
                    continue
                now = time.monotonic()
                if now - looked >= LAYOUT_EVERY:
                    looked = now
                    self.refresh()
                every = now - listed >= LIST_EVERY
                if every:
                    listed = now
                self.feedback_once(every)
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
