"""Resolume plugin seam: the built MoirePattern plugin, driven through its FFGL entry
point (plugMain) the way Resolume does, must draw what the app draws. It's an effect:
it draws its pattern over the clip's picture, blended as the app blends layer B over A,
so effects stacked on one clip are the app's layers.

Needs the built plugin (python tools/build_ffgl.py, which CI runs on Windows first, or set
MOIRE_FFGL_PLUGIN) and an OpenGL 4.1 context, so it skips without them."""
import ctypes
import os
import struct
import sys
import tempfile
import time

import numpy as np
import pytest
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "reference"))     # Magic Moire Studio, the reference (conftest.py adds it too)
os.environ.setdefault("MOIRE_CONFIG_DIR", tempfile.mkdtemp())

moderngl = pytest.importorskip("moderngl")
import blend  # noqa: E402
import moire_studio  # noqa: E402

PLUGIN = os.environ.get("MOIRE_FFGL_PLUGIN") or os.path.join(ROOT, "build", "ffgl", "moire", "Release", "MoirePattern.dll")
FF_GET_INFO, FF_INITIALISE_V2, FF_DEINITIALISE = 0, 34, 2
FF_GET_NUM_PARAMETERS, FF_GET_PARAMETER_NAME, FF_SET_PARAMETER = 4, 5, 8
FF_SET_BEATINFO, FF_GET_PARAM_GROUP, FF_GET_PARAM_DISPLAY_NAME = 38, 50, 51
FF_PROCESS_OPENGL, FF_INSTANTIATE_GL, FF_DEINSTANTIATE_GL = 17, 18, 19
PARAM = {"Pattern": 0, "Spacing": 1, "Weight": 2, "Count": 3, "Spin": 4, "Angle": 5,
         "OffsetX": 6, "OffsetY": 7, "Color": 8, "Color_green": 9, "Color_blue": 10, "Blend": 11,
         "Zoom": 12, "Curl": 13, "Opacity": 14}   # Opacity last: saved compositions keep their params
FOLLOW_SPIN, CLOCKWISE, COUNTERCLOCKWISE = 0, 1, 2


