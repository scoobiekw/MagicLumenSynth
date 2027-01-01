"""What runs (#69): only what is on air or watched does GPU work.

An instance is on air, and runs every frame, only if its picture reaches
  an Output (Video Out: an instance with a send) that isn't switched off (a Full Screen's On), or
  a watched instance (a Tracker: its service says, Service.watched), which measures every frame,
following wires upstream, feedback wires included (a loop's memory is part of the picture). A
Router passes on only its selected inputs, so the chains on its other inputs stay idle even
when the Router itself runs; a Matrix router, too, passes on only the input each output shows,
and only for its outputs that lead somewhere on air (an output on a Viewer alone keeps nothing
running: upstream follows the port each wire leaves from); a
bypassed instance or an Effect at rest (Mix 0) passes on only its main input, and a module reads only the inputs its
parameters leave in the picture (manifest "unread": a Mixer fully on A doesn't read B).

An instance that isn't on air is previewed, and runs every Graph.preview_every-th frame (the
Quality setting's: a preview is a cheaper version of the picture), if its picture reaches
  an instance the window shows (Host.watch: an Output in a full preview, and the Viewers that are
  shown, which read what they show: their wire, or the last Preview, a clicked idle instance
  included), or
  a Bus router's selected Preview input (routers.kept_previewed), while its keep_preview is on:
  what is lined up next is kept warm, so a Take cuts to a picture that is already moving. With it
  off, the Preview bus only selects: what it selects runs only while something shows it (a Viewer
  following Selected), and from the Take on, when it is on air.

The same walk says which outputs are read (live_outputs, previewed_outputs, upstream_outputs): a
Matrix's own pass draws only those of its outputs, and a feedback wire is copied only where what
it comes into reads it at one (graph.py; scoobiekw/MagicLumenSynth#886).

Everything else is idle, a Bus router's Program input too where the Bus router reaches no
Output: its pass doesn't run, its outputs keep the last frame it ran, and a feedback loop's
memory freezes. Host-side time doesn't stop: Graph.advance moves every instance's glides, rate
parameters and modulators on, idle or not, so a chain that comes back on air is where it would
have been had it kept running.
"""
from . import bus_router
from . import matrix
from . import routers
from . import viewers


def reads(graph, inst):
    """The ids of the instances inst reads this frame, at every output (_reads)."""
    return {src for src, _ in _held(graph, inst, None)}


def wires_read(graph, inst):
    """The wires {(instance id, output port)} inst reads this frame, at every output (_reads)."""
    return _held(graph, inst, None)


def _held(graph, inst, port):
    """_reads, worked out once per instance and output port while the graph holds its values
    (Graph.values_held: a frame, the thumbnails' round), where nothing it depends on changes."""
    held = graph.frame_reads
    if held is None:
        return _reads(graph, inst, port)
    key = (inst.id, port)
    if key not in held:
        held[key] = _reads(graph, inst, port)
    return held[key]


def _reads(graph, inst, port=None):
    """_read_wires, with what a Bus router whose Preview bus only selects shows on an output read
    (routers.behind), through any such Bus routers in a row: {(instance id, output port)}. With an
    output `port`, a Matrix reads only the input that output shows (None: every output's)."""
    found = set()
    for wire in _read_wires(graph, inst, port):
        seen = set()
        while wire is not None and wire not in seen:
            seen.add(wire)
            found.add(wire)
            fed = graph.instances.get(wire[0])
            wire = (routers.behind(fed, wire[1], graph.values(fed))
                    if wire[1] in bus_router.KEPT_PREVIEWED and fed is not None and routers.of(fed) is bus_router
                    else None)
    return found


def _read_wires(graph, inst, port=None):
    """The (instance id, output port) wires inst reads this frame: every wire in, except a Router's unselected inputs
    (a Matrix read at one output `port`: all but the input it shows) and
    the inputs its parameters leave out of the picture (manifest "unread": a Mixer's other side);
    a Viewer reads what it shows (viewers.py: its wire, the last Preview or what feeds an Output), and a bypassed
    instance or an Effect at rest (Graph.passes_through) only the wire into its main input, which it passes on."""
    if viewers.is_viewer(inst):
        shown = viewers.shows(inst, graph.chosen, graph.instances)
        return [tuple(shown)] if shown else []
    if graph.passes_through(inst):
        main = inst.manifest.main_input
        return [tuple(inst.wires[main])] if main in inst.wires else []
    if routers.of(inst) is not None:
        if port is None or not matrix.is_matrix(inst):
            return routers.read_wires(inst, graph.values(inst))
        shown, inputs = graph.selected(inst).get(port), inst.manifest.input_ids
        return [tuple(w) for p, w in inst.wires.items() if p == shown or p not in inputs]
    unread = inst.manifest.unread
    if unread:
        values = graph.values(inst)
        out = {port for port, pid, low, high in unread if low <= values[pid] <= high}
        return [tuple(w) for port, w in inst.wires.items() if port not in out]
    return [tuple(w) for w in inst.wires.values()]


