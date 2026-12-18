"""The TouchOSC layout's double-tap to reset (scoobiekw/MagicLumenSynth#652): DOUBLE_TAP_SCRIPT run as
TouchOSC runs it, in Lua 5.1 (lupa), with the control, its clock (getMillis) and sendOSC stood in for.

Two taps (short touches that barely move the value once it lands) close together send the control's
reset address, after the value it had before the first tap; a drag, a quick move or taps too far
apart send nothing. TouchOSC gives a script the touch as the value "touch" (onValueChanged("touch")),
and a fader jumps to where a tap lands, before or after the touch arrives."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

pytest.importorskip("lupa.lua51")
from lumensynth import touchosc_export  # noqa: E402
from lumensynth.touchosc_export import DOUBLE_TAP_SCRIPT  # noqa: E402
from lumensynth.touchosc_export import reset_word  # noqa: E402
from touchosc_lua import Control  # noqa: E402

A, B = "/lumensynth/side_a_fx/mix", "/lumensynth/side_b_fx/mix"


def fader(tag=None, enabled=(True,), rest=0.3, script=DOUBLE_TAP_SCRIPT):
    c = Control(script, tag or reset_word([A]), enabled)
    c.at(-5000).move(x=rest)                    # where the host's feedback put it
    return c


def test_a_double_tap_sends_back_where_it_was_then_the_reset():
    c = fader().tap(0, 0.8).tap(200, 0.8)
    assert c.sent == [(A + "/norm", [0.3]), (A + "/reset", [])]


def test_one_tap_sends_nothing():
    assert fader().tap(0, 0.8).sent == []


def test_taps_too_far_apart_are_no_double_tap():
    c = fader().tap(0, 0.8).tap(60 + touchosc_export.DOUBLE_TAP_MS + 50, 0.8)
    assert c.sent == []


def test_a_long_touch_is_no_tap():
    c = fader().tap(0, 0.8, length=touchosc_export.TAP_MS + 50).tap(400, 0.8)
    assert c.sent == []
    c = fader().tap(0, 0.8).tap(150, 0.8, length=touchosc_export.TAP_MS + 50)
    assert c.sent == []


def test_a_fast_drag_then_a_tap_is_no_double_tap():
    c = fader()
    c.at(0).touch(True).at(10).move(x=0.3).at(30).move(x=0.5).at(50).move(x=0.7).at(70).touch(False)
    c.tap(150, 0.7)
    assert c.sent == []


def test_two_quick_moves_are_no_double_tap():
    c = fader()
    for start in (0, 150):
        c.at(start).touch(True).at(start + 5).move(x=0.4).at(start + 30).move(x=0.6).at(start + 60).touch(False)
    assert c.sent == []


def test_a_finger_trembling_on_a_tap_still_taps():
    c = fader()
    for start in (0, 150):
        c.at(start).touch(True).at(start + 5).move(x=0.8).at(start + 30).move(x=0.81).at(start + 60).touch(False)
    assert c.sent[-1] == (A + "/reset", [])


def test_a_third_tap_starts_again():
    c = fader().tap(0, 0.8).tap(150, 0.8).tap(300, 0.8)
    assert [p for p, _ in c.sent] == [A + "/norm", A + "/reset"]
    c.tap(450, 0.8)
    assert [p for p, _ in c.sent][-1] == A + "/reset"


def test_a_jump_that_comes_before_its_touch_still_sends_where_it_was():
    c = fader()
    for start in (0, 150):
        c.at(start).move(x=0.8).at(start + 2).touch(True).at(start + 60).touch(False)
    assert c.sent == [(A + "/norm", [0.3]), (A + "/reset", [])]


def test_on_a_shared_page_it_resets_the_target_picked():
    tag = "11 x=" + A + "/norm|" + B + "/norm " + reset_word([A, B])
    c = fader(tag, enabled=(False, True, True, True)).tap(0, 0.8).tap(150, 0.8)
    assert c.sent[-1] == (B + "/reset", [])
    c = fader("10 " + reset_word([A, None]), enabled=(False, False)).tap(0, 0.8).tap(150, 0.8)
    assert c.sent == []                         # a target without the control: hidden, nothing to reset


def test_an_xy_pad_resets_both_its_parameters():
    x, y = "/lumensynth/geo/offset_x", "/lumensynth/geo/offset_y"
    c = Control(DOUBLE_TAP_SCRIPT, reset_word([(x, y)]), (True, True))
    c.at(-5000).move(x=0.5, y=0.25)
    for start in (0, 150):
        c.at(start).touch(True).at(start + 5).move(x=0.9, y=0.1).at(start + 60).touch(False)
    assert c.sent == [(x + "/norm", [0.5]), (y + "/norm", [0.25]), (x + "/reset", []), (y + "/reset", [])]


def test_it_keeps_a_script_before_it_hearing_its_values():
    c = fader(script="seen = {}\nfunction onValueChanged(key) seen[#seen + 1] = key end\n" + DOUBLE_TAP_SCRIPT)
    c.tap(0, 0.8).tap(150, 0.8)
    assert list(c.g.seen.values())[-3:] == ["touch", "x", "touch"]
    assert c.sent[-1] == (A + "/reset", [])


def test_a_nest_fader_resets_the_input_its_output_routes():
    """NEST_FADER_SCRIPT enables the block of the input routed: the reset follows it."""
    tag = "\n".join(["sync /lumensynth/sources/output1=2", "1=Zoom", "2=Mix", reset_word([A, B])])
    c = Control(touchosc_export.NEST_FADER_SCRIPT + DOUBLE_TAP_SCRIPT, tag, (False, True, True))
    c.at(-5000).move(x=0.3).tap(0, 0.8).tap(150, 0.8)
    assert c.sent[-1] == (B + "/reset", [])
