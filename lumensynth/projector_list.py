"""The patch's outputs, as the Outputs window's Output list shows them (#967): one line
for each Mapping and Combine, the Outputs that can open a projector window (projectors.py), whether
that window is open, closed with its screen kept, or has no screen yet (a line of kind "none").
A Viewport Out also sends a feed (its Send over, #976), and its line's On covers both.

The screens are numbered as Identify numbers them (projectors.Projectors.screen_list). A line whose
picture is on a screen through a Full Screen wired to it says so in words.

What the page changes a line with compiles nothing, so the on-air edit lock lets it through: a
window's screen is a map_screen edit (a new screen for a closed one: the edit twice, the screen
and then null), On is a map_on edit, and blackout is the Output's `blackout` parameter."""
from . import combine as combine_module
from . import mapping as mapping_module
from .projectors import described
from .projectors import place
from .projectors import wanted
from .screens import chosen
from .screens import find
from .sends import SYSTEMS

WHERE = ("name", "x", "y", "width", "height")   # a stored screen's fields (map_screen's)


def _line(inst, kind, on, note="", **fields):
    return {"id": inst.id, "name": inst.name, "combine": combine_module.is_combine(inst), "kind": kind, "on": on, "partly": False, "window": on,
            "feed": None, "off": False, "screen": None, "in_window": False,
            "missing": None, "stored": None, "blackout": bool(inst.values.targets["blackout"]), "note": note,
            **fields}


def _gone(screen):
    """What a stored screen that isn't connected is called, with its size."""
    name, width, height = (screen.get(k) for k in ("name", "width", "height"))
    size = f" {width} × {height}" if name and width and height else ""
    return f"{described(screen)}{size}: not connected"


def stored_screens(instances):
    """{id: the screen kept} of each Mapping and Combine among `instances` that has a projector
    window, open or closed."""
    found = {i.id: i.send.projector_screen(i) for i in instances if _is_source(i)}
    return {iid: s for iid, s in found.items() if isinstance(s, dict)}


def switched_on(instances, screens):
    """The ids of the projectors among `instances` that are on: the Full Screens, and the windows
    `screens` (stored_screens) asks for."""
    return [i.id for i in instances
            if ("fullscreen" in i.manifest.services and i.values.targets["on"]) or wanted(screens.get(i.id))]


def as_edit(screen):
    """A kept screen as map_screen takes it, which opens its window."""
    return {k: screen[k] for k in WHERE if k in screen}


def _placed(projectors, stored):
    """Where each stored screen of `stored` ({id: screen}) finds its monitor: the open windows'
    as they are placed (projectors.place), then each closed one's, as it would be opened."""
    placed = place(projectors.monitors, {i: s for i, s in stored.items() if wanted(s)}, projectors.app_screens)
    held = projectors.app_screens | {m.name for m, _ in placed.values() if m is not None}
    for iid, screen in stored.items():
        if not wanted(screen):
            placed.update(place(projectors.monitors, {iid: screen}, held))
    return placed


def _window(inst, screen, found, projectors, statuses):
    """The line of a Mapping's or Combine's projector window: `screen` its stored one, `found`
    (monitor, how) where that finds a monitor."""
    on = wanted(screen)
    stored = as_edit(screen)
    if not stored:
        line = _line(inst, "window", on, stored=stored, in_window=True)
    else:
        monitor, how = found
        # one of its size standing in isn't the screen that was chosen (#350)
        stands_in = how == "size" and any(k in stored for k in ("name", "x", "y"))
        number = projectors.monitors.index(monitor) + 1 if monitor is not None else None
        if number is not None and not stands_in:
            line = _line(inst, "window", on, stored=stored, screen=number)
        else:
            there = statuses.get(inst.id, {})
            if on and there.get("showing"):         # where the open window is, as it was placed
                number = there["number"]
            instead = f"Showing on screen {number} instead" if number else "Showing in a window"
            line = _line(inst, "window", on, stored=stored, missing=_gone(stored), note=instead if on else "")
    why = projectors.why_not()
    if why is not None:                 # nothing is listed here, so nothing is known to be missing
        line.update(screen=None, missing=line["missing"] and described(stored), note=why if on else "")
    elif on and (error := statuses.get(inst.id, {}).get("error")):
        line["note"] = error
    return line


def others(instances, system, screens, sends):
    """The Outputs that send the whole picture, in the patch's order (#975): [{"id", "name", "to":
    where it sends, "on": a Full Screen's own On, None for one that has none, "placed": the Viewport
    Out or Combine a Full Screen's picture comes from (placed_by), or None, "note": why it isn't
    sending or showing, or ""}]. `system`: this computer's own (Spout or Syphon); `screens`,
    `sends`: the Full Screens' and the senders' statuses, by id."""
    over = {"video": system, "ndi_out": "ndi", "omt_out": "omt"}
    out = []
    for inst in instances:
        targets, services = inst.values.targets, inst.manifest.services
        if "fullscreen" in services:
            to = f"Full Screen: {targets['display'].strip() if chosen(targets['display']) else 'no display chosen'}"
            on, status = bool(targets["on"]), screens.get(inst.id, {})
        else:
            which = next((over[s] for s in services if s in over), None)
            if which is None:
                continue
            to, on, status = f"{SYSTEMS[which]}: {targets['sender'].strip()}", None, sends.get(inst.id, {})
        by = placed_by(inst, instances) if "fullscreen" in services else None
        out.append({"id": inst.id, "name": inst.name, "to": to, "on": on, "placed": by and by.name,
                    "note": (status.get("error") or "") if on is not False else ""})
    return out


