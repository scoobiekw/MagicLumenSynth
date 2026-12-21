"""Presets (#71) through the headless Host seam: one instance's parameter values saved by
module in the settings folder, and recalled onto that instance or another of the same module,
over the control path OSC uses. The GL tests skip without an OpenGL 3.3 context; CI runs them
on Linux (Mesa llvmpipe) and macOS."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
SIZE = (8, 6)

TWO_DIALS = {
    "format": 1,
    "instances": [{"id": "dial1", "module": "dial", "glide": {"level": 0.0}},
                  {"id": "dial2", "module": "dial"},
                  {"id": "flat1", "module": "flat"}],
    "wires": []}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, folder, patch=TWO_DIALS):
    host = Host(SIZE, ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=folder)
    host.load_patch(patch)
    return host


def params(host, iid, bypass=False):
    """The instance's parameters as its patch keeps them: without the host's Bypass and Half size,
    unless asked."""
    kept = next(i for i in host.patch()["instances"] if i["id"] == iid)["params"]
    return kept if bypass else {k: v for k, v in kept.items() if k not in ("bypass", "half_size")}


def test_a_preset_neither_keeps_nor_changes_bypass(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        assert host.apply_control_message("/lumensynth/dial1/bypass", [1])
        assert host.apply_control_message("/lumensynth/dial1/preset/save", ["Bypassed"])
        assert host.apply_control_message("/lumensynth/dial2/preset/recall", ["Bypassed"])
        assert params(host, "dial2", bypass=True)["bypass"] is False
        assert host.apply_control_message("/lumensynth/dial1/preset/recall", ["Default"])
        assert params(host, "dial1", bypass=True)["bypass"] is True


def dial_values(host, iid, t):
    """What dial's shader sees, at time t: (level, gain, mode index, on)."""
    host.set_time(t)
    host.run_frame()
    return [round(float(v), 4) for v in host.read_output(iid)[0, 0]]


