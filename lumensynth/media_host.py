"""The Media module's service ("services": ["media"]; scoobiekw/MagicLumenSynth#218): plays the
file its `file` parameter names (media.py) and binds the frame at the play head for its pass, as
the source services do (services.py, "texture_in, ndi, camera"), so shaders/LumenSource.glsl
places it with `fit`. Sets source_frame, source_size, source_live, source_top_first (1) and
source_ycocg (1 for a HAP Q clip's compressed frames, whose colour the shader turns into RGB).

Each frame (run or idle: by default a Media keeps playing off air, so its Measurements keep time;
only the upload waits until it runs) it:
- opens the file again when `file` (or `sequence_fps`, for a folder) changes, on a thread of its
  own; until it is open, or if it won't open, it shows nothing and says why (report());
- fires its Triggers: play and pause set `playing`; stop pauses at the start; restart goes to the
  start and plays. The start is `in` heading forwards and `out` heading backwards. With `once`,
  playing at its end starts it again. play_forwards and play_backwards play that way: they set
  `speed`'s sign and keep its size, but do nothing where its Range in the patch has no such speed;
- steps its Transport (media.Transport) by the frame's time at `speed` (negative: backwards),
  with `loop`, between `in` and `out`; with `sync` on, `in`..`out` lasts `beats` beats of the
  master clock, times `speed`. A move of `scrub` jumps there. `once` reaching its end sets
  `playing` off;
- does as `off_air` says while no Output sends its picture (Graph.aired, the tally's on air: a clip
  in a fade is on air, one on a Bus router's Preview isn't; scoobiekw/MagicLumenSynth#904): with
  "continue" it plays on, undecoded. "stop" puts it at its start, "pause" leaves it where it is, and
  both hold it there, with the frame it will show decoded, until it is back on air: that first
  frame shows the held place. They never change `playing`, but for a `once` that played to its
  end by itself: "stop" sets it playing again, to play from its start. Not with `follow` on,
  nor for an audio file. A Take of a Bus router with restart_same on that has the clip on
  Program and Preview both cuts from it to itself (Graph.recut): "stop" plays it from its start,
  on that frame, and "pause" and "continue" carry on;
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
  and uploads the nearest one decoded when it has changed (a HAP clip's as the compressed
  texture it is, where the card takes those: pixel_upload.py). An audio file plays out through
  AudioOut at `volume`.

It is still (services.Service.still, graph.may_hold): it does that frame's work in hold_key,
before the graph decides whether its pass runs, and the key changes only when another frame was
uploaded, or it starts or stops showing one. So paused, on a still image, or on a video slower
than the show (a 30 fps clip at 60), its instance and what reads it keep last frame's picture.
"""
import moderngl

from . import audio
from . import media
from . import now_playing
from . import pixel_upload
from .measurements import SECONDS
from .measurements import UNIPOLAR
from .pixel_upload import PixelUpload

