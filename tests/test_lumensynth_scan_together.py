"""Projectors the camera sees apart scanned at once (#366, stage 2 of #309): passes() groups them
(a row in two passes, odd then even), and each projector's result from a pass is the one a scan of
it alone gives, no camera pixel given to the wrong projector: on a rendered row of projectors
(each warped, with a little blur so light spills past its edge). The Host's is
test_lumensynth_scan_together_host.py."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from lumensynth import scan  # noqa: E402
from lumensynth import scanner  # noqa: E402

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


class StaleFlash(Row):
    """A Row whose camera, during the first pass, sees only the right half of `half`'s light (a
    stale frame); the scans after it (each starts with black) see it all."""

    def __init__(self, starts, half):
        super().__init__(starts)
        self.half, self.whole = half, self.feet[half]
        self.feet[half] = self.whole & (np.arange(CAMERA[0]) >= starts[int(half[1])] + SPAN // 2)

    def show(self, key, pattern):
        if pattern is not None and pattern.kind == scan.BLACK:
            self.feet[self.half] = self.whole
        super().show(key, pattern)


def test_a_pass_whose_light_its_flashes_missed_falls_back_to_one_at_a_time():
    starts = [15, 100]                          # overlapping, but p1's flash frame shows only its right half
    _, one, row = scan_row(starts, False)
    stale = StaleFlash(starts, "p1")
    saved = {}
    both = scanner.ScanSet(stale.targets(saved), stale, together=True)
    both.run()
    assert both.passes == [["p0", "p1"]]                # its flash put it apart from p0
    assert both.done == ["p0", "p1"] and not both.failed
    for k in row.keys:
        assert (one[k].corr.valid == saved[k].corr.valid).all() and (one[k].corr.xy == saved[k].corr.xy).all()
