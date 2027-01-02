"""Shorter garbage collector pauses (docs/research/performance-review.md, choice D): what is in use is set
aside from Python's collections, at a moment that costs no frame on air, and a replaced patch is still freed."""
import gc
import os
import sys
import weakref

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402
from lumensynth import collector  # noqa: E402
from lumensynth.collector import Collections  # noqa: E402
from lumensynth.collector import Collector  # noqa: E402

FRAME = 1 / 30


class Dry(Collector):
    """A Collector whose tidies take `seconds` and do nothing, on a clock the test moves."""

    def __init__(self, on_air=True, seconds=0.010):
        self.clock, self.air, self.asked, self.seconds = 0.0, on_air, 0, seconds
        super().__init__(on_air=self._on_air, now=lambda: self.clock)
        self.took = seconds

    def _on_air(self):
        self.asked += 1
        return self.air

    def tidy(self):
        self.tidied += 1

    def frames(self, graph, seconds, left):
        for _ in range(round(seconds / FRAME)):
            self.clock += FRAME
            self.step(graph, left)


def test_a_change_is_tidied_once_in_a_gap_long_enough_after_it_settles():
    c = Dry()
    c.frames("patch", collector.SETTLE - 2 * FRAME, left=0.020)
    assert c.tidied == 0
    c.frames("patch", 1.0, left=0.020)
    assert c.tidied == 1
    c.frames("patch", 60.0, left=0.020)
    assert c.tidied == 1 and c.asked == 0                       # nothing has changed since
    for n in range(20):                                         # a run of edits, 3 a second
        c.frames(f"edit {n}", 0.33, left=0.020)
    assert c.tidied == 1
    c.frames("edit 19", 3.0, left=0.020)
    assert c.tidied == 2


def test_it_waits_while_a_layout_being_read_keeps_collections_off():
    c = Dry()
    c.frames("patch", collector.SETTLE - 2 * FRAME, left=0.020)
    gc.disable()                                                # as touchosc_wire.tree does
    try:
        c.frames("patch", 2.0, left=0.020)
        assert c.tidied == 0
    finally:
        gc.enable()
    c.frames("patch", 2 * FRAME, left=0.020)
    assert c.tidied == 1


def test_on_air_with_no_gap_long_enough_it_waits_until_no_output_is():
    c = Dry()
    c.frames("patch", 30.0, left=0.012)                         # 1.3 x 10 ms, and 2
    assert c.tidied == 0
    assert c.asked <= 28 / collector.LOOK + 1                   # asked now and then, not every frame
    c.air = False
    c.frames("patch", 1.0, left=0.012)
    assert c.tidied == 1


def test_a_frame_so_late_that_it_hides_a_tidy_gets_one_at_once_and_another_once_it_settles():
    c = Dry()
    c.step("patch", -0.3)                                       # a patch load's frame
    assert c.tidied == 1
    c.frames("patch", 3.0, left=0.020)                          # with what the patch opened in its first moments
    assert c.tidied == 2
    c.step("edit", -0.030)                                      # a live edit's: 30 ms late would show
    assert c.tidied == 2


def test_what_fails_in_it_stops_the_collector_and_never_the_frames(caplog):
    now = [0.0]
    c = Collector(on_air=lambda: 1 / 0, now=lambda: now[0])
    c.tidy()
    assert gc.get_freeze_count() > 0
    c.step("patch", 0.0)
    now[0] += collector.SETTLE + 1
    for _ in range(3):
        c.step("patch", 0.0)                                    # no gap: it asks whether an Output is on air
    assert c.failed and caplog.text.count("the collector stopped") == 1
    assert gc.get_freeze_count() == 0                           # Python's own collections look at everything again


def test_collections_notes_those_long_enough():
    seen, long = Collections(), Collections(least=10.0)
    seen.start()
    long.start()
    try:
        gc.collect()
        gc.collect(0)
    finally:
        seen.stop()
        long.stop()
    assert [generation for _, _, generation in seen.rows][:2] == [2, 0] and not long.rows
    assert all(seconds >= 0 for _, seconds, _ in seen.rows)
    assert seen not in gc.callbacks and long not in gc.callbacks


pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402

PATCH = os.path.join(ROOT, "patches", "performance_instrument.json")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((16, 16), ctx=ctx, folder=str(tmp_path)) as h:
        yield h


@pytest.fixture
def tidy():
    """A Collector on a clock of its own: tidy.now[0]."""
    now = [0.0]
    c = Collector(on_air=lambda: True, now=lambda: now[0])
    c.clock = now
    yield c
    c.close()
    assert gc.get_freeze_count() == 0


