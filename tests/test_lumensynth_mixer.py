"""The Mixer through the headless Host (MagicLumenSynth, #67): two Pictures, A and B, blended by one
of blend.py's six modes and a crossfade, with an Auto that fades the crossfade over beats.

The reference is blend.py's own blend_np, the NumPy renderer Magic Moire Studio and the plugins
agree with: A is its layer A (the backdrop), B its layer B, each Picture's colour its layer colour
and its alpha the coverage, scaled by that side's crossfade level, min(1, 2 x its share), except
in intersect, which runs from A alone through the intersection to B alone (see reference). blend_np
returns 8-bit colour, so the comparison allows its rounding. The inputs are flat greys whose
levels are exact in 8 bits (0.8 = 204/255, 0.4 = 102/255).

Time is the Host's own (set_time): the master clock runs at tap tempo's default 120 BPM, so beat
b falls at b / 2 seconds."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import blend  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import blends  # noqa: E402
from lumensynth import masks  # noqa: E402
from lumensynth import on_air  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
A = {"level": 0.8, "coverage": 0.75}            # grey #cccccc at 75 %
B = {"level": 0.4, "coverage": 0.5}             # grey #666666 at 50 %
HEX = {0.8: "#cccccc", 0.4: "#666666"}
ROUNDING = 1.5 / 255                            # blend_np's 8 bits


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


LANDING = 0.05                                  # mixer.frag's: A alone, and B alone, over this much of each end


def fader(x):
    """The crossfade that puts the fade at x (0 A alone .. 1 B alone), between its landing zones."""
    return x if x in (0.0, 1.0) else LANDING + x * (1 - 2 * LANDING)


def mixer_patch(mode="alpha", crossfade=0.0, wired=("a", "b"), **mixer):
    """flat_a into the Mixer's A and flat_b into its B (those of `wired`), the fade at `crossfade`."""
    return {"format": 1,
            "instances": [{"id": "flat_a", "module": "flat", "params": A},
                          {"id": "flat_b", "module": "flat", "params": B},
                          {"id": "mixer", "module": "mixer",
                           "params": {"mode": mode, "crossfade": fader(crossfade), **mixer}}],
            "wires": [{"from": [f"flat_{side}", "picture"], "to": ["mixer", side]} for side in wired]}


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        yield h


def mixed(host, beat=None):
    """Run a frame (at `beat`, if given): the Mixer's picture at one pixel, straight colour and
    alpha (as blend_np gives them), 0..1."""
    if beat is not None:
        host.set_time(beat / 2)
    host.run_frame()
    r, g, b, a = host.read_output("mixer")[0, 0].tolist()
    return np.array([r / a, g / a, b / a, a] if a > 0 else [0.0, 0.0, 0.0, 0.0])


def premultiplied(straight):
    return np.array([*(straight[:3] * straight[3]), straight[3]])


def straight(prem):
    return np.array([*(prem[:3] / prem[3]), prem[3]]) if prem[3] > 0 else np.zeros(4)


def reference(mode, crossfade, wired=("a", "b")):
    """blend_np's blend of the two greys at the crossfade's levels: straight colour and alpha.
    Alpha is `dissolved`'s. Intersect is the other exception: A alone at 0, B alone at 1, blend_np's intersect of both at full
    in the middle, and between them a straight (premultiplied) mix of the two either side."""
    if mode == "intersect":
        a_only, b_only = premultiplied(blended("alpha", 0.0, wired)), premultiplied(blended("alpha", 1.0, wired))
        both = premultiplied(blended("intersect", 0.5, wired))
        if crossfade <= 0.5:
            return straight(a_only + (both - a_only) * 2 * crossfade)
        return straight(both + (b_only - both) * (2 * crossfade - 1))
    if mode == "alpha":
        a = premultiplied(np.array([A["level"]] * 3 + [A["coverage"]])) * ("a" in wired)
        b = premultiplied(np.array([B["level"]] * 3 + [B["coverage"]])) * ("b" in wired)
        return straight(dissolved(a, b, "full_middle", crossfade))
    return blended(mode, crossfade, wired)


