"""The Now playing page (scoobiekw/MagicLumenSynth#905): the list of running Media (now_playing.py)
for others in the production to open on their own phone or computer, from the QR code in File >
Settings > Now playing page. It can only be read.

It has an HTTP server of its own, on a port of its own (settings.read_now_playing), on every network
while that setting is on, and nothing in it leads to the rest of the app: it is given a function
that reads the list, and has no Host, no OSC server and no web controller. So a viewer takes none
of the controller's places, and there is no path here that could change anything:

    GET /?k=CODE        the page (page/now_playing.html, with page/now_playing.js, which draws the app's pane too)
    GET /now?k=CODE     the list, as now_playing.Reader.read gives it, with the patch's Countdowns
    GET /timer?k=CODE   the stage timer (page/timer.html): one Countdown, filling the screen, for
                        someone on stage. &of=<id> picks which; without it, the patch's first

Any other path is 404 and any other method 501. CODE is this page's own (pairing.py), of another
length than the web controller's (settings.VIEW_CODE_LENGTH), so the two are never the same and
each server refuses the other's. The page asks every half second and counts on in between.
"""
import json
import logging
import threading
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs
from urllib.parse import quote
from urllib.parse import urlsplit

from . import page_source
from . import tcp_port
from .pairing import Pairing
from .web_controller import addresses

log = logging.getLogger(__name__)

MAX_CONNECTIONS = 48        # at once, a thread each: more are closed as they come (a browser may hold a few)
IDLE = 10.0                 # s a connection may say nothing before it is closed
SEEN_FOR = 5.0              # s after it last asked that an address still counts as a viewer
REFUSED = ("<!DOCTYPE html><meta name=viewport content='width=device-width'><title>Now playing</title>"
           "<body style='font:18px system-ui;background:#101010;color:#eee;padding:2em'><h1>This link doesn't open anything</h1>"
           "<p>It has no code, or an old one. Ask whoever runs MagicLumenSynth for the QR code in "
           "File &gt; Settings &gt; Now playing page.</p>").encode()


def page_url(host, port, code):
    return f"http://{host}:{port}/?k={quote(code)}"


def timer_url(link, instance_id):
    """The stage timer of the Countdown `instance_id`, on the page whose link (page_url) is `link`."""
    return f"{link.replace('/?k=', '/timer?k=', 1)}&of={quote(instance_id)}"


class _Server(tcp_port.HttpServer):
    """At most MAX_CONNECTIONS at once, so a crowd (or a flood) costs a bounded number of threads."""

    def __init__(self, *args):
        self.open, self.count_lock = 0, threading.Lock()
        super().__init__(*args)

    def process_request(self, request, client_address):
        with self.count_lock:
            full = self.open >= MAX_CONNECTIONS
            self.open += not full
        if full:
            return self.shutdown_request(request)
        try:
            super().process_request(request, client_address)
        except Exception:               # no thread to be had
            self._done()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._done()

    def _done(self):
        with self.count_lock:
            self.open -= 1

    def handle_error(self, request, client_address):
        log.debug("now playing page: %s went mid-answer", client_address, exc_info=True)     # a phone that slept


class NowPlayingPage:
    """The page's server. `read()`: the list to serve. start() returns False, with `error` set, if
    the port can't be had."""

    def __init__(self, read, code):
        self.read, self.pairing = read, Pairing(code)
        self.server = self.port = None
        self.error = ""
        self._asked = {}                # address -> when it last asked for the list

    def start(self, port, bind="0.0.0.0"):
        """Serve on `port` (0: any free one) on every network (`bind`: tests give 127.0.0.1)."""
        self.stop()
        try:
            server = _Server((bind, port), _handler(self))
        except OSError as e:
            self.error = f"Can't serve the Now playing page on TCP port {port}: {tcp_port.refusal(e)}"
            return False
        self.server, self.port = server, server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True, name="now playing page").start()
        log.info("now playing page on TCP %d", self.port)
        return True

    def stop(self):
        """Stop serving, connections kept open included (_handler). Also clears an error a start left."""
        server, self.server, self.port, self.error, self._asked = self.server, None, None, "", {}
        if server is not None:
            server.shutdown()
            server.server_close()
            log.info("now playing page stopped")

    def set_code(self, code):
        """The link's code from now on: the old link is refused at its next request."""
        self.pairing.renew(code)

    def saw(self, ip):
        asked, now = self._asked, time.monotonic()
        asked[ip] = now
        for old in [k for k, t in list(asked.items()) if now - t > SEEN_FOR]:
            asked.pop(old, None)

    def status(self):
        """{"running", "port", "error", "urls": its link on each network, the first the QR code's,
        "viewers": how many addresses have it open}."""
        port, now = self.port, time.monotonic()
        return {"running": self.server is not None, "port": port, "error": self.error,
                "urls": [page_url(ip, port, self.pairing.code) for ip in addresses()] if port else [],
                "viewers": sum(now - t <= SEEN_FOR for t in list(self._asked.values()))}


def _handler(page):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "MagicLumenSynth"
        timeout = IDLE

        def log_message(self, fmt, *args):      # quiet: a request's line has the code in it
            pass

        def _send(self, status, body, kind):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if page.server is not self.server:      # a connection kept open from before it was switched off
                self.close_connection = True
                return
            url = urlsplit(self.path)
            if url.path not in ("/", "/now", "/timer"):
                return self._send(404, b"not found", "text/plain")
            ip = self.client_address[0]
            if not page.pairing.paired(ip, (parse_qs(url.query).get("k") or [""])[0]):
                self.close_connection = True
                return self._send(403, REFUSED, "text/html; charset=utf-8")
            if url.path == "/":
                return self._send(200, page_source.now_playing_text().encode(), "text/html; charset=utf-8")
            if url.path == "/timer":
                return self._send(200, page_source.timer_text().encode(), "text/html; charset=utf-8")
            page.saw(ip)
            self._send(200, json.dumps(page.read(), separators=(",", ":")).encode(), "application/json")

    return Handler
