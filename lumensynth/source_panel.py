"""The Source panel made of Blocks (layout_blocks.py, scoobiekw/MagicLumenSynth#936): the buttons that pick a source, the
Salvos, and what the source picked plays, a panel for each kind of source that touchosc_export.ROUTED_SCRIPT shows and points.

Off: nothing the app ships turns ON, so every layout has touchosc_export's own (_nest_nodes). With it on, a page the user
has edited keeps that one, since the edits are to its controls.

A panel's Blocks: "play", its faders and pads; "pick", its buttons and choices; "presets", a PTZ camera's; "colors". They
hold what is marked for performance, then as much of the source's other controls as the page has room for."""
import dataclasses

from . import controller_flag
from . import controller_layout
from . import groups
from . import layout_blocks
from . import manifest
from . import matrix
from . import touchosc_export as tx
from .layout_blocks import Block
from .layout_blocks import Control

ON = False

KINDS = {"choice": "choice", "toggle": "button", "trigger": "button", "color": "color"}      # a float is a fader or a pad
ITEMS = {"fader": "fader", "rocker": "fader", "xy": "xy", "joystick": "xy", "button": "take", "color": "colour",
         "dropdown": "picker", "choice": "program"}         # how touchosc_export draws each
PADS = ("xy", "joystick")
HOST_ADDED = (manifest.BYPASS.id, manifest.HALF_SIZE.id)    # on every module, no source's own
NAME_H = layout_blocks.NAMED                                # a choice's name, over its steps


def drawn(patch, mid):
    """Whether the Source panel of Matrix `mid` is made of Blocks: with ON, unless the user edited it."""
    pages = (controller_layout.of(patch) or {}).get("pages") or []
    return ON and not controller_layout.edited({"pages": [p for p in pages if controller_layout.original(p) == f"nest:{mid}"]})


@dataclasses.dataclass(frozen=True)
class Played:
    """A control a source has: its layout_blocks Control, the id of the Block it goes in, whether it is marked for
    performance, and what it plays, [(name, (instance, parameter))]: one, or a pad's X and Y."""
    control: Control
    block: str
    marked: bool
    plays: tuple

    @property
    def like(self):
        """What it has in common with another source's, for the two to be one control."""
        return self.control, self.block, self.marked, tuple((name, tuple(p.choices or ())) for name, (_, p) in self.plays)


def _slot(pp, key, name, params):
    slot = tx.Slot(key, name, params, [pp.named(ip) for ip in params])
    slot.whole = True                                       # no heading says whose it is
    slot.reveal = any((ip[0].id, ip[1].id) in pp.reveals for ip in slot.present)
    return slot


def source_controls(pp, inst, port):
    """What the source on Matrix `inst`'s input `port` has for the controllers, [(key, name, (instance, parameter), marked)]:
    the Controls of the Group it is from, or its module's parameters, those marked for performance first."""
    fed = pp.instances.get((inst.wires.get(port) or (None,))[0])
    if fed is None:
        return []
    gid = pp.group_of.get(fed.id)
    if gid is not None and gid != pp.group_of.get(inst.id):
        found = [(c["id"], c.get("name"), pp.resolve(*c["param"])) for c in pp.by_id[gid].get("controls", []) if groups.on_controller(c)]
    else:
        ids = dict.fromkeys([*tx._marked(fed), *(p.id for p in fed.manifest.parameters if not p.hidden and p.id not in HOST_ADDED)])
        found = [(pid, fed.manifest.parameter(pid).name, pp.resolve(fed.id, pid)) for pid in ids
                 if controller_flag.shown(fed.manifest, fed.extra, pid)]
    found = [(key, name or tx._readable(key), ip) for key, name, ip in found if ip is not None and ip[1].type in tx.CONTROLS
             and not ip[1].takes and (ip[0].id, ip[1].id) not in pp.switches]
    marked = {(ip[0].id, pid) for _, _, ip in found for pid in tx._marked(ip[0])}
    marked |= {(iid, f"{pid}_opacity") for iid, pid in marked if pp.resolve(iid, pid)[1].type == "color"}      # a colour's goes with it
    return [(key, name, ip, (ip[0].id, ip[1].id) in marked) for key, name, ip in found]


