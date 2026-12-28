"""The Perform view (scoobiekw/MagicLumenSynth#403): the few parameters picked for the show, in a
pane of their own, set large, in the order they were picked.

As a Group's Controls (groups.py) pick an inner parameter to show on the Group, the Perform view
picks any instance's parameters, from the whole patch: right-click a parameter > Show in Perform
view. It is a view: an entry is the parameter itself, not a copy, so its OSC address, MIDI map,
Presets and Modulators are the instance's. The patch's "perform" field holds the entries:
    [{"param": ["routera", "take"]}, {"param": ["mixer", "crossfade"], "name": "Fade"}, ...]
- param: [instance id, parameter id]; a parameter is in the view once at most.
- name: what the pane calls it, if not the parameter's own name (shown under its instance's
  name; a TouchOSC export calls it "<instance name> · <parameter>").
A patch without the field has nothing picked; the last entry removed takes the field away, so a
patch saved without picking anything is as it was.

The edit ops (edits.py; each compiles nothing):
    {"op": "show_in_perform", "param": [instance, parameter], "name"?}     added at the end
    {"op": "remove_from_perform", "param": [instance, parameter]}
    {"op": "move_in_perform", "param": [instance, parameter], "to": n}      to place n (0 first)
Every edit batch ends with prune: an entry whose instance went (removed from the page or over
OSC) goes too. The TouchOSC export (touchosc_export.py) lays out the same entries.
"""
import copy

from .manifest import ManifestError

FIELD = "perform"                   # the patch's field
SHOW, HIDE, MOVE = "show_in_perform", "remove_from_perform", "move_in_perform"
OPS = (SHOW, HIDE, MOVE)


def of(patch):
    """The patch's Perform view entries (its own list, not a copy); [] when it has none."""
    found = patch.get(FIELD)
    return found if isinstance(found, list) else []


def _pair(v):
    return isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, str) and x for x in v)


def _param(patch, edit, find_instance):
    param = edit.get("param")
    if not _pair(param):
        raise ManifestError(f"a Perform view entry's parameter is [instance, parameter], not {param!r}")
    return [find_instance(patch, param[0]), param[1]]


def _entry(patch, param):
    return next((e for e in of(patch) if list(e["param"]) == list(param)), None)


def apply(patch, edit, find_instance):
    """Apply one Perform view edit (OPS) to `patch` (edits.apply's: its own dict, not its values). Raises ManifestError."""
    op = edit.get("op")
    param = _param(patch, edit, find_instance)
    found = _entry(patch, param)
    if op == SHOW:
        if found is not None:
            raise ManifestError(f"{param[0]}/{param[1]} is in the Perform view already")
        entry = {"param": param}
        name = edit.get("name")
        if isinstance(name, str) and name.strip():
            entry["name"] = name.strip()
        patch[FIELD] = [*of(patch), entry]
        return
    if found is None:
        raise ManifestError(f"{param[0]}/{param[1]} isn't in the Perform view")
    rest = [e for e in of(patch) if e is not found]
    if op == HIDE:
        patch[FIELD] = rest
    else:                                           # MOVE
        to = edit.get("to")
        if not isinstance(to, int) or isinstance(to, bool):
            raise ManifestError(f"a place in the Perform view is a whole number, not {to!r}")
        rest.insert(max(0, min(to, len(rest))), found)
        patch[FIELD] = rest


def prune(patch):
    """Keep the Perform view in step with the patch's instances (after every edit batch, and when
    a patch loads): an entry that isn't one, repeats one, or names an instance that went, goes;
    none left takes the field away."""
    if FIELD not in patch:
        return patch
    here = {i["id"] for i in patch.get("instances", [])}
    kept, seen = [], set()
    for e in of(patch):
        if not isinstance(e, dict) or not _pair(e.get("param")) or e["param"][0] not in here:
            continue
        key = tuple(e["param"])
        if key in seen:
            continue
        seen.add(key)
        entry = {"param": list(key)}
        if isinstance(e.get("name"), str) and e["name"].strip():
            entry["name"] = e["name"].strip()
        kept.append(entry)
    if kept:
        patch[FIELD] = kept
    else:
        patch.pop(FIELD, None)
    return patch


def rename(entries, old, new):
    """Entries (a copy) with instance id `old` renamed `new`."""
    entries = copy.deepcopy(entries)
    for e in entries:
        if e["param"][0] == old:
            e["param"][0] = new
    return entries


def label(edits):
    """The undo label of a batch of Perform view edits (graph_history.label), or None for another."""
    edits = [e for e in edits if isinstance(e, dict)]
    ops = {e.get("op") for e in edits}
    if len(ops) != 1 or not ops <= set(OPS):
        return None
    op = ops.pop()
    param = edits[0].get("param") if _pair(edits[0].get("param")) else ["", ""]
    what = f"{param[0]} {param[1].replace('_', ' ')}".strip()
    return {SHOW: f"Show {what} in the Perform view", HIDE: f"Remove {what} from the Perform view",
            MOVE: f"Move {what} in the Perform view"}[op]
