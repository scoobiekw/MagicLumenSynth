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
                  title=r.choice(["", "Color"]), arrange=r.choice([lb.ROW, lb.COLUMN, lb.GRID]), size=r.choice(list(lb.SHARES)), priority=r.randint(0, 3),
                  columns=r.choice([0, 0, 2, 3]), bare=r.random() < 0.3, button_in=r.choice(["", "b0", "b1"]))
            for b in range(r.randint(1, 7))]


@pytest.mark.parametrize("area", [AREA, (0, 56, 1024, 704), (10, 10, 600, 500)])
@pytest.mark.parametrize("seed", range(60))
def test_any_page_is_laid_out_whole_apart_and_playable(seed, area):
    blocks = some_blocks(seed)
    frames, controls, popouts = lb.arrange(blocks, area)
    assert set(frames) == {b.id for b in blocks}                                # nothing is left out
    assert set(controls) == {(b.id, c.id) for b in blocks if b.id not in popouts for c in b.controls}
    on = {b.id for b in blocks if b.id not in popouts}
    hosted = {b.id: b.button_in for b in blocks if b.id in popouts and b.button_in in on}      # its button stands in that Block
    ends = [f for bid, f in frames.items() if bid not in hosted]
    assert all(within(f, area) for f in ends) and not any(overlap(a, b) for i, a in enumerate(ends) for b in ends[:i])
    for bid, host in hosted.items():
        assert within(frames[bid], frames[host]) and frames[bid][2] >= lb.BUTTON[0] and frames[bid][3] >= lb.BUTTON[1]
        assert not any(overlap(frames[bid], f) for (b, _), f in controls.items() if b == host)
    for b in blocks:
        mine = [(c, controls[b.id, c.id]) for c in b.controls if b.id not in popouts]
        assert all(within(f, frames[b.id]) for _, f in mine)
        assert not any(overlap(f, g) for i, (_, f) in enumerate(mine) for _, g in mine[:i])
        assert all(f[2] >= c.sizes()[0][0] and f[3] >= c.sizes()[0][1] for c, f in mine)       # big enough to touch


def test_the_least_important_block_gives_way_as_a_popout():
    blocks = [Block("play", "source", faders(10), priority=2), Block("colors", "source", (Control("a", "color"), Control("b", "color")), priority=0),
              Block("move", "source", (Control("xy", "xy"),), priority=1)]
    frames, controls, popouts = lb.arrange(blocks, AREA)
    assert popouts == ["colors"] and frames["colors"][2] >= lb.BUTTON[0] and frames["colors"][3] == lb.BUTTON[1]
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


def test_a_popouts_button_stands_with_the_controls_of_the_block_it_names():
    blocks = [Block("play", "source", faders(14), priority=2), Block("pick", "source", (Control("loop", "choice", steps=9),), size="small", priority=3),
              Block("colors", "source", (Control("a", "color"), Control("b", "color")), title="Colors", button_in="pick")]
    frames, controls, popouts = lb.arrange(blocks, AREA)
    assert popouts == ["colors"] and within(frames["colors"], frames["pick"])
    assert frames["colors"][1] > controls["pick", "loop"][1]                    # under it, no column of its own
    alone = lb.arrange([blocks[0], dataclasses.replace(blocks[1], controls=()), blocks[2]], AREA)
    assert alone[2] == ["colors"] and within(alone[0]["colors"], alone[0]["pick"])      # with nothing else in it


def test_a_grid_of_so_many_columns_fills_its_width_evenly():
    grid = Block("sources", "picks:m", tuple(Control(f"s{k}", "button") for k in range(12)), arrange=lb.GRID, columns=5, bare=True)
    _, controls, _ = lb.arrange([grid], (0, 0, 1008, 300))
    lines = sorted({f[1] for f in controls.values()})
    assert len(lines) == 3 and len({f[2] for f in controls.values()}) == 1
    assert controls["sources", "s4"][0] + controls["sources", "s4"][2] >= 1008 - 4 and controls["sources", "s5"][0] == 0