class Host:
    """The few FFGL host calls Resolume makes to draw a source or an effect."""

    def __init__(self, path, width, height, params=PARAM):
        self.params = params
        self.ctx = moderngl.create_standalone_context(require=410)
        self.fbo = self.ctx.simple_framebuffer((width, height), components=4)
        self.fbo.use()
        self.width, self.height = width, height
        self.main = ctypes.CDLL(path).plugMain
        self.main.restype = ctypes.c_void_p
        self.main.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p]
        assert self.result(FF_INITIALISE_V2) == 0                   # FF_SUCCESS
        self._viewport = (ctypes.c_uint32 * 4)(0, 0, width, height)
        self.instance = self.main(FF_INSTANTIATE_GL, ctypes.addressof(self._viewport), None)
        assert self.instance, "InstantiateGL failed (shader didn't compile?)"

    def call(self, code, arg=None, instance=None):
        return self.main(code, arg, instance) or 0

    def result(self, code, arg=None, instance=None):
        """A UIntValue result: the low 32 bits of the returned FFMixed union."""
        return self.call(code, arg, instance) & 0xFFFFFFFF

    def set(self, name, value):
        # SetParameterStruct: uint32 index, then an 8-byte FFMixed holding the float's bits
        buf = ctypes.create_string_buffer(struct.pack("<I4xf4x", self.params[name], float(value)))
        assert self.result(FF_SET_PARAMETER, ctypes.addressof(buf), self.instance) == 0

    def name(self, index):
        return ctypes.string_at(self.call(FF_GET_PARAMETER_NAME, index)).decode()

    def group(self, index):
        out = ctypes.create_string_buffer(64)
        # GetStringStruct: uint32 parameter, then StringBufferStruct (char* address, uint32 maxToWrite)
        buf = ctypes.create_string_buffer(struct.pack("<I4xQI4x", index, ctypes.addressof(out), 63))
        assert self.result(FF_GET_PARAM_GROUP, ctypes.addressof(buf)) == 0
        return out.value.decode()

    def display(self, index):
        """The label Resolume shows for a parameter (an instance's)."""
        out = ctypes.create_string_buffer(64)
        buf = ctypes.create_string_buffer(struct.pack("<I4xQI4x", index, ctypes.addressof(out), 63))
        assert self.result(FF_GET_PARAM_DISPLAY_NAME, ctypes.addressof(buf), self.instance) == 0
        return out.value.decode()

    def beat(self, bpm, bar_phase):
        """What Resolume sends every frame: tempo, and how far through the bar it is (0..1)."""
        buf = ctypes.create_string_buffer(struct.pack("<ff", bpm, bar_phase))
        assert self.result(FF_SET_BEATINFO, ctypes.addressof(buf), self.instance) == 0

    def draw(self, picture=None):
        """One frame, as uint8 RGBA, top row first. picture: an effect's input (uint8 RGBA,
        top row first), as Resolume passes the clip's frame."""
        tex = keep = None
        if picture is None:
            gl = struct.pack("<I4xQI4x", 0, 0, self.fbo.glo)       # no inputs, null array, host FBO
        else:
            tex = self.ctx.texture((self.width, self.height), 4, np.ascontiguousarray(picture[::-1]).tobytes())
            # FFGLTextureStruct: width, height, hardware width, hardware height, GL handle
            keep = ctypes.create_string_buffer(struct.pack("<5I", self.width, self.height, self.width,
                                                           self.height, tex.glo))
            inputs = (ctypes.c_void_p * 1)(ctypes.addressof(keep))
            gl = struct.pack("<I4xQI4x", 1, ctypes.addressof(inputs), self.fbo.glo)
        self.fbo.use()
        self.fbo.clear()
        buf = ctypes.create_string_buffer(gl)
        assert self.result(FF_PROCESS_OPENGL, ctypes.addressof(buf), self.instance) == 0
        self.ctx.finish()
        rgba = np.frombuffer(self.fbo.read(components=4), np.uint8).reshape(self.height, self.width, 4)
        if tex:
            tex.release()
        return rgba[::-1].copy()

    def close(self):
        self.main(FF_DEINSTANTIATE_GL, None, self.instance)
        self.call(FF_DEINITIALISE)
        self.ctx.release()


@pytest.fixture
def host():
    if not os.path.exists(PLUGIN):
        pytest.skip(f"plugin not built: {PLUGIN}")
    try:
        h = Host(PLUGIN, 256, 256)
    except moderngl.Error as e:
        pytest.skip(f"no OpenGL 4.1 context: {e}")
    yield h
    h.close()


def picture(rgba):
    """A whole frame of one colour, uint8 RGBA (0..1 floats in)."""
    return np.tile(np.round(np.asarray(rgba) * 255).astype(np.uint8), (256, 256, 1))


BLACK, CLEAR = picture((0, 0, 0, 1)), picture((0, 0, 0, 0))


def pattern(host, **params):
    """Sets the plugin's parameters: still white lines blended Alpha (over), plus params."""
    for name, value in {"Pattern": 2, "Spacing": 24, "Weight": 0.5, "Count": 12, "Spin": 0, "Angle": 0,
                        "OffsetX": 0, "OffsetY": 0, "Color": 1, "Color_green": 1, "Color_blue": 1,
                        "Blend": 0, "Zoom": 1, "Curl": FOLLOW_SPIN, "Opacity": 1, **params}.items():
        host.set(name, value)


def test_plugin_describes_itself_as_the_moire_pattern_effect(host):
    info = ctypes.string_at(host.call(FF_GET_INFO), 32)
    assert info[8:12] == b"MMPE"                                 # not the old source's MMSP
    assert info[12:28].rstrip(b"\0") == b"Moire Pattern"
    assert struct.unpack_from("<I", info, 28)[0] == 0           # FF_EFFECT
    assert host.result(FF_GET_NUM_PARAMETERS) == len(PARAM)
    assert [host.name(i) for i in range(len(PARAM))] == list(PARAM)


