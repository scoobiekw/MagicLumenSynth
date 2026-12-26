"""The launch note that 0.4 spells its OSC addresses the American way (address_note.py): for a
performer who comes from an earlier version, until dismissed or until 0.3's addresses are sent."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import address_note  # noqa: E402
from lumensynth import settings  # noqa: E402


@pytest.fixture
def upgraded(tmp_path):
    """The settings folder of someone who played an earlier version."""
    (tmp_path / settings.LAST_PATCH).write_text("{}", encoding="utf-8")
    address_note.settle(str(tmp_path))
    return str(tmp_path)


def test_someone_who_upgrades_sees_it_until_it_is_dismissed(upgraded):
    shown = address_note.note(upgraded)["text"]
    assert "0.3" in shown and "follow" in shown
    address_note.settle(upgraded)                               # the next start
    assert address_note.note(upgraded) is not None
    address_note.dismiss(upgraded)
    address_note.settle(upgraded)
    assert address_note.note(upgraded) is None


def test_a_new_install_never_sees_it(tmp_path):
    address_note.settle(str(tmp_path))
    (tmp_path / settings.LAST_PATCH).write_text("{}", encoding="utf-8")     # its first run kept a patch
    address_note.settle(str(tmp_path))
    assert address_note.note(str(tmp_path)) is None


def test_it_is_not_shown_while_the_old_addresses_are_sent(upgraded):
    settings.write_osc_names(upgraded, {"use_0_3": True})
    assert address_note.note(upgraded) is None


def test_a_damaged_file_shows_it_again(upgraded):
    with open(os.path.join(upgraded, address_note.FILE), "w", encoding="utf-8") as f:
        f.write("not json")
    assert address_note.note(upgraded) is not None
