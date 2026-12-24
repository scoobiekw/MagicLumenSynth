"""Static thumbnails (thumbs.py): one picture per change, also of source modules whose first frame
comes late (a camera opened with PyAV takes over a second, longer than THUMB_SETTLE). The Host is headless with a stand-in
receiver, and the thumbnails are read as the app reads them (App._preview_sizes): only while
due, after Host.refresh. The GL tests skip without an OpenGL 3.3 context."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402
from lumensynth.thumbs import THUMB_SETTLE  # noqa: E402
from lumensynth.thumbs import Thumbnails  # noqa: E402

HOLD, WAIT = 0.1, 1.0       # a short THUMB_SETTLE and THUMB_WAIT, so the tests take little time


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


class Late(CpuReceiver):
    """A stand-in camera that gives no frame until `after` seconds from when it opened (never,
    for None), then a white one every frame."""

    def __init__(self, after):
        super().__init__()
        self.source, self.ready = "late", None if after is None else time.monotonic() + after

    def latest(self):
        if self.ready is not None and time.monotonic() >= self.ready:
            return np.full((2, 2, 4), 255, np.uint8)
        return None

    def close(self):
        self.release()


class Receivers:
    """Opens a Late receiver for each camera asked for; `after` is how late its first frame is,
    and `opens_in` how long opening it takes (off the frame thread: Receives)."""

    def __init__(self, after, opens_in=0.0):
        self.after, self.opens_in, self.opened, self.cameras = after, opens_in, [], []

    def __call__(self, system, name, options, receives):
        self.opened.append(options)
        time.sleep(self.opens_in)
        self.cameras.append(Late(self.after))
        return self.cameras[-1]


def rig(**params):
    return {"format": 3, "instances": [{"id": "in1", "module": "camera_in", "params": params}], "wires": []}


def thumbnails(host, thumbs, seconds, frames=None):
    """Run frames for `seconds` as the app does: (when, thumbnail) each time in1's thumbnail is
    read back (whether it shows a picture). `frames`: a list that is given each frame's time."""
    shown, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        host.run_frame()
        if frames is not None:
            frames.append(time.monotonic())
        due = thumbs.due(host)
        host.refresh([*due, *thumbs.waiting])
        if "in1" in due:
            shown.append((time.monotonic(), bool(host.read_output("in1")[..., 3].any())))
        time.sleep(0.01)
    return shown


@pytest.mark.parametrize("watched", [True, False], ids=["on air", "idle"])
def test_a_source_whose_first_frame_comes_after_the_settle_still_gets_a_thumbnail(ctx, watched):
    receivers = Receivers(after=3 * HOLD)
    with Host((4, 4), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig())
        if watched:
            host.watch(["in1"])
        thumbs = Thumbnails(settle=HOLD, wait=WAIT)
        shown = thumbnails(host, thumbs, WAIT + 0.5)
        assert [seen for _, seen in shown] == [True], "one thumbnail, once it has a picture"
        # timed from when the camera opened, in load_patch, not from after it: a slow load_patch
        # on a busy runner would otherwise make the thumbnail look early (#742)
        opened = receivers.cameras[0].ready - receivers.after
        assert 3 * HOLD <= shown[0][0] - opened <= 4 * HOLD + 0.3   # not at once (black), nor when the wait is up


def test_a_source_whose_open_takes_most_of_the_wait_still_gets_a_thumbnail(ctx):
    # PyAV opens a working camera in about 1.3 s, a slow one longer: frames run meanwhile
    receivers = Receivers(after=HOLD, opens_in=0.7 * WAIT)
    with Host((4, 4), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig(size="2160p"))
        thumbs = Thumbnails(settle=HOLD, wait=WAIT)
        frames = []
        shown = thumbnails(host, thumbs, WAIT + 0.5, frames)
        assert len(frames) > 10, "the frames waited on the open"
        assert [seen for _, seen in shown] == [True], "its thumbnail holds black"


def test_a_thumbnail_waits_again_for_a_source_reopened_by_an_edit(ctx):
    # Camera In's fps opens the camera again: its first frame comes late again
    receivers = Receivers(after=3 * HOLD)
    with Host((4, 4), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig(size="2160p"))
        thumbs = Thumbnails(settle=HOLD, wait=WAIT)
        assert [seen for _, seen in thumbnails(host, thumbs, WAIT)] == [True]
        assert host.apply_control_message("/lumensynth/in1/fps", ["60"]) is not False
        shown = thumbnails(host, thumbs, WAIT + 0.5)
        assert len(receivers.opened) == 2 and receivers.opened[-1].get("fps") == "60"
        assert [seen for _, seen in shown] == [True], "its thumbnail holds black"


def test_a_source_that_never_gives_a_frame_gets_its_thumbnail_when_the_wait_is_up(ctx):
    with Host((4, 4), ctx=ctx, receivers=Receivers(after=None)) as host:
        host.load_patch(rig())
        thumbs = Thumbnails(settle=HOLD, wait=WAIT)
        began = time.monotonic()
        shown = thumbnails(host, thumbs, WAIT + 0.5)
        assert [seen for _, seen in shown] == [False] and shown[0][0] - began >= WAIT    # black, once
        assert thumbnails(host, thumbs, 0.3) == []


def test_a_thumbnail_taken_without_its_source_is_taken_again_once_the_source_gives_a_frame(ctx):
    """A camera plugged in late, or freed by another Camera In (#891): black when the wait is up,
    then once more with its picture, and not again."""
    with Host((4, 4), ctx=ctx, receivers=Receivers(after=1.5 * WAIT)) as host:
        host.load_patch(rig())
        host.watch(["in1"])                                     # running, as a source on air is
        thumbs = Thumbnails(settle=HOLD, wait=WAIT)
        assert [seen for _, seen in thumbnails(host, thumbs, 2 * WAIT)] == [False, True]
        assert thumbs.waiting == [] and thumbnails(host, thumbs, 0.3) == []


def test_the_wait_is_longer_than_the_settle():
    assert Thumbnails().wait > THUMB_SETTLE


def test_a_thumbnail_is_read_back_once_after_each_change_when_it_has_settled(ctx):
    clock = [0.0]
    with Host((2, 2), ctx=ctx, module_dirs=[MODULES_DIR, os.path.join(ROOT, "tests", "lumensynth_modules")]) as host:
        host.load_patch({"format": 1, "instances": [{"id": "w1", "module": "weighty"}]})
        thumbs = Thumbnails(settle=HOLD, wait=WAIT, now=lambda: clock[0])
        assert thumbs.due(host) == []                           # new: not settled yet
        clock[0] += HOLD
        assert thumbs.due(host) == ["w1"]                       # its one picture
        clock[0] += 10 * HOLD
        assert thumbs.due(host) == []                           # not live: nothing more without a change
        host.apply_control_message("/lumensynth/w1/x", [1.0])
        assert thumbs.due(host) == []                           # the change: it settles first
        clock[0] += HOLD / 2
        host.apply_control_message("/lumensynth/w1/x", [0.5])   # changed again: the settle starts again
        thumbs.due(host)
        clock[0] += HOLD / 2
        assert thumbs.due(host) == []
        clock[0] += HOLD / 2
        assert thumbs.due(host) == ["w1"]
        clock[0] += 10 * HOLD
        assert thumbs.due(host) == []
