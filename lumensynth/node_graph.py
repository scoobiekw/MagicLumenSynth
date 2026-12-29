"""The node graph (#77): what the page's graph pane shows of the running patch.

Instances are boxes, wires join their ports. describe(host) gives the pane everything it draws:
    {"instances": [{"id", "name", "short_label", "short_label_own", "module", "version", "category" (CATEGORIES), "position": [x, y] or None,
                    "inputs": [{"id", "kind", "name"}],     a Router's as it has them now
                    "router": whether it is a Router (a drop onto it wires a new input, #717),
                    "outputs": [{"id", "kind", "name"}],    the first is the main output
                    "fields": [{"id", "name"}],             field-driven parameters: each has
                                                            its own small input port
                    "place": [x, y],                        where it's drawn: its position, or
                                                            the layout's (places)
                    "group": the id of the Group it's in, or None}],
     "wires": [{"from", "to", "kind", "feedback"}],         kind: the output's it comes from;
                                                            feedback: it closes a loop (dashed)
     "modules": [{"id", "name", "version", "main_input", "main_output", "category", "kind", "folder"}],
                                                            what a new box can be (kind and folder:
                                                            a shader's or plugin's, shader_folders)
     "menu": [{"label", "items"}],                          the canvas's right-click menu (add_menu)
     "kinds": manifest.KINDS,
     "categories": CATEGORY_COLOURS,                        {category: colour}
     "groups": [{"id", "name", "short_label", "short_label_own", "members",                   the patch's Groups (groups.py)
                 "inputs": [{"id", "dir", "port": [member, port], "kind", "name"}],   its Group ports,
                 "outputs": [...],                          each a member's port, in its kind
                 "held": [{"from": [instance, output], "kind"}],  the sources dropped on it (groups.py)
                 "controls": [{"id", "name", "param": [member, parameter], "address", "on_controller"}],
                 "position": [x, y] or None, "place": [x, y],   its collapsed box's: its position,
                                                            or its members' top-left
                 "thumb": the instance its thumbnail is (its first output's), or None,
                 "library": {"name", "revision"}: where it came from in the Group library, or None}]}
The page draws each kind in its own colour, on ports and wires alike, and outlines each box in its
module's category's colour (CATEGORY_COLOURS); selection, the last Preview and an error draw over
it. A category is one of the add menu's headings (CATEGORIES); a Group is groups.py's.
A Group draws as one box at the top level, its members hidden and the wires crossing its edge
drawn to its Group ports; opened, only its members show, with In and Out boxes for its ports. A
held source that no wire carries into the Group has an input row and a wire of its own (top_level).

Every change the pane makes is a live edit (edits.py, through Host.apply_edits and POST
/api/edit), so editing while the show runs never glitches: add_instance for a module dropped
clear of the wires (it starts unwired), insert_instance for one dropped on a wire (main input to
main output), add_wire and remove_wire, remove_instance, and place for a moved box (its
"position" in the patch, which compiles nothing; null takes it away). Clicking a box makes its
instance the last Preview (Host.choose_preview).

Copy, Paste and Duplicate (#242): copy_text gives the selected boxes as the clipboard's text
(looks.cut: JSON in a Look's shape, with "inputs", the wires into them from outside), paste adds
such text back, from this patch or another, and duplicate does both in place; each paste is one
live edit (one undo step, #247) of fresh copies (looks.paste_edits). MIDI maps aren't copied.

The Group library (#244, group_library.py): the add menu's last heading, Groups, lists it
(add_menu); save_group keeps a Group there and place_group places one, at a point, onto a wire or
feeding an input, each one live edit. Paste takes a Group file's text too.

The layout (Tidy, #131): layout(boxes, wires) gives every box a place, wires left to right, with
the fewest crossings, then the shortest wires. A box without a position is drawn at the layout's
place among the boxes without one, below every placed box (places); Tidy (tidy) gives every box
its layout place, as one live edit: one step of the node graph's Undo (graph_history.py). The layout:
- Bands: each connected chain is a band, stacked top to bottom in the patch order of its first
  box; boxes with no wires go side by side in a last band. Only wires count (not Followers),
  and a feedback wire (graph.feedback) runs right to left and is otherwise left out. A Group's
  member with no wires (a PTZ, which has no picture ports) is laid out as if wired from the
  Group's first wired member, so it sits beside the rest of its Group, not in the last band far
  below them (MagicLumenSynth#671); a Group with no wires at all is a band of its own.
- Columns: a box's column is its longest path from a source; then every box but a sink moves
  right to just before its leftmost consumer (shorter wires), and the sinks (Outputs nothing is
  wired from) line up in the band's last column.
- Order: a wire spanning columns is a point in each column it crosses; barycentre sweeps on
  where wires meet their ports (rank plus how far down the box) order each column, keeping the
  order with the fewest crossings (patch order breaks ties, so a layout is always the same).
- Settling: each column is stacked in its order, gap_y apart, every box pulled towards the port
  heights of the boxes it's wired to, so wires run as straight as they can; boxes that want the
  same place fan out above and below it, so what they feed sits in their middle (#635).
BOX is the boxes' geometry, which the page draws with (GET /api/config's "graph_box").
"""
import copy
import weakref

