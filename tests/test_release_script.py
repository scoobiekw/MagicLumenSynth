"""release.ps1's checks that run before it touches git or GitHub (#60, #233).

Every MagicLumenSynth release's notes carry a macOS line, "checked by a Mac tester" or "not yet
checked on a Mac" (spec #47, story 92), so the script refuses to go on without one. These runs
stop at that check: nothing is committed, built or published.
"""
import json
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


# A Tests run that ends without passing (the 0.2.34 release's retro): a stand-in for gh on PATH answers the calls
# the dry run makes, so release.ps1 reaches its CI wait without GitHub. Its `run watch` fails, as a
# cancelled or failed run does; with FAKE_GH_PUSH it first pushes a commit another clone made, as a
# PR merged on top of the version commit does.
FAKE_GH = r'''
import json, os, subprocess, sys
args = sys.argv[1:]
if args[:2] == ["release", "view"]:
    sys.exit(1)
if args[:2] == ["run", "list"]:
    print(json.dumps([{"databaseId": 42}]))
elif args[:2] == ["run", "watch"]:
    if os.environ.get("FAKE_GH_LOCK"):      # what release.lock holds while the run is watched
        lock = os.environ["FAKE_GH_LOCK"]
        with open(lock + ".seen", "w", encoding="utf-8") as f:
            f.write(open(lock, encoding="utf-8-sig").read() if os.path.exists(lock) else "")
    if os.environ.get("FAKE_GH_PUSH"):
        subprocess.run(["git", "push", "-q", "origin", "main"], cwd=os.environ["FAKE_GH_PUSH"], check=True)
    sys.exit(1)
elif args[:2] == ["run", "view"]:
    print(json.dumps({"conclusion": os.environ["FAKE_GH_CONCLUSION"]}))
else:
    sys.exit(f"unexpected gh {args}")
'''


def _release_to_ci(work, tmp_path, conclusion, push_from=None, dry_run=True, lock=None):
    (work / "lumensynth").mkdir()
    (work / "lumensynth" / "version.py").write_text('APP_VERSION = "0.0.9"\n', encoding="utf-8")
    if not dry_run:         # a real run commits the version file, so git must know it
        _git(work, "add", "lumensynth/version.py")
        _git(work, "commit", "-q", "-m", "version.py")
        _git(work, "push", "-q", "origin", "main")
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "fake_gh.py").write_text(FAKE_GH, encoding="utf-8")
    (fake / "gh.cmd").write_text(f'@"{sys.executable}" "{fake / "fake_gh.py"}" %*\r\n', encoding="utf-8")
    env = dict(os.environ, PATH=f"{fake}{os.pathsep}{os.environ['PATH']}", FAKE_GH_CONCLUSION=conclusion)
    if push_from:
        env["FAKE_GH_PUSH"] = str(push_from)
    if lock:
        env["FAKE_GH_LOCK"] = str(lock)
    # The version commit's author, for a real run: the test's git has none of its own.
    env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    notes = tmp_path / "notes.md"
    notes.write_text("Notes.\n", encoding="utf-8")
    return subprocess.run([POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                           "-File", str(work / "release.ps1"), "-Version", "0.1.0", "-Notes", str(notes),
                           "-MacOS", "unchecked", *(["-DryRun"] if dry_run else [])],
                          cwd=work, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, env=env)


def test_a_run_cancelled_by_a_newer_commit_on_main_says_so_and_names_it(repos, tmp_path):
    origin, work = repos
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(origin), str(other))
    _commit(other, "merged-on-top.txt")

    done = _release_to_ci(work, tmp_path, "cancelled", push_from=other)

    out = done.stdout
    assert done.returncode == 1, out + done.stderr
    newer = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=other, capture_output=True,
                           text=True, check=True).stdout.strip()
    assert "was cancelled, not failed: a newer commit landed on main" in out
    assert f"{newer} (merged-on-top.txt)" in out
    assert "Run the release again" in out and "git pull --ff-only" in out
    assert "Tests failed" not in out


def test_a_run_cancelled_with_main_unmoved_says_cancelled_not_failed(repos, tmp_path):
    _, work = repos

    done = _release_to_ci(work, tmp_path, "cancelled")

    assert done.returncode == 1, done.stdout + done.stderr
    assert "(run 42) was cancelled, not failed, and main hasn't moved" in done.stdout
    assert "Tests failed" not in done.stdout


def test_a_run_whose_tests_failed_still_says_tests_failed(repos, tmp_path):
    _, work = repos

    done = _release_to_ci(work, tmp_path, "failure")

    assert done.returncode == 1, done.stdout + done.stderr
    assert "Tests failed on" in done.stdout and "Nothing was released." in done.stdout
    assert "cancelled" not in done.stdout


def test_a_release_holds_its_lock_while_its_tests_run_and_lets_go_after(repos, tmp_path):
    # merge_when_green waits while the lock is held (a merge would cancel the run), even when what is
    # released isn't a version commit, as when the release is run again after a cancelled run.
    origin, work = repos
    lock = work / ".git" / "release.lock"
    _git(work, "config", "commit.gpgsign", "false")

    done = _release_to_ci(work, tmp_path, "failure", dry_run=False, lock=lock)

    assert done.returncode == 1, done.stdout + done.stderr
    assert "Tests failed on" in done.stdout
    held = json.loads((work / ".git" / "release.lock.seen").read_text(encoding="utf-8"))
    assert held["version"] == "0.1.0" and held["pid"] > 0 and held["started"] > 0
    assert not lock.exists()


def test_a_run_that_ended_otherwise_or_whose_watch_broke_off_does_not_say_tests_failed(repos, tmp_path):
    _, work = repos

    done = _release_to_ci(work, tmp_path, "")

    assert done.returncode == 1, done.stdout + done.stderr
    assert "(run 42) is still going, but watching it broke off: see gh run view 42" in done.stdout
    assert "Tests failed" not in done.stdout
