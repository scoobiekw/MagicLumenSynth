"""Triggers from Measurements (docs/modulation-sources.md, "Triggers from Measurements"; #120): a
Measurement crossing a level fires a Trigger on the way up past `level`, and re-arms only once it
falls back below `level - gap`, so it doesn't chatter. It arms only once the Measurement has
settled after a start (#190)."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.measure_triggers import SETTLE_LIMIT  # noqa: E402
from lumensynth.measure_triggers import STEADY  # noqa: E402
from lumensynth.measure_triggers import Crossing  # noqa: E402
from lumensynth.measurements import UNIPOLAR  # noqa: E402
from test_lumensynth_sources import Receivers  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


def settle(crossing, value):
    """Hold `value` for STEADY seconds, so the mapping has settled; the time it has reached."""
    for n in range(int(STEADY * 60) + 2):
        assert not crossing.step(value, n / 60)
    assert crossing.settled
    return n / 60


def fires(crossing, values, start=None, restarts=0):
    """Step a crossing one value a frame, from `start` (or settled on values[0] first); the
    indices that fired."""
    t = settle(crossing, values[0]) if start is None else start
    return [i for i, v in enumerate(values) if crossing.step(v, t + (i + 1) / 60, restarts)]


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


def test_it_arms_only_once_the_measurement_has_held_steady_for_a_while():
    """Dark start-up frames that turn bright within STEADY never arm it (#190)."""
    c = Crossing(level=0.4, gap=0.05)
    frames = int(STEADY * 60) - 5
    dark_then_bright = [0.0] * frames + [0.1, 0.3, 0.6, 0.8, 0.9]   # a camera's exposure settling
    assert [n for n, v in enumerate(dark_then_bright) if c.step(v, n / 60)] == []
    assert not c.armed
    assert fires(c, [0.0, 0.9]) == [1]                           # settled: a real crossing fires


def test_a_measurement_that_never_holds_still_settles_after_the_limit():
    """An audio level jitters more than its gap every frame: it is taken as settled anyway."""
    c = Crossing(level=0.5, gap=0.05)
    t, fired = 0.0, []
    for n in range(int(SETTLE_LIMIT * 60) + 120):
        t = n / 60
        if c.step((0.0, 0.2)[n % 2], t):                         # never above the level
            fired.append(n)
    assert c.settled and c.armed and fired == []
    assert c.step(0.9, t + 1 / 60)


def test_a_restart_disarms_it_until_the_measurement_settles_again():
    """A source in its picture opened: the black before it armed the mapping, and the bright
    room that appears fires nothing (#186), until a real crossing after settling."""
    c = Crossing(level=0.4, gap=0.05)
    t = settle(c, 0.0)                                          # the black before its first frame
    assert c.armed
    t += 1 / 60
    assert not c.step(0.9, t, restarts=1)                        # it opened on a bright room
    assert not c.armed and not c.settled
    for n in range(1, int(STEADY * 60) + 2):                     # the room, held
        assert not c.step(0.9, t + n / 60, restarts=1)
    assert c.settled and not c.armed
    assert fires(c, [0.0, 0.9], t + 2, 1) == [1]             # someone leaves, then walks in


def test_the_clock_going_back_starts_it_again():
    c = Crossing(level=0.4, gap=0.05)
    settle(c, 0.0)
    assert not c.step(0.0, 0.0) and not c.settled                # a new run of the timeline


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


SETTLING = int(STEADY * 60) + 2     # frames a Measurement held still takes to settle


def run(host, values):
    """One frame per value, after SETTLING frames of values[0] (so the mappings have settled:
    measure_triggers.STEADY); the frames, counted from the first value as 1, whose Measurement
    fired pads1's `now`."""
    landed = []
    host.trigger_listeners.append(lambda instance, trigger: landed.append(host.time))
    for n, v in enumerate([values[0]] * SETTLING + values, 1 - SETTLING):
        host.measurements.publish({AREA: v})
        host.set_time(n / 60 + 2)
        host.run_frame()
    return [round((t - 2) * 60) for t in landed]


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


# --- A Tracker on a source that is starting up (#186, #190)

W, H = 32, 18
WHITE, BLACK = np.full((H, W, 4), 255, np.uint8), np.zeros((H, W, 4), np.uint8)
BLACK[..., 3] = 255
SCENE = {"measure": "Scene/area", "target": NOW, "args": [], "level": 0.15, "gap": 0.05}


class Scene:
    """A headless Host running `patch` (its Tracker named Scene) on stand-in sources that send
    nothing until a test gives them pictures, a frame at a time, as a camera would."""

    def __init__(self, ctx, patch):
        self.receivers = Receivers()
        self.host = Host((W, H), ctx=ctx, receivers=self.receivers, module_dirs=[MODULES_DIR, TEST_MODULES])
        self.host.load_patch(patch)
        self.fired, self.frame = [], 0
        self.host.trigger_listeners.append(lambda instance, trigger: self.fired.append(self.frame))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.host.__exit__(*exc)

    def send(self, *pictures):
        """The source's next pictures, one a frame (the last is held)."""
        self.receivers.opened[-1].pictures.extend(pictures)

    def frames(self, n=1, until=None, measure="Scene/area"):
        """Run n frames, or (until given) frames until until(measure's value) holds, then 4 more."""
        deadline = time.monotonic() + 5
        while True:
            self.frame += 1
            self.host.set_time(self.frame / 60)
            self.host.run_frame()
            time.sleep(0.01)                            # the Tracker measures on its own thread
            n -= 1
            if until is None and n <= 0:
                return
            if until is not None and self.host.measured.measured(measure) and until(self.host.measured.value(measure)):
                until, n = None, 4
            assert time.monotonic() < deadline, "the Tracker never measured what was wanted"


def camera_patch():
    return {"format": 4, "instances": [
        {"id": "pads1", "module": "pads"},
        {"id": "in1", "module": "ndi_in", "params": {"fit": "stretch"}},
        {"id": "tracker1", "module": "tracker", "name": "Scene", "params": {"dish_radius": 2}}],
        "wires": [{"from": ["in1", "picture"], "to": ["tracker1", "picture"]}],
        "measure_triggers": [SCENE]}


def test_a_tracker_on_a_source_starting_up_in_a_bright_scene_fires_nothing_until_a_real_crossing(ctx):
    """Opening a patch while its camera starts: the source shows 1x1 black until its first frame.
    The Tracker measures that black, and a camera slower to start than STEADY lets the mapping
    settle and arm on it; the first frame restarts the Measurement, so the bright room appearing
    fires nothing. A real crossing afterwards (dark, then bright again) still fires."""
    with Scene(ctx, camera_patch()) as scene:
        scene.frames(SETTLING + 10)                         # no frame from the source yet
        assert scene.host.measured.measured("Scene/area")   # it measures the black (#190)
        scene.send(WHITE)                                   # the bright room appears
        scene.frames(until=lambda area: area > 0.9)
        scene.frames(SETTLING)                              # the room, held: settled
        assert scene.fired == []
        scene.send(BLACK)                                   # a real crossing: dark, then bright
        scene.frames(until=lambda area: area < 0.05)
        scene.send(WHITE)
        scene.frames(until=lambda area: area > 0.9)
        assert len(scene.fired) == 1


def test_a_cameras_dark_frames_while_its_exposure_settles_fire_nothing(ctx):
    """A real webcam's first frames are live but dark until its exposure settles (#190)."""
    with Scene(ctx, camera_patch()) as scene:
        scene.frames(SETTLING + 10)                         # starting up: no frame yet
        scene.send(*[BLACK] * 30, WHITE)                    # half a second of dark, then the room
        scene.frames(until=lambda area: area > 0.9)
        scene.frames(SETTLING)
        assert scene.fired == []


def test_a_silent_source_in_a_trackers_picture_doesnt_stop_it_measuring_the_rest(ctx):
    """A Mixer of a Pattern and an NDI In with no sender, into a Tracker: it measures the
    Pattern (#190; #187 had kept it measuring nothing while the NDI In waited)."""
    patch = {"format": 4, "instances": [
        {"id": "pads1", "module": "pads"},
        {"id": "pattern1", "module": "pattern"},
        {"id": "in1", "module": "ndi_in"},
        {"id": "mixer1", "module": "mixer", "params": {"crossfade": 0.0}},
        {"id": "tracker1", "module": "tracker", "name": "Scene"}],
        "wires": [{"from": ["pattern1", "picture"], "to": ["mixer1", "a"]},
                  {"from": ["in1", "picture"], "to": ["mixer1", "b"]},
                  {"from": ["mixer1", "picture"], "to": ["tracker1", "picture"]}]}
    with Scene(ctx, patch) as scene:
        scene.frames(until=lambda luminance: luminance > 0.05, measure="Scene/luminance")
