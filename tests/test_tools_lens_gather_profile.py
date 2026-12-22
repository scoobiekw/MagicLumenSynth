"""tools/lens_gather_profile.py (scoobiekw/MagicLumenSynth#11): its patches open and draw, the
throwaway Lens with every control at 0 passes its picture through, and the report reads its
results. The timings themselves are for the show laptop, by hand."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")

import lens_gather_profile as lgp  # noqa: E402
from lumensynth import Host  # noqa: E402

SIZE = (160, 90)
OFF = {k: 0.0 for k in (*lgp.SMEARS, "distortion", "lateral_colour")}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def draw(ctx, tmp_path, patch):
    with Host(SIZE, ctx=ctx, shader_dirs=[], folder=str(tmp_path)) as host:
        host.load_patch(json.loads(json.dumps(patch)))
        host.watch(["pattern", "lens"])
        for f in range(3):
            host.set_time(1.0 + f / 30)
            host.run_frame()
        assert not host.status()["errors"]
        return host.read_output("pattern"), host.read_output("lens")


def test_the_committed_profile_patch_is_the_one_the_script_builds():
    with open(os.path.join(ROOT, "tools", "profile_patches", "lens_gather.json"), encoding="utf-8") as f:
        assert json.load(f) == lgp.patch((1920, 1080), "stacked", {"rays": 32})


def test_every_case_names_a_patch_whose_shader_loads():
    for c in lgp.cases(None, [16, 32, 64]):
        p = lgp.patch(lgp.SIZES[c["size"]], c["chain"], c.get("params"), c.get("baseline", False))
        lens = next(i for i in p["instances"] if i["id"] == "lens")
        assert lens["module"] in p["shaders"]
        assert set(c.get("params", {})) <= set(lgp.DEFAULTS)


def test_the_lens_with_every_control_at_0_passes_its_picture_through(ctx, tmp_path):
    before, after = draw(ctx, tmp_path, lgp.patch(SIZE, "alone", OFF))
    assert np.abs(after - before).max() < 0.01                  # 16-bit sRGB on the way through


def test_the_gather_smears_the_picture(ctx, tmp_path):
    before, after = draw(ctx, tmp_path, lgp.patch(SIZE, "alone", {"rays": 16, "focus": 0.05}))
    assert np.abs(after - before).mean() > 0.01
    assert np.isfinite(after).all()


def test_the_report_takes_the_baseline_from_each_case():
    frame = {"median": 5.0, "p99": 6.0}
    result = {"cases": [{"kind": "baseline", "chain": "stacked", "size": "4K", "rays": None,
                         "frame_gpu_ms": {"median": 3.0, "p99": 3.5}, "ci": ""},
                        {"kind": "stacked", "chain": "stacked", "size": "4K", "rays": 32, "frame_gpu_ms": frame,
                         "ci": "15:00:00: ROGER busy, 0 Windows jobs queued"}]}
    table = lgp.report(result)
    assert "| stacked | 4K | 32 | 5.00 / 6.00 | - | 5.00 | 2.00 | 12 % | 15:00:00: ROGER busy" in table


def test_ci_is_quiet_only_with_roger_idle_and_no_windows_job_waiting():
    idle = {"roger": "online", "windows_queued": 0, "at": "x"}
    assert lgp.ci_note(idle, idle) == ""
    assert "busy" in lgp.ci_note(idle, {**idle, "roger": "busy"})
    assert "1 Windows jobs queued" in lgp.ci_note({**idle, "windows_queued": 1}, idle)


def test_jobs_queued_for_tiny_alone_leave_it_quiet():
    off_ci = {"roger": "online", "windows_queued": 2, "takes_jobs": False, "at": "x"}
    assert lgp.ci_note(off_ci, off_ci) == ""


def test_a_blend_of_n_frames_settles_on_their_mean():
    frames = [np.full((1, 1, 3), float(i % 2)) for i in range(200)]
    assert lgp.blended(frames, 1) is frames
    assert abs(lgp.blended(frames, 8)[-1].item(0) - 0.5) < 0.1


def test_each_turn_case_names_controls_the_shader_has():
    turns = [c for c in lgp.cases({"turn"}, [32]) if c["kind"] != "baseline"]
    assert {c["kind"] for c in turns} == {"turn-" + k for k in lgp.TURNS}
    for _, params, _ in lgp.LOOKS:
        assert set(params) <= set(lgp.DEFAULTS)
