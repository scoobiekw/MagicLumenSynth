"""The pane layout (#76): the page's panes tiled with shared gutters, in the host's window and in
other windows (for other screens), saved in the patch as "layout".

    {"windows": [{"id": "main", "root": node},
                 {"id": "window2", "root": node, "bounds": [x, y, width, height]}],
     "hidden": [{"pane", "window", "near"?, "side"?, "tab"?, "bounds"?}, ...]}     (none hidden: absent)
    node: {"pane": "<pane id>"}
          {"tabs": ["<pane id>", ...], "active": "<pane id>"}     a tab group showing one of them
          {"split": "row" | "column", "children": [node, ...], "sizes": [fraction, ...]}

A row lays its children out left to right, a column top to bottom; sizes are their shares (they
add up to 1), so dragging the gutter between two children moves share from one to the other.
"main" is the host's own window; the others are windows the page opened, with where they were on
screen (bounds, in screen pixels) when there is one. The panes are the master clock ("clock"),
the Group library ("groups", MagicLumenSynth#244), the instances' parameters ("parameters"), the
node graph ("graph", #77:
node_graph.py), DMX in's settings and monitor ("dmx", #121: a layout without it gains it hidden,
for the Window menu to show), audio in's settings and meters ("audio", MagicLumenSynth#123: the
same), the Shader manager ("shaders", MagicLumenSynth#472: shader_manager.py; the same, shown beside
the node graph by File > Shader manager…), the OSC monitor ("monitor", MagicLumenSynth#145: the
latest OSC messages and mapped MIDI and controller controls, messages.ControlMonitor; the same,
shown below the node graph by View > OSC monitor), Now playing ("now_playing", MagicLumenSynth#905:
the running Media and their time remaining, now_playing.py; the same, shown below the parameters by
View > Now playing), the cue list ("cues", cues.py; the same, by View > Cues), the Outputs window ("mapping", #66: only in a patch with a Viewport Out; it joins beside
the parameters, both kept at least their minimum width (MIN_WIDTH, at the window's WINDOW_WIDTH) by
taking room from the rest of their row, or as their tab with no room there: MagicLumenSynth#409), the Matrix router's grid ("matrix": only in a patch with a Matrix; it joins below
the parameters, and follows the selected Matrix as Outputs follows the selected Viewport Out),
the Perform view ("perform", MagicLumenSynth#403: perform.py; only once a parameter is picked for
it, joining left of the parameters) and one per Viewer ("viewer:<instance id>"). A layout saved before the node graph
gets its pane at the bottom of the main window; one saved with the old main view ("view", which
Viewers replaced) opens without it, as with any pane that is gone. The Looks pane ("looks") is
retired into the Group library's (MagicLumenSynth#246): a layout or a change naming it means
"groups" (RETIRED), so saved layouts and bundled patches open with the Group library there. So is
the Canvas view ("canvas"), into the Outputs window that shows what it did (MagicLumenSynth#974):
a layout with either has the one window in its place, and one with both where Outputs was, unless
only the Canvas view was shown.

A tab group has two panes or more (one left is a plain pane). A hidden pane is in no window: its
record says where it was (its window and where that was on screen, the pane it was beside and on
which side, a pane of its tab group) so showing it puts it back, or in the main window if that
place has gone. Hiding a pane window hides its panes and closes it; showing one reopens it.
Neither needs a new patch format: a layout without them is one with nothing tabbed or hidden.

normalize() makes any saved layout fit the patch: a pane that is gone (a removed Viewer) leaves,
one that is new (an added Viewer, or every pane of a patch from before layouts: default()) joins
the main window, and a window left with no panes closes. apply() makes one change the page asks
for (see OPS) and gives the new layout, or raises LayoutError and changes nothing.
"""
import copy
import math

