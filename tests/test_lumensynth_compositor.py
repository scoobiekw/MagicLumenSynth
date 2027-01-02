"""The Compositor through the headless Host (#202): 1 to 16 pictures, each layer with its own z
order, opacity and blend mode, composited bottom to top into one Picture.

Layers are flat greys (the test module `flat`: level, coverage). Each expectation is worked out
by hand from blend.py's formulas (MoireField.glsl's blendLayers(), which the Compositor includes
unchanged), on premultiplied linear light: a layer of straight colour B at alpha b (its coverage x
its opacity) over what is beneath, straight A at alpha a, gives, in alpha mode,
    colour b B + (1 - b) a A,  alpha b + a (1 - b)
and in the other modes B replaced by the mode's blend of A and B where both are (blend.py's cr).
read_output gives the premultiplied picture."""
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
from lumensynth import ManifestError  # noqa: E402
from lumensynth import blends  # noqa: E402
from lumensynth import compositor  # noqa: E402
from lumensynth import node_graph  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
EPS = 1e-5
FIFTY = {"add": "add_50", "difference": "difference_50", "difference_inverted": "difference_inverted_50"}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        yield h


def patch(layers, params=None, order=None):
    """A Compositor, comp, with a flat grey into each layer: `layers` {n: (level, coverage)}."""
    comp = {"id": "comp", "module": "compositor", "params": params or {}}
    if order is not None:
        comp["order"] = order
    return {"format": 3,
            "instances": [*({"id": f"grey{n}", "module": "flat", "params": {"level": lv, "coverage": cov}}
                            for n, (lv, cov) in layers.items()), comp],
            "wires": [{"from": [f"grey{n}", "picture"], "to": ["comp", f"layer{n}"]} for n in layers]}


def composite(host):
    """Run a frame: the Compositor's picture at one pixel, premultiplied (r, a)."""
    host.run_frame()
    r, g, b, a = host.read_output("comp")[0, 0].tolist()
    assert abs(r - g) < EPS and abs(r - b) < EPS
    return r, a


def close(got, want):
    return all(abs(g - w) < EPS for g, w in zip(got, want))


def test_its_manifest_loads_with_a_capped_growing_layer_row():
    m = load_manifest(os.path.join(MODULES_DIR, "compositor"))
    grown = m.grown(["layer1", "layer2"])
    assert [p.id for p in grown.inputs] == ["layer1", "layer2", "layer3"]          # one spare
    assert [p.id for p in grown.parameters] == ["opacity1", "opacity2", "opacity3", "mode1", "mode2", "mode3",
                                                 "half_size", "bypass"]
    assert grown.parameter("mode2").port == ("mode", 2, "layer")     # its row: not a per-port pass's output
    full = m.grown([f"layer{n}" for n in range(1, compositor.MOST + 1)])
    assert len(full.inputs) == compositor.MOST                                      # no spare past 16
    mixer = load_manifest(os.path.join(MODULES_DIR, "mixer")).parameter("mode").choices
    assert list(m.parameter("mode").choices) == list(mixer) == blends.SHARED     # one list, shared (#811)


def test_one_layer_alone_is_its_picture_at_its_opacity(host):
    host.load_patch(patch({1: (0.8, 0.5)}))
    assert close(composite(host), (0.4, 0.5))                       # 0.8 at 50 %, premultiplied
    host.apply_control_message("/lumensynth/comp/opacity1", [0.5])
    host.set_time(10.0)                                             # past the glide
    assert close(composite(host), (0.2, 0.25))


def test_two_flat_layers_at_known_opacities(host):
    # layer1 0.8 opaque at the bottom; layer2 0.4 opaque at opacity 0.5 over it, alpha:
    # 0.5 x 0.4 + 0.5 x 1 x 0.8 = 0.6, alpha 0.5 + 1 x 0.5 = 1
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.4, 1.0)}, {"opacity2": 0.5}))
    assert close(composite(host), (0.6, 1.0))


@pytest.mark.parametrize("mode, want", [
    ("alpha", 0.3),                     # the top layer
    ("add", 1.0),                       # min(0.8 + 0.3, 1)
    ("difference", 0.5),                # |0.8 - 0.3|
    ("difference_inverted", 0.5),       # 1 - |0.8 - 0.3|
    ("xor", 0.0),                       # both opaque: neither shows
    ("intersect", 0.3),                 # the top, where both are
])
def test_each_layer_blends_onto_what_is_beneath_by_its_mode(host, mode, want):
    # Add, Difference and Difference inverted at their full blend: opacity 0.5 (Resolume's), or 1 as a 50
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.3, 1.0)}, {"mode2": mode, "opacity2": 0.5 if mode in FIFTY else 1.0}))
    r, a = composite(host)
    assert abs(r - want) < EPS
    assert abs(a - (0.0 if mode == "xor" else 1.0)) < EPS
    if mode in FIFTY:
        host.load_patch(patch({1: (0.8, 1.0), 2: (0.3, 1.0)}, {"mode2": FIFTY[mode]}))
    r, a = composite(host)
    assert abs(r - want) < EPS
    assert abs(a - (0.0 if mode == "xor" else 1.0)) < EPS



