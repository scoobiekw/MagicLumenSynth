"""The builder's edits to pages and tabs (scoobiekw/MagicLumenSynth#836): pages of the user's own,
and what the top bar shows a page by. Each is done to a Layout document drawn in full
(controller_layout.drawn), in place, by layout_builder.edit, which says what they are:

    {"do": "new_page", "menu": one of MENUS}            an empty page, last in that menu
    {"do": "copy_page", "page": id}                     a page with all that page shows now
    {"do": "delete_page", "page": id}                   one the user made
    {"do": "page", "page": id, "key": "title", "menu" or "colour", "value": v, or None for the
        generator's again}
    {"do": "order", "page": id, "by": -1 or 1}          earlier or later in its menu
    {"do": "new_tab", "page": id}                       an empty tab. A page without tabs gets two,
        what it showed on the first, and a tab row
    {"do": "tab", "page": id, "tab": id, "key": "label" or "colour", "value": v}
    {"do": "delete_tab", "page": id, "tab": id}         one the user made, with what it alone shows
    {"do": "clear", "page": id}                         everything on it goes, but the row its tabs are
        picked by; with "only", everything that tab shows, but what Perform shows on every tab
    {"do": "blank"}                                     every page hidden, and an empty one of the
        user's own made; what the patch gains later is on none (controller_layout.BLANK)
    {"do": "hide", "page": id}, {"do": "show", "page": id}      a page neither controller shows, and shows again

A page of the generator's keeps following the patch: only what the user gave it is kept
(controller_layout.SET), and it can't be deleted, as the generator would make it again. How such
pages are drawn is layout_tree.py's ("pages and tabs of the user's own").
"""
import copy

from . import controller_layout
from . import touchosc_export

Error = controller_layout.LayoutDocumentError
MENUS = tuple(m for m in controller_layout.MENUS if m != "perform")     # those a page of the user's own can be in
TITLE_MOST = 40                         # a page's title, a tab's label: the longest
TAB = "tab:"                            # how the id of a tab the user made starts: tab:<number>
ROW = [touchosc_export.MARGIN, touchosc_export.TOP_H, touchosc_export.SIZE[0] - 2 * touchosc_export.MARGIN, controller_layout.BUTTON]     # where a new tab row stands
SLOTS = 8                               # the colours a new page or tab takes in turn


def _next(prefix, ids):
    """`prefix` with the next number after those `ids` have."""
    used = [int(i[len(prefix):]) for i in ids if i.startswith(prefix) and i[len(prefix):].isdigit()]
    return f"{prefix}{max(used, default=0) + 1}"


def _text(value, what):
    text = " ".join(value.split()) if isinstance(value, str) else ""
    if not text or len(text) > TITLE_MOST:
        raise Error(f"{what} is a text of 1 to {TITLE_MOST} characters")
    return text


def _unused(text, taken):
    """`text`, with a number after it where `taken` has it."""
    n, out = 1, text
    while out in taken:
        n += 1
        out = f"{text} {n}"
    return out


def _edit_all(page):
    """Make the whole of `page` edited."""
    page["ownership"] = controller_layout.EDITED
    for t in page.get("tabs", []):
        t.pop("ownership", None)


def new_page(doc, fresh, page, op):
    menu = op.get("menu")
    if menu not in MENUS:
        raise Error(f"a new page goes in one of the menus {', '.join(MENUS)}, not {menu!r}")
    ids = [p["id"] for p in doc["pages"]]
    pid = _next(controller_layout.OWN, ids)
    title = _unused("Page", [p["title"] for p in doc["pages"]])
    doc["pages"].append({"id": pid, "title": title, "menu": menu, "ownership": controller_layout.EDITED, "widgets": [],
                         "colour": {"role": "slot", "index": (int(pid[len(controller_layout.OWN):]) - 1) % SLOTS}})
    return f"New page {title}"


