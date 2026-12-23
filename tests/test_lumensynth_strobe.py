"""The Strobe Effect (scoobiekw/MagicLumenSynth#754), through the headless Host: its picture, cut to
opaque black for part of every few beats of the master clock. The ticket's spec: lit for the first
Pulse width of each Speed beats, counted from the clock's beat 0, else opaque black; off, or at
width 1, the picture unchanged, alpha included. The clock is tap tempo at its default 120 BPM, moved
by Host.set_time, so nothing here sleeps."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth import touchosc_export  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 12, 8
PICTURE, BLACK, NOTHING = "the picture unchanged", "opaque black", "transparent"      # what shown() says


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, wired=True, **params):
    host = Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])
    host.load_patch({
        "format": 3,
        "instances": [{"id": "src", "module": "swatch", "params": {"r": 1.0, "b": 1.0, "a": 0.5, "split": True}},
                      {"id": "fx", "module": "strobe", "params": params},
                      {"id": "out1", "module": "video_out"}],
        "wires": [{"from": ["fx", "picture"], "to": ["out1", "picture"]}]
        + ([{"from": ["src", "picture"], "to": ["fx", "picture"]}] if wired else [])})
    host.set_time(0.0)
    host.run_frame()
    return host


def shown(host, beat=None):
    """What the strobe sends at `beat` of the master clock, or now: exactly its input (a swatch, its
    left half half-transparent magenta and its right transparent), one flat colour, or neither."""
    if beat is not None:
        clock = host.status()["clock"]
        assert beat >= clock["beat"], "time only runs forward"
        host.set_time(host.time + (beat - clock["beat"]) * 60.0 / clock["bpm"])
        assert host.status()["clock"]["beat"] == pytest.approx(beat, abs=1e-6)
    host.run_frame()
    assert host.graph.instances["fx"].error is None
    out = host.read_output("fx")
    if out.any() and np.array_equal(out, host.read_output("src")):
        return PICTURE
    return BLACK if (out == (0, 0, 0, 1)).all() else NOTHING if not out.any() else "something else"


def lit(host, beat=None):
    got = shown(host, beat)
    assert got in (PICTURE, BLACK), got
    return got == PICTURE


# ---------------------------------------------------------------- what it draws

def test_a_new_strobe_is_off_and_passes_its_picture_unchanged_alpha_included(ctx):
    with make_host(ctx) as host:
        for beat in (0.1, 0.6, 0.9, 1.4, 1.7):
            assert shown(host, beat) == PICTURE


def test_off_passes_the_picture_whatever_the_width(ctx):
    with make_host(ctx, on=False, pulse_width=0.0) as host:
        assert all(shown(host, beat) == PICTURE for beat in (0.0, 0.3, 0.7, 5.5))


def test_at_width_1_it_never_goes_dark(ctx):
    with make_host(ctx, on=True, pulse_width=1.0) as host:
        assert all(shown(host, beat) == PICTURE for beat in (0.0, 0.3, 0.5, 0.999, 1.0, 5.5))


def test_at_width_0_it_is_always_opaque_black(ctx):
    with make_host(ctx, on=True, pulse_width=0.0) as host:
        assert all(shown(host, beat) == BLACK for beat in (0.0, 0.3, 0.5, 0.999, 1.0, 5.5))


def test_nothing_wired_in_it_is_transparent_lit_or_dark(ctx):
    with make_host(ctx, wired=False, on=True) as host:
        assert shown(host, 0.25) == shown(host, 0.75) == NOTHING


def test_half_way_through_its_mix_the_dark_is_half_the_picture(ctx):
    """The host's blend, premultiplied: half the picture's light, its alpha half way to opaque."""
    with make_host(ctx, on=True, mix=0.5) as host:
        assert lit(host, 0.25)
        shown(host, 0.75)
        np.testing.assert_allclose(host.read_output("fx")[H - 1, 0], (0.25, 0.0, 0.25, 0.75), atol=1e-3)


# ---------------------------------------------------------------- when

def test_it_is_lit_for_the_first_width_of_each_speed_beats(ctx):
    """The ticket's example: speed 2, width 0.25 is lit for beats 0 to 0.5 and 2 to 2.5."""
    with make_host(ctx, on=True, speed=2.0, pulse_width=0.25) as host:
        assert {beat: lit(host, beat) for beat in (0.0, 0.25, 0.49, 0.51, 1.0, 1.99, 2.01, 2.49, 2.51, 3.9, 4.1)} == {
            0.0: True, 0.25: True, 0.49: True, 0.51: False, 1.0: False, 1.99: False,
            2.01: True, 2.49: True, 2.51: False, 3.9: False, 4.1: True}


def test_a_new_strobe_switched_on_is_lit_for_the_first_half_of_each_beat(ctx):
    with make_host(ctx, on=True) as host:
        assert [lit(host, beat) for beat in (0.1, 0.4, 0.6, 0.9, 1.1, 1.6)] == [True, True, False, False, True, False]


@pytest.mark.parametrize("hours", [10, 100])
def test_it_keeps_its_place_in_the_beat_after_hours_of_running(ctx, hours):
    """At 120 BPM, 100 hours is beat 720000, where a 32-bit float counts in sixteenths of a beat,
    half the fastest strobe's cycle. Speed 0.125, width 0.5: lit for the first 0.0625 of a beat."""
    start = hours * 7200
    with make_host(ctx, on=True, speed=0.125) as host:
        for cycle in range(4):
            beat = start + cycle * 0.125
            assert [lit(host, beat + d) for d in (0.002, 0.030, 0.060, 0.065, 0.095, 0.123)] == [True] * 3 + [False] * 3, beat


