"""Edit on the output, and the test card (#68, spec #64 stories 39, 40 and 45), through the
headless Host seam.

A Mapping's `edit` toggle draws every surface's outline (its corner pin, `to`) and a handle on
each corner into its own output, so they show wherever the output goes (its send and its
projector window); the surface the editor pane has selected (the `map_select` edit) is drawn in
another colour, over the others. `test_card` draws a test card (grid, circles, colour bars, the
Mapping's name and output size) in place of the picture, under the edit overlay. Both are
ordinary parameters: OSC and MIDI learn reach them.

Worked example: a 120 x 120 output with one surface pinned onto the middle, corners at 0.25 and
0.75, puts its outline on pixel columns and rows 30 and 90 (a line 2 px wide, 1 px each side of
the edge, at outputs up to 1080 px) and a handle 20 px square on each corner, so the pixel at
(34, 34) is inside the top-left handle and (44, 44) is inside the surface but off every line and
handle. The picture is an opaque black Swatch, so the overlay is whatever isn't black."""
import os
import sys

import numpy as np
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host, services  # noqa: E402
from lumensynth.manifest import MODULES_DIR  # noqa: E402
from test_lumensynth_mapping import Senders, mapped, surfaces, where  # noqa: E402

TEST_MODULES = os.path.join(ROOT, "tests", "lumensynth_modules")
S = 120
BLACK = ("swatch", {})
MIDDLE = [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]]
LEFT = [[0.1, 0.1], [0.45, 0.1], [0.45, 0.9], [0.1, 0.9]]
RIGHT = [[0.55, 0.1], [0.9, 0.1], [0.9, 0.9], [0.55, 0.9]]


@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


@pytest.fixture
def host(ctx, tmp_path):
    with Host((S, S), ctx=ctx, module_dirs=[MODULES_DIR, TEST_MODULES], senders=Senders(),
              folder=str(tmp_path)) as h:
        yield h


def frame(host):
    host.run_frame()
    return host.sent_frame("map1")


def lit(f, row, col):
    """Whether the overlay is drawn at a pixel (the picture there is opaque black)."""
    return int(f[row, col, :3].max()) > 100


def middle(host, **params):
    host.load_patch(mapped(surfaces({"to": MIDDLE}), inputs=(BLACK,), **params))


# --- Edit mode

def test_edit_mode_draws_outlines_and_handles_at_the_surfaces_output_positions(host):
    middle(host)
    off = frame(host)
    assert not any(lit(off, r, c) for r, c in ((60, 30), (34, 34), (30, 60)))     # only in edit mode
    assert host.apply_control_message("/lumensynth/map1/edit", [1])
    on = frame(host)
    for r, c in ((60, 29), (60, 30), (60, 89), (60, 90), (29, 60), (90, 60)):       # the four edges
        assert lit(on, r, c), (r, c)
    for r, c in ((34, 34), (34, 85), (85, 85), (85, 34)):                            # the four handles
        assert lit(on, r, c), (r, c)
    for r, c in ((60, 60), (44, 44), (60, 10), (10, 60), (60, 110)):                 # inside, outside
        assert not lit(on, r, c), (r, c)
    host.apply_control_message("/lumensynth/map1/edit", [0])
    assert np.array_equal(frame(host), off)


def test_the_outline_follows_a_corner_moved_over_osc(host):
    middle(host, edit=True)
    host.apply_control_message("/lumensynth/map1/surface/surface1/corner/1", [0.1, 0.1])
    f = frame(host)
    assert lit(f, 16, 16)                       # the top-left handle, at (12, 12) px now
    assert not lit(f, 34, 34)


def test_the_selected_surface_is_highlighted_over_the_others(host):
    host.load_patch(mapped(surfaces({"to": LEFT}, {"to": RIGHT}), inputs=(BLACK,), edit=True))
    left_edge, right_edge = (60, 12), (60, 66)          # x = 0.1 and 0.55 of 120 px
    plain = frame(host)
    assert np.array_equal(plain[left_edge], plain[right_edge])      # nothing selected: alike
    host.apply_edits([{"op": "map_select", "id": "map1", "surface": "surface2"}])
    assert host.mapping("map1")["selected"] == "surface2"
    picked = frame(host)
    assert lit(picked, *right_edge) and not np.array_equal(picked[left_edge], picked[right_edge])
    assert np.array_equal(picked[left_edge], plain[left_edge])
    host.apply_edits([{"op": "map_select", "id": "map1", "surface": "surface1"}])
    swapped = frame(host)
    assert np.array_equal(swapped[left_edge], picked[right_edge])
    assert np.array_equal(swapped[right_edge], plain[right_edge])
    host.apply_edits([{"op": "map_select", "id": "map1", "surface": None}])
    assert np.array_equal(frame(host), plain)


