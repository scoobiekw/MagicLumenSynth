"""The Edges effect's Outline output (scoobiekw/MagicLumenSynth#293) through the headless Host: a
coordinates wire whose x is each pixel's distance to the nearest line as drawn (by jump flooding;
in canvas long sides, as a Pattern's coordinates) and whose y is that line's direction (in turns,
0 along the canvas's x, 0.25 up it, 0 .. 0.5). Its Distance output is the same distance as a grey picture (what a field reads of
it; a field reads a coordinates wire as length(x, y), which the direction would swamp). Their
passes run only while one of them is wired.

The rig and pictures are test_lumensynth_edges_effect.py's (96 x 64 px). They skip without an
OpenGL 3.3 context."""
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
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_edges_effect import BLACK  # noqa: E402
from test_lumensynth_edges_effect import GREY  # noqa: E402
from test_lumensynth_edges_effect import SQUARE  # noqa: E402
from test_lumensynth_edges_effect import WHITE  # noqa: E402
from test_lumensynth_edges_effect import H  # noqa: E402
from test_lumensynth_edges_effect import Rig  # noqa: E402
from test_lumensynth_edges_effect import W  # noqa: E402
from test_lumensynth_feedback_effect import flat  # noqa: E402
from test_lumensynth_feedback_effect import halves  # noqa: E402
from test_lumensynth_feedback_effect import square  # noqa: E402

LONG = max(W, H)


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def outline(r):
    """The Outline output (h, w, 4), top row first."""
    return r.host.read_output("edges1", "outline")


def disc(cx, cy, radius):
    f = flat(BLACK)
    y, x = np.mgrid[0:H, 0:W]
    f[(x + 0.5 - cx) ** 2 + (y + 0.5 - cy) ** 2 < radius ** 2] = (*WHITE, 255)
    return f


def test_outline_is_a_coordinates_output():
    m = load_manifest(MODULES_DIR / "edges")
    assert [(o.id, o.kind) for o in m.outputs] == [("picture", "picture"), ("lines", "picture"),
                                                   ("strength", "picture"), ("outline", "coordinates"),
                                                   ("distance", "picture")]


