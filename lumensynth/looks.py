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
import json
import os
import re

from . import edits as edits_module
from . import groups as groups_module
from .edits import ADD, ADD_WIRE_OP, REMOVE, readable, renumber
from .manifest import ManifestError
from .on_air import reach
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
    found = reach([wire["from"][0]], lambda iid: [w["from"][0] for w in patch["wires"]
                                                 if w["to"][0] == iid and w["from"][0] != target[0]])
    found.discard(target[0])
    return [i["id"] for i in patch["instances"] if i["id"] in found]


def _cut(patch, ids):
    """The instances `ids` (patch order), the wires between them, and the wires into them from
    outside, all copies of the patch's."""
    ids = set(ids)
    inside = lambda end: end[0] in ids      # noqa: E731
    return ([copy.deepcopy(i) for i in patch["instances"] if i["id"] in ids],
            [copy.deepcopy(w) for w in patch["wires"] if inside(w["from"]) and inside(w["to"])],
            [copy.deepcopy(w) for w in patch["wires"] if not inside(w["from"]) and inside(w["to"])])


def chain(patch, target):
    """The Look of the chain upstream of `target` ([instance, input]) in `patch` (as
    Host.patch() gives). Raises ManifestError if nothing is wired into it."""
    wire = _wire_into(patch, target)
    if wire is None:
        raise ManifestError(f"nothing is wired into {target[0]}/{target[1]}")
    instances, wires, _ = _cut(patch, upstream(patch, target))
    return {"format": LOOK_FORMAT, "output": list(wire["from"]), "instances": instances, "wires": wires}


def cut(patch, ids):
    """The clipboard's copy of the instances `ids` (matched ignoring case) in `patch` (as
    Host.patch() gives): the Look's shape without an output, plus "inputs", the wires into them
    from instances not copied (Paste with inputs repeats them). An id may be a Group's
    (groups.py): its members are copied, and its record goes in "groups". Raises ManifestError
    for no ids or one the patch hasn't."""
    if not isinstance(ids, (list, tuple)) or not ids:
        raise ManifestError("select one or more boxes to copy")
    chosen, records = [], []
    for i in ids:
        g = groups_module.find(patch, i)
        if g is not None:
            records.append(copy.deepcopy(g))
            chosen += g["members"]
        else:
            chosen.append(edits_module.instance(patch, i)["id"])
    instances, wires, inputs = _cut(patch, chosen)
    clip = {"format": LOOK_FORMAT, "instances": instances, "wires": wires, "inputs": inputs}
    if records:
        clip[groups_module.FIELD] = records
    return clip


def clipboard_text(clip):
    """A clip (cut) as the clipboard's text: JSON, indented to read in a text editor."""
    return json.dumps(clip, indent=1)


def read_clipboard(text):
    """The clip in a clipboard's text. Raises ManifestError for text that isn't JSON (paste_edits
    checks its shape)."""
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        raise ManifestError("the clipboard has no boxes to paste: copy boxes in the node graph first") from None


def _replaced(patch, target):
    """The instances upstream of `target` that feed nothing but the chain and the target."""
    gone = set(upstream(patch, target))
    while True:
        keep = {w["from"][0] for w in patch["wires"]
                if w["from"][0] in gone and w["to"][0] not in gone and list(w["to"]) != list(target)}
        if not keep:
            return [i["id"] for i in patch["instances"] if i["id"] in gone]
        gone -= keep


def _point(p):
    return (isinstance(p, list) and len(p) == 2
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in p))


def _fresh_name(inst, new_id, taken):
    """A pasted instance's display name: a default one ("Key 1") follows its new id ("Key 2");
    the performer's own gets a number while another instance has it ("Grade 2")."""
    old = inst.get("name")
    if not isinstance(old, str) or not old.strip() or old == readable(str(inst.get("id"))) or old == inst.get("id"):
        old = readable(new_id)
    name, n = old, 2
    while name.lower() in taken:
        name, n = f"{old} {n}", n + 1
    return name


