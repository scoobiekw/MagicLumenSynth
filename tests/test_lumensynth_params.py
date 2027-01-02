"""Playing parameters through the headless Host's control path (MagicLumenSynth, #52): glide,
rate parameters, /norm curves, clamping, field-driven depth and renaming. The OSC server hands
every message to the same Host.apply_control_message these tests call.

Most tests read the dial test module, which writes its parameters out as its shader sees them."""
import logging
import math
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
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import load_manifest  # noqa: E402
from lumensynth.params import Values  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch({"format": 1, "instances": [{"id": "dial1", "module": "dial"}]})
        yield h


def seen(host, t=None):
    """What dial1's shader saw at time t (the host's time if None): level, gain, mode, on, speed
    position, fire count, at the canvas's first pixel."""
    if t is not None:
        host.set_time(t)
    host.run_frame()
    values = host.read_output("dial1")[0, 0]
    more = host.read_output("dial1", "more")[0, 0]
    return dict(zip(("level", "gain", "mode", "on"), values.tolist())) | {"speed": float(more[0]),
                                                                         "fire": float(more[1])}


def test_a_float_glides_over_the_manifests_suggested_time_and_a_choice_steps(host):
    seen(host, 1.0)
    assert host.apply_control_message("/lumensynth/dial1/level", [6.0])
    assert host.apply_control_message("/lumensynth/dial1/mode", ["wild"])
    now = seen(host)
    assert now["level"] == pytest.approx(2.0)           # the glide (0.5 s) starts from where it was
    assert now["mode"] == 2                             # a choice changes at once
    assert seen(host, 1.25)["level"] == pytest.approx(4.0)     # half way
    assert seen(host, 1.5)["level"] == pytest.approx(6.0)
    assert seen(host, 3.0)["level"] == pytest.approx(6.0)


def test_an_instances_glide_override_replaces_the_suggested_time(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[TEST_MODULES]) as host:
        host.load_patch({"format": 1, "instances": [{"id": "dial1", "module": "dial", "glide": {"level": 2.0}}]})
        host.apply_control_message("/lumensynth/dial1/level", [10.0])
        assert seen(host, 0.5)["level"] == pytest.approx(4.0)          # 2 -> 10 over 2 s: a quarter


def test_changing_a_rate_parameters_speed_doesnt_jump_its_position(host):
    assert seen(host, 2.0)["speed"] == pytest.approx(20.0)             # 10 /s for 2 s
    host.apply_control_message("/lumensynth/dial1/speed", [-30.0])
    assert seen(host)["speed"] == pytest.approx(20.0)                  # no jump
    # the speed glides 10 -> -30 over the default 0.05 s (average -10), then runs at -30
    assert seen(host, 2.05)["speed"] == pytest.approx(19.5, abs=1e-4)
    assert seen(host, 3.05)["speed"] == pytest.approx(-10.5, abs=1e-4)


def test_spin_changes_without_the_pattern_jumping(ctx):
    with Host((64, 48), ctx=ctx) as host:
        host.load_patch({"format": 1, "instances": [{"id": "pattern1", "module": "pattern",
                                                     "params": {"spacing": 0.1, "spin": 20.0}}]})
        host.set_time(3.0)
        host.run_frame()
        before = host.read_output("pattern1")
        host.apply_control_message("/lumensynth/pattern1/spin", [-90.0])
        host.run_frame()
        assert np.array_equal(host.read_output("pattern1"), before)


@pytest.mark.parametrize("address, value, want", [
    ("/lumensynth/dial1/gain/norm", 0.5, 1.0),         # log 0.01..100: the geometric midpoint
    ("/lumensynth/dial1/gain/norm", 0.75, 10.0),
    ("/lumensynth/dial1/level/norm", 0.5, 5.0),        # linear 0..10: the arithmetic midpoint
    ("/lumensynth/dial1/level/norm", 1.7, 10.0),       # clamped
    ("/lumensynth/dial1/gain", 500.0, 100.0),          # out of range: clamped
    ("/lumensynth/dial1/gain", 0.0, 0.01),
])
def test_norm_follows_the_parameters_curve_and_values_clamp(host, address, value, want):
    assert host.apply_control_message(address, [value])
    name = address.split("/")[3]
    assert seen(host, 10.0)[name] == pytest.approx(want, rel=1e-5)