@pytest.mark.parametrize("mode, full", [("xor", (0.0, 0.0)), ("intersect", (0.3, 1.0))])
@pytest.mark.parametrize("opacity", [0.0, 0.5, 1.0])
def test_xor_and_intersect_take_their_opacity_as_the_blends_strength(host, mode, full, opacity):
    """As the Mask modes do: 0 the layers beneath as they are, 1 the blend, between a mix. (As a
    coverage, a layer faded to 0 set to Intersect left nothing at all: a side went black when its
    A2 fader was down.)"""
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.3, 1.0)}, {"mode2": mode, "opacity2": opacity}))
    want = tuple(b + (f - b) * opacity for b, f in zip((0.8, 1.0), full))
    assert close(composite(host), want)

@pytest.mark.parametrize("mode, full", [("add", 1.0), ("difference", 0.5), ("difference_inverted", 0.5)])
@pytest.mark.parametrize("opacity", [0.0, 0.25, 0.5, 0.75, 1.0])
def test_add_and_the_differences_are_resolumes_beneath_then_the_blend_at_half_then_the_layer(host, mode, full, opacity):
    """Resolume's Difference (its manual: a blend fully mixes at 50 % opacity and fully covers at
    100 %): the layers beneath at 0, the full blend at 0.5, the layer alone over them at 1, a straight
    line between. 0.8 beneath, 0.3 on top, both opaque."""
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.3, 1.0)}, {"mode2": mode, "opacity2": opacity}))
    want = 0.8 + (full - 0.8) * 2 * opacity if opacity <= 0.5 else full + (0.3 - full) * (2 * opacity - 1)
    assert close(composite(host), (want, 1.0))


@pytest.mark.parametrize("mode, full", [("add_50", 1.0), ("difference_50", 0.5), ("difference_inverted_50", 0.5)])
@pytest.mark.parametrize("opacity", [0.0, 0.5, 1.0])
def test_the_50_modes_reach_the_full_blend_at_opacity_1(host, mode, full, opacity):
    """Resolume's 50 blends, and Compositor 0.1.0's Add and Differences: the opacity scales the
    layer's coverage, so the blend is half on at 0.5 and full at 1."""
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.3, 1.0)}, {"mode2": mode, "opacity2": opacity}))
    assert close(composite(host), (0.8 + (full - 0.8) * opacity, 1.0))


@pytest.mark.parametrize("mode", FIFTY)
@pytest.mark.parametrize("opacity", [0.0, 0.3, 0.5, 0.8, 1.0])
def test_a_patch_pinned_to_0_1_0_renders_as_its_50_mode_does_now(host, mode, opacity):
    """0.1.0 stays, unchanged, so a saved patch keeps its look; its mode is 0.2.0's 50 mode, to the bit."""
    pictures = []
    for version, m in (("0.1.0", mode), ("0.2.0", FIFTY[mode])):
        p = patch({1: (0.8, 0.75), 2: (0.3, 0.5)}, {"mode2": m, "opacity2": opacity})
        p["instances"][-1]["version"] = version
        host.load_patch(p)
        assert next(i for i in host.patch()["instances"] if i["id"] == "comp")["version"] == version
        host.run_frame()
        pictures.append(host.read_output("comp"))
    np.testing.assert_array_equal(pictures[0], pictures[1])


def test_the_bottom_layers_mode_blends_onto_nothing(host):
    # difference onto transparent black: blend.py's cr is the layer where nothing is beneath
    host.load_patch(patch({1: (0.8, 1.0)}, {"mode1": "difference"}))
    assert close(composite(host), (0.8, 1.0))


def test_swapping_the_order_changes_the_result(host):
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.4, 1.0)}, {"opacity2": 0.5}))
    assert close(composite(host), (0.6, 1.0))                       # layer2 at half over layer1
    compiles = host.graph.compiles
    host.apply_control_message("/lumensynth/comp/order", [2, 1])    # layer2 at the bottom
    assert close(composite(host), (0.8, 1.0))                       # layer1 opaque on top hides it
    assert host.graph.compiles == compiles                          # a reorder compiles nothing
    assert host.patch()["instances"][-1]["order"] == ["layer2", "layer1"]


def test_an_order_in_the_patch_is_kept_through_a_round_trip(host, tmp_path):
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.4, 1.0), 3: (0.2, 1.0)},
                          {"opacity2": 0.5, "mode3": "difference", "opacity3": 0.25},
                          order=["layer3", "layer1"]))       # layer2 unnamed: on top
    before = composite(host)
    # bottom layer3 0.2; layer1 0.8 opaque over it: 0.8; layer2 0.4 at 0.5: 0.6
    assert close(before, (0.6, 1.0))
    path = tmp_path / "comp.json"
    host.save_patch(str(path))
    saved = json.loads(path.read_text(encoding="utf-8"))
    comp = next(i for i in saved["instances"] if i["id"] == "comp")
    assert comp["order"] == ["layer3", "layer1"]
    assert comp["params"]["mode3"] == "difference" and comp["params"]["opacity2"] == 0.5
    host.load_patch(saved)
    assert close(composite(host), before)
    assert host.patch() == saved


