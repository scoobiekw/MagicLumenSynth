"""A fader moved by hand on a big patch (scoobiekw/MagicLumenSynth#669): TouchOSC's crossfader sends a
stream of value messages, and OSC feedback used to list every value of the patch for each one
(Host.controls: 4,161 entries, 14 ms under the host's lock, on the performance instrument), which
took the frame rate from 60 to 45 at 60 messages a second, and lower on a loaded computer. A value
message now has feedback list its own parameter's entries alone (Host.controls_of), and nothing
at all with no controller to send to."""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402
from test_lumensynth_osc_load import Frames  # noqa: E402
from test_lumensynth_osc_load import free_port  # noqa: E402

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
    with Host((96, 54), ctx=ctx, senders=no_senders, receivers=no_devices) as h:
        h.load_patch(bundled.read(NAME))
        h.run_frame()
        yield h


@pytest.fixture
def feedback(host):
    """Feedback with a controller to send to (a fixed host), its sends noted, not sent."""
    fb = OscFeedback(host, port=free_port())
    fb.configure(host="127.0.0.1")
    sent = []
    fb.throttle.queue = lambda ip, msgs: sent.extend(msgs)
    yield fb, sent
    fb.close()


def counting(host, monkeypatch):
    """Count the host's every-value listings."""
    calls, every = [], host.controls
    monkeypatch.setattr(host, "controls", lambda: calls.append(1) or every())
    return calls


def test_a_fader_message_sends_its_own_values_without_listing_every_value(host, feedback, monkeypatch):
    fb, sent = feedback
    calls = counting(host, monkeypatch)
    assert host.apply_control_message(FADE, [0.3])                  # the page's path
    assert host.apply_control_messages([(FADE, [0.4]), (FADE + "/norm", [0.5])]) == [True, True]   # OSC's
    assert calls == []
    got = dict(sent)
    assert got[FADE] == [pytest.approx(0.5)] and got[FADE + "/norm"] == [pytest.approx(0.5)]
    shown = {FADE, FADE + "/norm", "/lumensynth/composition/crossfade", "/lumensynth/composition/crossfade/norm"}
    assert {a for a, _ in sent} == shown                            # and the Composition's Control showing it
    assert len(sent) == 4 * 2                                       # nothing else, once a batch


def test_a_group_controls_message_also_sends_at_the_controls_own_address(host, feedback, monkeypatch):
    fb, sent = feedback
    calls = counting(host, monkeypatch)
    assert host.apply_control_message("/lumensynth/side_a/s1_zoom", [1.5])
    assert calls == []
    got = dict(sent)
    assert got["/lumensynth/side_a_s1_geo/scale"] == [pytest.approx(1.5)]
    assert got["/lumensynth/side_a/s1_zoom"] == [pytest.approx(1.5)]       # TouchOSC's side page plays this


def test_routing_a_trigger_or_a_message_that_waits_still_lists_every_value(host, feedback, monkeypatch):
    """A Matrix crosspoint changes labels and loops, a quantized value lands later, a Trigger
    starts something (a Take's cut, an Auto): every value."""
    fb, sent = feedback
    calls = counting(host, monkeypatch)
    assert host.apply_control_message("/lumensynth/sources/output1", [2])
    assert host.apply_control_message("/lumensynth/side_a_src1/program", [2])      # a cut on the next bar
    assert host.apply_control_messages([(FADE, [0.2]), ("/lumensynth/sources/output2", [3])]) == [True, True]
    assert host.apply_control_message("/lumensynth/crossfader/auto", [1])       # a Trigger: an Auto, a Take
    assert len(calls) == 4


def test_with_no_controller_nothing_is_listed(host, monkeypatch):
    fb = OscFeedback(host, port=free_port())                        # no fixed host, no sender yet
    listed = counting(host, monkeypatch)
    own = []
    every_own = host.controls_of
    monkeypatch.setattr(host, "controls_of", lambda params: own.append(1) or every_own(params))
    try:
        assert host.apply_control_message(FADE, [0.3])
        assert host.apply_control_message("/lumensynth/sources/output1", [2])
    finally:
        fb.close()
    assert listed == [] and own == []


@pytest.mark.timing
def test_a_crossfade_by_hand_holds_the_frame_rate(host, feedback):
    """TouchOSC's crossfader at 60 messages a second, with a controller connected, on the
    performance instrument running at 60 fps: no more frames late than without it, and each
    message holds the host for well under a frame (it held it 14 ms, listing every value)."""
    frames = Frames(host)
    took = []
    try:
        time.sleep(1.0)                               # settle, then a quiet spell to compare with
        t0 = time.perf_counter()
        time.sleep(2.0)
        t1 = time.perf_counter()
        start = time.perf_counter()
        n = 0
        while (now := time.perf_counter()) - start < 3.0:
            x = 0.05 + 0.9 * ((now - start) % 1.5) / 1.5
            a = time.perf_counter()
            host.apply_control_messages([(FADE, [x])])
            took.append(time.perf_counter() - a)
            n += 1
            time.sleep(max(0.0, start + n / 60 - time.perf_counter()))
        t2 = time.perf_counter()
    finally:
        frames.close()
    quiet, busy = frames.late(t0, t1) * 3 / 2, frames.late(t1, t2)     # per 3 s
    assert busy <= quiet + 3, f"{busy} frames late while the fader moved, {quiet} without"
    mean = 1000 * sum(took) / len(took)
    assert mean < 2.0, f"a fader message took {mean:.1f} ms"
