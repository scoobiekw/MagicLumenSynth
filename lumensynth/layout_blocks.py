"""Blocks: the controllers' layout arranged by what each part is for (scoobiekw/MagicLumenSynth#936).

A page holds Blocks and a Block holds Controls. A Block says what it plays, how its controls stand
(`arrange`), how much of the page it asks for (`size`) and whether it is on the page or opens from a
button (`show`); nothing here is an address, a script or a position the caller worked out.

- `edited` gives a Block with the user's changes to it. A change names the control it is about, so
  a control the patch gains later joins the Block, and one it loses takes nothing with it.
- `arrange` gives every Block and control its frame in an area. Where they need more room than
  there is, the least important Block becomes a popout, a button in its place, till the rest fit.

Every kind of control has the least size it can be played at and the size it would like (SIZES);
the arranger knows nothing else about kinds.
"""
import dataclasses

GAP, PAD, HEAD = 8, 8, 28                # between controls and blocks; inside a block's edge; its title's height
BUTTON = (128, 48)                       # a popout's button
FEW = 3                                  # the most steps a choice shows as buttons; one of more is a dropdown
ROW, COLUMN, GRID, FREE = ARRANGES = ("row", "column", "grid", "free")
SHARES = {"small": 1, "medium": 2, "large": 4, "fill": 8}       # of the width left over
PAGE, POPOUT = SHOWS = ("page", "popout")

# kind: (least width, height), (liked width, height), whether it stands the full height of its row
SIZES = {"fader": ((44, 120), (64, 256), True), "wheel": ((44, 120), (64, 256), True), "rocker": ((44, 120), (64, 256), True),
         "xy": ((120, 120), (256, 256), True), "joystick": ((120, 120), (256, 256), True), "color": ((194, 200), (300, 256), True),
         "button": ((64, 44), (96, 48), False), "dropdown": ((112, 44), (160, 56), False), "text": ((96, 44), (200, 44), False)}
ROOMY = 2                                # how many times the width it likes a control takes where a row has width to spare
STEP = 56                                # a choice's step, the least and what it likes


@dataclasses.dataclass(frozen=True)
class Control:
    id: str
    kind: str                            # one of SIZES, or "choice"
    name: str = ""
    steps: int = 0                       # a choice's
    size: tuple | None = None            # the user's own width and height
    at: tuple | None = None              # and place in its Block, where that is FREE

    @property
    def shown(self):
        """The kind it is drawn as: a choice is a dropdown from more than FEW steps up."""
        return ("dropdown" if self.steps > FEW else "choice") if self.kind == "choice" else self.kind

    def sizes(self):
        """(least, liked, whether it stands the full height)."""
        if self.size:
            return tuple(self.size), tuple(self.size), False
        if self.shown in ("choice", "buttons"):
            wide = STEP * max(1, self.steps)
            return (wide, 44), (wide, 48), False
        return SIZES[self.shown]


@dataclasses.dataclass(frozen=True)
class Block:
    id: str
    plays: str                           # what it follows: "module:<id>", "group:<id>", "picks:<matrix>", "source", "bus"
    controls: tuple = ()
    title: str = ""
    arrange: str = ROW
    size: str = "medium"
    show: str = PAGE
    priority: int = 0                    # the higher, the longer it stays on the page


class NoRoom(ValueError):
    """The controls can't be played at any size in the area."""


def edited(block, changes):
    """`block` with the user's `changes`: {"arrange", "size", "show", "title", "order": [control ids], "controls":
    {id: {"hidden": True, "kind", "size": [w, h], "at": [x, y], "name"}}}. A control `order` doesn't name comes
    after those it does; a change to a control the block no longer has is left alone, for when it is back."""
    per = changes.get("controls", {})
    place = {cid: k for k, cid in enumerate(changes.get("order", []))}
    kept = []
    for c in sorted(block.controls, key=lambda c: place.get(c.id, len(place))):
        mine = per.get(c.id, {})
        if not mine.get("hidden"):
            fields = {k: tuple(v) if k in ("size", "at") else v for k, v in mine.items() if k in ("kind", "size", "at", "name")}
            kept.append(dataclasses.replace(c, **fields))
    own = {k: changes[k] for k in ("arrange", "size", "show", "title") if k in changes}
    return dataclasses.replace(block, controls=tuple(kept), **own)


def _columns(block, height):
    """The block's controls as columns [[control, ...], ...] in `height`: one that stands the full height has a
    column of its own, others stand over each other as far as their least heights fit."""
    out, used = [], None
    for c in block.controls:
        (_, h), _, tall = c.sizes()
        if block.arrange == ROW and not tall and used is not None and used + GAP + h <= height:
            out[-1].append(c)
            used += GAP + h
        else:
            out.append([c])
            used = None if tall or block.arrange != ROW else h
    return out


def _lines(block, width):
    """A GRID block's controls as lines that fit `width` at their least."""
    out, used = [], 0
    for c in block.controls:
        w = c.sizes()[0][0]
        if out and used + GAP + w <= width:
            out[-1].append(c)
            used += GAP + w
        else:
            out.append([c])
            used = w
    return out


