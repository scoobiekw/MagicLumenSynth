"""A live edit builds the patch a second time beside the running one, so on air it is refused when
the graphics card hasn't the room (edit_room.py): the driver would move pictures out of the card,
and every picture stops meanwhile. The card's free memory is a stand-in here.

The GL tests skip without an OpenGL 3.3 context."""
import copy
import itertools
import sys
import threading
import time

import pytest

pytest.importorskip("moderngl")
from gl_context import standalone_context  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import edit_room  # noqa: E402
from lumensynth import gl_pool  # noqa: E402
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


# ---------------------------------------------------------------- the spares kept for the next edit
GB = 1 << 30


def test_the_spares_are_as_many_as_an_edit_can_take_while_the_card_keeps_some_free():
    # the show patch at Medium (2.12 GB of pictures, 1 GB of spares, 2.51 GB free): all an edit needs
    assert edit_room.spares(2.12 * GB, 1 * GB, 2.51 * GB) == pytest.approx(2.51 * GB, abs=1)
    assert edit_room.spares(1.5 * GB, 1 * GB, 6 * GB) == pytest.approx(1.5 * GB * edit_room.SHARE, abs=1)   # no more than it needs
    # kept or not, the same: what the spares take is what is no longer free
    assert edit_room.spares(2.12 * GB, 2.12 * GB, 1.39 * GB) == edit_room.spares(2.12 * GB, 1 * GB, 2.51 * GB)


@pytest.mark.parametrize("pictures, spare, free", [(3.91, 0.97, 0.56), (2.12, 1.9, 0.0), (0.1, 0.0, 6.0), (2.12, 1.0, None)],
                         ids=["at High", "another program took the rest", "a small patch", "the driver doesn't tell"])
def test_the_spares_are_never_fewer_than_the_pool_kept_before(pictures, spare, free):
    assert edit_room.spares(pictures * GB, spare * GB, free if free is None else free * GB) == gl_pool.LIMIT


def spared(pictures, limit):
    """The spares an edit of `pictures` leaves, all of them its own graph's shapes."""
    return min(pictures, limit)


def test_more_spares_never_refuse_an_edit_that_fewer_would_let_in():
    """Over patches up to 5 GB, cards with up to 8 GB for spares and room, and edits that grow the patch."""
    newly_let_in = 0
    for pictures, room, grows in itertools.product(range(1, 21), range(4, 33), (1.0, 1.1, 1.5, 2.0)):
        pictures, room = pictures * GB / 4, room * GB / 4           # room: what is free, and the spares
        before = spared(pictures, gl_pool.LIMIT)
        now = spared(pictures, edit_room.spares(pictures, before, room - before))
        fits_before, fits_now = (edit_room.needed(pictures, spare, grows) <= room - spare for spare in (before, now))
        assert fits_now or not fits_before, (pictures / GB, room / GB, grows)
        if fits_now and not fits_before:        # its pictures and the margin do fit
            assert max(0, pictures * grows - now) + edit_room.MARGIN <= room - now
            newly_let_in += 1
    assert newly_let_in


def test_past_the_pools_own_limit_only_pictures_the_graph_draws_into_are_kept(ctx, monkeypatch):
    # (needed() counts the spares as pictures an edit doesn't have to make: others would let in one that doesn't fit)
    size = gl_pool.texture_bytes((16, 16), "f1")
    monkeypatch.setattr(gl_pool, "LIMIT", 2 * size)
    pool = gl_pool.Pool(ctx)
    pool.keep(6 * size, [((16, 16), "f1")])
    mine = [pool.texture((16, 16), "f1") for _ in range(3)]
    others = [pool.texture((8, 32), "f1") for _ in range(2)]
    for t in [mine[0], *others, *mine[1:]]:
        pool.give_back(t)
    assert pool.spare_bytes == 3 * size
    assert [pool.texture((16, 16), "f1") for _ in range(3)] == [mine[2], mine[1], mine[0]]
    for t in mine:
        t.release()


def test_making_room_takes_it_from_the_spares_past_the_pools_own_limit(ctx, monkeypatch):
    size = gl_pool.texture_bytes((16, 16), "f1")
    monkeypatch.setattr(gl_pool, "LIMIT", 2 * size)
    pool = gl_pool.Pool(ctx)
    pool.keep(6 * size, [((16, 16), "f1")])
    for t in [pool.texture((16, 16), "f1") for _ in range(6)]:
        pool.give_back(t)
    pool.make_room(size + 1)
    assert len(pool) == 4
    pool.make_room(100 * size)
    assert len(pool) == 2
    pool.release()


def test_spares_over_the_limit_go_one_at_a_time_the_oldest_first(ctx, monkeypatch):
    monkeypatch.setattr(gl_pool, "LIMIT", 0)
    pool = gl_pool.Pool(ctx)
    pool.keep(1 << 20, [((16, 16), "f1")])
    textures = [pool.texture((16, 16), "f1") for _ in range(4)]
    for t in textures:
        pool.give_back(t)
    pool.trim()
    assert len(pool) == 4
    pool.limit = 2 * gl_pool.texture_bytes((16, 16), "f1")
    assert pool.trim() and len(pool) == 3
    assert pool.trim() and not pool.trim()
    assert len(pool) == 2 and pool.texture((16, 16), "f1") is textures[3]
    pool.release()
    textures[3].release()