MEASURES = (("total", SECONDS), ("remaining", SECONDS), ("position", SECONDS), ("progress", UNIPOLAR))
LEVEL = "level"
TRIGGERS = ("play", "pause", "stop", "restart", "play_forwards", "play_backwards")
HOLDS = ("stop", "pause")   # the off_air choices that hold the play head off air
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
        self.ycocg = False          # the texture's colour is YCoCg (HAP Q)
        self._fired = None          # the Triggers' counts as last seen
        self._scrub = None          # scrub as last seen
        self._time = None           # the frame time last stepped to
        self._held = None           # the off_air choice (HOLDS) holding the play head, or None
        self._ended = False         # `once` played to its end and switched `playing` off, nobody since
        self._settled = None        # the parameters as of the last frame, once the file is open and as they say
        self._published = None      # what its Measurements and playing_now were last worked out from
        self.state = "stop"         # what the page's transport bar lights: forwards, backwards, pause or stop
        self.playing_now = None     # now_playing.times' as of the last frame, a new one each: any thread may read it
        self._handed = False        # take_over gave its player to a new service
        self._pictures = 0          # counts the frames uploaded: hold_key's
        self._got = None            # (Graph.frame, texture or None) hold_key's frame showed

    def _owner(self):
        return next(i for i in self.graph.instances.values() if self in i.services)

    # ---------------------------------------------------------------- each frame
    def _tick(self, inst, params):
        dt = 0.0 if self._time is None else min(max(self.graph.frame_time - self._time, 0.0), MAX_STEP)
        self._time = self.graph.frame_time
        if params == self._settled and inst.name == self.name:      # nothing was set: the play head only moves
            if params["sync"]:
                self.transport.rate = self._rate(params)            # the tempo moves by itself
            self._play_on(inst, params, dt, bool(params["playing"]))
            return
        seen = params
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
        waiting = self._held == "stop" and t.position == t.start()
        t.loop = params["loop"]
        t.set_points(params["in_point"], params["out_point"])
        play, pause, stop, restart, forwards, backwards = fired
        if (forwards or backwards) and not params["follow"]:
            if self._turn(inst, -1 if backwards else 1):
                params = {**params, "speed": inst.values.current(inst.manifest.parameter("speed"))}
                t.bounce = 1                # ping-pong's leg back would head the other way
                play = True
        t.rate = self._rate(params)
        if waiting:
            t.restart()                     # its start has moved (a point, or which way it plays): there
        playing = bool(params["playing"])
        if pause or stop:
            self._ended = False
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
        self._settled = seen if self.ready else None
        self._play_on(inst, params, dt, playing)

    def _play_on(self, inst, params, dt, playing):
        """The rest of a frame, with the play head set up as the parameters say: hold it or move it on,
        and say where it is. `playing`: whether it is asked to play."""
        m, t = self.media, self.transport
        if params["playing"]:
            self._ended = False
        ok = self.ready and not m.error
        show = self.graph.show
        if params["follow"]:                # the show's Transport says where it is (graph.show)
            self._held = None
            t.playing = show.playing and ok
            self._light(t, show.playing, -1 if show.rate < 0 else 1)
            if ok:
                elapsed = show.position - float(params["start_at"])
                t.place(elapsed)
                past = t.loop == "once" and elapsed * abs(t.rate) > t.span
                outside = None if elapsed >= 0 and not past else "ended" if past == (show.rate >= 0) else "waiting"
                self._publish(m, t, t.playing, params, show.rate, outside=outside, bypassed=self.graph.bypassed(inst))
            return
        choice = self._choice(params)
        held = choice if inst.id not in self.graph.aired else None
        again = choice == "stop" and not self._held and inst.id in self.graph.recut     # on air, cut to again
        if held == "stop" and self._held != "stop" or again:
            t.restart()
            playing, self._ended = playing or self._ended, False
        if held or self._held or again:     # back on air, its first frame shows the held place
            dt = 0.0
        self._held = held
        if playing and not t.playing and t.loop == "once" and t.measures()["remaining"] == 0:
            t.restart()                     # played to its end: play starts it again
        t.playing = playing and ok and not held
        if t.step(dt):
            playing, self._ended = False, True      # once: at its end
        if playing != bool(params["playing"]):
            inst.values.set("playing", [playing])
        self._light(t, playing)
        if ok:
            self._publish(m, t, playing, params, held=held, bypassed=self.graph.bypassed(inst))
            if held and m.frames:           # the frame it comes back on air with, ready for the cut
                self.player.want(m.index_at(t.position), t.heading())

    def _choice(self, params):
        """The off_air choice that holds the play head while it is off air (HOLDS), or None: it plays on."""
        audio_file = self.media is not None and self.media.kind == "audio"
        return params["off_air"] if params["off_air"] in HOLDS and not audio_file else None

    @staticmethod
    def _turn(inst, way):
        """Point `speed` as set (under a modulator) forwards (1) or backwards (-1), keeping its size
        (0: 1). False, and nothing changed, where its Range in the patch has no speed that way."""
        lo, hi = inst.values.range(inst.manifest.parameter("speed"))
        speed = min(max((abs(inst.values.targets["speed"]) or 1.0) * way, lo), hi)
        return speed * way > 0 and inst.values.set("speed", [speed], now=True)

    def _light(self, t, playing, way=1):
        """`state`, from the play head and whether it plays (held off air: whether it will)."""
        self.state = (("forwards" if t.heading() * way > 0 else "backwards") if playing
                      else "stop" if t.position == t.start() else "pause")

    def _rate(self, params):
        speed = float(params["speed"])
        if not params["sync"]:
            return speed
        bpm, span = float(self.graph.clock.bpm), self.transport.span
        beats = max(1.0, float(params["beats"]))
        return speed * span * bpm / (60.0 * beats) if bpm > 0 and span > 0 else speed

    def _open(self, path, fps):
        self._close()
        self.opened, self.playing_now = (path, fps), None
        self._published = None              # (it holds the Media that was: a long sound's samples)
        self.media = media.open_media(path, fps, blocks=pixel_upload.takes_blocks(self.graph.ctx))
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

    def _publish(self, m, t, playing, params, show_rate=1.0, outside=None, held=None, bypassed=False):
        """Its Measurements, its sound and what Now playing says of it. `outside`: the show it follows
        is outside its span, "waiting" on its way there or "ended" on its way off, else None; `held`:
        the off_air choice holding it; `bypassed`: its picture isn't shown."""
        now = (self.name, m, t.position, t.rate, t.bounce, t.lo, t.hi, t.loop, playing, show_rate, outside, held, bypassed)
        if now == self._published and m.kind != "audio":        # it stands where it stood
            return
        self._published = now
        measured = t.measures(show_rate)
        values = {f"{self.name}/{k}": v for k, v in measured.items()}
        self.playing_now = now_playing.times(self.name, self.opened[0], m, t, measured, playing, show_rate, outside, held,
                                             m.kind == "audio" and float(params["volume"]) > 0, bypassed)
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
            wraps_to = m.index_at(t.lo if heading > 0 else t.hi) if t.loop == "loop" else None
            self.player.want(m.index_at(t.position), heading, wraps_to)
            frame = self.player.latest()
        if frame is not None and self.uploaded != (m, frame[0]):
            self.pixels.write(self.graph.ctx, frame[1])
            self.uploaded = (m, frame[0])
            self.ycocg = isinstance(frame[1], pixel_upload.Blocks) and frame[1].ycocg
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
                "source_live": int(texture is not None), "source_top_first": 1, "source_ycocg": int(self.ycocg)}

    def port_uniforms(self, inst, params, unit, index):
        return {}

    def after(self, inst, params, on_air):
        pass

    def idle(self, inst):
        self._tick(inst, self.graph.values(inst))

    def reset(self):
        """After the warm-up: play from where a fresh patch would."""
        self._time = self._held = self._settled = self._published = None
        self.transport.restart()

    def take_over(self, old):
        """Carry on with the old service's file, play head and Measurements (a live edit)."""
        self.pixels.release()
        for k in ("media", "player", "out", "transport", "opened", "ready", "pixels", "uploaded", "ycocg",
                  "_fired", "_scrub", "_time", "_held", "_ended", "state", "playing_now"):
            setattr(self, k, getattr(old, k))
        old._handed = True
        old.pixels = PixelUpload(_linear)
        if old.name is not None:
            self._offer(old.name)           # owned by this service now: old's release keeps them

    def report(self):
        """For the page: {"status", "error", "kind", "playing"}, and its transport bar's "state"
        (forwards, backwards, pause or stop), "held" (the off_air choice holding it now, or None) and
        "slow_backwards" (a long-GOP file). Its times are its Measurements."""
        m = self.media
        bar = {"state": self.state, "held": self._held,
               "slow_backwards": m is not None and m.kind == "video" and not m.intra}
        if m is None:
            return {"status": "", "error": None, "kind": None, "playing": False, **bar}
        error = m.error or (self.player.error if self.player else None) or (self.out.error if self.out else None)
        return {"status": m.describe(), "error": error, "kind": m.kind, "playing": self.transport.playing, **bar}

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
