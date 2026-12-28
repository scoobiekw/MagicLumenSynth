"""The edit lock (edit_lock.py): on air nothing rebuilds the patch until editing is unlocked by hand.

The GL tests skip without an OpenGL 3.3 context."""
import copy
import threading

import pytest

pytest.importorskip("moderngl")
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import edit_lock  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_edits import RIGHT  # noqa: E402
from test_lumensynth_edits import TEST_MODULES  # noqa: E402
from test_lumensynth_edits import one_pattern  # noqa: E402

ADD = [{"op": "add_instance", "instance": copy.deepcopy(RIGHT)}]
LOCKED = "Editing is locked: .* is on air"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, monkeypatch, tmp_path):
    """A Host whose Output "fringes" is on air (host.shown)."""
    with Host((64, 48), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as host:
        host.shown = []
        monkeypatch.setattr(host, "shown_outputs", lambda: host.shown)
        host.load_patch(one_pattern())
        host.run_frame()
        host.shown = ["fringes"]
        yield host


def from_another_thread(fn):
    said = []

    def run():
        try:
            fn()
        except ValueError as e:
            said.append(str(e))
    t = threading.Thread(target=run)
    t.start()
    t.join()
    return said


def test_going_on_air_locks_editing_and_unlocking_it_lets_edits_in(host):
    before, graph = host.patch(), host.graph
    assert host.edit_lock()["locked"] and "is on air" in host.edit_lock()["why"]
    with pytest.raises(ManifestError, match=LOCKED):
        host.apply_edits(ADD)
    assert host.graph is graph and host.patch() == before
    host.lock_edits(False)
    assert host.edit_lock() == {"on_air": host.edit_lock()["on_air"], "locked": False, "why": ""}
    host.apply_edits(ADD)
    assert "right" in host.graph.instances
    host.lock_edits(True)
    with pytest.raises(ManifestError, match=LOCKED):
        host.undo()
    assert "right" in host.graph.instances


def test_off_air_nothing_is_locked_and_there_is_nothing_to_unlock(host):
    host.shown = []
    assert host.edit_lock() == {"on_air": [], "locked": False, "why": ""}
    host.lock_edits(False)                          # doesn't carry over to the next time on air
    host.apply_edits(ADD)
    host.shown = ["fringes"]
    assert host.edit_lock()["locked"]


def test_what_compiles_nothing_stays_free(host):
    host.apply_edits([{"op": "place", "id": "left", "position": [40, 50]}, {"op": "rename", "id": "left", "name": "Rings"}])
    assert host.graph.instances["left"].name == "Rings"
    assert host.apply_control_message("/lumensynth/left/spacing", [0.07])


def test_an_edit_over_osc_is_locked_out_too(host):
    said = from_another_thread(lambda: host.apply_edits(ADD))
    assert said and "Editing is locked" in said[0]
    from_another_thread(lambda: host.apply_control_message("/lumensynth/instance/add", ["pattern", "more"]))
    host.run_frame()
    host.run_frame()
    assert "more" not in host.graph.instances


def test_an_edit_sent_before_the_lock_engaged_still_lands(host):
    host.shown = []
    assert from_another_thread(lambda: host.apply_edits(ADD)) == []
    host.shown = ["fringes"]
    host.run_frame()
    host.run_frame()
    assert "right" in host.graph.instances


def test_a_groups_swap_is_a_cue_and_goes_in_while_locked(host):
    host.shown = []
    host.apply_edits([{"op": "group", "ids": ["left"], "id": "side", "name": "Side"}])
    node_graph.save_group(host, "side", "Rings")
    host.shown = ["fringes"]
    graph = host.graph
    host.swap_group("side", "Rings")
    assert host.graph is not graph
    graph = host.graph
    assert from_another_thread(lambda: host.swap_group("side", "Rings")) == []      # as a controller sends it
    host.run_frame()
    host.run_frame()
    assert host.graph is not graph
    with pytest.raises(ManifestError, match=LOCKED):        # and it unlocks nothing else
        host.apply_edits(ADD)


def test_a_new_canvas_or_wire_format_waits_for_unlocking(host):
    ok, why = host._canvas_message([32, 32])
    assert not ok and "Editing is locked" in why
    level = host.quality
    with pytest.raises(ValueError, match=LOCKED):
        host.set_quality({"level": "medium" if level == "high" else "high"})
    assert host.quality == level
    host.set_quality({"level": level})                      # nothing to rebuild
    host.lock_edits(False)
    assert host._canvas_message([32, 32])[0]


def test_reloading_a_plugin_waits_and_a_rescan_leaves_the_patch_running(host, monkeypatch):
    with pytest.raises(ManifestError, match=LOCKED):
        host.reload_plugin("left")
    monkeypatch.setattr("lumensynth.host._placeholder", lambda m: True)
    graph = host.graph
    host.rescan_plugins()
    assert host.graph is graph
    host.lock_edits(False)
    host.rescan_plugins()
    assert host.graph is not graph


def test_unlocking_lasts_until_the_output_has_been_off_air_a_while():
    lock = edit_lock.EditLock()
    assert lock.locked(True) and not lock.locked(False)
    lock.set(False, shown=True)
    assert not lock.locked(True)
    lock.step(lambda: False, 10.0)                          # a receiver reconnecting
    lock.step(lambda: False, 10.0 + edit_lock.RELOCK_AFTER / 2)
    lock.step(lambda: True, 12.0)
    lock.step(lambda: False, 13.0)
    assert not lock.locked(True)
    lock.step(lambda: False, 13.0 + edit_lock.RELOCK_AFTER)
    assert lock.locked(True)
