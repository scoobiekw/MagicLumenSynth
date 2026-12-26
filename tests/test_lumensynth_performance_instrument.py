"""The performance instrument patch (scoobiekw/MagicLumenSynth#533, docs/performance-instrument.md):
inputs conditioned once, a Source matrix routing them, clips and generators to the sides' fixed
slots (#548), two sides as two copies of one Group design, a crossfader, a logo, the composition
and a mirror stage. Checked by its file (the sides are one design) and through the
headless Host (every side Control answers at /lumensynth/<group>/..., and the crossfader held in
Difference is a look of its own)."""
import os
import re
import sys
import zlib

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import matrix  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import on_air  # noqa: E402
from lumensynth import routers  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402

NAME = "Performance instrument: two sides, a crossfader and mirrors"
SIDES = ("side_a", "side_b")
INPUT_GROUPS = ("uvc1", "uvc2", "ndi_ptz", "ndi_phone", "ndi_guest")    # the Source matrix's inputs 1..5
SLOTS = ("Cam 1", "Cam 2", "PTZ", "Deck 1", "Deck 2", "Clip", "FX")      # its outputs 1..7: the sides' inputs 1..7
PICKED = {**{n: f"output{n}" for n in range(1, 8)}, 8: "output9"}        # a picker's input: the output it plays (8: Aux)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def no_senders(system, name):
    raise Unavailable("the tests send nothing")


def no_devices(system, name, options, receives):
    raise LookupError(f"no {system} source in the tests")


def host(ctx, size=(96, 54)):
    return Host(size, ctx=ctx, senders=no_senders, receivers=no_devices)


def groups(patch):
    return {g["id"]: g for g in patch["groups"]}


def unprefixed(value, side):
    """`value` (any part of the patch) with the side's id prefix taken off its ids, so side A's and
    side B's parts can be compared."""
    if isinstance(value, str):
        return re.sub(rf"^{side}_", "", value)
    if isinstance(value, list):
        return [unprefixed(v, side) for v in value]
    if isinstance(value, dict):
        return {k: unprefixed(v, side) for k, v in value.items()}
    return value


def test_the_two_sides_are_copies_of_one_group_design():
    """The same members (modules and settings), wires and Controls, but for each side's own
    starting sources and names, so a side's design is changed once and copied."""
    patch = bundled.read(NAME)
    by_id = {i["id"]: i for i in patch["instances"]}
    shapes = []
    for side in SIDES:
        g = groups(patch)[side]
        members = []
        for iid in g["members"] + [f"{side}_src1", f"{side}_src2"]:      # and its source pickers, outside it
            inst = dict(by_id[iid], name=None)
            inst["params"] = {k: v for k, v in inst.get("params", {}).items() if k != "program"}  # its own sources
            members.append(unprefixed(inst, side))
        inside = set(g["members"]) | {f"{side}_src1", f"{side}_src2"}
        wires = sorted((unprefixed(w["from"], side), unprefixed(w["to"], side)) for w in patch["wires"]
                       if w["to"][0] in inside)       # into the side: what leaves it goes to different places
        shapes.append((members, wires, unprefixed(g["ports"], side), unprefixed(g["controls"], side)))
    assert shapes[0] == shapes[1]


def test_the_input_groups_are_copies_of_one_design_but_for_their_source():
    """UVC Camera 1 and 2, NDI PTZ, NDI Phone and NDI Guest: source, colour and geometry (no Bus
    router of standby clips: the Source matrix reaches the clips), alike but for the source module (Camera In, NDI In) and NDI PTZ, whose head has the camera's
    own controls in place of its Geometry's X, Y and Zoom, and alone play its Source panel."""
    patch = bundled.read(NAME)
    by_id = {i["id"]: i for i in patch["instances"]}
    shapes = []
    for gid in INPUT_GROUPS:
        g = groups(patch)[gid]
        members = [unprefixed(dict(by_id[m], name=None, params=None, performance=None), gid) for m in g["members"]
                   if by_id[m]["module"] not in ("camera_in", "ndi_in") and m != f"{gid}_head"]
        controls = [unprefixed(dict(c), gid) for c in g["controls"] if c["param"][0] != f"{gid}_head"
                    and c["param"][1] not in ("position_x", "position_y", "scale")]
        assert len(g["controls"]) - len(controls) == (12 if gid == "ndi_ptz" else 3)
        shapes.append((members, unprefixed(g["ports"], gid), controls))
        assert [by_id[m]["module"] for m in g["members"]][0] == ("camera_in" if gid.startswith("uvc") else "ndi_in")
    assert all(shape == shapes[0] for shape in shapes)
    head = {c["id"]: c["param"] for c in groups(patch)["ndi_ptz"]["controls"] if c["param"][0] == "ndi_ptz_head"}
    assert {k: p for k, (_, p) in head.items()} == {
        "pan": "pan", "tilt": "tilt", "ptz_zoom": "zoom", "focus_mode": "focus_mode", "focus": "focus",
        "exposure_mode": "exposure", "iris": "iris", "shutter": "shutter",
        "gain": "gain", "max_speed": "max_speed", "preset": "preset", "recall": "recall"}


def test_the_ptz_inputs_nest_page_plays_the_camera_only(ctx):
    """Its colour and geometry stay on its Setup page; the other cameras' Source panels keep theirs."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        plays = {gid: [c["param"] for c in groups(h.patch())[gid]["controls"]        # its Controls marked for performance
                       if c["param"][1] in h.performance_marked(c["param"][0])] for gid in ("ndi_ptz", "uvc1")}
        assert {iid for iid, _ in plays["ndi_ptz"]} == {"ndi_ptz_head"}
        assert {iid for iid, _ in plays["uvc1"]} == {"uvc1_color", "uvc1_geo"}
        head = h.graph.instances["ndi_ptz_head"]
        played = [(pid, (head, head.manifest.parameter(pid))) for _, pid in plays["ndi_ptz"]]
        faders, pads = touchosc_export.nest_items(played)
        assert {f[0] for f in faders} == {"zoom", "focus", "iris", "shutter", "gain", "max_speed"}
        assert [(a[0], b[0]) for a, b in pads] == [("pan", "tilt")]


def test_an_input_group_feeds_its_source_straight_into_its_colour():
    """The clips submixer is gone: no input Group switches its source for standby clips, since the
    Source matrix routes any clip into a camera's slot; Clip 1-5 stay its inputs 6-10."""
    patch = bundled.read(NAME)
    by_id = {i["id"]: i for i in patch["instances"]}
    for gid in INPUT_GROUPS:
        g = groups(patch)[gid]
        assert [by_id[m]["module"] for m in g["members"] if m != f"{gid}_head"][1:] == ["color", "geometry"]
        assert not any(c["id"] in ("program", "preview", "take") for c in g["controls"])
        source = g["members"][0]
        assert {"from": [source, "picture"], "to": [f"{gid}_color", "picture"]} in patch["wires"]


