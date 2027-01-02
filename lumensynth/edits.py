"""Live edits (#66): changes to a running patch, as a patch dict goes in and the edited one comes
out. The Host (Host.apply_edits) checks the edited patch as it checks one it loads (unknown
modules, wires to missing ports), compiles and runs it once off air, then swaps it in on a frame
boundary; this module only knows the patch format.

An edit is a dict (the HTTP API's form; OSC's single messages become these, see message()):
    {"op": "add_instance", "instance": {"module": "pattern", "id": "pattern3", ...}}
        an instance as a patch has it; without an id it gets the module's id and the first
        free number (pattern3)
    {"op": "remove_instance", "id": "pattern3"}    with every wire into and out of it
    {"op": "add_wire", "from": [instance, output], "to": [instance, input]}
        replaces the wire into that input, if there is one (an input takes one wire)
    {"op": "remove_wire", "to": [instance, input]}
    {"op": "insert_instance", "instance": {...}, "on": [instance, input]}
        an instance dropped on the wire into that input (the node graph, #77): added as
        add_instance adds one, with the wire's source into its main input (its module's first)
        and its main output (first) into that input in place of the wire
    {"op": "place", "id": "pattern3", "position": [x, y]}   (null: no position, the layout places it)
        where the node graph draws the instance's box (its "position" in the patch); edits that
        only place compile nothing (Host.apply_edits)
    {"op": "rename", "id": "pattern3", "name": "Deck A"}
        the instance's display name (what the page shows; its id, so its control addresses,
        stays); empty or blank: none, so it shows its id. /lumensynth/<instance>/name <text> too
    {"op": "view", "id": "matrix1", "port": "output3", "hidden": true}
        a Matrix router's visible points (#88): hide or show one of its ports in its grid. Hidden
        ports are kept in the instance's "hidden" list (omitted when empty); they still route,
        and the node graph shows them. Wiring a port shows it again (a newly wired point is
        visible). Compiles nothing.
    {"op": "label", "id": "matrix1", "port": "output4", "label": "Deck 1"}
        a Matrix output's label (#551, matrix.py), kept in the instance's "labels" ({port: text},
        omitted when empty); null: none, so it shows as "Output 4". 1 to matrix.MAX_LABEL
        characters. Compiles nothing; a step of the node graph's Undo, as a rename is.
        /lumensynth/<matrix>/label/<output> <text> too
    {"op": "short_label", "id": "pattern3", "short_label": "Deck A"}
        an instance's or Group's own short label (#581, short_labels.py), kept in its
        "short_label"; "" or null: none, so it is its name shortened. Compiles nothing; a step of
        the node graph's Undo, as a rename is. /lumensynth/<instance>/short_label <text> too
    {"op": "map", "id": "mapping1", "mapping": {...}}, and map_points, map_add, map_remove,
    map_order, map_surface, map_cycle, map_mask, map_fit: a Mapping's surfaces and masks (mapping.py has their forms), kept
    in its "mapping" field. Compile nothing.
    {"op": "color", "id": "mapping1", "color": "#5aaaff"}: a Mapping's colour (mapping.py,
        #461), kept in its "colour" field. Compiles nothing; a step of the node graph's Undo, as a
        rename is. Every batch ends with mapping.with_colours, so a Mapping added (or pasted, or
        a Group's) without a colour gets the first one free.
    {"op": "lock", "id": "mapping1", "locked": true}: a Mapping's Lock (#465, docs/adr/0011), kept
        as "locked": true (false: the field left out). The Outputs window's edits
        ({"hand": true}, mapping.py) respect it. With "part": "keystone" it is the keystone's own
        lock instead ("keystone_locked"), which the pane's edits respect. Compiles
        nothing; a step of the node graph's Undo, as colour is, and of the Mapping's own
        (mapping.History). A Mapping added (a copy, a
        Group's) starts unlocked.
    {"op": "combine", "id": "combine1", "combine": {"tiles": [[x, y, w, h], ...]}}: a Combine's
        custom tiles (combine.py), kept in its "combine" field, as is its projector window's
        screen, which map_screen sets on a Combine as on a Mapping. Compile nothing.
    {"op": "order", "id": "compositor1", "order": ["layer2", "layer1"]}
        a Compositor's z order (compositor.py): its layer ports, bottom first, kept in the
        instance's "order" (omitted when empty). Compiles nothing. Wiring a layer takes it out of
        the order, so it lands on top.
    add_instance and insert_instance take "group": a Group's id, which the new instance joins (a
        box added inside an opened Group).
    {"op": "group", "ids": [...]}, ungroup, show_on_group, remove_from_group, rename_control,
    group_input, remove_group_input: a
        Group's record (groups.py has their forms), kept in the patch's "groups". Compile nothing.
        rename and place take a Group's id as they take an instance's.
    {"op": "set_cues", "lists": [...]}: the cue lists (cues.py), all of them, whole.
    {"op": "make_master", "id": 2}: that cue list becomes the Master list. Both compile nothing.
    {"op": "mark_for_performance", "param": [instance, parameter], "marked": true}: a parameter's
        Performance mark (performance_marks.py), kept in the instance's "performance". Compiles
        nothing; a step of the node graph's Undo.
    {"op": "on_controller", "param": [instance, parameter], "shown": false}, or a Group's Control's,
        "id" and "control": whether the controller layout shows it (controller_flag.py). Compiles
        nothing; a step of the node graph's Undo.
    {"op": "mark_library", "id": "group1", "library": {"name", "revision"}}: where the Group came
        from in the Group library (group_library.py). Compiles nothing. Every batch ends with
        groups.prune, so a Group never names an instance the patch hasn't.
    {"op": "controller_layout", "section": {...}}: the patch's Layout document (controller_layout.py,
        #688), set whole as the builder made it (layout_builder.py), or null for none. Compiles
        nothing; a step of the node graph's Undo.
Instance ids are matched ignoring case, as control addresses are. There are no confirmations:
an edit that applies, applies, also to what is on air. Each batch that changes the graph is one
step of the node graph's Undo (graph_history.py): the Host takes [{"op": "undo"}] and
[{"op": "redo"}] too, each a batch of its own; Mapping ops are left out of it (a Mapping keeps its
own undo).
"""
import re

