"""The show Transport (scoobiekw/MagicLumenSynth#327; ADR 0002): the show position beside host time
and the Master clock. Pure stepping first, then through the headless Host: its OSC addresses,
host time moving it, feedback, status and the patch. Time is the Host's own (set_time): nothing
sleeps."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")         # the lumensynth package imports the Host
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth.transport import ShowReading  # noqa: E402
from lumensynth.transport import Transport  # noqa: E402

T = "/lumensynth/transport/"


# ---------------------------------------------------------------- the Transport alone

def playing(**kw):
    t = Transport()
    for k, v in kw.items():
        setattr(t, k, v)
    t.playing = True
    return t


def test_it_starts_paused_at_0_s_and_a_paused_one_never_moves():
    t = Transport()
    assert (t.position, t.playing, t.rate, t.loop, t.length) == (0.0, False, 1.0, False, 0.0)
    t.step(5.0)
    assert t.position == 0.0


def test_open_ended_it_runs_on_at_its_rate():
    t = playing(rate=0.5)
    t.step(10.0)
    assert t.position == pytest.approx(5.0)


def test_open_ended_backwards_stops_at_0_s():
    t = playing(position=1.0, rate=-1.0)
    t.step(3.0)
    assert t.position == 0.0 and not t.playing


def test_with_a_length_it_stops_at_the_end():
    t = playing(length=10.0, position=9.0)
    t.step(2.5)
    assert t.position == 10.0 and not t.playing


def test_looping_it_wraps_to_0_s_and_plays_on():
    t = playing(length=10.0, position=9.0, loop=True)
    t.step(2.5)                     # 9 + 2.5 = 11.5: 1.5 s into the next pass
    assert t.position == pytest.approx(1.5) and t.playing


def test_looping_backwards_wraps_round_to_the_end():
    t = playing(length=10.0, position=1.0, loop=True, rate=-1.0)
    t.step(3.0)                     # 1 - 3 = -2: 8 s
    assert t.position == pytest.approx(8.0) and t.playing


def test_locate_clamps_to_0_s_and_the_length():
    t = Transport()
    t.locate(-4)
    assert t.position == 0.0
    t.locate(1e6)                   # open-ended: anywhere on
    assert t.position == 1e6
    t.length = 30.0
    t.locate(45.0)
    assert t.position == 30.0


def test_handle_takes_the_words_and_refuses_what_it_cant_take():
    t = Transport()
    assert t.handle("play", []) == (True, "") and t.playing
    assert t.handle("pause", [1]) == (True, "") and not t.playing       # a Trigger: any argument
    assert t.handle("locate", [12.5]) == (True, "") and t.position == 12.5
    assert t.handle("position", [3]) == (True, "") and t.position == 3.0
    assert t.handle("rate", [9.0]) == (True, "") and t.rate == 4.0     # clamped to RATE_RANGE
    assert t.handle("loop", [1]) == (True, "") and t.loop
    assert t.handle("length", [2.0]) == (True, "") and t.position == 2.0    # inside the new length
    assert t.handle("playing", [1]) == (True, "") and t.playing
    assert t.handle("stop", []) == (True, "") and (t.position, t.playing) == (0.0, False)
    assert t.handle("locate", []) == (False, "not a value it takes")
    assert t.handle("locate", ["soon"]) == (False, "not a value it takes")
    assert t.handle("rate", [float("nan")]) == (False, "not a value it takes")
    assert t.handle("loop", [2]) == (False, "not 0 or 1")
    assert t.handle("rewind", []) is None


def test_the_patch_keeps_rate_loop_and_length_and_nothing_while_they_are_the_defaults():
    t = Transport()
    assert t.settings() is None
    t.handle("length", [90]), t.handle("loop", [1])
    assert t.settings() == {"rate": 1.0, "loop": True, "length": 90.0}
    assert Transport.read(None) == {"rate": 1.0, "loop": False, "length": 0.0}
    assert Transport.read({"rate": -9, "length": -1}) == {"rate": -4.0, "loop": False, "length": 0.0}
    with pytest.raises(ValueError):
        Transport.read({"length": "a while"})
    with pytest.raises(ValueError):
        Transport.read({"rate": float("inf")})
    with pytest.raises(ValueError):
        Transport.read({"loop": "false"})
    assert Transport.read({"loop": 1})["loop"] is True


def test_its_reading_is_where_it_is_whether_it_plays_and_its_rate():
    t = playing(position=4.0, rate=0.5)
    assert t.reading() == ShowReading(4.0, True, 0.5)


# ---------------------------------------------------------------- through the Host


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((16, 8), ctx=ctx) as h:
        h.load_patch({"format": 5, "instances": [], "wires": []})
        yield h


def test_osc_plays_it_and_host_time_moves_it(host):
    host.set_time(1.0)
    assert host.apply_control_message(T + "play", [])
    host.set_time(3.5)
    assert host.status()["transport"]["position"] == pytest.approx(2.5)
    assert host.apply_control_message(T + "locate", [60.0])
    host.set_time(4.0)
    assert host.status()["transport"] == {"position": pytest.approx(60.5), "playing": True, "rate": 1.0,
                                          "loop": False, "length": 0.0}
    assert host.apply_control_message(T + "pause", [])
    host.set_time(9.0)
    assert host.status()["transport"]["position"] == pytest.approx(60.5)


def test_a_bad_value_is_refused_and_an_unknown_word_is_an_unknown_address(host):
    assert not host.apply_control_message(T + "rate", ["fast"])
    assert not host.apply_control_message(T + "rewind", [])


def test_it_is_apart_from_the_master_clock(host):
    """A paused show doesn't stop the beat, and a locate doesn't move it (ADR 0002)."""
    host.set_time(1.0)
    beat = host.clock.beat
    host.apply_control_message(T + "locate", [500])
    host.set_time(2.0)
    assert host.clock.beat == pytest.approx(beat + 2.0)          # 120 BPM: 2 beats a second
    assert host.status()["transport"]["position"] == 500.0


def test_feedback_sends_its_position_and_settings(host):
    host.apply_control_message(T + "length", [120])
    host.apply_control_message(T + "locate", [7.25])
    host.apply_control_message(T + "play", [])
    got = dict((a, v) for a, v in host.controls() if a.startswith(T))
    assert got == {T + "playing": [1], T + "position": [7.25], T + "rate": [1.0], T + "loop": [0],
                   T + "length": [120.0]}


def test_the_patch_saves_its_settings_and_a_load_keeps_where_it_is(host):
    assert "transport" not in host.patch()                       # defaults: nothing written
    host.apply_control_message(T + "length", [300])
    host.apply_control_message(T + "loop", [1])
    host.apply_control_message(T + "locate", [42])
    host.apply_control_message(T + "play", [])
    patch = host.patch()
    assert patch["transport"] == {"rate": 1.0, "loop": True, "length": 300.0}
    host.load_patch({"format": 5, "instances": [], "wires": [], "transport": {"length": 30}})
    s = host.status()["transport"]
    assert (s["length"], s["loop"], s["position"], s["playing"]) == (30.0, False, 30.0, True)
    host.load_patch(patch)
    assert host.status()["transport"]["length"] == 300.0


def test_a_patch_with_a_bad_transport_is_refused_before_anything_changes(host):
    host.apply_control_message(T + "length", [300])
    with pytest.raises(ValueError):
        host.load_patch({"format": 5, "instances": [], "wires": [], "transport": {"rate": "fast"}})
    assert host.status()["transport"]["length"] == 300.0


def test_an_instance_cant_take_the_transports_id(host):
    """/lumensynth/transport/... is the host's, so no instance may be called transport."""
    host.load_patch({"format": 5, "instances": [{"id": "media1", "module": "media"}], "wires": []})
    with pytest.raises(ValueError):
        host.rename_instance("media1", "transport")
    assert not host.apply_control_message("/lumensynth/instance/add", ["media", "transport"])


def test_modules_see_it_on_the_frame(host):
    host.apply_control_message(T + "locate", [12.0])
    host.apply_control_message(T + "play", [])
    host.run_frame()
    assert host.graph.show == ShowReading(12.0, True, 1.0)
