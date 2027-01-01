"""The node graph's Undo and Redo (scoobiekw/MagicLumenSynth#247): a history of live-edit batches.

Each batch Host.apply_edits applies that changes the graph's structure or layout (see structure:
which instances there are, their wires, each box's name, short label, position, a Mapping's colour and lock, a Matrix's hidden points
and outputs' labels, a Compositor's order and the instance's Performance marks (performance_marks.py), and the patch's Groups, groups.py) is one step, kept as the patch just before it and just after it. A
batch that changes none of that (a Mapping's surfaces, an empty batch, a Tidy of a tidy graph) is
no step.

Undo swaps in the patch as it was before the step, Redo as it was after, but only the graph:
an instance both patches have keeps its values as they are now (params, glide, depth, per_beat,
mods, seed, a Mapping's surfaces and any field the host doesn't read), so a fader moved since is
not rolled back (restore). An instance the step removed comes back with everything it had then.
Undo and Redo apply only to the graph the step left (or found): if the patch's structure has
changed since in a way the history never saw, they fail and change nothing.

A reset (Host.reset, #652: parameters back to the patch as saved) is a step of its own that keeps
the values it changed, each parameter's before and after: Undo sets them back as they were, Redo
as the reset left them, as a hand move would (gliding, waiting for a quantize). It takes no graph,
so the steps around it still check theirs.

Copy to…, Swap values with… and Reset to defaults (instance_values.py, #144) are steps of the same
kind, keeping each instance's whole state (values, field depths, per-beat rates, modulators) before
and after (record_states): Undo gives each its state before, Redo its state after.

The history is the Host's, bounded (LIMIT steps), not saved in the patch, and emptied when a patch
loads. A Mapping's surfaces keep their own per-Mapping history (Host._map_history, mapping.History).
"""
from . import compositor
from . import controller_flag
from . import controller_layout
from . import cues
from . import groups
from . import mapping
from . import perform
from . import performance_marks
from . import short_labels
from .edits import SHOWN
from .edits import default_name
from .manifest import ManifestError
from .plain_copy import plain_copy

UNDO, REDO = "undo", "redo"                 # the edit ops (a batch of their own) and OSC's names
LIMIT = 200                                 # steps kept
LAYOUT = ("name", short_labels.FIELD, "position", "hidden", "labels", compositor.ORDER, mapping.COLOUR, mapping.LOCKED, mapping.KEYSTONE_LOCKED, performance_marks.FIELD, controller_flag.FIELD)   # a box's fields that are the graph's
STRUCTURE = ("module", "version", *LAYOUT)
FIELDS = (groups.FIELD, perform.FIELD, cues.FIELD, controller_layout.FIELD)     # the patch's fields a step keeps, beside its instances and wires


def structure(patch):
    """What of `patch` the history keeps steps of: ({id: (module, version and its LAYOUT
    fields)}, the wires as sorted (from, to) pairs, its Groups, its Perform view, its cues, its
    Layout document)."""
    boxes = {i["id"]: tuple(_frozen(i.get(k)) for k in STRUCTURE) for i in patch.get("instances", [])}
    wires = sorted((tuple(w["from"]), tuple(w["to"])) for w in patch.get("wires", []))
    return boxes, wires, repr(groups.of(patch)), repr(perform.of(patch)), repr(cues.lists(patch)), repr(controller_layout.of(patch))


def _graph(patch):
    """What a step keeps of a patch: its instances, wires, Groups, Perform view and Layout
    document (not its embedded shaders or other fields, which restore takes from the patch as
    it is), as the patch has them, not copied."""
    return {"instances": patch.get("instances", []), "wires": patch.get("wires", []),
            groups.FIELD: groups.of(patch), perform.FIELD: perform.of(patch),
            cues.FIELD: cues.lists(patch),
            controller_layout.FIELD: controller_layout.of(patch)}


def _frozen(v):
    if isinstance(v, dict):                 # a field of its own: a Matrix's labels, performance marks
        return tuple(sorted(v.items()))
    return tuple(v) if isinstance(v, list) else v


