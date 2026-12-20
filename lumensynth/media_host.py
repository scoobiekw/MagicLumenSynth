"""The Media module's service ("services": ["media"]; scoobiekw/MagicLumenSynth#218): plays the
file its `file` parameter names (media.py) and binds the frame at the play head for its pass, as
the source services do (services.py, "texture_in, ndi, camera"), so shaders/LumenSource.glsl
places it with `fit`. Sets source_frame, source_size, source_live and source_top_first (1).

Each frame (run or idle: a Media keeps playing off air, so its Measurements keep time; only the
upload waits until it runs) it:
- opens the file again when `file` (or `sequence_fps`, for a folder) changes, on a thread of its
  own; until it is open, or if it won't open, it shows nothing and says why (report());
- fires its Triggers: play and pause set `playing`; stop pauses at the start; restart goes to the
  start and plays. The start is `in` heading forwards and `out` heading backwards. With `once`,
  playing at its end starts it again;
- steps its Transport (media.Transport) by the frame's time at `speed` (negative: backwards),
  with `loop`, between `in` and `out`; with `sync` on, `in`..`out` lasts `beats` beats of the
  master clock, times `speed`. A move of `scrub` jumps there. `once` reaching its end sets
  `playing` off;
- with `follow` on, plays where the show's Transport (transport.py, graph.show) says instead:
  each frame its play head is placed where it would be had it played from its start since
  `start_at` seconds of the show (media.Transport.place: with `speed`, `sync`, `loop`, `in` and
  `out` as above), and it plays while the show plays. So a locate of the show lands exactly,
  and `playing`, its Triggers and `scrub` change nothing while it follows;
- publishes its Measurements, offered under the instance's name (again under a new name when it
  is renamed): "<name>/total" and "remaining" (seconds at the current speed, measurements.SECONDS),
  "position" (seconds into the file, SECONDS) and "progress" (0..1), all clocked, so a Trigger
  from them needs no settling (measure_triggers.py); an audio file adds "level" (0..1, peak, as
  the audio input's). Opening a file restarts them (Measurements.restart);
- asks its Player (media.Player) for the frame at the play head, in the direction it is heading,
  and uploads the nearest one decoded when it has changed. An audio file plays out through
  AudioOut at `volume`.

It is still (services.Service.still, graph.may_hold): it does that frame's work in hold_key,
before the graph decides whether its pass runs, and the key changes only when another frame was
uploaded, or it starts or stops showing one. So paused, on a still image, or on a video slower
than the show (a 30 fps clip at 60), its instance and what reads it keep last frame's picture.
"""
import moderngl

from . import audio
from . import media
from .measurements import SECONDS
from .measurements import UNIPOLAR
from .pixel_upload import PixelUpload

MEASURES = (("total", SECONDS), ("remaining", SECONDS), ("position", SECONDS), ("progress", UNIPOLAR))
LEVEL = "level"
TRIGGERS = ("play", "pause", "stop", "restart")
MAX_STEP = 0.5          # seconds: a longer gap between frames (a stall) moves the play head this far


