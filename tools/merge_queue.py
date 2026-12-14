"""Merge a list of pull requests in order: the merge queue, on top of merge_when_green.

    python tools/merge_queue.py --session main-dev 370 371 372
    python tools/merge_queue.py --session main-dev --update-branch 370 371   # merge main in before a rerun
    python tools/merge_queue.py --dry-run 370 371 372                        # what it would do next, per PR

It takes the PRs one at a time, in the order given, and for each one polls `gh` (every --interval
seconds) and:
  - skips it if it is already merged, so the queue is safe to start again after it was stopped;
  - stops the queue if it is closed, or (with --session) another session claimed it;
  - when it is stacked on another PR's branch and that PR has merged, retargets it to main
    (`gh pr edit --base main`); stops if the PR below is still open;
  - waits while GitHub's mergeable state is UNKNOWN; while it is CONFLICTING, waits for a push that
    fixes it (its own session merging main in), and says so;
  - waits for the Tests runs on its head commit; a cancelled duplicate beside a passing run counts
    as passed. When they failed it reruns only the failed jobs (`gh run rerun <id> --failed`, which
    GitHub allows once the whole run has finished), at most --reruns times (default 2). With
    --update-branch, the first time they fail it merges main into the branch instead
    (`gh pr update-branch`, a merge, never a rebase), for a branch too old to have a test fix;
  - once they pass, hands the PR to merge_when_green (with --skip, --session and what is left of
    --timeout), which merges it when every check is green.
It stops the queue at the first PR that won't merge, saying why.

It prints progress to stderr and one line per PR to stdout, then a last line:
  merged #370: <merge commit>   already merged #370: <commit>   queue done: 370 371 372
  queue stopped at #371: <why>  (and with --dry-run)  #371: would <what it would do next>
Exit status: 0 every PR merged (or would be), 1 the queue stopped, 3 it timed out.
"""
import argparse
import json
import sys
import time
from dataclasses import dataclass

import merge_when_green as mwg

QUEUE_FIELDS = "number,state,baseRefName,headRefName,headRefOid,mergeable,comments,mergeCommit"
RUN_FIELDS = "databaseId,status,conclusion,headSha,createdAt,attempt"
WORKFLOW = "Tests"
MAIN = "main"


@dataclass
class Step:
    action: str     # "skip", "stop", "wait", "retarget", "rerun", "update-branch" or "merge"
    line: str       # what it waits for or does, or the result line
    run: int = 0    # for "rerun": the run's id


def runs_verdict(runs, head):
    """("passed" | "pending" | "failed" | "none", the run to rerun) for the Tests runs on `head`.
    Any passing run wins, so a cancelled duplicate of a passing run doesn't count; the run to rerun
    is the newest one that failed (or was cancelled)."""
    mine = [r for r in runs or [] if r.get("headSha") == head]
    if not mine:
        return "none", None
    if any((r.get("conclusion") or "").lower() == "success" for r in mine):
        return "passed", None
    if any((r.get("status") or "").lower() != "completed" for r in mine):
        return "pending", None
    return "failed", max(mine, key=lambda r: r.get("createdAt") or "")


