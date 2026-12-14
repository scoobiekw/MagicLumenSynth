"""The first-run note (first_run.py, scoobiekw/MagicLumenSynth#410): where the picture goes and
where the TouchOSC layout is, until dismissed. The App serves it in /api/config and takes
POST /api/first_run/dismiss (test_lumensynth_app.py)."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import first_run  # noqa: E402
from lumensynth import menu  # noqa: E402
from lumensynth import rig  # noqa: E402
from lumensynth import settings  # noqa: E402


def file_menu():
    return menu.build("main", {})["menus"][0]["items"]


def test_a_fresh_settings_folder_shows_the_note_and_dismissing_keeps_it_away(tmp_path):
    shown = first_run.note(str(tmp_path), "win32")
    assert shown == {"text": "Your picture goes out over Spout as Magic LumenSynth"
                             " · File > Download TouchOSC layout (starter rig)"}
    first_run.dismiss(str(tmp_path))
    assert first_run.note(str(tmp_path), "win32") is None
    assert first_run.note(str(tmp_path), "darwin") is None      # kept in the folder, not per platform


def test_it_names_the_starter_rigs_sender_and_the_file_menus_item():
    video_out = next(i for i in rig.starter()["instances"] if i["module"] == "video_out")
    assert first_run.starter_sender() == video_out["params"]["sender"]
    assert any(i.get("label") == menu.TOUCHOSC_STARTER_LABEL and i.get("action") == "download"
               for i in file_menu())
    assert menu.TOUCHOSC_STARTER_LABEL in first_run.text("win32")


def test_it_says_what_applies_on_each_platform():
    assert "over Syphon as Magic LumenSynth" in first_run.text("darwin")
    linux = first_run.text("linux")
    assert "Spout" in linux and "Syphon" in linux and "NDI Out" in linux and "goes out over" not in linux


def test_a_settings_folder_from_before_the_note_never_shows_it_and_a_fresh_one_does(tmp_path):
    old, fresh = tmp_path / "old", tmp_path / "fresh"
    old.mkdir()
    fresh.mkdir()
    (old / settings.LAST_PATCH).write_text("{}", encoding="utf-8")
    first_run.settle(str(old))
    first_run.settle(str(fresh))
    assert first_run.note(str(old), "win32") is None
    assert first_run.note(str(fresh), "win32") is not None
    (fresh / settings.LAST_PATCH).write_text("{}", encoding="utf-8")    # its first run kept a patch:
    first_run.settle(str(fresh))                                        # the note stays until dismissed
    assert first_run.note(str(fresh), "win32") is not None


def test_a_damaged_file_shows_the_note_again(tmp_path):
    (tmp_path / first_run.FILE).write_text("not json", encoding="utf-8")
    assert first_run.note(str(tmp_path), "win32") is not None
