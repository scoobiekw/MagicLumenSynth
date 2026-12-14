"""Output masks (scoobiekw/MagicLumenSynth#71, spec #64 stories 22-24), through the headless
Host seam.

A Mapping's `mapping.masks` are shapes in its output space, after the warp: each blacks out its
inside (or, inverted, keeps only its inside), with a feather and an on/off, and bezier handles
that round its edges. They are drawn into a coverage texture only when they change and multiply
the whole output after the surfaces, so moving a surface never moves a mask.

Expected values are the spec's and these worked examples': a feather is the ramp's full width,
centred on the mask's edge, as a share of the output's width, linear in light (0 masked at
-width/2, 0.5 on the edge, untouched at +width/2); a cubic edge from (0.25, 0.25) through handles
(0.25, 0.05) and (0.75, 0.05) to (0.75, 0.25) is at y = 0.1 in its middle. Pictures come from
the test-only Swatch (a flat colour) and Markers modules; sends go to a recording stand-in."""
import math
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping import mapped  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 64, 64
WHITE = ("swatch", {"r": 1.0, "g": 1.0, "b": 1.0})
SQUARE = [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as h:
        yield h


def masked(*masks, inputs=(WHITE,), **params):
    """White (or `inputs`) through map1 with these masks (ids mask1, mask2, ... unless given)."""
    return mapped({"surfaces": [mapping.surface("surface1")],
                   "masks": [{"id": f"mask{n}", **m} for n, m in enumerate(masks, 1)]}, inputs=inputs, **params)


def light(host):
    """The sent frame's red as linear light shown over black (a projector window's), (H, W),
    top row first: the frame is sRGB with straight alpha, so a mask's coverage is in its alpha."""
    host.run_frame()
    frame = host.sent_frame("map1") / 255.0
    v = frame[..., 0]
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4) * frame[..., 3]


def at(frame, x, y):
    """The pixel under frame-relative (x, y), +y down."""
    h, w = frame.shape
    return frame[min(int(y * h), h - 1), min(int(x * w), w - 1)]


# --- What a mask does

def test_a_mask_blacks_out_its_inside(host):
    host.load_patch(masked({"points": SQUARE}))
    frame = light(host)
    assert at(frame, 0.5, 0.5) == 0 and at(frame, 0.3, 0.7) == 0
    assert at(frame, 0.1, 0.1) == pytest.approx(1) and at(frame, 0.9, 0.5) == pytest.approx(1)
    assert (host.sent_frame("map1")[16:48, 16:48, 3] == 0).all()       # black, as blackout is


def test_an_inverted_mask_keeps_only_its_inside(host):
    host.load_patch(masked({"points": SQUARE, "invert": True}))
    frame = light(host)
    assert at(frame, 0.5, 0.5) == pytest.approx(1)
    assert at(frame, 0.1, 0.1) == 0 and at(frame, 0.9, 0.5) == 0


def test_a_disabled_mask_does_nothing(host):
    host.load_patch(masked({"points": SQUARE, "enabled": False}, {"points": SQUARE, "invert": True, "enabled": False}))
    assert np.allclose(light(host), 1)


def test_masks_multiply(host):
    left = [[-1, -1], [0.5, -1], [0.5, 2], [-1, 2]]
    host.load_patch(masked({"points": left}, {"points": SQUARE, "invert": True}))
    frame = light(host)
    assert at(frame, 0.3, 0.5) == 0             # inside the first
    assert at(frame, 0.7, 0.1) == 0             # outside the second, which keeps only its inside
    assert at(frame, 0.7, 0.5) == pytest.approx(1)