from . import combine
from . import compositor
from . import controller_flag
from . import controller_layout
from . import cues
from . import groups
from . import mapping
from . import matrix
from . import perform
from . import performance_marks
from . import short_labels
from .manifest import ManifestError
from .messages import PREFIX
from .plain_copy import plain_copy

ADD, INSERT, REMOVE, ADD_WIRE_OP, REMOVE_WIRE_OP, PLACE, NAME, VIEW, ORDER_OP = (
    "add_instance", "insert_instance", "remove_instance", "add_wire", "remove_wire", "place", "rename",
    "view", "order")                            # edit ops
MARK = "mark_library"                           # where a Group came from (group_library.py)
LABEL = "label"                                 # a Matrix output's label (matrix.py)
IN_PLACE = (PLACE, NAME, VIEW, ORDER_OP, MARK, LABEL, short_labels.OP, *mapping.COLOUR_OPS, mapping.LOCK_OP, *mapping.OPS, *combine.OPS, *groups.OPS, *perform.OPS, *cues.OPS, *performance_marks.OPS, *controller_flag.OPS, *controller_layout.OPS)   # edits that compile nothing (an
                                                # order only rebinds; a Mapping's surfaces: its
                                                # service draws the new ones on the next frame; a
                                                # Group is a view)
HIDDEN = "hidden"                               # an instance's hidden ports (a Matrix's grid)
ADD_INSTANCE = PREFIX + "/instance/add"         # <module> [<id>]
REMOVE_INSTANCE = PREFIX + "/instance/remove"   # <id>
ADD_WIRE = PREFIX + "/wire/add"                 # <from instance> <output> <to instance> <input>
REMOVE_WIRE = PREFIX + "/wire/remove"           # <to instance> <input>
RENAME_INSTANCE = PREFIX + "/instance/rename"   # <id> <new id> (renames in place: nothing compiles)
ADDRESSES = (ADD_INSTANCE, REMOVE_INSTANCE, ADD_WIRE, REMOVE_WIRE, RENAME_INSTANCE)


def _place_of(patch, iid):
    """Where in the patch's list its instance `iid` is, ignoring case. Raises ManifestError."""
    if isinstance(iid, str):
        for n, inst in enumerate(patch["instances"]):   # as written, which nearly every edit has: a Swap asks
            if inst.get("id") == iid:                   # a hundred times, so not lowercasing every id each time
                return n
        low = iid.lower()
        for n, inst in enumerate(patch["instances"]):
            if str(inst.get("id", "")).lower() == low:
                return n
    raise ManifestError(f"no instance {iid!r} in the patch")


