"""The OSCQuery server (scoobiekw/MagicLumenSynth#326): a real headless Host behind it, over HTTP
and its WebSocket on 127.0.0.1, with a little client here playing Chataigne's generic OSCQuery
module: it reads the tree, LISTENs, and hears values and path changes."""
import base64
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import oscquery  # noqa: E402
from lumensynth.osc import parse_packet  # noqa: E402
from lumensynth.viewer_feed import OPCODE_BINARY  # noqa: E402
from lumensynth.viewer_feed import OPCODE_TEXT  # noqa: E402
from lumensynth.viewer_feed import read_frame  # noqa: E402

PATCH = {"format": 1, "instances": [
    {"id": "pattern1", "module": "pattern"},
    {"id": "color1", "module": "color", "name": "Grade"},
    {"id": "router1", "module": "router", "params": {"quantize": "immediate"}}],
    "wires": [{"from": ["pattern1", "picture"], "to": ["router1", "input1"]},
              {"from": ["color1", "picture"], "to": ["router1", "input2"]}]}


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


@pytest.fixture
def server(host):
    s = oscquery.OscQueryServer(host, "MagicLumenSynth on TEST", 9010)
    assert s.start(0, bind="127.0.0.1"), s.error
    yield s
    s.close()


def get(server, path):
    """(status, JSON or None) of a GET."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{server.port}{path}", timeout=5) as r:
            body = r.read()
            return r.status, json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        return e.code, None


def node(tree, path):
    for part in path.strip("/").split("/"):
        tree = tree["CONTENTS"][part]
    return tree


class WsClient:
    """A WebSocket client, as Chataigne's: masked text frames out; frames in, read on demand."""

    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET / HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            head += self.sock.recv(1)
        assert head.startswith(b"HTTP/1.1 101"), head

    def send(self, command, data):
        payload = json.dumps({"COMMAND": command, "DATA": data}).encode()
        mask = os.urandom(4)
        assert len(payload) < 126
        self.sock.sendall(bytes([0x81, 0x80 | len(payload)]) + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(payload)))

    def _recv(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError
            buf += chunk
        return buf

    def received(self, quiet=0.4):
        """[("osc", address, args) or ("text", message)] until the socket goes quiet."""
        out = []
        self.sock.settimeout(quiet)
        while True:
            try:
                opcode, payload = read_frame(self._recv)
            except (socket.timeout, TimeoutError):
                return out
            if opcode == OPCODE_BINARY:
                out += [("osc", a, v) for a, v in parse_packet(payload)]
            elif opcode == OPCODE_TEXT:
                out.append(("text", json.loads(payload)))

    def close(self):
        self.sock.close()


@pytest.fixture
def ws(server):
    c = WsClient(server.port)
    deadline = time.monotonic() + 5
    while not server.clients and time.monotonic() < deadline:
        time.sleep(0.01)
    yield c
    c.close()


def texts(msgs):
    return [m[1] for m in msgs if m[0] == "text"]


def oscs(msgs):
    return {m[1]: m[2] for m in msgs if m[0] == "osc"}


# ---------------------------------------------------------------- the tree ---
def test_the_tree_has_every_parameter_with_its_type_range_and_choices(server, host):
    status, tree = get(server, "/")
    assert status == 200 and tree["FULL_PATH"] == "/"

    spacing = node(tree, "/lumensynth/pattern1/spacing")
    assert spacing["FULL_PATH"] == "/lumensynth/pattern1/spacing"
    assert spacing["TYPE"] == "f" and spacing["ACCESS"] == 3 and spacing["CLIPMODE"] == ["both"]
    p = host.graph.instances["pattern1"].manifest.parameter("spacing")
    assert spacing["RANGE"] == [{"MIN": p.range[0], "MAX": p.range[1]}] and spacing["UNIT"] == ["canvas"]
    assert spacing["VALUE"] == [pytest.approx(p.default)] and spacing["DESCRIPTION"] == (p.tip or p.id)

    pattern = node(tree, "/lumensynth/pattern1/pattern")
    assert pattern["TYPE"] == "s" and pattern["RANGE"][0]["VALS"] == list(
        host.graph.instances["pattern1"].manifest.parameter("pattern").choices)
    assert node(tree, "/lumensynth/color1/invert")["TYPE"] == "T"
    assert node(tree, "/lumensynth/color1/invert")["VALUE"] == [False]
    assert node(tree, "/lumensynth/color1/posterize")["TYPE"] == "i"
    assert node(tree, "/lumensynth/pattern1/color")["TYPE"] == "s"
    take = node(tree, "/lumensynth/router1/take")
    assert take["TYPE"] == "I" and take["ACCESS"] == 2 and "VALUE" not in take
    assert node(tree, "/lumensynth/color1")["DESCRIPTION"] == "Grade (color1)"     # its name and id
    assert node(tree, "/lumensynth/tap")["TYPE"] == "I"
    assert node(tree, "/lumensynth/beats_per_bar")["RANGE"] == [{"MIN": 1, "MAX": 16}]


def test_siblings_never_share_a_description(server, host):
    """Chataigne names what it builds by DESCRIPTION: two alike would become one."""
    host.add_instance({"id": "color2", "module": "color", "name": "Grade"})
    _, tree = get(server, "/")

    assert node(tree, "/lumensynth/color1")["DESCRIPTION"] == "Grade (color1)"
    assert node(tree, "/lumensynth/color2")["DESCRIPTION"] == "Grade (color2)"
    assert node(tree, "/lumensynth/pattern1")["DESCRIPTION"] == "pattern1"     # no name: its id
    assert node(tree, "/lumensynth/pattern1/spacing")["DESCRIPTION"] != node(tree, "/lumensynth/pattern1/zoom")["DESCRIPTION"]
    flat, _ = server.tree()
    siblings = {}
    for path, n in flat.items():
        if path != "/":
            siblings.setdefault(path.rsplit("/", 1)[0] or "/", []).append(n["DESCRIPTION"].lower())
    assert all(len(d) == len(set(d)) for d in siblings.values())


def test_verbs_with_names_and_a_routers_outputs_are_choices(server, host):
    _, tree = get(server, "/")

    recall = node(tree, "/lumensynth/pattern1/preset/recall")
    assert recall["TYPE"] == "s" and recall["ACCESS"] == 2 and recall["RANGE"][0]["VALS"] == host.presets.names("pattern")
    program = node(tree, "/lumensynth/router1/program")
    assert program["TYPE"] == "s" and program["RANGE"] == [{"VALS": ["1", "2"]}] and program["VALUE"] == ["1"]


def test_copy_to_and_swap_with_offer_the_other_instances_of_the_module_and_defaults_is_a_trigger(server, host):
    """#144 (instance_values.py): verbs with the ids of the patch's other instances of its module."""
    _, tree = get(server, "/")
    assert "copy_to" not in node(tree, "/lumensynth/pattern1")["CONTENTS"]     # no other Pattern yet
    defaults = node(tree, "/lumensynth/pattern1/defaults")
    assert defaults["TYPE"] == "I" and defaults["ACCESS"] == 2

    host.add_instance({"id": "pattern2", "module": "pattern"})
    _, tree = get(server, "/")
    for verb in ("copy_to", "swap_with"):
        n = node(tree, f"/lumensynth/pattern1/{verb}")
        assert n["TYPE"] == "s" and n["ACCESS"] == 2 and n["RANGE"] == [{"VALS": ["pattern2"]}]
    assert node(tree, "/lumensynth/pattern2/copy_to")["RANGE"] == [{"VALS": ["pattern1"]}]


def test_a_groups_controls_and_swap_are_nodes(server, host):
    host.apply_edits([{"op": "group", "ids": ["color1"], "id": "fx", "name": "FX"},
                      {"op": "show_on_group", "param": ["color1", "hue_shift"], "name": "Hue"}])
    _, tree = get(server, "/")

    fx = node(tree, "/lumensynth/fx")
    assert fx["DESCRIPTION"] == "FX (fx)"
    control_id = next(iter(k for k in fx["CONTENTS"] if k != "swap"))
    assert fx["CONTENTS"][control_id]["TYPE"] == "f" and fx["CONTENTS"][control_id]["DESCRIPTION"] == "Hue"
    assert fx["CONTENTS"]["swap"]["RANGE"][0]["VALS"] == host.group_library.names()


def test_a_node_its_attribute_and_host_info(server):
    assert get(server, "/lumensynth/pattern1/spacing")[1]["TYPE"] == "f"
    assert get(server, "/LUMENSYNTH/Pattern1/spacing/")[1]["TYPE"] == "f"     # OSC ignores case
    assert set(get(server, "/lumensynth/pattern1/spacing?VALUE")[1]) == {"VALUE"}
    assert get(server, "/lumensynth/router1/take?VALUE")[0] == 204
    assert get(server, "/lumensynth/nothing")[0] == 404

    status, info = get(server, "/?HOST_INFO")
    assert status == 200 and info["NAME"] == "MagicLumenSynth on TEST"
    assert info["OSC_PORT"] == 9010 and info["OSC_TRANSPORT"] == "UDP"
    assert info["EXTENSIONS"]["LISTEN"] and info["EXTENSIONS"]["PATH_RENAMED"]


def test_the_canvas_size_is_a_node_of_two_whole_numbers(server, host):
    # scoobiekw/MagicLumenSynth#353: a controller sets the canvas, /lumensynth/canvas <w> <h>
    status, node = get(server, "/lumensynth/canvas")
    assert status == 200 and node["TYPE"] == "ii" and node["VALUE"] == list(host.size)
    most = host.max_canvas              # what the graphics card can draw, a side (#970)
    assert node["RANGE"] == [{"MIN": 1, "MAX": most}] * 2 and node["ACCESS"] == 3


def test_every_value_in_the_tree_is_one_its_osc_address_takes(server, host):
    """What Chataigne sends back: a node's VALUE (a toggle as 1/0, a choice by name) at its path."""
    flat, _ = server.tree()
    for path, n in flat.items():
        if "VALUE" in n and not path.endswith(("/link",)):
            assert host.apply_control_message(path, oscquery.wire_args(n)), path


# ---------------------------------------------------------------- the stream ---
def test_listen_streams_a_values_changes_and_ignore_stops_them(server, host, ws):
    ws.send("LISTEN", "/lumensynth/pattern1/spacing")
    ws.received()                                       # the LISTEN lands

    host.apply_control_message("/lumensynth/pattern1/spacing", [0.05])
    host.apply_control_message("/lumensynth/pattern1/zoom", [2.0])     # not listened to
    got = oscs(ws.received())
    assert got == {"/lumensynth/pattern1/spacing": [pytest.approx(0.05)]}

    ws.send("IGNORE", "/lumensynth/pattern1/spacing")
    ws.received()
    host.apply_control_message("/lumensynth/pattern1/spacing", [0.06])
    assert oscs(ws.received()) == {}


def test_listening_to_a_container_streams_what_is_under_it_in_the_form_chataigne_reads(server, host, ws):
    ws.send("LISTEN", "/lumensynth/color1")
    ws.received()

    host.apply_control_message("/lumensynth/color1/invert", [1])
    host.apply_control_message("/lumensynth/router1/preview", [2])
    got = oscs(ws.received())
    assert got == {"/lumensynth/color1/invert": [1]}           # a toggle as 1/0

    ws.send("LISTEN", "/lumensynth/router1/preview")
    ws.received()
    host.apply_control_message("/lumensynth/router1/preview", ["1"])   # the choice, as Chataigne sends it
    assert oscs(ws.received()) == {"/lumensynth/router1/preview": ["1"]}


def test_listen_sends_the_value_there_now(server, host, ws):
    """A value changed while no one listened still reaches a client as it begins to LISTEN."""
    host.apply_control_message("/lumensynth/pattern1/zoom", [3.0])
    ws.received()

    ws.send("LISTEN", "/lumensynth/pattern1/zoom")
    assert oscs(ws.received()) == {"/lumensynth/pattern1/zoom": [pytest.approx(3.0)]}


def test_a_renamed_instance_has_a_new_description(server, host, ws):
    """Chataigne finds a container by DESCRIPTION: a rename must change it, or the old address stays."""
    host.add_instance({"id": "pattern2", "module": "pattern", "name": "Dots"})
    ws.received()
    host.rename_instance("pattern2", "dots")
    assert get(server, "/lumensynth/dots?DESCRIPTION")[1] == {"DESCRIPTION": "Dots (dots)"}


def test_a_fast_stream_is_capped(server, host, ws):
    ws.send("LISTEN", "/")
    ws.received()

    for i in range(40):
        host.apply_control_message("/lumensynth/pattern1/zoom", [1.0 + i * 0.01])
    got = [m for m in ws.received() if m[0] == "osc" and m[1] == "/lumensynth/pattern1/zoom"]
    assert 1 <= len(got) <= 5                           # 40 changes, at most a few batches
    assert got[-1][2] == [pytest.approx(1.39)]          # and the last one wins


def test_adding_renaming_and_removing_an_instance_tell_the_client(server, host, ws):
    verbs = ["/lumensynth/pattern1/copy_to", "/lumensynth/pattern1/swap_with"]    # #144: a second Pattern to offer
    host.add_instance({"id": "pattern2", "module": "pattern"})
    added = texts(ws.received())
    assert [(m["COMMAND"], m["DATA"]["FULL_PATH"]) for m in added] == [("PATH_ADDED", "/lumensynth/pattern2")] \
        + [("PATH_ADDED", v) for v in verbs]
    assert "spacing" in added[0]["DATA"]["CONTENTS"]

    host.rename_instance("pattern2", "dots")
    assert texts(ws.received()) == [{"COMMAND": "PATH_RENAMED",
                                     "DATA": {"OLD": "/lumensynth/pattern2", "NEW": "/lumensynth/dots"}}] \
        + [{"COMMAND": "PATH_CHANGED", "DATA": v} for v in verbs]     # they offer dots now
    assert get(server, "/lumensynth/dots/spacing")[0] == 200

    host.remove_instance("dots")
    assert texts(ws.received()) == [{"COMMAND": "PATH_REMOVED", "DATA": p} for p in ["/lumensynth/dots", *verbs]]


def test_a_new_wire_into_a_router_changes_its_choices(server, host, ws):
    host.add_instance({"id": "pattern3", "module": "pattern"})
    ws.received()

    host.add_wire(("pattern3", "picture"), ("router1", "input3"))
    changed = {m["DATA"] for m in texts(ws.received()) if m["COMMAND"] == "PATH_CHANGED"}
    assert {"/lumensynth/router1/program", "/lumensynth/router1/preview"} <= changed
    assert get(server, "/lumensynth/router1/program?RANGE")[1] == {"RANGE": [{"VALS": ["1", "2", "3"]}]}


def test_a_new_display_name_changes_its_path(server, host, ws):
    host.apply_control_message("/lumensynth/color1/name", ["Warm"])
    assert {"COMMAND": "PATH_CHANGED", "DATA": "/lumensynth/color1"} in texts(ws.received())


def test_a_value_change_alone_changes_no_path(server, host, ws):
    host.apply_control_message("/lumensynth/pattern1/spacing", [0.07])
    host.apply_control_message("/lumensynth/color1/invert", [1])
    assert texts(ws.received()) == []


def test_path_events_name_the_topmost_node_added_or_removed():
    old = {"/": (), "/lumensynth": (), "/lumensynth/a": (), "/lumensynth/a/x": (("TYPE", "f"),)}
    new = {**old, "/lumensynth/a/preset": (("CONTENTS", "{}"),), "/lumensynth/a/preset/recall": (("TYPE", "s"),)}
    flat = {p: {"FULL_PATH": p, **({"CONTENTS": {}} if p.endswith("preset") else {})} for p in new}

    events = oscquery.path_events(old, new, {}, {}, flat)

    assert [(e["COMMAND"], e["DATA"]["FULL_PATH"]) for e in events] == [("PATH_ADDED", "/lumensynth/a/preset")]
    assert "recall" in events[0]["DATA"]["CONTENTS"]


def test_each_float_has_a_glide_time_node_that_sets_its_glide(server, host):
    """#328: Chataigne's OSCQuery module can turn a parameter's glide off, so automation sent to
    its plain address lands as drawn. The node is beside the parameter, not under it: Chataigne
    makes a node with CONTENTS a container and drops its value."""
    tree = server.tree()[0]
    glide = tree["/lumensynth/pattern1/glide/spacing"]
    assert glide["TYPE"] == "f" and glide["UNIT"] == ["s"] and glide["RANGE"] == [{"MIN": 0.0, "MAX": 60.0}]
    assert "CONTENTS" not in tree["/lumensynth/pattern1/spacing"]
    assert not any(p.startswith("/lumensynth/pattern1/glide/") and n.get("TYPE") != "f"
                   for p, n in tree.items() if p != "/lumensynth/pattern1/glide")
    assert host.apply_control_message("/lumensynth/pattern1/glide/spacing", [0.0])
    inst = host.graph.instances["pattern1"]
    assert inst.values.glide_time(inst.manifest.parameter("spacing")) == 0.0
    assert server.tree()[0]["/lumensynth/pattern1/glide/spacing"]["VALUE"] == [0.0]
    assert not any(p.startswith("/lumensynth/routera/glide/program") for p in tree)    # a choice in the tree
