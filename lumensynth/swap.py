"""Swap (scoobiekw/MagicLumenSynth#246): replace a Group's inside with a Group from the Group
library, as one live edit (so one undo step, compiled off air).

    /lumensynth/<group>/swap <name>     a Trigger on every Group (Host.triggers: args ["name"])

The Group keeps its id, its name, its short label (#581) and its position, so its Controls' addresses
(/lumensynth/<group>/<control>) and MIDI maps learned on them keep working wherever the library
Group has a Control of the same id. Its members are removed and the library Group's instances
added with fresh ids (group_library.place_edits); its Group ports become the library Group's, and
the wires on the old ones move to the new port of the same direction and id, else (#719) to the
new ports of that direction left, in order, so an FX send and return keep their wires whatever
the library Group's ports are called; and a Group that shared one picture (an FX send) between
two or more inputs feeds it to every input the library Group's has left. An old port left with
no new port loses its wires. Controls take the library Group's values. A Compositor whose layer
was rewired keeps its order. The Group records the library Group it now holds ("library").

Looks are retired into this (looks.py): the Look alias, /lumensynth/<router>/look <n> <name>
(deprecated), swaps the Group whose output port feeds Router input n (feeding); where none does,
it replaces the input's chain as loading a Look did and places the library Group there as a
Group, so the next load swaps it (look_edits). It never replaces an instance outside the Group
its Router is in.
"""
from . import group_library
from . import groups as groups_module
from . import short_labels
from .edits import ADD_WIRE_OP
from .edits import ORDER_OP
from .edits import REMOVE
from .edits import readable
from .looks import replaced
from .manifest import ManifestError

SWAP = "swap"                       # the Trigger: /lumensynth/<group>/swap <name>


def _known(patch, gid):
    g = groups_module.find(patch, gid)
    if g is None:
        raise ManifestError(f"no Group {gid!r} in the patch")
    return g


def label(patch, gid, name):
    """The undo label of a Swap."""
    g = groups_module.find(patch, gid)
    return f"Swap {g.get('name') if g else gid} to {name}"


def _outside_wires(patch, group):
    """{(dir, port id): [the far ends of the wires on that Group port]}."""
    members = set(group["members"])
    found = {}
    for p in group.get("ports", []):
        key = (p["dir"], str(p["id"]).lower())
        for w in patch["wires"]:
            if p["dir"] == groups_module.IN and list(w["to"]) == list(p["port"]) and w["from"][0] not in members:
                found.setdefault(key, []).append(list(w["from"]))
            elif p["dir"] == groups_module.OUT and list(w["from"]) == list(p["port"]) and w["to"][0] not in members:
                found.setdefault(key, []).append(list(w["to"]))
    return found


def _matched(ends, new_ports):
    """[(a new Group port, the far ends of the wires it takes)] for the old ports' wires `ends`
    (_outside_wires'), per direction: by id first; then the old ports left with wires and the
    new ports left pair in order (#719: a library Group whose input is a Mixer's "a" still takes
    the FX send that fed "picture"); then, where the old Group shared one picture (an FX send)
    between two or more inputs, each new input still left takes it too. A Group with one input
    keeps it to one: a library Group's other inputs (a Mask) stay unwired."""
    found = []
    for direction in (groups_module.IN, groups_module.OUT):
        olds = {key: fars for (d, key), fars in ends.items() if d == direction}
        news = [p for p in new_ports if p["dir"] == direction]
        new_ids = {_key(p) for p in news}
        left_new = [p for p in news if _key(p) not in olds]
        left_old = [fars for key, fars in olds.items() if key not in new_ids]
        found += [(p, olds[_key(p)]) for p in news if _key(p) in olds] + list(zip(left_new, left_old))
        unpaired_new = left_new[len(left_old):]
        sources = {tuple(far) for fars in olds.values() for far in fars}
        if direction == groups_module.IN and len(olds) > 1 and len(sources) == 1:
            found += [(p, [list(s) for s in sources]) for p in unpaired_new]
    return found


def _key(port):
    return str(port["id"]).lower()


def swap_edits(patch, gid, doc, name=None):
    """The live edits that swap Group gid's inside in `patch` (Host.patch()'s) for the Group file
    (or Look file) `doc`, its library name `name`. Raises ManifestError (nothing to apply)."""
    group = _known(patch, gid)
    gid = group["id"]
    at = group.get("position")
    placed, _ = group_library.place_edits(patch, doc, name=name, at=at)
    new = next(e for e in placed if e.get("op") == groups_module.GROUP)
    placed_id = new["id"]
    new.update({"id": gid, "name": group.get("name") or readable(gid)})
    new.pop(short_labels.FIELD, None)                       # its short label: the Group's own, not the library's
    if short_labels.own(group):
        new[short_labels.FIELD] = short_labels.own(group)
    if at is not None:
        new["position"] = list(at)
    for e in placed:
        if e.get("op") != groups_module.GROUP and e.get("id") == placed_id:
            e["id"] = gid                                   # the library mark
    batch = [{"op": groups_module.UNGROUP, "id": gid}] + [{"op": REMOVE, "id": m} for m in group["members"]]
    batch += placed
    ends = _outside_wires(patch, group)
    for p, fars in _matched(ends, new.get("ports") or []):
        for far in fars:
            if p["dir"] == groups_module.IN:
                batch.append({"op": ADD_WIRE_OP, "from": far, "to": list(p["port"])})
            else:
                batch.append({"op": ADD_WIRE_OP, "from": list(p["port"]), "to": far})
    rewired = {tuple(far)[0] for (d, _), fars in ends.items() if d == groups_module.OUT for far in fars}
    for inst in patch["instances"]:
        if inst["id"] in rewired and isinstance(inst.get("order"), list) and inst["order"]:
            batch.append({"op": ORDER_OP, "id": inst["id"], "order": list(inst["order"])})
    return batch


def feeding(patch, target):
    """The id of the Group whose output port feeds `target` ([instance, input]), or None. Not the Group
    `target` is in: a member of it that also feeds something outside has an output port too."""
    wire = next((w for w in patch["wires"] if list(w["to"]) == list(target)), None)
    if wire is None:
        return None
    return next((g["id"] for g in groups_module.of(patch) if target[0] not in g["members"] for p in g.get("ports", [])
                 if p["dir"] == groups_module.OUT and list(p["port"]) == list(wire["from"])), None)


def look_edits(patch, doc, target, name):
    """The Look alias's live edits: the library Group `doc` (called `name`) onto `target`
    ([router, input]): a Swap of the Group feeding it, else its chain replaced by the Group placed
    there. Raises ManifestError, also where that chain reaches outside the Group the Router is in."""
    gid = feeding(patch, target)
    if gid is not None:
        return swap_edits(patch, gid, doc, name)
    gone, around = replaced(patch, target), groups_module.owner(patch, target[0])
    outside = [iid for iid in gone if around is not None and iid not in around["members"]]
    if outside:
        raise ManifestError(f"the chain on {target[0]}/{target[1]} reaches outside {around.get('name')}, and loading {name} "
                            f"there would remove {', '.join(outside)}: group the chain, then swap that Group")
    placed, _ = group_library.place_edits(patch, doc, name=name, into=list(target))
    return [{"op": REMOVE, "id": iid} for iid in gone] + placed
