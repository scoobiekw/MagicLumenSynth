"""The node graph (#77) through the headless Host seam: what the graph pane shows of the running
patch (node_graph.describe: instances as boxes with ports by kind, field-driven parameters' own
ports, wires with their kind, the wire closing a feedback loop) and the edits it makes through
Host.apply_edits (insert on a wire, place a box). After any edits, the saved patch is what the
graph shows.

The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe) and macOS."""
import copy
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_patches import assert_same_render  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])


PATTERN = {"id": "pattern1", "module": "pattern", "params": {"spacing": 0.05}}
ROUTER = {"id": "router1", "module": "router"}


def pattern_into_router():
    return {"format": 3, "instances": [copy.deepcopy(PATTERN), copy.deepcopy(ROUTER)],
            "wires": [{"from": ["pattern1", "picture"], "to": ["router1", "input1"]}]}


def frame(host, iid, port=None, t=0.5):
    host.set_time(t)
    host.run_frame()
    return host.read_output(iid, port)


def wires(patch):
    return sorted((tuple(w["from"]), tuple(w["to"])) for w in patch["wires"])


def test_an_instance_dropped_on_a_wire_goes_in_main_input_to_main_output(ctx):
    """A probe dropped on the wire Pattern -> Router input 1: the Pattern feeds its main input
    (source) and its main output (copy) feeds the Router's input 1, as if patched by hand."""
    with make_host(ctx) as h:
        h.load_patch(pattern_into_router())
        h.apply_edits([{"op": "insert_instance", "instance": {"module": "probe", "id": "probe1"},
                        "on": ["router1", "input1"]}])
        assert wires(h.patch()) == [(("pattern1", "picture"), ("probe1", "source")),
                                    (("probe1", "copy"), ("router1", "input1"))]
        by_hand = pattern_into_router()
        by_hand["instances"].append({"id": "probe1", "module": "probe"})
        by_hand["wires"] = [{"from": ["pattern1", "picture"], "to": ["probe1", "source"]},
                            {"from": ["probe1", "copy"], "to": ["router1", "input1"]}]
        got = frame(h, "router1", "program")
        with make_host(ctx) as whole:
            whole.load_patch(by_hand)
            assert_same_render(got, frame(whole, "router1", "program"))


def test_an_instance_inserted_without_an_id_gets_the_first_free_one(ctx):
    with make_host(ctx) as h:
        h.load_patch(pattern_into_router())
        h.apply_edits([{"op": "insert_instance", "instance": {"module": "probe"}, "on": ["router1", "input1"]}])
        assert "probe1" in [i["id"] for i in h.patch()["instances"]]


@pytest.mark.parametrize("edit, why", [
    ({"module": "flat"}, "no input"),               # nothing to take the wire's picture in
    ({"module": "viewer"}, "no output"),            # nothing to send it on
])
def test_a_module_without_a_main_input_or_output_cant_go_on_a_wire_and_nothing_changes(ctx, edit, why):
    with make_host(ctx) as h:
        h.load_patch(pattern_into_router())
        before = h.patch()
        with pytest.raises(ManifestError, match=why):
            h.apply_edits([{"op": "insert_instance", "instance": edit, "on": ["router1", "input1"]}])
        assert h.patch() == before


def test_inserting_on_a_wire_that_isnt_there_changes_nothing(ctx):
    with make_host(ctx) as h:
        h.load_patch(pattern_into_router())
        before = h.patch()
        with pytest.raises(ManifestError, match="no wire into router1/input2"):
            h.apply_edits([{"op": "insert_instance", "instance": {"module": "probe"}, "on": ["router1", "input2"]}])
        assert h.patch() == before


# --- What the graph pane shows (node_graph.describe)

FRINGES = {"format": 3, "instances": [
    {"id": "fringes", "module": "interference"},
    {"id": "left", "module": "pattern", "position": [40, 120]},
    {"id": "right", "module": "pattern"}],
    "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
              {"from": ["right", "picture"], "to": ["fringes", "coherence"]}]}


def box(shown, iid):
    return next(i for i in shown["instances"] if i["id"] == iid)


def test_boxes_show_each_ports_kind_and_a_field_driven_parameters_own_port(ctx):
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        fringes = box(node_graph.describe(h), "fringes")
    assert [(p["id"], p["kind"]) for p in fringes["inputs"]] == [
        ("beam_a", "picture"), ("beam_b", "picture"), ("path", "picture")]
    assert [(p["id"], p["kind"]) for p in fringes["outputs"]] == [("picture", "picture"), ("phase", "phase")]
    assert [p["id"] for p in fringes["fields"]] == ["coherence", "balance", "path_offset"]


