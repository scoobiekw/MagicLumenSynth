"""tools/list_displays.py, the projector session's pre-flight: it numbers and names the displays as
the projector windows do, and warns about what gets in the way of a blend. No displays needed:
these give it lists."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import list_displays  # noqa: E402

MAIN = ("Laptop", r"\\.\DISPLAY1", 0, 0, 2560, 1600, 60, 1.5)


def projector(n, w=1920, h=1080, hz=60, scale=1.0, name="EPSON PJ"):
    return (name, rf"\\.\DISPLAY{n + 1}", 2560 + (n - 1) * w, 0, w, h, hz, scale)


def test_three_matching_projectors_pass_and_are_named_as_the_projector_window_names_them():
    lines, warn = list_displays.report([MAIN[:7] + (1.0,), projector(1), projector(2), projector(3)],
                                       expect=(1920, 1080), projectors=3)
    assert warn == []
    assert lines[0].startswith("1: Laptop  2560 x 1600  60 Hz  scaling 100 %") and "[the app's]" in lines[0]
    assert [ln.split("  ")[0] for ln in lines[1:]] == ["2: EPSON PJ", "3: EPSON PJ 2", "4: EPSON PJ 3"]


@pytest.mark.parametrize("displays, says", [
    ([MAIN, projector(1), projector(2), projector(3)], "display 1 (Laptop) is at 150 % scaling"),
    ([MAIN[:7] + (1.0,), projector(1), projector(2, hz=50), projector(3)], "refresh rates differ (2: 60 Hz, 3: 50 Hz, 4: 60 Hz)"),
    ([MAIN[:7] + (1.0,), projector(1), projector(2, w=1280, h=800), projector(3)], "display 3 (EPSON PJ) is 1280 x 800, not 1920 x 1080"),
    ([MAIN[:7] + (1.0,), projector(1), projector(2)], "3 display(s): 3 projector(s) and the app's own need 4"),
])
def test_what_gets_in_the_way_is_a_warning(displays, says):
    _, warn = list_displays.report(displays, expect=(1920, 1080), projectors=3)
    assert any(says in w for w in warn), warn


def test_a_4k_splitter_at_30_hz_is_a_warning():
    quad = ("4K controller", r"\\.\DISPLAY2", 2560, 0, 3840, 2160, 30, 1.0)
    _, warn = list_displays.report([MAIN[:7] + (1.0,), quad], expect=(3840, 2160), projectors=1, hz=60)
    assert warn == ["display 2 (4K controller) is at 30 Hz, not 60: set it in Advanced display "
                    "(and check the splitter's EDID offers it)"]


def test_a_size_is_width_by_height():
    assert list_displays.size("1920x1080") == (1920, 1080)
    with pytest.raises(Exception):
        list_displays.size("1080p")


def test_the_app_can_be_on_another_display_and_then_display_1_is_checked_as_a_projector():
    four_k = ("Control", r"\\.\DISPLAY4", -3840, 0, 3840, 2160, 60, 1.0)
    lines, warn = list_displays.report([projector(1), projector(2), projector(3), four_k],
                                       expect=(1920, 1080), projectors=3, app=4)
    assert warn == [] and "[the app's]" in lines[3] and "[projector?]" in lines[0]
    _, warn = list_displays.report([projector(1, hz=50), projector(2), projector(3), four_k],
                                   expect=(1920, 1080), projectors=3, app=4)
    assert any("1: 50 Hz" in w for w in warn), warn
