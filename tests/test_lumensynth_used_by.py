"""Used by (scoobiekw/MagicLumenSynth#476, design: #267, docs/adr/0012): which saved patches (the
Patches library), Groups (the Group library, in sub-folders too) and Presets use a module, and
whether the running patch does, shown in the Shader manager's details and worded for Delete (#477)."""
import json
import os
import sys
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import used_by  # noqa: E402
from test_lumensynth_app import App  # noqa: E402
from test_lumensynth_app import needs_gl  # noqa: E402


def write(path, doc):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")


def patch(*modules):
    return {"format": 5, "instances": [{"id": f"{m}{n}", "module": m, "version": "0.1.0", "params": {}}
                                       for n, m in enumerate(modules, 1)], "wires": []}


def group(*modules):
    return {**patch(*modules), "format": 1, "name": "G", "revision": 1,
            "group": {"name": "G 1", "ports": [], "controls": []}}


def library(settings):
    write(settings / "patches" / "Club.json", patch("isf_glow", "pattern"))
    write(settings / "patches" / "Dawn.json", patch("isf_glow", "isf_glow"))      # counted once
    write(settings / "patches" / "Quiet.json", patch("pattern"))
    write(settings / "Groups" / "Layers" / "Glow FX.json", group("isf_glow"))      # a Group in a sub-folder
    write(settings / "Groups" / "Plain.json", group("pattern"))
    write(settings / "presets" / "isf_glow" / "Soft.json", {"format": 1, "module": "isf_glow", "params": {}})
    write(settings / "presets" / "pattern" / "Busy.json", {"format": 1, "module": "pattern", "params": {}})


def test_it_counts_saved_patches_library_groups_and_presets_and_names_the_patches(tmp_path):
    library(tmp_path)
    index = used_by.Index(tmp_path)
    used = index.of("isf_glow")
    assert used == {"patches": ["Club", "Dawn"], "groups": ["Layers/Glow FX"], "presets": ["Soft"], "running": False}
    assert index.of("pattern") == {"patches": ["Club", "Quiet"], "groups": ["Plain"], "presets": ["Busy"], "running": False}
    assert index.of("isf_none") == {"patches": [], "groups": [], "presets": [], "running": False}
    assert used_by.text(used) == "Used by: 2 patches (Club, Dawn), 1 Group and 1 Preset"


def test_the_running_patch_counts_without_a_save(tmp_path):
    library(tmp_path)
    used = used_by.Index(tmp_path).of("isf_wave", running={"isf_wave", "pattern"})
    assert used == {"patches": [], "groups": [], "presets": [], "running": True}
    assert used_by.text(used) == "Used by: the running patch"


def test_the_wording_names_a_few_patches_and_counts_the_rest():
    used = {"patches": ["Club", "Dawn", "Eve", "Fog"], "groups": ["A", "B"], "presets": ["P", "Q"], "running": True}
    assert used_by.text(used) == "Used by: 4 patches (Club, Dawn, Eve, …), 2 Groups, 2 Presets and the running patch"
    assert used_by.text({"patches": [], "groups": [], "presets": [], "running": False}) == (
        "Not used by a saved patch, Group or Preset, nor the running patch")


def test_patch_files_outside_the_patches_library_arent_searched(tmp_path):
    write(tmp_path / "Elsewhere.json", patch("isf_glow"))
    write(tmp_path / "patches" / "old" / "Nested.json", patch("isf_glow"))       # the library has no sub-folders
    assert used_by.Index(tmp_path).of("isf_glow")["patches"] == []


def test_a_damaged_or_odd_file_is_skipped(tmp_path):
    write(tmp_path / "patches" / "Broken.json", '{"instances": [')
    write(tmp_path / "patches" / "Odd.json", {"instances": [7, {"module": 3}, {"id": "x"}]})
    write(tmp_path / "patches" / "List.json", [1, 2])
    write(tmp_path / "patches" / "Good.json", patch("isf_glow"))
    assert used_by.Index(tmp_path).of("isf_glow")["patches"] == ["Good"]


def test_a_replaced_module_counts_as_what_replaced_it(tmp_path):
    write(tmp_path / "patches" / "Old.json", patch("spout_out"))
    write(tmp_path / "presets" / "spout_out" / "Wide.json", {"format": 1, "module": "spout_out", "params": {}})
    write(tmp_path / "presets" / "video_out" / "Narrow.json", {"format": 1, "module": "video_out", "params": {}})
    used = used_by.Index(tmp_path).of("video_out")
    assert used["patches"] == ["Old"] and used["presets"] == ["Narrow", "Wide"]


