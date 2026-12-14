"""A custom canvas size (scoobiekw/MagicLumenSynth#353): a projection rig needs a canvas of its
screen's shape (5000 x 1080, 5184 x 1080), not only the presets. Host.canvas_size checks one
(1 to MAX_CANVAS px a side, whole pixels), /lumensynth/canvas <w> <h> sets it over OSC, and it is
kept in the patch, so the last patch reopens at it. The menu's Custom... and POST /api/canvas
are in test_lumensynth_menu.py and test_lumensynth_app.py."""
import math
import os
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from gl_context import standalone_context  # noqa: E402

pytest.importorskip("moderngl")
from lumensynth import Host  # noqa: E402
from lumensynth import settings  # noqa: E402
from lumensynth.host import CANVAS_ADDRESS  # noqa: E402
from lumensynth.host import MAX_CANVAS  # noqa: E402
from lumensynth.host import canvas_size  # noqa: E402

PATCH = {"format": 1, "instances": [{"id": "pattern1", "module": "pattern"}]}
CUSTOM = (200, 30)                  # no preset's shape: a wide strip, as a projector blend's


# --- The check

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


@pytest.mark.parametrize("args", [[], [100], [100, 30, 5], [0, 30], [MAX_CANVAS + 1, 30], [100.5, 30],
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
