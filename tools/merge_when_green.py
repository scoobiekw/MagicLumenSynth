"""Watch a pull request and merge it once every check has passed: the "merge when green" loop.

    python tools/merge_when_green.py --pr 240
    python tools/merge_when_green.py --pr 240 --new-head                # a merge of main is about to be pushed
    python tools/merge_when_green.py --pr 240 --skip macOS --after-run 12345678 --timeout 90
    python tools/merge_when_green.py --pr 240 --session my-session       # post and honour "merging: my-session"
    python tools/merge_when_green.py --pr 240 --dry-run                  # everything but the merge (and the claim)

The PowerShell spellings from scoobiekw/MagicLumenSynth#228 work too: -Pr, -NewHead, -Skip, -AfterRun,
-Timeout, -Session, -TakeOver, -DryRun.

It polls `gh` (every --interval seconds) and, in this order:
  - stops if the PR is closed or already merged, or (with --session) another session claimed it;
  - with --new-head, waits until the PR's head differs from the one it had at the start;
  - waits while any check is pending (or none has been reported yet), stops if one failed or was
    cancelled (a rerun replaces the run it reran; a cancelled run beside a passing run of the same
    check counts as passed); --skip leaves out checks whose name or workflow matches a pattern (a
    regex, any case);
  - with --after-run, waits for that workflow run too and stops unless it succeeded;
  - waits while GitHub's mergeable state is UNKNOWN, stops if CONFLICTING;
  - waits while a release is in progress, since a merge then would cancel the release's Tests run
    (a newer commit on main cancels main's older run): main's head is a version commit
    (`MagicLumenSynth 0.2.34`, as release.ps1 makes) whose Tests run hasn't finished (or, for 10
    minutes, hasn't started), or release.ps1's lock is held (release.lock in this clone's git
    folder, which every worktree shares: release.ps1 holds it from its push until its Tests run
    ends, also when it releases a head that isn't a version commit, as a run again after a cancelled
    run does). It checks just before it merges: a release pushed in the second between the two can
    still be cancelled;
  - and merges when MERGEABLE, with `gh pr merge --merge --match-head-commit <the head it checked>`, never --auto (main's ruleset
    requires no checks, so --auto would merge at once).

It prints progress to stderr and one result line to stdout, so it suits a background task:
  merged #240: <merge commit>   would merge #240 at <head>   already merged #240: <merge commit>
  failed #240: <check>, ...     run 12345678 failed: failure  conflicting #240   closed #240
  claimed by <name>             timed out #240 after 60 min: <what it was waiting for>
  error #240: <what gh said>
Exit status: 0 merged (or would merge, or already merged), 1 stopped, 3 timed out.

A check that failed because of a known flaky test (an issue labelled `flaky`) stops it too: rerun the
job (`gh run rerun <id> --failed`) and start it again.

--session (scoobiekw/MagicLumenSynth#230): one session owns each PR's merge, recorded as a PR comment
`merging: <session>`; a comment whose trimmed body starts with `merging: ` is a claim, the rest of it
the owner, and the latest claim wins. With --session NAME it refuses a PR whose latest claim names
another session (posting nothing), posts `merging: NAME` unless the latest claim is already its own,
and stops if another session takes the PR over while it waits. --take-over posts its claim even when
another session holds the PR (that session has ended).
"""
import argparse
import ctypes
import datetime
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass

PENDING_STATES = {"PENDING", "EXPECTED", "QUEUED", "IN_PROGRESS", "WAITING", "REQUESTED"}
PASSED = {"SUCCESS", "NEUTRAL", "SKIPPED"}
PR_FIELDS = "state,headRefOid,mergeable,statusCheckRollup,comments,mergeCommit"
CLAIM = "merging: "
VERSION_COMMIT = re.compile(r"MagicLumenSynth \d+\.\d+\.\d+(-rc\.\d+)?")
TESTS = "Tests"
START_WAIT = 10 * 60       # seconds a version commit's Tests run may take to appear before it isn't waited for
LOCK_NAME = "release.lock"
LOCK_MAX = 3 * 3600        # seconds after which a lock is left behind, whatever its process


@dataclass
class Decision:
    action: str          # "wait", "merge" or "stop"
    line: str            # what it waits for, or the result line
    ok: bool = False     # for "stop": a good end (already merged)


