"""Print the failing tests of a pull request's Tests runs, from their job logs: which tests failed,
their `E` lines, and pytest's summary line, for every failed job of every attempt.

    python tools/ci_failures.py --pr 371
    python tools/ci_failures.py --run 49175474683

--pr takes every Tests run on the PR's head commit (a push can start two); --run takes one run.
It reads each failed job's log through `gh api repos/{owner}/{repo}/actions/jobs/<id>/logs` and
strips ANSI escape codes, so it works while a run is still going (as soon as a job has finished),
which `gh run view --log-failed` doesn't. A job that failed outside pytest (lint, install) shows its
`##[error]` lines instead.
"""
import argparse
import json
import re
import subprocess
import sys

WORKFLOW = "Tests"
FAILED_CONCLUSIONS = {"failure", "timed_out", "startup_failure"}
E_LINES_PER_TEST = 12

ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b[@-_]")
STAMP = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z ?")
SECTION = re.compile(r"^=+ (.+?) =+$")
TEST_HEADER = re.compile(r"^_+ ([^_ ].*?) _+$")     # not the `_ _ _ _` between traceback frames
LOCATION = re.compile(r"^(\S+\.py):(\d+): ")
SUMMARY = re.compile(r"\b(passed|failed|errors?|skipped|deselected|xfailed|xpassed)\b.* in [\d.]+s\b")
BARE_SUMMARY = re.compile(r"^\d+ (passed|failed|errors?|skipped|deselected)\b.* in [\d.]+s\b")   # pytest -q


def clean(text):
    """The log's lines without ANSI escape codes or the timestamps GitHub puts before each."""
    return [STAMP.sub("", ANSI.sub("", line)) for line in text.splitlines()]


def parse_log(text):
    """From one job's log: {"tests": [(name, where, [E lines])], "summaries": [pytest's summary
    lines], "errors": [##[error] lines]}. A log may hold more than one pytest session (the timing
    pass runs after the rest); each adds its summary line."""
    tests, summaries, errors = [], [], []
    in_failures = False
    current = None
    for line in clean(text):
        if line.startswith("##[error]"):
            errors.append(line[len("##[error]"):].strip())
            continue
        section = SECTION.match(line)
        if section:
            title = section.group(1).strip()
            in_failures = title in ("FAILURES", "ERRORS")
            current = None
            if SUMMARY.search(title):
                summaries.append(title)
            continue
        if BARE_SUMMARY.match(line):
            summaries.append(line.strip())
            in_failures = False
            continue
        if not in_failures:
            continue
        header = TEST_HEADER.match(line)
        if header:
            current = [header.group(1).strip(), "", []]
            tests.append(current)
            continue
        if current is None:
            continue
        where = LOCATION.match(line)
        if where and not current[2]:
            current[1] = f"{where.group(1)}:{where.group(2)}"
        elif line == "E" or line.startswith("E "):
            current[2].append(line.rstrip())
    return {"tests": [tuple(t) for t in tests], "summaries": summaries, "errors": errors}


def format_job(name, conclusion, report):
    """The lines printed for one failed job."""
    out = [f"  {name}: {conclusion}"]
    for test, where, e_lines in report["tests"]:
        out.append(f"    {test}" + (f"  ({where})" if where else ""))
        shown = e_lines[:E_LINES_PER_TEST]
        out += [f"      {e}" for e in shown]
        if len(e_lines) > len(shown):
            out.append(f"      ... {len(e_lines) - len(shown)} more E lines")
    out += [f"    {s}" for s in report["summaries"]]
    if not report["tests"] and not report["summaries"]:
        out += [f"    ##[error] {e}" for e in report["errors"]] or ["    (no pytest failures in its log)"]
    return out


class GhError(Exception):
    pass


def run_gh(args):
    p = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        lines = (p.stderr or p.stdout or "").strip().splitlines()
        raise GhError(lines[-1] if lines else f"gh exited {p.returncode}")
    return p.stdout


def job_log(gh, api, job_id):
    """A job's log text. gh 2.9x and later refuse to print escape codes unless asked to."""
    path = f"{api}/actions/jobs/{job_id}/logs"
    try:
        return gh(["api", "--allow-escape-sequences", path])
    except GhError as e:
        if "allow-escape-sequences" not in str(e):
            raise
        return gh(["api", path])


def report(opts, gh=run_gh, out=print):
    """Print the failures; returns the exit status (0, or 1 when gh failed)."""
    api = f"repos/{opts.repo}" if opts.repo else "repos/{owner}/{repo}"
    repo = ["--repo", opts.repo] if opts.repo else []
    try:
        if opts.run:
            runs = [json.loads(gh(["api", f"{api}/actions/runs/{opts.run}"]))]
        else:
            head = json.loads(gh(["pr", "view", str(opts.pr), "--json", "headRefOid", *repo]))["headRefOid"]
            listed = json.loads(gh(["run", "list", "--commit", head, "--workflow", WORKFLOW,
                                    "--json", "databaseId", *repo]))
            if not listed:
                out(f"no {WORKFLOW} run on #{opts.pr}'s head {head[:7]} yet")
                return 0
            runs = [json.loads(gh(["api", f"{api}/actions/runs/{r['databaseId']}"]))
                    for r in sorted(listed, key=lambda r: r["databaseId"])]
        any_failed = False
        for run in runs:
            for attempt in range(1, (run.get("run_attempt") or 1) + 1):
                jobs = json.loads(gh(["api", f"{api}/actions/runs/{run['id']}/attempts/{attempt}/jobs"
                                      "?per_page=100"])).get("jobs", [])
                failed = [j for j in jobs if (j.get("conclusion") or "") in FAILED_CONCLUSIONS]
                going = [j for j in jobs if j.get("status") != "completed"]
                state = run.get("status") if attempt == run.get("run_attempt") else "completed"
                out(f"run {run['id']} attempt {attempt} ({run.get('head_branch', '?')}, {state}"
                    + (f", {len(going)} job{'s' * (len(going) != 1)} still going" if going else "") + ")")
                cancelled = sum((j.get("conclusion") or "") == "cancelled" for j in jobs)
                if not failed:
                    out("  no failed jobs" + (" yet" if going else "")
                        + (f" ({cancelled} cancelled)" if cancelled else ""))
                for job in failed:
                    any_failed = True
                    for line in format_job(job.get("name", "?"), job["conclusion"],
                                           parse_log(job_log(gh, api, job["id"]))):
                        out(line)
        if not any_failed:
            out("no failures")
    except GhError as e:
        out(f"error: {e}")
        return 1
    return 0


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="ci_failures", allow_abbrev=False,
                                description=__doc__.split("\n\n")[0], epilog=__doc__.split("\n\n", 1)[1],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--pr", type=int, help="the pull request: every Tests run on its head commit")
    which.add_argument("--run", type=int, metavar="ID", help="one workflow run, every attempt of it")
    p.add_argument("--repo", "-R", help="OWNER/REPO (default: this clone's)")
    return p.parse_args(argv)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    return report(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
