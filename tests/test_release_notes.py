"""tools/release_notes.py: the release-notes draft (#232).

The PR-list step runs on a small git repo built here: release tags sorted by version, and only
the pull requests merged on main's first-parent line since the last one.
"""
import importlib.util
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("release_notes", os.path.join(ROOT, "tools", "release_notes.py"))
release_notes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_notes)


def _git(repo, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false",
                    *args], cwd=repo, env=env, check=True, capture_output=True)


def _merge_pr(repo, number, branch, *, base="main"):
    """A PR merged the way GitHub's merge button does: a merge commit on its base."""
    _git(repo, "checkout", "-q", "-b", branch, base)
    _git(repo, "commit", "-q", "--allow-empty", "-m", f"work for {branch}")
    _git(repo, "checkout", "-q", base)
    _git(repo, "merge", "-q", "--no-ff", branch, "-m", f"Merge pull request #{number} from someone/{branch}")


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "start")
    _merge_pr(tmp_path, 1, "one")
    _git(tmp_path, "tag", "magiclumensynth-v0.2.9")
    _merge_pr(tmp_path, 2, "two")
    _git(tmp_path, "tag", "magiclumensynth-v0.2.10")      # sorts after 0.2.9 by version, before it by text
    _git(tmp_path, "tag", "magiclumensynth-v0.2.10-rc.1")
    _merge_pr(tmp_path, 3, "three")
    # PR 5 merged into PR 4's branch, then PR 4 into main: only 4 is on main's first-parent line.
    _git(tmp_path, "checkout", "-q", "-b", "four", "main")
    _merge_pr(tmp_path, 5, "five", base="four")
    _git(tmp_path, "checkout", "-q", "main")
    _git(tmp_path, "merge", "-q", "--no-ff", "four", "-m", "Merge pull request #4 from someone/four")
    _git(tmp_path, "checkout", "-q", "-b", "side", "main")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "side work")
    _git(tmp_path, "checkout", "-q", "main")
    _git(tmp_path, "merge", "-q", "--no-ff", "side", "-m", "Merge branch 'side'")  # not a PR merge
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "MagicLumenSynth 0.2.11")
    _git(tmp_path, "tag", "unrelated-v9.9.9")
    return tmp_path


def test_lists_the_prs_merged_on_main_since_the_last_tag_by_version(repo):
    tag, numbers = release_notes.merged_prs(cwd=repo, head="main")

    assert tag == "magiclumensynth-v0.2.10"
    assert numbers == [3, 4]


def test_lists_every_pr_when_there_is_no_tag_yet(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "start")
    _merge_pr(tmp_path, 7, "seven")
    _merge_pr(tmp_path, 8, "eight")

    assert release_notes.merged_prs(cwd=tmp_path, head="main") == (None, [7, 8])


def test_tags_sort_by_version_with_a_release_candidate_before_its_release():
    tags = ["magiclumensynth-v0.2.9", "magiclumensynth-v0.2.10-rc.2", "magiclumensynth-v0.2.10-rc.10",
            "magiclumensynth-v0.10.0-x", "v1.0.0"]

    assert release_notes.last_tag(tags) == "magiclumensynth-v0.2.10-rc.10"
    assert release_notes.last_tag(tags + ["magiclumensynth-v0.2.10"]) == "magiclumensynth-v0.2.10"
    assert release_notes.last_tag(["v1.0.0"]) is None


def _pr(number, title, body="", labels=()):
    return {"number": number, "title": title, "body": body, "labels": [{"name": n} for n in labels],
            "closingIssuesReferences": []}


def test_draft_has_the_release_headings_and_each_prs_what_section():
    body = ("Closes #40.\n\n## What it does\n\n- **Fades.** A fade.\n  - a detail\n- Second.\n\n"
            "## Limits to know\n\n- Only one at a time.\n\n## Not checked\n\n- On a real projector.\n")
    text = release_notes.draft([
        _pr(10, "Mapping: fades", body),
        _pr(11, "Fix the Key's softness", "The softness was doubled.\n\nMore."),
        _pr(12, "CI: run the Mac suite by hand", "Why."),
        _pr(13, "release.ps1: stop if main is behind", "## What\n\n1. A check.\n2. Another.\n"),
        _pr(14, "CLAUDE.md: claim a PR before merging it", "Why."),
    ], "magiclumensynth-v0.2.12")

    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == ["## What's new", "## Fixed", "## Good to know", "## Not checked yet"]
    assert "- **#10 Mapping: fades** (issue #40)\n  - **Fades.** A fade.\n  - Second.\n" in text
    assert "a detail" not in text
    assert "- **#11 Fix the Key's softness**\n  - The softness was doubled.\n" in text
    assert "- #10: Only one at a time." in text
    assert "- #10: On a real projector." in text
    assert text.index("#12 CI:") > text.index("## Not checked yet")   # behind the scenes, at the end
    assert text.index("#13 release.ps1:") > text.index("## Not checked yet")
    assert text.index("#14 CLAUDE.md:") > text.index("## Not checked yet")
    assert "  - A check.\n  - Another.\n" in text
    assert "macOS: " not in text