def _shared(least, liked, room):
    """Widths (or heights) between `least` and `liked` that fill `room` as far as they like, evenly."""
    out, open_ = list(least), set(range(len(least)))
    left = room - sum(least)
    while left > 0 and open_:
        each = max(1, left // len(open_))
        for k in sorted(open_):
            more = min(each, liked[k] - out[k], left)
            out[k] += max(0, more)
            left -= max(0, more)
            if out[k] >= liked[k]:
                open_.discard(k)
    return out


def _head(block):
    return HEAD if block.title else 0


def least(block, height):
    """The least width and height `block` can be played at, `height` of the page given it."""
    if block.show == POPOUT:
        return BUTTON
    inner = height - 2 * PAD - _head(block)
    sizes = [c.sizes()[0] for c in block.controls]
    if not sizes:
        w, h = BUTTON[0], 0
    elif block.arrange == FREE:
        at = [c.at or (0, 0) for c in block.controls]
        w, h = max(x + s[0] for (x, _), s in zip(at, sizes)), max(y + s[1] for (_, y), s in zip(at, sizes))
    elif block.arrange == COLUMN:
        w, h = max(s[0] for s in sizes), sum(s[1] for s in sizes) + GAP * (len(sizes) - 1)
    elif block.arrange == GRID:
        w = max(max(s[0] for s in sizes), min(4, len(sizes)) * (max(s[0] for s in sizes) + GAP) - GAP)
        lines = _lines(block, w)
        h = sum(max(c.sizes()[0][1] for c in line) for line in lines) + GAP * (len(lines) - 1)
    else:
        columns = _columns(block, inner)
        w = sum(max(c.sizes()[0][0] for c in col) for col in columns) + GAP * (len(columns) - 1)
        h = max(sum(c.sizes()[0][1] for c in col) + GAP * (len(col) - 1) for col in columns)
    return w + 2 * PAD, h + 2 * PAD + _head(block)


def _inside(block, frame):
    """{control id: its frame} for `block` standing at `frame`."""
    x, y, w, h = frame
    x, y, w, h = x + PAD, y + PAD + _head(block), w - 2 * PAD, h - 2 * PAD - _head(block)
    out = {}
    if block.arrange == FREE:
        return {c.id: (x + (c.at or (0, 0))[0], y + (c.at or (0, 0))[1], *c.sizes()[0]) for c in block.controls}
    if block.arrange in (GRID, COLUMN):
        lines = _lines(block, w) if block.arrange == GRID else [[c] for c in block.controls]
        highs = _shared([max(c.sizes()[0][1] for c in line) for line in lines], [max(c.sizes()[1][1] for c in line) for line in lines],
                        h - GAP * (len(lines) - 1)) if lines else []
        for line, high in zip(lines, highs):
            wides = _shared([c.sizes()[0][0] for c in line], [c.sizes()[1][0] for c in line], w - GAP * (len(line) - 1))
            at = x
            for c, wide in zip(line, wides):
                out[c.id] = (at, y, wide, high if not c.size else c.size[1])
                at += wide + GAP
            y += high + GAP
        return out
    columns = _columns(block, h)
    likes = [max(c.sizes()[1][0] for c in col) for col in columns]
    room = w - GAP * (len(columns) - 1)
    wides = _shared([max(c.sizes()[0][0] for c in col) for col in columns], likes, room) if columns else []
    if sum(wides) < room:                               # a row of few controls: wider ones, not an empty page
        wides = _shared(wides, [v if all(c.size for c in col) else v * ROOMY for v, col in zip(likes, columns)], room)
    for col, wide in zip(columns, wides):
        at = y
        highs = _shared([c.sizes()[0][1] for c in col], [h if c.sizes()[2] else c.sizes()[1][1] for c in col], h - GAP * (len(col) - 1))
        for c, high in zip(col, highs):
            out[c.id] = (x, at, min(wide, c.size[0]) if c.size else wide, high)
            at += high + GAP
        x += wide + GAP
    return out


def _bands(blocks, width, height):
    """`blocks` in order cut into as few bands across the page as hold them: [([block, ...], the band's height)],
    or None where no cut does."""
    for many in range(1, len(blocks) + 1):
        each = (height - GAP * (many - 1)) // many
        bands, used = [[]], 0
        for b in blocks:
            w, _ = least(b, each)
            if bands[-1] and used + GAP + w > width:
                bands.append([])
                used = 0
            used += w + (GAP if bands[-1] else 0)
            bands[-1].append(b)
        needs = [max(least(b, each)[1] for b in band) for band in bands]
        if len(bands) <= many and all(least(b, each)[0] <= width for b in blocks) and max(needs) <= each:
            spare = (height - GAP * (len(bands) - 1) - sum(needs)) // len(bands)
            return [(band, need + spare) for band, need in zip(bands, needs)]
    return None


def arrange(blocks, area):
    """Where `blocks` stand in `area` (x, y, width, height), in their order: ({block id: frame}, {(block id, control id):
    frame}, [the ids of those that are popouts, a button here]). A Block that has to give way becomes a popout, the
    lowest priority first, the last of equals; NoRoom where even their buttons don't fit."""
    x0, y0, width, height = area
    blocks = [b for b in blocks if b.controls]
    if not blocks:
        return {}, {}, []
    while (bands := _bands(blocks, width, height)) is None:
        on = [k for k, b in enumerate(blocks) if b.show == PAGE]
        if not on:
            raise NoRoom(f"{len(blocks)} blocks need more than {width} x {height}")
        k = min(on, key=lambda k: (blocks[k].priority, -k))
        blocks[k] = dataclasses.replace(blocks[k], show=POPOUT)
    frames, controls, y = {}, {}, y0
    for band, high in bands:
        needs = [least(b, high)[0] for b in band]
        shares = [0 if b.show == POPOUT else SHARES[b.size] for b in band]
        spare = width - sum(needs) - GAP * (len(band) - 1)
        x = x0
        for b, need, share in zip(band, needs, shares):
            w = need + (spare * share // sum(shares) if share else 0)
            frames[b.id] = (x, y, w, BUTTON[1] if b.show == POPOUT else high)
            if b.show == PAGE:
                controls.update({(b.id, cid): f for cid, f in _inside(b, frames[b.id]).items()})
            x += w + GAP
        y += high + GAP
    return frames, controls, [b.id for b in blocks if b.show == POPOUT]
