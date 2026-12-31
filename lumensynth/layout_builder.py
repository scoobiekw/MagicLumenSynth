"""The builder (scoobiekw/MagicLumenSynth#688, ADR 0016): the web controller's edit mode, and what
it does to a patch's Layout document (controller_layout.py).

`edit` is one thing the builder's page asks, done to the document: a new section for the patch to
store, and what it did, for Undo.
    {"do": "move", "page": id, "id": widget id, "frame": [x, y, w, h]}
        where the widget stands on the canvas now, and how big (a container resized scales its
        widgets with it; a container takes its widgets
        with it; a Source panel control stands there whatever its output routes)
    {"do": "remove", "page": id, "id": widget id}       a container goes with its widgets
    {"do": "add", "page": id, "bind": as "bind"'s, "at": its corner, [x, y], or "centre": [x, y]}
        a control of a parameter of the patch, or of a pad's pair, whether the generator made one
        or not: of the kind that plays it, on every tab of the page, or on those it has an address for
    {"do": "add", "page": id, "from": widget id, "at" or "centre": [x, y]}
        a copy of a widget the generator makes, of any page, added to this one where every tab
        shows it, on the canvas and at most a third of it either way; or of a module's card, whole
        and as big as it is, with a widget for each of its controls, then edited singly. A Source
        panel control, or one that plays something else on each tab (or a card with one), is added to its
        own page alone, on the tabs its original shows on
    {"do": "add", "page": id, "whole": a Group's or a module's id, "at" or "centre": [x, y]}
        all of it, as a card holding a widget for each of its controls that on_controller leaves on
        (layout_controls.wholes), then edited singly
    {"do": "add", "page": id, "blank": "text" or "box", "at" or "centre": [x, y]}
        a heading, its text set with "label", or an empty card: they play nothing
    {"do": "copy", "page": id, "id": widget id}
        another of a widget, a card with what it holds, beside it, on the tabs it shows on
    {"do": "tabs", "page": id, "id": widget id, "tabs": [tab ids]}
        which of its page's tabs it shows on: one control for each, playing on a tab it had no
        address for what it plays on its first
    {"do": "new_page", ...}, "copy_page", "delete_page", "page", "order", "new_tab", "tab", "delete_tab",
    "clear", "blank", "hide", "show"
        pages and tabs of the user's own, and what the top bar shows a page by: layout_pages.py
    {"do": "turn", "page": id, "id": widget id}
        a fader's, a wheel's or a tab row's direction, the other of vertical and horizontal: its frame's
        width and height change places about its centre, on the grid and kept on the canvas. A
        choice too: its row of buttons a column (10 × 1 as 1 × 10) and back, a grid's lines its
        columns (5 × 2 as 2 × 5)
    {"do": "kind", "page": id, "id": widget id, "kind": kind, "columns": n or absent, "popout": true: a dropdown}
        another kind that plays the same thing (`forms` lists them): a float as a fader, a
        wheel or a zoom rocker; a choice as a row, or with "columns" a grid that many across (1: a
        column), its frame made to fit with its steps the size they were. Its binding,
        label, colour and frame are kept, and the settings the new kind has; a kind that plays
        something else is refused
    {"do": "bind", "page": id, "id": widget id, "bind": {"address": a} or {"x": a, "y": a}}
        what it plays: another parameter of the patch (layout_controls.catalogue), or one for each
        tab ({tab id: address}); an XY pad's axis alone, {"x": a}. Its settings become those of
        the new parameter where they are its (a choice's steps, a toggle's or a Trigger's button).
        Refused where its kind can't play it, or nothing in the patch has that address
    {"do": "label", "page": id, "id": widget id, "label": text or ""}
        its name; "", the one it is given: its parameter's. A heading's text
    {"do": "colour", "page": id, "id": widget id, "colour": a palette role or {"rgb"}}
    {"do": "set", "page": id, "id": widget id, "key": key, "value": value}
        a setting of its kind (SETTINGS), to one of the values it is offered
    {"do": "regenerate", "page": id, "tab": tab id or None}
        the page, or one of its tabs, as the generator makes it: what was edited there is gone;
        with "own": true, what the page shows on every tab (Perform's strip) alone
An edit to a widget is one to every tab that shows it, and to every tab that shows the card it
is in (controller_layout.mark_edited), the parts of it that tabs have of their own too; the rest of
the page stays generated. With "only": a tab's id, it is one to that tab alone, which gets its own
of what it shared (controller_layout.split), and the others stay as they are: not for what Perform
shows on every tab, its strip, one control for them all. An "add" with "only" is to that tab alone.

`Builder` is one host's edit mode: who may edit and when (ADR 0016: allowed by a setting, off by
default and off again by itself (AllowEditing); never while an Output is on air, which ends it at
once; one page at a time, whose turn another may take), the
served layout arranged by the document (layout_tree.arrange, for both controllers), and each edit
applied to the running patch as a step of its undo history (Host.apply_edits).
"""
import copy
import logging
import math
import secrets
import threading
import time

from . import controller_layout
from . import graph_history
from . import layout_cards
from . import layout_controls
from . import layout_pages
from . import layout_tree
from . import touchosc_export
from . import touchosc_palette

log = logging.getLogger(__name__)

LABEL_MOST = 60                                 # a label's longest text
LEAST = controller_layout.GRID                  # a widget's least width and height
EDITING_KEPT = 30 * 60                          # s Allow editing stays on with no edit
ADDED = "added/"                                # how the id of a widget made here starts: added/<kind>/<six random hex digits>
Error = controller_layout.LayoutDocumentError
ORIENTATION = "orientation"                     # the setting Turn changes
STANDS = {"fader": "vertical", "wheel": "vertical", "tab_row": "horizontal"}     # the kinds with a direction: each one's when it doesn't say
TURNS = (*STANDS, "choice")                     # the kinds Turn turns: those, and a row of buttons (its `columns`)

_ON = [(None, "Off"), ("reset", "Resets it")]
_SHARES = [0.1, 0.25, 0.5, 1, 2]
SETTINGS = {                                    # {kind: [(the setting, what the bar calls it, [(value, what it is called)], as made)]}: what Edit… offers
    "fader": [("double_tap", "Double tap", _ON), ("spring", "Let go", [(None, "Stays"), (True, "Springs back")])],
    "wheel": [("sensitivity", "A drag end to end moves it", [(v, f"{v * 100:g} %") for v in _SHARES]), ("double_tap", "Double tap", _ON)],
    "zoom_rocker": [("step", "A press moves it", [(v, f"{v * 100:g} %") for v in (0.005, 0.01, 0.02, 0.05, 0.1, 0.25)]),
                    ("repeat", "While held", [(0, "Moves once")] + [(v, f"Again every {v:g} s") for v in (0.05, 0.1, 0.25, 0.5)])],
    "xy": [("double_tap", "Double tap", _ON)],
    "button": [("mode", "Pressed", [("toggle", "Switches it"), ("momentary", "On while pressed")]),
               ("hold", "Acts", [(None, "At once")] + [(v, f"Held {v:g} s") for v in (0.3, 0.6, 1, 2)])],
}
ROUTED = ("mark_fader", "mark_xy", "preset", "crosspoint", "salvo", "xy_router", "destination_panel", "popout")    # kinds that play what their page's Matrix routes: not bound to a parameter


def _whole(frame, n):
    ok = isinstance(frame, list) and len(frame) == n and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e6 for v in frame)
    if not ok:
        raise Error(f"a place on the canvas is {n} numbers, not {frame!r}")
    return [int(round(v)) for v in frame]


def _page(doc, page_id):
    page = next((p for p in doc["pages"] if p["id"] == page_id), None)
    if page is None:
        raise Error(f'the layout has no page "{page_id}"')
    return page


def _parts(page, op):
    """[(the widget, the list it is in, its container's corner on the canvas, the page's own widget
    it is or is in)] of the widget an edit `op` names ("id") and of the "~" parts other tabs keep
    of it (a widget whose tabs weren't edited together is one for each,
    controller_layout.mark_edited): the one named first. For an edit to one tab alone ("only"),
    just the part that tab shows, made that tab's own first (controller_layout.split)."""
    wid, only = op.get("id"), op.get("only")
    if only is None:
        return _found(page, wid)
    if only not in [t["id"] for t in page.get("tabs", [])]:
        raise Error(f'page "{page["id"]}" has no tab "{only}"')
    shown = controller_layout.showing(page)
    part = next((p for p in _found(page, wid) if only in shown[p[0]["id"]]), None)
    if part is None:
        raise Error(f"{_called(_found(page, wid)[0][0])} isn't on that tab")
    w, _, _, top = part
    if controller_layout.original(page) == "perform" and controller_layout.scopes(page)[top["id"]] == [None]:
        raise Error(f"{_called(w)} is on every tab of {page['title']}, one control for them all: edit it on all tabs")
    controller_layout.split(page, top["id"], only)
    return [p for p in _found(page, w["id"]) if p[0]["id"] == w["id"]]


