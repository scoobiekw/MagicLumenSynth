"""Performance marks (scoobiekw/MagicLumenSynth#552): each instance's parameters marked to play
live, by default its module's (a manifest's "perform", a shader dialect's rule), overridden per
parameter in the instance's "performance" field. Not the Perform view (test_lumensynth_perform.py).

The manifest and edit-level tests need no GL; the Host ones skip without an OpenGL 3.3 context."""
import copy
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import edits  # noqa: E402
from lumensynth import graph_history  # noqa: E402
from lumensynth import milkdrop_sources  # noqa: E402
from lumensynth import performance_marks  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_groups import PATTERNS  # noqa: E402
from test_lumensynth_groups import chain  # noqa: E402

PATTERN = load_manifest(os.path.join(MODULES_DIR, "pattern"))
PATTERN_MARKED = ["spacing", "weight", "count", "curl", "zoom", "angle", "spin", "flow", "offset_x", "offset_y",
                  "color", "opacity", "background"]


def mark(patch, iid, pid, marked=True):
    return edits.apply(patch, [{"op": "mark_for_performance", "param": [iid, pid], "marked": marked}])


# --- Defaults: manifests and the shader dialects

def test_a_fresh_instance_has_its_manifests_marks_in_the_modules_order():
    assert performance_marks.marked(PATTERN, {"id": "pattern1", "module": "pattern"}) == PATTERN_MARKED


def test_a_manifests_perform_is_true_or_false(tmp_path):
    raw = json.load(open(os.path.join(MODULES_DIR, "solid", "manifest.json"), encoding="utf-8"))
    raw["parameters"][1]["perform"] = "yes"
    (tmp_path / "manifest.json").write_text(json.dumps(raw), encoding="utf-8")
    for f in os.listdir(os.path.join(MODULES_DIR, "solid")):
        if f != "manifest.json":
            (tmp_path / f).write_bytes(open(os.path.join(MODULES_DIR, "solid", f), "rb").read())
    with pytest.raises(ManifestError, match="perform is true or false"):
        load_manifest(str(tmp_path))


def test_every_bundled_generator_and_effect_that_plays_live_marks_a_few_and_routers_none():
    marks = {}
    for folder in os.listdir(MODULES_DIR):
        m = load_manifest(os.path.join(MODULES_DIR, folder))
        marks[m.id] = [p.id for p in m.parameters if p.perform]
    for mid in ("pattern", "interference", "polarizer", "solid", "color", "feedback", "geometry", "twirl",
                "rgb_shift", "media", "mixer", "strobe"):
        assert 0 < len(marks[mid]) <= 14, mid              # the rig's 14 faders
    for mid in ("matrix", "router", "video_out", "mapping", "viewer"):
        assert marks[mid] == [], mid


def test_milkdrop_marks_its_motion_decay_time_speed_and_audio_response():
    m = milkdrop_sources.load("[preset00]\nzoom=1.01\n", "Someone - Test")
    assert [p.id for p in m.parameters if p.perform] == ["zoom", "rot", "warp", "dx", "dy", "sx", "sy", "decay",
                                                         "speed", "audio"]


ISF = """/*{"INPUTS": [{"NAME": "inputImage", "TYPE": "image"},
 {"NAME": "amount", "TYPE": "float", "DEFAULT": 0.5}, {"NAME": "flip", "TYPE": "bool", "DEFAULT": false}]}*/
void main() { gl_FragColor = IMG_THIS_PIXEL(inputImage) * amount; }
"""


def test_isf_marks_every_input_and_its_time_speed_but_not_mix():
    m = shader_sources.load_isf(ISF, "Amount")
    assert [p.id for p in m.parameters if p.perform] == ["amount", "flip", "TIME"]
    assert m.parameter("mix") is not None and not m.parameter("mix").perform


def test_shadertoy_marks_its_time_speed_and_mouse_position():
    m = shader_sources.load_shadertoy(shader_sources.pasted(
        {"Image": "void mainImage(out vec4 c, in vec2 p) { c = texture(iChannel0, p); }"}, "Toy"), "Toy")
    assert [p.id for p in m.parameters if p.perform] == ["iTime", "iMouse.x", "iMouse.y"]


# --- The override: an instance's "performance" field (edits.py, performance_marks.py)

def test_a_mark_is_kept_in_the_instance_and_overrides_the_default():
    patch = mark(mark(chain(), "KEY1", "tolerance", False), "key1", "view")
    raw = next(i for i in patch["instances"] if i["id"] == "key1")
    assert raw["performance"] == {"tolerance": False, "view": True}
    key = load_manifest(os.path.join(MODULES_DIR, "key"))
    assert performance_marks.marked(key, raw) == ["softness", "spill", "grow", "blur", "view"]
    assert "mark_for_performance" in edits.IN_PLACE                 # compiles nothing


