"""The Layout document (#688, ADR 0016): the controller layout a patch carries as its
"controller_layout" section, which the web controller will draw and the TouchOSC layout will be
compiled from. docs/controller-layout-document.md is the format; this module is its code:

- `check` says whether a section is a document this app reads, and gives it as it is kept;
  `stored` what a patch saves of it (a generated page as a stub); `of` a patch's own.
- `placed` walks a page's widgets, a group's with it, each with its frame on the canvas.
- `warnings` runs the style rules (docs/touchosc-style.md) on a document, and rule 7's node
  budget on the count of the layout compiled from it: they warn, never refuse.
- `ownership`, `scopes`, `mark_edited`, `split`, `drawn` and `regenerated` keep what is generated and what
  is edited apart, each tab on its own.
- `apply` is its live edit (edits.py): the section set whole, a step of the patch's undo history.

Only the format is here, so the Host's edits can use it: reading today's generated layout into a
document, and arranging the layout both controllers are served by one, are layout_tree.py's; the
builder that edits it is layout_builder.py's.
"""
import copy
import math

from . import touchosc_palette

FIELD = "controller_layout"             # the patch's field
VERSION = 1
CANVAS = (1024, 768)                    # a standard iPad's landscape screen, in points
GRID = 8                                # the builder's snap
MENUS = ("perform", "inputs", "routing", "setup")       # where the top bar offers a page
GENERATED = "generated"
EDITED = "edited"
SET = "set"                             # a page's: which of CHROME the user gave a page of the generator's; the rest follow the patch
CHROME = ("title", "menu", "colour")    # what the top bar shows a page by
ORDERED = "ordered"                     # a document's: the user put its pages in order; else they are in the generator's, the user's own last
HIDDEN = "hidden"                       # a page's: true, neither controller shows it; all it holds is kept (#846)
BLANK = "blank"                         # a document's: true, a page the generator makes later is hidden too (Start from blank)
COPY_OF = "copy_of"                     # a page the user made as a copy: the source of the generator's page it was
OWN = "own:"                            # how the id of a page the user made starts: own:<number>
WITHOUT = "without"                     # an edited tab's: the ids of its page's own widgets it doesn't show, having its own or none (`split`)
CONTAINER = "container"                 # the kind that holds widgets
KINDS = ("fader", "wheel", "xy", "joystick", "zoom_rocker", "choice", "button", "preset", "crosspoint", "salvo",
         "tab_row", "label", "mark_fader", "mark_xy", "destination_panel", "xy_router", "viewer_tile",
         "thumbnail_button", "group_picker", "colour_pad", "text", "popout", CONTAINER)
FLOATS = ("fader", "wheel", "zoom_rocker")      # the kinds that play one float: a control of one may become another (the builder's swap)
MADE = {"fader": {"double_tap": "reset"}, "wheel": {"double_tap": "reset", "sensitivity": 0.5},
        "zoom_rocker": {"step": 0.05, "repeat": 0.1}, "colour_pad": {"picker": True, "popout": True}}   # each one's settings, as it is made
GRID_GAP = 2                            # between the lines of a choice drawn as a grid
UNTOUCHED = ("label", "text", CONTAINER)            # kinds nothing is played on: they may lie under or over others
BUTTONS = ("button", "preset", "crosspoint", "salvo", "thumbnail_button", "choice", "tab_row", "zoom_rocker",
           "group_picker", "popout")    # rule 5's 44 points
ROLES = ("tab", "layer", "master", "slot", "strip", "setup")
INDEXED = ("layer", "slot")             # roles that are a list: which of it, "index"
ADDRESSES = ("address", "x", "y")       # a binding's fields that are OSC addresses
OP = "controller_layout"                # the live edit (edits.py) that sets a patch's section whole
OPS = (OP,)
TOUCH = 20                              # rule 5: the least touch target, either way
BUTTON = 44                             # and a button's on Perform and Setup (Apple's 44 pt)
CARD_GAP = 8                            # rule 2: the least room between two module cards
NODE_BUDGET = 2500                      # rule 7: the most nodes of a compiled layout, as measured on the maintainer's iPad


