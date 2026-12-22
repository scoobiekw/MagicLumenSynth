"""The builder (scoobiekw/MagicLumenSynth#688, ADR 0016): the web controller's edit mode, and what
it does to a patch's Layout document (controller_layout.py).

`edit` is one thing the builder's page asks, done to the document: a new section for the patch to
store, and what it did, for Undo.
    {"do": "move", "page": id, "id": widget id, "frame": [x, y, w, h]}
        where the widget stands on the canvas now, and how big (a container resized scales its
        widgets with it; a container takes its widgets
        with it; a Nest control stands there whatever its output routes)
    {"do": "remove", "page": id, "id": widget id}       a container goes with its widgets
    {"do": "add", "page": id, "from": widget id, "at": [x, y]}
        a copy of a widget the generator makes, of any page, added to this one where every tab
        shows it, on the canvas and at most a third of it either way; or of a module's card, whole
        and as big as it is, with a widget for each of its controls, then edited singly. Not yet a
        Nest control, or one that plays something else on each tab (or a card with one)
    {"do": "turn", "page": id, "id": widget id}
        a fader's, a wheel's or a tab row's direction, the other of vertical and horizontal: its frame's
        width and height change places about its centre, on the grid and kept on the canvas. A
        choice too: its row of buttons a column (10 × 1 as 1 × 10) and back, a grid's lines its
        columns (5 × 2 as 2 × 5)
    {"do": "kind", "page": id, "id": widget id, "kind": kind, "columns": n or absent}
        another kind that plays the same thing (`forms` lists them): a float as a fader, a
        wheel or a zoom rocker; a choice as a row, or with "columns" a grid that many across (1: a
        column), its frame made to fit with its steps the size they were. Its binding,
        label, colour and frame are kept, and the settings the new kind has; a kind that plays
        something else is refused
    {"do": "regenerate", "page": id, "tab": tab id or None}
        the page, or one of its tabs, as the generator makes it: what was edited there is gone
An edit to a widget is one to every tab that shows it, and to every tab that shows the card it
is in (controller_layout.mark_edited); the rest of the page stays generated. Both controllers
have one control for a widget whatever tabs show it, so every part of it is edited alike.

`Builder` is one host's edit mode: who may edit and when (ADR 0016: allowed by a setting, off by
default; never while an Output is on air; one page at a time, whose turn another may take), the
served layout arranged by the document (layout_tree.arrange, for both controllers), and each edit
applied to the running patch as a step of its undo history (Host.apply_edits).
"""
import copy
import logging
import math
import secrets
import threading

from . import controller_layout
from . import graph_history
from . import layout_tree

log = logging.getLogger(__name__)

LEAST = controller_layout.GRID                  # a widget's least width and height
ADDED = "added/"                                # how the id of a widget made here starts: added/<kind>/<six random hex digits>
Error = controller_layout.LayoutDocumentError
ORIENTATION = "orientation"                     # the setting Turn changes
STANDS = {"fader": "vertical", "wheel": "vertical", "tab_row": "horizontal"}     # the kinds with a direction: each one's when it doesn't say
TURNS = (*STANDS, "choice")                     # the kinds Turn turns: those, and a row of buttons (its `columns`)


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


def _parts(page, wid):
    """[(the widget, the list it is in, its container's corner on the canvas, the page's own widget
    it is or is in)] of widget `wid` and of the "~" parts other tabs keep of it (a widget whose
    tabs weren't edited together is one for each, controller_layout.mark_edited): `wid`'s first."""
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
    last = w["id"].rsplit("/", 1)[-1]               # a Nest mark, a crosspoint: which of them
    if w["kind"] == controller_layout.CONTAINER and not w["id"].startswith(ADDED):
        return last.replace("_", " ").capitalize()  # a module's card: its instance
    return (w["kind"].replace("_", " ") + (f" {last}" if last.isdigit() else "")).capitalize()


def _scaled(widgets, sx, sy):
    """The widgets of a container that was made `sx` as wide and `sy` as high, with it: each
    one's edges where they were of its width and height, no smaller than a point; a container's
    own widgets with it."""
    for w in widgets:
        x, y, width, height = w["frame"]
        left, top = int(round(x * sx)), int(round(y * sy))
        now = [left, top, max(1, int(round((x + width) * sx)) - left), max(1, int(round((y + height) * sy)) - top)]
        if w["kind"] == controller_layout.CONTAINER:
            _scaled(w["widgets"], now[2] / width if width else 1, now[3] / height if height else 1)
        w["frame"] = now


