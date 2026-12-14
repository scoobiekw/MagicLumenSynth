"""The example Chataigne project (docs/chataigne/MagicLumenSynth-show.noisette, written by
tools/chataigne_show.py; #330) against the starter rig: every message it sends is one the rig
answers, it is what the tool writes, and it is set up as docs/chataigne.md says."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import chataigne_show  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import rig  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402

W, H = 32, 24


def shipped():
    with open(chataigne_show.OUT, encoding="utf-8") as f:
        return json.load(f)


def by_name(items, name):
    return next(i for i in items if i["niceName"] == name)


def param(node, address):
    return next(p for p in node["parameters"] if p["controlAddress"] == address)


@pytest.fixture
def host(tmp_path):
    ctx = standalone_context(330)
    with Host((W, H), ctx=ctx, senders=Senders(), platform="win32", folder=str(tmp_path)) as h:
        h.load_patch(rig.starter())
        yield h
    ctx.release()


def test_the_shipped_project_is_what_the_tool_writes():
    assert shipped() == json.loads(json.dumps(chataigne_show.project()))


def test_every_message_the_project_sends_is_one_the_starter_rig_answers(host):
    sent = chataigne_show.sent(shipped())
    assert len(sent) >= 12
    for address, args in sent:
        assert host.apply_control_message(address, args), (address, args)


def test_its_cues_fire_a_take_a_swap_and_a_preset_recall_and_locate_the_transport():
    addresses = [a for a, _ in chataigne_show.sent(shipped())]
    for verb in ("/lumensynth/routera/take", "/lumensynth/group1/swap",
                 "/lumensynth/pattern3/preset/recall", "/lumensynth/link"):
        assert verb in addresses
    cues = by_name(shipped()["sequences"]["items"][0]["layers"]["items"], "Cues")["triggers"]["items"]
    for cue in cues:                  # each cue starts with a locate to its own time
        first = cue["consequences"]["items"][0]["command"]
        assert first["parameters"][0]["value"] == "/lumensynth/transport/locate"
        assert first["argManager"]["items"][0]["param"]["value"] == param(cue, "/time")["value"]


def test_it_talks_to_the_apps_ports_plays_at_load_chases_ltc_and_joins_link():
    doc = shipped()
    modules = doc["modules"]["items"]
    osc = by_name(modules, "LumenSynth")["params"]["containers"]
    assert param(osc["oscInput"], "/localPort")["value"] == 9011
    assert param(osc["oscOutputs"]["items"][0], "/remotePort")["value"] == 9010
    assert {m["type"] for m in modules} == {"OSC", "Ableton Link", "Sound Card"}
    show = doc["sequences"]["items"][0]
    assert param(show, "/playAtLoad")["value"] is True
    ltc = param(show, "/ltcSyncModule")
    assert ltc["value"] == "/soundCard" and ltc["enabled"]
    assert param(show, "/ltcSyncTolerance")["value"] == 0.05


def test_its_automation_goes_to_a_now_address_so_it_isnt_glided():
    layer = by_name(shipped()["sequences"]["items"][0]["layers"]["items"], "Crossfade")
    out = layer["containers"]["mapping"]["outputs"]["items"][0]["command"]
    assert out["parameters"][0]["value"].endswith("/now")
