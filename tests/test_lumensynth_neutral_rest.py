"""An Effect at rest by its neutral values (manifest "rests" as an object,
scoobiekw/MagicLumenSynth#887), through the headless Host: a Color or a Geometry with every value
neutral has no pass and passes its input on, at any Mix, as at Mix 0. Only where its picture is
its input bit for bit: each one's pass, drawn where the host would rest it (a copy of the module
without its "rests"), gives the input back exactly, and each parameter moved off its neutral value
draws again on that frame. The GL tests skip without an OpenGL 3.3 context."""
import copy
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
from lumensynth import bundled  # noqa: E402
from lumensynth.manifest import BYPASS  # noqa: E402
from lumensynth.manifest import HALF_SIZE  # noqa: E402
from lumensynth.manifest import MIX  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from lumensynth.manifest import Registry  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.sends import Unavailable  # noqa: E402
from passing_on import TEST_MODULES  # noqa: E402
from passing_on import awkward  # noqa: E402
from passing_on import drawn_copy  # noqa: E402
from passing_on import frame  # noqa: E402
from passing_on import make_host  # noqa: E402
from passing_on import runs  # noqa: E402
from passing_on import same  # noqa: E402
from passing_on import turns  # noqa: E402
from passing_on import wire  # noqa: E402

REGISTRY = Registry([MODULES_DIR])
# What changes nothing while the others are neutral, with a value other than its default: a tint of
# amount 0, a threshold that is off, the point a turn of 0 and a scale of 1 are about, Weight (the
# host's motion), the retired kaleidoscope's wedges and what lies past the frame's edge.
UNSEEN = {"color": {"tint_a": "#ff2000", "tint_b": "#0040ff", "threshold_level": 0.2},
          "geometry": {"pivot_x": 0.2, "pivot_y": 0.7, "weight": 2.0, "segments": 3, "edge": "mirror"}}
HOSTS = {MIX.id, HALF_SIZE.id, BYPASS.id}
NEUTRAL = [(module, pid) for module in UNSEEN for pid, _ in REGISTRY.get(module).neutral]
INSTRUMENT = "Performance instrument: two sides, a crossfader and mirrors"


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture(scope="module")
def drawn(tmp_path_factory):
    """A modules folder with color_drawn and geometry_drawn (the same passes, never at rest by
    their values), and mixer_drawn and compositor_drawn (never cut)."""
    folder = tmp_path_factory.mktemp("drawn")
    for module in UNSEEN:
        drawn_copy(folder, module, "rests")
    for module in ("mixer", "compositor"):
        drawn_copy(folder, module, "cuts")
    return folder


def effects(module, wild=True, infinite=False, **params):
    """An awkward picture through the Effect `module`, and the same one (an instance of its own)
    through <module>_drawn, each on air."""
    return {"format": 3,
            "instances": [awkward("src", 1, wild=wild, infinite=infinite),
                          awkward("src2", 1, wild=wild, infinite=infinite),
                          {"id": "fx", "module": module, "params": dict(params)},
                          {"id": "drawn", "module": f"{module}_drawn", "params": dict(params)},
                          {"id": "out1", "module": "video_out", "params": {"sender": "s1"}},
                          {"id": "out2", "module": "video_out", "params": {"sender": "s2"}}],
            "wires": [wire("src.picture", "fx.picture"), wire("fx.picture", "out1.picture"),
                      wire("src2.picture", "drawn.picture"), wire("drawn.picture", "out2.picture")]}


def set_both(host, parameter, value):
    for iid in ("fx", "drawn"):
        assert host.apply_control_message(f"/lumensynth/{iid}/{parameter}", [value])


def resting(host, iid="fx"):
    return host.graph.resting(host.graph.instances[iid])


def away(module, pid):
    """A value of a parameter that isn't its neutral one: the far end of a float's range, a
    toggle turned over, a choice's next choice."""
    p = REGISTRY.get(module).parameter(pid)
    at = dict(REGISTRY.get(module).neutral)[pid]
    if p.type == "toggle":
        return not at
    if p.type == "choice":
        return p.choices[(p.choices.index(at) + 1) % len(p.choices)]
    return p.range[0] if abs(at - p.range[0]) > abs(at - p.range[1]) else p.range[1]


# --- at rest, and exactly so ---

