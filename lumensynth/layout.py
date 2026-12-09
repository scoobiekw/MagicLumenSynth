"""The pane layout (#76): the page's panes tiled with shared gutters, in the host's window and in
other windows (for other screens), saved in the patch as "layout".

    {"windows": [{"id": "main", "root": node},
                 {"id": "window2", "root": node, "bounds": [x, y, width, height]}]}
    node: {"pane": "<pane id>"}
          {"split": "row" | "column", "children": [node, ...], "sizes": [fraction, ...]}

A row lays its children out left to right, a column top to bottom; sizes are their shares (they
add up to 1), so dragging the gutter between two children moves share from one to the other.
"main" is the host's own window; the others are windows the page opened, with where they were on
screen (bounds, in screen pixels) when there is one. The panes are the master clock ("clock"),
the Looks ("looks"), the instances' parameters ("parameters"), the node graph ("graph", #77:
node_graph.py) and one per Viewer ("viewer:<instance id>"). A layout saved before the node graph
gets its pane at the bottom of the main window; one saved with the old main view ("view", which
Viewers replaced) opens without it, as with any pane that is gone.

normalize() makes any saved layout fit the patch: a pane that is gone (a removed Viewer) leaves,
one that is new (an added Viewer, or every pane of a patch from before layouts: default()) joins
the main window, and a window left with no panes closes. apply() makes one change the page asks
for (see OPS) and gives the new layout, or raises LayoutError and changes nothing.
"""
import copy
import math

MAIN = "main"
FIXED = ("clock", "looks", "parameters", "graph")
PANE_NAMES = {"clock": "Master clock", "looks": "Looks", "parameters": "Parameters",
              "graph": "Node graph"}       # what the page calls FIXED's panes
VIEWER_PANE_PREFIX = "viewer:"      # a Viewer's pane: "viewer:<instance id>"
DIRECTIONS = ("row", "column")
SIDES = {"left": ("row", 0), "right": ("row", 1), "top": ("column", 0), "bottom": ("column", 1)}
MIN_SHARE = 0.02                    # a pane keeps at least this share of its split
OPS = ("move", "window", "close_window", "resize", "bounds", "reset")


class LayoutError(ValueError):
    """A layout change that can't apply."""


def panes_for(viewer_ids):
    """The panes a patch with these Viewers has."""
    return list(FIXED) + [VIEWER_PANE_PREFIX + v for v in viewer_ids]


def _pane(p):
    return {"pane": p}


def _split(direction, children, sizes=None):
    return {"split": direction, "children": children,
            "sizes": list(sizes) if sizes else [1 / len(children)] * len(children)}


def default(panes):
    """The layout a patch without one opens with: a row of Viewers beside the clock over the
    Looks, and the node graph beside the parameters at the bottom, all in the main window."""
    viewers = [p for p in panes if p.startswith(VIEWER_PANE_PREFIX)]
    bottom = _split("row", [_pane("graph"), _pane("parameters")], [0.55, 0.45])
    if viewers:
        side = _split("column", [_pane("clock"), _pane("looks")])
        top = _split("row", [_split("row", [_pane(v) for v in viewers]), side], [0.78, 0.22])
        root = _split("column", [top, bottom], [0.45, 0.55])
    else:
        top = _split("row", [_pane("clock"), _pane("looks")], [0.4, 0.6])
        root = _split("column", [top, bottom], [0.3, 0.7])
    return normalize({"windows": [{"id": MAIN, "root": root}]}, panes)


def _clean(node, known, placed):
    """A node with unknown and repeated panes taken out and splits of one child collapsed, or
    None if nothing is left. placed collects the panes kept."""
    if not isinstance(node, dict):
        return None
    if "pane" in node:
        p = node["pane"]
        if not isinstance(p, str) or p not in known or p in placed:
            return None
        placed.add(p)
        return _pane(p)
    children, sizes = node.get("children"), node.get("sizes")
    if not isinstance(children, list):
        return None
    if not (isinstance(sizes, list) and len(sizes) == len(children)
            and all(isinstance(s, (int, float)) and not isinstance(s, bool) and math.isfinite(s) and s > 0
                    for s in sizes)):
        sizes = [1.0] * len(children)
    kept = [(c, s) for c, s in ((_clean(c, known, placed), s) for c, s in zip(children, sizes)) if c is not None]
    if not kept:
        return None
    if len(kept) == 1:
        return kept[0][0]
    direction = node.get("split") if node.get("split") in DIRECTIONS else "row"
    total = sum(s for _, s in kept)
    return _split(direction, [c for c, _ in kept], [s / total for _, s in kept])


