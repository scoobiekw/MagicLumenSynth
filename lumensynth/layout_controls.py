"""The controls a patch offers its Layout document (scoobiekw/MagicLumenSynth#688), beyond those
the generator laid out: any parameter of any module, as a widget of a kind that plays it.

- `catalogue` lists them for the builder (layout_builder.py): each module's parameters, what kind
  of widget plays each, and its XY pads.
- `Maker` makes a widget's control for the served tree (layout_tree.arrange) when the generator
  made none for it, or one that plays something else: with touchosc_export's own code, so it
  looks, sends, follows the host and follows its page's tabs as the generator's do.
"""
import re
import types
import uuid

from . import controller_flag
from . import controller_layout
from . import cues
from . import groups
from . import matrix
from . import touchosc_export
from . import touchosc_wire
from .manifest import BYPASS
from .messages import PREFIX

KIND_OF = {"float": controller_layout.FLOATS[0], "choice": "choice", "inputs": "choice", "toggle": "button", "trigger": "button",
           "color": "colour_pad", "text": "text"}   # the kind a parameter of each type is made as
PADS = ("xy", "joystick")
HELD_MOST = 5.0                         # s: the longest a button may ask to be held


# The tempo's buttons, {address: text}: in the Timing popout, but on the strip of a page edited before it (#903)
TEMPO = {address: text for _, text, address in touchosc_export.TEMPO_BUTTONS}
# The cue list's (cues.py), which the generator lays out nowhere: the builder's Library alone has them
CUES = {cues.ADDRESS + word: cues.TRIGGERS[word] for word in ("go", "back")}
PRESSED = {**TEMPO, **CUES}             # the buttons that are the host's own, no module's parameter
CUE_LIST = {"id": cues.FIELD, "label": "Cue list", "short": "Cue list", "group": None, "head": "The show", "pads": [],
            "params": [{"address": address, "name": text, "type": "trigger"} for address, text in CUES.items()]}    # as `catalogue` lists a module


class Unbound(ValueError):
    """What a widget plays isn't in the patch now: its instance or its parameter is gone."""


def plays(kind, type_):
    """Whether a widget of `kind` plays a parameter of `type_` (an entry's of `catalogue`; an XY
    pad's axes are two floats)."""
    if kind in controller_layout.FLOATS or kind == "xy":
        return type_ == "float"
    return type_ is not None and KIND_OF.get(type_) == kind


def _address(inst, p):
    return touchosc_export.PARAM_ADDRESS.format(instance=inst.id, param=p.id)


def _split(address):
    """(instance id, parameter id) of an address "/lumensynth/<instance>/<param>", or None."""
    words = str(address).split("/", 3)
    return (words[2], words[3]) if len(words) == 4 and "/" + words[1] == PREFIX and words[3] else None


def catalogue(patch, instances):
    """What the patch offers: [{"id": the instance's, "label": its Group's name and its short label,
    "short": its short label alone, "group": its Group's {"id", "name"}, or None,
    "params": [{"address", "name", "type": float, choice, inputs (a Router's), toggle, trigger,
    color or text, "choices": a choice's, in the order its row has them, or "steps" (inputs)}],
    "pads": [{"kind": xy or joystick, "name", "x", "y": addresses}]}], every module of the patch in
    its order, whether the generator laid it out or not (on_controller says what it does, not what a
    widget may bind)."""
    pp = touchosc_export._Patch(patch, instances)
    out = []
    for inst in instances.values():
        params = []
        for p in inst.manifest.parameters:
            type_ = touchosc_export._kind(inst, p)
            entry = {"address": _address(inst, p), "name": _name(pp, (inst, p)), "type": type_}
            if type_ in ("choice", "inputs"):
                steps = [c for c, _ in touchosc_export._steps(pp.marked(touchosc_export.Slot(p.id, "", [(inst, p)])))]
                entry.update({"choices": steps} if type_ == "choice" else {"steps": len(steps)})
            params.append(entry)
        if not params:
            continue
        pads = []
        for a in inst.manifest.parameters:
            other = touchosc_export.XY_PAIRS.get(a.id) or (a.id[:-1] + "y" if a.id.endswith("x") else None)
            b = inst.manifest.parameter(other) if other else None
            if b is not None and touchosc_export.xy_pair((inst, a), (inst, b)):
                stick = touchosc_export.is_joystick([(inst, a)], [(inst, b)])
                x, y = ((f"{_address(inst, p)}_speed" if stick else _address(inst, p)) for p in (a, b))
                pads.append({"kind": "joystick" if stick else "xy", "name": f"{_name(pp, (inst, a))} / {_name(pp, (inst, b))}", "x": x, "y": y})
        group = pp.by_id.get(pp.group_of.get(inst.id))
        label = pp.short(inst.id)
        name = str((group or {}).get("name") or "")
        out.append({"id": inst.id, "label": f"{name} · {label}" if name and not label.lower().startswith(name.lower()) else label,
                    "short": label, "group": {"id": group["id"], "name": name or group["id"]} if group else None, "params": params, "pads": pads})
    return out


