"""A module that cuts (manifest "cuts", scoobiekw/MagicLumenSynth#884), through the headless Host:
a Mixer landed on one side, and a Compositor showing one layer alone at opacity 1, have no pass,
and what reads them reads that input's wire, as behind a Router's cut. Only where the picture is
that input bit for bit: each module's pass, drawn where the host would cut (a copy of the module
without its "cuts"), gives the input back exactly, and everything else still draws. The GL tests
skip without an OpenGL 3.3 context."""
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
from lumensynth import blends  # noqa: E402
from lumensynth import bundled  # noqa: E402
from lumensynth import masks  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402
from passing_on import SIZE  # noqa: E402
from passing_on import awkward  # noqa: E402
from passing_on import drawn_copy  # noqa: E402
from passing_on import frame  # noqa: E402
from passing_on import make_host  # noqa: E402
from passing_on import runs  # noqa: E402
from passing_on import same  # noqa: E402
from passing_on import turns  # noqa: E402
from passing_on import wire  # noqa: E402

CURVES = ("full_middle", "linear", "s_curve", "equal_power", "ease_center")
LANDED = ((0.0, "a"), (0.05, "a"), (0.95, "b"), (1.0, "b"))        # a crossfade, and the side it has landed on
ALONE = [m for m in blends.SHARED if m != "intersect" and m not in masks.MODES]     # a layer on nothing is itself
NOTHING = ["intersect", *masks.MODES]                               # ... is nothing: there is nothing to keep


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """A modules folder with mixer_drawn and compositor_drawn: the same passes, never cut."""
    folder = tmp_path_factory.mktemp("drawn")
    drawn_copy(folder, "mixer", "cuts")
    drawn_copy(folder, "compositor", "cuts")
    return folder


def out(iid, n):
    return {"id": f"out{n}", "module": "video_out", "params": {"sender": f"s{n}"}}, wire(f"{iid}.picture", f"out{n}.picture")


def mixers(wild=True, **params):
    """Two awkward pictures into a Mixer, and the same two (instances of their own) into
    mixer_drawn, each on air."""
    instances = [awkward("a", 1, wild=wild), awkward("b", 2, wild=wild), awkward("a2", 1, wild=wild),
                 awkward("b2", 2, wild=wild), {"id": "mixer", "module": "mixer", "params": dict(params)},
                 {"id": "drawn", "module": "mixer_drawn", "params": {"quantize": "immediate", **params}}]    # as a saved Mixer without one
    wires = [wire("a.picture", "mixer.a"), wire("b.picture", "mixer.b"),
             wire("a2.picture", "drawn.a"), wire("b2.picture", "drawn.b")]
    for n, iid in enumerate(("mixer", "drawn"), 1):
        instance, w = out(iid, n)
        instances.append(instance)
        wires.append(w)
    return {"format": 3, "instances": instances, "wires": wires}


def set_both(host, parameter, value):
    for iid in ("mixer", "drawn"):
        assert host.apply_control_message(f"/lumensynth/{iid}/{parameter}", [value])


def cuts_to(host, iid="mixer"):
    return host.graph.cuts_to(host.graph.instances[iid])


# --- the Mixer ---

@pytest.mark.parametrize("mode", blends.SHARED)
def test_a_mixer_landed_on_a_side_has_no_pass_and_shows_that_side_bit_for_bit(ctx, drawn, mode):
    """In every mode, on every curve, at both ends and at the landing zones' edges: no pass, and
    the picture is the side's own, light with no coverage and negative light included; the pass,
    drawn (mixer_drawn), gives the same picture."""
    with make_host(ctx, drawn) as host:
        host.load_patch(mixers(mode=mode, crossfade=0.5))
        frame(host)
        drew = runs(host, "drawn")
        for curve in CURVES:
            set_both(host, "curve", curve)
            for crossfade, side in LANDED:
                set_both(host, "crossfade", crossfade)
                before = runs(host, "mixer")
                frame(host)
                where = f"{mode}, {curve}, crossfade {crossfade}"
                assert runs(host, "mixer") == before, where                 # no pass
                assert cuts_to(host) == side, where
                picture = host.read_output(side)
                assert np.abs(picture).max() > 0.5 and (picture[..., 3] == 0).any() and (picture < 0).any()
                assert same(host.read_output("mixer"), picture), where
                assert host.graph.through(("mixer", "picture")) == (side, "picture"), where     # as what reads it does
                assert same(host.read_output("drawn"), picture), where      # its pass draws the side exactly
        assert runs(host, "drawn") >= drew + len(CURVES) * 2                # (drawn each time its side changed)