def test_choices_toggles_and_triggers_step(host):
    host.apply_control_message("/lumensynth/dial1/mode/norm", [0.5])
    host.apply_control_message("/lumensynth/dial1/on", [1])
    host.apply_control_message("/lumensynth/dial1/fire", [])
    host.apply_control_message("/lumensynth/dial1/fire", [1])
    assert {k: v for k, v in seen(host).items() if k in ("mode", "on", "fire")} == {"mode": 1, "on": 1, "fire": 2}
    host.apply_control_message("/lumensynth/dial1/on", [])                 # no argument toggles
    host.apply_control_message("/lumensynth/dial1/mode", [0])              # by index
    assert (seen(host)["on"], seen(host)["mode"]) == (0, 0)


@pytest.mark.parametrize("address, args", [
    ("/lumensynth/dial9/level", [1.0]),               # no such instance
    ("/lumensynth/dial1/volume", [1.0]),              # no such parameter
    ("/lumensynth/dial1/level/wobble", [1.0]),
    ("/moire/a/spin", [1.0]),
    ("/lumensynth/dial1/level", ["loud"]),            # not a value it takes
    ("/lumensynth/dial1/mode", ["chaos"]),
    ("/lumensynth/dial1/on/norm", [1.0]),
])
def test_unknown_addresses_and_values_change_nothing_and_are_logged(host, caplog, address, args):
    before = seen(host)
    with caplog.at_level(logging.WARNING, logger="lumensynth.control"):
        assert not host.apply_control_message(address, args)
    assert address in caplog.text
    assert seen(host, 5.0) | {"speed": 0} == before | {"speed": 0}


def test_addresses_are_matched_ignoring_case(host):
    assert host.apply_control_message("/LumenSynth/Dial1/MODE", ["Hard"])
    assert seen(host)["mode"] == 1


