"""MagicLumenSynth's menu bar (menu.build): File | Edit | View | Window | Help, built in Python from
what the host knows (its Outputs, the screens, the Patches library, the layout's panes) and drawn
by the page, which keeps no copy of them. The App serves it at GET /api/menu (test_lumensynth_app.py)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import menu  # noqa: E402


@pytest.fixture(autouse=True)
def not_a_mac(monkeypatch):
    """The shortcut labels name Ctrl as Windows and Linux do (on a Mac, Cmd: keys.display)."""
    monkeypatch.setattr(sys, "platform", "win32")

LAYOUT = {"windows": [{"id": "main", "root": {"split": "row", "sizes": [0.5, 0.5],
                                              "children": [{"pane": "clock"}, {"pane": "viewer:viewer1"}]}},
                      {"id": "window2", "root": {"pane": "graph"}}]}
CTX = {"outputs": [("output1", "Output"), ("stage", "Stage LED")], "screens": [(1920, 1080)],
       "canvas_sizes": [[1280, 720], [1920, 1080]], "canvas": [1920, 1080],
       "patches": ["Gig one", "Rehearsal"], "patch_name": "Rehearsal", "layout": LAYOUT,
       "pane_names": {"clock": "Master clock", "graph": "Node graph", "viewer:viewer1": "Stage"}}


def top(bar):
    return [m["label"] for m in bar["menus"]]


def menu_of(bar, label):
    return next(m["items"] for m in bar["menus"] if m["label"] == label)


def item(items, label):
    return next(i for i in items if i.get("label") == label)


def test_the_main_window_has_file_edit_view_window_help_and_a_pane_window_only_view_and_window():
    assert top(menu.build("main", CTX)) == ["File", "Edit", "View", "Window", "Help"]
    assert top(menu.build("window2", CTX)) == ["View", "Window"]


def test_full_preview_offers_each_output_in_a_window_or_fullscreen():
    full = item(menu_of(menu.build("main", CTX), "View"), "Full preview")
    assert full.get("enabled", True)
    outputs = [i for i in full["items"] if "items" in i]
    assert [o["label"] for o in outputs] == ["Output", "Stage LED"]          # every Output, in the patch's order
    stage = outputs[1]["items"]
    assert [(i["label"], i["args"]) for i in stage] == [
        ("In a window", {"output": "stage", "mode": "window"}),
        ("Fullscreen", {"output": "stage", "mode": "fullscreen"})]          # one screen: no choice of screen
    assert item(full["items"], "Close full preview")["action"] == "full_preview_close"


def test_with_more_than_one_screen_fullscreen_picks_the_screen_for_each_output():
    ctx = {**CTX, "screens": [(1920, 1080), (1280, 800)]}                    # a laptop and a projector
    full = item(menu_of(menu.build("main", ctx), "View"), "Full preview")
    got = {o["label"]: [(i["label"], i["args"]) for i in o["items"]] for o in full["items"] if "items" in o}
    assert got["Stage LED"] == [
        ("In a window", {"output": "stage", "mode": "window"}),
        ("Fullscreen on screen 1 (1920 × 1080)", {"output": "stage", "mode": "fullscreen", "screen": 0}),
        ("Fullscreen on screen 2 (1280 × 800)", {"output": "stage", "mode": "fullscreen", "screen": 1})]
    assert len(got["Output"]) == 3                                           # 2 Outputs x (window + 2 screens)


def test_without_outputs_full_preview_is_disabled_and_says_why():
    full = item(menu_of(menu.build("main", {**CTX, "outputs": []}), "View"), "Full preview")
    assert full["enabled"] is False and "Output" in full["title"]


def test_file_opens_the_saved_patches_and_new_asks_first():
    file = menu_of(menu.build("main", CTX), "File")
    opens = item(file, "Open patch")["items"]
    assert [(i["label"], i["args"], i["checked"]) for i in opens] == [
        ("Gig one", {"name": "Gig one"}, False), ("Rehearsal", {"name": "Rehearsal"}, True)]
    new = item(file, "New patch")
    assert new["shortcut"] == "Ctrl+N" and new["confirm"]
    assert item(file, "Save")["shortcut"] == "Ctrl+S"
    assert all(item(file, label)["app_window"] for label in ("Open file…", "Quit"))
    empty = item(menu_of(menu.build("main", {**CTX, "patches": []}), "File"), "Open patch")["items"]
    assert empty[0]["enabled"] is False


def test_opening_a_patch_asks_first_only_while_the_running_one_has_unsaved_changes():
    # scoobiekw/MagicLumenSynth#400
    def opening(ctx):
        file = menu_of(menu.build("main", ctx), "File")
        opens = [i for i in item(file, "Open patch")["items"] if i.get("action")]
        opens += [i for sub in item(file, "Open patch")["items"] for i in sub.get("items", [])]
        return [i.get("confirm") for i in opens + [item(file, "Open file…")]]
    ctx = {**CTX, "bundled": [["Routing and outputs", ["Starter rig"]]]}
    assert opening(ctx) == [None] * 4 == opening({**ctx, "unsaved": False})
    assert opening({**ctx, "unsaved": True}) == [menu.OPEN_PATCH_CONFIRM] * 4


BUNDLED = [["Routing and outputs", ["Starter rig"]], ["Pictures and effects", ["Kaleidoscope", "Magic Moire Studio"]]]


def test_open_patch_lists_the_bundled_patches_under_the_saved_ones_one_submenu_per_category():
    # scoobiekw/MagicLumenSynth#496
    opens = item(menu_of(menu.build("main", {**CTX, "bundled": BUNDLED}), "File"), "Open patch")["items"]
    assert [i.get("label") for i in opens[:2]] == ["Gig one", "Rehearsal"]
    assert opens[2] == menu.SEPARATOR and opens[3]["enabled"] is False          # the heading
    assert [i["label"] for i in opens[4:]] == ["Routing and outputs", "Pictures and effects"]
    assert [[(i["label"], i["args"]) for i in sub["items"]] for sub in opens[4:]] == [
        [("Starter rig", {"name": "Starter rig", "bundled": True})],
        [("Kaleidoscope", {"name": "Kaleidoscope", "bundled": True}),
         ("Magic Moire Studio", {"name": "Magic Moire Studio", "bundled": True})]]


def test_a_bundled_patch_says_what_it_teaches_in_its_tooltip():
    opens = item(menu_of(menu.build("main", {**CTX, "bundled": BUNDLED,
                                             "bundled_descriptions": {"Magic Moire Studio": "Moire from two layers"}}),
                         "File"), "Open patch")["items"]
    pictures = opens[-1]["items"]
    assert pictures[-1]["title"] == "Moire from two layers"
    assert "title" not in pictures[-2]                  # none to say: no tooltip


def test_edit_offers_the_canvas_sizes_with_the_current_one_checked():
    sizes = item(menu_of(menu.build("main", CTX), "Edit"), "Canvas size")["items"]
    assert [(i["label"], i.get("checked")) for i in sizes if "label" in i] == [
        ("1280 × 720", False), ("1920 × 1080", True), ("Canvas wizard…", None), ("Custom…", None)]


def test_the_canvas_wizard_is_in_file_and_in_canvas_size():
    # scoobiekw/MagicLumenSynth#591: found from where a canvas is set and from File, by Settings
    sizes = item(menu_of(menu.build("main", CTX), "Edit"), "Canvas size")["items"]
    in_file = item(menu_of(menu.build("main", CTX), "File"), "Canvas wizard…")
    assert item(sizes, "Canvas wizard…")["action"] == in_file["action"] == "canvas_wizard"
    assert "canvas_wizard" in menu.ACTIONS


def test_canvas_size_offers_a_custom_size_and_lists_the_current_one_when_it_isnt_a_preset():
    # a projection rig's canvas (scoobiekw/MagicLumenSynth#353): typed in, as Custom... asks
    sizes = item(menu_of(menu.build("main", {**CTX, "canvas": [5184, 1080]}), "Edit"), "Canvas size")["items"]
    assert [(i.get("label"), i.get("checked")) for i in sizes] == [
        ("1280 × 720", False), ("1920 × 1080", False), ("5184 × 1080", True), (None, None), ("Canvas wizard…", None),
        ("Custom…", None)]
    assert sizes[2]["action"] == "canvas" and sizes[2]["args"] == {"width": 5184, "height": 1080}
    custom = sizes[-1]
    assert custom["action"] == "canvas_custom" and custom["args"] == {"width": 5184, "height": 1080}
    assert "canvas_custom" in menu.ACTIONS
    # with no patch running (no GL) there is no current size to start from
    custom = item(item(menu_of(menu.build("main", {**CTX, "canvas": None}), "Edit"), "Canvas size")["items"], "Custom…")
    assert custom["args"] == {}


def test_panes_move_between_windows_and_a_pane_window_can_close_itself():
    view = menu_of(menu.build("main", CTX), "View")
    panes = item(view, "Panes")["items"]
    assert [p["label"] for p in panes] == ["Master clock", "Stage", "Node graph"]
    graph = item(panes, "Node graph")["items"]
    assert [(i["label"], i.get("checked")) for i in graph] == [
        ("Main window", False), ("Window 2", True), ("New window", None)]
    assert "Close this window" not in [i.get("label") for i in menu_of(menu.build("main", CTX), "Window")]
    close = item(menu_of(menu.build("window2", CTX), "Window"), "Close this window")
    assert close["args"] == {"window": "window2"}


def test_window_lists_every_pane_checked_when_shown_so_a_hidden_one_comes_back():
    layout = {**LAYOUT, "hidden": [{"pane": "looks", "window": "main"},
                                   {"pane": "viewer:viewer2", "window": "window3"}]}
    names = {**CTX["pane_names"], "looks": "Looks", "viewer:viewer2": "Booth"}
    window = menu_of(menu.build("main", {**CTX, "layout": layout, "pane_names": names}), "Window")
    panes = [i for i in window if i.get("action") == "show_pane"]
    assert [(i["label"], i["checked"], i["args"]) for i in panes] == [
        ("Master clock", True, {"pane": "clock", "show": False}),
        ("Stage", True, {"pane": "viewer:viewer1", "show": False}),
        ("Node graph", True, {"pane": "graph", "show": False}),
        ("Looks", False, {"pane": "looks", "show": True}),
        ("Booth", False, {"pane": "viewer:viewer2", "show": True})]
    shows = item(window, "Window 3 (hidden)")                       # it closed with its panes hidden
    assert (shows["action"], shows["args"], shows["checked"]) == ("show_window", {"window": "window3"}, False)


def test_edit_renames_the_selected_box_and_view_fits_the_graph():
    edit = menu_of(menu.build("main", CTX), "Edit")
    assert item(edit, "Rename selected…")["action"] == "rename_selected"
    fit = item(menu_of(menu.build("main", CTX), "View"), "Fit node graph")
    assert (fit["action"], fit["shortcut"]) == ("graph_fit", "F")
    tidy = item(menu_of(menu.build("main", CTX), "View"), "Tidy node graph")
    assert tidy["action"] == "graph_tidy" and not tidy.get("shortcut")      # T: the Mapping's test card (#68)


def test_view_opens_the_mapping_pane_over_the_whole_window_in_every_window_with_or_without_a_mapping():
    for window in ("main", "window2"):
        for ctx in (CTX, {**CTX, "mappings": [("map1", "Mapping 1")]}):
            full = item(menu_of(menu.build(window, ctx), "View"), "Mapping")
            assert full["action"] == "mapping_full" and full.get("enabled", True)
            assert "checked" in full                               # the page's own, as MIDI Learn buttons
    assert "mapping_full" in menu.ACTIONS


def test_view_shows_or_hides_the_midi_learn_buttons_in_every_window():
    for window in ("main", "window2"):
        learn = item(menu_of(menu.build(window, CTX), "View"), "MIDI Learn buttons")
        assert learn["action"] == "midi_learn" and "checked" in learn      # the page keeps the setting


def test_a_pane_window_can_hide_itself():
    assert item(menu_of(menu.build("main", CTX), "Window"), "Layout editor")["action"] == "layout_editor" in menu.ACTIONS
    assert item(menu_of(menu.build("main", CTX), "Window"), "Controller")["action"] == "controller" in menu.ACTIONS
    hide = item(menu_of(menu.build("window2", CTX), "Window"), "Hide this window")
    assert (hide["action"], hide["args"]) == ("hide_window", {"window": "window2"})
    assert "Hide this window" not in [i.get("label") for i in menu_of(menu.build("main", CTX), "Window")]


def test_edit_starts_with_undo_and_redo_naming_the_node_graph_step_they_take():
    # #247: what Ctrl+Z / Ctrl+Y in the node graph pane do, named (the host's history)
    edit = menu_of(menu.build("main", {**CTX, "history": {"undo": "Remove Pattern 3", "redo": None}}), "Edit")
    undo, redo = edit[0], edit[1]
    assert (undo["label"], undo["action"], undo["shortcut"], undo.get("enabled", True)) == (
        "Undo Remove Pattern 3", "graph_undo", "Ctrl+Z", True)
    assert (redo["label"], redo["action"], redo["shortcut"], redo["enabled"]) == ("Redo", "graph_redo", "Ctrl+Y", False)
    assert edit[2] == menu.SEPARATOR
    nothing = menu_of(menu.build("main", CTX), "Edit")
    assert nothing[0]["label"] == "Undo" and nothing[0]["enabled"] is False


def test_edit_unlocks_and_locks_editing_while_an_output_is_on_air():
    def lock_item(**lock):
        return item(menu_of(menu.build("main", {**CTX, "unsaved": True, "edit_lock": lock}), "Edit"),
                    "Unlock editing" if lock["locked"] else "Lock editing")
    unlock = lock_item(on_air=["Projector"], locked=True)
    assert (unlock["action"], unlock["args"], unlock.get("enabled", True)) == ("edit_lock", {"locked": False}, True)
    assert "Projector" in unlock["title"] and "edit_lock" in menu.ACTIONS
    assert lock_item(on_air=["Projector"], locked=False)["args"] == {"locked": True}
    assert lock_item(on_air=[], locked=False)["enabled"] is False


def test_edit_copies_pastes_and_duplicates_the_node_graphs_selection():
    # #242: the node graph pane takes the keys itself (Ctrl+C in a text box still copies text);
    # the menu shows them
    edit = menu_of(menu.build("main", CTX), "Edit")
    found = {label: (item(edit, label)["action"], item(edit, label)["shortcut"])
             for label in ("Copy", "Paste", "Paste with inputs", "Duplicate")}
    assert found == {"Copy": ("graph_copy", "Ctrl+C"), "Paste": ("graph_paste", "Ctrl+V"),
                     "Paste with inputs": ("graph_paste_inputs", "Ctrl+Shift+V"),
                     "Duplicate": ("graph_duplicate", "Ctrl+D")}
    assert item(edit, "Delete selected")["shortcut"] == "Del"
    assert {"graph_copy", "graph_paste", "graph_paste_inputs", "graph_duplicate"} <= set(menu.ACTIONS)
