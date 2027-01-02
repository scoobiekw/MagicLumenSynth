"""Media: playing a video, audio or still file (scoobiekw/MagicLumenSynth#218; ADR 0007, ADR 0003).

The Media module's service (services.MediaService) holds one Player for its file. This module is
everything under it, apart from GL:

    Transport       the play head: pure arithmetic, stepped by the frame thread. Position is
                    seconds into the file; `rate` is media seconds a second (speed, negative
                    backwards); `lo`..`hi` is the part that plays (the in and out points); `loop`
                    is one of LOOPS. measures() gives total, remaining, position and progress.
    open_media      a path -> a Media, opened on a thread of its own (an index pass over a big
                    file takes a while): `ready`, `error`, `kind` (KINDS), `duration`, `times`
                    (each frame's start, seconds), `describe()`; frame(i) and samples are read
                    through it.
    Player          a Media's decode thread and its cache of frames around the play head (want,
                    latest): the frame thread asks for a frame and never waits for it.
    AudioOut        an audio Media played out to the default output device with sounddevice,
                    at the Transport's rate (backwards too), following the frame thread's play
                    head.

Video is read with PyAV (FFmpeg). At open, a demux pass reads every packet's timestamp and
keyframe flag without decoding. A stream whose packets are all keyframes is intra-frame (Motion
JPEG, DXV, HAP, ProRes...): any frame is one seek and one decode, so backwards play and jumps cost
what forwards play does. Otherwise it is long-GOP (H.264...): the frame after the last decoded is
the next one out of the decoder, and any other frame is decoded from the keyframe before it, all
those on the way kept in the cache, so backwards play works, slowly.

A relative path that isn't there from the working folder is looked for in the bundled patches
folder (resolve): a bundled patch names its clips so (patches/media/, the clip show's,
scoobiekw/MagicLumenSynth#612), wherever the app is installed.

A folder of numbered images is an image sequence at `fps`, read one file a frame with Pillow. A
still image is one frame (duration 0). An audio file is decoded whole, as float32, into memory
(at most AUDIO_LIMIT seconds).

Frames are RGBA uint8, top row first, sRGB, straight alpha: what shaders/LumenSource.glsl reads.
Opened with `blocks`, for a card that takes them (pixel_upload.takes_blocks), a HAP clip's frames are
instead the compressed blocks in the file (hap.py), which the card decodes to the same picture: no
decoding here but Snappy's, and a quarter of the upload. A frame that doesn't read so, and a kind
of HAP that hap.py doesn't take, comes as RGBA from FFmpeg, like every other codec's.
"""
import bisect
import logging
import math
import os
import re
import threading
import time
import wave

import numpy as np

from . import hap
from . import pixel_upload
from . import thread_start

log = logging.getLogger(__name__)

LOOPS = ("loop", "ping_pong", "once")
KINDS = ("video", "sequence", "still", "audio")
IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp", ".qoi", ".tga", ".gif")
FFMPEG_IMAGES = (".exr", ".dpx", ".hdr")       # stills Pillow can't read; FFmpeg can
AUDIO_EXTENSIONS = (".wav", ".flac", ".mp3", ".aac", ".m4a", ".ogg", ".opus", ".aif", ".aiff", ".wma")
AUDIO_LIMIT = 30 * 60           # seconds of audio decoded into memory, at most
CACHE_BYTES = 256 << 20         # the frame cache's budget
CACHE_MIN, CACHE_MAX = 4, 32    # frames, whatever the budget says
AHEAD = 3                       # frames decoded ahead of the play head, in its direction
# the bundled patches' folder, as bundled.PATCHES_DIR (bundled.py imports the rig, which imports what imports this)
PATCHES_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "patches")
NO_FILE = "none"                # the `file` parameter naming no file (a text parameter is never empty)
NAMES = {"mjpeg": "Motion JPEG", "dxv": "DXV", "hap": "HAP", "prores": "ProRes", "dnxhd": "DNxHD",
         "cfhd": "CineForm", "png": "PNG", "qoi": "QOI", "h264": "H.264", "hevc": "H.265", "vp9": "VP9",
         "vp8": "VP8", "av1": "AV1", "mpeg4": "MPEG-4", "mpeg2video": "MPEG-2", "rawvideo": "raw",
         "flac": "FLAC", "mp3": "MP3", "aac": "AAC", "vorbis": "Vorbis", "opus": "Opus"}


