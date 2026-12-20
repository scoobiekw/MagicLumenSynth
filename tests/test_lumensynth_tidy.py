"""Tidy (#131): node_graph.layout places the node graph's boxes, wires left to right, fewest
crossings, then shortest wires. These check its properties on describe()-shaped graphs, not
coordinates, so tuning the spacing never breaks them."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth.node_graph import BOX  # noqa: E402


def box(iid, inputs=("picture",), outputs=("picture",), category="Process", fields=()):
    return {"id": iid, "position": None, "category": category,
            "inputs": [{"id": p} for p in inputs], "outputs": [{"id": p} for p in outputs],
            "fields": [{"id": p} for p in fields]}


def source(iid, outputs=("picture",)):
    return box(iid, inputs=(), outputs=outputs, category="Sources")


def output(iid):
    return box(iid, outputs=("picture",), category="Outputs")


def wire(src, dst, out="picture", inp="picture", feedback=False):
    return {"from": [src, out], "to": [dst, inp], "feedback": feedback}


def rect(boxes, places, iid):
    b = next(b for b in boxes if b["id"] == iid)
    x, y = places[iid]
    return x, y, x + BOX["width"], y + node_graph.box_height(b)


FIRST_PORT = BOX["head"] + BOX["thumb"] + BOX["ports"] + BOX["row"] / 2   # the first port row's centre


def port(boxes, places, iid, pid, side):
    """Where a port is: inputs then field ports down the left edge, outputs down the right."""
    b = next(b for b in boxes if b["id"] == iid)
    rows = b["outputs"] if side == "out" else b["inputs"] + b["fields"]
    x, y = places[iid]
    n = [p["id"] for p in rows].index(pid)
    return (x + BOX["width"] if side == "out" else x), y + FIRST_PORT + n * BOX["row"]


def crossings(boxes, places, wires):
    """How many pairs of (straight, forward) wires cross: their order flips across the stretch
    both of them span."""
    lines = []
    for w in wires:
        if not w.get("feedback"):
            lines.append((port(boxes, places, *w["from"], "out"), port(boxes, places, *w["to"], "in")))
    def y_at(line, x):
        (x0, y0), (x1, y1) = line
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    n = 0
    for i, a in enumerate(lines):
        for b in lines[i + 1:]:
            lo, hi = max(a[0][0], b[0][0]), min(a[1][0], b[1][0])
            if hi <= lo:
                continue
            d0, d1 = y_at(a, lo) - y_at(b, lo), y_at(a, hi) - y_at(b, hi)
            n += d0 * d1 < 0
    return n


def overlaps(boxes, places):
    ids = [b["id"] for b in boxes]
    out = []
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            ax0, ay0, ax1, ay1 = rect(boxes, places, a)
            bx0, by0, bx1, by1 = rect(boxes, places, b)
            if ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1:
                out.append((a, b))
    return out


def test_a_chain_runs_left_to_right_without_overlaps():
    boxes = [output("out"), box("fx"), source("cam")]          # patch order isn't flow order
    wires = [wire("cam", "fx"), wire("fx", "out")]
    places = node_graph.layout(boxes, wires)
    assert places["cam"][0] < places["fx"][0] < places["out"][0]
    assert overlaps(boxes, places) == []


def test_sinks_line_up_in_the_last_column():
    boxes = [source("cam"), box("fx"), box("grade"), output("out"), output("viewer")]
    wires = [wire("cam", "fx"), wire("fx", "grade"), wire("grade", "out"), wire("cam", "viewer")]
    places = node_graph.layout(boxes, wires)
    assert places["viewer"][0] == places["out"][0] > places["grade"][0]


def test_an_output_wired_onward_is_laid_out_like_any_other_box():
    boxes = [source("cam"), output("send"), box("fx"), output("out")]
    wires = [wire("cam", "send"), wire("send", "fx"), wire("fx", "out")]
    places = node_graph.layout(boxes, wires)
    assert places["cam"][0] < places["send"][0] < places["fx"][0] < places["out"][0]


def test_a_box_sits_next_to_its_leftmost_consumer():
    boxes = [source("cam"), box("a"), box("b"), box("c"), source("still"),
             box("mixer", inputs=("a", "b")), output("out")]
    wires = [wire("cam", "a"), wire("a", "b"), wire("b", "c"), wire("c", "mixer", inp="a"),
             wire("still", "mixer", inp="b"), wire("mixer", "out")]
    places = node_graph.layout(boxes, wires)
    column = BOX["width"] + BOX["gap_x"]
    assert places["mixer"][0] - places["still"][0] == column       # not out in the sources' column
    assert places["cam"][0] < places["still"][0]


def test_only_a_feedback_wire_runs_backwards():
    boxes = [source("cam"), box("mix", inputs=("a", "b")), box("trail"), output("out")]
    wires = [wire("cam", "mix", inp="a"), wire("mix", "trail"), wire("trail", "mix", inp="b", feedback=True),
             wire("trail", "out")]
    places = node_graph.layout(boxes, wires)
    for w in wires:
        forwards = places[w["from"][0]][0] < places[w["to"][0]][0]
        assert forwards != w["feedback"], w


def test_each_chain_has_its_own_band_and_wireless_boxes_come_last():
    boxes = [source("loose"), source("cam"), output("out"), source("pat"), output("send"), box("lonely")]
    wires = [wire("cam", "out"), wire("pat", "send")]
    places = node_graph.layout(boxes, wires)
    bottom = lambda i: rect(boxes, places, i)[3]          # noqa: E731
    assert max(bottom("cam"), bottom("out")) < min(places["pat"][1], places["send"][1])
    assert max(bottom("pat"), bottom("send")) < min(places["loose"][1], places["lonely"][1])
    assert places["loose"][1] == places["lonely"][1]     # the last band: side by side
    assert overlaps(boxes, places) == []


def test_a_groups_member_with_no_wires_sits_beside_its_groups_first_wired_member():
    # MagicLumenSynth#671: an NDI PTZ Group's PTZ head has no picture ports, so no wires; it is
    # laid out next to the Group's NDI In, not in the last band below every other chain, nor (as
    # an Output nothing is wired from) in its band's last column
    boxes = [source("ndi"), box("geo"), box("mix"), output("out"), box("head", inputs=(), outputs=(), category="Outputs"),
             source("cam"), output("send"), box("lonely")]
    wires = [wire("ndi", "geo"), wire("geo", "mix"), wire("mix", "out"), wire("cam", "send")]
    places = node_graph.layout(boxes, wires, [["ndi", "geo", "head"]])
    bottom = lambda i: rect(boxes, places, i)[3]          # noqa: E731
    assert max(bottom(i) for i in ("ndi", "geo", "mix", "out", "head")) < min(places["cam"][1], places["send"][1])
    assert places["head"][0] == places["ndi"][0] + BOX["width"] + BOX["gap_x"] < places["out"][0]
    assert abs(places["head"][1] - places["ndi"][1]) <= node_graph.box_height(boxes[0]) + BOX["gap_y"]
    assert bottom("send") < places["lonely"][1]           # a box in no Group: still the last band
    assert overlaps(boxes, places) == []
    plain = node_graph.layout(boxes, wires)
    assert plain["head"][1] == plain["lonely"][1]         # no Groups given: the last band, as before


def test_a_tethered_member_lets_its_anchor_move_towards_what_it_feeds():
    # the head isn't a consumer of its anchor: a source still sits just before its consumer
    boxes = [source("cam"), box("a"), box("b"), box("mix"), output("out"), box("head", inputs=(), outputs=())]
    wires = [wire("cam", "mix"), wire("a", "b"), wire("b", "mix"), wire("mix", "out")]
    grouped = node_graph.layout(boxes, wires, [["cam", "head"]])
    plain = node_graph.layout(boxes, wires)
    assert grouped["cam"][0] == plain["cam"][0] == plain["mix"][0] - BOX["width"] - BOX["gap_x"]
    assert grouped["head"][0] == grouped["cam"][0] + BOX["width"] + BOX["gap_x"]
    assert overlaps(boxes, grouped) == []


def test_a_member_with_no_wires_goes_below_its_groups_placed_members():
    # MagicLumenSynth#671: its Group's other members have positions (moved, or pinned by a paste)
    boxes = [dict(source("ndi"), position=[100, 2000]), dict(box("geo"), position=[400, 2000]),
             box("head", inputs=(), outputs=()), source("cam"), output("out"), dict(box("far"), position=[0, 9000])]
    wires = [wire("ndi", "geo"), wire("cam", "out")]
    at = dict(zip([b["id"] for b in boxes], node_graph.places(boxes, wires, [["ndi", "geo", "head"]])))
    assert at["head"][0] == 100
    assert 2000 + node_graph.box_height(boxes[0]) < at["head"][1] < 2000 + 2 * node_graph.box_height(boxes[0]) + BOX["gap_y"]
    assert at["cam"][1] > 9000                            # the rest: below every placed box, as before


def test_a_group_with_no_wires_is_a_band_of_its_own():
    boxes = [box("a", inputs=(), outputs=()), source("cam"), output("out"), box("b", inputs=(), outputs=()),
             box("lonely")]
    places = node_graph.layout(boxes, [wire("cam", "out")], [["a", "b"]])
    assert places["a"][1] == places["b"][1] < places["cam"][1]     # side by side, in a band of their own
    assert places["lonely"][1] > max(places["a"][1], places["b"][1])
    assert overlaps(boxes, places) == []


def test_a_mixers_input_a_source_sits_above_its_input_b_source():
    boxes = [source("for_b"), source("for_a"), box("mixer", inputs=("a", "b")), output("out")]
    wires = [wire("for_b", "mixer", inp="b"), wire("for_a", "mixer", inp="a"), wire("mixer", "out")]
    places = node_graph.layout(boxes, wires)
    assert places["for_a"][1] < places["for_b"][1]
    assert crossings(boxes, places, wires) == 0


def test_two_chains_wired_across_each_other_are_uncrossed():
    boxes = [source("s1"), source("s2"), box("fx1"), box("fx2"),
             box("mixer", inputs=("a", "b")), output("out")]
    wires = [wire("s1", "fx2"), wire("s2", "fx1"), wire("fx1", "mixer", inp="a"),
             wire("fx2", "mixer", inp="b"), wire("mixer", "out")]
    places = node_graph.layout(boxes, wires)
    assert crossings(boxes, places, wires) == 0


def test_a_straight_chains_wires_run_level():
    boxes = [source("cam"), box("fx"), box("grade"), output("out")]
    wires = [wire("cam", "fx"), wire("fx", "grade"), wire("grade", "out")]
    places = node_graph.layout(boxes, wires)
    for w in wires:
        assert port(boxes, places, *w["from"], "out")[1] == port(boxes, places, *w["to"], "in")[1]


def test_the_same_graph_always_lays_out_the_same():
    boxes = [source("s1"), source("s2"), box("fx1"), box("fx2"), box("mixer", inputs=("a", "b")), output("out")]
    wires = [wire("s1", "fx2"), wire("s2", "fx1"), wire("fx1", "mixer", inp="a"),
             wire("fx2", "mixer", inp="b"), wire("mixer", "out")]
    assert node_graph.layout(boxes, wires) == node_graph.layout(boxes, wires)


def test_the_starter_rig_lays_out_with_no_crossings_or_overlaps():
    ctx = standalone_context(330)
    try:
        with Host((96, 64), ctx=ctx) as host:
            host.load_patch(rig.starter())
            g = node_graph.describe(host)
    finally:
        ctx.release()
    assert all(b["position"] is None for b in g["instances"])         # the rig saves none
    places = node_graph.layout(g["instances"], g["wires"])
    assert overlaps(g["instances"], places) == []
    assert crossings(g["instances"], places, g["wires"]) == 0
    for w in g["wires"]:
        if not w["feedback"]:
            assert places[w["from"][0]][0] < places[w["to"][0]][0], w
    fed, wired = {w["from"][0] for w in g["wires"]}, {w["to"][0] for w in g["wires"]}
    sinks = [b["id"] for b in g["instances"]                   # a Viewer following the last Preview
             if b["category"] == "Outputs" and b["id"] in wired and b["id"] not in fed]   # has no wire
    assert sinks and {places[i][0] for i in sinks} == {max(x for x, _ in places.values())}


def test_a_box_joined_only_by_a_feedback_wire_stays_in_its_chains_band():
    boxes = [source("cam"), box("mix", inputs=("a", "b")), output("out"), box("echo", inputs=())]
    wires = [wire("cam", "mix", inp="a"), wire("mix", "out"),
             wire("echo", "mix", inp="b", feedback=True)]          # echo's only wire
    places = node_graph.layout(boxes, wires)
    chain = max(rect(boxes, places, i)[3] for i in ("cam", "mix", "out"))
    assert places["echo"][1] < chain + BOX["gap_y"]                 # in the chain's band, not below it
    assert overlaps(boxes, places) == []


def test_many_sources_fan_out_above_and_below_the_box_they_feed():
    # #635: a Matrix fed by 20 sources sat at the top of their column, all 20 hung below it, so a
    # big patch ran far down past what it feeds; they now fan out above and below it, which sits
    # in their middle.
    n = 20
    inputs = tuple(f"in{k}" for k in range(n))
    boxes = [source(f"s{k}") for k in range(n)] + [box("m", inputs=inputs), output("out")]
    wires = [wire(f"s{k}", "m", inp=f"in{k}") for k in range(n)] + [wire("m", "out")]
    places = node_graph.layout(boxes, wires)
    assert not overlaps(boxes, places)
    _, top, _, bottom = rect(boxes, places, "m")
    above = sum(rect(boxes, places, f"s{k}")[3] <= top for k in range(n))
    below = sum(rect(boxes, places, f"s{k}")[1] >= bottom for k in range(n))
    assert above >= n // 4 and below >= n // 4, (above, below)
    first, last = rect(boxes, places, "s0")[1], rect(boxes, places, f"s{n - 1}")[3]
    middle = (top + bottom) / 2
    assert abs(middle - (first + last) / 2) < (last - first) / 8, (middle, first, last)
