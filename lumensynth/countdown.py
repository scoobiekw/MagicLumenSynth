"""The Countdown module's service ("services": ["countdown"]; scoobiekw/MagicLumenSynth#571): a
countdown to a time, drawn as text over a transparent canvas, then an end message that comes in
with an entrance.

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
(an R8 texture with mipmaps), only when what it shows changes (once a second, or a change of
font, size or canvas): the shader colors it (`color`, `opacity`), fills its letters with the
Picture wired in (`fill_message`, `fill_numbers`; fitted to the text's box and laid over
`color`), places it (`offset_x`, `offset_y`, `align`) and moves it, so a frame between costs a
few texture reads a pixel and nothing on the CPU. A message may hold several lines, lined up
with each other as `align` says, each `line_spacing` line heights below the one before (1: the
lines touch, top to bottom). `size` is one line's height (ascent + descent), a share of the
canvas's; a block wider than FIT of the canvas (numbers: less the room a pulse grows them by),
or a block of several lines taller than FIT of it, is drawn smaller to fit, and a line taller
than MOST_PX texture px is drawn at that and scaled up, so a huge one costs no more to draw.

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

The message's `entrance` (entrance()) takes `entrance_length` seconds from the target: a pulse
grows it in past its size and settles, a spin flips it like a coin, in perspective, about the
upright middle line of its box. It goes by the time since the target, so a patch opened later
shows the message standing. The Trigger `test_entrance` shows the message with its entrance for
that length and TEST_AFTER more, then the count again. It does nothing while the Countdown is on
air (an Output sends it: graph.aired), ends at once if the Countdown goes on air, gives way to the
real zero, and leaves the Measurements to the real clock.

A patch pinned to 0.1.0 (modules/countdown_0_1_0), which has no `entrance`, `test_entrance` or
Picture, shows what it did when released: its message on one line (new lines as spaces), with no
entrance and no test, its text fitted and sampled as then (no mipmaps).

Sets:
  sampler2D text_frame   the text's coverage, R8, its first row the top (1x1 black before one)
  int text_live          1 when there is text to show
  vec2 text_tex_size     the texture's width, height in px
  vec2 text_box          the text's box on the canvas (widest advance x lines' height), canvas px
  float text_pad         the texture's margin round the box, canvas px
  float text_oversample  texture px per canvas px (drawn larger by bump, so the pulse stays sharp)
  float text_scale       the scale now: 1, or more during a pulse
  float text_flash       the flash now: 0, or more during a pulse
  int text_message       1 while it shows the message (which `fill_message` fills), 0 the numbers
  float text_grow        the entrance's size: exactly 1 once the message stands
  vec2 text_turn         cos, sin of the entrance's flip: exactly (1, 0) once it stands
  float text_camera      how far the camera that sees the flip is from the text, canvas px
                         (farther for a block so tall that the flip would cut it off)
"""
import datetime
import functools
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
TEST_AFTER = 3.0            # seconds a Test entrance stays after the entrance's length
TURNS = 2                   # whole turns a spin makes
BACK = 1.70158              # ease-out back's constant, which overshoots by OVERSHOOT
OVERSHOOT = 0.1             # how far past its size a pulse entrance grows the message
LEAST_OVERSHOOT = 0.03      # and at least this much, however full the canvas
PERSPECTIVE = 3.0           # the camera's distance from a flipping message, in half its widths (see _camera)
TIGHTEST = 1.02             # the canvas is taken as at least this many times a flipping block's height
SIDES = {"left": 0.0, "center": 0.5, "right": 1.0}                  # where `align` puts a line in the box
LABELS = {"pulse_spin": "pulse + spin"}                             # the page's (app: choice_labels)
MEASURES = (("remaining", SECONDS), ("pulse", UNIPOLAR), ("ended", UNIPOLAR))


@functools.lru_cache(maxsize=64)
def _read_target(s):
    """What the target `s` names, whatever the time is now: NEW_YEAR, a datetime, a time of any day, or None."""
    if s.lower().replace(" ", "_") in (NEW_YEAR, "newyear"):
        return NEW_YEAR
    s = s.replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d"):
        try:
            return datetime.datetime.strptime(s, fmt)
        except ValueError:
            pass
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.datetime.strptime(s, fmt).time()
        except ValueError:
            pass
    return None


