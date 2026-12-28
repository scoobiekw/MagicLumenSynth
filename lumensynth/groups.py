"""Groups (scoobiekw/MagicLumenSynth#243): several instances shown as one box in the node graph.

A Group is a view, not a module: its instances stay in the patch's "instances" with their own ids
and their wires stay in "wires", so the host compiles exactly what it compiles without it. The
patch's "groups" field (format 5; a build that predates Groups keeps it untouched) holds each:
    {"id": "group1", "name": "Group 1", "members": ["key2", "color3"],
     "ports": [{"id": "picture", "dir": "in", "port": ["key2", "picture"]},
               {"id": "picture", "dir": "out", "port": ["color3", "picture"]}],
     "controls": [{"id": "hue_shift", "name": "Hue", "param": ["color3", "hue_shift"]}],
     "inputs": [["lfo1", "picture"]],
     "collapsed": true, "position": [640, 220]}
- members: the instances inside, in patch order. An instance is in one Group at most, and Groups
  don't nest (yet).
- ports, its Group ports: each stands for one port of a member, named after it ("picture",
  "picture_2" for a second on the same side). Grouping makes one per wire crossing the
  selection's edge: an input per wire into it from outside, an output per member output wired
  out of it (one, however many wires leave it). A wire from outside into a member later adds a
  port too (refresh); a port stays when its wire goes, so a duplicated Group keeps its ports.
- controls, its Controls: inner parameters shown on the Group under a name of their own, in
  their order. A Control is the inner parameter, not a copy: it also answers at
  /lumensynth/<group>/<control> (and /norm, /depth, /mod/...), which the Host forwards
  (Host.resolve). Its id is the parameter's, told apart like a port's. One with "on_controller": false
  stays a Control but is left off the Group's page of the controller layout (touchosc_export.py,
  and what a Layout document's builder adds with its Group, controller_layout.py), where the page
  has no room for it and the rig it follows has no control for it (the performance instrument's
  Kaleidoscope Zoom and Rotate, scoobiekw/MagicLumenSynth#589). A patch saved before the Layout
  document (MagicLumenSynth#688) says "touchosc": false, which is still read. One with
  "touchosc_page": <another Group's id> is laid out on that Group's page instead (the performance
  instrument's Logo blend, a Compositor layer's blend on the Logo page, MagicLumenSynth#654); the
  rest of the app ignores it, and an id that isn't a Group's leaves it on its own page. A blend
  mode's with "reveal": true shows Reveal on its row where the others show Mask, for pictures that
  are opaque, whose alpha has nothing to mask by (the performance instrument's crossfader, A2, B2).
  A choice's with "switches": true is its module's one on/off there with the Bypass on its card: a
  pick lifts the Bypass, and while bypassed none is picked. Where the module's picture goes to a
  Mixer of the Group, the two are one card and it is the Mixer that is bypassed, as in Add a
  bypassed Effect would double the picture (the performance instrument's Mirrors).
- inputs: sources outside the Group dropped on it, [instance, output] each, so they are at
  hand inside (its In box) before anything is wired from them. Left out when there are none. One
  stays when it is wired into a member, and waits again once that wire goes; only
  remove_group_input, removing its instance or ungrouping ends it. It is no wire: its source is
  not read, rendered or on air for it. (describe calls these "held": there "inputs" are the Group
  ports.) A Matrix output held counts as wired, so its row stays (Host). A held source that is in
  another Group gets a Group port there, as a wired one has. A Group file leaves inputs out; Copy,
  Paste and Duplicate do too, unless the source is copied with the Group, and Paste with inputs
  keeps those whose source the patch has. Swap keeps the Group's own.
- id: from the same pool as instance ids (edits.free_id: group<n>), so no Group shadows an
  instance's address. name: what the page shows ("Group 1"). position: where its collapsed box
  is drawn (the members' top-left when grouped; absent, the page puts it there).

The edit ops (edits.py; each compiles nothing):
    {"op": "group", "ids": [...], "id"?, "name"?, "position"?, "ports"?, "controls"?}
        ports and controls as above, for Paste; absent, ports come from the wires and there are
        no Controls
    {"op": "ungroup", "id": "group1"}         the record goes; instances and wires stay as they are
    {"op": "show_on_group", "param": [instance, parameter], "name"?}   a Control on the Group the
        instance is in
    {"op": "remove_from_group", "id": "group1", "control": "hue_shift"}
    {"op": "rename_control", "id": "group1", "control": "hue_shift", "name": "Hue"}
    {"op": "group_input", "id": "group1", "from": ["lfo1", "picture"]}   a source outside, dropped
        on the Group (the group op takes "inputs" too, for Paste and Swap)
    {"op": "remove_group_input", "id": "group1", "from": ["lfo1", "picture"]}
and rename and place, which take a Group's id as they take an instance's. Every edit batch ends
with prune: a member that went (removed from the page or over OSC) leaves its Group with its
ports and Controls, and a Group left with no members goes.

A Group may not take a Matrix whose Salvos route a port wired across its edge, nor a Bus router
fed from outside it (a Look loaded onto it would replace instances outside the Group).
"""
import copy
import re

