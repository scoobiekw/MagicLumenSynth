"""The blend check (#304): a Mapping's `blend_check` (off, white, grey, black) draws a flat colour
in place of each surface's picture, still through its soft edges, opacity and the masks, with
black level on top, so the overlap shows on the wall without content in the way. White is
linear 1, grey linear 0.18, black 0. Through the headless Host seam, with the soft-edge tests'
helpers (test_lumensynth_mapping_blend.py): expected values are the blend curve's worked values."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping_blend import TEST_MODULES  # noqa: E402
from test_lumensynth_mapping_blend import TOL  # noqa: E402
from test_lumensynth_mapping_blend import at  # noqa: E402
from test_lumensynth_mapping_blend import frame  # noqa: E402
from test_lumensynth_mapping_blend import one  # noqa: E402
from test_lumensynth_mapping_blend import patch  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as h:
        yield h


def unwired(**params):
    """One Mapping with nothing wired into it, a right soft edge over x 0.5 .. 1."""
    p = one(soft=[0, 0.5, 0, 0], **params)
    p["wires"] = []
    return p


def test_white_on_a_black_picture_or_no_wire_ramps_as_the_blend_curve_says(host):
    for p in (one(soft=[0, 0.5, 0, 0], level=0.0, blend_check="white"), unwired(blend_check="white")):
        f = frame(host, p)
        assert at(f, 0.25) == pytest.approx(1.0, abs=TOL)      # outside the soft edge: white
        assert at(f, 0.75) == pytest.approx(0.5, abs=TOL)      # the middle of the soft width
        assert at(f, 0.625) == pytest.approx(0.75, abs=TOL)


def test_off_is_the_default_and_an_unwired_mapping_then_sends_black(host):
    f = frame(host, unwired())
    assert f[..., :3].max() == 0


@pytest.mark.parametrize("check, level", [("white", 1.0), ("gray", 0.18)])
def test_two_mappings_with_opposite_soft_edges_sum_to_the_check_colour(host, check, level):
    left = [{"from": [[0, 0], [0.6, 0], [0.6, 1], [0, 1]], "soft": [0, 1 / 3, 0, 0]}]
    right = [{"from": [[0.4, 0], [1, 0], [1, 1], [0.4, 1]], "soft": [1 / 3, 0, 0, 0]}]
    host.load_patch(patch((left, {"blend_check": check}), (right, {"blend_check": check}), level=0.7))
    host.run_frame()
    f1, f2 = host.sent_frame("map1"), host.sent_frame("map2")
    for x in np.linspace(0.41, 0.59, 8):
        assert at(f1, x / 0.6) + at(f2, (x - 0.4) / 0.6) == pytest.approx(level, abs=TOL)


def test_black_shows_only_black_level_outside_the_soft_edges(host):
    f = frame(host, one(soft=[0, 0.5, 0, 0], level=0.8, blend_check="black", black_level=0.05))
    assert at(f, 0.25) == pytest.approx(0.05, abs=0.004)
    assert at(f, 0.75) == pytest.approx(0.0, abs=0.002)


def test_masks_still_cut_it_and_the_test_card_and_blackout_still_win(host):
    p = one(blend_check="white")
    p["instances"][1]["mapping"] = {"surfaces": [{"id": "surface1"}],
                                    "masks": [{"id": "mask1", "points": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}]}
    f = frame(host, p)
    assert at(f, 0.25) == 0 and at(f, 0.75) == pytest.approx(1.0, abs=TOL)
    card = frame(host, one(test_card=True))
    assert (frame(host, one(test_card=True, blend_check="white")) == card).all()
    assert frame(host, one(blend_check="white", blackout=True))[..., :3].max() == 0