def restore(current, target):
    """`current` (a patch dict) with the graph of `target`: its instances, wires and boxes, but
    each instance `current` has too (same id, module and version) keeping its values as they are
    in `current`. A new dict."""
    now = {(i["id"], i.get("module"), i.get("version")): i for i in current.get("instances", [])}
    instances = []
    for t in target.get("instances", []):
        was = now.get((t["id"], t.get("module"), t.get("version")))
        if was is None:
            instances.append(plain_copy(t))
            continue
        kept = plain_copy(was)
        for k in LAYOUT:
            if k in t:
                kept[k] = plain_copy(t[k])
            else:
                kept.pop(k, None)
        instances.append(kept)
    out = {**plain_copy({k: v for k, v in current.items() if k not in ("instances", "wires")}),
           "instances": instances, "wires": plain_copy(target.get("wires", []))}
    for field, of in ((groups.FIELD, groups.of), (perform.FIELD, perform.of), (cues.FIELD, cues.lists), (controller_layout.FIELD, controller_layout.of)):
        out.pop(field, None)
        if of(target):
            out[field] = plain_copy(of(target))
    return out


def _name(patch, iid):
    i = next((i for i in patch.get("instances", []) if str(i.get("id", "")).lower() == str(iid).lower()), None)
    return str(i.get("name") or i["id"]) if i is not None else str(iid)


def _added_name(inst):
    inst = inst if isinstance(inst, dict) else {}
    if inst.get("name"):
        return str(inst["name"])
    module = inst.get("module")
    return default_name(inst["id"], module) if inst.get("id") else SHOWN.get(module, str(module or "a box"))


def label(before, edits, after=None):
    """What a batch did, in a few words, for Edit > Undo <label>: "Remove Pattern 3", "Wire
    Pattern 3 to Mix", "Move 2 boxes". `before`: the patch as it was before it; `after`, if given,
    as it is after (so an instance added without an id is named as it was numbered)."""
    edits = [e for e in edits if isinstance(e, dict)]
    edits = [e for e in edits if not e.get("pin")] or edits     # node_graph.pins: not what it did
    grouped = groups.label(before, edits)
    if grouped is not None:
        return grouped
    picked = perform.label(edits)
    if picked is not None:
        return picked
    cued = cues.label(edits)
    if cued is not None:
        return cued
    laid = controller_layout.label(edits)
    if laid is not None:
        return laid
    marked = performance_marks.label(before, edits)
    if marked is not None:
        return marked

    def flagged(e):                                 # the control an on_controller edit names
        g = groups.find(before, e.get("id"))
        c = groups.control(g, e.get("control")) if g else None
        iid, pid = (e.get("param") or ["", ""])[:2]
        return f"{g['name']} {c['name']}" if c else f"{_name(before, iid)} {str(pid).replace('_', ' ')}".strip()
    flag = controller_flag.label(edits, flagged)
    if flag is not None:
        return flag
    ops = [e.get("op") for e in edits]
    if set(ops) == {"rename", short_labels.OP} and len({str(e.get("id", "")).lower() for e in edits}) == 1:
        ops = ["rename"] * len(edits)               # a name and its short label (the node graph's rename)
    one = len(set(ops)) == 1
    if one and ops[0] in ("add_instance", "insert_instance"):
        if len(edits) > 1:
            return f"Add {len(edits)} boxes"
        had = {i["id"] for i in before.get("instances", [])}
        new = [i for i in (after or {}).get("instances", []) if i["id"] not in had]
        return f"Add {_added_name(new[0] if len(new) == 1 else edits[0].get('instance'))}"
    if ops == ["add_wire"]:
        e = edits[0]
        return f"Wire {_name(before, e['from'][0])} to {_name(before, e['to'][0])}"
    if set(ops) <= {"add_wire", "remove_wire"} and ops:
        targets = {str(e["to"][0]).lower() for e in edits}
        if len(targets) == 1:
            if ops == ["remove_wire"]:
                return f"Remove wire into {_name(before, edits[0]['to'][0])}"
            return f"Rewire {_name(before, edits[0]['to'][0])}"
        return "Rewire"
    per_box = {"remove_instance": "Remove", "place": "Move", "rename": "Rename", "view": "Change the points of",
               short_labels.OP: "Change the short label of",
               "label": "Rename an output of",
               "order": "Reorder"}
    if one and ops[0] in per_box:
        ids = list(dict.fromkeys(str(e.get("id", "")).lower() for e in edits))
        g = groups.find(before, edits[0].get("id"))
        what = (g["name"] if g else _name(before, edits[0].get("id"))) if len(ids) == 1 else f"{len(ids)} boxes"
        return f"{per_box[ops[0]]} {what}"
    return "Edit the node graph"


