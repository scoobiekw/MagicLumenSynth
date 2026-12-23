"""The Audio In module through the headless Host (scoobiekw/MagicLumenSynth#384): a device of its
own (a stand-in stream: no audio device in CI), its Measurements under its instance's name, the
Bands, Spectrum and Wave pictures, two at once on two devices, the Settings device as the
default, and the raw sample tap."""
import json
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
from lumensynth import audio  # noqa: E402
from lumensynth import audio_host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth.audio import HOP  # noqa: E402
from lumensynth.audio import SPECTRUM_BINS  # noqa: E402
from lumensynth.audio import WINDOW  # noqa: E402
from lumensynth.audio_host import AudioInService  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.shader_host import set_uniform  # noqa: E402

W, H = 64, 8
RATE = 48000.0
DEVICES = [{"name": "Mic", "hostapi": 0, "max_input_channels": 1, "max_output_channels": 0, "default_samplerate": RATE},
           {"name": "Line", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": RATE}]
APIS = [{"name": "Windows WASAPI"}]
OUTPUTS = [{"name": "Speakers", "channels": 2}]


def sine(freq, n, amplitude=1.0, start=0):
    return amplitude * np.sin(2 * np.pi * freq * (np.arange(n) + start) / RATE)


class StandIn:
    def __init__(self, device, rate, channels, callback, finished):
        self.device, self.rate, self.channels = device, rate, channels
        self.callback, self.finished = callback, finished

    def start(self):
        pass

    def stop(self):
        pass

    def close(self):
        self.finished()

    def feed(self, mono):
        self.send(np.repeat(np.asarray(mono, np.float32)[:, None], self.channels, axis=1))

    def send(self, x):
        """Samples a channel each: (frames, channels)."""
        for at in range(0, len(x), HOP):
            part = np.ascontiguousarray(x[at:at + HOP])
            self.callback(part, len(part), None, None)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def streams(monkeypatch):
    """{device name: its stand-in stream}, as Audio Ins open them."""
    opened = {}

    def open_(device, rate, channels, callback, finished):
        opened[device["name"]] = StandIn(device, rate, channels, callback, finished)
        return opened[device["name"]]
    monkeypatch.setattr(AudioInService, "stream_factory", staticmethod(open_))
    monkeypatch.setattr(AudioInService, "query", (lambda: DEVICES, lambda: APIS))
    monkeypatch.setattr(AudioInService, "outputs", staticmethod(lambda: OUTPUTS))
    return opened


def service(host, iid):
    return next(s for s in host.graph.instances[iid].services if isinstance(s, AudioInService))


def settle(host, iid, timeout=5.0):
    """Wait until the instance's analysis has caught up with every whole hop fed."""
    a = service(host, iid).audio
    end = time.monotonic() + timeout
    while a._written - a.analysed >= HOP:
        assert time.monotonic() < end, "the analysis thread didn't catch up"
        time.sleep(0.005)


def patch(*instances, wires=()):
    return {"format": 3, "instances": list(instances), "wires": list(wires)}


def audio_in(iid, device, **params):
    return {"id": iid, "module": "audio_in", "params": {"device": device, **params}}


def test_audio_in_is_a_source_with_bands_spectrum_and_wave_and_four_ordered_edges(ctx):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        m = host.registry.get("audio_in")
        assert [p.id for p in m.outputs] == ["bands", "spectrum", "wave"]
        assert [m.parameter(e).default for e in audio_host.EDGES] == list(audio.DEFAULT_EDGES)
    assert audio_host.edges({"edge_1": 4000, "edge_2": 20, "edge_3": 16000, "edge_4": 250}) == [20, 250, 4000, 16000]


def test_its_measurements_come_under_its_name_and_bands_draws_them(ctx, streams):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch(audio_in("mic_in", "Mic")))
        host.run_frame()
        streams["Mic"].feed(sine(100, WINDOW * 4))          # a full-scale 100 Hz sine: low
        settle(host, "mic_in")
        host.set_time(0.1)
        host.run_frame()
        measured = host.measured
        assert measured.value("mic_in/low") > 0.95 and measured.value("mic_in/level") > 0.95
        assert measured.value("mic_in/high") == 0
        assert "audio/low" not in measured                  # the Settings audio is its own
        bands = host.read_output("mic_in", "bands")
        r, g, b, a = bands[0, 0]
        assert r > 0.95 and b == 0 and a > 0.95 and np.allclose(bands, bands[0, 0])


def test_spectrum_and_wave_draw_the_bins_and_samples_across(ctx, streams):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch(audio_in("a1", "Mic")))
        host.run_frame()
        freq = 4 * RATE / WINDOW * 64                       # bin 256: the middle of the spectrum
        streams["Mic"].feed(sine(freq, WINDOW * 4, 0.5))
        settle(host, "a1")
        host.run_frame()
        spectrum = host.read_output("a1", "spectrum")
        assert np.allclose(spectrum, spectrum[:1])           # every row the same
        row = spectrum[0, :, 0]
        assert abs(row.argmax() - W // 2) <= 1 and row[:W // 4].max() < 0.3     # a column shows one bin of 8
        bins = np.frombuffer(service(host, "a1").native("spectrum").read(), np.float32)
        assert len(bins) == SPECTRUM_BINS and bins.argmax() == 256 and bins[256] > 0.85   # -6 dBFS: 0.9, less the Hann window's spread
        wave = np.frombuffer(service(host, "a1").native("wave").read(), np.float32)   # 8 samples a cycle
        assert np.allclose(wave[-8:], 0.5 + 0.25 * np.sin(2 * np.pi * (np.arange(8) + WINDOW * 4 - 8) / 8), atol=1e-4)
        picture = host.read_output("a1", "wave")            # a column shows one sample of 8: the same phase
        expected = wave[((np.arange(W) + 0.5) / W * len(wave)).astype(int)]
        assert np.allclose(picture[..., 0], expected[None, :], atol=1e-6) and np.allclose(picture[..., 3], 1)
        native = service(host, "a1").native("shadertoy")
        assert native.size == (SPECTRUM_BINS, 2)


def test_its_pictures_and_what_shaders_and_plugins_read_are_the_left_channels(ctx, streams):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch(audio_in("a1", "Line")))
        host.run_frame()
        tone, silence = sine(6000, WINDOW * 2).astype(np.float32), np.zeros(WINDOW * 2, np.float32)

        def heard(left, right, t):
            """(the Bands' level, the loudest bin, the wave's swing) an FFGL buffer and a shader get."""
            streams["Line"].send(np.stack([left, right], axis=1))
            settle(host, "a1")
            host.set_time(t)
            host.run_frame()
            level = host.read_output("a1", "bands")[0, 0, 3]
            s = service(host, "a1")
            spectrum, wave = s.buffer("spectrum")[0], s.buffer("wave")[0]
            native = np.frombuffer(s.native("shadertoy").read(), np.float32).reshape(2, -1)
            assert np.allclose(native[0], spectrum[:SPECTRUM_BINS]) and np.isclose(np.ptp(native[1]), np.ptp(wave))
            return level, spectrum.max(), np.ptp(wave)
        assert heard(silence, tone, 0.1) == (0, 0, 0)               # only on the right: nothing
        level, loudest, swing = heard(tone, silence, 0.2)           # only on the left: all of it
        assert level > 0.95 and loudest > 0.95 and swing > 0.95