def _clock(seconds):
    m, s = divmod(max(0.0, seconds), 60)
    return f"{int(m)}:{s:04.1f}"


# ---------------------------------------------------------------- the play head

class Transport:
    """One file's play head (see the module docstring). Pure: step(dt) moves it."""

    def __init__(self, duration=0.0):
        self.duration = max(0.0, float(duration))
        self.lo, self.hi = 0.0, self.duration
        self.position = 0.0
        self.rate = 1.0             # media seconds a second; negative plays backwards
        self.bounce = 1             # ping-pong's leg: +1 as `rate` says, -1 the other way
        self.loop = "loop"
        self.playing = False

    def set_points(self, in_point, out_point):
        """The part that plays, as fractions 0..1 of the file (either order)."""
        a, b = sorted((min(max(float(in_point), 0.0), 1.0), min(max(float(out_point), 0.0), 1.0)))
        self.lo, self.hi = a * self.duration, b * self.duration
        self.position = min(max(self.position, self.lo), self.hi)

    @property
    def span(self):
        return self.hi - self.lo

    def heading(self):
        """+1 if the play head is heading for `hi`, -1 for `lo` (a rate of 0 heads as +0 does)."""
        return (-1 if self.rate < 0 else 1) * self.bounce

    def start(self):
        """Where play starts: `lo` heading forwards, `hi` heading backwards."""
        return self.hi if self.rate < 0 else self.lo

    def restart(self):
        self.bounce = 1
        self.position = self.start()

    def seek(self, fraction):
        """Jump to a fraction 0..1 of the way from `lo` to `hi`."""
        self.position = self.lo + min(max(float(fraction), 0.0), 1.0) * self.span

    def place(self, elapsed):
        """Put the play head where it would be had it played `elapsed` seconds from its start
        (before it: at the start), whether or not it is playing: how a Media that follows the
        show's Transport is placed each frame, so a locate lands exactly (media_host.py)."""
        playing = self.playing
        self.restart()
        self.playing = True
        self.step(max(0.0, float(elapsed)))
        self.playing = playing

    def step(self, dt):
        """Move on dt seconds; True if `once` just reached its end (it stops playing)."""
        if not self.playing or dt <= 0 or self.duration <= 0:
            return False
        span = self.span
        if span <= 0:
            self.position = self.lo
            return False
        p = self.position + self.rate * self.bounce * dt
        if self.lo <= p <= self.hi:
            self.position = p
            return False
        if self.loop == "loop":
            self.position = self.lo + (p - self.lo) % span
            return False
        if self.loop == "ping_pong":
            legs = math.floor((p - self.lo) / span)           # how many ends it passed
            t = (p - self.lo) - legs * span                   # 0..span along the last leg
            if legs % 2:
                self.bounce = -self.bounce
                self.position = self.hi - t
            else:
                self.position = self.lo + t
            return False
        self.position = self.hi if p > self.hi else self.lo   # once
        self.playing = False
        return True

    def measures(self, show_rate=1.0):
        """{"total", "remaining", "position", "progress"}: total is lo..hi and remaining the way
        to the end it is heading for, both in seconds at the current speed (stopped: at speed
        1); position is seconds into the file; progress 0..1 from lo to hi. `show_rate`: the show's
        Transport's, for a Media that follows it (it plays at both speeds, and the other way in a
        show running backwards)."""
        speed = (abs(self.rate) or 1.0) * (abs(show_rate) or 1.0)
        forwards = (self.heading() > 0) == (show_rate >= 0)
        to_end = self.hi - self.position if forwards else self.position - self.lo
        span = self.span
        return {"total": span / speed, "remaining": max(0.0, to_end) / speed, "position": self.position,
                "progress": (self.position - self.lo) / span if span > 0 else 0.0}


# ---------------------------------------------------------------- files

def _av():
    try:
        import av
        return av
    except ImportError:
        return None