def test_a_block_that_fills_has_its_band_to_itself_and_height_goes_to_what_can_use_it():
    buttons = Block("sources", "picks:m", tuple(Control(f"s{k}", "button") for k in range(3)), arrange=lb.GRID, columns=3, size=lb.FILL)
    frames, controls, _ = lb.arrange([buttons, Block("play", "source", faders(2))], (0, 0, 1008, 600))
    assert frames["play"][1] >= frames["sources"][1] + frames["sources"][3] and frames["sources"][2] == 1008
    assert controls["sources", "s0"][3] == lb.SIZES["button"][1][1]             # as tall as a button likes, no more
    assert frames["play"][1] + frames["play"][3] == 600


def test_width_goes_to_each_control_as_it_likes():
    _, controls, _ = lb.arrange([Block("b", "source", (*faders(12), Control("xy", "xy")))], AREA)
    grown = {cid: f[2] - lb.SIZES["xy" if cid == "xy" else "fader"][0][0] for (_, cid), f in controls.items()}
    assert grown["xy"] > 4 * grown["f0"] > 0                                    # a pad wants more of it than a fader


def test_a_page_with_room_takes_more_of_the_sources_controls_the_most_useful_first():
    clip = [Block("play", "source", faders(3), size="large", priority=2), Block("pick", "source", size="small", priority=3)]
    spare = [("play", Control("in", "fader")), ("pick", Control("loop", "choice", steps=3)), *(("play", Control(f"more{k}", "fader")) for k in range(40))]
    full = lb.filled(clip, spare, AREA)
    assert [c.id for c in full[0].controls[:4]] == ["f0", "f1", "f2", "in"] and [c.id for c in full[1].controls] == ["loop"]
    added = [c.id for c in full[0].controls[4:]]
    assert 3 < len(added) < 40 and added == [f"more{k}" for k in range(len(added))]
    _, controls, popouts = lb.arrange(full, AREA)
    least, liked, _ = Control("f", "fader").sizes()
    assert not popouts and all(f[2] >= least[0] + lb.EASE * (liked[0] - least[0]) - 1 for (b, _), f in controls.items() if b == "play")


def test_filling_a_page_neither_opens_nor_grows_a_popout_and_leaves_a_full_page_alone():
    crowded = [Block("play", "source", faders(17), size="large", priority=2), Block("colors", "source", (Control("a", "color"),))]
    full = lb.filled(crowded, [("play", Control("x", "fader")), ("colors", Control("c", "color"))], AREA)
    assert [b.controls for b in full] == [b.controls for b in crowded]
    assert lb.arrange(full, AREA)[2] == lb.arrange(crowded, AREA)[2] == ["colors"]


def test_a_block_too_big_for_the_page_is_cut_into_ones_that_fit():
    parts = lb.cut(Block("play", "source", faders(50), title="", priority=2), AREA)
    assert [c.id for b in parts for c in b.controls] == [f"f{k}" for k in range(50)] and len({b.id for b in parts}) == len(parts) == 3
    assert [b.priority for b in parts] == sorted((b.priority for b in parts), reverse=True)     # the first stays longest
    assert all(not lb.arrange([b], AREA)[2] for b in parts)
    frames, _, popouts = lb.arrange(parts, AREA)
    assert popouts and "play" not in popouts and set(frames) == {b.id for b in parts}
    small = Block("play", "source", faders(5))
    assert lb.cut(small, AREA) == [small]


def test_a_page_of_blocks_with_nothing_in_them_is_empty_and_can_be_filled():
    empty = [Block("play", "source"), Block("colors", "source", show=lb.POPOUT)]
    assert lb.arrange(empty, AREA) == ({}, {}, []) == lb.arrange([], AREA)
    assert [c.id for c in lb.filled(empty, [("play", c) for c in faders(3)], AREA)[0].controls] == ["f0", "f1", "f2"]


def test_a_control_has_room_for_its_name_a_fader_as_far_as_the_page_has_it():
    named = Block("b", "source", (Control("a", "fader", letters=4), Control("b", "fader", letters=16), Control("c", "button", letters=16)))
    _, controls, _ = lb.arrange([named], AREA)
    assert controls["b", "b"][2] > controls["b", "a"][2] and controls["b", "c"][2] >= 7 * 16
    _, controls, _ = lb.arrange([Block("b", "source", tuple(Control(f"f{k}", "fader", letters=30) for k in range(19)))], AREA)
    assert all(44 <= f[2] < 50 for f in controls.values())
