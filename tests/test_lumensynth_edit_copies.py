"""What a live edit copies (scoobiekw/MagicLumenSynth#893): edits.apply copies only what its edits
touch and shares the rest with the patch it was given, which it leaves as it was, and the Host reads
the running patch once an edit. Nothing of what an edit gives may change with that: edit_results.json
holds what every batch of edit_batches.py gave on a made-up patch before it.

The GL tests skip without an OpenGL 3.3 context."""
import copy
import glob
import json
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import edit_batches  # noqa: E402
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import graph_history  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth import groups  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth import swap  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402

PATCHES = sorted(glob.glob(os.path.join(ROOT, "patches", "*.json")))
INSTRUMENT = os.path.join(ROOT, "patches", "performance_instrument.json")
CROWDED = dict(edit_batches.batches(edit_batches.crowded()))
with open(os.path.join(ROOT, "tests", "edit_results.json"), encoding="utf-8") as f:
    GAVE = json.load(f)


def read(path):
    """A patch file as a Host has it running: every wire, and the Groups' ports."""
    with open(path, encoding="utf-8") as f:
        return groups.prune({"wires": [], **json.load(f)})


def applied(patch, batch):
    """What a batch gives (the patch, or why it is refused), with the patch and the batch it was given
    checked to be as they were."""
    was, sent = copy.deepcopy(patch), copy.deepcopy(batch)
    try:
        return edits.apply(patch, batch, main_ports=lambda inst: ("picture", "picture"))
    except ManifestError as e:
        return str(e)
    finally:
        assert patch == was and list(patch) == list(was)
        assert batch == sent


# ---------------------------------------------------------------- edits.apply
def test_every_batch_has_its_result_kept():
    assert set(GAVE) == set(CROWDED)


@pytest.mark.parametrize("name", list(CROWDED))
def test_a_batch_gives_what_it_always_gave(name):
    patch = edit_batches.crowded()
    got = applied(patch, CROWDED[name])
    assert (got if isinstance(got, str) else edit_batches.changes(patch, got)) == GAVE[name]


@pytest.mark.parametrize("path", PATCHES, ids=os.path.basename)
def test_no_batch_changes_the_patch_it_is_given(path):
    patch = read(path)
    for name, batch in edit_batches.batches(patch):
        got = applied(patch, batch)
        assert got == applied(copy.deepcopy(patch), batch), name        # shared with nothing it could change
        assert got == applied(patch, batch), name


def test_what_the_edits_left_alone_is_the_patchs_own():
    patch = edit_batches.crowded()
    after = edits.apply(patch, [{"op": "rename", "id": "a", "name": "New"}])
    was = {i["id"]: i for i in patch["instances"]}
    assert [i["id"] for i in after["instances"] if i is not was[i["id"]]] == ["a"]


def test_a_box_added_is_the_patchs_not_the_edits():
    added = {"module": "color", "id": "new", "params": {"hue_shift": 0.5}}
    after = edits.apply(edit_batches.crowded(), [{"op": "add_instance", "instance": added}])
    after["instances"][-1]["params"]["hue_shift"] = 1.0
    assert added["params"] == {"hue_shift": 0.5}


# ---------------------------------------------------------------- the Host
class NoSender:
    def send(self, texture):
        pass

    def release(self):
        pass


@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((64, 36), ctx=ctx, module_dirs=[MODULES_DIR], folder=str(tmp_path), senders=lambda service, name: NoSender()) as h:
        h.load_patch({**edit_batches.crowded(), "canvas": [64, 36]})
        frame(h)
        yield h


def frame(h):
    h.set_time(h.time + 1 / 60)
    h.run_frame()


def from_another_thread(call):
    """Run `call` as the page's and OSC's threads do: its edits are checked now, and land between frames."""
    failed = []

    def run():
        try:
            call()
        except Exception as e:
            failed.append(e)
    thread = threading.Thread(target=run)
    thread.start()
    thread.join()
    if failed:
        raise failed[0]


@pytest.fixture
def patches(host, monkeypatch):
    """How many times the Host reads its running patch whole, as {thread id: times}."""
    counted, real = {}, Host.patch

    def patch(self):
        counted[threading.get_ident()] = counted.get(threading.get_ident(), 0) + 1
        return real(self)
    monkeypatch.setattr(Host, "patch", patch)
    return counted


def test_undo_and_redo_give_the_patch_before_and_after_every_batch(host):
    loaded = host.patch()
    steps = 0
    for name, batch in edit_batches.batches(copy.deepcopy(loaded)):
        try:
            host.apply_edits(batch)
        except ManifestError:
            assert host.patch() == loaded, name
            continue
        after = host.patch()
        if host.history()["undo"] is not None:
            steps += 1
            step = host._graph_history.undo[-1]
            for side, patch in (("before", loaded), ("after", after)):      # what the step keeps, as the patch had it
                assert {k: patch.get(k, []) for k in ("instances", "wires", "groups", "perform")} \
                    == {k: step[side][k] for k in ("instances", "wires", "groups", "perform")}, (name, side)
            host.undo()
            # (a box both patches have keeps its values as they are now: only the graph goes back)
            assert graph_history.structure(host.patch()) == graph_history.structure(loaded), name
            host.redo()
            assert edit_batches.changes(after, host.patch()) == {}, name
        host.load_patch(copy.deepcopy(loaded))
    assert steps > 40