def _add(root, node, direction="row"):
    """root with node added at its end (a new child of a split the same way, sharing equally)."""
    if root is None:
        return node
    if root.get("split") == direction:
        n = len(root["children"])
        return _split(direction, root["children"] + [node], [s * n / (n + 1) for s in root["sizes"]] + [1 / (n + 1)])
    return _split(direction, [root, node], [0.5, 0.5])


def _find(node, pane, path=()):
    if node is None:
        return None
    if "pane" in node:
        return path if node["pane"] == pane else None
    for i, child in enumerate(node["children"]):
        found = _find(child, pane, path + (i,))
        if found is not None:
            return found
    return None


def _at(node, path):
    for i in path:
        node = node["children"][i]
    return node


def _join(root, pane):
    """root with a new pane added: a Viewer beside another Viewer if there is one, else at the
    end of the window."""
    viewers = [p for p in _panes(root) if p.startswith(VIEWER_PANE_PREFIX)]
    if pane.startswith(VIEWER_PANE_PREFIX) and viewers:
        path = _find(root, viewers[-1])
        if path and _at(root, path[:-1])["split"] == "row":
            return _replace(root, path[:-1], _add(_at(root, path[:-1]), _pane(pane), "row"))
        return _replace(root, path, _split("row", [_pane(viewers[-1]), _pane(pane)]))
    return _add(root, _pane(pane), "column")


def _replace(root, path, node):
    if not path:
        return node
    out = copy.deepcopy(root)
    parent = _at(out, path[:-1])
    parent["children"][path[-1]] = node
    return out


def _panes(node):
    if node is None:
        return []
    if "pane" in node:
        return [node["pane"]]
    return [p for c in node["children"] for p in _panes(c)]


def _bounds(b):
    if (isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                     and math.isfinite(v) for v in b) and b[2] >= 1 and b[3] >= 1):
        return [int(v) for v in b]
    return None


def normalize(layout, panes):
    """The layout as it fits a patch with these panes (see the module docstring); default() for
    one that isn't a layout."""
    if not isinstance(layout, dict) or not isinstance(layout.get("windows"), list):
        return default(panes)
    known, placed, windows, seen = set(panes), set(), [], set()
    raw = [w for w in layout["windows"] if isinstance(w, dict) and isinstance(w.get("id"), str)]
    raw.sort(key=lambda w: w["id"] != MAIN)              # the main window first, its panes kept first
    for w in raw:
        if w["id"] in seen:
            continue
        seen.add(w["id"])
        out = {"id": w["id"], "root": _clean(w.get("root"), known, placed)}
        b = _bounds(w.get("bounds"))
        if b is not None and w["id"] != MAIN:
            out["bounds"] = b
        windows.append(out)
    if not windows or windows[0]["id"] != MAIN:
        windows.insert(0, {"id": MAIN, "root": None})
    for p in panes:
        if p not in placed:
            windows[0]["root"] = _join(windows[0]["root"], p)
            placed.add(p)
    return {"windows": [w for w in windows if w["id"] == MAIN or w["root"] is not None]}


def windows(layout):
    """{window id: [its panes, in reading order]}."""
    return {w["id"]: _panes(w["root"]) for w in layout["windows"]}


def _window(layout, wid):
    for w in layout["windows"]:
        if w["id"] == wid:
            return w
    return None


def _take(layout, pane):
    """Take a pane out of the layout (its split's other children share its space)."""
    for w in layout["windows"]:
        path = _find(w["root"], pane)
        if path is None:
            continue
        if not path:
            w["root"] = None
            return
        parent = _at(w["root"], path[:-1])
        i = path[-1]
        del parent["children"][i]
        del parent["sizes"][i]
        w["root"] = _clean(w["root"], set(_panes(w["root"])), set())
        return
    raise LayoutError(f"no pane {pane!r}")


def _move(layout, pane, to, side):
    if side not in SIDES and side != "center":
        raise LayoutError(f"a pane goes left, right, top, bottom or center of another, not {side!r}")
    for p in (pane, to):
        if _find_any(layout, p) is None:
            raise LayoutError(f"no pane {p!r}")
    if pane == to:
        return
    if side == "center":                                # the two swap places
        for w in layout["windows"]:
            w["root"] = _swap(w["root"], pane, to)
        return
    _take(layout, pane)
    direction, after = SIDES[side]
    for w in layout["windows"]:
        path = _find(w["root"], to)
        if path is None:
            continue
        if path:
            parent = _at(w["root"], path[:-1])
            if parent["split"] == direction:            # a new child beside it, taking half its share
                i, share = path[-1], parent["sizes"][path[-1]] / 2
                parent["children"].insert(i + after, _pane(pane))
                parent["sizes"][i] = share
                parent["sizes"].insert(i + after, share)
                return
        pair = [_pane(to), _pane(pane)] if after else [_pane(pane), _pane(to)]
        w["root"] = _replace(w["root"], list(path), _split(direction, pair, [0.5, 0.5]))
        return


