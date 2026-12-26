"""The launch note that 0.4 spells its OSC addresses the American way: under the menu bar, for a
performer who comes from an earlier version, whose TouchOSC layout or other controller may no
longer follow the app everywhere (old_names.py), until they dismiss it.

    note(folder) -> {"text"} or None (dismissed, a new install, or 0.3's addresses are sent)
    dismiss(folder)     keeps it dismissed (address_note.json in the settings folder)
    settle(folder)      at start: only a settings folder that already has a last patch shows it

The page adds a button to the setting (File > Settings > Connections > OSC addresses).
"""
import os

from . import settings
from .store import read_json
from .store import write_json

FILE = "address_note.json"     # {"dismissed": bool}, in the settings folder
TEXT = ("New in 0.4: OSC addresses use American spelling (center_x, not centre_x). A TouchOSC layout or other controller "
        "set up for 0.3 still works, but some of its faders won't follow the app. Load its layout again, or keep using the old addresses.")


def dismissed(folder):
    try:
        return bool(read_json(os.path.join(folder, FILE), {}).get("dismissed"))
    except (OSError, ValueError):
        return False            # a damaged file: show it again rather than never


def note(folder):
    return None if dismissed(folder) or settings.read_osc_names(folder)["use_0_3"] else {"text": TEXT}


def dismiss(folder):
    """Raises OSError if it can't be kept."""
    write_json(os.path.join(folder, FILE), {"dismissed": True})


def settle(folder):
    """At start, before the last patch is first written: a folder with no address_note.json gets
    one, dismissed unless the folder already has a last patch."""
    path = os.path.join(folder, FILE)
    if os.path.exists(path):
        return
    try:
        write_json(path, {"dismissed": not os.path.exists(os.path.join(folder, settings.LAST_PATCH))})
    except OSError:
        pass                    # the note shows (no file), and its Got it tries again