def instance(patch, iid):
    """The patch's instance dict with id `iid`, ignoring case. Raises ManifestError."""
    return patch["instances"][_place_of(patch, iid)]


def _find(patch, iid):
    """The id of the patch's instance `iid`, ignoring case. Raises ManifestError."""
    return instance(patch, iid)["id"]


def _own(patch, iid):
    """instance(), as a dict of apply's own in place of the one shared with the patch it was given: its
    fields may be set and taken away, but not changed inside."""
    n = _place_of(patch, iid)
    inst = patch["instances"][n] = dict(patch["instances"][n])
    return inst


def _port(value, what):
    if not (isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(v, str) for v in value)):
        raise ManifestError(f"a wire's {what} is [instance, port], not {value!r}")
    return list(value)


def free_id(patch, module):
    """The first `<module><n>` (n from 1) no instance or Group in the patch has, ignoring case
    (Group ids come from the same pool, so none shadows an instance's address)."""
    taken = {str(i.get("id", "")).lower() for i in patch["instances"]} | {g.lower() for g in groups.ids(patch)}
    n = 1
    while f"{module}{n}".lower() in taken:
        n += 1
    return f"{module}{n}"


def readable(iid):
    """A new instance's display name from its id: "matrix2" -> "Matrix 2", "video_out1" ->
    "Video Out 1"."""
    m = re.match(r"^(.*?)(\d*)$", iid)
    words = " ".join(w.capitalize() for w in m.group(1).split("_") if w)
    return f"{words} {m.group(2)}".strip() if words else iid


# modules whose new boxes are named for the module, not for its id's words: the Mapping module shows
# as Viewport Out (#971), while its id, and so its boxes' ids and OSC addresses, stay "mapping"
SHOWN = {mapping.MODULE: "Viewport Out"}


def default_name(iid, module):
    """What a new box with no name of its own is called: its id's words (readable), or for a module
    in SHOWN, with an id of its own numbering, that name and the number: "mapping2" -> "Viewport Out 2"."""
    own = re.fullmatch(re.escape(str(module)) + r"(\d*)", str(iid), re.IGNORECASE)
    return f"{SHOWN[module]} {own.group(1)}".strip() if own and module in SHOWN else readable(str(iid))


def renumber(instances, taken):
    """{id: new id} for instances joining a patch (a Look's): <module><n>, the first n free of
    the instances `taken` and of those numbered before them."""
    low, names, last = {str(i.get("id", "")).lower() for i in taken}, {}, {}
    for inst in instances:
        module = str(inst.get("module"))
        n = last.get(module, 0) + 1             # (ids are only added, so none before it came free)
        while f"{module}{n}".lower() in low:
            n += 1
        last[module], names[inst.get("id")] = n, f"{module}{n}"
        low.add(f"{module}{n}".lower())
    return names


def _position(value):
    if not (isinstance(value, (list, tuple)) and len(value) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e6 for v in value)):
        raise ManifestError(f"a position is [x, y], not {value!r}")
    return [float(v) for v in value]


def _add(patch, inst, base_name=None):
    inst = plain_copy(inst)
    if not isinstance(inst, dict) or not isinstance(inst.get("module"), str):
        raise ManifestError(f"{ADD} needs an instance with a module")
    if "id" not in inst:
        inst["id"] = free_id(patch, inst["module"])
    if "name" not in inst:                      # its module's own name, numbered as its id, else from its id
        base = base_name(inst) if base_name else None
        iid, module = str(inst["id"]), inst["module"]
        number = iid[len(module):] if iid.lower().startswith(module.lower()) else re.match(r"^.*?(\d*)$", iid).group(1)
        inst["name"] = f"{base} {number}".strip() if base else default_name(iid, module)
    low = str(inst["id"]).lower()
    if any(str(i.get("id", "")).lower() == low for i in patch["instances"]):
        raise ManifestError(f"there is already an instance {inst['id']!r}")
    if groups.find(patch, str(inst["id"])) is not None:
        raise ManifestError(f"there is already a Group {inst['id']!r}")
    if inst["module"] == mapping.MODULE and mapping.colour_or_none(inst.get(mapping.COLOUR)) in {
            mapping.colour_or_none(i.get(mapping.COLOUR)) for i in patch["instances"]
            if i.get("module") == mapping.MODULE} - {None}:
        inst.pop(mapping.COLOUR, None)          # a copy of a Mapping: with_colours gives it one free
    if inst["module"] == mapping.MODULE:
        inst.pop(mapping.LOCKED, None)          # a new Mapping (a copy too) starts unlocked (#465)
        inst.pop(mapping.KEYSTONE_LOCKED, None)
    patch["instances"].append(inst)
    return inst