from . import group_library
from . import groups as groups_module
from . import looks
from . import page_state
from . import routers
from . import shader_folders
from . import short_labels
from .manifest import KINDS
from .manifest import ManifestError
from .messages import PREFIX

CATEGORIES = ("Sources", "Process", "Mix and route", "Shaders", "Outputs")     # the add menu's, in its order
LIBRARY_HEADING = "Groups"          # the add menu's last heading: the Group library (group_library.py)
CATEGORY_COLOURS = {"Sources": "#3aa99f", "Process": "#c4863f",    # a box's outline: clear of the page's
                    "Mix and route": "#8c7ae6", "Shaders": "#c45f8f",     # accent, text and error colours
                    "Outputs": "#8fa83a"}
SERVICE_CATEGORIES = {"light": "Sources",                            # Interference, Polarizer: they make their light
                  "router": "Mix and route", "matrix": "Mix and route",
                  "compositor": "Mix and route",
                  "video": "Outputs", "ndi_out": "Outputs", "omt_out": "Outputs", "fullscreen": "Outputs", "mapping": "Outputs",
                  "combine": "Outputs",
                  "viewer": "Outputs"}


def category(m):
    """Which of CATEGORIES a module (manifest.Manifest) is listed under: a shader's or plugin's under
    Shaders (shader_folders.kind), else by its services where one says (SERVICE_CATEGORIES), else by
    its ports: Sources make pictures (no picture input, or only one that isn't their main input, as a
    Countdown's), Outputs end a chain (no outputs), Mix and route take several pictures (the Mixer);
    the rest Process one."""
    if shader_folders.kind(m):
        return "Shaders"
    for s in m.services:
        if s in SERVICE_CATEGORIES:
            return SERVICE_CATEGORIES[s]
    pictures = [p for p in m.inputs if p.kind == "picture" and p.main]
    if not m.outputs:
        return "Outputs"
    if not pictures:
        return "Sources"
    if len(pictures) > 1:
        return "Mix and route"
    return "Process"


def _ports(ports):
    return [{"id": p.id, "kind": p.kind, "name": p.name} for p in ports]


def describe(host, kept=None):
    """The running patch as the graph pane shows it (see the module docstring). kept
    (page_state.Kept): the page's poll keeps the costly parts, the menu and the layout, under
    what they were built from."""
    kept = kept or page_state.Fresh()
    return host.read(lambda: _describe(host, kept))


def _describe(host, kept):
    """describe's work (host held still: Host.read)."""
    graph, registry = host.graph, host.registry
    offered, menu = kept.listed("graph menu", lambda: _menu(host, registry),
                                (weakref.ref(registry), registry.revision))
    if graph is None:
        return {"instances": [], "wires": [], "modules": offered, "menu": menu,
                "kinds": list(KINDS), "categories": dict(CATEGORY_COLOURS), "groups": []}
    boxes, wires = [], []
    shorts = short_labels.labels(short_labels.of_instances(graph.instances), groups_module.of(host.fields),
                                 host.fields.get("name"))
    for inst in graph.instances.values():
        m = inst.manifest
        position = inst.extra.get("position")
        boxes.append({"id": inst.id, "name": inst.name, "module": m.id, "version": m.version,
                      "short_label": shorts[inst.id],       # (#581)
                      "short_label_own": short_labels.own(inst.extra) is not None,
                      "category": category(m),
                      "position": list(position) if isinstance(position, list) else None,
                      "inputs": _ports(m.inputs), "outputs": _ports(m.outputs),
                      "router": routers.of(inst) is not None,
                      "fields": [{"id": p.id, "name": p.id.replace("_", " ")} for p in m.parameters if p.field]})
        for port, (src, out) in inst.wires.items():
            kind = next((p.kind for p in graph.instances[src].manifest.outputs if p.id == out), None)
            wires.append({"from": [src, out], "to": [inst.id, port], "kind": kind,
                          "feedback": (inst.id, port) in graph.feedback})
    records = groups_module.of(host.fields)
    members = [list(g.get("members", [])) for g in records]
    laid = kept.memo("graph places", (_placed_from(boxes, wires), members),
                     lambda: places(boxes, wires, members))
    for b, place in zip(boxes, laid):
        b["place"] = list(place)
    shown = _groups(records, boxes, shorts)
    return {"instances": boxes, "wires": wires, "modules": offered, "menu": menu,
            "kinds": list(KINDS), "categories": dict(CATEGORY_COLOURS), "groups": shown}


