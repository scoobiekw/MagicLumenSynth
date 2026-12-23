"""The on_controller flag (scoobiekw/MagicLumenSynth#688): which of an instance's parameters the
controller layout shows. All of them, but those its "on_controller" field says false for, as a
Group's Control says for itself (test_lumensynth_groups.py). What the generated layout does with
it is in test_lumensynth_touchosc.py. No GL."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gl_context import standalone_context  # noqa: E402
from lumensynth import controller_flag  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import graph_history  # noqa: E402
from lumensynth import groups  # noqa: E402
from lumensynth.host import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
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


# --- the edit (scoobiekw/MagicLumenSynth#835): the page's menu item

def patch():
    return {"format": 5, "canvas": [32, 18], "wires": [], "instances": [{"id": "pattern1", "module": "pattern", "name": "Rings"}],
            "groups": [{"id": "group1", "name": "Deck", "members": ["pattern1"], "ports": [],
                        "controls": [{"id": "spin", "name": "Turn", "param": ["pattern1", "spin"], "touchosc": False}]}]}


def flag(p, shown, **what):
    return edits.apply(p, [{"op": "on_controller", "shown": shown, **what}])


def test_a_parameter_is_taken_off_the_controller_and_put_back_leaving_the_patch_as_it_was():
    off = flag(patch(), False, param=["PATTERN1", "zoom"])
    assert off["instances"][0]["on_controller"] == {"zoom": False}
    assert flag(off, True, param=["pattern1", "Zoom"]) == patch()
    assert "on_controller" in edits.IN_PLACE                        # compiles nothing


def test_a_groups_control_is_flagged_on_itself_and_its_old_flag_goes():
    on = flag(patch(), True, id="group1", control="spin")
    assert groups.on_controller(on["groups"][0]["controls"][0]) and "touchosc" not in on["groups"][0]["controls"][0]
    off = flag(on, False, id="group1", control="spin")["groups"][0]["controls"][0]
    assert off["on_controller"] is False and "on_controller" not in on["instances"][0]


def test_a_flag_edit_that_cant_be_done_says_why_and_each_has_an_undo_label():
    with pytest.raises(ManifestError, match="true or false"):
        edits.apply(patch(), [{"op": "on_controller", "param": ["pattern1", "zoom"]}])
    with pytest.raises(ManifestError, match="no instance"):
        flag(patch(), False, param=["nobody", "zoom"])
    with pytest.raises(ManifestError, match="has no Control"):
        flag(patch(), False, id="group1", control="zoom")
    assert graph_history.label(patch(), [{"op": "on_controller", "param": ["pattern1", "zoom"], "shown": False}]) == "Leave Rings zoom off the controller"
    assert graph_history.label(patch(), [{"op": "on_controller", "id": "group1", "control": "spin", "shown": True}]) == "Put Deck Turn on the controller"


def test_the_running_patch_takes_a_flag_and_undo_takes_it_back(tmp_path):
    ctx = standalone_context(330)
    with Host((32, 18), ctx=ctx, folder=str(tmp_path)) as h:
        h.load_patch(patch())
        h.apply_edits([{"op": "on_controller", "param": ["pattern1", "ZOOM"], "shown": False}])
        assert controller_flag.off(PATTERN, h.graph.instances["pattern1"].extra) == {"zoom"}
        assert h.patch()["instances"][0]["on_controller"] == {"zoom": False}        # its module's id for it
        with pytest.raises(ManifestError, match="has no parameter"):
            h.apply_edits([{"op": "on_controller", "param": ["pattern1", "nothing"], "shown": False}])
        h.undo()
        assert "on_controller" not in h.patch()["instances"][0] and not controller_flag.off(PATTERN, h.graph.instances["pattern1"].extra)
    ctx.release()
