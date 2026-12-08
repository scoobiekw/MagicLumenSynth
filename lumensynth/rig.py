"""The starter rig (#78): the patch a new patch is, and the Looks that ship in the library.

    routera  input1  Fringes   (two Patterns' phases into Interference's beams)
             input2  Rings
    routerb  input1  Spirals
             input2  Grid
    routera program -> mixer A, routerb program -> mixer B, mixer -> output1 (Video Out)
    Viewers: viewer_a (Mixer input A), viewer_b (input B), composition (the Mixer's picture, what
    Video Out sends) and last_preview (following the last Preview chosen)

Each Router's Program is its input 1 and its Preview its input 2, so a Take brings the second
Look on air; the Mixer starts on A. The chains are copies of the built-in Looks, numbered by
module in rig order (Fringes is interference1, pattern1 and pattern2, as the starter patch was
before the rig).

LOOKS are the built-in Looks (looks.py's format): every Looks library has them beside the
performer's own (looks.Looks), and a Look the performer saves under one of their names is the
one loaded. Fringes is the starter patch before the rig, without its Output.
"""
import copy

from .patch import PATCH_FORMAT


def _look(a, b, fringes=None):
    """A Look: two Patterns (params a and b) into Interference's beams."""
    return {"format": 1, "output": ["fringes", "picture"],
            "instances": [{"id": "fringes", "module": "interference", "name": "Interference", "seed": 3,
                           "params": {"fringe_spacing": 2.0, **(fringes or {})}},
                          {"id": "left", "module": "pattern", "name": "Pattern A", "seed": 1, "params": a},
                          {"id": "right", "module": "pattern", "name": "Pattern B", "seed": 2, "params": b}],
            "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
                      {"from": ["right", "phase"], "to": ["fringes", "beam_b"]}]}


LOOKS = {
    "Fringes": _look({"pattern": "lines", "spacing": 0.02}, {"pattern": "lines", "spacing": 0.02, "angle": 4.0}),
    "Rings": _look({"pattern": "circles", "spacing": 0.03, "offset_x": -0.04},
                   {"pattern": "circles", "spacing": 0.03, "offset_x": 0.04}),
    "Spirals": _look({"pattern": "spiral", "spacing": 0.03}, {"pattern": "spiral", "spacing": 0.03, "angle": 6.0}),
    "Grid": _look({"pattern": "square_grid", "spacing": 0.025}, {"pattern": "square_grid", "spacing": 0.025, "angle": 3.0}),
}

ROUTERS = {"routera": ("Router A", ["Fringes", "Rings"]), "routerb": ("Router B", ["Spirals", "Grid"])}
VIEWERS = [("viewer_a", "A", ["routera", "program"]), ("viewer_b", "B", ["routerb", "program"]),
           ("composition", "Composition", ["mixer", "picture"]), ("last_preview", "Last preview", None)]

# The Viewers along the top, then the main view, the node graph beside the parameters (#77), and the clock over the Looks.
LAYOUT = {"windows": [{"id": "main", "root": {
    "split": "column", "sizes": [0.4, 0.6], "children": [
        {"split": "row", "sizes": [0.25] * 4, "children": [{"pane": "viewer:" + v[0]} for v in VIEWERS]},
        {"split": "row", "sizes": [0.3, 0.5, 0.2], "children": [
            {"pane": "view"},
            {"split": "row", "sizes": [0.55, 0.45], "children": [{"pane": "graph"}, {"pane": "parameters"}]},
            {"split": "column", "sizes": [0.4, 0.6], "children": [{"pane": "clock"}, {"pane": "looks"}]}]}]}}]}


def looks():
    """A fresh copy of the built-in Looks, by name."""
    return copy.deepcopy(LOOKS)


def starter():
    """A fresh copy of the starter patch: the rig."""
    instances, wires, count = [], [], {}
    chains = []
    for router, (name, names) in ROUTERS.items():
        for n, look_name in enumerate(names, 1):
            look = LOOKS[look_name]
            ids = {}
            for inst in look["instances"]:
                count[inst["module"]] = count.get(inst["module"], 0) + 1
                ids[inst["id"]] = f"{inst['module']}{count[inst['module']]}"
            seed = 10 * len(chains)
            chains += [{**copy.deepcopy(i), "id": ids[i["id"]], "seed": i["seed"] + seed} for i in look["instances"]]
            wires += [{"from": [ids[w["from"][0]], w["from"][1]], "to": [ids[w["to"][0]], w["to"][1]]}
                      for w in look["wires"]]
            wires.append({"from": [ids[look["output"][0]], look["output"][1]], "to": [router, f"input{n}"]})
    for router, (name, _) in ROUTERS.items():
        instances.append({"id": router, "module": "router", "name": name,
                          "params": {"program": 1, "preview": 2, "quantize": "next_beat"}})
    instances.append({"id": "mixer", "module": "mixer", "name": "Mixer",
                      "params": {"mode": "alpha", "crossfade": 0.0, "auto_length": "4"}})
    instances.append({"id": "output1", "module": "video_out", "name": "Output", "seed": 4,
                      "params": {"sender": "Magic LumenSynth"}})
    for iid, name, source in VIEWERS:
        instances.append({"id": iid, "module": "viewer", "name": name,
                          "params": {"follows": "its_wire" if source else "last_preview"}})
        if source:
            wires.append({"from": source, "to": [iid, "picture"]})
    wires += [{"from": ["routera", "program"], "to": ["mixer", "a"]},
              {"from": ["routerb", "program"], "to": ["mixer", "b"]},
              {"from": ["mixer", "picture"], "to": ["output1", "picture"]}]
    return {"format": PATCH_FORMAT, "stage_white": 5200.0,
            "clock": {"priority": ["pulse", "resolume", "rtpmidi", "usb_midi", "tap"], "beats_per_bar": 4},
            "layout": copy.deepcopy(LAYOUT), "instances": instances + chains, "wires": wires}


STARTER_PATCH = starter()
