"""The Kaleidoscope module (scoobiekw/MagicLumenSynth#586), through the headless Host: an Effect that
folds the picture through mirrors, taking over from Geometry's old kaleidoscope mirror (kept,
retired, for the patches that have it). Two transforms with the fold between them: the pattern's
(its centre, turn and zoom: where the mirrors are) and the source's (its position, turn and zoom:
what the mirrors see). The host's kaleidoscope service works out what is the same for every pixel
once a frame and reads the input through a linear sampler with the edge mode's wrap.

Most checks are symmetries, read on outputs top row first: as the shared contract
(CODING_STANDARDS.md) says, positive angles turn clockwise and +y is down. The pictures are the
markers test module (corners, a centre square, a line) and, where a turn that isn't a quarter
needs a smooth picture to compare between pixels, the quadratic one."""
import glob
import json
import math
import os
import sys
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import kaleidoscope  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth.app import parameter  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
BILINEAR = 0.01             # what the hardware's bilinear weights (8-bit on some GPUs) leave between two reads


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def patch(module="kaleidoscope", source="markers", source_params=None, **params):
    return {"format": 3,
            "instances": [{"id": "src", "module": source, "params": source_params or {}},
                          {"id": "fx", "module": module, "params": params}],
            "wires": [{"from": ["src", "picture"], "to": ["fx", "picture"]}]}


def render(ctx, size=(96, 64), module="kaleidoscope", source="markers", source_params=None, time=10.0, **params):
    """fx's output, top row first, `params` set in the patch (so nothing glides)."""
    with Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(patch(module, source, source_params, **params))
        h.set_time(time)
        h.run_frame()
        assert not h.graph.errors
        return h.read_output("fx").astype(np.float64)


SMOOTH = {"a": 2.0, "b": 0.5, "c": 1.5, "offset": 0.1}     # the quadratic picture: no symmetry of its own


