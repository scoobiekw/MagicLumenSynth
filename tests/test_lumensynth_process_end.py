"""The end of the app's process (lumensynth/process_end.py): once the app has shut down, the
process ends there and then, whatever a library would do as it unloads. A copy that was still
receiving an NDI|HX camera when it exited waited for ever inside NDI's library, and could not be
stopped until Windows restarted (2026-12-22)."""
import os
import subprocess
import sys
import textwrap
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from lumensynth import process_end  # noqa: E402

LONG = 600                  # s: what a stuck exit is made to wait, far past WAIT
WAIT = 60                   # s: a process that ends directly is long gone by then, on a busy machine too


def run(body, *args):
    """Run `body` (a script, with lumensynth importable) as a process of its own: (exit code, stdout, seconds)."""
    start = time.monotonic()
    done = subprocess.run([sys.executable, "-c", f"import sys\nsys.path.insert(0, {ROOT!r})\n" + textwrap.dedent(body), *args],
                          capture_output=True, text=True, timeout=WAIT, cwd=ROOT)
    return done.returncode, done.stdout, time.monotonic() - start


STUCK = f"""
    import atexit, threading, time
    from lumensynth import process_end
    atexit.register(time.sleep, {LONG})                                   # what a normal exit would run
    threading.Thread(target=time.sleep, args=({LONG},)).start()           # and a thread it would wait for
    print("shut down")
"""


def test_end_ends_the_process_at_once_with_its_code_and_what_it_printed():
    code, out, took = run(STUCK + "    process_end.end(7)\n")
    assert (code, out.strip()) == (7, "shut down") and took < WAIT


def test_end_runs_what_it_is_given_first_and_a_failure_there_doesnt_keep_the_process():
    code, out, _ = run(STUCK + """
    def last():
        print("deinitialised")
    def broken():
        raise RuntimeError("no")
    process_end.end(0, before=(broken, last))
""")
    assert (code, out.split()) == (0, ["shut", "down", "deinitialised"])


def test_the_log_file_has_its_last_line(tmp_path):
    log = tmp_path / "app.log"
    code, _, _ = run(STUCK + """
    import logging
    import logging.handlers
    held = logging.handlers.MemoryHandler(1000, target=logging.FileHandler(sys.argv[1]))     # written when flushed
    logging.basicConfig(handlers=[held], level=logging.INFO)
    logging.getLogger("lumensynth").info("stopped")
    process_end.end(0)
""", str(log))
    assert code == 0 and "stopped" in log.read_text()


@pytest.mark.parametrize("main, code, said", [
    ("lambda: 3", 3, ""),
    ("lambda: None", 0, ""),
    ("lambda: sys.exit(2)", 2, ""),                         # argparse's way out
    ("lambda: sys.exit('bad --size')", 1, "bad --size"),
    ("lambda: 1 / 0", 1, "ZeroDivisionError"),
])
def test_run_ends_with_what_main_returned_or_raised(main, code, said):
    done = subprocess.run([sys.executable, "-c", f"import sys\nsys.path.insert(0, {ROOT!r})\n"
                           f"from lumensynth import process_end\nprocess_end.run({main})\n"],
                          capture_output=True, text=True, timeout=WAIT, cwd=ROOT)
    assert done.returncode == code and said in done.stderr


def test_run_ends_directly_on_windows_and_as_python_does_elsewhere(monkeypatch):
    ended, left = [], []
    monkeypatch.setattr(process_end, "end", lambda code, before=(): ended.append((code, tuple(before))))
    monkeypatch.setattr(process_end.sys, "exit", left.append)
    monkeypatch.setattr(process_end.sys, "platform", "win32")
    process_end.run(lambda: 4, before=(len,))
    monkeypatch.setattr(process_end.sys, "platform", "darwin")
    process_end.run(lambda: 5, before=(len,))
    assert ended == [(4, (len,))] and left == [5]


def test_both_entry_points_end_through_it():
    for path in ("lumensynth/__main__.py", "lumensynth_app.py"):
        with open(os.path.join(ROOT, path), encoding="utf-8") as f:
            text = f.read()
        assert "process_end.run(main" in text and "sys.exit(main())" not in text, path


def test_the_app_still_says_how_it_is_run_and_refuses_a_bad_size():
    usage = subprocess.run([sys.executable, "-m", "lumensynth", "--help"], capture_output=True, text=True, timeout=WAIT, cwd=ROOT)
    assert usage.returncode == 0 and "--no-window" in usage.stdout
    bad = subprocess.run([sys.executable, "-m", "lumensynth", "--size", "wide"], capture_output=True, text=True, timeout=WAIT, cwd=ROOT)
    assert bad.returncode == 2 and "--size must be WIDTHxHEIGHT" in bad.stderr
