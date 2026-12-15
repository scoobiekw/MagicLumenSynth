"""Compiled programs kept across node-graph edits (#509; docs/adr/0013): an edit compiles only the
programs that are new, each instance still draws with a program object of its own within its
graph, a program handed from one graph to the next never shows another instance's uniforms, and
one that no graph holds is released.

The GL tests skip without an OpenGL 3.3 context; CI runs them on Linux (Mesa llvmpipe)."""
import copy
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

moderngl = pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from lumensynth.programs import KEEP  # noqa: E402
from lumensynth.programs import Programs  # noqa: E402
from test_lumensynth_patches import assert_same_render  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
ISF = os.path.join(ROOT, "tests", "shaders", "isf")
W, H = 96, 64

VERTEX = """#version 330 core
void main() {
    gl_Position = vec4(vec2(gl_VertexID % 2, gl_VertexID / 2) * 4.0 - 1.0, 0.0, 1.0);
}
"""
GREY = """#version 330 core
uniform float level = 0.25;
out vec4 colour;
void main() { colour = vec4(level); }
"""
BROKEN = "#version 330 core\nout vec4 colour;\nvoid main() { colour = nothing; }\n"

LEFT = {"id": "left", "module": "pattern", "params": {"pattern": "circles", "spacing": 0.05, "spin": 10.0}}
RIGHT = {"id": "right", "module": "pattern", "params": {"spacing": 0.04, "angle": 12.0}}
FRINGES = {"id": "fringes", "module": "interference", "params": {"wavelength": 610.0}}
LEFT_TO_A = {"from": ["left", "phase"], "to": ["fringes", "beam_a"]}
RIGHT_TO_B = {"from": ["right", "phase"], "to": ["fringes", "beam_b"]}
OUT = {"id": "out", "module": "video_out", "params": {"sender": "programs test"}}
FRINGES_TO_OUT = {"from": ["fringes", "picture"], "to": ["out", "picture"]}


def patch(instances, wires):
    return {"format": 1, "instances": copy.deepcopy(list(instances)), "wires": copy.deepcopy(list(wires))}


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def compiled(monkeypatch):
    """The fragment shaders the GL context was asked to compile, in order (failures included)."""
    asked = []
    real = moderngl.Context.program

    def program(self, **source):
        asked.append(source.get("fragment_shader"))
        return real(self, **source)

    monkeypatch.setattr(moderngl.Context, "program", program)
    return asked


class Sender:
    """Stands in for a Spout or Syphon sender: takes frames, sends nothing."""

    def send(self, texture):
        pass

    def release(self):
        pass


def make_host(ctx):
    return Host((W, H), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], shader_dirs=[ISF],
                senders=lambda system, name: Sender())


def render(host, t, iid="fringes"):
    host.set_time(t)
    host.run_frame()
    return host.read_output(iid)


def whole(ctx, loaded, t, iid="fringes"):
    """`loaded` as a host of its own renders it at `t`."""
    with make_host(ctx) as h:
        h.load_patch(loaded)
        return render(h, t, iid)


# ---------------------------------------------------------------------------- the kept programs
def test_one_holder_gets_a_program_of_its_own_each_time_and_another_holder_the_same_ones(ctx, compiled):
    programs, first, second = Programs(ctx), object(), object()
    a = programs.take(first, vertex_shader=VERTEX, fragment_shader=GREY)
    b = programs.take(first, vertex_shader=VERTEX, fragment_shader=GREY)
    assert a is not b and len(compiled) == 2 and programs.compiled == 2
    assert {id(programs.take(second, vertex_shader=VERTEX, fragment_shader=GREY)) for _ in range(2)} == {id(a), id(b)}
    assert len(compiled) == 2 and len(programs) == 2            # handed on, not compiled
    for program in (a, b):
        programs.give_back(first, program)
        programs.give_back(second, program)
    programs.release()
    assert len(programs) == 0


def test_a_program_no_holder_has_is_spare_for_a_few_edits_then_released(ctx, compiled):
    programs, first, second = Programs(ctx), object(), object()
    a = programs.take(first, vertex_shader=VERTEX, fragment_shader=GREY)
    assert programs.take(second, vertex_shader=VERTEX, fragment_shader=GREY) is a
    programs.give_back(first, a)
    for _ in range(KEEP + 1):
        programs.age()
    assert len(programs) == 1 and a["level"].value == 0.25      # second's: never spare
    programs.give_back(second, a)
    for _ in range(KEEP - 1):
        programs.age()
    assert programs.take(first, vertex_shader=VERTEX, fragment_shader=GREY) is a    # the spare, not compiled
    programs.give_back(first, a)
    for _ in range(KEEP - 1):
        programs.age()
    assert len(programs) == 1                                   # taken since: its count began again
    programs.age()
    assert len(programs) == 0
    assert isinstance(a.mglo, moderngl.InvalidObject)           # released
    programs.take(first, vertex_shader=VERTEX, fragment_shader=GREY)
    assert len(compiled) == 2                                   # compiled again


