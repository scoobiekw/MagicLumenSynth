"""The Layout document and the generated layout's tree (scoobiekw/MagicLumenSynth#688): the web
controller and TouchOSC draw the tree touchosc_export generates (served_layout.py). `from_tree`
reads that tree into a Layout document (controller_layout.py: every page generated, its widgets
written out), and `arrange` changes the tree to show what a patch's "controller_layout" has
edited, so an edit shows on both controllers.

Each widget of the document was read from nodes of the generated tree (from_tree says which), and keeps their behaviour: their scripts, tags and messages are the generator's
still. What the document decides is where a widget stands, how big it is, and whether it is there:

- a widget moved or resized has its nodes moved and scaled with it (its name, ring and box too; a
  Nest control's place for each routed input, its "moves"; a PTZ camera's panel there goes with
  its card, and a control moved off that card gets a group of its own, shown for the same input);
- a widget of the generator's that an edited tab or page no longer has is taken out;
- a widget the generator doesn't make is a copy of the nodes of the generator's widget of its kind
  that plays the same, where it makes one (the builder's Add);
- everything generated is as the generator made it, and a patch with no edit is not touched at all.

What it can't show yet is returned as notes, and the layout is the generator's there: a widget
the generator makes no control for, a binding changed, and a widget that stands differently on
some of the tabs that share it (the tree has one control for them all).
"""
import copy
import json
import math
import re
import uuid

from . import controller_layout
from . import touchosc_export
from . import touchosc_palette
from . import touchosc_wire

PAGE = "page"                           # from_tree's nodes: (PAGE, a page's id) is where its widgets are children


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


def _across(n):
    """Whether a fader or a row of steps lies across (TouchOSC's orientation: 1 and 3; 0 and 2 stand)."""
    return _prop(n, "orientation") in (1, 3)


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


def _routed(nodes):
    """[(Matrix input, the group shown while a Nest page's tab's output routes it, the box that
    shows it)] among `nodes`, a page's: each group beside its box, <group>_routes
    (touchosc_export.CAMERA_SCRIPT), whose tag's last line says "input <n>"."""
    named = {_name(n): n for n in nodes}
    out = []
    for n in nodes:
        shown = named.get(_name(n).removesuffix("_routes"))
        if _prop(n, "script") == touchosc_export.CAMERA_SCRIPT and shown is not None and shown is not n:
            out.append((int((_prop(n, "tag") or "").rsplit("input ", 1)[-1]), shown, n))
    return out


class _Reader:
    """One page group of the generated tree, read into widgets."""

    def __init__(self, palette, order, page_id, tabs, page_colour, nodes=None):
        self.palette, self.order = palette, order
        self.page_id, self.tabs, self.page_colour = page_id, tabs, page_colour
        self.ids = set()
        self.nodes = nodes                          # {widget id: what it was read from} (keep), or None
        self.inputs = None                          # the Matrix inputs the widgets read now show for (a PTZ camera's panel)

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
            if not _across(n):
                w["settings"]["orientation"] = "vertical"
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
                if _across(n):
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
        if self.inputs:
            w["settings"] = {**w.get("settings", {}), "inputs": list(self.inputs)}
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
        Performance marks (a fader, an XY pad), or camera presets. Those show for the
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
        if self.nodes is not None:                  # where a widget added to this page goes (the last read: Perform's strip)
            self.nodes[(PAGE, self.page_id)] = (home, at, [])
        script_of = {id(n): _prop(n, "script") or "" for n in nodes}
        nest = (e.NEST_BUTTON_SCRIPT, e.NEST_FADER_SCRIPT, e.PRESET_SCRIPT)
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
            g = self.made({"kind": controller_layout.CONTAINER, "frame": frame, "colour": self.colour(card, len(tabs) > 1),
                           "settings": {"card": True}, "widgets": inner}, instance, tabs)
            out.append(self.keep(g, home, at, [card] + [m for m in nodes if m is not card and _name(m).startswith(_name(card))]))
        for n, panel, _ in _routed(nodes):          # a PTZ camera's panel (#840): its controls as on Setup, shown for its input
            self.inputs = [n]
            out += self.read(panel, at, tabs)
            self.inputs = None
            if self.nodes is not None:
                self.nodes[(PAGE, self.page_id)] = (home, at, [])
        return out