def apply(patch, edits, main_ports=None, base_name=None):
    """`patch` (a dict, as Host.patch() gives) with `edits` applied in order, as a new dict. `patch`
    is left as it was, and what the edits don't touch is shared with it, not copied (#893), so what
    either holds isn't to be changed after: only its lists of instances and wires are its own.
    Raises ManifestError for an edit that can't apply to it; the Host checks modules and ports.
    main_ports(instance dict) gives its module's (main input, main output) port ids, None where
    it has none: insert_instance needs it. base_name(instance dict): what a box added without a name
    is called before its number (a pasted shader's: the name it was pasted with), or None: from its id."""
    original = patch
    patch = dict(patch)
    patch["instances"] = list(patch.get("instances", []))
    patch["wires"] = list(patch.get("wires", []))
    if isinstance(patch.get(groups.FIELD), list):
        patch[groups.FIELD] = list(patch[groups.FIELD])
    if not isinstance(edits, (list, tuple)):
        raise ManifestError("edits are a list")
    for edit in edits:
        op = edit.get("op") if isinstance(edit, dict) else None
        if op == ADD:
            groups.join(patch, edit.get("group"), _add(patch, edit.get("instance"), base_name)["id"])
        elif op == INSERT:
            dst, inp = _port(edit.get("on"), "on")
            dst = _find(patch, dst)
            wire = next((w for w in patch["wires"] if list(w["to"]) == [dst, inp]), None)
            if wire is None:
                raise ManifestError(f"no wire into {dst}/{inp}")
            inst = _add(patch, edit.get("instance"), base_name)
            groups.join(patch, edit.get("group"), inst["id"])
            main_in, main_out = main_ports(inst) if main_ports else (None, None)
            if main_in is None:
                raise ManifestError(f"{inst['module']} has no input to take the wire in")
            if main_out is None:
                raise ManifestError(f"{inst['module']} has no output to send the wire on")
            patch["wires"].remove(wire)
            patch["wires"] += [{"from": list(wire["from"]), "to": [inst["id"], main_in]},
                               {"from": [inst["id"], main_out], "to": [dst, inp]}]
        elif op == short_labels.OP:
            record = groups.own(patch, edit.get("id")) or _own(patch, edit.get("id"))
            try:
                short_labels.apply(record, edit)
            except ValueError as e:                 # not text, or too long
                raise ManifestError(f"{record['id']}: {e}") from None
        elif op in (PLACE, NAME) and groups.find(patch, edit.get("id")) is not None:
            _group_box(groups.own(patch, edit.get("id")), op, edit)
        elif op in groups.OPS:
            groups.apply(patch, edit, free_id, _find)
        elif op in perform.OPS:
            perform.apply(patch, edit, _find)
        elif op in cues.OPS:
            cues.apply(patch, edit, _find)
        elif op in controller_layout.OPS:
            try:
                controller_layout.apply(patch, edit)
            except controller_layout.LayoutDocumentError as e:
                raise ManifestError(str(e)) from None
        elif op in performance_marks.OPS:
            performance_marks.apply(patch, edit, _own)
        elif op in controller_flag.OPS:
            try:
                if "control" in edit:
                    groups.show_on_controller(patch, edit)
                else:
                    controller_flag.apply(patch, edit, _own)
            except ValueError as e:
                raise ManifestError(str(e)) from None
        elif op == MARK:
            _mark(patch, edit)
        elif op == PLACE:
            inst = _own(patch, edit.get("id"))
            if edit.get("position") is None:            # no position: the layout places it
                inst.pop("position", None)
            else:
                inst["position"] = _position(edit.get("position"))
        elif op in mapping.COLOUR_OPS:
            inst = _own(patch, edit.get("id"))
            if inst.get("module") != mapping.MODULE:
                raise ManifestError(f"{inst['id']} isn't a Viewport Out: only a Viewport Out has a color")
            try:
                inst[mapping.COLOUR] = mapping.colour(edit.get("color", edit.get("colour")))
            except mapping.MappingError as e:
                raise ManifestError(f"{inst['id']}: {e}") from None
        elif op == mapping.LOCK_OP:
            inst = _own(patch, edit.get("id"))
            if inst.get("module") != mapping.MODULE:
                raise ManifestError(f"{inst['id']} isn't a Viewport Out: only a Viewport Out has a lock")
            if not isinstance(edit.get("locked"), bool):
                raise ManifestError(f"a lock edit has locked true or false, not {edit.get('locked')!r}")
            part = edit.get("part")
            if part not in (None, mapping.KEYSTONE):
                raise ManifestError(f"a lock edit's part is {mapping.KEYSTONE!r} or left out, not {part!r}")
            field = mapping.KEYSTONE_LOCKED if part else mapping.LOCKED
            if edit["locked"]:
                inst[field] = True
            else:
                inst.pop(field, None)
        elif op == NAME:
            iid = _find(patch, edit.get("id"))
            name = edit.get("name")
            if not isinstance(name, str):
                raise ManifestError(f"a name is text, not {name!r}")
            _own(patch, iid)["name"] = name.strip() or iid
        elif op == REMOVE:
            iid = _find(patch, edit.get("id"))
            patch["instances"] = [i for i in patch["instances"] if i["id"] != iid]
            patch["wires"] = [w for w in patch["wires"] if iid not in (w["from"][0], w["to"][0])]
        elif op == ADD_WIRE_OP:
            (src, out), (dst, inp) = _port(edit.get("from"), "from"), _port(edit.get("to"), "to")
            src, dst = _find(patch, src), _find(patch, dst)
            patch["wires"] = [w for w in patch["wires"] if w["to"] != [dst, inp]]
            patch["wires"].append({"from": [src, out], "to": [dst, inp]})
            _show(patch, dst, inp)                  # a newly wired point is visible
            _show(patch, src, out)
            _unorder(patch, dst, inp)               # a newly wired layer goes on top
        elif op == VIEW:
            iid, port, hide = _find(patch, edit.get("id")), edit.get("port"), edit.get("hidden")
            if not isinstance(port, str) or not isinstance(hide, bool):
                raise ManifestError(f"a view edit names a port and hidden true/false, not {edit!r}")
            if hide:
                inst = _own(patch, iid)
                inst[HIDDEN] = sorted({*inst.get(HIDDEN, []), port})
            else:
                _show(patch, iid, port)
        elif op == LABEL:
            _label(_own(patch, edit.get("id")), edit)
        elif op in (mapping.MAP_SCREEN, mapping.MAP_ON) and instance(patch, edit.get("id")).get("module") == combine.MODULE:
            inst = _own(patch, edit.get("id"))          # a Combine's projector window: as a Mapping's
            try:
                screen = edit.get("screen")
                inst[combine.FIELD] = (combine.with_on(inst.get(combine.FIELD), mapping.switch(edit)) if op == mapping.MAP_ON
                                       else combine.with_screen(inst.get(combine.FIELD),
                                                                None if screen is None else mapping._screen(screen)))
            except (mapping.MappingError, combine.CombineError) as e:
                raise ManifestError(f"{inst['id']}: {e}") from None
        elif op in combine.OPS:
            inst = _own(patch, edit.get("id"))
            if inst.get("module") != combine.MODULE:
                raise ManifestError(f"{inst['id']} isn't a Combine")
            try:
                inst[combine.FIELD] = combine.apply(inst.get(combine.FIELD), edit)
            except combine.CombineError as e:
                raise ManifestError(f"{inst['id']}: {e}") from None
        elif op in mapping.OPS:
            inst = _own(patch, edit.get("id"))
            iid = inst["id"]
            if inst.get("module") != mapping.MODULE:
                raise ManifestError(f"{iid} isn't a Viewport Out")
            try:
                inst[mapping.FIELD] = mapping.apply(inst.get(mapping.FIELD), edit,
                                                    locked=inst.get(mapping.LOCKED) is True,
                                                    picture=patch.get("canvas"))
            except mapping.MappingError as e:
                raise ManifestError(f"{iid}: {e}") from None
        elif op == ORDER_OP:
            iid = _find(patch, edit.get("id"))
            try:
                order = compositor.check_order(edit.get("order"))
            except ValueError as e:
                raise ManifestError(str(e)) from None
            inst = _own(patch, iid)
            if inst.get("module") != compositor.SERVICE:
                raise ManifestError(f"{iid} isn't a Compositor: only a Compositor has an order")
            if order:
                inst[compositor.ORDER] = order
            else:
                inst.pop(compositor.ORDER, None)
        elif op == REMOVE_WIRE_OP:
            dst, inp = _port(edit.get("to"), "to")
            dst = _find(patch, dst)
            kept = [w for w in patch["wires"] if list(w["to"]) != [dst, inp]]
            if len(kept) == len(patch["wires"]):
                raise ManifestError(f"no wire into {dst}/{inp}")
            patch["wires"] = kept
        else:
            raise ManifestError(f"not an edit: {edit!r}")
    groups.prune(patch)
    perform.prune(patch)
    cues.prune(patch)
    mapping.with_colours(patch["instances"])    # a Mapping added without a colour gets one (#461)
    if groups.FIELD in patch:
        groups.check(original, patch)       # e.g. a grouped Bus router wired from outside: refused
    return patch


