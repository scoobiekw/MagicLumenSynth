"""Resolume plugin shader seam: resolume/MoirePattern.frag, compiled and drawn on the GPU,
must match the app's NumPy renderer pattern for pattern.

Needs an OpenGL 4.1 context (moderngl): it skips without one, except on CI, where REQUIRE_GL makes that a failure."""
import math
import os
import sys
import tempfile

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "reference"))     # Magic Moire Studio, the reference (conftest.py adds it too)
os.environ.setdefault("MOIRE_CONFIG_DIR", tempfile.mkdtemp())   # importing the app reads settings

pytest.importorskip("moderngl")
import moire_studio  # noqa: E402
from gl_context import standalone_context  # noqa: E402

# What the FFGL quickstart prepends for an effect: the version, output, default uniforms,
# the clip's picture and one uniform per parameter.
HEADER = """#version 410 core
out vec4 fragColor;
uniform vec2 resolution;
in vec2 i_uv;
uniform sampler2D inputTexture;
uniform float time;
uniform float Pattern;
uniform float Spacing;
uniform float Weight;
uniform float Count;
uniform float Spin;
uniform float Angle;
uniform float OffsetX;
uniform float OffsetY;
uniform vec3 Color;
uniform float Opacity;
uniform float Blend;
uniform float Zoom;
uniform float Curl;
"""
VERTEX = """#version 410 core
out vec2 i_uv;
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
    i_uv = p;
}
"""
KINDS = list(moire_studio.PATTERNS)


def plugin_shader(frag):
    """The shader source CMake embeds: the shared fields, then the plugin's own .frag."""
    parts = []
    for path in (("shaders", "MoireField.glsl"), ("resolume", frag)):
        with open(os.path.join(ROOT, *path), encoding="utf-8") as f:
            parts.append(f.read())
    return "\n".join(parts)


@pytest.fixture(scope="module")
def gpu():
    ctx = standalone_context(410)
    prog = ctx.program(vertex_shader=VERTEX, fragment_shader=HEADER + plugin_shader("MoirePattern.frag"))
    vao = ctx.vertex_array(prog, [])
    ctx.texture((1, 1), 4, bytes(4)).use(0)          # a transparent clip: the pattern alone
    yield ctx, prog, vao
    ctx.release()


def draw(gpu, width, height, **params):
    """Coverage (alpha, 0..1) the plugin draws, top row first."""
    ctx, prog, vao = gpu
    fbo = ctx.simple_framebuffer((width, height), components=4, dtype="f4")
    fbo.use()
    fbo.clear()
    values = {"resolution": (float(width), float(height)), "Color": (1.0, 1.0, 1.0), "Opacity": 1.0, "Blend": 0.0,
              "Rotation": 0.0, "OffsetX": 0.0, "OffsetY": 0.0, "Zoom": 1.0, "Bend": 1.0, **params}
    for name, v in values.items():
        if name in prog:
            prog[name].value = v
    vao.render(vertices=3)
    rgba = np.frombuffer(fbo.read(components=4, dtype="f4"), np.float32).reshape(height, width, 4)
    fbo.release()
    return rgba[::-1, :, 3]


@pytest.mark.parametrize("kind", KINDS)
def test_every_pattern_matches_the_app(gpu, kind):
    size, P, duty, n = 256, 24.0, 0.5, 12
    plugin = draw(gpu, size, size, Pattern=float(KINDS.index(kind)), Spacing=P, Weight=duty, Count=float(n))
    app = moire_studio.render_pattern(kind, size, P, duty, n, size)

    diff = np.abs(plugin - app)
    assert diff.mean() < 0.02
    assert (diff > 0.5).mean() < 0.005       # only the odd anti-aliased edge pixel may disagree


def test_rotation_and_offset_match_the_apps_png_frames(gpu):
    width, height = 320, 200
    L = {"kind": "spiral", "period": 30.0, "duty": 0.4, "count": 3, "x": 48, "y": -30, "curl": "ccw"}  # Bend 1
    angle = 37.0
    img, big, ox, oy = moire_studio.layer_canvas(L, width, height)
    app = moire_studio.layer_frame(img, big, ox, oy, width, height, angle)

    plugin = draw(gpu, width, height, Pattern=float(KINDS.index("spiral")), Spacing=30.0, Weight=0.4, Count=3.0,
                  Rotation=math.radians(angle), OffsetX=48 / (width / 2), OffsetY=-30 / (height / 2))

    diff = np.abs(plugin - app)
    assert diff.mean() < 0.03
    assert (diff > 0.5).mean() < 0.01


@pytest.mark.parametrize("kind", ["spiral", "log_spiral", "zone_plate", "dots_hex", "wavy_lines"])
@pytest.mark.parametrize("bend", [-1.0, 0.4])
def test_zoom_and_curl_match_the_app(gpu, kind, bend):
    # Zoom is the plugin's parameter; Bend (the spiral curl, eased) is set by the plugin each frame
    size, P, duty, n = 256, 24.0, 0.5, 12
    plugin = draw(gpu, size, size, Pattern=float(KINDS.index(kind)), Spacing=P, Weight=duty, Count=float(n),
                  Zoom=1.7, Bend=bend)
    app = moire_studio.render_pattern(kind, size, P, duty, n, size, zoom=1.7, bend=bend)

    diff = np.abs(plugin - app)
    assert diff.mean() < 0.02
    assert (diff > 0.5).mean() < 0.005
