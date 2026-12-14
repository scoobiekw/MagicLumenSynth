"""Soft edges, the blend curve, black level and the blend helper (#70, spec #64 stories 17-21),
through the headless Host seam.

A surface's `soft` is its left, right, top and bottom soft width as a share of its input region
(0-0.5). Across a soft width the picture is multiplied by the Mapping's blend curve: with `t` the
distance share (0 at the edge, 1 at the inner end of the soft width), power p, centre luminance L
and gamma g,

    f(t) = L·(2t)^p              for t < 0.5
           1 − (1 − L)·(2 − 2t)^p  otherwise,   then f^(1/g), per channel with g·g_r (g, b)

`black_level` lifts the output outside the soft zones. The blend helper sets several Mappings'
input regions and soft edges for a row or grid with an overlap. Expected numbers are the
formula's worked values and layouts worked by hand, not the module's own maths.

Pictures come from the test-only Flat module (a uniform grey of linear light). What a Mapping
sends is sRGB RGBA8: the tests decode it back to linear light. Sends go to a recording stand-in
for Spout and Syphon, as in test_lumensynth_mapping.py."""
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
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
OUT_W, OUT_H = 1000, 4          # a wide, short output: fine steps across the soft widths
FULL = [[0, 0], [1, 0], [1, 1], [0, 1]]
TOL = 0.01                      # linear light, after 8-bit sRGB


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


def patch(*maps, level=1.0):
    """A Flat grey (`level` of linear light) into Mappings map1, map2, ...: each (surfaces,
    params), at OUT_W x OUT_H."""
    instances = [{"id": "src1", "module": "flat", "params": {"level": level}}]
    wires = []
    for n, (surfaces, params) in enumerate(maps, 1):
        inst = {"id": f"map{n}", "module": "mapping",
                "params": {"sender": f"Map {n}", "width": OUT_W, "height": OUT_H, **params}}
        if surfaces is not None:
            inst["mapping"] = {"surfaces": [{"id": f"surface{i}", **s} for i, s in enumerate(surfaces, 1)]}
        instances.append(inst)
        wires.append({"from": ["src1", "picture"], "to": [f"map{n}", "picture1"]})
    return {"format": 1, "instances": instances, "wires": wires}


def one(soft=None, level=1.0, **params):
    """One Mapping, one surface over the whole output with these soft edges."""
    return patch(([{"soft": soft}] if soft is not None else None, params), level=level)


