"""What runs (#69): only what is on air or watched does GPU work.

An instance runs on a frame only if its picture reaches
  an Output (Video Out: an instance with a send),
  an instance the window shows (Host.watch: an Output in a full preview, and the Viewers that are shown, which
  read what they show: their wire, or the last Preview, a clicked idle instance included), or
  a Router's selected Program or Preview input (router.selected),
following wires upstream, feedback wires included (a loop's memory is part of the picture). A
Router passes on only its selected inputs, so the chains on its other inputs stay idle even
when the Router itself runs. A Matrix router (matrix.py) reads only the inputs its outputs show.

Everything else is idle: its pass doesn't run, its outputs keep the last frame it ran, and a
feedback loop's memory freezes. Host-side time doesn't stop: Graph.advance moves every
instance's glides, rate parameters and modulators on, idle or not, so a chain that comes back
on air is where it would have been had it kept running.
"""
from . import matrix, router, viewers


def _reads(graph, inst):
    """The instance ids inst reads this frame: every wire in, except a Router's unselected inputs;
    a Viewer reads what it shows (viewers.py: its wire or the last Preview)."""
    if viewers.is_viewer(inst):
        shown = viewers.shows(inst, graph.chosen)
        return {shown[0]} if shown else set()
    if matrix.is_matrix(inst):
        shown = set(matrix.selected(inst, graph.values(inst)).values())
        inputs = {p.id for p in inst.manifest.inputs}
        return {src for port, (src, _) in inst.wires.items() if port in shown or port not in inputs}
    if not router.is_router(inst):
        return {src for src, _ in inst.wires.values()}
    selected = set(router.selected(inst, graph.values(inst)).values())
    inputs = {p.id for p in inst.manifest.inputs}
    return {src for port, (src, _) in inst.wires.items() if port in selected or port not in inputs}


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
    return reach([i for i in ids if i in graph.instances], lambda iid: _reads(graph, graph.instances[iid]))


def running(graph, watching=()):
    """The ids of the instances that run this frame (see the module docstring)."""
    roots = set(watching)
    for inst in graph.instances.values():
        if inst.send is not None:
            roots.add(inst.id)
        if router.is_router(inst):
            selected = {p for p in router.selected(inst, graph.values(inst)).values() if p}
            roots |= {src for port, (src, _) in inst.wires.items() if port in selected}
    return upstream(graph, roots)
