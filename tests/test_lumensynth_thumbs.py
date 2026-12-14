"""Static thumbnails (thumbs.py) of source modules whose first frame comes late: a camera opened
with PyAV takes over a second, longer than THUMB_HOLD. The Host is headless with a stand-in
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
from lumensynth.thumbs import THUMB_HOLD  # noqa: E402
from lumensynth.thumbs import Thumbnails  # noqa: E402

HOLD, WAIT = 0.1, 1.0       # a short THUMB_HOLD and THUMB_WAIT, so the tests take little time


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
        self.after, self.opens_in, self.opened = after, opens_in, []

    def __call__(self, system, name, options, receives):
        self.opened.append(options)
        time.sleep(self.opens_in)
        return Late(self.after)


def rig(**params):
    return {"format": 3, "instances": [{"id": "in1", "module": "camera_in", "params": params}], "wires": []}


def thumbnails(host, thumbs, seconds):
    """Run frames for `seconds` as the app does: (when, thumbnail) each time in1's thumbnail is
    read back (whether it shows a picture)."""
    shown, end = [], time.monotonic() + seconds
    while time.monotonic() < end:
        host.run_frame()
        due = thumbs.due(host)
        host.refresh(due)
        if "in1" in due:
            shown.append((time.monotonic(), bool(host.read_output("in1")[..., 3].any())))
        time.sleep(0.01)
    return shown


@pytest.mark.parametrize("watched", [True, False], ids=["on air", "idle"])
def test_a_source_whose_first_frame_comes_after_the_hold_still_gets_a_thumbnail(ctx, watched):
    receivers = Receivers(after=3 * HOLD)
    with Host((4, 4), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig())
        if watched:
            host.watch(["in1"])
        thumbs = Thumbnails(hold=HOLD, wait=WAIT)
        shown = thumbnails(host, thumbs, WAIT + 0.5)
        assert shown and shown[-1][1], "its thumbnail holds black"
        assert not shown[0][1]                                  # black while it opens
        picture = next(when for when, seen in shown if seen)
        assert shown[-1][0] - picture <= HOLD + 0.3             # then it holds: not until the wait is up


def test_a_source_whose_open_takes_most_of_the_wait_still_gets_a_thumbnail(ctx):
    # PyAV opens a working camera in about 1.3 s, a slow one longer: frames run meanwhile
    receivers = Receivers(after=HOLD, opens_in=0.7 * WAIT)
    with Host((4, 4), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig(size="2160p"))
        thumbs = Thumbnails(hold=HOLD, wait=WAIT)
        shown = thumbnails(host, thumbs, WAIT + 0.5)
        assert len(shown) > 10, "the frames waited on the open"
        assert shown[-1][1], "its thumbnail holds black"


def test_a_thumbnail_waits_again_for_a_source_reopened_by_an_edit(ctx):
    # Camera In's fps opens the camera again: its first frame comes late again
    receivers = Receivers(after=3 * HOLD)
    with Host((4, 4), ctx=ctx, receivers=receivers) as host:
        host.load_patch(rig(size="2160p"))
        thumbs = Thumbnails(hold=HOLD, wait=WAIT)
        assert thumbnails(host, thumbs, WAIT)[-1][1]
        assert host.apply_control_message("/lumensynth/in1/fps", ["60"]) is not False
        shown = thumbnails(host, thumbs, WAIT + 0.5)
        assert len(receivers.opened) == 2 and receivers.opened[-1].get("fps") == "60"
        assert shown and shown[-1][1], "its thumbnail holds black"


def test_a_source_that_never_gives_a_frame_stops_refreshing_after_the_wait(ctx):
    with Host((4, 4), ctx=ctx, receivers=Receivers(after=None)) as host:
        host.load_patch(rig())
        thumbs = Thumbnails(hold=HOLD, wait=WAIT)
        shown = thumbnails(host, thumbs, WAIT + 0.5)
        assert shown and not any(s for _, s in shown)
        assert shown[-1][0] - shown[0][0] <= WAIT + 0.1
        assert thumbnails(host, thumbs, 0.3) == []


def test_the_wait_is_longer_than_the_hold():
    assert Thumbnails().wait > THUMB_HOLD


def test_a_thumbnail_keeps_refreshing_until_a_weighed_move_comes_to_rest(ctx):
    # weight 1 s (scoobiekw/MagicLumenSynth#201): x is still on its way after the hold, and at
    # rest (to a ten-thousandth of its range) well within 10 s
    clock = [0.0]
    with Host((2, 2), ctx=ctx, module_dirs=[MODULES_DIR, os.path.join(ROOT, "tests", "lumensynth_modules")]) as host:
        host.load_patch({"format": 1, "instances": [{"id": "w1", "module": "weighty"}]})
        thumbs = Thumbnails(hold=HOLD, wait=WAIT, now=lambda: clock[0])
        thumbs.due(host)
        clock[0] = 2 * HOLD
        assert "w1" not in thumbs.due(host)                     # at rest: held
        host.apply_control_message("/lumensynth/w1/x", [1.0])
        assert "w1" in thumbs.due(host)                         # the change
        host.set_time(host.time + 0.5)
        clock[0] += 2 * HOLD
        assert "w1" in thumbs.due(host)                         # past the hold, still moving
        host.set_time(host.time + 10)
        clock[0] += 2 * HOLD
        thumbs.due(host)                                        # last seen moving a hold ago
        clock[0] += 2 * HOLD
        assert "w1" not in thumbs.due(host)                     # at rest: held again