def blended(mode, crossfade, wired):
    """blend_np at the crossfade's levels, min(1, 2 x each side's share)."""
    level_a, level_b = min(1.0, 2 * (1 - crossfade)), min(1.0, 2 * crossfade)
    aa = np.array([A["coverage"] * level_a if "a" in wired else 0.0])
    ab = np.array([B["coverage"] * level_b if "b" in wired else 0.0])
    return blend.blend_np(aa, ab, HEX[A["level"]], HEX[B["level"]], mode)[0] / 255.0


def crossfade(host):
    return next(i for i in host.patch()["instances"] if i["id"] == "mixer")["params"]["crossfade"]


def test_the_mixers_modes_are_blend_pys_in_its_order_then_lumensynths_own_masks(host):
    """Magic Moire Studio's six keep their indices (MoireField.glsl's blendLayers() takes them);
    LumenSynth's mask modes (masks.py, test_lumensynth_masks.py) follow, then its separable blends
    (blends.py, test_lumensynth_mixer_blends.py)."""
    host.load_patch(mixer_patch())
    mode = host.resolve("/lumensynth/mixer/mode")[1]
    assert list(mode.choices) == blend.MODES + masks.MODES + blends.FIFTY + blends.MODES + [masks.REVEAL]
    assert masks.FIRST == len(blend.MODES)


@pytest.mark.parametrize("fade", [0.0, 0.5, 1.0])
@pytest.mark.parametrize("mode", blend.MODES)
def test_every_mode_at_each_end_and_the_middle_matches_blend_pys_blend(host, mode, fade):
    host.load_patch(mixer_patch(mode, fade))
    np.testing.assert_allclose(mixed(host), reference(mode, fade), atol=ROUNDING)


def test_the_middle_of_the_crossfade_shows_both_inputs_at_full(host):
    host.load_patch(mixer_patch("add", 0.5))
    # add at full levels: 0.75 + 0.5 x 0.25 = 0.875 alpha; colour (#ffffff where both) worked by hand
    got = mixed(host)
    assert got[3] == pytest.approx(0.875, abs=1e-4)
    prem = 0.5 * (0.25 * 0.4 + 0.75 * 1.0) + 0.5 * 0.75 * 0.8      # B x Cr + (1 - aB) aA cA
    assert got[0] == pytest.approx(prem / 0.875, abs=1e-4)


@pytest.mark.parametrize("fade, side", [(0.0, A), (1.0, B)])
def test_intersect_shows_a_alone_at_0_and_b_alone_at_1(host, fade, side):
    host.load_patch(mixer_patch("intersect", fade))
    np.testing.assert_allclose(mixed(host), [side["level"]] * 3 + [side["coverage"]], atol=1e-4)


@pytest.mark.parametrize("fade", [0.1, 0.25, 0.4, 0.6, 0.75, 0.9])
@pytest.mark.parametrize("wired", [("a", "b"), ("a",), ("b",)])
def test_intersect_fades_from_each_end_into_the_intersection_in_the_middle(host, fade, wired):
    host.load_patch(mixer_patch("intersect", fade, wired))
    np.testing.assert_allclose(mixed(host), reference("intersect", fade, wired), atol=ROUNDING)


def test_intersect_a_quarter_in_is_half_a_and_half_the_intersection(host):
    host.load_patch(mixer_patch("intersect", 0.25))
    # premultiplied: A (0.6, 0.75), the intersection B's colour at 0.75 x 0.5 (0.15, 0.375); half each
    np.testing.assert_allclose(mixed(host), [0.375 / 0.5625] * 3 + [0.5625], atol=1e-4)


def test_the_mode_and_crossfade_are_set_over_osc(host):
    host.load_patch(mixer_patch("alpha", 0.0))
    assert host.apply_control_message("/lumensynth/mixer/mode", ["difference"])
    assert host.apply_control_message("/lumensynth/mixer/crossfade", [0.5])
    mixed(host, 0.0)
    np.testing.assert_allclose(mixed(host, 1.0), reference("difference", 0.5), atol=ROUNDING)


