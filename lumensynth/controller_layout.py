"""The Layout document (#688, ADR 0016): the controller layout a patch carries as its
"controller_layout" section, which the web controller will draw and the TouchOSC layout will be
compiled from. docs/controller-layout-document.md is the format; this module is its code:

- `check` says whether a section is a document this app reads, and gives it as it is kept;
  `stored` what a patch saves of it (a generated page as a stub); `of` a patch's own.
- `placed` walks a page's widgets, a group's with it, each with its frame on the canvas.
- `warnings` runs the style rules (docs/touchosc-style.md) on a document: they warn, never refuse.
- `from_tree` reads today's generated layout (touchosc_export's, as touchosc_wire.tree gives it)
  into a document: every page generated, its widgets written out, so a generated page can be
  drawn from the document, and edited from there.

Nothing in the app reads a patch's section yet: the Host keeps it with the patch's other fields
it doesn't read, and both controllers still draw touchosc_export's tree.
"""
import copy
import math
import re

from . import touchosc_export
from . import touchosc_palette
from . import touchosc_wire

FIELD = "controller_layout"             # the patch's field
VERSION = 1
CANVAS = (1024, 768)                    # a standard iPad's landscape screen, in points
GRID = 8                                # the builder's snap
MENUS = ("perform", "inputs", "routing", "setup")       # where the top bar offers a page
GENERATED = "generated"
EDITED = "edited"
CONTAINER = "container"                 # the kind that holds widgets
KINDS = ("fader", "xy", "joystick", "zoom_rocker", "choice", "button", "preset", "crosspoint", "salvo",
         "tab_row", "label", "mark_fader", "mark_xy", "destination_panel", "xy_router", "viewer_tile",
         "thumbnail_button", "group_picker", CONTAINER)
UNTOUCHED = ("label", CONTAINER)            # kinds nothing is played on: they may lie under or over others
BUTTONS = ("button", "preset", "crosspoint", "salvo", "thumbnail_button", "choice", "tab_row", "zoom_rocker",
           "group_picker")              # rule 5's 44 points
ROLES = ("tab", "layer", "master", "slot", "strip", "setup")
INDEXED = ("layer", "slot")             # roles that are a list: which of it, "index"
ADDRESSES = ("address", "x", "y")       # a binding's fields that are OSC addresses
TOUCH = 20                              # rule 5: the least touch target, either way
BUTTON = 44                             # and a button's on Perform and Setup (Apple's 44 pt)


class LayoutDocumentError(ValueError):
    """A "controller_layout" section that isn't a Layout document: the message says why."""


def empty():
    """A document with no page of its own: every page generated."""
    return {"version": VERSION, "canvas": list(CANVAS), "grid": GRID, "pages": [], "unplaced": []}


def of(patch):
    """The patch's Layout document as it holds it (its own, not a copy, unchecked); None when it has none."""
    found = patch.get(FIELD)
    return found if isinstance(found, dict) else None


def editable(doc):
    """Whether this app may change `doc`: not one of a newer version, which it keeps as it found it."""
    return doc.get("version") == VERSION


