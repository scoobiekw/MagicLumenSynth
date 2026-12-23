"""tools/affected_tests.py: which test files name what a branch changes."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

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
