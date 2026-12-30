"""The Combine output's layout (scoobiekw/MagicLumenSynth#197): several Mappings tiled into one
output, for a splitter or wall controller that cuts one wide output into several locked ones
(a 4K-to-4 x 1080 wall controller, a Datapath FX4, a Matrox TripleHead). Without Quadro-class
cards, separate GPU outputs drift by up to a frame against each other; a splitter's outputs
don't, and every tile of a Combine comes from the same frame.

A Combine's picture inputs grow: input picture<n> is tile n. Its tiles are laid out by its
parameters, `tiling`:
    grid     `columns` x `rows` equal tiles over the Combine's `width` x `height`, numbered left
             to right, then top to bottom. The defaults, 2 x 2 over 3840 x 2160, are a UHD wall
             controller's four 1920 x 1080 outputs: tile 1 top-left, 2 top-right, 3 bottom-left,
             4 bottom-right
    custom   the rectangles in its `combine` instance field (a splitter's own region layout):
             "combine": {"tiles": [[x, y, width, height], ...]} in px of its output, tile n the
             n-th; an input past the last rectangle isn't shown
The `combine` field also keeps the projector window's screen (projectors.py), as a Mapping's
mapping.screen: {"screen": {"name", "x", "y", "width", "height", "window"}}, set by the
map_screen edit (mapping.py), which a Combine takes too.

A wired Mapping's full-resolution output (services.MappingService.output: its surfaces, edit
overlay, test card, masks and blackout, at its own size) is drawn into its tile, so whatever a
Mapping does stays inside its tile: a corner pulled past its edge or an outward Bend is cut at
the tile's edge, as it is at its own output's. A Mapping the size of its tile lands pixel for
pixel; one of another size is fitted into it, centred, keeping its shape (Combine's status warns,
and its `fit_mappings` Trigger sets each wired Mapping's size to its tile's). A wire from
anything else shows that wire's picture fitted into its tile. A tile with nothing wired is black.

Where a Mapping lands (for anything that maps a Mapping's output px to the Combine's, a camera
scan included): Mapping px (u, v) of a Mapping w x h in a tile rect [x, y, tw, th] is Combine px
(x + ox + u * s, y + oy + v * s), s = min(tw / w, th / h), ox = (tw - w s) / 2, oy = (th - h s) / 2
(placed(), Host.combine). At the tile's size, s = 1 and ox = oy = 0.

Edits (edits.py applies them in place: nothing compiles):
    {"op": "combine", "id", "combine": {"tiles": [[x, y, w, h], ...] | null}}   its custom tiles
    {"op": "map_screen", "id", "screen": {...} | null}                          its projector window
Neither is an undo step: the node graph's Undo keeps the graph, and only a Mapping keeps its own.
"""
import copy

MODULE = "combine"              # the Combine module's id
SERVICE = "combine"             # its service (services.CombineService)
FIELD = "combine"               # the instance field the Host keeps its layout in
COMBINE = "combine"             # its edit
OPS = (COMBINE,)
LAYOUTS = ("grid", "custom")
MOST_TILES = 16


class CombineError(ValueError):
    """A Combine layout or edit that isn't one."""


def is_combine(inst):
    """Whether a graph Instance is a Combine."""
    return SERVICE in inst.manifest.services


def _rect(raw, n):
    if not (isinstance(raw, (list, tuple)) and len(raw) == 4 and all(
            not isinstance(v, bool) and isinstance(v, (int, float)) and v == int(v) for v in raw)):
        raise CombineError(f"tile {n} is [x, y, width, height] in whole px, not {raw!r}")
    x, y, w, h = (int(v) for v in raw)
    if x < 0 or y < 0 or w < 1 or h < 1:
        raise CombineError(f"tile {n} starts at or past 0, 0 and is at least 1 x 1 px, not {raw!r}")
    return [x, y, w, h]


def normalize(raw):
    """A Combine's `combine` field, checked: {"tiles"?: [[x, y, w, h], ...], "screen"?}. Fields
    this build doesn't read are kept. Raises CombineError."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise CombineError(f"a Combine's layout is an object, not {raw!r}")
    out = copy.deepcopy(raw)
    tiles = raw.get("tiles")
    if tiles is None:
        out.pop("tiles", None)
    else:
        if not isinstance(tiles, list) or len(tiles) > MOST_TILES:
            raise CombineError(f"a Combine's tiles are a list of up to {MOST_TILES} [x, y, width, height]")
        out["tiles"] = [_rect(t, n) for n, t in enumerate(tiles, 1)]
    return out


def of(raw_instance):
    """A patch instance's layout field, normalized; {} where it has none or a broken one."""
    try:
        return normalize(raw_instance.get(FIELD))
    except CombineError:
        return {}


def apply(field, edit):
    """`field` with a `combine` edit applied, as a new normalized field. Raises CombineError."""
    if edit.get("op") != COMBINE:
        raise CombineError(f"not a Combine edit: {edit!r}")
    out = normalize(field)
    given = edit.get("combine")
    if not isinstance(given, dict):
        raise CombineError(f"a combine edit's combine is an object ({{\"tiles\": ...}}), not {given!r}")
    if "tiles" in given:
        out = normalize({**out, "tiles": given["tiles"]})
    return out


def with_screen(field, screen):
    """`field` with the projector window's screen as map_screen sets it (mapping.apply's form:
    `screen` already checked, or None to close the window keeping the screen)."""
    out = copy.deepcopy(field) if isinstance(field, dict) else {}     # its tiles as they are, checked or not
    if screen is None:
        if isinstance(out.get("screen"), dict):
            out["screen"] = {**out["screen"], "window": False}
    else:
        out["screen"] = {**screen, "window": True}
    return out


def with_on(field, on):
    """`field` with its projector window on (on the screen it keeps) or off, as map_on sets it."""
    out = copy.deepcopy(field) if isinstance(field, dict) else {}
    if isinstance(out.get("screen"), dict):
        out["screen"] = {**out["screen"], "window": on}
    return out


def _whole(v, low=1):
    return max(low, int(round(float(v))))


def tiles(params, field):
    """The tile rectangles, [[x, y, w, h], ...] px of the output, in tile order, for a Combine's
    parameters (tiling, columns, rows, width, height) and its field (normalized)."""
    w, h = _whole(params["width"]), _whole(params["height"])
    if params.get("tiling") == "custom":
        return [list(t) for t in field.get("tiles", [])]
    cols, rows = _whole(params["columns"]), _whole(params["rows"])
    xs = [round(i * w / cols) for i in range(cols + 1)]
    ys = [round(j * h / rows) for j in range(rows + 1)]
    return [[xs[i], ys[j], xs[i + 1] - xs[i], ys[j + 1] - ys[j]] for j in range(rows) for i in range(cols)]


def placed(size, rect):
    """Where a picture `size` (w, h px) lands in its tile `rect` ([x, y, w, h] px), fitted keeping
    its shape and centred: [x, y, w, h] px, floats (the module docstring's formula)."""
    w, h = size
    x, y, tw, th = rect
    s = min(tw / w, th / h)
    return [x + (tw - w * s) / 2, y + (th - h * s) / 2, w * s, h * s]