def played(pp, inst, port):
    """([Played] of the source on `port`: the marked, then its others, those nearest the marked first; the PTZ camera whose
    presets it has, or None)."""
    found = source_controls(pp, inst, port)
    near = {(ip[0].id, ip[1].group) for _, _, ip, marked in found if marked}
    homes = {iid for iid, _ in near}
    found.sort(key=lambda f: (not f[3], not f[3] and (f[2][1].shown_by is not None, (f[2][0].id, f[2][1].group) not in near,
                                                      f[2][0].id not in homes)))
    camera = tx.preset_camera(tx.nest_items([(name, ip) for _, name, ip, marked in found if marked])[1])
    if camera is not None:                                  # its preset buttons stand for these
        found = [f for f in found if f[2][0] is not camera or f[2][1].id not in tx.NEST_CAMERA_LEAVES]
    colours = {(ip[0].id, f"{ip[1].id}_opacity") for _, _, ip, _ in found if ip[1].type == "color"}
    out = []
    for marked in (True, False):
        some = [(key, name, ip) for key, name, ip, m in found if m == marked]
        beside = [f for f in some if (f[2][0].id, f[2][1].id) in colours]
        faders, pads = tx.nest_items([(f, f[2]) for f in some if f[2][1].type == "float" and f not in beside], len(some))
        pieces = [((f,), "rocker" if tx.is_camera_rocker(f[2]) else "fader", "play") for f, _ in faders]
        pieces += [((x, y), "joystick" if tx.is_joystick([x[2]], [y[2]]) else "xy", "play") for (x, _), (y, _) in pads]
        pieces += [((f,), KINDS.get(f[2][1].type, "fader"), "colors" if f in beside or f[2][1].type == "color" else "pick")
                   for f in some if f in beside or f[2][1].type != "float"]
        place = {f[0]: k for k, f in enumerate(some)}
        for what, kind, block in sorted(pieces, key=lambda piece: min(place[f[0]] for f in piece[0])):
            key, name, ip = what[0]
            steps = tx._steps(_slot(pp, key, name, [ip])) if kind == "choice" else []
            control = Control(key, kind, name, len(steps), max(len(t) for t in [name, *(t for _, t in steps)][bool(steps):]))
            out.append(Played(control, block, marked, tuple((name, ip) for _, name, ip in what)))
    return out, camera


def blocks(found, camera, own_page):
    """(the Blocks of a source with the controls `found`, holding the marked ones; [(block id, Control)], the others). `own_page`:
    the source is a Group, whose own page has what is marked past the rig's 14 faders."""
    faders = [p for p in found if p.marked and p.block == "play"]
    past = faders[tx.NEST_FADERS:] if own_page else []
    held = [p for p in found if p.marked and p not in past]

    def block(bid, **settings):
        return Block(bid, "source", tuple(p.control for p in held if p.block == bid), bare=True, **settings)
    made = [block("play", size="large", priority=2, button_in="pick"), block("pick", size="small", priority=3),
            block("colors", title="Colors", priority=1, button_in="pick")]
    if camera is not None:
        made.append(Block("presets", "source", tuple(Control(f"preset{k}", "button") for k in range(1, tx.NEST_PRESETS + 1)),
                          arrange=layout_blocks.GRID, columns=tx.NEST_PRESET_COLUMNS, size="tight", priority=2, bare=True, button_in="pick"))
    return made, [(p.block, p.control) for p in found if p not in held]