def _add_edits(patch, instances, wires, fresh_names=False, offset=(0, 0)):
    """The add_instance and add_wire edits that add copies of `instances` and the `wires` between
    them to `patch` with new ids (renumber), and {old id: new id}. fresh_names: new display names
    too (_fresh_name), and Followers of a copied instance's Measurements follow the copy; offset:
    added to each position. Raises ManifestError for instances or wires that can't be added."""
    if not (isinstance(instances, list) and instances and isinstance(wires, list)
            and all(isinstance(i, dict) and isinstance(i.get("id"), str) and isinstance(i.get("module"), str)
                    and isinstance(i.get("mods", {}), dict) for i in instances)):
        raise ManifestError("there are no boxes to add: instances, each with an id and a module, and the wires "
                            "between them")
    taken = [*patch["instances"], *({"id": g} for g in groups_module.ids(patch))]   # Groups share the pool
    names = renumber(instances, taken)                   # new names: none the patch has, or had
    if len(names) != len(instances):
        raise ManifestError("two of the boxes to add have the same id")
    copies = [{**copy.deepcopy(i), "id": names[i.get("id")]} for i in instances]
    if fresh_names:
        taken = {str(i.get("name", i.get("id"))).lower() for i in patch["instances"]}
        shown = {}                                       # {old display name: new}
        for inst, new in zip(instances, copies):
            new["name"] = _fresh_name(inst, new["id"], taken)
            taken.add(new["name"].lower())
            shown[str(inst.get("name", inst.get("id")))] = new["name"]
        for new in copies:
            for mod in (new.get("mods") or {}).values():
                source = mod.get("source") if isinstance(mod, dict) else None
                owner = source.rsplit("/", 1)[0] if isinstance(source, str) and "/" in source else None
                if owner in shown:
                    mod["source"] = shown[owner] + source[len(owner):]
    if any(offset):
        for new in copies:
            p = new.get("position")
            if _point(p):
                new["position"] = [round(p[0] + offset[0]), round(p[1] + offset[1])]
    edits = [{"op": ADD, "instance": new} for new in copies]
    for w in wires:
        try:
            edits.append({"op": ADD_WIRE_OP, "from": [names[w["from"][0]], w["from"][1]],
                          "to": [names[w["to"][0]], w["to"][1]]})
        except (KeyError, TypeError, IndexError):
            raise ManifestError(f"a wire to add joins the boxes added, not {w!r}") from None
    return edits, names


def _check_format(thing, what):
    fmt = thing.get("format", LOOK_FORMAT)
    if not isinstance(fmt, int) or fmt > LOOK_FORMAT:
        raise ManifestError(f"this {what} is format {fmt}, from a newer MagicLumenSynth; update it to load it")


def load_edits(patch, look, target):
    """The live edits (edits.py) that load `look` onto `target` ([instance, input]) in `patch`.
    Raises ManifestError for a Look that isn't one."""
    _check_format(look, "Look")
    instances, wires, output = look.get("instances"), look.get("wires", []), look.get("output")
    if not (isinstance(instances, list) and instances and all(isinstance(i, dict) for i in instances)
            and isinstance(wires, list) and isinstance(output, list) and len(output) == 2):
        raise ManifestError("a Look has instances, wires and the output wired into the Router input")
    if output[0] not in {i.get("id") for i in instances}:
        raise ManifestError(f"the Look's output {output[0]!r} isn't one of its instances")
    added, names = _add_edits(patch, instances, wires)
    edits = [{"op": REMOVE, "id": iid} for iid in _replaced(patch, target)] + added
    edits.append({"op": ADD_WIRE_OP, "from": [names[output[0]], output[1]], "to": list(target)})
    return edits


def _next_name(old, taken):
    """A pasted Group's name: its number counted on ("Layer FX 1" -> "Layer FX 2"), or a number
    added, until no Group in `taken` (lowercase names) has it."""
    m = re.match(r"^(.*?)(\d+)$", old)
    base, n = (m.group(1), int(m.group(2)) + 1) if m else (old + " ", 2)
    while f"{base}{n}".lower() in taken:
        n += 1
    return f"{base}{n}"


def _group_edits(patch, records, names, offset):
    """The group edits that give pasted copies of the Groups `records` (a clip's) fresh ids and
    names, their members, ports and Controls following the copies' ids (`names`), and {old: new}."""
    taken = {"instances": [*patch["instances"], *({"id": n} for n in names.values())],
             groups_module.FIELD: copy.deepcopy(groups_module.of(patch))}
    shown = {str(g.get("name", "")).lower() for g in groups_module.of(patch)}
    out, new_ids = [], {}
    for g in records:
        if not (isinstance(g, dict) and isinstance(g.get("members"), list)
                and all(m in names for m in g["members"])):
            raise ManifestError("a Group to paste names boxes that aren't pasted with it")
        gid = edits_module.free_id(taken, groups_module.PREFIX)
        taken[groups_module.FIELD].append({"id": gid})
        old_name = str(g.get("name") or "")
        name = groups_module._shown(gid) if not old_name or old_name == groups_module._shown(str(g.get("id"))) \
            else _next_name(old_name, shown)
        shown.add(name.lower())
        try:
            edit = {"op": groups_module.GROUP, "ids": [names[m] for m in g["members"]], "id": gid, "name": name,
                    "ports": [{**p, "port": [names[p["port"][0]], p["port"][1]]} for p in g.get("ports", [])],
                    "controls": [{**c, "param": [names[c["param"][0]], c["param"][1]]} for c in g.get("controls", [])]}
        except (KeyError, TypeError, IndexError):
            raise ManifestError(f"a Group to paste has ports or Controls of boxes it hasn't: {g!r}") from None
        if _point(g.get("position")):
            edit["position"] = [round(g["position"][0] + offset[0]), round(g["position"][1] + offset[1])]
        out.append(edit)
        new_ids[g.get("id")] = gid
    return out, new_ids


