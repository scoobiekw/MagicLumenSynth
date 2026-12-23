"""MagicLumenSynth's graph, through the headless Host: any output into any input, feedback
loops, unread outputs, a broken module, warm-up and the GPU check (#54).

The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe) and macOS."""
import logging
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

# test modules: probe copies its input and gives its standard readings; warp gives coordinates;
# accumulate adds a constant to its input; broken doesn't compile
TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
LUMA = np.array([0.2126, 0.7152, 0.0722])            # Rec.709


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def host(ctx, size=(64, 48)):
    return Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])


def patch(instances, wires=()):
    return {"format": 1, "instances": [{"id": i, **spec} for i, spec in instances.items()],
            "wires": [{"from": list(a), "to": list(b)} for a, b in wires]}


def probe(ctx, source, port, size=(64, 48)):
    """What a probe wired to `source`'s output `port` reads: the raw wire, as picture, as scalar."""
    with host(ctx, size) as h:
        h.load_patch(patch({"source1": source, "probe1": {"module": "probe"}},
                           [(("source1", port), ("probe1", "source"))]))
        h.run_frame()
        return h.read_output("probe1", "copy"), h.read_output("probe1", "picture"), h.read_output("probe1", "scalar")


def test_coordinates_into_a_picture_input_read_as_a_map_of_x_and_y(ctx):
    raw, picture, scalar = probe(ctx, {"module": "warp", "params": {"coverage": 0.5}}, "coordinates")
    x, y, cover = raw[..., 0], raw[..., 1], raw[..., 3]
    assert np.allclose(cover, 0.5)
    # as picture: x and y from -0.5..0.5 to 0..1 in red and green, premultiplied by the coverage
    assert np.allclose(picture[..., 0], (x + 0.5) * cover, atol=1e-6)
    assert np.allclose(picture[..., 1], (y + 0.5) * cover, atol=1e-6)
    assert np.allclose(picture[..., 2], 0.0)
    assert np.allclose(picture[..., 3], cover)
    # as scalar: the distance from the centre, times the coverage
    assert np.allclose(scalar[..., 0], np.hypot(x, y) * cover, atol=1e-6)


def test_a_phase_into_a_picture_input_reads_as_its_fringes(ctx):
    raw, picture, scalar = probe(ctx, {"module": "pattern", "params": {"spacing": 0.1, "opacity": 0.8}}, "phase")
    phase, amp = raw[..., 0], raw[..., 2]
    fringes = amp * (0.5 + 0.5 * np.cos(2 * np.pi * phase))
    for c in range(3):
        assert np.allclose(picture[..., c], fringes, atol=1e-4)
    assert np.allclose(picture[..., 3], 1.0)
    assert np.allclose(scalar[..., 0], phase, atol=1e-5)             # the phase in cycles


def test_a_picture_reads_as_itself_and_as_its_luminance(ctx):
    raw, picture, scalar = probe(ctx, {"module": "pattern", "params": {"spacing": 0.1, "color": "#ff8000"}},
                                 "picture")
    assert raw[..., 3].std() > 0.3
    assert np.array_equal(picture, raw)
    assert np.allclose(scalar[..., 0], raw[..., :3] @ LUMA, atol=1e-6)


def test_a_patterns_background_fills_its_gaps_at_its_own_opacity(ctx):
    look = {"spacing": 0.2, "color": "#ff0000", "opacity": 0.5}
    lines, *_ = probe(ctx, {"module": "pattern", "params": look}, "picture")
    filled, *_ = probe(ctx, {"module": "pattern", "params": {**look, "background": "#0000ff", "background_opacity": 0.8}}, "picture")
    gaps = 1.0 - lines[..., 3]
    assert lines[..., 3].min() == 0.0 and gaps.min() < 0.51                         # as made, the gaps are transparent
    assert np.allclose(filled, lines + np.stack([0 * gaps, 0 * gaps, 0.8 * gaps, 0.8 * gaps], -1), atol=1e-3)


