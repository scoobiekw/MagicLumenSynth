"""One Undo for everything done in the Outputs window (#977).

Its steps stay where they are kept: each Viewport Out's own history (mapping.History) has the changes
of its surfaces, viewports, masks and locks, and the node graph's (graph_history.History) has adding
and removing an output, its picture and its color (and a lock, which both keep). What is kept here is their order. Every step is
stamped with the batch of edits that made it, undid it or did it again, so Undo takes the newest,
wherever it is kept, and all of a batch that changed several outputs (the blend helper's).

{"op": UNDO} and {"op": REDO}, a batch of their own, stand for the edits plan() names. A step made
elsewhere in the node graph isn't stamped: it isn't undone from here. One made here that such a step
has since covered can't be taken back before it (the node graph's history swaps whole graphs), so Undo
passes over it, says so, and goes on with the placing and fitting before it. A step made here ends what
Redo can bring back, on every output; one made elsewhere doesn't."""
from typing import NamedTuple

from .graph_history import REDO as GRAPH_REDO
from .graph_history import UNDO as GRAPH_UNDO
from .manifest import ManifestError
from .mapping import MAP_REDO
from .mapping import MAP_UNDO

UNDO, REDO = "outputs_undo", "outputs_redo"


class Order:
    """The stamps: `now`, the batch under way, and `made`, the last one that made a step here."""

    def __init__(self):
        self.now = self.made = 0

    def batch(self):
        """A batch of edits begins."""
        self.now += 1

    def make(self):
        """The batch under way makes a step: its stamp."""
        self.made = self.now
        return self.now


def op_of(edits):
    """True for a batch that is the window's Undo, False for its Redo, None for any other. Raises
    ManifestError for one among other edits."""
    if not isinstance(edits, (list, tuple)):
        return None
    ops = [e.get("op") if isinstance(e, dict) else None for e in edits]
    found = [op for op in ops if op in (UNDO, REDO)]
    if not found:
        return None
    if len(ops) != 1:
        raise ManifestError(f"{found[0]} is a batch of its own")
    return found[0] == UNDO


class Plan(NamedTuple):
    """What the window's Undo or Redo does: the `edits` it stands for, the `ids` of the Viewport Outs
    whose own step it takes, `what` the node graph calls its step, or None, and the label of a step
    `passed` over, or None. `twin`: the stamp of a lock the node graph's step (above others since) has
    too, which the edits take back on the output alone; or None."""
    edits: list
    ids: list
    what: str | None = None
    passed: str | None = None
    twin: int | None = None


def plan(order, histories, graph, back):
    """The Plan of the window's Undo (back) or Redo. `histories`: {id: mapping.History} of the patch's
    Viewport Outs; `graph`: the node graph's. Raises ManifestError when there is nothing to undo or redo."""
    def offered(at):                        # Redo: only what was undone since the last step made
        return at is not None and (back or at > order.made)
    tops = {iid: step for iid, h in histories.items() if (step := h.top(back)) and offered(step.at)}
    newest = max((step.at for step in tops.values()), default=None)
    ids = [iid for iid, step in tops.items() if step.at == newest]
    found, passed, twin = graph.stamped(back), None, None       # (its stamp, its label, whether it is the one next)
    if found is not None and offered(found[0]):
        at, label, following = found
        edits = [{"op": GRAPH_UNDO if back else GRAPH_REDO}]
        if following and at == newest and all(tops[iid].lock for iid in ids):
            return Plan(edits, ids)         # a lock, which both keep: the node graph's turns it, and the output's goes along
        if at == newest:
            twin = at
        elif newest is None or at > newest:
            if following:
                return Plan(edits, [], label)
            passed = label
    if newest is None:
        word = "undo" if back else "redo"
        raise ManifestError(f"{passed}: the node graph has changed since, so {word} it there (Edit > {word.capitalize()})"
                            if passed else f"Nothing to {word} in the Outputs window")
    return Plan([{"op": MAP_UNDO if back else MAP_REDO, "id": iid} for iid in ids], ids, None, passed, twin)
