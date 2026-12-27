"""The TextPlus module's service ("services": ["text_plus"]): several lines of text with simple
rich-text markup, drawn over a transparent canvas.

The markup, within a line (a line never styles the next):
  **bold**  *italic*  __underline__
  [red]coloured[/]     a colour by name or as [#ff8800] (Pillow's ImageColor); they nest
  # big line           "# " or "## " before a line makes it bigger (HEADINGS)
  \\*                   a backslash before * _ [ ] # or \\ draws that character
What isn't a pair is drawn as typed, so "5 * 3" and "[DJ]" need no backslash.

The text is drawn by Pillow (FreeType) in the font named by `font` (fonts.py), with its own Bold
and Italic faces where installed and imitations where not, only when what it shows changes (the
text, font, size, spacing, alignment, colour or canvas): the shader places it (`offset_x`,
`offset_y`, `align`) and fades it (`opacity`). `size` is a plain line's height as a share of the
canvas's height; a block wider or taller than FIT of the canvas is drawn smaller to fit.

A long text takes some hundred ms to draw, so only the first drawing, with nothing to show
meanwhile, is done on the frame thread: a change is drawn on a thread of its own (_DRAWER), the
old picture showing until the new one is ready. Pillow holds the GIL a line at a time, so a frame
waits for one line at most.

Sets:
  sampler2D text_frame   sRGB premultiplied RGBA8, its first row the top (1x1 black before one)
  int text_live          1 when there is text to show
  vec2 text_tex_size     the texture's width, height in px (canvas px: it is drawn 1:1)
  vec2 text_box          the block's box on the canvas, px
  float text_pad         the texture's margin round the box, px
"""
import math
import re
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import wait
from functools import partial
from typing import NamedTuple

import moderngl
import numpy as np
from PIL import Image
from PIL import ImageChops
from PIL import ImageColor
from PIL import ImageDraw

from . import fonts as fonts_module
from .countdown import load_font

HEADINGS = {"#": 1.6, "##": 1.3}    # a line's size, against a plain one's
FIT = 0.95                          # the share of the canvas the block may take, each way
PAD = 0.35                          # the texture's margin round the box, a share of a plain line
SHEAR = 0.21                        # an imitation italic's lean, px across per px up
EMBOLDEN = 0.028                    # an imitation bold's stroke, a share of the font size
_STYLES = (" Bold Italic", " Bold Oblique", " Bold", " Italic", " Oblique")
_TOKEN = re.compile(r"\\[*_\[\]#\\]|\*\*|__|\*|\[[^\[\]]{1,24}\]")
_HEADING = re.compile(r"(##?) +")
_MARKS = {"**": "bold", "__": "underline", "*": "italic"}
_DRAWER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="text_plus")     # off the frame thread


class Run(NamedTuple):
    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    color: tuple = None             # (r, g, b) from a tag; None: the module's colour


class Line(NamedTuple):
    runs: tuple
    scale: float = 1.0


def _color(tag):
    """The (r, g, b) a tag such as "[red]" names, or None for one that names no colour."""
    try:
        return ImageColor.getrgb(tag[1:-1])[:3]
    except ValueError:
        return None


