"""Per-surface opacity and visibility (#72, spec #64), through the headless Host seam.

A Mapping's surfaces each have two parameters, `<surface id>_opacity` (0-1, default 1) and
`<surface id>_visible` (default on): a manifest parameter declared "per_item" on the instance's
surface list repeats once per surface, as a per-port parameter repeats once per output port
(#58). They come and go with their surfaces, in place, and are ordinary parameters: OSC with
feedback, MIDI learn, modulators, Presets and patches. The Mapping multiplies each surface by its
opacity and skips hidden ones.

Pictures come from the test-only Swatch (a flat colour) and Markers modules. Sends go to a
recording stand-in for Spout and Syphon, as in test_lumensynth_mapping.py."""
import json
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from test_lumensynth_mapping import Senders  # noqa: E402
from test_lumensynth_mapping import mapped  # noqa: E402
from test_lumensynth_mapping import surfaces  # noqa: E402
from test_lumensynth_mapping import where  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 32, 32
WHITE = ("swatch", {"r": 1.0, "g": 1.0, "b": 1.0})
BLUE = ("swatch", {"r": 0.0, "g": 0.0, "b": 1.0})


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as h:
        yield h


def two_surfaces():
    """Markers on surface1, under a blue swatch on surface2."""
    return mapped(surfaces({"input": 1}, {"input": 2}), inputs=("markers", BLUE))


def frame_at(host, t):
    host.set_time(t)
    host.run_frame()
    return host.sent_frame("map1")


def controls(host):
    return dict(host.controls())


def alpha(frame):
    return frame[..., 3].astype(int)


def test_each_surface_has_opacity_and_visible_with_osc_feedback(host):
    host.load_patch(two_surfaces())
    c = controls(host)
    for sid in ("surface1", "surface2"):
        assert c[f"/lumensynth/map1/{sid}_opacity"] == [1.0]
        assert c[f"/lumensynth/map1/{sid}_visible"] == [1]
    assert "/lumensynth/map1/opacity" not in c              # the declaration isn't a parameter
    assert host.apply_control_message("/lumensynth/map1/surface2_opacity", [0.25])
    assert controls(host)["/lumensynth/map1/surface2_opacity"] == [0.25]


def test_adding_and_removing_a_surface_adds_and_drops_its_parameters_without_recompiling(host):
    host.load_patch(two_surfaces())
    host.run_frame()
    compiles = host.status()["compiles"]
    host.apply_edits([{"op": "map_add", "id": "map1", "copy": "surface1"}])
    assert "/lumensynth/map1/surface3_opacity" in controls(host)
    host.apply_control_message("/lumensynth/map1/surface1_opacity", [0.5])
    host.apply_edits([{"op": "map_remove", "id": "map1", "surface": "surface2"}])
    c = controls(host)
    assert "/lumensynth/map1/surface2_opacity" not in c and "/lumensynth/map1/surface2_visible" not in c
    assert c["/lumensynth/map1/surface1_opacity"] == [0.5]      # the others keep their values
    host.apply_edits([{"op": "map", "id": "map1", "mapping": surfaces({}, {}, {}, {})}])
    assert "/lumensynth/map1/surface4_visible" in controls(host)
    host.run_frame()
    assert host.status()["compiles"] == compiles


def test_renaming_a_surface_changes_nothing(host):
    host.load_patch(two_surfaces())
    host.apply_control_message("/lumensynth/map1/surface2_opacity", [0.3])
    host.apply_edits([{"op": "map_surface", "id": "map1", "surface": "surface2", "name": "Floor"}])
    assert controls(host)["/lumensynth/map1/surface2_opacity"] == [pytest.approx(0.3)]


def test_opacity_multiplies_the_surface(host):
    host.load_patch(mapped(inputs=(WHITE,)))
    assert (alpha(frame_at(host, 0.0)) == 255).all()
    host.apply_control_message("/lumensynth/map1/surface1_opacity", [0.5])
    frame = frame_at(host, 1.0)                             # past its glide
    assert np.abs(alpha(frame) - 128).max() <= 1            # sent straight: half covered, still white
    assert (frame[..., :3] == 255).all()


def test_a_transparent_or_hidden_surface_shows_what_is_beneath(host):
    host.load_patch(two_surfaces())
    assert where(frame_at(host, 0.0), "red") is None        # the blue swatch covers the markers
    host.apply_control_message("/lumensynth/map1/surface2_opacity", [0.0])
    assert where(frame_at(host, 1.0), "red") == pytest.approx((1 / 16, 1 / 16), abs=0.05)
    host.apply_control_message("/lumensynth/map1/surface2_opacity", [1.0])
    host.apply_control_message("/lumensynth/map1/surface2_visible", [0])
    assert where(frame_at(host, 2.0), "red") == pytest.approx((1 / 16, 1 / 16), abs=0.05)
    host.apply_control_message("/lumensynth/map1/surface1_visible", [0])
    assert (frame_at(host, 2.1) == 0).all()                 # nothing visible: nothing drawn