class LayoutDocumentError(ValueError):
    """A "controller_layout" section that isn't a Layout document: the message says why."""


def empty():
    """A document with no page of its own: every page generated."""
    return {"version": VERSION, "canvas": list(CANVAS), "grid": GRID, "pages": [], "unplaced": []}


def of(patch):
    """The patch's Layout document as it holds it (its own, not a copy, unchecked); None when it has none."""
    found = patch.get(FIELD)
    return found if isinstance(found, dict) else None


def apply(patch, edit):
    """Apply the Layout document's edit to `patch` (edits.apply's own dict): {"op":
    "controller_layout", "section": the section as a patch stores it (`stored`), or None for none}.
    The section is set whole: the builder (layout_builder.py) makes it. Raises LayoutDocumentError
    (a ValueError) for one this app can't read."""
    section = edit.get("section")
    if section is None:
        patch.pop(FIELD, None)
    else:
        patch[FIELD] = stored(check(section))


def label(edits):
    """What a batch of edits did, for Edit > Undo, when it edited the Layout document; else None."""
    return "Edit controller layout" if any(e.get("op") == OP for e in edits) else None


def edited(section):
    """Whether `section` (a patch's Layout document, unchecked, or None) has anything edited."""
    pages = section.get("pages") if isinstance(section, dict) else None
    return isinstance(pages, list) and any(
        isinstance(p, dict) and (p.get("ownership") == EDITED or any(
            isinstance(t, dict) and t.get("ownership") == EDITED for t in p.get("tabs") or [])) for p in pages)


def changes(section):
    """Whether `section` (as `edited`'s) has anything to draw otherwise than the generator does:
    something edited, a page's title, menu, colour or place in the top bar, or a page hidden."""
    return edited(section) or isinstance(section, dict) and (bool(section.get(ORDERED)) or bool(section.get(BLANK)) or any(
        isinstance(p, dict) and (bool(p.get(SET)) or bool(p.get(HIDDEN))) for p in section.get("pages") or []))


def shown(doc):
    """The pages of `doc` (drawn) that the controllers show: those not hidden."""
    return [p for p in doc["pages"] if not p.get(HIDDEN)]


def original(page):
    """The source of the generator's page that `page` is, or is a copy of; None for one that is neither."""
    return page.get("source") or page.get(COPY_OF)


def editable(doc):
    """Whether this app may change `doc`: not one of a newer version, which it keeps as it found it."""
    return doc.get("version") == VERSION


