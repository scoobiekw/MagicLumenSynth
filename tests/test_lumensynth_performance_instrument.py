"""The performance instrument patch (scoobiekw/MagicLumenSynth#533, docs/performance-instrument.md):
inputs conditioned once, two sides as two copies of one Group design, a crossfader, a logo, the
composition and a mirror stage. Checked by its file (the sides are one design) and through the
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
from lumensynth import touchosc_export  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402

NAME = "Performance instrument: two sides, a crossfader and mirrors"
SIDES = ("side_a", "side_b")
INPUTS = ("blow", "squish", "ptz", "deck1", "deck2", "clip", "fx_loop")     # the sides' input 1..7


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


def test_every_input_is_conditioned_once_and_offered_to_both_sides_in_the_same_order():
    patch = bundled.read(NAME)
    outputs = {gid: tuple(p["port"]) for gid, g in groups(patch).items() for p in g["ports"] if p["dir"] == "out"}
    for picker in (f"{side}_src{n}" for side in SIDES for n in (1, 2)):
        fed = {w["to"][1]: tuple(w["from"]) for w in patch["wires"] if w["to"][0] == picker}
        assert fed == {f"input{n}": outputs[gid] for n, gid in enumerate(INPUTS, 1)}
    # The FX loop: a Bus router of the other inputs into a preset's Picture in, back as input 7.
    send = {w["to"][1]: tuple(w["from"]) for w in patch["wires"] if w["to"][0] == "loop_send"}
    assert send == {f"input{n}": outputs[gid] for n, gid in enumerate(INPUTS[:-1], 1)}
    assert {"from": ["loop_send", "program"], "to": ["fx_loop_preset", "source"]} in patch["wires"]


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
    """A side's source pickers are Bus routers: Preview shows what is lined up next (on its
    Viewer) before anyone sees it, and Take swaps it on air, at once (quantize immediate)."""
    with host(ctx) as h:
        h.load_patch(bundled.read(NAME))
        h.apply_control_message("/lumensynth/side_a_src1/preview", [5])     # Deck 2, lined up
        for k in range(1, 6):
            h.set_time(k / 30)
            h.run_frame()
        deck2 = h.read_output("deck2_geo")
        assert deck2[..., :3].max() > 0.1
        np.testing.assert_allclose(h.read_output("side_a_src1", "preview"), deck2, atol=1e-6)
        assert np.abs(h.read_output("side_a_src1", "program") - deck2).max() > 0.1     # not on air yet
        h.apply_control_message("/lumensynth/side_a_src1/take", [])
        h.set_time(6 / 30)
        h.run_frame()
        np.testing.assert_allclose(h.read_output("side_a_src1", "program"), h.read_output("deck2_geo"), atol=1e-6)
        assert "view_side_a_src1" in {i["id"] for i in h.patch()["instances"]}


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
