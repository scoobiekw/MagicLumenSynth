"""Adding an output from the Outputs window (#975): the edits that add a Viewport Out, wire it to the
picture shown and place it, as one batch, so one Undo (Host.add_output).

It takes its screen's resolution, 1:1, at the first place on the canvas, row by row from the top left,
where it overlaps no other viewport on the same picture. With no such place it starts at the top left,
over what is there. A feed has no resolution of its own: the module's default, or the canvas's where
that is smaller. A screen larger than the canvas shows the whole picture, scaled: 1:1 would leave black
round it."""
from . import edits
from . import mapping
from .manifest import ManifestError
from .sends import FEEDS

SCREEN = "screen"                               # what it goes to: this, or one of sends.FEEDS


def free_place(canvas, size, taken):
    """The top left [x, y], canvas px, of the first place for a viewport of `size` on `canvas` that
    overlaps none of `taken` ([(x0, y0, x1, y1)]), or None. A free place that is first in its row
    starts at the canvas's edge or a taken one's, so only those are tried."""
    taken = [tuple(round(v) for v in rect) for rect in taken]
    width, height = size
    for y in sorted({0, *(y1 for *_, y1 in taken)}):
        for x in sorted({0, *(x1 for _, _, x1, _ in taken)}):
            if (x >= 0 and y >= 0 and x + width <= canvas[0] and y + height <= canvas[1]
                    and not any(x < x1 and x0 < x + width and y < y1 and y0 < y + height for x0, y0, x1, y1 in taken)):
                return [x, y]
    return None


def _taken(patch, picture):
    """The bounds, canvas px, of what each Viewport Out in `patch` draws of the output `picture`."""
    width, height = patch["canvas"]
    fed = {tuple(w["to"]) for w in patch["wires"] if list(w["from"]) == picture}
    out = []
    for raw in patch["instances"]:
        if raw.get("module") != mapping.MODULE:
            continue
        for s in mapping.drawn(mapping.normalize(raw.get(mapping.FIELD)))["surfaces"]:
            if (raw["id"], f"picture{s['input']}") in fed:
                xs, ys = zip(*s["from"])
                out.append((min(xs) * width, min(ys) * height, max(xs) * width, max(ys) * height))
    return out


def _free_sender(patch, usual):
    """`usual`, numbered where an Output of the patch sends under it already: each needs its own.
    One without a sender in its params sends under its module's default, `usual` for a Viewport Out."""
    names = {(raw.get("params") or {}).get("sender", usual if raw.get("module") == mapping.MODULE else None)
             for raw in patch["instances"]}
    name, n = usual, 1
    while name in names:
        n += 1
        name = f"{usual} {n}"
    return name


def add_edits(patch, module, picture, over, screen=None):
    """(the edits that add the output to `patch`, its id). `module`: the Viewport Out's manifest;
    `picture`: the [instance, output] wired in; `over`: SCREEN or one of FEEDS; `screen`: the
    screen's name, x, y, width and height, or none of them for a window. Raises ManifestError."""
    if not (isinstance(picture, (list, tuple)) and len(picture) == 2 and all(isinstance(v, str) for v in picture)):
        raise ManifestError("a new output needs a picture to show: [instance, output]")
    if over != SCREEN and over not in FEEDS:
        raise ManifestError(f"an output goes to a {SCREEN} or over {', '.join(FEEDS)}, not {over!r}")
    picture, canvas = list(picture), patch["canvas"]
    size = [int(module.parameter(p).default) for p in ("width", "height")]
    surface = {"id": "surface1"}
    field = {mapping.FIT: False, "surfaces": [surface]}
    if over == SCREEN:
        try:
            field["screen"] = {**mapping._screen(screen or {}), "window": True}
        except mapping.MappingError as e:
            raise ManifestError(str(e)) from None
        size = [field["screen"].get(k, usual) for k, usual in zip(("width", "height"), size)]
    elif size[0] > canvas[0] or size[1] > canvas[1]:
        size = list(canvas)
    if size[0] <= canvas[0] and size[1] <= canvas[1]:
        surface[mapping.PIXELS] = free_place(canvas, size, _taken(patch, picture)) or [0, 0]
    iid = edits.free_id(patch, mapping.MODULE)
    params = {"send_over": "nothing" if over == SCREEN else over, "width": size[0], "height": size[1],
              "sender": _free_sender(patch, module.parameter("sender").default)}
    return [{"op": edits.ADD, "instance": {"module": mapping.MODULE, "id": iid, "params": params, mapping.FIELD: field}},
            {"op": edits.ADD_WIRE_OP, "from": picture, "to": [iid, "picture1"]}], iid