def _find_any(layout, pane):
    for w in layout["windows"]:
        if _find(w["root"], pane) is not None:
            return w
    return None


def _swap(node, a, b):
    if node is None:
        return None
    if "pane" in node:
        return _pane(b if node["pane"] == a else a if node["pane"] == b else node["pane"])
    return {**node, "children": [_swap(c, a, b) for c in node["children"]]}


def _to_window(layout, pane, wid):
    if _find_any(layout, pane) is None:
        raise LayoutError(f"no pane {pane!r}")
    if wid is None:                                     # a new window
        ids = {w["id"] for w in layout["windows"]}
        wid = next(f"window{n}" for n in range(2, len(ids) + 3) if f"window{n}" not in ids)
        _take(layout, pane)
        layout["windows"].append({"id": wid, "root": _pane(pane)})
        return
    w = _window(layout, wid)
    if w is None:
        raise LayoutError(f"no window {wid!r}")
    if _find(w["root"], pane) is not None:
        return
    _take(layout, pane)
    w["root"] = _add(w["root"], _pane(pane), "row")


def _resize(layout, wid, path, sizes):
    w = _window(layout, wid)
    if w is None:
        raise LayoutError(f"no window {wid!r}")
    node = w["root"]
    try:
        for i in path:
            node = node["children"][int(i)]
    except (TypeError, KeyError, IndexError, ValueError):
        raise LayoutError(f"no split at {path!r} in window {wid!r}") from None
    if node is None or "split" not in node:
        raise LayoutError(f"no split at {path!r} in window {wid!r}")
    if not (isinstance(sizes, list) and len(sizes) == len(node["children"])
            and all(isinstance(s, (int, float)) and not isinstance(s, bool) and math.isfinite(s) and s > 0
                    for s in sizes)):
        raise LayoutError(f"a split of {len(node['children'])} takes that many positive sizes, not {sizes!r}")
    total = sum(sizes)
    shares = [max(s / total, MIN_SHARE) for s in sizes]
    node["sizes"] = [s / sum(shares) for s in shares]


def apply(layout, op, panes):
    """The layout after one change (a dict, "op" one of OPS):
        {"op": "move", "pane", "to", "side"}   put a pane left, right, top or bottom of another
                                               (splitting its space), or "center": they swap
        {"op": "window", "pane", "window"}     move a pane into a window (null: a new one)
        {"op": "close_window", "window"}       its panes go back to the main window (an unknown
                                               one changes nothing: it has closed already)
        {"op": "resize", "window", "path", "sizes"}   a split's shares (path: child indexes from
                                               the window's root to the split)
        {"op": "bounds", "window", "bounds"}   where a window is on screen: [x, y, width, height]
        {"op": "reset"}                        the default layout
    Raises LayoutError for a change that can't apply."""
    if not isinstance(op, dict) or op.get("op") not in OPS:
        raise LayoutError(f"a layout change is one of {', '.join(OPS)}")
    out = copy.deepcopy(normalize(layout, panes))
    kind = op["op"]
    if kind == "move":
        _move(out, op.get("pane"), op.get("to"), op.get("side"))
    elif kind == "window":
        _to_window(out, op.get("pane"), op.get("window"))
    elif kind == "close_window":
        if op.get("window") == MAIN:
            raise LayoutError("the main window's panes stay; closing it quits")
        w = _window(out, op.get("window"))
        if w is not None:
            out["windows"].remove(w)                    # normalize brings its panes home
    elif kind == "resize":
        _resize(out, op.get("window"), op.get("path") or [], op.get("sizes"))
    elif kind == "bounds":
        w = _window(out, op.get("window"))
        b = _bounds(op.get("bounds"))
        if w is None or w["id"] == MAIN or b is None:
            raise LayoutError("bounds are [x, y, width, height] of a window other than the main one")
        w["bounds"] = b
    else:
        return default(panes)
    return normalize(out, panes)


def rename(layout, old, new):
    """The layout with a Viewer's pane following its instance's new id."""
    if not isinstance(layout, dict):
        return layout
    out = copy.deepcopy(layout)
    for w in out.get("windows") or []:
        if isinstance(w, dict) and isinstance(w.get("root"), dict):
            w["root"] = _swap_name(w["root"], VIEWER_PANE_PREFIX + old, VIEWER_PANE_PREFIX + new)
    return out


def _swap_name(node, old, new):
    if "pane" in node:
        return _pane(new) if node["pane"] == old else node
    if isinstance(node.get("children"), list):
        return {**node, "children": [_swap_name(c, old, new) if isinstance(c, dict) else c
                                     for c in node["children"]]}
    return node