def _found(page, wid):
    """`_parts` of widget `wid`, all of them."""
    base, found = str(wid).rstrip("~"), []

    def walk(widgets, ox, oy, top):
        for w in widgets:
            if w["id"].rstrip("~") == base:
                found.append((w, widgets, (ox, oy), top or w))
            elif w["kind"] == controller_layout.CONTAINER:
                walk(w["widgets"], ox + w["frame"][0], oy + w["frame"][1], top or w)
    walk(page.get("widgets", []), 0, 0, None)
    if not any(w["id"] == wid for w, *_ in found):
        raise Error(f'page "{page["id"]}" has no widget "{wid}"')
    return sorted(found, key=lambda part: part[0]["id"] != wid)


def _edited(page, parts):
    """Mark what the widgets `parts` (`_parts`) show on as edited: the tabs of the page's own
    widget each is or is in, since a card is kept whole (read before the edit changes them)."""
    scopes = controller_layout.scopes(page)
    return sorted({s for *_, top in parts for s in scopes[top["id"]]}, key=str)


def _plays(w):
    """The words of the address widget `w` plays (its first, a tab's first): ["side_a_s1_color",
    "saturation"]; [] for one that plays nothing."""
    bind = w.get("bind") or {}
    address = next((bind[k] for k in controller_layout.ADDRESSES if bind.get(k)), "")
    if isinstance(address, dict):
        address = next(iter(address.values()), "")
    return [word for word in str(address).split("/") if word][1:]


def _called(w):
    """What to call widget `w`: its label, else the parameter it plays, else its kind."""
    label = str(w.get("label") or "").strip()
    if label:
        return label
    words = _plays(w)
    if words:
        return words[-1].replace("_", " ").capitalize()
    last = w["id"].rsplit("/", 1)[-1]               # a Source panel mark, a crosspoint: which of them
    if w["kind"] == controller_layout.CONTAINER and not w["id"].startswith(ADDED):
        return last.replace("_", " ").capitalize()  # a module's card: its instance
    return (w["kind"].replace("_", " ").replace("colour", "color") + (f" {last}" if last.isdigit() else "")).capitalize()


def _move(doc, page, op):
    parts = _parts(page, op)
    x, y, width, height = _whole(op.get("frame"), 4)
    width, height = (min(max(LEAST, v), most) for v, most in zip((width, height), doc["canvas"]))
    x, y = (max(0, min(v, most - size)) for v, size, most in zip((x, y), (width, height), doc["canvas"]))   # kept on the canvas
    resized = [width, height] != list(parts[0][0]["frame"][2:])
    if all(list(w["frame"]) == [x - ox, y - oy, width, height] and "moves" not in (w.get("settings") or {})
           for w, _, (ox, oy), _ in parts):
        raise Error(f"{_called(parts[0][0])} stands there already")     # at the canvas's edge, say: no step for Undo
    scopes = _edited(page, parts)
    for w, _, (ox, oy), _ in parts:
        if w["kind"] == controller_layout.CONTAINER and resized:        # a card resized: its widgets with it
            controller_layout.scaled(w["widgets"], width / w["frame"][2] if w["frame"][2] else 1, height / w["frame"][3] if w["frame"][3] else 1)
        w["frame"] = [x - ox, y - oy, width, height]
        if "moves" in (w.get("settings") or {}):    # a Source panel control: one place now, whatever is routed
            w["settings"] = {k: v for k, v in w["settings"].items() if k != "moves"}
    controller_layout.mark_edited(page, scopes)
    return f"{'Resize' if resized else 'Move'} {_called(parts[0][0])}"


def _formed(columns):
    """What a choice drawn `columns` across is called."""
    return "a row" if columns is None else "a column" if columns == 1 else "a grid"


def _columns(columns):
    """Settings -> the same with a choice's `columns` (None: a row's, which has none)."""
    def made(old, frame=None):
        return {**{k: v for k, v in old.items() if k != "columns"}, **({"columns": columns} if columns else {})}
    return made


def _turn(doc, page, op):
    parts = _parts(page, op)
    first, _, (ox, oy), _ = parts[0]
    if (first.get("settings") or {}).get("popout"):
        raise Error(f"{_called(first)} is a dropdown: it has no way to turn (Kind makes it a row or a column)")
    if first["kind"] not in TURNS:
        raise Error(f"{_called(first)} has no direction to turn: a fader, a wheel, a row of buttons or a tab row has")
    if first["kind"] == "choice":                   # a row a column, a column a row, a grid its lines its columns (5 × 2: 2 × 5)
        now = {None: 1, 1: None}.get(_grid(first), _shape(first, _grid(first))[1])
        turned = _columns(now)
    else:
        usual = STANDS[first["kind"]]
        other = next(o for o in ("vertical", "horizontal") if o != (first.get("settings") or {}).get(ORIENTATION, usual))

        def turned(old):
            return {**{k: v for k, v in old.items() if k != ORIENTATION}, **({ORIENTATION: other} if other != usual else {})}
    x, y, width, height = first["frame"]
    grid, canvas = doc["grid"], doc["canvas"]
    size = [min(height, canvas[0]), min(width, canvas[1])]              # no longer than the canvas
    centre = (x + ox + width / 2, y + oy + height / 2)
    at = [max(0, min(math.floor((c - v / 2) / grid + 0.5) * grid, most - v)) for c, v, most in zip(centre, size, canvas)]   # a half goes up, as the page snaps
    scopes = _edited(page, parts)
    for w, _, (px, py), _ in parts:
        settings = turned(w.get("settings") or {})
        w.update(frame=[at[0] - px, at[1] - py, *size], settings=settings)
        if not settings:
            del w["settings"]
    controller_layout.mark_edited(page, scopes)
    return f"Turn {_called(first)}"


def _a(kind):
    return {"xy": "an XY pad", "colour_pad": "a color pad", "text": "a text"}.get(kind) or f"a {kind.replace('_', ' ')}"


def _grid(w):
    """How many columns the choice `w` is a grid of; None for a row."""
    return (w.get("settings") or {}).get("columns")


def _grids(w):
    """The column counts choice `w` can be a grid of: those that make more than one line of its
    steps (controller_layout.lines), for steps that are names (the
    layout draws no other as a grid: a Router's inputs are as many as it offers)."""
    settings = w.get("settings") or {}
    if not isinstance(settings.get("choices"), list) or settings.get("labels", "names") != "names":
        return []
    count = len(settings["choices"])
    return [n for n in range(2, count) if len(controller_layout.lines(count, n)) > 1]


def _fits(w):
    """The grids the bar offers choice `w` to fit in, as columns, the most first: for each number
    of lines the fewest columns that hold its steps (10 steps: 5 × 2, 4 × 3, 2 × 5)."""
    count = _count(w)
    return [n for n in reversed(_grids(w))
            if n == math.ceil(count / math.ceil(count / n))]


def _count(w):
    """How many steps choice `w` has: its choices, or as many as it says (a Router's inputs: the most)."""
    settings = w.get("settings") or {}
    v = settings.get("choices") if isinstance(settings.get("choices"), list) else settings.get("steps")
    return len(v) if isinstance(v, list) else v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 1


def _shape(w, columns):
    """(Steps across, lines, the gap between its lines) of choice `w` drawn `columns` across: None
    a row, 1 a column (one control, its steps down it), more a grid (a row to the line)."""
    count = _count(w)
    if columns == 1:
        return 1, count, 0
    lines = controller_layout.lines(count, columns)
    return max(lines[:-1] or lines), len(lines), controller_layout.GRID_GAP


def _opens(w):
    """Whether choice `w` can be a dropdown: one button that opens its choices (touchosc_export._picker_nodes):
    three or more, named."""
    settings = w.get("settings") or {}
    return (isinstance(settings.get("choices"), list) and len(settings["choices"]) > 2 and settings.get("labels", "names") in ("names", "grid")
            and not settings.get("preview") and isinstance((w.get("bind") or {}).get("address"), (str, dict)))


