"""The node graph's find box (scoobiekw/MagicLumenSynth#670): typing part of a box's name, or its
module's id or name, lists the matches with the Group each is in; picking one opens its Group, selects
the box and brings it into view. The page's own findBoxes runs here under Node (skipped where there is
none); the find box in the page, on the Performance instrument, is in test_lumensynth_page_redraw.py."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from key_dispatch import node  # noqa: E402
from key_dispatch import page  # noqa: E402
from key_dispatch import page_code  # noqa: E402
from lumensynth import keys  # noqa: E402
from lumensynth import menu  # noqa: E402
from test_lumensynth_menu import CTX  # noqa: E402
from test_lumensynth_menu import item  # noqa: E402
from test_lumensynth_menu import menu_of  # noqa: E402

GRAPH = {
    "instances": [{"id": "cam", "name": "Camera", "module": "uvc"},
                  {"id": "head", "name": "NDI PTZ head", "module": "ptz"},
                  {"id": "ndi", "name": "NDI PTZ NDI", "module": "ndi_in"},
                  {"id": "ptzfx", "name": "Wobble", "module": "twirl"},
                  {"id": "blur1", "name": "", "module": "blur"}],
    "groups": [{"id": "g1", "name": "NDI PTZ", "members": ["head", "ndi"]}],
    "modules": [{"id": "ptz", "name": "PTZ camera (VISCA)"}, {"id": "uvc", "name": "UVC camera"},
                {"id": "ndi_in", "name": "NDI in"}, {"id": "twirl", "name": "Twirl"}, {"id": "blur", "name": "Blur"}],
}


def find(query, graph=GRAPH, most=30):
    return node(f"{page_code('findBoxes')}\nconsole.log(JSON.stringify(findBoxes({json.dumps(graph)}, "
                f"{json.dumps(query)}, {most})));")


def test_a_box_inside_a_group_is_found_by_part_of_its_name_with_its_group():
    got = find("ptz head")
    assert got == [{"id": "head", "name": "NDI PTZ head", "module": "PTZ camera (VISCA)",
                    "group": "g1", "group_name": "NDI PTZ"}]


def test_names_that_start_with_it_come_first_then_names_that_have_it_then_modules():
    got = [f["id"] for f in find("ndi")]
    assert got == ["g1", "head", "ndi"]           # each starts with it: by name, any case
    assert [f["id"] for f in find("wob")] == ["ptzfx"]
    assert [f["id"] for f in find("ptz")] == ["g1", "head", "ndi"]    # names that have it (an id is not searched)
    assert [f["id"] for f in find("visca")] == ["head"]      # the module's name
    assert [f["id"] for f in find("twirl")] == ["ptzfx"]     # the module's id
    assert [f["id"] for f in find("CAMERA")] == ["cam", "head"]   # any case: the name, then a module's name


def test_a_box_at_the_top_level_has_no_group_and_a_group_is_found_by_its_name():
    cam, = find("camera", most=1)
    assert (cam["group"], cam["group_name"]) == (None, "")
    group = find("NDI PTZ")[0]
    assert (group["id"], group["module"], group["group"]) == ("g1", "Group", None)


def test_nothing_typed_or_no_patch_finds_nothing_and_a_box_without_a_name_shows_its_id():
    assert find("") == [] and find("   ") == [] and find("ptz", graph=None) == []
    assert find("blur")[0]["name"] == "blur1"
    assert len(find("n", most=2)) == 2


def test_the_find_box_is_in_the_graph_bar_and_ctrl_f_and_edit_open_it():
    text = page()
    assert 'className: "graph-find"' in text and "bar.append(crumb, lockBtn, removeBtn, fitBtn, tidyBtn, findInput" in text
    assert keys.BY_ID["graph_find"].keys == ("Mod+F",) and keys.BY_ID["graph_find"].scope == keys.NODE_GRAPH
    found = item(menu_of(menu.build("main", CTX), "Edit"), "Find in node graph…")
    assert found["action"] == "graph_find" and "graph_find" in menu.ACTIONS
    assert "graph_find: () => { if (window.graphFind) window.graphFind(); }" in text