@pytest.fixture
def small_pool(host, monkeypatch):
    """The host with a pool that keeps one picture where the card's free memory doesn't let it keep more.
    The window shows all of its patch, whose pictures only what runs has (ADR 0018)."""
    host.watch(["fringes", "left", "right", "other"])
    host.run_frame()
    one = max(gl_pool.texture_bytes(*shape) for shape in host.graph.shapes())
    monkeypatch.setattr(gl_pool, "LIMIT", one)
    host.card = 8 * GB
    host.run_frame()
    for n in range(3):
        toggle(host, n)
    return host


def toggle(host, n):
    """An edit that leaves as many pictures as before: one pattern in place of another."""
    names = ("right", "other") if n % 2 else ("other", "right")
    host.apply_edits([{"op": "remove_instance", "id": i} for i in names if i in host.graph.instances]
                     + [{"op": "add_instance", "instance": {**copy.deepcopy(RIGHT), "id": names[1]}}])
    host.run_frame()


def test_with_room_on_the_card_an_edit_makes_no_new_pictures(small_pool):
    host, made = small_pool, small_pool.pool.made
    assert host.pool.spare_bytes > gl_pool.LIMIT
    for n in range(3, 7):
        toggle(host, n)
    assert host.pool.made == made


def test_when_another_program_fills_the_card_the_spares_go_a_frame_at_a_time(small_pool):
    host = small_pool
    kept = [len(host.pool)]
    host.card = 10 * MB
    while host.pool.spare_bytes > gl_pool.LIMIT:
        host.run_frame()
        kept.append(len(host.pool))
        assert kept[-1] == kept[-2] - 1
    host.run_frame()
    assert len(host.pool) == kept[-1] >= 1


def test_a_patch_load_has_the_room_the_spares_took(small_pool, monkeypatch):
    host, seen, build = small_pool, [], small_pool._new_graph

    def new_graph(*args):
        seen.append(host.pool.spare_bytes)
        return build(*args)
    monkeypatch.setattr(host, "_new_graph", new_graph)
    host.load_patch(one_pattern())
    assert len(seen) == 1 and seen[0] <= gl_pool.LIMIT
    assert host.pool.spare_bytes <= gl_pool.LIMIT


def test_a_patch_that_wont_load_leaves_the_spares(small_pool):
    host = small_pool
    spare = host.pool.spare_bytes
    with pytest.raises(ManifestError):
        host.load_patch({**one_pattern(), "wires": [{"from": ["nobody", "picture"], "to": ["fringes", "picture"]}]})
    assert host.pool.spare_bytes == spare


def looked(host, monkeypatch):
    """`host` having read the card just now, and not again."""
    monkeypatch.setattr(edit_room, "EVERY", 1.0)
    host.memory = edit_room.Memory(host.ctx, read=lambda: host.card, now=lambda: 0.0)
    for _ in range(3):
        host.run_frame()


def test_a_delays_ring_takes_its_memory_from_the_spares(small_pool, monkeypatch):
    host = small_pool
    looked(host, monkeypatch)
    before = host.pool.spare_bytes
    assert before > gl_pool.LIMIT
    host.apply_edits([{"op": "add_instance", "instance": {"id": "late", "module": "delay"}},
                      {"op": "add_wire", "from": ["fringes", "picture"], "to": ["late", "picture"]}])
    host.read_output("late")
    assert host.graph.history_used > gl_pool.LIMIT
    assert host.pool.spare_bytes <= gl_pool.LIMIT


def test_frames_with_no_edit_and_no_look_dont_go_through_the_spares(small_pool, monkeypatch):
    host = small_pool
    looked(host, monkeypatch)
    trims, trim = [], host.pool.trim
    monkeypatch.setattr(host.pool, "trim", lambda: trims.append(1) or trim())
    host.run_frame()
    assert trims == []


def test_a_ring_made_again_asks_only_for_what_it_takes_more(small_pool, monkeypatch):
    host = small_pool
    host.apply_edits([{"op": "add_instance", "instance": {"id": "late", "module": "delay"}},
                      {"op": "add_wire", "from": ["fringes", "picture"], "to": ["late", "picture"]}])
    host.read_output("late")
    late, asked = host.graph.instances["late"], []
    monkeypatch.setattr(host.pool, "make_room", asked.append)
    before = {hid: ring.bytes for hid, ring in late.histories.items()}
    for hid, ring in late.histories.items():
        ring.length += 1                        # not the ring its parameters want: made again
    host.graph._keep_history(late)
    assert all(ring.bytes == before[hid] for hid, ring in late.histories.items())
    assert asked == [0]


def test_after_a_patch_load_the_card_is_read_again_on_the_next_frame(small_pool, monkeypatch):
    host = small_pool
    looked(host, monkeypatch)
    host.card = 5 * GB
    host.run_frame()
    assert host.memory.free == 8 * GB
    host.load_patch(one_pattern())
    host.run_frame()
    assert host.memory.free == 5 * GB