@pytest.mark.parametrize("unseen", [False, True])
@pytest.mark.parametrize("mix", [1.0, 0.4])
@pytest.mark.parametrize("module", list(UNSEEN))
def test_with_every_value_neutral_it_has_no_pass_and_its_pass_would_draw_its_input_bit_for_bit(ctx, drawn, module, mix,
                                                                                              unseen):
    """No pass after the warm-up's one, at any Mix, whatever the parameters that then change
    nothing are set to; reading it gives its input, light with no coverage and negative light
    included; and its pass, drawn (<module>_drawn), gives that same picture."""
    params = {"mix": mix, **(UNSEEN[module] if unseen else {})}
    with make_host(ctx, drawn) as host:
        host.load_patch(effects(module, **params))
        assert runs(host, "fx") == 1                                        # the warm-up draws it once
        for _ in range(3):
            frame(host)
        assert runs(host, "fx") == 1 and resting(host) and "fx" in host.status()["ran"]
        assert runs(host, "drawn") == 2 and not resting(host, "drawn")      # (and holds what it drew)
        picture = host.read_output("src")
        assert np.abs(picture).max() > 0.5 and (picture[..., 3] == 0).any() and (picture < 0).any()
        assert same(host.read_output("fx"), picture)
        assert host.graph.through(("fx", "picture")) == ("src", "picture")  # as what reads it does
        assert same(host.read_output("drawn"), picture)                     # its pass: the input exactly


@pytest.mark.parametrize("mix", [0.4, 0.7, 1.0])
@pytest.mark.parametrize("module", list(UNSEEN))
def test_the_hosts_mix_leaves_a_pixel_the_effect_didnt_change_as_it_came(ctx, drawn, module, mix):
    """Why the host's wet/dry mix is skipped where wet is dry (graph.py's MIXED): mixing a value
    with itself needn't give it back. As a x (1 - mix) + a x mix it lands a rounding away; as
    a + mix x (a - a), which is exact for a number, a value at infinity comes out as no number at
    all. The neutral pass, drawn, gives back a picture with both in it bit for bit, at any Mix."""
    with make_host(ctx, drawn) as host:
        host.load_patch(effects(module, infinite=True, mix=mix))
        frame(host)
        picture = host.read_output("src")
        assert np.isinf(picture).any() and np.isfinite(picture).any() and not np.isnan(picture).any()
        assert not resting(host, "drawn") and same(host.read_output("drawn"), picture)
        assert resting(host) and same(host.read_output("fx"), picture)


@pytest.mark.parametrize("module", list(UNSEEN))
def test_every_parameter_is_one_of_its_neutral_values_or_known_to_change_nothing_then(module):
    """A parameter added to the module later must say which: a neutral value in its manifest's
    "rests" (and in its pass's early return), or here that it changes nothing while the rest are
    neutral."""
    m = REGISTRY.get(module)
    named = {pid for pid, _ in m.neutral}
    assert not named & set(UNSEEN[module])
    assert {p.id for p in m.parameters} == named | set(UNSEEN[module]) | HOSTS
    assert all(dict(m.neutral)[p.id] == p.default for p in m.parameters if p.id in named)      # a new one rests


@pytest.mark.parametrize("module, pid", NEUTRAL)
def test_a_parameter_off_its_neutral_value_draws_on_that_frame_and_back_at_it_rests_again(ctx, drawn, module, pid):
    """The frame after the change (a float is then on its glide's first step) the module draws,
    the same picture as the copy that drew all along, so nothing lags; with the value back, and
    its glide done, it rests on that frame."""
    with make_host(ctx, drawn) as host:
        host.load_patch(effects(module))
        frame(host)
        frame(host)
        assert resting(host) and runs(host, "fx") == 1
        set_both(host, pid, away(module, pid))
        frame(host)
        assert not resting(host) and runs(host, "fx") == 2, pid
        assert not same(host.read_output("fx"), host.read_output("src")), pid
        assert same(host.read_output("fx"), host.read_output("drawn")), pid
        if REGISTRY.get(module).parameter(pid).rate:
            return                                                          # (a rate: below)
        set_both(host, pid, dict(REGISTRY.get(module).neutral)[pid])
        frame(host, 10)
        assert resting(host) and runs(host, "fx") == 2, pid
        assert same(host.read_output("fx"), host.read_output("src")), pid
        assert same(host.read_output("drawn"), host.read_output("src")), pid


