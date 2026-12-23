"""Audio in (docs/modulation-sources.md, section 3; MagicLumenSynth#123, #124): the analysis as a
pure function on synthetic buffers, the capture fed by a stand-in stream (no audio device in CI),
output devices read through a stand-in for soundcard's WASAPI loopback, the Audio settings and
pane, and a real device where there is one."""
import os
import sys
import threading
import time
import tracemalloc

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import audio  # noqa: E402
from lumensynth import layout  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.audio import HOP  # noqa: E402
from lumensynth.audio import RING  # noqa: E402
from lumensynth.audio import WINDOW  # noqa: E402
from lumensynth.audio import AudioIn  # noqa: E402
from lumensynth.audio import analyse  # noqa: E402
from lumensynth.measurements import Measurements  # noqa: E402

RATE = 48000


def sine(freq, amplitude=1.0, n=WINDOW, rate=RATE, start=0):
    return amplitude * np.sin(2 * np.pi * freq * (np.arange(n) + start) / rate)


# --- the analysis, a pure function

def test_a_low_sine_lights_low_not_high_and_a_high_one_high_not_low():
    low, high = analyse(sine(100), RATE), analyse(sine(6000), RATE)
    assert low["low"] > 0.95 and low["high"] == 0 and low["mid"] < 0.2
    assert high["high"] > 0.95 and high["low"] == 0 and high["mid"] < 0.2
    assert analyse(sine(1000), RATE)["mid"] > 0.95


def test_moved_band_edges_move_what_lights():
    moved = analyse(sine(1000), RATE, [20, 2000, 4000, 16000])     # 1 kHz is now in low
    assert moved["low"] > 0.95 and moved["mid"] < 0.2
    up = analyse(sine(6000), RATE, [20, 250, 8000, 16000])   # 6 kHz is now in mid
    assert up["mid"] > 0.95 and up["high"] < 0.5


def test_silence_reads_0_and_a_full_scale_sine_reads_1():
    assert analyse(np.zeros(WINDOW), RATE) == {"level": 0, "low": 0, "mid": 0, "high": 0}
    full = analyse(sine(1000), RATE)
    assert full["level"] == pytest.approx(1, abs=1e-3) and full["mid"] == pytest.approx(1, abs=1e-3)


def test_the_scale_is_fixed_at_minus_60_to_0_dbfs_with_no_automatic_gain():
    assert analyse(sine(1000, 0.1), RATE)["level"] == pytest.approx(2 / 3, abs=1e-3)       # -20 dBFS
    assert analyse(sine(1000, 0.001), RATE)["level"] == pytest.approx(0, abs=1e-3)       # -60 dBFS
    assert analyse(sine(1000, 0.0001), RATE)["level"] == 0                               # below: 0
    quiet = [analyse(sine(1000, 0.1), RATE)["level"] for _ in range(3)]
    assert quiet[0] == quiet[-1]                    # the same input reads the same: no gain rides it


def test_the_input_trim_adds_its_db():
    assert analyse(sine(1000, 0.1), RATE, trim_db=20)["level"] == pytest.approx(1, abs=1e-3)
    assert analyse(sine(1000, 0.1), RATE, trim_db=-20)["level"] == pytest.approx(1 / 3, abs=1e-3)
    assert analyse(sine(1000), RATE, trim_db=12)["level"] == 1          # never above 1


def test_a_band_above_the_nyquist_frequency_reads_0():
    assert analyse(sine(4000, rate=16000), 16000, [20, 250, 9000, 16000])["high"] == 0


# --- the capture and the analysis thread, fed by a stand-in stream

class StandIn:
    """What sounddevice's InputStream gives AudioIn: start, stop, close; blocks come from feed()."""

    def __init__(self, device, rate, channels, callback, finished):
        self.device, self.rate, self.channels = device, rate, channels
        self.callback, self.finished = callback, finished
        self.started = self.closed = False

    def start(self):
        self.started = True

    def stop(self):
        pass

    def close(self):
        self.closed = True
        self.finished()

    def feed(self, mono, block=HOP):
        """Send these samples (mono, put in every channel), `block` frames a callback."""
        self._send(np.repeat(np.asarray(mono, np.float32)[:, None], self.channels, axis=1), block)

    def feed_stereo(self, left, right, block=HOP):
        """Send these samples, a channel each."""
        self._send(np.stack([left, right], axis=1).astype(np.float32), block)

    def _send(self, x, block):
        for at in range(0, len(x), block):
            part = np.ascontiguousarray(x[at:at + block])
            self.callback(part, len(part), None, None)


