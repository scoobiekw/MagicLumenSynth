"""Blend maps (#365, stage 2 of #309): a weight per output pixel for overlaps soft edges can't
describe, from a scan set (Raskar et al.: each projector's distance to the edge of its part, over
the sum of every projector's at that camera point), drawn through the Mapping's blend curve.
The weights are checked on rendered stand-ins (scan_world.py), the drawing through the headless
Host with a Flat grey, as test_lumensynth_mapping_blend.py checks soft edges."""
import os
import sys

import cv2
import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402
from scan_world import Device  # noqa: E402
from scan_world import Wall  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import mapping  # noqa: E402
from lumensynth import regions  # noqa: E402
from lumensynth import scan  # noqa: E402
from lumensynth import scanner  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping_blend import at  # noqa: E402
from test_lumensynth_mapping_blend import linear  # noqa: E402
from test_lumensynth_mapping_blend import one  # noqa: E402
from test_lumensynth_mapping_blend import patch  # noqa: E402
from test_lumensynth_scan_across import CAMERA  # noqa: E402
from test_lumensynth_scan_across import target  # noqa: E402
from test_lumensynth_scan_across import tiles_wall  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
FULL = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
TOL = 0.01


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


def sample(weights, corr):
    """A blend map's weight at each camera pixel's projector pixel (bilinear, as the GPU samples it)."""
    rows, cols = weights.shape
    w, h = corr.size
    x = np.clip((corr.xy[..., 0] + 0.5) / w * cols - 0.5, 0, cols - 1)
    y = np.clip((corr.xy[..., 1] + 0.5) / h * rows - 0.5, 0, rows - 1)
    x0, y0 = np.minimum(x.astype(int), cols - 2), np.minimum(y.astype(int), rows - 2)
    fx, fy = x - x0, y - y0
    return ((weights[y0, x0] * (1 - fx) + weights[y0, x0 + 1] * fx) * (1 - fy)
            + (weights[y0 + 1, x0] * (1 - fx) + weights[y0 + 1, x0 + 1] * fx) * fy)


def sums(wall, keys=None):
    """Blend maps for every projector of `wall` showing its whole output, and the sum of the
    weights at each camera pixel two or more light, kept 8 camera px inside each one's part."""
    n = len(wall.projectors)
    keys = keys or [f"p{i}" for i in range(n)]
    corrs = {k: wall.correspondence(i) for i, k in enumerate(keys)}
    maps = scan.blend_weights(corrs, {k: [FULL] for k in keys}, {k: k for k in keys},
                              {k: wall.projectors[i].size for i, k in enumerate(keys)})
    inner = [cv2.erode(c.valid.astype(np.uint8), np.ones((17, 17), np.uint8)) > 0 for c in corrs.values()]
    count = np.sum(inner, axis=0)
    total = np.sum([np.where(c.valid, sample(maps[k], c), 0.0) for k, c in corrs.items()], axis=0)
    return maps, total[count >= 2], count


def test_a_curved_overlap_between_two_projectors_sums_to_one():
    wall = Wall([Device((1024, 768), 1150, (-0.6, 0.05, 0.1), yaw=6), Device((1280, 800), 1400, (0.6, -0.05, -0.2), yaw=-7, pitch=4)],
                CAMERA, bow=0.25)
    maps, total, count = sums(wall)
    assert (count >= 2).mean() > 0.03                          # a real overlap, curved on the camera
    assert np.abs(total - 1).max() < 0.03 and np.abs(total - 1).mean() < 0.005
    for w in maps.values():                                    # each fades across it, and is whole elsewhere
        assert w.min() < 0.05 and (w == 1).mean() > 0.2


def test_three_projectors_over_one_region_sum_to_one():
    wall = Wall([Device((1024, 768), 1100, (x, y, 0)) for x, y in ((-0.5, -0.3), (0.5, -0.3), (0.0, 0.35))], CAMERA)
    maps, total, count = sums(wall)
    assert (count >= 3).mean() > 0.02                          # all three over one region
    assert np.abs(total - 1).max() < 0.03 and np.abs(total - 1).mean() < 0.005


