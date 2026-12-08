"""Looks (#74): a saved chain of instances ending in one picture, loaded onto a Router input to
replace the chain there.

Saving takes the chain upstream of a Router input: the instance wired into it, and every
instance feeding those, through any wire (field-driven parameters' too), but never the Router
itself (a wire from it back into the chain, a feedback loop, isn't kept). Loading onto an input
removes that input's chain, the instances in it that feed nothing outside it, and adds a fresh
copy with new instance names (<module><n>, never a name the patch had), wired into the input; the
Host applies it as one live edit (Host.apply_edits), compiled and run once off air.

Looks are kept in the settings folder's library, looks/<name>.json (store.Library), shared by
every patch, beside the Looks that ship with the host (rig.LOOKS: the starter rig's, Fringes
the old starter patch's chain); one the performer saves under a built-in's name is loaded instead:
    {"format": 1, "output": ["fringes", "picture"],
     "instances": [{"id": "fringes", "module": "interference", "version": "0.2.0", ...}, ...],
     "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]}, ...]}
instances and wires are as in a patch (host.py's docstring): versions pinned, parameter values,
glides, depths and modulators, so a Look made with an older module version opens as a patch
does. `output` is the instance and output port wired into the Router input.
"""
import copy
import os

from .edits import free_id
from .manifest import ManifestError
from .rig import looks as built_in_looks
from .store import Library

LOOKS = "looks"                 # the folder in the settings folder
LOOK_FORMAT = 1


def _wire_into(patch, target):
    return next((w for w in patch["wires"] if list(w["to"]) == list(target)), None)


def upstream(patch, target):
    """The ids of the instances upstream of `target` ([instance, input]), in patch order,
    without the target's instance."""
    wire = _wire_into(patch, target)
    if wire is None:
        return []
    found, todo = set(), [wire["from"][0]]
    while todo:
        iid = todo.pop()
        if iid in found or iid == target[0]:
            continue
        found.add(iid)
        todo += [w["from"][0] for w in patch["wires"] if w["to"][0] == iid]
    return [i["id"] for i in patch["instances"] if i["id"] in found]


def chain(patch, target):
    """The Look of the chain upstream of `target` ([instance, input]) in `patch` (as
    Host.patch() gives). Raises ManifestError if nothing is wired into it."""
    wire = _wire_into(patch, target)
    if wire is None:
        raise ManifestError(f"nothing is wired into {target[0]}/{target[1]}")
    ids = set(upstream(patch, target))
    return {"format": LOOK_FORMAT, "output": list(wire["from"]),
            "instances": [copy.deepcopy(i) for i in patch["instances"] if i["id"] in ids],
            "wires": [copy.deepcopy(w) for w in patch["wires"] if w["from"][0] in ids and w["to"][0] in ids]}


def _replaced(patch, target):
    """The instances upstream of `target` that feed nothing but the chain and the target."""
    gone = set(upstream(patch, target))
    while True:
        keep = {w["from"][0] for w in patch["wires"]
                if w["from"][0] in gone and w["to"][0] not in gone and list(w["to"]) != list(target)}
        if not keep:
            return [i["id"] for i in patch["instances"] if i["id"] in gone]
        gone -= keep


def load_edits(patch, look, target):
    """The live edits (edits.py) that load `look` onto `target` ([instance, input]) in `patch`.
    Raises ManifestError for a Look that isn't one."""
    fmt = look.get("format", LOOK_FORMAT)
    if not isinstance(fmt, int) or fmt > LOOK_FORMAT:
        raise ManifestError(f"this Look is format {fmt}, from a newer MagicLumenSynth; update it to load it")
    instances, wires, output = look.get("instances"), look.get("wires", []), look.get("output")
    if not (isinstance(instances, list) and instances and all(isinstance(i, dict) for i in instances)
            and isinstance(wires, list) and isinstance(output, list) and len(output) == 2):
        raise ManifestError("a Look has instances, wires and the output wired into the Router input")
    taken = {"instances": list(patch["instances"])}      # new names: none the patch has, or had
    names = {}
    for inst in instances:
        names[inst.get("id")] = free_id(taken, str(inst.get("module")))
        taken["instances"].append({"id": names[inst.get("id")]})
    if output[0] not in names:
        raise ManifestError(f"the Look's output {output[0]!r} isn't one of its instances")
    edits = [{"op": "remove_instance", "id": iid} for iid in _replaced(patch, target)]
    edits += [{"op": "add_instance", "instance": {**copy.deepcopy(i), "id": names[i.get("id")]}} for i in instances]
    for w in wires:
        try:
            edits.append({"op": "add_wire", "from": [names[w["from"][0]], w["from"][1]],
                          "to": [names[w["to"][0]], w["to"][1]]})
        except (KeyError, TypeError, IndexError):
            raise ManifestError(f"a Look's wire joins its own instances, not {w!r}") from None
    edits.append({"op": "add_wire", "from": [names[output[0]], output[1]], "to": list(target)})
    return edits


class Looks:
    """The Looks library in the settings folder."""

    def __init__(self, folder):
        """folder: the settings folder; None keeps no Looks (saving one raises ValueError)."""
        self.library = None if folder is None else Library(os.path.join(folder, LOOKS))

    def names(self):
        """The Looks' names, the built-in ones included, sorted ignoring case."""
        own = [] if self.library is None else self.library.names()
        taken = {n.lower() for n in own}
        return sorted(own + [n for n in built_in_looks() if n.lower() not in taken], key=str.lower)

    def save(self, name, look):
        """Keep a Look as `name`, replacing one of that name; returns the name as kept. Raises
        ValueError (no settings folder, a name that can't be a file name) or OSError."""
        if self.library is None:
            raise ValueError("there is no settings folder to keep Looks in")
        return self.library.write(name, look)

    def read(self, name):
        """The Look called `name` (ignoring case). Raises ValueError if there is none or it
        can't be read."""
        try:
            if self.library is None:
                raise KeyError(name)
            return self.library.read(name)
        except KeyError:
            key = name.strip().lower() if isinstance(name, str) else None
            look = next((v for n, v in built_in_looks().items() if n.lower() == key), None)
            if look is None:
                raise ValueError(f'there is no Look called "{name}"') from None
            return look
        except OSError as e:
            raise ValueError(f'can\'t read the Look "{name}": {e}') from None