MAIN = "main"
FIXED = ("clock", "groups", "parameters", "graph", "dmx", "audio", "shaders", "monitor", "now_playing", "cues")
OPTIONAL = ("mapping", "matrix", "perform")     # panes only some patches have (the Outputs window, the Matrix grid,
                                                # the Perform view once a parameter is picked for it, MagicLumenSynth#403)
PANE_NAMES = {"clock": "Master clock", "parameters": "Parameters",
              "graph": "Node graph", "dmx": "DMX", "audio": "Audio", "groups": "Group library",
              "mapping": "Outputs", "matrix": "Matrix", "perform": "Perform",
              "shaders": "Shader manager", "monitor": "OSC monitor", "now_playing": "Now playing", "cues": "Cues"}     # what the page calls FIXED's and OPTIONAL's panes
STARTS_HIDDEN = {"dmx": ("clock", "bottom"), "audio": ("clock", "bottom"), "shaders": ("graph", "right"),
                 "monitor": ("graph", "bottom"), "now_playing": ("parameters", "bottom"), "cues": ("parameters", "bottom")}    # a layout gains these hidden, shown beside
RETIRED = {"looks": "groups", "canvas": "mapping"}      # a pane id that is gone: {old: the pane that took its place}
JOINS_BESIDE = {"mapping": ("parameters", "right"), "matrix": ("parameters", "bottom"), "perform": ("parameters", "left")}     # a layout gains these beside that pane, where it shows
VIEWER_PANE_PREFIX = "viewer:"      # a Viewer's pane: "viewer:<instance id>"
DIRECTIONS = ("row", "column")
SIDES = {"left": ("row", 0), "right": ("row", 1), "top": ("column", 0), "bottom": ("column", 1)}
MIN_SHARE = 0.02                    # a pane keeps at least this share of its split
WINDOW_WIDTH = 1400                 # the main window's width as it opens (window.py), in pixels: what a pane
                                    # joining beside another is fitted to (MagicLumenSynth#409)
MIN_WIDTH = {"parameters": 300, "mapping": 320}     # a pane narrower than this (pixels) is too narrow to use
DEFAULT_MIN_WIDTH = 160                             # ... for one not named there
OPS = ("move", "tab", "untab", "activate", "hide", "show", "hide_window", "show_window", "window", "dock",
       "close_window", "resize", "bounds", "reset")


class LayoutError(ValueError):
    """A layout change that can't apply."""


def panes_for(viewer_ids, mapping=False, matrix=False, perform=False):
    """The panes a patch with these Viewers has (and the Outputs window, for one with a Viewport Out;
    the Matrix grid, for one with a Matrix; the Perform view, for one with parameters picked for it)."""
    return (list(FIXED) + (["mapping"] if mapping else []) + (["matrix"] if matrix else [])
            + (["perform"] if perform else [])
            + [VIEWER_PANE_PREFIX + v for v in viewer_ids])


def _pane(p):
    return {"pane": p}


def _tabs(panes, active=None):
    """A tab group of these panes showing `active` (the first if it isn't one of them); one pane
    is a plain pane, none is None."""
    if not panes:
        return None
    if len(panes) == 1:
        return _pane(panes[0])
    return {"tabs": list(panes), "active": active if active in panes else panes[0]}


def _split(direction, children, sizes=None):
    return {"split": direction, "children": children,
            "sizes": list(sizes) if sizes else [1 / len(children)] * len(children)}


