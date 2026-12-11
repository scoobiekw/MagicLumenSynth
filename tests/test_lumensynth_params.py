"""Playing parameters through the headless Host's control path (MagicLumenSynth, #52): glide,
rate parameters, /norm curves, clamping, field-driven depth and renaming. The OSC server hands
every message to the same Host.apply_control_message these tests call.

Most tests read the dial test module, which writes its parameters out as its shader sees them."""
import logging
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host, ManifestError  # noqa: E402
from lumensynth.manifest import MODULES_DIR, load_manifest  # noqa: E402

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
    # the speed glides 10 -> -30 over the default 0.1 s (average -10), then runs at -30
    assert seen(host, 2.1)["speed"] == pytest.approx(19.0, abs=1e-4)
    assert seen(host, 3.1)["speed"] == pytest.approx(-11.0, abs=1e-4)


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
