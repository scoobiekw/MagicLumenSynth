"""The first-run note (scoobiekw/MagicLumenSynth#410): one line, under the menu bar, telling a
newcomer where the picture goes and where the TouchOSC layout is, until they dismiss it.

    note(folder, platform=None) -> {"text"} or None (dismissed)
    dismiss(folder)                 keeps it dismissed (first_run.json in the settings folder)
    settle(folder)                  at start: a settings folder from before the note, which
                                    already has a last patch, never shows it (that performer has
                                    a patch of their own, and may send under another name)

The sender's name is the starter rig's Video Out's (rig.py), and the system the one Video Out
sends over on this platform (sends.video_system): Spout on Windows, Syphon on macOS; elsewhere
neither, so the note says NDI Out is the way out there. The menu item is menu.py's own label.
"""
import functools
import os
import sys

from . import menu
from . import rig
from . import settings
from .sends import SYSTEMS
from .sends import video_system
from .store import read_json
from .store import write_json

FILE = "first_run.json"        # {"dismissed": bool}, in the settings folder


@functools.cache
def starter_sender():
    """The name the starter rig's Video Out sends under."""
    out = next(i for i in rig.starter()["instances"] if i["module"] == "video_out")
    return out["params"]["sender"]


def text(platform=None):
    """The note's line for `platform` (sys.platform by default)."""
    platform = platform or sys.platform
    system = video_system(platform)
    if system == "spout" and platform != "win32":
        where = "Video Out sends over Spout (Windows) or Syphon (macOS), neither here: NDI Out sends over NDI"
    else:
        where = f"Your picture goes out over {SYSTEMS[system]} as {starter_sender()}"
    return f"{where} · File > {menu.TOUCHOSC_STARTER_LABEL}"


def dismissed(folder):
    try:
        return bool(read_json(os.path.join(folder, FILE), {}).get("dismissed"))
    except (OSError, ValueError):
        return False            # a damaged file: show it again rather than never


def note(folder, platform=None):
    """{"text"}, or None once it is dismissed."""
    return None if dismissed(folder) else {"text": text(platform)}


def dismiss(folder):
    """Raises OSError if it can't be kept."""
    write_json(os.path.join(folder, FILE), {"dismissed": True})


def settle(folder):
    """At start, before the last patch is first written: a settings folder with no first_run.json
    gets one, dismissed if the folder already has a last patch (one from before the note, whose
    performer is past their first run), else not (a first run: the note shows until dismissed)."""
    path = os.path.join(folder, FILE)
    if os.path.exists(path):
        return
    try:
        write_json(path, {"dismissed": os.path.exists(os.path.join(folder, settings.LAST_PATCH))})
    except OSError:
        pass                    # the note shows (no file), and its Got it tries again