def test_feather_ramps_linearly_over_its_width_centred_on_the_edge(host):
    # the mask's only edge in the frame is x = 0.5 (32 px); 0.25 of 64 px is a 16 px ramp
    host.load_patch(masked({"points": [[-1, -1], [0.5, -1], [0.5, 2], [-1, 2]], "feather": 0.25}))
    row = light(host)[H // 2]
    for col in range(W):
        d = col + 0.5 - 32                      # px from the edge, + outside
        assert row[col] == pytest.approx(min(max(0.5 + d / 16, 0), 1), abs=0.01), col
    assert row[31:33].mean() == pytest.approx(0.5, abs=0.01)


def test_bezier_handles_round_an_edge(host):
    # the top edge's handles pull it up: its middle is at y = 0.1 instead of 0.25
    handles = [[[0.25, 0.25], [0.25, 0.05]], [[0.75, 0.05], [0.75, 0.25]], None, None]
    host.load_patch(masked({"points": SQUARE}))
    straight = light(host)
    host.apply_edits([{"op": "map_mask", "id": "map1", "mask": "mask1", "handles": handles}])
    rounded = light(host)
    assert at(straight, 0.5, 0.15) == pytest.approx(1) and at(rounded, 0.5, 0.15) == 0
    assert at(rounded, 0.5, 0.05) == pytest.approx(1)
    column = rounded[:, W // 2]                 # the edge crosses x = 0.5 at y = 0.1 (6.4 px)
    assert column[5] == pytest.approx(1) and column[7] == 0
    assert at(rounded, 0.26, 0.15) == pytest.approx(1)      # near its ends the curve is by its points
    assert at(rounded, 0.5, 0.8) == pytest.approx(1)        # the other edges stay straight
    assert at(rounded, 0.5, 0.7) == 0


def test_masks_stay_put_when_surfaces_move(host):
    host.load_patch(masked({"points": [[0.5, 0.25], [0.875, 0.25], [0.875, 0.75], [0.5, 0.75]]}))
    before = light(host)
    host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1",
                       "points": [[1, 0.25, 0], [4, 0.25, 1]]}])            # the surface's left edge moves right
    after = light(host)
    dark = before[:, 32:56] == 0
    assert dark[16:48].all() and (after[16:48, 32:56] == 0).all()
    assert at(after, 0.1, 0.5) == 0 and at(after, 0.3, 0.5) == pytest.approx(1)   # the surface did move
    assert at(after, 0.95, 0.5) == pytest.approx(1) and at(after, 0.7, 0.1) == pytest.approx(1)


def test_blackout_still_sends_black_with_an_inverted_mask(host):
    host.load_patch(masked({"points": SQUARE, "invert": True}, blackout=True))
    assert (light(host) == 0).all()


# --- Coverage is drawn only when the masks change

def test_mask_coverage_is_not_recomputed_on_frames_where_masks_did_not_change(host):
    host.load_patch(masked({"points": SQUARE}))
    service = host.service("map1", "mapping")
    host.run_frame()
    drawn = service.coverage_draws
    assert drawn == 1
    for _ in range(3):
        host.run_frame()
    host.apply_edits([{"op": "map_points", "id": "map1", "surface": "surface1", "points": [[1, 0.1, 0.1]]}])
    host.run_frame()
    assert service.coverage_draws == drawn                     # frames, and a surface moved: not drawn
    host.apply_edits([{"op": "map_points", "id": "map1", "mask": "mask1", "points": [[1, 0.2, 0.2]]}])
    host.run_frame()
    host.run_frame()
    assert service.coverage_draws == drawn + 1                 # a mask moved: drawn once
    assert host.apply_control_message("/lumensynth/map1/width", [32])
    host.run_frame()
    assert service.coverage_draws == drawn + 2                 # a new output size: drawn again


def test_no_enabled_mask_draws_no_coverage(host):
    host.load_patch(masked({"points": SQUARE, "enabled": False}))
    host.run_frame()
    assert host.service("map1", "mapping").coverage_draws == 0


# --- Editing masks: in place, one undo step a drag

def test_mask_edits_apply_in_place_and_name_masks(host):
    host.load_patch(mapped())
    host.run_frame()
    compiles = host.status()["compiles"]
    host.apply_edits([{"op": "map_add", "id": "map1", "mask": {"points": SQUARE}}])
    host.apply_edits([{"op": "map_add", "id": "map1", "mask": {}}])            # a default square
    host.apply_edits([{"op": "map_add", "id": "map1", "copy": "mask1"}])
    masks = host.mapping("map1")["mapping"]["masks"]
    assert [(m["id"], m["name"]) for m in masks] == [("mask1", "Mask 1"), ("mask2", "Mask 2"), ("mask3", "Mask 1 copy")]
    assert masks[0] == {"id": "mask1", "name": "Mask 1", "points": SQUARE, "handles": None,
                        "feather": 0.0, "invert": False, "enabled": True}
    assert len(masks[1]["points"]) >= 3
    host.apply_edits([{"op": "map_mask", "id": "map1", "mask": "mask1", "name": "Door", "feather": 0.02,
                       "invert": True, "enabled": False}])
    host.apply_edits([{"op": "map_order", "id": "map1", "masks": ["mask3", "mask1", "mask2"]}])
    host.apply_edits([{"op": "map_remove", "id": "map1", "mask": "mask2"}])
    host.run_frame()
    assert host.status()["compiles"] == compiles
    masks = host.mapping("map1")["mapping"]["masks"]
    assert [m["id"] for m in masks] == ["mask3", "mask1"]
    assert {k: masks[1][k] for k in ("name", "feather", "invert", "enabled")} == {
        "name": "Door", "feather": 0.02, "invert": True, "enabled": False}
    assert host.mapping("map1")["mapping"]["surfaces"][0]["id"] == "surface1"     # surfaces untouched


