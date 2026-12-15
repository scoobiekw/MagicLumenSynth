"""Patch load rule (scoobiekw/MagicLumenSynth#430): an instance whose module the host can't supply
(a shader whose file is gone and whose text the patch doesn't carry, a module this build lacks)
doesn't stop the patch from opening. It loads bypassed, as a stand-in (missing.py), its error
saying what is missing, while the rest of the patch runs; saving keeps it as it was, and once
the shader turns up the instance becomes it."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")

from lumensynth import Host  # noqa: E402
from lumensynth import shader_sources  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
SIZE = (64, 36)
RED = '/*{"INPUTS": [{"NAME": "inputImage", "TYPE": "image"}, {"NAME": "gain", "TYPE": "float", "DEFAULT": 1}]}*/\n' \
      'void main() { gl_FragColor = vec4(gain, 0.0, 0.0, 1.0); }\n'


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, shader_dirs=(), folder=None):
    return Host(SIZE, ctx=ctx, module_dirs=[TEST_MODULES], shader_dirs=list(shader_dirs), folder=folder)


def run(host, frames=2):
    host.watch(list(host.graph.instances))
    for f in range(frames):
        host.set_time(f / 30)
        host.run_frame()


def gone_patch(module="isf_gone", version="1.0.123", **extra):
    """A testcard into an instance of a module the host hasn't, and a second testcard after it."""
    return {"format": 1,
            "instances": [{"id": "card", "module": "testcard"},
                          {"id": "fx", "module": module, "version": version, "name": "Glow",
                           "params": {"gain": 0.25, "bypass": False}, **extra},
                          {"id": "card2", "module": "testcard", "params": {"shift": 0.3}}],
            "wires": [{"from": ["card", "picture"], "to": ["fx", "inputImage"]}]}


def test_a_missing_shader_opens_bypassed_and_the_rest_of_the_patch_runs(ctx):
    with make_host(ctx) as host:
        host.load_patch(gone_patch())                   # doesn't raise
        run(host)
        status = host.status()
        error = status["errors"]["fx"]
        assert "isf_gone" in error and "gone.fs" in error and "Shaders/ISF" in error    # names the missing file
        assert set(status["errors"]) == {"fx"}          # the others run
        assert {"card", "card2"} <= set(status["runs"]) and status["runs"]["card2"] >= 2
        fx = host.graph.instances["fx"]
        assert host.graph.bypassed(fx)
        assert np.allclose(host.read_output("fx"), host.read_output("card"))     # its main input goes on
        assert host.read_output("card2")[..., 3].max() > 0


def test_saving_keeps_the_missing_instance_as_the_patch_had_it(ctx):
    patch = gone_patch(range={"gain": [0, 2]})
    with make_host(ctx) as host:
        host.load_patch(patch)
        saved = json.loads(json.dumps(host.patch()))
        assert not host.unsaved()
    fx = next(i for i in saved["instances"] if i["id"] == "fx")
    assert (fx["module"], fx["version"], fx["name"]) == ("isf_gone", "1.0.123", "Glow")
    assert fx["params"] == {"gain": 0.25, "bypass": False} and fx["range"] == {"gain": [0, 2]}
    assert {"from": ["card", "picture"], "to": ["fx", "inputImage"]} in saved["wires"]


def test_an_unknown_module_opens_bypassed_too(ctx):
    with make_host(ctx) as host:
        host.load_patch({"format": 1, "instances": [{"id": "a", "module": "nope"},
                                                    {"id": "card", "module": "testcard"}], "wires": []})
        run(host)
        errors = host.status()["errors"]
        assert "unknown module 'nope'" in errors["a"]
        assert not host.read_output("a").any()          # a bypassed source gives nothing
        assert "card" not in errors


def test_a_newer_version_of_a_module_the_host_has_still_needs_an_update(ctx):
    with make_host(ctx) as host:
        host.load_patch(gone_patch())
        with pytest.raises(ManifestError, match="Update MagicLumenSynth"):
            host.load_patch({"format": 1, "instances": [{"id": "b", "module": "testcard", "version": "9.0.0"}]})
        assert "fx" in host.graph.instances             # the running patch plays on