def test_colour_and_opacity_have_readable_labels(host):
    # the names (and so the OSC addresses) stay as they were; only what Resolume shows changes
    assert [host.display(PARAM[n]) for n in ("Color", "Color_green", "Color_blue", "Opacity")] ==         ["Color red", "Color green", "Color blue", "Opacity"]


def test_plugin_draws_the_apps_pattern_over_the_clip(host):
    pattern(host)                                                    # white concentric circles

    frame = host.draw(BLACK)

    app = moire_studio.render_pattern("circles", 256, 24.0, 0.5, 12, 256)
    assert (frame[..., 3] == 255).all()                             # the clip is opaque, so the result is
    assert np.abs(frame[..., 0] / 255.0 - app).mean() < 0.01


def test_on_a_transparent_clip_it_is_the_pattern_alone(host):
    pattern(host)

    frame = host.draw(CLEAR)

    app = moire_studio.render_pattern("circles", 256, 24.0, 0.5, 12, 256)
    assert np.abs(frame[..., 3] / 255.0 - app).mean() < 0.01


@pytest.mark.parametrize("mode", blend.MODES)
def test_blend_modes_are_the_apps_with_the_clip_as_layer_a(host, mode):
    orange = (1.0, 0.5, 0.0, 1.0)
    pattern(host, Color=0.2, Color_green=0.6, Color_blue=1.0, Blend=blend.MODES.index(mode))

    frame = host.draw(picture(orange)).astype(np.float32)

    lines = moire_studio.render_pattern("circles", 256, 24.0, 0.5, 12, 256)
    want = blend.blend_np(np.ones_like(lines), lines, "#ff8000", "#3399ff", mode).astype(np.float32)
    assert np.abs(frame - want).mean() / 255 < 0.01


@pytest.mark.parametrize("mode", blend.MODES)
def test_opacity_is_the_apps_colour_alpha(host, mode):
    orange = (1.0, 0.5, 0.0, 1.0)
    pattern(host, Color=0.2, Color_green=0.6, Color_blue=1.0, Opacity=0.5, Blend=blend.MODES.index(mode))

    frame = host.draw(picture(orange)).astype(np.float32)

    lines = moire_studio.render_pattern("circles", 256, 24.0, 0.5, 12, 256)
    want = blend.blend_np(np.ones_like(lines), lines, "#ff8000", "#3399ff80", mode).astype(np.float32)
    assert np.abs(frame - want).mean() / 255 < 0.01


def test_two_stacked_effects_make_the_apps_two_layer_moire(host):
    # the differentiator: one clip, two Moire Pattern effects, Difference, on black
    pattern(host, Pattern=4, Count=36)                                       # radial lines, white
    first = host.draw(BLACK)
    pattern(host, Pattern=2, Spacing=18, Blend=blend.MODES.index("difference"))
    stacked = host.draw(first)

    radial = moire_studio.render_pattern("radial", 256, 24.0, 0.5, 36, 256)
    circles = moire_studio.render_pattern("circles", 256, 18.0, 0.5, 1, 256)
    want = blend.blend_np(radial, circles, "#ffffff", "#ffffff", "difference", "black")
    assert np.abs(stacked[..., :3].astype(np.float32) - want).mean() / 255 < 0.02


def spiral_on_black(host, **extra):
    pattern(host, Pattern=5, Count=3, **extra)
    return host.draw(BLACK)[..., 0] / 255.0


def spiral(bend, zoom=1.0):
    return moire_studio.render_pattern("spiral", 256, 24.0, 0.5, 3, 256, zoom=zoom, bend=bend)


def test_zoom_scales_the_pattern(host):
    frame = spiral_on_black(host, Zoom=2.5, Curl=COUNTERCLOCKWISE)
    assert np.abs(frame - spiral(1.0, zoom=2.5)).mean() < 0.01


