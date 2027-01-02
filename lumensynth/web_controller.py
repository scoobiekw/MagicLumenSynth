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
for a while (pairing.py).

    GET /?k=CODE               the controller page (web_controller.html, its scripts in controller_page/: page_source.py)
    GET /manifest.json?k=CODE  for Add to Home Screen: standalone, landscape, starting at the link
    GET /?k=CODE&host=1        the same page as the layout editor's window on this computer (window.py, #688): it
                               starts in edit mode, and may edit whatever Allow editing says. Only a page
                               this computer opens over 127.0.0.1 is taken for it (&host=1 on its /ws too)
    GET /?k=CODE&host=play     the same page as the Controller window on this computer (#906): it only plays, and the
                               host refuses its edits whatever Allow editing says (&host=play on its /ws too)
    GET /ws?k=CODE&c=PAGE      a WebSocket (RFC 6455; the framing is viewer_feed.py's). PAGE: the page's
                               own id, made once each time it loads: its new socket replaces an old
                               one of its own the host hasn't seen go yet (Wi-Fi dropped, #686)
    GET /viewers?k=CODE        a WebSocket of live pictures for the page's Viewer pop-out, JPEG
                               (controller_feed.py, #767: its messages are there)
    GET /thumb/<id>?k=CODE&v=<n>   instance <id>'s static thumbnail (thumbs.py) as a JPEG (#768), for a
                               button whose THUMB property names it (served_layout.py); `v` is its version
                               (the "thumbs" message's: this run's epoch and the frame it is from, unique to
                               the picture), so it is cached for good: a new picture is a new URL. Asked for
                               a version that isn't the current one, it gives the current picture, uncached.
                               Encoded here, on the request's thread, once a version (never the frame thread's).

The WebSocket carries text frames of JSON, one object each (protocol PROTOCOL):

    page -> host
      {"osc": [[address, [args]], ...], "t"?: ms}   control messages, OSC's vocabulary (the layout's own
                    addresses, as TouchOSC sends them). They go the OSC server's way, on the frame
                    thread at the start of the next frame, with all others of the page's that wait
                    by then (WebController._play, Host.at_next_frame, OscServer.handle_many), so they act
                    exactly as OSC does, the OSC input switch included.
                    /lumensynth/sync is the OSC tablets' own and is dropped: send "sync".
                    With "t" (the page's clock at the touch that sent them, at most PROBE_EVERY), a
                    latency probe: answered with {"shown": t, "wait": ms} once the frame they landed
                    in has gone to Output, `wait` ms after they arrived.
      {"sync": true | [id, ...], "have"?: version, "epoch"?: epoch, "parts"?: true}   the values the layout listens on again, "full"
                    (a page back from the background: the Host's value wins); with ids (a tab row's
                    /lumensynth/sync <id> ...) those at /lumensynth/<id>/... alone. With "have", the
                    layout too unless the page has that version of this run's layouts, "epoch" (a layout is
                    megabytes; versions count again from 0 when the app starts again). With "parts", the page
                    takes {"moves"} and {"parts"} while it edits.
      {"ping": t}       answered with {"pong": t} once its moves before it are applied, so the page can
                    time the round trip;
      {"view": {...}}   its screen, window, insets and where the layout stands, for the log (VIEW_PARTS)
      {"rtt": ms, "awake"?: bool}   the round trip it measured, and whether it holds a Screen Wake
                    Lock, shown in File > Settings.
      {"touch": ms, "spent"?: [ms, ms, ms]}     touch to Output, from a probe's answer: shown in File >
                    Settings (the median of the last TOUCH_KEPT). "spent": in the page, on the network
                    there and back, in the app; a slow one is logged with them (SLOW_TOUCH).
      {"edit": "begin" | "take" | "end" | {"do": ...}}   the builder (layout_builder.py, #688): start
                    editing the layout, start by taking the turn from the page that has it (#841),
                    stop, or one edit (layout_builder.edit's, or {"do": "undo" | "redo"}).
                    Answered with {"editing"}; one page edits at a time.
                    With "n", a number of the page's own, the answer has it too, and once the page has
                    the state it is told what changed of it (below). An edit whose answer went with
                    its socket is asked again on the page's next one, after "begin", with the "n" it
                    had: made if it wasn't, else only answered (_once).
    host -> page
      {"hello": {"protocol", "version", "epoch", "edit", "page"}}   on connect; the page answers with a sync,
                                   or loads itself again when "page" is another build of it (page_source.controller_build)
                    and "have". "edit": whether this page may edit the layout now (Builder.barred:
                    the setting, and no Output on air).
      {"edit": bool}    whether it may now, when that changed (tell_editing, #841, #844): the setting
                    switched, or gone off by itself, or an Output on air, or none any more. Edit
                    layout comes or goes without a reload.
      {"editing": state | null, "error"?: text, "held"?: true}   the builder's state
                    (layout_builder.Builder.state) while this page edits, after the layout as the
                    edit left it; null once it doesn't; "error" when what it asked was refused or
                    couldn't be done, or says why its editing ended (the setting off, an
                    Output on air, another page took the turn); "held" when it was refused only because another
                    page has the turn, which {"edit": "take"} takes.
      {"editing": {key: value}, "parts": {key: {"set": {id: value}, "gone": [id]}}, "n"?}   to a page that
                    numbers its edits: what changed of the state it has (changes_of); a page of the
                    document that is as it was is its id alone.
      {"moves": {"version", "nodes": [[id, x, y]]}}   nodes standing elsewhere, nothing else changed: to the page
                    that edits, if its sync said it takes them; the whole layout to any other.
      {"parts": {"version", "nodes", "scripts"}}   as "moves", when more changed: the groups that hold
                    all of it, each with its children, in place of the page's of the same id.
      {"layout": {"version", "epoch", "title", "size", "root", "scripts"}}   the whole layout: the root node
                    as touchosc_wire.tree gives it ([id, type, properties, values, messages,
                    children]), each script property's text an index into "scripts" (they repeat
                    hundreds of times). Sent when its shape changes (a control came or went).
      {"update": {"version", "nodes", "scripts"}}   nodes that changed alone (a label renamed, a
                    colour changed), as TouchOSC gets a "u" of each (touchosc_serve.py).
      {"values": {address: [args]}, "full"?: true}   what changed among the addresses the layout
                    listens on (its OSC messages that receive), at most FEEDBACK_HZ a second; all of
                    them when "full".
      {"thumbs": {id: v}}   the version of each thumbnail the layout's buttons show (THUMB), when
                    one changed (a Source routed or edited: thumbs.py reads it back again) and with a
                    full sync; an id with no picture yet is left out. The page fetches /thumb/<id>?v=<n>.
      {"pong": t}
      {"shown": t, "wait": ms}

Feedback never runs on the frame thread. Which values are due is control_feedback.py's, as OSC
feedback's is (feedback.py): the parameters a batch of messages set, what moves with no edit at
FEEDBACK_HZ, and every value once each control_feedback.FULL_EVERY s (labels, a Matrix's /loops
and Salvo, a Router's inputs). This adapter keeps those its layout listens on; one sender thread,
for every page at once, lists the Host once a tick, diffs for each page and sends what changed. At
most MAX_CLIENTS pages at once (the maintainer expects two: a main tablet and a backup).
"""
import io
import json
import logging
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs
from urllib.parse import quote
from urllib.parse import unquote
from urllib.parse import urlsplit

from PIL import Image

from . import background
from . import page_source
from . import routers
from . import tcp_port
from . import touchosc_export
from . import touchosc_wire
from .advertise import lan_addresses
from .advertise import route_to
from .background import give_way
from .control_feedback import Noted
from .control_feedback import Pace
from .control_feedback import changed
from .control_feedback import listing
from .ethernet import wired
from .host import PARAM_ADDRESS
from .layout_builder import Held
from .messages import PREFIX
from .osc import SYNC
from .osc import address_key
from .pairing import Pairing
from .served_layout import Moves
from .served_layout import Parts
from .served_layout import ServedLayout
from .served_layout import Whole
from .served_layout import pictured
from .served_layout import routes
from .served_layout import thumbs_of
from .viewer_feed import OPCODE_CLOSE
from .viewer_feed import OPCODE_PING
from .viewer_feed import OPCODE_PONG
from .viewer_feed import OPCODE_TEXT
from .viewer_feed import accept_key
from .viewer_feed import close_frame
from .viewer_feed import frame_head
from .viewer_feed import read_frame

log = logging.getLogger(__name__)

PORT = 9110                     # after OSCQuery's 9109 (settings.DEFAULT_PORTS["controller"]); 9013 until 0.3.22
PROTOCOL = 2                    # 2: the TouchOSC layout's tree (#685); 1 drew the Perform view alone
MAX_CLIENTS = 4                 # a main and a backup, with room to spare
FEEDBACK_HZ = 30
PUSHING = "sending the web controllers their layout"    # the job (background.py), as the frame log names it
RESOLVED = 100                  # addresses looked up between two chances for a frame to have the host's lock
LAYOUT_EVERY = 0.5              # s between looks at whether the layout changed (touchosc_serve.POLL's), and who may edit it
MAX_BATCH = 256                 # control messages in one WebSocket frame from a page
MOST_WAITING = 256              # its WebSocket frames waiting for the host's next frame, before it is read no further
IDLE = 20.0                     # s a page may say nothing before it counts as gone (it pings every 2 s)
SLOW_TOUCH = 150                # ms from touch to Output (or on the network, there and back) worth a line in the log,
SLOW_EVERY = 5.0                # seconds between two such lines of a page's
TOUCH_KEPT = 20                 # touch-to-Output samples a page's median is of
SEND_WAIT = 5.0                 # s a send may block (a page whose Wi-Fi went) before that page is dropped
CLOSE_GOING, CLOSE_FULL, CLOSE_CODE, CLOSE_REPLACED = 1001, 1013, 4001, 4002
#                               WebSocket close codes: stopping, too many, new code, the page's new socket
ROUTE_PROBE = "10.255.255.255"  # an address no packet goes to: asks which network the default route takes
ICON = os.path.join(os.path.dirname(__file__), "web_controller_icon.png")   # the Home Screen's icon (180 x 180)
REFUSED_PAGE = ("<!DOCTYPE html><meta name=viewport content='width=device-width'><title>MagicLumenSynth controller</title>"
                "<body style='font:18px system-ui;background:#101010;color:#eee;padding:2em'><h1>Not paired</h1>"
                "<p>Open this controller from the QR code in MagicLumenSynth's File &gt; Settings &gt; Web controller. "
                "Its link carries the pairing code; a link without it, or with an old one, is refused.</p>")
SCRIPT = "script"
VIEW_PARTS = ("display", "window", "seen", "inset", "room", "layout", "home")    # of a page's {"view"}, for the log
STATE_PARTS = ("nodes", "names", "pages", "unbound", "forms", "can")    # of the builder's state, by id: told entry by entry
FAILED = "The edit failed: the app's log says why"
ASKED_KEPT = 16                 # pages whose last edit's number is kept (WebController._once)
TAKEN = "Another controller took over editing the layout"   # what the page whose turn was taken is told
THUMB_QUALITY = 80              # a thumbnail's JPEG quality: 240 x 135 in a few kB, over the venue's Wi-Fi
THUMB_CACHE = "private, max-age=31536000, immutable"    # a thumbnail's URL changes with its picture (v)


def controller_url(host, port, code):
    """The link the QR code gives: the page at `host`:`port` with the pairing code."""
    return f"http://{host}:{port}/?k={quote(code)}"


def addresses():
    """This computer's address on each of its networks, the one to give others first."""
    ips, first, cabled = lan_addresses(), route_to(ROUTE_PROBE), wired()
    # Ethernet, then the network the default route leaves by: a virtual adapter's (Hyper-V, WSL) is rarely the tablet's
    return sorted(ips, key=lambda ip: (ip not in cabled, ip != first)) or ["127.0.0.1"]


def editor_url(port, code):
    """The layout editor's page: the controller's, opened on this computer to edit (Client.local)."""
    return f"http://127.0.0.1:{port}/?k={quote(code)}&host=1"


def player_url(port, code):
    """The Controller window's page: the controller's, opened on this computer to play alone (Client.plays)."""
    return f"http://127.0.0.1:{port}/?k={quote(code)}&host=play"


def manifest(code):
    """The Home Screen manifest: it starts at the link, code and all (a Home Screen app has
    storage of its own, so the code can't come from the browser's)."""
    return {"name": "MagicLumenSynth controller", "short_name": "Lumen", "display": "standalone",
            "orientation": "landscape", "background_color": "#101010", "theme_color": "#101010",
            "start_url": f"/?k={quote(code)}", "scope": "/",
            "icons": [{"src": "/icon.png", "sizes": "180x180", "type": "image/png"}]}


def patch_layout(host, title=None):
    """The running patch's TouchOSC layout's XML (touchosc_export.xml_for_patch, the rig's palette),
    or None without a patch: what the app serves when it has no layout of its own to give
    (App.served_touchosc_layout, with File > Settings > TouchOSC's palette)."""
    with host.lock:
        if host.graph is None:
            return None
        xml, _ = touchosc_export.xml_for_patch(host.patch(), dict(host.graph.instances), title or "MagicLumenSynth",
                                               None, host.saved_patch(), thumbs=True)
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
        give_way()                      # to a frame, as the layout's other steps do (background.py)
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


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _median(samples):
    if not samples:
        return None
    s = sorted(samples)
    return s[len(s) // 2]


def _close(client, why):
    client.send_raw(close_frame(why))
    client.drop()


def _owner(address):
    """The id an address is under (/lumensynth/<id>/...), lower case, or None."""
    parts = address.lower().split("/")
    return parts[2] if len(parts) > 3 and parts[1] == PREFIX.strip("/") else None


def changes_of(old, new):
    """What of a builder's state `new` (layout_builder.Builder.state) differs from `old`: ({key: its
    value}, the document's pages that are the same as their ids alone; {key of STATE_PARTS: {"set":
    {id: value}, "gone": [id]}})."""
    changed, parts = {}, {}
    for key, value in new.items():
        was = old.get(key, old)
        if was == value:
            continue
        if was is old:
            changed[key] = value
        elif key == "doc":
            pages = {p["id"]: p for p in was["pages"]}
            changed[key] = {**value, "pages": [p["id"] if pages.get(p["id"]) == p else p for p in value["pages"]]}
        elif key in STATE_PARTS:
            parts[key] = {"set": {i: v for i, v in value.items() if i not in was or was[i] != v}, "gone": [i for i in was if i not in value]}
        else:
            changed[key] = value
    return changed, parts


class Client:
    """One page's WebSocket: what it was last sent, and a lock for writing."""

    def __init__(self, sock, peer, code, page="", local=False, plays=False):
        self.sock, self.peer, self.code, self.page = sock, peer, code, page
        self.local = local              # a window on this computer: the layout editor's or the Controller window
        self.plays = plays              # the Controller window: it only plays, never edits
        self.last = {}                  # lower-case address -> args last sent
        self.version = None             # the layout version it has
        self.lock = threading.Lock()    # last and version: the feedback thread reads them
        self.wlock = threading.Lock()
        self.tlock = threading.Lock()   # told: the feedback thread tells it too
        self.told = None                # the builder's state it was last told, when it takes what changed of it
        self.parts = False              # it takes {"moves"} and {"parts"}: said in its sync (a page open since an older app doesn't)
        self.numbered = False           # it numbers its edits ("n"), so it does
        self.llock = threading.Lock()   # its layout: a version and what brings it there, in order
        self.closed = False
        self.may_edit = None            # whether it was last told it may edit the layout (None: no hello yet)
        self.answering = False          # an edit of its page's is being done and answered (WebController._edit)
        self.received = 0               # control messages taken
        self.viewed = False             # whether it has said how its screen is laid out (logged once)
        self.rtt = None                 # ms: the page's last ping round trip
        self.thumbs = None              # the thumbnails' versions last sent ({id: n})
        self.awake = None               # whether the page holds a Screen Wake Lock (None: not told)
        self.slow_said = None           # when its last slow touch was logged (time.monotonic)
        self.touches = []               # ms: its last TOUCH_KEPT touch-to-Output samples
        self.moves = threading.Condition()      # guards the two below; told when either changes
        self.waiting = []               # [(control messages, probe or None, when it came)] for the next frame
        self.playing = False            # a thread is taking them there (WebController._play)

    def settle(self):
        """Wait until every move it sent has been applied: what else it says comes after them."""
        with self.moves:
            self.moves.wait_for(lambda: not self.playing)

    def send(self, obj):
        data = json.dumps(obj, separators=(",", ":")).encode()
        self.send_raw(frame_head(OPCODE_TEXT, len(data)) + data)

    def tell(self, state, **more):
        """Send the builder's state (None: it doesn't edit): what changed of it since the last, to a
        page that numbers its edits."""
        with self.tlock:
            old, self.told = self.told, state if self.numbered else None
            if state is None or old is None:
                self.send({"editing": state, **more})
            else:
                changed, parts = changes_of(old, state)
                self.send({"editing": changed, "parts": parts, **more})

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
    page's messages go its way. `layout`: the served layout (served_layout.ServedLayout, the app's
    shared with the TouchOSC server; by default one of patch_layout's own); this is its adapter,
    encoding what each page is due as JSON. `title()`: the running patch's name, for the page.
    `thumb(id)`: an instance's static thumbnail (thumbs.py), (RGB uint8 array, the frame it is
    from) or None; the frame is its version. `feed`: the ControllerFeed /viewers serves (the frame
    thread draws its pictures), or None. start() returns False with `error` set if the port can't
    be had; stop() ends it and every page. `builder`: the layout's edit mode
    (layout_builder.Builder, whose served layout is `layout`), or None for pages that never edit."""

    def __init__(self, host, osc, code, layout=None, title=lambda: None, thumb=lambda iid: None, feed=None,
                 builder=None):
        self.host, self.osc, self.title, self.thumb = host, osc, title, thumb
        self.pairing = Pairing(code)
        self.builder = builder
        self.asked = {}                 # page id -> (the number of the last edit it asked, what went wrong or None): _once
        self.feed = feed                # the Viewer pop-out's pictures (controller_feed.ControllerFeed), or None
        self.layout = layout or ServedLayout(lambda: patch_layout(host, title()))
        self.clients = []
        self.lock = threading.Lock()
        self.server = None
        self.port = None
        self.alone = False              # serving this computer alone, for its own windows: the web controller is off
        self.error = ""
        self._stop = threading.Event()
        self.feedback_frames = 0
        # what the layout's version listens on, and its {"layout"} message once made
        self.follow_lock = threading.Lock()
        self.followed = None            # the layout version subs and params are of
        self.subs = {}                  # lower-case address -> spelling: what the layout listens on
        self.params = set()             # {(instance id, parameter id)} of those
        self.routing = frozenset()      # the Routers' and Matrices' instance ids (Host.controls_of says more of a route)
        self.thumb_ids = frozenset()    # the instances whose thumbnails its buttons show (THUMB)
        self._jpegs = {}                # instance id -> (version, JPEG bytes)
        self._jpeg_lock = threading.Lock()
        self._whole = None              # the {"layout"} message of the version it names, once made
        self._layout_due = threading.Event()    # a new version for the feedback thread to push
        # feedback: what the frame thread noted (control_listeners), listed by the feedback thread
        self.noted = Noted()
        # a full sync and a feedback pass, one at a time: a pass that read the values before a full
        # sync and diffed them after would send the older values last (a fader bounced, #686)
        self.feed_lock = threading.Lock()
        self.pace = Pace(0.0)           # the thread's own period paces what moves; every value each FULL_EVERY
        self._listener = None

    # ------------------------------------------------------------ the server
    def start(self, port, bind="0.0.0.0", alone=False):
        """Serve on `port` (0: any free one) on every network (`bind`: tests give 127.0.0.1).
        True if it serves. A port another program has on any of this computer's addresses,
        127.0.0.1 alone included, is refused (tcp_port.py), so every link of urls() is this page's."""
        self.stop()
        self.alone = alone
        try:
            server = tcp_port.HttpServer((bind, port), _handler(self))
        except OSError as e:
            self.error = f"Can't serve the web controller on TCP port {port}: {tcp_port.refusal(e)}"
            return False
        self.server, self.port, self.error = server, server.server_address[1], ""
        self._stop = threading.Event()
        self._listener = self.noted
        self.host.control_listeners.append(self._listener)
        self.layout.listeners.append(self._on_layout)
        threading.Thread(target=server.serve_forever, daemon=True, name="web controller").start()
        threading.Thread(target=self._feedback_loop, args=(self._stop,), daemon=True,
                         name="web controller feedback").start()
        log.info("web controller on TCP %d", self.port)
        return True

    def start_alone(self, port):
        """Serve on `port` to this computer alone, for its own windows (the layout editor, the Controller
        window) while the web controller is off. True if it serves."""
        return self.start(port, bind="127.0.0.1", alone=True)

    def window_open(self):
        """Whether a window on this computer (the layout editor, the Controller window) has its socket open."""
        with self.lock:
            return any(c.local and not c.closed for c in self.clients)

    def stop(self):
        """Stop serving; every page is told so and closed. Also clears an error a start left."""
        self.error = ""
        if self._listener is not None:
            try:
                self.host.control_listeners.remove(self._listener)
            except ValueError:
                pass
            self._listener = None
        try:
            self.layout.listeners.remove(self._on_layout)
        except ValueError:
            pass
        server, self.server = self.server, None
        self._close_clients(CLOSE_GOING)
        if self.feed is not None:
            self.feed.close(CLOSE_GOING)
        self._stop.set()                # after the pages were told: a page's own thread drops its socket at once on this
        if server is not None:
            server.shutdown()
            server.server_close()
            log.info("web controller stopped")

    close = stop

    def set_code(self, code):
        """Pair with `code` from now on: the pages paired with the old one are closed."""
        self.pairing.renew(code)
        self._close_clients(CLOSE_CODE, lambda c: c.code != code)
        if self.feed is not None:
            self.feed.close(CLOSE_CODE, lambda c: c.code != code)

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
        return [controller_url(ip, self.port, self.code) for ip in addresses()]

    def status(self):
        """{"running", "port", "error", "urls", "clients": [{"peer", "rtt_ms", "touch_ms", "awake",
        "messages"}]}, and with a feed "viewers": the Viewer pop-outs open (ControllerFeed.status);
        touch_ms: the median of the page's last touch-to-Output samples, or None."""
        with self.lock:
            clients = [{"peer": c.peer, "rtt_ms": c.rtt, "touch_ms": _median(c.touches), "awake": c.awake,
                        "messages": c.received} for c in self.clients if not c.local]
        running = self.server is not None and not self.alone
        out = {"running": running, "port": self.port if running else None, "error": self.error,
               "urls": self.urls() if running else [], "clients": clients}
        if self.feed is not None:
            out["viewers"] = self.feed.status() if running else []
        return out

    # ------------------------------------------------------------ pairing (pairing.py)
    @property
    def code(self):
        return self.pairing.code

    def paired(self, ip, code):
        return self.pairing.paired(ip, code)

    def is_old(self, code):
        return self.pairing.is_old(code)

    # ------------------------------------------------------------ the layout
    def _on_layout(self, version):
        """ServedLayout.listeners: a new version, which the feedback thread brings to every page (the
        version may be made on TouchOSC's threads, which a page's slow sends mustn't hold up)."""
        self._layout_due.set()

    def push_layout(self):
        """Bring every page that has a layout to the version now."""
        self.follow()
        with self.lock:
            clients = [c for c in self.clients if not c.closed and c.version is not None]
        builder = self.builder
        for c in clients:
            if self._send_layout(c) and builder is not None and builder.editor is c and builder.reading is not None and not c.answering:
                try:                    # the patch changed under the page that edits: what it edits, as it is now
                    c.tell(builder.state())
                except ValueError:
                    pass

    def follow(self):
        """The addresses (and the parameters) the layout listens on, as of its version now."""
        with self.follow_lock:
            layout = self.layout
            with layout.lock:
                root, version = layout.root, layout.version
                still = self.followed is not None and layout.moved_from <= self.followed
            if root is None or version == self.followed:
                return
            if still:                           # controls moved, no more: the addresses are the same
                self.followed = version
                return
            subs = listened(root)
            thumbs = thumbs_of(root)
            for mid, port in routes(thumbs):     # the crosspoints a picture follows (#788)
                a = PARAM_ADDRESS.format(instance=mid, param=port)
                subs.setdefault(a.lower(), a)
            params = set()
            with self.host.lock:
                graph = self.host.graph
                self.routing = frozenset(i.id for i in graph.instances.values() if routers.of(i) is not None) if graph else frozenset()
                for n, a in enumerate(subs):
                    if n % RESOLVED == RESOLVED - 1:    # thousands: a frame needn't wait for them all
                        self.host.breathe()
                    found = self.host.resolve(a)
                    if found is not None:
                        params.add((found[0].id, found[1].id))
            thumb_ids = frozenset(pictured(thumbs))
            self.subs, self.params, self.thumb_ids, self.followed = subs, params, thumb_ids, version

    def whole(self, due=None):
        """The {"layout"} message of a Whole (`due`; by default the layout as it is now), or None
        before there is one."""
        due = due or self.layout.since(None)
        if due is None:
            return None
        made = self._whole
        if made is None or made["layout"]["version"] != due.version:
            nodes, scripts = packed([due.root])
            made = {"layout": {"version": due.version, "epoch": self.layout.epoch, "title": self.title() or "MagicLumenSynth",
                               "size": list(touchosc_export.SIZE), "root": nodes[0], "scripts": scripts}}
            self._whole = made
        return made

    def _send_layout(self, client, have=None):
        """Bring `client` to the layout's version (`have`: the one it says it has, else the one it
        was last sent): the updates since, if it has the whole layout they follow, else the whole.
        Whether anything was sent."""
        with client.llock:              # the socket's thread and the feedback thread both bring it
            with client.lock:
                has = client.version if have is None else have
            # a page that plays is sent the whole layout, and asks for every value as its scripts start again;
            # the one that edits asks for them itself when the builder's state comes after (builder.js, remade)
            due = self.layout.since(has, parts=client.parts and self.builder is not None and self.builder.editor is client)
            if due is None:
                if self.layout.base is not None:
                    with client.lock:
                        client.version = has        # up to date
                return False
            with client.lock:
                client.version = due.version
            if isinstance(due, Whole):
                client.send(self.whole(due))
                return True
            if isinstance(due, Moves):
                client.send({"moves": {"version": due.version, "nodes": due.nodes}})
                return True
            if isinstance(due, Parts):
                nodes, scripts = packed(due.nodes)
                client.send({"parts": {"version": due.version, "nodes": nodes, "scripts": scripts}})
                return True
            for v, nodes_changed in due.changes:
                nodes, scripts = packed(nodes_changed)
                client.send({"update": {"version": v, "nodes": nodes, "scripts": scripts}})
            return True

    # ------------------------------------------------------------ a page's WebSocket
    def full(self, page=""):
        """Whether another page can't connect (`page`'s own old sockets don't count: it replaces them)."""
        with self.lock:
            return self._places([c for c in self.clients if not (page and c.page == page)]) >= MAX_CLIENTS

    @staticmethod
    def _places(clients):
        """How many of MAX_CLIENTS `clients` take: a window on this computer takes none."""
        return sum(not c.local for c in clients)

    def attach(self, sock, peer, code, page="", local=False, plays=False):
        """Serve one page's WebSocket (after the handshake) until it closes. False: too many. A
        socket of the same `page` before it is closed: the page lost it (its Wi-Fi went, it slept)
        and the host never heard it go, and it would hold a place for IDLE s. `local`: a window
        on this computer; `plays`: the Controller window, which never edits."""
        client = Client(sock, peer, code, page, local, plays)
        with self.lock:
            old = [c for c in self.clients if page and c.page == page]
            self.clients = [c for c in self.clients if c not in old]
            if self.server is None or not local and self._places(self.clients) >= MAX_CLIENTS:
                self.clients += old
                client.send_raw(close_frame(CLOSE_FULL))
                return False
            self.clients.append(client)
        for c in old:       # on a thread of its own: a dead socket's send may block SEND_WAIT s, and hello waits
            threading.Thread(target=_close, args=(c, CLOSE_REPLACED), daemon=True, name="web controller close").start()
        log.info("web controller: %s connected", peer)
        try:
            sock.settimeout(SEND_WAIT)
            may = self.builder is not None and not self.builder.barred(client)
            client.send({"hello": {"protocol": PROTOCOL, "version": self.layout.version, "epoch": self.layout.epoch, "edit": may,
                                   "page": page_source.controller_build()}})
            client.may_edit = may               # after it: what changed since is told next (tell_editing)
            self._serve(client)
        finally:
            if self.builder is not None:
                self.builder.end(client)        # its turn at editing, if it had it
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
        if msg.keys() - {"osc", "t"}:
            client.settle()                     # in order: it hears of its moves before it, an edit lands after them
        if "ping" in msg:
            client.send({"pong": msg["ping"]})
        if _number(msg.get("rtt")):
            client.rtt = round(float(msg["rtt"]), 1)
        view = msg.get("view")
        if isinstance(view, dict) and not client.viewed:
            client.viewed = True                # once a connection: a page can't fill the log
            said = ", ".join(f"{k} {[round(float(v)) for v in view[k]]}" for k in VIEW_PARTS
                             if isinstance(view.get(k), list) and len(view[k]) <= 4 and all(_number(v) for v in view[k]))
            log.info("web controller: %s screen: %s", client.peer, said)
        if isinstance(msg.get("awake"), bool):
            client.awake = msg["awake"]
        if _number(msg.get("touch")) and 0 <= msg["touch"] < 60000:
            client.touches = client.touches[-(TOUCH_KEPT - 1):] + [round(float(msg["touch"]), 1)]
            self._slow(client, msg)
        if "edit" in msg and self.builder is not None:
            self._edit(client, msg["edit"], msg["n"] if _number(msg.get("n")) else None)
        sync = msg.get("sync")
        if sync:
            client.parts = client.parts or msg.get("parts") is True
            if "have" in msg:
                if self.layout.root is None:
                    self.layout.refresh(force=True)
                self.follow()
                have = msg["have"]
                ok = isinstance(have, int) and not isinstance(have, bool) and msg.get("epoch") == self.layout.epoch
                self._send_layout(client, have if ok else -1)
            only = {str(i).lower() for i in sync} if isinstance(sync, list) else None
            self.send_full(client, only)
        messages = messages_of(msg.get("osc"))
        if messages:
            client.received += len(messages)
            with client.moves:
                client.moves.wait_for(lambda: len(client.waiting) < MOST_WAITING)
                client.waiting.append((messages, msg["t"] if _number(msg.get("t")) else None, time.monotonic()))
                if client.playing:
                    return
                client.playing = True
            threading.Thread(target=self._play, args=(client,), daemon=True, name="web controller moves").start()

    def _play(self, client):
        """Take a page's moves to the frames until none waits, each frame all that came since the last,
        as the OSC server does. One message a frame, a drag's 60 a second at 30 frames a second fell a
        second behind for each second of it, which TouchOSC's never did (2026-12-25)."""
        while True:
            with client.moves:
                batch, client.waiting = client.waiting, []
                if not batch:
                    client.playing = False
                client.moves.notify_all()
            if not batch:
                return
            messages = [m for some, _, _ in batch for m in some]
            try:
                oks = self.host.at_next_frame(lambda messages=messages: self.osc.handle_many(messages))
            except Exception:
                log.exception("web controller: a page's messages")
                continue
            if self.osc.enabled:                    # off, nothing is taken: its controls stay where they were left
                self._put_back(client, [a for (a, _, _), ok in zip(messages, oks) if not ok])
            for _, t, came in batch:
                if t is not None:
                    threading.Thread(target=self._probe, args=(client, t, came), daemon=True,
                                     name="web controller probe").start()

    def _put_back(self, client, addresses):
        """Have the next feedback send the page the values at `addresses`, which it set to what the host
        doesn't take (a Source its Matrix's Filter leaves out, #941): its controls show what is again."""
        found = [f for f in map(self.host.resolve, dict.fromkeys(addresses)) if f is not None]
        if not found:
            return
        with client.lock:
            for inst, p, _ in found:
                client.last.pop(f"/lumensynth/{inst.id}/{p.id}".lower(), None)
        self.noted({(inst.id, p.id) for inst, p, _ in found})

    def _edit(self, client, asked, n=None):
        """A page's {"edit"} (the module docstring): done by the builder, then the page is brought
        to the layout as it is now and told the builder's state."""
        client.answering = True                 # push_layout leaves telling it to this
        try:
            told = self._answer(client, asked, n)
        finally:
            client.answering = False
        reading = self.builder.reading
        if told is not None and reading is not None and reading["nodes"] is not told["nodes"]:    # the patch changed since: as it is now
            try:
                client.tell(self.builder.state())
            except ValueError:                  # its turn is over
                pass

    def _answer(self, client, asked, n):
        """Do a page's {"edit"} and answer it (`_edit`): the builder's state it was told, or None
        when it isn't editing."""
        builder, error, held = self.builder, None, False
        if n is not None:
            client.numbered = True
        if isinstance(asked, str):
            client.told = None                  # it starts, or stops: nothing kept
        try:
            if asked == "begin":
                with self.lock:
                    here = list(self.clients)
                holder = builder.editor
                if holder is not None and holder is not client and (holder.closed or holder not in here):
                    builder.end(holder)         # a page that has gone (this one's old socket, often): its turn is over
                state = builder.begin(client)
            elif asked == "take":
                state, was = builder.take(client)
                if was is not None:
                    was.tell(None, error=TAKEN)     # it drops back to playing
            elif asked == "end":
                builder.end(client)
                state = None
            else:
                state, error = self._once(client, asked, n)
        except ValueError as e:                 # refused, or an edit that can't be done: as it was
            error, held = str(e), isinstance(e, Held)
            if builder.barred(client):
                builder.end(client)             # editing went off, or an Output on air, under it: its turn is over
            state = builder.state() if builder.editor is client and builder.reading is not None else None
        except Exception:
            log.exception("web controller: a page's edit")
            error, state = FAILED, None
            builder.end(client)
        self.follow()
        self._send_layout(client)
        client.tell(state, **({"error": error} if error else {}), **({"held": True} if held else {}), **({"n": n} if n is not None else {}))
        return state if builder.editor is client else None

    def _once(self, client, asked, n):
        """Make a page's edit, or, when it is the one the page asked last (its number `n` again: the
        answer went with its old socket), only say how that went: (the builder's state, what went
        wrong or None). Looked up and made in one hold of the builder's lock, which "begin" on the
        new socket waits for too: an edit still being made on the old one is known by then."""
        builder, page = self.builder, client.page
        with builder.lock:
            if not page or n is None or builder.editor is not client:       # (not its turn: refused, and not made)
                return builder.edit(client, asked), None
            last, error = self.asked.pop(page, (None, None))
            if last == n:
                self.asked[page] = n, error
                return builder.state(), error
            self.asked[page] = n, FAILED        # unless it says otherwise
            while len(self.asked) > ASKED_KEPT:
                del self.asked[next(iter(self.asked))]
            try:
                state = builder.edit(client, asked)
            except ValueError as e:
                self.asked[page] = n, str(e)
                raise
            self.asked[page] = n, None
            return state, None

    def tell_editing(self):
        """Tell each page whether it may edit the layout now, if that isn't what it was last told:
        at once when File > Settings > Web controller > Allow editing is switched (#841), and from
        the feedback thread each LAYOUT_EVERY s, for the setting going off by itself and an Output
        going on air or off (#844). A page that edits and no longer may is told first that its
        editing is over, and why."""
        builder = self.builder
        if builder is None:
            return
        with self.lock:
            clients = [c for c in self.clients if not c.closed and c.may_edit is not None]
        kinds = {(c.local, c.plays): c for c in clients}        # one of each kind says it for the rest
        barred = {kind: builder.barred(c) for kind, c in kinds.items()}
        holder = builder.editor
        if holder is not None and barred.get((holder.local, holder.plays)):     # looked at first: stop() waits for an edit being made
            holder, why = builder.stop()
            if holder is not None:
                holder.tell(None, error=why)
        for c in clients:
            may = not barred[c.local, c.plays]
            if may != c.may_edit:
                c.may_edit = may
                c.send({"edit": may})

    @staticmethod
    def _slow(client, msg):
        """A line in the log for a slow touch, with where its time went ("spent"), at most one every
        SLOW_EVERY seconds a page: a delay now and then is gone before anyone looks."""
        spent, now = msg.get("spent"), time.monotonic()
        if not (isinstance(spent, list) and len(spent) == 3 and all(_number(v) for v in spent)):
            return
        if max(msg["touch"], spent[1]) < SLOW_TOUCH or client.slow_said is not None and now - client.slow_said < SLOW_EVERY:
            return
        client.slow_said = now
        log.info("web controller: %s slow touch: %.0f ms to Output (its page %.0f ms, the network there and back %.0f ms, the app %.0f ms)",
                 client.peer, msg["touch"], *spent)

    def _probe(self, client, t, came):
        """Answer a latency probe once the frame its messages landed in has gone to Output: the next
        frame starts after that one is drawn and presented (Host.run_frame, Host.present), so a job
        for it runs then. On its own thread, so the page's later messages never wait a frame for it."""
        try:
            self.host.at_next_frame(lambda: None)
        except Exception:
            return
        client.send({"shown": t, "wait": round((time.monotonic() - came) * 1000.0, 1)})

    # ------------------------------------------------------------ feedback
    def _listed(self, values):
        """{lower-case address: args} of `values` ([(address, args)]) the layout listens on."""
        subs = self.subs
        return {a.lower(): list(v) for a, v in values if a.lower() in subs}

    def send_full(self, client, only=None):
        """Every value the layout listens on, "full"; with `only` (lower-case ids), those under
        them (/lumensynth/<id>/...) alone."""
        with self.feed_lock:
            values = self._listed(listing(self.host, every=True))
            if only is not None:
                values = {a: v for a, v in values.items() if _owner(a) in only}
            subs = self.subs
            with client.lock:
                client.last.update(values)
            client.send({"values": {subs.get(a, a): v for a, v in values.items()}, "full": True})
            with client.lock:
                client.thumbs = None        # and the thumbnails' versions again, with the next pass
        self.thumbs_once([client])

    def feedback_once(self, every=False):
        """Send each page what changed among the values the layout listens on since it was last
        sent them: the parameters set since (and what moves with no edit), or with `every` (or
        an edit) every value."""
        with self.lock:
            clients = [c for c in self.clients if not c.closed]
        if not clients or not self.subs:
            return
        with self.feed_lock:
            params, edited = self.noted.take()
            params = {k for k in params if k in self.params or k[0] in self.routing}     # (a route says more than its value)
            values = list(self._listed(listing(self.host, params, every or edited, moving=True)).items())
            subs = self.subs
            for c in clients:
                with c.lock:
                    diff = changed(c.last, values)
                if diff:
                    c.send({"values": {subs.get(a, a): v for a, v in diff}})
                    self.feedback_frames += 1

    # ------------------------------------------------------------ thumbnails (#768)
    def thumb_version(self, frame):
        """A thumbnail's version: this run's epoch and the frame it is from. Frames count again from
        0 in another run, where the same instance id may show another picture: the browser keeps a
        thumbnail's URL for good."""
        return f"{self.layout.epoch}.{frame}"

    def thumb_versions(self):
        """{instance id: its thumbnail's version} of those the layout's buttons show that have one."""
        out = {}
        for iid in self.thumb_ids:
            found = self.thumb(iid)
            if found is not None:
                out[iid] = self.thumb_version(found[1])
        return out

    def thumbs_once(self, clients=None):
        """Send each page (`clients`; by default every one) the thumbnails' versions if they
        changed since it was last sent them."""
        if clients is None:
            with self.lock:
                clients = [c for c in self.clients if not c.closed]
        if not clients or (not self.thumb_ids and all(c.thumbs in (None, {}) for c in clients)):
            return
        versions = self.thumb_versions()
        for c in clients:
            with c.lock:
                if c.thumbs == versions:
                    continue
                c.thumbs = versions
            c.send({"thumbs": versions})

    def thumb_jpeg(self, iid):
        """(instance `iid`'s thumbnail as a JPEG, its version), or None (none yet, or no button shows
        it): encoded once a version, on the asking request's thread."""
        if iid not in self.thumb_ids:
            return None
        found = self.thumb(iid)
        if found is None:
            return None
        pixels, version = found[0], self.thumb_version(found[1])
        with self._jpeg_lock:
            cached = self._jpegs.get(iid)
        if cached is not None and cached[0] == version:
            return cached[1], version
        buf = io.BytesIO()
        Image.fromarray(pixels, "RGB").save(buf, "JPEG", quality=THUMB_QUALITY)
        data = buf.getvalue()
        with self._jpeg_lock:
            self._jpegs = {k: v for k, v in self._jpegs.items() if k in self.thumb_ids}
            self._jpegs[iid] = (version, data)
        return data, version

    def _feedback_loop(self, stop):
        period, looked = 1.0 / FEEDBACK_HZ, 0.0
        while not stop.wait(period):
            try:
                with self.lock:
                    wanted = any(not c.closed for c in self.clients)
                if not wanted:
                    self.noted.take()       # nothing to send it to: forgotten
                    continue
                now = time.monotonic()
                if now - looked >= LAYOUT_EVERY:
                    looked = now
                    self.tell_editing()
                    self.layout.refresh()
                if self._layout_due.is_set():
                    self._layout_due.clear()
                    with background.job(self.host, PUSHING):
                        self.push_layout()
                self.feedback_once(self.pace.tick())
                self.thumbs_once()
            except Exception:           # the patch went mid-look, say: never the thread
                log.exception("web controller feedback")


def _handler(controller):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "MagicLumenSynth"

        def log_message(self, fmt, *args):      # quiet
            pass

        def _send(self, status, body, kind, cache="no-store"):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if controller.alone and self.client_address[0] != "127.0.0.1":     # kept open from before it was switched off
                self.close_connection = True
                return self._send(403, REFUSED_PAGE.encode(), "text/html; charset=utf-8")
            url = urlsplit(self.path)
            if url.path in ("/icon.png", "/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"):
                # the Home Screen's icon: Safari asks for it without the code, which must not count
                # as a wrong guess against the tablet (paired), and it tells nothing about the patch
                with open(ICON, "rb") as f:
                    return self._send(200, f.read(), "image/png")
            thumb = url.path.startswith("/thumb/")
            if url.path not in ("/", "/manifest.json", "/ws", "/viewers") and not thumb:
                return self._send(404, b"not found", "text/plain")
            code = (parse_qs(url.query).get("k") or [""])[0]
            if url.path in ("/ws", "/viewers") and controller.is_old(code):
                return self._socket(None)           # told so in the WebSocket, so the page stops retrying
            if not controller.paired(self.client_address[0], code):
                self.close_connection = True
                return self._send(403, REFUSED_PAGE.encode(), "text/html; charset=utf-8")
            if url.path == "/ws":
                return self._socket(code.upper())
            if url.path == "/viewers":
                return self._viewers(code.upper())
            if thumb:
                found = controller.thumb_jpeg(unquote(url.path[len("/thumb/"):]))
                if found is None:
                    return self._send(404, b"no thumbnail", "text/plain")
                data, version = found               # an old version's URL: the picture now, never kept under it
                asked = (parse_qs(url.query).get("v") or [""])[0]
                return self._send(200, data, "image/jpeg", THUMB_CACHE if asked == version else "no-store")
            if url.path == "/":
                # its manifest link carries the code (a known-good one)
                text = page_source.controller_text()
                page = text.replace("__CODE__", quote(controller.code)).replace("__BUILD__", page_source.controller_build(text))
                return self._send(200, page.encode(), "text/html; charset=utf-8")
            self._send(200, json.dumps(manifest(controller.code)).encode(), "application/manifest+json")

        def _local(self, asked):
            """Whether the page is a window on this computer (`asked`: its query, parsed)."""
            return "host" in asked and self.client_address[0] == "127.0.0.1"

        def _socket(self, code):
            key = self.headers.get("Sec-WebSocket-Key")
            if not key or "websocket" not in (self.headers.get("Upgrade") or "").lower():
                return self._send(400, b"a WebSocket", "text/plain")
            asked = parse_qs(urlsplit(self.path).query)
            page = (asked.get("c") or [""])[0][:32]
            local = self._local(asked)
            if not local and controller.full(page):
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
            controller.attach(sock, f"{self.client_address[0]}:{self.client_address[1]}", code, page, local,
                              plays=asked.get("host") == ["play"])
            self.close_connection = True

        def _viewers(self, code):
            """/viewers: the Viewer pop-out's pictures (controller_feed.py), served on this thread."""
            key = self.headers.get("Sec-WebSocket-Key")
            if not key or "websocket" not in (self.headers.get("Upgrade") or "").lower():
                return self._send(400, b"a WebSocket", "text/plain")
            if controller.feed is None or controller.server is None:
                return self._send(404, b"no viewers", "text/plain")
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept_key(key))
            self.end_headers()
            self.wfile.flush()
            self.close_connection = True
            client = controller.feed.attach(self.connection, f"{self.client_address[0]}:{self.client_address[1]}", code,
                                            self._local(parse_qs(urlsplit(self.path).query)))
            if client is None:
                self.wfile.write(close_frame(CLOSE_FULL))
                return
            client.serve(controller._stop)

    return Handler