def _whole(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _text(v):
    return isinstance(v, str) and bool(v)


def _colour(colour, what):
    if isinstance(colour, dict) and "rgb" in colour:
        if not isinstance(colour["rgb"], str) or not touchosc_palette.HEX.fullmatch(colour["rgb"]):
            raise LayoutDocumentError(f"{what}'s colour must be #rrggbb, not {colour['rgb']!r}")
        return
    if not isinstance(colour, dict) or colour.get("role") not in ROLES:
        raise LayoutDocumentError(f"{what}'s colour must have a role, one of {', '.join(ROLES)}, or an rgb")
    if colour["role"] in INDEXED and not (_whole(colour.get("index")) and colour["index"] >= 0):
        raise LayoutDocumentError(f"{what}'s colour, a {colour['role']} role, needs its index (0 the first)")


def _widget(w, where, tabs, seen):
    if not isinstance(w, dict) or not _text(w.get("id")):
        raise LayoutDocumentError(f"{where}: a widget must be an object with an id")
    what = f'{where}, widget "{w["id"]}"'
    if w["id"] in seen:
        raise LayoutDocumentError(f'the Layout document has two widgets "{w["id"]}"')
    seen.add(w["id"])
    if w.get("kind") not in KINDS:
        raise LayoutDocumentError(f'{what}: no widget kind "{w.get("kind")}" (the kinds: {", ".join(KINDS)})')
    frame = w.get("frame")
    if not (isinstance(frame, list) and len(frame) == 4 and all(_number(v) for v in frame) and frame[2] > 0 and frame[3] > 0):
        raise LayoutDocumentError(f"{what}: its frame must be [x, y, width, height], a width and height over 0, not {frame!r}")
    if "colour" in w:
        _colour(w["colour"], what)
    for key in ("bind", "settings"):
        if key in w and not isinstance(w[key], dict):
            raise LayoutDocumentError(f"{what}: its {key} must be an object")
    if "label" in w and not isinstance(w["label"], str):
        raise LayoutDocumentError(f"{what}: its label must be text")
    for key, value in w.get("bind", {}).items():          # each one thing, or one for each of some of the page's tabs
        missing = [t for t in value if t not in tabs] if isinstance(value, dict) else []
        if missing:
            raise LayoutDocumentError(f'{what}: its binding names a tab "{missing[0]}" its page doesn\'t have')
        each = list(value.values()) if isinstance(value, dict) else [value]
        if not all(isinstance(v, str) and v.startswith("/") if key in ADDRESSES else _text(v) or _whole(v) for v in each):
            raise LayoutDocumentError(f"{what}: its binding's {key} must be {'an OSC address' if key in ADDRESSES else 'text or a number'}"
                                      f", or one for each tab, not {value!r}")
    shown = w.get("tabs", [])
    if not isinstance(shown, list) or [t for t in shown if t not in tabs]:
        missing = next((t for t in shown if t not in tabs), shown) if isinstance(shown, list) else shown
        raise LayoutDocumentError(f'{what}: it shows on a tab "{missing}" its page doesn\'t have')
    if (w["kind"] == CONTAINER) != ("widgets" in w):
        raise LayoutDocumentError(f"{what}: a container, and only a container, has widgets")
    if w["kind"] == CONTAINER:
        _widgets(w["widgets"], what, tabs, seen)


def _widgets(widgets, where, tabs, seen):
    if not isinstance(widgets, list):
        raise LayoutDocumentError(f"{where}: its widgets must be a list")
    for w in widgets:
        _widget(w, where, tabs, seen)


def _tabs(page, where):
    tabs = page.get("tabs", [])
    if not isinstance(tabs, list):
        raise LayoutDocumentError(f"{where}: its tabs must be a list")
    ids = []
    for t in tabs:
        if not isinstance(t, dict) or not _text(t.get("id")) or not isinstance(t.get("label"), str):
            raise LayoutDocumentError(f"{where}: a tab must be an object with an id and a label")
        if t["id"] in ids:
            raise LayoutDocumentError(f'{where} has two tabs "{t["id"]}"')
        ids.append(t["id"])
        if "colour" in t:
            _colour(t["colour"], f'{where}, tab "{t["id"]}"')
        if t.get("ownership", GENERATED) not in (GENERATED, EDITED):
            raise LayoutDocumentError(f'{where}, tab "{t["id"]}": its ownership must be {GENERATED} or {EDITED}, not {t["ownership"]!r}')
    return ids


def check(doc):
    """`doc` (a patch's "controller_layout") as this app keeps it: a copy, its canvas and grid the
    iPad's where it gives none. What a later app may have added (a setting, a field) is kept. A
    document of a newer version is given back as it is, unchecked: it is never edited (`editable`)
    and every page is drawn generated. Raises LayoutDocumentError saying what's wrong."""
    if not isinstance(doc, dict):
        raise LayoutDocumentError("a Layout document must be an object")
    version = doc.get("version")
    if not _whole(version) or version < 1:
        raise LayoutDocumentError(f"a Layout document needs its version, a whole number from 1, not {version!r}")
    out = copy.deepcopy(doc)
    if version > VERSION:
        return out
    canvas = out.setdefault("canvas", list(CANVAS))
    if not (isinstance(canvas, list) and len(canvas) == 2 and all(_whole(v) and v > 0 for v in canvas)):
        raise LayoutDocumentError(f"the Layout document's canvas must be [width, height] in whole points, not {canvas!r}")
    if not (_whole(out.setdefault("grid", GRID)) and out["grid"] > 0):
        raise LayoutDocumentError(f"the Layout document's grid must be a whole number over 0, not {out['grid']!r}")
    if not isinstance(out.get("pages"), list):
        raise LayoutDocumentError("the Layout document's pages must be a list")
    ids, widgets = [], set()
    for p in out["pages"]:
        if not isinstance(p, dict) or not _text(p.get("id")) or not isinstance(p.get("title"), str):
            raise LayoutDocumentError("a Layout document's page must be an object with an id and a title")
        where = f'the Layout document\'s page "{p["id"]}"'
        if p["id"] in ids:
            raise LayoutDocumentError(f'the Layout document has two pages "{p["id"]}"')
        ids.append(p["id"])
        if p.get("menu") not in MENUS:
            raise LayoutDocumentError(f"{where}: its menu must be one of {', '.join(MENUS)}, not {p.get('menu')!r}")
        if p.get("ownership") not in (GENERATED, EDITED):
            raise LayoutDocumentError(f"{where}: its ownership must be {GENERATED} or {EDITED}, not {p.get('ownership')!r}")
        if "colour" in p:
            _colour(p["colour"], where)
        if "source" in p and not _text(p["source"]):
            raise LayoutDocumentError(f"{where}: its source must be text")
        _widgets(p.get("widgets", []), where, _tabs(p, where), widgets)
    if sum(p["menu"] == "perform" for p in out["pages"]) > 1:
        raise LayoutDocumentError("a Layout document has one Perform page: the top bar's Perform item shows it")
    unplaced = out.setdefault("unplaced", [])
    if not isinstance(unplaced, list) or not all(isinstance(u, dict) and isinstance(u.get("address"), str)
                                                 and u["address"].startswith("/") for u in unplaced):
        raise LayoutDocumentError("the Layout document's unplaced tray must be a list of {address, page}")
    return out


def stored(doc):
    """`doc` as a patch saves it: what is generated left out, to be made again from the patch
    (`drawn`). A page generated all through is a stub (its id, title, menu, colour and source); an
    edited one is whole; one with tabs of both keeps its tabs and its edited tabs' widgets."""
    out = copy.deepcopy(doc)
    if editable(out):
        out["pages"] = [_stored(p) for p in out["pages"]]
    return out


def _stored(page):
    own = _owned(page).values()
    if EDITED not in own:
        return {k: v for k, v in page.items() if k not in ("widgets", "tabs")}
    return page if GENERATED not in own else {**page, "widgets": _part(page, EDITED)}


def placed(page):
    """Each widget of `page`, a container's after it, in drawing order: (widget, its frame on the canvas)."""
    def walk(widgets, ox, oy):
        for w in widgets:
            x, y, width, height = w["frame"]
            yield w, [x + ox, y + oy, width, height]
            if w["kind"] == CONTAINER:
                yield from walk(w["widgets"], x + ox, y + oy)
    yield from walk(page.get("widgets", []), 0, 0)


# --- the style rules, as warnings (docs/touchosc-style.md)

def _shown(page):
    """{widget id: the page's tabs it shows on} (a container's widgets on its tabs at most); every
    widget on the one "tab" None of a page without tabs."""
    every = [t["id"] for t in page.get("tabs", [])] or [None]
    out = {}

    def walk(widgets, within):
        for w in widgets:
            on = [t for t in within if t in w["tabs"]] if w.get("tabs") else list(within)
            for value in w.get("bind", {}).values():            # an address for some tabs: shown on those
                if isinstance(value, dict):
                    on = [t for t in on if t in value]
            out[w["id"]] = on
            if w["kind"] == CONTAINER:
                walk(w["widgets"], on)
    walk(page.get("widgets", []), every)
    return out


# --- Generated or edited (docs/controller-layout-document.md "Generated or edited"): a page's own
# widgets (what shows on every tab; all of a page without tabs) and each tab's apart, so an edit
# on one tab leaves the rest to the generator (the maintainer, 2026-12-22).

def ownership(page, tab=None):
    """GENERATED or EDITED: what `page` shows on every tab (all of a page without tabs), or with
    `tab` what that tab alone shows. A tab that doesn't say is as its page."""
    return _owned(page)[tab]


def _owned(page):
    """{None: the page's own ownership, tab id: that tab's}."""
    return {None: page["ownership"], **{t["id"]: t.get("ownership", page["ownership"]) for t in page.get("tabs", [])}}


def _own(page, owned):
    """Write `owned` (as _owned gives it) on `page`: a tab says only where it differs from its page."""
    page["ownership"] = owned[None]
    for t in page.get("tabs", []):
        t.pop("ownership", None)
        if owned[t["id"]] != owned[None]:
            t["ownership"] = owned[t["id"]]


def scopes(page):
    """{widget id: what it belongs to}: [None], the page itself, for one that shows on every tab
    (any, on a page without tabs), else the ids of the tabs it shows on. An edit to a widget is an
    edit to those (`mark_edited`)."""
    every = [t["id"] for t in page.get("tabs", [])]
    return {wid: [None] if on in (every, [None]) else on for wid, on in _shown(page).items()}


def _on(w, tabs):
    """Widget `w` as it shows on `tabs` alone (a container's widgets with it), or None when it
    shows on none of them. A copy where it changes."""
    w = dict(w)
    if "tabs" in w:
        w["tabs"] = [t for t in w["tabs"] if t in tabs]
        if not w["tabs"]:
            return None
    for key, value in w.get("bind", {}).items():
        if isinstance(value, dict):
            value = {t: a for t, a in value.items() if t in tabs}
            if not value:
                return None
            w["bind"] = {**w["bind"], key: value}
    if w["kind"] == CONTAINER:
        w["widgets"] = [c for c in (_on(c, tabs) for c in w["widgets"]) if c is not None]
    return w


def _part(page, wanted):
    """The widgets of `page` that belong to what is `wanted` (GENERATED or EDITED) of it: one whose
    tabs are some of each, as it shows on the wanted ones (_on)."""
    owned, where = _owned(page), scopes(page)
    out = []
    for w in page.get("widgets", []):
        on = where[w["id"]]
        keep = [s for s in on if owned[s] == wanted]
        if keep:
            out.append(w if keep == on else _on(w, keep))
    return out


def _joined(made, kept):
    """The generator's widgets `made`, then the edited ones `kept`: one of `made` whose id a kept
    one has (a widget an edited tab shared with a generated one) gives it up, taking "~" after it."""
    taken = {w["id"] for w, _ in placed({"widgets": kept})}
    made = copy.deepcopy(made)
    for w, _ in placed({"widgets": made}):
        while w["id"] in taken:
            w["id"] += "~"
        taken.add(w["id"])
    return made + kept


def mark_edited(page, which):
    """Make `which` of `page` edited, in place: None for what it shows on every tab, a tab's id
    for what that tab shows. `scopes(page)[widget id]` for an edit to that widget, which is one to
    every tab that shows it; [a tab's id] to edit that tab alone. A widget an edited tab shares
    with a generated one becomes two: the edited tab's keeps the id, the generator's is the rest."""
    owned = _owned(page)
    missing = [s for s in which if s not in owned]
    if missing:
        raise LayoutDocumentError(f'page "{page["id"]}" has no tab "{missing[0]}"')
    _own(page, {s: EDITED if s in which else was for s, was in owned.items()})
    if GENERATED in _owned(page).values():
        page["widgets"] = _joined(_part(page, GENERATED), _part(page, EDITED))


def _drawn(page, made):
    """`page` as stored, with what is generated of it drawn from `made`, the generator's page of
    its source now. An edited tab and its widgets are kept; a generated tab is the generator's (so
    its label and colour follow the patch), gone when the generator has none, and a tab the
    generator has added comes after them. The stub's title, menu and colour are kept."""
    owned = _owned(page)
    kept = {k: page[k] for k in ("id", "title", "menu", "colour", "ownership") if k in page}
    if EDITED not in owned.values():
        return {**made, **kept}
    if GENERATED not in owned.values():
        return page
    new = {t["id"]: t for t in made.get("tabs", [])}
    tabs = [t if owned[t["id"]] == EDITED else dict(new[t["id"]]) for t in page.get("tabs", [])
            if owned[t["id"]] == EDITED or t["id"] in new]
    tabs += [dict(t) for t in made.get("tabs", []) if t["id"] not in owned]
    owned = {None: owned[None], **{t["id"]: owned.get(t["id"], GENERATED) for t in tabs}}
    out = {**made, **kept, "tabs": tabs}
    _own(out, owned)
    theirs = {**made, "ownership": owned[None],                 # the generator's page, owned as this one is
              "tabs": [{**t, "ownership": owned[t["id"]]} for t in made.get("tabs", [])]}
    out["widgets"] = _joined(_part(theirs, GENERATED), _part(page, EDITED))
    if not tabs:
        del out["tabs"]
    return out


def drawn(doc, fresh):
    """`doc` as a patch stored it (`stored`), drawn in full: every generated page and tab from
    `fresh`, the document the generator makes of the patch now, every edited one as it is. Pages
    stay in `doc`'s order, a generated page of a source the generator no longer makes is left out,
    and one it makes that `doc` hasn't comes last. A newer version's is drawn all generated."""
    fresh = copy.deepcopy(fresh)
    if not editable(doc):
        return fresh
    out = copy.deepcopy(doc)
    made = {p["source"]: p for p in fresh["pages"] if "source" in p}
    pages = []
    for p in out["pages"]:
        theirs = made.pop(p.get("source"), None)
        if theirs is not None:
            pages.append(_drawn(p, theirs))
        elif "source" not in p or EDITED in _owned(p).values():
            pages.append(p)
    out["pages"] = pages + list(made.values())
    return out


def regenerated(doc, fresh, page_id, tab=None):
    """`doc` with page `page_id`, or its tab `tab` alone, back to generated and drawn from `fresh`
    (`drawn`). What was edited there is thrown away, never merged with what the generator makes
    (the maintainer, 2026-12-22: an overwrite; a merge may come later). Raises
    LayoutDocumentError for a page the user made (no "source") or a tab the page hasn't."""
    out = stored(doc)
    page = next((p for p in out["pages"] if p["id"] == page_id), None)
    if page is None or "source" not in page:
        raise LayoutDocumentError(f'page "{page_id}" is one the user made: nothing generates it')
    owned = _owned(page)
    if tab is not None and tab not in owned:
        raise LayoutDocumentError(f'page "{page_id}" has no tab "{tab}"')
    _own(page, {s: GENERATED if tab in (None, s) else was for s, was in owned.items()})
    out["pages"] = [_stored(p) for p in out["pages"]]
    return drawn(out, fresh)


def _count(v):
    """How many steps a setting says: a list's, or a whole number; 0 for anything else."""
    return len(v) if isinstance(v, list) else v if _whole(v) and v > 0 else 0


def _steps(w, page):
    """(columns, lines) of a widget that is a row or grid of steps; (1, 1) of any other."""
    settings = w.get("settings", {})
    if w["kind"] == "tab_row":
        count = _count(settings.get("tabs")) or len(page.get("tabs", [])) or 1
        return (1, count) if settings.get("orientation") == "vertical" else (count, 1)
    if w["kind"] == "choice":
        count = _count(settings.get("choices")) or _count(settings.get("steps")) or 1
        columns = min(_count(settings.get("columns")) or count, count)
        return columns, math.ceil(count / columns)
    return 1, 1


def _off_colour(colour, page, on):
    """Whether `colour` is none of the tabs' it shows on (`on`), nor the page's: an rgb, or another tab's."""
    if "rgb" in colour:
        return True
    own = [t.get("colour") for t in page["tabs"] if t["id"] in on] + [page.get("colour")]
    return colour["role"] in INDEXED and colour not in own


def _stands(w, frame):
    """Where a played widget stands, `frame` its frame on the canvas: {None: there}; one that
    follows a Matrix's routing (its settings' "inputs"), {input: where while that input is routed}."""
    settings = w.get("settings", {})
    if not isinstance(settings.get("inputs"), list):
        return {None: frame}
    moves = settings.get("moves") if isinstance(settings.get("moves"), dict) else {}
    dx, dy = frame[0] - w["frame"][0], frame[1] - w["frame"][1]
    out = {}
    for n in settings["inputs"]:
        to = moves.get(str(n))
        moved = isinstance(to, list) and len(to) == 4 and all(_number(v) for v in to)
        out[str(n)] = [to[0] + dx, to[1] + dy, to[2], to[3]] if moved else frame
    return out


def _meet(a, b):
    """Whether two played widgets (their _stands) ever overlap: for an input both show for, when both follow the routing."""
    pairs = [(a[n], b[n]) for n in a if n in b] if None not in a and None not in b else [(f, g) for f in a.values() for g in b.values()]
    return any(not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay) for (ax, ay, aw, ah), (bx, by, bw, bh) in pairs)