@pytest.mark.parametrize("wired", [("a",), ("b",), ()])
def test_an_unplugged_input_reads_as_transparent_black(host, wired):
    host.load_patch(mixer_patch("add", 0.5, wired))
    np.testing.assert_allclose(mixed(host), reference("add", 0.5, wired), atol=ROUNDING)


def test_auto_fades_to_the_other_end_over_its_length_in_beats(host):
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4"))
    mixed(host, 1.0)
    assert host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 1.0)                                    # lands on this frame: the fade starts at beat 1
    assert crossfade(host) == pytest.approx(0.0)
    mixed(host, 2.0)
    assert crossfade(host) == pytest.approx(0.25)
    mixed(host, 3.0)
    assert crossfade(host) == pytest.approx(0.5)
    got = mixed(host, 5.0)
    assert crossfade(host) == pytest.approx(1.0)
    np.testing.assert_allclose(got, reference("alpha", 1.0), atol=ROUNDING)        # B only
    mixed(host, 7.0)
    assert crossfade(host) == pytest.approx(1.0)        # and stays there


@pytest.mark.parametrize("quantize, lands", [("immediate", 1.5), ("next_beat", 2.0), ("next_bar", 4.0)])
def test_auto_starts_its_fade_at_its_quantize_point(host, quantize, lands):
    """Pressed at beat 1.5: at once, on beat 2, or on the bar (beat 4); then 4 beats to the end."""
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4", quantize=quantize))
    mixed(host, 1.5)
    assert host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 1.5)
    mixed(host, lands - 0.01 if lands > 1.5 else 1.5)
    assert crossfade(host) == pytest.approx(0.0)
    mixed(host, lands)
    mixed(host, lands + 2.0)
    assert crossfade(host) == pytest.approx(0.5)
    mixed(host, lands + 4.0)
    assert crossfade(host) == pytest.approx(1.0)


def test_a_patch_from_before_the_mixer_had_a_quantize_opens_with_auto_landing_at_once(host):
    """An old patch has no quantize: it opens as immediate, and Auto fades from where it is
    pressed, as it always did; so does the starter rig."""
    old = mixer_patch("alpha", 0.0, auto_length="4")
    assert "quantize" not in old["instances"][2]["params"]
    host.load_patch(old)
    assert next(t for t in host.triggers() if t["address"] == "/lumensynth/mixer/auto")["quantize"] == "immediate"
    host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 1.0)
    mixed(host, 3.0)
    assert crossfade(host) == pytest.approx(0.5)
    assert "quantize" not in next(i for i in rig.starter()["instances"] if i["id"] == "mixer")["params"]


def test_a_quantized_auto_waits_for_the_next_bar_then_fades_over_its_length(host):
    """Quantize next_bar (4 beats a bar): Auto pressed at beat 1 starts its fade at beat 4. The
    default, immediate, is as Auto always was (the test above)."""
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4", quantize="next_bar"))
    mixed(host, 1.0)
    assert host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 3.0)
    assert crossfade(host) == pytest.approx(0.0)        # waiting for the bar
    mixed(host, 4.0)
    mixed(host, 6.0)
    assert crossfade(host) == pytest.approx(0.5)
    mixed(host, 8.0)
    assert crossfade(host) == pytest.approx(1.0)


def test_a_waiting_auto_shows_armed_and_a_second_press_or_a_hand_on_the_crossfade_calls_it_off(host):
    """Like a Take (#395): pending and /pending while it waits; pressed again it is called off; and
    the crossfade set by hand while it waits calls it off too, so it can't land on the bar and
    override the hand."""
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4", quantize="next_bar"))
    mixed(host, 1.0)
    host.apply_control_message("/lumensynth/mixer/auto", [])
    assert host.pending("mixer") == ["auto"]
    assert dict(host.controls())["/lumensynth/mixer/auto/pending"] == [1]
    host.apply_control_message("/lumensynth/mixer/auto", [])            # pressed again: off
    assert host.pending("mixer") == []
    host.apply_control_message("/lumensynth/mixer/auto", [])
    host.apply_control_message("/lumensynth/mixer/crossfade", [0.3])
    assert host.pending("mixer") == []
    mixed(host, 4.0)
    mixed(host, 7.0)
    assert crossfade(host) == pytest.approx(0.3)


