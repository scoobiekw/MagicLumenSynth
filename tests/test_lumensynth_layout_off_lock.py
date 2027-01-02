"""The controller layout is made off the Host's lock (scoobiekw/MagicLumenSynth#894), from copies taken
under it (touchosc_export.snapshot): frames, edits and control messages go on while it is made, the
layout is the one the running patch would have made then, and an edit that lands meanwhile is served
by the next look. The generator is held open by the test, so nothing here is timed.

The GL tests skip without an OpenGL 3.3 context."""
import glob
import json
import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import edit_batches  # noqa: E402
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import layout_tree  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth import touchosc_wire  # noqa: E402
from lumensynth.app import App  # noqa: E402
from lumensynth.layout_builder import Builder  # noqa: E402
from lumensynth.served_layout import ServedLayout  # noqa: E402
from test_lumensynth_controller_layout import no_devices  # noqa: E402
from test_lumensynth_outputs import Senders  # noqa: E402

PATCHES = sorted(glob.glob(os.path.join(ROOT, "patches", "*.json")))
INSTRUMENT = os.path.join(ROOT, "patches", "performance_instrument.json")
WAIT = 30                   # s for another thread to get somewhere: only ever reached by a failure


@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def opened(ctx, folder, patch):
    h = Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, platform="win32", folder=str(folder))
    h.load_patch(patch)
    frame(h)
    return h


def frame(h):
    h.set_time(h.time + 1 / 60)
    h.run_frame()


@pytest.fixture
def app(ctx, tmp_path):
    """The app's own layout code over the Performance instrument, running headless."""
    a = App(str(tmp_path), (32, 24), advertise=False)
    a.patch_name = "Rig"
    with opened(ctx, tmp_path, read(INSTRUMENT)) as a.host:
        yield a


class Held:
    """The generator, stopped part of the way through the first layout it makes until `go`."""

    def __init__(self, monkeypatch):
        self.began, self.go, real = threading.Event(), threading.Event(), touchosc_export._strip

        def strip(*args, **kwargs):
            if not self.began.is_set():
                self.began.set()
                assert self.go.wait(WAIT)
            return real(*args, **kwargs)
        monkeypatch.setattr(touchosc_export, "_strip", strip)       # after the plan, before what is drawn of it

    def run(self, make, meanwhile):
        """make() on another thread, as the controllers' are, with meanwhile() run while it is held: what it gave."""
        made = []
        t = threading.Thread(target=lambda: made.append(make()), daemon=True)
        t.start()
        try:
            assert self.began.wait(WAIT)
            meanwhile()
        finally:
            self.go.set()
            t.join(WAIT)
        assert made, "the layout wasn't made"
        return made[0]


def frame_by_a_deadline(h):
    """A frame, as run_live runs one, or a failure where waiting for the lock would hang."""
    assert h.lock.acquire(timeout=WAIT), "the frame can't have the Host's lock"
    try:
        frame(h)
    finally:
        h.lock.release()


def played(h):
    """Change what a layout reads of the running patch: a value, a Range, a name, a route, and a
    Matrix's Salvos, Filter and labels."""
    insts = h.graph.instances
    mx = next(i for i in insts.values() if touchosc_export.matrix.is_matrix(i) and i.wires)
    box, p = next((i, p) for i in insts.values() for p in i.manifest.parameters
                  if p.type == "float" and not p.hidden and i is not mx)
    lo, hi = p.range
    for address, args in [(f"{box.id}/{p.id}/range", [lo, lo + (hi - lo) / 2]), (f"{box.id}/{p.id}", [lo + (hi - lo) / 4]),
                          (f"{mx.id}/output1", [2]), (f"{mx.id}/salvo/save", ["Newest"]), (f"{mx.id}/filter/output1", [1, 0])]:
        assert h.apply_control_message(f"/lumensynth/{address}", args), address
    h.apply_edits([{"op": "rename", "id": mx.id, "name": "Another name"},
                   {"op": "label", "id": mx.id, "port": "output1", "label": "Another"}])