def test_a_field_driven_parameter_varies_per_pixel_by_the_wires_scalar_reading(ctx):
    patch = {"format": 1,
             "instances": [{"id": "lines", "module": "pattern", "params": {"spacing": 0.25, "weight": 0.5}},
                           {"id": "dial1", "module": "dial", "params": {"level": 3.0}, "depth": {"level": 2.0}}],
             "wires": [{"from": ["lines", "picture"], "to": ["dial1", "level"]}]}
    with Host((64, 48), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.run_frame()
        picture = host.read_output("lines")
        level = host.read_output("dial1")[..., 0]
        luminance = picture[..., :3] @ np.array([0.2126, 0.7152, 0.0722])     # Rec.709 Y
        assert luminance.min() == 0 and luminance.max() == pytest.approx(1.0)   # white lines on nothing
        assert level == pytest.approx(3.0 + 2.0 * luminance, abs=1e-5)
        host.apply_control_message("/lumensynth/dial1/level/depth", [-1.0])
        host.run_frame()
        assert host.read_output("dial1")[..., 0] == pytest.approx(3.0 - luminance, abs=1e-5)


def test_an_unwired_field_driven_parameter_is_its_value(host):
    host.apply_control_message("/lumensynth/dial1/level/depth", [5.0])
    assert seen(host)["level"] == pytest.approx(2.0)


def test_renaming_an_instance_moves_its_address(host):
    host.rename_instance("dial1", "fringes")
    assert host.apply_control_message("/lumensynth/fringes/mode", ["hard"])
    assert not host.apply_control_message("/lumensynth/dial1/mode", ["wild"])
    host.run_frame()
    assert host.read_output("fringes")[0, 0, 2] == 1
    assert ("/lumensynth/fringes/mode", ["hard"]) in host.controls()


def test_a_renamed_instance_keeps_its_wires(ctx):
    patch = {"format": 1,
             "instances": [{"id": "pattern1", "module": "pattern", "params": {"spacing": 0.1}},
                           {"id": "probe1", "module": "probe"}],
             "wires": [{"from": ["pattern1", "picture"], "to": ["probe1", "source"]}]}
    with Host((32, 24), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:
        host.load_patch(patch)
        host.rename_instance("pattern1", "left")
        host.run_frame()
        assert np.array_equal(host.read_output("probe1"), host.read_output("left"))


@pytest.mark.parametrize("new", ["Fringes", "2fringes", "fr inges", "", "dial2"])
def test_an_instance_cant_be_renamed_to_a_bad_or_taken_id(ctx, new):
    with Host((4, 4), ctx=ctx, module_dirs=[TEST_MODULES]) as host:
        host.load_patch({"format": 1, "instances": [{"id": "dial1", "module": "dial"},
                                                    {"id": "dial2", "module": "dial"}]})
        with pytest.raises(ValueError):
            host.rename_instance("dial1", new)


def test_glide_and_field_are_for_floats_only(tmp_path):
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "manifest.json").write_text(
        '{"id": "bad", "version": "1.0.0", "outputs": [{"id": "o", "kind": "picture"}],'
        ' "parameters": [{"id": "m", "type": "choice", "choices": ["a"], "default": "a", "field": true}],'
        ' "passes": [{"fragment": "x.frag"}]}')
    with pytest.raises(ManifestError, match="only float"):
        load_manifest(folder)



@pytest.mark.parametrize("word", ["smooth", "active", "sample", "dmat2x2", "gl_level", "a__b"])
def test_a_glsl_reserved_word_isnt_a_parameter_id(tmp_path, word):
    # a parameter id is its uniform's name: a reserved word fails at load, naming it, rather
    # than as a shader compile error (ports are safe: their uniforms are in_<id>)
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "manifest.json").write_text(
        '{"id": "bad", "version": "1.0.0", "outputs": [{"id": "o", "kind": "picture"}],'
        f' "parameters": [{{"id": "{word}", "type": "toggle", "default": false}}],'
        ' "passes": [{"fragment": "x.frag"}]}')
    with pytest.raises(ManifestError, match=f"{word!r} is a GLSL reserved word"):
        load_manifest(folder)


def test_a_per_port_parameter_isnt_one_numbering_makes_reserved(tmp_path):
    # a per_port parameter's uniforms are <id>1, <id>2, ...: vec becomes vec2
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "manifest.json").write_text(
        '{"id": "bad", "version": "1.0.0", "outputs": [{"id": "o", "kind": "picture", "grows": true}],'
        ' "parameters": [{"id": "vec", "type": "float", "range": [0, 1], "default": 0, "per_port": "o"}],'
        ' "passes": [{"fragment": "x.frag"}]}')
    with pytest.raises(ManifestError, match="'vec' is a GLSL reserved word"):
        load_manifest(folder)


# Weight (scoobiekw/MagicLumenSynth#201). The weighty test module's weight (1 s) weighs x and
# zoom. Its mass is critically damped with w = 4 / weight = 4 per second, so from rest a step of
# x by D is at D (1 - (1 + w t) e^(-w t)): 1 - 2/e after 0.25 s, 1 - 3/e^2 after 0.5 s, 1 - 5/e^4
# after 1 s (90%), and 1 - 1.2/e^0.2 after 0.05 s, where a glide over 1 s would be at 0.05.

@pytest.fixture
def weighty(ctx):
    with Host((2, 2), ctx=ctx, module_dirs=[TEST_MODULES]) as h:
        h.load_patch({"format": 1, "instances": [{"id": "w1", "module": "weighty"}]})
        h.set_time(1.0)
        yield h


def weighed(host, t=None):
    """What weighty's shader saw at time t (the host's time if None): x, zoom and loose."""
    if t is not None:
        host.set_time(t)
    host.run_frame()
    return dict(zip(("x", "zoom", "loose"), host.read_output("w1")[0, 0, :3].tolist()))