def test_an_auto_that_lands_at_once_pressed_twice_restarts_rather_than_calling_off(host):
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4"))
    host.apply_control_message("/lumensynth/mixer/auto", [])
    host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 1.0)                                    # both land on this frame
    mixed(host, 3.0)
    assert crossfade(host) == pytest.approx(0.5)


def test_auto_from_the_b_end_fades_back_to_a(host):
    host.load_patch(mixer_patch("alpha", 1.0, auto_length="2"))
    host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 0.0)
    mixed(host, 1.0)
    assert crossfade(host) == pytest.approx(0.5)
    mixed(host, 2.0)
    assert crossfade(host) == pytest.approx(0.0)


@pytest.mark.parametrize("length", ["1", "2", "4", "8", "16"])
def test_auto_takes_each_of_its_lengths(host, length):
    host.load_patch(mixer_patch("alpha", 0.0, auto_length=length))
    host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 0.0)
    mixed(host, int(length) / 2)
    assert crossfade(host) == pytest.approx(0.5)
    mixed(host, int(length))
    assert crossfade(host) == pytest.approx(1.0)


def test_moving_the_crossfade_by_hand_during_auto_stops_it_there(host):
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4"))
    host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 0.0)
    mixed(host, 2.0)
    assert host.apply_control_message("/lumensynth/mixer/crossfade/norm", [0.2])
    mixed(host, 3.0)
    mixed(host, 6.0)
    assert crossfade(host) == pytest.approx(0.2)


def test_recalling_a_preset_during_auto_stops_it_at_the_presets_crossfade(ctx, tmp_path):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=tmp_path) as host:
        host.load_patch(mixer_patch("alpha", 0.3, auto_length="4"))
        host.save_preset("mixer", "low")
        host.apply_control_message("/lumensynth/mixer/crossfade", [0.0])
        host.apply_control_message("/lumensynth/mixer/auto", [])
        mixed(host, 0.0)
        mixed(host, 2.0)
        host.recall_preset("mixer", "low")
        mixed(host, 3.0)
        mixed(host, 6.0)
        assert crossfade(host) == pytest.approx(fader(0.3))


def test_a_live_edit_during_auto_doesnt_stop_it(host):
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4"))
    host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 0.0)
    host.add_instance({"id": "flat_c", "module": "flat"})
    mixed(host, 2.0)
    assert crossfade(host) == pytest.approx(0.5)


def test_loading_another_patch_drops_a_running_auto(host):
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4"))
    host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 0.0)
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4"))
    mixed(host, 2.0)
    assert crossfade(host) == pytest.approx(0.0)


def test_auto_is_one_of_the_hosts_triggers(host):
    host.load_patch(mixer_patch())
    assert {"address": "/lumensynth/mixer/auto", "instance": "mixer", "trigger": "auto",
            "quantize": "immediate"} in host.triggers()


@pytest.mark.parametrize("fade", [
    {"parameter": "length", "beats": "length"},             # fades a choice, not a float
    {"parameter": "level", "beats": "level"},               # its length isn't a choice
    {"parameter": "level", "beats": "named"},               # a choice, but not of beats
])
def test_a_manifests_fade_must_name_a_float_and_a_choice_of_beats(tmp_path, fade):
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "x.frag").write_text("void main() {}")
    (folder / "manifest.json").write_text(json.dumps({
        "id": "bad", "version": "1.0.0", "outputs": [{"id": "out", "kind": "picture"}],
        "parameters": [{"id": "level", "type": "float", "range": [0, 1], "default": 0},
                       {"id": "length", "type": "choice", "choices": ["1", "2"], "default": "1"},
                       {"id": "named", "type": "choice", "choices": ["short", "long"], "default": "short"},
                       {"id": "go", "type": "trigger", "fade": fade}],
        "passes": [{"fragment": "x.frag"}]}))
    with pytest.raises(ManifestError):
        load_manifest(folder)