# ---------------------------------------------------------------- the copies
def both_ways(h):
    """The layout made from the running instances, with the lock held, and the one made from the copies."""
    with h.lock:
        live = touchosc_export.xml_for_patch(h.patch(), dict(h.graph.instances), "Rig", None, h.saved_patch(), thumbs=True)
    patch, instances, saved = touchosc_export.snapshot(h)
    return live, touchosc_export.xml_for_patch(patch, instances, "Rig", None, saved, thumbs=True)


@pytest.mark.parametrize("path", PATCHES, ids=os.path.basename)
def test_the_copies_make_the_layout_the_running_patch_makes(ctx, tmp_path, path):
    with opened(ctx, tmp_path, read(path)) as h:
        live, copied = both_ways(h)
    assert copied == live


def test_so_they_do_of_a_patch_made_up_for_it_as_it_is_played(ctx, tmp_path):
    with opened(ctx, tmp_path, {**edit_batches.crowded(), "canvas": [32, 24]}) as h:
        before, copied = both_ways(h)
        assert copied == before
        played(h)
        frame(h)
        after, copied = both_ways(h)
    assert copied == after != before


def test_there_is_nothing_to_copy_without_a_patch(ctx, tmp_path):
    with Host((32, 24), ctx=ctx, senders=Senders(), receivers=no_devices, folder=str(tmp_path)) as h:
        assert touchosc_export.snapshot(h) is None


# ---------------------------------------------------------------- while one is being made
@pytest.mark.parametrize("make", ["served_touchosc_layout", "touchosc_layout"])
def test_frames_and_edits_run_while_a_layout_is_made_and_leave_it_as_it_was(app, monkeypatch, make):
    h, make = app.host, getattr(app, make)
    before = make()

    def meanwhile():
        frame_by_a_deadline(h)
        played(h)
        for _ in range(3):
            frame_by_a_deadline(h)
    assert Held(monkeypatch).run(make, meanwhile) == before
    assert make() != before                             # and the next has what was played


def test_looking_whether_the_layout_changed_reads_the_patch_only_when_it_may_have(app, monkeypatch):
    """Each server looks twice a second while a controller is connected, and each look copied the whole patch."""
    h, read_patch, reads = app.host, app.host.patch, []
    monkeypatch.setattr(h, "patch", lambda: reads.append(1) or read_patch())
    was = app.served_touchosc_signature()
    box, p = next((i, p) for i in h.graph.instances.values() for p in i.manifest.parameters
                  if p.type == "float" and not p.hidden and not p.quantize)
    for n in range(4):                                  # a fader moves
        assert h.apply_control_message(f"/lumensynth/{box.id}/{p.id}/norm", [n / 4])
        assert app.served_touchosc_signature() == was
    assert len(reads) == 1
    h.apply_edits([{"op": "rename", "id": box.id, "name": "Another name"}])
    reads.clear()
    now = app.served_touchosc_signature()
    assert now != was and len(reads) == 1
    monkeypatch.setattr("lumensynth.app.SIGNATURE_EVERY", 0.0)      # the safety net: looked at all the same
    reads.clear()
    assert app.served_touchosc_signature() == now and len(reads) == 1


def test_an_edit_that_lands_while_a_layout_is_made_is_served_by_the_next_look(app, monkeypatch):
    h, builder = app.host, Builder(app.host)
    layout = builder.layout = ServedLayout(app.served_touchosc_layout, app.served_touchosc_signature,
                                           arrange=builder.arrange, generated=lambda sig: sig and sig[:-1])      # as App._start_inputs
    was = touchosc_wire.tree(app.served_touchosc_layout())

    def meanwhile():
        played(h)
        frame_by_a_deadline(h)
    assert Held(monkeypatch).run(layout.refresh, meanwhile)
    assert layout.version == 1 and layout.root == was   # the patch as it was copied: not half of each
    assert layout.refresh() and layout.version == 2     # its signature is that patch's, so the edit is seen
    now = touchosc_wire.tree(app.served_touchosc_layout())
    assert touchosc_wire.changed(was, now) != [] and layout_tree.count(layout.root) == layout_tree.count(now)
    texts = [touchosc_wire.texts(root, scripted=True) for root in (layout.root, now)]       # a label changed while served has a script
    assert texts[0] == texts[1]
    assert not layout.refresh()                         # and that is all of it