def _mark(patch, edit):
    """mark_library: the Group's "library" ({"name", "revision"}: where it came from)."""
    g = groups.own(patch, edit.get("id"))
    lib = edit.get("library")
    if g is None:
        raise ManifestError(f"no Group {edit.get('id')!r} in the patch")
    if not (isinstance(lib, dict) and isinstance(lib.get("name"), str) and isinstance(lib.get("revision"), int)):
        raise ManifestError(f"a Group's library is {{name, revision}}, not {lib!r}")
    g["library"] = {"name": lib["name"], "revision": lib["revision"]}


def _label(inst, edit):
    """label on a Matrix's instance dict: its output's label set, or with null, taken off."""
    port, text = edit.get("port"), edit.get("label")
    if inst.get("module") != matrix.SERVICE:
        raise ManifestError(f"{inst['id']} isn't a Matrix router: only a Matrix's outputs have labels")
    if not matrix.is_output(port):
        raise ManifestError(f"a label edit names a Matrix's output (output<n>), not {port!r}")
    kept = matrix.labels(inst)
    if text is None:
        kept.pop(port, None)
    else:
        try:
            kept[port] = matrix.label_text(text)
        except ValueError as e:
            raise ManifestError(f"{inst['id']}: {e}") from None
    if kept:
        inst[matrix.LABELS] = kept
    else:
        inst.pop(matrix.LABELS, None)


