"""OSC feedback sends names (scoobiekw/MagicLumenSynth#526): each Control's label, a Matrix
output's and a Router's inputs', on a rename, a Swap, a patch load and /lumensynth/sync, so a
controller's labels follow the patch."""
import copy
import os
import socket
import sys

import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth import routers  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.osc import OscServer  # noqa: E402
from lumensynth.osc import parse_packet  # noqa: E402

PATTERNS = {"format": 5, "instances": [
    {"id": "fringes", "module": "interference", "position": [300, 0]},
    {"id": "left", "module": "pattern", "params": {"pattern": "circles"}, "position": [0, 0]},
    {"id": "right", "module": "pattern", "position": [0, 200]},
    {"id": "router1", "module": "router", "position": [600, 0]}],
    "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
              {"from": ["right", "phase"], "to": ["fringes", "beam_b"]},
              {"from": ["fringes", "picture"], "to": ["router1", "input1"]},
              {"from": ["right", "picture"], "to": ["router1", "input2"]}]}
LABEL = "/lumensynth/left/spacing/label"            # the inner parameter's
OWN = "/lumensynth/group1/spacing/label"            # the Control's own address


class Listener:
    """A UDP socket on 127.0.0.1 standing in for a controller's feedback port."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]

    def received(self, timeout=0.3):
        out = []
        self.sock.settimeout(timeout)
        while True:
            try:
                data, _ = self.sock.recvfrom(65536)
            except socket.timeout:
                return dict(out)
            out.extend(parse_packet(data))

    def close(self):
        self.sock.close()


@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR], folder=str(tmp_path)) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["fringes", "left", "right"], "name": "Moire"},
                       {"op": "show_on_group", "param": ["left", "spacing"], "name": "Gap"}])
        yield h


@pytest.fixture
def ctl():
    c = Listener()
    yield c
    c.close()


@pytest.fixture
def fb(host, ctl):
    f = OscFeedback(host, port=ctl.port)
    f.configure(host="127.0.0.1")
    f.sync()
    ctl.received()
    yield f
    f.close()


def test_a_controls_label_is_its_name_at_the_parameters_address_and_the_controls_own():
    """Without a socket: what feedback reads (Host.controls)."""
    with Host((8, 6), ctx=standalone_context(330), module_dirs=[MODULES_DIR]) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "group", "ids": ["fringes", "left", "right"], "name": "Moire"},
                       {"op": "show_on_group", "param": ["left", "spacing"], "name": "Gap"}])
        got = dict(h.controls())
    assert got[LABEL] == ["Gap"] and got[OWN] == ["Gap"]
    assert "/lumensynth/left/angle/label" not in got        # not a Control: nothing to say


def test_renaming_a_control_sends_its_label_at_once(host, ctl, fb):
    host.apply_edits([{"op": "rename_control", "id": "group1", "control": "spacing", "name": "Width"}])
    got = ctl.received()
    assert got[LABEL] == ["Width"] and got[OWN] == ["Width"]
    assert "/lumensynth/left/spacing" not in got            # only what changed


def test_sync_resends_every_label(host, ctl, fb):
    OscServer(host, fb).handle("/lumensynth/sync", [], sender="127.0.0.1")
    got = ctl.received()
    assert got[LABEL] == ["Gap"]
    assert got["/lumensynth/router1/inputs/labels"][:2] == ["Moire", "Moire"]


def test_a_swap_relabels_the_controls_own_address(host, ctl, fb):
    doc = group_library.from_patch(host.patch(), "group1", "Wide")
    next(c for c in doc[group_library.GROUP]["controls"] if c["id"] == "spacing")["name"] = "Spread"
    host.group_library.save("Wide", doc)
    host.swap_group("group1", "Wide")
    got = ctl.received()
    assert got[OWN] == ["Spread"]                           # the Control's address stays across the Swap
    left = next(c["param"][0] for c in host.patch()["groups"][0]["controls"] if c["id"] == "spacing")
    assert got[f"/lumensynth/{left}/spacing/label"] == ["Spread"]


def test_loading_a_patch_sends_its_labels(host, ctl, fb):
    patch = host.patch()
    patch["groups"][0]["controls"][0]["name"] = "Loaded"
    host.load_patch(patch)
    assert ctl.received()[LABEL] == ["Loaded"]


def test_a_routers_inputs_are_labelled_after_what_feeds_them(host):
    got = dict(host.controls())
    labels = got["/lumensynth/router1/inputs/labels"]
    assert labels[:2] == ["Moire", "Moire"]                 # both fed from inside the Group, the Router outside it
    assert got["/lumensynth/router1/inputs"] == [2]


def test_a_matrix_outputs_label_follows_its_name_and_its_router_input_too(host, ctl, fb):
    host.apply_control_message("/lumensynth/instance/add", ["matrix", "matrix1"])
    host.apply_control_message("/lumensynth/wire/add", ["left", "picture", "matrix1", "input1"])
    host.apply_control_message("/lumensynth/wire/add", ["matrix1", "output1", "router1", "input3"])
    ctl.received()
    assert dict(host.controls())["/lumensynth/matrix1/output1/label"] == ["Output 1"]
    host.apply_edits([{"op": "label", "id": "matrix1", "port": "output1", "label": "Deck 1"}])
    got = ctl.received()
    assert got["/lumensynth/matrix1/output1/label"] == ["Deck 1"]
    assert got["/lumensynth/router1/inputs/labels"][2] == "Deck 1"


def test_a_routers_input_from_its_own_group_drops_the_groups_name(host):
    host.apply_control_message("/lumensynth/instance/rename", ["right", "moire_right"])
    host.apply_edits([{"op": "ungroup", "id": "group1"},
                      {"op": "group", "ids": ["fringes", "left", "moire_right", "router1"], "name": "Moire"}])
    for iid, name in (("fringes", "Moire fringes"), ("moire_right", "moire right")):
        assert host.apply_control_message(f"/lumensynth/{iid}/name", [name])
    assert dict(host.controls())["/lumensynth/router1/inputs/labels"][:2] == ["Fringes", "Right"]


def test_an_input_from_an_instance_with_no_name_is_labelled_with_its_id(host):
    host.graph.instances["fringes"].name = ""
    host.apply_edits([{"op": "ungroup", "id": "group1"}])
    assert routers.shown_input_labels(host.graph.instances["router1"], host.graph.instances, [])[0] == "fringes"