def test_the_ptz_head_is_drawn_beside_the_rest_of_its_group(ctx):
    """MagicLumenSynth#671: the NDI PTZ Group's head (a PTZ: no picture ports, so no wires) is laid
    out with its Group's other members, so opening the Group shows it with them, not far below."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        shown = node_graph.describe(h)
    by_id = {b["id"]: b for b in shown["instances"]}
    head = by_id["ndi_ptz_head"]
    assert head["group"] == "ndi_ptz" and head["position"] is None
    members = next(g for g in shown["groups"] if g["id"] == "ndi_ptz")["members"]
    rest = [by_id[m] for m in members if m != "ndi_ptz_head"]
    lowest = max(b["place"][1] + node_graph.box_height(b) for b in rest)
    assert head["place"][1] <= lowest + 2 * node_graph.BOX["gap_y"]
    assert min(b["place"][0] for b in rest) <= head["place"][0] <= max(b["place"][0] for b in rest)
    others = [b for b in shown["instances"] if b["group"] != "ndi_ptz" and b["position"] is None]
    assert any(b["place"][1] > head["place"][1] for b in others)    # not in the last band, below everything


def test_the_source_matrix_routes_every_source_to_the_sides_fixed_slots():
    """#548: the input Groups (after their colour and geometry), five clips and the generators are
    the Source matrix's inputs 1-25; the sides' pictures, the composition, the mirrors and the FX
    return re-enter after them. Its outputs 1-7 (Cam 1 ... FX) are both sides' source pickers'
    inputs 1-7, in the same order; output 8, FX send, feeds the FX chains and starts on Mirrors
    (input 29, its Re-entry), so the FX return's level brings up the whole picture; output 9, Aux,
    is the pickers' input 8, the eighth slot, and routes nothing as the patch opens. The FX return
    re-enters from the chains' Bus router, before the level that lays it over the picture
    (MagicLumenSynth#882), so slot 7 plays it as it did."""
    patch = bundled.read(NAME)
    into = {w["to"][1]: tuple(w["from"]) for w in patch["wires"] if w["to"][0] == "sources"}
    outs = {gid: tuple(p["port"]) for gid, g in groups(patch).items() for p in g["ports"] if p["dir"] == "out"}
    assert ("fx_loop_router", "program") in {tuple(p["port"]) for p in groups(patch)["fx_loop"]["ports"] if p["dir"] == "out"}
    assert [into[f"input{n}"] for n in range(1, 6)] == [outs[g] for g in INPUT_GROUPS]
    assert [into[f"input{n}"][1] for n in range(1, 6)] == ["picture"] * 5
    assert all(into[f"input{n}"][0].endswith("_geo") for n in range(1, 6))         # after colour and geometry
    assert [into[f"input{n}"][0] for n in range(6, 11)] == [f"clip{n}" for n in range(1, 6)]
    assert all(into[f"input{n}"][0].startswith("gen_") for n in range(11, 20)) and "input20" not in into
    assert [into[f"input{n}"] for n in range(26, 31)] == [outs["side_a"], outs["side_b"], outs["composition"],
                                                           outs["mirrors"], ("fx_loop_router", "program")]
    for picker in (f"{side}_src{n}" for side in SIDES for n in (1, 2)):
        fed = {w["to"][1]: tuple(w["from"]) for w in patch["wires"] if w["to"][0] == picker}
        assert fed == {f"input{n}": ("sources", port) for n, port in PICKED.items()}
    m = next(i for i in patch["instances"] if i["id"] == "sources")
    assert [m["labels"][f"output{n}"] for n in range(1, 10)] == list(SLOTS) + ["FX send", "Aux"]
    assert (m["params"]["output8"], m["params"]["output9"]) == (29, 0)
    assert m["params"]["quantize"] == "immediate"


def test_the_re_entries_close_their_loops_on_the_matrix_so_nothing_upstream_waits(ctx):
    """The re-entries are wired back into the Matrix: their wires, and only theirs, carry the
    frame before (graph._ordered closes a loop at the first instance on it, and the Matrix comes
    before what it feeds), so a camera or a deck is never a frame late."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        assert h.graph.feedback == {("sources", f"input{n}") for n in range(26, 31)}


def test_a_re_entry_costs_nothing_until_a_slot_shows_it(ctx):
    """The five Re-entries are feedback wires into the Source matrix, and its output 7 shows the FX
    return whether or not a picker shows slot 7. At Show no slot shows one: the Matrix draws no
    output, no wire is copied, and each side's Blur, at Amount 0 with a Re-entry leaving it, is at
    rest with its passes (scoobiekw/MagicLumenSynth#885, #886); nor with FX send on the Mirrors'
    Re-entry, as no chain runs while the FX return's level is down (#882, #884). A1 on slot 7 draws
    output 7, and output 8 for the chain it shows, and copies the FX return and the Mirrors' mix
    those read; under a Safe Salvo nothing of it is drawn."""
    def frames(h, k):
        """Three frames from frame k: what the Matrix drew, which wires were copied, who ran a pass."""
        g = h.graph
        drawn, copied, runs, small = dict(g.port_runs), dict(g.copies), dict(g.runs), dict(g.pre_runs)
        for n in range(k, k + 3):
            h.set_time(n / 30)
            h.run_frame()
        return ({key: v - drawn.get(key, 0) for key, v in g.port_runs.items() if v != drawn.get(key, 0)},
                {key: v - copied.get(key, 0) for key, v in g.copies.items() if v != copied.get(key, 0)},
                {iid for iid, v in g.runs.items() if v != runs.get(iid, 0)},
                {iid for iid, v in g.pre_runs.items() if v != small.get(iid, 0)})

    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        frames(h, 1)                                                    # past the load's glides
        blurs = {"side_a_blur", "side_b_blur"}
        assert blurs <= set(h.status()["ran"]) and all(h.graph.resting(h.graph.instances[b]) for b in blurs)
        assert frames(h, 4)[:2] == ({}, {})
        assert not (blurs | {"sources"}) & frames(h, 7)[2] and not blurs & frames(h, 10)[3]
        h.apply_control_message("/lumensynth/side_a_src1/program", [7])     # slot 7, the FX return
        frames(h, 13)                                                   # past the picker's quantize
        fx_return = tuple(h.graph.instances["sources"].wires["input30"])
        assert frames(h, 16)[:2] == ({("sources", "output7"): 3, ("sources", "output8"): 3},
                                     {fx_return: 3, ("mirrors_mix", "picture"): 3})
        h.apply_control_message("/lumensynth/destinations/salvo/load", ["Safe: Cam 1"])
        frames(h, 19)
        drawn, copied, ran, _ = frames(h, 22)
        assert (drawn, copied) == ({}, {}) and "sources" not in ran


def test_a_generator_runs_only_while_an_output_routes_it(ctx):
    """The Matrix reads only the inputs its outputs show (on_air.py): a generator no slot shows is
    idle, and routing it to Deck 1 puts it on air. At load no slot shows a MilkDrop generator
    (Spiral Bloom, Shader Tide): MilkDrop's preset maths cost a frame too much to run by default."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        h.set_time(0.1)
        h.run_frame()
        live = on_air.live(h.graph)
        assert "gen_plasma" in live and not {"gen_spiral_bloom", "gen_shader_tide", "gen_circles"} & live
        h.apply_control_message("/lumensynth/sources/output4", [18])     # Circles on Deck 1
        for k in range(2, 5):
            h.set_time(k / 30)
            h.run_frame()
        assert "gen_circles" in on_air.live(h.graph)
        np.testing.assert_allclose(h.read_output("sources", "output4"), h.read_output("gen_circles"), atol=1e-6)


FX_CHAINS = (("fx_loop_fb", "fx_loop_twirl"), ("fx_loop_kaleido", "fx_loop_rgb"),
             ("fx_loop_edges", "fx_loop_delay"), ("fx_loop_preset",))     # fx_loop_router's inputs 1-4


def test_the_fx_return_runs_only_the_chain_on_program_and_a_take_swaps_it(ctx):
    """The FX send and return sit between two routers (MagicLumenSynth#882): the Source matrix's
    FX send feeds each chain, and a Bus router picks the chain that comes back, at two points: the
    Source matrix's input 30 (slot 7) and the level after the Mirrors. Its Preview only selects
    (Keep Preview off, as every Bus router's in the rig): only the chain on Program runs, the
    MilkDrop one included, until it is taken."""
    patch = bundled.read(NAME)
    assert all(i["params"]["keep_preview"] is False for i in patch["instances"] if i["module"] == "router")
    for n, chain in enumerate(FX_CHAINS, 1):
        assert {"from": ["sources", "output8"], "to": [chain[0], "source" if chain[0] == "fx_loop_preset" else "picture"]} in patch["wires"]
        assert {"from": [chain[-1], "picture"], "to": ["fx_loop_router", f"input{n}"]} in patch["wires"]
    for to in (["fx_loop_return", "layer2"], ["sources", "input30"]):
        assert {"from": ["fx_loop_router", "program"], "to": to} in patch["wires"]
    assert [i["id"] for i in patch["instances"] if i["module"] == "router" and i["id"].startswith("fx_loop")] == ["fx_loop_router"]
    with host(ctx) as h:
        h.load_patch(patch)
        h.apply_control_message("/lumensynth/side_a_src1/program", [7])     # slot 7, the FX return, on air
        for k in range(1, 4):
            h.set_time(k / 30)
            h.run_frame()
        ran = set(h.status()["ran"])
        assert set(FX_CHAINS[0]) <= ran and not (set(FX_CHAINS[1] + FX_CHAINS[2] + FX_CHAINS[3]) & ran)
        h.apply_control_message("/lumensynth/fx_loop_router/preview", [4])     # MilkDrop lined up: still idle
        h.set_time(4 / 30)
        h.run_frame()
        assert "fx_loop_preset" not in h.status()["ran"]
        h.apply_control_message("/lumensynth/fx_loop_router/take", [])
        h.set_time(5 / 30)
        h.run_frame()
        ran = set(h.status()["ran"])
        assert "fx_loop_preset" in ran and not (set(FX_CHAINS[0]) & ran)


def test_each_fx_chain_has_controls_worth_a_panel_and_the_nest_page_plays_what_it_did(ctx):
    """scoobiekw/MagicLumenSynth#889: the FX return Group's Controls are, chain by chain, each
    Effect's most played parameters, a position as an X and its Y (one XY pad), and MilkDrop's
    Zoom, Rotation, Warp, Decay and Bypass beside its send; the level and its blend come last.
    The controllers lay them out as one panel a chain (touchosc_export.picked_chains). The seven
    the Group had keep their ids, so their addresses stand. The new ones carry no Performance
    mark: the Source panel, which plays a Group's marked Controls whatever is on Program, keeps one
    fader an Effect, as it had, and no Popout."""
    patch = bundled.read(NAME)
    fx = groups(patch)["fx_loop"]
    controls = {c["id"]: tuple(c["param"]) for c in fx["controls"]}
    of = {m: n for n, chain in enumerate(FX_CHAINS, 1) for m in chain}
    assert [of.get(iid, 0) for iid, _ in controls.values()] == [1] * 10 + [2] * 10 + [3] * 9 + [4] * 6 + [0, 0]
    assert {k: controls[k] for k in ("trails", "twirl", "segments", "rgb_turn", "edge_level", "echo", "send_mix")} == {
        "trails": ("fx_loop_fb", "decay"), "twirl": ("fx_loop_twirl", "angle"), "segments": ("fx_loop_kaleido", "segments"),
        "rgb_turn": ("fx_loop_rgb", "rotate"), "edge_level": ("fx_loop_edges", "threshold"),
        "echo": ("fx_loop_delay", "delay"), "send_mix": ("fx_loop_preset", "source_mix")}
    assert [controls[k][1] for k in ("preset_zoom", "preset_rotation", "preset_warp", "preset_decay", "preset_bypass")] == [
        "zoom", "rot", "warp", "decay", "bypass"]
    for x, y in (("fb_x", "fb_y"), ("twirl_x", "twirl_y"), ("kaleido_x", "kaleido_y")):
        assert controls[x][0] == controls[y][0] and (controls[x][1][-2:], controls[y][1][-2:]) == ("_x", "_y")
    with host(ctx) as h:
        h.load_patch(patch)
        assert h.status()["errors"] == {}
        marked = [k for k, (iid, pid) in controls.items() if pid in h.performance_marked(iid)]
        assert marked == ["trails", "twirl", "segments", "rgb_turn", "edge_level", "echo", "return"]
        for k in controls:
            assert h.resolve(f"/lumensynth/fx_loop/{k}") is not None, k
        _, pages, tabs, _, left_out = touchosc_export.plan(h.patch(), dict(h.graph.instances))
        page = pages[next(i for text, i, _ in tabs if text == "FX return")]
        assert left_out == [] and page["panels"]["router"] == "fx_loop_router"
        shown = {n: {ip[0].id for item, _ in items for slot in item[1:] for ip in slot.present} for n, items in page["panels"]["chains"]}
        assert shown == {n: set(chain) for n, chain in enumerate(FX_CHAINS, 1)}


def test_every_group_control_answers_at_its_groups_address(ctx):
    """#533's acceptance: every side Control (and every other Group's) is reachable at
    /lumensynth/<group>/<control>, and moves the parameter it stands for."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        h.set_time(0.1)
        h.run_frame()
        assert h.status()["errors"] == {}
        patch = h.patch()
        for g in patch["groups"]:
            for c in g["controls"]:
                found = h.resolve(f"/lumensynth/{g['id']}/{c['id']}")
                assert found is not None, f"{g['id']}/{c['id']}"
                assert (found[0].id, found[1].id) == tuple(c["param"])
        h.apply_control_message("/lumensynth/side_a/kaleidoscope", [0.75])
        h.set_time(0.2)
        h.run_frame()
        params = {i["id"]: i.get("params", {}) for i in h.patch()["instances"]}
        assert params["side_a_kaleido"]["mix"] == 0.75


def test_the_crossfader_held_in_difference_is_black_where_the_sides_agree_and_a_look_where_they_dont(ctx):
    """Both sides on the same sources cancel in Difference; on their own (A on Deck 1, B on Deck 2)
    the crossfade shows both against each other: a third look, not only a transition."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        for k in range(1, 11):
            h.set_time(k / 30)
            h.run_frame()
        own = h.read_output("crossfader")
        assert own[..., :3].max() > 0.1
        h.apply_control_message("/lumensynth/side_b_src2/program", [4])    # Deck 1, as side A
        for k in range(11, 21):
            h.set_time(k / 30)
            h.run_frame()
        np.testing.assert_allclose(h.read_output("side_a_kaleido"), h.read_output("side_b_kaleido"), atol=1e-5)
        assert h.read_output("crossfader")[..., :3].max() < 1e-4


def test_each_source_picker_keeps_a_preview_bus_and_take_puts_it_on_air(ctx):
    """A side's source pickers are Bus routers: Preview shows what is lined up next (on the
    Preview Viewer, which follows Selected: the Bus router whose Preview changed last) before
    anyone sees it, and Take swaps it on air, at once (quantize immediate)."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        h.set_time(0.0)
        h.run_frame()                       # Selected follows a Preview that changes while the patch runs
        h.apply_control_message("/lumensynth/side_a_src1/preview", [5])     # Deck 2, lined up
        for k in range(1, 6):
            h.set_time(k / 30)
            h.run_frame()
        deck2 = h.read_output("sources", "output5")
        assert deck2[..., :3].max() > 0.1
        np.testing.assert_allclose(h.read_output("side_a_src1", "preview"), deck2, atol=1e-6)
        assert np.abs(h.read_output("side_a_src1", "program") - deck2).max() > 0.1     # not on air yet
        assert h.viewers()["view_preview"]["shows"] == ("sources", "output5")
        h.apply_control_message("/lumensynth/side_a_src1/take", [])
        h.set_time(6 / 30)
        h.run_frame()
        np.testing.assert_allclose(h.read_output("side_a_src1", "program"), h.read_output("sources", "output5"), atol=1e-6)


DESTINATIONS = ("Projector", "NDI", "Clean", "Record")        # the Destinations' outputs 1-4
DESTINATION_SOURCES = (("fx_loop_return", "picture"), ("crossfader", "picture"), ("side_a_blur", "picture"),
                       ("side_b_blur", "picture"), ("logo_geo", "picture"), ("sources", "output1"),
                       ("sources", "output2"), ("sources", "output3"))     # its inputs 1-8


def test_the_destinations_matrix_routes_the_program_chain_to_the_outputs():
    """#631: a destination router after the processors. Its inputs are the program (after the
    mirrors and the FX return's level, MagicLumenSynth#882), the composition before the logo and the mirrors (the clean feed), each side alone,
    the logo and the Source matrix's Cam 1, Cam 2 and PTZ; its outputs the Projector, the one
    Output, and spares for an NDI program feed, a clean feed and a record feed, each kept by a
    Viewer of its own (a Matrix's outputs grow by their wires). Its Salvos are kept with it, and
    at load it stands at Show: the patch as it was before it had one. Clean and the Safe ones
    route the program's destinations, the Projector and NDI; Show all four."""
    patch = bundled.read(NAME)
    into = {w["to"][1]: tuple(w["from"]) for w in patch["wires"] if w["to"][0] == "destinations"}
    assert into == {f"input{n}": src for n, src in enumerate(DESTINATION_SOURCES, 1)}
    out = {tuple(w["from"]): w["to"][0] for w in patch["wires"] if w["from"][0] == "destinations" and w["to"][0] != "view_out"}
    assert {"from": ["destinations", "output1"], "to": ["view_out", "picture"]} in patch["wires"]      # Program shows it
    assert {w["from"][0] for w in patch["wires"] if w["to"][0] == "projector"} == {"destinations"}
    by_id = {i["id"]: i for i in patch["instances"]}
    assert [by_id[out[("destinations", f"output{n}")]]["module"] for n in range(1, 5)] == ["fullscreen_out"] + ["viewer"] * 3
    assert sum(i["module"] in ("fullscreen_out", "video_out") for i in patch["instances"]) == 1    # no NDI device needed
    m = by_id["destinations"]
    assert [m["labels"][f"output{n}"] for n in range(1, 5)] == list(DESTINATIONS)
    assert m["params"]["quantize"] == "immediate"
    show = {"output1": 1, "output2": 1, "output3": 2, "output4": 1}
    assert m["salvos"] == {"Show": show, **{name: {"output1": n, "output2": n}
                                           for name, n in (("Clean", 2), ("Safe: Logo", 5), ("Safe: Cam 1", 6))}}
    assert {k: m["params"][k] for k in show} == show


def test_the_destinations_inputs_read_as_what_feeds_them(ctx):
    """The grid's and a controller's labels name the sources, not numbers. Input 1, the program,
    reads as the Group its last stage is in: the FX return, whose level comes after the Mirrors."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        inst = h.graph.instances["destinations"]
        labels = [matrix.label(inst, f"input{n}", dict(h.graph.instances), h.patch()["groups"]) for n in range(1, 9)]
    assert labels == ["FX return", "Composition", "Side A", "Side B", "Logo", "Cam 1", "Cam 2", "PTZ"]


def test_at_show_the_projector_shows_the_program(ctx):
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        for k in range(1, 4):
            h.set_time(k / 30)
            h.run_frame()
        program = h.read_output("mirrors_mix")
        assert program[..., :3].max() > 0.1
        np.testing.assert_allclose(h.read_output("destinations", "output1"), program, atol=1e-6)


def test_the_mirrors_level_at_0_takes_every_mirror_off_air(ctx):
    """The strip's Mirrors level is the Mirrors mix after all three mirrors: at 0 the program is
    the composition without them, whatever Mirrors 1-3 are at (Mirror 3 drew on with the level at
    0 while the level was Mirror 1's own mix), and none of them runs; up, they're back."""
    patch = bundled.read(NAME)
    assert {"param": ["mirrors_mix", "crossfade"], "name": "Mirrors"} in patch["perform"]
    with host(ctx) as h:
        h.load_patch(patch)
        for n in (1, 2, 3):
            assert h.apply_control_message(f"/lumensynth/mirror{n}_mix/bypass", [0])
            assert h.apply_control_message(f"/lumensynth/mirror{n}_mix/crossfade", [1.0])
        assert h.apply_control_message("/lumensynth/mirrors_mix/crossfade", [0.0])
        for k in range(1, 4):
            h.set_time(k / 30)
            h.run_frame()
        program = h.read_output("mirrors_mix")
        assert program[..., :3].max() > 0.1
        np.testing.assert_allclose(program, h.read_output("comp_geo"), atol=1e-6)
        assert not {"mirror1", "mirror2", "mirror3"} & set(h.status()["ran"])
        assert h.apply_control_message("/lumensynth/mirrors_mix/crossfade", [1.0])
        for k in range(4, 7):                       # past the crossfade's glide
            h.set_time(k / 30)
            h.run_frame()
        assert {"mirror1", "mirror2", "mirror3"} <= set(h.status()["ran"])
        np.testing.assert_allclose(h.read_output("mirrors_mix"), h.read_output("mirror3_mix"), atol=1e-6)
        assert np.abs(h.read_output("mirrors_mix") - h.read_output("comp_geo")).max() > 0.05


def test_a_mirror_off_leaves_the_picture_as_it_was(ctx):
    """Each mirror's one switch is its Mixer's Bypass: off (as the patch opens) the composition goes
    on untouched and the mirror doesn't run; on, its level already up, it shows at once."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        assert h.apply_control_message("/lumensynth/mirrors_mix/crossfade", [1.0])
        for k in range(1, 5):
            h.set_time(k / 30)
            h.run_frame()
        np.testing.assert_allclose(h.read_output("mirrors_mix"), h.read_output("comp_geo"), atol=1e-6)
        assert not {"mirror1", "mirror2", "mirror3"} & set(h.status()["ran"])
        assert h.apply_control_message("/lumensynth/mirror2_mix/bypass", [0])
        h.set_time(5 / 30)
        h.run_frame()
        assert "mirror2" in h.status()["ran"] and "mirror1" not in h.status()["ran"]
        assert np.abs(h.read_output("mirrors_mix") - h.read_output("comp_geo")).max() > 0.05


STAGES = ("side_a_blend", "side_a_kaleido", "side_a_blur", "side_b_blend", "side_b_kaleido", "side_b_blur",
          "crossfader", "comp", "comp_geo", "mirrors_mix", "fx_loop_return")   # Mirrors 1-3 idle: the Mirrors level starts at 0


def test_a_safe_salvo_puts_a_camera_on_the_projector_and_idles_the_processing_until_show(ctx):
    """Safe: Cam 1 routes the Source matrix's Cam 1 straight to the Projector: nothing else
    reaches an Output, so the sides, the composition and the mirrors stop running (on_air.py),
    roughly halving the frame, though the spares on Viewers still route the program (a Matrix
    output that reaches no Output keeps nothing on air); Show puts the program back."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        h.set_time(1 / 30)
        h.run_frame()
        assert set(STAGES) <= on_air.live(h.graph)
        h.apply_control_message("/lumensynth/destinations/salvo/load", ["Safe: Cam 1"])
        for k in range(2, 5):
            h.set_time(k / 30)
            h.run_frame()
        assert not set(STAGES) & on_air.live(h.graph)
        ran = set(h.status()["ran"])
        assert "uvc1_geo" in ran and not set(STAGES) & ran
        np.testing.assert_allclose(h.read_output("destinations", "output1"), h.read_output("sources", "output1"), atol=1e-6)
        h.apply_control_message("/lumensynth/destinations/salvo/load", ["Show"])
        h.set_time(5 / 30)
        h.run_frame()
        assert set(STAGES) <= set(h.status()["ran"])


RETURN_CHAIN = ("fx_loop_kaleido", "fx_loop_rgb", "fx_loop_router")     # chain 2: no memory of frames before


def test_the_fx_return_level_at_0_leaves_the_projector_the_mirrors_mix_to_the_bit(ctx):
    """MagicLumenSynth#882: the FX return's level is the second layer of a Compositor after the
    Mirrors mix, on the strip after Mirrors. At 0, as the patch opens, the Projector's picture is
    the Mirrors mix exactly and no chain runs."""
    patch = bundled.read(NAME)
    names = [e["name"] for e in patch["perform"]]
    assert names[names.index("Mirrors") + 1] == "FX return"
    assert {"param": ["fx_loop_return", "opacity2"], "name": "FX return"} in patch["perform"]
    assert {"from": ["mirrors_mix", "picture"], "to": ["fx_loop_return", "layer1"]} in patch["wires"]
    with host(ctx) as h:
        h.load_patch(patch)
        for k in range(1, 4):
            h.set_time(k / 30)
            h.run_frame()
        program = h.read_output("mirrors_mix")
        assert program[..., :3].max() > 0.1
        assert np.array_equal(h.read_output("destinations", "output1"), program)
        assert not {i for chain in FX_CHAINS for i in chain} & set(h.status()["ran"])
        assert h.resolve("/lumensynth/fx_loop/return")[0].id == "fx_loop_return"


def test_the_fx_return_level_at_1_is_the_chains_picture_of_the_whole_mix_a_frame_late(ctx):
    """FX send starts on Mirrors, its Re-entry, so as the patch opens the level's 1 is the whole
    picture through the effects: a Feedback crosspoint saved in the patch, which loads with
    nothing to confirm. At level 1 in Alpha the Projector shows what the chain on Program makes
    of the whole picture, one frame late, as any Re-entry is: a chain whose Effects are all at Mix
    0 passes its picture on untouched, and the Projector then shows the frame before's Mirrors
    mix, not this frame's."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        assert h.status()["errors"] == {}
        assert h.graph.instances["sources"].values.targets["output8"] == 29
        assert 29 in matrix.feedback(h.graph.instances["sources"], dict(h.graph.instances))["output8"]
        assert h.apply_control_message("/lumensynth/fx_loop/return", [1.0])
        assert h.apply_control_message("/lumensynth/fx_loop_router/program", [2])       # Kaleidoscope, RGB shift
        for k in range(1, 6):
            h.set_time(k / 30)
            h.run_frame()
        assert set(RETURN_CHAIN) <= set(h.status()["ran"])
        dry, wet = h.read_output("mirrors_mix"), h.read_output("fx_loop_router", "program")
        assert np.abs(wet - dry).max() > 0.1                                             # the chain's own picture
        np.testing.assert_allclose(h.read_output("destinations", "output1"), wet, atol=1e-6)
        for fx in ("fx_loop_kaleido", "fx_loop_rgb"):
            assert h.apply_control_message(f"/lumensynth/{fx}/mix", [0.0])
        for k in range(6, 10):
            h.set_time(k / 30)
            h.run_frame()
        before = h.read_output("mirrors_mix")
        h.set_time(10 / 30)
        h.run_frame()
        assert np.abs(h.read_output("mirrors_mix") - before).max() > 0.01                # the picture moves
        np.testing.assert_array_equal(h.read_output("sources", "output8"), before)       # the send: the frame before's
        np.testing.assert_allclose(h.read_output("destinations", "output1"), before, atol=1e-6)
        assert h.status()["errors"] == {}


@pytest.mark.parametrize("mode, level, laid_over", [
    ("add", 0.5, lambda dry, wet: np.clip(dry + wet, 0, 1)),           # Resolume's Add: the full blend half-way
    ("add_50", 1.0, lambda dry, wet: np.clip(dry + wet, 0, 1)),
    ("screen", 1.0, lambda dry, wet: 1 - (1 - dry) * (1 - wet))])
def test_the_fx_return_in_add_or_screen_lays_the_effects_over_the_picture(ctx, mode, level, laid_over):
    """Return blend (the Compositor's mode of its second layer) on Add or Screen is a send and
    return as a mixing desk's: the untouched picture with the effects' laid over it."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        assert h.apply_control_message("/lumensynth/fx_loop/return_blend", [mode])
        assert h.apply_control_message("/lumensynth/fx_loop/return", [level])
        assert h.apply_control_message("/lumensynth/fx_loop_router/program", [3])       # Edges, Delay
        for k in range(1, 12):
            h.set_time(k / 30)
            h.run_frame()
        dry, wet = h.read_output("mirrors_mix")[..., :3], h.read_output("fx_loop_router", "program")[..., :3]
        assert wet.max() > 0.1 and np.abs(wet - dry).max() > 0.1
        np.testing.assert_allclose(h.read_output("destinations", "output1")[..., :3], laid_over(dry, wet), atol=1e-5)


def test_fx_send_routed_to_one_source_gives_the_chains_that_source_as_before(ctx):
    """FX send is still any Source's: routed to Plasma, the chains get Plasma, laid over the picture
    by the level. Back to Mirrors is a Feedback crosspoint, so over OSC it asks to be confirmed."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        send = h.graph.instances["sources"].values.targets
        assert h.apply_control_message("/lumensynth/sources/output8", [13])              # Plasma
        assert h.apply_control_message("/lumensynth/fx_loop/return", [1.0])
        for k in range(1, 5):
            h.set_time(k / 30)
            h.run_frame()
        np.testing.assert_array_equal(h.read_output("sources", "output8"), h.read_output("gen_plasma"))
        assert "fx_loop_fb" in h.status()["ran"]
        assert not h.apply_control_message("/lumensynth/sources/output8", [29]) and send["output8"] == 13
        assert h.apply_control_message("/lumensynth/sources/output8", [29, matrix.CONFIRM])
        h.set_time(5 / 30)
        h.run_frame()
        assert send["output8"] == 29


def test_slot_8_plays_what_aux_routes_on_every_picker(ctx):
    """The sides' source pickers are 8 wide: input 8 is the Source matrix's Aux output, which
    routes nothing as the patch opens and any Source once it is given one."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        pickers = [f"{side}_src{n}" for side in SIDES for n in (1, 2)]
        assert all(routers.inputs_in_use(h.graph.instances[p]) == 8 for p in pickers)
        labels = routers.input_labels(h.graph.instances[pickers[0]], dict(h.graph.instances), h.patch()["groups"])
        assert labels[:8] == [*SLOTS, "Aux"]
        for p in pickers:
            assert h.apply_control_message(f"/lumensynth/{p}/program", [8])
        for k in range(1, 4):
            h.set_time(k / 30)
            h.run_frame()
        assert h.read_output("destinations", "output1")[..., :3].max() == 0             # Aux on nothing: black, no error
        assert h.status()["errors"] == {}
        assert h.apply_control_message("/lumensynth/sources/output9", [14])              # Rough on Aux
        for k in range(4, 7):
            h.set_time(k / 30)
            h.run_frame()
        rough = h.read_output("gen_rough")
        assert rough[..., :3].max() > 0.1
        for p in pickers:
            np.testing.assert_array_equal(h.read_output(p, "program"), rough)
        assert h.status()["errors"] == {}


def test_a_safe_salvo_idles_the_fx_return_too_with_its_level_up(ctx):
    """With the level up and the whole picture sent, as it is when the patch opens, Safe: Cam 1
    still leaves only the camera and the Projector running: the return's level and the chains are
    upstream of the Destinations' input 1 alone, which a Safe Salvo routes away from."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        assert h.apply_control_message("/lumensynth/fx_loop/return", [1.0])
        h.set_time(1 / 30)
        h.run_frame()
        assert set(STAGES) | set(FX_CHAINS[0]) <= set(h.status()["ran"])
        h.apply_control_message("/lumensynth/destinations/salvo/load", ["Safe: Cam 1"])
        for k in range(2, 5):
            h.set_time(k / 30)
            h.run_frame()
        ran = set(h.status()["ran"])
        assert not {i for i in ran if i.startswith(("fx_loop", "side_", "comp", "mirror"))}
        assert ran == {"uvc1_cam", "uvc1_color", "uvc1_geo", "sources", "destinations", "projector"}


WINDOW = ("view_a", "view_preview", "view_out", "view_b")      # the Viewers the window shows, left to right
SPARES = ("view_dest_ndi", "view_dest_clean", "view_dest_record")


def window_panes(node):
    """A pane layout's Viewers under `node`, in reading order, a tab group's all counted."""
    if node is None:
        return []
    leaves = [node["pane"]] if "pane" in node else node.get("tabs", [])
    found = [p.split(":", 1)[1] for p in leaves if p.startswith("viewer:")]
    return found + [v for child in node.get("children", []) for v in window_panes(child)]


def test_the_window_shows_the_viewers_that_are_used_and_each_shows_what_its_name_says(ctx):
    """MagicLumenSynth#883: the maintainer's four, in one row: Side A, then Preview (which follows
    Selected) and Program as tabs of one pane, Program in front, then Side B. Each side's Viewer
    is wired after the side's last stage, so it shows the side with its effects; Program shows
    what the Projector is given. The Destinations' spares keep their Viewers, which is what keeps
    them among its outputs, hidden from the window: an unshown Viewer keeps nothing running."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        h.set_time(0.1)
        h.run_frame()
        viewers, layout = h.viewers(), h.layout()
        names = {i["id"]: i["name"] for i in h.patch()["instances"]}
        assert h.status()["errors"] == {}
    assert set(viewers) == set(WINDOW) | set(SPARES)
    assert [names[v] for v in WINDOW] == ["Side A", "Preview", "Program", "Side B"]
    main, = layout["windows"]
    assert window_panes(main["root"]) == list(WINDOW)
    row = main["root"]["children"][0]
    assert row["split"] == "row" and row["children"][1] == {"tabs": ["viewer:view_preview", "viewer:view_out"],
                                                             "active": "viewer:view_out"}
    assert {f"viewer:{v}" for v in SPARES} <= {x["pane"] for x in layout["hidden"]}
    assert {v: viewers[v]["shows"] for v in ("view_a", "view_b", "view_out")} == {
        "view_a": ("side_a_blur", "picture"), "view_b": ("side_b_blur", "picture"), "view_out": ("destinations", "output1")}
    assert viewers["view_preview"]["follows"] == "selected"


@pytest.mark.parametrize("side, away", [("side_a", 1.0), ("side_b", 0.0)])
def test_a_sides_viewer_shows_the_side_with_its_effects_as_a_preview(ctx, side, away):
    """The maintainer's condition for #883. With the crossfader at the other side's end the side is
    off air and idle; shown, its Viewer runs it as a preview, its effects included: the picture
    the Viewer shows is the side after its Kaleidoscope and Blur, not the blend before them."""
    viewer = {"side_a": "view_a", "side_b": "view_b"}[side]
    stages = {f"{side}_blend", f"{side}_fx", f"{side}_kaleido", f"{side}_blur"}
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        assert h.apply_control_message("/lumensynth/crossfader/mode", ["alpha"])
        assert h.apply_control_message("/lumensynth/crossfader/crossfade", [away])
        assert h.apply_control_message(f"/lumensynth/{side}/kaleidoscope", [1.0])
        for k in range(1, 6):
            h.set_time(k / 30)
            h.run_frame()
        assert not stages & set(h.status()["ran"])
        h.watch([viewer])
        for k in range(6, 10):
            h.set_time(k / 30)
            h.run_frame()
        assert stages <= set(h.status()["ran"]) and not stages & on_air.live(h.graph)
        shown = h.read_output(*h.viewers()[viewer]["shows"])
        np.testing.assert_array_equal(shown, h.read_output(f"{side}_blur"))
        assert shown[..., :3].max() > 0.1
        assert np.abs(shown - h.read_output(f"{side}_fx")).max() > 0.05      # the Kaleidoscope's picture


def test_the_windows_viewers_keep_no_fx_chain_running(ctx):
    """FX (slot 7) is off A2's and B2's Preview, so the Viewers the window shows as it opens (Side
    A, Program in front of Preview, Side B) keep nothing running but what ran without them. (With
    FX lined up on A2 and B2 and a Viewer on each picker's Preview, the window kept the first
    chain and the return running.) The Preview Viewer, brought to the front, runs what it shows:
    until a Preview is chosen, that of the patch's first Bus router, the FX chains'."""
    patch = bundled.read(NAME)
    pickers = {i["id"]: i["params"] for i in patch["instances"] if re.fullmatch(r"side_[ab]_src[12]", i["id"])}
    assert len(pickers) == 4 and all(p["preview"] != 7 and p["program"] != 7 for p in pickers.values())
    with host(ctx) as h:
        h.load_patch(patch)
        for k in range(1, 4):
            h.set_time(k / 30)
            h.run_frame()
        unshown = set(h.status()["ran"])
        assert not {i for chain in FX_CHAINS for i in chain} & unshown
        front = [v for v in WINDOW if v != "view_preview"]
        h.watch(front)
        for k in range(4, 7):
            h.set_time(k / 30)
            h.run_frame()
        assert set(h.status()["ran"]) == unshown | set(front)
        h.watch(["view_a", "view_preview", "view_b"])
        for k in range(7, 10):
            h.set_time(k / 30)
            h.run_frame()
        assert h.viewers()["view_preview"]["shows"] == ("fx_loop_rgb", "picture")
        assert set(h.status()["ran"]) == unshown | {"view_a", "view_preview", "view_b", *FX_CHAINS[1]}


def osc_addresses(tosc):
    """The OSC addresses a .tosc layout's controls send to or listen on (its XML, decompressed)."""
    return sorted(set(re.findall(r"/lumensynth/[A-Za-z0-9_/]+", zlib.decompress(tosc).decode("utf-8"))))


def test_the_shipped_touchosc_layout_is_the_export_of_the_patch(ctx):
    """patches/performance_instrument.tosc is File > Export TouchOSC layout of the patch: the same
    addresses, so a change to the patch's routers or Controls can't leave it sending to ones gone.
    Rewrite it with touchosc_export.for_patch when this fails."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        h.set_time(0.1)
        h.run_frame()
        exported, _ = touchosc_export.for_patch(h.patch(), dict(h.graph.instances), "Performance instrument")
    with open(bundled.PATCHES_DIR / "performance_instrument.tosc", "rb") as f:
        shipped = f.read()
    assert osc_addresses(shipped) == osc_addresses(exported)


def test_the_patch_takes_live_edits(ctx):
    """MagicLumenSynth#560: its Controls on the Compositors' grown rows (opacity2, opacity3) don't
    stop a Control's rename, a box's move or an instance's rename."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        h.apply_edits([{"op": "rename_control", "id": "side_a", "control": "s1_opacity", "name": "Layer 1"}])
        h.apply_edits([{"op": "place", "id": "crossfader", "position": [12, 34]}])
        h.apply_edits([{"op": "rename", "id": "side_a_kaleido", "name": "A kaleidoscope"}])
        patch = h.patch()
    assert {c["id"]: c["name"] for c in groups(patch)["side_a"]["controls"]}["s1_opacity"] == "Layer 1"
    instances = {i["id"]: i for i in patch["instances"]}
    assert instances["crossfader"]["position"] == [12, 34]
    assert instances["side_a_kaleido"]["name"] == "A kaleidoscope"


def test_every_zoom_runs_from_none_to_3x_and_its_geometry_has_a_tenth_of_its_weight(ctx):
    """The maintainer's Geometry defaults: a Zoom Control (a Geometry's scale) runs from no zoom (1x)
    at its foot to 3x at its top, and that Geometry's Weight (inertia, 0-5 s) starts at a tenth of
    its range, 0.5 s."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        patch = h.patch()
        zooms = [c["param"] for g in patch["groups"] for c in g["controls"] if c["param"][1] == "scale"]
        assert len(zooms) == 10
        for iid, _ in zooms:
            values = h.graph.instances[iid].values
            scale = h.graph.instances[iid].manifest.parameter("scale")
            assert tuple(values.range(scale)) == (1.0, 3.0), iid
            assert values.targets["weight"] == pytest.approx(0.5), iid
        assert h.apply_control_message("/lumensynth/uvc1_geo/scale/norm", [1.0])
        assert h.graph.instances["uvc1_geo"].values.targets["scale"] == pytest.approx(3.0)


SLOT_KEYS = {"side_a": ("s1", "s2"), "side_b": ("s1", "s2")}       # A1, A2, B1, B2: each slot's Luma key


def test_each_slots_luma_key_comes_after_its_colour_and_its_alpha_reaches_its_compositor_layer(ctx):
    """The maintainer asked for A1, A2, B1 and B2 to key black (or white) to alpha, after the slot's
    Colour so its Exposure, Levels and Darken set what counts as black. Each slot runs source ->
    Colour -> Luma key -> Geometry -> its layer of the side's Compositor; the key starts bypassed,
    so the rig looks as it did until it is turned on. Keyed out wholly (threshold 1), the slot's
    layer is transparent: the side is as it is with that layer's opacity at 0."""
    patch = bundled.read(NAME)
    wires = {(tuple(w["from"]), tuple(w["to"])) for w in patch["wires"]}
    instances = {i["id"]: i for i in patch["instances"]}
    for side, slots in SLOT_KEYS.items():
        for s in slots:
            key = f"{side}_{s}_key"
            assert instances[key]["module"] == "luma_key" and instances[key]["params"]["bypass"] is True
            assert ((f"{side}_{s}_color", "picture"), (key, "picture")) in wires
            assert ((key, "picture"), (f"{side}_{s}_geo", "picture")) in wires
            assert [c["param"] for c in groups(patch)[side]["controls"] if c["id"].startswith(f"{s}_")
                    and c["param"][0] == key] == [[key, "black"], [key, "white"], [key, "threshold"], [key, "softness"]]
    with host(ctx) as h:
        h.load_patch(patch)
        t = 0.0

        def settle():
            nonlocal t
            for _ in range(3):
                t += 10
                h.set_time(t)
                h.run_frame()

        for side in SLOT_KEYS:
            for n in (1, 2):
                h.apply_control_message(f"/lumensynth/{side}_src{n}/program", [4])     # Deck 1: a picture
        for side, slots in SLOT_KEYS.items():
            for n, s in enumerate(slots, start=2):
                key, layer = f"{side}_{s}_key", f"opacity{n}"
                settle()
                assert h.read_output(f"{side}_{s}_geo")[..., 3].max() > 0.5, key        # bypassed: opaque
                assert h.apply_control_message(f"/lumensynth/{key}/threshold", [1.0])
                assert h.apply_control_message(f"/lumensynth/{key}/bypass", [0])
                settle()
                assert h.read_output(f"{side}_{s}_geo")[..., 3].max() < 1e-4, key       # keyed: see-through
                keyed = h.read_output(f"{side}_blend")
                assert h.apply_control_message(f"/lumensynth/{key}/bypass", [1])
                was = h.graph.instances[f"{side}_blend"].values.targets[layer]
                assert h.apply_control_message(f"/lumensynth/{side}_blend/{layer}/now", [0.0])
                h.run_frame()                       # the same moment: the decks' same frame
                np.testing.assert_allclose(keyed, h.read_output(f"{side}_blend"), atol=1e-4, err_msg=key)
                assert h.apply_control_message(f"/lumensynth/{side}_blend/{layer}/now", [was])


def test_on_the_touchosc_page_each_slots_black_and_white_sit_on_the_luma_key_s_own_card(ctx):
    """MagicLumenSynth#727: each module stands on a card of its own, so the Luma key's Black and
    White toggles sit in its card's column, right of Colour's Invert, no longer packed under it."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        h.set_time(0.1)
        h.run_frame()
        tosc, _ = touchosc_export.for_patch(h.patch(), dict(h.graph.instances), "Performance instrument")
    xml = zlib.decompress(tosc).decode("utf-8")
    frames = {n: tuple(int(float(v)) for v in re.findall(r"<[xywh]>([-0-9.]+)</[xywh]>", f))
              for n, f in re.findall(r"<key><!\[CDATA\[name\]\]></key><value><!\[CDATA\[(page1_m\d_(?:invert|black|white))\]\]>"
                                     r"</value></property><property type='r'><key><!\[CDATA\[frame\]\]></key><value>(.*?)</value>", xml)}
    invert = next(f for n, f in frames.items() if n.endswith("_invert"))
    black = next(f for n, f in frames.items() if n.endswith("_black"))
    white = next(f for n, f in frames.items() if n.endswith("_white"))
    assert black[0] >= invert[0] + invert[2]                                  # right of Invert
    assert white[0] == black[0] and white[1] >= black[1] + black[3]          # under Black


def laid_out(h):
    """The controller's layout: (its tabs, its top tabs, {page: [(the item's kind, its first control's
    parameter, its frame)]})."""
    _, pages, tabs, top, left_out = touchosc_export.plan(h.patch(), dict(h.graph.instances))
    assert left_out == []
    return ([tuple(t) for t in tabs], [tuple(t) for t in top],
            [[(item[0], item[1].present[0][1].id, frame) for item, frame in page["items"]] for page in pages])


def targets(h, page, module, pid):
    """The instance each tab of page `page` plays with the control of `module`'s parameter `pid`."""
    _, pages, *_ = touchosc_export.plan(h.patch(), dict(h.graph.instances))
    return next([ip and ip[0].id for ip in item[1].params] for item, _ in pages[page]["items"]
                if item[0] == "fader" and item[1].present[0][0].manifest.id == module
                and item[1].present[0][1].id == pid)


