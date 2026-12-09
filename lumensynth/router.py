"""The Router (#68): which of a Router instance's inputs are on its Program and Preview buses.

A Router (lumensynth/modules/router) has a growing row of picture inputs, input1, input2, ...
(manifest "grows": one spare is always unwired), and two whole-number parameters, `program` and
`preview`, naming the input on each bus (1 is input1). Setting `program` is a direct cut and
waits for the Router's quantize point; `take` (a Trigger) swaps the two there (manifest
"quantize" and "swaps", landed by the Host). Its pass is a hard cut: the router service
(services.py) binds the selected inputs' wires, and an input that is empty, or past the last,
shows transparent black. The Router never fades, and switches pictures only (any other kind
reads as its picture).
"""
ROUTER = "router"       # the Router module's id (and its host service's name)
BUSES = ("program", "preview")
BUS_NAMES = {"program": "Program", "preview": "Preview"}
INPUT = "input"         # the growing input's id: ports input1, input2, ...


def is_router(inst):
    """Whether an instance (graph.Instance) is a Router."""
    return ROUTER in inst.manifest.services


def selected(inst, values=None):
    """{bus: input port id or None} for a Router instance (graph.Instance): the input each bus
    shows, None where the index is past its inputs. `values`: its parameter values now (else
    its targets)."""
    values = inst.values.targets if values is None else values
    ports = {p.id for p in inst.manifest.inputs}
    out = {}
    for bus in BUSES:
        port = f"{INPUT}{int(round(values[bus]))}"
        out[bus] = port if port in ports else None
    return out