def copy_page(doc, fresh, page, op):
    made = copy.deepcopy(page)
    ids = [p["id"] for p in doc["pages"]]
    made.update(id=_next(controller_layout.OWN, ids), title=_unused(f"{page['title']} copy"[:TITLE_MOST], [p["title"] for p in doc["pages"]]))
    of = controller_layout.original(page)
    for key in ("source", controller_layout.SET, controller_layout.HIDDEN):
        made.pop(key, None)
    if of is not None:
        made[controller_layout.COPY_OF] = of
    if made["menu"] == "perform":                   # which has one page
        made["menu"] = MENUS[0]
    _edit_all(made)
    every, renamed = {w["id"].rstrip("~") for p in doc["pages"] for w, _ in controller_layout.placed(p)}, {}

    def own(wid):                                   # one the generator's page has stays known for it: only the page's part changes
        base = wid.rstrip("~")
        if base not in renamed:
            tail = base.removeprefix(page["id"] + "/")
            new = f"{made['id']}/{tail}"
            while new in every:
                new += "+"
            every.add(new)
            renamed[base] = new
        return renamed[base] + wid[len(base):]
    for w, _ in list(controller_layout.placed(made)):
        w["id"] = own(w["id"])
    for t in made.get("tabs", []):
        if t.get(controller_layout.WITHOUT):
            t[controller_layout.WITHOUT] = [own(i) for i in t[controller_layout.WITHOUT]]
    doc["pages"].append(made)
    return f"Copy page {page['title']}"


def delete_page(doc, fresh, page, op):
    if "source" in page:
        raise Error(f"{page['title']} is a page the app makes from the patch: only a page of your own can be deleted")
    _leaves_one(doc, page)
    doc["pages"].remove(page)
    return f"Delete page {page['title']}"


def _leaves_one(doc, page):
    """Raises Error when `page` is the only one shown."""
    if all(p is page for p in controller_layout.shown(doc)):
        raise Error(f"{page['title']} is the only page shown: show another first")


def hide(doc, fresh, page, op):
    if page.get(controller_layout.HIDDEN):
        raise Error(f"{page['title']} is hidden already")
    _leaves_one(doc, page)
    page[controller_layout.HIDDEN] = True
    return f"Hide page {page['title']}"


def show(doc, fresh, page, op):
    if not page.get(controller_layout.HIDDEN):
        raise Error(f"{page['title']} is shown already")
    controller_layout.show(doc, page)
    return f"Show page {page['title']}"


def blank(doc, fresh, page, op):
    for p in doc["pages"]:
        p[controller_layout.HIDDEN] = True
    doc[controller_layout.BLANK] = True
    new_page(doc, fresh, None, {"menu": MENUS[0]})
    return "Start from blank"


def clear(doc, fresh, page, op):
    only, tabs = op.get("only"), [t["id"] for t in page.get("tabs", [])]
    if only is not None and only not in tabs:
        raise Error(f'page "{page["id"]}" has no tab "{only}"')
    goes = [w for w in page.get("widgets", []) if not (tabs and w["kind"] == "tab_row")]
    if only is not None:
        on, scopes = controller_layout.showing(page), controller_layout.scopes(page)
        goes = [w for w in goes if only in on[w["id"]]
                and not (controller_layout.original(page) == "perform" and scopes[w["id"]] == [None])]     # its strip: one for every tab
    if not goes:
        raise Error(f"{page['title']} has nothing to clear{'' if only is None else ' on that tab alone'}")
    if only is None:
        page["widgets"] = [w for w in page["widgets"] if not any(w is g for g in goes)]
        for t in page.get("tabs", []):
            t.pop(controller_layout.WITHOUT, None)
        _edit_all(page)
    else:
        for wid in [w["id"] for w in goes]:
            controller_layout.split(page, wid, only)        # the tab's own part keeps the id
            page["widgets"] = [w for w in page["widgets"] if w["id"] != wid]
        controller_layout.mark_edited(page, [only])
    return f"Clear page {page['title']}"