def test_a_wire_has_the_kind_of_the_output_it_comes_from(ctx):
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        shown = node_graph.describe(h)
    assert {(tuple(w["from"]), tuple(w["to"])): w["kind"] for w in shown["wires"]} == {
        (("left", "phase"), ("fringes", "beam_a")): "phase",
        (("right", "picture"), ("fringes", "coherence")): "picture"}
    assert not any(w["feedback"] for w in shown["wires"])


def test_the_wire_that_closes_a_feedback_loop_is_marked_and_only_that_one(ctx):
    # a -> b -> a: the wire into a (first in the patch) closes the loop
    loop = {"format": 3, "instances": [{"id": "a", "module": "accumulate"}, {"id": "b", "module": "accumulate"}],
            "wires": [{"from": ["b", "sum"], "to": ["a", "source"]}, {"from": ["a", "sum"], "to": ["b", "source"]}]}
    with make_host(ctx) as h:
        h.load_patch(loop)
        shown = node_graph.describe(h)
    assert {tuple(w["to"]): w["feedback"] for w in shown["wires"]} == {("a", "source"): True, ("b", "source"): False}


def test_a_routers_growing_inputs_show_as_it_has_them_with_one_spare(ctx):
    with make_host(ctx) as h:
        h.load_patch(pattern_into_router())
        router = box(node_graph.describe(h), "router1")
    assert [p["id"] for p in router["inputs"]] == ["input1", "input2"]


def test_a_router_box_says_it_is_a_router_for_a_drop_onto_it(ctx):
    """A drop onto a Router wires a new input (scoobiekw/MagicLumenSynth#717): the page asks which boxes are."""
    with make_host(ctx) as h:
        h.load_patch(pattern_into_router())
        shown = node_graph.describe(h)
    assert box(shown, "router1")["router"] is True
    assert box(shown, "pattern1")["router"] is False


def test_the_modules_offered_for_a_new_box_say_their_main_ports(ctx):
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        offered = {m["id"]: m for m in node_graph.describe(h)["modules"]}
    assert (offered["pattern"]["main_input"], offered["pattern"]["main_output"]) == ("coordinates", "picture")
    assert (offered["router"]["main_input"], offered["router"]["main_output"]) == ("input1", "program")
    assert (offered["viewer"]["main_input"], offered["viewer"]["main_output"]) == ("picture", None)
    assert offered["interference"]["version"] == "0.3.0"            # the newest, not the frozen 0.1.0 or 0.2.0


def test_each_module_offered_says_its_new_boxs_height_as_drawn(ctx):
    """The page centres a box added from the add menu on the click (#436): it needs its height first."""
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        shown = node_graph.describe(h)
        offered = {m["id"]: m["height"] for m in shown["modules"]}
    for b in shown["instances"]:
        assert offered[b["module"]] == node_graph.box_height(b), b["id"]
    assert len(set(offered.values())) > 1                   # not one height for every module


def test_the_modules_offered_come_in_categories_for_the_add_menu(ctx):
    with make_host(ctx) as h:
        offered = {m["id"]: m["category"] for m in node_graph.describe(h)["modules"]}
    sources = ("pattern", "interference", "polarizer", "texture_in", "ndi_in", "omt_in", "camera_in")
    assert {m: offered[m] for m in sources} == dict.fromkeys(sources, "Sources")
    assert offered["color"] == offered["geometry"] == "Process"
    assert offered["router"] == offered["matrix"] == offered["mixer"] == "Mix and route"
    assert offered["video_out"] == offered["viewer"] == offered["omt_out"] == "Outputs"
    assert set(offered.values()) == set(node_graph.CATEGORIES) - {"Shaders"}     # no shaders or plugins here



def test_each_box_carries_its_modules_category_and_every_category_has_an_outline_colour(ctx):
    """The page outlines a box in its module's category's colour (node_graph.CATEGORY_COLOURS): each
    box says its category, the add menu's, and the description carries a colour for every one."""
    with make_host(ctx) as h:
        h.load_patch(pattern_into_router())
        shown = node_graph.describe(h)
    assert {b["id"]: b["category"] for b in shown["instances"]} == {"pattern1": "Sources", "router1": "Mix and route"}
    offered = {m["id"]: m["category"] for m in shown["modules"]}
    assert all(b["category"] == offered[b["module"]] for b in shown["instances"])
    assert set(shown["categories"]) == set(node_graph.CATEGORIES)
    assert len(set(shown["categories"].values())) == len(node_graph.CATEGORIES)        # each its own


# --- Placing boxes

