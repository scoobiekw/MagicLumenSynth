"""Viewers (#75): what a Viewer instance shows.

A Viewer (lumensynth/modules/viewer) has one picture input and no outputs: it shows a picture
in a pane on screen and sends it nowhere. Its `follows` parameter picks what it shows:
  its_wire       what is wired to its input (nothing when unwired)
  last_preview   the last Preview chosen: the Preview bus of the Bus router whose Preview changed
                 last (a preview message, a Take, a MIDI button...), or the instance clicked in
                 the page last (Host.choose_preview), whichever came later. Until either
                 happens, the first Bus router's Preview bus.
Its `refresh_cap` (fps, at most the Output rate) caps how often its pane is sent a frame
(viewer_feed.py).

A shown Viewer is a reader for what runs (on_air.py): the window puts the Viewers it shows in
Host.watch, and what each shows runs, with what feeds it, a clicked idle instance included. An
unshown Viewer keeps nothing running.
"""
from . import bus_router
from . import routers

VIEWER = "viewer"           # the Viewer module's id (and its host service's name)
INPUT = "picture"           # its input
FOLLOWS = ("its_wire", "last_preview")
FOLLOWS_LABELS = {"its_wire": "its wire", "last_preview": "last preview"}


def is_viewer(inst):
    return VIEWER in inst.manifest.services


def shows(inst, chosen):
    """(instance id, output port) a Viewer instance (graph.Instance) shows, or None:
    `chosen` is the last Preview (LastPreview.source)."""
    if inst.values.targets.get("follows") == "last_preview":
        return chosen
    return inst.wires.get(INPUT)


class LastPreview:
    """The last Preview chosen, for Viewers following it. Lives on the Host, so it outlasts
    the graphs live edits replace."""

    def __init__(self):
        self.chosen = None          # ("router", id) or ("instance", id)
        self._previews = {}         # router id -> its preview input as last seen

    def choose(self, instance_id):
        """An instance clicked in the page becomes the last Preview."""
        self.chosen = ("instance", instance_id)

    def step(self, graph):
        """Notice Bus router Preview changes since the last frame (before a frame runs)."""
        seen = {}
        for inst in graph.instances.values():
            if bus_router.is_bus_router(inst):
                seen[inst.id] = inst.values.targets["preview"]
                if inst.id in self._previews and self._previews[inst.id] != seen[inst.id]:
                    self.chosen = ("router", inst.id)
        self._previews = seen

    def source(self, graph):
        """(instance id, output port) the last Preview is, in `graph`, or None."""
        if graph is None:
            return None
        what, iid = self.chosen or (None, None)
        inst = graph.instances.get(iid)
        if inst is not None and what == "instance":
            return (iid, inst.manifest.outputs[0].id) if inst.manifest.outputs else None
        if inst is None or what != "router":
            inst = next((i for i in graph.instances.values() if bus_router.is_bus_router(i)), None)
        if inst is None:
            return None
        port = routers.selected(inst)["preview"]
        return inst.wires.get(port) if port else None