def default(panes):
    """The layout a patch opens with when it has none, the starter rig's (rig.py) and what Reset
    layout gives (MagicLumenSynth#409): a row of Viewers along the top, and below them the node
    graph beside the parameters, with the clock over the Group library at the right, all in the
    main window."""
    viewers = [p for p in panes if p.startswith(VIEWER_PANE_PREFIX)]
    bottom = _split("row", [_split("row", [_pane("graph"), _pane("parameters")], [0.55, 0.45]),
                            _split("column", [_pane("clock"), _pane("groups")], [0.4, 0.6])], [0.8, 0.2])
    root = _split("column", [_split("row", [_pane(v) for v in viewers]), bottom], [0.4, 0.6]) if viewers else bottom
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
    if "tabs" in node:
        tabs = node["tabs"] if isinstance(node["tabs"], list) else []
        kept = [p for p in tabs if isinstance(p, str) and p in known and p not in placed]
        placed.update(kept)
        return _tabs(list(dict.fromkeys(kept)), node.get("active"))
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
    if "pane" in node or "tabs" in node:
        return path if pane in _panes(node) else None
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
        return _replace(root, path, _split("row", [copy.deepcopy(_at(root, path)), _pane(pane)]))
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
    if "tabs" in node:
        return list(node["tabs"])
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
    for old, new in RETIRED.items():
        layout = _retire(layout, old, new)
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
    hidden = []
    for h in layout.get("hidden") if isinstance(layout.get("hidden"), list) else []:
        h = _hidden(h, known, placed)
        if h is not None:
            placed.add(h["pane"])
            hidden.append(h)
    for p in panes:
        if p not in placed and p in STARTS_HIDDEN:     # a layout without it: shown from Window
            near, side = STARTS_HIDDEN[p]
            hidden.append({"pane": p, "window": MAIN, "near": near, "side": side})
            placed.add(p)
        elif p not in placed and p in JOINS_BESIDE and _find_any({"windows": windows}, JOINS_BESIDE[p][0]):
            _join_beside({"windows": windows}, p, *JOINS_BESIDE[p])
            placed.add(p)
        elif p not in placed:
            windows[0]["root"] = _join(windows[0]["root"], p)
            placed.add(p)
    out = {"windows": [w for w in windows if w["id"] == MAIN or w["root"] is not None]}
    if hidden:
        out["hidden"] = hidden
    return out


def _hidden(h, known, placed):
    """A hidden pane's record as it fits the patch, or None (a pane that is gone, or shown)."""
    if not isinstance(h, dict) or h.get("pane") not in known or h["pane"] in placed:
        return None
    out = {"pane": h["pane"], "window": h["window"] if isinstance(h.get("window"), str) else MAIN}
    if isinstance(h.get("near"), str) and h.get("side") in SIDES:
        out.update(near=h["near"], side=h["side"])
    if isinstance(h.get("tab"), str):
        out["tab"] = h["tab"]
    b = _bounds(h.get("bounds"))
    if b is not None and out["window"] != MAIN:
        out["bounds"] = b
    return out


def hidden(layout):
    """The hidden panes, in the order they were hidden."""
    return [h["pane"] for h in layout.get("hidden", [])]


def hidden_windows(layout):
    """Pane windows that closed with their panes hidden (showing one of them reopens it)."""
    open_ = {w["id"] for w in layout["windows"]}
    return list(dict.fromkeys(h["window"] for h in layout.get("hidden", []) if h["window"] not in open_))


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
        leaf = _at(w["root"], path)
        if "tabs" in leaf:                              # out of its group: the next tab shows
            i = leaf["tabs"].index(pane)
            rest = leaf["tabs"][:i] + leaf["tabs"][i + 1:]
            active = leaf["active"] if leaf["active"] != pane else rest[min(i, len(rest) - 1)]
            w["root"] = _replace(w["root"], list(path), _tabs(rest, active))
            return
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
    _beside(layout, pane, to, side)


def _beside(layout, pane, to, side):
    """Put a pane (in no window now) left, right, top or bottom of another (or of its tab group)."""
    _node_beside(layout, _pane(pane), to, side)


def _node_beside(layout, node, to, side):
    direction, after = SIDES[side]
    for w in layout["windows"]:
        path = _find(w["root"], to)
        if path is None:
            continue
        if path:
            parent = _at(w["root"], path[:-1])
            if parent["split"] == direction:            # a new child beside it, taking half its share
                i, share = path[-1], parent["sizes"][path[-1]] / 2
                parent["children"].insert(i + after, node)
                parent["sizes"][i] = share
                parent["sizes"].insert(i + after, share)
                return
        there = copy.deepcopy(_at(w["root"], path))
        pair = [there, node] if after else [node, there]
        w["root"] = _replace(w["root"], list(path), _split(direction, pair, [0.5, 0.5]))
        return


