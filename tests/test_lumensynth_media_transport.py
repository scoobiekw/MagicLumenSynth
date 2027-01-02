"""Media's transport buttons and what a clip does off air (scoobiekw/MagicLumenSynth#904), through the
headless Host, stepping its time; then the page's transport bar in a headless Edge or Chrome.

The clip is test_lumensynth_media.py's: 2 s at 10 frames a second, frame n red 10 n. It reaches a
Video Out through a Mixer's A side, so the Mixer's crossfade takes it on air (0), through a fade, and
off (1); or through a Bus router, whose Preview keeps it lined up."""
import gc
import json
import os
import socket
import sys
import time
import weakref

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import page_probe  # noqa: E402
from gl_context import check_context  # noqa: E402
from gl_context import standalone_context  # noqa: E402
from test_lumensynth_media import FakeStream  # noqa: E402
from test_lumensynth_media import make_clip  # noqa: E402
from test_lumensynth_media import make_wav  # noqa: E402
from test_lumensynth_media import measures  # noqa: E402
from test_lumensynth_media import opened  # noqa: E402
from test_lumensynth_media import run  # noqa: E402
from test_lumensynth_media import service  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.media_host import MediaService  # noqa: E402

FRAME = 1 / 50                      # the host's frames: five to one of the clip's


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, monkeypatch):
    monkeypatch.setattr(MediaService, "audio_factory", FakeStream)
    with Host((16, 8), ctx=ctx) as h:
        yield h


@pytest.fixture
def clip(tmp_path):
    return make_clip(str(tmp_path / "clip.avi"))


def through_a_mixer(host, on_air=True, **params):
    host.load_patch({"format": 3, "instances": [
        {"id": "m1", "name": "Media 1", "module": "media", "params": params},
        {"id": "s1", "module": "solid"},
        {"id": "mix", "module": "mixer", "params": {"crossfade": 0.0 if on_air else 1.0}},
        {"id": "out1", "module": "video_out"}],
        "wires": [{"from": ["m1", "picture"], "to": ["mix", "a"]}, {"from": ["s1", "picture"], "to": ["mix", "b"]},
                  {"from": ["mix", "picture"], "to": ["out1", "picture"]}]})
    start(host)


def start(host):
    run(host, 0.0)
    opened(host)
    run(host, 0.0)


def play(host, seconds):
    """Step the host on, a frame at a time."""
    end = host.time + seconds
    for n in range(1, round(seconds / FRAME) + 1):
        run(host, end - seconds + n * FRAME)


def fade(host, position):
    """The Mixer's crossfade: 0 the clip on air, 1 off air, between a fade. Lands in the next frame."""
    host.apply_control_message("/lumensynth/mix/crossfade/now", [position])


def tell(host, control, *args):
    host.apply_control_message(f"/lumensynth/m1/{control}", list(args))


def value(host, pid):
    return host.graph.values(host.graph.instances["m1"])[pid]


def at(seconds):
    return pytest.approx(seconds, abs=1e-6)


def position(host):
    return measures(host)["position"]


# ---------------------------------------------------------------- the buttons

def test_play_backwards_and_forwards_turn_the_speed_and_keep_its_size(host, clip):
    through_a_mixer(host, file=clip, speed=0.5, playing=False)
    play(host, 0.1)
    assert service(host).report()["state"] == "stop"
    tell(host, "scrub", 0.5)
    play(host, 0.1)
    assert position(host) == at(1.0) and service(host).report()["state"] == "pause"
    tell(host, "play_backwards")
    play(host, 0.4)
    assert value(host, "speed") == -0.5 and value(host, "playing") is True
    assert position(host) == at(0.8) and service(host).report()["state"] == "backwards"
    tell(host, "play_forwards")
    play(host, 0.2)
    assert value(host, "speed") == 0.5
    assert position(host) == at(0.9) and service(host).report()["state"] == "forwards"
    tell(host, "pause")
    play(host, 0.2)
    assert position(host) == at(0.9) and service(host).report()["state"] == "pause"
    tell(host, "stop")
    play(host, 0.2)
    assert position(host) == 0.0 and service(host).report()["state"] == "stop"
    tell(host, "restart")
    play(host, 0.2)
    assert position(host) == at(0.1) and service(host).report()["state"] == "forwards"