from . import controller_flag
from . import short_labels
from .manifest import ManifestError
from .plain_copy import plain_copy

FIELD = "groups"                    # the patch's field
PREFIX = "group"                    # a new Group's id: group<n> (edits.free_id)
ON_CONTROLLER = controller_flag.FIELD    # a Control's: false leaves it off its Group's page of the controller layout
TOUCHOSC = "touchosc"               # that flag's name before #688: read, never written
TOUCHOSC_PAGE = "touchosc_page"     # a Control's: the Group whose page the TouchOSC export puts it on
REVEAL = "reveal"                  # a blend mode's Control: its row has Reveal where others have Mask
IN, OUT = "in", "out"
HELD = "inputs"                     # a record's: the sources dropped on the Group
GROUP, UNGROUP, SHOW, HIDE, RENAME_CONTROL = (
    "group", "ungroup", "show_on_group", "remove_from_group", "rename_control")
SWITCHES = "switches"              # a choice's Control: picking one lifts its module's Bypass
ADD_INPUT, REMOVE_INPUT = "group_input", "remove_group_input"
OPS = (GROUP, UNGROUP, SHOW, HIDE, RENAME_CONTROL, ADD_INPUT, REMOVE_INPUT)
SALVOS = "salvos"                   # a Matrix's field (matrix.SALVOS)


def of(patch):
    """The patch's Groups (its own list, not a copy); [] when it has none."""
    found = patch.get(FIELD)
    return found if isinstance(found, list) else []


def find(patch, gid):
    """The patch's Group with id `gid`, ignoring case, or None."""
    if not isinstance(gid, str):
        return None
    return next((g for g in of(patch) if str(g.get("id", "")).lower() == gid.lower()), None)


def own(patch, gid):
    """find(), as a copy of the patch's own (edits.apply's, whose Groups are the original's until an
    edit changes one) in the record's place."""
    g = find(patch, gid)
    if g is None:
        return None
    n = next(n for n, x in enumerate(patch[FIELD]) if x is g)
    patch[FIELD][n] = g = plain_copy(g)
    return g


def owner(patch, iid):
    """The Group instance `iid` is in, or None."""
    return next((g for g in of(patch) if iid in g.get("members", [])), None)


def held(group):
    """The sources held on a Group's record, as (instance, output); what isn't a pair is left out."""
    found = group.get(HELD) if isinstance(group, dict) else None
    return [tuple(s) for s in found if _pair(s)] if isinstance(found, list) else []


def all_held(patch):
    """The sources held on any of the patch's Groups, as a set of (instance, output)."""
    return {s for g in of(patch) for s in held(g)}


