"""The Overlap picture (#464, #290's stage 1, docs/adr/0011; GLOSSARY "Overlap picture"): for one
input picture, at reduced size (longest side 512 px, at the picture's aspect), how many Mappings
show each pixel and which (a count and a bit per Mapping, as scan.coverage gives for scans), from
each visible surface's input region ("from") of each Mapping taking that picture, rasterized per
pixel. The Canvas view shades gaps and Overlaps from it.

Through the headless Host seam, on the bundled two-projector blend patch and small patches of
the test-only Swatch module."""
import copy
import json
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
from lumensynth import mapping as mapping_module  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
BLEND = os.path.join(ROOT, "patches", "mapping_two_projector_blend.json")
WHOLE = [[0, 0], [1, 0], [1, 1], [0, 1]]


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


def blend_patch():
    with open(BLEND, encoding="utf-8") as f:
        return json.load(f)


def mappings(regions, canvas=(1000, 500), wired=True):
    """A Swatch, src, into one Mapping per entry of `regions` (each a list of its surfaces' "from"
    polygons, every surface taking picture1), map1, map2, ..."""
    instances = [{"id": "src", "module": "swatch", "params": {}}]
    wires = []
    for n, polygons in enumerate(regions, 1):
        instances.append({"id": f"map{n}", "module": "mapping", "params": {"sender": f"Map {n}"},
                          "mapping": {"surfaces": [{"id": f"surface{k}", "input": 1, "from": p}
                                                   for k, p in enumerate(polygons, 1)]}})
        if wired:
            wires.append({"from": ["src", "picture"], "to": [f"map{n}", "picture1"]})
    return {"format": 1, "canvas": list(canvas), "instances": instances, "wires": wires}


def test_the_size_is_512_on_the_longest_side_at_the_pictures_aspect():
    assert mapping_module.overlap_size((3000, 1080)) == (512, 184)
    assert mapping_module.overlap_size((1080, 1920)) == (288, 512)
    assert mapping_module.overlap_size((100, 50)) == (512, 256)          # a small picture is drawn up to 512 too
    assert mapping_module.overlap_size((5000, 1)) == (512, 1)            # never 0 a side


def test_the_two_projector_blend_has_an_840_px_overlap_band_and_no_gap(host):
    host.load_patch(blend_patch())
    assert host.size == (3000, 1080)
    o = host.overlap("fringes")
    assert o["size"] == [512, 184] and o["mappings"] == ["left", "right"]
    count, which = o["count"], o["which"]
    assert count.shape == which.shape == (184, 512)
    assert count.min() == 1                                                  # no gap
    band = (count == 2).all(axis=0)                                          # columns overlapped top to bottom
    assert (count == 2).any(axis=0).sum() == band.sum()
    assert band.sum() == pytest.approx(840 * 512 / 3000, abs=1)              # 840 canvas px, within a pixel
    cols = np.flatnonzero(band)
    assert (np.diff(cols) == 1).all()                                        # one band
    assert cols[0] == pytest.approx(0.36 * 512, abs=1)
    assert which[0, 0] == 0b01 and which[0, -1] == 0b10 and which[0, cols[0]] == 0b11


def test_a_turned_region_overlaps_per_pixel_not_by_its_bounding_box(host):
    diamond = [[0.5, 0], [1, 0.5], [0.5, 1], [0, 0.5]]
    host.load_patch(mappings([[diamond], [WHOLE]], canvas=(500, 500)))
    o = host.overlap("src")
    count = o["count"]
    assert count.shape == (512, 512)
    assert count[2, 2] == 1 and count[-3, -3] == 1                           # the box's corners: one Mapping
    assert count[256, 256] == 2 and count[256, 5] == 2                       # inside the diamond: both
    assert (count == 2).mean() == pytest.approx(0.5, abs=0.01)               # the diamond is half the box


def test_a_hidden_surface_doesnt_count(host):
    left = [[0, 0], [0.6, 0], [0.6, 1], [0, 1]]
    right = [[0.4, 0], [1, 0], [1, 1], [0.4, 1]]
    host.load_patch(mappings([[left], [right]]))
    assert host.overlap("src")["count"].max() == 2
    host.apply_control_message("/lumensynth/map2/surface1_visible", [0])
    count = host.overlap("src")["count"]
    assert count.max() == 1
    assert (count[:, :int(0.6 * 512) - 1] == 1).all() and (count[:, int(0.6 * 512) + 1:] == 0).all()   # a gap where map2 was


def test_three_mappings_over_one_point_count_3_and_one_mappings_own_surfaces_count_once(host):
    a = [[0, 0], [0.6, 0], [0.6, 1], [0, 1]]
    b = [[0.3, 0], [1, 0], [1, 1], [0.3, 1]]
    c = [[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]]
    host.load_patch(mappings([[a], [b], [c, WHOLE]]))
    o = host.overlap("src")
    count, which = o["count"], o["which"]
    assert count[128, 256] == 3 and which[128, 256] == 0b111
    assert count[5, 5] == 2 and which[5, 5] == 0b101                         # map3's second surface: map3 once
    assert count.max() == 3


def test_only_mappings_taking_that_picture_count_and_none_is_the_unwired_picture(host):
    patch = mappings([[WHOLE], [WHOLE]])
    patch["wires"] = patch["wires"][:1]                                      # map2 takes nothing
    host.load_patch(patch)
    o = host.overlap("src")
    assert o["mappings"] == ["map1"] and o["count"].max() == 1
    o = host.overlap(None)
    assert o["mappings"] == ["map2"] and o["count"].min() == 1
    with pytest.raises(ValueError):
        host.overlap("nothing")


def test_it_is_made_again_only_when_a_mapping_the_visible_surfaces_or_the_size_change(host):
    host.load_patch(blend_patch())
    first = host.overlap("fringes")
    made = host.overlap_draws
    host.run_frame()
    assert host.overlap("fringes")["count"] is first["count"] and host.overlap_draws == made
    host.apply_control_message("/lumensynth/left/blend_power", [3.0])         # not a region: kept
    host.overlap("fringes")
    assert host.overlap_draws == made
    m = copy.deepcopy(host.mapping("left")["mapping"])
    m["surfaces"][0]["from"] = [[0, 0], [0.3, 0], [0.3, 1], [0, 1]]
    host.apply_edits([{"op": mapping_module.MAP, "id": "left", "mapping": m}])
    count = host.overlap("fringes")["count"]
    assert count.min() == 0 and count.max() == 1 and host.overlap_draws == made + 1     # a gap now
    host.apply_control_message("/lumensynth/right/surface1_visible", [0])
    assert host.overlap("fringes")["mappings"] == ["left"] and host.overlap_draws == made + 2
    host.load_patch({**host.patch(), "canvas": [1500, 1500]})
    assert host.overlap("fringes")["size"] == [512, 512] and host.overlap_draws == made + 3