def test_a_landed_mixer_is_drawn_once_in_the_warm_up(ctx):
    """So its program is compiled and drawn before the crossfade first leaves the end."""
    with make_host(ctx) as host:
        patch = mixers(crossfade=0.0)
        patch["instances"] = [i for i in patch["instances"] if i["module"] != "mixer_drawn" and i["id"] != "out2"]
        patch["wires"] = [w for w in patch["wires"] if w["to"][0] not in ("drawn", "out2")]
        host.load_patch(patch)
        assert runs(host, "mixer") == 1
        frame(host)
        frame(host)
        assert runs(host, "mixer") == 1


def test_coming_off_the_end_draws_on_that_frame_what_a_mixer_that_never_cut_draws(ctx, drawn):
    """No pop and no frame's lag: on the frame the crossfade leaves the end the other side runs
    again and the Mixer draws, the same picture as the copy that drew all along; back at the end
    it cuts again on that frame."""
    with make_host(ctx, drawn) as host:
        host.load_patch(mixers(mode="add", crossfade=0.0))
        for _ in range(3):
            frame(host)
        assert "b" not in host.status()["ran"]                              # landed on A: B idles
        before = runs(host, "mixer")
        for crossfade in (0.06, 0.5, 0.94):
            set_both(host, "crossfade", crossfade)
            frame(host)
            before += 1
            assert runs(host, "mixer") == before and "b" in host.status()["ran"], crossfade
            assert same(host.read_output("mixer"), host.read_output("drawn")), crossfade
            assert not same(host.read_output("mixer"), host.read_output("a")), crossfade
        set_both(host, "crossfade", 1.0)
        frame(host)
        assert runs(host, "mixer") == before and "a" not in host.status()["ran"]
        assert same(host.read_output("mixer"), host.read_output("b"))


@pytest.mark.parametrize("mode", blends.SHARED)
def test_just_past_a_landing_zone_the_picture_has_hardly_moved(ctx, mode):
    """Nothing pops as the fade leaves an end: a hundred-thousandth of the fader past the landing
    zone, every mode on every curve is still that side to within a few hundredths of the brightest
    light there (2). Ease at centre leaves its ends fastest."""
    step = 1e-5
    with make_host(ctx) as host:
        patch = mixers(wild=False, mode=mode, crossfade=0.0)
        host.load_patch(patch)
        for curve in CURVES:
            host.apply_control_message("/lumensynth/mixer/curve", [curve])
            for crossfade, side in ((0.05 + step, "a"), (0.95 - step, "b")):
                host.apply_control_message("/lumensynth/mixer/crossfade", [crossfade])
                frame(host)
                assert cuts_to(host) is None
                np.testing.assert_allclose(host.read_output("mixer"), host.read_output(side), atol=0.05,
                                           err_msg=f"{mode}, {curve}, off {side}")


