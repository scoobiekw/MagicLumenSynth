"""Render fit (scoobiekw/MagicLumenSynth#591): the largest canvas of a shape the frame rate holds,
from what a frame costs, and how each Output scales it to the projectors or a wall controller.
Expected values are worked by hand from the rule in fit.py's docstring."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import fit  # noqa: E402
from lumensynth import live  # noqa: E402
from lumensynth.host import MAX_CANVAS  # noqa: E402

RATES = (60, 50, 30, 25)


def test_a_frames_budget_is_the_headroom_of_a_frame():
    assert fit.frame_budget_ms(60, 0.9) == pytest.approx(15.0)
    assert fit.frame_budget_ms(30, 0.8) == pytest.approx(26.667, abs=1e-3)


def test_a_shape_is_read_from_how_an_operator_writes_it():
    assert fit.aspect_of("3:1") == 3.0
    assert fit.aspect_of("16:9") == pytest.approx(16 / 9)
    assert fit.aspect_of("3840x1280") == 3.0
    assert fit.aspect_of([5760, 1920]) == 3.0
    assert fit.ratio_label(3.0) == "3:1" and fit.ratio_label(16 / 9) == "16:9"
    for bad in ("wide", "0:1", "3:0", "40:1", None):
        with pytest.raises(ValueError):
            fit.aspect_of(bad)


def test_sizes_are_whole_steps_in_the_shape():
    assert fit.shaped(1280, 3.0) == (3840, 1280)
    assert fit.shaped(1083, 3.0) == (3240, 1080)        # 1083 rounds to 1080, a multiple of 8


def test_the_gpus_time_is_predicted_in_proportion_to_the_pixels():
    assert fit.predict_gpu_ms(10.0, (1920, 1080), (3840, 2160)) == pytest.approx(40.0)


def test_the_largest_size_is_the_last_step_whose_gpu_time_fits():
    # 10 ms at 1920 x 1080 (2 073 600 px), 15 ms to spend: 3 110 400 px; at 3:1 that is
    # sqrt(3 110 400 / 3) = 1018.2 px tall, so 1016 (a multiple of 8): 3048 x 1016 = 3 096 768 px
    assert fit.largest(10.0, (1920, 1080), 3.0, 15.0) == (3048, 1016)
    # a GPU with time to spare stops at the longest side a canvas may have: 8192 / 3 = 2730.7
    # tall at most, so 2728, and 3 x 2728 = 8184 across
    assert fit.largest(0.01, (1920, 1080), 3.0, 15.0, max_side=8192) == (8184, 2728)
    # nothing fits: even 64 px tall is over
    assert fit.largest(1e9, (1920, 1080), 3.0, 15.0) is None


def test_the_plan_names_the_largest_size_and_marks_what_fits():
    plan = fit.plan(gpu_ms=6.0, cpu_ms=8.0, canvas=(2880, 960), fps=60, headroom=0.9, rates=RATES)
    assert plan["aspect_label"] == "3:1" and plan["budget_ms"] == pytest.approx(15.0)
    assert plan["limit"] == "gpu"
    # 6 ms at 2 764 800 px; 15 ms pays for 6 912 000 px: sqrt(6 912 000 / 3) = 1517.9 -> 1512 tall
    assert plan["largest"] == [4536, 1512]
    rows = {tuple(r["size"]): r for r in plan["rows"]}
    assert rows[(2880, 960)]["current"] and rows[(2880, 960)]["gpu_ms"] == pytest.approx(6.0)
    assert rows[(4536, 1512)]["fits"]
    assert rows[(3840, 1280)]["fits"] and not rows[(4800, 1600)]["fits"]
    assert [r["size"][1] for r in plan["rows"]] == sorted(r["size"][1] for r in plan["rows"])
    assert plan["cpu_rate"] == 60 and plan["gpu_rate_now"] == 60


def test_a_cpu_over_the_budget_fits_no_canvas_and_names_the_rate_it_keeps():
    # 18 ms of CPU: over 60 fps's 15 ms, within 50 fps's 18 ms
    plan = fit.plan(gpu_ms=4.0, cpu_ms=18.0, canvas=(1920, 640), fps=60, headroom=0.9, rates=RATES)
    assert plan["limit"] == "cpu" and plan["largest"] is None and plan["cpu_rate"] == 50
    assert not any(r["fits"] for r in plan["rows"])
    plan = fit.plan(gpu_ms=4.0, cpu_ms=50.0, canvas=(1920, 640), fps=60, headroom=0.9, rates=RATES)
    assert plan["cpu_rate"] is None


def test_nothing_is_decided_until_a_frame_is_measured():
    plan = fit.plan(None, None, (1920, 1080), 60, 0.9, RATES, aspect=3.0)
    assert not plan["measured"] and plan["largest"] is None and plan["rows"] == [] and plan["limit"] is None


def test_a_mapping_scales_the_part_of_the_canvas_it_shows_to_its_projector():
    left_half = {"surfaces": [{"from": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}]}
    assert fit.mapping_region(left_half) == [0, 0, 0.5, 1]
    assert fit.mapping_region({"surfaces": []}) is None
    # half of a 1920 x 640 canvas is 960 x 640, onto a 1920 x 1080 projector
    across, down = fit.mapping_scale((1920, 1080), [0, 0, 0.5, 1], (1920, 640))
    assert across == pytest.approx(2.0) and down == pytest.approx(1.6875)
    assert fit.scale_label(1.5) == "up ×1.50" and fit.scale_label(0.75) == "down ×0.75"
    assert fit.scale_label(1.01) == "1:1"


def test_a_wall_controllers_input_takes_the_canvas_whole_keeping_its_shape():
    # a 3:1 canvas into a UHD input: as wide as it, bars above and below
    assert fit.input_fit((3840, 1280), (3840, 2160)) == {"scale": 1.0, "placed": [3840, 1280], "bars": "top and bottom"}
    # a smaller canvas into a 3:1 input: scaled up to fill it
    got = fit.input_fit((2880, 960), (3840, 1280))
    assert got["scale"] == pytest.approx(4 / 3) and got["placed"] == [3840, 1280] and got["bars"] is None


def test_max_canvas_is_the_hosts():
    assert fit.MAX_SIDE == MAX_CANVAS


def test_frame_cost_times_the_gpu_without_waiting_for_it():
    ctx = standalone_context(330)
    try:
        cost = live.FrameCost(ctx, frames=8, lag=2)
        fbo = ctx.simple_framebuffer((256, 256))
        fbo.use()
        for _ in range(12):
            cost.begin()
            fbo.clear(0.5, 0.2, 0.1, 1.0)
            cost.end()
        got = cost.status()
        assert got["cpu_ms"] is not None and got["cpu_ms"] >= 0
        if got["gpu_error"] is None:            # a renderer without timer queries says so instead
            assert got["gpu_ms"] is not None and got["gpu_ms"] >= 0
            assert got["frames"] == 8           # the window's worth, each read `lag` frames late
        cost.reset()
        assert cost.status()["gpu_ms"] is None and cost.status()["cpu_ms"] is None
        cost.release()
    finally:
        ctx.release()


def test_frame_cost_without_gl_measures_the_cpu_alone():
    cost = live.FrameCost(None, frames=4)
    for _ in range(4):
        cost.begin()
        cost.end()
    got = cost.status()
    assert got["cpu_ms"] is not None and got["gpu_ms"] is None and got["gpu_error"] is None
