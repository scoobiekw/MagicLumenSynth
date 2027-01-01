"""The headless Host seam (MagicLumenSynth): load a patch, run a frame offscreen, read an
instance's output as a numpy array.

Pattern's picture must match Magic Moire Studio's renderer for the same settings (the
"renderers agree" rule in the blend.py docstring). The GL tests skip without an OpenGL 3.3
context; CI runs them on Linux (Mesa llvmpipe) and macOS."""
import ast
import os
import subprocess
import sys
import tempfile
import types

import numpy as np
import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("MOIRE_CONFIG_DIR", tempfile.mkdtemp())   # importing the app reads settings

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import moire_studio  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import __main__ as lumensynth_main  # noqa: E402
from lumensynth.manifest import KINDS  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.patch import PATCH_FORMAT  # noqa: E402

# test modules: probe copies its input and reports the wire; warp gives scaled, shifted coordinates
TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def pattern_patch(**params):
    return {"format": 1, "instances": [{"id": "pattern1", "module": "pattern", "params": params}], "wires": []}


def host_picture(ctx, width, height, t=0.0, **params):
    """Pattern's Picture: linear, premultiplied RGBA, top row first."""
    with Host((width, height), ctx=ctx) as host:
        host.load_patch(pattern_patch(**params))
        host.set_time(t)
        host.run_frame()
        return host.read_output("pattern1")


def app_picture(width, height, t=0.0, **layer):
    """What Magic Moire Studio renders for one white layer on transparent, premultiplied, 0..1."""
    L = {"kind": "lines", "period": 24, "duty": 0.5, "count": 1, "spin": 0, "angle": 0, "x": 0, "y": 0,
         "color": "#ffffff", "on": True, **layer}
    canv = [moire_studio.layer_canvas(L, width, height)]
    rgba = moire_studio.render_frame([L], canv, width, height, t, "alpha", "transparent").astype(np.float32) / 255
    rgba[..., :3] *= rgba[..., 3:]
    return rgba


def assert_renderers_agree(got, want):
    # as tests/test_blend_shader.py: the app turns a pre-drawn image (bicubic), the GPU draws
    # each line exactly, so only the odd anti-aliased edge pixel may disagree by much
    diff = np.abs(got - want)
    assert diff.mean() < 0.03
    assert (diff.max(axis=2) > 0.5).mean() < 0.01


def test_a_patch_with_one_pattern_gives_its_picture_as_an_array(ctx):
    got = host_picture(ctx, 240, 160, pattern="lines", spacing=24 / 240, weight=0.5)
    assert got.shape == (160, 240, 4)
    assert got.dtype == np.float32
    assert_renderers_agree(got, app_picture(240, 160, period=24, duty=0.5))


@pytest.mark.parametrize("t", [0.0, 2.5])
def test_angle_offset_zoom_and_spin_draw_as_the_app_draws_them(ctx, t):
    w, h = 320, 200
    got = host_picture(ctx, w, h, t, spacing=30 / w, weight=0.4, angle=37.0, spin=6.0, offset_x=48 / w,
                       offset_y=-30 / w, zoom=1.7)
    want = app_picture(w, h, t, period=30, duty=0.4, angle=37, spin=6, x=48, y=-30, zoom=1.7)
    assert_renderers_agree(got, want)


@pytest.mark.parametrize("kind", list(moire_studio.PATTERNS))
def test_every_pattern_is_the_golden_image_the_app_draws(ctx, kind):
    # the app's own pattern renderer is the golden image, so a pattern change there fails here
    size = 256
    got = host_picture(ctx, size, size, pattern=kind, spacing=24 / size, weight=0.5, count=12)[..., 3]
    want = moire_studio.render_pattern(kind, size, 24, 0.5, 12, size)
    diff = np.abs(got - want)
    assert diff.mean() < 0.02
    assert (diff > 0.5).mean() < 0.005


