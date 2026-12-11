"""Audio in (docs/modulation-sources.md, section 3; scoobiekw/MagicLumenSynth#123): an input
device captured with `sounddevice` and analysed into four Measurements a Follower can follow:

    audio/level   the RMS of the whole signal
    audio/low     the energy between the first two band edges (20..250 Hz as it comes)
    audio/mid     ... the second and third (250 Hz..4 kHz)
    audio/high    ... the third and fourth (4..16 kHz)

Each is 0..1 on a fixed scale of FLOOR_DB (-60) to 0 dBFS with no automatic gain, the sine
reference of AES17: a full-scale sine reads 0 dBFS, so 1 (its level, and the band it is in).
They are offered with peak=True (measurements.py), so a frame reads the largest value since the
last frame: a one-block click between two frames still moves a Follower.

    analyse(window, samplerate, edges, trim_db) -> {"level", "low", "mid", "high"}

is the analysis, a pure function of one window of WINDOW mono samples. AudioIn runs it:

- **Capture.** The stream's callback runs on PortAudio's thread and never blocks: it mixes each
  block to mono straight into a preallocated ring buffer, moves the count of samples written on
  and sets an event. No lock, no allocation beyond NumPy views.
- **Analysis.** A thread of its own waits on that event and analyses a window of WINDOW samples
  each HOP samples written (about 94 times a second at 48 kHz), publishing each result; a hop it
  fell behind on is still analysed, unless the ring has lapped it.

`stream_factory` and `query` stand in for sounddevice in tests (no audio device in CI).
"""
import logging
import math
import threading

import numpy as np

log = logging.getLogger(__name__)

WINDOW = 2048           # samples a window
HOP = 512               # samples between windows
RING = 1 << 16          # samples the ring keeps: about 1.4 s at 48 kHz
FLOOR_DB = -60.0        # reads 0; 0 dBFS reads 1
DEFAULT_EDGES = (20.0, 250.0, 4000.0, 16000.0)
BANDS = ("low", "mid", "high")
GROUP = "Audio"
MEASURES = {"level": "Level", "low": "Low", "mid": "Mid", "high": "High"}     # audio/<key>: its label
_HANN = np.hanning(WINDOW).astype(np.float32)
_HANN_POWER = float(np.sum(_HANN.astype(np.float64) ** 2))
_TINY = 1e-12           # a power below this is silence (-120 dB)
# PortAudio's host APIs, best first for a device that several offer (the same device is listed
# once for each): WASAPI gives the full names and the device's own rate.
API_ORDER = ("Windows WASAPI", "Core Audio", "ALSA", "JACK Audio Connection Kit", "Windows DirectSound", "MME",
             "Windows WDM-KS")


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
    """One window of mono samples (float, full scale ±1) -> {"level", "low", "mid", "high"}, each
    0..1 (to_unit) after adding the input trim (dB).

    level: the window's RMS. Each band: the power in its bins of the Hann-windowed rfft, from its
    lower edge up to (not including) its upper one, scaled by Parseval so a sine inside the band
    reads the same as the level of that sine. A band above the Nyquist frequency reads 0."""
    x = np.asarray(window, dtype=np.float64)
    out = {"level": to_unit(_db(float(np.mean(x * x))) + trim_db)}
    spectrum = np.fft.rfft(x * _hann(len(x)))
    power = spectrum.real ** 2 + spectrum.imag ** 2
    freqs = np.fft.rfftfreq(len(x), 1.0 / samplerate)
    scale = 2.0 / (len(x) * _hann_power(len(x)))        # one-sided bins -> the mean square
    for name, lo, hi in zip(BANDS, edges[:-1], edges[1:]):
        band = float(np.sum(power[(freqs >= lo) & (freqs < hi)])) * scale
        out[name] = to_unit(_db(band) + trim_db)
    return out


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


def devices(query=None):
    """The devices audio can come from, best first: [{"name", "api" (its PortAudio host API),
    "kind": "input", "channels", "samplerate"}]. Inputs first, each host API's in API_ORDER (a
    device several APIs offer is listed once for each). #124 adds output devices after them, kind
    "output" ("what it plays"). [] where there is no sounddevice."""
    if query is None:
        sd = _sounddevice()
        if sd is None:
            return []
        try:
            query = (sd.query_devices, sd.query_hostapis)
        except Exception:
            return []
    query_devices, query_apis = query
    try:
        found, apis = query_devices(), query_apis()
    except Exception as e:                       # PortAudio couldn't list them
        log.warning("audio: can't list the devices: %s", e)
        return []
    rank = {name: n for n, name in enumerate(API_ORDER)}
    inputs = []
    for index, d in enumerate(found):
        if d["max_input_channels"] < 1:
            continue
        api = apis[d["hostapi"]]["name"]
        inputs.append((rank.get(api, len(API_ORDER)), index, {
            "name": d["name"], "api": api, "kind": "input", "channels": int(d["max_input_channels"]),
            "samplerate": float(d["default_samplerate"])}))
    return [d for _, _, d in sorted(inputs, key=lambda t: t[:2])]