def test_play_still_plays_the_way_the_speed_says(host, clip):
    through_a_mixer(host, file=clip, speed=-1, playing=False)
    tell(host, "play")                  # layouts and shows built before play_forwards send this
    play(host, 0.5)
    assert value(host, "speed") == -1 and position(host) == at(1.5)


def test_on_ping_pongs_way_back_play_forwards_heads_forwards(host, clip):
    through_a_mixer(host, file=clip, loop="ping_pong")
    play(host, 2.5)
    assert position(host) == at(1.5) and service(host).report()["state"] == "backwards"
    tell(host, "play_forwards")
    play(host, 0.2)
    assert position(host) == at(1.7) and service(host).report()["state"] == "forwards"


def test_from_speed_0_they_play_at_speed_1(host, clip):
    through_a_mixer(host, file=clip, speed=0)
    tell(host, "play_backwards")
    play(host, 0.5)
    assert value(host, "speed") == -1 and position(host) == at(1.5)


def test_play_backwards_does_nothing_where_the_patchs_range_has_no_such_speed(host, clip):
    through_a_mixer(host, file=clip)
    tell(host, "speed/range", 0, 2)
    tell(host, "play_backwards")
    play(host, 0.5)
    assert value(host, "speed") == 1 and position(host) == at(0.5)


def test_once_at_its_end_plays_back_from_there_and_forwards_from_the_start(host, clip):
    through_a_mixer(host, file=clip, loop="once")
    play(host, 2.5)
    assert value(host, "playing") is False and service(host).report()["state"] == "pause"
    tell(host, "play_forwards")
    play(host, 0.5)
    assert position(host) == at(0.5)
    play(host, 2.0)
    tell(host, "play_backwards")
    play(host, 0.5)
    assert position(host) == at(1.5)


def test_following_the_show_the_buttons_wait(host, clip):
    through_a_mixer(host, file=clip, follow=True, off_air="stop")
    host.apply_control_message("/lumensynth/transport/locate", [1.5])
    tell(host, "play_backwards")
    play(host, 0.1)
    assert value(host, "speed") == 1 and position(host) == at(1.5)
    assert service(host).report()["state"] == "pause"           # the show's
    fade(host, 1.0)
    play(host, 0.1)                     # off air: off_air doesn't apply
    assert position(host) == at(1.5) and service(host).report()["held"] is None


# ---------------------------------------------------------------- off air

def test_stop_goes_to_its_start_and_plays_from_there_when_chosen_again(host, clip):
    through_a_mixer(host, file=clip, off_air="stop", in_point=0.25)
    play(host, 0.8)
    assert position(host) == at(1.3)
    fade(host, 1.0)
    play(host, 30.0)
    assert position(host) == at(0.5) and value(host, "playing") is True
    assert service(host).report()["held"] == "stop" and service(host).report()["state"] == "forwards"
    fade(host, 0.0)
    play(host, FRAME)
    assert position(host) == at(0.5)             # its first frame on air is its start
    play(host, 0.6)
    assert position(host) == at(1.1) and service(host).report()["held"] is None


def test_pause_holds_its_place_and_carries_on_from_there(host, clip):
    through_a_mixer(host, file=clip, off_air="pause")
    play(host, 0.8)
    fade(host, 1.0)
    play(host, 30.0)
    assert position(host) == at(0.8) and value(host, "playing") is True
    fade(host, 0.0)
    play(host, FRAME)
    assert position(host) == at(0.8)
    play(host, 0.6)
    assert position(host) == at(1.4)


