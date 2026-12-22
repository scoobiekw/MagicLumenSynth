"""The builder (scoobiekw/MagicLumenSynth#688, ADR 0016): the web controller's edit mode, and what
it does to a patch's Layout document (controller_layout.py).

`edit` is one thing the builder's page asks, done to the document: a new section for the patch to
store, and what it did, for Undo.
    {"do": "move", "page": id, "id": widget id, "frame": [x, y, w, h]}
        where the widget stands on the canvas now, and how big (a container takes its widgets
        with it; a Nest control stands there whatever its output routes)
    {"do": "remove", "page": id, "id": widget id}       a container goes with its widgets
    {"do": "add", "page": id, "from": widget id, "at": [x, y]}
        a copy of a widget the generator makes, of any page, added to this one where every tab
        shows it, on the canvas and at most a third of it either way; not yet a container, a Nest
        control, or one that plays something else on each tab
    {"do": "turn", "page": id, "id": widget id}
        a fader's or a tab row's direction, the other of vertical and horizontal: its frame's
        width and height change places about its centre, on the grid and kept on the canvas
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
STANDS = {"fader": "vertical", "tab_row": "horizontal"}     # the kinds with a direction: each one's when it doesn't say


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
    return (w["kind"].replace("_", " ") + (f" {last}" if last.isdigit() else "")).capitalize()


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
        w["frame"] = [x - ox, y - oy, width, height]
        if "moves" in (w.get("settings") or {}):    # a Nest control: one place now, whatever is routed
            w["settings"] = {k: v for k, v in w["settings"].items() if k != "moves"}
    controller_layout.mark_edited(page, scopes)
    return f"{'Resize' if resized else 'Move'} {_called(parts[0][0])}"


def _turn(doc, page, op):
    parts = _parts(page, op.get("id"))
    first, _, (ox, oy), _ = parts[0]
    if first["kind"] not in STANDS:
        raise Error(f"{_called(first)} has no direction to turn: a fader or a tab row has")
    usual = STANDS[first["kind"]]
    other = next(o for o in ("vertical", "horizontal") if o != (first.get("settings") or {}).get(ORIENTATION, usual))
    x, y, width, height = first["frame"]
    grid, canvas = doc["grid"], doc["canvas"]
    size = [min(height, canvas[0]), min(width, canvas[1])]              # no longer than the canvas
    centre = (x + ox + width / 2, y + oy + height / 2)
    at = [max(0, min(math.floor((c - v / 2) / grid + 0.5) * grid, most - v)) for c, v, most in zip(centre, size, canvas)]   # a half goes up, as the page snaps
    scopes = _edited(page, parts)
    for w, _, (px, py), _ in parts:
        settings = {k: v for k, v in (w.get("settings") or {}).items() if k != ORIENTATION}
        if other != usual:
            settings[ORIENTATION] = other
        w.update(frame=[at[0] - px, at[1] - py, *size], settings=settings)
        if not settings:
            del w["settings"]
    controller_layout.mark_edited(page, scopes)
    return f"Turn {_called(first)}"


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
    wid = next(i for i in iter(lambda: f"{ADDED}{source['kind']}/{secrets.token_hex(3)}", None) if i not in used)
    w = {k: copy.deepcopy(v) for k, v in source.items() if k != "tabs"}
    width, height = (min(v, most // 3) for v, most in zip(source["frame"][2:], doc["canvas"]))    # a Setup page's fader is the page high
    w.update(id=wid, frame=[max(0, min(x, doc["canvas"][0] - width)), max(0, min(y, doc["canvas"][1] - height)),
               width, height])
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
    widget that plays something, named with the instance it plays ("side a s1 color · Saturation")."""
    def offered(widgets):
        for w in widgets:
            if w["kind"] == controller_layout.CONTAINER:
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
        self.reading = None             # what arrange read of the layout it last arranged while someone edits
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
        call it}, "warnings" (controller_layout.warnings),
        "notes": what of the document the served layout can't show yet, "palette" (`palette`),
        "undo", "redo": what Undo and Redo would do here (`steps`), or None, "grid", "turns": the
        kinds Turn turns}."""
        reading = self.reading
        if reading is None:
            raise ValueError("The layout couldn't be read for editing" + (f": {self.layout.error}" if self.layout.error else ""))
        steps = self.steps()
        names = {w["id"]: _called(w) for p in reading["doc"]["pages"] for w, _ in controller_layout.placed(p)}
        return {"doc": reading["doc"], "nodes": reading["nodes"], "names": names,
                "warnings": controller_layout.warnings(reading["doc"]), "notes": list(self.layout.notes),
                "palette": palette(reading["fresh"]), "undo": steps[graph_history.UNDO], "redo": steps[graph_history.REDO],
                "grid": controller_layout.GRID, "turns": list(STANDS)}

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
