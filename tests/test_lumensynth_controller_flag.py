"""The on_controller flag (scoobiekw/MagicLumenSynth#688): which of an instance's parameters the
controller layout shows. All of them, but those its "on_controller" field says false for, as a
Group's Control says for itself (test_lumensynth_groups.py). What the generated layout does with
it is in test_lumensynth_touchosc.py. No GL."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import controller_flag  # noqa: E402
from lumensynth import groups  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402

PATTERN = load_manifest(os.path.join(MODULES_DIR, "pattern"))


def test_every_parameter_is_on_the_controller_until_its_instance_says_otherwise():
    assert controller_flag.off(PATTERN, {}) == frozenset()
    assert controller_flag.off(PATTERN, {"id": "pattern1", "on_controller": {"zoom": False, "spin": False}}) == {"zoom", "spin"}
    assert controller_flag.shown(PATTERN, {"on_controller": {"zoom": False}}, "spin")
    assert not controller_flag.shown(PATTERN, {"on_controller": {"zoom": False}}, "zoom")


def test_only_false_says_anything_and_a_parameter_is_matched_as_osc_matches_it():
    raw = {"on_controller": {"zoom": True, "spin": 0, "Curl": False, "gone": False}}
    assert controller_flag.off(PATTERN, raw) == {"curl"}             # true and a non-bool: shown; "gone": the module has none
    assert controller_flag.off(PATTERN, {"on_controller": ["zoom"]}) == frozenset()
    assert controller_flag.off(PATTERN, None) == frozenset()


def test_it_is_the_name_a_groups_control_carries():
    assert controller_flag.FIELD == groups.ON_CONTROLLER == "on_controller"