def forms(w):
    """What widget `w` can become and still play the same thing (the builder's swap), but what it
    is: [{"kind", "label": the bar's text, "columns": a choice's as a grid}]."""
    settings = w.get("settings") or {}
    if w["kind"] in controller_layout.FLOATS and not settings.get("spring"):
        return [{"kind": k, "label": k.replace("_", " ").capitalize()} for k in controller_layout.FLOATS if k != w["kind"]]
    if w["kind"] == "choice":
        count = _count(w) if isinstance(settings.get("choices"), list) else None      # a Router's inputs: as many as it offers
        if settings.get("popout"):
            return [{"kind": "choice", "label": f"Row, {count} × 1"}, {"kind": "choice", "label": f"Column, 1 × {count}", "columns": 1}]
        opens = [{"kind": "choice", "label": "Dropdown", "popout": True}] if _opens(w) else []
        row = [{"kind": "choice", "label": f"Row, {count} × 1" if count else "Row"}] if _grid(w) else []
        fits = [{"kind": "choice", "label": f"Fit in {n} × {math.ceil(count / n)}", "columns": n} for n in _fits(w) if n != _grid(w)]
        column = [{"kind": "choice", "label": f"Column, 1 × {count}" if count else "Column", "columns": 1}] if _grid(w) != 1 else []
        return opens + row + fits + column
    return []


def _reformed(frame, was, now, corner, canvas):
    """A choice's frame as its shape changes from `was` to `now` (`_shape`), its steps as big as
    they were: its top left corner where it was, kept on the canvas (`corner`: its container's)."""
    x, y, width, height = frame
    step = width / was[0], (height + was[2]) / was[1] - was[2]          # a step's width (a full line's), a line's height
    size = [max(LEAST, int(round(v))) for v in (step[0] * now[0], (step[1] + now[2]) * now[1] - now[2])]
    size = [min(v, most) for v, most in zip(size, canvas)]
    at = [max(0, min(v + o, most - s)) - o for v, o, s, most in zip((x, y), corner, size, canvas)]
    return [*at, *size]


def _kind(doc, page, op):
    parts = _parts(page, op)
    first, kind, columns, reform, resize = parts[0][0], op.get("kind"), op.get("columns"), None, None
    name, settings = _called(first), first.get("settings") or {}
    if first["kind"] == "choice" and kind == "choice" and (op.get("popout") or settings.get("popout")):
        now = bool(op.get("popout"))
        if columns not in (None, 1) or isinstance(columns, bool) or now and columns is not None:
            raise Error(f"{name} is a dropdown: make it a row or a column first" if not now else "a dropdown has no columns")
        if now == bool(settings.get("popout")):
            raise Error(f"{name} is a dropdown already")
        if now and not _opens(first):
            raise Error(f"{name} can't be a dropdown: that takes three named choices or more")

        def made(old, frame):
            return {k: v for k, v in old.items() if k not in ("popout", "columns")} | ({"popout": True} if now else _columns(columns)({}, frame))
        did = f"Make {name} " + ("a dropdown" if now else _formed(columns))
        count = len(settings["choices"])
        across, down = (1, count) if columns == 1 else (count, 1)
        resize = (touchosc_export.PICK_W, touchosc_export.PICK_MIN) if now else (across * touchosc_export.STEP_MAX, down * touchosc_export.LINE_H)
    elif first["kind"] == "choice" and kind == "choice":
        count = len(settings["choices"]) if isinstance(settings.get("choices"), list) else 0
        grid = columns is not None and (isinstance(columns, bool) or columns != 1)     # a row and a column are one control: any steps
        if grid and settings.get("labels") == "inputs":
            raise Error(f"{name}'s steps are a Router's inputs, as many as it offers: it is a row or a column")
        if grid and settings.get("labels", "names") != "names":
            raise Error(f"{name}'s steps aren't names: it is a row or a column")
        if grid and (isinstance(columns, bool) or columns not in _grids(first)):
            raise Error(f"a grid's columns are a whole number that makes more than one line of its {count} choices "
                        f"({', '.join(map(str, _grids(first))) or 'none does'}), not {columns!r}")
        if columns == _grid(first):
            raise Error(f"{name} is {_formed(columns)}{f' {columns} across' if grid else ''} already")
        made = _columns(columns)
        did = f"Make {name} {_formed(columns)}"
        reform = (_shape(first, _grid(first)), _shape(first, columns))
    elif first["kind"] in controller_layout.FLOATS:
        can = ", ".join(_a(k) for k in controller_layout.FLOATS[:-1]) + f" or {_a(controller_layout.FLOATS[-1])}"
        if kind not in controller_layout.FLOATS:
            raise Error(f"{name} plays a number: it can be {can}, not {_a(str(kind))}")
        if kind == first["kind"]:
            raise Error(f"{name} is {_a(kind)} already")
        if settings.get("spring"):
            raise Error(f"{name} springs back when let go: it stays a fader")
        ours = controller_layout.MADE[kind]

        def made(old, frame):
            kept = {k: v for k, v in old.items() if k in ours or (k == ORIENTATION and kind in STANDS)}
            if kind in STANDS and first["kind"] not in STANDS and frame[2] > frame[3]:
                kept[ORIENTATION] = "horizontal"    # from a kind with no direction: as it lies
            return {**ours, **kept}
        did = f"Make {name} {_a(kind)}"
    else:
        raise Error(f"{name} stays {_a(first['kind'])}: no other kind plays what {_a(first['kind'])} does")
    scopes = _edited(page, parts)
    for w, _, (ox, oy), _ in parts:
        w.update(kind=kind, settings=made(w.get("settings") or {}, w["frame"]))
        if not w["settings"]:
            del w["settings"]
        if resize:
            size = [min(v, most) for v, most in zip(resize, doc["canvas"])]
            w["frame"] = [*(max(0, min(v + o, most - s)) - o for v, o, s, most in zip(w["frame"], (ox, oy), size, doc["canvas"])), *size]
        if reform:
            w["frame"] = _reformed(w["frame"], *reform, (ox, oy), doc["canvas"])
    controller_layout.mark_edited(page, scopes)
    return did


def _type(w, offered):
    """The type (layout_controls.catalogue's) of what widget `w` plays, its first address; None for one the patch hasn't."""
    bind = w.get("bind") or {}
    address = next((bind[k] for k in controller_layout.ADDRESSES if bind.get(k)), None)
    if isinstance(address, dict):
        address = next(iter(address.values()), None)
    return (offered.get(address) or {}).get("type")


def _speed(w):
    """Whether `w` plays a speed, a camera's focus say: a fader that always springs back."""
    return bool(_plays(w)) and _plays(w)[-1] in touchosc_export.SPRINGS


def settings_of(w, offered):
    """The settings of widget `w` that Edit… offers: rows of SETTINGS. A Trigger is only pressed,
    and a speed always springs back; `offered`: layout_controls.by_address."""
    rows = SETTINGS.get(w["kind"], []) if w.get("bind") else []
    settings, type_ = w.get("settings") or {}, _type(w, offered)
    if type_ is None or settings.get("role") == "bypass" or settings.get("off") or any(a in layout_controls.PRESSED for a in controller_layout.addresses(w)):
        return [row for row in rows if w["kind"] in ("wheel", "zoom_rocker")]
    return [row for row in rows if not (row[0] == "mode" and type_ != "toggle") and not (row[0] == "spring" and _speed(w))]


def can(w, offered):
    """What can be edited of widget `w` in Edit…: "bind", "label", "colour" and the settings' keys."""
    kind, settings, out = w["kind"], w.get("settings") or {}, []
    if kind in layout_tree.MAKES and w.get("bind") and not settings.get("off"):
        out.append("bind")
    if kind == "label" or kind == "salvo" or kind in layout_tree.MAKES and settings.get("role") != "bypass" and not settings.get("off"):
        out.append("label")
    if kind in layout_tree.MAKES and kind not in ("colour_pad", "text") or kind in ("salvo", controller_layout.CONTAINER):
        out.append("colour")                        # a colour pad is drawn in what it picks
    return out + [row[0] for row in settings_of(w, offered)]


def _put(w, key, value):
    """Give widget `w` the setting `key`, or take it away (None)."""
    settings = {k: v for k, v in (w.get("settings") or {}).items() if k != key}
    if value is not None:
        settings[key] = value
    w.pop("settings", None)
    if settings:
        w["settings"] = settings