def wholes(patch, instances, modules):
    """What the builder adds whole, each Group then each module of `modules` (`catalogue`'s): [{"id",
    "kind": "group" or "module", "label", "title": what its card is headed, "follow": the address
    the host sends that name on, "binds": [what each of its controls plays, {"address"} or a pad's
    {"x", "y"}], "bypass": the address of a module's Bypass, or None}]. What comes with one is what
    on_controller leaves on (controller_flag.py): a Group's Controls, a module's parameters but
    those its module hides. Two numbers a pad plays are one control. One left with nothing isn't
    offered."""
    pp, has, out = touchosc_export._Patch(patch, instances), {m["id"]: m for m in modules}, []

    def whole(id_, kind, label, params, bypass=None):
        kept = {_address(inst, p) for inst, p in params}
        pads, played = {}, set()                    # {its first address: the pad's bind}
        for m in modules:
            for pad in m["pads"]:
                two = [pad[k].removesuffix("_speed") if pad["kind"] == "joystick" else pad[k] for k in ("x", "y")]
                if kept.issuperset(two) and not played & set(two):
                    pads[two[0]] = {"x": pad["x"], "y": pad["y"]}
                    played |= set(two)
        order = list(dict.fromkeys(a for a in (_address(inst, p) for inst, p in params) if a != bypass))
        binds = [pads.get(a) or {"address": a} for a in order if a in pads or a not in played]
        if binds or bypass:
            out.append({"id": id_, "kind": kind, "label": label, "title": pp.short(id_), "binds": binds, "bypass": bypass,
                        "follow": touchosc_export.SHORT_LABEL.format(instance=id_)})
    for g in pp.groups:
        params = [pp.resolve(*c["param"]) for c in g.get("controls", []) if groups.on_controller(c)]
        whole(g["id"], "group", str(g.get("name") or g["id"]), [ip for ip in params if ip is not None])
    for iid, m in has.items():
        inst = instances[iid]
        off = controller_flag.off(inst.manifest, inst.extra)
        params = [(inst, p) for p in inst.manifest.parameters if p.id not in off and not p.hidden]
        whole(iid, "module", m["label"], params, next((_address(*ip) for ip in params if ip[1].id == BYPASS.id), None))
    return out


def by_address(modules):
    """{address: its entry} of a `catalogue`."""
    return {p["address"]: p for m in modules for p in m["params"]}


def _name(pp, ip):
    """What a control of the parameter `ip` is called: its Control's name, else its own."""
    inst, p = ip
    return pp.control_names.get((inst.id, p.id)) or p.name or touchosc_export._readable(p.id)


def _set(n, key, value):
    n[2][:] = [[kind, k, value if k == key else v] for kind, k, v in n[2]]


def _get(n, key):
    return next((v for _, k, v in n[2] if k == key), None)