def test_a_weighed_change_starts_slowly_then_eases_in(weighty):
    weighty.apply_control_message("/lumensynth/w1/x", [1.0])
    weighty.apply_control_message("/lumensynth/w1/loose", [1.0])
    now = weighed(weighty)
    assert now["x"] == 0.0                                       # nothing moves at once
    assert now["loose"] == pytest.approx(1.0)                    # an unweighed float is there
    assert weighed(weighty, 1.05)["x"] == pytest.approx(1 - 1.2 / math.exp(0.2), abs=1e-6)
    assert weighed(weighty, 1.25)["x"] == pytest.approx(1 - 2 / math.e, abs=1e-6)
    assert weighed(weighty, 1.5)["x"] == pytest.approx(1 - 3 / math.e ** 2, abs=1e-6)
    assert weighed(weighty, 2.0)["x"] == pytest.approx(1 - 5 / math.e ** 4, abs=1e-6)
    assert weighed(weighty, 11.0)["x"] == pytest.approx(1.0, abs=1e-6)          # and arrives


def test_where_the_mass_goes_doesnt_depend_on_the_frame_rate(weighty):
    weighty.apply_control_message("/lumensynth/w1/x", [1.0])
    for frame in range(1, 16):                                   # 60 frames a second
        weighty.set_time(1.0 + frame / 60)
    assert weighed(weighty)["x"] == pytest.approx(1 - 2 / math.e, abs=1e-6)


def test_a_weighed_change_keeps_its_momentum(weighty):
    # at 0.25 s x is a = 1 - 2/e, moving at 16 t e^(-4 t) = 4/e a second. Sent back to 0, it carries
    # on up: x = (a + b t) e^(-4 t) with b = 4/e + 4a = 4 - 4/e, so after 0.1 s (1.4 - 2.4/e)/e^0.4
    weighty.apply_control_message("/lumensynth/w1/x", [1.0])
    assert weighed(weighty, 1.25)["x"] == pytest.approx(1 - 2 / math.e, abs=1e-6)
    weighty.apply_control_message("/lumensynth/w1/x", [0.0])
    assert weighed(weighty, 1.35)["x"] == pytest.approx((1.4 - 2.4 / math.e) / math.exp(0.4), abs=1e-6)
    assert weighed(weighty, 11.0)["x"] == pytest.approx(0.0, abs=1e-6)


def test_a_log_float_moves_with_weight_in_log_units(weighty):
    weighty.apply_control_message("/lumensynth/w1/zoom", [100.0])          # 1 -> 100
    assert weighed(weighty, 1.25)["zoom"] == pytest.approx(100 ** (1 - 2 / math.e), rel=1e-5)


def test_a_heavier_weight_takes_longer(weighty):
    weighty.apply_control_message("/lumensynth/w1/weight", [2.0])          # w = 2: 0.5 s is w t = 1
    weighty.apply_control_message("/lumensynth/w1/x", [1.0])
    assert weighed(weighty, 1.5)["x"] == pytest.approx(1 - 2 / math.e, abs=1e-6)


def test_weight_0_moves_as_the_glide_does(ctx):
    with Host((2, 2), ctx=ctx, module_dirs=[TEST_MODULES]) as host:
        host.load_patch({"format": 1, "instances": [{"id": "w1", "module": "weighty", "params": {"weight": 0},
                                                     "glide": {"x": 1.0}}]})
        host.set_time(1.0)
        host.apply_control_message("/lumensynth/w1/x", [1.0])
        assert weighed(host, 1.25)["x"] == pytest.approx(0.25, abs=1e-6)          # a straight line
        assert weighed(host, 2.0)["x"] == pytest.approx(1.0, abs=1e-6)


def test_setting_weight_to_0_mid_move_lands_at_once(weighty):
    weighty.apply_control_message("/lumensynth/w1/x", [1.0])
    weighed(weighty, 1.25)
    weighty.apply_control_message("/lumensynth/w1/weight", [0.0])
    assert weighed(weighty)["x"] == pytest.approx(1.0)


