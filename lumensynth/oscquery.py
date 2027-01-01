"""OSCQuery for MagicLumenSynth (#326): the host's parameter tree over HTTP, with a WebSocket that
streams values, so OSCQuery clients (Chataigne's generic OSCQuery module, ossia score) find every
parameter with its type, range and choices, and follow it live. Values are still set over OSC
(osc.py, UDP 9010): this server is read-only.

On its own TCP port (9109), bound to every network: the page's server stays on 127.0.0.1.

    GET /                      the tree: {"FULL_PATH": "/", "CONTENTS": {"lumensynth": ...}}
    GET /<path>                the node at an OSC address, e.g. /lumensynth/pattern/hue
    GET /<path>?<ATTRIBUTE>    one attribute of it: {"VALUE": [0.5]} (204 if it has none)
    GET /?HOST_INFO            NAME, OSC_PORT (the OSC port), OSC_TRANSPORT UDP and EXTENSIONS
    GET / with Upgrade: websocket   the stream (below)

A parameter's node has FULL_PATH, TYPE, VALUE, RANGE, ACCESS (3: read and write; 2: write only),
UNIT, DESCRIPTION (its tip) and CLIPMODE "both". TYPE is "f" for a float, "i" for a float of whole
numbers, "s" with RANGE [{"VALS": [...]}] for a choice, "T" for a toggle, "s" for a colour ("#rrggbb")
or text, and "I" for a Trigger (write only). Verbs with names are choice nodes, write only:
<instance>/preset/recall (the module's Preset names), <instance>/copy_to and <instance>/swap_with
(the ids of the patch's other instances of its module, when it has any: instance_values.py, #144) and
<group>/swap (the Group library's names); <instance>/defaults (Reset to defaults) is a Trigger. A Router's outputs (a Bus router's program and preview) are choices of its input numbers,
"1" up to the highest wired one. A Group's Controls are nodes at the Group's address, as their
inner parameters. The host's tap, link, beats_per_bar, restart_on_bar, stage_white and blackout (a toggle: every
Output to black and back, blackout.py) are nodes too.
An instance's floats' glide times are nodes under <instance>/glide/<param> (seconds, 0 to
params.GLIDE_MAX; #328): an OSCQuery client can set them, as /lumensynth/<instance>/<param>/glide,
but not nest them under the parameter, since Chataigne makes a node with CONTENTS a container and
drops its value. Glide 0 lets a timeline's automation, sent to the plain address, land as drawn.

The WebSocket (RFC 6455; the framing is viewer_feed.py's):
  client -> host   text {"COMMAND": "LISTEN", "DATA": "<path>"} / {"COMMAND": "IGNORE", ...}:
                   stream a node's value (a container's: every value under it), starting with
                   its value now, or stop
  host -> client   binary: one OSC message per value that changed (a toggle as 1/0, a choice by
                   name), the diff and at most 30 a second per client as feedback.py's
                   (feedback.changed, feedback.Throttle);
                   text {"COMMAND": "PATH_ADDED", "DATA": <the new node>}, "PATH_REMOVED"
                   (DATA: its path), "PATH_RENAMED" ({"OLD", "NEW"}) and "PATH_CHANGED" (its path:
                   its type, range or choices changed) as instances, Groups, Presets and wires
                   come and go

No extra dependencies: the standard library's HTTP server.
"""
import json
import logging
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler

from . import background
from . import groups as groups_module
from . import instance_values
from . import routers
from . import tcp_port
from .clock import QUANTIZE
from .feedback import Throttle
from .feedback import Worker
from .feedback import changed
from .messages import PREFIX
from .old_names import Names
from .osc import build_message
from .params import GLIDE_MAX
from .viewer_feed import CLOSE_TOO_BIG
from .viewer_feed import OPCODE_BINARY
from .viewer_feed import OPCODE_CLOSE
from .viewer_feed import OPCODE_PING
from .viewer_feed import OPCODE_PONG
from .viewer_feed import OPCODE_TEXT
from .viewer_feed import accept_key
from .viewer_feed import close_frame
from .viewer_feed import frame_head
from .viewer_feed import read_frame

OSCQUERY_PORT = 9109              # not 9012, its default until 0.3.22 (settings.FORMER_PORTS)
MAX_CLIENTS = 16                            # WebSockets at once: more are refused (503)
ROOT = PREFIX.strip("/")                    # the tree's one top container: lumensynth
EXTENSIONS = {"ACCESS": True, "VALUE": True, "RANGE": True, "TYPE": True, "DESCRIPTION": True,
              "UNIT": True, "CLIPMODE": True, "LISTEN": True, "PATH_ADDED": True, "PATH_REMOVED": True,
              "PATH_RENAMED": True, "PATH_CHANGED": True, "TAGS": False, "CRITICAL": False,
              "EXTENDED_TYPE": False, "OVERLOADS": False, "HTML": False}