def test_a_value_on_its_way_back_to_neutral_draws_until_it_gets_there(ctx, drawn):
    with make_host(ctx, drawn) as host:
        host.load_patch(effects("color", brightness=0.3))
        frame(host)
        set_both(host, "brightness", 0.0)
        before = runs(host, "fx")
        frame(host, 0.01)                                                   # gliding: between 0.3 and 0
        assert runs(host, "fx") == before + 1 and not resting(host)
        assert same(host.read_output("fx"), host.read_output("drawn"))
        frame(host, 10)
        assert runs(host, "fx") == before + 1 and resting(host)
        assert same(host.read_output("fx"), host.read_output("src"))


def test_a_geometry_that_spun_draws_until_its_turn_is_taken_out(ctx, drawn):
    """Spin is a rate: while it runs the picture turns, and stopped it stays turned (the position
    it reached isn't 0), so it draws; setting Rotate takes the turn out (it absorbs Spin), and
    back at 0 the Geometry rests."""
    with make_host(ctx, drawn) as host:
        host.load_patch(effects("geometry"))
        frame(host)
        set_both(host, "spin", 0.5)
        for _ in range(5):
            before = runs(host, "fx")
            frame(host, 0.1)
            assert runs(host, "fx") == before + 1 and not resting(host)
        set_both(host, "spin", 0.0)
        frame(host, 10)
        frame(host)
        assert not resting(host) and host.graph.values(host.graph.instances["fx"])["spin"] != 0
        assert same(host.read_output("fx"), host.read_output("drawn"))
        assert not same(host.read_output("fx"), host.read_output("src"))
        set_both(host, "rotate", 0.0)
        frame(host, 10)
        assert resting(host) and same(host.read_output("fx"), host.read_output("src"))


def test_a_modulated_value_rests_on_the_frames_it_is_neutral_and_draws_on_the_others(ctx, drawn):
    """An LFO turns Invert on and off: each frame is decided by the value its pass would see on
    it, so the module rests on a frame and draws on the next, with the picture that goes with each."""
    patch = effects("color")
    for inst in patch["instances"]:
        if inst["id"] in ("fx", "drawn"):
            inst["mods"] = {"invert": {"shape": "square", "rate": "1", "depth": 1.0}}
    with make_host(ctx, drawn) as host:
        host.load_patch(patch)
        rested = drew = 0
        for _ in range(60):
            before = turns(host, "fx")
            frame(host, 1 / 30)
            inverted = bool(host.graph.values(host.graph.instances["fx"])["invert"])
            assert resting(host) == (not inverted)
            assert turns(host, "fx") == before + inverted     # its pass, or the inverted picture it drew, kept
            assert same(host.read_output("fx"), host.read_output("src")) == (not inverted)
            assert same(host.read_output("fx"), host.read_output("drawn"))
            rested += not inverted
            drew += inverted
        assert rested > 5 and drew > 5


def test_a_weighed_geometry_draws_while_its_mass_is_still_arriving(ctx, drawn):
    """With Weight, a position sent back to 0 gets there by its mass, slowly at the end: the
    Geometry draws until the value its pass sees is 0 exactly, then rests."""
    with make_host(ctx, drawn) as host:
        host.load_patch(effects("geometry", weight=0.5))
        frame(host)
        assert resting(host)                                                # Weight itself changes nothing
        set_both(host, "position_x", 0.3)
        frame(host, 5)
        set_both(host, "position_x", 0.0)
        for _ in range(4):
            frame(host, 0.5)
            assert not resting(host) and same(host.read_output("fx"), host.read_output("drawn"))
        frame(host, 3600)
        assert resting(host) and same(host.read_output("fx"), host.read_output("src"))


# --- where its picture isn't its input, it draws ---

def one_effect(module, source=("src", "picture"), extra=(), extra_wires=(), **params):
    instances = [awkward("src", 1), {"id": "fx", "module": module, "params": dict(params)},
                 {"id": "out1", "module": "video_out"}, *extra]
    wires = [wire("fx.picture", "out1.picture"), *extra_wires]
    if source is not None:
        wires.append({"from": list(source), "to": ["fx", "picture"]})
    return {"format": 3, "instances": instances, "wires": wires}


def draws(host, iid="fx", frames=3):
    """Whether the instance has its turn on each of the next frames (its pass, or the picture it
    drew kept), not passing its input on."""
    for _ in range(frames):
        before = turns(host, iid)
        frame(host)
        if turns(host, iid) != before + 1:
            return False
    return True