def changes(host, graphs, n):
    """Load the patch, then send a live edit that makes another graph; each graph is noted in `graphs`."""
    host.open_patch(PATCH)
    graphs.append(weakref.ref(host.graph))
    host.apply_edits([{"op": "add_instance", "instance": {"id": "extra", "module": "solid"}}])
    graphs.append(weakref.ref(host.graph))
    host.set_time(n * FRAME)
    host.run_frame()


def alive(graphs):
    return sum(g() is not None for g in graphs)


def test_loading_and_editing_many_times_keeps_one_patch_in_memory(host, tidy):
    graphs, objects = [], []
    for n in range(12):
        changes(host, graphs, n)
        tidy.step(host.graph, 0.0)
        tidy.clock[0] += collector.SETTLE + 1
        tidy.step(host.graph, 60.0)                              # a gap long enough
        assert gc.get_freeze_count() > 10000                    # (the app's and the patch's objects)
        assert alive(graphs) == 1
        objects.append(gc.get_freeze_count())
    assert tidy.tidied == 12
    # the first few fill the caches; a patch kept at each load would add several times this (alone it grows by some
    # two objects a load; in the whole suite, what other tests left running adds thousands)
    assert objects[-1] - objects[3] < 0.1 * objects[3]


def test_with_never_a_gap_to_tidy_in_what_was_set_aside_is_one_replaced_patch_at_most(host, tidy):
    graphs = []
    host.open_patch(PATCH)
    graphs.append(weakref.ref(host.graph))
    tidy.tidy()
    for n in range(8):
        changes(host, graphs, n)
        tidy.clock[0] += 10
        tidy.step(host.graph, 0.0)                              # on air, and every frame full
        gc.collect()                                            # one of Python's own, which the edits bring on
        assert alive(graphs) <= 2                               # the running one, and the one set aside
    assert tidy.tidied == 1
    tidy.clock[0] += 10
    tidy.step(host.graph, 60.0)
    assert tidy.tidied == 2 and alive(graphs) == 1


def test_on_air_with_no_gap_what_the_app_made_is_set_aside_after_a_long_collection(host, tidy, monkeypatch):
    """A show laptop, where a tidy takes longer than a frame: no gap ever is long enough, and Python's own full
    collections each looked at all that was made since the patch opened."""
    monkeypatch.setattr(tidy._long, "least", 0.0)               # every collection counts as long
    graphs = []
    tidy.tidy()
    changes(host, graphs, 0)
    tidy.step(host.graph, 0.0)
    kept = [[n] for n in range(20000)]
    gc.collect()
    tidy.step(host.graph, 0.0)                                  # not settled yet
    assert len(gc.get_objects()) >= 20000
    tidy.clock[0] += collector.SETTLE + 1
    gc.collect()
    tidy.step(host.graph, 0.0)
    assert len(gc.get_objects()) < 20000 and len(kept) == 20000
    for n in range(1, 9):                                       # edits on air: what they replace doesn't pile up
        changes(host, graphs, n)
        tidy.step(host.graph, 0.0)
        tidy.clock[0] += collector.SETTLE + 1
        gc.collect()
        tidy.step(host.graph, 0.0)
        assert alive(graphs) <= 2 + collector.TOPS
    assert tidy.tidied == 1
    tidy.step(host.graph, 60.0)
    assert tidy.tidied == 2 and alive(graphs) == 1


def test_a_full_collection_looks_at_what_is_new_only(host, tidy):
    changes(host, [], 0)
    tidy.tidy()
    assert len(gc.get_objects()) < 0.05 * gc.get_freeze_count()
    tidy.close()
    assert gc.get_freeze_count() == 0


def test_what_the_app_goes_on_to_keep_is_set_aside_after_a_long_collection_but_not_while_a_change_waits(host, tidy, monkeypatch):
    monkeypatch.setattr(tidy._long, "least", 0.0)               # every collection counts as long
    graphs = []
    changes(host, graphs, 0)
    tidy.step(host.graph, 0.0)
    tidy.tidy()
    kept = [[n] for n in range(20000)]
    gc.collect()
    tidy.step(host.graph, 0.0)                                  # the change still waits for its tidy
    assert len(gc.get_objects()) >= 20000
    tidy.clock[0] += collector.SETTLE + 1
    tidy.step(host.graph, 60.0)
    for top in range(collector.TOPS + 1):
        kept += [[n] for n in range(20000)]
        gc.collect(0)
        tidy.step(host.graph, 0.0)                              # a small one sets nothing aside
        assert len(gc.get_objects()) >= 20000
        gc.collect()
        tidy.step(host.graph, 0.0)
        assert (len(gc.get_objects()) < 20000) == (top < collector.TOPS)
    changes(host, graphs, 1)
    tidy.step(host.graph, 0.0)
    tidy.clock[0] += collector.SETTLE + 1
    tidy.step(host.graph, 60.0)                                 # the next tidy takes it all back
    assert alive(graphs) == 1 and tidy._tops == 0