def linear(frame):
    """An sRGB RGBA8 frame's colour, decoded to linear light."""
    c = frame[..., :3].astype(float) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def at(frame, x, channel=0):
    """The linear light at frame-relative x (between pixel centres: interpolated), mid-height."""
    row = linear(frame)[frame.shape[0] // 2, :, channel]
    return float(np.interp(x * frame.shape[1] - 0.5, np.arange(frame.shape[1]), row))


def frame(host, p, instance="map1"):
    host.load_patch(p)
    host.run_frame()
    return host.sent_frame(instance)


# --- The soft-edge ramp and the blend curve

def test_with_the_defaults_the_ramp_is_linear_and_half_at_the_middle_of_the_soft_width(host):
    f = frame(host, one(soft=[0, 0.5, 0, 0]))           # right soft edge: x 0.5 .. 1
    assert at(f, 0.25) == pytest.approx(1.0, abs=TOL)   # outside the soft zone: untouched
    assert at(f, 0.75) == pytest.approx(0.5, abs=TOL)   # t = 0.5
    assert at(f, 0.625) == pytest.approx(0.75, abs=TOL)     # t = 0.75
    assert at(f, 0.875) == pytest.approx(0.25, abs=TOL)     # t = 0.25
    assert at(f, 0.999) < 0.02                          # at the edge: black


def test_each_side_ramps_from_its_own_edge(host):
    f = frame(host, one(soft=[0.2, 0, 0, 0]))           # left: x 0 .. 0.2
    assert at(f, 0.1) == pytest.approx(0.5, abs=TOL)
    assert at(f, 0.5) == pytest.approx(1.0, abs=TOL)
    host.load_patch(patch(([{"soft": [0, 0, 0.5, 0]}], {"height": 1000, "width": 4})))   # top, on a tall output
    host.run_frame()
    tall = linear(host.sent_frame("map1"))[:, 2, 0]
    assert float(np.interp(0.25 * 1000 - 0.5, np.arange(1000), tall)) == pytest.approx(0.5, abs=TOL)
    assert tall[-1] == pytest.approx(1.0, abs=TOL)


@pytest.mark.parametrize("params, x, expected", [
    ({"blend_power": 2}, 0.75, 0.5),                    # f(0.5) = L
    ({"blend_power": 2}, 0.875, 0.125),                 # t = 0.25: 0.5 · 0.5² = 0.125
    ({"blend_power": 2}, 0.625, 0.875),                 # t = 0.75: 1 − 0.5 · 0.5² = 0.875
    ({"blend_luminance": 0.3}, 0.75, 0.3),              # f(0.5) = L
    ({"blend_luminance": 0.3}, 0.875, 0.15),            # t = 0.25: 0.3 · 0.5 = 0.15
    ({"blend_luminance": 0.3}, 0.625, 0.65),            # t = 0.75: 1 − 0.7 · 0.5 = 0.65
    ({"blend_gamma": 2}, 0.75, 0.5 ** 0.5),             # f^(1/g): 0.7071
    ({"blend_gamma": 2}, 0.875, 0.25 ** 0.5),           # 0.5
])
def test_power_luminance_and_gamma_follow_the_formulas_worked_values(host, params, x, expected):
    f = frame(host, one(soft=[0, 0.5, 0, 0], **params))
    for channel in range(3):
        assert at(f, x, channel) == pytest.approx(expected, abs=TOL)


def test_a_channel_gamma_multiplies_the_gamma_for_that_channel_only(host):
    f = frame(host, one(soft=[0, 0.5, 0, 0], blend_gamma_r=2))
    assert at(f, 0.75, 0) == pytest.approx(0.5 ** 0.5, abs=TOL)     # red: g · g_r = 2
    assert at(f, 0.75, 1) == pytest.approx(0.5, abs=TOL)            # green, blue: as they were
    assert at(f, 0.75, 2) == pytest.approx(0.5, abs=TOL)
    f = frame(host, one(soft=[0, 0.5, 0, 0], blend_gamma=2, blend_gamma_b=2))
    assert at(f, 0.75, 2) == pytest.approx(0.5 ** 0.25, abs=TOL)    # 0.8409
    assert at(f, 0.75, 0) == pytest.approx(0.5 ** 0.5, abs=TOL)


def test_the_soft_edge_follows_the_content_through_the_pin_and_flips(host):
    # pinned onto the left half: the input region's right soft half lands at output x 0.25 .. 0.5
    pinned = one(soft=[0, 0.5, 0, 0])
    pinned["instances"][1]["mapping"]["surfaces"][0]["to"] = [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]
    f = frame(host, pinned)
    assert at(f, 0.375) == pytest.approx(0.5, abs=TOL)
    assert at(f, 0.125) == pytest.approx(1.0, abs=TOL)
    # flipped left to right: the input's right edge, and its soft edge, are on the output's left
    flipped = one(soft=[0, 0.5, 0, 0])
    flipped["instances"][1]["mapping"]["surfaces"][0]["flip"] = [True, False]
    f = frame(host, flipped)
    assert at(f, 0.25) == pytest.approx(0.5, abs=TOL)
    assert at(f, 0.75) == pytest.approx(1.0, abs=TOL)


# --- Two projectors over the same content

def test_two_mappings_with_opposite_soft_edges_sum_to_the_input_in_linear_light(host):
    # map1 shows input x 0 .. 0.6 with its right third soft, map2 x 0.4 .. 1 with its left third:
    # the overlap is input x 0.4 .. 0.6, and both ramps run across exactly that
    left = [{"from": [[0, 0], [0.6, 0], [0.6, 1], [0, 1]], "soft": [0, 1 / 3, 0, 0]}]
    right = [{"from": [[0.4, 0], [1, 0], [1, 1], [0.4, 1]], "soft": [1 / 3, 0, 0, 0]}]
    host.load_patch(patch((left, {}), (right, {}), level=0.6))
    host.run_frame()
    f1, f2 = host.sent_frame("map1"), host.sent_frame("map2")
    for x in np.linspace(0.41, 0.59, 10):              # input x: map1 shows it at x / 0.6, map2 at (x − 0.4) / 0.6
        a, b = at(f1, x / 0.6), at(f2, (x - 0.4) / 0.6)
        assert 0.0 < a < 0.6 and 0.0 < b < 0.6
        assert a + b == pytest.approx(0.6, abs=TOL)
    assert at(f1, 0.3 / 0.6) == pytest.approx(0.6, abs=TOL)        # outside the overlap: each alone
    assert at(f2, 0.7 / 0.6 - 0.4 / 0.6) == pytest.approx(0.6, abs=TOL)


# --- Black level

def test_black_level_lifts_only_outside_the_soft_zones(host):
    f = frame(host, one(soft=[0.1, 0.2, 0, 0], level=0.0, black_level=0.05))
    assert at(f, 0.5) == pytest.approx(0.05, abs=0.004)      # outside: lifted
    assert at(f, 0.15) == pytest.approx(0.05, abs=0.004)
    assert at(f, 0.05) == pytest.approx(0.0, abs=0.002)      # left soft zone: as it was
    assert at(f, 0.95) == pytest.approx(0.0, abs=0.002)      # right soft zone
    assert at(f, 0.85) == pytest.approx(0.0, abs=0.002)


def test_a_surface_drawn_over_a_soft_edge_is_lifted_as_it_shows(host):
    # surface2, opaque and without soft edges, covers surface1's right soft edge: what shows there
    # is no soft edge, so black level lifts it
    f = frame(host, patch(([{"soft": [0, 0.2, 0, 0]}, {}], {"black_level": 0.05}), level=0.0))
    assert at(f, 0.9) == pytest.approx(0.05, abs=0.004)


def test_a_masked_pixel_stays_black_with_black_level_on(host):
    # black level evens out the overlap's seams; a mask marks where no light may land, so it is after
    p = one(level=0.0, black_level=0.05)
    p["instances"][1]["mapping"] = {"surfaces": [{"id": "surface1"}],
                                    "masks": [{"id": "mask1", "points": [[0, 0], [0.5, 0], [0.5, 1], [0, 1]]}]}
    f = frame(host, p)
    assert at(f, 0.25) == 0 and (f[:, :400, 3] == 0).all()     # masked: no light at all
    assert at(f, 0.75) == pytest.approx(0.05, abs=0.004)        # unmasked: lifted


def test_black_level_off_is_the_default_and_blackout_still_sends_black(host):
    f = frame(host, one(soft=[0, 0.2, 0, 0], level=0.0))
    assert f[..., :3].max() == 0
    f = frame(host, one(soft=[0, 0.2, 0, 0], level=0.0, black_level=0.05, blackout=True))
    assert f[..., :3].max() == 0


# --- Soft edges as data

def test_soft_edges_default_to_none_and_are_kept_by_edits_and_patches(host):
    host.load_patch(one())
    assert host.mapping("map1")["mapping"]["surfaces"][0]["soft"] == [0, 0, 0, 0]
    host.apply_edits([{"op": "map_surface", "id": "map1", "surface": "surface1", "soft": [0, 0.15, 0, 0.1]}])
    saved = host.patch()
    host.apply_edits([{"op": "map_undo", "id": "map1"}])
    assert host.mapping("map1")["mapping"]["surfaces"][0]["soft"] == [0, 0, 0, 0]
    host.load_patch(saved)
    assert host.mapping("map1")["mapping"]["surfaces"][0]["soft"] == [0, 0.15, 0, 0.1]


@pytest.mark.parametrize("soft", [[0, 0.6, 0, 0], [0, -0.1, 0, 0], [0, 0, 0], "wide", [0, True, 0, 0]])
def test_a_soft_edge_is_a_share_from_0_to_one_half(host, soft):
    host.load_patch(one())
    with pytest.raises(ManifestError):
        host.apply_edits([{"op": "map_surface", "id": "map1", "surface": "surface1", "soft": soft}])
    assert host.mapping("map1")["mapping"]["surfaces"][0]["soft"] == [0, 0, 0, 0]


def test_a_mapping_file_keeps_the_soft_edges_and_the_blend_parameters(host):
    host.load_patch(one(soft=[0, 0.2, 0, 0], blend_power=2, blend_gamma_g=1.5, black_level=0.02))
    host.save_mapping("map1", "edge blend")
    host.load_patch(one())
    host.load_mapping("map1", "edge blend")
    assert host.mapping("map1")["mapping"]["surfaces"][0]["soft"] == [0, 0.2, 0, 0]
    values = next(i for i in host.patch()["instances"] if i["id"] == "map1")["params"]
    assert (values["blend_power"], values["blend_gamma_g"], values["black_level"]) == pytest.approx((2, 1.5, 0.02))


# --- The blend helper

W2 = 1 / 1.85           # two regions overlapping by 15 % of their own width: 2w − 0.15w = 1
STEP = 1 - W2           # where the second one starts


def regions(host, ids):
    return {i: (host.mapping(i)["mapping"]["surfaces"][0]["from"], host.mapping(i)["mapping"]["surfaces"][0]["soft"])
            for i in ids}


def test_the_helper_sets_a_row_of_two_with_the_default_overlap(host):
    host.load_patch(patch((None, {}), (None, {})))
    host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2"], "columns": 2, "rows": 1}])
    got = regions(host, ["map1", "map2"])
    assert np.allclose(got["map1"][0], [[0, 0], [W2, 0], [W2, 1], [0, 1]], atol=1e-6)
    assert got["map1"][1] == pytest.approx([0, 0.15, 0, 0])
    assert np.allclose(got["map2"][0], [[STEP, 0], [1, 0], [1, 1], [STEP, 1]], atol=1e-6)
    assert got["map2"][1] == pytest.approx([0.15, 0, 0, 0])
    # and what they send sums to the input across the overlap (input x STEP .. W2)
    host.run_frame()
    f1, f2 = host.sent_frame("map1"), host.sent_frame("map2")
    for x in np.linspace(STEP + 0.005, W2 - 0.005, 8):
        assert at(f1, x / W2) + at(f2, (x - STEP) / W2) == pytest.approx(1.0, abs=TOL)


def test_the_helper_sets_a_two_by_two_grid_in_reading_order(host):
    host.load_patch(patch(*[(None, {})] * 4))
    host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2", "map3", "map4"], "columns": 2, "rows": 2,
                       "overlap": 0.15}])
    got = regions(host, ["map1", "map2", "map3", "map4"])
    lo, hi = (0, W2), (STEP, 1)
    for iid, (xs, ys), soft in (("map1", (lo, lo), [0, 0.15, 0, 0.15]),     # top left
                                ("map2", (hi, lo), [0.15, 0, 0, 0.15]),     # top right
                                ("map3", (lo, hi), [0, 0.15, 0.15, 0]),     # bottom left
                                ("map4", (hi, hi), [0.15, 0, 0.15, 0])):    # bottom right
        (x0, x1), (y0, y1) = xs, ys
        assert np.allclose(got[iid][0], [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], atol=1e-6), iid
        assert got[iid][1] == pytest.approx(soft), iid