@pytest.mark.parametrize("module", list(UNSEEN))
def test_at_half_size_a_neutral_effect_still_draws(ctx, module):
    """Its picture is then its input made smaller and scaled up again, as it was before this."""
    with make_host(ctx) as host:
        host.load_patch(one_effect(module, half_size=True))
        assert draws(host) and not resting(host)
        assert not same(host.read_output("fx"), host.read_output("src"))
        host.apply_control_message("/lumensynth/fx/half_size", [0])
        frame(host)
        assert resting(host) and same(host.read_output("fx"), host.read_output("src"))


@pytest.mark.parametrize("module", list(UNSEEN))
def test_on_another_kind_than_a_picture_a_neutral_effect_still_draws(ctx, module):
    """Its pass reads a phase as its fringes; the wire itself carries the phase."""
    ramp = {"id": "ramp", "module": "phase_source", "params": {"freq_x": 2}}
    with make_host(ctx) as host:
        host.load_patch(one_effect(module, ("ramp", "phase"), [ramp]))
        assert draws(host) and not resting(host)
        assert not same(host.read_output("fx"), host.read_output("ramp", "phase"))


@pytest.mark.parametrize("module", list(UNSEEN))
def test_behind_a_bypassed_instance_it_rests_on_what_the_bypass_passes_on(ctx, module):
    """As each side's Geometry after its bypassed Luma key in the Performance instrument."""
    key = {"id": "key1", "module": "luma_key", "params": {"bypass": True}}
    with make_host(ctx) as host:
        host.load_patch(one_effect(module, ("key1", "picture"), [key], [wire("src.picture", "key1.picture")]))
        frame(host)
        frame(host)
        assert resting(host) and runs(host, "fx") == 1
        assert host.graph.through(("fx", "picture")) == ("src", "picture")
        assert same(host.read_output("fx"), host.read_output("src"))


@pytest.mark.parametrize("behind", ["a phase", "nothing"])
def test_behind_a_bypass_that_passes_on_no_picture_it_still_draws(ctx, behind):
    """A bypassed instance passes on its input's kind as it is, or nothing: the pass draws the
    first as its picture and the second as transparent black."""
    extra = [{"id": "ramp", "module": "phase_source", "params": {"freq_x": 2}},
             {"id": "key1", "module": "luma_key", "params": {"bypass": True}}]
    wires = [wire("ramp.phase", "key1.picture")] if behind == "a phase" else []
    with make_host(ctx) as host:
        host.load_patch(one_effect("color", ("key1", "picture"), extra, wires))
        assert draws(host) and not resting(host)
        assert host.read_output("fx").any() == (behind == "a phase")


def test_a_viewer_and_a_read_of_a_neutral_effect_show_its_input(ctx):
    viewer = {"id": "viewer1", "module": "viewer"}
    with make_host(ctx) as host:
        host.load_patch(one_effect("color", extra=[viewer], extra_wires=[wire("fx.picture", "viewer1.picture")]))
        frame(host)
        graph = host.graph
        assert graph.shown("fx", "picture").texture is graph.instances["src"].outputs["picture"].texture
        assert same(host.read_output("fx"), host.read_output("src"))
        host.apply_control_message("/lumensynth/fx/invert", [1])
        frame(host)
        assert graph.shown("fx", "picture").texture is graph.instances["fx"].outputs["picture"].texture


def test_what_reads_a_neutral_effect_holds_with_its_input_and_draws_again_when_that_changes(ctx):
    twirl = {"id": "twirl1", "module": "twirl", "params": {"amount": 0.5}}
    patch = one_effect("geometry", extra=[twirl])
    patch["wires"] = [wire("src.picture", "fx.picture"), wire("fx.picture", "twirl1.picture"),
                      wire("twirl1.picture", "out1.picture")]
    with make_host(ctx) as host:
        host.load_patch(patch)
        frame(host)
        before = runs(host, "twirl1")
        frame(host)
        frame(host)
        assert runs(host, "twirl1") == before and "twirl1" in host.graph.held
        host.apply_control_message("/lumensynth/src/gain", [0.5])
        frame(host)
        assert runs(host, "twirl1") == before + 1 and resting(host)


# --- the rule, on a module the bundled ones don't have, and the manifest ---