class _Panel:
    """The panel `name`, a group of `size`, of the sources that `found` and `cameras` give: for each what it plays (Played),
    alike, and its PTZ camera or None. Each is a target of the controls they share, as a tab is on a page tabs share."""

    def __init__(self, pp, name, colour, size, found, cameras):
        self.pp, self.name, self.colour, self.size = pp, name, colour, size
        self.targets = found + [None] * (len(found) == 1)   # one more, so that a lone source's follow the tab's colour too
        self.cameras = {k: c for k, c in enumerate(cameras, 1) if c is not None}
        self.place = {p.control.id: k for k, p in enumerate(found[0])}

    def nodes(self, some, spare):
        """The panel's: the Blocks `some`, with what fits of `spare`."""
        width, height = self.size
        area, top = (tx.MARGIN, 0, width - 2 * tx.MARGIN, height), tx.BUTTON + 2 * tx.GAP
        self.opened = (tx.MARGIN, top, area[2], height - top - tx.MARGIN)       # a popout's controls: under its name and its Close
        some = [part for b in some for part in layout_blocks.cut(b, self.opened)]
        some = [dataclasses.replace(b, controls=tuple(sorted(b.controls, key=lambda c: c.kind in PADS)))      # pads after the faders
                for b in layout_blocks.filled(some, spare, area)]
        return self.laid(some, area)

    def laid(self, some, area):
        """`some` Blocks in `area`: their nodes, then what opens over them."""
        frames, at, popouts = layout_blocks.arrange(some, area)
        out, over = [], []
        for b in some:
            if b.id in popouts:
                own, opens = self.popout(b, frames[b.id])
                out, over = out + own, over + opens
            for c in b.controls if b.id not in popouts else ():
                own, opens = self.control(b, c, at[b.id, c.id])
                out, over = out + own, over + opens
        return out + over

    def control(self, block, c, frame):
        """(the nodes of a control, what opens over the panel for it)."""
        if block.id.startswith("presets"):
            return tx.preset_button(self.name, int(c.id.removeprefix("preset")), frame, self.colour,
                                    [f"-={k}" for k in range(1, len(self.targets) + 1)], self.cameras), []
        k = self.place[c.id]
        slots = [_slot(self.pp, c.id + "_y" * axis, name, [t and t[k].plays[axis][1] for t in self.targets])
                 for axis, (name, _) in enumerate(self.targets[0][k].plays)]
        name, (x, y, w, h) = f"{self.name}_{c.id}", frame
        out, over = [], []
        if c.shown == "choice":
            out.append(tx.label(f"{name}_name", c.name, (x, y, w, NAME_H), 12, follow=tx._follow(slots, [c.name])))
            frame = (x, y + NAME_H, w, h - NAME_H)
        out += tx._item_nodes(self.pp, self.name, (ITEMS[c.shown], *slots), frame, self.colour)
        if c.shown == "dropdown":
            over = [tx._picker_panel(self.pp, name, slots[0], frame, self.colour, self.size)]
            out = [n.replace(_script(tx.TIMING_SCRIPT), _script(tx.TIMING_SCRIPT + tx.CARD_SCRIPT)) for n in out]    # in the tab's colour
        return out, over

    def popout(self, block, frame):
        """(the button of a Block that is a popout; what it opens, over the whole panel)."""
        name, title = f"{self.name}_{block.id}", block.title or "More"
        panel, (w, h) = f"{name}_popout", self.size

        def button(name, text, frame):
            return [tx.node("BUTTON", name, frame, [tx.prop("color", "c", self.colour), tx.prop("buttonType", "i", 0), tx.prop("tag", "s", panel),
                                                    _script(tx.TIMING_SCRIPT + tx.CARD_SCRIPT)],
                            values=tx.value("x", 0) + tx.value("touch", "false")), tx.label(f"{name}_label", text, frame, 15)]
        dark = [tx.prop("color", "c", tx.PANEL_COLOUR), tx.prop("outline", "b", False)]
        kids = [tx.node("BUTTON", f"{panel}_shield", (0, 0, w, h), [*dark, tx.prop("buttonType", "i", 0), tx.prop("background", "b", False)],
                        values=tx.value("x", 0) + tx.value("touch", "false")),       # what is under it takes no touch
                tx.node("BOX", f"{panel}_back", (0, 0, w, h), [*dark, tx.prop("interactive", "b", False), tx.prop("background", "b", True)]),
                tx.label(f"{panel}_heading", title, (tx.MARGIN, tx.GAP, w - 3 * tx.MARGIN - tx.TAKE_W, tx.BUTTON), 16),
                *button(f"{panel}_close", "Close", (w - tx.MARGIN - tx.TAKE_W, tx.GAP, tx.TAKE_W, tx.BUTTON)),
                *self.laid([dataclasses.replace(block, show=layout_blocks.PAGE)], self.opened)]
        return button(name, title, frame), [_group(panel, (0, 0, w, h), False, kids)]


