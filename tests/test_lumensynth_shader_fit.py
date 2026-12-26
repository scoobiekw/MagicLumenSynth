"""A Shadertoy shader that scales the canvas by its height alone reads its picture as if it were
square: on a 16:9 canvas the picture is squeezed into the left 56% and its right-hand edge smeared
over the rest (the user's Rainier Mood, 2026-12-25). The host finds that as it loads one, however it
came in, and fits the picture to the canvas's width (shader_host.fits)."""
import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

pytest.importorskip("moderngl")
from gl_context import standalone_context  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from lumensynth.shader_host import set_uniform  # noqa: E402
from test_lumensynth_shaders import srgb8  # noqa: E402

W, H = 160, 90
ACROSS = "void mainImage(out vec4 c, in vec2 f) { c = vec4(f.x / iResolution.x, 0.2, 0.2, 1.0); }"
BY_HEIGHT = """void mainImage(out vec4 c, in vec2 f)
{
    vec2 uv = f / iResolution.y;
    c = vec4(texture(iChannel0, uv - 0.002 * sin(uv.yx * 9.0)).rgb, 1.0);
}"""
BY_SIZE = "void mainImage(out vec4 c, in vec2 f) { c = texture(iChannel0, f / iResolution.xy); }"
STREAK = "void mainImage(out vec4 c, in vec2 f) { c = texture(iChannel0, vec2(1.0, f.y / iResolution.y)); }"
THROUGH = "void mainImage(out vec4 c, in vec2 f) { c = texelFetch(iChannel0, ivec2(f), 0); }"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def across(ctx, folder, tabs, **params):
    """The red along the middle row of `tabs` over a picture whose red is 0 at the left, 1 at the right."""
    for name, code in (("Across", {"Image": ACROSS}), ("Tried", tabs)):
        (folder / f"{name}.json").write_text(json.dumps({"name": name, "shadertoy_tabs": code}))
    with Host((W, H), ctx=ctx, shader_dirs=[str(folder)]) as host:
        host.load_patch({"format": 3, "instances": [{"id": "a", "module": "shadertoy_across"},
                                                    {"id": "x", "module": "shadertoy_tried", "params": params}],
                         "wires": [{"from": ["a", "picture"], "to": ["x", "iChannel0"]}]})
        for t in (0.1, 0.2):
            host.set_time(t)
            host.run_frame()
        assert not host.graph.instances["x"].error
        return srgb8(host.read_output("x"))[H // 2, :, 0] / 255


STRAIGHT = np.linspace(0, 1, W)


def test_a_shader_that_scales_by_height_alone_shows_its_whole_picture_across_the_canvas(ctx, tmp_path):
    assert np.abs(across(ctx, tmp_path, {"Image": BY_HEIGHT}) - STRAIGHT).max() < 0.03


def test_so_does_one_whose_buffer_reads_the_picture_and_whose_image_reads_the_buffer(ctx, tmp_path):
    red = across(ctx, tmp_path, {"Buffer A": BY_HEIGHT, "Image": THROUGH},
                 **{"buffer_a.iChannel0": "input", "image.iChannel0": "Buffer A"})
    assert np.abs(red - STRAIGHT).max() < 0.03


def test_a_shader_that_already_fits_is_left_as_it_is(ctx, tmp_path):
    assert np.abs(across(ctx, tmp_path, {"Image": BY_SIZE}) - STRAIGHT).max() < 0.01


def test_one_that_smears_its_edge_on_purpose_still_does(ctx, tmp_path):
    """Fitting the width doesn't cure it, so it isn't that fault."""
    assert across(ctx, tmp_path, {"Image": STREAK}).min() > 0.97


def test_a_driver_that_keeps_one_item_of_the_fit_gets_one():
    """Mesa keeps an array only up to the last item the shader reads (set_uniform)."""
    class Kept:
        array_length, value = 1, None

    kept = Kept()
    set_uniform({"lumen_fit": kept}, "lumen_fit", [(0.5625, 1.0)] * 4)
    assert kept.value == (0.5625, 1.0)
