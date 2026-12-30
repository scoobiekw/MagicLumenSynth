"""The Layout document and the generated layout's tree (scoobiekw/MagicLumenSynth#688): the web
controller and TouchOSC draw the tree touchosc_export generates (served_layout.py). `from_tree`
reads that tree into a Layout document (controller_layout.py: every page generated, its widgets
written out), and `arrange` changes the tree to show what a patch's "controller_layout" has
edited, so an edit shows on both controllers.

Each widget of the document was read from nodes of the generated tree (from_tree says which), and
keeps their behaviour: their scripts, tags and messages are the generator's still. What the
document decides is where a widget stands, how big it is, and whether it is there:

- a widget moved or resized has its nodes moved and scaled with it (its name, ring and box too; a
  Source panel control's place for each routed input, its "moves"; a PTZ camera's panel there goes with
  its card, and a control moved off that card gets a group of its own, shown for the same input);
- a widget of the generator's that an edited tab or page no longer has is taken out;
- a widget the generator doesn't make is a copy of the nodes of the generator's widget of its kind
  that plays the same, where it makes one (the builder's Add), else a control made for it;
- a widget bound to something else than the generator's, or with a setting its control can't be
  given, has its control made again (layout_controls.Maker), one bound to nothing the patch has a
  grey box; its label and its colour are written on the nodes it has;
- a group of controls several tabs share is copied for those of them that show it differently, and
  the tab row shows each tab its own (`_units`);
- everything generated is as the generator made it, and a patch with no edit is not touched at all.

What it can't show yet is returned as notes, and the layout is the generator's there: a widget
that is on every tab of Perform (its strip) and stands differently on some of them.

`exported` is the .tosc file File > Export writes: the generated layout arranged the same way, so
a tablet that loads the file shows what the served layout shows (scoobiekw/MagicLumenSynth#838).
"""
import copy
import json
import logging
import math
import re
import uuid

from . import controller_layout
from . import layout_controls
from . import touchosc_export
from . import touchosc_palette
from . import touchosc_wire

log = logging.getLogger(__name__)

PAGE = "page"                           # from_tree's nodes: (PAGE, a page's id) is where its widgets are children
GOES = "goes"                           # and (GOES, a page's id), where the top bar's tiles find it: (["go"], None, []), one per tab of a Source panel
GROUPS = "groups"                       # and (GROUPS, a page's id), the groups its tabs show: ([(group, its corner, its tabs in order)], None, [])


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


def _wheel_of(nodes):
    """The wheel among `nodes`, those drawn with a fader; None for none."""
    return next((n for n in nodes if touchosc_export.WHEEL_SCRIPT in (_prop(n, "script") or "")), None)


def _nudgers(nodes):
    """What plays the fader `nodes` starts with in its place, where the generator made it a wheel or
    a zoom rocker: ([the wheel, or the rocker's buttons], [the buttons' signs])."""
    if not nodes:
        return [], []
    base = _name(nodes[0])
    played = [n for n in nodes if _name(n) in (base + "_wheel", base + "_up", base + "_down")
              and any(s in (_prop(n, "script") or "") for s in (touchosc_export.WHEEL_SCRIPT, touchosc_export.ROCKER_SCRIPT))]
    signs = {_name(n) + "_label" for n in played}
    return played, [n for n in nodes if _name(n) in signs]