def test_two_audio_ins_on_two_devices_run_at_once_each_with_its_own_measurements(ctx, streams):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch(audio_in("low_one", "Mic"), audio_in("high_one", "Line")))
        host.run_frame()
        for start in (0, WINDOW * 4):           # the second take, past the tones' onsets
            streams["Mic"].feed(sine(100, WINDOW * 4, start=start))
            streams["Line"].feed(sine(6000, WINDOW * 4, start=start))
            settle(host, "low_one")
            settle(host, "high_one")
            host.set_time(0.1 + start / RATE)
            host.run_frame()
        m = host.measured
        assert m.value("low_one/low") > 0.95 and m.value("low_one/high") == 0
        assert m.value("high_one/high") > 0.95 and m.value("high_one/low") == 0


def test_the_settings_device_is_the_default_and_an_output_device_can_be_chosen(ctx, streams):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.audio_settings = lambda: {"device": "Line", "api": "Windows WASAPI", "kind": "input"}
        host.load_patch(patch({"id": "a1", "module": "audio_in"},
                              audio_in("a2", "Speakers" + audio_host.OUTPUT_MARK)))
        host.run_frame()
        assert set(streams) == {"Line", "Speakers"}
        assert streams["Speakers"].device["kind"] == "output"
        assert service(host, "a1").report()["source"] == "Line"
    assert audio_host.device_labels((lambda: DEVICES, lambda: APIS), lambda: OUTPUTS) == \
        ["Mic", "Line", "Speakers" + audio_host.OUTPUT_MARK]