def test_the_helper_is_undone_per_mapping_and_checks_what_it_is_given(host):
    host.load_patch(patch((None, {}), (None, {})))
    host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2"], "columns": 2, "rows": 1, "overlap": 0.2}])
    host.apply_edits([{"op": "map_undo", "id": "map1"}])
    assert regions(host, ["map1"])["map1"] == (FULL, [0, 0, 0, 0])
    assert regions(host, ["map2"])["map2"][1] == pytest.approx([0.2, 0, 0, 0])
    for bad in ({"columns": 3, "rows": 1}, {"columns": 2, "rows": 1, "overlap": 0.6},
                {"columns": 0, "rows": 1}, {"ids": ["map1", "src1"]}):
        with pytest.raises(ManifestError):
            host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2"], "columns": 2, "rows": 1, **bad}])


# --- The blend helper in projector px, and its plan (#303). Sizes are a real rig's: 1920 x 1080
# projectors; the canvas is what the patch says.

def rig(n, canvas, size=(1920, 1080)):
    """n Mappings of `size` on a Flat grey, on a canvas of `canvas` px."""
    p = patch(*[(None, {"width": size[0], "height": size[1]})] * n)
    p["canvas"] = list(canvas)
    return p


def test_the_plan_finds_the_bundled_patchs_840_px_and_blending_at_it_keeps_pixels_square(host):
    host.load_patch(rig(2, (3000, 1080)))
    plan = host.blend_plan(["map1", "map2"], 2, 1, overlap_px=[300, 0])
    assert plan["overlap_fit"] == [840, 0]
    assert plan["parts"][0]["stretch"] == pytest.approx(1627.1 / 1920, abs=1e-3)   # 300 px here widens it
    host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2"], "columns": 2, "rows": 1, "overlap_px": [840, 0]}])
    got = regions(host, ["map1", "map2"])
    assert np.allclose(got["map1"][0], [[0, 0], [0.64, 0], [0.64, 1], [0, 1]], atol=1e-6)    # 1920 of 3000 px
    assert got["map1"][1] == pytest.approx([0, 0.4375, 0, 0])                               # 840 of 1920
    assert np.allclose(got["map2"][0], [[0.36, 0], [1, 0], [1, 1], [0.36, 1]], atol=1e-6)
    assert got["map2"][1] == pytest.approx([0.4375, 0, 0, 0])
    plan = host.blend_plan(["map1", "map2"], 2, 1, overlap_px=[840, 0])
    assert [p["stretch"] for p in plan["parts"]] == pytest.approx([1, 1])
    assert plan["canvas_fit"] == [3000, 1080] and plan["why"] is None


