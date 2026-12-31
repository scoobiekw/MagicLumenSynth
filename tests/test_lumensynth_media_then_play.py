"""Media's Then play: a first file played once, then a second that plays as Loop says (an intro, then
its loop; the first case of scoobiekw/MagicLumenSynth#982), through the headless Host, stepping its time.

The intro is test_lumensynth_media.py's clip: 2 s at 10 frames a second, frame n red 10 n. The loop is
0.5 s, frame n green 40 + 10 n. They go through a Mixer, as in test_lumensynth_media_transport.py."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import standalone_context  # noqa: E402
from test_lumensynth_media import FakeStream  # noqa: E402
from test_lumensynth_media import make_clip  # noqa: E402
from test_lumensynth_media import make_wav  # noqa: E402
from test_lumensynth_media import run  # noqa: E402
from test_lumensynth_media import service  # noqa: E402
from test_lumensynth_media import srgb_encode  # noqa: E402
from test_lumensynth_media_transport import at  # noqa: E402
from test_lumensynth_media_transport import fade  # noqa: E402
from test_lumensynth_media_transport import play  # noqa: E402
from test_lumensynth_media_transport import tell  # noqa: E402
from test_lumensynth_media_transport import through_a_mixer  # noqa: E402
from test_lumensynth_media_transport import value  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import now_playing  # noqa: E402
from lumensynth.media_host import MediaService  # noqa: E402

INTRO, LOOP = 2.0, 0.5              # seconds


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
    return make_clip(str(tmp_path / "intro.avi"))


@pytest.fixture
def loop(tmp_path):
    av = pytest.importorskip("av")
    path = str(tmp_path / "loop.avi")
    with av.open(path, "w") as c:
        s = c.add_stream("mjpeg", rate=10)
        s.width, s.height, s.pix_fmt = 16, 8, "yuvj420p"
        for n in range(5):
            a = np.zeros((8, 16, 3), np.uint8)
            a[:, :, 1] = 40 + 10 * n
            for p in s.encode(av.VideoFrame.from_ndarray(a, format="rgb24")):
                c.mux(p)
        for p in s.encode():
            c.mux(p)
    return path


def lined_up(host):
    """Wait until the file that isn't playing has the frame it starts with decoded."""
    s, end = service(host), time.monotonic() + 5
    while time.monotonic() < end:
        run(host, host.time)
        if s.other and s.other[0].ready.is_set() and (s.other[0].error or s.other[1].ready(s._first_frame(
                s.other[0], host.graph.values(host.graph.instances["m1"]), not s.second)[0])):
            return s
        time.sleep(0.005)
    raise AssertionError("the other file never lined up")


def decoded(host):
    """Wait until the frame at the play head is decoded, and run a frame that shows it."""
    s, end = service(host), time.monotonic() + 5
    while time.monotonic() < end and not s.player.ready(s.media.index_at(s.transport.position)):
        run(host, host.time)
        time.sleep(0.005)
    run(host, host.time)


def shown(host):
    """("intro" or "loop", its frame) in the picture now, or None for no picture."""
    r, g, _, a = host.read_output("m1")[0, 0]
    if a == 0:
        return None
    r, g = srgb_encode(r), srgb_encode(g)
    return ("loop", round((g - 40) / 10)) if g > r and g > 20 else ("intro", round(r / 10))


def playing(host):
    s = service(host)
    return "loop" if s.second else "intro", at(s.transport.position)


def test_the_intro_plays_once_and_the_loop_starts_on_its_next_frame_and_goes_round(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop)
    lined_up(host)
    play(host, INTRO - 0.02)
    decoded(host)
    assert playing(host) == ("intro", at(1.98)) and shown(host) == ("intro", 19)
    play(host, 0.02)                                    # one frame of the host's: nothing waited for
    assert playing(host) == ("loop", at(0.0)) and shown(host) == ("loop", 0)
    play(host, 0.12)
    assert playing(host) == ("loop", at(0.12))
    play(host, 3 * LOOP)
    assert playing(host) == ("loop", at(0.12)) and value(host, "playing") is True


def test_a_long_frame_over_the_end_loses_no_time(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop, speed=2.0)     # the intro lasts 1 s
    lined_up(host)
    play(host, 0.9)
    run(host, host.time + 0.15)
    assert playing(host) == ("loop", at(0.1))                       # 0.05 s past the end, at speed 2


def test_backwards_it_runs_from_the_intros_start_to_the_loops_end(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop, speed=-1.0)
    lined_up(host)
    play(host, INTRO + 0.1)
    assert playing(host) == ("loop", at(LOOP - 0.1))


@pytest.mark.parametrize("button", ["restart", "stop"])
def test_restart_and_stop_go_back_to_the_intro_whose_first_frame_is_waiting(host, clip, loop, button):
    through_a_mixer(host, file=clip, then_play=loop)
    lined_up(host)
    play(host, INTRO + 0.3)
    lined_up(host)
    tell(host, button)
    run(host, host.time)
    assert playing(host) == ("intro", 0.0) and shown(host) == ("intro", 0)
    lined_up(host)
    play(host, INTRO + 0.1)
    assert playing(host) == (("loop", at(0.1)) if button == "restart" else ("intro", 0.0))


