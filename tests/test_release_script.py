"""release.ps1's checks that run before it touches git or GitHub (#60).

Every MagicLumenSynth release's notes carry a macOS line, "checked by a Mac tester" or "not yet
checked on a Mac" (spec #47, story 92), so the script refuses to go on without one. These runs
stop at that check: nothing is committed, built or published.
"""
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")

pytestmark = pytest.mark.skipif(sys.platform != "win32" or not POWERSHELL, reason="release.ps1 runs on Windows")


def _release(tmp_path, *args):
    notes = tmp_path / "notes.md"
    notes.write_text("Notes.\n", encoding="utf-8")
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-File", os.path.join(ROOT, "release.ps1"), "-Version", "0.1.0", "-Notes", str(notes), *args],
                          cwd=ROOT, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)


def test_refuses_a_magiclumensynth_release_without_a_macos_line(tmp_path):
    done = _release(tmp_path)

    assert done.returncode == 1, done.stdout + done.stderr
    assert "macOS line" in done.stdout
    assert "Waiting for the Tests run" not in done.stdout


def test_refuses_a_macos_line_that_isnt_one_of_the_two(tmp_path):
    done = _release(tmp_path, "-MacOS", "probably fine")

    assert done.returncode == 1, done.stdout + done.stderr
    assert "macOS line" in done.stdout


def test_draft_notes_runs_the_draft_tool_and_never_overwrites_notes(tmp_path):
    notes = tmp_path / "notes.md"
    notes.write_text("Written by hand.\n", encoding="utf-8")
    done = subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-File", os.path.join(ROOT, "release.ps1"), "-DraftNotes", "-Notes", str(notes)],
                          cwd=ROOT, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)

    assert done.returncode == 1, done.stdout + done.stderr
    assert "already exists" in done.stdout + done.stderr
    assert notes.read_text(encoding="utf-8") == "Written by hand.\n"
