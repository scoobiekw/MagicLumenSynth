"""Audio in (docs/modulation-sources.md, section 3; scoobiekw/MagicLumenSynth#123 and #124): an
input device captured with `sounddevice`, or on Windows what an output device plays (WASAPI
loopback, with `soundcard`), analysed into four Measurements a Follower can follow:

    audio/level   the RMS of the whole signal
    audio/low     the energy between the first two band edges (20..250 Hz as it comes)
    audio/mid     ... the second and third (250 Hz..4 kHz)
    audio/high    ... the third and fourth (4..16 kHz)

Each is 0..1 on a fixed scale of FLOOR_DB (-60) to 0 dBFS with no automatic gain, the sine
reference of AES17: a full-scale sine reads 0 dBFS, so 1 (its level, and the band it is in).
They are offered with peak=True (measurements.py), so a frame reads the largest value since the
last frame: a one-block click between two frames still moves a Follower.

    analyse(window, samplerate, edges, trim_db) -> {"level", "low", "mid", "high"}

is the analysis, a pure function of one window of WINDOW samples of one channel. The input is
captured in stereo, and the left channel is the one analysed: a sound only on the right leaves the
Measurements, the pictures and the waveform silent (scoobiekw/MagicLumenSynth#853). Each window is also
published as it is (audio/wave, Measurements.publish_samples): the waveform MilkDrop presets draw
(milkdrop_host.py). AudioIn runs it:

- **Capture.** The stream's callback runs on PortAudio's thread and never blocks: it copies
  each block's left and right straight into a preallocated ring buffer (a mono device's one channel
  into both), moves the count of samples written on and sets an event. No lock, no allocation
  beyond NumPy views.
- **Analysis.** A thread of its own waits on that event and analyses a window of WINDOW samples
  each HOP samples written (about 94 times a second at 48 kHz), publishing each result; a hop it
  fell behind on is still analysed, unless the ring has lapped it.

- **Output devices** (Windows): LoopbackStream reads WASAPI loopback with `soundcard` on a thread
  of its own and hands each block to the same callback. soundcard pads silence with zeros (an
  output playing nothing sends no packets), so the meters fall when the sound stops. On macOS a
  virtual device such as BlackHole, which the performer installs, is an input like any other.

**Audio In modules** (scoobiekw/MagicLumenSynth#384; audio_host.py) each run an AudioIn of their
own, its Measurements under the instance's name (`<name>/level`, ...: `prefix`). Each window also
gives the module's pictures (take_frame): the spectrum, SPECTRUM_BINS magnitudes on the same
fixed scale (the window's first bins: 0 .. about 12 kHz at 48 kHz, as Shadertoy's audio channel),
peak since the last take, and the latest WAVE_SAMPLES samples as 0..1 (0.5 silence). An FFGL
plugin's FFT buffer gets all the window's bins (FULL_BINS: 0 Hz to half the rate) on that scale.

**The raw sample tap**: the ring keeps the last RING samples (about 5 s at 48 kHz) of each channel, at
the device's rate (`samplerate`). read(n) gives the left channel's latest n, oldest first;
read_stereo(n) the left's and the right's together, from the same moments; subscribe(fn) calls
fn(samples, samplerate) on the analysis thread with each HOP of the left's new samples (a copy)
until the function it returns is called. Nothing in the graph reads it yet: it is there for features
such as audio embeddings (docs/modulation-sources.md, section 3).

`stream_factory`, `query` and `outputs` stand in for sounddevice and soundcard in tests (no audio
device in CI).
"""
import ctypes
import logging
import math
import sys
import threading
import time

import numpy as np

log = logging.getLogger(__name__)

