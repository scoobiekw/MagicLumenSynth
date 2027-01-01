"""Media (scoobiekw/MagicLumenSynth#218; lumensynth/media.py, media_host.py): a video, audio or still
file played on a Transport, backwards too, with its run time and time remaining as Measurements.

The clips are made here, small, in a temp folder: Motion JPEG through PyAV (each frame's red is
10 x its number, so a pixel says which frame shows), a WAV with the wave module. The Transport
tests are pure; the module's go through the headless Host seam and skip without an OpenGL 3.3
context. Audio never reaches a device: MediaService.audio_factory is a stand-in stream."""
import os
import sys
import time
import wave

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PIL import Image  # noqa: E402

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import media  # noqa: E402
from lumensynth.measure_triggers import Crossing  # noqa: E402
from lumensynth.measurements import SECONDS  # noqa: E402
from lumensynth.measurements import Measurements  # noqa: E402
from lumensynth.media import Transport  # noqa: E402
from lumensynth.media_host import MediaService  # noqa: E402
from lumensynth.window import SOFTWARE_RENDERER  # noqa: E402

FPS = 10
FRAMES = 20         # a 2 s clip


def make_clip(path, codec="mjpeg", frames=FRAMES, fps=FPS, pix_fmt="yuvj420p"):
    """A clip whose frame n is red 10 n (sRGB), 16 x 8 px."""
    av = pytest.importorskip("av")
    with av.open(path, "w") as c:
        s = c.add_stream(codec, rate=fps)
        s.width, s.height, s.pix_fmt = 16, 8, pix_fmt
        for n in range(frames):
            a = np.zeros((8, 16, 3), np.uint8)
            a[:, :, 0] = 10 * n
            for p in s.encode(av.VideoFrame.from_ndarray(a, format="rgb24")):
                c.mux(p)
        for p in s.encode():
            c.mux(p)
    return path