def test_the_plan_gives_the_canvas_that_is_square_at_an_overlap(host):
    host.load_patch(rig(2, (1920, 1080)))
    assert host.blend_plan(["map1", "map2"], 2, 1, overlap_px=[300, 0])["canvas_fit"] == [3540, 1080]
    host.load_patch(rig(4, (1920, 1080)))
    plan = host.blend_plan(["map1", "map2", "map3", "map4"], 2, 2, overlap_px=[300, 200])
    assert plan["canvas_fit"] == [3540, 1960]
    assert plan["overlap"] == pytest.approx([300 / 1920, 200 / 1080])


def test_the_plan_says_why_no_overlap_fits_a_canvas_too_wide_or_too_narrow(host):
    host.load_patch(rig(2, (4000, 1080)))                   # wider than 2 x 1920 px
    plan = host.blend_plan(["map1", "map2"], 2, 1, overlap_px=[0, 0])
    assert plan["overlap_fit"] is None and "wider" in plan["why"]
    host.load_patch(rig(2, (2400, 1080)))                   # 1920 px each would overlap 1440 px
    plan = host.blend_plan(["map1", "map2"], 2, 1, overlap_px=[0, 0])
    assert plan["overlap_fit"] is None and "more than half" in plan["why"]
    host.load_patch(rig(1, (1920, 1080)))
    assert host.blend_plan(["map1"], 1, 1)["why"]


