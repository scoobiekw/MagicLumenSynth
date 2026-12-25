"""Looks (#74) through the headless Host seam, now retired into the Group library
(scoobiekw/MagicLumenSynth#246): the deprecated /look addresses keep working. .../look/save groups
the chain upstream of a Router input and saves it to the Group library (in the settings folder);
.../look loads a library Group onto a Router input, replacing the chain there with a fresh copy
placed as a Group (or swapping the Group already there). A load is a live edit: compiled and run
once off air, swapped in on a frame boundary. Saved Looks (looks/) are copied into the library.

The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe) and macOS."""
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
from lumensynth import groups  # noqa: E402
from lumensynth.group_library import BUILT_IN  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.manifest import ManifestError  # noqa: E402
from test_lumensynth_patches import assert_same_render  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx, folder):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], folder=str(folder))


def rig():
    """router1 with a moving fringe chain on input 1 (two Patterns into Interference, one
    modulated) and a grey flat on input 2."""
    return {"format": 2, "instances": [
        {"id": "router1", "module": "router", "params": {"program": 1, "preview": 2}},
        {"id": "left", "module": "pattern", "seed": 5,
         "params": {"pattern": "circles", "spacing": 0.05, "spin": 10.0},
         "mods": {"spacing": {"shape": "sine", "sync": False, "rate": 0.5, "phase": 0.0, "depth": 0.2}}},
        {"id": "right", "module": "pattern", "params": {"spacing": 0.04, "angle": 12.0}},
        {"id": "fringes", "module": "interference", "params": {"wavelength": 610.0}},
        {"id": "grey", "module": "flat", "params": {"level": 0.25}}],
        "wires": [{"from": ["left", "phase"], "to": ["fringes", "beam_a"]},
                  {"from": ["right", "phase"], "to": ["fringes", "beam_b"]},
                  {"from": ["fringes", "picture"], "to": ["router1", "input1"]},
                  {"from": ["grey", "picture"], "to": ["router1", "input2"]}]}


def library(*names):
    """The Groups a library lists: the built-in ones (the built-in Looks among them) and these."""
    return sorted([*BUILT_IN, *names], key=str.lower)


def buses(host, t):
    host.set_time(t)
    host.run_frame()
    return host.read_output("router1", "program"), host.read_output("router1", "preview")


def ids(host):
    return {i["id"] for i in host.patch()["instances"]}


