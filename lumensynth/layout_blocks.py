"""Blocks: the controllers' layout arranged by what each part is for (scoobiekw/MagicLumenSynth#936).

A page holds Blocks and a Block holds Controls. A Block says what it plays, how its controls stand
(`arrange`), how much of the page it asks for (`size`) and whether it is on the page or opens from a
button (`show`); nothing here is an address, a script or a position the caller worked out.

- `edited` gives a Block with the user's changes to it. A change names the control it is about, so
  a control the patch gains later joins the Block, and one it loses takes nothing with it.
- `arrange` gives every Block and control its frame in an area. Where they need more room than
  there is, the least important Block becomes a popout, a button in its place, till the rest fit.
- `filled` adds to a page with room to spare more of what its Blocks could hold, the most useful
  first; `cut` makes Blocks that fit of one that never could.

Every kind of control has the least size it can be played at and the size it would like (SIZES);
the arranger knows nothing else about kinds.
"""
import dataclasses

GAP, PAD, HEAD = 8, 8, 28                # between controls and blocks; inside a block's edge; its title's height
BUTTON = (128, 48)                       # a popout's button, where it has a place of its own
TOUCH = 44                               # nothing is lower, so neither is a band
FEW = 3                                  # the most steps a choice shows as buttons; one of more is a dropdown
ROW, COLUMN, GRID, FREE = ARRANGES = ("row", "column", "grid", "free")
FILL = "fill"
SHARES = {"tight": 0, "small": 1, "medium": 2, "large": 4, FILL: 8}   # of the width left over; FILL has its band to itself
PAGE, POPOUT = SHOWS = ("page", "popout")

# kind: (least width, height), (liked width, height), whether it stands the full height of its row
SIZES = {"fader": ((44, 120), (64, 256), True), "wheel": ((44, 120), (64, 256), True), "rocker": ((52, 120), (64, 256), True),
         "xy": ((120, 120), (256, 256), True), "joystick": ((120, 120), (256, 256), True), "color": ((194, 200), (300, 256), True),
         "button": ((64, 44), (96, 48), False), "dropdown": ((112, 56), (160, 56), False), "text": ((96, 44), (200, 44), False),
         "popout": (BUTTON, (160, 48), False), "place": ((44, 44), (96, 48), False),      # a Matrix's source button
         "strip": ((320, 44), (1008, 44), False), "panel": ((320, 240), (1008, 336), False)}  # a row, a page, someone else lays out
ROOMY = 2                                # how many times the width it likes a control takes where a row has width to spare
STEP, NAMED = 56, 20                     # a choice's step, the least and what it likes; its name's height over its steps
EASE = 0.75                              # how far from its least size to the one it likes a control stays as `filled` adds more


@dataclasses.dataclass(frozen=True)
class Control:
    id: str
    kind: str                            # one of SIZES, or "choice"
    name: str = ""
    steps: int = 0                       # a choice's
    letters: int = 0                     # of the longest text on it: a button's name, a choice's step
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
        text = 7 * self.letters + PAD
        if self.shown in ("choice", "buttons"):
            wide = max(STEP, text) * max(1, self.steps)
            return (wide, NAMED + 44), (wide, NAMED + 44), False
        least, liked, tall = SIZES[self.shown]
        wide = least[0] if tall else max(least[0], text)      # a fader's name is written smaller where it must be, a button's isn't
        return (wide, least[1]), (max(liked[0], text), liked[1]), tall

    def eased(self, ease):
        """Its size `ease` of the way from the least to the one it likes."""
        least, liked, _ = self.sizes()
        return tuple(a + round((b - a) * ease) for a, b in zip(least, liked))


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
    columns: int = 0                     # a GRID's; 0: as many as fit
    button_in: str = ""                  # as a popout, the Block its button stands in; "": a place of its own
    bare: bool = False                   # no edge drawn round it, so no room kept inside one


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


def _across_grid(block):
    """How many controls a line of a GRID or COLUMN block has; 0: as many as fit."""
    return 1 if block.arrange == COLUMN else block.columns


def _lines(block, width):
    """A GRID or COLUMN block's controls as lines."""
    many = _across_grid(block)
    if many:
        return [block.controls[k:k + many] for k in range(0, len(block.controls), many)]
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
    """Widths (or heights) between `least` and `liked` that fill `room` as far as they like, each its part of what
    it would like."""
    wants = [b - a for a, b in zip(least, liked)]
    part = min(1, max(0, room - sum(least)) / sum(wants)) if sum(wants) else 0
    return [a + int(want * part) for a, want in zip(least, wants)]