def test_renaming_moves_its_measurements_and_a_live_edit_keeps_the_device_open(ctx, streams):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch(audio_in("a1", "Mic")))
        host.run_frame()
        first = streams["Mic"]
        host.apply_edits([{"op": "rename", "id": "a1", "name": "Drums"}])
        host.run_frame()
        streams["Mic"].feed(sine(100, WINDOW * 4))
        settle(host, "a1")
        host.set_time(0.1)
        host.run_frame()
        assert host.measured.value("Drums/low") > 0.95 and "a1/low" not in host.measured
        host.apply_control_message("/lumensynth/a1/edge_2", [2000.0])     # no reopening
        host.run_frame()
        assert streams["Mic"] is first


def test_the_raw_tap_reads_the_latest_samples_and_calls_subscribers_with_each_hop(ctx, streams):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch(audio_in("a1", "Mic")))
        host.run_frame()
        tap = service(host, "a1").audio
        got = []
        unsubscribe = tap.subscribe(lambda samples, rate: got.append((samples, rate)))
        x = np.arange(WINDOW * 2, dtype=np.float32) / (WINDOW * 4)
        streams["Mic"].feed(x)
        settle(host, "a1")
        assert tap.samplerate == RATE
        assert np.allclose(tap.read(100), x[-100:]) and len(tap.read(10 ** 9)) == len(x)
        assert len(got) == len(x) // HOP and np.allclose(np.concatenate([g[0] for g in got]), x)
        assert got[0][1] == RATE
        unsubscribe()
        streams["Mic"].feed(x[:HOP])
        settle(host, "a1")
        assert len(got) == len(x) // HOP


# ---------------------------------------------------------------- shaders that expect audio

ISF_AUDIO = """/*{"INPUTS": [{"NAME": "fft", "TYPE": "audioFFT"}, {"NAME": "sound", "TYPE": "audio"}]}*/
void main() {
    vec2 at = isf_FragNormCoord;
    gl_FragColor = vec4(IMG_NORM_PIXEL(fft, vec2(at.x, 0.5)).r, IMG_NORM_PIXEL(sound, vec2(at.x, 0.5)).r,
                        IMG_SIZE(fft).x / 1024.0, 1.0);
}
"""

SHADERTOY_AUDIO = {"Shader": {"info": {"name": "Hears"}, "renderpass": [{
    "type": "image", "name": "Image", "outputs": [], "inputs": [{"channel": 0, "ctype": "music", "id": 1}],
    "code": ("void mainImage(out vec4 c, in vec2 p) {\n"
             "    float x = p.x / iResolution.x;\n"
             "    c = vec4(texture(iChannel0, vec2(x, 0.25)).x, texture(iChannel0, vec2(x, 0.75)).x,\n"
             "             iChannelResolution[0].y / 4.0, 1.0);\n}\n")}]}}


def srgb_decoded(picture):
    """A shader module's output as the shader wrote it: sRGB-encoded (it is opaque here)."""
    c = np.clip(picture[..., :3], 0, None)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def swings(host, streams, iid):
    """A 375 Hz tone: 4 cycles across the wave's 512 samples, about 0.5 (green, as the shaders draw it)."""
    streams["Mic"].feed(sine(375, WINDOW, 0.5))
    settle(host, "a1")
    host.run_frame()
    wave = srgb_decoded(host.read_output(iid))[0, :, 1]
    assert wave.max() > 0.7 and wave.min() < 0.3 and abs(np.median(wave) - 0.5) < 0.15


