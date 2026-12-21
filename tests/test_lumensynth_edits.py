"""Live edits (#66) through the headless Host seam: adding and removing instances and wires on a
running patch. An edited patch must give the frames the same patch loaded whole gives, compile
off air (in the edit, never on the frame that swaps it in), and refuse an edit it can't apply,
leaving the running patch as it was.

The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe) and macOS."""
import copy
import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_patches import assert_same_render  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
W, H = 96, 64


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])


LEFT = {"id": "left", "module": "pattern", "params": {"pattern": "circles", "spacing": 0.05, "spin": 10.0}}
RIGHT = {"id": "right", "module": "pattern", "params": {"spacing": 0.04, "angle": 12.0}}
FRINGES = {"id": "fringes", "module": "interference", "params": {"wavelength": 610.0}}
LEFT_TO_A = {"from": ["left", "phase"], "to": ["fringes", "beam_a"]}
RIGHT_TO_B = {"from": ["right", "phase"], "to": ["fringes", "beam_b"]}


def two_patterns():
    return {"format": 1, "instances": [copy.deepcopy(i) for i in (FRINGES, LEFT, RIGHT)],
            "wires": [copy.deepcopy(LEFT_TO_A), copy.deepcopy(RIGHT_TO_B)]}


def one_pattern():
    return {"format": 1, "instances": [copy.deepcopy(FRINGES), copy.deepcopy(LEFT)],
            "wires": [copy.deepcopy(LEFT_TO_A)]}


def render(host, t, iid="fringes"):
    host.set_time(t)
    host.run_frame()
    return host.read_output(iid)


def whole(ctx, patch, t, iid="fringes"):
    """The frame at `t` of `patch` loaded whole on a fresh host."""
    with make_host(ctx) as h:
        h.set_time(t)
        h.load_patch(patch)
        return render(h, t, iid)


def test_adding_an_instance_and_its_wire_gives_the_frames_of_the_patch_loaded_whole(ctx):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        render(h, 0.25)
        h.add_instance(RIGHT)
        h.add_wire(("right", "phase"), ("fringes", "beam_b"))
        assert_same_render(render(h, 0.5), whole(ctx, two_patterns(), 0.5))


def test_removing_an_instance_takes_its_wires_with_it_and_gives_the_frames_of_the_patch_loaded_whole(ctx):
    with make_host(ctx) as h:
        h.load_patch(two_patterns())
        render(h, 0.25)
        h.remove_instance("right")
        assert "right" not in {i["id"] for i in h.patch()["instances"]}
        assert h.patch()["wires"] == [LEFT_TO_A]
        assert_same_render(render(h, 0.5), whole(ctx, one_pattern(), 0.5))


def test_removing_a_wire_gives_the_frames_of_the_patch_loaded_whole(ctx):
    want = two_patterns()
    want["wires"] = [LEFT_TO_A]
    with make_host(ctx) as h:
        h.load_patch(two_patterns())
        render(h, 0.25)
        h.remove_wire(("fringes", "beam_b"))
        assert_same_render(render(h, 0.5), whole(ctx, want, 0.5))


def test_a_wire_into_a_wired_input_replaces_the_wire_that_was_there(ctx):
    want = two_patterns()
    want["wires"] = [{"from": ["right", "phase"], "to": ["fringes", "beam_a"]}, RIGHT_TO_B]
    with make_host(ctx) as h:
        h.load_patch(two_patterns())
        h.add_wire(("right", "phase"), ("fringes", "beam_a"))
        assert sorted(map(str, h.patch()["wires"])) == sorted(map(str, want["wires"]))
        assert_same_render(render(h, 0.5), whole(ctx, want, 0.5))