class Maker:
    """Makes controls for a patch as it is now (its `instances`, and its values as `saved`: what
    touchosc_export.xml_for_patch takes). It reads the running instances: under the host's lock."""

    def __init__(self, patch, instances, saved=None, thumbs=False):
        self.pp = touchosc_export._Patch(patch, instances, saved, thumbs)

    def gone(self, widget, tabs=()):
        """The address, or the Matrix, that `widget` plays when nothing it plays is in the patch,
        else None. `tabs`: its page's: a Source panel control ("{matrix}") plays their Matrix's outputs."""
        named = [m for m in ((widget.get("settings") or {}).get("matrix"), (widget.get("bind") or {}).get("matrix")) if isinstance(m, str)]
        ids = [m for m in named if not m.startswith("{")] or [t["matrix"] for t in tabs if named and t.get("matrix")]
        if ids:
            return None if any(i in self.pp.instances for i in ids) else ids[0]
        played = controller_layout.addresses(widget)
        if not played or any(a in PRESSED for a in played) or any(self.pp.resolve(*where) for where in map(_split, played) if where):
            return None
        return played[0]

    def feeding(self, matrix_id):
        """{the id of an instance: the numbers of the inputs of Matrix `matrix_id` it plays into}: the
        instance wired to one, and the other members of its Group, as the Source panel's own faders
        go by. Not of an input the Matrix feeds back into (a Re-entry: the composition's, say)."""
        inst = self.pp.instances.get(matrix_id)
        if inst is None:
            return {}
        loops = {n for ns in matrix.feedback(inst, self.pp.instances, every_route=True).values() for n in ns}
        out = {}
        for p in inst.manifest.inputs:
            source = inst.wires.get(p.id)
            if source is None or p.number in loops or source[0] not in self.pp.instances:
                continue
            gid = self.pp.group_of.get(source[0])
            for iid in self.pp.by_id[gid]["members"] if gid is not None and gid != self.pp.group_of.get(matrix_id) else [source[0]]:
                out.setdefault(iid, []).append(p.number)
        return out

    def routes(self, name, matrix_id, outputs, number, at, colour, key):
        """The node that shows group `name`, beside it, while the output of the tab picked (`outputs`,
        a tab each) of Matrix `matrix_id` routes input `number`: a PTZ camera's panel's (CAMERA_SCRIPT)."""
        e, targets = touchosc_export, self.pp.instances[matrix_id].values.targets
        crosspoints = [e.PARAM_ADDRESS.format(instance=matrix_id, param=o) for o in outputs]
        routed = " ".join(f"{a}={int(round(targets[o]))}" for a, o in zip(crosspoints, outputs))
        n = touchosc_wire.node_of(e.node(
            "BOX", name + "_routes", (*at, 1, 1),
            [e.prop("color", "c", colour), e.prop("background", "b", False), e.prop("interactive", "b", False), e.prop("visible", "b", False),
             e.prop("tag", "s", f"{routed}\ninput {number}"), e.prop("script", "s", e.CAMERA_SCRIPT)],
            messages="".join(e.osc(a, "ANY", receive=True, send=False) for a in crosspoints)))
        n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{key}"))
        return n

    def _params(self, kind, binds, field):
        """The (instance, parameter) that `field` of each of `binds` names, None where it is None or
        what it names is gone. Raises Unbound when all are, ValueError for one `kind` can't play."""
        out = []
        for bind in binds:
            where = _split(bind[field]) if bind and bind.get(field) else None
            if where and kind == "joystick":        # it is made of the pan and the tilt whose speeds it plays
                where = where[0], where[1].removesuffix("_speed")
            ip = self.pp.resolve(*where) if where else None
            type_ = touchosc_export._kind(*ip) if ip else None
            if ip and not (plays(kind, type_) or kind == "joystick" and touchosc_export.joystick(ip)):
                raise ValueError(f"a {kind.replace('_', ' ')} can't play {bind[field]}")
            out.append(ip)
        if not any(out):
            raise Unbound(next((str(b[field]) for b in binds if b and b.get(field)), "nothing"))
        return out

    def make(self, name, widget, binds, frame, colour, key="", inside=None, size=None):
        """The nodes (touchosc_wire.tree's) of a control named `name` that plays `binds`, one entry
        for each tab its page's group follows ({"address"}, or {"x", "y"}; None: hidden there), for
        `widget` of the document: its kind (a float's is made a fader: layout_tree makes it the
        rest), its settings and its label, standing at `frame` in its group. The control is first, its
        name's label (<name>_name, or a button's <name>_label) after it. `key` tells its nodes' ids
        from any other control's; `inside`: a button's name in it, or under it (None: where it fits);
        `size`: its group's, which the panel a colour's button opens covers (a dropdown's opens over
        the top PAGE_H of its page, where pages edited so far have it).
        Raises Unbound when nothing it plays is in the patch, ValueError when its kind can't play it."""
        e, settings = touchosc_export, widget.get("settings") or {}
        if widget["kind"] == "button" and any(b and b.get("address") in PRESSED for b in binds):
            return self._pressed(name, widget, [b and b.get("address") for b in binds], frame, colour, key)
        kind = "fader" if widget["kind"] in controller_layout.FLOATS else widget["kind"]
        off = kind == "button" and bool(settings.get("off"))        # a grid's Bypass: a choice's OFF as a button
        slots = [self._slot(name, self._params("choice" if off else kind, binds, f), widget) for f in (("x", "y") if kind in PADS else ("address",))]
        slot = slots[0]
        x, y, w, h = (int(round(v)) for v in frame)
        frame, size = (x, y, w, h), tuple(int(round(v)) for v in size) if size else (e.SIZE[0], e.PAGE_H)
        follow = e._follow(slots, [s.text for s in slots])
        text = slot.text if len(slots) == 1 or widget.get("label") else " / ".join(s.text for s in slots)
        if kind == "fader":
            nodes = [e._fader_nodes(self.pp, name, slot, frame, colour, spring=bool(settings.get("spring"))),
                     e._under(name, text, (x - e.NAME_OVER, y + h - e.LABEL_H, w + 2 * e.NAME_OVER, e.LABEL_H), follow)]
        elif kind in PADS:
            nodes = [e._xy_nodes(self.pp, name, *slots, frame, colour), e._under(name, text, (x, y + h, w, e.LABEL_H), follow)]
        elif kind == "choice":
            if len(set(slot.addresses())) == 1 and e._crosspoint(*slot.params[0]):
                slot = e.Slot(slot.key, slot.text, slot.params[:1], slot.names)     # one crosspoint on every tab: its row holds to confirm a Feedback one
            if settings.get("popout"):
                slot.popout = True
                told = settings.get("choices")
                bare = e._offable(slot) and isinstance(told, list) and e.OFF not in told     # its Off a button of its own
                nodes = (e._picker_nodes(self.pp, name, slot, frame, colour, None if bare else text)
                         + [e._picker_panel(self.pp, name, slot, frame, colour, bare=bare)])
                nodes = [touchosc_wire.node_of(n) for n in nodes]
                for n in nodes:
                    n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{key}"))
                return nodes
            nodes = e._row_nodes(self.pp, name, slot, frame, colour, named=False)
            nodes.append(e.label(name + "_name", text, (x, y - e.HEAD_H, w, e.HEAD_H), 12, follow=follow))
        elif kind == "colour_pad":
            nodes = ([*e._swatch_nodes(name, slot, frame, text, follow), e._swatch_panel(self.pp, name, slot, frame, colour, size)]
                     if settings.get("popout")
                     else e.colour_nodes(name, slot, frame, colour, text, follow, picker=bool(settings.get("picker"))))
        elif kind == "text":                        # shown, not typed: what the parameter says now
            shown = e.partial("VALUE", "STRING", "text")
            nodes = [e.node("LABEL", name, frame, [e.prop("outline", "b", True), e.prop("textSize", "i", 14 if h < 40 else 18),
                                                   e.prop("interactive", "b", False), e.prop("background", "b", False)]
                            + e._shared_props(slot, e.COLOURS["text"]) + e._script(slot, e.COLOUR_SCRIPT if len(slot.params) > 1 else ""),
                            values=e.value("text", ""),
                            messages=e._blocks(slot.addresses(), lambda a, on: e.osc(a, "ANY", shown, receive=True, send=False, enabled=on))),
                     e._under(name, text, (x, y + h, w, e.LABEL_H), follow)]
        elif off:                                   # of no grid here: that one follows the host
            nodes = e._off_nodes(name, "-", slot, e._steps(slot, True)[0][0], frame, colour,
                                 text if settings.get("popout") else None)     # over a dropdown: its label
        else:
            nodes = self._button(name, slot, frame, colour, settings, text, follow, inside)
        nodes = [touchosc_wire.node_of(n) for n in nodes]
        if slot.params[0] is None:                  # as _item_nodes hides them, till a tab that has it is picked
            for n in nodes:
                _set(n, "visible", False)
        first = nodes[0]
        if kind in ("fader", "xy") and settings.get("double_tap") != "reset":
            _set(first, "script", (_get(first, "script") or "").replace(e.DOUBLE_TAP_SCRIPT, ""))
        if kind == "button" and settings.get("mode") == "momentary":
            _set(first, "buttonType", 0)            # a toggle that is on only while it is pressed
        for n in nodes:
            n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{key}"))
        return nodes

    @staticmethod
    def _pressed(name, widget, addresses, frame, colour, key):
        """The nodes of a button of the host's own (PRESSED) and its name in it: `addresses`, what it
        sends on each tab its group follows (None: it is hidden there)."""
        e, at, each = touchosc_export, tuple(int(round(v)) for v in frame), types.SimpleNamespace(params=addresses)
        text = str(widget.get("label") or "") or next(PRESSED[a] for a in addresses if a in PRESSED)
        nodes = [touchosc_wire.node_of(n) for n in (
            e.node("BUTTON", name, at, e._shared_props(each, colour) + [e.prop("buttonType", "i", 0)] + e._script(each),
                   values=e.value("x", 0) + e.value("touch", "false"), messages=e._blocks(addresses, lambda a, on: e.osc(a, "RISE", enabled=on))),
            e.label(name + "_label", text, at, 16))]
        for n in nodes:
            n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{key}"))
            if addresses[0] is None:
                _set(n, "visible", False)
        return nodes

    def _slot(self, name, params, widget):
        """The generator's Slot for `params`: called the widget's label, else what they are called
        alike, following their Controls' names."""
        own = str(widget.get("label") or "")
        names = [self.pp.named(ip) for ip in params]
        followed = not own and all(n is not None for n, ip in zip(names, params) if ip is not None)
        text = own or touchosc_export._common([_name(self.pp, ip) for ip in params if ip is not None])
        return self.pp.marked(touchosc_export.Slot(name, text, params, names if followed else None))

    def _button(self, name, slot, frame, colour, settings, text, follow, inside):
        """A toggle's or a Trigger's button and its name: in it where it fits (or `inside`), else
        under it. With `hold`, one that acts once held so long (HOLD_SCRIPT); a `bypass`, its
        module's: the look of one."""
        e, (x, y, w, h) = touchosc_export, frame
        hold = settings.get("hold")
        hold = min(float(hold), HELD_MOST) if isinstance(hold, (int, float)) and not isinstance(hold, bool) and hold > 0 else 0
        bypass = settings.get("role") == "bypass"
        extra = e.BYPASS_SCRIPT if bypass and not hold else ""
        if hold:
            out = self._held(name, slot, frame, colour, hold)
        else:
            out = e._button_nodes(name, slot, frame, colour, extra=extra)
        if inside is None:
            inside = bypass or w >= e.TEXT_PX[11] * len(text)
        if inside:
            size = 14 if w >= e._fits(text) else e._size_for(text, w, (11, 9, 8, 7))
            named = e.label(name + "_label", text, frame, size, follow=None if extra else follow)
            out.insert(1, named.replace(e.prop("outline", "b", False), e.prop("outline", "b", False) + e.prop("outlineStyle", "i", 0))
                       if extra else named)
        else:
            out.insert(1, e._under(name, text, (x, y + h, w, e.LABEL_H), follow))
        return out

    def _held(self, name, slot, frame, colour, seconds):
        """A button that acts once held for `seconds` (HOLD_SCRIPT), and the ring that fills
        meanwhile: its messages, one per target (two for a Take: it blinks), only receive."""
        e, (x, y, w, h) = touchosc_export, frame
        toggle = slot.kind == "toggle"
        pending = not toggle and e.armable(*slot.present[0])
        addresses = slot.addresses()
        messages = e._blocks(addresses, lambda a, on: e.osc(a, "ANY", receive=True, send=False, enabled=on) + (
            e.osc(a + e.PENDING, "RISE", receive=True, send=False, enabled=on) if pending else ""))
        word = f"hold:{seconds:g}:{'toggle' if toggle else 'press'}:" + "|".join(a or "-" for a in addresses)
        side = max(8, min(e.BUTTON, w, h) - 8)
        return [e.node("BUTTON", name, frame, e._shared_props(slot, colour, word=word) + [e.prop("buttonType", "i", 0)]
                       + e._script(slot, (e.ARMED_SCRIPT if pending else "") + e.HOLD_SCRIPT),
                       values=e.value("x", 0) + e.value("touch", "false"), messages=messages),
                e.node("RADIAL", name + "_ring", (x + (w - side) // 2, y + (h - side) // 2, side, side),
                       [e.prop("color", "c", (1.0, 1.0, 1.0)), e.prop("interactive", "b", False),
                        e.prop("background", "b", False), e.prop("grid", "b", False)], values=e.value("x", 0))]


def heading(name, widget, frame, key=""):
    """The node of a heading the generator doesn't make: its text, or the name it follows (its
    settings' "follow", an address the host sends a name on)."""
    e, settings, frame = touchosc_export, widget.get("settings") or {}, tuple(int(round(v)) for v in frame)
    text, follow = str(settings.get("text") or ""), settings.get("follow")
    size = settings.get("size")
    follow = e.followed([[(follow, text, "")]], [text]) if isinstance(follow, str) else None
    n = touchosc_wire.node_of(e.label(name, text, frame, size if isinstance(size, int) and not isinstance(size, bool) and size > 0 else 14, follow=follow))
    n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{key}"))
    return [n]


def card(name, frame, colour, key="", follows=False):
    """The nodes of a card the generator doesn't make, `name` its first box's: the boxes of one of
    the generator's (touchosc_export._card_nodes), its shade and its hatch, which its Bypass finds by
    their names. `follows`: it takes its page's picked tab's colour."""
    e, frame = touchosc_export, tuple(int(round(v)) for v in frame)
    script = [e.prop("script", "s", e.CARD_SCRIPT)] if follows else []
    still, under = [e.prop("interactive", "b", False)], e._under_head(frame)
    made = [e.node("BOX", name, frame, [e.prop("color", "c", (*colour[:3], e.CARD_FILL)), e.prop("background", "b", True),
                                        e.prop("outline", "b", False)] + still + script),
            e.node("BOX", name + "_edge", frame, [e.prop("color", "c", (*colour[:3], e.CARD_EDGE)), e.prop("background", "b", False),
                                                  e.prop("outline", "b", True), e.prop("outlineStyle", "i", 0)] + still + script)]
    if under[3] > 0:
        made += [e.node("BOX", name + "_shade", under, [e.prop("color", "c", e.SHADE), e.prop("background", "b", True), e.prop("outline", "b", False),
                                                        e.prop("visible", "b", False)] + still)]
    nodes = [touchosc_wire.node_of(n) for n in made]
    for n in nodes:
        n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{key}"))
    return nodes


def _lines(text, width, height):
    """(The text size, its lines) `text`, an address, reads best at in `width` x `height`: broken
    after a "/" or a "_" where it is too long for one line, each line a label of its own."""
    e, sizes = touchosc_export, (11, 9, 8, 7)
    parts = re.findall(r"[^/_]*[/_]|[^/_]+", text)
    for size in sizes:
        lines = [""]
        for part in [text] if len(text) * e.TEXT_PX[size] <= width else parts:
            if lines[-1] and len(lines[-1] + part) * e.TEXT_PX[size] > width:
                lines.append("")
            lines[-1] += part
        if size == sizes[-1]:                       # narrower than a word: broken anywhere
            most = max(1, int(width // e.TEXT_PX[size]))
            lines = [line[k:k + most] for line in lines for k in range(0, len(line), most)]
        if all(len(line) * e.TEXT_PX[size] <= width for line in lines) and (len(lines) == 1 or len(lines) * (size + 3) <= height):
            return size, lines
    return sizes[-1], [text]


def unbound(name, frame, key="", address=""):
    """What stands where a widget is whose binding is gone: a grey box that plays nothing, the
    `address` it played in it, there until that comes back."""
    e, frame = touchosc_export, tuple(int(round(v)) for v in frame)
    x, y, w, h = frame
    size, lines = _lines(str(address).removeprefix("/lumensynth/") or "Unbound", w, h)
    high = size + 3
    top = y + (h - high * len(lines)) // 2
    at = [frame] if len(lines) == 1 else [(x, top + k * high, w, high) for k in range(len(lines))]
    nodes = [touchosc_wire.node_of(n) for n in (
        e.node("BOX", name, frame, [e.prop("color", "c", (0.45, 0.45, 0.5, 0.3)), e.prop("background", "b", True),
                                    e.prop("outline", "b", True), e.prop("interactive", "b", False)]),
        *(e.label(name + "_label" + (str(k + 1) if k else ""), text, f, size) for k, (text, f) in enumerate(zip(lines, at))))]
    for n in nodes:
        n[0] = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{n[0]}|{key}|unbound"))
    return nodes
