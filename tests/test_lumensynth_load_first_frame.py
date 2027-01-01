"""The first frame after a patch loads (scoobiekw/MagicLumenSynth#701): what the patch before it
sent and received goes without the new patch's first frame waiting on it.

- A sender the new patch no longer sends is released as the patch loads, and the sender the new
  patch opens instead is that one, renamed (Sends' spares): a Spout sender's first send set up
  its DirectX device, 50-500 ms, which a renamed one has already done.
- The warm-up only reserves a sender's name: the sender opens at the first send.
- A receiver that closes slowly (a camera, whose reader is joined) closes on a thread of its own,
  and the same source opened again waits for that close there, not on the frame thread.

Sends go to a recording stand-in, so these run where Spout doesn't exist."""
import os
import sys
import threading
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.receives import Receiver  # noqa: E402
from lumensynth.receives import Receives  # noqa: E402
from lumensynth.sends import Sends  # noqa: E402

W, H = 32, 24


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Sender:
    """A sender that can take a new name once released, as Spout's can (SpoutSender.reuse)."""

    def __init__(self, system, name):
        self.system, self.name, self.names = system, name, [name]
        self.frames, self.released = 0, False

    def send(self, texture):
        assert not self.released
        self.frames += 1

    def release(self):
        self.released = True

    def reuse(self, name):
        assert self.released
        self.name, self.released = name, False
        self.names.append(name)


class Senders:
    def __init__(self):
        self.opened = []

    def __call__(self, system, name):
        sender = Sender(system, name)
        self.opened.append(sender)
        return sender


def output(sender):
    return {"format": 1,
            "instances": [{"id": "flat1", "module": "flat", "params": {"level": 0.5}},
                          {"id": "out", "module": "video_out", "params": {"sender": sender}}],
            "wires": [{"from": ["flat1", "picture"], "to": ["out", "picture"]}]}


def test_a_patch_load_releases_the_old_sender_and_the_new_patch_sends_through_it_renamed(ctx):
    senders = Senders()
    tests_modules = os.path.join(ROOT, "tests", "lumensynth_modules")
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, tests_modules], senders=senders, platform="win32") as host:
        host.load_patch(output("Stage left"))
        assert senders.opened == []                 # the warm-up reserved the name: nothing opened
        host.run_frame()
        first = senders.opened[0]
        host.load_patch(output("Stage right"))
        assert first.released                       # gone as the patch loaded, before its first frame
        host.run_frame()
        assert senders.opened == [first]            # no sender opened afresh: the old one, renamed
        assert first.names == ["Stage left", "Stage right"] and not first.released
        assert first.frames == 2
        assert host.status()["outputs"]["out"]["sending"]
        host.load_patch(output("Stage right"))      # the same name again: the sender stays as it is
        host.run_frame()
        assert first.names == ["Stage left", "Stage right"] and first.frames == 3


def test_spares_are_kept_up_to_a_limit_and_one_that_wont_take_a_name_is_let_go():
    senders = Senders()
    sends = Sends(open_sender=senders, platform="win32")
    frame = types.SimpleNamespace(size=(2, 2))      # a frame's size: what a send looks at (#970)
    for name in ("a", "b", "c"):
        sends.send("spout", name, frame, name)
    sends.end_frame(set())
    sends.end_frame(set())                          # none sent since the last: released
    assert len(sends.spares["spout"]) == Sends.SPARES < 3
    broken = sends.spares["spout"][-1]
    broken.reuse = lambda name: (_ for _ in ()).throw(RuntimeError("no"))
    sends.send("spout", "d", frame, "d")
    renamed = sends.senders[("spout", "d")]
    assert renamed is not broken and renamed.names[-1] == "d"
    assert len(senders.opened) == 3                 # the spare behind it, renamed: none opened afresh
    sends.release()
    assert sends.spares == {}


class Camera(Receiver):
    """A receiver that closes slowly: close() waits for `go`."""
    closes_slowly = True

    def __init__(self, log, go):
        super().__init__()
        self.log, self.go, self.released = log, go, False

    def texture(self, ctx):
        return None

    def release(self):
        self.released = True

    def close(self):
        self.go.wait(5)
        self.log.append("closed")


KEY = ("camera", "cam", ())


def open_now(receives, owner):
    """Ask for the camera until it has opened (its open runs on a thread of its own)."""
    for _ in range(100):
        receives.receive(None, "camera", "cam", owner)
        if receives.opened("camera", "cam") is not None:
            return
        opening = receives.opening.get(KEY)
        if opening is not None:
            opening.done.wait(0.1)
    raise AssertionError("the camera never opened")


def test_a_slow_receiver_closes_off_the_frame_thread_and_opening_it_again_waits_for_that():
    log, go, made = [], threading.Event(), []

    def open_receiver(system, name, options, receives):
        log.append("opened")
        made.append(Camera(log, go))
        return made[-1]

    receives = Receives(open_receiver=open_receiver)
    open_now(receives, "in1")
    assert receives.opened("camera", "cam") is made[0]
    receives.end_frame({"in1"})
    receives.end_frame(set())                       # nothing uses it: closed, without waiting for it
    camera = made[0]
    assert camera.released and log == ["opened"]    # its textures now, on the frame thread
    receives.receive(None, "camera", "cam", "in2")  # wanted again while it closes: the open waits
    assert log == ["opened"]
    go.set()
    open_now(receives, "in2")
    assert log == ["opened", "closed", "opened"]
    receives.release()