def check_name(check):
    """A check's name as `gh pr checks` shows it: the job's (or status context's) name."""
    return check.get("name") or check.get("context") or "?"


def _cancelled(check):
    return (check.get("status") or "").upper() == "COMPLETED" and \
        (check.get("conclusion") or "").upper() == "CANCELLED"


def _passed(check):
    return (check.get("status") or "").upper() == "COMPLETED" and \
        (check.get("conclusion") or "").upper() in PASSED


def latest_checks(rollup):
    """The rollup with only the latest run of each check: a rerun job is listed beside the run it
    replaced, as `gh pr checks` (which drops the older one) doesn't show. One exception: when the
    latest run was cancelled and another run of the same check on this commit passed, the pass
    wins. A push can start two runs for one commit and cancel one of them; which of the two started
    last says nothing about the commit."""
    runs = {}
    for check in rollup or []:
        key = (check.get("__typename"), check.get("workflowName"), check_name(check))
        runs.setdefault(key, []).append(check)
    chosen = []
    for checks in runs.values():
        # A queued job has no startedAt yet: it is the newest. sorted() is stable: ties keep order.
        ordered = sorted(checks, key=lambda c: c.get("startedAt") or "~")
        latest = ordered[-1]
        if _cancelled(latest):
            latest = next((c for c in reversed(ordered) if _passed(c)), latest)
        chosen.append(latest)
    return chosen


def check_states(rollup, skip=()):
    """The names of the pending and the failed checks in a statusCheckRollup (the latest run of each),
    leaving out those whose name or workflow matches a --skip pattern."""
    pending, failed = [], []
    for check in latest_checks(rollup):
        name = check_name(check)
        where = f"{check.get('workflowName') or ''} {name}"
        if any(re.search(p, where, re.IGNORECASE) for p in skip):
            continue
        if check.get("__typename") == "StatusContext":
            state = (check.get("state") or "PENDING").upper()
            if state in PENDING_STATES:
                pending.append(name)
            elif state not in PASSED:
                failed.append(name)
            continue
        if (check.get("status") or "").upper() != "COMPLETED":
            pending.append(name)
        elif (check.get("conclusion") or "").upper() not in PASSED:
            failed.append(name)
    return pending, failed


def latest_claim(comments):
    """Who the latest claim on a PR names (a comment whose trimmed body starts with `merging: `; the
    rest of it, trimmed, is the owner), or None."""
    owner = None
    for comment in comments or []:
        body = (comment.get("body") or "").strip()
        if body.startswith(CLAIM) and body[len(CLAIM):].strip():
            owner = body[len(CLAIM):].strip()
    return owner


def decide(pr, number, *, start_head, new_head=False, skip=(), run=None, claim=None):
    """What to do next, from `gh pr view --json` output (and `gh run view --json status,conclusion`
    for --after-run). Pure: everything it needs is in its arguments."""
    state = (pr.get("state") or "").upper()
    if state == "MERGED":
        commit = (pr.get("mergeCommit") or {}).get("oid", "?")
        return Decision("stop", f"already merged #{number}: {commit}", ok=True)
    if state == "CLOSED":
        return Decision("stop", f"closed #{number}")
    if claim:
        owner = latest_claim(pr.get("comments"))
        if owner and owner != claim:
            return Decision("stop", f"claimed by {owner}")
    head = pr.get("headRefOid")
    if new_head and head == start_head:
        return Decision("wait", f"a new head (still {(head or '?')[:7]})")
    rollup = pr.get("statusCheckRollup") or []
    pending, failed = check_states(rollup, skip)
    if failed:
        return Decision("stop", f"failed #{number}: {', '.join(failed)}")
    if pending:
        return Decision("wait", f"checks: {', '.join(pending)}")
    if not rollup:
        return Decision("wait", "checks to be reported")
    if run is not None:
        if (run.get("status") or "").upper() != "COMPLETED":
            return Decision("wait", f"run {run.get('databaseId', '?')}: {run.get('status', '?').lower()}")
        conclusion = (run.get("conclusion") or "").upper()
        if conclusion != "SUCCESS":
            return Decision("stop", f"run {run.get('databaseId', '?')} failed: {conclusion.lower() or '?'}")
    mergeable = (pr.get("mergeable") or "UNKNOWN").upper()
    if mergeable == "CONFLICTING":
        return Decision("stop", f"conflicting #{number}")
    if mergeable != "MERGEABLE":
        return Decision("wait", "GitHub to work out whether it merges cleanly")
    return Decision("merge", head)