WINDOW = 2048           # samples a window
HOP = 512               # samples between windows
RING = 1 << 18          # samples the ring keeps: about 5.5 s at 48 kHz (the raw tap reads it)
SPECTRUM_BINS = 512     # the spectrum's magnitudes: the window's first bins (Shadertoy's 512)
FULL_BINS = WINDOW // 2 + 1     # every bin of the window, 0 Hz to half the rate (an FFGL FFT buffer's)
WAVE_SAMPLES = 512      # the waveform picture's samples: the latest of the window
FLOOR_DB = -60.0        # reads 0; 0 dBFS reads 1
DEFAULT_EDGES = (20.0, 250.0, 4000.0, 16000.0)
BANDS = ("low", "mid", "high")
GROUP = "Audio"
MEASURES = {"level": "Level", "low": "Low", "mid": "Mid", "high": "High"}     # audio/<key>: its label
WAVE = "audio/wave"     # the latest window's samples (measurements.publish_samples), MilkDrop's waveform
_HANN = np.hanning(WINDOW).astype(np.float32)
_HANN_POWER = float(np.sum(_HANN.astype(np.float64) ** 2))
_TINY = 1e-12           # a power below this is silence (-120 dB)
# PortAudio's host APIs, best first for a device that several offer (the same device is listed
# once for each): WASAPI gives the full names and the device's own rate.
API_ORDER = ("Windows WASAPI", "Core Audio", "ALSA", "JACK Audio Connection Kit", "Windows DirectSound", "MME",
             "Windows WDM-KS")
KINDS = ("input", "output")     # a device's kind: an output gives what it plays (loopback)
LOOPBACK_API = "Windows WASAPI"  # the "api" of an output device: read through WASAPI loopback
LOOPBACK_RATE = 48000.0         # an output's rate when PortAudio doesn't list it (WASAPI converts)
LOOPBACK_BUFFER = 0.05          # s of sound WASAPI keeps for the loopback reader
LOOPBACK_PACE = 0.005           # s the loopback reader waits between reads: well inside the buffer


def measure_name(key):
    """A Measurement's name: audio/level, audio/low, ..."""
    return "audio/" + key


def to_unit(db):
    """dBFS on the fixed scale: FLOOR_DB and below -> 0, 0 dBFS and above -> 1."""
    return min(1.0, max(0.0, (db - FLOOR_DB) / -FLOOR_DB))


def _db(power):
    """A mean square as dBFS, sine-referenced (x2: a full-scale sine, mean square 1/2, is 0 dB)."""
    return -math.inf if power < _TINY else 10.0 * math.log10(2.0 * power)


def analyse(window, samplerate, edges=DEFAULT_EDGES, trim_db=0.0):
    """One window of one channel's samples (float, full scale ±1) -> {"level", "low", "mid", "high"},
    each 0..1 (to_unit) after adding the input trim (dB).

    level: the window's RMS. Each band: the power in its bins of the Hann-windowed rfft, from its
    lower edge up to (not including) its upper one, scaled by Parseval so a sine inside the band
    reads the same as the level of that sine. A band above the Nyquist frequency reads 0."""
    return _analyse(window, samplerate, edges, trim_db)[0]


def _analyse(window, samplerate, edges=DEFAULT_EDGES, trim_db=0.0, bins=0):
    """analyse()'s values, and the first `bins` bins' magnitudes on the same scale (each bin's
    power as a mean square: a sine between two bins reads a little under its level), or None."""
    x = np.asarray(window, dtype=np.float64)
    out = {"level": to_unit(_db(float(np.mean(x * x))) + trim_db)}
    spectrum = np.fft.rfft(x * _hann(len(x)))
    power = spectrum.real ** 2 + spectrum.imag ** 2
    freqs = np.fft.rfftfreq(len(x), 1.0 / samplerate)
    scale = 2.0 / (len(x) * _hann_power(len(x)))        # one-sided bins -> the mean square
    for name, lo, hi in zip(BANDS, edges[:-1], edges[1:]):
        band = float(np.sum(power[(freqs >= lo) & (freqs < hi)])) * scale
        out[name] = to_unit(_db(band) + trim_db)
    if not bins:
        return out, None
    p = np.zeros(bins)
    n = min(bins, len(power))
    p[:n] = power[:n] * scale
    db = 10.0 * np.log10(np.maximum(2.0 * p, _TINY)) + trim_db
    return out, np.clip((db - FLOOR_DB) / -FLOOR_DB, 0.0, 1.0).astype(np.float32)