def test_normalize_keeps_only_marks_that_differ_from_the_module():
    raw = {"id": "pattern1", "performance": {"Spin": False, "pattern": False, "zoom": True, "gone": True}}
    performance_marks.normalize(raw, PATTERN)
    assert raw["performance"] == {"spin": False, "gone": True}      # gone: a parameter it no longer has, kept
    raw = {"id": "pattern1", "performance": {"spin": True}}
    assert "performance" not in performance_marks.normalize(raw, PATTERN)


def test_a_mark_edit_names_an_instance_and_says_true_or_false():
    with pytest.raises(ManifestError, match="true or false"):
        edits.apply(chain(), [{"op": "mark_for_performance", "param": ["key1", "tolerance"]}])
    with pytest.raises(ManifestError, match="no instance"):
        mark(chain(), "nobody", "tolerance")


def test_each_mark_has_its_own_undo_label():
    assert graph_history.label(chain(), [{"op": "mark_for_performance", "param": ["key1", "view"], "marked": True}]) \
        == "Mark Key 1 view for performance"
    assert graph_history.label(chain(), [{"op": "mark_for_performance", "param": ["color1", "hue_shift"],
                                          "marked": False}]) == "Unmark Color 1 hue shift for performance"


# --- The Host: the API, Undo, save and load

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx):
    return Host((96, 64), ctx=ctx, module_dirs=[MODULES_DIR])


def test_the_api_gives_an_instances_marked_parameters_in_order_and_a_mark_survives_save_and_load(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        assert h.performance_marked("LEFT") == PATTERN_MARKED
        h.apply_edits([{"op": "mark_for_performance", "param": ["left", "spin"], "marked": False},
                       {"op": "mark_for_performance", "param": ["left", "pattern"], "marked": True}])
        assert h.performance_marked("left") == ["pattern", *[p for p in PATTERN_MARKED if p != "spin"]]
        assert h.performance_marked("right") == PATTERN_MARKED          # each instance its own
        saved = h.patch()
        assert next(i for i in saved["instances"] if i["id"] == "left")["performance"] == \
            {"spin": False, "pattern": True}
        assert all("performance" not in i for i in saved["instances"] if i["id"] != "left")
    with make_host(ctx) as h:
        h.load_patch(json.loads(json.dumps(saved)))
        assert h.performance_marked("left") == ["pattern", *[p for p in PATTERN_MARKED if p != "spin"]]
        with pytest.raises(KeyError):
            h.performance_marked("nobody")


def test_marking_back_to_the_default_leaves_the_patch_as_it_was(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        before = h.patch()
        h.apply_edits([{"op": "mark_for_performance", "param": ["left", "spin"], "marked": False}])
        h.apply_edits([{"op": "mark_for_performance", "param": ["left", "spin"], "marked": True}])
        assert h.patch() == before


def test_a_mark_is_one_undo_step_and_redo_brings_it_back(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        h.apply_edits([{"op": "mark_for_performance", "param": ["left", "spin"], "marked": False}])
        assert h.history()["undo"] == "Unmark left spin for performance"
        h.undo()
        assert h.performance_marked("left") == PATTERN_MARKED
        assert all("performance" not in i for i in h.patch()["instances"])
        h.redo()
        assert "spin" not in h.performance_marked("left")


def test_a_mark_on_a_parameter_the_module_hasnt_is_refused_and_nothing_changes(ctx):
    with make_host(ctx) as h:
        h.load_patch(copy.deepcopy(PATTERNS))
        before = h.patch()
        with pytest.raises(ManifestError, match="no parameter"):
            h.apply_edits([{"op": "mark_for_performance", "param": ["left", "nope"], "marked": True}])
        assert h.patch() == before


def test_a_grown_rows_parameters_are_marked_by_their_declaration(ctx):
    with make_host(ctx) as h:
        h.load_patch(chain())
        assert h.performance_marked("compositor1") == ["opacity1", "opacity2"]


def test_a_saved_override_is_read_as_the_modules_parameter_ignoring_case():
    raw = {"id": "pattern1", "performance": {"SPIN": False, "Pattern": True, "nope": "x"}}
    assert performance_marks.marked(PATTERN, raw) == ["pattern", *[p for p in PATTERN_MARKED if p != "spin"]]


def test_a_malformed_field_is_read_as_none_and_moving_a_box_still_applies(ctx):
    with make_host(ctx) as h:
        patch = copy.deepcopy(PATTERNS)
        patch["instances"][1]["performance"] = ["spin"]
        h.load_patch(patch)
        assert h.performance_marked("left") == PATTERN_MARKED
        h.apply_edits([{"op": "place", "id": "left", "position": [10, 10]}])
        assert next(i for i in h.patch()["instances"] if i["id"] == "left")["position"] == [10, 10]


def test_a_row_grown_in_the_same_batch_can_be_marked(ctx):
    with make_host(ctx) as h:
        h.load_patch(chain())
        h.apply_edits([{"op": "add_wire", "from": ["key1", "picture"], "to": ["compositor1", "layer2"]},
                       {"op": "mark_for_performance", "param": ["compositor1", "opacity3"], "marked": False}])
        assert h.performance_marked("compositor1") == ["opacity1", "opacity2"]