def test_an_edit_compiles_and_runs_off_air_and_the_frame_that_swaps_it_in_compiles_nothing(ctx):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        render(h, 0.0)
        before = h.status()
        assert before["runs"] == {"fringes": 2, "left": 2}               # warm-up and one frame
        h.add_instance(RIGHT)
        h.add_wire(("right", "phase"), ("fringes", "beam_b"))
        edited = h.status()
        assert edited["compiles"] > before["compiles"]                  # the edits compiled...
        assert edited["runs"] == {"fringes": 4, "left": 4, "right": 2}  # ...and ran once each, off air
        render(h, 0.1)
        swapped = h.status()
        assert swapped["compiles"] == edited["compiles"]                # nothing on the swap-in frame
        assert swapped["runs"] == {"fringes": 5, "left": 5, "right": 3}


def test_several_edits_applied_together_compile_and_run_once(ctx):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        compiled = h.status()["compiles"]
        h.apply_edits([{"op": "add_instance", "instance": RIGHT},
                       {"op": "add_wire", "from": ["right", "phase"], "to": ["fringes", "beam_b"]}])
        assert h.status()["runs"] == {"fringes": 2, "left": 2, "right": 1}
        assert h.status()["compiles"] > compiled
        assert_same_render(render(h, 0.5), whole(ctx, two_patterns(), 0.5))


@pytest.mark.parametrize("edits, why", [
    ([{"op": "add_instance", "instance": {"id": "ghost1", "module": "no_such_module"}}], "no_such_module"),
    ([{"op": "add_wire", "from": ["left", "phase"], "to": ["fringes", "beam_z"]}], "beam_z"),
    ([{"op": "add_wire", "from": ["left", "nowhere"], "to": ["fringes", "beam_b"]}], "nowhere"),
    ([{"op": "add_wire", "from": ["ghost", "phase"], "to": ["fringes", "beam_b"]}], "ghost"),
    ([{"op": "remove_instance", "id": "ghost"}], "ghost"),
    ([{"op": "remove_wire", "to": ["fringes", "beam_b"]}], "beam_b"),
    ([{"op": "add_instance", "instance": {"id": "left", "module": "pattern"}}], "left"),
    ([{"op": "add_instance", "instance": {"id": "Has Space", "module": "pattern"}}], "id"),
    # a good edit before a bad one in the same change: neither applies
    ([{"op": "add_instance", "instance": RIGHT},
      {"op": "add_wire", "from": ["right", "phase"], "to": ["fringes", "beam_z"]}], "beam_z"),
])
def test_an_edit_that_cant_apply_is_refused_and_the_running_patch_is_unchanged(ctx, edits, why):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        want = render(h, 0.25)
        patch, status = h.patch(), h.status()
        with pytest.raises(ManifestError, match=why):
            h.apply_edits(edits)
        assert h.patch() == patch
        assert h.status()["compiles"] == status["compiles"] and h.status()["runs"] == status["runs"]
        h.run_frame()
        assert_same_render(h.read_output("fringes"), want)


def test_saving_after_edits_writes_the_edited_patch(ctx, tmp_path):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        h.add_instance(RIGHT)
        h.add_wire(("right", "phase"), ("fringes", "beam_b"))
        h.save_patch(str(tmp_path / "edited.json"))
    with make_host(ctx) as h:
        h.open_patch(str(tmp_path / "edited.json"))
        assert {i["id"] for i in h.patch()["instances"]} == {"fringes", "left", "right"}
        assert_same_render(render(h, 0.5), whole(ctx, two_patterns(), 0.5))


def test_an_instance_added_without_an_id_is_named_after_its_module(ctx):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        assert h.add_instance({"module": "pattern"}) == "pattern1"
        assert h.add_instance({"module": "pattern"}) == "pattern2"
        assert {i["id"] for i in h.patch()["instances"]} == {"fringes", "left", "pattern1", "pattern2"}