def _set_held(group, sources):
    """The record's inputs as `sources`, each once; left out when there are none."""
    group.pop(HELD, None)
    if sources:
        group[HELD] = [list(s) for s in dict.fromkeys(sources)]


def _hold(patch, group, source, find_instance):
    """Record `source` ([instance, output]) on the Group. Raises ManifestError."""
    if not _pair(source):
        raise ManifestError(f"a Group's input is a source, [instance, output], not {source!r}")
    iid = find_instance(patch, source[0])
    if iid in group["members"]:
        raise ManifestError(f"{iid} is inside {group.get('name')}: its inputs come from outside")
    _set_held(group, [*held(group), (iid, source[1])])


def ids(patch):
    """Every Group's id."""
    return [g["id"] for g in of(patch) if isinstance(g.get("id"), str)]


def control(group, cid):
    """The Group's Control with id `cid` (ignoring case), or None."""
    if not isinstance(cid, str):
        return None
    return next((c for c in group.get("controls", []) if str(c.get("id", "")).lower() == cid.lower()), None)


def target(patch, gid, cid):
    """(instance, parameter) of Group gid's Control cid, or None."""
    g = find(patch, gid)
    c = control(g, cid) if g is not None else None
    return tuple(c["param"]) if c is not None else None


def readable(pid):
    """A Control's default name from its parameter's id: "hue_shift" -> "Hue Shift"."""
    return " ".join(w.capitalize() for w in str(pid).split("_") if w) or str(pid)


def _unique(wanted, taken):
    """`wanted`, or wanted_2, wanted_3... the first not in `taken` (ignoring case)."""
    low = {t.lower() for t in taken}
    name, n = wanted, 2
    while name.lower() in low:
        name, n = f"{wanted}_{n}", n + 1
    return name


def _add_port(group, direction, port):
    """A Group port for the member port `port` on `direction`'s side, unless it has one."""
    ports = group.setdefault("ports", [])
    if any(p["dir"] == direction and list(p["port"]) == list(port) for p in ports):
        return
    taken = [p["id"] for p in ports if p["dir"] == direction]
    ports.append({"id": _unique(str(port[1]), taken), "dir": direction, "port": list(port)})


def crossing(patch, members):
    """The Group ports for the wires crossing the edge of `members`: (direction, [instance,
    port]), an input per wire in, then an output per member output wired out, in wire order."""
    inside = set(members)
    found = []
    for w in patch.get("wires", []):
        src, dst = w["from"][0] in inside, w["to"][0] in inside
        if dst and not src:
            found.append((IN, list(w["to"])))
        elif src and not dst and (OUT, list(w["from"])) not in found:
            found.append((OUT, list(w["from"])))
    return [f for f in found if f[0] == IN] + [f for f in found if f[0] == OUT]


def _position(patch, members):
    placed = [i["position"] for i in patch["instances"] if i["id"] in members
              and isinstance(i.get("position"), list) and len(i["position"]) == 2]
    if not placed:
        return None
    return [min(p[0] for p in placed), min(p[1] for p in placed)]


def router_problems(patch, members):
    """{instance id: why} for each Matrix among `members` with Salvos wired across their edge,
    and each Bus router among them fed from outside them."""
    inside, found = set(members), {}
    for inst in patch["instances"]:
        if inst["id"] not in inside or not (inst.get("module") == "router" or inst.get("module") == "matrix" and inst.get(SALVOS)):
            continue
        across = [w for w in patch["wires"] if (w["to"][0] == inst["id"] and w["from"][0] not in inside)
                  or (w["from"][0] == inst["id"] and w["to"][0] not in inside)]
        shown = inst.get("name") or inst["id"]
        if inst["module"] == "matrix" and across:
            found[inst["id"]] = (f"{shown} has Salvos that route ports wired outside its Group: group it with what "
                                 "it's wired to, or leave it out")
        elif inst["module"] == "router" and any(w["to"][0] == inst["id"] for w in across):
            found[inst["id"]] = (f"{shown} is fed from outside its Group, and a Look loaded onto it would replace "
                                 "boxes outside the Group: group it with its inputs, or leave it out")
    return found