def _ids(nodes):
    """The ids of a widget's `nodes`, the controls played first: a wheel or a rocker's buttons, then the fader they nudge."""
    first = _nudgers(nodes)[0]
    return [n[0] for n in first + [n for n in nodes if not any(n is m for m in first)]]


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
    """[(Matrix input, the group shown while a Source panel's tab's output routes it, the box that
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
        """A widget's id. A float's says "fader" whichever of those kinds it is: one the generator
        now makes a wheel (#865) is still the widget an edited page has."""
        base = f"{self.page_id}/{'fader' if kind in controller_layout.FLOATS else kind}/{key}"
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
        base = _name(n).removesuffix(e.SWATCH)      # a colour's button is named after its pad, its name's label after that too
        named = next((d for d in decor if _name(d) in (_name(n) + "_label", base + "_name")), None)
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
                if named is not None and _name(named).endswith("_name"):     # a dropdown's label (rule 9): made so again
                    settings["popout"] = True
            else:
                w["kind"] = "choice"
                choices = words[3:] if kind == "inputs" else words[2:]
                settings = {"labels": "names" if kind == "grid" else kind, "choices": choices}
                if kind == "inputs":
                    settings = {"labels": kind, "steps": int(_prop(n, "steps"))}
                if not _across(n):                  # its steps down it: a column
                    settings["columns"] = 1
                elif kind == "grid":
                    settings["columns"] = len(choices)
                if _name(n).endswith("_preview"):
                    settings["preview"] = True
        elif type_ == "XY" and e.COLOUR_PAD_SCRIPT in script or script == e.SWATCH_SCRIPT:
            if script == e.SWATCH_SCRIPT:           # one button: its pad is in the panel it opens
                words = _words(next(c for d in decor if _name(d) == base + e.PICKS for c in d[5] if _name(c) == base))
                settings = {"picker": True, "popout": True}
            addresses = next(x[len("colour:"):].split("|") for x in words if x.startswith("colour:"))
            key = next(a for a in addresses if a != "-")
            w.update(kind="colour_pad", bind={"address": self.per_tab(addresses, tabs)}, colour={"role": "tab"})
            if any(e.SATURATION_SCRIPT == _prop(d, "script") for d in decor):
                settings["picker"] = True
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
            rocker = next((_words(d) for d in decor if e.ROCKER_SCRIPT in (_prop(d, "script") or "")), None)
            if rocker:                              # a fader made a zoom rocker: its buttons' step and repeat
                w["kind"], settings = "zoom_rocker", {"step": abs(float(rocker[2])), "repeat": float(rocker[3]) / 1000}
            wheel = _wheel_of(decor)
            if wheel is not None:                   # a fader made a wheel: the wheel's own direction, sensitivity and reset
                w["kind"], settings = "wheel", {"sensitivity": float(_words(wheel)[2])}
                settings.update({"orientation": "horizontal"} if _across(wheel) else {})
                settings.update({"double_tap": "reset"} if _words(wheel)[3] == "1" else {})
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
            # the first of a Matrix output's row drawn as a button for each input it offers (`read`): the choice
            # it is drawn as with no Filter on it, for which input is offered or held is the Matrix's to say
            key = words[0]
            w.update(kind="choice", bind={"address": key}, settings={"labels": "inputs", "steps": 1})
        elif type_ == "BUTTON" and script == e.TIMING_SCRIPT and tag.endswith(e.PICKS):   # a picker: its panel's lines
            lines = [_words(r) for r in next(d for d in decor if _name(d) == tag)[5] if _TYPES[r[1]] == "RADIO"]
            addresses = lines[0][1].split("|")              # one per tab on a shared page
            key = next(_param(a) for a in addresses if a != "-")
            w.update(kind="choice", bind={"address": self.per_tab(addresses, tabs)},
                     settings={"labels": "names", "choices": [c for words in lines for c in words[2:]], "popout": True})
        elif type_ == "BUTTON" and script == e.TIMING_SCRIPT:       # its panel is the renderers' and isn't read
            w.update(kind="popout", settings={"panel": _name(n)})
            key = _name(n)
        elif type_ == "BUTTON":
            values = self.targets(n, tabs)
            if not values:
                return None
            key = next(_param(a) for a in values[0] if a not in (None, "-"))
            w["kind"], w["bind"] = "button", {"address": self.per_tab(values[0], tabs)}
            settings["mode"] = "momentary" if _prop(n, "buttonType") == 0 else "toggle"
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
        """The widget of a Source panel's control, which plays whatever its tab's Matrix output routes:
        a place of the grid or the Re-entries' row (a crosspoint), or one of the routed input's
        Performance marks (a fader, an XY pad), or camera presets, or the button of the popout with
        the rest of them (its panels are the renderers' and aren't read). Those show for the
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
        elif script == e.POPOUT_SCRIPT:
            kind, key, settings = "popout", "more", {"inputs": [int(line.split()[0]) for line in lines[2:]]}
            w.update(kind=kind, bind={"matrix": "{matrix}", "output": "{output}"}, settings=settings)
            return self.made(w, key, self.tabs)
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
            if home is group and tabs:
                self.nodes.setdefault((GROUPS, self.page_id), ([], None, []))[0].append((home, at, list(tabs)))
        script_of = {id(n): _prop(n, "script") or "" for n in nodes}
        nest = (e.NEST_BUTTON_SCRIPT, e.NEST_FADER_SCRIPT, e.PRESET_SCRIPT, e.POPOUT_SCRIPT)
        beside = {}                                 # a fader's name -> the controls a swapped kind stands beside it (_as_kind)
        for n in nodes:
            if e.ROCKER_SCRIPT in script_of[id(n)] or e.WHEEL_SCRIPT in script_of[id(n)]:
                beside.setdefault(_words(n)[1], []).append(n)
            elif script_of[id(n)] in (e.SATURATION_SCRIPT, e.SAVED_COLOUR_SCRIPT):       # a colour picker's, called after its pad
                beside.setdefault(re.sub(r"_(sat|colour\d)$", "", _name(n)), []).append(n)
        pickers = {_name(n).removesuffix("_picker"): _name(n) for n in nodes if script_of[id(n)] == e.TIMING_SCRIPT
                   and (_prop(n, "tag") or "").endswith(e.PICKS)}         # a choice's name -> its picker's button,
        pickers |= {_name(n).removesuffix(e.SWATCH): _name(n) for n in nodes if script_of[id(n)] == e.SWATCH_SCRIPT}     # a colour's
        made = {id(n) for more in beside.values() for n in more}
        played = [n for n in nodes if _TYPES[n[1]] in ("FADER", "XY", "RADIO", "BUTTON") and id(n) not in made]
        lines = {}                                  # a grid's lines after its first: one choice
        for n in played:
            base, _, line = _name(n).rpartition("_line")
            if _TYPES[n[1]] == "RADIO" and line.isdigit() and any(_name(m) == base for m in played):
                lines.setdefault(base, []).append(n)
        rows = {}                                   # a Matrix output's row drawn as buttons, by its name -> them: one choice
        for n in played:
            if script_of[id(n)] == e.CROSSPOINT_SCRIPT:
                rows.setdefault(_called(n), []).append(n)
        merged = {id(n) for more in (*lines.values(), *(row[1:] for row in rows.values())) for n in more}
        names = sorted({*(_name(n) for n in played), *rows}, key=len, reverse=True)

        def owner(n):                               # the control a label, ring or box is drawn with
            own = next((c for c in names if _name(n).startswith(c + "_")), None)
            return own or next((b for c, b in pickers.items() if _name(n) in (c + "_name", c + "_picked", c + "_opens", c + e.PICKS)), None)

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
            if _name(n) in beside:
                frame = _union([frame] + [_frame(m, ox, oy) for m in beside[_name(n)]])
            row = rows.get(_called(n), []) if script_of[id(n)] == e.CROSSPOINT_SCRIPT else []
            if row:                                 # each button stands 2 clear of the next: the row, over its last's gap too
                x, y, width, height = _union([_frame(m, ox, oy) for m in row])
                frame = [x, y, width + 2, height]
            w = self.control(n, frame, tabs, decor.get(_name(n), []))
            if w is not None and row:
                w["settings"]["steps"] = len(row)
                out.append(self.keep(w, home, at, [*row, *(d for m in row for d in decor.get(_name(m), [])), *decor.get(_called(n), [])]))
            elif w is not None:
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


COLOURS = "colours:inputs"             # the Colours page's source


def from_tree(root, palette=None, nodes=None):
    """The Layout document of a generated layout: `root`, touchosc_wire.tree of the XML
    touchosc_export.xml_for_patch made (with `palette`, as it was given). Every page is generated
    and has its widgets and tabs written out (`stored` leaves stubs): Perform, one page with a tab
    for each of its tab row's; the Source panel, one page with a tab for each output, each place of
    its grid, each Re-entry and each mark a widget of its own that plays what its tab's output
    routes, and a PTZ camera's panel there the widgets its Setup page has, each showing for the
    camera's input; each Router page and each of Setup's pages. A module's card is a container holding its
    controls; a control on a page several tabs share binds an address for each.
    What only TouchOSC needs (scripts, tags, rings, hatches) is the renderers' and isn't read.
    `nodes`, a dict, is filled with what each widget was read from, {widget id: (the group its
    nodes are children of, that group's corner on the canvas, [its nodes, the control first])},
    for arrange to move them by, {(PAGE, page id): (the group a widget added to that page
    goes in, its corner, [])}, and {(GROUPS, page id): ...} of a page with tabs."""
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
    subpages = {_name(n): n for n in perform[5] if _TYPES[n[1]] == "GROUP" and _name(n) != f"{touchosc_export.TIMING}_panel"}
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
    goes = {"perform": [go]}

    def add(group, origin, menu, title, colour, source, targets, at):
        """A page of its own: `targets` [(tab text, colour)] when several tabs share it."""
        instance = first_instance(group)
        nest = any((_prop(n, "script") or "").startswith(touchosc_export.NEST_BUTTON_SCRIPT) for n in group[5])
        source = f"{'nest' if nest else source}:{instance or title.lower()}"
        if menu == "inputs" and not nest:           # the Colours page: one whatever feeds the Source panels
            source = COLOURS
        page = {"id": source, "title": "Source panel" if nest else title, "menu": menu,
                "colour": _role(colour, palette, other_order), "ownership": controller_layout.GENERATED, "source": source}
        while any(p["id"] == page["id"] for p in doc["pages"]):     # a second page of one module's (its controls over two)
            page["id"] += "+"
        if source == COLOURS:                       # a second Colours page is found by its own
            page["source"] = page["id"]
        tab_ids = []
        if len(targets) > 1 or nest:                # a Source panel's widgets play its tab's output, had it one tab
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
        goes[page["id"]] = at

    # Inputs ▾ and Routing ▾: the master row's pages but Perform and Setup, a page once for all its tabs
    seen = []
    for k, (name, _, count, colour) in enumerate(master):
        if name in ("perform", "setup") or name in seen or str(k) not in tiles:
            continue
        seen.append(name)
        at = [str(j) for j, (p, _, _, _) in enumerate(master) if p == name and str(j) in tiles]
        targets = [(tiles[go][2], master[int(go)][3]) for go in at]
        add(kids[name], (0, 0), tiles[str(k)][0], tiles[str(k)][2], colour, "routing", targets, at)
    # Setup ▾: each of Setup's pages
    setup = kids.get("setup")
    if setup is not None:
        groups = {_name(n): n for n in setup[5] if _TYPES[n[1]] == "GROUP"}
        row = next(n for n in setup[5] if _TYPES[n[1]] == "RADIO")
        for j, (name, _, _, colour) in enumerate(_steps_of(row)):
            go, tile = next(((go, v) for go, v in tiles.items() if go.endswith(f":{_name(row)}:{j}")), (None, None))
            if tile is not None and name in groups:
                add(groups[name], _frame(setup)[:2], "setup", tile[2], colour, "setup", [], [go])
    if nodes is not None:
        nodes.update({(GOES, pid): (at, None, []) for pid, at in goes.items()})
    return doc


class Read:
    """What from_tree read of a generated tree, kept to be used again on another copy of that tree
    (touchosc_wire.copied) as generated: `fresh`, the document, which nothing changes, and where
    each widget's nodes are, by their places in the tree."""

    def __init__(self, root, palette=None):
        nodes = {}
        self.fresh = from_tree(root, palette, nodes)
        at = {id(n): k for k, n in enumerate(_every(root))}
        self.places = _with(nodes, lambda n: at[id(n)])

    def nodes(self, root):
        """from_tree's `nodes` for `root`, a copy of the tree read."""
        return _with(self.places, list(_every(root)).__getitem__)


def _with(nodes, of):
    """from_tree's `nodes` with `of(node)` in each node's place."""
    out = {}
    for key, (group, corner, ns) in nodes.items():
        kind = key[0] if isinstance(key, tuple) else None
        if kind == GROUPS:
            group = [(of(g), at, list(tabs)) for g, at, tabs in group]
        elif kind != GOES:                          # where the bar finds a page: no node
            group = of(group)
        out[key] = group, corner, [of(n) for n in ns]
    return out


def _every(n):
    yield n
    for c in n[5]:
        yield from _every(c)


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
    if follows:                                     # a Source panel control: it stands where its tag says for each input
        x, y, w, h = _rect(first)
        was = [x + ox, y + oy, w, h]
    sx, sy = (now[2] / was[2] if was[2] else 1), (now[3] / was[3] if was[3] else 1)
    for n in nodes:
        x, y, w, h = _rect(n)
        _set(n, "frame", _placed([now[0] + (x + ox - was[0]) * sx - tx, now[1] + (y + oy - was[1]) * sy - ty, w * sx, h * sy]))
        if _name(n).endswith("_card_hatch") and (sx, sy) != (1, 1):         # its rows with it (touchosc_export._hatch)
            for row in n[5]:
                x, y, w, h = _rect(row)
                _set(row, "frame", _placed([x * sx, y * sy, w * sx, h * sy]))
                text, steps = _label_text(row), int(w * sx // touchosc_export.HATCH_PITCH) + 2
                for v in row[3]:
                    if v[0] == "text":
                        v[3] = v[4] = ("/ " * (steps + 1))[0 if text.startswith("/") else 1:][:2 * steps]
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


def _lies(widget, frame):
    """Whether `widget`, standing at `frame`, lies across: as its settings say (a fader's, a wheel's, a tab row's), a zoom rocker by its shape."""
    if widget["kind"] == "zoom_rocker":
        return frame[2] > frame[3]
    usual = "horizontal" if widget["kind"] == "tab_row" else "vertical"
    return (widget.get("settings") or {}).get("orientation", usual) == "horizontal"


def _turned(entry, widget, frame, shapes):
    """Turn the nodes of one widget (`entry`, moved to `frame` on the canvas already) to the
    direction `widget` has, where that isn't the generator's. A fader's name lies on it (across:
    over it all, as the crossfader's; standing: in its foot, as high as it was made); a tab row's
    steps, each its text and its colour's box, go down it or along it. `shapes`: {id(node): its
    frame as the generator made it}."""
    _, (ox, oy), nodes = entry
    first = nodes[0]
    if widget["kind"] not in ("tab_row", *controller_layout.FLOATS) or _TYPES[first[1]] not in ("FADER", "RADIO"):
        return
    across = _lies(widget, frame)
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


NAME_OVER = 20                          # how high a grid's name stands over it (the generator's HEAD_H)


def _formed(entry, widget, frame, shapes):
    """Draw the nodes of one choice (`entry`, moved to `frame` on the canvas already) as the row
    or the grid `widget` is, where that isn't the generator's: its lines' rows (the first, then
    <row>_line2, ..., made or taken away as its lines need), each with its steps of the choices,
    and each step's name on its step. A column (`columns` 1) is one row turned: its steps, and
    their names, down it. Its own name keeps its size: over a grid or a column, left of a row
    where there is room. `shapes`: {id(node): its frame as the generator made it}. A choice
    whose steps aren't names (a Router's inputs, as many as it offers) is a row or a column,
    its steps' names (<row>_1, ...) along it or down it: its script spreads them so again when
    the inputs' count comes."""
    home, (ox, oy), nodes = entry
    first = nodes[0]
    rows = [n for n in nodes if _TYPES[n[1]] == "RADIO"]
    tags = [_words(n) for n in rows]
    if widget["kind"] != "choice" or tags[0][0] not in ("names", "grid", "inputs"):
        return
    column = (widget.get("settings") or {}).get("columns") == 1
    x, y, w, h = frame[0] - ox, frame[1] - oy, frame[2], frame[3]
    if tags[0][0] == "inputs":
        if column == _across(first):
            steps = max(1, int(_prop(first, "steps", 1)))
            _set(first, "orientation", 0 if column else 1)
            for n in nodes[1:]:
                number = _name(n)[len(_name(first)) + 1:]
                if number.isdigit():
                    k = min(int(number), steps) - 1         # those past its steps: hidden, on the last
                    _set(n, "frame", _placed([x, y + k * h / steps, w, h / steps] if column else [x + k * w / steps, y, w / steps, h]))
        return
    choices, told = [c for words in tags for c in words[2:]], (widget.get("settings") or {}).get("choices")
    if touchosc_export.OFF in choices and isinstance(told, list) and touchosc_export.OFF not in told:
        choices.remove(touchosc_export.OFF)         # a copy of a row with it, for a grid whose Off is a button (_offs)
        off = {id(n) for n in nodes[1:] if _name(n) in [f"{_name(row)}_{touchosc_export.OFF}" for row in rows]}
        home[5][:], nodes[:] = [n for n in home[5] if id(n) not in off], [n for n in nodes if id(n) not in off]
    wanted = [len(choices)] if column else controller_layout.lines(len(choices), (widget.get("settings") or {}).get("columns"))
    tagged = len(wanted) > 1 or (len(rows) == 1 and tags[0][0] == "grid")      # one line that shows no step for a choice it
    if wanted == [len(words) - 2 for words in tags] and (tags[0][0] == "grid") == tagged and column != _across(first):     # lacks
        return                                      # (an FX return's four blends) stays so
    labels = {(_name(n), c): m for n, words in zip(rows, tags) for c in words[2:]
              for m in nodes if _name(m) == f"{_name(n)}_{c}"}          # each step's name, by its line and choice
    line_of = {c: _name(n) for n, words in zip(rows, tags) for c in words[2:]}
    gap, grid, base = controller_layout.GRID_GAP, len(wanted) > 1, _name(first)
    pitch, across = (h + gap) / len(wanted), max(wanted[:-1] or wanted)
    at = next(k for k, n in enumerate(home[5]) if n is first)
    done, script = 0, _prop(first, "script").replace(touchosc_export.SPARE_SCRIPT, "")
    for k, count in enumerate(wanted):
        part = choices[done:done + count]
        done += count
        name = base if k == 0 else f"{base}_line{k + 1}"
        if k < len(rows):
            row = rows[k]
        else:                                       # a line more: the first's copy, with an id that is the same each time
            row = copy.deepcopy(first)
            row[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{first[0]}|line{k + 1}"))
            home[5].insert(at + k, row)
            nodes.insert(k, row)
        top, bottom = round(y + k * pitch), round(y + (k + 1) * pitch) - gap
        cells = 2 if grid and count == 1 else count         # a lone last choice: an empty cell after it (SPARE_SCRIPT)
        width = w * min(cells, across) / across
        for key, value in (("name", name), ("frame", _placed([x, top, width, bottom - top])), ("steps", cells),
                           ("script", script + (touchosc_export.SPARE_SCRIPT if cells > count else "")),
                           ("orientation", 0 if column else 1),
                           ("tag", " ".join(["grid" if tagged else "names", tags[0][1], *part]))):
            _set(row, key, value)
        for v in row[3]:                            # a grid's line shows none till the host says which line has it
            if v[0] == "x":
                v[3] = v[4] = "-1" if tagged else "0"
        for i, c in enumerate(part):
            label = labels.get((line_of[c], c))
            if label is not None:
                _set(label, "name", f"{name}_{c}")
                high = (bottom - top) / cells
                _set(label, "frame", _placed([x, top + i * high, width, high] if column else [x + i * width / cells, top, width / cells, bottom - top]))
    for row in rows[len(wanted):]:                  # a line too many
        home[5][:] = [n for n in home[5] if n is not row]
        nodes[:] = [n for n in nodes if n is not row]
    own = next((n for n in nodes if _name(n) == base + "_name"), None)
    if own is not None:
        _, _, wide, high = shapes[id(own)]
        beside = not grid and not column and x - wide - gap >= 0
        _set(own, "frame", _placed([x - wide - 3 * gap, y, wide, h] if beside else [x, y - NAME_OVER, min(wide, w), NAME_OVER]))


def _setting(widget, key):
    """A widget's setting that is a number: its own, or its kind's as it is made where it has none or it isn't one."""
    v = (widget.get("settings") or {}).get(key)
    return float(v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else controller_layout.MADE[widget["kind"]][key])


def _as_fader(entry):
    """Put a control the generator makes a zoom rocker (a PTZ camera's zoom) or a wheel back to a fader
    over the whole of its frame, as it makes any other, for `entry` to be made what the document has."""
    home, _, nodes = entry
    played, signs = _nudgers(nodes)
    if not played:
        return
    gone = {id(n) for n in played + signs}
    nodes[:] = [n for n in nodes if id(n) not in gone]
    home[5][:] = [n for n in home[5] if id(n) not in gone]
    fader = nodes[0]
    _set(fader, "frame", _placed(_union([_rect(n) for n in (fader, *played)])))
    for key in ("interactive", "cursor", "grid", "outline"):
        _set(fader, key, True)


def _as_kind(entry, was, widget, frame):
    """Make the nodes of one widget (`entry`: the generator's of kind `was`, standing at `frame`
    on the canvas and turned already) those of the kind `widget` is now, where that is another.
    Returns why it can't, or "". A wheel, or a zoom rocker's two buttons: made beside the
    generator's own fader, which they nudge; that fader, never touched now, sends the value and
    shows it, a bar along their side."""
    home, (ox, oy), nodes = entry
    kind, first = widget["kind"], nodes[0]
    if kind == was:
        return ""
    if was != "fader" or kind not in ("wheel", "zoom_rocker"):
        return f"a {was.replace('_', ' ')} as a {kind.replace('_', ' ')} can't be shown yet"
    x, y, w, h = frame[0] - ox, frame[1] - oy, frame[2], frame[3]
    lying = _lies(widget, frame)
    bar, room = touchosc_export.wheel_frames((x, y, w, h), lying)
    for key, value in (("frame", _placed(bar)), ("orientation", 1 if lying else 0), ("interactive", False), ("cursor", False),
                       ("grid", False), ("outline", False)):
        _set(first, key, value)
    room, colour, shown = [int(round(v)) for v in room], tuple(_prop(first, "color")[:3]), _prop(first, "visible")
    at = next(k for k, n in enumerate(home[5]) if n is first)
    if kind == "wheel":
        resets = (widget.get("settings") or {}).get("double_tap") == "reset"
        made = [touchosc_wire.node_of(touchosc_export.wheel(_name(first), room, colour, _setting(widget, "sensitivity"), lying, resets, shown))]
        nodes[:0] = made                            # the widget's control first: the wheel, then the fader
    else:
        made = [touchosc_wire.node_of(xml) for xml in touchosc_export.rocker(
            _name(first), room, colour, _setting(widget, "step"), max(0.0, _setting(widget, "repeat")), lying, shown)]
        nodes[:0] = [made[0], made[2]]              # its controls first: up, down, then the fader
        nodes[3:3] = [made[1], made[3]]
    if first[0] != touchosc_export.ident(_name(first)):     # a copy's: named as its original's on a copied page, so ids from its fader's
        for n in made:
            n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{first[0]}|{_name(n)}"))
    home[5][at + 1:at + 1] = made                   # over the fader, under its name
    return ""


def _renewed(n, wid, base, own):
    """Node `n` and its children as a copy's: ids of its own (the same for the same widget, so a
    controller keeps its values over an update), and names that start with `base` with `own`."""
    n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{wid}"))
    name = _name(n)
    if base and name.startswith(base):
        _set(n, "name", own + name[len(base):])
    for c in n[5]:
        _renewed(c, wid, base, own)


def _own(base, wid):
    """The name of the copy, for the widget `wid`, of the control named `base`."""
    return f"{base}~{re.sub(r'[^0-9A-Za-z]+', '_', wid)}"


def _copied(entry, widget, frame, page, key, named=None):
    """A copy of the nodes of one of the generator's widgets (`entry`), for `widget` of the
    document, standing at `frame` on the canvas among `page`'s (its (PAGE, id) entry). The copy
    plays what the original plays; its first node is the control. `named`: (the start of its
    nodes' names, what the copy's have there), where that isn't the control's name with the
    widget's id (a card's: `_card_named`). `key`: what its nodes' ids are made from."""
    _, (ox, oy), nodes = entry
    home, corner, _ = page
    made = copy.deepcopy(nodes)
    base, own = named or (_name(nodes[0]), _own(_name(nodes[0]), widget["id"]))
    for n in made:
        _renewed(n, key, base, own)
    rows = [_rect(n) for n in nodes if _TYPES[n[1]] == "RADIO" and _words(n)[:1] == ["grid"]]
    if touchosc_export.COLOUR_PAD_SCRIPT in (_prop(nodes[0], "script") or ""):
        rows = [_rect(n) for n in nodes if _TYPES[n[1]] != "LABEL"]
    x, y, w, h = _union(rows) if rows else _rect(nodes[0])          # a grid's frame is all its lines', a colour picker's all its parts'
    _move((home, (ox, oy), made), [x + ox, y + oy, w, h], frame, widget, to=corner)
    home[5].extend(made)
    return made


def _bypasses(group):
    """Have each card in `group`, and the groups in it, be called after the Bypass on it
    (<its Bypass>_card: BYPASS_SCRIPT finds the card so, and dims it): on a tab drawn in a group of its
    own a card is a copy of one tab's, and its Bypass of another's."""
    kids = {_name(n) for n in group[5]}
    for n in group[5]:
        _bypasses(n)
        if (_TYPES[n[1]] != "BUTTON" or touchosc_export.BYPASS_SCRIPT not in (_prop(n, "script") or "")
                or _words(n)[:1] == [touchosc_export.OFF] or _name(n) + "_card" in kids):
            continue
        card = next((_name(m) for m in group[5] if _TYPES[m[1]] == "BOX" and _name(m).endswith("_card")
                     and _name(m).removesuffix("_card") not in kids and _inside(_rect(n), _rect(m))), None)
        for m in group[5] if card is not None else ():
            if _name(m) == card or _name(m).startswith(card + "_"):         # its edge, its shade and its hatch
                _set(m, "name", _name(n) + "_card" + _name(m)[len(card):])
        kids = {_name(m) for m in group[5]}


def _offs(group):
    """Have each Off button in `group`, and the groups in it, find its grid or dropdown (OFF_SCRIPT,
    by its name: <row>_bypass, and the button's tag): a copy, or one made, is called after its own
    widget, so it joins the one beside it that plays the same and has no "off" of its own."""
    kids = {_name(n): n for n in group[5]}

    def joins(address, button):                     # the row's name, with no Bypass but `button`
        def free(name):
            return kids.get(name + "_bypass", button) is button
        for name, m in kids.items():
            if (_TYPES[m[1]] == "RADIO" and _words(m)[:2] == ["grid", address] and not re.search(r"_line\d+$", name)
                    and free(name)):
                return name
            if name.endswith("_picked") and (_prop(m, "script") or "") == touchosc_export.PICKED_SCRIPT:
                addresses, *choices = (_prop(m, "tag") or "").split("\n")
                base = name.removesuffix("_picked")
                if (addresses == address and free(base)
                        and not any(line.startswith(touchosc_export.OFF + "=") for line in choices)):
                    return base
        return None
    for n in group[5]:
        _offs(n)
        words = _words(n) if _TYPES[n[1]] == "BUTTON" else []
        if words[:1] != [touchosc_export.OFF] or len(words) < 3 or words[2] in kids or words[2] + "_picker" in kids:
            continue
        row = joins(words[1], n)
        if row is None:
            continue
        was, now = _name(n), row + "_bypass"
        for m in group[5]:                          # with its label, and its card's shade and hatch
            if _name(m) == was or _name(m).startswith(was + "_"):
                _set(m, "name", now + _name(m)[len(was):])
        _set(n, "tag", " ".join([*words[:2], row, *words[3:]]))
        kids = {_name(m): m for m in group[5]}
    for n in list(group[5]):                        # a dropdown moved: its shade and hatch go with it
        words = _words(n) if _TYPES[n[1]] == "BUTTON" else []
        if words[:1] == [touchosc_export.OFF] and len(words) > 2 and words[2] + "_picker" in kids:
            _shade_over(group, kids, _name(n) + "_card", kids[words[2] + "_picker"], kids.get(words[2] + "_picked"))


def _shade_over(group, kids, card, button, text):
    """Stand the shade and hatch of a dropdown's Bypass (`card`_shade, `card`_hatch) over the
    dropdown's `button`, where that was moved or made another size, the hatch clear of its `text`."""
    shade, hatch, frame = kids.get(card + "_shade"), kids.get(card + "_hatch"), _frame(button)
    if shade is None or hatch is None or _frame(shade) == frame:
        return
    lines = []
    if text is not None:
        x, y, w, h = _frame(text)
        tall = min(h, round(1.2 * int(_prop(text, "textSize", 14))))
        lines = [(x, y + (h - tall) // 2, w, tall)]
    made = touchosc_wire.node_of(touchosc_export._hatch(_name(hatch), frame, lines=lines))
    made[0] = hatch[0]
    for k, row in enumerate(made[5]):
        row[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{hatch[0]}|{k}"))
    _set(shade, "frame", list(frame))
    group[5][:] = [c for c in group[5] if c is not shade and c is not hatch]
    at = next(k for k, c in enumerate(group[5]) if c is button) + 1        # over the button, under its text
    group[5][at:at] = [shade, made]


def _card_named(card, entry, inside, nodes):
    """How the copy of a card's nodes (`entry`) is named for the added card `card`: after the copy
    of the control the card is named for, as the generator's is (<its Bypass>_card: BYPASS_SCRIPT
    finds its card so, and dims it). `inside`: [(a widget on it, the generator's it is a copy of)].
    None where the card has that control no more."""
    name = _name(entry[2][0])
    for inner, like in inside:
        first = nodes[like][2][0] if like in nodes and nodes[like][2] else None
        if first is not None and _name(first) + "_card" == name:
            return _name(first), _own(_name(first), inner["id"])
    return None


def _remove(entry):
    home, _, nodes = entry
    gone = {id(n) for n in nodes}
    home[5][:] = [c for c in home[5] if id(c) not in gone]


def _stands(widget, frame):
    """Where a widget stands, to tell whether it moved: its frame on the canvas and its "moves"."""
    return [float(v) for v in frame], (widget.get("settings") or {}).get("moves") or {}


def _plays(w):
    """What makes two widgets copies of one control: what they play, and their kind, or that it
    plays a float (the builder swaps those kinds for one another)."""
    if w["kind"] == controller_layout.CONTAINER:    # a card: itself, or the generator's that it was added as a copy of
        return w["kind"], (w.get("settings") or {}).get("of") or w["id"]
    if w["kind"] == "label":
        return w["kind"], json.dumps(w.get("settings"), sort_keys=True)
    return "float" if w["kind"] in controller_layout.FLOATS else w["kind"], json.dumps(w.get("bind"), sort_keys=True)


def uncopied(w):
    """Why a widget like `w`, which the generator doesn't make, can't be drawn as a copy of one it
    makes on any other page, or "" when it can."""
    if w["kind"] == controller_layout.CONTAINER:    # a card: whole, so each of its controls
        why = next((r for r in map(uncopied, w.get("widgets", [])) if r), "")
        return f"a control on this card can only be added to its own page: {why.split(': it can')[0]}" if why else ""
    if w["kind"] == "label":                        # a heading: its text, or the name the host sends it
        follow = (w.get("settings") or {}).get("follow")
        return "it shows a different name on each tab: it can only be added to its own page" if isinstance(follow, dict) else ""
    if w["kind"] == "salvo":                        # it names what it loads itself
        return ""
    if w["kind"] == "crosspoint" or "inputs" in (w.get("settings") or {}):
        return "a Source panel control follows its output's routing: it can only be added to its own page"
    if any(isinstance(v, dict) for v in (w.get("bind") or {}).values()):
        return "it plays a different parameter on each tab: it can only be added to its own page"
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
    if _plays(part)[0] != _plays(w)[0] or set(part.get("bind") or {}) != set(w.get("bind") or {}):
        return False
    return all(mine == theirs or isinstance(mine, dict) and isinstance(theirs, dict) and mine.items() <= theirs.items()
               for mine, theirs in ((v, w["bind"][k]) for k, v in (part.get("bind") or {}).items()))


# --- what a widget has of its own: what it plays, its settings, its label, its colour
MAKES = (*controller_layout.FLOATS, "xy", "joystick", "choice", "button", "colour_pad", "text")   # the kinds a control is made of (layout_controls.Maker)
NAMING = ("crosspoint", "salvo")                        # the kinds that name what they play in their settings, not a "bind"
REMADE = ("double_tap", "spring", "mode", "hold", "picker", "popout")       # the settings a control is made with (layout_controls.Maker)
ROLES = {"layer": "layers", "slot": "slots"}            # the colour roles that are a list, as the palette names them


def _binds(page, parts, shown, tabs):
    """What a control of the widget `parts` (each as some tabs show it) plays for each of `tabs`,
    the tabs its group follows: {"address"} or {"x", "y"}; None on a tab that doesn't show it.
    `shown`: controller_layout.scopes. For a group that follows none, one entry."""
    def on(part, tab):
        return {k: v.get(tab) if isinstance(v, dict) else v for k, v in part["bind"].items()} if tab is not None else {
            k: next(iter(v.values()), None) if isinstance(v, dict) else v for k, v in part["bind"].items()}
    out = []
    for tab in tabs or [None]:
        part = next((w for w in parts if tab is None or shown[w["id"]] == [None] or tab in shown[w["id"]]), None)
        out.append(None if part is None else on(part, tab))
    return out


def _remakes(w, theirs):
    """Whether widget `w` needs a control made for it, where the generator's is `theirs`: it plays
    something else, or has a setting a control is made with."""
    if not _plays_as(w, theirs):
        return True
    mine, others = (v.get("settings") or {} for v in (w, theirs))
    alike = w["kind"] == theirs["kind"] or w["kind"] == "fader" and theirs["kind"] == "wheel"      # (#865)
    return alike and any(mine.get(k) != others.get(k) for k in REMADE)


def _rgb(colour, page, palette, tabs):
    """The (r, g, b) of a widget's `colour` on `page`, for a control that follows `tabs`: a tab
    role's is its first tab's, the page's where there is none."""
    if "rgb" in colour:
        return touchosc_palette.from_hex(colour["rgb"])
    if colour["role"] == "tab":
        tab = next((t for t in page.get("tabs", []) if tabs and t["id"] == tabs[0]), {})
        colour = tab.get("colour") or page.get("colour") or {"role": "setup"}
        return _rgb(colour if colour.get("role") != "tab" else {"role": "setup"}, page, palette, None)
    if colour["role"] in ROLES:
        colours = palette[ROLES[colour["role"]]]
        return tuple(colours[colour["index"] % len(colours)][:3])
    return tuple(palette[colour["role"]][:3])


def _coloured(nodes, rgb, follows):
    """Draw the controls and the card's boxes of one widget's `nodes` in colour `rgb`, as opaque
    as they were; not `follows`, whatever tab is picked (COLOUR_SCRIPT)."""
    for n in nodes:
        card = _TYPES[n[1]] == "BOX" and _name(n).endswith(("_card", "_card_edge"))
        if _TYPES[n[1]] in ("FADER", "XY", "RADIO", "BUTTON") or card:
            _set(n, "color", [*map(touchosc_wire.Float, rgb), _prop(n, "color")[3]])      # as the file holds it
            script = _prop(n, "script") or ""
            if not follows and script and touchosc_export.COLOUR_SCRIPT not in script:
                _set(n, "script", script + touchosc_export.COLOUR_SCRIPT)


def _in_row(n):
    """Whether node `n` is a button of a Matrix output's row (touchosc_export.crosspoint_buttons)."""
    return (_prop(n, "script") or "").startswith(touchosc_export.CROSSPOINT_SCRIPT)


def _called(n):
    """What the control whose first node is `n` is named: a button of a Matrix output's row, <row>_<input>, as its row."""
    return _name(n).rpartition("_")[0] if _in_row(n) else _name(n)


def _name_node(nodes):
    """The label a control's name is in: <control>_name, or a button's <control>_label; None for one without."""
    base = _called(nodes[0]).removesuffix(touchosc_export.SWATCH)
    return next((n for n in nodes if _name(n) in (base + "_name", base + "_label") and _TYPES[n[1]] == "LABEL"), None)


def _captioned(n, text):
    """Write `text` on label `n`, for good: it follows no name the host sends any more."""
    for v in n[3]:
        if v[0] == "text":
            v[3] = v[4] = text
    if touchosc_export.LABEL_SCRIPT in (_prop(n, "script") or ""):
        _set(n, "script", "")
        _set(n, "tag", "")
        n[4][1] = []
    width, size = _rect(n)[2], _prop(n, "textSize")
    sizes = [s for s in touchosc_export.TEXT_PX if s <= size]
    if sizes and len(text) * touchosc_export.TEXT_PX[sizes[0]] > width:
        _set(n, "textSize", touchosc_export._size_for(text, width, sizes))


def _syncs(home, binds, more=()):
    """Have the tab row ask the host for the values of what a made control plays, with the rest of
    its tab's (the group's tag: the ids each tab shows, "|" between them, TAB_SCRIPT), and with those
    of the addresses `more`, which it hears whatever it plays."""
    parts = (_prop(home, "tag") or "").split("|")
    if len(parts) != len(binds) or not parts[0]:
        return
    for k, bind in enumerate(binds):
        for address in (*bind.values(), *more) if bind else ():
            iid = str(address).split("/")[2:3]
            if iid and iid[0] not in parts[k].split():
                parts[k] += " " + iid[0]
    _set(home, "tag", "|".join(parts))


def _made(rig, group, page, parts, shown, frame, name, key, like=None):
    """The nodes of a control made for the widget `parts` (each as some tabs show it) at `frame` on
    the canvas, for `group` ((the group they go in, its corner, the tabs it follows)); not yet put
    in it. Where nothing it plays is in the patch now, a grey box in its place. `like`: the nodes
    it stands instead of, whose name's place it takes."""
    home, (ox, oy), tabs = group
    maker, palette = rig.maker, rig.colours
    w, binds = parts[0], _binds(page, parts, shown, tabs)
    at = [frame[0] - ox, frame[1] - oy, *frame[2:]]
    old = _name_node(like) if like else None
    key = f"{key}|{json.dumps(binds, sort_keys=True)}"
    try:
        nodes = maker.make(name, w, binds, at, _rgb(w.get("colour") or {"role": "tab"}, page, palette, tabs), key,
                           None if old is None else _name(old).endswith("_label"), _frame(home)[2:])
    except layout_controls.Unbound as e:
        rig.gone[w["id"]] = str(e)
        return layout_controls.unbound(name, at, key, str(e))
    own = _name_node(nodes)
    if own is not None and old is not None:
        _set(own, "frame", _prop(old, "frame"))
    _syncs(home, binds, [_prop(n, "tag") for n in [*nodes, *(c for n in nodes for c in n[5])]      # in its panel, or on the page
                         if _prop(n, "script") == touchosc_export.SAVED_COLOUR_SCRIPT])
    return nodes


def _finished(entry, w, like, page, palette, tabs, paints=False):
    """Write on the nodes of widget `w` (`entry`) the label and the colour it has of its own, where
    they aren't those of the generator's widget `like` its nodes are (None: nodes made for it, its
    label on them already). `paints`: its tab's colour isn't the one that control was made in."""
    nodes, theirs = entry[2], like or {}
    colour = w.get("colour") or {"role": "tab"}
    if w["kind"] not in ("label", "colour_pad", "text") and (like is None or paints or colour != (theirs.get("colour") or {"role": "tab"})):
        _coloured(nodes, _rgb(colour, page, palette, tabs), colour == {"role": "tab"} or like is None and len(tabs) < 2)
    if like is None:
        return
    if w["kind"] == "label":
        text = (w.get("settings") or {}).get("text")
        if isinstance(text, str) and text != (theirs.get("settings") or {}).get("text"):
            _captioned(nodes[0], text)
    elif w.get("label") and w["label"] != theirs.get("label") and _name_node(nodes) is not None:
        _captioned(_name_node(nodes), w["label"])


def _unnamed(w, theirs, entry):
    """Whether widget `w` was given a label where the generator's control has no name to write it on."""
    return bool(w.get("label")) and w["label"] != theirs.get("label") and _name_node(entry[2]) is None


def _stood(entry, frame):
    """Stand a Matrix output's row of buttons (`entry`, moved to `frame` on the canvas already) one
    under another, what is drawn on each with it: what is square on one stays so, in its middle."""
    _, (ox, oy), nodes = entry
    row = [n for n in nodes if _in_row(n)]
    x, y, w, h = frame[0] - ox, frame[1] - oy, frame[2], frame[3]
    for k, b in enumerate(row):
        top, step = y + k * h / len(row), h / len(row)
        for n in nodes:
            on = _name(n)[len(_name(b)) + 1:] if _name(n).startswith(_name(b) + "_") else None
            if on == "ring":
                side = max(8, min(w, step - 2) - 8)
                _set(n, "frame", _placed([x + (w - side) / 2, top + (step - 2 - side) / 2, side, side]))
            elif on == "loop":
                _set(n, "frame", _placed([x + w - 18, top + 2, 16, 16]))
            elif on is not None or n is b:
                _set(n, "frame", _placed([x, top, w, step - 2]))


def _shaped(entry, was, w, frame, shapes):
    """Give the nodes of one widget (`entry`), standing at `frame` as the generator makes its kind
    `was`, the direction, the lines and the kind of `w`. Returns why it can't, or ""."""
    _turned(entry, w, frame, shapes)
    if any(_TYPES[n[1]] == "RADIO" for n in entry[2]):
        _formed(entry, w, frame, shapes)
    elif w["kind"] == "choice" and (w.get("settings") or {}).get("columns") == 1:
        _stood(entry, frame)
    return _as_kind(entry, was, w, frame)


def _homes(page, w, shown, nodes, source):
    """The groups of the tree a widget the generator doesn't make goes in, [(group, its corner, the
    tabs it follows)]: the page's own where every tab shows it alike (Perform's strip), else each
    group its tabs show."""
    groups = nodes.get((GROUPS, source), ([],))[0]
    home, corner, _ = nodes[(PAGE, source)]
    inner = {id(c) for g, _, _ in groups for c in g[5]}
    groups = [g for g in groups if id(g[0]) not in inner]       # but a PTZ camera's panel, in one of them
    if shown == [None] and not any(isinstance(v, dict) for v in (w.get("bind") or {}).values()):
        return [(home, corner, next((tabs for g, _, tabs in groups if g is home), []))]
    on = [t["id"] for t in page.get("tabs", [])] if shown == [None] else shown
    return [g for g in groups if set(g[2]) & set(on)]


# A PTZ camera's panel on a Source panel (scoobiekw/MagicLumenSynth#840) is a group, shown by the box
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
    _set(own, "outline", False)                     # a group's own, black: a frame round the control over the grid
    for n in ns:
        nx, ny, nw, nh = _rect(n)
        _set(n, "frame", _placed([nx - x, ny - y, nw, nh]))
    taken = {id(n) for n in ns}
    group[5][:] = [c for c in group[5] if id(c) not in taken]
    home[5].extend([shows, own])


def arrange(root, section, palette=None, reading=None, maker=None, read=None):
    """Change `root`, the generated layout's tree (touchosc_wire.tree's), to show Layout document
    `section` (a patch's "controller_layout", as stored; None for a patch without one). `palette`:
    the colours the layout was generated in. Returns notes, [text], of what the document has that
    the tree can't show yet. Raises controller_layout.LayoutDocumentError for a section that isn't
    a Layout document. A section with nothing edited changes nothing, and reads nothing unless
    `reading` is given: a dict, filled for the builder (layout_builder.py) with "fresh", the
    document the generator makes; "doc", the patch's drawn in full (controller_layout.drawn); and
    "nodes", {widget id: the ids of its nodes in the tree, its control first}.
    A widget the generator doesn't make is drawn as a copy of the generator's widget of its kind
    that plays the same (of any page), where it makes one. `maker` (layout_controls.Maker, or what
    makes as it does) makes the control of one it doesn't, or that plays something else than the
    generator's; without it such a widget is noted. `read`: a Read of a tree `root` is a copy of,
    so it isn't read again."""
    if reading is None and not controller_layout.changes(section):
        return []
    doc = controller_layout.check(section) if section is not None else None
    read = read or Read(root, palette)
    fresh, nodes = read.fresh, read.nodes(root)
    made = {p["source"]: p for p in fresh["pages"]}
    drawn = controller_layout.drawn(doc, fresh) if doc is not None else fresh
    if doc is not None and maker is not None:
        drawn = _sourced(drawn, made, maker)
    ids = {wid: _ids(ns) for wid, (_, _, ns) in nodes.items() if ns}
    if reading is not None:
        reading.update(fresh=fresh, doc=drawn, nodes=ids, pages=_shows(drawn, made, nodes), unbound={})
    if doc is None or not controller_layout.editable(doc) or not controller_layout.changes(doc):
        return []
    colours = {**touchosc_palette.PALETTE, **{k: v for k, v in (palette or {}).items() if v}, _STRIP: touchosc_export.STRIP_COLOUR}
    alike, kinds = {}, {}                           # the generator's widget for each control, to copy; each one's kind
    for p in fresh["pages"]:
        for w, _ in controller_layout.placed(p):
            kinds[w["id"]] = w
            if (w.get("bind") or w["kind"] in (controller_layout.CONTAINER, "label")) and not uncopied(w):
                alike.setdefault(_plays(w), w["id"])
    notes = []
    hidden = [p for p in drawn["pages"] if p.get(controller_layout.HIDDEN)]
    drawn = {**drawn, "pages": controller_layout.shown(drawn)}
    plans = {page["id"]: _Plan(page, made, nodes) for page in drawn["pages"]}
    rig = _Rig(colours, kinds, _sources(drawn, made, kinds, alike, nodes, plans), maker, plans)
    _paged(root, drawn, made, nodes, plans, colours, notes, hidden)
    if reading is not None:
        reading["pages"] = _shows(drawn, made, nodes)
    before = {}                                     # {the id of a page's group: where its children stood as generated} (_roomy)
    for page in drawn["pages"]:
        theirs = plans[page["id"]].theirs
        if not controller_layout.changes({"pages": [page]}):
            continue
        scopes, stand, copies = controller_layout.scopes(page), {}, []
        units, split = _units(page, theirs, nodes)
        home = nodes[(PAGE, theirs["id"])][0]
        tabbed = [g for g, _, _ in nodes.get((GROUPS, theirs["id"]), ([],))[0]]
        for group in [*tabbed, home]:               # but a PTZ camera's panel, in another: _apart keeps that clear
            if not any(id(group) in _within(g) for g in tabbed if g is not group):
                before[id(group)] = group, _union([_rect(c) for c in group[5]] or [[0, 0, 0, 0]])
        for unit in units:
            if unit.group is not None and unit.copy:
                copies.append(unit)
                before[id(unit.group)] = unit.group, _union([_rect(c) for c in unit.group[5]])
        for unit in units:                          # the page, then each version of a group its tabs show differently
            _arranged(unit, page, theirs, scopes, split, rig, stand, notes)
        for unit in copies:
            _apart_copy(root, unit)
        _offs(nodes[(PAGE, theirs["id"])][0])
        _bypasses(nodes[(PAGE, theirs["id"])][0])
        if maker is not None:
            _by_source(page, theirs, stand, [*tabbed, home, *(u.group for u in copies)], maker, colours)
        ids.update({wid: _ids(ns) for wid, ns in stand.items()})
    for group, stood in before.values():
        _roomy(group, stood, doc["canvas"])
    for plan in plans.values():
        plan.asks()
    _taken_out(root, hidden, made, nodes)
    if reading is not None:
        reading["unbound"] = rig.gone
    return notes


# --- pages and tabs of the user's own (scoobiekw/MagicLumenSynth#836)
#
# A page the user made as a copy of one of the generator's is drawn as a copy of that page's group,
# which its widgets then differ from as an edited page's do from the generator's. Any other page the
# generator has no group for (an empty one the user made, one of the generator's given tabs) is an
# empty group, a group in it for each tab, and each of its widgets a copy or a control made for it
# (`_added`). A tab the user added to Perform has a group beside its pages'. The rows that show them
# (TAB_SCRIPT), and the top bar, are made to match.

class _Plan:
    """How `page` of the document is drawn: `theirs`, the generator's page it differs from (for a
    page drawn from an empty group, one with no widgets; without the tabs `_adrift`); `apart`, whether it is so drawn; `own`,
    whether it needs a group of its own in the tree; `extra`, its tabs `theirs` has not; `painted`,
    those of another colour than there."""

    def __init__(self, page, made, nodes):
        self.page = page
        self.of = made.get(controller_layout.original(page))
        self.own = made.get(page.get("source")) is None
        mine, its = ([t["id"] for t in (p or {}).get("tabs", [])] for p in (page, self.of))
        self.apart = self.of is None or bool(mine) != bool(its) or bool(mine) and not set(mine) & set(its)
        self.theirs = {"id": page["id"], "title": page["title"], "widgets": []} if self.apart else copied(page, self.of) if self.own else self.of
        self.adrift = set() if self.apart else _adrift(page, self.of, self.own, nodes)
        if self.adrift:
            left = [t for t in self.theirs["tabs"] if t["id"] not in self.adrift]
            widgets = [controller_layout.on_tabs(w, {t["id"] for t in left}) for w in self.theirs["widgets"]]
            self.theirs = {**self.theirs, "tabs": left, "widgets": [w for w in widgets if w is not None]}
        self.extra = set() if self.apart else set(mine) - set(its) | self.adrift
        was = {} if self.apart else {t["id"]: t.get("colour") for t in self.of.get("tabs", [])}
        self.painted = {t["id"] for t in page.get("tabs", []) if t["id"] in was and t.get("colour") != was[t["id"]]}
        self.known = {w["id"] for w, _ in controller_layout.placed(self.theirs)}
        self.asked = []                             # [(a group made for it, the groups whose controls show with it)]

    def asks(self):
        """Write on each group made for the page which instances' values its row asks for as it is
        picked (TAB_SCRIPT): those its controls name, and those of the controls every tab shows."""
        for group, shared in self.asked:
            named = []
            for n in [group, *shared]:
                named += _named(n[5] if n is group else [c for c in n[5] if _TYPES[c[1]] != "GROUP"])
            _set(group, "tag", " ".join(dict.fromkeys(named)) or "-")


def _adrift(page, of, own, nodes):
    """The edited tabs of `page` that the groups of `of`, the generator's page now, no longer fit: a
    module that went has the generator share its controls among the tabs otherwise, and a widget such
    a tab shows is in no group it follows. Each is drawn in a group of its own, as a tab the user
    added is (`extra`). `own`: a copy of `of`, the ids of its widgets its own."""
    if (GROUPS, of["id"]) not in nodes or _pager(nodes[(PAGE, of["id"])][0]) is None:
        return set()
    follow = {}                                     # {id of a node of a group: the tabs that group follows}
    for group, _, tabs in nodes[(GROUPS, of["id"])][0]:
        for i in _within(group):
            follow.setdefault(i, set()).update(tabs)
    theirs = copied_ids(page, of) if own else {w["id"]: w for w, _ in controller_layout.placed(of)}
    has, shown = {t["id"] for t in of["tabs"]}, controller_layout.showing(page)
    edited = {t["id"] for t in page["tabs"] if t.get("ownership", page["ownership"]) == controller_layout.EDITED} & has
    out = set()
    for w, _ in controller_layout.placed(page):
        like = theirs.get(w["id"].rstrip("~"))
        if like is not None:
            follows = follow.get(id(nodes[like["id"]][0]))
            out |= edited.intersection(shown[w["id"]]) - (edited if follows is None else follows)
    return out


def _named(nodes):
    """The instances the OSC addresses of `nodes`, and of all in them, name."""
    out = []
    for n in nodes:
        for text in [a for a, _, _ in _messages(n)] + [_prop(n, "tag") or ""]:
            out += re.findall(r"/lumensynth/([A-Za-z0-9_]+)/", text)
        out += _named(n[5])
    return out


def copied(page, theirs):
    """The generator's page `theirs` as `page`, one the user made as a copy of it, has it: the ids
    its own (layout_pages.copy_page)."""
    twin = copy.deepcopy(theirs)
    twin["id"] = page["id"]
    for w, _ in controller_layout.placed(twin):
        w["id"] = page["id"] + w["id"][len(theirs["id"]):]
    return twin


def copied_ids(page, theirs):
    """{the id a widget of `theirs` has on `page`, a copy of it: the widget}; {} without `theirs`."""
    return {page["id"] + w["id"][len(theirs["id"]):]: w for w, _ in controller_layout.placed(theirs or {})}


def _group_name(page):
    """The name of the group made for `page`."""
    pid = page["id"] if page["id"].startswith(controller_layout.OWN) else controller_layout.OWN + page["id"]
    return re.sub(r"[^0-9A-Za-z]+", "_", pid)


def _tab_group(outer, tab):
    """The name of the group made for the tab `tab` (its id) in the group named `outer`."""
    return f"{outer}_{re.sub(r'[^0-9A-Za-z]+', '_', tab)}"


def _put(n, key, kind, value):
    """Give node `n` the property `key`, whether it had one or not."""
    n[2][:] = [p for p in n[2] if p[1] != key] + [[kind, key, value]]


def _new_group(name, frame, shown):
    e = touchosc_export
    return touchosc_wire.node_of(e.node("GROUP", name, tuple(int(round(v)) for v in frame), [
        e.prop("background", "b", False), e.prop("interactive", "b", True), e.prop("visible", "b", shown), e.prop("tag", "s", "")]))


def _pager(group):
    """The tab row in page group `group`, or None."""
    return next((n for n in group[5] if _TYPES[n[1]] == "RADIO" and touchosc_export.TAB_SCRIPT in (_prop(n, "script") or "")), None)


def _paged(root, drawn, made, nodes, plans, colours, notes, hidden=()):
    """Give each page of `drawn` that needs one its group in tree `root`, its tabs' groups and its
    steps, `nodes` its entries as from_tree's, and have the top bar list them all, and none of `hidden`."""
    pages = [(page, plans[page["id"]]) for page in drawn["pages"]]
    for page, plan in pages:                        # the copies first: the page one is of may be emptied below
        if plan.own and not plan.apart:
            _twin(root, page, plan, nodes)
    for page, plan in pages:
        if plan.apart:
            _emptied(root, page, plan, nodes, colours)
        elif page.get("tabs"):
            _retabbed(page, plan, nodes, colours, notes)
    _barred(root, pages, made, nodes, colours, hidden)


def _beside(root, group):
    """Put a page's `group` in the tree, under the top bar."""
    at = next(k for k, n in enumerate(root[5]) if _name(n) == "master")
    root[5].insert(at, group)


def _twin(root, page, plan, nodes):
    """The group of a page that is a copy of one of the generator's: a copy of that one's."""
    of, name, memo = plan.of, _group_name(page), {}
    home, corner, _ = nodes[(PAGE, of["id"])]
    outer = copy.deepcopy(home, memo)
    row = _pager(outer)
    if row is not None:                             # Perform's: its pages and its row are named apart, for its row to find them
        paged, base = {s[0] for s in _steps_of(row)}, _name(row)
        for n in outer[5]:
            if _name(n) in paged or _name(n) == base or _name(n).startswith(base + "_"):
                _set(n, "name", f"{name}_{_name(n)}")
        words = (_prop(row, "tag") or "").split(" ")
        _set(row, "tag", " ".join(words[:1] + [f"{name}_{word}" for word in words[1:]]))

    def renewed(n):
        n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{name}"))
        for c in n[5]:
            renewed(c)
    renewed(outer)
    _set(outer, "name", name)
    _set(outer, "frame", _placed([*corner, *_rect(home)[2:]]))
    _put(outer, "visible", "b", False)
    _beside(root, outer)

    def its(entry):
        held, at, ns = entry
        return memo.get(id(held), held), at, [memo.get(id(n), n) for n in ns]
    for w, _ in controller_layout.placed(of):
        nodes[page["id"] + w["id"][len(of["id"]):]] = its(nodes[w["id"]])
    nodes[(PAGE, page["id"])] = its(nodes[(PAGE, of["id"])])
    if (GROUPS, of["id"]) in nodes:
        nodes[(GROUPS, page["id"])] = ([(memo.get(id(g), g), at, tabs) for g, at, tabs in nodes[(GROUPS, of["id"])][0]], None, [])


def _emptied(root, page, plan, nodes, colours):
    """The empty group of a page drawn from none of the generator's (the generator's own, emptied,
    where it has one), with a group in it for each of its tabs."""
    canvas = controller_layout.CANVAS
    if plan.own:
        outer, corner = _new_group(_group_name(page), (0, 0, *canvas), False), (0, 0)
        _beside(root, outer)
    else:
        outer, corner, _ = nodes[(PAGE, plan.of["id"])]
        outer[5][:] = []
    name, tabs, groups = _name(outer), page.get("tabs", []), []
    for k, t in enumerate(tabs):
        group = _new_group(_tab_group(name, t["id"]), (0, 0, *_rect(outer)[2:]), k == 0)
        outer[5].append(group)
        groups.append((group, corner, [t["id"]]))
        plan.asked.append((group, [outer]))
    if tabs:
        _put(outer, "tag", "s", "")                 # its row asks (TAB_SCRIPT)
        if not any(w["kind"] == "tab_row" for w in page["widgets"]):        # its tabs are the top bar's tiles
            steps, painted = _own_steps(page, name, colours)
            outer[5] += [touchosc_wire.node_of(n) for n in touchosc_export._tab_radio(name + "_tabs", steps, (0, 0, canvas[0], 44), painted, hidden=True)]
    else:
        plan.asked.append((outer, []))
    nodes[(PAGE, page["id"])] = (outer, corner, [])
    nodes[(GROUPS, page["id"])] = (groups, None, [])


def _own_steps(page, name, colours):
    """The steps (touchosc_export._tab_radio's) and colours of a row for `page`, each tab of which has a group in the one named `name`."""
    return ([(t["label"], _tab_group(name, t["id"]), 1, 1) for t in page["tabs"]],
            [_rgb(t.get("colour") or {"role": "tab"}, page, colours, None) for t in page["tabs"]])


def _own_row(w, page, theirs, nodes, frame, colours):
    """The nodes of the tab row `w` of a page drawn from an empty group, put in that group."""
    home, (ox, oy), _ = nodes[(PAGE, theirs["id"])]
    steps, painted = _own_steps(page, _name(home), colours)
    at = (int(round(frame[0] - ox)), int(round(frame[1] - oy)), int(round(frame[2])), int(round(frame[3])))
    made = [touchosc_wire.node_of(n) for n in touchosc_export._tab_radio(_name(home) + "_tabs", steps, at, painted)]
    made.sort(key=lambda n: _TYPES[n[1]] != "RADIO")        # the control first
    home[5].extend(sorted(made, key=lambda n: ("BOX", "RADIO", "LABEL").index(_TYPES[n[1]])))
    _turned((home, (ox, oy), made), w, frame, {id(n): _rect(n) for n in made})
    return made


def _retabbed(page, plan, nodes, colours, notes):
    """Have the tab row of a page that differs from the generator's (Perform, or a copy of it) show
    the tabs the document has: one the user added in a group of its own, one deleted not at all,
    one named or coloured by the user so."""
    theirs, home = plan.theirs, nodes[(PAGE, plan.theirs["id"])][0]
    was, now = ([(t["id"], t["label"], t.get("colour")) for t in p.get("tabs", [])] for p in (plan.of, page))
    row = _pager(home)
    if was == now and not plan.adrift or row is None:
        for tab in sorted(plan.extra) if row is None else ():
            notes.append(f'the tab "{tab}" of page "{page["id"]}" is not one the generator makes')
        return
    wid = next((w["id"] for w in theirs["widgets"] if w["kind"] == "tab_row"), None)
    old = nodes[wid][2]
    words = dict(zip((t for t, _, _ in was), (_prop(row, "tag") or "").split(" ")[1:]))
    groups = nodes[(GROUPS, theirs["id"])][0]
    first = groups[0]
    known, steps, painted = {t: (label, colour) for t, label, colour in was}, [], []
    for tab, label, colour in now:
        if tab in words and tab not in plan.adrift:
            name, t, n, rgb = words[tab].split(":")
            steps.append((label, name, int(t), int(n)))
            painted.append(touchosc_palette.from_hex(rgb) if colour == known[tab][1] else _rgb(colour, page, colours, None))
            continue
        name = _tab_group(_name(home), tab)
        group = _new_group(name, _rect(first[0]), False)
        at = next(k for k, n in enumerate(home[5]) if n is groups[-1][0])
        home[5].insert(at + 1, group)
        groups.append((group, first[1], [tab]))
        plan.asked.append((group, []))
        steps.append((label, name, 1, 1))
        painted.append(_rgb(colour or {"role": "slot", "index": 0}, page, colours, None))
    for k, (group, at, tabs) in enumerate(groups):  # the generator's, for the tabs that left it (their places in it stay)
        if plan.adrift & set(tabs) and not any(group is g for g, _ in plan.asked):
            groups[k] = group, at, [f"{t}|adrift" if t in plan.adrift else t for t in tabs]
            if plan.adrift >= set(tabs):
                home[5][:] = [n for n in home[5] if n is not group]
    groups[:] = [g for g in groups if not all(t.endswith("|adrift") for t in g[2])]
    texts = {t: next((n for n in old if _name(n) == f"{_name(row)}_{k + 1}"), None) for k, (t, _, _) in enumerate(was)}
    made = [touchosc_wire.node_of(n) for n in touchosc_export._tab_radio(_name(row), steps, tuple(int(round(v)) for v in _rect(row)), painted)]
    for n in made:
        n[0] = row[0] if _TYPES[n[1]] == "RADIO" else str(uuid.uuid5(uuid.NAMESPACE_URL, f"{row[0]}|{_name(n)}"))
    for k, (tab, label, _) in enumerate(now):       # a name that follows the host's still does, where the user gave it no other
        text = texts.get(tab)
        if text is not None and known[tab][0] == label:
            new = next(n for n in made if _name(n) == f"{_name(row)}_{k + 1}")
            for key in ("tag", "script"):
                if _prop(text, key):
                    _put(new, key, "s", _prop(text, key))
            new[4][1] = copy.deepcopy(text[4][1])
    at = min(k for k, n in enumerate(home[5]) if any(n is o for o in old))
    gone = {id(n) for n in old}
    kept = [n for n in home[5] if id(n) not in gone]
    home[5][:] = kept[:at] + made + kept[at:]
    nodes[wid] = (*nodes[wid][:2], sorted(made, key=lambda n: _TYPES[n[1]] != "RADIO"))
    for n in home[5]:                               # the first step is picked as the layout starts
        if _name(n) in {word.split(":")[0] for word in words.values()} | {s[1] for s in steps}:
            _put(n, "visible", "b", _name(n) == steps[0][1])


def _barred(root, pages, made, nodes, colours, hidden=()):
    """Have the master row show every page that has a group of its own, and the top bar and its menus
    list `pages` [(the document's, its _Plan)] in their order, each by its title and its colour. A
    bar that would list what the generator's does is left alone. With Perform among the `hidden`
    pages, another has its place, first on the bar, and is what the layout opens on (#846): the
    first of the user's own, else the first there is."""
    e, kids = touchosc_export, {_name(n): n for n in root[5]}
    master, bar = kids["master"], kids["bar"]
    lines = [line.split(" ", 3) for line in (_prop(bar, "tag") or "").split("\n")]
    tiles = {go: (menu, touchosc_palette.from_hex(rgb), text) for go, menu, rgb, text in lines}
    words, listed, first = (_prop(master, "tag") or "").split(" "), [], {}
    for page, plan in pages:
        of, tabs, name = plan.of or {}, page.get("tabs", []), _name(nodes[(PAGE, plan.theirs["id"])][0])
        colour = page.get("colour") or {"role": "setup"}
        rowed = any(w["kind"] == "tab_row" for w in page.get("widgets", []))
        shown = [(None, page["title"], colour)] if rowed or not tabs else [
            (t["id"], t["label"] or t["id"], t.get("colour") or colour) for t in tabs]
        was = {t["id"]: t for t in of.get("tabs", [])}
        theirs = nodes.get((GOES, of.get("id")), ([],))[0]
        if plan.own and not plan.apart:             # a copy: its group plays what its tab's step says, as the original does
            its = dict(zip(was, theirs)) if shown[0][0] is not None else {None: theirs[0]}
            goes = []
            for tab, _, c in shown:
                _, t, n, _ = words[int(its[tab]) + 1].split(":") if tab is not None and its.get(tab, "").isdigit() else (0, 1, 1, 0)
                if tab in was or tab is None:
                    words.append(f"{name}:{t}:{n}:{e._hex(_rgb(c, page, colours, None))}")
                    goes.append(str(len(words) - 2))
        elif plan.apart:
            go = None if plan.own else theirs[0]
            if go is None:
                words.append(f"{name}:1:1:{e._hex(_rgb(colour, page, colours, None))}")
                go = str(len(words) - 2)
            goes = [go] if rowed or not tabs or ":" in go else [f"{go}:{name}_tabs:{j}" for j in range(len(tabs))]
        else:                                       # the generator's: a tile for each of its tabs, where they have no row
            its = dict(zip(was, theirs))
            goes = [its[tab] for tab, _, _ in shown if tab in its] if shown[0][0] is not None else theirs[:1]
            shown = [s for s in shown if s[0] is None or s[0] in its]
            for go, (tab, _, c) in zip(goes, shown):
                if tab in plan.painted:             # its controls take the step's colour
                    words[int(go) + 1] = f"{words[int(go) + 1].rsplit(':', 1)[0]}:{e._hex(_rgb(c, page, colours, None))}"
        nodes[(GOES, page["id"])] = (goes, None, [])
        first[page["id"]] = len(listed)
        for go, (tab, text, c) in zip(goes, shown):
            menu, rgb, called = tiles.get(go, (None, None, None))
            before = was.get(tab, of) if tab is not None else of
            if menu is None or c != (before.get("colour") or c):
                rgb = _rgb(c, page, colours, None)
            if menu is None:
                called = text if tab is None or not plan.own else f"{page['title']} {text}"
            elif text != (before.get("label") or tab if tab is not None else before.get("title")):
                called = text
            listed.append((go, page["menu"], rgb, called))
    if not listed:                                  # nothing the bar could show
        return
    aliases = []
    if hidden:
        if not any(menu == "perform" for _, menu, _, _ in listed):
            at = min(next((first[p["id"]] for p, _ in pages if "source" not in p), 0), len(listed) - 1)
            listed[at] = (listed[at][0], "perform", *listed[at][2:])
            _opens_on(root, master, words, listed[at][0])
        aliases = _passed_on(root, hidden, made, nodes, words, listed)
    if len(words) - 1 != len((_prop(master, "tag") or "").split(" ")) - 1:
        _set(master, "steps", len(words) - 1)
    _set(master, "tag", " ".join(words))

    def order(items):
        return {menu: [(go, e._hex(rgb), text) for go, m, rgb, text in items if m == menu] for menu in controller_layout.MENUS}
    if order(listed) == order([(go, menu, touchosc_palette.from_hex(rgb), text) for go, menu, rgb, text in lines]):
        return
    setup = next((n for n in bar[5] if _name(n) == "bar_setup_box"), None)
    old = {_name(n): n for m in root[5] if _name(m).startswith("menu_") for n in m[5] if _TYPES[n[1]] == "LABEL"}
    paged = next((_prop(n, "tag") for n in bar[5] if _name(n) == "bar_tab_box"), None)
    new, menus = e.bar_of(listed, tuple(_prop(setup, "color")[:3]) if setup is not None else tuple(colours["setup"][:3]), (paged or "").splitlines())
    new, menus = touchosc_wire.node_of(new), [touchosc_wire.node_of(m) for m in menus]
    if aliases:
        _set(new, "tag", "\n".join([_prop(new, "tag"), *(f"{go} {m} {e._hex(rgb)} {text}" for go, m, rgb, text in aliases)]))
    for m in menus:                                 # a tile's name that follows the host's still does
        for n in m[5]:
            was = old.get(_name(n))
            if was is not None and _label_text(was) == _label_text(n):
                for key in ("tag", "script"):
                    if _prop(was, key):
                        _put(n, key, "s", _prop(was, key))
                n[4][1] = copy.deepcopy(was[4][1])
    at = next(k for k, n in enumerate(root[5]) if n is bar)
    rest = [n for n in root[5] if n is not bar and not _name(n).startswith("menu_")]
    root[5][:] = rest[:at] + [new, *menus] + rest[at:]


def _opens_on(root, master, words, go):
    """Have the layout open on the page at `go`, the master row's `words` its tag's: its row picks
    that step, and the row in it the page's, as they start."""
    def start(row, step, word):
        for v in row[3]:
            if v[0] == "x":
                v[3] = v[4] = str(step)
        _set(row, "color", [*touchosc_palette.from_hex(word.split(":")[3])[:3], 1.0])
    step, *inner = go.split(":")
    start(master, int(step), words[int(step) + 1])
    name = words[int(step) + 1].split(":")[0]
    for n in root[5]:
        if _name(n) in {w.split(":")[0] for w in words[1:]}:
            _put(n, "visible", "b", _name(n) == name)
    row = next((n for n in _every(root) if inner and _name(n) == inner[0]), None)
    if row is not None:
        start(row, int(inner[1]), _prop(row, "tag").split(" ")[int(inner[1]) + 1])


def _passed_on(root, hidden, made, nodes, words, listed):
    """Have each step of the master row (`words`, its tag's) and of Setup's that showed one of the
    `hidden` pages show one that is not: a controller may stand on it, or come back to it (TAB_SCRIPT's
    memory). The steps keep their numbers, so a page shown again is where it was. Returns what the
    bar needs to light the right item there, lines like `listed`'s."""
    home = next(line for line in listed if line[1] == "perform")
    gone = [go for p in hidden if p.get("source") in made for go in nodes[(GOES, made[p["source"]]["id"])][0]]
    inner = [go.split(":") for go in gone if ":" in go]
    out = [(go, *home[1:]) for go in gone if ":" not in go]
    for step, name in dict.fromkeys((step, name) for step, name, _ in inner):
        left = next((line for line in listed if line[0].startswith(f"{step}:{name}:")), None)
        if left is None:
            out.append((step, *home[1:]))
            continue
        row = next(n for n in _every(root) if _name(n) == name)
        its = _prop(row, "tag").split(" ")
        for s, n, at in inner:
            if (s, n) == (step, name):
                its[int(at) + 1] = its[int(left[0].split(":")[2]) + 1]
                out.append((f"{s}:{n}:{at}", *left[1:]))
        _set(row, "tag", " ".join(its))
    for go, *_ in out:
        if ":" not in go:
            words[int(go) + 1] = words[int(home[0].split(":")[0]) + 1]
    return out


def _taken_out(root, hidden, made, nodes):
    """Take the groups of the `hidden` pages the generator makes out of the tree, and the group that
    held them (Setup's) once it holds no page."""
    gone = {id(nodes[(PAGE, made[p["source"]]["id"])][0]) for p in hidden if p.get("source") in made}
    if not gone:
        return
    for n in root[5]:
        if any(id(c) in gone for c in n[5]):
            n[5][:] = [c for c in n[5] if id(c) not in gone]
            if not any(_TYPES[c[1]] == "GROUP" for c in n[5]):
                gone.add(id(n))
    root[5][:] = [n for n in root[5] if id(n) not in gone]


def _shows(drawn, made, nodes):
    """{page id: {"node": the id of its group, "goes": where the top bar's tiles find it (MENU_SCRIPT's "go")}} for the builder."""
    out = {}
    for page in drawn["pages"]:
        pid = page["id"] if (PAGE, page["id"]) in nodes else made.get(page.get("source"), {}).get("id")
        if (PAGE, pid) in nodes:
            out[page["id"]] = {"node": nodes[(PAGE, pid)][0][0], "goes": list(nodes.get((GOES, page["id"]), nodes.get((GOES, pid), ([],)))[0])}
    return out


# A page's group that several tabs share is one set of controls for them all, which its tab row points
# at the tab picked (TAB_SCRIPT). Where the document has its tabs differ (a widget moved on one tab
# alone, scoobiekw/MagicLumenSynth#837), the group is copied for the tabs that do, and their steps of
# the row show the copy: so whatever stands in it, a card, a heading, a Source panel control, is drawn as it
# stands on each tab, and plays as it did.

class _Unit:
    """What `_arranged` arranges in one go: a page (`group` None), or one version of a group of its
    tabs. `page`: the document's, as its tabs show it; `nodes`: from_tree's, those of the group's
    copy where it is one (of `source`; `copy`: which of its tabs it is for); `mine`: the ids of the
    generator's widgets in it."""

    def __init__(self, page, nodes, mine, group=None, source=None, copy=None):
        self.page, self.nodes, self.mine = page, nodes, mine
        self.group, self.source, self.copy = group, source, copy


class _Rig:
    """What every unit is arranged with (`arrange`'s): `kinds`, the generator's widgets by id;
    `sources`: what each widget it doesn't make is a copy of (`_sources`); `plans`: each page's _Plan."""

    def __init__(self, colours, kinds, sources, maker, plans):
        self.colours, self.kinds, self.sources, self.maker, self.plans = colours, kinds, sources, maker, plans
        self.gone = {}                              # {the id of a widget that plays nothing in the patch now: what it played}

    def paints(self, page, tabs):
        """Whether a control of `page` in a group that follows `tabs` is drawn in its tab's colour anew: the generator's was another."""
        plan = self.plans[page["id"]]
        return plan.apart or len(tabs) == 1 and tabs[0] in plan.painted | plan.extra


def _sources(drawn, made, kinds, alike, nodes, plans):
    """{the id of a widget of `drawn` the generator doesn't make: (the generator's it is drawn as a
    copy of, that one's entry of `nodes`, its nodes copied as they were generated, `_card_named`)},
    of those that are. It is the one its setting "of" names (the builder's Add), else one that plays
    the same (`alike`); one that follows its page's tabs or their routing can be copied on its own
    page alone. And {(the id of a widget that plays another address on each tab, a tab drawn in a
    group of its own): the same, of the generator's that plays what it plays there}."""
    of_page = {w["id"]: source for source, p in made.items() for w, _ in controller_layout.placed(p)}
    out = {}
    for page in drawn["pages"]:
        plan = plans[page["id"]]
        known = {**kinds, **(copied_ids(page, plan.of) if plan.own else {})}
        scopes = controller_layout.scopes(page)

        def like(w, page=page, plan=plan, known=known, scopes=scopes):
            follows = controller_layout.original(page) if not plan.apart and not set(scopes[w["id"]]) & plan.extra else None      # it stands with the generator's own
            for of in ((w.get("settings") or {}).get("of"), known.get(w["id"].rstrip("~"), {}).get("id")):
                kind = kinds.get(of, {}).get("kind")
                if nodes.get(of, (0, 0, ()))[2] and (kind == w["kind"] or {kind, w["kind"]} <= set(controller_layout.FLOATS)):
                    if of_page[of] == follows or not uncopied(kinds[of]):
                        return of
            return None if uncopied(w) else alike.get(_plays(w))
        shown = controller_layout.showing(page) if plan.extra else {}
        for w, _ in controller_layout.placed(page):
            follows = any(isinstance(v, dict) for v in (w.get("bind") or {}).values())
            for tab in plan.extra.intersection(shown.get(w["id"], ())) if follows else ():
                there = {**w, "bind": {k: v.get(tab) if isinstance(v, dict) else v for k, v in w["bind"].items()}}
                same = alike.get(_plays(there))
                if same is not None and nodes[same][2] and not _remakes(there, kinds[same]):
                    home, corner, ns = nodes[same]
                    out[(w["id"], tab)] = same, _plain(home, corner, ns), None
            if w["id"].rstrip("~") in plan.known and not (plan.extra and (follows or set(scopes[w["id"]]) & plan.extra)):
                continue
            found = like(w)
            if found is None:
                continue
            home, corner, ns = nodes[found]
            named = None
            if w["kind"] == controller_layout.CONTAINER:
                named = _card_named(w, nodes[found], [(inner, like(inner)) for inner in w["widgets"]], nodes)
            out[w["id"]] = found, _plain(home, corner, ns), named
    return out


def _plain(home, corner, nodes):
    """A copy of a widget's entry of `nodes`, its nodes as generated but a wheel or a rocker a fader (_as_fader)."""
    entry = (home, corner, copy.deepcopy(nodes))
    _as_fader(entry)
    return entry


def _made_as(kind):
    """The kind a control of `kind` is made as, before _as_kind: any that plays a float, a fader."""
    return "fader" if kind in controller_layout.FLOATS else kind


def _within(group):
    """The ids of `group` and of every node in it."""
    out, todo = set(), [group]
    while todo:
        n = todo.pop()
        out.add(id(n))
        todo.extend(n[5])
    return out


def _on_tab(page, tab):
    """{widget id without its "~": how tab `tab` of `page` shows it}: comparable, and what it plays there."""
    shown, out = controller_layout.showing(page), {}
    for w, frame in controller_layout.placed(page):
        if tab not in shown[w["id"]]:
            continue
        bind = w.get("bind") or {}
        how = json.dumps([w["kind"], [float(v) for v in frame], w.get("settings") or {}, w.get("label"), w.get("colour") or {"role": "tab"}], sort_keys=True)
        out[w["id"].rstrip("~")] = (how, json.dumps({k: v.get(tab) if isinstance(v, dict) else v for k, v in bind.items()}, sort_keys=True),
                                    json.dumps({k: None if isinstance(v, dict) else v for k, v in bind.items()}, sort_keys=True))
    return out


def _versions(page, theirs, tabs, mine, added):
    """`tabs`, those of one group, sorted by what the document changes on them: [[tabs alike]], the
    first the one that keeps the generator's group. `mine`: the generator's widgets in it, `added`:
    the ids (without "~") of the document's that aren't."""
    out = []                                        # [({widget id: what is changed of it}, [tabs])]
    for tab in tabs:
        now, was, changed = _on_tab(page, tab), _on_tab(theirs, tab), {}
        for wid in mine:
            if wid in now or wid in was:            # else the tab never showed it: alike with either
                changed[wid] = "" if now.get(wid, ())[:2] == was.get(wid, ())[:2] else now[wid][::2] if wid in now else None
        changed.update({wid: now[wid][::2] if wid in now else "" for wid in added})
        for others, alike in out:
            if all(others[k] == v for k, v in changed.items() if k in others):
                others.update(changed)
                alike.append(tab)
                break
        else:
            out.append((changed, [tab]))
    out.sort(key=lambda version: any(version[0].values()) or None in version[0].values())       # stable: the untouched one first
    return [tabs for _, tabs in out]


def _units(page, theirs, nodes):
    """([_Unit] to arrange `page` by, {id of a group that has versions}) where the generator's page
    is `theirs`: the page itself, and each version of a group whose tabs the document has differ."""
    groups = nodes.get((GROUPS, theirs["id"]), ([],))[0]
    inner = {i for g, _, _ in groups for c in g[5] for i in _within(c)}
    both = {t["id"] for t in page.get("tabs", [])}
    known = {w["id"] for w, _ in controller_layout.placed(theirs)}
    units, split, taken = [], set(), set()
    for group, corner, tabs in groups:
        live = [t for t in tabs if t in both]
        if id(group) in inner or len(live) < 2:
            continue
        within = _within(group)
        mine = {wid for wid in known if id(nodes[wid][0]) in within}
        scopes = controller_layout.scopes(page)
        added = {w["id"].rstrip("~") for w, _ in controller_layout.placed(page) if w["id"].rstrip("~") not in known
                 and any(g is group for g, _, _ in _homes(page, w, scopes[w["id"]], nodes, theirs["id"]))}
        versions = _versions(page, theirs, live, mine, added)
        if len(versions) < 2:
            continue
        split.add(id(group))
        taken |= mine
        for k, version in enumerate(versions):
            of, own = nodes, group
            if k:
                memo = {}
                own = copy.deepcopy(group, memo)
                keep = {**{wid: nodes[wid] for wid in mine}, **{key: nodes[key] for key in ((PAGE, theirs["id"]), (GROUPS, theirs["id"]))}}
                of = {wid: (memo.get(id(home), home), at, [memo.get(id(n), n) for n in ns]) for wid, (home, at, ns) in keep.items() if wid[0] != GROUPS}
                of[(GROUPS, theirs["id"])] = ([(memo.get(id(g), g), at, on) for g, at, on in groups], None, [])
            units.append(_Unit(_only(page, version), of, mine, own, group, [tabs.index(t) for t in version] if k else None))
    return [_Unit(page, nodes, known - taken), *units], split


def _only(page, tabs):
    """`page` as `tabs` alone show it."""
    widgets = [controller_layout.on_tabs(w, tabs) for w in page.get("widgets", [])]
    return {**page, "tabs": [t for t in page["tabs"] if t["id"] in tabs], "widgets": [w for w in widgets if w is not None]}


def _apart_copy(root, unit):
    """Put the copy of a group that `unit` arranged in the tree, after the group, with a name and ids
    of its own (the same each time the layout is made), and have the tab row's steps of its tabs
    show it."""
    name = _name(unit.source)
    own = f"{name}_t{unit.copy[0] + 1}"

    def renewed(n):
        n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{own}"))
        for c in n[5]:
            renewed(c)
    renewed(unit.group)
    _set(unit.group, "name", own)
    todo, picked = [root], False
    while todo:
        n = todo.pop()
        todo.extend(n[5])
        at = next((k for k, c in enumerate(n[5]) if c is unit.source), None)
        if at is not None:
            n[5].insert(at + 1, unit.group)
        if _TYPES[n[1]] == "RADIO" and touchosc_export.TAB_SCRIPT in (_prop(n, "script") or ""):
            words = (_prop(n, "tag") or "").split(" ")
            mine = [k for k, word in enumerate(words) if word.split(":")[0] == name and int(word.split(":")[1]) - 1 in unit.copy]
            for k in mine:
                words[k] = own + words[k][len(name):]
            if mine:
                _set(n, "tag", " ".join(words))
                step = next((v[3] for v in n[3] if v[0] == "x"), 0)
                picked = picked or int(step or 0) + 1 in mine      # words[0] is "tabs"
    shows = bool(_prop(unit.source, "visible", True))
    _set(unit.group, "visible", shows and picked)
    if shows and picked:
        _set(unit.source, "visible", False)


def _roomy(group, stood, canvas):
    """Make page group `group` as big as what the document put in it needs, where that is more than
    it held as generated (`stood`): TouchOSC draws nothing of a control outside its group. It
    stays under what lies over it, the strip say, which keeps its touches."""
    if not group[5]:
        return
    fx, fy, fw, fh = _rect(group)
    now = _union([_rect(c) for c in group[5]])
    had = _union([stood, [0, 0, fw, fh]])
    if _inside(now, had):
        return
    left, top = max(-fx, min(0, math.floor(now[0]))), max(-fy, min(0, math.floor(now[1])))
    right = min(canvas[0] - fx, max(fw, math.ceil(now[0] + now[2])))
    bottom = min(canvas[1] - fy, max(fh, math.ceil(now[1] + now[3])))
    _set(group, "frame", _placed([fx + left, fy + top, right - left, bottom - top]))
    if left or top:
        for c in group[5]:
            x, y, w, h = _rect(c)
            _set(c, "frame", _placed([x - left, y - top, w, h]))


def _arranged(unit, page, theirs, scopes, split, rig, stand, notes):
    """Arrange the nodes of one `unit` of `page` (whose `scopes` are controller_layout's), where the
    generator's is `theirs`; `split`: the groups that have units of their own. `stand` {widget id:
    the nodes it has now} and `notes` are added to."""
    nodes = unit.nodes
    was = {w["id"]: (w, frame) for w, frame in controller_layout.placed(theirs) if w["id"] in unit.mine}
    now = {w["id"]: (w, frame) for w, frame in controller_layout.placed(unit.page)}
    known = {w["id"] for w, _ in controller_layout.placed(theirs)}
    shown, showed = controller_layout.scopes(unit.page), controller_layout.scopes(theirs)

    def stands(wid, ns):
        stand.setdefault(wid, []).extend(ns)
    both = {t["id"] for t in unit.page.get("tabs", [])} & {t["id"] for t in theirs.get("tabs", [])}
    extra = rig.plans[page["id"]].extra
    here = nodes[(PAGE, theirs["id"])]
    routed = []                                 # a PTZ camera's panels
    for n, group, box in _routed(here[0][5]) if (here[0] is unit.group if unit.group is not None else id(here[0]) not in split) else []:
        held = _held(group, was, nodes)
        if any(i.rstrip("~") in held for i in now):
            routed.append((group, box))
            continue
        for wid in held:                        # none of it here: a page edited before the panel was read (#840)
            del was[wid]
        if not any(i.rstrip("~") in known for i in now):    # nor anything else of the generator's: cleared (#846)
            here[0][5][:] = [c for c in here[0][5] if c is not group and c is not box]
            continue
        notes.append(f'the PTZ camera\'s panel for input {n} on page "{page["id"]}" is not in the page\'s layout: '
                     "it is as the generator made it until the page is regenerated")
    _carried(routed, here, was, now, nodes)
    for group, _, _ in nodes.get((GROUPS, theirs["id"]), ([],))[0] if unit.group is None else []:
        # A tab's panels of the chains its Bus router picks between (touchosc_export._panel_nodes,
        # #889) are the generator's, no widget's: they go with the last of the tab's own (cleared, #846)
        held = _held(group, was, nodes)
        if held and id(group) not in split and not any(i.rstrip("~") in held for i in now):
            group[5][:] = [c for c in group[5] if _name(c) != f"{_name(group)}_chains"]
    for wid, (w, frame) in was.items():
        # the widget, and the "~" parts a tab keeps of it when its tabs aren't edited together
        # (controller_layout.mark_edited): one control for those that show it alike
        parts = [i for i in now if i.rstrip("~") == wid and (shown[i] == [None] or not extra or set(shown[i]) - extra)]
        if not parts:
            _remove(nodes[wid])
            continue
        mine = now[parts[0]]
        old = nodes[wid]
        nodes[wid] = _changed(unit, page, theirs, w, frame, [now[i][0] for i in parts], mine, shown, showed, both, rig, notes,
                              any(_stands(*now[i]) != _stands(*mine) for i in parts)) or old
        for i in parts:
            stands(i, nodes[wid][2])
    for wid, (w, frame) in now.items():
        if wid.rstrip("~") in known:                # but on a tab the user added
            follows = any(isinstance(v, dict) for v in (w.get("bind") or {}).values())
            on = extra if scopes[wid] == [None] and follows else set(scopes[wid]) & extra
            if not on or unit.group is not None:
                continue
            homes = [g for g in _homes(page, w, sorted(on), nodes, theirs["id"]) if set(g[2]) <= extra]
        else:
            homes = _homes(page, w, scopes[wid], nodes, theirs["id"])
        if unit.group is not None:
            homes = [g for g in homes if g[0] is unit.group]
        elif any(id(g[0]) in split for g in homes):
            homes = [g for g in homes if id(g[0]) not in split]
            if not homes:
                continue                            # drawn with the versions of its groups
        if homes or unit.group is None:
            _added(unit, page, theirs, wid, w, frame, homes, shown, routed, rig, stands, notes)
    for group, box in routed:
        for wid in _held(group, was, nodes):
            _apart(nodes[wid], wid, box, here)


def _added(unit, page, theirs, wid, w, frame, homes, shown, routed, rig, stands, notes):
    """Put the nodes of widget `w`, at `frame`, which the generator doesn't make, in each of `homes`
    ([(group, its corner, the tabs it follows)]): a copy of the generator's that plays the same,
    where there is one (`rig.sources`), else a control made for it."""
    maker, nodes, colours, what = rig.maker, unit.nodes, rig.colours, f'"{wid}" on page "{page["id"]}"'
    like, source, named = rig.sources.get(wid, (None, None, None))
    stands(wid, [])
    if w["kind"] == "tab_row" and rig.plans[page["id"]].apart:
        stands(wid, _own_row(w, page, theirs, nodes, frame, colours))
        return
    anew = maker is not None and w["kind"] == "colour_pad" and bool((w.get("settings") or {}).get("popout"))     # its panel goes by its name, beside it
    makes = maker is not None and w.get("bind") and w["kind"] in MAKES and (like is None or anew or _remakes(w, rig.kinds[like]))
    for home, corner, tabs in list(homes):          # a tab's own group: the generator's control of what it plays there, where it has one
        if len(tabs) == 1 and (wid, tabs[0]) in rig.sources and not anew:
            of, entry, _ = rig.sources[(wid, tabs[0])]
            made = _copied(entry, w, frame, (home, corner, []), f"{wid}|{_name(home)}")
            why = _shaped((home, corner, made), _made_as(rig.kinds[of]["kind"]), w, frame, {id(c): _rect(n) for c, n in zip(made, entry[2])})
            _finished((home, corner, made), w, rig.kinds[of], page, colours, tabs, rig.paints(page, tabs))
            if why:
                notes.append(f"{what}: {why}")
            stands(wid, made)
            homes = [g for g in homes if g[0] is not home]
            if not homes:
                return
    if like is None and w["kind"] in ("label", controller_layout.CONTAINER):        # a heading, or a card, of its own
        for home, corner, tabs in homes:
            at, key = [frame[0] - corner[0], frame[1] - corner[1], *frame[2:]], f"{wid}|{_name(home)}"
            if w["kind"] == "label":
                made = layout_controls.heading(_own("made", wid), w, at, key)
            elif (w.get("settings") or {}).get("card"):
                made = layout_controls.card(_bypassed(w, rig) or _own("made", wid) + "_card", at,
                                            _rgb(w.get("colour") or {"role": "tab"}, page, colours, tabs), key, len(tabs) > 1)
                _coloured(made, _rgb(w.get("colour") or {"role": "tab"}, page, colours, tabs), "colour" not in w or w["colour"] == {"role": "tab"})
            else:
                continue                            # it holds its widgets, and nothing is drawn of it
            home[5].extend(made)
            stands(wid, made)
        return
    gone = maker.gone(w, page.get("tabs", [])) if like is None and not makes and maker is not None else None
    if gone:                                        # of any kind: what it plays is gone
        rig.gone[wid] = gone
        for home, corner, _ in homes:
            made = layout_controls.unbound(_own("made", wid), [frame[0] - corner[0], frame[1] - corner[1], *frame[2:]],
                                           f"{wid}|{_name(home)}", rig.gone[wid])
            home[5].extend(made)
            stands(wid, made)
        return
    if like is None and not makes:
        notes.append(f"{what} is not one the generator makes")
        return
    box = next((box for group, box in routed if like in nodes and group is nodes[like][0]), None) if not makes else None
    if box is not None:                             # of a PTZ camera's panel: shown with it
        homes = [(*nodes[like][:2], [])]
    for home, corner, tabs in homes:
        if makes:
            try:
                made = _made(rig, (home, corner, tabs), page, [w], shown, frame, _own("made", wid), f"{wid}|{_name(home)}")
            except ValueError as e:
                notes.append(f"{what}: {e}")
                continue
            home[5].extend(made)
            was, shapes = _made_as(w["kind"]), {id(n): _rect(n) for n in made}
        else:
            made = _copied(source, w, frame, (home, corner, []), f"{wid}|{_name(home)}", named)
            was, shapes = _made_as(rig.kinds[like]["kind"]), {id(c): _rect(n) for c, n in zip(made, source[2])}
        why = _shaped((home, corner, made), was, w, frame, shapes)
        _finished((home, corner, made), w, None if makes else rig.kinds[like], page, colours, tabs, rig.paints(page, tabs))
        if why:
            notes.append(f"{what}: {why}")
        stands(wid, made)
        if box is not None:
            _apart((home, corner, made), wid, box, nodes[(PAGE, theirs["id"])])


# A control added to a Source panel. The page is one for every source,
# its own faders each shown for the inputs that have them; so a control of one source's module, or a
# card of its controls, is shown while the tab's output routes that source. Which one that is goes
# by the patch's wires as they are now, not by anything stored: a rewired source keeps its controls.

def _sourced(drawn, made, maker):
    """`drawn` with "inputs" in the settings of each widget of a Source panel that the generator
    doesn't make and that plays one source alone: the Matrix input it is shown for."""
    pages = []
    for page in drawn["pages"]:
        theirs = made.get(controller_layout.original(page))
        matrices = {t.get("matrix") for t in (theirs or {}).get("tabs", [])}
        if theirs is None or not str(theirs["source"]).startswith("nest:") or len(matrices) != 1 or None in matrices:
            pages.append(page)
            continue
        known = {w["id"] for w, _ in controller_layout.placed(theirs)}
        feeding, widgets = None, []
        for w in page.get("widgets", []):
            played = [] if w["id"].rstrip("~") in known else [
                a for part, _ in controller_layout.placed({"widgets": [w]}) for v in (part.get("bind") or {}).values()
                for a in (v if isinstance(v, dict) else [v])]
            if played and all(isinstance(a, str) and a.startswith("/lumensynth/") for a in played):
                feeding = maker.feeding(*matrices) if feeding is None else feeding
                fed = {tuple(feeding.get(a.split("/")[2], ())) for a in played}
                if len(fed) == 1 and len(first := fed.pop()) == 1:
                    w = copy.deepcopy(w)
                    for part, _ in controller_layout.placed({"widgets": [w]}):
                        part["settings"] = {**(part.get("settings") or {}), "inputs": list(first)}
            widgets.append(w)
        pages.append({**page, "widgets": widgets})
    return {**drawn, "pages": pages}


def _by_source(page, theirs, stand, groups, maker, colours):
    """Put the nodes (`stand`'s) of each widget of `page` that _sourced says goes with a source in a
    group shown for it, where they are in one of `groups`: no bigger than they are, so it takes no
    other control's touches. A dropdown's panel stays outside, over the page. One in a group shown
    for a source already (a PTZ camera's panel) stays as it is: a tab picked is told to the page's
    own controls alone, so a group shown inside that one would never show."""
    if not str(theirs.get("source")).startswith("nest:"):       # its Matrix may be gone from the patch: no source to go by
        return
    known = {w["id"] for w, _ in controller_layout.placed(theirs)}
    tabs = theirs.get("tabs", [])
    panels = []
    shows = {_name(n)[:-len("_routes")] for g in groups for n in g[5] if _name(n).endswith("_routes")}
    groups = [g for g in groups if _name(g) not in shows]
    for w in page.get("widgets", []):
        inputs = (w.get("settings") or {}).get("inputs")
        if w["id"].rstrip("~") in known or not isinstance(inputs, list) or len(inputs) != 1:
            continue
        mine = {id(n) for part, _ in controller_layout.placed({"widgets": [w]}) for n in stand.get(part["id"], [])}
        for home in groups:
            here = [n for n in home[5] if id(n) in mine]
            over = [n for n in here if _name(n).endswith(touchosc_export.PICKS)]
            shown = [n for n in here if not any(n is p for p in over)]
            if not shown:
                continue
            taken = {id(n) for n in here}
            home[5][:] = [n for n in home[5] if id(n) not in taken]
            x, y, wide, high = _union([_rect(n) for n in shown])
            x, y, right, bottom = math.floor(x), math.floor(y), math.ceil(x + wide), math.ceil(y + high)
            name, key = _own("source", w["id"]), f"{w['id']}|{_name(home)}|source"
            colour = _rgb({"role": "tab"}, page, colours, [tabs[0]["id"]])
            for n in shown:
                nx, ny, nw, nh = _rect(n)
                _set(n, "frame", _placed([nx - x, ny - y, nw, nh]))
            e = touchosc_export
            group = touchosc_wire.node_of(e.node("GROUP", name, (x, y, right - x, bottom - y), [
                e.prop("background", "b", False), e.prop("outline", "b", False), e.prop("interactive", "b", True), e.prop("visible", "b", False)]))
            group[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, key))
            group[5].extend(shown)
            home[5] += [maker.routes(name, tabs[0]["matrix"], [t["output"] for t in tabs], inputs[0], (x, y), colour, key), group]
            panels.append((home, over))
    for home, over in panels:                       # over every group put here
        home[5] += over


def _bypassed(card, rig):
    """The name of the box of `card`, one the generator doesn't make: after its Bypass's control
    (BYPASS_SCRIPT finds the card so, and dims it), as that is drawn; None for a card without one."""
    for inner in card["widgets"]:
        if (inner.get("settings") or {}).get("role") == "bypass":
            like, source, _ = rig.sources.get(inner["id"], (None, None, None))
            made = like is None or rig.maker is not None and _remakes(inner, rig.kinds[like])
            return _own("made" if made else _name(source[2][0]), inner["id"]) + "_card"
    return None


def _changed(unit, page, theirs, w, frame, parts, mine, shown, showed, both, rig, notes, differs):
    """Have the control of the generator's widget `w`, which stood at `frame`, stand and be as the
    document's `parts` of it are: `mine`, the first (it, its frame). `differs`: whether they don't
    stand alike. Returns its entry of `nodes` now, or None where it can't be changed (noted)."""
    nodes, maker, wid, what = unit.nodes, rig.maker, w["id"], f'"{w["id"]}" on page "{page["id"]}"'
    popout = (mine[0].get("settings") or {}).get("popout")
    remade = maker is not None and w["kind"] in MAKES and any(_remakes(part, w) or _unnamed(part, w, nodes[wid]) for part in parts)
    remade = remade or maker is not None and popout and (_stands(*mine) != _stands(w, frame) or mine[0].get("label") != w.get("label"))
    if not remade and _on_tabs(unit.page, shown, [part["id"] for part in parts], both) != _on_tabs(theirs, showed, [wid], both) or differs:
        notes.append(f"{what} differs between the tabs that share it")
        return None
    if not remade and not all(_plays_as(part, w) for part in parts):
        notes.append(f"{what} plays something else than the generator's")
    if not all(math.isfinite(v) for v in mine[1]):
        return None
    _as_fader(nodes[wid])
    shapes = {id(n): _rect(n) for n in nodes[wid][2]}
    if _stands(*mine) != _stands(w, frame):
        _move(nodes[wid], frame, mine[1], mine[0])
    home, corner, old = nodes[wid]
    tabs = next((tabs for g, _, tabs in nodes.get((GROUPS, theirs["id"]), ([],))[0] if g is home), [])
    entry = nodes[wid]
    if remade:
        try:
            new = _made(rig, (home, corner, tabs), page, parts, shown, mine[1], re.sub(r"_(picker|swatch)$", "", _called(old[0])), wid, old)
        except ValueError as e:
            notes.append(f"{what}: {e}")
            return None
        if _name_node(old) is None and _plays_as(mine[0], w) and not mine[0].get("label") and _name_node(new) is not None:
            new.remove(_name_node(new))         # one the generator left unnamed, only set otherwise: still so
        at = min(k for k, n in enumerate(home[5]) if any(n is o for o in old))
        gone = {id(n) for n in old}
        over = [n for n in new if _name(n).endswith(touchosc_export.PICKS)]      # a picker's panel: over the page
        home[5][:] = [n for n in home[5][:at]] + [n for n in new if n not in over] + [n for n in home[5][at:] if id(n) not in gone] + over
        entry = (home, corner, new)
        shapes = {id(n): _rect(n) for n in new}
    why = _shaped(entry, _made_as(w["kind"]), mine[0], mine[1], shapes)
    _finished(entry, mine[0], None if remade else w, page, rig.colours, tabs, rig.paints(page, tabs))
    if why:
        notes.append(f"{what}: {why}")
    return entry


# --- the .tosc file of a patch, arranged (scoobiekw/MagicLumenSynth#838)
def count(root):
    """How many nodes tree `root` is, itself one of them: what rule 7's budget counts
    (docs/touchosc-style.md, controller_layout.NODE_BUDGET)."""
    return 1 + sum(count(c) for c in root[5])


def exported(xml, info, section, palette=None, maker=None):
    """The .tosc file File > Export writes: generated layout `xml` and what it holds, `info`
    (touchosc_export.xml_for_patch's, made in `palette`), arranged by `section`, the patch's
    Layout document (None: none), as the served layout is (`arrange`), so a tablet that loads the
    file shows every edit. (bytes, info): `info` with its "controls" the file's own count, and
    "notes": arrange's, what the document has that the file can't show yet. Where the document
    changes nothing (a patch without one, nothing edited, one a newer app wrote) the file is the
    generator's, byte for byte (touchosc_export.for_patch's); and so it is, with a note of why,
    when the layout can't be arranged or written. `maker` as `arrange`'s. Needs nothing else of
    the Host: the app runs it off the Host's lock, as the served layout is arranged."""
    if not controller_layout.changes(section):
        return touchosc_export.packed(xml), {**info, "notes": []}
    try:
        root = touchosc_wire.tree(xml)
        notes = arrange(root, section, palette, maker=maker)
        if touchosc_wire.changed(touchosc_wire.tree(xml), root) == []:
            return touchosc_export.packed(xml), {**info, "notes": notes}
        return touchosc_export.packed(touchosc_wire.xml(root)), {**info, "controls": count(root), "notes": notes}
    except Exception as e:                          # as the served layout does (ServedLayout): the generator's, and why
        log.exception("arranging the TouchOSC layout to export")
        return touchosc_export.packed(xml), {**info, "notes": [f"The patch's controller layout can't be shown: {e}"]}