def test_an_edit_leaves_the_instances_it_keeps_where_they_were(ctx):
    """A glide in progress carries on and a feedback loop keeps counting: nothing restarts."""
    with make_host(ctx) as h:
        h.load_patch({"format": 1, "instances": [{"id": "count1", "module": "accumulate"},
                                                 {"id": "flat1", "module": "flat", "glide": {"level": 1.0}}],
                      "wires": [{"from": ["count1", "sum"], "to": ["count1", "source"]}]})
        h.watch(["count1"])                                             # it runs every frame
        for t in (0.0, 0.1):
            render(h, t, "count1")
        h.apply_control_message("/lumensynth/flat1/level", [5.0])      # glides from 1 to 5 over 1 s
        h.set_time(0.6)
        h.run_frame()
        gliding = h.read_output("flat1")[0, 0, 0]
        h.add_instance({"id": "flat2", "module": "flat"})
        h.run_frame()
        assert h.read_output("count1")[0, 0, 0] == 4.0                  # frames 1, 2, 3, then 4
        assert h.read_output("flat1")[0, 0, 0] == pytest.approx(gliding)
        assert 1.0 < gliding < 5.0


def test_edits_arrive_as_single_control_messages(ctx):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        assert h.apply_control_message("/lumensynth/instance/add", ["pattern", "right"])
        assert h.apply_control_message("/lumensynth/wire/add", ["right", "phase", "fringes", "beam_b"])
        assert h.apply_control_message("/lumensynth/right/spacing", [0.04])
        assert h.apply_control_message("/lumensynth/right/angle", [12.0])
        h.set_time(5.0)                                                 # the angle's glide is over
        assert_same_render(render(h, 5.0), whole(ctx, two_patterns(), 5.0))
        assert h.apply_control_message("/lumensynth/instance/rename", ["right", "other"])
        assert h.apply_control_message("/lumensynth/wire/remove", ["fringes", "beam_b"])
        assert h.apply_control_message("/lumensynth/instance/remove", ["other"])
        assert_same_render(render(h, 5.0), whole(ctx, one_pattern(), 5.0))
        assert not h.apply_control_message("/lumensynth/instance/add", ["no_such_module"])
        assert not h.apply_control_message("/lumensynth/wire/add", ["left", "phase"])


def test_an_edit_from_another_thread_is_checked_at_once_and_lands_on_the_frame_after_next(ctx):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        answers = []

        def osc_thread():
            answers.append(h.apply_control_message("/lumensynth/instance/add", ["pattern", "right"]))
            answers.append(h.apply_control_message("/lumensynth/instance/add", ["no_such_module"]))

        t = threading.Thread(target=osc_thread)
        t.start()
        t.join()
        assert answers == [True, False]
        assert {i["id"] for i in h.patch()["instances"]} == {"fringes", "left"}     # not yet
        h.run_frame()                                       # its graph is built as this frame ends (#735)
        assert {i["id"] for i in h.patch()["instances"]} == {"fringes", "left"}
        h.run_frame()                                       # and lands as the next one starts
        assert {i["id"] for i in h.patch()["instances"]} == {"fringes", "left", "right"}


# --- Display names: what the page calls an instance; its id (its control addresses) stays

def names(h):
    return {i["id"]: i.get("name") for i in h.patch()["instances"]}


def test_renaming_gives_an_instance_a_display_name_its_addresses_keep_their_id(ctx):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        render(h, 0.0)
        compiles = h.status()["compiles"]
        h.apply_edits([{"op": "rename", "id": "left", "name": "Deck A"}])
        assert h.status()["compiles"] == compiles                      # a name compiles nothing
        assert names(h)["left"] == "Deck A"
        assert h.apply_control_message("/lumensynth/left/spacing", [0.2])     # still its id
        assert h.apply_control_message("/lumensynth/left/name", ["Main mix"])  # OSC names it too
        assert names(h)["left"] == "Main mix"
        saved = h.patch()
        h.apply_edits([{"op": "rename", "id": "left", "name": "  "}])
        assert names(h)["left"] == "left"                              # empty: the id
    with make_host(ctx) as reopened:
        reopened.load_patch(saved)
        assert names(reopened)["left"] == "Main mix"


@pytest.mark.parametrize("edit", [{"op": "rename", "id": "nope", "name": "X"},
                                  {"op": "rename", "id": "left", "name": 7}])
def test_a_rename_that_cant_apply_is_refused(ctx, edit):
    with make_host(ctx) as h:
        h.load_patch(one_pattern())
        with pytest.raises(ManifestError):
            h.apply_edits([edit])
        assert names(h)["left"] == "left"