READ_WRITE, WRITE_ONLY = 3, 2
LISTING = "listing the values for OSCQuery"  # the job (background.py), as the frame log names it
LIBRARY_EVERY = 1.0                         # seconds between looks at the Preset and Group libraries, and
                                            # between ticks that build the whole tree, not only what moves
GLIDE = "glide"                             # <instance>/glide/<param>: a float's glide time
STATE = ("TYPE", "RANGE", "ACCESS", "UNIT", "DESCRIPTION", "CLIPMODE", "CONTENTS")     # not VALUE
log = logging.getLogger("lumensynth.oscquery")


# ---------------------------------------------------------------- the tree ---
def libraries(host):
    """The names the verbs offer: {"presets": {module id: [Preset names]}, "groups": [the Group
    library's names]}. They are read from the settings folder, so the server keeps them a while."""
    with host.lock:
        modules = {i.manifest.id for i in (host.graph.instances.values() if host.graph else ())}
    return {"presets": {m: host.presets.names(m) for m in sorted(modules)},
            "groups": host.group_library.names()}


def _leaf(path, p, values, description=None):
    """A parameter's node (p a manifest Parameter, `values` its instance's Values)."""
    node = {"FULL_PATH": path, "ACCESS": READ_WRITE, "DESCRIPTION": description or p.tip or p.name or p.id}
    if p.type == "trigger":
        return {**node, "TYPE": "I", "ACCESS": WRITE_ONLY}
    v = values.modulated(p) if p.id in values.mods else values.targets[p.id]
    if p.type == "float":
        lo, hi = values.range(p)
        if p.whole:
            node.update(TYPE="i", VALUE=[int(round(v))], RANGE=[{"MIN": int(round(lo)), "MAX": int(round(hi))}])
        else:
            node.update(TYPE="f", VALUE=[float(v)], RANGE=[{"MIN": float(lo), "MAX": float(hi)}])
        node["CLIPMODE"] = ["both"]
        if p.unit:
            node["UNIT"] = [p.unit]
    elif p.type == "choice":
        node.update(TYPE="s", VALUE=[str(v)], RANGE=[{"VALS": list(p.choices)}])
    elif p.type == "toggle":
        node.update(TYPE="T", VALUE=[bool(v)])
    else:                                   # a colour ("#rrggbb") or text
        node.update(TYPE="s", VALUE=[str(v)])
    return node


def _glide(path, p, values):
    """A float's glide-time node (<instance>/glide/<param>: #328)."""
    return {"FULL_PATH": path, "TYPE": "f", "ACCESS": READ_WRITE, "VALUE": [float(values.glide_time(p))],
            "RANGE": [{"MIN": 0.0, "MAX": GLIDE_MAX}], "UNIT": ["s"], "CLIPMODE": ["both"],
            "DESCRIPTION": f"{p.name or p.id}: glide time"}


def _router_output(node, inst):
    """A Router output's node as a choice of its input numbers, "1" up to the highest wired one
    (and the one it shows, if that is higher)."""
    shown = node["VALUE"][0]
    top = max(routers.inputs_in_use(inst), shown, 1)
    node = {k: v for k, v in node.items() if k not in ("CLIPMODE", "UNIT")}
    return {**node, "TYPE": "s", "VALUE": [str(shown)], "RANGE": [{"VALS": [str(n) for n in range(1, top + 1)]}]}


def _verb(path, names, description):
    return {"FULL_PATH": path, "TYPE": "s", "ACCESS": WRITE_ONLY, "RANGE": [{"VALS": list(names)}],
            "DESCRIPTION": description}


def _entry_name(name, iid):
    """An instance's or Group's DESCRIPTION: its name and its id, "Router A (routera)". Chataigne
    finds a container it already has by DESCRIPTION and keeps that one's address, so the id in it
    makes a renamed instance a new container at its new address (and no two are alike)."""
    return f"{name} ({iid})" if name and name != iid else iid


def _container(path, description):
    return {"FULL_PATH": path, "DESCRIPTION": description, "CONTENTS": {}}