def from_tree(root, palette=None, nodes=None):
    """The Layout document of a generated layout: `root`, touchosc_wire.tree of the XML
    touchosc_export.xml_for_patch made (with `palette`, as it was given). Every page is generated
    and has its widgets and tabs written out (`stored` leaves stubs): Perform, one page with a tab
    for each of its tab row's; the Nest page, one page with a tab for each output, each place of
    its grid, each Re-entry and each mark a widget of its own that plays what its tab's output
    routes, and a PTZ camera's panel there the widgets its Setup page has, each showing for the
    camera's input; each Router page and each of Setup's pages. A module's card is a container holding its
    controls; a control on a page several tabs share binds an address for each.
    What only TouchOSC needs (scripts, tags, rings, hatches) is the renderers' and isn't read.
    `nodes`, a dict, is filled with what each widget was read from, {widget id: (the group its
    nodes are children of, that group's corner on the canvas, [its nodes, the control first])},
    for arrange to move them by, and {(PAGE, page id): (the group a widget added to that page
    goes in, its corner, [])}."""
    palette = {**touchosc_palette.PALETTE, **{k: v for k, v in (palette or {}).items() if v}, _STRIP: touchosc_export.STRIP_COLOUR}
    perform_order = (_STRIP, "master", "layers", "setup", "slots")
    other_order = ("setup", "slots", "layers", "master", _STRIP)
    kids = {_name(n): n for n in root[5]}
    master = _steps_of(kids["master"])
    tiles = {}                                      # the bar's tiles: {where it goes: (menu, colour, text)}
    for line in (_prop(kids["bar"], "tag") or "").split("\n"):
        go, menu, colour, text = line.split(" ", 3)
        tiles[go] = (menu, touchosc_palette.from_hex(colour), text)
    doc = controller_layout.empty()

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
            "ownership": controller_layout.GENERATED, "source": "perform", "tabs": tabs, "widgets": []}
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
        own = next(ns for _, _, ns in nodes.values() if ns and ns[0] is row)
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
                "colour": _role(colour, palette, other_order), "ownership": controller_layout.GENERATED, "source": source}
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


# --- a patch's document onto the tree
def _set(n, key, value):
    n[2][:] = [[kind, k, value if k == key else v] for kind, k, v in n[2]]


def _rect(n):
    return [float(v) for v in _prop(n, "frame")]


def _placed(frame):
    return [float(round(v)) for v in frame]


def _move(entry, was, now, widget, to=None):
    """Move the nodes of one widget from frame `was` to `now` (both on the canvas), scaled with
    it. `to`: the corner on the canvas of the group they are children of now, when that isn't the
    one they were read in (a copy)."""
    _, (ox, oy), nodes = entry
    tx, ty = to or (ox, oy)
    first = nodes[0]
    tag = _prop(first, "tag") or ""
    follows = any(line.startswith("at ") for line in tag.split("\n"))
    if follows:                                     # a Nest control: it stands where its tag says for each input
        x, y, w, h = _rect(first)
        was = [x + ox, y + oy, w, h]
    sx, sy = (now[2] / was[2] if was[2] else 1), (now[3] / was[3] if was[3] else 1)
    for n in nodes:
        x, y, w, h = _rect(n)
        _set(n, "frame", _placed([now[0] + (x + ox - was[0]) * sx - tx, now[1] + (y + oy - was[1]) * sy - ty, w * sx, h * sy]))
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