def _move(doc, page, op):
    parts = _parts(page, op.get("id"))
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
            _scaled(w["widgets"], width / w["frame"][2] if w["frame"][2] else 1, height / w["frame"][3] if w["frame"][3] else 1)
        w["frame"] = [x - ox, y - oy, width, height]
        if "moves" in (w.get("settings") or {}):    # a Nest control: one place now, whatever is routed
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
    parts = _parts(page, op.get("id"))
    first, _, (ox, oy), _ = parts[0]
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
    return {"xy": "an XY pad"}.get(kind) or f"a {kind.replace('_', ' ')}"


def _grid(w):
    """How many columns the choice `w` is a grid of; None for a row."""
    return (w.get("settings") or {}).get("columns")


def _grids(w):
    """The column counts choice `w` can be a grid of: those that make more than one line of its
    steps (controller_layout.lines: 4 steps 3 across are one line), for steps that are names (the
    layout draws no other as a grid: a Router's inputs are as many as it offers)."""
    settings = w.get("settings") or {}
    if not isinstance(settings.get("choices"), list) or settings.get("labels", "names") != "names":
        return []
    count = len(settings["choices"])
    return [n for n in range(2, count) if len(controller_layout.lines(count, n)) > 1]


def _fits(w):
    """The grids the bar offers choice `w` to fit in, as columns, the most first: for each number
    of lines the fewest columns that hold its steps (10 steps: 5 × 2, 4 × 3, 2 × 5), where the
    lines come out so (7 steps 3 across are 2 lines, 3 and 4: not offered)."""
    count = _count(w)
    return [n for n in reversed(_grids(w))
            if len(controller_layout.lines(count, n)) == math.ceil(count / n) and n == math.ceil(count / math.ceil(count / n))]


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


def forms(w):
    """What widget `w` can become and still play the same thing (the builder's swap), but what it
    is: [{"kind", "label": the bar's text, "columns": a choice's as a grid}]."""
    settings = w.get("settings") or {}
    if w["kind"] in controller_layout.FLOATS and not settings.get("spring"):
        return [{"kind": k, "label": k.replace("_", " ").capitalize()} for k in controller_layout.FLOATS if k != w["kind"]]
    if w["kind"] == "choice":
        count = _count(w) if isinstance(settings.get("choices"), list) else None      # a Router's inputs: as many as it offers
        row = [{"kind": "choice", "label": f"Row, {count} × 1" if count else "Row"}] if _grid(w) else []
        fits = [{"kind": "choice", "label": f"Fit in {n} × {math.ceil(count / n)}", "columns": n} for n in _fits(w) if n != _grid(w)]
        column = [{"kind": "choice", "label": f"Column, 1 × {count}" if count else "Column", "columns": 1}] if _grid(w) != 1 else []
        return row + fits + column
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
    parts = _parts(page, op.get("id"))
    first, kind, columns, reform = parts[0][0], op.get("kind"), op.get("columns"), None
    name, settings = _called(first), first.get("settings") or {}
    if first["kind"] == "choice" and kind == "choice":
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
        if reform:
            w["frame"] = _reformed(w["frame"], *reform, (ox, oy), doc["canvas"])
    controller_layout.mark_edited(page, scopes)
    return did


def _remove(page, op):
    parts = _parts(page, op.get("id"))
    scopes = _edited(page, parts)
    for w, among, *_ in parts:
        among.remove(w)
    controller_layout.mark_edited(page, scopes)
    return f"Remove {_called(parts[0][0])}"


