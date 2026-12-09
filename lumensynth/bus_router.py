"""The Bus router (#42), one of the Router family's two kinds (routers.py).

A Bus router (lumensynth/modules/router) has a growing row of picture inputs, input1, input2,
... (manifest "grows": one spare is always unwired), and two outputs, its buses, `program` and
`preview`, each with a whole-number parameter of the same name naming the input it shows (1 is
input1). Setting `program` is a direct cut and waits for the Bus router's quantize point; `take`
(a Trigger) swaps the two there (manifest "quantize" and "swaps", landed by the Host). Its pass is
a hard cut: the router service (services.py) binds the selected inputs' wires, and an input that
is empty, or past the last, shows transparent black. It never fades, and switches pictures only
(any other kind reads as its picture).

Unlike a Matrix, a Bus router keeps the inputs on its buses on air even when nothing watches the
Bus router itself (on_air.py): Program is what the show sends, Preview what is lined up next.
"""
SERVICE = "router"      # its host service's name, and its LumenSynth module's id
BUSES = ("program", "preview")
BUS_NAMES = {"program": "Program", "preview": "Preview"}
KEEPS_SELECTED_ON_AIR = True


def is_bus_router(inst):
    """Whether an instance (graph.Instance) is a Bus router."""
    return SERVICE in inst.manifest.services
