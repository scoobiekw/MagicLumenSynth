"""Boxes on a picture (#974, page/boxes.js): what a press near one takes (its middle, an edge or a
corner), how a drag resizes or moves it, in its shape or not, and what its sides snap to. Apart from
what the box is, so that a Compositor's layers (#981) can use the same. Run under Node (skipped
where there is none)."""
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from key_dispatch import node  # noqa: E402
from key_dispatch import page_code  # noqa: E402

NAMES = ("insidePolygon", "farFrom", "boxOf", "boxPart", "boxCursor", "boxLines", "boxNearest", "boxSized", "boxMoved", "boxFit")
LEFT, RIGHT, TOP, BOTTOM = [-1, 0], [1, 0], [0, -1], [0, 1]
MIDDLE, TOP_LEFT, TOP_RIGHT, BOTTOM_RIGHT = [0, 0], [-1, -1], [1, -1], [1, 1]
RECT = [[100, 100], [400, 100], [400, 300], [100, 300]]          # 300 x 200


def js(call):
    return node(f"{page_code(*NAMES)}\nconsole.log(JSON.stringify({call}));")


def part(points, *presses, reach=8):
    return js(f"{json.dumps(presses)}.map(p => boxPart({json.dumps(points)}, p, {reach}))")


# --- what a press takes

def test_a_press_takes_a_corner_an_edge_or_the_middle():
    assert part(RECT, [402, 298], [98, 104], [396, 96]) == [BOTTOM_RIGHT, TOP_LEFT, TOP_RIGHT]
    assert part(RECT, [100, 200], [405, 200], [250, 93], [250, 306]) == [LEFT, RIGHT, TOP, BOTTOM]
    assert part(RECT, [250, 200], [110, 200]) == [MIDDLE, MIDDLE]
    assert part(RECT, [91, 200], [250, 310], [0, 0]) == [None, None, None]


def test_a_small_box_can_still_be_moved_by_its_middle():
    small = [[100, 100], [112, 100], [112, 112], [100, 112]]
    assert part(small, [106, 106], [101, 106], [93, 106]) == [MIDDLE, LEFT, LEFT]


def test_a_turned_box_goes_by_where_its_sides_are_and_a_slanted_one_by_the_way_they_run():
    turned = RECT[1:] + RECT[:1]                                  # its first point is the top right one
    assert part(turned, [100, 200], [400, 100]) == [LEFT, TOP_RIGHT]
    slanted = [[100, 100], [400, 140], [420, 300], [90, 280]]
    assert part(slanted, [250, 120], [95, 190], [410, 220], [400, 140]) == [TOP, LEFT, RIGHT, TOP_RIGHT]
    five = [[200, 0], [400, 200], [200, 400], [0, 200], [60, 60]]
    assert part(five, [200, 200], [58, 62]) == [MIDDLE, TOP_LEFT]


def test_the_pointer_says_which_way_it_goes():
    parts = [LEFT, RIGHT, TOP, BOTTOM, TOP_LEFT, BOTTOM_RIGHT, TOP_RIGHT, [-1, 1], MIDDLE, None]
    assert js(f"{json.dumps(parts)}.map(boxCursor)") == [
        "ew-resize", "ew-resize", "ns-resize", "ns-resize", "nwse-resize", "nwse-resize", "nesw-resize", "nesw-resize",
        "move", ""]


# --- resized

def sized(of, by, **how):
    return js(f"boxSized([100, 100, 400, 300], {json.dumps(of)}, {json.dumps(by)}, {json.dumps(how)})")


def test_an_edge_moves_alone_by_whole_pixels():
    assert sized(RIGHT, [50.4, 999])["box"] == [100, 100, 450, 300]
    assert sized(LEFT, [-20, 7])["box"] == [80, 100, 400, 300]
    assert sized(TOP, [7, 30])["box"] == [100, 130, 400, 300]
    assert sized(BOTTOM, [7, -30])["box"] == [100, 100, 400, 270]
    assert sized(RIGHT, [50, 0], shape=1.5)["box"] == [100, 100, 450, 300]      # an edge changes the shape on purpose


def test_a_side_dragged_past_the_other_leaves_a_pixel():
    assert sized(RIGHT, [-900, 0])["box"] == [100, 100, 101, 300]
    assert sized(TOP_LEFT, [900, 900])["box"] == [399, 299, 400, 300]
    assert sized(TOP_LEFT, [900, 900], shape=1.5)["box"] == [399, 299, 400, 300]