def test_a_modulator_swings_around_the_weighed_value(weighty):
    # a square LFO at full depth adds 1 to x's 0..1 place in its range (-10..10: 20 a unit), so
    # x is pushed to the top of the range, however heavy; with it off, x is weighed again
    weighty.apply_control_message("/lumensynth/w1/x/mod/shape", ["square"])
    weighty.apply_control_message("/lumensynth/w1/x/mod/depth", [1.0])
    weighty.apply_control_message("/lumensynth/w1/x", [1.0])
    seen_x = weighed(weighty, 1.25)["x"]
    weighty.apply_control_message("/lumensynth/w1/x/mod/shape", ["off"])
    assert weighed(weighty)["x"] == pytest.approx(1 - 2 / math.e, abs=1e-6)
    assert seen_x != pytest.approx(1 - 2 / math.e, abs=1e-3)


@pytest.mark.parametrize("weighs, why", [
    ('["nope"]', "unknown"),
    ('["spin"]', "a rate"),
    ('["whole"]', "whole"),
    ('["mode"]', "a choice"),
])
def test_a_weight_weighs_floats_that_arent_rates_or_whole(tmp_path, weighs, why):
    folder = tmp_path / "bad"
    folder.mkdir()
    (folder / "manifest.json").write_text(
        '{"id": "bad", "version": "1.0.0", "outputs": [{"id": "o", "kind": "picture"}],'
        ' "parameters": [{"id": "spin", "type": "float", "range": [0, 1], "default": 0, "rate": true},'
        ' {"id": "whole", "type": "float", "range": [0, 4], "default": 0, "whole": true},'
        ' {"id": "mode", "type": "choice", "choices": ["a"], "default": "a"},'
        f' {{"id": "weight", "type": "float", "range": [0, 5], "default": 0, "weighs": {weighs}}}],'
        ' "passes": [{"fragment": "x.frag"}]}')
    with pytest.raises(ManifestError, match="weighs"):
        load_manifest(folder)


# /now and /glide (scoobiekw/MagicLumenSynth#328): a timeline's automation draws its own curve,
# about 50 values a second; each starting a new glide would arrive smoothed and late.

def test_a_value_sent_to_now_is_there_on_the_next_frame_without_its_glide(host):
    seen(host, 1.0)
    assert host.apply_control_message("/lumensynth/dial1/level/now", [6.0])
    assert seen(host, 1.0 + 1 / 60)["level"] == pytest.approx(6.0)       # no 0.5 s glide
    assert host.apply_control_message("/lumensynth/dial1/level/norm/now", [0.25])
    assert seen(host, 1.0 + 2 / 60)["level"] == pytest.approx(2.5)
    assert host.apply_control_message("/lumensynth/dial1/level", [8.0])  # the plain address still glides
    assert seen(host, 1.0 + 2 / 60 + 0.25)["level"] == pytest.approx(5.25)


def test_now_on_a_choice_or_toggle_sets_it_as_usual_and_a_trigger_has_none(host):
    assert host.apply_control_message("/lumensynth/dial1/mode/now", ["hard"])
    assert host.apply_control_message("/lumensynth/dial1/on/now", [1])
    now = seen(host, 1.0)
    assert (now["mode"], now["on"]) == (1, 1)
    assert not host.apply_control_message("/lumensynth/dial1/fire/now", [])


def test_a_stream_to_now_follows_the_drawn_curve_frame_by_frame(host):
    """A Chataigne Mapping layer at 50 Hz: each frame shows the last value sent before it."""
    seen(host, 1.0)
    for i in range(1, 20):
        drawn = 10 * i / 20
        host.apply_control_message("/lumensynth/dial1/level/now", [drawn])
        assert seen(host, 1.0 + i / 50)["level"] == pytest.approx(drawn)


def test_now_skips_a_weighed_floats_ease_and_stops_it(weighty):
    weighty.apply_control_message("/lumensynth/w1/x", [1.0])
    weighed(weighty, 1.25)                                       # on its way, moving
    weighty.apply_control_message("/lumensynth/w1/x/now", [-1.0])
    assert weighed(weighty)["x"] == pytest.approx(-1.0)
    assert weighed(weighty, 1.5)["x"] == pytest.approx(-1.0)    # no momentum carried past it