def test_a_modulated_crossfade_cuts_on_the_frames_it_sits_at_an_end_and_draws_on_the_others(ctx, drawn):
    """An LFO swings the crossfade through the whole fader: each frame is decided by the value its
    pass would see on it, so a frame at an end cuts and the next one off it draws."""
    patch = mixers(mode="alpha", crossfade=0.5)
    for inst in patch["instances"]:
        if inst["id"] in ("mixer", "drawn"):
            inst["mods"] = {"crossfade": {"shape": "triangle", "rate": "1", "depth": 1.0}}
    with make_host(ctx, drawn) as host:
        host.load_patch(patch)
        cut = drew = 0
        for _ in range(60):
            before = runs(host, "mixer")
            frame(host, 1 / 30)
            inst = host.graph.instances["mixer"]
            crossfade = host.graph.values(inst)["crossfade"]
            side = "a" if crossfade <= 0.05 else "b" if crossfade >= 0.95 else None
            assert cuts_to(host) == side, crossfade
            assert runs(host, "mixer") == before + (side is None), crossfade
            assert same(host.read_output("mixer"), host.read_output("drawn")), crossfade
            cut += side is not None
            drew += side is None
        assert cut > 5 and drew > 5


def test_an_auto_fade_cuts_at_both_ends_and_draws_between(ctx, drawn):
    with make_host(ctx, drawn) as host:
        host.load_patch(mixers(mode="difference", crossfade=0.0, auto_length="1"))
        frame(host)
        assert cuts_to(host) == "a"
        for iid in ("mixer", "drawn"):
            host.apply_control_message(f"/lumensynth/{iid}/auto", [])
        seen = []
        for _ in range(60):
            frame(host, 1 / 30)
            seen.append(cuts_to(host))
            assert same(host.read_output("mixer"), host.read_output("drawn"))
        assert seen[-1] == "b" and None in seen
        assert seen == sorted(seen, key=lambda side: {"a": 0, None: 1, "b": 2}[side])     # A, the fade, B: once each


def one_mixer(a, extra=(), extra_wires=(), b=("b", "picture"), **params):
    """A Mixer on air with `a` wired into its A and an awkward picture into its B (None: unwired)."""
    instances = [awkward("b", 2), {"id": "mixer", "module": "mixer", "params": dict(params)}, *extra]
    wires = [*extra_wires, wire("mixer.picture", "out1.picture")]
    instances.append({"id": "out1", "module": "video_out"})
    for port, source in (("a", a), ("b", b)):
        if source is not None:
            wires.append({"from": list(source), "to": ["mixer", port]})
    return {"format": 3, "instances": instances, "wires": wires}


def draws(host, iid="mixer", frames=3):
    """Whether the instance has its turn on each of the next frames (its pass, or the picture it
    drew kept), not passing an input on."""
    for _ in range(frames):
        before = turns(host, iid)
        frame(host)
        if turns(host, iid) != before + 1:
            return False
    return True


def test_a_mixer_landed_on_another_kind_than_a_picture_still_draws(ctx):
    """Its pass reads a phase as its fringes; the wire itself carries the phase."""
    with make_host(ctx) as host:
        host.load_patch(one_mixer(("ramp", "phase"), [{"id": "ramp", "module": "phase_source", "params": {"freq_x": 2}}],
                                  crossfade=0.0))
        assert draws(host) and cuts_to(host) is None
        assert host.graph.through(("mixer", "picture")) == ("mixer", "picture")
        assert not same(host.read_output("mixer"), host.read_output("ramp", "phase"))


def test_a_mixer_landed_on_an_unwired_side_still_draws_transparent_black(ctx):
    with make_host(ctx) as host:
        host.load_patch(one_mixer(None, crossfade=0.0))
        assert draws(host) and cuts_to(host) is None
        picture = host.read_output("mixer")
        assert picture.shape == (SIZE[1], SIZE[0], 4) and not picture.any()
        assert host.graph.through(("mixer", "picture")) == ("mixer", "picture")


def test_a_mixer_at_half_size_still_draws(ctx):
    """Its picture is then the side made smaller and scaled up again, not the side."""
    with make_host(ctx) as host:
        host.load_patch(one_mixer(("a", "picture"), [awkward("a", 1)], crossfade=0.0, half_size=True))
        assert draws(host) and cuts_to(host) is None
        assert not same(host.read_output("mixer"), host.read_output("a"))
        host.apply_control_message("/lumensynth/mixer/half_size", [0])
        frame(host)
        assert cuts_to(host) == "a" and same(host.read_output("mixer"), host.read_output("a"))