def test_a_holder_that_drops_its_programs_leaves_them_spare(ctx):
    programs, first, second = Programs(ctx), object(), object()
    a = programs.take(first, vertex_shader=VERTEX, fragment_shader=GREY)
    b = programs.take(first, vertex_shader=VERTEX, fragment_shader=GREY)
    assert programs.take(second, vertex_shader=VERTEX, fragment_shader=GREY) is a
    programs.drop(first)
    programs.give_back(first, b)                                # it has none now: nothing happens
    assert programs
    programs.release()
    assert len(programs) == 1 and a["level"].value == 0.25      # second's still
    assert isinstance(b.mglo, moderngl.InvalidObject)


def test_release_releases_the_spares_and_leaves_what_a_holder_has(ctx):
    programs, holder = Programs(ctx), object()
    a = programs.take(holder, vertex_shader=VERTEX, fragment_shader=GREY)
    b = programs.take(holder, vertex_shader=VERTEX, fragment_shader=GREY)
    programs.give_back(holder, b)
    programs.release()
    assert len(programs) == 1 and a["level"].value == 0.25
    assert isinstance(b.mglo, moderngl.InvalidObject)


def test_programs_differing_in_any_source_are_different_programs(ctx, compiled):
    programs, holder = Programs(ctx), object()
    a = programs.take(holder, vertex_shader=VERTEX, fragment_shader=GREY)
    b = programs.take(holder, vertex_shader=VERTEX + "// another\n", fragment_shader=GREY)
    other = object()
    assert programs.take(other, vertex_shader=VERTEX + "// another\n", fragment_shader=GREY) is b
    assert programs.take(other, vertex_shader=VERTEX, fragment_shader=GREY) is a
    assert len(compiled) == 2


def test_a_shader_that_doesnt_compile_reports_its_error_every_time_and_is_never_kept(ctx, compiled):
    programs, holder = Programs(ctx), object()
    for _ in range(2):
        with pytest.raises(moderngl.Error, match="nothing"):
            programs.take(holder, vertex_shader=VERTEX, fragment_shader=BROKEN)
    assert len(compiled) == 2 and len(programs) == 0 and programs.compiled == 0


def test_a_program_taken_over_from_another_user_goes_back_to_its_defaults(ctx):
    programs, first, second = Programs(ctx), object(), object()
    a = programs.take(first, vertex_shader=VERTEX, fragment_shader=GREY)
    mine, yours = {}, {}
    assert programs.claim(a, mine)                              # fresh: as compiled
    a["level"].value = 0.75
    assert programs.claim(a, mine)                              # still as `mine` left it
    assert programs.take(second, vertex_shader=VERTEX, fragment_shader=GREY) is a
    assert a["level"].value == 0.25                             # handed on as compiled
    assert not programs.claim(a, mine)                          # so its values are gone from it
    a["level"].value = 0.75
    assert not programs.claim(a, yours)                         # another's values are in it
    programs.reset(a)
    assert a["level"].value == 0.25
    assert not programs.claim(a, mine)


# ---------------------------------------------------------------------------- through the host
def test_adding_a_module_to_a_playing_patch_compiles_only_its_program(ctx, compiled):
    with make_host(ctx) as h:
        h.load_patch(patch([FRINGES, LEFT, OUT], [LEFT_TO_A, FRINGES_TO_OUT]))
        render(h, 0.0)
        del compiled[:]
        before = h.status()["compiles"]
        h.add_instance(RIGHT)
        assert len(compiled) == 1 and "spacing" in compiled[0]          # the new Pattern's, nothing else
        assert h.status()["compiles"] == before + 1
        assert_same_render(render(h, 0.5), whole(ctx, patch([FRINGES, LEFT, OUT, RIGHT], [LEFT_TO_A, FRINGES_TO_OUT]), 0.5))


def test_an_edit_compiles_none_of_the_programs_the_services_drew_with(ctx, compiled):
    """A Mapping's and a Key's passes, an imported shader's, an Output's encode pass, a history's
    writer: all from the kept programs, as the instances' own passes."""
    instances = [LEFT, FRINGES, OUT,
                 {"id": "map1", "module": "mapping", "params": {"sender": "programs map"}},
                 {"id": "key1", "module": "key"}, {"id": "paper", "module": "isf_graph_paper"},
                 {"id": "delay1", "module": "delay"}]
    wires = [LEFT_TO_A, FRINGES_TO_OUT, {"from": ["fringes", "picture"], "to": ["map1", "picture1"]},
             {"from": ["paper", "picture"], "to": ["key1", "picture"]},
             {"from": ["key1", "picture"], "to": ["delay1", "picture"]}]
    with make_host(ctx) as h:
        h.load_patch(patch(instances, wires))
        assert h.status()["errors"] == {}
        render(h, 0.0)
        render(h, 0.1)
        want = {i: h.read_output(i) for i in ("map1", "delay1")}
        loaded = len(compiled)
        assert loaded > len(instances)          # the services compiled theirs
        del compiled[:]
        before = h.status()["compiles"]
        h.add_instance(RIGHT)
        h.remove_instance("right")
        assert len(compiled) == 1 and "spacing" in compiled[0]
        assert h.status()["compiles"] == before + 1
        h.run_frame()                           # the same time again: the same pictures
        for iid, picture in want.items():
            if iid != "delay1":                 # (a Delay's picture depends on the frames before)
                assert_same_render(h.read_output(iid), picture)
        assert h.status()["errors"] == {}
    assert len(h.programs) == 0