def _menu(host, registry):
    """describe()'s "modules" and "menu"."""
    offered = modules(registry)
    return offered, add_menu(offered, _where(host), _library(host), _marks(host))


def _placed_from(boxes, wires):
    """Everything places() reads of describe()'s boxes and wires: equal, the places are the same."""
    return ([(b["id"], b["category"], b["position"], [p["id"] for p in b["inputs"]],
              [p["id"] for p in b["fields"]], [p["id"] for p in b["outputs"]]) for b in boxes],
            [(w["from"], w["to"], w["feedback"]) for w in wires])


def _groups(records, boxes, shorts):
    """describe()'s "groups" (see the module docstring), and each box's "group" set."""
    by_id = {b["id"]: b for b in boxes}
    for b in boxes:
        b["group"] = None
    out = []
    for g in records:
        sides = {"in": [], "out": []}
        for p in g.get("ports", []):
            b = by_id.get(p["port"][0])
            if b is None:
                continue
            rows = b["inputs"] + b["fields"] if p["dir"] == "in" else b["outputs"]
            inner = next((r for r in rows if r["id"] == p["port"][1]), {})
            sides[p["dir"]].append({"id": p["id"], "dir": p["dir"], "port": list(p["port"]), "kind": inner.get("kind"),
                                    "name": f"{p['id'].replace('_', ' ')}", "inner": f"{b['name']} · {p['port'][1]}"})
        members = [m for m in g.get("members", []) if m in by_id]
        for m in members:
            by_id[m]["group"] = g["id"]
        held = []
        for iid, output in groups_module.held(g):           # an output the module hasn't: skipped
            port = next((p for p in by_id.get(iid, {}).get("outputs", []) if p["id"] == output), None)
            if port is not None:
                held.append({"from": [iid, output], "kind": port["kind"]})
        position = g.get("position")
        drawn = [by_id[m]["place"] for m in members]
        place = list(position) if isinstance(position, list) else (
            [min(p[0] for p in drawn), min(p[1] for p in drawn)] if drawn else [0, 0])
        out.append({"id": g["id"], "name": g.get("name", g["id"]), "members": members,
                    "short_label": shorts.get(g["id"], g["id"]), "short_label_own": short_labels.own(g) is not None,
                    "inputs": sides["in"], "outputs": sides["out"], "held": held,
                    "controls": [{"id": c["id"], "name": c.get("name", c["id"]), "param": list(c["param"]),
                                  "address": f"{PREFIX}/{g['id']}/{c['id']}", "on_controller": groups_module.on_controller(c)} for c in g.get("controls", [])],
                    "position": list(position) if isinstance(position, list) else None, "place": place,
                    "thumb": sides["out"][0]["port"][0] if sides["out"] else (members[0] if members else None),
                    "library": copy.deepcopy(g.get("library"))})
    return out


def _library(host):
    library = getattr(host, "group_library", None)
    return library.menu() if library is not None else None


def _where(host):
    return shader_folders.folders(host.folder) if host.folder is not None else None


def _marks(host):
    return shader_folders.marks(shader_folders.root(host.folder)) if host.folder is not None else None


def main_ports(manifest):
    """(main input, main output) port ids of a new instance of a module, None where it has none:
    its first input (a growing row's first; manifest.Manifest.main_input) and its first output."""
    m = manifest.grown(())
    return (m.main_input, m.outputs[0].id if m.outputs else None)


def modules(registry):
    """The modules a new box can be, newest versions, with their main ports and their box's height
(box_height: the page centres a new box on the click, #436)."""
    out = []
    for mid in registry.ids():
        m = registry.get(mid)
        main_input, main_output = main_ports(m)
        out.append({"id": m.id, "name": m.name, "version": m.version, **({"search": list(m.search)} if m.search else {}),
                    "main_input": main_input, "main_output": main_output, "category": category(m),
                    "kind": shader_folders.kind(m), "folder": list(registry.folder(m.id)),
                    "height": box_height({"inputs": m.inputs, "outputs": m.outputs,
                                          "fields": [p for p in m.parameters if p.field]}), **({"tip": m.tip} if m.tip else {})})
    return sorted(out, key=lambda m: CATEGORIES.index(m["category"]))      # the add menu's order