def test_a_mixer_on_a_feedback_wire_still_draws(ctx):
    """As an Effect at rest in a loop: read through, what comes after it could read its own frame."""
    extra = [awkward("a", 1), {"id": "color1", "module": "color", "params": {"invert": True}}]
    patch = one_mixer(("a", "picture"), extra, [wire("mixer.picture", "color1.picture")], b=("color1", "picture"),
                      crossfade=0.0)
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host)
        assert host.graph.feedback and cuts_to(host) is None
        assert host.graph.through(("mixer", "picture")) == ("mixer", "picture")


def test_a_mixer_behind_a_bypassed_instance_cuts_to_what_the_bypass_passes_on(ctx):
    extra = [awkward("a", 1), {"id": "key1", "module": "luma_key", "params": {"bypass": True}}]
    with make_host(ctx) as host:
        host.load_patch(one_mixer(("key1", "picture"), extra, [wire("a.picture", "key1.picture")], crossfade=0.0))
        before = runs(host, "mixer")
        frame(host)
        assert runs(host, "mixer") == before and cuts_to(host) == "a"
        assert host.graph.through(("mixer", "picture")) == ("a", "picture")
        assert same(host.read_output("mixer"), host.read_output("a"))


@pytest.mark.parametrize("behind", ["a phase", "nothing"])
def test_a_mixer_behind_a_bypass_that_passes_on_no_picture_still_draws(ctx, behind):
    """A bypassed instance passes on its input's kind as it is, or nothing: the Mixer's pass draws
    the first as its picture and the second as transparent black."""
    extra = [{"id": "ramp", "module": "phase_source", "params": {"freq_x": 2}},
             {"id": "color1", "module": "color", "params": {"bypass": True}}]
    wires = [wire("ramp.phase", "color1.picture")] if behind == "a phase" else []
    with make_host(ctx) as host:
        host.load_patch(one_mixer(("color1", "picture"), extra, wires, crossfade=0.0))
        assert draws(host) and cuts_to(host) is None
        assert host.read_output("mixer").any() == (behind == "a phase")


def test_a_mixer_from_before_landing_zones_never_cuts(ctx):
    """Mixer 0.3.0 and earlier are kept as they were for the patches pinned to them."""
    patch = one_mixer(("a", "picture"), [awkward("a", 1)], crossfade=0.0)
    patch["instances"][1]["version"] = "0.3.0"
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert host.graph.instances["mixer"].manifest.version == "0.3.0"
        assert draws(host) and cuts_to(host) is None


def test_what_reads_a_landed_mixer_holds_with_its_side_and_draws_again_when_it_lands_on_the_other(ctx):
    """A Color after the Mixer keeps its picture while the side it reads through the cut is still,
    and draws again on the frame the Mixer lands on the other side."""
    extra = [awkward("a", 1), {"id": "color1", "module": "color", "params": {"invert": True}}]
    patch = one_mixer(("a", "picture"), extra, crossfade=0.0)
    patch["wires"] = [w for w in patch["wires"] if w["to"][0] != "out1"]
    patch["wires"] += [wire("mixer.picture", "color1.picture"), wire("color1.picture", "out1.picture")]
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host)
        on_a = host.read_output("color1")
        before = runs(host, "color1")
        frame(host)
        frame(host)
        assert runs(host, "color1") == before and "color1" in host.graph.held
        host.apply_control_message("/lumensynth/mixer/crossfade", [1.0])
        frame(host)
        assert runs(host, "color1") == before + 1 and runs(host, "mixer") == 1
        assert not np.allclose(host.read_output("color1"), on_a, atol=1e-3)


