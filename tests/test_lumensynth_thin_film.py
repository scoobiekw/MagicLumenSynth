"""Thin film (#763): a draining, swirling soap film's optical path difference, for Interference's
Path, through the headless Host. The spec (the issue's Acceptance): the path difference is
2 x 1.33 x thickness, as a grey picture in micrometres (Interference's default Path scale, 1000 nm,
reads it in nm); Drain thins the top along the Gravity angle; with Swirl and the stir at 0 the
film is a smooth wedge, and Swirl adds structure at the Scale set; a field into Swirl (the Stir
field) stirs it only where it is bright; the stir point is a vortex centred on Stir X/Y; the film
loops over 1/Speed minutes and stands still at Speed 0; and the TouchOSC export draws Stir X/Y as
one XY pad."""
import os
import sys
import xml.etree.ElementTree as ET
import zlib

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 160, 90
N_FILM = 1.33
STILL = {"swirl": 0.0, "stir_strength": 0.0}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def render(ctx, params=None, t=0.0, size=(W, H), field=None, depth=1.0):
    """Thin film's path (nm per pixel, from its grey picture in micrometres) and its alpha.
    `field` is (module, output port, params) wired into Swirl at `depth`."""
    patch = {"format": 1, "instances": [{"id": "film", "module": "thin_film", "seed": 7,
                                        "params": dict(params or {}), "depth": {"swirl": depth}}],
             "wires": []}
    if field:
        module, out, sp = field
        patch["instances"].append({"id": "stir_src", "module": module, "params": sp})
        patch["wires"].append({"from": ["stir_src", out], "to": ["film", "swirl"]})
    with Host(size, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.set_time(t)
        host.run_frame()
        picture = host.read_output("film")
    return picture[..., 0] * 1000.0, picture[..., 3]


def frame_xy(size=(W, H)):
    """Pixel centres in frame heights from the centre, y down."""
    w, h = size
    x = (np.arange(w) + 0.5 - w / 2) / h
    y = (np.arange(h) + 0.5 - h / 2) / h
    return np.meshgrid(x, y)


def wedge(thickness, drain, angle_deg=0.0, size=(W, H)):
    """The spec's smooth wedge: thickness x (1 + drain x s), s from -1 at the frame's highest point
    to 1 at its lowest along gravity (0 deg: down the frame, positive turning it clockwise)."""
    x, y = frame_xy(size)
    a = np.radians(angle_deg)
    down = np.array([-np.sin(a), np.cos(a)])
    reach = 0.5 * (abs(down[0]) * size[0] / size[1] + abs(down[1]))
    s = (x * down[0] + y * down[1]) / reach
    return np.maximum(thickness * (1 + drain * s), 0.0)


def test_thickness_sets_the_mean_path_difference_and_the_picture_is_opaque(ctx):
    for thickness, drain in ((300.0, 0.0), (450.0, 0.6), (800.0, 1.0)):
        path, alpha = render(ctx, {**STILL, "thickness": thickness, "drain": drain})
        assert path.mean() == pytest.approx(2 * N_FILM * thickness, rel=2e-3)
        assert (alpha == 1.0).all()


def test_with_swirl_and_stir_at_zero_the_film_is_the_smooth_wedge(ctx):
    for angle in (0.0, 90.0, -30.0):
        path, _ = render(ctx, {**STILL, "thickness": 500.0, "drain": 0.8, "gravity_angle": angle})
        assert path == pytest.approx(2 * N_FILM * wedge(500.0, 0.8, angle), abs=1.0)


def test_drain_thins_the_top_along_the_gravity_angle(ctx):
    path, _ = render(ctx, {**STILL, "thickness": 500.0, "drain": 0.7})
    rows = path.mean(axis=1)
    assert rows[0] < rows[H // 2] < rows[-1]                        # 0 deg: thin at the top
    assert rows[-1] - rows[0] == pytest.approx(2 * N_FILM * 500 * 0.7 * 2 * (H - 1) / H, rel=0.01)
    path, _ = render(ctx, {**STILL, "thickness": 500.0, "drain": 0.7, "gravity_angle": 90.0})
    cols = path.mean(axis=0)
    assert cols[0] > cols[W // 2] > cols[-1]                        # turned clockwise: down is the left
    even, _ = render(ctx, {**STILL, "thickness": 500.0, "drain": 0.0})
    assert even == pytest.approx(np.full((H, W), 2 * N_FILM * 500), abs=1.0)


def structure(path, thickness, drain):
    """What the swirl adds to the wedge: its rms (nm) and its typical size, the reciprocal of its
    power spectrum's mean spatial frequency (in frame heights)."""
    h, w = path.shape
    rest = path - 2 * N_FILM * wedge(thickness, drain, size=(w, h))
    power = np.abs(np.fft.rfft2(rest - rest.mean())) ** 2
    f = np.hypot(np.fft.rfftfreq(w)[None, :] * h, np.fft.fftfreq(h)[:, None] * h)     # cycles a frame height
    return rest.std(), power.sum() / (power * f).sum()


def test_swirl_adds_structure_at_the_scale_set(ctx):
    base = {"thickness": 500.0, "drain": 0.6, "stir_strength": 0.0, "swirl": 0.5}
    sizes = {}
    for scale in (0.05, 0.1, 0.2):
        amount, sizes[scale] = structure(render(ctx, {**base, "scale": scale}, size=(640, 360))[0], 500.0, 0.6)
        assert amount > 30.0                                        # nm: visible against the wedge
    assert sizes[0.05] < sizes[0.1] < sizes[0.2]
    for scale in (0.05, 0.1):                                       # (larger ones are cut off by the frame)
        assert 0.6 * scale < sizes[scale] < 1.6 * scale
    assert sizes[0.2] / sizes[0.05] > 2.0


def test_the_stir_field_adds_swirl_only_where_it_is_bright(ctx):
    # a field 0 on the left half, 1 on the right (phase_source's seam: whole cycles from just right of the middle)
    params = {"thickness": 500.0, "drain": 0.6, "swirl": 0.0, "stir_strength": 0.0, "scale": 0.15}
    path, _ = render(ctx, params, field=("phase_source", "phase", {"seam": 1.0}))
    smooth = 2 * N_FILM * wedge(500.0, 0.6)
    assert path[:, : W // 2] == pytest.approx(smooth[:, : W // 2], abs=1.0)
    assert np.abs(path[:, W // 2 + 2:] - smooth[:, W // 2 + 2:]).mean() > 20.0
    dark, _ = render(ctx, params, field=("phase_source", "phase", {"seam": 0.0}))
    assert dark == pytest.approx(smooth, abs=1.0)


def vortex_centre(ctx, x, y):
    """Where the stir point changes the film: the centroid of the change, in pixels."""
    base = {"thickness": 500.0, "drain": 1.0, "swirl": 0.0, "stir_x": x, "stir_y": y, "stir_size": 0.12}
    still, _ = render(ctx, {**base, "stir_strength": 0.0})
    turned, _ = render(ctx, {**base, "stir_strength": 0.5})
    change = np.abs(turned - still)
    assert change.max() > 100.0
    rows, cols = np.mgrid[0:H, 0:W] + 0.5
    return (change * cols).sum() / change.sum(), (change * rows).sum() / change.sum()


def test_the_stir_point_makes_a_vortex_centred_on_stir_x_y_that_moves_with_it(ctx):
    for x, y in ((0.5, 0.5), (0.3, 0.4), (0.7, 0.6)):
        cx, cy = vortex_centre(ctx, x, y)
        assert cx == pytest.approx(x * W, abs=1.5) and cy == pytest.approx(y * H, abs=1.5)


def test_the_stir_point_turns_clockwise_for_a_positive_strength(ctx):
    # A wedge thin at the top, turned clockwise a quarter turn about the centre (strength 1/6 is a
    # quarter turn where the falloff is 1): the thin side comes round to the right, where a
    # clockwise turn takes the top.
    base = {"thickness": 500.0, "drain": 1.0, "swirl": 0.0, "stir_size": 1.0}
    path, _ = render(ctx, {**base, "stir_strength": 1 / 6}, size=(90, 90))
    middle = path[40:50]
    assert middle[:, 50:55].mean() < middle[:, 35:40].mean()


def test_the_film_loops_over_one_over_speed_minutes_and_is_still_at_speed_zero(ctx):
    moving = {"thickness": 500.0, "drain": 0.6, "swirl": 0.6, "speed": 2.0}       # a loop every 30 s
    start, _ = render(ctx, moving, t=3.0)
    assert render(ctx, moving, t=33.0)[0] == pytest.approx(start, abs=0.5)
    assert np.abs(render(ctx, moving, t=10.0)[0] - start).mean() > 10.0         # in between, it moves
    assert np.abs(render(ctx, moving, t=3.5)[0] - start).mean() < np.abs(render(ctx, moving, t=10.0)[0] - start).mean()
    still = {**moving, "speed": 0.0}
    assert render(ctx, still, t=0.0)[0] == pytest.approx(render(ctx, still, t=12.0)[0], abs=1e-6)


def test_the_soap_film_patch_draws_soap_film_colours_with_a_dark_thin_top(ctx):
    """The bundled patch: Thin film into Interference in white light, with the half wave a soap
    film's front surface adds on reflection as Path offset, so the thinnest film at the top is
    dark and the thicker film below it is coloured."""
    doc = bundled.read("Soap film: a draining, swirling thin film")
    doc["canvas"] = [W, H]
    for i in doc["instances"]:
        if i["module"] == "thin_film":
            i["params"]["swirl"] = 0.0
    with Host((W, H), ctx=ctx) as host:
        host.load_patch(doc)
        host.set_time(1.0)
        host.run_frame()
        film = next(i["id"] for i in doc["instances"] if i["module"] == "interference")
        picture = host.read_output(film)
    luma = picture[..., :3] @ np.array([0.2126, 0.7152, 0.0722])
    assert luma[:3].mean() < 0.35 * luma.mean()                     # the black film at the top
    chroma = picture[..., :3].max(axis=-1) - picture[..., :3].min(axis=-1)
    assert np.percentile(chroma[H // 4:], 75) > 0.15                # colours below it


def test_the_touchosc_export_draws_stir_x_and_y_as_one_xy_pad(ctx):
    doc = bundled.read("Soap film: a draining, swirling thin film")
    film = next(i["id"] for i in doc["instances"] if i["module"] == "thin_film")
    with Host((96, 54), ctx=ctx) as host:
        host.load_patch(doc)
        blob, _ = touchosc_export.for_patch(host.patch(), dict(host.graph.instances), "Soap film")
    pads = [n for n in ET.fromstring(zlib.decompress(blob)).iter("node") if n.get("type") == "XY"]
    addresses = [{"".join(x.findtext("value") or "" for x in m.findall("path/partial")) for m in n.iter("osc")}
                 for n in pads]
    want = (f"/lumensynth/{film}/stir_x/norm", f"/lumensynth/{film}/stir_y/norm")
    assert any(all(a in found for a in want) for found in addresses), addresses