@pytest.mark.parametrize("side", SIDES)
def test_an_effect_swapped_on_one_side_leaves_the_controllers_pages_as_they_were(ctx, side):
    """Edges deleted from one side and a new one put in its place: the sides were no longer copies to
    the letter, so A1..B Kaleido, the Source panel and the inputs' Setup tabs all fell apart. They stay,
    the new Edges' Controls going where the old one's were."""
    other = next(s for s in SIDES if s != side)
    old = f"{side}_edges"
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        shipped = laid_out(h)
        fx = next(page for text, page, _ in shipped[0] if text == "A FX")
        wires = h.patch()["wires"]
        source = next(w["from"] for w in wires if w["to"] == [old, "picture"])
        into = next(w["to"] for w in wires if w["from"][0] == old)
        h.apply_edits([{"op": "remove_instance", "id": old}, {"op": "add_wire", "from": source, "to": into}])
        assert laid_out(h)[:2] == shipped[:2]
        assert targets(h, fx, "edges", "threshold") == [None if s == side else f"{s}_edges" for s in SIDES]
        before = {i["id"] for i in h.patch()["instances"]}
        h.apply_edits([{"op": "insert_instance", "instance": {"module": "edges"}, "on": into, "group": side}])
        new, = {i["id"] for i in h.patch()["instances"]} - before
        assert laid_out(h)[:2] == shipped[:2]
        for pid in ("mix", "threshold", "width"):
            h.apply_edits([{"op": "show_on_group", "param": [new, pid]}])
        assert laid_out(h) == shipped
        assert targets(h, fx, "edges", "threshold") == [new if s == side else f"{other}_edges" for s in SIDES]