def test_a_change_of_tempo_keeps_its_place_in_the_beat(ctx):
    with make_host(ctx, on=True) as host:
        assert lit(host, 8.3)
        assert host.apply_control_message("/lumensynth/double_tempo", [])
        assert lit(host)                                    # the same moment: no jump
        assert host.status()["clock"]["beat"] == pytest.approx(8.3)
        host.set_time(host.time + 0.02)                     # 0.02 s is 0.08 beats now, at 240 BPM
        assert host.status()["clock"]["beat"] == pytest.approx(8.38) and lit(host)
        assert [lit(host, beat) for beat in (8.49, 8.51, 8.99, 9.01)] == [True, False, False, True]


def test_after_resync_a_bar_long_strobe_starts_on_the_new_bar(ctx):
    """Beat 5.1 is the second of its bar. Resync makes it the first: a strobe of a bar (speed 4,
    lit for its first beat) lights there and then, and again a bar on."""
    with make_host(ctx, on=True, speed=4.0, pulse_width=0.25) as host:
        assert not lit(host, 5.1)
        assert host.apply_control_message("/lumensynth/resync", [])
        assert lit(host)
        bar = host.status()["clock"]["beat"] - 0.1
        assert bar == pytest.approx(4.0)
        assert [lit(host, bar + d) for d in (0.95, 1.05, 3.95, 4.05)] == [True, False, False, True]


def test_a_patch_with_a_speed_of_0_opens_at_the_fastest(ctx):
    with make_host(ctx, on=True, speed=0.0) as host:
        assert [lit(host, beat) for beat in (0.03, 0.09, 0.14)] == [True, False, True]


def test_a_change_of_speed_lands_at_once_and_counts_from_beat_0(ctx):
    """No glide: at beat 5 a strobe of 2 beats is in its dark half, one of 4 in its lit half."""
    with make_host(ctx, on=True, speed=2.0) as host:
        assert not lit(host, 5.2)
        assert host.apply_control_message("/lumensynth/fx/speed", [4.0])
        assert lit(host)


# ---------------------------------------------------------------- as a module

def test_it_holds_its_picture_between_changes_of_light(ctx):
    """Over a picture that doesn't move it draws only when the light changes."""
    with make_host(ctx, on=True) as host:
        def runs():
            return host.status()["runs"]["fx"]
        assert lit(host, 1.1)
        before = runs()
        assert lit(host, 1.2) and lit(host, 1.4) and runs() == before
        assert not lit(host, 1.6) and runs() == before + 1
        assert not lit(host, 1.9) and runs() == before + 1
        assert lit(host, 2.1) and runs() == before + 2


def test_it_can_draw_at_half_size(ctx):
    """Away from the swatch's edges, which half size softens, lit is its picture."""
    with make_host(ctx, on=True, half_size=True) as host:
        assert host.graph.halved(host.graph.instances["fx"])
        shown(host, 0.25)
        np.testing.assert_array_equal(host.read_output("fx")[H - 1, 0], host.read_output("src")[H - 1, 0])
        assert not lit(host, 0.75)


def test_bypassed_it_passes_its_picture_on(ctx):
    with make_host(ctx, on=True, pulse_width=0.0, bypass=True) as host:
        host.run_frame()
        np.testing.assert_array_equal(host.read_output("out1"), host.read_output("src"))


def test_the_add_menu_lists_it_with_the_effects(ctx):
    with make_host(ctx) as host:
        menu = node_graph.describe(host)["menu"]
    process = next(g for g in menu if g["label"] == "Process")
    assert any(i.get("module") == "strobe" and i["label"] == "Strobe" for i in process["items"])


def test_its_parameters_are_the_tickets_and_marked_for_performance():
    m = Registry((MODULES_DIR,)).get("strobe")
    on, speed, width = (m.parameter(p) for p in ("on", "speed", "pulse_width"))
    assert [p.id for p in m.parameters if p.perform] == ["on", "speed", "pulse_width"]
    assert on.type == "toggle" and on.default is False
    assert (*speed.range, speed.default, speed.glide) == (0.125, 8.0, 1.0, 0.0)
    assert (*width.range, width.default) == (0.0, 1.0, 0.5) and width.glide > 0
    assert "seizure" in on.tip


def test_it_plays_over_osc_and_from_the_touchosc_layout_of_a_patchs_perform_view(ctx):
    with make_host(ctx) as host:
        patch = host.patch()
        patch["perform"] = [{"param": ["fx", p]} for p in ("on", "speed", "pulse_width")]
        host.load_patch(patch)
        assert [e["param"] for e in host.patch()["perform"]] == [["fx", p] for p in ("on", "speed", "pulse_width")]
        layout, _ = touchosc_export.xml_for_patch(host.patch(), dict(host.graph.instances), "Strobe")
        for address in ("fx/on", "fx/speed/norm", "fx/pulse_width/norm"):
            assert f"/lumensynth/{address}" in layout, address
        assert host.apply_control_message("/lumensynth/fx/on", [1])
        assert host.apply_control_message("/lumensynth/fx/speed/norm", [1.0])           # 8 beats
        assert host.apply_control_message("/lumensynth/fx/pulse_width/now", [0.25])     # lit for 2
        assert [lit(host, beat) for beat in (9.0, 9.9, 10.1, 15.9, 16.1)] == [True, True, False, False, True]
