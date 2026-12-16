"""tools/merge_when_green.py, the "merge when green" loop (scoobiekw/MagicLumenSynth#228): its decisions
on faked `gh pr view --json` output, and the loop driving a stand-in for gh."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import merge_when_green as mwg  # noqa: E402

HEAD = "a" * 40
NEW = "b" * 40


def run(name, status="COMPLETED", conclusion="SUCCESS", workflow="Tests"):
    return {"__typename": "CheckRun", "name": name, "workflowName": workflow,
            "status": status, "conclusion": conclusion if status == "COMPLETED" else ""}


GREEN = [run("Lint and tests (Windows, self-hosted)"),
         run("Lint and tests (Windows, fork pull requests)", conclusion="SKIPPED"),
         run("GL tests (Linux, Mesa llvmpipe)")]


def pr(checks=GREEN, mergeable="MERGEABLE", head=HEAD, state="OPEN", comments=(), merge_commit=None):
    return {"state": state, "headRefOid": head, "mergeable": mergeable, "statusCheckRollup": list(checks),
            "comments": [{"author": {"login": "scoobiekw"}, "body": b} for b in comments],
            "mergeCommit": {"oid": merge_commit} if merge_commit else None}


def decide(view, **kw):
    kw.setdefault("start_head", HEAD)
    return mwg.decide(view, 7, **kw)


# ---- decide(): one poll's decision -------------------------------------------------------------

def test_every_check_passed_and_mergeable_merges_the_head_it_checked():
    assert decide(pr()) == mwg.Decision("merge", HEAD)


def test_a_pending_check_waits_and_names_it():
    d = decide(pr(GREEN + [run("GL tests (Linux)", status="IN_PROGRESS")]))
    assert d.action == "wait" and "GL tests (Linux)" in d.line


def test_a_failed_or_cancelled_check_stops_and_names_it():
    d = decide(pr([run("Lint and tests", conclusion="FAILURE"), run("GL", conclusion="CANCELLED"),
                   run("Other")]))
    assert d == mwg.Decision("stop", "failed #7: Lint and tests, GL")


def test_a_failure_stops_even_while_others_are_pending():
    d = decide(pr([run("Slow", status="QUEUED"), run("Lint", conclusion="TIMED_OUT")]))
    assert d.action == "stop" and d.line == "failed #7: Lint"


def test_a_rerun_check_replaces_the_run_it_reran():
    failed = dict(run("Lint", conclusion="FAILURE"), startedAt="2026-12-11T10:00:00Z")
    rerun = dict(run("Lint"), startedAt="2026-12-11T10:20:00Z")
    assert decide(pr([rerun, failed])).action == "merge"
    assert decide(pr([failed, dict(rerun, status="IN_PROGRESS")])).action == "wait"
    assert decide(pr([failed, dict(rerun, conclusion="FAILURE")])).action == "stop"


def test_a_cancelled_duplicate_run_does_not_hide_one_that_passed():
    # A push started two Tests runs for one commit and one was cancelled (#370, #371): whichever
    # started later, the pass counts.
    passed = dict(run("Lint"), startedAt="2026-12-13T10:00:00Z")
    cancelled = dict(run("Lint", conclusion="CANCELLED"), startedAt="2026-12-13T10:01:00Z")
    assert decide(pr(GREEN + [passed, cancelled])).action == "merge"
    assert decide(pr(GREEN + [cancelled, passed])).action == "merge"
    # A cancelled run with no pass beside it still counts as not passed...
    assert decide(pr(GREEN + [cancelled])) == mwg.Decision("stop", "failed #7: Lint")
    # ...and a failure, or a newer run still going, is not hidden by an older pass.
    failed = dict(cancelled, conclusion="FAILURE")
    assert decide(pr(GREEN + [passed, failed])).action == "stop"
    assert decide(pr(GREEN + [passed, dict(cancelled, status="IN_PROGRESS")])).action == "wait"


def test_a_queued_rerun_without_a_start_time_replaces_the_failure():
    failed = dict(run("Lint", conclusion="FAILURE"), startedAt="2026-12-11T10:00:00Z")
    queued = dict(run("Lint", status="QUEUED"), startedAt=None)
    assert decide(pr([failed, queued])).action == "wait"
    assert decide(pr([queued, failed])).action == "wait"


def test_status_contexts_count_as_checks():
    ctx = {"__typename": "StatusContext", "context": "ci/legacy", "state": "PENDING"}
    assert decide(pr(GREEN + [ctx])).action == "wait"
    assert decide(pr(GREEN + [dict(ctx, state="ERROR")])).line == "failed #7: ci/legacy"
    assert decide(pr(GREEN + [dict(ctx, state="SUCCESS")])).action == "merge"


def test_no_checks_reported_yet_waits():
    assert decide(pr([])).action == "wait"


def test_unknown_mergeable_waits_and_conflicting_stops():
    assert decide(pr(mergeable="UNKNOWN")).action == "wait"
    assert decide(pr(mergeable="CONFLICTING")) == mwg.Decision("stop", "conflicting #7")


def test_new_head_waits_until_the_head_moves_then_checks_the_new_one():
    assert decide(pr(), new_head=True).action == "wait"
    pending = pr([run("Lint", status="QUEUED")], head=NEW)
    assert decide(pending, new_head=True).action == "wait"
    assert decide(pr(head=NEW), new_head=True) == mwg.Decision("merge", NEW)


def test_skip_leaves_out_checks_by_name_or_workflow_in_any_case():
    mac = run("Build and self-test (macOS)", status="IN_PROGRESS", workflow="Host macOS")
    assert decide(pr(GREEN + [mac])).action == "wait"
    assert decide(pr(GREEN + [mac]), skip=["macos"]).action == "merge"
    failed_mac = run("Build", conclusion="FAILURE", workflow="Host macOS")
    assert decide(pr(GREEN + [failed_mac]), skip=["macOS"]).action == "merge"
    assert decide(pr(GREEN + [failed_mac]), skip=["Windows"]).action == "stop"


def test_after_run_waits_for_the_run_and_stops_unless_it_succeeded():
    queued = {"databaseId": 99, "status": "IN_PROGRESS", "conclusion": ""}
    assert decide(pr(), run=queued).action == "wait"
    assert decide(pr(), run=dict(queued, status="COMPLETED", conclusion="FAILURE")) == \
        mwg.Decision("stop", "run 99 failed: failure")
    assert decide(pr(), run=dict(queued, status="COMPLETED", conclusion="SUCCESS")).action == "merge"


def test_closed_and_already_merged_stop():
    assert decide(pr(state="CLOSED")) == mwg.Decision("stop", "closed #7")
    assert decide(pr(state="MERGED", merge_commit="c0ffee")) == \
        mwg.Decision("stop", "already merged #7: c0ffee", ok=True)


def test_a_claim_by_another_session_stops_and_ones_own_does_not():
    view = pr(comments=["Looks good", "merging: other-session", "merging: me"])
    assert decide(view, claim="me").action == "merge"
    assert decide(view, claim="other-session") == mwg.Decision("stop", "claimed by me")
    assert decide(pr(comments=["no claim here"]), claim="me").action == "merge"


def test_a_claim_is_a_comment_whose_trimmed_body_starts_with_merging():
    comments = [{"body": "merging: first"}, {"body": "not merging: x"}, {"body": "Merging: y"},
                {"body": "  merging:   second session  \n"}]
    assert mwg.latest_claim(comments) == "second session"
    assert mwg.latest_claim([{"body": "merging: a"}, {"body": "merging:"}]) == "a"
    assert mwg.latest_claim([]) is None


# ---- release_hold(): a merge waits while a release's Tests run is going ---------------------------

def commit(message, sha="c" * 40, date=None):
    return {"sha": sha, "commit": {"message": message, "committer": {"date": date}}}


def wf(status, name="Tests", conclusion=None):
    return {"name": name, "status": status, "conclusion": conclusion}


def test_a_version_commit_whose_tests_are_running_holds_the_merge_and_says_why():
    hold = mwg.release_hold(commit("MagicLumenSynth 0.2.34"), [wf("in_progress")])
    assert hold == "the release's Tests run on main (MagicLumenSynth 0.2.34, ccccccc) to finish: " \
                   "merging now would cancel it"
    assert "to start" in mwg.release_hold(commit("MagicLumenSynth 0.2.0-rc.2"), [])
    assert "to start" in mwg.release_hold(commit("MagicLumenSynth 0.2.34"), [wf("completed", name="Host macOS")])


def test_no_hold_once_the_release_s_tests_finished_or_main_is_not_a_version_commit():
    assert mwg.release_hold(commit("MagicLumenSynth 0.2.34"), [wf("completed", conclusion="success")]) is None
    assert mwg.release_hold(commit("MagicLumenSynth 0.2.34"), [wf("completed", conclusion="failure")]) is None
    assert mwg.release_hold(commit("Merge pull request #584 from scoobiekw/x"), [wf("in_progress")]) is None
    assert mwg.release_hold(commit("MagicLumenSynth 0.2.34 and a fix\n\nbody"), [wf("queued")]) is None
    assert mwg.release_hold(commit("Bump MagicLumenSynth 0.2.34"), [wf("queued")]) is None


def test_a_version_commit_whose_tests_never_started_stops_holding_after_ten_minutes():
    now = mwg.datetime.datetime(2026, 12, 16, 12, 0, tzinfo=mwg.datetime.timezone.utc)
    fresh = commit("MagicLumenSynth 0.2.34", date="2026-12-16T11:55:00Z")
    stale = commit("MagicLumenSynth 0.2.34", date="2026-12-16T11:45:00Z")
    assert "to start" in mwg.release_hold(fresh, [], now=now)
    assert mwg.release_hold(stale, [], now=now) is None
    assert "to finish" in mwg.release_hold(stale, [wf("in_progress")], now=now)     # a slow run is still waited for


def write_lock(tmp_path, **lock):
    path = tmp_path / "release.lock"
    path.write_text(json.dumps(lock), encoding="utf-8")
    return str(path)


def test_release_ps1_s_lock_holds_while_its_process_runs(tmp_path):
    path = write_lock(tmp_path, pid=4321, version="0.2.35", started=1000.0)
    assert mwg.lock_hold(path, alive=lambda pid: pid == 4321, now=lambda: 1100.0) == \
        "release.ps1's release of 0.2.35 (pid 4321) to finish its Tests run: merging now would cancel it"


def test_a_lock_left_behind_or_unreadable_or_missing_holds_nothing(tmp_path):
    path = write_lock(tmp_path, pid=4321, version="0.2.35", started=1000.0)
    assert mwg.lock_hold(path, alive=lambda pid: False, now=lambda: 1100.0) is None          # its process is gone
    assert mwg.lock_hold(path, alive=lambda pid: True, now=lambda: 1000.0 + mwg.LOCK_MAX + 1) is None
    assert mwg.lock_hold(str(tmp_path / "none.lock")) is None
    assert mwg.lock_hold(None) is None
    (tmp_path / "bad.lock").write_text("{", encoding="utf-8")
    assert mwg.lock_hold(str(tmp_path / "bad.lock"), alive=lambda pid: True) is None


def test_alive_knows_this_process_and_a_finished_one():
    assert mwg._alive(os.getpid())
    done = subprocess.Popen([sys.executable, "-c", "pass"])
    done.wait()
    assert not mwg._alive(done.pid)


def test_lock_path_is_in_this_clone_s_shared_git_folder():
    path = mwg.lock_path()
    common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout.strip()
    assert os.path.normcase(os.path.normpath(path)) == \
        os.path.normcase(os.path.normpath(os.path.join(common, "release.lock")))


# ---- watch(): the loop, against a stand-in for gh ----------------------------------------------

class FakeGh:
    """Answers `gh pr view` from a list of views (the last one repeats), `gh run view` from a list
    of runs, and records every call."""

    def __init__(self, views, runs=(), merge_fails=0, mains=(None,)):
        self.views, self.runs, self.merge_fails = list(views), list(runs), merge_fails
        self.mains = list(mains)     # (main's head commit, its workflow runs) per poll; None: no release
        self.calls = []
        self.merged = False

    def __call__(self, args):
        self.calls.append(args)
        if args[:2] == ["pr", "view"]:
            if self.merged:
                return json.dumps(pr(state="MERGED", merge_commit="m" * 40))
            view = self.views.pop(0) if len(self.views) > 1 else self.views[0]
            return json.dumps(view)
        if args[:2] == ["run", "view"]:
            return json.dumps(self.runs.pop(0) if len(self.runs) > 1 else self.runs[0])
        if args[:2] == ["pr", "merge"]:
            if self.merge_fails:
                self.merge_fails -= 1
                raise mwg.GhError("Pull request is not mergeable")
            self.merged = True
            return ""
        if args[0] == "api" and args[1].endswith("/commits/main"):
            main = self.mains.pop(0) if len(self.mains) > 1 else self.mains[0]
            self.main = main or (commit("Merge pull request #6 from scoobiekw/x"), [])
            return json.dumps(self.main[0])
        if args[0] == "api" and "/actions/runs?head_sha=" in args[1]:
            return json.dumps({"workflow_runs": self.main[1]})
        if args[:2] == ["pr", "comment"]:
            for view in self.views:          # later views show it, as GitHub's do
                view["comments"] = view["comments"] + [{"body": args[args.index("--body") + 1]}]
            return ""
        raise AssertionError(f"unexpected gh {args}")

    def made(self, verb):
        return [c for c in self.calls if c[:2] == ["pr", verb]]


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def watch(fake, *args, lock=lambda: None):
    clock = Clock()
    logged = []
    opts = mwg.parse_args(["--pr", "7", *args])
    line, status = mwg.watch(opts, gh=fake, sleep=clock.sleep, clock=clock, log=logged.append, lock=lock)
    return line, status, logged


def test_pending_then_unknown_then_mergeable_merges_with_merge_never_auto():
    fake = FakeGh([pr([run("Lint", status="IN_PROGRESS")]), pr(mergeable="UNKNOWN"),
                   pr(mergeable="UNKNOWN"), pr()])
    line, status, logged = watch(fake)
    assert (line, status) == ("merged #7: " + "m" * 40, 0)
    assert fake.made("merge") == [["pr", "merge", "7", "--merge", "--match-head-commit", HEAD]]
    assert not any("--auto" in c for c in fake.calls)
    assert len(logged) == 2      # one line each time what it waits for changes


def test_a_failed_check_reports_it_and_merges_nothing():
    fake = FakeGh([pr([run("Lint", status="IN_PROGRESS")]), pr([run("Lint", conclusion="FAILURE")])])
    assert watch(fake)[:2] == ("failed #7: Lint", 1)
    assert fake.made("merge") == []


def test_conflicting_merges_nothing():
    fake = FakeGh([pr(mergeable="CONFLICTING")])
    assert watch(fake)[:2] == ("conflicting #7", 1)
    assert fake.made("merge") == []


def test_new_head_waits_for_the_push_before_merging():
    fake = FakeGh([pr(), pr(), pr([run("Lint", status="QUEUED")], head=NEW), pr(head=NEW)])
    assert watch(fake, "-NewHead")[:2] == ("merged #7: " + "m" * 40, 0)
    assert fake.made("merge")[0][-1] == NEW


def test_skip_merges_past_a_pending_mac_check():
    mac = run("Build (macOS)", status="IN_PROGRESS", workflow="Host macOS")
    assert watch(FakeGh([pr(GREEN + [mac])]), "-Skip", "macOS")[1] == 0


def test_timeout_stops_with_what_it_was_waiting_for():
    fake = FakeGh([pr(mergeable="UNKNOWN")])
    line, status, _ = watch(fake, "--timeout", "1", "--interval", "20")
    assert status == 3 and line.startswith("timed out #7 after 1 min: GitHub")
    assert fake.made("merge") == []


def test_dry_run_merges_nothing_and_posts_no_claim():
    fake = FakeGh([pr()])
    assert watch(fake, "--dry-run", "--session", "me")[:2] == (f"would merge #7 at {HEAD}", 0)
    assert fake.made("merge") == [] and fake.made("comment") == []


def test_claim_posts_once_and_refuses_a_pr_held_by_another_session():
    fake = FakeGh([pr()])
    watch(fake, "-Session", "me")
    assert fake.made("comment") == [["pr", "comment", "7", "--body", "merging: me"]]
    held = FakeGh([pr(comments=["merging: me"])])
    watch(held, "-Session", "me")
    assert held.made("comment") == []
    taken = FakeGh([pr(comments=["merging: other"])])
    assert watch(taken, "-Session", "me")[:2] == ("claimed by other", 1)
    assert taken.made("comment") == [] and taken.made("merge") == []
    over = FakeGh([pr(comments=["merging: other"])])
    assert watch(over, "-Session", "me", "-TakeOver")[1] == 0
    assert over.made("comment") == [["pr", "comment", "7", "--body", "merging: me"]]


def test_after_run_is_polled_until_it_succeeds():
    runs = [{"databaseId": 5, "status": "QUEUED"}, {"databaseId": 5, "status": "COMPLETED",
                                                    "conclusion": "SUCCESS"}]
    fake = FakeGh([pr()], runs)
    assert watch(fake, "-AfterRun", "5")[1] == 0


def test_a_merge_that_fails_once_is_tried_again():
    fake = FakeGh([pr()], merge_fails=1)
    assert watch(fake)[1] == 0
    assert len(fake.made("merge")) == 2


def test_a_merge_that_keeps_failing_stops_with_gh_s_message():
    fake = FakeGh([pr()], merge_fails=99)
    line, status, _ = watch(fake)
    assert (line, status) == ("error #7: Pull request is not mergeable", 1)
    assert len(fake.made("merge")) == 3


def test_a_release_in_progress_holds_the_merge_until_its_tests_finish():
    release = commit("MagicLumenSynth 0.2.34")
    fake = FakeGh([pr()], mains=[(release, []), (release, [wf("in_progress")]),
                                 (release, [wf("completed", conclusion="success")])])
    line, status, logged = watch(fake)
    assert (line, status) == ("merged #7: " + "m" * 40, 0)
    assert len(fake.made("merge")) == 1
    assert any("release's Tests run on main (MagicLumenSynth 0.2.34" in m and "to start" in m for m in logged)
    assert any("to finish: merging now would cancel it" in m for m in logged)
    # the hold is checked just before the merge, and the merge comes after it cleared
    kinds = [c[0] if c[0] == "api" else " ".join(c[:2]) for c in fake.calls]
    assert kinds.index("pr merge") > max(i for i, k in enumerate(kinds) if k == "api")


def test_a_release_in_progress_holds_a_dry_run_too_and_times_out_naming_it():
    fake = FakeGh([pr()], mains=[(commit("MagicLumenSynth 0.2.34"), [wf("in_progress")])])
    line, status, _ = watch(fake, "--dry-run", "--timeout", "1")
    assert status == 3 and "release's Tests run on main" in line
    assert fake.made("merge") == []


def test_release_ps1_s_lock_holds_the_merge_even_when_main_s_head_is_no_version_commit():
    # A release run again after a cancelled run tests main's new head, a PR's merge: only its lock says so.
    holds = [True, True, False]
    lock = lambda: "release.ps1's release of 0.2.35 (pid 1) to finish its Tests run" if holds.pop(0) else None  # noqa: E731
    fake = FakeGh([pr()])
    line, status, logged = watch(fake, lock=lock)
    assert status == 0 and len(fake.made("merge")) == 1
    assert any("release.ps1's release of 0.2.35" in m for m in logged)


def test_repo_option_reaches_the_release_check():
    fake = FakeGh([pr()])
    watch(fake, "--repo", "o/r")
    assert ["api", "repos/o/r/commits/main"] in fake.calls


def test_help_runs():
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "merge_when_green.py"), "--help"],
                       capture_output=True, text=True)
    assert p.returncode == 0 and "-NewHead" in p.stdout and "--auto" in p.stdout


@pytest.mark.parametrize("argv", [[], ["--pr", "7", "--take-over"], ["--pr", "7", "--skip", "("]])
def test_bad_arguments_are_refused(argv):
    with pytest.raises(SystemExit) as e:
        mwg.parse_args(argv)
    assert e.value.code == 2