def test_unwired_layers_are_passed_over(host):
    # layer2 is unwired, set to intersect at the top of the stack: counted, it would leave nothing
    p = patch({1: (0.8, 1.0), 3: (0.4, 1.0)}, {"mode2": "intersect", "opacity3": 0.5},
              order=["layer1", "layer3", "layer2"])
    host.load_patch(p)
    assert close(composite(host), (0.6, 1.0))


def test_new_layers_land_on_top_and_an_order_names_what_it_can(host):
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.4, 1.0)}, order=["layer2", "layer9", "layer2", 7]))
    inst = host.graph.instances["comp"]
    assert compositor.order(inst) == ["layer2", "layer1", "layer3"]   # the spare on top
    host.add_instance({"id": "grey3", "module": "flat", "params": {"level": 0.2}})
    host.add_wire(("grey3", "picture"), ("comp", "layer3"))
    assert close(composite(host), (0.2, 1.0))                         # the new layer is on top
    assert [lay["port"] for lay in host.compositor("comp")] == ["layer4", "layer3", "layer1", "layer2"]


def test_a_layer_wired_again_lands_on_top(host):
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.4, 1.0)}, order=["layer2", "layer1"]))
    host.remove_wire(("comp", "layer2"))
    host.add_wire(("grey2", "picture"), ("comp", "layer2"))
    assert compositor.order(host.graph.instances["comp"]) == ["layer1", "layer2", "layer3"]
    assert close(composite(host), (0.4, 1.0))


def test_its_layers_are_listed_top_first_with_their_sources(host):
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.4, 1.0)}, order=["layer2"]))
    assert host.compositor("comp") == [
        {"port": "layer3", "number": 3, "wired": False, "source": None},
        {"port": "layer1", "number": 1, "wired": True, "source": "grey1"},
        {"port": "layer2", "number": 2, "wired": True, "source": "grey2"},
    ]
    with pytest.raises(KeyError):
        host.compositor("grey1")


def test_an_order_edit_applies_in_place_and_refuses_what_isnt_one(host):
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.4, 1.0)}))
    host.apply_edits([{"op": "order", "id": "COMP", "order": ["layer2", "layer1"]}])
    assert host.graph.instances["comp"].extra["order"] == ["layer2", "layer1"]
    host.apply_edits([{"op": "order", "id": "comp", "order": []}])
    assert "order" not in host.patch()["instances"][-1]
    with pytest.raises(ManifestError):
        host.apply_edits([{"op": "order", "id": "comp", "order": "layer1"}])
    with pytest.raises(ManifestError):                                  # only a Compositor has one
        host.apply_edits([{"op": "order", "id": "grey1", "order": ["layer1"]}])
    assert not host.apply_control_message("/lumensynth/comp/order", ["up"])


def test_an_order_edited_while_it_runs_shows_on_the_next_frame(host):
    """The order is worked out again only when it changes: an edit, a list changed in place, and none."""
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.4, 1.0)}, order=["layer2", "layer1"]))
    assert close(composite(host), (0.8, 1.0))
    extra = host.graph.instances["comp"].extra
    extra["order"].reverse()
    assert close(composite(host), (0.4, 1.0))
    host.apply_edits([{"op": "order", "id": "comp", "order": ["layer2", "layer1"]}])
    assert close(composite(host), (0.8, 1.0))
    host.apply_edits([{"op": "order", "id": "comp", "order": []}])
    assert close(composite(host), (0.4, 1.0))


def test_per_layer_parameters_are_ordinary_parameters(host):
    host.load_patch(patch({1: (0.8, 1.0), 2: (0.4, 1.0)}))
    addresses = {address for address, _ in host.controls()}             # feedback sends them
    assert {"/lumensynth/comp/opacity1", "/lumensynth/comp/mode2", "/lumensynth/comp/opacity3"} <= addresses
    assert host.apply_control_message("/lumensynth/comp/mode2", ["difference"])
    assert host.graph.instances["comp"].values.targets["mode2"] == "difference"


def test_wiring_past_sixteen_layers_is_refused(host):
    host.load_patch(patch({n: (0.5, 1.0) for n in range(1, compositor.MOST + 1)}))
    assert len(host.graph.instances["comp"].manifest.inputs) == compositor.MOST
    host.add_instance({"id": "extra", "module": "flat"})
    with pytest.raises(ManifestError):
        host.add_wire(("extra", "picture"), ("comp", f"layer{compositor.MOST + 1}"))
    assert close(composite(host), (0.5, 1.0))                       # all sixteen composite


def test_it_is_listed_under_mix_and_route():
    m = load_manifest(os.path.join(MODULES_DIR, "compositor"))
    assert node_graph.category(m) == "Mix and route"