@pytest.mark.parametrize("loop, speed, there", [
    ("loop", 1, 0.8),               # 30.8 s in: fifteen times round, and 0.8
    ("loop", -1, 1.2),
    ("ping_pong", 1, 1.2),          # fifteen legs: 0.8 along the way back
    ("ping_pong", 0.5, 0.6),        # 15.4 s of clip: seven legs, 1.4 along the way back
    ("once", 1, 2.0)])
def test_continue_is_as_far_along_as_the_time_that_passed(host, clip, loop, speed, there):
    through_a_mixer(host, file=clip, loop=loop, speed=speed)    # off_air as a saved patch has it: not set
    assert value(host, "off_air") == "continue"
    play(host, 0.8)
    fade(host, 1.0)
    play(host, FRAME)
    wanted = service(host).player.wanted
    play(host, 30.0 - FRAME)
    assert service(host).player.wanted == wanted                # off air, no picture was decoded
    fade(host, 0.0)
    play(host, FRAME)
    head = there if loop == "once" else there + FRAME * speed * service(host).transport.bounce
    assert position(host) == pytest.approx(head, abs=1e-4)
    assert value(host, "playing") is (loop != "once")


def test_a_held_clip_says_where_it_stands_once_and_again_when_that_changes(host, clip):
    """Nothing is worked out again for a clip that stands still off air; its name, a point or its Bypass is."""
    through_a_mixer(host, file=clip, off_air="stop")
    fade(host, 1.0)
    play(host, 2 * FRAME)
    said = service(host).playing_now
    play(host, 1.0)
    assert said["held"] and service(host).playing_now is said
    host.graph.instances["m1"].name = "Intro"
    play(host, 2 * FRAME)                       # (Measurements are read as the next frame starts)
    assert service(host).playing_now["name"] == "Intro"
    assert {m["name"] for m in host.measures()} >= {"Intro/position", "Intro/remaining"}
    tell(host, "in_point/now", 0.5)
    play(host, 2 * FRAME)
    assert service(host).playing_now["remaining"] == at(1.0)
    tell(host, "bypass", 1)
    play(host, FRAME)
    assert service(host).playing_now["bypassed"]


def test_a_clip_replaced_by_one_that_wont_open_is_let_go(host, clip):
    through_a_mixer(host, file=clip)
    play(host, 2 * FRAME)
    was = weakref.ref(service(host).media)
    assert was() is not None and service(host).playing_now is not None
    tell(host, "file", "missing.mp4")
    for _ in range(50):                         # (its player's thread lets go of it as it ends)
        play(host, FRAME)
        gc.collect()
        if was() is None:
            break
        time.sleep(0.02)
    assert was() is None


def test_a_synced_clip_off_air_follows_the_tempo_though_nothing_of_its_own_is_set(host, clip):
    through_a_mixer(host, file=clip, sync=True, beats=8)
    fade(host, 1.0)
    play(host, 3 * FRAME)
    rate, bpm = service(host).transport.rate, host.clock.bpm
    assert host.clock.tap.set_tempo(host.time, bpm / 2)
    play(host, 2 * FRAME)
    assert host.clock.bpm == bpm / 2 and service(host).transport.rate == pytest.approx(rate / 2)


@pytest.mark.parametrize("choice", ["stop", "pause"])
def test_a_clip_in_a_fade_is_still_on_air(host, clip, choice):
    through_a_mixer(host, file=clip, off_air=choice)
    for n in range(50):                 # a second's fade
        fade(host, 0.9 * n / 50)
        play(host, FRAME)
    assert position(host) == at(1.0)
    fade(host, 1.0)
    play(host, 0.5)
    assert position(host) == at(0.0 if choice == "stop" else 1.0)


