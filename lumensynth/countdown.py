"""The Countdown module's service ("services": ["countdown"]; scoobiekw/MagicLumenSynth#571): a
countdown to a time, drawn as text over a transparent canvas, then an end message.

Its `target` is a local time: "new_year" (the coming 1 January, 00:00), a date and time
("2026-12-31 23:59:30", or with a T as a datetime-local input writes it), or a time of day alone
("23:59:30": today's, or tomorrow's once today's is more than HOLD past). The end message holds
HOLD after the target before "new_year" or a time of day moves on to the next one, so the message
stays up through the night; a date and time holds it for good.

What it shows (shown()): the remaining seconds rounded up, with no unit it doesn't need:
"3d 04:05:06", "4:05:06", "5:06", then "6" under a minute; at zero, its `message`. So the last
ten seconds read 10 .. 1, and the message comes exactly at the target.

The text is drawn by Pillow (FreeType) in the font named by `font` (fonts.py: the system's
installed fonts; one not found draws in fonts.DEFAULT, and report() says so) as coverage only
(an R8 texture), only when what it shows changes (once a second, or a change of font, size or
canvas): the shader colours it (`color`, `opacity`), places it (`offset_x`, `offset_y`, `align`)
and animates the pulses, so a frame between costs a quad's sampling and nothing on the CPU. Its
line (ascent + descent) is `size` of the canvas's height; a text wider than FIT of the canvas
(less the room a pulse grows it by) is drawn smaller to fit, and a line taller than MOST_PX texture
px is drawn at that and scaled up, so a huge one costs no more to draw. Newlines become spaces.

On each of the last ten seconds (as each of 10 .. 1 appears) a pulse runs for `pulse_length`
seconds (envelope(): up in ATTACK of it, eased back): with `pulse_scale` the text grows by
`bump` and eases back, with `pulse_flash` it flashes brighter by `flash`, and with
`pulse_trigger` the Measurement "<name>/pulse" is 1 for HIGH seconds from each of those numbers'
start, and on the first frame of each whatever its age (0 otherwise), so a Trigger from it
(measure_triggers.py, rising past 0.5) fires a flash, a Take or a once modulator's mod/start ten
times, at any frame rate and pulse length. It also publishes
"<name>/remaining" (seconds, 0 at and after the target) and "<name>/ended" (1 from the target on:
a Trigger from it fires at zero). All three are clocked, so a Trigger from them needs no settling.
It counts on while idle, so its Measurements keep time off air.

Sets:
  sampler2D text_frame   the text's coverage, R8, its first row the top (1x1 black before one)
  int text_live          1 when there is text to show
  vec2 text_tex_size     the texture's width, height in px
  vec2 text_box          the text's box on the canvas (advance width x line height), canvas px
  float text_pad         the texture's margin round the box, canvas px
  float text_oversample  texture px per canvas px (drawn larger by bump, so the pulse stays sharp)
  float text_scale       the scale now: 1, or more during a pulse
  float text_flash       the flash now: 0, or more during a pulse
"""
import datetime
import math
import time

import moderngl
import numpy as np
from PIL import Image
from PIL import ImageDraw
from PIL import ImageFont

from . import fonts as fonts_module
from .measurements import SECONDS
from .measurements import UNIPOLAR

HOLD = 12 * 3600            # seconds the message holds before "new_year" or a time of day moves on
NEW_YEAR = "new_year"
LAST = 10                   # the seconds that pulse: 10 .. 1
ATTACK = 0.12               # the share of a pulse it takes to reach its peak
FIT = 0.95                  # the share of the canvas's width the widest text may take
PAD = 0.15                  # the texture's margin round the text's box, a share of its height
MOST_PX = 720               # the tallest line drawn, in texture px (larger shows scaled up)
HIGH = 0.5                  # seconds <name>/pulse stays 1 from each of the last ten numbers' start
MEASURES = (("remaining", SECONDS), ("pulse", UNIPOLAR), ("ended", UNIPOLAR))


def parse_target(text, now):
    """The local datetime `text` names (see the module docstring), given the local datetime `now`.
    ValueError if it names none."""
    s = str(text).strip()
    hold = datetime.timedelta(seconds=HOLD)
    if s.lower().replace(" ", "_") in (NEW_YEAR, "newyear"):
        return datetime.datetime((now - hold).year + 1, 1, 1)
    s = s.replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, fmt)
        except ValueError:
            pass
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            t = datetime.datetime.strptime(s, fmt).time()
        except ValueError:
            continue
        at = datetime.datetime.combine(now.date(), t)
        return at + datetime.timedelta(days=1) if now - at > hold else at
    raise ValueError(f"the target {s!r} isn't a time: new_year, 2026-12-31 23:59:30 or 23:59:30")


