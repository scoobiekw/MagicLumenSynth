"""release.ps1's checks that run before it touches git or GitHub (#60, #233).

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


# Local main level with origin/main (#233): a copy of release.ps1 runs in a throwaway repository whose
# "origin" is a bare one beside it, so the checks' git fetch and compare never reach GitHub.
def _git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
                   cwd=cwd, check=True, capture_output=True)


def _commit(repo, name):
    (repo / name).write_text(name, encoding="utf-8")
    _git(repo, "add", name)
    _git(repo, "commit", "-q", "-m", name)


@pytest.fixture
def repos(tmp_path):
    origin, work = tmp_path / "origin.git", tmp_path / "work"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    _git(tmp_path, "clone", "-q", str(origin), str(work))
    _git(work, "checkout", "-q", "-B", "main")
    shutil.copy(os.path.join(ROOT, "release.ps1"), work / "release.ps1")
    _git(work, "add", "release.ps1")
    _git(work, "commit", "-q", "-m", "release.ps1")
    _git(work, "push", "-q", "origin", "main")
    return origin, work


def _release_in(work, tmp_path):
    notes = tmp_path / "notes.md"
    notes.write_text("Notes.\n", encoding="utf-8")
    # -DryRun: the level check runs in a dry run too. No lumensynth\version.py here, so a run that passes
    # the checks stops at the Version step, before CI, a build or GitHub.
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-File", str(work / "release.ps1"), "-Version", "0.1.0", "-Notes", str(notes),
                           "-MacOS", "unchecked", "-DryRun"],
                          cwd=work, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)


def test_refuses_a_main_behind_origin(repos, tmp_path):
    origin, work = repos
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(origin), str(other))
    _commit(other, "elsewhere.txt")
    _git(other, "push", "-q", "origin", "main")

    done = _release_in(work, tmp_path)

    assert done.returncode == 1, done.stdout + done.stderr
    assert "main is behind origin/main by 1 commit(s): git pull --ff-only first." in done.stdout
    assert "==> Version" not in done.stdout


def test_refuses_a_main_ahead_of_origin_and_names_the_commits(repos, tmp_path):
    _, work = repos
    _commit(work, "unpushed.txt")

    done = _release_in(work, tmp_path)

    assert done.returncode == 1, done.stdout + done.stderr
    assert "main has commits not on origin/main" in done.stdout
    assert "unpushed.txt" in done.stdout
    assert "==> Version" not in done.stdout


def test_refuses_a_main_that_has_diverged_from_origin(repos, tmp_path):
    origin, work = repos
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(origin), str(other))
    _commit(other, "elsewhere.txt")
    _git(other, "push", "-q", "origin", "main")
    _commit(work, "unpushed.txt")

    done = _release_in(work, tmp_path)

    assert done.returncode == 1, done.stdout + done.stderr
    assert "main has commits not on origin/main" in done.stdout
    assert "unpushed.txt" in done.stdout


def test_a_main_level_with_origin_passes_the_checks(repos, tmp_path):
    _, work = repos

    done = _release_in(work, tmp_path)

    assert "origin/main" not in done.stdout, done.stdout + done.stderr
    assert "==> Version" in done.stdout, done.stdout + done.stderr