def test_a_viewer_and_a_read_of_a_landed_mixer_show_its_side(ctx):
    extra = [awkward("a", 1), {"id": "viewer1", "module": "viewer"}]
    patch = one_mixer(("a", "picture"), extra, [wire("mixer.picture", "viewer1.picture")], crossfade=0.0)
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host)
        graph = host.graph
        assert graph.shown("mixer", "picture").texture is graph.instances["a"].outputs["picture"].texture
        assert same(host.read_output("mixer"), host.read_output("a"))
        host.apply_control_message("/lumensynth/mixer/crossfade", [0.5])
        frame(host)
        assert graph.shown("mixer", "picture").texture is graph.instances["mixer"].outputs["picture"].texture


# --- the Compositor ---

def compositors(wild=True, module="compositor", **params):
    """Two awkward pictures into layers 1 and 2 of a Compositor and of compositor_drawn, each on air."""
    instances = [awkward("a", 1, wild=wild), awkward("b", 2, wild=wild),
                 {"id": "comp", "module": module, "params": dict(params)},
                 {"id": "drawn", "module": "compositor_drawn", "params": dict(params)}]
    wires = [wire(f"{src}.picture", f"{iid}.layer{n}") for iid in ("comp", "drawn") for n, src in ((1, "a"), (2, "b"))]
    for n, iid in enumerate(("comp", "drawn"), 1):
        instance, w = out(iid, n)
        instances.append(instance)
        wires.append(w)
    return {"format": 3, "instances": instances, "wires": wires}


def layers(host, **values):
    """Set both Compositors' layer parameters and run a frame with their glides done."""
    for parameter, value in values.items():
        for iid in ("comp", "drawn"):
            assert host.apply_control_message(f"/lumensynth/{iid}/{parameter}", [value])
    frame(host, 10)


@pytest.mark.parametrize("mode", ALONE)
def test_a_compositor_showing_one_layer_alone_has_no_pass_and_shows_it_bit_for_bit(ctx, drawn, mode):
    """One layer at opacity 1 and every other wired layer at 0, in a mode that leaves a layer on
    nothing as it is: no pass, the layer's own picture (whichever layer it is), and the pass,
    drawn (compositor_drawn), gives the same."""
    with make_host(ctx, drawn) as host:
        host.load_patch(compositors(opacity1=0.5, opacity2=0.5))
        for shown, source, hidden in ((1, "a", 2), (2, "b", 1)):
            layers(host, **{f"mode{shown}": mode, f"opacity{shown}": 1.0, f"opacity{hidden}": 0.0, f"mode{hidden}": "add"})
            before = runs(host, "comp")
            frame(host)
            assert runs(host, "comp") == before, f"{mode}, layer {shown}"
            assert cuts_to(host, "comp") == f"layer{shown}"
            picture = host.read_output(source)
            assert same(host.read_output("comp"), picture), f"{mode}, layer {shown}"
            assert host.graph.through(("comp", "picture")) == (source, "picture")
            assert same(host.read_output("drawn"), picture), f"{mode}, layer {shown}"
            assert turns(host, "drawn") > 1


@pytest.mark.parametrize("mode", NOTHING)
def test_a_compositor_layer_alone_in_a_mode_that_keeps_only_what_is_beneath_still_draws(ctx, drawn, mode):
    """Intersect and the masks on nothing leave nothing: the picture isn't the layer."""
    with make_host(ctx, drawn) as host:
        host.load_patch(compositors(mode1=mode, opacity1=1.0, opacity2=0.0))
        assert draws(host, "comp") and cuts_to(host, "comp") is None
        assert not host.read_output("comp").any()
        assert same(host.read_output("comp"), host.read_output("drawn"))


@pytest.mark.parametrize("params", [
    {"opacity1": 0.5, "opacity2": 0.0},                     # not all of it
    {"opacity1": 1.0, "opacity2": 1.0},                     # two layers showing
    {"opacity1": 1.0, "opacity2": 0.25, "mode2": "mask"},
    {"opacity1": 0.0, "opacity2": 0.0},                     # none
])
def test_a_compositor_that_blends_still_draws(ctx, drawn, params):
    with make_host(ctx, drawn) as host:
        host.load_patch(compositors(**params))
        assert draws(host, "comp") and cuts_to(host, "comp") is None
        assert same(host.read_output("comp"), host.read_output("drawn"))


