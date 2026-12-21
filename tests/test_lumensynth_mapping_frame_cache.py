"""A Mapping's frame keeps what doesn't change from frame to frame (#707), through the headless
Host seam.

MappingService checks its mapping field (mapping.normalize, a deep copy) and works out each
surface's unchanging uniforms only when the Host gives the field a new value, not every frame,
and a colour parameter's linear value is remembered. These tests hold it to that, and show that
every kind of real change still lands on the very next frame: each frame after a change must be
the frame a fresh Host draws from the same patch."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import graph  # noqa: E402
from lumensynth import mapping  # noqa: E402
from test_lumensynth_mapping import make_host  # noqa: E402
from test_lumensynth_mapping import mapped  # noqa: E402

SQUARE = [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with make_host(ctx, folder=str(tmp_path)) as h:
        h.load_patch(mapped({"surfaces": [mapping.surface("surface1")],
                             "masks": [{"id": "mask1", "points": SQUARE, "enabled": False}]}))
        h.set_time(0.0)
        h.run_frame()
        yield h


def fresh(ctx, patch, tmp_path):
    """The frame a new Host sends for `patch`."""
    with make_host(ctx, folder=str(tmp_path / "fresh")) as h:
        h.load_patch(patch)
        h.run_frame()
        return h.sent_frame("map1")


def test_the_mapping_is_checked_once_per_field_value_not_every_frame(host, monkeypatch):
    real, calls = mapping.normalize, []

    def frames():
        """How many times five frames check the mapping."""
        calls.clear()
        with monkeypatch.context() as m:
            m.setattr(mapping, "normalize", lambda raw: calls.append(raw) or real(raw))
            for _ in range(5):
                host.run_frame()
        return len(calls)

    assert frames() == 0                        # the field didn't change: checked when first drawn only
    host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "points": [[1, 0.1, 0.1]]}])
    assert frames() == 1                        # the new value: checked once, for every frame after it
    assert frames() == 0


@pytest.mark.parametrize("change", [
    "surface_edit", "mask_edit", "surface_opacity", "blend_param", "output_size", "edit_overlay", "undo", "canvas"])
def test_every_real_change_shows_on_the_next_frame(ctx, host, tmp_path, change):
    before = host.sent_frame("map1").copy()
    if change == "surface_edit":
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1",
                           "points": [[1, 0.3, 0.1], [3, 0.8, 0.9]]}])
    elif change == "mask_edit":
        host.apply_edits([{"op": "map_mask", "id": "map1", "mask": "mask1", "enabled": True}])
    elif change == "surface_opacity":
        assert host.apply_control_message("/lumensynth/map1/surface1_opacity", [0.5])
    elif change == "blend_param":                # soft edges first, so the blend curve shows
        host.apply_edits([{"op": "map_surface", "id": "map1", "surface": "surface1", "soft": [0.3, 0.3, 0.3, 0.3]}])
        host.run_frame()
        before = host.sent_frame("map1").copy()
        assert host.apply_control_message("/lumensynth/map1/blend_power", [4.0])
    elif change == "output_size":
        assert host.apply_control_message("/lumensynth/map1/width", [32])
    elif change == "edit_overlay":
        assert host.apply_control_message("/lumensynth/map1/edit", [1])
    elif change == "undo":
        host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "points": [[1, 0.3, 0.1]]}])
        host.run_frame()
        before = host.sent_frame("map1").copy()
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
    elif change == "canvas":
        assert host.apply_control_message("/lumensynth/canvas", [32, 48])
    host.set_time(1.0)                          # past a parameter's glide
    host.run_frame()
    after = host.sent_frame("map1")
    assert after.shape != before.shape or not np.array_equal(after, before), "the change didn't show"
    assert np.array_equal(after, fresh(ctx, host.patch(), tmp_path))


def test_a_colour_is_converted_once_and_still_follows_a_new_value():
    graph.srgb_to_linear.cache_clear()
    assert graph.srgb_to_linear("#ffffff") == pytest.approx((1.0, 1.0, 1.0))
    graph.srgb_to_linear("#ffffff")
    assert graph.srgb_to_linear.cache_info().hits == 1
    assert graph.srgb_to_linear("#000000") == (0.0, 0.0, 0.0)
    assert graph.srgb_to_linear("#808080") == pytest.approx((0.2158605,) * 3)