def add_menu(offered, where=None, library=None, marks=None):
    """The canvas's right-click menu: a submenu per category (CATEGORIES, those with modules; Shaders
    always), each module an item {"label", "title", "module"} (and "search", the other words it is
    found by); Shaders' a submenu per kind with
    its folders nested (shader_folders.menu); then, given the Group library's items (library:
    GroupLibrary.menu), a Groups heading, each {"label", "title", "library_group"}, sub-folders as
    submenus. offered: modules(); where: shader_folders.folders; marks: the Shaders folder's
    Hidden and Favourite (shader_folders.marks, #473)."""
    out = []
    for g in CATEGORIES:
        if g == "Shaders":
            out.append({"label": g, "items": shader_folders.menu([m for m in offered if m["category"] == g], where, marks)})
            continue
        items = [{"label": m["name"], "title": f"{m['name']} ({m['id']} {m['version']})", "module": m["id"],
                  **({"search": m["search"]} if "search" in m else {})}
                 for m in offered if m["category"] == g]
        if items:
            out.append({"label": g, "items": items})
    tips = {m["id"]: m["tip"] for m in offered if "tip" in m}      # above the name and id
    for heading in out:
        for item in heading["items"]:
            if item.get("module") in tips:
                item["title"] = f"{tips[item['module']]}\n{item['title']}"
    if library is not None:
        out.append({"label": LIBRARY_HEADING, "items": library})
    return out


# ---------------------------------------------------------------- layout (Tidy, #131)
BOX = {"width": 168, "head": 20, "thumb": 54, "ports": 8, "row": 15, "gap_x": 70, "gap_y": 24, "pad": 20}
# px: a box's head, its thumbnail, the space above its first port row, a port row; the gaps
# between columns and between boxes in one, and the margin
TIDY_TIP = "Lay out every box: wires left to right, fewest crossings, then shortest wires"


def box_height(b):
    """A box's height on the pane: its head, thumbnail and a row per port on its taller side."""
    rows = max(len(b["inputs"]) + len(b["fields"]), len(b["outputs"]), 1)
    return BOX["head"] + BOX["thumb"] + BOX["ports"] + rows * BOX["row"]


def _bands(ids, links):
    """The connected chains (lists of ids, patch order), in the patch order of each one's first box."""
    near = {i: set() for i in ids}
    for a, b in links:
        near[a].add(b)
        near[b].add(a)
    seen, bands = set(), []
    for i in ids:
        if i in seen:
            continue
        band, todo = set(), [i]
        while todo:
            j = todo.pop()
            if j not in band:
                band.add(j)
                todo += near[j] - band
        seen |= band
        bands.append([j for j in ids if j in band])
    return bands


def _columns(band, into, sinks, tethers=()):
    """{id: column} in one band: the longest path from a source, then each box but a sink moved
    right to just before its leftmost consumer, and the sinks in the band's last column. A
    tethered box (layout's tethers: (anchor, box)) goes just right of its anchor, and counts as
    no consumer of it, so the anchor still moves towards what it feeds."""
    col = {}
    tethered = dict((b, a) for a, b in tethers if b in band)

    def deep(i, seen=()):
        if i not in col:
            col[i] = 0 if i in seen else max([deep(s, (*seen, i)) + 1 for s in into[i]], default=0)
        return col[i]

    for i in band:
        deep(i)
    last = max(col.values())
    out_of = {i: [] for i in band}
    for i in band:
        for s in into[i]:
            if tethered.get(i) != s:
                out_of[s].append(i)
    for i in band:
        if i in sinks:
            col[i] = last
    for i in sorted(band, key=lambda i: -col[i]):           # consumers first: they're placed
        if i not in sinks and out_of[i]:
            col[i] = max(col[i], min(col[j] for j in out_of[i]) - 1)
    for b, a in tethered.items():
        col[b] = col[a] + 1
    return col


SWEEPS = 8                  # barycentre sweeps when ordering the columns
SETTLES = 6                 # passes pulling boxes towards the boxes they're wired to


def _port_y(b, port, side):
    """How far below a box's top one of its ports is (inputs then field ports, or outputs)."""
    rows = b["outputs"] if side == "out" else b["inputs"] + b["fields"]
    n = next((k for k, p in enumerate(rows) if p["id"] == port), 0)
    return BOX["head"] + BOX["thumb"] + BOX["ports"] + BOX["row"] / 2 + n * BOX["row"]