def test_inverting_a_pattern_on_a_solid_background_turns_its_gaps_over_too(ctx):
    def inverted(**params):
        with host(ctx) as h:
            h.load_patch(patch({"pattern1": {"module": "pattern", "params": {"spacing": 0.2, **params}},
                                "color1": {"module": "color", "params": {"invert": True}}},
                               [(("pattern1", "picture"), ("color1", "picture"))]))
            h.run_frame()
            return h.read_output("pattern1", "picture"), h.read_output("color1", "picture")
    _, black = inverted()
    assert np.allclose(black[..., :3], 0.0, atol=1e-3)                              # white lines, nothing behind: nothing to add
    was, now = inverted(background_opacity=1.0)
    line, gap = was[..., 0] > 0.999, was[..., 0] < 0.001
    assert line.any() and gap.any() and np.allclose(now[..., 3], 1.0, atol=1e-3)
    assert np.allclose(now[line][:, :3], 0.0, atol=2e-3) and np.allclose(now[gap][:, :3], 1.0, atol=2e-3)


def frames(h, n, *reads):
    """Run n frames; each frame's values of the given (instance, port) outputs, at one pixel."""
    out = []
    for _ in range(n):
        h.run_frame()
        out.append(tuple(float(h.read_output(i, p)[5, 7, 0]) for i, p in reads))
    return out


def main_frames(ctx, p, times=(0.0, 0.5, 1.25)):
    with host(ctx, (96, 64)) as h:
        h.load_patch(p)
        out = []
        for t in times:
            h.set_time(t)
            h.run_frame()
            out.append(h.read_output("pattern1"))
        return out


@pytest.mark.parametrize("kind", ["lines", "square_grid"])
def test_connecting_or_disconnecting_an_unread_output_doesnt_change_the_main_output(ctx, kind):
    look = {"module": "pattern", "params": {"pattern": kind, "spacing": 0.08, "spin": 20.0, "flow": 0.5}}
    alone = main_frames(ctx, patch({"pattern1": look}))
    wired = main_frames(ctx, patch({"pattern1": look, "probe1": {"module": "probe"}, "probe2": {"module": "probe"}},
                                   [(("pattern1", "phase"), ("probe1", "source")),
                                    (("pattern1", "coordinates"), ("probe2", "source"))]))
    assert alone[0][..., 3].std() > 0.3
    for a, w in zip(alone, wired):
        assert np.array_equal(a, w)


def test_an_output_nothing_is_wired_to_can_still_be_read(ctx):
    # as the preview reads one: Pattern's Coordinates, read without a wire, are the canvas's
    with host(ctx, (40, 20)) as h:
        h.load_patch(patch({"pattern1": {"module": "pattern"}}))
        h.run_frame()
        coords = h.read_output("pattern1", "coordinates")
    assert coords[0, 0, 0] == pytest.approx(-0.5 + 0.5 / 40)
    assert coords[-1, -1, 1] == pytest.approx(0.25 - 0.5 / 40)


def test_a_module_whose_shader_fails_passes_its_main_input_through_and_host_status_names_the_error(ctx):
    look = {"module": "pattern", "params": {"pattern": "square_grid", "spacing": 0.1}}
    p = patch({"pattern1": look, "broken1": {"module": "broken"}, "probe1": {"module": "probe"}},
              [(("pattern1", "phase"), ("broken1", "source")), (("broken1", "picture"), ("probe1", "source"))])
    with host(ctx) as h:
        h.load_patch(p)                                  # loads: one broken module doesn't stop the show
        h.run_frame()
        phase = h.read_output("pattern1", "phase")
        assert np.array_equal(h.read_output("broken1"), phase)
        assert not h.read_output("broken1", "extra").any()             # its other outputs: transparent black
        seen = h.read_output("probe1", "seen")
        assert (seen[..., 1] == 1).all() and (seen[..., 2] == 1).all()   # still a phase pair downstream
        errors = h.status()["errors"]
    assert list(errors) == ["broken1"]
    assert "no_such_variable" in errors["broken1"]


