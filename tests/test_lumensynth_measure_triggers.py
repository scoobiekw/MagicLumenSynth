"""Triggers from Measurements (docs/modulation-sources.md, "Triggers from Measurements"; #120): a
Measurement crossing a level fires a Trigger on the way up past `level`, and re-arms only once it
falls back below `level - gap`, so it doesn't chatter."""
import os
import time
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402

from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.measure_triggers import Crossing  # noqa: E402
from lumensynth.measurements import UNIPOLAR  # noqa: E402
from test_lumensynth_sources import Receivers  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


def fires(crossing, values):
    return [i for i, v in enumerate(values) if crossing.step(v)]


def test_a_ramp_up_and_down_fires_once_per_crossing_with_no_chatter():
    up = [0.0, 0.2, 0.39, 0.41, 0.38, 0.42, 0.39, 0.6]        # jitter around 0.4 on the way up
    down = [0.5, 0.37, 0.41, 0.38, 0.2]                         # not below level - gap until 0.2
    again = [0.3, 0.45]
    got = fires(Crossing(level=0.4, gap=0.05), up + down + again)
    assert got == [3, len(up + down) + 1]                       # 0.41 on the way up; 0.45 after re-arming


def test_it_re_arms_only_below_level_minus_gap():
    c = Crossing(level=0.4, gap=0.1)
    assert fires(c, [0.0, 0.5, 0.31, 0.5, 0.29, 0.5]) == [1, 5]  # 0.31 isn't below 0.3: no re-arm


def test_a_measurement_already_above_its_level_waits_for_a_fresh_crossing():
    c = Crossing(level=0.4, gap=0.05)
    assert fires(c, [0.8, 0.9, 0.5, 0.3, 0.6]) == [4]           # loading a patch never fires


# --- Through the headless Host: kept in the patch, fired frame by frame

AREA = "Tracker 1/area"
NOW = "/lumensynth/pads1/now"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, **patch):
    h = Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    h.load_patch({"format": 1, "instances": [{"id": "pads1", "module": "pads"}], **patch})
    h.measurements.offer(AREA, "area", UNIPOLAR)            # as a Tracker's service would
    return h


def run(host, values):
    """One frame per value; the frames whose Measurement fired pads1's `now`."""
    landed = []
    host.trigger_listeners.append(lambda instance, trigger: landed.append(host.time))
    for n, v in enumerate(values, 1):
        host.measurements.publish({AREA: v})
        host.set_time(n / 60)
        host.run_frame()
    return [round(t * 60) for t in landed]


MAPPING = {"measure": AREA, "target": NOW, "args": [], "level": 0.4, "gap": 0.05}


def test_a_patchs_mapping_fires_its_trigger_once_per_crossing(ctx):
    with make_host(ctx, measure_triggers=[MAPPING]) as h:
        assert run(h, [0.0, 0.41, 0.39, 0.42, 0.2, 0.5]) == [2, 6]


def test_mappings_are_made_changed_and_removed_by_control_messages_and_kept_in_the_patch(ctx):
    with make_host(ctx) as h:
        assert h.apply_control_message("/lumensynth/measure/trigger/add", [AREA, NOW])
        assert h.patch()["measure_triggers"] == [{"measure": AREA, "target": NOW, "args": [], "level": 0.5, "gap": 0.05}]
        assert h.apply_control_message("/lumensynth/measure/trigger/set", [0, 0.4, 0.1])
        assert h.patch()["measure_triggers"][0]["level"] == 0.4 and h.patch()["measure_triggers"][0]["gap"] == 0.1
        assert run(h, [0.0, 0.45]) == [2]
        assert h.apply_control_message("/lumensynth/measure/trigger/remove", [0])
        assert "measure_triggers" not in h.patch()


def test_a_bad_mapping_message_changes_nothing(ctx):
    with make_host(ctx) as h:
        assert not h.apply_control_message("/lumensynth/measure/trigger/add", [AREA, "/lumensynth/pads1/nothing"])
        assert not h.apply_control_message("/lumensynth/measure/trigger/add", [AREA])
        assert not h.apply_control_message("/lumensynth/measure/trigger/set", [3, 0.4, 0.1])
        assert not h.apply_control_message("/lumensynth/measure/trigger/remove", [0])
        assert "measure_triggers" not in h.patch()


def test_measures_lists_each_measurements_mappings(ctx):
    with make_host(ctx, measure_triggers=[MAPPING, {**MAPPING, "level": 0.8}]) as h:
        h.set_time(0.1)
        area = next(m for m in h.measures() if m["name"] == AREA)
        assert [(t["index"], t["level"], t["target"]) for t in area["triggers"]] == [(0, 0.4, NOW), (1, 0.8, NOW)]


def test_renaming_the_input_moves_its_mappings(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch({"format": 1, "instances": [{"id": "pads1", "module": "pads", "name": "Tracker 1"}],
                      "measure_triggers": [MAPPING]})
        h.apply_control_message("/lumensynth/pads1/name", ["Dish"])
        assert h.patch()["measure_triggers"][0]["measure"] == "Dish/area"


# --- A Tracker on a source that is starting up (#186)

def test_a_tracker_on_a_source_starting_up_in_a_bright_scene_fires_nothing_until_a_real_crossing(ctx):
    """Opening a patch while its camera starts: the source shows 1x1 black until its first frame,
    which must not arm the mapping, so the bright room appearing fires nothing. A real crossing
    afterwards (dark, then bright again) still fires."""
    w, h = 32, 18
    white, black = np.full((h, w, 4), 255, np.uint8), np.zeros((h, w, 4), np.uint8)
    black[..., 3] = 255
    receivers = Receivers()                                 # the source sends nothing yet
    mapping = {"measure": "Scene/area", "target": NOW, "args": [], "level": 0.15, "gap": 0.05}
    patch = {"format": 4, "instances": [
        {"id": "pads1", "module": "pads"},
        {"id": "in1", "module": "ndi_in", "params": {"fit": "stretch"}},
        {"id": "tracker1", "module": "tracker", "name": "Scene", "params": {"dish_radius": 2}}],
        "wires": [{"from": ["in1", "picture"], "to": ["tracker1", "picture"]}],
        "measure_triggers": [mapping]}
    with Host((w, h), ctx=ctx, receivers=receivers, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        fired, frame = [], [0]
        host.trigger_listeners.append(lambda instance, trigger: fired.append(frame[0]))

        def frames(n=1, until=None):
            """Run n frames, or (until given) frames until until(area) holds, then 4 more."""
            deadline = time.monotonic() + 5
            while True:
                frame[0] += 1
                host.set_time(frame[0] / 60)
                host.run_frame()
                time.sleep(0.01)                            # the Tracker measures on its own thread
                n -= 1
                if until is None and n <= 0:
                    return
                if until is not None and until(host.measured.value("Scene/area")):
                    until, n = None, 4
                assert time.monotonic() < deadline, "the Tracker never measured what was wanted"

        frames(8)                                           # no frame from the source yet
        receivers.opened[-1].pictures.append(white)         # the bright room appears
        frames(until=lambda area: area > 0.9)
        assert fired == []
        receivers.opened[-1].pictures.append(black)         # a real crossing: dark, then bright
        frames(until=lambda area: area < 0.05)
        receivers.opened[-1].pictures.append(white)
        frames(until=lambda area: area > 0.9)
        assert len(fired) == 1