def make_wav(path, seconds=1.0, rate=8000, amplitude=0.5):
    with wave.open(path, "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        t = np.arange(int(seconds * rate)) / rate
        w.writeframes((np.sin(2 * np.pi * 440 * t) * amplitude * 32767).astype("<i2").tobytes())
    return path


def red(frame):
    """Which frame of make_clip an RGBA frame is (its red / 10)."""
    return round(int(frame[0, 0, 0]) / 10)


# ---------------------------------------------------------------- the Transport

def playing(duration=2.0, **kw):
    t = Transport(duration)
    for k, v in kw.items():
        setattr(t, k, v)
    t.playing = True
    return t


def walk(t, dt, steps):
    out = []
    for _ in range(steps):
        t.step(dt)
        out.append(round(t.position, 6))
    return out


def test_it_plays_forwards_and_loops_back_to_the_start():
    t = playing()
    assert walk(t, 0.5, 5) == [0.5, 1.0, 1.5, 2.0, 0.5]


def test_a_negative_speed_plays_backwards_and_loops_round_to_the_end():
    t = playing(rate=-1.0)
    t.restart()                                      # backwards starts at the out point
    assert t.position == 2.0
    assert walk(t, 0.5, 5) == [1.5, 1.0, 0.5, 0.0, 1.5]


def test_ping_pong_turns_round_at_each_end():
    t = playing(loop="ping_pong")
    assert walk(t, 0.75, 6) == [0.75, 1.5, 1.75, 1.0, 0.25, 0.5]
    t2 = playing(loop="ping_pong", rate=-1.0)
    t2.restart()
    assert walk(t2, 0.75, 4) == [1.25, 0.5, 0.25, 1.0]


def test_once_stops_at_its_end_and_says_so():
    t = playing(loop="once")
    assert [t.step(0.75) for _ in range(3)] == [False, False, True]
    assert t.position == 2.0 and not t.playing
    assert t.measures()["remaining"] == 0


def test_in_and_out_points_bound_it_and_scrub_moves_between_them():
    t = playing()
    t.set_points(0.25, 0.75)                         # 0.5 .. 1.5 s
    assert t.position == 0.5                         # pulled in
    assert walk(t, 0.4, 3) == [0.9, 1.3, 0.7]        # 1.7 wraps to 0.7
    t.seek(0.5)
    assert t.position == 1.0
    t.set_points(0.75, 0.25)                         # either order
    assert (t.lo, t.hi) == (0.5, 1.5)


def test_its_measures_are_total_and_remaining_at_the_current_speed_and_progress():
    t = playing(rate=2.0)
    t.position = 0.5
    assert t.measures() == {"total": 1.0, "remaining": 0.75, "position": 0.5, "progress": 0.25}
    t.rate = -0.5                                    # heading back to the start: 0.5 s of media
    assert t.measures()["remaining"] == 1.0 and t.measures()["total"] == 4.0
    t.rate = 0.0                                     # stopped: at speed 1
    assert t.measures()["remaining"] == 1.5


def test_ping_pongs_remaining_is_to_the_end_it_is_heading_for():
    t = playing(loop="ping_pong")
    walk(t, 0.75, 3)                                 # 1.75, on the way back
    assert t.heading() == -1 and t.measures()["remaining"] == pytest.approx(1.75)


def test_a_still_has_no_length_and_nothing_moves():
    t = playing(duration=0.0)
    assert not t.step(1.0) and t.position == 0.0
    assert t.measures() == {"total": 0.0, "remaining": 0.0, "position": 0.0, "progress": 0.0}


# ---------------------------------------------------------------- remaining-time Triggers

def test_a_falling_mapping_on_remaining_fires_once_a_pass_with_no_settling():
    """"Fire a Take when 5 s remain": remaining, level 5, falls. Clocked, it arms on its first value,
    so even the first pass of a clip shorter than the settle limit fires."""
    t = playing(duration=7.0)
    c = Crossing(level=5.0, gap=0.05, falls=True)
    fired = []
    for n in range(1, 7 * 30 * 2 + 1):               # two passes at 30 frames a second
        t.step(1 / 30)
        if c.step(t.measures()["remaining"], n / 30, clocked=True):
            fired.append(round(t.position, 2))
    assert fired == pytest.approx([2.0, 2.0], abs=0.04)     # 2 s in: 5 s left, once each pass


def test_a_falling_mapping_re_arms_only_above_level_plus_gap():
    c = Crossing(level=5.0, gap=0.5, falls=True)
    values = [9, 4.9, 5.3, 4.8, 5.6, 4.9]
    assert [n for n, v in enumerate(values) if c.step(v, n / 60, clocked=True)] == [1, 5]


def test_unclocked_it_still_waits_to_settle():
    c = Crossing(level=5.0, gap=0.05, falls=True)
    assert not any(c.step(v, n / 60) for n, v in enumerate([9, 4]))


# ---------------------------------------------------------------- files

def test_a_motion_jpeg_clip_opens_as_intra_frame_and_reads_any_frame_backwards(tmp_path):
    m = media.open_media(make_clip(str(tmp_path / "clip.avi")), wait=True)
    assert m.error is None and m.kind == "video" and m.intra and m.codec == "Motion JPEG"
    assert m.frames == FRAMES and m.duration == pytest.approx(2.0)
    assert [red(m.frame(n)) for n in (19, 18, 3, 11, 12, 0)] == [19, 18, 3, 11, 12, 0]
    assert m.index_at(0.95) == 9 and m.index_at(5.0) == FRAMES - 1
    assert "intra-frame" in m.describe()
    m.close()


def test_a_long_gop_clip_reads_backwards_too_and_says_it_is_slow(tmp_path):
    av = pytest.importorskip("av")
    try:
        av.codec.Codec("libx264", "w")
    except Exception:
        pytest.skip("no H.264 encoder")
    m = media.open_media(make_clip(str(tmp_path / "clip.mp4"), codec="libx264", pix_fmt="yuv420p"), wait=True)
    assert m.error is None and not m.intra
    kept = {}
    assert red(m.frame(15, keep=kept.__setitem__)) == 15
    assert [red(m.frame(n)) for n in (16, 4, 3)] == [16, 4, 3]
    assert "long-GOP" in m.describe()
    m.close()


def test_the_player_decodes_off_the_frame_thread_around_the_play_head(tmp_path):
    m = media.open_media(make_clip(str(tmp_path / "clip.avi")))
    player = media.Player(m)
    try:
        player.want(10, -1)                          # heading backwards
        deadline = time.monotonic() + 5
        while not all(player.ready(n) for n in (10, 9, 8, 7)) and time.monotonic() < deadline:
            time.sleep(0.005)
        assert all(player.ready(n) for n in (10, 9, 8, 7))
        n, frame = player.latest()
        assert n == 10 and red(frame) == 10
    finally:
        player.stop()


def test_the_frames_a_loop_goes_round_to_stay_decoded_while_the_rest_of_the_clip_plays(tmp_path, monkeypatch):
    monkeypatch.setattr(media, "CACHE_MAX", 4)
    m = media.open_media(make_clip(str(tmp_path / "clip.avi")))
    player = media.Player(m)
    try:
        for n in range(20):
            player.want(n, 1, 0)
            deadline = time.monotonic() + 5
            while not player.ready(n) and time.monotonic() < deadline:
                time.sleep(0.005)
        assert all(player.ready(n) for n in (0, 1, 2, 3)) and len(player.cache) <= 8
        player.want(0, 1, 0)                         # round it goes: its first frame at once
        n, frame = player.latest()
        assert n == 0 and red(frame) == 0
    finally:
        player.stop()


def test_an_image_sequence_is_a_folder_of_numbered_images(tmp_path):
    for n in (1, 2, 10):                             # natural order: 1, 2, 10
        Image.new("RGB", (4, 2), (10 * n, 0, 0)).save(tmp_path / f"frame{n}.png")
    m = media.open_media(str(tmp_path), fps=5, wait=True)
    assert m.kind == "sequence" and m.frames == 3 and m.duration == pytest.approx(0.6)
    assert [red(m.frame(n)) for n in (2, 0, 1)] == [10, 1, 2]


def test_a_still_is_one_frame_with_its_alpha(tmp_path):
    Image.new("RGBA", (3, 2), (200, 0, 0, 128)).save(tmp_path / "still.png")
    m = media.open_media(str(tmp_path / "still.png"), wait=True)
    assert m.kind == "still" and m.frames == 1 and m.duration == 0
    assert tuple(m.frame(0)[0, 0]) == (200, 0, 0, 128)


def test_a_wav_decodes_into_memory(tmp_path):
    m = media.open_media(make_wav(str(tmp_path / "tone.wav")), wait=True)
    assert m.error is None and m.kind == "audio" and m.duration == pytest.approx(1.0)
    assert m.samples.shape == (8000, 1) and abs(m.samples).max() == pytest.approx(0.5, abs=1e-3)


def test_a_missing_file_says_so_and_raises_nothing(tmp_path):
    m = media.open_media(str(tmp_path / "gone.avi"), wait=True)
    assert m.error == f"no such file: {tmp_path / 'gone.avi'}" and m.describe() == m.error
    assert media.open_media("", wait=True).error == "no file chosen"
    (tmp_path / "junk.avi").write_bytes(b"not a video")
    assert media.open_media(str(tmp_path / "junk.avi"), wait=True).error.startswith("can't open junk.avi")


# ---------------------------------------------------------------- the module, through the Host

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class FakeStream:
    """sounddevice.OutputStream's stand-in: pulls blocks when asked (pull)."""
    made = []

    def __init__(self, samplerate, channels, dtype, blocksize, callback):
        self.rate, self.channels, self.blocksize, self.callback = samplerate, channels, blocksize, callback
        FakeStream.made.append(self)

    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        pass

    def pull(self):
        out = np.zeros((self.blocksize, self.channels), np.float32)
        self.callback(out, self.blocksize, None, None)
        return out


@pytest.fixture
def host(ctx, monkeypatch):
    monkeypatch.setattr(MediaService, "audio_factory", FakeStream)
    with Host((16, 8), ctx=ctx) as h:
        yield h


def load(host, **params):
    host.load_patch({"format": 3, "instances": [{"id": "m1", "name": "Media 1", "module": "media",
                                                 "params": params}], "wires": []})
    host.watch(["m1"])


def service(host):
    return next(s for s in host.graph.instances["m1"].services if isinstance(s, MediaService))


def run(host, t):
    host.set_time(t)
    host.run_frame()


def until_shown(host, t, frame, seconds=5.0):
    """Run frames at time t until the output shows `frame` of make_clip (the decode thread's)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        run(host, t)
        out = host.read_output("m1")
        if out[0, 0, 3] > 0 and round(srgb_encode(out[0, 0, 0]) / 10) == frame:
            return True
        time.sleep(0.005)
        t += 1e-6
    return False


def srgb_encode(v):
    v = float(v)
    return 255 * (v * 12.92 if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055)


def opened(host):
    """Wait for the Media to open (its own thread), then run a frame so the service sees it."""
    s = service(host)
    s.media.ready.wait(5)
    return s


def measures(host):
    """Media 1's Measurements as the next frame sees them (a frame's are taken as it starts)."""
    host.set_time(host.time)
    return {m["name"].split("/")[1]: m["value"] for m in host.measures() if m["name"].startswith("Media 1/")}


def test_the_module_plays_its_clip_and_publishes_total_and_remaining(host, tmp_path):
    load(host, file=make_clip(str(tmp_path / "clip.avi")))
    run(host, 0.0)
    opened(host)
    run(host, 0.0)
    assert until_shown(host, 0.0, 0)
    run(host, 0.25)
    run(host, 0.55)                                  # frame 5 is from 0.5 s
    assert until_shown(host, 0.55, 5)
    got = measures(host)
    assert got["total"] == pytest.approx(2.0) and got["remaining"] == pytest.approx(1.45, abs=1e-3)
    assert got["position"] == pytest.approx(0.55, abs=1e-3) and got["progress"] == pytest.approx(0.275, abs=1e-3)
    offers = {m["name"]: m["polarity"] for m in host.measures()}
    assert offers["Media 1/total"] == offers["Media 1/remaining"] == "seconds"
    assert host.measured.clocked("Media 1/remaining")
    assert "Motion JPEG" in service(host).report()["status"]


def test_the_module_plays_backwards_from_the_out_point(host, tmp_path):
    load(host, file=make_clip(str(tmp_path / "clip.avi")), speed=-1)
    run(host, 0.0)
    opened(host)
    run(host, 0.0)                                   # opened: at the out point, heading back
    assert until_shown(host, 0.0, FRAMES - 1)
    assert until_shown(host, 0.45, 15)               # 2.0 - 0.45 = 1.55 s: frame 15
    assert measures(host)["remaining"] == pytest.approx(1.55, abs=1e-3)


def test_triggers_play_pause_stop_and_restart(host, tmp_path):
    load(host, file=make_clip(str(tmp_path / "clip.avi")))
    run(host, 0.0)
    opened(host)
    run(host, 0.0)
    run(host, 0.5)
    host.apply_control_message("/lumensynth/m1/pause", [])
    run(host, 0.6)                                   # paused as this frame starts
    assert host.graph.values(host.graph.instances["m1"])["playing"] is False
    run(host, 1.0)
    assert measures(host)["position"] == pytest.approx(0.5, abs=1e-3)
    host.apply_control_message("/lumensynth/m1/play", [])
    run(host, 1.2)
    assert measures(host)["position"] == pytest.approx(0.7, abs=1e-3)
    host.apply_control_message("/lumensynth/m1/stop", [])
    run(host, 1.3)
    assert measures(host)["position"] == 0.0 and not service(host).transport.playing
    host.apply_control_message("/lumensynth/m1/restart", [])
    run(host, 1.4)                                   # from the start, playing
    run(host, 1.5)
    assert measures(host)["position"] == pytest.approx(0.2, abs=1e-3)


def test_once_switches_playing_off_at_the_end(host, tmp_path):
    load(host, file=make_clip(str(tmp_path / "clip.avi")), loop="once")
    run(host, 0.0)
    opened(host)
    for t in (0.0, 0.5, 1.0, 1.5, 2.0, 2.5):
        run(host, t)
    assert host.graph.values(host.graph.instances["m1"])["playing"] is False
    assert measures(host)["remaining"] == 0


def test_scrub_jumps_and_sync_follows_the_master_clock(host, tmp_path):
    load(host, file=make_clip(str(tmp_path / "clip.avi")), playing=False)
    run(host, 0.0)
    opened(host)
    run(host, 0.0)
    host.apply_control_message("/lumensynth/m1/scrub", [0.75])
    run(host, 0.1)
    assert measures(host)["position"] == pytest.approx(1.5)
    host.apply_control_message("/lumensynth/m1/sync", [1])
    host.apply_control_message("/lumensynth/m1/beats", [8])
    run(host, 0.2)
    bpm = host.clock.bpm                             # 2 s of clip over 8 beats
    assert service(host).transport.rate == pytest.approx(2.0 * bpm / (60 * 8))


def test_a_falling_trigger_on_remaining_fires_a_trigger_once_a_pass(host, tmp_path):
    load(host, file=make_clip(str(tmp_path / "clip.avi")))
    run(host, 0.0)
    opened(host)
    host.apply_control_message("/lumensynth/measure/trigger/add", ["Media 1/remaining", "/lumensynth/m1/pause"])
    host.apply_control_message("/lumensynth/measure/trigger/set", [0, 0.5, 0.05, 1])
    assert host.patch()["measure_triggers"][0]["falls"] is True
    t = 0.0
    while t < 1.6:                                   # 1.5 s in, 0.5 s remain: it pauses itself
        t = round(t + 0.05, 2)
        run(host, t)
    assert host.graph.values(host.graph.instances["m1"])["playing"] is False
    assert measures(host)["remaining"] < 0.5


def test_an_audio_file_publishes_its_level_and_plays_out_at_its_rate(host, tmp_path):
    FakeStream.made.clear()
    load(host, file=make_wav(str(tmp_path / "tone.wav"), seconds=2.0))
    run(host, 0.0)
    opened(host)
    run(host, 0.0)
    run(host, 0.5)
    got = measures(host)
    assert got["total"] == pytest.approx(2.0) and got["level"] == pytest.approx(0.9, abs=0.005)    # -6 dBFS
    stream = FakeStream.made[-1]
    block = stream.pull()
    assert np.abs(block).max() == pytest.approx(0.5, abs=0.02)            # the tone, at volume 1
    host.apply_control_message("/lumensynth/m1/volume", [0])
    for t in (0.6, 1.0, 1.4):                        # volume glides down
        run(host, t)
    assert measures(host)["level"] == 0 and not stream.pull().any()


def test_a_missing_file_shows_nothing_and_says_why(host, tmp_path):
    load(host, file=str(tmp_path / "gone.avi"))
    run(host, 0.0)
    opened(host)
    run(host, 0.1)
    assert not host.read_output("m1").any()
    report = service(host).report()
    assert report["error"] == report["status"] == f"no such file: {tmp_path / 'gone.avi'}"
    assert not host.graph.errors
    assert "Media 1/remaining" in host.measured and not host.measured.measured("Media 1/remaining")


def test_renaming_the_instance_keeps_its_measurements_clocked():
    store = Measurements()
    store.offer("Media 1/remaining", "remaining", SECONDS, owner=object(), clocked=True)
    store.rename("Media 1", "Intro")
    store.publish({"Intro/remaining": 3.0})
    snap = store.take()
    assert snap.clocked("Intro/remaining") and snap.value("Intro/remaining") == 3.0


# ---------------------------------------------------------------- review fixes

def test_an_exr_still_is_linear_float_encoded_to_srgb(tmp_path):
    av = pytest.importorskip("av")
    path = str(tmp_path / "still.exr")
    linear = np.zeros((6, 8, 4), np.float32)
    linear[..., 0], linear[..., 1], linear[..., 2], linear[..., 3] = 1.0, 0.214, 0.0, 1.0   # 0.214 linear: sRGB 128
    with av.open(path, "w", format="image2") as c:
        s = c.add_stream("exr", rate=1)
        s.width, s.height, s.pix_fmt = 8, 6, "gbrapf32le"
        for p in s.encode(av.VideoFrame.from_ndarray(linear, format="gbrapf32le")):
            c.mux(p)
        for p in s.encode():
            c.mux(p)
    m = media.open_media(path, wait=True)
    assert m.error is None and m.kind == "still" and m.size == (8, 6)
    assert np.abs(m.frame(0)[3, 5].astype(int) - (255, 128, 0, 255)).max() <= 1


def test_stopping_a_player_while_its_file_opens_never_waits():
    m = media.Media("never opens")                   # not opened: ready is never set
    player = media.Player(m)
    start = time.monotonic()
    player.stop()
    assert time.monotonic() - start < 0.05
    player._thread.join(1.0)
    assert not player._thread.is_alive()


def test_audio_out_wraps_at_the_out_point_as_the_transport_does():
    m = media.Media("tone")
    m.samplerate, m.duration = 100, 1.0
    m.samples = np.arange(100, dtype=np.float32)[:, None]            # each sample is its own index
    out = media.AudioOut(m, FakeStream)
    out.BLOCK = 10
    stream = FakeStream.made[-1]
    stream.blocksize = 30
    out.follow(0.45, 1.0, True, 1.0, lo=0.2, hi=0.5, loop="loop")    # 45 .. 50, then from 20
    out._cursor = 45.0      # already there: from 0 the callback seeks to where the play head has got
    block = stream.pull()[:, 0]     # to since follow(), 45 plus the wall-clock time between (#715)
    assert list(block[:8]) == pytest.approx([45, 46, 47, 48, 49, 20, 21, 22], abs=1e-3)
    out.follow(0.45, 1.0, True, 1.0, lo=0.2, hi=0.5, loop="once")
    out._cursor = 45.0
    block = stream.pull()[:, 0]
    assert list(block[:5]) == pytest.approx([45, 46, 47, 48, 49]) and not block[6:].any()


def test_sequence_fps_reopens_only_a_folder(host, tmp_path):
    load(host, file=make_clip(str(tmp_path / "clip.avi")))
    run(host, 0.0)
    first = opened(host).media
    host.apply_control_message("/lumensynth/m1/sequence_fps", [12])
    run(host, 0.1)
    assert service(host).media is first              # a video keeps playing
    for n in (1, 2):
        Image.new("RGB", (2, 2)).save(tmp_path / f"f{n}.png")
    host.apply_control_message("/lumensynth/m1/file", [str(tmp_path)])
    run(host, 0.2)
    folder = opened(host).media
    run(host, 0.3)
    host.apply_control_message("/lumensynth/m1/sequence_fps", [24])
    run(host, 0.4)
    assert service(host).media is not folder and service(host).media.fps == 24


def test_switching_from_audio_to_a_still_withdraws_the_level(host, tmp_path):
    load(host, file=make_wav(str(tmp_path / "tone.wav")))
    run(host, 0.0)
    opened(host)
    run(host, 0.1)
    assert "level" in measures(host)
    Image.new("RGB", (2, 2)).save(tmp_path / "still.png")
    host.apply_control_message("/lumensynth/m1/file", [str(tmp_path / "still.png")])
    run(host, 0.2)
    opened(host)
    run(host, 0.3)
    measures(host)
    assert "Media 1/level" not in host.measured and "Media 1/total" in host.measured
    assert not any(o.name.startswith("None/") for o in host.measured.offers())


def test_following_the_show_it_plays_where_the_transport_says(host, tmp_path):
    """scoobiekw/MagicLumenSynth#327: with follow on, the play head is placed from the show's
    position each frame (from start_at), plays only while the show plays, and a locate lands
    exactly; its own play controls wait meanwhile."""
    load(host, file=make_clip(str(tmp_path / "clip.avi")), follow=True, start_at=10.0)
    run(host, 0.0)
    opened(host)
    run(host, 0.0)
    assert measures(host)["position"] == 0.0 and not service(host).transport.playing   # the show is paused
    run(host, 1.0)
    assert measures(host)["position"] == 0.0                     # host time moved; the show didn't
    host.apply_control_message("/lumensynth/transport/locate", [10.5])
    run(host, 1.1)
    assert measures(host)["position"] == pytest.approx(0.5)      # 0.5 s past start_at
    host.apply_control_message("/lumensynth/transport/play", [])
    run(host, 1.2)
    run(host, 1.5)                                               # the show: 10.5 + 0.4 s
    assert measures(host)["position"] == pytest.approx(0.9, abs=1e-3) and service(host).transport.playing
    assert until_shown(host, 1.5, 9)
    host.apply_control_message("/lumensynth/transport/locate", [13.25])   # 3.25 s into a 2 s loop
    run(host, 1.5)
    assert measures(host)["position"] == pytest.approx(1.25, abs=1e-3)
    host.apply_control_message("/lumensynth/m1/pause", [])       # its own controls wait
    run(host, 1.75)
    assert measures(host)["position"] == pytest.approx(1.5, abs=1e-3)
    host.apply_control_message("/lumensynth/transport/locate", [5.0])     # before start_at: at its start
    run(host, 1.75)
    assert measures(host)["position"] == 0.0


def test_following_with_once_it_holds_at_its_end(host, tmp_path):
    load(host, file=make_clip(str(tmp_path / "clip.avi")), follow=True, loop="once")
    run(host, 0.0)
    opened(host)
    host.apply_control_message("/lumensynth/transport/locate", [30.0])
    run(host, 0.0)
    assert measures(host)["remaining"] == 0 and measures(host)["position"] == pytest.approx(2.0)


def test_transport_place_is_where_playing_from_the_start_would_be():
    t = Transport(2.0)
    t.loop = "ping_pong"
    t.place(3.5)                    # out to 2.0, back 1.5: at 0.5, heading back
    assert t.position == pytest.approx(0.5) and t.heading() == -1 and not t.playing
    t.place(-1.0)                   # before its start: at it
    assert t.position == 0.0


# ---------------------------------------------------------------- holding its picture (#702)

def turns(host):
    """(passes run, frames held) of m1 so far."""
    status = host.status()
    return status["runs"].get("m1", 0), status["holds"].get("m1", 0)


def test_a_still_image_draws_once_then_holds(host, tmp_path):
    if SOFTWARE_RENDERER.search(host.renderer):     # MagicLumenSynth#713
        pytest.skip("on software GL the still's first draw has read red 0, and held it (#713)")
    Image.new("RGB", (16, 8), (200, 0, 0)).save(tmp_path / "still.png")
    load(host, file=str(tmp_path / "still.png"))
    run(host, 0.0)
    opened(host)
    deadline = time.monotonic() + 5
    while host.read_output("m1")[0, 0, 3] == 0 and time.monotonic() < deadline:
        run(host, 0.0)
    ran, held = turns(host)
    for n in range(1, 6):
        run(host, n / 10)
    assert turns(host) == (ran, held + 5)
    assert srgb_encode(host.read_output("m1")[0, 0, 0]) == pytest.approx(200, abs=1)


def test_a_paused_clip_holds_and_a_playing_one_draws_only_its_new_frames(host, tmp_path):
    load(host, file=make_clip(str(tmp_path / "clip.avi")), playing=False)
    run(host, 0.0)
    opened(host)
    assert until_shown(host, 0.0, 0)
    ran, held = turns(host)
    for n in range(1, 6):
        run(host, n / 10)
    assert turns(host) == (ran, held + 5)           # paused: held
    host.apply_control_message("/lumensynth/m1/play", [])
    t = 0.5
    for _ in range(25):                             # half a second at 50 frames a second: 5 of the clip's
        t += 0.02
        run(host, t)
        time.sleep(0.005)                           # (its frames decode on a thread of their own)
    drew, kept = (a - b for a, b in zip(turns(host), (ran, held + 5)))
    assert 1 <= drew <= 8 and drew + kept == 25
    assert until_shown(host, t, 5)                  # 0.5 s of play: what it holds is frame 5