class History:
    """The steps: each {"label", "before", "after"} (a patch's instances and wires), a reset's
    {"label", "values"} (record_values) or a copy's, swap's or reset to defaults' {"label",
    "states"} (record_states), newest last."""

    def __init__(self):
        self.undo, self.redo = [], []

    def clear(self):
        self.undo, self.redo = [], []

    def labels(self):
        """{"undo": the label of the step Undo takes back, or None; "redo": likewise}."""
        return {UNDO: self.undo[-1]["label"] if self.undo else None,
                REDO: self.redo[-1]["label"] if self.redo else None}

    def only(self, field):
        """{"undo": whether the step Undo takes back changed nothing of the patch but its `field`
        (False with no step); "redo": likewise}."""
        def just(steps):
            step = steps[-1] if steps else {}
            if "before" not in step:
                return False
            before, after = ({k: v for k, v in step[side].items() if k != field} for side in ("before", "after"))
            return before == after
        return {UNDO: just(self.undo), REDO: just(self.redo)}

    def record(self, label, before, after, at=None):
        """Keep a batch that changed `before` into `after` as a step, if it changed the graph's
        structure or layout; a new step clears the redo steps. The two are kept as they are, not
        copied, and may share what the batch left alone: patches of the Host's own, which nothing
        changes after. `at`: the Outputs window's stamp for a step made in it (outputs_undo.py), else
        None. Returns whether there was a step to keep."""
        if structure(before) == structure(after):
            return False
        self.undo.append({"label": label, "before": _graph(before), "after": _graph(after), "at": at})
        del self.undo[:-LIMIT]
        self.redo = []
        return True

    def stamped(self, back):
        """The newest step Undo (back) or Redo would come to that was made in the Outputs window:
        (its stamp, its label, whether it is the very next one), or None."""
        steps = self.undo if back else self.redo
        return next(((s["at"], s["label"], s is steps[-1]) for s in reversed(steps) if s.get("at") is not None), None)

    def record_values(self, label, changes):
        """Keep a reset as a step: `changes`, [(instance id, parameter id, value before, value
        after)] (Host.reset's values: real units, or None for one following a host-wide value).
        A new step clears the redo steps."""
        self.undo.append({"label": label, "values": [tuple(c) for c in changes]})
        del self.undo[:-LIMIT]
        self.redo = []

    def record_states(self, label, changes):
        """Keep a copy, swap or reset to defaults (Host.copy_values ...) as a step: `changes`,
        [(instance id, state before, state after)] (instance_values.py's states). A new step clears
        the redo steps."""
        self.undo.append({"label": label, "states": [tuple(c) for c in changes]})
        del self.undo[:-LIMIT]
        self.redo = []

    def states(self, back):
        """What Undo (back) or Redo gives when its step is a copy's, swap's or reset to defaults':
        [(instance id, state)]; None when its step is another kind, or there is none."""
        steps = self.undo if back else self.redo
        if not steps or "states" not in steps[-1]:
            return None
        return [(i, before if back else after) for i, before, after in steps[-1]["states"]]

    def values(self, back):
        """What Undo (back) or Redo sets when its step is a reset's: [(instance id, parameter id,
        value)]; None when its step is the graph's, or there is none (target says so)."""
        steps = self.undo if back else self.redo
        if not steps or "values" not in steps[-1]:
            return None
        return [(i, p, before if back else after) for i, p, before, after in steps[-1]["values"]]

    def target(self, current, back):
        """The patch Undo (back) or Redo swaps in for `current`, and the step's label. Raises
        ManifestError when there is nothing to undo (redo) or the graph has changed since."""
        steps = self.undo if back else self.redo
        word = "undo" if back else "redo"
        if not steps:
            raise ManifestError(f"Nothing to {word} in the node graph")
        step = steps[-1]
        left, wanted = (step["after"], step["before"]) if back else (step["before"], step["after"])
        if structure(current) != structure(left):
            raise ManifestError(f"can't {word} {step['label']}: the node graph has changed since")
        return restore(current, wanted), step["label"]

    def unstamp(self, at):
        """A step made in the Outputs window (its stamp `at`) that the window has taken back without it."""
        for step in self.undo + self.redo:
            if step.get("at") == at:
                step["at"] = None

    def moved(self, back, at=None):
        """Undo (back) or Redo applied: its step goes to the other side. `at`: the batch's stamp, a
        step made in the Outputs window's from now on."""
        src, dst = (self.undo, self.redo) if back else (self.redo, self.undo)
        step = src.pop()
        dst.append(step if step.get("at") is None else {**step, "at": at})
