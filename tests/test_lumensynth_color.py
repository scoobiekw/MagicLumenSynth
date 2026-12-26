"""The Color module through the headless Host (MagicLumenSynth, #89): an Effect that grades a
picture in one fixed order, levels -> RGB gain/offset -> HSV -> brightness/contrast/gamma ->
tint -> posterize/threshold -> invert -> channel swap, on the picture's colour as displayed
(sRGB), leaving alpha alone; the host's Mix blends the grade over the input in linear light. At its defaults it passes the picture through.

The input is the swatch test module: one colour given in sRGB at an alpha. Outputs are read back
the same way: un-premultiplied and encoded to sRGB, so the numbers here are what a performer sees."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as h:
        h.load_patch({"format": 3,
                      "instances": [{"id": "swatch1", "module": "swatch"}, {"id": "color1", "module": "color"}],
                      "wires": [{"from": ["swatch1", "picture"], "to": ["color1", "picture"]}]})
        yield h


def srgb(linear):
    c = np.clip(np.asarray(linear, dtype=float), 0, None)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def graded(host, rgb, a=1.0, **params):
    """The Color module's output for an input of sRGB `rgb` at alpha `a`, with `params` set (all
    else at its defaults): (sRGB r, g, b, alpha)."""
    for k, v in zip("rgba", (*rgb, a)):
        host.apply_control_message(f"/lumensynth/swatch1/{k}", [v])
    for k, v in params.items():
        host.apply_control_message(f"/lumensynth/color1/{k}", v if isinstance(v, list) else [v])
    host.set_time(host.time + 10)           # every glide done
    host.run_frame()
    out = host.read_output("color1")[0, 0]
    alpha = float(out[3])
    return (*srgb(out[:3] / alpha).tolist(), alpha)


def close(got, want, tol=2e-3):
    return np.allclose(got, want, atol=tol)


def test_the_defaults_pass_the_picture_through(host):
    assert close(graded(host, (0.2, 0.5, 0.8), 0.5), (0.2, 0.5, 0.8, 0.5))


def test_the_defaults_pass_light_brighter_than_1_through(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch({"format": 3,
                         "instances": [{"id": "flat1", "module": "flat", "params": {"level": 2.0}},
                                       {"id": "color1", "module": "color"}],
                         "wires": [{"from": ["flat1", "picture"], "to": ["color1", "picture"]}]})
        host.run_frame()
        assert np.allclose(host.read_output("color1")[0, 0], (2.0, 2.0, 2.0, 1.0), atol=1e-3)
        host.apply_control_message("/lumensynth/color1/invert", [1])
        host.apply_control_message("/lumensynth/color1/mix", [0])
        host.set_time(10)
        host.run_frame()
        assert np.allclose(host.read_output("color1")[0, 0], (2.0, 2.0, 2.0, 1.0), atol=1e-3)


def test_levels_stretch_and_gamma(host):
    assert close(graded(host, (0.25, 0.5, 0.75), in_black=0.25, in_white=0.75)[:3], (0, 0.5, 1))
    assert close(graded(host, (0.25, 0.25, 0.25), in_black=0, in_white=1, levels_gamma=2.0)[:3], [0.5] * 3)
    assert close(graded(host, (0.5, 0.5, 0.5), levels_gamma=1, out_black=0.2, out_white=0.6)[:3], [0.4] * 3)


def test_gain_doubles_red_and_offset_lifts(host):
    assert close(graded(host, (0.25, 0.5, 0.5), gain_r=2.0)[:3], (0.5, 0.5, 0.5))
    assert close(graded(host, (0.25, 0.5, 0.5), gain_r=1.0, offset_b=0.25)[:3], (0.25, 0.5, 0.75))


def test_a_hue_shift_of_120_degrees_maps_red_to_green(host):
    assert close(graded(host, (1, 0, 0), hue_shift=120)[:3], (0, 1, 0))


def test_hue_shift_is_none_at_the_bottom_and_an_old_patchs_negative_one_is_the_same_colour(host):
    """The user, 2026-12-25: "no rotation at bottom of fader instead of halfway". It ran -180 to 180:
    a patch or an OSC sender with -120 means 240, which looks the same."""
    p = host.graph.instances["color1"].manifest.parameter("hue_shift")
    assert p.range == (0, 360) and p.default == 0
    assert close(graded(host, (1, 0, 0), hue_shift=-120)[:3], (0, 0, 1))
    values = host.graph.instances["color1"].values
    assert values.targets["hue_shift"] == 240
    for sent, kept in ((-180, 180), (360, 360), (0, 0), (400, 40)):
        host.apply_control_message("/lumensynth/color1/hue_shift", [sent])
        assert values.targets["hue_shift"] == kept
    host.apply_control_message("/lumensynth/color1/hue_shift/norm", [0.0])
    assert values.targets["hue_shift"] == 0


def test_an_lfo_takes_the_hue_right_round_from_the_bottom(host):
    """With no rotation at the end of the range, half an LFO's swing would stand still there."""
    host.apply_control_message("/lumensynth/color1/hue_shift", [0])
    for name, value in (("shape", "sine"), ("depth", 1.0)):
        assert host.apply_control_message(f"/lumensynth/color1/hue_shift/mod/{name}", [value])
    values = host.graph.instances["color1"].values
    p, mod = values.manifest.parameter("hue_shift"), values.mods["hue_shift"]
    try:
        seen = []
        for swing in (-0.5, -0.25, 0, 0.25, 0.49):
            mod.value = lambda clock, swing=swing: swing
            seen.append(round(values.modulated(p, 0.0), 1))
    finally:
        host.apply_control_message("/lumensynth/color1/hue_shift/mod/shape", ["off"])
    assert seen == [180, 270, 0, 90, 176.4]


