"""The pane layout (MagicLumenSynth, #76): the page's panes (the clock, the Looks,
the parameters, the node graph and one per Viewer) tiled with shared gutters, in the host's window or in other
windows, saved in the patch.

Through the headless Host: layout() is the patch's layout (a default one for a patch without
one), edit_layout() rearranges it as the page asks, and patch() saves it, so a patch reopens with
the panes where they were left."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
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
FIXED = ["clock", "looks", "parameters", "graph"]


def panes(node):
    """The panes in a layout node, in reading order (left to right, top to bottom)."""
    if node is None:
        return []
    if "pane" in node:
        return [node["pane"]]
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
    """The path to a pane's node."""
    if "pane" in node:
        return list(path) if node["pane"] == pane else None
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
        host.edit_layout({"op": "move", "pane": "viewer:viewer2", "to": "clock", "side": "left"})
        host.edit_layout({"op": "window", "pane": "viewer:viewer1", "window": None})
        host.edit_layout({"op": "resize", "window": "main", "path": [], "sizes": [3, 1]})
        host.edit_layout({"op": "bounds", "window": "window2", "bounds": [1920, 0, 1280, 720]})
        arranged = host.layout()
        saved = host.patch()
    assert windows(arranged) == {"main": ["viewer:viewer2", "clock", "looks", "graph", "parameters"],
                                 "window2": ["viewer:viewer1"]}
    main = arranged["windows"][0]["root"]
    assert main["split"] == "column" and main["sizes"] == [0.75, 0.25]
    beside = node_at(arranged, "main", where(main, "clock")[:-1])
    assert beside["split"] == "row" and panes(beside) == ["viewer:viewer2", "clock"]
    assert arranged["windows"][1]["bounds"] == [1920, 0, 1280, 720]
    assert saved["format"] == 3 and saved["layout"] == arranged
    with make_host(ctx) as reopened:
        reopened.load_patch(saved)
        assert reopened.layout() == arranged


def test_closing_a_window_brings_its_panes_back_to_the_main_window(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "clock", "window": None})
        host.edit_layout({"op": "window", "pane": "looks", "window": "window2"})
        assert windows(host.layout())["window2"] == ["clock", "looks"]
        host.edit_layout({"op": "close_window", "window": "window2"})
        found = windows(host.layout())
    assert list(found) == ["main"]
    assert sorted(found["main"]) == sorted(FIXED + ["viewer:viewer1", "viewer:viewer2"])


def test_a_window_whose_last_pane_moves_away_closes(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "clock", "window": None})
        host.edit_layout({"op": "move", "pane": "clock", "to": "looks", "side": "top"})
        assert list(windows(host.layout())) == ["main"]


def test_a_removed_viewer_leaves_the_layout_and_an_added_one_joins_the_other_viewers(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "viewer:viewer1", "window": None})
        host.remove_instance("viewer1")
        assert windows(host.layout()) == {"main": ["viewer:viewer2", "clock", "looks", "graph", "parameters"]}
        host.add_instance({"id": "viewer3", "module": "viewer"})
        assert windows(host.layout()) == {"main": ["viewer:viewer2", "clock", "looks", "viewer:viewer3",
                                                   "graph", "parameters"]}


def test_a_renamed_viewer_keeps_its_place(ctx):
    with make_host(ctx) as host:
        host.load_patch(OLD)
        host.edit_layout({"op": "window", "pane": "viewer:viewer1", "window": None})
        host.rename_instance("viewer1", "camera")
        assert windows(host.layout())["window2"] == ["viewer:camera"]


@pytest.mark.parametrize("op", [
    {"op": "move", "pane": "nope", "to": "clock", "side": "left"},
    {"op": "move", "pane": "clock", "to": "looks", "side": "under"},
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
        bottom = host.layout()["windows"][0]["root"]["children"][-1]
        assert bottom["split"] == "row" and panes(bottom) == ["graph", "parameters"]
        before = {"windows": [{"id": "main", "root": {"split": "column", "sizes": [0.5, 0.5], "children": [
            {"pane": "looks"}, {"pane": "parameters"}]}}, {"id": "window2", "root": {"pane": "clock"}}]}
        host.load_patch({**OLD, "format": 3, "layout": before})
        found = windows(host.layout())
    assert found["main"][:2] == ["looks", "parameters"] and "graph" in found["main"]
    assert found["window2"] == ["clock"]


def test_a_layout_saved_with_the_main_view_opens_without_it(ctx):
    # the main view pane is gone (Viewers show pictures now): a layout naming it still opens
    saved = {"windows": [{"id": "main", "root": {"split": "row", "sizes": [0.7, 0.3], "children": [
        {"pane": "view"}, {"split": "column", "sizes": [0.5, 0.5], "children": [{"pane": "clock"}, {"pane": "looks"}]}]}},
        {"id": "window2", "root": {"pane": "view"}}]}
    with make_host(ctx) as host:
        host.load_patch({**OLD, "format": 3, "layout": saved})
        found = windows(host.layout())
    assert list(found) == ["main"]                      # window2 had only the main view: it closes
    assert sorted(found["main"]) == sorted(FIXED + ["viewer:viewer1", "viewer:viewer2"])
    assert found["main"][:2] == ["clock", "looks"]
