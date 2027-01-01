"""The Bus router (#42), one of the Router family's two kinds (routers.py).

A Bus router (lumensynth/modules/router) has a growing row of picture inputs, input1, input2,
... (manifest "grows": one spare is always unwired), and two outputs, its buses, `program` and
`preview`, each with a whole-number parameter of the same name naming the input it shows (1 is
input1). Setting `program` is a direct cut and waits for the Bus router's quantize point; `take`
(a Trigger) swaps the two there (manifest "quantize" and "swaps", landed by the Host). With the same
input on both buses a Take changes nothing, unless `restart_same` is on: then it is a cut from that
input to itself, and a Media on air only through the Bus router whose off_air is "stop" plays from
its start again (Graph.retaken and recut; media_host.py). Its pass is
a hard cut: the router service (services.py) binds the selected inputs' wires, and an input that
is empty, or past the last, shows transparent black. It never fades, and switches pictures only
(any other kind reads as its picture).

Unlike a Matrix, a Bus router with `keep_preview` on (the default) keeps the input on its Preview
bus running, as a preview, even when nothing shows it (on_air.py): it is what is lined up next, and
a Take cuts to a picture that is already moving. With `keep_preview` off its Preview bus only
selects: what it selects runs only while something shows it, normally a Viewer following Selected
(viewers.py), so a chain lined up next costs nothing until it is looked at or taken; a Take still
puts it on air, from the frame it was last left at. Its Program input runs when the Bus router's
picture reaches an Output, as anything does.
"""
SERVICE = "router"      # its host service's name, and its LumenSynth module's id
BUSES = ("program", "preview")
BUS_NAMES = {"program": "Program", "preview": "Preview"}
KEPT_PREVIEWED = ("preview",)      # the buses whose inputs it keeps running (routers.kept_previewed)
KEEP = "keep_preview"              # the toggle that keeps them running (on by default)
RESTART = "restart_same"           # the toggle that makes a Take to the same input a cut (off by default)


def is_bus_router(inst):
    """Whether an instance (graph.Instance) is a Bus router."""
    return SERVICE in inst.manifest.services