def _turned(entry, widget, frame, shapes):
    """Turn the nodes of one widget (`entry`, moved to `frame` on the canvas already) to the
    direction `widget` says, where that isn't the generator's. A fader's name lies on it (across:
    over it all, as the crossfader's; standing: in its foot, as high as it was made); a tab row's
    steps, each its text and its colour's box, go down it or along it. `shapes`: {id(node): its
    frame as the generator made it}."""
    _, (ox, oy), nodes = entry
    first = nodes[0]
    if widget["kind"] not in ("fader", "tab_row"):
        return
    usual = "horizontal" if widget["kind"] == "tab_row" else "vertical"
    across = (widget.get("settings") or {}).get("orientation", usual) == "horizontal"
    if across == _across(first):
        return
    _set(first, "orientation", 1 if across else 0)
    x, y, w, h = frame[0] - ox, frame[1] - oy, frame[2], frame[3]
    if widget["kind"] == "tab_row":
        steps = max(1, int(_prop(first, "steps", 1)))
        for n in nodes[1:]:
            number, _, box = _name(n)[len(_name(first)) + 1:].partition("_")
            if not number.isdigit():
                continue
            k, inset = int(number) - 1, 1 if box else 0     # its box stands a point clear of the next
            a, b = (x + k * w / steps, x + (k + 1) * w / steps) if across else (y + k * h / steps, y + (k + 1) * h / steps)
            a, b = round(a) + inset, round(b) - inset
            _set(n, "frame", _placed([a, y, b - a, h] if across else [x, a, w, b - a]))
        return
    for n in nodes[1:]:
        if _name(n) == _name(first) + "_name":
            high = min(shapes[id(n)][3], h)
            _set(n, "frame", _placed([x, y, w, h] if across else [x, y + h - high, w, high]))


def _renewed(n, wid, base, own):
    """Node `n` and its children as a copy's: ids of its own (the same for the same widget, so a
    controller keeps its values over an update), and names that start with `base` with `own`."""
    n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{wid}"))
    name = _name(n)
    if base and name.startswith(base):
        _set(n, "name", own + name[len(base):])
    for c in n[5]:
        _renewed(c, wid, base, own)


def _copied(entry, widget, frame, page):
    """A copy of the nodes of one of the generator's widgets (`entry`), for `widget` of the
    document, standing at `frame` on the canvas among `page`'s (its (PAGE, id) entry). The copy
    plays what the original plays; its first node is the control."""
    _, (ox, oy), nodes = entry
    home, corner, _ = page
    made = copy.deepcopy(nodes)
    base = _name(nodes[0])
    for n in made:
        _renewed(n, widget["id"], base, f"{base}~{re.sub(r'[^0-9A-Za-z]+', '_', widget['id'])}")
    x, y, w, h = _rect(nodes[0])
    _move((home, (ox, oy), made), [x + ox, y + oy, w, h], frame, widget, to=corner)
    home[5].extend(made)
    return made


def _remove(entry):
    home, _, nodes = entry
    gone = {id(n) for n in nodes}
    home[5][:] = [c for c in home[5] if id(c) not in gone]


def _stands(widget, frame):
    """Where a widget stands, to tell whether it moved: its frame on the canvas and its "moves"."""
    return [float(v) for v in frame], (widget.get("settings") or {}).get("moves") or {}


def _plays(w):
    """What makes two widgets copies of one control: their kind and what they play."""
    return w["kind"], json.dumps(w.get("bind"), sort_keys=True)


def uncopied(w):
    """Why a widget like `w`, which the generator doesn't make, can't be drawn as a copy of one it
    makes yet, or "" when it can."""
    if w["kind"] == controller_layout.CONTAINER:
        return "a card can't be added whole yet"
    if "inputs" in (w.get("settings") or {}):
        return "a Nest control follows its output's routing: it can't be added yet"
    if any(isinstance(v, dict) for v in (w.get("bind") or {}).values()):
        return "it plays a different parameter on each tab: it can't be added yet"
    if not w.get("bind"):
        return "it plays nothing"
    return ""


def _on_tabs(page, where, ids, among):
    """The tabs, of those `among`, on which `page` shows any of the widgets `ids` (`where`:
    controller_layout.scopes). `among`: the tabs both the document's page and the generator's
    have, since an edited tab the generator dropped, or one it gained, shows nothing of the other's."""
    every = {t["id"] for t in page.get("tabs", [])}
    return set().union(*(every if where[i] == [None] else set(where[i]) for i in ids)) & among


def _plays_as(part, w):
    """Whether `part`, a widget as some tabs show it, plays what the generator's `w` does there."""
    if part["kind"] != w["kind"] or set(part.get("bind") or {}) != set(w.get("bind") or {}):
        return False
    return all(mine == theirs or isinstance(mine, dict) and isinstance(theirs, dict) and mine.items() <= theirs.items()
               for mine, theirs in ((v, w["bind"][k]) for k, v in (part.get("bind") or {}).items()))