def _natural(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def sequence_files(folder):
    """The images in `folder` in natural order (frame2 before frame10)."""
    names = [n for n in os.listdir(folder) if n.lower().endswith(IMAGE_EXTENSIONS + FFMPEG_IMAGES)]
    return [os.path.join(folder, n) for n in sorted(names, key=_natural)]


def _rgba(array):
    """An image array (H, W), (H, W, 3) or (H, W, 4) of any depth -> RGBA uint8, contiguous."""
    a = np.asarray(array)
    if a.dtype != np.uint8:
        if np.issubdtype(a.dtype, np.floating):           # linear float (EXR): to sRGB 8-bit
            a = np.clip(a, 0.0, 1.0)
            a = np.where(a <= 0.0031308, a * 12.92, 1.055 * np.power(a, 1 / 2.4) - 0.055)
            a = (a * 255 + 0.5).astype(np.uint8)
        else:
            a = (a >> (8 * (a.dtype.itemsize - 1))).astype(np.uint8)
    if a.ndim == 2:
        a = a[:, :, None]
    if a.shape[2] == 1:
        a = np.repeat(a, 3, axis=2)
    if a.shape[2] == 2:                                   # grey and alpha
        a = np.concatenate([np.repeat(a[:, :, :1], 3, axis=2), a[:, :, 1:]], axis=2)
    if a.shape[2] == 3:
        a = np.concatenate([a, np.full(a.shape[:2] + (1,), 255, np.uint8)], axis=2)
    return np.ascontiguousarray(a[:, :, :4])


def _load_image(path):
    """An image file -> RGBA uint8 (Pillow; FFmpeg for EXR and what Pillow can't read)."""
    if not path.lower().endswith(FFMPEG_IMAGES):
        try:
            from PIL import Image
            with Image.open(path) as im:
                return _rgba(np.asarray(im.convert("RGBA")))
        except Exception:
            if _av() is None:
                raise
    av = _av()
    if av is None:
        raise RuntimeError("this image needs PyAV (FFmpeg), which this build doesn't have")
    with av.open(path) as c:
        for frame in c.decode(video=0):
            if "f32" in frame.format.name or "f16" in frame.format.name:   # float (EXR): linear RGBA
                return _rgba(frame.reformat(format="gbrapf32le").to_ndarray())   # (H, W, 4), RGBA order
            return _rgba(frame.to_ndarray(format="rgba"))
    raise RuntimeError("no picture in it")


def resolve(path):
    """path, or for a relative path that isn't there, the same under the bundled patches' folder
    (bundled.PATCHES_DIR) if it is there."""
    if path and path.lower() != NO_FILE and not os.path.isabs(path) and not os.path.exists(path):
        bundled = os.path.join(PATCHES_DIR, path)
        if os.path.exists(bundled):
            return bundled
    return path


class Media:
    """A file being opened, then open (see the module docstring). Every method but the
    attributes is for the Player's thread, or tests, once `ready`."""

    def __init__(self, path, fps=30.0, blocks=False):
        self.path = path
        self.fps = float(fps) if fps and fps > 0 else 30.0
        self.may_block = blocks     # whether frame() may give pixel_upload.Blocks
        self.blocks = False         # whether it does: a HAP clip's, once open
        self.ready = threading.Event()
        self.error = None
        self.kind = None
        self.duration = 0.0
        self.times = []             # each frame's start, seconds from the file's start
        self.size = None            # (w, h)
        self.codec = ""
        self.intra = True
        self.samples = None         # audio: float32 (n, channels)
        self.samplerate = 0
        self._container = self._stream = None
        self._pts = []
        self._index = {}            # pts -> frame index
        self._decoded = None        # the decoder after the last frame read, and that frame's index
        self._reading = None        # the same of the packets read without decoding (Blocks)
        self._files = []
        self._still = None
        self.closed = False

    # opening (the opener's thread)
    def open(self):
        try:
            self._open()
        except Exception as e:      # a file that won't open is a status, not an error
            self.error = f"can't open {os.path.basename(self.path) or self.path}: {e}"
            log.info("Media: %s", self.error)
        finally:
            self.ready.set()

    def _open(self):
        path = resolve(self.path)
        if not path or path.lower() == NO_FILE:
            self.error = "no file chosen"
            return
        if not os.path.exists(path):
            self.error = f"no such file: {path}"
            return
        log.info("Media: opening %s", path)         # (which the frame log puts by a frame it makes late)
        if os.path.isdir(path):
            self._files = sequence_files(path)
            if not self._files:
                self.error = f"no images in {path}"
                return
            first = _load_image(self._files[0])
            self.kind, self.size, self.codec = "sequence", (first.shape[1], first.shape[0]), "image sequence"
            self.times = [n / self.fps for n in range(len(self._files))]
            self.duration = len(self._files) / self.fps
            self._still = (0, first)
            return
        lower = path.lower()
        if lower.endswith(IMAGE_EXTENSIONS + FFMPEG_IMAGES):
            image = _load_image(path)
            self.kind, self.size, self.codec = "still", (image.shape[1], image.shape[0]), "still"
            self.times, self._still = [0.0], (0, image)
            return
        av = _av()
        if av is None:
            if lower.endswith(".wav"):
                return self._open_wave(path)
            self.error = "this build has no PyAV (FFmpeg): it plays stills, image sequences and WAV files"
            return
        container = av.open(path)
        if container.streams.video and not lower.endswith(AUDIO_EXTENSIONS):
            self._open_video(container)
        elif container.streams.audio:
            self._open_audio(container)
        else:
            container.close()
            self.error = "no video or audio in it"

    def _open_video(self, container):
        stream = container.streams.video[0]
        base = stream.time_base
        ctx = stream.codec_context
        packets, blocks = [], self.may_block and ctx.name == "hap"
        for p in container.demux(stream):
            if p.pts is not None:
                if blocks and not packets:
                    blocks = hap.readable(p)
                packets.append((p.pts, p.is_keyframe))
        if not packets:
            container.close()
            self.error = "no frames in it"
            return
        packets.sort()
        self._pts = [pts for pts, _ in packets]
        self._keys = [pts for pts, key in packets if key] or [self._pts[0]]
        self._index = {pts: n for n, pts in enumerate(self._pts)}
        first = self._pts[0]
        self.times = [float((pts - first) * base) for pts in self._pts]
        rate = stream.average_rate or stream.guessed_rate
        step = 1.0 / float(rate) if rate else (self.times[-1] / max(1, len(self.times) - 1) if len(self.times) > 1 else 1 / 30)
        self.duration = self.times[-1] + step if len(self.times) > 1 else 0.0
        self.intra = all(key for _, key in packets)
        self.blocks = blocks and self.intra
        self.codec = NAMES.get(ctx.name, ctx.name)
        self.size = (ctx.width, ctx.height)
        stream.thread_type = "AUTO" if not self.intra else "SLICE"
        self._container, self._stream = container, stream
        self.kind = "video" if len(self.times) > 1 else "still"

    def _open_audio(self, container):
        import av
        stream = container.streams.audio[0]
        self.samplerate = stream.codec_context.sample_rate or 48000
        layout = getattr(stream.codec_context, "layout", None)
        channels = min(2, (layout.nb_channels if layout is not None else 0) or 1)
        layout = "stereo" if channels == 2 else "mono"
        resampler = av.AudioResampler(format="flt", layout=layout, rate=self.samplerate)
        blocks, total = [], 0
        limit = AUDIO_LIMIT * self.samplerate
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                block = out.to_ndarray().reshape(-1, channels)
                blocks.append(block)
                total += len(block)
            if total >= limit:
                break
        for out in resampler.resample(None):
            blocks.append(out.to_ndarray().reshape(-1, channels))
        container.close()
        self._audio(np.concatenate(blocks)[:limit] if blocks else np.zeros((0, channels), np.float32),
                    NAMES.get(stream.codec_context.name, "PCM" if stream.codec_context.name.startswith("pcm")
                              else stream.codec_context.name))

    def _open_wave(self, path):
        with wave.open(path) as w:
            width, channels, rate = w.getsampwidth(), w.getnchannels(), w.getframerate()
            raw = w.readframes(min(w.getnframes(), AUDIO_LIMIT * rate))
        if width != 2:
            self.error = "only 16-bit WAV files play without PyAV"
            return
        data = np.frombuffer(raw, "<i2").reshape(-1, channels)[:, :2].astype(np.float32) / 32768.0
        self.samplerate = rate
        self._audio(data, "WAV")

    def _audio(self, samples, codec):
        self.kind, self.codec = "audio", codec
        self.samples = np.ascontiguousarray(samples, np.float32)
        self.duration = len(self.samples) / self.samplerate if self.samplerate else 0.0
        self.times = [0.0]

    # reading (the Player's thread)
    @property
    def frames(self):
        return len(self.times) if self.kind in ("video", "sequence", "still") else 0

    @property
    def frame_bytes(self):
        """What a frame takes in memory."""
        w, h = self.size or (1, 1)
        return pixel_upload.blocks_bytes(pixel_upload.BC3, (w, h)) if self.blocks else w * h * 4

    def index_at(self, seconds):
        """The frame showing at `seconds` into the file."""
        if self.frames <= 1:
            return 0
        return max(0, min(self.frames - 1, bisect.bisect_right(self.times, seconds) - 1))

    def frame(self, n, keep=None):
        """Frame n as RGBA uint8, or as pixel_upload.Blocks (see the module docstring). keep(i,
        frame) is called with each frame decoded on the way (a long-GOP stream decodes from the
        keyframe before n)."""
        if self.kind == "still" and self._still is not None:
            return self._still[1]
        if self.kind == "sequence":
            if self._still is not None and self._still[0] == n:
                return self._still[1]
            image = _load_image(self._files[n])
            self._still = (n, image)
            return image
        if self.blocks:
            try:
                return self._blocks(n)
            except hap.Damaged as e:        # FFmpeg may yet make something of it, or say what is wrong
                log.info("Media %s: frame %d: %s", self.path, n, e)
        return self._video_frame(n, keep)

    def _blocks(self, n):
        """Frame n's packet, read and unpacked (hap.Damaged if it isn't there, or isn't right)."""
        want, self._decoded = self._pts[n], None        # this moves the file on under the decoder
        reading, self._reading = self._reading, None
        if reading is None or reading[1] != n - 1:
            self._container.seek(want, stream=self._stream, backward=True, any_frame=False)
            reading = (self._container.demux(self._stream), None)
        for packet in reading[0]:
            if packet.pts is not None and packet.pts >= want:
                if packet.pts > want:
                    break
                self._reading = (reading[0], n)
                return hap.blocks(packet, self.size)
        raise hap.Damaged("it isn't where the file says")

    def _video_frame(self, n, keep):
        self._reading = None
        want = self._pts[n]
        decoded = self._decoded
        key = self._keys[max(0, bisect.bisect_right(self._keys, want) - 1)]
        # on from the last frame decoded if n is after it and no keyframe is nearer: else seek
        if decoded is None or not (decoded[1] < n and (decoded[1] == n - 1 or key <= self._pts[decoded[1]])):
            self._container.seek(key, stream=self._stream, backward=True, any_frame=False)
            decoded = (self._container.decode(self._stream), None)
        frames = decoded[0]
        for frame in frames:
            if frame.pts is None:
                continue
            i = self._index.get(frame.pts)
            if i is None:                   # between packets' timestamps: the nearest before
                i = max(0, bisect.bisect_right(self._pts, frame.pts) - 1)
            if i < n:
                if keep is not None:
                    keep(i, _rgba(frame.to_ndarray(format="rgba")))
                continue
            image = _rgba(frame.to_ndarray(format="rgba"))
            self._decoded = (frames, i)
            return image
        self._decoded = None
        raise EOFError(f"frame {n} isn't in the file")

    def describe(self):
        """A line for the page: what it is, its size, rate and length."""
        if self.error:
            return self.error
        if not self.ready.is_set():
            return f"opening {os.path.basename(self.path)}…"
        name = os.path.basename(self.path.rstrip("/\\"))
        if self.kind == "audio":
            return f"{name} · {self.codec} · {self.samplerate} Hz · {_clock(self.duration)}"
        size = f"{self.size[0]}×{self.size[1]}" if self.size else ""
        if self.kind == "still":
            return f"{name} · {size} · still"
        rate = (len(self.times) / self.duration) if self.duration else 0
        how = "intra-frame" if self.intra else "long-GOP: plays backwards and scrubs slowly"
        return f"{name} · {self.codec} {size} · {rate:.3g} fps · {_clock(self.duration)} · {how}"

    def close(self):
        self.closed = True
        if self._container is not None:
            self._container.close()
            self._container = None


def open_media(path, fps=30.0, wait=False, blocks=False):
    """A Media for `path`, opening on a thread of its own (wait: here, now). `blocks`: its frames may
    be pixel_upload.Blocks."""
    media = Media(path, fps, blocks)
    if wait:
        media.open()
    else:
        thread_start.start_soon(threading.Thread(target=media.open, name="media-open", daemon=True))
    return media


# ---------------------------------------------------------------- the decode thread

class Player:
    """A Media's frames, decoded on a thread of their own into a small cache around the play
    head: want(n, heading, wraps_to) says which frame the frame thread wants now and which way it is
    going; latest() is the cached frame nearest the one wanted (None before any). wraps_to: the frame
    a loop goes round to; that one and the AHEAD after it stay cached once decoded, so going round
    shows them at once, not a frame from late in the clip while the decoder goes back."""

    def __init__(self, media):
        self.media = media
        self.cache = {}             # frame index -> RGBA, or Blocks
        self.wanted = None          # (index, heading)
        self.kept = frozenset()     # the frames a loop goes round to: never dropped
        self.shown = None           # (index, frame): what latest() last gave
        self.error = None
        self._lock = threading.Condition()
        self._stop, self.ended = False, threading.Event()    # ended: set as the decode thread ends
        self._thread = threading.Thread(target=self._run, name="media-decode", daemon=True)
        thread_start.start_soon(self._thread)

    def _capacity(self):
        return max(CACHE_MIN, min(CACHE_MAX, CACHE_BYTES // max(1, self.media.frame_bytes)))

    def want(self, n, heading=1, wraps_to=None):
        with self._lock:
            self.kept = frozenset() if wraps_to is None else frozenset(wraps_to + k * heading for k in range(AHEAD + 1))
            if self.wanted != (n, heading):
                self.wanted = (n, heading)
                self._lock.notify()

    def latest(self):
        """(index, frame) of the frame wanted if decoded, else the nearest cached to it, else
        the last shown; None before the first."""
        with self._lock:
            if self.wanted is not None and self.cache:
                n = self.wanted[0]
                best = n if n in self.cache else min(self.cache, key=lambda i: abs(i - n))
                if self.shown is None or self.shown[0] != best:
                    self.shown = (best, self.cache[best])
            return self.shown

    def ready(self, n):
        with self._lock:
            return n in self.cache

    def _keep(self, n, frame, centre, capacity):
        with self._lock:
            if abs(n - centre) <= capacity or n in self.kept:
                self.cache[n] = frame
            while len(drop := self.cache.keys() - self.kept) > capacity:
                del self.cache[max(drop, key=lambda i: abs(i - centre))]

    def _run(self):
        try:
            self._decode()
        finally:
            self.ended.set()

    def _decode(self):
        media = self.media
        while not media.ready.wait(0.05):           # opening: a stop meanwhile ends it
            if self._stop:
                return
        if self._stop or media.error or media.frames == 0:
            media.close()
            return
        capacity = self._capacity()
        while True:
            with self._lock:
                while not self._stop and (self.wanted is None or self._todo() is None):
                    self._lock.wait()
                if self._stop:
                    break
                n, centre = self._todo(), self.wanted[0]
            try:
                frame = media.frame(n, keep=lambda i, f: self._keep(i, f, centre, capacity))
            except Exception as e:      # a frame that won't decode: skip it, say so
                self.error = f"frame {n}: {e}"
                log.info("Media %s: %s", media.path, self.error)
                frame = np.zeros((1, 1, 4), np.uint8)
            self._keep(n, frame, centre, capacity)
        media.close()

    def _todo(self):
        """The next frame to decode: the one wanted, then AHEAD in its direction (lock held)."""
        n, heading = self.wanted
        last = self.media.frames - 1
        for k in range(AHEAD + 1):
            i = n + k * heading
            if 0 <= i <= last and i not in self.cache:
                return i
        return None

    def stop(self, wait=0.0):
        """End the decode thread; it closes the Media once its frame in hand is done. The
        frame thread never waits for it (wait: seconds to, for tests)."""
        with self._lock:
            self._stop = True
            self._lock.notify()
        if wait and threading.current_thread() is not self._thread:
            self.ended.wait(wait)


# ---------------------------------------------------------------- audio

def window_at(samples, samplerate, seconds, size):
    """The `size` mono samples up to `seconds` into `samples` (zeros before the start)."""
    end = int(round(seconds * samplerate))
    start = end - size
    out = np.zeros(size, np.float32)
    a, b = max(0, start), max(0, min(len(samples), end))
    if b > a:
        out[a - start:b - start] = samples[a:b].mean(axis=1)
    return out


class AudioOut:
    """An audio Media played to the default output device. The frame thread calls
    follow(position, rate, playing, volume) each frame; the stream's callback plays from its own
    cursor at that rate, wrapping at the in and out points as the Transport does, and jumps to
    the frame thread's position when they drift more than DRIFT seconds apart (a seek)."""
    DRIFT = 0.08
    BLOCK = 512

    def __init__(self, media, stream_factory=None):
        self.media = media
        self.error = None
        self._cursor = 0.0          # samples into the file (the callback's)
        self._target = (0.0, 0.0, False, 0.0, time.monotonic())    # position, rate, playing, volume, when
        self._bounds = (0.0, media.duration, "loop")                # lo, hi (seconds), loop mode
        self._sign = 1                                              # ping-pong's leg, as the callback plays it
        self.stream = None
        try:
            if stream_factory is None:
                import sounddevice
                stream_factory = sounddevice.OutputStream
            self.stream = stream_factory(samplerate=media.samplerate, channels=media.samples.shape[1],
                                         dtype="float32", blocksize=self.BLOCK, callback=self._callback)
            self.stream.start()
        except Exception as e:      # no device: plays silently
            self.error = f"no audio output: {e}"
            self.stream = None

    def follow(self, position, rate, playing, volume, lo=0.0, hi=None, loop="loop"):
        """The frame thread's play head now: seconds into the file, the signed rate it moves
        at, and the part that plays (lo..hi seconds) with its loop mode, which the callback
        wraps at as Transport.step does, so a loop doesn't overrun its out point."""
        hi = self.media.duration if hi is None else hi
        self._target = (float(position), float(rate), bool(playing), float(volume), time.monotonic())
        self._bounds = (float(lo), float(hi), loop)

    def _callback(self, out, frames, at, status):    # PortAudio's thread
        position, rate, playing, volume, when = self._target
        samples, sr = self.media.samples, self.media.samplerate
        if not playing or rate == 0 or volume <= 0:
            out.fill(0)
            return
        lo_s, hi_s, loop = self._bounds
        expected = (position + rate * (time.monotonic() - when)) * sr
        # jump to the frame thread's play head when they drift apart (a seek); not while it has
        # just passed an end the callback has already wrapped at (the frame thread wraps next frame)
        if lo_s * sr <= expected <= hi_s * sr and abs(self._cursor - expected) > self.DRIFT * sr:
            self._cursor, self._sign = expected, 1
        idx = self._wrap(self._cursor + np.arange(frames + 1) * rate * self._sign, lo_s * sr, hi_s * sr, loop)
        self._cursor = float(idx[-1])
        idx = idx[:-1]
        lo = np.floor(idx).astype(np.int64)
        frac = (idx - lo)[:, None].astype(np.float32)
        ok = (lo >= 0) & (lo + 1 < len(samples))
        lo_c = np.clip(lo, 0, max(0, len(samples) - 2))
        if len(samples) < 2:
            out.fill(0)
            return
        mix = samples[lo_c] * (1 - frac) + samples[lo_c + 1] * frac
        mix[~ok] = 0
        out[:] = mix * volume

    def _wrap(self, idx, lo, hi, loop):
        """Sample positions folded back into lo..hi as the loop mode does (once: held at the
        end, silent past it); updates the ping-pong leg for the next block."""
        span = hi - lo
        if span <= 0:
            return np.full_like(idx, lo)
        rel = idx - lo
        if loop == "loop":
            return lo + np.mod(rel, span)
        if loop == "ping_pong":
            legs = np.floor(rel / span)
            t = rel - legs * span
            out = np.where(legs % 2 == 0, lo + t, hi - t)
            if int(legs[-1]) % 2:
                self._sign = -self._sign
            return out
        return np.where((idx < lo) | (idx > hi), -1.0, idx)    # once: -1 is out of range (silent)

    def close(self):
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