@pytest.mark.parametrize("curl, bend", [(CLOCKWISE, -1.0), (COUNTERCLOCKWISE, 1.0)])
def test_fixed_curl_bends_the_arms_that_way(host, curl, bend):
    # a counterclockwise spin, which a following curl would trail (bend 1), too slow to turn the
    # spiral: the first frame turns it by the spin times the wall-clock time since the instance was
    # made, and at -20 deg/s a loaded machine's 0.1 s was 0.017 off (#692). Measured: 0.0001 at
    # any delay, against 0.50 for the other curl.
    assert np.abs(spiral_on_black(host, Curl=curl, Spin=-0.001) - spiral(bend)).mean() < 0.01


# Following the spin the arms trail half a turn at the frame's edge, as the app's do: the
# 3-arm spiral at 24 px has 128 / 72 = 1.78 turns of its own out to the edge of 256 x 256.
TRAIL = 0.5 / (128 / 72)


def test_follow_spin_starts_trailing_the_spin_without_winding_round(host):
    # the first frame knows the spin: a clockwise one is trailed at once (as the app opens)
    assert np.abs(spiral_on_black(host, Spin=0.001) - spiral(-TRAIL)).mean() < 0.01


def turned_spiral(degrees, bend):
    """The app's 3-arm spiral, curled by bend and turned clockwise by degrees."""
    big = 368                                        # covers 256 x 256 at any turn
    a = moire_studio.pattern_u8("spiral", big, 24.0, 0.5, 3, 256, bend=bend)
    return moire_studio.layer_frame(Image.fromarray(a, "L"), big, 0, 0, 256, 256, degrees)


@pytest.mark.timing      # reads the plugin half a second of wall-clock time on: a loaded machine draws late
def test_reversed_spin_eases_a_following_spiral_round(host):
    # A clockwise spin, then Spin -90: the arms come round on an S-curve over 5 s, f = -1 + 2 * smoothstep(u / 5),
    # and the spiral turns at -90 f deg/s: at first it carries on clockwise, so half a second
    # on it has turned 90 (u - 10 (s^3 - s^4 / 2)) = ~44 deg (s = u / 5), not back 45.
    # It opens at Spin 0.001, not 90: both trail the arms clockwise (the ease only reads the spin
    # now and the arms), but the first frame turns by the spin times the time since the instance
    # was made, shader compile included: 52 ms of it was 4.7 deg at 90, 0.080 off (#615, #692).
    spiral_on_black(host, Spin=0.001)
    host.set("Spin", -90)
    start = time.perf_counter()
    while time.perf_counter() - start < 0.5:
        time.sleep(0.02)
        u = time.perf_counter() - start               # the frame's time: the plugin reads its clock as
        frame = host.draw(BLACK)[..., 0] / 255.0      # it starts the draw, not once it's read back
    s = u / 5
    eased, instant = 90 * (u - 10 * (s ** 3 - s ** 4 / 2)), -90 * u
    bend = (-1 + 2 * s * s * (3 - 2 * s)) * TRAIL
    assert np.abs(frame - turned_spiral(eased, bend)).mean() < 0.05
    assert np.abs(frame - turned_spiral(instant, bend)).mean() > 0.2


def test_a_clip_left_undrawn_comes_back_without_jumping_round(host):
    # Resolume stops drawing a clip it isn't showing, and the next frame's deltaTime is the whole
    # gap: the spin steps by at most 0.1 s of it, as the curl does, so half a second at 90 deg/s
    # moves the spiral 9 deg (the first frame's 9 at most besides), not 45 (#615).
    spiral_on_black(host, Spin=90, Curl=CLOCKWISE)
    time.sleep(0.5)
    frame = host.draw(BLACK)[..., 0] / 255.0
    off = min(np.abs(frame - turned_spiral(degrees, -1.0)).mean() for degrees in np.arange(0, 18.5, 0.5))
    assert off < 0.02
    assert np.abs(frame - turned_spiral(45, -1.0)).mean() > 0.2
