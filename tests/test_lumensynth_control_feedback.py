"""control_feedback: which values controllers are due, shared by OSC feedback and the web
controller (MagicLumenSynth#723). A fake clock and a fake Host: no sockets, no GL."""
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from lumensynth import control_feedback  # noqa: E402
from lumensynth import feedback  # noqa: E402
from lumensynth import web_controller  # noqa: E402
from lumensynth.control_feedback import Noted  # noqa: E402
from lumensynth.control_feedback import Pace  # noqa: E402
from lumensynth.control_feedback import changed  # noqa: E402
from lumensynth.control_feedback import listing  # noqa: E402

A, B, M = "/lumensynth/p1/a", "/lumensynth/p1/b", "/lumensynth/p1/m"


class FakeHost:
    """A Host's listings, counted."""

    def __init__(self):
        self.values = {A: [0.1], B: [0.2], M: [0.0]}
        self.calls = []
        self.control_listeners = []

    def controls(self, breathe=False):
        self.calls.append("controls")
        return list(self.values.items())

    def controls_of(self, keys):
        self.calls.append(("controls_of", frozenset(keys)))
        return [(a, v) for a, v in self.values.items() if tuple(a.split("/")[2:4]) in keys]

    def moving_controls(self):
        self.calls.append("moving_controls")
        return [(M, self.values[M])]


def test_a_pace_lists_what_moves_each_interval_and_every_value_each_second():
    now = [100.0]
    pace = Pace(0.125, full_every=1.0, clock=lambda: now[0])
    assert pace.tick() is True                      # the first: every value
    assert pace.tick() is None                      # too soon
    kinds = []
    for _ in range(20):
        now[0] += 0.125
        kinds.append(pace.tick())
    assert kinds.count(True) == 2 and None not in kinds
    pace.reset()
    assert pace.tick() is True


def test_noted_merges_what_was_set_until_taken():
    noted = Noted()
    noted({("p1", "a")})
    noted({("p1", "b")})
    assert noted.take() == ({("p1", "a"), ("p1", "b")}, False)
    assert noted.take() == (set(), False)
    noted(None)
    assert noted.take() == (set(), True)


def test_a_listing_lists_the_host_once():
    host = FakeHost()
    assert dict(listing(host, {("p1", "a")}, moving=True)) == {A: [0.1], M: [0.0]}
    assert host.calls == [("controls_of", frozenset({("p1", "a")})), "moving_controls"]
    host.calls.clear()
    assert len(listing(host, {("p1", "a")}, every=True, moving=True)) == 3
    assert host.calls == ["controls"]
    host.calls.clear()
    assert listing(host) == [] and host.calls == []


def test_each_listener_hears_only_what_it_hasnt():
    last = {}
    assert changed(last, [(A, [0.1]), (B, [0.2])]) == [(A, [0.1]), (B, [0.2])]
    assert changed(last, [(A, [0.1]), (B, [0.3])]) == [(B, [0.3])]
    assert last == {A: [0.1], B: [0.3]}


class FakeClient:
    def __init__(self):
        self.closed, self.last, self.lock, self.sent = False, {}, threading.Lock(), []

    def send(self, obj):
        self.sent.append(obj)


def test_the_web_controller_lists_the_host_once_a_tick_for_every_page_and_keeps_its_layouts():
    host = FakeHost()
    wc = web_controller.WebController(host, None, "CODE", layout=object())
    wc.subs = {A.lower(): A, M.lower(): M}          # the layout listens on a and m, not b
    wc.params = {("p1", "a"), ("p1", "m")}
    pages = [FakeClient(), FakeClient()]
    wc.clients = pages
    wc.feedback_once(True)
    assert host.calls == ["controls"]
    assert all(p.sent == [{"values": {A: [0.1], M: [0.0]}}] for p in pages)
    host.calls.clear()
    wc.noted({("p1", "a"), ("p1", "b")})            # b isn't the layout's: not listed
    host.values[A] = [0.5]
    wc.feedback_once(False)
    assert host.calls == [("controls_of", frozenset({("p1", "a")})), "moving_controls"]
    assert all(p.sent[-1] == {"values": {A: [0.5]}} for p in pages)
    host.calls.clear()
    wc.feedback_once(False)                         # nothing new: nothing sent
    assert host.calls == ["moving_controls"] and all(len(p.sent) == 2 for p in pages)


def test_osc_feedback_and_the_web_controller_list_every_value_as_often():
    assert feedback.FULL_EVERY is control_feedback.FULL_EVERY
    assert feedback.changed is control_feedback.changed
