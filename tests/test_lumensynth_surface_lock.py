"""A surface's padlock and the Outputs window's respect for it and for the Mapping's own lock
(MagicLumenSynth#957), through the headless Host: the pane's edits ("hand": true) can't change a
locked surface, its eye included, while OSC, MIDI, the keystone, mapping files and undo still can
(locking and unlocking are steps of the
Mapping's Undo, so it needs no refusing).
The patch keeps the padlock, one undo step, and one without it loads as before. The pane's side of
it is in test_lumensynth_surface_lock_page.py."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
sys.path.insert(0, ROOT)

pytest.importorskip("moderngl")
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping import mapped  # noqa: E402
from test_lumensynth_mapping import surfaces  # noqa: E402
from test_lumensynth_mapping_blend import TEST_MODULES  # noqa: E402

LEFT = {"name": "Left", "to": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}
RIGHT = {"name": "Right", "to": [[0.5, 0], [1, 0], [1, 1], [0.5, 1]]}
VISIBLE = "/lumensynth/map1/surface1_visible"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as h:
        h.load_patch(mapped(surfaces(LEFT, RIGHT)))
        yield h


def hand(op, **fields):
    """An edit as the Outputs window sends it."""
    return {"op": op, "id": "map1", "hand": True, **fields}


def lock(host, sid="surface1", locked=True):
    host.apply_edits([hand("map_surface", surface=sid, locked=locked)])


def field(host, sid="surface1"):
    return next(s for s in host.mapping("map1")["mapping"]["surfaces"] if s["id"] == sid)


def visible(host, sid="surface1"):
    return dict(host.controls())[f"/lumensynth/map1/{sid}_visible"][0]


def refused(host, *edits):
    before = host.patch()
    with pytest.raises(ManifestError, match="locked"):
        host.apply_edits(list(edits))
    assert host.patch() == before


# --- The padlock in the patch

def test_the_padlock_is_one_undo_step_saved_with_the_patch_and_leaves_no_field_when_off(host, ctx, tmp_path):
    before = host.patch()
    lock(host)
    assert field(host)["locked"] is True and "locked" not in field(host, "surface2")
    host.apply_edits([{"op": "map_undo", "id": "map1"}])
    assert host.patch() == before
    host.apply_edits([{"op": "map_redo", "id": "map1"}])
    path = str(tmp_path / "p.json")
    host.save_patch(path)
    saved = host.patch()
    host.load_patch(mapped())
    with open(path, encoding="utf-8") as f:
        host.load_patch(json.load(f))
    assert host.patch() == saved and field(host)["locked"] is True
    lock(host, locked=False)
    assert "locked" not in field(host)


def test_a_patch_without_the_field_keeps_no_field_through_an_edit(host):
    host.apply_edits([{"op": "map_surface", "id": "map1", "surface": "surface1", "name": "New"}])
    assert all("locked" not in s for s in host.mapping("map1")["mapping"]["surfaces"])


def test_a_padlock_that_isnt_true_or_false_is_refused(host):
    before = host.patch()
    with pytest.raises(ManifestError, match="true or false"):
        host.apply_edits([hand("map_surface", surface="surface1", locked="yes")])
    assert host.patch() == before


# --- What it stops

@pytest.mark.parametrize("edit", [
    hand("map_points", surface="surface1", which="to", points=[[1, 0.1, 0.1]]),        # a drag
    hand("map_points", surface="surface1", which="from", points=[[1, 0.1, 0.1]]),
    hand("map_transform", which="to", points=[["surface1", n] for n in (1, 2, 3, 4)], move=[3, 0]),     # a nudge
    hand("map_transform", which="to", points=[["surface1", 1], ["surface1", 2]], rotate=45),
    hand("map_surface", surface="surface1", name="Other"),                              # typed values
    hand("map_surface", surface="surface1", input=2),
    hand("map_surface", surface="surface1", flip=[True, False]),
    hand("map_surface", surface="surface1", turn=1),
    hand("map_surface", surface="surface1", soft=[0.1, 0, 0, 0]),
    hand("map_surface", surface="surface1", locked=False, name="Other"),                # unlocked only after it
    hand("map_cycle", surface="surface1"),
    hand("map_mesh", surface="surface1", rows=3, cols=3),
    hand("map_mesh", surface="surface1", bend=[0.1, 0, 0, 0]),
    hand("map_remove", surface="surface1"),                                             # Delete
    hand("map_weld", points=[["surface2", 3], ["surface1", 2]]),       # would move its corner onto surface2's
])
def test_a_locked_surface_refuses_the_panes_edit(host, edit):
    lock(host)
    refused(host, edit)


def test_a_locked_surface_refuses_its_mesh_points_and_a_welded_partners_drag(host):
    host.apply_edits([hand("map_mesh", surface="surface1", rows=2, cols=2),
                      hand("map_weld", points=[["surface1", 2], ["surface2", 1]])])
    lock(host)
    refused(host, hand("map_points", surface="surface1", which="mesh", points=[[1, 1, 0.3, 0.3]]))
    refused(host, hand("map_transform", which="to", points=[["surface1", 1, 1]], move=[1, 0]))
    refused(host, hand("map_points", surface="surface2", which="to", points=[[1, 0.6, 0.1]]))
    refused(host, hand("map_transform", which="to", points=[["surface2", 1]], move=[2, 0]))
    host.apply_edits([hand("map_points", surface="surface2", which="to", points=[[3, 0.9, 0.9]])])   # not welded
    assert field(host, "surface2")["to"][2] == [0.9, 0.9]


def test_a_move_of_several_surfaces_moves_none_of_them_when_one_is_locked(host):
    lock(host)
    refused(host, hand("map_transform", which="to", move=[4, 0],
                       points=[[s, n] for s in ("surface1", "surface2") for n in (1, 2, 3, 4)]))


def test_the_panes_eye_is_refused_and_every_other_way_to_it_still_works(host):
    lock(host)
    assert not host.apply_control_message(VISIBLE, [0], hand=True) and visible(host)
    assert host.apply_control_message("/lumensynth/map1/surface2_visible", [0], hand=True)
    assert host.apply_control_message(VISIBLE, [0]) and not visible(host)      # OSC, MIDI, the parameters card
    lock(host, locked=False)
    assert host.apply_control_message(VISIBLE, [1], hand=True) and visible(host)


def test_an_unlocked_surface_takes_the_panes_edits_and_a_snap_to_the_locked_one(host):
    lock(host)
    host.apply_edits([hand("map_points", surface="surface2", which="to", points=[[1, 0.51, 0.02]],
                           snap=[0.05, 0.05])])
    assert field(host, "surface2")["to"][0] == [0.5, 0.0]                         # onto the locked corner
    assert field(host)["to"][1] == [0.5, 0.0]


def test_a_drag_snaps_to_no_surface_named_in_snap_skip(host):
    host.apply_edits([hand("map_points", surface="surface1", which="to", points=[[2, 0.6, 0.2]])])
    drag = hand("map_points", surface="surface2", which="to", points=[[1, 0.61, 0.22]],   # clear of the edges (#960)
                snap=[0.05, 0.05])
    host.apply_edits([{**drag, "snap_skip": ["surface1"]}])
    assert field(host, "surface2")["to"][0] == [0.61, 0.22]
    host.apply_edits([drag])
    assert field(host, "surface2")["to"][0] == [0.6, 0.2]
    with pytest.raises(ManifestError, match="snap_skip"):
        host.apply_edits([hand("map_points", surface="surface2", which="to", points=[[1, 0.5, 0]], snap_skip="x")])


def test_a_copy_of_a_locked_surface_starts_unlocked(host):
    lock(host)
    host.apply_edits([hand("map_add", copy="surface1")])
    assert [s.get("locked") for s in host.mapping("map1")["mapping"]["surfaces"]] == [True, None, None]


def test_the_locked_surface_may_be_reordered_and_the_others_changed_around_it(host):
    lock(host)
    host.apply_edits([hand("map_order", order=["surface2", "surface1"]),
                      hand("map_remove", surface="surface2"),
                      hand("map_add", surface={"name": "Floor"})])
    assert field(host)["name"] == "Left"


# --- What it leaves alone

def test_osc_the_keystone_and_a_mapping_file_still_move_a_locked_surface(host):
    lock(host)
    assert host.apply_control_message("/lumensynth/map1/surface/surface1/corner/1", [0.05, 0.05])
    assert field(host)["to"][0] == [0.05, 0.05]
    assert host.apply_control_message("/lumensynth/map1/surface/surface1/nudge", [1, 1])
    assert field(host)["to"][0] != [0.05, 0.05]
    host.apply_edits([hand("map_keystone", points=[[1, 0.1, 0.1]])])     # the pane's keystone included
    assert field(host)["locked"] is True
    host.save_mapping("map1", "kept")
    host.apply_edits([hand("map_keystone", reset=True)])
    assert host.apply_control_message("/lumensynth/map1/surface/surface1/corner/3", [0.4, 0.9])
    host.load_mapping("map1", "kept")
    assert field(host)["to"][2] != [0.4, 0.9]


def test_undo_takes_back_what_moved_a_locked_surface(host):
    lock(host)
    moved = field(host)["to"]
    host.apply_edits([hand("map_keystone", points=[[2, 0.9, 0.1]])])
    assert field(host)["to"] != moved
    host.apply_edits([hand("map_undo")])
    assert field(host)["to"] == moved


def test_a_swap_of_the_padlock_off_and_a_drag_in_one_batch_applies(host):
    lock(host)
    host.apply_edits([hand("map_surface", surface="surface1", locked=False),
                      hand("map_points", surface="surface1", which="to", points=[[1, 0.1, 0.1]])])
    assert field(host)["to"][0] == [0.1, 0.1]


# --- The Mapping's own lock (#465)

def mapping_locked(host):
    host.apply_edits([hand("map_add", mask={}), {"op": "lock", "id": "map1", "locked": True}])


@pytest.mark.parametrize("edit", [
    hand("map_points", surface="surface2", which="to", points=[[1, 0.1, 0.1]]),
    hand("map_transform", which="to", points=[["surface1", 1]], move=[3, 0]),
    hand("map_surface", surface="surface2", name="Other"),
    hand("map_remove", surface="surface2"),
    hand("map_add", surface={}),
    hand("map_order", order=["surface2", "surface1"]),
    hand("map_points", mask="mask1", points=[[1, 0.1, 0.1]]),
    hand("map_mask", mask="mask1", enabled=False),
    hand("map_remove", mask="mask1"),
    hand("map_add", mask={}),
])
def test_a_locked_mapping_refuses_the_panes_changes_to_its_surfaces_and_masks(host, edit):
    mapping_locked(host)
    refused(host, edit)


def test_a_locked_mapping_refuses_the_panes_unweld(host):
    host.apply_edits([hand("map_weld", points=[["surface1", 2], ["surface2", 1]])])
    mapping_locked(host)
    refused(host, hand("map_unweld", points=[["surface1", 2]]))


def test_a_locked_mapping_still_takes_the_padlock_the_keystone_and_osc_but_not_the_eye(host):
    mapping_locked(host)
    assert not host.apply_control_message(VISIBLE, [0], hand=True) and visible(host)
    lock(host)
    lock(host, "surface2")
    lock(host, "surface2", False)
    assert field(host)["locked"] is True
    host.apply_edits([hand("map_keystone", points=[[1, 0.1, 0.1]])])
    assert host.apply_control_message("/lumensynth/map1/surface/surface2/corner/1", [0.2, 0.2])
    assert field(host, "surface2")["to"][0] == [0.2, 0.2]
    host.apply_edits([{"op": "lock", "id": "map1", "locked": False}])
    host.apply_edits([hand("map_surface", surface="surface2", name="Free")])
    assert field(host, "surface2")["name"] == "Free"


# --- The keystone's own lock

def lock_keystone(host, locked=True):
    host.apply_edits([hand("lock", locked=locked, part="keystone")])


def box(host):
    return next(i for i in host.patch()["instances"] if i["id"] == "map1")


def test_the_mappings_lock_leaves_the_keystone_free_and_its_own_lock_holds_it(host):
    host.apply_edits([{"op": "lock", "id": "map1", "locked": True}])
    host.apply_edits([hand("map_keystone", points=[[1, 0.1, 0.1]])])
    moved = field(host)["to"]
    lock_keystone(host)
    refused(host, hand("map_keystone", points=[[1, 0.2, 0.2]]))
    refused(host, hand("map_keystone", reset=True))
    assert field(host)["to"] == moved
    assert host.apply_control_message("/lumensynth/map1/keystone/2", [0.9, 0.05])     # OSC still moves it
    assert field(host)["to"] != moved
    host.apply_edits([{"op": "lock", "id": "map1", "locked": False}])     # one lock off leaves the other
    assert box(host)["keystone_locked"] is True and "locked" not in box(host)


def test_the_keystones_lock_is_saved_with_the_patch_and_a_copy_starts_without(host):
    lock_keystone(host)
    host.load_patch(host.patch())
    assert box(host)["keystone_locked"] is True
    refused(host, hand("map_keystone", points=[[1, 0.2, 0.2]]))
    host.apply_edits([{"op": "add_instance", "instance": {**box(host), "id": "map2"}}])
    assert "keystone_locked" not in next(i for i in host.patch()["instances"] if i["id"] == "map2")
    lock_keystone(host, False)
    assert "keystone_locked" not in box(host)
    with pytest.raises(ManifestError, match="part"):
        host.apply_edits([{"op": "lock", "id": "map1", "locked": True, "part": "surfaces"}])


# --- Locking is a step of the Mapping's Undo

def undo(host):
    host.apply_edits([hand("map_undo")])


def redo(host):
    host.apply_edits([hand("map_redo")])


def keystone_drag(host, at=0.1):
    host.apply_edits([hand("map_keystone", points=[[1, at, at]])])


def drag(host, at):
    host.apply_edits([hand("map_points", surface="surface1", which="to", points=[[1, at, at]])])


def corners(host):
    return field(host)["to"]


def lock_mapping(host):
    host.apply_edits([{"op": "lock", "id": "map1", "locked": True}])


# each lock: how it is put on, and whether it is
LOCKS = {"mapping": (lock_mapping, lambda h: box(h).get("locked", False)),
         "keystone": (lambda h: lock_keystone(h), lambda h: box(h).get("keystone_locked", False)),
         "padlock": (lambda h: lock(h), lambda h: field(h).get("locked", False))}


@pytest.mark.parametrize("name", ["mapping", "padlock"])     # neither stops a keystone drag
def test_two_undos_take_back_a_stray_keystone_drag_and_then_the_lock(host, name):
    on, is_on = LOCKS[name]
    start = corners(host)
    on(host)
    keystone_drag(host)
    moved = corners(host)
    undo(host)
    assert corners(host) == start and is_on(host)
    undo(host)
    assert corners(host) == start and not is_on(host)
    redo(host)
    assert corners(host) == start and is_on(host)
    redo(host)
    assert corners(host) == moved and is_on(host)


@pytest.mark.parametrize("name", list(LOCKS))
def test_nothing_from_before_a_lock_is_taken_back_while_it_is_on(host, name):
    on, is_on = LOCKS[name]
    start = corners(host)
    keystone_drag(host)
    moved = corners(host)
    on(host)
    undo(host)                              # the lock first
    assert not is_on(host) and corners(host) == moved
    undo(host)
    assert corners(host) == start
    redo(host)
    assert not is_on(host) and corners(host) == moved
    redo(host)
    assert is_on(host) and corners(host) == moved


def test_a_lock_pressed_again_adds_no_step(host):
    start = corners(host)
    keystone_drag(host)
    moved = corners(host)
    for on, _ in LOCKS.values():
        on(host)
        on(host)
    for _ in LOCKS:
        undo(host)
    assert not any(is_on(host) for _, is_on in LOCKS.values()) and corners(host) == moved
    undo(host)
    assert corners(host) == start


def test_a_lock_press_is_never_folded_into_the_drag_under_way(host):
    start = corners(host)
    host.apply_edits([hand("map_gesture", gesture="start")])
    drag(host, 0.1)
    first = corners(host)
    lock_keystone(host)                     # leaves surfaces free
    drag(host, 0.2)
    host.apply_edits([hand("map_gesture", gesture="end")])
    undo(host)
    assert corners(host) == first and box(host)["keystone_locked"] is True
    undo(host)
    assert corners(host) == first and "keystone_locked" not in box(host)
    undo(host)
    assert corners(host) == start


def test_a_lock_the_node_graphs_undo_turns_is_a_step_too(host):
    start = corners(host)
    keystone_drag(host)
    moved = corners(host)
    lock_mapping(host)
    host.apply_edits([{"op": "undo"}])      # the node graph's: the lock off
    assert "locked" not in box(host)
    host.apply_edits([{"op": "redo"}])      # and on again
    assert box(host)["locked"] is True
    for _ in range(6):
        undo(host)
        if box(host).get("locked"):
            assert corners(host) == moved   # nothing moves under the lock
    assert corners(host) == start


@pytest.mark.parametrize("turn", [
    {"op": "lock", "id": "map1", "locked": True},
    {"op": "lock", "id": "map1", "locked": True, "part": "keystone"},
    {"op": "map_surface", "id": "MAP1", "surface": "surface1", "locked": True},
])
def test_a_lock_and_an_undo_dont_go_in_one_batch(host, turn):
    start = corners(host)
    keystone_drag(host)
    moved = corners(host)
    for batch in ([hand("map_undo"), turn], [turn, hand("map_undo")]):
        refused(host, *batch)                   # else the lock would be no step of its own
    assert corners(host) == moved
    undo(host)
    assert corners(host) == start