def test_a_module_whose_pass_fails_while_running_passes_its_main_input_through(ctx):
    # mistyped compiles, but its float parameter is a vec3 in the shader, so setting it fails
    p = patch({"pattern1": {"module": "pattern", "params": {"spacing": 0.1}}, "mistyped1": {"module": "mistyped"}},
              [(("pattern1", "picture"), ("mistyped1", "source"))])
    with host(ctx) as h:
        h.load_patch(p)
        h.run_frame()
        picture = h.read_output("pattern1")
        assert picture[..., 3].std() > 0.3
        assert np.array_equal(h.read_output("mistyped1"), picture)
        errors = h.status()["errors"]
    assert list(errors) == ["mistyped1"]
    assert "didn't run" in errors["mistyped1"]


def test_a_broken_module_with_nothing_wired_in_gives_transparent_black(ctx):
    with host(ctx) as h:
        h.load_patch(patch({"broken1": {"module": "broken"}}))
        h.run_frame()
        assert not h.read_output("broken1").any()
        assert "broken1" in h.status()["errors"]


def test_host_status_has_no_errors_when_every_module_runs(ctx):
    with host(ctx) as h:
        h.load_patch(patch({"pattern1": {"module": "pattern"}}))
        h.run_frame()
        assert h.status()["errors"] == {}


def test_loading_a_patch_compiles_and_runs_every_module_so_the_first_frame_compiles_nothing(ctx):
    p = patch({"pattern1": {"module": "pattern"}, "pattern2": {"module": "pattern", "params": {"pattern": "circles"}},
               "probe1": {"module": "probe"}, "broken1": {"module": "broken"}},
              [(("pattern1", "phase"), ("probe1", "source")), (("pattern2", "picture"), ("broken1", "source"))])
    with host(ctx) as h:
        h.load_patch(p)
        warm = h.status()
        assert set(warm["runs"]) == {"pattern1", "pattern2", "probe1", "broken1"}
        assert all(n == 1 for n in warm["runs"].values())               # each ran once, off air
        compiled = warm["compiles"]
        assert compiled >= 4
        h.watch(["probe1", "broken1"])                                  # no Output: the window shows them
        for _ in range(3):
            h.run_frame()
        assert h.status()["compiles"] == compiled                       # live frames compile nothing
        status = h.status()                                             # each drew, or held its picture (may_hold)
        assert all(n + status["holds"].get(iid, 0) == 4 for iid, n in status["runs"].items())


def test_warm_up_leaves_nothing_behind_for_the_first_frame_to_read(ctx):
    with host(ctx) as h:
        h.load_patch(patch({"count1": {"module": "accumulate"}}, [(("count1", "sum"), ("count1", "source"))]))
        assert not h.read_output("count1").any()             # nothing run on air yet
        assert frames(h, 2, ("count1", "sum")) == [(1,), (2,)]


def test_a_module_wired_into_itself_reads_its_previous_frame(ctx):
    with host(ctx) as h:
        h.load_patch(patch({"count1": {"module": "accumulate"}}, [(("count1", "sum"), ("count1", "source"))]))
        assert frames(h, 4, ("count1", "sum")) == [(1,), (2,), (3,), (4,)]     # frame 0 read nothing


def test_a_renamed_instance_keeps_its_loop_and_its_wired_outputs(ctx):
    p = patch({"count1": {"module": "accumulate"}, "pattern1": {"module": "pattern"}, "probe1": {"module": "probe"}},
              [(("count1", "sum"), ("count1", "source")), (("pattern1", "phase"), ("probe1", "source"))])
    with host(ctx) as h:
        h.load_patch(p)
        assert frames(h, 2, ("count1", "sum")) == [(1,), (2,)]
        h.rename_instance("count1", "counter")
        h.rename_instance("pattern1", "lines")
        h.read_output("lines", "coordinates")                  # compiles lines for one more output
        assert frames(h, 2, ("counter", "sum")) == [(3,), (4,)]
        assert np.array_equal(h.read_output("probe1", "copy"), h.read_output("lines", "phase"))