def reach(starts, sources):
    """`starts` and everything upstream of them: sources(id) gives the ids an id reads from (an
    id it gives that is already found isn't walked again)."""
    found, todo = set(), list(starts)
    while todo:
        iid = todo.pop()
        if iid in found:
            continue
        found.add(iid)
        todo += [src for src in sources(iid) if src not in found]
    return found


def upstream(graph, ids):
    """`ids` and every instance whose picture reaches them this frame, following the output port
    each wire leaves from: a Matrix output whose picture reaches none of them keeps nothing
    upstream of it running."""
    return {iid for iid, _ in upstream_outputs(graph, ids)}


def upstream_outputs(graph, ids):
    """upstream, by output: {(instance id, output port)} of every output whose picture reaches
    `ids` this frame. Only a Matrix's outputs are told apart; for any other instance, and for one
    of `ids`, the port is None: every output of it."""
    return _upstream(graph, [(i, None) for i in ids])


def _key(graph, wire):
    """A wire (instance id, output port) as upstream walks it: only a Matrix's output port matters."""
    src, port = wire
    inst = graph.instances.get(src)
    return (src, port if inst is not None and matrix.is_matrix(inst) else None)


def _upstream(graph, keys):
    """The outputs `keys` ((instance id, output port or None: every output)) name, and every
    output whose picture reaches them this frame, as such keys."""
    def sources(key):
        inst = graph.instances.get(key[0])
        return () if inst is None else [_key(graph, w) for w in _held(graph, inst, key[1])]

    return reach([k for k in keys if k[0] in graph.instances], sources)


def _outputs(graph):
    """The ids of the Outputs that send: every one but a Full Screen switched off."""
    return [inst.id for inst in graph.instances.values() if inst.send is not None and inst.send.sends(graph.values(inst))]


def live(graph):
    """The ids of the instances on air: they run every frame (see the module docstring)."""
    return {iid for iid, _ in live_outputs(graph)}


def live_outputs(graph):
    """live, by output (as upstream_outputs): a Matrix's outputs that lead nowhere on air aren't
    among them, though the Matrix is on air for its others."""
    return upstream_outputs(graph, _outputs(graph) + [inst.id for inst in graph.instances.values()
                                                      if any(s.watched for s in inst.services)])


def seen(graph):
    """The ids of the instances whose picture an Output sends: what the page marks on air (#396).
    Like live(), but following every Router's output ports, not only a Matrix's, so a Bus router
    passes on only the input its wired output shows: its Preview input, previewed to be ready for a
    Take (or when a Viewer shows it), isn't seen until the Take. Watched instances (a Tracker) aren't seen."""
    return {iid for iid, _ in sent(graph)}


def sent(graph, without=()):
    """seen, with the way there: {(instance id, output port; None for an Output's own): {input port:
    the (instance id, output port) wire it takes its picture from this frame}} of everything an
    Output sends (now_playing.py walks it for where a Media shows). The Routers `without` (ids) are
    taken to show nothing: what is missing then is on air only through them (Graph.retaken)."""
    found = {}
    todo = [(iid, None) for iid in _outputs(graph)]
    while todo:
        key = todo.pop()
        if key in found or key[0] not in graph.instances:
            continue
        found[key] = feeds = _feeds(graph, graph.instances[key[0]], key[1], without)
        todo += [w for w in feeds.values() if w not in found]
    return found


def _feeds(graph, inst, port, without=()):
    """{input port: the (instance id, output port) wire} inst's output `port` (None: every output)
    takes its picture from this frame: _reads, by port. None for a Router of `without`, but for a
    bypassed one: that shows its main input whatever it selects."""
    if viewers.is_viewer(inst):
        return {}
    if graph.passes_through(inst):
        main = inst.manifest.main_input
        return {main: tuple(inst.wires[main])} if main in inst.wires else {}
    if routers.of(inst) is not None:
        if inst.id in without:
            return {}
        chosen = graph.selected(inst)
        shown = set(chosen.values()) if port is None else {chosen.get(port)}
        inputs = inst.manifest.input_ids
        return {p: tuple(w) for p, w in inst.wires.items() if p in shown or p not in inputs}
    unread = inst.manifest.unread
    out = set()
    if unread:
        values = graph.values(inst)
        out = {p for p, pid, low, high in unread if low <= values[pid] <= high}
    return {p: tuple(w) for p, w in inst.wires.items() if p not in out}


def previewed(graph, watching=()):
    """The ids of the instances the window shows or a Bus router keeps lined up (keep_preview on),
    with what feeds them: those of them that aren't on air run as previews."""
    return {iid for iid, _ in previewed_outputs(graph, watching)}


def previewed_outputs(graph, watching=()):
    """previewed, by output (as upstream_outputs)."""
    roots = {(i, None) for i in watching}
    for inst in graph.instances.values():
        if routers.of(inst) is not None:
            roots |= {_key(graph, w) for w in routers.kept_previewed_wires(inst, graph.values(inst))}
    return _upstream(graph, roots)


def running(graph, watching=()):
    """The ids of the instances that aren't idle: on air or previewed."""
    return live(graph) | previewed(graph, watching)