def test_across_uses_soft_edges_for_a_row_and_blend_maps_where_they_cant_describe_it():
    row = Wall([Device((1024, 768), 1150, (x, 0, 0)) for x in (-0.75, 0.75)], CAMERA)
    corrs = {"a": row.correspondence(0), "b": row.correspondence(1)}
    plan = scan.across(corrs, target(row, -1.5, 1.5), 4, 4)
    assert plan["blend"] == "soft" and plan["overlaps"] == [["a", "b"]]
    assert plan["surfaces"]["a"]["soft"][1] > 0
    forced = scan.across(corrs, target(row, -1.5, 1.5), 4, 4, blend="map")
    assert forced["blend"] == "map" and all(s["soft"] == [0, 0, 0, 0] for s in forced["surfaces"].values())
    tri = Wall([Device((1024, 768), 1100, (x, y, 0)) for x, y in ((-0.5, -0.3), (0.5, -0.3), (0.0, 0.35))], CAMERA)
    corrs = {k: tri.correspondence(i) for i, k in enumerate("abc")}
    plan = scan.across(corrs, target(tri, -1.0, 1.0, -0.5, 0.6), 4, 4)
    assert plan["blend"] == "map" and len(plan["overlaps"]) == 3
    assert all(s["soft"] == [0, 0, 0, 0] for s in plan["surfaces"].values())
    assert scan.across(corrs, target(tri, -1.0, 1.0, -0.5, 0.6), 4, 4, blend="soft")["blend"] == "soft"
    with pytest.raises(scan.ScanError):
        scan.across(corrs, target(tri, -1.0, 1.0), 4, 4, blend="some")


def test_a_blend_map_field_round_trips_and_the_page_is_sent_its_size_only():
    w = np.linspace(0, 1, 300, dtype=np.float32)[None, :].repeat(20, axis=0)
    field = mapping.blend_map_field(w)
    assert field["size"] == [300, 20]
    assert mapping.blend_map_weights(field) == pytest.approx(w, abs=1 / 65535)
    m = mapping.normalize({"surfaces": [], mapping.BLEND_MAP: field})
    assert m[mapping.BLEND_MAP] == field                       # kept as it is
    assert mapping.for_page(m)[mapping.BLEND_MAP] == {"size": [300, 20]}
    for bad in ({"size": [300, 20]}, {"size": [0, 20], "png": field["png"]}, {"size": [2000, 20], "png": ""}, "png"):
        with pytest.raises(mapping.MappingError):
            mapping.normalize({"surfaces": [], mapping.BLEND_MAP: bad})
    with pytest.raises(mapping.MappingError):
        mapping.blend_map_weights({"size": [301, 20], "png": field["png"]})
    with pytest.raises(mapping.MappingError):
        mapping.blend_map_weights({"size": [300, 20], "png": "not base64!"})


# --- Drawn through the Host

def with_map(p, weights, instance="map1"):
    inst = next(i for i in p["instances"] if i["id"] == instance)
    inst.setdefault("mapping", {"surfaces": [{"id": "surface1"}]})[mapping.BLEND_MAP] = mapping.blend_map_field(weights)
    return p


def frame(host, p, instance="map1"):
    host.load_patch(p)
    host.run_frame()
    return host.sent_frame(instance)


RAMP = np.linspace(0, 1, 1000)[None, :].repeat(4, axis=0)      # 0 at the left to 1 at the right, a weight per output px


def test_no_blend_map_or_one_of_ones_leaves_the_output_as_it_was(host):
    for params in ({}, {"black_level": 0.05}):
        plain = frame(host, one(soft=[0, 0.3, 0, 0], **params))
        assert np.array_equal(frame(host, with_map(one(soft=[0, 0.3, 0, 0], **params), np.ones((4, 1000)))), plain)


def test_a_blend_map_dims_through_the_blend_curve_with_no_black_level_where_it_dims(host):
    f = frame(host, with_map(one(), RAMP))
    for x in (0.1, 0.25, 0.5, 0.75):
        assert at(f, x) == pytest.approx(x, abs=TOL)            # the defaults' curve: as it is
    f = frame(host, with_map(one(blend_gamma=2), RAMP))
    assert at(f, 0.25) == pytest.approx(0.25 ** 0.5, abs=TOL)
    f = frame(host, with_map(one(blend_power=2), RAMP))
    assert at(f, 0.25) == pytest.approx(0.125, abs=TOL)         # L·(2t)^p, as a soft edge's ramp
    f = frame(host, with_map(one(soft=[0, 0.5, 0, 0]), RAMP))
    assert at(f, 0.75) == pytest.approx(0.75 * 0.5, abs=TOL)    # times the soft edges
    half = np.where(np.arange(1000) < 500, 0.5, 1.0)[None, :].repeat(4, axis=0)
    f = frame(host, with_map(one(level=0.0, black_level=0.1), half))
    assert at(f, 0.25) < 0.01 and at(f, 0.75) == pytest.approx(0.1, abs=TOL)


def test_a_mapping_file_keeps_its_blend_map(host):
    host.load_patch(with_map(one(), RAMP))
    host.save_mapping("map1", "blended", notify=False)
    host.load_patch(one())
    host.load_mapping("map1", "blended")
    kept = host.patch()["instances"][1]["mapping"][mapping.BLEND_MAP]
    assert mapping.blend_map_weights(kept) == pytest.approx(RAMP, abs=1e-4)
    f = frame(host, host.patch())
    assert at(f, 0.25) == pytest.approx(0.25, abs=TOL)