def _whole(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _text(v):
    return isinstance(v, str) and bool(v)


def check_colour(colour, what):
    """Raises LayoutDocumentError unless `colour` is a palette role or an rgb; `what` has it."""
    if isinstance(colour, dict) and "rgb" in colour:
        if not isinstance(colour["rgb"], str) or not touchosc_palette.HEX.fullmatch(colour["rgb"]):
            raise LayoutDocumentError(f"{what}'s color must be #rrggbb, not {colour['rgb']!r}")
        return
    if not isinstance(colour, dict) or colour.get("role") not in ROLES:
        raise LayoutDocumentError(f"{what}'s color must have a role, one of {', '.join(ROLES)}, or an rgb")
    if colour["role"] in INDEXED and not (_whole(colour.get("index")) and colour["index"] >= 0):
        raise LayoutDocumentError(f"{what}'s color, a {colour['role']} role, needs its index (0 the first)")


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
        check_colour(w["colour"], what)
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
            check_colour(t["colour"], f'{where}, tab "{t["id"]}"')
        if t.get("ownership", GENERATED) not in (GENERATED, EDITED):
            raise LayoutDocumentError(f'{where}, tab "{t["id"]}": its ownership must be {GENERATED} or {EDITED}, not {t["ownership"]!r}')
        if not isinstance(t.get(WITHOUT, []), list) or not all(_text(i) for i in t.get(WITHOUT, [])):
            raise LayoutDocumentError(f'{where}, tab "{t["id"]}": what it goes {WITHOUT} must be a list of ids')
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
    if not isinstance(out.get(BLANK, False), bool):
        raise LayoutDocumentError(f"whether the Layout document started {BLANK} must be true or false")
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
            check_colour(p["colour"], where)
        if not isinstance(p.get(HIDDEN, False), bool):
            raise LayoutDocumentError(f"{where}: whether it is {HIDDEN} must be true or false")
        for key in ("source", COPY_OF):
            if key in p and not _text(p[key]):
                raise LayoutDocumentError(f"{where}: its {key} must be text")
        if not isinstance(p.get(SET, []), list) or not all(k in CHROME for k in p.get(SET, [])):
            raise LayoutDocumentError(f"{where}: what the user {SET} of it must be a list of {', '.join(CHROME)}")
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
        out["unplaced"] = []                        # told anew as it is drawn (`_unplaced`)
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

def scaled(widgets, sx, sy):
    """The widgets of a container that was made `sx` as wide and `sy` as high, with it: each
    one's edges where they were of its width and height, no smaller than a point; a container's
    own widgets with it."""
    for w in widgets:
        x, y, width, height = w["frame"]
        left, top = int(round(x * sx)), int(round(y * sy))
        now = [left, top, max(1, int(round((x + width) * sx)) - left), max(1, int(round((y + height) * sy)) - top)]
        if w["kind"] == CONTAINER:
            scaled(w["widgets"], now[2] / width if width else 1, now[3] / height if height else 1)
        w["frame"] = now


def showing(page):
    """{widget id: the tabs of `page` it shows on} (a container's widgets on its tabs at most); every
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
    """Write `owned` (as _owned gives it) on `page`: a tab says only where it differs from its page.
    A generated tab shows all that its page does on every tab."""
    page["ownership"] = owned[None]
    if any(t.get(WITHOUT) and owned[t["id"]] == GENERATED for t in page.get("tabs", [])):
        where = scopes(page)
        for t in page["tabs"]:
            if owned[t["id"]] == GENERATED:
                t.pop(WITHOUT, None)
        for w in page.get("widgets", []):
            if where[w["id"]] == [None]:
                _spread(w, page)
    for t in page.get("tabs", []):
        t.pop("ownership", None)
        if owned[t["id"]] != owned[None]:
            t["ownership"] = owned[t["id"]]


def _base(wid):
    """The id a widget has where its tabs are edited together (`mark_edited`, `split`)."""
    return wid.rstrip("~")


def scopes(page):
    """{widget id: what it belongs to}: [None], the page itself, for one that shows on every tab
    (any, on a page without tabs) but those that go without it (WITHOUT), else the ids of the tabs
    it shows on. An edit to a widget is an edit to those (`mark_edited`)."""
    every, shown, out = [t["id"] for t in page.get("tabs", [])], showing(page), {}
    for top in page.get("widgets", []):
        without = _without(top, page)
        for w, _ in placed({"widgets": [top]}):
            on = shown[w["id"]]
            rest = [t for t in every if t not in without]
            out[w["id"]] = [None] if on in (every, [None]) or without and rest and on == rest else on
    return out


def _without(w, page):
    """The tabs of `page` that go without its own widget `w`."""
    return [t["id"] for t in page.get("tabs", []) if _base(w["id"]) in t.get(WITHOUT, [])]


def _spread(w, page):
    """Have `w`, one of `page`'s own widgets, show on every tab but those that go without it. False
    when that is none."""
    w.pop("tabs", None)
    without = _without(w, page)
    if without:
        w["tabs"] = [t["id"] for t in page["tabs"] if t["id"] not in without]
    return w.get("tabs") != []


def split(page, wid, tab):
    """Make the widget `wid` of `page`'s list (a card with what it holds) `tab`'s own, in place, so
    an edit to it is one to that tab alone: as `tab` shows it now it keeps the id, and as the other
    tabs do it takes "~" after it. One of the page's own, which every tab shows, stays the page's
    on the rest, and `tab` goes without it (WITHOUT). Mark `tab` edited after (`mark_edited`)."""
    top = next(w for w in page["widgets"] if w["id"] == wid)
    on = showing(page)[wid]
    if on == [tab]:
        return
    pages_own = scopes(page)[wid] == [None]
    mine = on_tabs(copy.deepcopy(top), [tab])
    mine["tabs"] = [tab]
    rest = top
    if pages_own:
        t = next(t for t in page["tabs"] if t["id"] == tab)
        t[WITHOUT] = [*t.get(WITHOUT, []), _base(wid)]
        keep = _spread(rest, page)
    else:
        others = [t for t in on if t != tab]
        rest, keep = on_tabs(top, others), True
        rest["tabs"] = others
    at = page["widgets"].index(top)
    made = _joined([rest], [w for w in page["widgets"] if w is not top] + [mine])[0] if keep else None
    page["widgets"][at:at + 1] = [mine] if made is None else [made, mine]


def first(value):
    """A binding's address: the first tab's, where it has one for each."""
    return next(iter(value.values()), None) if isinstance(value, dict) else value


def on_tabs(w, tabs):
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
        w["widgets"] = [c for c in (on_tabs(c, tabs) for c in w["widgets"]) if c is not None]
    return w


def _part(page, wanted):
    """The widgets of `page` that belong to what is `wanted` (GENERATED or EDITED) of it: one whose
    tabs are some of each, as it shows on the wanted ones (on_tabs)."""
    owned, where = _owned(page), scopes(page)
    out = []
    for w in page.get("widgets", []):
        on = where[w["id"]]
        keep = [s for s in on if owned[s] == wanted]
        if keep:
            out.append(w if keep == on else on_tabs(w, keep))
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
    generator has added comes after them. The title, menu and colour the user gave it (SET) are
    kept, the colour on its widgets too; the rest are the generator's."""
    owned = _owned(page)
    kept = {k: page[k] for k in ("id", "ownership", HIDDEN, SET, *page.get(SET, [])) if k in page}
    if "colour" in page.get(SET, []) and "colour" in made:
        made = recoloured(made, made["colour"], page["colour"])
    if EDITED not in owned.values():
        return {**made, **kept}
    if GENERATED not in owned.values():
        return {**page, **{k: made[k] for k in CHROME if k in made}, **kept}
    new = {t["id"]: t for t in made.get("tabs", [])}
    tabs = [t if owned[t["id"]] == EDITED else dict(new[t["id"]]) for t in page.get("tabs", [])
            if owned[t["id"]] == EDITED or t["id"] in new]
    tabs += [dict(t) for t in made.get("tabs", []) if t["id"] not in owned]
    owned = {None: owned[None], **{t["id"]: owned.get(t["id"], GENERATED) for t in tabs}}
    out = {**made, **kept, "tabs": tabs}
    _own(out, owned)
    without = {t["id"]: t[WITHOUT] for t in tabs if t.get(WITHOUT)}
    where = scopes(made)
    theirs = {**made, "ownership": owned[None],                 # the generator's page, owned as this one is
              "tabs": [{**t, "ownership": owned[t["id"]], WITHOUT: without.get(t["id"], [])} for t in made.get("tabs", [])]}
    theirs["widgets"] = [w for w in made["widgets"] if where[w["id"]] != [None] or not without or _spread(w, theirs)]
    where, kept = scopes(page), _part(page, EDITED)
    kept = [w for w in kept if where[w["id"]] != [None] or not without or _spread(w, out)]
    out["widgets"] = _joined(_part(theirs, GENERATED), kept)
    if not tabs:
        del out["tabs"]
    return out


def recoloured(page, was, now):
    """`page` with its widgets of the colour `was` in `now` (a copy), where it has no tabs: on one
    that has, a widget's colour is its tab's."""
    if page.get("tabs"):
        return page
    page = copy.deepcopy(page)
    for w, _ in placed(page):
        if w.get("colour") == was:
            w["colour"] = dict(now)
    return page


def _ordered(pages, fresh):
    """`pages` in the generator's order (`fresh`'s), the user's own, and those it no longer makes, last."""
    order = {p["source"]: k for k, p in enumerate(fresh["pages"]) if "source" in p}
    return sorted(pages, key=lambda p: order.get(p.get("source"), len(order)))


def drawn(doc, fresh):
    """`doc` as a patch stored it (`stored`), drawn in full: every generated page and tab from
    `fresh`, the document the generator makes of the patch now, every edited one as it is. Pages
    are in the generator's order, the user's own after them, or once the user has ordered them
    (ORDERED) in `doc`'s, one the generator makes that `doc` hasn't last; a generated page of a
    source it no longer makes is left out. One the generator makes that `doc` hasn't is hidden where
    `doc` started BLANK; were every page hidden, the first is shown. A newer version's is drawn all generated."""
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
        elif "source" not in p:
            pages.append(p)
        elif EDITED in _owned(p).values():          # what was generated of it is gone with its page
            pages.append(_left(p))
    pages += [{**p, HIDDEN: True} for p in made.values()] if out.get(BLANK) else made.values()
    out["pages"] = pages if out.get(ORDERED) else _ordered(pages, fresh)
    if out["pages"] and not shown(out):             # the page it showed is one the generator makes no more
        out["pages"][0].pop(HIDDEN)
    for p in out["pages"]:                          # a tab row's steps: its page's tabs, whoever made them
        ids = [t["id"] for t in p.get("tabs", [])]
        for w in p.get("widgets", []):
            if w["kind"] == "tab_row" and isinstance((w.get("settings") or {}).get("tabs"), list):
                w["settings"] = {**w["settings"], "tabs": ids}
    out["unplaced"] = _unplaced(out, fresh)
    return out


def _left(page):
    """`page`, which the generator makes no more, with what the user edited of it alone."""
    owned = _owned(page)
    if page["ownership"] == EDITED or not page.get("tabs"):
        return page
    page = {**page, "tabs": [t for t in page["tabs"] if owned[t["id"]] == EDITED]}
    _own(page, {None: EDITED, **{t["id"]: EDITED for t in page["tabs"]}})
    return page


def addresses(w):
    """The OSC addresses widget `w` plays, every tab's."""
    return [a for value in (w.get("bind") or {}).values() for a in (value.values() if isinstance(value, dict) else [value])
            if isinstance(a, str) and a.startswith("/")]


def _unplaced(doc, fresh):
    """The unplaced tray of `doc` as drawn: [{"address", "page", "tab": where it is one tab's, "bind":
    what a control of it is bound by, "from": the generator's widget to copy, for what is no module's
    parameter (Tap)}] of what the generator puts on a page of `fresh` where that
    page, or that tab, is edited in `doc`, and neither the page nor one of the user's own plays."""
    pages = {p["source"]: p for p in doc["pages"] if "source" in p}
    own = {a for p in shown(doc) if "source" not in p for w, _ in placed(p) for a in addresses(w)}
    out, told = [], set()
    for theirs in fresh["pages"]:
        page = pages.get(theirs.get("source"))
        if page is None or EDITED not in _owned(page).values():
            continue
        owned, scoped = _owned(page), scopes(theirs)
        has = own | {a for w, _ in placed(page) for a in addresses(w)}

        def tell(address, bind, tab=None, page=page, w=None):
            if (page["id"], address) not in told:
                told.add((page["id"], address))
                out.append({"address": address, "page": page["id"], **({"tab": tab} if tab is not None else {}), "bind": bind,
                            **({"from": w["id"]} if address.count("/") < 3 else {})})
        for w, _ in placed(theirs):
            bind = {k: v for k, v in (w.get("bind") or {}).items() if k in ADDRESSES}
            missing = [a for a in addresses({"bind": bind}) if a not in has]
            on = [s for s in scoped[w["id"]] if owned.get(s, page["ownership"]) == EDITED]
            if not on and scoped[w["id"]] == [None]:        # some tabs of those that show it are edited
                on = [t for t, whose in owned.items() if whose == EDITED]
            if not missing or not on:
                continue
            if on == [None] and len(missing) == len(addresses({"bind": bind})):         # all of it, as the generator has it
                tabs = {t["id"] for t in page.get("tabs", [])}
                bind = {k: {t: a for t, a in v.items() if t in tabs} or first(v) if isinstance(v, dict) else v for k, v in bind.items()}
                tell(missing[0], bind, w=w)
                told.update((page["id"], a) for a in missing)
                continue
            for tab in on:
                each = {k: v.get(tab) if isinstance(v, dict) and tab is not None else first(v) for k, v in bind.items()}
                lacks = {k: a for k, a in each.items() if a in missing}
                if lacks and len(lacks) == len(each):
                    tell(next(iter(lacks.values())), each, tab, w=w)
                    told.update((page["id"], a) for a in lacks.values())
                elif w["kind"] == "xy":             # a pad's other axis has a control already
                    for a in lacks.values():
                        tell(a, {"address": a}, tab, w=w)
    return out


def show(doc, page):
    """Have `page` of `doc` shown again. With none left hidden, `doc` is no longer one that started BLANK."""
    page.pop(HIDDEN, None)
    if len(shown(doc)) == len(doc["pages"]):
        doc.pop(BLANK, None)


def regenerated(doc, fresh, page_id, tab=None, own=False):
    """`doc` with page `page_id`, or its tab `tab` alone, or (`own`) what it shows on every tab
    alone (Perform's strip), back to generated and drawn from `fresh`
    (`drawn`); the whole page, shown again if it was hidden. What was edited there is thrown away, never merged with what the generator makes
    (the maintainer, 2026-12-22: an overwrite; a merge may come later). Raises
    LayoutDocumentError for a page the user made (no "source") or a tab the page hasn't."""
    out = stored(doc)
    page = next((p for p in out["pages"] if p["id"] == page_id), None)
    if page is not None and tab is None and not own:
        show(out, page)
    if page is None or "source" not in page:
        raise LayoutDocumentError(f'page "{page_id}" is one the user made: nothing generates it')
    owned = _owned(page)
    if tab is not None and tab not in owned:
        raise LayoutDocumentError(f'page "{page_id}" has no tab "{tab}"')
    _own(page, {s: GENERATED if (s is None if own else tab in (None, s)) else was for s, was in owned.items()})
    out["pages"] = [_stored(p) for p in out["pages"]]
    return drawn(out, fresh)


def lines(count, columns):
    """How many steps each line of a choice of `count` steps has, drawn `columns` across (None, or
    as many as it has: one row). An odd last step has a line of its own, the cell after it empty."""
    if not columns or columns >= count:
        return [count]
    return [min(columns, count - at) for at in range(0, count, columns)]


def _count(v):
    """How many steps a setting says: a list's, or a whole number; 0 for anything else."""
    return len(v) if isinstance(v, list) else v if _whole(v) and v > 0 else 0


def _steps(w, page):
    """(columns, lines) of a widget that is a row or grid of steps; (1, 1) of any other."""
    settings = w.get("settings", {})
    if w["kind"] == "tab_row":
        count = _count(settings.get("tabs")) or len(page.get("tabs", [])) or 1
        return (1, count) if settings.get("orientation") == "vertical" else (count, 1)
    if w["kind"] == "choice" and not settings.get("popout"):        # a dropdown: one button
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


def _together(a, b):
    """[(where one stands, where the other does)] whenever both of two widgets (their _stands) show:
    for each input both show for, when both follow the routing."""
    if None not in a and None not in b:
        return [(a[n], b[n]) for n in a if n in b]
    return [(f, g) for f in a.values() for g in b.values()]


def _meet(a, b):
    """Whether two played widgets (their _stands) ever overlap."""
    if None in a and None in b:                     # most pairs of a big page, asked of every pair after every edit
        (ax, ay, aw, ah), (bx, by, bw, bh) = a[None], b[None]
        return ax + aw > bx and bx + bw > ax and ay + ah > by and by + bh > ay
    return any(not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay) 
               for (ax, ay, aw, ah), (bx, by, bw, bh) in _together(a, b))