def _hann(n):
    return _HANN if n == WINDOW else np.hanning(n)


def _hann_power(n):
    return _HANN_POWER if n == WINDOW else float(np.sum(np.hanning(n) ** 2))


# ---------------------------------------------------------------- devices

def _sounddevice():
    """The sounddevice module, or None where it (or PortAudio) isn't there."""
    try:
        import sounddevice
    except (ImportError, OSError):
        return None
    return sounddevice


def devices(query=None, outputs=None):
    """The devices audio can come from, best first: [{"name", "api", "kind", "channels",
    "samplerate"}]. Inputs first ("kind": "input"), each host API's in API_ORDER (a device several
    APIs offer is listed once for each); then the output devices ("kind": "output", "what it
    plays"), on Windows only, read through WASAPI loopback ("api": LOOPBACK_API).

    query: (query_devices, query_hostapis), sounddevice's; outputs: a callable giving [{"name",
    "channels"}], the outputs loopback can read (loopback_outputs). Either is [] where its library
    isn't there."""
    found, apis = [], []
    if query is None:
        sd = _sounddevice()
        query = (sd.query_devices, sd.query_hostapis) if sd is not None else None
    if query is not None:
        try:
            found, apis = query[0](), query[1]()
        except Exception as e:                   # PortAudio couldn't list them
            log.warning("audio: can't list the devices: %s", e)
    rank = {name: n for n, name in enumerate(API_ORDER)}
    inputs, rates = [], {}
    for index, d in enumerate(found):
        api = apis[d["hostapi"]]["name"]
        if api == LOOPBACK_API and d.get("max_output_channels", 0) >= 1:
            rates.setdefault(d["name"], float(d["default_samplerate"]))   # an output's own rate
        if d["max_input_channels"] < 1:
            continue
        inputs.append((rank.get(api, len(API_ORDER)), index, {
            "name": d["name"], "api": api, "kind": "input", "channels": int(d["max_input_channels"]),
            "samplerate": float(d["default_samplerate"])}))
    listed = [d for _, _, d in sorted(inputs, key=lambda t: t[:2])]
    try:
        heard = (outputs or loopback_outputs)()
    except Exception as e:                       # WASAPI couldn't list them
        log.warning("audio: can't list the output devices: %s", e)
        heard = []
    for d in heard:
        listed.append({"name": d["name"], "api": LOOPBACK_API, "kind": "output", "channels": int(d["channels"]),
                       "samplerate": rates.get(d["name"], LOOPBACK_RATE)})
    return listed


def find(name, api, listed, kind="input"):
    """The index in `listed` (devices()) of the device of that kind called `name` under `api`
    (any API when "", the best first), or None."""
    for n, d in enumerate(listed):
        if d["kind"] == kind and d["name"] == name and (not api or d["api"] == api):
            return n
    return None


def _open_stream(device, samplerate, channels, callback, finished):
    """A sounddevice input stream on an input (name and API, found again in PortAudio's list: its
    index changes as devices come and go), or a LoopbackStream on an output."""
    if device["kind"] == "output":
        return LoopbackStream(device, samplerate, channels, callback, finished)
    sd = _sounddevice()
    if sd is None:
        raise RuntimeError("audio in needs sounddevice (pip install sounddevice)")
    for index, d in enumerate(sd.query_devices()):
        if (d["name"] == device["name"] and sd.query_hostapis(d["hostapi"])["name"] == device["api"]
                and d["max_input_channels"] >= 1):
            return sd.InputStream(device=index, samplerate=samplerate, channels=channels, dtype="float32",
                                  latency="low", callback=callback, finished_callback=finished)
    raise RuntimeError(f"no input called {device['name']!r} ({device['api']})")


# ---------------------------------------------------------------- output devices: WASAPI loopback

_soundcard_module = None
_soundcard_tried = False
_soundcard_lock = threading.Lock()


