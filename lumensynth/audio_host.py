"""The Audio In module's service ("services": ["audio_in"]; scoobiekw/MagicLumenSynth#384): one
audio device of its own, analysed by an AudioIn (audio.py), as Measurements and as pictures.

- **The device**: its `device` parameter names it as the page lists it (device_labels): an
  input by its name, an output device (what it plays) by its name and OUTPUT_MARK. SETTINGS, as
  it comes, takes the device chosen in the Audio settings (Graph.audio_settings, the app's), so a
  new Audio In hears what the host does; "" is none. Two Audio Ins may listen to two devices.
- **Channels**: it captures in stereo, and all below is the left channel's (audio.py). A host
  service that needs both reads them from its AudioIn, `audio.read_stereo(n)`.
- **Measurements**: "<instance name>/level", "low", "mid" and "high", 0..1 on audio.py's fixed
  -60..0 dBFS scale with no automatic gain, peak since the last take, offered under the
  instance's name (again under a new one when it is renamed) while it captures, and its
  waveform as "<name>/wave" (publish_samples; MilkDrop presets follow it: milkdrop_host.py).
  The band edges are its parameters `edge_1` .. `edge_4` (Hz), kept in order (sorted), and
  `trim` (dB) is added before the scale, as in the Audio settings.
- **Pictures**: each frame it runs, the pass draws (audio_in.frag) Bands (red low, green mid,
  blue high, alpha level, the peak since its last frame), Spectrum (audio.SPECTRUM_BINS
  magnitudes across, every row the same) and Wave (the latest audio.WAVE_SAMPLES samples across,
  0.5 silence; one channel, the left: every row the same), each as the canvas's size, from the
  textures it uploads once a frame (run again in the same frame, graph.read, it binds what it
  uploaded). Sets
    sampler2D audio_spectrum   SPECTRUM_BINS x 1, R32F
    sampler2D audio_wave       WAVE_SAMPLES x 1, R32F
    vec4 audio_bands           low, mid, high, level
  A hosted shader's audio input (ISF `audio`/`audioFFT`, a Shadertoy audio channel) wired from
  one of its outputs reads its own layout from native(): shader_host.py. An FFGL plugin's FFT
  buffer wired from one reads buffer(): every bin of the window (audio.FULL_BINS), or the Wave
  wired from Wave, and the device's rate (ffgl_host.py).
- It captures whether it runs or idles (its Measurements keep coming for Followers); only the
  upload waits until it runs. A device that wouldn't open, or stopped, is tried again every
  RETRY seconds. A live edit hands its capture on (take_over), so the device never reopens (the
  new graph's warm-up opens nothing); release closes it. An Audio In named "audio" offers its
  Measurements as "audio (Audio In)/level", ... (prefix), clear of the Audio settings' own.

`stream_factory`, `query` and `outputs` (class attributes) stand in for sounddevice and
soundcard in tests, as AudioIn's do.
"""
import time

import moderngl
import numpy as np

from . import audio

SETTINGS = "settings"           # the device parameter's value: the Audio settings' device
OUTPUT_MARK = " (what it plays)"
EDGES = ("edge_1", "edge_2", "edge_3", "edge_4")
LIST_FOR = 5.0                  # s a device list is kept before it is asked again
LAYOUTS = ("spectrum", "wave", "shadertoy")
RETRY = 2.0                     # s between tries to open a device that wouldn't open or stopped
_listed = {"at": None, "devices": []}


def label(device):
    """A devices() entry as the device parameter names it."""
    return device["name"] + (OUTPUT_MARK if device["kind"] == "output" else "")


def device_labels(query=None, outputs=None):
    """The devices an Audio In can listen to, as its device parameter names them: inputs first,
    each once (the best host API's), then output devices. Kept LIST_FOR seconds: listing asks
    PortAudio and WASAPI, too slow for every page update."""
    now = time.monotonic()
    if query is not None or outputs is not None or _listed["at"] is None or now - _listed["at"] > LIST_FOR:
        devices = audio.devices(query, outputs)
        if query is None and outputs is None:
            _listed.update(at=now, devices=devices)
    else:
        devices = _listed["devices"]
    out = []
    for d in devices:
        if label(d) not in out:
            out.append(label(d))
    return out