def warnings(doc):
    """What the style rules (docs/touchosc-style.md) find in `doc` (check's), for the builder to
    show: [{"rule": its number, "page": id, "widgets": [ids], "text": the warning}], in page and
    drawing order. Rule 4: widgets that are played overlapping on a tab they share (and, of those
    that follow a Matrix's routing, for an input they share), a frame leaving the canvas. Rule 5: a touch target under 20 points either way, and under 44 a button's or a
    row's step on a Perform or Setup page (a Preview row aside). Rule 2: on a page with tabs, a
    widget in a colour that is none of its tabs'. A newer version's document: none."""
    if not editable(doc):
        return []
    out = []
    width, height = doc["canvas"]
    for page in doc["pages"]:
        def warn(rule, ids, text, page=page):
            out.append({"rule": rule, "page": page["id"], "widgets": ids, "text": text})
        shown, stands, played = _shown(page), {}, []
        for w, frame in placed(page):
            stands[w["id"]] = _stands(w, frame)
            _, _, fw, fh = frame
            if any(x < 0 or y < 0 or x + sw > width or y + sh > height for x, y, sw, sh in [frame, *stands[w["id"]].values()]):
                warn(4, [w["id"]], f'"{w["id"]}" leaves the {width} x {height} canvas')
            if page.get("tabs") and "colour" in w and _off_colour(w["colour"], page, shown[w["id"]]):
                warn(2, [w["id"]], f'"{w["id"]}" is in a colour that is none of its page\'s tabs\'')
            if w["kind"] in UNTOUCHED:
                continue
            played.append(w)
            columns, lines = _steps(w, page)
            least = BUTTON if (page["menu"] in ("perform", "setup") and w["kind"] in BUTTONS
                               and not w.get("settings", {}).get("preview")) else TOUCH
            if fw / columns < least or fh / lines < least:
                warn(5, [w["id"]], f'"{w["id"]}" is a touch target under {least} points '
                                   f"({fw / columns:g} x {fh / lines:g})")
        told = set()
        for tab in [t["id"] for t in page.get("tabs", [])] or [None]:
            on = [w for w in played if tab in shown[w["id"]]]
            for i, a in enumerate(on):
                for b in on[i + 1:]:
                    if (a["id"], b["id"]) not in told and _meet(stands[a["id"]], stands[b["id"]]):
                        told.add((a["id"], b["id"]))
                        warn(4, [a["id"], b["id"]], f'"{a["id"]}" and "{b["id"]}" overlap')
    return out


