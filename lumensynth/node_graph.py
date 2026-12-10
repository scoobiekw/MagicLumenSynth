"""The node graph (#77): what the page's graph pane shows of the running patch.

Instances are boxes, wires join their ports. describe(host) gives the pane everything it draws:
    {"instances": [{"id", "name", "module", "version", "group", "position": [x, y] or None,
                    "inputs": [{"id", "kind", "name"}],     a Router's as it has them now
                    "outputs": [{"id", "kind", "name"}],    the first is the main output
                    "fields": [{"id", "name"}]}],           field-driven parameters: each has
                                                            its own small input port
     "wires": [{"from", "to", "kind", "feedback"}],         kind: the output's it comes from;
                                                            feedback: it closes a loop (dashed)
     "modules": [{"id", "name", "version", "main_input", "main_output", "group"}],   for a new box:
                                                            the canvas's right-click menu, by group
     "kinds": manifest.KINDS,
     "groups": GROUP_COLOURS}                               {group: colour}
The page draws each kind in its own colour, on ports and wires alike, and outlines each box in its
module's group's colour (GROUP_COLOURS); selection, the last Preview and an error draw over it.

Every change the pane makes is a live edit (edits.py, through Host.apply_edits and POST
/api/edit), so editing while the show runs never glitches: add_instance for a module dropped
clear of the wires (it starts unwired), insert_instance for one dropped on a wire (main input to
main output), add_wire and remove_wire, remove_instance, and place for a moved box (its
"position" in the patch, which compiles nothing). A box without a position is placed by the
page. Clicking a box makes its instance the last Preview (Host.choose_preview).
"""
from .manifest import KINDS

GROUPS = ("Sources", "Process", "Mix and route", "Outputs")     # the add menu's, in its order
GROUP_COLOURS = {"Sources": "#3aa99f", "Process": "#c4863f",    # a box's outline: clear of the page's
                 "Mix and route": "#8c7ae6", "Outputs": "#8fa83a"}   # accent, text and error colours
SERVICE_GROUPS = {"light": "Sources",                            # Interference, Polarizer: they make their light
                  "router": "Mix and route", "matrix": "Mix and route",
                  "video": "Outputs", "fullscreen": "Outputs", "viewer": "Outputs"}


def group(m):
    """Which of GROUPS a module (manifest.Manifest) is listed under: by its services where one
    says (SERVICE_GROUPS), else by its ports: Sources make pictures (no picture input), Outputs end
    a chain (no outputs), Mix and route take several pictures (the Mixer); the rest Process one."""
    for s in m.services:
        if s in SERVICE_GROUPS:
            return SERVICE_GROUPS[s]
    pictures = [p for p in m.inputs if p.kind == "picture"]
    if not m.outputs:
        return "Outputs"
    if not pictures:
        return "Sources"
    if len(pictures) > 1:
        return "Mix and route"
    return "Process"


def _ports(ports):
    return [{"id": p.id, "kind": p.kind, "name": p.name} for p in ports]


def describe(host):
    """The running patch as the graph pane shows it (see the module docstring)."""
    with host.lock:
        graph = host.graph
        if graph is None:
            return {"instances": [], "wires": [], "modules": modules(host.registry), "kinds": list(KINDS),
                    "groups": dict(GROUP_COLOURS)}
        boxes, wires = [], []
        for inst in graph.instances.values():
            m = inst.manifest
            position = inst.extra.get("position")
            boxes.append({"id": inst.id, "name": inst.name, "module": m.id, "version": m.version, "group": group(m),
                          "position": list(position) if isinstance(position, list) else None,
                          "inputs": _ports(m.inputs), "outputs": _ports(m.outputs),
                          "fields": [{"id": p.id, "name": p.id.replace("_", " ")} for p in m.parameters if p.field]})
            for port, (src, out) in inst.wires.items():
                kind = next((p.kind for p in graph.instances[src].manifest.outputs if p.id == out), None)
                wires.append({"from": [src, out], "to": [inst.id, port], "kind": kind,
                              "feedback": (inst.id, port) in graph.feedback})
        return {"instances": boxes, "wires": wires, "modules": modules(host.registry), "kinds": list(KINDS),
                "groups": dict(GROUP_COLOURS)}


def main_ports(manifest):
    """(main input, main output) port ids of a new instance of a module, None where it has none:
    its first input (a growing row's first) and its first output."""
    m = manifest.grown(())
    return (m.inputs[0].id if m.inputs else None, m.outputs[0].id if m.outputs else None)


def modules(registry):
    """The modules a new box can be, newest versions, with their main ports."""
    out = []
    for mid in registry.ids():
        m = registry.get(mid)
        main_input, main_output = main_ports(m)
        out.append({"id": m.id, "name": m.name, "version": m.version,
                    "main_input": main_input, "main_output": main_output, "group": group(m)})
    return sorted(out, key=lambda m: GROUPS.index(m["group"]))      # the add menu's order