@pytest.mark.parametrize("choice, there", [("stop", 0.0), ("pause", 0.8)])
def test_a_clip_the_operator_paused_stays_paused(host, clip, choice, there):
    through_a_mixer(host, file=clip, off_air=choice)
    play(host, 0.8)
    tell(host, "pause")
    play(host, 0.1)
    fade(host, 1.0)
    play(host, 0.5)
    fade(host, 0.0)
    play(host, 0.5)
    assert position(host) == at(there) and value(host, "playing") is False


def test_stop_plays_a_once_that_had_ended_from_the_start_again(host, clip):
    through_a_mixer(host, file=clip, off_air="stop", loop="once")
    play(host, 2.5)
    assert value(host, "playing") is False      # ended by itself, not paused by anyone
    fade(host, 1.0)
    play(host, 0.5)
    fade(host, 0.0)
    play(host, FRAME + 0.5)
    assert position(host) == at(0.5)
    play(host, 2.0)                             # ended again; now the operator says pause
    tell(host, "pause")
    fade(host, 1.0)
    play(host, 0.5)
    fade(host, 0.0)
    play(host, 0.5)
    assert position(host) == 0.0 and value(host, "playing") is False


def test_a_place_cued_off_air_is_where_it_starts_with_its_frame_decoded(host, clip):
    through_a_mixer(host, on_air=False, file=clip, off_air="stop")
    play(host, 0.5)
    assert position(host) == 0.0
    tell(host, "scrub", 0.5)
    play(host, 0.5)
    assert position(host) == at(1.0)
    deadline = time.monotonic() + 5
    while not service(host).player.ready(10) and time.monotonic() < deadline:
        time.sleep(0.005)
    fade(host, 0.0)
    play(host, FRAME)
    assert position(host) == at(1.0) and service(host).uploaded[1] == 10


def test_waiting_at_its_start_it_follows_a_start_that_moves(host, clip):
    through_a_mixer(host, on_air=False, file=clip, off_air="stop", in_point=0.25)
    play(host, 0.1)
    assert position(host) == at(0.5)
    tell(host, "in_point", 0.0)
    play(host, 0.1)
    assert position(host) == 0.0
    tell(host, "play_backwards")
    play(host, 0.1)
    assert position(host) == at(2.0)
    fade(host, 0.0)
    play(host, FRAME + 0.5)
    assert position(host) == at(1.5)


def test_an_audio_file_plays_on_whatever_off_air_says(host, tmp_path):
    through_a_mixer(host, on_air=False, file=make_wav(str(tmp_path / "tone.wav"), seconds=2.0), off_air="stop")
    play(host, 0.5)
    assert position(host) == at(0.5) and service(host).report()["held"] is None


@pytest.mark.parametrize("choice, there", [("stop", 0.0), ("pause", 0.0), ("continue", 1.0)])
def test_on_a_bus_routers_preview_stop_and_pause_wait_and_continue_runs_on(host, clip, choice, there):
    host.load_patch({"format": 3, "instances": [
        {"id": "m1", "name": "Media 1", "module": "media", "params": {"file": clip, "off_air": choice}},
        {"id": "s1", "module": "solid"},
        {"id": "r1", "module": "router", "params": {"program": 1, "preview": 2, "quantize": "immediate"}},
        {"id": "out1", "module": "video_out"}],
        "wires": [{"from": ["s1", "picture"], "to": ["r1", "input1"]}, {"from": ["m1", "picture"], "to": ["r1", "input2"]},
                  {"from": ["r1", "program"], "to": ["out1", "picture"]}]})
    start(host)
    play(host, 1.0)
    assert host.status()["tally"]["m1"] == "previewed" and position(host) == at(there)
    host.apply_control_message("/lumensynth/r1/take", [])
    play(host, FRAME)
    assert host.status()["tally"]["m1"] == "on_air"
    play(host, 0.5)
    assert position(host) == at(there + 0.5 + (FRAME if choice == "continue" else 0))