def min_width(pane):
    """The narrowest a pane is usable at, in pixels."""
    return MIN_WIDTH.get(pane, DEFAULT_MIN_WIDTH)


def widths(node, width):
    """{pane: its width in pixels} for a window's root `width` pixels wide (gutters not counted):
    a row shares its width among its children, a column gives each all of it."""
    if node is None:
        return {}
    if "pane" in node or "tabs" in node:
        return {p: width for p in _panes(node)}
    out = {}
    for child, share in zip(node["children"], node["sizes"]):
        out.update(widths(child, width * share if node["split"] == "row" else width))
    return out


def _width_at(root, path, width):
    """The width in pixels of the node at path, root being `width` wide."""
    node = root
    for i in path:
        if node["split"] == "row":
            width *= node["sizes"][i]
        node = node["children"][i]
    return width


def _spare(node, width):
    """How much narrower than `width` a node can get, all its panes shrinking with it, before
    one of them is narrower than its minimum."""
    found = widths(node, width)
    return max(0.0, width * (1 - max(min_width(p) / w if w > 0 else math.inf for p, w in found.items())))


def _join_beside(layout, pane, to, side):
    """A pane joining the layout beside another (JOINS_BESIDE, or shown again beside it). Left or
    right of it, the two share its space, but each keeps at least its minimum width (min_width):
    the room comes from the other children of the nearest row it is in, as far as their panes
    keep theirs (MagicLumenSynth#409); with no such room it joins the other's tab group instead,
    showing it. Above or below it, they share its space (_beside)."""
    direction, after = SIDES[side]
    if direction != "row":
        _beside(layout, pane, to, side)
        return
    w = _find_any(layout, to)
    path = list(_find(w["root"], to))
    width = w["bounds"][2] if "bounds" in w else WINDOW_WIDTH
    node = _at(w["root"], path)
    here = _width_at(w["root"], path, width)
    rows = [n for n in range(len(path)) if _at(w["root"], path[:n])["split"] == "row"]
    if rows:                                                 # the nearest row it is in, and its branch of it
        r = rows[-1]
        row = _at(w["root"], path[:r])
        row_width = _width_at(w["root"], path[:r], width)
        was = [row_width * share for share in row["sizes"]]  # between that row and it, columns only: the
        branch = path[r]                                     # branch is as wide as it
        spare = [0.0 if k == branch else _spare(c, wk) for k, (c, wk) in enumerate(zip(row["children"], was))]
    short = max(0.0, min_width(pane) + max(min_width(p) for p in _panes(node)) - here)
    short = 0.0 if short < 1e-6 else short                  # not a rounding error's worth
    if short > (sum(spare) if rows else 0.0):
        _join_tabs(layout, pane, to)
        return
    room = here + short
    new = room / 2 if room / 2 >= max(min_width(pane), *(min_width(p) for p in _panes(node))) else min_width(pane)
    pair = [room - new, new] if after else [new, room - new]
    if rows:
        sizes = [wk - (short * sk / sum(spare) if short else 0.0) for wk, sk in zip(was, spare)]
        sizes[branch] += short
        row["sizes"] = [x / sum(sizes) for x in sizes]
    if rows and r == len(path) - 1:                          # it is a child of that row: a new child beside it
        i = path[-1]
        row["children"].insert(i + after, _pane(pane))
        sizes = [x * row_width for x in row["sizes"]]
        sizes[i:i + 1] = pair
        row["sizes"] = [x / sum(sizes) for x in sizes]
        return
    children = [copy.deepcopy(node), _pane(pane)] if after else [_pane(pane), copy.deepcopy(node)]
    w["root"] = _replace(w["root"], path, _split("row", children, [x / room for x in pair]))


