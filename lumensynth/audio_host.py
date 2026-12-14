"""The Audio In module's service ("services": ["audio_in"]; scoobiekw/MagicLumenSynth#384): one
audio device of its own, analysed by an AudioIn (audio.py), as Measurements and as pictures.

- **The device**: its `device` parameter names it as the page lists it (device_labels): an
  input by its name, an output device (what it plays) by its name and OUTPUT_MARK. SETTINGS, as
  it comes, takes the device chosen in the Audio settings (Graph.audio_settings, the app's), so a
  new Audio In hears what the host does; "" is none. Two Audio Ins may listen to two devices.
- **Measurements**: "<instance name>/level", "low", "mid" and "high", 0..1 on audio.py's fixed
  -60..0 dBFS scale with no automatic gain, peak since the last take, offered under the
  instance's name (again under a new one when it is renamed) while it captures, and its
  waveform as "<name>/wave" (publish_samples; MilkDrop presets follow it: milkdrop_host.py).
  The band edges are its parameters `edge_1` .. `edge_4` (Hz), kept in order (sorted), and
  `trim` (dB) is added before the scale, as in the Audio settings.
- **Pictures**: each frame it runs, the pass draws (audio_in.frag) Bands (red low, green mid,
  blue high, alpha level, the peak since its last frame), Spectrum (audio.SPECTRUM_BINS
  magnitudes across, every row the same) and Wave (the latest audio.WAVE_SAMPLES samples across,
  0.5 silence; mono, so one channel: every row the same), each as the canvas's size, from the
  textures it uploads once a frame (run again in the same frame, graph.read, it binds what it
  uploaded). Sets
    sampler2D audio_spectrum   SPECTRUM_BINS x 1, R32F
    sampler2D audio_wave       WAVE_SAMPLES x 1, R32F
    vec4 audio_bands           low, mid, high, level
  A hosted shader's audio input (ISF `audio`/`audioFFT`, a Shadertoy audio channel) wired from
  one of its outputs reads its own layout from native(): shader_host.py.
- It captures whether it runs or idles (its Measurements keep coming for Followers); only the
  upload waits until it runs. A live edit hands its capture on (take_over), so the device never
  reopens; release closes it.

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
        self.frame = None           # the graph frame its textures were uploaded on
        self._handed = False

    # ---------------------------------------------------------------- each frame
    def _tick(self, inst, params):
        if self.audio is None:
            self.audio = audio.AudioIn(self.graph.measurements, stream_factory=self.stream_factory, query=self.query,
                                       outputs=self.outputs, prefix=inst.name, group=inst.name)
            self.name = inst.name
        elif inst.name != self.name:
            self.audio.rename(inst.name, inst.name)
            self.name = inst.name
        want = {**wanted(params["device"], getattr(self.graph, "audio_settings", None)),
                "trim": float(params["trim"]), "edges": edges(params)}
        if want != self.applied:            # only on a change: opening lists the devices
            self.applied = want
            self.audio.configure(want)

    def _texture(self, key, size):
        tex = self.textures.get(key)
        if tex is None:
            tex = self.textures[key] = self.graph.ctx.texture(size, 1, dtype="f4")
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            tex.repeat_x = tex.repeat_y = False
        return tex

    def _upload(self):
        values, spectrum, wave = self.audio.take_frame()
        self.bands = (values["low"], values["mid"], values["high"], values["level"])
        spectrum = np.ascontiguousarray(spectrum, np.float32)
        wave = np.ascontiguousarray(wave, np.float32)
        self._texture("spectrum", (len(spectrum), 1)).write(spectrum.tobytes())
        self._texture("wave", (len(wave), 1)).write(wave.tobytes())
        rows = np.zeros((2, audio.SPECTRUM_BINS), np.float32)     # Shadertoy's: row 0 the spectrum, row 1 the wave
        rows[0, :len(spectrum)] = spectrum[:audio.SPECTRUM_BINS]
        rows[1] = np.interp(np.linspace(0, len(wave) - 1, audio.SPECTRUM_BINS), np.arange(len(wave)), wave)
        self._texture("shadertoy", (audio.SPECTRUM_BINS, 2)).write(rows.tobytes())
        self.frame = self.graph.frame

    def uniforms(self, params, unit):
        inst = self._owner()
        self._tick(inst, params)
        if self.frame != self.graph.frame or "spectrum" not in self.textures:
            self._upload()                  # run again in the same frame (graph.read): as it was
        self.textures["spectrum"].use(unit)
        self.textures["wave"].use(unit + 1)
        return {"audio_spectrum": unit, "audio_wave": unit + 1, "audio_bands": self.bands}

    def native(self, layout):
        """The texture a hosted shader's audio input reads (shader_host.py), as this frame's
        pictures: "spectrum" (ISF audioFFT: SPECTRUM_BINS x 1), "wave" (ISF audio: WAVE_SAMPLES x 1,
        one row: mono) or "shadertoy" (512 x 2: row 0 the spectrum, row 1 the wave); None before
        its first frame. R32F: a shader reads its red."""
        return self.textures.get(layout)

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

    def reset(self):
        pass

    def take_over(self, old):
        """A live edit: carry on with the old service's capture and Measurements."""
        self.audio, self.name, self.applied = old.audio, old.name, old.applied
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
