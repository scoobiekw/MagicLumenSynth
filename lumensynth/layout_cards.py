"""Where the controls of a Group or a module added whole stand on their card
(scoobiekw/MagicLumenSynth#835; layout_builder.py makes them): `pack` places any number of them, in
lines under the card's name, on a card no bigger than the page."""
from . import touchosc_export

PAD = 8                                 # round the card's edge, and between its controls
HEAD = touchosc_export.BUTTON           # its first line: its name, and its Bypass at the right
BYPASS_W = 96
TOP = touchosc_export.TOP_H             # the canvas under the top bar, over the margin at its foot
MOST = (touchosc_export.SIZE[0] - 2 * PAD, touchosc_export.SIZE[1] - touchosc_export.TOP_H - touchosc_export.CLEAR)
WIDER = 64                              # how much wider the next card tried is
LOOKS = 0.75                            # as high as this of its width at most, where the page has the room
_NAME, _OVER, _BESIDE = touchosc_export.LABEL_H, touchosc_export.HEAD_H, touchosc_export.NAME_OVER
ROOM = {"fader": (_BESIDE, 0, _BESIDE, 0), "choice": (0, _OVER, 0, 0)}      # what a control's name takes round it: left, top, right, bottom
UNDER = (0, 0, 0, _NAME)                # any other's: under it
LINES = {"choice": 0, "fader": 1, "xy": 1, "joystick": 1, "colour_pad": 1}  # the order of the lines: choices, what is tall, then the buttons


def _lines(boxes, width):
    """`boxes` [(w, h)] in lines `width` wide, in order: ([(x, y)], how high they are)."""
    at, x, y, high = [], 0, 0, 0
    for w, h in boxes:
        if x and x + w > width:
            x, y, high = 0, y + high + PAD, 0
        at.append((x, y))
        x, high = x + w + PAD, max(high, h)
    return at, y + high


def pack(head, bypass, widgets):
    """Give `head` (the card's name), `bypass` (its Bypass button, or None) and `widgets` their
    frames from the card's corner; [width, height] of the card: the narrowest about as wide as a
    screen that holds them, `widgets` each at the size it has. Where the page hasn't the room,
    all of them are made smaller until it has, so none is left out."""
    order = sorted(widgets, key=lambda w: LINES.get(w["kind"], 2))
    sizes = [w["frame"][2:] for w in order]
    rooms = [ROOM.get(w["kind"], UNDER) for w in order]
    least = 2 * BYPASS_W + PAD                      # its name beside its Bypass
    scale, found = 1.0, None
    while found is None:
        now = [(max(1, int(w * scale)), max(1, int(h * scale))) for w, h in sizes]
        boxes = [(w + r[0] + r[2], h + r[1] + r[3]) for (w, h), r in zip(now, rooms)]
        width = max([least, *(w for w, _ in boxes)])
        fits = None
        while width <= MOST[0] - 2 * PAD:
            at, high = _lines(boxes, width)
            if high <= MOST[1] - HEAD - 3 * PAD:
                fits = at, width, high
                if high + HEAD + 3 * PAD <= LOOKS * (width + 2 * PAD):
                    break
            width += WIDER
        if fits or scale < 0.02:                    # names alone fill it: past any patch
            found = fits or (*_lines(boxes, width)[:1], width, _lines(boxes, width)[1])
        scale *= 0.92
    at, width, high = found
    if order:
        width = max(least, *(x + b[0] for (x, _), b in zip(at, boxes)))     # no wider than its lines are
    for w, (x, y), (wide, tall), (left, top, *_) in zip(order, at, now, rooms):
        w["frame"] = [PAD + x + left, 2 * PAD + HEAD + y + top, wide, tall]
    head["frame"] = [PAD, PAD, width - (BYPASS_W + PAD if bypass else 0), HEAD]
    if bypass:
        bypass["frame"] = [PAD + width - BYPASS_W, PAD, BYPASS_W, HEAD]
    return [width + 2 * PAD, HEAD + 3 * PAD + high]