def _order(layers, edges):
    """Each column's order, for the fewest crossings: barycentre sweeps on where each wire meets
    its neighbour column (its rank there plus how far down the box its port is), keeping the best
    order found (patch order breaks ties). edges: (a, b, a's port fraction, b's port fraction)
    between neighbour columns."""
    def ranks():
        return {v: k for layer in layers for k, v in enumerate(layer)}

    def crossed():
        r, n = ranks(), 0
        for c in range(len(layers) - 1):
            es = [(r[a] + fa, r[b] + fb) for a, b, fa, fb in edges if a in layer_of[c]]
            n += sum((p[0] - q[0]) * (p[1] - q[1]) < 0 for k, p in enumerate(es) for q in es[k + 1:])
        return n

    layer_of = [set(layer) for layer in layers]
    best, fewest = [list(layer) for layer in layers], crossed()
    for sweep in range(SWEEPS):
        down = sweep % 2 == 0
        for c in (range(1, len(layers)) if down else range(len(layers) - 2, -1, -1)):
            r = ranks()
            near = {v: [] for v in layers[c]}
            for a, b, fa, fb in edges:
                if down and b in near:
                    near[b].append(r[a] + fa)
                elif not down and a in near:
                    near[a].append(r[b] + fb)
            key = {v: sum(near[v]) / len(near[v]) if near[v] else r[v] for v in layers[c]}
            layers[c].sort(key=lambda v: key[v])            # stable: ties keep their order
        n = crossed()
        if n < fewest:
            best, fewest = [list(layer) for layer in layers], n
    return best


