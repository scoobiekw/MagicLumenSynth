"""Batches of live edits (edits.py) that fit any patch, for tests that try them on every bundled
patch: each kind of edit the patch has something for, then several at once on the same boxes."""
from lumensynth import combine
from lumensynth import compositor
from lumensynth import group_library
from lumensynth import groups
from lumensynth import mapping
from lumensynth import matrix
from lumensynth import perform
from lumensynth import swap


def crowded():
    """A patch made up to have something for every kind of edit, which no bundled one has: a Group with
    a held input and a flagged Control, a Bus router in another, a Matrix with labels and with Salvos
    that route out of its Group (which grouping would refuse now: a patch opened so keeps it), a
    Compositor with an order, a Mapping with a surface, a Combine, a Perform view, a Layout document,
    and fields the app doesn't know."""
    def box(iid, module, **fields):
        return {"id": iid, "module": module, "name": iid.title(), **fields}
    return {
        "format": 5, "unknown": {"kept": [1, {"two": 2}]},
        "instances": [
            box("a", "pattern", params={"spacing": 0.05}, position=[0, 0], someday={"deep": [1, 2]}),
            box("b", "pattern", params={"spacing": 0.04}, position=[0, 100], short_label="Bee"),
            box("tint", "color", position=[200, 0], performance={"hue_shift": True}),
            box("blurred", "blur", position=[400, 0], on_controller={"amount": False}),
            box("mx", "matrix", params={"output1": 1, "output2": 2}, labels={"output1": "Main"}, hidden=["input3"],
                salvos={"One": {"output1": 1}}),
            box("after", "color", position=[800, 0]),
            box("bus", "router", params={"program": 1}),
            box("comp", "compositor", order=["layer2", "layer1"]),
            box("map", "mapping", colour="#ff785a", mapping={"surfaces": [mapping.surface("surface1")], "masks": []}),
            box("walls", "combine"),
            box("out", "video_out")],
        "wires": [
            {"from": ["a", "picture"], "to": ["tint", "picture"], "note": "kept"},
            {"from": ["tint", "picture"], "to": ["blurred", "picture"]},
            {"from": ["blurred", "picture"], "to": ["mx", "input1"]},
            {"from": ["b", "picture"], "to": ["mx", "input2"]},
            {"from": ["mx", "output1"], "to": ["after", "picture"]},
            {"from": ["after", "picture"], "to": ["comp", "layer1"]},
            {"from": ["b", "picture"], "to": ["comp", "layer2"]},
            {"from": ["comp", "picture"], "to": ["bus", "input1"]},
            {"from": ["bus", "program"], "to": ["map", "picture1"]},
            {"from": ["map", "picture"], "to": ["walls", "picture1"]},
            {"from": ["comp", "picture"], "to": ["out", "picture"]}],
        "groups": [
            {"id": "look", "name": "Look", "members": ["tint", "blurred"], "collapsed": True, "position": [200, 0],
             "inputs": [["b", "picture"]], "library": {"name": "Look", "revision": 2},
             "ports": [{"id": "picture", "dir": "in", "port": ["tint", "picture"]},
                       {"id": "picture", "dir": "out", "port": ["blurred", "picture"]}],
             "controls": [{"id": "hue_shift", "name": "Hue", "param": ["tint", "hue_shift"]},
                          {"id": "amount", "name": "Blur", "param": ["blurred", "amount"], "on_controller": False}]},
            {"id": "end", "name": "End", "members": ["comp", "bus"], "ports": [
                {"id": "layer1", "dir": "in", "port": ["comp", "layer1"]},
                {"id": "layer2", "dir": "in", "port": ["comp", "layer2"]},
                {"id": "program", "dir": "out", "port": ["bus", "program"]},
                {"id": "picture", "dir": "out", "port": ["comp", "picture"]}], "controls": []},
            {"id": "routing", "name": "Routing", "members": ["mx"], "controls": [], "ports": [
                {"id": "input1", "dir": "in", "port": ["mx", "input1"]},
                {"id": "input2", "dir": "in", "port": ["mx", "input2"]},
                {"id": "output1", "dir": "out", "port": ["mx", "output1"]}]}],
        "perform": [{"param": ["tint", "hue_shift"], "name": "Hue"}, {"param": ["a", "spacing"]}],
        "controller_layout": {"version": 1, "pages": []}}


def _added(module="color", iid="edit_new", **fields):
    return {"op": "add_instance", "instance": {"module": module, "id": iid, **fields}}


