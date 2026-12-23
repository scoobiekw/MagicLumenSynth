"""tools/affected_tests.py: which test files name what a branch changes."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import affected_tests  # noqa: E402

TESTS = {"tests/test_window.py": "from lumensynth import window\n", "tests/test_other.py": "windows = 1\n",
         "tests/test_page.py": "import page_probe\n", "tests/test_builder.py": "from controller_browser import until_true\n"}


def test_a_changed_module_brings_the_tests_that_name_it():
    assert affected_tests.affected({"lumensynth/window.py"}, TESTS) == ["tests/test_window.py"]
    assert affected_tests.affected({"lumensynth/controller_page/layout.js"}, TESTS) == ["tests/test_builder.py"]
    assert affected_tests.affected({"lumensynth/page/menus.js"}, TESTS) == ["tests/test_page.py"]
    assert affected_tests.affected({"lumensynth/page.html"}, TESTS) == ["tests/test_page.py"]
    assert affected_tests.affected({"lumensynth/web_controller.html"}, TESTS) == ["tests/test_builder.py"]


def test_a_changed_test_brings_itself_and_nothing_brings_nothing():
    assert affected_tests.affected({"tests/test_other.py"}, TESTS) == ["tests/test_other.py"]
    assert affected_tests.affected(set(), TESTS) == affected_tests.affected({"lumensynth/__init__.py"}, TESTS) == []


def test_its_lines_end_as_a_shell_reads_them():
    base = subprocess.run(["git", "-C", str(ROOT), "rev-list", "-1", "HEAD", "--", "tests/test_affected_tests.py"],
                          capture_output=True, text=True).stdout.strip()
    parent = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--verify", "-q", f"{base}~1"], capture_output=True, text=True).stdout.strip()
    if not base or not parent:
        pytest.skip("a checkout without its history")
    out = subprocess.run([sys.executable, str(ROOT / "tools" / "affected_tests.py"), "--base", parent], check=True, capture_output=True).stdout
    assert b"tests/test_affected_tests.py\n" in out and b"\r" not in out
