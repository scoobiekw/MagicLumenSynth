"""Scanlines, the example module of docs/writing-a-module.md, through the headless Host. The spec:
Darkness 0 leaves the picture as it was; at 1 the light falls to nothing half a line from the
frame's centre and is whole at the centre; Count lines fit in a frame height; Angle turns the
lines clockwise; Roll moves them down, that many lines a second; a field into Darkness darkens
only where it is bright; alpha is kept."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.graph import may_hold  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
EXAMPLES = os.path.join(ROOT, "docs", "examples")       # where Scanlines is; a module that ships is in MODULES_DIR
W, H = 96, 64                                           # landscape, so a mistake with the aspect shows


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, field=None, **params):
    """A half-transparent white picture through Scanlines (`fx`) into a Video Out. `field` is
    (module, output port, params) wired into Darkness, at depth 1."""
    patch = {"format": 3,
             "instances": [{"id": "white", "module": "swatch", "params": {"r": 1.0, "g": 1.0, "b": 1.0, "a": 0.5}},
                           {"id": "fx", "module": "scanlines", "params": params, "depth": {"darkness": 1.0}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [{"from": ["white", "picture"], "to": ["fx", "picture"]},
                       {"from": ["fx", "picture"], "to": ["out1", "picture"]}]}
    if field:
        module, port, field_params = field
        patch["instances"].insert(0, {"id": "field", "module": module, "params": field_params})
        patch["wires"].append({"from": ["field", port], "to": ["fx", "darkness"]})
    host = Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES, EXAMPLES])
    host.load_patch(patch)
    return host


def light(host, t=0.0):
    """How much of the picture's light Scanlines lets through at each pixel at `t` seconds, top row
    first; checks alpha on the way."""
    host.set_time(t)
    host.run_frame()
    assert host.graph.instances["fx"].error is None
    out = host.read_output("fx")
    np.testing.assert_allclose(out[..., 3], 0.5, atol=1e-3)
    return out[..., 0] / 0.5


def test_darkness_0_leaves_the_picture_as_it_was(ctx):
    with make_host(ctx, darkness=0.0) as host:
        np.testing.assert_allclose(light(host), 1.0, atol=1e-3)


def test_the_lines_are_level_and_count_of_them_fit_in_a_frame_height(ctx):
    # 4 lines in 64 rows: 16 rows a line, whole light at the centre (between rows 31 and 32) and
    # none 8 rows either side of it
    with make_host(ctx, darkness=1.0, count=4.0) as host:
        got = light(host)
    np.testing.assert_allclose(got, np.broadcast_to(got[:, :1], got.shape), atol=1e-3)      # level
    rows = got[:, 0]
    assert rows[31] > 0.98 and rows[32] > 0.98
    dark = [int(r) for r in range(H) if rows[r] < 0.02]
    assert dark == [7, 8, 23, 24, 39, 40, 55, 56]


def test_a_positive_angle_turns_the_lines_clockwise(ctx):
    # level lines turned 45 degrees clockwise fall from the top left to the bottom right, so the
    # light along that diagonal is the same all the way
    with make_host(ctx, darkness=1.0, count=4.0, angle=45.0) as host:
        got = light(host)
    down = [got[H // 2 + k, W // 2 + k] for k in range(-25, 25)]
    up = [got[H // 2 - 1 - k, W // 2 + k] for k in range(-25, 25)]
    assert np.ptp(down) < 0.01
    assert np.ptp(up) > 0.9


def test_roll_moves_the_lines_down_that_many_a_second(ctx):
    # a quarter of a line, 4 rows, after a quarter of a second at 1 line/s
    with make_host(ctx, darkness=1.0, count=4.0, roll=1.0) as host:
        start = light(host, 0.0)
        moved = light(host, 0.25)
    np.testing.assert_allclose(moved[4:], start[:-4], atol=0.01)


def test_a_field_darkens_only_where_it_is_bright(ctx):
    # phase_source's seam: 0 on the left half, 1 on the right
    with make_host(ctx, field=("phase_source", "phase", {"seam": 1.0}), darkness=0.0, count=4.0) as host:
        got = light(host)
    np.testing.assert_allclose(got[:, :W // 2], 1.0, atol=1e-3)
    assert got[:, W // 2 + 2:].min() < 0.02


def test_it_may_hold_and_answers_over_osc(ctx):
    with make_host(ctx) as host:
        assert may_hold(host.graph.instances["fx"].manifest)
        light(host, 0.1)
        light(host, 0.2)
        assert "fx" in host.graph.held                      # nothing changed: it keeps its picture
        assert host.apply_control_message("/lumensynth/fx/darkness/norm/now", [0.0])
        np.testing.assert_allclose(light(host, 0.3), 1.0, atol=1e-3)
        assert "fx" not in host.graph.held
