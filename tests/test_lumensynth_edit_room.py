"""A live edit builds the patch a second time beside the running one, so on air it is refused when
the graphics card hasn't the room (edit_room.py): the driver would move pictures out of the card,
and every picture stops meanwhile. The card's free memory is a stand-in here.

The GL tests skip without an OpenGL 3.3 context."""
import copy
import sys
import threading
import time

import pytest

pytest.importorskip("moderngl")
from gl_context import standalone_context  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import edit_room  # noqa: E402
from test_lumensynth_edits import RIGHT  # noqa: E402
from test_lumensynth_edits import make_host  # noqa: E402
from test_lumensynth_edits import one_pattern  # noqa: E402

MB = 1 << 20
ADD = [{"op": "add_instance", "instance": copy.deepcopy(RIGHT)}]


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, monkeypatch):
    """A Host running a patch whose Output "fringes" is being watched, on a card with host.card
    bytes free, read again on every frame."""
    with make_host(ctx) as host:
        host.card = 8000 * MB
        host.memory = edit_room.Memory(ctx, read=lambda: host.card)
        monkeypatch.setattr(edit_room, "EVERY", 0.0)
        host.shown = ["fringes"]
        monkeypatch.setattr(host, "shown_outputs", lambda: host.shown)
        host.load_patch(one_pattern())
        host.run_frame()
        host.lock_edits(False)          # (edit_lock.py: the lock on air is tested by itself)
        yield host


def full(host):
    host.card = 10 * MB
    host.run_frame()


def test_an_edit_on_air_is_refused_when_the_card_is_full(host):
    full(host)
    before, graph = host.patch(), host.graph
    with pytest.raises(ManifestError, match="on air.*0.0 GB free.*switch the Output off"):
        host.apply_edits(ADD)
    assert host.graph is graph and host.patch() == before       # nothing was built or changed
    host.run_frame()
    assert "Quality at Medium" in host.edit_refused()           # a bare Host draws at High
    host.quality = "medium"
    assert host.edit_refused() and "Quality" not in host.edit_refused()


@pytest.mark.parametrize("why", ["room", "off air", "the driver doesn't tell"])
def test_an_edit_goes_in_with_room_off_air_or_where_the_card_isnt_known(host, ctx, why):
    if why != "room":
        full(host)
    if why == "off air":
        host.shown = []
    elif why != "room":
        host.memory = edit_room.Memory(ctx, read=lambda: None)
        host.run_frame()
    assert host.edit_refused() == ""
    host.apply_edits(ADD)
    assert "right" in host.graph.instances


def test_boxes_can_still_be_moved_and_named_when_the_card_is_full(host):
    full(host)
    host.apply_edits([{"op": "place", "id": "left", "position": [40, 50]}, {"op": "rename", "id": "left", "name": "Rings"}])
    assert host.graph.instances["left"].name == "Rings"


def test_undo_is_refused_too_and_can_be_done_once_there_is_room(host):
    host.apply_edits(ADD)
    full(host)
    with pytest.raises(ManifestError, match="on air"):
        host.undo()
    assert "right" in host.graph.instances
    host.card = 8000 * MB
    host.run_frame()
    host.undo()
    assert "right" not in host.graph.instances


def test_an_edit_from_another_thread_is_refused_as_it_is_sent(host):
    full(host)
    said = []

    def send():
        try:
            host.apply_edits(ADD)
        except ManifestError as e:
            said.append(str(e))
    t = threading.Thread(target=send)
    t.start()
    t.join()
    assert said and "on air" in said[0]


def test_an_edit_built_ahead_lands_though_its_own_pictures_fill_the_card(host):
    t = threading.Thread(target=host.apply_edits, args=(ADD,))
    t.start()
    t.join()
    host.run_frame()                    # its graph is built as this frame ends
    assert "right" not in host.graph.instances
    full(host)                          # and lands on this one
    assert "right" in host.graph.instances


def test_what_an_edit_needs_is_its_pictures_less_the_spares_and_a_margin():
    assert edit_room.needed(1000 * MB, 0) == 1250 * MB + edit_room.MARGIN
    assert edit_room.needed(1000 * MB, 400 * MB) == 750 * MB + edit_room.MARGIN
    assert edit_room.needed(1000 * MB, 1000 * MB) == edit_room.MARGIN
    assert edit_room.needed(1000 * MB, 1000 * MB, grows=1.4) == 500 * MB + edit_room.MARGIN


def test_the_card_is_read_at_most_once_in_a_while(ctx):
    now, reads = [0.0], []
    memory = edit_room.Memory(ctx, read=lambda: reads.append(1) or 5 * MB, now=lambda: now[0])
    assert memory.free is None
    assert memory.look() and not memory.look() and memory.free == 5 * MB
    now[0] = edit_room.EVERY
    assert memory.look() and len(reads) == 2


def test_a_card_asked_for_more_than_it_has_has_no_room_whatever_the_driver_says_is_free():
    # as measured on an 8 GB card: roomy, then with a second program drawing to 4 GB
    assert edit_room.room(2888 * MB, 8192 * MB, 5976 * MB) == 2216 * MB
    assert edit_room.room(978 * MB, 8192 * MB, 10202 * MB) == 0
    assert edit_room.room(500 * MB, 8192 * MB, 5976 * MB) == 500 * MB       # the driver's, where that is less
    assert edit_room.room(978 * MB, 8192 * MB, None) == 978 * MB            # Windows doesn't say


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own count")
def test_windows_count_of_the_card_gl_draws_on_is_read(ctx):
    card = edit_room.card_name(ctx)
    if card is None:
        pytest.skip("this driver doesn't say which card it draws on")
    counter = edit_room.Committed(card)
    until = time.monotonic() + 20
    while (asked := counter.read()) is None and time.monotonic() < until:
        time.sleep(0.05)
    assert asked is not None and MB < asked < 256 << 30
    texture = ctx.texture((4096, 4096), 4, dtype="f4")          # 256 MB
    fbo = ctx.framebuffer([texture])
    try:
        fbo.clear(1.0)
        ctx.finish()
        until = time.monotonic() + 10
        while counter.read() < asked + 128 * MB and time.monotonic() < until:
            time.sleep(0.05)
        assert counter.read() >= asked + 128 * MB
    finally:
        fbo.release()
        texture.release()


def test_an_output_counts_as_shown_on_a_display_or_with_a_receiver(ctx, monkeypatch):
    with make_host(ctx) as host:
        monkeypatch.setattr(host.sends, "status", {"a": {"system": "ndi", "sending": True}, "b": {"system": "ndi", "sending": False},
                                                   "c": {"system": "spout", "sending": True}})
        monkeypatch.setattr(host.sends.screens, "statuses", lambda: {"d": {"showing": True}, "e": {"showing": False}})
        monkeypatch.setattr(host.sends.projectors, "statuses", lambda: {"f": {"showing": True}})
        assert host.shown_outputs() == ["a", "d", "f"]
