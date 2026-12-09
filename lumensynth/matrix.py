"""The Matrix router (#59), one of the Router family's two kinds (routers.py).

A Matrix (lumensynth/modules/matrix) has a growing row of picture inputs, input1, input2, ...,
and a growing row of picture outputs, output1, output2, ... (manifest "grows": each keeps one
spare). Each output has a whole-number parameter of the same name, output<n>, holding the number
of the input it shows: 0 is nothing. A Crosspoint is one such input-to-output connection; an
input can feed any number of outputs. Changes wait for the Matrix's quantize point, as a Bus
router's cuts do, and those waiting for the same point land together in the order they came.
Its pass runs once per output (a per-port pass, graph.py): the matrix service (services.py)
binds the selected input's wire, and an output with nothing selected, an unwired input or one
past the last shows transparent black. It never fades, and reads any kind as its picture.

Its grid in the Parameters pane shows its Visible points: a point hidden there (edits.py's view
edit, kept in the patch's "hidden") still routes; wiring a port shows it again, and a row's new
spare starts shown.
"""
from .edits import HIDDEN

SERVICE = "matrix"      # its host service's name, and its LumenSynth module's id
KEEPS_SELECTED_ON_AIR = False


def is_matrix(inst):
    """Whether an instance (graph.Instance) is a Matrix."""
    return SERVICE in inst.manifest.services


def hidden(inst):
    """The ids of a Matrix instance's (graph.Instance) hidden points: those not Visible points."""
    return set(inst.extra.get(HIDDEN, []))


def grid(inst, instances, pending):
    """A Matrix instance's (graph.Instance) grid, as the Parameters pane draws it:
    {"inputs":  [{"id", "number", "source": the name of the instance wired in or None, "wired",
                  "hidden"}],
     "outputs": [{"id", "number", "feeds": the names of the instances it is wired into, in
                  patch order, "wired", "hidden", "live": the input number it shows now (0:
                  none), "pending": the input number waiting for the quantize point, or None}],
     "hidden_live": how many hidden outputs show an input}
    `instances`: the patch's, {id: graph.Instance}, in patch order. `pending`: {output port: the
    input number waiting for the quantize point}, for those that have one."""
    hide = hidden(inst)
    inputs = []
    for p in inst.manifest.inputs:
        src = inst.wires.get(p.id)
        inputs.append({"id": p.id, "number": p.number, "source": instances[src[0]].name if src else None,
                       "wired": src is not None, "hidden": p.id in hide})
    outputs = []
    for p in inst.manifest.outputs:
        feeds = [o.name for o in instances.values() for source in o.wires.values() if source == (inst.id, p.id)]
        waiting = pending.get(p.id)
        outputs.append({"id": p.id, "number": p.number, "feeds": feeds, "wired": bool(feeds),
                        "hidden": p.id in hide, "live": int(round(inst.values.targets[p.id])),
                        "pending": None if waiting is None else int(round(waiting))})
    return {"inputs": inputs, "outputs": outputs,
            "hidden_live": sum(1 for o in outputs if o["hidden"] and o["live"])}
