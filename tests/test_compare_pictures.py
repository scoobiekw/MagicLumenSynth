"""tools/compare_pictures.py: the states it draws a patch in, and what it says of two sets of pictures."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import compare_pictures  # noqa: E402


def flat(level, size=(4, 2)):
    return np.full((size[1], size[0], 3), level, np.uint8)


def test_a_layer_is_drawn_at_every_level_and_in_every_mode_above_none():
    got = dict(compare_pictures.states([("comp", 2, ["alpha", "xor"])]))
    assert got == {"as it opens": {}, "comp/opacity2 1": {"comp/opacity2": 1.0}, "comp/opacity2 0.5": {"comp/opacity2": 0.5},
                   "comp/opacity2 0": {"comp/opacity2": 0.0},
                   **{f"comp/opacity2 {level:g}, comp/mode2 {mode}": {"comp/opacity2": level, "comp/mode2": mode}
                      for mode in ("alpha", "xor") for level in (1.0, 0.5)}}


def test_the_most_changed_comes_first_and_a_picture_gone_black_says_so():
    was = {"same": flat(90), "rounding": flat(90), "dimmer": flat(200), "gone": flat(120), "lit": flat(0)}
    now = {"same": flat(90), "rounding": flat(92), "dimmer": flat(150), "gone": flat(0), "lit": flat(10)}
    assert [text for _, text, *_ in compare_pictures.differences(was, now)] == [
        "gone: mean level 120 -> 0, 100% of the picture - now black", "dimmer: mean level 200 -> 150, 100% of the picture",
        "lit: mean level 0 -> 10, 100% of the picture - was black"]


def test_a_picture_only_one_has_or_of_another_size_is_a_difference():
    said = compare_pictures.differences({"old": flat(1), "wide": flat(9)}, {"new": flat(1), "wide": flat(9, (8, 2))})
    assert sorted(text for _, text, *_ in said) == ["new: only now", "old: only before", "wide: 4x2 -> 8x2"]