def test_a_loop_through_two_modules_carries_the_previous_frame_on_the_wire_that_closes_it(ctx):
    # a -> b -> a: the wire into a (first in the patch) closes the loop, so a reads b's last frame
    # and b reads a's frame now: a = b' + 1, b = a + 10
    loop = patch({"a": {"module": "accumulate"}, "b": {"module": "accumulate", "params": {"add": 10}}},
                 [(("a", "sum"), ("b", "source")), (("b", "sum"), ("a", "source"))])
    with host(ctx) as h:
        h.load_patch(loop)
        assert frames(h, 3, ("a", "sum"), ("b", "sum")) == [(1, 11), (12, 22), (23, 33)]


def test_a_module_after_a_loop_reads_the_loop_this_frame(ctx):
    # tail is first in the patch but outside the loop, so its wire is an ordinary one
    p = patch({"tail": {"module": "accumulate", "params": {"add": 0}}, "a": {"module": "accumulate"},
               "b": {"module": "accumulate", "params": {"add": 10}}},
              [(("b", "sum"), ("tail", "source")), (("a", "sum"), ("b", "source")), (("b", "sum"), ("a", "source"))])
    with host(ctx) as h:
        h.load_patch(p)
        assert frames(h, 2, ("b", "sum"), ("tail", "sum")) == [(11, 11), (22, 22)]


def test_host_status_reports_the_gl_renderer_and_the_host_logs_it_at_start(ctx, caplog):
    with caplog.at_level(logging.INFO, logger="lumensynth"):
        with Host((16, 16), ctx=ctx) as h:
            assert h.status()["renderer"] == ctx.info["GL_RENDERER"]
    assert ctx.info["GL_RENDERER"] in caplog.text


class StandInContext:
    """A GL context as far as the GPU check sees one: the driver's names for itself."""

    def __init__(self, renderer, vendor):
        self.info = {"GL_RENDERER": renderer, "GL_VENDOR": vendor}


@pytest.mark.parametrize("renderer, vendor, discrete", [
    ("NVIDIA GeForce RTX 2070 Super with Max-Q Design/PCIe/SSE2", "NVIDIA Corporation", True),
    ("AMD Radeon RX 6800M", "ATI Technologies Inc.", True),
    ("Apple M2 Pro", "Apple", True),                          # one GPU: nothing to switch to
    ("Intel(R) Arc(TM) A770 Graphics", "Intel", True),        # Arc desktop and laptop cards: discrete
    ("Mesa Intel(R) Arc(tm) A370M Graphics (DG2)", "Intel", True),
    ("Intel(R) Arc(TM) B580 Graphics", "Intel", True),
    ("Intel(R) Arc(TM) Graphics", "Intel", False),            # Meteor Lake's Arc: integrated
    ("Intel(R) Arc(TM) 140V GPU (16GB)", "Intel", False),      # Lunar Lake's Arc: integrated
    ("Intel(R) UHD Graphics 630", "Intel", False),
    ("Mesa Intel(R) Iris(R) Xe Graphics (TGL GT2)", "Intel", False),
    ("AMD Radeon(TM) Graphics", "ATI Technologies Inc.", False),
    ("AMD Radeon 780M Graphics", "ATI Technologies Inc.", False),
    ("llvmpipe (LLVM 15.0.7, 256 bits)", "Mesa", False),
    ("GDI Generic", "Microsoft Corporation", False),
])
def test_host_status_warns_when_the_gl_context_isnt_on_the_discrete_gpu(renderer, vendor, discrete, caplog):
    with caplog.at_level(logging.WARNING, logger="lumensynth"):
        status = Host((16, 16), ctx=StandInContext(renderer, vendor)).status()
    assert status["renderer"] == renderer
    if discrete:
        assert status["gpu_warning"] is None
        assert not caplog.records
    else:
        assert renderer in status["gpu_warning"] and "discrete GPU" in status["gpu_warning"]
        assert "discrete GPU" in caplog.text