def _edges(block):
    """What a block's edge and title take of its width and height."""
    pad = 0 if block.bare else 2 * PAD
    return pad, pad + (HEAD if block.title else 0)


def least(block, height, ease=0):
    """The least width and height `block` can be played at, `height` of the page given it; `ease`: with each control
    so far towards the size it likes."""
    wide, high = _edges(block)
    sizes = [c.eased(ease) for c in block.controls]
    if block.arrange == FREE:
        at = [c.at or (0, 0) for c in block.controls]
        w, h = max(x + s[0] for (x, _), s in zip(at, sizes)), max(y + s[1] for (_, y), s in zip(at, sizes))
    elif block.arrange in (GRID, COLUMN):
        w = (_across_grid(block) or min(4, len(sizes))) * (max(s[0] for s in sizes) + GAP) - GAP
        lines = _lines(block, w)
        h = sum(max(c.eased(ease)[1] for c in line) for line in lines) + GAP * (len(lines) - 1)
    else:
        columns = _columns(block, height - high)
        w = sum(max(c.eased(ease)[0] for c in col) for col in columns) + GAP * (len(columns) - 1)
        h = max(sum(c.eased(ease)[1] for c in col) + GAP * (len(col) - 1) for col in columns)
    return w + wide, h + high


def _inside(block, frame):
    """{control id: its frame} for `block` standing at `frame`."""
    wide, high = _edges(block)
    x, y, w, h = frame
    x, y, w, h = x + wide // 2, y + high - wide // 2, w - wide, h - high
    out = {}
    if block.arrange == FREE:
        return {c.id: (x + (c.at or (0, 0))[0], y + (c.at or (0, 0))[1], *c.sizes()[0]) for c in block.controls}
    if block.arrange in (GRID, COLUMN):
        lines, many = _lines(block, w), _across_grid(block)
        highs = _shared([max(c.sizes()[0][1] for c in line) for line in lines], [max(c.sizes()[1][1] for c in line) for line in lines],
                        h - GAP * (len(lines) - 1))
        even = (w - GAP * (many - 1)) // many if many else 0
        for line, tall in zip(lines, highs):
            wides = [even] * len(line) if even else _shared([c.sizes()[0][0] for c in line], [c.sizes()[1][0] for c in line],
                                                            w - GAP * (len(line) - 1))
            at = x
            for c, each in zip(line, wides):
                out[c.id] = (at, y, *(c.size or (each, tall)))
                at += each + GAP
            y += tall + GAP
        return out
    columns = _columns(block, h)
    likes = [max(c.sizes()[1][0] for c in col) for col in columns]
    room = w - GAP * (len(columns) - 1)
    wides = _shared([max(c.sizes()[0][0] for c in col) for col in columns], likes, room)
    if sum(wides) < room:                               # a row of few controls: wider ones, not an empty page
        wides = _shared(wides, [v if all(c.size for c in col) else v * ROOMY for v, col in zip(likes, columns)], room)
    for col, each in zip(columns, wides):
        at = y
        highs = _shared([c.sizes()[0][1] for c in col], [h if c.sizes()[2] else c.sizes()[1][1] for c in col], h - GAP * (len(col) - 1))
        for c, tall in zip(col, highs):
            out[c.id] = (x, at, min(each, c.size[0]) if c.size else each, tall)
            at += tall + GAP
        x += each + GAP
    return out


def _on_page(blocks):
    """`blocks` as the page has them: a popout is its button, among the controls of the Block it names or in a place
    of its own. One with nothing in it is left out."""
    blocks = [b for b in blocks if b.controls or b.show == PAGE]
    page, popouts = {b.id for b in blocks if b.show == PAGE}, [b for b in blocks if b.show == POPOUT]
    out = []
    for b in blocks:
        if b.show == PAGE:
            out.append(dataclasses.replace(b, controls=(*b.controls, *(Control(p.id, "popout") for p in popouts if p.button_in == b.id))))
        elif b.button_in not in page:
            out.append(Block(b.id, b.plays, (Control(b.id, "popout"),), size="tight", bare=True))
    return [b for b in out if b.controls]


def _across(blocks, height, ease):
    """The least width of `blocks` beside each other."""
    return sum(least(b, height, ease)[0] for b in blocks) + GAP * (len(blocks) - 1)


