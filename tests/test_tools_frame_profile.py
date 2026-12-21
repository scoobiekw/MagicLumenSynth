"""tools/frame_profile.py's --viewers: each Viewer is read back at the rate the app reads it (its
refresh cap, the Output rate and File > Settings' Viewers fps, the lowest winning), unless
--viewers-uncapped asks for every Viewer every frame (scoobiekw/MagicLumenSynth#544)."""
import os
import sys
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import frame_profile  # noqa: E402
from lumensynth.viewers import VIEWER  # noqa: E402

FPS = 60


class Reader:
    """A GpuReadback stand-in: what was asked for, nothing ever ready."""

    def __init__(self):
        self.asked = []

    def request(self, graph, sizes, n):
        self.asked.append(dict(sizes))

    def ready(self, n):
        return []

    def release(self):
        pass


class Host:
    """The little of Host that Viewers uses: Viewers with these refresh caps, each showing m1."""

    def __init__(self, caps):
        viewer = SimpleNamespace(manifest=SimpleNamespace(services=[VIEWER]))
        self.graph = SimpleNamespace(instances={vid: SimpleNamespace(id=vid, **vars(viewer)) for vid in caps})
        self.caps, self.watched = caps, None

    def watch(self, ids):
        self.watched = list(ids)

    def viewers(self):
        return {vid: {"follows": None, "refresh_cap": cap, "shows": ("m1", "out")} for vid, cap in self.caps.items()}


def reads_in_a_second(caps, **options):
    """{viewer id: readbacks asked for} over one second of frames at FPS, on a frame clock."""
    clock = [0.0]
    host, reader = Host(caps), Reader()
    viewers = frame_profile.Viewers(host, (640, 360), fps=FPS, reader=reader, now=lambda: clock[0], **options)
    for n in range(1, FPS + 1):
        viewers.frame(n)
        clock[0] += 1.0 / FPS
    counts = {vid: sum(vid in sizes for sizes in reader.asked) for vid in caps}
    assert viewers.reads == sum(counts.values())
    return counts


def test_a_viewer_capped_at_15_fps_is_read_about_15_times_a_second_in_a_60_fps_profile():
    counts = reads_in_a_second({"v15": 15, "v60": 60})
    assert 14 <= counts["v15"] <= 16
    assert counts["v60"] >= 58


def test_the_viewers_fps_setting_caps_every_viewer_under_its_own_cap():
    counts = reads_in_a_second({"v15": 15, "v30": 30, "v60": 60}, cap=20)
    assert 14 <= counts["v15"] <= 16
    assert 19 <= counts["v30"] <= 21
    assert 19 <= counts["v60"] <= 21


def test_uncapped_reads_every_viewer_every_frame():
    assert reads_in_a_second({"v15": 15, "v60": 60}, uncapped=True) == {"v15": FPS, "v60": FPS}


def test_clear_starts_the_count_again():
    host, reader = Host({"v": 60}), Reader()
    viewers = frame_profile.Viewers(host, (640, 360), fps=FPS, reader=reader, uncapped=True)
    viewers.frame(1)
    viewers.clear()
    assert viewers.reads == 0 and viewers.seconds == []


def test_the_output_says_which_mode_ran():
    args = SimpleNamespace(viewers=(640, 360), viewers_uncapped=False, fps=60.0, viewers_fps=30.0)
    assert frame_profile.viewers_mode(args).startswith("capped")
    assert frame_profile.viewers_mode(SimpleNamespace(**{**vars(args), "viewers_uncapped": True})).startswith("uncapped")
    assert frame_profile.viewers_mode(SimpleNamespace(**{**vars(args), "viewers": None})) is None