def test_moving_a_mask_point_carries_its_handles_and_handles_move_alone(host):
    handles = [[[0.25, 0.25], [0.25, 0.05]], None, None, None]
    host.load_patch(masked({"points": SQUARE, "handles": handles}))
    host.apply_edits([{"op": "map_points", "id": "map1", "mask": "mask1", "points": [[1, 0.2, 0.3]]}])
    mask = host.mapping("map1")["mapping"]["masks"][0]
    assert mask["points"][0] == [0.2, 0.3]
    assert mask["handles"][0] == [[0.2, 0.3], [pytest.approx(0.2), pytest.approx(0.1)]]
    host.apply_edits([{"op": "map_points", "id": "map1", "mask": "mask1", "which": "out", "points": [[1, 0.1, 0.1]]},
                      {"op": "map_points", "id": "map1", "mask": "mask1", "which": "in", "points": [[2, 0.7, 0.1]]}])
    mask = host.mapping("map1")["mapping"]["masks"][0]
    assert mask["points"][:2] == [[0.2, 0.3], SQUARE[1]]
    assert mask["handles"][0] == [[0.2, 0.3], [0.1, 0.1]]
    assert mask["handles"][1] == [[0.7, 0.1], SQUARE[1]]    # a point without handles gets them, the other at itself


def test_a_mask_drag_undoes_in_one_step(host):
    host.load_patch(masked({"points": SQUARE}))
    start = host.mapping("map1")["mapping"]
    host.apply_edits([{"op": "map_gesture", "id": "map1", "gesture": "start"}])
    for x in (0.2, 0.15, 0.1):
        host.apply_edits([{"op": "map_points", "id": "map1", "mask": "mask1", "points": [[1, x, x]]}])
    host.apply_edits([{"op": "map_gesture", "id": "map1", "gesture": "end"}])
    host.apply_edits([{"op": "map_undo", "id": "map1"}])
    assert host.mapping("map1")["mapping"] == start


def test_arrow_nudges_move_mask_points_by_output_pixels(host):
    host.load_patch(masked({"points": SQUARE}, width=200, height=100))
    host.apply_edits([{"op": "map_transform", "id": "map1", "which": "to",
                       "points": [["mask1", 1], ["mask1", 2], ["surface1", 1]], "move": [10, 5]}])
    m = host.mapping("map1")["mapping"]
    assert m["masks"][0]["points"][:2] == [[pytest.approx(0.3), pytest.approx(0.3)], [pytest.approx(0.8), pytest.approx(0.3)]]
    assert m["masks"][0]["points"][2:] == SQUARE[2:]
    assert m["surfaces"][0]["to"][0] == [pytest.approx(0.05), pytest.approx(0.05)]


@pytest.mark.parametrize("edit", [
    {"op": "map_points", "id": "map1", "mask": "mask9", "points": [[1, 0, 0]]},
    {"op": "map_points", "id": "map1", "mask": "mask1", "points": [[5, 0, 0]]},
    {"op": "map_points", "id": "map1", "mask": "mask1", "which": "to", "points": [[1, 0, 0]]},
    {"op": "map_mask", "id": "map1", "mask": "mask1", "points": [[0, 0], [1, 1]]},
    {"op": "map_mask", "id": "map1", "mask": "mask1", "feather": -0.1},
    {"op": "map_mask", "id": "map1", "mask": "mask1", "invert": "yes"},
    {"op": "map_mask", "id": "map1", "mask": "mask1", "handles": [None]},
    {"op": "map_mask", "id": "map1", "mask": "mask1", "handles": [[[0, 0]], None, None, None]},
    {"op": "map_order", "id": "map1", "masks": ["mask1"]},
    {"op": "map_add", "id": "map1", "mask": {"points": [[0, 0]]}},
    {"op": "map", "id": "map1", "mapping": {"surfaces": [{"id": "surface1"}], "masks": [{"id": "surface1", "points": SQUARE}]}},
])
def test_a_bad_mask_edit_changes_nothing(host, edit):
    host.load_patch(masked({"points": SQUARE}, {"points": SQUARE}))
    before = host.patch()
    with pytest.raises(ValueError):
        host.apply_edits([edit])
    assert host.patch() == before