def test_a_hue_whose_range_is_narrowed_stops_at_its_ends(host):
    """Only the whole circle's ends meet: a Range of a part of it holds what passes them."""
    values = host.graph.instances["color1"].values
    p = values.manifest.parameter("hue_shift")
    assert values.set_range("hue_shift", [0, 90])
    try:
        for sent, kept in ((100, 90), (-300, 60), (-20, 90)):
            host.apply_control_message("/lumensynth/color1/hue_shift", [sent])
            assert values.targets["hue_shift"] == kept
        assert host.apply_control_message("/lumensynth/color1/hue_shift/mod/shape", ["sine"])
        host.apply_control_message("/lumensynth/color1/hue_shift/mod/depth", [1.0])
        values.mods["hue_shift"].value = lambda clock: 0.5
        assert values.modulated(p, 80.0) == 90
    finally:
        host.apply_control_message("/lumensynth/color1/hue_shift/mod/shape", ["off"])
        values.set_range("hue_shift", [])
        host.apply_control_message("/lumensynth/color1/hue_shift", [0])


def test_saturation_0_is_grey_and_value_scales(host):
    r, g, b, _ = graded(host, (1, 0.5, 0), saturation=0)
    assert close((r, g, b), [1.0] * 3)                 # HSV: grey at the colour's value
    assert close(graded(host, (0.5, 0.25, 0), saturation=1, value=0.5)[:3], (0.25, 0.125, 0))


def test_brightness_contrast_and_gamma(host):
    assert close(graded(host, (0.5, 0.5, 0.5), brightness=0.1)[:3], [0.6] * 3)
    assert close(graded(host, (0.75, 0.75, 0.75), brightness=0, contrast=2)[:3], [1.0] * 3)
    assert close(graded(host, (0.25, 0.25, 0.25), contrast=1, gamma=2.0)[:3], [0.5] * 3)


def test_tint_makes_a_duotone(host):
    assert close(graded(host, (0, 0, 0), tint_a=["#ff0000"], tint_b=["#0000ff"], tint_amount=1)[:3], (1, 0, 0))
    assert close(graded(host, (1, 1, 1))[:3], (0, 0, 1))


def test_posterize_2_gives_two_levels(host):
    assert close(graded(host, (0.3, 0.3, 0.3), posterize=2)[:3], [0.0] * 3)
    assert close(graded(host, (0.7, 0.7, 0.7))[:3], [1.0] * 3)


def test_threshold_gives_black_or_white(host):
    assert close(graded(host, (0.6, 0.6, 0.6), threshold=1, threshold_level=0.5)[:3], [1.0] * 3)
    assert close(graded(host, (0.4, 0.4, 0.4))[:3], [0.0] * 3)


def test_invert(host):
    assert close(graded(host, (0.25, 0.5, 1.0), invert=1)[:3], (0.75, 0.5, 0.0))