def placed_by(inst, instances):
    """The Viewport Out or Combine whose picture `inst` shows, by wires, or None: what such a Full
    Screen shows is placed there, and its picture isn't the canvas."""
    return next((i for i in instances if _is_source(i) and inst in _reached(i, instances)), None)


def full_screen_at(inst, screens, projectors):
    """Where the Full Screen `inst` shows, as map_screen takes a screen: its display's name, place and
    size; the name alone while that isn't connected; None with no display chosen."""
    wanted_name = inst.values.targets["display"]
    if not chosen(wanted_name):
        return None
    display = find(screens.displays, wanted_name)
    if display is None:                 # the Full Screens' own listing may not have begun
        display = find(projectors.monitors, wanted_name)
    if display is None:
        return {"name": wanted_name.strip()}
    where = tuple(getattr(display, k) for k in WHERE[1:])
    monitor = next((m for m in projectors.monitors if tuple(m)[1:] == where), display)     # by its name there
    return {k: getattr(monitor, k) for k in WHERE}


def named_on(instances, lines, projectors, screens):
    """{a screen's number: the names of the outputs on it}, for Identify: where each is showing now,
    else the screen it has, with "(off)" after it. `lines`: lines() of the same instances."""
    statuses, out = projectors.statuses(), {}
    for line in lines:
        there = statuses.get(line["id"], {})
        number = there.get("number") if there.get("showing") else line["screen"]
        if number is not None:
            out.setdefault(number, []).append(line["name"] + ("" if line["window"] else " (off)"))
    for inst in instances:
        if "fullscreen" in inst.manifest.services:
            at = full_screen_at(inst, screens, projectors) or {}
            number = next((n for n, m in enumerate(projectors.monitors, 1) if at == m._asdict()), None)
            if number is not None:
                out.setdefault(number, []).append(inst.name + ("" if inst.values.targets["on"] else " (off)"))
    return out


def _is_source(inst):
    return mapping_module.is_mapping(inst) or combine_module.is_combine(inst)


def _switch(line, inst, stored):
    """Set the line's On, which covers all it has: its projector window, with a screen `stored`
    for it, and, for a Viewport Out, its feed. "partly": only some of it is on."""
    if mapping_module.is_mapping(inst):
        line["feed"] = SYSTEMS.get(inst.send.feed(inst, inst.values.targets))
        line["off"] = mapping_module.switched_off(inst.extra)
    has = [line["window"]] * (stored is not None) + [not line["off"]] * (line["feed"] is not None)
    line["on"] = bool(has) and all(has)
    line["partly"] = any(has) and not line["on"]


def _reached(inst, instances):
    """The instances `inst`'s picture reaches by wires, the nearest first."""
    out = [inst]
    for source in out:                  # grows as it is walked
        out += [i for i in instances if i not in out and any(at == source.id for at, _ in i.wires.values())]
    return out[1:]


def lines(instances, projectors, screens):
    """The list, in the patch's order. `instances`: the running graph's (the host locked);
    `projectors`: projectors.Projectors; `screens`: screens.Screens.

    A line: {"id", "name", "combine": whether it is a Combine's, "kind": "window" | "none", "on": whether all it has is on, "partly":
    only some of it, "window": whether its window is asked for, "feed": what else it sends over, or
    None, "off": whether that feed is switched off,
    "screen": the number of the chosen screen, or None, "in_window": whether "In a window" is
    chosen, "missing": what the chosen screen is called while it isn't among the screens, or None,
    "stored": the screen as map_screen takes it ({} for one on no screen of its own),
    "blackout", "note": what else to say of it, or ""}."""
    sources = [i for i in instances if _is_source(i)]
    stored = stored_screens(instances)
    placed = _placed(projectors, stored)
    statuses, full = projectors.statuses(), screens.statuses()       # full: the Full Screens'
    out = []
    for inst in sources:
        line = (_window(inst, stored[inst.id], placed.get(inst.id), projectors, statuses) if inst.id in stored
                else _line(inst, "none", False))
        reached = _reached(inst, instances)
        through = next((i.name for i in reached if full.get(i.id, {}).get("showing")), None)
        into = next((i.name for i in reached if _is_source(i)), None)
        if through is not None:
            words = f"On a screen through {through}"
        else:
            words = f"Goes into {into}" if line["kind"] == "none" and into is not None else ""
        line["note"] = "; ".join(x for x in (line["note"], words) if x)
        _switch(line, inst, stored.get(inst.id))
        out.append(line)
    return out