def test_a_grid_of_different_sizes_takes_a_share_not_px_and_a_share_can_differ_across_and_down(host):
    p = rig(4, (1920, 1080))
    p["instances"][2]["params"]["width"] = 1280
    host.load_patch(p)
    with pytest.raises(ManifestError, match="a row or a column at a time"):
        host.apply_edits([{"op": "map_blend", "ids": ["map1", "map3", "map4", "map2"], "columns": 2, "rows": 2,
                           "overlap_px": [100, 100]}])
    assert "different sizes" in host.blend_plan(["map1", "map3", "map4", "map2"], 2, 2, overlap=0.1)["why"]
    host.apply_edits([{"op": "map_blend", "ids": ["map1", "map3", "map4", "map2"], "columns": 2, "rows": 2,
                       "overlap": [0.2, 0.1]}])
    assert regions(host, ["map1"])["map1"][1] == pytest.approx([0, 0.2, 0, 0.1])
    assert regions(host, ["map2"])["map2"][1] == pytest.approx([0.2, 0, 0.1, 0])
    with pytest.raises(ManifestError):
        host.apply_edits([{"op": "map_blend", "ids": ["map1", "map3"], "columns": 2, "rows": 1, "overlap_px": [1000, 0]}])


def test_a_single_row_or_column_plans_no_overlap_along_it(host):
    host.load_patch(rig(2, (3000, 1080)))
    plan = host.blend_plan(["map1", "map2"], 2, 1)              # the default share, across only
    assert plan["overlap_px"] == pytest.approx([0.15 * 1920, 0])
    assert plan["overlap_fit"] == [840, 0]