def test_opacity_can_be_modulated(host):
    host.load_patch(mapped(inputs=(WHITE,)))
    assert host.apply_control_message("/lumensynth/map1/surface1_opacity", [0.5])
    assert host.apply_control_message("/lumensynth/map1/surface1_opacity/mod/shape", ["sine"])
    assert host.apply_control_message("/lumensynth/map1/surface1_opacity/mod/depth", [0.4])
    seen = {int(alpha(frame_at(host, t))[0, 0]) for t in (1.0, 1.13, 1.37, 1.61, 1.9)}
    assert len(seen) > 2                                    # it moves


def test_opacity_can_be_midi_learned_and_removing_its_surface_drops_the_mapping_and_modulator(host):
    host.load_patch(two_surfaces())
    target = "/lumensynth/map1/surface2_opacity"
    host.midi_map.learn(target)
    host.midi_map.message("usb_midi", 0xB0, 7, 10)          # the CC that moves binds it
    host.midi_map.message("usb_midi", 0xB0, 7, 0)           # and then sets it
    assert controls(host)[target] == [0.0]
    host.apply_control_message(target + "/mod/shape", ["sine"])
    host.apply_edits([{"op": "map_remove", "id": "map1", "surface": "surface2"}])
    assert [m for m in host.midi_map.mappings() if m["target"].startswith(target)] == []
    host.apply_edits([{"op": "map_add", "id": "map1"}])     # the id comes back, fresh
    assert host.graph.instances["map1"].values.mods == {}
    assert controls(host)[target] == [1.0]


def test_a_preset_keeps_and_recalls_opacity_and_visibility(host):
    host.load_patch(two_surfaces())
    host.apply_control_message("/lumensynth/map1/surface2_opacity", [0.4])
    host.apply_control_message("/lumensynth/map1/surface1_visible", [0])
    host.save_preset("map1", "Dim")
    host.apply_control_message("/lumensynth/map1/surface2_opacity", [1.0])
    host.apply_control_message("/lumensynth/map1/surface1_visible", [1])
    host.recall_preset("map1", "Dim")
    c = controls(host)
    assert c["/lumensynth/map1/surface2_opacity"] == [pytest.approx(0.4)]
    assert c["/lumensynth/map1/surface1_visible"] == [0]


def test_a_saved_patch_keeps_their_values(host, ctx):
    host.load_patch(two_surfaces())
    host.apply_control_message("/lumensynth/map1/surface2_opacity", [0.0])
    host.apply_control_message("/lumensynth/map1/surface1_visible", [0])
    saved = host.patch()
    params = next(i for i in saved["instances"] if i["id"] == "map1")["params"]
    assert params["surface2_opacity"] == 0.0 and params["surface1_visible"] is False
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders()) as again:
        again.load_patch(json.loads(json.dumps(saved)))
        c = controls(again)
        assert c["/lumensynth/map1/surface2_opacity"] == [0.0]
        assert c["/lumensynth/map1/surface1_visible"] == [0]
        assert again.patch() == saved


def test_a_per_item_parameter_names_a_list_and_holds_a_value(tmp_path):
    def module(parameters):
        d = tmp_path / f"m{len(list(tmp_path.iterdir()))}"
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps({
            "id": "m", "version": "1.0.0", "outputs": [{"id": "out", "kind": "picture"}],
            "parameters": parameters, "passes": [{"fragment": "m.frag"}]}))
        (d / "m.frag").write_text("layout(location = 0) out vec4 o; void main() { o = vec4(0.0); }")
        return d

    with pytest.raises(ManifestError, match="per_item"):
        load_manifest(module([{"id": "level", "type": "float", "range": [0, 1], "default": 0, "per_item": "nope"}]))
    with pytest.raises(ManifestError, match="per_item"):
        load_manifest(module([{"id": "go", "type": "trigger", "per_item": "surfaces"}]))
    m = load_manifest(module([{"id": "level", "type": "float", "range": [0, 1], "default": 0, "per_item": "surfaces"}]))
    assert [p.id for p in m.grown(()).parameters] == ["half_size", "bypass"]     # no surfaces: only the host's Half size and Bypass
    assert [p.id for p in m.grown((), (), {"surfaces": ["a", "b2"]}).parameters] == ["a_level", "b2_level", "half_size", "bypass"]