def shown(remaining):
    """What the countdown shows `remaining` seconds before its target, or None at and after it."""
    if remaining <= 0:
        return None
    n = math.ceil(remaining)
    days, rest = divmod(n, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, seconds = divmod(rest, 60)
    if days:
        return f"{days}d {hours:02d}:{minutes:02d}:{seconds:02d}"
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    if minutes:
        return f"{minutes}:{seconds:02d}"
    return str(seconds)


def envelope(remaining, length):
    """The pulse, 0..1, `remaining` seconds before the target: on each of the last LAST seconds,
    from when its number appears, up over ATTACK of `length` seconds and eased back over the
    rest; 0 otherwise."""
    if remaining <= 0:
        return 0.0
    n = math.ceil(remaining)
    if n > LAST or length <= 0:
        return 0.0
    t = (n - remaining) / length
    if t >= 1:
        return 0.0
    if t < ATTACK:
        return t / ATTACK
    return ((1 - t) / (1 - ATTACK)) ** 2


def load_font(spec, px):
    """A FreeTypeFont at `px` px: the file (path, face index) `spec`, or fonts.DEFAULT's for None."""
    px = max(1, int(round(px)))
    if spec is not None:
        try:
            return ImageFont.truetype(spec[0], px, index=spec[1])
        except OSError:
            pass
    return ImageFont.load_default(size=px)


def render(text, spec, px, oversample=1.0, most_width=None, most_px=MOST_PX):
    """The text drawn as coverage: (uint8 array, rows from the top; layout), where layout is
    {"box": (width, height), "pad": margin} in canvas px, the box the font's advance width by its
    line height (ascent + descent), so digits of equal advance never move the text, and
    "oversample", texture px per canvas px. Its line is `px` canvas px tall (smaller if its width
    passes `most_width`), drawn `oversample` times larger, but never more than `most_px` texture
    px tall (so a huge text costs no more than that to draw and upload: the GPU scales it up)."""
    text = " ".join(str(text).splitlines())         # one line: Pillow draws no multiline text here
    font = load_font(spec, px)
    ascent, descent = font.getmetrics()
    em = px * px / max(1, ascent + descent)         # the font size whose line is px tall
    font = load_font(spec, em)
    width = font.getlength(text)
    if most_width and width > most_width:
        em *= most_width / width
        px *= most_width / width
    scale = max(1e-3, min(oversample, most_px / max(px, 1.0)) if most_px else oversample)
    big = load_font(spec, em * scale)
    ascent, descent = big.getmetrics()
    w, h = max(1.0, big.getlength(text)), max(1, ascent + descent)
    pad = int(math.ceil(PAD * h))
    image = Image.new("L", (int(math.ceil(w)) + 2 * pad, h + 2 * pad), 0)
    ImageDraw.Draw(image).text((pad, pad + ascent), text, font=big, fill=255, anchor="ls")
    return np.asarray(image), {"box": (w / scale, h / scale), "pad": pad / scale, "oversample": scale}


class CountdownService:
    watched = False
    clock = staticmethod(time.time)         # seconds since the epoch (tests stand in for it)

    def __init__(self, graph, fonts=None):
        self.graph = graph
        self.fonts = fonts_module.SYSTEM if fonts is None else fonts
        self.fonts.scan()
        self.texture = None
        self.layout = None
        self.drawn = None           # what the texture holds: (text, font, ready, px, oversample, fit)
        self.renders = 0            # how many times it has been drawn (tests, benches)
        self.name = None            # the instance name its Measurements are under
        self.state = {}             # the last tick's: text, remaining, envelope, target, error
        self._latched = None        # the last number <name>/pulse went to 1 for

    def _owner(self):
        return next(i for i in self.graph.instances.values() if self in i.services)

    # ---------------------------------------------------------------- each frame
    def _tick(self, inst, params):
        self._offer(inst.name)
        now = float(self.clock())
        local = datetime.datetime.fromtimestamp(now)
        try:
            target = parse_target(params["target"], local)
        except ValueError as e:
            self.state = {"text": None, "error": str(e), "target": None, "remaining": 0.0, "envelope": 0.0}
            self.graph.measurements.publish({f"{self.name}/{k}": 0.0 for k, _ in MEASURES})
            return
        remaining = max(0.0, target.timestamp() - now)
        text = shown(remaining)
        ended = text is None
        if ended:
            text = str(params["message"])
        env = 0.0 if ended else envelope(remaining, float(params["pulse_length"]))
        self.state = {"text": text, "error": None, "target": target, "remaining": remaining, "envelope": env,
                      "ended": ended}
        self.graph.measurements.publish({f"{self.name}/remaining": remaining,
                                         f"{self.name}/pulse": self._step(remaining) if params["pulse_trigger"] else 0.0,
                                         f"{self.name}/ended": float(ended)})

    def _step(self, remaining):
        """<name>/pulse: 1 for HIGH seconds from the start of each of the last LAST numbers, and on
        the first tick of each whatever its age, so a slow frame never skips one; else 0."""
        n = math.ceil(remaining) if remaining > 0 else 0
        if not 1 <= n <= LAST:
            return 0.0
        fresh, self._latched = n != self._latched, n
        return 1.0 if fresh or n - remaining < HIGH else 0.0

    def _offer(self, name):
        if name == self.name:
            return
        store = self.graph.measurements
        for k, polarity in MEASURES:
            store.offer(f"{name}/{k}", k, polarity, group=name, owner=self, clocked=True)
        if self.name is not None:
            store.withdraw(self, [f"{self.name}/{k}" for k, _ in MEASURES])
        self.name = name

    def _draw(self, params):
        text = self.state.get("text")
        if not text or not text.strip():
            return False
        w, h = self.graph.size
        px = float(params["size"]) * h
        oversample = 1.0 + (float(params["bump"]) if params["pulse_scale"] else 0.0)
        most_width = FIT * w / (1.0 if self.state.get("ended") else oversample)    # room to grow in a pulse
        font = str(params["font"]).strip()
        default = font.casefold() == fonts_module.DEFAULT.casefold()
        key = (text, font, default or self.fonts.ready(), round(px, 2), oversample, round(most_width, 2))  # again once the scan is done
        if key != self.drawn:
            spec = None if default else self.fonts.find(font)
            try:
                image, layout = render(text, spec, px, oversample, most_width=most_width)
            except (OSError, ValueError) as e:          # a text or font Pillow can't draw
                self.state["error"] = f"Can't draw {text!r}: {e}"
                return False
            self._upload(image)
            self.layout, self.drawn = layout, key
            self.renders += 1
        return True

    def _upload(self, image):
        h, w = image.shape
        if self.texture is None or self.texture.size != (w, h):
            if self.texture is not None:
                self.texture.release()
            self.texture = self.graph.ctx.texture((w, h), 1, dtype="f1")
            self.texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.texture.repeat_x = self.texture.repeat_y = False
        self.texture.write(np.ascontiguousarray(image).tobytes(), alignment=1)

    # ---------------------------------------------------------------- the service
    def uniforms(self, params, unit):
        self._tick(self._owner(), params)
        live = self._draw(params) and self.texture is not None
        (self.texture if live else self.graph.empty).use(unit)
        env = self.state.get("envelope", 0.0)
        layout = self.layout or {"box": (1.0, 1.0), "pad": 0.0}
        size = self.texture.size if live else (1, 1)
        return {"text_frame": unit, "text_live": int(live),
                "text_tex_size": (float(size[0]), float(size[1])),
                "text_box": tuple(float(v) for v in layout["box"]), "text_pad": float(layout["pad"]),
                "text_oversample": float(layout.get("oversample", 1.0)),
                "text_scale": 1.0 + (float(params["bump"]) * env if params["pulse_scale"] else 0.0),
                "text_flash": float(params["flash"]) * env if params["pulse_flash"] else 0.0}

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
        """Carry on with the old service's texture and Measurements (a live edit)."""
        self.texture, self.layout, self.drawn, self.renders = old.texture, old.layout, old.drawn, old.renders
        self.state, self._latched = old.state, old._latched
        old.texture = None
        if old.name is not None:
            self._offer(old.name)

    def report(self):
        """{"status", "error", "target"} for the page: what it counts to, and why it shows nothing
        or not in its own font."""
        s, target = self.state, self.state.get("target")
        if target is None:
            return {"status": "", "error": s.get("error"), "target": None}
        when = target.strftime("%a %d %b %Y %H:%M:%S")
        status = (f"Counting down to {when}" if s["remaining"] > 0 else f"Reached {when}: showing the message")
        error = s.get("error")
        drawn = self.drawn
        if error is None and drawn is not None and drawn[1].casefold() != fonts_module.DEFAULT.casefold() and drawn[2] \
                and self.fonts.find(drawn[1]) is None:
            error = f"The font {drawn[1]!r} isn't installed here: drawn in {fonts_module.DEFAULT}"
        return {"status": status, "error": error, "target": target.strftime("%Y-%m-%dT%H:%M:%S")}

    def release(self):
        self.graph.measurements.withdraw(self)
        if self.texture is not None:
            self.texture.release()
            self.texture = None