def _entry(w, address, page, offered):
    """The catalogue's entry of `address` (of its first, one for each tab) for an axis or the
    whole of `w`. Raises Error where the patch hasn't it, or `w`'s kind can't play it."""
    each = address
    if isinstance(address, dict):
        tabs = {t["id"] for t in page.get("tabs", [])}
        if not address or not set(address) <= tabs:
            raise Error(f"a binding for each tab names tabs of its page, not {', '.join(map(repr, address)) or 'none'}")
        each = list(address.values())
    entries = [offered.get(a) if isinstance(a, str) else None for a in (each if isinstance(each, list) else [each])]
    if None in entries:
        missing = (each if isinstance(each, list) else [each])[entries.index(None)]
        raise Error(f"nothing in the patch is at {missing!r}")
    kind = w["kind"]
    for entry in entries:
        if not layout_controls.plays(kind, entry["type"]):
            what = {"float": "a number", "choice": "a choice", "inputs": "a Router's input", "toggle": "a switch",
                    "trigger": "a button to press", "color": "a color", "text": "a text"}[entry["type"]]
            mine = "a number" if kind in controller_layout.FLOATS else {"xy": "a number on each axis", "choice": "a choice", "colour_pad": "a color", "text": "a text"}.get(kind, "a switch or a button to press")
            raise Error(f"{entry['name']} is {what}: {_a(kind)} plays {mine}")
        if entry["type"] != entries[0]["type"]:
            raise Error(f"{entry['name']} and {entries[0]['name']} are not alike: one control plays the same kind of thing on every tab")
    return entries[0]


def bound(kind, entry, settings):
    """The settings of a widget of `kind` that plays `entry` (the catalogue's), from those it had:
    a choice's steps, a button's way of being pressed."""
    out = {k: v for k, v in settings.items() if k not in ("choices", "labels", "steps", "columns", "preview", "mode", "role", "off", "armed", "readout", "spring")}
    if entry["type"] == "choice":
        out.update(labels="names", choices=list(entry["choices"]))
        columns = settings.get("columns")
        if columns and (columns == 1 or len(controller_layout.lines(len(entry["choices"]), columns)) > 1):
            out["columns"] = columns
    elif entry["type"] == "inputs":
        out.update(labels="inputs", steps=entry["steps"])
    elif kind == "button":
        out["mode"] = "momentary" if entry["type"] == "trigger" else "toggle"
        if entry["address"].rsplit("/", 1)[1] == "bypass" and settings.get("role") == "bypass":
            out["role"] = "bypass"
    elif kind == "fader" and settings.get("spring"):
        out["spring"] = True
    return out


def _bind(page, op, offered):
    parts = _parts(page, op)
    first, bind, name = parts[0][0], op.get("bind"), _called(parts[0][0])
    kind = first["kind"]
    if "bind" not in can(first, offered):
        raise Error(f"{name} plays what its page's routing says: it can't be bound to a parameter" if kind in ROUTED
                    else f"{name} plays nothing that can be changed")
    fields = {"xy": {"x", "y"}, "joystick": {"x", "y"}}.get(kind, {"address"})
    if not isinstance(bind, dict) or not bind or not set(bind) <= fields:
        raise Error(f"{_a(kind)} is bound by its {' and '.join(sorted(fields))}, not {bind!r}")
    if kind == "joystick":
        if len(bind) != 2 or any(isinstance(a, dict) for a in bind.values()) or not any(
                p["kind"] == kind and (p["x"], p["y"]) == (bind["x"], bind["y"]) for p in offered.pads):
            raise Error("a joystick plays a camera's pan and tilt together")
        entries = {}
    else:
        entries = {k: _entry(first, a, page, offered) for k, a in bind.items()}
    if all(w["bind"].get(k) == a for w, *_ in parts for k, a in bind.items()):
        raise Error(f"{name} plays that already")
    shown, scopes = controller_layout.scopes(page), _edited(page, parts)
    for w, among, _, top in parts:
        on = shown[w["id"]]
        new = {**w["bind"], **bind}
        if on != [None]:                            # a part of some tabs: those tabs' alone
            new = {k: {t: a for t, a in v.items() if t in on} if isinstance(v, dict) else v for k, v in new.items()}
            if any(v == {} for v in new.values()):
                raise Error(f"{name} would play nothing on some of the tabs that show it")
            if not any(isinstance(v, dict) for v in new.values()) and (w is top or on != shown[top["id"]]):
                w["tabs"] = list(on)                # its addresses said which: one for them all doesn't
        w["bind"] = new
        if entries:
            settings = bound(kind, next(iter(entries.values())), w.get("settings") or {})
            w.pop("settings", None)
            if settings:
                w["settings"] = settings
        else:
            _put(w, "modes", _modes(bind))
        w.pop("label", None)                        # it was the old one's name
    controller_layout.mark_edited(page, scopes)
    return f"Bind {name} to {_called(first)}"


def _name_it(page, op, offered):
    parts, label = _parts(page, op), op.get("label")
    first = parts[0][0]
    name = _called(first)
    if "label" not in can(first, offered):
        raise Error(f"{name}'s name can't be changed" + (": the card's name is a heading on it" if first["kind"] == controller_layout.CONTAINER else ""))
    if not isinstance(label, str) or len(label) > LABEL_MOST:
        raise Error(f"a label is a text of at most {LABEL_MOST} characters")
    label = " ".join(label.split())
    if first["kind"] in ("label", "salvo") and not label:
        raise Error(f"{name} needs a text: Delete takes it away")
    if label == str(first.get("label") if first["kind"] != "label" else (first.get("settings") or {}).get("text") or ""):
        raise Error(f"{name} is called that already")
    scopes = _edited(page, parts)
    for w, *_ in parts:
        if w["kind"] == "label":                    # a heading: its text, following no name any more
            _put(w, "follow", None)
            _put(w, "text", label)
        elif label:
            w["label"] = label
        else:
            w.pop("label", None)
    controller_layout.mark_edited(page, scopes)
    return f"Rename {name} {label}" if label else f"Unname {name}"


def _paint(page, op, offered):
    parts, colour = _parts(page, op), op.get("colour")
    first = parts[0][0]
    if "colour" not in can(first, offered):
        raise Error(f"{_called(first)}'s color can't be changed")
    controller_layout.check_colour(colour, _called(first))
    if all(w.get("colour", {"role": "tab"}) == colour for w, *_ in parts):
        raise Error(f"{_called(first)} is that color already")
    scopes = _edited(page, parts)
    for w, *_ in parts:
        w["colour"] = dict(colour)
    controller_layout.mark_edited(page, scopes)
    return f"Color {_called(first)}"


def _adjust(page, op, offered):
    parts, key, value = _parts(page, op), op.get("key"), op.get("value")
    first = parts[0][0]
    row = next((r for r in settings_of(first, offered) if r[0] == key), None)
    if row is None:
        raise Error(f"{_called(first)} has no setting {key!r} to change")
    text = next((t for v, t in row[2] if v == value and isinstance(v, bool) == isinstance(value, bool)), None)
    if text is None:
        raise Error(f"{row[1]} is one of {', '.join(t for _, t in row[2])}, not {value!r}")
    if (first.get("settings") or {}).get(key) == value:
        raise Error(f"{_called(first)} is set so already")
    scopes = _edited(page, parts)
    for w, *_ in parts:
        _put(w, key, value)
    controller_layout.mark_edited(page, scopes)
    return f"Set {_called(first)}: {row[1]}, {text}"


def _remove(page, op):
    parts = _parts(page, op)
    if parts[0][0]["kind"] == "tab_row" and page["tabs"][0]["id"].startswith(layout_pages.TAB):
        raise Error("the tab row is how the page's tabs are picked: delete the tabs, and it goes with them")
    scopes = _edited(page, parts)
    for w, among, *_ in parts:
        among.remove(w)
    controller_layout.mark_edited(page, scopes)
    return f"Remove {_called(parts[0][0])}"


def _add(doc, fresh, page, op, offered):
    only = op.get("only")
    if only is not None and only not in [t["id"] for t in page.get("tabs", [])]:
        raise Error(f'page "{page["id"]}" has no tab "{only}"')
    w = _new(page, op, offered) if "bind" in op else _whole_of(page, op, offered) if "whole" in op else _blank(op) if "blank" in op else _copy_of(doc, fresh, page, op)
    if only is not None:                            # that tab's alone, playing what it does there
        mine = controller_layout.on_tabs(w, [only])
        if mine is None:
            raise Error(f"{_called(w)} plays nothing on that tab")
        w = {**mine, "tabs": [only]}
        if "bind" in op:
            w["bind"] = {k: v[only] if isinstance(v, dict) else v for k, v in w["bind"].items()}
    size, grid = w["frame"][2:], doc["grid"]
    if "centre" in op:
        at = [round((v - half / 2) / grid) * grid for v, half in zip(_whole(op["centre"], 2), size)]
        if "whole" in op:                           # clear of the top bar, where it fits
            at[1] = max(at[1], min(layout_cards.TOP, doc["canvas"][1] - size[1]))
    else:
        at = _whole(op.get("at"), 2)
    w = _put_on(doc, page, w, at)
    controller_layout.mark_edited(page, controller_layout.scopes(page)[w["id"]])
    return f"Add {_called(w)}"