def release_hold(commit, runs, now=None):
    """What a merge must wait for while a release is in progress, or None. `commit` is main's head
    (`gh api repos/OWNER/REPO/commits/main`); `runs` the workflow runs on it
    (`.../actions/runs?head_sha=SHA`), or None when it isn't a version commit and they weren't
    fetched. A version commit with no Tests run yet counts as in progress for START_WAIT after it
    was committed: GitHub takes a moment to start it, but one that never starts mustn't hold every
    merge. `now`: a timezone-aware datetime (default: now). Pure but for that default."""
    if not is_version_commit(commit):
        return None
    title = _title(commit)
    sha = ((commit or {}).get("sha") or "?")[:7]
    tests = [r for r in runs or [] if r.get("name") == TESTS]
    if tests and all((r.get("status") or "").lower() == "completed" for r in tests):
        return None
    if not tests:
        when = (((commit or {}).get("commit") or {}).get("committer") or {}).get("date")
        try:
            at = datetime.datetime.fromisoformat(when.replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            at = None
        now = now or datetime.datetime.now(datetime.timezone.utc)
        if at is not None and (now - at).total_seconds() > START_WAIT:
            return None
    state = "to start" if not tests else "to finish"
    return f"the release's Tests run on main ({title}, {sha}) {state}: merging now would cancel it"


def _title(commit):
    message = ((commit or {}).get("commit") or {}).get("message") or ""
    return message.splitlines()[0].strip() if message.strip() else ""


def is_version_commit(commit):
    """Whether a commit (`gh api .../commits/SHA`) is release.ps1's version commit."""
    return bool(VERSION_COMMIT.fullmatch(_title(commit)))


def lock_path():
    """release.lock in this clone's git folder (the one every worktree shares), or None outside git."""
    try:
        p = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                           capture_output=True, text=True, cwd=os.path.dirname(os.path.abspath(__file__)))
    except OSError:
        return None
    return os.path.join(p.stdout.strip(), LOCK_NAME) if p.returncode == 0 and p.stdout.strip() else None