def test_selecting_changes_nothing_else(host):
    host.load_patch(mapped(surfaces({"to": LEFT}, {"to": RIGHT}), inputs=(BLACK,)))
    before = host.patch()
    plain = frame(host)
    host.apply_edits([{"op": "map_select", "id": "map1", "surface": "surface2"}])
    assert np.array_equal(frame(host), plain)           # only drawn in edit mode
    assert host.patch() == before                       # not in the patch
    host.apply_edits([{"op": "map_undo", "id": "map1"}])
    assert host.patch() == before                       # and not an undo step
    with pytest.raises(ValueError):
        host.apply_edits([{"op": "map_select", "id": "map1", "surface": "nowhere"}])
    host.apply_edits([{"op": "map_remove", "id": "map1", "surface": "surface2"}])
    assert host.mapping("map1")["selected"] is None     # a removed surface isn't selected


def test_blackout_keeps_the_edit_overlay(host):
    middle(host, edit=True, blackout=True, test_card=True)
    f = frame(host)
    assert lit(f, 60, 30) and lit(f, 34, 34)
    assert int(f[60, 60, 3]) == 0                       # the picture (the test card too) is gone


# --- The test card

def card(host, **params):
    host.load_patch(mapped(inputs=(BLACK,), test_card=True, **params))
    return frame(host)


def test_the_test_card_replaces_the_picture_only_while_on(host):
    host.load_patch(mapped())                           # Markers
    picture = frame(host)
    host.apply_control_message("/lumensynth/map1/test_card", [1])
    on = frame(host)
    assert (on[..., 3] == 255).all()                    # the whole output, opaque
    assert not np.array_equal(on, picture)
    for colour in ("red", "green", "blue", "yellow", "magenta", "cyan"):     # its colour bars
        assert where(on, colour) is not None, colour
    host.apply_control_message("/lumensynth/map1/test_card", [0])
    assert np.array_equal(frame(host), picture)
    assert np.array_equal(card(host), on)               # whatever the picture is


def text_band(a, b):
    """The rows two cards of one size differ on."""
    rows = np.nonzero(np.any(a != b, axis=(1, 2)))[0]
    return rows.min(), rows.max()


def test_the_test_card_shows_the_mappings_name(host):
    named = card(host)
    host.apply_edits([{"op": "rename", "id": "map1", "name": "Left wall"}])
    renamed = frame(host)
    top, bottom = text_band(named, renamed)
    assert top > 0 and bottom < S - 1 and bottom - top < S / 3     # only its name's line


def plate(f):
    """The width of the black plate the label sits on (the card's only black), in px."""
    dark = np.nonzero(f[..., :3].max(axis=-1) < 40)
    return dark[1].max() - dark[1].min() + 1


def test_the_test_card_shows_the_output_size(host):
    short = card(host, width=120, height=120)           # "120 x 120"
    long = card(host, width=1200, height=120)           # "1200 x 120": a digit more, same lettering
    assert plate(long) > plate(short)


def test_edit_mode_draws_over_the_test_card(host):
    host.load_patch(mapped(surfaces({"to": MIDDLE}), inputs=(BLACK,), test_card=True))
    under = frame(host)
    host.apply_control_message("/lumensynth/map1/edit", [1])
    over = frame(host)
    assert not np.array_equal(over[34, 34], under[34, 34])     # a handle on top
    assert np.array_equal(over[5, 5], under[5, 5])              # the card elsewhere


# --- Control

@pytest.mark.parametrize("toggle", ["edit", "test_card"])
def test_both_toggles_take_midi_learn(host, toggle):
    middle(host)
    target = f"/lumensynth/map1/{toggle}"
    host.midi_map.learn(target)
    host.midi_map.message("usb_midi", 0xB0, 20, 127)    # the CC that moves binds it
    host.midi_map.message("usb_midi", 0xB0, 20, 127)    # and then sets it
    assert dict(host.controls())[target] == [1]
    assert lit(frame(host), 34, 34) or toggle == "test_card"
    host.midi_map.message("usb_midi", 0xB0, 20, 0)
    assert dict(host.controls())[target] == [0]


def test_a_failed_batch_leaves_the_selection_as_it_was(host):
    host.load_patch(mapped(surfaces({"to": LEFT}, {"to": RIGHT}), inputs=(BLACK,)))
    host.apply_edits([{"op": "map_select", "id": "map1", "surface": "surface1"}])
    with pytest.raises(ValueError):
        host.apply_edits([{"op": "map_select", "id": "map1", "surface": "surface2"},
                          {"op": "map_remove", "id": "map1", "surface": "nowhere"}])
    assert host.mapping("map1")["selected"] == "surface1"


def test_a_test_card_past_its_drawing_size_still_fills_the_output(host, monkeypatch):
    monkeypatch.setattr(services, "CARD_MAX", 60)       # drawn at 60 px, shown at 120
    f = card(host)
    assert (f[..., 3] == 255).all()
    for colour in ("red", "blue"):
        assert where(f, colour) is not None, colour