def test_rewiring_compiles_only_a_pass_for_outputs_not_drawn_before_and_removing_nothing(ctx, compiled):
    with make_host(ctx) as h:
        h.load_patch(patch([FRINGES, LEFT, RIGHT], [LEFT_TO_A]))
        render(h, 0.0)
        del compiled[:]
        h.add_wire(("right", "phase"), ("fringes", "beam_b"))
        assert len(compiled) == 1 and "spacing" in compiled[0]      # right's pass, now drawing its phase too
        h.remove_wire(("fringes", "beam_a"))    # left's pass without its phase: the one right's was
        h.add_wire(("left", "phase"), ("fringes", "beam_a"))
        h.remove_instance("right")
        h.apply_edits([{"op": "undo"}])
        assert len(compiled) == 1
        want = patch([FRINGES, LEFT, RIGHT], [LEFT_TO_A, RIGHT_TO_B])
        assert_same_render(render(h, 0.5), whole(ctx, want, 0.5))


def test_two_instances_of_one_module_draw_with_their_own_parameters_after_edits(ctx):
    want_left = whole(ctx, patch([LEFT], []), 0.5, "left")
    want_right = whole(ctx, patch([RIGHT], []), 0.5, "right")
    assert abs(want_left - want_right).max() > 0.1                      # they do differ
    with make_host(ctx) as h:
        h.load_patch(patch([LEFT], []))
        render(h, 0.0, "left")
        h.add_instance(RIGHT)                   # the second Pattern, while the first plays
        h.add_instance(FRINGES)                 # and an edit that hands both programs on
        h.set_time(0.5)
        h.run_frame()
        assert_same_render(h.read_output("left"), want_left)
        assert_same_render(h.read_output("right"), want_right)
        left, right = (h.graph.instances[i].program for i in ("left", "right"))
        assert left is not right                # a program object each (docs/adr/0013)


def test_removing_the_last_instance_of_a_module_releases_its_program(ctx, compiled):
    with make_host(ctx) as h:
        h.load_patch(patch([FRINGES, LEFT, RIGHT], [LEFT_TO_A]))
        render(h, 0.0)
        fringes, left, right = (h.graph.instances[i].program for i in ("fringes", "left", "right"))
        h.remove_instance("fringes")            # the only Interference: its program is spare from now
        for n in range(KEEP - 1):               # the edit that removed it was the first of the KEEP
            assert not isinstance(fringes.mglo, moderngl.InvalidObject)     # kept, in case it comes back
            h.apply_edits([{"op": "remove_instance", "id": "right"}] if n % 2 == 0
                          else [{"op": "add_instance", "instance": RIGHT}])
        assert isinstance(fringes.mglo, moderngl.InvalidObject)         # released
        assert h.graph.instances["left"].program in (left, right)       # what is drawn with never is
        assert not isinstance(h.graph.instances["left"].program.mglo, moderngl.InvalidObject)
        del compiled[:]
        h.add_instance(FRINGES)                 # back: compiled again
        assert len(compiled) == 1
    assert len(h.programs) == 0                 # a host released keeps none


def test_a_graph_given_up_after_its_warm_up_leaves_the_running_one_its_uniforms(ctx):
    """An edit's graph draws with the running graph's program objects in its warm-up; if it is
    then given up (its warm-up failed), the running graph's next frame is as if it never was."""
    with make_host(ctx) as h:
        h.load_patch(patch([LEFT], []))
        want = whole(ctx, patch([LEFT], []), 0.5, "left")
        render(h, 0.0, "left")
        assert h.graph.instances["left"].program["spacing"].value == pytest.approx(0.05)
        other = copy.deepcopy(LEFT)
        other["params"].update(spacing=0.2, pattern="lines")
        tried = h._new_graph(h.size, h._instances(patch([other], [])))
        try:
            assert tried.instances["left"].program is h.graph.instances["left"].program
            assert tried.instances["left"].program["spacing"].value == 0.0      # as a new program's
            tried.warm_up(3.0)
        finally:
            tried.release()
        assert_same_render(render(h, 0.5, "left"), want)


def test_a_module_that_doesnt_compile_says_so_in_each_graph_built_with_it(ctx, compiled):
    broken = {"id": "bad", "module": "broken"}
    with make_host(ctx) as h:
        h.load_patch(patch([LEFT, broken], []))
        assert "didn't compile" in h.status()["errors"]["bad"]
        del compiled[:]
        h.add_instance(FRINGES)
        assert "didn't compile" in h.status()["errors"]["bad"]          # asked again, said again
        assert len(compiled) == 2               # the Interference's, and the broken one tried again
