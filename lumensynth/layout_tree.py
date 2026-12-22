"""A patch's Layout document onto the layout both controllers are served
(scoobiekw/MagicLumenSynth#688, step 2): the web controller and TouchOSC draw the tree
touchosc_export generates (served_layout.py), and `arrange` changes that tree to show what the
patch's "controller_layout" has edited, so an edit shows on both.

Each widget of the document was read from nodes of the generated tree (controller_layout.from_tree
says which), and keeps their behaviour: their scripts, tags and messages are the generator's
still. What the document decides is where a widget stands, how big it is, and whether it is there:

- a widget moved or resized has its nodes moved and scaled with it (its name, ring and box too; a
  Nest control's place for each routed input, its "moves");
- a widget of the generator's that an edited tab or page no longer has is taken out;
- everything generated is as the generator made it, and a patch with no edit is not touched at all.

What it can't show yet is returned as notes, and the layout is the generator's there: a widget
the generator doesn't make (one added in the builder), a binding changed, and a widget that
stands differently on some of the tabs that share it (the tree has one control for them all).
"""
import math

from . import controller_layout

EDITED = controller_layout.EDITED


def edited(section):
    """Whether Layout document `section` (a patch's, or None) has anything edited to show."""
    pages = section.get("pages") if isinstance(section, dict) else None
    return isinstance(pages, list) and any(
        isinstance(p, dict) and (p.get("ownership") == EDITED or any(
            isinstance(t, dict) and t.get("ownership") == EDITED for t in p.get("tabs") or [])) for p in pages)


def _set(n, key, value):
    n[2][:] = [[kind, k, value if k == key else v] for kind, k, v in n[2]]


def _frame(n):
    return [float(v) for v in controller_layout._prop(n, "frame")]


def _placed(frame):
    return [float(round(v)) for v in frame]


def _move(entry, was, now, widget):
    """Move the nodes of one widget from frame `was` to `now` (both on the canvas), scaled with it."""
    _, (ox, oy), nodes = entry
    first = nodes[0]
    tag = controller_layout._prop(first, "tag") or ""
    follows = any(line.startswith("at ") for line in tag.split("\n"))
    if follows:                                     # a Nest control: it stands where its tag says for each input
        x, y, w, h = _frame(first)
        was = [x + ox, y + oy, w, h]
    sx, sy = (now[2] / was[2] if was[2] else 1), (now[3] / was[3] if was[3] else 1)
    for n in nodes:
        x, y, w, h = _frame(n)
        _set(n, "frame", _placed([now[0] + (x + ox - was[0]) * sx - ox, now[1] + (y + oy - was[1]) * sy - oy, w * sx, h * sy]))
    if follows:
        moves = (widget.get("settings") or {}).get("moves") or {}
        lines = []
        for line in tag.split("\n"):
            if line.startswith("at "):
                n = line[3:].split("=")[0]
                x, y, w, h = moves.get(n) or now
                line = f"at {n}=" + " ".join(str(int(round(v))) for v in (x - ox, y - oy, w, h))
            lines.append(line)
        _set(first, "tag", "\n".join(lines))


def _remove(entry):
    home, _, nodes = entry
    gone = {id(n) for n in nodes}
    home[5][:] = [c for c in home[5] if id(c) not in gone]


def _stands(widget, frame):
    """Where a widget stands, to tell whether it moved: its frame on the canvas and its "moves"."""
    return [float(v) for v in frame], (widget.get("settings") or {}).get("moves") or {}


def arrange(root, section, palette=None):
    """Change `root`, the generated layout's tree (touchosc_wire.tree's), to show Layout document
    `section` (a patch's "controller_layout", as stored; None for a patch without one). `palette`:
    the colours the layout was generated in. Returns notes, [text], of what the document has that
    the tree can't show yet. Raises controller_layout.LayoutDocumentError for a section that isn't
    a Layout document. A section with nothing edited changes nothing and reads nothing."""
    if not edited(section):
        return []
    doc = controller_layout.check(section)
    if not controller_layout.editable(doc):
        return []
    nodes = {}
    fresh = controller_layout.from_tree(root, palette, nodes)
    made = {p["source"]: p for p in fresh["pages"]}
    notes = []
    for page in controller_layout.drawn(doc, fresh)["pages"]:
        theirs = made.get(page.get("source"))
        if theirs is None:
            notes.append(f'page "{page["id"]}" is not one the generator makes')
            continue
        if not edited({"pages": [page]}):
            continue
        was = {w["id"]: (w, frame) for w, frame in controller_layout.placed(theirs)}
        now = {w["id"]: (w, frame) for w, frame in controller_layout.placed(page)}
        notes += [f'"{wid}" on page "{page["id"]}" is not one the generator makes'
                  for wid in now if wid.rstrip("~") not in was]
        for wid, (w, frame) in was.items():
            mine, rest = now.get(wid), now.get(wid + "~")
            if mine is None and rest is None:
                _remove(nodes[wid])
                continue
            if mine is None or rest is not None:    # its tabs are some edited, some generated: one control in the tree
                if mine is None or _stands(*mine) != _stands(*rest):
                    notes.append(f'"{wid}" on page "{page["id"]}" differs between the tabs that share it')
                continue
            if mine[0].get("bind") != w.get("bind") or mine[0]["kind"] != w["kind"]:
                notes.append(f'"{wid}" on page "{page["id"]}" plays something else than the generator\'s')
            if _stands(*mine) != _stands(w, frame) and all(math.isfinite(v) for v in mine[1]):
                _move(nodes[wid], frame, mine[1], mine[0])
    return notes