def test_a_corner_moves_two_edges():
    assert sized(BOTTOM_RIGHT, [50, -20])["box"] == [100, 100, 450, 280]
    assert sized(TOP_LEFT, [-50, 20])["box"] == [50, 120, 400, 300]


def test_a_corner_in_a_shape_holds_the_far_corner_and_follows_the_pointer():
    assert sized(BOTTOM_RIGHT, [150, 100], shape=1.5)["box"] == [100, 100, 550, 400]
    got = sized(TOP_LEFT, [-150, -100], shape=1.5)["box"]
    assert got == [-50, 0, 400, 300]
    across = sized(BOTTOM_RIGHT, [90, 0], shape=1.5)["box"]        # between the two: the nearest place on its diagonal
    assert across[:2] == [100, 100] and 400 < across[2] < 490
    assert (across[2] - 100) / (across[3] - 100) == pytest.approx(1.5, abs=0.01)
    other = sized(BOTTOM_RIGHT, [0, 0], shape=3)["box"]             # a box of another shape takes this one
    assert (other[2] - 100) / (other[3] - 100) == pytest.approx(3, abs=0.03)


LINES = [[0, 1000, 460], [0, 500, 380]]


def test_a_dragged_side_snaps_to_the_nearest_line():
    got = sized(RIGHT, [55, 0], lines=LINES, reach=10)
    assert got == {"box": [100, 100, 460, 300], "x": 460, "y": None}
    assert sized(RIGHT, [45, 0], lines=LINES, reach=10) == {"box": [100, 100, 445, 300], "x": None, "y": None}
    free = sized(BOTTOM_RIGHT, [55, 75], lines=LINES, reach=10)
    assert free == {"box": [100, 100, 460, 380], "x": 460, "y": 380}
    half = sized(RIGHT, [55, 0], lines=[[460.5], []], reach=10)    # a line between two pixels: on the line
    assert half["box"] == [100, 100, 460.5, 300]


def test_in_a_shape_one_side_snaps_and_the_other_follows():
    got = sized(BOTTOM_RIGHT, [57, 38], shape=1.5, lines=LINES, reach=10)
    assert got == {"box": [100, 100, 460, 340], "x": 460, "y": None}
    down = sized(BOTTOM_RIGHT, [117, 78], shape=1.5, lines=[[525], [380]], reach=10)      # both near: the nearer one
    assert down == {"box": [100, 100, 520, 380], "x": None, "y": 380}


# --- moved

def moved(by, **how):
    return js(f"boxMoved([100, 100, 400, 300], {json.dumps(by)}, {json.dumps(how)})")


def test_a_move_goes_as_far_as_dragged_and_snaps_by_whichever_side_is_nearest():
    assert moved([23.4, 5.55]) == {"by": [23.4, 5.55], "x": None, "y": None}
    assert moved([23.4, 5.55], whole=True)["by"] == [23, 6]
    assert moved([55, -94], lines=LINES, reach=10) == {"by": [60, -100], "x": 460, "y": 0}
    assert moved([-93, 192], lines=LINES, reach=10) == {"by": [-100, 200], "x": 0, "y": 500}


def test_the_lines_are_the_frames_and_the_other_boxes():
    other = [[600, 320], [800, 320], [800, 420], [600, 420]]
    assert js(f"boxLines([{json.dumps(other)}], [1000, 500])") == [[0, 1000, 600, 800], [0, 500, 320, 420]]


# --- the points that go with it

def test_the_points_scale_with_the_box_and_keep_its_slant():
    slanted = [[100, 100], [400, 100], [500, 300], [100, 300]]
    assert js(f"boxFit({slanted}, boxOf({slanted}), [100, 100, 300, 500])") == [[100, 100], [250, 100], [300, 500], [100, 500]]
    assert js(f"boxFit({slanted}, boxOf({slanted}), [0, 0, 400, 200])") == [[0, 0], [300, 0], [400, 200], [0, 200]]


def test_a_box_with_no_size_opens():
    line = [[100, 100], [100, 100], [100, 300], [100, 300]]
    assert js(f"boxFit({line}, boxOf({line}), [100, 100, 350, 300])") == [[100, 100], [350, 100], [350, 300], [100, 300]]