def _group_box(group, op, edit):
    """place or rename on a Group's box."""
    if op == PLACE:
        if edit.get("position") is None:
            group.pop("position", None)
        else:
            group["position"] = _position(edit.get("position"))
        return
    name = edit.get("name")
    if not isinstance(name, str):
        raise ManifestError(f"a name is text, not {name!r}")
    group["name"] = name.strip() or group["id"]


def _unorder(patch, iid, port):
    """Take `port` out of instance iid's order (a Compositor's; the key goes when none are left),
    so a layer wired again lands on top rather than where it was."""
    order = instance(patch, iid).get(compositor.ORDER)
    if isinstance(order, list) and port in order:
        inst = _own(patch, iid)
        inst[compositor.ORDER] = [p for p in order if p != port]
        if not inst[compositor.ORDER]:
            del inst[compositor.ORDER]


def _show(patch, iid, port):
    """Take `port` off instance iid's hidden ports (the key goes when none are left)."""
    if port in instance(patch, iid).get(HIDDEN, []):
        inst = _own(patch, iid)
        inst[HIDDEN] = [p for p in inst[HIDDEN] if p != port]
        if not inst[HIDDEN]:
            del inst[HIDDEN]


def message(name, args):
    """The edits a control message asks for (`name` lowercased, see ADDRESSES; not rename), or
    None if `args` don't fit it."""
    strings = all(isinstance(a, str) and a for a in args)
    if not strings:
        return None
    if name == ADD_INSTANCE and len(args) in (1, 2):
        return [{"op": ADD, "instance": {"module": args[0], **({"id": args[1]} if len(args) == 2 else {})}}]
    if name == REMOVE_INSTANCE and len(args) == 1:
        return [{"op": REMOVE, "id": args[0]}]
    if name == ADD_WIRE and len(args) == 4:
        return [{"op": ADD_WIRE_OP, "from": list(args[:2]), "to": list(args[2:])}]
    if name == REMOVE_WIRE and len(args) == 2:
        return [{"op": REMOVE_WIRE_OP, "to": list(args)}]
    return None