def _line(text):
    """One line of markup as a Line."""
    scale = 1.0
    heading = _HEADING.match(text)
    if heading:
        scale, text = HEADINGS[heading.group(1)], text[heading.end():]
    tokens, at = [], 0                              # [text as typed, what it draws as, its mark]
    for m in _TOKEN.finditer(text):
        tokens.append([text[at:m.start()], text[at:m.start()], None])
        t = m.group()
        tokens.append([t, t[1:] if t[0] == "\\" else t, None])
        at = m.end()
    tokens.append([text[at:], text[at:], None])
    opened, colors = {}, []                         # a mark -> its opener's index; open colour tags'
    for k, (typed, _, _) in enumerate(tokens):
        if typed in _MARKS:
            after, before = _after(tokens, k), _before(tokens, k)
            start = opened.get(typed)
            if start is not None and before and not before.isspace() and any(t[0] for t in tokens[start + 1:k]):
                tokens[start][2], tokens[k][2] = (_MARKS[typed], True), (_MARKS[typed], False)
                del opened[typed]
            elif after and not after.isspace():
                opened[typed] = k
        elif typed == "[/]":
            if colors:
                start = colors.pop()
                tokens[start][2], tokens[k][2] = ("color", _color(tokens[start][0])), ("color", False)
        elif typed.startswith("[") and _color(typed) is not None:
            colors.append(k)
    runs, style, stack = [], {}, []
    for typed, drawn, mark in tokens:
        if mark is None:
            look = Run("", color=stack[-1] if stack else None, **style)
            if drawn:
                if runs and runs[-1]._replace(text="") == look:
                    runs[-1] = runs[-1]._replace(text=runs[-1].text + drawn)
                else:
                    runs.append(look._replace(text=drawn))
        elif mark[0] != "color":
            style[mark[0]] = mark[1]
        elif mark[1] is False:
            stack.pop()
        else:
            stack.append(mark[1])
    return Line(tuple(runs), scale)


def _after(tokens, k):
    """The first character typed after token k, or ""."""
    return next((t[0][0] for t in tokens[k + 1:] if t[0]), "")


def _before(tokens, k):
    """The last character typed before token k, or ""."""
    return next((t[0][-1] for t in reversed(tokens[:k]) if t[0]), "")


def parse(text):
    """`text` as its Lines of Runs (the markup in the module docstring)."""
    return [_line(line.expandtabs(4)) for line in str(text).split("\n")]


def faces(find, name):
    """{(bold, italic): (path, face index)} of the font named `name`'s installed faces, by
    find(a face's name) -> that or None. A style missing from the result is imitated."""
    family, own = str(name).strip(), ""
    for style in _STYLES:
        if family.casefold().endswith(style.casefold()):
            family, own = family[:-len(style)], style
            break
    base_bold, base_italic = "Bold" in own, "Italic" in own or "Oblique" in own
    if find(name) is None:
        return {}
    out = {(False, False): find(name)}
    for bold, italic in ((True, False), (False, True), (True, True)):
        b, i = base_bold or bold, base_italic or italic
        for slant in (("Italic", "Oblique") if i else ("",)):
            spec = find(" ".join(p for p in (family, "Bold" if b else "", slant) if p))
            if spec is not None:
                out[(bold, italic)] = spec
                break
    return out


class _Setter:
    """The fonts one drawing uses, loaded once each: run(run, em) -> (font, stroke, shear)."""

    def __init__(self, specs):
        self.specs, self._loaded = specs, {}

    def font(self, spec, em):
        key = (spec, round(em, 2))
        if key not in self._loaded:
            self._loaded[key] = load_font(spec, em)
        return self._loaded[key]

    def run(self, run, em):
        spec = self.specs.get((run.bold, run.italic))
        stroke, shear = 0, 0.0
        if spec is None:            # no such face: the nearest there is, made to look it
            bold = self.specs.get((run.bold, False)) if run.bold else None
            italic = self.specs.get((False, run.italic)) if run.italic else None
            spec = bold or italic or self.specs.get((False, False))
            if run.bold and not bold:
                stroke = max(1, int(round(em * EMBOLDEN)))
            if run.italic and (bold or not italic):
                shear = SHEAR
        return self.font(spec, em), stroke, shear


def _measure(lines, setter, em, spacing):
    """The block at font size `em`: (width, height, [(line, em, x-advances, top, ascent, width)])."""
    out, top, width, height = [], 0.0, 0.0, 0.0
    for line in lines:
        line_em = em * line.scale
        ascent, descent = setter.font(setter.specs.get((False, False)), line_em).getmetrics()
        advances = [setter.run(r, line_em)[0].getlength(r.text) + 2 * setter.run(r, line_em)[1] for r in line.runs]
        out.append((line, line_em, advances, top, ascent, sum(advances)))
        width, height = max(width, sum(advances)), top + ascent + descent
        top += (ascent + descent) * spacing
    return width, height, out