@pytest.mark.parametrize("kind, curl", [("spiral", -1.0), ("spiral", 0.4), ("log_spiral", -1.0), ("dots_hex", 1.0)])
def test_zoom_and_curl_draw_as_the_app_draws_them(ctx, kind, curl):
    size = 256
    got = host_picture(ctx, size, size, pattern=kind, spacing=20 / size, weight=0.45, count=3, zoom=1.7,
                       curl=curl)[..., 3]
    want = moire_studio.render_pattern(kind, size, 20, 0.45, 3, size, zoom=1.7, bend=curl)
    diff = np.abs(got - want)
    assert diff.mean() < 0.02
    assert (diff > 0.5).mean() < 0.005


def test_the_same_patch_at_twice_the_size_is_the_same_image_scaled(ctx):
    params = dict(spacing=0.1, weight=0.3, angle=20.0, offset_x=0.05)
    small = host_picture(ctx, 160, 120, **params)
    big = host_picture(ctx, 320, 240, **params)
    halved = big.reshape(120, 2, 160, 2, 4).mean(axis=(1, 3))      # each small pixel is 2x2 big ones
    assert small[..., 3].std() > 0.3                                 # lines, not an empty frame
    assert np.abs(halved - small).mean() < 0.02
    assert (np.abs(halved - small).max(axis=2) > 0.5).mean() < 0.005


def test_colour_is_srgb_and_the_picture_is_linear_and_premultiplied(ctx):
    got = host_picture(ctx, 64, 48, spacing=0.5, weight=0.9, color="#ff8000", opacity=0.5)
    full = got[got[..., 3] == got[..., 3].max()]                     # inside a line
    # sRGB 0x80 is 0.2159 in linear light (IEC 61966-2-1); premultiplied by the opacity
    assert full[0] == pytest.approx([0.5, 0.2159 * 0.5, 0.0, 0.5], abs=1e-3)