def test_a_look_saved_from_one_input_and_loaded_onto_another_gives_the_same_picture(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        buses(host, 1.0)
        assert host.save_look("router1", 1, "Fringes") == {"name": "Fringes", "revision": 1}
        host.load_look("router1", 2, "fringes")         # names match ignoring case
        for t in (1.5, 2.25):
            program, preview = buses(host, t)
            assert_same_render(preview, program)


def test_loading_onto_an_occupied_input_replaces_its_chain_and_the_old_instances_are_gone(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        buses(host, 1.0)
        host.save_look("router1", 1, "Fringes")
        host.load_look("router1", 1, "Fringes")
        assert ids(host) == {"router1", "grey", "pattern1", "pattern2", "interference1"}
        wires = {(tuple(w["from"]), tuple(w["to"])) for w in host.patch()["wires"]}
        assert (("interference1", "picture"), ("router1", "input1")) in wires
        host.load_look("router1", 2, "Fringes")         # the grey flat on input 2 is replaced too
        assert ids(host) == {"router1", "pattern1", "pattern2", "interference1",
                             "pattern3", "pattern4", "interference2"}


def test_an_instance_that_also_feeds_something_else_stays_when_its_chain_is_replaced(ctx, tmp_path):
    patch = rig()
    patch["wires"].append({"from": ["right", "phase"], "to": ["router1", "input3"]})
    with make_host(ctx, tmp_path) as host:
        host.load_patch(patch)
        host.save_look("router1", 2, "Grey")
        host.load_look("router1", 1, "Grey")
        assert ids(host) == {"router1", "grey", "right", "flat1"}


def test_a_look_loads_off_air_and_the_frame_that_swaps_it_in_compiles_nothing(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        buses(host, 1.0)
        host.save_look("router1", 1, "Fringes")
        before = host.status()
        host.load_look("router1", 2, "Fringes")
        loaded = host.status()
        assert loaded["compiles"] > before["compiles"]                  # compiled in the load...
        assert {"pattern1", "pattern2", "interference1"} <= set(loaded["runs"])  # ...and run once, off air
        host.set_time(1.5)
        host.run_frame()
        assert host.status()["compiles"] == loaded["compiles"]         # nothing more on air


def test_a_look_made_with_an_older_module_version_opens_pinned_to_it(ctx, tmp_path):
    # Interference 0.1.0, before Balance's ends showed a beam as it shows alone (0.2.0): "A only"
    # of two unit beams was half as bright (as test_lumensynth_patches pins for patches)
    os.makedirs(tmp_path / "looks")
    (tmp_path / "looks" / "Old fringes.json").write_text(json.dumps({
        "format": 1, "output": ["fringes", "picture"],
        "instances": [{"id": "fringes", "module": "interference", "version": "0.1.0",
                       "params": {"light": "laser", "balance": -1.0}}], "wires": []}), encoding="utf-8")
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        assert host.group_library.names() == library("Old fringes")
        host.load_look("router1", 2, "old fringes")
        assert [i["version"] for i in host.patch()["instances"] if i["module"] == "interference"] == ["0.3.0", "0.1.0"]
        _, preview = buses(host, 0.0)
        assert preview[..., :3] @ [0.2126, 0.7152, 0.0722] == pytest.approx(0.5, abs=1e-4)


def test_a_look_keeps_its_values_and_modulators_and_the_library_outlives_the_host(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        host.save_look("router1", 1, "Circles")
    with make_host(ctx, tmp_path) as host:                  # another session, the same settings folder
        host.load_patch(rig())
        assert host.group_library.names() == library("Circles")
        host.load_look("router1", 2, "Circles")
        copy = next(i for i in host.patch()["instances"] if i["id"] == "pattern1")
        assert copy["seed"] == 5 and copy["params"]["spacing"] == 0.05 and copy["params"]["pattern"] == "circles"
        assert copy["mods"]["spacing"]["depth"] == 0.2 and copy["mods"]["spacing"]["shape"] == "sine"


def test_a_look_loads_from_its_osc_address_with_the_input_and_the_looks_name(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        host.save_look("router1", 1, "Fringes")
        assert host.apply_control_message("/lumensynth/router1/look", [2, "Fringes"])
        assert "grey" not in ids(host) and "interference1" in ids(host)
        assert not host.apply_control_message("/lumensynth/router1/look", [2, "No such look"])
        assert not host.apply_control_message("/lumensynth/router1/look", ["Fringes"])
        assert ids(host) == {"router1", "left", "right", "fringes", "pattern1", "pattern2", "interference1"}


def test_a_look_saves_from_its_osc_address(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        assert host.apply_control_message("/lumensynth/router1/look/save", [1, "Circles"])
        assert host.group_library.names() == library("Circles")
        assert not host.apply_control_message("/lumensynth/router1/look/save", [3, "Nothing"])   # the spare
        assert host.group_library.names() == library("Circles")


def test_refused_loads_leave_the_patch_as_it_was(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        host.save_look("router1", 1, "Fringes")
        before = host.patch()
        for router, input_, name in (("router1", 2, "Nope"), ("router9", 2, "Fringes"), ("router1", 0, "Fringes"),
                                     ("router1", "beam", "Fringes")):
            with pytest.raises(ValueError):
                host.load_look(router, input_, name)
        assert host.patch() == before
    with Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as host:     # no settings folder
        host.load_patch(rig())
        assert host.group_library.names() == library()                # only the built-in ones
        with pytest.raises(ValueError, match="settings folder"):
            host.save_look("router1", 1, "Fringes")


def test_a_grouped_router_fed_from_outside_plays_as_before(ctx, tmp_path):
    """docs/adr/0018: grouping is a view, so Program, Preview and Take are the ungrouped patch's."""
    shown = []
    for group in (False, True):
        with make_host(ctx, tmp_path) as host:
            host.load_patch(rig())
            if group:
                host.apply_edits([{"op": "group", "ids": ["router1"], "id": "picker"}])
                assert groups.find(host.patch(), "picker")["members"] == ["router1"]
            before = buses(host, 1.0)
            assert host.apply_control_message("/lumensynth/router1/take", [1])
            shown.append([*before, *buses(host, 1.5)])
    assert not np.array_equal(shown[0][0], shown[0][1])
    for alone, in_a_group in zip(*shown):
        assert_same_render(in_a_group, alone)


def test_a_look_never_removes_an_instance_outside_its_routers_group(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        host.apply_edits([{"op": "group", "ids": ["router1", "fringes"], "id": "picker", "name": "Picker"}])
        before = host.patch()
        for input_ in (1, 2):                           # part of the chain is outside, then all of it
            with pytest.raises(ManifestError, match="outside Picker"):
                host.load_look("router1", input_, "Grid")
        assert not host.apply_control_message("/lumensynth/router1/look", [2, "Grid"])
        assert host.patch() == before

        host.apply_edits([{"op": "group", "ids": ["grey"], "id": "chain2"}])     # a Group feeding the input: swapped
        host.load_look("router1", 2, "Grid")
        assert "grey" not in ids(host) and {"router1", "left", "right", "fringes"} <= ids(host)
        assert groups.find(host.patch(), "chain2")["library"]["name"] == "Grid"


def test_a_look_replaces_a_chain_inside_its_routers_group(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        host.apply_edits([{"op": "group", "ids": ["router1", "grey"], "id": "picker"}])
        host.load_look("router1", 2, "Grid")
        assert "grey" not in ids(host) and {"router1", "left", "right", "fringes"} <= ids(host)
        assert groups.find(host.patch(), "picker")["members"] == ["router1"]


def test_a_midi_note_learned_for_a_look_loads_it_onto_its_input(ctx, tmp_path):
    with make_host(ctx, tmp_path) as host:
        host.load_patch(rig())
        host.save_look("router1", 1, "Fringes")
        look = next(t for t in host.triggers() if t["instance"] == "router1" and t["trigger"] == "look")
        assert look["address"] == "/lumensynth/router1/look"
        host.midi_map.learn("/lumensynth/router1/look", [2, "Fringes"])
        host.midi_map.message("usb_midi", 0x99, 36, 100)            # binds note 36, channel 10
        assert "grey" in ids(host)
        host.midi_map.message("usb_midi", 0x99, 36, 100)            # fires it
        assert "grey" not in ids(host) and "interference1" in ids(host)
        assert host.midi_map.mappings() == [{"target": "/lumensynth/router1/look", "args": [2, "Fringes"],
                                             "port": "usb_midi", "message": "note", "channel": 10, "number": 36}]
        with pytest.raises(ValueError):
            host.midi_map.learn("/lumensynth/router1/look")           # which input and Look?