def test_an_isf_shader_with_audiofft_and_audio_inputs_shows_the_sound_wired_from_audio_in(ctx, streams, tmp_path):
    (tmp_path / "Hears.fs").write_text(ISF_AUDIO)
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR], shader_dirs=[str(tmp_path)]) as host:
        m = host.registry.get("isf_hears")
        assert m.inputs[0].name == "fft (Spectrum)" and "needs" not in dict(m.about)
        host.load_patch(patch(audio_in("a1", "Mic"), {"id": "fx", "module": "isf_hears"},
                              wires=[{"from": ["a1", "spectrum"], "to": ["fx", "fft"]},
                                     {"from": ["a1", "wave"], "to": ["fx", "sound"]}]))
        host.run_frame()
        silent = srgb_decoded(host.read_output("fx"))
        assert np.allclose(silent[..., 0], 0, atol=0.01) and np.allclose(silent[..., 1], 0.5, atol=0.01)
        assert np.allclose(silent[..., 2], 0.5, atol=0.01)          # 512 bins: IMG_SIZE is the layout's
        freq = 4 * RATE / WINDOW * 64                               # bin 256: halfway across
        streams["Mic"].feed(sine(freq, WINDOW * 4, 0.5))
        settle(host, "a1")
        host.run_frame()
        out = srgb_decoded(host.read_output("fx"))
        fft = out[0, :, 0]
        assert abs(fft.argmax() - W // 2) <= 1 and fft.max() > 0.3 and fft[:W // 4].max() < 0.05     # linear: between bins
        swings(host, streams, "fx")


def test_a_shadertoy_audio_channel_reads_512_by_2_spectrum_over_wave_from_audio_in(ctx, streams, tmp_path):
    (tmp_path / "hears.json").write_text(json.dumps(SHADERTOY_AUDIO))
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR], shader_dirs=[str(tmp_path)]) as host:
        m = host.registry.get("shadertoy_hears")
        assert [p.id for p in m.inputs] == ["iChannel0"] and m.inputs[0].name == "iChannel0 (audio)"
        assert "needs" not in dict(m.about)
        host.load_patch(patch(audio_in("a1", "Mic"), {"id": "toy", "module": "shadertoy_hears"},
                              wires=[{"from": ["a1", "bands"], "to": ["toy", "iChannel0"]}]))
        host.run_frame()
        streams["Mic"].feed(sine(4 * RATE / WINDOW * 64, WINDOW * 4, 0.5))
        settle(host, "a1")
        host.run_frame()
        out = srgb_decoded(host.read_output("toy"))
        assert np.allclose(out[..., 2], 0.5, atol=0.01)              # iChannelResolution: 512 x 2
        assert abs(out[0, :, 0].argmax() - W // 2) <= 1 and out[0, :, 0].max() > 0.3
        swings(host, streams, "toy")


def test_an_audio_input_wired_from_another_picture_reads_its_red_resampled(ctx, streams, tmp_path):
    (tmp_path / "Hears.fs").write_text(ISF_AUDIO)
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR], shader_dirs=[str(tmp_path)]) as host:
        host.load_patch(patch(audio_in("a1", "Mic"), {"id": "fx", "module": "isf_hears"}, {"id": "fx2", "module": "isf_hears"},
                              wires=[{"from": ["a1", "spectrum"], "to": ["fx", "fft"]},
                                     {"from": ["fx", "picture"], "to": ["fx2", "fft"]}]))
        host.run_frame()                        # opens the device (a load's warm-up opens nothing)
        streams["Mic"].feed(sine(4 * RATE / WINDOW * 64, WINDOW * 4, 0.5))
        settle(host, "a1")
        host.run_frame()
        first = srgb_decoded(host.read_output("fx"))[0, :, 0]
        through = host.read_output("fx2")
        assert np.allclose(srgb_decoded(through)[0, :, 2], 0.5, atol=0.01)      # still 512 bins
        assert abs(srgb_decoded(through)[0, :, 0].argmax() - first.argmax()) <= 1


# ---------------------------------------------------------------- MilkDrop and NestDrop presets

EARS = "[preset00]\nfDecay=0\nper_frame_1=q1 = bass;\n"


def test_a_milkdrop_preset_follows_its_chosen_audio_in_else_the_first_else_the_settings(ctx, streams, tmp_path):
    (tmp_path / "Ears.milk").write_text(EARS)
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR], shader_dirs=[str(tmp_path)]) as host:
        host.load_patch(patch({"id": "md", "module": "milkdrop_ears"}))
        host.run_frame()
        milk = host.service("md", "milkdrop")
        assert milk.listens_to(host.graph.values(host.graph.instances["md"])) == "audio"    # as before Audio In
        host.load_patch(patch(audio_in("a1", "Mic"), audio_in("a2", "Line"),
                              {"id": "md", "module": "milkdrop_ears", "params": {"audio_in": "a2"}},
                              {"id": "md2", "module": "milkdrop_ears"}))
        host.run_frame()
        values = host.graph.values
        assert host.service("md", "milkdrop").listens_to(values(host.graph.instances["md"])) == "a2"
        assert host.service("md2", "milkdrop").listens_to(values(host.graph.instances["md2"])) == "a1"
        for start in range(0, 40):              # quiet, then a kick on Line only: md hears it, md2 doesn't
            loud = start == 39
            streams["Mic"].feed(sine(100, HOP * 2, 0.01, start * HOP * 2))
            streams["Line"].feed(sine(100, HOP * 2, 1.0 if loud else 0.01, start * HOP * 2))
            settle(host, "a1")
            settle(host, "a2")
            host.set_time(start / 30)
            host.run_frame()
            host.read_output("md")              # off air: each runs when read
            host.read_output("md2")
        assert host.service("md", "milkdrop").frame_vars["bass"] > 2.0
        assert host.service("md2", "milkdrop").frame_vars["bass"] == pytest.approx(1.0, abs=0.2)


