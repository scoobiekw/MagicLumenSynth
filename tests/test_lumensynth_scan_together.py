"""Projectors the camera sees apart scanned at once (#366, stage 2 of #309): passes() groups them
(a row in two passes, odd then even), and each projector's result from a pass is the one a scan of
it alone gives, no camera pixel given to the wrong projector. First on a rendered row of four
projectors (each warped, with a little blur so light spills past its edge), then through the
headless Host."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from lumensynth import scan, scanner  # noqa: E402

CAMERA = (400, 24)
SIZE = (80, 12)
SPAN = 100                                  # camera px each projector lights across


class Row:
    """A camera watching projectors side by side, projector n lighting camera columns
    starts[n] .. starts[n] + SPAN, warped (a power curve), its rows two camera rows each; their
    light adds, then blurs a pixel each way. A virtual clock: each frame is the next 1/30 s."""

    def __init__(self, starts):
        self.starts = list(starts)
        self.keys = [f"p{n}" for n in range(len(starts))]
        self.shown = {k: scan.Pattern(scan.BLACK) for k in self.keys}
        self.now = 0.0
        self.frames = 0
        xs = np.arange(CAMERA[0])
        self.cols, self.feet = {}, {}
        for k, x0 in zip(self.keys, self.starts):
            t = (xs - x0 + 0.5) / SPAN
            self.feet[k] = np.broadcast_to((t >= 0) & (t < 1), (CAMERA[1], CAMERA[0]))
            self.cols[k] = np.clip(np.floor(SIZE[0] * np.clip(t, 0, 1) ** 1.15), 0, SIZE[0] - 1).astype(int)
        self.rows = np.arange(CAMERA[1]) // 2

    def clock(self):
        return self.now

    def show(self, key, pattern):
        self.shown[key] = pattern or scan.Pattern(scan.BLACK)

    def render(self):
        out = np.full((CAMERA[1], CAMERA[0]), 0.05)
        for k in self.keys:
            p = scan.draw(self.shown[k], SIZE).astype(float) / 255
            out += 0.8 * np.where(self.feet[k], p[self.rows[:, None], self.cols[k][None, :]], 0)
        out = (np.roll(out, 1, axis=1) + out + np.roll(out, -1, axis=1)) / 3
        return np.round(np.clip(out, 0, 1) * 255).astype(np.uint8)

    def next_after(self, t, timeout=None, cancel=None):
        if cancel is not None and cancel.is_set():
            raise scanner.Cancelled()
        self.now = max(self.now, t) + 1 / 30
        self.frames += 1
        return scanner.luma(self.render()), self.now

    def targets(self, saved):
        return [scanner.Target(k, k, SIZE, lambda p, k=k: self.show(k, p),
                               lambda r, k=k: saved.__setitem__(k, r), output=k) for k in self.keys]


def scan_row(starts, together):
    row = Row(starts)
    saved = {}
    s = scanner.ScanSet(row.targets(saved), row, together=together)
    s.run()
    return s, saved, row


def test_four_in_a_row_take_two_passes_and_match_scanning_one_at_a_time():
    starts = [15, 100, 185, 270]                # each overlaps the next by 15 px; every other one 70 px apart
    alone, one, _ = scan_row(starts, False)
    both, two, row = scan_row(starts, True)
    assert alone.passes == [["p0"], ["p1"], ["p2"], ["p3"]]
    assert both.passes == [["p0", "p2"], ["p1", "p3"]]
    assert both.status()["passes"] == both.passes and both.status()["together"] is True
    assert sorted(both.done) == alone.done == row.keys and not both.failed     # done in the order scanned
    for k in row.keys:
        a, b = one[k].corr, two[k].corr
        assert a.valid.sum() > 0.8 * SPAN * CAMERA[1]
        assert (a.valid == b.valid).all(), k
        assert (a.xy == b.xy).all(), k
        spill = scan.near(row.feet[k], 1)
        assert not (b.valid & ~spill).any(), k             # nothing past its own light and its blur
        points = np.array([[starts[int(k[1])] + f * SPAN, 11.5] for f in (0.2, 0.5, 0.8)])
        assert np.allclose(scan.lookup(a, points), scan.lookup(b, points), atol=0.5, equal_nan=True)


def test_projectors_just_past_the_margin_share_a_pass_and_keep_their_own_pixels():
    gap = scanner.MARGIN + 3                    # camera px between their lit parts (blur included)
    starts = [20, 20 + SPAN + gap + 2]
    alone, one, row = scan_row(starts, False)
    both, two, _ = scan_row(starts, True)
    assert both.passes == [["p0", "p1"]]
    for k in row.keys:
        assert (one[k].corr.valid == two[k].corr.valid).all() and (one[k].corr.xy == two[k].corr.xy).all()
        mine = scan.near(row.feet[k], 1)
        assert not (two[k].corr.valid & ~mine).any()
        assert (two[k].white[~scan.near(mine, scanner.MARGIN // 2)] == two[k].black[~scan.near(mine, scanner.MARGIN // 2)]).all()
    close = [20, 20 + SPAN + scanner.MARGIN - 4]
    assert scan_row(close, True)[0].passes == [["p0"], ["p1"]]


def strip(x0, x1, width=60):
    m = np.zeros((4, width), bool)
    m[:, x0:x1] = True
    return m


def test_passes_colour_a_row_in_two_whatever_its_order_and_keep_clashes_apart():
    row = {k: strip(x, x + 10, 100) for k, x in (("c", 40), ("a", 0), ("d", 60), ("b", 20), ("e", 80))}
    assert scanner.passes(row, margin=12) == [["c", "a", "e"], ["d", "b"]]
    assert scanner.passes(row, margin=5) == [["c", "a", "d", "b", "e"]]
    assert scanner.passes(row, margin=12, outputs={"a": "m", "c": "m"}) == [["a", "d"], ["b", "e"], ["c"]]
    assert scanner.passes(row, margin=5, kinds={"a": (7, 4), "b": (7, 4), "c": (8, 4), "d": (8, 4), "e": (7, 4)}) \
        == [["a", "b", "e"], ["c", "d"]]
    three = {"a": strip(0, 30), "b": strip(10, 40), "c": strip(20, 50)}       # each overlaps both others
    assert scanner.passes(three) == [["a"], ["b"], ["c"]]
    assert scanner.passes({}) == []
    with pytest.raises(ValueError, match="same bits"):
        scanner.PassScan(lambda p: None, Row([0]), {"a": ((80, 12), strip(0, 1)), "b": ((200, 12), strip(2, 3))})


# Through the Host: three Mappings side by side, the first and third far enough apart to share a pass.

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping_blend import TEST_MODULES  # noqa: E402
from test_lumensynth_scan_set import SIZE as MAP_SIZE  # noqa: E402
from test_lumensynth_scan_set import ctx, lit, mapping, patch  # noqa: E402, F401

STEP = 100
WIDE = (2 * STEP + MAP_SIZE[0], MAP_SIZE[1])


class Wall3(CpuReceiver):
    def __init__(self, host):
        super().__init__()
        self.host, self.source = host, "wall"

    def latest(self):
        out = np.zeros((WIDE[1], WIDE[0], 4), np.uint16)
        for n, iid in enumerate(("map1", "map2", "map3")):
            try:
                frame = self.host.sent_frame(iid)
            except (KeyError, RuntimeError):
                continue
            out[:, n * STEP:n * STEP + MAP_SIZE[0]] += frame
        return np.clip(out, 0, 255).astype(np.uint8)

    def close(self):
        self.release()


def test_the_host_scans_projectors_apart_together(ctx, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(scanner, "SETTLE", 0.1)
    monkeypatch.setattr(scanner, "LATENCY_MOST", 0.3)
    monkeypatch.setattr(scanner, "FLASH", 0.2)
    holder = {}
    host = holder["host"] = Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
                                 receivers=lambda *a: Wall3(holder["host"]), folder=str(tmp_path))
    try:
        host.load_patch(patch(mapping("map1"), mapping("map2"), mapping("map3")))
        host.watch(["cam1"])
        host.run_frame()
        host.start_scan_set(["map1", "map2", "map3"], "cam1", "ptz1", together=True)
        s, deadline, groups = host._scan, time.monotonic() + 120, set()
        while s.state in scanner.RUNNING and time.monotonic() < deadline:
            on = frozenset(k for k, p in list(host._scan_patterns.items()) if lit(p))
            if on:
                groups.add(on)
            host.run_frame()
            time.sleep(0.002)
        s.join(5)
        status = host.scan_status()
        assert status["state"] == "done", status
        assert status["passes"] == [["map1", "map3"], ["map2"]] and status["together"] is True
        assert frozenset({"map1", "map3"}) in groups and all(g <= {"map1", "map3"} or g == {"map2"} for g in groups)
        xs = np.arange(MAP_SIZE[0])
        for n, iid in enumerate(("map1", "map2", "map3")):
            back, info = scanner.load(scanner.path_for(str(tmp_path), iid))
            c, x0 = back.corr, n * STEP
            assert info["together"] is True
            assert c.valid[:, x0:x0 + MAP_SIZE[0]].all() and c.valid.sum() == MAP_SIZE[0] * MAP_SIZE[1], iid
            assert (c.xy[:, x0:x0 + MAP_SIZE[0], 0] == xs[None]).all()
    finally:
        host.release()
