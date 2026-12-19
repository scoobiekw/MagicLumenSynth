"""Controllers' feedback off the frame thread (scoobiekw/MagicLumenSynth#683). OSC feedback was
listed, diffed and encoded for each controller on the frame thread, for each batch of value
messages: 8 tablets each moving a fader 120 times a second, each fed back, took the performance
instrument's frame work from 7 to 16 ms (54 fps). OSCQuery built its whole tree there once a
second, and held its own lock, which the frame thread's tick takes, while it compared it.

The frame thread now only notes what changed; a thread of its own (feedback.Worker) lists it once,
diffs it once and encodes each batch once for every controller it goes to, with the same
messages, in the same order, never echoing a controller's own value back to it."""
import os
import statistics
import sys
import threading
import time
from contextlib import contextmanager

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import feedback as feedback_module  # noqa: E402
from lumensynth import oscquery  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from test_lumensynth_fader_feedback import FADE  # noqa: E402
from test_lumensynth_fader_feedback import NAME  # noqa: E402
from test_lumensynth_fader_feedback import no_devices  # noqa: E402
from test_lumensynth_fader_feedback import no_senders  # noqa: E402
from test_lumensynth_osc_load import free_port  # noqa: E402

TABLETS = [f"10.0.0.{n}" for n in range(2, 10)]
OPACITY = "/lumensynth/pattern1/opacity"
SPACING = "/lumensynth/pattern1/spacing"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def big(ctx):
    """The performance instrument."""
    with Host((96, 54), ctx=ctx, senders=no_senders, receivers=no_devices) as h:
        h.load_patch(bundled.read(NAME))
        h.run_frame()
        yield h


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx) as h:
        h.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]})
        yield h


class Client:
    """An OSCQuery client LISTENing to everything, its values noted, not sent."""

    def __init__(self):
        self.got = []

    def listens(self, path):
        return True

    def offer(self, msgs=(), texts=()):
        self.got += list(msgs)


@pytest.fixture
def tablets(host):
    """Feedback to the TABLETS, each batch it sends noted with the targets it went to."""
    fb = OscFeedback(host, port=free_port())
    sent = []
    fb._deliver = lambda ips, msgs: sent.append((list(ips), list(msgs)))
    for ip in TABLETS:
        fb.seen(ip)
    assert fb.wait_sent()
    sent.clear()
    yield fb, sent
    fb.close()


@contextmanager
def held(fb):
    """The worker kept busy, so what is posted meanwhile reaches it together, as between two of
    its runs (the frame thread takes fb.lock, an RLock, again here)."""
    with fb.lock:
        fb.worker.post(("hold", None))
        while not fb.worker._busy:              # it has taken the hold, and waits for the lock
            time.sleep(0.001)
        yield
    assert fb.wait_sent()


def to(sent, ip):
    """{address: args} of what `sent` (tablets') sent to `ip`."""
    return {a: v for ips, msgs in sent if ip in ips for a, v in msgs}


@pytest.mark.timing
def test_a_faders_batch_holds_the_frame_thread_a_fraction_of_a_ms_with_8_tablets_and_4_oscquery_clients(big):
    """A fader's batch, as OSC applies it on the frame thread, with 8 tablets fed back and 4
    OSCQuery clients LISTENing: it took 1.6 ms, listing and encoding for each tablet (8 tablets
    at 120 messages a second: 8 batches a frame, 13 ms)."""
    fb = OscFeedback(big, port=free_port())
    oq = oscquery.OscQueryServer(big, "test", 9000)
    try:
        for ip in TABLETS:
            fb.seen(ip)
        oq.clients += [Client() for _ in range(4)]
        assert fb.wait_sent()
        took = []
        for k in range(300):
            x = 0.1 + 0.8 * (k % 100) / 100
            with fb.incoming(TABLETS[0], [FADE]):
                a = time.perf_counter()
                assert big.apply_control_messages([(FADE, [x])], "OSC", TABLETS[0]) == [True]
                took.append(time.perf_counter() - a)
            time.sleep(1 / 480)
        assert fb.wait_sent() and oq.wait_sent()
        assert fb.sent > 0 and oq.clients[0].got
    finally:
        oq.clients.clear()
        oq.close()
        fb.close()
    mean = 1000 * statistics.mean(took)
    assert mean < 0.75, f"a fader's batch held the frame thread {mean:.2f} ms"


def test_the_frame_thread_only_notes_a_change_and_the_worker_lists_it(host, tablets, monkeypatch):
    fb, sent = tablets
    listed = []
    real = host.controls_of
    monkeypatch.setattr(host, "controls_of", lambda keys: listed.append(threading.current_thread().name) or real(keys))
    assert host.apply_control_message(OPACITY, [0.25])
    assert fb.wait_sent()
    assert listed == ["OSC feedback"]
    assert all(to(sent, ip)[OPACITY] == [0.25] for ip in TABLETS)


def test_a_batch_is_encoded_once_for_every_tablet(host, tablets, monkeypatch):
    fb, _ = tablets
    del fb._deliver                                         # the real one, to UDP ports no one reads
    encoded = []
    real = feedback_module.build_bundles
    monkeypatch.setattr(feedback_module, "build_bundles", lambda msgs: encoded.append(len(msgs)) or real(msgs))
    before = fb.sent
    assert host.apply_control_message(OPACITY, [0.75])
    assert fb.wait_sent()
    assert len(encoded) == 1 and fb.sent - before == encoded[0] * len(TABLETS)