def decide(pr, *, runs=(), base_prs=(), claim=None, reruns=0, max_reruns=2, update_branch=False,
           updated=False):
    """The next step for one PR in the queue, from `gh pr view --json QUEUE_FIELDS`, the Tests runs
    on its head (`gh run list --json RUN_FIELDS`), and, when it isn't based on main, the PRs whose
    head is its base branch. `reruns` is how many reruns the queue made for it, `updated` whether it
    already merged main in. Pure: everything it needs is in its arguments."""
    n = pr.get("number", "?")
    state = (pr.get("state") or "").upper()
    if state == "MERGED":
        commit = (pr.get("mergeCommit") or {}).get("oid", "?")
        return Step("skip", f"already merged #{n}: {commit}")
    if state == "CLOSED":
        return Step("stop", f"#{n} is closed")
    if claim:
        owner = mwg.latest_claim(pr.get("comments"))
        if owner and owner != claim:
            return Step("stop", f"#{n} is claimed by {owner}")
    base = pr.get("baseRefName") or MAIN
    if base != MAIN:
        below = sorted(base_prs, key=lambda p: (p.get("state") or "").upper() != "OPEN")
        if not below:
            return Step("stop", f"#{n} is based on {base}, which no PR merges")
        if (below[0].get("state") or "").upper() != "MERGED":
            return Step("stop", f"#{n} is stacked on #{below[0].get('number', '?')}, which isn't merged: "
                        "queue that one first")
        return Step("retarget", f"retarget #{n} from {base} to {MAIN}")
    mergeable = (pr.get("mergeable") or "UNKNOWN").upper()
    if mergeable == "CONFLICTING":
        return Step("wait", f"#{n} conflicts with {MAIN}: waiting for a push that fixes it")
    if mergeable != "MERGEABLE":
        return Step("wait", "GitHub to work out whether it merges cleanly")
    head = pr.get("headRefOid") or ""
    verdict, failed = runs_verdict(runs, head)
    if verdict == "none":
        return Step("wait", f"a {WORKFLOW} run on {head[:7]}")
    if verdict == "pending":
        return Step("wait", f"the {WORKFLOW} runs on {head[:7]}")
    if verdict == "passed":
        return Step("merge", f"hand #{n} to merge_when_green")
    run_id = failed.get("databaseId", 0)
    what = (failed.get("conclusion") or "?").lower()
    if update_branch and not updated:
        return Step("update-branch", f"merge {MAIN} into #{n}'s branch (run {run_id}: {what})")
    if reruns < max_reruns:
        return Step("rerun", f"rerun the failed jobs of run {run_id} ({what}, try {reruns + 1})", run=run_id)
    return Step("stop", f"#{n}: run {run_id} {what} after {reruns} rerun{'s' * (reruns != 1)}")


def handle(opts, n, *, gh, sleep, clock, log, merge):
    """Take one PR through the queue. Returns (result line, exit status, merged-or-skipped)."""
    repo = ["--repo", opts.repo] if opts.repo else []
    deadline = clock() + opts.timeout * 60
    reruns, updated, errors, handoffs = 0, False, 0, 0
    waiting = None
    while True:
        try:
            pr = json.loads(gh(["pr", "view", str(n), "--json", QUEUE_FIELDS, *repo]))
            pr.setdefault("number", n)
            base_prs, runs = [], []
            if (pr.get("state") or "").upper() == "OPEN":
                base = pr.get("baseRefName") or MAIN
                if base != MAIN:
                    base_prs = json.loads(gh(["pr", "list", "--head", base, "--state", "all",
                                              "--json", "number,state", *repo]))
                elif (pr.get("mergeable") or "").upper() == "MERGEABLE":
                    runs = json.loads(gh(["run", "list", "--commit", pr.get("headRefOid") or "",
                                          "--workflow", WORKFLOW, "--json", RUN_FIELDS, *repo]))
            step = decide(pr, runs=runs, base_prs=base_prs, claim=opts.session, reruns=reruns,
                          max_reruns=opts.reruns, update_branch=opts.update_branch, updated=updated)
            errors = 0
        except mwg.GhError as e:
            errors += 1
            if errors >= 5:
                return f"error #{n}: {e}", 1, False
            step = Step("wait", f"gh to answer ({e})")
        if step.action == "skip":
            return step.line, 0, True
        if step.action == "stop":
            return step.line, 1, False
        if opts.dry_run:
            verb = "waiting for" if step.action == "wait" else "would"
            return f"#{n}: {verb} {step.line}", 0, True
        try:
            if step.action == "retarget":
                log(step.line)
                gh(["pr", "edit", str(n), "--base", MAIN, *repo])
                waiting = None
                continue
            if step.action == "update-branch":
                log(step.line)
                updated = True
                gh(["pr", "update-branch", str(n), *repo])
                continue
            if step.action == "rerun":
                log(step.line)
                reruns += 1
                gh(["run", "rerun", str(step.run), "--failed", *repo])
                waiting = None
                sleep(opts.interval)     # give GitHub a moment to mark the run as queued again
                continue
        except mwg.GhError as e:
            errors += 1
            if errors >= 5:
                return f"error #{n}: {e}", 1, False
            step = Step("wait", f"gh to answer ({e})")
        if step.action == "merge":
            left = max(1.0, (deadline - clock()) / 60)
            line, status = merge(n, left)
            if status == 0:
                return line, 0, True
            handoffs += 1
            # A check that failed or a conflict after the runs passed: the queue's own steps (rerun,
            # wait for a push) may still get it in; anything else stops the queue.
            if handoffs >= 3 or not (line.startswith("failed") or line.startswith("conflicting")):
                return line, status, False
            log(f"#{n}: {line}")
            continue
        if step.line != waiting:
            log(f"#{n}: waiting for {step.line}")
            waiting = step.line
        if clock() >= deadline:
            return f"timed out #{n} after {opts.timeout:g} min: {waiting}", 3, False
        sleep(opts.interval)