def namespace(host, libs, breathe=False):
    """The tree, flat: ({OSC address: node without CONTENTS (containers have an empty one)},
    {an entry's address (/lumensynth/<id>): the instance or Group it stands for}), in patch order.
    `libs`: libraries(). `breathe`: let a frame have the host's lock between instances
    (Host.breathe; the caller mustn't hold it): a big patch's tree held it 15-20 ms (#683)."""
    flat, owners = {}, {}
    top = "/" + ROOT
    flat["/"] = _container("/", "MagicLumenSynth")
    flat[top] = _container(top, "MagicLumenSynth")
    with host.lock:
        clock = host.clock
        flat[top + "/tap"] = {"FULL_PATH": top + "/tap", "TYPE": "I", "ACCESS": WRITE_ONLY,
                              "DESCRIPTION": "Tap tempo on the master clock"}
        for leaf, says in (("halve_tempo", "Tap tempo's ÷2: the master tempo halved"),
                           ("double_tempo", "Tap tempo's ×2: the master tempo doubled"),
                           ("tempo_up", "The master tempo one BPM up"),
                           ("tempo_down", "The master tempo one BPM down"),
                           ("resync", "Resync: the beat nearest now starts a bar")):
            flat[f"{top}/{leaf}"] = {"FULL_PATH": f"{top}/{leaf}", "TYPE": "I", "ACCESS": WRITE_ONLY, "DESCRIPTION": says}
        flat[top + "/beats_per_bar"] = {"FULL_PATH": top + "/beats_per_bar", "TYPE": "i", "ACCESS": READ_WRITE,
                                        "VALUE": [int(clock.beats_per_bar)], "RANGE": [{"MIN": 1, "MAX": 16}],
                                        "CLIPMODE": ["both"], "DESCRIPTION": "Beats in the master clock's bar"}
        flat[top + "/quantize"] = {"FULL_PATH": top + "/quantize", "TYPE": "s", "ACCESS": READ_WRITE,
                                   "VALUE": [clock.quantize], "RANGE": [{"VALS": list(QUANTIZE)}],
                                   "DESCRIPTION": "The global Quantize: where a module set to global lands"}
        flat[top + "/restart_on_bar"] = {"FULL_PATH": top + "/restart_on_bar", "TYPE": "T", "ACCESS": READ_WRITE,
                                         "VALUE": [bool(clock.restart)],
                                         "DESCRIPTION": "Modulators restart on the bar (those left to the clock)"}
        flat[top + "/link"] = {"FULL_PATH": top + "/link", "TYPE": "T", "ACCESS": READ_WRITE,
                               "VALUE": [bool(host.link.enabled)], "DESCRIPTION": "Ableton Link"}
        flat[top + "/blackout"] = {"FULL_PATH": top + "/blackout", "TYPE": "T", "ACCESS": READ_WRITE,
                                   "VALUE": [bool(host.blackout.on)],
                                   "DESCRIPTION": "Blackout: every Output fades to black, and back"}
        flat[top + "/stage_white"] = {"FULL_PATH": top + "/stage_white", "TYPE": "f", "ACCESS": READ_WRITE,
                                      "VALUE": [float(host.stage_white)], "RANGE": [{"MIN": 1800.0, "MAX": 10000.0}],
                                      "UNIT": ["K"], "CLIPMODE": ["both"],
                                      "DESCRIPTION": "The Stage white: the venue's white light"}
        flat[top + "/canvas"] = {"FULL_PATH": top + "/canvas", "TYPE": "ii", "ACCESS": READ_WRITE,
                                 "VALUE": [int(v) for v in host.size], "RANGE": [{"MIN": 1, "MAX": host.max_canvas}] * 2,
                                 "UNIT": ["px", "px"], "CLIPMODE": ["none", "none"],
                                 "DESCRIPTION": "The canvas the patch runs at: width and height"}
        graph = host.graph
        instances = dict(graph.instances) if graph else {}
        for inst in instances.values():
            if breathe:
                host.breathe()
                if host.graph is not graph:     # another patch loaded meanwhile: build that one's
                    break
            base = f"{top}/{inst.id}"
            flat[base] = _container(base, _entry_name(inst.name, inst.id))
            owners[base] = inst
            outputs = {port.id for port in inst.manifest.outputs} if routers.of(inst) is not None else set()
            for p in inst.manifest.parameters:
                node = _leaf(f"{base}/{p.id}", p, inst.values)
                flat[node["FULL_PATH"]] = _router_output(node, inst) if p.id in outputs and p.type == "float" else node
            floats = [p for p in inst.manifest.parameters if p.type == "float" and p.id not in outputs]
            if floats and inst.manifest.parameter(GLIDE) is None:
                flat[f"{base}/{GLIDE}"] = _container(f"{base}/{GLIDE}", "Glide times")
                for p in floats:
                    flat[f"{base}/{GLIDE}/{p.id}"] = _glide(f"{base}/{GLIDE}/{p.id}", p, inst.values)
            if inst.manifest.parameter("preset") is None:
                flat[base + "/preset"] = _container(base + "/preset", "Presets")
                flat[base + "/preset/recall"] = _verb(base + "/preset/recall",
                                                      libs["presets"].get(inst.manifest.id, ()),
                                                      "Recall a Preset (its values glide)")
            others = [i.id for i in instances.values() if i.manifest.id == inst.manifest.id and i is not inst]
            for verb, says in ((instance_values.COPY_TO, "Copy values to: that instance of the module takes these values"),
                               (instance_values.SWAP_WITH, "Swap values with: this and that instance swap values")):
                if others and inst.manifest.parameter(verb) is None:
                    flat[f"{base}/{verb}"] = _verb(f"{base}/{verb}", others, says)
            if inst.manifest.parameter(instance_values.DEFAULTS) is None:
                flat[f"{base}/{instance_values.DEFAULTS}"] = {
                    "FULL_PATH": f"{base}/{instance_values.DEFAULTS}", "TYPE": "I", "ACCESS": WRITE_ONLY,
                    "DESCRIPTION": "Reset to defaults: as a new one starts (defaults, no modulators, depths, Ranges or glides)"}
        for g in groups_module.of(host.fields):
            gid = g.get("id")
            if not isinstance(gid, str) or f"{top}/{gid}" in flat:
                continue
            base = f"{top}/{gid}"
            flat[base] = _container(base, _entry_name(g.get("name"), gid))
            owners[base] = g
            for c in g.get("controls", []):
                inst = instances.get(c["param"][0])
                p = inst.manifest.parameter(c["param"][1]) if inst else None
                if p is not None:
                    flat[f"{base}/{c['id']}"] = _leaf(f"{base}/{c['id']}", p, inst.values, c.get("name"))
            if groups_module.control(g, "swap") is None:
                flat[base + "/swap"] = _verb(base + "/swap", libs["groups"], "Swap its inside for a library Group (live)")
        again = host.graph is not graph
    if again:                           # (with the lock let go: breathe lets it go once)
        return namespace(host, libs, breathe)
    _unique_descriptions(flat)
    return flat, owners


