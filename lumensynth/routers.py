"""The Router family (#73): what a Router instance passes on, for both its kinds.

A Router sends pictures from its inputs to its outputs. Its inputs are a growing row, input1,
input2, ... (manifest "grows"), and each of its outputs has a whole-number parameter of the same
name holding the number of the input it shows (0, or one past the last: nothing). Two kinds share
that rule, each a module here that says what is its own:
  bus_router.py  the Bus router: two outputs, its buses `program` and `preview`; its Preview
                 input keeps running as a preview even when nothing watches the Bus router,
                 unless its keep_preview is off
  matrix.py      the Matrix router: a growing row of outputs, and its grid's Visible points

A Router's input has a label (#551, input_label): the name of what is wired into it (source_name),
or its number when nothing is; the page's Router rows and Matrix grid and the TouchOSC export's
buttons show it.

Everything here works on plain graph.Instances, without GL; the host services (services.py) bind
the wires this selects.
"""
from . import bus_router
from . import matrix
from . import short_labels

INPUT = "input"         # a Router's growing input row: ports input1, input2, ...
KINDS = {kind.SERVICE: kind for kind in (bus_router, matrix)}


_KIND_OF = {}           # a manifest's services (a tuple) -> its Router kind or None: of() is asked hundreds of times a frame


def of(inst):
    """The Router kind (bus_router or matrix) of an instance (graph.Instance), or None if it
    isn't a Router."""
    services = inst.manifest.services
    try:
        return _KIND_OF[services]
    except KeyError:
        kind = _KIND_OF[services] = next((KINDS[s] for s in services if s in KINDS), None)
        return kind


_INPUT_PORTS = [f"{INPUT}{n}" for n in range(64)]


def input_port(n):
    """The id of a Router's input n (counting from 1)."""
    return _INPUT_PORTS[n] if 0 <= n < 64 else f"{INPUT}{n}"


def source_name(src, port, instances, groups=(), into=None):
    """The name an output shows as where it is wired (#551): a Matrix output's label
    (matrix.output_label), with the Matrix's name before an unnamed one's ("Matrix 1 · Output 2",
    so two Matrices' outputs read apart); else, for an instance in a Group that the instance `into` (its id)
    isn't in, the Group's name; else the instance's display name. `src`: the instance's id;
    `instances`: the patch's, {id: graph.Instance}; `groups`: the patch's Groups (groups.of)."""
    inst = instances.get(src)
    if inst is None:
        return str(src)
    if matrix.is_matrix(inst) and matrix.is_output(port):
        text = matrix.output_label(inst, port)
        return text if port in matrix.labels(inst) else f"{inst.name} · {text}"
    for g in groups:
        members = g.get("members", []) if isinstance(g, dict) else []
        if src in members and into not in members:
            return str(g.get("name") or g.get("id"))
    return inst.name


def input_label(inst, port, instances, groups=()):
    """A Router instance's input `port` label (#551): the source_name of what is wired into it,
    else its number ("4" for input4). The TouchOSC export's buttons show it."""
    src = inst.wires.get(port)
    if src is None:
        return port[len(INPUT):] if port.startswith(INPUT) else port
    return source_name(src[0], src[1], instances, groups, into=inst.id)


def input_labels(inst, instances, groups=()):
    """A Router instance's inputs' labels, in order (input_label)."""
    return [input_label(inst, p.id, instances, groups) for p in inst.manifest.inputs if p.row == INPUT]


def shown_input_label(inst, port, instances, groups=(), patch_name=None):
    """A Router instance's input `port` label as a controller shows it (#526): input_label, with
    the short label (short_labels.py, #581) of the Group or instance in place of its name ("Side A
    source 1 colour" fed into a Router in Side A: "S1 colour"). Feedback sends these
    (Host.controls, /lumensynth/<router>/inputs/labels) and the TouchOSC export draws them, so they
    agree. `patch_name`: the patch's, which a short label drops in front."""
    text = input_label(inst, port, instances, groups)
    src = inst.wires.get(port)
    fed = instances.get(src[0]) if src is not None else None
    if fed is None or (matrix.is_matrix(fed) and matrix.is_output(src[1])):    # a number, a Matrix output's label
        return text
    group = next((g for g in groups if isinstance(g, dict) and src[0] in g.get("members", [])
                  and inst.id not in g.get("members", [])), None)
    if group is not None:
        return short_labels.label(group["id"], {}, [group], patch_name)
    return short_labels.label(src[0], short_labels.of_instances(instances), groups, patch_name)