def test_from_a_straight_line_x_is_the_distance_to_it_and_y_its_direction(ctx):
    with Rig(ctx, operator="canny", steady=0) as r:
        r.frame(halves(BLACK, WHITE))                                   # a vertical edge at x = 48
        r.frame()
        line = int(np.argmax(r.lines()[H // 2]))                        # the one-px line's column
        o = outline(r)
        for c in range(4, W - 4, 7):
            assert o[H // 2, c, 0] == pytest.approx(abs(c - line) / LONG, abs=1 / LONG), c
        assert o[..., 3].min() == 1                                     # everywhere covered
        assert o[8:-8, :, 1] == pytest.approx(0.25, abs=0.02)           # up the canvas
        f = flat(BLACK)
        f[H // 2:] = (*WHITE, 255)                                      # a horizontal edge
        r.frame(f)
        r.frame()
        o = outline(r)
        direction = o[:, 8:-8, 1]
        assert np.minimum(direction, 0.5 - direction) == pytest.approx(0, abs=0.02)   # along x (0, or 0.5 the same)


def test_from_a_circle_x_grows_evenly_out_from_it_and_in_from_it(ctx):
    with Rig(ctx, operator="canny", steady=0) as r:
        r.frame(disc(W / 2, H / 2, 20))
        r.frame()
        o = outline(r)
        row = o[H // 2, :, 0]                                           # across its middle
        centre = W // 2
        assert row[centre] == pytest.approx(20 / LONG, abs=1.5 / LONG)  # its centre: a radius from it
        assert row[centre - 30] == pytest.approx(10 / LONG, abs=1.5 / LONG)    # outside, 10 px off
        assert row[centre - 10] == pytest.approx(10 / LONG, abs=1.5 / LONG)    # inside, 10 px off
        assert row[centre - 20] < 1.5 / LONG                            # on it


def test_a_pattern_fed_by_outline_draws_rings_parallel_to_a_circle(ctx):
    pattern = {"id": "pat1", "module": "pattern", "params": {"pattern": "lines", "spacing": 0.15}}
    wire = {"from": ["edges1", "outline"], "to": ["pat1", "coordinates"]}
    with Rig(ctx, extra=[pattern], wires=[wire], operator="canny", steady=0) as r:
        r.host.watch(["edges1", "pat1"])
        r.frame(disc(W / 2, H / 2, 20))
        r.frame()
        picture = r.host.read_output("pat1", "picture")[..., 3]
        angles = np.linspace(0, 2 * np.pi, 48, endpoint=False)
        ring = [picture[int(H / 2 + 26 * np.sin(a)), int(W / 2 + 26 * np.cos(a))] for a in angles]  # 6 px outside it
        across = picture[H // 2, W // 2 + 21:W // 2 + 46]               # out from it
        assert np.std(ring) < 0.15 and np.ptp(across) > 0.8             # the same round it, stripes out from it


def test_outline_follows_the_lines_as_drawn(ctx):
    with Rig(ctx, threshold=0.5, steady=0) as r:
        r.frame(square(W // 2, H // 2, 32, (90, 90, 90)))              # an edge under the threshold
        r.frame()
        assert outline(r)[..., 3].max() == 0                            # no line, no seed: nothing covered
    weak = square(W // 2, H // 2, 32, (90, 90, 90))
    with Rig(ctx, threshold=0.4, steady=1) as r:                        # Steady holds a line down to it
        for _ in range(10):
            r.frame(SQUARE)
        for _ in range(30):
            r.frame(weak)
        held = r.lines()[H // 2, 28:36].max() > 0.5
        assert held
        assert outline(r)[H // 2, 28:36, 0].min() < 1.5 / LONG          # and the Outline has it


def test_the_outline_passes_run_only_while_it_is_wired(ctx):
    with Rig(ctx, glow=0, steady=0) as r:
        for _ in range(3):
            r.frame(SQUARE)
        assert set(r.host.graph.instances["edges1"].targets) == {"found"}   # the pass that finds the lines alone
        outline(r)                                                      # read: drawn from now on
        before = r.host.graph.pre_runs.get("edges1", 0)
        r.frame(SQUARE)
        assert r.host.graph.pre_runs["edges1"] > before + 1
        assert outline(r)[H // 2, 31, 0] < 1.5 / LONG


def test_outline_from_a_wire_source_follows_its_contours(ctx):
    pattern = {"id": "pat1", "module": "pattern", "params": {"pattern": "lines", "spacing": 0.25}}
    with Rig(ctx, extra=[pattern], feed=("pat1", "phase"), source="wire", width=1.5, steady=0) as r:
        r.frame()
        r.frame()
        o = outline(r)
        assert o[..., 3].min() == 1
        middle = o[:, 24:72, 0]                                         # between its lines at x = 24 and 72
        assert middle.max() == pytest.approx(0.25 / 2, abs=2 / LONG)    # half a spacing off a line at most


def test_the_grey_picture_has_no_lines_and_no_outline(ctx):
    with Rig(ctx, steady=0) as r:
        r.frame(flat(GREY))
        r.frame()
        assert outline(r)[..., 3].max() == 0


def distance(r):
    """The Distance output (h, w, 4), top row first."""
    return r.host.read_output("edges1", "distance")


def test_distance_is_outlines_distance_as_a_grey_picture(ctx):
    with Rig(ctx, operator="canny", steady=0) as r:
        r.frame(disc(W / 2, H / 2, 20))
        r.frame()
        o, d = outline(r), distance(r)
        assert d[..., 3].min() == 1
        for c in range(3):
            assert d[..., c] == pytest.approx(o[..., 0], abs=1e-3)    # grey, its luminance the distance
        assert d[H // 2, W // 2, 0] == pytest.approx(20 / LONG, abs=1.5 / LONG)


def test_distance_alone_wired_runs_the_passes_and_with_no_line_is_transparent(ctx):
    with Rig(ctx, glow=0, steady=0) as r:
        for _ in range(2):
            r.frame(SQUARE)
        assert set(r.host.graph.instances["edges1"].targets) == {"found"}   # the pass that finds the lines alone
        distance(r)                                                     # read Distance, not Outline
        before = r.host.graph.pre_runs["edges1"] if "edges1" in r.host.graph.pre_runs else 0
        r.frame(SQUARE)
        assert r.host.graph.pre_runs["edges1"] > before + 1
        assert distance(r)[H // 2, 31, 0] < 1.5 / LONG
        r.frame(flat(GREY))
        r.frame()
        assert distance(r)[..., 3].max() == 0


def test_the_nearest_line_is_found_on_a_canvas_over_16384_px(ctx):
    """scoobiekw/MagicLumenSynth#970: the canvas may be wider than 14 jump flooding steps reach."""
    wide = (16400, 8)
    if ctx.info["GL_MAX_TEXTURE_SIZE"] < wide[0]:
        pytest.skip(f"this card draws no {wide[0]} px")
    patch = {"format": 1, "canvas": list(wide), "instances": [
        {"id": "pattern1", "module": "pattern", "params": {"spacing": 0.25}},
        {"id": "edges1", "module": "edges", "params": {"operator": "canny", "steady": 0}}],
        "wires": [{"from": ["pattern1", "picture"], "to": ["edges1", "picture"]}]}
    with Host((64, 36), ctx=ctx) as host:
        host.load_patch(patch)
        host.read_output("edges1", "lines")
        host.read_output("edges1", "outline")
        host.run_frame()
        lines, o = host.read_output("edges1", "lines")[4, :, 0], host.read_output("edges1", "outline")[4]
    at = np.flatnonzero(lines > 0.5)
    assert at.size > 1, "no lines to find"
    columns = np.arange(wide[0])
    after = np.clip(np.searchsorted(at, columns), 1, at.size - 1)
    true = np.minimum(np.abs(columns - at[after]), np.abs(columns - at[after - 1]))
    wrong = np.abs(o[:, 0] * wide[0] - true) > 2
    assert not wrong[16:-16].any(), f"{wrong.sum()} of {wide[0]} px have the wrong nearest line"