def test_a_step_keeps_the_patch_as_it_was_whatever_moves_after(host):
    host.apply_edits([{"op": "remove_instance", "id": "after"}])
    step = host._graph_history.undo[-1]
    kept = copy.deepcopy({side: step[side] for side in ("before", "after")})
    host.apply_edits([{"op": "place", "id": "a", "position": [50, 60]}, {"op": "rename", "id": "b", "name": "Other"},
                      {"op": "label", "id": "mx", "port": "output1", "label": "Wall"},
                      {"op": mapping.MAP_ADD, "id": "map"}])
    host.apply_edits([{"op": "add_instance", "instance": {"module": "color"}}])
    host.undo()
    assert host.apply_control_message("/lumensynth/a/spacing", [0.09])
    frame(host)
    assert {side: step[side] for side in ("before", "after")} == kept


@pytest.mark.parametrize("batch", ["add and wire", "place, name and mark one box", "look: swap for itself"])
def test_an_edit_reads_the_running_patch_once(host, patches, batch):
    host.apply_edits(CROWDED[batch])
    assert patches == {threading.get_ident(): 1}


def test_an_edit_from_another_thread_reads_the_patch_once_there_and_once_as_it_lands(host, patches):
    from_another_thread(lambda: host.apply_edits(CROWDED["add and wire"]))
    for _ in range(3):
        frame(host)
    assert "edit_new" in host.graph.instances
    mine = patches.pop(threading.get_ident())
    assert mine == 1 and list(patches.values()) == [1]


def test_a_swap_reads_the_patch_once(host, patches):
    host.group_library.save("Kept", group_library.from_patch(host.patch(), "look", "Kept"))
    patches.clear()
    host.swap_group("look", "Kept")
    assert patches == {threading.get_ident(): 1}
    assert host.history()["undo"].startswith("Swap")


@pytest.mark.parametrize("last", ["the box", "the surface"])
def test_an_edit_lands_as_built_ahead_with_one_that_compiles_nothing_sent_beside_it(host, monkeypatch, last):
    """Two edits sent before a frame: a surface more on a Mapping, which gives it parameters, applies
    at once, so a box added before it is built from the patch as that left it."""
    built, real = [], Host._new_graph

    def new_graph(self, size, instances):
        built.append(real(self, size, instances))
        return built[-1]
    monkeypatch.setattr(Host, "_new_graph", new_graph)
    sent = [[{"op": mapping.MAP_ADD, "id": "map"}], [{"op": "add_instance", "instance": {"module": "color", "id": "late"}}]]
    for batch in sent if last == "the box" else sent[::-1]:
        from_another_thread(lambda batch=batch: host.apply_edits(batch))
    for _ in range(3):
        frame(host)
    assert "late" in host.graph.instances
    assert len(mapping.of(host.graph.instances["map"].extra)["surfaces"]) == 2
    assert [host.graph] == built


def test_a_fader_moved_while_an_edit_waits_keeps_its_value(host):
    from_another_thread(lambda: host.apply_edits([{"op": "remove_instance", "id": "after"}]))
    assert host.apply_control_message("/lumensynth/a/spacing", [0.09])
    assert host.apply_control_message("/lumensynth/after/hue_shift", [0.25])
    frame(host)                                     # built as it ends
    assert host.apply_control_message("/lumensynth/b/spacing", [0.08])
    frame(host)
    assert "after" not in host.graph.instances
    assert [host.graph.instances[i].values.targets["spacing"] for i in ("a", "b")] == [0.09, 0.08]
    host.undo()                                     # the box back as it was when it went, not when that was asked
    assert host.graph.instances["after"].values.targets["hue_shift"] == 0.25


# ---------------------------------------------------------------- how long it takes
@pytest.mark.timing
def test_a_swaps_patch_work_on_the_instrument_stays_under_the_copies_it_did_before(ctx, tmp_path):
    """Reading the patch and applying a Swap of one Group to it, against copy.deepcopy of the whole
    patch, so the bound holds on whatever machine this runs. Measured 2026-12-27 on a loaded PC: 2.9 to 6.7
    copies' time before #893, about 1.0 since."""
    def best(call, times=15):
        took = []
        for _ in range(times):
            at = time.perf_counter()
            call()
            took.append(time.perf_counter() - at)
        return min(took)
    with Host((64, 36), ctx=ctx, module_dirs=[MODULES_DIR], folder=str(tmp_path), senders=lambda service, name: NoSender()) as h:
        with open(INSTRUMENT, encoding="utf-8") as f:
            h.load_patch({**json.load(f), "canvas": [64, 36]})
        patch = h.patch()
        batch = swap.swap_edits(patch, "fx_loop", group_library.from_patch(patch, "fx_loop", "Kept"), "Kept")
        whole = best(lambda: copy.deepcopy(patch))
        work = best(lambda: edits.apply(h.patch(), batch, h._main_ports, h._base_name))
    assert work < 2 * whole, f"{work * 1000:.1f} ms for the Swap, {whole * 1000:.1f} ms for a copy of the patch"