# --- today's generated layout, read into a document

_TYPES = {v: k for k, v in touchosc_wire.TYPES.items()}     # a tree node's type, by its number
def _words(n):
    return (_prop(n, "tag") or "").split()


_NORM = "/norm"                         # a fader's normalised address: the parameter's, with this after it
_STRIP = "strip"


def _prop(n, key, default=None):
    return next((v for _, k, v in n[2] if k == key), default)


def _name(n):
    return _prop(n, "name", "")


def _frame(n, ox=0, oy=0):
    x, y, w, h = (int(v) if float(v).is_integer() else float(v) for v in _prop(n, "frame"))
    return [x + ox, y + oy, w, h]


def _label_text(n):
    return next((v[3] for v in n[3] if v[0] == "text"), "")


def _messages(n):
    """A node's OSC messages: (address, whether it sends, whether it sends on a press alone)."""
    return [("".join(p[2] for p in m[7]), m[1], any(condition == 1 for _, condition in m[6])) for m in n[4][1]]


def _param(address):
    return address[:-len(_NORM)] if address.endswith(_NORM) else address


def _union(frames):
    x, y = min(f[0] for f in frames), min(f[1] for f in frames)
    return [x, y, max(f[0] + f[2] for f in frames) - x, max(f[1] + f[3] for f in frames) - y]