def values_of(host, keys):
    """namespace()'s VALUE nodes for the parameters `keys` ({(instance id, parameter id)}), at their
    instance's address and at each Group's Control that shows one, {path: node}: what a batch of
    value messages set, or what moves with no edit, without building the whole tree (#669: on a
    big patch that held the host's lock about 14 ms, 30 times a second). A Router's outputs and
    Triggers aren't among them (their node isn't a plain value: the whole tree's update)."""
    out = {}
    top = "/" + ROOT
    with host.lock:
        instances = host.graph.instances if host.graph else {}
        for iid, pid in sorted(keys):
            inst = instances.get(iid)
            p = inst.manifest.parameter(pid) if inst is not None else None
            if p is not None and p.type != "trigger":
                out[f"{top}/{iid}/{pid}"] = _leaf(f"{top}/{iid}/{pid}", p, inst.values)
        for g in groups_module.of(host.fields):
            gid = g.get("id")
            if not isinstance(gid, str) or gid in instances:
                continue
            for c in g.get("controls", []):
                if tuple(c["param"]) in keys:
                    inst = instances.get(c["param"][0])
                    p = inst.manifest.parameter(c["param"][1]) if inst else None
                    if p is not None and p.type != "trigger":
                        out[f"{top}/{gid}/{c['id']}"] = _leaf(f"{top}/{gid}/{c['id']}", p, inst.values)
    return out


def plain_values(host, keys):
    """Whether values_of(keys) says all that changed: none of them a Router's output (its node's
    choices follow the value it shows)."""
    with host.lock:
        instances = host.graph.instances if host.graph else {}
        for iid, pid in keys:
            inst = instances.get(iid)
            if inst is not None and routers.of(inst) is not None and pid in {q.id for q in inst.manifest.outputs}:
                return False
    return True


def _unique_descriptions(flat):
    """Give each node a DESCRIPTION none of its siblings has: Chataigne names what it builds by
    DESCRIPTION, and two alike (four instances called Interference) become one. A shared one
    gets the node's key: "Interference (interference2)"."""
    seen = {}
    for path, n in flat.items():
        if path != "/":
            seen.setdefault((_parent(path), n.get("DESCRIPTION", "").lower()), []).append(path)
    for paths in seen.values():
        if len(paths) > 1:
            for path in paths:
                flat[path]["DESCRIPTION"] = f"{flat[path].get('DESCRIPTION', '')} ({path.rsplit('/', 1)[1]})"