class MediaService:
    watched = False
    still = True
    audio_factory = None        # sounddevice.OutputStream's stand-in (tests); None: sounddevice's

    def __init__(self, graph):
        self.graph = graph
        self.media = None           # the open (or opening) media.Media
        self.player = None
        self.out = None             # AudioOut, once an audio file is open
        self.transport = media.Transport()
        self.opened = None          # (file, sequence_fps) opened
        self.ready = False          # the Media's opening is done and the Transport knows it
        self.name = None            # the instance name its Measurements are under
        self.offered = ()           # the Measurement keys offered
        self.pixels = PixelUpload(_linear)      # the frame uploaded, through pixel buffers
        self.uploaded = None        # (Media, frame index) in the texture
        self._fired = None          # the Triggers' counts as last seen
        self._scrub = None          # scrub as last seen
        self._time = None           # the frame time last stepped to
        self._handed = False        # take_over gave its player to a new service
        self._pictures = 0          # counts the frames uploaded: hold_key's
        self._got = None            # (Graph.frame, texture or None) hold_key's frame showed

    def _owner(self):
        return next(i for i in self.graph.instances.values() if self in i.services)

    # ---------------------------------------------------------------- each frame
    def _tick(self, inst, params):
        dt = 0.0 if self._time is None else min(max(self.graph.frame_time - self._time, 0.0), MAX_STEP)
        self._time = self.graph.frame_time
        path = str(params["file"]).strip().strip('"')
        fps = float(params["sequence_fps"])
        if self.opened is None or path != self.opened[0]:
            self._open(path, fps)
        elif fps != self.opened[1] and self.media is not None and self.media.kind == "sequence":
            self._open(path, fps)           # a folder's frame rate: only an image sequence reopens
        self._offer(inst.name)
        m = self.media
        if not self.ready and m is not None and m.ready.is_set():
            self._start(m, params)
        t = self.transport
        counts = tuple(params[k] for k in TRIGGERS)
        fired = [self._fired is not None and a != b for a, b in zip(counts, self._fired or counts)]
        self._fired = counts
        t.loop = params["loop"]
        t.set_points(params["in_point"], params["out_point"])
        t.rate = self._rate(params)
        play, pause, stop, restart = fired
        playing = bool(params["playing"])
        if play or restart:
            playing = True
        if pause or stop:
            playing = False
        if stop or restart:
            t.restart()
        scrub = float(params["scrub"])
        if self._scrub is not None and scrub != self._scrub:
            t.seek(scrub)
        self._scrub = scrub
        ok = self.ready and not m.error
        show = self.graph.show
        if params["follow"]:                # the show's Transport says where it is (graph.show)
            t.playing = show.playing and ok
            if ok:
                t.place(show.position - float(params["start_at"]))
                self._publish(m, t, t.playing, params, show.rate)
            return
        if playing and not t.playing and t.loop == "once" and t.measures()["remaining"] == 0:
            t.restart()                     # played to its end: play starts it again
        t.playing = playing and ok
        if t.step(dt):
            playing = False                 # once: at its end
        if playing != bool(params["playing"]):
            inst.values.set("playing", [playing])
        if ok:
            self._publish(m, t, playing, params)

    def _rate(self, params):
        speed = float(params["speed"])
        if not params["sync"]:
            return speed
        bpm, span = float(self.graph.clock.bpm), self.transport.span
        beats = max(1.0, float(params["beats"]))
        return speed * span * bpm / (60.0 * beats) if bpm > 0 and span > 0 else speed

    def _open(self, path, fps):
        self._close()
        self.opened = (path, fps)
        self.media = media.open_media(path, fps)
        self.player = media.Player(self.media)
        self.ready, self.uploaded = False, None
        self.transport = media.Transport()

    def _start(self, m, params):
        """The Media has opened (or failed to): set the Transport up for it."""
        self.ready = True
        if m.error:
            return
        t = self.transport = media.Transport(m.duration)
        t.loop = params["loop"]
        t.set_points(params["in_point"], params["out_point"])
        t.rate = self._rate(params)
        t.restart()
        if m.kind == "audio":
            self.out = media.AudioOut(m, self.audio_factory)
        self._offer(self.name)              # an audio file adds its level
        self.graph.measurements.restart([f"{self.name}/{k}" for k in self.offered])

    def _keys(self):
        keys = tuple(k for k, _ in MEASURES)
        return keys + (LEVEL,) if self.media is not None and self.media.kind == "audio" else keys

    def _offer(self, name):
        """Offer its Measurements under `name` (new names first, so a Follower never finds them
        missing), then withdraw what's left under the old one."""
        keys = self._keys()
        if name == self.name and keys == self.offered:
            return
        store = self.graph.measurements
        polarity = dict(MEASURES)
        for k in keys:
            store.offer(f"{name}/{k}", k, polarity.get(k, UNIPOLAR), group=name, owner=self,
                        peak=k == LEVEL, clocked=k != LEVEL)
        stale = [f"{self.name}/{k}" for k in self.offered if self.name != name or k not in keys]
        if self.name is not None and stale:
            store.withdraw(self, stale)
        self.name, self.offered = name, keys

    def _publish(self, m, t, playing, params, show_rate=1.0):
        values = {f"{self.name}/{k}": v for k, v in t.measures().items()}
        if m.kind == "audio":
            level = 0.0
            if playing and float(params["volume"]) > 0:
                window = media.window_at(m.samples, m.samplerate, t.position, audio.WINDOW)
                level = audio.analyse(window, m.samplerate)["level"]
            values[f"{self.name}/{LEVEL}"] = level
            if self.out is not None:
                self.out.follow(t.position, t.rate * t.bounce * show_rate, playing, float(params["volume"]), t.lo, t.hi, t.loop)
        self.graph.measurements.publish(values)

    # ---------------------------------------------------------------- the service
    def _frame(self, inst, params):
        """This frame's work (_tick) and its picture: the uploaded texture, or None for none."""
        self._tick(inst, params)
        frame = None
        m, t = self.media, self.transport
        if self.ready and m is not None and not m.error and m.frames:
            heading = t.heading()
            if params["follow"] and self.graph.show.rate < 0:     # a show playing backwards
                heading = -heading
            self.player.want(m.index_at(t.position), heading)
            frame = self.player.latest()
        if frame is not None and self.uploaded != (m, frame[0]):
            self.pixels.write(self.graph.ctx, frame[1])
            self.uploaded = (m, frame[0])
            self._pictures += 1
        texture = self.pixels.texture
        return texture if frame is not None and texture is not None else None

    def hold_key(self, inst):
        texture = self._frame(inst, self.graph.values(inst))
        self._got = (self.graph.frame, texture)
        return self._pictures, None if texture is None else texture.size

    def uniforms(self, params, unit):
        got, self._got = self._got, None
        texture = got[1] if got is not None and got[0] == self.graph.frame else self._frame(self._owner(), params)
        (texture or self.graph.empty).use(unit)
        size = texture.size if texture is not None else (1, 1)
        return {"source_frame": unit, "source_size": (float(size[0]), float(size[1])),
                "source_live": int(texture is not None), "source_top_first": 1}

    def port_uniforms(self, inst, params, unit, index):
        return {}

    def after(self, inst, params, on_air):
        pass

    def idle(self, inst):
        self._tick(inst, self.graph.values(inst))

    def reset(self):
        """After the warm-up: play from where a fresh patch would."""
        self._time = None
        self.transport.restart()

    def take_over(self, old):
        """Carry on with the old service's file, play head and Measurements (a live edit)."""
        self.pixels.release()
        for k in ("media", "player", "out", "transport", "opened", "ready", "pixels", "uploaded",
                  "_fired", "_scrub", "_time"):
            setattr(self, k, getattr(old, k))
        old._handed = True
        old.pixels = PixelUpload(_linear)
        if old.name is not None:
            self._offer(old.name)           # owned by this service now: old's release keeps them

    def report(self):
        """{"status", "error", "kind", "playing"} for the page."""
        m = self.media
        if m is None:
            return {"status": "", "error": None, "kind": None}
        error = m.error or (self.player.error if self.player else None) or (self.out.error if self.out else None)
        return {"status": m.describe(), "error": error, "kind": m.kind, "playing": self.transport.playing}

    def _close(self):
        if self.player is not None:
            self.player.stop()
        if self.out is not None:
            self.out.close()
        self.media = self.player = self.out = None

    def release(self):
        if not self._handed:
            self._close()
        self.graph.measurements.withdraw(self)
        self.pixels.release()


def _linear(texture):
    texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
