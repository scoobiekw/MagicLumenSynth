"""Mix through the headless Host: an Effect's wet/dry control (manifest "mix"). The host blends
the module's result over its incoming picture by mix, on the premultiplied linear light the wires
carry: input x (1 - mix) + result x mix. 0 passes the input through (all dry), 1 is the full effect
(all wet, and the default, so patches from before it look the same).

The Effect here is Geometry flipping the swatch test module's split picture: the left half an
opaque colour, the right half transparent black, with a white marker in the top-left corner. So
every pixel of the effect differs from the input's."""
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
from lumensynth.manifest import MIX  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
N = 8


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def patch(**geometry):
    return {"format": 3,
            "instances": [{"id": "swatch1", "module": "swatch",
                           "params": {"r": 0.2, "g": 0.6, "b": 0.4, "split": True}},
                          {"id": "geometry1", "module": "geometry", "params": {"flip_h": True, **geometry}}],
            "wires": [{"from": ["swatch1", "picture"], "to": ["geometry1", "picture"]}]}


@pytest.fixture
def host(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as h:
        h.load_patch(patch())
        yield h


def frame(host, mix):
    """(geometry1's input, its output) with mix set and its glide done."""
    host.apply_control_message("/lumensynth/geometry1/mix", [mix])
    host.set_time(host.time + 10)
    host.run_frame()
    return host.read_output("swatch1"), host.read_output("geometry1")


def test_mix_0_passes_the_input_through(host):
    picture, out = frame(host, 0)
    assert np.allclose(out, picture, atol=1e-6)


def test_mix_1_is_the_full_effect(host):
    picture, out = frame(host, 1)
    assert np.allclose(out, picture[:, ::-1], atol=1e-6)        # flipped left to right
    assert not np.allclose(out, picture, atol=1e-3)


def test_mix_half_way_averages_input_and_effect_in_linear_light(host):
    picture, out = frame(host, 0.5)
    assert np.allclose(out, (picture + picture[:, ::-1]) / 2, atol=1e-6)
    # the swatch's left half, sRGB (0.2, 0.6, 0.4) opaque, is linear (0.0331, 0.3185, 0.1329);
    # half of it over the flipped side's transparent black
    assert np.allclose(out[4, 1], (0.0166, 0.1593, 0.0664, 0.5), atol=1e-3)


def test_mix_defaults_to_1_so_older_patches_look_the_same(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as host:
        host.load_patch(patch())
        host.run_frame()
        assert np.allclose(host.read_output("geometry1"), host.read_output("swatch1")[:, ::-1], atol=1e-6)
        assert host.patch()["instances"][1]["params"]["mix"] == 1.0


def test_mix_is_an_ordinary_parameter(host):
    """Set by /norm, modulated, saved in the patch and reloaded."""
    assert host.apply_control_message("/lumensynth/geometry1/mix/norm", [0.25])
    assert host.apply_control_message("/lumensynth/geometry1/mix/mod/shape", ["sine"])
    saved = host.patch()["instances"][1]
    assert saved["params"]["mix"] == 0.25 and "mix" in saved["mods"]
    inst, p, suffix = host.resolve("/lumensynth/geometry1/mix")
    assert p is MIX and suffix == ""
    host.load_patch(host.patch())
    assert host.patch()["instances"][1]["params"]["mix"] == 0.25


def test_unplugged_a_mixed_effect_is_transparent_black(ctx):
    with Host((N, N), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=None) as host:
        host.load_patch({"format": 3, "instances": [{"id": "geometry1", "module": "geometry",
                                                     "params": {"mix": 0.5}}]})
        host.run_frame()
        assert np.allclose(host.read_output("geometry1"), 0.0)


def test_the_effects_are_mixed_and_nothing_else_is():
    mixed = {m for m in Registry().ids() if Registry().get(m).mix}
    assert mixed == {"color", "delay", "edges", "feedback", "geometry", "kaleidoscope", "key", "rgb_shift", "twirl", "drop_shadow", "blur", "luma_key", "strobe", "watercolor", "displace", "color_map", "psychedelic",
                     "complex_map"}
    assert Registry().get("color").parameter("amount") is MIX       # its old name


def _manifest(tmp_path, **fields):
    folder = tmp_path / "m"
    folder.mkdir()
    (folder / "m.frag").write_text("layout(location = 0) out vec4 picture;\nvoid main() { picture = vec4(1.0); }\n")
    (folder / "manifest.json").write_text(json.dumps({
        "id": "m", "version": "1.0.0", "outputs": [{"id": "picture", "kind": "picture"}],
        "passes": [{"fragment": "m.frag"}], **fields}))
    return folder


def test_only_an_effect_is_mixed(tmp_path):
    with pytest.raises(ManifestError, match="only an Effect"):
        load_manifest(_manifest(tmp_path, mix=True))                # a source: no input


def test_a_mixed_module_has_no_mix_of_its_own(tmp_path):
    with pytest.raises(ManifestError, match="the host's"):
        load_manifest(_manifest(tmp_path, mix=True, inputs=[{"id": "picture", "kind": "picture"}],
                                parameters=[{"id": "mix", "type": "float", "range": [0, 1], "default": 1}]))


def test_renamed_names_a_parameter_it_has(tmp_path):
    with pytest.raises(ManifestError, match="renamed"):
        load_manifest(_manifest(tmp_path, renamed={"amount": "nothing"}))