# A PTZ camera's panel on a Nest page (scoobiekw/MagicLumenSynth#840) is a group, shown by the box
# beside it while a tab's output routes the camera's input (_routed). TouchOSC draws a group's
# controls inside its frame, and the generator keeps that frame clear of the grid's touches, so
# the group goes where its card goes, and a control moved off it gets a group of its own.

def _held(group, was, nodes):
    """The ids of the generator's widgets (`was`) read from the children of `group`."""
    return [wid for wid, (home, _, ns) in nodes.items() if home is group and ns and wid in was]


def _carried(groups, page, was, now, nodes):
    """Move each of `groups` [(a group _routed found on `page` (its (PAGE, id) entry), its box)]
    with its card, the container read from it: to where the document has that now, as big as it
    has it. Its widgets are then where the group took them, so their entries in `nodes` and their
    frames in `was` are changed to say so, for each to be placed from there."""
    _, (px, py), _ = page
    for group, box in groups:
        held = _held(group, was, nodes)
        card = next((wid for wid in held if was[wid][0]["kind"] == controller_layout.CONTAINER), None)
        if card not in now or now[card][1] == was[card][1] or not all(math.isfinite(v) for v in now[card][1]):
            continue
        (ax, ay, aw, ah), (bx, by, bw, bh) = was[card][1], now[card][1]
        (ox, oy), (_, _, gw, gh) = nodes[card][1], _rect(group)
        sx, sy = (bw / aw if aw else 1), (bh / ah if ah else 1)
        corner = round(bx - (ax - ox) * sx), round(by - (ay - oy) * sy)
        _set(group, "frame", _placed([corner[0] - px, corner[1] - py, gw * sx, gh * sy]))
        _set(box, "frame", _placed([corner[0] - px, corner[1] - py, *_rect(box)[2:]]))
        for wid in held:
            w, (x, y, width, height) = was[wid]
            nodes[wid] = (group, corner, nodes[wid][2])
            was[wid] = (w, [x + corner[0] - ox, y + corner[1] - oy, width, height])


def _apart(entry, wid, box, page):
    """Take the nodes of widget `wid` (`entry`, placed already) out of their group, one a
    Matrix's routing shows, where they don't stand inside it: into a group of their own among
    `page`'s (its (PAGE, id) entry), no bigger than they are, which a copy of `box`, the box that
    shows their group, shows for the same input."""
    group, (ox, oy), ns = entry
    _, _, width, height = _rect(group)
    x, y, w, h = _union([_rect(n) for n in ns])
    still = {id(c) for c in group[5]}
    if not all(id(n) in still for n in ns) or (0 <= x and 0 <= y and x + w <= width and y + h <= height):
        return                                      # removed, or where the group shows them
    home, (px, py), _ = page
    x, y, right, bottom = math.floor(x), math.floor(y), math.ceil(x + w), math.ceil(y + h)
    name = f"{_name(group)}_{re.sub(r'[^0-9A-Za-z]+', '_', wid)}"
    own, shows = copy.deepcopy(group[:5]) + [ns], copy.deepcopy(box)
    for n, called, size in ((own, name, (right - x, bottom - y)), (shows, name + "_routes", _rect(box)[2:])):
        n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{wid}"))      # the same each time the layout is made
        _set(n, "name", called)
        _set(n, "frame", _placed([x + ox - px, y + oy - py, *size]))
    for n in ns:
        nx, ny, nw, nh = _rect(n)
        _set(n, "frame", _placed([nx - x, ny - y, nw, nh]))
    taken = {id(n) for n in ns}
    group[5][:] = [c for c in group[5] if id(c) not in taken]
    home[5].extend([shows, own])