TINT = {"id": "tint", "version": "1.0.0", "mix": True,
        "inputs": [{"id": "picture", "kind": "picture"}], "outputs": [{"id": "picture", "kind": "picture"}],
        "parameters": [{"id": "amount", "type": "float", "range": [-1, 1], "default": 0, "field": True, "glide": 0},
                       {"id": "drift", "type": "float", "range": [-1, 1], "default": 0, "rate": True, "glide": 0},
                       {"id": "swap", "type": "toggle", "default": False},
                       {"id": "tone", "type": "choice", "choices": ["as_is", "dimmed"], "default": "as_is"},
                       {"id": "note", "type": "float", "range": [0, 1], "default": 0.5}],
        "rests": {"amount": 0, "drift": 0, "swap": False, "tone": "as_is"},
        "passes": [{"fragment": "tint.frag"}]}
TINT_FRAG = """uniform sampler2D in_picture;
uniform float amount;
uniform float drift;
uniform int swap;
uniform int tone;
layout(location = 0) out vec4 picture;
void main()
{
    picture = texelFetch(in_picture, ivec2(gl_FragCoord.xy), 0);
    float by = drive_amount(amount) + fract(drift);
    if (by != 0.0) picture.rgb *= 1.0 + by;
    if (swap == 1) picture = picture.bgra;
    if (tone == 1) picture *= 0.5;
}
"""


def tint_folder(tmp_path, **changes):
    raw = {k: v for k, v in {**TINT, **changes}.items() if v is not None}
    folder = tmp_path / "tint"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "manifest.json").write_text(json.dumps(raw))
    (folder / "tint.frag").write_text(TINT_FRAG)
    return folder


def test_any_effect_that_names_its_neutral_values_rests_at_them(ctx, tmp_path):
    """A module made up here, with a float, a rate, a toggle and a choice among its neutral values
    and a float that isn't one."""
    tint_folder(tmp_path)
    with make_host(ctx, tmp_path) as host:
        host.load_patch(one_effect("tint"))
        frame(host)
        assert resting(host) and same(host.read_output("fx"), host.read_output("src"))
        for message, value, rests in (("note", 0.9, True), ("amount", 0.5, False), ("amount", 0.0, True),
                                      ("swap", 1, False), ("swap", 0, True), ("tone", "dimmed", False),
                                      ("tone", "as_is", True), ("mix", 0.5, True), ("drift", 0.03, False)):
            host.apply_control_message(f"/lumensynth/fx/{message}", [value])
            before = runs(host, "fx")
            frame(host, 10)
            assert resting(host) == rests, (message, value)
            assert runs(host, "fx") == before + (not rests), (message, value)
            assert same(host.read_output("fx"), host.read_output("src")) == rests, (message, value)
        host.apply_control_message("/lumensynth/fx/drift", [0.0])           # stopped where it got to: not at 0
        frame(host, 10)
        assert not resting(host)


def test_a_field_wired_to_a_neutral_value_keeps_the_effect_drawing(ctx, tmp_path):
    """The wire varies the value pixel by pixel, at whatever depth: only its pass knows the picture."""
    tint_folder(tmp_path)
    field = awkward("field", 3)
    for depth in (0.5, 0.0):
        patch = one_effect("tint", extra=[field], extra_wires=[wire("field.picture", "fx.amount")])
        patch["instances"][1]["depth"] = {"amount": depth}
        with make_host(ctx, tmp_path) as host:
            host.load_patch(patch)
            assert draws(host) and not resting(host), depth


@pytest.mark.parametrize("changes, says", [
    ({"rests": {}}, "neutral values"),
    ({"rests": {"amount": 0}, "mix": False}, "neutral values of a mixed module"),
    ({"rests": {"nothing": 0}}, "rests names a parameter"),
    ({"rests": {"mix": 1}}, "rests names a parameter"),                    # the host's own
    ({"rests": {"amount": 2}}, "a neutral value it can take"),             # outside its range
    ({"rests": {"amount": True}}, "a neutral value it can take"),
    ({"rests": {"drift": 0.5}}, "a neutral value it can take"),            # a rate rests only standing at 0
    ({"rests": {"swap": 0}}, "a neutral value it can take"),               # a toggle: true or false
    ({"rests": {"tone": "bright"}}, "a neutral value it can take"),        # not one of its choices
    ({"rests": {"amount": 0}, "history": [{"id": "past", "of": "output", "frames": 2}]}, "no memory"),
])
def test_malformed_neutral_values_are_refused_at_load(tmp_path, changes, says):
    with pytest.raises(ManifestError, match=says):
        load_manifest(tint_folder(tmp_path, **changes))