def _check_routers(patch, members):
    """Raises ManifestError for router_problems."""
    for why in router_problems(patch, members).values():
        raise ManifestError(why)


def check(before, after):
    """Raises ManifestError if a batch that turned `before` into `after` (patch dicts) left a
    Group with a router problem (router_problems) that it didn't have before, so a Group never
    gets into the state grouping refuses (a patch opened with one keeps it until it's fixed). Only
    the Groups the batch touched are looked at: the others have what they had."""
    touched = _touched(before, after)
    was = {g["id"]: g.get("members", []) for g in of(before)}
    changed = [g for g in of(after) if g["id"] not in was or was[g["id"]] != g["members"] or not touched.isdisjoint(g["members"])]
    had = {(g["id"], i) for g in changed for i in router_problems(before, was.get(g["id"], []))}
    for g in changed:
        for iid, why in router_problems(after, g["members"]).items():
            if (g["id"], iid) not in had:
                raise ManifestError(why)


def _touched(before, after):
    """The ids of the instances a batch that turned `before` into `after` may have changed: those whose
    dict isn't the same one (edits.apply shares what its edits leave alone) and those at either end
    of a wire only one of the two patches has."""
    was = {i["id"]: i for i in before.get("instances", [])}
    wires = [{(*w["from"], *w["to"]) for w in p.get("wires", [])} for p in (before, after)]
    return ({i["id"] for i in after["instances"] if was.get(i["id"]) is not i}
            | {iid for src, _, dst, _ in wires[0] ^ wires[1] for iid in (src, dst)})


def _point(v):
    """A position, [x, y], as floats. Raises ManifestError."""
    if not (isinstance(v, (list, tuple)) and len(v) == 2
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e6 for x in v)):
        raise ManifestError(f"a position is [x, y], not {v!r}")
    return [float(x) for x in v]


def make(patch, edit, free_id, find_instance):
    """Apply a group edit to `patch` (edits.apply's): adds the Group. free_id(patch,
    prefix) gives a new id; find_instance(patch, iid) the instance's id as the patch has it
    (raises ManifestError). Returns the Group."""
    wanted = edit.get("ids")
    if not isinstance(wanted, (list, tuple)) or not wanted:
        raise ManifestError("select one or more boxes to group")
    if any(find(patch, iid) is not None for iid in wanted):
        raise ManifestError("a Group can't go inside another Group yet")
    members = []
    for iid in wanted:
        found = find_instance(patch, iid)
        if owner(patch, found) is not None:
            raise ManifestError(f"{found} is already in {owner(patch, found).get('name')}")
        members.append(found)
    members = [i["id"] for i in patch["instances"] if i["id"] in members]       # patch order
    _check_routers(patch, members)
    gid = edit.get("id")
    if gid is None:
        gid = free_id(patch, PREFIX)
    elif not isinstance(gid, str) or not re.match(r"^[a-z][a-z0-9_]*$", gid):
        raise ManifestError(f"a Group's id is lowercase letters, digits and _, not {gid!r}")
    elif any(str(i.get("id", "")).lower() == gid.lower() for i in patch["instances"]) or find(patch, gid):
        raise ManifestError(f"there is already an instance or Group {gid!r}")
    name = edit.get("name")
    group = {"id": gid, "name": name.strip() if isinstance(name, str) and name.strip() else _shown(gid),
             "members": members, "ports": [], "controls": [], "collapsed": True}
    position = edit.get("position", _position(patch, members))
    if position is not None:
        group["position"] = _point(position)
    if edit.get("ports") is not None:
        for p in _list(edit.get("ports"), "ports"):
            if not (isinstance(p, dict) and p.get("dir") in (IN, OUT) and _pair(p.get("port"))
                    and p["port"][0] in members):
                raise ManifestError(f"a Group port is {{id, dir, port: [member, port]}}, not {p!r}")
            group["ports"].append({"id": str(p.get("id") or p["port"][1]), "dir": p["dir"], "port": list(p["port"])})
    for direction, port in crossing(patch, members):
        _add_port(group, direction, port)
    for c in _list(edit.get("controls") or [], "controls"):
        if not (isinstance(c, dict) and _pair(c.get("param")) and c["param"][0] in members):
            raise ManifestError(f"a Control is {{id, name, param: [member, parameter]}}, not {c!r}")
        _show(group, c["param"], c.get("name"), c.get("id"), on_controller(c), c.get(TOUCHOSC_PAGE), reveals(c), switches(c))
    for source in _list(edit.get(HELD) or [], HELD):
        _hold(patch, group, source, find_instance)
    if short_labels.own(edit):                  # its own short label (#581), from a library or a paste
        group[short_labels.FIELD] = short_labels.own(edit)
    patch.setdefault(FIELD, []).append(group)
    return group


