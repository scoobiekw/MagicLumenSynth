"""The Matrix router (#86): which input each of a Matrix instance's outputs shows.

A Matrix (lumensynth/modules/matrix) has a growing row of picture inputs, input1, input2, ...,
and a growing row of picture outputs, output1, output2, ... (manifest "grows": each keeps one
spare). Each output has a whole-number parameter of the same name, output<n>, holding the number
of the input it shows: 0 is nothing. A Crosspoint is one such input-to-output connection; an
input can feed any number of outputs. Changes wait for the Matrix's quantize point, as a Bus
router's cuts do, and those waiting for the same point land together in the order they came.
Its pass runs once per output (a per-port pass, graph.py): the matrix service (services.py)
binds the selected input's wire, and an output with nothing selected, an unwired input or one
past the last shows transparent black. It never fades, and reads any kind as its picture.
"""
MATRIX = "matrix"       # the Matrix module's id (and its host service's name)
INPUT = "input"         # the growing input's id: ports input1, input2, ...
OUTPUT = "output"       # the growing output's id, and its per-port parameter's: output1, ...


def is_matrix(inst):
    """Whether an instance (graph.Instance) is a Matrix."""
    return MATRIX in inst.manifest.services


def number(port, row):
    """A grown port's number in its row ("input3" -> 3)."""
    return int(port[len(row):])


def selected(inst, values=None):
    """{output port id: the input port id it shows, or None} for a Matrix instance
    (graph.Instance). `values`: its parameter values now (else its targets)."""
    values = inst.values.targets if values is None else values
    inputs = {p.id for p in inst.manifest.inputs}
    out = {}
    for port in inst.manifest.outputs:
        n = int(round(values[port.id])) if port.id in values else 0
        source = f"{INPUT}{n}"
        out[port.id] = source if n >= 1 and source in inputs else None
    return out
