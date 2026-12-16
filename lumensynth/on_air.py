"""What runs (#69): only what is on air or watched does GPU work.

An instance is on air, and runs every frame, only if its picture reaches
  an Output (Video Out: an instance with a send), or
  a watched instance (a Tracker: its service says, Service.watched), which measures every frame,
following wires upstream, feedback wires included (a loop's memory is part of the picture). A
Router passes on only its selected inputs, so the chains on its other inputs stay idle even
when the Router itself runs; a Matrix router, too, reads only the inputs its outputs show; a
bypassed instance or an Effect at rest (Mix 0) passes on only its main input, and a module reads only the inputs its
parameters leave in the picture (manifest "unread": a Mixer fully on A doesn't read B).

An instance that isn't on air is previewed, and runs every Graph.preview_every-th frame (the
Quality setting's: a preview is a cheaper version of the picture), if its picture reaches
  an instance the window shows (Host.watch: an Output in a full preview, and the Viewers that are
  shown, which read what they show: their wire, or the last Preview, a clicked idle instance
  included), or
  a Bus router's selected Preview input (routers.kept_previewed): what is lined up next is kept
  warm, so a Take cuts to a picture that is already moving.

Everything else is idle, a Bus router's Program input too where the Bus router reaches no
Output: its pass doesn't run, its outputs keep the last frame it ran, and a feedback loop's
memory freezes. Host-side time doesn't stop: Graph.advance moves every instance's glides, rate
parameters and modulators on, idle or not, so a chain that comes back on air is where it would
have been had it kept running.
"""
from . import routers
from . import viewers


def reads(graph, inst):
    """_reads, worked out once per instance while the graph holds its values (Graph.values_held:
    a frame, the thumbnails' round), where nothing it depends on changes."""
    held = graph.frame_reads
    if held is None:
        return _reads(graph, inst)
    if inst.id not in held:
        held[inst.id] = _reads(graph, inst)
    return held[inst.id]


def _reads(graph, inst):
    """The instance ids inst reads this frame: every wire in, except a Router's unselected inputs and
    the inputs its parameters leave out of the picture (manifest "unread": a Mixer's other side);
    a Viewer reads what it shows (viewers.py: its wire, the last Preview or what feeds an Output), and a bypassed
    instance or an Effect at rest (Graph.passes_through) only the wire into its main input, which it passes on."""
    if viewers.is_viewer(inst):
        shown = viewers.shows(inst, graph.chosen, graph.instances)
        return {shown[0]} if shown else set()
    if graph.passes_through(inst):
        main = inst.manifest.inputs[0].id if inst.manifest.inputs else None
        return {inst.wires[main][0]} if main in inst.wires else set()
    if routers.of(inst) is not None:
        return routers.reads(inst, graph.values(inst))
    unread = inst.manifest.unread
    if unread:
        values = graph.values(inst)
        out = {port for port, pid, n in unread if values[pid] == n}
        return {src for port, (src, _) in inst.wires.items() if port not in out}
    return {src for src, _ in inst.wires.values()}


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
    """`ids` and every instance whose picture reaches them this frame."""
    return reach([i for i in ids if i in graph.instances], lambda iid: reads(graph, graph.instances[iid]))


def live(graph):
    """The ids of the instances on air: they run every frame (see the module docstring)."""
    return upstream(graph, [inst.id for inst in graph.instances.values()
                            if inst.send is not None or any(s.watched for s in inst.services)])


def seen(graph):
    """The ids of the instances whose picture an Output sends: what the page marks on air (#396).
    Like live(), but following the port each wire leaves from, so a Router passes on only the
    input its wired output shows: a Bus router's Preview input runs every frame (live, to be ready
    for a Take) but isn't seen until the Take. Watched instances (a Tracker) aren't seen."""
    found, done = set(), set()
    todo = [(inst.id, None) for inst in graph.instances.values() if inst.send is not None]
    while todo:
        key = todo.pop()
        if key in done or key[0] not in graph.instances:
            continue
        done.add(key)
        found.add(key[0])
        todo += [w for w in _feeds(graph, graph.instances[key[0]], key[1]) if w not in done]
    return found


def _feeds(graph, inst, port):
    """The (instance id, output port) wires inst's output `port` (None: every output) takes its
    picture from this frame: _reads, by port."""
    if viewers.is_viewer(inst):
        return []
    if graph.passes_through(inst):
        main = inst.manifest.inputs[0].id if inst.manifest.inputs else None
        return [tuple(inst.wires[main])] if main in inst.wires else []
    if routers.of(inst) is not None:
        chosen = routers.selected(inst, graph.values(inst))
        shown = set(chosen.values()) if port is None else {chosen.get(port)}
        inputs = {p.id for p in inst.manifest.inputs}
        return [tuple(w) for p, w in inst.wires.items() if p in shown or p not in inputs]
    unread = inst.manifest.unread
    out = set()
    if unread:
        values = graph.values(inst)
        out = {p for p, pid, n in unread if values[pid] == n}
    return [tuple(w) for p, w in inst.wires.items() if p not in out]


def previewed(graph, watching=()):
    """The ids of the instances the window shows or a Bus router keeps lined up, with what feeds
    them: those of them that aren't on air run as previews."""
    roots = set(watching)
    for inst in graph.instances.values():
        if routers.of(inst) is not None:
            roots |= routers.kept_previewed(inst, graph.values(inst))
    return upstream(graph, roots)


def running(graph, watching=()):
    """The ids of the instances that aren't idle: on air or previewed."""
    return live(graph) | previewed(graph, watching)