def _parent(path):
    return "/" if path.count("/") <= 1 else path.rsplit("/", 1)[0]


def nest(flat, path="/", kids=None):
    """The node at `path` with its CONTENTS filled in from `flat` (namespace's), or None."""
    if path not in flat:
        return None
    if kids is None:
        kids = {}
        for p in flat:
            if p != "/":
                kids.setdefault(_parent(p), []).append(p)
    node = dict(flat[path])
    if "CONTENTS" in node:
        node["CONTENTS"] = {p.rsplit("/", 1)[1]: nest(flat, p, kids) for p in kids.get(path, ())}
    return node


def find(flat, path):
    """The address in `flat` that `path` is, ignoring case and slashes at the ends, or None."""
    path = "/" + path.strip("/")
    if path in flat:
        return path
    low = path.lower()
    return next((p for p in flat if p.lower() == low), None)


def wire_args(node):
    """A node's VALUE as OSC arguments: a toggle as 1/0 (what Chataigne reads a bool from)."""
    return [int(v) if isinstance(v, bool) else v for v in node["VALUE"]]


def host_info(name, osc_port):
    return {"NAME": name, "OSC_PORT": int(osc_port), "OSC_TRANSPORT": "UDP", "EXTENSIONS": dict(EXTENSIONS)}


def _state(flat):
    """{path: what PATH_CHANGED watches of its node (STATE), as text}: only compared, so repr, as
    namespace builds a node's fields alike each time; json.dumps took a big patch's 45 ms (#683)."""
    return {p: repr([n.get(k) for k in STATE]) for p, n in flat.items()}


def _entry(path):
    """The entry (/lumensynth/<id>) a path is in, or None for / and /lumensynth."""
    parts = path.split("/")
    return "/".join(parts[:3]) if len(parts) >= 3 else None


def path_events(old, new, old_owners, new_owners, new_flat):
    """The PATH_* messages ({"COMMAND", "DATA"}) taking the tree `old` to `new` (_state's): an
    entry gone is PATH_REMOVED, a new one PATH_ADDED, and one whose instance or Group now has
    another id PATH_RENAMED; inside an entry, the topmost node added or removed, and each whose
    type, range or choices changed (PATH_CHANGED)."""
    events = []
    old_entries = {e for e in map(_entry, old) if e}
    new_entries = {e for e in map(_entry, new) if e}
    gone, came = sorted(old_entries - new_entries), [e for e in dict.fromkeys(map(_entry, new)) if e and e not in old_entries]
    moved = {}                              # new entry -> old entry
    for e in came:
        owner = new_owners.get(e)
        was = next((o for o in gone if owner is not None and old_owners.get(o) is owner and o not in moved.values()), None)
        if was is not None:
            moved[e] = was
    for e in gone:
        if e not in moved.values():
            events.append({"COMMAND": "PATH_REMOVED", "DATA": e})
    for e in came:
        if e in moved:
            events.append({"COMMAND": "PATH_RENAMED", "DATA": {"OLD": moved[e], "NEW": e}})
        else:
            events.append({"COMMAND": "PATH_ADDED", "DATA": nest(new_flat, e)})

    def before(path):                       # the path it had in `old` (a renamed entry's old one)
        e = _entry(path)
        return moved[e] + path[len(e):] if e in moved else path

    kept = (new_entries & old_entries) | set(moved)
    olds = {before(p): p for p in new if _entry(p) in kept}
    added = [p for p in new if _entry(p) in kept and before(p) not in old]
    removed = [p for p in old if _entry(p) in (old_entries & new_entries) | set(moved.values()) and p not in olds]
    for p in removed:
        if _parent(p) not in removed:
            events.append({"COMMAND": "PATH_REMOVED", "DATA": p})
    for p in added:
        if _parent(p) not in added:
            events.append({"COMMAND": "PATH_ADDED", "DATA": nest(new_flat, p)})
    for p in new:
        if (_entry(p) in kept and p not in added and old.get(before(p)) != new[p]
                and not (p in moved and p == _entry(p))):      # a renamed one's own name: in its PATH_RENAMED
            events.append({"COMMAND": "PATH_CHANGED", "DATA": p})
    return events