def _list(v, what):
    if not isinstance(v, list):
        raise ManifestError(f"a Group's {what} are a list, not {v!r}")
    return v


def _pair(v):
    return isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, str) for x in v)


def _shown(gid):
    m = re.match(r"^(.*?)(\d*)$", gid)
    words = " ".join(w.capitalize() for w in m.group(1).split("_") if w)
    return f"{words} {m.group(2)}".strip() if words else gid


def _show(group, param, name=None, cid=None, shown=True, page=None, reveal=False, switch=False):
    controls = group.setdefault("controls", [])
    if any(c["param"][0] == param[0] and c["param"][1] == param[1] for c in controls):
        raise ManifestError(f"{param[0]}/{param[1]} is already a Control of {group.get('name')}")
    cid = _unique(str(cid or param[1]), [c["id"] for c in controls])
    controls.append({"id": cid, "name": name.strip() if isinstance(name, str) and name.strip() else readable(param[1]),
                     "param": list(param), **({} if shown else {ON_CONTROLLER: False}),
                     **({TOUCHOSC_PAGE: page} if isinstance(page, str) and page else {}),
                     **({REVEAL: True} if reveal else {}), **({SWITCHES: True} if switch else {})})


def on_controller(control):
    """Whether a Control is laid out on its Group's page of the controller layout: not
    "on_controller": false, nor "touchosc": false as a patch saved before #688 has it."""
    return control.get(ON_CONTROLLER, control.get(TOUCHOSC, True)) is not False


def show_on_controller(patch, edit):
    """Apply an on_controller edit (controller_flag.py) that names a Group's Control to `patch`
    (edits.apply's). Raises ValueError."""
    c, shows = _known_control(_known(patch, edit.get("id")), edit.get("control")), controller_flag.asked(edit)
    c.pop(TOUCHOSC, None)
    c.pop(ON_CONTROLLER, None)
    if not shows:
        c[ON_CONTROLLER] = False


def touchosc_page(control):
    """The id of the Group on whose page the TouchOSC export lays a Control out instead of its own
    ("touchosc_page", MagicLumenSynth#654), or None."""
    page = control.get(TOUCHOSC_PAGE)
    return page if isinstance(page, str) and page else None


def reveals(control):
    """Whether a blend mode's Control has Reveal on its row in Mask's place ("reveal": true)."""
    return control.get(REVEAL) is True


def switches(control):
    """Whether picking a choice of this Control lifts its module's Bypass ("switches": true)."""
    return control.get(SWITCHES) is True


def _known(patch, gid):
    """own(). Raises ManifestError for a Group the patch hasn't."""
    g = own(patch, gid)
    if g is None:
        raise ManifestError(f"no Group {gid!r} in the patch")
    return g


def _known_control(group, cid):
    c = control(group, cid)
    if c is None:
        raise ManifestError(f"{group.get('name')} has no Control {cid!r}")
    return c


