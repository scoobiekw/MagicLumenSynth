"""What the tests that open a page in a browser are held to: they wait for what they check, and CI runs
them late (late.py) whenever the page or one of them changes."""
import glob
import os
import re

from test_release_workflows import _load

HERE = os.path.dirname(os.path.abspath(__file__))
SLEPT = re.compile(r"^( *)time\.sleep\((?![^\n]*# held:)[^\n]*\n\1assert ", re.M)        # not a loop's sleep, before what follows the loop
# How many asserts after a fixed sleep each file still has, from before this was checked: lower one as you mend it.
KEPT = {"test_lumensynth_canvas_stage.py": 13, "test_lumensynth_controller_feed.py": 1,
        "test_lumensynth_fit_page.py": 1, "test_lumensynth_layout_builder.py": 3,
        "test_lumensynth_mapping_list_keys.py": 4, "test_lumensynth_mapping_live.py": 1,
        "test_lumensynth_mapping_mesh_stage.py": 3, "test_lumensynth_mapping_pointer.py": 6,
        "test_lumensynth_mapping_stage.py": 10, "test_lumensynth_outputs_window.py": 2,
        "test_lumensynth_projector_list.py": 1, "test_lumensynth_surface_lock_page.py": 2,
        "test_lumensynth_web_controller.py": 7}


def test_a_browser_test_waits_for_what_it_checks_rather_than_a_fixed_time():
    """On a busy computer a fixed sleep is over before the page has caught up. Wait until what you check is
    so (the file's own `until`, controller_browser.until_true). To check that something does NOT happen,
    a sleep is right: say so on its line, `# held: <what must not happen>`."""
    more = {}
    for path in glob.glob(os.path.join(HERE, "test_*.py")):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        name = os.path.basename(path)
        if name != os.path.basename(__file__) and ("page_probe" in text or "controller_browser" in text):
            n = len(SLEPT.findall(text))
            if n > KEPT.get(name, 0):
                more[name] = f"{n} asserts after a fixed sleep, {KEPT.get(name, 0)} allowed"
    assert not more, f"{more}: {test_a_browser_test_waits_for_what_it_checks_rather_than_a_fixed_time.__doc__}"


def test_a_sleep_then_an_assert_is_found_unless_it_says_what_is_held():
    assert SLEPT.search("    time.sleep(0.5)\n    assert b.evaluate('x')")
    assert SLEPT.search("    time.sleep(0.5)      # the page's answer\n    assert x")
    assert not SLEPT.search("    time.sleep(0.5)      # held: nothing more is sent\n    assert x")
    assert not SLEPT.search("    time.sleep(0.05)\n    until(x)\n    assert x")
    assert not SLEPT.search("    while not x():\n        time.sleep(0.05)\n    assert x()")


def test_ci_runs_the_page_late_when_the_page_or_its_tests_change():
    steps = {s["name"]: s for s in _load("tests.yml")["jobs"]["test"]["steps"] if "name" in s}
    late = steps["Test the page late"]
    assert late["if"] == "steps.page.outputs.run == 'true'" and late["env"]["LUMENSYNTH_LATE"] == "1"
    watched = re.search(r"\$watched = '([^']+)'", next(s["run"] for s in steps.values() if s.get("id") == "page")).group(1)
    for path in ("lumensynth/page/mapping.js", "lumensynth/page.html", "tests/late.py", "tests/conftest.py", "tools/page_probe.py",
                 ".github/workflows/tests.yml"):
        assert re.search(watched, path), path
    for path in ("lumensynth/host.py", "docs/guide/quickstart.md", "lumensynth/page_state.py"):
        assert not re.search(watched, path), path
    assert "page_probe" in next(s["run"] for s in steps.values() if s.get("id") == "page").split("$watched = ", 1)[1].split("'", 2)[2]