def test_a_preset_saved_on_one_instance_recalls_onto_another_of_the_same_module(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        for address, value in [("level", 7.5), ("gain", 20.0), ("mode", "wild"), ("on", 1)]:
            assert host.apply_control_message(f"/lumensynth/dial1/{address}", [value])
        assert host.apply_control_message("/lumensynth/dial1/preset/save", ["Big hit"])
        assert params(host, "dial2") == {"level": 2.0, "gain": 1.0, "mode": "soft", "on": False, "speed": 10.0}

        assert host.apply_control_message("/lumensynth/dial2/preset/recall", ["Big hit"])
        assert params(host, "dial2") == {"level": 7.5, "gain": 20.0, "mode": "wild", "on": True, "speed": 10.0}


def test_a_preset_carries_the_instances_modulators(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        assert host.apply_control_message("/lumensynth/dial1/level/mod/depth", [0.5])
        assert host.apply_control_message("/lumensynth/dial1/gain/mod/shape", ["square"])
        assert host.apply_control_message("/lumensynth/dial2/mode/mod/depth", [0.2])
        host.save_preset("dial1", "Wobble")
        host.recall_preset("dial2", "Wobble")
        dial2 = next(i for i in host.patch()["instances"] if i["id"] == "dial2")
        assert dial2["mods"] == {
            "level": {"shape": "sine", "sync": True, "rate": "1", "phase": 0.0, "depth": 0.5},
            "gain": {"shape": "square", "sync": True, "rate": "1", "phase": 0.0, "depth": 0.0}}


def test_recalled_values_glide_as_any_change_does(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.apply_control_message("/lumensynth/dial1/level", [7.5])        # dial1 doesn't glide
        host.save_preset("dial1", "Up")
        assert dial_values(host, "dial2", 0.0)[0] == 2.0
        host.recall_preset("dial2", "Up")
        assert dial_values(host, "dial2", 0.25)[0] == 4.75                  # half of level's 0.5 s glide
        assert dial_values(host, "dial2", 0.5)[0] == 7.5


def test_recalling_a_preset_onto_a_different_module_is_refused(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.save_preset("dial1", "Big hit")
        before = params(host, "flat1")
        assert not host.apply_control_message("/lumensynth/flat1/preset/recall", ["Big hit"])
        with pytest.raises(ValueError):
            host.recall_preset("flat1", "Big hit")
        assert params(host, "flat1") == before
        assert host.preset_names("flat1") == ["Default"]
        assert host.preset_names("dial2") == ["Default", "Big hit"]


def test_presets_persist_across_restarts_in_the_settings_folder(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.apply_control_message("/lumensynth/dial1/gain", [20.0])
        host.save_preset("dial1", "Loud")
        host.save_preset("dial1", "Another")
    with make_host(ctx, tmp_path) as host:
        assert host.preset_names("dial1") == ["Default", "Another", "Loud"]
        host.recall_preset("dial2", "loud")                                 # names match ignoring case
        assert params(host, "dial2")["gain"] == 20.0


def test_a_preset_from_an_older_module_version_recalls_what_still_applies(ctx, tmp_path):
    folder = tmp_path / "presets" / "dial"
    folder.mkdir(parents=True)
    (folder / "Old.json").write_text(json.dumps({
        "format": 1, "module": "dial", "version": "0.9.0",
        "params": {"gain": 50.0, "retired": 3.0, "mode": "gentle", "on": True}}))
    with make_host(ctx, tmp_path) as host:
        assert host.apply_control_message("/lumensynth/dial2/preset/recall", ["Old"])
        assert params(host, "dial2") == {"level": 2.0, "gain": 50.0, "mode": "soft", "on": True, "speed": 10.0}


def test_saving_under_an_existing_name_replaces_that_preset(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.save_preset("dial1", "Big hit")
        host.apply_control_message("/lumensynth/dial1/gain", [3.0])
        assert host.save_preset("dial1", " big HIT ") == "big HIT"
        assert host.preset_names("dial1") == ["Default", "big HIT"]
        host.recall_preset("dial2", "Big hit")
        assert params(host, "dial2")["gain"] == 3.0


@pytest.mark.parametrize("name", ["", "a/b", "back\\slash", "what?", ".hidden", "con", "x" * 65])
def test_a_preset_name_that_cant_be_a_file_name_is_refused(ctx, tmp_path, name):
    with make_host(ctx, tmp_path) as host:
        assert not host.apply_control_message("/lumensynth/dial1/preset/save", [name])
        assert host.preset_names("dial1") == ["Default"]


def test_a_host_without_a_settings_folder_keeps_no_presets(ctx):
    with make_host(ctx, None) as host:
        assert host.preset_names("dial1") == ["Default"]
        assert not host.apply_control_message("/lumensynth/dial1/preset/save", ["Big hit"])


def test_every_module_has_a_built_in_default_preset_of_its_defaults(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        fresh = params(host, "dial2")
        assert host.apply_control_message("/lumensynth/dial1/level", [0.9])
        assert host.apply_control_message("/lumensynth/dial1/level/mod/shape", ["sine"])
        assert host.apply_control_message("/lumensynth/dial1/preset/recall", ["default"])   # any case
        assert params(host, "dial1") == fresh
        assert not next(i for i in host.patch()["instances"] if i["id"] == "dial1").get("mods")


def test_the_default_preset_cant_be_saved_over_and_works_without_a_settings_folder(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        assert not host.apply_control_message("/lumensynth/dial1/preset/save", ["Default"])
        assert not (tmp_path / "presets").exists()
    with make_host(ctx, None) as host:
        fresh = params(host, "dial1")
        host.apply_control_message("/lumensynth/dial1/level", [0.9])
        host.recall_preset("dial1", "Default")
        assert params(host, "dial1") == fresh


def test_presets_export_and_import_through_the_hosts_modules(ctx, tmp_path):
    """File > Export presets… and Import presets… (#146): a module this copy doesn't have is skipped."""
    with make_host(ctx, tmp_path / "a") as host:
        assert host.apply_control_message("/lumensynth/dial1/level", [0.25])
        host.save_preset("dial1", "Quarter")
        text, _ = host.export_presets()
    doc = json.loads(text)
    doc["presets"]["no_such_module"] = {"X": {"module": "no_such_module", "params": {}}}
    with make_host(ctx, tmp_path / "b") as host:
        result = host.import_presets(json.dumps(doc))
        assert result["skipped"] == [{"module": "no_such_module", "presets": 1}]
        assert result["imported"] == [{"module": "dial", "name": "Quarter", "as": "Quarter"}]
        host.recall_preset("dial2", "Quarter")
        assert params(host, "dial2")["level"] == pytest.approx(0.25)
