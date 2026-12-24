"""The global Quantize (scoobiekw/MagicLumenSynth#903), through the headless Host: a module whose
Quantize is "global" lands where the master clock's own Quantize says, any other choice overrides
it, and a patch from before it lands its cuts when it did. And the tempo's steps of one BPM.

Time is the Host's own (set_time), so nothing here sleeps. The master clock runs on tap tempo's
default 120 BPM: beat b falls at b / 2 seconds."""
import glob
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.host import _quantize_as_saved  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
QUANTIZE = "/lumensynth/quantize"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        yield h


def patch(own=None, **clock):
    return {"format": 1, **({"clock": clock} if clock else {}),
            "instances": [{"id": "router1", "module": "router", "params": {} if own is None else {"quantize": own}},
                          *({"id": f"flat{n}", "module": "flat"} for n in (1, 2))],
            "wires": [{"from": [f"flat{n}", "picture"], "to": ["router1", f"input{n}"]} for n in (1, 2)]}


def program(host, beat):
    host.set_time(beat / 2)
    host.run_frame()
    return dict(host.controls())["/lumensynth/router1/program"][0]


def lands(host):
    """The beat a cut sent on beat 1.5 lands on."""
    assert program(host, 1.5) == 1
    assert host.apply_control_message("/lumensynth/router1/program", [2])
    return next(beat for beat in (1.6, 2.0, 4.0) if program(host, beat) == 2)


@pytest.mark.parametrize("when, beat", [("immediate", 1.6), ("next_beat", 2.0), ("next_bar", 4.0)])
def test_a_module_on_global_lands_where_the_global_quantize_says(host, when, beat):
    host.load_patch(patch("global"))
    assert host.apply_control_message(QUANTIZE, [when])
    assert lands(host) == beat


def test_a_module_with_a_quantize_of_its_own_overrides_the_global_one(host):
    host.load_patch(patch("immediate", quantize="next_bar"))
    assert lands(host) == 1.6


def test_a_new_module_follows_the_global_quantize(host):
    host.load_patch(patch(quantize="next_bar"))
    assert dict(host.controls())["/lumensynth/router1/quantize"] == ["global"]
    assert lands(host) == 4.0


def test_a_patch_from_before_the_global_quantize_lands_as_it_did(host):
    old = patch()
    host.load_patch(old)
    assert old == patch()                                           # the caller's is untouched
    assert host.apply_control_message(QUANTIZE, ["next_bar"])
    assert lands(host) == 2.0                                       # the Bus router's default of then
    saved = host.patch()
    assert next(i for i in saved["instances"] if i["id"] == "router1")["params"]["quantize"] == "next_beat"


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(ROOT, "patches", "*.json"))), ids=os.path.basename)
def test_a_bundled_patch_keeps_each_modules_quantize(host, path):
    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    before = {"router": "next_beat", "matrix": "next_beat", "mixer": "immediate"}
    want = {i["id"]: (i.get("params") or {}).get("quantize", before[i["module"]])
            for i in doc["instances"] if i["module"] in before}
    if not want:
        pytest.skip("no Router or Mixer")
    filled = json.loads(json.dumps(doc))
    _quantize_as_saved(filled)
    assert {i["id"]: i["params"]["quantize"] for i in filled["instances"] if i["id"] in want} == want


def test_the_global_quantize_is_saved_with_the_patch_and_sent_back(host):
    host.load_patch(patch("global"))
    assert host.patch()["clock"]["quantize"] == "next_beat"
    assert host.apply_control_message(QUANTIZE, ["next_bar"])
    assert not host.apply_control_message(QUANTIZE, ["global"]) and not host.apply_control_message(QUANTIZE, [])
    sent = dict(host.controls())
    assert sent[QUANTIZE] == ["next_bar"] and sent["/lumensynth/beats_per_bar"] == [4]
    host.set_time(0.1)
    host.run_frame()
    assert dict(host.controls())["/lumensynth/clock_source"] == ["Tap"]
    host.load_patch(host.patch())
    assert host.status()["clock"]["quantize"] == "next_bar"
    take = next(t for t in host.triggers() if t["address"] == "/lumensynth/router1/take")
    assert take["quantize"] == "next_bar"                           # a mode, never "global"


def test_the_tempo_steps_by_one_bpm_and_stays_in_range(host):
    host.load_patch(patch())
    host.run_frame()
    bpm = lambda: (host.set_time(host.time + 0.01), host.run_frame(), host.status()["clock"]["bpm"])[-1]  # noqa: E731
    assert host.apply_control_message("/lumensynth/tempo_up", []) and bpm() == pytest.approx(121)
    assert host.apply_control_message("/lumensynth/tempo_up", [0]) and bpm() == pytest.approx(121)      # a release
    for _ in range(2):
        assert host.apply_control_message("/lumensynth/tempo_down", [1])
    assert bpm() == pytest.approx(119)
    for _ in range(2):
        assert host.apply_control_message("/lumensynth/double_tempo", [])
    assert host.apply_control_message("/lumensynth/tempo_up", []) and bpm() == pytest.approx(477)
    for _ in range(23):
        host.apply_control_message("/lumensynth/tempo_up", [])
    assert not host.apply_control_message("/lumensynth/tempo_up", []) and bpm() == pytest.approx(500)
