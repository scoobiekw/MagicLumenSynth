"""The on_controller flag (scoobiekw/MagicLumenSynth#688): which of an instance's parameters the
controller layout shows. All of them, until the instance says otherwise per parameter in its
"on_controller" field:
    "on_controller": {"zoom": false, "rotate": false}
Only false says anything, so a patch saved without it is as it was. A flagged parameter is left
off the layout the generator makes (touchosc_export.py: its pages, the strip and a Source panel's
marks) and out of what a Layout document's builder adds with its module whole
(docs/controller-layout-document.md); it is still a parameter everywhere else, and still answers
over OSC and MIDI. A flag for a parameter the module no longer has is kept, unused, as the
patch's other fields for one are.

A Group's Control carries the same flag on itself ("on_controller": false on the Control,
groups.on_controller), since a Control is shown or not apart from the parameter under it. Not a
Performance mark (performance_marks.py): that picks the few an instance offers to play live under
a Matrix output; this takes a parameter off the controller altogether.

The edit op (edits.py; compiles nothing, a step of the node graph's Undo):
    {"op": "on_controller", "param": [instance, parameter], "shown": true|false}
    {"op": "on_controller", "id": a Group's, "control": its Control's id, "shown": true|false}
The page toggles it: right-click a parameter, or a Group's Control > Allow on controller. The field
keeps only false, and is left out when it has none (scoobiekw/MagicLumenSynth#835).
"""
FIELD = "on_controller"             # an instance's field: {parameter id: false}; a Control's own flag
OP = "on_controller"
OPS = (OP,)


def off(manifest, raw):
    """The ids of the parameters instance `raw` (its patch entry, or its fields beside the
    Host's own: graph.Instance.extra) keeps off the controller layout, matched as
    Manifest.parameter matches one (ignoring case, a renamed parameter by its old id)."""
    found = raw.get(FIELD) if isinstance(raw, dict) else None
    if not isinstance(found, dict):
        return frozenset()
    flagged = (manifest.parameter(pid) for pid, v in found.items() if v is False)
    return frozenset(p.id for p in flagged if p is not None)


def shown(manifest, raw, pid):
    """Whether the instance's parameter `pid` (its module's id for it) is on the controller layout."""
    return pid not in off(manifest, raw)


def asked(edit):
    """Whether an on_controller edit asks for its control to be shown. Raises ValueError."""
    if not isinstance(edit.get("shown"), bool):
        raise ValueError(f"a control is shown on the controller true or false, not {edit.get('shown')!r}")
    return edit["shown"]


def apply(patch, edit, own_instance):
    """Apply a parameter's on_controller edit to `patch` (edits.apply's; a Control's is
    groups.show_on_controller's). own_instance(patch, iid) gives the instance as a dict the edit may
    change. Raises ValueError (edits.py makes it a ManifestError: importing that here would close a
    loop of imports)."""
    param, shows = edit.get("param"), asked(edit)
    if not (isinstance(param, (list, tuple)) and len(param) == 2 and all(isinstance(x, str) and x for x in param)):
        raise ValueError(f"a parameter on the controller is [instance, parameter], not {param!r}")
    inst = own_instance(patch, param[0])
    had = inst.get(FIELD) if isinstance(inst.get(FIELD), dict) else {}
    inst[FIELD] = {**{k: v for k, v in had.items() if k.lower() != param[1].lower()}, **({} if shows else {param[1]: False})}
    normalize(inst)


def normalize(raw, manifest=None):
    """The instance `raw`'s field with only what it says, false, each under its parameter's id where
    `manifest` has it: the field taken away when none is left. Changes `raw`."""
    found = raw.get(FIELD) if isinstance(raw.get(FIELD), dict) else {}
    kept = {}
    for pid, v in found.items():
        if v is False:
            p = manifest.parameter(pid) if manifest is not None else None
            kept[pid if p is None else p.id] = False
    if kept:
        raw[FIELD] = kept
    else:
        raw.pop(FIELD, None)
    return raw


def label(edits, called):
    """The undo label of a batch of on_controller edits (graph_history.label), or None for another.
    `called(edit)`: what the control an edit names is called."""
    edits = [e for e in edits if isinstance(e, dict)]
    if not edits or any(e.get("op") != OP for e in edits):
        return None
    if len(edits) > 1:
        return f"Change {len(edits)} controls on the controller"
    return f"{'Put' if edits[0].get('shown') else 'Leave'} {called(edits[0])} {'on' if edits[0].get('shown') else 'off'} the controller"