def test_the_bundled_audio_in_patch_hears_a_tone_in_its_audio_rings_and_moves_its_grid(ctx, streams):
    with Host((W * 2, H * 8), ctx=ctx) as host:
        host.audio_settings = lambda: {"device": "Mic", "api": "", "kind": "input"}
        host.load_patch(bundled.read("Audio In: sound into light"))
        host.run_frame()
        quiet = host.read_output("rings").copy()
        for start in range(8):
            streams["Mic"].feed(sine(110, WINDOW, 0.7, start * WINDOW))
            settle(host, "audio")
            host.set_time(0.5 + start / 30)
            host.run_frame()
        assert host.measured.value("Audio In/low") > 0.8
        assert not np.allclose(host.read_output("rings"), quiet, atol=0.02)
        assert host.graph.instances["grid"].values.now()["zoom"] != 1.0     # its Follower moved it


# ---------------------------------------------------------------- review fixes

def test_a_live_edit_opens_the_device_no_second_time(ctx, streams, monkeypatch):
    opened = []
    factory = AudioInService.stream_factory
    monkeypatch.setattr(AudioInService, "stream_factory",
                        staticmethod(lambda *a: opened.append(a[0]["name"]) or factory(*a)))
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch(audio_in("a1", "Mic")))
        host.run_frame()
        assert host.apply_control_message("/lumensynth/instance/add", ["audio_in", "a2"])
        host.run_frame()
        host.run_frame()
        assert opened.count("Mic") == 1 and service(host, "a1").audio is not None
        streams["Mic"].feed(sine(100, WINDOW * 4))
        settle(host, "a1")
        host.set_time(0.1)
        host.run_frame()
        assert host.measured.value("a1/low") > 0.95


def test_a_device_that_wasnt_there_opens_when_it_comes(ctx, streams, monkeypatch):
    listed = [DEVICES[0]]
    monkeypatch.setattr(AudioInService, "query", (lambda: listed, lambda: APIS))
    monkeypatch.setattr(audio_host, "RETRY", 0.0)
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch(audio_in("a1", "Line")))
        host.run_frame()
        assert "Line" not in streams and "no audio input" in service(host, "a1").report()["error"]
        listed.append(DEVICES[1])                   # plugged in
        host.run_frame()
        assert "Line" in streams and service(host, "a1").report()["receiving"]


def test_an_audio_in_named_audio_keeps_clear_of_the_audio_settings_measurements(ctx, streams):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR]) as host:
        host.load_patch(patch({**audio_in("a1", "Mic"), "name": "audio"}))
        host.run_frame()
        streams["Mic"].feed(sine(100, WINDOW * 4))
        settle(host, "a1")
        host.set_time(0.1)
        host.run_frame()
        assert host.measured.value("audio (Audio In)/low") > 0.95 and "audio/low" not in host.measured


def test_a_per_channel_array_the_driver_trimmed_still_takes_its_values(ctx):
    """Mesa keeps iChannelResolution only up to the last item a shader reads: an array of one."""
    vertex = "#version 330\nvoid main() { gl_Position = vec4(0.0); }"
    prog = ctx.program(vertex_shader=vertex, fragment_shader=(
        "#version 330\nuniform vec3 iChannelResolution[1];\nuniform float iChannelTime[2];\nout vec4 c;\n"
        "void main() { c = vec4(iChannelResolution[0].y + iChannelTime[1]); }"))
    set_uniform(prog, "iChannelResolution", [(512.0, 2.0, 1.0)] + [(0.0, 0.0, 0.0)] * 3)
    set_uniform(prog, "iChannelTime", [1.0, 2.0, 3.0, 4.0])
    assert prog["iChannelResolution"].value == (512.0, 2.0, 1.0) and prog["iChannelTime"].value == [1.0, 2.0]
    prog.release()
