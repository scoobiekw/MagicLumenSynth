"""The Canvas wizard (scoobiekw/MagicLumenSynth#591): for a surface of any shape and what feeds it,
the largest canvas the frame rate holds, the surface's own px, the canvas to set, and how each
Output scales it. Expected values are worked by hand from canvas_wizard.py's docstring."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import canvas_wizard as fit  # noqa: E402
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


def test_the_gpus_time_is_a_part_per_frame_and_a_part_per_pixel():
    # measured at one canvas: all of it per pixel
    model = fit.gpu_model([((1920, 1080), 10.0)])
    assert model[0] == 0 and fit.predict_gpu_ms(model, (3840, 2160)) == pytest.approx(40.0)
    # measured at three: the line through the two farthest apart, 5.3 ms at 1 228 800 px and
    # 17.5 at 7 680 000 (the instrument patch's 1920 x 640 and 4800 x 1600): 12.2 ms over
    # 6 451 200 px is 1.891 ms per million, and 5.3 - 1.2288 x 1.891 = 2.976 ms a frame
    model = fit.gpu_model([((1920, 640), 5.3), ((2880, 960), 7.0), ((4800, 1600), 17.5)])
    assert model[0] == pytest.approx(2.976, abs=1e-3) and model[1] * 1e6 == pytest.approx(1.891, abs=1e-3)
    assert fit.predict_gpu_ms(model, (4800, 1600)) == pytest.approx(17.5)
    # a line that would start below 0 ms, or fall as pixels grow: per pixel, from the largest
    assert fit.gpu_model([((1000, 1000), 1.0), ((2000, 1000), 10.0)]) == (0.0, pytest.approx(5e-6))
    assert fit.gpu_model([((1000, 1000), 9.0), ((2000, 1000), 8.0)]) == (0.0, pytest.approx(4e-6))


def test_the_largest_size_is_the_last_step_whose_gpu_time_fits():
    # 10 ms at 1920 x 1080 (2 073 600 px), 15 ms to spend: 3 110 400 px; at 3:1 that is
    # sqrt(3 110 400 / 3) = 1018.2 px tall, so 1016 (a multiple of 8): 3048 x 1016 = 3 096 768 px
    assert fit.largest(fit.gpu_model([((1920, 1080), 10.0)]), 3.0, 15.0) == (3048, 1016)
    # 3 ms a frame and 7 per 2 073 600 px: the 12 ms left pay for 3 554 743 px, 1088.5 tall: 1088
    assert fit.largest((3.0, 7.0 / 2073600), 3.0, 15.0) == (3264, 1088)
    # a GPU with time to spare stops at the longest side a canvas may have: 8192 / 3 = 2730.7
    # tall at most, so 2728, and 3 x 2728 = 8184 across
    assert fit.largest((0.0, 1e-12), 3.0, 15.0, max_side=8192) == (8184, 2728)
    # nothing fits: the part per frame alone is over, or even 64 px tall is
    assert fit.largest((16.0, 1e-9), 3.0, 15.0) is None
    assert fit.largest((0.0, 1.0), 3.0, 15.0) is None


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
    assert plan["measured_at"] == [[2880, 960]] and plan["fixed_ms"] == 0


def test_the_plan_draws_on_the_canvases_measured_before():
    # 6 ms now at 2880 x 960 and 3 ms earlier at 1440 x 480 (a quarter of the pixels): 2 ms a
    # frame and 3 per 2 073 600 px. The 13 ms left pay for 8 985 600 px: 1730.6 tall, so 1728
    plan = fit.plan(6.0, 8.0, (2880, 960), 60, 0.9, RATES, earlier=[((1440, 480), 3.0)])
    assert sorted(plan["measured_at"]) == [[1440, 480], [2880, 960]] and plan["fixed_ms"] == pytest.approx(2.0)
    assert plan["largest"] == [5184, 1728]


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
    # a second surface on another input picture doesn't widen the first's box
    two = {"surfaces": [left_half["surfaces"][0], {"input": 2, "from": [[0.9, 0], [1, 0], [1, 1], [0.9, 1]]}]}
    assert fit.mapping_region(two) == [0, 0, 0.5, 1]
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
            for _ in range(2):                  # two modules' passes, the second with one inside it
                cost.pass_begin()
                fbo.clear(0.5, 0.2, 0.1, 1.0)
                cost.pass_begin()               # not timed again: GL can't nest the queries
                cost.pass_end()
                cost.pass_end()
            cost.end()
        got = cost.status()
        assert got["cpu_ms"] is not None and got["cpu_ms"] >= 0
        if got["gpu_error"] is None:            # a renderer without timer queries says so instead
            assert got["gpu_ms"] is not None and got["gpu_ms"] >= 0
            assert got["frames"] == 8           # the window's worth, each read `lag` frames late
            assert len(cost._pool) + sum(map(len, cost._pending)) == 4    # 2 a frame for `lag` frames, reused
        cost.begin()                            # a frame that raised inside a pass
        cost.pass_begin()
        cost.begin()
        cost.end()
        assert cost.status()["gpu_error"] == got["gpu_error"]
        cost.reset()
        assert cost.status()["gpu_ms"] is None and cost.status()["cpu_ms"] is None
        assert not cost._pending                # frames in flight at the old canvas aren't counted at the new
        cost.release()
    finally:
        ctx.release()


def test_frame_cost_counts_a_held_instance_at_what_its_pass_took_when_it_drew():
    class Query:
        def __init__(self, ns):
            self.elapsed = ns

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    class Ctx:
        took = iter([3_000_000, 1_000_000] + [1_000_000] * 20)     # a: 3 ms when it draws; b: 1 ms, every frame

        def query(self, time):
            return Query(next(self.took))

    cost = live.FrameCost(Ctx(), frames=4, lag=1)
    cost.begin()
    for key in ("a", "b"):
        cost.pass_begin(key)
        cost.pass_end()
    cost.end()
    for _ in range(4):                          # a holds its picture (graph.may_hold) from now on
        cost.begin()
        cost.pass_held("a")
        cost.pass_begin("b")
        cost.pass_end()
        cost.end()
    cost.begin()
    assert cost.status()["gpu_ms"] == pytest.approx(4.0)      # 3 + 1 a frame, held or drawn
    cost.reset()
    assert cost._last == {}


def test_frame_cost_without_gl_measures_the_cpu_alone():
    cost = live.FrameCost(None, frames=4)
    for _ in range(4):
        cost.begin()
        cost.pass_begin()
        cost.pass_end()
        cost.end()
    got = cost.status()
    assert got["cpu_ms"] is not None and got["gpu_ms"] is None and got["gpu_error"] is None


def test_blended_projectors_light_their_width_less_the_overlaps():
    # three 1920 x 1080 across, 240 px shared at each of the two seams: 5760 - 480 = 5280
    assert fit.projector_wall(3, 1, (1920, 1080), 240) == (5280, 1080)
    # a 2 x 2 grid shares the overlap down too: 2160 - 240
    assert fit.projector_wall(2, 2, (1920, 1080), 240) == (3600, 1920)
    assert fit.projector_wall(1, 1, (1920, 1200)) == (1920, 1200)
    for bad in ((0, 1, (1920, 1080), 0), (3, 1, (1920, 1080), 960), (3, 1, (1920, 1080), -1), (3.0, 1, (1920, 1080), 0)):
        with pytest.raises(ValueError):
            fit.projector_wall(*bad)


def test_the_surface_fills_as_much_of_the_feed_as_its_shape_allows():
    assert fit.native(3.0, (5280, 1080)) == [3240, 1080]     # wider than 3:1: as tall as the wall
    assert fit.native(3.0, (3840, 2160)) == [3840, 1280]     # a UHD input: as wide, black above and below
    assert fit.native(16 / 9, (1920, 1080)) == [1920, 1080]
    # four UHD projectors across light 15360 x 2160: more than a canvas may be, so as large as one can
    assert fit.native(15360 / 2160, (15360, 2160), max_side=8192) == [8192, 1152]
    assert fit.native(16.0, (8, 8)) == [8, 1]               # never 0 px a side


def test_the_canvas_to_set_is_the_surfaces_own_px_when_the_frame_rate_allows_it():
    plan = fit.plan(gpu_ms=6.0, cpu_ms=8.0, canvas=(2880, 960), fps=60, headroom=0.9, rates=RATES)
    assert plan["largest"] == [4536, 1512]
    # the projectors show 3240 x 1080: drawing more is drawn for nobody
    assert fit.recommend(plan, [3240, 1080]) == {"size": [3240, 1080], "why": "native", "scale": 1.0, "check": False}
    # they show 5760 x 1920: more than the frame rate allows, so the largest, scaled up 5760 / 4536
    got = fit.recommend(plan, [5760, 1920])
    assert got["size"] == [4536, 1512] and got["why"] == "frame_rate" and got["scale"] == pytest.approx(5760 / 4536)
    # no feed named: the largest
    assert fit.recommend(plan, None) == {"size": [4536, 1512], "why": "frame_rate", "scale": None, "check": False}
    # they show 1920 x 640, smaller than the one canvas measured: its GPU time is a guess
    assert fit.recommend(plan, [1920, 640]) == {"size": [1920, 640], "why": "native", "scale": 1.0, "check": True}
    rows = {tuple(r["size"]): r for r in plan["rows"]}
    assert rows[(1920, 640)]["guess"] and not rows[(2880, 960)]["guess"] and not rows[(3840, 1280)]["guess"]


def test_a_cpu_over_the_budget_recommends_no_smaller_canvas():
    plan = fit.plan(gpu_ms=4.0, cpu_ms=18.0, canvas=(1920, 640), fps=60, headroom=0.9, rates=RATES)
    assert fit.recommend(plan, [3240, 1080]) == {"size": [3240, 1080], "why": "cpu", "scale": 1.0, "check": False}
    unmeasured = fit.plan(None, None, (1920, 640), 60, 0.9, RATES)
    assert fit.recommend(unmeasured, [3240, 1080])["why"] is None
