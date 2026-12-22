"""The on_controller flag (scoobiekw/MagicLumenSynth#688): which of an instance's parameters the
controller layout shows. All of them, until the instance says otherwise per parameter in its
"on_controller" field:
    "on_controller": {"zoom": false, "rotate": false}
Only false says anything, so a patch saved without it is as it was. A flagged parameter is left
off the layout the generator makes (touchosc_export.py: its pages, the strip and a Nest page's
marks) and out of what a Layout document's builder adds with its module whole
(docs/controller-layout-document.md); it is still a parameter everywhere else, and still answers
over OSC and MIDI. A flag for a parameter the module no longer has is kept, unused, as the
patch's other fields for one are.

A Group's Control carries the same flag on itself ("on_controller": false on the Control,
groups.on_controller), since a Control is shown or not apart from the parameter under it. Not a
Performance mark (performance_marks.py): that picks the few an instance offers to play live under
a Matrix output; this takes a parameter off the controller altogether.
"""
FIELD = "on_controller"             # an instance's field: {parameter id: false}; a Control's own flag


def off(manifest, raw):
    """The ids of the parameters instance `raw` (its patch entry, or its fields beside the
    Host's own: graph.Instance.extra) keeps off the controller layout, matched as
    Manifest.parameter matches one (ignoring case, a renamed parameter by its old id)."""
    found = raw.get(FIELD) if isinstance(raw, dict) else None
    if not isinstance(found, dict):
        return frozenset()
    flagged = (manifest.parameter(pid) for pid, v in found.items() if v is False)
    return frozenset(p.id for p in flagged if p is not None)


def shown(manifest, raw, pid):
    """Whether the instance's parameter `pid` (its module's id for it) is on the controller layout."""
    return pid not in off(manifest, raw)