def _bands(blocks, width, height, ease=0):
    """`blocks` (_on_page's) in order cut into as few bands across the page as hold them: [([block, ...], the band's
    height)], or None where no cut does. The height left over goes to what likes it, then to what stands the full height."""
    for many in range(1, max(1, min(len(blocks), height // TOUCH)) + 1):
        each, bands = (height - GAP * (many - 1)) // many, []
        for b in blocks:
            if not bands or FILL in (b.size, bands[-1][-1].size) or _across([*bands[-1], b], each, ease) > width:
                bands.append([])
            bands[-1].append(b)
        room = height - GAP * (len(bands) - 1)
        needs = [max(least(b, each, ease)[1] for b in band) for band in bands]
        if len(bands) > many or sum(needs) > room:
            continue
        highs = _shared(needs, [max(need, max(least(b, each, 1)[1] for b in band)) for need, band in zip(needs, bands)], room)
        tall = [k for k, band in enumerate(bands) if any(c.sizes()[2] for b in band for c in b.controls)]
        for k in tall:
            highs[k] += (room - sum(needs) - sum(h - n for h, n in zip(highs, needs))) // len(tall[tall.index(k):])
        if all(_across(band, h, ease) <= width for band, h in zip(bands, highs)):
            return list(zip(bands, highs))
    return None


def arrange(blocks, area):
    """Where `blocks` stand in `area` (x, y, width, height), in their order: ({block id: frame}, {(block id, control id):
    frame}, [the ids of those that are popouts, a button here]). A Block that has to give way becomes a popout, the
    lowest priority first, the last of equals; NoRoom where even their buttons don't fit."""
    x0, y, width, height = area
    blocks = list(blocks)
    while (bands := _bands(_on_page(blocks), width, height)) is None:
        on = [k for k, b in enumerate(blocks) if b.show == PAGE and b.controls]
        if not on:
            raise NoRoom(f"{len(blocks)} blocks need more than {width} x {height}")
        k = min(on, key=lambda k: (blocks[k].priority, -k))
        blocks[k] = dataclasses.replace(blocks[k], show=POPOUT)
    buttons = {b.id: b.button_in for b in blocks if b.show == POPOUT and b.controls}
    frames, controls = {}, {}
    for band, high in bands:
        shares, x, room = [SHARES[b.size] for b in band], x0, width - GAP * (len(band) - 1)
        wides = _shared([least(b, high)[0] for b in band], [least(b, high, 1)[0] for b in band], room)      # as its controls like,
        spare = room - sum(wides)                                                                           # then by its size
        for b, share, wide in zip(band, shares, wides):
            frame = (x, y, wide + (spare * share // sum(shares) if share else 0), high)
            if b.id not in buttons:
                frames[b.id] = frame
            for cid, f in _inside(b, frame).items():
                if cid in buttons and b.id in (cid, buttons[cid]):
                    frames[cid] = f
                else:
                    controls[b.id, cid] = f
            x += frame[2] + GAP
        y += high + GAP
    return frames, controls, list(buttons)


def filled(blocks, spare, area):
    """`blocks` with what fits of `spare` ([(block id, control), ...], the most useful first) added to them, each while
    every control keeps EASE of the size it likes. Nothing becomes a popout for it, or goes into one, and there are no more bands."""
    popouts = arrange(blocks, area)[2]
    now = [dataclasses.replace(b, show=POPOUT) if b.id in popouts else b for b in blocks]
    added = {b.id: () for b in now if b.id not in popouts}
    most = max(1, len(_bands(_on_page(now), area[2], area[3])))
    for bid, control in spare:
        if bid not in added:
            continue
        tried = [dataclasses.replace(b, controls=(*b.controls, control)) if b.id == bid else b for b in now]
        bands = _bands(_on_page(tried), area[2], area[3], EASE)
        if bands is not None and len(bands) <= most:
            now = tried
            added[bid] += (control,)
    return [dataclasses.replace(b, controls=(*b.controls, *added.get(b.id, ()))) for b in blocks]


def cut(block, area):
    """`block` as blocks that each fit `area`, as many controls in each as fit: itself where it does."""
    parts = [[]]
    for c in block.controls:
        if parts[-1] and _bands([dataclasses.replace(block, controls=(*parts[-1], c))], area[2], area[3]) is None:
            parts.append([])
        parts[-1].append(c)
    if len(parts) == 1:
        return [block]
    return [dataclasses.replace(block, id=f"{block.id}{k or ''}", controls=tuple(part), priority=block.priority - (k > 0))
            for k, part in enumerate(parts)]