def test_the_modules_that_rest_by_their_values_have_no_memory_and_blur_still_rests_by_its_amount():
    resting_by_value = sorted(mid for mid in REGISTRY.ids() if REGISTRY.get(mid).neutral)
    assert resting_by_value == ["color", "geometry"]
    for mid in resting_by_value:
        m = REGISTRY.get(mid)
        assert m.mix and not m.history and not m.prepasses and m.rests is None and len(m.outputs) == 1
    blur = REGISTRY.get("blur")
    assert blur.rests == "amount" and not blur.neutral
    assert [p.id for p in REGISTRY.get("geometry").neutral_rates] == ["spin"]


# --- the Performance instrument ---

def no_senders(system, name):
    raise Unavailable("the tests send nothing")


def no_devices(system, name, options, receives):
    raise LookupError(f"no {system} source in the tests")


def instrument(ctx, drawn=None, always_drawn=False):
    """The Performance instrument on a headless Host; with `always_drawn`, every Color, Geometry,
    Mixer and Compositor in it is the copy that never rests by its values or cuts."""
    patch = copy.deepcopy(bundled.read(INSTRUMENT))
    if always_drawn:
        for inst in patch["instances"]:
            if inst["module"] in ("color", "geometry", "mixer", "compositor"):
                inst["module"] += "_drawn"
    folders = [MODULES_DIR, TEST_MODULES] + ([str(drawn)] if drawn is not None else [])
    host = Host((96, 54), ctx=ctx, senders=no_senders, receivers=no_devices, module_dirs=folders)
    host.load_patch(patch)
    return host


def test_the_performance_instruments_neutral_colors_and_geometries_rest_at_show(ctx):
    """As the patch opens: the composition's Color, and each side's source Colors and Geometries
    (the Geometries behind their bypassed Luma keys), have no pass."""
    names = ["comp_color"] + [f"side_{side}_s{n}_{what}" for side in "ab" for n in (1, 2) for what in ("color", "geo")]
    with instrument(ctx) as host:
        for _ in range(3):
            frame(host, 1 / 30)
        before = {iid: runs(host, iid) for iid in names}
        frame(host, 1 / 30)
        ran = host.status()["ran"]
        for iid in names:
            assert iid in ran and resting(host, iid), iid
            assert runs(host, iid) == before[iid], iid


def test_the_performance_instrument_plays_picture_for_picture_as_with_every_pass_drawn(ctx, drawn):
    """The whole patch beside itself with the copies that always draw: through the Show, a side's
    FX coming up and going, the composition's Color and a source's Geometry moved and put back, the
    Mirrors level and a Safe Salvo, what goes to the projector is the same bit for bit on every
    frame, while the patch as bundled draws fewer passes."""
    moves = [[], [], [],
             [("/lumensynth/side_a_fx/crossfade", 0.5)], [], [("/lumensynth/side_a_fx/crossfade", 0.0)], [],
             [("/lumensynth/comp_color/brightness", 0.2)], [], [], [("/lumensynth/comp_color/brightness", 0.0)], [], [],
             [("/lumensynth/side_a_s2_geo/scale", 1.5)], [], [], [("/lumensynth/side_a_s2_geo/scale", 1.0)], [], [],
             [("/lumensynth/mirrors_mix/crossfade", 1.0)], [], [("/lumensynth/mirrors_mix/crossfade", 0.0)], [],
             [("/lumensynth/destinations/salvo/load", "Safe: Cam 1")], [],
             [("/lumensynth/destinations/salvo/load", "Show")], [], []]
    with instrument(ctx, drawn) as bundled_one, instrument(ctx, drawn, always_drawn=True) as drawn_one:
        feeds = bundled_one.graph.instances["projector"].wires["picture"]
        passes = [0, 0]
        for n, messages in enumerate(moves):
            for k, host in enumerate((bundled_one, drawn_one)):
                for address, value in messages:
                    assert host.apply_control_message(address, [value]), address
                before = sum(host.status()["runs"].values())
                frame(host, 0.25)
                passes[k] += sum(host.status()["runs"].values()) - before
            for iid, port in (feeds, ("comp", "picture"), ("side_a_fx", "picture"), ("side_b_fx", "picture")):
                assert same(bundled_one.read_output(iid, port), drawn_one.read_output(iid, port)), (n, messages, iid)
        assert bundled_one.read_output(*feeds).any()
        assert passes[0] < passes[1]