def _cards(page):
    """A page's module cards (containers with the "card" setting), a card's own after it: [(the
    card, the ids of the containers it is in)]."""
    out = []

    def walk(widgets, within):
        for w in widgets:
            if w["kind"] != CONTAINER:
                continue
            if w.get("settings", {}).get("card"):
                out.append((w, within))
            walk(w["widgets"], (*within, w["id"]))
    walk(page.get("widgets", []), ())
    return out


def _apart(a, b):
    """The room between two frames: across or down, whichever is more; under 0 when one lies on the other."""
    (ax, ay, aw, ah), (bx, by, bw, bh) = a, b
    return max(bx - (ax + aw), ax - (bx + bw), by - (ay + ah), ay - (by + bh))


def warnings(doc, nodes=None, kept=None):
    """What the style rules (docs/touchosc-style.md) find on the pages `doc` (check's) shows, for the builder to
    show: [{"rule": its number, "page": id, "widgets": [ids], "text": the warning}], in page and
    drawing order. Rule 4: widgets that are played overlapping on a tab they share (and, of those
    that follow a Matrix's routing, for an input they share), a frame leaving the canvas. Rule 5: a touch target under 20 points either way, and under 44 a button's or a
    row's step on a Perform or Setup page (a Preview row aside). Rule 2: on a page with tabs, a
    widget in a colour that is none of its tabs'; two module cards under 8 points apart on a tab
    they share (one inside the other aside; for an input they share, as in rule 4). Rule 7, first, with page None and no widgets: the
    layout compiled from the document over the node budget, where `nodes` gives its count
    (layout_tree.count of the tree both controllers are served; None: not counted). A newer
    version's document: none. `kept`: a dict of the caller's that keeps each page's, found again only as the page changes."""
    if not editable(doc):
        return []
    out = []
    if nodes is not None and nodes > NODE_BUDGET:
        out.append({"rule": 7, "page": None, "widgets": [],
                    "text": f"The layout is {nodes:,} nodes, over the {NODE_BUDGET:,} an iPad was measured to play without lag"})
    kept = {} if kept is None else kept
    for page in shown(doc):
        of = doc["canvas"], page
        if page["id"] not in kept or kept[page["id"]][0] != of:
            kept[page["id"]] = of, _page_warnings(page, *doc["canvas"])
        out += kept[page["id"]][1]
    return out


