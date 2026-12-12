"""A Mapping's test card (#68; MagicLumenSynth#64, story 40): what its output shows in place of
the picture while its `test_card` toggle is on, for checking focus, keystone and overlap on the
projector. Drawn on the CPU once per name and size (services.MappingService keeps it):

- a dark grey ground, a white border on the output's edges and a grid of squares centred on
  the output, with a cross at its centre;
- a large circle in the middle and a small one in each corner (they turn into ellipses where the
  keystone or the projector's aspect is wrong);
- colour bars below the middle: white, yellow, cyan, green, magenta, red, blue;
- one line, "<name> · <width> x <height>", white on a black plate above the middle: the plate is
  the card's only black.

Sizes scale with the output's shorter side, so a card looks the same on any projector. Pillow's
own font draws the label (ImageFont.load_default)."""
import numpy as np
from PIL import Image, ImageDraw, ImageFont

GROUND = (52, 52, 52)
GRID = (150, 150, 150)
LINE = (255, 255, 255)
BARS = ((255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0), (255, 0, 255), (255, 0, 0), (0, 0, 255))
CELLS = 8                       # grid squares across the shorter side


def label(name, size):
    return f"{name} · {size[0]} x {size[1]}"      # the default font has no ×


def draw(name, size, label_size=None):
    """The card at `size` (width, height px): an (height, width, 4) uint8 array, sRGB, opaque,
    first row the top. Its label gives `label_size` (default `size`): the output's, for a card
    drawn smaller and scaled up."""
    w, h = size
    short = min(w, h)
    line = max(1, round(short / 540))
    img = Image.new("RGB", (w, h), GROUND)
    d = ImageDraw.Draw(img)
    cell = short / CELLS
    cx, cy = w / 2, h / 2
    for k in range(-int(w / cell) - 1, int(w / cell) + 2):          # the grid, centred
        x = round(cx + k * cell)
        if 0 <= x < w:
            d.line([(x, 0), (x, h)], fill=GRID, width=line)
    for k in range(-int(h / cell) - 1, int(h / cell) + 2):
        y = round(cy + k * cell)
        if 0 <= y < h:
            d.line([(0, y), (w, y)], fill=GRID, width=line)
    r = 0.45 * short
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=LINE, width=2 * line)
    for x, y in ((cell, cell), (w - cell, cell), (w - cell, h - cell), (cell, h - cell)):
        q = 0.75 * cell
        d.ellipse([x - q, y - q, x + q, y + q], outline=LINE, width=2 * line)
    arm = cell / 2
    d.line([(cx - arm, cy), (cx + arm, cy)], fill=LINE, width=2 * line)
    d.line([(cx, cy - arm), (cx, cy + arm)], fill=LINE, width=2 * line)
    d.rectangle([0, 0, w - 1, h - 1], outline=LINE, width=2 * line)
    x0, x1, y0 = w * 0.2, w * 0.8, cy + cell                         # the colour bars
    step = (x1 - x0) / len(BARS)
    for i, colour in enumerate(BARS):
        d.rectangle([round(x0 + i * step), round(y0), round(x0 + (i + 1) * step) - 1, round(y0 + cell) - 1],
                    fill=colour)
    font = ImageFont.load_default(size=max(6, round(short / 18)))
    text = label(name, label_size or size)
    left, top, right, bottom = d.textbbox((0, 0), text, font=font)
    pad = max(2, round(short / 90))
    tw, th = right - left, bottom - top
    px, py = cx - tw / 2, cy - cell - th / 2                         # above the middle
    d.rectangle([round(px - pad), round(py - pad), round(px + tw + pad), round(py + th + pad)], fill=(0, 0, 0))
    d.text((px - left, py - top), text, font=font, fill=LINE)
    rgb = np.asarray(img, dtype=np.uint8)
    return np.dstack([rgb, np.full((h, w), 255, np.uint8)])


def linear(srgb):
    """An sRGB uint8 RGBA array as linear premultiplied float16 (the Mapping's output's form);
    the card is opaque, so premultiplying changes nothing."""
    c = srgb[..., :3].astype(np.float32) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return np.dstack([lin, srgb[..., 3:4].astype(np.float32) / 255.0]).astype(np.float16)
