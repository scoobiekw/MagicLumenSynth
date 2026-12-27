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

Its ports have labels (#551, label): an input's is the name of what is wired into it (routers.
source_name: an instance's display name, or its Group's when it is in a Group the Matrix isn't, or
another Matrix's output label), an unwired one's its number; an output's is a name given it in the
Matrix, kept in the patch with it ("labels": {output port: text}), else "Output <n>". A label is
kept by number, also while its output is gone (its row shrunk), and shows again when it is back.
The label edit (edits.py) names one, a step of Undo: the grid's output header (double-click) and
/lumensynth/<matrix>/label/<output> <text> send it. A Bus router input wired from an output
takes its label (routers.input_label; an unnamed one's after the Matrix's name), as do the
TouchOSC export's buttons.

Its grid in the Parameters pane shows its Visible points: a point hidden there (edits.py's view
edit, kept in the patch's "hidden") still routes; wiring a port shows it again, and a row's new
spare starts shown.

A Feedback crosspoint routes an input into an output that can lead back to that input's source:
the loop it closes runs one frame behind (graph.py). It is allowed, but never by accident: the rule
(feedback) is a static check over the patch's wires, taking every choice of any other Router (so
routing Side A into Deck 1 is one even while no side picks Deck 1), and this Matrix's own other
crosspoints as they stand, are waiting or are held. The Host refuses a plain set of one and takes
a confirmed one, its value followed by "confirm" (/lumensynth/<matrix>/output4 26 confirm): the
page asks first (Route / Cancel), and an exported TouchOSC button needs a hold
(touchosc_export.feedback_button). Recalls apply without asking, a Salvo's load or a Preset's
recall: one was confirmed when it was made. Modulating a crosspoint (its depth) is not asked either.

Its Filter (#640) says which Sources each output offers: kept in the patch with the Matrix
("filter": {output port: [the input numbers left unchecked]}), an output with none unchecked
offering every input. The Matrix does the filtering, no panel does (#941): `offered` is each
output's list, which goes out as feedback (/lumensynth/<matrix>/<output>/offered <n> ...) for a
panel to draw as it comes, so 25 buttons serve a bigger Matrix and each slot tab offers its own
set; and an output routes nothing it doesn't offer (`offers`), whatever asks: a message, a change
landing at its point or on Take, a Salvo, a Preset (Values.refuses, graph.Instance.play), a
modulator (`served`). It cuts nothing: an input already on an output when it is left out stays
until another is routed there, and a patch opens as it was saved. A Safe Salvo (`is_safe`: the
panic button) loads whole. The page's Matrix pane edits the Filter (its Filter mode: a cell checks
or unchecks instead of routing), over OSC /lumensynth/<matrix>/filter/<output> <input> <1 checked |
0>, and /lumensynth/<matrix>/filter/clear checks every one again; each output's unchecked inputs go
out too (/lumensynth/<matrix>/<output>/filtered <n> ...), for layouts exported before /offered. A Filter set is a named copy of the
whole Filter, kept beside the Salvos ("filter_sets": {name: {output port: [numbers]}}) and saved,
loaded (replacing the Filter) and removed as they are (/lumensynth/<matrix>/filterset/save|load|
remove <name>; feedback /lumensynth/<matrix>/filterset/loaded <name>, the one loaded last).
"""
import math
import re

from . import edits  # read at call time: edits imports this module, through groups, manifest and routers
from . import routers  # read at call time: routers imports this module

SERVICE = "matrix"      # its host service's name, and its LumenSynth module's id
KEPT_PREVIEWED = ()
CROSSPOINT = "output"   # the per-port parameter declaration: output<n>, the input it shows
USE_TAKE = "use_take"   # the toggle that holds crosspoint changes for Take
TAKE = "take"           # the Trigger that lands them
SALVOS = "salvos"       # the patch's field of an instance (graph.Instance.extra) keeping its Salvos
MAX_SALVO_NAME = 64
FILTER = "filter"       # the patch's field of an instance keeping its Filter: {output port: [unchecked inputs]}
FILTER_SETS = "filter_sets"     # and its Filter sets: {name: Filter}
LABELS = "labels"       # the patch's field of an instance keeping its outputs' labels
MAX_LABEL = 32          # characters: a label fits a button
CONFIRM = "confirm"     # a crosspoint set's last argument confirming a Feedback crosspoint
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


def _numbers(raw):
    """A list of input numbers as kept: whole, positive, each once, in order; [] for junk."""
    if not isinstance(raw, list):
        return []
    return sorted({int(n) for n in raw if isinstance(n, (int, float)) and not isinstance(n, bool)
                   and math.isfinite(n) and n >= 1})


def _filter_of(raw):
    """{output port: [unchecked input numbers]} from a kept Filter: well-formed ports, none empty."""
    if not isinstance(raw, dict):
        return {}
    out = {str(port): _numbers(ns) for port, ns in raw.items() if is_output(str(port))}
    return {port: ns for port, ns in out.items() if ns}


def filtered(inst):
    """A Matrix instance's Filter (#640): {output port: the input numbers unchecked for it}, for
    the outputs that have any (an instance's "filter", graph.Instance.extra, or a patch's dict)."""
    return _filter_of(inst.get(FILTER) if isinstance(inst, dict) else inst.extra.get(FILTER))


def filter_sets(inst):
    """A Matrix instance's Filter sets, {name: Filter}: those well formed."""
    raw = inst.extra.get(FILTER_SETS)
    if not isinstance(raw, dict):
        return {}
    return {str(name): _filter_of(f) for name, f in raw.items() if isinstance(f, dict)}


def filter_set_names(inst):
    """A Matrix instance's Filter sets' names, sorted ignoring case."""
    return sorted(filter_sets(inst), key=str.casefold)


def _left_out(inst, port):
    """The input numbers a Matrix instance's Filter leaves out of output `port`: filtered's for it
    alone (asked every frame, and for each output as feedback is listed)."""
    raw = inst.extra.get(FILTER)
    return _numbers(raw.get(port)) if isinstance(raw, dict) else []


def offered(inst, port):
    """The input numbers output `port` of a Matrix instance offers, in order: with no Filter on it
    every input, wired or not, so each keeps its place on a panel; with one, its checked, wired
    ones."""
    off = set(_left_out(inst, port))
    return [p.number for p in inst.manifest.inputs if not off or (p.number not in off and p.id in inst.wires)]


def offers(inst, port, n):
    """Whether output `port` of a Matrix instance takes input number n now: any its Filter leaves
    in, nothing (0), and the one it shows already, which stays though left out since."""
    n = int(round(n))
    return n < 1 or n == int(round(inst.values.targets.get(port, 0))) or n not in _left_out(inst, port)


def served(inst, port, n):
    """The input number output `port` of a Matrix instance shows when its crosspoint stands at n: n,
    or over an input its Filter leaves out (a modulator sweeping there) the one routed to it."""
    return n if offers(inst, port, n) else inst.values.targets[port]


SAFE = re.compile(r"safe\b", re.IGNORECASE)


def is_safe(name):
    """Whether a Salvo is a Safe one (its name starts with the word Safe): the panic button, set
    apart on a controller, held to load, and loaded whole whatever the Filter leaves out."""
    return SAFE.match(name.strip()) is not None


def safely_routed(inst, salvo, port, n):
    """Whether input number n on output `port` of a Matrix instance is what `salvo` (its Salvo loaded
    last, "": none) holds for it, and that a Safe one: it lands though the Filter leaves it out."""
    return is_safe(salvo) and salvos(inst).get(salvo, {}).get(port) == int(round(n))


def salvo_names(inst):
    """A Matrix instance's Salvos' names, sorted ignoring case."""
    return sorted(salvos(inst), key=str.casefold)


def salvo_name(name):
    """A Salvo's name as kept (trimmed). Raises ValueError for an empty or over-long one."""
    name = name.strip() if isinstance(name, str) else ""
    if not 0 < len(name) <= MAX_SALVO_NAME:
        raise ValueError(f"a Salvo's name is 1 to {MAX_SALVO_NAME} characters")
    return name


def labels(inst):
    """A Matrix instance's outputs' labels as set, {output port: text}: those well formed (an
    instance's "labels", graph.Instance.extra, or a patch's instance dict)."""
    raw = inst.get(LABELS) if isinstance(inst, dict) else inst.extra.get(LABELS)
    if not isinstance(raw, dict):
        return {}
    return {str(port): text.strip() for port, text in raw.items() if isinstance(text, str) and text.strip()}


def label_text(text):
    """An output's label as kept (trimmed). Raises ValueError for an empty or over-long one."""
    text = text.strip() if isinstance(text, str) else ""
    if not 0 < len(text) <= MAX_LABEL:
        raise ValueError(f"an output's label is 1 to {MAX_LABEL} characters")
    return text


def is_output(port):
    """Whether `port` is a Matrix output's id: output<n>, n from 1."""
    return isinstance(port, str) and re.fullmatch(r"output[1-9]\d*", port) is not None


def output_label(inst, port):
    """A Matrix instance's output `port` label: the name set for it, else "Output <n>"."""
    return labels(inst).get(port) or f"Output {port[len(CROSSPOINT):]}"


def label(inst, port, instances, groups=()):
    """A Matrix instance's port label (#551): an output's (output_label), or an input's
    (routers.input_label: the name of what is wired into it, else its number). `instances`: the
    patch's, {id: graph.Instance}; `groups`: the patch's Groups (groups.of)."""
    if is_output(port):
        return output_label(inst, port)
    return routers.input_label(inst, port, instances, groups)


def hidden(inst):
    """The ids of a Matrix instance's (graph.Instance) hidden points: those not Visible points."""
    return set(inst.extra.get(edits.HIDDEN, []))


def grid(inst, instances, pending, held=None, groups=()):
    """A Matrix instance's (graph.Instance) grid, as the Parameters pane draws it:
    {"inputs":  [{"id", "number", "source": the name of the instance wired in or None, "label":
                  its label, "wired", "hidden"}],
     "outputs": [{"id", "number", "label": its label, "named": whether its label was set,
                  "feeds": the names of the instances it is wired into, in patch order, "wired",
                  "hidden", "live": the input number it shows now (0: none), "pending": the input
                  number waiting for the quantize point, or None, "held": the input number held for
                  Take, or None, "feedback": the numbers of the inputs that routed into it feed back
                  into themselves (feedback), "filtered": the input numbers its Filter unchecks,
                  "refused": those of them it wouldn't take now (offers)}],
     "hidden_live": how many hidden outputs show an input, "use_take": whether it holds changes
     for Take, "salvos": its Salvos' names, "filter_sets": its Filter sets' names}
    `instances`: the patch's, {id: graph.Instance}, in patch order. `pending`: {output port: the
    input number waiting for the quantize point}, for those that have one. `held`: the same, held
    for Take. `groups`: the patch's Groups (groups.of), for the inputs' labels."""
    hide, held, named = hidden(inst), held or {}, labels(inst)
    loops, off = feedback(inst, instances, pending, held), filtered(inst)
    inputs = []
    for p in inst.manifest.inputs:
        src = inst.wires.get(p.id)
        inputs.append({"id": p.id, "number": p.number, "source": instances[src[0]].name if src else None,
                       "label": label(inst, p.id, instances, groups),
                       "wired": src is not None, "hidden": p.id in hide})
    outputs = []
    for p in inst.manifest.outputs:
        feeds = [o.name for o in instances.values() for source in o.wires.values() if source == (inst.id, p.id)]
        waiting, kept = pending.get(p.id), held.get(p.id)
        outputs.append({"id": p.id, "number": p.number, "label": label(inst, p.id, instances),
                        "named": p.id in named, "feeds": feeds, "wired": bool(feeds),
                        "hidden": p.id in hide, "live": int(round(inst.values.targets[p.id])),
                        "pending": None if waiting is None else int(round(waiting)),
                        "held": None if kept is None else int(round(kept)),
                        "feedback": loops.get(p.id, []), "filtered": off.get(p.id, []),
                        "refused": [n for n in off.get(p.id, []) if not offers(inst, p.id, n)]})
    return {"inputs": inputs, "outputs": outputs,
            "hidden_live": sum(1 for o in outputs if o["hidden"] and o["live"]),
            "use_take": holds(inst), "salvos": salvo_names(inst), "filter_sets": filter_set_names(inst)}


def routes(inst, pending=None, held=None):
    """{output port: the input numbers it shows, waits to show or holds for Take} of a Matrix
    instance (graph.Instance): every way its outputs are routed now or soon. `pending`, `held`:
    as grid's."""
    out = {}
    for p in inst.manifest.outputs:
        out[p.id] = {int(round(v)) for v in (inst.values.targets.get(p.id, 0), (pending or {}).get(p.id),
                                              (held or {}).get(p.id)) if v}
    return out


def feedback(inst, instances, pending=None, held=None, every_route=False):
    """A Matrix instance's (graph.Instance) Feedback crosspoints: {output port: the numbers of the
    inputs that, routed into it, would feed back into themselves}, for the outputs that have any.
    An input feeds back through an output when the output port its wire comes from can be reached
    from that output along the patch's wires: through any other instance from any of its inputs to
    all of its outputs (every choice of a Router), and through this Matrix only along its other
    outputs' routes (routes), or with `every_route`, from any input to all its other outputs too,
    as for a layout made now and used after its routes change (touchosc_export.for_patch).
    `instances`: the patch's, {id: graph.Instance}. `pending`, `held`: as grid's."""
    consumers = {}                                  # (instance id, output port) -> [(instance, its input)]
    for other in instances.values():
        for port, source in other.wires.items():
            consumers.setdefault(tuple(source), []).append((other, port))
    routed = routes(inst, pending, held)
    numbers = {p.id: p.number for p in inst.manifest.inputs}
    found = {}
    for out in inst.manifest.outputs:
        seen, todo = {(inst.id, out.id)}, [(inst.id, out.id)]
        while todo:
            for other, port in consumers.get(todo.pop(), ()):
                if other is inst:
                    n = numbers.get(port)
                    nxt = [(inst.id, o) for o, ns in routed.items() if o != out.id and (every_route or n in ns)]
                else:
                    nxt = [(other.id, q.id) for q in other.manifest.outputs]
                for at in nxt:
                    if at not in seen:
                        seen.add(at)
                        todo.append(at)
        loops = sorted(p.number for p in inst.manifest.inputs
                       if p.id in inst.wires and tuple(inst.wires[p.id]) in seen)
        if loops:
            found[out.id] = loops
    return found


def needs_confirming(inst, instances, port, n, pending=None, held=None):
    """Whether routing input number n into a Matrix's output `port` is a Feedback crosspoint."""
    return bool(n) and int(round(n)) in feedback(inst, instances, pending, held).get(port, ())