def sample(img, x, y):
    """img (top row first) at pixel coordinates x, y (pixel centres at i + 0.5), bilinearly."""
    x, y = x - 0.5, y - 0.5
    x0, y0 = np.floor(x).astype(int), np.floor(y).astype(int)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    h, w = img.shape[:2]
    def at(i, j):
        return img[np.clip(j, 0, h - 1), np.clip(i, 0, w - 1)]
    return ((at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy)
            + (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy)


def turned_about(img, centre, degrees, radius):
    """For pixels within `radius` of `centre` (px, +y down), (img there, img at that point turned
    `degrees` clockwise about the centre)."""
    h, w = img.shape[:2]
    ys, xs = np.mgrid[0:h, 0:w] + 0.5
    inside = (xs - centre[0]) ** 2 + (ys - centre[1]) ** 2 < radius ** 2
    dx, dy = xs[inside] - centre[0], ys[inside] - centre[1]
    a = math.radians(degrees)               # +y down: clockwise is (x, y) -> (x cos - y sin, x sin + y cos)
    tx = centre[0] + dx * math.cos(a) - dy * math.sin(a)
    ty = centre[1] + dx * math.sin(a) + dy * math.cos(a)
    return img[inside], sample(img, tx, ty)


# ---------------------------------------------------------------- what it replaces

@pytest.mark.parametrize("segments", [3, 6, 8])
@pytest.mark.parametrize("edge", [("mirror", "reflect"), ("black", "black"), ("clamp", "clamp"), ("repeat", "repeat")])
def test_at_its_defaults_it_draws_geometrys_old_kaleidoscope(ctx, segments, edge):
    """The bundled patches moved onto it look the same: wedges from straight up, turning left,
    each edge mode as Geometry's (its mirror is reflect here), within the hardware's bilinear."""
    old = render(ctx, module="geometry", mirror="kaleidoscope", segments=segments, edge=edge[0])
    new = render(ctx, segments=segments, edge=edge[1])
    np.testing.assert_allclose(new, old, atol=BILINEAR)


def test_a_phase_reads_as_its_picture_texel_by_texel_across_its_seam(ctx):
    """A phase whose texels jump whole cycles (an unwrapped phase's seam) is read as Geometry
    reads it, each texel as its picture and then blended: filtering the raw phases would land
    half a cycle out between them and draw a line of the wrong brightness through every wedge."""
    def out(module, **params):
        with Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
            h.load_patch({"format": 3,
                          "instances": [{"id": "src", "module": "phase_source",
                                         "params": {"freq_x": 0.37, "freq_y": 0.21, "seam": 3.5}},
                                        {"id": "fx", "module": module, "params": params}],
                          "wires": [{"from": ["src", "phase"], "to": ["fx", "picture"]}]})
            h.run_frame()
            return h.read_output("fx").astype(np.float64)
    old = out("geometry", mirror="kaleidoscope", segments=6, edge="mirror")
    np.testing.assert_allclose(out("kaleidoscope", segments=6), old, atol=BILINEAR)


def test_no_bundled_patch_uses_geometrys_kaleidoscope_any_more():
    for path in glob.glob(os.path.join(ROOT, "patches", "*.json")):
        with open(path, encoding="utf-8") as f:
            for inst in json.load(f)["instances"]:
                assert inst.get("params", {}).get("mirror") != "kaleidoscope", (path, inst["id"])


def test_geometrys_kaleidoscope_is_retired_kept_working_and_not_offered():
    """Old patches keep it (same index, so a saved patch opens as it was); the page lists it only
    while it is selected, and the TouchOSC export leaves it out."""
    mirror = Registry().get("geometry").parameter("mirror")
    assert mirror.retired_choices == ("kaleidoscope",) and mirror.choices[7] == "kaleidoscope"
    assert parameter(mirror, "off")["retired_choices"] == ["kaleidoscope"]
    assert "retired_choices" not in parameter(Registry().get("kaleidoscope").parameter("shape"), "radial")
    steps = [c for c, _ in touchosc_export._steps(SimpleNamespace(kind="choice", switch=None, present=[(None, mirror)]))]
    assert "kaleidoscope" not in steps and "quad" in steps
    segments = Registry().get("geometry").parameter("segments")
    assert segments.shown_by == ("mirror", ("kaleidoscope",)) and not segments.perform


@pytest.mark.parametrize("retired", [["kaleido"], ["off"], "kaleidoscope"])
def test_a_retired_choice_is_one_of_its_choices_and_not_its_default(tmp_path, retired):
    folder = tmp_path / "m"
    folder.mkdir()
    (folder / "m.frag").write_text("out vec4 picture;\nvoid main() { picture = vec4(0.0); }\n")
    (folder / "manifest.json").write_text(json.dumps({
        "id": "m", "version": "0.1.0", "name": "M", "inputs": [],
        "outputs": [{"id": "picture", "kind": "picture", "name": "Picture"}],
        "parameters": [{"id": "fold", "type": "choice", "choices": ["off", "kaleidoscope"], "default": "off",
                        "retired_choices": retired}],
        "passes": [{"fragment": "m.frag"}]}))
    with pytest.raises(ManifestError, match="retired_choices"):
        load_manifest(folder)


# ---------------------------------------------------------------- the pattern

# A point and its mirror image come from the same texel by different floats (an angle and its
# reflection, a rotation), so their bilinear weights can differ in the last bits: Mesa's llvmpipe
# shows about 1e-4 where a fold lands between two texels.
SYMMETRY = 1e-3

@pytest.mark.parametrize("segments", [2, 4])
def test_segments_n_gives_n_fold_symmetry_about_the_centre(ctx, segments):
    out = render(ctx, size=(64, 64), segments=segments)
    np.testing.assert_allclose(out, np.rot90(out, 4 // segments), atol=SYMMETRY)
    np.testing.assert_allclose(out, np.fliplr(out), atol=SYMMETRY)     # each wedge mirrors the next (the first from straight up)


def test_the_pattern_moves_with_its_centre_and_the_picture_with_it(ctx):
    """The source is read about the pattern's centre, so moving the centre a quarter of the frame
    moves the whole drawing as it is."""
    at_middle = render(ctx, segments=6)
    moved = render(ctx, segments=6, centre_x=0.75, centre_y=0.25)
    np.testing.assert_allclose(moved[:16, 24:], at_middle[16:, :-24][:16], atol=BILINEAR)


def test_rotate_turns_the_pattern_about_its_own_centre_clockwise(ctx):
    """With the centre at the top-left quarter's middle (16, 16), a quarter turn turns the
    32 x 32 square about it as np.rot90 does clockwise (k=-1, top row first)."""
    still = render(ctx, size=(64, 64), segments=5, centre_x=0.25, centre_y=0.25)
    turned = render(ctx, size=(64, 64), segments=5, centre_x=0.25, centre_y=0.25, rotate=90)
    np.testing.assert_allclose(turned[:32, :32], np.rot90(still[:32, :32], -1), atol=BILINEAR)
    assert not np.allclose(turned, still, atol=0.05)


def test_spin_at_one_turn_a_bar_has_turned_a_quarter_after_one_beat(ctx):
    """120 BPM in 4/4: a beat is 0.5 s. Spin moves the pattern; source spin the picture under it."""
    for spin, rotate in (("spin", "rotate"), ("source_spin", "source_rotate")):
        with Host((64, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
            h.load_patch(patch(segments=5, **{spin: 1}))
            h.set_time(0.5)
            h.run_frame()
            spun = h.read_output("fx").astype(np.float64)
        np.testing.assert_allclose(spun, render(ctx, size=(64, 64), segments=5, **{rotate: 90}), atol=BILINEAR)


def test_zoom_scales_the_pattern_about_its_centre():
    c = kaleidoscope.constants(defaults(rotate=90, zoom=2.0, centre_x=0.25, centre_y=0.75), (200, 100))
    assert c["kaleido_pattern"] == pytest.approx((0.0, 0.5))
    assert c["kaleido_centre"] == pytest.approx((50.0, 25.0))        # GL px: y up


# ---------------------------------------------------------------- the source

def test_the_source_moves_under_mirrors_that_stay(ctx):
    """Source X/Y, turn and zoom change what the wedges show, not where they are: the drawing
    keeps its fourfold symmetry about the same centre."""
    still = render(ctx, size=(64, 64), segments=4)
    for params in ({"source_x": 0.1, "source_y": -0.05}, {"source_rotate": 30}, {"source_zoom": 2.0},
                   {"source_zoom_x": 2.0, "source_zoom_y": 0.5}):
        moved = render(ctx, size=(64, 64), segments=4, **params)
        np.testing.assert_allclose(moved, np.rot90(moved), atol=SYMMETRY)
        assert not np.allclose(moved, still, atol=0.05), params


def test_the_source_centre_moves_with_source_x_and_y():
    c = kaleidoscope.constants(defaults(source_x=0.25, source_y=0.1, source_rotate=-90, source_zoom=0.5), (200, 100))
    assert c["kaleido_source_centre"] == pytest.approx((50.0, 60.0))     # moved right and down: read left and up
    assert c["kaleido_look"] == pytest.approx((0.0, -2.0))


def test_source_zoom_x_and_y_stretch_the_picture_along_its_own_axes():
    """Kaleido FX's Tex Width and Height (#589): each axis zoomed on its own, 1 the identity."""
    assert kaleidoscope.constants(defaults(), (200, 100))["kaleido_source_stretch"] == (1.0, 1.0)
    c = kaleidoscope.constants(defaults(source_zoom_x=2.0, source_zoom_y=0.5), (200, 100))
    assert c["kaleido_source_stretch"] == pytest.approx((0.5, 2.0))


def test_the_same_stretch_on_both_axes_is_source_zoom(ctx):
    both = render(ctx, size=(64, 64), segments=5, source="quadratic", source_params=SMOOTH,
                  source_rotate=30, source_zoom_x=2.0, source_zoom_y=2.0)
    zoomed = render(ctx, size=(64, 64), segments=5, source="quadratic", source_params=SMOOTH,
                    source_rotate=30, source_zoom=2.0)
    np.testing.assert_allclose(both, zoomed, atol=BILINEAR)


# ---------------------------------------------------------------- shapes

def test_triangles_have_three_mirrors_through_the_centre(ctx):
    """Turned a third about the centre the drawing is the same, and the mirror through the centre
    at 0° folds it top to bottom; it fills the frame (no wedge from the centre runs out)."""
    out = render(ctx, size=(128, 128), shape="triangles", source="quadratic", source_params=SMOOTH)
    np.testing.assert_allclose(out, np.flipud(out), atol=SYMMETRY)
    here, there = turned_about(out, (64, 64), 120, 60)
    assert np.abs(here - there).mean() < 0.01 and np.abs(here - there).max() < 0.1
    assert out[..., 3].min() == pytest.approx(1.0)


def test_square_mirrors_repeat_every_two_cells(ctx):
    """The cell is half the frame's height (32 px here), so the drawing repeats every 64 px across
    and folds left to right and top to bottom about the centre."""
    out = render(ctx, size=(128, 64), shape="square", source="quadratic", source_params=SMOOTH)
    np.testing.assert_allclose(out[:, :64], out[:, 64:], atol=SYMMETRY)
    np.testing.assert_allclose(out, np.flipud(out), atol=SYMMETRY)
    np.testing.assert_allclose(out, np.fliplr(out), atol=SYMMETRY)


def test_segments_are_whole_unless_whole_is_off_then_counts_crossfade(ctx):
    four = render(ctx, segments=4)
    five = render(ctx, segments=5)
    np.testing.assert_allclose(render(ctx, segments=4.4), four, atol=1e-6)
    np.testing.assert_allclose(render(ctx, segments=4.5, whole=False), 0.5 * (four + five), atol=BILINEAR)


def test_a_seam_rounds_the_folds_and_keeps_the_symmetry(ctx):
    sharp = render(ctx, size=(64, 64), segments=4)
    soft = render(ctx, size=(64, 64), segments=4, seam=0.5)
    np.testing.assert_allclose(soft, np.rot90(soft), atol=SYMMETRY)
    assert not np.allclose(soft, sharp, atol=0.05)
    for shape in ("triangles", "square"):
        out = render(ctx, size=(64, 64), shape=shape, seam=0.5, source="quadratic", source_params=SMOOTH)
        np.testing.assert_allclose(out, np.flipud(out), atol=SYMMETRY)


def test_spike_is_off_at_0_and_only_bends_a_radial_pattern():
    assert kaleidoscope.constants(defaults(), (96, 64))["kaleido_spike"] == (0.0, 0.0)
    assert kaleidoscope.constants(defaults(spike_x=0.5, spike_y=1.0), (96, 64))["kaleido_spike"] == (0.5, 1.0)
    for shape in ("triangles", "square"):
        assert kaleidoscope.constants(defaults(shape=shape, spike_x=1.0, spike_y=1.0), (96, 64))["kaleido_spike"] == (0.0, 0.0)


@pytest.mark.parametrize("spike", [{"spike_x": 1.0}, {"spike_y": 1.0}, {"spike_x": 0.5, "spike_y": 0.5}])
def test_spike_keeps_the_symmetry_and_the_first_mirror_line(ctx, spike):
    """Spike bends each wedge alike, so the pattern keeps its symmetry; along the first mirror
    (straight up from the centre) a ring is not moved at all."""
    round_ = render(ctx, size=(64, 64), segments=4, source="quadratic", source_params=SMOOTH)
    out = render(ctx, size=(64, 64), segments=4, source="quadratic", source_params=SMOOTH, **spike)
    np.testing.assert_allclose(out, np.rot90(out), atol=SYMMETRY)
    np.testing.assert_allclose(out[:31, 31:33], round_[:31, 31:33], atol=BILINEAR)
    assert not np.allclose(out, round_, atol=0.05)


@pytest.mark.parametrize("spike_x, spike_y", [(0.0, 1.0), (1.0, 0.0), (0.5, 0.5)])
@pytest.mark.parametrize("degrees", [15.0, 30.0])
def test_spike_reads_a_point_nearer_the_centre_the_further_it_is_from_the_first_mirror(ctx, spike_x, spike_y, degrees):
    """A point a from the first mirror reads the round pattern at its distance times
    mix(1, cos(a + k) / cos k, X) * mix(1, cos a, Y), k = 0.85 of what a wedge (60 degrees for 6
    segments) leaves of a quarter turn past its far mirror: Y bends the rings into polygons with
    their corners on the far mirror (a = 30 degrees), X into stars."""
    size, segments, r = (96, 96), 6, 30.0
    kw = {"size": size, "segments": segments, "source": "quadratic", "source_params": SMOOTH}
    round_ = render(ctx, **kw)
    out = render(ctx, spike_x=spike_x, spike_y=spike_y, **kw)
    a = math.radians(degrees)
    k = 0.85 * (math.pi / 2 - math.pi / segments)
    share = (1 - spike_x + spike_x * math.cos(a + k) / math.cos(k)) * (1 - spike_y + spike_y * math.cos(a))
    direction = np.array([-math.sin(a), -math.cos(a)])      # straight up turned anticlockwise by a (+y down)
    centre = np.array(size) / 2
    at, reads = centre + r * direction, centre + share * r * direction
    assert sample(out, at[0], at[1]) == pytest.approx(sample(round_, reads[0], reads[1]), abs=0.02)


# ---------------------------------------------------------------- ratio and polar (Kaleido FX's)

@pytest.mark.parametrize("ratio, scale", [(0.5, (1.0, 1.0)), (0.25, (1.0, 0.5)), (0.75, (0.5, 1.0)),
                                          (0.0, (1.0, 0.0)), (1.0, (0.0, 1.0)), (-1.0, (1.0, 0.0))])
def test_ratio_scales_the_mirrored_space_down_on_one_axis_and_is_even_at_one_half(ratio, scale):
    assert kaleidoscope.constants(defaults(ratio=ratio), (96, 64))["kaleido_ratio"] == scale


def test_ratio_at_its_ends_flattens_the_pattern_into_stripes(ctx):
    """At 0 every row reads the same, so the pattern is vertical stripes; at 1 every column does."""
    kw = {"segments": 5, "source": "quadratic", "source_params": SMOOTH}
    across, up = render(ctx, ratio=0.0, **kw), render(ctx, ratio=1.0, **kw)
    np.testing.assert_allclose(across, np.broadcast_to(across[:1], across.shape), atol=BILINEAR)
    np.testing.assert_allclose(up, np.broadcast_to(up[:, :1], up.shape), atol=BILINEAR)
    assert across[0].std() > 0.05 and up[:, 0].std() > 0.05


def test_ratio_below_one_half_stretches_the_pattern_up_and_down(ctx):
    """At 0.25 the mirrored space is read at half its height: a point 2 d above or below the centre
    shows what d did at 0.5, and across nothing changes."""
    kw = {"size": (96, 96), "segments": 5, "source": "quadratic", "source_params": SMOOTH}
    even, tall = render(ctx, **kw), render(ctx, ratio=0.25, **kw)
    for dx, dy in [(0.0, 20.0), (10.0, -15.0), (-17.0, 8.0)]:
        assert sample(tall, 48 + dx, 48 + 2 * dy) == pytest.approx(sample(even, 48 + dx, 48 + dy), abs=0.02)


def test_polar_is_off_by_default_and_its_scale_follows_the_frame():
    assert kaleidoscope.constants(defaults(), (96, 64))["kaleido_polar"] == 0
    c = kaleidoscope.constants(defaults(polar=True), (96, 64))
    assert c["kaleido_polar"] == 1
    assert c["kaleido_polar_scale"] == (64.0, 0.5)


def test_polar_keeps_the_symmetry_and_reads_half_the_distance_along_the_first_mirror(ctx):
    """Polar reads a folded point by its angle (a frame height to the radian, across) and half its
    distance (up), so the pattern keeps its symmetry, and straight up from the centre, where the
    angle is 0, a point r out shows what the plain kaleidoscope showed r / 2 out."""
    kw = {"size": (64, 64), "segments": 4, "source": "quadratic", "source_params": SMOOTH}
    plain, polar = render(ctx, **kw), render(ctx, polar=True, **kw)
    np.testing.assert_allclose(polar, np.rot90(polar), atol=SYMMETRY)
    assert not np.allclose(polar, plain, atol=0.05)
    for r in (10.0, 20.0, 28.0):
        assert sample(polar, 32, 32 - r) == pytest.approx(sample(plain, 32, 32 - r / 2), abs=0.02)


# ---------------------------------------------------------------- edges and mix

def test_each_edge_mode_fills_past_the_picture_as_named(ctx):
    """Zoomed out under the mirrors, the wedges see past the picture: black there is transparent,
    the others fill it."""
    out = {edge: render(ctx, segments=6, source_zoom=0.2, edge=edge) for edge in ("reflect", "repeat", "clamp", "black")}
    assert out["black"][0, 0, 3] == pytest.approx(0.0, abs=1e-6)
    for edge in ("reflect", "repeat", "clamp"):
        assert out[edge][..., 3].min() == pytest.approx(1.0), edge
    for a, b in (("reflect", "repeat"), ("repeat", "clamp"), ("clamp", "reflect")):
        assert not np.allclose(out[a], out[b], atol=0.05), (a, b)


def test_at_mix_0_it_passes_the_picture_through_and_unplugged_it_is_transparent(ctx):
    with Host((96, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(patch(segments=6, mix=0.0))
        h.run_frame()
        np.testing.assert_allclose(h.read_output("fx"), h.read_output("src"), atol=1e-6)
    with Host((96, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch({"format": 3, "instances": [{"id": "fx", "module": "kaleidoscope"}], "wires": []})
        h.run_frame()
        assert np.all(h.read_output("fx") == 0)


def test_its_parameters_answer_over_osc(ctx):
    with Host((96, 64), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(patch())
        for name, value in (("shape", "triangles"), ("source_zoom", 2.0), ("centre_x", 0.3)):
            assert h.apply_control_message(f"/lumensynth/fx/{name}", [value])
        h.set_time(10.0)
        h.run_frame()
        assert h.graph.values(h.graph.instances["fx"])["shape"] == "triangles"


def defaults(**over):
    m = Registry().get("kaleidoscope")
    return {**{p.id: p.default for p in m.parameters}, **over}