def test_it_is_built_again_after_saves_reading_only_the_files_that_changed(tmp_path, monkeypatch):
    library(tmp_path)
    index = used_by.Index(tmp_path)
    assert index.of("isf_glow")["patches"] == ["Club", "Dawn"]
    write(tmp_path / "patches" / "Eve.json", patch("isf_glow"))
    os.remove(tmp_path / "patches" / "Club.json")
    write(tmp_path / "presets" / "isf_glow" / "Bright.json", {"format": 1, "module": "isf_glow", "params": {}})
    read = []
    real = used_by._modules
    monkeypatch.setattr(used_by, "_modules", lambda path: read.append(os.path.basename(path)) or real(path))
    index.build()
    assert index.of("isf_glow") == {"patches": ["Dawn", "Eve"], "groups": ["Layers/Glow FX"],
                                    "presets": ["Bright", "Soft"], "running": False}
    assert read == ["Eve.json"]                     # the others were read before and haven't changed


def test_no_settings_folder_uses_nothing():
    assert used_by.Index(None).of("isf_glow") == {"patches": [], "groups": [], "presets": [], "running": False}


def test_the_delete_warning_says_what_happens_to_the_patches_by_kind():
    used = {"patches": ["Club", "Dawn"], "groups": ["FX"], "presets": [], "running": True}
    for kind in ("ISF", "Shadertoy", "MilkDrop"):
        assert used_by.warning(used, kind) == (
            "Used by: 2 patches (Club, Dawn), 1 Group and the running patch. Those patches still open: they carry the shader.")
    assert used_by.warning(used, "FFGL") == (
        "Used by: 2 patches (Club, Dawn), 1 Group and the running patch. Those patches and Groups open with a placeholder for it.")
    grouped = {"patches": [], "groups": ["FX"], "presets": [], "running": False}
    assert used_by.warning(grouped, "FFGL") == "Used by: 1 Group. Those patches and Groups open with a placeholder for it."
    assert used_by.warning(grouped, "ISF") == "Used by: 1 Group."
    assert used_by.warning(used, None) == "Used by: 2 patches (Club, Dawn), 1 Group and the running patch."   # not a shader
    assert used_by.warning({"patches": [], "groups": [], "presets": [], "running": False}, "ISF") == ""


@pytest.mark.timing
def test_two_hundred_saved_patches_are_indexed_in_under_a_second(tmp_path):
    big = patch(*[f"isf_s{n % 40}" for n in range(60)])
    for n in range(200):
        write(tmp_path / "patches" / f"Patch {n}.json", big)
    start = time.perf_counter()
    index = used_by.Index(tmp_path)
    took = time.perf_counter() - start
    assert len(index.of("isf_s3")["patches"]) == 200
    assert took < 1.0, f"{took:.3f} s"


def test_the_app_says_what_uses_a_shader_the_running_patch_without_a_save(tmp_path):
    needs_gl()
    settings = tmp_path / "settings"
    write(settings / "Shaders" / "ISF" / "Glow.fs", '/*{"INPUTS": []}*/\nvoid main() { gl_FragColor = vec4(0.5); }\n')
    library(settings)
    app = App(settings)
    try:
        used = app.json("/api/used_by?id=isf_glow")
        assert used["ok"] is True and used["patches"] == ["Club", "Dawn"] and used["running"] is False
        assert used["text"] == "Used by: 2 patches (Club, Dawn), 1 Group and 1 Preset"
        assert used["warning"].endswith("Those patches still open: they carry the shader.")
        assert app.post("/api/edit", {"edits": [{"op": "add_instance", "instance": {"module": "isf_glow"}}]})["ok"]
        assert app.json("/api/used_by?id=isf_glow")["running"] is True       # no save needed
        assert app.post("/api/patch/save", {"name": "Eve"})["ok"]
        assert app.json("/api/used_by?id=isf_glow")["patches"] == ["Club", "Dawn", "Eve"]     # seen after the save
        assert app.json("/api/used_by?id=isf_none")["text"] == (
            "Not used by a saved patch, Group or Preset, nor the running patch")
    finally:
        app.close()