def test_a_carried_shader_that_cant_be_read_says_so_and_is_saved_back(ctx):
    carried = {"dialect": "isf", "name": "Gone", "text": "not a shader"}
    patch = {**gone_patch(), "shaders": {"isf_gone": {"1.0.123": carried}}}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert "can't be read" in host.status()["errors"]["fx"]
        assert host.patch()["shaders"] == {"isf_gone": {"1.0.123": carried}}


def test_a_new_instance_of_a_missing_module_is_still_refused(ctx):
    with make_host(ctx) as host:
        host.load_patch(gone_patch())
        with pytest.raises(ManifestError, match="isf_nope"):
            host.apply_edits([{"op": "add_instance", "instance": {"id": "x", "module": "isf_nope"}}])
        host.apply_edits([{"op": "rename", "id": "fx", "name": "Still here"}])     # the patch edits as usual
        assert host.patch()["instances"][1]["name"] == "Still here"


def test_the_instance_becomes_the_shader_once_it_turns_up(ctx, tmp_path):
    dirs = shader_sources.shader_dirs(str(tmp_path))
    with make_host(ctx, dirs, folder=str(tmp_path)) as host:
        version = host.registry.get(host.add_shader("Gone.fs", RED)).version
    (tmp_path / "Shaders" / "ISF" / "Gone.fs").unlink()
    with make_host(ctx, dirs, folder=str(tmp_path)) as host:     # another session: the file is gone
        host.load_patch(gone_patch(version=version))
        assert host.graph.instances["fx"].manifest.missing
        host.add_shader("Gone.fs", RED)                 # back
        run(host)
        fx = host.graph.instances["fx"]
        assert not fx.manifest.missing and "fx" not in host.status()["errors"]
        assert fx.values.targets["gain"] == 0.25        # with the values the patch kept
        red = ((0.25 + 0.055) / 1.055) ** 2.4                # the shader's 0.25, sRGB, as the host keeps it
        assert host.read_output("fx")[0, 0, :3] == pytest.approx([red, 0, 0], abs=0.01)


def test_deleting_a_stand_in_can_be_undone(ctx):
    with make_host(ctx) as host:
        host.load_patch(gone_patch())
        host.apply_edits([{"op": "remove_instance", "id": "fx"}])
        assert "fx" not in host.graph.instances
        host.apply_edits([{"op": "undo"}])
        assert host.graph.instances["fx"].manifest.missing
        assert {"from": ["card", "picture"], "to": ["fx", "inputImage"]} in host.patch()["wires"]


def test_a_stand_in_without_a_version_is_saved_without_one(ctx):
    patch = gone_patch()
    del patch["instances"][1]["version"]
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert "version" not in host.patch()["instances"][1]


def test_a_stand_in_passes_on_its_picture_input_and_has_no_bypass_switch(ctx):
    patch = gone_patch()
    patch["wires"].insert(0, {"from": ["card2", "picture"], "to": ["fx", "mask"]})     # listed first
    with make_host(ctx) as host:
        host.load_patch(patch)
        run(host)
        m = host.graph.instances["fx"].manifest
        assert [p.id for p in m.inputs] == ["inputImage", "mask"] and not m.parameters
        assert np.allclose(host.read_output("fx"), host.read_output("card"))
        assert host._main_ports({"id": "fx", "module": "isf_gone"}) == ("inputImage", "picture")


def test_a_shader_that_changed_since_the_patch_says_so(ctx, tmp_path):
    (tmp_path / "Gone.fs").write_text(RED)
    with make_host(ctx, [tmp_path]) as host:
        host.load_patch(gone_patch())
        assert "has changed since the patch was made" in host.status()["errors"]["fx"]


def test_what_one_patch_carried_unreadably_is_not_the_next_ones(ctx):
    with make_host(ctx) as host:
        host.load_patch({**gone_patch(), "shaders": {"isf_gone": {"1.0.123": {"dialect": "isf", "text": "no"}}}})
        host.load_patch(gone_patch())
        assert "can't be read" not in host.status()["errors"]["fx"]
        assert "shaders" not in host.patch()
