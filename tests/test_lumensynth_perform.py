"""The Perform view (scoobiekw/MagicLumenSynth#403): the parameters picked for the show, from any
instance, in a pane of their own. Like a Group's Controls it is a view: the patch's "perform"
field holds [instance, parameter] entries, nothing compiles when it changes, and an entry is the
parameter itself, at the instance's own address.

The edit-level tests need no GL; the Host ones skip without an OpenGL 3.3 context."""
import copy
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import graph_history  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_groups import PATTERNS  # noqa: E402
from test_lumensynth_groups import chain  # noqa: E402


def pick(patch, iid, pid, **kw):
    return edits.apply(patch, [{"op": "show_in_perform", "param": [iid, pid], **kw}])


# --- The patch's "perform" field (edits.py, perform.py)

def test_parameters_are_picked_from_any_instance_in_order_named_moved_and_removed():
    patch = pick(pick(chain(), "key1", "tolerance"), "COLOR1", "hue_shift", name="Hue")
    patch = pick(patch, "media1", "speed")
    assert patch["perform"] == [{"param": ["key1", "tolerance"]}, {"param": ["color1", "hue_shift"], "name": "Hue"},
                                {"param": ["media1", "speed"]}]
    patch = edits.apply(patch, [{"op": "move_in_perform", "param": ["media1", "speed"], "to": 0}])
    assert [e["param"][0] for e in patch["perform"]] == ["media1", "key1", "color1"]
    patch = edits.apply(patch, [{"op": "remove_from_perform", "param": ["key1", "tolerance"]}])
    assert [e["param"][0] for e in patch["perform"]] == ["media1", "color1"]
    with pytest.raises(ManifestError, match="already"):
        pick(patch, "color1", "hue_shift")
    with pytest.raises(ManifestError, match="isn't in the Perform view"):
        edits.apply(patch, [{"op": "remove_from_perform", "param": ["key1", "tolerance"]}])


def test_the_last_entry_removed_takes_the_field_away_so_the_patch_is_as_it_was():
    patch = edits.apply(pick(chain(), "key1", "tolerance"),
                        [{"op": "remove_from_perform", "param": ["key1", "tolerance"]}])
    assert patch == edits.apply(chain(), [])


def test_removing_an_instance_takes_its_entries_and_nothing_compiles_for_an_entry():
    patch = pick(pick(chain(), "key1", "tolerance"), "color1", "hue_shift")
    patch = edits.apply(patch, [{"op": "remove_instance", "id": "key1"}])
    assert patch["perform"] == [{"param": ["color1", "hue_shift"]}]
    assert {"show_in_perform", "remove_from_perform", "move_in_perform"} <= set(edits.IN_PLACE)


def test_each_perform_edit_has_its_own_undo_label():
    assert graph_history.label(chain(), [{"op": "show_in_perform", "param": ["key1", "tolerance"]}]) \
        == "Show key1 tolerance in the Perform view"
    assert graph_history.label(chain(), [{"op": "remove_from_perform", "param": ["color1", "hue_shift"]}]) \
        == "Remove color1 hue shift from the Perform view"


# --- The Host

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx):
    return Host((96, 64), ctx=ctx, module_dirs=[MODULES_DIR])


def test_the_view_is_saved_with_the_patch_follows_a_renamed_id_and_drops_a_gone_instance(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "show_in_perform", "param": ["left", "spin"]},
                       {"op": "show_in_perform", "param": ["fringes", "wavelength"], "name": "Colour"}])
        assert h.patch()["perform"] == [{"param": ["left", "spin"]},
                                        {"param": ["fringes", "wavelength"], "name": "Colour"}]
        h.rename_instance("left", "spinner")
        assert h.patch()["perform"][0] == {"param": ["spinner", "spin"]}
        saved = h.patch()
        saved["perform"].append({"param": ["gone", "x"]})
        h.load_patch(saved)
        assert h.patch()["perform"] == [{"param": ["spinner", "spin"]},
                                        {"param": ["fringes", "wavelength"], "name": "Colour"}]
        assert h.apply_control_message("/lumensynth/spinner/spin", [20.0])     # the entry is the parameter itself
        assert h.patch()["instances"][1]["params"]["spin"] == 20.0


def test_picking_is_one_undo_step(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "show_in_perform", "param": ["left", "spin"]}])
        assert h.history()["undo"] == "Show left spin in the Perform view"
        h.undo()
        assert "perform" not in h.patch()


def test_an_entry_on_a_parameter_the_module_hasnt_is_refused_and_nothing_changes(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        before = h.patch()
        with pytest.raises(ManifestError, match="no parameter"):
            h.apply_edits([{"op": "show_in_perform", "param": ["left", "nope"]}])
        assert h.patch() == before