def arrange(root, section, palette=None, reading=None):
    """Change `root`, the generated layout's tree (touchosc_wire.tree's), to show Layout document
    `section` (a patch's "controller_layout", as stored; None for a patch without one). `palette`:
    the colours the layout was generated in. Returns notes, [text], of what the document has that
    the tree can't show yet. Raises controller_layout.LayoutDocumentError for a section that isn't
    a Layout document. A section with nothing edited changes nothing, and reads nothing unless
    `reading` is given: a dict, filled for the builder (layout_builder.py) with "fresh", the
    document the generator makes; "doc", the patch's drawn in full (controller_layout.drawn); and
    "nodes", {widget id: the ids of its nodes in the tree, its control first}.
    A widget the generator doesn't make is drawn as a copy of the generator's widget of its kind
    that plays the same (of any page), where it makes one."""
    if reading is None and not controller_layout.edited(section):
        return []
    doc = controller_layout.check(section) if section is not None else None
    nodes = {}
    fresh = from_tree(root, palette, nodes)
    made = {p["source"]: p for p in fresh["pages"]}
    drawn = controller_layout.drawn(doc, fresh) if doc is not None else fresh
    ids = {wid: [n[0] for n in ns] for wid, (_, _, ns) in nodes.items() if ns}
    if reading is not None:
        reading.update(fresh=fresh, doc=drawn, nodes=ids)
    if doc is None or not controller_layout.editable(doc):
        return []
    alike = {}                                      # the generator's widget for each control, to copy
    for p in fresh["pages"]:
        for w, _ in controller_layout.placed(p):
            if w.get("bind") and w["kind"] != controller_layout.CONTAINER and not uncopied(w):
                alike.setdefault(_plays(w), w["id"])
    notes = []
    for page in drawn["pages"]:
        theirs = made.get(page.get("source"))
        if theirs is None:
            notes.append(f'page "{page["id"]}" is not one the generator makes')
            continue
        if not controller_layout.edited({"pages": [page]}):
            continue
        was = {w["id"]: (w, frame) for w, frame in controller_layout.placed(theirs)}
        now = {w["id"]: (w, frame) for w, frame in controller_layout.placed(page)}
        for wid, (w, frame) in now.items():
            if wid.rstrip("~") in was:
                ids[wid] = ids[wid.rstrip("~")]
                continue
            like = None if uncopied(w) or w.get("tabs") else alike.get(_plays(w))
            if like is None:
                notes.append(f'"{wid}" on page "{page["id"]}" is not one the generator makes')
                continue
            home, corner, _ = nodes[(PAGE, theirs["id"])]
            copies = _copied(nodes[like], w, frame, (home, corner, []))
            _turned((home, corner, copies), w, frame, {id(c): _rect(n) for c, n in zip(copies, nodes[like][2])})
            ids[wid] = [n[0] for n in copies]
        shown, showed = controller_layout.scopes(page), controller_layout.scopes(theirs)
        both = {t["id"] for t in page.get("tabs", [])} & {t["id"] for t in theirs.get("tabs", [])}
        here = nodes[(PAGE, theirs["id"])]
        routed = []                                 # a PTZ camera's panels
        for n, group, box in _routed(here[0][5]):
            held = _held(group, was, nodes)
            if any(i.rstrip("~") in held for i in now):
                routed.append((group, box))
                continue
            for wid in held:                        # none of it here: a page edited before the panel was read (#840)
                del was[wid]
            notes.append(f'the PTZ camera\'s panel for input {n} on page "{page["id"]}" is not in the page\'s layout: '
                         "it is as the generator made it until the page is regenerated")
        _carried(routed, here, was, now, nodes)
        for wid, (w, frame) in was.items():
            # the widget, and the "~" parts a tab keeps of it when its tabs aren't edited together
            # (controller_layout.mark_edited): the tree has one control for them all
            parts = [i for i in now if i.rstrip("~") == wid]
            if not parts:
                _remove(nodes[wid])
                continue
            mine = now[parts[0]]
            if _on_tabs(page, shown, parts, both) != _on_tabs(theirs, showed, [wid], both) or any(_stands(*now[i]) != _stands(*mine) for i in parts):
                notes.append(f'"{wid}" on page "{page["id"]}" differs between the tabs that share it')
                continue
            if not all(_plays_as(now[i][0], w) for i in parts):
                notes.append(f'"{wid}" on page "{page["id"]}" plays something else than the generator\'s')
            if not all(math.isfinite(v) for v in mine[1]):
                continue
            shapes = {id(n): _rect(n) for n in nodes[wid][2]}
            if _stands(*mine) != _stands(w, frame):
                _move(nodes[wid], frame, mine[1], mine[0])
            _turned(nodes[wid], mine[0], mine[1], shapes)
        for group, box in routed:
            for wid in _held(group, was, nodes):
                _apart(nodes[wid], wid, box, here)
    return notes
