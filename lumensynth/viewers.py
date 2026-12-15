"""Viewers (#75): what a Viewer instance shows.

A Viewer (lumensynth/modules/viewer) has one picture input and no outputs: it shows a picture
in a pane on screen and sends it nowhere. Its `follows` parameter picks what it shows:
  its_wire       what is wired to its input (nothing when unwired)
  selected       Selected (MagicLumenSynth#405; "last_preview" before, which still loads: the
                 manifest's renamed_choices): the instance clicked in the page last
                 (Host.choose_preview), or the Preview bus of the Bus router whose Preview
                 changed last (a preview message, a Take, a MIDI button...), whichever came
                 later. Until either happens, the first Bus router's Preview bus. Inside the
                 host it is still the "last Preview" (LastPreview, /api/last_preview).
  output         what is wired into the Output (Video Out, NDI Out, a Full Screen, any Output with
                 a projector window: an instance with a send) its `output` parameter names by
                 instance id (#401), so it shows what leaves that Output when an effect is put before
                 it. When that Output is gone (removed, or `output` names none or no Output), it
                 shows its wire, and lost() names the instance it can't follow. An Output's id
                 change carries its followers with it (follow_rename).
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
OUTPUT = "output"           # the parameter naming the Output a Viewer following one follows
NONE = "none"               # its default: no Output
SELECTED = "selected"       # the choice that follows the last Preview (what the performer calls Selected)
FOLLOWS = ("its_wire", SELECTED, "output")
FOLLOWS_LABELS = {"its_wire": "its wire", SELECTED: "Selected"}    # (an Output's: its name)


def is_viewer(inst):
    return VIEWER in inst.manifest.services


def is_output(inst):
    return inst.send is not None


def followed(inst, instances):
    """The Output instance a Viewer following one follows, in `instances` ({id: graph.Instance}),
    or None: it follows its wire, or the Output it names is gone."""
    if inst.values.targets.get("follows") != "output":
        return None
    out = instances.get(inst.values.targets.get(OUTPUT))
    return out if out is not None and is_output(out) else None


def lost(inst, instances):
    """The id a Viewer following an Output names but can't follow (no Output by that id: removed,
    or another kind of instance),
    or None (it follows one, names none, or doesn't follow an Output)."""
    if inst.values.targets.get("follows") != "output" or followed(inst, instances) is not None:
        return None
    name = inst.values.targets.get(OUTPUT)
    return None if name == NONE else name


def shows(inst, chosen, instances):
    """(instance id, output port) a Viewer instance (graph.Instance) shows, or None:
    `chosen` is the last Preview (LastPreview.source); `instances` the graph's, for an Output it
    follows (what is wired into the Output's main input, its first)."""
    follows = inst.values.targets.get("follows")
    if follows == SELECTED:
        return chosen
    out = followed(inst, instances)
    if out is not None:
        main = out.manifest.inputs[0].id if out.manifest.inputs else None
        return out.wires.get(main)
    return inst.wires.get(INPUT)


def follow_rename(instances, old, new):
    """Viewers naming Output `old` follow it under its new id `new` (another instance's id
    change leaves them alone)."""
    if old not in instances or not is_output(instances[old]):
        return
    for inst in instances.values():
        if is_viewer(inst) and inst.values.targets.get(OUTPUT) == old:
            inst.values.set(OUTPUT, [new])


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