def test_what_moves_between_frames_with_no_edit_is_in_moving_controls(host):
    """Feedback lists Host.moving_controls at each tick and every value once a second, so what
    changes from frame to frame with no edit has to be among them, an Auto's crossfade too: its
    fader would follow once a second otherwise."""
    host.load_patch(mixer_patch("alpha", 0.0, auto_length="4"))
    mixed(host, 1.0)
    assert host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 1.0)
    before = dict(host.controls())
    for beat in (1.5, 2.0, 2.5):
        mixed(host, beat)
        now, moving = dict(host.controls()), dict(host.moving_controls())
        moved = {a for a, v in now.items() if before.get(a) != v}
        assert "/lumensynth/mixer/crossfade" in moved
        assert moved <= set(moving), moved - set(moving)
        assert all(now[a] == v for a, v in moving.items())
        before = now


# The crossfade's curve (scoobiekw/MagicLumenSynth#653). blend.py has Full middle's levels only,
# so the other curves are checked against their formulas: each side's level read back alone, as
# the alpha of a flat opaque white wired to that side only (alpha mode: the side's coverage times
# its level). The Picture is 16-bit float, hence the tolerance.
CURVES = ["full_middle", "linear", "s_curve", "equal_power", "ease_center"]
LEVEL = 1e-3


def smoothstep(x):
    return x * x * (3 - 2 * x)


def inverse_smoothstep(y):
    return 0.5 - np.sin(np.arcsin(1 - 2 * y) / 3)


def eased(curve, x):
    return {"s_curve": smoothstep, "ease_center": inverse_smoothstep}.get(curve, lambda v: v)(x)


def levels(curve, x):
    """Side A's level and side B's at crossfade x, as the issue's table gives them."""
    if curve == "linear":
        return 1 - x, x
    if curve == "equal_power":
        return np.cos(x * np.pi / 2), np.sin(x * np.pi / 2)
    x = eased(curve, x)                                 # S-curve and Ease at centre ease Full middle's
    return min(1.0, 2 * (1 - x)), min(1.0, 2 * x)


def dissolved(a, b, curve, x):
    """Alpha (Mixer 0.4.0) of two premultiplied sides: each at its level where it covers alone, and
    where both cover a dissolve, B's share the eased position (sin^2 for Equal power)."""
    level_a, level_b = levels(curve, x)
    share = level_b ** 2 if curve == "equal_power" else eased(curve, x)
    return (a * (1 - b[3]) * level_a + b * (1 - a[3]) * level_b
            + a * b[3] * (1 - share) + b * a[3] * share)


def level_patch(side, curve, fade):
    patch = mixer_patch("alpha", fade, (side,), curve=curve)
    patch["instances"][0 if side == "a" else 1]["params"] = {"level": 1.0, "coverage": 1.0}
    return patch


def test_the_curves_levels_are_the_issues_table_at_the_quarters():
    want = {"full_middle": [(1, 0), (1, 0.5), (1, 1), (0.5, 1), (0, 1)],
            "linear": [(1, 0), (0.75, 0.25), (0.5, 0.5), (0.25, 0.75), (0, 1)],
            "s_curve": [(1, 0), (1, 0.3125), (1, 1), (0.3125, 1), (0, 1)],
            "equal_power": [(1, 0), (0.92388, 0.38268), (0.70711, 0.70711), (0.38268, 0.92388), (0, 1)],
            "ease_center": [(1, 0), (1, 0.65270), (1, 1), (0.65270, 1), (0, 1)]}
    for curve, rows in want.items():
        got = [levels(curve, x) for x in (0.0, 0.25, 0.5, 0.75, 1.0)]
        np.testing.assert_allclose(got, rows, atol=1e-5, err_msg=curve)