def _inside(inner, outer):
    return (outer[0] <= inner[0] and outer[1] <= inner[1] and inner[0] + inner[2] <= outer[0] + outer[2]
            and inner[1] + inner[3] <= outer[1] + outer[3])


def _same(a, b):
    """Whether two colours (r, g, b) are one: within a step of 255, as a tag's "rrggbb" rounds them."""
    return a is not None and b is not None and all(abs(x - y) <= 1.5 / 255 for x, y in zip(a[:3], b[:3]))


def _role(colour, palette, order, hint=None):
    """The palette role `colour` (r, g, b) is, looked for in `order`; an rgb where it is none's."""
    for entry in order:
        if entry in touchosc_palette.LISTS:
            found = [i for i, c in enumerate(palette[entry]) if _same(c, colour)]
            if found:
                index = hint % len(palette[entry]) if hint is not None and hint % len(palette[entry]) in found else found[0]
                return {"role": entry[:-1], "index": index}
        elif _same(palette[entry], colour):
            return {"role": entry}
    return {"rgb": touchosc_palette.to_hex(colour)}


def _steps_of(radio):
    """A tab row's steps from its tag ("tabs page:t:n:rrggbb ..."): [(page, target from 0, targets, colour)]."""
    words = [w.split(":") for w in _words(radio)[1:]]
    return [(w[0], int(w[1]) - 1, int(w[2]), touchosc_palette.from_hex(w[3])) for w in words]