def test_a_different_effect_on_one_side_gets_a_card_of_its_own_and_the_other_sides_stay(ctx):
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        shipped = laid_out(h)
        into = next(w["to"] for w in h.patch()["wires"] if w["from"][0] == "side_b_edges")
        h.apply_edits([{"op": "insert_instance", "instance": {"module": "drop_shadow", "id": "shade"}, "on": into, "group": "side_b"}])
        h.apply_edits([{"op": "show_on_group", "param": ["shade", "mix"]}])
        assert laid_out(h)[1] == shipped[1]
        assert {t for t, _, _ in shipped[0]} <= {t for t, _, _ in laid_out(h)[0]}
        _, pages, *_ = touchosc_export.plan(h.patch(), dict(h.graph.instances))
        found = [item[1].params for page in pages for item, _ in page["items"]
                 if item[0] == "fader" and item[1].present[0][0].id == "shade"]
        assert [[ip and ip[0].id for ip in params] for params in found] == [[None, "shade"]]


def test_groups_that_share_only_their_source_pickers_controls_are_not_one_design():
    picker = [(f"m0_{pid}", "inputs") for pid in ("program", "preview", "take", "quantize")]
    colour = (*picker, ("hue", "float"), ("levels", "float"))
    assert not touchosc_export._alike(colour, (*picker, ("twirl", "float"), ("radius", "float"), ("angle", "float")))
    assert touchosc_export._alike(colour, (*picker, ("hue", "float")))