def change_page(doc, fresh, page, op):
    key, value = op.get("key"), op.get("value")
    theirs = next((p for p in fresh["pages"] if p["source"] == page.get("source")), None)
    was, called = page.get(key), page["title"]
    if key not in controller_layout.CHROME:
        raise Error(f"a page has no {key!r} to change")
    if value is None and theirs is not None:
        value = theirs.get(key)
    if key == "title":
        value = _text(value, "a page's title")
    elif key == "menu":
        if page["menu"] == "perform":
            raise Error(f"{called} is the bar's own item: it is in no menu")
        if value not in MENUS:
            raise Error(f"a page is in one of the menus {', '.join(MENUS)}, not {value!r}")
    else:
        controller_layout.check_colour(value, called)
        if value.get("role") == "tab":
            raise Error("a page's colour is one of its own: it has no tab's to take")
    if value == was:
        raise Error(f"{called}'s {key} is that already")
    if key == "colour" and was:                     # and its widgets of that colour
        page["widgets"] = controller_layout.recoloured(page, was, value).get("widgets", [])
    page[key] = value
    if theirs is not None:
        kept = [k for k in page.get(controller_layout.SET, []) if k != key] + ([key] if value != theirs.get(key) else [])
        page.pop(controller_layout.SET, None)
        if kept:
            page[controller_layout.SET] = kept
    return f"Rename page {called} {value}" if key == "title" else f"Move page {called} to {value.capitalize()}" if key == "menu" else f"Colour page {called}"


def order(doc, fresh, page, op):
    by = op.get("by")
    if by not in (-1, 1) or isinstance(by, bool):
        raise Error(f"a page moves one place, -1 or 1, not {by!r}")
    pages = doc["pages"]
    alike = [k for k, p in enumerate(pages) if p is page or p["menu"] == page["menu"] and not p.get(controller_layout.HIDDEN)]
    at = alike.index(next(k for k, p in enumerate(pages) if p is page))
    if not 0 <= at + by < len(alike):
        raise Error(f"{page['title']} is the {'first' if by < 0 else 'last'} of its menu")
    a, b = alike[at], alike[at + by]
    pages[a], pages[b] = pages[b], pages[a]
    doc[controller_layout.ORDERED] = True
    return f"Move page {page['title']} {'earlier' if by < 0 else 'later'}"


def _routed(page):
    """Whether `page`'s tabs are a Matrix's outputs (a Source panel's), which nothing else can be a tab beside."""
    return any("output" in t for t in page.get("tabs", []))


def new_tab(doc, fresh, page, op):
    if _routed(page):
        raise Error(f"{page['title']}'s tabs are its Matrix's outputs: another is an output named or wired in the patch")
    tabs = page.setdefault("tabs", [])
    if not tabs:
        if any(w["kind"] == "xy_router" for w, _ in controller_layout.placed(page)):
            page.pop("tabs")
            raise Error(f"{page['title']} holds a router's panel, which is drawn on a page without tabs only")
        colour = page.get("colour") or {"role": "slot", "index": 0}
        tabs.append({"id": f"{TAB}1", "label": "Tab 1", "colour": dict(colour)})
        for w in page.setdefault("widgets", []):
            w["tabs"] = [f"{TAB}1"]
    tab = _next(TAB, [t["id"] for t in tabs])
    before = [t.get("colour") for t in tabs]
    colour = next(c for c in ({"role": "slot", "index": k % SLOTS} for k in range(len(tabs), len(tabs) + 2 * SLOTS))
                  if c not in before or len(before) >= SLOTS)
    made = {"id": tab, "label": _unused(f"Tab {len(tabs) + 1}", [t["label"] for t in tabs]), "colour": colour}
    tabs.append(made)
    if len(tabs) == 2 and tabs[0]["id"].startswith(TAB) and not any(w["kind"] == "tab_row" for w in page["widgets"]):
        used = {w["id"].rstrip("~") for p in doc["pages"] for w, _ in controller_layout.placed(p)}
        wid = f"{page['id']}/tab_row/own"
        while wid in used:
            wid += "+"
        _clear_row(page["widgets"], doc["canvas"][1] - touchosc_export.CLEAR)
        page["widgets"].append({"id": wid, "kind": "tab_row", "frame": list(ROW), "settings": {"tabs": []}})
        _edit_all(page)
    elif page["ownership"] == controller_layout.EDITED:
        pass                                        # as its page
    else:
        made["ownership"] = controller_layout.EDITED
    _rows(page)
    return f"New tab {made['label']} on {page['title']}"