class _Reader:
    """One page group of the generated tree, read into widgets."""

    def __init__(self, palette, order, page_id, tabs, page_colour, nodes=None):
        self.palette, self.order = palette, order
        self.page_id, self.tabs, self.page_colour = page_id, tabs, page_colour
        self.ids = set()
        self.nodes = nodes                          # {widget id: what it was read from} (keep), or None

    def id_for(self, kind, key):
        base = f"{self.page_id}/{kind}/{key}"
        out, n = base, 1
        while out in self.ids:
            n += 1
            out = f"{base}#{n}"
        self.ids.add(out)
        return out

    def per_tab(self, addresses, tabs):
        """A binding's value for `addresses`, one per target ("-" or None: none there)."""
        addresses = [None if a in (None, "-") else _param(a) for a in addresses]
        if len(tabs) <= 1 or len(addresses) == 1:
            return addresses[0]
        return {t: a for t, a in zip(tabs, addresses) if a is not None}

    def colour(self, n, tabbed):
        colour = tuple(float(v) for v in _prop(n, "color")[:3])
        if tabbed and _same(colour, self.page_colour):
            return {"role": "tab"}
        return _role(colour, self.palette, self.order)

    def targets(self, n, tabs):
        """A control's addresses for each of `tabs`: [[the first value's, one per tab], [the second's]]."""
        script, words = _prop(n, "script") or "", _words(n)
        sends = [a for a, send, _ in _messages(n) if send]
        if touchosc_export.TARGET_SCRIPT not in script:
            return [[a] for a in sends[:2]]
        named = {w.split("=", 1)[0]: w.split("=", 1)[1].split("|") for w in words[1:] if "=" in w and not w.startswith("reset:")}
        if named:
            return [named[k] for k in ("x", "y") if k in named]
        # a Take: a message for every tab, one without it repeating another's; its mask says which have it
        return [[a if c == "1" else None for c, a in zip(words[0], sends)]]

    def control(self, n, frame, tabs, decor):
        """The widget a control node is, or None for one this reader leaves out."""
        e, type_ = touchosc_export, _TYPES[n[1]]
        script, tag = _prop(n, "script") or "", (_prop(n, "tag") or "")
        words = tag.split()
        w = {"kind": None, "frame": frame, "colour": self.colour(n, len(tabs) > 1)}
        settings = {}
        named = next((d for d in decor if _name(d) in (_name(n) + "_label", _name(n) + "_name")), None)
        follows = named is not None and any(not send for _, send, _ in _messages(named))
        text = "" if named is None or follows else _label_text(named)      # a name that follows feedback: the renderer's
        if type_ == "RADIO" and e.TAB_SCRIPT in script:
            w.update(kind="tab_row", settings={"tabs": list(self.tabs)})
            w.pop("colour")
            key = "tabs"
        elif type_ == "RADIO" or (words[:1] == ["off"] and e.OFF_SCRIPT in script):
            kind, addresses = words[0], words[1].split("|")
            w["bind"] = {"address": self.per_tab(addresses, tabs)}
            key = next(_param(a) for a in addresses if a != "-")
            if kind == "off":                       # a choice's Off as its module's Bypass (rule 9)
                w["kind"], settings = "button", {"role": "bypass", "off": True}
            else:
                w["kind"] = "choice"
                choices = words[3:] if kind == "inputs" else words[2:]
                settings = {"labels": "names" if kind == "grid" else kind, "choices": choices}
                if kind == "inputs":
                    settings = {"labels": kind, "steps": int(_prop(n, "steps"))}
                if kind == "grid":
                    settings["columns"] = len(choices)
                if _name(n).endswith("_preview"):
                    settings["preview"] = True
        elif type_ in ("FADER", "XY"):
            values = self.targets(n, tabs)
            stick = next((x[len("joystick:"):].split("|") for x in words if x.startswith("joystick:")), None)
            if stick:                               # a joystick plays its axes' speeds, each in its mode (rate or position)
                axes = [[None] * 4 if block == "-" else block.split(",") for block in stick]
                values = [[a[0] for a in axes], [a[1] for a in axes]]
                settings = {"modes": {"x": self.per_tab([a[2] for a in axes], tabs), "y": self.per_tab([a[3] for a in axes], tabs)}}
            key = next(_param(a) for a in values[0] if a not in (None, "-"))
            if type_ == "XY":
                w["kind"] = "joystick" if e.JOYSTICK_SCRIPT in script else "xy"
                w["bind"] = {"x": self.per_tab(values[0], tabs), "y": self.per_tab(values[1], tabs)}
            else:
                w["kind"], w["bind"] = "fader", {"address": self.per_tab(values[0], tabs)}
                if frame[2] > frame[3]:
                    settings["orientation"] = "horizontal"
                if e.SPRING_SCRIPT in script:
                    settings["spring"] = True
            if e.DOUBLE_TAP_SCRIPT in script:
                settings["double_tap"] = "reset"
        elif type_ == "BUTTON" and e.SALVO_SCRIPT in script:
            load, _, hold = words[:3]
            name = tag.split("\n", 1)[1] if "\n" in tag else text
            what = "filter_set" if "/filterset/" in load else "salvo"      # a Filter set's button is a Salvo's (#640)
            w.update(kind="salvo", settings={"matrix": load.split("/")[2], what: name})
            if float(hold) > 0:                     # a Safe Salvo: held, in the renderer's red
                w["settings"]["hold"] = float(hold)
                w.pop("colour")
            key = f"{load.split('/')[2]}/{name}"
        elif type_ == "BUTTON" and script == e.CROSSPOINT_SCRIPT:
            address, number = words[:2]             # its hold, a Feedback crosspoint's, comes from the Matrix
            w.update(kind="crosspoint", settings={"matrix": address.split("/")[2], "output": address.rsplit("/", 1)[1],
                                                  "input": int(number)})
            key = f"{address.removeprefix('/lumensynth/')}/{number}"
        elif type_ == "BUTTON":
            values = self.targets(n, tabs)
            if not values:
                return None
            key = next(_param(a) for a in values[0] if a not in (None, "-"))
            w["kind"], w["bind"] = "button", {"address": self.per_tab(values[0], tabs)}
            settings["mode"] = "momentary" if any(press for _, send, press in _messages(n) if send) else "toggle"
            if e.BYPASS_SCRIPT in script:
                settings["role"] = "bypass"
            if e.ARMED_SCRIPT in script:
                settings["armed"] = True
            readout = [a for d in decor if _TYPES[d[1]] == "LABEL" for a, send, _ in _messages(d)
                       if not send and not a.endswith("/label")]
            if readout:
                settings["readout"] = readout[0]
        else:
            return None
        if text and w["kind"] not in ("choice", "tab_row") and text != "Bypass":
            w["label"] = text
        if settings:
            w["settings"] = {**settings, **w.get("settings", {})}
        return self.made(w, key.removeprefix("/lumensynth/"), tabs)

    def keep(self, w, home, origin, nodes):
        """Remember what widget `w` was read from: (the group its nodes are children of, that
        group's corner on the canvas, the nodes, the control first)."""
        if self.nodes is not None:
            self.nodes[w["id"]] = (home, origin, nodes)
        return w

    def made(self, w, key, tabs):
        """Widget `w` with its id, its fields in the format's order, on `tabs` where those aren't all the page's."""
        if len(tabs) != len(self.tabs):
            w["tabs"] = list(tabs)
        w["id"] = self.id_for(w["kind"], key)
        return {k: w[k] for k in ("id", "kind", "frame", "bind", "label", "colour", "settings", "tabs", "widgets") if k in w}

    def label(self, n, frame, tabs):
        text = _label_text(n)
        w = {"kind": "label", "frame": frame, "settings": {"text": text, "size": int(_prop(n, "textSize", 14))}}
        follows = [a for a, send, _ in _messages(n) if not send]
        if follows:
            w["settings"]["follow"] = self.per_tab(follows, tabs) if len(follows) == len(tabs) else follows[0]
        return self.made(w, (follows[0].removeprefix("/lumensynth/") if follows else text) or _name(n), tabs)

    def routed(self, n, ox, oy):
        """The widget of a Nest page's control, which plays whatever its tab's Matrix output routes:
        a place of the grid or the Re-entries' row (a crosspoint), or one of the routed input's
        Performance marks (a fader, an XY pad), camera presets or auto buttons. Those show for the
        inputs that have them ("inputs"), and stand where that input's own faders leave room ("moves")."""
        e = touchosc_export
        script, lines = _prop(n, "script") or "", (_prop(n, "tag") or "").split("\n")
        w = {"frame": _frame(n, ox, oy), "colour": {"role": "tab"}}
        if script.startswith(e.NEST_BUTTON_SCRIPT):
            where = lines[0].split()[4]             # "<grid place>:<the row's inputs>" or "row:<input>"
            place = {"input": int(where[4:])} if where.startswith("row:") else {"place": int(where.split(":")[0])}
            w.update(kind="crosspoint", settings={"matrix": "{matrix}", "output": "{output}", **place})
            return self.made(w, "".join(f"{k}{v}" for k, v in place.items()), self.tabs)
        last = lines[-1].split()
        number = int(re.search(r"(\d+)$", _name(n)).group(1)) if re.search(r"(\d+)$", _name(n)) else 0
        if e.PRESET_SCRIPT in script:
            kind, key, settings = "preset", last[1], {"slot": int(last[1]), "store_on_hold": True}
        elif e.AUTO_SCRIPT in script:
            kind, key, settings = "button", f"auto/{last[1]}", {"role": "auto", "param": last[1], "labels": last[2:4]}
        else:
            kind = "mark_fader" if _TYPES[n[1]] == "FADER" else "mark_xy"
            key, settings = str(number), {"mark": number}
            if e.DOUBLE_TAP_SCRIPT in script:
                settings["double_tap"] = "reset"
        settings["inputs"] = [int(line.split("=")[0]) for line in lines[1:] if line.split("=")[0].isdigit()]
        at = {}
        for line in lines:
            if line.startswith("at "):
                x, y, width, height = (int(v) for v in line.split("=")[1].split())
                at[int(line[3:].split("=")[0])] = [x + ox, y + oy, width, height]
        if at:                                      # its frame: where it stands for the first input that has it
            w["frame"] = at[min(at)]
            moves = {str(i): f for i, f in sorted(at.items()) if f != w["frame"]}
            if moves:
                settings["moves"] = moves
        w.update(kind=kind, bind={"matrix": "{matrix}", "output": "{output}"}, settings=settings)
        return self.made(w, key, self.tabs)

    def read(self, group, origin, tabs, home=None):
        """The widgets of page `group` (its frame's corner at `origin` on the canvas) for `tabs`.
        `home`: the node its children are really children of, where `group` is a part of one."""
        e = touchosc_export
        ox, oy = origin[0] + _frame(group)[0], origin[1] + _frame(group)[1]
        nodes, home, at = group[5], home or group, (ox, oy)
        script_of = {id(n): _prop(n, "script") or "" for n in nodes}
        nest = (e.NEST_BUTTON_SCRIPT, e.NEST_FADER_SCRIPT, e.PRESET_SCRIPT, e.AUTO_SCRIPT)
        played = [n for n in nodes if _TYPES[n[1]] in ("FADER", "XY", "RADIO", "BUTTON")]
        lines = {}                                  # a grid's lines after its first: one choice
        for n in played:
            base, _, line = _name(n).rpartition("_line")
            if _TYPES[n[1]] == "RADIO" and line.isdigit() and any(_name(m) == base for m in played):
                lines.setdefault(base, []).append(n)
        merged = {id(n) for more in lines.values() for n in more}
        names = sorted((_name(n) for n in played), key=len, reverse=True)

        def owner(n):                               # the control a label, ring or box is drawn with
            return next((c for c in names if _name(n).startswith(c + "_")), None)

        out, cards, taken = [], [], {id(n) for n in played}
        decor = {}
        for n in nodes:
            if _TYPES[n[1]] == "GROUP" and e.XY_PANEL_SCRIPT in script_of[id(n)]:
                # a Router page's XY router panel: its destinations' group, then this one, their sources'
                matrix, destinations = _words(n)[:2]
                parts = [n] + [m for m in nodes if _name(m) == destinations]
                taken |= {id(m) for m in parts}
                sources = [m for m in n[5] if (_prop(m, "script") or "") == e.XY_SOURCE_SCRIPT]
                outputs = _words(sources[0])[0].split("|") if sources else []
                w = {"kind": "xy_router", "frame": _union([_frame(m, ox, oy) for m in parts]), "bind": {"matrix": matrix},
                     "colour": self.colour(sources[0], len(tabs) > 1) if sources else {"role": "tab"},
                     "settings": {"outputs": [a.rsplit("/", 1)[1] for a in outputs], "inputs": len(sources)}}
                out.append(self.keep(self.made(w, matrix, tabs), home, at, parts))
            elif "_card" in _name(n):
                if _name(n).endswith("_card"):
                    cards.append(n)
            elif id(n) not in taken and owner(n) and not _name(n).endswith("_group"):
                decor.setdefault(owner(n), []).append(n)
        taken |= {id(d) for ds in decor.values() for d in ds}
        for n in played:
            if id(n) in merged:
                continue
            if any(s in script_of[id(n)] for s in nest):
                out.append(self.keep(self.routed(n, ox, oy), home, at, [n] + decor.get(_name(n), [])))
                continue
            frame = _frame(n, ox, oy)
            if _name(n) in lines:
                frame = _union([frame] + [_frame(m, ox, oy) for m in lines[_name(n)]])
            w = self.control(n, frame, tabs, decor.get(_name(n), []))
            if w is not None:
                more = lines.get(_name(n), [])
                if more:
                    w["settings"]["choices"] += [c for m in more for c in _words(m)[2:]]
                out.append(self.keep(w, home, at, [n, *more, *(d for m in [n, *more] for d in decor.get(_name(m), []))]))
        for n in nodes:                             # the labels that stand alone: a heading, a module's name
            if _TYPES[n[1]] == "LABEL" and id(n) not in taken and "_card" not in _name(n) and _label_text(n).strip():
                out.append(self.keep(self.label(n, _frame(n, ox, oy), tabs), home, at, [n]))
        for card in cards:                          # rule 2's card: a container holding what stands on it
            frame = _frame(card, ox, oy)
            inner = [w for w in out if _inside(w["frame"], frame)]
            if not inner:
                continue
            out = [w for w in out if not _inside(w["frame"], frame)]
            for w in inner:
                w["frame"] = [w["frame"][0] - frame[0], w["frame"][1] - frame[1], *w["frame"][2:]]
                w.pop("tabs", None)                 # its card's
            instance = _name(card).removesuffix("_card").removesuffix("_bypass")
            instance = instance.split("_", 1)[1] if instance.startswith("page") and "_" in instance else instance
            g = self.made({"kind": CONTAINER, "frame": frame, "colour": self.colour(card, len(tabs) > 1),
                           "settings": {"card": True}, "widgets": inner}, instance, tabs)
            out.append(self.keep(g, home, at, [card] + [m for m in nodes if m is not card and _name(m).startswith(_name(card))]))
        return out


