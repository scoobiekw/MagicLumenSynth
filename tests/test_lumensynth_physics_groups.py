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
        per_port = {pid for pid, p in params.items() if p.get("per_port")}       # a Compositor's mode<n>
        assert {pid.rstrip("0123456789") if pid.rstrip("0123456789") in per_port else pid
                for pid in i["params"]} <= set(params)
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


def _draw(ctx, tmp_path, name, size=(320, 180)):
    with Host(size, ctx=ctx, folder=str(tmp_path)) as h:
        h.load_patch(copy.deepcopy(STARTER_PATCH))
        assert h.apply_control_message("/lumensynth/group1/swap", [name])
        (out,) = [p["port"] for p in groups.find(h.patch(), "group1")["ports"] if p["dir"] == "out"]
        h.run_frame()
        return h.read_output(*out)


def test_newtons_rings_are_reflected_light_so_the_centre_where_the_lens_touches_is_black(ctx, tmp_path):
    doc = group_library.GroupLibrary(str(tmp_path)).read("Physics/Newton's rings")
    gap = {i["id"]: i for i in doc["instances"]}["gap"]
    assert gap["params"]["reflected"] and gap["params"]["path_offset"] == 0
    picture = _draw(ctx, tmp_path, "Physics/Newton's rings")
    h, w = picture.shape[:2]
    centre = picture[h // 2 - 2:h // 2 + 3, w // 2 - 2:w // 2 + 3, :3]
    assert centre.max() < 0.03                                # black at every wavelength, not dark blue
    assert (picture[..., :3] @ LUMA).max() > 0.5              # and bright rings round it


def test_the_wire_mesh_is_light_through_two_meshes_multiplied(ctx, tmp_path):
    doc = group_library.GroupLibrary(str(tmp_path)).read("Physics/Wire mesh")
    by_id = {i["id"]: i for i in doc["instances"]}
    layers = {w["to"][1]: w["from"][0] for w in doc["wires"] if w["to"][0] == "overlay"}
    assert by_id["overlay"]["module"] == "compositor"
    assert by_id[layers["layer1"]]["module"] == "solid"       # the light behind
    for n in (2, 3):                                          # each mesh multiplies it: its wires block the light
        assert by_id[layers[f"layer{n}"]]["module"] == "pattern"
        assert by_id["overlay"]["params"][f"mode{n}"] == "multiply"
    light = by_id[layers["layer1"]]["params"]["color"]
    picture = _draw(ctx, tmp_path, "Physics/Wire mesh")
    lum = picture[..., :3] @ LUMA
    assert lum.min() < 0.1                                    # dark where the wires are (smoothed at this size)
    light_lum = np.array([int(light[i:i + 2], 16) / 255 for i in (1, 3, 5)]) @ LUMA
    assert 0.7 < lum.max() <= light_lum + 0.01                # multiplying only takes light away