def find(name, api, listed):
    """The index in `listed` (devices()) of the input called `name` under `api` (any API when "",
    the best first), or None."""
    for n, d in enumerate(listed):
        if d["kind"] == "input" and d["name"] == name and (not api or d["api"] == api):
            return n
    return None


def _open_stream(device, samplerate, channels, callback, finished):
    """A sounddevice input stream on the device (name and API, found again in PortAudio's list:
    its index changes as devices come and go)."""
    sd = _sounddevice()
    if sd is None:
        raise RuntimeError("audio in needs sounddevice (pip install sounddevice)")
    for index, d in enumerate(sd.query_devices()):
        if (d["name"] == device["name"] and sd.query_hostapis(d["hostapi"])["name"] == device["api"]
                and d["max_input_channels"] >= 1):
            return sd.InputStream(device=index, samplerate=samplerate, channels=channels, dtype="float32",
                                  latency="low", callback=callback, finished_callback=finished)
    raise RuntimeError(f"no input called {device['name']!r} ({device['api']})")


# ---------------------------------------------------------------- capture and analysis

class AudioIn:
    """Audio in from one input device, as the Audio settings say (settings.check_audio):
    configure() opens the device (or none: "device" empty) and offers the four Measurements to
    `store` while it captures; the trim and band edges change without reopening it.

    stream_factory(device, samplerate, channels, callback, finished) -> a stream with start(),
    stop() and close() (sounddevice's InputStream), calling callback(indata, frames, time, status)
    with float32 blocks (frames, channels); query: (query_devices, query_hostapis) for devices()."""

    def __init__(self, store, stream_factory=None, query=None):
        self.store = store
        self._factory = stream_factory or _open_stream
        self._query = query
        self.settings = {"device": "", "api": "", "trim": 0.0, "edges": list(DEFAULT_EDGES)}
        self.error = None
        self.device = None                       # the device captured from: a devices() entry
        self.samplerate = None
        self._stream = None
        self._ring = np.zeros(RING, np.float32)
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

    def devices(self):
        return devices(self._query)

    def configure(self, settings):
        """Capture as `settings` say (keys left out keep their values)."""
        with self._lock:
            self._configure(settings)

    def _configure(self, settings):
        before = self.settings
        self.settings = {**before, **settings}
        s = self.settings
        self._params = (tuple(float(e) for e in s["edges"]), float(s["trim"]))
        same = (s["device"], s["api"]) == (before["device"], before["api"])
        if same and (self._stream is not None or not s["device"]) and self.error is None:
            return                                   # only the trim or edges changed
        self._close_stream()
        self.error = None
        if not s["device"]:
            return
        listed = self.devices()
        n = find(s["device"], s["api"], listed)
        if n is None:
            self.error = f"no audio input called {s['device']!r}" + (f" ({s['api']})" if s["api"] else "")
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
        for key, label in MEASURES.items():
            self.store.offer(measure_name(key), label, "unipolar", group=GROUP, peak=True, owner=self)
        try:
            stream.start()
        except Exception as e:
            self.error = f"can't start {device['name']}: {e}"
            log.warning("%s", self.error)
            self._close_stream()

    # the capture: PortAudio's thread
    def _callback(self, indata, frames, time, status):
        """A block in: mixed to mono straight into the ring. Never blocks, never allocates a buffer."""
        at = self._written % RING
        ring = self._ring
        while frames:
            n = min(frames, RING - at)
            block = indata[:n]
            if block.shape[1] == 1:
                ring[at:at + n] = block[:, 0]
            else:
                np.mean(block, axis=1, out=ring[at:at + n])
            indata, frames, at = indata[n:], frames - n, (at + n) % RING
            self._written += n
        self._ready.set()

    def _finished(self):
        """The stream ended (PortAudio's thread). Unless closed here, the device stopped: its
        Measurements leave (Followers read 0, not the last value) until it is chosen again."""
        if not self._closing:
            device = self.device
            self._stopped = True
            self.error = f"{device['name'] if device else 'the audio input'} stopped"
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
                window[:n] = self._ring[start:start + n]
                window[n:] = self._ring[:WINDOW - n]
                edges, trim = self._params
                try:
                    got = analyse(window, rate, edges, trim)
                except Exception:                    # never stops the thread
                    log.exception("audio: the analysis")
                    continue
                self.store.publish({measure_name(k): v for k, v in got.items()})
                with self._meter_lock:
                    for k, v in got.items():
                        self._meters[k] = max(self._meters[k], v)
                self.analysed = done

    def meters(self):
        """The four values for the Audio pane's meters, each the peak since the last call."""
        with self._meter_lock:
            out, self._meters = self._meters, dict.fromkeys(MEASURES, 0.0)
        return out

    def status(self):
        """{"capturing": the device's {"name", "api"} or None, "samplerate", "error"}."""
        with self._lock:
            device = self.device if self._stream is not None and not self._stopped else None
            return {"capturing": {"name": device["name"], "api": device["api"]} if device else None,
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

    def close(self):
        with self._lock:
            self._close_stream()