def _alive(pid):
    """Whether process `pid` is running (os.kill(pid, 0) ends a process on Windows: not that)."""
    if sys.platform == "win32":
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259    # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def lock_hold(path, alive=_alive, now=time.time):
    """What a merge must wait for while release.ps1 holds its lock (JSON: pid, version, started in
    Unix seconds), or None: no lock, or one left behind (its process gone, or older than LOCK_MAX)."""
    if not path:
        return None
    try:
        with open(path, encoding="utf-8-sig") as f:
            lock = json.load(f)
        pid, started = int(lock["pid"]), float(lock["started"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if now() - started > LOCK_MAX or not alive(pid):
        return None
    return (f"release.ps1's release of {lock.get('version', '?')} (pid {pid}) to finish its Tests run: "
            "merging now would cancel it")


class GhError(Exception):
    pass


def run_gh(args):
    """Run gh, returning its stdout; raises GhError with its stderr when it fails."""
    p = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8")
    if p.returncode != 0:
        lines = (p.stderr or p.stdout or "").strip().splitlines()
        raise GhError(lines[-1] if lines else f"gh exited {p.returncode}")
    return p.stdout


def watch(opts, gh=run_gh, sleep=time.sleep, clock=time.monotonic, log=None, lock=None):
    """The polling loop. Returns (result line, exit status). `gh`, `sleep`, `clock`, `log` and `lock`
    (what release.ps1's lock holds the merge for, or None) are seams for the tests."""
    lock = lock or (lambda: lock_hold(lock_path()))
    log = log or (lambda msg: print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True))
    n = opts.pr
    repo = ["--repo", opts.repo] if opts.repo else []
    errors = merge_failures = 0

    def view():
        return json.loads(gh(["pr", "view", str(n), "--json", PR_FIELDS, *repo]))

    def gh_error(e):
        return f"error #{n}: {e}"

    def release():
        api = f"repos/{opts.repo or '{owner}/{repo}'}"
        commit = json.loads(gh(["api", f"{api}/commits/main"]))
        runs = None
        if is_version_commit(commit):
            runs = json.loads(gh(["api", f"{api}/actions/runs?head_sha={commit.get('sha')}"])).get("workflow_runs")
        return lock() or release_hold(commit, runs)

    try:
        pr = view()
    except GhError as e:
        return gh_error(e), 1
    start_head = pr.get("headRefOid")
    if opts.session and not opts.dry_run and (pr.get("state") or "").upper() == "OPEN":
        owner = latest_claim(pr.get("comments"))
        if owner and owner != opts.session and not opts.take_over:
            return f"claimed by {owner}", 1
        if owner != opts.session:
            try:
                gh(["pr", "comment", str(n), "--body", f"merging: {opts.session}", *repo])
                log(f"posted 'merging: {opts.session}' on #{n}")
                pr = view()
            except GhError as e:
                return gh_error(e), 1
    deadline = clock() + opts.timeout * 60
    waiting = None
    while True:
        try:
            run = None
            if opts.after_run:
                run = json.loads(gh(["run", "view", str(opts.after_run),
                                     "--json", "databaseId,status,conclusion", *repo]))
            d = decide(pr, n, start_head=start_head, new_head=opts.new_head, skip=opts.skip,
                       run=run, claim=opts.session)
            if d.action == "merge":
                hold = release()
                if hold:
                    d = Decision("wait", hold)
            errors = 0
        except GhError as e:
            errors += 1
            if errors >= 5:
                return gh_error(e), 1
            d = Decision("wait", f"gh to answer ({e})")
        if d.action == "stop":
            return d.line, 0 if d.ok else 1
        if d.action == "merge":
            if opts.dry_run:
                return f"would merge #{n} at {d.line}", 0
            try:
                gh(["pr", "merge", str(n), "--merge", "--match-head-commit", d.line, *repo])
                pr = view()
                commit = (pr.get("mergeCommit") or {}).get("oid", "?")
                return f"merged #{n}: {commit}", 0
            except GhError as e:
                merge_failures += 1
                if merge_failures >= 3:
                    return gh_error(e), 1
                d = Decision("wait", f"another try at the merge ({e})")
        if d.line != waiting:
            log(f"#{n}: waiting for {d.line}")
            waiting = d.line
        if clock() >= deadline:
            return f"timed out #{n} after {opts.timeout:g} min: {waiting}", 3
        sleep(opts.interval)
        try:
            pr = view()
        except GhError as e:
            errors += 1
            if errors >= 5:
                return gh_error(e), 1


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="merge_when_green", allow_abbrev=False,
        description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--pr", "-Pr", type=int, required=True, help="the pull request's number")
    p.add_argument("--new-head", "-NewHead", action="store_true",
                   help="first wait until the PR's head differs from the one it has now")
    p.add_argument("--skip", "-Skip", action="append", default=[], metavar="PATTERN",
                   help="leave out checks whose name or workflow matches this regex (any case); repeatable")
    p.add_argument("--after-run", "-AfterRun", type=int, metavar="RUN_ID",
                   help="also wait for this workflow run, and merge only if it succeeded")
    p.add_argument("--timeout", "-Timeout", type=float, default=60, metavar="MIN",
                   help="give up after this many minutes (default 60)")
    p.add_argument("--interval", "-Interval", type=float, default=20, metavar="SEC",
                   help="seconds between polls (default 20)")
    p.add_argument("--session", "-Session", metavar="NAME",
                   help="own the merge: refuse a PR claimed by another session, post 'merging: NAME'")
    p.add_argument("--take-over", "-TakeOver", action="store_true",
                   help="with --session, take the PR over from another session that has ended")
    p.add_argument("--dry-run", "-DryRun", action="store_true",
                   help="do everything but the merge and the claim comment")
    p.add_argument("--repo", "-R", help="OWNER/REPO (default: this clone's)")
    opts = p.parse_args(argv)
    if opts.take_over and not opts.session:
        p.error("--take-over needs --session")
    for pattern in opts.skip:
        try:
            re.compile(pattern)
        except re.error as e:
            p.error(f"--skip {pattern!r}: {e}")
    return opts


def main(argv=None):
    line, status = watch(parse_args(argv))
    print(line, flush=True)
    return status


if __name__ == "__main__":
    sys.exit(main())