def _tab(layout, pane, to):
    """Put a pane into another's tab group (making one if it has none), showing it."""
    for p in (pane, to):
        if _find_any(layout, p) is None:
            raise LayoutError(f"no pane {p!r}")
    if pane == to:
        return
    _take(layout, pane)
    _join_tabs(layout, pane, to)


def _join_tabs(layout, pane, to):
    """Put a pane (in no window now) into another's tab group, showing it."""
    w = _find_any(layout, to)
    path = list(_find(w["root"], to))
    leaf = _at(w["root"], path)
    w["root"] = _replace(w["root"], path, _tabs(_panes(leaf) + [pane], pane))


def _untab(layout, pane):
    """A pane out of its tab group, to the right of it."""
    w = _find_any(layout, pane)
    if w is None:
        raise LayoutError(f"no pane {pane!r}")
    leaf = _at(w["root"], _find(w["root"], pane))
    if "tabs" not in leaf:
        return
    other = next(p for p in leaf["tabs"] if p != pane)
    _take(layout, pane)
    _beside(layout, pane, other, "right")


def _activate(layout, pane):
    w = _find_any(layout, pane)
    if w is None:
        raise LayoutError(f"no pane {pane!r} shown")
    path = _find(w["root"], pane)
    leaf = _at(w["root"], path)
    if "tabs" in leaf:
        leaf["active"] = pane


def _hide(layout, pane):
    """Take a pane out of the layout, remembering where it was: its window (and where that was
    on screen), its tab group, the pane beside it."""
    w = _find_any(layout, pane)
    if w is None:
        if pane in hidden(layout):
            return
        raise LayoutError(f"no pane {pane!r}")
    path = _find(w["root"], pane)
    leaf = _at(w["root"], path)
    rec = {"pane": pane, "window": w["id"]}
    if "bounds" in w:
        rec["bounds"] = list(w["bounds"])
    if path:
        parent, i = _at(w["root"], path[:-1]), path[-1]
        if i > 0:
            rec.update(near=_panes(parent["children"][i - 1])[-1], side="right" if parent["split"] == "row" else "bottom")
        else:
            rec.update(near=_panes(parent["children"][1])[0], side="left" if parent["split"] == "row" else "top")
    if "tabs" in leaf:
        rec["tab"] = next(p for p in ([leaf["active"]] + leaf["tabs"]) if p != pane)
    _take(layout, pane)
    layout.setdefault("hidden", []).append(rec)


def _show(layout, pane):
    """A hidden pane back where it was: in its tab group, beside the pane it was beside, in its
    window (reopened where it was, if it closed with it), or else the main window. One shown
    already comes to the front of its tab group (File > Shader manager…, MagicLumenSynth#472)."""
    rec = next((h for h in layout.get("hidden", []) if h["pane"] == pane), None)
    if rec is None:
        if _find_any(layout, pane) is not None:
            _activate(layout, pane)
            return
        raise LayoutError(f"no pane {pane!r}")
    layout["hidden"].remove(rec)
    w = _window(layout, rec["window"])
    if rec.get("tab") and _find_any(layout, rec["tab"]) is not None:
        _join_tabs(layout, pane, rec["tab"])
    elif rec.get("near") and w is not None and _find(w["root"], rec["near"]) is not None:
        _join_beside(layout, pane, rec["near"], rec["side"])
    elif w is not None:
        w["root"] = _add(w["root"], _pane(pane), "row")
    elif rec["window"] != MAIN:
        layout["windows"].append({"id": rec["window"], "root": _pane(pane),
                                  **({"bounds": rec["bounds"]} if "bounds" in rec else {})})
    else:
        main = _window(layout, MAIN)
        main["root"] = _join(main["root"], pane)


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
    if "tabs" in node:
        def other(p):
            return b if p == a else a if p == b else p
        return _tabs([other(p) for p in node["tabs"]], other(node["active"]))
    return {**node, "children": [_swap(c, a, b) for c in node["children"]]}