def test_channel_swap(host):
    assert close(graded(host, (0.1, 0.5, 0.9), channel_swap="bgr")[:3], (0.9, 0.5, 0.1))
    assert close(graded(host, (0.1, 0.5, 0.9), channel_swap="gbr")[:3], (0.5, 0.9, 0.1))


def test_mix_0_is_the_original_and_half_averages_the_light(host):
    assert close(graded(host, (0.25, 0.5, 1.0), invert=1, mix=0)[:3], (0.25, 0.5, 1.0))
    # inverted, (0.75, 0.5, 0.0); half way in light: sRGB 0.25 and 0.75 are 0.0508 and 0.5225
    # linear, which average 0.2867, sRGB 0.572; 1.0 and 0.0 average 0.5, sRGB 0.735
    assert close(graded(host, (0.25, 0.5, 1.0), mix=0.5)[:3], (0.572, 0.5, 0.735))


def test_amount_is_mix_by_its_old_name(ctx):
    """Color's amount became the host's Mix: old patches, OSC addresses and Presets still set it."""
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as host:
        host.load_patch({"format": 3,
                         "instances": [{"id": "swatch1", "module": "swatch"},
                                       {"id": "color1", "module": "color", "version": "0.1.0",
                                        "params": {"invert": True, "amount": 0.25},
                                        "mods": {"amount": {"shape": "sine", "depth": 0.1}}}],
                         "wires": [{"from": ["swatch1", "picture"], "to": ["color1", "picture"]}]})
        color = host.patch()["instances"][1]
        assert color["params"]["mix"] == 0.25 and "amount" not in color["params"]
        assert set(color["mods"]) == {"mix"}
        assert host.apply_control_message("/lumensynth/color1/amount", [0.75])
        assert host.patch()["instances"][1]["params"]["mix"] == 0.75


def test_threshold_comes_after_hsv(host):
    # value 2 lifts 0.4 to 0.8 first, so the threshold at 0.5 sees white (before HSV it would be black)
    assert close(graded(host, (0.4, 0.4, 0.4), value=2, threshold=1, threshold_level=0.5)[:3], [1.0] * 3)


def test_alpha_is_untouched(host):
    r, g, b, a = graded(host, (0.25, 0.5, 1.0), 0.4, invert=1, gain_g=3)
    assert a == pytest.approx(0.4, abs=1e-6)
    assert close((r, g, b), (0.75, 0.0, 0.0))        # green: 1.5 inverted, clamped


def test_its_controls_take_modulators_presets_and_midi_learn(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=tmp_path) as host:
        host.load_patch({"format": 3, "instances": [{"id": "color1", "module": "color"}], "wires": []})
        assert host.apply_control_message("/lumensynth/color1/hue_shift/mod/shape", ["sine"])
        assert host.resolve("/lumensynth/color1/saturation/norm") is not None
        host.apply_control_message("/lumensynth/color1/posterize", [4])
        host.save_preset("color1", "Bands")
        host.apply_control_message("/lumensynth/color1/posterize", [0])
        host.recall_preset("color1", "Bands")
        assert host.patch()["instances"][0]["params"]["posterize"] == 4


def test_a_look_keeps_a_grade_and_a_move(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(tmp_path)) as host:
        host.load_patch({"format": 3,
                         "instances": [{"id": "router1", "module": "router"},
                                       {"id": "swatch1", "module": "swatch"},
                                       {"id": "color1", "module": "color", "params": {"hue_shift": 90, "posterize": 3}},
                                       {"id": "geometry1", "module": "geometry", "params": {"mirror": "quad", "spin": 0.5}}],
                         "wires": [{"from": ["swatch1", "picture"], "to": ["color1", "picture"]},
                                   {"from": ["color1", "picture"], "to": ["geometry1", "picture"]},
                                   {"from": ["geometry1", "picture"], "to": ["router1", "input1"]}]})
        host.save_look("router1", 1, "Graded")
        host.load_look("router1", 2, "Graded")
        loaded = {i["module"]: i["params"] for i in host.patch()["instances"]
                  if i["id"] not in ("color1", "geometry1") and i["module"] in ("color", "geometry")}
        assert loaded["color"]["hue_shift"] == 90 and loaded["color"]["posterize"] == 3
        assert loaded["geometry"]["mirror"] == "quad" and loaded["geometry"]["spin"] == 0.5
