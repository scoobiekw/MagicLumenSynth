"""A custom canvas size (scoobiekw/MagicLumenSynth#353): a projection rig needs a canvas of its
screen's shape (5000 x 1080, 5184 x 1080), not only the presets. Host.canvas_size checks one
(whole pixels, 1 to the most a side), /lumensynth/canvas <w> <h> sets it over OSC, and it is
kept in the patch, so the last patch reopens at it. The most is what the graphics card can draw, a
side (scoobiekw/MagicLumenSynth#970), and what a size costs in graphics memory is said. The menu's
Custom... and POST /api/canvas are in test_lumensynth_menu.py, test_lumensynth_app.py and
test_lumensynth_canvas_dialog.py."""
import math
import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
import moderngl  # noqa: E402
import numpy as np  # noqa: E402

from lumensynth import Host  # noqa: E402
from lumensynth import ManifestError  # noqa: E402
from lumensynth import host as host_module  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.graph import Graph  # noqa: E402
from lumensynth.host import CANVAS_ADDRESS  # noqa: E402
from lumensynth.host import MAX_CANVAS  # noqa: E402
from lumensynth.host import canvas_size  # noqa: E402

PATCH = {"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]}
CUSTOM = (200, 30)                  # no preset's shape: a wide strip, as a projector blend's


# --- The check (with no card to ask, the most is MAX_CANVAS)

@pytest.mark.parametrize("w, h, want", [
    (1, 1, (1, 1)), (MAX_CANVAS, MAX_CANVAS, (MAX_CANVAS, MAX_CANVAS)), (5184, 1080, (5184, 1080)),
    (5000.0, 1080.0, (5000, 1080)),             # a whole float, as OSC may send it
    ("5000", " 1080 ", (5000, 1080)),           # text, as an OSCQuery client or a form may send it
])
def test_a_canvas_is_whole_pixels_from_one_to_the_most_a_side(w, h, want):
    assert canvas_size(w, h) == want


@pytest.mark.parametrize("w, h", [
    (0, 1080), (1920, 0), (-5, 1080), (MAX_CANVAS + 1, 1080), (1920, MAX_CANVAS + 1),
    (1920.5, 1080), (True, 1080), (None, 1080), ("", 1080), ("wide", 1080), ("19.5", 1080),
    (math.nan, 1080), (math.inf, 1080), ([1920], 1080),
])
def test_a_canvas_that_isnt_one_says_why(w, h):
    with pytest.raises(ValueError, match="canvas"):
        canvas_size(w, h)


def test_text_that_isnt_a_number_is_named_as_typed():
    with pytest.raises(ValueError, match="'wide'"):
        canvas_size("wide", 1080)


def test_the_most_is_said_when_a_side_is_too_big():
    with pytest.raises(ValueError, match=f"1 to {MAX_CANVAS} px"):
        canvas_size(MAX_CANVAS + 1, 10)


# --- Over OSC (the frame thread's own, as the OSC server applies its batches)

@pytest.fixture(scope="module")
def ctx():
    ctx = standalone_context(330)
    yield ctx
    ctx.release()


def make_host(ctx):
    return Host((64, 36), ctx=ctx)


def frame(host):
    host.run_frame()
    return host.read_output("pattern1")


def test_osc_sets_a_custom_canvas_and_the_patch_runs_at_it(ctx):
    with make_host(ctx) as host:
        host.load_patch(PATCH)
        assert host.apply_control_message(CANVAS_ADDRESS, list(CUSTOM))
        assert host.patch()["canvas"] == list(CUSTOM) and host.size == CUSTOM
        assert frame(host).shape[:2] == (CUSTOM[1], CUSTOM[0])
        assert [i["id"] for i in host.patch()["instances"]] == ["pattern1"]   # the same patch


@pytest.mark.parametrize("args", [[], [100], [100, 30, 5], [0, 30], [1 << 20, 30], [100.5, 30],     # past any card's
                                  ["wide", 30], [True, 30]])
def test_a_canvas_message_that_isnt_one_changes_nothing(ctx, args, caplog):
    with make_host(ctx) as host:
        host.load_patch(PATCH)
        assert host.apply_control_message(CANVAS_ADDRESS, args) is False
        assert host.size == (64, 36) and frame(host).shape[:2] == (36, 64)
    assert CANVAS_ADDRESS in caplog.text


def test_a_canvas_message_from_another_thread_lands_at_the_next_frame(ctx):
    answers = []
    with make_host(ctx) as host:
        host.load_patch(PATCH)
        t = threading.Thread(target=lambda: answers.append(host.apply_control_message(CANVAS_ADDRESS, list(CUSTOM))))
        t.start()
        t.join()
        assert answers == [True] and host.size == (64, 36)
        assert frame(host).shape[:2] == (CUSTOM[1], CUSTOM[0]) and host.size == CUSTOM


def test_a_patch_loaded_after_a_canvas_message_keeps_its_own_canvas(ctx, tmp_path):
    (tmp_path / "show.json").write_text('{"format": 1, "canvas": [80, 40], "instances": []}', encoding="utf-8")
    with make_host(ctx) as host:
        host.load_patch(PATCH)
        for args in ((CANVAS_ADDRESS, list(CUSTOM)), ("/lumensynth/patch/load", [str(tmp_path / "show.json")])):
            t = threading.Thread(target=host.apply_control_message, args=args)
            t.start()
            t.join()
        host.run_frame()
        assert host.size == (80, 40)


# --- Kept like a preset size: in the patch, which reopens at start

def test_a_custom_canvas_is_kept_and_the_last_patch_reopens_at_it(ctx, tmp_path, monkeypatch):
    monkeypatch.setenv("LUMENSYNTH_CONFIG_DIR", str(tmp_path / "ours"))
    monkeypatch.setenv("MOIRE_CONFIG_DIR", str(tmp_path / "moire"))
    with make_host(ctx) as host:
        session = settings.Session(host, settings.config_dir())
        session.start()
        assert host.apply_control_message(CANVAS_ADDRESS, list(CUSTOM))
        session.close()
    with make_host(ctx) as host:
        session = settings.Session(host, settings.config_dir())
        session.start()
        assert host.size == CUSTOM and host.patch()["canvas"] == list(CUSTOM)
        session.close()


# --- The most is what the graphics card can draw (scoobiekw/MagicLumenSynth#970). Nothing here
# makes a texture at the card's limit: a stand-in card with a small one does.

def stand_in_card(monkeypatch, most):
    """The next hosts' card draws at most `most` px a side."""
    monkeypatch.setattr(host_module, "card_limit", lambda ctx: most)


def test_the_most_a_side_is_what_the_card_draws(ctx):
    with make_host(ctx) as host:
        assert host.max_canvas == ctx.info["GL_MAX_TEXTURE_SIZE"]


def test_a_canvas_at_the_cards_limit_is_taken_and_one_px_past_it_says_the_limit(ctx, monkeypatch, caplog):
    stand_in_card(monkeypatch, 300)
    with make_host(ctx) as host:
        host.load_patch(PATCH)
        assert host.apply_control_message(CANVAS_ADDRESS, [300, 30]) and host.size == (300, 30)
        assert host.apply_control_message(CANVAS_ADDRESS, [301, 30]) is False
        assert host.apply_control_message(CANVAS_ADDRESS, [30, 301]) is False
        assert host.size == (300, 30)
    assert "1 to 300 px a side, not 301 × 30" in caplog.text


def test_a_patch_whose_canvas_is_past_the_cards_limit_is_refused_in_words(ctx, monkeypatch):
    stand_in_card(monkeypatch, 300)
    with make_host(ctx) as host:
        host.load_patch(PATCH)
        with pytest.raises(ManifestError, match="301 × 30.*1 to 300 px a side"):
            host.load_patch({**PATCH, "canvas": [301, 30]})
        assert host.size == (64, 36) and frame(host).shape[:2] == (36, 64)   # the patch that ran still does


@pytest.mark.parametrize("quality, size, figure", [
    ("low", (5760, 1080), "47 MiB"), ("medium", (5760, 1080), "47 MiB"), ("high", (5760, 1080), "95 MiB"),
    ("medium", (16384, 2160), "270 MiB"), ("high", (16384, 2160), "540 MiB"), ("medium", (320, 180), "0.4 MiB"),
])
def test_what_one_picture_wire_of_a_size_holds_is_said_at_the_quality_in_use(ctx, quality, size, figure):
    with make_host(ctx) as host:
        host.set_quality({"level": quality})
        says = host.canvas_cost(size)["says"]
    assert figure in says and f"Quality {quality.title()}" in says, says


# Geometry reads Pattern; Solid stands idle, on no wire. A patch load draws every module, so the
# idle one's picture needs room too.
WIRED = {"format": 1, "instances": [{"id": "pattern1", "module": "pattern"},
                                    {"id": "geometry1", "module": "geometry", "params": {"flip_h": True}}],
         "wires": [{"from": ["pattern1", "picture"], "to": ["geometry1", "picture"]}]}
WITH_IDLE = {**WIRED, "instances": [*WIRED["instances"], {"id": "solid1", "module": "solid"}]}
BIGGER = (4000, 2000)           # 61 MiB a picture at Medium, never made here


def warning(ctx, patch, free, size=BIGGER, quality="medium"):
    """What the canvas dialog warns of for `size`, on a card with `free` bytes left."""
    with make_host(ctx) as host:
        host.set_quality({"level": quality})
        host.load_patch(patch)
        host.memory.free = free
        return host.canvas_cost(size)["warning"]


def test_a_size_the_patchs_pictures_wouldnt_fit_in_the_cards_free_memory_warns(ctx):
    said = warning(ctx, WIRED, free=300 << 20)
    assert said and "0.3 GB" in said and "You can still set it" in said, said
    assert warning(ctx, WIRED, free=4 << 30) is None


def test_nothing_is_warned_where_the_driver_doesnt_tell_what_is_free(ctx):
    assert warning(ctx, WIRED, free=None) is None


def test_no_size_no_bigger_than_the_canvas_now_is_warned_of(ctx):
    assert warning(ctx, WIRED, free=0, size=(64, 36)) is None
    assert warning(ctx, WIRED, free=0, size=(36, 64)) is None
    assert warning(ctx, WIRED, free=0, size=(65, 36))


def test_every_modules_pictures_count_an_idle_ones_too(ctx):
    with make_host(ctx) as host:
        host.set_quality({"level": "medium"})
        host.load_patch(WIRED)
        wired = host.graph.canvas_bytes(BIGGER)
        host.load_patch(WITH_IDLE)
        assert host.graph.canvas_bytes(BIGGER) == wired + BIGGER[0] * BIGGER[1] * 4 * 2


def test_high_says_medium_needs_half(ctx):
    assert "Medium" in warning(ctx, WIRED, free=0, quality="high")
    assert "Medium" not in warning(ctx, WIRED, free=0, quality="medium")


def test_a_canvas_warned_of_is_still_set(ctx):
    with make_host(ctx) as host:
        host.load_patch(WIRED)
        host.memory.free = 0
        assert host.canvas_cost(CUSTOM)["warning"]
        assert host.apply_control_message(CANVAS_ADDRESS, list(CUSTOM)) and host.size == CUSTOM


def test_a_small_patch_draws_right_at_16384_by_1080(ctx):
    """A real canvas twice the old most, on a card that draws it: Geometry's flip of a Pattern is
    the Pattern's mirror image, out to the far edge."""
    wide = (16384, 1080)
    if ctx.info["GL_MAX_TEXTURE_SIZE"] < wide[0]:
        pytest.skip("this card draws no 16384 px")
    if "llvmpipe" in ctx.info["GL_RENDERER"]:
        pytest.skip("software GL: too slow at this size")
    with make_host(ctx) as host:
        host.set_quality({"level": "medium"})
        host.memory.look()
        if host.memory.free is not None and host.memory.free < 2 << 30:
            pytest.skip("under 2 GB free on the graphics card")
        host.load_patch({**WIRED, "canvas": list(wide)})
        host.run_frame()
        source, flipped = host.read_output("pattern1"), host.read_output("geometry1")
    assert source.shape[:2] == flipped.shape[:2] == (wide[1], wide[0])
    edge = source[:, -1024:]                # lines out to the far edge
    assert edge.max() > 0.5 and edge.min() < 0.5
    assert np.abs(flipped[::8] - source[::8, ::-1]).mean() < 0.02


def test_spare_textures_of_the_old_size_dont_count_as_room(ctx, monkeypatch):
    with make_host(ctx) as host:
        host.set_quality({"level": "medium"})
        host.load_patch(WIRED)
        host.memory.free = 300 << 20
        monkeypatch.setattr(type(host.pool), "spare_bytes", property(lambda self: 1 << 30))
        assert host.canvas_cost(BIGGER)["warning"]          # no picture of BIGGER can be one of them


def test_a_canvas_the_card_has_no_room_for_leaves_the_patch_running(ctx, tmp_path, monkeypatch, caplog):
    """A warned-of size is still set, so the card may have no room for it: over OSC, on the frame
    thread, the next frame too, and a patch loaded over OSC."""
    def no_room(*args, **kwargs):
        raise moderngl.Error("cannot create texture")

    (tmp_path / "wide.json").write_text('{"format": 1, "canvas": [80, 40], "instances": []}', encoding="utf-8")
    with make_host(ctx) as host:
        host.load_patch(PATCH)
        monkeypatch.setattr(Graph, "warm_up", no_room)
        assert host.apply_control_message(CANVAS_ADDRESS, list(CUSTOM)) is False
        for args in ((CANVAS_ADDRESS, list(CUSTOM)), ("/lumensynth/patch/load", [str(tmp_path / "wide.json")])):
            t = threading.Thread(target=host.apply_control_message, args=args)
            t.start()
            t.join()
            assert frame(host).shape[:2] == (36, 64) and host.size == (64, 36)
    assert "cannot create texture" in caplog.text
