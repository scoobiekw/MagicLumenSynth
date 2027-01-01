"""The pane layout (MagicLumenSynth, #76): the page's panes (the clock, the Group library,
the parameters, the node graph and one per Viewer) tiled with shared gutters, in the host's window or in other
windows, saved in the patch.

Through the headless Host: layout() is the patch's layout (a default one for a patch without
one), edit_layout() rearranges it as the page asks, and patch() saves it, so a patch reopens with
the panes where they were left."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import layout  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx):
    return Host((8, 6), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES])


# a patch from before layouts (format 2): two Viewers on a flat picture
OLD = {"format": 2,
       "instances": [{"id": "flat1", "module": "flat"},
                     {"id": "viewer1", "module": "viewer"},
                     {"id": "viewer2", "module": "viewer", "params": {"follows": "last_preview"}}],
       "wires": [{"from": ["flat1", "picture"], "to": ["viewer1", "picture"]}]}
FIXED = ["clock", "groups", "parameters", "graph"]


def panes(node):
    """The panes in a layout node, in reading order (left to right, top to bottom)."""
    if node is None:
        return []
    if "pane" in node:
        return [node["pane"]]
    if "tabs" in node:
        return list(node["tabs"])
    return [p for child in node["children"] for p in panes(child)]


def windows(layout):
    """{window id: [its panes]}."""
    return {w["id"]: panes(w["root"]) for w in layout["windows"]}


def node_at(layout, window, path):
    node = next(w["root"] for w in layout["windows"] if w["id"] == window)
    for i in path:
        node = node["children"][i]
    return node


def where(node, pane, path=()):
    """The path to a pane's node (a tab group's, for a pane in one)."""
    if "pane" in node or "tabs" in node:
        return list(path) if pane in panes(node) else None
    for i, child in enumerate(node["children"]):
        found = where(child, pane, path + (i,))
        if found is not None:
            return found
    return None


def test_a_patch_from_before_layouts_opens_with_every_pane_in_the_main_window(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        found = windows(host.layout())
    assert list(found) == ["main"]
    assert sorted(found["main"]) == sorted(FIXED + ["viewer:viewer1", "viewer:viewer2"])


def test_panes_rearranged_and_moved_to_a_second_window_reopen_where_they_were_left(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "move", "pane": "viewer:viewer2", "to": "graph", "side": "top"})
        host.edit_layout({"op": "window", "pane": "viewer:viewer1", "window": None})
        host.edit_layout({"op": "resize", "window": "main", "path": [], "sizes": [3, 1]})
        host.edit_layout({"op": "bounds", "window": "window2", "bounds": [1920, 0, 1280, 720]})
        arranged = host.layout()
        saved = host.patch()
    assert windows(arranged) == {"main": ["viewer:viewer2", "graph", "parameters", "clock", "groups"],
                                 "window2": ["viewer:viewer1"]}
    main = arranged["windows"][0]["root"]
    assert main["split"] == "row" and main["sizes"] == [0.75, 0.25]
    above = node_at(arranged, "main", where(main, "graph")[:-1])
    assert above["split"] == "column" and panes(above) == ["viewer:viewer2", "graph"]
    assert arranged["windows"][1]["bounds"] == [1920, 0, 1280, 720]
    assert saved["format"] >= 3 and saved["layout"] == arranged
    with make_host(ctx) as reopened:
        reopened.load_patch(saved)
        assert reopened.layout() == arranged


def test_closing_a_window_brings_its_panes_back_to_the_main_window(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "clock", "window": None})
        host.edit_layout({"op": "window", "pane": "groups", "window": "window2"})
        assert windows(host.layout())["window2"] == ["clock", "groups"]
        host.edit_layout({"op": "close_window", "window": "window2"})
        found = windows(host.layout())
    assert list(found) == ["main"]
    assert sorted(found["main"]) == sorted(FIXED + ["viewer:viewer1", "viewer:viewer2"])


def test_a_window_whose_last_pane_moves_away_closes(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "clock", "window": None})
        host.edit_layout({"op": "move", "pane": "clock", "to": "groups", "side": "top"})
        assert list(windows(host.layout())) == ["main"]


def test_a_removed_viewer_leaves_the_layout_and_an_added_one_joins_the_other_viewers(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "viewer:viewer1", "window": None})
        host.remove_instance("viewer1")
        assert windows(host.layout()) == {"main": ["viewer:viewer2", "graph", "parameters", "clock", "groups"]}
        host.add_instance({"id": "viewer3", "module": "viewer"})
        assert windows(host.layout()) == {"main": ["viewer:viewer2", "viewer:viewer3", "graph", "parameters",
                                                   "clock", "groups"]}


def test_a_renamed_viewer_keeps_its_place(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "viewer:viewer1", "window": None})
        host.rename_instance("viewer1", "camera")
        assert windows(host.layout())["window2"] == ["viewer:camera"]


@pytest.mark.parametrize("op", [
    {"op": "move", "pane": "nope", "to": "clock", "side": "left"},
    {"op": "move", "pane": "clock", "to": "groups", "side": "under"},
    {"op": "window", "pane": "clock", "window": "window9"},
    {"op": "close_window", "window": "main"},
    {"op": "resize", "window": "main", "path": [7], "sizes": [1, 1]},
    {"op": "resize", "window": "main", "path": [], "sizes": [1, -1, 1]},
    {"op": "bounds", "window": "main", "bounds": [0, 0, 100, 100]},
    {"op": "explode"},
])
def test_a_layout_change_that_cant_apply_changes_nothing(ctx, op):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        before = host.layout()
        with pytest.raises(ValueError):
            host.edit_layout(op)
        assert host.layout() == before


def test_reset_brings_back_the_default_layout(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        default = host.layout()
        host.edit_layout({"op": "window", "pane": "parameters", "window": None})
        host.edit_layout({"op": "reset"})
        assert host.layout() == default


def test_the_node_graph_sits_beside_the_parameters_and_joins_a_layout_saved_before_it(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        bottom = host.layout()["windows"][0]["root"]["children"][-1]["children"][0]
        assert bottom["split"] == "row" and panes(bottom) == ["graph", "parameters"]
        before = {"windows": [{"id": "main", "root": {"split": "column", "sizes": [0.5, 0.5], "children": [
            {"pane": "groups"}, {"pane": "parameters"}]}}, {"id": "window2", "root": {"pane": "clock"}}]}
        host.load_patch({**OLD, "format": 3, "layout": before})
        found = windows(host.layout())
    assert found["main"][:2] == ["groups", "parameters"] and "graph" in found["main"]
    assert found["window2"] == ["clock"]


def test_a_layout_saved_with_the_main_view_opens_without_it(ctx):
    # the main view pane is gone (Viewers show pictures now): a layout naming it still opens
    saved = {"windows": [{"id": "main", "root": {"split": "row", "sizes": [0.7, 0.3], "children": [
        {"pane": "view"}, {"split": "column", "sizes": [0.5, 0.5], "children": [{"pane": "clock"}, {"pane": "groups"}]}]}},
        {"id": "window2", "root": {"pane": "view"}}]}
    with make_host(ctx) as host:
        host.load_patch({**OLD, "format": 3, "layout": saved})
        found = windows(host.layout())
    assert list(found) == ["main"]                      # window2 had only the main view: it closes
    assert sorted(found["main"]) == sorted(FIXED + ["viewer:viewer1", "viewer:viewer2"])
    assert found["main"][:2] == ["clock", "groups"]


# --- Tabs (#panes-tabs): a pane dropped on the middle of another joins it in a tab group

def test_a_pane_dropped_on_another_makes_a_tab_group_that_reopens_with_its_active_tab(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "tab", "pane": "groups", "to": "parameters"})
        host.edit_layout({"op": "tab", "pane": "clock", "to": "parameters"})
        arranged = host.layout()
        saved = host.patch()
    group = node_at(arranged, "main", where(arranged["windows"][0]["root"], "parameters"))
    assert group == {"tabs": ["parameters", "groups", "clock"], "active": "clock"}   # the one dropped shows
    assert sorted(windows(arranged)["main"]) == sorted(FIXED + ["viewer:viewer1", "viewer:viewer2"])
    with make_host(ctx) as reopened:
        reopened.load_patch(saved)
        assert reopened.layout() == arranged


def test_a_tab_activates_and_one_dragged_out_splits_or_joins_another_group(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "tab", "pane": "groups", "to": "parameters"})
        host.edit_layout({"op": "tab", "pane": "clock", "to": "parameters"})
        host.edit_layout({"op": "activate", "pane": "parameters"})
        root = host.layout()["windows"][0]["root"]
        assert node_at(host.layout(), "main", where(root, "clock"))["active"] == "parameters"
        host.edit_layout({"op": "move", "pane": "clock", "to": "graph", "side": "left"})    # dragged out onto an edge
        layout = host.layout()
        root = layout["windows"][0]["root"]
        assert node_at(layout, "main", where(root, "groups")) == {"tabs": ["parameters", "groups"], "active": "parameters"}
        beside = node_at(layout, "main", where(root, "clock")[:-1])
        assert beside["split"] == "row" and panes(beside)[:2] == ["clock", "graph"]
        host.edit_layout({"op": "tab", "pane": "groups", "to": "graph"})                     # onto another pane
        layout = host.layout()
        root = layout["windows"][0]["root"]
        assert {"pane": "parameters"} in [node_at(layout, "main", where(root, "parameters"))]  # a group of one: a plain pane
        assert node_at(layout, "main", where(root, "graph")) == {"tabs": ["graph", "groups"], "active": "groups"}
        host.edit_layout({"op": "untab", "pane": "groups"})                                  # out of the group, beside it
        layout = host.layout()
        root = layout["windows"][0]["root"]
        assert node_at(layout, "main", where(root, "graph")) == {"pane": "graph"}
        assert node_at(layout, "main", where(root, "groups")) == {"pane": "groups"}


def test_tabs_work_in_a_pane_window(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "viewer:viewer1", "window": None})
        host.edit_layout({"op": "tab", "pane": "viewer:viewer2", "to": "viewer:viewer1"})
        layout = host.layout()
    assert layout["windows"][1]["root"] == {"tabs": ["viewer:viewer1", "viewer:viewer2"], "active": "viewer:viewer2"}


# --- Hiding: a pane or a pane window hidden, and shown again where it was

def shown(layout):
    return sorted(p for ps in windows(layout).values() for p in ps)


def test_a_hidden_pane_leaves_the_layout_and_comes_back_where_it_was_after_reopening(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        before = host.layout()
        host.edit_layout({"op": "hide", "pane": "clock"})
        hidden = host.layout()
        saved = host.patch()
    assert "clock" not in shown(hidden) and [h["pane"] for h in hidden["hidden"]] == ["dmx", "audio", "shaders", "monitor", "now_playing", "cues", "clock"]
    with make_host(ctx) as reopened:
        reopened.load_patch(saved)
        assert reopened.layout() == hidden              # still hidden: not joined to the main window
        reopened.edit_layout({"op": "show", "pane": "clock"})
        back = reopened.layout()
    assert windows(back) == windows(before) and [h["pane"] for h in back["hidden"]] == ["dmx", "audio", "shaders", "monitor", "now_playing", "cues"]  # they start hidden
    clock = node_at(back, "main", where(back["windows"][0]["root"], "clock")[:-1])
    assert panes(clock) == ["clock", "groups"]           # beside the Group library again, above it


def test_a_hidden_tab_leaves_its_group_and_comes_back_to_it(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "tab", "pane": "groups", "to": "parameters"})
        host.edit_layout({"op": "hide", "pane": "groups"})
        layout = host.layout()
        assert node_at(layout, "main", where(layout["windows"][0]["root"], "parameters")) == {"pane": "parameters"}
        host.edit_layout({"op": "show", "pane": "groups"})
        layout = host.layout()
    assert node_at(layout, "main", where(layout["windows"][0]["root"], "groups")) == {
        "tabs": ["parameters", "groups"], "active": "groups"}


def test_a_hidden_pane_window_closes_and_its_panes_come_back_to_it(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "viewer:viewer1", "window": None})
        host.edit_layout({"op": "window", "pane": "viewer:viewer2", "window": "window2"})
        host.edit_layout({"op": "bounds", "window": "window2", "bounds": [1920, 0, 1280, 720]})
        before = host.layout()["windows"][1]
        host.edit_layout({"op": "hide_window", "window": "window2"})
        hidden = host.layout()
        assert list(windows(hidden)) == ["main"]
        assert sorted(h["pane"] for h in hidden["hidden"]) == ["audio", "cues", "dmx", "monitor", "now_playing", "shaders", "viewer:viewer1", "viewer:viewer2"]
        host.edit_layout({"op": "show_window", "window": "window2"})
        assert host.layout()["windows"][1] == before    # the same panes, split the same way, where it was
        host.edit_layout({"op": "hide_window", "window": "window2"})
        host.edit_layout({"op": "show", "pane": "viewer:viewer2"})       # one of them: the window reopens with it
        assert windows(host.layout())["window2"] == ["viewer:viewer2"]


def test_a_hidden_pane_whose_window_was_closed_comes_back_to_the_main_window(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "clock", "window": None})
        host.edit_layout({"op": "window", "pane": "groups", "window": "window2"})
        host.edit_layout({"op": "hide", "pane": "groups"})
        host.edit_layout({"op": "close_window", "window": "window2"})
        host.edit_layout({"op": "show", "pane": "groups"})
        found = windows(host.layout())
    assert list(found) == ["main"] and "groups" in found["main"]


def test_a_removed_viewer_that_was_hidden_is_forgotten(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "hide", "pane": "viewer:viewer1"})
        host.remove_instance("viewer1")
        assert [h["pane"] for h in host.layout()["hidden"]] == ["dmx", "audio", "shaders", "monitor", "now_playing", "cues"]     # only those hidden from the start


@pytest.mark.parametrize("op", [
    {"op": "hide", "pane": "nope"},
    {"op": "show", "pane": "nope"},
    {"op": "hide_window", "window": "main"},
    {"op": "show_window", "window": "window7"},
    {"op": "tab", "pane": "clock", "to": "nope"},
    {"op": "activate", "pane": "nope"},
])
def test_a_hide_or_tab_change_that_cant_apply_changes_nothing(ctx, op):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        before = host.layout()
        with pytest.raises(ValueError):
            host.edit_layout(op)
        assert host.layout() == before


# --- The Matrix pane ("matrix"): one pane, following the selected Matrix, docked in the main window
# or popped out to a window of its own, kept in the patch's layout.
MATRIX = {"format": 3,
          "instances": [{"id": "matrix1", "module": "matrix"}, {"id": "flat1", "module": "flat"},
                        {"id": "viewer1", "module": "viewer"}],
          "wires": [{"from": ["flat1", "picture"], "to": ["matrix1", "input1"]},
                    {"from": ["matrix1", "output1"], "to": ["viewer1", "picture"]}]}


def all_nodes(node):
    yield node
    for c in node.get("children", []):
        yield from all_nodes(c)


def test_the_matrix_pane_joins_below_the_parameters_with_a_matrix_and_leaves_without_one(ctx):
    with make_host(ctx) as host:
        host.load_patch({"format": 1, "instances": [{"id": "flat1", "module": "flat"}], "wires": []})
        assert "matrix" not in str(host.layout())
        host.add_instance({"id": "matrix1", "module": "matrix"})
        layout = host.layout()
        column = next(n for n in all_nodes(layout["windows"][0]["root"]) if n.get("split") == "column"
                      and {"pane": "parameters"} in n["children"])
        i = column["children"].index({"pane": "parameters"})
        assert column["children"][i + 1] == {"pane": "matrix"}      # below the Parameters
        host.add_instance({"id": "matrix2", "module": "matrix"})
        assert str(host.layout()).count("'matrix'") == 1            # one pane, whichever Matrices
        host.remove_instance("matrix1")
        assert "'matrix'" in str(host.layout())
        host.remove_instance("matrix2")
        assert "matrix" not in str(host.layout())                    # the last one gone: so is its pane


def test_the_matrix_pane_pops_out_and_reopens_where_it_was_at_its_size(ctx):
    with make_host(ctx) as h:
        h.load_patch(MATRIX)
        h.edit_layout({"op": "window", "pane": "matrix", "window": None})          # Pop out
        h.edit_layout({"op": "bounds", "window": "window2", "bounds": [1940, 40, 1600, 900]})
        popped = h.layout()
        saved = h.patch()
    assert windows(popped)["window2"] == ["matrix"] and "matrix" not in windows(popped)["main"]
    assert popped["windows"][1]["bounds"] == [1940, 40, 1600, 900]
    with make_host(ctx) as h:
        h.load_patch(saved)
        assert h.layout() == popped                              # its own window, where it was, its size
        h.edit_layout({"op": "move", "pane": "matrix", "to": "parameters", "side": "bottom"})    # Dock
        docked = h.layout()
        assert list(windows(docked)) == ["main"] and "matrix" in windows(docked)["main"]
        column = next(n for n in all_nodes(docked["windows"][0]["root"]) if {"pane": "matrix"} in n.get("children", []))
        i = column["children"].index({"pane": "matrix"})
        h.edit_layout({"op": "resize", "window": "main", "path": [], "sizes": [1, 3]})
        h.edit_layout({"op": "hide", "pane": "matrix"})
        h.edit_layout({"op": "show", "pane": "matrix"})
        again = h.layout()
    assert column["split"] == "column" and column["children"][i - 1] == {"pane": "parameters"}
    back = next(n for n in all_nodes(again["windows"][0]["root"]) if {"pane": "matrix"} in n.get("children", []))
    assert back["split"] == "column" and back["children"][back["children"].index({"pane": "matrix"}) - 1] == {"pane": "parameters"}
    assert again["windows"][0]["root"]["sizes"] == [0.25, 0.75]  # hiding it kept the window's shares


# Reset layout and a fresh start agree (MagicLumenSynth#409): both are layout.default()
def test_reset_gives_the_layout_a_fresh_start_with_the_rig_opens_with(ctx):
    with make_host(ctx) as host:
        host.load_patch(rig.starter())
        fresh = host.layout()
        host.edit_layout({"op": "move", "pane": "clock", "to": "graph", "side": "left"})
        host.edit_layout({"op": "window", "pane": "parameters", "window": None})
        host.edit_layout({"op": "reset"})
        assert host.layout() == fresh
    viewers = ["viewer:" + v[0] for v in rig.VIEWERS]
    assert fresh == layout.default(layout.panes_for([v.split(":")[1] for v in viewers]))
    assert windows(fresh)["main"] == viewers + ["graph", "parameters", "clock", "groups"]


def test_the_starter_rig_saves_the_default_layout():
    patch = rig.starter()
    assert patch["layout"] == layout.default(layout.panes_for([v[0] for v in rig.VIEWERS]))


@pytest.mark.parametrize("starter", [True, False], ids=["rig", "no-viewers"])
def test_a_new_mapping_pane_opens_at_its_minimum_width_and_leaves_the_parameters_theirs(ctx, starter):
    with make_host(ctx) as host:
        host.load_patch(rig.starter() if starter else {"format": 1, "instances": [{"id": "flat1", "module": "flat"}],
                                                        "wires": []})
        host.add_instance({"module": "mapping"})
        found = host.layout()
    assert_beside_the_parameters_and_wide_enough(found)


def assert_beside_the_parameters_and_wide_enough(found):
    width = layout.widths(found["windows"][0]["root"], layout.WINDOW_WIDTH)
    assert width["mapping"] >= layout.MIN_WIDTH["mapping"]
    assert width["parameters"] >= layout.MIN_WIDTH["parameters"]
    assert all(w >= layout.min_width(p) - 1e-6 for p, w in width.items()), width        # nothing squeezed
    row = next(n for n in all_nodes(found["windows"][0]["root"]) if {"pane": "mapping"} in n.get("children", []))
    i = row["children"].index({"pane": "mapping"})
    assert row["split"] == "row" and row["children"][i - 1] == {"pane": "parameters"}     # still beside them


def test_a_new_mapping_pane_beside_parameters_stacked_over_a_matrix_takes_its_room_from_the_graph():
    viewers = [v[0] for v in rig.VIEWERS]
    with_matrix = layout.normalize(rig.LAYOUT, layout.panes_for(viewers, matrix=True))
    column = next(n for n in all_nodes(with_matrix["windows"][0]["root"]) if {"pane": "matrix"} in n.get("children", []))
    assert column["split"] == "column" and column["children"][0] == {"pane": "parameters"}
    found = layout.normalize(with_matrix, layout.panes_for(viewers, mapping=True, matrix=True))
    assert_beside_the_parameters_and_wide_enough(found)
    column = next(n for n in all_nodes(found["windows"][0]["root"]) if {"pane": "matrix"} in n.get("children", []))
    assert column["split"] == "column"                                   # the Matrix still below them


def test_a_hidden_mapping_pane_shown_again_keeps_its_minimum_width(ctx):
    with make_host(ctx) as host:
        host.load_patch(rig.starter())
        host.add_instance({"module": "mapping"})
        host.edit_layout({"op": "hide", "pane": "mapping"})
        host.edit_layout({"op": "show", "pane": "mapping"})
        found = host.layout()
    assert_beside_the_parameters_and_wide_enough(found)


def test_a_mapping_pane_with_no_room_beside_the_parameters_opens_as_their_tab():
    narrow = layout.normalize(rig.LAYOUT, layout.panes_for([]))
    narrow = layout.apply(narrow, {"op": "window", "pane": "parameters", "window": None}, layout.panes_for([]))
    narrow = layout.apply(narrow, {"op": "bounds", "window": "window2", "bounds": [0, 0, 500, 700]}, layout.panes_for([]))
    found = layout.normalize(narrow, layout.panes_for([], mapping=True))
    assert found["windows"][1]["root"] == {"tabs": ["parameters", "mapping"], "active": "mapping"}
    assert found["windows"][0] == narrow["windows"][0]                  # the main window as it was


# The Outputs window (#974): only in a patch with a Viewport Out, one pane whichever there are. It took
# the Canvas view's place ("canvas"), so a layout saved with that one, or with both, has it once
OUTPUTS = {"pane": "mapping"}


def test_a_patch_gains_the_outputs_window_with_its_first_viewport_out_and_loses_it_with_the_last(ctx):
    with make_host(ctx) as host:
        host.load_patch({"format": 1, "instances": [{"id": "flat1", "module": "flat"}], "wires": []})
        assert "mapping" not in str(host.layout())
        host.add_instance({"id": "map1", "module": "mapping"})
        assert OUTPUTS in list(all_nodes(host.layout()["windows"][0]["root"]))
        host.add_instance({"id": "map2", "module": "mapping"})
        assert str(host.layout()).count("'mapping'") == 1 and "canvas" not in str(host.layout())
        host.remove_instance("map1")
        assert "'mapping'" in str(host.layout())
        host.remove_instance("map2")
        assert "mapping" not in str(host.layout())


def row_of(*nodes):
    return {"split": "row", "children": list(nodes), "sizes": [1 / len(nodes)] * len(nodes)}


def opens(root, *windows, hidden=()):
    """A layout saved with these, as it opens: every pane but Outputs, the clock and the graph left out."""
    saved = {"windows": [{"id": "main", "root": root}, *windows], "hidden": list(hidden)}
    was = json.loads(json.dumps(saved))
    found = layout.normalize(saved, ["clock", "graph", "mapping"])
    assert saved == was                                     # the patch's own isn't touched
    shown = [p for w in found["windows"] for p in panes(w["root"])]
    assert "canvas" not in str(found) and (shown + layout.hidden(found)).count("mapping") == 1, found
    assert layout.normalize(found, ["clock", "graph", "mapping"]) == found
    return found


CLOCK, GRAPH, CANVAS = {"pane": "clock"}, {"pane": "graph"}, {"pane": "canvas"}
BOTH = ["mapping", "canvas"]


@pytest.mark.parametrize("saved, now", [
    (CANVAS, OUTPUTS), (OUTPUTS, OUTPUTS),
    ({"tabs": BOTH, "active": "canvas"}, OUTPUTS), ({"tabs": BOTH, "active": "mapping"}, OUTPUTS)],
    ids=["the Canvas view", "Outputs", "both, the Canvas view showing", "both, Outputs showing"])
def test_an_old_layout_has_the_one_window_where_either_pane_was(saved, now):
    assert opens(row_of(CLOCK, saved, GRAPH))["windows"][0]["root"] == \
        layout.normalize({"windows": [{"id": "main", "root": row_of(CLOCK, now, GRAPH)}]}, ["clock", "graph", "mapping"])["windows"][0]["root"]


@pytest.mark.parametrize("active, now", [("canvas", "mapping"), ("mapping", "mapping"), ("clock", "clock")])
def test_an_old_tab_group_with_both_shows_the_window_if_either_tab_was_showing(active, now):
    found = opens(row_of({"tabs": ["clock", *BOTH], "active": active}, GRAPH))["windows"][0]["root"]
    assert found["children"][0] == {"tabs": ["clock", "mapping"], "active": now}


def test_with_the_two_in_different_places_the_window_is_where_the_outputs_pane_was():
    apart = opens(row_of(CANVAS, CLOCK, GRAPH, OUTPUTS))
    assert apart["windows"][0]["root"]["children"] == [CLOCK, GRAPH, OUTPUTS]
    # the Canvas view on a screen of its own: that window had nothing else, so it closes
    other = opens(row_of(CLOCK, GRAPH, OUTPUTS), {"id": "window2", "root": CANVAS, "bounds": [0, 0, 800, 600]})
    assert [w["id"] for w in other["windows"]] == ["main"]
    # and the other way about: Outputs on the other screen stays there
    there = opens(row_of(CANVAS, CLOCK, GRAPH), {"id": "window2", "root": OUTPUTS, "bounds": [0, 0, 800, 600]})
    assert there["windows"][0]["root"]["children"] == [CLOCK, GRAPH]
    assert there["windows"][1] == {"id": "window2", "root": OUTPUTS, "bounds": [0, 0, 800, 600]}


def test_the_one_that_was_shown_wins_over_a_hidden_one():
    away = {"window": "main", "near": "clock", "side": "right"}
    shown = opens(row_of(CLOCK, GRAPH, CANVAS), hidden=[{"pane": "mapping", **away}])
    assert shown["windows"][0]["root"]["children"] == [CLOCK, GRAPH, OUTPUTS] and "hidden" not in shown
    kept = opens(row_of(OUTPUTS, CLOCK, GRAPH), hidden=[{"pane": "canvas", "window": "main", "tab": "mapping"}])
    assert kept["windows"][0]["root"]["children"] == [OUTPUTS, CLOCK, GRAPH] and "hidden" not in kept
    # both hidden: one hidden window, put back where Outputs was
    both = [{"pane": "canvas", "window": "main", "near": "graph", "side": "right"}, {"pane": "mapping", **away}]
    assert opens(row_of(CLOCK, GRAPH), hidden=both)["hidden"] == [{"pane": "mapping", **away}]
    assert opens(row_of(CLOCK, GRAPH), hidden=both[:1])["hidden"] == [{**both[0], "pane": "mapping"}]
    # another pane's record of where it was names the window
    beside = [{"pane": "graph", "window": "main", "tab": "canvas"}]
    assert opens(row_of(CLOCK, CANVAS), hidden=beside)["hidden"] == [{**beside[0], "tab": "mapping"}]


def test_a_change_naming_the_canvas_view_means_the_outputs_window(ctx):
    with make_host(ctx) as host:
        host.load_patch({"format": 1, "instances": [{"id": "map1", "module": "mapping"}], "wires": []})
        host.edit_layout({"op": "hide", "pane": "canvas"})
        assert "mapping" in layout.hidden(host.layout())
        host.edit_layout({"op": "show", "pane": "canvas"})
        assert "mapping" not in layout.hidden(host.layout()) and "canvas" not in str(host.layout())


@pytest.mark.parametrize("bad", [None, 3, {"tabs": 5}, {"children": 5}, {"split": "row", "children": [None, 4, CANVAS]},
                                 {"tabs": [["canvas"], "canvas", OUTPUTS], "active": 3}])
def test_a_damaged_old_layout_still_opens(bad):
    opens(row_of(CLOCK, bad), hidden=[None, 4, {"pane": 5}])


# --- A pane dragged out of every window: a new one, where it was let go

def test_a_new_window_can_be_given_where_it_opens_and_reopens_there(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "clock", "window": None, "bounds": [-1900, 40.6, 700, 500]})
        made = host.layout()
        saved = host.patch()
    assert made["windows"][1] == {"id": "window2", "root": {"pane": "clock"}, "bounds": [-1900, 40, 700, 500]}
    with make_host(ctx) as reopened:
        reopened.load_patch(saved)
        assert reopened.layout() == made


@pytest.mark.parametrize("bad", [[1, 2, 3], [0, 0, 0, 100], "there", [0, 0, float("nan"), 5], [True, 0, 5, 5]])
def test_a_new_window_with_bad_bounds_is_refused_and_nothing_moves(ctx, bad):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        before = host.layout()
        with pytest.raises(layout.LayoutError):
            host.edit_layout({"op": "window", "pane": "clock", "window": None, "bounds": bad})
        assert host.layout() == before


def test_a_pane_dropped_on_a_pane_in_another_window_tabs_or_splits_there(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "viewer:viewer1", "window": None})
        host.edit_layout({"op": "tab", "pane": "clock", "to": "viewer:viewer1"})
        host.edit_layout({"op": "move", "pane": "groups", "to": "viewer:viewer1", "side": "bottom"})
        found = host.layout()
    assert windows(found)["window2"] == ["viewer:viewer1", "clock", "groups"]
    assert not {"clock", "groups"} & set(windows(found)["main"])


# --- A pane window dragged onto another window by its title bar: its panes dock there

def two_panes_in_a_window():
    panes = layout.panes_for(["view_a", "view_b"])
    out = layout.apply(layout.default(panes), {"op": "window", "pane": "clock", "window": None}, panes)
    return layout.apply(out, {"op": "move", "pane": "viewer:view_b", "to": "clock", "side": "bottom"}, panes), panes


def test_a_window_docks_beside_a_pane_with_its_panes_arranged_as_they_were():
    out, panes = two_panes_in_a_window()
    out = layout.apply(out, {"op": "dock", "window": "window2", "to": "graph", "side": "left"}, panes)
    assert [w["id"] for w in out["windows"]] == ["main"]
    root = out["windows"][0]["root"]
    row = layout._at(root, layout._find(root, "clock")[:-2])
    column = row["children"][layout._find(root, "clock")[-2]]
    assert column["split"] == "column" and layout._panes(column) == ["clock", "viewer:view_b"]
    assert layout._find(root, "graph")[-1] == layout._find(root, "clock")[-2] + 1       # just right of it
    assert sorted(layout.windows(out)["main"]) == sorted(layout.windows(layout.default(panes))["main"])


def test_a_window_docked_on_a_panes_middle_joins_its_tabs():
    out, panes = two_panes_in_a_window()
    out = layout.apply(out, {"op": "dock", "window": "window2", "to": "graph", "side": "center"}, panes)
    root = out["windows"][0]["root"]
    assert layout._at(root, layout._find(root, "graph")) == {"tabs": ["graph", "clock", "viewer:view_b"], "active": "clock"}


def test_a_window_docks_in_a_main_window_with_no_panes_and_its_hidden_panes_follow():
    out, panes = two_panes_in_a_window()
    out = layout.apply(out, {"op": "hide", "pane": "viewer:view_b"}, panes)
    for pane in layout.windows(out)["main"]:
        out = layout.apply(out, {"op": "hide", "pane": pane}, panes)
    out = layout.apply(out, {"op": "dock", "window": "window2", "to": None, "side": "center"}, panes)
    assert layout.windows(out) == {"main": ["clock"]}
    assert {h["window"] for h in out["hidden"]} == {"main"}


@pytest.mark.parametrize("op", [{"window": "main", "to": "graph", "side": "left"}, {"window": "window9", "to": "graph", "side": "left"},
                                {"window": "window2", "to": "clock", "side": "left"}, {"window": "window2", "to": "nothing", "side": "left"},
                                {"window": "window2", "to": None, "side": "center"}, {"window": "window2", "to": "graph", "side": "above"}])
def test_a_window_that_cant_dock_there_stays_as_it_was(op):
    out, panes = two_panes_in_a_window()
    before = json.dumps(out)
    with pytest.raises(layout.LayoutError):
        layout.apply(out, {"op": "dock", **op}, panes)
    assert json.dumps(out) == before
