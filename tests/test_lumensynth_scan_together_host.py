"""Projectors the camera sees apart scanned at once (#366) through the headless Host: three
Mappings side by side, the first and third far enough apart to share a pass, scanned as two
passes, each result as a scan of it alone gives it."""
import os
import sys
import time

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

pytest.importorskip("moderngl")
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import scanner  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.receives import CpuReceiver  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping_blend import TEST_MODULES  # noqa: E402
from test_lumensynth_scan_set import SIZE as MAP_SIZE  # noqa: E402
from test_lumensynth_scan_set import lit  # noqa: E402
from test_lumensynth_scan_set import mapping  # noqa: E402
from test_lumensynth_scan_set import patch  # noqa: E402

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


def test_the_host_scans_projectors_apart_together(tmp_path, monkeypatch):
    ctx = standalone_context(330)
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
        ctx.release()