def test_a_compositor_whose_one_layer_carries_another_kind_than_a_picture_still_draws(ctx):
    patch = {"format": 3,
             "instances": [{"id": "ramp", "module": "phase_source", "params": {"freq_x": 2}},
                           {"id": "comp", "module": "compositor", "params": {"opacity1": 1.0}},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("ramp.phase", "comp.layer1"), wire("comp.picture", "out1.picture")]}
    with make_host(ctx) as host:
        host.load_patch(patch)
        assert draws(host, "comp") and cuts_to(host, "comp") is None


def test_a_compositor_from_before_never_cuts(ctx, drawn):
    """Compositor 0.1.0 is kept as it was for the patches pinned to it."""
    patch = compositors(opacity1=1.0, opacity2=0.0)
    patch["instances"][2]["version"] = "0.1.0"
    with make_host(ctx, drawn) as host:
        host.load_patch(patch)
        assert host.graph.instances["comp"].manifest.version == "0.1.0"
        assert draws(host, "comp") and cuts_to(host, "comp") is None


@pytest.mark.parametrize("mode", ALONE)
def test_a_compositor_leaving_one_layer_alone_hardly_moves_the_picture(ctx, mode):
    """Nothing pops as it starts to draw again: the one layer a ten-thousandth under opacity 1, or
    the layer over it a ten-thousandth up from 0, is still that layer to within a hundredth."""
    with make_host(ctx) as host:
        patch = compositors(wild=False, mode1=mode, opacity1=1.0, opacity2=0.0)
        patch["instances"] = [i for i in patch["instances"] if i["id"] not in ("drawn", "out2")]
        patch["wires"] = [w for w in patch["wires"] if w["to"][0] not in ("drawn", "out2")]
        host.load_patch(patch)
        for parameter, value, back in (("opacity1", 1 - 1e-4, 1.0), ("opacity2", 1e-4, 0.0)):
            host.apply_control_message(f"/lumensynth/comp/{parameter}", [value])
            frame(host, 10)
            assert cuts_to(host, "comp") is None
            np.testing.assert_allclose(host.read_output("comp"), host.read_output("a"), atol=0.01,
                                       err_msg=f"{mode}, {parameter}")
            host.apply_control_message(f"/lumensynth/comp/{parameter}", [back])
            frame(host, 10)
            assert cuts_to(host, "comp") == "layer1"


def test_a_compositors_opacity_on_its_way_draws_until_it_gets_there(ctx, drawn):
    with make_host(ctx, drawn) as host:
        host.load_patch(compositors(opacity1=1.0, opacity2=0.5))
        frame(host)
        layers_before = runs(host, "comp")
        host.apply_control_message("/lumensynth/comp/opacity2", [0.0])
        frame(host, 0.01)                                                   # gliding: between 0.5 and 0
        assert runs(host, "comp") == layers_before + 1 and cuts_to(host, "comp") is None
        frame(host, 10)
        assert runs(host, "comp") == layers_before + 1 and cuts_to(host, "comp") == "layer1"


# --- the rule, on a module the bundled ones don't have, and the manifest ---

CHOOSER = {"id": "chooser", "version": "1.0.0",
           "inputs": [{"id": "x", "kind": "picture", "unread": {"parameter": "pick", "at": 1}},
                      {"id": "y", "kind": "picture", "unread": {"parameter": "pick", "at": 0}}],
           "outputs": [{"id": "picture", "kind": "picture"}],
           "parameters": [{"id": "pick", "type": "float", "range": [0, 1], "default": 0, "glide": 0},
                          {"id": "plain", "type": "toggle", "default": True},
                          {"id": "tone", "type": "choice", "choices": ["as_is", "dimmed"], "default": "as_is"}],
           "cuts": [{"parameter": "plain", "in": [True]}, {"parameter": "tone", "in": ["as_is"]}],
           "passes": [{"fragment": "chooser.frag"}]}
