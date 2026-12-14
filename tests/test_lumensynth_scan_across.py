"""One target across several projectors (#364, stage 2 of #309): each projector's share of the
picture, its pin and mesh, and soft edges that blend over the same part of the picture as its
neighbour's, on rendered stand-ins (scan_world.py): two projectors on a flat wall, three
unmatched ones (resolutions, lenses, one keystoned) on a curved one, and three tiles of one
Mapping through the Host."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))

from lumensynth import mapping  # noqa: E402
from lumensynth import mesh as meshes  # noqa: E402
from lumensynth import regions  # noqa: E402
from lumensynth import scan  # noqa: E402
from lumensynth import scanner  # noqa: E402
from scan_world import Device  # noqa: E402
from scan_world import Wall  # noqa: E402

CAMERA = Device((1280, 960), 900, (0.15, -0.1, -2.0), yaw=-2, pitch=-1)


def flat():
    return Wall([Device((1024, 768), 1150, (-0.75, 0, 0)), Device((1024, 768), 1150, (0.75, 0, 0))], CAMERA)


def curved():
    return Wall([Device((1024, 768), 1150, (-1.2, 0.05, 0.1), yaw=-4),
                 Device((1280, 800), 1400, (0.0, -0.05, -0.2), yaw=2, pitch=4),      # keystoned
                 Device((800, 600), 880, (1.25, 0.02, 0.15), yaw=5)], CAMERA, bow=0.12)


def target(wall, x0, x1, y0=-0.35, y1=0.35):
    """The target's corners on the camera picture: a rectangle of the screen, seen."""
    return np.array([wall.to_camera(wall.at(x, y)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))])


def seen(wall, n, got, us, vs, offset=(0, 0), output=None):
    """Where content points (us x vs, the target's u, v) land on the camera through projector n's
    surface `got` (its span, pin and mesh)."""
    u0, v0, u1, v1 = got["span"]
    on_pin = meshes.at(got["mesh"], (np.asarray(us) - u0) / (u1 - u0), (np.asarray(vs) - v0) / (v1 - v0))
    out = meshes.through(regions.homography(regions.UNIT, got["to"]), on_pin) * np.array(output or wall.projectors[n].size)
    return wall.projector_to_camera(n, out - 0.5 - np.array(offset))


def check(wall, quad, plan, keys):
    h = regions.homography(regions.UNIT, [tuple(p) for p in quad])
    surfaces = plan["surfaces"]
    worst = 0.0
    for key, n in keys.items():                         # each lands on the target's grid
        got = surfaces[key]
        u0, v0, u1, v1 = got["span"]
        us, vs = np.linspace(u0, u1, 41), np.linspace(v0, v1, 21)
        wanted = meshes.through(h, np.stack(np.meshgrid(us, vs), axis=-1))
        worst = max(worst, float(np.linalg.norm(seen(wall, n, got, us, vs) - wanted, axis=-1).max()))
    seams = 0.0
    for a, na in keys.items():                          # and neighbours agree where they overlap
        for b, nb in keys.items():
            sa, sb = surfaces[a]["span"], surfaces[b]["span"]
            lo, hi = (max(sa[0], sb[0]), max(sa[1], sb[1])), (min(sa[2], sb[2]), min(sa[3], sb[3]))
            if a >= b or hi[0] <= lo[0] or hi[1] <= lo[1]:
                continue
            us, vs = np.linspace(lo[0], hi[0], 15), np.linspace(lo[1], hi[1], 15)
            seams = max(seams, float(np.linalg.norm(seen(wall, na, surfaces[a], us, vs)
                                                    - seen(wall, nb, surfaces[b], us, vs), axis=-1).max()))
    return worst, seams


def bands_meet(plan, left, right):
    """The left one's right soft band and the right one's left band cover the same u."""
    a, b = plan["surfaces"][left], plan["surfaces"][right]
    (au0, _, au1, _), (bu0, _, bu1, _) = a["span"], b["span"]
    assert a["soft"][1] > 0.05 and b["soft"][0] > 0.05
    assert au1 - a["soft"][1] * (au1 - au0) == pytest.approx(bu0, abs=1e-5)
    assert bu0 + b["soft"][0] * (bu1 - bu0) == pytest.approx(au1, abs=1e-5)


def test_two_projectors_on_a_flat_wall_share_the_picture_and_blend():
    wall = flat()
    corrs = {"left": wall.correspondence(0), "right": wall.correspondence(1)}
    quad = target(wall, -1.5, 1.5)
    plan = scan.across(corrs, quad, 12, 12)
    assert set(plan["surfaces"]) == {"left", "right"} and not plan["outside"] and not plan["warnings"]
    left, right = plan["surfaces"]["left"]["span"], plan["surfaces"]["right"]["span"]
    assert left[0] == 0 and right[2] == 1 and left[2] > right[0]          # together the whole picture, overlapping
    assert 0.05 < left[2] - right[0] < 0.28 / 3.0      # the overlap: 0.28 of the 3.0 target, less the lookup margins
    worst, seams = check(wall, quad, plan, {"left": 0, "right": 1})
    assert worst < 1.0 and seams < 1.0, (worst, seams)
    bands_meet(plan, "left", "right")
    assert plan["surfaces"]["left"]["soft"][0] == 0 and plan["surfaces"]["right"]["soft"][1] == 0