def _page_warnings(page, width, height):
    out = []

    def warn(rule, ids, text):
        out.append({"rule": rule, "page": page["id"], "widgets": ids, "text": text})
    shown, stands, played = showing(page), {}, []
    for w, frame in placed(page):
        stands[w["id"]] = _stands(w, frame)
        _, _, fw, fh = frame
        if any(x < 0 or y < 0 or x + sw > width or y + sh > height for x, y, sw, sh in [frame, *stands[w["id"]].values()]):
            warn(4, [w["id"]], f'"{w["id"]}" leaves the {width} x {height} canvas')
        if page.get("tabs") and "colour" in w and _off_colour(w["colour"], page, shown[w["id"]]):
            warn(2, [w["id"]], f'"{w["id"]}" is in a color that is none of its page\'s tabs\'')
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
    cards = _cards(page)
    for tab in [t["id"] for t in page.get("tabs", [])] or [None]:
        on = [c for c in cards if tab in shown[c[0]["id"]]]
        for i, (a, a_in) in enumerate(on):
            for b, b_in in on[i + 1:]:
                gap = min((_apart(*both) for both in _together(stands[a["id"]], stands[b["id"]])), default=CARD_GAP)
                if (a["id"], b["id"]) in told or gap >= CARD_GAP or a["id"] in b_in or b["id"] in a_in:
                    continue
                told.add((a["id"], b["id"]))
                warn(2, [a["id"], b["id"]], f'"{a["id"]}" and "{b["id"]}" are cards '
                     + (f"{gap:g} apart" if gap >= 0 else "one on the other") + f": under the {CARD_GAP} points between cards")
    return out
