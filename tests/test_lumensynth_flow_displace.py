"""Flow into Displace (scoobiekw/MagicLumenSynth#874 into #872), through the headless Host: Flow's
`flow` wire is the motion at each pixel in frame heights a second, +x right and +y down, and
Displace's Map as the push moves its picture by a coordinates wire's x and y times Amount. So with
Amount 1 a picture is pushed, where the source moves, by what the source moves in a second, the
way it moves. Each module's own tests use a stand-in for the other; this one wires the two."""
import numpy as np
import pytest

from test_lumensynth_flow import EDGE
from test_lumensynth_flow import SPEED
from test_lumensynth_flow import H
from test_lumensynth_flow import Rig
from test_lumensynth_flow import W
from test_lumensynth_flow import ctx  # noqa: F401  (the GL fixture)

COLS, ROWS = np.meshgrid(np.arange(W, dtype=np.float64), np.arange(H, dtype=np.float64))


def read_from(out):
    """The (column, row) of Warp's picture that each pixel of `out` shows: Warp's red and green
    are a pixel's place from the centre over the long side, plus a half, times its alpha."""
    place = (out[..., :2] / out[..., 3:4] - 0.5) * max(W, H)
    return place[..., 0] + W / 2 - 0.5, place[..., 1] + H / 2 - 0.5


@pytest.mark.parametrize("right, down", [(SPEED, 0.0), (0.0, SPEED), (-SPEED, -0.6 * SPEED)])
def test_displace_pushes_its_picture_the_way_flow_says_the_source_moves(ctx, right, down):  # noqa: F811
    extra = [{"id": "warp1", "module": "warp"},
             {"id": "fx", "module": "displace", "params": {"push": "map_push", "amount": 1.0}}]
    wires = [{"from": ["warp1", "coordinates"], "to": ["fx", "picture"]},
             {"from": ["flow1", "flow"], "to": ["fx", "map"]}]
    with Rig(ctx, extra=extra, wires=wires, watch=("fx",), smoothing=0.1) as rig:
        rig.move(right=right, down=down, seconds=0.5)       # the Flow settles on the motion
        assert rig.host.graph.instances["fx"].error is None
        cols, rows = read_from(rig.read("picture", "fx").astype(np.float64))
    inside = np.s_[EDGE:-EDGE, EDGE:-EDGE]
    pushed = np.median((COLS - cols)[inside]), np.median((ROWS - rows)[inside])     # px right, px down
    assert pushed == pytest.approx((right * H, down * H), abs=0.2 * SPEED * H)      # Flow reads within a fifth


def test_a_still_source_pushes_nothing(ctx):  # noqa: F811
    extra = [{"id": "warp1", "module": "warp"},
             {"id": "fx", "module": "displace", "params": {"push": "map_push", "amount": 1.0}}]
    wires = [{"from": ["warp1", "coordinates"], "to": ["fx", "picture"]},
             {"from": ["flow1", "flow"], "to": ["fx", "map"]}]
    with Rig(ctx, extra=extra, wires=wires, watch=("fx",)) as rig:
        rig.move(seconds=0.5)
        cols, rows = read_from(rig.read("picture", "fx").astype(np.float64))
    np.testing.assert_allclose(cols, COLS, atol=0.05)
    np.testing.assert_allclose(rows, ROWS, atol=0.05)