def _soundcard():
    """The soundcard module on Windows, or None (elsewhere, or where it isn't installed).

    soundcard enters COM's multithreaded apartment when it is imported and raises if its thread is
    already in one (it takes S_FALSE for an error), so it is imported once, on a thread of its own
    that has done nothing with COM yet."""
    global _soundcard_module, _soundcard_tried
    if sys.platform != "win32":
        return None
    with _soundcard_lock:
        if not _soundcard_tried:
            _soundcard_tried = True

            def load():
                global _soundcard_module
                try:
                    import soundcard
                    from soundcard import mediafoundation
                except Exception as e:           # not installed, or WASAPI isn't there
                    log.info("audio: no output devices (soundcard): %s", e)
                    return
                # Its COM setup belonged to this thread, which ends now: never undone on another
                # (its __del__ would CoUninitialize whichever thread tears the module down).
                mediafoundation._com.com_loaded = False
                _soundcard_module = soundcard
            t = threading.Thread(target=load, name="audio-soundcard-import", daemon=True)
            t.start()
            t.join()
        return _soundcard_module


class _Mta:
    """`with _Mta():` this thread in COM's multithreaded apartment while inside (soundcard's calls
    need it; a thread soundcard wasn't imported on isn't in it)."""

    def __enter__(self):
        self._hr = ctypes.windll.ole32.CoInitializeEx(None, 0)     # COINIT_MULTITHREADED
        return self

    def __exit__(self, *exc):
        if self._hr >= 0:                        # S_OK or S_FALSE: one CoUninitialize each
            ctypes.windll.ole32.CoUninitialize()


def _on_mta_thread(fn):
    """fn() run on a thread of its own in COM's multithreaded apartment: its result, or its error."""
    out = {}

    def run():
        try:
            with _Mta():
                out["value"] = fn()
        except Exception as e:
            out["error"] = e
    t = threading.Thread(target=run, name="audio-wasapi", daemon=True)
    t.start()
    t.join()
    if "error" in out:
        raise out["error"]
    return out["value"]


def loopback_outputs():
    """The output devices WASAPI loopback can read: [{"name", "channels"}], [] off Windows or
    without soundcard."""
    sc = _soundcard()
    if sc is None:
        return []
    return _on_mta_thread(lambda: [{"name": s.name, "channels": s.channels} for s in sc.all_speakers()])


class LoopbackStream:
    """What an output device plays, as a stream like sounddevice's InputStream: start(), stop()
    and close(), calling callback(indata, frames, time, status) with float32 (frames, channels)
    blocks, and finished() once it ends after starting (stopped, or the device went away).

    A thread of its own, in COM's multithreaded apartment, opens the loopback recorder (so the
    constructor raises, as PortAudio would, for a device that is gone or held exclusively by
    another program), then reads whatever has come in every LOOPBACK_PACE until stopped.
    `module` stands in for soundcard in tests."""

    def __init__(self, device, samplerate, channels, callback, finished, module=None):
        self._sc = module or _soundcard()
        if self._sc is None:
            raise RuntimeError("what an output device plays needs soundcard on Windows (pip install soundcard)")
        self.device, self.samplerate, self.channels = device, samplerate, channels
        self._callback, self._finished = callback, finished
        self._go, self._stop, self._opened = threading.Event(), threading.Event(), threading.Event()
        self._error = None
        self._thread = threading.Thread(target=self._run, name="audio-loopback", daemon=True)
        self._thread.start()
        self._opened.wait(10)
        if self._error is not None:
            self._thread.join(timeout=2)
            raise self._error
        if not self._opened.is_set():
            self._stop.set()
            raise RuntimeError("WASAPI didn't open it in time")

    def _recorder(self):
        for mic in self._sc.all_microphones(include_loopback=True):
            if mic.isloopback and mic.name == self.device["name"]:
                return mic.recorder(samplerate=int(self.samplerate), channels=self.channels,
                                    blocksize=int(self.samplerate * LOOPBACK_BUFFER))
        raise RuntimeError(f"no output device called {self.device['name']!r}")

    def _run(self):
        with _Mta() if sys.platform == "win32" else _NoCom():
            try:
                recorder = self._recorder()
            except Exception as e:               # gone, or held exclusively by another program
                self._error = e
                self._opened.set()
                return
            self._opened.set()
            while not self._go.wait(0.1):
                if self._stop.is_set():          # closed unstarted, or opened too late
                    del recorder                 # releases its audio client now
                    return
            try:
                with recorder as r:
                    while not self._stop.is_set():
                        block = r.record(numframes=None)
                        if len(block):
                            self._callback(block, len(block), None, None)
                        time.sleep(LOOPBACK_PACE)
            except Exception as e:               # the device went away (or failed to stop)
                if not self._stop.is_set():
                    log.warning("audio: %s stopped: %s", self.device["name"], e)
            self._finished()

    def start(self):
        self._go.set()

    def stop(self):
        self._stop.set()
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=2)

    def close(self):
        self.stop()