def _clear_row(widgets, bottom):
    """Have a page's `widgets` stand clear of a new tab row (ROW), where one is in its way: all of
    them down, and as much lower each as they need to end by `bottom`."""
    if not widgets:
        return
    head = touchosc_export.HEAD_H                   # a choice's name stands over it
    first = min(w["frame"][1] - (head if w["kind"] == "choice" else 0) for w in widgets)
    last, top = max(w["frame"][1] + w["frame"][3] for w in widgets), ROW[1] + ROW[3] + touchosc_export.GAP
    if first >= ROW[1] + ROW[3]:
        return
    room = max(bottom, last) - top
    by = min(1, room / (last - first))
    for w in widgets:
        w["frame"][1] -= first
    controller_layout.scaled(widgets, 1, by)
    for w in widgets:
        w["frame"][1] += top


def _rows(page):
    """Have the page's tab rows' steps be its tabs."""
    for w in page.get("widgets", []):
        if w["kind"] == "tab_row":
            w["settings"] = {**(w.get("settings") or {}), "tabs": [t["id"] for t in page.get("tabs", [])]}


def _tab(page, op):
    tab = next((t for t in page.get("tabs", []) if t["id"] == op.get("tab")), None)
    if tab is None:
        raise Error(f'page "{page["id"]}" has no tab "{op.get("tab")}"')
    return tab


def change_tab(doc, fresh, page, op):
    tab, key, value = _tab(page, op), op.get("key"), op.get("value")
    called = tab["label"] or tab["id"]
    if key == "label":
        value = _text(value, "a tab's name")
    elif key == "colour":
        controller_layout.check_colour(value, called)
        if value.get("role") == "tab":
            raise Error("a tab's colour is one of its own")
    else:
        raise Error(f"a tab has no {key!r} to change")
    if tab.get(key) == value:
        raise Error(f"{called}'s {key} is that already")
    controller_layout.mark_edited(page, [tab["id"]])        # or the generator would name it again
    tab[key] = value
    return f"Rename tab {called} {value}" if key == "label" else f"Colour tab {called}"


def delete_tab(doc, fresh, page, op):
    tab = _tab(page, op)
    called = tab["label"] or tab["id"]
    theirs = next((p for p in fresh["pages"] if p["source"] == page.get("source")), {})
    if tab["id"] in [t["id"] for t in theirs.get("tabs", [])]:
        raise Error(f"{called} is a tab the app makes from the patch: only a tab of your own can be deleted")
    rest = [t for t in page["tabs"] if t is not tab]
    if not rest:
        raise Error(f"{called} is the page's only tab: delete the page")
    ids, kept = [t["id"] for t in rest], []
    for w in page.get("widgets", []):
        w = controller_layout.on_tabs(w, ids)
        if w is not None:
            kept.append(w)
    page["tabs"] = rest
    if len(rest) == 1 and not theirs.get("tabs") and not _routed(page):         # a page without tabs again
        kept = [w for w in kept if w["kind"] != "tab_row"]
        del page["tabs"]
        for w, _ in controller_layout.placed({"widgets": kept}):
            w.pop("tabs", None)
            if w.get("bind"):
                w["bind"] = {k: controller_layout.first(v) for k, v in w["bind"].items()}
    page["widgets"] = kept
    for w, _ in controller_layout.placed(page):
        if w.get("tabs") == ids:                    # on all there are
            del w["tabs"]
    _rows(page)
    return f"Delete tab {called} of {page['title']}"


OPS = {"new_page": new_page, "copy_page": copy_page, "delete_page": delete_page, "page": change_page, "order": order,
       "new_tab": new_tab, "tab": change_tab, "delete_tab": delete_tab, "clear": clear, "blank": blank, "hide": hide, "show": show}
PAGELESS = ("new_page", "blank")        # those that name no page