def test_with_off_air_on_stop_each_cut_to_it_plays_the_intro_then_the_loop(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop, off_air="stop")
    lined_up(host)
    play(host, INTRO + 0.3)
    fade(host, 1.0)
    play(host, 0.1)
    assert playing(host) == ("intro", 0.0)
    lined_up(host)
    fade(host, 0.0)
    play(host, 0.02)
    assert playing(host) == ("intro", 0.0) and shown(host) == ("intro", 0)
    play(host, INTRO + 0.1)
    assert playing(host) == ("loop", at(0.1))


def test_loop_says_how_the_second_plays_and_play_at_its_end_starts_again_from_the_intro(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop, loop="once")
    lined_up(host)
    play(host, INTRO + LOOP + 0.1)
    assert playing(host) == ("loop", at(LOOP)) and value(host, "playing") is False
    lined_up(host)
    tell(host, "play")
    play(host, 0.1)
    assert playing(host) == ("intro", at(0.1)) and value(host, "playing") is True


def test_the_points_are_the_intros_and_sync_the_loops(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop, in_point=0.25, out_point=0.5, sync=True, beats=2)
    lined_up(host)
    assert playing(host) == ("intro", at(0.5))
    play(host, 0.5)                                     # 0.5 s to 1 s at its own speed
    assert playing(host) == ("loop", at(0.0))
    play(host, 0.5)                                     # its 0.5 s last 2 beats: 1 s at 120 BPM
    assert playing(host) == ("loop", at(0.25))


def test_a_loop_that_isnt_ready_keeps_the_intros_last_frame_until_it_is(host, clip, loop, monkeypatch):
    through_a_mixer(host, file=clip, then_play=loop)
    lined_up(host)
    monkeypatch.setattr(MediaService, "_ready_to_go_on", lambda self, params: False)
    play(host, INTRO + 0.5)
    decoded(host)
    assert playing(host) == ("intro", at(INTRO)) and shown(host) == ("intro", 19) and value(host, "playing") is True
    monkeypatch.undo()
    run(host, host.time + 0.02)
    assert playing(host)[0] == "loop"


@pytest.mark.parametrize("what", ["missing", "audio"])
def test_a_second_file_that_cant_follow_says_why_and_the_first_loops(host, clip, tmp_path, what):
    then = make_wav(str(tmp_path / "tone.wav")) if what == "audio" else str(tmp_path / "gone.avi")
    through_a_mixer(host, file=clip, then_play=then)
    assert service(host).other[0].ready.wait(5)
    play(host, INTRO + 0.3)
    assert playing(host) == ("intro", at(0.3))
    assert service(host).report()["error"].startswith("Then play: ")


def test_a_frame_of_the_loop_that_wouldnt_decode_doesnt_stop_it_following_next_time(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop)
    lined_up(host)
    service(host).other[1].error = "frame 3: damaged"       # Player._run's, of a frame it left blank
    play(host, INTRO + 0.1)
    assert playing(host) == ("loop", at(0.1))


def test_none_is_one_file_as_it_was_and_taking_the_loop_away_goes_back_to_the_first(host, clip, loop):
    through_a_mixer(host, file=clip)
    assert service(host).other is None and value(host, "then_play") == "none"
    play(host, INTRO + 0.3)
    assert playing(host) == ("intro", at(0.3))
    tell(host, "then_play", loop)
    run(host, host.time)
    lined_up(host)
    play(host, INTRO)
    assert playing(host) == ("loop", at(0.3))
    tell(host, "then_play", "none")
    play(host, 0.1)
    assert service(host).other is None and playing(host)[0] == "intro"


def test_with_follow_on_the_shows_transport_plays_the_first_file_alone(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop, follow=True)
    play(host, 0.1)
    assert service(host).other is None


def test_a_live_edit_keeps_the_loop_playing_and_the_patch_keeps_the_file(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop)
    lined_up(host)
    play(host, INTRO + 0.2)
    before = service(host)
    host.add_instance({"id": "s2", "module": "solid"})
    play(host, 0.1)
    assert service(host) is not before and playing(host) == ("loop", at(0.3))
    m1 = next(i for i in host.patch()["instances"] if i["id"] == "m1")
    assert m1["params"]["then_play"] == loop


def test_now_playing_names_and_times_the_file_that_plays(host, clip, loop):
    through_a_mixer(host, file=clip, then_play=loop)
    lined_up(host)
    play(host, 0.5)
    line, = now_playing.lines(host.graph)
    assert (line["file"], line["remaining"]) == ("intro.avi", at(1.5))
    play(host, INTRO)
    line, = now_playing.lines(host.graph)
    assert (line["file"], line["total"], line["loop"]) == ("loop.avi", at(LOOP), "loop")