def wanted(value, settings):
    """The AudioIn settings ({"device", "api", "kind"}) for a device parameter's value: SETTINGS
    -> the Audio settings' device (`settings`: a callable giving them, or None), "" -> none."""
    value = str(value).strip()
    if value == SETTINGS:
        s = settings() if settings is not None else None
        if not s:
            return {"device": "", "api": "", "kind": "input"}
        return {"device": s.get("device", ""), "api": s.get("api", ""), "kind": s.get("kind", "input")}
    if value.endswith(OUTPUT_MARK):
        return {"device": value[:-len(OUTPUT_MARK)], "api": "", "kind": "output"}
    return {"device": value, "api": "", "kind": "input"}


def prefix(name):
    """What an Audio In called `name` names its Measurements with: its name, unless that is
    "audio", the Audio settings' own (audio/level, ...), which it would collide with."""
    return name if name != "audio" else "audio (Audio In)"


def edges(params):
    """The four band edges (Hz), in order."""
    return sorted(float(params[e]) for e in EDGES)


class AudioInService:
    watched = False
    stream_factory = None       # stand-ins for tests (audio.AudioIn's); None: sounddevice's
    query = None
    outputs = None

    def __init__(self, graph):
        self.graph = graph
        self.audio = None           # its AudioIn, made on its first frame
        self.name = None            # the instance name its Measurements are under
        self.applied = None         # the AudioIn settings last configured
        self.textures = {}          # "spectrum", "wave", "shadertoy" -> its texture
        self.bands = (0.0, 0.0, 0.0, 0.0)
        self.full = self.wave = None    # this frame's whole spectrum and wave, for FFGL (buffer)
        self.frame = None           # the graph frame its textures were uploaded on
        self._retry_at = None       # when to try a device again that wouldn't open or stopped
        self._held = None           # (graph frame, (values, spectrum)) idle() took that frame
        self._handed = False

    # ---------------------------------------------------------------- each frame
    def _tick(self, inst, params):
        if self.audio is None:
            self.audio = audio.AudioIn(self.graph.measurements, stream_factory=self.stream_factory, query=self.query,
                                       outputs=self.outputs, prefix=prefix(inst.name), group=inst.name)
            self.name = inst.name
        elif inst.name != self.name:
            self.audio.rename(prefix(inst.name), inst.name)
            self.name = inst.name
        want = {**wanted(params["device"], getattr(self.graph, "audio_settings", None)),
                "trim": float(params["trim"]), "edges": edges(params)}
        now = time.monotonic()
        retry = self.audio.error is not None and want["device"] and (self._retry_at is None or now >= self._retry_at)
        if want != self.applied or retry:   # a change, or now and then while it won't open: opening lists the devices
            self.applied = want
            self.audio.configure(want)
            self._retry_at = now + RETRY if self.audio.error is not None else None

    def _texture(self, key, size):
        tex = self.textures.get(key)
        if tex is None:
            tex = self.textures[key] = self.graph.ctx.texture(size, 1, dtype="f4")
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            tex.repeat_x = tex.repeat_y = False
        return tex

    def _upload(self):
        if self.audio is None:              # the warm-up: silence
            values = dict.fromkeys(audio.MEASURES, 0.0)
            spectrum, wave = np.zeros(audio.FULL_BINS), np.full(audio.WAVE_SAMPLES, 0.5)
        else:
            values, spectrum, wave = self.audio.take_frame()
            if self._held is not None and self._held[0] == self.graph.frame:   # idle this frame, then read
                held_values, held_spectrum = self._held[1]
                values = {k: max(v, held_values[k]) for k, v in values.items()}
                spectrum = np.maximum(spectrum, held_spectrum)
        self.bands = (values["low"], values["mid"], values["high"], values["level"])
        self.full = np.ascontiguousarray(spectrum, np.float32)
        self.wave = wave = np.ascontiguousarray(wave, np.float32)
        spectrum = self.full[:audio.SPECTRUM_BINS]
        self._texture("spectrum", (len(spectrum), 1)).write(spectrum.tobytes())
        self._texture("wave", (len(wave), 1)).write(wave.tobytes())
        rows = np.zeros((2, audio.SPECTRUM_BINS), np.float32)     # Shadertoy's: row 0 the spectrum, row 1 the wave
        rows[0, :len(spectrum)] = spectrum[:audio.SPECTRUM_BINS]
        rows[1] = np.interp(np.linspace(0, len(wave) - 1, audio.SPECTRUM_BINS), np.arange(len(wave)), wave)
        self._texture("shadertoy", (audio.SPECTRUM_BINS, 2)).write(rows.tobytes())
        self.frame = self.graph.frame

    def uniforms(self, params, unit):
        inst = self._owner()
        if self.graph.on_air or self.audio is not None:
            self._tick(inst, params)        # not in a live edit's warm-up: take_over hands it the capture
        if self.frame != self.graph.frame or "spectrum" not in self.textures:
            self._upload()                  # run again in the same frame (graph.read): as it was
        self.textures["spectrum"].use(unit)
        self.textures["wave"].use(unit + 1)
        return {"audio_spectrum": unit, "audio_wave": unit + 1, "audio_bands": self.bands}

    def native(self, layout):
        """The texture a hosted shader's audio input reads (shader_host.py), as this frame's
        pictures: "spectrum" (ISF audioFFT: SPECTRUM_BINS x 1), "wave" (ISF audio: WAVE_SAMPLES x 1,
        one row: the left channel) or "shadertoy" (512 x 2: row 0 the spectrum, row 1 the wave); None before
        its first frame. R32F: a shader reads its red."""
        return self.textures.get(layout)

    def buffer(self, layout):
        """(values, sample rate) for an FFGL plugin's FFT buffer (ffgl_host.py), this frame's:
        "spectrum" every bin of the window (audio.FULL_BINS, 0 Hz to half the rate, 0..1 as the
        Spectrum), "wave" the Wave's samples (0..1, 0.5 silence); None before its first frame.
        The rate is None while no device is open."""
        if self.full is None:
            return None
        rate = self.audio.samplerate if self.audio is not None and self.audio.capturing else None
        return (self.wave if layout == "wave" else self.full), rate

    def _owner(self):
        return next(i for i in self.graph.instances.values() if self in i.services)

    def port_uniforms(self, inst, params, unit, index):
        return {}

    def after(self, inst, params, on_air):
        pass

    def holds_history(self, params):
        return False

    def idle(self, inst):
        self._tick(inst, self.graph.values(inst))
        values, spectrum, _ = self.audio.take_frame()   # so the first frame on air shows now, not the idle stretch's peak
        self._held = (self.graph.frame, (values, spectrum))     # unless it is read this frame (graph.read)

    def reset(self):
        pass

    def take_over(self, old):
        """A live edit: carry on with the old service's capture and Measurements (its warm-up
        opened nothing: uniforms)."""
        if self.audio is not None and self.audio is not old.audio:
            self.audio.close()
        self.audio, self.name, self.applied, self._retry_at = old.audio, old.name, old.applied, old._retry_at
        old._handed = True

    def report(self):
        """{"receiving", "source", "via" (its rate), "error"} for the page, as a source module's."""
        if self.audio is None:
            return None
        s = self.audio.status()
        capturing = s["capturing"]
        error = s["error"]
        if capturing is None and error is None and not (self.applied or {}).get("device"):
            error = "no device: choose one here, or one in the Audio settings"
        return {"receiving": capturing is not None, "error": error,
                "source": label(capturing) if capturing else (self.applied or {}).get("device", ""),
                "via": f"{s['samplerate']:g} Hz" if s["samplerate"] else None}

    def release(self):
        if not self._handed and self.audio is not None:
            self.audio.close()
        for tex in self.textures.values():
            tex.release()
        self.textures = {}