def test_three_unmatched_projectors_on_a_curved_wall_make_one_picture():
    wall = curved()
    corrs = {k: wall.correspondence(n) for n, k in enumerate(("a", "b", "c"))}
    quad = target(wall, -2.4, 2.6, -0.3, 0.3)
    plan = scan.across(corrs, quad, 16, 16)
    assert set(plan["surfaces"]) == {"a", "b", "c"} and not plan["warnings"]
    worst, seams = check(wall, quad, plan, {"a": 0, "b": 1, "c": 2})
    assert worst < 1.0 and seams < 1.0, (worst, seams)
    bands_meet(plan, "a", "b")
    bands_meet(plan, "b", "c")
    b = plan["surfaces"]["b"]
    assert b["soft"][2] == b["soft"][3] == 0                          # no one above or below


def test_a_projector_off_the_target_is_left_out_and_a_target_nobody_covers_refused():
    wall = flat()
    corrs = {"left": wall.correspondence(0), "right": wall.correspondence(1)}
    plan = scan.across(corrs, target(wall, -1.5, -0.5), 8, 8)       # all on the left projector
    assert set(plan["surfaces"]) == {"left"} and plan["outside"] == ["right"]
    assert plan["surfaces"]["left"]["span"] == [0, 0, 1, 1] and plan["surfaces"]["left"]["soft"] == [0, 0, 0, 0]
    with pytest.raises(scan.ScanError, match="no projector covers"):
        scan.across(corrs, target(wall, 4, 5), 8, 8)


def test_largest_rectangle():
    cover = np.zeros((6, 8), bool)
    cover[1:5, 2:7] = True
    cover[2, 3] = False
    assert scan._largest_rectangle(cover) == (1, 4, 5, 7)                # 4 x 3 beats 2 x 5
    assert scan._largest_rectangle(np.zeros((3, 3), bool)) is None


# ---- three tiles of one Mapping, through the Host

pytest.importorskip("moderngl")
from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def tiles_wall():
    return Wall([Device((1024, 768), 1150, (x, 0, 0)) for x in (-1.5, 0, 1.5)], CAMERA)


def test_three_tiles_of_one_mapping_are_camera_mapped_in_their_tiles(ctx, tmp_path):
    wall = tiles_wall()
    full = (3 * 1024, 768)
    for i in range(3):
        corr = wall.correspondence(i, offset=(i * 1024, 0), output=full)
        white = corr.valid.astype(np.float32) * 0.6
        scanner.save(scanner.path_for(str(tmp_path), "map1", f"t{i + 1}"),
                     scanner.Result(corr, white, white * 0, 0.1, 0.2, 0), {"region": [i * 1024, 0, 1024, 768]})
    surfaces = [{"id": f"t{i + 1}", "to": [[i / 3, 0], [(i + 1) / 3, 0], [(i + 1) / 3, 1], [i / 3, 1]],
                 **({"flip": [True, False]} if i == 1 else {})} for i in range(3)]
    keys = ["map1/t1", "map1/t2", "map1/t3"]
    quad = target(wall, -2.2, 2.2)
    rel = [[(x + 0.5) / CAMERA.size[0], (y + 0.5) / CAMERA.size[1]] for x, y in quad]
    with Host((64, 64), ctx=ctx, senders=Senders(), folder=str(tmp_path)) as host:
        host.load_patch({"format": 1, "wires": [], "instances": [
            {"id": "map1", "module": "mapping", "params": {"width": full[0], "height": full[1]},
             "mapping": {"surfaces": surfaces}}]})
        before = host.mapping("map1")["mapping"]
        done = host.apply_across(keys, rel, "Screen", 8, 8)
        assert set(done["surfaces"]) == set(keys) and not done["warnings"]
        m = host.mapping("map1")["mapping"]
        assert [s["id"] for s in m["surfaces"]] == ["t1", "t2", "t3"]          # each tile's own surface
        for i, s in enumerate(m["surfaces"]):
            xs = [p[0] for p in s["to"]]
            assert i / 3 - 1e-6 <= min(xs) and max(xs) <= (i + 1) / 3 + 1e-6, (i, xs)
            assert s["camera"]["target"] == "Screen" and s["camera"]["projector"] == keys[i]
            assert s["camera"]["light"] == pytest.approx([i / 3, 0, (i + 1) / 3, 1])
        assert m["surfaces"][1]["flip"] == [True, False]
        assert m["surfaces"][0]["soft"][1] > 0 and m["surfaces"][1]["soft"][0] > 0 and m["surfaces"][1]["soft"][1] > 0
        # the scan of a camera-mapped tile lights its tile again, not just its new pin's box
        assert host._scan_rect(host.graph.instances["map1"], full, "t2", None) == (1024, 0, 1024, 768)
        host.apply_across(keys, rel, "Screen", 8, 8)                            # again: the same surfaces
        assert len(host.mapping("map1")["mapping"]["surfaces"]) == 3
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        host.apply_edits([{"op": "map_undo", "id": "map1"}])
        assert host.mapping("map1")["mapping"] == before                       # one undo step each
        with pytest.raises(ValueError, match="no scan yet"):
            host.apply_across(["map1"], rel, "Screen")
    assert mapping.SOFT_MOST == 0.5