def shown_input_labels(inst, instances, groups=(), patch_name=None):
    """A Router instance's inputs' labels as a controller shows them, in order (shown_input_label)."""
    return [shown_input_label(inst, p.id, instances, groups, patch_name) for p in inst.manifest.inputs if p.row == INPUT]


def inputs_in_use(inst):
    """How many inputs a Router instance offers to choose from: up to its highest wired one (an
    unwired input below it is a choice too), not counting the spare; 0 when none is wired.
    Feedback sends it (Host.controls, /lumensynth/<router>/inputs), so a controller's row of
    inputs can grow and shrink with it."""
    return max((p.number for p in inst.manifest.inputs if p.row == INPUT and p.id in inst.wires), default=0)


def selected(inst, values=None):
    """{output port id: the input port id it shows, or None} for a Router instance
    (graph.Instance). `values`: its parameter values now (else its targets)."""
    values = inst.values.targets if values is None else values
    inputs = inst.manifest.input_ids
    filtered = matrix.is_matrix(inst) and bool(inst.extra.get(matrix.FILTER))
    out = {}
    for port in inst.manifest.outputs:
        n = int(round(values.get(port.id, 0)))
        if filtered:                                # a modulator over an input it doesn't offer
            n = int(round(matrix.served(inst, port.id, n)))
        name = input_port(n) if n >= 1 else None
        out[port.id] = name if name in inputs else None
    return out


def read_wires(inst, values):
    """The (instance id, output port) wires a Router instance reads this frame: those into its
    selected inputs, and any into something other than an input (a field-driven parameter). A Bus
    router with keep_preview off doesn't read its Preview input for itself: what reads its Preview
    bus does (behind)."""
    chosen = selected(inst, values)
    shown = {port for out, port in chosen.items() if out not in _selects_only(inst, values)}
    inputs = inst.manifest.input_ids
    return [tuple(w) for port, w in inst.wires.items() if port in shown or port not in inputs]


def reads(inst, values):
    """The ids of the instances a Router instance reads this frame (read_wires)."""
    return {src for src, _ in read_wires(inst, values)}


def _selects_only(inst, values):
    """The outputs of a Router instance that only select (bus_router.KEEP off: its Preview bus):
    their inputs run for what reads that output, not for the Router."""
    if not values.get(bus_router.KEEP, True):
        return of(inst).KEPT_PREVIEWED
    return ()


def behind(inst, port, values):
    """The (instance id, output port) wired to the input that a Router instance's output `port`
    shows, where that output only selects (_selects_only), else None: what reads that output reads
    it too, so it runs only while something reads that output (on_air.py)."""
    if port not in _selects_only(inst, values):
        return None
    wired = inst.wires.get(selected(inst, values).get(port))
    return tuple(wired) if wired else None


def kept_previewed(inst, values):
    """The ids of the instances wired to the inputs a Router instance keeps running as previews
    (on_air.py) whether or not anything shows it: a Bus router's Preview input while its
    keep_preview is on (bus_router.py), nothing for a Matrix."""
    return {src for src, _ in kept_previewed_wires(inst, values)}


def kept_previewed_wires(inst, values):
    """kept_previewed's wires, {(instance id, output port)}: the port each leaves from."""
    if not values.get(bus_router.KEEP, True):
        return set()
    shown = selected(inst, values)
    kept = {shown.get(bus) for bus in of(inst).KEPT_PREVIEWED} - {None}
    return {tuple(w) for port, w in inst.wires.items() if port in kept}
