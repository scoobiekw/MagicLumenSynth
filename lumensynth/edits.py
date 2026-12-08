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
Instance ids are matched ignoring case, as control addresses are. There are no confirmations:
an edit that applies, applies, also to what is on air.
"""
import copy

from .manifest import ManifestError

PREFIX = "/lumensynth"
ADD_INSTANCE = PREFIX + "/instance/add"         # <module> [<id>]
REMOVE_INSTANCE = PREFIX + "/instance/remove"   # <id>
ADD_WIRE = PREFIX + "/wire/add"                 # <from instance> <output> <to instance> <input>
REMOVE_WIRE = PREFIX + "/wire/remove"           # <to instance> <input>
RENAME_INSTANCE = PREFIX + "/instance/rename"   # <id> <new id> (renames in place: nothing compiles)
ADDRESSES = (ADD_INSTANCE, REMOVE_INSTANCE, ADD_WIRE, REMOVE_WIRE, RENAME_INSTANCE)


def _find(patch, iid):
    """The id of the patch's instance `iid`, ignoring case. Raises ManifestError."""
    if isinstance(iid, str):
        for inst in patch["instances"]:
            if str(inst.get("id", "")).lower() == iid.lower():
                return inst["id"]
    raise ManifestError(f"no instance {iid!r} in the patch")


def _port(value, what):
    if not (isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(v, str) for v in value)):
        raise ManifestError(f"a wire's {what} is [instance, port], not {value!r}")
    return list(value)


def free_id(patch, module):
    """The first `<module><n>` (n from 1) no instance in the patch has, ignoring case."""
    taken = {str(i.get("id", "")).lower() for i in patch["instances"]}
    n = 1
    while f"{module}{n}".lower() in taken:
        n += 1
    return f"{module}{n}"


def apply(patch, edits):
    """`patch` (a dict, as Host.patch() gives) with `edits` applied in order, as a new dict.
    Raises ManifestError for an edit that can't apply to it; the Host checks modules and ports."""
    patch = copy.deepcopy(patch)
    patch.setdefault("instances", [])
    patch.setdefault("wires", [])
    if not isinstance(edits, (list, tuple)):
        raise ManifestError("edits are a list")
    for edit in edits:
        op = edit.get("op") if isinstance(edit, dict) else None
        if op == "add_instance":
            inst = copy.deepcopy(edit.get("instance"))
            if not isinstance(inst, dict) or not isinstance(inst.get("module"), str):
                raise ManifestError("add_instance needs an instance with a module")
            inst.setdefault("id", free_id(patch, inst["module"]))
            if any(str(i.get("id", "")).lower() == str(inst["id"]).lower() for i in patch["instances"]):
                raise ManifestError(f"there is already an instance {inst['id']!r}")
            patch["instances"].append(inst)
        elif op == "remove_instance":
            iid = _find(patch, edit.get("id"))
            patch["instances"] = [i for i in patch["instances"] if i["id"] != iid]
            patch["wires"] = [w for w in patch["wires"] if iid not in (w["from"][0], w["to"][0])]
        elif op == "add_wire":
            (src, out), (dst, inp) = _port(edit.get("from"), "from"), _port(edit.get("to"), "to")
            src, dst = _find(patch, src), _find(patch, dst)
            patch["wires"] = [w for w in patch["wires"] if w["to"] != [dst, inp]]
            patch["wires"].append({"from": [src, out], "to": [dst, inp]})
        elif op == "remove_wire":
            dst, inp = _port(edit.get("to"), "to")
            dst = _find(patch, dst)
            kept = [w for w in patch["wires"] if list(w["to"]) != [dst, inp]]
            if len(kept) == len(patch["wires"]):
                raise ManifestError(f"no wire into {dst}/{inp}")
            patch["wires"] = kept
        else:
            raise ManifestError(f"not an edit: {edit!r}")
    return patch


def message(name, args):
    """The edits a control message asks for (`name` lowercased, see ADDRESSES; not rename), or
    None if `args` don't fit it."""
    strings = all(isinstance(a, str) and a for a in args)
    if not strings:
        return None
    if name == ADD_INSTANCE and len(args) in (1, 2):
        return [{"op": "add_instance", "instance": {"module": args[0], **({"id": args[1]} if len(args) == 2 else {})}}]
    if name == REMOVE_INSTANCE and len(args) == 1:
        return [{"op": "remove_instance", "id": args[0]}]
    if name == ADD_WIRE and len(args) == 4:
        return [{"op": "add_wire", "from": list(args[:2]), "to": list(args[2:])}]
    if name == REMOVE_WIRE and len(args) == 2:
        return [{"op": "remove_wire", "to": list(args)}]
    return None