@pytest.mark.parametrize("fade", [0.0, 0.25, 0.5, 0.75, 1.0])
@pytest.mark.parametrize("curve", CURVES)
def test_each_curve_gives_a_and_b_their_levels(host, curve, fade):
    want = levels(curve, fade)
    for i, side in enumerate("ab"):
        host.load_patch(level_patch(side, curve, fade))
        assert mixed(host)[3] == pytest.approx(want[i], abs=LEVEL), side


def test_a_mixer_without_a_curve_is_full_middle(host):
    host.load_patch(mixer_patch())
    assert host.resolve("/lumensynth/mixer/curve")[1].default == "full_middle"
    assert next(i for i in host.patch()["instances"] if i["id"] == "mixer")["params"]["curve"] == "full_middle"


@pytest.mark.parametrize("mode", blend.MODES + masks.MODES)
def test_a_patch_without_a_curve_renders_exactly_as_mixer_0_1_0_did(host, mode):
    """0.1.0 stays, unchanged, for patches pinned to it; a patch without a curve takes Full
    middle, which is 0.1.0's crossfade to the bit."""
    for fade in (0.0, 0.2, 0.5, 0.7, 1.0):
        pictures = []
        for version in ("0.1.0", "0.2.0"):
            patch = mixer_patch(mode, fade)
            patch["instances"][2]["version"] = version
            host.load_patch(patch)
            assert next(i for i in host.patch()["instances"] if i["id"] == "mixer")["version"] == version
            host.run_frame()
            pictures.append(host.read_output("mixer"))
        np.testing.assert_array_equal(pictures[0], pictures[1], err_msg=f"{mode} at {fade}")


def premultiplied_at(host, mode, fade, curve):
    host.load_patch(mixer_patch(mode, fade, curve=curve))
    host.run_frame()
    return np.array(host.read_output("mixer")[0, 0].tolist())


@pytest.mark.parametrize("curve", CURVES)
@pytest.mark.parametrize("mode", ["intersect", "mask", "luma_mask_inverted"])
def test_intersect_and_the_masks_ease_their_fade_or_run_as_full_middle(host, mode, curve):
    """A alone at 0, both at full in the middle, B alone at 1, as ever; S-curve and Ease at
    centre ease the position between, and Linear and Equal power have no levels to shape here."""
    a_only, both, b_only = (premultiplied_at(host, mode, x, "full_middle") for x in (0.0, 0.5, 1.0))
    for fade in (0.0, 0.25, 0.5, 0.75, 1.0):
        x = eased(curve, fade)
        want = a_only + (both - a_only) * 2 * x if x <= 0.5 else both + (b_only - both) * (2 * x - 1)
        np.testing.assert_allclose(premultiplied_at(host, mode, fade, curve), want, atol=LEVEL, err_msg=str(fade))


@pytest.mark.parametrize("curve", ["s_curve", "ease_center"])
def test_auto_moves_the_position_linearly_and_the_curve_shapes_it(host, curve):
    host.load_patch(level_patch("b", curve, 0.0))
    host.apply_control_message("/lumensynth/mixer/auto_length", ["4"])
    host.apply_control_message("/lumensynth/mixer/auto", [])
    mixed(host, 0.0)
    got = mixed(host, 1.0)                              # a quarter of the way
    assert crossfade(host) == pytest.approx(0.25)
    faded = (0.25 - LANDING) / (1 - 2 * LANDING)         # past the landing zone
    assert got[3] == pytest.approx(levels(curve, faded)[1], abs=LEVEL)


def test_the_curve_is_set_over_osc(host):
    host.load_patch(level_patch("b", "full_middle", 0.25))
    assert host.apply_control_message("/lumensynth/mixer/curve", ["linear"])
    assert mixed(host)[3] == pytest.approx(0.25, abs=LEVEL)