def parse_target(text, now):
    """The local datetime `text` names (see the module docstring), given the local datetime `now`.
    ValueError if it names none."""
    s = str(text).strip()
    hold = datetime.timedelta(seconds=HOLD)
    named = _read_target(s)         # (asked every frame: reading a date takes longer than all the rest)
    if named is None:
        raise ValueError(f"the target {s.replace('T', ' ')!r} isn't a time: new_year, 2026-12-31 23:59:30 or 23:59:30")
    if named == NEW_YEAR:
        return datetime.datetime((now - hold).year + 1, 1, 1)
    if isinstance(named, datetime.datetime):
        return named
    at = datetime.datetime.combine(now.date(), named)
    return at + datetime.timedelta(days=1) if now - at > hold else at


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


def entrance(kind, u):
    """The message's entrance `kind` (the parameter Entrance) at the share `u` of its length since
    the message appeared: (grow, turn), its size (1 as it stands) and how far it is flipped about
    its upright middle line, in radians. From u = 1 on, and for "none", exactly (1.0, 0.0). A pulse
    grows it from nothing, past its size by OVERSHOOT, and settles (ease-out back); a spin makes
    TURNS whole turns, fast at first and landing softly (ease-out cubic)."""
    if kind == "none" or u >= 1:
        return 1.0, 0.0
    left = 1.0 - max(float(u), 0.0)
    grow = 1 - (BACK + 1) * left ** 3 + BACK * left ** 2 if kind in ("pulse", "pulse_spin") else 1.0
    turn = 2 * math.pi * TURNS * (1 - left ** 3) if kind in ("spin", "pulse_spin") else 0.0
    return grow, turn


def load_font(spec, px):
    """A FreeTypeFont at `px` px: the file (path, face index) `spec`, or fonts.DEFAULT's for None."""
    px = max(1, int(round(px)))
    if spec is not None:
        try:
            return ImageFont.truetype(spec[0], px, index=spec[1])
        except OSError:
            pass
    return ImageFont.load_default(size=px)


def render(text, spec, px, oversample=1.0, most_width=None, most_px=MOST_PX, align="left", most_height=None,
           held=True, spacing=1.0):
    """The text drawn as coverage: (uint8 array, rows from the top; layout), where layout is
    {"box": (width, height), "pad": margin} in canvas px, the box the widest line's advance width
    from its first line's top to its last's bottom (a line is ascent + descent, and the next one
    `spacing` lines below it), so digits of equal advance never move the text, and "oversample",
    texture px per canvas px. Its lines are lined up in the box as `align` says.
    A line is `px` canvas px tall (the whole block smaller if its width passes `most_width` or its
    height `most_height`), drawn `oversample` times larger, but never more than `most_px` texture
    px tall (so a huge text costs no more than that to draw and upload: the GPU scales it up).
    `held` keeps it within `most_width` and `most_height` whatever size the font rounds to."""
    lines = str(text).splitlines() or [""]
    font = load_font(spec, px)
    ascent, descent = font.getmetrics()
    em = px * px / max(1, ascent + descent)         # the font size whose line is px tall
    font = load_font(spec, em)
    width = max(font.getlength(line) for line in lines)
    tall = 1 + (len(lines) - 1) * spacing           # the block's height, in lines
    shrink = min(1.0, most_width / width if most_width and width > 0 else 1.0,
                 most_height / (px * tall) if most_height else 1.0)
    em, px = em * shrink, px * shrink
    scale = max(1e-3, min(oversample, most_px / max(px, 1.0)) if most_px else oversample)
    big = load_font(spec, em * scale)
    ascent, descent = big.getmetrics()
    step = max(1, ascent + descent)
    widths = [big.getlength(line) for line in lines]
    w, h = max(1.0, *widths), step * tall
    # a font's size is a whole number of px, so a small one can come out wider than asked: held
    drawn = max(scale, w / most_width if held and most_width else 0.0,
                h / most_height if held and most_height else 0.0)
    pad = int(math.ceil(PAD * step))
    image = Image.new("L", (int(math.ceil(w)) + 2 * pad, int(math.ceil(h)) + 2 * pad), 0)
    draw = ImageDraw.Draw(image)
    for k, (line, own) in enumerate(zip(lines, widths)):
        if line:
            top = pad + round(k * step * spacing)
            draw.text((pad + SIDES[align] * (w - own), top + ascent), line, font=big, fill=255, anchor="ls")
    return np.asarray(image), {"box": (w / drawn, h / drawn), "pad": pad / drawn, "oversample": drawn}


