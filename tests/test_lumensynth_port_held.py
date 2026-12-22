"""A TCP port another program holds on 127.0.0.1 alone (ASUS's Armoury Crate holds 9012 and 9013
there): Windows lets a server bind the same port on every address beside it, and then gives
127.0.0.1's connections to the other program, so the app said it served while this computer's
own browser got the other program's page (a white one). The servers the app binds on every
address (the web controller, OSCQuery, the layout served to TouchOSC) refuse such a port and say
why; here a plain socket plays the other program."""
import json
import os
import socket
import sys
import threading
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import oscquery  # noqa: E402
from lumensynth import tcp_port  # noqa: E402
from lumensynth import touchosc_serve  # noqa: E402
from lumensynth import web_controller  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.served_layout import ServedLayout  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402

CODE = "ABC234"
OTHERS = b"another program's page"
PATCH = {"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}], "wires": []}


class Other:
    """Another program's server on 127.0.0.1 alone, on a port of its own: it answers every
    connection with OTHERS."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen()
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                conn.recv(4096)
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (len(OTHERS), OTHERS))

    def close(self):
        self.sock.close()


@pytest.fixture
def other():
    o = Other()
    yield o
    o.close()


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch(PATCH)
        yield h


def controller(host):
    return web_controller.WebController(host, OscServer(host), CODE, title=lambda: "Show")


def query(host):
    return oscquery.OscQueryServer(host, "MagicLumenSynth on TEST", 9010)


def layout_server(host):
    return touchosc_serve.TouchOscServer(ServedLayout(lambda: None))


SERVERS = [controller, query, layout_server]


def at_loopback(port, path="/"):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
        return r.read()


@pytest.mark.parametrize("make", SERVERS)
def test_a_port_another_program_holds_on_127_0_0_1_is_refused_and_the_status_says_why(make, host, other):
    server = make(host)
    try:
        served = server.start(other.port)                   # on every address, as the app starts it
        status = server.status()
        assert at_loopback(other.port) == OTHERS            # this computer's own browser gets the other program
        assert not served and not status["running"], f"it says it serves on {other.port}, which 127.0.0.1 gives another program"
        assert str(other.port) in status["error"] and "another program on this computer" in status["error"]
        assert not status.get("urls")                       # no link (or QR code) to a page that isn't the app's
    finally:
        server.close()


@pytest.mark.parametrize("make", SERVERS)
def test_a_free_port_is_served_on_127_0_0_1_too_and_no_other_program_can_take_it_there(make, host):
    server = make(host)
    try:
        assert server.start(0), server.error                # on every address
        assert server.status()["running"] and server.status()["port"] == server.port
        with socket.create_connection(("127.0.0.1", server.port), timeout=5):
            pass                                            # the app's own: nothing else has the port
        if sys.platform != "darwin":                        # macOS lets a later program bind 127.0.0.1 beside it
            for reuse in (False, True):                     # a plain socket, and as Python's HTTP servers ask
                with socket.socket() as late:
                    late.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, int(reuse))
                    with pytest.raises(OSError):
                        late.bind(("127.0.0.1", server.port))
                        late.listen()
    finally:
        server.close()


def test_the_web_controllers_page_answers_on_127_0_0_1_when_it_serves_on_every_address(host):
    wc = controller(host)
    try:
        assert wc.start(0), wc.error
        assert b"MagicLumenSynth controller" in at_loopback(wc.port, f"/?k={CODE}")
    finally:
        wc.stop()


def test_a_server_stopped_serves_again_on_the_same_port_at_once(host):
    wc = controller(host)
    try:
        assert wc.start(0), wc.error
        port = wc.port
        at_loopback(port, f"/?k={CODE}")
        with socket.create_connection(("127.0.0.1", port), timeout=5):      # a page's connection, still open
            wc.stop()
            assert wc.start(port), wc.error                 # File > Settings: unticked, then ticked
        assert b"MagicLumenSynth controller" in at_loopback(port, f"/?k={CODE}")
    finally:
        wc.stop()


def test_what_a_refused_port_says():
    taken = tcp_port.refusal(OSError(tcp_port.errno.EADDRINUSE, "Address already in use"))
    assert taken == tcp_port.TAKEN and "another program on this computer" in taken
    assert tcp_port.refusal(PermissionError(13, "Permission denied")) == "[Errno 13] Permission denied"


def test_file_settings_says_which_ports_the_app_could_not_serve_on(tmp_path):
    """The app, started on ports another program holds on 127.0.0.1: File > Settings says so
    for the web controller and OSCQuery, and gives no link or QR code."""
    needs_gl()
    held = [Other(), Other()]
    app = None
    try:
        app = App(tmp_path, None, "--controller-port", str(held[0].port), "--oscquery-port", str(held[1].port))
        saved = app.post("/api/settings", {"controller": {"on": True}})
        serving = saved["controller_serving"]
        assert saved["ok"] and not serving["running"] and serving["urls"] == [] and serving["qr"] is None
        assert f"TCP port {held[0].port}" in serving["error"] and "another program on this computer" in serving["error"]
        got = app.json("/api/settings")
        assert set(got["not_serving"]) == {"controller", "oscquery"}, json.dumps(got["not_serving"])
        assert got["not_serving"]["controller"] == serving["error"]
        assert f"TCP {held[1].port}" in got["not_serving"]["oscquery"] and tcp_port.TAKEN in got["not_serving"]["oscquery"]
        assert at_loopback(held[0].port) == at_loopback(held[1].port) == OTHERS
    finally:
        if app:
            app.close()
        for o in held:
            o.close()