@pytest.mark.parametrize("curve", CURVES)
@pytest.mark.parametrize("mode", ["add", "difference", "difference_inverted"])
def test_add_and_the_differences_are_a_then_the_full_blend_in_the_middle_then_b_on_every_curve(host, mode, curve):
    """Resolume's Difference: A alone at 0, the full blend (|A - B| for Difference) at 0.5, B alone at
    1, whatever the curve: Linear and Equal power run these as Full middle (Mixer 0.3.0)."""
    want = {0.0: reference("alpha", 0.0), 0.5: reference(mode, 0.5), 1.0: reference("alpha", 1.0)}
    for fade, picture in want.items():
        host.load_patch(mixer_patch(mode, fade, curve=curve))
        np.testing.assert_allclose(mixed(host), picture, atol=ROUNDING, err_msg=str(fade))


def test_the_full_difference_of_two_opaque_greys_is_at_the_middle(host):
    patch = mixer_patch("difference", 0.5, curve="linear")
    for inst, level in zip(patch["instances"][:2], (0.8, 0.2)):
        inst["params"] = {"level": level, "coverage": 1.0}
    for fade, want in ((0.0, 0.8), (0.25, 0.7), (0.5, 0.6), (0.75, 0.4), (1.0, 0.2)):
        patch["instances"][2]["params"]["crossfade"] = fader(fade)
        host.load_patch(patch)
        assert mixed(host)[0] == pytest.approx(want, abs=1e-3), fade


@pytest.mark.parametrize("curve", CURVES)
@pytest.mark.parametrize("mode", blend.MODES + masks.MODES)
def test_mixer_0_2_0_stays_for_patches_pinned_to_it_and_0_3_0_differs_only_where_it_should(host, mode, curve):
    """0.3.0 changed only Add and the Differences on Linear and Equal power; 0.2.0, kept, still has
    them as they were (A 1 - x, B x for Linear)."""
    changed = mode in ("add", "difference", "difference_inverted") and curve in ("linear", "equal_power")
    for fade in (0.25, 0.5):
        pictures = []
        for version in ("0.2.0", "0.3.0"):
            patch = mixer_patch(mode, fade, curve=curve)
            patch["instances"][2]["version"] = version
            host.load_patch(patch)
            host.run_frame()
            pictures.append(host.read_output("mixer"))
        assert (not np.array_equal(pictures[0], pictures[1])) == changed, f"{fade}"


def sides(patch, a, b, version=None):
    """`patch` with its flats at (level, coverage) `a` and `b`, its Mixer pinned to `version`."""
    for inst, (level, coverage) in zip(patch["instances"][:2], (a, b)):
        inst["params"] = {"level": level, "coverage": coverage}
    if version:
        patch["instances"][2]["version"] = version
    return patch


@pytest.mark.parametrize("curve", CURVES)
def test_alpha_is_centred_for_opaque_sides_on_every_curve(host, curve):
    """White into black: half of each in the middle, the same either side of it, moving over the
    whole fader (0.3.0 was B alone from the middle on), and opaque all the way."""
    shown = {}
    for fade in (0.0, 0.1, 0.25, 0.4, 0.5, 0.6, 0.75, 0.9, 1.0):
        host.load_patch(sides(mixer_patch("alpha", fade, curve=curve), (1.0, 1.0), (0.0, 1.0)))
        shown[fade], _, _, alpha = mixed(host)
        assert alpha == pytest.approx(1.0, abs=LEVEL), fade
    assert shown[0.0] == 1.0 and shown[1.0] == 0.0
    assert shown[0.5] == pytest.approx(0.5, abs=LEVEL)
    for fade in (0.1, 0.25, 0.4):
        assert shown[fade] + shown[round(1 - fade, 2)] == pytest.approx(1.0, abs=2 * LEVEL), fade
    assert all(x > y for x, y in zip(list(shown.values()), list(shown.values())[1:]))