# ---------------------------------------------------------------- clients ---
class Client:
    """One OSCQuery client's WebSocket: the paths it LISTENs to, and the thread that sends to it
    (so a slow client never holds up the host)."""

    def __init__(self, sock, server):
        self.sock, self.server = sock, server
        self.listening = set()              # paths (a container's: everything under it)
        self.closed = False
        self._values = {}                   # address -> args, the latest only
        self._texts = []                    # PATH_* messages, in order
        self._have = threading.Condition()
        self._write = threading.Lock()      # one frame at a time: the sender's, a pong, a close
        self._thread = threading.Thread(target=self._send, name="oscquery client", daemon=True)
        self._thread.start()

    def listens(self, path):
        path = path.lower()
        return any(path == p or p == "/" or path.startswith(p + "/") for p in tuple(self.listening))   # the
                                            # reader thread adds to it as we go

    def offer(self, msgs=(), texts=()):
        with self._have:
            self._values.update(msgs)
            self._texts += texts
            self._have.notify()

    def _send(self):
        while True:
            with self._have:
                while not (self._values or self._texts) and not self.closed:
                    self._have.wait()
                if self.closed:
                    return
                texts, self._texts = self._texts, []
                values, self._values = list(self._values.items()), {}
            try:
                for t in texts:
                    data = json.dumps(t).encode("utf-8")
                    self._sendall(frame_head(OPCODE_TEXT, len(data)) + data)
                for addr, args in values:   # one message a frame: what Chataigne reads
                    data = build_message(addr, *args)
                    self._sendall(frame_head(OPCODE_BINARY, len(data)) + data)
            except OSError:
                self.server.detach(self)
                return

    def _sendall(self, data):
        with self._write:
            self.sock.sendall(data)

    def _recv(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("the client closed")
            buf += chunk
        return buf

    def serve(self):
        """Read the client's messages until it closes (on the thread that accepted it)."""
        try:
            while not self.closed:
                opcode, payload = read_frame(self._recv)
                if opcode is None:
                    self._sendall(close_frame(CLOSE_TOO_BIG))
                    break
                if opcode == OPCODE_CLOSE:
                    break
                if opcode == OPCODE_PING:
                    self._sendall(frame_head(OPCODE_PONG, len(payload)) + payload)
                elif opcode == OPCODE_TEXT:
                    self.command(payload)
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            self.server.detach(self)

    def command(self, payload):
        try:
            msg = json.loads(payload.decode("utf-8"))
        except ValueError:
            return
        if not isinstance(msg, dict) or not isinstance(msg.get("DATA"), str):
            return
        path = ("/" + msg["DATA"].strip("/")).lower()
        if msg.get("COMMAND") == "LISTEN":
            self.listening.add(path)
            self.server.listened(self, path)
        elif msg.get("COMMAND") == "IGNORE":
            self.listening.discard(path)

    def close(self):
        with self._have:
            self.closed = True
            self._have.notify()
        try:
            self.sock.close()
        except OSError:
            pass


# ---------------------------------------------------------------- the server ---
class OscQueryServer:
    """The OSCQuery server for a Host (see the module docstring). `name` and `osc_port` are what
    ?HOST_INFO says; the app calls tick() every frame, so modulated values stream."""

    def __init__(self, host, name, osc_port, now=time.monotonic):
        self.host, self.name, self.osc_port, self.now = host, name, osc_port, now
        self.lock = threading.RLock()
        self.clients = []
        self.throttle = Throttle(lambda c, msgs: c.offer(msgs), self.lock)
        self.last = {}                      # address -> args last streamed
        self.shape = self.owners = None     # the tree as last told (_state), and its entries' owners
        self.old_names = False              # the names of 0.3 and earlier in the tree (old_names.py)
        self.libs = None
        self._libs_at = None
        self._next_update = 0.0             # self.now() when the next update may run
        self._dirty = False                 # a change waits for it
        self._ticked = None                 # self.now() at the last tick: frames are running
        self._timer = None                  # a late update for a change between updates (on_change)
        self._next_full = 0.0               # self.now() when tick() next builds the whole tree
        self.server = self.thread = None
        self.port = None
        self.error = ""
        self.worker = Worker(self._work, "OSCQuery feedback")     # off the frame thread (#683)
        host.control_listeners.append(self.on_set)

    # ------------------------------------------------------------ lifecycle
    def start(self, port=OSCQUERY_PORT, bind="0.0.0.0"):
        """Serve on `port` (0: any free one), on every network unless `bind` says otherwise. False,
        with `error` saying why, if it can't: a port another program has on any of this computer's
        addresses, 127.0.0.1 alone included, is refused (tcp_port.py)."""
        self.stop()
        self.error = ""
        try:
            self.server = tcp_port.HttpServer((bind, int(port)), _handler(self))
        except OSError as e:
            self.error = f"Can't serve OSCQuery on TCP {port}: {tcp_port.refusal(e)}"
            return False
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, name="oscquery", daemon=True)
        self.thread.start()
        return True

    def stop(self):
        server, self.server = self.server, None
        if server is not None:
            server.shutdown()
            server.server_close()
        with self.lock:
            clients, self.clients = self.clients, []
        for c in clients:
            c.close()
        self.port = None

    def close(self):
        self.stop()
        self.worker.close()
        self.throttle.close()
        with self.lock:
            timer, self._timer = self._timer, None
        if timer is not None:
            timer.cancel()
        if self.on_set in self.host.control_listeners:
            self.host.control_listeners.remove(self.on_set)

    def status(self):
        with self.lock:
            return {"running": self.server is not None, "port": self.port, "error": self.error,
                    "clients": len(self.clients), "listening": sum(len(c.listening) for c in self.clients)}

    # ------------------------------------------------------------ the tree
    def _libraries(self, fresh=False):
        if fresh or self.libs is None or self.now() - self._libs_at >= LIBRARY_EVERY:
            self.libs, self._libs_at = libraries(self.host), self.now()
        return self.libs

    def tree(self, fresh=True):
        """namespace() now (never on the frame thread: it lets frames run meanwhile)."""
        flat, owners = namespace(self.host, self._libraries(fresh), breathe=True)
        return Names.of(self.host).tree(flat, owners) if self.old_names else (flat, owners)

    def use_old_names(self, on):
        """List and stream by the names of 0.3 and earlier, or by those of now: the clients are told
        of the paths that went and came."""
        if self.old_names != bool(on):
            self.old_names = bool(on)
            self.worker.post(("full", None))

    # ------------------------------------------------------------ clients
    def attach(self, sock):
        client = Client(sock, self)
        flat, owners = self.tree()
        state = _state(flat)                # not under our lock, which tick() takes on the frame thread
        with self.lock:
            self.clients.append(client)
            if self.shape is None:          # what the client's own GET will have read
                self.shape, self.owners = state, owners
                self.last = {p: wire_args(n) for p, n in flat.items() if "VALUE" in n}
        return client

    def detach(self, client):
        with self.lock:
            if client in self.clients:
                self.clients.remove(client)
            self.throttle.drop(client)
            if not self.clients:            # no one to tell: start afresh with the next
                self.shape = self.owners = None
        client.close()

    def listened(self, client, path):
        """A client began to LISTEN to `path`: send it the values there now, as they may have
        changed since it read the tree."""
        try:
            flat, _ = self.tree(fresh=False)
        except Exception:
            log.exception("OSCQuery LISTEN")
            return
        with self.lock:
            msgs = [(p, wire_args(n)) for p, n in flat.items() if "VALUE" in n and client.listens(p)
                    and (p.lower() == path or path == "/" or p.lower().startswith(path + "/"))]
            if msgs:
                self.throttle.queue(client, msgs)

    # ------------------------------------------------------------ events
    def on_set(self, params):
        """A control changed (Host.control_listeners, on the frame thread): `params`, the {(instance
        id, parameter id)} a batch of value messages set, streams their values alone (values_of);
        None, the whole tree's update (on_change). A fader's stream used to build the whole tree
        each time (#669). Only noted here: the worker (_work) does it."""
        if self.clients:
            self.worker.post(("set", None if params is None else frozenset(params)))

    def wait_sent(self, timeout=2.0):
        """Whether what was posted so far has been handled, waiting up to `timeout` s (tests)."""
        return self.worker.wait_idle(timeout)

    def _work(self, events):
        """The worker's: on_set's and tick's `events`, in order, done: the values the batches set
        and those moving, streamed in one go (values_of), and the whole tree's update once, if
        any asks for it (a patch edit, a Router's output, tick's once a LIBRARY_EVERY)."""
        with background.job(self.host, LISTING):
            self._stream_events(events)

    def _stream_events(self, events):
        keys, sets, update = set(), [], False
        for kind, arg in events:
            if kind == "full" or (kind == "set" and arg is None):
                update = True
            elif kind == "set":
                sets.append(arg)
        if any(kind == "moving" for kind, _ in events):
            keys |= self.host.moving_params()
        if sets:
            every = frozenset().union(*sets)
            if plain_values(self.host, every):
                keys |= every
            else:                           # a Router's output among them: the whole tree for those
                for k in sets:
                    if plain_values(self.host, k):
                        keys |= k
                    else:
                        update = True
        if keys:
            self._stream(keys)
        if update:
            self.on_change()

    def _stream(self, keys):
        """Stream the values of the parameters `keys` (values_of) that changed. Never raises."""
        try:
            nodes = values_of(self.host, keys)
            if self.old_names:
                nodes, _ = Names.of(self.host).tree(nodes)
            with self.lock:
                values = changed(self.last, [(p, wire_args(n)) for p, n in nodes.items()])
                for c in self.clients:
                    self.throttle.queue(c, [(a, v) for a, v in values if c.listens(a)])
        except Exception:
            log.exception("OSCQuery values")

    def on_change(self, fresh=False):
        """A control value (or the patch) changed: stream what changed to those LISTENing, and
        tell every client of the paths that came, went, were renamed or changed. At most one
        update per throttle interval (30 a second, the stream's own cap): a change in between
        is taken by the next, which tick() runs, or, with no frames running, a timer (#329: a
        timeline's 500 messages a second, each rebuilding the tree, cost frames). Never raises:
        it runs inside the host's control path."""
        with self.lock:
            if not self.clients:
                return
            now = self.now()
            if not fresh and now < self._next_update:
                self._dirty = True
                frames = self._ticked is not None and now - self._ticked < 0.5
                if not frames and self._timer is None:
                    self._timer = threading.Timer(self._next_update - now, self._late)
                    self._timer.daemon = True
                    self._timer.start()
                return
            self._next_update, self._dirty = now + self.throttle.min_interval, False
        try:
            self._update(fresh)
        except Exception:
            log.exception("OSCQuery update")

    def _late(self):
        with self.lock:
            self._timer = None
            dirty = self._dirty
        if dirty:
            self.on_change()

    def _update(self, fresh):
        with self.lock:
            if not self.clients:
                return
        flat, owners = self.tree(fresh)     # before our lock,
        state = _state(flat)                # as these: 40-60 ms on a big patch, and tick() takes our
        wired = [(p, wire_args(n)) for p, n in flat.items() if "VALUE" in n]    # lock on the frame thread
        with self.lock:
            if not self.clients:
                return
            events = [] if self.shape is None or state == self.shape else path_events(
                self.shape, state, self.owners, owners, flat)
            self.shape, self.owners = state, owners
            for c in self.clients:
                if events:
                    c.offer(texts=events)
            values = changed(self.last, wired)
            for c in self.clients:
                self.throttle.queue(c, [(a, v) for a, v in values if c.listens(a)])

    def tick(self):
        """A frame ran: modulated and fading values move (Host.moving_params), streamed at most 30
        times a second, and only while a client is connected; the whole tree, for the libraries and
        what else changes with no edit, once each LIBRARY_EVERY, or for a change that waits. On the
        frame thread, so only noted: the worker lists and sends them."""
        with self.lock:
            self._ticked = now = self.now()
            if not self.clients or now < self._next_update:
                return
            full = self._dirty or now >= self._next_full
            if full:
                self._next_full = now + LIBRARY_EVERY
            else:
                self._next_update = now + self.throttle.min_interval
        self.worker.post(("full" if full else "moving", None))     # the worker lists them (#683)

    # ------------------------------------------------------------ HTTP
    def answer(self, path, query):
        """(status, JSON body or None) for a GET of `path` with `query`."""
        if query.upper() == "HOST_INFO":
            return 200, host_info(self.name, self.osc_port)
        flat, _ = self.tree()
        found = find(flat, path)
        if found is None:
            return 404, None
        node = nest(flat, found)
        if query:
            attr = query.split("&")[0].upper()
            return (200, {attr: node[attr]}) if attr in node else (204, None)
        return 200, node


def _handler(server):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "MagicLumenSynth-OSCQuery"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _json(self, status, body):
            data = b"" if body is None else json.dumps(body).encode("utf-8")
            self.send_response(status)
            if body is not None:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _socket(self):
            key = self.headers.get("Sec-WebSocket-Key")
            if not key:
                return self._json(400, {"error": "a WebSocket"})
            if len(server.clients) >= MAX_CLIENTS:
                return self._json(503, {"error": f"{MAX_CLIENTS} clients already"})
            self.send_response(101, "Switching Protocols")
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept_key(key))
            self.end_headers()
            self.wfile.flush()
            self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.close_connection = True
            server.attach(self.connection).serve()      # until the client closes it

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if "websocket" in (self.headers.get("Upgrade") or "").lower():
                return self._socket()
            try:
                status, body = server.answer(path, query)
            except Exception:               # never leave a client without an answer
                log.exception("OSCQuery GET %s", self.path)
                status, body = 500, None
            self._json(status, body)

    return Handler