def test_the_helper_refuses_a_mapping_new_in_the_same_edit_and_ignores_the_unused_side(host):
    host.load_patch(rig(2, (3000, 1080)))
    with pytest.raises(ManifestError, match="no instance"):
        host.apply_edits([{"op": "add", "id": "map9", "module": "mapping"},
                          {"op": "map_blend", "ids": ["map1", "map9"], "columns": 2, "rows": 1}])
    host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2"], "columns": 2, "rows": 1, "overlap_px": [840, 5000]}])
    assert regions(host, ["map1"])["map1"][1] == pytest.approx([0, 0.4375, 0, 0])


# --- Unmatched projectors (#352): a row or column of Mappings of different sizes, each part of the
# canvas sized by its own Mapping (one canvas px per projector px at the fitted canvas), or by its
# footprint on the wall. Worked example from the issue: 1920 x 1080, 1920 x 1200 and 1280 x 800
# projectors overlapping 160 px span 1920 + 1920 + 1280 - 2 x 160 = 4800 x 1200 px; centred
# down, the 1080 px one sits 60 px from the top, the 800 px one 200 px.

MIXED = [(1920, 1080), (1920, 1200), (1280, 800)]


def mixed(canvas, sizes=MIXED):
    p = patch(*[(None, {"width": w, "height": h}) for w, h in sizes])
    p["canvas"] = list(canvas)
    return p


def test_unmatched_projectors_in_a_row_each_get_a_part_sized_by_their_own_px(host):
    host.load_patch(mixed((4800, 1200)))
    ids = ["map1", "map2", "map3"]
    plan = host.blend_plan(ids, 3, 1, overlap_px=[160, 0])
    assert plan["canvas_fit"] == [4800, 1200] and plan["why"] is None and plan["unmatched"]
    assert [p["stretch"] for p in plan["parts"]] == pytest.approx([1, 1, 1])
    host.apply_edits([{"op": "map_blend", "ids": ids, "columns": 3, "rows": 1, "overlap_px": [160, 0]}])
    got = regions(host, ids)
    for iid, (x0, y0, x1, y1), soft in (("map1", (0, 60, 1920, 1140), [0, 160 / 1920, 0, 0]),
                                        ("map2", (1760, 0, 3680, 1200), [160 / 1920, 160 / 1920, 0, 0]),
                                        ("map3", (3520, 200, 4800, 1000), [160 / 1280, 0, 0, 0])):
        x0, x1, y0, y1 = x0 / 4800, x1 / 4800, y0 / 1200, y1 / 1200
        assert np.allclose(got[iid][0], [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], atol=1e-6), iid
        assert got[iid][1] == pytest.approx(soft), iid