def apply(patch, edit, free_id, find_instance):
    """Apply one Group edit (OPS) to `patch` (edits.apply's). Raises ManifestError."""
    op = edit.get("op")
    if op == GROUP:
        make(patch, edit, free_id, find_instance)
    elif op == UNGROUP:
        g = _known(patch, edit.get("id"))
        patch[FIELD] = [x for x in of(patch) if x is not g]
    elif op == SHOW:
        param = edit.get("param")
        if not _pair(param):
            raise ManifestError(f"a Control's parameter is [instance, parameter], not {param!r}")
        iid = find_instance(patch, param[0])
        g = owner(patch, iid)
        if g is None:
            raise ManifestError(f"{iid} isn't in a Group")
        _show(own(patch, g["id"]), [iid, param[1]], edit.get("name"))
    elif op == HIDE:
        g = _known(patch, edit.get("id"))
        c = _known_control(g, edit.get("control"))
        g["controls"] = [x for x in g["controls"] if x is not c]
    elif op == RENAME_CONTROL:
        g = _known(patch, edit.get("id"))
        c = _known_control(g, edit.get("control"))
        name = edit.get("name")
        if not isinstance(name, str):
            raise ManifestError(f"a name is text, not {name!r}")
        c["name"] = name.strip() or readable(c["param"][1])
    elif op == ADD_INPUT:
        _hold(patch, _known(patch, edit.get("id")), edit.get("from"), find_instance)
    elif op == REMOVE_INPUT:
        g, source = _known(patch, edit.get("id")), edit.get("from")
        if not _pair(source):
            raise ManifestError(f"a Group's input is a source, [instance, output], not {source!r}")
        _set_held(g, [s for s in held(g) if (s[0].lower(), s[1]) != (source[0].lower(), source[1])])


