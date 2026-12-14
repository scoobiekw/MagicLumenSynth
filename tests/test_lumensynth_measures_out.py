"""Measurements out over OSC (docs/modulation-sources.md, "Measurements out over OSC"; #117): a
Measurement switched on goes out on the feedback port as /lumensynth/measure/<name> <value>, at
most about 30 times a second, so Resolume, TouchOSC and the rest can follow it too."""
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from lumensynth.host import measure_address  # noqa: E402
from lumensynth.measurements import BIPOLAR  # noqa: E402
from lumensynth.measurements import UNIPOLAR  # noqa: E402
from test_lumensynth_osc import Listener  # noqa: E402
from test_lumensynth_osc import values  # noqa: E402

X, AREA = "Tracker 1/x", "Tracker 1/area"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]})
        h.measurements.offer(X, "x", BIPOLAR)               # as a Tracker's service would
        h.measurements.offer(AREA, "area", UNIPOLAR)
        yield h


@pytest.fixture
def ctl():
    c = Listener()
    yield c
    c.close()


@pytest.fixture
def fb(host, ctl):
    fb = OscFeedback(host, port=ctl.port)
    fb.configure(host="127.0.0.1")
    yield fb
    fb.close()


def frame(host, t, **published):
    host.measurements.publish({f"Tracker 1/{k}": v for k, v in published.items()})
    host.set_time(t)


def test_the_address_is_the_name_with_what_osc_cant_carry_made_underscores():
    assert measure_address("Tracker 1/x") == "/lumensynth/measure/Tracker_1/x"
    assert measure_address("Dish #2 {left}/area") == "/lumensynth/measure/Dish__2__left_/area"


def test_nothing_goes_out_until_a_measurement_is_switched_on(host, fb, ctl):
    frame(host, 0.1, x=0.5)
    fb.sync()
    assert not any(a.startswith("/lumensynth/measure/") for a, _ in ctl.received())


def test_a_switched_on_measurement_goes_out_with_its_value(host, fb, ctl):
    assert host.apply_control_message("/lumensynth/measure/send", [X, 1])
    frame(host, 0.1, x=-0.25, area=0.5)
    fb.tick()
    got = values(ctl.received())
    assert got["/lumensynth/measure/Tracker_1/x"] == [pytest.approx(-0.25)]
    assert "/lumensynth/measure/Tracker_1/area" not in got          # not switched on


def test_switched_off_it_stops(host, fb, ctl):
    host.apply_control_message("/lumensynth/measure/send", [X, 1])
    host.apply_control_message("/lumensynth/measure/send", [X, 0])
    frame(host, 0.1, x=0.75)
    fb.tick()
    assert "/lumensynth/measure/Tracker_1/x" not in values(ctl.received())


def test_a_bad_switch_message_is_ignored(host):
    assert not host.apply_control_message("/lumensynth/measure/send", [X])
    assert not host.apply_control_message("/lumensynth/measure/send", [X, 2])
    assert not host.apply_control_message("/lumensynth/measure/send", [3, 1])
    assert host.patch().get("measures_out", []) == []


def test_measures_lists_which_are_switched_on(host):
    host.apply_control_message("/lumensynth/measure/send", [AREA, 1])
    frame(host, 0.1)                                    # measures() is as of the last frame
    sent = {m["name"]: m["send"] for m in host.measures()}
    assert sent == {X: False, AREA: True}


def test_measurements_go_out_at_most_about_30_times_a_second(host, fb, ctl):
    host.apply_control_message("/lumensynth/measure/send", [X, 1])
    start, n = time.monotonic(), 0
    while n < 60 or time.monotonic() - start < 0.5:     # at least 60 frames over at least 0.5 s
        n += 1
        frame(host, n / 120, x=(n % 100) / 100)         # a new value every frame
        fb.tick()
        time.sleep(1 / 120)
    seconds = time.monotonic() - start
    xs = [v[0] for a, v in ctl.received() if a == "/lumensynth/measure/Tracker_1/x"]
    assert 5 <= len(xs) <= seconds * 30 + 2
    assert len(set(xs)) >= 5                            # it moves


def test_the_switch_is_kept_in_the_patch(host, ctx):
    host.apply_control_message("/lumensynth/measure/send", [X, 1])
    patch = host.patch()
    assert patch["measures_out"] == [X]
    with Host((8, 6), ctx=ctx) as other:
        other.load_patch(patch)
        assert other.patch()["measures_out"] == [X]
        other.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]})
        assert "measures_out" not in other.patch()      # a patch that switches none on


def test_a_measurement_nobody_offers_stays_switched_on_but_sends_nothing(host, fb, ctl):
    host.apply_control_message("/lumensynth/measure/send", ["Tracker 9/x", 1])
    frame(host, 0.1)
    fb.tick()
    assert "/lumensynth/measure/Tracker_9/x" not in values(ctl.received())
    assert host.patch()["measures_out"] == ["Tracker 9/x"]       # until it's offered again


def test_renaming_the_input_moves_its_switch(host, ctx):
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern",
                                                   "name": "Tracker 1"}]})
        h.apply_control_message("/lumensynth/measure/send", [X, 1])
        h.apply_control_message("/lumensynth/pattern1/name", ["Dish"])
        assert h.patch()["measures_out"] == ["Dish/x"]