def test_a_mask_without_its_optional_fields_gets_their_defaults():
    m = mapping.normalize({"surfaces": [], "masks": [{"id": "mask1", "points": SQUARE}]})
    assert m["masks"] == [{"id": "mask1", "name": "Mask 1", "points": SQUARE, "handles": None,
                           "feather": 0.0, "invert": False, "enabled": True}]


# --- OSC, with feedback

def test_osc_sets_a_mask_point_and_enables_and_disables_it_with_feedback(host):
    host.load_patch(masked({"points": SQUARE}))
    controls = dict(host.controls())
    assert controls["/lumensynth/map1/mask/mask1/point/3"] == [0.75, 0.75]
    assert controls["/lumensynth/map1/mask/mask1/enabled"] == [1]
    assert host.apply_control_message("/lumensynth/map1/mask/mask1/point/2", [0.9, 0.1])
    assert host.apply_control_message("/lumensynth/map1/mask/mask1/enabled", [0])
    mask = host.mapping("map1")["mapping"]["masks"][0]
    assert mask["points"][1] == [0.9, 0.1] and mask["enabled"] is False
    controls = dict(host.controls())
    assert controls["/lumensynth/map1/mask/mask1/point/2"] == [0.9, 0.1]
    assert controls["/lumensynth/map1/mask/mask1/enabled"] == [0]
    assert np.allclose(light(host), 1)
    assert host.apply_control_message("/lumensynth/map1/mask/mask1/enabled", [1.0])
    assert at(light(host), 0.5, 0.5) == 0
    assert not host.apply_control_message("/lumensynth/map1/mask/mask1/point/5", [0, 0])
    assert not host.apply_control_message("/lumensynth/map1/mask/nowhere/point/1", [0, 0])
    assert not host.apply_control_message("/lumensynth/map1/mask/mask1/enabled", ["on"])


# --- Kept: patches, mapping files, the page's state

def test_masks_reopen_with_the_patch_and_travel_in_mapping_files(ctx, tmp_path):
    handles = [[[0.25, 0.25], [0.25, 0.05]], None, None, None]
    patch = masked({"name": "Door", "points": SQUARE, "handles": handles, "feather": 0.05, "invert": True})
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as host:
        host.load_patch(patch)
        saved = host.patch()
        frame = light(host)
        host.save_mapping("map1", "Venue")
        kept = host.mapping("map1")["mapping"]["masks"]
    assert kept[0]["name"] == "Door" and kept[0]["handles"] == handles
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as host:
        host.load_patch(saved)
        assert host.patch() == saved
        assert (light(host) == frame).all()
        host.load_patch(mapped(inputs=(WHITE,)))
        host.load_mapping("map1", "Venue")
        assert host.mapping("map1")["mapping"]["masks"] == kept


def test_a_mask_of_many_rounded_points_stays_within_a_textures_guaranteed_width():
    n = mapping.MASK_POINTS
    points = [[0.5 + 0.4 * math.cos(2 * math.pi * i / n), 0.5 + 0.4 * math.sin(2 * math.pi * i / n)] for i in range(n)]
    m = mapping.normalize({"surfaces": [], "masks": [{"id": "mask1", "points": points,
                                                      "handles": [[[x - 0.01, y], [x + 0.01, y]] for x, y in points]}]})["masks"][0]
    assert len(mapping.outline(m)) <= 1024


def test_masks_cover_the_test_card_too(host):
    # the card shows what the projector will: the masked part stays dark, the rest shows the card
    host.load_patch(masked({"points": SQUARE}, test_card=True))
    host.run_frame()
    frame = host.sent_frame("map1")
    assert (frame[17:47, 17:47, 3] == 0).all()                  # inside the mask: black
    assert frame[:12, :, 3].min() == 255                         # outside it: the card, opaque
    host.load_patch(masked({"points": SQUARE, "invert": True}, test_card=True))
    host.run_frame()
    frame = host.sent_frame("map1")
    assert frame[17:47, 17:47, 3].min() == 255 and (frame[:12, :, 3] == 0).all()
