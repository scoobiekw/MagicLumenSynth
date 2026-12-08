"""MagicLumenSynth's window (#59): how the app shows its page, and --self-test, which opens the
real window and reads the started page from inside it."""
import builtins
import importlib
import json
import os
import subprocess
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumensynth import window  # noqa: E402
from lumensynth.version import APP_VERSION  # noqa: E402
from lumensynth.window import launch_mode  # noqa: E402
from test_lumensynth_app import free_tcp_port, free_udp_port  # noqa: E402


def test_python_m_lumensynth_opens_its_own_window_by_default():
    assert launch_mode([], {}) == "window"


def test_the_browser_can_be_chosen_instead():
    assert launch_mode(["--browser"], {}) == "browser"


@pytest.mark.parametrize("argv, env", [
    (["--no-window"], {}),
    ([], {"LUMENSYNTH_NO_WINDOW": "1"}),                # tests and dev
])
def test_runs_without_a_window_show_nothing(argv, env):
    assert launch_mode(argv, env) == "none"
    assert launch_mode(argv + ["--browser"], env) == "none"


def test_its_title_is_magic_lumensynths_not_magic_moire_studios():
    assert window.TITLE == "Magic LumenSynth"


def test_without_pywebview_the_caller_falls_back_to_the_browser(monkeypatch, tmp_path):
    real = builtins.__import__

    def no_webview(name, *a, **k):
        if name == "webview":
            raise ImportError("No module named 'webview'")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_webview)
    stopped = threading.Event()
    assert window.run("http://127.0.0.1:1", stopped, stopped.set, str(tmp_path)) is False
    assert not stopped.is_set()                           # the app is left running for the browser


# --self-test's verdict on what it read from the page in the window (its exit code).
WORKS = {"ready": True, "title": "Magic LumenSynth", "instances": 4, "frames": 12}


@pytest.mark.parametrize("change, result", [
    ({}, 0),
    ({"frames": 0}, 2),                 # the page works, but no frames came: the host can't draw (no GPU)
    ({"instances": 0, "frames": 0}, 2),
    ({"ready": False}, 1),              # the page never started
    ({"title": "Magic Moire Studio"}, 1),
])
def test_the_self_test_passes_only_a_window_whose_preview_gets_frames(change, result):
    assert window.check({**WORKS, **change}) == result


def test_a_self_test_that_never_got_a_window_fails(tmp_path):
    report = {"error": "no app window"}
    assert window.write_report(report, str(tmp_path / "self-test.json")) == 1
    assert json.loads((tmp_path / "self-test.json").read_text())["result"] == 1


def _gl_available():
    try:
        importlib.import_module("moderngl").create_standalone_context(require=330).release()
        return True
    except Exception:
        return False


def test_self_test_opens_the_window_and_the_preview_gets_frames(tmp_path):
    """The real thing: python -m lumensynth --self-test, on throwaway settings and ports."""
    pytest.importorskip("webview")
    env = {**os.environ, "LUMENSYNTH_CONFIG_DIR": str(tmp_path)}
    env.pop("LUMENSYNTH_NO_WINDOW", None)
    done = subprocess.run([sys.executable, "-m", "lumensynth", "--self-test", "--size", "320x180",
                           "--port", str(free_tcp_port()), "--osc-port", str(free_udp_port()),
                           "--feedback-port", str(free_udp_port()), "--rtpmidi-port", str(free_udp_port(2))],
                          cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    report = json.loads((tmp_path / "self-test.json").read_text(encoding="utf-8"))
    expected = 0 if _gl_available() else 2              # the Windows CI runner has no GL 3.3
    assert done.returncode == report["result"] == expected, (report, done.stdout, done.stderr)
    assert report["title"] == "Magic LumenSynth"
    assert report["version"] == APP_VERSION              # release.ps1 checks the built exe's version