def render(lines, specs, px, color, align, spacing, most):
    """`lines` (parse's) drawn: (uint8 RGBA array, sRGB premultiplied, rows from the top; layout),
    where layout is {"box": (width, height), "pad": margin} in canvas px. specs: faces()'s (empty:
    Pillow's own font); px: a plain line's height; color: (r, g, b) where no tag says; align:
    "left", "center" or "right", each line in the box; spacing: a line's pitch over its height;
    most: (width, height) the block is shrunk to fit."""
    setter = _Setter(specs)
    ascent, descent = setter.font(specs.get((False, False)), px).getmetrics()
    em = px * px / max(1, ascent + descent)             # the font size whose line is px tall
    width, height, placed = _measure(lines, setter, em, spacing)
    for _ in range(3):                                  # hinting keeps a font's size from scaling exactly
        fit = min(1.0, most[0] / max(width, 1.0), most[1] / max(height, 1.0))
        if fit > 0.995:
            break
        em, px = em * fit, px * fit
        width, height, placed = _measure(lines, setter, em, spacing)
    pad = int(math.ceil(PAD * max(px, 1.0)))
    size = (int(math.ceil(width)) + 2 * pad, int(math.ceil(height)) + 2 * pad)
    masks = {}                                          # a colour -> its coverage, drawn into by its runs
    share = {"left": 0.0, "center": 0.5, "right": 1.0}[align]
    for line, line_em, advances, top, ascent, line_width in placed:
        x, baseline = pad + share * (width - line_width), pad + int(round(top)) + ascent
        for run, advance in zip(line.runs, advances):
            key = tuple(run.color or color)
            if key not in masks:
                masks[key] = Image.new("L", size, 0)
            _draw_run(masks[key], run, setter.run(run, line_em), line_em, x, baseline, advance)
            x += advance
    image = np.zeros((size[1], size[0], 4), np.uint8)
    for rgb, mask in masks.items():
        box = mask.getbbox()                            # its colour's ink: the rest isn't gone over
        if box is None:
            continue
        left, upper, right, lower = box
        cover = np.asarray(mask.crop(box))
        part = image[upper:lower, left:right]
        here = cover > part[..., 3]
        part[..., 3][here] = cover[here]
        part[..., :3][here] = (cover[here][:, None] * (np.array(rgb) / 255.0) + 0.5).astype(np.uint8)
    return image, {"box": (width, height), "pad": float(pad)}


def _draw_run(mask, run, look, em, x, baseline, advance):
    """Draw `run` (look: _Setter.run's) into `mask` from x on `baseline`."""
    font, stroke, shear = look
    ascent, descent = font.getmetrics()
    # an imitation italic is drawn on a piece of its own, to lean it: its place in the mask
    left, top = 0, 0
    layer = mask
    if shear:
        room = int(math.ceil(em))
        left, top = max(0, int(x) - room), max(0, baseline - ascent - room)
        right = min(mask.width, int(x + advance) + 2 * room)
        layer = Image.new("L", (right - left, min(mask.height, baseline + descent + room) - top), 0)
    x, baseline = x - left, baseline - top
    pen = ImageDraw.Draw(layer)
    pen.text((x + stroke, baseline), run.text, font=font, fill=255, anchor="ls", stroke_width=stroke, stroke_fill=255)
    if run.underline:
        thick = max(1, int(round(em * 0.06)))
        under = baseline + max(2, int(round(em * 0.1)))
        pen.rectangle((round(x), under, round(x + advance) - 1, under + thick - 1), fill=255)
    if shear:                                           # leaning about the baseline
        layer = layer.transform(layer.size, Image.Transform.AFFINE, (1, shear, -shear * baseline, 0, 1, 0),
                                resample=Image.Resampling.BILINEAR)
        box = (left, top, left + layer.width, top + layer.height)
        mask.paste(ImageChops.lighter(mask.crop(box), layer), box)


