"""Reset (scoobiekw/MagicLumenSynth#652): /lumensynth/<instance>/<param>/reset and
/lumensynth/<instance or Group>/reset put parameters back to their values in the patch as last
opened or saved (not their module's defaults), as one step of Undo, gliding and waiting for a
quantize as a hand move does, and never touching a Matrix's crosspoints.

Time is the Host's own (set_time): the master clock runs on tap tempo's default 120 BPM, so beat b
falls at b / 2 seconds. The GL tests skip without an OpenGL 3.3 context."""
import copy
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth.feedback import OscFeedback  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")

LEFT = {"id": "left", "module": "pattern", "name": "Deck A",
        "params": {"pattern": "circles", "spacing": 0.05, "angle": 30.0, "follow_spin": True}}
RIGHT = {"id": "right", "module": "pattern", "name": "Deck B", "params": {"spacing": 0.04}}
FLATS = [{"id": f"flat{n}", "module": "flat", "name": f"Flat {n}", "params": {"level": n / 8}} for n in (1, 2, 3)]
PATCH = {"format": 5, "instances": [
    LEFT, RIGHT, *FLATS,
    {"id": "router1", "module": "router", "name": "Router", "params": {"program": 1, "preview": 2}},
    {"id": "matrix1", "module": "matrix", "name": "Matrix", "params": {"output1": 1, "output2": 2}},
    {"id": "fb", "module": "feedback", "name": "Loop"}],
    "wires": [{"from": [f"flat{n}", "picture"], "to": ["router1", f"input{n}"]} for n in (1, 2, 3)]
    + [{"from": [f"flat{n}", "picture"], "to": ["matrix1", f"input{n}"]} for n in (1, 2, 3)],
    "groups": [{"id": "group1", "name": "Side A", "members": ["left"],
                "controls": [{"id": "gap", "name": "Gap", "param": ["left", "spacing"]}]}]}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch(copy.deepcopy(PATCH))
        h.run_frame()
        yield h


def target(host, iid, pid):
    return host.graph.instances[iid].values.targets[pid]


def send(host, address, *args):
    return host.apply_control_message(address, list(args))


def test_a_parameters_reset_puts_back_its_value_in_the_patch_as_opened_not_its_default(host):
    assert send(host, "/lumensynth/left/spacing", 0.3)
    assert send(host, "/lumensynth/left/spacing/reset")
    assert target(host, "left", "spacing") == 0.05          # the patch's, not the module's 0.02
    assert send(host, "/lumensynth/left/pattern", "lines")
    assert send(host, "/lumensynth/left/follow_spin", 0)
    assert send(host, "/lumensynth/LEFT/Pattern/reset")     # any case, as every address
    assert target(host, "left", "pattern") == "circles"
    assert target(host, "left", "follow_spin") is False      # only the parameter named


def test_a_reset_goes_back_to_the_patch_as_last_saved(host, tmp_path):
    send(host, "/lumensynth/left/spacing", 0.2)
    host.save_patch(str(tmp_path / "show.lsp"))
    send(host, "/lumensynth/left/spacing", 0.4)
    send(host, "/lumensynth/left/spacing/reset")
    assert target(host, "left", "spacing") == 0.2
    assert host.saved_value("left", "spacing") == 0.2
    assert host.saved_patch() == host.patch()
    assert not host.unsaved()


def test_a_reset_glides_as_a_hand_move_does(host):
    send(host, "/lumensynth/left/spacing/glide", 2.0)
    send(host, "/lumensynth/left/spacing/now", 0.3)
    send(host, "/lumensynth/left/spacing/reset")
    host.set_time(host.time + 0.5)
    glide = host.graph.instances["left"].values.glides["spacing"].value
    assert target(host, "left", "spacing") == 0.05
    assert 0.05 < glide < 0.3                               # on its way, not there at once


def test_an_instances_reset_puts_back_every_parameter_and_is_one_undo_step(host):
    send(host, "/lumensynth/left/spacing", 0.3)
    send(host, "/lumensynth/left/angle", -90)
    send(host, "/lumensynth/left/pattern", "lines")
    assert send(host, "/lumensynth/left/reset")
    assert [target(host, "left", p) for p in ("spacing", "angle", "pattern")] == [0.05, 30.0, "circles"]
    assert host.history() == {"undo": "Reset Deck A", "redo": None}
    assert send(host, "/lumensynth/undo")                   # one step takes the whole reset back
    assert [target(host, "left", p) for p in ("spacing", "angle", "pattern")] == [0.3, -90.0, "lines"]
    assert host.history() == {"undo": None, "redo": "Reset Deck A"}
    assert send(host, "/lumensynth/redo")
    assert [target(host, "left", p) for p in ("spacing", "angle", "pattern")] == [0.05, 30.0, "circles"]


def test_a_parameters_reset_is_named_for_undo(host):
    send(host, "/lumensynth/right/spacing", 0.3)
    assert host.reset("right", "spacing") == 1
    assert host.history()["undo"] == "Reset Deck B Spacing"


def test_a_reset_that_changes_nothing_is_no_undo_step(host):
    assert send(host, "/lumensynth/left/reset")
    assert host.reset("left") == 0
    assert host.history() == {"undo": None, "redo": None}