class _NoCom:
    """`with _NoCom():` nothing: LoopbackStream's thread off Windows (its tests run everywhere)."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ---------------------------------------------------------------- capture and analysis

class AudioIn:
    """Audio in from one device, an input or what an output plays, as the Audio settings say
    (settings.check_audio):
    configure() opens the device (or none: "device" empty) and offers the four Measurements to
    `store` while it captures; the trim and band edges change without reopening it.

    stream_factory(device, samplerate, channels, callback, finished) -> a stream with start(),
    stop() and close() (sounddevice's InputStream), calling callback(indata, frames, time, status)
    with float32 blocks (frames, channels); query: (query_devices, query_hostapis) and outputs (a
    callable giving [{"name", "channels"}]) for devices(). prefix: what its Measurements' names
    start with ("audio": audio/level, ...; an Audio In module's: its instance name), offered in
    `group` (GROUP when None)."""

    def __init__(self, store, stream_factory=None, query=None, outputs=None, prefix="audio", group=None):
        self.store = store
        self.prefix, self.group = prefix, group
        self._factory = stream_factory or _open_stream
        self._query = query
        self._outputs = outputs
        self.settings = {"device": "", "api": "", "kind": "input", "trim": 0.0, "edges": list(DEFAULT_EDGES)}
        self.error = None
        self.device = None                       # the device captured from: a devices() entry
        self.samplerate = None
        self._stream = None
        self._ring = np.zeros((2, RING), np.float32)     # the left channel, the right
        self._written = 0                        # samples the callback has written (ever)
        self.analysed = 0                        # where the last window analysed ends (tests wait on it)
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._closing = False
        self._stopped = False                    # the device stopped by itself (unplugged)
        self._lock = threading.RLock()           # configure, close and status, from any HTTP thread
        self._meter_lock = threading.Lock()
        self._meters = dict.fromkeys(MEASURES, 0.0)     # the peak since the page last read them
        self._params = (DEFAULT_EDGES, 0.0)      # (edges, trim): the analysis thread reads them whole
        self._frame = dict.fromkeys(MEASURES, 0.0)      # the peak since the module last took them
        self._spectrum = np.zeros(FULL_BINS, np.float32)        # ... and the spectrum's
        self._wave = np.full(WAVE_SAMPLES, 0.5, np.float32)     # the latest samples, 0..1
        self._subscribers = []                   # the raw tap's: fn(samples, samplerate)

    def _name(self, key):
        return f"{self.prefix}/{key}"

    def _offer(self):
        for key, label in MEASURES.items():
            self.store.offer(self._name(key), label, "unipolar", group=self.group or GROUP, peak=True, owner=self)

    def rename(self, prefix, group=None):
        """Its Measurements under `prefix` from now on (offered under it first, so a Follower never
        finds them missing, then withdrawn under the old one)."""
        with self._lock:
            old = [self._name(k) for k in MEASURES] + [self._name("wave")]
            self.prefix, self.group = prefix, group
            if self._stream is not None and not self._stopped:
                self._offer()
            if old != [self._name(k) for k in MEASURES] + [self._name("wave")]:
                self.store.withdraw(self, old)

    def devices(self):
        return devices(self._query, self._outputs)

    def configure(self, settings):
        """Capture as `settings` say (keys left out keep their values)."""
        with self._lock:
            self._configure(settings)

    def _configure(self, settings):
        before = self.settings
        self.settings = {**before, **settings}
        s = self.settings
        self._params = (tuple(float(e) for e in s["edges"]), float(s["trim"]))
        same = (s["device"], s["api"], s["kind"]) == (before["device"], before["api"], before["kind"])
        if same and (self._stream is not None or not s["device"]) and self.error is None:
            return                                   # only the trim or edges changed
        self._close_stream()
        self.error = None
        if not s["device"]:
            return
        listed = self.devices()
        n = find(s["device"], s["api"], listed, s["kind"])
        if n is None:
            what = "output device" if s["kind"] == "output" else "audio input"
            self.error = f"no {what} called {s['device']!r}" + (f" ({s['api']})" if s["api"] else "")
            log.warning("%s", self.error)
            return
        device = listed[n]
        rate, channels = device["samplerate"] or 48000.0, min(2, device["channels"])
        try:
            stream = self._factory(device, rate, channels, self._callback, self._finished)
        except Exception as e:                       # PortAudio couldn't open it
            self.error = f"can't open {device['name']}: {e}"
            log.warning("%s", self.error)
            return
        self._ring[:] = 0
        self._written = self.analysed = 0
        self._ready.clear()
        self.device, self.samplerate, self._stream = device, rate, stream
        self._closing = self._stopped = False
        self._start_analysis()
        self._offer()
        try:
            stream.start()
        except Exception as e:
            self.error = f"can't start {device['name']}: {e}"
            log.warning("%s", self.error)
            self._close_stream()

    # the capture: PortAudio's thread
    def _callback(self, indata, frames, time, status):
        """A block in: its left and right straight into the ring (one channel into both). Never blocks,
        never allocates a buffer."""
        at = self._written % RING
        left, right = self._ring
        while frames:
            n = min(frames, RING - at)
            block = indata[:n]
            left[at:at + n] = block[:, 0]
            right[at:at + n] = block[:, 1 if block.shape[1] > 1 else 0]
            indata, frames, at = indata[n:], frames - n, (at + n) % RING
            self._written += n
        self._ready.set()

    def _finished(self):
        """The stream ended (PortAudio's thread). Unless closed here, the device stopped: its
        Measurements leave (Followers read 0, not the last value) until it is chosen again."""
        if not self._closing:
            device = self.device
            self._stopped = True
            self.error = f"{device['name'] if device else 'the audio device'} stopped"
            log.warning("audio: %s", self.error)
            self.store.withdraw(self)

    # the analysis thread
    def _start_analysis(self):
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(self._stop, self.samplerate), name="audio-analysis",
                                        daemon=True)
        self._thread.start()

    def _run(self, stop, rate):
        done = 0                                     # the end of the last window analysed
        left = self._ring[0]                         # the channel analysed
        window = np.empty(WINDOW, np.float32)        # (the ring starts silent: the first is padded)
        while not stop.is_set():
            if not self._ready.wait(0.2):
                continue
            self._ready.clear()
            while not stop.is_set() and self._written - done >= HOP:
                written = self._written
                if written - done > RING - WINDOW:   # lapped: on to the newest window
                    done = written - HOP
                done += HOP
                start = (done - WINDOW) % RING
                n = min(WINDOW, RING - start)
                window[:n] = left[start:start + n]
                window[n:] = left[:WINDOW - n]
                edges, trim = self._params
                try:
                    got, spectrum = _analyse(window, rate, edges, trim, FULL_BINS)
                except Exception:                    # never stops the thread
                    log.exception("audio: the analysis")
                    continue
                prefix = self.prefix
                self.store.publish({f"{prefix}/{k}": v for k, v in got.items()})
                self.store.publish_samples(f"{prefix}/wave", window, owner=self)
                with self._meter_lock:
                    for k, v in got.items():
                        self._meters[k] = max(self._meters[k], v)
                        self._frame[k] = max(self._frame[k], v)
                    np.maximum(self._spectrum, spectrum, out=self._spectrum)
                    self._wave = window[-WAVE_SAMPLES:] * 0.5 + 0.5
                for fn in list(self._subscribers):
                    try:
                        fn(window[-HOP:].copy(), rate)
                    except Exception:                # a subscriber's fault never stops the thread
                        log.exception("audio: a raw tap subscriber")
                self.analysed = done

    def meters(self):
        """The four values for the Audio pane's meters, each the peak since the last call."""
        with self._meter_lock:
            out, self._meters = self._meters, dict.fromkeys(MEASURES, 0.0)
        return out

    def take_frame(self):
        """For an Audio In module's frame: ({"level", "low", "mid", "high"}, spectrum, wave), the
        values and the spectrum (FULL_BINS, 0..1: its first SPECTRUM_BINS are the module's
        Spectrum, all of it an FFGL FFT buffer's) each the peak since the last take, the wave the
        latest WAVE_SAMPLES samples as 0..1 (0.5 silence)."""
        with self._meter_lock:
            values, self._frame = self._frame, dict.fromkeys(MEASURES, 0.0)
            spectrum, self._spectrum = self._spectrum, np.zeros(FULL_BINS, np.float32)
            return values, spectrum, self._wave

    # the raw sample tap
    @property
    def capturing(self):
        return self._stream is not None and not self._stopped

    def read(self, n):
        """The raw tap: the left channel's latest n samples (float, full scale ±1, at `samplerate`),
        oldest first; fewer when fewer have come since the device opened (none without one). At
        most RING - HOP: the callback may be writing the rest."""
        return self._latest(self._ring[0], n)

    def read_stereo(self, n):
        """The raw tap in stereo: as read(n), a (2, n) array, the left channel's samples then the
        right's, each column one moment (a mono device's: the same twice)."""
        return self._latest(self._ring, n)

    def _latest(self, ring, n):
        """The latest n samples (the last axis) of `ring`, a copy, oldest first (read's limits)."""
        written = self._written
        n = max(0, min(int(n), written, RING - HOP))
        start = (written - n) % RING
        first = min(n, RING - start)
        return np.concatenate((ring[..., start:start + first], ring[..., :n - first]), axis=-1)

    def subscribe(self, fn):
        """The raw tap: fn(samples, samplerate) on the analysis thread with each HOP samples of the
        left channel that come (a copy, oldest first; a hop the analysis skipped, lapped, isn't
        given). Returns the function that unsubscribes it."""
        self._subscribers.append(fn)

        def unsubscribe():
            if fn in self._subscribers:
                self._subscribers.remove(fn)
        return unsubscribe

    def status(self):
        """{"capturing": the device's {"name", "api", "kind"} or None, "samplerate", "error"}."""
        with self._lock:
            device = self.device if self._stream is not None and not self._stopped else None
            return {"capturing": {k: device[k] for k in ("name", "api", "kind")} if device else None,
                    "samplerate": self.samplerate if device else None, "error": self.error}

    def _close_stream(self):
        self._closing = True
        stream, self._stream = self._stream, None
        if stream is not None:
            for step in (stream.stop, stream.close):
                try:
                    step()
                except Exception as e:
                    log.info("audio: closing the stream: %s", e)
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        self.device = self.samplerate = None
        self.store.withdraw(self)
        with self._meter_lock:
            self._meters = dict.fromkeys(MEASURES, 0.0)
            self._frame = dict.fromkeys(MEASURES, 0.0)
            self._spectrum = np.zeros(FULL_BINS, np.float32)
            self._wave = np.full(WAVE_SAMPLES, 0.5, np.float32)

    def close(self):
        with self._lock:
            self._close_stream()