def test_a_live_edit_keeps_a_held_clip_held(host, clip):
    through_a_mixer(host, file=clip, off_air="stop", loop="once")
    play(host, 0.8)
    fade(host, 1.0)
    play(host, 0.2)
    tell(host, "scrub", 0.5)            # cued: not sent back to its start by the edit
    play(host, 0.1)
    host.apply_edits([{"op": "rename", "id": "s1", "name": "Backdrop"}])
    host.apply_edits([{"op": "add_instance", "instance": {"id": "s2", "module": "solid"}}])
    play(host, 0.2)
    assert position(host) == at(1.0) and service(host).report()["held"] == "stop"


# ---------------------------------------------------------------- a Take to the same input

def on_a_bus_router(host, wires=(), instances=(), quantize="immediate", restart_same=True, **params):
    """The clip on input 1, which is on Program and Preview both."""
    host.load_patch({"format": 3, "instances": [
        {"id": "m1", "name": "Media 1", "module": "media", "params": params},
        {"id": "r1", "module": "router", "params": {"program": 1, "preview": 1, "quantize": quantize,
                                                     **({} if restart_same is None else {"restart_same": restart_same})}},
        {"id": "out1", "module": "video_out"}, *instances],
        "wires": [{"from": ["m1", "picture"], "to": ["r1", "input1"]},
                  {"from": ["r1", "program"], "to": ["out1", "picture"]}, *wires]})
    start(host)


def take(host):
    host.apply_control_message("/lumensynth/r1/take", [])


@pytest.mark.parametrize("choice, there", [("stop", 0.0), ("pause", 0.8 + FRAME), ("continue", 0.8 + FRAME)])
def test_a_take_to_the_same_input_restarts_a_clip_that_stops_off_air_and_the_others_play_on(host, clip, choice, there):
    on_a_bus_router(host, file=clip, off_air=choice)
    play(host, 0.8)
    take(host)
    play(host, FRAME)
    assert position(host) == at(there)          # its first frame after the Take
    play(host, 0.5)                             # once: it isn't sent back again
    assert position(host) == at(there + 0.5)


def test_unless_restart_same_is_on_a_take_to_the_same_input_leaves_the_clip_playing(host, clip):
    on_a_bus_router(host, restart_same=None, file=clip, off_air="stop")      # as a saved patch has it: not set
    play(host, 0.8)
    take(host)
    play(host, 0.2)
    assert position(host) == at(1.0)
    host.apply_control_message("/lumensynth/r1/restart_same", [1])
    host.load_patch(host.patch())               # saved with the patch
    start(host)
    play(host, 0.8)
    take(host)
    play(host, FRAME + 0.2)
    assert position(host) == at(0.2)


def test_a_take_to_the_same_input_replays_a_once_that_had_ended_but_not_one_the_operator_paused(host, clip):
    on_a_bus_router(host, file=clip, off_air="stop", loop="once")
    play(host, 2.5)
    assert value(host, "playing") is False
    take(host)
    play(host, FRAME + 0.5)
    assert position(host) == at(0.5) and value(host, "playing") is True
    tell(host, "pause")
    play(host, 0.1)
    take(host)
    play(host, 0.5)
    assert position(host) == 0.0 and value(host, "playing") is False


def test_a_take_to_the_same_input_waits_for_the_quantize_point(host, clip):
    on_a_bus_router(host, quantize="next_beat", file=clip, off_air="stop")       # 120 BPM: a beat each 0.5 s
    play(host, 0.6)
    take(host)
    play(host, 0.3)
    assert position(host) == at(0.9)
    play(host, 0.3)                     # beat 2 falls at 1 s
    assert position(host) == at(0.2)


def test_a_take_to_the_same_input_leaves_a_clip_that_is_on_air_another_way_too_playing(host, clip):
    on_a_bus_router(host, file=clip, off_air="stop", instances=[{"id": "out2", "module": "video_out"}],
                    wires=[{"from": ["m1", "picture"], "to": ["out2", "picture"]}])
    play(host, 0.8)
    take(host)
    play(host, 0.2)
    assert position(host) == at(1.0)