def from_tree(root, palette=None, nodes=None):
    """The Layout document of a generated layout: `root`, touchosc_wire.tree of the XML
    touchosc_export.xml_for_patch made (with `palette`, as it was given). Every page is generated
    and has its widgets and tabs written out (`stored` leaves stubs): Perform, one page with a tab
    for each of its tab row's; the Nest page, one page with a tab for each output, each place of
    its grid, each Re-entry and each mark a widget of its own that plays what its tab's output
    routes; each Router page and each of Setup's pages. A module's card is a container holding its
    controls; a control on a page several tabs share binds an address for each.
    What only TouchOSC needs (scripts, tags, rings, hatches) is the renderers' and isn't read.
    `nodes`, a dict, is filled with what each widget was read from, {widget id: (the group its
    nodes are children of, that group's corner on the canvas, [its nodes, the control first])},
    for layout_tree.arrange to move them by."""
    palette = {**touchosc_palette.PALETTE, **{k: v for k, v in (palette or {}).items() if v}, _STRIP: touchosc_export.STRIP_COLOUR}
    perform_order = (_STRIP, "master", "layers", "setup", "slots")
    other_order = ("setup", "slots", "layers", "master", _STRIP)
    kids = {_name(n): n for n in root[5]}
    master = _steps_of(kids["master"])
    tiles = {}                                      # the bar's tiles: {where it goes: (menu, colour, text)}
    for line in (_prop(kids["bar"], "tag") or "").split("\n"):
        go, menu, colour, text = line.split(" ", 3)
        tiles[go] = (menu, touchosc_palette.from_hex(colour), text)
    doc = empty()

    def first_instance(group, target=0):
        blocks = (_prop(group, "tag") or "").split("|")
        return (blocks[min(target, len(blocks) - 1)].split() or [""])[0]

    # Perform: its pages under one tab row, and the strip under them
    perform = kids["perform"]
    subpages = {_name(n): n for n in perform[5] if _TYPES[n[1]] == "GROUP"}
    row = next((n for n in perform[5] if _TYPES[n[1]] == "RADIO" and touchosc_export.TAB_SCRIPT in (_prop(n, "script") or "")), None)
    steps = _steps_of(row) if row is not None else []
    texts = {_name(n): _label_text(n) for n in perform[5] if _TYPES[n[1]] == "LABEL"}
    tabs = []
    for k, (p, t, _, c) in enumerate(steps):        # named by the first instance it plays, a second page of it "+"
        tab = first_instance(subpages[p], t) or f"{p}.{t + 1}"
        while any(other["id"] == tab for other in tabs):
            tab += "+"
        tabs.append({"id": tab, "label": texts.get(f"{_name(row)}_{k + 1}", ""), "colour": _role(c, palette, ("master", "layers"), k)})
    go = next(g for g, (menu, _, _) in tiles.items() if menu == "perform")
    page = {"id": "perform", "title": tiles[go][2], "menu": "perform", "colour": _role(tiles[go][1], palette, perform_order),
            "ownership": GENERATED, "source": "perform", "tabs": tabs, "widgets": []}
    ids = [t["id"] for t in tabs]
    reader = _Reader(palette, perform_order, "perform", ids, None, nodes)
    for name, group in subpages.items():
        own = [(ids[k], c) for k, (p, _, _, c) in enumerate(steps) if p == name]
        reader.page_colour = own[0][1] if own else None
        page["widgets"] += reader.read(group, (0, 0), [t for t, _ in own])
    strip = [perform[0], perform[1], perform[2], perform[3], perform[4],
             [n for n in perform[5] if _TYPES[n[1]] != "GROUP" and not (row is not None and _name(n).startswith(_name(row) + "_"))]]
    reader.page_colour = None
    page["widgets"] += reader.read(strip, (0, 0), ids, home=perform)
    if nodes is not None and row is not None:       # the tab row's texts: its own, left out of the strip above
        own = next(ns for _, _, ns in nodes.values() if ns[0] is row)
        own.extend(n for n in perform[5] if _name(n).startswith(_name(row) + "_"))
    if not tabs:
        del page["tabs"]
    doc["pages"].append(page)

    def add(group, origin, menu, title, colour, source, targets):
        """A page of its own: `targets` [(tab text, colour)] when several tabs share it."""
        instance = first_instance(group)
        nest = any((_prop(n, "script") or "").startswith(touchosc_export.NEST_BUTTON_SCRIPT) for n in group[5])
        source = f"{'nest' if nest else source}:{instance or title.lower()}"
        page = {"id": source, "title": "Nest" if nest else title, "menu": menu,
                "colour": _role(colour, palette, other_order), "ownership": GENERATED, "source": source}
        while any(p["id"] == page["id"] for p in doc["pages"]):     # a second page of one module's (its controls over two)
            page["id"] += "+"
        tab_ids = []
        if len(targets) > 1 or nest:                # a Nest page's widgets play its tab's output, had it one tab
            button = next((n for n in group[5] if (_prop(n, "script") or "").startswith(touchosc_export.NEST_BUTTON_SCRIPT)), None)
            outputs = _words(button)[0].split("|") if button is not None else []
            page["tabs"] = []
            for t, (text, c) in enumerate(targets):
                tab = {"id": outputs[t].rsplit("/", 1)[1] if t < len(outputs) else str(t + 1), "label": text,
                       "colour": _role(c, palette, other_order, t)}
                if t < len(outputs):
                    tab.update(matrix=outputs[t].split("/")[2], output=outputs[t].rsplit("/", 1)[1])
                page["tabs"].append(tab)
            tab_ids = [t["id"] for t in page["tabs"]]
        page["widgets"] = _Reader(palette, other_order, page["id"], tab_ids, colour, nodes).read(group, origin, tab_ids)
        doc["pages"].append(page)

    # Inputs ▾ and Routing ▾: the master row's pages but Perform and Setup, a page once for all its tabs
    seen = []
    for k, (name, _, count, colour) in enumerate(master):
        if name in ("perform", "setup") or name in seen or str(k) not in tiles:
            continue
        seen.append(name)
        targets = [(tiles[str(j)][2], c) for j, (p, _, _, c) in enumerate(master) if p == name and str(j) in tiles]
        add(kids[name], (0, 0), tiles[str(k)][0], tiles[str(k)][2], colour, "routing", targets)
    # Setup ▾: each of Setup's pages
    setup = kids.get("setup")
    if setup is not None:
        groups = {_name(n): n for n in setup[5] if _TYPES[n[1]] == "GROUP"}
        row = next(n for n in setup[5] if _TYPES[n[1]] == "RADIO")
        for j, (name, _, _, colour) in enumerate(_steps_of(row)):
            tile = next((v for go, v in tiles.items() if go.endswith(f":{_name(row)}:{j}")), None)
            if tile is not None and name in groups:
                add(groups[name], _frame(setup)[:2], "setup", tile[2], colour, "setup", [])
    return doc