def run_queue(opts, gh=mwg.run_gh, sleep=time.sleep, clock=time.monotonic, log=None, out=None, merge=None):
    """The queue. Returns the exit status; prints one line per PR, then a last line, through `out`.
    `gh`, `sleep`, `clock`, `log`, `out` and `merge` are seams for the tests."""
    log = log or (lambda msg: print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True))
    out = out or (lambda line: print(line, flush=True))

    def merge_when_green(n, minutes):
        argv = ["--pr", str(n), "--timeout", f"{minutes:g}", "--interval", f"{opts.interval:g}"]
        for pattern in opts.skip:
            argv += ["--skip", pattern]
        if opts.session:
            argv += ["--session", opts.session]
        if opts.repo:
            argv += ["--repo", opts.repo]
        log(f"#{n}: merge_when_green {' '.join(argv)}")
        return mwg.watch(mwg.parse_args(argv), gh=gh, sleep=sleep, clock=clock, log=log)

    merge = merge or merge_when_green
    for n in opts.prs:
        line, status, ok = handle(opts, n, gh=gh, sleep=sleep, clock=clock, log=log, merge=merge)
        if not ok:
            out(f"queue stopped at #{n}: {line}")
            return status or 1
        out(line)
    out(f"queue done: {' '.join(map(str, opts.prs))}")
    return 0


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="merge_queue", allow_abbrev=False,
        description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("prs", type=int, nargs="+", metavar="PR", help="the pull requests, in merge order")
    p.add_argument("--session", metavar="NAME",
                   help="own each merge: stop at a PR claimed by another session, post 'merging: NAME'")
    p.add_argument("--skip", action="append", metavar="PATTERN",
                   help="checks merge_when_green leaves out (default: macOS); repeatable")
    p.add_argument("--reruns", type=int, default=2, metavar="N",
                   help="rerun a PR's failed jobs at most this many times (default 2)")
    p.add_argument("--update-branch", action="store_true",
                   help="the first time a PR's runs fail, merge main into its branch instead of a rerun")
    p.add_argument("--timeout", type=float, default=360, metavar="MIN",
                   help="give up on a PR after this many minutes (default 360)")
    p.add_argument("--interval", type=float, default=30, metavar="SEC",
                   help="seconds between polls (default 30)")
    p.add_argument("--dry-run", action="store_true",
                   help="change nothing: say what it would do next for each PR")
    p.add_argument("--repo", "-R", help="OWNER/REPO (default: this clone's)")
    opts = p.parse_args(argv)
    if opts.skip is None:
        opts.skip = ["macOS"]
    return opts


def main(argv=None):
    return run_queue(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