def test_glide_sets_a_floats_glide_time_in_the_patch_and_saves_it(host):
    seen(host, 1.0)
    assert host.apply_control_message("/lumensynth/dial1/level/glide", [0])
    host.apply_control_message("/lumensynth/dial1/level", [6.0])
    assert seen(host, 1.0 + 1 / 60)["level"] == pytest.approx(6.0)        # glide 0: there at once
    assert host.patch()["instances"][0]["glide"] == {"level": 0.0}
    assert host.apply_control_message("/lumensynth/dial1/level/glide", ["2"])     # as text, as from a text field
    host.apply_control_message("/lumensynth/dial1/level", [10.0])
    assert seen(host, 1.0 + 1 / 60 + 0.5)["level"] == pytest.approx(7.0)  # 6 -> 10 over 2 s: a quarter
    assert host.apply_control_message("/lumensynth/dial1/level/glide", [])      # back to the module's 0.5 s
    assert "level" not in host.patch()["instances"][0]["glide"]
    assert host.apply_control_message("/lumensynth/dial1/level/glide", [1000])
    assert host.patch()["instances"][0]["glide"] == {"level": 60.0}             # clamped


def test_glide_takes_seconds_on_floats_only(host):
    assert not host.apply_control_message("/lumensynth/dial1/level/glide", [-1])
    assert not host.apply_control_message("/lumensynth/dial1/level/glide", ["soon"])
    assert not host.apply_control_message("/lumensynth/dial1/level/glide", ["nan"])
    assert not host.apply_control_message("/lumensynth/dial1/level/glide", ["inf"])
    assert not host.apply_control_message("/lumensynth/dial1/mode/glide", [0])
    assert not host.apply_control_message("/lumensynth/dial1/fire/glide", [0])
    assert "glide" not in host.patch()["instances"][0] or host.patch()["instances"][0]["glide"] == {}


def test_a_modulator_taken_away_or_added_while_the_values_are_read_breaks_nothing(monkeypatch):
    """The page's poll reads Values.now with no lock held, as a controller may set a modulator."""
    m = load_manifest(MODULES_DIR / "interference")
    floats = [p.id for p in m.parameters if p.type == "float" and not p.rate]
    lfo = {"shape": "sine", "rate": "1", "depth": 0.3}
    values = Values(m, mods={pid: lfo for pid in floats[:2]})
    plain, calls = Values.modulated, []

    def meanwhile(self, p, base=None):
        if not calls:
            self.put_mod(floats[1], None)
            self.put_mod(floats[2], lfo)
            self.put_mod(floats[3], lfo)
        calls.append(p.id)
        return plain(self, p, base)

    monkeypatch.setattr(Values, "modulated", meanwhile)
    assert set(values.now()) == {p.id for p in m.parameters} and len(calls) > 1


@pytest.mark.parametrize("folder", sorted(p.parent.name for p in MODULES_DIR.glob("*/manifest.json")))
def test_every_value_read_at_once_is_the_one_read_by_itself(folder):
    """Values.now (every running instance's, every frame) against current, parameter by parameter: gliding, at rest,
    modulated, weighed, a rate's position and a float that bends with it."""
    m = load_manifest(MODULES_DIR / folder)
    rng = np.random.default_rng(5)
    for swung in (0, 3):
        floats = [p.id for p in m.parameters if p.type == "float"]
        values = Values(m, mods={pid: {"shape": "sine", "rate": "1", "depth": 0.3} for pid in floats[:swung]})
        for _ in range(12):
            for p in m.parameters:
                if rng.random() < 0.3:
                    values.set(p.id, [float(rng.uniform(*p.range)) if p.type == "float"
                                      else str(rng.choice(p.choices)) if p.type == "choice" else 1])
            values.advance(float(rng.choice([0.0, 1 / 60, 0.2])), beats=0.1)
            now = values.now()
            assert list(now) == [p.id for p in m.parameters]
            assert now == {p.id: values.current(p) for p in m.parameters}
