"""A change names the parameters it touched (Host.control_listeners), a Trigger, a route and a value that waits for
its beat included: everything such a change can alter in what the controllers are sent is listed for those names
alone. Until it was so, each Take, each pick of a source and each quantized value had feedback, the web controller
and OSCQuery list every value of the patch."""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402
from test_lumensynth_clock import FakeSender  # noqa: E402

NAME = "Performance instrument: two sides, a crossfader and mirrors"
FADE = "/lumensynth/crossfader/crossfade"


def no_senders(system, name):
    raise Unavailable("the tests send nothing")


def no_devices(system, name, options, receives):
    raise LookupError(f"no {system} source in the tests")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((32, 18), ctx=ctx, senders=no_senders, receivers=no_devices) as h:
        h.load_patch(bundled.read(NAME))
        h.graph.instances["side_a_src1"].values.set("quantize", ["next_bar"])
        h.run_frame()
        yield h


@pytest.fixture
def told(host):
    """What the control listeners were told, in order: sets of parameters, or None."""
    heard = []
    host.control_listeners.append(heard.append)
    return heard


def frames(host, beats):
    """Run frames for `beats` beats of the clock, four a beat."""
    for _ in range(round(beats * 4)):
        host.set_time(host.time + 60.0 / host.clock.bpm / 4)
        host.run_frame()


CHANGES = {
    "a value": [(FADE, [0.3])],
    "a route": [("/lumensynth/sources/output1", [2])],
    "a route that clears one": [("/lumensynth/sources/output1", [0])],
    "two routes and a fader in one batch": [("/lumensynth/sources/output1", [3]), (FADE, [0.6]),
                                            ("/lumensynth/sources/output2", [1])],
    "a cut that waits for its bar": [("/lumensynth/side_a_src1/program", [2])],
    "a fade by Trigger": [("/lumensynth/crossfader/auto", [1])],
    "a Range": [(FADE + "/range", [0.2, 0.8])],
    "a glide": [(FADE + "/glide", [0.5])],
}


@pytest.mark.parametrize("messages", CHANGES.values(), ids=CHANGES)
def test_everything_a_named_change_alters_is_listed_for_its_names(host, told, messages):
    before = dict(host.controls())
    assert all(host.apply_control_messages(messages))
    frames(host, 14)                                        # past the next bar, and the fade's 8 beats after it
    assert told and None not in told
    after = dict(host.controls())
    altered = {a for a in before.keys() | after.keys() if before.get(a) != after.get(a)}
    listed = dict(host.controls_of(set().union(*told)) + host.moving_controls())
    assert altered <= listed.keys()
    assert {a: after[a] for a in altered} == {a: listed[a] for a in altered}


def test_each_kind_of_change_names_its_own_parameter(host, told):
    assert host.apply_control_message(FADE, [0.3])
    assert host.apply_control_message("/lumensynth/sources/output1", [2])
    assert host.apply_control_messages([(FADE, [0.2]), ("/lumensynth/sources/output2", [3])]) == [True, True]
    assert told == [{("crossfader", "crossfade")}, {("sources", "output1")},
                    {("crossfader", "crossfade"), ("sources", "output2")}]


def test_a_queued_cut_is_told_as_it_is_asked_for_and_again_as_it_lands(host, told):
    assert host.apply_control_message("/lumensynth/side_a_src1/program", [2])
    assert told == [{("side_a_src1", "program")}]
    assert host.graph.instances["side_a_src1"].values.targets["program"] == 1
    frames(host, 5)
    assert host.graph.instances["side_a_src1"].values.targets["program"] == 2
    assert told == [{("side_a_src1", "program")}] * 2


@pytest.mark.parametrize("address, args", [
    ("/lumensynth/sources/use_take", [1]),                  # its Take comes onto the layouts
    (FADE + "/mod/shape", ["sine"]),                        # a modulator it didn't have
    ("/lumensynth/blackout", [1]),
    ("/lumensynth/quantize", ["next_bar"]),
])
def test_what_may_change_more_than_values_is_still_told_as_anything(host, told, address, args):
    structure = host.structure
    assert host.apply_control_messages([(FADE, [0.2]), (address, args)]) == [True, True]
    assert told == [None] and host.structure == structure + 1


def test_a_faders_stream_changes_the_revision_and_not_the_structure(host):
    revision, structure = host.revision, host.structure
    for n in range(5):
        assert host.apply_control_message(FADE, [n / 10])
    assert host.revision == revision + 5 and host.structure == structure


def test_a_clocks_beats_are_told_to_no_one_and_a_tap_is(host, told):
    """Pulse sends one each beat: the page's graph was built and the last patch written again for it."""
    host.add_clock_source(FakeSender("pulse"))
    revision = host.revision
    assert host.apply_control_message("/pulse/bpm", [128.0])
    assert host.apply_control_messages([("/pulse/beat", [0])]) == [True]
    assert told == [] and host.revision == revision
    assert host.apply_control_messages([("/pulse/beat", [1]), (FADE, [0.4])]) == [True, True]
    assert told == [{("crossfader", "crossfade")}]
    assert host.apply_control_message("/lumensynth/tap", [1])
    assert told[1:] == [None]
