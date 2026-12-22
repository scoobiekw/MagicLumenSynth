"""The Physics presets (scoobiekw/MagicLumenSynth#762): built-in Groups of the Group library under
Physics/, each a real optical thing made of the modules the app already has, with Controls named
for performing. Each swaps in through the Group library's Swap and draws a picture that isn't
empty or flat.

The library-level tests need no GL; the Host ones skip without an OpenGL 3.3 context."""
import copy
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402
from lumensynth import Host  # noqa: E402
from lumensynth import group_library  # noqa: E402
from lumensynth import groups  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.rig import STARTER_PATCH  # noqa: E402

PHYSICS = ["Physics/Double slit", "Physics/Fresnel lens", "Physics/Newton's rings", "Physics/Thin film (still)",
           "Physics/Wire mesh"]
LUMA = np.array([0.2126, 0.7152, 0.0722])


def manifest(module):
    with open(os.path.join(MODULES_DIR, module, "manifest.json"), encoding="utf-8") as f:
        return json.load(f)


def test_the_physics_groups_are_built_in_groups_in_the_physics_folder(tmp_path):
    listed = {g["name"]: g for g in group_library.GroupLibrary(str(tmp_path)).listing()}
    for name in PHYSICS:
        g = listed[name]
        assert g["builtin"] and g["folder"] == ["Physics"] and not g["look"]
        assert len(g["description"]) > 40                     # what it models and which Controls matter
    menu = group_library.GroupLibrary(str(tmp_path)).menu()
    folder = next(item for item in menu if item.get("label") == "Physics")
    assert sorted(item["library_group"] for item in folder["items"]) == sorted(PHYSICS)


@pytest.mark.parametrize("name", PHYSICS)
def test_a_physics_group_is_built_of_the_modules_the_app_has(name, tmp_path):
    doc = group_library.GroupLibrary(str(tmp_path)).read(name)
    group_library.to_clip(doc)                                # a Group this build can place
    by_id = {i["id"]: i for i in doc["instances"]}
    for i in doc["instances"]:
        m = manifest(i["module"])                             # no new module: each is one the app ships
        assert i["version"] == m["version"]
        params = {p["id"]: p for p in m["parameters"]}
        assert set(i["params"]) <= set(params)
        for pid, (lo, hi) in i.get("range", {}).items():      # a Control's narrowed Range stays in the module's
            assert params[pid]["range"][0] <= lo < hi <= params[pid]["range"][1]
    controls = doc["group"]["controls"]
    assert len(controls) >= 3
    assert len({c["name"] for c in controls}) == len(controls)
    for c in controls:                                        # each names a parameter of a member
        iid, pid = c["param"]
        assert c["id"] == pid or c["id"].startswith(pid + "_")
        p = {p["id"]: p for p in manifest(by_id[iid]["module"])["parameters"]}[pid]
        assert p["type"] == "float"
        value = by_id[iid]["params"].get(pid, p["default"])
        lo, hi = by_id[iid].get("range", {}).get(pid, p["range"])
        assert lo <= value <= hi                              # it opens inside its Range


@pytest.fixture(scope="module")
def ctx():
    c = standalone_context(330)
    yield c
    c.release()


@pytest.mark.parametrize("name", PHYSICS)
def test_a_physics_group_swaps_in_and_draws_a_frame_that_isnt_empty_or_flat(ctx, tmp_path, name):
    with Host((320, 180), ctx=ctx, folder=str(tmp_path)) as h:
        h.load_patch(copy.deepcopy(STARTER_PATCH))
        assert h.apply_control_message("/lumensynth/group1/swap", [name])
        g = groups.find(h.patch(), "group1")
        assert g["library"]["name"] == name
        (out,) = [p["port"] for p in g["ports"] if p["dir"] == "out"]
        assert any(w["from"] == out and w["to"] == ["routera", "input1"] for w in h.patch()["wires"])
        for t in (0.0, 0.5):
            h.set_time(t)
            h.run_frame()
        picture = h.read_output(*out)
    assert picture[..., 3].min() > 0.99 or picture[..., 3].mean() > 0.5     # it covers the frame
    lum = picture[..., :3] @ LUMA
    assert lum.mean() > 0.03                                  # not empty
    assert lum.std() > 0.03 and np.ptp(lum) > 0.2             # not flat