@pytest.mark.parametrize("cut_first", [False, True])
def test_a_clip_cut_to_air_as_a_take_to_the_same_input_lands_plays_from_its_cue(host, clip, cut_first):
    host.load_patch({"format": 3, "instances": [
        {"id": "s1", "module": "solid"},
        {"id": "m1", "name": "Media 1", "module": "media", "params": {"file": clip, "off_air": "stop"}},
        {"id": "r1", "module": "router", "params": {"program": 1, "preview": 2 if cut_first else 1, "quantize": "next_beat",
                                                     "restart_same": True}},
        {"id": "out1", "module": "video_out"}],
        "wires": [{"from": ["s1", "picture"], "to": ["r1", "input1"]}, {"from": ["m1", "picture"], "to": ["r1", "input2"]},
                  {"from": ["r1", "program"], "to": ["out1", "picture"]}]})
    start(host)
    play(host, 0.6)
    tell(host, "scrub", 0.5)
    play(host, 0.1)
    assert position(host) == at(1.0)
    acts = [("take", []), ("program", [2])]             # both wait for the beat at 1 s
    for control, args in acts[::-1] if cut_first else acts:
        host.apply_control_message(f"/lumensynth/r1/{control}", args)
    play(host, 0.5)
    assert position(host) == at(1.2)


def test_a_clip_behind_an_effect_restarts_and_a_bypassed_bus_routers_doesnt(host, clip):
    host.load_patch({"format": 3, "instances": [
        {"id": "m1", "name": "Media 1", "module": "media", "params": {"file": clip, "off_air": "stop"}},
        {"id": "c1", "module": "color"},
        {"id": "r1", "module": "router", "params": {"program": 1, "preview": 1, "quantize": "immediate", "restart_same": True}},
        {"id": "out1", "module": "video_out"}],
        "wires": [{"from": ["m1", "picture"], "to": ["c1", "picture"]}, {"from": ["c1", "picture"], "to": ["r1", "input1"]},
                  {"from": ["r1", "program"], "to": ["out1", "picture"]}]})
    start(host)
    play(host, 0.8)
    take(host)
    play(host, FRAME + 0.2)
    assert position(host) == at(0.2)
    host.apply_control_message("/lumensynth/r1/bypass", [1])        # it shows its first input whatever its buses say
    play(host, 0.2)
    take(host)
    play(host, 0.2)
    assert position(host) == at(0.6)


def test_a_take_fired_by_the_clips_own_end_plays_it_round_again(host, clip):
    on_a_bus_router(host, file=clip, off_air="stop", loop="once")
    host.apply_control_message("/lumensynth/measure/trigger/add", ["Media 1/remaining", "/lumensynth/r1/take"])
    host.apply_control_message("/lumensynth/measure/trigger/set", [0, 0.05, 0.05, 1])
    passes, last = 0, 0.0
    for _ in range(round(5.0 / FRAME)):
        play(host, FRAME)
        passes, last = passes + (position(host) < last), position(host)
    assert passes == 2 and value(host, "playing") is True           # a 2 s clip, for 5 s


# ---------------------------------------------------------------- the page's transport bar

def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


BAR = "document.querySelector('.media-bar')"
LIT = f"[...{BAR}.querySelectorAll('.media-button > button.on')].map(b => b.getAttribute('aria-label')).join()"
PLACES = (f"(() => {{ const r = e => {BAR}.querySelector(e).getBoundingClientRect(), t = r('.media-track');"
          " return {left: t.left, width: t.width, y: t.top + t.height / 2, out: r('.out_point').left + 3}; })()")


def until(page, expression, wanted, seconds=15):
    end = time.monotonic() + seconds
    while (got := page.evaluate(expression)) != wanted:
        assert time.monotonic() < end, f"{expression}: {got!r}, not {wanted!r}, at {page.where()}"
        time.sleep(0.05)