def _to_window(layout, pane, wid, bounds=None):
    if _find_any(layout, pane) is None:
        raise LayoutError(f"no pane {pane!r}")
    if wid is None:                                     # a new window
        ids = {w["id"] for w in layout["windows"]}
        ids |= {h["window"] for h in layout.get("hidden", [])}      # a hidden window's comes back
        wid = next(f"window{n}" for n in range(2, len(ids) + 3) if f"window{n}" not in ids)
        made = {"id": wid, "root": _pane(pane)}
        if bounds is not None:
            made["bounds"] = _bounds(bounds)
            if made["bounds"] is None:
                raise LayoutError("a new window's bounds are [x, y, width, height]")
        _take(layout, pane)
        layout["windows"].append(made)
        return
    w = _window(layout, wid)
    if w is None:
        raise LayoutError(f"no window {wid!r}")
    if _find(w["root"], pane) is not None:
        return
    _take(layout, pane)
    w["root"] = _add(w["root"], _pane(pane), "row")


def _dock(layout, wid, to, side):
    """A pane window's panes, as they are arranged in it, beside a pane in another window, or in
    that pane's tab group (side "center"); to None: into the main window, which has none."""
    w = _window(layout, wid)
    if w is None or wid == MAIN:
        raise LayoutError(f"no pane window {wid!r}")
    if side not in SIDES and side != "center":
        raise LayoutError(f"a window docks left, right, top, bottom or center of a pane, not {side!r}")
    home = _window(layout, MAIN) if to is None else _find_any(layout, to)
    if home is None or home is w or (to is None and home["root"] is not None):
        raise LayoutError(f"a window docks beside a pane in another window, not {to!r}")
    layout["windows"].remove(w)
    if to is None:
        home["root"] = w["root"]
    elif side == "center":
        path = list(_find(home["root"], to))
        panes = _panes(w["root"])
        home["root"] = _replace(home["root"], path, _tabs(_panes(_at(home["root"], path)) + panes,
                                                          w["root"].get("active", panes[0])))
    else:
        _node_beside(layout, w["root"], to, side)
    _rehome(layout, wid, home["id"])


def _rehome(layout, wid, home):
    """A window is gone: its hidden panes come back in another."""
    for h in layout.get("hidden", []):
        if h["window"] == wid:
            h["window"] = home
            h.pop("bounds", None)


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
        {"op": "tab", "pane", "to"}            put a pane in another's tab group (one is made),
                                               showing it
        {"op": "untab", "pane"}                a pane out of its tab group, to its right
        {"op": "activate", "pane"}             the tab its group shows
        {"op": "hide", "pane"} / {"op": "show", "pane"}    hide a pane / show it where it was (one
                                               shown: to the front of its tab group)
        {"op": "hide_window", "window"} / {"op": "show_window", "window"}   a pane window's panes
        {"op": "window", "pane", "window", "bounds"?}   move a pane into a window (null: a new
                                               one, where "bounds" says when it is given)
        {"op": "dock", "window", "to", "side"} a pane window's panes, as arranged, left, right, top or
                                               bottom of a pane in another window, or in its tab
                                               group ("center"); "to" null: the main window, empty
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
    op = {k: RETIRED.get(v, v) if k in ("pane", "to") and isinstance(v, str) else v for k, v in op.items()}
    kind = op["op"]
    if kind == "move":
        _move(out, op.get("pane"), op.get("to"), op.get("side"))
    elif kind == "tab":
        _tab(out, op.get("pane"), op.get("to"))
    elif kind == "untab":
        _untab(out, op.get("pane"))
    elif kind == "activate":
        _activate(out, op.get("pane"))
    elif kind == "hide":
        _hide(out, op.get("pane"))
    elif kind == "show":
        _show(out, op.get("pane"))
    elif kind == "hide_window":
        w = _window(out, op.get("window"))
        if w is None or w["id"] == MAIN:
            raise LayoutError("a pane window hides (the main window stays)")
        for p in reversed(_panes(w["root"])):          # the last first, so each comes back beside the one before
            _hide(out, p)
    elif kind == "show_window":
        wid = op.get("window")
        recs = [h["pane"] for h in out.get("hidden", []) if h["window"] == wid]
        if not recs:
            raise LayoutError(f"no hidden window {wid!r}")
        for p in reversed(recs):
            _show(out, p)
    elif kind == "window":
        _to_window(out, op.get("pane"), op.get("window"), op.get("bounds"))
    elif kind == "close_window":
        if op.get("window") == MAIN:
            raise LayoutError("the main window's panes stay; closing it quits")
        w = _window(out, op.get("window"))
        if w is not None:
            out["windows"].remove(w)                    # normalize brings its panes home
        _rehome(out, op.get("window"), MAIN)            # and its hidden ones come back there
    elif kind == "dock":
        _dock(out, op.get("window"), op.get("to"), op.get("side"))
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
    return _rename_pane(layout, VIEWER_PANE_PREFIX + old, VIEWER_PANE_PREFIX + new)