@pytest.mark.parametrize("fade", [0.0, 0.2, 0.5, 0.7, 1.0])
@pytest.mark.parametrize("curve", CURVES)
def test_alpha_shows_each_side_at_its_level_alone_and_dissolves_where_both_cover(host, curve, fade):
    host.load_patch(mixer_patch("alpha", fade, curve=curve))
    a = premultiplied(np.array([A["level"]] * 3 + [A["coverage"]]))
    b = premultiplied(np.array([B["level"]] * 3 + [B["coverage"]]))
    np.testing.assert_allclose(premultiplied(mixed(host)), dissolved(a, b, curve, fade), atol=LEVEL)


def test_two_see_through_layers_of_one_colour_are_as_in_0_3_0_in_the_middle(host):
    """A moire's two sets of lines: both at full in the middle, nothing lost where they cross."""
    pictures = []
    for version in ("0.3.0", "0.4.0"):
        host.load_patch(sides(mixer_patch("alpha", 0.5), (1.0, 0.75), (1.0, 0.5), version))
        pictures.append(mixed(host))
    np.testing.assert_allclose(pictures[0], pictures[1], atol=1e-4)


@pytest.mark.parametrize("curve", CURVES)
@pytest.mark.parametrize("mode", blend.MODES + masks.MODES + blends.FIFTY + blends.MODES)
def test_mixer_0_3_0_stays_for_patches_pinned_to_it_and_0_4_0_changes_alpha_alone(host, mode, curve):
    for fade in (0.0, 0.25, 0.5, 1.0):
        pictures = []
        for version, crossfade in (("0.3.0", fade), ("0.4.0", fader(fade))):       # which has landing zones
            patch = mixer_patch(mode, curve=curve)
            patch["instances"][2]["version"] = version
            patch["instances"][2]["params"]["crossfade"] = crossfade
            host.load_patch(patch)
            host.run_frame()
            pictures.append(host.read_output("mixer"))
        if mode != "alpha":
            np.testing.assert_allclose(pictures[0], pictures[1], atol=1e-3, err_msg=str(fade))
        elif fade in (0.0, 1.0):
            np.testing.assert_allclose(pictures[0], pictures[1], atol=1e-3, err_msg=str(fade))
        else:
            assert not np.allclose(pictures[0], pictures[1], atol=1e-3), fade


# --- the landing zones at the crossfade's ends (the maintainer, 2026-12-22) ---

@pytest.mark.parametrize("mode", blends.SHARED)
def test_the_first_and_last_of_its_travel_are_one_side_alone(host, mode):
    def at(crossfade):
        patch = mixer_patch(mode)
        patch["instances"][2]["params"]["crossfade"] = crossfade
        host.load_patch(patch)
        host.run_frame()
        return np.array(host.read_output("mixer"))
    for end, near in ((0.0, (0.02, LANDING)), (1.0, (1 - LANDING, 0.98))):
        for crossfade in near:
            np.testing.assert_allclose(at(crossfade), at(end), atol=1e-6, err_msg=f"{mode} at {crossfade}")
    assert not np.allclose(at(0.2), at(0.0), atol=1e-3) or not np.allclose(at(0.8), at(1.0), atol=1e-3)


def test_a_side_isnt_run_while_the_fade_has_landed_on_the_other(host):
    for crossfade, on in ((0.04, {"flat_a"}), (0.06, {"flat_a", "flat_b"}), (0.94, {"flat_a", "flat_b"}), (0.96, {"flat_b"})):
        patch = mixer_patch("alpha")
        patch["instances"][2]["params"]["crossfade"] = crossfade
        host.load_patch(patch)
        host.run_frame()
        assert set(on_air.reads(host.graph, host.graph.instances["mixer"])) == on


def test_the_fade_is_where_the_fader_is_on_the_next_frame(host):
    # no Glide: one restarted by each move of a held fader trails it (the maintainer, 2026-12-23)
    host.load_patch(mixer_patch("alpha", 0.0))
    for x in (0.2, 0.5, 0.9):
        host.apply_control_message("/lumensynth/mixer/crossfade", [x])
        host.run_frame()
        assert crossfade(host) == pytest.approx(x)
