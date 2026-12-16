"""tools/merge_queue.py, the merge queue on top of merge_when_green: its decisions on faked `gh`
output, and the queue driving a stand-in for gh."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import merge_queue as mq  # noqa: E402

HEAD = "a" * 40
NEW = "b" * 40


def pr(n=7, state="OPEN", base="main", mergeable="MERGEABLE", head=HEAD, comments=(), merge_commit=None):
    return {"number": n, "state": state, "baseRefName": base, "headRefName": f"branch-{n}",
            "headRefOid": head, "mergeable": mergeable,
            "comments": [{"body": b} for b in comments],
            "mergeCommit": {"oid": merge_commit} if merge_commit else None}


def run(id=100, status="completed", conclusion="success", head=HEAD, created="2026-12-13T10:00:00Z", attempt=1):
    return {"databaseId": id, "status": status, "conclusion": conclusion if status == "completed" else "",
            "headSha": head, "createdAt": created, "attempt": attempt}


PASSED = [run()]
FAILED = [run(conclusion="failure")]


def decide(view, **kw):
    return mq.decide(view, **kw)


# ---- decide(): one PR's next step --------------------------------------------------------------

def test_passed_runs_on_a_mergeable_pr_hand_it_to_merge_when_green():
    assert decide(pr(), runs=PASSED).action == "merge"


def test_already_merged_is_skipped_so_the_queue_can_start_again():
    step = decide(pr(state="MERGED", merge_commit="c0ffee"))
    assert step == mq.Step("skip", "already merged #7: c0ffee")


def test_closed_or_claimed_by_another_session_stops():
    assert decide(pr(state="CLOSED")).action == "stop"
    held = pr(comments=["merging: other"])
    assert decide(held, runs=PASSED, claim="me") == mq.Step("stop", "#7 is claimed by other")
    assert decide(pr(comments=["merging: me"]), runs=PASSED, claim="me").action == "merge"


def test_a_stacked_pr_is_retargeted_once_the_pr_below_has_merged():
    stacked = pr(base="branch-6")
    assert decide(stacked, base_prs=[{"number": 6, "state": "MERGED"}]).action == "retarget"
    step = decide(stacked, base_prs=[{"number": 6, "state": "OPEN"}])
    assert step.action == "stop" and "#6" in step.line
    # an old closed PR from the same branch doesn't hide an open one
    both = [{"number": 5, "state": "CLOSED"}, {"number": 6, "state": "OPEN"}]
    assert decide(stacked, base_prs=both).action == "stop"
    assert decide(stacked, base_prs=[]).action == "stop"


def test_unknown_waits_and_conflicting_waits_for_a_push_saying_so():
    assert decide(pr(mergeable="UNKNOWN")).action == "wait"
    step = decide(pr(mergeable="CONFLICTING"))
    assert step.action == "wait" and "conflicts" in step.line and "push" in step.line


def test_waits_for_a_run_on_the_head_and_for_runs_in_progress():
    assert decide(pr(), runs=[]).action == "wait"
    assert decide(pr(), runs=[run(head=NEW)]).action == "wait"         # a run on an older head
    assert decide(pr(), runs=[run(status="in_progress")]).action == "wait"
    # a failed run beside one still going: GitHub won't rerun until the whole run has finished
    assert decide(pr(), runs=FAILED + [run(101, status="queued")]).action == "wait"


def test_a_cancelled_duplicate_beside_a_passing_run_counts_as_passed():
    runs = [run(100), run(101, conclusion="cancelled", created="2026-12-13T10:01:00Z")]
    assert decide(pr(), runs=runs).action == "merge"


def test_a_newer_failed_run_beats_an_older_pass_as_in_merge_when_green():
    runs = [run(100), run(101, conclusion="failure", created="2026-12-13T10:01:00Z")]
    step = decide(pr(), runs=runs)
    assert (step.action, step.run) == ("rerun", 101)


def test_waits_for_github_to_act_on_a_rerun_or_a_merge_of_main():
    assert decide(pr(), runs=FAILED, reruns=1, rerun_of=(100, 1)).action == "wait"
    assert decide(pr(), runs=[run(conclusion="failure", attempt=2)], reruns=1, rerun_of=(100, 1)).action == "rerun"
    step = decide(pr(), runs=FAILED, updated=True, update_branch=True, updated_from=HEAD)
    assert step.action == "wait" and "merge of main" in step.line
    assert decide(pr(head=NEW), runs=[run(head=NEW)], updated=True, updated_from=HEAD).action == "merge"


def test_failed_runs_are_rerun_at_most_max_reruns_times_then_stop():
    runs = [run(100, conclusion="failure"), run(101, conclusion="cancelled", created="2026-12-13T10:01:00Z")]
    step = decide(pr(), runs=runs)
    assert (step.action, step.run) == ("rerun", 101)    # the newest one
    assert decide(pr(), runs=FAILED, reruns=1).action == "rerun"
    step = decide(pr(), runs=FAILED, reruns=2)
    assert step.action == "stop" and "after 2 reruns" in step.line
    assert decide(pr(), runs=FAILED, max_reruns=0).action == "stop"


def test_update_branch_merges_main_in_once_before_rerunning():
    assert decide(pr(), runs=FAILED, update_branch=True).action == "update-branch"
    assert decide(pr(), runs=FAILED, update_branch=True, updated=True).action == "rerun"
    assert decide(pr(), runs=FAILED).action == "rerun"


# ---- run_queue(): the loop, against a stand-in for gh ------------------------------------------

class FakeGh:
    """Answers `gh pr view` per PR from a list of views (the last one repeats), `gh run list` from
    a list of run lists, `gh pr list --head` from `stacks`, and records every call."""

    def __init__(self, views, runs=((),), stacks=None, main="Merge pull request #6 from scoobiekw/x",
                 main_runs=()):
        self.main, self.main_runs = main, list(main_runs)   # main's head commit and its runs
        self.views = {n: list(v) for n, v in views.items()}
        self.runs = [list(r) for r in runs]
        self.stacks = stacks or {}
        self.calls = []

    def __call__(self, args):
        self.calls.append(args)
        if args[:2] == ["pr", "view"]:
            views = self.views[int(args[2])]
            return json.dumps(views.pop(0) if len(views) > 1 else views[0])
        if args[:2] == ["pr", "list"]:
            return json.dumps(self.stacks[args[args.index("--head") + 1]])
        if args[:2] == ["run", "list"]:
            return json.dumps(self.runs.pop(0) if len(self.runs) > 1 else self.runs[0])
        if args[:2] in (["pr", "edit"], ["run", "rerun"], ["pr", "update-branch"]):
            return ""
        if args[0] == "api" and args[1].endswith("/commits/main"):
            return json.dumps({"sha": "c" * 40, "commit": {"message": self.main}})
        if args[0] == "api" and "/actions/runs?head_sha=" in args[1]:
            return json.dumps({"workflow_runs": self.main_runs.pop(0) if len(self.main_runs) > 1
                               else self.main_runs[0]})
        raise AssertionError(f"unexpected gh {args}")

    def made(self, *verb):
        return [c for c in self.calls if tuple(c[:len(verb)]) == verb]


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def queue(fake, *args, merge_results=None):
    clock = Clock()
    logged, out, merged = [], [], []
    results = list(merge_results or [])

    def merge(n, minutes):
        merged.append(n)
        return results.pop(0) if results else (f"merged #{n}: m", 0)

    opts = mq.parse_args([*args])
    status = mq.run_queue(opts, gh=fake, sleep=clock.sleep, clock=clock, log=logged.append,
                          out=out.append, merge=merge)
    return status, out, merged, logged


def test_merges_in_order_skipping_one_already_merged():
    fake = FakeGh({6: [pr(6, state="MERGED", merge_commit="x")], 7: [pr(7)], 8: [pr(8)]}, [PASSED])
    status, out, merged, _ = queue(fake, "6", "7", "8")
    assert status == 0 and merged == [7, 8]
    assert out == ["already merged #6: x", "merged #7: m", "merged #8: m", "queue done: 6 7 8"]


def test_retargets_a_stacked_pr_then_waits_for_unknown_and_merges():
    views = [pr(8, base="branch-7"), pr(8, mergeable="UNKNOWN"), pr(8)]
    fake = FakeGh({7: [pr(7)], 8: views}, [PASSED], stacks={"branch-7": [{"number": 7, "state": "MERGED"}]})
    status, _, merged, _ = queue(fake, "7", "8")
    assert status == 0 and merged == [7, 8]
    assert fake.made("pr", "edit") == [["pr", "edit", "8", "--base", "main"]]


def test_a_conflict_is_reported_once_and_waited_out():
    views = [pr(mergeable="CONFLICTING")] * 3 + [pr(head=NEW)]
    fake = FakeGh({7: views}, [[run(head=NEW)]])
    status, _, merged, logged = queue(fake, "7")
    assert status == 0 and merged == [7]
    assert sum("conflicts" in line for line in logged) == 1


def test_failed_runs_are_rerun_then_merged():
    fake = FakeGh({7: [pr()]}, [FAILED, [run(status="in_progress")], PASSED])
    status, _, merged, _ = queue(fake, "7")
    assert status == 0 and merged == [7]
    assert fake.made("run", "rerun") == [["run", "rerun", "100", "--failed"]]


def test_a_pr_that_keeps_failing_stops_the_queue_saying_why():
    fake = FakeGh({7: [pr()], 8: [pr(8)]}, [FAILED, FAILED, [run(conclusion="failure", attempt=2)],
                                            [run(conclusion="failure", attempt=3)]])
    status, out, merged, _ = queue(fake, "7", "8")
    assert status == 1 and merged == [] and len(fake.made("run", "rerun")) == 2
    assert out == ["queue stopped at #7: #7: run 100 failure after 2 reruns"]


def test_update_branch_merges_main_in_then_reruns_if_still_failing():
    fake = FakeGh({7: [pr(), pr(head=NEW)]}, [FAILED, [run(101, head=NEW, conclusion="failure")],
                                              [run(101, head=NEW)]])
    status, _, merged, _ = queue(fake, "--update-branch", "7")
    assert status == 0 and merged == [7]
    assert fake.made("pr", "update-branch") == [["pr", "update-branch", "7"]]
    assert fake.made("run", "rerun") == [["run", "rerun", "101", "--failed"]]


def test_update_branch_on_a_branch_already_up_to_date_falls_back_to_a_rerun():
    fake = FakeGh({7: [pr()]}, [FAILED])
    status, out, _, _ = queue(fake, "--update-branch", "--reruns", "1", "7")
    assert fake.made("pr", "update-branch") and fake.made("run", "rerun") == [["run", "rerun", "100", "--failed"]]
    assert status == 3     # attempt 1 never starts again in this fake: it times out waiting


def test_a_merge_when_green_failure_goes_back_to_the_queue_then_stops_on_anything_else():
    fake = FakeGh({7: [pr()]}, [PASSED])
    status, _, merged, _ = queue(fake, "7", merge_results=[("failed #7: Lint", 1), ("merged #7: m", 0)])
    assert status == 0 and merged == [7, 7]
    status, out, _, _ = queue(FakeGh({7: [pr()]}, [PASSED]), "7", merge_results=[("claimed by x", 1)])
    assert status == 1 and out == ["queue stopped at #7: claimed by x"]


@pytest.mark.parametrize("release", [False, True])
def test_hands_merge_when_green_the_skip_session_and_timeout(release):
    # With a release's Tests run going on main, merge_when_green holds the merge until it finishes.
    fake = FakeGh({7: [pr()]}, [PASSED], **({"main": "MagicLumenSynth 0.2.34", "main_runs": [
        [{"name": "Tests", "status": "in_progress"}],
        [{"name": "Tests", "status": "completed", "conclusion": "success"}]]} if release else {}))
    clock = Clock()
    out = []
    opts = mq.parse_args(["--session", "me", "7"])
    real_gh = fake

    def gh(args):
        if args[:2] == ["pr", "comment"] or args[:2] == ["pr", "merge"]:
            fake.calls.append(args)
            return ""
        if args[:2] == ["pr", "view"] and "statusCheckRollup" in args[args.index("--json") + 1]:
            fake.calls.append(args)
            green = {"__typename": "CheckRun", "name": "Lint", "workflowName": "Tests",
                     "status": "COMPLETED", "conclusion": "SUCCESS"}
            merged = any(c[:2] == ["pr", "merge"] for c in fake.calls)
            return json.dumps({"state": "MERGED" if merged else "OPEN", "headRefOid": HEAD,
                               "mergeable": "MERGEABLE", "statusCheckRollup": [green],
                               "comments": [], "mergeCommit": {"oid": "z"} if merged else None})
        return real_gh(args)

    logged = []
    assert mq.run_queue(opts, gh=gh, sleep=clock.sleep, clock=clock, log=logged.append, out=out.append,
                        lock=lambda: None) == 0
    assert any("release's Tests run on main" in m for m in logged) == release
    assert fake.made("pr", "comment") == [["pr", "comment", "7", "--body", "merging: me"]]
    assert fake.made("pr", "merge") == [["pr", "merge", "7", "--merge", "--match-head-commit", HEAD]]
    assert out[-1] == "queue done: 7"


def test_dry_run_changes_nothing_and_says_what_it_would_do_per_pr():
    fake = FakeGh({7: [pr()], 8: [pr(8)]}, [FAILED])
    status, out, merged, _ = queue(fake, "--dry-run", "7", "8")
    assert status == 0 and merged == [] and fake.made("run", "rerun") == []
    assert out[0] == "#7: would rerun the failed jobs of run 100 (failure, try 1)"


def test_timeout_stops_with_what_it_was_waiting_for():
    fake = FakeGh({7: [pr(mergeable="UNKNOWN")]})
    status, out, _, _ = queue(fake, "--timeout", "1", "7")
    assert status == 3 and out[0].startswith("queue stopped at #7: timed out #7 after 1 min: GitHub")


def test_skip_defaults_to_macos():
    assert mq.parse_args(["7"]).skip == ["macOS"]
    assert mq.parse_args(["--skip", "Linux", "7"]).skip == ["Linux"]


def test_help_runs():
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "merge_queue.py"), "--help"],
                       capture_output=True, text=True)
    assert p.returncode == 0 and "--update-branch" in p.stdout and "rerun" in p.stdout


@pytest.mark.parametrize("argv", [[], ["--reruns", "x", "7"]])
def test_bad_arguments_are_refused(argv):
    with pytest.raises(SystemExit) as e:
        mq.parse_args(argv)
    assert e.value.code == 2
