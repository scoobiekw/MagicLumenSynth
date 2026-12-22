"""A pull request that changes only docs runs only the docs' checks; anything else gets the full run
(tools/ci_scope.py and .github/workflows/tests.yml)."""
import glob
import os
import re
import sys
from types import SimpleNamespace

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import ci_scope  # noqa: E402
from test_release_workflows import _evaluate  # noqa: E402
from test_release_workflows import _load  # noqa: E402

FULL = {"test", "gl-linux", "compiled-linux"}


@pytest.mark.parametrize("path", ["docs/guide/quickstart.md", "docs/install-mac.md", "docs/guide/images/a.webp",
                                  "docs/site/style.css", "docs/site/.htaccess", "README.md", "GLOSSARY.md"])
def test_words_pictures_and_styling_are_docs(path):
    assert ci_scope.docs_only([path])


@pytest.mark.parametrize("path", ["tools/build_docs.py", "lumensynth/osc.py", "docs/examples/scanlines/scanlines.frag",
                                  "docs/examples/scanlines.json", "requirements/docs.txt", "patches/README.md",
                                  ".github/workflows/tests.yml", "docs/chataigne/MagicLumenSynth-show.noisette"])
def test_anything_else_gets_the_full_run(path):
    assert not ci_scope.docs_only([path])
    assert not ci_scope.docs_only(["README.md", path])


def test_no_change_gets_the_full_run():
    assert not ci_scope.docs_only([])


def test_every_test_that_reads_the_docs_is_in_the_short_run():
    reads = re.compile(r'open\([^\n]*\.md"|ROOT, "docs"|read\("docs/|= os\.path\.join\(ROOT, "\w+\.md"\)')
    found = set()
    for path in glob.glob(os.path.join(ROOT, "tests", "test_*.py")):
        with open(path, encoding="utf-8") as f:
            if reads.search(f.read()):
                found.add("tests/" + os.path.basename(path))
    found -= {"tests/test_ci_scope.py", "tests/test_lumensynth_scanlines.py"}     # the latter reads docs/examples' module
    assert found <= set(ci_scope.DOCS_TESTS), sorted(found - set(ci_scope.DOCS_TESTS))
    for path in ci_scope.DOCS_TESTS:
        assert os.path.exists(os.path.join(ROOT, path)), path


def _jobs(event_name, docs_only, fork=False):
    github = SimpleNamespace(event_name=event_name, repository="me/repo", event=SimpleNamespace(pull_request=SimpleNamespace(
        head=SimpleNamespace(repo=SimpleNamespace(full_name="you/repo" if fork else "me/repo")))))
    needs = SimpleNamespace(scope=SimpleNamespace(outputs=SimpleNamespace(docs_only=docs_only)))
    jobs = _load("tests.yml")["jobs"]
    assert all(spec["needs"] == "scope" for job, spec in jobs.items() if job != "scope")
    return {job for job, spec in jobs.items() if job != "scope" and _evaluate(spec["if"], github, needs=needs)}


def test_which_jobs_run():
    assert _jobs("pull_request", "true") == {"docs"}
    assert _jobs("pull_request", "true", fork=True) == {"docs"}
    assert _jobs("pull_request", "false") == FULL
    assert _jobs("pull_request", "false", fork=True) == FULL - {"test"} | {"test-fork"}


def test_a_push_to_main_always_gets_the_full_run():
    """It can cancel the run of the code pushed just before it, and a release waits for main's run."""
    scope = _load("tests.yml")["jobs"]["scope"]
    step = next(s for s in scope["steps"] if s.get("id") == "scope")
    assert step["if"] == "github.event_name == 'pull_request'"
    assert _jobs("push", None) == FULL