def _blank(op):
    """The widget {"do": "add", "blank"} adds."""
    if op["blank"] == "text":
        return {"id": "", "kind": "label", "frame": [0, 0, 200, 24], "settings": {"text": "Text", "size": 14}}
    if op["blank"] == "box":
        return {"id": "", "kind": controller_layout.CONTAINER, "frame": [0, 0, 240, 160], "label": "Box", "settings": {"card": True}, "widgets": []}
    raise Error(f"a blank control is a text or a box, not {op['blank']!r}")


def _new_ids(doc, w):
    """Give the made widget `w` and what it holds ids of their own in `doc`."""
    used = {w["id"] for p in doc["pages"] for w, _ in controller_layout.placed(p)}

    def own(made):
        wid = next(i for i in iter(lambda: f"{ADDED}{made['kind']}/{secrets.token_hex(3)}", None) if i not in used)
        used.add(wid)
        made["id"] = wid
        for inner in made.get("widgets", []):
            own(inner)
    own(w)


def _put_on(doc, page, w, at):
    """Put the made widget `w` on `page`, its corner at `at`, kept on the canvas, with ids of its own
    for it and what it holds. Returns it."""
    _new_ids(doc, w)
    size = w["frame"][2:]
    w["frame"] = [*(max(0, min(v, most - s)) for v, s, most in zip(at, size, doc["canvas"])), *size]
    w = {k: w[k] for k in ("id", "kind", "frame", "bind", "label", "colour", "settings", "tabs", "widgets") if k in w}
    page.setdefault("widgets", []).append(w)
    return w


def _whole_of(page, op, offered):
    """The card {"do": "add", "whole"} adds: a Group's or a module's name, and a control for each
    thing it brings, laid out so they all fit the page (layout_cards.pack)."""
    whole = next((o for o in offered.wholes if o["id"] == op["whole"]), None)
    if whole is None:
        raise Error(f"the patch has no Group or module {op['whole']!r} with a control to add")
    inner = [_new(page, {"bind": bind}, offered) for bind in whole["binds"]]
    head = {"kind": "label", "settings": {"text": whole["title"], "size": 14, "follow": whole["follow"]}}
    bypass = None
    if whole["bypass"]:                             # in the card's head, and dims it (layout_tree._added)
        bypass = {"kind": "button", "bind": {"address": whole["bypass"]}, "settings": {"mode": "toggle", "role": "bypass"}}
    size = layout_cards.pack(head, bypass, inner)
    return {"id": "", "kind": controller_layout.CONTAINER, "frame": [0, 0, *size], "label": whole["label"], "settings": {"card": True},
            "widgets": [{"id": "", **w} for w in (head, *([bypass] if bypass else []), *inner)]}


BESIDE = 2                                      # how far a copy stands from its original, in grid steps, each way


def _copy(doc, fresh, page, op):
    """{"do": "copy"}: another of a widget of the page's, or of the part of it the tab `only` shows."""
    only, shown, scopes = op.get("only"), controller_layout.showing(page), controller_layout.scopes(page)
    parts = _found(page, op.get("id"))
    part = next((p for p in parts if only is None or only in shown[p[0]["id"]]), None)
    if part is None:
        raise Error(f"{_called(parts[0][0])} isn't on that tab")
    w, _, (ox, oy), top = part
    if w["kind"] == "tab_row":
        raise Error("the tab row picks the page's tabs: one is enough")
    kinds = _known(fresh, page)
    made, on = copy.deepcopy(w), scopes[w["id"]]
    at = [v + o + BESIDE * doc["grid"] for v, o in zip(w["frame"], (ox, oy))]
    _as_copy(made, kinds, top is not w or on != [None])
    if only is not None:
        made = {**(controller_layout.on_tabs(made, [only]) or made), "tabs": [only]}
    elif on != [None]:
        made["tabs"] = list(on)
    made = _put_on(doc, page, made, at)
    controller_layout.mark_edited(page, [only] if only is not None else on)
    return f"Copy {_called(w)}"


def _on(doc, fresh, page, op):
    """{"do": "tabs"}: which tabs of its page a widget shows on. Where the page's tabs have controls
    of their own (Perform's), one shown on others than it was becomes a copy of itself, which any
    group of controls can hold (layout_tree._homes); the parts its tabs had of it become one."""
    parts, on, every = _found(page, op.get("id")), op.get("tabs"), [t["id"] for t in page.get("tabs", [])]
    w, among, _, top = parts[0]
    if not every:
        raise Error(f"{page['title']} has no tabs")
    if w["kind"] == "tab_row":
        raise Error("the tab row shows on every tab: it picks them")
    if not isinstance(on, list) or [t for t in on if t not in every]:
        raise Error(f"the tabs a widget shows on are a list of its page's, not {on!r}")
    if not on:
        raise Error(f"{_called(w)} shows on one tab at least: Delete takes it away")
    on = [t for t in every if t in on]
    shown, scopes = controller_layout.showing(page), controller_layout.scopes(page)
    was = {t for part, *_ in parts for t in shown[part["id"]]}
    if set(on) == was:
        raise Error(f"{_called(w)} shows on those tabs already")
    if w is not top and not set(on) <= set(shown[top["id"]]):
        raise Error(f"{_called(w)} is on a card, which isn't on all of those tabs: put the card on them")
    changed = {s for *_, part in parts for s in scopes[part["id"]]}
    for _, others, *_ in parts[1:]:
        others[:] = [o for o in others if not any(o is part for part, *_ in parts[1:])]
    if controller_layout.original(page) == "perform" and (changed == {None} or not set(on) <= was):
        own = copy.deepcopy(w)
        _as_copy(own, _known(fresh, page), True)
        among[next(k for k, o in enumerate(among) if o is w)] = own
        _new_ids(doc, own)
        w, top = own, own if top is w else top
    w["id"] = w["id"].rstrip("~") if not any(o["id"] == w["id"].rstrip("~") for o, _ in controller_layout.placed(page)) else w["id"]

    def held(v, tabs):                              # an address for each of them, where it has one for each
        if v.get("bind"):
            v["bind"] = {k: {t: a.get(t, controller_layout.first(a)) for t in tabs} if isinstance(a, dict) else a for k, a in v["bind"].items()}
        for inner in v.get("widgets", []):
            if "tabs" in inner:
                inner["tabs"] = [t for t in inner["tabs"] if t in tabs]
                if not inner["tabs"]:
                    del inner["tabs"]
            held(inner, tabs)
    held(w, on)
    w.pop("tabs", None)
    if on != (every if w is top else shown.get(top["id"], every)):
        w["tabs"] = on
    controller_layout.mark_edited(page, sorted(changed | set(on) | set(controller_layout.scopes(page)[top["id"]]), key=str))
    return f"Show {_called(w)} on {', '.join(_tab_called(page, t) for t in on) if on != every else 'every tab'}"


def _known(fresh, page):
    """{id: the generator's widget it is}: of every page `fresh` has, and, of a copy of one of them
    the user made (`page`), of its own ids."""
    kinds = {w["id"]: w for p in fresh["pages"] for w, _ in controller_layout.placed(p)}
    if controller_layout.COPY_OF in page:
        kinds.update(layout_tree.copied_ids(page, next((p for p in fresh["pages"] if p["source"] == page[controller_layout.COPY_OF]), None)))
    return kinds


def _as_copy(w, kinds, follows):
    """Make `w`, a copy of a widget, and what it holds say which of the generator's (`kinds`: {id:
    widget}) each is a copy of, where a control like it isn't found by what it plays ("of":
    layout_tree._sources). `follows`: it may play something else on each tab."""
    w.pop("tabs", None)
    base, settings = w["id"].rstrip("~"), {k: v for k, v in (w.get("settings") or {}).items() if k != "moves"}     # a Source panel control stands in one place
    if base in kinds and (w["kind"] in (controller_layout.CONTAINER, *layout_tree.NAMING) or follows and layout_tree.uncopied(kinds[base])):
        settings["of"] = kinds[base]["id"]
    w.pop("settings", None)
    if settings:
        w["settings"] = settings
    for inner in w.get("widgets", []):
        _as_copy(inner, kinds, follows)