def test_a_wire_carries_one_instances_output_and_its_kind_to_another(ctx):
    patch = pattern_patch(spacing=0.1)
    patch["instances"].append({"id": "probe1", "module": "probe"})
    patch["wires"].append({"from": ["pattern1", "picture"], "to": ["probe1", "source"]})
    with Host((80, 60), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.run_frame()
        picture = host.read_output("pattern1")
        assert np.array_equal(host.read_output("probe1"), picture)      # the main output
        seen = host.read_output("probe1", "seen")
    assert (seen[..., 0] == 1).all()                                     # wired
    assert (seen[..., 1] == KINDS.index("picture")).all()


def probe_pattern(ctx, size, port, t=0.0, **params):
    """Pattern's output `port`, and what a module wired to it is told about the wire."""
    patch = pattern_patch(**params)
    patch["instances"].append({"id": "probe1", "module": "probe"})
    patch["wires"].append({"from": ["pattern1", port], "to": ["probe1", "source"]})
    with Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.set_time(t)
        host.run_frame()
        return host.read_output("pattern1", port), host.read_output("probe1", "seen")


def test_lines_phase_counts_fringes_across_the_canvas_without_wrapping(ctx):
    # spacing 0.1 of a 200 px long side: a fringe every 20 px, 10 across the canvas
    phase, seen = probe_pattern(ctx, (200, 100), "phase", pattern="lines", spacing=0.1, opacity=0.8)
    r = phase[..., 0]
    assert np.allclose(np.diff(r, axis=1), 1 / 20, atol=1e-4)      # 1.0 per fringe, never reset
    assert r[50, -1] - r[50, 0] == pytest.approx(199 / 20, abs=1e-3)
    assert np.allclose(np.diff(r, axis=0), 0, atol=1e-5)           # vertical lines
    assert np.allclose(phase[..., 2], 0.8)                           # amplitude: the opacity
    assert np.allclose(phase[..., 3], 1.0)                           # covers the canvas
    assert (seen[..., 1] == KINDS.index("phase")).all()
    assert (seen[..., 2] == 0).all()                                 # one phase, not a pair


def test_a_square_grids_phase_is_a_pair_one_per_set_of_lines(ctx):
    # spacing 0.1 of a 200 px canvas: 20 px squares; R counts columns, G counts rows (y down)
    phase, seen = probe_pattern(ctx, (200, 200), "phase", pattern="square_grid", spacing=0.1)
    assert np.allclose(np.diff(phase[..., 0], axis=1), 1 / 20, atol=1e-4)
    assert np.allclose(np.diff(phase[..., 0], axis=0), 0, atol=1e-5)
    assert np.allclose(np.diff(phase[..., 1], axis=0), 1 / 20, atol=1e-4)
    assert np.allclose(np.diff(phase[..., 1], axis=1), 0, atol=1e-5)
    assert (seen[..., 2] == 1).all()


@pytest.mark.parametrize("kind, pair", [("lines", False), ("circles", False), ("polar_grid", True),
                                        ("triangle_grid", True), ("checkerboard", True), ("dots_hex", True)])
def test_only_grid_patterns_say_their_phase_is_a_pair(ctx, kind, pair):
    phase, seen = probe_pattern(ctx, (40, 40), "phase", pattern=kind, spacing=0.2)
    assert (seen[..., 2] == pair).all()
    assert phase[..., 1].any() == pair                               # G carries the second set


def test_coordinates_run_minus_half_to_half_across_the_long_side_from_the_centre_y_down(ctx):
    coords, seen = probe_pattern(ctx, (200, 100), "coordinates", angle=30.0, offset_x=0.2, zoom=2.0)
    x, y = coords[..., 0], coords[..., 1]
    # pixel centres: the first column is half a pixel in from -0.5, the last half a pixel short of 0.5
    assert x[0, 0] == pytest.approx(-0.5 + 0.5 / 200, abs=1e-6)
    assert x[0, -1] == pytest.approx(0.5 - 0.5 / 200, abs=1e-6)
    assert y[0, 0] == pytest.approx(-0.25 + 0.5 / 200, abs=1e-6)     # top row: y is negative
    assert y[-1, 0] == pytest.approx(0.25 - 0.5 / 200, abs=1e-6)
    assert np.allclose(x[:, 100] + x[:, 99], 0, atol=1e-6)           # origin at the centre
    assert np.allclose(coords[..., 3], 1.0)
    assert (seen[..., 1] == KINDS.index("coordinates")).all()


def pattern_in_coordinates(ctx, size, source, **params):
    """pattern2's Picture, drawn in the Coordinates of `source` ({"module", "params"})."""
    patch = {"format": 1, "instances": [
        {"id": "source1", **source},
        {"id": "pattern2", "module": "pattern", "params": params}],
        "wires": [{"from": ["source1", "coordinates"], "to": ["pattern2", "coordinates"]}]}
    with Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.run_frame()
        return host.read_output("pattern2")


LOOK = dict(pattern="circles", spacing=0.06, weight=0.4, angle=25.0, offset_x=0.1, offset_y=-0.05)


def test_a_pattern_in_another_patterns_coordinates_looks_as_it_does_unplugged(ctx):
    # another Pattern's Coordinates are the canvas's own, whatever that Pattern draws
    other = {"module": "pattern", "params": {"pattern": "radial", "angle": 60.0, "zoom": 3.0}}
    got = pattern_in_coordinates(ctx, (160, 120), other, **LOOK)
    want = host_picture(ctx, 160, 120, **LOOK)
    assert got[..., 3].std() > 0.3
    assert np.abs(got - want).max() < 1e-4


def test_a_pattern_draws_in_the_coordinates_it_is_given(ctx):
    # coordinates scaled by 0.5 and moved 0.05 right: the pattern at zoom 2, its centre 0.1 left
    look = dict(LOOK, offset_x=0.0, offset_y=0.0, angle=0.0)
    got = pattern_in_coordinates(ctx, (160, 120), {"module": "warp", "params": {"scale": 0.5, "shift_x": 0.05}},
                                 **look)
    want = host_picture(ctx, 160, 120, **dict(look, zoom=2.0, offset_x=-0.1))
    assert np.abs(got - want).mean() < 0.005
    assert (np.abs(got - want).max(axis=2) > 0.5).mean() < 0.002


def test_where_the_coordinates_have_no_coverage_the_pattern_uses_the_canvas(ctx):
    warp = {"module": "warp", "params": {"scale": 0.5, "shift_x": 0.05, "coverage": 0.0}}
    got = pattern_in_coordinates(ctx, (160, 120), warp, **LOOK)
    assert np.abs(got - host_picture(ctx, 160, 120, **LOOK)).max() < 1e-4


def test_flow_moves_the_phase_on_by_its_rate(ctx):
    # flow 0.5 cycles/s for 2 s: every fringe has moved on by one
    still, _ = probe_pattern(ctx, (64, 32), "phase", pattern="lines", spacing=0.25)
    flowed, _ = probe_pattern(ctx, (64, 32), "phase", 2.0, pattern="lines", spacing=0.25, flow=0.5)
    assert np.allclose(still[..., 0] - flowed[..., 0], 1.0, atol=1e-4)


def test_an_unwired_input_reads_nothing(ctx):
    with Host((40, 30), ctx=ctx, module_dirs=[TEST_MODULES]) as host:
        host.load_patch({"format": 1, "instances": [{"id": "probe1", "module": "probe"}]})
        host.run_frame()
        assert not host.read_output("probe1").any()
        assert (host.read_output("probe1", "seen")[..., 0] == 0).all()


def test_the_host_can_make_its_own_gl_context(ctx):
    with Host((64, 48)) as host:                     # ctx (the fixture) proved GL 3.3 is here
        assert host.renderer
        host.load_patch(pattern_patch(spacing=0.25))
        host.run_frame()
        assert host.read_output("pattern1")[..., 3].max() == pytest.approx(1.0)


@pytest.mark.parametrize("patch, message", [
    ({"format": PATCH_FORMAT + 1, "instances": []}, f"format {PATCH_FORMAT + 1}"),
    ({"format": 1, "instances": [{"id": "a", "module": "pattern", "version": "9.0.0"}]}, "needs pattern 9.0.0, newer"),
    ({"format": 1, "instances": [{"id": "a", "module": "pattern"}],
      "wires": [{"from": ["a", "picture"], "to": ["a", "beam"]}]}, "unknown input a/beam"),
])
def test_a_patch_the_host_cant_run_fails_clearly(ctx, patch, message):
    with Host((16, 16), ctx=ctx) as host:
        with pytest.raises(ManifestError, match=message):
            host.load_patch(patch)


def test_python_m_lumensynth_renders_a_frame_and_exits(ctx, tmp_path):
    out = tmp_path / "frame.png"
    done = subprocess.run([sys.executable, "-m", "lumensynth", "--size", "64x48", "--out", str(out)], cwd=ROOT,
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    frame = np.asarray(Image.open(out))
    assert frame.shape == (48, 64, 4)
    assert frame[..., 3].max() == 255 and frame[..., 3].min() == 0      # lines on transparent


def test_out_waits_for_the_sources_from_the_patchs_loading_on():
    """Loading a patch opens its sources already: set after it, the wait came too late for the one frame."""
    class Loaded:
        def __init__(self):
            self.receives = types.SimpleNamespace(grace=0.0)

        def load_patch(self, patch):
            self.waits = self.receives.grace
            raise ManifestError("far enough")
    host = Loaded()
    assert lumensynth_main.render_one(host, types.SimpleNamespace(patch=None)) == 1
    assert host.waits > 0


def test_lumensynth_never_imports_magic_moire_studios_python():
    mms = os.path.join(ROOT, "reference")     # Magic Moire Studio's Python, the tests' reference (#561)
    app_modules = {os.path.splitext(f)[0] for f in os.listdir(mms) if f.endswith(".py")}
    for folder, _, files in os.walk(os.path.join(ROOT, "lumensynth")):
        for name in (f for f in files if f.endswith(".py")):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0:
                    names = [node.module]
                else:
                    continue
                for n in names:
                    assert n.split(".")[0] not in app_modules, f"{name} imports {n}"
