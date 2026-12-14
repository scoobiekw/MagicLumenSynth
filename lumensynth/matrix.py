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

With `use_take` on (a toggle, kept in the patch), crosspoint changes are held instead: nothing
routes until `take` (a Trigger) is fired, and then every held change waits for the quantize point
and lands there together, the last change to each output winning. Turning use take off sends what
is held on as ordinary changes. What is held lives in the Host, not the patch.

A Salvo is a named set of 1 to n crosspoints, kept in the patch with its Matrix ("salvos":
{name: {output port: input number}}). Saving one takes what is held for Take, or, with nothing
held, every output's routing as it stands. Loading one holds its crosspoints for Take while use
take is on, and otherwise applies them at once, without waiting for the quantize point. The Host
saves, loads and removes them (/lumensynth/<matrix>/salvo/save|load|remove <name>).

Its grid in the Parameters pane shows its Visible points: a point hidden there (edits.py's view
edit, kept in the patch's "hidden") still routes; wiring a port shows it again, and a row's new
spare starts shown.
"""
import math

from . import edits  # read at call time: edits imports this module, through groups, manifest and routers

SERVICE = "matrix"      # its host service's name, and its LumenSynth module's id
KEEPS_SELECTED_ON_AIR = False
CROSSPOINT = "output"   # the per-port parameter declaration: output<n>, the input it shows
USE_TAKE = "use_take"   # the toggle that holds crosspoint changes for Take
TAKE = "take"           # the Trigger that lands them
SALVOS = "salvos"       # the patch's field of an instance (graph.Instance.extra) keeping its Salvos
MAX_SALVO_NAME = 64
MAX_CELL = 96           # px: the Matrix pane's cells grow with it up to this (the page's matrixPane)


def is_matrix(inst):
    """Whether an instance (graph.Instance) is a Matrix."""
    return SERVICE in inst.manifest.services


def holds(inst, p=None):
    """Whether a Matrix instance (graph.Instance) holds crosspoint changes for Take (use take is
    on); with a parameter p, whether it holds changes to p (one of its crosspoints)."""
    if not is_matrix(inst) or not inst.values.targets.get(USE_TAKE):
        return False
    return p is None or (p.port is not None and p.port[0] == CROSSPOINT)


def salvos(inst):
    """A Matrix instance's Salvos, {name: {output port: input number}}: those well formed."""
    raw = inst.extra.get(SALVOS)
    if not isinstance(raw, dict):
        return {}
    return {str(name): {str(port): int(n) for port, n in ports.items()
                        if isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n)}
            for name, ports in raw.items() if isinstance(ports, dict)}


def salvo_names(inst):
    """A Matrix instance's Salvos' names, sorted ignoring case."""
    return sorted(salvos(inst), key=str.casefold)


def salvo_name(name):
    """A Salvo's name as kept (trimmed). Raises ValueError for an empty or over-long one."""
    name = name.strip() if isinstance(name, str) else ""
    if not 0 < len(name) <= MAX_SALVO_NAME:
        raise ValueError(f"a Salvo's name is 1 to {MAX_SALVO_NAME} characters")
    return name


def hidden(inst):
    """The ids of a Matrix instance's (graph.Instance) hidden points: those not Visible points."""
    return set(inst.extra.get(edits.HIDDEN, []))


def grid(inst, instances, pending, held=None):
    """A Matrix instance's (graph.Instance) grid, as the Parameters pane draws it:
    {"inputs":  [{"id", "number", "source": the name of the instance wired in or None, "wired",
                  "hidden"}],
     "outputs": [{"id", "number", "feeds": the names of the instances it is wired into, in
                  patch order, "wired", "hidden", "live": the input number it shows now (0:
                  none), "pending": the input number waiting for the quantize point, or None,
                  "held": the input number held for Take, or None}],
     "hidden_live": how many hidden outputs show an input, "use_take": whether it holds changes
     for Take, "salvos": its Salvos' names}
    `instances`: the patch's, {id: graph.Instance}, in patch order. `pending`: {output port: the
    input number waiting for the quantize point}, for those that have one. `held`: the same, held
    for Take."""
    hide, held = hidden(inst), held or {}
    inputs = []
    for p in inst.manifest.inputs:
        src = inst.wires.get(p.id)
        inputs.append({"id": p.id, "number": p.number, "source": instances[src[0]].name if src else None,
                       "wired": src is not None, "hidden": p.id in hide})
    outputs = []
    for p in inst.manifest.outputs:
        feeds = [o.name for o in instances.values() for source in o.wires.values() if source == (inst.id, p.id)]
        waiting, kept = pending.get(p.id), held.get(p.id)
        outputs.append({"id": p.id, "number": p.number, "feeds": feeds, "wired": bool(feeds),
                        "hidden": p.id in hide, "live": int(round(inst.values.targets[p.id])),
                        "pending": None if waiting is None else int(round(waiting)),
                        "held": None if kept is None else int(round(kept))})
    return {"inputs": inputs, "outputs": outputs,
            "hidden_live": sum(1 for o in outputs if o["hidden"] and o["live"]),
            "use_take": holds(inst), "salvos": salvo_names(inst)}