class TextPlusService:
    watched = False

    def __init__(self, graph, fonts=None):
        self.graph = graph
        self.fonts = fonts_module.SYSTEM if fonts is None else fonts
        self.fonts.scan()
        self.texture = None
        self.layout = None
        self.drawn = None           # what the texture holds: the parameters it was drawn from
        self.drawing = None         # (those parameters, the error to say, a Future of render) on _DRAWER
        self.renders = 0            # how many times it has been drawn (tests, benches)
        self.error = None

    def _draw(self, params):
        text = str(params["text"])
        if not text.strip() or id(self) in self.graph.heirs:       # (an heir: the old service's picture is on its way)
            return False
        if self.drawing is not None and self.drawing[2].done():
            key, error, job = self.drawing
            self.drawing = None
            self._show(key, error, job.result)
        w, h = self.graph.size
        font = str(params["font"]).strip()
        default = font.casefold() == fonts_module.DEFAULT.casefold()
        px = round(float(params["size"]) * h, 2)
        spacing = round(float(params["line_spacing"]), 3)
        key = (text, font, default or self.fonts.ready(), px, spacing, params["align"], params["color"], (w, h))
        if key != self.drawn and self.drawing is None:     # one drawing at a time: the newest next
            specs = {} if default else faces(self.fonts.find, font)
            error = None
            if not default and not specs and self.fonts.ready():
                error = f"The font {font!r} isn't installed here: drawn in {fonts_module.DEFAULT}"
            draw = partial(render, parse(text), specs, px, ImageColor.getrgb(params["color"])[:3],
                           params["align"], spacing, (FIT * w, FIT * h))
            if self.layout is None:                        # nothing to show meanwhile: drawn now
                self._show(key, error, draw)
            else:
                self.drawing = (key, error, _DRAWER.submit(draw))
        return self.layout is not None

    def _show(self, key, error, draw):
        """Put what draw() gives (render's) on the texture, as the drawing of `key`."""
        self.drawn, self.error = key, error
        try:
            image, self.layout = draw()
            self._upload(image)
        except (OSError, ValueError, MemoryError) as e:     # a text or font Pillow can't draw
            self.error, self.layout = f"Can't draw the text: {e}", None
        self.renders += 1

    def wait(self):
        """Wait for a drawing in hand, if any: the next frame shows it (tests, benches)."""
        if self.drawing is not None:
            wait([self.drawing[2]])

    def _upload(self, image):
        h, w = image.shape[:2]
        if self.texture is None or self.texture.size != (w, h):
            if self.texture is not None:
                self.texture.release()
            self.texture = self.graph.ctx.texture((w, h), 4, dtype="f1")
            self.texture.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.texture.repeat_x = self.texture.repeat_y = False
        self.texture.write(np.ascontiguousarray(image).tobytes(), alignment=1)

    # ---------------------------------------------------------------- the service
    def uniforms(self, params, unit):
        live = self._draw(params)
        (self.texture if live else self.graph.empty).use(unit)
        layout = self.layout or {"box": (1.0, 1.0), "pad": 0.0}
        size = self.texture.size if live else (1, 1)
        return {"text_frame": unit, "text_live": int(live),
                "text_tex_size": (float(size[0]), float(size[1])),
                "text_box": tuple(float(v) for v in layout["box"]), "text_pad": float(layout["pad"])}

    def port_uniforms(self, inst, params, unit, index):
        return {}

    def after(self, inst, params, on_air):
        pass

    def holds_history(self, params):
        return False

    def idle(self, inst):
        """Off air too: a change is drawn by the time it is cut to, and for its thumbnail."""
        self._draw(self.graph.values(inst))

    def reset(self):
        pass

    def take_over(self, old):
        """Carry on with the old service's texture (a live edit)."""
        self.release()
        self.texture, self.layout, self.drawn, self.drawing, self.renders, self.error = \
            old.texture, old.layout, old.drawn, old.drawing, old.renders, old.error
        old.texture = old.drawing = None

    def report(self):
        """{"error"} for the page: why it shows nothing or not in its own font."""
        return {"error": self.error}

    def release(self):
        if self.texture is not None:
            self.texture.release()
            self.texture = None