def _spread(layer, want, weight, height):
    """The tops of one column's boxes (in its order, gap_y apart at least) nearest where they want
    to be (least squares, each wish weighted): boxes that want the same place fan out above and
    below it, so what they're wired to stays in their middle (#635), rather than all going down
    from it. Pool adjacent violators: with each box's top less the column's heights above it, the
    gaps are an order to keep, and a run of boxes that breaks it moves as one, to its mean."""
    above, offset = [], 0.0
    for v in layer:
        above.append(offset)
        offset += height(v) + BOX["gap_y"]
    blocks = []                                         # [mean, weight, count]
    for k, v in enumerate(layer):
        blocks.append([want[v] - above[k], weight[v], 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            m2, w2, n2 = blocks.pop()
            m1, w1, n1 = blocks[-1]
            blocks[-1] = [(m1 * w1 + m2 * w2) / (w1 + w2), w1 + w2, n1 + n2]
    tops, k = {}, 0
    for m, _, n in blocks:
        for v in layer[k:k + n]:
            tops[v] = m + above[k]
            k += 1
    return tops


def _settle(layers, edges, height):
    """{node: top} in one band: each column stacked in its order with gap_y between, every box
    pulled towards the port heights of the boxes it's wired to (straighter, shorter wires), a
    column's boxes that want the same place fanned out above and below it (_spread).
    edges: (a, b, a's port y, b's port y)."""
    top = {}
    for layer in layers:
        y = 0.0
        for v in layer:
            top[v] = y
            y += height(v) + BOX["gap_y"]
    for sweep in range(SETTLES):
        down = sweep % 2 == 0
        for c in (range(1, len(layers)) if down else range(len(layers) - 2, -1, -1)):
            want = {v: [] for v in layers[c]}
            for a, b, ya, yb in edges:
                if down and b in want:
                    want[b].append(top[a] + ya - yb)
                elif not down and a in want:
                    want[a].append(top[b] + yb - ya)
            wish = {v: sum(want[v]) / len(want[v]) if want[v] else top[v] for v in layers[c]}
            # a box nothing pulls on this sweep stays put unless the boxes round it push it
            top.update(_spread(layers[c], wish, {v: len(want[v]) or 1e-3 for v in layers[c]}, height))
    low = min(top.values())
    return {v: y - low for v, y in top.items()}


def layout(boxes, wires, groups=()):
    """{box id: [x, y]} for every box (describe()'s boxes, with their "category", and wires; see the
    layout notes in the module docstring). groups: each Group's members (ids), which share a band."""
    ids = [b["id"] for b in boxes]
    by_id = {b["id"]: b for b in boxes}
    inside = [w for w in wires if w["from"][0] in by_id and w["to"][0] in by_id]
    joined = [(w["from"][0], w["to"][0]) for w in inside]           # what makes a band
    links = [(w["from"][0], w["to"][0]) for w in inside if not w.get("feedback")]   # what orders columns
    tethers = _tethers(ids, joined, groups)
    joined += tethers
    links += tethers

    def size(v):                                        # a box's height; a spanning wire's point: a row
        return box_height(by_id[v]) if v in by_id else BOX["row"]

    into = {i: [] for i in ids}
    for a, b in links:
        into[b].append(a)
    feeds = {a for a, _ in links}
    tethered = {b for _, b in tethers}
    sinks = {i for i in ids if by_id[i].get("category") == "Outputs" and i not in feeds and i not in tethered}
    wired = {i for link in joined for i in link}
    bands = [band for band in _bands(ids, joined) if band[0] in wired]
    loose = [i for i in ids if i not in wired]
    ports = {}                                          # (a, b) -> [(out port, in port)]
    for w in wires:
        if (w["from"][0], w["to"][0]) in set(links):
            ports.setdefault((w["from"][0], w["to"][0]), []).append((w["from"][1], w["to"][1]))
    for link in tethers:                                # first output row to the top row: level
        ports.setdefault(link, []).append((None, None))
    out, top = {}, BOX["pad"]
    for band in bands + ([loose] if loose else []):
        col = _columns(band, into, sinks, tethers) if band is not loose else {i: n for n, i in enumerate(loose)}
        layers = [[] for _ in range(max(col.values()) + 1)]
        for i in band:
            layers[col[i]].append(i)
        ranked, placed = [], []                         # edges between neighbour columns
        for (a, b), pairs in (ports.items() if band is not loose else ()):
            if a not in col or col[b] <= col[a]:
                continue
            for po, pi in pairs:
                ya, yb = _port_y(by_id[a], po, "out"), _port_y(by_id[b], pi, "in")
                chain = [a] + [("~", a, po, b, pi, c) for c in range(col[a] + 1, col[b])] + [b]
                for c, v in zip(range(col[a] + 1, col[b]), chain[1:-1]):
                    layers[c].append(v)
                for u, v in zip(chain, chain[1:]):
                    yu = ya if u == a else BOX["row"] / 2
                    yv = yb if v == b else BOX["row"] / 2
                    ranked.append((u, v, yu / size(u), yv / size(v)))
                    placed.append((u, v, yu, yv))
        layers = _order(layers, ranked)
        tops = _settle(layers, placed, size)
        for i in band:
            out[i] = [BOX["pad"] + col[i] * (BOX["width"] + BOX["gap_x"]), top + tops[i]]
        top += max(tops[v] + size(v) for v in tops) + 2 * BOX["gap_y"]
    return out


def _tethers(ids, joined, groups):
    """Links that keep each Group's members with no wires near the rest (MagicLumenSynth#671: an
    NDI PTZ Group's PTZ head, which has no picture ports): from the Group's first wired member to
    each of them, laid out like a wire but never drawn. A Group none of whose members are wired
    keeps its members together in a band of their own."""
    present, wired = set(ids), {i for link in joined for i in link}
    out = []
    for members in groups:
        here = [m for m in members if m in present]
        anchor = next((m for m in here if m in wired), None)
        if anchor is None:
            out += [(here[0], m) for m in here[1:]]
        else:
            out += [(anchor, m) for m in here if m not in wired]
    return out


def places(boxes, wires, groups=()):
    """Where each box is drawn, in `boxes`' order: its own position, or for a box without one the
    layout's place among the boxes without one, below every placed box (only Tidy moves a box
    that has a position). groups: each Group's members (layout's)."""
    by_id = {b["id"]: b for b in boxes}
    beside = _beside_placed(by_id, wires, groups)
    unplaced = [b for b in boxes if b["position"] is None and b["id"] not in beside]
    laid = layout(unplaced, wires, groups)
    placed = [b for b in boxes if b["position"] is not None]
    below = max((b["position"][1] + box_height(b) + BOX["gap_y"] for b in placed), default=BOX["pad"])
    shift = below - BOX["pad"] if placed else 0
    return [list(b["position"]) if b["position"] is not None else beside[b["id"]] if b["id"] in beside
            else [laid[b["id"]][0], laid[b["id"]][1] + shift] for b in boxes]


def _beside_placed(by_id, wires, groups):
    """{id: [x, y]} for each Group member with no position and no wires whose Group has members
    with positions (MagicLumenSynth#671): just below those members, at their left, stacked, so it
    is drawn with its Group rather than below every placed box."""
    wired = {w[end][0] for w in wires for end in ("from", "to")}
    out = {}
    for members in groups:
        here = [by_id[m] for m in members if m in by_id]
        placed = [b for b in here if b["position"] is not None]
        if not placed:
            continue
        x = min(b["position"][0] for b in placed)
        y = max(b["position"][1] + box_height(b) for b in placed) + BOX["gap_y"]
        for b in here:
            if b["position"] is None and b["id"] not in wired:
                out[b["id"]] = [x, y]
                y += box_height(b) + BOX["gap_y"]
    return out


def waiting(shown, group):
    """describe()'s Group `group`'s held sources that no wire carries into it."""
    members = set(group["members"])
    wired = {tuple(w["from"]) for w in shown["wires"] if w["to"][0] in members}
    return [h for h in group.get("held", []) if tuple(h["from"]) not in wired]


def top_level(shown):
    """describe()'s boxes and wires as the top level of the graph shows them: each Group one box
    (its Group ports its inputs and outputs, no fields), its members hidden, and a wire crossing
    its edge joining its Group port; wires inside a Group left out. A held source that no wire
    carries into its Group (waiting) is an input of that box too, "instance.output", with a wire."""
    port_of = {}                                    # (member, port, side) -> (group, Group port)
    for g in shown["groups"]:
        for p in g["inputs"] + g["outputs"]:
            port_of[(p["port"][0], p["port"][1], p["dir"])] = (g["id"], p["id"])
    inside = {m: g["id"] for g in shown["groups"] for m in g["members"]}
    boxes = [b for b in shown["instances"] if b["id"] not in inside]
    rows = {g["id"]: waiting(shown, g) for g in shown["groups"]}
    boxes += [{"id": g["id"], "outputs": g["outputs"], "fields": [], "category": None, "position": g["position"],
               "inputs": g["inputs"] + [{"id": ".".join(h["from"]), "kind": h["kind"]} for h in rows[g["id"]]]}
              for g in shown["groups"]]
    wires = []
    for w in shown["wires"]:
        src, dst = tuple(w["from"]), tuple(w["to"])
        if src[0] in inside and dst[0] in inside and inside[src[0]] == inside[dst[0]]:
            continue
        if src[0] in inside:
            src = port_of.get((*src, "out"))
        if dst[0] in inside:
            dst = port_of.get((*dst, "in"))
        if src and dst:
            wires.append({**w, "from": list(src), "to": list(dst)})
    for gid, waits in rows.items():
        for h in waits:
            iid, output = h["from"]
            src = port_of.get((iid, output, "out")) if iid in inside else (iid, output)
            if src:
                wires.append({"from": list(src), "to": [gid, f"{iid}.{output}"], "kind": h["kind"],
                              "feedback": _reaches(wires, gid, src[0])})
    return boxes, wires


def _reaches(wires, start, goal):
    """Whether the wires (not the feedback ones) lead from box `start` to box `goal`."""
    seen, todo = set(), [start]
    while todo:
        i = todo.pop()
        if i == goal:
            return True
        if i not in seen:
            seen.add(i)
            todo += [w["to"][0] for w in wires if w["from"][0] == i and not w.get("feedback")]
    return False


def tidy(host):
    """Tidy: lay out every box (layout) as one live edit of place ops, one step of the node
    graph's history (Undo Tidy puts every box back, graph_history.py): the top level with each
    Group as one box (top_level), and each Group's inside on its own. Returns {box id: its new
    position}, a Group's too."""
    laid = {}

    def build(patch):
        shown = describe(host)
        boxes, wires = top_level(shown)
        laid.update(layout(boxes, wires))
        for g in shown["groups"]:
            members = set(g["members"])
            laid.update(layout([b for b in shown["instances"] if b["id"] in members],
                               [w for w in shown["wires"] if w["from"][0] in members and w["to"][0] in members],
                               [g["members"]]))
        return [{"op": "place", "id": i, "position": p} for i, p in laid.items()]
    host.edit(build, label="Tidy")
    return laid


# ------------------------------------------------------------ Copy, Paste and Duplicate (#242)
DUPLICATE_OFFSET = (40, 40)         # where Duplicate puts the copies: right and down of the boxes


def _clip(host, ids):
    """looks.cut of the boxes `ids`, each with its position: where the graph draws it (host held still:
    Host.read)."""
    clip = looks.cut(host.patch(), ids)
    drawn = {b["id"]: b["place"] for b in describe(host)["instances"]}
    for inst in clip["instances"]:
        inst["position"] = [round(v) for v in drawn[inst["id"]]]
    return clip


def copy_text(host, ids):
    """Copy: the boxes `ids` as the clipboard's text (looks.clipboard_text), positions included.
    Raises ManifestError for none, or one the patch hasn't."""
    return host.read(lambda: looks.clipboard_text(_clip(host, ids)))


def _paste(host, clip, at, offset, inputs, label, group=None):
    """Paste `clip` (a looks.cut, or a function that gives one: read with the patch held still) as
    one live edit; the pasted boxes' ids."""
    _check_at(at)
    ids = []

    def build(patch):
        batch, new = looks.paste_edits(patch, clip() if callable(clip) else clip, at=at, offset=offset,
                                       inputs=inputs, group=group)
        ids.extend(new)
        # an input from an instance of this patch without that output (another patch's, same id) is left out
        outputs = {iid: {p.id for p in inst.manifest.outputs} for iid, inst in host.graph.instances.items()}
        for e in batch:
            if e["op"] == groups_module.GROUP and groups_module.HELD in e:      # a Group's held ones too
                e[groups_module.HELD] = [s for s in e[groups_module.HELD]
                                         if s[0] not in outputs or s[1] in outputs[s[0]]]
        batch = [e for e in batch if not (e["op"] == "add_wire" and e["from"][0] in outputs
                                          and e["from"][1] not in outputs[e["from"][0]])]
        return pins(host) + batch
    host.edit(build, label=label)       # one live edit: one undo step (#247)
    return ids


def pins(host):
    """A box given a position (a paste's copies, a box added at a click, one moved) would move the
    boxes without one below it (places): the edits that pin those where they are drawn, for the
    same batch (so they keep those positions from now on, as if moved). Each is marked "pin", so
    the batch's Undo label leaves them out (graph_history.label)."""
    return [{"op": "place", "id": b["id"], "position": [round(v) for v in b["place"]], "pin": True}
            for b in describe(host)["instances"] if b["position"] is None]


def positions(edits):
    """Whether a batch of live edits gives a box a position: an instance added with one, or a box
    placed (#436); pins(host) then goes before it."""
    return any(isinstance(e, dict) and (
        (e.get("op") in ("add_instance", "insert_instance") and isinstance(e.get("instance"), dict)
         and e["instance"].get("position") is not None)
        or (e.get("op") == "place" and e.get("position") is not None)) for e in edits)


def _check_at(at):
    if at is not None and not looks._point(list(at) if isinstance(at, (list, tuple)) else at):
        raise ManifestError(f"paste at [x, y], not {at!r}")


def paste(host, text, at=None, inputs=False, group=None):
    """Paste the clipboard's `text` (copy_text's, from this patch or another) as one live edit:
    its top-left box at `at` ([x, y], or where it was copied from); inputs: its wires in from
    outside too (Ctrl+Shift+V); group: a Group the copies join (pasted inside it while it's open).
    Returns the pasted boxes' ids. Raises ManifestError for text that
    isn't boxes to paste, or that the patch can't take; nothing changes then."""
    clip = looks.read_clipboard(text)
    if group_library.clipboard_clip(clip) is not None:      # a Group file's text (Export Group's)
        return place_group(host, clip, at=at, label="Paste")
    return _paste(host, clip, at, (0, 0), inputs, "Paste with inputs" if inputs else "Paste", group)


def duplicate(host, ids, group=None):
    """Duplicate the boxes `ids` in place, DUPLICATE_OFFSET from them, as one live edit (group: a
    Group the copies join). Returns the copies' ids."""
    return _paste(host, lambda: _clip(host, ids), None, DUPLICATE_OFFSET, False, "Duplicate", group)


# ---------------------------------------------------------------- the Group library (#244)
def save_group(host, gid, name, description="", replace=False):
    """Save Group `gid` to the Group library (group_library.py) as `name`, its boxes where the
    graph draws them, and mark it as from there: one live edit, one undo step (the file stays when
    it is undone). Returns {"name", "revision"}. Raises GroupExists for a name taken (unless
    replace), ManifestError for an id that isn't a Group's, ValueError or OSError."""
    def read():
        g = groups_module.find(host.patch(), gid)
        if g is None:
            raise ManifestError(f"no Group {gid!r} in the patch")
        return g, group_library.from_clip(_clip(host, [g["id"]]), name, description)
    g, doc = host.read(read)
    kept = host.group_library.save(name, doc, replace=replace)
    host.apply_edits([group_library.mark(g["id"], kept["name"], kept["revision"])],
                     label=f"Save {g.get('name') or g['id']} to the Group library")
    return kept


def place_group(host, group, at=None, on=None, into=None, label=None):
    """Place a Group from the library (`group`: its name) or a Group file's dict as one live edit:
    at [x, y], onto the wire into `on` ([instance, input]) or feeding `into`. Returns the new ids,
    the Group's last. Raises ValueError (ManifestError included): nothing changes then."""
    name = group if isinstance(group, str) else None
    doc = host.group_library.read(group) if name is not None else group
    _check_at(at)
    shown = name or (doc.get("name") if isinstance(doc, dict) else None) or "Group"
    ids = []

    def build(patch):
        batch, new = group_library.place_edits(patch, doc, name=name, at=at, on=on, into=into)
        ids.extend(new)
        return pins(host) + batch
    host.edit(build, label=label or f"Add {shown}")
    return ids