def batches(patch):
    """[(name, edits)] for `patch` (a patch dict): each applies to it, or is refused as it always was."""
    boxes, wires, found = patch["instances"], patch["wires"], groups.of(patch)
    first, last = boxes[0]["id"], boxes[-1]["id"]
    grouped = {m for g in found for m in g["members"]}
    free = [i["id"] for i in boxes if i["id"] not in grouped]
    shown = next((i for i in free if i != last), first)     # (an Output, often last, has no Bypass)

    def of_module(module):
        return next((i["id"] for i in boxes if i["module"] == module), None)
    out = [
        ("nothing", []),
        ("place", [{"op": "place", "id": first.upper(), "position": [5, 6]}]),
        ("place nowhere", [{"op": "place", "id": last, "position": None}]),
        ("place all", [{"op": "place", "id": i["id"], "position": [n, n]} for n, i in enumerate(boxes)]),
        ("rename", [{"op": "rename", "id": first, "name": " Renamed "}, {"op": "rename", "id": last, "name": ""}]),
        ("short label", [{"op": "short_label", "id": first, "short_label": "Shorter"}]),
        ("add", [_added()]),
        ("add unnamed", [{"op": "add_instance", "instance": {"module": "pattern"}}, {"op": "add_instance", "instance": {"module": "pattern"}}]),
        ("add twice", [_added(), _added()]),
        ("remove", [{"op": "remove_instance", "id": first}]),
        ("remove the last", [{"op": "remove_instance", "id": last}]),
        ("remove a box there isn't", [{"op": "remove_instance", "id": "edit_nobody"}]),
        ("not an edit", [{"op": "place", "id": first, "position": [1, 1]}, {"op": "edit_nothing"}]),
        ("mark a parameter there isn't", [{"op": "mark_for_performance", "param": [first, "edit_no_parameter"], "marked": True}]),
        ("mark for performance", [{"op": "mark_for_performance", "param": [shown.upper(), "bypass"], "marked": True}]),
        ("off the controller", [{"op": "on_controller", "param": [first, "bypass"], "shown": False}]),
        ("no layout", [{"op": "controller_layout", "section": None}]),
        ("place, name and mark one box", [{"op": "place", "id": first, "position": [1, 2]}, {"op": "rename", "id": first, "name": "Once"},
                                          {"op": "on_controller", "param": [first, "bypass"], "shown": False},
                                          {"op": "place", "id": first, "position": [3, 4]}]),
    ]
    if wires:
        w, end = wires[0], wires[-1]
        out += [
            ("add and wire", [_added(), {"op": "add_wire", "from": list(w["from"]), "to": ["edit_new", "picture"]}]),
            ("insert", [{"op": "insert_instance", "instance": {"module": "color", "id": "edit_new"}, "on": list(end["to"])}]),
            ("remove a wire", [{"op": "remove_wire", "to": list(w["to"])}]),
            ("move a wire", [{"op": "add_wire", "from": list(end["from"]), "to": list(w["to"])}]),
            ("a wire off and on", [{"op": "remove_wire", "to": list(end["to"])}, {"op": "add_wire", "from": list(end["from"]), "to": list(end["to"])}]),
            ("every wire off", [{"op": "remove_wire", "to": list(x["to"])} for x in wires]),
            ("hide a point and wire it", [{"op": "view", "id": end["to"][0], "port": end["to"][1], "hidden": True},
                                          {"op": "add_wire", "from": list(end["from"]), "to": list(end["to"])}]),
        ]
    if len(free) > 1:
        out += [("group", [{"op": "group", "ids": free[:2], "name": "Edited"}]),
                ("group, show and rename", [{"op": "group", "ids": free[:2], "id": "edit_group"},
                                            {"op": "show_on_group", "param": [shown, "bypass"]},
                                            {"op": "rename_control", "id": "edit_group", "control": "bypass", "name": "Off"},
                                            {"op": "rename", "id": "edit_group", "name": "Made"},
                                            {"op": "place", "id": "edit_group", "position": [7, 8]}])]
    for g in found:
        gid, member = g["id"], g["members"][0]
        fed = next((list(p["port"]) for p in g.get("ports", []) if p["dir"] == "in"), [member, "picture"])
        out += [
            (f"{gid}: ungroup", [{"op": "ungroup", "id": gid}]),
            (f"{gid}: name, place and label", [{"op": "rename", "id": gid, "name": "Edited"}, {"op": "place", "id": gid, "position": [9, 9]},
                                               {"op": "short_label", "id": gid, "short_label": "Ed"}]),
            (f"{gid}: add inside", [{**_added(), "group": gid}]),
            (f"{gid}: remove a member", [{"op": "remove_instance", "id": member}]),
            (f"{gid}: remove them all", [{"op": "remove_instance", "id": m} for m in g["members"]]),
            (f"{gid}: show a parameter", [{"op": "show_on_group", "param": [member, "bypass"], "name": "Off"}]),
            (f"{gid}: from the library", [{"op": "mark_library", "id": gid, "library": {"name": "Kept", "revision": 3}}]),
            (f"{gid}: wire in from a new box", [_added(), {"op": "add_wire", "from": ["edit_new", "picture"], "to": fed}]),
            (f"{gid}: hold an input", [_added(), {"op": "group_input", "id": gid, "from": ["edit_new", "picture"]}]),
            (f"{gid}: swap for itself", swap.swap_edits(patch, gid, group_library.from_patch(patch, gid, "Kept"), "Kept"))]
        out += [(f"{gid}: let go of {s[0]}", [{"op": "remove_group_input", "id": gid, "from": list(s)}]) for s in groups.held(g)]
        out += [(f"{gid}: feed {m} from outside", [_added(), {"op": "add_wire", "from": ["edit_new", "picture"], "to": [m, "input2"]}])
                for m in g["members"] if next(i for i in boxes if i["id"] == m)["module"] == "router"]
        for c in g.get("controls", [])[:1]:
            out += [(f"{gid}: rename a control", [{"op": "rename_control", "id": gid, "control": c["id"], "name": "New name"}]),
                    (f"{gid}: a control off the controller", [{"op": "on_controller", "id": gid, "control": c["id"], "shown": False}]),
                    (f"{gid}: a control on the controller", [{"op": "on_controller", "id": gid, "control": c["id"], "shown": True}]),
                    (f"{gid}: remove a control", [{"op": "remove_from_group", "id": gid, "control": c["id"]}])]
    entry = next((e["param"] for e in perform.of(patch)), None)
    if entry is not None:
        out += [("perform: move", [{"op": "move_in_perform", "param": list(entry), "to": 5}]),
                ("perform: remove", [{"op": "remove_from_perform", "param": list(entry)}])]
    out.append(("perform: show", [{"op": "show_in_perform", "param": [shown, "bypass"], "name": "Off"}]))
    if (mx := of_module(matrix.SERVICE)) is not None:
        out += [("matrix: label", [{"op": "label", "id": mx, "port": "output1", "label": "Wall"}]),
                ("matrix: no label", [{"op": "label", "id": mx, "port": "output1", "label": None}]),
                ("matrix: hide and show", [{"op": "view", "id": mx, "port": "input1", "hidden": True},
                                           {"op": "view", "id": mx, "port": "input2", "hidden": True},
                                           {"op": "view", "id": mx, "port": "input1", "hidden": False}])]
    if (comp := of_module(compositor.SERVICE)) is not None:
        out += [("compositor: order", [{"op": "order", "id": comp, "order": ["layer1", "layer2"]}]),
                ("compositor: no order", [{"op": "order", "id": comp, "order": []}])]
    if (screen := of_module(mapping.MODULE)) is not None:
        out += [("mapping: a copy", [_added(mapping.MODULE, "edit_map", **{k: next(i for i in boxes if i["id"] == screen).get(k)
                                                                            for k in (mapping.COLOUR, mapping.FIELD)})]),
                ("mapping: colour and lock", [{"op": mapping.COLOUR_OPS[0], "id": screen, "color": "#102030"},
                                              {"op": mapping.LOCK_OP, "id": screen, "locked": True}]),
                ("mapping: another, and its surface", [_added(mapping.MODULE, "edit_map"), {"op": mapping.MAP_ADD, "id": "edit_map"},
                                                       {"op": mapping.MAP_ADD, "id": screen}]),
                ("mapping: a corner", [{"op": mapping.MAP_ADD, "id": screen},
                                       {"op": mapping.MAP_SCREEN, "id": screen, "screen": {"name": "P1", "x": 0, "y": 0, "width": 8, "height": 8}}])]
    if (walls := of_module(combine.MODULE)) is not None:
        out += [("combine: tiles", [{"op": combine.COMBINE, "id": walls, "combine": {"tiles": [[0, 0, 4, 4]]}}]),
                ("combine: a screen", [{"op": mapping.MAP_SCREEN, "id": walls, "screen": {"name": "P1", "x": 0, "y": 0, "width": 8, "height": 8}}])]
    return out


def changes(before, after):
    """What a batch changed, as plain data to keep and compare: each field of `after` that `before` has
    otherwise, "instances" and "groups" as the ones changed (and their ids in order, if those are);
    and "gone", the fields that went."""
    out = {}
    for field, value in after.items():
        if field in before and before[field] == value:
            continue
        if field in ("instances", "groups"):
            was = {x["id"]: x for x in before.get(field, [])}
            ids = [x["id"] for x in value]
            value = {**({} if ids == [*was] else {"ids": ids}), "changed": [x for x in value if was.get(x["id"]) != x]}
        out[field] = value
    if gone := [k for k in before if k not in after]:
        out["gone"] = gone
    return out