def test_apply_to_all_with_blend_maps_then_clear_through_the_host(host, tmp_path):
    wall = tiles_wall()
    full = (3 * 1024, 768)
    for i in range(3):
        corr = wall.correspondence(i, offset=(i * 1024, 0), output=full)
        white = corr.valid.astype(np.float32) * 0.6
        scanner.save(scanner.path_for(str(tmp_path), "map1", f"t{i + 1}"),
                     scanner.Result(corr, white, white * 0, 0.1, 0.2, 0), {"region": [i * 1024, 0, 1024, 768]})
    surfaces = [{"id": f"t{i + 1}", "to": [[i / 3, 0], [(i + 1) / 3, 0], [(i + 1) / 3, 1], [i / 3, 1]]} for i in range(3)]
    keys = ["map1/t1", "map1/t2", "map1/t3"]
    quad = target(wall, -2.2, 2.2)
    rel = [[(x + 0.5) / CAMERA.size[0], (y + 0.5) / CAMERA.size[1]] for x, y in quad]
    host.load_patch({"format": 1, "wires": [], "instances": [
        {"id": "map1", "module": "mapping", "params": {"width": full[0], "height": full[1]}, "mapping": {"surfaces": surfaces}}]})
    done = host.apply_across(keys, rel, "Screen", 8, 8, blend="map")
    assert done["blend"] == "map" and done["overlaps"] == [keys[:2], keys[1:]]
    raw = host.patch()["instances"][0]["mapping"]
    assert all(s["soft"] == [0, 0, 0, 0] for s in raw["surfaces"])
    w = mapping.blend_map_weights(raw[mapping.BLEND_MAP])
    assert w.shape == (256, 1024)                              # 3072 x 768 at most 1024 px wide
    corrs = [scanner.load(scanner.path_for(str(tmp_path), "map1", f"t{i + 1}"))[0].corr for i in range(3)]
    to_uv = np.linalg.inv(regions.homography(regions.UNIT, [tuple(q) for q in quad]))      # camera px -> the target's u, v
    xs, ys = np.meshgrid(np.arange(CAMERA.size[0], dtype=float), np.arange(CAMERA.size[1], dtype=float))
    h = np.stack([xs, ys, np.ones_like(xs)], axis=-1) @ to_uv.T
    u, v = h[..., 0] / h[..., 2], h[..., 1] / h[..., 2]
    spans = [done["surfaces"][k]["span"] for k in keys]
    for a, b in ((0, 1), (1, 2)):                              # each seam, where both show their share: they sum to 1
        lo, hi = spans[b][0] + 0.004, spans[a][2] - 0.004
        both = corrs[a].valid & corrs[b].valid & (u > lo) & (u < hi) & (v > 0.02) & (v < 0.98)
        total = sample(w, corrs[a])[both] + sample(w, corrs[b])[both]
        assert both.sum() > 1000 and np.abs(total - 1).max() < 0.03 and np.abs(total - 1).mean() < 0.005
    host.apply_across(keys, rel, "Screen", 8, 8)               # soft edges describe a row: its blend map goes
    raw = host.patch()["instances"][0]["mapping"]
    assert mapping.BLEND_MAP not in raw and raw["surfaces"][0]["soft"][1] > 0
    assert host.blend_maps(keys) == {"mappings": ["map1"]}     # asked for, on the surfaces as they are
    assert mapping.BLEND_MAP in host.patch()["instances"][0]["mapping"]
    assert host.clear_blend(["map1"]) == {"mappings": ["map1"]}
    assert mapping.BLEND_MAP not in host.patch()["instances"][0]["mapping"]
    assert host.clear_blend(["map1"]) == {"mappings": []}
    host.apply_edits([{"op": "map_undo", "id": "map1"}])       # one undo step brings it back
    assert mapping.BLEND_MAP in host.patch()["instances"][0]["mapping"]
    with pytest.raises(ValueError, match="two projectors"):
        host.blend_maps(keys[:1])
    with pytest.raises(ValueError):
        host.clear_blend(["nothing"])


def test_two_mappings_drawn_with_blend_maps_sum_to_one_at_their_seam(host):
    """Two Mappings side by side as two projectors would show them, with complementary maps."""
    left = np.clip((0.6 - np.linspace(0, 1, 1000)) / 0.2 + 0.0, 0, 1)
    p = with_map(with_map(patch(([{}], {}), ([{}], {})), (1 - left)[None, :].repeat(4, axis=0), "map2"),
                 left[None, :].repeat(4, axis=0), "map1")
    host.load_patch(p)
    host.run_frame()
    a, b = linear(host.sent_frame("map1"))[2, :, 0], linear(host.sent_frame("map2"))[2, :, 0]
    assert np.abs(a + b - 1).max() < 0.02