@pytest.mark.skipif(sys.platform != "win32", reason="checked on Windows: on software GL the patch doesn't reliably reach the page in time (#918)")
@pytest.mark.skipif(page_probe.find_browser() is None, reason="no Edge or Chrome to run headless")
def test_the_transport_bar_plays_by_hand_and_shows_what_is_in_force(tmp_path, clip, monkeypatch):
    check_context(330)
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path / "settings"))
    app = App(str(tmp_path / "settings"), (320, 180), port=free_port(), osc_port=free_port(socket.SOCK_DGRAM),
              feedback_port=free_port(socket.SOCK_DGRAM), rtpmidi_port=free_port(socket.SOCK_DGRAM),
              oscquery_port=free_port(), dmx_ports={"artnet": 0, "sacn": 0}, fps=20, advertise=False)
    app.start()
    try:
        patch = tmp_path / "bar.json"
        patch.write_text(json.dumps({"format": 3, "instances": [
            {"id": "m1", "name": "Media 1", "module": "media", "params": {"file": clip, "playing": False}},
            {"id": "out1", "module": "video_out"}],
            "wires": [{"from": ["m1", "picture"], "to": ["out1", "picture"]}]}), encoding="utf-8")
        assert app.open_patch_file(str(patch))["ok"]
        with page_probe.Browser(app.url, gpu=False) as page:
            page_probe.settle(page, 2)
            page.evaluate("api('/api/select', {instance: 'm1'}); 1")
            until(page, f"!!{BAR}", True)
            until(page, LIT, "Stop")
            until(page, f"{BAR}.querySelector('.media-times').textContent", "Played 0:00.0Remaining 0:02.0Total 0:02.0")
            # the loose rows are gone, the rest is under the bar
            labels = page.evaluate(f"[...{BAR}.parentNode.querySelectorAll(':scope > .param > .label')].map(l => l.textContent)")
            assert labels[:3] == ["speed", "loop", "off air"] and not {"playing", "play", "pause", "stop", "scrub"} & set(labels)

            page.evaluate(f"{BAR}.scrollIntoView({{block: 'center'}})")
            time.sleep(0.5)
            at_ = page.evaluate(PLACES)
            for _ in range(2):          # the same place clicked twice: it jumps there each time
                click = (at_["left"] + 0.75 * at_["width"], at_["y"])
                page.drag(click, click, steps=1)
                until(page, f"{BAR}.querySelector('.media-times b').textContent.slice(0, 5)", "0:01.")
                until(page, LIT, "Pause")
                page.evaluate(f"{BAR}.querySelector('[aria-label=Stop]').click()")
                until(page, LIT, "Stop")
            page.drag((at_["out"], at_["y"]), (at_["left"] + 0.5 * at_["width"], at_["y"]))
            until(page, f"{BAR}.querySelectorAll('.media-times b')[2].textContent.slice(0, 5)", "0:01.")
            for name in ("Play backwards", "Play forwards", "Pause"):
                page.evaluate(f"{BAR}.querySelector('[aria-label=\"{name}\"]').click()")
                until(page, LIT, name)
            page.evaluate("send(paramAddress('m1', 'play_backwards'))")      # as OSC sends it
            until(page, LIT, "Play backwards")
            hidden = f"{BAR}.querySelector(':scope > .param:not(.media-scrub)').hidden"
            assert page.evaluate(hidden) is True
            page.evaluate("send(paramAddress('m1', 'playing') + '/mod/shape', 'square')")    # its modulator: its row shows
            until(page, hidden, False)
            page.evaluate("send(paramAddress('m1', 'playing') + '/mod/shape', 'off')")
            until(page, hidden, True)
            page.evaluate("send(paramAddress('m1', 'follow'), 1)")
            until(page, f"[...{BAR}.querySelectorAll('.media-button > button:disabled')].length >= 5", True)
            until(page, "updaters.m1.rowEls.off_air.hidden", True)
    finally:
        app.stop()
        app.join()
