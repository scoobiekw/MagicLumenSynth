"""Performance marks (scoobiekw/MagicLumenSynth#552): which of an instance's parameters are marked
for performance, the few it offers to play live. The TouchOSC export (#548) draws faders for the
marked parameters of whatever generator a Matrix output routes, under that output's grid.

Not the Perform view (perform.py): that is the patch's one pick list, from any instance, in the
order picked; a performance mark is each instance's own, and its marked parameters come in their
module's order (GLOSSARY.md "Performance mark").

The default is the module's: a manifest parameter's "perform": true (manifest.py), or its
dialect's rule for a shader (MilkDrop: milkdrop_sources.PERFORM, its time speed and audio
response; ISF: every INPUT and the time speed; Shadertoy: the time speed and iMouse x, y). An
instance overrides it per parameter in its "performance" field:
    "performance": {"spin": false, "count": true}
only where it differs from the default (the host drops an override that matches it: normalize),
and the field is left out when it has none, so a patch saved without marking is as it was. An
override for a parameter the module no longer has is kept, unused, as the patch's other fields
for one are.

The edit op (edits.py; compiles nothing, a step of the node graph's Undo):
    {"op": "mark_for_performance", "param": [instance, parameter], "marked": true|false}
The Parameters pane toggles it: right-click a parameter > Show on Nest page when routed.
"""
from .manifest import ManifestError

FIELD = "performance"               # an instance's field: {parameter id: marked}
OP = "mark_for_performance"
OPS = (OP,)


def overrides(raw):
    """An instance's overrides ({parameter id: bool}; its own dict, not a copy), {} when none."""
    found = raw.get(FIELD) if isinstance(raw, dict) else None
    return found if isinstance(found, dict) else {}


def _resolved(manifest, raw):
    """The instance's overrides keyed by its module's parameter ids: matched as Manifest.parameter
    matches one (ignoring case, a renamed parameter by its old id); one for none, left out."""
    out = {}
    for pid, v in overrides(raw).items():
        p = manifest.parameter(pid) if isinstance(v, bool) else None
        if p is not None and (pid == p.id or p.id not in out):     # its own id wins
            out[p.id] = v
    return out


def marked(manifest, raw):
    """The ids of the instance's parameters marked for performance, in its module's order
    (`manifest` as the instance has it, rows grown), leaving out the ones the page hides."""
    found = _resolved(manifest, raw)
    return [p.id for p in manifest.parameters if not p.hidden and found.get(p.id, p.perform)]


def apply(patch, edit, find_instance):
    """Apply a mark_for_performance edit to `patch` (edits.apply's own copy): the override is set
    as asked; Host normalizes it against the module. Raises ManifestError."""
    param = edit.get("param")
    if not (isinstance(param, (list, tuple)) and len(param) == 2 and all(isinstance(x, str) and x for x in param)):
        raise ManifestError(f"a performance mark's parameter is [instance, parameter], not {param!r}")
    if not isinstance(edit.get("marked"), bool):
        raise ManifestError(f"a performance mark is marked true or false, not {edit.get('marked')!r}")
    iid = find_instance(patch, param[0])
    inst = next(i for i in patch["instances"] if i["id"] == iid)
    inst[FIELD] = {**overrides(inst), param[1]: edit["marked"]}


def normalize(raw, manifest):
    """The instance `raw`'s overrides kept only where they differ from its module (`manifest`):
    the field taken away when none is left. Parameters are matched ignoring case (an edit may
    name one as OSC does), each override kept under the module's id. Changes `raw`."""
    found = overrides(raw)
    if not found:
        raw.pop(FIELD, None)
        return raw
    kept = {}
    for pid, v in found.items():
        if not isinstance(v, bool):
            continue
        p = manifest.parameter(pid)
        if p is None:
            kept[pid] = v                   # a parameter the module hasn't (now): kept, unused
        elif v != p.perform:
            kept[p.id] = v
        else:
            kept.pop(p.id, None)
    if kept:
        raw[FIELD] = kept
    else:
        raw.pop(FIELD, None)
    return raw


def label(before, edits):
    """The undo label of a batch of performance marks (graph_history.label), or None for another."""
    edits = [e for e in edits if isinstance(e, dict)]
    if not edits or any(e.get("op") != OP for e in edits):
        return None
    if len(edits) > 1:
        return f"Change {len(edits)} performance marks"
    param = edits[0].get("param") or ["", ""]
    inst = next((i for i in before.get("instances", []) if str(i.get("id", "")).lower() == str(param[0]).lower()), {})
    what = f"{inst.get('name') or param[0]} {str(param[1]).replace('_', ' ')}".strip()
    return f"Mark {what} for performance" if edits[0].get("marked") else f"Unmark {what} for performance"