def _script(text):
    return tx.prop("script", "s", text)


def _group(name, frame, shown, children):
    return tx.node("GROUP", name, frame, [tx.prop("background", "b", False), tx.prop("interactive", "b", True),
                                          tx.prop("visible", "b", shown)], children=children)


def nodes(pp, name, inst, ports, colour):
    """The controls of the Source panel, page `name`, for Matrix `inst`, played by the slot tabs of its outputs `ports`
    (in tab order), as touchosc_export._nest_nodes'."""
    crosspoints = [tx.PARAM_ADDRESS.format(instance=inst.id, param=port) for port in ports]
    routed = [int(round(inst.values.targets[port])) for port in ports]
    re_entries = tx.nest_re_entries(pp, inst, ports)
    many = tx.NEST_GRID ** 2 + len(re_entries)
    columns = max(tx.NEST_GRID, -(-many // (tx.NEST_GRID + 1)))
    salvos = bool(matrix.salvos(inst) or matrix.filter_sets(inst))

    def block(bid, *controls, **settings):
        return Block(bid, f"picks:{inst.id}", controls, size=layout_blocks.FILL, bare=True, **settings)
    page = [block("sources", *(Control(str(k), "place") for k in range(many)), arrange=layout_blocks.GRID, columns=columns),
            *[block("salvos", Control("salvos", "strip"))] * salvos, block("panel", Control("panel", "panel"))]
    top = tx.TOP_H + tx.MARGIN - tx.NEST_Y
    _, at, _ = layout_blocks.arrange(page, (tx.MARGIN, top, tx.SIZE[0] - 2 * tx.MARGIN, tx.NEST_H - top))
    places = [at["sources", str(k)] for k in range(many)]
    out = tx.recall_buttons(name, inst, at["salvos", "salvos"], tx.NEST_SALVO_COLOUR, [(x, w) for x, _, w, _ in places[:columns]]) if salvos else []
    out += tx.nest_sources(pp, name, inst, ports, colour, re_entries, places)

    kinds = {}                                              # the sources alike: [(input, its controls, its camera)]
    for p in sorted(inst.manifest.inputs, key=lambda p: p.number):
        found, camera = played(pp, inst, p.id)
        if found:
            kinds.setdefault((camera is None, *(f.like for f in found)), []).append((p, found, camera))
    _, y, _, h = at["panel", "panel"]
    lines, panels = [" ".join(f"{a}={n}" for a, n in zip(crosspoints, routed))], []
    for k, sources in enumerate(kinds.values(), 1):
        panel = _Panel(pp, f"{name}_panel{k}", colour, (tx.SIZE[0], h), [found for _, found, _ in sources], [camera for *_, camera in sources])
        home = pp.group_of.get(inst.wires[sources[0][0].id][0])
        some = blocks(*sources[0][1:], own_page=home is not None and home != pp.group_of.get(inst.id))
        panels.append(_group(panel.name, (0, y, tx.SIZE[0], h), any(p.number == routed[0] for p, _, _ in sources), panel.nodes(*some)))
        for t, (p, found, _) in enumerate(sources, 1):
            ids = ",".join(dict.fromkeys(ip[0].id for f in found for _, ip in f.plays))
            lines.append(f"{p.number} {panel.name} {t} {len(panel.targets)} {ids}")
    out.append(tx.node("BOX", f"{name}_routed", (0, y, 1, 1), [
        tx.prop("color", "c", colour), tx.prop("background", "b", False), tx.prop("interactive", "b", False), tx.prop("visible", "b", False),
        tx.prop("tag", "s", "\n".join(lines)), _script(tx.ROUTED_SCRIPT)],
        messages="".join(tx.osc(a, "ANY", receive=True, send=False) for a in crosspoints)))
    return out + panels
