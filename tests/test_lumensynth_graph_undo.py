"""Undo and Redo for node-graph edits (scoobiekw/MagicLumenSynth#247), headless through the Host:
each live-edit batch (Host.apply_edits) that changes the graph's structure or layout is one undo
step; Undo puts back what it changed, and leaves alone parameter values set since by controls.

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
from lumensynth import graph_history  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping import mapped  # noqa: E402
from test_lumensynth_midi_learn import NOTE_ON  # noqa: E402
from test_lumensynth_midi_learn import Controller  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64

LEFT = {"id": "left", "module": "pattern", "name": "Deck A", "position": [40, 120],
        "params": {"pattern": "circles", "spacing": 0.05, "spin": 10.0},
        "mods": {"spacing": {"shape": "sine", "sync": False, "rate": 0.5, "phase": 0.0, "depth": 0.2}}}
RIGHT = {"id": "right", "module": "pattern", "params": {"spacing": 0.04, "angle": 12.0}}
FRINGES = {"id": "fringes", "module": "interference", "params": {"wavelength": 610.0}}
PATCH = {"format": 1, "instances": [FRINGES, LEFT, RIGHT],
         "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
                   {"from": ["right", "phase"], "to": ["fringes", "beam_b"]}]}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, folder=None):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
                folder=None if folder is None else str(folder))


def loaded(ctx, patch=PATCH, folder=None):
    h = make_host(ctx, folder)
    h.load_patch(copy.deepcopy(patch))
    h.run_frame()
    return h


def inst(patch, iid):
    return next((i for i in patch["instances"] if i["id"] == iid), None)


def wires(patch):
    return sorted((tuple(w["from"]), tuple(w["to"])) for w in patch["wires"])


def test_removing_an_instance_with_mods_and_wires_then_undo_brings_it_back_identical(ctx):
    with loaded(ctx) as h:
        before = h.patch()
        h.remove_instance("left")
        assert inst(h.patch(), "left") is None
        assert h.history() == {"undo": "Remove Deck A", "redo": None}
        h.undo()
        assert h.patch() == before                  # same id, params, mods, position and wires
        assert inst(h.patch(), "left")["mods"]["spacing"]["depth"] == 0.2
        assert h.history() == {"undo": None, "redo": "Remove Deck A"}


def test_undoing_a_wire_leaves_a_fader_moved_since_where_it_was_put(ctx):
    with loaded(ctx) as h:
        h.remove_wire(("fringes", "beam_b"))
        h.add_wire(("right", "phase"), ("fringes", "beam_b"))
        h.apply_control_message("/lumensynth/right/spacing", [0.07])
        h.undo()
        assert ("right", "phase") not in [f for f, _ in wires(h.patch())]
        assert inst(h.patch(), "right")["params"]["spacing"] == pytest.approx(0.07)


def test_undo_then_redo_gives_the_same_patch(ctx):
    with loaded(ctx) as h:
        h.apply_edits([{"op": "add_instance", "instance": {"module": "pattern", "id": "extra"}},
                       {"op": "add_wire", "from": ["extra", "phase"], "to": ["fringes", "beam_b"]},
                       {"op": "place", "id": "left", "position": [300, 10]},
                       {"op": "rename", "id": "right", "name": "Deck B"}])
        after = h.patch()
        h.undo()
        assert h.patch() != after
        h.redo()
        assert h.patch() == after


def test_each_batch_is_one_step_and_a_new_edit_after_undo_clears_redo(ctx):
    with loaded(ctx) as h:
        start = h.patch()
        h.apply_edits([{"op": "place", "id": "left", "position": [1, 2]}])
        h.apply_edits([{"op": "place", "id": "right", "position": [3, 4]}])
        h.undo()
        assert h.history()["redo"] == "Move right"
        h.apply_edits([{"op": "rename", "id": "left", "name": "Deck C"}])
        assert h.history() == {"undo": "Rename Deck A", "redo": None}
        with pytest.raises(ManifestError, match="Nothing to redo"):
            h.redo()
        h.undo()
        h.undo()
        assert h.patch() == start
        with pytest.raises(ManifestError, match="Nothing to undo"):
            h.undo()


def test_tidy_is_one_undo_step_that_puts_every_box_back(ctx):
    with loaded(ctx) as h:
        before = h.patch()
        positions = node_graph.tidy(h)
        assert {b["id"]: b["position"] for b in node_graph.describe(h)["instances"]} == positions
        assert h.history()["undo"] == "Tidy"
        h.undo()
        assert h.patch() == before


def test_edits_that_change_nothing_in_the_graph_are_not_steps(ctx):
    with loaded(ctx) as h:
        node_graph.tidy(h)
        node_graph.tidy(h)                          # already tidy: nothing moves
        h.apply_edits([])                           # a plugin rescan's
        h.apply_control_message("/lumensynth/left/spacing", [0.06])
        h.undo()                                    # the first Tidy
        assert h.history() == {"undo": None, "redo": "Tidy"}


def test_osc_undo_and_redo_are_triggers_and_midi_learn_binds_them(ctx, tmp_path):
    with loaded(ctx, folder=tmp_path) as h:
        before = h.patch()
        assert h.apply_control_message("/lumensynth/instance/remove", ["right"])
        assert h.apply_control_message("/lumensynth/undo", [])
        assert h.patch() == before
        assert h.apply_control_message("/lumensynth/redo", [])
        assert inst(h.patch(), "right") is None
        addresses = [t["address"] for t in h.triggers() if t["instance"] is None]
        assert {"/lumensynth/undo", "/lumensynth/redo"} <= set(addresses)
        pad = Controller(h)
        h.midi_map.learn("/lumensynth/undo")
        pad.send(NOTE_ON | 9, 40, 100)              # binds it
        pad.send(NOTE_ON | 9, 40, 100)
        h.run_frame()
        assert h.patch() == before


def test_osc_undo_with_nothing_to_undo_is_refused(ctx):
    with loaded(ctx) as h:
        assert h.apply_control_message("/lumensynth/undo", []) is False


def test_the_mapping_panes_undo_keeps_its_own_history_apart_from_the_graphs(ctx):
    with loaded(ctx, mapped()) as h:
        start = h.mapping("map1")["mapping"]
        h.apply_edits([{"op": "place", "id": "src1", "position": [10, 10]}])
        h.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "points": [[1, 0.3, 0]]}])
        assert h.history()["undo"] == "Move src1"          # a Mapping's surfaces are not graph steps
        h.apply_edits([{"op": "map_undo", "id": "map1"}])   # its Ctrl+Z: only that Mapping's surfaces
        assert h.mapping("map1")["mapping"] == start
        assert inst(h.patch(), "src1")["position"] == [10, 10]
        h.apply_edits([{"op": "map_redo", "id": "map1"}])
        moved = h.mapping("map1")["mapping"]
        h.undo()                                            # the graph's: the box, not the surface
        assert "position" not in inst(h.patch(), "src1")
        assert h.mapping("map1")["mapping"] == moved


def test_opening_a_patch_empties_the_history(ctx):
    with loaded(ctx) as h:
        h.remove_instance("left")
        h.undo()
        h.remove_instance("right")
        h.load_patch(copy.deepcopy(PATCH))
        assert h.history() == {"undo": None, "redo": None}


def test_an_undo_that_no_longer_applies_fails_cleanly_and_changes_nothing(ctx):
    with loaded(ctx) as h:
        h.remove_instance("right")
        h.undo()
        # the patch changed behind the history's back (a step it never saw)
        h._graph_history.redo[-1]["before"]["instances"].append({"id": "ghost", "module": "pattern"})
        now = h.patch()
        with pytest.raises(ManifestError, match="changed"):
            h.redo()
        assert h.patch() == now


def test_a_failed_edit_is_no_step(ctx):
    with loaded(ctx) as h:
        with pytest.raises(ManifestError):
            h.apply_edits([{"op": "remove_instance", "id": "nobody"}])
        assert h.history() == {"undo": None, "redo": None}


def test_undo_is_a_batch_of_its_own(ctx):
    with loaded(ctx) as h:
        h.remove_instance("right")
        with pytest.raises(ManifestError, match="own"):
            h.apply_edits([{"op": "undo"}, {"op": "place", "id": "left", "position": [0, 0]}])


def test_the_history_is_bounded(ctx):
    with loaded(ctx) as h:
        for n in range(graph_history.LIMIT + 5):
            h.apply_edits([{"op": "place", "id": "left", "position": [n, 0]}])
        assert len(h._graph_history.undo) == graph_history.LIMIT


def test_labels_name_what_a_batch_did():
    before = {"instances": [{"id": "pattern3", "module": "pattern", "name": "Pattern 3"},
                            {"id": "mix1", "module": "mixer", "name": "Mix"}], "wires": []}
    label = graph_history.label
    assert label(before, [{"op": "remove_instance", "id": "pattern3"}]) == "Remove Pattern 3"
    assert label(before, [{"op": "add_instance", "instance": {"module": "noise", "id": "noise1"}}]) == "Add Noise 1"
    assert label(before, [{"op": "add_instance", "instance": {"module": "noise"}}]) == "Add noise"
    after = {"instances": [*before["instances"], {"id": "noise2", "module": "noise", "name": "Noise 2"}]}
    assert label(before, [{"op": "add_instance", "instance": {"module": "noise"}}], after) == "Add Noise 2"
    assert label(before, [{"op": "add_wire", "from": ["pattern3", "phase"], "to": ["mix1", "a"]}]) == "Wire Pattern 3 to Mix"
    assert label(before, [{"op": "remove_wire", "to": ["mix1", "a"]}]) == "Remove wire into Mix"
    assert label(before, [{"op": "place", "id": "mix1", "position": [0, 0]}] * 2) == "Move Mix"
    assert label(before, [{"op": "place", "id": "mix1", "position": [0, 0]},
                          {"op": "place", "id": "pattern3", "position": [0, 0]}]) == "Move 2 boxes"
    assert label(before, [{"op": "remove_wire", "to": ["mix1", "a"]},
                          {"op": "add_wire", "from": ["pattern3", "phase"], "to": ["mix1", "b"]}]) == "Rewire Mix"
    assert label(before, [{"op": "remove_instance", "id": "pattern3"},
                          {"op": "remove_instance", "id": "mix1"}]) == "Remove 2 boxes"
    assert label(before, [{"op": "rename", "id": "mix1", "name": "X"}]) == "Rename Mix"


def test_a_projector_window_closed_by_esc_still_applies_at_the_next_frame(ctx):
    # its edit waits in the same queue as edits from other threads, which now carry their label
    with loaded(ctx, mapped()) as h:
        h.apply_edits([{"op": "map_screen", "id": "map1", "screen": {"name": "B", "x": 1920, "y": 0, "width": 1920, "height": 1080}}])
        h._projector_closed("map1")
        h.run_frame()
        assert h.mapping("map1")["mapping"]["screen"]["window"] is False


@pytest.mark.parametrize("act, label", [
    (lambda h, text: node_graph.paste(h, text), "Paste"),
    (lambda h, text: node_graph.paste(h, text, inputs=True), "Paste with inputs"),
    (lambda h, text: node_graph.duplicate(h, ["left", "right"]), "Duplicate"),
])
def test_paste_paste_with_inputs_and_duplicate_are_one_named_step_each(ctx, act, label):
    # scoobiekw/MagicLumenSynth#242's actions on the history: one Ctrl+Z takes back every box they add
    with loaded(ctx) as h:
        text = node_graph.copy_text(h, ["left", "right"])
        before = h.patch()
        ids = act(h, text)
        assert len(ids) == 2 and h.history() == {"undo": label, "redo": None}
        h.undo()
        assert h.patch() == before
        h.redo()
        assert {i["id"] for i in h.patch()["instances"]} >= set(ids)


def test_deleting_or_moving_several_boxes_is_one_step_each(ctx):
    # the page posts each as one /api/edit batch
    with loaded(ctx) as h:
        start = h.patch()
        h.apply_edits([{"op": "place", "id": i, "position": [10 * n, 5]} for n, i in enumerate(("left", "right"))])
        moved = h.patch()
        h.apply_edits([{"op": "remove_instance", "id": i} for i in ("left", "right")])
        assert h.history()["undo"] == "Remove 2 boxes"
        h.undo()
        assert h.patch() == moved and h.history()["undo"] == "Move 2 boxes"
        h.undo()
        assert h.patch() == start