def _retire(layout, old, new):
    """The layout (a copy) with pane `old`, which is gone, as `new`. With both in it, `new` is where it
    was itself, showing if either tab of one group did, unless only `old` was in a window."""
    out = copy.deepcopy(layout)
    shown = [p for w in out["windows"] if isinstance(w, dict) for p in _named(w.get("root"))]
    away = [h for h in out["hidden"] if isinstance(h, dict)] if isinstance(out.get("hidden"), list) else []
    gone = new if old in shown and new not in shown else old        # whose place isn't the one kept, with both there
    for w in out["windows"]:
        if isinstance(w, dict) and new in shown:
            w["root"] = _drop_name(w.get("root"), old, new)
    if new in shown or any(h.get("pane") == new for h in away):
        out["hidden"] = [h for h in away if h.get("pane") != gone]
    return _rename_pane(out, old, new)


def _named(node):
    """The panes a saved node names, whatever else is wrong with it."""
    if not isinstance(node, dict):
        return []
    if "pane" in node:
        return [node["pane"]]
    if isinstance(node.get("tabs"), list):
        return list(node["tabs"])
    return [p for c in node.get("children") or [] for p in _named(c)] if isinstance(node.get("children"), list) else []


def _drop_name(node, old, new):
    """The saved node with `old` a pane _clean() drops, for `new` to stay where it is."""
    if not isinstance(node, dict):
        return node
    if isinstance(node.get("tabs"), list):
        left = [p for p in node["tabs"] if p != old]
        return {**node, "tabs": left, "active": new if node.get("active") == old and new in left else node.get("active")}
    if isinstance(node.get("children"), list):
        return {**node, "children": [_drop_name(c, old, new) for c in node["children"]]}
    return _pane(None) if node.get("pane") == old else node


def _rename_pane(layout, old, new):
    """The layout (a copy) with pane `old` called `new`, in its windows and hidden records."""
    out = copy.deepcopy(layout)
    for w in out.get("windows") if isinstance(out.get("windows"), list) else []:
        if isinstance(w, dict) and isinstance(w.get("root"), dict):
            w["root"] = _swap_name(w["root"], old, new)
    for h in out.get("hidden") if isinstance(out.get("hidden"), list) else []:
        if isinstance(h, dict):
            h.update({k: new for k in ("pane", "near", "tab") if h.get(k) == old})
    return out


def _swap_name(node, old, new):
    if "pane" in node:
        return _pane(new) if node["pane"] == old else node
    if isinstance(node.get("tabs"), list):
        return {**node, "tabs": [new if p == old else p for p in node["tabs"]],
                "active": new if node.get("active") == old else node.get("active")}
    if isinstance(node.get("children"), list):
        return {**node, "children": [_swap_name(c, old, new) if isinstance(c, dict) else c
                                     for c in node["children"]]}
    return node