DEVICES = [{"name": "Speakers", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
           {"name": "Voicemeeter Out B1", "hostapi": 1, "max_input_channels": 8, "max_output_channels": 0, "default_samplerate": 44100.0},
           {"name": "Voicemeeter Out B1", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000.0},
           {"name": "Mic", "hostapi": 1, "max_input_channels": 1, "max_output_channels": 0, "default_samplerate": 44100.0}]
APIS = [{"name": "Windows WASAPI"}, {"name": "MME"}]
QUERY = (lambda: DEVICES, lambda: APIS)
OUTPUTS = [{"name": "Speakers", "channels": 2}, {"name": "Voicemeeter Input", "channels": 8}]


class Rig:
    """An AudioIn on a stand-in stream: rig.audio, rig.store, rig.stream (the last opened)."""

    def __init__(self):
        self.store = Measurements()
        self.streams = []
        self.audio = AudioIn(self.store, stream_factory=self.open, query=QUERY, outputs=lambda: OUTPUTS)

    def open(self, *args):
        self.streams.append(StandIn(*args))
        return self.streams[-1]

    @property
    def stream(self):
        return self.streams[-1]

    def settle(self, timeout=5.0):
        """Wait until the analysis thread has analysed every whole hop fed."""
        end = time.monotonic() + timeout
        while self.audio._written - self.audio.analysed >= HOP:
            assert time.monotonic() < end, "the analysis thread didn't catch up"
            time.sleep(0.005)


@pytest.fixture
def rig():
    r = Rig()
    r.audio.configure({"device": "Voicemeeter Out B1", "api": "Windows WASAPI"})
    yield r
    r.audio.close()


def test_devices_list_inputs_best_host_api_first_then_output_devices():
    listed = audio.devices(QUERY, lambda: OUTPUTS)
    assert [(d["name"], d["api"], d["kind"]) for d in listed] == [
        ("Voicemeeter Out B1", "Windows WASAPI", "input"), ("Voicemeeter Out B1", "MME", "input"), ("Mic", "MME", "input"),
        ("Speakers", "Windows WASAPI", "output"), ("Voicemeeter Input", "Windows WASAPI", "output")]
    assert listed[3]["samplerate"] == 48000.0 and listed[3]["channels"] == 2     # its rate as PortAudio lists it
    assert listed[4]["samplerate"] == audio.LOOPBACK_RATE                         # one it doesn't list
    assert audio.find("Voicemeeter Out B1", "MME", listed) == 1
    assert audio.find("Voicemeeter Out B1", "", listed) == 0          # any API: the best
    assert audio.find("Speakers", "", listed) is None                  # an output isn't an input
    assert audio.find("Speakers", "", listed, "output") == 3
    assert audio.find("Mic", "", listed, "output") is None


def test_outputs_are_listed_without_sounddevice_and_inputs_without_outputs():
    def broken():
        raise RuntimeError("no WASAPI")
    assert [d["kind"] for d in audio.devices((lambda: [], lambda: []), lambda: OUTPUTS)] == ["output", "output"]
    assert [d["kind"] for d in audio.devices(QUERY, broken)] == ["input"] * 3


def test_an_output_device_is_captured_like_an_input():
    r = Rig()
    try:
        r.audio.configure({"device": "Speakers", "api": "Windows WASAPI", "kind": "output"})
        assert r.audio.error is None and r.stream.device["kind"] == "output" and r.stream.channels == 2
        assert r.audio.status()["capturing"] == {"name": "Speakers", "api": "Windows WASAPI", "kind": "output"}
        r.stream.feed(sine(6000, n=RATE // 8))
        r.settle()
        assert r.store.take().value("audio/high") > 0.95
        r.audio.configure({"device": "Speakers", "api": "Windows WASAPI", "kind": "input"})   # no such input
        assert "no audio input called 'Speakers'" in r.audio.error and r.streams[0].closed
        r.audio.configure({"device": "Gone", "api": "", "kind": "output"})
        assert "no output device called 'Gone'" in r.audio.error
    finally:
        r.audio.close()


def test_capturing_offers_the_four_measurements_as_peaks_and_stopping_withdraws_them(rig):
    offers = {o.name: o for o in rig.store.take().offers()}
    assert set(offers) == {"audio/level", "audio/low", "audio/mid", "audio/high"}
    assert all(o.peak and o.group == "Audio" and o.polarity == "unipolar" for o in offers.values())
    assert rig.stream.started and rig.stream.rate == 48000.0 and rig.stream.channels == 2
    assert rig.audio.status() == {"capturing": {"name": "Voicemeeter Out B1", "api": "Windows WASAPI", "kind": "input"},
                                  "samplerate": 48000.0, "error": None}
    rig.audio.configure({"device": ""})
    assert rig.stream.closed and not rig.store.take().offers() and rig.audio.status()["capturing"] is None


def test_a_stand_in_stream_feeds_blocks_to_the_analysis_thread(rig):
    rig.stream.feed(sine(100, n=RATE // 4), block=480)         # blocks that aren't a hop
    rig.settle()
    snap = rig.store.take()
    assert snap.value("audio/low") > 0.95 and snap.value("audio/level") > 0.95 and snap.value("audio/high") == 0
    meters = rig.audio.meters()
    assert meters["low"] > 0.95 and rig.audio.meters()["low"] == 0       # the pane's: the peak since it asked


LEVELS = ("audio/level", "audio/low", "audio/mid", "audio/high")


def test_a_sound_only_on_the_left_reads_its_full_level_and_one_only_on_the_right_nothing(rig):
    tone, silence = sine(1000, n=4 * WINDOW), np.zeros(4 * WINDOW)
    rig.stream.feed_stereo(silence, tone)
    rig.settle()
    snap = rig.store.take()
    assert [snap.value(name) for name in LEVELS] == [0, 0, 0, 0]
    assert not snap.samples("audio/wave").any()                # the waveform MilkDrop draws
    rig.stream.feed_stereo(tone, silence)
    rig.settle()
    snap = rig.store.take()
    assert snap.value("audio/level") == pytest.approx(1, abs=1e-3) and snap.value("audio/mid") > 0.95
    assert np.allclose(snap.samples("audio/wave"), tone[-WINDOW:])


def test_left_and_right_read_back_unmixed_and_in_order_across_the_rings_wrap(rig):
    n = RING + 5000                                            # the ring's end is inside the last 6000
    left, right = sine(440, n=n), sine(3000, 0.5, n=n)
    rig.stream.feed_stereo(left, right, block=1000)            # blocks that don't divide the ring
    both = rig.audio.read_stereo(6000)
    assert both.shape == (2, 6000)
    assert np.allclose(both[0], left[-6000:]) and np.allclose(both[1], right[-6000:])
    assert np.array_equal(rig.audio.read(6000), both[0])       # the mono tap: left
    assert rig.audio.read_stereo(10 ** 9).shape == (2, RING - HOP)


def test_a_mono_device_gives_the_same_sound_on_both_channels():
    r = Rig()
    try:
        assert r.audio.read_stereo(100).shape == (2, 0)        # nothing open: none
        r.audio.configure({"device": "Mic", "api": "MME"})
        assert r.stream.channels == 1
        tone = sine(440, n=1000)
        r.stream.feed(tone)
        left, right = r.audio.read_stereo(1000)
        assert np.allclose(left, tone) and np.array_equal(left, right)
    finally:
        r.audio.close()


def test_the_capture_allocates_no_buffer(rig):
    """Only NumPy views: far less than the block it is given, even over the ring's wrap."""
    rig.audio._stop.set()                                      # the analysis thread allocates
    rig.audio._thread.join()
    block = np.ones((1 << 16, 2), np.float32)
    rig.audio._written = RING - 100
    tracemalloc.start()
    try:
        rig.audio._callback(block, len(block), None, None)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 8192 and rig.audio._written == RING - 100 + len(block)


def test_the_peak_since_the_last_take_keeps_a_one_block_click(rig):
    rig.stream.feed(np.zeros(4 * WINDOW))
    rig.settle()
    rig.store.take()
    click = sine(6000, n=HOP)                                  # one full-scale block
    rig.stream.feed(np.concatenate([click, np.zeros(4 * WINDOW)]))
    rig.settle()
    snap = rig.store.take()                                    # long after: the latest reads silence
    assert snap.value("audio/level") > 0.8 and snap.value("audio/high") > 0.8
    assert rig.store.take().value("audio/level") == 0          # once taken, it starts again


def test_the_ring_wraps_and_a_lapped_analysis_goes_on_to_the_newest_window(rig):
    rig.audio._stop.set()                                      # hold the analysis back
    rig.audio._thread.join()
    rig.stream.feed(sine(6000, n=2 * RING), block=1000)
    assert rig.audio._written == 2 * RING
    rig.audio._start_analysis()
    rig.settle()
    assert rig.store.take().value("audio/high") > 0.95


def test_the_trim_and_edges_change_without_reopening_the_device(rig):
    rig.audio.configure({"trim": -20.0, "edges": [20, 80, 250, 16000]})
    assert len(rig.streams) == 1
    rig.stream.feed(sine(100, n=RATE // 8))
    rig.settle()
    snap = rig.store.take()
    assert snap.value("audio/mid") > 0.6 and snap.value("audio/level") == pytest.approx(2 / 3, abs=0.01)


def test_a_device_that_isnt_there_or_wont_open_says_why_and_offers_nothing():
    r = Rig()
    r.audio.configure({"device": "Gone", "api": ""})
    assert "Gone" in r.audio.error and not r.store.take().offers()

    def refuse(*args):
        raise RuntimeError("busy")
    r = Rig()
    r.audio._factory = refuse
    r.audio.configure({"device": "Mic", "api": "MME"})
    assert "busy" in r.audio.error and r.audio.status()["capturing"] is None and not r.store.take().offers()


def test_a_device_that_stops_says_so_and_choosing_it_again_reopens_it(rig):
    rig.stream.feed(sine(100, n=RATE // 8))
    rig.settle()
    rig.stream.finished()                     # unplugged
    assert "stopped" in rig.audio.error and rig.audio.status()["capturing"] is None
    assert "audio/level" not in rig.store.take()             # Followers read 0, not the last value
    rig.audio.configure({"device": "Voicemeeter Out B1", "api": "Windows WASAPI"})
    assert len(rig.streams) == 2 and rig.audio.error is None and "audio/level" in rig.store.take()


# --- LoopbackStream: soundcard's WASAPI loopback, here a stand-in

class StandInRecorder:
    """soundcard's loopback recorder: a context manager whose record() gives what has come in."""

    def __init__(self, card, samplerate, channels, blocksize):
        self.card, self.samplerate, self.channels, self.blocksize = card, samplerate, channels, blocksize

    def __enter__(self):
        self.card.entered.set()
        return self

    def __exit__(self, *exc):
        self.card.exited = True

    def record(self, numframes=None):
        if self.card.fail_reading:
            raise RuntimeError("Error 0x88890004")        # AUDCLNT_E_DEVICE_INVALIDATED: unplugged
        return np.tile(np.float32([0.5, -0.25])[:self.channels], (480, 1))       # left, right


class StandInMic:
    def __init__(self, card, name, isloopback):
        self.card, self.name, self.isloopback = card, name, isloopback

    def recorder(self, samplerate, channels, blocksize):
        if self.card.refuse:
            raise RuntimeError("Error 0x8889000a")        # AUDCLNT_E_DEVICE_IN_USE: held exclusively
        self.card.opened = StandInRecorder(self.card, samplerate, channels, blocksize)
        return self.card.opened


class StandInSoundcard:
    """The bit of soundcard LoopbackStream uses: all_microphones(include_loopback=True)."""

    def __init__(self, refuse=False, fail_reading=False):
        self.refuse, self.fail_reading = refuse, fail_reading
        self.entered, self.exited, self.opened = threading.Event(), False, None

    def all_microphones(self, include_loopback=False):
        assert include_loopback
        return [StandInMic(self, "Speakers", False), StandInMic(self, "Speakers", True)]


def loopback(card, name="Speakers"):
    got, finished = [], threading.Event()
    device = {"name": name, "api": audio.LOOPBACK_API, "kind": "output", "channels": 2, "samplerate": 48000.0}
    stream = audio.LoopbackStream(device, 48000.0, 2, lambda block, n, t, s: got.append((block, n)), finished.set,
                                  module=card)
    return stream, got, finished


def test_a_loopback_stream_opens_the_outputs_loopback_and_calls_back_with_blocks_once_started():
    card = StandInSoundcard()
    stream, got, finished = loopback(card)
    assert card.opened.samplerate == 48000 and card.opened.channels == 2
    assert card.opened.blocksize == int(48000 * audio.LOOPBACK_BUFFER)
    time.sleep(0.05)
    assert not got and not card.entered.is_set()           # nothing before start()
    stream.start()
    end = time.monotonic() + 3
    while len(got) < 3 and time.monotonic() < end:
        time.sleep(0.005)
    block, n = got[0]
    assert n == 480 and block.shape == (480, 2) and block.dtype == np.float32
    stream.stop()
    assert finished.is_set() and card.exited
    count = len(got)
    time.sleep(0.05)
    assert len(got) == count                                # nothing after stop()


def test_a_loopback_stream_on_a_device_thats_gone_or_held_raises_as_portaudio_would():
    with pytest.raises(RuntimeError, match="no output device called 'Gone'"):
        loopback(StandInSoundcard(), "Gone")
    with pytest.raises(RuntimeError, match="0x8889000a"):
        loopback(StandInSoundcard(refuse=True))


def test_a_loopback_stream_closed_unstarted_ends_without_finishing():
    card = StandInSoundcard()
    stream, got, finished = loopback(card)
    stream.close()
    assert not stream._thread.is_alive() and not finished.is_set() and not got


def test_an_output_device_that_goes_away_finishes_its_stream_and_audio_in_says_it_stopped():
    store = Measurements()
    card = StandInSoundcard(fail_reading=True)
    a = AudioIn(store, stream_factory=lambda *args: audio.LoopbackStream(*args, module=card),
                query=QUERY, outputs=lambda: OUTPUTS)
    try:
        a.configure({"device": "Speakers", "api": "Windows WASAPI", "kind": "output"})
        end = time.monotonic() + 3
        while a.error is None and time.monotonic() < end:
            time.sleep(0.005)
        assert "Speakers stopped" in a.error and a.status()["capturing"] is None
        assert "audio/level" not in store.take()
    finally:
        a.close()


def test_what_an_output_plays_reaches_audio_in_as_left_and_right():
    store = Measurements()
    card = StandInSoundcard()
    a = AudioIn(store, stream_factory=lambda *args: audio.LoopbackStream(*args, module=card),
                query=QUERY, outputs=lambda: OUTPUTS)
    try:
        a.configure({"device": "Speakers", "api": "Windows WASAPI", "kind": "output"})
        end = time.monotonic() + 3
        while a._written < WINDOW and time.monotonic() < end:
            time.sleep(0.005)
        left, right = a.read_stereo(WINDOW)
        assert len(left) == WINDOW and np.all(left == 0.5) and np.all(right == -0.25)
    finally:
        a.close()


# --- the Audio settings and pane

def test_the_audio_settings_are_checked_kept_and_read_back(tmp_path):
    assert settings.read_audio(str(tmp_path)) == settings.DEFAULT_AUDIO
    assert settings.DEFAULT_AUDIO["edges"] == [20.0, 250.0, 4000.0, 16000.0] and settings.DEFAULT_AUDIO["device"] == ""
    kept = settings.write_audio(str(tmp_path), {"device": " Voicemeeter Out B1 ", "api": "MME", "trim": "6", "edges": [30, 200, "5000", 15000]})
    assert kept == {"device": "Voicemeeter Out B1", "api": "MME", "kind": "input", "trim": 6.0,
                    "edges": [30.0, 200.0, 5000.0, 15000.0]}
    assert settings.read_audio(str(tmp_path)) == kept
    out = settings.write_audio(str(tmp_path), {"device": "Speakers", "api": "Windows WASAPI", "kind": "output"})
    assert out["kind"] == "output" and settings.read_audio(str(tmp_path)) == out
    assert settings.check_audio({"device": "", "kind": "output"})["kind"] == "input"     # no device: none to read


def test_audio_settings_kept_before_output_devices_read_as_an_input(tmp_path):
    (tmp_path / settings.AUDIO).write_text('{"device": "Mic", "api": "MME", "trim": 0, "edges": [20, 250, 4000, 16000]}')
    assert settings.read_audio(str(tmp_path))["kind"] == "input"


@pytest.mark.parametrize("bad", [
    {"trim": 30}, {"trim": "loud"}, {"trim": True}, {"edges": [20, 250, 4000]}, {"edges": [20, 4000, 250, 16000]},
    {"edges": [20, 250, 250, 16000]}, {"edges": [5, 250, 4000, 16000]}, {"edges": [20, 250, 4000, "nan"]},
    {"device": 3}, {"gain": 1}, {"device": "Speakers", "kind": "speaker"}, []])
def test_audio_settings_that_wont_do_are_refused_and_nothing_is_kept(tmp_path, bad):
    with pytest.raises(ValueError):
        settings.write_audio(str(tmp_path), bad)
    assert not (tmp_path / settings.AUDIO).exists()


def test_a_damaged_audio_file_reads_as_the_defaults(tmp_path):
    (tmp_path / settings.AUDIO).write_text("{not json")
    assert settings.read_audio(str(tmp_path)) == settings.DEFAULT_AUDIO


def test_the_audio_pane_starts_hidden_and_shows_from_the_window_menu():
    panes = layout.panes_for([])
    assert "audio" in panes and layout.PANE_NAMES["audio"] == "Audio"
    start = layout.default(panes)
    assert "audio" in layout.hidden(start)
    shown = layout.apply(start, {"op": "show", "pane": "audio"}, panes)
    assert "audio" not in layout.hidden(layout.normalize(shown, panes))


# --- a real device, where there is one

def test_a_real_output_device_is_read_through_wasapi_loopback():
    """What an output plays (#124), on Windows with soundcard: silence too (soundcard pads it), so
    any output that opens will do. Skips elsewhere, and where none opens (held exclusively)."""
    if audio._soundcard() is None:
        pytest.skip("no soundcard here (Windows only)")
    outputs = [d for d in audio.devices() if d["kind"] == "output"]
    if not outputs:
        pytest.skip("no output device here")
    store = Measurements()
    a = AudioIn(store)
    try:
        for d in outputs:
            a.configure({"device": d["name"], "api": d["api"], "kind": "output"})
            if not a.error:
                break
        else:
            pytest.skip(f"no output device would open: {a.error}")
        end = time.monotonic() + 3
        while a.analysed < HOP and time.monotonic() < end:
            time.sleep(0.01)
        assert a.analysed >= HOP and "audio/level" in store.take()
        assert a.status()["capturing"]["kind"] == "output"
    finally:
        a.close()


def test_a_real_input_device_captures():
    sd = audio._sounddevice()
    if sd is None:
        pytest.skip("no sounddevice (or PortAudio) here")
    listed = audio.devices()
    if not listed:
        pytest.skip("no audio input device here")
    store = Measurements()
    a = AudioIn(store)
    try:
        a.configure({"device": listed[0]["name"], "api": listed[0]["api"]})
        if a.error:
            pytest.skip(f"the input wouldn't open: {a.error}")
        end = time.monotonic() + 3
        while a.analysed < HOP and time.monotonic() < end:
            time.sleep(0.01)
        assert a.analysed >= HOP and "audio/level" in store.take()
    finally:
        a.close()