def test_a_moved_box_keeps_its_place_in_the_saved_patch_and_nothing_compiles(ctx):
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        frame(h, "fringes")
        compiles = h.status()["compiles"]
        h.apply_edits([{"op": "place", "id": "right", "position": [300, 80.5]}])
        assert h.status()["compiles"] == compiles
        assert box(node_graph.describe(h), "right")["position"] == [300, 80.5]
        patch = h.patch()
    assert {i["id"]: i.get("position") for i in patch["instances"]} == {
        "fringes": None, "left": [40, 120], "right": [300, 80.5]}
    with make_host(ctx) as again:
        again.load_patch(patch)
        assert box(node_graph.describe(again), "right")["position"] == [300, 80.5]


def test_a_box_can_be_placed_above_and_left_of_the_others(ctx):
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        h.apply_edits([{"op": "place", "id": "right", "position": [-150, -60]}])
        assert box(node_graph.describe(h), "right")["position"] == [-150, -60]
        patch = h.patch()
    with make_host(ctx) as again:
        again.load_patch(patch)
        assert box(node_graph.describe(again), "right")["position"] == [-150, -60]


def test_placing_a_box_at_null_takes_its_position_away(ctx):
    # Undo (of a Tidy, #131) puts back a box that had no position as having none
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        compiles = h.status()["compiles"]
        h.apply_edits([{"op": "place", "id": "left", "position": None}])
        assert h.status()["compiles"] == compiles
        assert box(node_graph.describe(h), "left")["position"] is None
        assert "position" not in next(i for i in h.patch()["instances"] if i["id"] == "left")


def test_unplaced_boxes_are_laid_out_below_the_placed_ones_which_never_move(ctx):
    # #131: a box without a position gets the layout's place, clear of every placed box
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        shown = node_graph.describe(h)
    left = box(shown, "left")
    assert left["place"] == left["position"] == [40, 120]
    bottom = 120 + node_graph.box_height(left)
    for iid in ("fringes", "right"):
        assert box(shown, iid)["position"] is None
        assert box(shown, iid)["place"][1] >= bottom
    assert box(shown, "right")["place"][0] < box(shown, "fringes")["place"][0]     # wired left to right


def test_tidy_places_every_box_in_one_edit_that_compiles_nothing_and_its_undo_restores_them(ctx):
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        frame(h, "fringes")
        compiles, before = h.status()["compiles"], h.patch()
        positions = node_graph.tidy(h)
        assert h.status()["compiles"] == compiles
        assert {b["id"]: b["position"] for b in node_graph.describe(h)["instances"]} == positions
        h.undo()                                    # one ordinary undo step (#247)
        assert h.status()["compiles"] == compiles
        assert h.patch() == before


def test_a_box_cant_be_placed_at_a_position_that_isnt_one_and_nothing_changes(ctx):
    with make_host(ctx) as h:
        h.load_patch(FRINGES)
        before = h.patch()
        with pytest.raises(ManifestError, match="position"):
            h.apply_edits([{"op": "place", "id": "right", "position": ["far", 2]}])
        assert h.patch() == before


# --- The saved patch is what the graph shows

def shows(host):
    """The graph pane's boxes and wires."""
    shown = node_graph.describe(host)
    return ({i["id"]: i["module"] for i in shown["instances"]},
            sorted((tuple(w["from"]), tuple(w["to"])) for w in shown["wires"]))


def saved(host):
    patch = host.patch()
    return {i["id"]: i["module"] for i in patch["instances"]}, wires(patch)


def test_after_adding_wiring_inserting_unwiring_and_removing_the_saved_patch_is_what_the_graph_shows(ctx):
    with make_host(ctx) as h:
        h.load_patch(pattern_into_router())
        steps = [
            [{"op": "add_instance", "instance": {"module": "pattern", "position": [10, 300]}}],   # dropped clear
            [{"op": "add_wire", "from": ["pattern2", "picture"], "to": ["router1", "input2"]}],   # of any wire
            [{"op": "insert_instance", "instance": {"module": "probe"}, "on": ["router1", "input2"]}],
            [{"op": "remove_wire", "to": ["router1", "input1"]}],
            [{"op": "remove_instance", "id": "pattern1"}],
        ]
        for edits in steps:
            h.apply_edits(edits)
            frame(h, "router1", "program")
            assert shows(h) == saved(h)
        assert shows(h) == ({"router1": "router", "pattern2": "pattern", "probe1": "probe"},
                            [(("pattern2", "picture"), ("probe1", "source")),
                             (("probe1", "copy"), ("router1", "input2"))])
        assert box(node_graph.describe(h), "pattern2")["position"] == [10, 300]