CHOOSER_FRAG = """uniform sampler2D in_x;
uniform sampler2D in_y;
uniform float pick;
uniform int plain;
uniform int tone;
layout(location = 0) out vec4 picture;
void main()
{
    vec4 x = texelFetch(in_x, ivec2(gl_FragCoord.xy), 0), y = texelFetch(in_y, ivec2(gl_FragCoord.xy), 0);
    picture = pick <= 0.0 ? x : pick >= 1.0 ? y : mix(x, y, pick);
    if (plain == 0) picture = picture.bgra;
    if (tone == 1) picture *= 0.5;
}
"""


def module_folder(tmp_path, raw=None, **changes):
    """A modules folder holding the chooser (or `raw`), its manifest with `changes`; a change to
    None drops the key."""
    raw = {**(raw or CHOOSER), **changes}
    raw = {k: v for k, v in raw.items() if v is not None}
    folder = tmp_path / raw["id"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(raw))
    (folder / "chooser.frag").write_text(CHOOSER_FRAG)
    return folder


def test_any_module_that_says_it_cuts_is_cut_while_its_conditions_hold(ctx, tmp_path):
    """A module made up here: two inputs, one of them unread at each end of pick, cutting only
    while its toggle is on and its choice is as_is."""
    module_folder(tmp_path)
    patch = {"format": 3,
             "instances": [awkward("x", 1), awkward("y", 2), {"id": "pick1", "module": "chooser"},
                           {"id": "out1", "module": "video_out"}],
             "wires": [wire("x.picture", "pick1.x"), wire("y.picture", "pick1.y"), wire("pick1.picture", "out1.picture")]}
    with make_host(ctx, tmp_path) as host:
        host.load_patch(patch)
        frame(host)
        for message, value, side in (("pick", 0.0, "x"), ("pick", 1.0, "y"), ("pick", 0.5, None), ("pick", 1.0, "y"),
                                     ("plain", 0, None), ("plain", 1, "y"), ("tone", "dimmed", None),
                                     ("tone", "as_is", "y")):
            host.apply_control_message(f"/lumensynth/pick1/{message}", [value])
            before = runs(host, "pick1")
            frame(host)
            assert cuts_to(host, "pick1") == side, (message, value)
            assert runs(host, "pick1") == before + (side is None), (message, value)
            if side is not None:
                assert same(host.read_output("pick1"), host.read_output(side))
                assert set(host.status()["ran"]) == {side, "pick1", "out1"}       # the other input idles


def manifest(tmp_path, raw=None, **changes):
    return load_manifest(module_folder(tmp_path, raw, **changes))


def test_which_input_a_module_cuts_to_follows_its_unread_inputs_and_its_conditions(tmp_path):
    """Manifest.cut_to, without GL."""
    m = manifest(tmp_path)
    both = {"x": ("s", "picture"), "y": ("t", "picture")}
    values = {"pick": 0.0, "plain": True, "tone": "as_is"}
    assert m.cut_to(values, both) == "x"
    assert m.cut_to({**values, "pick": 1.0}, both) == "y"
    assert m.cut_to({**values, "pick": 0.3}, both) is None                 # both in the picture
    assert m.cut_to({**values, "plain": False}, both) is None              # a condition doesn't hold
    assert m.cut_to({**values, "tone": "dimmed"}, both) is None
    assert m.cut_to(values, {"y": ("t", "picture")}) is None               # the input left is unwired
    assert m.cut_to({**values, "pick": 0.3}, {"x": ("s", "picture")}) is None      # y, unwired, is in the picture
    assert m.cut_to(values, {"x": ("s", "picture")}) == "x"                # y is unread: wired or not
    assert manifest(tmp_path, cuts=None).cut_to(values, both) is None      # a module that doesn't say so never cuts
    assert manifest(tmp_path, cuts=True).cut_to({**values, "plain": False}, both) == "x"    # no conditions