def _copy_of(doc, fresh, page, op):
    """The widget {"do": "add", "from"} adds: a copy of one the generator makes."""
    source, theirs = next(((w, p) for p in fresh["pages"] for w, _ in controller_layout.placed(p) if w["id"] == op.get("from")), (None, None))
    if source is None:
        raise Error(f'the generator makes no widget "{op.get("from")}"')
    why = layout_tree.uncopied(source)
    if why and controller_layout.original(page) != theirs["source"]:
        raise Error(f"{_called(source)}: {why}")
    w, scopes = copy.deepcopy(source), controller_layout.scopes(theirs)
    whole = source["kind"] == controller_layout.CONTAINER
    settings = source.get("settings") or {}
    if (source["kind"] == "choice" and settings.get("popout")           # one alone has no Bypass beside it: with its Off
            and any((o.get("settings") or {}).get("off") and o.get("bind") == source.get("bind")
                    for o, _ in controller_layout.placed(theirs))):
        w["settings"]["choices"] = [touchosc_export.OFF, *settings["choices"]]
    _as_copy(w, {w["id"]: w for w, _ in controller_layout.placed({"widgets": [source]})}, bool(why))
    if whole:                                       # a card: as big as it is, and called what it was
        w["label"] = _called(source)
    if why and scopes[source["id"]] != [None]:      # it shows where its original does
        w["tabs"] = list(scopes[source["id"]])
    w["frame"] = [0, 0, *(min(v, most if whole else most // 3) for v, most in zip(source["frame"][2:], doc["canvas"]))]    # a Setup page's fader is the page high
    return w


SIZES = {"fader": (48, 200), "button": (96, 44), "xy": (200, 200), "joystick": (200, 200), "colour_pad": (96, 44), "text": (200, 40)}   # an added control's
STEP = (80, 44)                                 # and a choice's step's: its name and rule 5's 44 points
INPUT = 44                                      # a Router's input's, a number


def _new(page, op, offered):
    """The widget {"do": "add", "bind"} adds: a control of the kind that plays what it is bound to,
    of a size to touch."""
    bind = op["bind"]
    fields = set(bind) if isinstance(bind, dict) else set()
    if fields == {"x", "y"}:
        first = {k: controller_layout.first(v) for k, v in bind.items()}
        pad = next((p for p in offered.pads if (p["x"], p["y"]) == (first["x"], first["y"])), None)
        if pad is None:
            raise Error("a pad plays two numbers of one module that go together, across and up")
        w = {"kind": pad["kind"], "bind": bind}
        if pad["kind"] == "joystick":
            if any(isinstance(a, dict) for a in bind.values()):
                raise Error("a joystick plays one camera")
            w["settings"] = {"modes": _modes(bind)}
        else:
            for v in bind.values():
                _entry(w, v, page, offered)
            w["settings"] = {"double_tap": "reset"}
    elif fields == {"address"}:
        address = controller_layout.first(bind["address"])
        entry = offered.get(address) if isinstance(address, str) else None
        if entry is None:
            raise Error(f"nothing in the patch is at {address!r}")
        kind = layout_controls.KIND_OF[entry["type"]]
        w = {"kind": kind, "bind": bind}
        _entry(w, bind["address"], page, offered)
        w["settings"] = dict(controller_layout.MADE[kind]) if kind in controller_layout.MADE else bound(kind, entry, {})
    else:
        raise Error('a control to add is bound by its "address", or a pad by its "x" and "y"')
    w = copy.deepcopy(w)
    size = SIZES.get(w["kind"])
    if size is None and _opens(w) and _count(w) > touchosc_export.BUTTONS_MOST:
        w["settings"]["popout"] = True              # one button that opens its choices (rule 9)
        size = (touchosc_export.PICK_W, touchosc_export.PICK_MIN)
    elif size is None and "steps" in w["settings"]:
        size = (w["settings"]["steps"] * INPUT, STEP[1])
    elif size is None:
        across, lines, gap = _shape(w, None)
        size = (across * STEP[0], lines * STEP[1] + (lines - 1) * gap)
    w.update(id="", frame=[0, 0, *(min(v, most) for v, most in zip(size, controller_layout.CANVAS))])
    if not w["settings"]:
        del w["settings"]
    return w


def _modes(bind):
    """A joystick's setting: the parameters that say whether each axis is a rate or a position."""
    return {k: a.removesuffix("_speed") + "_mode" for k, a in bind.items()}


class Offered(dict):
    """{address: its entry} of a layout_controls.catalogue (`modules`), and its `pads`; `wholes`:
    the Groups and modules that can be added whole (layout_controls.wholes)."""

    def __init__(self, modules=(), wholes=()):
        self.wholes = list(wholes)
        super().__init__(layout_controls.by_address(modules))
        self.modules, self.pads = list(modules), [p for m in modules for p in m["pads"]]


def offers(patch, instances):
    """What `patch`, running as `instances`, offers the builder (Offered): its modules, and the cue
    list's Go and Back, there for a patch without cues yet too."""
    modules = layout_controls.catalogue(patch, instances)
    return Offered([*modules, layout_controls.CUE_LIST], layout_controls.wholes(patch, instances, modules))


def _tab_called(page, tab):
    """What tab `tab` of `page` is called; "" for none."""
    return next((t.get("label") or t["id"] for t in page.get("tabs", []) if t["id"] == tab), "")


def edit(section, fresh, op, offered=None):
    """(The section a patch stores, None for none; what it did, for Undo) of `op` (see the module
    docstring) done to `section`, a patch's Layout document as stored or None, with `fresh` the
    document the generator makes of the patch now. `offered`: what the patch has to bind (Offered).
    Raises controller_layout.LayoutDocumentError."""
    offered = Offered() if offered is None else offered
    if not isinstance(op, dict):
        raise Error("an edit is an object")
    if section is not None and not controller_layout.editable(controller_layout.check(section)):
        raise Error("this patch's layout was made by a newer MagicLumenSynth: it is shown, and kept as it is")
    doc = controller_layout.drawn(controller_layout.check(section), fresh) if section is not None else copy.deepcopy(fresh)
    do = op.get("do")
    page = _page(doc, op.get("page")) if do not in layout_pages.PAGELESS else None
    if do in layout_pages.OPS:
        did = layout_pages.OPS[do](doc, fresh, page, op)
    elif do == "tabs":
        did = _on(doc, fresh, page, op)
    elif do == "regenerate":
        own = bool(op.get("own"))
        doc = controller_layout.regenerated(doc, fresh, page["id"], op.get("tab"), own)
        did = f"Regenerate {'what every tab shows' if own else _tab_called(page, op.get('tab')) or page['title']}"
    elif do == "move":
        did = _move(doc, page, op)
    elif do == "turn":
        did = _turn(doc, page, op)
    elif do == "kind":
        did = _kind(doc, page, op)
    elif do == "remove":
        did = _remove(page, op)
    elif do == "bind":
        did = _bind(page, op, offered)
    elif do == "label":
        did = _name_it(page, op, offered)
    elif do == "colour":
        did = _paint(page, op, offered)
    elif do == "set":
        did = _adjust(page, op, offered)
    elif do == "add":
        did = _add(doc, fresh, page, op, offered)
    elif do == "copy":
        did = _copy(doc, fresh, page, op)
    else:
        raise Error(f"the builder has no edit {do!r}")
    if op.get("only") is not None and do != "regenerate":
        did += f" on {_tab_called(page, op['only'])} alone"
    kept = controller_layout.stored(controller_layout.check(doc))
    # nothing edited, and nothing else of the user's in it (a page's title, the pages' order): the patch has none
    plain = not controller_layout.changes(kept) and kept == controller_layout.stored(controller_layout.check(copy.deepcopy(fresh)))
    return (None if plain else kept), did


def follows(page, offered):
    """What a control on `page` can play that follows its tabs, a parameter of each tab's own module:
    [{"label": what those modules are called alike, "tabs": [ids], "params": [{"name", "type",
    "bind": {"address": {tab: address}}}], "pads": [{"kind", "name", "bind": {"x", "y"}}]}]. Which
    modules stand for one another is read off the page's own widgets that play one for each tab:
    any parameter those modules have alike, whether the generator placed it or not."""
    of = {m["id"]: m for m in offered.modules}
    sets = []                                       # [{tab: instance}]
    for w, _ in controller_layout.placed(page):
        for value in (w.get("bind") or {}).values():
            if not isinstance(value, dict):
                continue
            tabs = {t: a.split("/")[2] for t, a in value.items() if a in offered}
            same = next((s for s in sets if any(s.get(t) == i for t, i in tabs.items())
                         and all(s.get(t, i) == i for t, i in tabs.items())), None)
            if same is not None:
                same.update(tabs)
            elif len(tabs) > 1:
                sets.append(tabs)
    order, out = [t["id"] for t in page.get("tabs", [])], []
    for tabs in sets:
        tabs = {t: tabs[t] for t in order if t in tabs}
        if len(set(tabs.values())) < 2:
            continue
        first, *_ = tabs.values()

        def at(address, instance, first=first):     # the same parameter of the module another tab plays
            return address.replace(f"/{first}/", f"/{instance}/", 1)
        params = [{"name": p["name"], "type": p["type"],
                   "bind": {"address": {t: at(p["address"], i) for t, i in tabs.items()
                                        if (offered.get(at(p["address"], i)) or {}).get("type") == p["type"]}}} for p in of[first]["params"]]
        there = {(p["kind"], p["x"], p["y"]) for i in tabs.values() for p in of[i]["pads"]}
        pads = [{"kind": p["kind"], "name": p["name"],
                 "bind": {f: {t: at(p[f], i) for t, i in tabs.items() if (p["kind"], at(p["x"], i), at(p["y"], i)) in there} for f in ("x", "y")}}
                for p in of[first]["pads"] if p["kind"] != "joystick"]           # which plays one camera
        called = [of[i]["label"] for i in tabs.values()]
        alike = touchosc_export._common(called)     # "Side A · S1 colour" and "Side B · S2 colour": "colour"
        label = alike.lstrip(" ·") if all(c.endswith(alike) for c in called) else " / ".join(dict.fromkeys(called))
        out.append({"label": label[:1].upper() + label[1:], "tabs": list(tabs), "params": params, "pads": pads})
    return out


def swatches(palette):
    """The palette's roles to pick a widget's colour from: [{"colour": the role, "label", "rgb"}]."""
    colours = {**touchosc_palette.PALETTE, **{k: v for k, v in (palette or {}).items() if v}}
    out = [{"colour": {"role": "tab"}, "label": "Its tab's", "rgb": None}]
    for role, entry in layout_tree.ROLES.items():
        out += [{"colour": {"role": role, "index": k}, "label": f"{role.capitalize()} {k + 1}", "rgb": touchosc_palette.to_hex(c)}
                for k, c in enumerate(colours[entry])]
    singles = {"master": colours["master"], "strip": touchosc_export.STRIP_COLOUR, "setup": colours["setup"]}
    return out + [{"colour": {"role": k}, "label": k.capitalize(), "rgb": touchosc_palette.to_hex(c)} for k, c in singles.items()]


def _named(w):
    """What the palette calls a widget that names what it plays in its settings (layout_tree.NAMING)."""
    s = w.get("settings") or {}
    if w["kind"] == "salvo":
        return f"{str(s.get('matrix', '')).replace('_', ' ')} · {s.get('salvo') or s.get('filter_set') or _called(w)}"
    return f"Source {s['place']}" if "place" in s else f"Input {s['input']}" if "input" in s else _called(w)


def palette(fresh):
    """What the builder offers to add: [{"page": a page's title, "widgets": [{"id", "label",
    "kind", "why": why it can't be added yet, or "", "plays": the addresses it plays, "colour": its
    own, or None}]}] of the generator's document `fresh`: every
    widget that plays something, named with the instance it plays ("side a s1 color · Saturation"),
    and before a card's its card whole."""
    def entry(w, label):
        return {"id": w["id"], "label": label, "kind": w["kind"], "why": layout_tree.uncopied(w),
                "plays": controller_layout.addresses(w), "colour": w.get("colour")}

    def offered(widgets):
        for w in widgets:
            if w["kind"] == controller_layout.CONTAINER:
                yield entry(w, f"{_called(w).lower()} · the whole card")
                yield from offered(w["widgets"])
            elif w["kind"] in layout_tree.NAMING:
                yield entry(w, _named(w))
            elif w["kind"] != "label" and w.get("bind"):
                of = _plays(w)[:-1]             # the instance, or the Matrix and its output
                yield entry(w, " · ".join([" ".join(of).replace("_", " "), _called(w)] if of else [_called(w)]))
    pages = [{"page": p["title"], "source": p["source"], "widgets": list(offered(p.get("widgets", [])))} for p in fresh["pages"]]
    return [p for p in pages if p["widgets"]]


class Locked:
    """layout_controls.Maker for a running patch, each control made in a hold of the host's lock of
    its own, and the Maker only once one is asked for. `thumbs`: as touchosc_export.xml_for_patch's."""

    def __init__(self, host, thumbs=False):
        self.host, self.thumbs, self.maker = host, thumbs, None

    def _maker(self):
        host = self.host
        if host.graph is None:
            raise layout_controls.Unbound("no patch")
        if self.maker is None:
            self.maker = layout_controls.Maker(host.patch(), dict(host.graph.instances), host.saved_patch(), self.thumbs)
        return self.maker

    def make(self, *args):
        return self.host.read(lambda: self._maker().make(*args))

    def gone(self, widget, tabs=()):
        return self.host.read(lambda: self._maker().gone(widget, tabs))

    def feeding(self, matrix_id):
        return self.host.read(lambda: self._maker().feeding(matrix_id))

    def routes(self, *args):
        return self.host.read(lambda: self._maker().routes(*args))


HELD = "Another controller is editing the layout"     # why a page is refused while another has the turn


class Held(ValueError):
    """Refused because another page has the turn at editing, and for that alone: the turn can be
    taken (Builder.take)."""


TRIES = 3               # times an edit is worked out while the patch's section keeps changing under it


class _Changed(Exception):
    """The patch's section is no longer the one an edit was worked out from (Builder._set)."""


class AllowEditing:
    """File > Settings > Web controller > Allow editing: whether pages on other computers may edit
    the layout. Off as the app starts, never kept, and off by itself EDITING_KEPT s after it was
    switched on or the last edit, whichever is later, so it is never left on into a show
    (scoobiekw/MagicLumenSynth#844). `clock()`: seconds, as time.monotonic."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()        # an edit that ends as it is switched off never switches it on again
        self.since = None                   # when it was switched on, or last edited; None: off

    def _on(self):
        if self.since is not None and self.clock() - self.since >= EDITING_KEPT:
            self.since = None
        return self.since is not None

    @property
    def on(self):
        with self.lock:
            return self._on()

    def switch(self, on):
        with self.lock:
            self.since = self.clock() if on else None

    def edited(self):
        """The layout was edited: counted from now, if it is on."""
        with self.lock:
            if self._on():
                self.since = self.clock()


class Builder:
    """One host's edit mode. `layout`: the served layout (served_layout.ServedLayout), whose
    `arrange` hook is this one's `arrange`; `colours()`: the palette the layout is generated in;
    `offered()`: whether pages may edit at all (File > Settings > Web controller > Allow editing);
    `on_air()`: why editing is refused now, or "" (an Output on air); `edited()`: told of each edit
    made. One page edits at a time:
    `begin(who)` takes the turn when nobody has it, `end(who)` gives it back, and `take(who)`
    takes it from whoever has it (a tablet left in edit mode)."""

    def __init__(self, host, colours=lambda: None, offered=lambda: True, on_air=lambda: "", edited=lambda: None):
        self.host, self.colours, self.offered, self.on_air, self.edited = host, colours, offered, on_air, edited
        self.lock = threading.RLock()   # one begin, edit or end at a time (each page has its thread)
        self.layout = None              # set by whoever makes the served layout with self.arrange
        self.editor = None              # who edits now
        self.reading = None             # what arrange read of the layout it last arranged while someone edits, and "size": its nodes
        self.told = None                # the modules the page that edits was last told of (state)
        self.warned = {}                # each page's warnings, while it is the same (controller_layout.warnings)
        self.arranged = None            # the section the served layout was last arranged by
        self.kept = None                # (the served layout's generation, the Read of it, what the patch offered then: Offered)

    def section(self):
        host = self.host
        return host.read(lambda: copy.deepcopy(host.fields.get(controller_layout.FIELD)))

    def arrange(self, root):
        """The served layout's arrange hook: tree `root` arranged by the running patch's Layout
        document (layout_tree.arrange); its notes. A patch with nothing edited is not touched,
        and not read either unless someone is editing."""
        if self.host.graph is None:
            return []
        section = self.section()
        if section != self.arranged and self.layout is not None:
            self.layout.whole = True                # an edit: every control's script starts again (ServedLayout.refresh)
        self.arranged = section
        if self.editor is None and not controller_layout.changes(section):
            return []
        reading = {} if self.editor is not None else None
        generation, colours = self.layout.generation if self.layout is not None else None, self.colours()
        if self.kept is None or generation is None or self.kept[0] != generation:
            self.kept = generation, layout_tree.Read(root, colours), self.host.read(self._offered)
        _, read, offered = self.kept
        notes = layout_tree.arrange(root, section, colours, reading, Locked(self.host, thumbs=True), read)
        if reading is not None:
            reading["offered"] = offered
        if reading is not None and self.editor is not None:    # not one read as the editing ended
            reading["size"] = layout_tree.count(root)          # the layout as arranged: what rule 7's budget counts (#838)
            self.reading = reading
        for note in notes:
            log.warning("the controller layout: %s", note)
        return notes

    def _offered(self):
        """What the running patch has to bind and to add whole (Offered); under the host's lock."""
        if self.host.graph is None:
            return Offered()
        return offers(self.host.patch(), dict(self.host.graph.instances))

    def barred(self, who):
        """Why `who` may not edit now, whoever has the turn, or "": Allow editing is off (which is
        for pages on other computers: the layout editor's window on this one, a `who` whose
        `local` is true, may whatever it says), or an Output is on air (looked at only for a
        `who` the setting lets edit). The Controller window, a `who` whose `plays` is true, never may (#906)."""
        if getattr(who, "plays", False):
            return "This window only plays the layout: Window > Layout editor edits it"
        if not (getattr(who, "local", False) or self.offered()):
            return "Editing is off: File > Settings > Web controller > Allow editing switches it on"
        return self.on_air()

    def refused(self, who, taking=False):
        """Why `who` can't edit now, or ""; `taking`: nor take the turn from whoever has it."""
        why = self.barred(who)
        if not why and not taking and self.editor is not None and self.editor is not who:
            return HELD
        return why

    def _allowed(self, who, taking=False):
        """Raises ValueError saying why `who` can't edit now (`refused`): Held when it is only
        that another has the turn."""
        why = self.refused(who, taking)
        if why:
            raise Held(why) if why == HELD else ValueError(why)

    def begin(self, who):
        """`who` starts editing: the builder's state (`state`). Raises ValueError saying why not,
        Held when another has the turn."""
        return self._start(who, False)[0]

    def take(self, who):
        """`who` starts editing, taking the turn from whoever has it: (the builder's state, who
        had the turn until now, or None). Raises ValueError saying why not."""
        return self._start(who, True)

    def _start(self, who, taking):
        with self.lock:
            if getattr(who, "closed", False):      # gone while it waited for the lock: its page asks again on a new socket
                raise ValueError("The page has gone")
            self._allowed(who, taking)
            was = self.editor if self.editor is not who else None
            self.editor, self.reading, self.told = who, None, None
            try:
                self.layout.refresh(force=True)     # read for the builder (arrange, above)
                return self.state(), was
            except Exception:
                self.end(who)
                raise

    def end(self, who):
        with self.lock:
            if self.editor is who:
                self.editor, self.reading = None, None

    def stop(self):
        """End the turn of whoever edits, if they no longer may (`barred`): (who it was, why), or
        (None, "")."""
        with self.lock:
            why = self.barred(self.editor) if self.editor is not None else ""
            if not why:
                return None, ""
            who, self.editor, self.reading = self.editor, None, None
            return who, why

    def steps(self):
        """{"undo": what the patch's Undo would take back, when that is a step of the Layout
        document alone, else None; "redo": likewise}: the builder takes back its own kind of
        edit, never one to the node graph (the app's Edit > Undo takes any)."""
        labels, ours = self.host.history(), self.host.history_only(controller_layout.FIELD)
        return {k: labels[k] if ours[k] else None for k in (graph_history.UNDO, graph_history.REDO)}

    def state(self):
        """What the builder's page draws: {"doc": the document in full, "nodes": {widget id: the
        ids of its nodes in the served layout, its control first}, "names": {widget id: what to
        call it}, "warnings" (controller_layout.warnings: the document's, and the served layout's
        over the node budget, which is no page's: its "page" None),
        "notes": what of the document the served layout can't show yet, "palette" (`palette`),
        "pages": {page id: {"node": its group's id in the served layout, "goes": where the top bar finds it}},
        "unbound": {the id of a widget that plays nothing the patch has now: the address it played},
        "undo", "redo": what Undo and Redo would do here (`steps`), or None, "grid", "turns": the
        kinds Turn turns, "forms": {widget id: what it can become (`forms`)} of those that can,
        "can": {widget id: what Edit… can change of it (`can`)}, "settings": {kind: [{"key", "label",
        "options": [{"value", "label"}]}]}, "colours": [{"colour", "label", "rgb"}] of the palette,
        "modules": what the patch has to bind (layout_controls.catalogue), "wholes": the Groups and
        modules to add whole, [{"id", "kind", "label", "count": their controls}], "follows": {page id:
        what follows its tabs (`follows`)}}. Those three, some 250 KB of the Performance instrument's, are
        left out while they are as the page was last told."""
        reading = self.reading
        if reading is None:
            raise ValueError("The layout couldn't be read for editing" + (f": {self.layout.error}" if self.layout.error else ""))
        steps, offered = self.steps(), reading["offered"]
        has = {"modules": offered.modules, "wholes": [{k: o[k] for k in ("id", "kind", "label")} | {"count": len(o["binds"])} for o in offered.wholes],
               "follows": {p["id"]: follows(p, offered) for p in reading["fresh"]["pages"] if p.get("tabs")}}
        new, self.told = has != self.told, has
        every = [w for p in reading["doc"]["pages"] for w, _ in controller_layout.placed(p)]
        names = {w["id"]: _called(w) for w in every}
        return {"doc": reading["doc"], "nodes": reading["nodes"], "names": names, "pages": reading["pages"], "unbound": reading["unbound"],
                "warnings": controller_layout.warnings(reading["doc"], reading["size"], self.warned), "notes": list(self.layout.notes),
                "palette": palette(reading["fresh"]), "undo": steps[graph_history.UNDO], "redo": steps[graph_history.REDO],
                "grid": controller_layout.GRID, "turns": list(TURNS),
                "forms": {w["id"]: some for w, some in ((w, forms(w)) for w in every) if some},
                "can": {w["id"]: some for w, some in ((w, can(w, reading["offered"])) for w in every) if some},
                "settings": {kind: [{"key": key, "label": text, "options": [{"value": v, "label": t} for v, t in options]}
                                    for key, text, options in rows] for kind, rows in SETTINGS.items()},
                "colours": swatches(self.colours()), **(has if new else {})}

    def edit(self, who, op):
        """`who`, editing, does `op`: an edit (`edit`), or {"do": "undo"} or {"do": "redo"}, the
        patch's own while its step is one of the Layout document's (`steps`). The builder's state
        after it. Raises ValueError for one that can't be done."""
        with self.lock:
            self._allowed(who)
            if self.editor is not who:
                raise ValueError("Start editing first")
            host, do = self.host, op.get("do") if isinstance(op, dict) else None
            # on the frame thread, and applied when it returns: a step of the Layout document compiles nothing
            if do in (graph_history.UNDO, graph_history.REDO):
                host.at_next_frame(lambda: self._take_back(do))
            else:
                self._make(op)
            self.edited()
            self.layout.refresh()
            return self.state()

    def _make(self, op):
        """Do the edit `op` to the patch's section. It is worked out here, on the asking page's
        thread (tens of ms on a big layout: never the frame's), and the frame sets it only if the
        section is still the one it was worked out from (`_set`): the app's Undo or Redo of a
        layout step may land in between, and the section is set whole, so an edit set as worked
        out would bring that step back (#841). Then it is worked out again from the layout as it
        is now, TRIES times at most."""
        for left in reversed(range(TRIES)):
            reading = self.reading
            if reading is None:
                raise ValueError("The layout couldn't be read for editing")
            was = self.section()
            section, did = edit(was, reading["fresh"], op, reading["offered"])
            try:
                self.host.at_next_frame(lambda: self._set(was, section, did))    # noqa: B023 (run before the next turn)
                return
            except _Changed:
                if not left:
                    raise ValueError("The layout changed as the edit was made: try it again") from None
                self.layout.refresh()               # read again, as it is now

    def _set(self, was, section, did):
        """Set the patch's section to `section`, a step named `did`, if it is still `was`, looked
        at and set in one hold of the host's lock (Host.edit). Raises _Changed if it isn't."""
        host = self.host

        def step(patch):
            if host.fields.get(controller_layout.FIELD) != was:
                raise _Changed
            return [{"op": controller_layout.OP, "section": section}]
        host.edit(step, did)

    def _take_back(self, do):
        """Undo or redo (`do`) the patch's last step, if it is one of the Layout document's. Which
        step that is is looked at as it is taken, in one hold of the host's lock (Host.edit):
        looked at when the page asked, an edit of the app's that landed before the frame took this
        one would be the step taken back, a node graph's (#841). Raises ValueError when it isn't."""
        def step(patch):
            if self.steps()[do] is None:
                raise ValueError(f"Nothing of the layout to {do}: the patch's last step is the app's to {do}")
            return [{"op": do}]
        self.host.edit(step)
