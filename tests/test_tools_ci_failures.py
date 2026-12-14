"""tools/ci_failures.py: the failures it finds in recorded job logs (excerpts of real Tests jobs,
with GitHub's timestamps and ANSI escape codes), and the report it prints against a stand-in for gh."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import ci_failures as cf  # noqa: E402

# Windows self-hosted job (run 49177959437): pytest -n 8, two failures, then the job's error line.
WINDOWS_LOG = """\ufeff2026-12-13T23:23:45.8619402Z ##[group]Run & $env:PY -m ruff check .
2026-12-13T23:23:45.8620165Z \x1b[36;1m& $env:PY -m ruff check .\x1b[0m
2026-12-13T23:23:47.0972839Z All checks passed!
2026-12-13T23:26:08.3852562Z ........................................................................ [ 99%]
2026-12-13T23:26:26.9647125Z ..............                                                           [100%]
2026-12-13T23:26:26.9647984Z \x1b[31m================================== FAILURES ===================================\x1b[0m
2026-12-13T23:26:26.9648776Z \x1b[31m\x1b[1m______ test_a_controller_sets_the_frame_rate_and_is_sent_what_it_runs_at ______\x1b[0m
2026-12-13T23:26:26.9649810Z [gw0] win32 -- Python 3.12.10 C:\\actions-runner\\ci-venv\\Scripts\\python.exe
2026-12-13T23:26:26.9650955Z tests\\test_lumensynth_app.py:322: in test_a_controller_sets_the_frame_rate_and_is_sent_what_it_runs_at
2026-12-13T23:26:26.9651890Z     assert got["/lumensynth/frame_rate"] == ["50"]
2026-12-13T23:26:26.9652436Z            ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
2026-12-13T23:26:26.9652923Z \x1b[1m\x1b[31mE   KeyError: '/lumensynth/frame_rate'\x1b[0m
2026-12-13T23:26:26.9653687Z _ test_changing_a_parameter_in_the_panel_changes_the_next_frame_and_sends_feedback _
2026-12-13T23:26:26.9654733Z [gw0] win32 -- Python 3.12.10 C:\\actions-runner\\ci-venv\\Scripts\\python.exe
2026-12-13T23:26:26.9655928Z tests\\test_lumensynth_app.py:542: in test_changing_a_parameter_in_the_panel_changes_the_next_frame_and_sends_feedback
2026-12-13T23:26:26.9657042Z     for addr, args in parse_packet(listener.recvfrom(65536)[0]):
2026-12-13T23:26:26.9658366Z E   TimeoutError: timed out
2026-12-13T23:26:26.9658967Z =========================== short test summary info ===========================
2026-12-13T23:26:26.9659831Z SKIPPED [1] tests\\test_lumensynth_audio.py:411: no soundcard here (Windows only)
2026-12-13T23:26:26.9681739Z \x1b[31m=========== \x1b[31m\x1b[1m2 failed\x1b[0m, \x1b[32m2443 passed\x1b[0m, \x1b[33m17 skipped\x1b[0m\x1b[31m in 122.02s (0:02:02)\x1b[0m\x1b[31m ============\x1b[0m
2026-12-13T23:26:27.0916934Z ##[error]Process completed with exit code 1.
"""

# Linux job (run 49177959437): one failure with two E lines, a warnings summary after it.
LINUX_LOG = """2026-12-13T23:29:02.8572917Z tests/test_tools_merge_when_green.py .............................       [100%]
2026-12-13T23:29:02.8573413Z
2026-12-13T23:29:02.8573688Z =================================== FAILURES ===================================
2026-12-13T23:29:02.8574485Z _________________ test_commands_are_coalesced_and_rate_limited _________________
2026-12-13T23:29:02.8575132Z tests/test_lumensynth_ptz.py:275: in test_commands_are_coalesced_and_rate_limited
2026-12-13T23:29:02.8575880Z     assert sum(t <= u < t + 1.0 for u in times) <= 10 + 1
2026-12-13T23:29:02.8576385Z E   assert 12 <= (10 + 1)
2026-12-13T23:29:02.8576969Z E    +  where 12 = sum(<generator object <genexpr> at 0x77041210b220>)
2026-12-13T23:29:02.8577675Z =============================== warnings summary ===============================
2026-12-13T23:29:02.8578466Z tests/test_lumensynth_media.py: 12 warnings
2026-12-13T23:29:02.8579299Z E   not an E line of a test: this is the warnings section
2026-12-13T23:29:02.8620324Z ===== 1 failed, 2385 passed, 42 skipped, 51 warnings in 552.34s (0:09:12) ======
2026-12-13T23:29:03.0407997Z ##[error]Process completed with exit code 1.
"""

# The Windows job's two pytest sessions: the parallel one passed, the timing pass had an error.
TWO_SESSIONS_LOG = """2026-12-13T23:26:26.9681739Z ============ 2443 passed, 17 skipped in 122.02s (0:02:02) ============
2026-12-13T23:26:40.0000000Z ==================================== ERRORS ====================================
2026-12-13T23:26:40.0000001Z ____________________ ERROR at setup of test_store_and_home _____________________
2026-12-13T23:26:40.0000002Z tests\\conftest.py:40: in fake_camera
2026-12-13T23:26:40.0000003Z E   OSError: [WinError 10048] address in use
2026-12-13T23:26:40.0000004Z ========== 30 passed, 2420 deselected, 1 error in 31.50s ==========
"""

LINT_LOG = """2026-12-13T23:23:45.8620165Z \x1b[36;1m& $env:PY -m ruff check .\x1b[0m
2026-12-13T23:23:47.0972839Z tools/x.py:1:8: F401 `os` imported but unused
2026-12-13T23:23:47.0972840Z ##[error]Process completed with exit code 1.
"""


def test_clean_strips_ansi_codes_and_timestamps():
    lines = cf.clean(WINDOWS_LOG)
    assert lines[1] == "& $env:PY -m ruff check ."
    assert not any("\x1b" in line for line in lines)
    assert lines[0].startswith("##[group]")


def test_the_windows_log_gives_both_failures_their_e_lines_and_the_summary():
    report = cf.parse_log(WINDOWS_LOG)
    assert report["tests"] == [
        ("test_a_controller_sets_the_frame_rate_and_is_sent_what_it_runs_at",
         "tests\\test_lumensynth_app.py:322", ["E   KeyError: '/lumensynth/frame_rate'"]),
        ("test_changing_a_parameter_in_the_panel_changes_the_next_frame_and_sends_feedback",
         "tests\\test_lumensynth_app.py:542", ["E   TimeoutError: timed out"]),
    ]
    assert report["summaries"] == ["2 failed, 2443 passed, 17 skipped in 122.02s (0:02:02)"]


def test_e_lines_after_the_failures_section_are_not_taken():
    report = cf.parse_log(LINUX_LOG)
    assert report["tests"] == [("test_commands_are_coalesced_and_rate_limited",
                                "tests/test_lumensynth_ptz.py:275",
                                ["E   assert 12 <= (10 + 1)",
                                 "E    +  where 12 = sum(<generator object <genexpr> at 0x77041210b220>)"])]
    assert report["summaries"] == ["1 failed, 2385 passed, 42 skipped, 51 warnings in 552.34s (0:09:12)"]


def test_each_pytest_session_adds_its_summary_and_errors_count_as_failures():
    report = cf.parse_log(TWO_SESSIONS_LOG)
    assert report["summaries"] == ["2443 passed, 17 skipped in 122.02s (0:02:02)",
                                   "30 passed, 2420 deselected, 1 error in 31.50s"]
    assert report["tests"] == [("ERROR at setup of test_store_and_home", "tests\\conftest.py:40",
                                ["E   OSError: [WinError 10048] address in use"])]


def test_traceback_frame_separators_are_not_tests_and_a_bare_q_summary_counts():
    log = """=== FAILURES ===
___ test_deep ___
tests/test_a.py:10: in test_deep
    helper()
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _
tests/helpers.py:3: in helper
E   ValueError: no
1 failed, 9 passed in 3.10s
"""
    report = cf.parse_log(log)
    assert report["tests"] == [("test_deep", "tests/helpers.py:3", ["E   ValueError: no"])]
    assert report["summaries"] == ["1 failed, 9 passed in 3.10s"]


def test_a_job_that_failed_outside_pytest_shows_its_error_lines():
    lines = cf.format_job("Lint and tests", "failure", cf.parse_log(LINT_LOG))
    assert lines == ["  Lint and tests: failure", "    ##[error] Process completed with exit code 1."]


def test_long_e_lines_are_cut_short():
    log = "=== FAILURES ===\n___ test_x ___\n" + "".join(f"E   line {i}\n" for i in range(20))
    lines = cf.format_job("job", "failure", cf.parse_log(log))
    assert lines[-1] == f"      ... {20 - cf.E_LINES_PER_TEST} more E lines"


# ---- report(): against a stand-in for gh -------------------------------------------------------

def fake_gh(runs, jobs, logs, refuse_flag=False):
    calls = []

    def gh(args):
        calls.append(args)
        if args[:2] == ["pr", "view"]:
            return json.dumps({"headRefOid": "a" * 40})
        if args[:2] == ["run", "list"]:
            return json.dumps([{"databaseId": r["id"]} for r in runs])
        path = args[-1]
        if path.endswith("/logs"):
            if refuse_flag and "--allow-escape-sequences" in args:
                raise cf.GhError("unknown flag: --allow-escape-sequences")
            return logs[int(path.split("/")[-2])]
        if "/attempts/" in path:
            run_id, attempt = path.split("/runs/")[1].split("/jobs")[0].split("/attempts/")
            return json.dumps({"jobs": jobs[(int(run_id), int(attempt))]})
        if "/runs/" in path:
            return json.dumps(next(r for r in runs if str(r["id"]) == path.rsplit("/", 1)[1]))
        raise AssertionError(f"unexpected gh {args}")

    gh.calls = calls
    return gh


def job(id, name, conclusion, status="completed"):
    return {"id": id, "name": name, "status": status, "conclusion": conclusion}


def report(argv, gh):
    out = []
    status = cf.report(cf.parse_args(argv), gh=gh, out=out.append)
    return status, out


def test_a_pr_report_covers_each_attempt_and_a_run_still_going():
    runs = [{"id": 5, "run_attempt": 2, "status": "in_progress", "head_branch": "b"}]
    jobs = {(5, 1): [job(1, "GL tests (Linux)", "failure"), job(2, "Lint and tests (Windows)", "cancelled")],
            (5, 2): [job(3, "Lint and tests (Windows)", "failure"), job(4, "GL tests (Linux)", None, "in_progress")]}
    status, out = report(["--pr", "9"], fake_gh(runs, jobs, {1: LINUX_LOG, 3: WINDOWS_LOG}))
    assert status == 0
    assert out[0] == "run 5 attempt 1 (b, completed)"
    assert out[1] == "  GL tests (Linux): failure"
    assert "    test_commands_are_coalesced_and_rate_limited  (tests/test_lumensynth_ptz.py:275)" in out
    assert "run 5 attempt 2 (b, in_progress, 1 job still going)" in out
    assert out[-1] == "    2 failed, 2443 passed, 17 skipped in 122.02s (0:02:02)"


def test_older_gh_without_the_escape_flag_still_gets_the_log():
    runs = [{"id": 5, "run_attempt": 1, "status": "completed", "head_branch": "b"}]
    gh = fake_gh(runs, {(5, 1): [job(1, "GL", "failure")]}, {1: LINUX_LOG}, refuse_flag=True)
    status, out = report(["--run", "5"], gh)
    assert status == 0 and "    test_commands_are_coalesced_and_rate_limited  (tests/test_lumensynth_ptz.py:275)" in out


def test_no_failures_and_no_runs_are_said_so():
    runs = [{"id": 5, "run_attempt": 1, "status": "completed", "head_branch": "b"}]
    _, out = report(["--run", "5"], fake_gh(runs, {(5, 1): [job(1, "GL", "success")]}, {}))
    assert out[-2:] == ["  no failed jobs", "no failures"]
    _, out = report(["--pr", "9"], fake_gh([], {}, {}))
    assert out == [f"no Tests run on #9's head {'a' * 7} yet"]


def test_help_runs():
    p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "ci_failures.py"), "--help"],
                       capture_output=True, text=True)
    assert p.returncode == 0 and "--log-failed" in p.stdout


@pytest.mark.parametrize("argv", [[], ["--pr", "1", "--run", "2"]])
def test_bad_arguments_are_refused(argv):
    with pytest.raises(SystemExit) as e:
        cf.parse_args(argv)
    assert e.value.code == 2