def _strings(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def join(patch, gid, iid):
    """Instance iid (just added) joins Group gid; gid None: no Group. Raises ManifestError."""
    if gid is None:
        return
    _known(patch, gid)["members"].append(iid)


def prune(patch):
    """Keep the patch's Groups in step with its instances and wires (after every edit batch, and
    when a patch loads): members that went leave, with their ports and Controls; a Group with no
    members goes; a wire crossing a Group's edge has its port (refresh). A patch without Groups
    is left as it is. The records it was given aren't changed: `patch` gets its own."""
    if FIELD not in patch:
        return patch
    if not isinstance(patch[FIELD], list):
        patch[FIELD] = []
    here = {i["id"] for i in patch["instances"]}
    ids_here = {str(i).lower() for i in here}
    kept, taken = [], set()
    for g in patch[FIELD]:                  # a record that isn't one, or shadows an instance, goes
        if not isinstance(g, dict) or not isinstance(g.get("id"), str) or g["id"].lower() in ids_here \
                or not _strings(g.get("members")) or any(k["id"].lower() == g["id"].lower() for k in kept):
            continue
        members = [m for m in g["members"] if m in here and m not in taken]
        if not members:
            continue
        taken.update(members)
        g = dict(g)                         # what changes below is made anew, not changed inside
        g["members"] = members
        _set_held(g, [s for s in held(g) if s[0] in here and s[0] not in members])
        ports, controls = g.get("ports"), g.get("controls")
        g["ports"] = [p for p in (ports if isinstance(ports, list) else []) if isinstance(p, dict)
                      and _pair(p.get("port")) and p["port"][0] in members and p.get("dir") in (IN, OUT)
                      and isinstance(p.get("id"), str)]
        g["controls"] = [c for c in (controls if isinstance(controls, list) else []) if isinstance(c, dict)
                         and _pair(c.get("param")) and c["param"][0] in members and isinstance(c.get("id"), str)]
        if not isinstance(g.get("name"), str):
            g["name"] = _shown(g["id"])
        if "position" in g:
            try:
                g["position"] = _point(g["position"])
            except ManifestError:
                del g["position"]
        for direction, port in crossing(patch, members):
            _add_port(g, direction, port)
        kept.append(g)
    for source in [s for g in kept for s in held(g)]:       # one in another Group: a port there, to
        for g in kept:                                      # wire it from at the top level
            if source[0] in g["members"]:
                _add_port(g, OUT, source)
    if kept:
        patch[FIELD] = kept
    else:
        del patch[FIELD]                # the last Group gone: the patch as it was without them
    return patch


def rename(groups, old, new):
    """Groups (a copy) with instance id `old` renamed `new` in members, ports and Controls."""
    groups = copy.deepcopy(groups)
    for g in groups:
        g["members"] = [new if m == old else m for m in g.get("members", [])]
        for p in g.get("ports", []):
            if p["port"][0] == old:
                p["port"][0] = new
        for c in g.get("controls", []):
            if c["param"][0] == old:
                c["param"][0] = new
        _set_held(g, [(new if iid == old else iid, output) for iid, output in held(g)])
    return groups


def label(before, edits):
    """The undo label of a batch of Group edits (graph_history.label), or None for another."""
    edits = [e for e in edits if isinstance(e, dict)]
    ops = {e.get("op") for e in edits}
    if ops & {ADD_INPUT, REMOVE_INPUT}:
        return _input_label(before, edits)
    if len(ops) != 1 or not ops <= set(OPS):
        return None
    op, e = ops.pop(), edits[0]
    if op == GROUP:
        n = len(e.get("ids") or [])
        return "Group 1 box" if n == 1 else f"Group {n} boxes"
    if op == SHOW:
        param = e.get("param") or ["", ""]
        g = next((x for x in of(before) for m in x.get("members", []) if m.lower() == str(param[0]).lower()), None)
        what = e["name"].strip() if isinstance(e.get("name"), str) and e["name"].strip() else readable(param[1])
        return f"Show {what} on {g.get('name') if g else 'the Group'}"
    g = find(before, e.get("id"))
    name = g.get("name") if g else str(e.get("id"))
    if op == UNGROUP:
        n = len({str(x.get("id", "")).lower() for x in edits})
        return f"Ungroup {name}" if n == 1 else f"Ungroup {n} Groups"
    c = control(g, e.get("control")) if g else None
    what = c["name"] if c else str(e.get("control"))
    return f"Remove {what} from {name}" if op == HIDE else f"Rename {what} on {name}"


def _input_label(before, edits):
    """label's, for a batch that holds or drops a Group's input, with the wires moved along."""
    named = {str(i.get("id", "")).lower(): str(i.get("name") or i["id"]) for i in before.get("instances", [])}

    def name(iid):
        return named.get(str(iid).lower(), str(iid))

    def group_name(gid):
        g = find(before, gid)
        return g.get("name") if g else str(gid)

    add = next((e for e in edits if e.get("op") == ADD_INPUT), None)
    wired = next((e for e in edits if e.get("op") == "add_wire"), None)
    unwired = next((e for e in edits if e.get("op") == "remove_wire"), None)
    if add is None:
        e = next(e for e in edits if e.get("op") == REMOVE_INPUT)
        if wired is not None:
            return f"Wire {name(wired['from'][0])} to {name(wired['to'][0])}"
        return f"Remove {name((e.get('from') or [''])[0])} from {group_name(e.get('id'))}"
    source, gname = name((add.get("from") or [""])[0]), group_name(add.get("id"))
    if unwired is not None:
        g = find(before, add.get("id"))
        target = str((unwired.get("to") or [""])[0]).lower()
        if g and target in (m.lower() for m in g.get("members", [])):
            return f"Remove wire into {name(target)}"
        return f"Move {source} to {gname}"
    if any(e.get("op") == REMOVE_INPUT for e in edits):
        return f"Move {source} to {gname}"
    return f"Add {source} to {gname}"