def test_the_plan_fits_the_overlap_or_the_canvas_for_unmatched_projectors(host):
    host.load_patch(mixed((4600, 1200)))
    plan = host.blend_plan(["map1", "map2", "map3"], 3, 1, overlap_px=[160, 0])
    assert [p["stretch"] for p in plan["parts"]] == pytest.approx([4600 / 4800] * 3)    # all alike: one canvas
    assert plan["overlap_fit"] == [260, 0] and plan["canvas_fit"] == [4800, 1200]
    plan = host.blend_plan(["map1", "map2", "map3"], 3, 1)          # the default: 15 % of the narrowest
    assert plan["overlap_px"] == pytest.approx([0.15 * 1280, 0])


def test_align_puts_unmatched_projectors_at_the_top_or_bottom(host):
    host.load_patch(mixed((4800, 1200)))
    top = host.blend_plan(["map1", "map2", "map3"], 3, 1, overlap_px=[160, 0], align="start")
    assert top["parts"][2]["region"][1] == 0 and top["parts"][2]["region"][3] == pytest.approx(800 / 1200)
    end = host.blend_plan(["map1", "map2", "map3"], 3, 1, overlap_px=[160, 0], align="end")
    assert end["parts"][0]["region"][3] == pytest.approx(1)
    with pytest.raises(ValueError):
        host.blend_plan(["map1", "map2", "map3"], 3, 1, align="sideways")


def test_a_column_of_unmatched_projectors_overlaps_down(host):
    host.load_patch(mixed((1920, 2160), sizes=[(1920, 1080), (1280, 1200)]))
    plan = host.blend_plan(["map1", "map2"], 1, 2, overlap_px=[0, 120])
    assert plan["canvas_fit"] == [1920, 2160] and plan["parts"][1]["stretch"] == pytest.approx(1)
    (x0, y0, x1, y1) = plan["parts"][1]["region"]
    assert (x0, x1) == pytest.approx((320 / 1920, 1600 / 1920)) and (y0, y1) == pytest.approx((960 / 2160, 1))
    host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2"], "columns": 1, "rows": 2, "overlap_px": [0, 120]}])
    assert regions(host, ["map2"])["map2"][1] == pytest.approx([0, 0, 120 / 1200, 0])


def test_footprints_size_each_part_by_its_picture_on_the_wall(host):
    # three 1920 x 1080 outputs (a wall controller's) on projectors throwing 300, 240 and 300 cm wide
    host.load_patch(mixed((4000, 1080), sizes=[(1920, 1080)] * 3))
    feet = [[300, 168.75], [240, 135], [300, 168.75]]
    plan = host.blend_plan(["map1", "map2", "map3"], 3, 1, overlap_px=[30, 0], footprints=feet)
    assert plan["unmatched"] and plan["overlap_px"] == [30, 0]
    widths = [p["region"][2] - p["region"][0] for p in plan["parts"]]
    assert widths == pytest.approx([300 / 780, 240 / 780, 300 / 780])     # 300 + 240 + 300 - 2 x 30 cm
    assert plan["canvas_fit"] == [round(780 * 1920 / 240), round(168.75 * 1920 / 240)]   # the densest at 1:1
    host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2", "map3"], "columns": 3, "rows": 1,
                       "overlap_px": [30, 0], "footprints": feet}])
    assert regions(host, ["map2"])["map2"][1] == pytest.approx([30 / 240, 30 / 240, 0, 0])
    for bad in ([[300, 169]] * 2, [[300, 0]] * 3, "300x169"):
        with pytest.raises(ManifestError):
            host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2", "map3"], "columns": 3, "rows": 1,
                               "footprints": bad}])


def test_an_unmatched_overlap_past_half_the_narrowest_projector_is_refused(host):
    host.load_patch(mixed((4800, 1200)))
    with pytest.raises(ManifestError, match="more than half"):
        host.apply_edits([{"op": "map_blend", "ids": ["map1", "map2", "map3"], "columns": 3, "rows": 1,
                           "overlap_px": [700, 0]}])