def _add(doc, fresh, page, op):
    source = next((w for p in fresh["pages"] for w, _ in controller_layout.placed(p) if w["id"] == op.get("from")), None)
    if source is None:
        raise Error(f'the generator makes no widget "{op.get("from")}"')
    why = layout_tree.uncopied(source)
    if why:
        raise Error(f"{_called(source)}: {why}")
    x, y = _whole(op.get("at"), 2)
    used = {w["id"] for p in doc["pages"] for w, _ in controller_layout.placed(p)}

    def own(made):                                  # an id of its own, and its widgets': it shows where its page or its card does
        wid = next(i for i in iter(lambda: f"{ADDED}{made['kind']}/{secrets.token_hex(3)}", None) if i not in used)
        used.add(wid)
        made.update(id=wid)
        made.pop("tabs", None)
        for inner in made.get("widgets", []):
            own(inner)
    w = copy.deepcopy(source)
    whole = source["kind"] == controller_layout.CONTAINER
    if whole:                                       # a card: as big as it is, called what it was, and which card it is a copy of
        w.update(label=_called(source), settings={**(source.get("settings") or {}), "of": source["id"]})
    own(w)
    width, height = (min(v, most if whole else most // 3) for v, most in zip(source["frame"][2:], doc["canvas"]))    # a Setup page's fader is the page high
    w = {k: w[k] for k in ("id", "kind", "frame", "bind", "label", "colour", "settings", "widgets") if k in w}
    w.update(frame=[max(0, min(x, doc["canvas"][0] - width)), max(0, min(y, doc["canvas"][1] - height)), width, height])
    page.setdefault("widgets", []).append(w)
    controller_layout.mark_edited(page, [None])
    return f"Add {_called(w)}"


def edit(section, fresh, op):
    """(The section a patch stores, None for none; what it did, for Undo) of `op` (see the module
    docstring) done to `section`, a patch's Layout document as stored or None, with `fresh` the
    document the generator makes of the patch now. Raises controller_layout.LayoutDocumentError."""
    if not isinstance(op, dict):
        raise Error("an edit is an object")
    if section is not None and not controller_layout.editable(controller_layout.check(section)):
        raise Error("this patch's layout was made by a newer MagicLumenSynth: it is shown, and kept as it is")
    doc = controller_layout.drawn(controller_layout.check(section), fresh) if section is not None else copy.deepcopy(fresh)
    do = op.get("do")
    page = _page(doc, op.get("page"))
    if do == "regenerate":
        doc = controller_layout.regenerated(doc, fresh, page["id"], op.get("tab"))
        tab = next((t for t in page.get("tabs", []) if t["id"] == op.get("tab")), None)
        did = f"Regenerate {(tab or {}).get('label') or page['title']}"
    elif do == "move":
        did = _move(doc, page, op)
    elif do == "turn":
        did = _turn(doc, page, op)
    elif do == "kind":
        did = _kind(doc, page, op)
    elif do == "remove":
        did = _remove(page, op)
    elif do == "add":
        did = _add(doc, fresh, page, op)
    else:
        raise Error(f"the builder has no edit {do!r}")
    kept = controller_layout.stored(controller_layout.check(doc))
    # nothing edited, and nothing else of the user's in it (a page's title, the pages' order): the patch has none
    plain = not controller_layout.edited(kept) and kept == controller_layout.stored(controller_layout.check(copy.deepcopy(fresh)))
    return (None if plain else kept), did


def palette(fresh):
    """What the builder offers to add: [{"page": a page's title, "widgets": [{"id", "label",
    "kind", "why": why it can't be added yet, or ""}]}] of the generator's document `fresh`: every
    widget that plays something, named with the instance it plays ("side a s1 color · Saturation"),
    and before a card's its card whole."""
    def offered(widgets):
        for w in widgets:
            if w["kind"] == controller_layout.CONTAINER:
                yield {"id": w["id"], "label": f"{_called(w).lower()} · the whole card", "kind": w["kind"], "why": layout_tree.uncopied(w)}
                yield from offered(w["widgets"])
            elif w["kind"] != "label" and w.get("bind"):
                of = _plays(w)[:-1]             # the instance, or the Matrix and its output
                yield {"id": w["id"], "label": " · ".join([" ".join(of).replace("_", " "), _called(w)] if of else [_called(w)]),
                       "kind": w["kind"], "why": layout_tree.uncopied(w)}
    pages = [{"page": p["title"], "widgets": list(offered(p.get("widgets", [])))} for p in fresh["pages"]]
    return [p for p in pages if p["widgets"]]


HELD = "Another controller is editing the layout"     # why a page is refused while another has the turn


class Held(ValueError):
    """Refused because another page has the turn at editing, and for that alone: the turn can be
    taken (Builder.take)."""


TRIES = 3               # times an edit is worked out while the patch's section keeps changing under it


class _Changed(Exception):
    """The patch's section is no longer the one an edit was worked out from (Builder._set)."""


class Builder:
    """One host's edit mode. `layout`: the served layout (served_layout.ServedLayout), whose
    `arrange` hook is this one's `arrange`; `colours()`: the palette the layout is generated in;
    `offered()`: whether pages may edit at all (File > Settings > Web controller > Allow editing);
    `on_air()`: why editing is refused now, or "" (an Output on air). One page edits at a time:
    `begin(who)` takes the turn when nobody has it, `end(who)` gives it back, and `take(who)`
    takes it from whoever has it (a tablet left in edit mode)."""

    def __init__(self, host, colours=lambda: None, offered=lambda: True, on_air=lambda: ""):
        self.host, self.colours, self.offered, self.on_air = host, colours, offered, on_air
        self.lock = threading.RLock()   # one begin, edit or end at a time (each page has its thread)
        self.layout = None              # set by whoever makes the served layout with self.arrange
        self.editor = None              # who edits now
        self.reading = None             # what arrange read of the layout it last arranged while someone edits, and "size": its nodes
        self.arranged = None            # the section the served layout was last arranged by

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
        if self.editor is None and not controller_layout.edited(section):
            return []
        reading = {} if self.editor is not None else None
        notes = layout_tree.arrange(root, section, self.colours(), reading)
        if reading is not None and self.editor is not None:    # not one read as the editing ended
            reading["size"] = layout_tree.count(root)          # the layout as arranged: what rule 7's budget counts (#838)
            self.reading = reading
        for note in notes:
            log.warning("the controller layout: %s", note)
        return notes

    def refused(self, who, taking=False):
        """Why `who` can't edit now, or ""; `taking`: nor take the turn from whoever has it."""
        if not self.offered():
            return "Editing is off: File > Settings > Web controller > Allow editing switches it on"
        if not taking and self.editor is not None and self.editor is not who:
            return HELD
        return self.on_air()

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
            self._allowed(who, taking)
            was = self.editor if self.editor is not who else None
            self.editor, self.reading = who, None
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
        """End the turn of whoever edits (editing was switched off): who it was, or None."""
        with self.lock:
            who, self.editor, self.reading = self.editor, None, None
            return who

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
        "undo", "redo": what Undo and Redo would do here (`steps`), or None, "grid", "turns": the
        kinds Turn turns, "forms": {widget id: what it can become (`forms`)} of those that can}."""
        reading = self.reading
        if reading is None:
            raise ValueError("The layout couldn't be read for editing" + (f": {self.layout.error}" if self.layout.error else ""))
        steps = self.steps()
        every = [w for p in reading["doc"]["pages"] for w, _ in controller_layout.placed(p)]
        names = {w["id"]: _called(w) for w in every}
        return {"doc": reading["doc"], "nodes": reading["nodes"], "names": names,
                "warnings": controller_layout.warnings(reading["doc"], reading["size"]), "notes": list(self.layout.notes),
                "palette": palette(reading["fresh"]), "undo": steps[graph_history.UNDO], "redo": steps[graph_history.REDO],
                "grid": controller_layout.GRID, "turns": list(TURNS),
                "forms": {w["id"]: can for w, can in ((w, forms(w)) for w in every) if can}}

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
            section, did = edit(was, reading["fresh"], op)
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

        def step():
            if host.fields.get(controller_layout.FIELD) != was:
                raise _Changed
            return [{"op": controller_layout.OP, "section": section}]
        host.edit(step, did)

    def _take_back(self, do):
        """Undo or redo (`do`) the patch's last step, if it is one of the Layout document's. Which
        step that is is looked at as it is taken, in one hold of the host's lock (Host.edit):
        looked at when the page asked, an edit of the app's that landed before the frame took this
        one would be the step taken back, a node graph's (#841). Raises ValueError when it isn't."""
        def step():
            if self.steps()[do] is None:
                raise ValueError(f"Nothing of the layout to {do}: the patch's last step is the app's to {do}")
            return [{"op": do}]
        self.host.edit(step)
