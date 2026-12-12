"""tools/merge_order.py on a throwaway repository whose branches are known to merge cleanly or
conflict, with main and with each other."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import merge_order  # noqa: E402

pytestmark = pytest.mark.skipif(not merge_order.Git(ROOT).can_write_tree(),
                                reason="needs git 2.38 (merge-tree --write-tree)")

LINES = [f"line {i}\n" for i in range(1, 11)]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          encoding="utf-8", env={**os.environ, **merge_order.IDENTITY}).stdout


def commit(repo, branch, start, changes):
    """A commit on a new `branch` from `start`: `changes` maps a file to {line number: text}."""
    git(repo, "switch", "-q", "-c", branch, start)
    for name, edits in changes.items():
        lines = list(LINES)
        path = repo / name
        if path.exists():
            lines = path.read_text().splitlines(keepends=True)
        for n, text in edits.items():
            lines[n - 1] = text + "\n"
        path.write_text("".join(lines))
    git(repo, "commit", "-q", "-am", branch)


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    """main moves on (c.txt line 3) after the branches start from `start`.

    one:   a.txt                    clean with everything
    two:   shared.txt line 1 = two  conflicts with three
    three: shared.txt line 1 = 3    conflicts with two
    four:  c.txt line 3             conflicts with main
    five:  b.txt, shared.txt line 9 clean, but shares shared.txt with two and three
    """
    tmp_path = tmp_path_factory.mktemp("merge_order")
    r = tmp_path / "repo"
    git(tmp_path, "init", "-q", "-b", "main", str(r))
    git(r, "config", "core.autocrlf", "false")
    for name in ("a.txt", "b.txt", "c.txt", "shared.txt"):
        (r / name).write_text("".join(LINES))
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "start")
    git(r, "branch", "start")
    commit(r, "one", "start", {"a.txt": {2: "one"}})
    commit(r, "two", "start", {"shared.txt": {1: "two"}})
    commit(r, "three", "start", {"shared.txt": {1: "three"}})
    commit(r, "four", "start", {"c.txt": {3: "four"}})
    commit(r, "five", "start", {"b.txt": {5: "five"}, "shared.txt": {9: "five"}})
    git(r, "switch", "-q", "main")
    (r / "c.txt").write_text("".join(LINES[:2] + ["main moved on\n"] + LINES[3:]))
    git(r, "commit", "-q", "-am", "main moves on")
    return r


NAMES = ["one", "two", "three", "four", "five"]


@pytest.fixture(scope="module")
def result(repo):
    return merge_order.analyse(merge_order.Git(str(repo)), "main",
                               [merge_order.Head(n, n) for n in NAMES])


def test_each_branch_against_main(result):
    r = result
    against = {h["name"]: (h["clean"], h["conflicts"]) for h in r["heads"]}
    assert against == {"one": (True, []), "two": (True, []), "three": (True, []),
                       "four": (False, ["c.txt"]), "five": (True, [])}


def test_pairs_are_tried_on_a_real_merge_commit(result):
    # merging a tree in place of a commit reports every pair as conflicting; only two + three do
    pairs = {(p["a"], p["b"]): p["conflicts"] for p in result["pairs"]}
    assert pairs == {("one", "two"): [], ("one", "three"): [], ("one", "five"): [],
                     ("two", "three"): ["shared.txt"], ("two", "five"): [],
                     ("three", "five"): []}


def test_order_merges_the_unshared_first_and_leaves_the_fixes_last(result):
    r = result
    # one shares nothing; five shares a file but clashes with no one; then two (before three by
    # tie-break), after which three no longer merges; four conflicts with main all along
    assert r["order"] == ["one", "five", "two"]
    assert r["fix"] == [{"name": "three", "conflicts": ["shared.txt"]},
                        {"name": "four", "conflicts": ["c.txt"]}]


def test_nothing_is_changed_in_the_repository(repo):
    before = git(repo, "for-each-ref"), git(repo, "status", "--porcelain"), (repo / "c.txt").read_text()
    merge_order.main(["--repo", str(repo), "--base-rev", "main", "--branch", "two",
                      "--branch", "three"])
    assert (git(repo, "for-each-ref"), git(repo, "status", "--porcelain"),
            (repo / "c.txt").read_text()) == before


def test_the_command_line_reads_clearly(repo, capsys):
    args = ["--repo", str(repo), "--base-rev", "main"] + [f"--branch={n}" for n in NAMES]
    assert merge_order.main(args) == 0
    text = capsys.readouterr().out
    assert "  four   CONFLICTS: c.txt" in text
    assert "  two + three: shared.txt" in text
    assert "Not tried with the others (conflicts with the base first): four" in text
    order = text.split("Suggested order\n", 1)[1].splitlines()
    assert order[:5] == ["  1. one  merges cleanly", "  2. five  merges cleanly",
                         "  3. two  merges cleanly", "  4. three  needs a fix: shared.txt",
                         "  5. four  needs a fix: c.txt"]
    # the matrix: row three, column two is the one X
    rows = {line.split()[0]: line.split()[1:] for line in text.splitlines()
            if line.startswith("  ") and line.split()[:1] in (["one"], ["two"], ["three"], ["five"])
            and len(line.split()) == 5}
    assert rows == {"one": ["-", "ok", "ok", "ok"], "two": ["ok", "-", "X", "ok"],
                    "three": ["ok", "X", "-", "ok"], "five": ["ok", "ok", "ok", "-"]}


def test_a_bad_ref_is_reported_not_raised(repo, capsys):
    assert merge_order.main(["--repo", str(repo), "--base-rev", "main", "--branch", "nope"]) == 2
    assert "merge_order:" in capsys.readouterr().err



def test_two_branches_with_one_name_are_refused(repo, capsys):
    assert merge_order.main(["--repo", str(repo), "--base-rev", "main",
                             "--branch", "x=one", "--branch", "x=two"]) == 2
    assert "a name of its own" in capsys.readouterr().err