def test_a_reset_and_the_graphs_steps_undo_in_turn(host):
    host.apply_edits([{"op": "rename", "id": "right", "name": "Deck Two"}])
    send(host, "/lumensynth/right/spacing", 0.3)
    host.reset("right")
    host.undo()                                             # the reset
    assert target(host, "right", "spacing") == 0.3
    assert host.graph.instances["right"].name == "Deck Two"
    host.undo()                                             # the rename
    assert host.graph.instances["right"].name == "Deck B"
    assert target(host, "right", "spacing") == 0.3          # a graph step leaves values alone
    with pytest.raises(ManifestError):
        host.undo()


def test_a_groups_reset_puts_back_its_members_and_its_controls_address_its_parameter(host):
    send(host, "/lumensynth/left/spacing", 0.3)
    send(host, "/lumensynth/left/angle", -90)
    send(host, "/lumensynth/right/spacing", 0.3)
    assert send(host, "/lumensynth/group1/gap/reset")       # the Control: its parameter alone
    assert (target(host, "left", "spacing"), target(host, "left", "angle")) == (0.05, -90.0)
    assert host.history()["undo"] == "Reset Deck A Spacing"
    assert send(host, "/lumensynth/group1/reset")
    assert target(host, "left", "angle") == 30.0
    assert target(host, "right", "spacing") == 0.3          # not a member
    assert host.history()["undo"] == "Reset Side A"


def test_a_quantized_parameter_waits_for_its_quantize_point(host):
    host.set_time(1.25 / 2)
    send(host, "/lumensynth/router1/program", 3)
    host.set_time(2.05 / 2)
    host.run_frame()
    assert target(host, "router1", "program") == 3
    host.set_time(2.25 / 2)
    assert send(host, "/lumensynth/router1/program/reset")
    host.run_frame()
    assert target(host, "router1", "program") == 3          # waiting for beat 3
    host.set_time(3.05 / 2)
    host.run_frame()
    assert target(host, "router1", "program") == 1


def test_a_reset_never_routes_a_matrixs_crosspoints(host):
    host.set_time(0.25)
    send(host, "/lumensynth/matrix1/output1", 3)
    host.set_time(1.05)
    host.run_frame()
    assert target(host, "matrix1", "output1") == 3
    send(host, "/lumensynth/matrix1/quantize", "immediate")
    assert send(host, "/lumensynth/matrix1/reset")
    host.run_frame()
    assert target(host, "matrix1", "output1") == 3          # left as routed
    assert target(host, "matrix1", "quantize") == "next_beat"    # its other parameters go back
    assert not send(host, "/lumensynth/matrix1/output1/reset")


def test_a_reset_never_lands_what_a_matrix_holds_for_take(host):
    send(host, "/lumensynth/matrix1/use_take", 1)
    send(host, "/lumensynth/matrix1/output1", 3)                # held for Take
    assert send(host, "/lumensynth/matrix1/reset")
    host.set_time(5.05)
    host.run_frame()
    assert target(host, "matrix1", "use_take") is True       # left on: turned off, it would land the hold
    assert target(host, "matrix1", "output1") == 1
    assert not send(host, "/lumensynth/matrix1/use_take/reset")


def test_a_parameter_called_reset_keeps_its_address(host):
    fired = []
    host.trigger_listeners.append(lambda iid, tid: fired.append((iid, tid)))
    assert send(host, "/lumensynth/fb/reset")               # Feedback's Trigger
    host.run_frame()
    assert fired == [("fb", "reset")]
    assert not send(host, "/lumensynth/fb/reset/reset")     # a Trigger has no value


def test_a_buttons_release_does_nothing(host):
    send(host, "/lumensynth/left/spacing", 0.3)
    assert send(host, "/lumensynth/left/spacing/reset", 0)
    assert target(host, "left", "spacing") == 0.3
    assert send(host, "/lumensynth/left/spacing/reset", 1)
    assert target(host, "left", "spacing") == 0.05


def test_an_instance_added_since_the_save_has_nothing_to_go_back_to(host):
    host.add_instance({"id": "late", "module": "pattern"})
    send(host, "/lumensynth/late/spacing", 0.3)
    assert not send(host, "/lumensynth/late/spacing/reset")
    assert not send(host, "/lumensynth/late/reset")
    assert target(host, "late", "spacing") == 0.3
    with pytest.raises(KeyError):
        host.saved_value("late", "spacing")
    assert not send(host, "/lumensynth/nobody/reset")
    assert not send(host, "/lumensynth/left/nothing/reset")


def test_a_parameter_following_the_stage_white_follows_it_again(ctx):
    with Host((4, 4), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES]) as h:
        h.load_patch({"format": 1, "instances": [{"id": "fringes", "module": "interference"}], "wires": []})
        values = h.graph.instances["fringes"].values
        send(h, "/lumensynth/fringes/temperature", 3000)
        assert "temperature" in values.overrides
        assert send(h, "/lumensynth/fringes/temperature/reset")
        assert "temperature" not in values.overrides        # following the Stage white again, as saved
        h.undo()
        assert "temperature" in values.overrides and values.targets["temperature"] == 3000


def test_feedback_echoes_a_batch_with_a_reset_to_the_controller_that_sent_it(host):
    fb = OscFeedback(host, port=0)
    try:
        with fb.incoming("10.0.0.5", ["/lumensynth/left/spacing/norm", "/lumensynth/left/spacing/reset"]):
            assert fb._incoming.value == ("10.0.0.5", set())     # nothing held back: the reset moved it
        with fb.incoming("10.0.0.5", ["/lumensynth/left/spacing/norm"]):
            assert fb._incoming.value == ("10.0.0.5", {"/lumensynth/left/spacing"})
    finally:
        fb.sock.close()