def paste_edits(patch, clip, at=None, offset=(0, 0), inputs=False, group=None):
    """The live edits (edits.py) that paste `clip` (cut, or a Look) into `patch`, as one batch,
    and the pasted instances' new ids in the clip's order, then its Groups'. The copies get new ids and display
    names, and keep the wires between them, their values, glides, depths and modulators; a
    Follower of a copied instance's Measurement follows the copy's. at: [x, y] where the clip's
    top-left box goes; else each box moves by offset. inputs: the clip's inputs are wired into the
    copies too, from the same sources (those the patch has). group: a Group's id, which the copies
    join (pasted inside an opened Group; a clip with Groups of its own can't, as Groups don't nest).
    Raises ManifestError for a clip that isn't one."""
    if not isinstance(clip, dict):
        raise ManifestError("the clipboard has no boxes to paste: copy boxes in the node graph first")
    _check_format(clip, "copy")
    instances, wires = clip.get("instances"), clip.get("wires", [])
    if at is not None:
        placed = [i["position"] for i in instances or [] if isinstance(i, dict) and _point(i.get("position"))]
        if placed:
            offset = (at[0] - min(p[0] for p in placed), at[1] - min(p[1] for p in placed))
    edits, names = _add_edits(patch, instances, wires, fresh_names=True, offset=offset)
    if group is not None:
        if clip.get(groups_module.FIELD):
            raise ManifestError("a Group can't go inside another Group yet: paste it outside, at the top level")
        for e in edits:
            if e["op"] == ADD:
                e["group"] = group
    if inputs:
        here = {str(i.get("id")).lower(): i["id"] for i in patch["instances"]}
        for w in clip.get("inputs") or []:
            try:
                source, into = here.get(str(w["from"][0]).lower()), names[w["to"][0]]
                port, to = w["from"][1], w["to"][1]
            except (KeyError, TypeError, IndexError):
                raise ManifestError(f"an input to paste goes into a pasted box, not {w!r}") from None
            if source is not None:
                edits.append({"op": ADD_WIRE_OP, "from": [source, port], "to": [into, to]})
    grouped, new_groups = _group_edits(patch, clip.get(groups_module.FIELD) or [], names, offset)
    return edits + grouped, [names[i["id"]] for i in instances] + list(new_groups.values())


GROUPS = "Groups"                   # the Group library's folder in the settings folder (group_library.py)
COPIED = ".looks-copied"            # in it: the Looks were copied in (copy_into_groups), so never again


def copy_into_groups(folder):
    """Copy the performer's saved Looks, looks/<name>.json in the settings folder `folder`, into
    the Group library's folder once (scoobiekw/MagicLumenSynth#246): the Group library reads a
    Look file as a Group with one output. Each is copied byte for byte; one whose name a Group
    there already has (ignoring case) is copied as "<name> (Look)". The looks folder is left as it
    was, and a marker file in the Groups folder keeps a later start from copying anything again.
    Returns the names copied (as kept), in order; [] without a settings folder or a looks folder."""
    if folder is None:
        return []
    source, dest = os.path.join(folder, LOOKS), os.path.join(folder, GROUPS)
    marker = os.path.join(dest, COPIED)
    if not os.path.isdir(source) or os.path.exists(marker):
        return []
    own = Library(source).names()
    os.makedirs(dest, exist_ok=True)
    groups_there, copied = Library(dest), []
    for name in own:
        kept = name if groups_there.find(name) is None else f"{name} (Look)"
        if groups_there.find(kept) is not None:
            continue                                    # copied before the marker was written
        with open(os.path.join(source, name + ".json"), "rb") as f:
            data = f.read()
        tmp = os.path.join(dest, kept + ".json.tmp")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, os.path.join(dest, kept + ".json"))
        copied.append(kept)
    with open(marker, "w", encoding="utf-8") as f:
        json.dump({"copied": copied}, f)
    return copied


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