def test_batches_from_two_tablets_at_once_arent_echoed_to_the_tablet_that_sent_each(host, tablets):
    """Two batches between two of the worker's runs: each tablet gets the other's value and not its
    own; a value both set goes to the one that set it first, as the later one's."""
    fb, sent = tablets
    a, b, c = TABLETS[:3]
    with held(fb):
        with fb.incoming(a, [OPACITY]):
            assert host.apply_control_messages([(OPACITY, [0.1])], "OSC", a) == [True]
        with fb.incoming(b, [SPACING]):
            assert host.apply_control_messages([(SPACING, [0.07])], "OSC", b) == [True]
    assert OPACITY not in to(sent, a) and to(sent, a)[SPACING] == [pytest.approx(0.07)]
    assert SPACING not in to(sent, b) and to(sent, b)[OPACITY] == [pytest.approx(0.1)]
    assert to(sent, c)[OPACITY] == [pytest.approx(0.1)] and to(sent, c)[SPACING] == [pytest.approx(0.07)]
    sent.clear()
    with held(fb):
        with fb.incoming(a, [OPACITY]):
            assert host.apply_control_messages([(OPACITY, [0.3])], "OSC", a) == [True]
        with fb.incoming(b, [OPACITY]):
            assert host.apply_control_messages([(OPACITY, [0.4])], "OSC", b) == [True]
    assert to(sent, a)[OPACITY] == [pytest.approx(0.4)]       # b moved it after a: a follows b
    assert OPACITY not in to(sent, b)


def test_a_batch_applied_while_the_worker_lists_isnt_echoed_to_its_sender(host, tablets, monkeypatch):
    """The worker takes its events, then lists: a batch applied in between is in the listing,
    though its event isn't among those taken; its sender still doesn't get its own value back."""
    fb, sent = tablets
    a, b = TABLETS[:2]
    real = host.controls_of

    def listing(keys):                      # tablet b's batch lands as the worker lists a's
        if not getattr(listing, "done", False):
            listing.done = True
            with fb.incoming(b, [OPACITY]):
                assert host.apply_control_messages([(OPACITY, [0.9])], "OSC", b) == [True]
        return real(keys)

    monkeypatch.setattr(host, "controls_of", listing)
    with fb.incoming(a, [OPACITY]):                         # a's listing has b's value in it
        assert host.apply_control_messages([(OPACITY, [0.2])], "OSC", a) == [True]
    assert fb.wait_sent()
    assert OPACITY not in to(sent, b)
    assert to(sent, a)[OPACITY] == [pytest.approx(0.9)]


def test_a_change_after_a_run_that_sent_nothing_goes_at_once(host, tablets):
    """A tick that finds nothing moved doesn't hold the next change back for its slot."""
    fb, sent = tablets
    time.sleep(0.1)
    fb._next_tick = 0
    fb.tick()                                               # every value: nothing changed
    assert fb.wait_sent() and not sent
    a = time.perf_counter()
    assert host.apply_control_message(OPACITY, [0.35])
    assert fb.wait_sent()
    assert time.perf_counter() - a < 0.02 and to(sent, TABLETS[0])[OPACITY] == [0.35]


def test_a_sync_is_sent_before_what_else_waits_and_isnt_repeated_after_it(host, tablets):
    fb, sent = tablets
    with held(fb):
        assert host.apply_control_message(OPACITY, [0.6])
        fb.sync(TABLETS[0], ["pattern1"])                   # a TouchOSC tab: its page's values first
    mine = [dict(msgs) for ips, msgs in sent if TABLETS[0] in ips]
    assert mine[0][OPACITY] == [0.6]
    assert all(OPACITY not in m for m in mine[1:])
    assert to(sent, TABLETS[1])[OPACITY] == [0.6]           # the others get the change


def test_breathe_lets_a_waiting_frame_take_the_lock(host):
    """Host.breathe, between a long listing's instances on another thread: a frame waiting for
    the lock (run_live says so in Host.frame_due) runs before the listing goes on."""
    order = []

    def frame():
        host.frame_due = True
        with host.lock:
            host.frame_due = False
            order.append("frame")

    with host.lock:
        t = threading.Thread(target=frame)
        t.start()
        while not host.frame_due:
            time.sleep(0.001)
        host.breathe()
        order.append("listing goes on")
    t.join(5)
    assert order == ["frame", "listing goes on"]
    with host.lock, host.lock:                              # held twice: letting go once frees nothing,
        host.frame_due = True                               # so it doesn't wait for a frame that can't come
        a = time.perf_counter()
        host.breathe()
        host.frame_due = False
    assert time.perf_counter() - a < 0.01
    assert host.controls(breathe=True) == host.controls()     # nothing waiting: the same listing


def test_oscquerys_tick_never_waits_for_the_trees_comparison(host, monkeypatch):
    """OSCQuery compared its whole tree (45 ms on a big patch) holding its lock, which tick()
    takes on the frame thread: a frame each second waited for it."""
    server = oscquery.OscQueryServer(host, "test", 9000)
    server.clients.append(Client())
    real = oscquery._state
    monkeypatch.setattr(oscquery, "_state", lambda flat: time.sleep(0.3) or real(flat))
    try:
        update = threading.Thread(target=server.on_change, kwargs={"fresh": True})
        update.start()
        time.sleep(0.05)                                    # it compares the tree now
        a = time.perf_counter()
        server.tick()
        took = time.perf_counter() - a
        update.join(5)
    finally:
        server.clients.clear()
        server.close()
    assert took < 0.1, f"tick() waited {took * 1000:.0f} ms"
