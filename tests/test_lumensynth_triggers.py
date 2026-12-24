"""Triggers through the headless Host (MagicLumenSynth, #65): one-shot actions a module's manifest
declares, fired over OSC (and the page, which posts the same control messages) and landing at
once, at the next beat or at the next bar of the master clock.

Time is the Host's own (set_time), so nothing here sleeps. The master clock runs on tap tempo's
default 120 BPM unless a test taps: beat b falls at b / 2 seconds.

Most tests read the pads test module, which writes out how many times each Trigger has fired, as
its shader sees it."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch({"format": 1, "instances": [{"id": "pads1", "module": "pads"}]})
        yield h


def fired(host, beat=None):
    """Run a frame (at `beat` of the default 120 BPM, if given): how many times pads1's go, now
    and bar have fired, as its shader saw them on that frame."""
    if beat is not None:
        host.set_time(beat / 2)
        assert host.status()["clock"]["beat"] == pytest.approx(beat)
    host.run_frame()
    go, now, bar, _ = host.read_output("pads1")[0, 0].tolist()
    return {"go": go, "now": now, "bar": bar}


def test_an_immediate_trigger_fired_over_osc_lands_on_the_next_frame(host):
    fired(host, 0.3)
    assert host.apply_control_message("/lumensynth/pads1/now", [])
    assert fired(host, 0.4)["now"] == 1
    assert fired(host, 0.5)["now"] == 1                     # once


def test_a_trigger_quantized_to_the_next_beat_lands_on_the_frame_where_that_beat_falls(host):
    fired(host, 1.25)
    assert host.apply_control_message("/lumensynth/pads1/go", [1])        # quantize: next_beat (default)
    assert fired(host, 1.5)["go"] == 0
    assert fired(host, 1.95)["go"] == 0
    assert fired(host, 2.05)["go"] == 1
    assert fired(host, 3.05)["go"] == 1


def test_a_trigger_quantized_to_the_next_bar_lands_on_the_frame_where_the_bar_starts(host):
    fired(host, 1.25)                                       # the first bar is beats 0-4 (4 to the bar)
    assert host.apply_control_message("/lumensynth/pads1/bar", [])
    assert fired(host, 2.05)["bar"] == 0                    # a beat isn't a bar
    assert fired(host, 3.9)["bar"] == 0
    assert fired(host, 4.1)["bar"] == 1
    assert fired(host, 8.1)["bar"] == 1


def test_the_bar_follows_the_master_clocks_beats_per_bar(host):
    assert host.apply_control_message("/lumensynth/beats_per_bar", [3])
    fired(host, 1.25)
    host.apply_control_message("/lumensynth/pads1/bar", [])
    assert fired(host, 2.9)["bar"] == 0
    assert fired(host, 3.05)["bar"] == 1


def test_an_instances_quantize_choice_picks_when_its_trigger_lands(host):
    assert host.apply_control_message("/lumensynth/pads1/quantize", ["next_bar"])
    fired(host, 1.25)
    host.apply_control_message("/lumensynth/pads1/go", [])
    assert fired(host, 2.05)["go"] == 0
    assert fired(host, 4.05)["go"] == 1
    assert host.apply_control_message("/lumensynth/pads1/quantize", ["immediate"])
    host.apply_control_message("/lumensynth/pads1/go", [])
    assert fired(host, 4.1)["go"] == 2


def test_an_immediate_trigger_doesnt_wait_behind_quantized_ones(host):
    fired(host, 1.25)
    host.apply_control_message("/lumensynth/pads1/bar", [])
    host.apply_control_message("/lumensynth/pads1/now", [])
    assert fired(host, 1.3) == {"go": 0, "now": 1, "bar": 0}


def test_several_triggers_queued_for_the_same_point_all_fire_in_the_order_they_arrived(host):
    landed = []
    host.trigger_listeners.append(lambda instance, trigger: landed.append((instance, trigger)))
    host.apply_control_message("/lumensynth/pads1/quantize", ["next_bar"])
    fired(host, 1.25)
    for t in ("bar", "go", "bar", "go"):                    # all four wait for beat 4
        host.apply_control_message(f"/lumensynth/pads1/{t}", [])
    host.fire("pads1", "now", "next_bar")                   # a quantize given when fired
    assert fired(host, 3.9) == {"go": 0, "now": 0, "bar": 0}
    assert landed == []
    assert fired(host, 4.0) == {"go": 2, "now": 1, "bar": 2}
    assert landed == [("pads1", "bar"), ("pads1", "go"), ("pads1", "bar"), ("pads1", "go"), ("pads1", "now")]


def test_a_trigger_fires_once_per_message_and_takes_no_value(host):
    host.apply_control_message("/lumensynth/pads1/now", [])
    host.apply_control_message("/lumensynth/pads1/now", [0])        # any argument, or none
    host.apply_control_message("/lumensynth/pads1/now", ["x"])
    assert fired(host, 0.1)["now"] == 3
    assert not host.apply_control_message("/lumensynth/pads1/now/norm", [1])
    assert "now" not in host.patch()["instances"][0]["params"]      # not a value a patch keeps


def test_waiting_triggers_are_dropped_when_another_patch_loads(host):
    fired(host, 1.25)
    host.apply_control_message("/lumensynth/pads1/bar", [])
    host.load_patch({"format": 1, "instances": [{"id": "pads1", "module": "pads"}]})
    assert fired(host, 4.1)["bar"] == 0


def test_the_host_lists_every_trigger_with_tap_tempo_as_its_own(host):
    assert host.triggers() == [
        {"address": "/lumensynth/tap", "instance": None, "trigger": "tap", "quantize": "immediate"},
        {"address": "/lumensynth/halve_tempo", "instance": None, "trigger": "tempo ÷2", "quantize": "immediate"},
        {"address": "/lumensynth/double_tempo", "instance": None, "trigger": "tempo ×2", "quantize": "immediate"},
        {"address": "/lumensynth/resync", "instance": None, "trigger": "resync", "quantize": "immediate"},   # #532
        {"address": "/lumensynth/tempo_up", "instance": None, "trigger": "tempo +1", "quantize": "immediate"},   # #903
        {"address": "/lumensynth/tempo_down", "instance": None, "trigger": "tempo −1", "quantize": "immediate"},
        {"address": "/lumensynth/undo", "instance": None, "trigger": "undo", "quantize": "immediate"},  # the node
        {"address": "/lumensynth/redo", "instance": None, "trigger": "redo", "quantize": "immediate"},  # graph's (#247)
        {"address": "/lumensynth/pads1/go", "instance": "pads1", "trigger": "go", "quantize": "next_beat"},
        {"address": "/lumensynth/pads1/now", "instance": "pads1", "trigger": "now", "quantize": "immediate"},
        {"address": "/lumensynth/pads1/bar", "instance": "pads1", "trigger": "bar", "quantize": "next_bar"}]


def test_tap_tempo_is_still_tapped_at_its_address(host):
    for t in (2.0, 3.0, 4.0, 5.0):                          # a second apart: 60 BPM
        host.set_time(t)
        assert host.apply_control_message("/lumensynth/tap", [])
    assert host.status()["clock"]["bpm"] == pytest.approx(60.0)


@pytest.mark.parametrize("instance, trigger, quantize", [
    ("pads9", "go", None),                  # no such instance
    ("pads1", "quantize", None),            # a parameter, not a Trigger
    ("pads1", "go", "next_song"),
])
def test_firing_what_isnt_a_trigger_is_refused(host, instance, trigger, quantize):
    with pytest.raises(ValueError):
        host.fire(instance, trigger, quantize)


def test_a_manifests_trigger_quantize_must_be_a_mode_or_a_choice_of_modes(tmp_path):
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "x.frag").write_text("void main() {}")
    (folder / "manifest.json").write_text(json.dumps({
        "id": "bad", "version": "1.0.0", "outputs": [{"id": "out", "kind": "picture"}],
        "parameters": [{"id": "mode", "type": "choice", "choices": ["soft", "hard"], "default": "soft"},
                       {"id": "go", "type": "trigger", "quantize": "mode"}],
        "passes": [{"fragment": "x.frag"}]}))
    with pytest.raises(ManifestError):
        load_manifest(folder)
