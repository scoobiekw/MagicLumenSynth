"""Blocks (scoobiekw/MagicLumenSynth#936): what the arranger promises for any page, and that an edit is a change to
a Block, not a copy of it."""
import dataclasses
import random

import pytest

from lumensynth import layout_blocks as lb
from lumensynth.layout_blocks import Block
from lumensynth.layout_blocks import Control

AREA = (0, 56, 1024, 344)                       # Perform's pages: under the top bar, over the tab row


def faders(n, start=0):
    return tuple(Control(f"f{k}", "fader") for k in range(start, start + n))


def overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def within(inner, outer):
    return inner[0] >= outer[0] and inner[1] >= outer[1] and inner[0] + inner[2] <= outer[0] + outer[2] and inner[1] + inner[3] <= outer[1] + outer[3]


def some_blocks(seed):
    r = random.Random(seed)
    kinds = [*lb.SIZES, "choice"]
    return [Block(f"b{b}", f"module:m{b}", tuple(Control(f"c{k}", kind := r.choice(kinds), steps=r.randint(2, 20) if kind == "choice" else 0)
                                              for k in range(r.randint(1, 9))),
                  title=r.choice(["", "Color"]), arrange=r.choice([lb.ROW, lb.COLUMN, lb.GRID]), size=r.choice(list(lb.SHARES)), priority=r.randint(0, 3))
            for b in range(r.randint(1, 7))]


@pytest.mark.parametrize("area", [AREA, (0, 56, 1024, 704), (10, 10, 600, 500)])
@pytest.mark.parametrize("seed", range(60))
def test_any_page_is_laid_out_whole_apart_and_playable(seed, area):
    blocks = some_blocks(seed)
    frames, controls, popouts = lb.arrange(blocks, area)
    assert set(frames) == {b.id for b in blocks}                                # nothing is left out
    assert set(controls) == {(b.id, c.id) for b in blocks if b.id not in popouts for c in b.controls}
    ends = list(frames.values())
    assert all(within(f, area) for f in ends) and not any(overlap(a, b) for i, a in enumerate(ends) for b in ends[:i])
    for b in blocks:
        mine = [(c, controls[b.id, c.id]) for c in b.controls if b.id not in popouts]
        assert all(within(f, frames[b.id]) for _, f in mine)
        assert not any(overlap(f, g) for i, (_, f) in enumerate(mine) for _, g in mine[:i])
        assert all(f[2] >= c.sizes()[0][0] and f[3] >= c.sizes()[0][1] for c, f in mine)       # big enough to touch


def test_the_least_important_block_gives_way_as_a_popout():
    blocks = [Block("play", "source", faders(10), priority=2), Block("colors", "source", (Control("a", "color"), Control("b", "color")), priority=0),
              Block("move", "source", (Control("xy", "xy"),), priority=1)]
    frames, controls, popouts = lb.arrange(blocks, AREA)
    assert popouts == ["colors"] and frames["colors"][2:] == lb.BUTTON
    assert ("move", "xy") in controls
    assert lb.arrange(blocks, (0, 0, 2048, 344))[2] == []                       # with the room, nothing does


def test_a_block_that_is_a_popout_stays_one_with_room_to_spare():
    assert lb.arrange([Block("colors", "source", (Control("a", "color"),), show=lb.POPOUT)], AREA)[2] == ["colors"]


def test_more_than_the_page_can_hold_is_an_error_not_a_pile():
    with pytest.raises(lb.NoRoom):
        lb.arrange([Block(f"b{k}", "source", faders(1)) for k in range(80)], AREA)


@pytest.mark.parametrize("steps, shown", [(2, "choice"), (3, "choice"), (4, "dropdown"), (17, "dropdown")])
def test_a_choice_of_more_than_three_is_a_dropdown_unless_the_user_says(steps, shown):
    c = Control("pattern", "choice", steps=steps)
    assert c.shown == shown
    assert lb.edited(Block("b", "source", (c,)), {"controls": {"pattern": {"kind": "buttons"}}}).controls[0].shown == "buttons"


def test_an_edit_is_kept_as_the_block_gains_and_loses_controls():
    changes = {"order": ["f2", "f0"], "controls": {"f1": {"hidden": True}, "f0": {"size": [80, 150]}, "gone": {"hidden": True}}}
    block = Block("b", "source", faders(3))
    assert [c.id for c in lb.edited(block, changes).controls] == ["f2", "f0"]
    more = lb.edited(dataclasses.replace(block, controls=faders(5)), changes)
    assert [c.id for c in more.controls] == ["f2", "f0", "f3", "f4"]            # the new ones join it
    fewer = lb.edited(dataclasses.replace(block, controls=faders(2)), changes)
    assert [c.id for c in fewer.controls] == ["f0"]
    frame = lb.arrange([more], AREA)[1]["b", "f0"]
    assert frame[2:] == (80, 150)


def test_a_free_block_stands_as_the_user_put_it():
    block = lb.edited(Block("b", "source", faders(2)), {"arrange": lb.FREE, "controls": {"f0": {"at": [300, 10]}, "f1": {"at": [20, 40], "size": [60, 200]}}})
    frames, controls, _ = lb.arrange([block], AREA)
    x, y = frames["b"][0] + lb.PAD, frames["b"][1] + lb.PAD
    assert controls["b", "f0"] == (x + 300, y + 10, 44, 120) and controls["b", "f1"] == (x + 20, y + 40, 60, 200)


def test_a_row_of_few_controls_takes_more_of_the_page_than_it_likes():
    _, controls, _ = lb.arrange([Block("clip", "source", (*faders(3), Control("mine", "fader", size=(50, 200))))], AREA)
    liked = lb.SIZES["fader"][1][0]
    assert [controls["clip", f"f{k}"][2] for k in range(3)] == [lb.ROOMY * liked] * 3
    assert controls["clip", "mine"][2] == 50                                    # but one the user sized