def test_a_compositor_cuts_to_the_one_layer_showing_whatever_the_others_say_of_modes(tmp_path):
    """Manifest.cut_to on a growing row: the layer left is asked for its own opacity and mode, the
    spare layer (unwired, at opacity 1) is passed over."""
    registry = Registry([MODULES_DIR])
    wires = {"layer1": ("s", "picture"), "layer3": ("t", "picture")}
    m = registry.get("compositor").grown(wires)
    values = {p.id: p.default for p in m.parameters}
    assert m.cut_to(values, wires) is None                                 # both at opacity 1
    values["opacity1"] = 0.0
    assert m.cut_to(values, wires) == "layer3"
    assert m.cut_to({**values, "mode1": "intersect"}, wires) == "layer3"   # a layer not in the picture
    assert m.cut_to({**values, "mode3": "intersect"}, wires) is None
    assert m.cut_to({**values, "opacity3": 0.999}, wires) is None
    assert m.cut_to({**values, "opacity3": 0.0}, wires) is None            # none showing


@pytest.mark.parametrize("changes, says", [
    ({"cuts": "always"}, "cuts is true or a list"),
    ({"cuts": [{"parameter": "nothing", "in": [True]}]}, "cuts names a parameter"),
    ({"cuts": [{"parameter": "tone", "in": ["bright"]}]}, "cuts takes tone"),     # not one of its choices
    ({"cuts": [{"parameter": "pick", "in": [0]}]}, "cuts takes pick"),             # a float is "at"
    ({"cuts": [{"parameter": "plain", "at": 1}]}, "cuts takes plain"),             # a toggle is "in"
    ({"outputs": [{"id": "picture", "kind": "picture"}, {"id": "matte", "kind": "picture"}]}, "one output"),
    ({"outputs": [{"id": "picture", "kind": "phase"}]}, "one output"),
    ({"history": [{"id": "past", "of": "output", "frames": 2}]}, "no memory"),
])
def test_a_malformed_cuts_is_refused_at_load(tmp_path, changes, says):
    with pytest.raises(ManifestError, match=says):
        manifest(tmp_path, **changes)


def test_the_modules_that_cut_have_no_memory():
    """A cut module's own wire isn't drawn while it cuts, so nothing may read that wire's past."""
    registry = Registry([MODULES_DIR])
    cutting = sorted(mid for mid in registry.ids() if registry.get(mid).cuts is not None)
    assert cutting == ["compositor", "mixer"]
    for mid in cutting:
        m = registry.get(mid)
        assert not m.history and not m.prepasses and not m.mix and len(m.outputs) == 1
    assert registry.get("mixer").cuts == ()
    assert dict(registry.get("compositor").cuts) == {"opacity": (1.0,), "mode": tuple(ALONE)}
    for mid, version in (("mixer", "0.3.0"), ("mixer", "0.2.0"), ("mixer", "0.1.0"), ("compositor", "0.1.0")):
        assert registry.get(mid, version).cuts is None


# --- the Performance instrument ---

def test_the_performance_instruments_fx_mixers_cut_at_show(ctx):
    """Each side's FX Mixer sits on its dry side as the patch opens: no pass, and reading it gives
    the side's blend, which it cuts to."""
    def no_senders(system, name):
        raise Unavailable("the tests send nothing")

    def no_devices(system, name, options, receives):
        raise LookupError(f"no {system} source in the tests")

    with Host((96, 54), ctx=ctx, senders=no_senders, receivers=no_devices) as host:
        host.load_patch(bundled.read("Performance instrument: two sides, a crossfader and mirrors"))
        for _ in range(3):
            frame(host, 1 / 30)
        before = {iid: runs(host, iid) for iid in ("side_a_fx", "side_b_fx")}
        frame(host, 1 / 30)
        for iid in before:
            assert iid in host.status()["ran"] and runs(host, iid) == before[iid]
            port = cuts_to(host, iid)
            assert port in ("a", "b")
            source = host.graph.through((iid, "picture"))
            assert source is not None and source[0] != iid
            assert same(host.read_output(iid), host.read_output(*source))