class CountdownService:
    watched = False
    clock = staticmethod(time.time)         # seconds since the epoch (tests stand in for it)

    def __init__(self, graph, fonts=None):
        self.graph = graph
        self.fonts = fonts_module.SYSTEM if fonts is None else fonts
        self.fonts.scan()
        self.texture = None
        self.layout = None
        self.drawn = None           # what the texture holds: (text, font, ready, px, oversample, fit, align, .., spacing)
        self.renders = 0            # how many times it has been drawn (tests, benches)
        self.name = None            # the instance name its Measurements are under
        self.state = {}             # the last tick's: text, remaining, envelope, target, error, since
        self.timer_now = None       # what the stage timer page counts (now_playing.timers): a new one each tick, any thread may read it
        self._latched = None        # the last number <name>/pulse went to 1 for
        self._fired = None          # Test entrance's count as last seen
        self._tested = None         # when the Test entrance playing now began (clock()), or None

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
            self._fired, self._tested, self.timer_now = params.get("test_entrance"), None, None
            self.graph.measurements.publish({f"{self.name}/{k}": 0.0 for k, _ in MEASURES})
            return
        zero = target.timestamp()
        self.timer_now = {"name": inst.name, "at": zero, "message": str(params["message"])}
        remaining = max(0.0, zero - now)
        text = shown(remaining)
        ended = text is None
        env = 0.0 if ended else envelope(remaining, float(params["pulse_length"]))
        self.graph.measurements.publish({f"{self.name}/remaining": remaining,
                                         f"{self.name}/pulse": self._step(remaining) if params["pulse_trigger"] else 0.0,
                                         f"{self.name}/ended": float(ended)})
        since = now - zero if ended else None               # the message's entrance goes by this
        tested = self._test(inst, params, now, zero)        # what is drawn only: the above is the real clock's
        if tested is not None:
            ended, env, since = True, 0.0, tested
        if ended:
            text = str(params["message"])
        self.state = {"text": text, "error": None, "target": target, "remaining": remaining, "envelope": env,
                      "ended": ended, "since": since}

    def _test(self, inst, params, now, zero):
        """Seconds since the Test entrance playing now began, or None. A press starts one, unless the
        Countdown is on air (an Output sends it), which also ends a running one at once. It ends
        the entrance's length and TEST_AFTER after it began, or as the real zero comes."""
        if "test_entrance" not in params:           # 0.1.0
            self._fired = self._tested = None
            return None
        count = params["test_entrance"]
        pressed, self._fired = self._fired is not None and count != self._fired, count
        if inst.id in self.graph.aired:
            self._tested = None
        elif pressed:
            self._tested = now
        if self._tested is not None:
            lasts = float(params["entrance_length"]) + TEST_AFTER
            if not 0 <= now - self._tested < lasts or self._tested < zero <= now:
                self._tested = None
        return None if self._tested is None else now - self._tested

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
        released = "entrance" not in params             # 0.1.0: one line, fitted and sampled as released
        if released:
            text = " ".join(text.splitlines())
        w, h = self.graph.size
        px = float(params["size"]) * h
        oversample = 1.0 + (float(params["bump"]) if params["pulse_scale"] else 0.0)
        most_width = FIT * w / (1.0 if self.state.get("ended") else oversample)    # room to grow in a pulse
        lines = len(text.splitlines())
        most_height = None if released else h if lines == 1 else FIT * h    # one line is `size`, up to all of it
        align = params["align"] if lines > 1 else "left"       # it moves a single line's box, not the drawing
        spacing = round(float(params["line_spacing"]), 3) if lines > 1 else 1.0    # (0.1.0, always one line, has none)
        font = str(params["font"]).strip()
        default = font.casefold() == fonts_module.DEFAULT.casefold()
        key = (text, font, default or self.fonts.ready(), round(px, 2), oversample,    # again once the scan is done
               (round(most_width, 2), most_height), align, released, spacing)
        if key != self.drawn:
            spec = None if default else self.fonts.find(font)
            try:
                image, layout = render(text, spec, px, oversample, most_width=most_width, align=align,
                                       most_height=most_height, held=not released, spacing=spacing)
            except (OSError, ValueError) as e:          # a text or font Pillow can't draw
                self.state["error"] = f"Can't draw {text!r}: {e}"
                return False
            self._upload(image, mipmaps=not released)
            self.layout, self.drawn = layout, key
            self.renders += 1
        return True

    def _upload(self, image, mipmaps):
        h, w = image.shape
        if self.texture is None or self.texture.size != (w, h):
            if self.texture is not None:
                self.texture.release()
            self.texture = self.graph.ctx.texture((w, h), 1, dtype="f1")
            self.texture.repeat_x = self.texture.repeat_y = False
        self.texture.write(np.ascontiguousarray(image).tobytes(), alignment=1)
        if mipmaps:                                 # for a message flipping edge on (the shader)
            self.texture.build_mipmaps()
        self.texture.filter = (moderngl.LINEAR_MIPMAP_LINEAR if mipmaps else moderngl.LINEAR, moderngl.LINEAR)
        self.texture.anisotropy = 16.0 if mipmaps else 1.0

    # ---------------------------------------------------------------- the service
    def uniforms(self, params, unit):
        self._tick(self._owner(), params)
        live = self._draw(params) and self.texture is not None
        (self.texture if live else self.graph.empty).use(unit)
        env = self.state.get("envelope", 0.0)
        layout = self.layout or {"box": (1.0, 1.0), "pad": 0.0}
        size = self.texture.size if live else (1, 1)
        box = tuple(float(v) for v in layout["box"])
        grow, turn = self._entrance(params, box)
        return {"text_message": int(bool(self.state.get("ended"))), "text_grow": grow,
                "text_turn": (1.0, 0.0) if turn == 0 else (math.cos(turn), math.sin(turn)),
                "text_camera": self._camera(box, grow),
                "text_frame": unit, "text_live": int(live),
                "text_tex_size": (float(size[0]), float(size[1])),
                "text_box": box, "text_pad": float(layout["pad"]),
                "text_oversample": float(layout.get("oversample", 1.0)),
                "text_scale": 1.0 + (float(params["bump"]) * env if params["pulse_scale"] else 0.0),
                "text_flash": float(params["flash"]) * env if params["pulse_flash"] else 0.0}

    def _entrance(self, params, box):
        """entrance() now, its overshoot held to what the canvas has room for round the `box`."""
        since = self.state.get("since")
        if since is None or "entrance" not in params:
            return 1.0, 0.0
        grow, turn = entrance(params["entrance"], since / float(params["entrance_length"]))
        if grow > 1:
            w, h = self.graph.size
            room = max(LEAST_OVERSHOOT, min(w / box[0], h / box[1]) - 1)
            grow = 1 + (grow - 1) * min(1.0, room / OVERSHOOT)
        return grow, turn

    def _camera(self, box, grow):
        """How far the camera that sees a flip is from the text: PERSPECTIVE half widths of the `box`,
        or farther (a weaker perspective) for a block so tall that its near edge would leave the canvas."""
        room = max(TIGHTEST, self.graph.size[1] / (box[1] * max(grow, 1.0)))
        return max(1.0, box[0] / 2 * max(PERSPECTIVE, room / (room - 1)))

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
        if self.texture is not None:                # the warm-up's
            self.texture.release()
        self.texture, self.layout, self.drawn, self.renders = old.texture, old.layout, old.drawn, old.renders
        self.state, self._latched = old.state, old._latched
        self._fired, self._tested = old._fired, old._tested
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
